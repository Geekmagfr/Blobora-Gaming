# Module Gaming pour Blobora Portal

Ce dépôt contient le module tiers `gaming` à installer depuis la page Modules du Portal. La bibliothèque est intégrée à `/gaming`; l’action Portal « Lancer la ludothèque en mode TV » ouvre `/gaming/tv` et le bouton Plein écran passe en plein écran après un geste utilisateur.

## Connexion et fonctions locales

- Configurez l’adresse IPv4 privée ou le nom local de Recalbox. Le serveur Portal doit pouvoir la joindre sur le réseau local (API HTTP 81 et commande de lancement UDP 1337).
- Pour l’édition des gamelists/médias et le scraping, montez le partage ROM dans l’environnement qui exécute Portal, puis indiquez son chemin absolu dans les réglages Gaming. Un accès réseau à Recalbox seul ne fournit pas un accès en écriture au partage ROM.
- L’édition et la configuration de scraping sont réservées aux administrateurs Portal. Les secrets des services sont chiffrés avec le chiffreur du Portal.
- Le worker Python n’ouvre aucun port HTTP. L’image/runtime Portal doit fournir Python 3.9 ou plus récent et le paquet Python `requests`.
- Les appels à Recalbox, ScreenScraper, IGDB et DeepL suivent la politique `service_externe` du Portal.
- Le menu **Sauvegardes** inventorie en lecture seule les racines Switch configurées pour NX2Apple, nxnative et NX Play. Configurez chaque racine dans `/admin/gaming`. Le montage doit être en lecture seule au niveau du système ; Portal garde uniquement un index privé de métadonnées (identifiants, profils, tailles et dates), jamais les fichiers de sauvegarde.

### Traduction des descriptions

Le mode automatique utilise Argos Translate en local pour les descriptions anglaises. Si Argos ou son modèle anglais-français est indisponible ou échoue, DeepL reçoit la description uniquement si sa clé est configurée. Le mode « Argos uniquement » interdit ce repli. Sans résultat, le texte source est conservé.

Le conteneur local utilise Python dans `/opt/argos` et le modèle anglais-français dans `/opt/argos-models`. Le modèle est installé à la construction de l’image. Les installations sans Argos peuvent continuer à utiliser DeepL.

### Bibliothèques ROM multiples

Dans les réglages de la source locale, ajoutez plusieurs racines ROM montées sur le serveur Portal. La ludothèque rassemble les systèmes de chaque racine et garde l’origine de chaque fiche pour servir ses médias, appliquer les modifications et lancer le scraping sur la bonne source. L’ancienne configuration à racine unique est reprise comme première source.

### Identification des jeux sauvegardés

Le dossier ROM est indépendant du dossier des sauvegardes. Pour une racine ROM contenant Switch et Switch2, placez la liste de chaque système dans `Switch/gamelist.xml` ou `Switch2/gamelist.xml`. Une liste commune `gamelist.xml` à la racine ROM est aussi lue. Le module ne crée aucun fichier dans les ROM.

1. Un identifiant exact dans `id`, `titleid`, `title_id` ou, à défaut, un identifiant unique dans le chemin de la ROM associe une fiche XML. Les correspondances multiples sont écartées.
2. Les noms de dossiers et de fichiers NUP, NSP, XCI, XCZ et NSZ sont examinés à la racine et sous les systèmes Switch, dans chaque source ROM configurée. Les métadonnées locales proviennent aussi de `game.json`, `metadata.json` et du champ game de `*.app/Contents/Resources/dm/launcher.json` (y compris sous MacOS). Les jaquettes locales `imgs/covers/cover1.*` sont lues sur place. Les versions extraites des noms décrivent les ROM, pas nécessairement les sauvegardes.
3. Le catalogue français TitleDB complète les champs manquants après import par un administrateur.
4. Dans la fiche, « Identifier ou enrichir ce jeu » permet de rechercher un nom sur IGDB et de confirmer le résultat. Cette action envoie uniquement le nom et la plateforme de recherche, sans données de sauvegarde. Les services externes restent soumis à la politique du portail. Les images distantes sont mises en cache par le serveur.
5. Pour un titre inconnu, la saisie manuelle est conservée par Title ID. L’association IGDB ou manuelle peut être retirée. Les sources précédentes gardent la priorité.

La reconnaissance du jeu ne garantit pas la lecture de sa progression. Les lecteurs refusent les versions inconnues et ne modifient ni ne conservent les fichiers. Voir [`docs/LECTEURS-SAUVEGARDES.md`](docs/LECTEURS-SAUVEGARDES.md) pour le périmètre et les candidats étudiés, et [`docs/BOITE-A-IDEES.md`](docs/BOITE-A-IDEES.md) pour les logiciels open source étudiés et les idées d’évolution.

Le dépôt ne contient plus l’application HTML autonome, son mini-serveur, ni ses lanceurs `.sh`/`.bat`. Les lanceurs de jeu et le mode TV passent par les écrans et actions du Portal. Le scraping conserve le choix des systèmes, l’estimation des appels, les identifiants manuels, les tests de services, le mode incrémental et le cache. La programmation horaire liée au cycle de vie du mini-serveur a été retirée.
