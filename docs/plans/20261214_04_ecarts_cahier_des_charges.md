# Validation du cahier des charges CNAFC — écarts de réponse et couverture des sources

## Context

`afc-profile/docs/CAHIER DES CHARGES veille IA (4).docx` = l'expression de besoin du client
(12 sections). Le couple moteur + profil `afc-profile` est notre réponse vivante. Ce plan valide le
cahier point par point et liste **ce qui est couvert, couvert à moitié, et non couvert**, avec la
preuve côté code, avant d'écrire la réponse au client.

Deux écarts sautent aux yeux et structurent le document : la **couverture des sources** (§3 — 12
sources qui produisent réellement, dont 8 sur les 47 items qu'il nomme) et les **rubriques imposées du §5 qui ne sont
pas rendues** (§5.1 « les 3 à 5 informations prioritaires », §5.8 « études et chiffres »,
§5.10 « veille des autres associations »).

État vérifié, pas supposé : requêtes en lecture seule sur `afc-profile/data/veille.db` et sondes
réseau des flux candidats (14/12).

## 1. Grille de couverture (§ par §)

| §CdC | Exigence | État | Preuve |
| --- | --- | --- | --- |
| 1 | Automatisé, sans recherche manuelle | ✅ | `run-daily`, cron README:267 |
| 1/9 | Ordinateur de bureau, interface simple | 🟡 | HTML statique autonome, pas d'interface web |
| 1/9 | Envoi automatique par email | 🟡 | code ✅, **`EMAIL_TO` commenté dans `.env`** → `run-daily --send` répond « ignoré » |
| 2 | 6 domaines | ✅ | `themes.yaml` = 6 codes, périmètres à élargir (§ 3 plus bas) |
| 3 | Sources nommées | 🔴 | 8 des 47 items nommés produisent, voir § 2 |
| 4.A | Lun–ven 7 h–8 h, lundi week-end, manuel à volonté | ✅ | cron 6 h 45, `fenetre_lundi_heures: 72` |
| 4.B | Ne jamais dater une vieille info comme neuve | 🟡 | collecte filtrée sur `date_publication` ✅ ; **`analyze` prend tous les `brut` sans fenêtre** (`pipeline.py:426`) → un rattrapage `collect --from` injecte du J-30 dans l'édition du jour |
| 4.B | Distinguer nouveau / nouveau développement / fond connu | 🟡 | 2 états + `articles_ignores_ids` ; le 3ᵉ état disparaît sans trace |
| 4.C | Regrouper les articles d'un même événement | 🟡 | groupement **par lot de 15** (`pipeline.py:477`) sans tri de similarité → le même événement réparti sur 2 lots donne 2 sujets |
| 5 | 3–5 infos prioritaires en tête | 🔴 | aucune section « à la une » : le gabarit n'a que les rubriques thématiques (`context.py:_assemble`, `digest.html.j2:176`) |
| 5 | Études : organisme, date, **population, méthodologie**, 3 chiffres, lien | 🔴 | `SujetOutput` n'a que `chiffres_cles` en texte libre (`schemas.py:19`) |
| 5.8 | Rubrique « études et chiffres » | 🔴 | `type_rubrique` est écrit en base et **jamais lu** par le rendu |
| 5.10 | Rubrique « veille des autres associations » | 🔴 | idem ; `label_veille_ecosysteme` est une clé de config morte (`config.py:28`) |
| 5.9 | Formats d'opportunité | 🟡 | ni « réaction à une actualité », ni « vidéo », ni Facebook/Instagram ; `note_interne_reseau` en plus |
| 5 | 5 à 10 min de lecture | 🔴 | aucun plafond ni mesure de volume |
| 6 | P1–P4 + justification | ✅ | `priorite`, `justification_priorite`, badges du gabarit |
| 7.1–7.4 | Rien inventer, date réelle, lien direct, source primaire | 🟡 | dates et liens viennent de la base ✅ ; **le LLM ne voit ni le média ni l'URL** (`pipeline.py:122`) → il ne peut pas privilégier la source primaire |
| 7.5 / 7.7 | Faits vs analyse ; signaler l'info non confirmée | 🔴 | aucun champ |
| 7.6 | Vérifier les chiffres à la source | 🔴 | l'appel LLM ne reçoit que **800 signes** d'extrait (`pipeline.py:123`) alors que `extrait_public` en contient 4 000 (`extractor.py:7`) |
| 7.8 / 7.10 | Pas de redite, pas de contournement de paywall | ✅ | mémoire 7 j, RSS/extraits publics seulement |
| 8 | Personnalisation AFC, pas de citation inventée | ✅ | `prompts/context.md`, lignes rouges |
| 9 | Historique, archives, classement thématique | ✅ | `<PROFILE_DIR>/data/revues-presse/`, `render --last` |
| 9 | Recherche multi-éditions, PDF/Word, export Excel, signet, analyse approfondie, générer un communiqué | 🔴 | non couverts (les 3 colonnes correspondantes ont été supprimées au plan `20261214_03`) |
| 10–11 | Comparatif A/B/C, budget, doc, maintenance, démo | 🟡 | hors code : à rédiger ; `AGENTS.md` + README = base de la doc |
| 12 | Critères de réussite | 🟡 | OK sauf « six domaines couverts » (rubriques vides) et « liens fonctionnels » (aucun contrôle) |

## 2. Sources : le vrai point dur

Situation mesurée sur `veille.db` (articles des 7 derniers jours) :

- **12 sources produisent** : INSEE 27, La Croix 48, Franceinfo 47, Le Monde 47, Aleteia 40, Figaro 23,
  Vie-Publique 12, UNAF 10, Sénat 6, DREES 6, Alliance VITA 4, Enseignement catholique 1.
  **8 d'entre elles sont nommées par le cahier** (INSEE, La Croix, Franceinfo, Le Monde, Figaro, UNAF,
  Sénat, DREES) ; Vie-Publique, Aleteia, Alliance VITA et l'Enseignement catholique sont des ajouts
  du profil, absents de la liste du client.
