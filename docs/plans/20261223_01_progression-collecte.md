# Progression de la commande `collect`

## Contexte

`collect` ne montre actuellement aucun avancement : la CLI appelle `collect_rss_sources`, qui parcourt les sources RSS puis les pages sans signal de progression. `analyze` utilise déjà Rich (`Progress`, barre, temps écoulé et compteur d’articles) dans `src/press_digest/ai/pipeline.py`.

Objectif : annoncer le nombre de sources RSS actives à collecter, puis afficher une progression par source avec les nouveaux articles rencontrés en direct.

## Constats à réutiliser

- `src/press_digest/cli/collect.py` : résolution du filtre `pattern`, période, appel au collecteur et bilan final.
- `src/press_digest/collectors/rss.py` : sélection des sources actives `rss`, filtre `source_noms`, parcours des pages, compteurs `added` / `skipped`, erreurs de flux.
- `src/press_digest/ai/pipeline.py` : exemple Rich `Progress` à reproduire pour l’affichage.
- `tests/test_collectors.py` et `tests/test_cli_sources.py` : fixtures SQLite en mémoire, mocks HTTP et tests CliRunner existants.

## Approche validée

- Le collecteur émet un callback optionnel avec un snapshot typé : total des sources, source/page courante, compteurs cumulés et fin de source (y compris en erreur).
- Au premier événement, avant le premier appel HTTP, la CLI affiche `Collecte de N source(s) RSS...`. Le total vient de la même requête que la collecte : sources actives `rss`, filtrées par `source_noms`, pas du YAML brut.
- Dans la CLI, Rich affiche une barre dont le total est le nombre de sources. La barre avance uniquement quand une source est terminée, réussie ou en échec ; la pagination reste dans la description (`source`, `page`).
- Les compteurs cumulés `+nouveaux` et `ignorés` sont mis à jour pendant le parcours, dès qu’une entrée est acceptée puis à chaque page, pour suivre aussi les longs flux. Le bilan final `CollectionReport` et ses messages restent inchangés.
- Exemple de rendu : `Collecte RSS — 2/4 sources · DREES, page 2 · +12 nouveaux, 3 ignorés · 00:12`.
- Le callback est optionnel pour les autres appelants : pas de dépendance Rich dans `collectors/rss.py`, pas de changement de schéma en base, pas de nouvelle dépendance (Rich est déjà utilisé par `analyze`).

## Fichiers à modifier

- `src/press_digest/cli/collect.py`
- `src/press_digest/collectors/rss.py`
- `tests/test_collectors.py`
- `tests/test_cli_sources.py`

## Étapes

- [x] Factoriser la sélection des sources RSS et définir le snapshot/callback de progression.
- [x] Émettre le total avant le parcours, puis les mises à jour de compteurs et de fin de source.
- [x] Brancher un `Progress` Rich dans `collect`, avec une description source/page et les compteurs en direct.
- [x] Adapter les mocks de la CLI et ajouter les tests du callback, du total filtré, de la pagination et des erreurs.
- [x] Exécuter lint, typage, tests et hooks du projet.

## Vérification

Tests SQLite en mémoire avec HTTP mocké : total exact avec pattern, avancement une fois par source, compteurs `added`/`skipped`, source en échec et zéro source. Vérifier aussi la sortie CLI avec `CliRunner`, puis lancer `uv run ruff check --fix . && uv run ruff format .`, `uv run ty check`, `uv run pytest` et `prek run --all-files`.
