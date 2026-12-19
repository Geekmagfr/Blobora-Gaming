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
        foreach (new \DirectoryIterator($this->racine()) as $dossier) {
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
                'id' => $entree['id'], 'folder' => $id, 'name' => $entree['name'],
                'aliases' => $entree['aliases'], 'games' => $nombre,
                'ext' => $entree['extensions'], 'custom' => false,
            ];
        }

        return ['systems' => $systemes];
    }

    /** @return array<string, mixed> */
    public function bibliotheque(): array
    {
        $racine = $this->racine();
        $catalogue = $this->catalogue();
        $systemes = [];
        foreach (new \DirectoryIterator($racine) as $dossier) {
            if (!$dossier->isDir() || $dossier->isDot() || str_starts_with($dossier->getFilename(), '.')) {
                continue;
            }
            $id = $dossier->getFilename();
            $entree = $catalogue[strtolower($id)] ?? null;
            if (null === $entree) {
                continue;
            }
            $gamelist = $dossier->getPathname().'/gamelist.xml';
            if (is_file($gamelist)) {
                $systemes[] = ['id' => $id, 'base' => '/gaming/api/local/file?'.http_build_query(['system' => $id, 'path' => '']) , 'scraped' => true];
                continue;
            }
            $fichiers = $this->roms($dossier->getPathname(), $entree['extensions']);
            if ([] !== $fichiers) {
                $systemes[] = ['id' => $id, 'base' => '/gaming/api/local/file?'.http_build_query(['system' => $id, 'path' => '']), 'scraped' => false, 'files' => $fichiers];
            }
        }

        return ['ok' => true, 'systems' => $systemes];
    }

    /** @return array<string, mixed>|null */
    public function jeuParTitleId(string $titleId): ?array
    {
        $titleId = strtoupper(trim($titleId));
        if (!preg_match('/^[0-9A-F]{16}$/', $titleId) || '' === $this->reglages->racineRoms()) {
            return null;
        }
        try {
            $racine = $this->racine();
        } catch (RuntimeException) {
            return null;
        }
        $matches = [];
        foreach (new \DirectoryIterator($racine) as $systeme) {
            if (!$systeme->isDir() || $systeme->isDot() || str_starts_with($systeme->getFilename(), '.') || $systeme->isLink()) {
                continue;
            }
            $dossier = $systeme->getPathname();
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
                    $url = $this->urlMediaGamelist($systeme->getFilename(), trim((string) ($jeu->{$champMedia} ?? '')));
                    if ('' !== $url) {
                        $media[$champMedia] = $url;
                    }
                }
                $cartes = [];
                foreach ($jeu->maps->map ?? [] as $carte) {
                    $url = $this->urlMediaGamelist($systeme->getFilename(), trim((string) ($carte['path'] ?? '')));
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
                    'cover' => $this->urlMediaGamelist($systeme->getFilename(), $image),
                    'pics' => array_values(array_unique(array_filter(array_map(fn (string $tag): string => $media[$tag] ?? '', ['box', 'boxart', 'image', 'thumbnail', 'fanart', 'titleshot', 'marquee', 'wheel', 'screenshot'])))),
                    'video' => $media['video'] ?? '',
                    'manual' => $media['manual'] ?? '',
                    'genres' => $genres,
                    'region' => trim((string) ($jeu->region ?? '')),
                    'lang' => trim((string) ($jeu->lang ?? '')),
                    'hash' => trim((string) ($jeu->hash ?? '')),
                    'md5' => trim((string) ($jeu->md5 ?? '')),
                    'maps' => $cartes,
                    'system' => $systeme->getFilename(),
                    'path' => trim((string) ($jeu->path ?? '')),
                ];
                if (array_filter([$fiche['description'], $fiche['developer'], $fiche['publisher'], $fiche['releasedate'], $fiche['genre'], $fiche['players'], $fiche['rating'], $fiche['cover']])) {
                    $matches[] = $fiche;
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
        if ('' === $systeme || str_contains($systeme, '/') || str_contains($systeme, '\\') || str_starts_with($systeme, '.')) {
            throw new RuntimeException('Système invalide.');
        }
        $racine = $this->racine();
        $dossier = realpath($racine.'/'.$systeme);
        if (false === $dossier || !str_starts_with($dossier, $racine.'/')) {
            throw new RuntimeException('Système introuvable.');
        }
        $relatif = str_replace('\\', '/', $relatif);
        if (str_contains($relatif, "\0") || preg_match('~(?:^|/)\.\.(?:/|$)~', $relatif) || str_starts_with($relatif, '/')) {
            throw new RuntimeException('Chemin de média invalide.');
        }
        if ('gamelist.xml' !== $relatif && !str_starts_with($relatif, 'media/')) {
            throw new RuntimeException('Seuls les fiches et les médias de la ludothèque sont consultables.');
        }
        $chemin = realpath($dossier.'/'.$relatif);
        if (false === $chemin || !str_starts_with($chemin, $dossier.'/') || !is_file($chemin)) {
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

    private function racine(): string
    {
        $racine = realpath($this->reglages->racineRoms());
        if (false === $racine || !is_dir($racine) || '/' === $racine || '' === $this->reglages->racineRoms()) {
            throw new RuntimeException('Le chemin local des ROM n’est pas configuré ou accessible.');
        }

        return rtrim($racine, '/');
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
