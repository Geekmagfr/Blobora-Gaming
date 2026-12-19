# Lecteurs de sauvegardes Switch

## Inventaire de conteneurs

Le premier lecteur doit reconnaître les emplacements et fournir uniquement des métadonnées de fichiers : identifiant de jeu, profils quand le format les expose, nombre de fichiers, taille et date de modification. Il ne copie pas les sauvegardes. Le scanner ne suit pas les liens symboliques et l’administrateur doit monter les racines en lecture seule.

| Source | Emplacement pris en charge | Particularités |
| --- | --- | --- |
| NX2Apple | bibliothèque `save/<Title ID>` ou racine legacy `<Title ID>/save` | La présence du marqueur `.nx2apple-library` distingue le rangement auprès de la bibliothèque, mais le module demande une racine explicite plutôt que de parcourir le Mac entier. |
| nxnative | `<racine>/<Title ID>/save`, `save_user2` à `save_user8`, et `save_device` si présent | Les profils sont distincts. Le fichier `.users` peut porter des noms de joueurs ; il n’est pas encore interprété. Les dossiers `save-backups` et les fichiers cloud `*.dmsync` ne sont pas assimilés à la sauvegarde active. |
| NX Play | `<racine>/<Title ID>_build/run/save` | `DM_SAVE` peut rediriger la sauvegarde ailleurs ; cette configuration n’est pas suivie par l’inventaire. |

NX2Apple et nxnative ont des emplacements parfois communs : la détection du chemin ne suffit donc pas à affirmer quel lanceur a écrit les données. Le format indiqué dans l’inventaire décrit la racine configurée par l’administrateur.

## Progression détaillée par jeu

Les conteneurs de ces lanceurs n’offrent pas de schéma universel de progression. Leurs fichiers internes dépendent du jeu. Sans lecteur spécifique, l’interface doit afficher « progression non décodée » et ne pas inventer des champs de temps de jeu, niveau, objectifs, monnaie, inventaire ou succès.

### Lecteur activé : Breath of the Wild sur Switch

Le lecteur reconnaît uniquement le Title ID `01007EF00011E000` et les fichiers `game_data.sav` présents directement ou dans les emplacements `0` à `5` des racines configurées. Il vérifie l’en-tête et accepte uniquement une liste explicite de versions BOTW documentées (jusqu’au marqueur `0x471E`), puis ne décode que le champ `PlayReport_PlayTime` (secondes enregistrées dans cet emplacement). Chaque profil et emplacement reconnu est présenté séparément.

Le lecteur n’interprète ni les sauvegardes Wii U en big-endian, ni les versions inconnues, ni l’inventaire, les cœurs, les sanctuaires ou d’autres drapeaux BOTW. La structure little-endian suit la [documentation ZeldaMods](https://zeldamods.org/wiki/Save_Files) ; le champ de durée est recoupé avec les références communautaires et le dictionnaire de données BOTW. Les fichiers sont ouverts en lecture seule avec une taille maximale de 16 Mio ; aucune donnée extraite n’est conservée dans l’index.

### Lecteur activé : Tears of the Kingdom sur Switch

Le lecteur reconnaît uniquement le Title ID `0100F2C0115B6000`, les dossiers `slot_00` à `slot_05` et le fichier `progress.sav`. Il vérifie ensemble la taille et les marqueurs d’en-tête de trois layouts connus (1.0, 1.1.x/1.2.x et 1.4.x), puis lit les champs pris en charge de la table simple et les tableaux de pochettes reconnus. Les versions ou layouts inconnus sont refusés. Le détail du format s’appuie sur les travaux de [Marc Robledo](https://github.com/marcrobledo/savegame-editors), sous licence MIT ; Gaming n’intègre que son propre lecteur en lecture seule et ne reprend pas l’éditeur.

Le lecteur affiche le temps de jeu, les rubis, les cœurs maximum, l’endurance maximum, la capacité de batterie et les points d’auberge lorsqu’ils sont présents et non ambigus. Il convertit les cœurs de leur valeur interne (quarts) et l’endurance en roues (1 000 unités par roue) ; la capacité de batterie reste affichée en unités internes TOTK. Ces champs sont propres à ce jeu et à ce layout. Les slots TOTK ne sont pas ordonnés simplement par numéro ; Gaming affiche chaque emplacement séparément sans prétendre identifier le slot actif.

Le détail expose également les identifiants internes des objets présents dans les pochettes d’armes, arcs, boucliers, armures, flèches, matériaux, plats/remèdes, appareils zonai et objets clés. Il affiche les quantités seulement pour les tableaux qui possèdent explicitement un compteur de stock. Pour les armes, arcs et boucliers, la valeur interne associée au nom décrit la durabilité et n’est volontairement pas interprétée ici ; les armures sont listées sans quantité. Les identifiants restent bruts (par exemple `Weapon_Bow_...`) : le module ne prétend pas disposer d’une traduction ou d’une fiche d’objet validée. Les catégories absentes, ambiguës ou incohérentes ne sont pas affichées et déclenchent un avertissement. Cette liste n’est pas une définition universelle d’inventaire et ne s’applique qu’au Title ID et aux layouts reconnus.

Les structures de pochettes et les unités des cœurs et de l’endurance sont recoupées avec [l’éditeur de sauvegarde TOTK de Marc Robledo](https://github.com/marcrobledo/savegame-editors) et [l’éditeur TOTK communautaire](https://github.com/lchmagKekse/TOTK-SaveGame-Editor) ; Gaming ne reprend pas leur code d’écriture.

### Candidat pour étendre la progression Zelda

Le dépôt [Inkapa/zelda-save-editor](https://github.com/Inkapa/zelda-save-editor) contient un moteur Rust `save-engine` qui lit BOTW/TOTK et expose plusieurs données de progression. Le produit complet est un éditeur qui peut écrire dans les sauvegardes ; le module ne l’intègre pas. Il reste candidat à l’audit pour ajouter des champs supplémentaires, pas une dépendance approuvée.

Pour étendre ces lecteurs, il faut garder chaque champ associé à son Title ID, sa version de format et ses règles de décodage vérifiées.

## Fiche jeu

L’inventaire associe les sauvegardes par Title ID, pas par nom de dossier ni seulement par nom du jeu. Le module réutilise une fiche gamelist uniquement lorsqu’un champ d’identifiant (`id`, `titleid` ou `title_id`) correspond exactement au Title ID et que la fiche contient des métadonnées. Une correspondance multiple est refusée pour éviter de fusionner des fiches. Pour les jeux absents ou sans métadonnées, il consulte ensuite TitleDB ; si le titre manque aussi dans le catalogue, il propose d’ouvrir les réglages de scraping Gaming.

Le bouton **Compléter les fiches avec TitleDB** importe le catalogue français de [blawar/titledb](https://github.com/blawar/titledb) après autorisation de l’effet `service_externe`. Son gros JSON régional est parcouru en flux (sans le charger entièrement en mémoire), seules les métadonnées sont conservées dans un index SQLite privé, rafraîchi au plus une fois par semaine. Le fichier source temporaire est supprimé après import ; les octets de sauvegarde ne sont jamais envoyés à TitleDB.

## Confidentialité

- Les racines doivent être montées avec les droits de lecture uniquement.
- Le stockage du module garde un index privé de métadonnées, jamais les octets des sauvegardes.
- Les lecteurs de progression reçoivent une copie mémoire ou un flux de lecture borné et n’ont aucun chemin d’écriture vers les racines.
- Une erreur ou une version inconnue affiche les métadonnées d’inventaire disponibles et le statut « progression non décodée ».
