"""SCN - PROVA DI AUTO E PELLICOLA (5.33) (strumento di sviluppo, non serve per usare il programma).

Il ponte TWAIN e' quello vero, con un modulo twain finto (driver installati, collegati o no, con o senza luce); lo scanner WIA e'
finto. Dimostra che AUTO pensa alla pellicola solo con uno scanner che puo' farla, che il ponte non apre mai il driver di un altro
scanner, e che V600 e V850 vanno come prima.

  python strumenti/prova_autofilm.py        esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, queue, time, json, subprocess
from dove import PROG as ROOT; TMP = tempfile.mkdtemp(prefix='scn_autofilm_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
os.environ.update(WINDIR=os.path.join(TMP, 'win'), SCN_FINTO=os.path.join(TMP, 'finto.json'), PYTHONDONTWRITEBYTECODE='1')
import numpy as np, cv2
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


# ------------------------------------------------------------------ lo scanner WIA finto e il modulo twain finto
open(os.path.join(TMP, 'scan_proc.py'), 'w').write('''
import sys, os, json, shutil
F = json.load(open(os.environ['SCN_FINTO']))
open(F['traccia'], 'a').write('wia ' + ' '.join(sys.argv[1:2]) + '\\n')
if sys.argv[1] == '--film-probe': print(json.dumps({'ok': False, 'name': F['wia'], 'note': 'no film item offered by the WIA driver'})); sys.exit()
shutil.copy(F['vetro'], sys.argv[7])
json.dump({'dpi': 100, 'bed': [8.5, 11.7], 'name': F['wia'], 'id': 'x', 'backend': 'wia', 'film_item': False}, open(sys.argv[7] + '.json', 'w'))
''')
os.makedirs(os.path.join(TMP, 'py32', 'twain'))
open(os.path.join(TMP, 'py32', 'twain', '__init__.py'), 'w').write('''
import json, os, shutil
from . import exceptions
F = json.load(open(os.environ['SCN_FINTO']))
def segna(t): open(F['traccia'], 'a').write(t + '\\n')
ICAP_XFERMECH, ICAP_PIXELTYPE, ICAP_UNITS, ICAP_BITDEPTH, ICAP_LIGHTPATH, ICAP_GAMMA = 0x103, 0x101, 0x102, 0x112B, 0x111E, 0x1108
ICAP_XRESOLUTION, ICAP_YRESOLUTION, ICAP_XNATIVERESOLUTION, ICAP_IMAGEFILEFORMAT = 0x1118, 0x1119, 0x1116, 0x110C
ICAP_PHYSICALWIDTH, ICAP_PHYSICALHEIGHT, CAP_UICONTROLLABLE, CAP_INDICATORS = 0x1111, 0x1112, 0x100E, 0x100B
TWTY_UINT16, TWTY_UINT32, TWTY_BOOL, TWTY_FIX32 = 4, 5, 6, 7
TWUN_INCHES = TWPT_BW = TWLP_REFLECTIVE = TWSX_NATIVE = 0
TWLP_TRANSMISSIVE = TWSX_FILE = 1; TWSX_MEMORY = TWPT_RGB = 2; TWFF_TIFF, TWFF_BMP, TWFF_PNG = 0, 2, 7
class Img:
    def save(self, p): shutil.copy(F['pellicola'], p)
class Source:
    def __init__(self, d): self.d = d; self.v = {ICAP_XRESOLUTION: 100., ICAP_YRESOLUTION: 100., CAP_UICONTROLLABLE: 1, ICAP_LIGHTPATH: 0, ICAP_XFERMECH: 0, ICAP_BITDEPTH: 8, ICAP_XNATIVERESOLUTION: 6400., ICAP_PHYSICALWIDTH: 2.7, ICAP_PHYSICALHEIGHT: 9.54}
    def get_capability(self, c):
        if c == ICAP_LIGHTPATH: return 4, (0, 0, [0, 1] if self.d['luce'] else [0])
        if c == ICAP_XRESOLUTION: return 7, {'MaxValue': 6400.}
        return 7, self.v.get(c, 0)
    def get_capability_current(self, c): return 7, self.v.get(c, 0)
    def set_capability(self, c, t, v):
        if (c == ICAP_LIGHTPATH and v and not self.d['luce']) or (c == ICAP_XFERMECH and v): raise exceptions.BadValue('no')
        self.v[c] = v
    def set_image_layout(self, a): pass
    def acquire_natively(self, after, before, show_ui, modal):
        segna('scansiona luce=%s' % self.v[ICAP_LIGHTPATH]); before({'XResolution': 200.}); after(Img(), 0)
    def close(self): pass
class SourceManager:
    def __init__(self, h): segna('ponte')
    @property
    def source_list(self): return [d['nome'] for d in F['driver']]
    def open_source(self, n):
        segna('apre ' + n); d = next(d for d in F['driver'] if d['nome'] == n)
        muto = d.get('muto') and open(F['traccia']).read().count('apre ') == 1            # appena sveglio: il primo contatto va male
        if not d['collegato'] or muto: print(json.dumps({'popup': 'Impossibile comunicare con lo scanner.', 'comm': True}), flush=True); raise exceptions.OperationError('open_source')
        return Source(d)
    def close(self): pass
''')
open(os.path.join(TMP, 'py32', 'twain', 'exceptions.py'), 'w').write('\n'.join(f'class {n}(Exception): pass' for n in ('CheckStatus', 'CancelAll', 'OperationError', 'BadValue')) + '\n')
shutil.copy(os.path.join(ROOT, 'twain_bridge.py'), os.path.join(TMP, 'py32'))
PY32 = os.path.join(TMP, 'py32', 'python.exe'); open(PY32, 'w').write(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n'); os.chmod(PY32, 0o755)

vetro = np.full((1170, 850, 3), 112, np.uint8); vetro[300:640, 200:640] = 20; vetro[700:900, 200:500] = (90, 160, 210)
porta = np.zeros((1908, 540, 3), np.uint8)
for i in range(4): porta[150 + i * 310:150 + i * 310 + 283, 180:369] = np.clip(np.random.default_rng(i).normal((70, 110, 190), 12, (283, 189, 3)), 0, 255)
cv2.imwrite('vetro.png', vetro); cv2.imwrite('porta.bmp', porta); cv2.imwrite('buio.bmp', np.zeros_like(porta))

import core, twain_bridge as TB


class Nt:                                      # core crede di essere su Windows: cosi' il riavvio dei servizi sarebbe possibile
    name = 'nt'
    def __getattr__(self, k): return getattr(os, k)
core.os = Nt(); C = {'servizi': 0, 'diag': 0, 'py32': 0}
def conta(k, r=None): C[k] += 1; return r
core.free_scanner = lambda kill_orphans=True: None; core.open_path = lambda p: None; core.wia_state = lambda: 'RUNNING'
core.restart_epson_service = lambda: conta('servizi', True); core.diag_epson = lambda: conta('diag'); core.ensure_py32 = lambda say=None: conta('py32', PY32)
MSG = getattr(core, 'FILM_NOUNIT_MSG', '(manca)')


def pc(wia, driver, foto='porta.bmp', pulito=True, scelto=None):
    """un computer: lo scanner in WIA e i driver TWAIN installati [(nome, marca nel file, collegato, luce)] -> worker di una sessione nuova"""
    if pulito:
        shutil.rmtree('win', ignore_errors=True); os.makedirs('win/twain_32')
        for i, (n, m, c, l) in enumerate(driver):
            os.makedirs(f'win/twain_32/d{i}'); open(f'win/twain_32/d{i}/a.ds', 'wb').write(b'MZ' + 'CompanyName\0\0'.encode('utf-16le') + (m + '\0').encode('utf-16le'))
        if os.path.exists(core.STATE): os.remove(core.STATE)
    json.dump({'wia': wia, 'traccia': os.path.join(TMP, 'traccia'), 'vetro': os.path.join(TMP, 'vetro.png'), 'pellicola': os.path.join(TMP, foto),
               'driver': [dict(nome=n, collegato=c, luce=l) for n, m, c, l in driver]}, open('finto.json', 'w'))
    core.CFG.clear(); core.CFG.update(backend='wia', id='x', name=wia if scelto is None else scelto); core.FILM.update(supporto='auto', tipo='auto')
    for k in ('_SEEN', '_SRC', '_MARCHE', '_DETTO'): getattr(core, k, {}).clear()
    return core.Worker(queue.Queue())


def giro(w, film=None):
    """un'anteprima -> dict: cosa e' uscito, cosa hanno visto i driver, quanto e' durata"""
    core.FILM['supporto'] = film if isinstance(film, str) else 'pellicola' if film else 'auto'
    open('traccia', 'w').close(); open(core.LOG, 'w').close(); [C.update({k: 0}) for k in C]; t = time.time(); e = None
    try: w.do_preview()
    except Exception as x: e = str(x)
    s = time.time() - t; ev = []
    while not w.ui.empty(): ev.append(w.ui.get())
    tr = open('traccia').read().splitlines(); log = open(core.LOG, encoding='utf-8').read()
    return dict(e=e, s=s, ev=ev, log=log, ponti=tr.count('ponte'), apre=[x[5:] for x in tr if x.startswith('apre ')], luce='scansiona luce=1' in tr, wia=len([x for x in tr if x.startswith('wia')]),
                stampe=any(k == 'preview' and not d.get('film') for k, d in ev), film=getattr(w, 'film', None) is not None, testi=[d.get('text') or '' for k, d in ev], riprova=log.count('libero e riprovo'), **C)
