# Stratégie de validation continue — adoption CI-02

## Qualification des changements

Avant chaque PR, qualifier les fichiers et risques réellement modifiés :

| Nature | Contrôles automatisés pertinents | Revue humaine |
|---|---|---|
| Markdown simple | syntaxe, liens et ancres internes | relecture selon le contexte |
| Site/documentation générée | contrôles précédents, build strict | rendu si modifié |
| Exemples et commandes | contrôles documentaires, exécution ciblée et sûre | pertinence et sûreté |
| JSON, YAML, schémas, configuration | parseur, schéma, cohérence avec les contrats | revue des changements de contrat |
| ADR, architecture, sécurité, exigences | forme, liens et artefacts associés | obligatoire pour décisions et risques |
| Code/configuration exécutable | syntaxe, lint, analyse, tests et build adaptés | revue technique |
| PR mixte | contrôles documentaires et techniques correspondants | revue technique et documentaire |

Une PR rédactionnelle seule ne déclenche pas automatiquement la suite applicative. Les exemples exécutables, contrats machine-readable et configurations restent contrôlés de manière ciblée.

## Principes

- Automatiser les contrôles déterministes, reproductibles, bornés et pertinents.
- Adapter profondeur, coût et matrice au risque et à la portée du changement.
- Ne pas créer artificiellement des tests ou niveaux de validation sans utilité.
- Distinguer validations logicielles, simulations, validations matérielles et décisions humaines.
- Une CI verte ne valide ni une décision d'architecture, ni une exigence métier, ni une validation juridique ou physique.
- Un mock ou une simulation ne prouve pas le comportement réel du matériel.

## Workflows et protections

- Les déclencheurs et filtres de chemins couvrent tous les fichiers influençant réellement les contrôles.
- Les filtres `paths` / `paths-ignore` ne doivent pas laisser un check obligatoire bloqué si le workflow ne démarre pas.
- Un contrôle ignoré ou non pertinent n'est jamais présenté comme réussi.
- Les liens internes cassés sont distingués des indisponibilités externes transitoires.
- Définir les permissions minimales, préférer `contents: read`, limiter les durées et éviter les exécutions redondantes.
- Ne pas exposer de secrets à du code non fiable ; ne pas utiliser `pull_request_target` pour exécuter le code d'une branche contributrice avec les privilèges du dépôt.
- Les workflows de validation ne publient, ne déploient et ne fusionnent jamais implicitement.
- Ne jamais affaiblir un test ou contourner une protection pour obtenir une CI verte.

## États des validations

- `passed` : contrôle exécuté et réussi ;
- `failed` : contrôle exécuté et échoué ;
- `skipped` : contrôle non exécuté selon une condition documentée ;
- `not_applicable` : contrôle non pertinent ;
- `manual_required` : validation humaine, matérielle ou environnementale encore nécessaire.

Un résultat absent, inconnu, simulé ou non exécuté n'est jamais assimilé à `passed`.

## Obligations des agents

1. Lire les workflows et identifier les contrôles déjà couverts.
2. Qualifier les changements avant de sélectionner les contrôles.
3. Ajouter ou adapter les tests pertinents aux critères d'acceptation.
4. Mettre à jour les workflows dans la même PR lorsqu'un nouveau contrôle, une dépendance, une plateforme promise ou un artefact le nécessite.
5. Vérifier filtres, permissions, secrets, délais et coûts.
6. Rapporter séparément les contrôles exécutés localement, en CI, non exécutés et manuels.
7. Justifier tout contrôle coûteux ou service tiers ajouté.
8. Ne jamais prétendre qu'un contrôle a été exécuté sans preuve.

Les commandes réellement exécutées restent définies par les workflows et les documents techniques du dépôt. Pour une documentation normative, la CI vérifie la forme et les références ; la revue humaine reste responsable du fond et de l'approbation.
