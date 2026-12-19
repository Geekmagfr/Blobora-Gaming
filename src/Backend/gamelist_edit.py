"""gamelist_edit.py : modification des fiches (mode édition) depuis l'interface web.

Principe
  - Chaque correction est écrite dans le gamelist.xml du système (lisible par Recalbox / ES-DE),
    et recopiée dans un fichier « corrections » à côté du cache du scraper :
        app/scraper/cache/<dossier des roms>-<empreinte>/<système>.manual.json
  - Le scraper relit ce fichier : les champs corrigés à la main sont conservés lors d'un nouveau scrap
    (sauf demande explicite « écraser mes corrections »).
  - Si un outil tiers réécrit le gamelist.xml, la page détecte l'écart (empreinte) et propose de
    réappliquer les corrections.
Aucun chemin, aucun nom de balise ni aucune extension ne vient du navigateur sans validation.
Fonctionne sous Windows, macOS et Linux.
"""
import hashlib, json, os, re, shutil, tempfile, threading, unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE_BASE = Path(os.environ.get("BLOBORA_GAMING_CACHE", str(HERE / "scraper" / "cache")))
LOCK = threading.RLock()
BACKED = set()                                   # systèmes déjà sauvegardés pendant cette session du serveur

TEXT_LIMITS = {"name": 200, "desc": 20000, "developer": 200, "publisher": 200, "genre": 300,
               "players": 30, "region": 60, "lang": 60}
SIMPLE_FIELDS = set(TEXT_LIMITS) | {"releasedate", "rating", "favorite"}
# type de média -> (balise gamelist, dossier sous <système>/media, extensions autorisées, taille max en Mo)
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
MEDIA_KINDS = {
    "image": ("image", "images", IMG_EXT, 30), "box": ("box", "boxes", IMG_EXT, 30),
    "thumbnail": ("thumbnail", "wheels", IMG_EXT, 30), "fanart": ("fanart", "fanarts", IMG_EXT, 30),
    "titleshot": ("titleshot", "titleshots", IMG_EXT, 30), "marquee": ("marquee", "marquees", IMG_EXT, 30),
    "wheel": ("wheel", "wheels", IMG_EXT, 30), "boxart": ("boxart", "boxarts", IMG_EXT, 30),
    "screenshot": ("screenshot", "screenshots", IMG_EXT, 30),
    "video": ("video", "videos", {".mp4", ".webm", ".m4v", ".mkv", ".avi"}, 1000),
    "manual": ("manual", "manuals", {".pdf"}, 200),
    "map": ("maps", "maps", IMG_EXT, 30),
}
MAX_MAPS = 50
PROVIDER_DECL = '<?xml version="1.0" encoding="utf-8" standalone="yes"?>\n'


class EditError(ValueError):
    """Erreur de validation : le message est destiné à l'utilisateur."""


# ---------------------------------------------------------------- chemins
def nfc(s):
    return unicodedata.normalize("NFC", s)


def norm_rel(p):
    """'./Dossier\\jeu.zip' -> 'Dossier/jeu.zip' (forme NFC, séparateur /)."""
    p = nfc(str(p).strip().replace("\\", "/"))
    while p.startswith("./"):
        p = p[2:]
    return p


def system_dir(roms_root, system):
    roms_root = Path(roms_root)
    if not isinstance(system, str) or not system or system.startswith(".") or "/" in system or "\\" in system or "\x00" in system:
        raise EditError("Système invalide.")
    d = roms_root / system
    if not d.is_dir():
        raise EditError("Système introuvable.")
    return d


def check_rel(sdir, rel):
    rel = norm_rel(rel)
    if not rel or "\x00" in rel or any(part in ("..", "") for part in rel.split("/")):
        raise EditError("Fichier invalide.")
    full = (sdir / rel).resolve()
    base = sdir.resolve()
    if base != full and base not in full.parents:
        raise EditError("Fichier invalide.")
    return rel


def cache_dir(roms_root):
    """Même formule que scraper.py (dossier de cache distinct par dossier de roms)."""
    root = Path(roms_root)
    tag = hashlib.md5(str(root.resolve()).encode("utf-8")).hexdigest()[:6]
    return CACHE_BASE / f"{root.name or 'roms'}-{tag}"