def riga(r): return f'{r["s"]:.2f} s, ponti {r["ponti"]}, aperti {r["apre"]}, riprove {r["riprova"]}, servizi {r["servizi"]}'


SAM, V6, V8 = 'Samsung Scanner Class Driver', 'EPSON Perfection V600', 'EPSON Perfection V800/V850'
EPSON = 'SEIKO EPSON CORP.'
print('(a) SAMSUNG M2070 IN WIA, DRIVER DEL V600 INSTALLATO MA NON COLLEGATO, ANTEPRIMA SCURA')
giro(pc(SAM, []), film='stampe'); base = giro(pc(SAM, []), film='stampe')['s']          # la stessa anteprima con PRINTS: quello che ci mette in piu' e' AUTO
for nome in (SAM, 'Samsung M2070 Series'):
    r = giro(pc(nome, [(V6, EPSON, False, True)])); ok(f'{nome}: stampe subito', r['stampe'] and not r['film'] and r['e'] is None and r['s'] - base < 1, f'con PRINTS {base:.2f} s; ' + riga(r))
    ok('il ponte non parte, niente riprove, niente servizi', r['ponti'] + r['riprova'] + r['servizi'] + r['diag'] + r['py32'] == 0)
    ok('una riga nel registro dice perche\'', r['log'].count('auto: niente pellicola') == 1, next((l[21:] for l in r['log'].splitlines() if 'niente pellicola' in l), ''))
