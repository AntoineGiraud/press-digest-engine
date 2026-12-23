from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import struct_time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import httpx
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from press_digest.collectors.extractor import DEFAULT_HEADERS, extract_public_text
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import RawArticle, Source

# Garde-fou contre un flux qui génère des pages sans fin.
MAX_PAGES = 1000


def _url_page(url: str, page: int) -> str:
    parties = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parties.query, keep_blank_values=True) if k != "paged"]
    query.append(("paged", str(page)))
    return urlunsplit(
        (parties.scheme, parties.netloc, parties.path, urlencode(query), parties.fragment)
    )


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


@dataclass(frozen=True)
class CollectionProgress:
    """État d'avancement d'une collecte RSS, transmis à un callback optionnel."""

    total_sources: int
    completed_sources: int = 0
    current_source: str | None = None
    current_page: int | None = None
    added: int = 0
    skipped: int = 0
    source_done: bool = False
    source_failed: bool = False


CollectionProgressCallback = Callable[[CollectionProgress], None]


def _select_active_rss_sources(session: Session, source_noms: Sequence[str] | None) -> list[Source]:
    requete = select(Source).where(
        col(Source.est_actif).is_(True), Source.methode_collecte == "rss"
    )
    if source_noms is not None:
        requete = requete.where(col(Source.nom).in_(tuple(source_noms)))
    return list(session.exec(requete).all())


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
    source_noms: Sequence[str] | None = None,
    progress_callback: CollectionProgressCallback | None = None,
) -> CollectionReport:
    """Collecte les flux RSS actifs depuis `window_start` : le flux borne lui-même le haut."""
    eng = target_engine or default_engine
    window_end = datetime.now(UTC)

    added = 0
    skipped = 0
    plus_ancienne: datetime | None = None
    failed: list[str] = []

    with Session(eng) as session:
        if source_noms is not None:
            source_noms = tuple(source_noms)
        sources = _select_active_rss_sources(session, source_noms)
        if source_noms is not None and not sources:
            raise ValueError(f"Aucune source RSS active ne correspond à {source_noms!r}")

        completed_sources = 0

        def emit_progress(
            *,
            current_source: str | None = None,
            current_page: int | None = None,
            source_done: bool = False,
            source_failed: bool = False,
        ) -> None:
            if progress_callback is not None:
                progress_callback(
                    CollectionProgress(
                        total_sources=len(sources),
                        completed_sources=completed_sources,
                        current_source=current_source,
                        current_page=current_page,
                        added=added,
                        skipped=skipped,
                        source_done=source_done,
                        source_failed=source_failed,
                    )
                )

        emit_progress()
        existing_urls = set(session.exec(select(RawArticle.url)).all())

        for source in sources:
            if source.id is None:
                continue
            source_failed = False
            page = 1
            pages_vues: set[tuple[tuple[str, str, str], ...]] = set()
            while True:
                emit_progress(current_source=source.nom, current_page=page)
                url_flux = source.url_flux if page == 1 else _url_page(source.url_flux, page)
                try:
                    resp = httpx.get(
                        url_flux, headers=DEFAULT_HEADERS, timeout=15.0, follow_redirects=True
                    )
                    resp.raise_for_status()
                except httpx.HTTPError:
                    if page == 1:
                        failed.append(source.nom)
                        source_failed = True
                    # Une page suivante inaccessible n'invalide pas la page 1 collectée.
                    break

                feed = feedparser.parse(resp.text)
                if not feed.entries:
                    break
                empreinte = tuple(
                    (
                        str(entry.get("link") or ""),
                        str(entry.get("title") or ""),
                        str(entry.get("published") or entry.get("updated") or ""),
                    )
                    for entry in feed.entries
                )
                # Certains flux ignorent `paged` et renvoient la page 1 à l'infini.
                if empreinte in pages_vues:
                    break
                pages_vues.add(empreinte)

                dates = [
                    d for d in (parse_entry_date(entry) for entry in feed.entries) if d is not None
                ]
                if dates:
                    plus_ancienne_page = min(dates)
                    if plus_ancienne is None or plus_ancienne_page < plus_ancienne:
                        plus_ancienne = plus_ancienne_page

                for entry in feed.entries:
                    url = str(entry.get("link") or "").strip()
                    title = str(entry.get("title") or "").strip()
                    pub_date = parse_entry_date(entry)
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
                    emit_progress(current_source=source.nom, current_page=page)

                emit_progress(current_source=source.nom, current_page=page)
                if not dates or min(dates) < window_start or page >= MAX_PAGES:
                    break
                page += 1

            completed_sources += 1
            emit_progress(current_source=source.nom, source_done=True, source_failed=source_failed)

        session.commit()

    return CollectionReport(
        added=added,
        skipped=skipped,
        window_start=window_start,
        window_end=window_end,
        entree_la_plus_ancienne=plus_ancienne,
        failed_sources=tuple(failed),
    )
