# Export HTML du rapport : rendre explicite la période couverte

Objectif : quand on ouvre un `revue.html` (ou l'email), savoir **immédiatement de quand à quand** il couvre,
et que les chiffres affichés parlent bien de **cette édition** et pas de toute la base.

Profil actif : `../afc-profile` (CNAFC), BDD `../afc-profile/data/veille.db`.

---

## Contexte — ce que le rapport dit aujourd'hui

En-tête actuel (`digest.html.j2:44-51`) :

```
Note de veille quotidienne
Revue de presse quotidienne — CNAFC
Édition du 2026-12-12 · Quotidienne
```

Trois manques :

1. **Aucune fenêtre de couverture.** `compute_window_hours()` renvoie 72h le lundi / 24h sinon, la fenêtre est
   calculée dans `collectors/rss.py` puis **jetée** : rien ne la stocke, rien ne l'affiche. Le lecteur ne peut
   pas savoir si « Édition du 12/12 » couvre le week-end ou 24h.
2. **Les KPI parlent de toute la base, pas de l'édition.** `render_revue_html` calcule
   `stats.total_scannes = len(select(RawArticle).all())` et `par_categorie` sur **tous** les
   `raw_articles` historiquement (`delivery/email.py:96-110`), alors que `nb_sujets` et `par_priorite` sont
   eux limités à la revue (`revue_sujets`). Un « 129 articles scannés · 40 retenus » mélange donc deux
   périmètres : ce que **cette** édition a analysé et ce que la base a accumulé depuis le premier run.
3. **Dates au format ISO brut** (`2026-12-12`) dans `<title>`, l'en-tête et le sujet de l'email
   (`email.py:167`), sans jour ni heure, alors que le cycle est « lundi → week-end » et que l'envoi se fait
   à une heure précise (cron 6h45).

Contraintes à respecter : aucun SQL brut propre à SQLite (`AGENTS.md`), SQLModel uniquement, aucun libellé
métier en dur dans `src/`, tests sur SQLite en mémoire avec LLM/réseau mockés.

---

## Approche retenue

**Une fenêtre d'édition persistée, une seule source de vérité au rendu.**

1. **Persister la fenêtre sur la revue** : deux champs `coverage_from` / `coverage_to` (`datetime | None`) sur
   `RevuePresse`. Alimentés dans `run_analysis` au moment où la revue est créée **ou complétée**
   (`coverage_from = min(existant, now - fenêtre)`, `coverage_to = max(existant, now)`), donc un second
   `analyze` le même jour élargit la fenêtre au lieu de l'écraser.
   - Nommage : en anglais, mais **`coverage_from` / `coverage_to` plutôt que `from` / `to`** — `FROM` et `TO`
     sont des mots réservés SQL, une colonne nue `from` obligerait à citer partout et casse les `select`
     SQLModel. Le préfixe garde le mot `from`/`to` lisible.
   - `run_analysis` reçoit la fenêtre (heure de début) depuis le collecteur plutôt que de la re-déduire :
     `collect_rss_sources` retourne la fenêtre réellement appliquée (il connaît déjà `cutoff`).
   - `type_edition` (`quotidienne` / `lundi_weekend` / `manuelle`) reste ce qui explique **pourquoi** la
     fenêtre fait 24 ou 72h ; l'affichage combine les deux.
2. **Filtrer les KPI de l'édition sur cette même fenêtre** : les stats « scannés / retenus / par catégorie »
   deviennent le sous-ensemble des `raw_articles` dont `date_collecte` ∈ [`coverage_from`, `coverage_to`].
   Aucun schéma supplémentaire (pas de `revue_id` sur `raw_articles`) et ça répond exactement à
   « qu'est-ce que ce rapport couvre ». Les revues historiques sans fenêtre persistée retombent sur le
   comptage global avec `stats.scope = "base"` et un libellé « depuis l'origine » — pas de faux chiffre.
3. **Restituer la période partout** : un bloc `coverage` (`date_debut`, `date_fin`, `heures`,
   `type_edition`, `nb_sources`, `nb_articles`) calculé dans `render_revue_html`, et affiché :
   - **en-tête sobre** : `Couvre la période du jeudi 11/12 au vendredi 12/12 (24 h)` — visible partout,
     y compris dans Gmail/Outlook qui ignorent `<details>` ;
   - **détail repliable** juste dessous : `du 11/12 à 06:45 au 12/12 à 06:45 · Europe/Paris ·
     19 sources actives · 129 articles lus` (l'heure n'apparaît que dans ce détail) ;
   - dans `<title>` et le **sujet de l'email** Resend (`{nom} — vendredi 12 décembre`, avec
     ` · couvre le week-end` quand `type_edition == "lundi_weekend"`) ;
   - dans la sortie **CLI** de `render` et de `run-daily`.
   Formatage en français via `zoneinfo.ZoneInfo(config.edition.timezone)` + deux filtres Jinja
   (`fr_date`, `fr_datetime`) enregistrés dans l`Environment` Jinja de `render_revue_html` — pas de dépendance
   `babel`. `edition.timezone` est chargé du YAML mais **jamais utilisé** aujourd'hui (`config.py:14`) ;
   c'est le moment de l'appliquer, sinon les heures affichées dépendent du fuseau du serveur.
