from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from jinja2 import Template
from openai import OpenAI
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.ai.schemas import DigestOutput, SujetOutput
from press_digest.collectors.rss import compute_window_hours
from press_digest.config import Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import (
    OpportuniteCom,
    RawArticle,
    RevuePresse,
    RevueSujet,
    Sujet,
    Thematique,
    as_utc,
)

PROMPT_PATH = Path(__file__).parent / "prompts" / "digest_system.j2"


def get_analysis_stats(target_engine: Engine | None = None) -> dict[str, int | bool]:
    """Retourne un état des lieux avant analyse (articles bruts, traités, revue du jour)."""
    eng = target_engine or default_engine
    with Session(eng) as session:
        brut = len(
            session.exec(select(RawArticle).where(RawArticle.statut_traitement == "brut")).all()
        )
        filtre = len(
            session.exec(select(RawArticle).where(RawArticle.statut_traitement == "filtre")).all()
        )
        ignore = len(
            session.exec(select(RawArticle).where(RawArticle.statut_traitement == "ignore")).all()
        )
        revue_today = (
            session.exec(
                select(RevuePresse).where(RevuePresse.date_edition == date.today())
            ).first()
            is not None
        )
    return {
        "brut": brut,
        "filtre": filtre,
        "ignore": ignore,
        "revue_today": revue_today,
    }


def _build_system_prompt(cfg: Settings) -> str:
    profile_cfg = cfg.load_profile_config()
    themes = cfg.load_themes()
    context_md = (cfg.profile_dir / "prompts" / "context.md").read_text(encoding="utf-8")
    editorial_md = (cfg.profile_dir / "prompts" / "editorial.md").read_text(encoding="utf-8")
    template = Template(PROMPT_PATH.read_text(encoding="utf-8"))
    return template.render(
        config=profile_cfg,
        themes=themes,
        profile_context=context_md,
        profile_editorial=editorial_md,
    )


def _build_user_prompt(
    raw_articles: Sequence[RawArticle],
    recent_sujets: Sequence[Sujet],
) -> str:
    history_block = (
        "\n".join(f"- [ID {s.id}] {s.titre_synthese} (P{s.priorite})" for s in recent_sujets)
        or "Aucun sujet récent."
    )
    articles_block = "\n\n".join(
        f"[ARTICLE {a.id}] ({a.date_publication.strftime('%Y-%m-%d')}) {a.titre}\n"
        f"Extrait : {a.extrait_public[:800]}"
        for a in raw_articles
    )
    return (
        f"## Historique des sujets récents\n{history_block}\n\n"
        f"## Articles bruts à analyser\n{articles_block}"
    )


def _call_llm(cfg: Settings, system_prompt: str, user_prompt: str) -> DigestOutput | None:
    client = OpenAI(
        api_key=cfg.llm_api_key,
        base_url=cfg.llm_base_url,
        timeout=180.0,
    )
    completion = client.beta.chat.completions.parse(
        model=cfg.llm_model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format=DigestOutput,
    )
    return completion.choices[0].message.parsed


def _upsert_sujet(session: Session, s_out: SujetOutput, theme_id: int) -> Sujet:
    sujet = (
        session.get(Sujet, s_out.sujet_existant_id) if s_out.sujet_existant_id is not None else None
    )
    if sujet is None:
        sujet = Sujet(
            thematique_id=theme_id,
            titre_synthese=s_out.titre_synthese,
            resume=s_out.resume,
            chiffres_cles=s_out.chiffres_cles,
            impact_cible=s_out.impact_cible,
            priorite=s_out.priorite,
            justification_priorite=s_out.justification_priorite,
            type_rubrique=s_out.type_rubrique,
        )
        session.add(sujet)
        session.flush()
    else:
        sujet.resume = s_out.resume
        sujet.last_updated_at = datetime.now(UTC)
    return sujet


