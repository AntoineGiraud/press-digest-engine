"""Rendu HTML du rapport : moteur Jinja, archive sur disque, chemin rangé sur la ligne."""

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.engine import Engine
from sqlmodel import Session

from press_digest.config import Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.revues import ligne_de_periode, nouvelle_ligne_de_periode
from press_digest.period import Periode
from press_digest.report.context import Axe, BilanPeriode, contexte_periode, payload_navigateur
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
    return env.get_template("digest_navigateur.html.j2").render(
        config=app_settings.load_profile_config(),
        payload=payload_navigateur(contexte),
        **contexte,
    )


def _render_periode(
    periode: Periode,
    target_engine: Engine | None,
    app_settings: Settings | None,
    *,
    axe: Axe,
    archive_name: str | None,
) -> tuple[BilanPeriode, str]:
    eng = target_engine or default_engine
    cfg = app_settings or settings

    with Session(eng) as session:
        contexte = contexte_periode(session, cfg.load_profile_config(), periode, axe=axe)
        bilan: BilanPeriode = contexte["bilan"]
        html = _rendu(contexte, cfg)
        if bilan.nb_articles == 0:
            return bilan, html

        path = archive_periode_html(periode, html, name=archive_name, app_settings=cfg)
        deja = ligne_de_periode(session, periode)
        ligne = deja or nouvelle_ligne_de_periode(session, periode)
        ligne.chemin_fichier = path.relative_to(cfg.profile_dir).as_posix()
        session.commit()
        return bilan, html


def render_periode_html(
    periode: Periode,
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
    *,
    axe: Axe = "publication",
    archive_name: str | None = None,
) -> tuple[BilanPeriode, str]:
    """Rend une période, écrit son archive navigateur et range son chemin sur la ligne.

    `axe` : « publication » (défaut) date le document sur la parution des articles, « collecte » sur
    leur arrivée. Une plage sans aucun article n'est pas un document : rien n'est écrit, ni sur
    disque ni en base.
    """
    return _render_periode(
        periode,
        target_engine,
        app_settings,
        axe=axe,
        archive_name=archive_name,
    )


def id_ligne_rendue(periode: Periode, target_engine: Engine | None = None) -> int | None:
    """L'identifiant de la ligne de cette période rendue."""
    eng = target_engine or default_engine
    with Session(eng) as session:
        revue = ligne_de_periode(session, periode)
        return revue.id if revue is not None else None


def chemin_de_l_archive(
    periode: Periode,
    name: str | None = None,
    app_settings: Settings | None = None,
) -> Path:
    """L'endroit où vit l'archive de cette période, écrite ou non : son nom porte ses bornes."""
    cfg = app_settings or settings
    return cfg.profile_dir.joinpath(*ARCHIVE_SUBFOLDER) / (name or nom_fichier_periode(periode))


def _ecrire_archive(path: Path, html: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    return path


def archive_periode_html(
    periode: Periode,
    html: str,
    name: str | None = None,
    app_settings: Settings | None = None,
) -> Path:
    """Écrit un document à l'endroit dit par `chemin_de_l_archive`."""
    return _ecrire_archive(chemin_de_l_archive(periode, name=name, app_settings=app_settings), html)
