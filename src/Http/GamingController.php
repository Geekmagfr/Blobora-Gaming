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

    public function sauvegardes(Request $requete): Response
    {
        return $this->vues->reponse('@gaming/sauvegardes.html.twig', [], $requete);
    }

    public function apiSauvegardes(Request $requete): Response
    {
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
            $image = $this->sauvegardes->couverture($reference);
            if (null === $image) {
                return $this->erreurApi('Jaquette TitleDB indisponible.', 404);
            }

            return $this->privee(new Response($image['contenu'], 200, [
                'Content-Type' => $image['type'], 'X-Content-Type-Options' => 'nosniff',
            ]));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 503);
        }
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

    public function feuilleStyle(Request $requete): Response
    {
        return $this->asset('app.css', 'text/css; charset=utf-8');
    }

    public function javascriptReglages(Request $requete): Response
    {
        return $this->asset('settings.js', 'text/javascript; charset=utf-8');
    }

    public function apiReglages(Request $requete): Response
    {
        return $this->privee(Response::json([
            'ok' => true,
            'edit' => $this->reglages->editionActive() && 'local' === $this->reglages->source()
                && '' !== $this->reglages->racineRoms() && is_writable($this->reglages->racineRoms()),
            'source' => $this->reglages->source(),
            'start_mode' => 'classic',
            'recalbox' => ['host' => $this->reglages->hote()],
            'can_write' => '' !== $this->reglages->racineRoms() && is_writable($this->reglages->racineRoms()),
        ]));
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
        if ('local' === $this->reglages->source()) {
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
        if ('local' === $this->reglages->source()) {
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
            $resultat = $this->worker->appeler('edit-upload', $this->reglages->racineRoms(), $params);

            return $this->privee(Response::json($resultat, ($resultat['ok'] ?? false) ? 200 : 422));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 500);
        } finally {
            @unlink($temp);
        }
    }

    public function apiScrapStart(Request $requete): Response
    {
        return $this->apiWorkerJson($requete, 'scrap-start', false);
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
        return $this->pageReglages($requete, [], 200);
    }

    public function enregistrer(Request $requete): Response
    {
        $hote = $requete->post('hote');
        $hote = is_string($hote) ? $hote : '';
        $racine = $requete->post('racine_roms');
        $racine = is_string($racine) ? $racine : '';
        $edition = '1' === $requete->post('edition');
        $racinesSauvegardes = [];
        foreach (['nx2apple', 'nxnative', 'nxplay'] as $format) {
            $valeur = $requete->post('saves_'.$format, '');
            $racinesSauvegardes[$format] = is_string($valeur) ? $valeur : '';
        }
        $source = $requete->post('source');
        $source = is_string($source) ? $source : '';
        $erreurs = in_array($source, ['local', 'recalbox'], true)
            ? [] : ['source' => 'Choisissez une source de ludothèque valide.'];
        if ([] === $erreurs) {
            $erreurs = $this->reglages->enregistrer($hote, $racine, $edition, $this->utilisateur($requete));
        }
        if ([] === $erreurs) {
            $erreurs = $this->reglages->enregistrerRacinesSauvegardes($racinesSauvegardes, $this->utilisateur($requete));
        }
        if ([] === $erreurs) {
            $this->reglages->enregistrerSource($source, $this->utilisateur($requete));
        }

        return [] === $erreurs
            ? $this->rediriger($requete, '/admin/gaming', 'gaming.messages.enregistre')
            : $this->pageReglages($requete, $erreurs, 422, $hote, $racine, $edition, $racinesSauvegardes);
    }

    /** @param array<string, string> $erreurs */
    private function pageReglages(Request $requete, array $erreurs, int $statut, ?string $hote = null, ?string $racine = null, ?bool $edition = null, ?array $racinesSauvegardes = null): Response
    {
        return $this->vues->reponse('@gaming/reglages.html.twig', [
            'hote' => $hote ?? $this->reglages->hote(),
            'racine_roms' => $racine ?? $this->reglages->racineRoms(),
            'edition' => $edition ?? $this->reglages->editionActive(),
            'source' => $this->reglages->source(),
            'racines_sauvegardes' => $racinesSauvegardes ?? $this->reglages->racinesSauvegardes(),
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
        if ($editer && !$this->editionDisponible()) {
            return $this->erreurApi('Mode édition désactivé ou dossier ROM non accessible en écriture.', 403);
        }
        if (!$editer && !$this->scrapDisponible()) {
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
            $resultat = $this->worker->appeler($operation, $this->reglages->racineRoms(), $parametres);

            return $this->privee(Response::json($resultat, ($resultat['ok'] ?? false) ? 200 : 422));
        } catch (RuntimeException $e) {
            return $this->erreurApi($e->getMessage(), 503);
        }
    }

    private function editionDisponible(): bool
    {
        return 'local' === $this->reglages->source() && $this->reglages->editionActive()
            && '' !== $this->reglages->racineRoms() && is_writable($this->reglages->racineRoms());
    }

    private function scrapDisponible(): bool
    {
        return 'local' === $this->reglages->source() && '' !== $this->reglages->racineRoms()
            && is_writable($this->reglages->racineRoms());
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
