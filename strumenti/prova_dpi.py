"""Run from the SCN source root with its requirements installed.
Only the copied modules in a temporary directory see the test archive.
"""
import io
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from PIL import Image, TiffImagePlugin


def setUpModule():
    global core
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    for source in Path(__file__).resolve().parents[1].glob('*.py'):
        shutil.copy(source, tmp.name)
    sys.path.insert(0, tmp.name)
    import core


class Inbox(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.done = self.root / 'done'
        self.done.mkdir()
        core.DIR_ARRIVO = str(self.root)
        core.DIR_ARRIVO_FATTE = str(self.done)
        self.src = self.root / 'scan.tif'
        buf = io.BytesIO()
        with TiffImagePlugin.AppendingTiffWriter(buf) as writer:
            for tone, dpi in [(32, 300), (190, 600)]:
                Image.new('L', (300, 300), tone).save(writer, format='TIFF', dpi=(dpi, dpi))
                writer.newFrame()
        self.src.write_bytes(buf.getvalue())

    def test_frame_dpi(self):
        with Image.open(self.src) as im:
            im.seek(1)
            self.assertEqual(im.info['dpi'][0], 600)
        core._split_pages(str(self.src))
        for index, dpi in enumerate((300, 600), 1):
            with Image.open(self.root / f'scan_pag{index:02d}.tif') as im:
                self.assertEqual(im.info['dpi'], (dpi, dpi))


if __name__ == '__main__':
    unittest.main(verbosity=2)
