from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.config import Settings, SourceConfig, ThemeConfig, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.engine import init_db
from press_digest.db.models import (
    OpportuniteCom,
    RawArticle,
    RevuePresse,
    RevueSujet,
    Source,
    Sujet,
    Thematique,
)


@dataclass(frozen=True)
class SeedSync:
    """Bilan d'une synchronisation profil -> base, y compris ce qui n'a pas pu être appliqué."""

    themes_ajoutes: int = 0
    themes_mis_a_jour: int = 0
    sources_ajoutees: int = 0
    sources_mises_a_jour: int = 0
    sources_orphelines: tuple[str, ...] = ()
    conflits_url: tuple[str, ...] = ()


def _sync_themes(session: Session, configs: Sequence[ThemeConfig]) -> tuple[int, int]:
    """Ajoute les codes inconnus et rattrape les libellés modifiés dans le YAML."""
    ajoutés = mis_a_jour = 0
    for cfg in configs:
        existante = session.exec(select(Thematique).where(Thematique.code == cfg.code)).first()
        if existante is None:
            session.add(Thematique(code=cfg.code, libelle=cfg.libelle, perimetre=cfg.perimetre))
            ajoutés += 1
            continue
        if existante.libelle != cfg.libelle or existante.perimetre != cfg.perimetre:
            existante.libelle = cfg.libelle
            existante.perimetre = cfg.perimetre
            session.add(existante)
            mis_a_jour += 1
    return ajoutés, mis_a_jour


def _sync_sources(session: Session, configs: Sequence[SourceConfig]) -> SeedSync:
    """Synchronise les sources sans casser l'historique : une source reconnue est mise à jour.

    L'appariement par `url_flux` seul doublonnait la source dès qu'une URL de flux changeait de
    méthode ou de chemin, et laissait l'ancienne ligne avec ses articles rattachés.
    """
    en_base = session.exec(select(Source)).all()
    par_url = {s.url_flux: s for s in en_base}
    noms = [s.nom for s in en_base]
    # Un nom déclaré deux fois dans la base ne peut pas servir de clé d'appariement
    par_nom = {s.nom: s for s in en_base if noms.count(s.nom) == 1}

    ajoutées = mises_a_jour = 0
    conflits: list[str] = []
    vues_url: set[str] = set()
    vues_nom: set[str] = set()

    for cfg in configs:
        vues_url.add(cfg.url_flux)
        vues_nom.add(cfg.nom)
        occupant = par_url.get(cfg.url_flux)
        cible = (
            occupant if occupant is not None and occupant.nom == cfg.nom else par_nom.get(cfg.nom)
        )

        if cible is None:
            if occupant is not None:
                conflits.append(f"{cfg.nom} (url_flux déjà porté par {occupant.nom})")
                continue
            session.add(
                Source(
                    nom=cfg.nom,
                    categorie=cfg.categorie,
                    methode_collecte=cfg.methode_collecte,
                    url_flux=cfg.url_flux,
                    est_actif=cfg.est_actif,
                )
            )
            session.flush()
            ajoutées += 1
            continue

        url_prise = occupant is not None and occupant.id != cible.id
        if url_prise:
            conflits.append(f"{cfg.nom} (url_flux déjà porté par {occupant.nom})")
        changements = (
            ("url_flux", cfg.url_flux if not url_prise else cible.url_flux),
            ("nom", cfg.nom),
            ("categorie", cfg.categorie),
            ("methode_collecte", cfg.methode_collecte),
            ("est_actif", cfg.est_actif),
        )
        if any(getattr(cible, champ) != valeur for champ, valeur in changements):
            for champ, valeur in changements:
                setattr(cible, champ, valeur)
            session.add(cible)
            session.flush()
            mises_a_jour += 1

    orphelines = tuple(
        sorted(s.nom for s in en_base if s.url_flux not in vues_url and s.nom not in vues_nom)
    )
    return SeedSync(
        sources_ajoutees=ajoutées,
        sources_mises_a_jour=mises_a_jour,
        sources_orphelines=orphelines,
        conflits_url=tuple(conflits),
    )


