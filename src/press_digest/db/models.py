from datetime import UTC, date, datetime

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """Fuseau UTC par défaut pour les dates lues sans fuseau (colonnes SQLite historiques)."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


# Fin de course d'un article : `erreur_analyse` et `non_classe` sont explicites pour qu'aucun
# article ne reparte indéfiniment dans les lots d'analyse.
STATUT_BRUT = "brut"
STATUT_FILTRE = "filtre"
STATUT_IGNORE = "ignore"
STATUT_ERREUR = "erreur_analyse"
STATUT_NON_CLASSE = "non_classe"
STATUTS_NON_ANALYSES = (STATUT_ERREUR, STATUT_NON_CLASSE)


class Source(SQLModel, table=True):
    __tablename__ = "sources"

    id: int | None = Field(default=None, primary_key=True)
    nom: str
    categorie: str  # institution | presse | ecosysteme
    methode_collecte: str  # rss | api | search
    url_flux: str = Field(unique=True)
    est_actif: bool = True


class Thematique(SQLModel, table=True):
    __tablename__ = "thematiques"

    id: int | None = Field(default=None, primary_key=True)
    code: str = Field(unique=True, index=True)
    libelle: str
    perimetre: str = ""


class Sujet(SQLModel, table=True):
    __tablename__ = "sujets"

    id: int | None = Field(default=None, primary_key=True)
    thematique_id: int = Field(foreign_key="thematiques.id")
    titre_synthese: str
    resume: str
    chiffres_cles: str = ""
    impact_cible: str = ""
    priorite: int = Field(ge=1, le=4)
    justification_priorite: str = ""
    # Nullable : `ensure_missing_columns` n'ajoute jamais une colonne NOT NULL à une base existante
    methodologie: str | None = None
    reserves: str | None = None
    type_rubrique: str = "actu"  # actu | etude | veille_ecosysteme
    first_seen_at: datetime = Field(default_factory=utcnow)
    last_updated_at: datetime = Field(default_factory=utcnow)


class RawArticle(SQLModel, table=True):
    __tablename__ = "raw_articles"

    id: int | None = Field(default=None, primary_key=True)
    source_id: int = Field(foreign_key="sources.id")
    sujet_id: int | None = Field(default=None, foreign_key="sujets.id")
    url: str = Field(unique=True, index=True)
    titre: str
    extrait_public: str = ""
    date_publication: datetime
    date_collecte: datetime = Field(default_factory=utcnow)
    statut_traitement: str = "brut"  # brut | filtre | ignore


class RevuePresse(SQLModel, table=True):
    __tablename__ = "revues_presse"

    id: int | None = Field(default=None, primary_key=True)
    date_edition: date = Field(index=True)
    # Borne de fin d'une période rendue : `None` sur une journée. Une ligne = une période rendue,
    # la recomposer à l'identique écrase cette ligne.
    date_fin: date | None = None
    type_edition: str = "quotidienne"  # quotidienne (journée) | periode (plage) | manuelle
    # Fenêtre réellement appliquée par la passe d'analyse : trace de la passe, plus la portée du
    # document (celle-ci se lit dans `date_edition` / `date_fin`).
    coverage_from: datetime | None = None
    coverage_to: datetime | None = None
    # Chemin de l'archive HTML, relatif au profil (`data/revues-presse/recap_2026-12-03.html`) :
    # le document ne vit que sur disque. Nullable : `ensure_missing_columns` n'ajoute jamais une
    # colonne NOT NULL à une base existante.
    chemin_fichier: str | None = None
    envoyee_le: datetime | None = None


class RevueSujet(SQLModel, table=True):
    __tablename__ = "revue_sujets"

    revue_id: int = Field(foreign_key="revues_presse.id", primary_key=True)
    sujet_id: int = Field(foreign_key="sujets.id", primary_key=True)
    statut_nouveaute: str = "nouveau"  # nouveau | nouveau_developpement


class OpportuniteCom(SQLModel, table=True):
    __tablename__ = "opportunites_com"

    id: int | None = Field(default=None, primary_key=True)
    sujet_id: int = Field(foreign_key="sujets.id")
    format_recommande: str
    angle_editorial: str
    message_principal: str
    degre_urgence: str
