# Sources muettes retrouvées en RSS + fin des lots IA abandonnés en silence

> Le titre initial annonçait un collecteur `search` : le sondage a envoyé ce chantier en roadmap.
> Ce qui reste : récupérer 3 flux RSS gratuits mal déclarés, et rendre la passe IA honnête.

## Context

Deux trous identifiés lors de la prise de connaissance (`20261213_01_prise_de_connaissance_repo.md`),
tous deux du même type : **le moteur ne dit pas quand il ne fait pas le travail.**

### 1. Sept sources ne produisent rien

`afc-profile/sources.yaml` déclare 19 sources : 12 en `rss`, **7 en `search`**. Le collecteur filtre
`Source.methode_collecte == "rss"` (`collectors/rss.py:60`) — les 7 autres sont donc jamais touchées,
et aucune ligne de code ne sait ce qu'on est censé faire d'elles.

Convention déjà présente dans les profils : pour ces sources, `url_flux` n'est pas une URL mais **une
requête Google `site:`** :

| Source | `url_flux` (requête) | Catégorie |
| --- | --- | --- |
| DREES | `site:drees.solidarites-sante.gouv.fr/publications` | institution |
| HCFEA | `site:hcfea.fr` | institution |
| CNAF / Caf.fr | `site:caf.fr/professionnels/etudes-et-international` | institution |
| UNAF | `site:unaf.fr/actualites` | ecosysteme |
| INED | `site:ined.fr/fr/publications` | ecosysteme |
| Secl. gén. Enseignement catholique | `site:enseignement-catholique.fr` | ecosysteme |
| Alliance VITA | `site:alliancevita.org` | ecosysteme |

Profil d'exemple : 2 sources sur 5 dans le même cas.

#### Vérification faite le 14/12 : le payant n'est pas la bonne réponse par défaut

En sondant les 7 sites (GET publics, avec l'`User-Agent` réel du moteur, celui de `DEFAULT_HEADERS`) :

| Source | Résultat de la sonde | Verdict |
| --- | --- | --- |
| DREES | **`https://drees.solidarites-sante.gouv.fr/rss.xml`** — `application/rss+xml`, 10 `<item>`, dernier `pubDate` 11/12 12:15 | **flux RSS existant**, le profil est faux |
| Enseignement catholique | **`/feed`** — `application/rss+xml`, 5 items, dernier 09/12 | **flux RSS existant** |
| Alliance VITA | **`/feed/`** — `application/rss+xml`, 24 items, dernier 10/12 | **flux RSS existant** |
| HCFEA | `/feed` et `/sitemap.xml` renvoient la page 404 HTML du site (même contenu, 42 880 o) | aucun point d'entrée machine |
| UNAF | `/rss.xml` 404, `/actualites` sans lien de flux ; `sitemap.xml` = 7 `<loc>` (index, sans dates d'articles) | rien d'exploitable durablement |
| INED | **503 sur toutes les pages** (anti-bot), sitemap compris | crawl direct bloqué |
| CNAF / caf.fr | **`Radware Bot Manager Block`** sur `/professionnels/...` | crawl direct bloqué |

**Donc : 3 sources sur 7 se collectent gratuitement en RSS** — il n'y a jamais eu de raison de payer
une API pour elles, c'est le profil qui les classe mal (`url_flux` = requête `site:` et non l'URL du
flux). Les 4 restantes n'ont **aucun flux ouvert** : deux sont derrière un anti-bot qui rejette aussi
bien notre UA que celle d'un navigateur, ce qui ferme la porte du crawl direct (et l'AGENTS.md interdit
de forcer un paywall/anti-bot : seuls flux RSS, APIs publiques et extraits publics).

