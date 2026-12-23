from datetime import UTC, date, datetime
from typing import Annotated

import typer
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskID,
    TextColumn,
    TimeElapsedColumn,
)

from press_digest.collectors.rss import CollectionProgress, collect_rss_sources
from press_digest.config import settings
from press_digest.period import Periode, jour
from press_digest.report.dates import fr_datetime, libelle_periode

from ._sources import _source_names_for_pattern


def collect(
    pattern: Annotated[
        str | None,
        typer.Argument(help="Chaîne dans le nom des sources à cibler (insensible à la casse)."),
    ] = None,
    last: Annotated[
        int | None,
        typer.Option("--last", help="Derniers jours couverts, inclus, dans le fuseau du profil."),
    ] = None,
    date_from: Annotated[
        date | None,
        typer.Option("--from", help="Date de début incluse (AAAA-MM-JJ) à rattraper."),
    ] = None,
    no_extract: bool = typer.Option(
        False, help="Ne garde que le résumé RSS sans télécharger la page."
    ),
) -> None:
    """Collecte les articles publiés sur une période (la journée en cours, 3 jours le lundi)."""
    try:
        source_noms = _source_names_for_pattern(pattern)
    except ValueError as exc:
        typer.secho(f"ERREUR — {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=2) from exc

    edition = settings.load_profile_config().edition
    if last is not None and date_from is not None:
        typer.secho("ERREUR — choisissez `--last` ou `--from`, pas les deux.", fg=typer.colors.RED)
        raise typer.Exit(code=2)
    try:
        periode = (
            Periode.derniers_jours(last, edition.timezone)
            if last is not None
            else Periode.entre_dates(
                date_from, jour(datetime.now(UTC), edition.timezone), edition.timezone
            )
            if date_from is not None
            else Periode.derniers_jours(edition.jours_a_couvrir(), edition.timezone)
        )
    except ValueError as exc:
        typer.secho(f"ERREUR — {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=2) from exc

    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total} source(s)"),
            TimeElapsedColumn(),
            TextColumn("{task.fields[source]}"),
        ) as progress:
            task_id: TaskID | None = None

            def on_progress(state: CollectionProgress) -> None:
                nonlocal task_id
                if task_id is None:
                    progress.console.print(f"Collecte de {state.total_sources} source(s) RSS...")
                    if state.total_sources:
                        task_id = progress.add_task(
                            "Collecte RSS...", total=state.total_sources, source=""
                        )
                    return

                if state.source_done:
                    description = "en erreur" if state.source_failed else "terminée"
                else:
                    description = f"page {state.current_page}"
                progress.update(
                    task_id,
                    completed=state.completed_sources,
                    description=(
                        f"{description} · +{state.added} nouveaux, {state.skipped} ignorés"
                    ),
                    source=state.current_source or "",
                )

            report = collect_rss_sources(
                window_start=periode.start,
                extract_full_text=not no_extract,
                source_noms=source_noms,
                progress_callback=on_progress,
            )
    except ValueError as exc:
        typer.secho(f"ERREUR — {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=2) from exc
    typer.echo(
        f"Plage {libelle_periode(periode)} : +{report.added} article(s), {report.skipped} "
        f"ignoré(s)."
    )
    if report.entree_la_plus_ancienne and report.entree_la_plus_ancienne > periode.start:
        plus_ancienne = fr_datetime(report.entree_la_plus_ancienne)
        typer.secho(
            f"ATTENTION — le flux le plus profond ne remonte qu'au {plus_ancienne} : "
            "la plage demandée n'est pas accessible, rien de plus à rattraper ici.",
            fg=typer.colors.YELLOW,
        )
    if report.failed_sources:
        typer.secho(
            f"Flux en erreur ({len(report.failed_sources)}) : {', '.join(report.failed_sources)}",
            fg=typer.colors.YELLOW,
        )