4. **Archivage daté dans le profil** : `render` et `run-daily` écrivent en plus de `preview_revue.html`
   un fichier `{PROFILE_DIR}/data/revues-presse/{date_edition}_{type_edition}.html` (réécriture volontaire
   sur une même journée, la revue évolue dans la journée). Option `--no-archive` pour s'en passer,
   `--archive-name <nom>` pour forcer un nom à la main (les fichiers `_cnafc_v0.1.x.html` déjà posés à la
   main restent intouchés). Le chemin vient de `settings.profile_dir`, **jamais** d'un nom métier en dur.
5. **En marge, deux lots indépendants** (validés par ailleurs) :
   - *Profil d'exemple* : rédiger `profiles/example_famille/prompts/context.md` et `editorial.md`
     (0 octet aujourd'hui, donc un clone du dépôt public tourne sans grille P1–P4) + rendre `check-profile`
     strict sur les prompts vides.
   - *README* : aligner sur le code réel (`serve`, export Excel/PDF non implémentés, `analyse` → `analyze`,
     `SEARCH_API_KEY`/`EMAIL_API_KEY` qui ne correspondent à aucune variable lue).

---

## Fichiers à modifier

| Fichier | Changement |
| --- | --- |
| `src/press_digest/db/models.py` | `coverage_from` / `coverage_to` sur `RevuePresse` |
| `src/press_digest/db/engine.py` | ajout de colonnes idempotent et portable dans `init_db` |
| `src/press_digest/collectors/rss.py` | remonter la fenêtre appliquée (début, fin, heures, sources en erreur) |
| `src/press_digest/ai/pipeline.py` | écrire/élargir `coverage_from` / `coverage_to` sur la revue du jour |
| `src/press_digest/delivery/email.py` | bloc `coverage`, KPI bornés sur la fenêtre, filtres de date, sujet d'email |
| `src/press_digest/delivery/templates/digest.html.j2` | en-tête « Couvre la période … » + détail repliable, libellés KPI, `<title>` |
| `src/press_digest/cli.py` | `render` : période affichée + archivage daté ; `run-daily` : idem |
| `profiles/example_famille/prompts/*.md` | starter neutre (contexte éditorial + grille P1–P4) |
| `tests/` | fenêtre persistée/élargie, KPI bornés, rendu avec repli historique |
| `README.md` | écarts doc/code |

## Réutilisation (existant, à ne pas réécrire)

- `collectors/rss.py::compute_window_hours` — déjà la règle 72h lundi / 24h sinon, à remonter telle quelle.
- `config.py::EditionConfig.fenetre_semaine_heures` / `fenetre_lundi_heures` / `timezone` — les seuils et le
  fuseau viennent du profil, aucune constante à ajouter dans `src/`.
- `ai/pipeline.py::run_analysis` — la revue du jour est déjà créée ou récupérée (`pipeline.py:196-206`) : la
  fenêtre s'écrit à cet endroit, pas dans un nouveau point d'entrée.
- `db/seed.py::seed_from_profile` — idempotent par `code`/`url_flux`, le patron à imiter pour l'ajout de
  colonnes ; `seed_demo_data` à compléter pour que la démo porte une fenêtre (démo = cas 72h du lundi).
- Injection déjà propre partout : `target_engine` / `app_settings` en paramètres → tests SQLite en mémoire
  sans toucher à la BDD CNAFC.

---

## Décisions actées

- **Schéma** : `ALTER TABLE ... ADD COLUMN` **idempotent** dans `init_db`, piloté par
  `sqlalchemy.inspect(eng).get_columns("revues_presse")` et typé avec `column.type.compile(eng.dialect)` —
  même DDL valable en SQLite et PostgreSQL, donc conforme à l'AGENTS.md. Alembic reste l'étape 5 de la
  roadmap, juste avant le VPS : cette passe ne l'anticipe pas.
- **KPI** : fenêtre de l'édition **seulement** ; repli « depuis l'origine » explicite pour les revues
  historiques sans fenêtre.
- **Export** : archivage daté automatique sous `{PROFILE_DIR}/data/revues-presse/`.
- **Dates** : en-tête en dates seules, heure au minute dans le détail repliable. Le détail est **optionnel à
  la lecture** : tout ce qui compte reste hors `<details>`, donc le rendu mail reste complet même sans JS
  ni `<details>` supporté (Gmail/Outlook).

Hors périmètre de cette passe (relevé dans `20261213_01_prise_de_connaissance_repo.md`, à re-planifier) :
`collectors/search.py` (7 sources muettes), interface FastAPI + HTMX, dédup des `OpportuniteCom`,
articles restés `brut` rejoués à chaque run, N+1 de `render_revue_html`.

---

## Steps (fait)

### 1. Fenêtre d'édition en base
- [x] `RevuePresse` : `coverage_from: datetime | None`, `coverage_to: datetime | None` (`db/models.py`).
- [x] `init_db` : helper `ensure_missing_columns(eng)` idempotent, testé sur une BDD existante.
- [x] `collect_rss_sources` : remonter `window_start` / `window_end` / `hours` / sources en erreur HTTP
      (petit dataclass `CollectionReport`, remplace le tuple `(added, skipped)`), `run_daily` et `collect`
      adaptés.
- [x] `run_analysis(..., window_start=None, window_end=None)` : à défaut, `now - compute_window_hours()` ;
      élargit `coverage_from` / `coverage_to` de la revue du jour à chaque passe.
- [x] `seed_demo_data` : donner une fenêtre à la revue de démo, scénario **lundi 72h** (cas le plus piégeux).

### 2. Rendu du rapport
- [x] `render_revue_html` : construire `coverage` + `stats.scope`, borner les stats sur
      `RawArticle.date_collecte` entre `coverage_from` et `coverage_to`.
- [x] Filtres Jinja `fr_date` / `fr_datetime` avec `ZoneInfo(config.edition.timezone)`.
- [x] `digest.html.j2` : ligne de période dans l'en-tête (`digest.html.j2:44-51`), détail repliable,
      `<title>`, libellé KPI dépendant de `stats.scope`.
- [x] `send_revue_email` : sujet daté en français + suffixe week-end.
- [x] Profiter du passage dans `email.py` pour retirer la double requête `select(RawArticle)` dupliquée et
      la seconde construction de `sources_by_id` (résidus de WIP, mêmes lignes que je touche).

### 3. CLI & archivage
- [x] `render` : affiche `Revue #7 — couvre du 11/12 au 12/12 (24 h)`, écrit `--output` **et** l'archive
      datée ; options `--no-archive` / `--archive-name`.
- [x] `run-daily` : même ligne de période à l'étape 3, et `--send` garde le sujet d'email daté.

### 4. Profil d'exemple public
- [x] Rédiger `profiles/example_famille/prompts/context.md` (ligne éditoriale neutre, missions, règles de
      sélection) et `editorial.md` (grille P1–P4, ton) — 0 octet aujourd'hui, donc dépôt public inopérant.
- [x] `check-profile` : échouer si `prompts/context.md` ou `prompts/editorial.md` est absent **ou vide**.

### 5. README alignée sur le code
- [x] Sortir `serve` / interface HTMX / export Excel / export PDF des « Fonctionnalités » vers une section
      **Roadmap** explicite ; retirer `fastapi`, `uvicorn`, `openpyxl` des dépendances si la roadmap web
      n'est pas la prochaine passe.
- [x] Corriger `analyse` → `analyze`, `SEARCH_API_KEY`/`EMAIL_API_KEY` → les variables réellement lues
      (`RESEND_API_KEY`, `EMAIL_FROM`, `EMAIL_TO`, `LLM_*`), `DATABASE_URL` (`dev_example.db`).
- [x] Documenter l'archivage `{PROFILE_DIR}/data/revues-presse/` et la notion de fenêtre 24h/72h.

### 6. Tests
- [x] `tests/test_pipeline_window.py` : `monkeypatch` sur `_call_llm`, BDD `sqlite://` — fenêtre créée puis
      élargie par un second `analyze` le même jour.
- [x] `tests/test_delivery.py` : `render_revue_html` sur un jeu fixé → la période et les KPI bornés
      apparaissent ; repli `scope = "base"` quand `coverage_from` est `NULL`.
- [x] `tests/test_collectors.py` : garder `compute_window_hours`, ajouter la fenêtre remontée par
      `collect_rss_sources` (httpx/`feedparser` mockés).
- [x] `ensure_missing_columns` : créé sur BDD neuve **et** sur BDD ayant le schéma précédent.

---

## Verification (reproductible)

```bash
# 1. Schéma + seed sur une BDD jetable
DATABASE_URL=sqlite:// uv run press-digest seed --demo

# 2. Le rapport porte bien sa fenêtre
uv run press-digest render --output /tmp/revue.html
grep -o 'Couvre du [^<]*' /tmp/revue.html

# 3. KPI cohérents avec la fenêtre (et non avec toute la base)
sqlite3 ../afc-profile/data/veille.db \
  "select count(*) from raw_articles where date_collecte >= datetime('now','-25 hours')"

# 4. Harnais complet (AGENTS.md)
uv run ruff check --fix . && uv run ruff format .
uv run ty check
uv run pytest
prek run --all-files

# 5. Non-régression du profil public
uv run press-digest check-profile   # doit échouer si un prompt est vide
```

Critère de fin : ouvert deux rapports d'affilée (dont un lundi), on lit sans ambiguïté la période couverte,
et les chiffres « scannés / retenus » du rapport se retrouvent tels quels dans un `select` borné sur la BDD.

---

## Résultat de la passe (13/12)

- Colonnes `coverage_from` / `coverage_to` créées **en place** sur la base CNAFC par
  `ensure_missing_columns()` ; les deux éditions existantes restent à `NULL` et basculent sur le libellé
  « depuis l'origine de la veille ».
- Rendu vérifié sur un copie de la base réelle : `Couvre du 10/12/2026 au 13/12/2026 — fenêtre 72 h`,
  détail repliable `Du 10/12/2026 19:52 au 13/12/2026 19:52 (Europe/Paris)`, KPI `(période couverte)`.
- Vérifié aussi bout en bout sur le profil d'exemple (`seed --demo` + `render`) : archive écrite dans
  `<PROFILE_DIR>/data/revues-presse/2026-12-13_manuelle.html`.
- `check-profile` échoue (exit 1) sur un prompt vide : contrôlé en tronquant une copie du profil.

Deux écarts assumés par rapport au plan :

- **Dates sans nom de jour ni de mois** (`11/12/2026` et non `jeudi 11 décembre`) : `strftime('%A')` et
  `'%B'` dépendent de la locale de l'hôte et rendraient de l'anglais sur le VPS. Le fuseau du profil est
  en revanche bien appliqué (`zoneinfo`, sans dépendance nouvelle).
- **`coverage_to` est poussé à la fin de la passe d'analyse**, et non figé à l'instant de collecte :
  un article collecté pendant la `run-daily` a une `date_collecte` postérieure de quelques microsecondes
  à l'instant de fenêtre et sortirait silencieusement du décompte de l'édition.
- Le compteur de sources du détail ne compte que les sources **RSS actives** (12 sur 19 côté CNAFC) :
  les 7 sources `search` ne sont jamais parcourues, elles ne doivent pas figer un faux périmètre.
