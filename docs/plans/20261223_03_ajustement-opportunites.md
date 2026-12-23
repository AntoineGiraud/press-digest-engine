# Ajustement des opportunités de communication

> Révision one-shot : `alias_formats` et la commande `fix-formats` ont été supprimés. Les deux bases ont été corrigées explicitement ; seuls `formats_disponibles` et `libelles_formats` restent configurés.

## Context

`analyze` ajoute une ligne `OpportuniteCom` à chaque passe, sans date de rattachement. Le rendu charge donc tout l’historique d’un sujet : doublons exacts, anciennes formulations et trop d’opportunités se cumulent dans les revues.

Objectif : fiabiliser les revues, imposer les formats configurés aux nouvelles sorties et aligner l’historique sur ces formats canoniques.

## Approach

- Dans `report/context.py`, trier les opportunités de chaque sujet par `Immédiat` → `Cette semaine` → `Fond`, puis par id décroissant ; dédupliquer sur `(sujet_id, angle normalisé)` et garder 3 maximum par sujet.
- Dans `ai/pipeline.py`, ne pas insérer une nouvelle opportunité si le même angle normalisé existe déjà pour le sujet, y compris dans le lot en cours. Le nouveau message est ignoré dans ce cas ; aucune ligne existante n’est modifiée.
- Partager les fonctions de normalisation dans un petit module `opportunites.py`. La clé d’angle utilise `casefold` et normalise les espaces.
- Conserver `formats_disponibles` comme enum canonique envoyé au LLM et valider `format_recommande` contre cette liste. Une réponse avec un format invalide suit le chemin d’erreur/rejeu existant.
- Ajouter dans la configuration du profil `libelles_formats` (format canonique → label) et `alias_formats` (alias → format canonique). Les aliases ciblent obligatoirement une valeur de `formats_disponibles` et restent dans `PROFILE_DIR`.
- Ajouter une migration idempotente explicite qui met à jour les `OpportuniteCom.format_recommande` existants reconnus vers leur format canonique. Les valeurs inconnues sont conservées ; leur badge utilise le libellé brut nettoyé, sans supprimer l’opportunité.

## Files to modify

- Nouveau `src/press_digest/opportunites.py` : clés normalisées, alias et libellés.
- `src/press_digest/config.py` : tables optionnelles `libelles_formats` et `alias_formats`.
- `profiles/example_famille/config.yaml` : exemple de formats canoniques, labels et alias.
- `src/press_digest/ai/schemas.py` : enum dynamique ou validateur équivalent pour `format_recommande`.
- `src/press_digest/ai/pipeline.py` : validation des nouvelles sorties et déduplication à la persistance.
- Nouveau `src/press_digest/db/migrations.py`, `src/press_digest/cli/fix_formats.py` et `src/press_digest/cli/__init__.py` : migration idempotente de l’historique via une commande explicite.
- `src/press_digest/report/context.py` : tri, déduplication, plafond et libellé affiché.
- `src/press_digest/report/templates/digest.html.j2` et `digest_navigateur.html.j2` : badges normalisés.
- Tests de pipeline, de migration, de rendu et de payload navigateur.

## Reuse

- `src/press_digest/ai/schemas.py` : urgences déjà typées `Immédiat`, `Cette semaine`, `Fond` et point d’extension pour le format.
- `src/press_digest/ai/pipeline.py` : gestion existante des réponses invalides et des rejouements.
- `src/press_digest/report/context.py` : point commun aux payloads HTML et navigateur.
- `src/press_digest/config.py` : chargement existant de `ProfileConfig` et de `opportunites_com`.

## Steps

- [x] Confirmer le périmètre : affichage et persistance.
- [x] Confirmer la règle : 3 maximum par sujet, tri par urgence puis id décroissant.
- [x] Définir les alias de formats ; une valeur inconnue conserve un libellé brut nettoyé.
- [x] Ignorer le nouveau doublon d’angle, même si son message diffère.
- [x] Imposer l’enum dynamique des formats aux nouvelles sorties du LLM.
- [x] Ajouter la configuration canonique des labels/alias et l’utilitaire de normalisation.
- [x] Mettre à jour l’historique existant avec la migration idempotente.
- [x] Implémenter le nettoyage, la déduplication à la persistance et les libellés normalisés.
- [x] Ajouter les tests de non-régression.

## Normalisation des formats (exemples)

Chaque alias doit cibler une valeur canonique de `formats_disponibles`. Par exemple :

- `communique_de_presse`, `communiqué_de_presse`, `communiqué de presse` → `communique` → badge « Communiqué de presse » ;
- `post_linkedin_x`, `post LinkedIn`, `post LinkedIn / X` → `post_reseaux` → badge « Publication réseaux sociaux » ;
- `podcast_des_familles`, `podcast_des_families` → `podcast` → badge « Podcast ».

La migration réécrit ces valeurs d’historique vers la forme canonique ; le rendu utilise ensuite le label configuré. Les clés des aliases sont comparées sans casse, accents, underscores ni espaces superflus. Les valeurs inconnues restent en base et affichables avec un libellé brut nettoyé.

## Verification

- Tests ciblés puis suite complète, lint, typage et hooks selon `AGENTS.md`.
- Vérifier une revue contenant des doublons et plusieurs passes sur un même sujet.
- Vérifier qu’un doublon n’est plus persisté lors d’une nouvelle analyse, y compris dans un même lot.
- Vérifier qu’un format hors enum est rejeté/rejoué et qu’une valeur inconnue historique est conservée.
- Vérifier que la migration réécrit les alias vers les formats canoniques et qu’un second passage ne change rien.
- Vérifier le plafond, l’ordre par urgence et les badges dans le HTML et le JSON navigateur.
- Exécuter `uv run ruff check --fix . && uv run ruff format .`, `uv run ty check`, `uv run pytest` et `prek run --all-files`.
