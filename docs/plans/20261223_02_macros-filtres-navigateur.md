# Macros de volume et filtres Nouveaux / Échos / Opportunités

## Context

La variante navigateur replie tous les sujets par défaut. Il faut rendre le volume et la nature des sujets lisibles sans les déplier, puis faciliter les passages « 100 % nouveautés » et « sujets actionnables en com’ ».

## Décisions

- Cible exclusive : `digest_navigateur.html.j2`. L’archive email statique et son rendu restent inchangés.
- Le volume d’une carte compte les médias et articles de la période courante, sans les sources antérieures des échos.
- Les deux bascules sont indépendantes, cumulables entre elles et avec priorité, rubrique et recherche. Elles s’appliquent aussi aux entrées de la une ; « Tous » les réinitialise.
- Le ratio des rubriques suit les cartes visibles après filtrage : `— N nouveaux · M échos`.
- Le préfixe LLM est retiré à l’affichage dans les cartes et la une, sans modifier le JSON source.

## Approach

1. Ajouter dans la barre de filtres deux boutons bascules « Masquer les échos » et « 💡 Opportunités », avec état actif et `aria-pressed`.
2. Dans `renderSubject()`, calculer `subject.sources.length` et le total de `source.articles.length`, puis afficher un compteur discret `N média(s) · M art.` dans la ligne de titre.
3. Étendre `state` avec `hideEchoes` et `opportunitiesOnly`. Exposer sur chaque carte et chaque entrée de la une les informations `is_echo` et présence d’opportunités, puis les intégrer à `applyFilters()` et `resetFilters()`.
4. Ajouter un `<span>` de compteur dans chaque `<h2>` de rubrique et le recalculer dans `applyFilters()` à partir des `.sujet-card` non masquées de la section.
5. Centraliser le nettoyage `title.replace(/^P[1-4]\s*[—–-]\s*/i, "")` et l’utiliser pour les cartes et la une. La copie reprendra ainsi le titre déjà nettoyé.

## Fichiers à modifier

- `src/press_digest/report/templates/digest_navigateur.html.j2`
- `tests/test_report_navigateur.py`

Aucune modification de `context.py`, du payload ou du rendu email n’est nécessaire : les données existantes suffisent.

## Réutilisation

- `subject.sources` pour les volumes de la période.
- `subject.is_echo` et `oppsBySubject` pour identifier les échos et les opportunités.
- `applyFilters()`, `resetFilters()`, `prioAllows()` et `scopeAllows()` pour conserver un seul point de décision sur la visibilité.
- Les styles `.chip.is-active` et `.sujet-head` existants pour les nouveaux contrôles.

## Steps

- [x] Ajouter les styles discrets du volume, des bascules et des compteurs de rubriques.
- [x] Rendre le volume média/article sur chaque carte.
- [x] Ajouter les deux bascules et leurs attributs de données.
- [x] Étendre l’état, les filtres, la une, le compteur global et la réinitialisation.
- [x] Ajouter et actualiser les ratios nouveaux / échos des rubriques.
- [x] Nettoyer les préfixes de priorité dans les deux chemins d’affichage des titres.
- [x] Ajouter les tests de régression du gabarit et du payload.

## Vérification

- `uv run pytest tests/test_report_navigateur.py tests/test_report_filtres.py tests/test_report_rubriques.py`
- Harnais complet : Ruff, `ty`, pytest et `prek run --all-files`.
- Générer un rapport navigateur et le contrôler dans Chromium : état initial replié, volumes exacts, filtres combinés, ratios actualisés, réinitialisation, copie sans préfixe LLM et absence de régression de la une.
