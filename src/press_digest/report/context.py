"""De quoi est fait un rapport : la période rendue, recomposée depuis les articles en base."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

from sqlmodel import Session, col, select

from press_digest.config import ProfileConfig
from press_digest.db.models import (
    STATUT_BRUT,
    STATUT_ERREUR,
    STATUT_NON_CLASSE,
    STATUTS_NON_ANALYSES,
    OpportuniteCom,
    RawArticle,
    Source,
    Sujet,
    Thematique,
)
from press_digest.opportunites import angle_key, format_label
from press_digest.period import Periode, jour
from press_digest.report.dates import fr_intervalle, libelle_periode, puce_periode

# Date filtrée par la période : la parution (§ 4.B), ou l'arrivée pour « ce que la passe a vu »
Axe = Literal["publication", "collecte"]


@dataclass(frozen=True)
class BilanPeriode:
    """Ce qu'une période a réellement produit : le seuil du « rien sur cette plage » de la CLI."""

    nb_articles: int
    nb_sujets: int
    nb_non_analyses: int = 0


@dataclass(frozen=True)
class EnteteEdition:
    """Ce que le gabarit sait de l'édition affichée : sa date et le libellé de son type."""

    date_edition: date
    type_edition: str


def _hint_rejeu(nb_en_attente: int, nb_en_erreur: int, nb_non_classes: int) -> str:
    """La commande qui ressort les articles manquant : `analyze` seul prend déjà les `brut`."""
    drapeaux = ""
    if nb_en_erreur:
        drapeaux += " --rejouer-erreurs"
    if nb_non_classes:
        drapeaux += " --rejouer-non-classes"
    return f"`press-digest analyze{drapeaux}`"


def _sujets_par_id(session: Session, sujet_ids: Sequence[int]) -> dict[int, Sujet]:
    if not sujet_ids:
        return {}
    return {
        s.id: s
        for s in session.exec(select(Sujet).where(col(Sujet.id).in_(sujet_ids))).all()
        if s.id is not None
    }


def _date_d_axe(art: RawArticle, axe: Axe) -> datetime:
    return art.date_collecte if axe == "collecte" else art.date_publication


def _articles_par_sujet(
    session: Session, sujet_ids: Sequence[int], fenetre: Periode, axe: Axe
) -> dict[int, list[RawArticle]]:
    """Articles listés sous chaque carte, bornés sur la fenêtre et son axe."""
    if not sujet_ids:
        return {}
    articles = session.exec(
        select(RawArticle)
        .where(col(RawArticle.sujet_id).in_(sujet_ids))
        .order_by(col(RawArticle.id))
    ).all()
    groupes: dict[int, list[RawArticle]] = {}
    for art in articles:
        if fenetre.contient(_date_d_axe(art, axe)) and art.sujet_id is not None:
            groupes.setdefault(art.sujet_id, []).append(art)
    return groupes


def _sources_precedentes(
    session: Session, sujet_ids: Sequence[int], debut: datetime
) -> dict[int, list[dict[str, Any]]]:
    """Articles publiés avant la période, groupés par sujet puis par source."""
    if not sujet_ids:
        return {}
    rows = session.exec(
        select(RawArticle, Source)
        .join(Source, col(RawArticle.source_id) == col(Source.id))
        .where(
            col(RawArticle.sujet_id).in_(sujet_ids),
            col(RawArticle.date_publication) < debut,
        )
        .order_by(col(RawArticle.date_publication).desc())
    ).all()
    groupes: dict[int, dict[str, list[dict[str, str]]]] = {}
    for article, source in rows:
        if article.sujet_id is None:
            continue
        date_str = article.date_publication.strftime("%d/%m") if article.date_publication else ""
        groupes.setdefault(article.sujet_id, {}).setdefault(source.nom, []).append(
            {"date": date_str, "titre": article.titre, "url": article.url}
        )
    return {
        sujet_id: [{"name": name, "articles": articles} for name, articles in sources.items()]
        for sujet_id, sources in groupes.items()
    }