def seed_from_profile(
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> SeedSync:
    eng = target_engine or default_engine
    cfg = app_settings or settings

    init_db(eng)

    with Session(eng) as session:
        themes_ajoutes, themes_mis_a_jour = _sync_themes(session, cfg.load_themes())
        sources = _sync_sources(session, cfg.load_sources())
        session.commit()

    return SeedSync(
        themes_ajoutes=themes_ajoutes,
        themes_mis_a_jour=themes_mis_a_jour,
        sources_ajoutees=sources.sources_ajoutees,
        sources_mises_a_jour=sources.sources_mises_a_jour,
        sources_orphelines=sources.sources_orphelines,
        conflits_url=sources.conflits_url,
    )


def seed_demo_data(target_engine: Engine | None = None) -> int | None:
    """Injecte une revue de démonstration complète si aucune revue n'existe."""
    eng = target_engine or default_engine

    with Session(eng) as session:
        if session.exec(select(RevuePresse)).first() is not None:
            return None

        themes = session.exec(select(Thematique)).all()
        source = session.exec(select(Source)).first()
        if not themes or source is None or source.id is None:
            return None

        theme_1 = themes[0]
        theme_2 = themes[1] if len(themes) > 1 else themes[0]
        assert theme_1.id is not None and theme_2.id is not None

        sujet_1 = Sujet(
            thematique_id=theme_1.id,
            titre_synthese="Évolution de la natalité : de nouveaux chiffres publiés",
            resume=(
                "Les dernières données démographiques confirment un ralentissement continu "
                "des naissances sur le trimestre écoulé. Plusieurs acteurs soulignent le rôle "
                "du coût du logement et des modes de garde dans les décisions familiales."
            ),
            chiffres_cles="Baisse de 3,2 % sur un an ; 1,62 enfant par femme.",
            impact_cible="Interroge directement l'efficacité des aides à la petite enfance.",
            priorite=1,
            justification_priorite="Données officielles majeures à fort écho médiatique.",
            methodologie="Ensemble des naissances vivantes enregistrées en France métropolitaine, "
            "troisième trimestre ; méthode INSEE usuelle.",
            type_rubrique="etude",
        )
        sujet_2 = Sujet(
            thematique_id=theme_2.id,
            titre_synthese="Pouvoir d'achat : les dépenses contraintes des ménages en hausse",
            resume=(
                "Une note de conjoncture met en évidence la progression des dépenses "
                "d'énergie et d'alimentation dans le budget mensuel des foyers avec enfants."
            ),
            chiffres_cles="+4,1 % sur le panier alimentaire familial en un an.",
            impact_cible="Pèse directement sur le reste à vivre des familles nombreuses.",
            priorite=2,
            justification_priorite="Sujet récurrent à fort impact quotidien.",
            type_rubrique="actu",
        )
        session.add_all([sujet_1, sujet_2])
        session.flush()
        assert sujet_1.id is not None and sujet_2.id is not None

        demo_url = "https://example.org/demo-natalite"
        if session.exec(select(RawArticle).where(RawArticle.url == demo_url)).first() is None:
            session.add(
                RawArticle(
                    source_id=source.id,
                    sujet_id=sujet_1.id,
                    url=demo_url,
                    titre="Note démographique trimestrielle (Démo)",
                    extrait_public="Extrait de démonstration.",
                    date_publication=datetime.now(UTC),
                    statut_traitement="filtre",
                )
            )

        # Fenêtre volontairement de 72h (scénario du lundi) pour visualiser la période couverte
        now = datetime.now(UTC)
        revue = RevuePresse(
            date_edition=date.today(),
            type_edition="manuelle",
            coverage_from=now - timedelta(hours=72),
            coverage_to=now,
        )
        session.add(revue)
        session.flush()
        assert revue.id is not None

        session.add_all(
            [
                RevueSujet(
                    revue_id=revue.id,
                    sujet_id=sujet_1.id,
                    statut_nouveaute="nouveau",
                ),
                RevueSujet(
                    revue_id=revue.id,
                    sujet_id=sujet_2.id,
                    statut_nouveaute="nouveau_developpement",
                ),
                OpportuniteCom(
                    sujet_id=sujet_1.id,
                    format_recommande="communique",
                    angle_editorial="Relier la baisse de la natalité au manque de places en crèche",
                    message_principal="Investir dans la politique familiale est un choix d'avenir.",
                    degre_urgence="Immédiat",
                ),
            ]
        )
        session.commit()
        return revue.id
