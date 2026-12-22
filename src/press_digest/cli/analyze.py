from typing import Annotated

import typer

from press_digest.ai.pipeline import (
    STATUT_BRUT,
    STATUT_ERREUR,
    STATUT_FILTRE,
    STATUT_IGNORE,
    STATUT_NON_CLASSE,
    AnalysisReport,
    get_analysis_stats,
    run_analysis,
)
from press_digest.report.summary import coverage_summary

from ._sources import _source_names_for_pattern


def analyze(
    pattern: Annotated[
        str | None,
        typer.Argument(help="Chaîne dans le nom des sources à cibler (insensible à la casse)."),
    ] = None,
    max_articles: Annotated[
        int | None,
        typer.Option(help="Plafond optionnel d'articles à traiter (illimité par défaut)."),
    ] = None,
    batch_size: Annotated[int, typer.Option(help="Taille des lots envoyés au LLM.")] = 15,
    rejouer_erreurs: Annotated[
        bool,
        typer.Option("--rejouer-erreurs", help="Renvoie au LLM les lots restés en échec."),
    ] = False,
    rejouer_non_classes: Annotated[
        bool,
        typer.Option(
            "--rejouer-non-classes", help="Renvoie au LLM les articles qu'il n'a pas classés."
        ),
    ] = False,
) -> None:
    """Analyse les articles en attente via LLM et alimente la revue du jour."""
    try:
        source_noms = _source_names_for_pattern(pattern)
    except ValueError as exc:
        typer.secho(f"ERREUR — {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=2) from exc

    statuts_cibles: tuple[str, ...] = ()
    if rejouer_erreurs:
        statuts_cibles += (STATUT_ERREUR,)
    if rejouer_non_classes:
        statuts_cibles += (STATUT_NON_CLASSE,)

    stats = get_analysis_stats(source_noms=source_noms)
    typer.echo(
        f"État de la base : {stats[STATUT_BRUT]} à traiter (brut) | "
        f"{stats[STATUT_FILTRE]} déjà retenus | {stats[STATUT_IGNORE]} ignorés | "
        f"{stats[STATUT_ERREUR]} en échec | {stats[STATUT_NON_CLASSE]} non classés."
    )

    if stats[STATUT_BRUT] == 0 and not statuts_cibles:
        typer.echo(
            "Aucun article brut à analyser — un lot en échec se rejoue avec --rejouer-erreurs."
        )
        raise typer.Exit(code=0)

    bilan = run_analysis(
        max_articles=max_articles,
        batch_size=batch_size,
        retry_statuts=statuts_cibles,
        source_noms=source_noms,
    )
    if bilan.revue_id is None:
        typer.echo("Analyse sans effet : aucun article dans les statuts demandés.")
        return
    typer.echo(
        f"Analyse terminée — ligne #{bilan.revue_id} à jour, {coverage_summary(bilan.revue_id)}."
    )
    _afficher_bilan(bilan)


def _afficher_bilan(bilan: AnalysisReport) -> None:
    """Dit ce que la passe a réellement analysé, et comment récupérer ce qui a manqué."""
    typer.echo(
        f"       {bilan.lots_ok}/{bilan.lots_total} lot(s) analysé(s), "
        f"{bilan.articles_analyses} article(s) passés par l'IA"
        + (
            f", {bilan.decoupages} lot(s) découpé(s) après réponse invalide"
            if bilan.decoupages
            else ""
        )
        + "."
    )
    if bilan.lots_en_echec:
        typer.secho(
            f"       ERREUR — {len(bilan.ids_en_erreur)} article(s) non analysés "
            f"(lots en échec : {_ids(bilan.ids_en_erreur)}) — "
            "relancer avec `press-digest analyze --rejouer-erreurs`",
            fg=typer.colors.RED,
        )
    if bilan.hors_fenetre:
        typer.echo(
            f"       {bilan.hors_fenetre} article(s) paru(s) avant la fenêtre restent en base : "
            "un `analyze` seul les traite, pas l'édition du jour."
        )
    if bilan.ids_non_classes:
        typer.secho(
            f"       ATTENTION — {len(bilan.ids_non_classes)} article(s) ignorés par le modèle "
            f"sans être classés ({_ids(bilan.ids_non_classes)}) — "
            "relancer avec `press-digest analyze --rejouer-non-classes`",
            fg=typer.colors.YELLOW,
        )


def _ids(ids: tuple[int, ...], limite: int = 8) -> str:
    vus = ", ".join(str(i) for i in ids[:limite])
    return vus + (f" … (+{len(ids) - limite})" if len(ids) > limite else "")
