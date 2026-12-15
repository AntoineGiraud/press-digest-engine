# Améliorations rendu / analyse / collecte — revue après le plan `20261214_04`

## Contexte

Relecture des trois axes (`report/`, `ai/pipeline.py`, `collectors/`) contre le cahier des charges
`afc-profile/docs/CAHIER DES CHARGES veille IA (4).docx`, avec preuve plutôt que supposition :
lecture du code, requêtes en lecture seule sur le profil réel `afc-profile/data/veille.db`, et
re-sonde réseau des 26 sources encore muettes (15/12, en-têtes du moteur).

Ce que la revue fait ressortir : le plan précédent a câblé les trois rubriques du § 5, mais **elles
n'ont jamais tourné sur une passe réelle** (dernière analyse : 14/12 16 h, code livré le 15/12 9 h —
`methodologie` et `reserves` sont `NULL` sur 92 sujets sur 92). Et sur la dernière édition publiée,
leur effet est inverse de l'objectif : **4 sujets sur 33 restent dans les six rubriques du § 2**.

## 1. Mesures sur la base réelle (15/12)

| Mesure | Valeur | Ce que ça dit |
| --- | --- | --- |
| articles `brut` en attente | **493** dont 225 de 3-7 j et 59 de +7 j | stock qui va entrer dans l'édition du jour au prochain `analyze` seul |
| édition du 14/12 (revue 4) | 33 sujets : **4 `actu`**, 6 `etude`, **23 `veille_ecosysteme`** | 5 des 6 rubriques du § 2 s'affichent « Aucune actualité nouvelle retenue » |
| sujets `veille_ecosysteme` dont le 1ᵉʳ article vient d'un média de presse | **38 sur 53** | rubrique § 5.10 polluée par la reprise de presse, pas par les prises de position associatives |
| temps de lecture, **par profondeur** (200 mots/min) | voir le tableau ci-dessous | la cible § 5 (5-10 min) est déjà tenue à la profondeur « essentiel » ; seule la profondeur exhaustive déborde |
| liens `revue_sujets` marqués `nouveau_developpement` | **81 sur 112** | le signal « nouveau développement » du § 4.B ne distingue plus rien |
| sujets d'une édition réécrits **après** sa publication | **42/42** (revue 3), 18/33 (revue 4) | `render --revue-id` recompose avec le texte du jour : l'archive n'est plus fidèle |
| `methodologie` / `reserves` renseignés | **0 / 92** | contrats de sortie livrés mais jamais exercés |
| opportunités produites | **60 sur 37 sujets** | la consigne du profil (« 1 à 3 par édition ») n'est pas tenue |
| `sujets.priorite` | 14 P1 / 27 P2 / 30 P3 / 21 P4 | la une retient P1+P2, le reste est détaillé au même niveau visuel |

### Le volume se mesure par profondeur de lecture, pas en additionnant tout

Le document offre déjà trois gestes au lecteur pressé : les filtres P1/P2, le recentrage sur une seule
rubrique, et la vue compacte (titres seuls, détail rouvrable à la demande). Mesure sur le profil réel
(`render` par journée, `render --last 7`), titres + résumés uniquement — les pastilles de sources
resteront repliées :

| Rendu | cartes | tout déplier | **essentiel** : P1-P2 dépliés, P3-P4 en titres | stratégie : P1 déplié, reste en titres | titres seuls |
| --- | --- | --- | --- | --- | --- |
| journée 12/12 | 32 | 12,3 min | **8,1 min** | 5,3 min | 1,9 min |
| journée 13/12 | 42 | 17,0 min | **9,9 min** | 4,2 min | 2,8 min |
| journée 14/12 | 33 | 13,7 min | **9,3 min** | 5,6 min | 2,3 min |
| `render --last 7` | 92 | 36,4 min | **21,4 min** | 11,3 min | 6,1 min |

