Voici le plan complet de l'architecture **agnostique** (moteur open-source neutre + profil métier modulaire), calibré pour une veille quotidienne sur les **enjeux familiaux et sociétaux**, sans aucune référence à une organisation spécifique.

---

## 1. Architecture générale : Moteur public vs Profil métier

Le principe consiste à découpler totalement le **code Python** (générique et publiable sur un dépôt GitHub public) de la **configuration éditoriale** (un dossier ou dépôt privé chargé au démarrage via la variable d'environnement `PROFILE_DIR`).

* **Séparation Déterministe / IA** : La collecte, la datation stricte (24h en semaine, 72h le lundi) et l'anti-doublon d'URL sont gérés à 100 % par Python + BDD. Le LLM n'intervient qu'en aval pour le tri, le regroupement inter-médias, la synthèse et les suggestions éditoriales.
* **Hébergement découplé** : Déploiement sur un petit **VPS européen** (~5 €/mois : OVH, Scaleway ou Hetzner) avec un `cron` matinal (6h45 du lundi au vendredi), indépendant de tout site vitrine existant. Interface web accessible sur un sous-domaine dédié protégé par authentification.
* **Respect des sources et paywalls** : Aucun contournement de paywall. Pour la presse payante, le moteur exploite uniquement les flux RSS et extraits publics (`trafilatura`) ; pour les sources institutionnelles, statistiques et associatives, il exploite les publications en accès libre.
* **Stratégie IA hybride (coût maîtrisé)** :
* *Run automatique du matin* : Appels API directs (modèle léger pour le tri/scoring + modèle avancé pour la synthèse structurée via Pydantic).
* *Usage interactif en journée (optionnel, 0 € d'API)* : Connexion d'un assistant IA (Custom GPT via 2 routes FastAPI, ou Gem via Google Drive) à la base pour les analyses approfondies et brouillons à la demande.



---

## 2. Modèle de données agnostique (`SQLModel`)

La persistance repose sur **7 tables** définies en Python via **`SQLModel`** (Pydantic + SQLAlchemy), tournant sur **SQLite** au démarrage et prêtes pour une bascule transparente vers **PostgreSQL** (aucun SQL brut spécifique à SQLite).

```mermaid
erDiagram
    SOURCES ||--o{ RAW_ARTICLES : "id = source_id"
    THEMATIQUES ||--o{ SUJETS : "id = thematique_id"
    SUJETS ||--o{ RAW_ARTICLES : "id = sujet_id"
    REVUES_PRESSE ||--|{ REVUE_SUJETS : "id = revue_id"
    SUJETS ||--o{ REVUE_SUJETS : "id = sujet_id"
    SUJETS ||--o{ OPPORTUNITES_COM : "id = sujet_id"

```

* **`SOURCES`** : Catalogue administrable des flux (`institution`, `presse`, `ecosysteme` ; méthode `rss`, `api` ou `search`), alimenté au démarrage depuis `sources.yaml`.
* **`THEMATIQUES`** : Référentiel des catégories chargées depuis `themes.yaml` (pour le profil Famille : *Politique familiale, Conjugalité & parentalité, Économie & pouvoir d'achat, Consommation, Éducation, Santé*).
* **`RAW_ARTICLES`** : Zone tampon alimentée par les collecteurs (`url` unique pour éviter toute double collecte ; `sujet_id` nullable avant regroupement).
* **`SUJETS`** : Cœur éditorial généré par le LLM. Regroupe plusieurs `RAW_ARTICLES` d'un même événement, stocke la priorité (`1` à `4`), les chiffres clés, le champ générique **`impact_cible`** (dont le libellé affiché est configuré dans le profil), le `type_rubrique` (`actu | etude | veille_ecosysteme`) et le favori `est_sauvegarde`.
* **`REVUES_PRESSE`** : Historique des éditions (`quotidienne`, `lundi_weekend`, `manuelle`), rendu HTML et chemin du PDF.
* **`REVUE_SUJETS`** : Table de liaison gérant la **mémoire sur 7 jours** (`nouveau` vs `nouveau_developpement`) et la sélection du Top 3–5 prioritaire du jour.
* **`OPPORTUNITES_COM`** : Suggestions éditoriales (communiqué, tribune, post social, podcast, interview) et champ `brouillon_genere` rempli à la demande depuis l'interface.

**Cycle de vie BDD** : `create_all()` + script `seed.py` idempotent (lisant les YAML du profil, avec option `--demo`) en phase MVP, puis ajout d'**Alembic** (`render_as_batch=True`) avant la mise en production.

---

## 3. Arborescence du dépôt et harnais de développement

Organisation moderne en **`src/` layout**, encadrée par un harnais 100 % Rust (**`uv`**, **`ruff`**, **`ty`**, **`prek`**) et un fichier **`AGENTS.md`** à la racine pour guider le LLM de développement.

```text
press-digest-engine/            # Repo GitHub public (100 % neutre)
├── .env.example                # Clés API, DATABASE_URL, PROFILE_DIR
├── .pre-commit-config.yaml     # Hooks `prek` (ruff, ty, check-yaml)
├── AGENTS.md                   # Règles projet + commandes du harnais pour le LLM
├── pyproject.toml              # Dépendances, config ruff/ty/pytest, CLI `press-digest`
├── uv.lock
├── profiles/
│   └── example_famille/        # Exemple public minimal (3 flux RSS génériques)
│       ├── config.yaml         # Libellés d'affichage, horaires, formats de com
│       ├── themes.yaml         # Les 6 thématiques famille/société
│       ├── sources.yaml        # Sources d'exemple (INSEE, etc.)
│       └── prompts/
│           ├── context.md      # Ligne éditoriale et grille de lecture (neutre ici)
│           └── editorial.md    # Règles de priorité P1–P4 et style journalistique
├── src/
│   └── press_digest/
│       ├── config.py           # `pydantic-settings` + chargement du `PROFILE_DIR`
│       ├── cli.py              # Commandes : `run-daily`, `seed`, `serve`
│       ├── db/                 # `engine.py`, `models.py` (SQLModel), `seed.py`
│       ├── collectors/         # `rss.py` (`feedparser`), `search.py` (Tavily/Serper), `extractor.py` (`httpx` + `trafilatura`)
│       ├── ai/                 # `schemas.py` (Pydantic pur), `pipeline.py`, squelettes de prompts techniques
│       ├── delivery/           # `email.py` (Resend/Brevo + PDF), `templates/digest.html.j2`
│       └── web/                # `app.py` (FastAPI + HTMX), routes (`revues`, `sujets`, `sources`, `actions`)
└── tests/                      # SQLite en mémoire, tests de déduplication J-7 et schémas Pydantic

```

En production sur le VPS, un second dossier privé (`/opt/veille/mon-profil-prive/`) contient les ~45 vraies sources et le `context.md` éditorial complet, injecté dynamiquement au runtime via `PROFILE_DIR`.

---

## 4. Feuille de route de réalisation (5 étapes)

1. **Socle projet & BDD (0,5 jour)**
* Initialiser le repo avec `uv`, configurer `pyproject.toml`, `.pre-commit-config.yaml` (`prek`) et `AGENTS.md`.
* Implémenter le chargeur de profil (`config.py`), `db/models.py` et `db/seed.py` alimenté par `themes.yaml` et `sources.yaml`.
* Valider le harnais : `uv run ruff check .`, `uv run ty check`, `uv run pytest`.


2. **Collecte déterministe (1 à 1,5 jour)**
* Recenser et tester les flux RSS / requêtes de recherche des sources institutionnelles, presse et écosystème famille.
* Implémenter `rss.py`, `search.py` et `extractor.py` avec filtrage temporel strict (24h / 72h le lundi) et insertion idempotente dans `RAW_ARTICLES`.


3. **Pipeline IA & Mémoire J-7 (1 à 1,5 jour)**
* Définir les contrats JSON stricts dans `ai/schemas.py` (Pydantic pur).
* Implémenter la composition dynamique des prompts (squelette technique du moteur + `context.md` du profil).
* Coder `pipeline.py` en deux passes : pré-filtrage/regroupement avec injection des titres `SUJETS` des 7 derniers jours → rédaction des rubriques, priorités P1–P4 et opportunités éditoriales.


4. **Diffusion email & Interface web (1 à 2 jours)**
* Concevoir `digest.html.j2` (couleurs et intitulés lus depuis `config.yaml`), brancher Resend/Brevo et ajouter l'export PDF.
* Monter l'interface FastAPI + HTMX : historique des revues, recherche, filtre par thématique, favoris, export Excel (`openpyxl`), gestion des sources et génération de brouillons à la demande.


5. **Mise en production & Recette (0,5 jour + 1 semaine de suivi)**
* Activer Alembic pour verrouiller les migrations.
* Déployer le moteur public + le dossier profil privé sur le VPS européen (Caddy/Nginx HTTPS + `cron` à 6h45).
* Ajuster les seuils de filtrage et le prompt éditorial sur 5 matins réels.



---

## 5. Budget mensuel récurrent estimé (mode DIY Python)

| Poste | Solution retenue | Coût mensuel estimé |
| --- | --- | --- |
| **Hébergement** | VPS européen (OVH / Scaleway / Hetzner) | ~5 € |
| **APIs IA (LLM)** | Modèle léger (tri) + modèle avancé (synthèse) | 5 € – 15 € |
| **Recherche web (sans RSS)** | API Tavily ou Serper | 0 € – 10 € *(selon free tier)* |
| **Envoi d'emails** | Resend ou Brevo (1 email/jour) | 0 € *(offre gratuite)* |
| **Total infrastructure** | **Hors abonnements presse numériques** | **10 € – 30 € / mois** |
