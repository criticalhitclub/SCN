"""SCN - PROVA DELLO SCANNER CHE MACOS NON APRE (5.34) (strumento di sviluppo, non serve per usare il programma).

Il caso di un report vero (Epson V37/V370, driver di macOS): "lo scanner non ha aperto la sessione in tempo". Un ImageCaptureCore finto, il
driver vero (scandrivers_pubblici) e la passata vera (scan_proc.py): la sessione chiesta si chiude, si riprova una volta, poi si dice cosa fare.
Senza un Mac: che macOS si comporti cosi' non lo prova. I 30 secondi di attesa del driver qui durano 0,3. Copia in una cartella provvisoria.

  python strumenti/prova_sessione.py      esce con 1 se una prova non passa (su Linux o Mac)"""
import sys, os, glob, queue, shutil, tempfile
from dove import PROG as ROOT; BASE = tempfile.mkdtemp(prefix='scn_sessione_'); TMP = os.path.join(BASE, 'app'); FINTI = os.path.join(BASE, 'finti')
os.makedirs(TMP); os.makedirs(FINTI)
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
FINTO = {'objc.py': 'super = super\ndef protocolNamed(n): return n\n',
'Foundation.py': r'''
import time
class NSObject:
    def __init_subclass__(c, protocols=None, **k): super().__init_subclass__(**k)
    @classmethod
    def alloc(c): return c()
    def init(s): return s
class NSRunLoop:
    @classmethod
    def currentRunLoop(c): return c()
    def runMode_beforeDate_(s, m, d): time.sleep(.01)
class NSDate:
    @staticmethod
    def dateWithTimeIntervalSinceNow_(t): return t
class NSURL:
    @staticmethod
    def fileURLWithPath_(p): return p
NSDefaultRunLoopMode, NSNotFound = 'd', -1
def NSMakeRect(*a): return a
''',
'ImageCaptureCore.py': r'''
import os, types
F = os.environ['SCN_FINTO']
def segna(x):
    with open(F + '.diario', 'a') as fh: fh.write(x + '\n')
def quale():
    with open(F) as fh: return fh.read()
class Indici(list):
    def firstIndex(s): return s[0] if s else -1
    def indexGreaterThanIndex_(s, i): return next((x for x in s if x > i), -1)
class Unita:
    def type(s): return 0
    def physicalSize(s): return types.SimpleNamespace(width=8.5, height=11.7)
    def supportedResolutions(s): return Indici([100, 300])
    preferredResolutions = supportedResolutions
    def supportedBitDepths(s): return Indici([1, 8])
    def __getattr__(s, k): return lambda *a: None
class Scanner:
    aperta = False
    def name(s): return 'EPSON Perfection V37/V370'
    def UUIDString(s): return 'UNO'
    def setDelegate_(s, d): s.d = d
    def hasOpenSession(s): return s.aperta
    def requestOpenSession(s):
        segna('apri'); c = quale(); prima = open(F + '.diario').read().split().count('apri') == 1
        if c == 'rifiuta': s.d.device_didOpenSessionWithError_(s, types.SimpleNamespace(localizedDescription=lambda: 'boh')); return
        if c == 'mai' or c == 'poi' and prima: return
        s.aperta = True; s.d.device_didOpenSessionWithError_(s, None)
        if c != 'pronto_mai': s.d.deviceDidBecomeReady_(s)
    def requestCloseSession(s):
        segna('chiudi'); s.aperta = False; s.d.device_didCloseSessionWithError_(s, None)
    def availableFunctionalUnitTypes(s): return [0]
    def selectedFunctionalUnit(s): return None if quale() == 'sorgente' else Unita()
    def requestScan(s):
        import tempfile, numpy as np, cv2
        segna('passata'); f = os.path.join(s.dove, 'p.tiff'); cv2.imwrite(f, np.full((200, 200, 3), 200, np.uint8))
        s.d.scannerDevice_didScanToURL_(s, types.SimpleNamespace(path=lambda: f)); s.d.scannerDevice_didCompleteScanWithError_(s, None)
    def setDownloadsDirectory_(s, p): s.dove = p
    def __getattr__(s, k): return lambda *a: None
class ICDeviceBrowser:
    @classmethod
    def alloc(c): return c()
    def init(s): return s
    def setDelegate_(s, d): s.d = d
    def setBrowsedDeviceTypeMask_(s, m): pass
    def start(s): s.d.deviceBrowser_didAddDevice_moreComing_(s, Scanner(), False)
def __getattr__(k):
    if k.startswith('IC'): return 0 if k.endswith('Flatbed') else 1
    raise AttributeError(k)
''',
# la passata (e solo lei) crede di essere su un Mac, coi 30 secondi del driver accorciati
'sitecustomize.py': r'''
import os, sys
if 'scan_proc.py' in ' '.join(getattr(sys, 'orig_argv', [])):
    sys.path.insert(0, os.getcwd()); import numpy, cv2, PIL.Image, uuid, platform
    sys.platform = 'darwin'; import scandrivers_pubblici as sp
    vera = sp._ica_pump; sp._ica_pump = lambda c, t, cancel=None: vera(c, .3 if t in (30.0, 3.0) else min(t, 5), cancel)
'''}
for n, t in FINTO.items():
    with open(os.path.join(FINTI, n), 'w') as fh: fh.write(t)
