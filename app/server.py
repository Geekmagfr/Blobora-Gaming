#!/usr/bin/env python3
"""server.py : serveur local de la ludothèque.

Il sert la page d'accueil (index.html), les pages de app/pages/ et, pour chaque système
(dossier de roms/ ou de ROM-DEMO/), le gamelist.xml, les images, vidéos et manuels. Les ROM
elles-mêmes ne sont jamais servies. Fonctionne sous Windows, macOS et Linux.

Usage : python app/server.py [racine] [--roms-dir DOSSIER] [--port 8000] [--bind 127.0.0.1]

  racine      dossier de la ludothèque (contient index.html) ; défaut : dossier parent de app/
  --roms-dir  sous-dossier de la racine qui contient les dossiers de systèmes
              (défaut : « roms » s'il existe, sinon la racine elle-même)

Ce que le serveur peut écrire (uniquement depuis cet ordinateur, jamais en accès réseau) :
  - app/settings.json : le réglage « mode démo » ;
  - ROM-DEMO/         : la ludothèque factice, créée ou supprimée par les boutons de la page Paramètres.
  Il ne touche jamais à vos vrais dossiers de jeux.

Sécurité :
  - écoute par défaut uniquement cet ordinateur (127.0.0.1) ; en accès réseau, la page est en lecture seule ;
  - liste blanche : seuls index.html, app/pages/*, app/assets/*, app/systemlist.xml, app/systems-info.json, app/systems-media/*, app/version.json,
    les gamelist.xml et les images / vidéos / PDF des dossiers de systèmes sont servis ;
  - les actions d'écriture sont des POST à routes fixes, sans paramètre : vérification de l'hôte
    (anti « DNS rebinding »), de l'origine et d'un en-tête X-Admin.
"""
import argparse, functools, json, os, sys, tempfile, threading, time, unicodedata
from datetime import datetime, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, quote, unquote, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "scraper"))
import recalbox as rb                                     # noqa: E402  (app/recalbox.py)
import systemlist                                         # noqa: E402  (app/systemlist.py)
import gamelist_edit as gl_edit                            # noqa: E402  (app/gamelist_edit.py)
import demo as demo_mod                                  # noqa: E402  (même dossier)
import runner as scrap_runner                            # noqa: E402  (app/scraper/runner.py)

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}
TOP_FILES = {"", "index.html", "favicon.ico"}
APP_EXT = {".html", ".css", ".js", ".png", ".svg"}      # contenu de app/pages et app/assets
MEDIA_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".mp4", ".webm", ".m4v", ".mkv", ".avi", ".pdf"}
NOT_ROM_EXT = {".xml", ".txt", ".nfo", ".md", ".json", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".pdf",
               ".mp4", ".webm", ".srm", ".sav", ".state", ".cfg", ".ini", ".log", ".db", ".bak", ".tmp", ".sh"}
SKIP_DIRS = {"media", "downloaded_images", "downloaded_videos", "images", "videos", "manuals", "snaps", "saves"}
PROGRESS_PAUSE = 0.02                                    # secondes entre deux lignes de progression
MAX_FILES = 5000                                         # par système, pour la liste des jeux sans fiche
SETTINGS_FILE = HERE / "settings.json"
POST_ROUTES = {"/api/demo/start", "/api/demo/stop", "/api/demo/delete", "/api/scrap/start", "/api/scrap/stop",
               "/api/scrap/estimate", "/api/scrap/override", "/api/scrap/config", "/api/scrap/test", "/api/scrap/schedule",
               "/api/edit/mode", "/api/edit/save", "/api/edit/restore", "/api/edit/reapply", "/api/edit/rescrape",
               "/api/edit/media-delete", "/api/edit/upload", "/api/systems/refresh",
               "/api/source", "/api/remote/launch", "/api/remote/test", "/api/remote/settings"}
START_MODES = ("classic", "recalbox", "couch")
REMOTE_OFF = "Indisponible en mode Recalbox (consultation de la Recalbox). Repassez en mode classique."
MAX_JSON = 1_000_000
SETTINGS_LOCK = threading.Lock()