- **7 sources déclarées actives ne produisent rien** : Service-Public (flux 404), Assemblée nationale
  (le flux répond 200 mais sert un item « Aucun résultat ne correspond à votre recherche »),
  Les Échos (403 anti-bot), Famille chrétienne (404), et les 3 sources `search`
  (HCFEA, CNAF, INED) que le moteur ne parcourt pas (`rss.py:57` ne prend que `methode_collecte == "rss"`,
  `check-profile` le dit déjà).

Flux candidats du cahier, sondés le 14/12 avec les en-têtes du moteur (`DEFAULT_HEADERS`) :

| Source du CdC | Verdict sonde | Verdict |
| --- | --- | --- |
| L'Opinion | `index.rss` 250 entrées, 207 sur 7 j | **à ajouter** |
| L'Express | `/rss/lexpol.xml` 100 entrées, 100 sur 7 j | **à ajouter** (chemin hors nomenclature) |
| Le JDD | `/rss.xml` 50 entrées, 50 sur 7 j | **à ajouter** |
| Alternatives économiques | `/rss.xml` 10 sur 7 j | **à ajouter** |
| Café pédagogique | `/feed/` 10 sur 7 j | **à ajouter** |
| Institut Montaigne | `/rss.xml` 11 sur 7 j | **à ajouter** |
| Familles de France | `/rss.xml` 5 sur 7 j | **à ajouter** |
| CREDOC | `/feed/cmv` 40 entrées, 1 sur 7 j | **à ajouter** (peu de volume) |
| PEEP | `/feed/` 0 sur 7 j, dernier 02/12 | à ajouter (rythme mensuel) |
| Le Parisien | `feeds.leparisien.fr` 100 entrées, **0 datable** | 0 article collecté en l'état (`rss.py:84`) |
| Marianne, Libération, Le Point, Les Échos, Légifrance | 403 anti-bot | hors périmètre « pas de contournement » |
| Acteurs publics, SPF, ameli, CESE, Apprentis d'Auteuil, FCPE, OFCE, Localtis, La Vie, Le Pèlerin, Fondapol | aucun flux trouvé, ou hôte injoignable d'ici | à déclarer en `search`, pas en RSS |
| Fondation Jean-Jaurès | `/feed/` alive mais dernier item **sept. 2024** | flux mort, ne pas ajouter |
| Nouvel Obs, Figaro Magazine, APAF | pas de flux public | non collectables |

Volume : ~39 articles/jour aujourd'hui ; L'Opinion + L'Express + JDD seuls ≈ +50/jour, soit 6 lots LLM
de plus par édition. À assumer ou à filtrer (rubriques presse plutôt que flux général).

