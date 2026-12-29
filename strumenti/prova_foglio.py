"""SCN - PROVA DEL FOGLIO DA STAMPARE (5.34) (strumento di sviluppo, non serve per usare il programma).

Il foglio lo disegna programma/foglio.py; carta, vetro, disegni e scanner sono finti: un foglio stampato e scansionato davvero qui NON c'e'.
  a. griglia.trova riconosce ogni disposizione dalle crocette, su un vetro piu' grande, storta, spostata, con rumore; 1 x 1 non e' una griglia: li' valgono le quattro crocette
  b. il giro nell'app: due fogli 3 x 4 disegnati diventano 24 fotogrammi a registro, senza numeri; due fogli da un fotogramma, con ALIGN
  c. il PDF: valido, le pagine della misura giusta, uguale a immagine() (serve pdftoppm; se manca si salta)
  d. la finestra (Playwright; se manca si salta)

  python strumenti/prova_foglio.py [cartella per le schermate]        esce con 1 se una prova non passa"""
import sys, os, glob, json, re, shutil, socket, subprocess, tempfile, time, urllib.request, urllib.parse
from dove import PROG as ROOT
sys.dont_write_bytecode = True; KO = []; SHOT = sys.argv[1] if len(sys.argv) > 1 else ''
if SHOT: SHOT = os.path.abspath(SHOT); os.makedirs(SHOT, exist_ok=True)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def tenta(cosa, fa):
    try: return fa()
    except Exception as e:
        import traceback; traceback.print_exc(); ok(cosa, False, f'{type(e).__name__}: {str(e)[:300]}')


