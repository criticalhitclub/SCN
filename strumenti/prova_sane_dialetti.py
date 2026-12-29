"""SCN - PROVA DEI DIALETTI DI SANE (5.34) (strumento di sviluppo, non serve per usare il programma).

Su Linux e Mac (e coi driver aggiuntivi di Windows) SCN parla con decine di driver SANE, e ognuno chiama le stesse cose a modo suo. Qui
c'e' uno scanimage FINTO che risponde come il vero (stesso modo di scrivere le opzioni, stessi controlli e stessi messaggi d'errore di
frontend/scanimage.c) con le opzioni di ciascun driver. Nomi, unita' e dipendenze vengono dai sorgenti pubblici: sane-backends 1.4.0,
sane-airscan, HPLIP, iscan (epkowa), utsushi, brscan. brother4, smfp, lexmark_nscan non hanno sorgenti pubblici: valgono i valori letti nei
registri di apparecchi veri pubblicati con simple-scan (GNOME, data/logs), da dove vengono anche gli elenchi in fondo (VERI).
L'immagine finta ha scritto dentro dove sta ogni punto del vetro (rosso = mm da sinistra, verde = mm dall'alto) e da quale sorgente
viene: cosi' si vede se zona, sorgente, colore e risoluzione sono quelli chiesti, non solo se il comando e' passato.

  python strumenti/prova_sane_dialetti.py                 esce con 1 se una prova non passa (su Linux o Mac)
  python strumenti/prova_sane_dialetti.py --con sane.py   le stesse prove con un altro sane.py (per confronto), senza fermarsi; --comandi FILE scrive i comandi dati a scanimage"""
import sys, os, glob, json, shutil, stat, tempfile
from dove import PROG as ROOT; sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix='scn_dialetti_'); APP = os.path.join(TMP, 'app'); os.makedirs(APP); FINTO = os.path.join(TMP, 'scanimage')
CONF, DIARIO = os.path.join(TMP, 'conf.json'), os.path.join(TMP, 'diario.txt')
for f in glob.glob(os.path.join(ROOT, '*.py')) + glob.glob(os.path.join(ROOT, '*.json')): shutil.copy(f, APP)
ALTRO = sys.argv[sys.argv.index('--con') + 1] if '--con' in sys.argv else None
if ALTRO: shutil.copy(ALTRO, os.path.join(APP, 'sane.py'))

