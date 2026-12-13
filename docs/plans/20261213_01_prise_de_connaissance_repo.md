# Prise de connaissance — press-digest-engine (13/12)

Note de lecture du dépôt : état réel du code, écarts avec la doc, points de vigilance.
Passe de découverte **sans modification** ; les pistes d'action en fin de document restent à arbitrer.

---

## Contexte

Le dépôt est un **moteur générique de veille presse quotidienne** (moteur public + profil métier externe
via `PROFILE_DIR`). Le but de la passe : avoir une carte exacte de ce qui existe, de ce que la README
promet et de ce qui n'est pas encore écrit, avant de choisir la prochaine itération.

État vérifié : `ruff check` OK, `ty check` OK, `pytest` OK (1 test).
BDD active : `../afc-profile/data/veille.db` — 19 sources, 6 thématiques, 129 articles bruts collectés,
32 sujets, 2 revues, 20 opportunités.

---

## Carte du dépôt (1 046 lignes de Python)

| Zone | Fichier | Rôle |
| --- | --- | --- |
| Config | `src/press_digest/config.py` (79) | `Settings` (pydantic-settings, `.env`) + chargeurs YAML du profil (`config.yaml`, `themes.yaml`, `sources.yaml`) |
| CLI | `src/press_digest/cli.py` (123) | `check-profile`, `seed [--demo]`, `collect`, `analyze`, `render`, `run-daily [--send]` |
| DB | `db/models.py` (90) | 7 tables SQLModel : `sources`, `thematiques`, `raw_articles`, `sujets`, `revues_presse`, `revue_sujets`, `opportunites_com` |
| DB | `db/engine.py` (27) | `build_engine` (SQLite `check_same_thread`), `init_db` = `create_all()`, `get_session` |
| DB | `db/seed.py` (149) | `seed_from_profile` (idempotent par `code` / `url_flux`) + `seed_demo_data` (garde : aucune revue existante) |
| Collecte | `collectors/rss.py` (92) | `compute_window_hours` (72h lundi / 24h sinon), collecte RSS séquentielle, dédup URL en base |
| Collecte | `collectors/extractor.py` (24) | `httpx` + `trafilatura`, repli sur le résumé RSS, 4 000 caractères max |
| IA | `ai/schemas.py` (37) | Contrats Pydantic purs : `DigestOutput` → `SujetOutput` (+ `opportunites`), `articles_ignores_ids` |
| IA | `ai/pipeline.py` (249) | `get_analysis_stats`, prompt système (squelette + `context.md` + `editorial.md`), lots de 15, `_persist_batch`, création/réutilisation de la revue du jour |
| Diffusion | `delivery/email.py` (176) | `render_revue_html` (stats + groupement par thématique/source, HTML stocké en base), `send_revue_email` (Resend) |
| Diffusion | `delivery/templates/digest.html.j2` (353) | Template email inline-style, sections par thématique + `#opportunites` |
| Docs | `docs/plans/20261212_01_recap_projet.md` | Plan d'architecture d'origine : ERD, roadmap 5 étapes, budget VPS |
| Profil | `profiles/example_famille/` | 6 thématiques, 5 sources (3 RSS + 2 search), config YAML |

**Travail en cours non commité** : `delivery/email.py` (+16) et `templates/digest.html.j2` (+61) —
les opportunités deviennent des dicts `{opp, sujet_id, sujet_titre}` et les articles portent une date
`%d/%m` (raccord avec le dernier commit `refactor(sujet-card): meilleur récap`).

---

## Écarts README ↔ code réel

À traiter comme dette de doc **ou** de code, à arbitrer :

1. **`src/press_digest/web/` n'existe pas.** Pas de FastAPI, pas de HTMX, pas de commande `serve`,
   pas d'export Excel, pas de favoris interactifs, pas d'authentification.
   → `fastapi`, `uvicorn`, `openpyxl` sont en dépendances **inutilisées**.
