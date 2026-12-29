"""SCN - PROVA DI QUELLO CHE RESTA NEL REGISTRO (5.34) (strumento di sviluppo, non serve per usare il programma).

Senza scanner scelto, il registro dice che cosa si e' trovato (WIA, TWAIN, USB del driver universale), senza id e senza nomi di telefoni.
E la lettura dei retri salta con una riga i file che non ci sono piu'. Driver finti, archivio in una cartella provvisoria.

  python strumenti/prova_registro.py      esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, time
from dove import PROG as ROOT; BASE = tempfile.mkdtemp(prefix='scn_registro_'); TMP = os.path.join(BASE, 'app'); FINTI = os.path.join(BASE, 'finti')
os.makedirs(TMP); os.makedirs(os.path.join(FINTI, 'win32com'))
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
with open(os.path.join(FINTI, 'win32com', '__init__.py'), 'w') as fh: fh.write('')
with open(os.path.join(FINTI, 'pythoncom.py'), 'w') as fh: fh.write('def CoInitialize(): pass\n')
with open(os.path.join(FINTI, 'win32com', 'client.py'), 'w') as fh: fh.write(r'''
import os
class Col(list):
    Count = property(len)
    def Item(s, i): return s[i - 1]
class V:
    def __init__(s, v): s.Value = v
class Info:
    def __init__(s, n, t): s.n, s.Type, s.DeviceID = n, t, '{6BDD1FC6}\\0000'
    def Properties(s, k): return V(s.n)
class DM: DeviceInfos = Col([Info(*x.split('|')) for x in os.environ.get('SCN_WIA', '').split(';') if x])
def Dispatch(n): return DM()
''')
# la passata dell'elenco gira in un processo suo: li' si fa credere a scanners di essere su Windows, col TWAIN finto
with open(os.path.join(FINTI, 'sitecustomize.py'), 'w') as fh: fh.write(r'''
import os, sys
if 'scan_proc.py' in ' '.join(getattr(sys, 'orig_argv', [])):
    import importlib.abc
    sys.path.insert(0, os.getcwd()); import scanners
    class Nt:
        name = 'nt'
        def __getattr__(s, k): return getattr(os, k)
    scanners.os = Nt()
    scanners.list_twain = lambda: [{'backend': 'twain', 'id': n, 'name': n} for n in os.environ.get('SCN_TW', '').split(';') if n]
    scanners.list_twain64 = lambda: [{'backend': 'twain64', 'error': 'no twaindsm.dll'}]
''')
os.environ['PYTHONPATH'] = FINTI; os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import core, server, sane
KO = []; H = server.HUB


class Nt:
    name = 'nt'
    def __getattr__(self, k): return getattr(os, k)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def leggi():
    with open(core.LOG, encoding='utf-8') as fh: return fh.read()


print('NESSUNO SCANNER SCELTO')
server.os = Nt(); sane.available = sane.extra_available = lambda: False; sane.ensure = lambda *a, **k: None; sane.version = lambda: ''; sane.n_drivers = lambda: 0
class Tempo:
    def __getattr__(self, k): return getattr(time, k)
    @staticmethod
    def sleep(s): time.sleep(min(s, .05))
server.time = Tempo(); USB = {'model': 'Epson Perfection 3170', 'vid': '04b8', 'pid': '0116', 'state': 'driver_originale', 'backend': 'epson2', 'support': 'good'}


def avvio(sc, wia='', tw='', usb=()):
    H.state['scanner'] = sc; os.environ.update(SCN_WIA=wia, SCN_TW=tw); sane.usb_candidates = lambda: list(usb); n = len(leggi()); t = time.time(); server.sane_startup(); s = time.time() - t
    fine = time.time() + (8 if not sc['id'] and sc['backend'] != 'cartella' else 1.5)
    while time.time() < fine and 'driver universale conosce' not in leggi()[n:]: time.sleep(.1)
    return [x[21:].strip() for x in leggi()[n:].splitlines()], s


NO_ = {'backend': 'wia', 'id': None, 'name': ''}
r, s = avvio(NO_, 'EPSON Perfection 3170|65536;iPhone di Qualcuno|131072', 'EPSON 3170;WIA-EPSON', [USB])
ok('due righe: WIA, TWAIN, TWAIN 64 e USB', r == ['nessuno scanner scelto. WIA: EPSON Perfection 3170 (e 1 che non sono scanner) · TWAIN: EPSON 3170, WIA-EPSON · TWAIN 64: errore, no twaindsm.dll',
                                                 'USB che il driver universale conosce: Epson Perfection 3170 (04b8:0116, driver_originale)'], r)
ok('ne\' id ne\' nomi di telefoni', '6BDD' not in ' '.join(r) and 'Qualcuno' not in ' '.join(r)); ok('in sottofondo: l\'avvio non aspetta', s < .5, f'{s:.2f} s')
r, _ = avvio(NO_); ok('niente collegato: lo dice', r == ['nessuno scanner scelto. WIA: niente · TWAIN: niente · TWAIN 64: errore, no twaindsm.dll', 'USB che il driver universale conosce: niente'], r)
r, _ = avvio({'backend': 'wia', 'id': 'x', 'name': 'EPSON V600'}); ok('con uno scanner scelto: niente righe', not r, r)
r, _ = avvio({'backend': 'cartella', 'id': None, 'name': 'FOLDER'}); ok('con FOLDER: niente righe', not r, r)

print('RETRI CHE NON CI SONO PIU\'')
import numpy as np
from PIL import Image
retro = lambda n: os.path.join(core.DIR_PRONTE, n)
for n in ('CS_0001_back.png', 'CS_0003_back.png'): Image.fromarray(np.full((40, 60, 3), 240, np.uint8)).save(retro(n))
core.ocr.available = lambda: True; letti = []; core._newest_first = lambda ff: ['CS_0001_back.png', 'CS_0002_back.png', 'CS_0003_back.png', 'CS_0004_back.png']; core.rebuild_catalog = lambda *a, **k: None
def uno(p, f, *a, **k):
    letti.append(f)
    if f == 'CS_0003_back.png': os.remove(p); open(p, 'rb')              # tolto mentre lo si legge
    return True
core._back_one = uno; n = len(leggi()); core.ocr_backfill(deep_too=False); r = [x for x in leggi()[n:].splitlines()]
ok('gli altri si leggono lo stesso', letti == ['CS_0001_back.png', 'CS_0003_back.png'], letti)
ok('una riga per file, senza errori lunghi', [x[21:] for x in r if 'CS_' in x] == [f'lettura retro CS_000{k}_back.png: il file non c\'e\' piu\', lo salto' for k in (2, 3, 4)] and 'Error' not in ' '.join(r), r)
def rotto(*a, **k): raise ValueError('guasto vero')
core._back_one = rotto; n = len(leggi()); core.ocr_backfill(deep_too=False); ok('un errore vero resta scritto per intero', 'guasto vero' in leggi()[n:])

print('TUTTO BENE' if not KO else 'NON VA: ' + '; '.join(KO)); os.chdir(ROOT); shutil.rmtree(BASE, ignore_errors=True); sys.exit(1 if KO else 0)
