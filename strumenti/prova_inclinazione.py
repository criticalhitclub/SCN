"""Prove sintetiche per Documenti, senza scanner. Eseguire con python strumenti/prova_inclinazione.py."""
from pathlib import Path
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import documenti


def quaderno(angle):
    page = np.full((800, 640), 245, np.uint8)
    for y in range(160, 641, 16):
        cv2.line(page, (144, y), (496, y), 130, 1)
    for x in range(144, 497, 16):
        cv2.line(page, (x, 160), (x, 640), 130, 1)
    for y in range(191, 640, 48):
        cv2.putText(page, 'Esempio 123', (160, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, 30, 2)
    M = cv2.getRotationMatrix2D((320, 400), angle, 1)
    scan = cv2.warpAffine(page, M, (640, 800), borderValue=245)
    cv2.rectangle(scan, (0, 0), (639, 799), 60, 2)
    return scan


class Inclinazione(unittest.TestCase):
    def test_quaderno(self):
        for angle in (-21, 14, 30):
            with self.subTest(angle=angle):
                scan = quaderno(angle)
                out, info = documenti.clean_page(scan, 75, crop=True, holes=False, mode='gray')
                self.assertAlmostEqual(info['gradi'], angle, delta=0.4)
                self.assertTrue(info['ritagliata'])
                self.assertTrue(350 <= out.shape[1] <= 400, out.shape)
                self.assertTrue(480 <= out.shape[0] <= 530, out.shape)
                self.assertAlmostEqual(documenti.skew_angle(out, 75), 0, delta=0.4)

    def test_piccole_inclinazioni(self):
        for angle in (0, -3, 4):
            scan = quaderno(angle)
            out, info = documenti.clean_page(scan, 75, clean=False, holes=False)
            self.assertAlmostEqual(info['gradi'], angle, delta=0.4)
            self.assertEqual(out.shape, scan.shape)

    def test_disattivato(self):
        scan = quaderno(21)
        out, _ = documenti.clean_page(scan, 75, straighten=False, clean=False, holes=False)
        np.testing.assert_array_equal(out, scan)

    def test_foglio_bianco(self):
        self.assertEqual(documenti.skew_angle(np.full((800, 640), 255, np.uint8), 75), 0)

    def test_angoli_conservati(self):
        scan = np.full((800, 640), 255, np.uint8)
        for x in (0, 620):
            for y in (0, 780):
                scan[y:y+20, x:x+20] = 0
        out = documenti.rotate(scan, 21)
        self.assertGreater(np.count_nonzero(out < 128), 1550)


if __name__ == '__main__':
    unittest.main(verbosity=2)
