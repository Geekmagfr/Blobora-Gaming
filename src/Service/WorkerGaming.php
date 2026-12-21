<?php

declare(strict_types=1);

namespace Geekmagfr\BloboraGaming\Service;

use Blobora\Core\Domain\Environnement\Effet;
use Blobora\Core\Kernel\GardeEnvironnement;
use Blobora\Core\Service\StockageModuleService;
use RuntimeException;

final class WorkerGaming
{
    public function __construct(private readonly StockageModuleService $stockage, private readonly ReglagesGaming $reglages, private readonly GardeEnvironnement $garde)
    {
    }

    /** @param array<string, mixed> $requete
     *  @return array<string, mixed>
     */
    public function appeler(string $operation, string $racineRoms, array $parametres = []): array
    {
        $dossierCache = $this->stockage->dossier('gaming', 'runtime/cache', true);
        $catalogueTitleDb = null === $dossierCache ? '' : $dossierCache.'/titledb-fr.sqlite';
        $titleDbPerime = '' === $catalogueTitleDb || !is_file($catalogueTitleDb) || filemtime($catalogueTitleDb) < time() - 7 * 24 * 60 * 60;
        $serviceExterne = in_array($operation, ['scrap-translate', 'scrap-identify', 'scrap-start', 'scrap-override', 'scrap-test', 'scrap-estimate'], true)
            || 'scrap-systems-refresh' === $operation
            || ('saves-titledb-sync' === $operation && $titleDbPerime)
            || 'saves-titledb-cover' === $operation;
        if ($serviceExterne
            && !(method_exists($this->garde, 'autoriseServiceExterne')
                ? $this->garde->autoriseServiceExterne('gaming')
                : $this->garde->autorise(Effet::ServiceExterne))) {
            throw new RuntimeException('Les services externes sont désactivés par la politique d’effets de cet environnement Portal.');
        }
        $python = $this->python();
        $runtime = $this->stockage->dossier('gaming', 'runtime', true);
        if (null === $runtime) {
            throw new RuntimeException('Le stockage du module Gaming est indisponible.');
        }
        $cache = $this->stockage->dossier('gaming', 'runtime/cache', true);
        $commande = [$python, dirname(__DIR__).'/Backend/worker.py'];
        $environnement = [
            'HOME' => $runtime,
            'XDG_CACHE_HOME' => $cache,
            'OMP_NUM_THREADS' => '2',
            'PYTHONUNBUFFERED' => '1',
            'PYTHONIOENCODING' => 'utf-8',
            'BLOBORA_GAMING_RUNTIME' => $runtime,
            'BLOBORA_GAMING_CONFIG' => $runtime.'/scraper.ini',
            'BLOBORA_GAMING_CACHE' => $cache,
            'BLOBORA_GAMING_SYSTEMS_INFO' => $runtime.'/systems-info.json',
            'BLOBORA_GAMING_SYSTEMS_MEDIA' => $runtime.'/systems-media',
        ];
        if (is_dir('/opt/argos-models')) {
            $environnement['ARGOS_PACKAGES_DIR'] = '/opt/argos-models';
            $environnement['ARGOS_CHUNK_TYPE'] = 'STANZA';
        }
        if (str_starts_with($operation, 'scrap-')) {
            foreach ($this->reglages->variablesSecretes() as $nom => $valeur) {
                $environnement[$nom] = $valeur;
            }
        }
        $tubes = [];
        $processus = @proc_open($commande, [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['pipe', 'w']], $tubes, dirname(__DIR__), $environnement);
        if (!is_resource($processus)) {
            throw new RuntimeException('Portal n’a pas pu démarrer le worker Gaming.');
        }
        $payload = json_encode(['op' => $operation, 'root' => $racineRoms, 'params' => $parametres], JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
        fwrite($tubes[0], $payload);
        fclose($tubes[0]);
        $sortie = stream_get_contents($tubes[1], 2_000_000);
        $erreur = stream_get_contents($tubes[2], 64_000);
        fclose($tubes[1]);
        fclose($tubes[2]);
        $code = proc_close($processus);
        $resultat = json_decode(is_string($sortie) ? $sortie : '', true);
        if (0 !== $code || !is_array($resultat)) {
            throw new RuntimeException('Le worker Gaming a échoué'.('' !== trim((string) $erreur) ? ' : '.mb_substr(trim($erreur), -300) : '.'));
        }

        return $resultat;
    }

    private function python(): string
    {
        foreach (['/opt/argos/bin/python3', '/usr/bin/python3', '/usr/local/bin/python3'] as $candidat) {
            if (is_executable($candidat)) {
                return $candidat;
            }
        }

        throw new RuntimeException('Le module Gaming requiert Python 3 dans l’environnement Portal.');
    }
}
