<?php

declare(strict_types=1);

namespace Geekmagfr\BloboraGaming\Service;

use RuntimeException;

final class BibliothequeLocale
{
    private const EXTENSIONS_EXCLUES = ['.xml', '.txt', '.pdf', '.jpg', '.jpeg', '.png', '.gif', '.webp', '.mp4', '.webm', '.mkv', '.avi', '.m4v', '.zip', '.7z', '.tar', '.gz', '.cue', '.nfo'];

    public function __construct(private readonly ReglagesGaming $reglages)
    {
    }

    /** @return array<string, mixed> */
    public function systemes(): array
    {
        $catalogue = $this->catalogue();
        $systemes = [];
        foreach ($this->racines() as $index => $racine) {
        foreach (new \DirectoryIterator($racine) as $dossier) {
            if (!$dossier->isDir() || $dossier->isDot() || str_starts_with($dossier->getFilename(), '.')) {
                continue;
            }
            $id = $dossier->getFilename();
            $entree = $catalogue[strtolower($id)] ?? null;
            if (null === $entree) {
                continue;
            }
            $nombre = count($this->roms($dossier->getPathname(), $entree['extensions']));
            $systemes[] = [
                'id' => '@'.$index.'|'.$id, 'folder' => '@'.$index.'|'.$id, 'name' => $entree['name'],
                'aliases' => $entree['aliases'], 'games' => $nombre, 'source' => $index + 1,
                'ext' => $entree['extensions'], 'custom' => false,
            ];
        }
        }

        return ['systems' => $systemes];
    }

    /** @return array<string, mixed> */
    public function bibliotheque(): array
    {
        $catalogue = $this->catalogue();
        $systemes = [];
        foreach ($this->racines() as $index => $racine) {
        foreach (new \DirectoryIterator($racine) as $dossier) {
            if (!$dossier->isDir() || $dossier->isDot() || str_starts_with($dossier->getFilename(), '.')) {
                continue;
            }
            $id = $dossier->getFilename();
            $entree = $catalogue[strtolower($id)] ?? null;
            if (null === $entree) {
                continue;
            }
            $virtual = '@'.$index.'|'.$id;
            $gamelist = $dossier->getPathname().'/gamelist.xml';
            if (is_file($gamelist)) {
                $systemes[] = ['id' => $virtual, 'base' => '/gaming/api/local/file?'.http_build_query(['system' => $virtual, 'path' => '']) , 'scraped' => true];
                continue;
            }
            $fichiers = $this->roms($dossier->getPathname(), $entree['extensions']);
            if ([] !== $fichiers) {
                $systemes[] = ['id' => $virtual, 'base' => '/gaming/api/local/file?'.http_build_query(['system' => $virtual, 'path' => '']), 'scraped' => false, 'files' => $fichiers];
            }
        }
        }

        return ['ok' => true, 'systems' => $systemes];
    }

