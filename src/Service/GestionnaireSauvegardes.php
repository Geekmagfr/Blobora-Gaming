<?php

declare(strict_types=1);

namespace Geekmagfr\BloboraGaming\Service;

use Blobora\Core\Service\StockageModuleService;
use RuntimeException;

/** Inventaire de métadonnées des sauvegardes Switch, sans copie ni modification des sources. */
final class GestionnaireSauvegardes
{
    private const FORMATS = ['nx2apple' => 'NX2Apple', 'nxnative' => 'nxnative', 'nxplay' => 'NX Play'];

    public function __construct(
        private readonly ReglagesGaming $reglages,
        private readonly StockageModuleService $stockage,
        private readonly BibliothequeLocale $bibliotheque,
        private readonly WorkerGaming $worker,
    ) {
    }

    public static function autorise(string $path): bool
    {
        return !str_contains($path, "\0") && preg_match('~^/(mnt|media)/.+~D', $path)
            && realpath($path) === $path && is_dir($path) && is_readable($path);
    }

    private function sources(array $roots): iterable
    {
        foreach ($roots as $key => $path) {
            $format = explode(':', (string) $key)[0];
            if ('auto' !== $format) {
                yield [$format, $path];
                continue;
            }
            if ('save' === basename($path) || $this->dossierReel($path.'/save')) {
                yield ['nx2apple', $path];
            }
            yield ['nxnative', $path];
            yield ['nxplay', $path];
        }
    }

    public function compter(string $key, string $path): ?int
    {
        if (!is_dir($path) || !is_readable($path)) {
            return null;
        }
        $ids = [];
        try {
            foreach ($this->sources([$key => $path]) as [$format, $root]) {
                foreach ($this->repertoiresSauvegarde($format, $root) as $entry) {
                    $ids[$entry['title_id']] = true;
                }
            }
        } catch (RuntimeException) {
            return null;
        }
        return count($ids);
    }

    public function parcourir(string $path): array
    {
        if ('' === $path) {
            return ['dirs' => array_values(array_filter(['/mnt', '/media'], 'is_dir'))];
        }
        if (!in_array($path, ['/mnt', '/media'], true) && !self::autorise($path)) {
            return ['error' => 'Dossier inaccessible.'];
        }
        $dirs = [];
        foreach (@scandir($path) ?: [] as $name) {
            if (!str_starts_with($name, '.') && self::autorise($path.'/'.$name)) {
                $dirs[] = $path.'/'.$name;
            }
        }
        return ['dirs' => $dirs, 'count' => self::autorise($path) ? $this->compter('auto', $path) : null];
    }

    private function recenser(): array
    {
        $entrees = [];
        $vus = [];
        $warnings = [];
        foreach ($this->sources($this->reglages->racinesSauvegardes()) as [$format, $racine]) {
            if (!isset(self::FORMATS[$format])) {
                continue;
            }
            $reel = realpath($racine);
            if (false === $reel || !is_dir($reel) || !is_readable($reel)) {
                $warnings[] = self::FORMATS[$format].' : racine absente ou inaccessible.';
                continue;
            }
            try {
                foreach ($this->repertoiresSauvegarde($format, $reel) as $entree) {
                    $cle = $entree['title_id'].'|'.implode('|', array_map(static fn (string $path): string => realpath($path) ?: $path, $entree['scan_paths']));
                    if (isset($vus[$cle])) {
                        continue;
                    }
                    $vus[$cle] = true;
                    $entree['format'] = $format;
                    $entrees[] = $entree;
                }
            } catch (RuntimeException $e) {
                $warnings[] = self::FORMATS[$format].' : '.$e->getMessage();
            }
        }
        return [$entrees, $warnings];
    }

    private function contientFichier(string $dossier, int $niveau = 0): bool
    {
        foreach ($this->enfants($dossier) as $nom => $chemin) {
            if (str_starts_with((string) $nom, '.')) {
                continue;
            }
            if (is_file($chemin) || (is_dir($chemin) && $niveau < 6 && $this->contientFichier($chemin, $niveau + 1))) {
                return true;
            }
        }
        return false;
    }

