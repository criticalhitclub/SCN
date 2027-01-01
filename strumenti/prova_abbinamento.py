"""Abbina maschere sintetiche, senza scanner o archivio. Eseguire con python strumenti/prova_abbinamento.py."""
import sys
import unittest

import numpy as np

from dove import PROG

sys.path.insert(0, PROG)
import engine


def stampa(h, w):
    return {'sig': {'mask': np.full((h, w), 255, np.uint8)}, 'pos': None}


class Abbinamento(unittest.TestCase):
    def setUp(self):
        self.a = stampa(100, 180)
        self.b = stampa(170, 260)
        self.c = stampa(250, 350)

    def test_retro_in_piu(self):
        for ordine, attesi in (([self.a, self.b], [0, None]), ([self.b, self.a], [None, 0])):
            with self.subTest(attesi=attesi):
                res = engine.match_backs([self.a], ordine)
                self.assertEqual([r[0] for r in res], attesi)
                self.assertEqual(res[attesi.index(None)], (None, None, 0, False))

    def test_indici_e_rotazione(self):
        res = engine.match_backs([self.a, self.b], [self.c, self.b, stampa(180, 100)])
        self.assertEqual([r[0] for r in res], [None, 1, 0])
        self.assertEqual(res[2][2] % 2, 1)
        self.assertTrue(res[2][3])

    def test_fronti_in_piu_o_alla_pari(self):
        for fronti in ([self.a, self.b, self.c], [self.a, self.b]):
            res = engine.match_backs(fronti, [self.b, self.a])
            self.assertEqual([r[0] for r in res], [1, 0])

    def test_lato_vuoto(self):
        self.assertEqual(engine.match_backs([], [self.a]), [(None, None, 0, False)])
        self.assertEqual(engine.match_backs([self.a], []), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