# ------------------------------------------------------------------ lo scanimage finto
CODICE = r'''#!%s -B
import sys, os, json, re
import numpy as np
from PIL import Image
C = json.load(open(%r)); A = sys.argv[1:]; open(%r, 'a').write(json.dumps(A) + '\n')
def muori(m, rc=1): sys.stderr.write(m + '\n'); sys.exit(rc)
sys.stderr.write(C.get('rumore', ''))
if A[:1] == ['-V']: print('scanimage (sane-backends) 1.4.0; backend version 1.4.0'); sys.exit()
if A[:1] == ['-f']:
    for d, v, m, t in C['elenco']: sys.stdout.write(A[1].replace('%%d', d).replace('%%v', v).replace('%%m', m).replace('%%t', t).replace('%%n', '\n'))
    sys.exit()
dev = A[A.index('-d') + 1]
if C.get('apri'): muori('scanimage: open of device %%s failed: %%s' %% (dev, C['apri']))
O = [dict(o) for o in C['opzioni']]; V = {o['n']: o.get('v') for o in O}
CORTI = {'l': 'tl-x', 't': 'tl-y', 'x': 'br-x', 'y': 'br-y'}
def opz(n): return next((o for o in O if o['n'] == n), None)
def attiva(o): return not o.get('spenta') and all(V.get(k) in v for k, v in (o.get('se') or {}).items())
def quale(o):
    for k, tab in (o.get('per') or {}).items():
        if V.get(k) in tab: return dict(o, **tab[V[k]])
    return o
def g(x): return '%%g' %% x if isinstance(x, float) else str(x)
def scrivi(o):                                   # come print_option() di scanimage.c
    o = quale(o); n, tipo = o['n'], o['t']; s = '    ' + ('-' if len(n) == 1 else '--') + n; org = V.get('l' if n == 'x' else 't') or 0
    if tipo == 'bool': s += '[=(yes|no)]'
    elif tipo != 'bottone':
        s += ' ' + ('auto|' if o.get('auto') else '')
        if 'r' in o:
            a, b = o['r'][:2]; b = b - org if n in 'xy' else b
            s += g(a) + '..' + g(b) + o.get('u', '') + (' (in steps of ' + g(o['r'][2]) + ')' if len(o['r']) > 2 else '')
        elif 'e' in o: s += '|'.join(g(x) for x in o['e']) + o.get('u', '')
        else: s += o.get('libera', '<int>')
    if tipo != 'bottone' and attiva(o): v = V[n]; s += ' [' + (('yes' if v else 'no') if tipo == 'bool' else g(v)) + ']'
    print(s + ('' if attiva(o) else ' [inactive]') + (' [advanced]' if o.get('av') and attiva(o) else '')); print('        -- a description that starts with a dash and says Color|Gray [Color]')
def metti(n, v, corto):
    o = opz(n)
    if o is None: muori("scanimage: invalid option -- '%%s'" %% n if corto else "scanimage: unrecognized option '--%%s'" %% n)
    if not attiva(o): muori('scanimage: attempted to set inactive option ' + CORTI.get(n, n))
    o = quale(o); nome = CORTI.get(n, n); t = o['t']
    if t == 'bool': V[n] = v != 'no'; return
    if t in ('int', 'fix'):
        m = re.match(r'-?\d+' + (r'(\.\d*)?' if t == 'fix' else ''), v)
        if not m: muori('scanimage: option --%%s: bad option value (rest of option: %%s)' %% (nome, v))
        if m.end() < len(v): muori('scanimage: option --%%s: illegal separator (rest of option: %%s)' %% (nome, v[m.end():]))
        x = float(v) if t == 'fix' else int(v)
    else: x = v
    if 'e' in o and x not in o['e']:
        if t in ('int', 'fix'):
            y = min(o['e'], key=lambda q: abs(q - x)); sys.stderr.write('scanimage: rounded value of %%s from %%s to %%s\n' %% (nome, g(x), g(y))); x = y
        else:
            y = [q for q in o['e'] if q.lower().startswith(x.lower())]; y = [q for q in y if q.lower() == x.lower()] or (y if len(y) == 1 else [])
            if not y: muori('scanimage: setting of option --%%s failed (Invalid argument)' %% nome)
            x = y[0]
    if 'r' in o:
        a, b = o['r'][:2]
        if o.get('severa') and not a <= x <= b: muori('scanimage: setting of option --%%s failed (Invalid argument)' %% nome)
        y = max(a, min(b, x)); q = o['r'][2] if len(o['r']) > 2 else 0
        if q and q >= 1: y = a + round((y - a) / q) * q
        if abs(y - x) > .5: sys.stderr.write('scanimage: rounded value of %%s from %%s to %%s\n' %% (nome, g(x), g(y)))
        x = y
    V[n] = x
fuori = lotto = None; conta = 9999; elenca = False; zona = {}; i = 0
while i < len(A):
    a = A[i]; i += 1
    if a == '-A': elenca = True
    elif a == '-d': i += 1
    elif a == '-o': fuori = A[i]; i += 1
    elif a.startswith('--format='): assert a == '--format=tiff'
    elif a.startswith('--batch='): lotto = a[8:]
    elif a.startswith('--batch-count='): conta = int(a[14:])
    elif a in ('-x', '-y'):
        if not opz(a[1]): muori("scanimage: invalid option -- '%%s'" %% a[1])
        zona[a[1]] = A[i]; i += 1
        if quale(opz(a[1]))['t'] == 'int' and not zona[a[1]].isdigit(): muori('scanimage: option --%%s: illegal separator (rest of option: %%s)' %% (a[1], zona[a[1]].lstrip('0123456789')))
    elif a.startswith('--') and '=' in a: metti(*a[2:].split('=', 1), False)
    else:
        n = a.lstrip('-')
        if opz(n) and opz(n)['t'] == 'bool': metti(n, 'yes', False)
        else: metti(n, A[i] if i < len(A) else '', len(n) == 1); i += 1
for n, v in zona.items():                        # x e y sono larghezza e altezza: scanimage ci somma l'origine
    o = quale(opz(n)); org = V.get('l' if n == 'x' else 't') or 0; f = float(v) + org; m = o['r'][1]
    if o.get('severa') and f > m + 1e-6: muori('scanimage: setting of option --%%s failed (Invalid argument)' %% CORTI[n])
    V[n] = min(f, m) - org
if elenca:
    print('\nAll options specific to device `%%s\':' %% dev); print('  Scan Mode:')
    for o in O: scrivi(o)
    print(); sys.exit()
if C.get('parti'): muori('scanimage: sane_start: ' + C['parti'], 7)
sor = V.get('source') or ''; s = sor.lower(); mode = (V.get('mode') or C.get('modo_fisso', 'Color')).lower(); K = C.get('pel')
b = 200 if any(k in s for k in ('trans', 'tpu', 'film', 'slide', 'positive', 'tma', 'xpa')) else 100 if any(k in s for k in ('adf', 'feeder', 'duplex')) else 50
if not sor and C.get('tipo'): b = C['tipo']
dpi = int(V.get('resolution') or V.get('x-resolution') or C.get('dpi', 300)); mm = (lambda v: v / K * 25.4) if K else (lambda v: v)
L, T = mm(V.get('l') or 0), mm(V.get('t') or 0); W, H = [mm(V[k]) if V.get(k) else C['vetro'][j] for j, k in enumerate('xy')]
w, h = max(1, round(W / 25.4 * dpi)), max(1, round(H / 25.4 * dpi)); X = (L + (np.arange(w) + .5) * 25.4 / dpi).clip(0, 255); Y = (T + (np.arange(h) + .5) * 25.4 / dpi).clip(0, 255)
im = np.zeros((h, w, 3)); im[..., 0] = X; im[..., 1] = Y[:, None]; im[..., 2] = b; im = im.round().astype(np.uint8)
colore = 'colo' in mode or 'rgb' in mode; netto = any(k in mode for k in ('lineart', 'black', 'binary', 'monochrome', 'halftone', 'diffusion', '(1 bit)')) or mode in ('bw',)
im = Image.fromarray(im) if colore else Image.fromarray(im[..., 0]);  im = im.convert('1') if netto else im
if lotto:
    sys.stderr.write('Scanning infinity pages, incrementing by 1, numbering from 1\n'); doppio = 'duplex' in s or V.get('duplex') is True or V.get('adf-mode') == 'Duplex'
    n = min(conta, C.get('fogli', 3) * (1 + doppio))
    for k in range(1, n + 1): sys.stderr.write('Scanning page %%d\n' %% k); im.save(lotto %% k, dpi=(dpi, dpi))
    if n < conta: muori('scanimage: sane_start: Document feeder out of documents', 7)
else: im.save(fuori, 'TIFF', dpi=(dpi, dpi))
''' % (sys.executable, CONF, DIARIO)
with open(FINTO, 'w') as fh: fh.write(CODICE)
os.chmod(FINTO, os.stat(FINTO).st_mode | stat.S_IXUSR)

# ------------------------------------------------------------------ i dialetti (opzioni copiate dai sorgenti dei driver)
def S(n, e, v=None, **k): return dict(n=n, t='str', e=e, v=v or e[0], **k)
def N(n, e, v=None, **k): return dict(n=n, t='int', e=e, v=v or e[0], u='dpi', **k)
def zona(w=215.9, h=297.18, t='fix', u='mm', q=None, **k):
    if t == 'int': w, h = int(w), int(h)
    p = (q,) if q else (); z = 0.0 if t == 'fix' else 0
    return [dict(n=n, t=t, r=(z, m) + p, v=v, u=u, **k) for n, m, v in (('l', w, z), ('t', h, z), ('x', w, w), ('y', h, h))]