    public function presence(bool $local): array
    {
        [$entrees, $warnings] = $this->recenser();
        $ids = [];
        foreach ($entrees as $entree) {
            foreach ($entree['scan_paths'] as $path) {
                try {
                    if ($this->contientFichier($path)) {
                        $ids[$entree['title_id']] = true;
                        break;
                    }
                } catch (RuntimeException $e) {
                    $warnings[] = $e->getMessage();
                }
            }
        }
        $paths = [];
        if ($local) {
            foreach ($this->reglages->racinesRoms() as $index => $root) {
                try {
                    foreach ($this->worker->appeler('rom-catalog', $root, ['root_index' => $index])['paths'] ?? [] as $path => $id) {
                        $paths['@'.$index.'|'.$path] = $id;
                    }
                } catch (RuntimeException) {
                    // Les identifiants explicites des fichiers et des gamelists restent utilisables.
                }
            }
        }
        return ['ok' => true, 'ids' => array_map('strval', array_keys($ids)), 'paths' => $paths,
            'complete' => !$warnings && [] !== $this->reglages->racinesSauvegardes()];
    }

    /** @return array{ok: bool, items: list<array<string, mixed>>, scanned_at: string, warnings: list<string>} */
    public function inventorier(): array
    {
        $items = [];
        [$entrees, $warnings] = $this->recenser();
        $titleDb = [];
        $titleDbDisponible = false;
        if ([] !== $entrees) {
            try {
                $recherche = $this->worker->appeler('saves-titledb-lookup', '', ['ids' => array_values(array_unique(array_column($entrees, 'title_id')))]);
                $titleDb = is_array($recherche['items'] ?? null) ? $recherche['items'] : [];
                $titleDbDisponible = true === ($recherche['available'] ?? false);
            } catch (RuntimeException $e) {
                $warnings[] = 'TitleDB : '.$e->getMessage();
            }
        }
        $roms = [];
        if ($entrees) {
            foreach ($this->reglages->racinesRoms() as $index => $root) {
                try {
                    $catalogue = $this->worker->appeler('rom-catalog', $root, [
                        'ids' => array_values(array_unique(array_column($entrees, 'title_id'))),
                        'root_index' => $index,
                    ]);
                    if (empty($catalogue['ok'])) {
                        throw new RuntimeException($catalogue['error'] ?? 'Catalogue ROM indisponible.');
                    }
                    $roms += $catalogue['items'];
                } catch (RuntimeException $e) {
                    $warnings[] = 'ROM : '.$e->getMessage();
                }
            }
        }
        $fiches = [];
        foreach ($entrees as $entree) {
            $id = $entree['title_id'];
            $fiches[$id] ??= $this->fusionner($this->bibliotheque->jeuParTitleId($id) ?? [], $roms[$id] ?? [],
                $titleDb[$id] ?? [], $this->reglages->identification($id));
            $jeu = $fiches[$id] ?: null;
            $item = $this->resume($entree['format'], $entree['title_id'], $entree['save_path'], $entree['profiles'], $entree['scan_paths'], is_array($jeu) ? $jeu : null, $titleDbDisponible);
            $item['_reader_paths'] = $entree['scan_paths'];
            $items[] = $item;
        }
        usort($items, static fn (array $a, array $b): int => strcasecmp((string) $a['title_id'], (string) $b['title_id']));
        $resultat = ['ok' => true, 'items' => $items, 'scanned_at' => gmdate(DATE_ATOM), 'warnings' => $warnings];
        $this->enregistrerIndex($resultat);
        foreach ($resultat['items'] as &$item) {
            unset($item['_reader_paths']);
        }
        unset($item);

        return $resultat;
    }

    private function fusionner(array $xml, array $rom, array $db, array $choix): array
    {
        $sources = [$xml, $rom, $db, $choix];
        $fiche = [];
        foreach ($sources as $source) {
            if (!empty($source['name']) && !isset($fiche['name'])) {
                $fiche['source'] = $source['source'];
            }
            if (!empty($source['cover']) && !isset($fiche['cover'])) {
                $fiche['cover_source'] = $source['source'];
            }
            unset($source['source']);
            $fiche += array_filter($source, static fn ($v) => !in_array($v, ['', null, []], true));
        }
        if ($choix) {
            $fiche['association'] = $choix['source'];
        }
        return $fiche;
    }

    public function chercherIgdb(string $id, string $nom): array
    {
        $resultat = $this->worker->appeler('scrap-identify', '', [
            'name' => $nom, 'platform' => str_starts_with($id, '04') ? 'Nintendo Switch 2' : 'Nintendo Switch',
        ]);
        if (empty($resultat['ok'])) {
            throw new RuntimeException($resultat['error'] ?? 'IGDB indisponible.');
        }
        return $resultat['game'];
    }

