# Changelog

## v0.1.0 — 2026-12-12

- Socle Python avec chargement du profil et modèle SQLModel.
- Collecte RSS et pipeline d’analyse IA reliés à la CLI.
- Premier rendu HTML de la revue, utilisable avec `collect`, `analyze` et `render`.

## v0.2.0 — 2026-12-13

- Profil d’exemple complété avec des prompts éditoriaux et une validation plus stricte.
- Ajout du seed `--demo`, de statistiques de récapitulatif et de filtres de priorité.
- Enregistrement et affichage de la période couverte par une revue.

## v0.3.0 — 2026-12-14

- Sources reconnues par leur nom lors d’un changement d’URL de flux.
- Détection des flux RSS inactifs et correction du flux DREES d’exemple.
- Lots d’analyse en échec signalés au lieu d’être perdus silencieusement.
- README aligné sur les fonctionnalités livrées.

## v0.4.0 — 2026-12-14

- Récapitulatif HTML sur une période avec `--last`, `--from` et `--to`.
- Grammaire de période partagée entre la collecte et le rendu.
- Documentation des statuts d’article, de la sonde de flux et du rejeu.

## v0.5.0 — 2026-12-22

- Rendu sur date de parution, avec `--date`, `--from` et les bornes de période.
- Rapport plus interactif : dépliage par sujet et filtre par rubrique.
- La une respecte le filtre de priorité.
- HTML archivé dans le profil, hors base de données.
- Collecte et analyse ciblables par source, avec suivi des pages RSS.

## v0.6.0 — 2026-12-23

- [Tag v0.6.0](https://github.com/AntoineGiraud/press-digest-engine/releases/tag/v0.6.0)
- CLI modulaire et progression RSS par source ; `run-daily` retiré.
- Rendu navigateur autonome JSON/JS, plus léger, avec échos, opportunités, volumes et filtres.
- Une priorise les sujets neufs ; opportunités canoniques dédupliquées, maximum 3 par sujet.
- Version email/Resend supprimée : une archive navigateur unique, preview identique à l’archive.
- Changements visibles : cartes repliées par défaut, formats non canoniques rejetés puis rejoués.
