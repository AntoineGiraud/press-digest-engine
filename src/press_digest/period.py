"""La période couverte par une passe : une grammaire de fenêtre commune à collecte et rendu."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from press_digest.config import EditionConfig
from press_digest.db.models import as_utc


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


@dataclass(frozen=True)
class Periode:
    """Plage bornée dans le fuseau de l'édition, stockée en UTC : ce que couvre une passe."""

    start: datetime
    end: datetime
    timezone: str = "UTC"

    @classmethod
    def derniers_jours(cls, nb_jours: int, timezone: str, now: datetime | None = None) -> "Periode":
        """Les N derniers jours calendaires du fuseau, bornés à `now`."""
        if nb_jours < 1:
            msg = "Une période doit couvrir au moins 1 jour."
            raise ValueError(msg)
        current = now or datetime.now(UTC)
        return cls(
            start=minuit_jour(jour(current, timezone) - timedelta(days=nb_jours - 1), timezone),
            end=as_utc(current),
            timezone=timezone,
        )

    @classmethod
    def fenetre_edition(cls, edition: EditionConfig, now: datetime | None = None) -> "Periode":
        """La fenêtre glissante de l'édition : 24 h, 72 h le lundi — pas des jours calendaires."""
        current = now or datetime.now(UTC)
        heures = edition.fenetre_heures(current)
        return cls(start=current - timedelta(hours=heures), end=current, timezone=edition.timezone)

    @classmethod
    def entre_dates(cls, debut: date, fin: date, timezone: str) -> "Periode":
        """Dates inclusives : `fin` court jusqu'à la dernière seconde de sa journée locale."""
        if fin < debut:
            msg = f"Période inversée : {fin} est avant {debut}."
            raise ValueError(msg)
        return cls(
            start=minuit_jour(debut, timezone), end=fin_jour(fin, timezone), timezone=timezone
        )

    @property
    def jours(self) -> int:
        """Jours calendaires touchés dans le fuseau, jamais la durée convertie en heures."""
        return (jour(self.end, self.timezone) - jour(self.start, self.timezone)).days + 1

    @property
    def heures(self) -> int:
        """Heures réellement couvertes : une édition de 72 h ne se dit pas « 3 jours »."""
        return round((as_utc(self.end) - as_utc(self.start)).total_seconds() / 3600)

    def contient(self, value: datetime | None) -> bool:
        if value is None:
            return False
        return as_utc(self.start) <= as_utc(value) <= as_utc(self.end)