CONF = os.environ['SCN_FINTO'] = os.path.join(BASE, 'caso.txt'); os.environ['PYTHONPATH'] = FINTI
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import core
KO = []; VERO = core.time


class Tempo:
    def __getattr__(self, k): return getattr(VERO, k)
    @staticmethod
    def sleep(s): VERO.sleep(min(s, .05))


core.time = Tempo()
def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def leggi(p):
    try:
        with open(p, encoding='utf-8') as fh: return fh.read()
    except OSError: return ''


def giro(caso):
    with open(CONF, 'w') as fh: fh.write(caso)
    if os.path.exists(CONF + '.diario'): os.remove(CONF + '.diario')
    core.CFG.clear(); core.CFG.update(backend='ica', id='system:ica:UNO', name='EPSON Perfection V37/V370 (macOS)'); w = core.Worker(queue.Queue()); w.last_ok = VERO.time(); w._fallback_folder = lambda: False
    n = len(leggi(core.LOG)); limiti = []; vera = w._scan_once
    def una(*a, **k): limiti.append(a[7]); return vera(*a, **k)
    w._scan_once = una
    try: e = None; img = w.scan(100, 1, 1, 2, 2)
    except Exception as ex: e = f'{type(ex).__name__}: {ex}'; img = None
    return dict(e=e, img=None if img is None else img.shape[:2], fatto=leggi(CONF + '.diario').split(), log=[x[21:] for x in leggi(core.LOG)[n:].splitlines() if x[:2] == '20'], limiti=limiti)


MSG = 'ScanNeedsUser: ' + getattr(core, 'SESSION_MSG', '?')
r = giro('bene'); ok('quando va: si apre, si scansiona, si chiude', r['e'] is None and r['img'] == (200, 200) and r['fatto'] == ['apri', 'passata', 'chiudi'], (r['fatto'], r['e']))
r = giro('mai'); ok('la sessione non si apre (il caso del report): si chiude e si riprova una volta sola', r['fatto'] == ['apri', 'chiudi'] * 2, r['fatto'])
ok('  poi si dice cosa fare', r['e'] == MSG and all(k in MSG for k in ('macOS', 'Image Capture', 'FOLDER')), r['e'])
ok('  il registro dice in che stato era', any('la sessione con lo scanner non si e\' aperta (apertura): macOS non l\'ha mai aperta' in x for x in r['log']), r['log'][:1])
ok('  la passata ha il tempo di aspettare i 30 secondi del driver', min(r['limiti']) >= 45 + 30, r['limiti'])
r = giro('pronto_mai'); ok('aperta ma mai pronta: lo stesso, e il registro lo distingue', r['fatto'] == ['apri', 'chiudi'] * 2 and r['e'] == MSG and any('macOS la da\' aperta ma lo scanner non risponde' in x for x in r['log']), r['log'][:1])
r = giro('sorgente'); ok('aperta ma non risponde sul vetro: lo stesso', r['fatto'] == ['apri', 'chiudi'] * 2 and r['e'] == MSG and any('(sorgente)' in x for x in r['log']), r['log'][:1])
r = giro('poi'); ok('la seconda volta si apre: la scansione si fa e non si dice niente', r['e'] is None and r['img'] == (200, 200) and r['fatto'] == ['apri', 'chiudi', 'apri', 'passata', 'chiudi'], (r['fatto'], r['e']))
r = giro('rifiuta'); ok('macOS risponde con un errore suo: come prima, senza questo messaggio', r['e'] and r['e'] != MSG and 'chiudi' not in r['fatto'], r['e']); ok('  il registro dice quale', 'scanner non trovato: apertura dello scanner non riuscita: boh' in r['log'], r['log'][:1])

print('TUTTO BENE' if not KO else 'NON VA: ' + '; '.join(KO)); os.chdir(ROOT); shutil.rmtree(BASE, ignore_errors=True); sys.exit(1 if KO else 0)