    /** @return array<string, mixed>|null */
    public function jeuParTitleId(string $titleId): ?array
    {
        $titleId = strtoupper(trim($titleId));
        if (!preg_match('/^[0-9A-F]{16}$/', $titleId) || [] === $this->reglages->racinesRoms()) {
            return null;
        }
        try {
            $racines = $this->racines();
        } catch (RuntimeException) {
            return null;
        }
        $matches = [];
        foreach ($racines as $index => $racine) {
            $dossiers = [];
            foreach (new \DirectoryIterator($racine) as $systeme) {
            if ($systeme->isDir() && !$systeme->isLink() && !str_starts_with($systeme->getFilename(), '.')
                && !in_array(strtolower($systeme->getFilename()), ['save', 'saves', 'sauvegarde', 'sauvegardes'], true)) {
                $dossiers[$systeme->getFilename()] = $systeme->getPathname();
            }
            }
            $dossiers['@root'] = $racine;
            foreach ($dossiers as $nomSysteme => $dossier) {
            $nomSysteme = '@'.$index.'|'.(string) $nomSysteme;
            $cheminGamelist = $dossier.'/gamelist.xml';
            if (!is_file($cheminGamelist) || is_link($cheminGamelist) || !is_readable($cheminGamelist)) {
                continue;
            }
            $ancien = libxml_use_internal_errors(true);
            $xml = @simplexml_load_file($cheminGamelist, \SimpleXMLElement::class, LIBXML_NONET | LIBXML_NOCDATA);
            libxml_clear_errors();
            libxml_use_internal_errors($ancien);
            if (false === $xml) {
                continue;
            }
            foreach ($xml->game as $jeu) {
                $ids = [strtoupper(trim((string) ($jeu->id ?? ''))), strtoupper(trim((string) ($jeu->titleid ?? ''))), strtoupper(trim((string) ($jeu->title_id ?? '')))];
                if (!array_filter($ids, static fn ($id) => preg_match('/^[A-F0-9]{16}$/D', $id))) {
                    preg_match_all('/(?<![A-F0-9])(?:01|04)[A-F0-9]{14}(?![A-F0-9])/', strtoupper((string) $jeu->path), $tokens);
                    $ids = array_unique($tokens[0]);
                    if (1 !== count($ids)) {
                        continue;
                    }
                }
                if (!in_array($titleId, $ids, true)) {
                    continue;
                }
                $image = '';
                foreach (['box', 'boxart', 'image', 'thumbnail'] as $champImage) {
                    $image = $mediaPath = trim((string) ($jeu->{$champImage} ?? ''));
                    if ('' !== $mediaPath) {
                        break;
                    }
                }
                $media = [];
                foreach (['box', 'boxart', 'image', 'thumbnail', 'fanart', 'titleshot', 'marquee', 'wheel', 'screenshot', 'video', 'manual'] as $champMedia) {
                    $url = $this->urlMediaGamelist($nomSysteme, trim((string) ($jeu->{$champMedia} ?? '')));
                    if ('' !== $url) {
                        $media[$champMedia] = $url;
                    }
                }
                $cartes = [];
                foreach ($jeu->maps->map ?? [] as $carte) {
                    $url = $this->urlMediaGamelist($nomSysteme, trim((string) ($carte['path'] ?? '')));
                    if ('' !== $url) {
                        $cartes[] = ['url' => $url, 'title' => trim((string) ($carte['title'] ?? ''))];
                    }
                }
                $genres = preg_split('/\s*,\s*/', trim((string) ($jeu->genre ?? '')), -1, PREG_SPLIT_NO_EMPTY) ?: [];
                $fiche = [
                    'source' => 'gamelist',
                    'name' => trim((string) ($jeu->name ?? '')),
                    'description' => trim((string) ($jeu->desc ?? '')),
                    'developer' => trim((string) ($jeu->developer ?? '')),
                    'publisher' => trim((string) ($jeu->publisher ?? '')),
                    'releasedate' => trim((string) ($jeu->releasedate ?? '')),
                    'genre' => trim((string) ($jeu->genre ?? '')),
                    'players' => trim((string) ($jeu->players ?? '')),
                    'rating' => trim((string) ($jeu->rating ?? '')),
                    'cover' => $this->urlMediaGamelist($nomSysteme, $image),
                    'pics' => array_values(array_unique(array_filter(array_map(fn (string $tag): string => $media[$tag] ?? '', ['box', 'boxart', 'image', 'thumbnail', 'fanart', 'titleshot', 'marquee', 'wheel', 'screenshot'])))),
                    'video' => $media['video'] ?? '',
                    'manual' => $media['manual'] ?? '',
                    'genres' => $genres,
                    'region' => trim((string) ($jeu->region ?? '')),
                    'lang' => trim((string) ($jeu->lang ?? '')),
                    'hash' => trim((string) ($jeu->hash ?? '')),
                    'md5' => trim((string) ($jeu->md5 ?? '')),
                    'maps' => $cartes,
                    'system' => $nomSysteme,
                    'path' => trim((string) ($jeu->path ?? '')),
                ];
                if (array_filter([$fiche['name'], $fiche['description'], $fiche['developer'], $fiche['publisher'], $fiche['releasedate'], $fiche['genre'], $fiche['players'], $fiche['rating'], $fiche['cover']])) {
                    $matches[] = $fiche;
                }
            }
            }
        }

        return 1 === count($matches) ? $matches[0] : null;
    }

