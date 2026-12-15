"""De quoi est fait un rapport : à partir d'une édition publiée ou d'une période choisie."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlmodel import Session, col, select

from press_digest.config import ProfileConfig
from press_digest.db.models import (
    STATUT_ERREUR,
    STATUT_NON_CLASSE,
    OpportuniteCom,
    RawArticle,
    RevuePresse,
    RevueSujet,
    Source,
    Sujet,
    Thematique,
    as_utc,
)
from press_digest.period import Periode, jour
from press_digest.report.dates import fr_date_courte, fr_intervalle, libelle_periode, puce_periode


@dataclass(frozen=True)
class BilanPeriode:
    """Ce qu'une période a réellement produit : le seuil du « rien sur cette plage » de la CLI."""

    nb_articles: int
    nb_sujets: int


@dataclass(frozen=True)
class EnteteEdition:
    """Ce que le gabarit sait de l'édition affichée : sa date et le libellé de son type."""

    date_edition: date
    type_edition: str


def _heures(start: datetime, end: datetime) -> int:
    return round((as_utc(end) - as_utc(start)).total_seconds() / 3600)


def _hint_rejeu(nb_en_erreur: int, nb_non_classes: int) -> str:
    """La commande exacte qui ressort les articles manquant au rapport."""
    commandes = []
    if nb_en_erreur:
        commandes.append("`press-digest analyze --rejouer-erreurs`")
    if nb_non_classes:
        commandes.append("`press-digest analyze --rejouer-non-classes`")
    return " puis ".join(commandes)


def _sujets_par_id(session: Session, sujet_ids: Sequence[int]) -> dict[int, Sujet]:
    if not sujet_ids:
        return {}
    return {
        s.id: s
        for s in session.exec(select(Sujet).where(col(Sujet.id).in_(sujet_ids))).all()
        if s.id is not None
    }


def _bornes(
    articles: Sequence[RawArticle], start: datetime | None, end: datetime | None
) -> list[RawArticle] | None:
    """Sous-ensemble collecté dans la fenêtre ; `None` quand l'édition n'a pas de fenêtre connue."""
    if start is None or end is None:
        return None
    low, high = as_utc(start), as_utc(end)
    return [a for a in articles if low <= as_utc(a.date_collecte) <= high]


def _articles_par_sujet(
    session: Session, sujet_ids: Sequence[int], fenetre: Periode | None
) -> dict[int, list[RawArticle]]:
    """Articles listés sous chaque carte, bornés sur la fenêtre quand le rapport en a une."""
    if not sujet_ids:
        return {}
    articles = session.exec(
        select(RawArticle)
        .where(col(RawArticle.sujet_id).in_(sujet_ids))
        .order_by(col(RawArticle.id))
    ).all()
    groupes: dict[int, list[RawArticle]] = {}
    for art in articles:
        if fenetre is not None and not fenetre.contient(art.date_collecte):
            continue
        if art.sujet_id is not None:
            groupes.setdefault(art.sujet_id, []).append(art)
    return groupes


def _a_la_une(
    items: dict[int, dict[str, Any]], sujets: Sequence[Sujet], maximum: int
) -> list[dict[str, Any]]:
    """Les infos prioritaires du jour : une sélection d'affichage, pas une décision du modèle."""
    a_la_une: list[dict[str, Any]] = []
    for sujet in sorted(sujets, key=lambda s: (s.priorite, s.id or 0)):
        item = items.get(sujet.id) if sujet.id is not None else None
        if item is None or sujet.priorite > 2 or len(a_la_une) >= maximum:
            continue
        premiere = next(iter(item["sources_grouped"].values()), [])
        a_la_une.append(
            {
                "sujet": sujet,
                "media": next(iter(item["sources_grouped"]), ""),
                "date": premiere[0]["date"] if premiere else "",
                # Le filtre de rubrique du rapport s'applique aussi à la une
                "thematique": item["thematique"],
            }
        )
    return a_la_une


