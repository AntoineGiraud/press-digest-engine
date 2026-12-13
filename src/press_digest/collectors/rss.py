from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from time import struct_time

import feedparser
import httpx
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from press_digest.collectors.extractor import DEFAULT_HEADERS, extract_public_text
from press_digest.config import EditionConfig
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import RawArticle, Source


@dataclass(frozen=True)
class CollectionReport:
    """Fenêtre réellement appliquée et compteurs d'une collecte, à propager à l'analyse."""

    added: int
    skipped: int
    window_start: datetime
    window_end: datetime
    hours: int
    failed_sources: tuple[str, ...] = field(default_factory=tuple)


def _parse_entry_date(entry: feedparser.FeedParserDict) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if isinstance(parsed, struct_time):
        return datetime(*parsed[:6], tzinfo=UTC)
    return None


def compute_window_hours(now: datetime | None = None, edition: EditionConfig | None = None) -> int:
    """72h le lundi (couvre le week-end), 24h du mardi au dimanche ; seuils du profil si fournis."""
    current = now or datetime.now(UTC)
    if current.weekday() == 0:
        return edition.fenetre_lundi_heures if edition else 72
    return edition.fenetre_semaine_heures if edition else 24


def collect_rss_sources(
    target_engine: Engine | None = None,
    window_hours: int | None = None,
    extract_full_text: bool = True,
    edition: EditionConfig | None = None,
) -> CollectionReport:
    """Collecte les flux RSS actifs sur la fenêtre calculée depuis `now`."""
    eng = target_engine or default_engine
    window_end = datetime.now(UTC)
    hours = window_hours if window_hours is not None else compute_window_hours(window_end, edition)
    window_start = window_end - timedelta(hours=hours)

    added = 0
    skipped = 0
    failed: list[str] = []

    with Session(eng) as session:
        sources = session.exec(
            select(Source).where(col(Source.est_actif).is_(True), Source.methode_collecte == "rss")
        ).all()
        existing_urls = set(session.exec(select(RawArticle.url)).all())

        for source in sources:
            if source.id is None:
                continue
            try:
                resp = httpx.get(
                    source.url_flux, headers=DEFAULT_HEADERS, timeout=15.0, follow_redirects=True
                )
                resp.raise_for_status()
            except httpx.HTTPError:
                failed.append(source.nom)
                continue

            feed = feedparser.parse(resp.text)
            for entry in feed.entries:
                url = str(entry.get("link") or "").strip()
                title = str(entry.get("title") or "").strip()
                if not url or not title or url in existing_urls:
                    skipped += 1
                    continue

                pub_date = _parse_entry_date(entry)
                if pub_date is None or pub_date < window_start:
                    skipped += 1
                    continue

                summary = str(entry.get("summary") or "")
                extrait = (
                    extract_public_text(url, fallback=summary)
                    if extract_full_text
                    else summary[:4000].strip()
                )

                session.add(
                    RawArticle(
                        source_id=source.id,
                        url=url,
                        titre=title,
                        extrait_public=extrait,
                        date_publication=pub_date,
                        statut_traitement="brut",
                    )
                )
                existing_urls.add(url)
                added += 1

        session.commit()

    return CollectionReport(
        added=added,
        skipped=skipped,
        window_start=window_start,
        window_end=window_end,
        hours=hours,
        failed_sources=tuple(failed),
    )
