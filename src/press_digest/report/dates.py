"""Formats et bornes de dates du rapport, sans laisser la locale de l'hôte dans le HTML."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from press_digest.db.models import as_utc


def fr_date(value: datetime | date | None) -> str:
    """Date numérique : `strftime('%A')` et `'%B'` dépendent de la locale de l'hôte."""
    return value.strftime("%d/%m/%Y") if value else ""


def fr_datetime(value: datetime | None) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else ""


def zone(nom: str) -> ZoneInfo:
    try:
        return ZoneInfo(nom)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def local(value: datetime | None, nom_zone: str) -> datetime | None:
    return as_utc(value).astimezone(zone(nom_zone)) if value is not None else None


def jour(value: datetime, nom_zone: str) -> date:
    """Jour calendaire dans le fuseau de l'édition : ce que le lecteur voit dans l'en-tête."""
    return as_utc(value).astimezone(zone(nom_zone)).date()


def minuit_jour(jour_cible: date, nom_zone: str) -> datetime:
    """Début de journée calendaire dans le fuseau du profil, ramenée en UTC."""
    return datetime.combine(jour_cible, time.min, tzinfo=zone(nom_zone)).astimezone(UTC)


def fin_jour(jour_cible: date, nom_zone: str) -> datetime:
    """Dernière seconde de la journée : une date de fin demandée à la CLI est inclusive."""
    return minuit_jour(jour_cible + timedelta(days=1), nom_zone) - timedelta(seconds=1)
