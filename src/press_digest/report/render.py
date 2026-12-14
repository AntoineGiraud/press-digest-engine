"""Rendu HTML du rapport : moteur Jinja, stockage de l'édition en base, archivage sur disque."""

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from press_digest.config import Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import RevuePresse
from press_digest.report.context import (
    BilanPeriode,
    Periode,
    contexte_edition,
    contexte_periode,
)
from press_digest.report.dates import fr_date, fr_datetime, jour

TEMPLATES_DIR = Path(__file__).parent / "templates"
ARCHIVE_SUBFOLDER = ("data", "revues-presse")


def _rendu(contexte: dict[str, Any], app_settings: Settings) -> str:
    """Applique le gabarit ; les filtres de date sont ceux du rapport, pas la locale de l'hôte."""
    env = Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=select_autoescape(["html", "j2"]),
    )
    env.filters["fr_date"] = fr_date
    env.filters["fr_datetime"] = fr_datetime
    return env.get_template("digest.html.j2").render(
        config=app_settings.load_profile_config(), **contexte
    )


def render_revue_html(
    revue_id: int | None = None,
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> tuple[int, str]:
    """Génère et enregistre le HTML d'une revue (la dernière par défaut)."""
    eng = target_engine or default_engine
    cfg = app_settings or settings

    with Session(eng) as session:
        if revue_id is not None:
            revue = session.get(RevuePresse, revue_id)
        else:
            revue = session.exec(select(RevuePresse).order_by(col(RevuePresse.id).desc())).first()

        if revue is None or revue.id is None:
            msg = "Aucune revue trouvée en base."
            raise ValueError(msg)

        html = _rendu(contexte_edition(session, cfg.load_profile_config(), revue), cfg)

        revue.contenu_html = html
        session.add(revue)
        session.commit()
        return revue.id, html


def render_periode_html(
    periode: Periode,
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> tuple[BilanPeriode, str]:
    """Rend le récap d'une période : rien n'est écrit en base, le HTML est le seul artefact."""
    eng = target_engine or default_engine
    cfg = app_settings or settings

    with Session(eng) as session:
        contexte = contexte_periode(session, cfg.load_profile_config(), periode)
        return contexte["bilan"], _rendu(contexte, cfg)


def archive_revue_html(
    revue_id: int,
    html: str,
    name: str | None = None,
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> Path:
    """Archive le HTML d'une édition dans `<PROFILE_DIR>/data/revues-presse/`."""
    eng = target_engine or default_engine
    cfg = app_settings or settings

    with Session(eng) as session:
        revue = session.get(RevuePresse, revue_id)
        if revue is None:
            msg = f"Revue #{revue_id} introuvable."
            raise ValueError(msg)
        filename = name or f"{revue.date_edition}_{revue.type_edition}.html"

    folder = cfg.profile_dir.joinpath(*ARCHIVE_SUBFOLDER)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    path.write_text(html, encoding="utf-8")
    return path


def archive_periode_html(
    periode: Periode,
    html: str,
    name: str | None = None,
    app_settings: Settings | None = None,
) -> Path:
    """Archive un récap de période à côté des éditions, sous un nom qui porte ses deux bornes."""
    cfg = app_settings or settings
    filename = name or (
        f"recap_{jour(periode.start, periode.timezone)}_au_"
        f"{jour(periode.end, periode.timezone)}.html"
    )

    folder = cfg.profile_dir.joinpath(*ARCHIVE_SUBFOLDER)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    path.write_text(html, encoding="utf-8")
    return path