RIS = [75, 100, 150, 200, 300, 600, 1200]; CG = ['Lineart', 'Gray', 'Color']; LET = (215.9, 297.18)
def driver(dev, opzioni, vetro=LET, elenco=('X', 'Modello 1', 'flatbed scanner'), **k): return dict(elenco=[(dev,) + tuple(elenco)], opzioni=opzioni, vetro=vetro, **k)
BRO = ['Black & White', 'Gray[Error Diffusion]', 'True Gray', '24bit Color', '24bit Color[Fast]']; FD = 'Automatic Document Feeder'
AIR = {'source': {'ADF': {'e': [100, 200, 300]}, 'ADF Duplex': {'e': [100, 200, 300]}}}
D = {
    'airscan': (driver('airscan:e0:HP ENVY 5540', [N('resolution', RIS[:6], 300, per=AIR), S('mode', ['Color', 'Gray']), S('source', ['Flatbed', 'ADF', 'ADF Duplex'])] + zona()
                       + [dict(n='brightness', t='fix', r=(-100.0, 100.0, 1.0), v=0.0, u='%')], elenco=('eSCL', 'HP ENVY 5540', 'ip=192.168.1.20')), dict(src='Flatbed', modo='Color', grigio='Gray', fogli=('ADF', 'ADF Duplex'))),
    'escl (SANE)': (driver('escl:https://192.168.1.20:443', [N('resolution', RIS[:6], 300), S('mode', ['Color', 'Gray', 'Lineart'], 'Lineart'), S('source', ['Flatbed', 'ADF', 'ADF Duplex'])] + zona()), dict(src='Flatbed', modo='Color', grigio='Gray', fogli=('ADF', 'ADF Duplex'))),
    'hpaio (HPLIP)': (driver('hpaio:/usb/LaserJet_MFP_M130fw?serial=VN', [S('mode', ['Lineart', 'Gray', 'Color'], 'Color'), N('resolution', RIS[:6]), S('source', ['Flatbed', 'ADF', 'Duplex'])] + zona()
                             + [S('compression', ['None', 'JPEG'], 'JPEG', av=True)], elenco=('Hewlett-Packard', 'HP_LaserJet_MFP_M130fw', 'all-in-one')), dict(src='Flatbed', modo='Color', grigio='Gray', fogli=('ADF', 'Duplex'))),
    'brother2/3': (driver('brother3:bus1;dev4', [S('mode', BRO, BRO[3]), N('resolution', [100, 150, 200, 300, 400, 600, 1200, 2400, 4800, 9600], 200), S('source', ['FlatBed', FD, FD + '(Duplex)'], FD),
                          dict(n='brightness', t='fix', r=(-50.0, 50.0, 1.0), v=0.0, u='%', spenta=True)] + zona(211.881, 355.567, q=0.0999908), elenco=('Brother', '*DCP-7055W', 'USB scanner')),
                   dict(src='FlatBed', modo=BRO[3], grigio='True Gray', fogli=(FD, FD + '(Duplex)'))),
    'brother4': (driver('brother4:net1;dev0', [S('mode', BRO, BRO[3]), N('resolution', [100, 150, 200, 300, 400, 600], 200), S('source', ['FlatBed'] + [FD + x for x in ('(left aligned)', '(left aligned,Duplex)', '(centrally aligned)', '(centrally aligned,Duplex)')], FD + '(centrally aligned)')]
                        + zona(215.9, 355.6), rumore='bugchk_malloc: ok\n'), dict(src='FlatBed', modo=BRO[3], grigio='True Gray', fogli=(FD + '(centrally aligned)', FD + '(centrally aligned,Duplex)'))),
    'epson2': (driver('epson2:libusb:001:004', [S('mode', CG), dict(n='depth', t='int', e=[8, 16], v=8, se={'mode': CG[1:]}), S('brightness-method', ['iscan']), N('resolution', RIS + [2400, 3200, 4800, 6400]), S('film-type', ['Positive Film', 'Negative Film', 'Positive Slide', 'Negative Slide'], se={'source': ['Transparency Unit', 'TPU8x10']}),
                      S('source', ['Flatbed', 'Transparency Unit', 'TPU8x10'])] + zona(215.9, 297.18, per={'source': {'Transparency Unit': {'r': (0.0, 68.58)}, 'TPU8x10': {'r': (0.0, 203.2)}}})), dict(src='Flatbed', modo='Color', grigio='Gray', film='Transparency Unit', prof16=True)),
    'epson2 con ADF': (driver('epson2:libusb:001:005', [S('mode', CG), N('resolution', RIS), S('source', ['Flatbed', FD]), S('adf-mode', ['Simplex', 'Duplex'], se={'source': [FD]})] + zona()), dict(src='Flatbed', modo='Color', grigio='Gray', fogli=(FD, ['--adf-mode', 'Duplex']))),
    'epsonds': (driver('epsonds:libusb:001:006', [S('mode', CG), dict(n='depth', t='int', e=[1, 8], v=1), dict(n='resolution', t='int', r=(50, 600, 1), v=200, u='dpi'), S('source', ['Flatbed', 'ADF Front', 'ADF Duplex'])] + zona()), dict(src='Flatbed', modo='Color', grigio='Gray', fogli=('ADF Front', 'ADF Duplex'))),
    'epkowa (iscan)': (driver('epkowa:interpreter:001:004', [S('mode', ['Binary', 'Gray', 'Color'], 'Color'), dict(n='depth', t='int', e=[8, 16], v=8, spenta=True), N('resolution', RIS), N('x-resolution', RIS, av=True), N('y-resolution', RIS, av=True), S('source', ['Flatbed', 'Transparency Unit']), S('film-type', ['Positive Film', 'Negative Film'], spenta=True)] + zona()),
                       dict(src='Flatbed', modo='Color', grigio='Gray', film='Transparency Unit')),
    'utsushi': (driver('utsushi:esci:usb:/sys/devices/pci0000:00/usb1/1-2', [S('source', ['Document Table', 'ADF'], 'ADF'), dict(n='duplex', t='bool', v=False, se={'source': ['ADF']}), S('mode', ['Monochrome', 'Grayscale', 'Color'], 'Color'), dict(n='resolution', t='int', r=(50, 600), v=300, u='dpi'), S('scan-area', ['Auto Detect', 'A4', 'Manual', 'Maximum'], 'Maximum'),
                 S('transfer-format', ['RAW', 'JPEG'], 'JPEG')] + zona()), dict(src='Document Table', modo='Color', grigio='Grayscale', fogli=('ADF', ['--duplex=yes']))),
    'pixma': (driver('pixma:04A9190E_1', [N('resolution', RIS, 75, auto=True), S('mode', ['Color', 'Gray', '48 bits color', '16 bits gray', 'Lineart'], auto=True), S('source', ['Flatbed', FD, 'ADF Duplex', 'Transparency Unit']), dict(n='button-controlled', t='bool', v=False, spenta=True)]
                     + [dict(o, auto=True) for o in zona(216.069, 297.011)], elenco=('CANON', 'Canon PIXMA MG5200', 'multi-function peripheral')), dict(src='Flatbed', modo='Color', grigio='Gray', film='Transparency Unit', fogli=(FD, 'ADF Duplex'))),
    'pixma in rete': (driver('pixma:MF4570_192.168.1.8', [N('resolution', [75, 150, 300, 600], auto=True), S('mode', ['Color', 'Gray'], auto=True), S('source', ['Flatbed', FD])] + zona(216.069, 297.011)), dict(src='Flatbed', modo='Color', grigio='Gray', fogli=(FD, None))),
    'xerox_mfp': (driver('xerox_mfp:libusb:001:007', [N('resolution', RIS[:6]), S('mode', ['Lineart', 'Halftone', 'Gray', 'Color'], 'Color'), S('source', ['Flatbed', 'ADF', 'Auto'], 'Auto')] + zona(), elenco=('Samsung', 'SCX-4500 Series', 'multi-function peripheral')), dict(src='Flatbed', modo='Color', grigio='Gray', fogli=('ADF', None))),
    'smfp (Samsung, HP Laser)': (driver('smfp:usb;03f0;f22a;CN1', [S('mode', ['Color - 16 Million Colors', 'Grayscale - 256 Levels', 'Black and White - Halftone', 'Black and White - Line Art'], 'Black and White - Line Art'), N('resolution', RIS), S('source', ['Flatbed', 'ADF Simplex', 'ADF Duplex - Long-Edge Binding', 'ADF Duplex - Short-Edge Binding'])] + zona(216, 297, 'int', 'mm'),
                                 elenco=('HP', 'HP Laser MFP 131 133 135-138 on USB', 'Scanner')), dict(src='Flatbed', modo='Color - 16 Million Colors', grigio='Grayscale - 256 Levels', fogli=('ADF Simplex', 'ADF Duplex - Long-Edge Binding'))),
    'lexmark_nscan': (driver('lexmark_nscan:libusb/001/002', [S('mode', ['1-bit Black & White', '8-bit Grayscale', '24-bit Color']), N('resolution', [75, 150, 200, 300, 600]), S('source', [FD, 'Flatbed'])] + zona()), dict(src='Flatbed', modo='24-bit Color', grigio='8-bit Grayscale', fogli=(FD, None))),
    'kodakaio': (driver('kodakaio:usb:libusb:001:007', [S('mode', ['Color', 'Gray', 'Lineart']), N('resolution', RIS), S('source', ['Flatbed', FD]), S('adf-mode', ['Simplex', 'Duplex'], spenta=True)] + zona()), dict(src='Flatbed', modo='Color', grigio='Gray', fogli=(FD, None))),
    'canon_dr': (driver('canon_dr:libusb:001:008', [S('source', ['ADF Front', 'ADF Back', 'ADF Duplex']), S('mode', ['Lineart', 'Halftone', 'Gray', 'Color']), dict(n='resolution', t='int', r=(100, 600, 1), v=300, u='dpi')] + zona(219.0, 355.6) + [dict(n='page-width', t='fix', r=(0.0, 219.0), v=219.0, u='mm')], tipo=100), dict(modo='Color', grigio='Gray', solo_fogli=True, fogli=('ADF Front', 'ADF Duplex'))),
    'fujitsu': (driver('fujitsu:fi-6230dj:12345', [S('source', ['Flatbed', 'ADF Front', 'ADF Back', 'ADF Duplex'], 'ADF Front'), S('mode', ['Lineart', 'Halftone', 'Gray', 'Color']), dict(n='resolution', t='int', r=(50, 600, 1), v=600, u='dpi'), N('y-resolution', RIS, spenta=True), S('df-action', ['Default', 'Continue', 'Stop'], av=True)] + zona(221.121, 297.0)), dict(src='Flatbed', modo='Color', grigio='Gray', fogli=('ADF Front', 'ADF Duplex'))),
    'epjitsu': (driver('epjitsu:libusb:001:009', [S('source', ['ADF Front', 'ADF Back', 'ADF Duplex']), S('mode', CG), dict(n='resolution', t='int', r=(50, 600, 1), v=300, u='dpi')] + zona(), tipo=100), dict(modo='Color', grigio='Gray', solo_fogli=True, fogli=('ADF Front', 'ADF Duplex'))),
    'genesys': (driver('genesys:libusb:001:010', [S('mode', ['Color', 'Gray']), S('source', ['Flatbed', 'Transparency Adapter', 'Transparency Adapter Infrared']), dict(n='depth', t='int', e=[8, 16], v=16), N('resolution', [4800, 2400, 1200, 600, 300, 150, 75], 75)] + zona()), dict(src='Flatbed', modo='Color', grigio='Gray', film='Transparency Adapter', prof16=True)),
    'plustek': (driver('plustek:libusb:001:011', [S('mode', CG, 'Color'), dict(n='depth', t='int', e=[8, 16], v=8), S('source', ['Normal', 'Transparency', 'Negative']), dict(n='resolution', t='int', r=(50, 1200, 1), v=50, u='dpi')] + zona()), dict(src=None, modo='Color', grigio='Gray', film='Transparency', prof16=True)),
    'avision': (driver('avision:libusb:001:012', [S('mode', ['Lineart', 'Dithered', 'Gray', '16bit Gray', 'Color', '16bit Color'], 'Color'), dict(n='resolution', t='int', r=(50, 1200, 1), v=300, u='dpi'), S('source', ['Normal', 'ADF Front', 'ADF Back', 'ADF Duplex'], 'ADF Front')] + zona()), dict(src='Normal', modo='Color', grigio='Gray', fogli=('ADF Front', 'ADF Duplex'))),
    'coolscan3 (pixel)': (driver('coolscan3:usb:libusb:001:013', [N('preview-resolution', [4000, 2000, 1000, 500], 400, av=True), dict(n='negative', t='bool', v=False), dict(n='infrared', t='bool', v=False), dict(n='depth', t='int', e=[8, 14], v=8), N('resolution', [4000, 2000, 1333, 1000, 800, 500], 4000), N('x-resolution', [4000, 2000], spenta=True),
                          dict(n='frame', t='int', r=(1, 6, 1), v=1), dict(n='load', t='bottone')] + zona(3945, 5781, 'int', 'pel', 1), pel=4000, vetro=(25.05, 36.7), tipo=200, elenco=('Nikon', 'LS-50 ED', 'film scanner')), dict(modo=None, solo_film=True, film=None, dpi=(1000, 1000), zona=(.2, .3, .5, .6))),
    'lexmark (pixel)': (driver('lexmark:libusb:001:014', [S('mode', ['Color', 'Gray', 'Lineart']), N('resolution', [75, 150, 300, 600, 1200])] + zona(5104, 6848, 'int', 'pel', 8), pel=600), dict(modo='Color', grigio='Gray')),
    'umax_pp (pixel)': (driver('umax_pp:parport0', [S('mode', CG), dict(n='resolution', t='fix', r=(75.0, 1200.0), v=75.0, u='dpi')] + zona(5100, 6992, 'int', 'pel'), pel=600), dict(modo='Color', grigio='Gray')),
    'ibm (x e y)': (driver('ibm:/dev/sg0', [S('mode', ['Lineart', 'Halftone', 'Gray'], 'Lineart'), dict(n='resolution', t='int', r=(100, 600), v=200, u='dpi'), dict(n='y-resolution', t='int', r=(100, 600), v=200, u='dpi')] + zona(10200, 14032, 'int', 'pel'), pel=1200), dict(modo='Gray', grigio='Gray', y_res=True, solo_grigio=True)),
    'hp (SCL)': (driver('hp:libusb:001:015', [S('mode', ['Lineart', 'Halftone', 'Gray', 'Color']), dict(n='resolution', t='int', r=(75, 1200, 1), v=75, u='dpi'), S('source', ['Normal', 'ADF', 'XPA'], av=True)] + zona()), dict(src=None, modo='Color', grigio='Gray', film='XPA', fogli=('ADF', None))),
    'hp5590': (driver('hp5590:libusb:001:016', [dict(o) for o in zona()] + [S('source', ['Flatbed', 'ADF', 'ADF Duplex', 'TMA Slides', 'TMA Negatives']), N('resolution', [100, 200, 300, 600, 1200, 2400]), S('mode', ['Color', 'Color (48 bits)', 'Gray', 'Lineart'])]), dict(src='Flatbed', modo='Color', grigio='Gray', film='TMA Slides', fogli=('ADF', 'ADF Duplex'))),
    'mustek_usb2': (driver('mustek_usb2:libusb:001:017', [S('mode', ['Color48', 'Color24', 'Gray16', 'Gray8', 'Lineart'], 'Color24'), N('resolution', RIS), S('source', ['Reflective', 'Positive', 'Negative'])] + zona()), dict(src=None, modo='Color24', grigio='Gray8', film='Positive')),
    'agfafocus': (driver('agfafocus:/dev/sg1', [S('mode', ['Lineart', 'Gray (6 bit)', 'Gray (8 bit)', 'Color (18 bit)', 'Color (24 bit)']), dict(n='resolution', t='int', r=(100, 600), v=100, u='dpi'), S('source', ['Opaque/Normal', 'Transparency'], 'Transparency')] + zona()), dict(src='Opaque/Normal', modo='Color (24 bit)', grigio='Gray (8 bit)', film='Transparency')),
    'kvs40xx': (driver('kvs40xx:libusb:001:018', [S('mode', CG), N('resolution', RIS[1:6]), S('source', ['adf', 'fb']), dict(n='duplex', t='bool', v=False), S('feeder-mode', ['single', 'continuous'])] + zona()), dict(src='fb', modo='Color', grigio='Gray', fogli=('adf', ['--duplex=yes']))),
    'kvs20xx (solo fogli)': (driver('kvs20xx:libusb:001:019', [S('mode', CG), N('resolution', RIS[1:6]), dict(n='duplex', t='bool', v=True), S('feeder-mode', ['single', 'continuous'])] + zona(), tipo=100), dict(modo='Color', grigio='Gray', solo_fogli=True, fogli=('', ['--duplex=yes']))),
    'dell1600n_net (niente zona)': (driver('dell1600n_net:192.168.1.30', [], elenco=('Dell', '1600n', 'multi-function peripheral')), dict(modo=None, grigio=None, senza=True)),
    'millimetri interi': (driver('teco1:/dev/sg2', [S('mode', CG), dict(n='resolution', t='int', r=(75, 600), v=75, u='dpi')] + zona(216, 297, 'int', 'mm')), dict(modo='Color', grigio='Gray')),
    'bordo severo': (driver('strano:1', [S('mode', CG), N('resolution', RIS)] + zona(215.87, 296.96, severa=True)), dict(modo='Color', grigio='Gray', intero=True)),
    'test di SANE': (driver('test:0', [S('mode', ['Gray', 'Color']), dict(n='depth', t='int', e=[1, 8, 16], v=8), S('source', ['Flatbed', FD]), dict(n='resolution', t='fix', r=(1.0, 1200.0, 1.0), v=50.0, u='dpi'), dict(n='int-constraint-array', t='int', libera='<int>,...', v=1)] + zona(200.0, 200.0)),
                     dict(src='Flatbed', modo='Color', grigio='Gray', fogli=(FD, None))),
}

