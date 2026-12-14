from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import struct_time

import feedparser
import httpx
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from press_digest.collectors.extractor import DEFAULT_HEADERS, extract_public_text
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import RawArticle, Source


@dataclass(frozen=True)
class CollectionReport:
    """Fenêtre réellement appliquée et compteurs d'une collecte, à propager à l'analyse."""

    added: int
    skipped: int
    window_start: datetime
    window_end: datetime
    # Date la plus ancienne rencontrée dans les flux : dit jusqu'où remonter
    entree_la_plus_ancienne: datetime | None = None
    failed_sources: tuple[str, ...] = field(default_factory=tuple)

    @property
    def fenetre_heures(self) -> int:
        return round((self.window_end - self.window_start).total_seconds() / 3600)


def parse_entry_date(entry: feedparser.FeedParserDict) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if isinstance(parsed, struct_time):
        return datetime(*parsed[:6], tzinfo=UTC)
    return None


def collect_rss_sources(
    target_engine: Engine | None = None,
    *,
    window_start: datetime,
    extract_full_text: bool = True,
) -> CollectionReport:
    """Collecte les flux RSS actifs depuis `window_start` : le flux borne lui-même le haut."""
    eng = target_engine or default_engine
    window_end = datetime.now(UTC)

    added = 0
    skipped = 0
    plus_ancienne: datetime | None = None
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
                pub_date = parse_entry_date(entry)
                # La profondeur se mesure sur tout ce que le flux publie, y compris le déjà-collecté
                if pub_date is not None and (plus_ancienne is None or pub_date < plus_ancienne):
                    plus_ancienne = pub_date
                if not url or not title or url in existing_urls:
                    skipped += 1
                    continue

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
        entree_la_plus_ancienne=plus_ancienne,
        failed_sources=tuple(failed),
    )
