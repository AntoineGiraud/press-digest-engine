from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import partial
from math import ceil
from pathlib import Path
from time import sleep

from jinja2 import Template
from openai import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    InternalServerError,
    LengthFinishReasonError,
    NotFoundError,
    OpenAI,
    PermissionDeniedError,
    RateLimitError,
)
from pydantic import ValidationError
from rich.progress import BarColumn, Progress, SpinnerColumn, TaskID, TextColumn, TimeElapsedColumn
from sqlalchemy import func
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from press_digest.ai.schemas import DigestOutput, SujetOutput, valider_formats_opportunites
from press_digest.config import Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import (
    STATUT_BRUT,
    STATUT_ERREUR,
    STATUT_FILTRE,
    STATUT_IGNORE,
    STATUT_NON_CLASSE,
    OpportuniteCom,
    RawArticle,
    RevuePresse,
    RevueSujet,
    Source,
    Sujet,
    Thematique,
    as_utc,
)
from press_digest.db.revues import ligne_de_periode, nouvelle_ligne_de_periode
from press_digest.opportunites import angle_key
from press_digest.period import Periode

PROMPT_PATH = Path(__file__).parent / "prompts" / "digest_system.j2"

# L'extrait stocké va à 4 000 signes (`extractor.py`) : les couper à 800 privait le modèle de la
# méthodologie et des chiffres qu'on lui demande de citer.
SIGNES_PAR_ARTICLE = 4000


class ErreurAnalyseFatale(RuntimeError):
    """Inutile de poursuivre : l'endpoint LLM est inaccessible ou mal configuré."""


class ReponseInexploitable(ValueError):
    """Le modèle a répondu sans contrat structuré : retentable, mais pas exploitable tel quel."""


# Réessayable : l'appel suivant peut passer (réseau, quota, réponse tronquée, JSON malformé).
ERREURS_REPRISE: tuple[type[Exception], ...] = (
    APIConnectionError,
    APITimeoutError,
    RateLimitError,
    InternalServerError,
    LengthFinishReasonError,
    ValidationError,
    ReponseInexploitable,
)
# Fatal : la clé ou le modèle est mauvais, insister ne fait que brûler des appels.
ERREURS_FATALES: tuple[type[Exception], ...] = (
    AuthenticationError,
    PermissionDeniedError,
    NotFoundError,
)


def _source_filter(source_noms: Sequence[str] | None):
    if source_noms is None:
        return None
    return col(RawArticle.source_id).in_(select(Source.id).where(col(Source.nom).in_(source_noms)))