    private function urlMediaGamelist(string $systeme, string $chemin): string
    {
        $chemin = str_replace('\\', '/', $chemin);
        if ('' === $chemin || str_starts_with($chemin, '/') || str_contains($chemin, "\0") || preg_match('~(?:^|/)\.\.(?:/|$)~', $chemin)) {
            return '';
        }
        $chemin = preg_replace('~^(?:\./)+~', '', $chemin) ?? $chemin;
        if (!str_starts_with($chemin, 'media/')) {
            return '';
        }

        return '/gaming/api/local/file?'.http_build_query(['system' => $systeme, 'path' => $chemin]);
    }

    /** @return array{contenu: string, type: string} */
    public function fichier(string $systeme, string $relatif): array
    {
        $index = 0;
        if (preg_match('/^@(\d+)\|(.*)$/D', $systeme, $parts)) {
            $index = (int) $parts[1];
            $systeme = $parts[2];
        }
        $racines = $this->racines();
        if (!isset($racines[$index]) || '' === $systeme || str_contains($systeme, '/') || str_contains($systeme, '\\') || (str_starts_with($systeme, '.') && '@root' !== $systeme)) {
            throw new RuntimeException('Système invalide.');
        }
        $racine = $racines[$index];
        $dossier = '@root' === $systeme ? $racine : realpath($racine.'/'.$systeme);
        if (false === $dossier || ($dossier !== $racine && !str_starts_with($dossier, $racine.'/'))) {
            throw new RuntimeException('Système introuvable.');
        }
        $relatif = str_replace('\\', '/', $relatif);
        if (str_contains($relatif, "\0") || preg_match('~(?:^|/)\.\.(?:/|$)~', $relatif) || str_starts_with($relatif, '/')) {
            throw new RuntimeException('Chemin de média invalide.');
        }
        $jaquette = preg_match('~^[^./][^/]*/imgs/covers/cover1\.(?:jpg|jpeg|png|webp)$~D', $relatif);
        if ('gamelist.xml' !== $relatif && !str_starts_with($relatif, 'media/') && !$jaquette) {
            throw new RuntimeException('Seuls les fiches et les médias de la ludothèque sont consultables.');
        }
        $chemin = realpath($dossier.'/'.$relatif);
        if (false === $chemin || !str_starts_with($chemin, $dossier.'/') || !is_file($chemin) || ($jaquette && ($chemin !== $dossier.'/'.$relatif || filesize($chemin) > 10000000))) {
            throw new RuntimeException('Fichier introuvable.');
        }
        $ext = strtolower(pathinfo($chemin, PATHINFO_EXTENSION));
        $mime = match ($ext) {
            'xml' => 'application/xml; charset=utf-8', 'jpg', 'jpeg' => 'image/jpeg', 'png' => 'image/png',
            'gif' => 'image/gif', 'webp' => 'image/webp', 'mp4', 'm4v' => 'video/mp4',
            'webm' => 'video/webm', 'mkv' => 'video/x-matroska', 'avi' => 'video/x-msvideo', 'pdf' => 'application/pdf',
            default => throw new RuntimeException('Type de fichier interdit.'),
        };

        return ['contenu' => (string) file_get_contents($chemin), 'type' => $mime];
    }