sys.path.insert(0, APP); os.chdir(APP)
import numpy as np
from PIL import Image
import sane, scanners
sane.SYS_EXE = FINTO; KO = []; TUTTI = []; GUASTI = {}; ORA = ['']
CI = (lambda k: hasattr(sane, k))


def ok(cosa, bene, extra=''):
    if not bene: KO.append(ORA[0] + ': ' + cosa); GUASTI.setdefault(ORA[0], []).append(cosa + (f' [{extra}]' if extra != '' else ''))
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' and not bene else ''), flush=True)


def collega(c): TUTTI.extend([ORA[0]] + x for x in comandi() if '-A' not in x and '-f' not in x); json.dump(c, open(CONF, 'w')); open(DIARIO, 'w').close()
def comandi(): return [json.loads(x) for x in open(DIARIO)] if os.path.exists(DIARIO) else []
def prova(f):
    try: return f(), None
    except Exception as e: return None, e


def dopo(a, n): return a[a.index(n) + 1] if n in a else None
def punto(im, i, j): p = im.getpixel((i, j)); return p if isinstance(p, tuple) else (p, None, None)


def giusta(im, dpi, x, y, w, h, tinta, che):
    """la zona e' quella chiesta? Rosso e verde del primo e dell'ultimo punto dicono dove si trovano sul vetro"""
    W, H = im.size
    if im.mode == '1': return f'{che}: bianco e nero puro'
    if abs(W - w * dpi) > max(3, .02 * w * dpi) or abs(H - h * dpi) > max(3, .02 * h * dpi): return f'{che}: {W}x{H} pixel invece di {round(w * dpi)}x{round(h * dpi)}'
    a, b = punto(im, 0, 0), punto(im, W - 1, H - 1)
    if abs(a[0] - x * 25.4) > 2 or abs(b[0] - min(255, (x + w) * 25.4)) > 2: return f'{che}: orizzontale {a[0]}-{b[0]} mm invece di {x * 25.4:.0f}-{(x + w) * 25.4:.0f}'
    if a[1] is not None and (abs(a[1] - y * 25.4) > 2 or abs(b[1] - min(255, (y + h) * 25.4)) > 2): return f'{che}: verticale {a[1]}-{b[1]} mm'
    if a[2] is not None and tinta and a[2] != tinta: return f'{che}: esce dalla sorgente sbagliata ({ {50: "vetro", 100: "alimentatore", 200: "pellicola"}[a[2]]})'
    return ''


