<?php

declare(strict_types=1);

namespace Geekmagfr\BloboraGaming;

use Blobora\Core\Kernel\Http\RouteCollection;
use Blobora\Core\Kernel\Module\ModuleAbstrait;
use Geekmagfr\BloboraGaming\Http\GamingController;

final class Module extends ModuleAbstrait
{
    public function permissions(): array
    {
        return Permissions::toutes();
    }

    public function matrice(): array
    {
        return Permissions::matrice();
    }

    public function espace(): array
    {
        return ['libelle' => 'gaming.navigation.ludotheque', 'ordre' => 80, 'route' => 'gaming.ouvrir'];
    }

    public function menu(): array
    {
        return [
            ['libelle' => 'gaming.navigation.ludotheque', 'route' => 'gaming.ouvrir', 'permission' => Permissions::ACCEDER, 'ordre' => 80],
            ['libelle' => 'gaming.navigation.television', 'route' => 'gaming.television', 'permission' => Permissions::ACCEDER, 'ordre' => 81],
            ['libelle' => 'gaming.navigation.systemes', 'route' => 'gaming.systemes', 'permission' => Permissions::ACCEDER, 'ordre' => 82],
            ['libelle' => 'gaming.navigation.sauvegardes', 'route' => 'gaming.sauvegardes', 'permission' => Permissions::ACCEDER, 'ordre' => 83],
            ['libelle' => 'gaming.navigation.reglages', 'route' => 'gaming.reglages', 'permission' => Permissions::CONFIGURER, 'ordre' => 84,
                'section' => 'administration', 'resume' => 'gaming.navigation.reglages_resume', 'prefixe' => '/admin/gaming'],
        ];
    }

    public function actionsRapides(): array
    {
        return [
            ['libelle' => 'gaming.actions_rapides.ouvrir', 'route' => 'gaming.ouvrir', 'ordre' => 80],
            ['libelle' => 'gaming.actions_rapides.television', 'route' => 'gaming.television', 'ordre' => 81],
        ];
    }

