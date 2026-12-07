"""recalbox.py : dialogue avec une Recalbox sur le réseau local (mode Recalbox).

Canaux utilisés (d'après le code d'EmulationStation, dépôt gitlab.com/recalbox/recalbox) :
  - API REST sur le port 81 : systèmes, liste des jeux, fiches, images/boîtes/vidéos, état ;
  - commande UDP sur le port 1337 : « START|<système>|<fichier du jeu> » lance un jeu.
Tout passe par le serveur de la ludothèque : le navigateur ne parle jamais directement à la Recalbox.
Aucune écriture n'est faite sur la Recalbox dans cette version (consultation et lancement seulement).
"""
import json, re, socket, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

API_PORT = 81
UDP_PORT = 1337
TIMEOUT = 6
CACHE_TTL = 120                      # secondes : la collection distante est relue au plus toutes les 2 minutes
HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
MEDIA_KINDS = {"image", "box", "video"}   # les seuls médias que l'API sait renvoyer
TYPE_NAMES = {"arcade": "arcade", "console": "console", "handheld": "handheld", "computer": "computer",
              "virtual": "virtual", "engine": "engine", "port": "port", "fantasy": "fantasy"}

_cache = {"key": None, "at": 0.0, "data": None}
_lock = threading.Lock()


class RecalboxError(Exception):
    """Erreur destinée à l'utilisateur (Recalbox injoignable, réponse inattendue…)."""


def clean_host(host):
    host = str(host or "").strip()
    if host.startswith("[") or ":" in host:
        raise RecalboxError("Adresse invalide : indiquez un nom (recalbox.local) ou une adresse IPv4.")
    if not HOST_RE.match(host):
        raise RecalboxError("Adresse invalide : indiquez un nom (recalbox.local) ou une adresse IPv4.")
    return host


