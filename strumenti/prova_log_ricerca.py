"""LOG oltre le 3.000 scansioni. Nessuno scanner, registro e foto temporanei.

    python strumenti/prova_log_ricerca.py
"""
import csv
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from dove import PROG


class Registro(unittest.TestCase):
    def test_log_completo(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for f in Path(PROG).glob('*.py'):
            shutil.copyfile(f, tmp / f.name)
        sys.path.insert(0, str(tmp))
        self.addCleanup(sys.path.remove, str(tmp))
        import core
        import iptc
        import server

        self.assertTrue(Path(core.OUT).is_relative_to(tmp))
        Image.new('L', (80, 60), 100).save(Path(core.DIR_PRONTE, 'CS_0001.png'))
        iptc.salva(['CS_0001'], {'title': 'Il porto', 'keywords': ['Genova']})
        with open(core.REGISTRO, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f, delimiter=';')
            writer.writerow(['data', 'file', 'lato', 'dpi'])
            for i in range(1, 3002):
                writer.writerow(['2026-12-20T12:00:00', f'CS_{i:04d}', 'fronte', 300])
        with open(core.REGISTRO_ATTESA, 'w', encoding='utf-8', newline='') as f:
            csv.writer(f, delimiter=';').writerow(['2026-12-21T11:00:00', 'CS_3001', 'fronte', 600])

        registro = server.log_rows()
        righe = registro['rows']
        self.assertEqual(registro['total'], 3002)
        self.assertEqual(len(righe), registro['total'])
        self.assertEqual((righe[0]['dpi'], righe[0]['again'], righe[1]['again']), (600, False, True))
        self.assertEqual(righe[-1]['n'], 'CS_0001')
        self.assertTrue(righe[-1]['ok'])
        self.assertEqual((righe[-1]['tit'], righe[-1]['tags']), ('Il porto', ['Genova']))
        self.assertEqual(server.log_rows(limit=2)['rows'], righe[:2])


if __name__ == '__main__':
    unittest.main(verbosity=2)
