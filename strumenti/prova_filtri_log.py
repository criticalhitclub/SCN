"""LOG con filtri, senza scanner né modelli. Eseguire anche con 'vecchio' per SCANSIONI."""
import csv
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

from dove import PROG


A, B, C, D = 'CS_0001', 'CS_0002', 'CS_0003', 'CS_10000'
GIORNO = '2026-12-20'


def scrivi(file, righe):
    with open(file, 'w', encoding='utf-8-sig', newline='') as f:
        csv.writer(f, delimiter=';').writerows(righe)


def setUpModule():
    global core, iptc, ricerca_log, server, volti, LY, retro
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    app = Path(tmp.name)
    for f in Path(PROG).glob('*.py'):
        shutil.copyfile(f, app / f.name)
    if 'vecchio' in sys.argv:
        (app / 'SCANSIONI' / 'pronte').mkdir(parents=True)
    sys.path.insert(0, str(app))
    unittest.addModuleCleanup(sys.path.remove, str(app))
    import core, iptc, ricerca_log, server, volti, layout as LY
    if not Path(core.OUT).is_relative_to(app):
        raise RuntimeError('Archivio fuori dalla prova')
    retro = LY.back_name(A)
    for n in (A, B, C, D, retro):
        Image.new('L', (80, 60), 100).save(Path(core.DIR_PRONTE, n + '.png'))
    nomi = [A, B, C, retro] + ['CS_9999'] * 246 + [D, D]
    scrivi(core.REGISTRO, [(GIORNO + 'T12:00:00', n, 'retro' if n == retro else 'fronte', 300) for n in nomi])
    iptc.salva(A, dict(keywords=['Roma'], persons=['Lucia Riva'], city='Orvieto', date='1958-07',
                       event='Nozze', source='Fondo Bianchi', inventory='INV-37'))
    iptc.salva(B, dict(keywords=['Romagna'], date='1958-08-25'))
    iptc.salva(C, dict(title='Roma estate'))


class Filtri(unittest.TestCase):
    def setUp(self):
        self.assertEqual(LY.ROOT_NAME, 'SCANSIONI' if 'vecchio' in sys.argv else 'SCANS')
        for p in (core.CATALOGO, core.CATALOGO_RETRO, LY.path(core.OUT, 'people_index')):
            Path(p).unlink(missing_ok=True)
        self.log = ricerca_log.Registro()
        self.leggi = Mock(wraps=server.log_rows)

    def pagina(self, page=0, **dati):
        return self.log.pagina(dict(page=page, **dati), self.leggi)

    def nomi(self, side='front', **filtri):
        return [r['n'] for r in self.pagina(filters=dict(side=side, **filtri))['rows']]

    def test_etichette_e_data(self):
        self.assertEqual(self.nomi(label=' ROMA '), [A])
        self.assertEqual(self.nomi(side='back', label='Roma', person='Lucia'), [retro])
        self.assertEqual(self.nomi(q='Roma'), [C, B, A])
        self.assertEqual(self.nomi(date='1958'), [B, A])
        self.assertEqual(self.nomi(date='1958-07'), [A])
        self.assertEqual(self.nomi(date=GIORNO), [])
        campi = dict(person='riva', date='1958-07', place='ORVIETO', event='nozze', source='Bianchi', inventory='inv-37')
        self.assertEqual(self.nomi(**campi), [A])
        for k in campi:
            with self.subTest(campo=k):
                self.assertEqual(self.nomi(**{**campi, k: 'assente'}), [])

    def test_people(self):
        with patch.object(volti, '_load', side_effect=AssertionError('Indice assente')):
            self.assertEqual(self.nomi(person='Léa'), [])
            self.assertEqual(self.nomi(person='Lucia'), [A])
        ix = volti._load()
        ix['gruppi']['g1'] = dict(nome='Léa Serra')
        ix['facce'] = {'f1': dict(foto=A, g='g1'), 'f2': dict(foto=B, g='g1', no=True)}
        volti._save(ix)
        self.assertEqual(self.nomi(person='Léa'), [A])
        self.assertEqual(self.nomi(person='LÉA', place='Orvieto', label='Roma'), [A])
        ix['gruppi']['g1']['nome'] = 'Ada'
        volti._save(ix)
        self.assertEqual(self.nomi(person='Léa'), [])

    def test_cataloghi(self):
        self.assertEqual(self.nomi(ocr='Saluti'), [])
        scrivi(core.CATALOGO, [('file', 'place', 'text on the picture', 'back transcription'),
                               (C, 'Torino', 'Saluti; da qui', 'Alla mamma')])
        self.assertEqual(self.nomi(ocr='Saluti'), [C])
        self.assertEqual(self.nomi(ocr='alla mamma', place='TORINO'), [C])
        scrivi(core.CATALOGO_RETRO, [('file', 'front', 'all printed text (OCR)', 'transcription (deep reading)'),
                                     (retro, A, 'Studio Baldi', 'Vacanza al mare')])
        self.assertEqual(self.nomi(ocr='baldi', person='Lucia'), [A])
        self.assertEqual(self.nomi(side='back', ocr='MARE'), [retro])
        Path(core.CATALOGO_RETRO).unlink()
        self.assertEqual(self.nomi(side='back', ocr='MARE'), [])

    def test_pagine_e_cache(self):
        p = self.pagina()
        self.assertEqual((len(p['rows']), p['total'], p['matched']), (250, 252, 252))
        self.assertEqual(p['counts'], dict(front=251, back=1, film=0))
        self.assertEqual(p['pos'], {D: 0, A: 248, C: 249, B: 250})
        self.assertEqual(p['days'][GIORNO], dict(n=252, ids=[D, A, C, B]))
        q = self.pagina(90, version=p['version'])
        self.assertEqual((q['page'], [r['n'] for r in q['rows']]), (1, [B, A]))
        self.assertNotIn('pos', q)
        self.assertNotIn('etichette', q)
        r = self.pagina(1, filters=dict(label='Roma'), version=p['version'])
        self.assertEqual((r['page'], r['matched'], r['pos']), (0, 2, {A: 0}))
        self.assertNotEqual(r['version'], p['version'])
        self.leggi.assert_called_once_with()
        self.pagina(refresh=True)
        self.assertEqual(self.leggi.call_count, 2)

    def test_limite_selezione(self):
        modello = server.log_rows(limit=1)['rows'][0]
        righe = [dict(modello, n=f'CS_{n:04d}') for n in range(1, 5003)]
        p = self.log.pagina(dict(page=20), lambda: dict(rows=righe, total=len(righe), etichette=[]))
        giorno = p['days'][GIORNO]
        self.assertEqual((giorno['n'], len(giorno['ids'])), (5002, 5001))
        self.assertEqual(p['pos']['CS_5002'], 5001)


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