Relais écarté : `news.google.com/rss/search?q=site:hôte` répond 200 et collecterait Les Échos (98/7 j),
Libération (93), Le Point (98), Légifrance (40), SPF (4), ameli (6). Les liens rendus sont des URL
opaques `news.google.com/rss/articles/...` qui tombent sur un écran de consentement Google, avec des
titres parfois faux (« Explorer notre site – Page 604 ») : ça casse §7.3 « lien direct vers la
publication originale ». **Écarté par la décision « limite déclarée »**, gardé ici comme option chiffrable
si le client refuse le trou de couverture.

## 3. Écarts de rédaction du profil (coût faible, effets directs)

- `themes.yaml` sous-couvre le §2 : manquent « violences conjugales et intrafamiliales », « divorce,
  séparation, ruptures », « célibat / nouvelles formes de relations », « familles nombreuses et
  monoparentalité », « EVARS », « enseignement supérieur », « coût de l'éducation des enfants »,
  « santé publique et prévention », « recherche médicale », « évolution des habitudes de consommation »,
  « numérique et consommation », « inégalités entre ménages ».
- `prompts/editorial.md` dit « 4 à 7 lignes » là où le CdC §5 et `schemas.py:18` disent 5 à 10 :
  la consigne du profil contredit le contrat de sortie.
- `config.yaml` garde `top_prioritaires_max`, clé retirée du moteur au plan `20261214_03`.
- Formats d'opportunité : ajouter `reaction_a_actualite`, `video`, `post_facebook_instagram`.

## Décisions actées