r = giro(pc(SAM, [(V6, EPSON, False, True)], scelto='')); ok('primo avvio, nessuno scanner scelto: lo stesso', r['stampe'] and r['ponti'] == 0 and r['e'] is None, riga(r))
for modo in (['scan', os.path.join(TMP, 'p'), '300', '0'], ['limits']):            # stampe a 48 bit e misura dei limiti: anche il ponte da solo si rifiuta
    open('traccia', 'w').close(); core.scanner_seen(SAM) if hasattr(core, 'scanner_seen') else None
    j = json.loads(subprocess.run([PY32, os.path.join(TMP, 'py32', 'twain_bridge.py')] + modo, capture_output=True, text=True, env=core.bridge_env()).stdout.splitlines()[-1])
    ok(f'il ponte ({modo[0]}) non apre il driver Epson per il Samsung', j.get('error') == 'no TWAIN source' and 'apre' not in open('traccia').read(), str(j)[:90])
w = pc(SAM, [(V6, '', False, True)]); r = giro(w); ok('driver senza la marca nel file: solo l\'elenco, niente aperto', r['stampe'] and r['ponti'] == 1 and not r['apre'], riga(r))
r = giro(w); ok('e la volta dopo neanche quello', r['stampe'] and r['ponti'] == 0, riga(r))
r = giro(pc(SAM, [(V6, '', False, True)], pulito=False)); ok('nemmeno dopo un riavvio di SCN', r['stampe'] and r['ponti'] == 0, riga(r))

