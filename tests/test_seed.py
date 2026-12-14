from datetime import UTC, datetime
from typing import Literal

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.config import Settings, SourceConfig, ThemeConfig
from press_digest.db.models import RawArticle, Source, Thematique
from press_digest.db.seed import _sync_sources, _sync_themes, seed_from_profile


def _source(nom: str, url: str, methode: Literal["rss", "api", "search"] = "rss") -> SourceConfig:
    return SourceConfig(
        nom=nom, categorie="presse", methode_collecte=methode, url_flux=url, est_actif=True
    )


def test_deux_seeds_consecutifs_ne_rien_changer(
    in_memory_engine: Engine, app_settings: Settings
) -> None:
    premier = seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    second = seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)

    assert premier.sources_ajoutees > 0
    assert second.sources_ajoutees == 0
    assert second.sources_mises_a_jour == 0
    assert second.themes_ajoutes == 0 and second.themes_mis_a_jour == 0
    assert second.sources_orphelines == ()


def test_une_url_de_flux_qui_change_ne_duplique_pas_la_source(
    in_memory_engine: Engine,
) -> None:
    """Cas réel : passer une source de `site:...` a son vrai flux doit garder son historique."""
    with Session(in_memory_engine) as session:
        _sync_sources(session, [_source("DREES", "site:drees.example.fr/publications")])
        session.commit()
        source = session.exec(select(Source)).first()
        assert source is not None and source.id is not None
        session.add(
            RawArticle(
                source_id=source.id,
                url="https://drees.example.fr/etude-1",
                titre="Étude 1",
                extrait_public="Extrait",
                date_publication=datetime(2026, 12, 1, tzinfo=UTC),
                statut_traitement="filtre",
            )
        )
        session.commit()
        id_source = source.id

    with Session(in_memory_engine) as session:
        bilan = _sync_sources(session, [_source("DREES", "https://drees.example.fr/rss.xml")])
        session.commit()

        sources = session.exec(select(Source)).all()
        assert bilan.sources_ajoutees == 0
        assert bilan.sources_mises_a_jour == 1
        assert len(sources) == 1
        assert sources[0].url_flux == "https://drees.example.fr/rss.xml"

        article = session.exec(select(RawArticle)).first()
        assert article is not None
        assert article.source_id == id_source  # l'historique suit la source renommee


def test_une_source_retiree_du_profil_est_signalee_sans_etre_supprimee(
    in_memory_engine: Engine,
) -> None:
    """La base tient des articles rattachés : une source retirée du YAML est montree, pas tuee."""
    with Session(in_memory_engine) as session:
        _sync_sources(session, [_source("Gardée", "https://a.example.fr/rss")])
        session.add(
            Source(
                nom="Abandonnée",
                categorie="presse",
                methode_collecte="rss",
                url_flux="https://b.example.fr/rss",
            )
        )
        session.commit()

    with Session(in_memory_engine) as session:
        bilan = _sync_sources(session, [_source("Gardée", "https://a.example.fr/rss")])
        session.commit()

        assert bilan.sources_orphelines == ("Abandonnée",)
        assert len(session.exec(select(Source)).all()) == 2


def test_un_url_de_flux_deja_prise_ne_ecrase_pas_la_source_voisine(
    in_memory_engine: Engine,
) -> None:
    with Session(in_memory_engine) as session:
        _sync_sources(session, [_source("En place", "https://ok.example.fr/rss")])
        session.commit()

    with Session(in_memory_engine) as session:
        bilan = _sync_sources(
            session,
            [
                _source("En place", "https://ok.example.fr/rss"),
                _source("Arrivante", "https://ok.example.fr/rss"),
            ],
        )
        session.commit()

        assert bilan.sources_ajoutees == 0
        assert bilan.conflits_url == ("Arrivante (url_flux déjà porté par En place)",)
        assert len(session.exec(select(Source)).all()) == 1


def test_un_libelle_de_thematique_modifie_est_rattrape(in_memory_engine: Engine) -> None:
    with Session(in_memory_engine) as session:
        _sync_themes(session, [ThemeConfig(code="famille", libelle="Famille", perimetre="A")])
        session.commit()

    with Session(in_memory_engine) as session:
        ajoutés, mis_a_jour = _sync_themes(
            session, [ThemeConfig(code="famille", libelle="Famille & société", perimetre="A")]
        )
        session.commit()

        assert (ajoutés, mis_a_jour) == (0, 1)
        theme = session.exec(select(Thematique)).first()
        assert theme is not None and theme.libelle == "Famille & société"


def test_le_bilan_reflete_le_profil_actif(in_memory_engine: Engine, app_settings: Settings) -> None:
    bilan = seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)

    assert bilan.themes_ajoutes == 6
    assert bilan.sources_ajoutees == 5
    assert bilan.sources_mises_a_jour == 0
