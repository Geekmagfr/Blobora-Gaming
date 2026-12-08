# AGENTS.md — Consignes de maintenance

## Périmètre

Ce dépôt contient une application web statique de ludothèque. Préserver son fonctionnement autonome dans le navigateur et ne pas introduire de backend, service externe ou dépendance sans besoin explicite.

## Règles de travail

- Une modification doit avoir un objectif et des critères d'acceptation explicites.
- Préférer les changements ciblés et réversibles ; travailler sur une branche et proposer une PR.
- Ne pas inventer de tests ou de validations exécutés.
- Pour les changements HTML/CSS/JavaScript, contrôler la syntaxe et les comportements affectés ; vérifier l'accessibilité et le fonctionnement mobile lorsque l'interface change.
- Les données personnelles ou bibliothèques de médias importées doivent rester locales et ne pas être transmises à un service externe sans décision explicite.
- Ne pas ajouter de dépendance ou de collecte réseau sans justification.

## CI

Suivre [docs/CI-STRATEGY.md](docs/CI-STRATEGY.md). La validation doit rester proportionnée à une application statique : syntaxe HTML/CSS/JavaScript, liens et ressources locales, et tests ciblés si une suite existe. Ne pas inventer une matrice de build ou un framework de test uniquement pour satisfaire un modèle générique.
