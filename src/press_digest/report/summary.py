"""Les lignes que la CLI affiche sur une édition : ce qu'elle couvre, en une phrase."""

from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from press_digest.config import Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import RevuePresse, as_utc
from press_digest.period import Periode, jour, local
from press_digest.report.context import BilanPeriode
from press_digest.report.dates import duree_periode, fr_intervalle, libelle_periode


def coverage_summary(
    revue_id: int,
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> str:
    """Ligne de période couverte prête pour la sortie CLI."""
    eng = target_engine or default_engine
    cfg = app_settings or settings
    tz = cfg.load_profile_config().edition.timezone

    with Session(eng) as session:
        revue = session.get(RevuePresse, revue_id)
        if revue is None:
            return "période couverte indisponible (édition inconnue)"
        start, end = local(revue.coverage_from, tz), local(revue.coverage_to, tz)
        span = None
        if revue.coverage_from is not None and revue.coverage_to is not None:
            delta = as_utc(revue.coverage_to) - as_utc(revue.coverage_from)
            span = round(delta.total_seconds() / 3600)

    if start is None or end is None:
        return "période couverte non enregistrée pour cette édition"
    fenetre = f" — fenêtre {span} h" if span else ""
    return f"couvre {fr_intervalle(jour(start, tz), jour(end, tz))}{fenetre}"


def periode_summary(periode: Periode, bilan: BilanPeriode) -> str:
    """La plage demandée, puis ce qu'elle a vraiment donné ; date seule sur une journée."""
    duree = duree_periode(periode)
    annonce = libelle_periode(periode).capitalize() + (f" — {duree}" if duree else "")
    return (
        f"{annonce} : {bilan.nb_articles} article(s) arrivé(s), "
        f"{bilan.nb_sujets} sujet(s) retenu(s)."
    )


def derniere_edition(
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> str:
    """`Revue #12 du 12/12/2026`, ou le constat qu'aucune édition n'existe encore."""
    eng = target_engine or default_engine
    with Session(eng) as session:
        revue = session.exec(select(RevuePresse).order_by(col(RevuePresse.id).desc())).first()
        if revue is None or revue.id is None:
            return "aucune édition enregistrée à ce jour"
        date_edition = revue.date_edition
        identifiant = revue.id

    return f"Revue #{identifiant} du {date_edition.strftime('%d/%m/%Y')}"
