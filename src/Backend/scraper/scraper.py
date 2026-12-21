#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# =============================================================================
#  scraper.py - Génère des gamelist.xml au format Recalbox, en français
# =============================================================================
#
#  Rôle du script
#  --------------
#  Parcourt chaque dossier système du dossier des roms (roms/, ROM-DEMO/ ou
#  celui de votre choix) et produit un gamelist.xml compatible Recalbox
#  (EmulationStation), au même format que celui généré par Skraper. Toutes
#  les balises sont présentes dans chaque entrée, même lorsqu'elles n'ont pas
#  pu être remplies. Fonctionne sous Windows, macOS et Linux.
#
#  Les informations sont récupérées en trois étapes, par ordre de priorité :
#    1. ScreenScraper.fr en français : titre, synopsis FR, genre FR, médias
#       (capture, boîte, logo, vidéo, manuel).
#    2. IGDB (Twitch) pour compléter ce qui manque : date, développeur,
#       éditeur, genre, joueurs, note, jaquette, capture, et titre français
#       lorsque IGDB le connaît. Indispensable pour les consoles récentes.
#    3. Traduction automatique en français des descriptions restées en
#       anglais avec Argos Translate hors ligne, puis DeepL si nécessaire
#       et configuré. Sans traduction disponible, le texte original reste affiché.
#
#  Systèmes : la liste (nom, extensions, identifiants ScreenScraper et IGDB)
#  vient de app/systemlist.xml, le référentiel du projet.
#
#  Fichiers produits
#  -----------------
#    - <système>/gamelist.xml. S'il existe déjà, il est REMPLACÉ après une
#      sauvegarde horodatée <système>/gamelist-AAAA-MM-JJ-HH-MM.bak
#      (option --keep-existing : l'original est gardé et le résultat va dans
#      new.gamelist.xml) ;
#    - <système>/media/... : médias téléchargés ;
#    - app/scraper/scrap-report.csv : provenance du titre et de la
#      description de chaque jeu (pour repérer les traductions automatiques) ;
#    - app/scraper/cache/<dossier des roms>/<système>.json : cache des
#      résultats, pour ne pas réinterroger les API à chaque lancement
#      (--refresh pour forcer). Un cache distinct par dossier de roms.
#
#  Identifiants : fichier scraper.ini placé à côté du script, ou variables
#  d'environnement (prioritaires). Voir scraper.ini.
#
#  Utilisation : le worker Portal appelle ce script avec des options validées.
#  Les réglages, journaux et caches sont conservés dans le stockage privé du module.
#
#  Prérequis : Python 3.9 ou plus, module requests.
#  Optionnel : pip install argostranslate (traduction hors ligne).
# =============================================================================

import argparse
import configparser
import csv
import contextlib
import difflib
import hashlib
import io
import json
import os
import re
import shutil
import signal
import sys
import time
import unicodedata
import zlib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

try:
    import requests
except ImportError:
    sys.exit("Le module 'requests' est requis : pip install requests")

if sys.version_info < (3, 9):
    sys.exit("Python 3.9 ou plus est requis.")

# Affichage correct des accents dans le terminal (Windows, macOS, Linux) et sortie ligne par ligne
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
except AttributeError:
    pass

# -----------------------------------------------------------------------------
#  Paramètres généraux
# -----------------------------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent.parent          # dossier du module ; les ROM sont fournis par Portal
SYSTEMS_FILE = SCRIPT_DIR.parent / "systemlist.xml"   # référentiel des systèmes (format Recalbox)
RUNTIME_DIR = Path(os.environ.get("BLOBORA_GAMING_RUNTIME", str(SCRIPT_DIR)))
CONFIG_FILE = Path(os.environ.get("BLOBORA_GAMING_CONFIG", str(RUNTIME_DIR / "scraper.ini")))
CACHE_DIR = Path(os.environ.get("BLOBORA_GAMING_CACHE", str(RUNTIME_DIR / "cache")))
REPORT_FILE = RUNTIME_DIR / "scrap-report.csv"

SOFTWARE_NAME = "scraper.py"
USER_AGENT = "scraper.py/1.1 (generateur de gamelist Recalbox)"

# Ordre de préférence des régions pour les titres, dates et médias
REGION_PRIORITY = ["fr", "eu", "wor", "us", "ss", "jp"]

# Score minimal de ressemblance entre le nom du fichier et le titre trouvé
MATCH_THRESHOLD = 0.6

# Taille maximale (Mo) d'un fichier pour calculer CRC32/MD5 (les .nsp/.xci
# de Switch pèsent souvent plusieurs Go). Modifiable avec --hash-max-mb.
DEFAULT_HASH_MAX_MB = 512

# Balises d'une entrée <game>, dans l'ordre du gamelist.xml de référence
GAME_TAGS = ["path", "name", "desc", "rating", "releasedate", "developer",
             "publisher", "genreid", "genre", "players", "hash", "md5",
             "image", "box", "thumbnail", "video", "manual", "maps"]

# Balises d'une entrée <folder>
FOLDER_TAGS = ["path", "name", "desc", "image"]

# Sous-dossier de media/ pour chaque type de média
# balises écrites seulement si elles ont une valeur (corrections manuelles faites depuis l'interface web)
EXTRA_TAGS = ["titleid", "region", "lang", "favorite", "hidden", "fanart", "titleshot", "marquee", "wheel", "boxart", "screenshot"]

MEDIA_DIRS = {"image": "images", "box": "boxes", "thumbnail": "wheels",
              "video": "videos", "manual": "manuals"}

# Dossiers jamais parcourus à la recherche de jeux
IGNORED_DIRS = {"sauvegarde", "sauvegardes", "save", "saves", "imgs", "media", "images", "videos", "manuals", "boxes", "wheels",
                "downloaded_images", "downloaded_videos", "snap", "snaps"}

# Extensions jamais considérées comme des jeux (systèmes sans liste dédiée)
IGNORED_EXTENSIONS = {".xml", ".txt", ".nfo", ".md", ".pdf", ".png", ".jpg",
                      ".jpeg", ".gif", ".bmp", ".webp", ".mp4", ".mkv",
                      ".avi", ".cfg", ".ini", ".srm", ".sav", ".state",
                      ".db", ".bak", ".log", ".json", ".dat", ".url", ".lnk"}

# Jeux stockés sous forme de dossier (ex. jeux PS3 décompressés)
DIRECTORY_GAME_EXTENSIONS = {".ps3"}

# Correspondance dossier Recalbox -> nom affiché, plateforme IGDB, identifiant
# ScreenScraper de secours et extensions acceptées : lue dans app/systemlist.xml
# (champs name, igdb, ss_id, ext, aliases). Pour ajouter un système, modifiez ce
# fichier : il sert aussi à l'interface web. L'identifiant ScreenScraper est
# d'abord détecté automatiquement (champ nom_recalbox de l'API) ; ss_id ne sert
# qu'en secours.
def load_systems():
    """Référentiel app/systemlist.xml (+ app/systems-info.json) -> {dossier ou alias: infos}."""
    sys.path.insert(0, str(SCRIPT_DIR.parent))
    try:
        import systemlist
        items = systemlist.load()
    except Exception as exc:                                  # fichier absent ou invalide : on continue sans
        items = []
        print(f"  ! Référentiel des systèmes illisible ({type(exc).__name__}).")
    if not items:
        print("  ! app/systemlist.xml vide ou illisible : systèmes inconnus, détection automatique seulement.")
    out = {}
    for s in items:
        info = {"name": s["name"], "igdb": s["igdb"] or None, "ss": s["ss_id"] or None,
                "ext": set(s["ext"]) or None, "uuid": s["uuid"]}
        for key in [s["id"], s["folder"], *s["aliases"]]:
            out.setdefault(key.lower(), info)
    return out


SYSTEMS = {}      # rempli par main()

# Recalbox classe les jeux avec ses propres identifiants de genre (genreid).
# Valeurs principales : 256 Action, 257 Plates-formes, 259 FPS, 260 Shoot'em up,
# 262 Combat, 263 Beat'em up, 266 Rythme, 512 Aventure, 514 Point'n click,
# 515 Visual novel, 768 Jeu de rôles, 772 RPG tactique, 1024 Simulation,
# 1280 Stratégie, 1284 MOBA, 1285 Temps réel, 1286 Tour par tour,
# 1536 Sport, 1537 Course, 1792 Flipper, 2048 Plateau/cartes, 2304 Casual,
# 2816 Réflexion, 3072 Party game, 3328 Quiz, 3584 Casino,
# 3840 Compilation, 4352 Éducatif.

# Genres IGDB (toujours en anglais) -> (libellé français, genreid Recalbox)
IGDB_GENRES = {
    "Point-and-click": ("Aventure / Point'n click", 514),
    "Fighting": ("Combat", 262),
    "Shooter": ("Tir", 256),
    "Music": ("Musique / Rythme", 266),
    "Platform": ("Plates-formes", 257),
    "Puzzle": ("Réflexion", 2816),
    "Racing": ("Course", 1537),
    "Real Time Strategy (RTS)": ("Stratégie temps réel", 1285),
    "Role-playing (RPG)": ("Jeu de rôles", 768),
    "Simulator": ("Simulation", 1024),
    "Sport": ("Sport", 1536),
    "Strategy": ("Stratégie", 1280),
    "Turn-based strategy (TBS)": ("Stratégie au tour par tour", 1286),
    "Tactical": ("Tactique", 1280),
    "Hack and slash/Beat 'em up": ("Beat'em up", 263),
    "Quiz/Trivia": ("Quiz", 3328),
    "Pinball": ("Flipper", 1792),
    "Adventure": ("Aventure", 512),
    "Indie": ("Indépendant", 0),
    "Arcade": ("Arcade", 256),
    "Visual Novel": ("Visual novel", 515),
    "Card & Board Game": ("Cartes et plateau", 2048),
    "MOBA": ("MOBA", 1284),
}