def api(host, path, raw=False, timeout=TIMEOUT):
    url = f"http://{clean_host(host)}:{API_PORT}{path}"
    req = Request(url, headers={"User-Agent": "Ludotheque", "Accept": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as r:
            data = r.read()
            return (data, r.headers.get("Content-Type", "")) if raw else json.loads(data.decode("utf-8") or "null")
    except HTTPError as e:
        if e.code == 404:
            raise FileNotFoundError(path)
        raise RecalboxError(f"La Recalbox a répondu {e.code}.")
    except (URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
        raise RecalboxError(f"Recalbox injoignable à l'adresse {host} ({type(e).__name__}).")
    except ValueError:
        raise RecalboxError("Réponse illisible de la Recalbox.")


def ping(host):
    """Teste la connexion. Renvoie {version, architecture} ou lève RecalboxError."""
    out = {"host": clean_host(host)}
    try:
        v = api(host, "/api/versions")
        out["versions"] = v if isinstance(v, dict) else {}
    except FileNotFoundError:
        out["versions"] = {}
    try:
        a = api(host, "/api/architecture")
        out["architecture"] = a.get("arch", "") if isinstance(a, dict) else str(a or "")
    except (FileNotFoundError, RecalboxError):
        out["architecture"] = ""
    return out


def _systems(host):
    data = api(host, "/api/systems")
    if not isinstance(data, dict) or not isinstance(data.get("systems"), list):
        raise RecalboxError("Réponse inattendue de la Recalbox (liste des systèmes).")
    types = (data.get("enumerations") or {}).get("systemTypes") or {}
    out = []
    for s in data["systems"]:
        if not isinstance(s, dict) or not s.get("name"):
            continue
        roots = [r for r in (s.get("romPath") or []) if isinstance(r, str) and r]
        if not roots:                               # systèmes virtuels (favoris, derniers joués…) : ignorés
            continue
        t = s.get("type")
        out.append({"id": s["name"], "name": s.get("fullName") or s["name"], "uuid": s.get("uuid", ""),
                    "brand": s.get("manufacturer", ""), "releasedate": s.get("releaseDate", ""),
                    "type": TYPE_NAMES.get(str(types.get(str(t), t)).lower(), str(types.get(str(t), t) or "")).lower(),
                    "extensions": s.get("extensions", ""), "roots": roots,
                    "readonly": bool((s.get("properties") or {}).get("isReadOnly")),
                    "port": bool((s.get("properties") or {}).get("isPort"))})
    return out


def _rel(path, roots):
    for r in roots:
        r = r.rstrip("/") + "/"
        if path.startswith(r):
            return path[len(r):]
    return path.rsplit("/", 1)[-1]


def library(host, force=False):
    """Collection de la Recalbox : {systems: [{id, name, …, games: [...]}]} (mise en cache 2 minutes)."""
    key = clean_host(host)
    with _lock:
        if not force and _cache["key"] == key and time.time() - _cache["at"] < CACHE_TTL:
            return _cache["data"]
    systems = _systems(host)

    def roms(s):
        try:
            data = api(host, f"/api/systems/{quote(s['id'], safe='')}/roms", timeout=20)
        except FileNotFoundError:
            return s, []
        games = []
        for g in (data or {}).get("roms") or []:
            if not isinstance(g, dict) or not g.get("path"):
                continue
            p = g["path"]
            games.append({"path": p, "rel": _rel(p, s["roots"]), "name": g.get("name") or p.rsplit("/", 1)[-1],
                          "publisher": g.get("publisher", ""), "developer": g.get("developer", ""),
                          "genre": g.get("genre", ""), "players": g.get("players", 0) or 0,
                          "rating": g.get("rating", 0) or 0, "favorite": bool(g.get("favorite"))})
        return s, games

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(roms, systems))
    out = []
    for s, games in results:
        if games:
            out.append({**s, "games": games})
    data = {"systems": out, "all_systems": systems, "at": time.time()}
    with _lock:
        _cache.update(key=key, at=time.time(), data=data)
    return data


def forget():
    with _lock:
        _cache.update(key=None, at=0.0, data=None)


def _game_path(system, path, roots_hint=None):
    if not isinstance(system, str) or not system or "/" in system:
        raise RecalboxError("Système invalide.")
    if not isinstance(path, str) or not path.startswith("/") or "/../" in path or "\x00" in path:
        raise RecalboxError("Jeu invalide.")
    return system, path


def game_info(host, system, path):
    system, path = _game_path(system, path)
    try:
        return api(host, f"/api/systems/{quote(system, safe='')}/roms/metadata/info/{quote(path, safe='')}")
    except FileNotFoundError:
        raise RecalboxError("Jeu introuvable sur la Recalbox.")


def game_media(host, system, path, kind):
    if kind not in MEDIA_KINDS:
        raise RecalboxError("Type de média inconnu.")
    system, path = _game_path(system, path)
    return api(host, f"/api/systems/{quote(system, safe='')}/roms/metadata/{kind}/{quote(path, safe='')}", raw=True, timeout=20)


def status(host):
    """Dernier événement d'EmulationStation (Action : rungame, endgame, systembrowsing…)."""
    try:
        d = api(host, "/api/status", timeout=4)
    except FileNotFoundError:
        return {}
    return d if isinstance(d, dict) else {}


def launch(host, system, path):
    """Lance un jeu sur la Recalbox (commande UDP « START|système|fichier »)."""
    system, path = _game_path(system, path)
    name = path.rsplit("/", 1)[-1]
    if "|" in system or "|" in name:
        raise RecalboxError("Nom de jeu non pris en charge par la commande de lancement (caractère « | »).")
    msg = f"START|{system}|{name}".encode("utf-8")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(msg, (socket.gethostbyname(clean_host(host)), UDP_PORT))
    except OSError as e:
        raise RecalboxError(f"Envoi de la commande impossible ({type(e).__name__}).")
    return True


def check_share(path, host=None):
    """Vérifie un partage monté (\\\\RECALBOX\\share ou /Volumes/share) : il doit contenir roms/."""
    if not path:
        return {"ok": False, "reason": "non renseigné"}
    p = Path(str(path))
    try:
        if not p.is_dir():
            return {"ok": False, "reason": "dossier introuvable (partage non monté ?)"}
        roms = p / "roms"
        if not roms.is_dir():
            return {"ok": False, "reason": "aucun dossier roms/ : ce n'est pas le partage d'une Recalbox"}
        if host:
            try:
                lib = library(host)
                names = {s["id"].lower() for s in lib["all_systems"]}
                found = {d.name.lower() for d in roms.iterdir() if d.is_dir()}
                if names and not (names & found):
                    return {"ok": False, "reason": "les dossiers de roms/ ne correspondent pas à cette Recalbox"}
            except RecalboxError:
                pass
        return {"ok": True, "reason": ""}
    except OSError as e:
        return {"ok": False, "reason": f"illisible ({type(e).__name__})"}