def manual_path(roms_root, system):
    return cache_dir(roms_root) / f"{system.lower()}.manual.json"


def load_manual(roms_root, system):
    try:
        data = json.loads(manual_path(roms_root, system).read_text(encoding="utf-8"))
        if isinstance(data.get("games"), dict):
            return {"written_sha": str(data.get("written_sha") or ""), "games": data["games"]}
    except (OSError, ValueError, AttributeError):
        pass
    return {"written_sha": "", "games": {}}


def save_manual(roms_root, system, data):
    path = manual_path(roms_root, system)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=1))


def atomic_write(path, text):
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def sha_of(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


# ---------------------------------------------------------------- validation
def clean_value(field, value):
    if field in TEXT_LIMITS:
        if not isinstance(value, str):
            raise EditError(f"Valeur invalide pour « {field} ».")
        value = value.replace("\r\n", "\n").replace("\r", "\n").strip()
        if any(ord(c) < 32 and c != "\n" for c in value) or (field != "desc" and "\n" in value):
            raise EditError(f"Caractères non autorisés dans « {field} ».")
        if len(value) > TEXT_LIMITS[field]:
            raise EditError(f"« {field} » est trop long ({TEXT_LIMITS[field]} caractères au maximum).")
        if field == "genre":
            value = ", ".join(x.strip() for x in value.split(",") if x.strip())
        return value
    if field == "releasedate":
        v = str(value or "").strip()
        if not v:
            return ""
        m = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", v) or re.fullmatch(r"(\d{4})(\d{2})(\d{2})(?:T\d{6})?", v)
        if not m:
            raise EditError("Date invalide : utilisez AAAA, AAAA-MM ou AAAA-MM-JJ.")
        y, mo, d = int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1)
        try:
            datetime(y, mo, d)
        except ValueError:
            raise EditError("Date invalide.")
        if y < 1950 or y > 2100:
            raise EditError("Année hors limites (1950–2100).")
        return f"{y:04d}{mo:02d}{d:02d}T000000"
    if field == "rating":
        if value in ("", None):
            return ""
        try:
            r = float(value)
        except (TypeError, ValueError):
            raise EditError("Note invalide.")
        if not 0 <= r <= 1:
            raise EditError("La note doit être comprise entre 0 et 1.")
        return f"{r:.2f}"
    if field == "favorite":
        return "true" if value in (True, "true") else "false"
    raise EditError(f"Champ non modifiable : {field}")


def clean_media_path(value):
    """Chemin relatif au dossier du système (ex. ./media/images/x.png). Jamais absolu, jamais de « .. »."""
    if value == "":
        return ""
    v = norm_rel(value) if isinstance(value, str) else ""
    if (not v or v.startswith(("/", "~")) or ":" in v or ".." in v.split("/") or "\x00" in v or len(v) > 400):
        raise EditError("Chemin de média invalide.")
    return "./" + v


def clean_maps(value):
    if not isinstance(value, list) or len(value) > MAX_MAPS:
        raise EditError("Liste de cartes invalide.")
    out = []
    for m in value:
        if not isinstance(m, dict):
            raise EditError("Liste de cartes invalide.")
        title = str(m.get("title") or "").strip()
        if len(title) > 120 or any(ord(c) < 32 for c in title):
            raise EditError("Titre de carte invalide.")
        out.append({"path": clean_media_path(m.get("path")), "title": title})
    return [m for m in out if m["path"]]


def clean_fields(fields):
    if not isinstance(fields, dict) or not fields:
        raise EditError("Aucune modification.")
    out = {}
    for k, v in fields.items():
        if k in SIMPLE_FIELDS:
            out[k] = clean_value(k, v)
        elif k in {m[0] for m in MEDIA_KINDS.values() if m[0] != "maps"}:
            out[k] = clean_media_path(v)
        elif k == "maps":
            out[k] = clean_maps(v)
        else:
            raise EditError(f"Champ non modifiable : {k}")
    return out


