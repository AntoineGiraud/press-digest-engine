from typing import Annotated

import typer

from press_digest.config import settings
from press_digest.db.seed import seed_demo_data, seed_from_profile


def seed(
    demo: Annotated[
        bool, typer.Option("--demo", help="Injecte une revue de démo si la base est vide.")
    ] = False,
) -> None:
    """Initialise la BDD et synchronise les thématiques et sources du profil."""
    bilan = seed_from_profile()
    typer.echo(
        f"Base initialisée ({settings.database_url}) : +{bilan.themes_ajoutes} thématique(s), "
        f"+{bilan.sources_ajoutees} source(s), "
        f"{bilan.themes_mis_a_jour + bilan.sources_mises_a_jour} ligne(s) mise(s) à jour."
    )
    if bilan.sources_orphelines:
        typer.secho(
            f"Attention — {len(bilan.sources_orphelines)} source(s) en base ne sont plus dans le "
            f"profil : {', '.join(bilan.sources_orphelines)}",
            fg=typer.colors.YELLOW,
        )
        typer.echo("         conservées car des articles s'y rattachent ; à supprimer à la main.")
    if bilan.conflits_url:
        typer.secho(
            f"ERREUR — {len(bilan.conflits_url)} source(s) non appliquée(s), url_flux déjà prise : "
            f"{', '.join(bilan.conflits_url)}",
            fg=typer.colors.RED,
        )
    if demo:
        revue_id = seed_demo_data()
        if revue_id is not None:
            typer.echo(f"Données de démo injectées — Revue #{revue_id} créée.")
        else:
            typer.echo("Données de démo ignorées (une revue existe déjà en base).")
