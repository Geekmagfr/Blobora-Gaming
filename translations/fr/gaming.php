<?php

declare(strict_types=1);

return [
    'module' => [
        'nom' => 'Gaming',
        'description' => 'Ludothèque et lancement des jeux Recalbox.',
    ],
    'navigation' => [
        'ludotheque' => 'Ludothèque',
        'television' => 'Mode TV',
        'systemes' => 'Système et console',
        'sauvegardes' => 'Sauvegardes',
        'reglages' => 'Gaming',
        'reglages_resume' => 'Adresse Recalbox et réglages de la ludothèque.',
    ],
    'actions_rapides' => ['ouvrir' => 'Ouvrir la ludothèque', 'television' => 'Lancer la ludothèque en mode TV'],
    'permissions' => [
        'acceder' => 'Ouvrir la ludothèque et lancer les jeux sur Recalbox',
        'configurer' => 'Régler la connexion à Recalbox, l’édition locale et le scraping',
    ],
    'reglages' => [
        'introduction' => 'Le serveur Portal contacte Recalbox sur le réseau local. L’édition et le scraping utilisent le partage ROM monté dans l’environnement Portal. La vue TV se lance depuis les actions du portail.',
        'source' => 'Source de la ludothèque',
        'source_locale' => 'Dossier ROM local du serveur Portal',
        'source_recalbox' => 'Recalbox sur le réseau local',
        'recalbox' => 'Adresse locale de Recalbox',
        'recalbox_aide' => 'Utilisez un nom local ou une adresse IPv4 privée. Laissez vide pour désactiver la connexion.',
        'racine_roms' => 'Chemin local du dossier ROM',
        'racine_roms_aide' => 'Chemin absolu du partage ROM monté sur le serveur Portal. Il doit contenir un dossier par système. Nécessaire pour l’édition et le scraping.',
        'edition' => 'Autoriser l’édition des fiches et des médias',
        'edition_titre' => 'Édition des fiches',
        'edition_aide' => 'L’édition s’applique aux gamelists et aux médias du dossier ROM local configuré. Elle est indisponible en consultation Recalbox distante.',
        'scrap_titre' => 'Scraping',
        'scrap_aide' => 'Les identifiants sont chiffrés dans la base du Portal. Le scraping travaille sur le dossier ROM local configuré et conserve les corrections manuelles.',
    ],
    'actions' => [
        'enregistrer' => 'Enregistrer',
        'enregistrer_scrap' => 'Enregistrer les réglages de scraping',
        'scraper' => 'Lancer le scraping',
        'arreter' => 'Arrêter le scraping',
    ],
    'messages' => ['enregistre' => 'Adresse Recalbox enregistrée.'],
];
