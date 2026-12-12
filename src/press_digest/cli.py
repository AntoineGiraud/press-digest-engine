import typer

from press_digest.ai.pipeline import run_analysis
from press_digest.collectors.rss import collect_rss_sources, compute_window_hours
from press_digest.config import settings
from press_digest.db.seed import seed_from_profile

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
def seed() -> None:
    """Initialise la BDD et synchronise les thématiques et sources du profil."""
    themes_added, sources_added = seed_from_profile()
    typer.echo(
        f"Base initialisée ({settings.database_url}) : "
        f"+{themes_added} thématique(s), +{sources_added} source(s)."
    )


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
    max_articles: int = typer.Option(60, help="Nombre max d'articles bruts à traiter."),
) -> None:
    """Analyse les articles bruts via LLM et génère la revue en base."""
    revue_id = run_analysis(max_articles=max_articles)
    if revue_id is None:
        typer.echo("Aucun article brut à analyser.")
    else:
        typer.echo(f"Analyse terminée — Revue #{revue_id} créée en base.")


if __name__ == "__main__":
    app()
