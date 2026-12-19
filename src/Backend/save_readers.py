"""Lecteurs strictement en lecture seule de quelques champs de sauvegardes de jeux."""

import re
import struct
import zlib
import math
from pathlib import Path


BOTW_TITLE_ID = "01007EF00011E000"
TOTK_TITLE_ID = "0100F2C0115B6000"
BOTW_SAVE_VERSIONS = {
    0x24E2, 0x24EE, 0x2588, 0x29C0, 0x2A46, 0x3EF8, 0x3EF9,
    0x471A, 0x471B, 0x471E,
}
BOTW_PLAYTIME_ID = zlib.crc32(b"PlayReport_PlayTime")
TOTK_PLAYTIME_ID = 0xE573F564
TOTK_SAVE_TYPE_ID = 0xA3DB7114
TOTK_FIELDS = [
    {"key": "play_time_seconds", "id": TOTK_PLAYTIME_ID, "type": "u32", "label": "Temps de jeu dans cet emplacement", "unit": "secondes"},
    {"key": "rupees", "id": 0xA77921D7, "type": "u32", "label": "Rubis", "unit": ""},
    {"key": "max_hearts", "id": 0xFBE01DA1, "type": "u32", "divisor": 4, "label": "Cœurs max.", "unit": "cœurs"},
    {"key": "max_stamina", "id": 0xF9212C74, "type": "f32", "label": "Endurance max.", "unit": "unités TOTK", "display": "stamina"},
    {"key": "max_battery", "id": 0xAFD01D68, "type": "f32", "label": "Capacité batterie (valeur TOTK)", "unit": "unités TOTK"},
    {"key": "pony_points", "id": 0x15EC5858, "type": "u32", "label": "Points d’auberge", "unit": "points"},
]
TOTK_SAVE_LAYOUTS = {
    (2_307_552, 0x0046C3C8, 0x0003C050): "1.0",
    (2_307_656, 0x0047E0F4, 0x0003C088): "1.1.x / 1.2.x",
    (2_307_856, 0x0049E946, 0x0003C138): "1.4.x",
}
MAX_SAVE_BYTES = 16 * 1024 * 1024
MAX_ROOTS = 16
MAX_SLOTS = 64


def _slot_files(paths, filename):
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
        direct = root / filename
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
            save = child / filename
            if save.is_file() and not save.is_symlink():
                resolved = save.resolve(strict=True)
                if str(resolved) not in seen:
                    found.append((f"{profile} · {child.name}", resolved))
                    seen.add(str(resolved))
                    if len(found) >= MAX_SLOTS:
                        return found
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
    return values[0], f"0x{version:04X}"


def _read_botw_fields(path):
    seconds, version = _read_botw_playtime(path)
    return {"play_time_seconds": seconds}, version


def _read_totk_fields(path):
    size = path.stat().st_size
    if size > 4 * 1024 * 1024 or size < 0x30:
        raise ValueError("taille de progress.sav hors limites")
    data = path.read_bytes()
    if len(data) != size or struct.unpack_from("<I", data, 0)[0] != 0x01020304:
        raise ValueError("en-tête TOTK invalide")
    header, metadata_start = struct.unpack_from("<II", data, 4)
    version = TOTK_SAVE_LAYOUTS.get((size, header, metadata_start))
    if version is None:
        raise ValueError("version ou structure de sauvegarde TOTK non prise en charge")

    definitions = {field["id"]: field for field in TOTK_FIELDS}
    values = {}
    duplicates = set()
    found_end = False
    for offset in range(0x28, size - 7, 8):
        field_id, value = struct.unpack_from("<II", data, offset)
        if field_id == TOTK_SAVE_TYPE_ID:
            found_end = True
            break
        definition = definitions.get(field_id)
        if definition is None:
            continue
        key = definition["key"]
        if key in values:
            duplicates.add(key)
            values.pop(key, None)
            continue
        if definition["type"] == "f32":
            value = struct.unpack_from("<f", data, offset + 4)[0]
            if not math.isfinite(value):
                duplicates.add(key)
                continue
        if definition.get("divisor"):
            divisor = definition["divisor"]
            if value % divisor:
                duplicates.add(key)
                continue
            value //= divisor
        values[key] = value
    if not found_end or "play_time_seconds" not in values or "play_time_seconds" in duplicates:
        raise ValueError("table TOTK invalide ou champs pris en charge ambigus")
    return values, version


def read_progress(title_id, paths):
    title_id = str(title_id or "").upper()
    if title_id == BOTW_TITLE_ID:
        filename = "game_data.sav"
        reader = "botw-switch-v1"
        game_label = "BOTW Switch"
        parse_fields = _read_botw_fields
        fields = [{"key": "play_time_seconds", "label": "Temps de jeu dans cet emplacement", "unit": "secondes", "display": "duration"}]
    elif title_id == TOTK_TITLE_ID:
        filename = "progress.sav"
        reader = "totk-switch-v1"
        game_label = "TOTK Switch"
        parse_fields = _read_totk_fields
        fields = [{
            "key": field["key"],
            "label": field["label"],
            "unit": field.get("unit", ""),
            "display": field.get("display", "duration" if field["key"] == "play_time_seconds" else "number"),
        } for field in TOTK_FIELDS]
    else:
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
        files = _slot_files(paths if isinstance(paths, list) else [], filename)
    except (OSError, RuntimeError, ValueError) as error:
        return {"ok": True, "status": "not_decoded", "message": "Racine de sauvegarde indisponible.", "fields": [], "slots": [], "warnings": [str(error)]}

    for slot, path in sorted(files, key=lambda item: item[0]):
        try:
            values, save_version = parse_fields(path)
            slots.append({
                "slot": slot,
                "modified_at": path.stat().st_mtime,
                "play_time_seconds": values["play_time_seconds"],
                "values": values,
                "save_version": save_version,
            })
        except (OSError, ValueError, struct.error) as error:
            warnings.append(f"Emplacement {slot} : {error}.")

    if not slots:
        return {
            "ok": True,
            "status": "not_decoded",
            "message": f"Aucun emplacement {game_label} reconnu ; aucune progression n’a été décodée.",
            "fields": [],
            "slots": [],
            "warnings": warnings,
        }
    return {
        "ok": True,
        "status": "decoded",
        "reader": reader,
        "game_label": game_label,
        "message": f"Durée de jeu stockée dans chaque emplacement {game_label} reconnu.",
        "fields": fields,
        "slots": slots,
        "warnings": warnings,
    }
