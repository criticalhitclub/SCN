"""Run from the SCN source root with its requirements installed.
Only the copied modules in a temporary directory see the test archive.
"""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image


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
        Image.new('L', (300, 300), 32).save(
            self.src, save_all=True, append_images=[Image.new('L', (300, 300), 190)])

    def test_archived_original(self):
        previous = self.done / 'scan.tif'
        Image.new('L', (100, 100), 99).save(previous)
        old, new = previous.read_bytes(), self.src.read_bytes()
        core._split_pages(str(self.src))
        self.assertTrue(previous.read_bytes() == old, 'previous original overwritten')
        self.assertIn(new, [f.read_bytes() for f in self.done.iterdir()])

    def test_pending_page(self):
        previous = self.root / 'scan_pag01.tif'
        Image.new('L', (100, 100), 99).save(previous)
        old = previous.read_bytes()
        core._split_pages(str(self.src))
        self.assertTrue(previous.read_bytes() == old, 'pending image overwritten')
        self.assertEqual(len(list(self.root.glob('*.tif'))), 3)

    def test_listing_is_read_only(self):
        core.pending_arrivals()
        self.assertEqual(sorted(p.name for p in self.root.glob('*.tif')), ['scan.tif'])
        self.assertFalse(list(self.done.iterdir()))

    def test_import_starts_with_first_page(self):
        class StopReading(Exception):
            pass
        path = str(self.src)
        with mock.patch.dict(core.FILM, supporto='stampe'), mock.patch.object(
                core, 'load_any', side_effect=StopReading) as read:
            with self.assertRaises(StopReading):
                core.Worker.do_import(mock.Mock(), path=path)
            read.assert_called_once_with(str(self.root / 'scan_pag01.tif'))
        self.assertTrue((self.root / 'scan_pag02.tif').exists())
        self.assertTrue((self.done / 'scan.tif').exists())

    def test_failed_archive_move(self):
        original = self.src.read_bytes()
        with mock.patch.object(os, 'replace', side_effect=PermissionError), mock.patch.object(
                shutil, 'move', side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                core._split_pages(str(self.src))
        self.assertTrue(self.src.read_bytes() == original)
        self.assertFalse(list(self.done.iterdir()))
        self.assertEqual(list(self.root.glob('*.tif')), [self.src])


    def test_single_page_stays_in_place(self):
        Image.new('L', (100, 100), 99).save(self.src)
        original = self.src.read_bytes()
        self.assertIsNone(core._split_pages(str(self.src)))
        self.assertTrue(self.src.read_bytes() == original)
        self.assertFalse(list(self.done.iterdir()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