    /** @return array<string, mixed>|null */
    public function detail(string $reference): ?array
    {
        if (!preg_match('/^[a-f0-9]{64}$/', $reference)) {
            return null;
        }
        $chemin = $this->cheminIndex();
        if (null === $chemin || !is_file($chemin)) {
            return null;
        }
        $index = json_decode((string) file_get_contents($chemin), true);
        if (!is_array($index) || !is_array($index['items'] ?? null)) {
            return null;
        }
        foreach ($index['items'] as $item) {
            if (is_array($item) && hash_equals((string) ($item['id'] ?? ''), $reference)) {
                    unset($item['_reader_paths']);
                return $item;
            }
        }

        return null;
    }

    /** @return array<string, mixed> */
    public function lireProgression(string $reference): array
    {
        if (!preg_match('/^[a-f0-9]{64}$/', $reference)) {
            return ['ok' => true, 'status' => 'not_decoded', 'fields' => [], 'slots' => []];
        }
        $chemin = $this->cheminIndex();
        if (null === $chemin || !is_file($chemin)) {
            return ['ok' => true, 'status' => 'not_decoded', 'fields' => [], 'slots' => []];
        }
        $index = json_decode((string) file_get_contents($chemin), true);
        if (!is_array($index) || !is_array($index['items'] ?? null)) {
            return ['ok' => true, 'status' => 'not_decoded', 'fields' => [], 'slots' => []];
        }
        foreach ($index['items'] as $item) {
            if (!is_array($item) || !hash_equals((string) ($item['id'] ?? ''), $reference)) {
                continue;
            }
            $paths = array_values(array_filter($item['_reader_paths'] ?? [], 'is_string'));
            if ([] === $paths) {
                return ['ok' => true, 'status' => 'not_decoded', 'fields' => [], 'slots' => []];
            }

            return $this->worker->appeler('saves-read-progress', '', [
                'title_id' => $item['title_id'] ?? '',
                'paths' => $paths,
            ]);
        }

        return ['ok' => true, 'status' => 'not_decoded', 'fields' => [], 'slots' => []];
    }

    /** @return array<string, mixed> */
    public function synchroniserTitleDb(): array
    {
        $inventaire = $this->inventorier();
        $ids = array_values(array_unique(array_column($inventaire['items'], 'title_id')));
        $synchronisation = $this->worker->appeler('saves-titledb-sync', '', ['ids' => $ids]);
        $actualise = $this->inventorier();

        return ['ok' => true, 'title_count' => $synchronisation['title_count'] ?? null,
            'matched' => count($synchronisation['items'] ?? []), 'inventory' => $actualise];
    }

    /** @return list<array{title_id: string, save_path: string, profiles: list<string>, scan_paths: list<string>}> */
    private function repertoiresSauvegarde(string $format, string $racine): array
    {
        $resultat = [];
        if ('nx2apple' === $format) {
            $base = basename($racine);
            if ('save' === $base) {
                $titre = basename(dirname($racine));
                if (preg_match('/^[0-9a-f]{16}$/i', (string) $titre) && $this->dossierReel($racine)) {
                    $resultat[] = ['title_id' => strtoupper((string) $titre), 'save_path' => $racine, 'profiles' => ['Principal'], 'scan_paths' => [$racine]];
                } else {
                    $this->ajouterDossiersTitre($resultat, $racine);
                }
            } elseif ($this->dossierReel($racine.'/save')) {
                $this->ajouterDossiersTitre($resultat, $racine.'/save');
            } else {
                foreach ($this->enfants($racine) as $nom => $chemin) {
                    if (preg_match('/^[0-9a-f]{16}$/i', (string) $nom) && $this->dossierReel($chemin.'/save')) {
                        $resultat[] = ['title_id' => strtoupper((string) $nom), 'save_path' => $chemin.'/save', 'profiles' => ['Principal'], 'scan_paths' => [$chemin.'/save']];
                    }
                }
            }
        } elseif ('nxnative' === $format) {
            if (preg_match('/^[0-9a-f]{16}$/i', basename($racine))) {
                $this->ajouterDossierNxnative($resultat, basename($racine), $racine);
            } else {
                foreach ($this->enfants($racine) as $nom => $chemin) {
                    if (preg_match('/^[0-9a-f]{16}$/i', (string) $nom) && is_dir($chemin)) {
                        $this->ajouterDossierNxnative($resultat, (string) $nom, $chemin);
                    }
                }
            }
        } else {
            $candidats = [];
            if (preg_match('/^([0-9a-f]{16})_build$/i', basename($racine), $match)) {
                $candidats[$match[1]] = $racine;
            } else {
                foreach ($this->enfants($racine) as $nom => $chemin) {
                    if (preg_match('/^([0-9a-f]{16})_build$/i', $nom, $match) && is_dir($chemin)) {
                        $candidats[$match[1]] = $chemin;
                    }
                }
            }
            foreach ($candidats as $titre => $build) {
                $save = $build.'/run/save';
                if ($this->dossierReel($build.'/run') && $this->dossierReel($save)) {
                    $resultat[] = ['title_id' => strtoupper((string) $titre), 'save_path' => $save, 'profiles' => ['Principal'], 'scan_paths' => [$save]];
                }
            }
        }

        return $resultat;
    }

