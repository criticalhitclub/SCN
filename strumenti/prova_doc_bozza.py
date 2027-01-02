"""Documents without hardware. Run with or without 'vecchio' for the two archive layouts."""
import datetime
import json
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import weakref

import numpy as np
from PIL import Image

from dove import PROG


def setUpModule():
    global app, core, documenti, pdfout
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    app = Path(tmp.name).resolve()
    for f in Path(PROG).glob('*.py'):
        shutil.copyfile(f, app / f.name)
    if 'vecchio' in sys.argv:
        (app / 'SCANSIONI' / 'pronte').mkdir(parents=True)
    sys.path.insert(0, str(app))
    unittest.addModuleCleanup(sys.path.remove, str(app))
    import core, documenti, pdfout
    if not Path(core.OUT).resolve().is_relative_to(app):
        raise RuntimeError('Expected a temporary archive')


def images(*tones):
    for tone in tones:
        img = np.full((300, 240, 3), tone, np.uint8)
        img[:30, :30] = 220
        yield img, 150


class Draft(unittest.TestCase):
    def setUp(self):
        self.assertEqual(core.LY.ROOT_NAME, 'SCANSIONI' if 'vecchio' in sys.argv else 'SCANS')
        self.worker = core.Worker(queue.Queue())
        self.enterContext(patch.object(core, 'open_path'))
        self.export = Path(self.enterContext(tempfile.TemporaryDirectory(dir=app)))
        self.enterContext(patch.object(core, 'DIR_EXPORT', str(self.export)))
        core.doc_new()
        self.path = Path(core.DOC['path'])

    def reload(self):
        core.DOC.pop('root')
        return core.doc_state()

    def test_restart_and_missing_page(self):
        core.doc_import(images(25, 55, 85))
        a, b, c = map(Path, core.DOC['pages'])
        rev = core.doc_state()['rev']
        core.doc_rotate(0, 1)
        self.assertNotEqual(core.doc_state()['rev'], rev)
        core.doc_move(2, 0)
        b.unlink()
        self.assertNotIn(str(app), self.path.read_text())
        # Fresh interpreter. No in-memory pages or scanner state from this process.
        source = """import json, sys
sys.path.insert(0, sys.argv[1])
import core
state = core.doc_state()
try: core.doc_dir()
except ValueError: pass
else: raise AssertionError('No explicit resume')
print(json.dumps(state))
"""
        output = subprocess.check_output([sys.executable, '-IB', '-c', source, str(app)], cwd=app)
        state = json.loads(output.splitlines()[-1])
        self.assertTrue(state['resume'])
        self.assertFalse(state['broken'])
        self.assertEqual(state['items'], [dict(name=c.name, k=0, missing=False),
                                          dict(name=a.name, k=1, missing=False),
                                          dict(name=b.name, k=0, missing=True)])
        self.reload()
        self.assertEqual(core.doc_page(1), (str(a), 1))
        for op in (lambda: core.doc_import(images(95)), lambda: core.doc_remove(0), self.worker.do_doc_pdf):
            with self.assertRaises(ValueError): op()
        self.assertEqual(core.doc_resume(), 3)
        self.assertFalse(core.doc_state()['resume'])
        with self.assertRaisesRegex(RuntimeError, 'page 3'): self.worker.do_doc_pdf(text=False)
        self.assertEqual(core.doc_remove(2), 2)
        self.assertEqual(core.doc_remove(0), 1)
        self.assertTrue((a.parent / core.LY.doc_removed_dir() / c.name).is_file())
        self.assertEqual(self.reload()['items'], [dict(name=a.name, k=1, missing=False)])

    def test_bad_manifest_requires_explicit_new_document(self):
        core.doc_import(images(35))
        first = Path(core.doc_page(0)[0])
        data = json.loads(self.path.read_text())
        data['pages'][0]['name'] = '../other.png'
        self.path.write_text(json.dumps(data))
        self.assertTrue(self.reload()['broken'])
        with self.assertRaises(ValueError): core.doc_resume()
        with self.assertRaises(ValueError): core.doc_import(images(45))
        self.assertEqual(json.loads(self.path.read_text()), data)
        core.doc_new()
        self.assertTrue(first.is_file())
        self.assertEqual(json.loads(Path(str(self.path) + '.damaged').read_text()), data)
        self.assertFalse(core.doc_state()['broken'])

    def test_import_stream_and_rollback(self):
        def stream():
            for tone in range(10):
                img = np.full((300, 240, 3), tone, np.uint8)
                ref = weakref.ref(img)
                yield img, 200
                del img
                self.assertIsNone(ref())
            raise ValueError('bad last page')

        with self.assertRaises(ValueError): core.doc_import(iter(()))
        self.assertIsNone(core.DOC['dir'])
        self.assertFalse(self.path.exists())
        core.doc_import(images(25))
        before = core.doc_state()
        directory = Path(core.DOC['dir'])
        with self.assertRaisesRegex(ValueError, 'bad last page'): core.doc_import(stream())
        self.assertEqual(core.doc_state(), before)
        self.assertEqual(list(directory.iterdir()), [Path(core.doc_page(0)[0])])

    def test_manifest_failure_keeps_files_and_order(self):
        core.doc_import(images(35, 75))
        state, raw = core.doc_state(), self.path.read_bytes()
        files = {Path(p): Path(p).read_bytes() for p in core.DOC['pages']}
        with patch.object(core.upath, 'scrivi_dati', side_effect=OSError('disk full')):
            for op in (lambda: core.doc_remove(0), lambda: core.doc_move(0, 1), lambda: core.doc_rotate(1, 3),
                       lambda: core.doc_import(images(40, 50)), lambda: self.worker._doc_pages(list(images(30)), core.doc_dir(), 'color', {})):
                with self.assertRaises(OSError): op()
                self.assertEqual(core.doc_state(), state)
                self.assertEqual(self.path.read_bytes(), raw)
                self.assertEqual({p: p.read_bytes() for p in Path(core.DOC['dir']).rglob('*.png')}, files)
        for i in (-1, 2, True, 0.5):
            with self.assertRaises(ValueError): core.doc_remove(i)
            with self.assertRaises(ValueError): core.doc_move(1, i)

    def test_same_second_and_ordered_files(self):
        class Clock(datetime.datetime):
            @classmethod
            def now(cls):
                return cls(2025, 1, 2, 3, 4, 5)

        with patch.object(core.datetime, 'datetime', Clock):
            core.doc_import(images(15))
            first = Path(core.doc_page(0)[0])
            self.worker.do_doc_pdf(text=False)
            core.doc_import(images(25, 55, 85))
            a, b, c = map(Path, core.DOC['pages'])
            self.assertNotEqual(a.parent, first.parent)
            self.assertTrue(first.is_file())
            core.doc_remove(1)
            core.doc_import(images(115))
            with Image.open(c) as im: self.assertEqual(im.getpixel((100, 100)), (85,) * 3)
            self.worker.do_doc_pdf(text=False)
        self.assertEqual(len(list(self.export.glob('DOC_*.pdf'))), 2)

    def test_pdf_order_and_manual_orientation_survive_restart(self):
        core.doc_import(images(45, 80, 125))
        files = {Path(p): Path(p).read_bytes() for p in core.DOC['pages']}
        core.doc_rotate(0, 1)
        core.doc_rotate(1, 1)
        core.doc_rotate(1, -1)  # manual choice of the original orientation
        core.doc_move(2, 1)
        self.reload()
        core.doc_resume()
        seen = []

        def read(img, turn):
            tone = int(np.median(img))
            seen.append((tone, img.shape[:2], turn))
            return [(f'page{tone}', 0., 0., .2, .1)], 3 if turn else 0

        with patch.object(documenti, 'read_lines', read):
            self.worker.do_doc_pdf()
        self.assertEqual(seen, [(45, (240, 300), False), (125, (300, 240), True), (80, (300, 240), False)])
        pdf, = self.export.glob('DOC_*.pdf')
        pages = core.pdf_images(pdf)
        self.assertEqual([round(float(np.median(img))) for img, dpi in pages], [45, 125, 80])
        self.assertEqual([img.shape[:2] for img, dpi in pages], [(240, 300), (240, 300), (300, 240)])
        self.assertTrue(all(abs(dpi - 150) <= 1 for img, dpi in pages))
        self.assertGreater(pages[0][0][-12, 12, 0], 200)
        self.assertGreater(pages[1][0][12, -12, 0], 200)
        for tone in (45, 125, 80): self.assertIn(f'(page{tone})'.encode(), pdf.read_bytes())
        self.assertEqual({p: p.read_bytes() for p in files}, files)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.reload()['pages'], 0)

    def test_cancelled_and_failed_pdf_keep_draft(self):
        core.doc_import(images(30, 55))
        core.doc_rotate(1, 3)
        state, raw = core.doc_state(), self.path.read_bytes()

        def cancel(*args, **kwargs):
            self.worker.cancel.set()
            return [], 0

        with patch.object(documenti, 'read_lines', cancel):
            with self.assertRaises(core.Cancelled): self.worker.do_doc_pdf()
        self.worker.cancel.clear()
        with patch.object(pdfout.Writer, 'add', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(RuntimeError, 'page 1'): self.worker.do_doc_pdf(text=False)
        with patch.object(documenti, 'read_lines', side_effect=RuntimeError('ocr failed')):
            with self.assertRaisesRegex(RuntimeError, 'ocr failed'): self.worker.do_doc_pdf()
        self.assertEqual(list(self.export.iterdir()), [])
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(core.doc_state(), state)
        self.worker.do_doc_pdf(text=False)
        pdf, = self.export.glob('DOC_*.pdf')
        self.assertEqual(core.pdf_images(pdf)[1][0].shape[:2], (240, 300))

    def test_feeder_review_and_partial_scan(self):
        paths = []
        for i in range(3):
            f = app / f'feed{i}.png'
            Image.new('RGB', (240, 300), (80 + i,) * 3).save(f)
            paths.append(str(f))
        opts = dict(blank=False, straighten=False, clean=False, holes=False)
        with patch.object(self.worker, '_feeder_pass', return_value=({'duplex': True}, paths)):
            self.worker.do_feeder(duplex=True, review=True, opts=opts)
        self.assertEqual(list(self.export.iterdir()), [])
        self.assertEqual([x['name'] for x in self.reload()['items']],
                         [core.LY.doc_page_name(i, side) for i, side in enumerate(('front', 'back', 'front'), 1)])
        core.doc_resume()
        first = app / 'next.png'
        Image.new('RGB', (240, 300), (95,) * 3).save(first)
        with patch.object(self.worker, '_feeder_pass', return_value=({}, [str(first), str(first) + '.missing'])):
            with self.assertRaises(OSError): self.worker.do_feeder(review=True, opts=opts)
        self.assertEqual(self.reload()['pages'], 4)


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
