"""SCN - PROVA DELLE RISOLUZIONI VERE (5.33) (strumento di sviluppo, non serve per usare il programma).

Senza scanner: un WIA finto intero (win32com finto, la passata gira davvero in scan_proc.py), un TWAIN a 32 bit finto, un motore TWAIN 64
finto e le risposte eSCL. Si lavora su una copia del programma in una cartella temporanea: l'archivio vero non si tocca.
  python strumenti/prova_dpi.py        esce con 1 se una prova non passa"""
import sys, os, json, shutil, tempfile, glob, csv, queue, types, time
from dove import PROG as ROOT; sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix='scn_dpi_'); APP = os.path.join(TMP, 'app'); FINTI = os.path.join(TMP, 'finti'); CONF = os.path.join(TMP, 'driver.json')
os.makedirs(APP); os.makedirs(os.path.join(FINTI, 'win32com')); DIARIO = os.path.join(TMP, 'passate.txt')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, APP)

# ------------------------------------------------------------------ il WIA finto (vive anche nel processo della passata)
FINTO = r'''
import json, os
import numpy as np, cv2
C = json.load(open(os.environ['SCN_FINTO'], encoding='utf-8'))
class P:
    def __init__(s, pid, v, su=None, **k): s.__dict__.update(PropertyID=pid, v=v, su=su, Name=str(pid), SubType=0, **k)
    def __getattr__(s, k):
        if k == 'Value': return s.v
        raise AttributeError(k)
    def __setattr__(s, k, v): s.__dict__['v'] = s.su(v) if s.su else v
class Col(list):
    Count = property(len)
    def Item(s, i): return s[i - 1]
class Props(list):
    def __call__(s, n): return s[0] if n in ('Name', 'Item Name') else (_ for _ in ()).throw(KeyError(n))
def pagina(w, h):
    """una foto su vetro chiaro, con un disegno fitto: i pixel si possono confrontare uno per uno"""
    a = np.full((h, w, 3), 245, np.uint8); m = max(2, min(w, h) // 8); y, x = np.mgrid[0:h - 2 * m, 0:w - 2 * m]
    a[m:h - m, m:w - m] = np.dstack([(x * 7 + y * 3) % 181, (x + y * 5) % 173, (x * 3 + y) % 167]).astype(np.uint8); return a
class Img:
    def __init__(s, a, dpi): s.a, s.dpi = a, dpi
    def SaveFile(s, f):
        b = bytearray(cv2.imencode('.bmp', s.a)[1].tobytes()); b[38:46] = int(round(s.dpi / .0254)).to_bytes(4, 'little') * 2
        open(f, 'wb').write(b)
class Dev:
    def __init__(d):
        d.X, d.Y, d.R2 = P(6151, 850), P(6152, 1170), P(6148, 100)
        sub = {'SubTypeValues': C['elenco']} if 'elenco' in C else {'SubTypeMin': C['da_a'][0], 'SubTypeMax': C['da_a'][1], 'SubTypeStep': 1}
        d.R = P(6147, 100, d.metti, **sub)
        it = type('It', (), {})(); it.Items = Col(); it.Transfer = d.passa
        it.Properties = Props([P(1, 'vetro'), P(4125, '{FB607B1F-43F3-488B-855B-FB703EC342A6}'), P(6146, 1), d.R, d.R2, P(6149, 0), P(6150, 0), d.X, d.Y])
        d.Items = Col([it]); d.Properties = [P(3074, 8500), P(3075, 11700)] + ([P(3090, C['ottica'][0]), P(3091, C['ottica'][1])] if C.get('ottica') else [])
    def metti(d, v):
        if v > (C.get('accetta') or (max(C['elenco']) if 'elenco' in C else C['da_a'][1])): raise ValueError('value out of range')
        return min(v, C.get('muto') or v)                              # muto: un driver che ne mette un'altra senza dirlo
    def passa(d, fmt=None):
        w, h, r = int(d.X.v), int(d.Y.v), d.R.v
        if fmt and 'B96B3CAB' not in fmt: raise Exception('format not supported -2147467263')      # solo BMP, come il Samsung
        if C.get('rende'): w, h = int(w * C['rende']), int(h * C['rende'])
        if C.get('corta'): h = int(h * C['corta'])
        with open(C['diario'], 'a') as fh: fh.write(f'{r}\n')
        return Img(pagina(w, h), r)
class Info:
    DeviceID = 'finto'; Type = 1; Properties = Props([P(7, C.get('nome', 'Scanner finto'))])
    def Connect(s): return Dev()
class DM: DeviceInfos = Col([Info()])
def Dispatch(n): return DM()
'''
open(os.path.join(FINTI, 'win32com', 'client.py'), 'w', encoding='utf-8').write(FINTO); open(os.path.join(FINTI, 'win32com', '__init__.py'), 'w').close()
open(os.path.join(FINTI, 'pythoncom.py'), 'w').write('def CoInitialize(): pass\n')
os.environ.update(PYTHONPATH=FINTI, SCN_FINTO=CONF, PYTHONDONTWRITEBYTECODE='1')
sys.path[:0] = [APP, FINTI]; os.chdir(APP)
import numpy as np, cv2
from PIL import Image
json.dump({'elenco': [75], 'diario': DIARIO}, open(CONF, 'w'))
import core, scanners, server
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