def _a_la_une(
    items: dict[int, dict[str, Any]],
    sujets: Sequence[Sujet],
    maximum: int,
    echo_ids: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Sélectionne les infos prioritaires, avec les échos après les sujets neufs si demandé."""
    echo_ids = echo_ids or set()
    a_la_une: list[dict[str, Any]] = []
    for sujet in sorted(sujets, key=lambda s: (s.id in echo_ids, s.priorite, s.id or 0)):
        item = items.get(sujet.id) if sujet.id is not None else None
        if item is None or sujet.priorite > 2 or len(a_la_une) >= maximum:
            continue
        premiere = next(iter(item["sources_grouped"].values()), [])
        article_count = sum(len(articles) for articles in item["sources_grouped"].values())
        a_la_une.append(
            {
                "sujet": sujet,
                "media": next(iter(item["sources_grouped"]), ""),
                "article_count": article_count,
                "date": premiere[0]["date"] if premiere else "",
                # Le filtre de rubrique du rapport s'applique aussi à la une
                "thematique": item["thematique"],
            }
        )
    return a_la_une


_URGENCE_RANK = {"Immédiat": 0, "Cette semaine": 1, "Fond": 2}


def _select_opportunities(opportunites: Sequence[OpportuniteCom]) -> list[OpportuniteCom]:
    groupes: dict[int, list[OpportuniteCom]] = {}
    for opportunity in opportunites:
        groupes.setdefault(opportunity.sujet_id, []).append(opportunity)

    selection: list[OpportuniteCom] = []
    for sujet_id in sorted(groupes):
        angles_vus: set[str] = set()
        retenues = 0
        tries = sorted(
            groupes[sujet_id],
            key=lambda opportunity: (
                _URGENCE_RANK.get(opportunity.degre_urgence, 3),
                -(opportunity.id or 0),
            ),
        )
        for opportunity in tries:
            angle = angle_key(opportunity.angle_editorial)
            if angle in angles_vus:
                continue
            angles_vus.add(angle)
            selection.append(opportunity)
            retenues += 1
            if retenues == 3:
                break
    return selection


def _assemble(
    session: Session,
    profile_cfg: ProfileConfig,
    *,
    entete: EnteteEdition,
    sujets: Sequence[Sujet],
    statut_par_sujet: dict[int, str],
    fenetre: Periode,
    axe: Axe,
    perimetre: Sequence[RawArticle],
    coverage_start: datetime | None,
    coverage_end: datetime | None,
    puce: str,
    titre: str | None,
) -> dict[str, Any]:
    """Le contenu du document : sujets retenus, compteurs et période annoncée."""
    tz = profile_cfg.edition.timezone
    interval = (
        ""
        if coverage_start is None or coverage_end is None
        else fr_intervalle(jour(coverage_start, tz), jour(coverage_end, tz))
    )
    synthese = interval
    if puce:
        synthese += f" → {puce}"
    if axe == "collecte":
        synthese += " · dates de collecte"
    themes = session.exec(select(Thematique)).all()
    theme_map = {t.id: t.libelle for t in themes if t.id is not None}
    all_sources = session.exec(select(Source)).all()
    sources_by_id = {s.id: s.categorie for s in all_sources if s.id is not None}
    sources_name_by_id = {s.id: s.nom for s in all_sources if s.id is not None}

    sujet_ids = [s.id for s in sujets if s.id is not None]
    previous_sources_by_subject = _sources_precedentes(session, sujet_ids, fenetre.start)
    echo_ids = {sujet_id for sujet_id, sources in previous_sources_by_subject.items() if sources}
    articles_par_sujet = _articles_par_sujet(session, sujet_ids, fenetre, axe)
    opps = (
        session.exec(
            select(OpportuniteCom)
            .where(col(OpportuniteCom.sujet_id).in_(sujet_ids))
            .order_by(col(OpportuniteCom.id))
        ).all()
        if sujet_ids
        else []
    )
    opps = _select_opportunities(opps)
    opportunites_config = profile_cfg.opportunites_com
    titres_par_sujet = {s.id: s.titre_synthese for s in sujets if s.id is not None}

    by_theme: dict[str, list[dict[str, Any]]] = {t.libelle: [] for t in themes}
    etudes: list[dict[str, Any]] = []
    veille: list[dict[str, Any]] = []
    nb_sujets = 0
    # P1 d'abord, à priorité égale l'ordre de la base : un récap de semaine se lit par enjeu
    une_seule_fois: dict[int, dict[str, Any]] = {}  # un sujet, une fiche, une rubrique
    for sujet in sorted(sujets, key=lambda s: (s.priorite, s.id or 0)):
        label = theme_map.get(sujet.thematique_id)
        if label is None or sujet.id is None:
            continue
        sources_grouped: dict[str, list[dict[str, str]]] = {}
        for art in articles_par_sujet.get(sujet.id, []):
            nom = sources_name_by_id.get(art.source_id, "Source")
            date_str = art.date_publication.strftime("%d/%m") if art.date_publication else ""
            sources_grouped.setdefault(nom, []).append(
                {"titre": art.titre, "url": art.url, "date": date_str}
            )
        item = {
            "sujet": sujet,
            "sources_grouped": sources_grouped,
            "statut": statut_par_sujet.get(sujet.id, ""),
            "thematique": label,
        }
        # Un sujet ne se raconte qu'une fois (§ 7 du cahier) : les études et la veille associative
        # quittent leur rubrique thématique, elles y laissent leur pastille.
        if sujet.type_rubrique == "etude":
            etudes.append(item)
        elif sujet.type_rubrique == "veille_ecosysteme":
            veille.append(item)
        else:
            by_theme[label].append(item)
        une_seule_fois[sujet.id] = item
        nb_sujets += 1

    a_la_une = _a_la_une(une_seule_fois, sujets, profile_cfg.edition.a_la_une_max)
    a_la_une_navigateur = _a_la_une(
        une_seule_fois, sujets, profile_cfg.edition.a_la_une_max, echo_ids
    )

    opportunites = [
        {
            "opp": opp,
            "sujet_id": opp.sujet_id,
            "sujet_titre": titres_par_sujet.get(opp.sujet_id, ""),
            # Une opportunité se filtre par la thématique du sujet qu'elle prolonge
            "thematique": (une_seule_fois.get(opp.sujet_id) or {}).get("thematique", ""),
            "format_label": format_label(
                opp.format_recommande,
                opportunites_config.formats_disponibles,
                opportunites_config.libelles_formats,
            ),
        }
        for opp in opps
    ]

    stats_by_cat: dict[str, dict[str, int]] = {}
    for art in perimetre:
        cat = sources_by_id.get(art.source_id, "autre")
        bucket = stats_by_cat.setdefault(cat, {"total": 0, "retenus": 0})
        bucket["total"] += 1
        if art.statut_traitement == "filtre":
            bucket["retenus"] += 1

    stats_by_prio: dict[int, int] = {1: 0, 2: 0, 3: 0, 4: 0}
    for sujet in sujets:
        if sujet.priorite in stats_by_prio:
            stats_by_prio[sujet.priorite] += 1

    stats_summary = {
        "total_scannes": len(perimetre),
        "total_retenus": sum(b["retenus"] for b in stats_by_cat.values()),
        "nb_sujets": nb_sujets,
        "par_categorie": stats_by_cat,
        "par_priorite": stats_by_prio,
    }

    nb_en_attente = sum(1 for a in perimetre if a.statut_traitement == STATUT_BRUT)
    nb_en_erreur = sum(1 for a in perimetre if a.statut_traitement == STATUT_ERREUR)
    nb_non_classes = sum(1 for a in perimetre if a.statut_traitement == STATUT_NON_CLASSE)
    # Un papier publié sur la plage et jamais analysé manque autant au lecteur qu'un lot perdu
    nb_non_analyses = nb_en_attente + sum(
        1 for a in perimetre if a.statut_traitement in STATUTS_NON_ANALYSES
    )
    coverage = {
        "synthese": synthese,
        "titre": titre,
        # Seules les sources RSS sont réellement parcourues par le moteur
        "nb_sources": sum(1 for s in all_sources if s.est_actif and s.methode_collecte == "rss"),
        # Un lot perdu, un article oublié ou un rattrapage en attente doivent se voir
        "nb_non_analyses": nb_non_analyses,
        "hint_rejeu": _hint_rejeu(nb_en_attente, nb_en_erreur, nb_non_classes),
    }

    return {
        "revue": entete,
        "by_theme": by_theme,
        "a_la_une": a_la_une,
        "a_la_une_navigateur": a_la_une_navigateur,
        "etudes": etudes,
        "veille": veille,
        "opportunites": opportunites,
        "stats": stats_summary,
        "coverage": coverage,
        "previous_sources_by_subject": previous_sources_by_subject,
        "bilan": BilanPeriode(
            nb_articles=len(perimetre), nb_sujets=nb_sujets, nb_non_analyses=nb_non_analyses
        ),
    }


def payload_navigateur(contexte: dict[str, Any]) -> dict[str, Any]:
    """Payload normalisé pour le rendu navigateur, sans objet ORM ni contenu dupliqué."""
    subjects: list[dict[str, Any]] = []
    sections: list[dict[str, Any]] = []

    def add_subject(item: dict[str, Any], section_id: str) -> dict[str, Any] | None:
        sujet = item["sujet"]
        if sujet.id is None:
            return None
        previous_sources = contexte.get("previous_sources_by_subject", {}).get(sujet.id, [])
        subject = {
            "id": sujet.id,
            "section_id": section_id,
            "title": sujet.titre_synthese,
            "resume": sujet.resume,
            "priority": sujet.priorite,
            "justification": sujet.justification_priorite,
            "figures": sujet.chiffres_cles,
            "impact": sujet.impact_cible,
            "methodology": sujet.methodologie or "",
            "reserves": sujet.reserves or "",
            "status": item["statut"],
            "theme": item["thematique"],
            "sources": [
                {"name": name, "articles": articles}
                for name, articles in item["sources_grouped"].items()
            ],
            "is_echo": bool(previous_sources),
            "previous_sources": previous_sources,
        }
        subjects.append(subject)
        return subject

    for index, (_, items) in enumerate(contexte["by_theme"].items(), start=1):
        section_id = f"theme-{index}"
        subject_ids = []
        for item in items:
            subject = add_subject(item, section_id)
            if subject is not None:
                subject_ids.append(subject["id"])
        sections.append({"id": section_id, "subject_ids": subject_ids})

    for section_id in ("etudes", "veille"):
        subject_ids = []
        for item in contexte[section_id]:
            subject = add_subject(item, section_id)
            if subject is not None:
                subject_ids.append(subject["id"])
        sections.append({"id": section_id, "subject_ids": subject_ids})

    front_page_entries = contexte.get("a_la_une_navigateur", contexte["a_la_une"])
    front_page = [
        {
            "subject_id": entry["sujet"].id,
            "media": entry["media"],
            "article_count": entry["article_count"],
            "date": entry["date"],
            "theme": entry["thematique"],
        }
        for entry in front_page_entries
        if entry["sujet"].id is not None
    ]
    opportunities = [
        {
            "subject_id": entry["sujet_id"],
            "theme": entry["thematique"],
            "format": entry["opp"].format_recommande,
            "format_label": entry["format_label"],
            "angle": entry["opp"].angle_editorial,
            "message": entry["opp"].message_principal,
            "urgency": entry["opp"].degre_urgence,
        }
        for entry in contexte["opportunites"]
    ]
    return {
        "subjects": subjects,
        "sections": sections,
        "front_page": front_page,
        "opportunities": opportunities,
    }


def contexte_periode(
    session: Session, profile_cfg: ProfileConfig, periode: Periode, *, axe: Axe = "publication"
) -> dict[str, Any]:
    """Contexte d'une période : les sujets portés par un article de la plage, sur l'axe choisi."""
    perimetre = [
        a for a in session.exec(select(RawArticle)).all() if periode.contient(_date_d_axe(a, axe))
    ]
    sujet_ids = sorted({a.sujet_id for a in perimetre if a.sujet_id is not None})
    sujets_par_id = _sujets_par_id(session, sujet_ids)
    sujets = [sujets_par_id[i] for i in sujet_ids if i in sujets_par_id]
    une_journee = periode.jours == 1

    return _assemble(
        session,
        profile_cfg,
        entete=EnteteEdition(
            date_edition=jour(periode.start, periode.timezone),
            # Une journée se dit « Édition du … », une plage se dit par ses deux bornes
            type_edition="quotidienne" if une_journee else "periode",
        ),
        sujets=sujets,
        statut_par_sujet={},
        fenetre=periode,
        axe=axe,
        perimetre=perimetre,
        coverage_start=periode.start,
        coverage_end=periode.end,
        puce=puce_periode(periode),
        titre=libelle_periode(periode),
    )
