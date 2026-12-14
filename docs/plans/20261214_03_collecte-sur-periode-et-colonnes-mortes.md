# Collecte sur période + suppression des colonnes sans usage

## Context

`render` sait couvrir une période, `collect` non : il ne connaît que des heures glissantes depuis
`now` (`collectors/rss.py:35`), donc `collect --hours 168` et `render --last 7` ne désignent pas la
même semaine. Trois dettes suivent de là, toutes des mouvements ou des suppressions — **aucune
nouvelle fonctionnalité**.

## Décisions actées

| Question | Choix |
| --- | --- |
| `--to` côté collecte | **Non.** Le collecteur n'a aucune borne haute (`rss.py:88`) et `run_analysis` prend tous les articles `brut` (`pipeline.py:428`) : une borne haute ne ferait que perdre les articles datés « futur » (flux en UTC+1). |
| `--hours` | **Remplacé** par `--last` / `--from`, une seule grammaire de fenêtre dans l'outil. |
| `est_prioritaire_jour` | **Supprimé**, avec sa consigne de prompt et `top_prioritaires_max` : le tri P1→P4 dit déjà ce qui prime. |
| `web/` | Déjà réglé : jamais suivi par git, rien à faire. |
| `coverage_summary` en heures | **Constat retiré** : le plan `20261214_02` a déjà tranché (72 h ≠ 3 jours). |

## Approche

### 1. `period.py` — la période quitte `report/`

Sinon `collectors/` importer `report/`. Mouvement, pas de réécriture :

- `press_digest/period.py` ← `Periode` **dépouillé** (`start`, `end`, `timezone`, `derniers_jours`,
  `entre_dates`, `jours`, `contient`) + `zone`, `jour`, `minuit_jour`, `fin_jour`, `local`, aujourd'hui
  dans `report/dates.py`.
- `report/dates.py` ne garde que les formats FR (`fr_date`, `fr_datetime`, `fr_date_courte`,
  `fr_intervalle`, `MOIS_COURTS`) et reçoit `libelle_periode`, `duree_periode`, `nom_fichier_periode` :
  les propriétés de présentation de `Periode` deviennent des fonctions.
- 5 sites d'appel à réécrire : `render.py:111`, `summary.py:41-43`, `cli.py:333`, `context.py`
  (en-tête), plus les imports.

### 2. La règle 24 h / 72 h retourne au profil

`EditionConfig.fenetre_heures(now)` dans `config.py`, à côté des seuils qu'elle lit (`:13-14`, qui
valent déjà 24 et 72 par défaut). `compute_window_hours` disparaît de `rss.py`, et avec lui l'import
`ai → collectors` (`pipeline.py:26`).

### 3. `collect --last / --from`

- `collect_rss_sources(*, window_start: datetime | None = None, ...)` remplace `window_hours` :
  **une seule borne en entrée**, le collecteur n'a jamais eu de borne haute. `window_start=None` =
  `now - edition.fenetre_heures(now)`, comportement actuel.
- `CollectionReport` perd `hours`, gagne `fenetre_heures` (propriété calculée sur ses bornes).
- CLI : `--last N` / `--from AAAA-MM-JJ`, exclusifs, **aucune option = comportement actuel**. Le
  défaut du jour et le `run-daily` passent par la règle du profil, pas par `--last 1` (sinon le
  lundi perdrait ses 72 h).
- Le filtre reste sur `date_publication`, celui de `render` sur `date_collecte` : un article rattrapé
  aujourd'hui paraît dans le récap d'aujourd'hui. Une phrase dans le README.

### 4. La fenêtre de l'analyse dit la vérité

`analyze` seul ne transmet pas la fenêtre (`cli.py:205`), contrairement à `run-daily` (`cli.py:360`) :
`collect --hours 168 && analyze` enregistre une édition qui **annonce « fenêtre 24 h »** en couvrant 7
jours. `run_analysis` prend `window_start` par défaut sur `min(date_collecte)` des articles retenus.
C'est la période réellement couverte, et ça supprime le dernier réinvestissement de la règle 24/72
hors collecte.

### 5. Colonnes sans usage

Suppression de `revues_presse.chemin_pdf` (`models.py:86`), `sujets.est_sauvegarde` (`:57`),
`opportunites_com.brouillon_genere` (`:108`), `revue_sujets.est_prioritaire_jour` (`:96`) — avec la
ligne 4 du prompt technique (`digest_system.j2:23`, à renommer en 4./5.), le champ de sortie
(`ai/schemas.py:28`), son écriture (`pipeline.py:232`), le seed (`db/seed.py:225,231`),
`edition.top_prioritaires_max` (`config.py:16`) et ses deux occurrences dans le profil d'exemple.

