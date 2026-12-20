import os
import sys
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

backend = Path(__file__).resolve().parents[1] / 'src/Backend'
sys.path.insert(0, str(backend))
import worker
import gamelist_edit as edit
import descriptions

english = 'Explore the island and find the hidden treasure. Choose your character and start the adventure.'
french = 'Explorez le monde et découvrez les trésors cachés de cette île mystérieuse.'


class Descriptions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'roms'
        self.system = self.root / 'Switch2'
        self.system.mkdir(parents=True)
        self.gl = self.system / 'gamelist.xml'
        tree = ET.Element('gameList')
        for name, desc in [('A',english), ('B',french), ('C',english)]:
            (self.system / (name+'.nup')).touch()
            g = ET.SubElement(tree, 'game')
            ET.SubElement(g,'path').text = './'+name+'.nup'
            ET.SubElement(g,'desc').text = desc
        ET.ElementTree(tree).write(self.gl, encoding='utf-8')
        self.cache = self.root.parent/'cache'
        self.old = edit.CACHE_BASE
        edit.CACHE_BASE = self.cache
        self.addCleanup(setattr, edit, 'CACHE_BASE', self.old)
        edit.save_manual(self.root, 'Switch2', {'games':{'C.nup':{'desc':english}}})

    def verify(self):
        a,b,c = [g.findtext('desc') for g in ET.parse(self.gl).findall('game')]
        self.assertEqual(descriptions.language(a),'fr')
        self.assertEqual(b,french)
        self.assertEqual(c,english)

    def test_batch(self):
        from scraper import Translator
        tr = Translator('auto', '', None)
        report = descriptions.translate_lists(self.root, {'all': True}, tr)
        self.assertEqual((report['translated'], report['protected']), (1,1))
        self.verify()
        self.assertEqual(descriptions.translate_lists(self.root, {'all': True}, tr)['translated'],0)
        self.assertEqual(len(list(self.system.glob('*.bak'))),1)

    def test_rescrape(self):
        overrides = self.root.parent/'override.json'
        overrides.write_text(json.dumps([{'system':'Switch2','file':'./A.nup','rescrape':True}]))
        subprocess.run([sys.executable, str(backend/'scraper/scraper.py'), '--roms', str(self.root),
                        '--overrides', str(overrides), '--translator', 'auto'],
                       env=dict(os.environ, BLOBORA_GAMING_CACHE=str(self.cache),
                                BLOBORA_GAMING_RUNTIME=str(self.root.parent)), check=True)
        self.verify()


if __name__ == '__main__':
    unittest.main()
