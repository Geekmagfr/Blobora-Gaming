<?php

declare(strict_types=1);

namespace Geekmagfr\BloboraGaming\Service;

use Blobora\Core\Domain\Environnement\Effet;
use Blobora\Core\Kernel\GardeEnvironnement;
use RuntimeException;

final class RecalboxClient
{
    private const PORT_API = 81;
    private const PORT_LANCEMENT = 1337;
    private const DELAI = 8;

    public function __construct(private readonly ReglagesGaming $reglages, private readonly GardeEnvironnement $garde)
    {
    }

    public static function hoteValide(string $hote): bool
    {
        if (strlen($hote) > 253 || !preg_match('/^(?=.{1,253}$)[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?$/', $hote)) {
            return false;
        }

        $ip = filter_var($hote, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4) ? $hote : gethostbyname($hote);

        return filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4)
            && false === filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_NO_PRIV_RANGE | FILTER_FLAG_NO_RES_RANGE);
    }

    /** @return array<string, mixed> */
    public function systemes(): array
    {
        $donnees = $this->json('/api/systems');
        $entrees = $donnees['systems'] ?? null;
        if (!is_array($entrees)) {
            throw new RuntimeException('La Recalbox n’a pas renvoyé sa liste de systèmes.');
        }

        $types = $donnees['enumerations']['systemTypes'] ?? [];
        $systemes = [];
        foreach ($entrees as $systeme) {
            if (!is_array($systeme) || !is_string($systeme['name'] ?? null)) {
                continue;
            }
            $racines = array_values(array_filter($systeme['romPath'] ?? [], 'is_string'));
            if ([] === $racines) {
                continue;
            }
            $type = $systeme['type'] ?? '';
            $systemes[] = [
                'id' => $systeme['name'],
                'name' => $systeme['fullName'] ?? $systeme['name'],
                'uuid' => $systeme['uuid'] ?? '',
                'brand' => $systeme['manufacturer'] ?? '',
                'releasedate' => $systeme['releaseDate'] ?? '',
                'type' => strtolower((string) ($types[(string) $type] ?? $type)),
                'extensions' => $systeme['extensions'] ?? '',
                'roots' => $racines,
                'readonly' => (bool) ($systeme['properties']['isReadOnly'] ?? false),
                'port' => (bool) ($systeme['properties']['isPort'] ?? false),
            ];
        }

        return ['systems' => $systemes];
    }

    /** @return array<string, mixed> */
    public function bibliotheque(): array
    {
        $liste = $this->systemes()['systems'];
        $avecJeux = [];
        foreach ($liste as $systeme) {
            try {
                $donnees = $this->json('/api/systems/'.rawurlencode($systeme['id']).'/roms', 20);
            } catch (RuntimeException) {
                continue;
            }
            $jeux = [];
            foreach (($donnees['roms'] ?? []) as $jeu) {
                if (!is_array($jeu) || !is_string($jeu['path'] ?? null) || !str_starts_with($jeu['path'], '/')) {
                    continue;
                }
                $chemin = $jeu['path'];
                $relatif = $this->cheminRelatif($chemin, $systeme['roots']);
                $jeux[] = [
                    'path' => $chemin,
                    'rel' => $relatif,
                    'name' => $jeu['name'] ?? basename($chemin),
                    'publisher' => $jeu['publisher'] ?? '',
                    'developer' => $jeu['developer'] ?? '',
                    'genre' => $jeu['genre'] ?? '',
                    'players' => (int) ($jeu['players'] ?? 0),
                    'rating' => (float) ($jeu['rating'] ?? 0),
                    'favorite' => (bool) ($jeu['favorite'] ?? false),
                ];
            }
            if ([] !== $jeux) {
                $avecJeux[] = $systeme + ['games' => $jeux];
            }
        }

        return ['ok' => true, 'remote' => true, 'systems' => $avecJeux, 'at' => time()];
    }

    /** @return array<string, mixed> */
    public function details(string $systeme, string $chemin): array
    {
        $this->validerJeu($systeme, $chemin);

        return $this->json('/api/systems/'.rawurlencode($systeme).'/roms/metadata/info/'.rawurlencode($chemin), 20);
    }

    /** @return array{contenu: string, type: string} */
    public function media(string $systeme, string $chemin, string $type): array
    {
        $this->validerJeu($systeme, $chemin);
        if (!in_array($type, ['box', 'image', 'video'], true)) {
            throw new RuntimeException('Type de média inconnu.');
        }

        return $this->requete('/api/systems/'.rawurlencode($systeme).'/roms/metadata/'.rawurlencode($type).'/'.rawurlencode($chemin), 20);
    }

    /** @return array<string, mixed> */
    public function statut(): array
    {
        try {
            return $this->json('/api/status', 4);
        } catch (RuntimeException) {
            return [];
        }
    }

    public function lancer(string $systeme, string $chemin): void
    {
        $this->verifierEffetAutorise();
        $this->validerJeu($systeme, $chemin);
        $nom = basename($chemin);
        if (str_contains($systeme, '|') || str_contains($nom, '|')) {
            throw new RuntimeException('Ce nom de jeu ne peut pas être transmis à la Recalbox.');
        }

        $ip = $this->adresseIp();
        $socket = @stream_socket_client('udp://'.$ip.':'.self::PORT_LANCEMENT, $code, $raison, 2, STREAM_CLIENT_CONNECT);
        if (false === $socket) {
            throw new RuntimeException('La commande de lancement n’a pas pu être envoyée à la Recalbox.');
        }
        try {
            if (false === @fwrite($socket, 'START|'.$systeme.'|'.$nom)) {
                throw new RuntimeException('La commande de lancement n’a pas pu être envoyée à la Recalbox.');
            }
        } finally {
            fclose($socket);
        }
    }

    private function validerJeu(string $systeme, string $chemin): void
    {
        if (!preg_match('/^[A-Za-z0-9_-]{1,80}$/', $systeme) || !str_starts_with($chemin, '/')
            || str_contains($chemin, "\0") || preg_match('~(?:^|/)\.\.(?:/|$)~', $chemin)) {
            throw new RuntimeException('Système ou chemin de jeu invalide.');
        }
    }

    private function cheminRelatif(string $chemin, array $racines): string
    {
        foreach ($racines as $racine) {
            $prefixe = rtrim($racine, '/').'/';
            if (str_starts_with($chemin, $prefixe)) {
                return substr($chemin, strlen($prefixe));
            }
        }

        return basename($chemin);
    }

    /** @return array<string, mixed> */
    private function json(string $chemin, int $delai = self::DELAI): array
    {
        $reponse = $this->requete($chemin, $delai);
        try {
            $donnees = json_decode($reponse['contenu'], true, 512, JSON_THROW_ON_ERROR);
        } catch (\JsonException) {
            throw new RuntimeException('La réponse de la Recalbox est illisible.');
        }
        if (!is_array($donnees)) {
            throw new RuntimeException('La réponse de la Recalbox est inattendue.');
        }

        return $donnees;
    }

    /** @return array{contenu: string, type: string} */
    private function requete(string $chemin, int $delai): array
    {
        $this->verifierEffetAutorise();
        $hote = $this->reglages->hote();
        if (!self::hoteValide($hote)) {
            throw new RuntimeException('La Recalbox n’est pas configurée ou son adresse locale est invalide.');
        }
        $url = 'http://'.$this->adresseIp().':'.self::PORT_API.$chemin;
        $contexte = stream_context_create(['http' => [
            'method' => 'GET', 'timeout' => $delai, 'ignore_errors' => true,
            'follow_location' => 0,
            'header' => "Accept: application/json\r\nUser-Agent: Blobora-Portal-Gaming\r\nHost: ".$hote.':'.self::PORT_API."\r\n",
        ]]);
        $contenu = @file_get_contents($url, false, $contexte);
        $entetes = $http_response_header ?? [];
        if (false === $contenu) {
            throw new RuntimeException('Recalbox injoignable. Vérifiez que le Portal et la Recalbox sont sur le même réseau.');
        }
        if (isset($entetes[0]) && preg_match('/\s(\d{3})\s/', $entetes[0], $match) && (int) $match[1] >= 400) {
            throw new RuntimeException(404 === (int) $match[1] ? 'Jeu ou média introuvable sur la Recalbox.' : 'La Recalbox a refusé la requête.');
        }
        $type = 'application/octet-stream';
        foreach ($entetes as $entete) {
            if (stripos($entete, 'Content-Type:') === 0) {
                $type = trim(substr($entete, strlen('Content-Type:')));
                break;
            }
        }

        return ['contenu' => $contenu, 'type' => $type];
    }

    private function verifierEffetAutorise(): void
    {
        if (!(method_exists($this->garde, 'autoriseServiceExterne')
                ? $this->garde->autoriseServiceExterne('gaming')
                : $this->garde->autorise(Effet::ServiceExterne))) {
            throw new RuntimeException('Les connexions à Recalbox sont désactivées par la politique d’effets de cet environnement Portal.');
        }
    }

    private function adresseIp(): string
    {
        $ip = filter_var($this->reglages->hote(), FILTER_VALIDATE_IP, FILTER_FLAG_IPV4)
            ? $this->reglages->hote() : gethostbyname($this->reglages->hote());

        if (!filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4)
            || false !== filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_NO_PRIV_RANGE | FILTER_FLAG_NO_RES_RANGE)) {
            throw new RuntimeException('Adresse locale de la Recalbox invalide.');
        }

        return $ip;
    }
}
