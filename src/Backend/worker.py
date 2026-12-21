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
import systemlist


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


def configured_roots(root, params):
    values = params.get("root_paths")
    if not isinstance(values, list) or not values:
        return [root]
    if len(values) > 100 or any(not isinstance(value, str) for value in values):
        raise ValueError("Liste de sources ROM invalide.")
    return [root_path(value) for value in values]


def group_systems(roots, systems):
    groups = {}
    for value in systems if isinstance(systems, list) else []:
        if not isinstance(value, str):
            raise ValueError("Système de scraping invalide.")
        match = re.fullmatch(r"@(\d+)\|(.+)", value)
        index, system = (int(match[1]), match[2]) if match else (0, value)
        if index >= len(roots):
            raise ValueError("Source ROM du système introuvable.")
        groups.setdefault(index, []).append(system)
    return groups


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
    roots = configured_roots(root, params)
    commands, temporaries, total = [], [], 0
    if overrides is not None:
        grouped = {}
        for item in overrides:
            if not isinstance(item, dict):
                raise ValueError("Saisie de scraping invalide.")
            system, rel = item.get("system"), item.get("file")
            ids = {k: str(item.get(k) or "").strip() for k in ("screenscraper", "igdb")}
            if any(v and not (v.isdigit() and len(v) <= 10) for v in ids.values()):
                raise ValueError("Un identifiant de jeu ne contient que des chiffres.")
            if not isinstance(system, str) or not isinstance(rel, str) or not rel:
                raise ValueError("Saisie de scraping invalide.")
            match = re.fullmatch(r"@(\d+)\|(.+)", system)
            index, system = (int(match[1]), match[2]) if match else (0, system)
            if index >= len(roots):
                raise ValueError("Source ROM du jeu introuvable.")
            rel = gl_edit.norm_rel(rel)
            game = (roots[index] / system / rel).resolve()
            if roots[index] not in game.parents or not game.is_file():
                raise ValueError("Jeu introuvable dans le dossier ROM.")
            if any(ids.values()) or item.get("rescrape") is True:
                grouped.setdefault(index, []).append({"system": system, "file": rel, **ids, **({"rescrape": True} if item.get("rescrape") is True else {})})
        if not grouped:
            raise ValueError("Saisissez un identifiant ou demandez un nouveau scraping.")
        indexes = grouped
        for index, clean in grouped.items():
            temp = RUNTIME / ("overrides-" + str(time.time_ns()) + ".json")
            temp.write_text(json.dumps(clean, ensure_ascii=False), encoding="utf-8")
            temporaries.append(str(temp))
            command = [sys.executable, "-u", str(HERE / "scraper" / "scraper.py"), "--roms", str(roots[index]), "--overrides", str(temp)]
            translator = params.get("translator")
            if translator in scrap_runner.TRANSLATORS:
                command += ["--translator", translator]
            if params.get("overwrite_manual") is True:
                command.append("--overwrite-manual")
            commands.append(command)
            total += len({item["system"] for item in clean})
    else:
        groups = group_systems(roots, params.get("systems", []))
        if not groups:
            raise ValueError("Sélectionnez au moins un système à scraper.")
        indexes = groups
        for index, selected in groups.items():
            local_params = {**params, "systems": selected}
            local_params.pop("root_paths", None)
            command, count = scrap_runner.ScrapJob().build_command(roots[index], local_params)
            commands.append(command)
            total += count
    if not scrap_runner.deps_ok():
        raise RuntimeError("Le worker Python requiert le module requests.")
    target = ", ".join(sorted({roots[index].name for index in indexes}))
    command_file = RUNTIME / "scrap-command.json"
    command_file.write_text(json.dumps({"commands": commands, "target": target, "total_systems": total,
                                       "overrides": temporaries}), encoding="utf-8")
    job = {"pid": 0, "target": target, "total_systems": total,
           "started": time.time(), "exit_code": None, "stopped": False}
    save_job(job)
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--run-scrap", str(command_file)],
                            cwd=str(HERE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env=env, start_new_session=(os.name != "nt"))
    job["pid"] = proc.pid
    save_job(job)
    return {"ok": True, "started": True, "target": target, "total_systems": total}


def start_systems_refresh():
    """Lance en arrière-plan l’actualisation des fiches et visuels de consoles."""
    RUNTIME.mkdir(parents=True, exist_ok=True)
    previous = state_job()
    if process_alive(previous.get("pid")):
        raise RuntimeError("Un scraping est déjà en cours.")
    command = [sys.executable, "-u", str(HERE / "scraper" / "scraper.py"), "--systems-refresh"]
    if not scrap_runner.deps_ok():
        raise RuntimeError("Le module Python « requests » est absent.")
    command_file = RUNTIME / "scrap-command.json"
    command_file.write_text(json.dumps({"commands": [command], "target": "Référentiel des systèmes",
                                       "total_systems": 1, "overrides": []}), encoding="utf-8")
    job = {"pid": 0, "target": "Référentiel des systèmes", "total_systems": 1,
           "started": time.time(), "exit_code": None, "stopped": False}
    save_job(job)
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--run-scrap", str(command_file)],
                            cwd=str(HERE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env=env, start_new_session=(os.name != "nt"))
    job["pid"] = proc.pid
    save_job(job)
    return {"ok": True, "started": True, "target": job["target"], "total_systems": 1}


