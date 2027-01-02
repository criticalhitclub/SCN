"""SCN file workflow regressions. Run with SCN's Python environment.
Uses temporary synthetic images. No scanner, UI, OCR or user archive required.
"""
from io import BytesIO
from pathlib import Path
import queue
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from dove import PROG   # (5.34)

from PIL import Image, features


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
        drops = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(core, 'DIR_DROP', drops))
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

    def test_long_drops_reopen_in_frame_order(self):
        frames = [Image.new('RGB', (16, 16), (i, i, i)) for i in range(1, 104)]
        formats = ['TIFF', 'GIF'] + (['WEBP'] if features.check('webp') else [])
        for fmt in formats:
            folder = str(Path(core.DIR_DROP) / fmt)
            with self.subTest(fmt=fmt), patch.object(core, 'DIR_DROP', folder):
                data = BytesIO()
                frames[0].save(data, format=fmt, save_all=True, append_images=frames[1:], lossless=True, duration=100)
                paths = core.save_drop('album.' + fmt.lower(), data.getvalue())
                self.assertEqual(len(paths), len(frames))
                self.assertEqual(core.pending_drops(), paths)
                self.assertTrue(paths[0].endswith('_pag001.tif'))
                for i, path in enumerate(paths, 1):
                    with Image.open(path) as page:
                        self.assertEqual(page.convert('RGB').getpixel((0, 0)), (i, i, i))

    def test_legacy_pages_sources_and_collisions(self):
        expected = []
        for source in ('_drop_20270102_010203_123_z_pag01', '_drop_20270102_010203_124_a'):
            expected.extend(source + '_pag' + page + '.tif'
                            for page in ('01', '10', '10_2', '10_10', '11', '99', '100', '101_2'))
        # A PDF's PNGs and unrelated names keep their original lexical order.
        expected.extend(['_drop_20270102_010203_125_b_pag100.png', '_drop_20270102_010203_125_b_pag11.png',
                         'loose_pag100.tif', 'loose_pag11.tif'])
        folder = Path(core.DIR_DROP)
        for name in reversed(expected):
            (folder / name).write_bytes(name.encode())
        self.assertEqual([Path(p).name for p in core.pending_drops()], expected)
        for name in expected:
            self.assertEqual((folder / name).read_bytes(), name.encode())

    def test_single_page(self):
        src = Path(core.DIR_ARRIVO) / 'one.tiff'
        Image.new('L', (300, 200), 60).save(src)
        paths = core.save_drop(src.name, src.read_bytes())
        self.assertEqual(len(paths), 1)
        self.assertEqual(Path(paths[0]).read_bytes(), src.read_bytes())


if __name__ == '__main__':
    unittest.main(verbosity=2)
