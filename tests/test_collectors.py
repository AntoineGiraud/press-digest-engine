from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.collectors.rss import CollectionProgress, collect_rss_sources
from press_digest.config import Settings
from press_digest.db.models import RawArticle, Source
from press_digest.db.seed import seed_from_profile


def _fenetre(now: datetime) -> datetime:
    """Basse de 24 h ancrée sur `now` : le collecteur ne connaît plus que des bornes."""
    return now - timedelta(hours=24)


def _feed(entries: list[tuple[str, datetime]], marker: str) -> SimpleNamespace:
    """Flux RSS minimal ; `marker` rend les URL uniques, la dédup se fait par URL."""
    items = "".join(
        f"<item><title>Titre {i}</title><link>https://example.org/{marker}-{i}</link>"
        f"<pubDate>{format_datetime(pub, usegmt=True)}</pubDate>"
        f"<summary>Resume {i}</summary></item>"
        for i, (_, pub) in enumerate(entries)
    )
    xml = f"<rss version='2.0'><channel>{items}</channel></rss>"
    return SimpleNamespace(text=xml, raise_for_status=lambda: None)


def test_la_collecte_restitue_sa_fenetre_appliquee(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    now = datetime.now(UTC)
    reponses: dict[str, Any] = {}

    def fake_get(url: str, **kwargs: Any) -> SimpleNamespace:
        return reponses[url]

    monkeypatch.setattr("press_digest.collectors.rss.httpx.get", fake_get)

    with Session(in_memory_engine) as session:
        rss_sources = session.exec(select(Source).where(Source.methode_collecte == "rss")).all()
        assert len(rss_sources) >= 2
        for source in rss_sources:
            assert source.url_flux is not None
            flux = _feed([("recent", now - timedelta(hours=2))], f"s{source.id}")
            reponses[source.url_flux] = flux
            reponses[f"{source.url_flux}?paged=2"] = flux

    progress: list[CollectionProgress] = []
    report = collect_rss_sources(
        target_engine=in_memory_engine,
        window_start=_fenetre(now),
        extract_full_text=False,
        progress_callback=progress.append,
    )

    # La basse vient de l'appelant, le haut de l'instant du collecteur : microsecondes d'écart
    delta = report.window_end - report.window_start
    assert timedelta(hours=24) <= delta <= timedelta(hours=24, seconds=5)
    # Chaque flux RSS du profil a fourni son article récent
    assert report.added == len(rss_sources)
    terminees = [event for event in progress if event.source_done]
    assert len(terminees) == len(rss_sources)
    assert [event.completed_sources for event in terminees] == list(range(1, len(rss_sources) + 1))
    with Session(in_memory_engine) as session:
        article = session.exec(select(RawArticle)).first()
        assert article is not None
        # `date_collecte` est postérieure à l'instant de fenêtre (microsecondes) : la borne haute de
        # l'édition est posée à la fin de l'analyse, pas à l'instant de collecte.
        assert report.window_start <= article.date_collecte
        assert report.window_start <= article.date_publication <= report.window_end


def test_le_rattrapage_dit_jusqu_ou_les_flux_remontent(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un flux n'expose que ses dernières entrées : `--from` plus loin rapporte rien, ça se dit."""
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    maintenant = datetime.now(UTC).replace(microsecond=0)
    profondeur = maintenant - timedelta(hours=48)
    reponses: dict[str, Any] = {}

    def fake_get(url: str, **kwargs: Any) -> SimpleNamespace:
        return reponses[url]

    monkeypatch.setattr("press_digest.collectors.rss.httpx.get", fake_get)

    with Session(in_memory_engine) as session:
        rss_sources = session.exec(select(Source).where(Source.methode_collecte == "rss")).all()
        for source in rss_sources:
            assert source.url_flux is not None
            flux = _feed(
                [("recent", maintenant - timedelta(hours=2)), ("ancien", profondeur)],
                f"s{source.id}",
            )
            reponses[source.url_flux] = flux
            reponses[f"{source.url_flux}?paged=2"] = flux

    report = collect_rss_sources(
        target_engine=in_memory_engine,
        window_start=maintenant - timedelta(days=30),
        extract_full_text=False,
    )

    assert report.added == 2 * len(rss_sources)
    # La borne la plus profonde vue dans les flux, pas celle qui avait ete demandee
    assert report.entree_la_plus_ancienne == profondeur
    assert profondeur > report.window_start


def test_un_flux_hors_fenetre_ne_collecte_rien(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    now = datetime.now(UTC)
    reponses: dict[str, Any] = {}

    def fake_get(url: str, **kwargs: Any) -> SimpleNamespace:
        return reponses[url]

    monkeypatch.setattr("press_digest.collectors.rss.httpx.get", fake_get)

    with Session(in_memory_engine) as session:
        rss_sources = session.exec(select(Source).where(Source.methode_collecte == "rss")).all()
        for source in rss_sources:
            assert source.url_flux is not None
            reponses[source.url_flux] = _feed(
                [("ancien", now - timedelta(hours=48))], f"s{source.id}"
            )

    report = collect_rss_sources(
        target_engine=in_memory_engine,
        window_start=_fenetre(now),
        extract_full_text=False,
    )

    assert report.added == 0
    assert report.skipped == len(rss_sources)


def test_sources_et_pagination_limitent_la_collecte(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    maintenant = datetime.now(UTC).replace(microsecond=0)
    with Session(in_memory_engine) as session:
        source = session.exec(select(Source).where(Source.nom == "DREES")).one()
        assert source.url_flux is not None
        source_id = source.id
        base = source.url_flux
        page2 = f"{base}?paged=2"
        reponses = {
            base: _feed([("recent", maintenant - timedelta(hours=2))], "p1"),
            page2: _feed(
                [
                    ("old", maintenant - timedelta(days=2)),
                    ("too-old", maintenant - timedelta(days=10)),
                ],
                "p2",
            ),
        }

    appels: list[str] = []
    progress: list[CollectionProgress] = []

    def fake_get(url: str, **kwargs: Any) -> SimpleNamespace:
        assert progress[0].total_sources == 1
        appels.append(url)
        return reponses[url]

    monkeypatch.setattr("press_digest.collectors.rss.httpx.get", fake_get)
    report = collect_rss_sources(
        target_engine=in_memory_engine,
        window_start=maintenant - timedelta(days=3),
        extract_full_text=False,
        source_noms=("DREES",),
        progress_callback=progress.append,
    )

    assert report.added == 2
    assert appels == [base, page2]
    assert progress[0].current_source is None
    assert {event.current_page for event in progress if event.current_page is not None} == {1, 2}
    terminees = [event for event in progress if event.source_done]
    assert len(terminees) == 1
    assert terminees[0].completed_sources == 1
    assert terminees[0].added == 2
    assert terminees[0].skipped == 1
    assert not terminees[0].source_failed
    with Session(in_memory_engine) as session:
        articles = session.exec(select(RawArticle)).all()
        assert len(articles) == 2
        assert {article.source_id for article in articles} == {source_id}


def test_une_source_en_erreur_termine_sa_progression(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    with Session(in_memory_engine) as session:
        source = session.exec(select(Source).where(Source.nom == "DREES")).one()
        nom_source = source.nom

    def fake_get(url: str, **kwargs: Any) -> SimpleNamespace:
        raise httpx.HTTPError("flux indisponible")

    monkeypatch.setattr("press_digest.collectors.rss.httpx.get", fake_get)
    progress: list[CollectionProgress] = []
    report = collect_rss_sources(
        target_engine=in_memory_engine,
        window_start=_fenetre(datetime.now(UTC)),
        extract_full_text=False,
        source_noms=(nom_source,),
        progress_callback=progress.append,
    )

    assert report.failed_sources == (nom_source,)
    assert progress[0].total_sources == 1
    assert progress[-1].source_done
    assert progress[-1].source_failed
    assert progress[-1].completed_sources == 1


def test_la_progression_signale_une_collecte_sans_source(in_memory_engine: Engine) -> None:
    progress: list[CollectionProgress] = []
    report = collect_rss_sources(
        target_engine=in_memory_engine,
        window_start=datetime.now(UTC),
        extract_full_text=False,
        progress_callback=progress.append,
    )

    assert report.added == 0
    assert len(progress) == 1
    assert progress[0].total_sources == 0


def test_pagination_s_arret_si_le_flux_repete_sa_page_1(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    maintenant = datetime.now(UTC).replace(microsecond=0)
    with Session(in_memory_engine) as session:
        source = session.exec(select(Source).where(Source.methode_collecte == "rss")).first()
        assert source is not None and source.url_flux is not None
        nom_source = source.nom
        base = source.url_flux
        page2 = f"{base}?paged=2"
        flux = _feed([("recent", maintenant - timedelta(hours=2))], "unique")
        reponses = {base: flux, page2: flux}

    appels: list[str] = []

    def fake_get(url: str, **kwargs: Any) -> SimpleNamespace:
        appels.append(url)
        return reponses[url]

    monkeypatch.setattr("press_digest.collectors.rss.httpx.get", fake_get)
    report = collect_rss_sources(
        target_engine=in_memory_engine,
        window_start=maintenant - timedelta(days=1),
        extract_full_text=False,
        source_noms=(nom_source,),
    )

    assert report.added == 1
    assert appels == [base, page2]
