"""FOLDER e cestino, con sole immagini sintetiche.

    python strumenti/prova_copie_archivio.py
    python strumenti/prova_copie_archivio.py vecchio
"""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from dove import PROG


def setUpModule():
    global core, copie, cestino, LY, root
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    root = Path(tmp.name)
    app = root / 'app'
    app.mkdir()
    for f in Path(PROG).glob('*.py'):
        shutil.copyfile(f, app / f.name)
    if 'vecchio' in sys.argv:
        (app / 'SCANSIONI' / 'pronte').mkdir(parents=True)
    sys.path.insert(0, str(app))
    unittest.addModuleCleanup(sys.path.remove, str(app))
    import core, copie, cestino, layout as LY
    if not Path(core.OUT).is_relative_to(root):
        raise RuntimeError('Archivio fuori dalla prova')


class CopieArchivio(unittest.TestCase):
    def setUp(self):
        self.assertEqual(LY.ROOT_NAME, 'SCANSIONI' if 'vecchio' in sys.argv else 'SCANS')
        self.dest = [root / self._testMethodName / k for k in ('foto', 'sicurezza')]
        copie.salva(dict(attivo=True, dest=str(self.dest[0]), sicurezza=str(self.dest[1]),
                         nome='{number}', togli=False, copie=[], retri='accanto'))
        for p in Path(core.DIR_PRONTE).glob('*.png'):
            p.unlink()
        self.foto('CS_0001', 42)

    def foto(self, nome, tono):
        p = Path(core.DIR_PRONTE, nome + '.png')
        Image.new('L', (180, 120), tono).save(p, dpi=(300, 300))
        os.utime(p, (1700000000 + tono,) * 2)
        return p.read_bytes()

    def giro(self):
        copie.giro(manuale=True)
        self.assertFalse(copie.STATO['errore'], copie.STATO['errore'])

    def riuso(self, intermedio):
        copie.salva(dict(copie=[dict(fmt='png', cart='extra')]))
        nome = 'CS_0002'
        prima = self.foto(nome, 50)
        self.giro()
        self.assertEqual(cestino.cancella([nome]), ([nome], []))
        if intermedio:
            self.giro()
        seconda = self.foto(nome, 60)
        self.giro()
        for d in self.dest:
            for cart in [d, d / 'extra']:
                self.assertEqual((cart / 'CS_0002.png').read_bytes(), prima)
                self.assertEqual((cart / 'CS_0002 (2).png').read_bytes(), seconda)
        ultima = self.foto(nome, 70)
        self.giro()
        for d in self.dest:
            for cart in [d, d / 'extra']:
                self.assertCountEqual([p.read_bytes() for p in cart.glob('CS_0002*.png')], [prima, ultima])

    def test_scansione_identica_poi_ritoccata(self):
        originale = self.foto('CS_0002', 75)
        self.giro()
        self.assertEqual(cestino.cancella(['CS_0002']), (['CS_0002'], []))
        self.foto('CS_0002', 75)
        self.giro()
        nuova = self.foto('CS_0002', 90)
        self.giro()
        for d in self.dest:
            self.assertCountEqual([p.read_bytes() for p in d.glob('CS_0002*.png')], [originale, nuova])

    def test_numero_riusato(self):
        self.riuso(True)

    def test_numero_riusato_fra_due_giri(self):
        self.riuso(False)

    def test_giornale_interrotto(self):
        originale = self.foto('CS_0002', 75)
        self.giro()
        Path(copie._tec('folder_index.log')).write_bytes(b'{"file":"troncato \xc3')
        self.assertEqual(cestino.cancella(['CS_0002']), (['CS_0002'], []))
        nuova = self.foto('CS_0002', 85)
        self.giro()
        for d in self.dest:
            self.assertCountEqual([p.read_bytes() for p in d.glob('CS_0002*.png')], [originale, nuova])

    def test_giornale_non_scrivibile(self):
        self.giro()
        foto = Path(core.DIR_PRONTE, 'CS_0001.png')
        originale = foto.read_bytes()
        def apri(p, mode='r', **kwargs):
            if p == copie._tec('folder_index.log') and mode == 'a': raise PermissionError()
            return open(p, mode, **kwargs)
        with patch.object(copie, 'open', apri, create=True):
            fatti, errori = cestino.cancella(['CS_0001'])
        self.assertFalse(fatti)
        self.assertTrue(errori)
        self.assertEqual(foto.read_bytes(), originale)

    def test_foto_aperta(self):
        self.giro()
        with patch.object(cestino, '_sposta', side_effect=PermissionError()):
            self.assertEqual(cestino.cancella(['CS_0001']), ([], [('CS_0001', 'open')]))
        self.giro()
        for d in self.dest:
            self.assertEqual([p.name for p in d.iterdir()], ['CS_0001.png'])

    def test_annulla(self):
        self.giro()
        self.assertEqual(cestino.cancella(['CS_0001']), (['CS_0001'], []))
        self.giro()
        self.assertEqual(cestino.rimetti(), (['CS_0001'], []))
        self.giro()
        for d in self.dest:
            self.assertEqual([p.name for p in d.iterdir()], ['CS_0001.png'])

    def test_retro(self):
        copie.salva(dict(togli=True))
        retro = LY.back_name('CS_0001')
        self.foto(retro, 110)
        self.giro()
        percorsi = [next(d.glob('CS_0001 -*.png')) for d in self.dest]
        percorsi[1].write_bytes(b'mia')
        self.assertEqual(cestino.cancella([retro]), ([retro], []))
        self.giro()
        self.assertFalse(percorsi[0].exists())
        self.assertEqual(percorsi[1].read_bytes(), b'mia')
        self.assertTrue(all((d / 'CS_0001.png').exists() for d in self.dest))

    def test_archivio_illeggibile(self):
        copie.salva(dict(togli=True))
        retro = LY.back_name('CS_0001')
        dati = self.foto(retro, 111)
        self.giro()
        self.assertEqual(cestino.cancella([retro]), ([retro], []))
        with patch.object(copie, 'foto', side_effect=[copie.foto(), PermissionError()] * 2):
            self.giro()
        for d in self.dest:
            self.assertEqual(next(d.glob('CS_0001 -*.png')).read_bytes(), dati)


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
