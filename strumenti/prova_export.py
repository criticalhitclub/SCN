"""SCN file workflow regressions. Run with SCN's Python environment.
Uses temporary synthetic images. No scanner, UI, OCR or user archive required.
"""
from pathlib import Path
import queue
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from dove import PROG   # (5.34)

import numpy as np


def setUpModule():
    global core
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    for f in Path(PROG).glob('*.py'):
        shutil.copy(f, tmp.name)
    sys.path.insert(0, tmp.name)
    import core


class FileWorkflows(unittest.TestCase):
    def setUp(self):
        self.events = queue.Queue()
        self.worker = core.Worker(self.events)
        core.doc_new()
        self.enterContext(patch.object(core, 'open_path'))

    def test_jpeg_white_background_for_shaped_prints(self):
        from PIL import Image, ImageDraw

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for mode, ink in (('RGBA', (43, 109, 173, 255)), ('LA', (80, 255))):
            with self.subTest(mode=mode):
                src = root / 'CS_0001.png'
                dst = src.with_suffix('.jpg')
                image = Image.new(mode, (300, 300))
                ImageDraw.Draw(image).ellipse((5, 5, 294, 294), fill=ink)
                image.save(src, dpi=(300, 300))
                core.export_file(str(src), str(dst), 'jpeg')
                with Image.open(dst) as result:
                    self.assertEqual(result.size, image.size)
                    self.assertEqual(result.mode, mode[:-1])
                    rgb = result.convert('RGB')
                    self.assertGreaterEqual(min(rgb.getpixel((0, 0))), 250)
                    center = rgb.getpixel((150, 150))
                    expected = image.convert('RGB').getpixel((150, 150))
                    for actual, wanted in zip(center, expected):
                        self.assertAlmostEqual(actual, wanted, delta=3)

    def test_unreadable_page(self):
        data = np.full((300, 240, 3), 180, np.uint8)
        with patch.object(self.worker, 'scan', return_value=data):
            for _ in range(3):
                self.worker.do_feeder(source='glass', opts=dict(blank=False, clean=False, holes=False, straighten=False))
        self.assertEqual(len(core.DOC['pages']), 3)
        original = list(core.DOC['pages'])
        second = Path(original[1])
        backup = second.read_bytes()
        for state in ('corrupt', 'missing'):
            with self.subTest(state=state):
                if state == 'corrupt':
                    second.write_bytes(b'truncated')
                else:
                    second.unlink()
                with self.assertRaisesRegex(RuntimeError, 'page 2'):
                    self.worker.do_doc_pdf(text=False)
                self.assertEqual(core.DOC['pages'], original)
                self.assertFalse(list(Path(core.DIR_EXPORT).glob('DOC_*')))
                self.assertFalse(any(k == 'feeder_done' for k, _ in self.events.queue))
        second.write_bytes(backup)
        self.worker.do_doc_pdf(text=False)
        self.assertEqual(core.DOC['pages'], [])
        finished = [v for k, v in self.events.queue if k == 'feeder_done']
        self.assertEqual([v['pages'] for v in finished], [3])

    def test_general_export_still_reports_skips(self):
        import pdfout
        from PIL import Image
        directory = Path(core.doc_dir())
        Image.new('L', (200, 200)).save(directory / 'good.png')
        n, skipped = pdfout.write(str(directory / 'test.pdf'), [str(directory / 'good.png'), 'missing.png'])
        self.assertEqual(n, 1)
        self.assertEqual(skipped[0][0], 'missing.png')


if __name__ == '__main__':
    unittest.main(verbosity=2)