def get_analysis_stats(
    target_engine: Engine | None = None,
    source_noms: Sequence[str] | None = None,
) -> dict[str, int | bool]:
    """Compteurs par statut, éventuellement limités aux sources de `source_noms`."""
    eng = target_engine or default_engine
    with Session(eng) as session:
        requete = select(RawArticle.statut_traitement, func.count()).group_by(
            col(RawArticle.statut_traitement)
        )
        filtre = _source_filter(source_noms)
        if filtre is not None:
            requete = requete.where(filtre)
        compteurs = dict(session.exec(requete).all())
        revue_today = (
            session.exec(
                select(RevuePresse).where(RevuePresse.date_edition == date.today())
            ).first()
            is not None
        )
    return {
        STATUT_BRUT: compteurs.get(STATUT_BRUT, 0),
        STATUT_FILTRE: compteurs.get(STATUT_FILTRE, 0),
        STATUT_IGNORE: compteurs.get(STATUT_IGNORE, 0),
        STATUT_ERREUR: compteurs.get(STATUT_ERREUR, 0),
        STATUT_NON_CLASSE: compteurs.get(STATUT_NON_CLASSE, 0),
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


@dataclass(frozen=True)
class _UserPrompt:
    text: str
    history: str
    articles: str


@dataclass(frozen=True)
class _ContextUsage:
    system_tokens: int
    history_tokens: int
    articles_tokens: int
    total_tokens: int
    sujet_count: int
    article_count: int


def _estimate_tokens(text: str) -> int:
    """Estimation approximative, sans tokenizer propre au modèle."""
    return ceil(len(text) / 4)


def _make_user_prompt(
    raw_articles: Sequence[RawArticle],
    recent_sujets: Sequence[Sujet],
    medias: dict[int, str],
) -> _UserPrompt:
    history_lines = (
        "\n".join(f"- [ID {s.id}] {s.titre_synthese} (P{s.priorite})" for s in recent_sujets)
        or "Aucun sujet récent."
    )
    history = f"## Historique des sujets récents\n{history_lines}"
    articles = "\n\n".join(
        f"[ARTICLE {a.id}] {medias.get(a.source_id, 'Source inconnue')}"
        f" — publié le {a.date_publication.strftime('%Y-%m-%d')}\n"
        f"Lien : {a.url}\n"
        f"Titre : {a.titre}\n"
        f"Extrait : {a.extrait_public[:SIGNES_PAR_ARTICLE]}"
        for a in raw_articles
    )
    articles_block = f"## Articles bruts à analyser\n{articles}"
    return _UserPrompt(
        text=f"{history}\n\n{articles_block}",
        history=history,
        articles=articles_block,
    )


def _build_user_prompt(
    raw_articles: Sequence[RawArticle],
    recent_sujets: Sequence[Sujet],
    medias: dict[int, str],
) -> str:
    """Le lot à analyser, tel que le cahier le veut : média, date réelle, lien et texte complet."""
    return _make_user_prompt(raw_articles, recent_sujets, medias).text


def _estimate_context(
    system_prompt: str,
    prompt: _UserPrompt,
    recent_sujets: Sequence[Sujet],
    raw_articles: Sequence[RawArticle],
) -> _ContextUsage:
    system_tokens = _estimate_tokens(system_prompt)
    return _ContextUsage(
        system_tokens=system_tokens,
        history_tokens=_estimate_tokens(prompt.history),
        articles_tokens=_estimate_tokens(prompt.articles),
        total_tokens=system_tokens + _estimate_tokens(prompt.text),
        sujet_count=len(recent_sujets),
        article_count=len(raw_articles),
    )


def _format_token_estimate(value: int) -> str:
    if value < 1000:
        return str(value)
    return f"{value / 1000:.1f}".rstrip("0").rstrip(".") + "k"


def _format_context_usage(usage: _ContextUsage, context_window: int) -> str:
    percentage = usage.total_tokens / context_window * 100
    return (
        f"~{_format_token_estimate(usage.total_tokens)}/"
        f"{_format_token_estimate(context_window)} tokens ({percentage:.0f} %) · "
        # f"sys ~{_format_token_estimate(usage.system_tokens)} · "
        # f"sujets ~{_format_token_estimate(usage.history_tokens)} ({usage.sujet_count}) · "
        # f"articles ~{_format_token_estimate(usage.articles_tokens)} ({usage.article_count})"
    )


def _update_context_progress(
    progress: Progress,
    task: TaskID,
    idx: int,
    total_lots: int,
    lot_size: int,
    context_window: int,
    usage: _ContextUsage,
) -> None:
    description = f"Lot {idx}/{total_lots}"
    if usage.article_count == lot_size:
        description += f" ({lot_size} articles)"
    else:
        description += f" · sous-lot de {usage.article_count} article(s)"
    progress.update(
        task,
        description=description,
        context=_format_context_usage(usage, context_window),
    )


def _call_llm(
    cfg: Settings, system_prompt: str, user_prompt: str, client: OpenAI | None = None
) -> DigestOutput:
    """Un appel, sans politique de reprise : elle vit dans `_call_llm_resilient`."""
    chat = client or OpenAI(api_key=cfg.llm_api_key, base_url=cfg.llm_base_url, timeout=180.0)
    completion = chat.beta.chat.completions.parse(
        model=cfg.llm_model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format=DigestOutput,
    )
    digest = completion.choices[0].message.parsed
    if digest is None:
        raise ReponseInexploitable("réponse du modèle sans contenu structuré")
    return digest


def _call_llm_resilient(
    cfg: Settings,
    system_prompt: str,
    user_prompt: str,
    *,
    client: OpenAI | None = None,
    tentatives: int = 3,
    sleeper: Callable[[float], None] = sleep,
) -> DigestOutput:
    """Retente les erreurs passagères (2 s puis 4 s), sans jamais masquer une erreur de config."""
    formats_disponibles = cfg.load_profile_config().opportunites_com.formats_disponibles
    dernière: Exception | None = None
    for tentative in range(1, tentatives + 1):
        try:
            digest = _call_llm(cfg, system_prompt, user_prompt, client=client)
            try:
                valider_formats_opportunites(digest, formats_disponibles)
            except ValueError as exc:
                raise ReponseInexploitable(str(exc)) from exc
            return digest
        except ERREURS_FATALES as exc:
            raise ErreurAnalyseFatale(
                f"LLM indisponible ({type(exc).__name__}) — vérifiez LLM_API_KEY / LLM_MODEL"
            ) from exc
        except ERREURS_REPRISE as exc:
            dernière = exc
            if tentative < tentatives:
                sleeper(float(2**tentative))
    assert dernière is not None
    raise dernière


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
            methodologie=s_out.methodologie,
            reserves=s_out.reserves,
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
    existing_sujet_ids = {
        s.sujet_existant_id for s in digest.sujets if s.sujet_existant_id is not None
    }
    angles_par_sujet: dict[int, set[str]] = {}
    if existing_sujet_ids:
        existing_opportunities = session.exec(
            select(OpportuniteCom).where(col(OpportuniteCom.sujet_id).in_(existing_sujet_ids))
        ).all()
        for existing in existing_opportunities:
            angles_par_sujet.setdefault(existing.sujet_id, set()).add(
                angle_key(existing.angle_editorial)
            )

    # Un article cité par le modèle est traité, même si sa thématique n'existe pas dans le profil :
    # sinon il repartirait au lot suivant alors que l'analyse a bien été faite.
    for s_out in digest.sujets:
        for raw_id in s_out.raw_article_ids:
            if raw_id in articles_by_id:
                articles_by_id[raw_id].statut_traitement = STATUT_FILTRE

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
                )
            )
            linked_sujet_ids.add(sujet.id)

        for raw_id in s_out.raw_article_ids:
            if raw_id in articles_by_id:
                articles_by_id[raw_id].sujet_id = sujet.id

        angles_sujet = angles_par_sujet.setdefault(sujet.id, set())
        for opp in s_out.opportunites:
            angle = angle_key(opp.angle_editorial)
            if angle in angles_sujet:
                continue
            session.add(
                OpportuniteCom(
                    sujet_id=sujet.id,
                    format_recommande=opp.format_recommande,
                    angle_editorial=opp.angle_editorial,
                    message_principal=opp.message_principal,
                    degre_urgence=opp.degre_urgence,
                )
            )
            angles_sujet.add(angle)

    for ignored_id in digest.articles_ignores_ids:
        if ignored_id in articles_by_id:
            articles_by_id[ignored_id].statut_traitement = STATUT_IGNORE

    session.commit()


