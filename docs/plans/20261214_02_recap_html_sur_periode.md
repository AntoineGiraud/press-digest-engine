# Récap HTML sur période (`--last` / `--from` / `--to`) + sortie du rendu hors de `email.py`

## Context

**Le besoin.** `render` ne sait sortir qu'**une édition déjà constituée** : `render [revue_id]` rend la
dernière ligne de `revues_presse`, ou une revue désignée par son id. Impossible de répondre à
« qu'est-ce qui est arrivé la semaine dernière ? » alors que **les données le permettent** : chaque
article porte `date_collecte`, chaque sujet est rattaché aux articles qui l'ont fait naître, et les
dernières passes ont persisté `coverage_from` / `coverage_to` sur chaque édition. On ne peut pas non
plus « relancer pour hier » : `collect_rss_sources` calcule sa fenêtre depuis `now`
(`collectors/rss.py::compute_window_hours`) et ne sait pas revenir en arrière.

Résultat actuel : un récap jour, et rien d'autre.

**Le défaut de rangement.** Tout le rendu du rapport (contexte, stats, Jinja, archivage, lignes CLI)
vit dans `src/press_digest/delivery/email.py`, un module dont le seul rôle devrait être l'envoi
Resend. Le nom est un mensonge d'architecture : `render_revue_html` n'a rien à faire dans
« delivery/email », et c'est justement là qu'il faut ajouter la période. Les deux changements sont
liés : autant poser la période **dans le module qui doit l'accueillir**.

**Contraintes du dépôt** (`AGENTS.md`) : SQLModel uniquement (pas de SQL brut SQLite), aucun libellé
métier en dur dans `src/`, tests sur SQLite en mémoire avec réseau/LLM mockés, harnais
`ruff` + `ty` + `pytest` + `prek`.

## Décisions déjà actées

| Question | Choix |
| --- | --- |
| Contenu du récap | **Recomposition de ce qui a déjà été analysé** — aucun appel LLM, gratuit et reproductible. Pas de « synthèse hebdo » régénérée par le modèle. |
| Forme | C'est **le rôle de `render`** : par défaut la dernière journée, `--last 7` pour 7 jours, `--from/--to` pour une plage explicite. |
| Persistance | **Aucune ligne en base** : HTML dans `--output` + archive du profil. On ne touche pas au schéma. |
| Base de la fenêtre | **`date_collecte`** — « les articles arrivés », même base que les compteurs déjà affichés. |

Deux conséquences assumées de « `render` devient rendu sur période » :

