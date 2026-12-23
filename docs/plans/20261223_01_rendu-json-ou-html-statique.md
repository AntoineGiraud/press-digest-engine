# Alléger le rendu HTML sans perdre l’autonomie du fichier

## Contexte

Le rapport est actuellement un HTML complet produit par Jinja dans `src/press_digest/report/templates/digest.html.j2`, avec CSS et JS inline. L’archive est aussi le corps de l’email (`src/press_digest/delivery/email.py`).

Mesures sur `preview_revue.html` (890 821 octets) :

- 3 344 éléments et 2 715 attributs `style` ;
- environ 239 Ko de caractères d’attributs `style` ;
- 72 cartes sujets, 154 opportunités et 72 textes dupliqués dans `data-copy-text` (70 Ko) ;
- le JS de filtres/repli ne régénère pas le DOM : il modifie seulement `display` et les classes ;
- le même fichier compressé en gzip pèse environ 90 Ko.

La question est donc de distinguer le poids du fichier, le coût de création du DOM et la fluidité des filtres. Avoir des articles en `display: none` ne supprime ni leur poids ni leurs nœuds du DOM.

## Décisions

- Priorité : réduire le poids du fichier.
- Deux artefacts : l’email conserve son HTML statique ; le navigateur peut avoir sa propre archive autonome.
- Comparer les deux rendus avant toute migration ; ne pas supposer que JSON sera plus léger.

## Approche recommandée

Faire une comparaison sur le même contexte, puis ne retenir JSON que si le gain de poids est mesurable et les interactions inchangées.

### Variante statique optimisée

- Conserver le rendu Jinja pour l’email, sans JavaScript requis.
- Dans la variante navigateur, supprimer la duplication de `data-copy-text` en construisant le texte de copie à partir des données de la carte au clic.
- Remplacer les styles inline répétés par des classes CSS dans cette variante seulement ; ne pas dégrader le HTML inline destiné aux clients mail.
- Précalculer le texte de recherche une fois, puis uniquement modifier la visibilité et les classes lors des filtres. Aucun DOM ne doit être reconstruit.

### Variante JSON/JS autonome

- Produire un payload JSON à partir du contexte existant, avec les sujets normalisés et des références pour la une et les opportunités afin d’éviter de dupliquer leurs contenus.
- L’embarquer dans le HTML avec l’échappement JSON de Jinja (`tojson`), puis créer tout le DOM une seule fois au chargement avec du JS inline.
- Réutiliser la logique de filtres, de pli/dépli, d’ancres et de copie ; aucun appel réseau ni asset externe.
- Tester particulièrement les titres contenant `</script>`, des accents, des guillemets et des URL.

### Séparation email / navigateur

- Garder `digest.html.j2` et `RevuePresse.chemin_fichier` pour l’archive email existante.
- Ajouter une archive navigateur dérivée, par exemple `recap_<dates>_navigateur.html`, sans migration de base.
- Le preview `--output` montrera la variante navigateur ; l’archive email reste celle lue par `delivery/email.py`.

## Fichiers à examiner ou modifier

- `src/press_digest/report/templates/digest.html.j2` — référence email statique.
- `src/press_digest/report/templates/digest_navigateur.html.j2` — nouvelle variante autonome.
- `src/press_digest/report/context.py` — réutilisation de l’assemblage et payload JSON-safe.
- `src/press_digest/report/render.py` — rendu et chemin de l’archive navigateur.
- `src/press_digest/cli/render.py` — preview navigateur, sans changer le chemin email.
- `tests/test_report_filtres.py`, `tests/test_report_periode.py`, `tests/test_delivery.py` — régressions.
- `src/press_digest/delivery/email.py` — à garder inchangé.

## Réutilisation

- `contexte_periode()` et `_assemble()` fournit déjà les données structurées du rapport.
- `applyFilters()`, `setCard()` et les attributs `data-*` du gabarit.
- Les tests existants du rendu, des filtres et de l’envoi email.

## Steps

- [x] Mesurer une référence reproductible : octets, éléments DOM, styles inline et texte dupliqué.
- [x] Produire la variante statique optimisée et mesurer son gain.
- [x] Produire la variante JSON/JS avec le même contexte et mesurer son gain.
- [x] Comparer poids, création initiale du DOM et comportement des interactions.
- [x] Ne conserver que la variante qui apporte un gain mesurable, avec les deux artefacts séparés.

## Vérification

- Comparer taille et nombre de nœuds avant/après sur un récap représentatif.
- Vérifier filtres, recherche, pli/dépli, ancres, copie et impression.
- Vérifier qu’aucun asset externe n’est requis et que le JSON ne peut pas interrompre le script.
- Vérifier que l’HTML envoyé par email reste statique et lisible sans JS.
- Exécuter le harnais du projet.

## Résultat de la comparaison

Sur un contexte de 72 sujets et 154 opportunités : email 741 480 octets, statique optimisé 349 574,
JSON/JS 133 067. Après exécution, les trois versions ont les mêmes 72 sujets et 154 opportunités ;
les interactions sont validées. JSON/JS est retenu pour le navigateur, l’archive email statique reste
inchangée et lisible sans JavaScript.
