<?php

declare(strict_types=1);

namespace Geekmagfr\BloboraGaming\Http;

use Blobora\Core\Domain\Securite\Utilisateur;
use Blobora\Core\Http\Controller\ControleurAbstrait;
use Blobora\Core\Kernel\Http\Request;
use Blobora\Core\Kernel\Http\Response;
use Blobora\Core\Kernel\Vues;
use Blobora\Core\Service\StockageModuleService;
use Geekmagfr\BloboraGaming\Service\RecalboxClient;
use Geekmagfr\BloboraGaming\Service\BibliothequeLocale;
use Geekmagfr\BloboraGaming\Service\ReglagesGaming;
use Geekmagfr\BloboraGaming\Service\GestionnaireSauvegardes;
use Geekmagfr\BloboraGaming\Service\WorkerGaming;
use JsonException;
use RuntimeException;

final class GamingController extends ControleurAbstrait
{
    public function __construct(
        private readonly Vues $vues,
        private readonly ReglagesGaming $reglages,
        private readonly RecalboxClient $recalbox,
        private readonly BibliothequeLocale $locale,
        private readonly WorkerGaming $worker,
        private readonly StockageModuleService $stockage,
        private readonly GestionnaireSauvegardes $sauvegardes,
    ) {
    }

    public function ouvrir(Request $requete): Response
    {
        return $this->vues->reponse('@gaming/bibliotheque.html.twig', [
            'recalbox_configuree' => '' !== $this->reglages->hote(),
            'gaming_configurable' => true, 'tv_mode' => false,
        ], $requete);
    }

    public function television(Request $requete): Response
    {
        return $this->vues->reponse('@gaming/bibliotheque.html.twig', [
            'recalbox_configuree' => '' !== $this->reglages->hote(),
            'gaming_configurable' => true,
            'tv_mode' => true,
        ], $requete);
    }

    public function systemes(Request $requete): Response
    {
        return $this->vues->reponse('@gaming/systemes.html.twig', [], $requete);
    }

    public function apiCatalogueSystemes(Request $requete): Response
    {
        return $this->executerWorker('systems-info', []);
    }

    public function apiMediaSysteme(Request $requete): Response
    {
        $relatif = $requete->query('path', '');
        if (!is_string($relatif) || !preg_match('~^systems-media/[a-z0-9_-]{1,100}/(?:logo|photo|fanart)\.(?:png|jpe?g|svg|webp|gif)$~D', $relatif)) {
            return $this->erreurApi('Chemin de visuel invalide.', 404);
        }
        $racine = $this->stockage->dossier('gaming', 'runtime/systems-media', false);
        $reelRacine = is_string($racine) ? realpath($racine) : false;
        $reelFichier = false !== $reelRacine ? realpath($reelRacine.'/'.substr($relatif, strlen('systems-media/'))) : false;
        if (false === $reelRacine || false === $reelFichier || !str_starts_with($reelFichier, $reelRacine.'/') || !is_file($reelFichier)) {
            return $this->erreurApi('Visuel de console indisponible.', 404);
        }
        $contenu = file_get_contents($reelFichier);
        if (false === $contenu) {
            return $this->erreurApi('Visuel de console illisible.', 503);
        }
        $type = match (strtolower(pathinfo($reelFichier, PATHINFO_EXTENSION))) {
            'jpg', 'jpeg' => 'image/jpeg', 'svg' => 'image/svg+xml', 'webp' => 'image/webp',
            'gif' => 'image/gif', default => 'image/png',
        };

        return $this->privee(new Response($contenu, 200, [
            'Content-Type' => $type, 'X-Content-Type-Options' => 'nosniff',
        ]));
    }

    public function sauvegardes(Request $requete): Response
    {
        return $this->vues->reponse('@gaming/sauvegardes.html.twig', [], $requete);
    }