    /** Indique si le fichier de cette fiche possède une version native lançable sur l’OS du Portal. */
    public function cibleNative(string $systeme, string $relatif, string $titleId = ''): ?array
    {
        $famille = PHP_OS_FAMILY;
        if (!in_array($famille, ['Darwin', 'Windows'], true)) {
            return null;
        }
        $index = 0;
        if (preg_match('/^@(\d+)\|(.*)$/D', $systeme, $parts)) {
            $index = (int) $parts[1];
            $systeme = $parts[2];
        }
        $racines = $this->racines();
        if (!isset($racines[$index]) || '' === $systeme || str_contains($systeme, '/') || str_contains($systeme, '\\')) {
            return null;
        }
        $racine = $racines[$index];
        $dossier = '@root' === $systeme ? $racine : realpath($racine.'/'.$systeme);
        if (false === $dossier || ($dossier !== $racine && !str_starts_with($dossier, $racine.'/'))) {
            return null;
        }
        $relatif = str_replace('\\', '/', $relatif);
        if ('' === $relatif || str_contains($relatif, "\0") || str_starts_with($relatif, '/') || preg_match('~(?:^|/)\.\.(?:/|$)~', $relatif)) {
            return null;
        }
        $relatif = preg_replace('~^(?:\./)+~', '', $relatif) ?? $relatif;
        $chemin = realpath($dossier.'/'.$relatif);
        if (false === $chemin || !str_starts_with($chemin, $dossier.'/')) {
            return null;
        }

        if ('Windows' === $famille) {
            return is_file($chemin) && 'exe' === strtolower(pathinfo($chemin, PATHINFO_EXTENSION))
                ? ['path' => $chemin, 'platform' => 'Windows'] : null;
        }

        $directApp = is_dir($chemin) && 'app' === strtolower(pathinfo($chemin, PATHINFO_EXTENSION))
            && is_file($chemin.'/Contents/Info.plist') && is_dir($chemin.'/Contents/MacOS');
        if ($directApp) {
            return ['path' => $chemin, 'platform' => 'macOS'];
        }
        $titleId = strtoupper(trim($titleId));
        if (!preg_match('/^(?:01|04)[A-F0-9]{14}$/D', $titleId)) {
            return null;
        }
        $jeu = is_dir($chemin) ? $chemin : dirname($chemin);
        $dossiers = array_unique([$jeu, $jeu.'/MacOS']);
        $applications = [];
        if (is_dir($chemin) && 'app' === strtolower(pathinfo($chemin, PATHINFO_EXTENSION))) {
            $applications[] = $chemin;
        }
        foreach ($dossiers as $parent) {
            if (!is_dir($parent) || !is_readable($parent)) {
                continue;
            }
            try {
                foreach (new \DirectoryIterator($parent) as $entree) {
                    if (!$entree->isDot() && $entree->isDir() && !$entree->isLink()
                        && 'app' === strtolower(pathinfo($entree->getFilename(), PATHINFO_EXTENSION))) {
                        $applications[] = $entree->getPathname();
                    }
                }
            } catch (\UnexpectedValueException) {
                continue;
            }
        }
        foreach (array_unique($applications) as $application) {
            $reel = realpath($application);
            if (false === $reel || !str_starts_with($reel, $dossier.'/') || is_link($application) || !is_dir($reel)) {
                continue;
            }
            $manifeste = $reel.'/Contents/Resources/dm/launcher.json';
            if (!is_file($manifeste) || is_link($manifeste) || filesize($manifeste) > 2_000_000) {
                continue;
            }
            try {
                $donnees = json_decode((string) file_get_contents($manifeste), true, 32, JSON_THROW_ON_ERROR);
            } catch (\JsonException) {
                continue;
            }
            if (is_array($donnees) && strtoupper((string) ($donnees['game'] ?? '')) === $titleId) {
                return ['path' => $reel, 'platform' => 'macOS'];
            }
        }

        return null;
    }

    /** Lance la version native validée par cibleNative(). */
    public function lancerNatif(string $systeme, string $relatif, string $titleId = ''): string
    {
        $cible = $this->cibleNative($systeme, $relatif, $titleId);
        if (null === $cible) {
            throw new RuntimeException('Aucune application native compatible avec cet ordinateur n’a été trouvée pour ce jeu.');
        }
        $devNull = 'Windows' === $cible['platform'] ? 'NUL' : '/dev/null';
        $descripteurs = [0 => ['file', $devNull, 'r'], 1 => ['file', $devNull, 'w'], 2 => ['file', $devNull, 'w']];
        if ('macOS' === $cible['platform']) {
            $commande = ['/usr/bin/open', '-a', $cible['path']];
        } else {
            $commande = 'start "" /B '.escapeshellarg($cible['path']);
        }
        $processus = @proc_open($commande, $descripteurs, $tubes, dirname($cible['path']));
        if (!is_resource($processus)) {
            throw new RuntimeException('Le système n’a pas pu démarrer l’application native.');
        }
        $code = proc_close($processus);
        if (0 !== $code) {
            throw new RuntimeException('Le système a refusé le lancement de l’application native.');
        }

        return $cible['platform'];
    }