# Erreurs liées au contenu de la réponse : un lot plus petit peut passer là où le lot entier
# échouait (réponse tronquée, JSON malformé à cause d'un seul article).
ERREURS_DECUPABLES: tuple[type[Exception], ...] = (
    LengthFinishReasonError,
    ValidationError,
    ReponseInexploitable,
)


@dataclass(frozen=True)
class AnalysisReport:
    """Ce que la passe a vraiment fait, y compris ce qu'elle n'a pas pu analyser."""

    revue_id: int | None
    articles_analyses: int = 0
    hors_fenetre: int = 0
    lots_total: int = 0
    lots_ok: int = 0
    lots_en_echec: int = 0
    decoupages: int = 0
    ids_en_erreur: tuple[int, ...] = ()
    ids_non_classes: tuple[int, ...] = ()

    @property
    def non_analyses(self) -> int:
        return len(self.ids_en_erreur) + len(self.ids_non_classes)


@dataclass
class _Stats:
    """Compteurs de passe, agrégés dans l'`AnalysisReport` renvoyé."""

    tentatives: int = 0
    lots_ok: int = 0
    lots_en_echec: int = 0
    decoupages: int = 0
    articles_analyses: int = 0
    ids_en_erreur: list[int] = field(default_factory=list)
    ids_non_classes: list[int] = field(default_factory=list)


def _marquer(
    session: Session,
    articles: Sequence[RawArticle],
    statut: str,
    cumul: list[int],
) -> None:
    """Donne un statut terminal à des articles et retient leurs ids pour le bilan."""
    for article in articles:
        article.statut_traitement = statut
        session.add(article)
        if article.id is not None:
            cumul.append(article.id)


def _consommer_lot(
    session: Session,
    revue_id: int,
    digest: DigestOutput,
    lot: Sequence[RawArticle],
    themes_by_code: dict[str, int],
    linked_sujet_ids: set[int],
    stats: _Stats,
) -> None:
    """Écrit un lot analysé et nomme ce que le modèle a oublié de classer."""
    _persist_batch(session, revue_id, digest, lot, themes_by_code, linked_sujet_ids)
    oubliés = [a for a in lot if a.statut_traitement == STATUT_BRUT]
    if oubliés:
        _marquer(session, oubliés, STATUT_NON_CLASSE, stats.ids_non_classes)
        session.commit()


