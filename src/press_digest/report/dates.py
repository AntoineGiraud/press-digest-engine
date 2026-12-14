"""Formats FR du rapport et ce qu'une période a à dire d'elle-même, sans la locale de l'hôte."""

from datetime import date, datetime

from press_digest.period import Periode, jour

MOIS_COURTS = (
    "janv.",
    "févr.",
    "mars",
    "avr.",
    "mai",
    "juin",
    "juil.",
    "août",
    "sept.",
    "oct.",
    "nov.",
    "déc.",
)


def fr_date(value: datetime | date | None) -> str:
    """Date numérique : `strftime('%A')` et `'%B'` dépendent de la locale de l'hôte."""
    return value.strftime("%d/%m/%Y") if value else ""


def fr_datetime(value: datetime | None) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else ""


def fr_date_courte(value: datetime | date | None) -> str:
    """`1er déc. 2026` : jamais `%b`, dont la locale de l'hôte décide (« Dec » sur un runner)."""
    if not value:
        return ""
    quantieme = "1er" if value.day == 1 else str(value.day)
    return f"{quantieme} {MOIS_COURTS[value.month - 1]} {value.year}"


def fr_intervalle(debut: date | None, fin: date | None) -> str:
    """`du 8 au 14 déc. 2026`, `le 3 déc. 2026` ; année répétée seulement si elle change."""
    if debut is None or fin is None:
        return ""
    if debut == fin:
        return f"le {fr_date_courte(debut)}"
    if debut.year != fin.year:
        return f"du {fr_date_courte(debut)} au {fr_date_courte(fin)}"
    debut_quant = "1er" if debut.day == 1 else str(debut.day)
    if debut.month == fin.month:
        return f"du {debut_quant} au {fr_date_courte(fin)}"
    return f"du {debut_quant} {MOIS_COURTS[debut.month - 1]} au {fr_date_courte(fin)}"


def libelle_periode(periode: Periode) -> str:
    """`du 8 au 14 déc. 2026`, `le 3 déc. 2026` : une journée ne se dit pas en plage."""
    return fr_intervalle(jour(periode.start, periode.timezone), jour(periode.end, periode.timezone))


def duree_periode(periode: Periode) -> str:
    """Vide sur une journée : la date l'a déjà dit, la durée ferait double emploi."""
    jours = periode.jours
    return "" if jours < 2 else f"{jours} jours"


def puce_periode(periode: Periode) -> str:
    """La puce de l'en-tête : `7 j` sur une plage, rien sur une journée."""
    return "" if periode.jours < 2 else f"{periode.jours} j"


def nom_fichier_periode(periode: Periode) -> str:
    """Nom d'archive : la date seule sur une journée, les deux bornes sur une plage."""
    debut, fin = jour(periode.start, periode.timezone), jour(periode.end, periode.timezone)
    return f"recap_{debut}.html" if debut == fin else f"recap_{debut}_au_{fin}.html"
