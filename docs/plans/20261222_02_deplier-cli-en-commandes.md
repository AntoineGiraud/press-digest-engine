# Déplier la CLI en modules de commandes

## Context

`src/press_digest/cli.py` concentre les commandes `check-profile`, `seed`, `collect`, `analyze`, `render` et `run-daily`, ainsi que leurs helpers. Le point d’entrée déclaré est `press-digest = "press_digest.cli:app"`.

`run_daily` n’est pas utilisé et le plan de tags du dépôt le classe déjà hors MVP. L’objectif est de réduire `cli.py` en isolant les commandes dans `cli/{commande}.py`, sans changer leur interface.

## Approach

Transformer `cli.py` en package `cli/` avec les modules `check_profile.py`, `seed.py`, `collect.py`, `analyze.py` et `render.py`. Conserver `app` dans `cli/__init__.py` et enregistrer explicitement les fonctions avec `app.command(...)` pour préserver `press_digest.cli:app` sans imports circulaires. Ajouter `cli/__main__.py` pour conserver `python -m press_digest.cli`.

Supprimer `run_daily` et ses imports devenus inutiles (`send_revue_email`, `id_ligne_rendue`). Adapter les tests qui patchent les dépendances via `press_digest.cli`, et mettre à jour les mentions actuelles du README. Ne pas réécrire les plans historiques.

## Files to modify

- `src/press_digest/cli.py` → `src/press_digest/cli/__init__.py`, `__main__.py`, `_sources.py` et les cinq modules de commandes.
- `tests/test_cli_sources.py` et `tests/test_report_periode.py` pour patcher `settings` et les appels dans les modules qui les utilisent réellement, dont `_sources.py`.
- `README.md` pour l’architecture, le pipeline manuel et la suppression de `run-daily`, y compris l’exemple cron.
- `pyproject.toml` reste inchangé si `press_digest.cli:app` est préservé.

## Reuse

Déplacer `_source_names_for_pattern` dans `_sources.py` pour `collect` et `analyze`. Garder `_sonder_flux` avec `check-profile`, `_afficher_bilan`/`_ids` avec `analyze`, et `_suggestion_derniere_periode` avec `render`. Réutiliser les implémentations existantes de `settings`, `Periode`, `collect_rss_sources`, `run_analysis`, `render_periode_html` et des helpers de reporting, sans factoriser les validations de période à ce stade.

## Steps

- [x] Confirmer l’extraction de toutes les commandes.
- [x] Créer le package CLI et enregistrer les commandes dans l’ordre actuel, sans changer leurs options ni codes de sortie.
- [x] Extraire `_source_names_for_pattern` dans `_sources.py` et les helpers propres à chaque commande.
- [x] Supprimer `run_daily` et nettoyer les imports.
- [x] Adapter les tests et les références actuelles du README, notamment le cron.

## Verification

- `uv run ruff check . && uv run ruff format --check .`
- `uv run ty check`
- `uv run pytest`
- `uv run press-digest --help` et `uv run python -m press_digest.cli --help` ; vérifier les cinq commandes conservées et l’absence de `run-daily`.
- `prek run --all-files` si disponible.