def _traiter_lot(
    session: Session,
    cfg: Settings,
    revue_id: int,
    system_prompt: str,
    lot: list[RawArticle],
    themes_by_code: dict[str, int],
    linked_sujet_ids: set[int],
    stats: _Stats,
    cutoff: datetime,
    *,
    client: OpenAI | None = None,
    sleeper: Callable[[float], None] = sleep,
    tentatives: int = 3,
    context_callback: Callable[[_ContextUsage], None] | None = None,
) -> None:
    """Analyse un lot ; si le modèle n'en veut pas en entier, le découpe jusqu'à isoler le fautif.

    Une erreur de configuration remonte tout de suite (`ErreurAnalyseFatale`) : continuer ne
    ferait que multiplier les appels vers un endpoint déjà mort.
    """
    stats.tentatives += 1
    recent_sujets = session.exec(select(Sujet).where(Sujet.last_updated_at >= cutoff)).all()
    medias = {s.id: s.nom for s in session.exec(select(Source)).all() if s.id is not None}
    prompt = _make_user_prompt(lot, recent_sujets, medias)
    user_prompt = prompt.text
    if context_callback is not None:
        context_callback(_estimate_context(system_prompt, prompt, recent_sujets, lot))

    try:
        digest = _call_llm_resilient(
            cfg,
            system_prompt,
            user_prompt,
            client=client,
            tentatives=tentatives,
            sleeper=sleeper,
        )
    except ErreurAnalyseFatale:
        raise
    except ERREURS_REPRISE as exc:
        if len(lot) > 1 and isinstance(exc, ERREURS_DECUPABLES):
            stats.decoupages += 1
            milieu = len(lot) // 2
            for sous_lot in (lot[:milieu], lot[milieu:]):
                _traiter_lot(
                    session,
                    cfg,
                    revue_id,
                    system_prompt,
                    sous_lot,
                    themes_by_code,
                    linked_sujet_ids,
                    stats,
                    cutoff,
                    client=client,
                    sleeper=sleeper,
                    tentatives=tentatives,
                    context_callback=context_callback,
                )
            return
        stats.lots_en_echec += 1
        _marquer(session, lot, STATUT_ERREUR, stats.ids_en_erreur)
        session.commit()
        return

    stats.lots_ok += 1
    stats.articles_analyses += len(lot)
    _consommer_lot(session, revue_id, digest, lot, themes_by_code, linked_sujet_ids, stats)