H = server.HUB; W = core.Worker(queue.Queue())
core.QUALITY.update(taglio='off', bit16=False, passate=1, polvere=False, restauro=False); core.FILM['supporto'] = 'stampe'
UI = []; H.push = lambda kind, **k: UI.append((kind, json.loads(json.dumps(k, default=float))))
REG = []; vero_log = core.log_line; core.log_line = lambda t: (REG.append(str(t)), vero_log(t))[1]
N = [0]


def collega(**c): json.dump(dict(c, diario=DIARIO), open(CONF, 'w')); open(DIARIO, 'w').close(); REG.clear(); UI.clear()
def scegli(d): H.state['dpi'] = d; H.limita(['dpi'])
def driver(**c):
    """uno scanner nuovo, mai visto"""
    collega(**c)
    for k in ('scanner_info', 'scanner_infos', 'film_limits', 'dpi_voluti'): H.state.pop(k, None)
    H.state['scanner'] = {'backend': 'wia', 'id': 'finto', 'name': c.get('nome', 'Scanner finto')}; core.CFG.clear(); core.CFG.update(H.state['scanner']); core._SEEN = {}; W.last_ok = time.time(); W._info_piena = None


def eventi():
    """quello che il lavoro dice al server, passato al server vero"""
    out = []
    while not W.ui.empty():
        kind, kw = W.ui.get(); out.append((kind, kw))
        if kind == 'scanner_info': H.on_worker(kind, kw)
    return out


def passate(): return [int(float(x)) for x in open(DIARIO).read().split()]
def anteprima(): W.scan(core.PREVIEW_DPI, color=True); eventi()


def scansiona(dpi, box=(1.0, 1.0, 2.0, 1.5), side='fronte', prima=True):
    """preview e scansione, come premendo SCAN ALL -> (immagine finita, dpi nel file, dpi nel registro, scheda)"""
    if prima: anteprima()
    open(DIARIO, 'w').close(); N[0] += 1; x, y, w, h = box; k = core.PREVIEW_DPI
    b = {'idx': 0, 'on': True, 'bbox': box, 'rect': (((x + w / 2) * k, (y + h / 2) * k), (w * k, h * k), 0.0)}
    W.do_scan([b], dpi, side, False, [f'CS_{N[0]:04d}'], bg=None, contrast=False); core._EXTRAS.submit(int).result()
    done = next(kw for kd, kw in eventi() if kd == 'done_one'); im = Image.open(done['path']); im.load()
    with open(core.REGISTRO, encoding='utf-8') as fh: riga = [r for r in csv.reader(fh, delimiter=';') if len(r) > 3 and r[1] == done['name']][-1]
    return im, round(im.info['dpi'][0], 1), int(riga[3]), done


def coerente(im, dpi, reg, box):
    """dpi del file = dpi del registro = pixel / pollici"""
    return abs(dpi - reg) < .5 and abs(im.size[0] / box[2] / dpi - 1) < .01 and abs(im.size[1] / box[3] / dpi - 1) < .01


