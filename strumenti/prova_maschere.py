"""Forme e candidati dopo una rotazione. Eseguire con python strumenti/prova_maschere.py."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from dove import PROG


class Maschere(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        for f in Path(PROG).glob('*.py'):
            shutil.copyfile(f, tmp / f.name)
        sys.path.insert(0, str(tmp))
        cls.addClassCleanup(sys.path.remove, str(tmp))
        global core, server
        import core
        import server
        if not Path(core.OUT).is_relative_to(tmp):
            raise RuntimeError('Archivio esterno alla prova')
        Path(core.DIR_FORME).mkdir(parents=True, exist_ok=True)

    def foto(self, nome, misure):
        p = Path(core.DIR_PRONTE, nome + '.png')
        Image.new('RGBA', misure, 'white').save(p, dpi=(254, 254))
        self.addCleanup(p.unlink, missing_ok=True)
        return p

    def forma(self, nome, misure, t=0):
        p = Path(core.DIR_FORME, nome + '.png')
        Image.new('L', misure, 255).save(p)
        os.utime(p, (1700000000 + t, 1700000000 + t))
        self.addCleanup(p.unlink, missing_ok=True)
        return p

    def test_sorgente(self):
        nome = 'CS_0001'
        self.assertIsNone(core.front_mask(nome))
        self.foto(nome, (200, 100))
        self.assertEqual(core.front_mask(nome, size_only=True), (100, 200))
        self.assertEqual(core.front_mask(nome).shape, (100, 200))
        p = self.forma(nome, (180, 90))
        m = core.front_mask(nome)
        self.assertEqual(m.shape, (90, 180))
        self.assertIs(core.front_mask(nome), m)
        self.forma(nome, (90, 180), 0.2)
        self.assertEqual(core.front_mask(nome).shape, (180, 90))
        p.unlink()
        self.assertEqual(core.front_mask(nome).shape, (100, 200))

    def test_candidati(self):
        nome, retro = 'CS_0002', 'back_no_front_001'
        self.foto(nome, (180, 90))
        self.foto(retro, (180, 90))
        self.forma(nome, (180, 90))
        with patch.object(server.engine, 'compare_back', wraps=server.engine.compare_back) as confronta:
            prima = server.candidates(retro)
            self.assertEqual(prima[0]['front'], nome)
            self.assertEqual(prima[0]['k'] % 2, 0)
            self.assertEqual(server.candidates(retro), prima)
            self.assertEqual(confronta.call_count, 1)
            self.forma(nome, (90, 180), 0.2)
            dopo = server.candidates(retro)
            self.assertEqual(dopo[0]['k'] % 2, 1)
            self.assertNotEqual(dopo[0]['size'], prima[0]['size'])
            self.foto(retro, (90, 180))
            self.assertEqual(server.candidates(retro)[0]['k'] % 2, 0)

    def test_da_incompatibile_a_compatibile(self):
        nome, retro = 'CS_0003', 'back_no_front_002'
        self.foto(nome, (180, 90))
        self.foto(retro, (180, 90))
        self.forma(nome, (350, 240))
        with patch.object(core.upath, 'imread', wraps=core.upath.imread) as decodifica:
            self.assertEqual(server.candidates(retro), [])
            decodifica.assert_not_called()
        self.forma(nome, (180, 90), 0.2)
        self.assertEqual([c['front'] for c in server.candidates(retro)], [nome])

    def test_fronte_recente(self):
        nome, retro = 'CS_0004', 'back_no_front_003'
        self.foto(nome, (180, 90))
        self.foto(retro, (180, 90))
        self.forma(nome, (350, 240))
        with patch.object(server, 'just_scanned', return_value=[nome]):
            prima = server.candidates(retro)[0]
            self.assertTrue(prima['fresh'])
            self.assertIsNone(prima['mm'])
            self.assertFalse(prima['has_back'])
            self.forma(nome, (180, 90), 0.2)
            self.foto(server.LY.back_name(nome), (180, 90))
            dopo = server.candidates(retro)[0]
            self.assertIsNotNone(dopo['mm'])
            self.assertTrue(dopo['has_back'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
