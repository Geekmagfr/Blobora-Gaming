"""Import minimal Switch metadata from the regional, metadata-only TitleDB JSON."""

import json
import os
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlparse

import requests


URL = "https://raw.githubusercontent.com/blawar/titledb/master/FR.fr.json"
MAX_BYTES = 120 * 1024 * 1024


def _iter_json_object(path):
    decoder = json.JSONDecoder()
    with open(path, "r", encoding="utf-8") as source:
        buffer = ""
        position = 0
        eof = False

        def fill():
            nonlocal buffer, position, eof
            if position < len(buffer) or eof:
                return
            buffer, position = "", 0
            block = source.read(64 * 1024)
            if block:
                buffer = block
            else:
                eof = True

        def skip_space():
            nonlocal position
            while True:
                fill()
                while position < len(buffer) and buffer[position].isspace():
                    position += 1
                if position < len(buffer) or eof:
                    return

        def parse_value():
            nonlocal buffer, position, eof
            while True:
                skip_space()
                try:
                    result, position = decoder.raw_decode(buffer, position)
                    return result
                except json.JSONDecodeError:
                    if eof:
                        raise
                    block = source.read(64 * 1024)
                    if block:
                        buffer += block
                    else:
                        eof = True

        skip_space()
        if position >= len(buffer) or buffer[position] != "{":
            raise ValueError("Le catalogue TitleDB n’est pas un objet JSON.")
        position += 1
        while True:
            skip_space()
            if position >= len(buffer) and eof:
                raise ValueError("Catalogue TitleDB incomplet.")
            if buffer[position] == "}":
                return
            key = parse_value()
            skip_space()
            if position >= len(buffer) or buffer[position] != ":":
                raise ValueError("Entrée TitleDB invalide.")
            position += 1
            yield key, parse_value()
            skip_space()
            if position >= len(buffer):
                continue
            if buffer[position] == ",":
                position += 1
                continue
            if buffer[position] == "}":
                return
            raise ValueError("Séparateur TitleDB invalide.")


def _metadata(record):
    if not isinstance(record, dict):
        return None
    title_id = str(record.get("id") or "").upper()
    if not re.fullmatch(r"[0-9A-F]{16}", title_id):
        return None
    genres = record.get("category") or record.get("categories") or []
    if isinstance(genres, str):
        genres = [genres]
    if not isinstance(genres, list):
        genres = []
    genres = [str(value)[:80] for value in genres[:20] if isinstance(value, (str, int, float))]
    cover = str(record.get("iconUrl") or "")
    if not cover.startswith("https://img-eshop.cdn.nintendo.net/"):
        cover = ""
    return (
        title_id,
        str(record.get("name") or "")[:300],
        str(record.get("description") or record.get("intro") or "")[:6000],
        str(record.get("developer") or "")[:200],
        str(record.get("publisher") or "")[:200],
        str(record.get("releaseDate") or record.get("release_date") or "")[:20],
        ", ".join(genres),
        str(record.get("players") or "")[:40],
        "",
        cover,
    )


def _paths():
    cache = Path(os.environ.get("BLOBORA_GAMING_CACHE", "/tmp/blobora-gaming/cache")).resolve()
    cache.mkdir(parents=True, exist_ok=True)
    return cache / "titledb-fr.sqlite", cache / "titledb-fr.download.tmp", cache / "titledb-fr.sqlite.tmp"


def lookup(ids):
    ids = sorted({str(value).upper() for value in ids if isinstance(value, str) and re.fullmatch(r"[0-9A-Fa-f]{16}", value)})[:2000]
    database, _, _ = _paths()
    if not database.is_file() or not ids:
        return {"ok": True, "available": database.is_file(), "items": {}}
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=10) as connection:
        connection.row_factory = sqlite3.Row
        slots = ",".join("?" for _ in ids)
        rows = connection.execute(
            f"SELECT title_id, name, description, developer, publisher, releasedate, genre, players, rating, cover FROM titles WHERE title_id IN ({slots})", ids
        )
        items = {row["title_id"]: {**dict(row), "source": "titledb"} for row in rows}
        updated = connection.execute("SELECT value FROM metadata WHERE key='updated_at'").fetchone()
    return {"ok": True, "available": True, "items": items, "updated_at": updated[0] if updated else None}


