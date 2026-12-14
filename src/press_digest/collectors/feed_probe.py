"""Sonde de flux : retrouver le vrai flux RSS d'une source déclarée sans URL de flux.

Un profil peut déclarer `url_flux` en requête `site:hôte/chemin` (convention `methode_collecte:
search`). La sonde ne collecte rien et n'écrit rien : elle dit seulement si un flux existe, lequel,
et pourquoi les autres n'ont rien donné.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urljoin, urlparse

import feedparser
import httpx

from press_digest.collectors.extractor import DEFAULT_HEADERS
from press_digest.collectors.rss import parse_entry_date

# Ordre d'exploration : les chemins usuels, du plus fréquent au plus exotique.
COMMON_FEED_PATHS = ("/rss.xml", "/rss", "/feed/", "/feed", "/flux-rss", "/rss/", "/index.rss")
MAX_CANDIDATS = 8
TIMEOUT = 10.0

ANTI_BOT_STATUTS = (403, 429, 503)
ANTI_BOT_MARQUEURS = (
    "bot manager",
    "request rejected",
    "attention required",
    "cf-browser-verification",
    "access denied",
)

_MOTIF_FLUX = "flux"
_MOTIF_ANTI_BOT = "anti-bot"
_MOTIF_PAS_TROUVE = "page introuvable"
_MOTIF_HTML = "page HTML sans flux"
_MOTIF_ERREUR = "erreur HTTP"
_MOTIF_HORS_LIGNE = "joignabilité"
_MOTIF_AUCUN = "aucun candidat testable"

_LIEN_ALTERNATE = re.compile(
    r"<link\b[^>]*?(?:type=[\"']application/(?:rss|atom)\+xml[\"'][^>]*?|rel=[\"']alternate[\"']"
    r"[^>]*?type=[\"']application/(?:rss|atom)\+xml[\"'])[^>]*?>",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class FeedProbe:
    """Résultat d'une sonde : le flux prouvé, ou le motif constaté à la place."""

    nom: str
    amorce: str
    flux: str | None = None
    nb_entrees: int = 0
    dernier_item: datetime | None = None
    motif: str = _MOTIF_AUCUN
    candidates_testes: int = 0

    @property
    def collectable(self) -> bool:
        return self.flux is not None


def points_de_depart(url_flux: str) -> tuple[str, str]:
    """(amorce, base) : la page où chercher les liens de flux et la racine à tester."""
    brut = url_flux.strip()
    cible = brut[5:] if brut.lower().startswith("site:") else brut
    if "://" not in cible:
        cible = f"https://{cible}"
    parse = urlparse(cible)
    base = f"{parse.scheme}://{parse.netloc}"
    return (cible if parse.path not in ("", "/") else base, base)


def _liens_alternatifs(html: str, amorce: str) -> list[str]:
    liens: list[str] = []
    for balise in _LIEN_ALTERNATE.findall(html):
        href = re.search(r"href=[\"']([^\"']+)[\"']", balise, re.IGNORECASE)
        if href:
            liens.append(urljoin(amorce, href.group(1).strip()))
    return liens


def _valider_flux(texte: str) -> feedparser.FeedParserDict | None:
    """Un flux n'est retenu que s'il se parse et contient au moins une entrée."""
    if "<html" in texte[:400].lower():
        return None
    feed = feedparser.parse(texte)
    if feed.get("version") and feed.entries:
        return feed
    return None


def _motif_echec(resp: httpx.Response) -> str:
    if resp.status_code in ANTI_BOT_STATUTS or any(
        marqueur in resp.text[:4000].lower() for marqueur in ANTI_BOT_MARQUEURS
    ):
        return _MOTIF_ANTI_BOT
    if resp.status_code == 404:
        return _MOTIF_PAS_TROUVE
    if resp.status_code >= 400:
        return f"{_MOTIF_ERREUR} {resp.status_code}"
    return _MOTIF_HTML


def _pire(motifs: list[str]) -> str:
    """Le motif le plus utile à afficher quand aucun candidat n'a abouti."""
    for motif in (_MOTIF_ANTI_BOT, _MOTIF_HORS_LIGNE, _MOTIF_HTML, _MOTIF_PAS_TROUVE):
        if motif in motifs:
            return motif
    return motifs[-1] if motifs else _MOTIF_AUCUN


def probe_feed(nom: str, url_flux: str, timeout: float = TIMEOUT) -> FeedProbe:
    """Sonde une source et rend le flux prouvé, sinon le motif qui explique l'absence."""
    amorce, base = points_de_depart(url_flux)
    candidats: list[str] = [amorce]
    motifs: list[str] = []
    # L'amorce sert deux fois (decouverte des liens puis validation) : on la garde en memoire.
    prefetch: dict[str, httpx.Response] = {}

    try:
        page = httpx.get(amorce, headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True)
        prefetch[amorce] = page
        if page.status_code < 400:
            candidats += _liens_alternatifs(page.text, str(page.url))
        else:
            motifs.append(_motif_echec(page))
    except httpx.HTTPError:
        motifs.append(_MOTIF_HORS_LIGNE)

    candidats += [base + chemin for chemin in COMMON_FEED_PATHS]

    vus: set[str] = set()
    tests: list[str] = []
    for url in candidats:
        if url not in vus:
            vus.add(url)
            tests.append(url)
    tests = tests[:MAX_CANDIDATS]

    examinés = 0
    for url in tests:
        examinés += 1
        if url in prefetch:
            resp = prefetch[url]
        else:
            try:
                resp = httpx.get(
                    url, headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True
                )
            except httpx.HTTPError:
                motifs.append(_MOTIF_HORS_LIGNE)
                continue
        if resp.status_code >= 400:
            motifs.append(_motif_echec(resp))
            continue
        feed = _valider_flux(resp.text)
        if feed is None:
            motifs.append(_motif_echec(resp))
            continue

        dates = [d for d in (parse_entry_date(e) for e in feed.entries) if d is not None]
        return FeedProbe(
            nom=nom,
            amorce=amorce,
            flux=url,
            nb_entrees=len(feed.entries),
            dernier_item=max(dates) if dates else None,
            motif=_MOTIF_FLUX,
            candidates_testes=examinés,
        )

    return FeedProbe(
        nom=nom,
        amorce=amorce,
        motif=_pire(motifs),
        candidates_testes=examinés,
    )