# Genres IGDB qui ne décrivent pas vraiment le gameplay : utilisés en dernier
IGDB_WEAK_GENRES = {"Indie", "Arcade"}

# Mots-clés d'un genre français (ScreenScraper) -> genreid Recalbox.
# Testés dans l'ordre : les plus précis d'abord.
FR_GENRE_KEYWORDS = [
    ("rpg action", 769), ("action rpg", 769), ("tactique", 772),
    ("jeu de role", 768), ("rpg", 768),
    ("beat", 263), ("combat", 262), ("plate", 257), ("plateforme", 257),
    ("shoot", 260), ("fps", 259), ("premiere personne", 259), ("tir", 256),
    ("course", 1537), ("pilotage", 1537), ("flipper", 1792), ("sport", 1536),
    ("temps reel", 1285), ("tour par tour", 1286), ("strategie", 1280),
    ("reflexion", 2816), ("puzzle", 2816), ("simulation", 1024),
    ("point", 514), ("visual novel", 515), ("aventure", 512),
    ("plateau", 2048), ("cartes", 2048), ("musique", 266), ("rythme", 266),
    ("quiz", 3328), ("casino", 3584), ("educatif", 4352),
    ("compilation", 3840), ("party", 3072), ("action", 256),
]


# -----------------------------------------------------------------------------
#  Fonctions utilitaires
# -----------------------------------------------------------------------------

def to_native_path(path_str):
    """Convertit un chemin Git Bash (/d/Emulation) en chemin Windows
    (D:/Emulation) lorsque le script tourne sous Windows. Gère aussi « ~ »."""
    path_str = os.path.expanduser(path_str)
    if os.name == "nt":
        m = re.match(r"^/([a-zA-Z])(/.*)?$", path_str)
        if m:
            path_str = f"{m.group(1).upper()}:{m.group(2) or '/'}"
    return Path(path_str)


def strip_accents(text):
    """Retire les accents d'une chaîne (é -> e), pour les comparaisons."""
    return "".join(c for c in unicodedata.normalize("NFD", text)
                   if unicodedata.category(c) != "Mn")


def normalize_title(text):
    """Normalise un titre pour la comparaison : minuscules, sans accents,
    sans ponctuation, espaces simples."""
    text = strip_accents((text or "").lower())
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return text.strip()


def similarity(a, b):
    """Score de ressemblance entre deux titres, de 0 à 1. Un titre contenu
    dans l'autre (ex. 'Zelda Ocarina of Time' dans 'The Legend of Zelda:
    Ocarina of Time') obtient au moins 0.9."""
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    score = difflib.SequenceMatcher(None, na, nb).ratio()
    if len(na) > 3 and len(nb) > 3 and (na in nb or nb in na):
        score = max(score, 0.9)
    return score


def clean_rom_name(stem):
    """Déduit un titre de recherche à partir du nom de fichier : retire les
    balises [..] et (..), les identifiants Switch (0100...), les versions
    (v1.2.0, v131072) et les soulignés."""
    name = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", stem)
    name = re.sub(r"\b0100[0-9A-Fa-f]{12}\b", " ", name)
    name = re.sub(r"\bv\d+(\.\d+)*\b", " ", name, flags=re.IGNORECASE)
    name = name.replace("_", " ")
    name = re.sub(r"\s+", " ", name).strip(" -.")
    return name or stem


def format_date(value):
    """Convertit une date 'AAAA', 'AAAA-MM' ou 'AAAA-MM-JJ' au format
    Recalbox AAAAMMJJT000000. Renvoie '' si la date est absente."""
    if not value:
        return ""
    m = re.match(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", str(value))
    if not m:
        return ""
    return f"{m.group(1)}{m.group(2) or '01'}{m.group(3) or '01'}T000000"


def format_rating(value, scale):
    """Ramène une note sur une échelle donnée (20 pour ScreenScraper,
    100 pour IGDB) à une valeur entre 0 et 1, comme Recalbox."""
    try:
        v = float(value) / scale
    except (TypeError, ValueError):
        return ""
    return f"{max(0.0, min(1.0, v)):.2f}"


def genre_id_from_french(label):
    """Devine le genreid Recalbox à partir d'un libellé de genre français."""
    norm = normalize_title(label)
    for keyword, gid in FR_GENRE_KEYWORDS:
        if keyword in norm:
            return gid
    return 0


def compute_hashes(path, max_bytes):
    """Calcule le CRC32 et le MD5 (en majuscules) d'un fichier en une seule
    lecture. Renvoie ('', '') pour un dossier ou un fichier trop gros
    (max_bytes < 0 : pas de limite ; 0 : calcul désactivé)."""
    if not path.is_file():
        return "", ""
    if max_bytes == 0 or (max_bytes > 0 and path.stat().st_size > max_bytes):
        return "", ""
    crc = 0
    md5 = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            crc = zlib.crc32(chunk, crc)
            md5.update(chunk)
    return f"{crc & 0xFFFFFFFF:08X}", md5.hexdigest().upper()


def strip_credentials(url):
    """Retire les identifiants d'une URL (ScreenScraper les y place), pour
    obtenir un nom de fichier stable qui ne dépend pas du compte."""
    parts = urlsplit(url)
    secret = {"devid", "devpassword", "ssid", "sspassword", "softname"}
    query = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() not in secret]
    return urlunsplit(parts._replace(query=urlencode(query)))


def empty_meta():
    """Renvoie un dictionnaire de métadonnées vierge contenant toutes les
    balises, plus les champs techniques (id, source)."""
    meta = {tag: "" for tag in GAME_TAGS}
    meta.update(id="0", source="")
    return meta


# -----------------------------------------------------------------------------
#  Configuration
# -----------------------------------------------------------------------------

def load_config():
    """Lit scraper.ini puis applique les variables d'environnement, qui
    sont prioritaires. Renvoie un dictionnaire à plat."""
    ini = configparser.ConfigParser(interpolation=None)      # « % » autorisé dans les mots de passe
    if CONFIG_FILE.exists():
        try:
            ini.read(CONFIG_FILE, encoding="utf-8")
        except configparser.Error as exc:
            print(f"  ! {CONFIG_FILE.name} est illisible ({type(exc).__name__}) : corrigez-le ou réenregistrez "
                  "la configuration depuis la page Scrap.", file=sys.stderr)

    def get(section, key):
        return ini.get(section, key, fallback="").strip()

    cfg = {
        "roms": get("general", "roms"),
        "ss_devid": get("screenscraper", "devid"),
        "ss_devpassword": get("screenscraper", "devpassword"),
        "ss_user": get("screenscraper", "user"),
        "ss_password": get("screenscraper", "password"),
        "igdb_client_id": get("igdb", "client_id"),
        "igdb_client_secret": get("igdb", "client_secret"),
        "translator": get("traduction", "mode") or "auto",
        "deepl_key": get("traduction", "deepl_key"),
    }
    env_map = {
        "ss_devid": "SS_DEVID", "ss_devpassword": "SS_DEVPASSWORD",
        "ss_user": "SS_USER", "ss_password": "SS_PASSWORD",
        "igdb_client_id": "IGDB_CLIENT_ID",
        "igdb_client_secret": "IGDB_CLIENT_SECRET",
        "deepl_key": "DEEPL_API_KEY",
    }
    for key, env in env_map.items():
        if os.environ.get(env):
            cfg[key] = os.environ[env].strip()
    return cfg


# -----------------------------------------------------------------------------
#  Étape 1 : ScreenScraper.fr
# -----------------------------------------------------------------------------

