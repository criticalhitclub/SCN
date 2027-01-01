"""PEOPLE. Prove offline di paginazione su un indice sintetico, senza foto né modelli."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dove import PROG


def setUpModule():
    global volti
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    for f in Path(PROG).glob('*.py'):
        shutil.copyfile(f, Path(tmp.name, f.name))
    sys.path.insert(0, tmp.name)
    unittest.addModuleCleanup(sys.path.remove, tmp.name)
    import core, volti
    if not Path(core.OUT).is_relative_to(tmp.name):
        raise RuntimeError('Archivio fuori dalla prova')


def indice(n):
    ix = dict(v=1, foto={}, facce={}, gruppi={'g1': {'nome': 'Eva'}, 'g2': {'nome': 'Luca'}}, next=3)
    vettore = volti._enc([1] + [0] * 127)
    for i in range(n, -1, -1):
        ix['facce'][f'{i:012x}'] = dict(g='g1' if i else 'g2', foto=f'CS_{i:04d}', e=vettore, px=55, q=1)
    volti._save(ix)


class Pagine(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(volti, 'ready', return_value=False))
        self.enterContext(patch.object(volti, '_photos', return_value=[]))
        indice(75)

    def test_tutte_le_facce_una_volta(self):
        prima, altra = volti.state()['gruppi']
        self.assertEqual((prima['nome'], prima['n'], prima['foto']), ('Eva', 75, 75))
        self.assertEqual((altra['nome'], len(altra['facce'])), ('Luca', 1))
        with patch.object(volti, '_centroids', side_effect=AssertionError):
            pagine = [prima, volti.pagina('g1', 1), volti.pagina('g1', 2)]
        self.assertEqual([p['start'] for p in pagine], [0, 26, 52])
        self.assertEqual([len(p['facce']) for p in pagine], [26, 26, 23])
        self.assertEqual([f['foto'] for p in pagine for f in p['facce']], [f'CS_{i:04d}' for i in range(1, 76)])
        self.assertEqual(set(prima['facce'][0]), {'foto', 'id'})

    def test_correzioni_ultima_pagina(self):
        pagine = {'g1': 2}
        ultimo = volti.pagina('g1', 2)['facce'][-1]['id']
        volti.act('name', dict(g='g1', nome='Eva B.'))
        volti.act('move', dict(f=ultimo, g='g2'))
        g = volti.state(pagine)['gruppi'][0]
        self.assertEqual((g['nome'], g['page'], g['n']), ('Eva B.', 2, 74))
        self.assertIn(ultimo, [f['id'] for f in volti.pagina('g2', 0)['facce']])
        volti.act('noface', dict(f=ultimo))
        self.assertEqual(volti.pagina('g2', 0)['n'], 1)
        indice(53)
        volti.act('split', dict(f=volti.pagina('g1', 2)['facce'][0]['id']))
        g = volti.state(pagine)['gruppi'][0]
        self.assertEqual((g['page'], g['n'], len(g['facce'])), (1, 52, 26))

    def test_pagine_fuori_intervallo(self):
        for p in (-1, None, '1', 1.5, True):
            self.assertEqual(volti.pagina('g1', p)['page'], 0)
        self.assertEqual(volti.pagina('g1', 99)['page'], 2)
        volti.act('merge', dict(a='g1', b='g2'))
        self.assertIsNone(volti.pagina('g1', 1))
        self.assertEqual(volti.pagina('g2', 2)['n'], 76)
        self.assertIsNone(volti.pagina(None, 0))


if __name__ == '__main__':
    unittest.main(verbosity=2)
