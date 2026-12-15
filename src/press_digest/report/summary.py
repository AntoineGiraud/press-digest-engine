"""Les lignes que la CLI affiche sur une période rendue : ce qu'elle couvre, en une phrase."""

from datetime import date

from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from press_digest.db.engine import engine as default_engine
from press_digest.db.models import RevuePresse
from press_digest.period import Periode
from press_digest.report.context import Axe, BilanPeriode
from press_digest.report.dates import duree_periode, fr_intervalle, libelle_periode


def coverage_summary(revue_id: int, target_engine: Engine | None = None) -> str:
    """La portée d'une ligne, en jours : `couvre le 12 déc. 2026` ou `couvre du 12 au 14 déc.`."""
    eng = target_engine or default_engine
    with Session(eng) as session:
        revue = session.get(RevuePresse, revue_id)
        if revue is None:
            return "période couverte indisponible (édition inconnue)"
        debut, fin = revue.date_edition, revue.date_fin or revue.date_edition

    return f"couvre {fr_intervalle(debut, fin)}"


def periode_summary(periode: Periode, bilan: BilanPeriode, *, axe: Axe = "publication") -> str:
    """La plage demandée, puis ce qu'elle a vraiment donné ; date seule sur une journée."""
    duree = duree_periode(periode)
    annonce = libelle_periode(periode).capitalize() + (f" — {duree}" if duree else "")
    nes = "arrivé(s)" if axe == "collecte" else "publié(s)"
    return (
        f"{annonce} : {bilan.nb_articles} article(s) {nes}, {bilan.nb_sujets} sujet(s) retenu(s)."
    )


def derniere_periode_rendue(
    target_engine: Engine | None = None,
) -> tuple[date, date | None] | None:
    """Les bornes de la dernière ligne enregistrée, pour proposer de la recomposer."""
    eng = target_engine or default_engine
    with Session(eng) as session:
        revue = session.exec(
            select(RevuePresse).order_by(
                col(RevuePresse.date_edition).desc(), col(RevuePresse.id).desc()
            )
        ).first()
        return None if revue is None else (revue.date_edition, revue.date_fin)