2. **`collectors/search.py` n'existe pas.** `rss.py` ne sélectionne que `methode_collecte == "rss"`,
   donc les sources `search` sont **silencieusement jamais collectées** : 7/19 dans le profil privé,
   2/5 dans le profil d'exemple (INSEE passe, DREES et INED non).
   `TAVILY_API_KEY` n'est d'ailleurs déclaré nulle part dans `Settings`.
3. **Pas d'export PDF** : `RevuePresse.chemin_pdf` reste `NULL`, aucune dépendance PDF.
4. **Pas d'Alembic** (prévu à l'étape 5 de la roadmap) : schéma = `create_all()` uniquement.
5. **Noms de variables divergents** : README parle de `LLM_API_KEY/SEARCH_API_KEY/EMAIL_API_KEY` ;
   le code lit `llm_api_key`, `resend_api_key`, `email_from`, `email_to`. Rien ne lit `SEARCH_API_KEY`.
6. **Nom de commande** : README documente `press-digest analyse`, la commande s'appelle `analyze`.
7. **`DATABASE_URL` du README** (`press_digest.db`) ≠ `.env.example` (`dev_example.db`).
8. **Prompts du profil d'exemple vides** : `profiles/example_famille/prompts/context.md` et
   `editorial.md` font **0 octet**. Un clone du dépôt public tourne donc sans ligne éditoriale ni grille
   P1–P4, sans erreur : `read_text()` réussit, le prompt est simplement amputé.
9. **`afc-profile/data/revues-presse/*_cnafc_v0.x.y.html`** : 6 archives datées/typées sémantiquement,
   mais **aucun code** ne les écrit (ni dans `render`, ni dans `run-daily`). Elles semblent produites
   hors pipeline (copie main / script hors dépôt).

---

## Points de vigilance techniques (relevés à la lecture)

### Pipeline IA — `ai/pipeline.py`

- **Décision manquante = article éternellement rejoué** : seuls les IDs cités dans `raw_article_ids`
  passent à `filtre` et ceux d'`articles_ignores_ids` à `ignore`. Un article que le LLM n'évoque pas
  reste `brut` et est renvoyé à **chaque** run suivant (coût + bruit).
- **Échec LLM silencieux** : `_call_llm` retourne `None` si `message.parsed` est `None` → le lot est
  abandonné sans log ni message. Une erreur réseau, elle, n'est pas catchée et interrompt `run-daily`
  en plein traitement (les lots déjà persistés sont conservés).
- **`sujet_existant_id` non validé** : `session.get(Sujet, id)` sans contrôle d'existence ni de
  fenêtre J-7 → un ID inventé crée un sujet (acceptable) mais un ID hors fenêtre réactive un sujet oublié.
- **`_upsert_sujet` sur sujet existant ne met à jour que `resume` et `last_updated_at`** : titre,
  priorité, type de rubrique et thématique restent figés à la première version. Choix à confirmer.
- **`OpportuniteCom` sans dédup** : chaque run sur un même sujet **accumule** des opportunités
  (déjà 20 lignes pour 32 sujets après 2 revues).
- **`top_prioritaires_max`** n'est qu'une consigne de prompt, jamais appliquée côté persistance.
- **Regroupement inter-lots** : chaque lot voit l'historique recharge à chaque itération (bien), mais
  deux lots séparés peuvent quand même créer deux sujets pour un même événement.
- `max_articles` s'appuie sur un `limit()` **sans `order_by`** : sélection non déterministe (portable PG).

### Collecte — `collectors/`

- Un `httpx.get` **séquentiel par article** pour `extract_public_text` : 129 articles ≈ 129 requêtes
  séquentielles à chaque collecte. Pas de parallelisme, pas de backoff, pas de ETag/If-Modified-Since.
- `feedparser.parse(resp.text)` : le décodage caractère est déjà figé par httpx ; `resp.content`
  serait plus sûr pour les flux ISO-8859-1.