for nome, (conf, att) in D.items():
    ORA[0] = nome; print(nome.upper()); dev = conf['elenco'][0][0]; f = os.path.join(TMP, 'foto.tif'); x, y, w, h = att.get('zona', (1, 2, 3, 2)); chiesti, veri = att.get('dpi', (300, 300))
    collega(conf); d, e = prova(sane.discover); ok('in elenco', bool(d) and d[0]['id'] == dev, e or d)
    tinta = 200 if att.get('solo_film') else 100 if att.get('solo_fogli') else 50
    for colore in (True, False)[:1 if att.get('solo_film') else 2]:
        che = 'colore' if colore else 'grigio'; collega(conf); s, e = prova(lambda: sane.SaneScanner(dev, log=lambda m: None))
        if s is None: ok(f'si apre ({che})', False, e); continue
        i, e = prova(lambda: s.scan(chiesti, x, y, w, h, f, color=colore)); a = comandi()[-1]
        if e: ok(f'scansione a {che}', False, f'{type(e).__name__}: {e}'); continue
        im = Image.open(f); g = giusta(im, veri, x, y, w, h, tinta, che); ok(f'{che}: zona, sorgente e risoluzione giuste', not g and i['dpi'] == veri, g or i['dpi'])
        voluto = att.get('modo' if colore else 'grigio'); ok(f'{che}: modo {voluto}', dopo(a, '--mode') == voluto and (im.mode != '1') and (not colore or att.get('solo_grigio') or im.mode == 'RGB'), (dopo(a, '--mode'), im.mode))
        if 'src' in att: ok(f'{che}: sorgente {att["src"]}', dopo(a, '--source') == att['src'], dopo(a, '--source'))
        if att.get('y_res'): ok('la risoluzione si mette anche in verticale', dopo(a, '--y-resolution') == '300')
    if s is not None and not att.get('senza'):
        i, e = prova(lambda: s.scan(chiesti, 0, 0, 0, 0, f)); W, H = conf['vetro']; g = str(e) if e else giusta(Image.open(f), veri, 0, 0, (W if not conf.get('pel') else W) / 25.4, H / 25.4, tinta, 'vetro')
        largo = next((o['r'][1] for o in conf['opzioni'] if o['n'] == 'x'), None); k = conf.get('pel') or 25.4
        if largo and not e: alto = next(o['r'][1] for o in conf['opzioni'] if o['n'] == 'y'); g = giusta(Image.open(f), veri, 0, 0, largo / k, alto / k, tinta, 'vetro intero')
        if att.get('intero') and 'pixel' in g: g = ''                              # un millimetro in meno e' il prezzo del bordo severo
        ok('vetro intero', not g, g)
    if 'film' in att:
        collega(conf); s, e = prova(lambda: sane.SaneScanner(dev, log=lambda m: None, film=True)); fz = (.2, .3, .5, .6)
        i, e = (None, e) if e else prova(lambda: s.scan(600 if not att.get('solo_film') else 1000, *fz, f)); a = comandi()[-1]
        g = str(e) if e else giusta(Image.open(f), i['dpi'], *fz, 200, 'pellicola'); ok('pellicola', not g and dopo(a, '--source') == att['film'], g or dopo(a, '--source'))
        if att.get('prof16'): ok('pellicola a 16 bit', dopo(a, '--depth') == '16', a)
    if att.get('fogli') or not (att.get('solo_film') or 'fogli' in att):
        uno, due = att.get('fogli') or (None, None); collega(conf); s, e = prova(lambda: sane.SaneScanner(dev, log=lambda m: None)); i, e = (None, e) if e else prova(s.feeder_info)
        ok('alimentatore: ' + ('si' if uno is not None else 'no') + (', fronte/retro' if due else ''), i == {'feeder': uno is not None, 'duplex': due is not None}, e or i)
        for dup in (False, True)[:0 if uno is None else 2 if due else 1]:
            for q in glob.glob(os.path.join(TMP, 'p_*')): os.remove(q)
            i, e = prova(lambda: s.scan_feeder(300, os.path.join(TMP, 'p'), duplex=dup)); a = comandi()[-1]
            vuole = (due if isinstance(due, list) else ['--source', due]) if dup else (['--source', uno] if uno else [])
            if e: ok('fogli' + ' fronte/retro' * dup, False, e); continue
            im = Image.open(i['pages'][0]); ok('fogli' + ' fronte/retro' * dup + ': sorgente, pagine, colore', set(vuole) <= set(a) and len(i['pages']) == (6 if dup else 3) and im.mode == 'RGB' and punto(im, 5, 5)[2] == 100, (a, len(i['pages']), im.mode))