Et sur ce récap de 7 jours, **rubrique par rubrique** (le geste « je ne regarde que l'éducation ») :
Économie 5,9 · Éducation 4,2 · Santé 3,7 · Conjugalité 3,1 · Politique familiale 2,5 · Consommation
2,1 · Études 5,0 · **Veille associative 11,5 min** (53 cartes : la rubrique déborde parce qu'A4 l'a
polluée).

Verdict, qui remplace mon premier diagnostic : **il n'y a pas de surproduction éditoriale**. À la
profondeur que le lecteur choisit en pratique, l'édition quotidienne est déjà dans les 5-10 min du
§ 5, et chaque rubrique d'un récap de semaine se lit en moins de 6 min sauf une. Restent trois vrais
écarts : le document ne dit pas ce que coûte chaque profondeur, la rubrique § 5.10 déborde seule (A4),
et **l'email ignore ces trois gestes** — `send_revue_email` envoie `contenu_html`, donc la profondeur
exhaustive, alors que le § 9 demande une « synthèse ».

## 2. Écarts par axe

### 2.1 Analyser (`ai/pipeline.py`)

- **A1 — `analyze` seul ressasse un mois de vieux articles dans l'édition du jour.** Le garde-fou § 4.B
  du plan précédent n'est posé que quand une fenêtre est passée : `run-daily` la passe, la CLI
  `analyze` ne la connaît pas (`window_start=None` → aucun filtre dans `run_analysis`). Avec 284
  articles `brut` de plus de 3 jours en base, le prochain `press-digest analyze` les écrit dans
  l'édition de demain. Le plus gros écart restant, et le seul qui casse § 4.B (« ne jamais présenter
  un article ancien comme une actualité du jour »).
- **A2 — un sujet suivi fige sa tête.** `_upsert_sujet`, dans la branche « sujet existant », ne met à
  jour que `resume` et `last_updated_at` : `titre_synthese`, `priorite`, `chiffres_cles`, `impact_cible`,
  `type_rubrique`, `methodologie`, `reserves` restent ceux du premier jour. Un développement qui passe
  un sujet de P3 à P1 garde son P3 et son titre d'origine — et une étude dont la méthodologie n'était
  pas encore publiée ne peut plus la recevoir.
- **A3 — `sujet_existant_id` n'est pas validé.** `session.get(Sujet, id)` accepte n'importe quel id :
  un identifiant inventé par le modèle réécrit le résumé d'un sujet sans rapport. Il faut borner la
  référence aux ids réellement donnés dans le bloc historique.
- **A4 — la rubrique « veille des autres associations » avale la presse.** Le modèle ne voit pas la
  `categorie` de la source de chaque article (absente du prompt), donc il classe en `veille_ecosysteme`
  toute reprise d'un communiqué. 38 des 53 sujets tagués reposent d'abord sur un média de presse.
  Le § 5.10 parle des prises de position de l'UNAF, Familles de France & co.
- **A5 — les profondeurs de lecture ne sont ni annoncées, ni réglées, ni appliquées à l'email.** Le tri
  existe déjà (filtres de priorité, de rubrique, vue compacte) et il tient la cible du § 5 ; manquent le
  chiffrage affiché (« Essentiel ≈ 9 min »), une profondeur par défaut assumée, et un rendu email qui ne
  soit pas nécessairement exhaustif.
