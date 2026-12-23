# Supprimer la version email

## Context

L’envoi Resend et l’archive HTML statique email coexistent avec la version autonome navigateur. L’envoi n’est plus appelé par la CLI, mais le double rendu et les deux archives restent à maintenir.

Périmètre validé : supprimer **l’envoi et l’archive email**, puis ne conserver qu’une version HTML navigateur. Les archives et la ligne `revues_presse` de période restent utiles.

## Approach

- Faire de `digest_navigateur.html.j2` l’unique gabarit et de `render_periode_html` l’unique API de rendu.
- Construire une seule fois le contexte et son `payload_navigateur`, rendre le HTML navigateur, écrire une seule archive `recap_<dates>.html` et ranger son chemin dans `RevuePresse.chemin_fichier`.
- Supprimer le gabarit email, le module d’envoi Resend, les réglages Resend/email, `RevuePresse.envoyee_le` et les tests spécifiques à l’envoi ou au double rendu.
- Faire écrire par `render` le même HTML navigateur dans `--output` et dans l’unique archive ; supprimer les messages et contrôles liés à l’archive email.
- Ne pas supprimer en masse les anciens fichiers ni effectuer de migration destructive : les anciennes archives restent sur disque tant qu’elles ne sont pas re-rendues. Les anciennes colonnes SQL nullable ne sont pas retirées automatiquement.

## Files to modify

- Supprimer `src/press_digest/delivery/email.py`.
- Supprimer `src/press_digest/report/templates/digest.html.j2`.
- Modifier `src/press_digest/report/render.py`, `src/press_digest/cli/render.py`.
- Modifier `src/press_digest/config.py` et `src/press_digest/db/models.py`.
- Modifier `.env.example` et `README.md` ; ne pas toucher au `.env` local.
- Adapter `tests/test_delivery.py`, `tests/test_report_navigateur.py`, `tests/test_report_periode.py`, `tests/test_report_filtres.py` et `tests/test_report_rubriques.py` au rendu unique.
- Adapter `tests/test_schema.py` seulement si le fixture historique doit refléter la suppression du champ du modèle ; conserver la compatibilité avec les anciennes colonnes nullable.

## Reuse

- `src/press_digest/report/context.py::contexte_periode` et `payload_navigateur` pour alimenter le gabarit unique.
- `src/press_digest/report/templates/digest_navigateur.html.j2` pour tout le HTML conservé.
- Les helpers d’archivage existants dans `src/press_digest/report/render.py`, simplifiés au chemin standard.
- `RevuePresse.chemin_fichier` pour garder le lien entre la période rendue et son archive.

## Steps

- [x] Retirer l’envoi Resend et ses réglages du modèle de configuration et de la base.
- [x] Supprimer le gabarit email et refactorer le rendu en un seul passage navigateur.
- [x] Simplifier la CLI pour produire et annoncer une seule archive.
- [x] Migrer les tests vers le HTML navigateur et retirer les tests d’envoi/double archive.
- [x] Nettoyer la documentation et les variables d’exemple.
- [x] Exécuter le harnais complet et vérifier le rendu manuel.

## Verification

- `uv run ruff check --fix . && uv run ruff format .`
- `uv run ty check`
- `uv run pytest`
- `prek run --all-files`, puis contrôler `git status --short` et `git diff --cached --stat`.
- Vérifier manuellement `press-digest render` : un seul fichier d’archive, aucun suffixe email/navigateur, `--output` identique à l’archive et `chemin_fichier` pointant vers ce fichier.
- Vérifier qu’aucun import `delivery.email`, aucune variable Resend/email active et aucun gabarit email ne subsiste dans le code actif.
