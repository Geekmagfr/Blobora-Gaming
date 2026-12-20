"""Comportement du mode automatique, sans appel externe."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/Backend/scraper'))
from scraper import Translator


class Translation(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.api.post.return_value.json.return_value = {'translations': [{'text': 'Secours'}]}
        self.local = Mock()
        self.local.translate.return_value = 'Local'
        en, fr = Mock(code='en'), Mock(code='fr')
        en.get_translation.return_value = self.local
        self.module = Mock()
        self.module.get_installed_languages.return_value = [en, fr]

    def translator(self, mode='auto', key='test'):
        with patch.dict(sys.modules, {'argostranslate.translate': self.module}):
            return Translator(mode, key, self.api)

    def test_priority(self):
        self.assertEqual(self.translator().translate('Game'), ('Local', 'Argos'))
        self.api.post.assert_not_called()

    def test_failure(self):
        self.local.translate.side_effect = RuntimeError()
        self.assertEqual(self.translator().translate('Game'), ('Secours', 'DeepL'))
        self.api.post.assert_called_once()

    def test_no_model(self):
        self.module.get_installed_languages.return_value = []
        self.assertEqual(self.translator().translate('Game'), ('Secours', 'DeepL'))

    def test_private(self):
        self.local.translate.return_value = ''
        self.assertEqual(self.translator('argos').translate('Game'), ('Game', None))
        self.assertEqual(self.translator(key='').translate('Game'), ('Game', None))
        self.api.post.assert_not_called()


if __name__ == '__main__':
    unittest.main()
