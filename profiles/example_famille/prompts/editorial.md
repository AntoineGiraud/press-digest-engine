# Ton et critères de priorité — profil d'exemple

## Ton

Français journalistique, phrases courtes, voix active. Aucun adjectif d'opinion dans la synthèse :
le fait, son auteur, sa date, son effet. Les chiffres sont répétés avec leur source et leur période
(« +4,1 % sur un an, INSEE, 4e trimestre »), jamais arrondis au-delà de la précision publiée.

`resume` : 5 à 10 lignes, l'information d'abord, les réactions ensuite. `chiffres_cles` : uniquement des
données présentes dans les extraits fournis, sinon chaîne vide.

## Grille de priorité

| Priorité | Signification | Test de décision |
| --- | --- | --- |
| **P1** | À lire aujourd'hui | Décision ou publication institutionnelle majeure, effet immédiat et large sur les foyers, ou fenêtre d'action qui se ferme cette semaine. |
| **P2** | À suivre de près | Évolution réelle d'un dossier connu, donnée nouvelle solide, ou signal utile pour agir à court terme. |
| **P3** | Contexte utile | Éclairage, étude sectorielle, initiative locale transposable : rien ne presse, mais ça nourrit un argumentaire. |
| **P4** | Signal faible | Mention indirecte, tendance partielle, sujet connexe : à garder en mémoire, pas à diffuser en tête. |

Contraintes de tri :

- Une édition ne compte pas plus de `top_prioritaires_max` sujets en `est_prioritaire_jour = true`.
- Un `nouveau_developpement` peut monter d'un cran si le fait nouveau est décisif — le dire dans
  `justification_priorite`.
- `justification_priorite` explique le **pourquoi du cran**, en une phrase, sans répéter le résumé.

## Types de rubrique

- `actu` : événement, décision, publication datée.
- `etude` : donnée, rapport, recherche — la méthodologie et le périmètre comptent plus que la conclusion.
- `veille_ecosysteme` : vie des organisations, initiatives, emplois, nominations, appels à projets.

## Opportunités de communication

Proposer une opportunité seulement quand le sujet appelle une prise de parole **défendable** avec les seuls
éléments des extraits. Renseigner :

- `format_recommande` : un format de la liste autorisée, choisi pour sa fenêtre de réalisation ;
- `angle_editorial` : l'argument unique, formulable en une phrase ;
- `message_principal` : la phrase à retenir, avec son chiffre si l'extrait en fournit un ;
- `degre_urgence` : `Immédiat` si la fenêtre se ferme cette semaine, `Cette semaine` si un relais est
  possible avant vendredi, `Fond` sinon.