    /** @param list<array{title_id: string, save_path: string, profiles: list<string>, scan_paths: list<string>}> $resultat */
    private function ajouterDossiersTitre(array &$resultat, string $saveRoot): void
    {
        foreach ($this->enfants($saveRoot) as $titre => $chemin) {
            if (preg_match('/^[0-9a-f]{16}$/i', (string) $titre) && is_dir($chemin) && !$this->estLien($chemin)) {
                $resultat[] = ['title_id' => strtoupper((string) $titre), 'save_path' => $chemin, 'profiles' => ['Principal'], 'scan_paths' => [$chemin]];
            }
        }
    }

    /** @param list<array{title_id: string, save_path: string, profiles: list<string>, scan_paths: list<string>}> $resultat */
    private function ajouterDossierNxnative(array &$resultat, string $titre, string $dossierTitre): void
    {
        $profils = [];
        $chemins = [];
        foreach (['save' => 'Utilisateur 1', 'save_user2' => 'Utilisateur 2', 'save_user3' => 'Utilisateur 3', 'save_user4' => 'Utilisateur 4', 'save_user5' => 'Utilisateur 5', 'save_user6' => 'Utilisateur 6', 'save_user7' => 'Utilisateur 7', 'save_user8' => 'Utilisateur 8'] as $nom => $libelle) {
            if ($this->dossierReel($dossierTitre.'/'.$nom)) {
                $profils[] = $libelle;
                $chemins[] = $dossierTitre.'/'.$nom;
            }
        }
        if ($this->dossierReel($dossierTitre.'/save_device')) {
            $profils[] = 'Données appareil partagées';
            $chemins[] = $dossierTitre.'/save_device';
        }
        if ([] !== $profils) {
            $resultat[] = ['title_id' => strtoupper((string) $titre), 'save_path' => $dossierTitre, 'profiles' => $profils, 'scan_paths' => $chemins];
        }
    }

    /** @return array<string, string> */
    private function enfants(string $dossier): array
    {
        $resultat = [];
        $noms = @scandir($dossier);
        if (false === $noms) {
            throw new RuntimeException('impossible de lire le dossier configuré.');
        }
        foreach ($noms as $nom) {
            if ('.' === $nom || '..' === $nom) {
                continue;
            }
            $chemin = $dossier.'/'.$nom;
            if (!$this->estLien($chemin)) {
                $resultat[$nom] = $chemin;
            }
        }

        return $resultat;
    }

