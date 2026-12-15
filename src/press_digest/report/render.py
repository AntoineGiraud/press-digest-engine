"""Rendu HTML du rapport : moteur Jinja, ligne d'édition enregistrée, archivage sur disque."""

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.engine import Engine
from sqlmodel import Session

from press_digest.config import Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.revues import ligne_de_periode, nouvelle_ligne_de_periode
from press_digest.period import Periode
from press_digest.report.context import Axe, BilanPeriode, contexte_periode
from press_digest.report.dates import fr_date_courte, nom_fichier_periode

TEMPLATES_DIR = Path(__file__).parent / "templates"
ARCHIVE_SUBFOLDER = ("data", "revues-presse")


def _rendu(contexte: dict[str, Any], app_settings: Settings) -> str:
    """Le gabarit appliqué ; les mois français viennent du rapport, pas de la locale de l'hôte."""
    env = Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=select_autoescape(["html", "j2"]),
    )
    env.filters["fr_date_courte"] = fr_date_courte
    return env.get_template("digest.html.j2").render(
        config=app_settings.load_profile_config(), **contexte
    )


def render_periode_html(
    periode: Periode,
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
    *,
    axe: Axe = "publication",
) -> tuple[BilanPeriode, str]:
    """Rend une période et écrase la ligne qui la couvre : le document repart de la base.

    `axe` : « publication » (défaut) date le document sur la parution des articles, « collecte »
    sur leur arrivée. Une plage sans aucun article n'est pas un document : rien n'est écrit.
    """
    eng = target_engine or default_engine
    cfg = app_settings or settings

    with Session(eng) as session:
        contexte = contexte_periode(session, cfg.load_profile_config(), periode, axe=axe)
        bilan: BilanPeriode = contexte["bilan"]
        html = _rendu(contexte, cfg)
        if bilan.nb_articles > 0:
            deja = ligne_de_periode(session, periode)
            ligne = deja or nouvelle_ligne_de_periode(session, periode)
            ligne.contenu_html = html
            session.commit()
        return bilan, html


def id_ligne_rendue(periode: Periode, target_engine: Engine | None = None) -> int | None:
    """L'identifiant de la ligne de cette période, pour l'envoyer par email après un rendu."""
    eng = target_engine or default_engine
    with Session(eng) as session:
        revue = ligne_de_periode(session, periode)
        return revue.id if revue is not None else None


def archive_periode_html(
    periode: Periode,
    html: str,
    name: str | None = None,
    app_settings: Settings | None = None,
) -> Path:
    """Archive un document à côté des autres : son nom porte ses deux bornes."""
    cfg = app_settings or settings
    filename = name or nom_fichier_periode(periode)

    folder = cfg.profile_dir.joinpath(*ARCHIVE_SUBFOLDER)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    path.write_text(html, encoding="utf-8")
    return path