class ScreenScraper:
    """Client minimal de l'API v2 de ScreenScraper.fr.

    Nécessite des identifiants développeur (devid / devpassword, à demander
    sur le forum ScreenScraper) et, de préférence, un compte utilisateur
    gratuit pour bénéficier de quotas plus élevés. Sans identifiants
    développeur, l'étape 1 est simplement ignorée."""

    BASE = "https://api.screenscraper.fr/api2/"

    def __init__(self, cfg, session):
        self.devid = cfg["ss_devid"]
        self.devpassword = cfg["ss_devpassword"]
        self.user = cfg["ss_user"]
        self.password = cfg["ss_password"]
        self.session = session
        self.enabled = bool(self.devid and self.devpassword)
        self.systems = None

    def _call(self, endpoint, **params):
        """Appelle un point d'entrée de l'API et renvoie le JSON, ou None.
        Désactive ScreenScraper pour la suite si les identifiants sont
        refusés ou si le quota du jour est atteint."""
        if not self.enabled:
            return None
        query = {"devid": self.devid, "devpassword": self.devpassword,
                 "softname": SOFTWARE_NAME, "output": "json"}
        if self.user:
            query.update(ssid=self.user, sspassword=self.password)
        query.update({k: v for k, v in params.items() if v not in (None, "")})

        for attempt in range(3):
            try:
                r = self.session.get(self.BASE + endpoint, params=query, timeout=60)
            except requests.RequestException as exc:
                print(f"    ScreenScraper injoignable ({type(exc).__name__}), nouvel essai...")
                time.sleep(5)
                continue
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError:
                    return None
            if r.status_code == 404:
                return None  # jeu non trouvé
            if r.status_code == 429:
                time.sleep(10)  # trop de requêtes simultanées
                continue
            if r.status_code in (401, 403, 423, 426, 430, 431):
                reasons = {401: "API fermée aux non-membres", 403: "identifiants développeur refusés",
                           423: "API fermée", 426: "logiciel refusé", 430: "quota du jour atteint",
                           431: "quota de roms non reconnues atteint"}
                print(f"  ! ScreenScraper désactivé : {reasons[r.status_code]}.")
                self.enabled = False
                return None
            time.sleep(2)
        return None

    def find_system_id(self, folder, display_name, fallback):
        """Trouve l'identifiant ScreenScraper d'un système : d'abord par le
        nom de dossier Recalbox (champ nom_recalbox), puis par le nom
        affiché, sinon renvoie la valeur de secours."""
        if self.systems is None:
            data = self._call("systemesListe.php")
            self.systems = (data or {}).get("response", {}).get("systemes", []) or []
        folder = folder.lower()
        for s in self.systems:
            noms = s.get("noms", {}) or {}
            recalbox = [x.strip().lower() for x in (noms.get("nom_recalbox") or "").split(",")]
            if folder in recalbox:
                return int(s["id"])
        target = normalize_title(display_name)
        for s in self.systems:
            noms = s.get("noms", {}) or {}
            names = [noms.get("nom_eu"), noms.get("nom_us")] + \
                    (noms.get("noms_commun") or "").split(",")
            if target and target in [normalize_title(n) for n in names if n]:
                return int(s["id"])
        return fallback

    def game_by_id(self, game_id):
        """Récupère un jeu à partir de son identifiant ScreenScraper (saisie manuelle)."""
        data = self._call("jeuInfos.php", gameid=game_id)
        jeu = (data or {}).get("response", {}).get("jeu")
        return jeu if jeu and jeu.get("id") else None

    def ping(self):
        """Teste les identifiants sans rien désactiver. Renvoie (code HTTP, JSON ou None).
        Avec un compte utilisateur : ssuserInfos (donne aussi les quotas) ; sinon ssinfraInfos."""
        query = {"devid": self.devid, "devpassword": self.devpassword,
                 "softname": SOFTWARE_NAME, "output": "json"}
        endpoint = "ssinfraInfos.php"
        if self.user:
            query.update(ssid=self.user, sspassword=self.password)
            endpoint = "ssuserInfos.php"
        r = self.session.get(self.BASE + endpoint, params=query, timeout=30)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None

    def quota(self):
        """Quotas du compte : {used, max, ko, max_ko, threads} ou None (pas de compte / échec)."""
        if not (self.enabled and self.user):
            return None
        try:
            code, data = self.ping()
        except requests.RequestException:
            return None
        u = ((data or {}).get("response") or {}).get("ssuser") or {}
        if code != 200 or not u:
            return None

        def num(k):
            try:
                return int(u.get(k))
            except (TypeError, ValueError):
                return None
        return {"used": num("requeststoday"), "max": num("maxrequestsperday"),
                "ko": num("requestskotoday"), "max_ko": num("maxrequestskoperday"),
                "threads": num("maxthreads")}

    def find_game(self, system_id, rom_path, search_name, crc, md5):
        """Cherche un jeu : d'abord par le fichier (nom, taille, empreintes),
        puis par recherche textuelle sur le titre nettoyé. Renvoie l'objet
        'jeu' de l'API, ou None."""
        params = {"systemeid": system_id, "romtype": "rom", "romnom": rom_path.name,
                  "crc": crc, "md5": md5}
        if rom_path.is_file():
            params["romtaille"] = rom_path.stat().st_size
        data = self._call("jeuInfos.php", **params)
        jeu = (data or {}).get("response", {}).get("jeu")
        if jeu and jeu.get("id"):
            return jeu

        data = self._call("jeuRecherche.php", systemeid=system_id, recherche=search_name)
        jeux = [j for j in (data or {}).get("response", {}).get("jeux", []) or [] if j.get("id")]
        best, best_score = None, 0.0
        for j in jeux:
            score = max([similarity(search_name, n.get("text", "")) for n in j.get("noms", [])] or [0])
            if score > best_score:
                best, best_score = j, score
        return best if best_score >= MATCH_THRESHOLD else None


def pick_region(items, key="text"):
    """Parmi une liste d'éléments ScreenScraper portant une région, renvoie
    (valeur, région) selon REGION_PRIORITY."""
    by_region = {}
    for item in items or []:
        value = item.get(key)
        if value:
            by_region.setdefault(item.get("region") or "wor", value)
    for region in REGION_PRIORITY:
        if region in by_region:
            return by_region[region], region
    for region, value in by_region.items():
        return value, region
    return "", ""


def pick_media(medias, types):
    """Choisit l'URL et le format du meilleur média parmi les types donnés
    (dans l'ordre), en privilégiant les régions de REGION_PRIORITY."""
    for media_type in types:
        candidates = [m for m in medias if m.get("type") == media_type and m.get("url")]
        if not candidates:
            continue
        candidates.sort(key=lambda m: REGION_PRIORITY.index(m.get("region") or "wor")
                        if (m.get("region") or "wor") in REGION_PRIORITY else 99)
        best = candidates[0]
        return best["url"], (best.get("format") or "png").lower()
    return "", ""


def parse_screenscraper(jeu):
    """Extrait les métadonnées utiles d'un objet 'jeu' de ScreenScraper.
    La description n'est retenue directement que si elle est en français ;
    la version anglaise est gardée à part pour la traduction (étape 3)."""
    meta = {"id": str(jeu.get("id", "")), "media": {}}
    meta["name"], meta["name_region"] = pick_region(jeu.get("noms"))

    synopsis = {s.get("langue"): s.get("text") for s in jeu.get("synopsis", []) or [] if s.get("text")}
    meta["desc_fr"] = (synopsis.get("fr") or "").strip()
    meta["desc_en"] = (synopsis.get("en") or "").strip()

    date, _ = pick_region(jeu.get("dates"))
    meta["releasedate"] = format_date(date)
    meta["developer"] = (jeu.get("developpeur") or {}).get("text", "")
    meta["publisher"] = (jeu.get("editeur") or {}).get("text", "")
    meta["players"] = (jeu.get("joueurs") or {}).get("text", "")
    meta["rating"] = format_rating((jeu.get("note") or {}).get("text"), 20)

    genres = jeu.get("genres", []) or []
    genres.sort(key=lambda g: g.get("principale") != "1")
    for g in genres:
        noms = {n.get("langue"): n.get("text") for n in g.get("noms", []) or []}
        label = noms.get("fr") or noms.get("en")
        if label:
            meta["genre"] = label
            meta["genreid"] = str(genre_id_from_french(label))
            break

    medias = jeu.get("medias", []) or []
    meta["media"] = {
        "image": pick_media(medias, ["ss"]),
        "box": pick_media(medias, ["box-2D"]),
        "thumbnail": pick_media(medias, ["wheel-hd", "wheel"]),
        "video": pick_media(medias, ["video-normalized", "video"]),
        "manual": pick_media(medias, ["manuel"]),
    }
    return meta


# -----------------------------------------------------------------------------
#  Étape 2 : IGDB
# -----------------------------------------------------------------------------

class IGDB:
    """Client minimal de l'API v4 d'IGDB. Les identifiants (Client ID et
    Client Secret) s'obtiennent gratuitement en créant une application sur
    https://dev.twitch.tv/console/apps."""

    GAME_FIELDS = ("name,summary,storyline,first_release_date,total_rating,rating,"
                   "genres.name,game_modes.name,multiplayer_modes.offlinemax,"
                   "involved_companies.developer,involved_companies.publisher,"
                   "involved_companies.company.name,cover.image_id,screenshots.image_id,"
                   "alternative_names.name,alternative_names.comment,"
                   "game_localizations.name,game_localizations.region.name")

    def __init__(self, cfg, session):
        self.client_id = cfg["igdb_client_id"]
        self.client_secret = cfg["igdb_client_secret"]
        self.session = session
        self.token = None
        self.platforms = {}
        self.auth_error = ""
        self.enabled = bool(self.client_id and self.client_secret) and self._auth()

    def _auth(self):
        """Obtient un jeton d'accès auprès de Twitch. Renvoie True si OK."""
        try:
            r = self.session.post("https://id.twitch.tv/oauth2/token", timeout=30, params={
                "client_id": self.client_id, "client_secret": self.client_secret,
                "grant_type": "client_credentials"})
            if r.status_code != 200:
                self.auth_error = f"Twitch a refusé les identifiants (HTTP {r.status_code}). Vérifiez le Client ID et le Client Secret de l’application Twitch, ainsi que l’authentification à deux facteurs du compte."
                return False
            r.raise_for_status()
            self.token = r.json()["access_token"]
            return True
        except requests.Timeout:
            self.auth_error = "Twitch ne répond pas dans le délai prévu. Vérifiez la connexion Internet de Portal puis réessayez."
            return False
        except requests.ConnectionError:
            self.auth_error = "Portal ne peut pas joindre Twitch. Vérifiez sa connexion Internet et l’accès HTTPS sortant."
            return False
        except (requests.RequestException, KeyError, ValueError) as exc:
            self.auth_error = f"Réponse Twitch invalide ({type(exc).__name__}). Vérifiez la configuration de l’application puis réessayez."
            print(f"  ! IGDB désactivé : authentification impossible ({type(exc).__name__} : réseau ou identifiants).")
            return False

    def _query(self, endpoint, body):
        """Envoie une requête IGDB (syntaxe Apicalypse) et renvoie la liste
        de résultats. Respecte la limite de 4 requêtes par seconde."""
        if not self.enabled:
            return []
        for attempt in range(3):
            time.sleep(0.26)
            try:
                r = self.session.post(f"https://api.igdb.com/v4/{endpoint}", timeout=30,
                                      data=body.encode("utf-8"),
                                      headers={"Client-ID": self.client_id,
                                               "Authorization": f"Bearer {self.token}"})
            except requests.RequestException:
                time.sleep(3)
                continue
            if r.status_code == 401 and self._auth():
                continue  # jeton expiré : on recommence avec un nouveau
            if r.status_code == 429:
                time.sleep(2)
                continue
            if r.status_code != 200:
                return []
            try:
                return r.json()
            except ValueError:
                return []
        return []

    def platform_id(self, name):
        """Renvoie l'identifiant IGDB d'une plateforme à partir de son nom
        exact (ex. 'Nintendo Switch 2'), ou None si introuvable."""
        if name in self.platforms:
            return self.platforms[name]
        esc = name.replace('"', '\\"')
        res = self._query("platforms", f'fields id,name; where name = "{esc}";') or \
            self._query("platforms", f'search "{esc}"; fields id,name; limit 1;')
        self.platforms[name] = res[0]["id"] if res else None
        return self.platforms[name]

    def game_by_id(self, game_id):
        """Récupère un jeu à partir de son identifiant IGDB (saisie manuelle)."""
        res = self._query("games", f"fields {self.GAME_FIELDS}; where id = {int(game_id)};")
        return res[0] if res else None

    def find_game(self, search_name, platform_id):
        """Cherche un jeu sur une plateforme et renvoie le résultat dont le
        titre (ou un titre alternatif) ressemble le plus au nom recherché."""
        esc = search_name.replace('"', '\\"')
        body = (f'search "{esc}"; fields {self.GAME_FIELDS}; '
                f'where platforms = ({platform_id}); limit 10;')
        best, best_score = None, 0.0
        for game in self._query("games", body):
            names = [game.get("name", "")] + \
                    [a.get("name", "") for a in game.get("alternative_names", []) or []]
            score = max(similarity(search_name, n) for n in names)
            if score > best_score:
                best, best_score = game, score
        return best if best_score >= MATCH_THRESHOLD else None