- Aucune santé de source : pas de `last_collected_at`, pas d'alerte si un flux est mort
  (`except httpx.HTTPError: continue`).
- Une source `search` active reste `est_actif: true` alors qu'elle ne produit rien → faux sentiment de couverture.

### Rendu & email — `delivery/`

- **N+1** : `select(RawArticle)` (écrit **deux fois** d'affilée, résidu de WIP) + `select(OpportuniteCom)`
  + deux `session.get(Sujet)` par lien de revue ; `select(RawArticle)` **global** pour les stats.
- `sources_by_id` est construit deux fois dans la même fonction.
- `send_revue_email` : destinataire unique (`email_to`), pas de reply-to/Cc, `raise_for_status()`
  non catché par `run-daily`, pas de version texte de l'email.
- Le template utilise `<details>/<summary>` : non rendu par la plupart des clients mail
  (Gmail/Outlook) — le repli visuel mérite vérification.

### Config & exécution

- **`.env` contient deux `PROFILE_DIR` et deux `DATABASE_URL` non commentés** : la dernière ligne gagne
  (python-dotenv), donc le profil privé `../afc-profile` est actif. Comportement correct mais fragile.
- `edition.timezone` est chargé du YAML et **jamais utilisé** ; tout tourne en UTC, donc
  `date.today()` (clé de la revue du jour) dépend du fuseau du serveur au moment du cron.
- `check-profile` valide les YAML mais **pas** la présence/la non-vacuité de `prompts/*.md`
  (c'est pour ça que le 0 octet est passé inaperçu).
- `Settings` ne vérifie pas que `PROFILE_DIR` existe.

### Tests & harnais

- **1 seul test** (`compute_window_hours`). manquent : idempotence du seed, dédup J-7,
  `_persist_batch` (sujet nouveau / nouveau développement / ignorés), contrats LLM avec client mocké,
  `render_revue_html`. `AGENTS.md` impose SQLite en mémoire et mocks réseau/LLM — la base est prête
  (`target_engine` / `app_settings` injectables partout, c'est un bon point d'architecture).
- Harnais conforme à l'AGENTS.md : `prek` (ruff, ruff-format, ty, hooks YAML), `uv` uniquement.

### Respect des règles projet (AGENTS.md)

- Aucune référence métier en dur dans `src/` : **respecté**, tout passe par le profil.
- SQLModel uniquement, aucun SQL brut SQLite : **respecté** → portable PostgreSQL.
- Schémas IA en Pydantic pur : **respecté**.
- Paywalls : **respecté** (RSS + extraits publics, pas de contournement).

---

## Pistes possibles (à arbitrer, pas encore de plan d'exécution)

- **A. Fiabiliser le pipeline** — articles sans décision → statut terminal, erreurs LLM explicites,
  dédup des `OpportuniteCom`, `order_by` + fenêtrage, tests de `_persist_batch` et du seed.
- **B. Tenir la promesse de couverture** — implémenter `collectors/search.py` (Tavily/Serper + clé dans
  `Settings`) ou retirer/marquer les sources `search` du profil ; ajouter une santé par source.
- **C. Combler l'écart README** — l'interface FastAPI + HTMX (archives, recherche, favoris, export Excel)
  ou, à minima, corriger la doc sur ce qui n'existe pas (`serve`, PDF, Excel).
- **D. Préparer la prod** — Alembic (`render_as_batch=True`) avant la VPS, `.env` propre
  (un seul profil par fichier), cron + `--send`, fuseau horaire appliqué.
- **E. Qualité du dépôt public** — remplir `prompts/context.md` et `editorial.md` du profil d'exemple,
  rendre `check-profile` strict sur les prompts vides.

---

## Vérification de cette passe (reproductible)

```bash
uv run ruff check .        # All checks passed
uv run ty check            # All checks passed
uv run pytest -q           # 1 passed
uv run press-digest check-profile
sqlite3 ../afc-profile/data/veille.db "select count(*) from raw_articles"   # 129
```