Pour ces 4-là, les seules issues conformes sont l'index d'un moteur de recherche (clé d'API) ou la
curation manuelle. À noter sur le coût, si un jour on le décide : le plan gratuit Tavily est à
**1 000 crédits/mois sans carte bancaire** — 4 requêtes/jour ≈ 120 crédits/mois, donc largement
sous le seuil gratuit. Ce n'est pas une dépense, c'est une dépendance et une clé de plus.

### 2. Des articles disparaissent sans que l'édition le dise

Preuve sur la base réelle, après le `run-daily` du 13/12 qui a **réussi** (Revue n°3, 70 sujets) :

```
statuts : 122 filtre · 173 ignore · 3 brut   ← 3 articles jamais analysés
brut 132 (source 10) · brut 142, 143 (source 11)
```

Ces 3-là ont été envoyés au LLM, qui n'en a parlé **ni dans `sujets[].raw_article_ids`, ni dans
`articles_ignores_ids`**. `run_analysis` ne classe que ce que le modèle cite
(`ai/pipeline.py:204-292`) : le reste garde `statut_traitement = "brut"` et repart donc dans le
**lot suivant, à chaque exécution, indéfiniment** —tokens payés plusieurs fois pour un résultat nul.

Trois autres vecteurs du même problème dans la boucle (`ai/pipeline.py:243-262`) :

- **Aucune reprise d'erreur** : `_call_llm` n'a ni `try` ni retry (le client OpenAI en fait 2 en
  interne sur 429/5xx, c'est tout). Une exception = **la boucle `for` s'arrête**, tous les lots
  restants ne sont jamais joués.
- **Un seul article toxique casse 15 articles** : `beta.chat.completions.parse` lève
  `ValidationError` / `LengthFinishReasonError` sur toute la réponse ; le lot entier est perdu, pas
  l'article fautif.
- **Pas de compte rendu de fin de passe** : `run_analysis` renvoie `revue.id`, donc le CLI ne peut pas
  dire « 12 lots OK, 2 lots perdus, 3 articles non classés ».

Résultat : l'édition affiche « Couvre du … au … » et un nombre d'articles scannés qui inclut des
articles que le LLM n'a jamais lus. **C'est exactement le mensonge d'intégrité que la période
couverte venait corriger.**

## Décisions actées (14/12)

1. **Pas d'API de recherche dans ce tour.** Le sondage a montré que 3 des 7 sources se collectent en
   RSS gratuit ; les 4 restantes sont traitées plus bas, sans dépendance nouvelle. L'adaptateur de
   recherche reste en roadmap (chiffrage Tavily consigné dans le Contexte).
2. **Sonde de flux en lecture seule** : `check-profile --sonder-flux` propose, n'écrit rien.
3. **Le profil CNAFC est corrigé** par ce chantier (dépôt privé séparé, commit local, jamais de push).
4. **Lot en échec = statut terminal** + rejeu explicite par drapeau, la passe continue.
5. **Article non classé = statut distinct**, announced dans le rapport HTML.

## Approche

### A. Sonde de flux + correction des sources muettes

`collectors/feed_probe.py` (nouveau) expose `probe_feed(nom, url_flux) -> FeedProbe` :

- Point de départ : `url_flux` du profil. S'il ne commence pas par `http` (convention `site:hôte/chemin`
  déjà dans les deux profils), on en déduit `https://hôte/chemin` comme page d'amorce.
- Candidats, dans l'ordre : liens `<link rel="alternate" type="application/rss+xml|atom+xml">` de la
  page d'amorce (résolus en absolus), puis chemins usuels `/rss.xml`, `/rss`, `/feed/`, `/feed`,
  `/flux-rss`, `/rss/`. Plafond ~6 requêtes par source, `timeout=10`, **mêmes en-têtes que le
  collecteur** (`DEFAULT_HEADERS` : l'UA navigateur est rejeté par la DREES, l'UA du moteur passe).
- Un candidat n'est retenu que sur **preuve** : `Content-Type` rss/atom *ou* pré-analyse `feedparser`
  avec `version` + `entries` non vides, et on rend le `pubDate` du dernier item. Le cas HCFEA est
  exactement celui à ne pas attraper : `/feed` et `/sitemap.xml` y renvoient la page 404 HTML du site
  avec un `200` (42 880 octets) — un test fige ce refus.
- `FeedProbe` porte `nom`, `amorce`, `fluve_trouve`, `dernier_item`, `nb_entrees`, `observé`
  (`"flux"` / `"anti-bot"` / `"404 HTML"` / `"aucun candidat"` / `None`) pour que la CLI explique
  INED (503) et CNAF (`Radware Bot Manager Block`) au lieu de les taire.
- `check-profile --sonder-flux` : table de rendu, et compte à part les sources sans flux **constaté**
  (les 4 réelles) de celles simplement non testées. Le comportement par défaut de `check-profile` ne
  change pas et ne fait aucun réseau.

### B. Le seed doit appairer les sources autrement que par `url_flux`

Piège bloquant découvert en lisant `db/seed.py:38-51` : les sources sont reconnues **uniquement par
`url_flux`**. Changer l'URL d'une source dans le YAML crée donc une **ligne dupliquée** et laisse
l'ancienne en base avec ses 122 articles rattachés (et `check-profile` compterait 22 sources). Le
correctif est nécessaire pour poser les 3 URL de flux trouvées :

- appariement `url_flux` → sinon `nom` (dans ce cas on **met à jour** `url_flux`, `methode_collecte`,
  `categorie`, `est_actif` sur la ligne existante, ce qui préserve l'historique des articles) ;
- remontée des **orphelines** (en base, absentes du YAML) sans suppression automatique : la base tient
  des articles qui les référencent ;
- `seed_from_profile` renvoie `(themes_ajoutes, sources_ajoutees, sources_mises_a_jour)` et le CLI
  affiche les deux compteurs + les orphelines.

### C. Lots IA : retry, découpage, statuts terminaux, compte rendu

Dans `ai/pipeline.py`, par petits morceaux testables :

- `_call_llm` garde sa signature et lève ; une `_call_llm_resilient(cfg, system, user, sleeper=time.sleep)`
  ajoute 3 tentatives avec backoff `2s, 4s, 8s` (le `sleeper` injectable évite d'endormir les tests).
  Erreurs rattrapables : `APIConnectionError`, `APITimeoutError`, `RateLimitError`,
  `InternalServerError`, `LengthFinishReasonError`, `pydantic.ValidationError`.
- **Erreur fatale ≠ lot perdu** : `AuthenticationError` / `PermissionDeniedError` / `NotFoundError`
  (clé ou modèle invalide) **arrêtent la passe immédiatement** avec un message clair — découper 9 lots
  contre un endpoint mort ne fait que brûler des appels.
- **Découpage récursif** : `_analyser_lot(...)` sur échec de parsing découpe le lot en deux moitiés et
  rejoue, jusqu'à la taille 1. Un article seul en échec est marqué `erreur_analyse` ; les autres sont
  bien analysés et commités. Le commit reste par lot (déjà le cas dans `_persist_batch`).
- **La boucle ne s'arrête plus** sur un lot en échec : elle passe au suivant et accumule le bilan.
- **Nouveaux statuts** (colonne `str` simple, `statut_traitement` : **aucune migration**, donc aucune
  `ensure_missing_columns`) : `erreur_analyse` (lot définitivement en échec) et `non_classe` (le LLM
  n'en a pas parlé). Deux constantes de module, pas de chaînes éparpillées.
- `run_analysis` renvoie un **`AnalysisReport`** figé (`revue_id | None`, `articles_analyses`,
  `lots_total`, `lots_ok`, `lots_en_echec`, `ids_en_erreur`, `ids_non_classes`) et un paramètre
  `retry_statuts: tuple[str, ...] = ()` qui élargit la sélection (`--rejouer-erreurs`, `--rejouer-non-classes`).
- `get_analysis_stats` compte les deux nouveaux statuts (la CLI les affiche).
- Le rapport HTML **le dit** : `delivery/email.py` calcule `coverage.nb_non_analyses` (articles de la
  fenêtre avec l'un des deux statuts) et le gabarit affiche une ligne ambre sous la période —
  « 3 articles de la période n'ont pas été analysés (2 lots en échec, 1 non classé) — relancer avec
  `press-digest analyze --rejouer-erreurs` ». Rien quand le compte est à zéro ; le bloc reste **hors
  `<details>`**, comme le reste de l'information critique (contrainte Gmail/Outlook déjà posée).

### D. Les 4 sources réellement sans point d'entrée machine

On ne les force pas (l'AGENTS.md limite aux flux RSS, APIs publiques et extraits publics). Ce plan les
rend **visibles et comptées** : `check-profile --sonder-flux` les nomme avec le motif constaté, et la
roadmap garde la solution (adaptateur de recherche + clé) avec son chiffrage. La CLI `collect` garde
son avertissement actuel.

## Fichiers à modifier

| Fichier | Changement |
| --- | --- |
| `src/press_digest/collectors/feed_probe.py` *(nouveau)* | `probe_feed()`, `FeedProbe`, candidats + validation sur preuve |
| `src/press_digest/cli.py` | `check-profile --sonder-flux` ; compteurs de `seed` ; `analyze --rejouer-erreurs/--rejouer-non-classes` ; bilan `AnalysisReport` dans `analyze` et `run-daily` |
| `src/press_digest/db/seed.py` | appariement par `nom`, MAJ de `url_flux`, orphelines, 3ᵉ compteur |
| `src/press_digest/ai/pipeline.py` | `_call_llm_resilient`, `_analyser_lot` récursif, statuts, `AnalysisReport`, `retry_statuts` |
| `src/press_digest/delivery/email.py` | `coverage.nb_non_analyses`, statuts dans les stats |
| `src/press_digest/delivery/templates/digest.html.j2` | ligne d'avertissement « non analysés » |
| `profiles/example_famille/sources.yaml` | DREES → `https://drees.solidarites-sante.gouv.fr/rss.xml` en `rss` (INED reste `search`) |
| `../afc-profile/sources.yaml` *(dépôt privé)* | DREES, Enseignement catholique, Alliance VITA → vrais flux en `rss` ; commit local, **pas de push** |
| `README.md` | sonde de flux, nouveaux statuts et drapeaux, roadmap `search` chiffrée |
| `tests/test_feed_probe.py`, `tests/test_pipeline_recovery.py`, `tests/test_seed.py` *(nouveaux)* ; `tests/test_delivery.py` | voir Steps |

## Réutilisation

- `collectors/extractor.py::DEFAULT_HEADERS` — mêmes en-têtes pour la sonde que pour la collecte (le
  point est prouvé : l'UA du moteur passe sur la DREES, une UA navigateur se fait rejeter)
- `collectors/rss.py` — validation d'un flux par `feedparser` et `_parse_entry_date` pour le `pubDate`
- `db/engine.py::ensure_missing_columns` — rien à en attendre ici (pas de colonne nouvelle) mais vérifié
- `db/models.py::as_utc`, `delivery/email.py::coverage_summary`, `fr_datetime` — affichages CLI et revue
- `tests/conftest.py::in_memory_engine` et le mock `httpx` de `tests/test_collectors.py` (pattern
  `MockTransport`) pour la sonde

## Steps

- [x] **A1.** `collectors/feed_probe.py` : `FeedProbe` + `probe_feed()` (candidats, en-têtes du moteur,
      validation `feedparser`, motif d'échec).
- [x] **A2.** `tests/test_feed_probe.py` : flux trouvé via `rel=alternate`, flux trouvé via chemin
      usuel, **200 HTML soft-404 rejeté** (cas HCFEA), 503 anti-bot (cas INED), page introuvable.
- [x] **A3.** `cli.py` : `check-profile --sonder-flux` (table + compteurs), aucune requête réseau sans
      le drapeau.
- [x] **B1.** `seed.py` : appariement `url_flux` puis `nom`, MAJ de la ligne existante, orphelines
      remontées, 3ᵉ compteur ; `tests/test_seed.py` (renommage/YAML ≠ base, pas de doublon).
- [x] **B2.** Exécuter `seed` sur la base CNAFC après correction du YAML : vérifier **zéro doublon** et
      que les 122 articles rattachés aux 3 sources gardent leur `source_id`.
- [x] **C1.** Constantes de statut + `_call_llm_resilient` (backoff injectable) et test du retry.
- [x] **C2.** Erreurs fatales (401/403/404) → arrêt immédiat de la passe, message explicite, articles
      restants laissés `brut` ; test.
- [x] **C3.** `_analyser_lot` récursif : lot toxique → seul l'article fautif finit `erreur_analyse`,
      les 14 autres analysés ; test avec `_call_llm` mocké sur la présence d'un id empoisonné.
- [x] **C4.** Article non cité par le modèle → `non_classe` ; test de régression sur le cas réel des
      ids 132/142/143 (un lot, un article oublié).
- [x] **C5.** `AnalysisReport` + `retry_statuts` ; CLI `analyze` / `run-daily` rendent le bilan
      (« 12 lots OK · 1 lot en échec · 1 non classé ») ; `--rejouer-erreurs` tested.
- [x] **C6.** `delivery/email.py` + gabarit : `coverage.nb_non_analyses` et la ligne ambre ; test
      « aucune ligne quand 0 » et « ligne présente quand > 0 ».
- [x] **D1.** Correction `profiles/example_famille/sources.yaml` puis `../afc-profile/sources.yaml`
      (3 sources en `rss`), `seed` relancé, `check-profile` doit passer de 12/19 à 15/19 collectables.
- [x] **D2.** `collect --hours 24` sur le profil CNAFC : les 3 nouvelles sources doivent produire des
      articles datés (ou expliquer pourquoi 0 dans la fenêtre).
- [x] **E1.** README + roadmap ; harnais complet `ruff` / `ty` / `pytest` / `prek run --all-files`.
- [x] **E2.** Commits locaux séparés : `fix(profil)`, `fix(seed)`, `feat(collecteurs)` sonde,
      `fix(ia)` fiabilité des lots, `docs`. **Aucun push.**

## Vérification

1. `uv run press-digest check-profile --sonder-flux` → nomme les 3 flux trouvés **et** les 4 motifs
   d'échec constatés (HCFEA soft-404, UNAF sans flux, INED 503, CNAF Radware).
2. `uv run press-digest seed` sur la base CNAFC, puis :
   ```sql
   select nom, url_flux, methode_collecte from sources order by nom;                 -- 19 lignes, pas de doublon
   select source_id, count(*) from raw_articles group by 1;                          -- historique conservé
   ```
3. `uv run press-digest collect --hours 168` : la DREES, l'Enseignement catholique et Alliance VITA
   doivent remonter des articles (flux validés à la main le 14/12 : derniers items 11, 09 et 10/12).
4. Passe LLM réel (`analyze`) puis contrôle en base : plus aucun `statut_traitement = 'brut'`
   antérieur à la dernière collecte ; les ids 132/142/143 sortis de `brut`.
5. Rapport HTML : sur une édition avec un lot forcé en échec, la ligne ambre apparaît, **hors**
   `<details>` ; sur une édition propre, elle absente.
6. Harnais : `uv run ruff check --fix . && uv run ruff format . && uv run ty check && uv run pytest && prek run --all-files`.