- **A6 — les opportunités s'accumulent.** Elles sont ajoutées à chaque passe sans plafond ni écrasement :
  un récap de 7 jours empile les recommandations du même sujet (jusqu'à 5 pour un seul).

### 2.2 Collecter (`collectors/`)

- **C1 — la collecte est muette sur les sources.** `added` / `skipped` sont globaux : rien ne dit
  quelles sources n'ont rien donné dans la passe. C'est exactement l'information qui manque pour
  l'écran de santé demandé.
- **C2 — `failed_sources` ne rend qu'un nom**, sans statut HTTP ni motif : impossible de distinguer un
  404 d'un anti-bot 503 sans relancer une sonde.
- **C3 — la sonde déclare collectable un flux sans date.** `_valider_flux` accepte un flux dès qu'il a
  une entrée ; `collect` écarte une entrée sans `published_parsed` (`rss.py:84`). Le Parisien est
  déclaré à juste titre non collectable, mais la sonde dirait le contraire (`nb_entrees=100`,
  `dernier_item=None`). La sonde ne compte pas les entrées datables.
- **C4 — la sonde ne teste que l'hôte déclaré**, séquentiellement, 8 candidats, 10 s de timeout :
  26 sources × 8 = deux minutes de CLI, et rien ne fait essayer `rss.<hote>` — or c'est là que
  Libération publie son flux (page d'accueil en 403 anti-bot).
- **C5 — des amorces de `sources.yaml` ne résolvent plus** (DNS inconnu) : `apaf.asso.fr`,
  `localtis.info`, `courdescomptes.fr`. La sonde s'épuise sur des hôtes fantômes et le motif rendu
  (« hôte injoignable d'ici ») est faux : c'est le nom qui est mort, pas le réseau.
- **C6 — le contexte de rendu charge toute la table `raw_articles`, extraits compris** (~4 000 signes
  par ligne) pour compter et grouper. Anodin à 860 articles, coûteux à 20 000.

### 2.3 Sources : re-sonde du 15/12

| Verdict | Source | Preuve |
| --- | --- | --- |
| **flux retrouvé** | Libération (§ 3B) | `https://rss.liberation.fr/rss/latest/` — 50 entrées, 50 sur 7 j, entrées datées, liens directs sur l'article. La page article répond 403 : l'extrait reste celui du résumé RSS |
| **flux retrouvé** | Commission européenne (§ 3A) | `https://ec.europa.eu/commission/presscorner/api/rss?language=fr` — 10 entrées, 10 sur 7 j |
| **hostname mort → flux retrouvé** | Associations familiales protestantes (§ 3C) | `federation-afp.fr` (pas `apaf.asso.fr`) — `/feed/` annoncé en `<link rel=alternate>`, 10 entrées, 3 sur 7 j |
| hostname mort → page vivante sans flux | Localtis (§ 3B) | la source a déménagé sur `banquedesterritoires.fr/edition-localtis`, aucun flux annoncé |
| **faux positif de la sonde** | Le Parisien (§ 3B) | 100 entrées, **0 entrée datable** → rien à collecter |
| anti-bot confirmé (403/503 sur tous les candidats) | Les Échos, Le Point, Marianne, Libération (hôte principal), Légifrance, gouvernement.fr, OCDE, INED, Santé publique France, Parlement européen | même verdict que le 14/12 |
| sans flux annoncé (page 200) | Service-Public (`.gouv.fr`), CNAF, HCFEA (soft-404 partout), CNAM/ameli, CESE, Famille chrétienne, Nouvel Obs, La Vie, Acteurs publics, FCPE, Apprentis d'Auteuil, Fondapol, OFCE, Fondation Jean-Jaurès | rien à basculer en `rss` |
| réseau bloqué depuis ici (IP jointoyable, TCP non) | Cour des comptes (`ccomptes.fr`), Défenseur des droits | à redéclarer une fois depuis le réseau client, pas à écrire comme « sans flux » |

### 2.4 Rendu & UX (`report/`)

- **R1 — l'archive n'est pas fidèle, et la README dit l'inverse.** `render_revue_html` recalcule le
  HTML depuis les `Sujet` vivants **et écrase `revues_presse.contenu_html`** : rejouer l'édition du
  lundi après trois passes d'analyse produit un document qui n'est plus celui envoyé. La ligne
  « `--revue-id` reste le seul mode fidèle à une édition telle qu'envoyée » est fausse (42/42 sujets
  de la revue 3 ont été réécrits après sa publication). L'artefact fidèle, c'est le HTML stocké.
- **R2 — un récap ne dit pas ce qui est déjà vu, et une édition dit mal ce qui est neuf.**
  `contexte_periode` passe `statut_par_sujet={}` : la pastille « Suivi » disparaît dès qu'on sort du mode
  édition. En mode édition, le badge repose sur `statut_nouveaute` **affirmé par le modèle** (81 liens sur
  112 en `nouveau_developpement` : le signal ne distingue plus rien). La base, elle, sait : 18 sujets sont
  déjà passés dans plusieurs éditions, et l'édition du 14/12 se décompose réellement en 22 `Nouveau`,
  5 `Suite (hier)`, 6 `Rebond -2j`. C'est le § 4.B (nouveau / nouveau développement / fond connu) remis à
  l'endroit, et l'idée d'UX la plus rentable : voir une seule journée en sachant ce qu'on a déjà lue (S7).
- **R3 — les profondeurs de lecture ne se voient pas.** Le lecteur ne sait pas ce que coûte « tout »
  ni ce que gagne « titres seuls », et le document ne propose pas de réglage par défaut : la première
  contrainte de longueur du § 5 est pourtant la sienne. Voir la mesure en § 1.
- **R4 — un récap de 7 jours n'a aucun repère de jour** : les dates ne sont que dans les pastilles de
  sources, dépliées une par une.
- **R5 — l'état des filtres ne se partage pas** : priorité, rubrique et recherche vivent en mémoire JS,
  perdus au rechargement, non collables dans un mail. Pas de raccourci clavier.
- **R6 — la section opportunités n'est pas bornée** (60 cartes produites sur 4 éditions).
- **R7 — le récap raisonne en date de collecte, pas en date de parution.** `contexte_periode` et
  `_articles_par_sujet` filtrent sur `date_collecte` alors que la collecte, elle, filtre sur
  `date_publication`. Après un rattrapage les deux axes divergent fort : dans la base du profil, **des
  articles publiés il y a 7 à 16 jours ont été collectés aujourd'hui** (54 à J-11, 31 à J-8, 13 à J-16),
  et le récap du jour les revendique. Sur les deux derniers jours : 53 sujets par date de parution contre
  63 par date de collecte. Le § 4.B se joue sur la date de parution, et tout ce qu'il faut est **déjà en
  base** (`raw_articles.sujet_id`, `date_publication`) : changer d'axe ne coûte **aucun appel au modèle**.
  Un sujet sur cinq porte des articles de deux jours de parution différents : il apparaît alors sur
  chaque jour concerné, et c'est S7 qui le dit (`Rebond -2j`) au lieu de le faire passer pour un doublon.
- **R8 — un jour non analysé ressemble à un jour vide.** Rien ne distingue « rien n'a été publié ce
  jour-là » de « les articles de ce jour-là dorment en `brut` ». La base sait : 73 articles publiés le
  14/12, 49 le 13/12, 55 le 11/12 ne sont pas encore passés par l'IA.

## 3. Décisions à trancher

| Question | Choix proposé | Alternative |
| --- | --- | --- |
| Axe d'un récap | **Date de parution par défaut** (`render --sur publication`, avec `--sur collecte` pour « ce que la passe a vu ») : cartes, articles listés et compteurs suivent le même axe, et le document annonce aussi les articles du jour non encore analysés. Aucun appel LLM. | Garder la date de collecte par défaut et laisser la parution en option, comme aujourd'hui |
| Volume (§ 5 : 5-10 min) | **Rien à couper** : la profondeur « essentiel » est déjà à 8-10 min par jour. L'afficher, la régler par défaut, et rendre l'email sur cette profondeur. | Passe de filtrage (screening) avant la synthèse : ~100 titres datés par appel bon marché, synthèse sur les survivants. **Écartée par la mesure ci-dessus** : elle ne gagnerait rien de lisible, pour un appel de plus et un risque de faux négatifs. |
| Profondeur par défaut du document | **Essentiel** (P1-P2 dépliés, P3-P4 en titres) : celle qui tient la cible, et « tout déplier » reste à un clic | Garder tout déplié et annoncer seulement les trois profondeurs |
| Nouveaux flux (Libération + Commission ≈ +60 articles/j, ~+4 lots) | **Les activer**, le plafond du profil (`--max-articles 120`) est déjà là, et Libération est une attente nominale du § 3B | N'activer que la Commission (10 entrées/j) et tenir Libération en attente |
| Écran de santé des sources | **Commande dédiée `sources-sante`**, faits en base par défaut, sonde réseau en option `--sonder` ; HTML à côté des archives | Un simple tableau CLI, sans HTML |
| Table de sondes persistée | **Non** : les faits de collecte suffisent, la sonde reste à la demande | Une table `source_sondes` pour un état historique sans réseau |

## 4. Étapes

- [ ] **S1 · fenêtre par défaut sur `analyze` (P0, § 4.B).** La CLI `analyze` applique la fenêtre de
      l'édition (`Periode.fenetre_edition`) comme `run-daily`, avec `--sans-fenetre` pour l'ouverture
      explicite et `--date JJJJ-MM-JJ` pour réanalyser une journée passée. Sans ces options, le stock
      ancien est **compté et nommé**, pas analysé.
- [ ] **S2 · sujet suivi = sujet réécrit (P0).** `_upsert_sujet` met à jour titre, priorité,
      justification, chiffres, impact, rubrique, méthodologie, réserves sur la branche existante ; la
      référence `sujet_existant_id` est validée contre les ids du bloc historique (un id hors liste est
      ignoré et le sujet est créé). Test : un P3 qui devient P1 remonte dans la une.
- [ ] **S3 · rubrique § 5.10 tenue par la catégorie de source (P0).** Chaque article du prompt porte sa
      famille (`institution` / `presse` / `ecosysteme`), règle 4 reformulée (« une reprise de presse
      d'un communiqué reste une `actu` »), et garde-fou déterministe à la persistance : un sujet dont
      aucun article ne vient d'une source `ecosysteme` ne peut pas être `veille_ecosysteme`. Contrôle
      attendu sur le profil réel : la revue du lundi ne remonte plus à 4 sujets en rubriques.
- [ ] **S4 · sonde honnête et rapide (P1).** Compter les entrées **datables** et ne déclarer
      `collectable` que si au moins une entrée est datée (Le Parisien bascule en non collectable) ;
      ajouter les devinettes `rss.<hote>` / `feeds.<hote>` et `/flux` ; paralléliser les candidats ;
      distinguer « DNS inconnu », « TCP bloqué », « anti-bot » et « sans flux annoncé ».
- [ ] **S5 · `sources-sante` (P1).** Par source : méthode, actif, articles 1 j / 7 j / 30 j, date du
      dernier article, répartition des statuts, verdict (`collecte` / `muet depuis N j` / `flux en
      erreur` / `non collectable — motif` / `orphelin`). `collect` remonte désormais ses compteurs **par
      source** et le motif HTTP de chaque échec. `--sonder` relance la sonde en parallèle, `--html` écrit
      un bilan dans `<PROFILE_DIR>/data/` avec le style du rapport.
- [ ] **S6 · archive fidèle (P1).** `render --revue-id N` sert le `contenu_html` stocké (vrai rejeu,
      rien d'écrit) ; `--re-rendre` recalcule et n'écrase l'archive que sur demande. README corrigée.
- [ ] **S7 · `Nouveau` / `Rebond -Nj` (P1, § 4.B + UX).** La base sait déjà le dire : `revue_sujets` ×
      `revues_presse.date_edition` donne la dernière édition **antérieure à la période rendue** qui a porté
      le sujet. Règle de label, déterministe, sans appeler le modèle :
      - aucune édition antérieure → **`Nouveau`** (badge vert, affiché — pas d'absence de badge) ;
      - déjà paru à J-1 → **`Suite (hier)`** ; à J-2 à J-7 → **`Rebond -Nj`** ; au-delà → **`Repris le
        12 déc.`** (la date fait mieux sentir l'écart que le nombre de jours)
      - une 3ᵉ apparition et plus ajoute « · 3ᵉ passage ».
      Mesuré sur l'édition du 14/12 (33 sujets) : **22 `Nouveau`, 5 `Suite (hier)`, 6 `Rebond -2j`** —
      contre 81 liens `nouveau_developpement` sur 112 affirmés par le modèle : **le fait de base premier,
      l'affirmation du modèle redescend à une nuance** (« le développement est nouveau dans son fond, pas
      seulement dans sa reprise »). Avec : puce d'en-tête « 22 nouveautés · 11 rebonds », chip
      « Nouveautés seules » (qui devient le geste du lundi matin), et en CLI, sur une journée sans
      nouveauté, le dire au lieu de sortir un récap qui ressemble à une première.
- [ ] **S8 · profondeurs de lecture chiffrées (P1, § 5 et § 9).** Un calcul de mots sur les résumés et
      les titres déjà assemblés, et trois (quatre) profondeurs annoncées là où le lecteur choisit : « Tout
      ≈ 14 min · Essentiel ≈ 9 min · Stratégie ≈ 6 min · Titres ≈ 2 min », la profondeur active affichée
      en puce. **Essentiel devient le réglage initial** (P3-P4 repliés, la vue compacte existante devient un
      préréglage parmi d'autres) ; le compteur de la barre de filtres dit « 12 cartes · 4 min » quand on
      filtre P2 + Éducation. Rendu email sur la profondeur essentiel (`--profondeur email=essentiel`),
      avec un `--profondeur tout` pour celui qui veut la version intégrale dans sa boîte. Opportunités
      plafonnées à l'assemblage (ordre d'urgence) et dédupliquées par sujet.
- [ ] **S9 · profil (P1).** Activer Libération et Commission européenne, corriger AFP →
      `federation-afp.fr/feed/` et Localtis → `banquedesterritoires.fr/edition-localtis`, réécrire les
      commentaires de `sources.yaml` avec le verdict du 15/12 (et le profil d'exemple en miroir).
- [ ] **S10 · récap à date de parution (P1, § 4.B).** `render` et `periode_summary` acceptent
      `--sur publication` (défaut) ou `--sur collecte` : un paramètre de sélection dans `contexte_periode`
      et `_articles_par_sujet`, le `Periode` reste le même. Le rapport d'une journée dit en plus
      « N article(s) publié(s) ce jour-là pas encore analysés » (R8), et la CLI refuse d'appeler « vide »
      une journée simplement pas encore analysée. Un récap ainsi daté se recompose à volonté sans LLM.
- [ ] **S11 · petit débit.** Le contexte de rendu ne charge plus les extraits (`defer`), l'état des
      filtres se loge dans le hash de l'URL (`#prio=1&theme=…`, partageable et retrouvé au rechargement),
      `/` pour la recherche, `Échap` pour tout réafficher.

## Réutilisation

`Periode.fenetre_edition` (`period.py`) — la fenêtre à appliquer par défaut à `analyze`.
`Periode` (`period.py`) — les bornes restent les mêmes, seul le champ filtré change (collecte → parution).
`RawArticle.sujet_id` et `RawArticle.date_publication` — tout ce qu'il faut pour recomposer un récap par
date de parution sans rappeler le LLM.
`sources.categorie` — déjà en base et déjà lu par la barre de stats (`context.py`), seulement absent du prompt.
`revue_sujets` × `revues_presse.date_edition` — tout ce qu'il faut pour le déjà-vu, sans colonne nouvelle.
`probe_feed` / `FeedProbe` (`feed_probe.py`) — la sonde à corriger et à paralléliser, pas à réécrire.
`CollectionReport` — l'endroit où loger les compteurs par source et les motifs d'échec.
`sujet_card`, `prio_badge`, la vue compacte et `applyFilters()` (`digest.html.j2`) — la pastille, la chip et le pli par défaut.
`tests/conftest.py::in_memory_engine`, `tests/test_pipeline_window.py` — la fenêtre par défaut et le sujet réécrit.

## Fichiers

`ai/pipeline.py` · `ai/prompts/digest_system.j2` · `cli.py` · `collectors/rss.py` ·
`collectors/feed_probe.py` · `report/context.py` · `report/render.py` ·
`report/templates/digest.html.j2` · `report/summary.py` · `profiles/example_famille/*` ·
`afc-profile/sources.yaml` · `tests/` · `README.md`

## Vérification

- `uv run pytest && uv run ruff check --fix . && uv run ruff format . && uv run ty check`
- `check-profile --sonder-flux` sur `afc-profile` : Libération, Commission européenne et AFP
  ressortent `FLUX` ; Le Parisien et les anti-bot ressortent non collectables **avec leur motif** ;
  la sonde complète rend la main en moins de 30 s.
- Passe réelle sur le profil : `collect` → `analyze` → `render --date <jour>` → les six rubriques du
  § 2 portent les sujets, la rubrique associative ne contient plus que de l'`ecosysteme`,
  `methodologie` est renseigné sur au moins une étude, l'en-tête annonce les profondeurs de lecture et
  leurs minutes (contrôle : une journée de 33 cartes doit dire « Essentiel ≈ 9 min »).
- `analyze` seul sur le stock de 284 articles de +3 j : **0 article ancien dans l'édition du jour**,
  et le stock restant est annoncé avec son âge.
- `render --revue-id 3` avant/après : `contenu_html` byte pour byte inchangé.
- Badge de nouveauté : sur `render --date 2026-12-14`, 22 cartes `Nouveau`, 5 `Suite (hier)`,
  6 `Rebond -2j` ; sur la première édition de la base, tout est `Nouveau` et rien d'autre.
- Récap à date de parution sur le stock rattrapé : `render --date 2026-12-11` sorti **sans un appel au
  modèle** tant que le 11/12 a été analysé, et qui ne contient aucun article publié avant ce jour-là.
  Sur une journée collectée mais pas encore analysée : la CLI le dit, au lieu d'un « 0 sujet retenu ».
- `sources-sante` : les 21 sources RSS actives classées, celles sans article depuis le seuil demandé
  nommées, les autres expliquées par leur motif de sonde.

## Limites

- Les minutes annoncées sont une estimation sur les titres et les résumés à 200 mots/min, hors pastilles
  de sources : un repère éditorial, pas une mesure d'audience.
- Libération ne fournira que son résumé RSS : la page article est derrière un anti-bot et le moteur ne
  force pas un anti-bot, par construction.
- Cour des comptes et Défenseur des droits sont joints depuis leur IP mais pas depuis ce réseau :
  leur verdict doit être redemandé depuis le réseau du client avant d'être écrit comme « sans flux ».
- Le § 5 « 5 à 10 minutes » se lit par édition quotidienne, pas par récap de semaine : `--last 7` reste à
  ~21 min en profondeur essentiel. C'est le geste « une seule rubrique » (2 à 6 min) qui ramène sous la
  cible, sauf sur la rubrique associative tant que S3 n'est pas passé.
- Interface web, PDF/Word, export Excel, recherche multi-éditions, signet, génération de communiqué :
  toujours hors du moteur (décision du plan `20261214_04`).
