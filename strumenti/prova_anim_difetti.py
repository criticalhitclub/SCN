"""SCN - PROVA DEI DIFETTI DI ANIMATION CORRETTI PER L'USCITA DELLA 5.34 (strumento di sviluppo, non serve per usare il programma).

VERI: tre fogli (scansioni a 150 dpi, 12 disegni l'uno, crocette stampate). FATTI QUI: lo scanner, e i fogli girati, coperti o svuotati partendo da quelli. Sopra i 150 dpi lo
scanner finto ingrandisce gli stessi fogli: si contano pixel e fotogrammi, non il dettaglio. Archivio provvisorio. Ogni parte e' un difetto; si possono lanciare da sole

  python strumenti/prova_anim_difetti.py [nome della parte ...]        esce con 1 se una prova non passa"""
import sys, os, glob, json, re, shutil, socket, subprocess, tempfile, threading, time, urllib.request, urllib.parse
from dove import PROG as ROOT
sys.dont_write_bytecode = True; KO = []; QUI = '/tmp/griglia3'; FILE = [os.path.join(QUI, f'foglio{i}.png') for i in (1, 2, 3)]
for f in FILE:
    if not os.path.isfile(f): print('manca ' + f); raise SystemExit(1)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if str(extra) != '' else ''), flush=True); bene or KO.append(cosa)


