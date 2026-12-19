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

### Candidat pour un premier lecteur de progression : Zelda BOTW et TOTK

Le dépôt [Inkapa/zelda-save-editor](https://github.com/Inkapa/zelda-save-editor) contient un moteur Rust `save-engine` qui annonce lire les sauvegardes réelles de Breath of the Wild et Tears of the Kingdom, avec plusieurs données de progression. Le dépôt est sous MIT, mais le produit complet est un éditeur qui peut écrire dans les sauvegardes et n’a qu’une faible adoption publique. Il s’agit d’un candidat de recherche, pas d’une dépendance approuvée ni d’un composant intégré.

Avant intégration, il faut isoler et auditer le chemin de lecture du crate, confirmer les jeux et versions pris en charge, fixer une version et décider comment fournir un binaire Rust compatible avec le conteneur Portal. Tant que ces points ne sont pas vérifiés, le module ne décode pas la progression BOTW/TOTK.

## Fiche jeu

L’inventaire associe les sauvegardes par Title ID, pas par nom de dossier ni seulement par nom du jeu. Le module réutilise une fiche gamelist uniquement lorsqu’un champ d’identifiant (`id`, `titleid` ou `title_id`) correspond exactement au Title ID et que la fiche contient des métadonnées. Une correspondance multiple est refusée pour éviter de fusionner des fiches. Pour les jeux absents ou sans métadonnées, il consulte ensuite TitleDB ; si le titre manque aussi dans le catalogue, il propose d’ouvrir les réglages de scraping Gaming.

Le bouton **Compléter les fiches avec TitleDB** importe le catalogue français de [blawar/titledb](https://github.com/blawar/titledb) après autorisation de l’effet `service_externe`. Son gros JSON régional est parcouru en flux (sans le charger entièrement en mémoire), seules les métadonnées sont conservées dans un index SQLite privé, rafraîchi au plus une fois par semaine. Le fichier source temporaire est supprimé après import ; les octets de sauvegarde ne sont jamais envoyés à TitleDB.

## Confidentialité

- Les racines doivent être montées avec les droits de lecture uniquement.
- Le stockage du module garde un index privé de métadonnées, jamais les octets des sauvegardes.
- Les lecteurs de progression reçoivent une copie mémoire ou un flux de lecture borné et n’ont aucun chemin d’écriture vers les racines.
- Une erreur ou une version inconnue affiche les métadonnées d’inventaire disponibles et le statut « progression non décodée ».