def _persist_batch(
    session: Session,
    revue_id: int,
    digest: DigestOutput,
    batch_articles: Sequence[RawArticle],
    themes_by_code: dict[str, int],
    linked_sujet_ids: set[int],
) -> None:
    articles_by_id = {a.id: a for a in batch_articles if a.id is not None}

    for s_out in digest.sujets:
        theme_id = themes_by_code.get(s_out.thematique_code)
        if theme_id is None:
            continue

        sujet = _upsert_sujet(session, s_out, theme_id)
        assert sujet.id is not None

        if sujet.id not in linked_sujet_ids:
            session.add(
                RevueSujet(
                    revue_id=revue_id,
                    sujet_id=sujet.id,
                    statut_nouveaute=s_out.statut_nouveaute,
                    est_prioritaire_jour=s_out.est_prioritaire_jour,
                )
            )
            linked_sujet_ids.add(sujet.id)

        for raw_id in s_out.raw_article_ids:
            if raw_id in articles_by_id:
                articles_by_id[raw_id].sujet_id = sujet.id
                articles_by_id[raw_id].statut_traitement = "filtre"

        for opp in s_out.opportunites:
            session.add(
                OpportuniteCom(
                    sujet_id=sujet.id,
                    format_recommande=opp.format_recommande,
                    angle_editorial=opp.angle_editorial,
                    message_principal=opp.message_principal,
                    degre_urgence=opp.degre_urgence,
                )
            )

    for ignored_id in digest.articles_ignores_ids:
        if ignored_id in articles_by_id:
            articles_by_id[ignored_id].statut_traitement = "ignore"

    session.commit()


def run_analysis(
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
    max_articles: int | None = None,
    batch_size: int = 15,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> int | None:
    """Analyse tous les articles bruts par lots. Complète la revue du jour si elle existe.

    `window_start` / `window_end` : la fenêtre réellement appliquée par la collecte ; à défaut on
    rejoue la règle du profil (24h, 72h le lundi) depuis `now`.
    """
    eng = target_engine or default_engine
    cfg = app_settings or settings
    profile_cfg = cfg.load_profile_config()

    now = datetime.now(UTC)
    # Un article collecté pendant la passe a une `date_collecte` postérieure à l'instant de
    # collecte : la période couverte s'arrête à la fin de l'analyse pour qu'il reste compté.
    end = window_end if window_end and window_end >= now else now
    start = window_start or end - timedelta(hours=compute_window_hours(end, profile_cfg.edition))

    with Session(eng) as session:
        query = select(RawArticle).where(RawArticle.statut_traitement == "brut")
        if max_articles is not None:
            query = query.limit(max_articles)
        raw_articles = session.exec(query).all()
        if not raw_articles:
            return None

        cutoff = datetime.now(UTC) - timedelta(days=profile_cfg.edition.memoire_dedup_jours)
        themes_by_code = {
            t.code: t.id for t in session.exec(select(Thematique)).all() if t.id is not None
        }
        system_prompt = _build_system_prompt(cfg)

        # Réutiliser la revue du jour si elle existe déjà, sinon la créer
        revue = session.exec(
            select(RevuePresse).where(RevuePresse.date_edition == date.today())
        ).first()
        if revue is None:
            type_edition = "lundi_weekend" if date.today().weekday() == 0 else "quotidienne"
            revue = RevuePresse(date_edition=date.today(), type_edition=type_edition)
            session.add(revue)
            session.flush()
        assert revue.id is not None

        # Une passe de plus dans la journée élargit la période couverte, ne la réécrit pas
        revue.coverage_from = (
            min(start, as_utc(revue.coverage_from)) if revue.coverage_from else start
        )
        revue.coverage_to = max(end, as_utc(revue.coverage_to)) if revue.coverage_to else end
        session.add(revue)
        session.commit()

        # Pré-charger les sujets déjà liés à cette revue pour éviter tout doublon UNIQUE
        existing_links = session.exec(
            select(RevueSujet.sujet_id).where(RevueSujet.revue_id == revue.id)
        ).all()
        linked_sujet_ids: set[int] = set(existing_links)

        batches = [
            raw_articles[i : i + batch_size] for i in range(0, len(raw_articles), batch_size)
        ]

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total} articles"),
            TimeElapsedColumn(),
        ) as progress:
            task = progress.add_task("Analyse IA en cours...", total=len(raw_articles))

            for idx, batch in enumerate(batches, start=1):
                progress.update(
                    task,
                    description=f"Lot {idx}/{len(batches)} ({len(batch)} articles)...",
                )
                recent_sujets = session.exec(
                    select(Sujet).where(Sujet.last_updated_at >= cutoff)
                ).all()
                user_prompt = _build_user_prompt(batch, recent_sujets)
                digest = _call_llm(cfg, system_prompt, user_prompt)
                if digest is not None:
                    _persist_batch(
                        session, revue.id, digest, batch, themes_by_code, linked_sujet_ids
                    )
                progress.advance(task, len(batch))

        return revue.id
