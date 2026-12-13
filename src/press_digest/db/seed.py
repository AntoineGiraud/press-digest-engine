from datetime import UTC, date, datetime, timedelta

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.config import Settings, settings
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


def seed_from_profile(
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> tuple[int, int]:
    eng = target_engine or default_engine
    cfg = app_settings or settings

    init_db(eng)

    themes_added = 0
    sources_added = 0

    with Session(eng) as session:
        existing_theme_codes = set(session.exec(select(Thematique.code)).all())
        for t in cfg.load_themes():
            if t.code not in existing_theme_codes:
                session.add(Thematique(code=t.code, libelle=t.libelle, perimetre=t.perimetre))
                themes_added += 1

        existing_source_urls = set(session.exec(select(Source.url_flux)).all())
        for s in cfg.load_sources():
            if s.url_flux not in existing_source_urls:
                session.add(
                    Source(
                        nom=s.nom,
                        categorie=s.categorie,
                        methode_collecte=s.methode_collecte,
                        url_flux=s.url_flux,
                        est_actif=s.est_actif,
                    )
                )
                sources_added += 1

        session.commit()

    return themes_added, sources_added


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
                    est_prioritaire_jour=True,
                ),
                RevueSujet(
                    revue_id=revue.id,
                    sujet_id=sujet_2.id,
                    statut_nouveaute="nouveau_developpement",
                    est_prioritaire_jour=False,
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
