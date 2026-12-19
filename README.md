# Module Gaming pour Blobora Portal

Ce dépôt contient le module tiers `gaming` à installer depuis la page Modules du Portal. La bibliothèque est intégrée à `/gaming`; l’action Portal « Lancer la ludothèque en mode TV » ouvre `/gaming/tv` et le bouton Plein écran passe en plein écran après un geste utilisateur.

## Connexion et fonctions locales

- Configurez l’adresse IPv4 privée ou le nom local de Recalbox. Le serveur Portal doit pouvoir la joindre sur le réseau local (API HTTP 81 et commande de lancement UDP 1337).
- Pour l’édition des gamelists/médias et le scraping, montez le partage ROM dans l’environnement qui exécute Portal, puis indiquez son chemin absolu dans les réglages Gaming. Un accès réseau à Recalbox seul ne fournit pas un accès en écriture au partage ROM.
- L’édition et la configuration de scraping sont réservées aux administrateurs Portal. Les secrets des services sont chiffrés avec le chiffreur du Portal.
- Le worker Python n’ouvre aucun port HTTP. L’image/runtime Portal doit fournir Python 3.9 ou plus récent et le paquet Python `requests`.
- Les appels à Recalbox, ScreenScraper, IGDB et DeepL suivent la politique `service_externe` du Portal.
- Le menu **Sauvegardes** inventorie en lecture seule les racines Switch configurées pour NX2Apple, nxnative et NX Play. Configurez chaque racine dans `/admin/gaming`. Le montage doit être en lecture seule au niveau du système ; Portal garde uniquement un index privé de métadonnées (identifiants, profils, tailles et dates), jamais les fichiers de sauvegarde. Une fiche gamelist locale est reprise si son Title ID correspond exactement et comporte des métadonnées.
- En absence de fiche gamelist, le bouton TitleDB importe le catalogue français et garde un index privé de métadonnées, rafraîchi chaque semaine, sous l’autorisation `service_externe`. Si le titre manque aussi dans TitleDB, la fiche propose d’ouvrir les réglages de scraping Gaming. Aucun champ de progression n’est supposé universel. Des lecteurs limités à BOTW et TOTK Switch affichent le temps par emplacement ; TOTK ajoute rubis, cœurs maximum, endurance, batterie, points d’auberge et les identifiants internes des objets présents dans les pochettes reconnues. Les quantités ne sont montrées que lorsqu’elles sont explicites ; aucun nom lisible ni durabilité n’est déduit. Les lecteurs refusent les versions inconnues et ne modifient ni ne conservent les fichiers. Voir [`docs/LECTEURS-SAUVEGARDES.md`](docs/LECTEURS-SAUVEGARDES.md) pour le périmètre et les candidats étudiés.

Le dépôt ne contient plus l’application HTML autonome, son mini-serveur, ni ses lanceurs `.sh`/`.bat`. Les lanceurs de jeu et le mode TV passent par les écrans et actions du Portal. Le scraping conserve le choix des systèmes, l’estimation des appels, les identifiants manuels, les tests de services, le mode incrémental et le cache. La programmation horaire liée au cycle de vie du mini-serveur a été retirée.