def run_analysis(
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
    max_articles: int | None = None,
    batch_size: int = 15,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    retry_statuts: tuple[str, ...] = (),
    tentatives: int = 3,
    sleeper: Callable[[float], None] = sleep,
    source_noms: Sequence[str] | None = None,
) -> AnalysisReport:
    """Analyse les articles en attente par lots et complète la revue du jour.

    `window_start` / `window_end` : la fenêtre réellement appliquée par la collecte. Sans elles, la
    période couverte est prise sur les articles retenus (`min(date_collecte)`). `retry_statuts`
    élargit la sélection aux statuts d'échec pour rejouer explicitement une passe précédente.
    `source_noms` limite les articles aux sources sélectionnées dans le profil.
    """
    eng = target_engine or default_engine
    cfg = app_settings or settings
    profile_cfg = cfg.load_profile_config()

    now = datetime.now(UTC)
    # Un article collecté pendant la passe a une `date_collecte` postérieure à l'instant de
    # collecte : la période couverte s'arrête à la fin de l'analyse pour qu'il reste compté.
    end = window_end if window_end and window_end >= now else now
    start = window_start

    if not cfg.llm_api_key:
        raise ErreurAnalyseFatale("LLM_API_KEY manquant — aucune analyse possible.")

    statuts_cibles = (STATUT_BRUT, *retry_statuts)

    with Session(eng) as session:
        query = select(RawArticle).where(col(RawArticle.statut_traitement).in_(statuts_cibles))
        filtre = _source_filter(source_noms)
        if filtre is not None:
            query = query.where(filtre)
        # Le tri par date de publication garde les reprises d'un même événement dans le même lot :
        # sans lui, l'ordre d'insertion (source par source) les répartissait sur plusieurs appels.
        query = query.order_by(col(RawArticle.date_publication).desc())
        hors_fenetre = 0
        if start is not None:
            # § 4.B du cahier : une édition quotidienne ne doit pas ressortir un rattrapage ancien
            query = query.where(col(RawArticle.date_publication) >= start)
            requete_hors_fenetre = (
                select(func.count())
                .select_from(RawArticle)
                .where(
                    col(RawArticle.statut_traitement).in_(statuts_cibles),
                    col(RawArticle.date_publication) < start,
                )
            )
            if filtre is not None:
                requete_hors_fenetre = requete_hors_fenetre.where(filtre)
            hors_fenetre = session.exec(requete_hors_fenetre).one()
        if max_articles is not None:
            # Un plafond garde les parutions les plus récentes, pas les premières insérées
            query = query.limit(max_articles)
        raw_articles = session.exec(query).all()
        if not raw_articles:
            return AnalysisReport(revue_id=None, hors_fenetre=hors_fenetre)

        # `analyze` seul ne connaît pas la collecte : la trace de passe part des articles retenus,
        # sinon un rattrapage de 5 jours s'annoncerait couvert par la seule journée en cours.
        if start is None:
            start = min(as_utc(a.date_collecte) for a in raw_articles)

        # Un article rejoué repart de `brut` : c'est l'état qui permet de repérer les oublis
        for article in raw_articles:
            if article.statut_traitement != STATUT_BRUT:
                article.statut_traitement = STATUT_BRUT
                session.add(article)

        cutoff = datetime.now(UTC) - timedelta(days=profile_cfg.edition.memoire_dedup_jours)
        themes_by_code = {
            t.code: t.id for t in session.exec(select(Thematique)).all() if t.id is not None
        }
        system_prompt = _build_system_prompt(cfg)

        # Une ligne par période : celle que la collecte a couverte, la journée en cours sinon
        analyse = (
            Periode(start, end, profile_cfg.edition.timezone)
            if window_start is not None
            else Periode.derniers_jours(1, profile_cfg.edition.timezone, end)
        )
        revue = ligne_de_periode(session, analyse)
        revue_creee = revue is None
        if revue is None:
            revue = nouvelle_ligne_de_periode(session, analyse)
        assert revue.id is not None

        # Une passe de plus dans la journée élargit la période couverte, ne la réécrit pas
        revue.coverage_from = (
            min(start, as_utc(revue.coverage_from)) if revue.coverage_from else start
        )
        revue.coverage_to = max(end, as_utc(revue.coverage_to)) if revue.coverage_to else end
        session.add(revue)
        session.flush()

        # Pré-charger les sujets déjà liés à cette revue pour éviter tout doublon UNIQUE
        existing_links = session.exec(
            select(RevueSujet.sujet_id).where(RevueSujet.revue_id == revue.id)
        ).all()
        linked_sujet_ids: set[int] = set(existing_links)

        lots = [
            list(raw_articles[i : i + batch_size]) for i in range(0, len(raw_articles), batch_size)
        ]
        stats = _Stats()
        client = OpenAI(api_key=cfg.llm_api_key, base_url=cfg.llm_base_url, timeout=180.0)
        arrêt: str | None = None

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total} articles"),
            TimeElapsedColumn(),
            TextColumn("{task.fields[context]}"),
        ) as progress:
            task = progress.add_task("Analyse IA en cours...", total=len(raw_articles), context="")

            for idx, lot in enumerate(lots, start=1):
                progress.update(task, description=f"Lot {idx}/{len(lots)}")
                try:
                    _traiter_lot(
                        session,
                        cfg,
                        revue.id,
                        system_prompt,
                        lot,
                        themes_by_code,
                        linked_sujet_ids,
                        stats,
                        cutoff,
                        client=client,
                        sleeper=sleeper,
                        tentatives=tentatives,
                        context_callback=partial(
                            _update_context_progress,
                            progress,
                            task,
                            idx,
                            len(lots),
                            len(lot),
                            cfg.llm_context_window,
                        ),
                    )
                except ErreurAnalyseFatale as exc:
                    arrêt = str(exc)
                progress.advance(task, len(lot))
                if arrêt:
                    break

        if stats.lots_ok == 0 and revue_creee:
            # Rien n'a été analysé : pas d'édition fantôme affichant une période couverte vide
            session.delete(revue)
            session.commit()
            revue = None

        if arrêt:
            raise ErreurAnalyseFatale(
                f"{arrêt} — passe interrompue, {len(raw_articles) - stats.articles_analyses} "
                "article(s) laissés en attente (brut)."
            )

        if revue is None:
            return AnalysisReport(revue_id=None)

        return AnalysisReport(
            revue_id=revue.id,
            articles_analyses=stats.articles_analyses,
            hors_fenetre=hors_fenetre,
            lots_total=stats.tentatives,
            lots_ok=stats.lots_ok,
            lots_en_echec=stats.lots_en_echec,
            decoupages=stats.decoupages,
            ids_en_erreur=tuple(stats.ids_en_erreur),
            ids_non_classes=tuple(stats.ids_non_classes),
        )