def load_settings():
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data):
    fd, tmp = tempfile.mkstemp(dir=str(HERE), prefix=".settings-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, SETTINGS_FILE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# ---------- scrap programmé (tant que le serveur tourne) ----------
SCHEDULE_DEFAULT = {"enabled": False, "frequency": "daily", "weekday": 0, "time": "03:00",
                    "last_run": "", "last_exit": None}


def get_schedule():
    return {**SCHEDULE_DEFAULT, **(load_settings().get("schedule") or {})}


def valid_schedule(d):
    if not isinstance(d, dict):
        raise ValueError("Programmation invalide.")
    freq = d.get("frequency", "daily")
    wd = d.get("weekday", 0)
    t = d.get("time", "03:00")
    if freq not in ("daily", "weekly") or not isinstance(wd, int) or isinstance(wd, bool) or not 0 <= wd <= 6:
        raise ValueError("Fréquence invalide.")
    try:
        datetime.strptime(t, "%H:%M")
    except (TypeError, ValueError):
        raise ValueError("Heure invalide (HH:MM).")
    return {"enabled": d.get("enabled") is True, "frequency": freq, "weekday": wd, "time": t}


def last_due(sch, now):
    """Dernier instant programmé <= now."""
    h, m = map(int, sch["time"].split(":"))
    cand = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if sch["frequency"] == "weekly":
        cand -= timedelta(days=(cand.weekday() - sch["weekday"]) % 7)
    if cand > now:
        cand -= timedelta(days=7 if sch["frequency"] == "weekly" else 1)
    return cand


def scheduler_loop(handler):
    """Lance un scrap incrémental du dossier roms à l'heure choisie, s'il n'y en a pas déjà un en cours.
    Un passage manqué (serveur éteint) est rattrapé au démarrage."""
    tracking = False
    while True:
        time.sleep(30)
        try:
            job = scrap_runner.JOB
            if tracking and not job.running:
                tracking = False
                with SETTINGS_LOCK:
                    st = load_settings()
                    st.setdefault("schedule", {})["last_exit"] = job.exit_code
                    save_settings(st)
            sch = get_schedule()
            if not sch["enabled"] or job.running or not handler.writable:
                continue
            now = datetime.now()
            due = last_due(sch, now)
            if sch["last_run"] and datetime.fromisoformat(sch["last_run"]) >= due:
                continue
            roms = handler.roms
            if not roms.is_dir() or roms == handler.root:
                continue
            with SETTINGS_LOCK:
                st = load_settings()
                st.setdefault("schedule", {}).update(last_run=now.isoformat(timespec="seconds"), last_exit=None)
                save_settings(st)
            job.start(roms, {"new_only": True}, handler.root)
            tracking = True
            print(f"  Scrap programmé lancé ({now:%Y-%m-%d %H:%M}).")
        except (OSError, ValueError, RuntimeError) as e:
            sys.stderr.write(f"  Scrap programmé : {e}\n")


def nfc(s):
    return unicodedata.normalize("NFC", s)


class Handler(SimpleHTTPRequestHandler):
    root = HERE.parent
    roms = HERE.parent          # renseignés dans main()
    strict_host = True
    writable = True

    # ---------- utilitaires ----------
    def reply(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def fail(self, code, message):
        self.reply(code, {"ok": False, "error": message})

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write("  %s  %s\n" % (self.log_date_time_string(), fmt % args))

    def host_ok(self):
        """Contre le « DNS rebinding » : en mode local, l'hôte doit être localhost / 127.0.0.1."""
        if not self.strict_host:
            return True
        host = (self.headers.get("Host") or "").strip().lower()
        name = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
        return name in LOOPBACK_HOSTS

    def translate_path(self, path):
        """Comme d'habitude, mais tolère les accents NFC / NFD (le disque et le gamelist.xml peuvent différer)."""
        p = super().translate_path(path)
        if os.path.exists(p):
            return p
        base = os.path.abspath(self.directory)
        rel = os.path.relpath(p, base)
        if rel.startswith(".."):
            return p
        for form in ("NFC", "NFD"):
            alt = os.path.join(base, unicodedata.normalize(form, rel))
            if os.path.exists(alt):
                return alt
        return p

    def allowed(self):
        """Liste blanche des chemins servis."""
        segs = [s for s in unquote(urlsplit(self.path).path).split("/") if s]
        if any(s.startswith(".") or "\\" in s or "\0" in s for s in segs):
            return False
        if len(segs) <= 1 and (segs[0] if segs else "") in TOP_FILES:
            return True
        if segs and segs[0] == "app":
            if segs in (["app", "systemlist.xml"], ["app", "systems-info.json"], ["app", "version.json"]):
                return True
            if (len(segs) == 4 and segs[1] == "systems-media"
                    and Path(segs[3]).suffix.lower() in (".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif")):
                return True
            return (len(segs) == 3 and segs[1] in ("pages", "assets")
                    and Path(segs[2]).suffix.lower() in APP_EXT)
        name = segs[-1].lower()
        if len(segs) >= 2 and name == "gamelist.xml":
            return True
        return len(segs) >= 2 and Path(name).suffix in MEDIA_EXT

    # ---------- réglages ----------
    def read_settings(self):
        return load_settings()

    def write_settings(self, data):
        with SETTINGS_LOCK:
            save_settings(data)

    def remote_host(self):
        """Adresse de la Recalbox si le mode Recalbox est actif, sinon None."""
        st = self.read_settings()
        if st.get("source") != "recalbox":
            return None
        return (st.get("recalbox") or {}).get("host") or "recalbox.local"

    def remote_settings(self):
        st = self.read_settings()
        r = st.get("recalbox") or {}
        return {"host": r.get("host") or "recalbox.local", "share": r.get("share") or ""}

    def browse_root(self):
        """Dossier actuellement parcouru par la ludothèque : ROM-DEMO si la démo est active, sinon roms."""
        return self.root / demo_mod.DEMO_DIR if self.read_settings().get("demo") else self.roms

    def edit_enabled(self):
        return bool(self.read_settings().get("edit")) and self.can_write() and not self.remote_host()

    def can_write(self):
        return bool(self.writable and self.host_ok())

    # ---------- bibliothèque ----------
    def systems_info(self):
        """dossier (et alias) -> {name, ext}, d'après app/systemlist.xml et app/systems-info.json."""
        return {k: {"name": v["name"], "ext": set(v["ext"])} for k, v in systemlist.by_folder().items()}

    def systems_ext(self):
        return {k: v["ext"] for k, v in self.systems_info().items()}

    def scrap_targets(self):
        """Dossiers que le scrap peut traiter : ROM-DEMO, et roms/ s'il existe vraiment."""
        info = self.systems_info()
        out = []
        for tid, d in (("demo", self.root / demo_mod.DEMO_DIR), ("roms", self.roms)):
            usable = d.is_dir() and d != self.root                 # jamais la racine elle-même
            entry = {"id": tid, "folder": d.name if d != self.root else "roms", "exists": usable, "systems": []}
            if usable:
                for sd in sorted(d.iterdir(), key=lambda p: p.name.lower()):
                    if sd.name.startswith(".") or not sd.is_dir():
                        continue
                    ext = info.get(sd.name.lower(), {}).get("ext", set())
                    n = len(self.list_roms(sd, ext))
                    if n:
                        entry["systems"].append({"id": sd.name, "name": info.get(sd.name.lower(), {}).get("name", sd.name),
                                                 "games": n, "scraped": (sd / "gamelist.xml").is_file()})
            out.append(entry)
        return out

    def list_roms(self, folder, exts):
        """Fichiers de jeu d'un système sans gamelist.xml (profondeur 3 maximum)."""
        out = []
        base = str(folder)
        for dirpath, dirnames, filenames in os.walk(base):
            depth = 0 if dirpath == base else os.path.relpath(dirpath, base).count(os.sep) + 1
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d.lower() not in SKIP_DIRS and depth < 3)
            for f in sorted(filenames):
                ext = os.path.splitext(f)[1].lower()
                if f.startswith(".") or not ext:
                    continue
                if (exts and ext not in exts) or (not exts and ext in NOT_ROM_EXT):
                    continue
                rel = os.path.relpath(os.path.join(dirpath, f), base).replace(os.sep, "/")
                out.append(nfc(rel))
                if len(out) >= MAX_FILES:
                    return out
        return out

    def remote_library(self, host, force=False):
        """Collection de la Recalbox (mode Recalbox) : rien du dossier local n'est repris."""
        share = self.remote_settings()["share"]
        try:
            lib = rb.library(host, force=force)
        except rb.RecalboxError as e:
            return {"ok": False, "remote": True, "unreachable": True, "host": host, "error": str(e), "systems": []}
        return {"ok": True, "remote": True, "host": host, "demo": False,
                "share": {"path": share, **rb.check_share(share, host)},
                "systems": [{"id": s["id"], "name": s["name"], "games": s["games"]} for s in lib["systems"]]}

    def library(self):
        """Systèmes du dossier actif (ROM-DEMO en mode démo, sinon roms/)."""
        host = self.remote_host()
        if host:
            return self.remote_library(host, force="refresh=1" in (urlsplit(self.path).query or ""))
        demo = bool(self.read_settings().get("demo"))
        rdir = self.root / demo_mod.DEMO_DIR if demo else self.roms
        res = {"ok": True, "demo": demo, "systems": []}
        if not rdir.is_dir():
            res["missing"] = rdir.name
            return res
        try:
            entries = sorted(rdir.iterdir(), key=lambda p: p.name.lower())
        except OSError as e:
            return {"ok": False, "error": f"Dossier illisible : {e}", "demo": demo, "systems": []}
        rel = rdir.relative_to(self.root).as_posix()
        prefix = "" if rel == "." else quote(rel) + "/"
        known = self.systems_ext()
        for d in entries:
            if d.name.startswith(".") or not d.is_dir():
                continue
            sid = nfc(d.name)
            entry = {"id": sid, "base": "/" + prefix + quote(d.name) + "/"}
            if (d / "gamelist.xml").is_file():
                entry["scraped"] = True
            elif sid.lower() in known:               # dossier de système connu, pas (encore) de scrap
                files = self.list_roms(d, known[sid.lower()])
                if not files:
                    continue
                entry["scraped"], entry["files"] = False, files
            else:
                continue
            res["systems"].append(entry)
        return res

    # ---------- GET / HEAD ----------
    def do_GET(self):
        if not self.host_ok():
            return self.fail(403, "Nom d'hôte non autorisé.")
        path = urlsplit(self.path).path
        if path == "/api/library":
            return self.reply(200, self.library())
        if path == "/api/settings":
            demo_dir = self.root / demo_mod.DEMO_DIR
            return self.reply(200, {"ok": True, "demo": bool(self.read_settings().get("demo")),
                                    "demo_dir": demo_mod.DEMO_DIR, "demo_exists": demo_dir.is_dir(),
                                    "edit": self.edit_enabled(),
                                    "source": "recalbox" if self.remote_host() else "local",
                                    "start_mode": self.read_settings().get("start_mode") or "classic",
                                    "recalbox": self.remote_settings(),
                                    "can_write": self.can_write()})
        if path == "/api/scrap/options":
            desc = scrap_runner.describe()
            return self.reply(200, {"ok": "error" not in desc, **desc, "deps": scrap_runner.deps_ok(),
                                    "python": sys.version.split()[0], "demo": bool(self.read_settings().get("demo")),
                                    "remote": bool(self.remote_host()),
                                    "targets": self.scrap_targets(), "running": scrap_runner.JOB.running,
                                    "schedule": get_schedule(),
                                    "can_write": self.can_write()})
        if path.startswith("/api/remote/"):
            return self.remote_get(path)
        if path == "/api/systems":
            counts = {}
            for t in self.scrap_targets():
                if t["id"] == ("demo" if self.read_settings().get("demo") else "roms"):
                    counts = {x["id"].lower(): x["games"] for x in t["systems"]}
            items = systemlist.load(with_cores=True)
            host = self.remote_host()
            if host:
                try:
                    lib = rb.library(host)
                except rb.RecalboxError as e:
                    return self.reply(200, {"ok": False, "remote": True, "error": str(e), "systems": []})
                counts = {s["id"].lower(): len(s["games"]) for s in lib["systems"]}
                names = {s["id"].lower(): s for s in lib["all_systems"]}
                known = {it["id"].lower() for it in items}
                items = [it for it in items if it["id"].lower() in names and not it["custom"]]
                for s in lib["all_systems"]:          # systèmes de la Recalbox absents de notre référentiel
                    if s["id"].lower() not in known:
                        y = s["releasedate"][:4]
                        items.append({"uuid": s["uuid"], "id": s["id"], "name": s["name"], "folder": s["id"], "ext": [],
                                      "ext_recalbox": s["extensions"], "ext_types": "", "ss_id": 0, "type": s["type"],
                                      "releasedate": s["releasedate"], "year": int(y) if y.isdigit() else 0,
                                      "brand": s["brand"], "pad": "", "keyboard": "", "mouse": "", "lightgun": "",
                                      "retroachievements": False, "igdb": "", "aliases": [], "custom": False,
                                      "ss": {}, "media": {}, "cores": 0, "emulators": []})
                for it in items:
                    it["games"] = counts.get(it["id"].lower(), 0)
                info = systemlist.load_info()
                return self.reply(200, {"ok": True, "remote": True, "systems": items, "updated": info.get("updated", ""),
                                        "media_types": info.get("media_types", {}), "can_write": False, "running": False})
            for it in items:
                it["games"] = sum(counts.get(k, 0) for k in {x.lower() for x in (it["id"], it["folder"], *it["aliases"])})
            info = systemlist.load_info()
            return self.reply(200, {"ok": True, "systems": items, "updated": info.get("updated", ""),
                                    "media_types": info.get("media_types", {}), "can_write": self.can_write(),
                                    "running": scrap_runner.JOB.running})
        if path == "/api/edit/status":
            if not self.edit_enabled():
                return self.reply(200, {"ok": True, "edit": False, "stale": []})
            return self.reply(200, {"ok": True, "edit": True, "stale": gl_edit.stale_systems(self.browse_root())})
        if path == "/api/edit/manual":
            if not self.edit_enabled():
                return self.fail(403, "Mode édition désactivé.")
            system = parse_qs(urlsplit(self.path).query).get("system", [""])[0]
            try:
                return self.reply(200, {"ok": True, "games": gl_edit.manual_fields(self.browse_root(), system)})
            except gl_edit.EditError as e:
                return self.fail(400, str(e))
        if path == "/api/scrap/config":
            return self.reply(200, {"ok": True, **scrap_runner.ini_status(), "can_write": self.can_write()})
        if path == "/api/scrap/unmatched":
            tid = parse_qs(urlsplit(self.path).query).get("target", [""])[0]
            target = {t["id"]: t for t in self.scrap_targets()}.get(tid)
            if not target or not target["exists"]:
                return self.fail(400, "Dossier cible indisponible.")
            res = scrap_runner.unmatched(self.root / demo_mod.DEMO_DIR if tid == "demo" else self.roms)
            return self.reply(200 if "error" not in res else 500, {"ok": "error" not in res, **res})
        if path == "/api/scrap/status":
            try:
                since = int(parse_qs(urlsplit(self.path).query).get("since", ["0"])[0])
            except ValueError:
                since = 0
            return self.reply(200, {"ok": True, **scrap_runner.JOB.status(since)})
        if path.startswith("/api/"):
            return self.fail(404, "Route inconnue.")
        if not self.allowed():
            return self.fail(403, "Accès refusé.")
        super().do_GET()

    def do_HEAD(self):
        if not self.host_ok() or not self.allowed():
            return self.fail(403, "Accès refusé.")
        super().do_HEAD()

    # ---------- POST : démo ----------
    def do_POST(self):
        route = urlsplit(self.path).path
        if route not in POST_ROUTES:
            return self.fail(404, "Route inconnue.")
        if not self.writable:
            return self.fail(403, "Écriture désactivée : le serveur est ouvert au réseau.")
        if not self.host_ok():
            return self.fail(403, "Nom d'hôte non autorisé.")
        if self.headers.get("X-Admin") != "1":
            return self.fail(403, "En-tête X-Admin manquant.")
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            return self.fail(403, "Origine non autorisée.")
        if route == "/api/edit/upload":
            return self.edit_upload()
        try:
            n = min(int(self.headers.get("Content-Length", "0")), MAX_JSON)
        except ValueError:
            n = 0
        body = self.rfile.read(n) if n > 0 else b""
        if route == "/api/source" or route.startswith("/api/remote/"):
            return self.remote_post(route, body)
        if self.remote_host() and (route.startswith("/api/demo/") or route in ("/api/scrap/start", "/api/scrap/override", "/api/systems/refresh")):
            return self.fail(409, REMOTE_OFF)
        if route == "/api/systems/refresh":
            try:
                params = json.loads(body.decode("utf-8")) if body else {}
                scrap_runner.JOB.start_systems_refresh(self.root, with_media=params.get("media") is not False)
                return self.reply(200, {"ok": True})
            except RuntimeError as e:
                return self.fail(409, str(e))
            except (ValueError, AttributeError, UnicodeDecodeError, OSError) as e:
                return self.fail(400, str(e))
        if route.startswith("/api/edit/"):
            return self.edit_action(route, body)
        if route.startswith("/api/scrap/"):
            return self.scrap_action(route, body)
        if scrap_runner.JOB.running:
            return self.fail(409, "Un scrap est en cours : attendez la fin ou arrêtez-le.")
        try:
            settings = self.read_settings()
            if route == "/api/demo/start":
                return self.stream_demo(settings)
            settings["demo"] = False
            self.write_settings(settings)
            if route == "/api/demo/delete":
                return self.reply(200, {"ok": True, "demo": False, "removed": demo_mod.remove(self.root)})
            return self.reply(200, {"ok": True, "demo": False})
        except (OSError, ValueError, KeyError) as e:
            sys.stderr.write(f"  Erreur démo : {e}\n")
            return self.fail(500, f"Échec : {e}")

    # ---------- mode Recalbox ----------
    def remote_get(self, path):
        host = self.remote_host()
        q = parse_qs(urlsplit(self.path).query)
        arg = lambda k: q.get(k, [""])[0]
        if not host:
            return self.fail(409, "Le mode Recalbox n'est pas actif.")
        try:
            if path == "/api/remote/status":
                return self.reply(200, {"ok": True, "status": rb.status(host)})
            if path == "/api/remote/game":
                return self.reply(200, {"ok": True, "info": rb.game_info(host, arg("system"), arg("path"))})
            if path == "/api/remote/media":
                data, ctype = rb.game_media(host, arg("system"), arg("path"), arg("kind"))
                if not data:
                    return self.fail(404, "Aucun média.")
                ctype = ctype.split(";")[0].strip() or "application/octet-stream"
                if not ctype.startswith(("image/", "video/")):
                    return self.fail(404, "Aucun média.")
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "max-age=3600")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(data)
                return None
        except FileNotFoundError:
            return self.fail(404, "Aucun média.")
        except rb.RecalboxError as e:
            return self.fail(502, str(e))
        return self.fail(404, "Route inconnue.")

    def remote_post(self, route, body):
        try:
            params = json.loads(body.decode("utf-8")) if body else {}
            if not isinstance(params, dict):
                raise ValueError("Paramètres invalides.")
            if route == "/api/source":
                src = params.get("source")
                if src not in ("local", "recalbox"):
                    raise ValueError("Source invalide.")
                if src == "recalbox" and scrap_runner.JOB.running:
                    return self.fail(409, "Un scrap est en cours : attendez la fin avant de passer en mode Recalbox.")
                with SETTINGS_LOCK:
                    st = load_settings()
                    st["source"] = src
                    save_settings(st)
                rb.forget()
                return self.reply(200, {"ok": True, "source": src})
            if route == "/api/remote/test":
                host = params.get("host") or self.remote_settings()["host"]
                return self.reply(200, {"ok": True, **rb.ping(host)})
            if route == "/api/remote/settings":
                with SETTINGS_LOCK:
                    st = load_settings()
                    r = dict(st.get("recalbox") or {})
                    if "host" in params:
                        r["host"] = rb.clean_host(params["host"])
                    if "share" in params:
                        share = str(params["share"] or "").strip()
                        if len(share) > 500 or "\x00" in share:
                            raise ValueError("Chemin du partage invalide.")
                        r["share"] = share
                    if "start_mode" in params:
                        if params["start_mode"] not in START_MODES:
                            raise ValueError("Mode de démarrage invalide.")
                        st["start_mode"] = params["start_mode"]
                    st["recalbox"] = r
                    save_settings(st)
                rb.forget()
                rs = self.remote_settings()
                return self.reply(200, {"ok": True, "recalbox": rs, "start_mode": st.get("start_mode", "classic"),
                                        "share": rb.check_share(rs["share"]) if rs["share"] else {"ok": False, "reason": "non renseigné"}})
            if route == "/api/remote/launch":
                host = self.remote_host()
                if not host:
                    return self.fail(409, "Le mode Recalbox n'est pas actif.")
                rb.launch(host, params.get("system"), params.get("path"))
                return self.reply(200, {"ok": True})
        except rb.RecalboxError as e:
            return self.fail(502 if "injoignable" in str(e) or "répondu" in str(e) else 400, str(e))
        except (ValueError, UnicodeDecodeError) as e:
            return self.fail(400, str(e))
        return self.fail(404, "Route inconnue.")

    def edit_action(self, route, body):
        job = scrap_runner.JOB
        try:
            params = json.loads(body.decode("utf-8")) if body else {}
            if not isinstance(params, dict):
                raise ValueError("Paramètres invalides.")
            if route == "/api/edit/mode":
                st = self.read_settings()
                st["edit"] = params.get("enabled") is True
                self.write_settings(st)
                return self.reply(200, {"ok": True, "edit": st["edit"]})
            if not self.edit_enabled():
                return self.fail(403, "Mode édition désactivé (Paramètres › Mode édition).")
            if job.running:
                return self.fail(409, "Un scrap est en cours : attendez la fin avant de modifier une fiche.")
            root, system, rel = self.browse_root(), params.get("system"), params.get("file")
            if route == "/api/edit/save":
                res = gl_edit.save_fields(root, system, rel, params.get("fields"))
                return self.reply(200, {"ok": True, **res})
            if route == "/api/edit/restore":
                gl_edit.restore_field(root, system, rel, str(params.get("field") or ""))
                return self.reply(200, {"ok": True})
            if route == "/api/edit/reapply":
                return self.reply(200, {"ok": True, "games": gl_edit.reapply(root, system)})
            if route == "/api/edit/rescrape":
                sdir = gl_edit.system_dir(root, system)
                item = {"system": system, "file": gl_edit.check_rel(sdir, rel), "rescrape": True,
                        "screenscraper": params.get("screenscraper"), "igdb": params.get("igdb")}
                job.start_overrides(root, [item], self.root, params.get("translator"), params.get("overwrite_manual") is True)
                return self.reply(200, {"ok": True})
            if route == "/api/edit/media-delete":
                kind = params.get("kind")
                tag = gl_edit.kind_info(kind)[0]
                sdir = gl_edit.system_dir(root, system)
                rel = gl_edit.check_rel(sdir, rel)
                path = gl_edit.clean_media_path(params.get("path"))
                if tag == "maps":
                    cur = gl_edit.load_manual(root, system)["games"].get(rel, {}).get("maps") or self.current_maps(root, system, rel)
                    maps = [m for m in cur if gl_edit.norm_rel(m["path"]) != gl_edit.norm_rel(path)]
                    gl_edit.save_fields(root, system, rel, {"maps": maps})
                else:
                    gl_edit.save_fields(root, system, rel, {tag: ""})
                removed = False
                if params.get("delete_file") is True and gl_edit.list_references(root, system, path) == 0:
                    removed = gl_edit.delete_media_file(root, system, path)
                return self.reply(200, {"ok": True, "file_removed": removed})
        except RuntimeError as e:
            return self.fail(409, str(e))
        except (gl_edit.EditError, ValueError, UnicodeDecodeError) as e:
            return self.fail(400, str(e))
        except OSError as e:
            sys.stderr.write(f"  Erreur édition : {e}\n")
            return self.fail(500, f"Échec : {e}")
        return self.fail(404, "Route inconnue.")

    def edit_upload(self):
        """Envoi d'un média : corps = fichier brut ; paramètres dans l'URL (system, file, kind, name)."""
        if not self.edit_enabled():
            return self.fail(403, "Mode édition désactivé (Paramètres › Mode édition).")
        if scrap_runner.JOB.running:
            return self.fail(409, "Un scrap est en cours : attendez la fin avant de modifier une fiche.")
        q = parse_qs(urlsplit(self.path).query)
        arg = lambda k: q.get(k, [""])[0]
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        try:
            root, system, rel, kind = self.browse_root(), arg("system"), arg("file"), arg("kind")
            path = gl_edit.store_upload(root, system, rel, kind, arg("name"), self.rfile, length)
            tag = gl_edit.kind_info(kind)[0]
            if tag == "maps":
                sdir = gl_edit.system_dir(root, system)
                rel_n = gl_edit.check_rel(sdir, rel)
                maps = list(gl_edit.load_manual(root, system)["games"].get(rel_n, {}).get("maps") or self.current_maps(root, system, rel_n))
                maps.append({"path": path, "title": arg("title")[:120]})
                gl_edit.save_fields(root, system, rel, {"maps": maps})
            else:
                gl_edit.save_fields(root, system, rel, {tag: path})
        except gl_edit.EditError as e:
            self.close_connection = True
            return self.fail(400, str(e))
        except OSError as e:
            self.close_connection = True
            return self.fail(500, f"Échec : {e}")
        return self.reply(200, {"ok": True, "path": path, "kind": kind})

    @staticmethod
    def current_maps(root, system, rel):
        """Cartes actuelles d'un jeu, lues dans le gamelist.xml."""
        try:
            tree = gl_edit.read_tree(gl_edit.system_dir(root, system) / "gamelist.xml")
        except gl_edit.EditError:
            return []
        node = gl_edit.find_game(tree.getroot(), rel)
        if node is None:
            return []
        return [{"path": gl_edit.clean_media_path(m.get("path") or ""), "title": m.get("title") or ""}
                for m in node.findall("maps/map") if m.get("path")]

    def scrap_action(self, route, body):
        job = scrap_runner.JOB
        if route == "/api/scrap/stop":
            return self.reply(200, {"ok": True, "stopping": job.stop()})
        try:
            params = json.loads(body.decode("utf-8")) if body else {}
            if not isinstance(params, dict):
                raise ValueError("Paramètres invalides.")
            if route == "/api/scrap/test":
                return self.reply(200, {"ok": True, "result": scrap_runner.test_service(params.get("service"))})
            if route == "/api/scrap/config":
                if job.running:
                    raise RuntimeError("Un scrap est en cours : attendez la fin avant de modifier la configuration.")
                changed = scrap_runner.ini_update(params.get("set") or {}, params.get("clear") or [])
                return self.reply(200, {"ok": True, "changed": changed, **scrap_runner.ini_status()})
            if route == "/api/scrap/schedule":
                new = valid_schedule(params)
                with SETTINGS_LOCK:
                    st = load_settings()
                    old = {**SCHEDULE_DEFAULT, **(st.get("schedule") or {})}
                    if new["enabled"] and not old["enabled"]:
                        old["last_run"] = datetime.now().isoformat(timespec="seconds")   # pas de rattrapage du passé
                    st["schedule"] = {**old, **new}
                    save_settings(st)
                return self.reply(200, {"ok": True, "schedule": get_schedule()})
            tid = params.get("target")
            targets = {t["id"]: t for t in self.scrap_targets()}
            if tid not in targets or not targets[tid]["exists"]:
                raise ValueError("Dossier cible indisponible (lancez la démo, ou créez le dossier roms).")
            target_dir = self.root / demo_mod.DEMO_DIR if tid == "demo" else self.roms
            if route == "/api/scrap/estimate":
                res = job.estimate(target_dir, params)
                return self.reply(200 if "error" not in res else 500, {"ok": "error" not in res, **res})
            if route == "/api/scrap/override":
                job.start_overrides(target_dir, params.get("items"), self.root, params.get("translator"))
                return self.reply(200, {"ok": True})
            job.start(target_dir, params, self.root)
        except RuntimeError as e:
            return self.fail(409, str(e))
        except (ValueError, UnicodeDecodeError, OSError) as e:
            return self.fail(400, str(e))
        return self.reply(200, {"ok": True})

    def stream_demo(self, settings):
        """Crée la démo en envoyant la progression ligne par ligne (JSON, une ligne par événement)."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.end_headers()

        def send(obj):
            self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            self.wfile.flush()

        def progress(done, total, text):
            send({"type": "progress", "done": done, "total": total, "text": text})
            time.sleep(PROGRESS_PAUSE)                 # rend le défilement lisible sur un disque rapide

        try:
            res = demo_mod.build(self.root, demo_mod.DEFAULT_GAMES, demo_mod.DEFAULT_SYSTEMS,
                                 log=lambda *_: None, progress=progress)
            settings["demo"] = True
            self.write_settings(settings)
            send({"type": "done", "ok": True, "demo": True, **res})
        except (OSError, ValueError, KeyError) as e:
            sys.stderr.write(f"  Erreur démo : {e}\n")
            try:
                send({"type": "done", "ok": False, "error": f"Échec : {e}"})
            except OSError:
                pass
        except (BrokenPipeError, ConnectionResetError):
            pass                                        # page fermée en cours de route

    def do_PUT(self):
        self.fail(405, "Méthode non autorisée.")

    do_DELETE = do_PATCH = do_PUT


def main():
    ap = argparse.ArgumentParser(description="Serveur local de la ludothèque")
    ap.add_argument("root", nargs="?", default=str(HERE.parent), help="racine de la ludothèque")
    ap.add_argument("--roms-dir", default=None, help="sous-dossier de la racine contenant les systèmes (défaut : roms, sinon la racine)")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--bind", default="127.0.0.1", help="127.0.0.1 = cet ordinateur seulement ; 0.0.0.0 = tout le réseau")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    if not (root / "index.html").is_file():
        sys.exit(f"index.html introuvable dans {root} : indiquez la racine de la ludothèque.")
    if args.roms_dir:
        roms = root / args.roms_dir
    else:
        roms = root / "roms" if (root / "roms").is_dir() else root
    try:
        roms_rel = Path(PurePosixPath(roms.relative_to(root).as_posix()))
    except ValueError:
        sys.exit("--roms-dir doit être un sous-dossier de la racine.")
    if ".." in roms_rel.parts:
        sys.exit(f"Dossier des systèmes interdit : {roms}")

    loopback = args.bind in ("127.0.0.1", "localhost", "::1")
    Handler.root, Handler.roms, Handler.strict_host, Handler.writable = root, roms, loopback, loopback
    try:
        httpd = ThreadingHTTPServer((args.bind, args.port), functools.partial(Handler, directory=str(root)))
    except OSError as e:
        sys.exit(f"Impossible d'ouvrir le port {args.port} : {e}\nUn autre serveur tourne peut-être déjà ; essayez --port {args.port + 1}.")

    with SETTINGS_LOCK:                             # mode de démarrage choisi dans Paramètres
        st = load_settings()
        mode = st.get("start_mode") or "classic"
        if mode in ("classic", "recalbox"):
            st["source"] = "local" if mode == "classic" else "recalbox"
            save_settings(st)
    demo = bool(st.get("demo")) and st.get("source") != "recalbox"
    if st.get("source") == "recalbox":
        print(f"Mode       : Recalbox ({(st.get('recalbox') or {}).get('host') or 'recalbox.local'})")
    print(f"Ludothèque : http://localhost:{args.port}/" + ("" if loopback else "   (accès réseau : démo non modifiable)"))
    print(f"Dossier    : {root / demo_mod.DEMO_DIR if demo else roms}" + ("   [MODE DÉMO]" if demo else ""))
    print("Ctrl+C pour arrêter.")
    if loopback:
        threading.Thread(target=scheduler_loop, args=(Handler,), daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServeur arrêté.")


if __name__ == "__main__":
    main()
