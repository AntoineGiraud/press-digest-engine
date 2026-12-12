from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from jinja2 import Template
from openai import OpenAI
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.ai.schemas import DigestOutput, SujetOutput
from press_digest.config import Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import (
    OpportuniteCom,
    RawArticle,
    RevuePresse,
    RevueSujet,
    Sujet,
    Thematique,
)

PROMPT_PATH = Path(__file__).parent / "prompts" / "digest_system.j2"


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


def _persist_digest(
    session: Session,
    digest: DigestOutput,
    raw_articles: Sequence[RawArticle],
    themes_by_code: dict[str, int],
) -> int:
    type_edition = "lundi_weekend" if date.today().weekday() == 0 else "quotidienne"
    revue = RevuePresse(date_edition=date.today(), type_edition=type_edition)
    session.add(revue)
    session.flush()
    assert revue.id is not None

    articles_by_id = {a.id: a for a in raw_articles if a.id is not None}
    linked_sujet_ids: set[int] = set()

    for s_out in digest.sujets:
        theme_id = themes_by_code.get(s_out.thematique_code)
        if theme_id is None:
            continue

        sujet = _upsert_sujet(session, s_out, theme_id)
        assert sujet.id is not None

        if sujet.id not in linked_sujet_ids:
            session.add(
                RevueSujet(
                    revue_id=revue.id,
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
    return revue.id


def run_analysis(
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
    max_articles: int = 60,
) -> int | None:
    """Analyse les articles bruts, crée les sujets et une revue en BDD. Retourne revue.id."""
    eng = target_engine or default_engine
    cfg = app_settings or settings
    profile_cfg = cfg.load_profile_config()

    with Session(eng) as session:
        raw_articles = session.exec(
            select(RawArticle).where(RawArticle.statut_traitement == "brut").limit(max_articles)
        ).all()
        if not raw_articles:
            return None

        cutoff = datetime.now(UTC) - timedelta(days=profile_cfg.edition.memoire_dedup_jours)
        recent_sujets = session.exec(select(Sujet).where(Sujet.last_updated_at >= cutoff)).all()
        themes_by_code = {
            t.code: t.id for t in session.exec(select(Thematique)).all() if t.id is not None
        }

        system_prompt = _build_system_prompt(cfg)
        user_prompt = _build_user_prompt(raw_articles, recent_sujets)
        digest = _call_llm(cfg, system_prompt, user_prompt)
        if digest is None:
            return None

        return _persist_digest(session, digest, raw_articles, themes_by_code)
