"""systemlist.py : lecture du référentiel des systèmes.

  app/systemlist.xml     format Recalbox (UUID, nom, dossier, extensions, identifiant ScreenScraper,
                         type, date, fabricant, émulateurs) : la référence.
  app/systems-info.json  compagnon indexé par UUID : ce qui n'a pas de place dans le format Recalbox
                         (plateforme IGDB, alias de dossiers, extensions supplémentaires,
                         données et visuels récupérés sur ScreenScraper).
"""
import json, os, tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
XML_FILE = HERE / "systemlist.xml"
BASE_INFO_FILE = HERE / "systems-info.json"
INFO_FILE = Path(os.environ.get("BLOBORA_GAMING_SYSTEMS_INFO", str(BASE_INFO_FILE)))
MEDIA_DIR = Path(os.environ.get("BLOBORA_GAMING_SYSTEMS_MEDIA", str(HERE / "systems-media")))


def clean_exts(text):
    """'.zip! .nes' ou 'files:.x' -> {'.zip', '.nes'} (le « ! » de Recalbox marque une archive)."""
    return {e.rstrip("!").lower() for e in (text or "").replace("files:", " ").split() if e.startswith(".")}


def load_info():
    merged = {"updated": "", "systems": {}}
    files = [BASE_INFO_FILE] if INFO_FILE == BASE_INFO_FILE else [BASE_INFO_FILE, INFO_FILE]
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(data.get("systems"), dict):
            continue
        merged["updated"] = data.get("updated") or merged["updated"]
        for uid, entry in data["systems"].items():
            if isinstance(entry, dict):
                merged["systems"].setdefault(uid, {}).update(entry)
        if isinstance(data.get("media_types"), dict):
            merged["media_types"] = {**merged.get("media_types", {}), **data["media_types"]}
    return merged


def save_info(data):
    INFO_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(INFO_FILE.parent), prefix=".systems-info-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, INFO_FILE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load(with_cores=False):
    """Liste des systèmes (ordre du fichier) : dictionnaires fusionnant XML et compagnon."""
    try:
        root = ET.parse(XML_FILE).getroot()
    except (OSError, ET.ParseError):
        return []
    info = load_info()["systems"]
    out = []
    for node in root.findall("system"):
        uid, name = node.get("uuid", ""), node.get("name", "")
        if not uid or not name:
            continue
        d = node.find("descriptor")
        d = d if d is not None else ET.Element("descriptor")
        p = node.find("properties")
        p = p if p is not None else ET.Element("properties")
        sc = node.find("scraper")
        extra = info.get(uid, {})
        try:
            ss_id = int((sc.get("screenscraper") if sc is not None else "") or 0)
        except ValueError:
            ss_id = 0
        date = p.get("releasedate", "")
        item = {
            "uuid": uid, "id": name, "name": node.get("fullname") or name,
            "folder": (d.get("path") or "").replace("%ROOT%/", "") or name,
            "ext": sorted(clean_exts(d.get("extensions")) | {e.lower() for e in extra.get("extensions_extra", [])}),
            "ext_recalbox": d.get("extensions", ""), "ext_types": d.get("extension.types", ""),
            "ss_id": ss_id, "type": p.get("type", ""), "releasedate": date,
            "year": int(date[:4]) if date[:4].isdigit() else 0,
            "brand": p.get("manufacturer", ""),
            "pad": p.get("pad", ""), "keyboard": p.get("keyboard", ""), "mouse": p.get("mouse", ""),
            "lightgun": p.get("lightgun", ""), "retroachievements": p.get("retroachievements", "") == "1",
            "igdb": extra.get("igdb") or "", "aliases": list(extra.get("aliases", [])),
            "custom": bool(extra.get("custom")),
            "ss": extra.get("ss") or {}, "media": extra.get("media") or {},
            "cores": sum(len(e.findall("core")) for e in node.findall("emulatorList/emulator")),
        }
        if with_cores:
            item["emulators"] = [{"emulator": e.get("name", ""), "core": c.get("name", ""), "priority": c.get("priority", "")}
                                 for e in node.findall("emulatorList/emulator") for c in e.findall("core")]
        out.append(item)
    return out


def by_folder():
    """nom de dossier (et alias), en minuscules -> système."""
    out = {}
    for s in load():
        for key in [s["id"], s["folder"], *s["aliases"]]:
            out.setdefault(key.lower(), s)
    return out
