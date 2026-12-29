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
    def setUp(self):
        self.events = queue.Queue()
        self.worker = core.Worker(self.events)
        core.FILM['supporto'] = 'stampe'
        self.enterContext(patch.object(self.worker, 'scan', side_effect=AssertionError('Hardware disabled')))

    def make_tiff(self, name, size):
        path = Path(core.DIR_ARRIVO) / name
        frames = [Image.new('L', s, tone) for s, tone in [((900, 1200), 50), (size, 125), ((900, 1200), 200)]]
        frames[0].save(path, save_all=True, append_images=frames[1:], dpi=(150, 150))
        with Image.open(path) as im:
            self.assertEqual(im.n_frames, 3)
        return path

    def test_drop_multipage(self):
        src = self.make_tiff('same.tif', (900, 1200))
        paths = core.save_drop(src.name, src.read_bytes())
        tones = []
        for f in paths:
            self.worker.do_import(f)
            tones.append(round(self.worker._source[1].mean()))
        self.assertEqual(tones, [50, 125, 200])
        self.assertTrue(all(Path(p).parent == Path(core.DIR_DROP) for p in paths))
        self.assertTrue(set(paths).issubset(core.pending_drops()))
        self.assertIn(src.read_bytes(), [p.read_bytes() for p in Path(core.DIR_ARRIVO_FATTE).glob('*.tif')])

    def test_single_page(self):
        src = Path(core.DIR_ARRIVO) / 'one.tiff'
        Image.new('L', (300, 200), 60).save(src)
        paths = core.save_drop(src.name, src.read_bytes())
        self.assertEqual(len(paths), 1)
        self.assertEqual(Path(paths[0]).read_bytes(), src.read_bytes())


if __name__ == '__main__':
    unittest.main(verbosity=2)
