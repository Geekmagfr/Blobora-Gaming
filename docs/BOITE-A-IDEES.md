# Boîte à idées : gestion des sauvegardes

Cette page rassemble les logiciels open source de gestion de sauvegardes étudiés et les idées qu’ils inspirent pour le menu **Sauvegardes** du module Gaming. Rien ici n’est engagé : chaque idée doit être discutée avant développement.

Pour proposer une idée, ouvrez une [issue](https://github.com/Geekmagfr/Blobora-Gaming/issues) ou complétez cette page par pull request.

## Compatibilité avec les règles actuelles

Les consignes de [`AGENTS.md`](../AGENTS.md) imposent aujourd’hui que :

- les racines de sauvegardes soient montées en lecture seule ;
- le gestionnaire ne conserve que des métadonnées et **n’écrive ni ne copie jamais** les sauvegardes ;
- l’import TitleDB soit le seul enrichissement externe du gestionnaire de sauvegardes.

Chaque idée porte donc l’un de ces statuts :

| Statut | Signification |
| --- | --- |
| ✅ Compatible | Réalisable sans changer les règles actuelles. |
| ⚠️ Évolution des règles | Demande de modifier `AGENTS.md` (copie, écriture ou service externe supplémentaire). |

## Logiciels open source étudiés

Données relevées sur GitHub en décembre 2026 (étoiles, licence, activité).

### PC

| Logiciel | Licence | Point fort |
| --- | --- | --- |
| [Ludusavi](https://github.com/mtkennerly/ludusavi) (6,7k ★) | MIT | Manifeste de plus de 19 000 jeux avec leurs emplacements de sauvegarde ([ludusavi-manifest](https://github.com/mtkennerly/ludusavi-manifest), alimenté par PCGamingWiki), sauvegardes différentielles, rétention, validation, cloud via rclone, interface graphique et ligne de commande. |
| [Game Save Manager (dyang886)](https://github.com/dyang886/Game-Save-Manager) (1,7k ★) | GPL-3.0 | Historique par jeu avec rotation automatique, alerte avant restauration si les fichiers locaux sont plus récents, export et fusion d’archives `.gsmr`, détection des identifiants de compte (Steam, Epic…). |
| [game-save-manager (mcthesw)](https://github.com/mcthesw/game-save-manager) (1,2k ★) | AGPL-3.0 | Sauvegardes programmées, cloud avec chemin personnalisable, suppression avant restauration pour ne pas mélanger anciens et nouveaux fichiers. |
| [Game Backup Monitor](https://github.com/MikeMaximus/gbm) (archivé) | GPL-3.0 | Détecte le jeu en cours d’exécution et le sauvegarde automatiquement (7-Zip) quand on le quitte. |
| [Playnite](https://github.com/JosefNemec/Playnite) (14,8k ★) et [ludusavi-playnite](https://github.com/mtkennerly/ludusavi-playnite) | MIT | Bibliothèque de jeux unifiée qui déclenche Ludusavi avant et après chaque partie. |

### Émulation et serveurs auto-hébergés

| Logiciel | Licence | Point fort |
| --- | --- | --- |
| [RomM](https://github.com/rommapp/romm) (14,7k ★) | AGPL-3.0 | Le plus proche de Blobora Gaming : gestionnaire de ROM auto-hébergé qui synchronise sauvegardes et états entre appareils avec gestion des conflits, droits par utilisateur, SSO OIDC, clients Android, iOS et Playnite, métadonnées IGDB et ScreenScraper. |
| [EmuDeck](https://github.com/dragoonDorise/EmuDeck) (3,6k ★) | GPL-3.0 | Configuration des émulateurs et synchronisation cloud des sauvegardes via rclone pour tous les émulateurs. |
| [decky-cloud-save](https://github.com/GedasFX/decky-cloud-save) (successeur : [decky-ludusavi](https://github.com/GedasFX/decky-ludusavi)) | Autre | Compte à l’avance les fichiers qu’un chemin va copier (évite de sauvegarder tout le disque), ne supprime jamais côté distant, synchronise au lancement ou à l’arrêt d’un jeu. |

### Consoles (homebrew)

| Logiciel | Licence | Point fort |
| --- | --- | --- |
| [Checkpoint](https://github.com/BernardoGiordano/Checkpoint) (3,2k ★) | GPL-3.0 | Gestion des sauvegardes 3DS et Switch : vérification fichier par fichier après restauration, moteur de scripts, serveurs FTP et MTP, transfert sans fil entre consoles. |
| [JKSV](https://github.com/J-D-K/JKSV) (2,0k ★) | GPL-3.0 | Prend en charge tous les types de sauvegardes Switch (compte, système, BCAT, appareil…), Google Drive et WebDAV, cache des titres. |
| [EdiZon](https://github.com/WerWolv/EdiZon) | GPL-2.0 | Gestion et édition des sauvegardes Switch, cheats. Plus maintenu depuis 2023. |
| [Apollo Save Tool](https://github.com/bucanero/apollo-ps4) ([version PS3](https://github.com/bucanero/apollo-ps3)) | GPL-3.0 | Sauvegardes PS3/PS4 : copie, chiffrement et déchiffrement, application de patchs. |
| [PKHeX](https://github.com/kwsch/PKHeX) (5,3k ★) | Autre | Modèle d’un décodeur très poussé pour une seule série de jeux (Pokémon). |
| [savegame-editors](https://github.com/marcrobledo/savegame-editors) (1,4k ★) | MIT | Éditeurs HTML5 exécutés dans le navigateur (BOTW, TOTK, Smash Ultimate…). Déjà utilisé comme référence de format pour le lecteur TOTK, voir [`LECTEURS-SAUVEGARDES.md`](LECTEURS-SAUVEGARDES.md). |

### Briques génériques

| Logiciel | Licence | Point fort |
| --- | --- | --- |
| [restic](https://github.com/restic/restic) | BSD-2-Clause | Sauvegardes dédupliquées et chiffrées sous forme d’instantanés. |
| [Syncthing](https://github.com/syncthing/syncthing) | MPL-2.0 | Synchronisation pair à pair avec gestion des versions de fichiers. |

## Idées d’intégration

Classées de la plus pertinente à la moins pertinente.

### 1. Coffre de sauvegardes versionné ⚠️

*Inspiré de Ludusavi, Game Save Manager et restic.*

Copier les sauvegardes vers une destination distincte des racines, avec un historique par Title ID, une rétention configurable (garder N versions) et une déduplication par hash. Les racines restent en lecture seule.

### 2. Détection des divergences entre versions ✅

*Inspiré de RomM et Game Save Manager.*

Comparer par hash la sauvegarde active, la copie de travail (`save.work`), l’état cloud (`save.sync`, `*.dmsync`) et, plus tard, le coffre. Signaler les versions qui ne concordent pas, avec leurs dates, pour que l’administrateur choisisse la bonne avant toute manipulation.

### 3. Contrôles d’intégrité de l’inventaire ✅

Signaler sans corriger :

- un dossier `save/` imbriqué dans lui-même sur de nombreux niveaux (cas observé : environ 190 Mo de copies récursives pour 1 Mo de vraies données) ;
- un dossier de sauvegarde vide alors qu’une copie de travail existe ;
- des liens symboliques, une taille anormale ou un emplacement manquant.

### 4. Estimation avant toute copie ✅ (affichage) / ⚠️ (copie)

*Inspiré de decky-cloud-save.*

Afficher le nombre de fichiers et le volume concernés avant une sauvegarde, avec une alerte au-delà d’un seuil, pour ne pas archiver un dossier récursif ou un disque entier. L’estimation seule peut déjà être ajoutée à l’inventaire.

### 5. Restauration sécurisée ⚠️

*Inspiré de Checkpoint, Game Save Manager et decky-cloud-save.*

- Prévenir si la version en place est plus récente que celle à restaurer.
- Prendre automatiquement un instantané de l’état actuel avant de restaurer.
- Vérifier chaque fichier après restauration.
- Ne jamais supprimer définitivement : corbeille ou quarantaine.

### 6. Manifeste des emplacements par lanceur ✅

*Inspiré de ludusavi-manifest.*

Un fichier YAML ou JSON décrivant, pour chaque lanceur (NX2Apple, nxnative, NX Play, Ryujinx, RetroArch…), les emplacements de sauvegarde, les profils (`save_user2` à `save_user8`, `save_device`) et les éléments à exclure (`pso_archive`, `temp`). Il remplacerait les règles codées en dur et pourrait accueillir des contributions.

### 7. Sauvegarde automatique au lancement d’un jeu ⚠️

*Inspiré de Game Backup Monitor et decky-cloud-save.*

Le Portal lance déjà les jeux sur Recalbox : prendre un instantané avant le lancement et après la fin de la partie.

### 8. Export et import d’une archive portable ⚠️

*Inspiré des archives `.gsmr` de Game Save Manager.*

Une archive de toutes les sauvegardes accompagnée d’un manifeste (Title ID, hash, dates, lanceur), fusionnable lors de l’import. Utile pour changer de machine ou de lanceur.

### 9. Destinations distantes via rclone ou WebDAV ⚠️

*Inspiré de Ludusavi et JKSV.*

Envoyer le coffre vers un NAS ou un cloud, sous l’autorisation `service_externe` et via `GardeEnvironnement`, sans jamais supprimer côté distant par défaut. Ajouterait un service externe en plus de TitleDB.

### 10. Interprétation des profils `.users` ✅

*Inspiré de JKSV et Game Save Manager.*

Afficher le nom du joueur pour chaque profil nxnative. C’est déjà noté comme « pas encore interprété » dans [`LECTEURS-SAUVEGARDES.md`](LECTEURS-SAUVEGARDES.md).

### 11. Lecteurs de progression supplémentaires ✅

*Inspiré de savegame-editors et PKHeX.*

Étendre les lecteurs aux jeux réellement présents dans les bibliothèques des utilisateurs, toujours en lecture seule, associés à un Title ID et à une version de format vérifiée, comme pour BOTW et TOTK.

### 12. Synchronisation avec RomM ⚠️

*Inspiré de l’API de RomM.*

Si RomM est utilisé à côté du Portal, synchroniser ses sauvegardes et états avec l’inventaire Gaming plutôt que de réimplémenter la synchronisation multi-appareils. Ajouterait un service externe.

## Priorités suggérées

Les idées compatibles **2, 3, 6 et 10** peuvent avancer sans changer les règles. Le trio **1, 4 et 5** (coffre, estimation, restauration sécurisée) apporte le plus de valeur mais suppose d’abord de décider si le module peut copier des sauvegardes vers une destination dédiée.
