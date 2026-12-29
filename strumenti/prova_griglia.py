"""SCN - PROVA DELLA GRIGLIA: tanti fotogrammi su un foglio (5.34) (strumento di sviluppo, non serve per usare il programma).

Il foglio e' una scansione VERA (12 disegni a pennarello, 3 colonne x 4 righe, crocette e numeri stampati); quelli storti sono la stessa scansione girata. Lo
scanner e' finto: ogni passata e' un pezzo di quella immagine. Archivio provvisorio e server su una porta libera: quello di chi lancia la prova non si tocca.
  1. le crocette: 3 x 4 trovato, anche storto e anche dalla PREVIEW; senza crocette niente proposta
  2. le celle tengono ognuna il suo disegno, senza crocette, numeri e testata
  3. dal server: PREVIEW e SCAN FRAME propongono, la griglia fa 12 fotogrammi, UNDO, RESCAN, il foglio dopo appoggiato diverso, dividere un fotogramma, ALIGN, esportare
  4. la vista del vetro: l'ultima passata, anche dopo un riavvio
  5. la finestra (Playwright; se manca si salta)

  python strumenti/prova_griglia.py [foglio.png] [cartella per le schermate]        esce con 1 se una prova non passa"""
import sys, os, glob, io, json, shutil, socket, subprocess, tempfile, time, urllib.request, urllib.parse, urllib.error
from dove import PROG as ROOT
sys.dont_write_bytecode = True; KO = []
FOGLIO = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else '/tmp/griglia/foglio_3x4_vero.png'; SHOT = sys.argv[2] if len(sys.argv) > 2 else ''
if not os.path.isfile(FOGLIO): print('manca il foglio vero: ' + FOGLIO); raise SystemExit(1)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def tenta(cosa, fa):
    try: return fa()
    except Exception as e:
        import traceback; traceback.print_exc(); ok(cosa, False, f'{type(e).__name__}: {str(e)[:300]}')


TMP = tempfile.mkdtemp(prefix='scn_gri_')
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b != 'log.txt': shutil.copy(f, TMP)
    elif b in ('rullini', 'lingue', 'temi', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
os.chdir(TMP); sys.path.insert(0, TMP)
import numpy as np, cv2
import griglia as GR, animazione as AN
D = 150; VERO = cv2.imread(FOGLIO); VUOTO = cv2.imread('/tmp/demo/foto/vetro.png')


def storto(im, a, dx=0, dy=0):
    """la stessa scansione, girata (positivo = orario) e spostata"""
    h, w = im.shape[:2]; M = cv2.getRotationMatrix2D((w / 2, h / 2), -a, 1); M[:, 2] += (dx, dy); return cv2.warpAffine(im, M, (w, h), flags=cv2.INTER_LANCZOS4, borderValue=(250, 250, 250)) if a or dx or dy else im


def disegno(im): b, g, r = (im[..., i].astype(int) for i in range(3)); return (np.minimum(g, r) < 150) & (b - g > 25)              # il pennarello e' blu
def stampa(im): return (im.max(2) < 140) & (im.max(2).astype(int) - im.min(2) < 26)                                                     # crocette, numeri e testata sono grigi scuri


# i disegni del foglio, contati sulla scansione dentro riquadri presi a occhio (pixel a 150 dpi): x0, y0, x1, y1 dei quattro spicchi liberi da stampa
RIQ = [(x0, y0, x0 + 345, y1) for y0, y1 in ((100, 446), (494, 842), (887, 1234), (1280, 1630)) for x0 in (78, 445, 811)]
ATTESO = [int(disegno(VERO[y0:y1, x0:x1]).sum()) for x0, y0, x1, y1 in RIQ]


def celle_giuste(cc):
    """ogni cella ha l'inchiostro del suo disegno (entro il 3%), e niente di stampato"""
    n = [int(disegno(c).sum()) for c in cc]; p = [int(cv2.morphologyEx(stampa(c).astype(np.uint8), cv2.MORPH_OPEN, np.ones((1, 5), np.uint8)).sum()) + int(cv2.morphologyEx(stampa(c).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 1), np.uint8)).sum()) for c in cc]
    bordo = [int(sum(disegno(b).sum() for b in (c[:3], c[-3:], c[:, :3].swapaxes(0, 1), c[:, -3:].swapaxes(0, 1)))) for c in cc]
    return len(cc) == 12 and all(abs(a - b) <= .03 * b for a, b in zip(n, ATTESO)) and max(p) == 0 and max(bordo) == 0 and len({c.shape for c in cc}) == 1, f'inchiostro {min(a / b for a, b in zip(n, ATTESO)):.3f}..{max(a / b for a, b in zip(n, ATTESO)):.3f}, stampa {max(p)}, al bordo {max(bordo)}'


def taglia_tutte(im, dpi, t):
    m = GR.cella(t['campo'], t['g']); px = [int(v / 25.4 * dpi / 2) * 2 for v in m]; return [GR.taglia(im, dpi, q, m, px, (250, 250, 250))[0] for q in GR.posa(im, dpi, t['campo'], t['g'])[0]]