TMP = tempfile.mkdtemp(prefix='scn_fog_')
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b != 'log.txt': shutil.copy(f, TMP)
    elif b in ('rullini', 'lingue', 'temi', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
NUOVE = os.path.join(os.path.dirname(ROOT), 'nuove.tsv')                                    # le traduzioni non ancora nei dizionari: servono per vedere se ci stanno
if os.path.isfile(NUOVE):
    righe = [r.split('\t') for r in open(NUOVE, encoding='utf-8').read().splitlines() if r.count('\t') == 4]
    for i, l in enumerate(('it', 'fr', 'es', 'de'), 1):
        p = os.path.join(TMP, 'lingue', l + '.json'); d = json.load(open(p, encoding='utf-8')); d.update({r[0]: r[i] for r in righe}); json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
os.chdir(TMP); sys.path.insert(0, TMP)
import numpy as np, cv2
import foglio as F, griglia as GR, registro as RG
RNG = np.random.default_rng(534)


def sul_vetro(im, dpi, V, a, dx, dy, rumore=4, lid=45):
    """la pagina appoggiata su un vetro di V millimetri, girata di a gradi (orario) attorno al centro e spostata -> (la scansione, la matrice da millimetri di pagina a millimetri di vetro)"""
    k = dpi / 25.4; h, w = (v / k for v in im.shape[:2]); W, H = (round(v * k) for v in V); c, s = np.cos(np.radians(a)), np.sin(np.radians(a)); X, Y = V[0] / 2 + dx, V[1] / 2 + dy
    M = np.float64([[c, -s, X - c * w / 2 + s * h / 2], [s, c, Y - s * w / 2 - c * h / 2]]); P = M.copy(); P[:, 2] = M[:, 2] * k + M[:, :2] @ [.5, .5] - .5          # il centro del primo pixel sta a mezzo pixel dal bordo
    o = cv2.warpAffine(np.minimum(im, 248), P, (W, H), flags=cv2.INTER_LINEAR, borderValue=(lid,) * 3).astype(np.float32); n = RNG.normal(0, rumore, (H, W)).astype(np.float32) if rumore else 0
    return np.clip(o + (n[..., None] if rumore else 0), 0, 255).astype(np.uint8), M


def porta(M, p): return np.asarray(p, float) @ M[:, :2].T + M[:, 2]


def misura(d, dpi, a, dx, dy):
    """-> ('' o che cosa non va, di quanti millimetri sbagliano al massimo gli angoli, di quanti la misura del fotogramma)"""
    im, M = sul_vetro(F.immagine(d, d['fogli'] - 1, dpi), dpi, (d['w'] + 16, d['h'] + 16), a, dx, dy); t = GR.trova(im, dpi)
    if t['perche'] or t['come'] != 'croci' or (t['g']['c'], t['g']['r']) != (d['c'], d['r']): return t['perche'] or f"{t['come']} {t['g']['c']} x {t['g']['r']}", 9, 9
    N = GR._nodi(t['campo'], t['g']); e = max(np.hypot(*(N[n % d['c'], n // d['c'], q] - porta(M, [x + (q % 2) * w, y + (q // 2) * h]))) for n, (x, y, w, h) in enumerate(d['celle']) for q in range(4))
    return '', float(e), float(np.abs(np.array(GR.cella(t['campo'], t['g'])) - d['fotogrammi'][0][2:]).max())


def riconosciuto():
    print('a. ogni disposizione si riconosce dalle crocette'); GIRI = ((0, 0, 0), (2, 3, -2), (-2, -3, 2.5), (1.1, .4, -3)); n = 0; male = []; e = z = 0
    for carta in F.CARTE:
        for forma in F.FORME:
            for c in range(1, F.COLONNE + 1):
                for r in range(1, F.RIGHE + 1):
                    if c * r == 1: continue
                    d = F.disposizione(carta, c, r, forma, 1 + n % 3, 1); no, p, q = misura(d, 150, *GIRI[n % 4]); n += 1; e, z = max(e, p), max(z, q)
                    if no or max(p, q) > .5: male.append((carta, forma, c, r, no, round(p, 2), round(q, 2)))
    ok(f'{n} disposizioni a 150 dpi, dritte e storte fino a 2 gradi: crocette, colonne e righe giuste, celle entro mezzo millimetro', not male, male[:4] or f'angoli {e:.2f} mm, misura {z:.2f} mm')
    for dpi in (300, 600):
        L = [('A4', 3, 4, '1:1'), ('A4', 6, 8, '16:9'), ('Letter', 6, 8, '9:16'), ('Letter', 1, 2, '4:3'), ('A4', 2, 1, '3:4')] + ([('A4', 1, 8, '1:1'), ('Letter', 5, 7, '1:1'), ('A4', 4, 3, '16:9')] if dpi == 300 else [])
        R = [(x, a, *misura(F.disposizione(*x), dpi, a, 2, -2)) for x in L for a in (2, -2)]; male = [x for x in R if x[2] or max(x[3:]) > .5]
        ok(f'{len(R)} a {dpi} dpi, storte di 2 gradi', not male, male[:3] or f'angoli {max(x[3] for x in R):.2f} mm, misura {max(x[4] for x in R):.2f} mm')
    male = []; e = 0
    for carta in F.CARTE:
        for i, forma in enumerate(F.FORME):
            d = F.disposizione(carta, 1, 1, forma); im, M = sul_vetro(F.immagine(d, 0, 150), 150, (d['w'] + 16, d['h'] + 16), (2, -2, 0)[i % 3], 2, 1); t = GR.trova(im, 150); P = np.array([[(x + .5) / 150 * 25.4, (y + .5) / 150 * 25.4] for x, y in RG.croci(im, 150)]).reshape(-1, 2); Q = porta(M, d['croci'])
            s = max(np.hypot(*(P - q).T).min() for q in Q) if len(P) == 4 else 9; e = max(e, s)
            if not t['perche'] or s > .5: male.append((carta, forma, len(P), round(s, 2)))
    ok('1 x 1: non e\' una griglia, e le quattro crocette per ALIGN si vedono tutte e solo loro', not male, male or f'{e:.2f} mm')
    male = []
    for x in [('A4', c, r, f, 50, 9000) for c, r in ((1, 1), (3, 4), (6, 8)) for f in F.FORME] + [('Letter', c, r, f, 50, 1) for c, r in ((1, 8), (6, 1), (6, 8)) for f in F.FORME]:
        d = F.disposizione(*x); S = [s for tt in (d['testi'][0], d['testi'][-1]) for s in tt]; b = F.BORDO - .01; cx = [p[0] for p in d['croci']]; cy = [p[1] for p in d['croci']]; q = d['fotogrammi'][0]
        dentro = min(cx) - F.BRACCIO >= b and max(cx) + F.BRACCIO <= d['w'] - b and max(cy) + F.BRACCIO <= d['h'] - b and all(p >= b and p + F._largo(t) <= d['w'] - b and y - 2 >= b - .3 and y <= d['h'] - b for t, p, y, _ in S)
        libere = all(p + F._largo(t) <= X or p >= X + w or y <= Y or y - 1.9 >= Y + h for t, p, y, _ in S for X, Y, w, h in d['celle']); forma = abs(q[2] / q[3] - F.FORME[x[3]][0] / F.FORME[x[3]][1]) < 1e-6
        if not (dentro and libere and forma): male.append((x, dentro, libere, forma))
    ok('margini di 10 mm, scritte e numeri fuori dalle celle, il fotogramma ha la forma chiesta', not male, male[:3]); no = 0
    for x in (('A3',), ('A4', 0), ('A4', 7), ('A4', 3, 9), ('A4', 3, 4, '2:1'), ('A4', 3, 4, '1:1', 51), ('A4', 3, 4, '1:1', 1, 0), ('A4', True), ('A4', 3.0), ('A4', '3')):
        try: F.disposizione(*x)
        except ValueError: no += 1
    ok('le scelte fuori dai limiti: no', no == 10, no); d = F.disposizione(fogli=3, primo=5); ok('i numeri continuano da un foglio all\'altro', [t[0] for t in d['testi'][1]][1:4:2] == ['sheet 2 of 3', '17'] and d['testi'][2][-1][0] == '40', [t[0] for t in d['testi'][1]][:5])


# ---------------------------------------------------------------- il PDF
def il_pdf():
    print('c. il PDF'); rast = shutil.which('pdftoppm')
    for x in (('A4', 3, 4, '1:1', 3), ('Letter', 6, 8, '16:9', 2), ('A4', 1, 1, '9:16', 1), ('Letter', 2, 5, '4:3', 50)):
        d = F.disposizione(*x); b = F.pdf(d); s = int(re.search(rb'startxref\n(\d+)\n%%EOF\n$', b)[1]); V = [int(v) for v in re.findall(rb'(\d{10}) 00000 n ', b[s:])]; M = re.findall(rb'/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]', b); L = re.findall(rb'/Length (\d+) >>\nstream\n', b); giusti = [595.2756, 841.8898] if x[0] == 'A4' else [612, 792]
        ok(f'{x}: indice giusto, {x[4]} pagine di {giusti[0]:g} x {giusti[1]:g} punti', b[s:s + 4] == b'xref' and all(b.startswith(b'%d 0 obj\n' % (i + 1), v) for i, v in enumerate(V)) and len(M) == x[4] and all(abs(float(p) - q) < .01 for m in M for p, q in zip(m, giusti)) and len(L) == x[4] and all(b[m.end() + int(m[1]):].startswith(b'endstream') for m in re.finditer(rb'/Length (\d+) >>\nstream\n', b)) and b'/PrintScaling /None' in b, f'{len(b)} byte')
        if not rast or x[4] == 50: continue
        p = os.path.join(TMP, 'x.pdf'); open(p, 'wb').write(b); r = subprocess.run([rast, '-r', '150', '-png', p, os.path.join(TMP, 'pag')], capture_output=True, text=True); P = sorted(glob.glob(os.path.join(TMP, 'pag-*.png'))); ok('  pdftoppm lo apre senza dire niente', r.returncode == 0 and not r.stderr and len(P) == x[4], r.stderr[:200]); peggio = 0; bordi = 0; fuori = 0
        for i, q in enumerate(P):
            A, B = F.immagine(d, i, 150), cv2.imread(q); os.remove(q); h, w = min(A.shape[0], B.shape[0]), min(A.shape[1], B.shape[1]); fuori = max(fuori, abs(A.shape[0] - B.shape[0]), abs(A.shape[1] - B.shape[1])); A, B = (255 - v[:h, :w, 0].astype(int) for v in (A, B)); T = np.zeros((h, w), bool); k = 150 / 25.4
            for t, X, Y, _ in d['testi'][i]:                             # le scritte: i caratteri non sono gli stessi, il posto si'
                z = np.s_[int((Y - 3) * k):int((Y + 1.2) * k), max(0, int((X - 1) * k)):int((X + F._largo(t) + 1) * k)]; T[z] = True; R = [[f(g) for g in np.nonzero(v[z] > 40) for f in (np.min, np.max)] for v in (A, B)]; bordi = max(bordi, max(abs(a - c) for a, c in zip(*R)))
            for a, c in ((A, B), (B, A)): peggio += int(((a > 90) & ~T & (cv2.dilate(np.uint8(c > 40), np.ones((3, 3), np.uint8)) == 0)).sum())
        ok('  le crocette coincidono con immagine() entro 1 px, e ogni scritta sta nello stesso posto entro 1 px', peggio == 0 and bordi <= 1 and fuori <= 1, f'fuori posto {peggio} px, scritte {bordi} px')
    if not rast: print('  SALTATO il confronto: manca pdftoppm')
    if SHOT and rast: open(os.path.join(SHOT, 'foglio_3x4_A4.pdf'), 'wb').write(F.pdf(F.disposizione('A4', 3, 4, '1:1', 2))); subprocess.run([rast, '-r', '100', '-png', '-f', '1', '-l', '1', '-singlefile', os.path.join(SHOT, 'foglio_3x4_A4.pdf'), os.path.join(SHOT, 'foglio_3x4_A4')], check=True)


# ---------------------------------------------------------------- il server, con uno scanner finto
s_ = socket.socket(); s_.bind(('127.0.0.1', 0)); PORTA = s_.getsockname()[1]; s_.close(); U = f'http://127.0.0.1:{PORTA}'; VETRO = os.path.join(TMP, 'vetro_finto.png'); D = 300; BED = (216.07, 297.35)
AVVIO = f"""import sys,os
os.chdir({TMP!r}); sys.path.insert(0,{TMP!r}); s=open('server.py',encoding='utf-8').read()
for a,b in (('_probe = probe_ports()','_probe = {{}}'),('def watchdog():','def watchdog():\\n    return'),('PORT = 8765','PORT = {PORTA}'),('core.CUTPOOL.start()','pass'),('flush_reports()), daemon=True).start()','None), daemon=True).start()'),
            ('check_update()), daemon=True).start()','None), daemon=True).start()'),('core.ocr.ensure(core.log_line), core.engine.ensure_orient_model(core.log_line)','None, None')):
    assert a in s,a
    s=s.replace(a,b)
import cv2, core
def finta(w, dpi, x=0., y=0., ww=0., h=0., path=None, color=True, backend=None):
    im=cv2.imread({VETRO!r}); im=im if dpi=={D} else cv2.resize(im,None,fx=dpi/{D},fy=dpi/{D},interpolation=cv2.INTER_AREA if dpi<{D} else cv2.INTER_CUBIC)
    return im[round(y*dpi):round((y+h)*dpi),round(x*dpi):round((x+ww)*dpi)].copy() if ww else im
core.Worker.scan=finta; core.open_path=lambda p: open({os.path.join(TMP, 'aperte.txt')!r},'a').write(p+chr(10))
sys.argv=['server.py','--no-window']; exec(compile(s,'server.py','exec'),{{'__name__':'__main__','__file__':os.path.join({TMP!r},'server.py')}})"""
P = None


def su():
    global P
    P = subprocess.Popen([sys.executable, '-B', '-c', AVVIO], stdout=open(os.path.join(TMP, 'srv.txt'), 'a'), stderr=subprocess.STDOUT)
    for _ in range(160):
        time.sleep(.25)
        try:
            if json.load(urllib.request.urlopen(U + '/api/ping', timeout=2))['ready']: return
        except OSError: pass
    raise RuntimeError('il server non parte')
def giu(): P and (P.terminate(), P.wait())
def api(action, **k): return json.load(urllib.request.urlopen(urllib.request.Request(U + '/api/anim', json.dumps(dict(k, action=action)).encode(), {'Content-Type': 'application/json'}), timeout=120))
def nuova(nome): n = api('nuova', nome=nome)['anim']['nome']; api('imposta', nome=n, dpi=D, taglio=False); return n
def tutto(n): return json.load(urllib.request.urlopen(U + '/api/anim?nome=' + urllib.parse.quote(n), timeout=60))['anim']
def aspetta(fa, t=90):
    t0 = time.time()
    while time.time() - t0 < t:
        r = fa()
        if r: return r
        time.sleep(.1)
def fermo(): time.sleep(.3); return aspetta(lambda: not json.load(urllib.request.urlopen(U + '/api/state', timeout=30))['busy'])
def scansiona(n): r = api('scansiona', nome=n); assert r['ok'], r; fermo(); return tutto(n)
def file_(n, f): return cv2.imread(os.path.join(TMP, 'SCANS', 'animations', n, 'frames', f.split('_')[0] + '.png'))
EXPORT = lambda: sorted(glob.glob(os.path.join(TMP, 'SCANS', '**', 'SCN animation sheet*'), recursive=True))


PUNTI = ((-1, -1), (1, -1), (-1, 1), (1, 1)); RAGGIO = .8              # quattro bolli uguali vicino agli angoli di ogni fotogramma (il registro si misura li'), un disegno diverso in mezzo


def disegnato(d, k):
    """il foglio k stampato, con dentro i disegni: 'n + 1' stelle blu attorno al centro di ogni fotogramma"""
    im = F.immagine(d, k, D); z = D / 25.4; n = len(d['celle'])
    def bollo(x, y, r, c): cv2.circle(im, (round((x * z - .5) * 256), round((y * z - .5) * 256)), round(r * z * 256), c, -1, cv2.LINE_AA, 8)
    for i, (x, y, w, h) in enumerate(d['fotogrammi']):
        cx, cy = x + w / 2, y + h / 2
        for u, v in PUNTI: bollo(cx + u * (w / 2 - 4), cy + v * (h / 2 - 4), RAGGIO, (20, 20, 20))
        for j in range(k * n + i + 1): t = 2 * np.pi * j / (k * n + i + 1); bollo(cx + .27 * w * np.cos(t), cy + .27 * h * np.sin(t), 1.1, (190, 60, 30))
    return im


def controlla(im, i, w, h):
    """un fotogramma -> (i centri dei quattro bolli in pixel, quante stelle, quanti pixel d'inchiostro che non sono ne' bolli ne' stelle)"""
    H, W = im.shape[:2]; z = D / 25.4; g = im.min(2) < 150; blu = g & (im[..., 0].astype(int) - im[..., 2] > 60); C = []; via = cv2.dilate(blu.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0; y, x = np.mgrid[:H, :W]
    for u, v in PUNTI:
        X, Y = (W - 1) / 2 + u * (w / 2 - 4) * z, (H - 1) / 2 + v * (h / 2 - 4) * z; q = np.hypot(x - X, y - Y) < 2 * RAGGIO * z; p = np.where(q, np.maximum(0, 235. - im.min(2)), 0); C.append(((p * x).sum() / p.sum(), (p * y).sum() / p.sum())); via |= q
    return np.array(C), cv2.connectedComponentsWithStats(blu.astype(np.uint8))[0] - 1, int((g & ~via).sum())


def dal_server():
    print('b. il giro vero, con uno scanner finto'); su(); n = nuova('Fogli'); d = F.disposizione('A4', 3, 4, '1:1', 2); prima = tutto(n); vere = []
    for k, (a, dx, dy) in enumerate(((.7, .6, -.4), (-1.3, -.5, .7))): im, M = sul_vetro(disegnato(d, k), D, BED, a, dx, dy, 3); vere.append(M); cv2.imwrite(VETRO, im); st = scansiona(n); SHOT and cv2.imwrite(os.path.join(SHOT, f'scansione_{k + 1}.jpg'), im)
    X = [st['file'][x['f']] for x in st['frames']]; I = [file_(n, x['f']) for x in st['frames']]; w, h = d['fotogrammi'][0][2:]; ok('due fogli 3 x 4: 24 fotogrammi, tutti della stessa misura', len(I) == 24 and len({i.shape for i in I}) == 1 and (st['griglia']['c'], st['griglia']['r']) == (3, 4), {i.shape[:2] for i in I})
    R = [controlla(im, i, w, h) for i, im in enumerate(I)]; ok('nell\'ordine dei numeri stampati, ognuno il suo disegno intero', [r[1] for r in R] == list(range(1, 25)), [r[1] for r in R]); ok('numeri, crocette e testata non entrano nei fotogrammi', sum(r[2] for r in R) == 0, sum(r[2] for r in R))
    C = np.array([r[0] for r in R]); e = np.hypot(*np.moveaxis(C - C.mean(0), -1, 0)).max(); ok('a registro entro mezzo pixel', e <= .5, f'{e:.2f} px a {D} dpi, {len(C)} fotogrammi x 4 bolli'); SHOT and cv2.imwrite(os.path.join(SHOT, 'fotogrammi.png'), np.vstack([np.hstack([cv2.copyMakeBorder(cv2.resize(i, None, fx=.3, fy=.3, interpolation=cv2.INTER_AREA), 2, 2, 2, 2, 0, value=(40, 40, 230)) for i in I[j:j + 6]]) for j in range(0, 24, 6)]))
    # gli angoli dei fotogrammi contro le crocette vere, che nel fotogramma non ci sono
    m = st['griglia']['m']; e = 0
    for i, x in enumerate(st['frames']):
        q = np.array(st['file'][x['f']]['q']).reshape(4, 2) if 'q' in st['file'][x['f']] else None
        if q is None: q = np.array(json.load(open(os.path.join(TMP, 'SCANS', 'animations', n, 'anim.json')))['file'][x['f'].split('_')[0]]['q']).reshape(4, 2)
        x0, y0, W, H = d['celle'][i % 12]; v = porta(vere[i // 12], [(x0 + m, y0 + m), (x0 + W - m, y0 + m), (x0 + m, y0 + H - m), (x0 + W - m, y0 + H - m)]); e = max(e, float(np.hypot(*(q - v).T).max()) * D / 25.4)
    ok('gli angoli delle celle tornano con le crocette entro mezzo pixel', e <= .5, f'{e:.2f} px')
    # un fotogramma per foglio
    n = nuova('Uno'); d = F.disposizione('A4', 1, 1, '4:3', 2)
    for k, (a, dx, dy) in enumerate(((0, 0, 0), (1.2, 1, -1))): cv2.imwrite(VETRO, sul_vetro(disegnato(d, k), D, BED, a, dx, dy, 3)[0]); st = scansiona(n)
    ok('1 x 1: due passate, due fotogrammi, nessuna griglia', len(st['frames']) == 2 and st['griglia'] is None); api('allinea', nome=n, k=[]); aspetta(lambda: not json.load(urllib.request.urlopen(U + '/api/anim', timeout=60))['allinea']['fase']); st = tutto(n); x = [json.load(open(os.path.join(TMP, 'SCANS', 'animations', n, 'anim.json')))['frames'][i] for i in (0, 1)]; T = [(v.get('a', 0), v.get('x', 0), v.get('y', 0)) for v in x]
    P_ = []
    for v, t in zip(st['frames'], T):
        im = file_(n, v['f']); H, W = im.shape[:2]; M = np.array(RG.croci(im, D)); A = RG.gira(M - [(W - 1) / 2, (H - 1) / 2], t[0]) + np.array(t[1:]) * D / 25.4; P_.append(A[np.lexsort((A[:, 0], np.round(A[:, 1] / 50)))])
    e = float(np.hypot(*(P_[0] - P_[1]).T).max()); ok('  ALIGN li mette sulle quattro crocette', T[1] != (0, 0, 0) and e < 1, f'{e:.2f} px a {D} dpi, girato di {T[1][0]:.2f} gradi')
    # il comando
    b = tutto(n); r = api('foglio', c=2, r=5, forma='16:9'); ok('l\'anteprima: un PNG piccolo e la misura del fotogramma', r['ok'] and r['n'] == 10 and len(r['png']) < 60000 and not EXPORT(), (r['mm'], len(r['png'])))
    f = [api('foglio', c=3, r=4, crea=True) for _ in range(3)]; ok('il PDF nella cartella export, senza coprire niente e senza resti', [x['file'] for x in f] == ['SCN animation sheet 3x4 A4.pdf', 'SCN animation sheet 3x4 A4_2.pdf', 'SCN animation sheet 3x4 A4_3.pdf'] and [os.path.realpath(x['percorso']) for x in f] == [os.path.realpath(p) for p in (EXPORT()[0], *EXPORT()[1:])] and all(open(x['percorso'], 'rb').read() == F.pdf(F.disposizione()) for x in f), [x['file'] for x in f])
    ok('valori che non ci sono: un messaggio, nessun file', all(not (q := api('foglio', crea=True, **x))['ok'] and q['msg'] == 'This value cannot be used.' for x in ({'c': 7}, {'r': '4'}, {'carta': '../x'}, {'carta': []}, {'fogli': 1000}, {'forma': None})) and len(EXPORT()) == 3); ok('le animazioni non cambiano', {k: v for k, v in tutto(n).items() if k != 'rev'} == {k: v for k, v in b.items() if k != 'rev'})


FUORI = """()=>[...document.querySelectorAll('#anfo *')].filter(e=>e.offsetParent&&!['OPTION','SVG'].includes(e.tagName)).filter(e=>{ const r=e.getBoundingClientRect(), m=document.querySelector('#anfo .mbox').getBoundingClientRect(), t=[...e.childNodes].some(n=>n.nodeType===3&&n.nodeValue.trim());
  if(r.right>m.right+1||r.bottom>m.bottom+1||r.left<m.left-1) return true; if(e.classList.contains('cscroll')) return e.scrollHeight>e.clientHeight+1; return t&&e.id!=='anfoD'&&(e.scrollWidth>e.clientWidth+1&&getComputedStyle(e).display!=='inline'||e.scrollHeight>e.clientHeight+4&&e.clientHeight>0) }).map(e=>(e.id||e.className||e.tagName)+': '+e.textContent.slice(0,50))"""


def finestra():
    print('d. la finestra')
    try: from playwright.sync_api import sync_playwright
    except ImportError: print('  SALTATE: manca Playwright'); return
    P or su(); n = nuova('Finestra')
    with sync_playwright() as p:
        b = p.chromium.launch(); err = []
        def apri(l, w, h):
            pg = b.new_page(viewport={'width': w, 'height': h}); pg.on('pageerror', lambda e: err.append(str(e))); pg.on('console', lambda m: m.type == 'error' and err.append(m.text)); pg.add_init_script(f"localStorage.setItem('scn_lang','{l}');localStorage.setItem('scn_job','anim')"); pg.goto(U + '/'); pg.wait_for_timeout(3000); pg.keyboard.press('Escape'); pg.wait_for_timeout(300); err.clear(); return pg
        pg = apri('en', 1560, 980); T = '#anFoB button'; ok('animazione vuota: il tasto si vede', pg.is_visible(T)); q = pg.locator(T).bounding_box(); v = pg.locator('#anVista button').first.bounding_box(); ok('  alto come i suoi vicini, sulla stessa riga', abs(q['height'] - v['height']) < .6 and abs(q['y'] - v['y']) < .6, (q, v)); ok('  la finestra e\' chiusa', not pg.is_visible('#anfo'))
        SRC = lambda: pg.get_attribute('#anfoI', 'src'); VALE = lambda: [pg.input_value(f'#anfo [data-n={k}] input') for k in ('c', 'r', 'fogli')]
        def cambia(fa): s = SRC(); fa(); return bool(aspetta(lambda: SRC() != s and pg.evaluate("$('#anfoI').complete&&$('#anfoI').naturalWidth>500"), 10))
        ok('si apre, con l\'anteprima', cambia(lambda: pg.click(T)) and pg.is_visible('#anfo') and VALE() == ['3', '4', '1'], pg.inner_text('#anfoN')); pg.wait_for_timeout(300); SHOT and pg.screenshot(path=os.path.join(SHOT, 'pannello.png'))
        for cosa, fa, atteso in (('Letter', lambda: pg.click('#anfoC [data-v=Letter]'), None), ('16:9', lambda: pg.click('#anfoF [data-v="16:9"]'), None), ('colonne +', lambda: pg.click('#anfo [data-n=c] [data-d="1"]'), ['4', '4', '1']), ('righe -', lambda: pg.click('#anfo [data-n=r] [data-d="-1"]'), ['4', '3', '1']),
                                 ('fogli scritti', lambda: (pg.fill('#anfo [data-n=fogli] input', '12'), pg.keyboard.press('Enter')), ['4', '3', '12'])): ok(f'l\'anteprima cambia: {cosa}', cambia(fa) and (atteso is None or VALE() == atteso), pg.inner_text('#anfoN'))
        d = F.disposizione('Letter', 4, 3, '16:9', 12); ok('  dice quanti e quanto grandi', pg.inner_text('#anfoN') == '144 frames · ' + ' × '.join(f'{x:.1f}' for x in d['fotogrammi'][0][2:]) + ' mm each', pg.inner_text('#anfoN'))
        pg.fill('#anfo [data-n=c] input', '99'); pg.keyboard.press('Enter'); pg.wait_for_timeout(300); ok('oltre il limite: il limite', VALE()[0] == '6'); pg.focus('#anfo [data-n=c] input'); pg.keyboard.press('Escape'); ok('Esc in un campo: esce dal campo', pg.is_visible('#anfo')); era = EXPORT()
        pg.click('#anfoE'); ok('MAKE PDF: il file, e la riga col suo nome', bool(aspetta(lambda: 'saved' in pg.inner_text('#anfoM'), 15)) and set(EXPORT()) - set(era) == {p_ for p_ in EXPORT() if p_.endswith('SCN animation sheet 6x3 Letter.pdf')} and pg.inner_text('#anfoM') == 'saved: SCN animation sheet 6x3 Letter.pdf', pg.inner_text('#anfoM')); f = next(x for x in EXPORT() if '6x3' in x); ok('  dentro ci sono le scelte', open(f, 'rb').read() == F.pdf(F.disposizione('Letter', 6, 3, '16:9', 12)))
        pg.click('#anfoO'); ok('open folder: la cartella del PDF', bool(aspetta(lambda: os.path.exists(os.path.join(TMP, 'aperte.txt')), 10)) and os.path.realpath(open(os.path.join(TMP, 'aperte.txt')).read().strip()) == os.path.realpath(os.path.dirname(f)))
        B = pg.evaluate("[...document.querySelectorAll('#anfo *')].filter(e=>e.offsetParent&&parseFloat(getComputedStyle(e).borderTopLeftRadius)>0).length"); M = pg.evaluate("['#anfoC button','#anfoF button'].map(q=>[...document.querySelectorAll(q)].map(e=>{ const r=e.getBoundingClientRect(); return [r.width,r.height] }))"); ok('niente angoli tondi; i tasti di una riga sono uguali, anche quello scelto', B == 0 and pg.evaluate("[...document.querySelectorAll('#anfo input')].every(e=>getComputedStyle(e).borderTopWidth==='0px')") and all(max(x[i] for x in m) - min(x[i] for x in m) < 1 for m in M for i in (0, 1)), B)
        pg.keyboard.press('Escape'); ok('Esc chiude', not pg.is_visible('#anfo')); pg.click('#anVista [data-v=vetro]'); ok('sul vetro il tasto c\'e\'', pg.is_visible(T)); api('imposta', nome=n, griglia={'c': 2, 'r': 5, 'gx': 0, 'gy': 4, 'm': 2, 'v': 'righe', 'a': 0}, campo=[20, 20, 170, 250]); pg.wait_for_timeout(900); pg.click(T); ok('con una griglia parte dalle sue colonne e righe', bool(aspetta(lambda: VALE()[:2] == ['2', '5'], 5)), VALE()); pg.keyboard.press('Escape')
        api('apri', nome='Fogli'); pg.reload(); pg.wait_for_timeout(3000); pg.keyboard.press('Escape'); ok('con dei fotogrammi, fuori dal vetro: il tasto non c\'e\', la riga e\' quella di prima', pg.locator('#anStrip .anf').count() > 0 and not pg.is_visible(T)); pg.close()
        api('apri', nome=n)
        for l in ('en', 'it', 'fr', 'es', 'de'):
            pg = apri(l, 1280, 720); pg.click(T); aspetta(lambda: SRC(), 10); pg.wait_for_timeout(400); x = pg.evaluate(FUORI); pg.fill('#anfo [data-n=c] input', '1'); pg.keyboard.press('Enter'); pg.fill('#anfo [data-n=r] input', '1'); pg.keyboard.press('Enter'); pg.wait_for_timeout(500); x += pg.evaluate(FUORI); pg.click('#anfoE'); aspetta(lambda: '.pdf' in pg.inner_text('#anfoM'), 10); x += pg.evaluate(FUORI); m = pg.inner_text('#anfoM'); ok(f'{l}, 1280 x 720: niente tagliato', not x, x[:3] or m); SHOT and pg.screenshot(path=os.path.join(SHOT, f'pannello_{l}.png')); pg.close()
        ok('nessun errore nella pagina', not err, err[:3]); b.close()


try: tenta('riconosciuto', riconosciuto); tenta('server', dal_server); tenta('pdf', il_pdf); tenta('finestra', finestra)
finally:
    giu()
    if KO: print(open(os.path.join(TMP, 'srv.txt')).read()[-1500:] if os.path.exists(os.path.join(TMP, 'srv.txt')) else '')
    shutil.rmtree(TMP, ignore_errors=True)
print(f'{len(KO)} NON VANNO: ' + '; '.join(KO) if KO else 'TUTTO BENE'); raise SystemExit(1 if KO else 0)
