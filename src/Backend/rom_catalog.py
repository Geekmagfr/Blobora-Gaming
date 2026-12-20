"""Index local limité aux noms de ROM et aux métadonnées des jeux."""
import json
import re
from pathlib import Path
from urllib.parse import urlencode

ID = re.compile(r'(?<![a-f0-9])(?:01|04)[a-f0-9]{14}(?![a-f0-9])', re.I)
VERSION = re.compile(r'\[(v\d+)\]', re.I)
EXT = {'.nup', '.nsp', '.xci', '.xcz', '.nsz'}
SKIP = {'save', 'saves', 'sauvegarde', 'sauvegardes', 'media', 'imgs', 'backup'}


def regular(path):
    return path.is_file() and path.resolve() == path


def read_meta(path):
    try:
        if regular(path) and path.stat().st_size <= 2_000_000:
            data = json.loads(path.read_text(encoding='utf-8-sig'))
            if isinstance(data, dict):
                return data
    except (ValueError, OSError, RecursionError):
        pass
    return {}


def children(parent):
    try:
        return [p for p in parent.iterdir() if not p.name.startswith('.') and
                p.name.casefold() not in SKIP and not p.is_symlink()]
    except OSError:
        return []


def lookup(root, requested, root_index=0):
    root = Path(root).resolve(strict=True)
    if root == Path('/') or not root.is_dir():
        raise ValueError('Racine ROM invalide.')
    targets = set(requested)
    matches = {}
    paths = {}

    def add(tid, name, version, folder=None, meta=None):
        tid = tid.upper()
        if tid not in targets:
            return
        meta = meta or {}
        title = re.split(r'\s*(?:\[|\+ Update\b)', name, flags=re.I)[0].strip()
        game = {'source': 'rom', 'name': title, 'version': version}
        for key, field in [('title','name'), ('description','description'), ('developer','developer'),
                           ('publisher','publisher'), ('release_date','releasedate'), ('genre','genre'),
                           ('players','players'), ('version','version')]:
            v = meta.get(key)
            if isinstance(v, str) and v.strip():
                game[field] = v.strip()[:4000]
        if not game['name'] or ID.fullmatch(game['name']):
            return
        if folder:
            for ext in ('jpg','png','webp','jpeg'):
                cover = folder / 'imgs' / 'covers' / ('cover1.' + ext)
                if regular(cover):
                    game['cover'] = '/gaming/api/local/file?' + urlencode({
                        'system': '@' + str(int(root_index)) + '|' + (folder.parent.name if folder.parent != root else '@root'),
                        'path': str(cover.relative_to(folder.parent))})
                    break
        matches.setdefault(tid, []).append(game)

    for system in [root] + [p for p in children(root) if p.is_dir() and
                             re.search(r'switch|^nx2?$', p.name, re.I)]:
        for path in children(system):
            if path.is_file() and path.suffix.lower() in EXT:
                version = VERSION.search(path.name)
                direct = {v.upper() for v in ID.findall(path.stem)}
                if len(direct) == 1:
                    paths[path.relative_to(root).as_posix()] = next(iter(direct))
                for tid in direct:
                    add(tid, path.stem, version[1] if version else '')
                continue
            if not path.is_dir() or (system == root and re.search(r'switch|^nx2?$', path.name, re.I)):
                continue
            entries = children(path)
            names = [path.name] + [p.name for p in entries if p.suffix.lower() in EXT and p.is_file()]
            ids = {tid.upper() for name in names for tid in ID.findall(name)}
            if len(names) == 1 and not ids and not (path/'game.json').is_file():
                continue
            meta = {**read_meta(path/'game.json'), **read_meta(path/'metadata.json')}
            for key in ('title_id', 'titleId', 'titleid'):
                ids.update(ID.findall(str(meta.get(key, '')).upper()))
            for parent in (path, path/'MacOS'):
                if not parent.is_dir() or parent.is_symlink():
                    continue
                for app in parent.glob('*.app'):
                    launcher = read_meta(app/'Contents/Resources/dm/launcher.json')
                    game = str(launcher.get('game', '')).upper()
                    if ID.fullmatch(game):
                        ids.add(game)
            for rom in entries:
                if rom.suffix.lower() not in EXT or not rom.is_file():
                    continue
                direct = {v.upper() for v in ID.findall(rom.stem)} or ids
                if len(direct) == 1:
                    paths[rom.relative_to(root).as_posix()] = next(iter(direct))
            if len(ids) == 1:
                version = VERSION.search(' '.join(names))
                add(ids.pop(), path.name, version[1] if version else '', path, meta)
    return {'ok': True, 'paths': paths, 'items': {k: v[0] for k, v in matches.items()
                                  if len({g['name'].casefold() for g in v}) == 1}}
