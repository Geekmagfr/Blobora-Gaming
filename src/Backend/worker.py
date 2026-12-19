#!/usr/bin/env python3
"""Worker interne appelé par les routes Portal ; il n’écoute aucun port réseau."""

import base64
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNTIME = Path(os.environ.get("BLOBORA_GAMING_RUNTIME", "/tmp/blobora-gaming"))
CONFIG = Path(os.environ.get("BLOBORA_GAMING_CONFIG", str(RUNTIME / "scraper.ini")))
LOG = RUNTIME / "scrap.log"
JOB = RUNTIME / "scrap-job.json"
MAX_LINES = 2000

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "scraper"))
import gamelist_edit as gl_edit
import runner as scrap_runner
import saves_catalog
import save_readers


def fail(message):
    return {"ok": False, "error": str(message)}


def root_path(value):
    root = Path(str(value or "")).resolve()
    if not root.is_dir() or root == Path("/"):
        raise ValueError("Le dossier ROM configuré est introuvable ou trop large.")
    return root


def state_job():
    try:
        return json.loads(JOB.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_job(data):
    RUNTIME.mkdir(parents=True, exist_ok=True)
    tmp = JOB.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, JOB)


def process_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def scrap_status(since=0):
    job = state_job()
    all_lines = LOG.read_text(encoding="utf-8", errors="replace").splitlines() if LOG.is_file() else []
    lines = all_lines[-MAX_LINES:]
    base = max(0, len(all_lines) - MAX_LINES)
    done, system, current, total = 0, "", 0, 0
    for line in lines:
        m = scrap_runner.RE_SYSTEM.match(line)
        if m:
            system, total, current = m.group(1), int(m.group(2)), 0
        elif scrap_runner.RE_NONE.match(line) or scrap_runner.RE_DONE.match(line):
            done += 1
            current, total = 0, 0
        else:
            g = scrap_runner.RE_GAME.match(line)
            if g:
                current, total = int(g.group(1)), int(g.group(2))
    running = process_alive(job.get("pid"))
    total_systems = int(job.get("total_systems", 0))
    fraction = min(1.0, (done + (current / total if total else 0)) / total_systems) if running and total_systems else (1.0 if not running and job.get("exit_code") == 0 else 0.0)
    offset = max(0, int(since) - base)
    return {"ok": True, "running": running, "lines": lines[offset:], "next": base + len(lines),
            "exit_code": job.get("exit_code"), "stopped": bool(job.get("stopped")), "target": job.get("target", ""),
            "progress": {"fraction": fraction, "system": system, "i": current, "n": total,
                          "systems_done": done, "systems_total": total_systems},
            "started": bool(job.get("started"))}


def start_scrap(root, params, overrides=None):
    RUNTIME.mkdir(parents=True, exist_ok=True)
    previous = state_job()
    if process_alive(previous.get("pid")):
        raise RuntimeError("Un scraping est déjà en cours.")
    command, total = scrap_runner.ScrapJob().build_command(root, params)
    temp = None
    if overrides is not None:
        clean = []
        for item in overrides:
            if not isinstance(item, dict):
                raise ValueError("Saisie de scraping invalide.")
            system, rel = item.get("system"), item.get("file")
            ids = {k: str(item.get(k) or "").strip() for k in ("screenscraper", "igdb")}
            if any(v and not (v.isdigit() and len(v) <= 10) for v in ids.values()):
                raise ValueError("Un identifiant de jeu ne contient que des chiffres.")
            if not isinstance(system, str) or not isinstance(rel, str) or not rel:
                raise ValueError("Saisie de scraping invalide.")
            game = (root / system / rel).resolve()
            if root not in game.parents or not game.is_file():
                raise ValueError("Jeu introuvable dans le dossier ROM.")
            if any(ids.values()) or item.get("rescrape") is True:
                clean.append({"system": system, "file": rel, **ids, **({"rescrape": True} if item.get("rescrape") is True else {})})
        if not clean:
            raise ValueError("Saisissez un identifiant ou demandez un nouveau scraping.")
        temp = RUNTIME / ("overrides-" + str(int(time.time())) + ".json")
        temp.write_text(json.dumps(clean, ensure_ascii=False), encoding="utf-8")
        command = [sys.executable, "-u", str(HERE / "scraper" / "scraper.py"), "--roms", str(root), "--overrides", str(temp)]
        translator = params.get("translator")
        if translator in scrap_runner.TRANSLATORS:
            command += ["--translator", translator]
        if params.get("overwrite_manual") is True:
            command.append("--overwrite-manual")
        total = len({item["system"] for item in clean})
    if not scrap_runner.deps_ok():
        raise RuntimeError("Le worker Python requiert le module requests.")
    command_file = RUNTIME / "scrap-command.json"
    command_file.write_text(json.dumps({"command": command, "target": root.name, "total_systems": total,
                                       "overrides": str(temp) if temp else ""}), encoding="utf-8")
    job = {"pid": 0, "target": root.name, "total_systems": total,
           "started": time.time(), "exit_code": None, "stopped": False,
           "overrides": str(temp) if temp else ""}
    save_job(job)
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--run-scrap", str(command_file)],
                            cwd=str(HERE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env=env, start_new_session=(os.name != "nt"))
    job["pid"] = proc.pid
    save_job(job)
    return {"ok": True, "started": True, "target": root.name, "total_systems": total}


