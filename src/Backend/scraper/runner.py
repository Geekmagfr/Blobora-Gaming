"""runner.py : prépare les commandes du worker Portal et suit le scraping.

Un seul scrap à la fois. Le script est exécuté dans un sous-processus (même Python que le serveur,
sans shell) avec des arguments validés : le navigateur ne peut jamais fournir une ligne de commande.
Fonctionne sous Windows, macOS et Linux.
"""
import configparser, importlib.util, json, os, re, shutil, signal, subprocess, sys, tempfile, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "scraper.py"
TRANSLATORS = {"auto", "deepl", "argos", "aucune"}
SERVICES = {"screenscraper", "igdb", "deepl"}
INI_FILE = Path(os.environ.get("BLOBORA_GAMING_CONFIG", str(HERE / "scraper.ini")))
MAX_LINES = 2000

RE_SYSTEM = re.compile(r"^\[(.+?)\] .* : (\d+) (?:jeu|système)")
RE_NONE = re.compile(r"^\[(.+?)\] aucun ")
RE_GAME = re.compile(r"^\s+\[(\d+)/(\d+)\] ")
RE_DONE = re.compile(r"^\s+=> ")


def deps_ok():
    return importlib.util.find_spec("requests") is not None


def describe():
    """Options et état de la configuration, lus dans le script lui-même (--describe)."""
    try:
        out = subprocess.run([sys.executable, str(SCRIPT), "--describe"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return {"error": f"Impossible de lancer le scraper : {e}"}
    if out.returncode != 0:
        return {"error": (out.stderr or out.stdout or "Échec").strip()[-400:]}
    try:
        return json.loads(out.stdout)
    except ValueError:
        return {"error": "Réponse illisible du scraper."}


def run_json(args, timeout=120):
    """Lance le script avec des options d'information et renvoie son JSON (ou {"error": ...})."""
    try:
        out = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"error": "Délai dépassé."}
    except (OSError, subprocess.SubprocessError) as e:
        return {"error": f"Impossible de lancer le scraper : {e}"}
    if out.returncode != 0:
        return {"error": (out.stderr or out.stdout or "Échec").strip()[-300:]}
    try:
        return json.loads(out.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": "Réponse illisible du scraper."}


def test_service(name):
    if name not in SERVICES:
        raise ValueError("Service inconnu.")
    return run_json(["--test", name], 60)


def unmatched(target_dir):
    return run_json(["--roms", str(target_dir), "--list-unmatched"], 60)


# ---------- scraper.ini : lecture masquée et modification sans toucher au reste du fichier ----------
INI_FIELDS = [  # (section, clé, secret, variable d'environnement)
    ("general", "roms", False, None),
    ("screenscraper", "devid", True, "SS_DEVID"),
    ("screenscraper", "devpassword", True, "SS_DEVPASSWORD"),
    ("screenscraper", "user", False, "SS_USER"),
    ("screenscraper", "password", True, "SS_PASSWORD"),
    ("igdb", "client_id", True, "IGDB_CLIENT_ID"),
    ("igdb", "client_secret", True, "IGDB_CLIENT_SECRET"),
    ("traduction", "mode", False, None),
    ("traduction", "deepl_key", True, "DEEPL_API_KEY"),
]
_FIELD = {f"{a}.{b}": (a, b, sec, env) for a, b, sec, env in INI_FIELDS}


def ini_status():
    """Valeurs du .ini. Les secrets ne sont jamais renvoyés : seulement « défini » ou non."""
    cp = configparser.ConfigParser(interpolation=None)
    damaged = False
    if INI_FILE.exists():
        try:
            cp.read(INI_FILE, encoding="utf-8")
        except configparser.Error:
            damaged = True
    fields = []
    for sec_name, key, secret, env in INI_FIELDS:
        val = cp.get(sec_name, key, fallback="").strip()
        item = {"id": f"{sec_name}.{key}", "secret": secret, "set": bool(val),
                "env": bool(env and os.environ.get(env))}
        if not secret:
            item["value"] = val
        fields.append(item)
    return {"found": INI_FILE.exists(), "file": INI_FILE.name, "fields": fields, "damaged": damaged}


def _clean(value):
    if not isinstance(value, str) or len(value) > 300 or any(ord(c) < 32 for c in value):
        raise ValueError("Valeur invalide (texte d'une ligne, 300 caractères au maximum).")
    return value.strip()


def _repair(lines):
    """Retire les lignes orphelines (texte sans « clé = » hors commentaire) laissées par une ancienne
    version de l'éditeur, et les lignes vides en double qui les accompagnent."""
    ok = re.compile(r"^[ \t]*(\[[^\]]+\]|[#;]|[^=:#;\s][^=:\r\n]*[=:])")
    if all(ok.match(l) or not l.strip() for l in lines):
        return lines
    out = []
    for l in lines:
        if l.strip() and not ok.match(l):
            continue
        if not l.strip() and out and not out[-1].strip():
            continue
        out.append(l)
    return out


def ini_update(changes, clear=()):
    """Remplace uniquement les lignes concernées (commentaires, ordre et fin de ligne conservés).
    Sauvegarde l'ancien fichier dans scraper.ini.bak. changes: {"section.cle": "valeur"}."""
    todo = {}
    for k, v in (changes or {}).items():
        if k not in _FIELD:
            raise ValueError(f"Réglage inconnu : {k}")
        v = _clean(v)
        if k == "traduction.mode" and v not in TRANSLATORS:
            raise ValueError("Moteur de traduction invalide.")
        if v == "" and _FIELD[k][2]:
            continue                                        # secret laissé vide = inchangé
        todo[k] = v
    for k in clear or ():
        if k not in _FIELD:
            raise ValueError(f"Réglage inconnu : {k}")
        todo[k] = ""
    if not todo:
        return False
    text = ""
    if INI_FILE.exists():
        with open(INI_FILE, encoding="utf-8", newline="") as f:
            text = f.read()
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = _repair(text.splitlines(keepends=True))
    sec_re, key_re = re.compile(r"^\s*\[([^\]]+)\]"), re.compile(r"^([ \t]*([^=:#;\s][^=:\r\n]*?)[ \t]*[=:][ \t]*)([^\r\n]*)(\r?\n?)$")
    for full, value in todo.items():
        sec_name, key = full.split(".")
        cur, found, last = None, None, None
        for i, line in enumerate(lines):
            m = sec_re.match(line)
            if m:
                cur = m.group(1).strip().lower()
                if cur == sec_name:
                    last = i
                continue
            if cur == sec_name and line.strip() and not line.lstrip().startswith(("#", ";")):
                last = i
                km = key_re.match(line)
                if km and km.group(2).strip().lower() == key:
                    found = (i, km)
                    break
        if found:
            i, km = found
            lines[i] = km.group(1) + value + (km.group(4) or eol)
        elif last is not None:
            if not lines[last].endswith(("\n", "\r")):
                lines[last] += eol
            lines.insert(last + 1, f"{key} = {value}{eol}")
        else:
            if lines and not lines[-1].endswith(("\n", "\r")):
                lines[-1] += eol
            lines += [f"{eol if lines else ''}[{sec_name}]{eol}", f"{key} = {value}{eol}"]
    new = "".join(lines)
    check = configparser.ConfigParser(interpolation=None)      # relecture avant d'écrire : jamais de fichier cassé
    try:
        check.read_string(new)
    except configparser.Error:
        raise ValueError("Modification annulée : le fichier obtenu serait illisible (scraper.ini n'a pas été touché).")
    for full, value in todo.items():
        sec_name, key = full.split(".")
        if check.get(sec_name, key, fallback="").strip() != value:
            raise ValueError("Modification annulée : la valeur ne serait pas relue correctement (scraper.ini n'a pas été touché).")
    if INI_FILE.exists():
        shutil.copy2(INI_FILE, INI_FILE.with_name(INI_FILE.name + ".bak"))
    # La configuration peut se trouver dans le stockage runtime de Portal
    # (le dossier du module est souvent monté en lecture seule).
    INI_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(INI_FILE.parent), prefix=".scraper-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(new)
        try:
            os.chmod(tmp, INI_FILE.stat().st_mode & 0o777 if INI_FILE.exists() else 0o600)
        except OSError:
            pass
        os.replace(tmp, INI_FILE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return True


class ScrapJob:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self._reset()

    def _reset(self):
        self.lines, self.base = [], 0
        self.running = False
        self.exit_code = None
        self.stopped = False
        self.total_systems = 0
        self.done_systems = 0
        self.system, self.i, self.n = "", 0, 0
        self.target = ""
        self.started = None

    # ---------- démarrage ----------
    def build_command(self, target_dir, params):
        """Valide les paramètres venus du navigateur et construit la commande. Lève ValueError."""
        target_dir = Path(target_dir)
        if not target_dir.is_dir():
            raise ValueError("Dossier cible introuvable.")
        present = sorted(d.name for d in target_dir.iterdir() if d.is_dir() and not d.name.startswith("."))
        cmd = [sys.executable, "-u", str(SCRIPT), "--roms", str(target_dir)]
        systems = params.get("systems")
        if systems is not None:
            if not isinstance(systems, list) or not systems or not all(isinstance(s, str) for s in systems):
                raise ValueError("Choisissez au moins un système.")
            bad = [s for s in systems if s not in present]
            if bad:
                raise ValueError(f"Système(s) inconnu(s) dans ce dossier : {', '.join(bad)}")
            cmd += ["--systems", *systems]
            total = len(systems)
        else:
            total = len(present)
        tr = params.get("translator")
        if tr:
            if tr not in TRANSLATORS:
                raise ValueError("Moteur de traduction invalide.")
            cmd += ["--translator", tr]
        hm = params.get("hash_max_mb")
        if hm is not None:
            if isinstance(hm, bool) or not isinstance(hm, int) or not -1 <= hm <= 1_000_000:
                raise ValueError("Taille maximale invalide.")
            cmd += ["--hash-max-mb", str(hm)]
        if params.get("refresh") is True and params.get("new_only") is True:
            raise ValueError("« Ignorer le cache » et « Nouveaux jeux seulement » sont incompatibles.")
        if params.get("new_only") is True:
            cmd.append("--new-only")
        if params.get("refresh") is True:
            cmd.append("--refresh")
        if params.get("keep_existing") is True:
            cmd.append("--keep-existing")
        return cmd, total

    def estimate(self, target_dir, params):
        cmd, _ = self.build_command(target_dir, params)
        return run_json(cmd[3:] + ["--estimate"], 90)

    def start_overrides(self, target_dir, items, cwd, translator=None, overwrite_manual=False):
        """Re-scrape des jeux dont l'identifiant a été saisi à la main. items: [{system, file, screenscraper, igdb}]."""
        target_dir = Path(target_dir).resolve()
        clean = []
        for it in items if isinstance(items, list) else []:
            if not isinstance(it, dict):
                raise ValueError("Saisie invalide.")
            sysname, rel = it.get("system"), it.get("file")
            ids = {k: str(it.get(k) or "").strip() for k in ("screenscraper", "igdb")}
            if any(v and not (v.isdigit() and len(v) <= 10) for v in ids.values()):
                raise ValueError("Un identifiant est un nombre (chiffres seulement).")
            rescrape = it.get("rescrape") is True
            if not any(ids.values()) and not rescrape:
                continue
            if not isinstance(sysname, str) or not isinstance(rel, str) or not rel or "\x00" in rel:
                raise ValueError("Saisie invalide.")
            sdir = (target_dir / sysname).resolve()
            fpath = (sdir / rel).resolve()
            if sdir.parent != target_dir or not (fpath == sdir or sdir in fpath.parents) or not fpath.exists():
                raise ValueError(f"Jeu introuvable : {sysname}/{rel}")
            clean.append({"system": sysname, "file": rel, **ids, **({"rescrape": True} if rescrape else {})})
        if not clean:
            raise ValueError("Saisissez au moins un identifiant.")
        fd, tmp = tempfile.mkstemp(prefix="scrap-ids-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(clean, f, ensure_ascii=False)
        cmd = [sys.executable, "-u", str(SCRIPT), "--roms", str(target_dir), "--overrides", tmp]
        if translator in TRANSLATORS:
            cmd += ["--translator", translator]
        if overwrite_manual is True:
            cmd.append("--overwrite-manual")
        self._launch(cmd, len({c["system"] for c in clean}), target_dir, cwd, cleanup=tmp)

    def start_systems_refresh(self, cwd, with_media=True):
        """Actualise le référentiel des systèmes depuis ScreenScraper (données, et visuels si demandé)."""
        cmd = [sys.executable, "-u", str(SCRIPT), "--systems-refresh"] + ([] if with_media else ["--no-media"])
        self._launch(cmd, 1, HERE.parent, cwd)

    def start(self, target_dir, params, cwd):
        cmd, total = self.build_command(target_dir, params)
        self._launch(cmd, total, target_dir, cwd)

    def _launch(self, cmd, total, target_dir, cwd, cleanup=None):
        if not deps_ok():
            raise ValueError("Le module Python « requests » est absent : lancez  pip install requests  puis relancez le serveur.")
        with self.lock:
            if self.running:
                if cleanup and os.path.exists(cleanup):
                    os.unlink(cleanup)
                raise RuntimeError("Un scrap est déjà en cours.")
            self._reset()
            env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
            flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
            self.proc = subprocess.Popen(cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, encoding="utf-8", errors="replace", bufsize=1,
                                         env=env, creationflags=flags)
            self.running, self.total_systems = True, total
            self.target, self.started = Path(target_dir).name, time.time()
        threading.Thread(target=self._read, args=(self.proc, cleanup), daemon=True).start()

    def _read(self, proc, cleanup=None):
        for raw in proc.stdout:
            line = raw.rstrip("\r\n")
            with self.lock:
                self.lines.append(line)
                if len(self.lines) > MAX_LINES:
                    del self.lines[0]
                    self.base += 1
                m = RE_SYSTEM.match(line)
                if m:
                    self.system, self.n, self.i = m.group(1), int(m.group(2)), 0
                elif RE_NONE.match(line) or RE_DONE.match(line):
                    self.done_systems += 1
                    self.i = self.n = 0
                else:
                    g = RE_GAME.match(line)
                    if g:
                        self.i, self.n = int(g.group(1)), int(g.group(2))
        code = proc.wait()
        if cleanup and os.path.exists(cleanup):
            try:
                os.unlink(cleanup)
            except OSError:
                pass
        with self.lock:
            self.exit_code, self.running = code, False

    # ---------- suivi ----------
    def status(self, since=0):
        with self.lock:
            since = max(since, self.base)
            frac = 1.0 if (not self.running and self.exit_code == 0) else 0.0
            if self.running and self.total_systems:
                part = (self.i / self.n) if self.n else 0
                frac = min(1.0, (self.done_systems + part) / self.total_systems)
            elif not self.running and self.total_systems:
                frac = min(1.0, self.done_systems / self.total_systems)
            return {"running": self.running, "lines": self.lines[since - self.base:],
                    "next": self.base + len(self.lines), "exit_code": self.exit_code,
                    "stopped": self.stopped, "target": self.target,
                    "progress": {"fraction": frac, "system": self.system, "i": self.i, "n": self.n,
                                 "systems_done": self.done_systems, "systems_total": self.total_systems},
                    "started": bool(self.started)}

    def stop(self):
        """Arrêt propre (le script conserve son cache) ; arrêt forcé si rien ne bouge au bout de 15 s."""
        with self.lock:
            proc = self.proc
            if not self.running or proc is None:
                return False
            self.stopped = True
        try:
            if os.name == "nt":
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                proc.terminate()
        except OSError:
            pass

        def force():
            time.sleep(15)
            if proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    pass
        threading.Thread(target=force, daemon=True).start()
        return True


JOB = ScrapJob()
