from pathlib import Path
from typing import Annotated

import typer

from press_digest.ai.pipeline import get_analysis_stats, run_analysis
from press_digest.collectors.rss import collect_rss_sources, compute_window_hours
from press_digest.config import settings
from press_digest.db.seed import seed_demo_data, seed_from_profile
from press_digest.delivery.email import render_revue_html, send_revue_email

app = typer.Typer(help="Moteur de veille presse quotidienne assistée par IA.")


@app.command("check-profile")
def check_profile() -> None:
    """Valide la structure et les fichiers YAML du PROFILE_DIR actif."""
    typer.echo(f"Vérification du profil : {settings.profile_dir.resolve()}")
    cfg = settings.load_profile_config()
    themes = settings.load_themes()
    sources = settings.load_sources()

    typer.echo(f"OK — Édition : {cfg.edition.nom}")
    typer.echo(f"OK — {len(themes)} thématique(s), {len(sources)} source(s) chargée(s).")


@app.command()
def seed(
    demo: Annotated[
        bool, typer.Option("--demo", help="Injecte une revue de démo si la base est vide.")
    ] = False,
) -> None:
    """Initialise la BDD et synchronise les thématiques et sources du profil."""
    themes_added, sources_added = seed_from_profile()
    typer.echo(
        f"Base initialisée ({settings.database_url}) : "
        f"+{themes_added} thématique(s), +{sources_added} source(s)."
    )
    if demo:
        revue_id = seed_demo_data()
        if revue_id is not None:
            typer.echo(f"Données de démo injectées — Revue #{revue_id} créée.")
        else:
            typer.echo("Données de démo ignorées (une revue existe déjà en base).")


@app.command()
def collect(
    hours: int | None = typer.Option(
        None, help="Fenêtre de collecte en heures (défaut: 24h ou 72h le lundi)."
    ),
    no_extract: bool = typer.Option(
        False, help="Ne garde que le résumé RSS sans télécharger la page."
    ),
) -> None:
    """Collecte les articles récents depuis les sources RSS actives."""
    window = hours if hours is not None else compute_window_hours()
    added, skipped = collect_rss_sources(window_hours=window, extract_full_text=not no_extract)
    typer.echo(f"Collecte terminée (fenêtre {window}h) : +{added} article(s), {skipped} ignoré(s).")


@app.command()
def analyze(
    max_articles: Annotated[int, typer.Option(help="Nombre max d'articles bruts à traiter.")] = 60,
    batch_size: Annotated[int, typer.Option(help="Taille des lots envoyés au LLM.")] = 15,
    force: Annotated[
        bool,
        typer.Option(
            "--force", help="Forcer une nouvelle analyse même si une revue existe aujourd'hui."
        ),
    ] = False,
) -> None:
    """Analyse les articles bruts via LLM et génère la revue en base."""
    stats = get_analysis_stats()
    typer.echo(
        f"État de la base : {stats['brut']} à traiter (brut) | "
        f"{stats['filtre']} déjà retenus | {stats['ignore']} ignorés."
    )

    if stats["revue_today"] and not force:
        typer.echo("Une revue existe déjà pour aujourd'hui. Utilise --force pour relancer.")
        raise typer.Exit(code=0)

    if stats["brut"] == 0:
        typer.echo("Aucun nouvel article brut à analyser.")
        raise typer.Exit(code=0)

    revue_id = run_analysis(max_articles=max_articles, batch_size=batch_size, force=force)
    typer.echo(f"Analyse terminée — Revue #{revue_id} créée en base.")


@app.command()
def render(
    revue_id: Annotated[
        int | None, typer.Option(help="ID de la revue (dernière par défaut).")
    ] = None,
    output: Annotated[Path, typer.Option(help="Fichier HTML de prévisualisation.")] = Path(
        "preview_revue.html"
    ),
) -> None:
    """Génère le rendu HTML d'une revue et l'écrit dans un fichier local."""
    rid, html = render_revue_html(revue_id=revue_id)
    output.write_text(html, encoding="utf-8")
    typer.echo(f"Revue #{rid} rendue dans {output.resolve()}")


@app.command("run-daily")
def run_daily(
    send: bool = typer.Option(False, help="Envoyer l'email via Resend après génération."),
) -> None:
    """Exécute le pipeline complet : collecte -> analyse IA -> rendu HTML (-> envoi)."""
    added, _ = collect_rss_sources()
    typer.echo(f"1/3 Collecte : +{added} article(s).")

    revue_id = run_analysis()
    if revue_id is None:
        typer.echo("2/3 Analyse : aucun article brut à traiter.")
        return
    typer.echo(f"2/3 Analyse : Revue #{revue_id} générée.")

    _, _ = render_revue_html(revue_id=revue_id)
    if send:
        sent = send_revue_email(revue_id=revue_id)
        typer.echo(f"3/3 Envoi email : {'OK' if sent else 'ignoré (config manquante)'}.")
    else:
        typer.echo("3/3 Rendu HTML sauvegardé en base (option --send non activée).")


if __name__ == "__main__":
    app()