for lett, wia, drv in (('b', 'EPSON Perfection V600 Photo', V6), ('c', 'EPSON Perfection V850', V8)):
    print(f'({lett}) {wia}, DRIVER {drv}, PORTA-PELLICOLA SUL VETRO')
    w = pc(wia, [(V6 if drv == V8 else V8, EPSON, False, True), (drv, EPSON, True, True)]); r = giro(w)
    ok('AUTO: pellicola, col suo driver', r['film'] and r['luce'] and set(r['apre']) == {drv} and r['e'] is None, riga(r))
    ok('i fotogrammi si trovano', r['film'] and len(w.film['plan']['frames']) >= 3, len(w.film['plan']['frames']) if r['film'] else r['e'])
    r = giro(w); ok('la volta dopo si parte dalla pellicola', r['film'] and r['wia'] == 0 and set(r['apre']) == {drv}, riga(r))
    r = giro(pc(wia, [(V6, EPSON, False, True), (drv, EPSON, True, True)] if drv != V6 else [(drv, EPSON, True, True)]), film=1); ok('scelta a mano: pellicola', r['film'] and set(r['apre']) == {drv} and r['e'] is None, riga(r))
w = pc(V6, [(V6, EPSON, True, True)], foto='buio.bmp'); r = giro(w); r2 = giro(w)
ok('V600 col vetro scuro senza porta-pellicola: stampe, e non e\' un guasto da ricordare', r['stampe'] and r['luce'] and not getattr(w, '_film_ko', None) and r2['ponti'] == 0, riga(r))
r = giro(pc('', [(V6, EPSON, True, True)]), film=1); ok('un solo scanner senza nome, un solo driver: come prima', r['film'] and r['apre'][0] == V6, riga(r))

print('(d) IL SUO DRIVER TWAIN C\'E\', MA SENZA LUCE PER LA PELLICOLA')
D = [('Samsung M2070 Series', 'Samsung Electronics', True, False), (V6, EPSON, False, True)]
w = pc('Samsung M2070 Series', D); r = giro(w); ok('una prova sola, poi stampe', r['stampe'] and r['apre'] == [D[0][0]] and r['riprova'] == 0 and r['e'] is None, riga(r))
r = giro(w); ok('ricordato nella sessione', r['stampe'] and r['ponti'] == 0, riga(r))
st = core.load_state(); core.save_state({'counter': 3, 'film_known': {}}); r = giro(pc(D[0][0], D, pulito=False))
ok('e dopo un riavvio (lo dichiara il driver), anche se il server salva una copia vecchia dello stato', r['stampe'] and r['ponti'] == 0, riga(r))
M = 'Samsung M2070 Series'; SM = [(M, 'Samsung Electronics', False, True)]            # il nome in WIA non dice il modello: stessa marca e basta
w = pc(SAM, SM); r = giro(w); ok('driver solo della stessa marca che non risponde: una prova, niente servizi, stampe e l\'avviso', r['stampe'] and r['apre'] == [M] and r['riprova'] + r['servizi'] == 0 and core.FILM_DRIVER_AUTO_MSG in r['testi'], riga(r))
r = giro(w); ok('non riprova in questa sessione', r['ponti'] == 0 and r['stampe'], riga(r))
r = giro(pc(SAM, SM, pulito=False)); ok('ma domani si\' (non e\' certo che non abbia la luce)', r['apre'] == [M], riga(r))
json.dump(dict(json.load(open('finto.json')), driver=[dict(nome=M, collegato=True, luce=True)]), open('finto.json', 'w'))
r = giro(w, film=1); ok('riacceso e scelta a mano: va', r['film'], riga(r)); w._auto_last = None; r = giro(w); ok('e AUTO torna a provarci', r['luce'], riga(r))