def synchronize(ids):
    database, download, parsed = _paths()
    if database.is_file() and time.time() - database.stat().st_mtime < 7 * 24 * 60 * 60:
        result = lookup(ids)
        with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=10) as connection:
            count = connection.execute("SELECT count(*) FROM titles").fetchone()[0]
        result.update({"synced": True, "cached": True, "title_count": count, "download_bytes": 0})
        return result
    lock = database.with_suffix(".lock")
    if lock.exists() and time.time() - lock.stat().st_mtime > 15 * 60:
        try:
            lock.unlink()
        except OSError:
            pass
    try:
        lock_handle = lock.open("x")
    except FileExistsError as error:
        raise RuntimeError("Une synchronisation TitleDB est déjà en cours.") from error
    size = 0
    try:
        with requests.get(URL, stream=True, timeout=(10, 60), headers={"User-Agent": "Blobora-Gaming/1.1"}) as response:
            response.raise_for_status()
            announced = int(response.headers.get("Content-Length") or 0)
            if announced > MAX_BYTES:
                raise ValueError("Le catalogue TitleDB dépasse la taille maximale autorisée.")
            with download.open("wb") as target:
                try:
                    download.chmod(0o600)
                except OSError:
                    pass
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise ValueError("Le catalogue TitleDB dépasse la taille maximale autorisée.")
                    target.write(chunk)
        connection = sqlite3.connect(parsed)
        try:
            connection.execute("CREATE TABLE titles(title_id TEXT PRIMARY KEY, name TEXT, description TEXT, developer TEXT, publisher TEXT, releasedate TEXT, genre TEXT, players TEXT, rating TEXT, cover TEXT)")
            connection.execute("CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT)")
            batch, count = [], 0
            for _, record in _iter_json_object(download):
                row = _metadata(record)
                if not row:
                    continue
                batch.append(row)
                if len(batch) >= 500:
                    connection.executemany("INSERT OR REPLACE INTO titles VALUES(?,?,?,?,?,?,?,?,?,?)", batch)
                    count += len(batch)
                    batch.clear()
            if batch:
                connection.executemany("INSERT OR REPLACE INTO titles VALUES(?,?,?,?,?,?,?,?,?,?)", batch)
                count += len(batch)
            connection.execute("INSERT INTO metadata(key,value) VALUES('updated_at',?)", (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),))
            connection.commit()
            count = connection.execute("SELECT count(*) FROM titles").fetchone()[0]
        finally:
            connection.close()
        os.replace(parsed, database)
        try:
            database.chmod(0o600)
        except OSError:
            pass
        result = lookup(ids)
        result.update({"synced": True, "cached": False, "title_count": count, "download_bytes": size})
        return result
    finally:
        for path in (download, parsed):
            try:
                path.unlink()
            except OSError:
                pass
        lock_handle.close()
        try:
            lock.unlink()
        except OSError:
            pass


def download_cover(title_id, url):
    title_id = str(title_id or "").upper()
    parsed = urlparse(str(url or ""))
    if not re.fullmatch(r"[0-9A-F]{16}", title_id) or parsed.scheme != "https" or parsed.netloc not in {"img-eshop.cdn.nintendo.net", "images.igdb.com"}:
        raise ValueError("La jaquette TitleDB ne provient pas de la source autorisée.")
    database, _, _ = _paths()
    folder = database.parent / "title-covers"
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / (title_id + ".img")
    type_file = folder / (title_id + ".type")
    temporary = folder / (title_id + "." + os.urandom(8).hex() + ".tmp")
    size = 0
    try:
        with requests.get(str(url), stream=True, timeout=(10, 30), allow_redirects=False,
                          headers={"User-Agent": "Blobora-Gaming/1.1"}) as response:
            response.raise_for_status()
            mime = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if mime not in {"image/jpeg", "image/png", "image/webp"}:
                raise ValueError("Type de jaquette TitleDB non pris en charge.")
            announced = int(response.headers.get("Content-Length") or 0)
            if announced > 5 * 1024 * 1024:
                raise ValueError("La jaquette TitleDB dépasse 5 Mo.")
            with temporary.open("wb") as target:
                try:
                    temporary.chmod(0o600)
                except OSError:
                    pass
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    size += len(chunk)
                    if size > 5 * 1024 * 1024:
                        raise ValueError("La jaquette TitleDB dépasse 5 Mo.")
                    target.write(chunk)
        with temporary.open("rb") as source:
            signature = source.read(12)
        valide = ((mime == "image/jpeg" and signature.startswith(b"\xff\xd8\xff"))
                  or (mime == "image/png" and signature.startswith(b"\x89PNG\r\n\x1a\n"))
                  or (mime == "image/webp" and signature[:4] == b"RIFF" and signature[8:12] == b"WEBP"))
        if not valide:
            raise ValueError("La jaquette TitleDB n’est pas une image valide.")
        os.replace(temporary, destination)
        try:
            destination.chmod(0o600)
        except OSError:
            pass
        type_file.write_text(mime, encoding="ascii")
        return {"ok": True, "type": mime, "size_bytes": size}
    finally:
        try:
            temporary.unlink()
        except OSError:
            pass
