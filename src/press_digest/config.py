from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class EditionConfig(BaseModel):
    nom: str
    langue: str = "fr"
    timezone: str = "Europe/Paris"
    # Jours calendaires couverts par une passe : 3 le lundi pour ramasser le week-end
    jours_edition: int = 1
    jours_edition_lundi: int = 3
    memoire_dedup_jours: int = 7
    a_la_une_max: int = 4

    def jours_a_couvrir(self, now: datetime | None = None) -> int:
        """3 jours le lundi (le week-end est tombé entre deux passes), la journée sinon."""
        current = now or datetime.now(UTC)
        return self.jours_edition_lundi if current.weekday() == 0 else self.jours_edition


class AffichageConfig(BaseModel):
    couleur_primaire: str = "#1E3A5F"
    couleur_accent: str = "#C87D28"
    label_impact_cible: str = "Impact"
    label_veille_ecosysteme: str = "Veille écosystème"
    label_rubrique_etudes: str = "Études et chiffres à retenir"
    label_a_la_une: str = "Les informations prioritaires du jour"


class OpportunitesConfig(BaseModel):
    formats_disponibles: list[str]
    libelles_formats: dict[str, str] = Field(default_factory=dict)


class ProfileConfig(BaseModel):
    edition: EditionConfig
    affichage: AffichageConfig
    opportunites_com: OpportunitesConfig


class ThemeConfig(BaseModel):
    code: str
    libelle: str
    perimetre: str


class SourceConfig(BaseModel):
    nom: str
    categorie: Literal["institution", "presse", "ecosysteme"]
    methode_collecte: Literal["rss", "api", "search"]
    url_flux: str
    est_actif: bool = True


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    profile_dir: Path = Path("profiles/example_famille")
    database_url: str = "sqlite:///./veille.db"

    # parler à notre llm
    llm_api_key: str = ""
    llm_base_url: str | None = None
    llm_model: str = "gpt-4o-mini"

    # envoyer récap par mail
    resend_api_key: str = ""
    email_from: str = ""
    email_to: str = ""

    def load_profile_config(self) -> ProfileConfig:
        data = yaml.safe_load((self.profile_dir / "config.yaml").read_text(encoding="utf-8"))
        return ProfileConfig.model_validate(data)

    def load_themes(self) -> list[ThemeConfig]:
        data = yaml.safe_load((self.profile_dir / "themes.yaml").read_text(encoding="utf-8"))
        return [ThemeConfig.model_validate(t) for t in data["thematiques"]]

    def load_sources(self, pattern: str | None = None) -> list[SourceConfig]:
        """Charge les sources du profil, filtrées par sous-chaîne de leur nom si demandée."""
        data = yaml.safe_load((self.profile_dir / "sources.yaml").read_text(encoding="utf-8"))
        sources = data["sources"]
        if pattern is not None:
            recherche = pattern.casefold()
            sources = [s for s in sources if recherche in s["nom"].casefold()]
        return [SourceConfig.model_validate(s) for s in sources]


settings = Settings()
