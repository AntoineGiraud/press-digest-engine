# Récap à date de parution et rendu à la journée

## Contexte

`collect` filtre sur `date_publication`, `render` filtre sur `date_collecte`. Après un rattrapage les deux
axes divergent : dans la base du profil réel, **54 articles publiés à J-11, 31 à J-8 et 13 à J-16 ont été
collectés aujourd'hui** et le récap du jour les revendique ; sur les deux derniers jours, 53 sujets par
parution contre 63 par collecte. Le § 7 du cahier (« toujours indiquer la date réelle de publication ») et
le § 4.B se jouent sur la parution. Tout est déjà en base (`raw_articles.date_publication`,
`raw_articles.sujet_id`) : **changer d'axe ne coûte aucun appel au modèle**.

Arbitrage de la revue (15/12) qui élargit le plan : **on simplifie le modèle de document**.
`1 render == 1 date ou une plage de dates`, toujours à la journée, **aucune fenêtre d'heures**. Rejouer une
journée passée (nouveau design, article récupéré depuis) **écrase l'entrée** : c'est voulu.

## Modèle retenu

1. `render` prend une journée (`--date`) ou une plage de journées (`--last` / `--from/--to`, défaut :
   aujourd'hui). **`--revue-id` disparaît.**
2. **Un document rendu = une ligne `revues_presse`**, clé `(date_edition, date_fin)` (`date_fin` `NULL`
   pour une journée). Re-rendre la même période écrase cette ligne ; une plage différente est sa propre
   ligne. L'« historique des revues » du § 9 tient là + dans les fichiers archivés.
3. Les dates du document sont les **dates de parution** ; `--sur collecte` bascule sur l'arrivée.
4. Le lundi, `run-daily` travaille en **samedi → lundi** (une plage de jours, pas 72 h).

**Objection § 7/§ 9 vérifiée, il n'y en a pas** : le cahier demande la date réelle de publication
(renforcée), l'historique et la recherche dans les anciennes revues (tenu par les lignes + l'archive), pas
un rejeu au byte près. Ce que ça coûte, écrit noir sur blanc : **le mail envoyé la veille n'est plus
rejouable** (l'email part de `revues_presse.contenu_html`, `delivery/email.py:47`) — le HTML posé dans
`<PROFILE_DIR>/data/revues-presse/` en devient le seul témoin. Les étapes R1/S6 du plan `20261215_02`
(archive fidèle) sont **abandonnées**.

## Étapes

- [x] **P1 · un axe dans le contexte** (`report/context.py`). `Axe = Literal["publication", "collecte"]` +
      `_date_d_axe(art, axe)`, appliqué aux **trois** endroits qui décident du contenu : le périmètre de
      `contexte_periode` (compteurs et sujets retenus), `_articles_par_sujet` (les articles listés sous
      chaque carte). `Periode` ne change pas d'une ligne.
- [x] **P2 · le document dit son axe et ce qui lui manque** (`report/context.py`, `report/summary.py`).
      `nb_non_analyses` intègre les `brut` publiés sur la plage à côté de `erreur_analyse` et `non_classe`
      (`STATUTS_NON_ANALYSES`) : la phrase du gabarit reste la bonne, `digest.html.j2` n'est pas touché.
      `_hint_rejeu` rend **une seule** commande (`analyze` seul prend déjà les `brut`). Sur l'axe non par
      défaut seulement, la puce d'en-tête se prolonge de `· dates de collecte`. `BilanPeriode` porte
      `nb_non_analyses` pour que la CLI le dise aussi : une journée dont tout le stock dort en `brut` n'est
      pas une journée vide.
- [x] **P3 · CLI `--sur`** (`cli.py`). `--sur publication|collecte`, défaut `publication`, valeur inconnue
      refusée (code 2). `periode_summary` et le message « plage vide » suivent l'axe : « 1 article(s)
      **publié(s)** » / « aucun article **publié** le … », « arrivé(s) » sur l'axe collecte. Ligne
      d'avertissement quand la plage porte des articles non analysés (le nombre + la commande).
- [x] **P4 · une ligne par période rendue** (`db/models.py`, `report/render.py`, `report/context.py`,
      `report/summary.py`, `cli.py`). Colonne `date_fin: date | None` (nullable, ajoutée par
      `ensure_missing_columns` — aucune migration à écrire) ; `render_periode_html` **écrit** la ligne de sa
      période (upsert sur la clé) au lieu de ne produire qu'un fichier ; suppression de `render_revue_html`,
      `contexte_edition`, `_bornes` et de l'option `--revue-id` ; `coverage_summary` dit des dates, plus des
      heures ; `type_edition` devient dérivé (`quotidienne` / `periode`) — le gabarit a déjà la branche
      `periode`. Le sujet du mail se cale sur la même formulation de plage.
- [x] **P5 · plus de fenêtres d'heures** (`period.py`, `ai/pipeline.py`, `config.py`, `cli.py`, profils).
      `Periode.fenetre_edition` et `EditionConfig.fenetre_heures` cèdent à `Periode.derniers_jours(n)` avec
      `jours_edition: 1` / `jours_edition_lundi: 3` en config (les clés `fenetre_*_heures` des YAML deviennent
      sans effet). `run_analysis` ancre ses liens sur la ligne de la période qu'il analyse au lieu de
      `date.today()`, `run-daily` = collecter ces jours → analyser ces jours → **rendre ces jours** → envoyer
      la ligne rendue. `type_edition = "lundi_weekend"` et sa mention d'en-tête et de sujet de mail tombent :
      le lundi dit « du 12 au 14 déc. ».
- [x] **P6 · README.** § Récap de période : le paragraphe « mais ne filtrent pas sur la même date » devient
      une phrase (les deux commandes parlent parution, `--sur collecte` bascule), la ligne `--revue-id`
      retirée de l'exemple, une phrase sur « re-rendre écrase la ligne de la période et l'archive ».

## Réutilisation

`Periode.entre_dates` / `derniers_jours` / `minuit_jour` / `fin_jour` (`period.py`) — les bornes de jour
sont déjà écrites, `fenetre_edition` est le seul intrus horaire.
`ensure_missing_columns` (`db/engine.py`) — accepte les nouvelles colonnes **nullable**, aucun Alembic.
`nom_fichier_periode` / `libelle_periode` / `duree_periode` (`report/dates.py`) — l'archive et le libellé
portent déjà les deux bornes.
`STATUTS_NON_ANALYSES` (`db/models.py`) — le compte déjà prêt à élargir aux `brut`.
La branche `{% if revue.type_edition == "periode" %}` du gabarit — l'en-tête sait déjà rendre une plage.

## Fichiers

`report/context.py` · `report/render.py` · `report/summary.py` · `cli.py` · `period.py` ·
`ai/pipeline.py` · `config.py` · `db/models.py` · `db/seed.py` (la démo pré-remplit une revue) ·
`delivery/email.py` · `report/templates/digest.html.j2` (sujet/mention week-end) ·
`profiles/example_famille/config.yaml` + `afc-profile/config.yaml` (clés `jours_*`) · `tests/` ·
`README.md`

## Vérification

- `uv run pytest && uv run ruff check --fix . && uv run ruff format . && uv run ty check` puis
  `prek run --all-files`.
- Tests dans `tests/test_report_periode.py` :
  - un article **publié dans la plage mais collecté après** y entre, un article collecté dans la plage mais
    publié avant en sort (l'inverse exact des deux assertions d'aujourd'hui, identiques par construction) ;
  - `axe="collecte"` fait basculer ces cartes et l'en-tête le dit ;
  - des `brut` publiés sur la plage → comptés dans le document, annoncés par la CLI ; une plage sans
    **aucun** article publié sort toujours code 1, sans fichier ;
  - `--sur` avec une valeur inconnue → code 2 ; les tests qui passaient par `--revue-id` se rejouent à la
    la date de la revue ;
  - **rendu qui écrit** : deux rendus de la même journée = une seule ligne, `contenu_html` écrasé ;
    `--from/--to` = une ligne de plus avec sa `date_fin`, les lignes quotidiennes intactes.
- Passe réelle sur `afc-profile`, le cas visé : `render --from <lundi du mois dernier> --to <aujourd'hui>`
  → un document de cinq semaines, **zéro article listé publié avant la borne**, une ligne en base portant
  ses deux dates ; sur une journée au choix, `render --date <jour>` puis `--sur collecte` → les deux
  chiffres différents (53 / 63 sur les deux derniers jours mesurés au plan `20261215_02`) et le premier qui
  ne contient aucun rattrapage ancien.
- `run-daily` un lundi (ou en forçant la date) : la passe collecte sam→lun, la ligne rendue porte
  `date_fin = lundi`, le mail porte le libellé de la plage.

## Limites

- `revue_sujets` reste la trace de la passe d'analyse : le rendu ne réécrit pas les liens, il recompose les
  cartes depuis les articles. La source du déjà-vu (« Nouveau » / « Rebond -Nj », S7 du plan
  `20261215_02`) se tranche là-bas.
- Les lignes déjà en base (`date_fin = NULL`) se lisent comme des journées : rien n'est réécrit.
- `analyze` seul continue de reprendre tout le stock `brut` (écart A1) : les fenêtres à la journée
  s'appliquent à `run-daily`, pas à une passe manuelle sans borne.
- Le nombre d'articles **par source, période contre période -1** n'est pas de ce plan : il demande sa
  section de document (plan suivant).
