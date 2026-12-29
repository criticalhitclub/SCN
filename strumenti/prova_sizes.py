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

    def test_inbox_smaller_page(self):
        path = self.make_tiff('mixed.tif', (360, 480))
        self.worker.do_import(str(path))
        tones = [round(core.load_any(f)[0].mean()) for f in core.pending_arrivals()
                 if Path(f).name.startswith('mixed_pag')]
        self.assertCountEqual(tones, [50, 125, 200])

    def test_small_distinct_page(self):
        path = self.make_tiff('tiny.tif', (90, 120))
        core._split_pages(str(path))
        self.assertTrue((path.parent / 'tiny_pag02.tif').is_file())

    def test_explicit_page_and_reduced_image(self):
        import io
        from PIL import TiffImagePlugin
        path = Path(core.DIR_ARRIVO) / 'tagged.tif'
        buf = io.BytesIO()
        with TiffImagePlugin.AppendingTiffWriter(buf) as writer:
            for size, flags in [(800, 0), (80, 2), (500, 1)]:
                Image.new('L', (size, size), 120).save(writer, format='TIFF', tiffinfo={254: flags})
                writer.newFrame()
        path.write_bytes(buf.getvalue())
        core._split_pages(str(path))
        names = sorted(p.name for p in path.parent.glob('tagged_pag*'))
        self.assertEqual(names, ['tagged_pag01.tif', 'tagged_pag02.tif'])

    def test_unmarked_preview(self):
        path = Path(core.DIR_ARRIVO) / 'thumbnail.tif'
        page = Image.new('L', (800, 800), 120)
        page.save(path, save_all=True, append_images=[page.resize((80, 80))])
        self.assertIsNone(core._split_pages(str(path)))
        self.assertTrue(path.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
