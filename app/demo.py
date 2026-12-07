#!/usr/bin/env python3
"""demo.py : crée (ou supprime) la ludothèque virtuelle ROM-DEMO. Windows, macOS, Linux.

  1. crée dans ROM-DEMO/ un dossier par système de app/systemlist.xml ;
  2. crée, d'après app/demo-games.txt, de petits fichiers factices portant le nom
     et l'extension d'un jeu, pour qu'un logiciel de scrap les trouve.

Il n'écrit jamais dans roms/ : tout reste dans ROM-DEMO/.

Usage :  python app/demo.py                 crée la démo (peut être relancé sans risque)
         python app/demo.py --remove        supprime ROM-DEMO/ (seulement si elle a été créée par ce script)
         python app/demo.py --games autre.txt --root /chemin/vers/ludothèque

Noms de fichiers : texte normalisé en Unicode NFC (accents identiques sur Windows, macOS et Linux),
caractères interdits sous Windows remplacés, noms réservés (CON, NUL…) et points ou espaces
finaux corrigés ; les doublons sont repérés sans tenir compte des majuscules ni de la forme des accents.
"""
import argparse, json, re, shutil, sys, unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEMO_DIR = "ROM-DEMO"
MARKER = ".demo-rom-folder"          # prouve que ROM-DEMO a été créé par ce script
DEFAULT_GAMES = HERE / "demo-games.txt"
DEFAULT_SYSTEMS = HERE / "systemlist.xml"

_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}


def nfc(s):
    return unicodedata.normalize("NFC", s)


def key(s):
    """Clé de comparaison de noms : indifférente à la casse et à la forme des accents."""
    return nfc(s).casefold()


def clean_name(name):
    """Rend un nom de fichier ou de dossier valide partout (Windows, macOS, Linux)."""
    n = nfc(name).replace(":", " -").replace("/", "-").replace("\\", "-")
    n = re.sub(r"\s+", " ", _FORBIDDEN.sub("", n)).strip()           # ? * " < > | et caractères de contrôle supprimés
    n = n.rstrip(" .") if not set(n) <= {"."} else "_"
    stem = n.split(".", 1)[0].strip().casefold()
    if stem in _RESERVED:
        n = "_" + n
    return n or "_"


def parse_games(path):
    """Lit demo-games.txt -> ([(système, [parties du chemin])], [avertissements])."""
    games, warns = [], []
    text = Path(path).read_text(encoding="utf-8-sig")            # accepte le BOM et les fins de ligne Windows
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p for p in line.replace("\\", "/").split("/") if p.strip()]
        if parts and parts[0].lower() in ("roms", DEMO_DIR.lower()):
            parts = parts[1:]
        if len(parts) < 2:
            warns.append(f"ligne {no} ignorée (format attendu : roms/<système>/<jeu>.<ext>) : {raw!r}")
            continue
        if any(p in (".", "..") for p in parts):
            warns.append(f"ligne {no} ignorée (« . » ou « .. » interdits) : {raw!r}")
            continue
        games.append((clean_name(parts[0]), [clean_name(p) for p in parts[1:]]))
    return games, warns


def load_systems(path=None):
    """Systèmes du référentiel app/systemlist.xml (dossiers et alias)."""
    import systemlist
    return {s["id"]: s for s in systemlist.load()}


def build(root=ROOT, games_file=DEFAULT_GAMES, systems_file=DEFAULT_SYSTEMS, log=print, progress=None):
    """Crée ROM-DEMO. Retourne un résumé {path, folders, created, existing, warnings}.

    progress(fait, total, texte) : appelé à chaque dossier ou fichier traité (barre de progression de la page)."""
    root = Path(root)
    demo = root / DEMO_DIR
    if demo.is_symlink():
        raise OSError(f"{DEMO_DIR} est un lien symbolique : refusé par précaution.")
    systems = load_systems(systems_file)
    games, warns = parse_games(games_file)

    demo.mkdir(exist_ok=True)
    marker = demo / MARKER
    if not marker.exists():
        marker.write_text("Dossier créé par app/demo.py (mode démo). Peut être supprimé sans danger.\n", encoding="utf-8")

    cache = {}                       # dossier -> {clé normalisée: nom réel}
    def existing(d):
        if d not in cache:
            cache[d] = {key(p.name): p.name for p in d.iterdir()} if d.is_dir() else {}
        return cache[d]

    def ensure_dir(parent, name):
        ex = existing(parent)
        k = key(name)
        if k in ex:
            return parent / ex[k], False
        d = parent / name
        d.mkdir()
        ex[k] = name
        return d, True

    total = len(systems) + len(games)
    done = 0

    def step(text):
        nonlocal done
        done += 1
        if progress:
            progress(done, total, text)

    folders = 0
    for sid in systems:
        _, made = ensure_dir(demo, clean_name(sid))
        folders += made
        step(f"📁 {clean_name(sid)}/")
    log(f"[1/2] Dossiers de systèmes : {len(systems)} ({folders} créés)")

    created = already = 0
    for sid, parts in games:
        if sid not in systems:
            warns.append(f"système inconnu de systemlist.xml : {sid!r} (dossier créé quand même)")
        else:
            ext = Path(parts[-1]).suffix.lower()
            if ext and systems[sid].get("ext") and ext not in [e.lower() for e in systems[sid]["ext"]]:
                warns.append(f"extension {ext} non déclarée pour {sid} dans systemlist.xml : {parts[-1]!r}")
        folder, _ = ensure_dir(demo, sid)
        for sub in parts[:-1]:
            folder, _ = ensure_dir(folder, sub)
        ex = existing(folder)
        fname = parts[-1]
        if key(fname) in ex:
            already += 1
            step(f"⏭️ {sid}/{fname} (déjà présent)")
            continue
        title = Path(fname).stem
        (folder / fname).write_text(
            f"Fichier factice de démonstration (aucun jeu réel).\nJeu : {title}\nSystème : {sid}\n", encoding="utf-8")
        ex[key(fname)] = fname
        created += 1
        step(f"📄 {sid}/{fname}")
    log(f"[2/2] Jeux factices : {created} créés, {already} déjà présents")
    for w in warns:
        log(f"  ! {w}")
    return {"path": str(demo), "folders": len(systems), "created": created, "existing": already, "warnings": warns}


def remove(root=ROOT):
    """Supprime ROM-DEMO, seulement si le marqueur prouve qu'il vient de ce script. Retourne True si supprimé."""
    demo = Path(root) / DEMO_DIR
    if not demo.is_dir() or demo.is_symlink() or not (demo / MARKER).is_file():
        return False
    shutil.rmtree(demo)
    return True


def main():
    ap = argparse.ArgumentParser(description="Crée ou supprime la ludothèque de démonstration (ROM-DEMO).")
    ap.add_argument("--root", default=str(ROOT), help="racine de la ludothèque (défaut : parent de app/)")
    ap.add_argument("--games", default=str(DEFAULT_GAMES), help="liste des jeux factices")
    ap.add_argument("--remove", action="store_true", help="supprimer ROM-DEMO")
    args = ap.parse_args()
    root = Path(args.root)
    if args.remove:
        if remove(root):
            print(f"{DEMO_DIR} supprimé.")
        else:
            sys.exit(f"Rien supprimé : {DEMO_DIR} est absent ou n'a pas été créé par ce script.")
        return
    try:
        res = build(root, args.games)
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"Échec : {e}")
    print(f"Terminé : {res['path']}")


if __name__ == "__main__":
    main()
