<?php

declare(strict_types=1);

namespace Geekmagfr\BloboraGaming;

use Blobora\Core\Domain\Securite\Role;

final class Permissions
{
    public const ACCEDER = 'gaming.acceder';

    public const CONFIGURER = 'gaming.configurer';

    public static function toutes(): array
    {
        return [
            self::ACCEDER => 'gaming.permissions.acceder',
            self::CONFIGURER => 'gaming.permissions.configurer',
        ];
    }

    public static function matrice(): array
    {
        return [Role::Contributeur->value => [self::ACCEDER]];
    }
}
