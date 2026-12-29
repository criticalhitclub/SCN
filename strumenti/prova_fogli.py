"""SCN - PROVA DELL'ALIMENTATORE DEI FOGLI (5.33) (strumento di sviluppo, non serve per usare il programma).

Senza scanner: un driver WIA finto (con i difetti visti nei driver veri), un TWAIN 64 finto e uno scanimage finto per SANE.
  python strumenti/prova_fogli.py        esce con 1 se una prova non passa"""
import sys, os, stat, types, tempfile, glob
from dove import PROG as ROOT; sys.path.insert(0, ROOT); sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix='scn_fogli_')
import numpy as np, cv2
import scanners as S
KO = []; log = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)
def img(w, h): a = np.full((h, w, 3), 240, np.uint8); a[h // 3:h // 3 + 9] = 30; return a


# ------------------------------------------------------------------ WIA finto
class P:
    def __init__(s, pid, v, su=None): s.__dict__.update(PropertyID=pid, v=v, su=su, Name='')
    def __getattr__(s, k):
        if k == 'Value': return s.v
        raise AttributeError(k)
    def __setattr__(s, k, v): s.__dict__['v'] = v; s.su and s.su(v)
class Err(Exception): pass
class Col(list):
    Count = property(len)
    def Item(s, i): return s[i - 1]
class Wia:
    """fogli = quanti ce ne sono; angolo = cambiando i dpi lascia i punti di prima; bmp = accetta BMP; fine = codice giusto a carta finita; jam = si inceppa a quel foglio"""
    def __init__(d, fogli=3, cap=7, angolo=False, bmp=True, fine=True, jam=0, wia2=True):
        d.n, d.angolo, d.bmp, d.fine, d.jam, d.fatti = fogli, angolo, bmp, fine, jam, 0
        d.X, d.Y = P(6151, 1275), P(6152, 1650); d.R = P(6147, 150, None if angolo else d.riscala); d.R.__dict__['SubTypeValues'] = [150, 300, 600]
        d.St = P(3087, 1 if fogli else 0); d.Properties = [P(3086, cap), d.St, P(3088, 2)]
        it = types.SimpleNamespace(Properties=[P(4125, S.FEEDER_GUID if wia2 else 'x'), P(6146, 1), d.R, P(6148, 150), d.X, d.Y], Items=Col(), Transfer=d.passa); d.Items = Col([it])
    def riscala(d, v): d.X.Value = int(8.5 * v); d.Y.Value = int(11 * v)
    def passa(d, fmt=None):
        if fmt and not d.bmp: raise Err('format not supported -2147467263')
        if d.fatti >= d.n: raise (Err('no paper 0x80210003 -2145320957') if d.fine else Err('boh'))
        if d.jam and d.fatti + 1 == d.jam: raise Err('jam -2145320958')
        d.fatti += 1; d.St.v = 1 if d.fatti < d.n else 0; w, h = d.X.v, d.Y.v
        return types.SimpleNamespace(SaveFile=lambda f: open(f, 'wb').write(cv2.imencode('.bmp', img(w, h))[1].tobytes()))
S.wia_hresult = lambda e: next((x for k, x in (('80210003', 0x80210003), ('-2145320958', 0x80210002)) if k in str(e)), None)
def wia(**k):
    w = object.__new__(S.WiaScanner); w.dev = Wia(**k); w.log = log.append; w.name = 'EPSON DS-1630'; w.id = 'w'; w.film = False; w.item = w.dev.Items[0]; w.bed = (8.5, 11.7); return w
def misura(f): return cv2.imread(f).shape[:2]

N = [0]
def giro(scanner, be='wia', altri=(), nome='EPSON DS-1630', **k):
    N[0] += 1; pr = os.path.join(TMP, f'g{N[0]}'); os.makedirs(pr); aperti = []
    def apri(b, dev, log=None): aperti.append(b); x = scanner[b]; return x
    S.open_scanner = apri; vero = S.os; S.os = types.SimpleNamespace(name='nt', path=os.path, environ=os.environ)
    S.list_wia = lambda: [x for x in altri if x['b'] == 'wia']; S.list_twain64 = lambda: [x for x in altri if x['b'] == 'twain64']
    try: r = S.fogli(be, 'id', 300, os.path.join(pr, '_pag'), nome=nome, log=log.append, **k)
    except Exception as e: r = e
    finally: S.os = vero
    return r, aperti

print('WIA')
r, _ = giro({'wia': wia()}); ok('tre fogli, a pagina intera', len(r['pages']) == 3 and misura(r['pages'][0]) == (3300, 2550), r.get('dpi'))
r, _ = giro({'wia': wia(angolo=True)}); ok('il driver che lascia i punti di prima: pagina intera, non un angolo', misura(r['pages'][0]) == (3300, 2550), misura(r['pages'][0]))
r, _ = giro({'wia': wia(bmp=False)}); ok('un driver che non da\' BMP', not isinstance(r, Exception) and len(r['pages']) == 3)
r, _ = giro({'wia': wia(fine=False)}); ok('carta finita detta con un errore qualsiasi', not isinstance(r, Exception) and len(r['pages']) == 3 and 'interrotto' not in r)
ok('e si dice che c\'e\' stato un errore, anche nel registro', 'boh' in r.get('dubbio', '') and 'boh' in ' '.join(log)); r, _ = giro({'wia': wia()}); ok('fine normale: nessun avviso', 'dubbio' not in r)
r, _ = giro({'wia': wia(fogli=0)}); ok('alimentatore vuoto: lo dice', isinstance(r, S.ScannerNeedsUser) and r.code == 'no_paper', r)
r, _ = giro({'wia': wia(fogli=0, fine=False)}); ok('vuoto, senza il codice giusto: lo dice lo stesso', isinstance(r, S.ScannerNeedsUser) and r.code == 'no_paper', r)
r, _ = giro({'wia': wia(fogli=9, jam=5)}); ok('inceppato al quinto: le quattro pagine restano', not isinstance(r, Exception) and len(r['pages']) == 4 and r['interrotto'], r)
r, _ = giro({'wia': wia(fogli=9, jam=1)}); ok('inceppato al primo: si dice', isinstance(r, S.ScannerNeedsUser), r)
r, _ = giro({'wia': wia(wia2=False)}); ok('driver vecchio (WIA 1)', len(r['pages']) == 3)

print('ALTRO DRIVER DELLO STESSO SCANNER')
A = [{'b': 'wia', 'id': 'w', 'name': 'EPSON DS-1630'}, {'b': 'twain64', 'id': 't', 'name': 'EPSON DS-1630'}]; no = {'cap': 0, 'wia2': False}
class T64:
    def scan_feeder(s, dpi, prefix, **k): f = prefix + '_001.png'; cv2.imwrite(f, img(300, 400)); return {'pages': [f], 'dpi': dpi, 'duplex': False}
r, a = giro({'wia': wia(**no), 'twain64': T64()}, altri=A); ok('WIA senza alimentatore: TWAIN 64', a == ['wia', 'twain64'] and len(r['pages']) == 1, a)
r, a = giro({'wia': wia()}, be='twain', altri=A); ok('scelto TWAIN 32: WIA', a == ['wia'] and len(r['pages']) == 3, a)
r, a = giro({'wia': wia()}, be='twain', altri=[{'b': 'wia', 'id': 'w', 'name': 'EPSON WF-3720'}]); ok('mai un altro modello', a == [] and isinstance(r, S.ScannerNeedsUser), a)
r, a = giro({'wia': wia(**no)}, altri=A[:1]); ok('nessuno ce l\'ha: lo dice', isinstance(r, S.ScannerNeedsUser) and r.code == 'no_feeder')
r, a = giro({'wia': wia(fogli=0)}, altri=A); ok('vuoto non fa cambiare driver', a == ['wia'] and r.code == 'no_paper', a)
ok('modelli', S._modelli('EPSON DS-1630 (USB)') == {'DS1630'} and S._modelli('Epson DS1630 #2') == {'DS1630'} and not S._modelli('EPSON WF-3720') & S._modelli('EPSON DS-1630'))

if os.name != 'nt':
    print('SANE')
    finto = os.path.join(TMP, 'scanimage')
    open(finto, 'w').write('#!' + sys.executable + '''
import sys, os
a = sys.argv[1:]; modo = os.environ.get('FINTO', 'epsonds'); n = int(os.environ.get('FOGLI', '3')); jam = int(os.environ.get('JAM', '0'))
S = {'epsonds': '--source Flatbed|ADF [Flatbed]', 'fujitsu': '--source ADF Front|ADF Back|ADF Duplex [ADF Front]', 'epson2': '--source Flatbed|Automatic Document Feeder [Flatbed]', 'solo': '--source Flatbed [Flatbed]'}[modo]
if '-A' in a:
    print('    ' + S); print('    --mode Lineart|Gray|Color [Lineart]'); print('    --resolution 75|150|300|600dpi [75]'); print('    -x 0..215.9mm [215.9]'); print('    -y 0..297mm [297]')
    if modo == 'epsonds': print('    --duplex[=(yes|no)] [no]')
    if modo == 'epson2': print('    --adf-mode Simplex|Duplex [Simplex]')
    sys.exit(0)
b = next(x for x in a if x.startswith('--batch='))[8:]; open(os.environ['TRACCIA'], 'w').write(' '.join(a))
import numpy as np, cv2
if not n: sys.stderr.write('scanimage: sane_start: Document feeder out of documents\\n'); sys.exit(7)
for i in range(1, n + 1):
    if i == jam: sys.stderr.write('scanimage: sane_start: Document feeder jammed\\n'); sys.exit(6)
    cv2.imwrite(b % i, np.full((400, 300, 3), 200, np.uint8))
sys.stderr.write('scanimage: sane_start: Document feeder out of documents\\nBatch terminated, %d pages scanned\\n' % n)
'''); os.chmod(finto, 0o755)
    import sane; sane.SYS_EXE = finto; sane.SYS = True; os.environ['TRACCIA'] = os.path.join(TMP, 'traccia')
    def sg(modo, fogli=3, jam=0, **k):
        os.environ.update(FINTO=modo, FOGLI=str(fogli), JAM=str(jam)); r, _ = giro({'sane': sane.SaneScanner('x:1', log=log.append)}, be='sane', nome='', **k); return r, open(os.environ['TRACCIA']).read() if os.path.exists(os.environ['TRACCIA']) else ''
    r, t = sg('epsonds'); ok('Epson DS: tre fogli', not isinstance(r, Exception) and len(r['pages']) == 3 and '--source ADF' in t and '--mode Color' in t and '--resolution 300' in t, r if isinstance(r, Exception) else '')
    r, t = sg('epsonds', duplex=True); ok('Epson DS: fronte/retro', '--duplex=yes' in t and r['duplex'])
    r, t = sg('fujitsu', duplex=True); ok('Fujitsu: fronte/retro', '--source ADF Duplex' in t)
    r, t = sg('epson2', duplex=True); ok('Epson multifunzione: fronte/retro', '--adf-mode Duplex' in t and '--source Automatic Document Feeder' in t)
    r, t = sg('epsonds', fogli=0); ok('vuoto: lo dice', isinstance(r, S.ScannerNeedsUser) and r.code == 'no_paper', r)
    r, t = sg('epsonds', fogli=5, jam=4); ok('inceppato al quarto: tre pagine restano', not isinstance(r, Exception) and len(r['pages']) == 3 and r['interrotto'], r)
    r, t = sg('solo'); ok('senza alimentatore: lo dice', isinstance(r, S.ScannerNeedsUser) and r.code == 'no_feeder')
print('AVVISO A CHI SCANSIONA')
import queue, json, core, condivisione
f = os.path.join(TMP, 'f.png'); detti = []; w = core.Worker(queue.Queue()); w.say = lambda k, **a: detti.append((k, a)); righe = []; vl, core.log_line = core.log_line, righe.append
w._doc_pages = lambda raw, *a, **k: core.DOC['pages'].extend(range(len(raw))); w.do_doc_pdf = lambda **k: w.say('busy', on=False, text='Done'); core.doc_dir = lambda: TMP
core.STATE = os.path.join(TMP, 'stato_fogli.json')                 # lo stato di questa prova, non quello vero
for d in ({}, {'dubbio': 'Exception: boh'}):
    cv2.imwrite(f, img(30, 40)); w._feeder_pass = lambda *a: (dict(dpi=300, duplex=False, name='Finto ADF', **d), [f]); detti.clear(); w.do_feeder(); t = [a for k, a in detti if k == 'status' and a.get('kind_') == 'warn']
    ok('errore sconosciuto: avviso per ultimo, dopo il PDF' if d else 'nessun errore: nessun avviso', (len(t) == 1 and 'after 1 page:' in t[0]['text'] and detti.index(('status', t[0])) > detti.index(('busy', {'on': False, 'text': 'Done'})) and any('boh' in x for x in righe)) if d else not t)
def giro_d(nome, dub):
    cv2.imwrite(f, img(30, 40)); w._feeder_pass = lambda *a: (dict(dpi=300, duplex=False, name=nome, dubbio=dub), [f]); detti.clear(); righe.clear(); w.do_feeder()
    return [a for k, a in detti if k == 'status' and a.get('kind_') == 'warn'], any(dub in x for x in righe)
t, l = giro_d('Finto ADF', 'Exception: boh'); ok('lo stesso codice un\'altra volta: niente avviso, ma resta nel registro', not t and l, t)
t, l = giro_d('Finto ADF', 'com_error: (-2147352567, None, (0, None, None, None, 0, -2145320957), None)'); ok('un codice diverso: avviso di nuovo', len(t) == 1 and l, t)
t, l = giro_d('Finto ADF', 'com_error: (-2147352567, None, (0, None, None, None, 0, -2145320957), None)'); ok('e alla seconda no', not t and l, t)
t, l = giro_d('Altro ADF', 'Exception: boh'); ok('un altro scanner con lo stesso codice: avviso', len(t) == 1, t)
ok('si ricorda nello stato, per scanner', sorted(json.load(open(core.STATE, encoding='utf-8'))['feeder_fine']) == ['Altro ADF', 'Finto ADF'])
core.log_line = vl; ok('anche da uno scanner condiviso', condivisione._info({'interrotto': 'jam', 'dubbio': 'boh'}) == {'interrotto': 'jam', 'dubbio': 'boh'})
import shutil; shutil.rmtree(TMP, ignore_errors=True)
print('\nTUTTO BENE' if not KO else f'\nNON PASSANO {len(KO)}: ' + ' · '.join(KO)); sys.exit(1 if KO else 0)