    public function routes(RouteCollection $routes): void
    {
        $routes->get('/gaming', [GamingController::class, 'ouvrir'], ['nom' => 'gaming.ouvrir', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/tv', [GamingController::class, 'television'], ['nom' => 'gaming.television', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/systemes', [GamingController::class, 'systemes'], ['nom' => 'gaming.systemes', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/systemes/catalogue', [GamingController::class, 'apiCatalogueSystemes'], ['nom' => 'gaming.api.systemes.catalogue', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/systemes/media', [GamingController::class, 'apiMediaSysteme'], ['nom' => 'gaming.api.systemes.media', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/sauvegardes', [GamingController::class, 'sauvegardes'], ['nom' => 'gaming.sauvegardes', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/saves', [GamingController::class, 'apiSauvegardes'], ['nom' => 'gaming.api.sauvegardes', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/saves/detail', [GamingController::class, 'apiDetailSauvegarde'], ['nom' => 'gaming.api.sauvegardes.detail', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/saves/progress', [GamingController::class, 'apiProgressionSauvegarde'], ['nom' => 'gaming.api.sauvegardes.progression', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/saves/cover', [GamingController::class, 'apiCouvertureSauvegarde'], ['nom' => 'gaming.api.sauvegardes.cover', 'permission' => Permissions::ACCEDER]);
        $routes->post('/gaming/api/saves/identify', [GamingController::class, 'apiIdentifier'], ['nom' => 'gaming.api.sauvegardes.identifier', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/saves/title-db', [GamingController::class, 'apiSynchroniserTitleDb'], ['nom' => 'gaming.api.sauvegardes.titledb', 'permission' => Permissions::CONFIGURER]);
        $routes->get('/gaming/assets/app.js', [GamingController::class, 'javascript'], ['nom' => 'gaming.assets.js', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/assets/nav.js', [GamingController::class, 'javascriptNavigation'], ['nom' => 'gaming.assets.nav', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/assets/saves.js', [GamingController::class, 'javascriptSauvegardes'], ['nom' => 'gaming.assets.saves', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/assets/systemes.js', [GamingController::class, 'javascriptSystemes'], ['nom' => 'gaming.assets.systemes', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/assets/app.css', [GamingController::class, 'feuilleStyle'], ['nom' => 'gaming.assets.css', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/assets/settings.js', [GamingController::class, 'javascriptReglages'], ['nom' => 'gaming.assets.reglages', 'permission' => Permissions::CONFIGURER]);
        $routes->get('/gaming/api/settings', [GamingController::class, 'apiReglages'], ['nom' => 'gaming.api.reglages', 'permission' => Permissions::ACCEDER]);
        $routes->post('/gaming/api/source', [GamingController::class, 'apiSource'], ['nom' => 'gaming.api.source', 'permission' => Permissions::CONFIGURER]);
        $routes->get('/gaming/api/systems', [GamingController::class, 'apiSystemes'], ['nom' => 'gaming.api.systemes', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/library', [GamingController::class, 'apiBibliotheque'], ['nom' => 'gaming.api.bibliotheque', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/local/file', [GamingController::class, 'apiFichierLocal'], ['nom' => 'gaming.api.fichier_local', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/local/native-play', [GamingController::class, 'apiNatifDisponible'], ['nom' => 'gaming.api.natif.disponible', 'permission' => Permissions::ACCEDER]);
        $routes->post('/gaming/api/local/native-play', [GamingController::class, 'apiLancerNatif'], ['nom' => 'gaming.api.natif.lancer', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/remote/game', [GamingController::class, 'apiJeu'], ['nom' => 'gaming.api.jeu', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/remote/media', [GamingController::class, 'apiMedia'], ['nom' => 'gaming.api.media', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/remote/status', [GamingController::class, 'apiStatut'], ['nom' => 'gaming.api.statut', 'permission' => Permissions::ACCEDER]);
        $routes->post('/gaming/api/remote/launch', [GamingController::class, 'apiLancer'], ['nom' => 'gaming.api.lancer', 'permission' => Permissions::ACCEDER]);
        $routes->get('/gaming/api/edit/status', [GamingController::class, 'apiEditStatus'], ['nom' => 'gaming.api.edit.status', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/edit/toggle', [GamingController::class, 'apiEditionBasculer'], ['nom' => 'gaming.api.edit.toggle', 'permission' => Permissions::CONFIGURER]);
        $routes->get('/gaming/api/edit/manual', [GamingController::class, 'apiEditManual'], ['nom' => 'gaming.api.edit.manual', 'permission' => Permissions::CONFIGURER]);
        $routes->get('/gaming/api/scrap/options', [GamingController::class, 'apiScrapOptions'], ['nom' => 'gaming.api.scrap.options', 'permission' => Permissions::CONFIGURER]);
        $routes->get('/gaming/api/scrap/status', [GamingController::class, 'apiScrapStatus'], ['nom' => 'gaming.api.scrap.status', 'permission' => Permissions::CONFIGURER]);
        $routes->get('/gaming/api/scrap/config', [GamingController::class, 'apiScrapConfig'], ['nom' => 'gaming.api.scrap.config', 'permission' => Permissions::CONFIGURER]);
        $routes->get('/gaming/api/scrap/unmatched', [GamingController::class, 'apiScrapUnmatched'], ['nom' => 'gaming.api.scrap.unmatched', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/edit/save', [GamingController::class, 'apiEditSave'], ['nom' => 'gaming.api.edit.save', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/edit/restore', [GamingController::class, 'apiEditRestore'], ['nom' => 'gaming.api.edit.restore', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/edit/reapply', [GamingController::class, 'apiEditReapply'], ['nom' => 'gaming.api.edit.reapply', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/edit/rescrape', [GamingController::class, 'apiRescrape'], ['nom' => 'gaming.api.edit.rescrape', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/edit/media-delete', [GamingController::class, 'apiMediaDelete'], ['nom' => 'gaming.api.edit.media_delete', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/edit/upload', [GamingController::class, 'apiUploadMedia'], ['nom' => 'gaming.api.edit.upload', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/scrap/translate', [GamingController::class, 'apiTraduire'], ['nom' => 'gaming.api.scrap.traduire', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/scrap/start', [GamingController::class, 'apiScrapStart'], ['nom' => 'gaming.api.scrap.start', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/scrap/systems-refresh', [GamingController::class, 'apiScrapSystemsRefresh'], ['nom' => 'gaming.api.scrap.systems_refresh', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/scrap/stop', [GamingController::class, 'apiScrapStop'], ['nom' => 'gaming.api.scrap.stop', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/scrap/estimate', [GamingController::class, 'apiScrapEstimate'], ['nom' => 'gaming.api.scrap.estimate', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/scrap/override', [GamingController::class, 'apiScrapOverride'], ['nom' => 'gaming.api.scrap.override', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/scrap/config', [GamingController::class, 'apiScrapConfigSave'], ['nom' => 'gaming.api.scrap.config.save', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/gaming/api/scrap/test', [GamingController::class, 'apiScrapTest'], ['nom' => 'gaming.api.scrap.test', 'permission' => Permissions::CONFIGURER]);
        $routes->get('/admin/gaming', [GamingController::class, 'reglages'], ['nom' => 'gaming.reglages', 'permission' => Permissions::CONFIGURER]);
        $routes->post('/admin/gaming', [GamingController::class, 'enregistrer'], ['nom' => 'gaming.reglages.enregistrer', 'permission' => Permissions::CONFIGURER]);
    }
}