def igdb_french_name(game):
    """Renvoie le titre français d'un jeu IGDB s'il est renseigné (nom
    alternatif annoté 'French' ou localisation pour la France)."""
    for alt in game.get("alternative_names", []) or []:
        comment = strip_accents((alt.get("comment") or "").lower())
        if "french" in comment or "francais" in comment or "france" in comment:
            return alt.get("name", "")
    for loc in game.get("game_localizations", []) or []:
        region = loc.get("region")
        region_name = (region.get("name") if isinstance(region, dict) else "") or ""
        if "france" in region_name.lower() or "french" in region_name.lower():
            return loc.get("name", "")
    return ""


def parse_igdb(game):
    """Extrait les métadonnées d'un jeu IGDB et les convertit au format
    Recalbox (date, note sur 1, genre traduit, nombre de joueurs...)."""
    meta = {"id": str(game.get("id", "")), "media": {}}
    meta["name"] = game.get("name", "")
    meta["name_fr"] = igdb_french_name(game)
    meta["desc_en"] = (game.get("summary") or game.get("storyline") or "").strip()

    ts = game.get("first_release_date")
    if ts:
        meta["releasedate"] = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y%m%dT000000")

    companies = game.get("involved_companies", []) or []
    devs = [c["company"]["name"] for c in companies if c.get("developer") and c.get("company")]
    pubs = [c["company"]["name"] for c in companies if c.get("publisher") and c.get("company")]
    meta["developer"] = devs[0] if devs else ""
    meta["publisher"] = pubs[0] if pubs else ""

    genre_names = [g.get("name", "") for g in game.get("genres", []) or []]
    genre_names.sort(key=lambda n: n in IGDB_WEAK_GENRES)
    for gname in genre_names:
        if gname in IGDB_GENRES:
            label, gid = IGDB_GENRES[gname]
            meta["genre"], meta["genreid"] = label, str(gid)
            break

    max_players = max([m.get("offlinemax") or 0 for m in game.get("multiplayer_modes", []) or []] or [0])
    modes = {m.get("name") for m in game.get("game_modes", []) or []}
    if max_players > 1:
        meta["players"] = f"1-{max_players}"
    elif "Single player" in modes:
        meta["players"] = "1"

    meta["rating"] = format_rating(game.get("total_rating") or game.get("rating"), 100)

    url = "https://images.igdb.com/igdb/image/upload/{size}/{id}.jpg"
    cover = game.get("cover") or {}
    shots = game.get("screenshots") or []
    meta["media"] = {
        "box": (url.format(size="t_cover_big_2x", id=cover["image_id"]), "jpg")
        if cover.get("image_id") else ("", ""),
        "image": (url.format(size="t_1080p", id=shots[0]["image_id"]), "jpg")
        if shots and shots[0].get("image_id") else ("", ""),
    }
    return meta


# -----------------------------------------------------------------------------
#  Étape 3 : traduction automatique
# -----------------------------------------------------------------------------

class Translator:
    """En mode automatique, privilégier la traduction locale, puis DeepL si configuré."""

    def __init__(self, mode, deepl_key, session):
        self.session = session
        self.deepl_key = deepl_key
        self.mode = (mode or "auto").lower()
        self.fallback = self.mode == "auto" and bool(deepl_key)
        self.local = None
        if self.mode in ("auto", "argos"):
            try:
                from argostranslate.translate import get_installed_languages
                langs = {lang.code: lang for lang in get_installed_languages()}
                self.local = langs["en"].get_translation(langs["fr"])
            except Exception:
                self.local = None
            self.mode = "argos" if self.local else ("deepl" if self.fallback else "aucune")
            if not self.local:
                print("  ! Argos anglais-français indisponible. Traduction : " + self.mode)
        if self.mode == "deepl" and not deepl_key:
            self.mode = "aucune"

    def translate(self, text):
        if not text or self.mode == "aucune":
            return text, None
        if self.mode == "argos":
            try:
                translated = self.local.translate(text)
                if translated and translated.strip():
                    return translated, "Argos"
            except Exception:
                pass
            if not self.fallback:
                return text, None
            print("  ! Traduction Argos impossible, essai avec DeepL.")
        if self.deepl_key:
            host = "api-free.deepl.com" if self.deepl_key.endswith(":fx") else "api.deepl.com"
            try:
                r = self.session.post(f"https://{host}/v2/translate", timeout=60,
                                      headers={"Authorization": f"DeepL-Auth-Key {self.deepl_key}"},
                                      data={"text": text, "source_lang": "EN", "target_lang": "FR"})
                if r.status_code == 456:
                    print("  ! Quota DeepL atteint : traduction désactivée.")
                    self.fallback = False
                    if self.mode == "deepl":
                        self.mode = "aucune"
                    return text, None
                r.raise_for_status()
                translated = r.json()["translations"][0]["text"]
                return (translated, "DeepL") if translated else (text, None)
            except (requests.RequestException, KeyError, ValueError, IndexError):
                return text, None
        return text, None


# -----------------------------------------------------------------------------
#  Parcours des dossiers et médias
# -----------------------------------------------------------------------------

def find_roms(system_dir, allowed_ext):
    """Liste les jeux d'un dossier système, sous-dossiers compris. Ignore
    les dossiers de médias, les gamelists, les fichiers annexes et les
    pistes .bin accompagnées d'un .cue. Un dossier dont le nom finit par
    une extension de DIRECTORY_GAME_EXTENSIONS compte comme un jeu."""
    roms = []
    for root, dirs, files in os.walk(system_dir):
        root_path = Path(root)
        kept_dirs = []
        for d in sorted(dirs):
            if d.startswith(".") or d.lower() in IGNORED_DIRS:
                continue
            if Path(d).suffix.lower() in DIRECTORY_GAME_EXTENSIONS:
                roms.append(root_path / d)
            else:
                kept_dirs.append(d)
        dirs[:] = kept_dirs

        lower_names = {f.lower() for f in files}
        for f in sorted(files):
            p = root_path / f
            ext = p.suffix.lower()
            if f.startswith(".") or f.lower() in ("gamelist.xml", "new.gamelist.xml"):
                continue
            if allowed_ext:
                if ext not in allowed_ext:
                    continue
            elif ext in IGNORED_EXTENSIONS or not ext:
                continue
            if ext == ".bin" and (p.stem + ".cue").lower() in lower_names:
                continue
            roms.append(p)
    return sorted(roms, key=lambda p: str(p).lower())


def download_media(session, url, ext, system_dir, kind, rom_stem):
    """Télécharge un média dans <système>/media/<type>/<jeu>/ en suivant la
    convention de nommage de Skraper ('<jeu> <empreinte>.<ext>'), et renvoie
    son chemin relatif './media/...'. Un média déjà présent n'est pas
    retéléchargé. Renvoie '' en cas d'échec."""
    if not url:
        return ""
    digest = hashlib.md5(strip_credentials(url).encode("utf-8")).hexdigest().upper()
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", rom_stem).rstrip(" .") or "_"   # valide sous Windows aussi
    rel = Path("media") / MEDIA_DIRS[kind] / safe / f"{safe} {digest}.{ext}"
    dest = system_dir / rel
    if not (dest.exists() and dest.stat().st_size > 0):
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        try:
            with session.get(url, stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 16):
                        f.write(chunk)
            tmp.replace(dest)
        except (requests.RequestException, OSError):
            tmp.unlink(missing_ok=True)
            return ""
    return "./" + rel.as_posix()


