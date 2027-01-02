"""Import PDF in Output, su immagini sintetiche. Eseguire anche con 'vecchio' per SCANSIONI."""
import os
import shutil
import sys
import tempfile
import unittest
import weakref
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from dove import PROG


def setUpModule():
    global core, pdfout
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    app = Path(tmp.name)
    for f in Path(PROG).glob('*.py'):
        shutil.copyfile(f, app / f.name)
    if 'vecchio' in sys.argv:
        (app / 'SCANSIONI' / 'pronte').mkdir(parents=True)
    sys.path.insert(0, tmp.name)
    unittest.addModuleCleanup(sys.path.remove, tmp.name)
    import core, pdfout
    if not Path(core.OUT).is_relative_to(app):
        raise RuntimeError('Archivio fuori dalla prova')


class PDF(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.pdf = tmp / 'prova.pdf'
        self.drop = tmp / 'drop'
        self.done = tmp / 'done'
        self.enterContext(patch.object(core, 'DIR_DROP', str(self.drop)))
        self.enterContext(patch.object(core, 'DIR_ARRIVO_FATTE', str(self.done)))

    def scrivi(self, n, h=120, w=88):
        writer = pdfout.Writer(str(self.pdf))
        for i in range(n):
            writer.add(np.full((h, w), i + 25, np.uint8), 150)
        writer.close()
        return self.pdf.read_bytes()

    def test_picco_array(self):
        # Contiamo gli array BGR ancora vivi al ritorno di imdecode, senza trattenerli.
        data = self.scrivi(6, 1754, 1240)
        decodifica = core.cv2.imdecode
        immagini, byte = [], []

        def misura(*args):
            img = decodifica(*args)
            immagini.append(weakref.ref(img))
            byte.append(sum(a.nbytes for ref in immagini if (a := ref()) is not None))
            return img

        with patch.object(core.cv2, 'imdecode', misura):
            risultati = core.save_drop('a4.pdf', data)
        self.assertEqual((len(risultati), len(byte)), (6, 6))
        self.assertEqual(max(byte), 1754 * 1240 * 3)

    def test_ordine_al_riavvio(self):
        data = self.scrivi(100)
        pagine = core.save_drop('ordine.pdf', data)
        self.assertEqual(len(pagine), 100)
        self.assertEqual(core.pending_drops(), pagine)
        for i, p in enumerate(pagine):
            with Image.open(p) as im:
                self.assertEqual(im.getpixel((0, 0)), (25 + i,) * 3)
        self.assertEqual(next(self.done.glob('*.pdf')).read_bytes(), data)

    def test_nome_colore_e_risoluzione(self):
        writer = pdfout.Writer(str(self.pdf))
        writer.add(np.full((160, 320, 3), (195, 115, 10), np.uint8), 300, lines=[('Roma', 0, 0, 1, .1)])
        writer.close()
        immagini = core.pdf_images(str(self.pdf))
        self.assertIsInstance(immagini, list)
        p, = core.save_drop('foto.pdf', self.pdf.read_bytes())
        self.assertTrue(p.endswith('_foto.png'))
        with Image.open(p) as im:
            self.assertEqual(im.size, (320, 160))
            self.assertAlmostEqual(im.info['dpi'][0], 300, delta=1)
            np.testing.assert_array_equal(np.asarray(im)[:, :, ::-1], immagini[0][0])

    def test_errore_durante_scrittura(self):
        data = self.scrivi(3)
        salva = Image.Image.save
        pagine = []

        def guasto(im, p, *args, **kwargs):
            pagine.append(p)
            if len(pagine) == 2:
                self.assertEqual(core.pending_drops(), [])
                raise OSError('disk full')
            return salva(im, p, *args, **kwargs)

        with patch.object(Image.Image, 'save', guasto), self.assertRaises(OSError):
            core.save_drop('pagine.pdf', data)
        self.assertEqual([p.read_bytes() for p in self.drop.iterdir()], [data])

    def test_seconda_immagine_illeggibile(self):
        data = self.scrivi(3)
        start = data.index(b'\xff\xd8', data.index(b'\xff\xd8') + 2)
        data = data[:start] + b'xx' + data[start + 2:]
        with self.assertRaisesRegex(RuntimeError, 'image 2'):
            core.save_drop('rotto.pdf', data)
        self.assertEqual([p.read_bytes() for p in self.drop.iterdir()], [data])

    def test_pagina_bloccata(self):
        self.blocca('_pag02.png')

    def test_originale_bloccato(self):
        self.blocca('.pdf')

    def blocca(self, finale):
        data = self.scrivi(3)
        sposta = os.replace

        def guasto(src, dst):
            if str(dst).endswith(finale): raise PermissionError('file in use')
            sposta(src, dst)

        with patch.object(os, 'replace', guasto), self.assertRaises(PermissionError):
            core.save_drop('riprovare.pdf', data)
        self.assertEqual([p.read_bytes() for p in self.drop.iterdir()], [data])
        self.assertEqual(list(self.done.iterdir()), [])

    def test_nomi_occupati(self):
        data = self.scrivi(1)
        ora = core.datetime.datetime.now()
        with patch.object(core, 'datetime') as clock:
            clock.datetime.now.return_value = ora
            a, = core.save_drop('foto.pdf', data)
            b, = core.save_drop('foto.pdf', data)
        self.assertNotEqual(a, b)
        self.assertEqual(set(core.pending_drops()), {a, b})
        self.assertEqual([p.read_bytes() for p in self.done.iterdir()], [data, data])


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
