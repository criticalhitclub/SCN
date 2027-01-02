"""Import di Documents con scansioni sintetiche. Eseguire anche con 'vecchio' per SCANSIONI."""
import io
import shutil
import sys
import tempfile
import unittest
import weakref
from pathlib import Path

import numpy as np
from PIL import Image, TiffImagePlugin, UnidentifiedImageError, features

from dove import PROG


def setUpModule():
    global core, docimport, pdfout
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    app = Path(tmp.name)
    for f in Path(PROG).glob('*.py'):
        shutil.copyfile(f, app / f.name)
    old = 'vecchio' in sys.argv
    if old:
        (app / 'SCANSIONI' / 'pronte').mkdir(parents=True)
    sys.path.insert(0, tmp.name)
    unittest.addModuleCleanup(sys.path.remove, tmp.name)
    import core, docimport, pdfout
    if Path(core.OUT) != app / ('SCANSIONI' if old else 'SCANS'):
        raise RuntimeError(f'Archivio inatteso: {core.OUT}')


def encode(im, fmt, **options):
    data = io.BytesIO()
    im.save(data, format=fmt, **options)
    return data.getvalue()


class Import(unittest.TestCase):
    def setUp(self):
        self.before = list(Path(core.OUT).rglob('*'))

    def tearDown(self):
        self.assertCountEqual(Path(core.OUT).rglob('*'), self.before)

    def test_colori_e_dpi(self):
        im = Image.new('RGB', (40, 30), (13, 70, 182))
        for fmt, ext in [('PNG', 'png'), ('BMP', 'bmp'), ('TIFF', 'tif'), ('JPEG', 'JPG')]:
            with self.subTest(fmt=fmt):
                data = encode(im, fmt, dpi=(240, 240), quality=99)
                (img, dpi), = docimport.pages(data, 'foto.' + ext)
                self.assertEqual((dpi, type(dpi)), (240, int))
                self.assertEqual(img.shape, (30, 40, 3))
                self.assertEqual(img.dtype, np.uint8)
                self.assertTrue(img.flags.c_contiguous)
                np.testing.assert_allclose(img[8, 10], (182, 70, 13), atol=2 if fmt == 'JPEG' else 0)

    def test_orientamento_e_trasparenza(self):
        im = Image.new('RGBA', (2, 3), (0, 0, 0, 0))
        im.putpixel((0, 0), (255, 0, 0, 255))
        im.putpixel((1, 0), (0, 0, 255, 128))
        exif = Image.Exif()
        exif[274] = 6
        (img, dpi), = docimport.pages(encode(im, 'PNG', exif=exif), 'scansione.png')
        self.assertEqual((img.shape, dpi), ((2, 3, 3), 300))
        self.assertEqual(img[0, 2].tolist(), [0, 0, 255])
        self.assertEqual(img[1, 2].tolist(), [255, 127, 127])
        self.assertTrue((img[:, :2] == 255).all())

    def test_sedici_bit(self):
        im = Image.fromarray(np.array([[0, 32768, 65535]], dtype=np.uint16))
        (img, _), = docimport.pages(encode(im, 'TIFF'), 'pagina.tiff')
        self.assertEqual(img[0].tolist(), [[0]*3, [128]*3, [255]*3])

    def test_animazioni(self):
        frames = [Image.new('RGB', (25, 30), (i, 25, 70)) for i in [51, 135, 250]]
        for fmt in ['GIF'] + (['WEBP'] if features.check('webp') else []):
            with self.subTest(fmt=fmt):
                data = encode(frames[0], fmt, save_all=True, append_images=frames[1:], duration=100, lossless=True)
                result = [(a[0, 0].tolist(), dpi) for a, dpi in docimport.pages(data, 'foto.' + fmt)]
                self.assertEqual(result, [([70, 25, n], 300) for n in [51, 135, 250]])

    def test_tiff_lungo(self):
        frames = [Image.new('L', (32, 48), n) for n in range(1, 104)]
        data = encode(frames[0], 'TIFF', save_all=True, append_images=frames[1:])
        pixels, refs = [], []
        for img, _ in docimport.pages(data, 'album.tiff'):
            pixels.append(img[1, 1, 0])
            self.assertFalse(any(ref() is not None for ref in refs))
            refs.append(weakref.ref(img))
            del img
        self.assertEqual(pixels, list(range(1, 104)))

    def test_tiff_pagine_piccole_e_miniature(self):
        data = io.BytesIO()
        with TiffImagePlugin.AppendingTiffWriter(data) as writer:
            for size, gray, dpi, tags in [
                (400, 50, 300, {}), (40, 50, 75, {}), (40, 70, 150, {}),
                (400, 80, 240, {}), (40, 80, 100, {254: 2}), (80, 120, 75, {254: 1}),
            ]:
                Image.new('L', (size, size), gray).save(writer, format='TIFF', tiffinfo=tags, dpi=(dpi, dpi))
                writer.newFrame()
        pages = docimport.pages(data.getvalue(), 'varie.tif')
        self.assertEqual([(img[0, 0, 0], dpi) for img, dpi in pages], [(50, 300), (70, 150), (80, 240), (80, 100)])

    def pdf(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'prova.pdf'
        writer = pdfout.Writer(str(path))
        for n in (30, 100, 175):
            writer.add(np.full((160, 240, 3), (n, 40, 205), np.uint8), 200, lines=[('Roma /Type /Page', 0, 0, 1, .1)])
        writer.close()
        return path.read_bytes()

    def test_pdf_scansioni(self):
        result = list(docimport.pages(self.pdf(), 'lettera.PDF'))
        self.assertEqual([dpi for _, dpi in result], [200, 200, 200])
        for (page, dpi), n in zip(result, (30, 100, 175)):
            self.assertIsInstance(dpi, int)
            self.assertEqual(page.shape, (160, 240, 3))
            np.testing.assert_allclose(page[0, 0], (n, 40, 205), atol=2)

    def test_pdf_pagina_illeggibile(self):
        data = self.pdf()
        start = data.index(b'\xff\xd8', data.index(b'\xff\xd8') + 2)
        with self.assertRaisesRegex(RuntimeError, 'image 2'):
            list(docimport.pages(data[:start] + b'xx' + data[start + 2:], 'guasto.pdf'))

    def test_pdf_parziale(self):
        data = self.pdf()
        for bad in (data.replace(b'/DCTDecode', b'/XYZDecode', 1), data.replace(b'/Count 3', b'/Count 4')):
            with self.assertRaisesRegex(RuntimeError, 'PDF pages'):
                list(docimport.pages(bad, 'parziale.pdf'))

    def test_formati_illeggibili(self):
        with self.assertRaisesRegex(RuntimeError, 'no scanned image'):
            list(docimport.pages(b'%PDF-1.4\n<< /Type /Page >>\n%%EOF', 'testo.pdf'))
        with self.assertRaisesRegex(RuntimeError, 'incomplete PDF'):
            list(docimport.pages(self.pdf()[:-20], 'interrotto.pdf'))
        with self.assertRaises(UnidentifiedImageError):
            list(docimport.pages(b'missing', 'mancante.tif'))
        with self.assertRaises(ValueError):
            list(docimport.pages(b'plain text', 'testo.txt'))


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