def run_scrap_process(command_file):
    command_path = Path(command_file).resolve()
    if RUNTIME.resolve() not in command_path.parents:
        return 2
    data = json.loads(command_path.read_text(encoding="utf-8"))
    with LOG.open("w", encoding="utf-8") as sortie:
        process = subprocess.Popen(data["command"], cwd=str(HERE), stdout=sortie, stderr=subprocess.STDOUT,
                                   env=dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8"))
        code = process.wait()
    job = state_job()
    job["exit_code"] = code
    save_job(job)
    temporary = data.get("overrides") or ""
    if temporary:
        try: Path(temporary).unlink()
        except OSError: pass
    try: command_path.unlink()
    except OSError: pass
    return code


def run(data):
    op = data.get("op")
    root = root_path(data.get("root")) if data.get("root") else None
    p = data.get("params") if isinstance(data.get("params"), dict) else {}
    if op == "edit-status":
        return {"ok": True, "edit": True, "stale": gl_edit.stale_systems(root)}
    if op == "edit-manual":
        return {"ok": True, "games": gl_edit.manual_fields(root, p.get("system", ""))}
    if op == "edit-save":
        return {"ok": True, **gl_edit.save_fields(root, p.get("system"), p.get("file"), p.get("fields"))}
    if op == "edit-restore":
        return {"ok": True, "restored": gl_edit.restore_field(root, p.get("system"), p.get("file"), str(p.get("field") or ""))}
    if op == "edit-reapply":
        return {"ok": True, "games": gl_edit.reapply(root, p.get("system", ""))}
    if op == "scrap-options":
        desc = scrap_runner.describe()
        return {"ok": "error" not in desc, **desc, "deps": scrap_runner.deps_ok(), "python": sys.version.split()[0], "running": scrap_status()['running']}
    if op == "scrap-config":
        return {"ok": True, **scrap_runner.ini_status()}
    if op == "scrap-config-save":
        return {"ok": True, "changed": scrap_runner.ini_update(p.get("set") or {}, p.get("clear") or []), **scrap_runner.ini_status()}
    if op == "scrap-test":
        return {"ok": True, "result": scrap_runner.test_service(p.get("service"))}
    if op == "scrap-unmatched":
        return {"ok": True, **scrap_runner.unmatched(root)}
    if op == "scrap-estimate":
        return {"ok": True, **scrap_runner.ScrapJob().estimate(root, p)}
    if op == "scrap-start":
        return start_scrap(root, p)
    if op == "scrap-override":
        return start_scrap(root, p, p.get("items") or [])
    if op == "scrap-status":
        return scrap_status(p.get("since", 0))
    if op == "saves-titledb-lookup":
        return saves_catalog.lookup(p.get("ids") or [])
    if op == "saves-titledb-sync":
        return saves_catalog.synchronize(p.get("ids") or [])
    if op == "saves-titledb-cover":
        return saves_catalog.download_cover(p.get("title_id"), p.get("url"))
    if op == "saves-read-progress":
        return save_readers.read_progress(p.get("title_id"), p.get("paths") or [])
    if op == "scrap-stop":
        job = state_job()
        pid = job.get("pid")
        if process_alive(pid):
            try:
                if os.name == "nt": os.kill(int(pid), signal.SIGTERM)
                else: os.killpg(int(pid), signal.SIGTERM)
                job["stopped"] = True
                save_job(job)
            except OSError:
                pass
        return {"ok": True, "stopping": True}
    if op == "edit-upload":
        temp = Path(str(p.get("temp") or "")).resolve()
        if RUNTIME.resolve() not in temp.parents or not temp.is_file():
            raise ValueError("Fichier d’envoi introuvable.")
        with temp.open("rb") as flux:
            path = gl_edit.store_upload(root, p.get("system"), p.get("file"), p.get("kind"),
                                        p.get("name"), flux, temp.stat().st_size)
        return {"ok": True, "path": path}
    if op == "edit-media-delete":
        system, rel, kind = p.get("system"), p.get("file"), p.get("kind")
        tag = gl_edit.kind_info(kind)[0]
        sdir = gl_edit.system_dir(root, system)
        rel = gl_edit.check_rel(sdir, rel)
        path = gl_edit.clean_media_path(p.get("path"))
        if kind == "map":
            cur = gl_edit.load_manual(root, system)["games"].get(rel, {}).get("maps") or current_maps(root, system, rel)
            maps = [m for m in cur if gl_edit.norm_rel(m["path"]) != gl_edit.norm_rel(path)]
            gl_edit.save_fields(root, system, rel, {"maps": maps})
        else:
            gl_edit.save_fields(root, system, rel, {tag: ""})
        removed = False
        if p.get("delete_file") is True and gl_edit.list_references(root, system, path) == 0:
            removed = gl_edit.delete_media_file(root, system, path)
        return {"ok": True, "file_removed": removed}
    raise ValueError("Opération interne inconnue.")


def current_maps(root, system, rel):
    tree = gl_edit.read_tree(gl_edit.system_dir(root, system) / "gamelist.xml")
    node = gl_edit.find_game(tree.getroot(), rel)
    if node is None:
        return []
    maps = node.find("maps")
    if maps is None:
        return []
    return [{"path": gl_edit.clean_media_path(m.get("path") or ""), "title": m.get("title") or ""} for m in maps.findall("map")]


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--run-scrap":
        raise SystemExit(run_scrap_process(sys.argv[2]))
    try:
        RUNTIME.mkdir(parents=True, exist_ok=True)
        incoming = json.loads(sys.stdin.read() or "{}")
        print(json.dumps(run(incoming), ensure_ascii=False))
    except Exception as exc:
        print(json.dumps(fail(str(exc)), ensure_ascii=False))