# ---------------------------------------------------------------- gamelist.xml
def read_tree(gl):
    if not gl.exists():
        return ET.ElementTree(ET.Element("gameList"))
    try:
        tree = ET.parse(gl)
    except ET.ParseError:
        raise EditError("Le gamelist.xml de ce système est invalide : correction impossible.")
    if tree.getroot().tag.lower() != "gamelist":
        raise EditError("Le gamelist.xml de ce système est invalide : correction impossible.")
    return tree


def find_game(root, rel):
    for g in root.findall("game"):
        p = g.find("path")
        if p is not None and p.text and norm_rel(p.text) == rel:
            return g
    return None


def apply_to_node(root, rel, fields):
    node = find_game(root, rel)
    if node is None:
        node = ET.SubElement(root, "game")
        ET.SubElement(node, "path").text = "./" + rel
    for k, v in fields.items():
        if k == "maps":
            el = node.find("maps")
            if el is None:
                el = ET.SubElement(node, "maps")
            for ch in list(el):
                el.remove(ch)
            for m in v:
                ET.SubElement(el, "map", path=m["path"], title=m["title"])
            continue
        el = node.find(k)
        if el is None:
            if v == "":
                continue
            el = ET.SubElement(node, k)
        el.text = v or None


def backup_once(gl, system, force=False):
    """Sauvegarde gamelist-AAAA-MM-JJ-HH-MM.bak, une seule fois par système et par session du serveur."""
    key = str(gl.resolve())
    if (key in BACKED and not force) or not gl.exists():
        return None
    stamp = datetime.now().strftime("%Y-%m-%d-%H-%M")
    bak, n = gl.with_name(f"gamelist-{stamp}.bak"), 2
    while bak.exists():
        bak = gl.with_name(f"gamelist-{stamp}-{n}.bak")
        n += 1
    shutil.copy2(gl, bak)
    BACKED.add(key)
    return bak.name


def write_tree(tree, gl):
    root = tree.getroot()
    ET.indent(root, space="  ")
    atomic_write(gl, PROVIDER_DECL + ET.tostring(root, encoding="unicode") + "\n")


def save_fields(roms_root, system, rel, fields):
    """Écrit les champs dans gamelist.xml et dans le fichier de corrections. Renvoie les valeurs enregistrées."""
    sdir = system_dir(roms_root, system)
    rel = check_rel(sdir, rel)
    fields = clean_fields(fields)
    with LOCK:
        gl = sdir / "gamelist.xml"
        tree = read_tree(gl)
        backup = backup_once(gl, system)
        apply_to_node(tree.getroot(), rel, fields)
        write_tree(tree, gl)
        man = load_manual(roms_root, system)
        man["games"].setdefault(rel, {}).update(fields)
        man["written_sha"] = sha_of(gl)
        save_manual(roms_root, system, man)
    return {"saved": fields, "backup": backup}


def restore_field(roms_root, system, rel, field):
    """Retire une correction : le champ n'est plus verrouillé (sa valeur reviendra au prochain scrap)."""
    sdir = system_dir(roms_root, system)
    rel = check_rel(sdir, rel)
    with LOCK:
        man = load_manual(roms_root, system)
        g = man["games"].get(rel, {})
        if field in g:
            del g[field]
            if not g:
                del man["games"][rel]
            save_manual(roms_root, system, man)
    return True


def manual_fields(roms_root, system):
    sdir = system_dir(roms_root, system)
    man = load_manual(roms_root, system)
    return {rel: sorted(f) for rel, f in man["games"].items()}


def stale_systems(roms_root):
    """Systèmes dont le gamelist.xml ne correspond plus à ce que nous avons écrit (outil tiers, édition manuelle)."""
    out = []
    cd = cache_dir(roms_root)
    if not cd.is_dir():
        return out
    for mp in sorted(cd.glob("*.manual.json")):
        sysname = mp.name[: -len(".manual.json")]
        for d in Path(roms_root).iterdir():
            if d.is_dir() and d.name.lower() == sysname:
                man = load_manual(roms_root, d.name)
                if man["games"] and sha_of(d / "gamelist.xml") != man["written_sha"]:
                    out.append(d.name)
    return out


