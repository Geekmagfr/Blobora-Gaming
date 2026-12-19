<?php

declare(strict_types=1);

namespace Geekmagfr\BloboraGaming\Service;

use Blobora\Core\Domain\Securite\Utilisateur;
use Blobora\Core\Infrastructure\Persistence\ParametreDepot;
use Blobora\Core\Infrastructure\Securite\Chiffreur;

final class ReglagesGaming
{
    private const HOTE = 'gaming.recalbox_hote';

    private const SOURCE = 'gaming.source';

    private const RACINE_ROMS = 'gaming.racine_roms';

    private const EDITION = 'gaming.edition';

    private const SECRETS = [
        'screenscraper.devid' => ['gaming.ss_devid_secret', 'SS_DEVID'],
        'screenscraper.devpassword' => ['gaming.ss_devpassword_secret', 'SS_DEVPASSWORD'],
        'screenscraper.password' => ['gaming.ss_password_secret', 'SS_PASSWORD'],
        'igdb.client_id' => ['gaming.igdb_client_id_secret', 'IGDB_CLIENT_ID'],
        'igdb.client_secret' => ['gaming.igdb_client_secret', 'IGDB_CLIENT_SECRET'],
        'traduction.deepl_key' => ['gaming.deepl_key_secret', 'DEEPL_API_KEY'],
    ];

    public function __construct(private readonly ParametreDepot $parametres, private readonly Chiffreur $chiffreur)
    {
    }

    public function hote(): string
    {
        $hote = $this->parametres->lire(self::HOTE, '');

        return is_string($hote) ? $hote : '';
    }

    public function source(): string
    {
        return 'local' === $this->parametres->lire(self::SOURCE, 'recalbox') ? 'local' : 'recalbox';
    }

    public function racineRoms(): string
    {
        $racine = $this->parametres->lire(self::RACINE_ROMS, '');

        return is_string($racine) ? $racine : '';
    }

    public function editionActive(): bool
    {
        return true === $this->parametres->lire(self::EDITION, false);
    }

    public function secret(string $champ): string
    {
        if (!isset(self::SECRETS[$champ])) {
            return '';
        }
        $chiffre = $this->parametres->lire(self::SECRETS[$champ][0], '');
        if (!is_string($chiffre) || '' === $chiffre) {
            return '';
        }

        return $this->chiffreur->dechiffrer($chiffre, self::SECRETS[$champ][1]);
    }

    public function secretDefini(string $champ): bool
    {
        if (!isset(self::SECRETS[$champ])) {
            return false;
        }
        $chiffre = $this->parametres->lire(self::SECRETS[$champ][0], '');

        return is_string($chiffre) && '' !== $chiffre;
    }

    /** @param array<string, string> $secrets */
    public function enregistrerSecrets(array $secrets, ?Utilisateur $auteur): void
    {
        foreach (self::SECRETS as $champ => [$cle, $usage]) {
            if (!array_key_exists($champ, $secrets)) {
                continue;
            }
            $clair = trim($secrets[$champ]);
            if ('' === $clair) {
                $this->parametres->ecrire($cle, '', $auteur);
                continue;
            }
            if (strlen($clair) > 500 || str_contains($clair, "\0") || str_contains($clair, "\n")) {
                throw new \InvalidArgumentException('Une clé de scraping est invalide ou trop longue.');
            }
            $this->parametres->ecrire($cle, $this->chiffreur->chiffrer($clair, $usage), $auteur);
        }
    }

    /** @return array<string, string> */
    public function variablesSecretes(): array
    {
        $variables = [];
        foreach (self::SECRETS as $champ => [, $nom]) {
            $valeur = $this->secret($champ);
            if ('' !== $valeur) {
                $variables[$nom] = $valeur;
            }
        }

        return $variables;
    }

    public function enregistrerSource(string $source, ?Utilisateur $auteur): void
    {
        if (in_array($source, ['local', 'recalbox'], true)) {
            $this->parametres->ecrire(self::SOURCE, $source, $auteur);
        }
    }

    /** @return array<string, string> */
    public function enregistrer(string $hote, string $racine, bool $edition, ?Utilisateur $auteur): array
    {
        $hote = trim($hote);
        if ('' !== $hote && !RecalboxClient::hoteValide($hote)) {
            return ['hote' => 'Indiquez le nom local ou l’adresse IPv4 privée de la Recalbox.'];
        }
        $racine = trim($racine);
        if ('' !== $racine && (str_contains($racine, "\0") || !str_starts_with($racine, '/') || '/' === rtrim($racine, '/'))) {
            return ['racine_roms' => 'Le chemin des ROM doit être un chemin absolu du serveur Portal.'];
        }

        $this->parametres->ecrire(self::HOTE, $hote, $auteur);
        $this->parametres->ecrire(self::RACINE_ROMS, $racine, $auteur);
        $this->parametres->ecrire(self::EDITION, $edition, $auteur);

        return [];
    }
}
