"""Documents handlers on a temporary archive, with no network or scanner. Also run with 'vecchio'."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import queue
import shutil
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from PIL import Image

from dove import PROG


def setUpModule():
    global core, server, pdfout
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    app = Path(tmp.name).resolve()
    for f in Path(PROG).glob('*.py'):
        shutil.copyfile(f, app / f.name)
    old = 'vecchio' in sys.argv
    if old:
        (app / 'SCANSIONI' / 'pronte').mkdir(parents=True)
    sys.path.insert(0, str(app))
    unittest.addModuleCleanup(sys.path.remove, str(app))
    import core, server, pdfout
    if Path(core.OUT) != app / ('SCANSIONI' if old else 'SCANS'):
        raise RuntimeError('Expected a temporary archive')


class Chunks(io.BytesIO):
    def read(self, n):
        return super().read(min(n, 1024))


def scans(*tones):
    pages = [Image.new('L', (240, 300), tone) for tone in tones]
    pages[0].paste(220, (0, 0, 30, 30))
    buf = io.BytesIO()
    pages[0].save(buf, 'TIFF', save_all=True, append_images=pages[1:], dpi=(150, 150))
    return buf.getvalue()


class DocumentsAPI(unittest.TestCase):
    def setUp(self):
        core.doc_new()
        worker = core.Worker(queue.Queue())
        self.hub = SimpleNamespace(busy=False, worker=worker, state={'scanner': {'backend': 'sane'}},
                                   print_max=lambda: 600, push=lambda *a, **k: None)
        self.hub.set_busy = lambda on: setattr(self.hub, 'busy', on)
        self.enterContext(patch.object(server, 'HUB', self.hub))
        self.enterContext(patch.object(core, 'open_path'))
        self.export = Path(self.enterContext(tempfile.TemporaryDirectory(dir=core.OUT)))
        self.enterContext(patch.object(core, 'DIR_EXPORT', str(self.export)))
        self.first = self.upload(self.doc('state'), scans(35, 75, 120))
        self.assertTrue(self.first['ok'], self.first)
        self.assertEqual(self.first['pages'], 3)

    def post(self, path, body, extra=0):
        request = SimpleNamespace(path=path, headers={'Content-Length': len(body) + extra},
                                  rfile=Chunks(body), _send=lambda code, reply: (code, reply))
        code, reply = server.Handler.do_POST(request)
        self.assertEqual(code, 200, reply)
        return reply

    def doc(self, action, state=None, **options):
        data = dict(action=action, **options)
        if state: data.update(rev=state['rev'], pages=state['pages'])
        return self.post('/api/doc', json.dumps(data).encode())

    def upload(self, state, data, name='pagine.tiff', extra=0):
        query = urlencode(dict(rev=state['rev'], name=name))
        return self.post('/api/doc_import?' + query, data, extra)

    def scan(self, state, source='feeder'):
        return self.post('/api/feeder', json.dumps(dict(rev=state['rev'], source=source)).encode())

    def preview(self, state, i=0, mode='page', expected=200):
        item = state['items'][i]
        query = urlencode(dict(i=i, rev=state['rev'], file=item['name'], k=item['k'], mode=mode))
        request = SimpleNamespace(path='/api/doc_page?' + query, _send=lambda *a: a)
        code, blob, mime = server.Handler.do_GET(request)
        self.assertEqual((code, mime), (expected, 'image/jpeg'))
        if code == 200:
            with Image.open(io.BytesIO(blob)) as img:
                self.assertEqual(img.format, 'JPEG')
                return img.convert('RGB')

    def blocked(self, result, why):
        self.assertFalse(result['ok'], result)
        self.assertEqual(result['error'], why)

    def test_busy(self):
        self.hub.busy = True
        for action in ('new', 'undo', 'remove', 'rotate', 'move', 'pdf'):
            self.blocked(self.doc(action, self.first, i=0, k=1, to=1), 'busy')
        self.blocked(self.upload(self.first, scans(60)), 'busy')
        self.blocked(self.scan(self.first), 'busy')
        self.assertTrue(self.hub.worker.jobs.empty())
        self.hub.busy = False
        self.assertEqual(self.doc('state'), self.first)

    def test_two_windows_same_count(self):
        start = threading.Barrier(2)

        def rotate(i):
            start.wait(timeout=5)
            return self.doc('rotate', self.first, i=i, k=1)

        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(rotate, (0, 1)))
        changed, stale = sorted(result, key=lambda x: not x['ok'])
        self.assertTrue(changed['ok'])
        self.assertNotEqual(changed['rev'], self.first['rev'])
        self.assertEqual(changed['pages'], self.first['pages'])
        self.blocked(stale, 'stale')
        self.assertEqual(stale['rev'], changed['rev'])
        self.assertEqual(sum(p['k'] for p in changed['items']), 1)
        for action in ('move', 'remove', 'new', 'pdf', 'undo'):
            self.blocked(self.doc(action, self.first, i=0, to=1), 'stale')
        self.blocked(self.upload(self.first, scans(10)), 'stale')
        self.blocked(self.scan(self.first), 'stale')
        self.assertTrue(self.hub.worker.jobs.empty())
        self.assertEqual(self.doc('state'), changed)

    def test_bad_indices(self):
        for i in (-1, 3, 0.5, True):
            for action, opts in [('rotate', dict(i=i, k=1)), ('remove', dict(i=i)),
                                 ('move', dict(i=i, to=0)), ('move', dict(i=0, to=i))]:
                with self.subTest(action=action, opts=opts):
                    self.assertFalse(self.doc(action, self.first, **opts)['ok'])
        self.assertEqual(self.doc('state'), self.first)

    def test_missing_page_and_new_document(self):
        a, b, c = map(Path, core.DOC['pages'])
        b.unlink()
        state = self.doc('state')
        self.assertEqual([x['missing'] for x in state['items']], [False, True, False])
        self.preview(state, i=1, expected=404)
        self.blocked(self.doc('pdf', state), 'missing')
        self.assertTrue(self.hub.worker.jobs.empty())
        state = self.doc('remove', state, i=1)
        self.assertEqual([p['name'] for p in state['items']], [a.name, c.name])
        state = self.doc('undo', state)
        self.assertEqual(state['pages'], 1)
        self.assertTrue((c.parent / core.LY.doc_removed_dir() / c.name).is_file())
        state = self.doc('new', state)
        self.assertEqual(state['pages'], 0)
        self.assertTrue(a.is_file())
        self.blocked(self.doc('pdf', state), 'empty')

    def test_resume_before_scan_or_pdf(self):
        core.DOC.pop('root')  # force a fresh read of the manifest
        state = self.doc('state')
        self.assertTrue(state['resume'])
        self.preview(state)
        for action in ('pdf', 'remove', 'undo'):
            self.blocked(self.doc(action, state, i=0), 'resume')
        for source in ('glass', 'feeder'):
            self.blocked(self.scan(state, source), 'resume')
        self.blocked(self.upload(state, scans(95)), 'resume')
        self.assertTrue(self.hub.worker.jobs.empty())
        state = self.doc('resume', state)
        self.assertFalse(state['resume'])
        self.assertTrue(self.scan(state)['ok'])
        job, args = self.hub.worker.jobs.get_nowait()
        self.assertEqual(job, 'feeder')
        self.assertTrue(args['review'])
        self.assertTrue(self.hub.busy)

    def test_broken_upload_never_appends_partial_document(self):
        folder = Path(core.DOC['dir'])
        before = set(folder.iterdir())
        self.assertFalse(self.upload(self.first, scans(25), extra=7)['ok'])
        self.blocked(self.upload(self.first, b'not a TIFF'), 'import')
        # A readable first page followed by a corrupt second image.
        path = self.export / 'incomplete.pdf'
        pdfout.write(str(path), core.DOC['pages'], strict=True)
        data = path.read_bytes()
        pos = data.index(b'\xff\xd8', data.index(b'\xff\xd8') + 2)
        self.blocked(self.upload(self.first, data[:pos] + b'xx' + data[pos + 2:], path.name), 'import')
        self.assertEqual(self.doc('state'), self.first)
        self.assertEqual(set(folder.iterdir()), before)
        self.assertFalse(server.DROPS)

    def test_unreadable_draft_requires_new(self):
        first = Path(core.doc_page(0)[0])
        Path(core.DOC['path']).write_bytes(b'{')
        core.DOC.pop('root')
        state = self.doc('state')
        self.assertTrue(state['broken'])
        self.blocked(self.doc('resume', state), 'broken')
        self.blocked(self.doc('pdf', state), 'broken')
        self.blocked(self.scan(state), 'broken')
        self.blocked(self.upload(state, scans(90)), 'broken')
        self.assertTrue(self.hub.worker.jobs.empty())
        empty = self.doc('new', state)
        self.assertTrue(empty['ok'])
        self.assertFalse(empty['broken'])
        self.assertTrue(first.is_file())

    def test_stale_preview_of_another_document(self):
        empty = self.doc('new', self.first)
        new = self.upload(empty, scans(140))
        self.assertEqual(new['items'][0]['name'], self.first['items'][0]['name'])
        self.preview(self.first, expected=404)
        self.assertAlmostEqual(self.preview(new).getpixel((80, 80))[0], 140, delta=3)

    def test_preview_and_pdf_match_after_move_and_rotation(self):
        moved = self.doc('move', self.first, i=0, to=1)
        state = self.doc('rotate', moved, i=1, k=1)
        self.assertEqual(max(self.preview(state, 1, 'thumb').size), 256)
        page = self.preview(state, 1)
        self.assertEqual(page.size, (300, 240))
        self.assertGreater(page.getpixel((12, 228))[0], 200)
        sheet = self.preview(state, 1, 'pdf')
        w, h = sheet.size
        self.assertAlmostEqual(w / h, 210 / 297, places=3)
        self.assertEqual(sheet.getpixel((10, 10)), (255, 255, 255))
        self.assertAlmostEqual(sheet.getpixel((w // 2, h // 2))[0], 35, delta=3)
        left, top, right, bottom = sheet.convert('L').point(lambda v: 255 if v < 240 else 0).getbbox()
        self.assertAlmostEqual(left, w - right, delta=2)
        self.assertAlmostEqual(top, h - bottom, delta=2)
        self.assertAlmostEqual(right - left, 300 / 150 * 25.4 * w / 210, delta=2)
        self.assertAlmostEqual(bottom - top, 240 / 150 * 25.4 * h / 297, delta=2)
        self.assertTrue(self.doc('pdf', state, text=False)['ok'])
        job, params = self.hub.worker.jobs.get_nowait()
        self.assertEqual((job, params), ('doc_pdf', {'text': False}))
        self.hub.worker.do_doc_pdf(**params)
        pdf, = self.export.glob('DOC_*.pdf')
        pages = core.pdf_images(pdf)
        self.assertEqual([int(im[100, 100, 0]) for im, dpi in pages], [75, 35, 120])
        self.assertEqual(pages[1][0].shape[:2], page.size[::-1])
        self.assertGreater(pages[1][0][228, 12, 0], 200)
        self.assertEqual(core.doc_state()['pages'], 0)


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