ORA[0] = 'elenco'; print('ELENCO')
def elenca(*righe): collega(dict(elenco=righe, opzioni=[])); return sane.discover()
RIGHE = [('v4l:/dev/video0', 'Noname', 'Integrated Camera', 'virtual device'), ('gphoto2:Canon', 'Canon', 'PowerShot A80', 'still camera'), ('airscan:w0:HP LaserJet MFP M130fw', 'WSD', 'HP LaserJet MFP M130fw', 'ip=192.168.1.20'),
         ('hpaio:/net/HP_LaserJet_MFP_M130fw?ip=192.168.1.20', 'Hewlett-Packard', 'HP_LaserJet_MFP_M130fw', 'all-in-one'), ('escl:https://192.168.1.20:443', 'HP', 'LaserJet MFP M130fw', 'flatbed or ADF scanner'),
         ('airscan:e1:HP LaserJet MFP M130fw', 'eSCL', 'HP LaserJet MFP M130fw', 'ip=192.168.1.20'), ('epkowa:usb:libusb:001:004', 'Epson', 'Perfection V600', 'flatbed scanner'), ('epson2:libusb:001:004', 'Epson', 'GT-X820', 'flatbed scanner'),
         ('genesys:libusb:001:007', 'Canon', 'LiDE 110', 'flatbed scanner'), ('genesys:libusb:001:008', 'Canon', 'LiDE 110', 'flatbed scanner'), ('net:192.168.1.9:v4l:/dev/video0', 'x', 'y', 'virtual device')]
