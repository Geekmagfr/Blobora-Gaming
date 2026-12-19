"""Lecteurs strictement en lecture seule de quelques champs de sauvegardes de jeux."""

import os
import re
import struct
import zlib
from pathlib import Path


BOTW_TITLE_ID = "01007EF00011E000"
BOTW_SAVE_VERSIONS = {
    0x24E2, 0x24EE, 0x2588, 0x29C0, 0x2A46, 0x3EF8, 0x3EF9,
    0x471A, 0x471B, 0x471E,
}
BOTW_PLAYTIME_ID = zlib.crc32(b"PlayReport_PlayTime")
MAX_SAVE_BYTES = 16 * 1024 * 1024
MAX_ROOTS = 16


def _slot_files(paths):
    found = []
    seen = set()
    for value in paths[:MAX_ROOTS]:
        candidate = Path(str(value))
        if candidate.is_symlink():
            continue
        root = candidate.resolve(strict=True)
        if not root.is_dir():
            continue
        if root.name == "save":
            profile = "Profil principal"
        else:
            match = re.fullmatch(r"save_user([2-8])", root.name)
            profile = f"Profil {match.group(1)}" if match else "Profil"
        direct = root / "game_data.sav"
        if direct.is_file() and not direct.is_symlink():
            resolved = direct.resolve(strict=True)
            if str(resolved) not in seen:
                found.append((root.name, resolved))
                seen.add(str(resolved))
        for child in root.iterdir():
            if child.is_symlink() or not child.is_dir():
                continue
            if not re.fullmatch(r"(?:[0-5]|slot_0[0-5])", child.name, re.IGNORECASE):
                continue
            save = child / "game_data.sav"
            if save.is_file() and not save.is_symlink():
                resolved = save.resolve(strict=True)
                if str(resolved) not in seen:
                    found.append((f"{profile} · {child.name}", resolved))
                    seen.add(str(resolved))
    return found


def _read_botw_playtime(path):
    size = path.stat().st_size
    if size < 16 or size > MAX_SAVE_BYTES:
        raise ValueError("taille de game_data.sav hors limites")
    data = path.read_bytes()
    if len(data) != size or data[4:8] != b"\xff\xff\xff\xff" or data[8:12] != b"\x01\x00\x00\x00":
        raise ValueError("en-tête BOTW Switch invalide")
    version = struct.unpack_from("<I", data, 0)[0]
    if version not in BOTW_SAVE_VERSIONS:
        raise ValueError("version de sauvegarde BOTW non prise en charge")
    if data[-4:] != b"\xff\xff\xff\xff" or (len(data) - 16) % 8:
        raise ValueError("structure BOTW invalide")

    values = []
    for offset in range(12, len(data) - 4, 8):
        field_id, value = struct.unpack_from("<Ii", data, offset)
        if field_id == BOTW_PLAYTIME_ID:
            values.append(value)
    if len(values) != 1 or values[0] < 0:
        raise ValueError("champ PlayReport_PlayTime absent ou ambigu")
    return values[0]


def read_progress(title_id, paths):
    title_id = str(title_id or "").upper()
    if title_id != BOTW_TITLE_ID:
        return {
            "ok": True,
            "status": "not_supported",
            "message": "Aucun lecteur de progression n’est activé pour ce jeu.",
            "fields": [],
            "slots": [],
        }

    slots = []
    warnings = []
    try:
        files = _slot_files(paths if isinstance(paths, list) else [])
    except (OSError, RuntimeError, ValueError) as error:
        return {"ok": True, "status": "not_decoded", "message": "Racine de sauvegarde indisponible.", "fields": [], "slots": [], "warnings": [str(error)]}

    for slot, path in sorted(files, key=lambda item: item[0]):
        try:
            played_seconds = _read_botw_playtime(path)
            slots.append({
                "slot": slot,
                "modified_at": path.stat().st_mtime,
                "play_time_seconds": played_seconds,
            })
        except (OSError, ValueError, struct.error) as error:
            warnings.append(f"Emplacement {slot} : {error}.")

    if not slots:
        return {
            "ok": True,
            "status": "not_decoded",
            "message": "Aucun emplacement BOTW Switch reconnu ; aucune progression n’a été décodée.",
            "fields": [],
            "slots": [],
            "warnings": warnings,
        }
    return {
        "ok": True,
        "status": "decoded",
        "reader": "botw-switch-v1",
        "message": "Durée de jeu stockée dans chaque emplacement BOTW reconnu.",
        "fields": [{"key": "play_time_seconds", "label": "Temps de jeu dans cet emplacement", "unit": "secondes"}],
        "slots": slots,
        "warnings": warnings,
    }