print('(e) PELLICOLA SCELTA A MANO')
w = pc(SAM, [(V6, EPSON, False, True)]); giro(w); r = giro(w, film=1); ok('Samsung: il messaggio, subito', r['e'] == MSG and r['ponti'] == 0 and r['s'] < 1, f'{riga(r)}: {r["e"]}')
r = giro(pc(SAM, [(V6, EPSON, False, True)]), film=1); ok('Samsung, prima di qualsiasi anteprima', r['e'] == MSG and r['ponti'] == 0 and r['wia'] == 1, riga(r))
w = pc(V6, [(V6, EPSON, False, True)]); w.last_ok = time.time(); r = giro(w, film=1); ok('V600 che non risponde: i recuperi restano', r['riprova'] >= 1 and r['servizi'] == 1 and r['e'] == core.FILM_DRIVER_MSG, riga(r))

print('(g) IL CASO VERO: SCELTO IL V600 (STACCATO, CON LA PELLICOLA GIA\' MISURATA), C\'E\' SOLO IL SAMSUNG')
LIM = {'ok': True, 'source': V6, 'scanner': V6, 'ottica': 6400., 'pellicola': {'foto_35': 6400.}, 'riflessione': {'foto_35': 6400.}}
w = pc(SAM, [(V6, EPSON, False, True)], scelto=V6); core.CFG['id'] = '{6BDD}\\0000'; w._auto_last = 'film'
json.dump({'counter': 1, 'film_limits': LIM, 'twain_probe': V6, 'film_wia_no': core.CFG['id'], 'scanner': dict(core.CFG)}, open(core.STATE, 'w'))
AVV = f'{V6} is not connected: using {SAM}. SCN goes back to {V6} as soon as it is connected.'
core.scanner_seen(SAM) if hasattr(core, 'scanner_seen') else None         # Health lo vede appena SCN parte
r = giro(w); ok('stampe subito, il ponte non parte, niente riprove e servizi', r['stampe'] and r['ponti'] + r['riprova'] + r['servizi'] == 0 and r['s'] - base < 1, riga(r))
ok('si dice quale scanner si usa, e resta scritto', [x for x in r['testi'] if x][-1] == AVV, AVV)
r = giro(w); ok('una volta sola', AVV not in r['testi'] and r['stampe'] and r['ponti'] == 0, riga(r))
r = giro(w, film=1); ok('pellicola a mano: si dice perche\' no', r['ponti'] == 0 and 'is not connected, and Samsung' in (r['e'] or ''), r['e'])
env = core.bridge_env(); ok('al ponte va il nome del Samsung, senza il driver ricordato del V600', env['SCN_TWAIN_WANT'] == SAM and not env['SCN_TWAIN_LAST'])
ok('i limiti misurati del V600 non valgono per il Samsung', core.limits_of(LIM) == {})
st = core.load_state(); ok('la scelta salvata resta il V600, coi suoi ricordi', core.CFG['name'] == V6 and st['scanner']['name'] == V6 and st['film_limits'] == LIM)
json.dump(dict(json.load(open('finto.json')), wia=V6, driver=[dict(nome=V6, collegato=True, luce=True)]), open('finto.json', 'w')); core.scanner_seen(V6)
r = giro(w); ok('riattaccato il V600: si torna al V600 da soli, pellicola compresa', r['film'] and r['apre'] == [V6] and core.limits_of(LIM) == LIM and not core.stand_in(), riga(r))
w = pc(SAM, [(V6, EPSON, False, True)], scelto=V6); r = giro(w); ok('anche se Health non l\'aveva ancora visto', r['stampe'] and r['ponti'] == 0 and r['testi'].count(AVV) == 1, riga(r))