B = (1.0, 1.0, 2.0, 1.5); SAMSUNG = dict(elenco=[75, 100, 150, 200, 300, 600], ottica=(600, 600), nome='Samsung Scanner Class Driver')
print('(a) Samsung M2070: elenco fino a 600, ottica 600')
driver(**SAMSUNG); scegli(1200); s = H.settings(); ok('prima dell\'anteprima il limite non si sa', s['res_kind'] == '' and not s['res_known'] and s['dpi'] == 1200 and H.device_json()['max_dpi'] is None)
im, d, r, c = scansiona(1200, prima=False); s = H.settings()
ok('gli scatti sono solo i suoi', s['print_steps'] == [75, 100, 150, 200, 300, 600], s['print_steps'])
ok('il massimo e\' 600, ed e\' quello ottico', (s['print_max'], s['res_kind'], s['film_max']) == (600, 'optical', 600), (s['print_max'], s['res_kind'], s['film_max']))
ok('il numero scelto prima (1200) scende a 600, e la finestra lo riceve', s['dpi'] == 600 and any(k == 'settings' and v['settings']['dpi'] == 600 for k, v in UI))
ok('chiesti 1200 senza sapere il limite: passata a 600', passate() == [600], passate())
ok('file, registro e pixel dicono 600', d == 600 and coerente(im, d, r, B), (im.size, d, r)); ok('la scheda lo dice', 'scanned at 600 dpi' in c['note'], c['note'])
im, d, r, c = scansiona(300); ok('a 300 dpi: 300, nessuna nota', coerente(im, d, r, B) and d == 300 and passate() == [300] and not c['note'], (im.size, d, r))
im, d, r, c = scansiona(250); ok('a 250 (che non ha): legge a 300 e riduce, il file e\' a 250', coerente(im, d, r, B) and d == 250 and passate() == [300], (im.size, d, r))

print('(b) il driver elenca fino a 4800, l\'ottica e\' 600')
driver(elenco=[75, 150, 300, 600, 1200, 2400, 4800], ottica=(600, 1200)); im, d, r, c = scansiona(4800); s = H.settings()
ok('sopra 600 non si offre niente', s['print_steps'] == [75, 150, 300, 600] and s['print_max'] == 600 and s['res_kind'] == 'optical', s['print_steps'])
ok('chiesti 4800: passata a 600', passate() == [600] and d == 600 and coerente(im, d, r, B), (passate(), im.size, d, r))
H.state['scanner_info'].update(resolutions=[75, 150, 300, 600, 1200, 2400, 4800], res_max=4800, ottica=600)
ok('anche con i dati salvati da una versione vecchia', H.print_max() == 600 and max(H.res_steps()) == 600, H.res_steps())

print('(c) intervallo continuo 50-1200, ottica 1200')
driver(da_a=[50, 1200], ottica=(1200, 1200)); im, d, r, c = scansiona(700); s = H.settings()
ok('massimo 1200, scatti di serie', s['print_max'] == 1200 and s['print_steps'] is None and s['res_kind'] == 'optical', (s['print_max'], s['print_steps']))
ok('a 700 dpi passa a 700', passate() == [700] and coerente(im, d, r, B) and d == 700, (im.size, d, r))
driver(da_a=[50, 9600], ottica=(1200, 1200)); im, d, r, c = scansiona(9600); ok('intervallo fino a 9600: si ferma a 1200', H.print_max() == 1200 and passate() == [1200] and d == 1200, (H.print_max(), passate(), d))

