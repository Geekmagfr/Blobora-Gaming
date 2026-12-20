"""Tests hors réseau, sans accès aux sauvegardes réelles."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/Backend'))
import worker
import rom_catalog
import saves_catalog

TID = '0400ABCDEF123000'


class Identification(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.system = self.root / 'Switch2'
        self.system.mkdir()

    def lookup(self):
        return rom_catalog.lookup(self.root, [TID])['items'].get(TID)

    def test_file_and_conflict(self):
        (self.system / f'Exemple [{TID.lower()}][v123].nup').touch()
        self.assertEqual(self.lookup(), dict(source='rom', name='Exemple', version='v123'))
        (self.system / f'Autre [{TID}].xci').touch()
        self.assertIsNone(self.lookup())

    def test_launcher(self):
        game = self.system / 'Exemple + Update 1.0'
        folder = game / 'MacOS/Exemple.app/Contents/Resources/dm'
        folder.mkdir(parents=True)
        (game/'Exemple.nup').touch()
        (folder/'launcher.json').write_text(json.dumps({'game': TID}))
        self.assertEqual(self.lookup()['name'], 'Exemple')

    def test_ignore_saves_and_links(self):
        saves = self.system / 'Sauvegarde'
        saves.mkdir()
        (saves/f'Faux [{TID}].nup').touch()
        (self.system/f'Lien [{TID}].nup').symlink_to(saves/f'Faux [{TID}].nup')
        self.assertIsNone(self.lookup())

    def test_igdb(self):
        with patch('scraper.IGDB') as client:
            client.return_value.find_game.return_value = {'id': 42, 'name': 'Exemple', 'summary': 'Résumé',
                'cover': {'image_id': 'abc'}, 'screenshots': [{'image_id': 'xyz'}]}
            result = worker.run({'op': 'scrap-identify', 'params': {'platform': 'Nintendo Switch 2', 'name': 'Exemple'}})
            self.assertEqual(result['game']['igdb_id'], '42')
            self.assertIn('abc.jpg', result['game']['cover'])
            self.assertIn('xyz.jpg', result['game']['screenshot'])

    def test_titledb(self):
        with patch.dict(os.environ, {'BLOBORA_GAMING_CACHE': str(self.root)}):
            db = saves_catalog._paths()[0]
            self.assertTrue(db.is_relative_to(self.root))
            with sqlite3.connect(db) as con:
                con.execute('CREATE TABLE titles(title_id, name, description, developer, publisher, releasedate, genre, players, rating, cover)')
                con.execute('CREATE TABLE metadata(key, value)')
                con.execute('INSERT INTO titles VALUES(?,?,?,?,?,?,?,?,?,?)', saves_catalog._metadata({'id': TID,'name':'Exemple'}))
            con.close()
            self.assertEqual(saves_catalog.lookup([TID])['items'][TID]['name'], 'Exemple')


if __name__ == '__main__':
    unittest.main()
