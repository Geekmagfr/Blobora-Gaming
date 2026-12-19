# Idée — Gestionnaire de sauvegardes de jeux et passeport numérique (macOS)

- Date : 19 décembre 2026.
- Origine : échange utilisateur / assistant IA ; proposition de l'assistant demandée par le mainteneur.
- Statut : idée à étudier, non planifiée ; aucun développement ni choix technique définitif.
- Emplacement : déplacée le 19 décembre 2026 depuis le dépôt Blobora-Local-Manager, où elle avait été ajoutée par erreur. Les mentions du Local Manager ci-dessous reflètent la rédaction d'origine et restent à réarbitrer dans le contexte de Blobora-Gaming.
- Périmètre envisagé : outil facultatif du Local Manager, ou adaptateur vers un projet indépendant si l'étude le justifie. Ne pas alourdir le socle Git ni modifier sa roadmap sans arbitrage.

## 1. Besoin et objectifs

Les jeux Nintendo Switch exécutés nativement sur macOS via NX2Apple, nxnative ou NX Play peuvent conserver des sauvegardes dans des dossiers désignés par un Title ID hexadécimal de 16 caractères. L'utilisateur doit pouvoir retrouver leur nom, même sans ROM, application recompilée ou lanceur installé. Conserver un patrimoine de sauvegardes identifiable, vérifiable, portable et utilisable hors connexion.

## 2. Cahier des charges fonctionnel

### MVP — Inventaire non destructif

- Choisir une ou plusieurs racines locales, sur disque interne ou externe ; proposer les chemins connus, sans scanner tout le poste. Détecter les dossiers et reconnaître les identifiants (sans distinction de casse).
- Résoudre le Title ID via un index TitleDB mis en cache localement, avec préférence FR et repli international ; permettre une correction manuelle persistante. Distinguer jeu de base, mise à jour, DLC, démo et Save Data Owner ID lorsqu'une source fiable permet l'association ; signaler les ambiguïtés et inconnus au lieu de deviner.
- Inventorier les sauvegardes orphelines, les profils et les variantes de stockage. Ne jamais fusionner deux sauvegardes sur la seule identité du jeu.
- Afficher nom, ID, origine/format, chemin, profil si identifiable, taille réelle, nombre de fichiers, dates disponibles, état de résolution et éventuels doublons (empreintes).
- Recherche, tri, filtres, export d'inventaire JSON/CSV et ouverture dans le Finder. Proposer ultérieurement un dossier de liens symboliques lisibles (nom + ID, hors des dossiers sources), sans renommer les originaux.
- Fonctionner hors ligne après indexation ; une panne de la source distante ne doit pas rendre les sauvegardes invisibles. Le téléchargement de métadonnées n'est pas le téléchargement de jeux.

### Évolutions possibles — Gestion et conservation

- Prévisualisation de l'interface : catalogue avec jaquettes, fiche du jeu, sources, profils, dates et versions des archives.
- Export/import d'archives avec historique, vérification SHA-256, comparaison, gestion des conflits et détection de doublons ; restaurations explicites et réversibles sur un emplacement compatible, avec copie préalable et contrôle après restauration.
- Planification facultative, politique de rétention, synchronisation entre Mac et, après étude, autres plateformes ou stockage distant (WebDAV, dépôt Git privé ou autre backend). Aucun upload sans opt-in et aucune suppression automatique par défaut.
- Compatibilité future avec des émulateurs et exports de Switch (JKSV notamment), puis autres jeux macOS ; aucune promesse de compatibilité binaire entre jeux, versions ou moteurs sans essai dédié.
- Lecteurs optionnels par jeu, uniquement lorsqu'un format documenté permet de lire la progression sans modifier la sauvegarde : temps de jeu, niveau, objectifs, inventaire, monnaie virtuelle, succès, etc. Ne jamais présenter ces champs comme universels.

## 3. Sources et métadonnées