print('(d) V600: l\'elenco WIA si ferma a 1200, l\'ottica e\' 6400')
V600 = dict(elenco=[75, 150, 300, 600, 1200], ottica=(6400, 9600), accetta=6400, nome='EPSON Perfection V600'); driver(**V600); P = (1.0, 1.0, .5, .4); H.state['dpi'] = 4800
im, d, r, c = scansiona(2400, P); s = H.settings()
ok('scatti come prima, fino a 6400', s['print_steps'] == [75, 150, 300, 600, 1200, 1600, 2400, 3200, 4800, 6400] and s['print_max'] == 6400, s['print_steps'])
ok('una zona piccola passa davvero a 2400', passate() == [2400] and d == 2400 and coerente(im, d, r, P), (im.size, d, r)); ok('il numero scelto resta 4800', s['dpi'] == 4800, s['dpi'])
driver(**dict(V600, accetta=1200)); im, d, r, c = scansiona(2400, P); ok('se il driver rifiuta 2400: il massimo vero, scritto dappertutto', passate() == [1200] and d == 1200 and coerente(im, d, r, P) and 'scanned at 1200 dpi' in c['note'], (im.size, d, r, c['note']))

print('(e) il driver non dichiara l\'ottica')
driver(elenco=[100, 200, 400, 1200]); im, d, r, c = scansiona(2400); s = H.settings()
ok('si offre quello che elenca, ed e\' detto "del driver"', s['print_steps'] == [100, 200, 400, 1200] and s['res_kind'] == 'driver', (s['print_steps'], s['res_kind'])); ok('chiesti 2400: 1200', passate() == [1200] and d == 1200, (passate(), d))

print('(f) il driver dice 600 ma i pixel sono meno')
driver(**dict(SAMSUNG, rende=.5)); im, d, r, c = scansiona(600)
ok('vincono i pixel: 300 nel file e nel registro', d == 300 and coerente(im, d, r, B), (im.size, d, r)); n = [x for x in REG if x.startswith('risoluzione: ')]; ok('e il log lo dice', bool(n), n[-1] if n else '')
driver(**dict(SAMSUNG, muto=300)); im, d, r, c = scansiona(600); ok('il driver mette 300 senza dirlo: 300, e la zona e\' intera', d == 300 and coerente(im, d, r, B), (im.size, d, r))
driver(**dict(SAMSUNG, corta=.9)); im, d, r, c = scansiona(600); ok('esce una striscia piu\' corta: la risoluzione resta 600', d == 600 and abs(im.size[0] - 1200) < 3, (im.size, d, r))
driver(**dict(SAMSUNG, rende=.5)); im, d, r, c = scansiona(600, side='retro'); ok('anche i retri', d == 300 and r == 300, (im.size, d, r))

print('(g) la grezza che arriva in BMP')
driver(**SAMSUNG); im, d, r, c = scansiona(600); g = os.path.join(core.DIR_GREZZE, core.LY.raw_name(c['name']))
import win32com.client as wf
att = wf.pagina(1200, 900)
with open(g, 'rb') as fh: a = fh.read()
ok('e\' un PNG vero', a[:8] == b'\x89PNG\r\n\x1a\n' and Image.open(g).format == 'PNG', f'{len(a) // 1024} KB, il BMP era {(1200 * 900 * 3 + 54) // 1024}')
ok('pixel identici', np.array_equal(cv2.imread(g, cv2.IMREAD_UNCHANGED), att)); Image.open(g).verify(); ok('coi suoi dpi', round(Image.open(g).info['dpi'][0]) == 600)
ok('nessun provvisorio in giro', not [f for f in os.listdir(core.DIR_GREZZE) if f.endswith('.tmp')])
f = os.path.join(TMP, 'x.png')
for est, v in (('bmp in grigio', att[..., 0]), ('tif a 16 bit', att.astype(np.uint16) * 257)):
    cv2.imencode('.' + est[:3], v)[1].tofile(f); fatto = core.grezza_png(f, 600); q = cv2.imread(f, cv2.IMREAD_UNCHANGED)
    with open(f, 'rb') as fh: t = fh.read(4)
    ok(est + ': stessi pixel', fatto and t == b'\x89PNG' and q.dtype == v.dtype and np.array_equal(q, v))
t = os.stat(f).st_mtime_ns; ok('un PNG vero non si tocca', core.grezza_png(f, 600) is False and os.stat(f).st_mtime_ns == t)
with open(f, 'wb') as fh: fh.write(b'BM rotto')
ok('un file rovinato resta com\'e\'', core.grezza_png(f) is False and os.path.getsize(f) == 8); ok('un file sparito non si ricrea', core.grezza_png(f + 'no') is False and not os.path.exists(f + 'no'))

