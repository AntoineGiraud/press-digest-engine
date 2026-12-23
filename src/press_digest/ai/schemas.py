from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field


class OpportuniteOutput(BaseModel):
    format_recommande: str
    angle_editorial: str
    message_principal: str
    degre_urgence: Literal["Immédiat", "Cette semaine", "Fond"]


class SujetOutput(BaseModel):
    raw_article_ids: list[int] = Field(description="IDs des articles bruts regroupés dans ce sujet")
    thematique_code: str = Field(description="Code exact d'une thématique du profil")
    titre_synthese: str
    resume: str = Field(description="Résumé journalistique de 5 à 10 lignes")
    chiffres_cles: str = Field(default="", description="Chiffres sourcés extraits des articles")
    impact_cible: str = Field(description="Pourquoi ce sujet concerne le public cible")
    methodologie: str = Field(
        default="",
        description="Étude, rapport ou publication statistique : population étudiée, échantillon et"
        " période, tels qu'énoncés dans l'extrait. Vide s'ils n'y figurent pas.",
    )
    reserves: str = Field(
        default="",
        description="Information non confirmée ou contradictoire entre les sources, sinon vide.",
    )
    priorite: int = Field(ge=1, le=4)
    justification_priorite: str
    type_rubrique: Literal["actu", "etude", "veille_ecosysteme"] = "actu"
    statut_nouveaute: Literal["nouveau", "nouveau_developpement"] = "nouveau"
    sujet_existant_id: int | None = Field(
        default=None,
        description="ID du sujet récent s'il s'agit d'un nouveau développement, sinon null",
    )
    opportunites: list[OpportuniteOutput] = Field(default_factory=list)


class DigestOutput(BaseModel):
    sujets: list[SujetOutput]
    articles_ignores_ids: list[int] = Field(
        default_factory=list,
        description="IDs des articles hors sujet, doublons sans nouveauté ou marronniers",
    )


def valider_formats_opportunites(digest: DigestOutput, formats_disponibles: Sequence[str]) -> None:
    """Refuse les formats d’opportunité absents de la configuration du profil."""
    autorises = set(formats_disponibles)
    for sujet in digest.sujets:
        for opportunite in sujet.opportunites:
            if opportunite.format_recommande not in autorises:
                raise ValueError(
                    f"Format d'opportunité invalide : {opportunite.format_recommande!r}. "
                    f"Formats autorisés : {', '.join(formats_disponibles)}."
                )
