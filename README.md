# press-digest-engine

Moteur open-source et agnostique de veille presse quotidienne assistée par intelligence artificielle.

Conçu pour séparer strictement la **collecte déterministe** (flux RSS, APIs publiques, recherche web, datation et déduplication en base de données) de **l'analyse éditoriale** (filtrage, regroupement inter-médias, synthèse structurée et détection d'opportunités par LLM).

---

## Fonctionnalités clés

- **Architecture découplée (Moteur / Profil)** : le code Python ne contient aucune règle métier en dur. Les thématiques, sources, libellés d'affichage et prompts éditoriaux sont chargés dynamiquement depuis un dossier externe (`PROFILE_DIR`).
- **Collecte déterministe & respect des paywalls** : agrégation de flux RSS (`feedparser`), recherche web ciblée pour les sources sans RSS et extraction propre des extraits publics (`trafilatura`), sans aucun contournement de paywall.
- **Mémoire et déduplication sur 7 jours** : regroupement des articles traitant d'un même événement en un sujet unique et distinction entre une information *nouvelle* et un *nouveau développement* sur un dossier suivi.
- **Éditions adaptatives** : fenêtre de 24h en semaine, édition spéciale de 72h le lundi matin pour couvrir le week-end, et déclenchement manuel à la demande.
- **Sorties IA structurées** : contrats JSON stricts via Pydantic (hiérarchisation de priorité 1 à 4, chiffres clés, impact cible et suggestions d'angles éditoriaux).
- **Diffusion & Interface web** : envoi automatique d'un email HTML (+ export PDF), couplé à une interface légère (FastAPI + HTMX) pour consulter les archives, rechercher, sauvegarder des favoris, exporter vers Excel et générer des brouillons à la demande.
- **Base de données portable** : modélisée avec `SQLModel` sur SQLite par défaut, prête pour une bascule transparente vers PostgreSQL.

---

## Architecture

```text
press-digest-engine/            # Moteur générique (public)
├── profiles/
│   └── example_famille/        # Profil d'exemple (thématiques Famille & Société)
├── src/press_digest/
│   ├── config.py               # Chargement .env + PROFILE_DIR
│   ├── cli.py                  # Commandes CLI (seed, run-daily, serve)
│   ├── db/                     # Modèles SQLModel, moteur DB et seed idempotent
│   ├── collectors/             # Collecte RSS, recherche web et extraction texte
│   ├── ai/                     # Schémas Pydantic, pipeline LLM et squelettes de prompts
│   ├── delivery/               # Génération HTML/PDF et envoi email
│   └── web/                    # Interface FastAPI + HTMX
└── tests/                      # Tests unitaires (SQLite en mémoire)
```

En production, il suffit de pointer `PROFILE_DIR` vers un dossier ou un dépôt Git privé contenant vos propres sources et votre ligne éditoriale.

---

## Prérequis

- Python `>= 3.12`
- [`uv`](https://docs.astral.sh/uv/) (gestionnaire de paquets et d'environnements)
- [`prek`](https://github.com/j178/prek) (optionnel, pour les hooks de pré-commit)

---

## Démarrage rapide

### 1. Installation

```bash
git clone https://github.com/<votre-compte>/press-digest-engine.git
cd press-digest-engine
uv sync
```

### 2. Configuration

Copiez le fichier d'exemple et renseignez vos variables :

```bash
cp .env.example .env
```

Variables principales dans `.env` :

```env
DATABASE_URL=sqlite:///./press_digest.db
PROFILE_DIR=./profiles/example_famille

# Clés API (selon les fournisseurs choisis)
LLM_API_KEY=...
SEARCH_API_KEY=...
EMAIL_API_KEY=...
```

### 3. Initialisation de la base de données

Charge les thématiques et les sources définies dans le profil actif (opération idempotente) :

```bash
uv run press-digest seed
```

### 4. Lancer une veille ou l'interface web

```bash
# Exécuter le pipeline complet (collecte -> IA -> sauvegarde -> email)
uv run press-digest run-daily

# Lancer l'interface web d'archives et de gestion
uv run press-digest serve
```

Autres commandes pour actions manuelles
```bash
uv run press-digest check-profile
uv run press-digest seed
uv run press-digest collect --hours 24
uv run press-digest analyse
uv run press-digest render
```

---

## Créer son propre profil métier

Pour adapter le moteur à un autre domaine ou à une organisation spécifique, créez un dossier contenant la structure suivante et pointez `PROFILE_DIR` dessus :

```text
mon-profil/
├── config.yaml           # Nom de l'édition, couleurs, libellés, formats de com
├── themes.yaml           # Liste des thématiques et leurs périmètres
├── sources.yaml          # Sources à surveiller (rss, api, search)
└── prompts/
    ├── context.md        # Ligne éditoriale, missions et règles de sélection
    └── editorial.md      # Ton journalistique et critères de priorité (P1–P4)
```

---

## Développement & Qualité

Le projet utilise un harnais rapide basé sur `uv`, `ruff`, `ty` et `pytest` :

```bash
# Installer les hooks pre-commit (Prek)
prek install -t pre-commit -t commit-msg --overwrite

# Lint & formatage
uv run ruff check --fix . && uv run ruff format .

# Vérification de typage statique
uv run ty check

# Lancer les tests
uv run pytest

# Exécuter tous les checks
prek run --all-files
```

---

## Déploiement (VPS)

Le moteur est pensé pour tourner sur un simple VPS Linux (ex. cron matinal du lundi au vendredi à 6h45) :

```cron
45 6 * * 1-5 cd /opt/veille/engine && /root/.local/bin/uv run press-digest run-daily >> /var/log/press-digest.log 2>&1
```

---

## Licence

MIT
