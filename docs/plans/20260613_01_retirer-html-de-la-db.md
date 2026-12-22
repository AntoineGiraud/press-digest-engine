# Retirer le HTML généré de la base — référencer le chemin de l'archive

## Context

Chaque rendu de période stocke le document HTML complet (~150–200 Ko) dans `revues_presse.contenu_html`.
Les fichiers sont déjà archivés sur disque dans `PROFILE_DIR/data/revues-presse/recap_*.html`.
La base duplique ce qui existe sur disque et grossit pour rien.

**Décisions actées :** lignes existantes abandonnées (pas de backfill) · archive rendue obligatoire ·
référence stockée en chemin relatif au profil (ex. `data/revues-presse/recap_2026-12-03.html`).

Objectif : la table ne garde qu'une référence vers le fichier archivé ; le HTML ne vit plus que sur disque.

## Approach

- `RevuePresse` : supprimer `contenu_html`, ajouter `chemin_fichier: str | None = None` (nullable →
  ajoutée automatiquement par `ensure_missing_columns`).
- `render_periode_html()` devient le seul point d'écriture du document : elle écrit l'archive sur
  disque et range le chemin relatif sur la ligne. `archive_periode_html()` reste le helper d'écriture
  (utilisé en interne et par les tests) mais n'est plus appelée séparément du rendu.
- `send_revue_email()` lit le HTML depuis `profile_dir / revue.chemin_fichier` ; chemin absent ou
  fichier manquant → `False` (mêmes sémantiques qu'aujourd'hui « contenu vide »).
- Migration : aucune écriture manuelle. Le drop de `contenu_html` (NOT NULL, absente du modèle) est
  fait par `drop_unwritten_columns()` déjà branché dans `init_db()`.
- CLI : `render` perd `--archive/--no-archive` ; l'archive est toujours écrite. `--archive-name` est
  conservé (le chemin réellement écrit est celui stocké sur la ligne). `run-daily` appelle le rendu
  une fois, plus de double écriture.

## Files to modify

- `src/press_digest/db/models.py` — colonne remplacée sur `RevuePresse`.
- `src/press_digest/report/render.py` — rendu = disque + chemin ; signature acceptant un nom
  d'archive optionnel ; `id_ligne_rendue` inchangé.
- `src/press_digest/delivery/email.py` — lecture du fichier au lieu de `contenu_html`.
- `src/press_digest/cli.py` — `render` (drop `--no-archive`, docstring) et `run-daily`.
- `tests/test_schema.py` — schéma attendu sans `contenu_html`, avec `chemin_fichier`.
- `tests/test_report_periode.py` — assertions sur fichier + chemin, retraits des `--no-archive`.
- `tests/test_delivery.py` — lignes construites avec un fichier posé sur disque (tmp profile).

## Reuse

- `report/render.py:archive_periode_html()` + `report/dates.py:nom_fichier_periode()` — écriture et
  nommage de l'archive, inchangés.
- `db/engine.py:drop_unwritten_columns()` / `ensure_missing_columns()` — migration automatique,
  rien à écrire.
- `db/revues.py:ligne_de_periode` / `nouvelle_ligne_de_periode` — logique de ligne inchangée.

## Steps

- [x] `models.py` : `contenu_html` → `chemin_fichier: str | None = None`.
- [x] `render.py` : `render_periode_html(periode, ..., archive_name=None)` écrit l'archive (si
      `bilan.nb_articles > 0`), stocke `path.relative_to(profile_dir)` en POSIX sur la ligne.
      Signature retenue : `(bilan, html)` inchangée, plus `chemin_de_l_archive(periode, name=None)`
      (calcul du chemin, partagé par l'écriture, l'archive et la CLI) — les appelants ne changent pas.
- [x] `email.py` : charger le HTML depuis le disque ; `envoyee_le` toujours posé après envoi.
- [x] `cli.py` : retirer `--archive/--no-archive`, brancher `--archive-name` sur le rendu, adapter
      `run-daily` et les messages.
- [x] Tests : adapter les trois fichiers de tests ci-dessus (+ `conftest.py` : le profil d'exemple est
      copié sous `tmp_path`, sinon les archives des tests écriraient dans le dépôt) ; couvrir « fichier
      manquant → email ignoré » et « re-rendu écrase l'archive et conserve le même chemin ».
- [x] Harnais : `uv run ruff check --fix . && uv run ruff format . && uv run ty check && uv run pytest && prek run --all-files`.

## Verification

- `uv run pytest` : 87 passés.
- Base de démo avec d'anciennes lignes : `init_db()` a ajouté `chemin_fichier` et drop `contenu_html`
  (`PRAGMA table_info(revues_presse)`), l'INSERT suivant passe.
- `press-digest render --date <jour>` sur profil et base temporaires : fichier écrit dans
  `data/revues-presse/`, `chemin_fichier = data/revues-presse/recap_<jour>.html`, contenu identique à
  l'`--output`.
- Envoi email : le body envoyé est lu depuis le fichier (test avec `httpx.post` bouché) ; fichier
  absent → `False` et `envoyee_le` laissé nul.