TMP = tempfile.mkdtemp(prefix='scn_dif_')
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b != 'log.txt': shutil.copy(f, TMP)
    elif b in ('rullini', 'lingue', 'temi', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
os.chdir(TMP); sys.path.insert(0, TMP)
import numpy as np, cv2
import griglia as GR
S = [cv2.imread(f) for f in FILE]; s_ = socket.socket(); s_.bind(('127.0.0.1', 0)); PORTA = s_.getsockname()[1]; s_.close(); U = f'http://127.0.0.1:{PORTA}'; VETRO = os.path.join(TMP, 'vetro_finto.png'); PASSATE = os.path.join(TMP, 'passate.txt'); ANIM = os.path.join(TMP, 'SCANS', 'animations')
AVVIO = f"""import sys,os
os.chdir({TMP!r}); sys.path.insert(0,{TMP!r}); s=open('server.py',encoding='utf-8').read()
for a,b in (('_probe = probe_ports()','_probe = {{}}'),('def watchdog():','def watchdog():\\n    return'),('PORT = 8765','PORT = {PORTA}'),('core.CUTPOOL.start()','pass'),('flush_reports()), daemon=True).start()','None), daemon=True).start()'),
            ('check_update()), daemon=True).start()','None), daemon=True).start()'),('core.ocr.ensure(core.log_line), core.engine.ensure_orient_model(core.log_line)','None, None')):
    assert a in s,a
    s=s.replace(a,b)
import cv2, core
def finta(w, dpi, x=0., y=0., ww=0., h=0., path=None, color=True, backend=None):
    im=cv2.imread({VETRO!r}); im=im if dpi==150 else cv2.resize(im,None,fx=dpi/150,fy=dpi/150,interpolation=cv2.INTER_AREA if dpi<150 else cv2.INTER_CUBIC)
    open({PASSATE!r},'a').write(str(dpi)+chr(10)); return im[round(y*dpi):round((y+h)*dpi),round(x*dpi):round((x+ww)*dpi)].copy() if ww else im
core.Worker.scan=finta
core.save_state(dict(core.load_state(), scanner_info={{'name': 'Finto', 'resolutions': [75, 150, 300, 600], 'ottica': 600}}))
sys.argv=['server.py','--no-window']; exec(compile(s,'server.py','exec'),{{'__name__':'__main__','__file__':os.path.join({TMP!r},'server.py')}})"""
P = None; DETTI = []


def aspetta(fa, t=120):
    t0 = time.time()
    while time.time() - t0 < t:
        r = fa()
        if r: return r
        time.sleep(.1)
def giu():
    try: P.kill(); P.wait()
    except Exception: pass
def su():
    """se un altro SCN di prova tiene il posto si riprova dopo un po'"""
    global P
    for _ in range(8):
        P = subprocess.Popen([sys.executable, '-B', '-c', AVVIO], stdout=open(os.path.join(TMP, 'srv.txt'), 'a'), stderr=subprocess.STDOUT)
        def va():
            try: return json.load(urllib.request.urlopen(U + '/api/ping', timeout=2))['ready']
            except OSError: return P.poll() is not None and 'morto'
        if aspetta(va, 45) is True: return
        giu(); time.sleep(20)
    print(open(os.path.join(TMP, 'srv.txt')).read()[-3000:]); raise SystemExit('il server non parte')
def manda(via, d): return json.load(urllib.request.urlopen(urllib.request.Request(U + via, json.dumps(d).encode(), {'Content-Type': 'application/json'}), timeout=180))
def api(action, **k): return manda('/api/anim', dict(k, action=action))
def tutto(n): return json.load(urllib.request.urlopen(U + '/api/anim?nome=' + urllib.parse.quote(n), timeout=60))['anim']
def server(): return json.load(urllib.request.urlopen(U + '/api/state', timeout=30))
def fermo(): time.sleep(.4); aspetta(lambda: not server()['busy']); time.sleep(.3)
def posa(im): cv2.imwrite(VETRO, im)
def scansiona(n, **k): r = api('scansiona', nome=n, **k); assert r['ok'], r; fermo(); return tutto(n)
def anteprima(n): r = api('anteprima', nome=n); assert r['ok'], r; fermo(); return tutto(n)
def nuova(n, taglio=False, **k): n = api('nuova', nome=n)['anim']['nome']; api('imposta', nome=n, taglio=taglio, **k); return n
def K(st): return [x['k'] for x in st['frames']]
def FF(st): return [x['f'].split('_')[0] for x in st['frames']]
def foto(n, f): return cv2.imread(next(p for x in ('frames', 'removed') if os.path.isfile(p := os.path.join(ANIM, n, x, f + '.png'))))
def passate(): return [int(x) for x in open(PASSATE).read().split()] if os.path.exists(PASSATE) else []


class Pagina:
    """la finestra: with Pagina(nome) as pg"""
    def __init__(s, nome, w=1600, h=1000, lingua='en'): s.a = nome, w, h, lingua
    def __enter__(s):
        from playwright.sync_api import sync_playwright
        nome, w, h, lingua = s.a; s.p = sync_playwright().start(); s.b = s.p.chromium.launch(); pg = s.b.new_page(viewport={'width': w, 'height': h}); s.err = []; pg.on('pageerror', lambda e: s.err.append(str(e)))
        pg.add_init_script(f"localStorage.setItem('scn_lang','{lingua}');localStorage.setItem('scn_job','anim')"); api('apri', nome=nome); pg.goto(U + '/'); pg.wait_for_timeout(3000); pg.keyboard.press('Escape'); pg.wait_for_timeout(300); return pg
    def __exit__(s, *e): s.b.close(); s.p.stop(); ok('nessun errore nella pagina', not s.err, s.err[:3]) if e[0] is None else None


def T(pg, q): return ' '.join(pg.inner_text(q).split())


def misura():
    print('MISURA: una sola per animazione, da sola o con find the grid')
    def righe(n, r):
        st = tutto(n); g = {k: v for k, v in st['griglia'].items() if k != 'rif'}; return api('imposta', nome=n, griglia=dict(g, r=r), campo=st['campo'])['anim']['px']
    def trova(n): q = api('trova', nome=n)['proposta']; return api('imposta', nome=n, griglia=q['g'], campo=q['campo'])['anim']['px']
    for i in (0, 1):
        posa(S[i]); n = nuova(f'Vuota {i}'); a = anteprima(n)['px']; b = righe(n, 3); c = trova(n); ok(f'foglio {i + 1}, solo PREVIEW: righe cambiate, poi find the grid', a == c and b != a, (a, b, c))
    n = nuova('Con le celle'); posa(S[0]); st = scansiona(n); a = st['px']; b = righe(n, 3); c = trova(n); ok('coi fotogrammi gia\' tagliati', len(st['frames']) == 12 and a == c and b != a, (a, b, c)); posa(S[1]); st = scansiona(n); ok('  e il foglio dopo', len(st['frames']) == 24 and st['px'] == a and {(foto(n, f).shape[1], foto(n, f).shape[0]) for f in FF(st)[12:]} == {tuple(a)}, st['px'])
    api('imposta', nome=n, px=[800, 798]); a = tutto(n)['px']; righe(n, 3); c = trova(n); ok('una misura scritta a mano: il lato lungo resta quello', max(c) == max(a) and abs(c[1] - a[1]) <= 2, (a, c))


SPIA = """window.__o=[];(()=>{let u='';const f=()=>{const F=[...document.querySelectorAll('#anStrip .anf')],s=[$('#anCnt').textContent,F.length,F.findIndex(e=>e.classList.contains('cur'))+1,$('#anMeta').textContent,$('#anStat').hidden?'':$('#anStatT').textContent,$('#anEdI').textContent].join('|');if(s!==u){u=s;__o.push(s)}requestAnimationFrame(f)};f()})()"""


def contatore():
    print('CONTATORE: mai un numero sbagliato, nemmeno per un attimo'); posa(S[0]); n = nuova('Conta', dpi=150)
    with Pagina(n) as pg:
        pg.evaluate(SPIA); via = lambda: [x.split('|') for x in pg.evaluate('(()=>{const o=__o;__o=[];return o})()')]
        for i in range(3):
            posa(S[i]); pg.click('#kScan'); fermo(); aspetta(lambda: pg.evaluate('anF().length') == 12 * (i + 1), 20); pg.wait_for_timeout(700); V = via(); male = [x for x in V if x[1] != '0' and [int(v) for v in x[0].split(' / ')] != [int(x[2]), int(x[1])] or i and x[1] == str(12 * i + 12) and x[2] != x[1]]
            ok(f'foglio {i + 1}: il contatore, la pellicola e il fotogramma scelto cambiano insieme', V and not male, male[:3] or V[-1][:4])
        pg.click('#anStrip .anf:nth-child(29)'); posa(S[2]); pg.click('#kAnRe'); fermo(); pg.wait_for_timeout(900); ok('RESCAN di un foglio: resta scelto il fotogramma che si guardava', T(pg, '#anCnt') == '29 / 36', T(pg, '#anCnt'))
        api('imposta', nome=n, passo=600); api('imposta', nome=n, taglio=True); ok('i contorni arrivano', bool(aspetta(lambda: tutto(n)['mancano'] == 0, 180))); pg.wait_for_timeout(6000); pg.route('**/*.webp*', lambda r: (time.sleep(.12), r.continue_())); via(); pg.click('#anSel [data-a=edita]'); pg.wait_for_timeout(6000); V = via(); q = [x[4] for x in V if (m := re.search(r'ready · (\d+) of (\d+)', x[4])) and m[1] == m[2]]; ok('EDIT CUT-OUT: niente "pictures ready · 36 of 36" mentre arrivano quelle piu\' grandi', V[-1][5].startswith('frame 29 of 36') and not q, q[:2] or V[-1][4:])


def vista(n):
    st = tutto(n); b = urllib.request.urlopen(U + '/anim_glass.jpg?nome=' + urllib.parse.quote(n), timeout=30).read(); return cv2.imdecode(np.frombuffer(b, np.uint8), 1), st


def vetro():
    print('GLASS: dopo una scansione del solo campo si vede il vetro intero, col pezzo nuovo'); posa(S[0]); n = nuova('Campo', griglia_no=True); anteprima(n); v0, st = vista(n); api('imposta', nome=n, px=[400, 400], campo=[60, 60, 80, 80]); c = tutto(n)['campo']
    im = S[0].copy(); cv2.rectangle(im, (0, 0), im.shape[1::-1], (40, 200, 240), -1); posa(im); st = scansiona(n); v, st = vista(n); z = v.shape[1] / st['gmm'][0]; dentro = v[int((c[1] + 3) * z):int((c[1] + c[3] - 3) * z), int((c[0] + 3) * z):int((c[0] + c[2] - 3) * z)]; fuori = np.ones(v.shape[:2], bool); fuori[int((c[1] - 3) * z):int((c[1] + c[3] + 3) * z), int((c[0] - 3) * z):int((c[0] + c[2] + 3) * z)] = False
    ok('il pezzo e\' quello di adesso', np.abs(dentro.astype(int) - (40, 200, 240)).max() < 12, dentro.reshape(-1, 3).mean(0).round()); ok('il resto e\' quello di PREVIEW', v.shape == v0.shape and np.abs(v[fuori].astype(int) - v0[fuori]).mean() < 1.5, round(float(np.abs(v[fuori].astype(int) - v0[fuori]).mean()), 2)); ok('SCN non lo guarda da solo per cercarci una griglia', not st['cerca'])
    v1 = v; api('imposta', nome=n, campo=[100, 160, 80, 80]); posa(S[0]); scansiona(n); v, st = vista(n); ok('un altro pezzo: si aggiunge', np.abs(v[int(100 * z), int(100 * z)].astype(int) - (40, 200, 240)).max() < 12 and np.abs(v[:int(50 * z)].astype(int) - v0[:int(50 * z)]).mean() < 2)
    n = nuova('Campo senza preview', px=[400, 400], campo=[60, 60, 80, 80]); scansiona(n); v, st = vista(n); ok('mai visto il vetro: solo il pezzo, il resto vuoto', v[5, 5].max() < 40 and v[int(100 * z), int(100 * z)].max() > 60 and not api('trova', nome=n)['ok'])


def ascolta():
    """i messaggi per la finestra: quelli di ANIMATION passano solo di qui"""
    while True:
        try:
            for r in urllib.request.urlopen(U + '/events', timeout=600):
                if r.startswith(b'data:'): d = json.loads(r[5:]); d.get('kind') in ('status', 'busy') and d.get('text') and DETTI.append(d['text'])
        except (OSError, ValueError): time.sleep(.5)
def messaggio(): time.sleep(.3); return DETTI[-1] if DETTI else ''
def uguali(n, A, B): return max(float(np.abs(cv2.GaussianBlur(foto(n, a), (0, 0), 2).astype(int) - cv2.GaussianBlur(foto(n, b), (0, 0), 2)).mean()) for a, b in zip(A, B))
def coperto(im, cosa):
    """lo stesso foglio senza le crocette (cosa = 'segni') o senza le scritte stampate (cosa = 'scritte')"""
    im = im.copy(); t = GR.trova(im, 150); N = [np.float64(p) * 150 / 25.4 for p in t['nodi'].values()]; g = im.max(2) < 200; b = im[..., 0].astype(int) - im[..., 2] < 25; m = cv2.dilate((g & b).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0; v = np.zeros(m.shape, np.uint8)
    for x, y in N: cv2.circle(v, (round(x), round(y)), 18, 1, -1)
    im[(v > 0) if cosa == 'segni' else m & (v == 0)] = 252; return im


def traverso():
    print('IL VERSO: un foglio capovolto o di traverso'); n = nuova('Verso', dpi=150); posa(S[0]); scansiona(n); posa(S[1]); st = scansiona(n); dritti = FF(st)[12:]
    for k, come in ((2, 'capovolto'), (1, 'girato di 90'), (3, 'girato di 270')):
        c0 = tutto(n)['campo']; posa(np.rot90(S[1], k)); r = api('scansiona', nome=n); assert r['ok'], r; fermo(); m = messaggio(); st = tutto(n); q = FF(st)[-12:]; ok(f'{come}: gli stessi disegni, dritti e nello stesso ordine', len(st['frames']) % 12 == 0 and uguali(n, dritti, q) < 1.5, (len(st['frames']), round(uguali(n, dritti, q), 2))); ok('  lo dice', 'The sheet was turned' in m, m); ok('  il rettangolo resta sul vetro dov\'era', np.abs(np.float64(st['campo']) - c0).max() < .5)
    r = api('allinea', nome=n, k=[]); aspetta(lambda: json.load(urllib.request.urlopen(U + '/api/anim', timeout=30))['allinea']['fase'] == '' ); a = json.load(urllib.request.urlopen(U + '/api/anim', timeout=30))['allinea']; ok('ALIGN sa dove sono: niente da muovere', a['ok'] and a['mossi'] == 0 and a['gia'] == len(tutto(n)['frames']), a)
    st = tutto(n); k0 = K(st); posa(np.rot90(S[1], 2)); st = scansiona(n, al_posto=k0[14]); ok('RESCAN di un foglio messo al contrario di proposito: SCN lo lascia come lo si e\' messo', K(st) == k0 and uguali(n, dritti, FF(st)[12:24]) > 3); api('annulla', nome=n)
    Q = [coperto(s, 'scritte') for s in S]; n = nuova('Senza scritte', dpi=150); posa(Q[0]); scansiona(n); posa(np.rot90(Q[1], 2)); st = scansiona(n); ok('solo crocette, niente scritte: il verso non e\' sicuro, e non si tocca', len(st['frames']) == 24 and 'turned' not in messaggio() and uguali(n, FF(st)[:1], [FF(st)[0]]) == 0, messaggio())
    ok('  e un foglio dritto resta dritto', 'turned' not in (posa(Q[2]), scansiona(n), messaggio())[2])


def bianca(im, celle):
    """le celle (1, 2, 3...) senza il loro disegno: carta, con la sua grana"""
    im = im.copy(); t = GR.trova(im, 150); C = GR.centri(t['campo'], t['g']); r = np.random.default_rng(7); h = 169
    for i in celle: x, y = (round(v * 150 / 25.4) for v in C[i - 1]); z = im[y - h:y + h, x - h:x + h]; z[:] = np.clip(np.float32([253, 253, 250]) + r.normal(0, 1.5, z.shape), 0, 255).astype(np.uint8); cv2.circle(im, (x + 40, y - 30), 1, (225, 225, 225), -1)
    return im


def vuote():
    print('POSTI VUOTI in fondo all\'ultimo foglio'); n = nuova('Vuote', dpi=150); posa(S[0]); scansiona(n); im = bianca(S[1], (5, 10, 11, 12)); posa(im); st = scansiona(n); m = messaggio(); ok('dodici, piu\' nove: i tre in fondo no, quello in mezzo si\'', len(st['frames']) == 21, len(st['frames'])); ok('  lo dice', m == 'Frames added: 9. Empty places left out at the end of the sheet: 3.', m)
    k0 = K(st); posa(bianca(S[1], (5, 12))); st = scansiona(n, al_posto=k0[15]); ok('RESCAN col foglio completato: i due posti riempiti diventano fotogrammi, in fondo al foglio', K(st)[:21] == k0 and len(st['frames']) == 23, len(st['frames'])); st = api('annulla', nome=n)['anim']; ok('  UNDO', K(st) == k0)
    puntino = bianca(S[1], (10, 11, 12)); C = GR.centri(*(lambda t: (t['campo'], t['g']))(GR.trova(S[1], 150))); x, y = (round(v * 150 / 25.4) for v in C[10]); cv2.circle(puntino, (x, y), 2, (90, 40, 30), -1); posa(puntino); st = scansiona(n); ok('un puntino di penna e\' un disegno', len(st['frames']) == 21 + 11, len(st['frames']))
    matita = bianca(S[1], (10, 11, 12)); x, y = (round(v * 150 / 25.4) for v in C[11]); cv2.line(matita, (x - 40, y), (x + 40, y + 20), (236, 236, 236), 2); posa(matita); st = scansiona(n); ok('una riga a matita chiara pure', len(st['frames']) == 32 + 12, len(st['frames'])); posa(bianca(S[1], range(1, 13))); st = scansiona(n); ok('un foglio tutto vuoto resta com\'e\'', len(st['frames']) == 44 + 12, len(st['frames']))
    z = nuova('Prima', dpi=150); posa(bianca(S[2], (11, 12)))
    with Pagina(z) as pg: pg.click('#kScan'); aspetta(lambda: pg.is_visible('#anBarK'), 40); pg.wait_for_timeout(700); ok('il primo foglio, diviso da solo: il conto e\' quello vero', T(pg, '#anBarN') == 'This sheet became 10 frames' and len(tutto(z)['frames']) == 10, T(pg, '#anBarN')); pg.click('#anBarU'); pg.wait_for_timeout(1200); ok('  UNDO: il foglio intero', len(tutto(z)['frames']) == 1); pg.click('#anSel [data-a=dividi]'); pg.wait_for_timeout(1500); pg.click('#anPbY'); pg.wait_for_timeout(2500); ok('  split sheet a mano: uguale', T(pg, '#anBarN') == 'The sheet is now 10 frames' and len(tutto(z)['frames']) == 10, T(pg, '#anBarN'))


def a_mano():
    print('SPLIT SHEET a mano: anche il tasto per rifarlo grande'); posa(S[0]); n = nuova('Mano'); scansiona(n); api('annulla', nome=n)
    with Pagina(n) as pg:
        def dividi(): pg.click('#anSel [data-a=dividi]'); pg.wait_for_timeout(1500); pg.click('#anPbY'); aspetta(lambda: len(tutto(n)['frames']) >= 12, 30); pg.wait_for_timeout(900)
        dividi(); st = tutto(n); ok('12 piccoli, e il tasto', len(st['frames']) == 12 and st['piccoli'] == 12 and pg.is_visible('#anBarR') and T(pg, '#anBarR') == 'scan again at 600 dpi → {} × {} px'.format(*st['px']), T(pg, '#anBar')); q = len(passate()); k0 = K(st); pg.click('#anBarR') if pg.is_visible('#anBarR') else None; fermo(); st = tutto(n); ok('  lo rifa\' grande, al suo posto', K(st) == k0 and st['piccoli'] == 0 and passate()[q:] == [600], passate()[q:])
        z = nuova('Vecchio'); posa(S[0]); scansiona(z); api('annulla', nome=z); posa(np.full_like(S[0], 240)); api('imposta', nome=z, griglia_no=True); st = scansiona(z); r = api('trova', nome=z, voce=K(st)[0])['proposta']; r = api('dividi', nome=z, voce=K(st)[0], griglia=r['g'], campo=r['campo']); ok('un foglio che sul vetro non c\'e\' piu\': niente tasto', r['ok'] and not r.get('rifai'), r.get('rifai'))


def cartella():                                                 # l'ultima: il server resta su FOLDER
    print('FOLDER: la misura e\' quella vera dei file'); from PIL import Image; manda('/api/scanner', {'backend': 'cartella', 'name': 'FOLDER'}); arrivo = os.path.join(TMP, 'SCANS', 'inbox'); os.makedirs(arrivo, exist_ok=True)
    def metti(i, z, nome, dpi=True): im = S[i] if z == 1 else cv2.resize(S[i], None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC); f = os.path.join(TMP, 'x.png'); Image.fromarray(im[..., ::-1]).save(f, **({'dpi': (150 * z, 150 * z)} if dpi else {})); os.replace(f, os.path.join(arrivo, nome))
    attesa = lambda st, d: [int((v / 25.4 * d + .02) / 2 + 1e-6) * 2 for v in GR.cella(st['campo'], st['griglia'])]
    with Pagina(nuova('Aperta')) as pg:
        for z in (4, 2, 1):
            n = nuova(f'File {z}'); metti(0, z, f'a{z}.png'); r = api('anteprima', nome=n); st = tutto(n); d = 150 * z; ok(f'PREVIEW di un file a {d} dpi: la griglia nasce a {d}', r['ok'] and st['griglia'] and max(abs(a - b) for a, b in zip(st['px'], attesa(st, d))) <= 2, st['px']); r = api('scansiona', nome=n); st = tutto(n); ok('  SCAN FRAME: 12 fotogrammi grandi cosi\'', r['ok'] and len(st['frames']) == 12 and st['piccoli'] == 0 and list(foto(n, FF(st)[0]).shape[1::-1]) == st['px'], r.get('msg') or st['px'])
        n = nuova('Senza preview'); metti(0, 4, 'b.png'); api('scansiona', nome=n); st = tutto(n); ok('senza PREVIEW, diviso da solo: 600 dpi, non 300', len(st['frames']) == 12 and min(st['px']) > 1300 and st['piccoli'] == 0, st['px'])
        n = nuova('Senza dpi scritti'); metti(0, 4, 'd.png', False); api('anteprima', nome=n); st = tutto(n); ok('un file che non dice i suoi dpi: i pixel sono i suoi lo stesso', min(st['px']) > 1300, st['px']); api('scansiona', nome=n)
        n = nuova('Scelta', dpi=150); metti(0, 4, 'e.png'); api('anteprima', nome=n); st = tutto(n); ok('150 dpi scelti prima: restano', st['px'] == attesa(st, 150), st['px']); api('scansiona', nome=n)
        n = nuova('Insieme'); api('apri', nome=n); q = []; metti(0, 4, 'f.png'); t = [threading.Thread(target=lambda: q.append(api('scansiona', nome=n))) for _ in range(3)]; [(x.start(), time.sleep(.4)) for x in t]; [x.join() for x in t]; time.sleep(5); ok('SCAN FRAME premuto piu\' volte mentre il file si legge: un foglio, non tre', len(tutto(n)['frames']) == 12, len(tutto(n)['frames']))


PARTI = [misura, contatore, vetro, traverso, vuote, a_mano, cartella]
try:
    su(); threading.Thread(target=ascolta, daemon=True).start()
    for f in PARTI:
        if len(sys.argv) > 1 and f.__name__ not in sys.argv[1:]: continue
        try: f()
        except Exception as e:
            import traceback; traceback.print_exc(); ok(f.__name__, False, f'{type(e).__name__}: {str(e)[:300]}')
    t = open(os.path.join(TMP, 'srv.txt'), encoding='utf-8', errors='replace').read() + open(os.path.join(TMP, 'log.txt'), encoding='utf-8', errors='replace').read(); i = t.find('Traceback'); ok('nessuna eccezione del server', i < 0, t[i:i + 900] if i >= 0 else '')
finally: giu(); os.chdir('/'); shutil.rmtree(TMP, ignore_errors=True)
print('\nTUTTO BENE' if not KO else f'\n{len(KO)} NON VANNO: ' + ' · '.join(KO)); sys.exit(1 if KO else 0)
