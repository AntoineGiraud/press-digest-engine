# Déplier un sujet précis + filtrer par rubrique depuis « Accès rapide »

## Context

Deux irritants dans le HTML généré (`src/press_digest/report/templates/digest.html.j2`) :

1. **Plier / déplier est global.** Le bouton « Vue compacte » bascule `body.compact-mode`, une seule
   règle CSS masque toutes les `.sujet-detail`. Une fois tout plié, aucun moyen de rouvrir **un**
   sujet sans tout rouvrir.
2. **« Accès rapide » ne fait que sauter d'une ancre à l'autre.** Les pastilles P1/P2/P3/P4 filtrent
   déjà au clic ; les pastilles de thème et de rubrique ne filtrent rien. On veut le même réflexe :
   clic sur `Politique familiale & Démographie (2)` → ne garder que les sujets de cette thématique,
   partout (à la une, opportunités, Études, Veille associative). Clic sur `Opportunités (51)` →
   n'afficher que la rubrique opportunités.

## Ce que le code dit déjà (vérifié)

- Un sujet **n'apparaît qu'une fois** : `_assemble` (`context.py:150-160`) envoie un sujet soit dans sa
  rubrique thématique, soit dans `etudes`, soit dans `veille` (`une_seule_fois`). Les rubriques Études
  et Veille associative ne dupliquent donc pas le sujet, elles l'accueillent. → rien à changer de ce
  côté, juste à filtre les cartes là où elles sont.
- Chaque carte est déjà identifiable : `.sujet-card` porte `data-prio`, `id="sujet-<id>"`. Elle ne
  porte **ni** sa thématique **ni** sa rubrique : il faut les exposer en `data-*`.
- Les cartes opportunité (`.opp-card`) ne portent **aucune** référence exploitable par le filtre :
  l'entrée ne contient que `opp`, `sujet_id`, `sujet_titre`. La thématique du sujet parent est
  pourtant disponible dans `une_seule_fois[sujet_id]["thematique"]` → à injecter dans le contexte.
- Les pastilles de thème sont générées depuis `by_theme.items()` (libellé → items) : le libellé est
  déjà la clé du dictionnaire, donc une clé de filtre suffisante.
- **Bug existant à corriger au passage** : `filterCount` est utilisé ligne 392 du gabarit sans jamais
  être déclaré. Chaque clic sur P1/P2/P3/P4 lève une `ReferenceError` après l'affichage des cartes :
  le compteur « N / M sujets affichés » reste vide, les rubriques vides ne se masquent pas et la
  pastille active ne se marque pas.

## Décisions prises

- **Un seul périmètre actif à la fois** (thème OU Opportunités OU Études OU Veille), en cumul (ET) avec
  la pastille de priorité et la recherche. Second clic sur la même pastille = annule le périmètre.
- **La sélection doit se voir** : pastille active en couleur pleine, texte blanc, marqueur « ✓ » et
  contour renforcé — les `opacity: 0.55` actuels ne suffisent pas. Même traitement pour P1-P4.
