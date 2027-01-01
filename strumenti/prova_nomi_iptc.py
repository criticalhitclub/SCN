"""Nomi delle schede in INFO. Prova offline con un archivio temporaneo."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dove import PROG


def setUpModule():
    global core, iptc
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    for f in Path(PROG).glob('*.py'):
        shutil.copyfile(f, Path(tmp.name, f.name))
    sys.path.insert(0, tmp.name)
    unittest.addModuleCleanup(sys.path.remove, tmp.name)
    import core, iptc
    if not Path(core.OUT).is_relative_to(tmp.name):
        raise RuntimeError('Archivio fuori dalla prova')


class Nomi(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = tmp / 'names.json'
        self.enterContext(patch.object(core, 'NOMI_FILE', str(self.file)))

    def test_una_lettura_per_tutte_le_foto(self):
        nomi = {f'CS_{n:04d}': f'Luogo {n}' for n in range(1, 101)}
        core.nomi_set(nomi)
        with patch.object(core, 'open', wraps=open, create=True) as letture:
            for n, titolo in nomi.items():
                self.assertEqual(iptc.di(n)['title'], titolo)
                self.assertTrue(iptc.impronta(n))
            with patch.object(iptc, 'base', return_value=''):
                self.assertEqual(iptc.info('CS_0001')['nome'], 'Luogo 1')
            self.assertEqual(sum(c.args[0] == core.NOMI_FILE for c in letture.call_args_list), 1)

    def test_rinomina_e_titolo_esplicito(self):
        core.nomi_set({'CS_0001': 'Uno', 'R0001_01': 'Film'})
        self.assertEqual(iptc.di('R0001_01')['title'], 'Film')
        self.assertEqual(iptc.di('CS_0001')['title'], 'Uno')
        core.nomi_load().clear()
        self.assertEqual(iptc.di('CS_0001')['title'], 'Uno')
        core.nomi_set({'CS_0001': 'Due'})
        self.assertEqual(iptc.di('CS_0001')['title'], 'Due')
        with patch.object(iptc, '_foto', return_value={'CS_0001': {'title': 'Altro'}}):
            self.assertEqual(iptc.di('CS_0001')['title'], 'Altro')
        core.nomi_set({'CS_0001': ''})
        self.assertNotIn('title', iptc.di('CS_0001'))

    def test_file_cambiato_e_altro_archivio(self):
        def scrivi(p, titolo):
            p.write_text(json.dumps({'CS_0001': titolo}), encoding='utf-8')
            os.utime(p, (1700000000, 1700000000))
        scrivi(self.file, 'Uno')
        self.assertEqual(iptc.di('CS_0001')['title'], 'Uno')
        altro = self.file.with_name('altro.json')
        scrivi(altro, 'Due')
        os.replace(altro, self.file)
        self.assertEqual(iptc.di('CS_0001')['title'], 'Due')
        scrivi(self.file, 'Quattro')
        self.assertEqual(iptc.di('CS_0001')['title'], 'Quattro')
        scrivi(altro, 'Diverso')
        with patch.object(core, 'NOMI_FILE', str(altro)):
            self.assertEqual(iptc.di('CS_0001')['title'], 'Diverso')
        self.file.unlink()
        self.assertNotIn('title', iptc.di('CS_0001'))

    def test_lettura_fallita_si_riprova(self):
        core.nomi_set({'CS_0001': 'Uno'})
        with patch.object(core, 'open', side_effect=PermissionError, create=True):
            self.assertNotIn('title', iptc.di('CS_0001'))
        self.assertEqual(iptc.di('CS_0001')['title'], 'Uno')
        self.file.write_text('{', encoding='utf-8')
        self.assertNotIn('title', iptc.di('CS_0001'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
