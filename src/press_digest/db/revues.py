"""La ligne `revues_presse` d'une période : une journée ou une plage, une seule fois."""

from sqlmodel import Session, col, select

from press_digest.db.models import RevuePresse
from press_digest.period import Periode


def ligne_de_periode(session: Session, periode: Periode) -> RevuePresse | None:
    """La ligne qui couvre cette période exacte, s'il y en a déjà une."""
    debut, date_fin = periode.borne_calendaire
    demande = select(RevuePresse).where(RevuePresse.date_edition == debut)
    demande = (
        demande.where(col(RevuePresse.date_fin).is_(None))
        if date_fin is None
        else demande.where(RevuePresse.date_fin == date_fin)
    )
    return session.exec(demande).first()


def nouvelle_ligne_de_periode(session: Session, periode: Periode) -> RevuePresse:
    """La ligne d'une période absente de la base, avec son type lu sur ses bornes.

    `quotidienne` sur une journée (le gabarit dira « Édition du … »), `periode` sur une plage
    (il dira les deux dates).
    """
    debut, date_fin = periode.borne_calendaire
    revue = RevuePresse(
        date_edition=debut,
        date_fin=date_fin,
        type_edition="periode" if date_fin is not None else "quotidienne",
    )
    session.add(revue)
    session.flush()
    return revue