- **Clic sur le titre = repli/dépliage dans les deux modes** ; le bouton global efface les exceptions.
- **Les pastilles d'accès rapide ne naviguent plus** : elles filtrent seulement, la page ne bouge pas
  (elles perdent leur `href` d'ancre, deviennent des `<button>`).
- **Compteurs des pastilles statiques** ; seul `#filter-count` reflète le filtrage.
- **Les liens « ↳ Voir le sujet » et ceux de la à la une ouvrent la carte cible** (`is-open`) : sinon un
  saut vers un sujet replié n'affiche qu'un titre. À retirer de la liste si tu préfères que le repli
  reste strictement manuel.

## Approche

Tout reste dans le gabarit (HTML + JS inline, aucun build, aucun fichier annexe : le HTML part en
mail et doit rester autonome). Une seule fonction `applyFilters()` décide de la visibilité de chaque
bloc à partir de trois axes : priorité, périmètre (thème / rubrique), recherche.

### 1. Déplier un sujet à la fois

- Chaque carte porte un état explicite : classe `is-open` / `is-closed`, absente = suivre le mode global.
- CSS :
  - `body.compact-mode .sujet-card:not(.is-open) .sujet-detail { display: none }`
  - `body:not(.compact-mode) .sujet-card.is-closed .sujet-detail { display: none }`
- La ligne de titre (`.sujet-head`) devient cliquable (`cursor: pointer`, chevron ▸/▾ + `aria-expanded`),
  avec un bouton `.sujet-toggle` pour le clavier. Le clic dans `.copy-btn` est ignoré ; les `<details>`
  de sources sont dans le détail, donc hors zone de repli.
- Le bouton « Vue compacte / Vue détaillée » redevient un tout plier / tout rouvrir et **retire toutes
  les classes `is-open` / `is-closed`**.

### 2. Filtrer par rubrique

- Pastilles « Accès rapide » → `<button data-filter-theme="<libellé>">` ou
  `data-filter-section="opportunites|etudes|veille"`, comportement bascule comme `data-filter-prio`.
- Attributs de filtrage : `data-theme` + `data-section` sur `.sujet-card`, `data-theme` sur `.opp-card`
  et sur chaque `<li>` de la à la une. Chaque bloc (à la une, chaque `.theme-section`, `#etudes`,
  `#veille`, `#opportunites`) se masque quand plus rien n'y est visible — généralisation de la boucle
  `sections` déjà écrite, qui ne couvrait ni les opportunités ni la à la une.
- Règle de périmètre : une pastille de **thème** garde toutes les rubriques mais n'y laisse que les
  items du thème ; une pastille de **rubrique** n'affiche que cette rubrique.
- `#filter-count` (réparé) annonce « N / M sujets affichés », et « K / T opportunités affichées » quand
  le périmètre actif est Opportunités — sinon il annoncerait 0 sujet alors que 51 cartes sont visibles.
- **« Tous (70) » devient la remise à zéro complète** : priorité, périmètre et champ de recherche.
- Style d'état actif dans le bloc `<style>` (`.chip`, `.chip.is-active`) avec `!important` sur fond et
couleur : les styles en ligne restent ceux d'aujourd'hui, un client mail qui ne exécute pas le JS voit
donc un rapport identique (`!important` est nécessaire, une règle de feuille ne gagne pas un `style=`).

## Fichiers à modifier

- `src/press_digest/report/templates/digest.html.j2` — CSS (`compact-mode` par carte, `.chip.is-active`,
  `.sujet-head`), macro `sujet_card` (state et `data-*`, paramètre `section` à la place de
  `afficher_theme`), pastilles d'accès rapide, `data-theme` sur `.opp-card` et sur la à la une,
  réécriture du `<script>` (filtres + repli par carte + réparation de `filterCount`).
- `src/press_digest/report/context.py` — `thematique` sur les entrées `opportunites` (depuis
  `une_seule_fois`) et sur les entrées `a_la_une` (`_a_la_une`, `context.py:92-108`).
- `tests/test_report_filtres.py` (nouveau) — assertions sur les `data-*` émis, en réutilisant les
  fixtures de `tests/test_report_rubriques.py` (`base`, `_sujet`, `flat`).

## Réutilisation

- `applyFilters()` / `activePrio` / boucle `sections` : `digest.html.j2:378-420` — structure à étendre,
  pas à réinventer.
- Pattern de pastille bascule : `data-filter-prio` (`digest.html.j2:96-108`) et son handler
  `activePrio = prio === activePrio && prio !== "all" ? "all" : prio`.
- `une_seule_fois` (`context.py:161`) : le map sujet → item déjà construit, source de `thematique`
  pour les opportunités et la à la une.
- Fixtures de tests : `base`, `_sujet`, `_ids_de_base`, `flat` dans `tests/test_report_rubriques.py`.

## Steps

- [x] Step 1 — `context.py` : `thematique` dans les entrées `a_la_une` et `opportunites`.
- [x] Step 2 — gabarit : `sujet_card(item, section=...)` émet `data-theme`, `data-section`, une ligne de
  titre `.sujet-head` avec chevron, et le détail dans `.sujet-detail` (déjà le cas).
- [x] Step 3 — gabarit : `data-theme` sur `.opp-card` et sur les `<li>` de la à la une ; ancres des
  rubriques déjà en place, en ajouter une sur le bloc à la une (`id="a-la-une"`, `data-block="une"`).
- [x] Step 4 — gabarit : pastilles d'accès rapide en `<button class="chip" data-filter-theme|section>`.
- [x] Step 5 — gabarit : CSS `.chip.is-active` (fond plein, texte blanc, ✓, contour) + `.sujet-head`.
- [x] Step 6 — `<script>` : état `{prio, scope, query}`, `applyFilters()` sur cartes + blocs, compteur,
  remise à zéro par « Tous », clic carte (`.is-open`/`.is-closed`, `.copy-btn` ignoré), bouton global
  qui vide les états par carte ; déclarer `filterCount`.
- [x] Step 7 — tests : `data-theme`/`data-section` par rubrique, opportunité rattachée à son thème,
  à la une filtrable, pastilles rendues en boutons de filtrage.

## Vérification

- [x] `uv run pytest tests/test_report_filtres.py tests/test_report_rubriques.py tests/test_report_periode.py`
- [x] `uv run ruff check --fix . && uv run ruff format . && uv run ty check` puis `prek run --all-files`
- [x] Régénérer un récap sur une plage fournie (`uv run press-digest render --from 2026-12-13 --to
      2026-12-15`) et ouvrir le HTML archivé : plier tout puis ouvrir **un** sujet, refermer un sujet en
      vue détaillée, « Vue compacte » après des exceptions individuelles → tout revient aligné.
- [x] Cliquer un thème → seuls ses sujets restent, à la une et opportunités réduites, rubriques vides
      masquées ; cliquer Opportunités → la rubrique seule ; combiner thème + P1 ; vérifier la ligne
      « N / M sujets affichés » et le counter en mode Opportunités ; « Tous » remet tout à zéro.
- [x] Vérifier que le HTML rendu tel quel dans un client mail (pas de JS) est inchangé par rapport à
      aujourd'hui.
