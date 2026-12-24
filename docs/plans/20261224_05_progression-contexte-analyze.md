# Progression et contexte des lots IA

## Contexte

La commande `press-digest analyze` affiche déjà une barre Rich dans `src/press_digest/ai/pipeline.py`. Elle indique le numéro du lot, sa taille et le nombre d’articles traités, mais pas le volume de contexte envoyé au modèle.

Constat sur la réinitialisation :

- `_call_llm` construit à chaque appel une liste `messages` neuve avec uniquement le prompt system et le prompt user du lot courant.
- `_traiter_lot` recharge à chaque lot les `Sujet` dont `last_updated_at >= cutoff`, où `cutoff` correspond à `memoire_dedup_jours` (7 jours par défaut).
- Les sujets persistés après un lot sont donc visibles dans le prompt du lot suivant. Il n’y a pas de conversation LLM cumulative, mais il y a bien une mémoire métier rechargée depuis la base.
- Les retries réutilisent le même prompt ; un découpage récursif reconstruit les prompts et peut faire apparaître les sujets du premier sous-lot dans le second.

Objectif : enrichir la progression du lot courant avec une mesure du contexte, sans changer le comportement d’analyse ou de déduplication.

Décisions validées : estimation de tokens (pas de tokenizer exact), ventilation complète, observation uniquement. L’historique affiché correspond aux sujets récents de la mémoire configurable, 7 jours par défaut — pas à tous les sujets de la base.

## Approach

- Estimer les tokens avec une heuristique simple (`ceil(caractères / 4)`), sans dépendance, et afficher le signe `~` pour ne pas la prendre pour un compte exact Mistral.
- Mesurer les trois blocs réellement envoyés : prompt system, bloc historique des sujets récents, bloc articles du lot courant. Afficher leurs estimations, leurs nombres de sujets/articles et le total par rapport à la fenêtre de contexte.
- Ajouter `llm_context_window` à `Settings` (`LLM_CONTEXT_WINDOW`, 300 000 par défaut) pour le pourcentage affiché, sans figer le modèle ou sa limite dans le pipeline.
- Factoriser la construction des blocs du prompt user sans changer leur texte. Un callback optionnel de `_traiter_lot`, transmis dans les appels récursifs de découpage, transmet ces mesures à la boucle Rich avant chaque appel LLM.
- La liste `messages` de `_call_llm` reste neuve à chaque appel ; la mémoire métier rechargée depuis la base reste inchangée.

## Files to modify

- `src/press_digest/ai/pipeline.py` : blocs de prompt comptables, callback de contexte et rendu Rich du lot/sous-lot courant.
- `src/press_digest/config.py` : limite de contexte configurable.
- `.env.example` : documentation de `LLM_CONTEXT_WINDOW`.
- `tests/test_pipeline_context.py` *(nouveau)* : estimation, ventilation, rendu et réinitialisation des prompts entre deux lots.
- `tests/test_config.py` : valeur par défaut et surcharge de la limite de contexte.

## Reuse

- `_build_user_prompt` et `_build_system_prompt` dans `src/press_digest/ai/pipeline.py`, pour conserver exactement le format envoyé au LLM.
- La requête des sujets récents dans `_traiter_lot`, avec le `cutoff` calculé une fois par passe.
- Rich `Progress`, `TextColumn`, `BarColumn` et `TimeElapsedColumn` déjà présents.
- Les fixtures SQLite en mémoire et les mocks `_call_llm` des tests de pipeline.

## Steps

- [x] Choisir l’estimation de tokens, la ventilation complète et la conservation de la mémoire métier.
- [x] Factoriser les blocs system/historique/articles et leur estimation sans modifier le prompt envoyé.
- [x] Ajouter la limite configurable de contexte et son rendu `~total / 300k` avec ventilation.
- [x] Brancher le callback Rich avant chaque appel, y compris les sous-lots de découpage.
- [x] Couvrir par tests la réinitialisation des messages LLM et la mémoire rechargée depuis la base.
- [x] Exécuter le harnais complet du projet.

## Vérification

- Tests SQLite en mémoire avec LLM mocké, aucun appel réseau.
- Vérifier que deux lots successifs ont des messages LLM neufs mais que le second prompt contient les sujets récents persistés, sans réécrire les articles du premier lot.
- Vérifier les compteurs et estimations pour un lot de 15 articles, un lot partiel et un sous-lot après découpage.
- Vérifier que `LLM_CONTEXT_WINDOW` change uniquement le pourcentage affiché.
- Harnais : `uv run ruff check --fix . && uv run ruff format .`, `uv run ty check`, `uv run pytest`, `prek run --all-files`.
