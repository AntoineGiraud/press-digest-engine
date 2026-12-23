# Fusion des sujets proches — analyse

## Contexte

La commande `analyze` crée et rattache des sujets via un appel LLM par lot. Un cas a montré deux sujets trop proches, sans mécanisme automatique de fusion identifié.

## Constats actuels

- `src/press_digest/cli/analyze.py` appelle `run_analysis` ; il ne fusionne rien.
- `src/press_digest/ai/pipeline.py` envoie chaque lot au LLM avec les articles et les sujets récents.
- Le prompt demande de regrouper les articles d’un même événement dans un seul `SujetOutput`.
- `_persist_batch` crée un `Sujet` si `sujet_existant_id` est absent ; sinon `_upsert_sujet` réutilise ce sujet et met seulement à jour `resume` et `last_updated_at`.
- Les articles sont ensuite rattachés à `Sujet.id` via `RawArticle.sujet_id`.
- La mémoire est limitée à `memoire_dedup_jours` (7 jours dans le profil exemple), mais le rapprochement reste confié au LLM.
- Aucun calcul de similarité, aucune passe de fusion et aucune commande de fusion n’ont été trouvés.

## Question à trancher

Faut-il seulement documenter ce comportement, ou concevoir une fusion des sujets proches (automatique, proposée à validation, ou commande manuelle) ?

## Fichiers à examiner pour une implémentation

- `src/press_digest/ai/pipeline.py`
- `src/press_digest/ai/schemas.py`
- `src/press_digest/ai/prompts/digest_system.j2`
- `src/press_digest/db/models.py`
- `src/press_digest/cli/analyze.py`
- `tests/test_pipeline_recovery.py`