Aucune migration : `ensure_missing_columns` n'ajoute jamais rien qu'on retire, les bases existantes
gardent des colonnes que plus personne ne lit. Une clé `top_prioritaires_max` restée dans un `profile.yaml`
métier est **ignorée** par Pydantic, rien ne casse.

### 6. Une ligne de diagnostic (seule chose ajoutée)

Rattraper large ne marche que si le flux remonte jusque-là — un flux expose 10 à 50 entrées, et
`collect --from` sur une plage plus ancienne ne rapporte **rien et ne le dit pas**.
`CollectionReport` garde la date la plus ancienne rencontrée par flux (`feed_probe.py:55` a déjà cette
forme) et la CLI écrit, quand la borne demandée est plus ancienne :
`le flux le plus profond ne remonte qu'au 03/12/2026 : la plage demandée n'est pas accessible.`
Si ça te semble superflu, c'est le point 6 et lui seul à couper.

## Réutilisation

`Periode.derniers_jours` / `entre_dates` et `minuit_jour` (`report/context.py:44`, `report/dates.py:33`)
— la fenêtre calendaire déjà utilisée par `render`, déplacée et réutilisée telle quelle par `collect`.
`FeedProbe.nb_entrees` / `dernier_item` (`feed_probe.py:55`) — la forme du diagnostic de profondeur.
`edition.fenetre_semaine_heures` / `fenetre_lundi_heures` (`config.py:13`) — les seuils, déjà là.
`tests/conftest.py::in_memory_engine` / `app_settings` — tests sans `.env` ni réseau.

## Étapes

- [x] **S1.** `period.py` : `Periode` dépouillé + `zone`/`jour`/`minuit_jour`/`fin_jour`/`local` ;
      formats FR et `libelle_periode`/`duree_periode`/`nom_fichier_periode` dans `report/dates.py` ;
      5 sites d'appel réécrits. `uv run pytest` vert à ce point (déplacement prouvé avant feature).
- [x] **S2.** `EditionConfig.fenetre_heures(now)` ; `compute_window_hours` supprimé de `rss.py` ;
      import `ai → collectors` coupé ; tests de fenêtre déplacés.
- [x] **S3.** `collect_rss_sources(window_start=...)` remplace `window_hours` ;
      `CollectionReport.fenetre_heures` ; CLI `--last` / `--from` exclusifs.
- [x] **S4.** `run_analysis` : fenêtre par défaut = `min(date_collecte)` des articles retenus.
- [x] **S5.** Suppression des 4 colonnes, de leur consigne de prompt et de `top_prioritaires_max`.
- [x] **S6.** Ligne de diagnostic de profondeur de flux.
- [x] **S7.** README (grammaire de fenêtre commune, note `date_publication` / `date_collecte`) + harnais.

## Fichiers

`period.py` **nouveau** · `report/{dates,context,render,summary}.py` · `cli.py` ·
`collectors/rss.py` · `ai/{pipeline,schemas}.py` · `ai/prompts/digest_system.j2` ·
`config.py` · `db/{models,seed}.py` · `profiles/example_famille/{config.yaml,prompts/editorial.md}` ·
`tests/{test_collectors,test_pipeline_window,test_schema}.py` · `README.md`

## Vérification

```bash
uv run ruff check --fix . && uv run ruff format .
uv run ty check && uv run pytest && prek run --all-files
```

- `test_collectors.py` : les deux tests de `compute_window_hours` deviennent ceux de
  `EditionConfig.fenetre_heures` ; `--hours` → `window_start`.
- `test_pipeline_window.py::test_a_defaut_la_fenetre_vient_des_seuils_du_profil` devient « la fenêtre
  par défaut est celle des articles retenus ».
- `test_schema.py:18` : `chemin_pdf` sort du schéma historique posé par le test.
- Manuel : `collect --last 7` puis `render --last 7` → mêmes bornes annoncées des deux côtés ;
  `collect --from 2020-01-01` sur le profil réel → la ligne de diagnostic, pas un `+0` muet.

## Limites

Les entrées sans `published_parsed` restent écartées (`rss.py:86`, colonne NOT NULL) : un rattrapage
ne les retrouvera pas. La profondeur de flux varie par source, la ligne de diagnostic ne cite que la
plus profonde.
