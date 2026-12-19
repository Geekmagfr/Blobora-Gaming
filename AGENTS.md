# Consignes de maintenance

Ce dépôt ne contient que le module tiers Gaming pour Blobora Portal. Le point d’entrée est `src/Module.php`; le contrat du paquet se trouve dans `module.json`.

- Garder l’édition locale et le scraping, ainsi que l’affichage Recalbox distant et le lancement de jeux depuis Portal.
- Ne pas réintroduire d’application autonome, de mini-serveur HTTP, ni de lanceur `.sh`/`.bat`.
- Les fichiers du partage ROM sont lus ou modifiés uniquement sous le chemin local configuré par l’administrateur Portal.
- Les communications Recalbox et scraping doivent respecter `service_externe` via `GardeEnvironnement`.
- Les racines de sauvegardes configurées sont montées en lecture seule ; le gestionnaire ne conserve que des métadonnées dans son index privé et ne doit jamais écrire ou copier les sauvegardes.
- N’afficher des données de progression que pour un lecteur explicitement associé au jeu et au format reconnus ; sinon afficher « progression non décodée ».
- L’import TitleDB est le seul enrichissement externe du gestionnaire de sauvegardes ; le faire passer par `GardeEnvironnement` et ne jamais transmettre de données de sauvegarde aux services de métadonnées.
- Conserver les crédits et conditions de licence de `src/Backend/RECALBOX-LICENSE.md`.