import types, scanners
def dm(*d): L = [types.SimpleNamespace(Type=1, DeviceID=i, Properties=lambda k, n=n: types.SimpleNamespace(Value=n)) for i, n in d]; return types.SimpleNamespace(DeviceInfos=types.SimpleNamespace(Count=len(L), Item=lambda i: L[i - 1]))
sceglie = lambda *d: scanners.pick_wia(dm(*d), '0', V6)[1]
ok('chi sceglie WIA: il V600 se c\'e\' (anche con l\'id cambiato), se no il Samsung', [sceglie(('1', SAM), ('0', V6)), sceglie(('0', SAM), ('1', V6)), sceglie(('1', SAM)), sceglie(('0', V6 + ' Photo'), ('1', SAM))] == [V6, V6, SAM, V6 + ' Photo'])

W = [dm(('1', SAM))]; wc = types.ModuleType('win32com.client'); wc.Dispatch = lambda n: W[0]; wp = types.ModuleType('win32com'); wp.client = wc
pcm = types.ModuleType('pythoncom'); pcm.CoInitialize = lambda: None; sys.modules.update({'win32com': wp, 'win32com.client': wc, 'pythoncom': pcm})
pc(SAM, [], scelto=V6); core.CFG['id'] = '0'; visti = []; H = core.Health(lambda st, n: visti.append(n)); H._service_ok = lambda: True
H.check(force=True); a = core.scanner_name(); W[0] = dm(('1', SAM), ('0', V6)); H.check(force=True)
ok('Health segue lo scanner che c\'e\', anche quando resta "pronto"', visti == [SAM, V6] and a == SAM and core.scanner_name() == V6, visti)

def fatto(collegato=True, muto=False):
    """un V600 con cui la pellicola ha gia' funzionato"""
    w = pc(V6, [(V6, EPSON, collegato, True)]); json.dump({'counter': 1, 'film_limits': LIM}, open(core.STATE, 'w')); driver(collegato, muto); return w
def driver(collegato, muto=False): json.dump(dict(json.load(open('finto.json')), driver=[dict(nome=V6, collegato=collegato, luce=True, muto=muto)]), open('finto.json', 'w'))
print('(h) V600 CHE FA GIA\' PELLICOLA, AUTO: IL DRIVER MANCA IL PRIMO CONTATTO')
for ultima in (None, 'film'):
    w = fatto(muto=True); w._auto_last = ultima; r = giro(w); ok(f'pellicola, col recupero (ultima volta: {ultima})', r['film'] and r['luce'] and r['riprova'] >= 1 and not r['stampe'] and r['e'] is None, riga(r))