# -----------------------------------------------------------------------------
#  Fusion des sources pour un jeu
# -----------------------------------------------------------------------------

def scrape_game(rom, system_dir, ctx, forced=None):
    """Collecte les informations d'un jeu en déroulant les étapes 1, 2 et 3,
    télécharge ses médias et renvoie (métadonnées, ligne de rapport)."""
    rel = rom.relative_to(system_dir).as_posix()
    search_name = clean_rom_name(rom.stem)
    crc, md5 = compute_hashes(rom, ctx["hash_max"])

    meta = empty_meta()
    meta.update(path="./" + rel, hash=crc, md5=md5)
    sources = []

    # Étape 1 : ScreenScraper en français
    forced = forced or {}
    ss = {}
    if ctx["ss"].enabled and (ctx["ss_system"] or forced.get("screenscraper")):
        if forced.get("screenscraper"):
            jeu = ctx["ss"].game_by_id(forced["screenscraper"])
            if not jeu:
                print(f"    ! ScreenScraper : identifiant {forced['screenscraper']} introuvable.")
        else:
            jeu = ctx["ss"].find_game(ctx["ss_system"], rom, search_name, crc, md5)
        if jeu:
            ss = parse_screenscraper(jeu)
            sources.append("ScreenScraper.fr" + (" (id manuel)" if forced.get("screenscraper") else ""))

    # Étape 2 : IGDB, seulement s'il manque quelque chose
    ig = {}
    wanted = ["releasedate", "developer", "publisher", "genre", "players", "rating"]
    missing = (not ss.get("desc_fr") or ss.get("name_region") != "fr"
               or any(not ss.get(k) for k in wanted)
               or not ss.get("media", {}).get("box", ("",))[0])
    game = None
    if forced.get("igdb") and ctx["igdb"].enabled:
        game = ctx["igdb"].game_by_id(forced["igdb"])
        if not game:
            print(f"    ! IGDB : identifiant {forced['igdb']} introuvable.")
    elif missing and ctx["igdb"].enabled and ctx["igdb_platform"]:
        game = ctx["igdb"].find_game(search_name, ctx["igdb_platform"])
    if game:
        ig = parse_igdb(game)
        sources.append("IGDB" + (" (id manuel)" if forced.get("igdb") else ""))

    # Titre : français de ScreenScraper, puis français d'IGDB, puis le reste
    if ss.get("name") and ss.get("name_region") == "fr":
        meta["name"], name_src = ss["name"], "ScreenScraper (fr)"
    elif ig.get("name_fr"):
        meta["name"], name_src = ig["name_fr"], "IGDB (titre français)"
    elif ss.get("name"):
        meta["name"], name_src = ss["name"], f"ScreenScraper ({ss.get('name_region')})"
    elif ig.get("name"):
        meta["name"], name_src = ig["name"], "IGDB"
    else:
        meta["name"], name_src = search_name, "nom du fichier"

    # Description : français d'abord, sinon anglais traduit (étape 3)
    if ss.get("desc_fr"):
        meta["desc"], desc_src = ss["desc_fr"], "ScreenScraper (fr)"
    else:
        english, origin = (ss.get("desc_en"), "ScreenScraper") if ss.get("desc_en") \
            else (ig.get("desc_en"), "IGDB")
        if english:
            meta["desc"], desc_src = english, origin
        else:
            desc_src = "aucune"

    # Autres champs : ScreenScraper prioritaire, IGDB en complément
    for key in ["releasedate", "developer", "publisher", "genre", "genreid", "players", "rating"]:
        meta[key] = ss.get(key) or ig.get(key) or ""
    if meta["genreid"] == "0" and not meta["genre"]:
        meta["genreid"] = ""

    # Médias : ScreenScraper prioritaire, IGDB pour la boîte et la capture
    for kind in MEDIA_DIRS:
        url, ext = ss.get("media", {}).get(kind, ("", ""))
        if not url:
            url, ext = ig.get("media", {}).get(kind, ("", ""))
        meta[kind] = download_media(ctx["session"], url, ext, system_dir, kind, rom.stem)

    meta["id"] = ss.get("id") or "0"
    meta["source"] = " + ".join(sources)
    report = {"systeme": system_dir.name, "fichier": rel, "titre": meta["name"],
              "source_titre": name_src, "source_description": desc_src,
              "sources": meta["source"] or "aucune"}
    return meta, report


# -----------------------------------------------------------------------------
#  Écriture du gamelist.xml
# -----------------------------------------------------------------------------

def add_provider(root, system_name):
    """Ajoute le bloc <provider> en tête du gamelist, comme Skraper."""
    provider = ET.SubElement(root, "provider")
    for tag, value in [("System", system_name), ("software", SOFTWARE_NAME),
                       ("database", "ScreenScraper.fr + IGDB"),
                       ("web", "https://www.screenscraper.fr")]:
        ET.SubElement(provider, tag).text = value


def add_game(root, meta):
    """Ajoute une entrée <game> contenant toutes les balises de GAME_TAGS,
    vides si l'information n'a pas été trouvée. <maps> reste vide : aucune
    des sources utilisées ne fournit de cartes."""
    game = ET.SubElement(root, "game", id=str(meta.get("id") or "0"),
                         source=meta.get("source") or "")
    for tag in GAME_TAGS:
        el = ET.SubElement(game, tag)
        if tag == "maps":
            for m in meta.get("maps") or []:
                ET.SubElement(el, "map", path=m.get("path", ""), title=m.get("title", ""))
        else:
            el.text = str(meta.get(tag) or "") or None
    for tag in EXTRA_TAGS:
        if meta.get(tag):
            ET.SubElement(game, tag).text = str(meta[tag])


def add_folders(root, system_dir, roms, system_name):
    """Ajoute une entrée <folder> pour chaque sous-dossier contenant des
    jeux, au format Skraper : nom suivi du nombre de jeux entre
    parenthèses. L'image n'est remplie que si media/folders/<dossier>.png
    existe."""
    counts = {}
    for rom in roms:
        parent = rom.parent.relative_to(system_dir)
        if parent != Path("."):
            counts[parent] = counts.get(parent, 0) + 1
    for folder, count in sorted(counts.items(), key=lambda x: str(x[0]).lower()):
        image = Path("media") / "folders" / f"{folder.name}.png"
        values = {
            "path": "./" + folder.as_posix(),
            "name": f"{folder.name} ({count})",
            "desc": f"Folder: {system_name}/{folder.as_posix()}  Files: {count}",
            "image": "./" + image.as_posix() if (system_dir / image).exists() else "",
        }
        el = ET.SubElement(root, "folder", id="0", source=SOFTWARE_NAME)
        for tag in FOLDER_TAGS:
            ET.SubElement(el, tag).text = values[tag] or None


def write_gamelist(root, out_path):
    """Écrit le gamelist indenté, avec la même déclaration XML que Skraper."""
    ET.indent(root, space="  ")
    xml = ET.tostring(root, encoding="unicode")
    out_path.write_text('<?xml version="1.0" encoding="utf-8" standalone="yes"?>\n'
                        + xml + "\n", encoding="utf-8")


# -----------------------------------------------------------------------------
#  Traitement d'un système et programme principal
# -----------------------------------------------------------------------------

def nfc(text):
    return unicodedata.normalize("NFC", text)


def load_manual(folder):
    """Corrections faites à la main depuis l'interface web : {'written_sha': ..., 'games': {chemin relatif: {champ: valeur}}}."""
    try:
        data = json.loads((CACHE_DIR / f"{folder}.manual.json").read_text(encoding="utf-8"))
        if isinstance(data.get("games"), dict):
            return {"written_sha": str(data.get("written_sha") or ""), "games": data["games"]}
    except (OSError, ValueError, AttributeError):
        pass
    return {"written_sha": "", "games": {}}


