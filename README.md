# press-digest-engine

Moteur open-source et agnostique de veille presse quotidienne assistée par intelligence artificielle.

Conçu pour séparer strictement la **collecte déterministe** (flux RSS, datation stricte et déduplication en base de données) de **l'analyse éditoriale** (filtrage, regroupement inter-médias, synthèse structurée et détection d'opportunités par LLM).

---

## Fonctionnalités clés

- **Architecture découplée (Moteur / Profil)** : le code Python ne contient aucune règle métier en dur. Les thématiques, sources, libellés d'affichage et prompts éditoriaux sont chargés dynamiquement depuis un dossier externe (`PROFILE_DIR`).
- **Collecte déterministe & respect des paywalls** : agrégation de flux RSS (`feedparser`) et extraction propre des extraits publics (`trafilatura`), sans aucun contournement de paywall ni contournement d'anti-bot. `check-profile --sonder-flux` retrouve les flux RSS qui existent mais ne sont pas déclarés ; les sources réellement muettes sont **comptées et nommées**, pas silencieusement ignorées.
- **Mémoire et déduplication sur 7 jours** : regroupement des articles traitant d'un même événement en un sujet unique et distinction entre une information *nouvelle* et un *nouveau développement* sur un dossier suivi.
- **Éditions adaptatives, et période couverte affichée** : fenêtre de 24h en semaine, 72h le lundi matin pour couvrir le week-end, déclenchement manuel à la demande. La fenêtre réellement appliquée est **enregistrée sur l'édition** (`coverage_from` / `coverage_to`) et rappelée en tête du rapport, avec le détail horaire en repli.
- **Sorties IA structurées** : contrats JSON stricts via Pydantic (hiérarchisation de priorité 1 à 4, chiffres clés, impact cible, méthodologie d'étude, réserves sur une info non confirmée et suggestions d'angles éditoriaux).
- **Diffusion email & archives** : envoi automatique d'un email HTML (Resend), et archivage systématique du rapport dans `<PROFILE_DIR>/data/revues-presse/<date>_<type>.html`.
- **Récap de période à la demande** : `render --date`, `--last 7` ou `--from` recompose, sans rappeler le LLM, les sujets portés par les articles arrivés sur la plage.
- **Base de données portable** : modélisée avec `SQLModel` sur SQLite par défaut, prête pour une bascule transparente vers PostgreSQL.

---

## Architecture

```text
press-digest-engine/            # Moteur générique (public)
├── profiles/
│   └── example_famille/        # Profil d'exemple (thématiques Famille & Société)
├── src/press_digest/
│   ├── config.py               # Chargement .env + PROFILE_DIR, fenêtre de l'édition
│   ├── period.py               # La période couverte : jours calendaires ou fenêtre glissante
│   ├── cli.py                  # Commandes CLI (check-profile, seed, collect, analyze, render, run-daily)
│   ├── db/                     # Modèles SQLModel, moteur DB et seed idempotent
│   ├── collectors/             # Collecte RSS et extraction de texte public
│   ├── ai/                     # Schémas Pydantic, pipeline LLM et squelettes de prompts
│   ├── report/                 # Contexte du rapport (édition ou période), gabarit HTML, archivage
│   └── delivery/               # Envoi email (Resend)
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
PROFILE_DIR=./profiles/example_famille
DATABASE_URL=sqlite:///./dev_example.db

# Moteur IA (endpoint compatible OpenAI : OpenAI, Gemini, Mistral, Ollama…)
LLM_API_KEY=...
# LLM_BASE_URL=
LLM_MODEL=gpt-4o-mini

# Envoi de la revue (optionnel)
# RESEND_API_KEY=...
# EMAIL_FROM=veille@mon-domaine.org
# EMAIL_TO=com@mon-domaine.org
```

Une même variable déclarée deux fois dans `.env` : **la dernière ligne gagne**. Pour garder un profil
public et un profil privé, mettez-les dans deux fichiers (ou deux dépôts) plutôt qu'en double.
Toutes les variables lues par le moteur sont listées dans `.env.example`.

Le fichier `.env.example` documente aussi `TAVILY_API_KEY`, réservé au collecteur `search` de la roadmap.

### 3. Initialisation de la base de données

Charge les thématiques et les sources définies dans le profil actif (opération idempotente) :