- `--revue-id` **reste** et garde son sens : rejouer fidèlement une édition publiée (ses sujets à elle,
  tels qu'au moment de la publication). C'est le seul mode qui retrouve le `contenu_html` stocké.
- `run-daily` **ne change pas** : il appelle `render_revue_html(revue_id=bilan.revue_id)` et écrit dans
  `revues_presse.contenu_html`, dont `send_revue_email` a besoin. Le mode période n'écrit rien en base.

## Approche

### 1. Un module `report/`, `email.py` réduit à l'email

```text
src/press_digest/report/
├── context.py    # de quoi est fait un rapport : à partir d'une revue OU d'une période
├── render.py     # moteur Jinja + render_revue_html / render_periode_html + archive_revue_html
├── summary.py    # les lignes CLI : coverage_summary (édition), periode_summary (période)
└── templates/digest.html.j2   # déplacé (git mv) depuis delivery/templates/
```

- `delivery/email.py` ne garde que `email_subject` et `send_revue_email` (il importe `report` pour le
  sujet daté).
- Le chemin des templates suit la constante `TEMPLATES_DIR` déjà calculée relativement au module.
- Déplacements sans réécriture de logique : `fr_date`, `fr_datetime`, `_zone`, `_local`,
  `_articles_in_window`, `_hint_rejeu` déménagent tels quels.
- Aucune boucle import circulaire : `report` ne dépend que de `config` + `db.models`,
  `delivery/email.py` dépend de `report`, `cli.py` dépend des deux.

### 2. Un constructeur de contexte, deux portes d'entrée

`context.py` expose un assemblage unique `_assemble(...)` appelé par deux fabrications :

| | Édition (`render_revue_html`) | Période (`render_periode_html`) |
| --- | --- | --- |
| Sujets retenus | liens `RevueSujet` de la revue | sujets portant **≥ 1 article avec `date_collecte` ∈ [start, end]** |
| Articles listés sous un sujet | tous (comportement actuel, inchangé) | **filtrés sur la fenêtre** |
| Compteurs (`stats`) | `scope = "edition"` | `scope = "periode"` |
| Badge d'un sujet | `Suivi` si `statut_nouveaute = nouveau_developpement` | aucun badge : `statut_nouveaute` n'a pas de sens à l'échelle d'une semaine |
| En-tête | « Édition du … · quotidienne / couvre le week-end » | « Récap de période · N jours » |
| Après rendu | `revue.contenu_html` écrit en base | rien |
| Archivage | `<date_edition>_<type_edition>.html` | `recap_<from>_au_<to>.html` |

Signatures visées :

```python
# report/render.py
def render_revue_html(revue_id=None, *, target_engine=None, app_settings=None) -> tuple[int, str]: ...
def render_periode_html(periode: Periode, *, target_engine=None, app_settings=None) -> str: ...
def archive_periode_html(periode: Periode, html: str, *, name=None, ...) -> Path: ...
```

`Periode` (dataclass dans `context.py`) porte `start`, `end` (aware UTC), le nombre de jours et deux
constructeurs : `derniers_jours(n, tz, now)` — n derniers jours **calendaires dans le fuseau du
profil**, bornés à `now` — et `entre_dates(d1, d2, tz)` — dates inclusives, `end` à la fin de journée.
Le fuseau vient de `edition.timezone` via `_zone` (déjà écrit).

À réutiliser tel quel : `_articles_in_window(...)` pour borner à la fois les stats **et** les articles
affichés, `settings.load_profile_config()` pour le fuseau et les libellés, `archive_revue_html` comme
modèle d'archivage dans `<PROFILE_DIR>/data/revues-presse/`.

### 3. CLI

```bash
uv run press-digest render                          # dernière journée calendaire → maintenant
uv run press-digest render --last 7                 # 7 derniers jours
uv run press-digest render --from 2026-12-01 --to 2026-12-07
uv run press-digest render --revue-id 12            # rejoue l'édition publiée, telle quelle
uv run press-digest render --last 7 --no-archive --output recap.html
```

- `--last` (défaut `1`, `>= 1`) / `--from` + `--to` (`date`, du/format ISO) / `--revue-id` :
  **mutuellement exclusifs**, message d'erreur explicite qui dit quoi garder.
- Sans `--revue-id`, `render` ne rend plus « la dernière revue » mais **la période demandée** ;
  l'aide de la commande le dit, et la sortie CLI affiche `Période du … au … (N jours) : X article(s)
  arrivé(s), Y sujet(s) retenu(s)` au lieu de `Revue #12 rendue dans …`.
- **Fenêtre vide = pas de fichier** : message disant qu'aucun article n'est arrivé sur la plage, avec
  l'id de la dernière édition enregistrée et la commande `--revue-id` pour la rejouer, puis
  `raise typer.Exit(code=1)` (rien n'est archivé, donc rien d'envoyable par erreur).

### 4. Gabarit `digest.html.j2`

- `type_labels` gagne une entrée `periode` ; l'en-tête affiche la borne en jours quand la fenêtre
  dépasse 24 h (`— 7 jours` au lieu de `— fenêtre 168 h`), les heures restant dans le détail repliable.
- `stats.scope == "periode"` → « Synthèse (période sélectionnée) ».
- Le libellé de section vide « Aucune actualité nouvelle retenue **aujourd'hui** » devient
  « … sur la période » en mode période.
- `<title>` : `… — 01/12/2026 → 07/12/2026` en mode période.
- La ligne ambre « N article(s) de la période n'ont pas été analysés » et son `hint_rejeu` restent
  (elles sont déjà bornées sur la fenêtre).

### 5. Cas limites

- **Sujet suivi de longue date** : ses cartes de sources ne montrent que les articles de la fenêtre ;
  le résumé affiché reste le dernier écrit par l'IA (c'est déjà le cas aujourd'hui).
- **Articles `ignore` / `erreur_analyse` / `non_classe`** dans la fenêtre : comptés dans les KPI,
  absents des cartes (pas de `sujet_id`) — exactement le comportement de l'édition, avec l'avertissement.
- **Sujet apparu dans plusieurs éditions** : une seule carte (distinct sur `sujet.id`), sans badge de
  récurrence ni section « fils rouges » ; un sujet revenu 4 fois se reconnaît déjà au nombre d'articles
  sous la pilule de sa source.
- **Opportunités de com** : rattachées à un sujet sans date, donc celles des sujets retenus.
- **Tri** : ordre des thématiques du profil, puis **priorité croissante (P1 → P4) dans les deux modes**,
  à égalité de priorité l'ordre de la base est conservé (tri stable, `order_by(Sujet.priorite, Sujet.id)`).
  ⚠️ **Changement visible sur l'édition quotidienne** : elle cessera d'être dans l'ordre où l'analyse a
  écrit les sujets. C'est le tri demandé, appliqué partout plutôt qu'au seul récap de période.
- **Plage vide** : rien n'est écrit ni archivé, message explicite et code de sortie non nul (voir CLI).
- **Aucune migration** : pas de colonne nouvelle, donc pas d'Alembic ni d'`ensure_missing_columns`.

## Décisions complémentaires actées

- Pas de pastille « N jours » ni de section « fils rouges » pour un sujet revenu plusieurs fois : sobre.
- Tri **P1 → P4 partout** (édition et période), tri stable à priorité égale.
- Plage sans article arrivé : **erreur CLI, rien sur le disque**, code de sortie 1.

## Fichiers à modifier

- `src/press_digest/report/{__init__,context,render,summary}.py` — **nouveaux**
- `src/press_digest/report/templates/digest.html.j2` — **déplacé** de `delivery/templates/` (`git mv`)
- `src/press_digest/delivery/email.py` — réduit à `email_subject` + `send_revue_email`
- `src/press_digest/cli.py` — options `--last` / `--from` / `--to`, imports, messages
- `src/press_digest/ai/pipeline.py` — **rien à changer** (le mode période n'écrit pas dans `revues_presse`,
  donc la recherche « revue du jour » par `date_edition` reste sans ambiguïté)
- `tests/test_delivery.py` — imports vers `report.*` (+ tests de déplacement)
- `tests/test_report_periode.py` — **nouveau**
- `README.md` — arbre `src/`, section « Ce que couvre une édition », exemples CLI

## Réutilisation (déjà en place)

- `delivery/email.py::_articles_in_window` → bornage sur `date_collecte`, réutilisé pour les cartes
- `delivery/email.py::_zone` / `_local` / `fr_date` / `fr_datetime` → fuseau de l'édition et formats
- `delivery/email.py::_hint_rejeu` → la ligne de rejeu, inchangée
- `archive_revue_html` → modèle d'écriture dans `<PROFILE_DIR>/data/revues-presse/`
- `db/models.py::as_utc` → colonnes SQLite lues sans fuseau
- `tests/conftest.py::in_memory_engine` / `app_settings` → tests sans `.env` ni réseau

## Étapes

- [x] **S1.** `git mv` du gabarit vers `report/templates/` et création du paquet `report/` : déplacement
      de `render_revue_html`, `archive_revue_html`, `coverage_summary` et des helpers dans
      `context.py` / `render.py` / `summary.py`, sans changement de comportement.
- [x] **S2.** `delivery/email.py` réduit à l'email ; mise à jour des imports de `cli.py` et de
      `tests/test_delivery.py` ; `uv run pytest` vert à ce point (le refactor est prouvé avant la feature).
- [x] **S3.** `context.py` : dataclass `Periode` (+ `derniers_jours`, `entre_dates`) et factorisation de
      l'assemblage en `_assemble(...)`, avec le choix des sujets et le filtrage des articles par fenêtre.
- [x] **S4.** `render_periode_html` + `archive_periode_html` + `periode_summary`.
- [x] **S5.** Gabarit : `type_labels.periode`, durée en jours, `scope` « période sélectionnée »,
      libellé de section vide, `<title>`.
- [x] **S6.** Tri `P1 → P4` (stable) appliqué aux deux modes dans `_assemble(...)`.
- [x] **S7.** CLI `render` : `--last` / `--from` / `--to`, exclusivités, fenêtre vide (exit 1), message de sortie.
- [x] **S8.** Tests `tests/test_report_periode.py`.
- [x] **S9.** README (arbre, exemples, paragraphe « récap de période ») + harnais complet.

## Vérification

```bash
uv run ruff check --fix . && uv run ruff format .
uv run ty check
uv run pytest
prek run --all-files
```

Tests attendus dans `tests/test_report_periode.py` (SQLite en mémoire, profil d'exemple, aucun LLM) :

1. **Fenêtrage des cartes** : un sujet avec 2 articles dans la fenêtre et 3 avant → la liste des
   sources n'affiche que les 2 (`Article dedans 0/1`, pas `Article dehors …`).
2. **Sujets retenus** : un sujet dont tous les articles sont hors fenêtre est absent du HTML ; un sujet
   jamais passé par une revue mais dont un article est arrivé dans la plage **est** présent.
3. **En-tête** : `Couvre du 01/12/2026 au 07/12/2026 — 7 jours`, et le détail repliable garde les heures
   en `Europe/Paris`.
4. **KPI** : `Synthèse (période sélectionnée)` + `N articles scannés` comptés sur la fenêtre uniquement,
   hors base et hors édition.
5. **Aucune trace en base** : après `render_periode_html`, `select(RevuePresse).count()` est inchangé et
   `contenu_html` des revues n'a pas bougé ; l'archive s'écrit `recap_2026-12-01_au_2026-12-07.html`.
6. **Non-analysés** : les `erreur_analyse` / `non_classe` de la plage déclenchent toujours l'avertissement.
7. **Tri par priorité** : trois sujets P3 / P1 / P2 dans la même thématique sortent dans l'ordre
   `P1, P2, P3` dans le HTML, en mode édition comme en mode période (tester les deux).
8. **Non-régression édition** : les 7 tests existants de `test_delivery.py` passent sans modification
   d'assertion, seulement d'import (dont le test d'archivage, dont le nom de fichier ne change pas).
9. **Fenêtre vide** : `render` avec une plage sans article ne produit pas de fichier, code de sortie
   non nul, message nommant la dernière revue.

Contrôles manuels sur le profil réel (`PROFILE_DIR=../afc-profile`) :

```bash
uv run press-digest render --last 1 --output /tmp/j.html     # == ce que publie run-daily, au périmètre près
uv run press-digest render --last 7 --output /tmp/s.html     # récap semaine
uv run press-digest render --from 2026-12-01 --to 2026-12-07
uv run press-digest render --revue-id <id>                   # édition publiée intacte
```

Vérifier sur `/tmp/s.html` : le compte « sujets » correspond au comptage SQL des sujets portés par un
article des 7 derniers jours, et qu'aucun article listé sous une carte n'est antérieur à la plage.

---

## Écarts d'exécution (constatés en implémentant)

- **Durée affichée** : le mode période annonce `— 7 jours`, l'édition garde `— fenêtre 24 h`.
  Basculer une édition de 72 h sur « 3 jours » ferait passer une fenêtre de 72 h pour trois journées
  pleines ; l'arrondi trompe plus qu'il n'éclaire.
- **`render_periode_html` renvoie `(BilanPeriode, html)`** et non `str` : la CLI a besoin des comptes
  pour refuser une plage vide, et les recalculer dans une seconde requête aurait fait diverger deux
  façons de compter la même plage.
- **Libellés de portée laissés dans le gabarit** (`période couverte` / `période sélectionnée` /
  `depuis l'origine de la veille`) : passés par variable, Jinja les autoéchappe et l'apostrophe de
  « l'origine » sort en `&#x27;` dans le HTML.
- **`report/dates.py`** s'ajoute au découpage `context` / `render` / `summary` : formats, fuseau et
  bornes de journée sont partagés par les trois plus la CLI.

## Suite logique (hors du texte approuvé, à arbitrer)

- `collect --last N` / `--from` / `--to` pour rattraper une semaine ratée, avec la **même** notion de
  période que `render` ; `--to` deviendrait alors une borne haute réelle sur `date_publication`,
  appliquée seulement quand il est explicite (les flux à date légèrement future cesseraient de passer
  sinon).
- Colonnes sans usage : `revues_presse.chemin_pdf`, `sujets.est_sauvegarde`,
  `opportunites_com.brouillon_genere` ne sont jamais lues ni écrites, `revue_sujets.est_prioritaire_jour`
  est produit par l'IA et jamais affiché ; le paquet `web/` ne contient que des dossiers vides.
- La règle « 24 h en semaine, 72 h le lundi » vit toujours dans `collectors/rss.py` et
  `ai/pipeline.py` l'importe ; `coverage_summary` re-convertit toujours une fenêtre en heures pour son
  compte propre.