    public function apiSauvegardes(Request $requete): Response
    {
        if ('presence' === $requete->query('mode')) {
            return $this->privee(Response::json($this->sauvegardes->presence('local' === $this->sourceConsultation($requete))));
        }
        try {
            return $this->privee(Response::json($this->sauvegardes->inventorier()));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 503);
        }
    }

    public function apiDetailSauvegarde(Request $requete): Response
    {
        $reference = $requete->query('id', '');
        if (!is_string($reference)) {
            return $this->erreurApi('Référence de sauvegarde invalide.', 400);
        }
        $detail = $this->sauvegardes->detail($reference);

        return null === $detail
            ? $this->erreurApi('Cette sauvegarde n’est plus dans l’inventaire. Actualisez la page.', 404)
            : $this->privee(Response::json(['ok' => true, 'item' => $detail]));
    }

    public function apiProgressionSauvegarde(Request $requete): Response
    {
        $reference = $requete->query('id', '');
        if (!is_string($reference)) {
            return $this->erreurApi('Référence de sauvegarde invalide.', 400);
        }
        try {
            return $this->privee(Response::json($this->sauvegardes->lireProgression($reference)));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 503);
        }
    }

    public function apiCouvertureSauvegarde(Request $requete): Response
    {
        $reference = $requete->query('id', '');
        if (!is_string($reference)) {
            return $this->erreurApi('Référence de sauvegarde invalide.', 400);
        }
        try {
            $image = $this->sauvegardes->couverture($reference, '1' === $requete->query('shot'));
            if (null === $image) {
                return $this->erreurApi('Illustration indisponible.', 404);
            }

            return $this->privee(new Response($image['contenu'], 200, [
                'Content-Type' => $image['type'], 'X-Content-Type-Options' => 'nosniff',
            ]));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 503);
        }
    }

    public function apiIdentifier(Request $requete): Response
    {
        $data = json_decode($requete->corps(), true);
        $reference = $data['id'] ?? null;
        $item = is_string($reference) ? $this->sauvegardes->detail($reference) : null;
        if (!$item) {
            return $this->erreurApi('Actualisez l’inventaire avant de continuer.', 404);
        }
        $id = $item['title_id'];
        $action = $data['action'] ?? '';
        $nom = is_string($data['name'] ?? null) ? trim($data['name']) : '';
        if ('reset' === $action) {
            $fiche = [];
        } elseif ('' === $nom || mb_strlen($nom) > 160 || preg_match('/[[:cntrl:]]/', $nom)) {
            return $this->erreurApi('Indiquez le nom du jeu (160 caractères maximum).', 422);
        } elseif ('manual' === $action) {
            $fiche = ['name' => $nom, 'source' => 'manual'];
        } elseif ('search' === $action || 'confirm' === $action) {
            try {
                $fiche = $this->sauvegardes->chercherIgdb($id, $nom);
            } catch (RuntimeException $e) {
                return $this->erreurApi($e->getMessage(), 503);
            }
            if ('search' === $action) {
                return $this->privee(Response::json(['ok' => true, 'game' => $fiche]));
            }
            if (($data['candidate'] ?? null) !== $fiche['igdb_id']) {
                return $this->erreurApi('Le résultat a changé. Relancez la recherche.', 409);
            }
        } else {
            return $this->erreurApi('Action inconnue.', 422);
        }
        $this->reglages->enregistrerIdentification($id, $fiche, $this->utilisateur($requete));
        return $this->privee(Response::json(['ok' => true]));
    }

    public function apiSynchroniserTitleDb(Request $requete): Response
    {
        try {
            return $this->privee(Response::json($this->sauvegardes->synchroniserTitleDb()));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 503);
        }
    }

    public function javascript(Request $requete): Response
    {
        return $this->asset('app.js', 'text/javascript; charset=utf-8');
    }

    public function javascriptNavigation(Request $requete): Response
    {
        return $this->asset('nav.js', 'text/javascript; charset=utf-8');
    }

    public function javascriptSauvegardes(Request $requete): Response
    {
        return $this->asset('saves.js', 'text/javascript; charset=utf-8');
    }

    public function javascriptSystemes(Request $requete): Response
    {
        return $this->asset('systemes.js', 'text/javascript; charset=utf-8');
    }

    public function feuilleStyle(Request $requete): Response
    {
        return $this->asset('app.css', 'text/css; charset=utf-8');
    }

    public function javascriptReglages(Request $requete): Response
    {
        return $this->asset('settings.js', 'text/javascript; charset=utf-8');
    }

    private function sourceConsultation(Request $requete): string
    {
        $source = $requete->query('source');
        return in_array($source, ['local', 'recalbox'], true) ? $source : $this->reglages->source();
    }

    public function apiReglages(Request $requete): Response
    {
        return $this->privee(Response::json([
            'ok' => true,
            'edit' => 'local' === $this->sourceConsultation($requete) && $this->reglages->editionActive() && 'local' === $this->reglages->source()
                && $this->racinesRomsEcritables(),
            'source' => $this->sourceConsultation($requete),
            'start_mode' => 'classic',
            'recalbox' => ['host' => $this->reglages->hote()],
            'can_write' => $this->racinesRomsEcritables(),
        ]));
    }

    public function apiEditionBasculer(Request $requete): Response
    {
        try {
            $donnees = json_decode($requete->corps(), true, 512, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            return $this->erreurApi('Requête JSON invalide.', 400);
        }
        if (!is_array($donnees) || !is_bool($donnees['edit'] ?? null)) {
            return $this->erreurApi('État du mode édition invalide.', 422);
        }
        if ($donnees['edit'] && ('local' !== $this->reglages->source() || !$this->racinesRomsEcritables())) {
            return $this->erreurApi('Le mode édition nécessite une source ROM locale accessible en écriture.', 422);
        }

        $this->reglages->definirEditionActive($donnees['edit'], $this->utilisateur($requete));

        return $this->privee(Response::json(['ok' => true, 'edit' => $donnees['edit']]));
    }

    public function apiSource(Request $requete): Response
    {
        try {
            $donnees = json_decode($requete->corps(), true, 512, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            return $this->erreurApi('Requête JSON invalide.', 400);
        }
        $source = is_array($donnees) && is_string($donnees['source'] ?? null) ? $donnees['source'] : '';
        if (!in_array($source, ['local', 'recalbox'], true)) {
            return $this->erreurApi('Source de ludothèque invalide.', 422);
        }
        $this->reglages->enregistrerSource($source, $this->utilisateur($requete));

        return $this->privee(Response::json(['ok' => true, 'source' => $source]));
    }

    public function apiSystemes(Request $requete): Response
    {
        if ('local' === $this->sourceConsultation($requete)) {
            try {
                return $this->privee(Response::json(['ok' => true] + $this->locale->systemes()));
            } catch (RuntimeException $e) {
                return $this->erreurApi($e->getMessage(), 503);
            }
        }
        try {
            return $this->privee(Response::json(['ok' => true] + $this->recalbox->systemes()));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 503);
        }
    }

    public function apiBibliotheque(Request $requete): Response
    {
        if ('local' === $this->sourceConsultation($requete)) {
            try {
                return $this->privee(Response::json($this->locale->bibliotheque()));
            } catch (RuntimeException $e) {
                return $this->erreurApi($e->getMessage(), 503);
            }
        }
        try {
            return $this->privee(Response::json($this->recalbox->bibliotheque()));
        } catch (RuntimeException $e) {
            return $this->privee(Response::json([
                'ok' => false, 'remote' => true, 'unreachable' => true,
                'host' => $this->reglages->hote(), 'error' => $e->getMessage(), 'systems' => [],
            ], 503));
        }
    }

    public function apiFichierLocal(Request $requete): Response
    {
        try {
            $systeme = $requete->query('system', '');
            $chemin = $requete->query('path', '');
            if (!is_string($systeme) || !is_string($chemin)) {
                throw new RuntimeException('Paramètres de fichier invalides.');
            }
            $fichier = $this->locale->fichier($systeme, $chemin);

            return $this->privee(new Response($fichier['contenu'], 200, [
                'Content-Type' => $fichier['type'], 'X-Content-Type-Options' => 'nosniff',
            ]));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 404);
        }
    }

    public function apiNatifDisponible(Request $requete): Response
    {
        if ('local' !== $this->sourceConsultation($requete)) {
            return $this->privee(Response::json(['ok' => true, 'available' => false]));
        }
        $systeme = $requete->query('system', '');
        $chemin = $requete->query('path', '');
        $titleId = $requete->query('title_id', '');
        if (!is_string($systeme) || !is_string($chemin) || !is_string($titleId)) {
            return $this->erreurApi('Paramètres de jeu natif invalides.', 422);
        }
        $cible = $this->locale->cibleNative($systeme, $chemin, $titleId);

        return $this->privee(Response::json(['ok' => true, 'available' => null !== $cible, 'platform' => $cible['platform'] ?? null]));
    }

    public function apiLancerNatif(Request $requete): Response
    {
        try {
            $donnees = json_decode($requete->corps(), true, 512, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            return $this->erreurApi('Requête JSON invalide.', 400);
        }
        if ('local' !== $this->sourceConsultation($requete) || !is_array($donnees)
            || !is_string($donnees['system'] ?? null) || !is_string($donnees['path'] ?? null)
            || !is_string($donnees['title_id'] ?? '')) {
            return $this->erreurApi('Paramètres de jeu natif invalides.', 422);
        }
        try {
            $platform = $this->locale->lancerNatif($donnees['system'], $donnees['path'], $donnees['title_id']);

            return $this->privee(Response::json(['ok' => true, 'platform' => $platform]));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 422);
        }
    }

    public function apiJeu(Request $requete): Response
    {
        try {
            $systeme = $requete->query('system', '');
            $chemin = $requete->query('path', '');
            if (!is_string($systeme) || !is_string($chemin)) {
                throw new RuntimeException('Paramètres de jeu invalides.');
            }

            return $this->privee(Response::json(['ok' => true, 'info' => $this->recalbox->details($systeme, $chemin)]));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 422);
        }
    }

    public function apiMedia(Request $requete): Response
    {
        try {
            $systeme = $requete->query('system', '');
            $chemin = $requete->query('path', '');
            $type = $requete->query('kind', '');
            if (!is_string($systeme) || !is_string($chemin) || !is_string($type)) {
                throw new RuntimeException('Paramètres de média invalides.');
            }
            $media = $this->recalbox->media($systeme, $chemin, $type);
            $mime = match ($type) {
                'video' => str_starts_with($media['type'], 'video/') ? $media['type'] : 'video/mp4',
                'box', 'image' => str_starts_with($media['type'], 'image/') ? $media['type'] : 'application/octet-stream',
                default => 'application/octet-stream',
            };

            return $this->privee((new Response($media['contenu'], 200, [
                'Content-Type' => $mime,
                'X-Content-Type-Options' => 'nosniff',
            ])));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 404);
        }
    }

    public function apiStatut(Request $requete): Response
    {
        return $this->privee(Response::json(['ok' => true, 'status' => $this->recalbox->statut()]));
    }

    public function apiLancer(Request $requete): Response
    {
        try {
            $donnees = json_decode($requete->corps(), true, 512, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            return $this->erreurApi('Requête JSON invalide.', 400);
        }
        if (!is_array($donnees) || !is_string($donnees['system'] ?? null) || !is_string($donnees['path'] ?? null)) {
            return $this->erreurApi('Système ou chemin de jeu invalide.', 422);
        }
        try {
            $this->recalbox->lancer($donnees['system'], $donnees['path']);

            return $this->privee(Response::json(['ok' => true]));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 422);
        }
    }

    public function apiEditStatus(Request $requete): Response
    {
        return $this->apiWorker($requete, 'edit-status', [], true);
    }

    public function apiEditManual(Request $requete): Response
    {
        return $this->apiWorker($requete, 'edit-manual', ['system' => $requete->query('system', '')], true);
    }

    public function apiScrapOptions(Request $requete): Response
    {
        return $this->apiWorker($requete, 'scrap-options', [], false);
    }

    public function apiScrapStatus(Request $requete): Response
    {
        return $this->apiWorker($requete, 'scrap-status', ['since' => (int) $requete->query('since', 0)], false);
    }

    public function apiScrapConfig(Request $requete): Response
    {
        return $this->apiWorker($requete, 'scrap-config', [], false);
    }

    public function apiScrapUnmatched(Request $requete): Response
    {
        return $this->apiWorker($requete, 'scrap-unmatched', [], false);
    }

    public function apiEditSave(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'edit-save', true);
    }

    public function apiEditRestore(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'edit-restore', true);
    }

    public function apiEditReapply(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'edit-reapply', true);
    }

    public function apiRescrape(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'scrap-override', true, true);
    }

    public function apiMediaDelete(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'edit-media-delete', true);
    }

    public function apiUploadMedia(Request $requete): Response
    {
        if (!$this->editionDisponible()) {
            return $this->erreurApi('Mode édition désactivé ou dossier ROM non accessible en écriture.', 403);
        }
        $corps = $requete->corps();
        $extension = strtolower(pathinfo((string) $requete->query('name', ''), PATHINFO_EXTENSION));
        if ('' === $corps || strlen($corps) > 1024 * 1024 * 1024 || !preg_match('/^[a-z0-9]{1,8}$/', $extension)) {
            return $this->erreurApi('Fichier envoyé invalide ou trop volumineux.', 422);
        }
        $dossier = $this->stockage->dossier('gaming', 'runtime/inbox', true);
        if (null === $dossier) {
            return $this->erreurApi('Stockage temporaire indisponible.', 500);
        }
        $temp = $dossier.'/'.bin2hex(random_bytes(16)).'.'.$extension;
        if (false === file_put_contents($temp, $corps, LOCK_EX)) {
            return $this->erreurApi('Impossible d’enregistrer le fichier envoyé.', 500);
        }
        try {
            $params = [
                'temp' => $temp,
                'system' => $requete->query('system', ''),
                'file' => $requete->query('file', ''),
                'kind' => $requete->query('kind', ''),
                'name' => $requete->query('name', ''),
            ];
            return $this->executerWorker('edit-upload', $params);
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 500);
        } finally {
            @unlink($temp);
        }
    }

    public function apiTraduire(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'scrap-translate', false);
    }

    public function apiScrapStart(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'scrap-start', false);
    }

    public function apiScrapSystemsRefresh(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'scrap-systems-refresh', false);
    }

    public function apiScrapStop(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'scrap-stop', false);
    }

    public function apiScrapEstimate(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'scrap-estimate', false);
    }

    public function apiScrapOverride(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'scrap-override', false);
    }

    public function apiScrapConfigSave(Request $requete): Response
    {
        try {
            $donnees = json_decode($requete->corps(), true, 512, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            return $this->erreurApi('Requête JSON invalide.', 400);
        }
        if (!is_array($donnees)) {
            return $this->erreurApi('Requête invalide.', 400);
        }
        $set = is_array($donnees['set'] ?? null) ? $donnees['set'] : [];
        $secrets = [];
        $champsSecrets = ['screenscraper.devid', 'screenscraper.devpassword', 'screenscraper.password', 'igdb.client_id', 'igdb.client_secret', 'traduction.deepl_key'];
        foreach ($champsSecrets as $champ) {
            if (isset($set[$champ]) && is_string($set[$champ]) && '' !== trim($set[$champ])) {
                $secrets[$champ] = $set[$champ];
            }
            unset($set[$champ]);
        }
        foreach (is_array($donnees['clear'] ?? null) ? $donnees['clear'] : [] as $champ) {
            if (is_string($champ) && in_array($champ, $champsSecrets, true)) {
                $secrets[$champ] = '';
            }
        }
        try {
            $this->reglages->enregistrerSecrets($secrets, $this->utilisateur($requete));
        } catch (\InvalidArgumentException $e) {
            return $this->erreurApi($e->getMessage(), 422);
        }
        $champsLisibles = ['screenscraper.user', 'traduction.mode'];
        $set = array_intersect_key($set, array_flip($champsLisibles));
        $clear = is_array($donnees['clear'] ?? null) ? array_values(array_intersect($donnees['clear'], $champsLisibles)) : [];

        return $this->executerWorker('scrap-config-save', ['set' => $set, 'clear' => $clear]);
    }

    public function apiScrapTest(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'scrap-test', false);
    }

    public function reglages(Request $requete): Response
    {
        $path = $requete->query('browse');
        if (is_string($path)) {
            return $this->privee(Response::json($this->sauvegardes->parcourir($path)));
        }
        return $this->pageReglages($requete, [], 200);
    }

    public function enregistrer(Request $requete): Response
    {
        $hote = $requete->post('hote');
        $hote = is_string($hote) ? $hote : '';
        $racine = $requete->post('racine_roms');
        $racine = is_string($racine) ? $racine : '';
        $edition = '1' === $requete->post('edition');
        if ('1' === $requete->post('rom_roots_ready')) {
            $roots = $requete->post('rom_roots', []);
            if (!is_array($roots)) {
                return $this->pageReglages($requete, ['Liste de dossiers ROM invalide.'], 422);
            }
            $errors = $this->reglages->enregistrerRacinesRoms($roots, $this->utilisateur($requete));
            if ([] !== $errors) {
                return $this->pageReglages($requete, $errors, 422);
            }
            $racine = $this->reglages->racineRoms();
        }
        $racinesSauvegardes = $this->reglages->racinesSauvegardes();
        if ('1' === $requete->post('roots_ready')) {
            $roots = $requete->post('roots', []);
            if (!is_array($roots) || count($roots) > 100 || array_filter($roots, 'is_string') !== $roots) {
                return $this->pageReglages($requete, ['Liste de dossiers invalide ou trop longue.'], 422);
            }
            $previous = $racinesSauvegardes;
            $racinesSauvegardes = [];
            foreach (array_values(array_unique($roots)) as $i => $path) {
                $key = array_search($path, $previous, true);
                $racinesSauvegardes[(false === $key ? 'auto' : explode(':', $key)[0]).':'.$i] = $path;
            }
            $erreurs = $this->reglages->enregistrerRacinesSauvegardes($racinesSauvegardes, $this->utilisateur($requete));
            return [] === $erreurs
                ? $this->rediriger($requete, '/admin/gaming#sauvegardes-switch', 'gaming.messages.enregistre')
                : $this->pageReglages($requete, $erreurs, 422);
        }
        $source = $requete->post('source');
        $source = is_string($source) ? $source : '';
        if ('local' === $source) {
            $hote = $this->reglages->hote();
        } else {
            $racine = $this->reglages->racineRoms();
            $edition = $this->reglages->editionActive();
        }
        $erreurs = in_array($source, ['local', 'recalbox'], true)
            ? [] : ['source' => 'Choisissez une source de ludothèque valide.'];
        if ([] === $erreurs) {
            $erreurs = $this->reglages->enregistrer($hote, $racine, $edition, $this->utilisateur($requete));
        }
        if ([] === $erreurs) {
            $this->reglages->enregistrerSource($source, $this->utilisateur($requete));
        }

        return [] === $erreurs
            ? $this->rediriger($requete, '/admin/gaming', 'gaming.messages.enregistre')
            : $this->pageReglages($requete, $erreurs, 422, $hote, $racine, $edition, $source);
    }

    /** @param array<string, string> $erreurs */
    private function pageReglages(Request $requete, array $erreurs, int $statut, ?string $hote = null, ?string $racine = null, ?bool $edition = null, ?string $source = null): Response
    {
        return $this->vues->reponse('@gaming/reglages.html.twig', [
            'hote' => $hote ?? $this->reglages->hote(),
            'racine_roms' => $racine ?? $this->reglages->racineRoms(),
            'racines_roms' => $this->reglages->racinesRoms(),
            'edition' => $edition ?? $this->reglages->editionActive(),
            'source' => $source ?? $this->reglages->source(),
            'racines_sauvegardes' => $this->reglages->racinesSauvegardes(),
            'counts' => array_map($this->sauvegardes->compter(...), array_keys($this->reglages->racinesSauvegardes()), array_values($this->reglages->racinesSauvegardes())),
            'erreurs' => $erreurs,
        ], $requete, $statut);
    }

    private function asset(string $nom, string $type): Response
    {
        $chemin = dirname(__DIR__, 2).'/assets/'.$nom;
        $contenu = file_get_contents($chemin);

        return $this->privee(new Response(false === $contenu ? '' : $contenu, 200, ['Content-Type' => $type]));
    }

    private function apiWorkerJson(Request $requete, string $operation, bool $editer, bool $reprise = false): Response
    {
        try {
            $donnees = json_decode($requete->corps(), true, 512, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            return $this->erreurApi('Requête JSON invalide.', 400);
        }
        if (!is_array($donnees)) {
            return $this->erreurApi('Requête invalide.', 400);
        }
        if (in_array($operation, ['scrap-translate', 'scrap-unmatched', 'scrap-estimate', 'scrap-start', 'scrap-override'], true)) {
            $donnees['root_paths'] = $this->reglages->racinesRoms();
        }
        if ($editer && !$this->editionDisponible()) {
            return $this->erreurApi('Mode édition désactivé ou dossier ROM non accessible en écriture.', 403);
        }
        if (!$editer && 'scrap-systems-refresh' !== $operation && !$this->scrapDisponible()) {
            return $this->erreurApi('Le scraping nécessite la source locale et un dossier ROM accessible en écriture.', 403);
        }
        if ($reprise) {
            $donnees['items'] = [$donnees];
        }
        return $this->executerWorker($operation, $donnees);
    }

    /** @param array<string, mixed> $parametres */
    private function apiWorker(Request $requete, string $operation, array $parametres, bool $editer): Response
    {
        if ('scrap-unmatched' === $operation) {
            $parametres['root_paths'] = $this->reglages->racinesRoms();
        }
        if ($editer && !$this->editionDisponible()) {
            return $this->erreurApi('Mode édition désactivé ou dossier ROM non accessible en écriture.', 403);
        }
        if (!$editer && !$this->scrapDisponible()) {
            return $this->privee(Response::json(['ok' => false, 'error' => 'Le scraping nécessite la source locale et un dossier ROM accessible en écriture.'], 403));
        }

        return $this->executerWorker($operation, $parametres);
    }

    /** @param array<string, mixed> $parametres */
    private function executerWorker(string $operation, array $parametres): Response
    {
        try {
            $racine = 'systems-info' === $operation ? '' : $this->reglages->racineRoms();
            if (is_string($parametres['system'] ?? null) && preg_match('/^@(\d+)\|(.*)$/D', $parametres['system'], $parts)) {
                $racines = $this->reglages->racinesRoms();
                $index = (int) $parts[1];
                if (!isset($racines[$index]) || '' === $parts[2]) {
                    throw new RuntimeException('Source ROM invalide.');
                }
                $racine = $racines[$index];
                $parametres['system'] = $parts[2];
                if (is_array($parametres['items'] ?? null)) foreach ($parametres['items'] as &$item) {
                    if (!is_array($item) || !is_string($item['system'] ?? null)) {
                        continue;
                    }
                    if (preg_match('/^@(\d+)\|(.*)$/D', $item['system'], $itemParts)) {
                        if ((int) $itemParts[1] !== $index || '' === $itemParts[2]) {
                            throw new RuntimeException('Les jeux sélectionnés proviennent de plusieurs sources ROM.');
                        }
                        $item['system'] = $itemParts[2];
                    }
                }
                unset($item);
            }
            $resultat = $this->worker->appeler($operation, $racine, $parametres);

            return $this->privee(Response::json($resultat, ($resultat['ok'] ?? false) ? 200 : 422));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 503);
        }
    }

    private function editionDisponible(): bool
    {
        return 'local' === $this->reglages->source() && $this->reglages->editionActive()
            && $this->racinesRomsEcritables();
    }

    private function scrapDisponible(): bool
    {
        return 'local' === $this->reglages->source() && $this->racinesRomsEcritables();
    }

    private function racinesRomsEcritables(): bool
    {
        $racines = $this->reglages->racinesRoms();

        return [] !== $racines && count(array_filter($racines, 'is_writable')) === count($racines);
    }

    private function erreurApi(string $message, int $statut): Response
    {
        return $this->privee(Response::json(['ok' => false, 'error' => $message], $statut));
    }

    private function privee(Response $reponse): Response
    {
        return $reponse->avecEntete('Cache-Control', 'private, no-store')
            ->avecEntete('X-Content-Type-Options', 'nosniff');
    }
}