```bash
uv run press-digest seed
```

### 4. Lancer une veille

```bash
# Pipeline complet : collecte -> analyse IA -> rendu HTML archivé (-> envoi avec --send)
uv run press-digest run-daily
uv run press-digest run-daily --send
uv run press-digest run-daily --max-articles 80   # plafond d'analyse, sur les parutions les plus récentes
```

Actions manuelles :

```bash
uv run press-digest check-profile            # valide les YAML et exige des prompts non vides
uv run press-digest check-profile --sonder-flux   # sonde les sources muettes (lecture seule)
uv run press-digest seed                     # synchronise le profil (et --demo pour une revue)
uv run press-digest collect                  # 24 h (72 h le lundi), fenêtre appliquée affichée
uv run press-digest collect --last 5         # rattrape 5 jours calendaires
uv run press-digest collect --from 2026-12-01  # rattrape depuis cette date incluse
uv run press-digest analyze                  # analyse les lots en attente
uv run press-digest analyze --rejouer-erreurs    # renvoie au LLM les lots restés en échec
uv run press-digest render                   # récap du jour ; voir « Récap de période » ci-dessous
```

---

## Ce que couvre une édition

Chaque revue porte la fenêtre réellement traitée, et plus seulement sa date de publication :

- la **fenêtre de collecte** vient du profil (`edition.fenetre_heures` : `fenetre_semaine_heures`,
  72 h le lundi) ; `collect --last/--from` la remplace par des jours calendaires ;
- `run-daily` l'enregistre sur l'édition (`revues_presse.coverage_from` / `coverage_to`) ; plusieurs
  passes dans la même journée **élargissent** la période au lieu de l'écraser. Un `analyze` seul, qui
  ne connaît pas la collecte, la prend sur `min(date_collecte)` des articles qu'il traite ;
- le document, lui, n'annonce que sa date (`Édition du 12 déc. 2026`, « · couvre le week-end » le
  lundi) : la fenêtre vécue se lit dans la ligne de sortie CLI ;
- les compteurs de la ligne de synthèse sont **bornés sur cette période** ;
- les sujets sont classés **par priorité (P1 → P4)** dans l'édition comme dans le récap de période,
  à priorité égale l'ordre d'enregistrement en base est conservé ;
- le volume suit les sources du profil : `run-daily --max-articles N` plafonne l'analyse en gardant
  les parutions les plus récentes (un gros flux quotidien en amène ~25 à lui seul) ;
- **un sujet ne se raconte qu'une fois** : une étude (`type_rubrique: etude`) et une prise de position
  d'une autre association (`veille_ecosysteme`) quittent leur rubrique thématique pour deux rubriques
  propres, « Études et chiffres à retenir » et le libellé `label_veille_ecosysteme` du profil ;
- la une annonce les sujets P1 puis P2, dans la limite de `edition.a_la_une_max`, avec une ancre vers
  leur fiche complète : sélection d'affichage, pas une décision du modèle ;
- une passe lancée avec une fenêtre (`run-daily`) n'analyse **que les parutions de cette fenêtre** : un
  rattrapage ancien reste en base, la CLI le compte et renvoie à `analyze` seul. Les lots suivent
  l'ordre des parutions, pour que les reprises d'un même événement partent dans le même appel.

Le HTML est stocké en base (`revues_presse.contenu_html`) et archivé dans
`<PROFILE_DIR>/data/revues-presse/<date_edition>_<type_edition>.html`.

---

## Récap de période

```bash
uv run press-digest render                        # la journée en cours (fuseau de l'édition)
uv run press-digest render --date 2026-12-15      # une journée précise
uv run press-digest render --last 7               # 7 derniers jours
uv run press-digest render --from 2026-12-12      # de cette date à aujourd'hui
uv run press-digest render --from 2026-12-01 --to 2026-12-07   # dates incluses
uv run press-digest render --revue-id 12          # rejoue l'édition publiée, telle quelle
```

Le récap **recompose ce qui a déjà été analysé** : sujets portés par un article arrivé (`date_collecte`)
dans la plage, articles listés et compteurs bornés dessus. Aucun appel LLM, rien écrit en base — le HTML
et son archive `recap_<from>_au_<to>.html` sont les seuls artefacts. Plage vide : rien n'est écrit,
code de sortie 1.

