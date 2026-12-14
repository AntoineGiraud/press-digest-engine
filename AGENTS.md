# Guide projet — press-digest-engine

## Principe d'architecture
- Ce dépôt est un **moteur générique** de veille presse quotidienne.
- **Aucune référence métier spécifique** (nom d'organisation, ligne éditoriale privée, sources privées) ne doit être codée en dur dans `src/`.
- Toute la configuration éditoriale (thématiques, sources, libellés, prompts de contexte) est chargée dynamiquement depuis le dossier défini par `PROFILE_DIR`.

## Harnais obligatoire avant de valider une tâche
1. Ajouter une dépendance : `uv add <pkg>` (ne jamais éditer les versions à la main).
2. Lint & formatage : `uv run ruff check --fix . && uv run ruff format .`
3. Typage statique : `uv run ty check`
4. Tests : `uv run pytest`
5. Hooks complets : `prek run --all-files`

## Conventions de code
- **Base de données (`src/press_digest/db/models.py`)** : utiliser exclusivement `SQLModel`. Aucun SQL brut spécifique à SQLite (maintenir la compatibilité PostgreSQL).
- **Sorties IA (`src/press_digest/ai/schemas.py`)** : utiliser des modèles `Pydantic` purs (`BaseModel`, sans `table=True` ni clés techniques).
- **Prompts** : les squelettes techniques vivent dans `src/press_digest/ai/prompts/` ; le contexte métier est injecté depuis `PROFILE_DIR/prompts/`.
- **Collecte** : respecter strictement les paywalls (uniquement flux RSS, APIs publiques et extraits publics).
- **Tests** : toujours utiliser une base SQLite en mémoire (`sqlite://`) et mocker les appels réseau/LLM.

## Commit & documentation

- **Pas de commit ni de `git add` sans demande explicite** : proposer le message, prêt à coller,
  corps de **5 lignes maximum** (ce qui change, pourquoi, ce qui casse, comment c'est vérifié).
- **README concis, par construction** : ce document explique le moteur et ses commandes, il ne
  reproduit ni le `--help`, ni le schéma de la base, ni l'historique des évolutions. Une section qui
  dépasse 10 lignes se coupe. Une phrase par limite ou écart.
- Le détail vit dans le code : un module bien nommé (`report/render.py`) documente mieux qu'un paragraphe.
