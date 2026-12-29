"""SCN file workflow regressions. Run with SCN's Python environment.
Uses temporary synthetic images. No scanner, UI, OCR or user archive required.
"""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from dove import PROG   # (5.34)

import cv2
import numpy as np
from PIL import Image


def setUpModule():
    global core
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    for f in Path(PROG).glob('*.py'):
        shutil.copy(f, tmp.name)
    sys.path.insert(0, tmp.name)
    import core


class FileWorkflows(unittest.TestCase):
    def test_round_trip_square(self):
        image = np.full((600, 600, 3), 255, np.uint8)
        cv2.circle(image, (300, 300), 200, (0, 0, 0), -1)
        p = Path(core.doc_dir()) / 'circle.png'
        Image.fromarray(image).save(p, dpi=(300, 300))
        pdf, count, skipped = core.export_pdf([str(p)])
        self.assertEqual((count, skipped), (1, []))
        paths = core.save_drop('circle.pdf', Path(pdf).read_bytes())
        result, dpi = core.load_any(paths[0])
        x, y, w, h = cv2.boundingRect((result[:, :, 0] < 128).astype(np.uint8))
        self.assertAlmostEqual(w / h, 1, delta=0.01, msg=f'circle became {w} x {h}')
        self.assertAlmostEqual(dpi, 300, delta=1)

    def test_ocr_and_mixed_aspects(self):
        import pdfout
        path = str(Path(core.doc_dir()) / 'mixed.pdf')
        writer = pdfout.Writer(path)
        shapes = [(300, 600), (600, 300)]
        for shape in shapes:
            writer.add(np.full(shape, 200, np.uint8), 150, lines=[('Sample', 0, 0, 1, 0.1)])
        writer.close()
        pages = core.pdf_images(path)
        self.assertEqual([a.shape[:2] for a, _ in pages], shapes)
        self.assertEqual([round(d) for _, d in pages], [150, 150])


if __name__ == '__main__':
    unittest.main(verbosity=2)