def crocette():
    print('1. le crocette, 2. le celle')
    ok('il foglio di controllo: 12 disegni e la stampa si vedono', min(ATTESO) > 5000 and int(stampa(VERO).sum()) > 1500, ATTESO); prime = None
    for a in (0, 1, -1, 3, -3):
        im = storto(VERO, a); t0 = time.time(); t = GR.trova(im, D); t0 = time.time() - t0
        ok(f'{a:+d} gradi: 3 x 4', not t['perche'] and (t['g']['c'], t['g']['r']) == (3, 4), t['perche'] or f"{t['g']['a']:+.2f} gradi, {t['n']} angoli, {t0:.2f} s")
        if t['perche']: continue
        prime = prime or t; ok('  l\'angolo misurato e\' quello', abs(t['g']['a'] - prime['g']['a'] - a) < .05, round(t['g']['a'] - prime['g']['a'], 3)); c = taglia_tutte(im, D, t); ok('  ogni cella il suo disegno, dritto, senza stampa', *celle_giuste(c))
        if a == 0: base = c
        else: ok('  il disegno sta nello stesso punto del foglio dritto', all(abs(cv2.phaseCorrelate(np.float32(p.mean(2)), np.float32(q.mean(2)))[0][i]) < .6 for p, q in zip(base, c) for i in (0, 1)))
    for d in (100, 75, 300):
        q = cv2.resize(VERO, None, fx=d / D, fy=d / D, interpolation=cv2.INTER_AREA if d < D else cv2.INTER_CUBIC); t = GR.trova(q, d); ok(f'a {d} dpi: 3 x 4', not t['perche'] and (t['g']['c'], t['g']['r']) == (3, 4), t['perche'])
    pulito = VERO.copy(); pulito[stampa(VERO) | (cv2.dilate(stampa(VERO).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)] = 250; t = GR.trova(pulito, D); ok('lo stesso foglio senza la stampa: 3 x 4 dai disegni', not t['perche'] and t.get('come') == 'disegni' and (t['g']['c'], t['g']['r']) == (3, 4), t['perche'] or t.get('come'))          # (5.34) prima, senza crocette, niente
    ok('mezzo foglio, una fila di crocette sola: niente proposta', bool(GR.trova(VERO[380:480], D)['perche']), GR.trova(VERO[380:480], D)['perche'])
    F = [f for f in sorted(glob.glob('/tmp/demo/foto/*.png')) if os.path.isfile(f)]; ok('fotografie e fogli veri senza crocette: niente proposta', all(GR.trova(cv2.imread(f), 100 if 'vetro' in f else 600)['perche'] for f in F), len(F))
    g = {'c': 3, 'r': 4, 'gx': 0, 'gy': 0, 'm': 0, 'v': 'righe', 'a': 0}; ok('l\'ordine: righe o colonne', GR.ordine(g)[:4] == [(0, 0), (1, 0), (2, 0), (0, 1)] and GR.ordine(dict(g, v='colonne'))[:5] == [(0, 0), (0, 1), (0, 2), (0, 3), (1, 0)])
    im = np.random.default_rng(1).integers(0, 255, (600, 600, 3), np.uint8); ok('dritto e a misura: i pixel della passata, senza ricampionare', np.array_equal(GR.taglia(im, 150, (50.8, 50.8, 0.0), (33.87, 33.87), [200, 200], (0, 0, 0))[0], im[200:400, 200:400]))
    if SHOT: os.makedirs(SHOT, exist_ok=True); cv2.imwrite(os.path.join(SHOT, 'celle.png'), np.vstack([np.hstack([cv2.copyMakeBorder(x, 3, 3, 3, 3, 0, value=(40, 40, 230)) for x in base[i:i + 3]]) for i in (0, 3, 6, 9)]))


# ---------------------------------------------------------------- il server, con uno scanner finto
s_ = socket.socket(); s_.bind(('127.0.0.1', 0)); PORTA = s_.getsockname()[1]; s_.close(); U = f'http://127.0.0.1:{PORTA}'; VETRO = os.path.join(TMP, 'vetro_finto.png')
AVVIO = f"""import sys,os
os.chdir({TMP!r}); sys.path.insert(0,{TMP!r}); s=open('server.py',encoding='utf-8').read()
for a,b in (('_probe = probe_ports()','_probe = {{}}'),('def watchdog():','def watchdog():\\n    return'),('PORT = 8765','PORT = {PORTA}'),('core.CUTPOOL.start()','pass'),('flush_reports()), daemon=True).start()','None), daemon=True).start()'),
            ('check_update()), daemon=True).start()','None), daemon=True).start()'),('core.ocr.ensure(core.log_line), core.engine.ensure_orient_model(core.log_line)','None, None')):
    assert a in s,a
    s=s.replace(a,b)
import cv2, core
def finta(w, dpi, x=0., y=0., ww=0., h=0., path=None, color=True, backend=None):
    im=cv2.imread({VETRO!r}); im=im if dpi==150 else cv2.resize(im,None,fx=dpi/150,fy=dpi/150,interpolation=cv2.INTER_AREA if dpi<150 else cv2.INTER_CUBIC)
    open({os.path.join(TMP, 'passate.txt')!r},'a').write(repr((dpi,x,y,ww,h))+chr(10)); return im[round(y*dpi):round((y+h)*dpi),round(x*dpi):round((x+ww)*dpi)].copy() if ww else im
core.Worker.scan=finta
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
    print(open(os.path.join(TMP, 'srv.txt')).read()[-3000:]); raise SystemExit(1)
def giu(): P and (P.terminate(), P.wait())
def api(action, **k): return json.load(urllib.request.urlopen(urllib.request.Request(U + '/api/anim', json.dumps(dict(k, action=action)).encode(), {'Content-Type': 'application/json'}), timeout=120))
def nuova(nome): n = api('nuova', nome=nome)['anim']['nome']; api('imposta', nome=n, dpi=150); return n             # (5.34) i dpi dei fogli veri, scelti: una griglia nuova, da sola, prende il passo migliore dello scanner (prova_risoluzione_anim.py)
def tutto(n=None): return json.load(urllib.request.urlopen(U + '/api/anim' + (f'?nome={urllib.parse.quote(n)}' if n is not None else ''), timeout=60))
def vetro(n, **k):
    try: return cv2.imdecode(np.frombuffer(urllib.request.urlopen(U + '/anim_glass.jpg?' + urllib.parse.urlencode(dict(k, nome=n)), timeout=60).read(), np.uint8), 1)
    except urllib.error.HTTPError as e: return e.code
def aspetta(fa, t=90):
    t0 = time.time()
    while time.time() - t0 < t:
        r = fa()
        if r: return r
        time.sleep(.1)
def fermo(): time.sleep(.3); return aspetta(lambda: not json.load(urllib.request.urlopen(U + '/api/state', timeout=30))['busy'])
K = lambda st: [x['k'] for x in st['frames']]; FF = lambda st: [x['f'].split('_')[0] for x in st['frames']]


def posa_foglio(im): cv2.imwrite(VETRO, im)
def scansiona(n, **k): r = api('scansiona', nome=n, **k); assert r['ok'], r; fermo(); return tutto(n)['anim']
def file_(n, f): return cv2.imread(next(p for p in (os.path.join(TMP, 'SCANS', 'animations', n, x, f + '.png') for x in ('frames', 'removed')) if os.path.exists(p)))


def dal_server():
    print('3. dal server (scanner finto, foglio vero)'); posa_foglio(VERO); su(); n = nuova('Logo')
    st = tutto(n)['anim']; ok('niente ancora: nessun vetro da mostrare', st['gv'] == '' and vetro(n) == 404 and st['griglia'] is None)
    st = scansiona(n); ok('SCAN FRAME di un\'animazione nuova: il foglio e\' gia\' 12 fotogrammi, senza premere niente', len(st['frames']) == 12 and st['griglia'] and (st['griglia']['c'], st['griglia']['r']) == (3, 4) and st['indietro'] == 'split', len(st['frames'])); ok('ognuno il suo disegno', *celle_giuste([file_(n, f) for f in FF(st)]))
    st = api('annulla', nome=n)['anim']; ok('un UNDO solo: il foglio intero, un fotogramma, e SCN non lo ridivide', len(st['frames']) == 1 and st['griglia'] is None and not st['cerca'] and api('riconosci', nome=n)['proposta'] is None and len(tutto(n)['anim']['frames']) == 1)
    f0 = FF(st)[0]; ok('senza griglia: un fotogramma, il vetro intero, i pixel della passata', len(st['frames']) == 1 and np.array_equal(file_(n, f0), VERO) and (st['w'], st['h']) == (1276, 1756) and st['griglia'] is None, (st['w'], st['h']))
    v = vetro(n); ok('dopo SCAN FRAME la vista del vetro mostra la passata', st['gv'] != '' and v.shape == VERO.shape and float(np.abs(v.astype(int) - VERO).mean()) < 3, st['gmm'])
    p = api('trova', nome=n, voce=K(st)[0])['proposta']; ok('la proposta per quel fotogramma: 3 x 4', p['g'] and (p['g']['c'], p['g']['r']) == (3, 4) and tutto(n)['anim']['griglia'] is None, 'e intanto niente e\' cambiato')
    prima = tutto(n)['anim']; api('tieni', nome=n, k=K(prima), v=2); r = api('dividi', nome=n, voce=K(prima)[0], griglia=p['g'], campo=p['campo']); s2 = r['anim']; cc = [file_(n, f) for f in FF(s2)]
    ok('diviso: 12 fotogrammi al suo posto, tutti uguali di misura, con la sua tenuta', r['ok'] and len(cc) == 12 and s2['w'] == cc[0].shape[1] and s2['h'] == cc[0].shape[0] and {x['t'] for x in s2['frames']} == {2} and K(s2) == r['nuovi'], (s2['w'], s2['h'])); ok('ognuno il suo disegno, nell\'ordine del foglio', *celle_giuste(cc))
    ok('la griglia resta per il prossimo foglio', (s2['griglia']['c'], s2['griglia']['r'], s2['px']) == (3, 4, [s2['w'], s2['h']])); ok('la scansione intera resta su disco', np.array_equal(file_(n, f0), VERO))
    s3 = api('annulla', nome=n)['anim']; ok('UNDO: il foglio intero, con la misura di prima', FF(s3) == [f0] and (s3['w'], s3['h'], s3['px'], s3['griglia']) == (1276, 1756, None, None)); s3 = api('rifai', nome=n)['anim']; ok('REDO: di nuovo 12', FF(s3) == FF(s2) and s3['w'] == s2['w'] and s3['griglia'] == s2['griglia'])
    ok('i contorni arrivano, come per ogni fotogramma', bool(aspetta(lambda: tutto(n)['anim']['mancano'] == 0, 180))); al = [cv2.imread(os.path.join(TMP, 'SCANS', 'animations', n, 'matte', f + '.png'), 0) for f in FF(s3)]; q = [float((a > 127).sum()) / b for a, b in zip(al, ATTESO)]; ok('e tengono i disegni', all(.9 < x < 1.6 for x in q), [round(x, 2) for x in q])
    r = api('allinea', nome=n, k=[]); aspetta(lambda: not tutto()['allinea']['fase']); z = tutto()['allinea']; ok('ALIGN: le celle sono gia\' a registro, restano dove sono e lo dice', z['ok'] and z['mossi'] == 0 and z['griglia'] == 12 and tutto(n)['anim']['frames'] == s3['frames'], z)

    # il foglio dopo: appoggiato un poco diverso
    im2 = storto(VERO, 1.6, 9, -6); posa_foglio(im2); ultimo = K(s3)[-1]; s4 = scansiona(n, dopo=ultimo); nuovi = [file_(n, f) for f in FF(s4)[12:]]
    ok('SCAN FRAME con la griglia: altri 12, dopo i primi', len(s4['frames']) == 24 and K(s4)[:12] == K(s3) and s4['indietro'] == 'scan'); ok('il foglio era storto e spostato: la griglia lo segue', *celle_giuste(nuovi)); ok('i disegni nello stesso punto del primo foglio', all(abs(v) < .6 for p, q in zip(cc, nuovi) for v in cv2.phaseCorrelate(np.float32(p.mean(2)), np.float32(q.mean(2)))[0]))
    ok('il rettangolo si vede dove sono state tagliate', abs(s4['griglia']['a'] - s3['griglia']['a'] - 1.6) < .05, s4['griglia']['a'])

    s5 = api('annulla', nome=n)['anim']; ok('UNDO: via tutti e 12 insieme', s5['frames'] == s3['frames']); s5 = api('rifai', nome=n)['anim']; ok('REDO', FF(s5) == FF(s4))
    # RESCAN
    posa_foglio(VERO); via = K(s5)[13]; api('togli', nome=n, k=[via]); api('tieni', nome=n, k=[K(s5)[12]], v=5); a0 = tutto(n)['anim']; s6 = scansiona(n, al_posto=K(s5)[15]); ok('RESCAN di una cella: rifa\' quelle dello stesso foglio, al loro posto; quella cancellata resta cancellata', K(s6) == K(a0) and FF(s6)[:12] == FF(a0)[:12] and not set(FF(s6)[12:]) & set(FF(a0)) and len(s6['frames']) == 23 and s6['frames'][12]['t'] == 5)
    c6 = [file_(n, f) for f in FF(s6)[12:]]; ok('ognuna la sua cella', all(np.abs(a.astype(int) - b).mean() < 1.5 for a, b in zip(c6, cc[:1] + cc[2:])), [round(float(np.abs(a.astype(int) - b).mean()), 2) for a, b in zip(c6, cc[:1] + cc[2:])]); s7 = api('annulla', nome=n)['anim']; ok('UNDO del RESCAN', s7['frames'] == a0['frames'])
    # dopo: come tutti i fotogrammi
    k = K(s7); s8 = api('ordina', nome=n, k=k[::-1])['anim']; ok('si riordinano', K(s8) == k[::-1]); api('annulla', nome=n); s8 = api('sposta', nome=n, k=[k[3]], dx=5, dy=0)['anim']; ok('si spostano, e tornano', s8['file'][s8['frames'][3]['f']]['mosso'] and not api('dritti', nome=n, k=[k[3]])['anim']['file'][s8['frames'][3]['f'].split('_')[0]]['mosso'])
    api('togli', nome=n, k=k[12:]); aspetta(lambda: tutto(n)['anim']['mancano'] == 0 and tutto()['formati'] is not None, 120); api('imposta', nome=n, esp={'fmts': ['gif'], 'lato': 0}); r = api('esporta', nome=n); aspetta(lambda: not tutto()['esporta']['fase'], 120); e = tutto()['esporta']
    from PIL import Image
    g = Image.open(os.path.join(TMP, 'SCANS', 'export', e['file'])) if e['file'] else None; ok('esportata: una GIF di 12 fotogrammi alla misura di una cella', g is not None and g.n_frames == 12 and g.size == (s2['w'], s2['h']), e['msg'] or g and g.size)
    # una griglia a mano, le misure
    m = nuova('A mano'); ok('griglia_su dei valori strani: rifiutati', all(not api('imposta', nome=m, griglia=g)['ok'] for g in ('x', {'c': 0, 'r': 2}, {'c': 1, 'r': 1}, {'c': 99, 'r': 2}, {'c': 2.5, 'r': 2}, {'c': 2, 'r': 2, 'gx': -4}, {'c': 2, 'r': 2, 'm': 200}, {'c': 20, 'r': 20})))
    s = api('imposta', nome=m, griglia={'c': 2, 'r': 3, 'gx': 4, 'gy': 6, 'm': 1, 'v': 'colonne'}, campo=[10, 20, 180, 240])['anim']; ok('il rettangolo e\' libero, il fotogramma e\' la cella a 150 dpi', s['campo'] == [10, 20, 180, 240] and s['px'] == [int(v / 25.4 * 150 / 2) * 2 for v in (86, 74)], s['px'])
    posa_foglio(storto(VERO, 0)); s = scansiona(m); ok('a mano: 6 fotogrammi, senza ricampionare, dall\'alto in basso', len(s['frames']) == 6 and np.array_equal(file_(m, FF(s)[1]), VERO[(y := round((20 + 76 + 6 + 1 + 37) / 25.4 * 150 - .5 - (s['h'] - 1) / 2)):y + s['h'], (x := round((10 + 1 + 43) / 25.4 * 150 - .5 - (s['w'] - 1) / 2)):x + s['w']]))
    s = api('imposta', nome=m, px=[1080, 1080])['anim']; w, h = GR.cella(s['campo'], s['griglia']); ok('misura scritta: le celle ne prendono le proporzioni, il passo resta', s['px'] == [1080, 1080] and abs(w - h) < .02 and abs(w - 74) < .02, (round(w, 2), round(h, 2))); s = scansiona(m); ok('e la passata sale ai dpi che servono (qui 400)', eval(open(os.path.join(TMP, 'passate.txt')).read().splitlines()[-1])[0] == 400 and s['w'] == 1080 and file_(m, FF(s)[-1]).shape == (1080, 1080, 3))
    s = api('imposta', nome=m, griglia=None)['anim']; ok('1 x 1: torna il vetro intero di prima', (s['px'], s['griglia'], s['campo']) == (None, None, [0, 0, *s['vetro']])); posa_foglio(VUOTO)
    q = nuova('Senza'); scansiona(q); p = api('trova', nome=q)['proposta']; ok('un vetro senza crocette: nessuna proposta', p['g'] is None)
    # il campo di sempre
    c = nuova('Campo'); posa_foglio(VERO); api('imposta', nome=c, px=[640, 480], campo=[20, 30, 100, 75]); s = scansiona(c); v = vetro(c); ok('col campo di sempre il fotogramma e\' uno, e il vetro mostra solo quel pezzo', len(s['frames']) == 1 and file_(c, FF(s)[0]).shape == (480, 640, 3) and v[300, 400].min() > 200 and v[1500, 400].max() < 50)
    r = api('anteprima', nome=c); fermo(); v = vetro(c); ok('PREVIEW: tutto il vetro', v[1000, 50].min() > 150)

    # con FOLDER: la scansione e' un file nella cartella inbox
    w = nuova('Cartella'); api('scheda', on=True); urllib.request.urlopen(urllib.request.Request(U + '/api/scanner', b'{"backend":"cartella","name":"FOLDER"}', {'Content-Type': 'application/json'})); inbox = os.path.join(TMP, 'SCANS', 'inbox'); os.makedirs(inbox, exist_ok=True)
    def arriva(im, f):
        b = io.BytesIO(); Image.fromarray(im[..., ::-1]).save(b, 'PNG', dpi=(150, 150)); open(os.path.join(inbox, f), 'wb').write(b.getvalue()); r = api('scansiona', nome=w); time.sleep(.5); fermo(); return r
    r = arriva(VERO, 'uno.png'); s = tutto(w)['anim']; ok('FOLDER: il primo file e\' un foglio: 12 fotogrammi da soli, il vetro lo mostra, la griglia resta', r['ok'] and len(s['frames']) == 12 and s['gv'] and s['griglia'] and s['griglia']['c'] == 3 and len(r['nuovi']) == 12, r.get('msg')); ok('ognuno il suo disegno', *celle_giuste([file_(w, f) for f in FF(s)]))
    r = arriva(storto(VERO, 1), 'due.png'); s = tutto(w)['anim']; ok('FOLDER con la griglia: il file dopo fa 12 fotogrammi', len(s['frames']) == 24, r.get('msg')); ok('ognuno il suo disegno', *celle_giuste([file_(w, f) for f in FF(s)[12:]])); urllib.request.urlopen(urllib.request.Request(U + '/api/scanner', b'{"backend":"wia","name":"finto"}', {'Content-Type': 'application/json'}))

    da_solo(); print('4. dopo un riavvio'); g1 = tutto(n)['anim']['gv']; api('apri', nome=n); giu(); su(); t = tutto(); v = vetro(n); ok('l\'ultimo foglio c\'e\' ancora, con la sua griglia', t['anim']['nome'] == n and t['anim']['gv'] == g1 and v.shape[:2] == VERO.shape[:2] and t['anim']['griglia']['c'] == 3)
    os.remove(os.path.join(TMP, 'SCANS', 'animations', 'Senza', 'glass.jpg')); s = tutto('Senza')['anim']; ok('un\'animazione di prima (senza glass.jpg): la sua ultima scansione intera', s['gv'].startswith('f') and not isinstance(vetro('Senza'), int))


def da_solo():
    print('3b. il riconoscimento da solo'); griglia = lambda s: s['griglia'] and (s['griglia']['c'], s['griglia']['r'])
    def anteprima(n): r = api('anteprima', nome=n); assert r['ok'], r; fermo(); return tutto(n)['anim']
    # (a) PREVIEW
    posa_foglio(VERO); n = nuova('Sola'); s = anteprima(n); ok('(a) PREVIEW di un\'animazione vuota: la griglia c\'e\' gia\'', griglia(s) == (3, 4) and not s['frames'], griglia(s)); c0 = s['campo']; s = scansiona(n); ok('  e SCAN FRAME fa 12 fotogrammi, un passo solo', len(s['frames']) == 12 and s['indietro'] == 'scan'); ok('  ognuno il suo disegno', *celle_giuste([file_(n, f) for f in FF(s)]))
    s = api('imposta', nome=n, griglia=None)['anim']; ok('tolta a mano: su questa immagine non torna', s['griglia'] is None and not s['cerca'] and api('riconosci', nome=n)['anim']['griglia'] is None); s = anteprima(n); ok('ci sono solo celle, vetro nuovo: di nuovo da sola', griglia(s) == (3, 4))
    # una griglia messa a mano
    m = nuova('Mia'); g = {'c': 2, 'r': 2, 'gx': 0, 'gy': 0, 'm': 0, 'v': 'righe'}; api('imposta', nome=m, griglia=g, campo=[10, 10, 180, 240]); s = anteprima(m); ok('una griglia messa a mano non si tocca', griglia(s) == (2, 2) and s['campo'] == [10, 10, 180, 240] and api('riconosci', nome=m)['proposta'] is None)
    m = nuova('Campo mio'); api('imposta', nome=m, px=[900, 1200], campo=[10, 10, 90, 120]); s = anteprima(m); ok('un campo messo a mano nemmeno: solo la proposta', s['griglia'] is None and s['campo'] == [10, 10, 90, 120] and s['cerca'] and api('riconosci', nome=m)['proposta']['g']['c'] == 3)
    # il rifiuto
    q = nuova('Rifiuto'); anteprima(q); api('imposta', nome=q, griglia=None, griglia_no=True); s = anteprima(q); ok('one frame only: non la mette piu\'', s['griglia'] is None and not s['cerca'] and s['px'] is None); s = scansiona(q); ok('  e la passata resta un fotogramma, i suoi pixel', len(s['frames']) == 1 and np.array_equal(file_(q, FF(s)[0]), VERO))
    # stop motion normale
    v = nuova('Normale'); posa_foglio(VUOTO); s = scansiona(v); ok('un vetro senza griglia: un fotogramma, uguale alla passata', len(s['frames']) == 1 and np.array_equal(file_(v, FF(s)[0]), VUOTO) and not s['cerca']); posa_foglio(VERO); s = scansiona(v); ok('con altri fotogrammi: solo la proposta', len(s['frames']) == 2 and s['griglia'] is None and s['cerca'] and api('riconosci', nome=v)['proposta']['da'] == K(s)[1] and len(tutto(v)['anim']['frames']) == 2); s = scansiona(v, al_posto=K(s)[0]); ok('RESCAN: nemmeno', len(s['frames']) == 2 and s['griglia'] is None)
    # dentro un rettangolo
    s = tutto(q)['anim']; p = api('trova', nome=q, zona=[c0[0] - 4, c0[1] - 4, c0[2] + 8, c0[3] + 8])['proposta']; ok('dentro un rettangolo largo: la stessa griglia, allo stesso posto', p['g'] and all(abs(a - b) < .3 for a, b in zip(p['campo'], c0)) and all(abs(a - b) < .3 for a, b in zip(p['g']['rif']['campo'], c0)), p['campo'])
    p = api('trova', nome=q, zona=[c0[0], c0[1] + c0[3] / 2, c0[2], c0[3] / 2 + 2])['proposta']; ok('attorno a due righe: 3 x 2, al suo posto', p['g'] and (p['g']['c'], p['g']['r']) == (3, 2) and abs(p['campo'][0] - c0[0]) < 1.5 and abs(p['campo'][1] + p['campo'][3] - c0[1] - c0[3]) < 1.5, (p['campo'], c0)); p = api('trova', nome=q, zona=[30, 30, 30, 30])['proposta']; ok('attorno a un disegno solo: niente', p['g'] is None)
    # (d) l'animazione com'era prima: un fotogramma col foglio intero, e il vetro mai guardato
    z = nuova('Vecchia'); d = os.path.join(TMP, 'SCANS', 'animations', z); j = json.load(open('/tmp/griglia/anim.json')) if os.path.exists('/tmp/griglia/anim.json') else None
    if j: os.makedirs(os.path.join(d, 'frames'), exist_ok=True); cv2.imwrite(os.path.join(d, 'frames', '0001.png'), VERO[:1755]); json.dump(j, open(os.path.join(d, 'anim.json'), 'w')); s = tutto(z)['anim']; r = api('riconosci', nome=z); ok('(d) la sua animazione di prima: la proposta per quel fotogramma, senza dividerlo da soli', s['cerca'] and r['proposta']['g']['c'] == 3 and r['proposta']['da'] == 1 and len(r['anim']['frames']) == 1)
    e = nuova('Chiusa'); d = os.path.join(TMP, 'SCANS', 'animations', e); b = io.BytesIO(); from PIL import Image
    Image.fromarray(VERO[..., ::-1]).save(b, 'JPEG', quality=88, comment=json.dumps({'mm': [216.07, 297.35], 'pezzo': False}).encode()); open(os.path.join(d, 'glass.jpg'), 'wb').write(b.getvalue()); s = tutto(e)['anim']; r = api('riconosci', nome=e); ok('(d) vuota, con un vetro mai guardato: la griglia si mette', s['cerca'] and r['proposta']['fatto'] == 'messa' and griglia(r['anim']) == (3, 4))


def finestra():
    print('5. la finestra')
    try: from playwright.sync_api import sync_playwright
    except ImportError: print('  SALTATE: manca Playwright'); return
    posa_foglio(VERO); n = nuova('Finestra')
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1600, 'height': 940}); err = []; pg.on('pageerror', lambda e: err.append(str(e)))
        foto = lambda nome: SHOT and pg.screenshot(path=os.path.join(SHOT, nome + '.png'))
        pg.add_init_script("localStorage.setItem('scn_lang','en');localStorage.setItem('scn_job','anim');localStorage.setItem('scnLang','en')"); pg.goto(U + '/'); pg.wait_for_timeout(3500); pg.keyboard.press('Escape'); pg.wait_for_timeout(400)
        if not pg.evaluate("document.body.classList.contains('anim')"): pg.click('[data-j=anim]')
        pg.click('#anVista [data-v=vetro]'); pg.wait_for_timeout(500); t = pg.inner_text('#anGn'); ok('vetro vuoto: una riga dice a che serve e che cosa premere', 'which part of the glass becomes the frame' in t and 'PREVIEW' in t, t.replace('\n', ' ')); foto('1_vetro_vuoto')
        pg.click('#kScan'); ok('SCAN FRAME: 12 fotogrammi da soli, e la riga che lo dice', bool(aspetta(lambda: pg.is_visible('#anBarK'), 40)) and pg.inner_text('#anBarN') == 'This sheet became 12 frames' and len(tutto(n)['anim']['frames']) == 12, pg.inner_text('#anBarN')); pg.wait_for_timeout(900); foto('2_divisa_da_sola'); ok('  lo dice anche lo schermo in alto', '12 frames added' in pg.inner_text('body')); ok('  con undo e keep it as one frame', pg.is_visible('#anBarU') and pg.inner_text('#anBarK').lower() == 'keep it as one frame')
        pg.click('#anBarU'); aspetta(lambda: len(tutto(n)['anim']['frames']) == 1, 20); pg.wait_for_timeout(500); ok('undo: il foglio intero', len(tutto(n)['anim']['frames']) == 1); pg.click('#anVista [data-v=vetro]'); pg.wait_for_timeout(900); ok('e il vetro non insiste', not pg.is_visible('#anPb') and 'one frame: the whole glass' in pg.inner_text('#anGt'), pg.inner_text('#anGt')); pg.click('#anUndo'); aspetta(lambda: not tutto(n)['anim']['frames'], 10)
        pg.click('#kScan'); aspetta(lambda: pg.is_visible('#anBarK'), 40); pg.wait_for_timeout(500); pg.click('#anBarK'); aspetta(lambda: len(tutto(n)['anim']['frames']) == 1, 20); pg.wait_for_timeout(900); pg.click('#kScan'); fermo(); pg.wait_for_timeout(1500); ok('keep it as one frame: anche la passata dopo resta una', len(tutto(n)['anim']['frames']) == 2 and not pg.is_visible('#anPb')); pg.click('#anUndo'); pg.wait_for_timeout(700)
        # un'animazione normale: la proposta di sempre
        n = nuova('Normale 2'); posa_foglio(VUOTO); scansiona(n); posa_foglio(VERO); pg.reload(); pg.wait_for_timeout(3000); pg.keyboard.press('Escape'); pg.click('#kScan')
        ok('altri fotogrammi: il vetro con la proposta', bool(aspetta(lambda: pg.is_visible('#anPb'), 30)) and bool(aspetta(lambda: pg.evaluate("$('#anGi').complete"), 10)) and '12 frames found on this sheet: 3 × 4' in pg.inner_text('#anPbN') and pg.locator('#anGs text').count() == 12 and pg.evaluate("$('#anGi').naturalWidth") == 1276, pg.inner_text('#anPbN')); pg.wait_for_timeout(700); foto('2_vetro_proposta')
        ok('finche\' non si dice di si\' il fotogramma e\' uno', len(tutto(n)['anim']['frames']) == 2 and tutto(n)['anim']['griglia'] is None); ok('il tasto dice che cosa fa', pg.inner_text('#anPbY').lower() == 'split into 12 frames')
        # si puo' cambiare prima di dire di si'
        pg.click('.angs[data-g=c] [data-d="1"]'); pg.wait_for_timeout(200); ok('la proposta si cambia: 4 colonne, 16 celle', pg.locator('#anGs text').count() == 16 and '16' in pg.inner_text('#anPbY')); pg.click('#anGf button'); pg.wait_for_timeout(1200); ok('find the grid: di nuovo 3 x 4', pg.locator('#anGs text').count() == 12)
        pg.click('#anPbNo'); pg.wait_for_timeout(700); ok('keep one frame: resta uno, e si torna all\'animazione', len(tutto(n)['anim']['frames']) == 2 and pg.evaluate("!$('#anStage').classList.contains('vetro')")); foto('3_tasto_split'); api('togli', nome=n, k=[K(tutto(n)['anim'])[0]]); pg.wait_for_timeout(700)
        pg.click('#anSel [data-a=dividi]'); aspetta(lambda: pg.is_visible('#anPb'), 20); pg.click('#anPbY'); aspetta(lambda: len(tutto(n)['anim']['frames']) == 12, 30); pg.wait_for_timeout(1000); ok('split sheet: 12 fotogrammi nella pellicola', pg.locator('#anStrip .anf').count() == 12, pg.inner_text('#anBarN'))
        aspetta(lambda: tutto(n)['anim']['mancano'] == 0, 120); pg.wait_for_timeout(1500); ok('misura della cella in Resolution', pg.input_value('#anW') == str(tutto(n)['anim']['w'])); ok('SCAN FRAME dice quanti ne fara\'', '12 frames' in pg.inner_text('#kScanSub'), pg.inner_text('#kScanSub')); foto('4_dodici_fotogrammi')
        pg.keyboard.press('Space'); pg.wait_for_timeout(1500); a = pg.inner_text('#anCnt'); pg.wait_for_timeout(260); ok('PLAY va', a != pg.inner_text('#anCnt')); pg.keyboard.press('Space')
        pg.click('#anSel [data-a=allinea]'); pg.wait_for_timeout(1200); ok('ALIGN lo dice', 'already in place' in pg.inner_text('#anBarN'), pg.inner_text('#anBarN'))
        pg.click('#anVista [data-v=vetro]'); pg.wait_for_timeout(700); foto('5_vetro_griglia'); c0 = tutto(n)['anim']['campo']; q = pg.locator('#anC [data-h=e]').bounding_box(); pg.mouse.move(q['x'] + 5, q['y'] + 5); pg.mouse.down(); pg.mouse.move(q['x'] - 40, q['y'] + 5, steps=5); pg.mouse.up(); pg.wait_for_timeout(1300); c1 = tutto(n)['anim']['campo']; px = tutto(n)['anim']['px']; w, h = GR.cella(c1, tutto(n)['anim']['griglia']); ok('un lato tirato con dei fotogrammi gia\' tagliati: resta dov\'e\' lasciato, il fotogramma non cambia misura e l\'altezza lo segue', c1[2] < c0[2] - 5 and abs(c1[0] - c0[0]) < .01 and c1[3] < c0[3] - 5 and px == [tutto(n)['anim']['w'], tutto(n)['anim']['h']] == [340, 340] and abs(w / h - 1) < .01, ([round(v) for v in c0], [round(v) for v in c1], px))
        pg.click('#anGf button'); pg.wait_for_timeout(1500); ok('find the grid lo rimette', abs(tutto(n)['anim']['campo'][2] - c0[2]) < .2); posa_foglio(storto(VERO, -1.5)); pg.click('#kScan'); ok('il secondo foglio: altri 12', bool(aspetta(lambda: len(tutto(n)['anim']['frames']) == 24, 40))); pg.wait_for_timeout(1000); ok('il messaggio', '12 frames added' in pg.inner_text('body')); foto('6_secondo_foglio')
        pg.click('#anUndo'); pg.wait_for_timeout(900); ok('UNDO: via insieme', len(tutto(n)['anim']['frames']) == 12)
        # le colonne a mano da un'animazione nuova, e 1 x 1
        m = nuova('Mano'); pg.reload(); pg.wait_for_timeout(3000); pg.keyboard.press('Escape'); pg.click('#anVista [data-v=vetro]'); pg.click('.angs[data-g=c] [data-d="1"]'); pg.click('.angs[data-g=r] [data-d="1"]'); pg.wait_for_timeout(1000); s = tutto(m)['anim']; ok('2 x 2 a mano', s['griglia'] and (s['griglia']['c'], s['griglia']['r']) == (2, 2), s['px']); pg.click('.angs[data-g=c] [data-d="-1"]'); pg.click('.angs[data-g=r] [data-d="-1"]'); pg.wait_for_timeout(1000); s = tutto(m)['anim']; ok('1 x 1: come sempre', s['griglia'] is None and s['px'] is None)
        pg.click('#kPrev'); ok('PREVIEW: la griglia gia\' sul vetro, e la riga', bool(aspetta(lambda: pg.is_visible('#anBarK'), 30)) and pg.inner_text('#anBarN') == '12 frames found on this sheet: 3 × 4' and pg.locator('#anGs text').count() == 12 and '12 frames' in pg.inner_text('#kScanSub'), pg.inner_text('#kScanSub')); pg.wait_for_timeout(500); foto('7_preview_da_sola')
        ok('more si apre da solo: gap e inset contano', pg.is_visible('.angs[data-g=gy]') and pg.evaluate("$('#anGm button').classList.contains('on')")); pg.click('#anBarK'); pg.wait_for_timeout(900); ok('one frame only: il vetro intero', tutto(m)['anim']['griglia'] is None and 'one frame: the whole glass' in pg.inner_text('#anGt') and not pg.is_visible('#anGs'), (pg.inner_text('#anGt'), tutto(m)['anim']['griglia']))
        ok('more chiuso: gli spazi non si vedono', not pg.is_visible('.angs[data-g=gy]') or pg.evaluate("AN.gm.gy") > 0); pg.evaluate("AN.gm={gx:0,gy:0,m:0,v:'righe'}; anVetroPaint()"); ok('  a zero: chiuso', not pg.is_visible('.angs[data-g=gy]')); a = pg.locator('#anGf').bounding_box(), pg.locator('#anGm').bounding_box(), pg.locator('.angs[data-g=c]').bounding_box(); ok('  tasti grandi uguali', max(x['width'] for x in a) - min(x['width'] for x in a) < 2 and max(x['height'] for x in a) - min(x['height'] for x in a) < 1.5, [(round(x['width'], 1), round(x['height'], 1)) for x in a])
        pg.click('#anGm button'); ok('more: si apre', pg.is_visible('.angs[data-g=gy]') and pg.is_visible('#anGv')); pg.click('.angs[data-g=gy] [data-d="1"]'); pg.wait_for_timeout(200); pg.click('#anGm button', force=True); ok('  con uno spazio messo resta aperto', pg.is_visible('.angs[data-g=gy]')); pg.click('.angs[data-g=gy] [data-d="-1"]'); pg.wait_for_timeout(200); pg.click('#anGm button'); ok('  a zero si richiude', not pg.is_visible('.angs[data-g=gy]'))
        # disegnare il rettangolo
        def punto(x, y): r = pg.locator('#anG').bounding_box(); V = pg.evaluate('anVetro()'); return r['x'] + x / V[0] * r['width'], r['y'] + y / V[1] * r['height']
        def tira(a, b, su_=True): pg.mouse.move(*punto(*a)); pg.mouse.down(); pg.mouse.move(*punto(*((p + q) / 2 for p, q in zip(a, b))), steps=4); pg.mouse.move(*punto(*b), steps=4); su_ and pg.mouse.up()
        tira((30, 30), (120, 100), False); pg.wait_for_timeout(100); ok('mentre si disegna: one frame: this field', 'one frame: this field' in pg.inner_text('#anGt'), pg.inner_text('#anGt')); pg.keyboard.press('Escape'); pg.mouse.up(); pg.wait_for_timeout(400); ok('Esc: come prima', tutto(m)['anim']['px'] is None and 'whole glass' in pg.inner_text('#anGt'))
        tira((22, 22), (70, 62)); pg.wait_for_timeout(1500); s = tutto(m)['anim']; ok('attorno a un disegno solo: il campo, colonne e righe come stanno', s['griglia'] is None and s['px'] and all(abs(x - y) < 1 for x, y in zip(s['campo'], (22, 22, 48, 40))), ([round(x, 1) for x in s['campo']], s['px']))
        pg.keyboard.press('ArrowRight'); pg.keyboard.press('Shift+ArrowDown'); pg.wait_for_timeout(900); t = tutto(m)['anim']['campo']; ok('frecce: 1 mm, con Maiusc 5', abs(t[0] - s['campo'][0] - 1) < .01 and abs(t[1] - s['campo'][1] - 5) < .01, [round(x, 1) for x in t])
        tira((4, 8), (203, 285)); aspetta(lambda: tutto(m)['anim']['griglia'], 15); pg.wait_for_timeout(700); s = tutto(m)['anim']; ok('attorno a tutti: la griglia trovata li\' dentro', s['griglia'] and (s['griglia']['c'], s['griglia']['r']) == (3, 4) and pg.locator('#anGs text').count() == 12); foto('7b_disegnato')
        # lo zoom
        Z = lambda: pg.evaluate('AN.z'); c = pg.evaluate('anCampo()'); g = pg.evaluate('anGri()'); F0 = pg.locator('#anG').bounding_box(); x, y = (round(v) for v in punto(c[0] + 5, c[1] + 5)); pg.mouse.move(x, y); w = pg.evaluate('([x,y])=>{ const r=$("#anG").getBoundingClientRect(), V=anVetro(); return [(x-r.left)/r.width*V[0],(y-r.top)/r.height*V[1]] }', [x, y]); pg.keyboard.down('Control')
        for _ in range(12): pg.mouse.wheel(0, -12); pg.wait_for_timeout(15)
        pg.keyboard.up('Control'); x1, y1 = punto(*w); ok('pizzico: ingrandisce attorno al puntatore', Z() > 3 and abs(x1 - x) < 2 and abs(y1 - y) < 2, (round(Z(), 2), round(x1 - x, 2), round(y1 - y, 2)))
        pg.evaluate('(p)=>{ const b=$("#anView").getBoundingClientRect(); anZoomTo(4,p[0]-b.left-1,p[1]-b.top-1) }', [x, y]); pg.wait_for_timeout(100); q = punto(c[0] + 5, c[1] + 5); a = pg.locator('#anC i[data-h=nw]').bounding_box(); ok('  a 400% le maniglie restano di 11 px', abs(a['width'] - 11) < 5 and '400%' in pg.inner_text('#anZmO'), round(a['width'], 1)); foto('7c_zoom')
        pg.mouse.wheel(7, 9); pg.wait_for_timeout(80); q1 = punto(c[0] + 5, c[1] + 5); ok('due dita: sposta', abs(q[0] - q1[0] - 7) < 1 and abs(q[1] - q1[1] - 9) < 1 and abs(Z() - 4) < .001, [round(u - v, 1) for u, v in zip(q, q1)])
        for d in ((-9000.5, -9000.5), (9000.5, 9000.5)):
            pg.mouse.wheel(*d); pg.wait_for_timeout(80); r = pg.locator('#anG').bounding_box(); ok('  non scappa dalla vista', r['x'] <= F0['x'] + 1 and r['y'] <= F0['y'] + 1 and r['x'] + r['width'] >= F0['x'] + F0['width'] - 1 and r['y'] + r['height'] >= F0['y'] + F0['height'] - 1, [round(v) for v in r.values()])
        # un lato, a 4x: due dita fino al lato sinistro, poi si tira in un punto qualunque
        pg.evaluate('(c)=>{ const G=anZGeo(); AN.zx=G.W/2-c[0]*G.s; AN.zy=G.H/2-(c[1]+60)*G.s; anVetroPaint() }', c); a = (g.get('a') or 0) * 3.14159265 / 180; lato = lambda dv: (c[0] + c[2] / 2 - c[2] / 2 * np.cos(a) - dv * np.sin(a), c[1] + c[3] / 2 - c[2] / 2 * np.sin(a) + dv * np.cos(a)); p0 = punto(*lato(60 - c[3] / 2)); pg.mouse.move(*p0); ok('il puntatore dice che e\' un lato', pg.evaluate("$('#anView').style.cursor") == 'ew-resize'); pg.mouse.down(); pg.mouse.move(p0[0] + 40, p0[1], steps=6); pg.mouse.up(); c2 = pg.evaluate('anCampo()'); V = pg.evaluate('anVetro()'); mm = 40 / pg.locator('#anG').bounding_box()['width'] * V[0]
        ok('  un lato tirato a 4x arriva dov\'e\' il puntatore', abs((c[2] - c2[2]) - mm * np.cos(a)) < .3 and abs(c[3] - c2[3]) < .01, (round(c[2] - c2[2], 2), round(mm, 2))); pg.wait_for_timeout(900)
        r = pg.locator('#anG').bounding_box(); pg.keyboard.down('Space'); pg.mouse.move(p0[0], p0[1]); pg.mouse.down(); pg.mouse.move(p0[0] - 60, p0[1] - 30, steps=4); pg.mouse.up(); pg.keyboard.up('Space'); r1 = pg.locator('#anG').bounding_box(); ok('spazio + trascina: sposta la vista, non il rettangolo', abs(r['x'] - r1['x'] - 60) < 1.5 and all(abs(u - v) < .01 for u, v in zip(pg.evaluate('anCampo()'), c2)) and pg.evaluate("$('#anStage').classList.contains('vetro')"), (round(r['x'] - r1['x'], 1), pg.evaluate('anCampo()'), c2, pg.evaluate("$('#anStage').className")))
        pg.mouse.move(p0[0], p0[1]); pg.mouse.down(button='middle'); pg.mouse.move(p0[0] + 30, p0[1], steps=3); pg.mouse.up(button='middle'); r2 = pg.locator('#anG').bounding_box(); ok('tasto centrale: anche', abs(r2['x'] - r1['x'] - 30) < 1.5); pg.mouse.wheel(0, -300); pg.wait_for_timeout(80); ok('rotella del mouse: zoom', Z() > 5); pg.evaluate("for(let i=0;i<20;i++) anZoomTo(AN.z*2)"); ok('al massimo 8x', Z() == 8)
        pg.click('#anZm [data-z="0"]'); r = pg.locator('#anG').bounding_box(); ok('fit: come all\'inizio', Z() == 1 and all(abs(r[k] - F0[k]) < 1 for k in r)); pg.mouse.dblclick(*punto(100, 100)); ok('doppio clic: vicino, e di nuovo tutto', Z() >= 2); pg.mouse.dblclick(*punto(100, 100)); ok('  tutto', Z() == 1 and abs(pg.evaluate('anCampo()')[2] - c2[2]) < .01); pg.keyboard.press('+'); ok('tasti + e 0', Z() > 1.5); pg.keyboard.press('0'); ok('  0', Z() == 1)
        pg.click('#kScan'); ok('SCAN FRAME: 12', bool(aspetta(lambda: len(tutto(m)['anim']['frames']) == 12, 40))); pg.wait_for_timeout(500)
        # l'animazione di prima, aperta dalla finestra: il vetro si guarda entrando
        pg.click('#anVista [data-v=vetro]'); pg.keyboard.press('+'); api('apri', nome='Vecchia'); pg.reload(); pg.wait_for_timeout(3000); pg.keyboard.press('Escape'); pg.wait_for_timeout(500); ok('(d) aperta: si resta sull\'animazione', not pg.evaluate("$('#anStage').classList.contains('vetro')")); pg.click('#anVista [data-v=vetro]'); ok('(d) il vetro mostra la proposta da solo', bool(aspetta(lambda: pg.is_visible('#anPb'), 15)) and '12 frames found' in pg.inner_text('#anPbN')); api('apri', nome=m); pg.reload(); pg.wait_for_timeout(3000); pg.keyboard.press('Escape')
        pg.set_viewport_size({'width': 1280, 'height': 720}); pg.click('#anVista [data-v=vetro]'); pg.wait_for_timeout(900); foto('8_finestra_piccola'); g = pg.locator('#anG').bounding_box(); ok('a 1280 x 720 il vetro si vede ancora', g['height'] > 150, round(g['height']))
        ok('nessun errore nella pagina', not err, err[:3]); b.close()


try: tenta('crocette', crocette); tenta('server', dal_server); tenta('finestra', finestra)
finally:
    giu()
    if KO: print(open(os.path.join(TMP, 'srv.txt')).read()[-1500:] if os.path.exists(os.path.join(TMP, 'srv.txt')) else '')
    shutil.rmtree(TMP, ignore_errors=True)
print(f'{len(KO)} NON VANNO: ' + '; '.join(KO) if KO else 'TUTTO BENE'); raise SystemExit(1 if KO else 0)
