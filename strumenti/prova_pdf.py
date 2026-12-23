"""Run from the SCN source root with its requirements installed.
Only the copied modules in a temporary directory see the test archive.
"""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

import numpy as np


def setUpModule():
    global core, pdfout
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    for source in Path(__file__).resolve().parents[1].glob('*.py'):
        shutil.copy(source, tmp.name)
    sys.path.insert(0, tmp.name)
    import core, pdfout


class PDF(unittest.TestCase):
    def test_indirect_stream_length(self):
        class Writer(pdfout.Writer):
            def _obj(self, i, body, stream=None):
                if b'/Subtype /Image' in body:
                    ref = self._new()
                    self._obj(ref, str(len(stream)).encode())
                    body = body.replace(b'/Length %d ' % len(stream), b'/Length %d 0 R ' % ref)
                super()._obj(i, body, stream)

        with tempfile.TemporaryDirectory() as tmp:
            for cls in (pdfout.Writer, Writer):
                with self.subTest(writer=cls.__qualname__):
                    path = os.path.join(tmp, 'page.pdf')
                    writer = cls(path)
                    for i in range(3):
                        writer.add(np.full((297, 210), i * 80, np.uint8), 25.4)
                    writer.close()
                    pages = core.pdf_images(path)
                    self.assertEqual([round(img.mean()) for img, dpi in pages], [0, 80, 160])


if __name__ == '__main__':
    unittest.main(verbosity=2)
