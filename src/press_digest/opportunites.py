"""Normalisation des angles et des formats d’opportunités de communication."""

import unicodedata
from collections.abc import Mapping, Sequence


def angle_key(angle: str) -> str:
    """Clé de déduplication d’un angle, insensible à la casse et aux espaces."""
    return " ".join(angle.casefold().split())


def _format_key(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join("".join(char if char.isalnum() else " " for char in without_accents).split())


def _plain_label(value: str) -> str:
    label = " ".join(value.replace("_", " ").split())
    return label[:1].upper() + label[1:] if label else label


def format_label(
    value: str,
    formats_disponibles: Sequence[str],
    libelles_formats: Mapping[str, str],
) -> str:
    """Résout le label d’un format configuré, avec un repli lisible pour les inconnus."""
    formats_by_key = {_format_key(format_name): format_name for format_name in formats_disponibles}
    canonical = formats_by_key.get(_format_key(value), value)
    labels_by_key = {
        _format_key(format_name): label for format_name, label in libelles_formats.items()
    }
    label = labels_by_key.get(_format_key(canonical))
    return label if label is not None else _plain_label(canonical)