def reapply(roms_root, system):
    """Réécrit toutes les corrections dans le gamelist.xml (après son remplacement par un outil tiers)."""
    sdir = system_dir(roms_root, system)
    with LOCK:
        man = load_manual(roms_root, system)
        if not man["games"]:
            return 0
        gl = sdir / "gamelist.xml"
        tree = read_tree(gl)
        backup_once(gl, system, force=True)
        for rel, fields in man["games"].items():
            apply_to_node(tree.getroot(), rel, fields)
        write_tree(tree, gl)
        man["written_sha"] = sha_of(gl)
        save_manual(roms_root, system, man)
        return len(man["games"])


# ---------------------------------------------------------------- médias
def safe_stem(stem):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).rstrip(" .") or "_"


def sniff_ok(ext, head):
    """Vérifie que le contenu correspond à l'extension (signature des premiers octets)."""
    if ext == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == ".gif":
        return head[:6] in (b"GIF87a", b"GIF89a")
    if ext == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if ext == ".pdf":
        return b"%PDF-" in head[:1024]
    if ext in (".mp4", ".m4v"):
        return head[4:8] == b"ftyp"
    if ext in (".webm", ".mkv"):
        return head[:4] == b"\x1a\x45\xdf\xa3"
    if ext == ".avi":
        return head[:4] == b"RIFF" and head[8:12] == b"AVI "
    return False


def kind_info(kind):
    if kind not in MEDIA_KINDS:
        raise EditError("Type de média inconnu.")
    return MEDIA_KINDS[kind]


def store_upload(roms_root, system, rel, kind, filename, stream, length):
    """Reçoit un fichier (flux), le range dans <système>/media/<type>/<jeu>/ et renvoie son chemin './media/...'.
    Le nom de fichier d'origine ne sert qu'à connaître l'extension."""
    tag, folder, exts, max_mb = kind_info(kind)
    sdir = system_dir(roms_root, system)
    rel = check_rel(sdir, rel)
    ext = Path(str(filename or "")).suffix.lower()
    if ext not in exts:
        raise EditError("Format non accepté (" + ", ".join(sorted(exts)) + ").")
    if length <= 0:
        raise EditError("Fichier vide.")
    if length > max_mb * 1024 * 1024:
        raise EditError(f"Fichier trop volumineux ({max_mb} Mo au maximum).")
    stem = safe_stem(Path(rel).stem)
    dest_dir = sdir / "media" / folder / stem
    dest_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(dest_dir), prefix=".upload-", suffix=".part")
    sha, head, got = hashlib.sha1(), b"", 0
    try:
        with os.fdopen(fd, "wb") as f:
            while got < length:
                chunk = stream.read(min(1 << 16, length - got))
                if not chunk:
                    break
                if not head:
                    head = chunk[:2048]
                got += len(chunk)
                sha.update(chunk)
                f.write(chunk)
        if got != length:
            raise EditError("Envoi interrompu.")
        if not sniff_ok(ext, head):
            raise EditError("Le contenu du fichier ne correspond pas à son extension.")
        dest = dest_dir / f"{stem} upload-{sha.hexdigest()[:10]}{ext}"
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return "./" + dest.relative_to(sdir).as_posix()


def delete_media_file(roms_root, system, path):
    """Supprime le fichier d'un média (uniquement sous <système>/media/)."""
    sdir = system_dir(roms_root, system)
    p = clean_media_path(path)
    full = (sdir / norm_rel(p)).resolve()
    media = (sdir / "media").resolve()
    if media not in full.parents or not full.is_file():
        return False
    full.unlink()
    return True


def list_references(roms_root, system, path):
    """Nombre de références à ce média dans le gamelist (tous jeux, tous champs)."""
    sdir = system_dir(roms_root, system)
    try:
        tree = read_tree(sdir / "gamelist.xml")
    except EditError:
        return 0
    target = norm_rel(path)
    n = 0
    for el in tree.getroot().iter():
        ref = el.get("path") if el.tag == "map" else (el.text or "")
        if el.tag != "path" and ref and norm_rel(ref) == target:
            n += 1
    return n
