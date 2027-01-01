"""Remove last in Documents. Run with or without 'vecchio' for the two archive layouts."""
import io
import json
import queue
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from dove import PROG


def setUpModule():
    global core, server, LY
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    app = Path(tmp.name)
    for f in Path(PROG).glob('*.py'):
        shutil.copyfile(f, app / f.name)
    if 'vecchio' in sys.argv:
        (app / 'SCANSIONI' / 'pronte').mkdir(parents=True)
    sys.path.insert(0, str(app))
    unittest.addModuleCleanup(sys.path.remove, str(app))
    import core, server, layout as LY
    if not Path(core.OUT).is_relative_to(app):
        raise RuntimeError('Expected a temporary archive')


class RemoveLast(unittest.TestCase):
    def setUp(self):
        self.assertEqual(LY.ROOT_NAME, 'SCANSIONI' if 'vecchio' in sys.argv else 'SCANS')
        self.worker = core.Worker(queue.Queue())
        self.enterContext(patch.object(core, 'open_path'))
        core.doc_new()
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=core.OUT)))
        core.DOC['dir'] = str(self.folder)
        self.removed = self.folder / LY.doc_removed_dir()
        self.scan(50)
        self.last = self.scan(120)

    def scan(self, tone):
        image = np.full((300, 240, 3), tone, np.uint8)
        self.worker._doc_pages([(image, 300)], core.doc_dir(), 'color', {})
        return Path(core.DOC['pages'][-1])

    def undo(self, count=2):
        data = json.dumps(dict(action='undo', pages=count)).encode()
        request = SimpleNamespace(path='/api/doc', headers={'Content-Length': len(data)},
                                  rfile=io.BytesIO(data), _send=lambda code, reply: reply)
        return server.Handler.do_POST(request)

    def test_existing_files_and_repeated_removal(self):
        self.removed.mkdir()
        old = self.removed / self.last.name
        old.write_bytes(b'keep me')
        first = self.last.read_bytes()
        self.assertTrue(self.undo()['ok'])
        self.assertEqual(self.scan(200), self.last)
        second = self.last.read_bytes()
        self.assertNotEqual(first, second)
        self.assertEqual(self.undo(), {'ok': True, 'pages': 1})
        self.assertCountEqual([p.read_bytes() for p in self.removed.iterdir()], [b'keep me', first, second])
        self.assertEqual(old.read_bytes(), b'keep me')

    def test_failed_move_and_retry(self):
        before = core.DOC['pages'].copy()
        data = self.last.read_bytes()
        with patch.object(core.os, 'replace', side_effect=PermissionError):
            result = self.undo()
        self.assertFalse(result['ok'])
        self.assertEqual(result['pages'], 2)
        self.assertTrue(result['msg'])
        self.assertEqual(core.DOC['pages'], before)
        self.assertEqual(self.last.read_bytes(), data)
        self.assertEqual(list(self.removed.iterdir()), [])
        self.assertEqual(self.undo(), {'ok': True, 'pages': 1})
        self.assertEqual((self.removed / self.last.name).read_bytes(), data)

    def test_failed_removal_keeps_pdf_page(self):
        self.removed.write_bytes(b'occupied')
        self.assertFalse(self.undo()['ok'])
        self.worker.do_doc_pdf(text=False)
        pdf, = Path(core.DIR_EXPORT).glob('DOC_*.pdf')
        pages = core.pdf_images(pdf)
        self.assertEqual([round(float(np.median(img))) for img, dpi in pages], [50, 120])

    def test_stale_count_does_not_remove_another_page(self):
        self.assertTrue(self.undo()['ok'])
        reply = self.undo()
        self.assertFalse(reply['ok'])
        self.assertEqual(reply['pages'], 1)
        self.assertEqual(len(core.DOC['pages']), 1)
        self.assertTrue(Path(core.DOC['pages'][0]).is_file())


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
