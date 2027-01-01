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

    def test_export_name_collisions(self):
        import layout as LY

        front = 'CS_0001'
        back = LY.back_name(front)
        first = LY.back_name(front, False, '101500')
        second = LY.back_name(front, False, '101501')
        prefix = front + LY.named_label('back2')
        rows = [(back, front, 'Venezia'), (first, '', prefix + 'Lettera'),
                (second, '', prefix + 'LETTERA'), ('', 'CS_0002', ''), ('', '', '')]
        expected = {front: front + ' - Venezia', back: front + LY.named_label('back') + 'Venezia',
                    first: prefix + 'Lettera', 'CS_0002': 'CS_0002'}
        self.assertEqual(core._nomi_export(rows), expected)
        # A conflicting rename keeps the source's old name. A successful one frees it.
        rows += [(second, '', prefix + 'Cartolina'), (first, '', prefix + 'cartolina')]
        expected[second] = prefix + 'Cartolina'
        self.assertEqual(core._nomi_export(rows), expected)
        rows += [(first, '', prefix + 'Foto'), (second, '', prefix + 'LETTERA')]
        expected.update({first: prefix + 'Foto', second: prefix + 'LETTERA'})
        self.assertEqual(core._nomi_export(iter(rows)), expected)


if __name__ == '__main__':
    unittest.main(verbosity=2)