| Question | Choix |
| --- | --- |
| Périmètre de cette passe | **Audit + correctifs moteur/profil.** La réponse rédigée au client (§ 10-11) est une passe suivante. |
| Rubriques §5.1 / 5.8 / 5.10 | **Câblées maintenant**, sur le mécanisme décrit en § 4 — sans colonne ni champ LLM de plus. |
| Presse anti-bot (Libération, Les Échos, Le Point, Marianne, Légifrance) | **Limite déclarée.** Aucun contournement, pas de relais Google News : les liens `news.google.com/rss/articles/…` violent §7.3. Ils sont listés comme hors périmètre dans la réponse. |
| Sources sans flux (SPF, ameli, CESE, Cour des comptes, Défenseur des droits, Acteurs publics, Localtis, La Vie, Le Pèlerin, Apprentis d'Auteuil, FCPE, OFCE, Fondapol, APAF, Nouvel Obs, Figaro Magazine) | Déclarées en `search` avec le motif de la sonde en commentaire, **comptées et nommées** comme non collectées. |
| Interface web, PDF/Word, Excel, recherche multi-éditions, signet, analyse approfondie, génération de communiqué | **Suite de projet**, hors MVP. |

## 4. Les trois rubriques manquantes : un seul mécanisme

`type_rubrique` (`actu` | `etude` | `veille_ecosysteme`) est déjà écrit par le LLM (`schemas.py:22`)
et rangé en base (`models.py:56`) : **le rendu ne le lit jamais**. C'est la clé du câble, il n'y a rien
d'autre à inventer.

**Une clé de tri dans `_assemble`** (`report/context.py:141`) : au lieu d'un seul `by_theme`, trois
corbeilles — `by_theme` (les `actu`, inchangé), `etudes`, `veille_ecosysteme`, libellées par
`label_veille_ecosysteme` (clé de config déjà là, `config.py:28`) et une clé
`edition.rubrique_etudes` à créer. Les deux dernières sections se placent après les six rubriques
thématiques, dans l'ordre du CdC : 8 puis 10.

**Une étude, une prise de position associative ne restent pas dans leur rubrique thématique** : sinon
elles y figurent deux fois, ce que §7 interdit. Elles gardent leur thématique en pastille dans leur
section. C'est le seul changement visible pour l'utilisateur, et il aligne le rapport sur le plan
du §5.

**« Les 3 à 5 informations prioritaires du jour » en tête** : sélection dérivée à l'affichage, P1 puis
P2, plafonnée par `edition.a_la_une_max` (3 à 5, défaut 4) — ni colonne, ni champ LLM. Le plan
`20261214_03` a eu raison de supprimer `est_prioritaire_jour` : la une est une règle de mise en page,
pas une décision du modèle. Chaque entrée = badge P, titre, média, date, une ligne, **ancre** vers la
fiche complète plus bas. Pas de résumé dupliqué : §7 veut une information une seule fois.

Coût réel : un `sorted` de plus dans `_assemble`, trois blocs dans `digest.html.j2`, une ligne dans
`digest_system.j2` (« classez les études en `etude`, les prises de position associatives en
`veille_ecosysteme` »), et un champ `methodologie` pour la fiche étude.

## Étapes

- [x] **S1.** `sources.yaml` : réparer Service-Public / Assemblée nationale / Les Échos / Famille
      chrétienne (flux 404, 403 ou leurre), ajouter les 9 flux validés en § 2, déclarer le reste en
      `search` avec le motif constaté. Référence : sortie de `check-profile --sonder-flux`.
- [x] **S2.** Volume : arbitrer L'Opinion + L'Express + JDD (~+50 articles/j contre 39 aujourd'hui),
      par flux de rubrique ou par plafonnement documenté.
- [x] **S3.** Les trois rubriques du § 4, avec le test de non-duplication.
- [x] **S4.** Contrats de sortie : `methodologie` (population, échantillon, période) + réserves sur
      une info non confirmée ; média et URL de l'article dans le prompt (`pipeline.py:122`) ;
      extraits portés de 800 à 4 000 signes, ou justification de rester à 800.
- [x] **S5.** Garde-fous §4.B / §7.8 : `analyze` ne prend que les articles de la fenêtre de l'édition ;
      lots triés pour que les articles d'un même média et d'un même sujet tombent ensemble.
- [x] **S6.** Profil : périmètres manquants dans `themes.yaml` (§ 3), formats d'opportunité,
      `editorial.md` aligné sur 5-10 lignes, clé `top_prioritaires_max` retirée.
- [x] **S7.** `.env` : `EMAIL_TO` décommenté, un `run-daily --send` de contrôle.

## Réutilisation

`type_rubrique` (`schemas.py:22`, `models.py:56`) — le tri des rubriques, déjà produit et stocké.
`label_veille_ecosysteme` (`config.py:28`) — libellé déjà déclaré pour cette rubrique.
`prio_badge` et `source_pills` (`digest.html.j2:137`) — les deux macros des fiches « à la une » et
études. `sources.categorie` (`context.py:125`) — le rapprochement écosystème déjà utilisé par la
barre de stats. `edition.fenetre_heures` (`config.py:14`) — la fenêtre à réutiliser comme filtre
d'analyse. `tests/conftest.py::in_memory_engine` — tests des nouvelles rubriques sans réseau.

## Fichiers

`afc-profile/sources.yaml` · `themes.yaml` · `config.yaml` · `prompts/editorial.md` ·
`report/context.py` · `report/templates/digest.html.j2` · `ai/schemas.py` · `ai/pipeline.py` ·
`ai/prompts/digest_system.j2` · `config.py` · `profiles/example_famille/*` (miroir) · `tests/` ·
`README.md` · `.env`

## Vérification

- `uv run pytest && uv run ruff check --fix . && uv run ruff format . && uv run ty check`
- `check-profile` sur `afc-profile` : « N sources dont M collectables », 0 source muette non expliquée.
- `collect` + `analyze` + `render --last 1` sur le profil réel → les 3 rubriques apparaissent, une
  étude affiche sa méthodologie, aucun sujet P1 hors fenêtre.
- Le volume d'articles analysés reste sous le seuil choisi.

## Limites (à assumer dans la réponse)

- Presse à anti-bot : 4 titres du §3B (Libération, Le Point, Les Échos, Marianne) et Légifrance (§3A)
  restent non collectables sans contournement ; une quinzaine d'autres items nommés n'ont aucun flux
  public trouvé d'ici.
- Le Parisien a un flux mais **sans date sur ses 100 entrées** : le moteur écarte une entrée sans
  `published_parsed` (`rss.py:84`), la source resterait muette.
- Interface web, PDF/Word, export Excel, recherche multi-éditions, signet, analyse approfondie,
  génération de communiqué : hors du moteur, suite de projet.
- §7.6 « vérifier les chiffres à la source » : le moteur cite, il ne vérifie pas. Relecture humaine.
