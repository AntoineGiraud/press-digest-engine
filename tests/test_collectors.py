from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.collectors.rss import collect_rss_sources, compute_window_hours
from press_digest.config import Settings
from press_digest.db.models import RawArticle, Source
from press_digest.db.seed import seed_from_profile


def test_compute_window_hours() -> None:
    lundi = datetime(2026, 12, 14, 7, 0, tzinfo=UTC)
    mardi = datetime(2026, 12, 15, 7, 0, tzinfo=UTC)
    assert compute_window_hours(lundi) == 72
    assert compute_window_hours(mardi) == 24


def test_la_fenetre_vient_du_profil_quand_il_est_fourni(app_settings: Settings) -> None:
    edition = app_settings.load_profile_config().edition
    lundi = datetime(2026, 12, 14, 7, 0, tzinfo=UTC)
    mardi = datetime(2026, 12, 15, 7, 0, tzinfo=UTC)

    assert compute_window_hours(lundi, edition) == edition.fenetre_lundi_heures
    assert compute_window_hours(mardi, edition) == edition.fenetre_semaine_heures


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
            reponses[source.url_flux] = _feed(
                [("recent", now - timedelta(hours=2))], f"s{source.id}"
            )

    report = collect_rss_sources(
        target_engine=in_memory_engine,
        window_hours=24,
        extract_full_text=False,
    )

    assert report.hours == 24
    assert report.window_end - report.window_start == timedelta(hours=24)
    # Chaque flux RSS du profil a fourni son article récent
    assert report.added == len(rss_sources)
    with Session(in_memory_engine) as session:
        article = session.exec(select(RawArticle)).first()
        assert article is not None
        # `date_collecte` est postérieure à l'instant de fenêtre (microsecondes) : la borne haute de
        # l'édition est posée à la fin de l'analyse, pas à l'instant de collecte.
        assert report.window_start <= article.date_collecte
        assert report.window_start <= article.date_publication <= report.window_end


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
        window_hours=24,
        extract_full_text=False,
    )

    assert report.added == 0
    assert report.skipped == len(rss_sources)
