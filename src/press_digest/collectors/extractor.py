import httpx
import trafilatura

DEFAULT_HEADERS = {
    "User-Agent": "press-digest-engine/0.1 (+https://github.com/press-digest-engine)"
}


def extract_public_text(url: str, fallback: str = "", max_chars: int = 4000) -> str:
    """Extrait le texte public principal d'une page web, avec repli sur le résumé RSS."""
    try:
        response = httpx.get(url, headers=DEFAULT_HEADERS, timeout=10.0, follow_redirects=True)
        response.raise_for_status()
        extracted = trafilatura.extract(
            response.text,
            include_comments=False,
            include_tables=False,
        )
        if extracted:
            return extracted[:max_chars].strip()
    except httpx.HTTPError:
        pass

    return fallback[:max_chars].strip()
