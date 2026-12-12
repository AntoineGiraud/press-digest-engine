from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.config import Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.engine import init_db
from press_digest.db.models import Source, Thematique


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