| Source | Données potentielles | Réserves |
| --- | --- | --- |
| [TitleDB](https://github.com/blawar/titledb) | ID, nom, éditeur, studio si renseigné, date de sortie, description, catégories, langues, région, joueurs, classification, taille du jeu, médias (icône, jaquette, bannière, captures), eShop NSU ID, versions | Champs variables ; les JSON régionaux sont indexés par NSU ID et nécessitent un index inverse Title ID. Les versions disponibles ne prouvent pas la version ayant créé une sauvegarde. |
| Métadonnées NACP/CNMT, NRO ou fichiers de contrôle d'un jeu détenu légalement ; [Switchbrew NACP](https://switchbrew.org/wiki/NACP) | Titres multilingues, éditeur, version commerciale/interne, propriétaire de sauvegarde, tailles réservées, type de sauvegarde, association DLC, exigences système si présentes | Source facultative ; aucune ROM ni clé requise pour le MVP. Distinguer les métadonnées du titre de celles d'une sauvegarde. |
| Fichiers et stockage locaux | Chemin, taille, nombre de fichiers, dates disponibles, empreintes, état d'intégrité, profils si connus | Dates de fichiers ≠ temps de jeu ; empreintes ≠ garantie de compatibilité. |
| Format spécifique au jeu | Progression, temps de jeu, niveau, version de sauvegarde, inventaire, etc. | Décodage facultatif par jeu ; valeur inconnue explicitement signalée. |

Le **passeport numérique** est un fichier JSON versionné conservé à côté de l'archive, jamais injecté dans la sauvegarde active : Title ID et éventuel Save Data Owner ID, noms localisés, source/date de résolution, informations de jeu et moteur (versions uniquement attestées), profil/format, inventaire et empreintes des fichiers, dates et historique des copies, références aux illustrations mises en cache, notes personnelles et progression si décodée. Séparer données observées, enrichies et saisies ; ne pas intégrer de chemin absolu obligatoire ni de secret. Ce passeport permet d'identifier une archive après désinstallation du jeu et du lanceur.

## 4. Adaptateurs de stockage à étudier

- **NX2Apple** : dossier de bibliothèque `<bibliothèque>/save/<Title ID>` ou `~/Library/Application Support/nxnative/<Title ID>/save` ; sauvegardes annexes `<save>-backups` et `<save>_device` selon version. [Documentation officielle](https://github.com/LNPANDY/NX2Apple/blob/main/frontend/README.md).
- **NXNative / applications autonomes** : répertoire nxnative ci-dessus et chemins personnalisés ; détecter sans modifier les configurations.
- **NX Play** : `<Title ID>_build/run/save` ; variantes `save_user2` à `save_user8`, `save.users`, sauvegardes du périphérique et historiques selon version ; sauvegardes Git nommées avec nom et ID. [Documentation officielle](https://github.com/varyform/nx-native-wrapper/blob/main/README.md).
- Autoriser les chemins personnalisés et les jeux autonomes ; tester les variantes et l'évolution des formats, dont les sauvegardes packées si présentes, sans supposer leur compatibilité avec les dossiers bruts.
- Préserver les distinctions par moteur, racine, profil et type de sauvegarde ; ignorer ou signaler les liens sortant des racines autorisées.

## 5. Étude open source préalable (aucune dépendance adoptée)

Références issues de l'échange, vérifiées ou consultées le 19 décembre 2026. Le statut de maintenance et les licences devront être confirmés sur la version réellement retenue, avec examen des dépendances, de la sécurité et des droits sur les données et médias.

| Projet / lien officiel | Licence / statut observé | Intérêt et limites |
| --- | --- | --- |
| [Ludusavi](https://github.com/mtkennerly/ludusavi) | MIT ; activité récente | Candidat prioritaire : interface graphique et CLI, sauvegarde/restauration multiplateforme et entrées personnalisées. Tester macOS ARM64, manifestes personnalisés et jeux orphelins. |
| [Ludusavi Manifest](https://github.com/mtkennerly/ludusavi-manifest) | MIT ; actif | Spécification YAML et manifestes secondaires ; privilégier ce contrat plutôt qu'un fork. |
| [Ludusavi Emulator Manifests](https://github.com/sharkusmanch/ludusavi-emulator-manifests) | Dépôt public actif ; aucune licence explicite repérée à la racine | Génère des manifestes par jeu (Switch via TitleDB pour les dérivés de Yuzu, entrée globale pour Ryujinx) ; layouts NXNative non prévus. Source d'inspiration uniquement tant que les droits ne sont pas clarifiés ; ne pas copier le code. |
| [TitleDB](https://github.com/blawar/titledb) | MIT affichée sur le dépôt ; activité en 2026 | Source d'index Title ID ; vérifier séparément les droits sur les données et illustrations tierces, disponibilité, fraîcheur et couverture FR. |
| [NX2Apple](https://github.com/LNPANDY/NX2Apple) | MIT ; actif | Gestion native des sauvegardes Mac/iOS, comparaison et backup avant remplacement ; inventaire autonome des orphelines à vérifier. |
| [nxnative](https://github.com/seedds/nxnative) | MIT ; actif | Source de vérité sur les formats, chemins et contraintes du runtime ; préférer un adaptateur, pas un fork moteur. |
| [NX Play / nx-native-wrapper](https://github.com/varyform/nx-native-wrapper) | MIT ; actif | Profils, sauvegardes conservées après retrait du jeu, transfert et historique Git avec nom + ID ; évaluer réutilisation et interopérabilité. |
| [JKSV](https://github.com/J-D-K/JKSV) | GPL-3.0 | Gestionnaire sur console, référence import/export et inventaire de titres ; pas un gestionnaire macOS autonome. |
| [Nsx Library Manager](https://github.com/ivaano/NsxLibraryManager) | MIT (fichier LICENSE) ; activité en 2026 | Catalogue Web/API et métadonnées TitleDB ; vise les fichiers de jeux, pas les sauvegardes. Dépendances et prérequis (dont .NET/clé pour analyser les jeux) disproportionnés pour le MVP. |
| [Switch Library Manager](https://github.com/trembon/switch-library-manager) | MIT ; activité récente | Inventaire et organisation de bibliothèques de jeux ; utile pour le rapprochement des métadonnées, pas moteur de sauvegardes. |
| [Argosy Sigil](https://github.com/rommapp/argosy-sigil) | MPL-2.0 ; actif | Bibliothèque C de résolution d'identifiants, archivage/restauration et portabilité vers RomM ; évaluer ses adaptateurs Switch, sans présumer la prise en charge NXNative/macOS ARM64. |
| [Save2Switch](https://github.com/CaioEmPessoa/Save2Switch) | MIT ; dernière activité observée en 2023 | Transfert PC/Switch via JKSV et paramétrage manuel ; faible intérêt pour l'inventaire automatique. Conserver la référence. |

### Services et bases de métadonnées complémentaires (pas tous open source)

- [IGDB](https://www.igdb.com/) : franchises, studios et notes ; [ScreenScraper](https://www.screenscraper.fr/) : illustrations et informations multilingues ; [SteamGridDB](https://www.steamgriddb.com/) : médias adaptés aux launchers.
- [HowLongToBeat](https://howlongtobeat.com/) : durées moyennes, distinctes du temps réel du joueur ; [GameTDB](https://www.gametdb.com/) : métadonnées et illustrations.
- [Switchbrew](https://switchbrew.org/) : documentation technique des structures Switch, pas un gestionnaire.
- Vérifier les conditions d'accès API, clés, quotas, cache, attribution, redistribution des médias et coût avant intégration ; pas de scraping non autorisé ni de dépendance à un service propriétaire pour le MVP.

## 6. Architecture et sécurité proposées

Privilégier une réutilisation sans fork : collecteur local en lecture seule + résolveur TitleDB (cache atomique et versionné, validation des données) + générateur de manifeste Ludusavi + passeport/rapport indépendant. Exposer un menu Outils du Local Manager et une CLI avec sortie JSON, puis envisager l'interface existante de Ludusavi. Une application SwiftUI autonome ou un module Portal n'interviendrait que si un besoin non couvert le justifie. Conserver la compatibilité Bash du socle ; n'adopter aucune dépendance nouvelle sans justification et contrôle des prérequis.

Sécurité/MCO : validation stricte des chemins, ID et métadonnées ; aucune commande issue des données distantes ; taille et profondeur de scans bornées ; protection contre traversées de chemin, symlinks et archives malveillantes ; journalisation sans secrets ; aucun changement des dossiers originaux en mode inventaire. Pour les opérations d'écriture futures : jeu arrêté, simulation, confirmation, archive préalable vérifiée, transaction ou rollback, restauration testée. Les accès réseau se limitent aux métadonnées autorisées par défaut ; données utilisateur privées et synchronisation facultative. Pas de ROM, clé, téléchargement ou redistribution de jeu, ni de contournement de protection dans le périmètre.

## 7. Étapes et critères d'acceptation avant tout développement

1. Étude de faisabilité : licences, maintenance, vulnérabilités, formats, architecture ARM64, coût, options d'intégration/fork et raisons de non-sélection documentées.
2. Prototype sur données fictives : identifier un jeu connu sans ROM ni lanceur ; conserver un ID inconnu ; repli linguistique, cache hors ligne ; distinguer deux profils et deux sources d'un même titre ; accepter chemins avec espaces, volumes externes et accès refusés sans dégrader le reste. Les empreintes des sources restent inchangées.
3. Valider le manifeste (prévisualisation et sauvegarde d'un jeu isolé, sans toucher aux autres), test de sauvegarde/restauration sur copies temporaires, puis essai manuel sur un Mac Apple Silicon autorisé. Aucune compatibilité réelle n'est acquise par simulation.
4. Si validation humaine favorable, définir un jalon et le périmètre de l'intégration Local Manager ; les restaurations réelles, la synchronisation, les médias et les lecteurs de progression restent des extensions à arbitrer séparément.

Ce document est un cahier des charges d'idée, non une spécification d'implémentation validée. Il ne modifie ni les menus ni les dépendances ni les sauvegardes personnelles.