def run_scrap_process(command_file):
    command_path = Path(command_file).resolve()
    if RUNTIME.resolve() not in command_path.parents:
        return 2
    data = json.loads(command_path.read_text(encoding="utf-8"))
    code = 0
    with LOG.open("w", encoding="utf-8") as sortie:
        for command in data.get("commands", []):
            process = subprocess.Popen(command, cwd=str(HERE), stdout=sortie, stderr=subprocess.STDOUT,
                                       env=dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8"))
            result = process.wait()
            if result != 0:
                code = result
    job = state_job()
    job["exit_code"] = code
    save_job(job)
    for temporary in data.get("overrides", []):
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
    if op == "scrap-translate":
        if scrap_status().get("running"):
            return fail("Un scraping est en cours. Attendez la fin avant de traduire.")
        import contextlib
        import requests
        import descriptions
        import scraper
        with contextlib.redirect_stdout(sys.stderr), requests.Session() as session:
            cfg = scraper.load_config()
            mode = p.get("translator", cfg["translator"])
            if mode not in scrap_runner.TRANSLATORS:
                return fail("Moteur de traduction inconnu.")
            translator = scraper.Translator(mode, cfg["deepl_key"], session)
            if p.get("all") is True:
                results = [descriptions.translate_lists(item, {"all": True}, translator)
                           for item in configured_roots(root, p)]
                return {"ok": all(result.get("ok") for result in results),
                        **{key: sum(result.get(key, 0) for result in results)
                           for key in ("translated", "protected", "failed", "skipped", "lists")}}
            return descriptions.translate_lists(root, p, translator)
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
        rows = []
        for index, item in enumerate(configured_roots(root, p)):
            result = scrap_runner.unmatched(item)
            for game in result.get("unmatched", []):
                game["system_label"] = str(game.get("system", ""))
                game["system"] = "@" + str(index) + "|" + game["system_label"]
                game["root"] = item.name
                rows.append(game)
        return {"ok": True, "unmatched": rows}
    if op == "scrap-estimate":
        roots = configured_roots(root, p)
        grouped = group_systems(roots, p.get("systems", []))
        results = []
        for index, selected in grouped.items():
            local_params = {**p, "systems": selected}
            local_params.pop("root_paths", None)
            result = scrap_runner.ScrapJob().estimate(roots[index], local_params)
            if result.get("error"):
                return fail(result["error"])
            for system in result.get("systems", []):
                system["root"] = roots[index].name
                system["name"] = roots[index].name + " · " + system.get("name", system.get("id", ""))
            results.append(result)
        if not results:
            return fail("Sélectionnez au moins un système à estimer.")
        totals = {key: sum(result.get(key, 0) for result in results)
                  for key in ("to_scrape", "seconds_min", "seconds_max")}
        services = {}
        for name in ("screenscraper", "igdb"):
            services[name] = {"enabled": any(result.get(name, {}).get("enabled") for result in results)}
            for key in ("calls_min", "calls_max"):
                if any(key in result.get(name, {}) for result in results):
                    services[name][key] = sum(result.get(name, {}).get(key, 0) for result in results)
            if name == "igdb":
                services[name]["calls_max"] = sum(result.get(name, {}).get("calls_max", 0) for result in results)
            else:
                services[name]["quota"] = next((result[name]["quota"] for result in results
                                                  if result.get(name, {}).get("quota")), None)
        return {"ok": True, **totals, **services,
                "new_only": all(result.get("new_only") for result in results),
                "refresh": any(result.get("refresh") for result in results),
                "systems": [system for result in results for system in result.get("systems", [])]}
    if op == "scrap-start":
        return start_scrap(root, p)
    if op == "scrap-systems-refresh":
        return start_systems_refresh()
    if op == "systems-info":
        return {"ok": True, "updated": systemlist.load_info().get("updated", ""),
                "systems": systemlist.load()}
    if op == "scrap-override":
        return start_scrap(root, p, p.get("items") or [])
    if op == "scrap-status":
        return scrap_status(p.get("since", 0))
    if op == "rom-catalog":
        import rom_catalog
        return rom_catalog.lookup(root, p.get("ids", []), p.get("root_index", 0))
    if op == "scrap-identify":
        import contextlib
        import requests
        from scraper import IGDB, parse_igdb
        with contextlib.redirect_stdout(sys.stderr), requests.Session() as session:
            client = IGDB({"igdb_client_id": os.getenv("IGDB_CLIENT_ID"),
                           "igdb_client_secret": os.getenv("IGDB_CLIENT_SECRET")}, session)
            if not client.enabled:
                return fail("Vérifiez les identifiants IGDB dans les réglages Gaming.")
            platform = client.platform_id(p["platform"])
            game = client.find_game(p["name"].replace(chr(92), " "), platform) if platform else None
            if not game:
                return fail("Aucun jeu correspondant sur cette plateforme.")
            meta = parse_igdb(game)
            result = {k: meta[k] for k in ("developer", "publisher", "genre", "releasedate", "players", "rating") if meta.get(k)}
            result.update(source="scraper", igdb_id=meta["id"], name=meta["name_fr"] or meta["name"],
                          description=meta["desc_en"][:4000], cover=meta["media"]["box"][0],
                          screenshot=meta["media"]["image"][0])
            return {"ok": True, "game": result}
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
