# Tags de version press-digest (v0.1 → v0.5)

## Contexte

- `pyproject.toml` est actuellement en `0.1.0` et aucun tag Git n’existe encore.
- Le moteur CLI couvre déjà la collecte RSS, l’analyse IA et le rendu HTML sur périodes.
- Usage retenu : les commandes manuelles `collect`, `analyze` et `render`; l’email et `run-daily` ne sont pas le critère du MVP.
- La roadmap reste notamment l’interface web, le collecteur `search`, le PDF et les migrations Alembic.
- Demande validée : tags rétroactifs sur l’historique, selon une progression de maturité produit.

## Approche

Proposer cinq tags SemVer retroactifs, du MVP manuel à l’état consolidé actuel :

| Tag | Commit | Jalons |
| --- | --- | --- |
| `v0.1.0` | `50b9752` | Premier MVP manuel : `collect`, `analyze`, `render`. |
| `v0.2.0` | `564f67f` | Profil d’exemple exploitable et validation des prompts. |
| `v0.3.0` | `8c3bbdd` | Analyse fiabilisée : pas de lot perdu silencieusement, retries et reprise. |
| `v0.4.0` | `4e5cf41` | Périodes unifiées entre collecte et rendu, avec récapitulatif sur plage. |
| `v0.5.0` | `87dd47c` | État consolidé actuel, ciblage des sources pour `collect` et `analyze`. |

Utiliser des tags annotés pour porter un court message de release. Ne pas réécrire l’historique.

## Fichiers à modifier

- Aucun fichier à modifier pour placer les tags sur les commits existants.
- `pyproject.toml` reste en `0.1.0` dans les anciens instantanés ; une synchronisation avec `v0.5.0` nécessite un commit séparé, puis un tag sur ce nouveau commit. Ne pas réécrire l’historique pour corriger les versions passées.

## Réutilisation

- Historique Git et roadmap du `README.md` pour rattacher chaque version à des livrables vérifiables.

## Étapes

- [x] Valider les cinq commits et les libellés de version ci-dessus.
- [x] Créer les tags annotés uniquement sur demande explicite, sans push.
- [x] Décider séparément si `pyproject.toml` doit passer en `0.5.0` dans un nouveau commit.

## Vérification

- Tags SemVer croissants sur des commits dans le bon ordre, messages de release vérifiables, et aucun tag ou push sans validation explicite.