def _assemble(
    session: Session,
    profile_cfg: ProfileConfig,
    *,
    entete: EnteteEdition,
    sujets: Sequence[Sujet],
    statut_par_sujet: dict[int, str],
    fenetre: Periode | None,
    perimetre: Sequence[RawArticle],
    scope: str,
    coverage_start: datetime | None,
    coverage_end: datetime | None,
    puce: str,
    titre: str | None,
) -> dict[str, Any]:
    """Un assemblage pour les deux modes : sujets retenus, compteurs et période annoncée."""
    tz = profile_cfg.edition.timezone
    interval = (
        ""
        if coverage_start is None or coverage_end is None
        else fr_intervalle(jour(coverage_start, tz), jour(coverage_end, tz))
    )
    synthese = interval
    if puce:
        synthese += f" → {puce}"
    themes = session.exec(select(Thematique)).all()
    theme_map = {t.id: t.libelle for t in themes if t.id is not None}
    all_sources = session.exec(select(Source)).all()
    sources_by_id = {s.id: s.categorie for s in all_sources if s.id is not None}
    sources_name_by_id = {s.id: s.nom for s in all_sources if s.id is not None}

    sujet_ids = [s.id for s in sujets if s.id is not None]
    articles_par_sujet = _articles_par_sujet(session, sujet_ids, fenetre)
    opps = (
        session.exec(
            select(OpportuniteCom)
            .where(col(OpportuniteCom.sujet_id).in_(sujet_ids))
            .order_by(col(OpportuniteCom.id))
        ).all()
        if sujet_ids
        else []
    )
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

    opportunites = [
        {
            "opp": opp,
            "sujet_id": opp.sujet_id,
            "sujet_titre": titres_par_sujet.get(opp.sujet_id, ""),
            # Une opportunité se filtre par la thématique du sujet qu'elle prolonge
            "thematique": (une_seule_fois.get(opp.sujet_id) or {}).get("thematique", ""),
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
        "scope": scope,
    }

    nb_en_erreur = sum(1 for a in perimetre if a.statut_traitement == STATUT_ERREUR)
    nb_non_classes = sum(1 for a in perimetre if a.statut_traitement == STATUT_NON_CLASSE)
    coverage = {
        "synthese": synthese,
        "titre": titre,
        # Seules les sources RSS sont réellement parcourues par le moteur
        "nb_sources": sum(1 for s in all_sources if s.est_actif and s.methode_collecte == "rss"),
        # Un lot perdu ou un article oublié par le modèle doit se voir dans le rapport
        "nb_non_analyses": nb_en_erreur + nb_non_classes,
        "hint_rejeu": _hint_rejeu(nb_en_erreur, nb_non_classes),
    }

    return {
        "revue": entete,
        "by_theme": by_theme,
        "a_la_une": a_la_une,
        "etudes": etudes,
        "veille": veille,
        "opportunites": opportunites,
        "stats": stats_summary,
        "coverage": coverage,
        "bilan": BilanPeriode(nb_articles=len(perimetre), nb_sujets=nb_sujets),
    }


def contexte_edition(
    session: Session, profile_cfg: ProfileConfig, revue: RevuePresse
) -> dict[str, Any]:
    """Contexte d'une édition publiée : ses sujets à elle, tels qu'au moment de la publication."""
    liens = session.exec(select(RevueSujet).where(RevueSujet.revue_id == revue.id)).all()
    statut_par_sujet = {lien.sujet_id: lien.statut_nouveaute for lien in liens}
    sujets_par_id = _sujets_par_id(session, [lien.sujet_id for lien in liens])
    sujets = [sujets_par_id[lien.sujet_id] for lien in liens if lien.sujet_id in sujets_par_id]

    tous = session.exec(select(RawArticle)).all()
    # Un second `analyze` le même jour élargit la fenêtre : les compteurs suivent cette fenêtre
    perimetre = _bornes(tous, revue.coverage_from, revue.coverage_to)
    scope = "edition" if perimetre is not None else "base"
    puce = (
        ""
        if revue.coverage_from is None or revue.coverage_to is None
        else f"{_heures(revue.coverage_from, revue.coverage_to)} h"
    )

    return _assemble(
        session,
        profile_cfg,
        entete=EnteteEdition(date_edition=revue.date_edition, type_edition=revue.type_edition),
        sujets=sujets,
        statut_par_sujet=statut_par_sujet,
        fenetre=None,
        perimetre=perimetre if perimetre is not None else tous,
        scope=scope,
        coverage_start=revue.coverage_from,
        coverage_end=revue.coverage_to,
        puce=puce,
        titre=fr_date_courte(revue.date_edition),
    )


def contexte_periode(
    session: Session, profile_cfg: ProfileConfig, periode: Periode
) -> dict[str, Any]:
    """Contexte d'une période : les sujets portés par au moins un article arrivé dans la plage."""
    perimetre = [
        a for a in session.exec(select(RawArticle)).all() if periode.contient(a.date_collecte)
    ]
    sujet_ids = sorted({a.sujet_id for a in perimetre if a.sujet_id is not None})
    sujets_par_id = _sujets_par_id(session, sujet_ids)
    sujets = [sujets_par_id[i] for i in sujet_ids if i in sujets_par_id]

    return _assemble(
        session,
        profile_cfg,
        entete=EnteteEdition(
            date_edition=jour(periode.end, periode.timezone), type_edition="periode"
        ),
        sujets=sujets,
        statut_par_sujet={},
        fenetre=periode,
        perimetre=perimetre,
        scope="periode",
        coverage_start=periode.start,
        coverage_end=periode.end,
        puce=puce_periode(periode),
        titre=libelle_periode(periode),
    )