print('quello scelto e\' staccato, se ne usa un altro')
LIM = {'ok': True, 'scanner': V600['nome'], 'source': V600['nome'], 'ottica': 6400, 'pellicola': {'foto_35': 6400}, 'riflessione': {'foto_35': 6400}}
def vede(nome): core.scanner_seen(nome); server.on_health('pronto', nome)               # il controllo dello scanner
for lim in (LIM, None):
    t = ' (limiti della pellicola misurati)' if lim else ' (mai misurati)'
    driver(**V600); H.state['film_limits'] = lim; anteprima(); scegli(2400); ok('V600: 6400, scelti 2400' + t, (H.print_max(), H.state['dpi']) == (6400, 2400), (H.print_max(), H.state['dpi']))
    collega(**SAMSUNG); vede(SAMSUNG['nome']); s = H.settings(); ok('staccato, risponde il Samsung: i 6400 non si mostrano piu\'', not s['res_known'] and s['print_max'] == 1200, (s['print_max'], s['res_kind']))
    im, d, r, c = scansiona(2400); s = H.settings(); ok('dopo l\'anteprima: i limiti del Samsung', s['print_steps'] == SAMSUNG['elenco'] and (s['print_max'], s['dpi'], s['film_max'], d) == (600, 600, 600, 600) and H.print_budget() is None, (s['print_steps'], s['dpi'], d))
    collega(**V600); vede(V600['nome']); s = H.settings(); ok('torna il V600: subito i suoi limiti e il numero scelto', (s['print_max'], s['dpi'], s['film_max']) == (6400, 2400, 6400), (s['print_max'], s['dpi'], s['film_max']))
    ok('e la finestra li riceve', any(k == 'settings' and v['settings']['print_max'] == 6400 for k, v in UI))

print('gli altri driver')
class Cap:
    """sorgente TWAIN a 32 bit; il massimo dell'intervallo dipende dalla zona, come sul V600"""
    def __init__(s, res, nat): s.res, s.nat, s.x = res, nat, 100
    def get_capability(s, c): return 7, s.res
    def get_capability_current(s, c):
        if c in ('NX', 'NY'):
            if not s.nat: raise ValueError
            return 7, s.nat
        return 7, s.x
    def set_capability(s, c, t, v):
        if c == 'X': s.x = v
    def set_image_layout(s, a): s.a = a
    def acquire_natively(s, after, before, **k):
        w, h = (int(round((s.a[i + 2] - s.a[i]) * s.x)) for i in (0, 1)); before({'XResolution': s.x}); after(types.SimpleNamespace(save=lambda f: cv2.imwrite(f, np.full((h, w, 3), 90, np.uint8))), False)
T = types.SimpleNamespace(ICAP_XRESOLUTION='X', ICAP_YRESOLUTION='Y', ICAP_XNATIVERESOLUTION='NX', ICAP_YNATIVERESOLUTION='NY', ICAP_UNITS='U', ICAP_PIXELTYPE='P', TWTY_UINT16=4, TWTY_FIX32=7,
                          TWUN_INCHES=0, TWPT_RGB=2, TWPT_GRAY=1, exceptions=types.SimpleNamespace(CancelAll=type('CancelAll', (Exception,), {})))
def twain(res, nat, dpi):
    s = object.__new__(scanners.TwainScanner); s.twain, s.src, s.log, s.bed, s.name, s.id = T, Cap(res, nat), REG.append, (8.5, 11.7), 'T', 'T'; f = os.path.join(TMP, 't.png'); i = s.scan(dpi, 1, 1, 1, 1, f); return i, cv2.imread(f).shape[1]