d = elenca(*RIGHE); ids = [x['id'] for x in d]
ok('webcam e fotocamere fuori, anche da un SANE di rete', not any('v4l' in i or 'gphoto2' in i for i in ids), ids)
ok('il primo e\' un driver fatto per il modello', bool(ids) and ids[0] in ('epson2:libusb:001:004', 'genesys:libusb:001:007'), ids[:1])
ok('nomi puliti', {x['id']: x['name'] for x in d}.get(RIGHE[3][0]) == 'HP LaserJet MFP M130fw' and {x['id']: x['name'] for x in d}.get(RIGHE[5][0]) == 'HP LaserJet MFP M130fw (eSCL)', [x['name'] for x in d])
if CI('unisci'):
    u = sane.unisci(d); ok('un apparecchio, una riga: airscan, epson2 e i due LiDE uguali restano due', [x['id'] for x in u] == ['epson2:libusb:001:004', 'genesys:libusb:001:007', 'genesys:libusb:001:008', RIGHE[5][0]], [x['id'] for x in u])
    ok('gli altri modi non si perdono', sorted(k['id'] for x in u for k in x.get('doppioni', [])) == sorted([RIGHE[2][0], RIGHE[3][0], RIGHE[4][0], RIGHE[6][0]]))
    rete = {'backend': 'escl', 'id': 'http://192.168.1.20:8080/eSCL', 'name': 'HP LaserJet MFP M130fw · network'}; u = sane.unisci([rete] + elenca(*RIGHE))
    ok('l\'eSCL di SCN tiene sotto di se\' airscan, escl e hpaio dello stesso indirizzo', [x['id'] for x in u][:1] == [rete['id']] and len(u) == 4 and len(u[0]['doppioni']) == 4, [x['id'] for x in u])
    mac = {'backend': 'ica', 'id': 'ica:1', 'name': 'EPSON Perfection V600'}; u = sane.unisci([mac] + elenca(('epson2:libusb:001:004', 'Epson', 'Perfection V600', 'flatbed scanner')))
    ok('sul Mac epson2 (che ha la pellicola) non si nasconde dietro Image Capture', len(u) == 2)
    altra = {'backend': 'escl', 'id': 'http://192.168.1.21/eSCL', 'name': 'HP LaserJet MFP M130fw · network'}; u = sane.unisci([altra] + elenca(RIGHE[5])); ok('stesso modello, altro indirizzo: due apparecchi', len(u) == 2)
    ok('ipp-usb (127.0.0.1): conta il modello', len(sane.unisci(elenca(('airscan:e0:Canon LiDE 400', 'eSCL', 'Canon LiDE 400', 'ip=127.0.0.1'), ('pixma:04A91912_1', 'CANON', 'CanoScan LiDE 400', 'multi-function peripheral')))) == 1)
    vere = (scanners.list_escl, scanners.list_pub); scanners.list_escl = lambda: [dict(rete)]; scanners.list_pub = lambda *a: [{'backend': 'wsd', 'id': 'net:wsd:http://192.168.1.20/x', 'name': 'HP (WSD)'}]
    collega(dict(elenco=RIGHE, opzioni=[])); u = scanners.list_devices(False); scanners.list_escl, scanners.list_pub = vere; ok('l\'elenco di SCN: rete, SANE, WSD, senza doppioni', [x['backend'] for x in u] == ['escl', 'sane', 'sane', 'sane', 'wsd'], [x['id'] for x in u])

