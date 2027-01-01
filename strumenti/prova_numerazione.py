"""Numerazione oltre CS_9999 con foto sintetiche, senza avviare lo scanner.

    python strumenti/prova_numerazione.py           # SCANS
    python strumenti/prova_numerazione.py vecchio   # SCANSIONI
"""
import csv
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from dove import PROG


class Numerazione(unittest.TestCase):
    def test_oltre_9999(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for f in Path(PROG).glob('*.py'):
            shutil.copyfile(f, tmp / f.name)
        if 'vecchio' in sys.argv:
            (tmp / 'SCANSIONI' / 'pronte').mkdir(parents=True)
        sys.path.insert(0, str(tmp))
        self.addCleanup(sys.path.remove, str(tmp))
        import core
        import iptc
        import layout as LY
        import server

        self.assertTrue(Path(core.OUT).is_relative_to(tmp))
        self.assertEqual(LY.ROOT_NAME, 'SCANSIONI' if 'vecchio' in sys.argv else 'SCANS')

        def foto(nome):
            Image.new('RGB', (160, 120), 'grey').save(Path(core.DIR_PRONTE, nome + '.png'), dpi=(300, 300))

        def prossimo():
            hub = server.Hub()
            hub.boxes = [{'on': True, 'rect': ((100, 100), (160, 120), 0.0)}]
            hub.cmd_scan()  # il worker resta fermo, leggiamo solo il comando in coda
            azione, dati = hub.worker.jobs.get_nowait()
            self.assertEqual(azione, 'scan')
            return dati['names'][0]

        foto('CS_9999')
        self.assertEqual(prossimo(), 'CS_10000')
        foto('CS_10000')
        core.nomi_set({'CS_10000': 'Mare'})
        iptc.salva(['CS_10000'], {'title': 'Porto'})
        self.assertEqual(prossimo(), 'CS_10001')
        self.assertEqual(core.nomi_load()['CS_10000'], 'Mare')
        self.assertEqual(iptc.di('CS_10000')['title'], 'Porto')
        self.assertEqual(server.folder_stats(), (2, 10000))
        self.assertEqual(core.folder_fronts(), ['CS_10000', 'CS_9999'])

        core.EXPORT['formato'] = 'jpeg'
        core.rebuild_catalog()
        with open(core.CATALOGO, encoding='utf-8-sig', newline='') as f:
            nomi = [r['file'] for r in csv.DictReader(f, delimiter=';')]
        self.assertEqual(nomi, ['CS_9999', 'CS_10000'])
        jpg = Path(core.DIR_EXPORT, 'CS_10000 - Mare.jpg')
        self.assertEqual(iptc.valori(iptc.leggi_file(str(jpg)))['title'], 'Porto')

        foto(LY.back_name('CS_10000'))
        self.assertEqual(server.folder_stats(), (2, 10000))
        foto('CS_1000')  # le prime quattro cifre del retro seguente
        foto(LY.back_name('CS_10001', sure=False))
        foto('CS_20261229_vacanze')
        self.assertEqual(server.folder_stats(), (4, 10001))
        self.assertEqual(prossimo(), 'CS_10002')


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