i, w = twain((0, 0, [75, 150, 300, 600, 1200, 4800]), 600, 4800); ok('TWAIN, elenco fino a 4800 e nativa 600', (i['dpi'], i['resolutions'], i['ottica'], w) == (600, [75, 150, 300, 600], 600, 600), (i['dpi'], i['resolutions']))
i, w = twain({'MinValue': 50, 'MaxValue': 9600}, 1200, 9600); ok('TWAIN, intervallo fino a 9600 e nativa 1200', (i['dpi'], i['res_max'], w) == (1200, 1200, 1200), (i['dpi'], i['res_max']))
i, w = twain((0, 0, [100, 300]), None, 600); ok('TWAIN senza nativa: vale l\'elenco', i['dpi'] == 300 and 'ottica' not in i, i['dpi'])
class R: minimum, maximum, step = 50, 4800, 1
def t64(res, ott, dpi, cont=False):
    s = object.__new__(scanners.Twain64Scanner); s.src = types.SimpleNamespace(resolutions=R if cont else res, optical_dpi=ott, resolution_list=lambda: res); return s._limiti(), s._snap(dpi)
ok('TWAIN 64 / WSD / IPP: gli scatti sopra l\'ottica spariscono', t64((75, 300, 600, 2400), 600, 2400) == (([75, 300, 600], 600), 600), t64((75, 300, 600, 2400), 600, 2400))
ok('TWAIN 64, intervallo', t64((50, 4800), 1200, 4800, True) == (([50, 1200], 1200), 1200)); ok('TWAIN 64: mai sotto il chiesto', t64((75, 150, 600), 600, 100)[1] == 150)
import escl, io
XML = '<scan:ScannerCapabilities xmlns:scan="%s" xmlns:pwg="%s"><scan:Platen><scan:PlatenInputCaps>%%s<scan:DiscreteResolutions>%%s</scan:DiscreteResolutions></scan:PlatenInputCaps></scan:Platen></scan:ScannerCapabilities>' % (escl.NS['scan'], escl.NS['pwg'])
def rete(ott, res):
    escl._req = lambda *a, **k: io.BytesIO((XML % (''.join(f'<scan:MaxOptical{a}Resolution>{v}</scan:MaxOptical{a}Resolution>' for a, v in zip('XY', ott)), ''.join(f'<scan:DiscreteResolution><scan:XResolution>{r}</scan:XResolution><scan:YResolution>{r}</scan:YResolution></scan:DiscreteResolution>' for r in res))).encode())
    p = escl.capabilities('http://x/eSCL')['sources']['Platen']; return p['resolutions'], p['ottica']
ok('eSCL, ottica 600 x 1200 ed elenco fino a 2400', rete((600, 1200), (100, 300, 600, 1200, 2400)) == ([100, 300, 600], 600)); ok('eSCL senza ottica: vale l\'elenco', rete((), (100, 300, 600)) == ([100, 300, 600], None))

print('la cartella (FOLDER)')
core.CFG['backend'] = 'cartella'; ok('la riga dice che i dpi sono del file', H.res_kind() == 'file')
def cartella(dpi):
    f = os.path.join(core.DIR_ARRIVO, f'v{N[0]}_{dpi}.png'); os.makedirs(core.DIR_ARRIVO, exist_ok=True); Image.fromarray(np.full((2340, 1700, 3), 240, np.uint8)).save(f, **({'dpi': (dpi, dpi)} if dpi else {}))
    W.do_import(path=f); ev = eventi(); pv = next(kw for k, kw in ev if k == 'preview'); gu = next(kw['info'] for k, kw in ev if k == 'scanner_info')
    N[0] += 1; b = {'idx': 0, 'on': True, 'bbox': (1, 1, 2, 1.5), 'rect': ((200, 175), (200, 150), 0.0)}
    W.do_scan([b], 600, 'fronte', False, [f'CS_{N[0]:04d}'], source=f, src_dpi=pv['src_dpi'], contrast=False); d = next(kw for k, kw in eventi() if k == 'done_one'); return Image.open(d['path']).info['dpi'][0], gu['guessed'], d['note']
d, gu, n = cartella(240); ok('i dpi sono quelli del file, non quelli della guida', round(d) == 240 and not gu and 'estimated' not in n, (round(d), n))
d, gu, n = cartella(0); ok('un file senza dpi: stimati, e la scheda lo dice', gu and 'dpi estimated' in n, (round(d), n))

print('TUTTO BENE' if not KO else 'NON VA: ' + '; '.join(KO)); os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True); sys.stdout.flush(); os._exit(1 if KO else 0)
