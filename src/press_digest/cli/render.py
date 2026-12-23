from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated

import typer

from press_digest.config import settings
from press_digest.period import Periode, jour
from press_digest.report.context import Axe
from press_digest.report.dates import fr_intervalle, libelle_periode
from press_digest.report.render import (
    chemin_de_l_archive,
    chemin_de_l_archive_navigateur,
    render_periode_documents,
)
from press_digest.report.summary import derniere_periode_rendue, periode_summary


def render(
    last: Annotated[
        int | None,
        typer.Option("--last", help="Derniers jours couverts (défaut: 1, le jour même)."),
    ] = None,
    date_cible: Annotated[
        date | None,
        typer.Option("--date", help="Une seule journée (AAAA-MM-JJ), bornes incluses."),
    ] = None,
    date_from: Annotated[
        date | None,
        typer.Option(
            "--from",
            help="Date de début incluse (AAAA-MM-JJ) ; borne de fin = aujourd'hui par défaut.",
        ),
    ] = None,
    date_to: Annotated[
        date | None,
        typer.Option("--to", help="Date de fin incluse (AAAA-MM-JJ), avec --from."),
    ] = None,
    sur: Annotated[
        str | None,
        typer.Option(
            "--sur", help="Date filtrée par la période : `publication` (défaut) ou `collecte`."
        ),
    ] = None,
    output: Annotated[
        Path, typer.Option(help="Fichier HTML de prévisualisation navigateur.")
    ] = Path("preview_revue.html"),
    archive_name: Annotated[
        str | None,
        typer.Option(help="Nom du fichier d'archive (défaut: recap_<dates>.html)."),
    ] = None,
) -> None:
    """Génère le document d'une journée ou d'une plage de jours (la journée en cours par défaut).

    Le rendu recompose les sujets déjà analysés sans rappeler le LLM : il écrit les archives email
    et navigateur dans le profil actif et range le chemin email sur la ligne (`revues_presse`).
    Re-rendre la même période remplace les fichiers et la ligne ; une plage différente est sa
    propre ligne.
    """
    if date_cible is not None and (
        last is not None or date_from is not None or date_to is not None
    ):
        typer.secho(
            "ERREUR — `--date` couvre déjà une journée entière : choisissez-la ou "
            "`--last` / `--from/--to`.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=2)
    if date_to is not None and date_from is None:
        typer.secho(
            "ERREUR — `--to` sans `--from` : la borne de début resterait ouverte, "
            "ajoute `--from` ou utilise `--last`.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=2)
    if last is not None and date_from is not None:
        typer.secho(
            "ERREUR — choisissez `--last` ou `--from/--to`, pas les deux.", fg=typer.colors.RED
        )
        raise typer.Exit(code=2)

    if sur is None or sur == "publication":
        axe: Axe = "publication"
    elif sur == "collecte":
        axe = "collecte"
    else:
        typer.secho(
            f"ERREUR — `--sur` vaut `publication` (parution des articles) ou `collecte` "
            f"(arrivée en base), pas `{sur}`.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=2)

    if date_cible is not None:
        date_from = date_to = date_cible

    timezone = settings.load_profile_config().edition.timezone
    try:
        periode = (
            Periode.entre_dates(
                date_from,
                date_to if date_to is not None else jour(datetime.now(UTC), timezone),
                timezone,
            )
            if date_from is not None
            else Periode.derniers_jours(1 if last is None else last, timezone)
        )
    except ValueError as exc:
        typer.secho(f"ERREUR — {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=2) from exc

    archive_email = chemin_de_l_archive(periode, name=archive_name)
    archive_navigateur = chemin_de_l_archive_navigateur(periode, name=archive_name)
    if output.resolve() in {archive_email.resolve(), archive_navigateur.resolve()}:
        typer.secho(
            "ERREUR — `--output` doit être distinct des archives email et navigateur.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=2)

    bilan, _, html = render_periode_documents(periode, axe=axe, archive_name=archive_name)
    nes = "arrivé" if axe == "collecte" else "publié"
    if bilan.nb_articles == 0:
        typer.secho(
            f"ERREUR — aucun article {nes} {libelle_periode(periode)} : "
            "rien n'a été écrit ni archivé.",
            fg=typer.colors.RED,
        )
        _suggestion_derniere_periode()
        raise typer.Exit(code=1)

    output.write_text(html, encoding="utf-8")
    typer.echo(f"{periode_summary(periode, bilan, axe=axe)}")
    if bilan.nb_non_analyses:
        # Une journée non analysée n'est pas une journée vide : le dire avant de montrer un 0
        typer.secho(
            f"         {bilan.nb_non_analyses} article(s) {nes}(s) sur la plage n'ont pas encore "
            "été analysés — `press-digest analyze` les traite, ce récap se recompose ensuite.",
            fg=typer.colors.YELLOW,
        )
    typer.echo(f"Rendu dans {output.resolve()}.")
    typer.echo(f"Archivé dans {archive_email} (email)")
    typer.echo(f"Navigateur archivé dans {archive_navigateur}")


def _suggestion_derniere_periode() -> None:
    """Sur une plage vide, la commande qui recompose la dernière période déjà rendue."""
    derniere = derniere_periode_rendue()
    if derniere is None:
        typer.echo("         Aucune période rendue pour l'instant.")
        return
    debut, fin = derniere
    bornes = f"--date {debut}" if fin is None else f"--from {debut} --to {fin}"
    typer.echo(
        f"         Dernière période rendue : {fr_intervalle(debut, fin or debut)} — la recomposer "
        f"avec `press-digest render {bornes}`."
    )
