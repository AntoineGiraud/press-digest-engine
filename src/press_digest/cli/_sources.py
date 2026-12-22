from press_digest.config import settings


def _source_names_for_pattern(pattern: str | None) -> tuple[str, ...] | None:
    if pattern is None:
        return None
    sources = settings.load_sources(pattern)
    if not sources:
        raise ValueError(f"Aucune source du profil ne contient {pattern!r}.")
    return tuple(source.nom for source in sources)
