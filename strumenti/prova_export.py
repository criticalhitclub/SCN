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
    if not Path(core.OUT).is_relative_to(tmp.name):
        raise RuntimeError('Expected a temporary archive')


class FileWorkflows(unittest.TestCase):
    def setUp(self):
        self.events = queue.Queue()
        self.worker = core.Worker(self.events)
        core.doc_new()
        self.enterContext(patch.object(core, 'open_path'))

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

    def test_quick_edits_refresh_exports_and_folder(self):
        import json
        import os
        import copie
        import layout as LY
        from PIL import Image

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(core.EXPORT, formato='jpeg'))
        src = Path(core.DIR_PRONTE, 'CS_0001.png')
        back = src.with_name(LY.back_name(src.stem) + '.png')
        rows = [(back.stem, src.stem, '')]
        for p in (src, back):
            Image.new('L', (180, 120), 100).save(p, dpi=(300, 300))
            os.utime(p, (1700000000, 1700000000))
        folder = dict(copie.leggi(), dest=str(root), nome='{number}', retri='no')
        ix = {}
        self.assertEqual(core.sync_exports(rows), 2)
        copie.allinea(folder, str(root), ix)
        # A first run on the old index must leave existing copies untouched.
        index = Path(LY.path(core.OUT, 'export_index'))
        entries = json.loads(index.read_text(encoding='utf-8'))
        entries[src.stem]['key'] = '1700000000|1700000000|jpeg'
        index.write_text(json.dumps(entries), encoding='utf-8')
        ix[src.stem + '|p']['key'] = '1700000000|1700000000|jpeg|16|0'
        with patch.object(core, 'export_file', wraps=core.export_file) as write:
            self.assertEqual(core.sync_exports(rows), 0)
            copie.allinea(folder, str(root), ix)
            write.assert_not_called()
        self.assertIsNotNone(core.png_rotate_fast(str(src), 1))
        os.utime(src, (1700000000.2, 1700000000.2))
        self.assertEqual(core.sync_exports(rows), 1)
        copie.allinea(folder, str(root), ix)
        for directory in (Path(core.DIR_EXPORT), root):
            with Image.open(directory / 'CS_0001.jpg') as img:
                self.assertEqual(img.size, (120, 180))
        os.utime(back, (1700000000.3, 1700000000.3))
        self.assertEqual(core.sync_exports(rows), 2)
        with patch.object(core, 'export_file', wraps=core.export_file) as write:
            copie.allinea(folder, str(root), ix)
            self.assertEqual(write.call_count, 1)
            copie.allinea(folder, str(root), ix)
            self.assertEqual(core.sync_exports(rows), 0)
            self.assertEqual(write.call_count, 1)
        # A parità di orario, anche una diversa dimensione su disco deve invalidare la copia.
        stamp = src.stat().st_mtime_ns
        Image.new('L', (200, 200), 60).save(src, dpi=(300, 300))
        os.utime(src, ns=(stamp, stamp))
        self.assertEqual(core.sync_exports(rows), 1)
        copie.allinea(folder, str(root), ix)
        with Image.open(root / 'CS_0001.jpg') as img:
            self.assertEqual(img.size, (200, 200))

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
