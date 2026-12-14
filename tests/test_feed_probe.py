from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from press_digest.collectors.feed_probe import MAX_CANDIDATS, points_de_depart, probe_feed

AMORCE = "https://exemple.fr/publications"
BASE = "https://exemple.fr"
CHEMINS = ("/rss.xml", "/rss", "/feed/", "/feed", "/flux-rss", "/rss/", "/index.rss")


def _resp(texte: str, status: int = 200, url: str = AMORCE) -> SimpleNamespace:
    return SimpleNamespace(text=texte, status_code=status, url=url)


def _flux(marker: str = "x") -> str:
    return (
        "<rss version='2.0'><channel><title>Flux</title>"
        f"<item><title>Publication récente</title><link>https://exemple.fr/a-{marker}</link>"
        "<pubDate>Thu, 10 Dec 2026 14:18:33 +0000</pubDate></item>"
        "</channel></rss>"
    )


PAGE_AVEC_LIEN = (
    "<html><head>"
    "<link rel='alternate' type='application/rss+xml' title='Flux' href='/flux.xml'>"
    "</head><body>Actualités</body></html>"
)
PAGE_SANS_LIEN = "<html><head><title>Actualités</title></head><body>Rien</body></html>"
# Cas HCFEA : le site répond 200 avec sa page « introuvable » sur /feed comme sur /sitemap.xml.
PAGE_404_EN_HTML = (
    "<!DOCTYPE html><html><head><title>Page non trouvée</title></head>"
    "<body>42 880 octets</body></html>"
)
# Cas CNAF : mur Radware, et cas INED : 503 sur tout le site.
MUR_ANTI_BOT = (
    "<html><head><title>Radware Bot Manager Block</title></head><body>Accès refusé</body></html>"
)


@pytest.fixture
def routes(monkeypatch: pytest.MonkeyPatch):
    """Route les GET de la sonde ; une valeur `Exception` est levée, une `str` est une page 200."""

    def _installer(réponses: dict[str, Any]) -> list[str]:
        appelées: list[str] = []

        def fake_get(url: str, **kwargs: Any) -> Any:
            appelées.append(url)
            if url not in réponses:
                return _resp("<html>404</html>", 404, url=url)
            réponse = réponses[url]
            if isinstance(réponse, Exception):
                raise réponse
            return réponse if hasattr(réponse, "status_code") else _resp(réponse, url=url)

        monkeypatch.setattr("press_digest.collectors.feed_probe.httpx.get", fake_get)
        return appelées

    return _installer


def test_le_point_de_depart_accepte_la_convention_site() -> None:
    assert points_de_depart("site:drees.solidarites-sante.gouv.fr/publications") == (
        "https://drees.solidarites-sante.gouv.fr/publications",
        "https://drees.solidarites-sante.gouv.fr",
    )
    assert points_de_depart("site:hcfea.fr") == ("https://hcfea.fr", "https://hcfea.fr")
    assert points_de_depart("https://www.caf.fr/professionnels") == (
        "https://www.caf.fr/professionnels",
        "https://www.caf.fr",
    )


def test_le_flux_est_trouve_via_le_lien_alternate_de_la_page(routes) -> None:
    routes({AMORCE: PAGE_AVEC_LIEN, f"{BASE}/flux.xml": _flux()})
    résultat = probe_feed("Source", "site:exemple.fr/publications")

    assert résultat.collectable
    assert résultat.flux == f"{BASE}/flux.xml"
    assert résultat.candidates_testes == 2
    assert résultat.nb_entrees == 1
    assert résultat.dernier_item == datetime(2026, 12, 10, 14, 18, 33, tzinfo=UTC)
    assert résultat.motif == "flux"


def test_le_flux_est_trouve_sur_les_chemins_usuels(routes) -> None:
    routes({AMORCE: PAGE_SANS_LIEN, f"{BASE}/rss.xml": _flux("rss")})
    résultat = probe_feed("Source", "site:exemple.fr/publications")

    assert résultat.flux == f"{BASE}/rss.xml"
    assert résultat.motif == "flux"


def test_un_200_html_n_est_jamais_pris_pour_un_flux(routes) -> None:
    routes({AMORCE: PAGE_404_EN_HTML, **{BASE + p: PAGE_404_EN_HTML for p in CHEMINS}})
    résultat = probe_feed("HCFEA", "site:exemple.fr/actualites")

    assert not résultat.collectable
    assert résultat.motif == "page HTML sans flux"
    assert résultat.nb_entrees == 0


def test_un_site_qui_repond_503_partout_est_signale_anti_bot(routes) -> None:
    routes({u: _resp("Unavailable", 503) for u in [AMORCE] + [BASE + p for p in CHEMINS]})
    résultat = probe_feed("INED", "site:exemple.fr/publications")

    assert not résultat.collectable
    assert résultat.motif == "anti-bot"


def test_un_mur_anti_bot_signale_dans_le_corps_est_nomme(routes) -> None:
    routes(
        {
            AMORCE: PAGE_SANS_LIEN,
            **{BASE + p: PAGE_SANS_LIEN for p in CHEMINS[:-1]},
            f"{BASE}/index.rss": _resp(MUR_ANTI_BOT, 403),
        }
    )
    résultat = probe_feed("CNAF", "site:exemple.fr/publications")

    assert not résultat.collectable
    assert résultat.motif == "anti-bot"


def test_l_amorce_injoignable_nempeche_pas_de_tester_les_chemins(routes) -> None:
    routes({AMORCE: httpx.ConnectError("boom"), f"{BASE}/feed/": _flux("feed")})
    résultat = probe_feed("Source", "site:exemple.fr/publications")

    assert résultat.flux == f"{BASE}/feed/"
    assert résultat.motif == "flux"


def test_la_page_damorce_nest_jamais_requee_deux_fois(routes) -> None:
    appelées = routes({AMORCE: PAGE_SANS_LIEN, f"{BASE}/rss.xml": _flux()})

    assert probe_feed("Source", "site:exemple.fr/publications").collectable
    assert appelées.count(AMORCE) == 1


def test_le_nombre_de_requetes_est_plafonne(routes) -> None:
    appelées = routes({AMORCE: PAGE_SANS_LIEN, **{BASE + p: PAGE_SANS_LIEN for p in CHEMINS}})

    résultat = probe_feed("Source", "site:exemple.fr/publications")

    assert len(appelées) <= MAX_CANDIDATS
    assert résultat.candidates_testes == len(appelées)
    assert résultat.motif == "page HTML sans flux"