    /** @param list<string> $profils @param list<string> $chemins @return array<string, mixed> */
    private function resume(string $format, string $titre, string $dossier, array $profils, array $chemins, ?array $jeu, bool $titleDbDisponible): array
    {
        $stats = ['files' => 0, 'bytes' => 0, 'latest' => null];
        foreach ($chemins as $chemin) {
            if ($this->dossierReel($chemin)) {
                $this->mesurer($chemin, 0, $stats);
            }
        }
        $id = hash('sha256', $format.'|'.$titre.'|'.$dossier);
        if (in_array($jeu['cover_source'] ?? '', ['titledb', 'scraper'], true)) {
            $jeu['cover_url'] = $jeu['cover'];
            $jeu['cover'] = '/gaming/api/saves/cover?id='.$id;
        }
        if (!empty($jeu['screenshot'])) {
            $jeu['pics'][] = '/gaming/api/saves/cover?id='.$id.'&shot=1';
        }

        return [
            'id' => $id,
            'save_path' => $dossier,
            'format' => self::FORMATS[$format],
            'title_id' => $titre,
            'profiles' => $profils,
            'file_count' => $stats['files'],
            'size_bytes' => $stats['bytes'],
            'modified_at' => $stats['latest'] ? gmdate(DATE_ATOM, $stats['latest']) : null,
            'progression_status' => in_array(strtoupper((string) $titre), ['01007EF00011E000', '0100F2C0115B6000'], true) ? 'reader_available' : 'not_decoded',
            'metadata_status' => $jeu['source'] ?? ($titleDbDisponible ? 'scrape_suggested' : 'title_db_required'),
            'titledb_available' => $titleDbDisponible,
            'game' => $jeu,
            'save_data_stored' => false,
        ];
    }

    /** @return array{contenu: string, type: string}|null */
    public function couverture(string $reference, bool $shot = false): ?array
    {
        $item = $this->detail($reference);
        $url = $item['game'][$shot ? 'screenshot' : 'cover_url'] ?? '';
        if ('' === $url) {
            return null;
        }
        $titleId = strtoupper(substr(hash('sha256', $url), 0, 16));
        $dossier = $this->stockage->dossier('gaming', 'runtime/cache/title-covers', true);
        if (null === $dossier || !preg_match('/^[0-9A-F]{16}$/', $titleId)) {
            return null;
        }
        $fichier = $dossier.'/'.$titleId.'.img';
        $typeFile = $dossier.'/'.$titleId.'.type';
        if (!is_file($fichier) || !is_readable($fichier) || !is_file($typeFile)) {
            $this->worker->appeler('saves-titledb-cover', '', [
                'title_id' => $titleId,
                'url' => $url,
            ]);
        }
        if (!is_file($fichier) || !is_readable($fichier) || filesize($fichier) > 5 * 1024 * 1024) {
            return null;
        }
        $type = trim((string) file_get_contents($typeFile));
        if (!in_array($type, ['image/jpeg', 'image/png', 'image/webp'], true)) {
            return null;
        }

        return ['contenu' => (string) file_get_contents($fichier), 'type' => $type];
    }

    /** @param array{files: int, bytes: int, latest: ?int} $stats */
    private function mesurer(string $dossier, int $profondeur, array &$stats): void
    {
        if ($profondeur > 6 || $stats['files'] >= 20000) {
            return;
        }
        foreach ($this->enfants($dossier) as $chemin) {
            if (is_dir($chemin)) {
                $this->mesurer($chemin, $profondeur + 1, $stats);
            } elseif (is_file($chemin)) {
                ++$stats['files'];
                $taille = @filesize($chemin);
                $date = @filemtime($chemin);
                if (false !== $taille) {
                    $stats['bytes'] += $taille;
                }
                if (false !== $date && (null === $stats['latest'] || $date > $stats['latest'])) {
                    $stats['latest'] = $date;
                }
            }
            if ($stats['files'] >= 20000) {
                return;
            }
        }
    }

    private function dossierReel(string $chemin): bool
    {
        return is_dir($chemin) && !$this->estLien($chemin) && is_readable($chemin);
    }

    private function estLien(string $chemin): bool
    {
        return is_link($chemin);
    }

    /** @param array<string, mixed> $index */
    private function enregistrerIndex(array $index): void
    {
        $chemin = $this->cheminIndex(true);
        if (null === $chemin) {
            throw new RuntimeException('Le stockage privé de l’inventaire est indisponible.');
        }
        $json = json_encode($index, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
        $temp = $chemin.'.'.bin2hex(random_bytes(6)).'.tmp';
        if (false === file_put_contents($temp, $json, LOCK_EX)) {
            @unlink($temp);
            throw new RuntimeException('Impossible d’enregistrer l’index privé des sauvegardes.');
        }
        @chmod($temp, 0600);
        if (!rename($temp, $chemin)) {
            @unlink($temp);
            throw new RuntimeException('Impossible d’enregistrer l’index privé des sauvegardes.');
        }
    }

    private function cheminIndex(bool $creer = false): ?string
    {
        $dossier = $this->stockage->dossier('gaming', 'saves', $creer);

        return null === $dossier ? null : $dossier.'/index.json';
    }
}
