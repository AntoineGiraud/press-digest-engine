from datetime import UTC, date, datetime
from pathlib import Path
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
from press_digest.collectors.feed_probe import probe_feed
from press_digest.collectors.rss import collect_rss_sources
from press_digest.config import SourceConfig, settings
from press_digest.db.seed import seed_demo_data, seed_from_profile
from press_digest.delivery.email import send_revue_email
from press_digest.period import Periode, jour
from press_digest.report.context import Axe
from press_digest.report.dates import fr_datetime, fr_intervalle, libelle_periode
from press_digest.report.render import (
    chemin_de_l_archive,
    id_ligne_rendue,
    render_periode_html,
)
from press_digest.report.summary import (
    coverage_summary,
    derniere_periode_rendue,
    periode_summary,
)

app = typer.Typer(help="Moteur de veille presse quotidienne assistée par IA.")


def _source_names_for_pattern(pattern: str | None) -> tuple[str, ...] | None:
    if pattern is None:
        return None
    sources = settings.load_sources(pattern)
    if not sources:
        raise ValueError(f"Aucune source du profil ne contient {pattern!r}.")
    return tuple(source.nom for source in sources)


@app.command("check-profile")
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


@app.command()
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


@app.command()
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
        report = collect_rss_sources(
            window_start=periode.start,
            extract_full_text=not no_extract,
            source_noms=source_noms,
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


@app.command()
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


@app.command()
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
    output: Annotated[Path, typer.Option(help="Fichier HTML de prévisualisation.")] = Path(
        "preview_revue.html"
    ),
    archive_name: Annotated[
        str | None,
        typer.Option(help="Nom du fichier d'archive (défaut: recap_<dates>.html)."),
    ] = None,
) -> None:
    """Génère le document d'une journée ou d'une plage de jours (la journée en cours par défaut).

    Le rendu recompose les sujets déjà analysés sans rappeler le LLM : il écrit l'archive dans le
    profil actif et range son chemin sur la ligne de la période (`revues_presse`). Re-rendre la même
    période remplace le fichier et la ligne ; une plage différente est sa propre ligne.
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

    bilan, html = render_periode_html(periode, axe=axe, archive_name=archive_name)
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
    typer.echo(f"Archivé dans {chemin_de_l_archive(periode, name=archive_name)}")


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


@app.command("run-daily")
def run_daily(
    max_articles: Annotated[
        int | None,
        typer.Option(help="Plafond d'articles analysés, sur les parutions les plus récentes."),
    ] = None,
    batch_size: Annotated[int, typer.Option(help="Taille des lots envoyés au LLM.")] = 15,
    send: bool = typer.Option(False, help="Envoyer l'email via Resend après génération."),
    rejouer_erreurs: Annotated[
        bool,
        typer.Option("--rejouer-erreurs", help="Renvoie au LLM les lots restés en échec."),
    ] = False,
) -> None:
    """Exécute le pipeline complet : collecte -> analyse IA -> rendu de la période (-> envoi)."""
    edition = settings.load_profile_config().edition
    # Le lundi remonte à samedi : le week-end publié entre deux passes reste dans le document
    periode = Periode.derniers_jours(edition.jours_a_couvrir(), edition.timezone)
    report = collect_rss_sources(window_start=periode.start)
    typer.echo(f"1/3 Collecte ({periode.jours} j) : +{report.added} article(s).")
    if report.failed_sources:
        typer.echo(f"       {len(report.failed_sources)} flux en erreur.")

    bilan = run_analysis(
        max_articles=max_articles,
        batch_size=batch_size,
        window_start=periode.start,
        window_end=periode.end,
        retry_statuts=(STATUT_ERREUR,) if rejouer_erreurs else (),
    )
    if bilan.revue_id is None:
        typer.echo("2/3 Analyse : aucun article brut à traiter.")
        return
    typer.echo(
        f"2/3 Analyse : ligne #{bilan.revue_id} générée — {coverage_summary(bilan.revue_id)}."
    )
    _afficher_bilan(bilan)

    render_periode_html(periode)
    path = chemin_de_l_archive(periode)
    ligne = id_ligne_rendue(periode)
    if send and ligne is not None:
        sent = send_revue_email(ligne)
        typer.echo(
            f"3/3 Rendu archivé dans {path} — envoi email : "
            f"{'OK' if sent else 'ignoré (config manquante)'}"
        )
    else:
        typer.echo(f"3/3 Document archivé dans {path}, chemin rangé sur la ligne de la période")


if __name__ == "__main__":
    app()