print('(i) V600 CHE FA GIA\' PELLICOLA, AUTO: IL DRIVER NON RISPONDE MAI')
w = fatto(False); r = giro(w); ok('tutti i recuperi, poi stampe e l\'avviso', r['stampe'] and r['riprova'] >= 1 and r['servizi'] == 1 and core.FILM_DRIVER_AUTO_MSG in r['testi'] and r['e'] is None, riga(r))
r = giro(w); ok('l\'anteprima dopo non fa partire il ponte', r['stampe'] and r['ponti'] == 0, riga(r))
W[0] = dm(('x', V6)); H = core.Health(lambda st, n: None); H._service_ok = lambda: True; H.worker = w; H.check(force=True); r = giro(w); ok('Health lo vede sempre li\': ancora no', r['ponti'] == 0)
W[0] = dm(); H.check(force=True); W[0] = dm(('x', V6)); H.check(force=True); driver(True); r = giro(w); ok('spento e riacceso (visto da Health): AUTO ci riprova, pellicola', r['film'] and r['apre'] == [V6], riga(r))
w = fatto(False); w._film_ko = {V6}; H.worker = w; W[0] = dm(('y', SAM)); H.check(force=True); W[0] = dm(('y', SAM), ('x', V6)); H.check(force=True); driver(True); r = giro(w); ok('anche se intanto c\'era il Samsung', r['film'], riga(r))
w = fatto(False); w._auto_last = 'film'; w._repair_t = time.time(); r = giro(w); ok('non risponde nemmeno il vetro: il messaggio, come prima', (r['e'] or '').startswith(core.NOCOMM_MSG) and r['riprova'] == 1, f'{riga(r)}: {r["e"]}')
r = giro(w); ok('e l\'anteprima dopo va alle stampe senza ponte', r['stampe'] and r['ponti'] == 0, riga(r))
print('(j) V600 MAI USATO PER LA PELLICOLA, COL SUO DRIVER: IL PRIMO CONTATTO VA MALE')
w = pc(V6, [(V6, EPSON, True, True)]); driver(True, True); r = giro(w); ok('pellicola, col recupero', r['film'] and r['luce'] and r['riprova'] == 1 and not r['stampe'] and r['e'] is None, riga(r))
w = pc(V6, [(V6, EPSON, False, True)]); r = giro(w); r2 = giro(w); ok('non risponde mai: recuperi, stampe e avviso, poi basta', r['stampe'] and r['servizi'] == 1 and core.FILM_DRIVER_AUTO_MSG in r['testi'] and r2['stampe'] and r2['ponti'] == 0, riga(r))
w = pc(V6, [(V6, EPSON, True, False)]); r = giro(w); r2 = giro(pc(V6, [(V6, EPSON, True, False)], pulito=False)); ok('un driver che dichiara di non avere la luce: ricordato anche domani', r['stampe'] and r['apre'] == [V6] and r2['ponti'] == 0, riga(r))
L = []; leggi = core.ds_brands; core.ds_brands = lambda f: L.append(f) or leggi(f); w = pc(SAM, [(V6, EPSON, False, True)]); giro(w); giro(w); giro(w); core.ds_brands = leggi
ok('i file dei driver si leggono una volta per sessione', len(L) == 1, len(L))

print('(f) NOMI')
UG = (('EPSON Perfection V600', 'EPSON Perfection V600 Photo'), ('Perfection V600', 'EPSON V600'), ('EPSON Perfection V850', V8), ('EPSON Perfection V800', V8), ('Epson V850 Pro', V8), ('CanoScan LiDE 300', 'Canon LiDE300'),
      ('CanoScan 9000F', 'CanoScan 9000F Mark II'), ('Samsung M2070 Series', 'Samsung M2070FW'), ('EPSON GT-X980', 'EPSON GTX980'))
DI = ((V6, V8), (V6, 'EPSON XP-600 Series'), (V6, 'HP ScanJet 600'), (SAM, V6), ('Samsung M2070', V6), (V6, 'EPSON Perfection V370'), ('HP Scanner Class Driver', 'EPSON Scan'), ('CanoScan 9000F', 'CanoScan 8800F'), (V6, 'Samsung Scanner Class Driver'))
male = [p for p in UG for a, b in (p, p[::-1]) if TB.rank_sources([b], a) != [b]]; ok('lo stesso scanner scritto in modi diversi', not male, male or len(UG))
male = [p for p in DI for a, b in (p, p[::-1]) if TB.rank_sources([b], a)]; ok('scanner diversi, mai', not male, male or len(DI))
ok('driver generico senza modello: come prima', TB.rank_sources(['EPSON Scan', V8], V6) == ['EPSON Scan'] and TB.rank_sources(['TWAIN Scanner'], V6) == ['TWAIN Scanner'])
shutil.rmtree(TMP, ignore_errors=True)
print('\n' + (f'{len(KO)} PROVE NON PASSATE: ' + '; '.join(KO) if KO else 'tutto a posto')); sys.exit(1 if KO else 0)
