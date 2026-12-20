"""Traduction sélective des descriptions anglaises de gamelist.xml."""
from functools import lru_cache
import re
import gamelist_edit as edit


@lru_cache(maxsize=256)
def language(text):
    if not text or len(re.findall(r"[A-Za-zÀ-ÿ]+", text)) < 4:
        return None
    from langdetect import DetectorFactory, detect_langs, LangDetectException
    DetectorFactory.seed = 0
    try:
        best = detect_langs(text)[0]
        return best.lang if best.prob >= .90 else None
    except LangDetectException:
        return None


def resolve(meta, report, previous, translator):
    # La traduction a lieu après toutes les sources, y compris le cache et TitleDB.
    if language(previous) == 'fr':
        meta['desc'] = previous
        report['source_description'] = 'gamelist.xml (fr)'
        return
    if not meta.get('desc') and previous:
        meta['desc'] = previous
        report['source_description'] = 'gamelist.xml'
    text = meta.get('desc', '')
    if translator.mode != 'aucune' and language(text) == 'en':
        result, engine = translator.translate(text)
        if engine and result.strip() and result != text:
            meta['desc'] = result
            report['source_description'] = f"{report.get('source_description', '')} (traduit par {engine})"


def translate_lists(root, params, translator):
    if translator.mode == 'aucune':
        raise ValueError('Aucun moteur disponible. Vérifiez le choix de traduction et le modèle installé.')
    single = params.get('all') is not True
    if single:
        folder = edit.system_dir(root, params.get('system'))
        target = edit.check_rel(folder, params.get('file') or '')
        folders = [folder]
    else:
        folders = [d for d in root.iterdir() if d.is_dir() and not d.name.startswith('.')
                   and d.name.lower() not in ('save','saves','sauvegarde','sauvegardes')]
    stats = dict(ok=True, translated=0, protected=0, failed=0, skipped=0, lists=0)
    for folder in folders:
        gl = folder/'gamelist.xml'
        if gl.resolve() != gl or not gl.is_file():
            if single:
                raise ValueError('Liste de jeux locale introuvable.')
            continue
        before = edit.sha_of(gl)
        tree = edit.read_tree(gl)
        manual = edit.load_manual(root, folder.name)
        changed = 0
        for game in tree.getroot().findall('game'):
            path = edit.norm_rel(game.findtext('path') or '')
            if single and path != target:
                continue
            desc = game.find('desc')
            if 'desc' in manual['games'].get(path, {}):
                stats['protected'] += 1
            elif desc is None or language(desc.text) != 'en':
                stats['skipped'] += 1
            else:
                result, engine = translator.translate(desc.text)
                if engine and result.strip() and result != desc.text:
                    desc.text = result
                    changed += 1
                else:
                    stats['failed'] += 1
        if changed:
            if edit.sha_of(gl) != before:
                raise ValueError('La liste a été modifiée pendant la traduction. Relancez la traduction.')
            permissions = gl.stat().st_mode & 0o777
            edit.backup_once(gl, folder.name)
            edit.write_tree(tree, gl)
            gl.chmod(permissions)
            if manual['games'] and manual['written_sha'] == before:
                manual['written_sha'] = edit.sha_of(gl)
                edit.save_manual(root, folder.name, manual)
            stats['translated'] += changed
            stats['lists'] += 1
    return stats