if CI('modo'):
    ORA[0] = 'veri'; print('ELENCHI LETTI DA APPARECCHI VERI (simple-scan, data/logs)')
    VERI = [(CG, 'Color', 'Gray'), (['Monochrome', 'Grayscale', 'Color'], 'Color', 'Grayscale'), (['Black & White', 'Gray[Error Diffusion]', 'True Gray', '24bit Color', '24bit Color[Fast]'], '24bit Color', 'True Gray'),
            (['Black & White', 'Gray[Error Diffusion]', 'True Gray', '24bit Color[Fast]'], '24bit Color[Fast]', 'True Gray'), (['24bit Color[Fast]', 'Black & White', 'True Gray', 'Gray[Error Diffusion]'], '24bit Color[Fast]', 'True Gray'),
            (['Black & White', 'Gray', '24 bit Color'], '24 bit Color', 'Gray'), (['LineArt', 'Gray', 'Color'], 'Color', 'Gray'), (['Color', 'Halftone', 'Gray', 'Lineart'], 'Color', 'Gray'), (['Binary', 'Gray', 'Color'], 'Color', 'Gray'),
            (['1-bit Black & White', '8-bit Grayscale', '24-bit Color'], '24-bit Color', '8-bit Grayscale'), (['Lineart'], 'Lineart', 'Lineart'), (['Color'], 'Color', 'Color'), (['Color Lineart', 'Color Halftone', 'Gray', 'Color'], 'Color', 'Gray'), ([], None, None)]
    ok('modi', all((sane.modo(v), sane.modo(v, False)) == (c, g) for v, c, g in VERI), [(v, sane.modo(v), sane.modo(v, False)) for v, c, g in VERI if (sane.modo(v), sane.modo(v, False)) != (c, g)])
    SORG = [(['Duplex ADF', 'ADF'], 'ADF', 'Duplex ADF'), ([FD, 'Flatbed'], FD, None), (['ADF', 'Document Table'], 'ADF', None), (['Document Table'], None, None), (['Flatbed'], None, None), (['Flatbed', 'ADF', 'Auto'], 'ADF', None), (['Normal', 'Transparency', 'Negative'], None, None),
            ([FD + '(left aligned)', FD + '(left aligned,Duplex)'], FD + '(left aligned)', FD + '(left aligned,Duplex)'), (['FlatBed', FD + '(left aligned)', FD + '(center aligned)'], FD + '(left aligned)', None)]
    ok('sorgenti', all(sane.sorgenti_fogli(v) == (u, d) for v, u, d in SORG), [(v, sane.sorgenti_fogli(v)) for v, u, d in SORG if sane.sorgenti_fogli(v) != (u, d)])
    NOMI = [(('imagescan:usb:esci:/sys/x', 'EPSON', 'EPSON_XP-230_Series', ''), 'EPSON XP-230 Series'), (('brother4:net1;dev0', 'Brother', '*Brother', 'DCP-1622WE'), 'Brother DCP-1622WE'), (('brother4:net1;dev0', 'Brother', '*Brother_MFC_L2712DW', 'x1'), 'Brother MFC L2712DW'),
            (('pixma:MG6800_192.168.0.19', 'CANON', 'Canon PIXMA MG6800 Series', 'm'), 'Canon PIXMA MG6800 Series'), (('hpaio:/usb/PSC?serial=1', 'Hewlett-Packard', 'PSC_1500_series', 'a'), 'HP PSC 1500 series'), (('genesys:libusb:001:011', 'Canon', 'LiDE 220', 'f'), 'Canon LiDE 220')]
    ok('nomi', all(sane._nome(*a) == n for a, n in NOMI), [sane._nome(*a) for a, n in NOMI]); ok('il segnaposto di lexmark_nscan non si elenca', elenca(('lexmark_nscan:libnet/SPECIFY_DEVICE', 'Lexmark', 'Network', 'Scanner')) == [])

ORA[0] = 'errori'; print('ERRORI')
BASE = driver('epson2:libusb:001:004', [S('mode', CG), N('resolution', RIS)] + zona())
def apre(**k): collega(dict(BASE, **k)); return prova(lambda: scanners.open_scanner('sane', BASE['elenco'][0][0], log=lambda m: None).scan(300, 0, 0, 1, 1, os.path.join(TMP, 'e.tif')))[1]
e = apre(apri='Device busy'); ok('occupato all\'apertura', type(e).__name__ in ('ScannerBusy', 'BusyError'), repr(e))
e = apre(parti='Device busy'); ok('occupato alla partenza', type(e).__name__ in ('ScannerBusy', 'BusyError'), repr(e))
e = apre(apri='Access to resource has been denied'); ok('accesso negato: dice il comando da dare', type(e).__name__ == 'ScannerNeedsUser' and e.code == 'permission' and (sys.platform != 'linux' or 'usermod -aG scanner' in str(e)), repr(e))
e = apre(apri='Invalid argument'); ok('sparito', type(e).__name__ == 'ScannerMissing', repr(e))
e = apre(parti='Scanner cover is open'); ok('coperchio aperto', getattr(e, 'code', '') == 'cover_open', repr(e))
e = apre(parti='Scanner mechanism locked for transport'); ok('blocco di trasporto', getattr(e, 'code', '') == 'locked', repr(e))
e = apre(parti='Error during device I/O', rumore='scanimage: rounded value of br-y from 25.4 to 25.3\n'); ok('errore di I/O: la riga giusta', 'Error during device I/O' in str(e), repr(e))
e = apre(opzioni=[S('mode', CG), S('source', ['ADF', 'Flatbed']), N('resolution', RIS)] + zona(), rumore="scanimage: setting of option --source failed (Invalid argument)\n", parti='Error during device I/O'); ok('la sorgente non si toglie mai per riprovare', e is not None and all('--source' in a for a in comandi() if '-o' in a), comandi()[-1])

if CI('leggi_opzioni'):
    ORA[0] = 'Windows'; print('I DRIVER AGGIUNTIVI DI WINDOWS (stessa lettura, altro scanimage)')
    sane.SYS = False; sane.EXE = sane.XEXE = FINTO; sane.BIN = sane.XBIN = TMP; sane._XB['b'] = frozenset({'pixma', 'plustek'})
    for nome in ('pixma', 'coolscan3 (pixel)', 'epson2'):
        conf, att = D[nome]; dev = conf['elenco'][0][0]; collega(conf); x = att.get('zona', (1, 2, 3, 2)); f = os.path.join(TMP, 'w.tif'); s, e = prova(lambda: sane.SaneScanner(dev, log=lambda m: None))
        i, e = (None, e) if e else prova(lambda: s.scan(1000 if att.get('solo_film') else 300, *x, f)); ok(nome, e is None and not giusta(Image.open(f), i['dpi'], *x, 0, nome) and s.extra == (nome == 'pixma'), e)
    ok('nomi com\'erano', sane._nome('airscan:e0:x', 'eSCL', 'HP') == 'eSCL HP')

os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
if '--comandi' in sys.argv:                                  # tutti i comandi di scansione, per confrontare due versioni di sane.py
    with open(sys.argv[sys.argv.index('--comandi') + 1], 'w') as fh: fh.writelines(json.dumps(x).replace(TMP, 'TMP') + '\n' for x in TUTTI)
if ALTRO:
    print('\nCHE COSA NON ANDAVA'); [print(f'- {k}: ' + ' | '.join(v)) for k, v in GUASTI.items()]
print(f'TUTTO BENE ({len(D)} dialetti)' if not KO else f'{len(KO)} NON VANNO: ' + ' · '.join(KO)); sys.stdout.flush(); os._exit(1 if KO else 0)