`collect` et `render` parlent la même grammaire (`--last` / `--from`, même fuseau), mais ne filtrent pas
sur la même date : la collecte regarde `date_publication`, le récap `date_collecte`. Un article
rattrapé aujourd'hui entre donc dans le récap d'aujourd'hui.

`--revue-id` reste le seul mode fidèle à une édition **telle qu'envoyée** : les résumés `Sujet` sont
réécrits à chaque passe, donc recomposer une semaine ne rend pas le texte publié ce jour-là.

---

## Rien ne disparaît en silence

Chaque article envoyé au LLM repart avec **un statut terminal** ; aucun ne peut rester
invisiblement dans la file du prochain lot, parce qu'un lot perdu faisait taire 15 articles sans
que l'édition le dise.

| `statut_traitement` | Sens | Issue |
| --- | --- | --- |
| `brut` | En attente d'analyse | traité à la passe suivante |
| `filtre` | Retenu dans un sujet de la revue | — |
| `ignore` | Le modèle l'a écarté (hors sujet, doublon, marronnier) | — |
| `erreur_analyse` | Lot en échec après retries et découpage | `analyze --rejouer-erreurs` |
| `non_classe` | Le modèle n'en a parlé nulle part | `analyze --rejouer-non-classes` |

La boucle d'analyse retry trois fois avec backoff, **decoupe un lot qui échoue jusqu'à isoler
l'article fautif** (un seul titre toxique ne doit pas coûter 14 analyses), et s'arrête
immédiatement sur une erreur de configuration (`LLM_API_KEY`, `LLM_MODEL`) plutôt que de
multiplier les appels vers un endpoint mort. La passe rend un bilan chiffré affiché par la CLI
(« 3/4 lot(s) analysé(s) … ») et, s'il manque des articles, **le rapport HTML le dit** sous la
période couverte.

Une passe qui n'analyse rien ne laisse **aucune édition fantôme** : la revue du jour n'est écrite
que si au moins un lot a abouti.

---

## Roadmap

Ce que le moteur ne fait **pas encore**, bien que la documentation ou les dépendances l'évoquent :

- **Interface web d'exploitation** (FastAPI + HTMX) : archives consultables, recherche, filtres,
  favoris, export Excel, génération de brouillons à la demande. Les dépendances `fastapi`, `uvicorn`
  et `openpyxl` sont déjà déclarées à cet effet.
- **Collecteur `search`** pour les sources sans aucun point d'entrée machine. Le travail de
  repérage est fait par `check-profile --sonder-flux`, qui probe les chemins usuels
  (`/rss.xml`, `/feed/`, …) et les liens `<link rel=alternate>` : sur un profil de 19 sources,
  **4 sources déclarées `search` avaient en fait un flux RSS gratuit** et collectent maintenant
  (20 articles sur 36 lors de la première passe). Restent 3 sources réellement muettes : l'une
  répond 200 avec sa propre page 404 sur tous les chemins, les deux autres opposent un anti-bot
  (Radware, 503) qui bloque aussi une requête de navigateur — et le moteur ne force pas un
  anti-bot, par construction. Seule issue conforme pour elles : l'index d'un moteur de recherche.
  À ce volume (4 requêtes/jour ≈ 120 crédits/mois), le plan gratuit Tavily (1 000 crédits/mois,
  sans carte bancaire) suffit largement : c'est une dépendance et une clé de plus, pas une dépense.
- **Export PDF**.
- **Alembic** pour les migrations : le schéma évolue pour l'instant par ajout idempotent de colonnes
  nullable (`db/engine.py::ensure_missing_columns`), ce qui suffit tant qu'aucune colonne NOT NULL
  n'est ajoutée.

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

Une source déjà en base est **reconnue par son nom** : changer son `url_flux` dans le YAML met sa
ligne à jour au lieu d'en créer un doublon, et les articles déjà collectés suivent. Une source
retirée du YAML reste en base (des articles s'y rattachent) et `seed` la signale comme orpheline.

Les deux fichiers de prompt sont **obligatoires et ne peuvent pas être vides** : `check-profile` échoue
sinon, parce qu'un prompt vide ne casse pas le pipeline mais retire silencieusement la consigne
éditoriale au LLM. Le profil d'exemple en fournit un modèle réutilisable.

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
