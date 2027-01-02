"""Lettere multipagina, senza scanner e senza toccare l'archivio personale.

    python strumenti/prova_lettere.py
    python strumenti/prova_lettere.py vecchio
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from dove import PROG


PAGINE = ['CS_0004', 'CS_10000', 'CS_0001', 'CS_0003']


def setUpModule():
    global core, lettere, cestino, LY, app
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    app = Path(tmp.name)
    for f in Path(PROG).glob('*.py'):
        shutil.copyfile(f, app / f.name)
    if 'vecchio' in sys.argv:
        (app / 'SCANSIONI' / 'pronte').mkdir(parents=True)
    sys.path.insert(0, str(app))
    unittest.addModuleCleanup(sys.path.remove, str(app))
    import core, lettere, cestino, layout as LY
    if not Path(core.OUT).is_relative_to(app):
        raise RuntimeError('Archivio fuori dalla prova')


def foto(n):
    return Path(core.DIR_PRONTE, n + '.png')


class Lettere(unittest.TestCase):
    def setUp(self):
        self.assertEqual(LY.ROOT_NAME, 'SCANSIONI' if 'vecchio' in sys.argv else 'SCANS')
        for gruppo in self.azione('list')['groups']:
            self.azione('delete', id=gruppo['id'])
        for i, n in enumerate(PAGINE):
            Image.new('L', (160, 200), 30 + 40 * i).save(foto(n), dpi=(300, 300))
        self.originali = {n: foto(n).read_bytes() for n in PAGINE}
        self.titolo = 'Lettera di Lucia'
        self.gruppo_id = self.azione('save', id='', title=self.titolo, pages=PAGINE.copy())['group']['id']

    def azione(self, action, **dati):
        risposta = lettere.azione(dict(action=action, **dati))
        self.assertTrue(risposta['ok'], risposta)
        return risposta

    def test_modifica_e_riapertura(self):
        ordine = [PAGINE[2], PAGINE[0], PAGINE[3], PAGINE[1]]
        for pagine in (ordine, ordine[1:], ordine[::-1]):
            g = self.azione('save', id=self.gruppo_id, title='Cartoline', pages=pagine)['group']
            self.assertEqual((g['id'], g['pages'], g['missing']), (self.gruppo_id, pagine, []))
        # Un nuovo processo non puo' rileggere il gruppo dalla memoria della prova.
        leggi = ("import json, sys\nsys.path.insert(0, '.')\nimport lettere\n"
                 "print(json.dumps(lettere.azione({'action': 'list'})['groups']))")
        gruppi = json.loads(subprocess.check_output([sys.executable, '-I', '-B', '-c', leggi], cwd=app))
        self.assertEqual(len(gruppi), 1)
        self.assertEqual((gruppi[0]['title'], gruppi[0]['pages'], gruppi[0]['missing']), ('Cartoline', ordine[::-1], []))
        self.azione('delete', id=self.gruppo_id)
        self.assertEqual(self.azione('list')['groups'], [])
        self.assertEqual({n: foto(n).read_bytes() for n in PAGINE}, self.originali)

    def test_esporta(self):
        prima = self.azione('export', id=self.gruppo_id, fmt='png')
        with patch.object(core, 'open_path') as apri:
            lettere.apri(self.gruppo_id)
            apri.assert_called_once_with(prima['folder'])
        occupato = Path(prima['folder'], prima['files'][0])
        self.assertEqual(occupato.read_bytes(), self.originali[PAGINE[0]])
        self.assertFalse(occupato.samefile(foto(PAGINE[0])))
        occupato.write_bytes(b'copia personale')
        Image.new('L', (200, 160), 205).save(foto(PAGINE[0]), dpi=(300, 300))
        self.originali[PAGINE[0]] = foto(PAGINE[0]).read_bytes()
        cartelle = {occupato.parent}
        for fmt, est in [('png', 'png'), ('jpeg', 'jpg'), ('tiff', 'tif')]:
            with self.subTest(fmt=fmt):
                risposta = self.azione('export', id=self.gruppo_id, fmt=fmt)
                d = Path(risposta['folder'])
                self.assertTrue(d.is_absolute() and d.is_relative_to(app))
                self.assertNotIn(d, cartelle)
                cartelle.add(d)
                nomi = [f'{self.titolo}_{i}.{est}' for i in range(1, 5)]
                self.assertEqual(risposta['files'], nomi)
                indice = json.loads((d / 'manifest.json').read_text(encoding='utf-8'))
                self.assertEqual((indice['title'], indice['format'], indice['id']), (self.titolo, fmt, self.gruppo_id))
                self.assertEqual(indice['pages'], [dict(page=i, id=n, file=f)
                                                  for i, (n, f) in enumerate(zip(PAGINE, nomi), 1)])
                for n, file in zip(PAGINE, nomi):
                    with Image.open(foto(n)) as src, Image.open(d / file) as dst:
                        self.assertEqual((dst.format, dst.size), (fmt.upper(), src.size))
                        self.assertAlmostEqual(dst.convert('L').getpixel((80, 80)), src.getpixel((80, 80)), delta=2)
        self.azione('delete', id=self.gruppo_id)
        self.assertEqual(occupato.read_bytes(), b'copia personale')
        self.assertEqual({n: foto(n).read_bytes() for n in PAGINE}, self.originali)

    def test_esportazione_interrotta(self):
        dest = Path(core.DIR_EXPORT)
        prima = set(dest.glob('*'))
        foto(PAGINE[2]).write_bytes(b'pagina troncata')
        with self.assertRaises((ValueError, OSError)):
            lettere.azione(dict(action='export', id=self.gruppo_id, fmt='png'))
        self.assertEqual(set(dest.glob('*')), prima)
        self.assertEqual(self.azione('list')['groups'][0]['pages'], PAGINE)

    def test_cestino_e_numero_riusato(self):
        n = PAGINE[1]
        self.assertEqual(cestino.cancella([n]), ([n], []))
        for riusato in (False, True):
            if riusato:
                Image.new('L', (160, 200), 231).save(foto(n))
            g = self.azione('list')['groups'][0]
            self.assertEqual((g['pages'], g['missing']), (PAGINE, [n]))
            with self.assertRaises((ValueError, OSError)):
                lettere.azione(dict(action='export', id=self.gruppo_id, fmt='png'))
            with self.assertRaises((ValueError, OSError)):
                lettere.azione(dict(action='save', id=self.gruppo_id, title=self.titolo, pages=PAGINE.copy()))
        foto(n).unlink()
        self.assertEqual(cestino.rimetti(), ([n], []))
        self.assertEqual(self.azione('list')['groups'][0]['missing'], [])
        self.assertEqual(foto(n).read_bytes(), self.originali[n])

    def test_pagina_diventata_retro(self):
        import server
        n, fronte = PAGINE[:2]
        with patch.object(server, 'assign_back', side_effect=OSError):
            self.assertIsNone(server.front_to_back(n, fronte, 0)[0])
        self.assertEqual(self.azione('list')['groups'][0]['missing'], [])
        self.assertEqual(foto(n).read_bytes(), self.originali[n])
        retro, errore = server.front_to_back(n, fronte, 0)
        self.assertEqual((retro, errore), (LY.back_name(fronte), ''))
        self.assertTrue(foto(retro).is_file())
        Image.new('L', (160, 200), 239).save(foto(n))
        self.assertEqual(self.azione('list')['groups'][0]['missing'], [n])
        with self.assertRaises(ValueError):
            lettere.azione(dict(action='export', id=self.gruppo_id, fmt='png'))

    def test_dati_non_validi(self):
        a = PAGINE[0]
        for pagine in ([], [a], [a, a], [a, 'CS_0999'], [a, LY.back_name(a)], [a, 'R0001_01']):
            with self.subTest(pagine=pagine), self.assertRaises((ValueError, OSError)):
                lettere.azione(dict(action='save', id=self.gruppo_id, title=self.titolo, pages=pagine))
        with self.assertRaises(ValueError):
            lettere.azione(dict(action='save', id=self.gruppo_id, title='', pages=PAGINE.copy()))
        with self.assertRaises(ValueError):
            lettere.azione(dict(action='export', id=self.gruppo_id, fmt='gif'))
        self.assertEqual(self.azione('list')['groups'][0]['pages'], PAGINE)


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