def save_manual(folder, data):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (CACHE_DIR / f"{folder}.manual.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def apply_manual(meta, fields):
    """Superpose les corrections manuelles aux métadonnées scrappées (elles gagnent toujours)."""
    for key, value in (fields or {}).items():
        meta[key] = value
    return meta


def load_cache(folder):
    """Charge le cache JSON d'un système ({chemin relatif: métadonnées})."""
    path = CACHE_DIR / f"{folder}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_cache(folder, cache):
    """Enregistre le cache JSON d'un système."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (CACHE_DIR / f"{folder}.json").write_text(
        json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")


def target_gamelist(system_dir, keep_existing):
    """Choisit le fichier à écrire. Un gamelist.xml existant est remplacé après
    une sauvegarde horodatée gamelist-AAAA-MM-JJ-HH-MM.bak (sauf --keep-existing :
    il est alors conservé et le résultat va dans new.gamelist.xml)."""
    out = system_dir / "gamelist.xml"
    if not out.exists():
        return out
    if keep_existing:
        return system_dir / "new.gamelist.xml"
    stamp = datetime.now().strftime("%Y-%m-%d-%H-%M")
    backup = system_dir / f"gamelist-{stamp}.bak"
    n = 2
    while backup.exists():                       # deux scraps dans la même minute : on ne perd aucune sauvegarde
        backup = system_dir / f"gamelist-{stamp}-{n}.bak"
        n += 1
    shutil.copy2(out, backup)
    print(f"  Sauvegarde : {backup.name}")
    return out


def switch_catalog(system_dir):
    """Résolution par Title ID, sans envoyer les chemins locaux ou les sauvegardes."""
    import rom_catalog
    import saves_catalog
    root = system_dir.parent
    paths = rom_catalog.lookup(root, [])["paths"]
    ids = set(paths.values())
    local = rom_catalog.lookup(root, ids)["items"]
    db = saves_catalog.lookup(ids)["items"]
    return paths, local, db


def switch_metadata(rom, system_dir, catalog, meta, report):
    import saves_catalog
    from urllib.parse import parse_qs, urlsplit
    paths, local, db = catalog
    tid = paths.get(rom.relative_to(system_dir.parent).as_posix())
    if not tid:
        return
    meta["titleid"] = tid
    sources = [meta["source"]] if meta.get("source") else []
    for label, game in (("ROM", local.get(tid)), ("TitleDB", db.get(tid))):
        if not game:
            continue
        if not sources and game.get("name"):
            meta["name"] = game["name"]
            report["source_titre"] = label
        if not meta.get("desc") and game.get("description"):
            meta["desc"] = game["description"]
            report["source_description"] = label
        for key in ("developer", "publisher", "genre", "players", "releasedate", "rating"):
            if not meta.get(key) and game.get(key):
                meta[key] = game[key]
        sources.append(label)
    date = str(meta.get("releasedate") or "")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        meta["releasedate"] = date.replace("-", "") + "T000000"
    meta["source"] = report["sources"] = " + ".join(sources)
    report["titre"] = meta["name"]
    # Les illustrations du catalogue et les jaquettes locales sont complémentaires.
    for kind, record in (("box", local.get(tid)), ("image", db.get(tid))):
        if meta.get(kind) or not record or not record.get("cover"):
            continue
        try:
            if kind == "box":
                rel = parse_qs(urlsplit(record["cover"]).query)["path"][0]
                src = system_dir / rel
                if src.resolve() != src or system_dir not in src.parents or not src.is_file():
                    continue
            else:
                saves_catalog.download_cover(tid, record["cover"])
                src = saves_catalog._paths()[0].parent / "title-covers" / (tid + ".img")
            if src.stat().st_size > 10000000:
                continue
            data = src.read_bytes()
            ext = "jpg" if data.startswith(bytes.fromhex("ffd8ff")) else "png" if data.startswith(bytes.fromhex("89504e470d0a1a0a")) else "webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else ""
            if not ext:
                continue
            dest = system_dir / "media" / MEDIA_DIRS[kind] / (tid + "-" + hashlib.sha256(data).hexdigest()[:12] + "." + ext)
            if dest.resolve() != dest:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                with dest.open("xb") as f:
                    f.write(data)
            if dest.read_bytes() == data:
                meta[kind] = "./" + dest.relative_to(system_dir).as_posix()
        except (OSError, ValueError, requests.RequestException) as exc:
            print(f"  ! Illustration {tid} indisponible ({type(exc).__name__})")


def process_system(system_dir, ctx, report_rows):
    """Traite un dossier système : liste les jeux, les scrape (ou les reprend
    du cache), puis écrit gamelist.xml ou new.gamelist.xml."""
    folder = system_dir.name.lower()
    info = SYSTEMS.get(folder, {})
    display = info.get("name", system_dir.name)
    roms = find_roms(system_dir, info.get("ext"))
    if not roms:
        print(f"\n[{system_dir.name}] aucun jeu trouvé, ignoré.")
        return

    cache = {} if ctx["refresh"] else load_cache(folder)
    forced_map = ctx["overrides"].get(folder, {})
    if ctx["new_only"] and not forced_map and (system_dir / "gamelist.xml").exists() \
            and all(r.relative_to(system_dir).as_posix() in cache for r in roms):
        print(f"\n[{system_dir.name}] aucun nouveau jeu, ignoré.")
        return

    print(f"\n[{system_dir.name}] {display} : {len(roms)} jeu(x)")
    ctx["ss_system"] = ctx["ss"].find_system_id(folder, display, info.get("ss")) \
        if ctx["ss"].enabled else None
    ctx["igdb_platform"] = ctx["igdb"].platform_id(info["igdb"]) \
        if ctx["igdb"].enabled and info.get("igdb") else None
    if ctx["ss"].enabled and not ctx["ss_system"]:
        print("  - Système inconnu de ScreenScraper : étape 1 ignorée.")
    if ctx["igdb"].enabled and not ctx["igdb_platform"]:
        print("  - Plateforme IGDB non définie : étape 2 ignorée (champ igdb de app/systems-info.json).")

    catalog = switch_catalog(system_dir) if folder in {"switch", "switch2"} else None
    manual = load_manual(folder)
    if ctx["overwrite_manual"] and forced_map:             # « écraser aussi mes corrections » pour les jeux re-scrappés
        for key in forced_map:
            manual["games"].pop(key, None)
        save_manual(folder, manual)
    import descriptions
    import gamelist_edit as edit
    gl = system_dir / "gamelist.xml"
    previous = {}
    if gl.is_file() and not gl.is_symlink():
        previous = {edit.norm_rel(g.findtext("path") or ""): g.findtext("desc") or ""
                    for g in edit.read_tree(gl).getroot().findall("game")}
    root = ET.Element("gameList")
    add_provider(root, display)
    try:
        for i, rom in enumerate(roms, 1):
            rel = rom.relative_to(system_dir).as_posix()
            key = nfc(rel)                                   # clés NFC pour les corrections et les re-scraps ciblés
            if rel in cache and key not in forced_map:
                meta, report = cache[rel]["meta"], cache[rel]["report"]
                tag = "cache"
            else:
                meta, report = scrape_game(rom, system_dir, ctx, forced_map.get(key))
                if catalog:
                    switch_metadata(rom, system_dir, catalog, meta, report)
                cache[rel] = {"meta": meta, "report": report}
                tag = meta["source"] or "aucune source"
            if "desc" not in manual["games"].get(key, {}) and (not forced_map or key in forced_map):
                descriptions.resolve(meta, report, previous.get(key, ""), ctx["translator"])
            elif key in previous and key not in forced_map and forced_map:
                meta = dict(meta, desc=previous[key])
            meta = apply_manual(dict(meta), manual["games"].get(key))
            print(f"  [{i}/{len(roms)}] {rel} -> {meta['name']} ({tag}{', corrigé à la main' if key in manual['games'] else ''})")
            add_game(root, meta)
            report_rows.append(report)
    finally:
        save_cache(folder, cache)  # conservé même en cas d'interruption

    if catalog:
        root.find("provider/database").text = " + ".join(sorted({source for game in root.findall("game") for source in game.get("source", "").split(" + ") if source}))
        root.find("provider/web").text = "https://github.com/blawar/titledb" if "TitleDB" in root.findtext("provider/database") else ""
    add_folders(root, system_dir, roms, display)
    out = target_gamelist(system_dir, ctx["keep_existing"])
    write_gamelist(root, out)
    if out.name == "gamelist.xml" and manual["games"]:          # l'interface web sait ainsi que le fichier est celui qu'elle attend
        manual["written_sha"] = hashlib.sha256(out.read_bytes()).hexdigest()
        save_manual(folder, manual)
    print(f"  => {out}")


def write_report(rows):
    """Écrit le rapport CSV (séparateur ';', encodage lisible par Excel)."""
    if not rows:
        return
    names = list(rows[0].keys())
    done = {r["systeme"] for r in rows}
    kept = []                                    # lignes des autres systèmes, conservées d'un passage à l'autre
    try:
        with open(REPORT_FILE, newline="", encoding="utf-8-sig") as f:
            kept = [r for r in csv.DictReader(f, delimiter=";") if r.get("systeme") not in done]
    except (OSError, csv.Error):
        pass
    with open(REPORT_FILE, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=names, delimiter=";", extrasaction="ignore", restval="")
        writer.writeheader()
        writer.writerows(kept)
        writer.writerows(rows)
    print(f"\nRapport : {REPORT_FILE}")


def build_parser(cfg):
    p = argparse.ArgumentParser(description="Génère des gamelist.xml Recalbox en français "
                                            "(ScreenScraper, puis IGDB, puis traduction).")
    p.add_argument("--roms", default=None, metavar="DOSSIER",
                   help="dossier des roms (défaut : valeur de scraper.ini si elle existe, sinon roms/ de la ludothèque)")
    p.add_argument("--systems", nargs="+", metavar="DOSSIER",
                   help="ne traiter que ces dossiers système (ex. switch switch2)")
    p.add_argument("--translator", choices=["auto", "deepl", "argos", "aucune"],
                   default=cfg["translator"], help="moteur de traduction (défaut : auto)")
    p.add_argument("--hash-max-mb", type=int, default=DEFAULT_HASH_MAX_MB,
                   help="taille max (Mo) pour calculer CRC/MD5, 0 = jamais, -1 = toujours")
    p.add_argument("--refresh", action="store_true",
                   help="ignorer le cache et tout réinterroger")
    p.add_argument("--keep-existing", action="store_true",
                   help="ne pas remplacer un gamelist.xml existant : écrire new.gamelist.xml")
    p.add_argument("--new-only", action="store_true",
                   help="incrémental : ne traiter que les systèmes qui ont de nouveaux jeux depuis le dernier passage")
    p.add_argument("--overrides", metavar="FICHIER.json",
                   help="re-scraper certains jeux avec un identifiant ScreenScraper / IGDB saisi à la main")
    p.add_argument("--overwrite-manual", action="store_true",
                   help="avec --overrides : ne pas conserver les corrections faites à la main pour les jeux re-scrappés")
    p.add_argument("--systems-refresh", action="store_true",
                   help="actualiser app/systems-info.json (et les visuels des systèmes) depuis ScreenScraper")
    p.add_argument("--no-media", action="store_true",
                   help="avec --systems-refresh : ne pas télécharger les visuels (logo, photo, fanart)")
    p.add_argument("--estimate", action="store_true",
                   help="afficher en JSON une estimation (appels, durée, quota) sans rien scraper")
    p.add_argument("--list-unmatched", action="store_true",
                   help="afficher en JSON les jeux sans correspondance (d'après le cache)")
    p.add_argument("--test", choices=["screenscraper", "igdb", "deepl"],
                   help="tester les identifiants d'un service (JSON), sans clé affichée")
    p.add_argument("--describe", action="store_true",
                   help="afficher en JSON les options et l'état de la configuration (utilisé par l'interface web)")
    return p


def describe(parser, cfg):
    """JSON décrivant les options du script, sans aucun mot de passe : sert à construire la page Scrap."""
    options = []
    for a in parser._actions:
        if a.dest in ("help", "describe", "overrides", "estimate", "list_unmatched", "test", "overwrite_manual", "systems_refresh", "no_media"):
            continue
        if a.nargs == "+":
            kind = "list"
        elif a.choices:
            kind = "choice"
        elif a.type is int:
            kind = "int"
        elif a.const is True:
            kind = "flag"
        else:
            kind = "path"
        options.append({"name": a.option_strings[0], "dest": a.dest, "kind": kind,
                        "choices": list(a.choices) if a.choices else None,
                        "default": a.default, "help": a.help})
    config = {
        "screenscraper": bool(cfg["ss_devid"] and cfg["ss_devpassword"]),
        "screenscraper_user": bool(cfg["ss_user"] and cfg["ss_password"]),
        "igdb": bool(cfg["igdb_client_id"] and cfg["igdb_client_secret"]),
        "deepl": bool(cfg["deepl_key"]),
        "translator": cfg["translator"],
        "ini_file": CONFIG_FILE.name, "ini_found": CONFIG_FILE.exists(),
    }
    print(json.dumps({"software": SOFTWARE_NAME, "options": options, "config": config,
                      "systems": sorted(SYSTEMS)}, ensure_ascii=False))


def resolve_roms(arg, cfg):
    """Dossier des roms : --roms, sinon scraper.ini, sinon roms/ de la ludothèque
    (le chemin du .ini est ignoré s'il n'existe pas sur cette machine)."""
    if arg:
        path = to_native_path(arg)
        if not path.is_absolute():
            alt = PROJECT_ROOT / path
            path = alt if alt.is_dir() else path.resolve()
        if not path.is_dir():
            sys.exit(f"Dossier des roms introuvable : {path}")
        return path
    if cfg["roms"]:
        path = to_native_path(cfg["roms"])
        if path.is_dir():
            return path
        print(f"  Dossier roms du .ini introuvable sur cette machine ({cfg['roms']}) : ignoré.")
    for cand in (PROJECT_ROOT / "roms", PROJECT_ROOT):
        if cand.is_dir():
            return cand
    sys.exit("Dossier des roms introuvable : indiquez --roms.")


def emit(obj):
    """Écrit un résultat JSON sur la sortie standard (lu par l'interface web)."""
    print(json.dumps(obj, ensure_ascii=False))


def run_test(service, cfg, session):
    """Teste les identifiants d'un service. Aucune clé n'est affichée, même en cas d'erreur."""
    def out(ok, message, **extra):
        emit({"ok": ok, "message": message, **extra})
    try:
        if service == "screenscraper":
            ss = ScreenScraper(cfg, session)
            if not ss.enabled:
                return out(False, "L’API ScreenScraper exige un identifiant et un mot de passe développeur. Le compte utilisateur seul ne suffit pas ; les autres sources de scraping restent utilisables.")
            code, data = ss.ping()
            if code == 200:
                q = ss.quota()
                msg = "Connexion réussie" + (" avec le compte utilisateur." if ss.user else " (sans compte utilisateur : quotas réduits).")
                return out(True, msg, quota=q)
            reasons = {401: "compte utilisateur refusé ou accès réservé aux membres ; vérifiez le compte ScreenScraper ou créez-en un", 403: "identifiants développeur refusés",
                       423: "API fermée", 426: "logiciel refusé", 429: "trop de requêtes, réessayez dans un instant",
                       430: "quota du jour atteint", 431: "quota de roms non reconnues atteint"}
            return out(False, f"Échec (code {code}) : {reasons.get(code, 'réponse inattendue')}.")
        if service == "igdb":
            if not (cfg["igdb_client_id"] and cfg["igdb_client_secret"]):
                return out(False, "Client ID et Client Secret requis. Créez une application dans la console développeur Twitch, puis renseignez les deux champs IGDB.")
            with contextlib.redirect_stdout(io.StringIO()):
                igdb = IGDB(cfg, session)
            return out(igdb.enabled, "Authentification Twitch/IGDB réussie." if igdb.enabled
                       else igdb.auth_error or "Authentification impossible. Vérifiez les identifiants de l’application Twitch.")
        if not cfg["deepl_key"]:
            return out(False, "Clé DeepL non renseignée.")
        host = "api-free.deepl.com" if cfg["deepl_key"].endswith(":fx") else "api.deepl.com"
        r = session.get(f"https://{host}/v2/usage", timeout=30,
                        headers={"Authorization": f"DeepL-Auth-Key {cfg['deepl_key']}"})
        if r.status_code == 200:
            d = r.json()
            return out(True, "Clé DeepL valide.", usage={"used": d.get("character_count"), "max": d.get("character_limit")})
        if r.status_code == 403:
            return out(False, "DeepL a refusé la clé (HTTP 403). Vérifiez la clé API et le type de compte DeepL API.")
        if r.status_code == 456:
            return out(False, "Quota ou limite de caractères DeepL atteint (HTTP 456). Vérifiez l’utilisation et le forfait du compte.")
        if r.status_code == 429:
            return out(False, "DeepL limite temporairement les requêtes (HTTP 429). Attendez quelques instants puis réessayez.")
        return out(False, f"DeepL a répondu avec HTTP {r.status_code}. Vérifiez la clé et l’état du service.")
    except requests.Timeout:
        return out(False, "Le délai de réponse a expiré. Vérifiez la connexion Internet de Portal puis réessayez.")
    except requests.ConnectionError:
        return out(False, "Portal ne peut pas joindre le fournisseur. Vérifiez sa connexion Internet et l’accès HTTPS sortant.")
    except requests.RequestException as exc:
        return out(False, f"Erreur de communication avec le fournisseur ({type(exc).__name__}). Vérifiez le réseau de Portal puis réessayez.")
    except (ValueError, KeyError, TypeError):
        return out(False, "Réponse illisible du service.")


def list_unmatched(system_dirs):
    """Jeux sans aucune correspondance (ni ScreenScraper ni IGDB), d'après le cache."""
    rows = []
    for sd in system_dirs:
        folder = sd.name.lower()
        for rel, entry in sorted(load_cache(folder).items()):
            meta = (entry or {}).get("meta") or {}
            if not meta.get("source") and (sd / rel).exists():
                rows.append({"system": sd.name, "name": SYSTEMS.get(folder, {}).get("name", sd.name),
                             "file": rel, "title": meta.get("name", "")})
    emit({"unmatched": rows})


def estimate_run(system_dirs, args, cfg, session):
    """Estimation indicative : nombre de jeux à interroger, d'appels et durée, plus le quota ScreenScraper."""
    ss = ScreenScraper(cfg, session)
    igdb_on = bool(cfg["igdb_client_id"] and cfg["igdb_client_secret"])
    rows, todo, ss_min, ss_max, ig_max = [], 0, 0, 0, 0
    for sd in system_dirs:
        folder = sd.name.lower()
        info = SYSTEMS.get(folder, {})
        roms = find_roms(sd, info.get("ext"))
        if not roms:
            continue
        cache = {} if args.refresh else load_cache(folder)
        new = [r for r in roms if r.relative_to(sd).as_posix() not in cache]
        skipped = args.new_only and not new and (sd / "gamelist.xml").exists()
        n = 0 if skipped else len(new)
        rows.append({"id": sd.name, "name": info.get("name", sd.name), "games": len(roms),
                     "to_scrape": n, "cached": len(roms) - len(new), "skipped": bool(skipped)})
        todo += n
        if n and ss.enabled:
            ss_min += n
            ss_max += 2 * n
        if n and igdb_on and info.get("igdb"):
            ig_max += n + 1
    if todo and ss.enabled:
        ss_max += 1                                   # liste des systèmes
    per_min = (1.5 if ss.enabled else 0) + 0.3
    per_max = (6.0 if ss.enabled else 0) + (1.5 if igdb_on else 0) + 0.5
    emit({"systems": rows, "to_scrape": todo, "new_only": args.new_only, "refresh": args.refresh,
          "screenscraper": {"enabled": ss.enabled, "calls_min": ss_min, "calls_max": ss_max, "quota": ss.quota()},
          "igdb": {"enabled": igdb_on, "calls_max": ig_max},
          "seconds_min": int(todo * per_min), "seconds_max": int(todo * per_max)})


# -----------------------------------------------------------------------------
#  Référentiel des systèmes : données et visuels ScreenScraper
# -----------------------------------------------------------------------------

SYS_MEDIA = {  # visuel conservé -> types ScreenScraper acceptés, par ordre de préférence
    "logo": ["logo-monochrome", "logo-monochrome-svg", "wheel"],
    "photo": ["photo"],
    "fanart": ["fanart"],
}
SYS_REGIONS = ["eu", "fr", "wor", "ss", "us", "jp"]          # Europe / France d'abord
SYS_FORMATS = {"png", "jpg", "jpeg", "svg", "webp", "gif"}


def pick_system_media(medias, types):
    """Meilleur visuel d'un système : type préféré d'abord, puis région Europe / France."""
    for wanted in types:
        cands = [m for m in medias if isinstance(m, dict) and m.get("type") == wanted and m.get("url")]
        if cands:
            rank = lambda m: SYS_REGIONS.index(m.get("region")) if m.get("region") in SYS_REGIONS else (len(SYS_REGIONS) if not m.get("region") else 99)
            return sorted(cands, key=rank)[0]
    return None


def file_crc(path):
    crc = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            crc = zlib.crc32(chunk, crc)
    return f"{crc & 0xFFFFFFFF:08x}"


def systems_refresh(cfg, session, with_media=True):
    """Récupère sur ScreenScraper les informations de tous les systèmes du référentiel (un seul appel),
    puis, si demandé, le logo, la photo et le fanart de chacun. Résultat : app/systems-info.json et
    app/systems-media/<système>/. Les adresses de téléchargement (qui contiennent les identifiants)
    ne sont jamais enregistrées."""
    sys.path.insert(0, str(SCRIPT_DIR.parent))
    import systemlist
    ours = systemlist.load()
    print(f"[systèmes] Référentiel : {len(ours)} système(s)")
    ss = ScreenScraper(cfg, session)
    if not ss.enabled:
        sys.exit("  ! ScreenScraper n'est pas configuré (identifiants développeur) : actualisation impossible.")
    data = ss._call("systemesListe.php")
    remote = (data or {}).get("response", {}).get("systemes") or []
    if not remote:
        sys.exit("  ! ScreenScraper n'a renvoyé aucun système (service indisponible, identifiants ou quota).")
    by_id = {}
    for r in remote:
        try:
            by_id[int(r.get("id"))] = r
        except (TypeError, ValueError):
            pass
    labels = {}
    types = ss._call("mediasSystemeListe.php")                # libellés des types de visuels (facultatif)
    tl = (types or {}).get("response", {}).get("medias") or []
    for t in (tl.values() if isinstance(tl, dict) else tl):
        if isinstance(t, dict) and t.get("nomcourt"):
            labels[t["nomcourt"]] = t.get("nom") or t["nomcourt"]

    info = systemlist.load_info()
    done = missing = downloaded = 0
    try:
        for i, s in enumerate(ours, 1):
            entry = info["systems"].setdefault(s["uuid"], {"name": s["id"], "igdb": "", "aliases": [], "extensions_extra": []})
            r = by_id.get(s["ss_id"])
            if not r:
                missing += 1
                print(f"  [{i}/{len(ours)}] {s['id']} : absent de ScreenScraper")
                continue
            medias = [m for m in (r.get("medias") or []) if isinstance(m, dict)]
            entry["ss"] = {
                "id": s["ss_id"], "parentid": r.get("parentid") or "",
                "noms": {k: v for k, v in (r.get("noms") or {}).items() if v},
                "extensions": r.get("extensions") or "", "compagnie": r.get("compagnie") or "",
                "type": r.get("type") or "", "datedebut": r.get("datedebut") or "", "datefin": r.get("datefin") or "",
                "romtype": r.get("romtype") or "", "supporttype": r.get("supporttype") or "",
                "medias": sorted({m.get("type") for m in medias if m.get("type")}),
            }
            got = []
            if with_media:
                kept = entry.setdefault("media", {})
                folder = re.sub(r"[^a-z0-9_-]", "_", s["id"].lower())
                for kind, wanted in SYS_MEDIA.items():
                    m = pick_system_media(medias, wanted)
                    fmt = str((m or {}).get("format") or "png").lower()
                    if not m or fmt not in SYS_FORMATS:
                        continue
                    rel = f"systems-media/{folder}/{kind}.{fmt}"
                    dest = systemlist.MEDIA_DIR / folder / f"{kind}.{fmt}"
                    crc = str(m.get("crc") or "").lower()
                    if dest.exists() and dest.stat().st_size > 0 and (not crc or file_crc(dest) == crc.zfill(8)):
                        kept[kind] = {"path": rel, "type": m.get("type"), "region": m.get("region") or "", "crc": crc}
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    tmp = dest.with_suffix(dest.suffix + ".part")
                    try:
                        with session.get(m["url"], stream=True, timeout=120) as resp:
                            resp.raise_for_status()
                            with open(tmp, "wb") as f:
                                for chunk in resp.iter_content(1 << 16):
                                    f.write(chunk)
                        if tmp.stat().st_size < 50:                   # réponse texte (NOMEDIA…) et non une image
                            raise OSError("média vide")
                        for old in dest.parent.glob(kind + ".*"):
                            if old != tmp:
                                old.unlink()
                        tmp.replace(dest)
                        kept[kind] = {"path": rel, "type": m.get("type"), "region": m.get("region") or "", "crc": crc}
                        got.append(kind)
                        downloaded += 1
                    except (requests.RequestException, OSError):
                        tmp.unlink(missing_ok=True)
            done += 1
            print(f"  [{i}/{len(ours)}] {s['id']} -> {entry['ss']['noms'].get('nom_eu') or s['name']}"
                  + (f" ({', '.join(got)})" if got else ""))
    except KeyboardInterrupt:
        print("\nInterrompu : les systèmes déjà traités sont enregistrés.")
    finally:
        info["updated"] = datetime.now().isoformat(timespec="seconds")
        if labels:
            info["media_types"] = labels
        systemlist.save_info(info)
    print(f"  {done} système(s) mis à jour, {missing} absent(s) de ScreenScraper, {downloaded} visuel(s) téléchargé(s).")
    print(f"  => {systemlist.INFO_FILE}")


def load_overrides(path):
    """Lit le fichier --overrides : [{system, file, screenscraper, igdb}] -> {système: {fichier: {...}}}."""
    try:
        items = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.exit(f"Fichier --overrides illisible ({type(exc).__name__}).")
    out = {}
    for it in items if isinstance(items, list) else []:
        ids = {k: str(it.get(k) or "").strip() for k in ("screenscraper", "igdb")}
        if not it.get("system") or not it.get("file") or not (any(v.isdigit() for v in ids.values()) or it.get("rescrape")):
            continue
        out.setdefault(str(it["system"]).lower(), {})[nfc(str(it["file"]).removeprefix("./"))] = {k: v for k, v in ids.items() if v.isdigit()}
    return out


def main():
    """Point d'entrée : lit la configuration, prépare les sources puis
    traite chaque dossier système de l'arborescence des roms."""
    global SYSTEMS, CACHE_DIR
    cfg = load_config()
    SYSTEMS = load_systems()
    parser = build_parser(cfg)
    args = parser.parse_args()
    if args.describe:
        return describe(parser, cfg)
    if args.test:
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT
        return run_test(args.test, cfg, session)
    # Arrêt propre (cache conservé) sur Ctrl+C, SIGTERM (macOS, Linux) ou Ctrl+Pause (Windows)
    for name in ("SIGTERM", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, signal.default_int_handler)
            except (ValueError, OSError):
                pass
    if args.systems_refresh:
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT
        return systems_refresh(cfg, session, with_media=not args.no_media)
    roms_root = resolve_roms(args.roms, cfg)
    # un cache distinct par dossier de roms (la démo ne pollue pas la vraie ludothèque)
    tag = hashlib.md5(str(roms_root.resolve()).encode("utf-8")).hexdigest()[:6]
    CACHE_DIR = CACHE_DIR / f"{roms_root.name or 'roms'}-{tag}"

    overrides = load_overrides(args.overrides) if args.overrides else {}
    wanted = {s.lower() for s in args.systems} if args.systems else None
    if overrides:
        wanted = set(overrides) if wanted is None else wanted & set(overrides)
    system_dirs = sorted((d for d in roms_root.iterdir()
                          if d.is_dir() and not d.name.startswith(".")
                          and (wanted is None or d.name.lower() in wanted)),
                         key=lambda d: d.name.lower())

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    if args.list_unmatched:
        return list_unmatched(system_dirs)
    if args.estimate:
        return estimate_run(system_dirs, args, cfg, session)
    if not system_dirs:
        sys.exit("Aucun dossier système à traiter.")

    ss = ScreenScraper(cfg, session)
    igdb = IGDB(cfg, session)
    translator = Translator(args.translator, cfg["deepl_key"], session)

    print(f"Roms        : {roms_root}")
    print(f"Étape 1     : ScreenScraper {'activé' if ss.enabled else 'désactivé (identifiants développeur requis)'}")
    print(f"Étape 2     : IGDB {'activé' if igdb.enabled else 'désactivé'}")
    print(f"Étape 3     : traduction {translator.mode}")
    if args.new_only:
        print("Mode        : incrémental (nouveaux jeux seulement)")
    if overrides:
        print(f"Mode        : identifiants manuels ({sum(len(v) for v in overrides.values())} jeu(x))")

    ctx = {"session": session, "ss": ss, "igdb": igdb, "translator": translator,
           "hash_max": args.hash_max_mb * 1024 * 1024 if args.hash_max_mb > 0 else args.hash_max_mb,
           "refresh": args.refresh, "keep_existing": args.keep_existing,
           "new_only": args.new_only, "overrides": overrides, "overwrite_manual": args.overwrite_manual}

    report_rows = []
    try:
        for system_dir in system_dirs:
            process_system(system_dir, ctx, report_rows)
    except KeyboardInterrupt:
        print("\nInterrompu. Le cache est conservé : relance pour reprendre.")
    finally:
        write_report(report_rows)


if __name__ == "__main__":
    main()
