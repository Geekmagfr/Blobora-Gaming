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

    private const RACINES_ROMS = 'gaming.racines_roms';

    private const RACINES_SAUVEGARDES = 'gaming.racines_sauvegardes';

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
        return 'recalbox' === $this->parametres->lire(self::SOURCE, 'local') ? 'recalbox' : 'local';
    }

    public function racineRoms(): string
    {
        $racines = $this->racinesRoms();
        if ([] !== $racines) {
            return $racines[0];
        }
        $racine = $this->parametres->lire(self::RACINE_ROMS, '');

        return is_string($racine) ? $racine : '';
    }

    /** @return list<string> */
    public function racinesRoms(): array
    {
        $valeur = $this->parametres->lire(self::RACINES_ROMS, []);
        $racines = [];
        if (is_array($valeur)) {
            foreach ($valeur as $chemin) {
                if (is_string($chemin) && '' !== trim($chemin)) {
                    $racines[] = trim($chemin);
                }
            }
        }
        if ([] === $racines) {
            $legacy = $this->parametres->lire(self::RACINE_ROMS, '');
            if (is_string($legacy) && '' !== trim($legacy)) {
                $racines[] = trim($legacy);
            }
        }

        return array_values(array_unique($racines));
    }

    /** @param list<string> $racines @return array<string, string> */
    public function enregistrerRacinesRoms(array $racines, ?Utilisateur $auteur): array
    {
        if (count($racines) > 100 || array_filter($racines, 'is_string') !== $racines) {
            return ['racine_roms' => 'Liste de dossiers invalide ou trop longue.'];
        }
        $racines = array_values(array_unique(array_map('trim', $racines)));
        foreach ($racines as $racine) {
            if ('' === $racine || str_contains($racine, "\0") || !str_starts_with($racine, '/') || '/' === rtrim($racine, '/')) {
                return ['racine_roms' => 'Chaque dossier ROM doit être un chemin absolu valide du serveur Portal.'];
            }
        }
        $this->parametres->ecrire(self::RACINES_ROMS, $racines, $auteur);
        $this->parametres->ecrire(self::RACINE_ROMS, $racines[0] ?? '', $auteur);

        return [];
    }

    /** @return array<string, string> */
    public function racinesSauvegardes(): array
    {
        $valeur = $this->parametres->lire(self::RACINES_SAUVEGARDES, []);
        if (!is_array($valeur)) {
            return [];
        }
        $racines = [];
        foreach ($valeur as $format => $chemin) {
            if (preg_match('/^(nx2apple|nxnative|nxplay|auto)(:[0-9]+)?$/D', (string) $format)
                && is_string($chemin) && '' !== trim($chemin)) {
                $racines[$format] = trim($chemin);
            }
        }

        return $racines;
    }

    public function identification(string $id): array
    {
        return $this->parametres->lire('gaming.identification.'.$id, []);
    }

    public function enregistrerIdentification(string $id, array $fiche, ?Utilisateur $auteur): void
    {
        $this->parametres->ecrire('gaming.identification.'.$id, $fiche, $auteur);
    }

    public function editionActive(): bool
    {
        return true === $this->parametres->lire(self::EDITION, false);
    }

    public function definirEditionActive(bool $active, ?Utilisateur $auteur): void
    {
        $this->parametres->ecrire(self::EDITION, $active, $auteur);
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

    /** @param array<string, string> $racines @return array<string, string> */
    public function enregistrerRacinesSauvegardes(array $racines, ?Utilisateur $auteur): array
    {
        $normalisees = [];
        $existantes = $this->racinesSauvegardes();
        foreach ($racines as $format => $chemin) {
            if (!is_string($chemin) || !preg_match('/^(nx2apple|nxnative|nxplay|auto)(:[0-9]+)?$/D', (string) $format)) {
                return ['racines_sauvegardes' => 'Format incorrect.'];
            }
            if (in_array($chemin, $existantes, true)) {
                $normalisees[$format] = $chemin;
                continue;
            }
            if (!GestionnaireSauvegardes::autorise($chemin)) {
                return ['racines_sauvegardes' => 'Sélectionnez un dossier dans /mnt ou /media.'];
            }
            if (str_contains($chemin, "\0") || !str_starts_with($chemin, '/') || '/' === rtrim($chemin, '/')) {
                return ['racines_sauvegardes' => 'Chaque racine doit être un chemin absolu distinct de la racine système.'];
            }
            $reel = realpath($chemin);
            if (false === $reel || !is_dir($reel) || !is_readable($reel)) {
                return ['racines_sauvegardes' => 'Chaque racine doit désigner un dossier lisible depuis le serveur Portal.'];
            }
            $normalisees[$format] = $reel;
        }
        $this->parametres->ecrire(self::RACINES_SAUVEGARDES, $normalisees, $auteur);

        return [];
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