    private function racine(): string
    {
        $racines = $this->racines();
        $racine = reset($racines);
        if (false === $racine) {
            throw new RuntimeException('Le chemin local des ROM n’est pas configuré ou accessible.');
        }

        return $racine;
    }

    /** @return array<int, string> */
    private function racines(): array
    {
        $racines = [];
        foreach ($this->reglages->racinesRoms() as $index => $racine) {
            $reel = realpath($racine);
            if (false !== $reel && is_dir($reel) && '/' !== $reel && is_readable($reel)) {
                $racines[$index] = rtrim($reel, '/');
            }
        }

        return $racines;
    }

    /** @return array<string, array{id: string, name: string, aliases: list<string>, extensions: list<string>}> */
    private function catalogue(): array
    {
        $chemin = dirname(__DIR__).'/Backend/systemlist.xml';
        $ancien = libxml_use_internal_errors(true);
        $xml = simplexml_load_file($chemin);
        libxml_clear_errors();
        libxml_use_internal_errors($ancien);
        if (false === $xml) {
            throw new RuntimeException('Le catalogue des systèmes de jeux est illisible.');
        }
        $info = json_decode((string) file_get_contents(dirname(__DIR__).'/Backend/systems-info.json'), true);
        $complement = is_array($info['systems'] ?? null) ? $info['systems'] : [];
        $out = [];
        foreach ($xml->system as $s) {
            $id = (string) ($s['name'] ?? '');
            if ('' === $id) {
                continue;
            }
            $uuid = (string) ($s['uuid'] ?? '');
            $extra = $complement[$uuid] ?? [];
            $descriptor = $s->descriptor;
            $extensions = preg_split('/\s+/', strtolower(trim((string) ($descriptor['extensions'] ?? ''))), -1, PREG_SPLIT_NO_EMPTY) ?: [];
            $extensions = array_values(array_unique([...$extensions, ...($extra['extensions_extra'] ?? [])]));
            $systeme = ['id' => $id, 'name' => (string) ($s['fullname'] ?? $id), 'aliases' => $extra['aliases'] ?? [], 'extensions' => $extensions];
            foreach (array_unique([$id, (string) ($descriptor['path'] ?? ''), ...$systeme['aliases']]) as $alias) {
                $folder = basename(str_replace('%ROOT%/', '', $alias));
                if ('' !== $folder && '.' !== $folder) {
                    $out[strtolower($folder)] = $systeme;
                }
            }
        }

        return $out;
    }

    /** @param list<string> $extensions @return list<string> */
    private function roms(string $dossier, array $extensions): array
    {
        $resultat = [];
        $base = realpath($dossier);
        if (false === $base) {
            return [];
        }
        $extensions = array_map('strtolower', $extensions);
        $ignore = ['media', 'images', 'videos', 'manuals', 'maps', 'bios', 'cache'];
        $filtre = new \RecursiveCallbackFilterIterator(
            new \RecursiveDirectoryIterator($base, \FilesystemIterator::SKIP_DOTS),
            static function (\SplFileInfo $entree) use ($ignore): bool {
                return !$entree->isDir()
                    || (!str_starts_with($entree->getFilename(), '.') && !in_array(strtolower($entree->getFilename()), $ignore, true));
            },
        );
        $iterateur = new \RecursiveIteratorIterator($filtre, \RecursiveIteratorIterator::SELF_FIRST);
        $iterateur->setMaxDepth(3);
        foreach ($iterateur as $fichier) {
            $rel = substr($fichier->getPathname(), strlen($base) + 1);
            if ($fichier->isDir()) {
                continue;
            }
            if (str_starts_with($fichier->getFilename(), '.')) {
                continue;
            }
            $ext = strtolower(strrchr($fichier->getFilename(), '.') ?: '');
            if ([] !== $extensions ? in_array($ext, $extensions, true) : !in_array($ext, self::EXTENSIONS_EXCLUES, true)) {
                $resultat[] = str_replace(DIRECTORY_SEPARATOR, '/', $rel);
            }
            if (count($resultat) >= 50000) {
                break;
            }
        }

        return $resultat;
    }
}
