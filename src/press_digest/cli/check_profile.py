from typing import Annotated

import typer

from press_digest.collectors.feed_probe import probe_feed
from press_digest.config import SourceConfig, settings
from press_digest.report.dates import fr_datetime


def check_profile(
    sonder_flux: Annotated[
        bool,
        typer.Option(
            "--sonder-flux",
            help="Sonde les sources non collectées pour retrouver un flux RSS existant (réseau).",
        ),
    ] = False,
) -> None:
    """Valide la structure, les YAML et les prompts du PROFILE_DIR actif."""
    typer.echo(f"Vérification du profil : {settings.profile_dir.resolve()}")
    cfg = settings.load_profile_config()
    themes = settings.load_themes()
    sources = settings.load_sources()

    # Un prompt vide ne plante pas l'analyse, il ampute silencieusement la consigne éditoriale
    prompts_dir = settings.profile_dir / "prompts"
    empty = [
        name
        for name in ("context.md", "editorial.md")
        if not (prompts_dir / name).is_file()
        or not (prompts_dir / name).read_text(encoding="utf-8").strip()
    ]
    if empty:
        typer.secho(
            f"ERREUR — prompt(s) manquant(s) ou vide(s) : {', '.join(empty)}",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1)

    rss_sources = sum(1 for s in sources if s.methode_collecte == "rss")
    typer.echo(f"OK — Édition : {cfg.edition.nom}")
    typer.echo(
        f"OK — {len(themes)} thématique(s), {len(sources)} source(s) dont "
        f"{rss_sources} collectable(s) en RSS."
    )
    if rss_sources < len(sources):
        typer.echo(
            f"Attention — {len(sources) - rss_sources} source(s) en méthode 'search' ne sont "
            "pas encore collectées par le moteur."
        )
        if sonder_flux:
            _sonder_flux([s for s in sources if s.methode_collecte != "rss"])
    elif sonder_flux:
        typer.echo("Sondage — toutes les sources du profil sont déjà en RSS.")


def _sonder_flux(sources: list[SourceConfig]) -> None:
    """Lit seulement : propose les flux découverts, ne réécrit jamais le profil."""
    typer.echo(f"\nSondage de {len(sources)} source(s) sans flux RSS (lecture seule)...")
    trouvés = 0
    for source in sources:
        résultat = probe_feed(source.nom, source.url_flux)
        if résultat.collectable:
            trouvés += 1
            typer.secho(
                f"  FLUX   {source.nom} — {résultat.flux}\n"
                f"         {résultat.nb_entrees} entrée(s), dernière "
                f"{fr_datetime(résultat.dernier_item)}",
                fg=typer.colors.GREEN,
            )
            typer.echo("         → activer : methode_collecte: rss avec cette url_flux")
        else:
            typer.echo(
                f"  AUCUN  {source.nom} — {résultat.motif} "
                f"({résultat.candidates_testes} candidat(s) testé(s))"
            )
    typer.echo(
        f"\nSondage : {trouvés} flux disponible(s) à activer, "
        f"{len(sources) - trouvés} source(s) sans point d'entrée machine constaté."
    )
