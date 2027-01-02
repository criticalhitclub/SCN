"""Archivio non disponibile. Ogni avvio usa una copia temporanea, senza scanner o rete.

    python strumenti/prova_cartella_avvio.py
    python strumenti/prova_cartella_avvio.py vecchio
"""
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dove import PROG


class Avvio(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        app = base / 'programma'
        app.mkdir()
        for f in Path(PROG).glob('*.py'):
            shutil.copyfile(f, app / f.name)
        shutil.copyfile(Path(PROG, 'recupero.html'), app / 'recupero.html')
        self.nome, self.cut, self.inbox = ('SCANSIONI', 'pronte', 'arrivo') if 'vecchio' in sys.argv else ('SCANS', 'cut', 'inbox')
        self.locale = base / self.nome
        self.disco = base / 'disco esterno'
        self.cfg = base / 'cartella_archivio.txt'
        self.cfg.write_text(str(self.disco), encoding='utf-8')
        self.in_attesa = self.locale / self.inbox / 'foto.png'
        self.in_attesa.parent.mkdir(parents=True)
        self.in_attesa.write_bytes(b'foto')
        (self.locale / self.cut).mkdir()
        self.app = app
        sys.path.insert(0, str(app))
        self.addCleanup(sys.path.remove, str(app))

    def avvia(self):
        global core, server
        import core, server
        self.assertEqual(Path(core.BASE), self.app.parent)

    def richiesta(self, metodo, endpoint, **dati):
        buf = json.dumps(dati).encode()
        r = SimpleNamespace(path=endpoint, headers={'Content-Length': len(buf)}, rfile=io.BytesIO(buf),
                            _send=lambda code, body, *a, **k: (code, body))
        return getattr(server.Handler, 'do_' + metodo)(r)

    def recupera(self, action, **dati):
        status, r = self.richiesta('POST', '/api/recupero', action=action, **dati)
        self.assertEqual(status, 200)
        return r

    def contenuto(self):
        return {p.relative_to(self.locale): p.read_bytes() if p.is_file() else None for p in self.locale.rglob('*')}

    def verifica(self, root):
        status, r = self.richiesta('GET', '/api/outdir')
        self.assertEqual(status, 200)
        self.assertFalse(r['failed'])
        self.assertEqual(r['now'], str(root))
        self.assertEqual(Path(server.DIR_PRONTE), root / self.cut)
        self.assertEqual(Path(core.DIR_ARRIVO), root / self.inbox)
        self.assertEqual(Path(core.DIR_DROP).parent, root / self.inbox)
        self.assertEqual(Path(server.DIR_MINI), Path(core.DIR_MINI))
        self.assertEqual((root / '.scn').exists(), self.nome == 'SCANS')
        self.assertIsNotNone(server.HUB)

    def test_prima_scelta_mac(self):
        import window
        self.cfg.unlink()
        root = self.disco / self.nome
        if self.nome == 'SCANSIONI': (root / self.cut).mkdir(parents=True)
        with patch.object(window.subprocess, 'run', return_value=SimpleNamespace(stdout=b'en')), \
                patch.object(window, '_osa', side_effect=[window._TESTI['en'][3][-1], str(self.disco)]):
            window._mac_chiedi_cartella()
        self.assertTrue(root.is_dir())
        self.avvia()
        self.verifica(root)

    def test_configurazione_illeggibile(self):
        prima = self.contenuto()
        self.cfg.write_bytes(b'\xff')
        self.avvia()
        self.assertIsNone(server.HUB)
        self.assertTrue(self.richiesta('GET', '/api/outdir')[1]['failed'])
        self.assertFalse(self.recupera('retry')['ok'])
        self.assertEqual(self.contenuto(), prima)
        self.assertTrue(self.recupera('reset')['ok'])
        self.verifica(self.locale)

    def test_standard_esplicito(self):
        self.cfg.write_text(str(self.locale.parent), encoding='utf-8')
        prova = self.locale / '.scn_prova'
        prova.write_bytes(b'originale')
        self.avvia()
        self.verifica(self.locale)
        self.assertEqual(prova.read_bytes(), b'originale')

    def test_disco_assente_e_ricollegato(self):
        prima = self.contenuto()
        self.avvia()
        self.assertIsNone(server.HUB)
        _, r = self.richiesta('GET', '/api/outdir')
        self.assertTrue(r['failed'])
        self.assertIsNone(r['now'])
        self.assertEqual(r['chosen'], str(self.disco))
        self.assertIn(b'/api/recupero', self.richiesta('GET', '/')[1])
        for path in ('/api/auto', '/api/scan', '/api/drop', '/api/cartella', '/api/doc', '/api/outdir'):
            self.assertEqual(self.richiesta('POST', path, action='fai')[0], 503)
        self.assertFalse(self.recupera('retry')['ok'])
        self.assertFalse(self.disco.exists())
        self.disco.mkdir()
        self.assertFalse(self.recupera('retry')['ok'])
        self.assertEqual(list(self.disco.iterdir()), [])
        root = self.disco / self.nome
        (root / self.cut).mkdir(parents=True)
        self.assertTrue(self.recupera('retry')['ok'])
        self.verifica(root)
        self.assertEqual(self.contenuto(), prima)
        # Una seconda finestra rimasta sulla schermata di recupero non cambia piu' la scelta.
        self.recupera('reset')
        self.assertEqual(core.out_scelta(), str(self.disco))

    def test_cambia_cartella(self):
        prima = self.contenuto()
        self.disco.touch()
        self.avvia()
        for risposta, campo in [('', 'cancel'), (None, 'nodialog')]:
            with patch.object(core, 'pick_folder_native', return_value=risposta):
                self.assertTrue(self.recupera('pick')[campo])
        for p in ('', 'relativo', str(self.disco)):
            self.assertFalse(self.recupera('set', path=p)['ok'])
        self.assertEqual(core.out_scelta(), str(self.disco))
        root = self.app.parent / 'destinazione' / self.nome
        root.parent.mkdir()
        self.assertTrue(self.recupera('set', path=str(root))['ok'])
        self.verifica(root)
        self.assertEqual(core.out_scelta(), str(root))
        self.assertEqual(self.contenuto(), prima)

    def test_usa_locale_solo_su_scelta(self):
        self.cfg.write_text(str(self.disco / self.nome), encoding='utf-8')
        self.avvia()
        self.assertFalse(self.disco.exists())
        self.assertFalse(self.recupera('retry')['ok'])
        with patch.object(core.os, 'remove', side_effect=PermissionError):
            self.assertFalse(self.recupera('reset')['ok'])
        self.assertIsNone(server.HUB)
        self.assertTrue(self.cfg.exists())
        self.assertTrue(self.recupera('reset')['ok'])
        self.verifica(self.locale)
        self.assertFalse(self.cfg.exists())
        self.assertEqual(self.in_attesa.read_bytes(), b'foto')

    def test_cartella_interna_non_utilizzabile(self):
        root = self.disco / self.nome
        root.mkdir(parents=True)
        (root / self.cut).touch()
        self.cfg.write_text(str(root), encoding='utf-8')
        prima = self.contenuto()
        self.avvia()
        self.assertIsNone(server.HUB)
        self.assertFalse(self.recupera('retry')['ok'])
        self.assertEqual(self.contenuto(), prima)


if __name__ == '__main__':
    # core e i moduli che lo importano fissano la cartella una volta per processo.
    if '--caso' in sys.argv:
        unittest.main(argv=[sys.argv[0], sys.argv[-1]], verbosity=2)
    else:
        for nome in unittest.defaultTestLoader.getTestCaseNames(Avvio):
            subprocess.run([sys.executable, '-B', __file__, *sys.argv[1:], '--caso', 'Avvio.' + nome], check=True)
