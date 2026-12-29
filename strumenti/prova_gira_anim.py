"""SCN - PROVA DI ROTATION NELL'ANIMAZIONE (5.34): raddrizzare a mano un fotogramma, dando i gradi (strumento di sviluppo, non serve per usare il programma).

Fotogrammi a righe nette disegnati qui, un foglio con quattro celle, un archivio provvisorio e un server vero su una porta libera; la pagina con Playwright.
  1. i conti: di quanto e in che verso gira (lo stesso del laboratorio del taglio), avanti e indietro senza perdere un pixel, dieci giri piccoli = uno grande, limiti, valori sbagliati, UNDO
  2. una cella si riprende dal suo foglio: un ricampionamento solo, misurato contro il disegno vero
  3. lo scontorno a mano segue; GIF, MOV e PNG escono come si vede; ALIGN dice se rifa' i ritocchi a mano; REMOVE ALIGNMENT toglie i gradi
  4. la finestra: tasti, valore scritto, tastiera, piu' fotogrammi, onion skin, vetro, editor, cinque lingue a 1280 x 720 e 1100 x 700

  python strumenti/prova_gira_anim.py [cartella per le immagini]        esce con 1 se una prova non passa"""
import sys, os, glob, io, json, math, shutil, socket, subprocess, tempfile, time, urllib.request, urllib.parse
from dove import PROG as ROOT
sys.dont_write_bytecode = True; KO = []; SHOT = sys.argv[1] if len(sys.argv) > 1 else ''


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def tenta(cosa, fa):
    try: return fa()
    except Exception as e:
        import traceback; traceback.print_exc(); ok(cosa, False, f'{type(e).__name__}: {str(e)[:300]}')


TMP = tempfile.mkdtemp(prefix='scn_gira_')
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b != 'log.txt': shutil.copy(f, TMP)
    elif b in ('rullini', 'lingue', 'temi', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
os.chdir(TMP); sys.path.insert(0, TMP)
import numpy as np, cv2
from PIL import Image
import animazione as AN, engine as EN, layout as LY
D = 150; mm = D / 25.4


def righe(n=0, W=900, H=700):
    """righe orizzontali nette, larghe 14 pixel ogni 28, su carta chiara; in alto a sinistra un quadrato, per sapere il verso e quale fotogramma e'"""
    im = np.full((H, W, 3), 245, np.uint8)
    for y in range(100, H - 100, 28): im[y:y + 14, 120:W - 120] = (40, 40, 40)
    im[30:80, 130 + 60 * n:180 + 60 * n] = (30, 30, 200); return im


def png(im): b = io.BytesIO(); Image.fromarray(im[..., ::-1]).save(b, 'PNG', dpi=(D, D), compress_level=1); return b.getvalue()


def angolo(im):
    """di quanti gradi pendono le righe (orario = positivo, y in giu'): la direzione che spiega meglio tutti i gradienti della parte centrale"""
    g = cv2.GaussianBlur(cv2.cvtColor(im[..., :3], cv2.COLOR_RGB2GRAY).astype(np.float64), (0, 0), 1.2); h, w = g.shape; g = g[h * 3 // 10:h * 7 // 10, w * 3 // 10:w * 7 // 10]
    x = cv2.Scharr(g, cv2.CV_64F, 1, 0)[2:-2, 2:-2]; y = cv2.Scharr(g, cv2.CV_64F, 0, 1)[2:-2, 2:-2]; a = math.degrees(.5 * math.atan2(2 * (x * y).sum(), (x * x - y * y).sum())); return (a - 90 + 90) % 180 - 90


def pezzi(n): a = AN._leggi(n); return [AN.pezzo(x) for x in a['frames']]
def comp(n, i=0, z=1.0): a = AN._leggi(n); W, H = AN.tela(a); return AN.componi(n, a, pezzi(n)[i], round(W * z), round(H * z))
def gradi(n): return [x.get('a', 0) for x in AN._leggi(n)['frames']]
def fatta(nome, m=1, **kw): n = AN.nuova(nome); AN.imposta(n, taglio=False, **kw); [AN.da_file(n, png(righe(i)), f'{i}.png', None, None, 'uno') for i in range(m)]; return n, [x['k'] for x in AN._leggi(n)['frames']]
def no(fa):
    try: fa(); return ''
    except AN.Errore as e: return str(e)


def conti():
    print('1. i conti'); n, K = fatta('Righe', 3); k = K[0]; P0 = comp(n); m0 = comp(n, z=.4); d = AN._dir(n); scan = open(os.path.join(d, 'frames', AN._leggi(n)['frames'][0]['f'] + '.png'), 'rb').read(); j0 = json.dumps(AN._leggi(n)['frames'])
    ok('le righe di partenza sono dritte', abs(angolo(P0)) < .01, f'{angolo(P0):+.4f}')
    AN.gira(n, [k], 2.0); P2 = comp(n); ok('+2,0 gradi: girato di 2,0', abs(angolo(P2) - 2) < .05, f'{angolo(P2):+.4f}'); ok('  anche nell\'anteprima piu\' piccola', abs(angolo(comp(n, z=.6)) - 2) < .05, f'{angolo(comp(n, z=.6)):+.4f}')
    im = righe(); g = EN._ruota_fine(im, im, np.full(im.shape[:2], 255, np.uint8), (np.eye(3), 0.0, 0.0), 2.0)[0]; ok('nello stesso verso del laboratorio del taglio', abs(angolo(g[..., ::-1]) - angolo(P2)) < .05, f'laboratorio {angolo(g[..., ::-1]):+.3f}')
    ok('la misura non cambia', P2.shape == P0.shape)
    AN.gira(n, [k], -2.0); ok('e poi -2,0: gli stessi pixel di prima', (comp(n) == P0).all() and (comp(n, z=.4) == m0).all() and json.dumps(AN._leggi(n)['frames']) == j0)
    for _ in range(10): AN.gira(n, [k], .1)
    a = comp(n); x = gradi(n)[0]; AN.dritti(n, [k]); AN.gira(n, [k], 1.0); ok('dieci volte 0,1 = una volta 1,0: gli stessi pixel', (a == comp(n)).all() and x == gradi(n)[0] == 1.0, x)
    AN.sposta(n, [k], 7, -5); AN.gira(n, [k], .7); s = comp(n); AN.gira(n, [k], 13.3); AN.gira(n, [k], -13.3); ok('lo stesso da spostato e gia\' girato', (comp(n) == s).all()); AN.dritti(n, [k]); ok('remove alignment: via anche i gradi, pixel per pixel', (comp(n) == P0).all() and json.dumps(AN._leggi(n)['frames']) == j0)
    # attorno al centro del fotogramma, anche spostato
    AN.sposta(n, [k], 40, 20); W, H = AN.tela(AN._leggi(n)); c = lambda: AN.matrice(AN._leggi(n), pezzi(n)[0], W, H, 900, 700) @ [449.5, 349.5, 1]; u = c(); AN.gira(n, [k], 11); ok('gira attorno al centro del fotogramma', np.abs(c() - u).max() < 1e-6, [round(float(v), 2) for v in c()[:2]]); AN.dritti(n, [k])
    AN.gira(n, [k], 1.5, assoluto=True); AN.gira(n, [k], 1.25, assoluto=True); ok('assoluto: il valore che si scrive', gradi(n)[0] == 1.25); AN.gira(n, K, .5); ok('piu\' fotogrammi insieme: si somma a ognuno', gradi(n) == [1.75, .5, .5], gradi(n)); AN.gira(n, K[1:], -3, assoluto=True); ok('  e scritto vale per tutti', gradi(n) == [1.75, -3, -3])
    AN.gira(n, [k], 300); u = gradi(n)[0]; AN.gira(n, [k], -300); ok('i limiti: da -45 a +45', (u, gradi(n)[0]) == (45, -45), (u, gradi(n)[0])); AN._cambia(n, lambda a: a['frames'][0].update(x=0, y=0, a=90.5)); AN.gira(n, [k], .1); u = gradi(n)[0]; AN.gira(n, [k], -1); ok('chi ALIGN ha girato di 90 non salta a 45', (u, gradi(n)[0]) == (90.5, 89.5), (u, gradi(n)[0])); AN.dritti(n, K)
    e = [no(lambda v=v: AN.gira(n, [k], v)) for v in ('2', None, True, float('nan'), float('inf'), 1e9, [1], {})]; ok('valori sbagliati: no, con una frase chiara, e niente cambia', all(x.startswith('Rotation: type a number') for x in e) and gradi(n)[0] == 0, set(e)); ok('nessun fotogramma scelto: no', no(lambda: AN.gira(n, [], 1)) == 'No frames selected.')
    ok('la scansione non si tocca', open(os.path.join(d, 'frames', AN._leggi(n)['frames'][0]['f'] + '.png'), 'rb').read() == scan)
    u0 = len(AN._passi(n)['u']); [AN.gira(n, [k], .1, 'x') for _ in range(7)]; a = comp(n); ok('di seguito (stesso lotto): un passo di UNDO solo', len(AN._passi(n)['u']) == u0 + 1); r = AN.annulla(n); ok('UNDO: com\'era', r['cosa'] == 'turn' and (comp(n) == P0).all()); AN.annulla(n, True); ok('REDO: girato', (comp(n) == a).all() and gradi(n)[0] == .7)
    ok('nella finestra arrivano i gradi, e "mosso"', AN.stato(n)['frames'][0].get('a') == .7 and 'a' not in AN.stato(n)['frames'][1] and AN.stato(n)['file'][pezzi(n)[0]]['mosso'])


def onda(x, y): return 128 + 90 * np.sin(2 * np.pi * x / .55) * np.sin(2 * np.pi * y / .6)              # un disegno di cui si sa il valore in ogni punto (millimetri): dettagli di 3,2 e 3,5 pixel


def celle():
    print('2. le celle di un foglio'); th = math.radians(1.3); W, H = 1180, 1180; X, Y = np.meshgrid((np.arange(W) + .5) / mm, (np.arange(H) + .5) / mm); F = np.repeat(onda(X, Y)[..., None], 3, 2).round().astype(np.uint8)
    n = AN.nuova('Foglio'); AN.imposta(n, taglio=False); AN.da_file(n, png(F), 'foglio.png', None, None, 'uno'); k = AN._leggi(n)['frames'][0]['k']; g = {'c': 2, 'r': 2, 'gx': 0, 'gy': 0, 'm': 0, 'd': 0, 'v': 'righe', 'a': 1.3}
    AN.dividi(n, k, g, [22, 22, 150, 150]); a = AN._leggi(n); K = [x['k'] for x in a['frames']]; m = a['file'][a['frames'][0]['f']]; ok('quattro celle, tagliate storte dal foglio', len(K) == 4 and m.get('q') and m['g'], (m['w'], m['h'], [round(v, 1) for v in m['q'][:4]]))
    P0 = comp(n); AN.gira(n, K, 2.0); f = pezzi(n)[0]; TW, TH = AN.tela(AN._leggi(n)); a = AN._leggi(n)
    M = AN._piano(m, AN._misura_di(m, a['fogli'][str(m['g'])])) @ np.linalg.inv(AN.matrice(a, f, TW, TH, m['w'], m['h'])); u, v = np.meshgrid(np.arange(TW), np.arange(TH)); q = np.stack([u, v, np.ones_like(u)], -1) @ M.T; vero = onda(q[..., 0] / q[..., 2], q[..., 1] / q[..., 2])
    c = (slice(TH // 6, TH * 5 // 6), slice(TW // 6, TW * 5 // 6)); err = lambda im: float(np.sqrt(((im[..., 1].astype(float) - vero)[c] ** 2).mean())); uno = comp(n); dal = AN._dal_foglio; AN._dal_foglio = lambda *a: None
    try: due = comp(n)
    finally: AN._dal_foglio = dal
    ok('girata: ripresa dal foglio, un ricampionamento solo', err(uno) < err(due) * .95, f'errore dal disegno vero: {err(uno):.2f} dal foglio, {err(due):.2f} dal ritaglio'); ok('  nello stesso posto', abs(cv2.phaseCorrelate(np.float32(uno[c][..., 1]), np.float32(due[c][..., 1]))[0][0]) < .03)
    ok('  tagliata al bordo della cella, come prima', np.abs(uno[..., 3].astype(int) - due[..., 3]).max() < 80 and abs(int(uno[..., 3].sum(dtype=np.int64)) / int(due[..., 3].sum(dtype=np.int64)) - 1) < 1e-3, int(np.abs(uno[..., 3].astype(int) - due[..., 3]).max()))
    AN.gira(n, K, -2.0); ok('+2 e -2: gli stessi pixel', (comp(n) == P0).all()); [AN.gira(n, K, .1) for _ in range(10)]; x = comp(n); AN.gira(n, K, 1, assoluto=True); ok('dieci volte 0,1 = una volta 1,0', (comp(n) == x).all())
    d = AN._dir(n); s = os.path.join(d, 'sheets', f"{m['g']}.png"); ok('il foglio e\' tenuto', os.path.isfile(s)); os.rename(s, s + '_'); AN._FOGLIO.clear(); y = comp(n); os.rename(s + '_', s); ok('senza il foglio: dalla cella, come le altre', y.shape == x.shape and np.abs(y.astype(int) - x)[c].mean() < 12, round(float(np.abs(y.astype(int) - x)[c].mean()), 2))
    AN.dritti(n, K); ok('remove alignment', (comp(n) == P0).all())


def contorni():
    print('3. scontorno, esportazione, ALIGN'); n, K = fatta('Contorno', 2); AN.imposta(n, taglio=True); [AN.contorno(n, x['f'], AN._leggi(n)['forza'], AN._leggi(n)['tipo']) for x in AN._leggi(n)['frames']]; k = K[0]; W, H = AN.tela(AN._leggi(n))
    AN.pennello(n, k, [[.02, H / W * .5], [.98, H / W * .5]], 1.0, True); AN.pennello(n, k, [[300 / W, 200 / W]], 30 / W, False); A0 = comp(n)[..., 3]; ok('un buco dipinto a mano', A0[200, 300] == 0 and A0[200, 400] == 255); buco = lambda A: next((tuple(c + 60) for s, c in zip(*(lambda B: (B[2][1:], B[3][1:]))(cv2.connectedComponentsWithStats((A[60:-60, 60:-60] < 128).astype(np.uint8)))) if 1500 < s[4] < 4000), (0, 0)); c0 = buco(A0)
    AN.gira(n, [k], 10); A1 = comp(n)[..., 3]; t = math.radians(10); u, v = c0[0] - (W - 1) / 2, c0[1] - (H - 1) / 2; att = (u * math.cos(t) - v * math.sin(t) + (W - 1) / 2, u * math.sin(t) + v * math.cos(t) + (H - 1) / 2); q = buco(A1)
    ok('girato: il buco va col disegno', math.dist(att, q) < .3, [round(float(z), 1) for z in (*att, *q)]); AN.pennello(n, k, [[q[0] / W, q[1] / W]], 40 / W, True); A2 = comp(n)[..., 3]; ok('una pennellata sul fotogramma girato cade dove la si vede', A2[int(q[1]), int(q[0])] == 255); AN.annulla(n)
    AN.gira(n, [k], 0, assoluto=True); ok('rimesso dritto: lo stesso contorno, pixel per pixel', (comp(n)[..., 3] == A0).all())
    AN.gira(n, K, 3.3); AN.gira(n, [K[1]], -5); AN.imposta(n, esp={'fmts': ['png', 'mov', 'gif'], 'lato': 0, 'ripeti': 1}, sfondo=None); vede = [comp(n, i) for i in range(2)]; E = LY.path(AN._core().OUT, 'export'); F = {x['fmt']: os.path.join(E, x['file']) for x in AN.esporta(n)}; ff = sorted(glob.glob(os.path.join(F['png'], '*.png'))) if os.path.isdir(F['png']) else []
    ok('PNG: gli stessi pixel che si vedono', len(ff) == 2 and all((np.asarray(Image.open(p).convert('RGBA')) == v).all() for p, v in zip(ff, vede)), len(ff))
    w = AN.immagine(n, pezzi(n)[0], W); w = np.asarray(Image.open(io.BytesIO(w)).convert('RGBA')); m = vede[0][..., 3] == 255; ok('  e l\'anteprima nella finestra e\' quella (WebP)', w.shape == vede[0].shape and np.abs(w.astype(int) - vede[0])[m].mean() < 2 and abs(angolo(w) - 3.3) < .05, round(angolo(w), 3))
    V = cv2.VideoCapture(F['mov']); r, z = V.read(); V.release(); ok('MOV: girato uguale', r and np.abs(z[..., ::-1].astype(int) - vede[0][..., :3])[m].max() <= 1, r); G = Image.open(F['gif']); G.seek(0); z = np.asarray(G.convert('RGB')); ok('GIF: girata uguale', z.shape[:2] == (H, W) and abs(angolo(z) - 3.3) < .1 and np.abs(z.astype(int) - vede[0][..., :3])[m].mean() < 12, round(angolo(z), 3))
    # ALIGN e i ritocchi a mano
    n = AN.nuova('Storti')
    for i, g in enumerate((0, 1.2, -.8)): c = np.full((900, 1100, 3), 225, np.uint8); c[150:750, 250:850] = 250; cv2.circle(c, (400 + 60 * i, 400), 40, (30, 30, 30), -1); M = cv2.getRotationMatrix2D((550, 450), -g, 1); c = cv2.warpAffine(c, M, (1100, 900), borderValue=(225, 225, 225)); AN.da_file(n, png(cv2.GaussianBlur(c, (0, 0), .7)), f'{i}.png', None, None, 'uno')
    K = [x['k'] for x in AN._leggi(n)['frames']]; r = AN.allinea(n, []); a = gradi(n); ok('ALIGN raddrizza, e non parla di ritocchi', r['mossi'] == 2 and 'mano' not in r and abs(a[1] + 1.2) < .1 and abs(a[2] - .8) < .1, (r, a)); AN.gira(n, [K[1]], .3); ok('un ritocco si somma a quello di ALIGN', abs(gradi(n)[1] - a[1] - .3) < 1e-6)
    AN.sposta(n, [K[2]], 4, 0); r = AN.allinea(n, []); ok('ALIGN di nuovo: ricalcola da capo, e dice quanti ritocchi a mano ha rifatto', r['mossi'] == 2 and r.get('mano') == 2 and gradi(n) == a, (r, gradi(n))); AN.annulla(n); ok('UNDO: il ritocco torna', abs(gradi(n)[1] - a[1] - .3) < 1e-6); AN.annulla(n, True); AN.gira(n, [K[1]], .2); AN.dritti(n, K); r = AN.allinea(n, []); ok('dopo remove alignment non c\'e\' niente da dire', 'mano' not in r and gradi(n) == a, r)


s_ = socket.socket(); s_.bind(('127.0.0.1', 0)); PORTA = s_.getsockname()[1]; s_.close(); U = f'http://127.0.0.1:{PORTA}'
AVVIO = f"""import sys,os
os.chdir({TMP!r}); sys.path.insert(0,{TMP!r}); s=open('server.py',encoding='utf-8').read()
for a,b in (('_probe = probe_ports()','_probe = {{}}'),('def watchdog():','def watchdog():\\n    return'),('PORT = 8765','PORT = {PORTA}'),('core.CUTPOOL.start()','pass'),('flush_reports()), daemon=True).start()','None), daemon=True).start()'),
            ('check_update()), daemon=True).start()','None), daemon=True).start()'),('core.ocr.ensure(core.log_line), core.engine.ensure_orient_model(core.log_line)','None, None')):
    assert a in s,a
    s=s.replace(a,b)
sys.argv=['server.py','--no-window']; exec(compile(s,'server.py','exec'),{{'__name__':'__main__','__file__':os.path.join({TMP!r},'server.py')}})"""
def post(p, b, t=120): return json.load(urllib.request.urlopen(urllib.request.Request(U + p, b, {'Content-Type': 'application/json'}), timeout=t))
def api(action, **k): return post('/api/anim', json.dumps(dict(k, action=action)).encode())
def tutto(n): return json.load(urllib.request.urlopen(U + '/api/anim?nome=' + urllib.parse.quote(n), timeout=60))['anim']
def aspetta(fa, t=60):
    t0 = time.time()
    while time.time() - t0 < t:
        r = fa()
        if r: return r
        time.sleep(.05)


def pagina():
    print('4. la finestra')
    try: from playwright.sync_api import sync_playwright
    except ImportError: print('  SALTATE: manca Playwright'); return
    SHOT and os.makedirs(SHOT, exist_ok=True); q = api('nuova', nome='Finestra')['anim']['nome']; api('imposta', nome=q, taglio=False)
    for i in range(4): post('/api/anim_drop?' + urllib.parse.urlencode(dict(nome=q, name=f'{i}.png', lotto='uno')), png(righe(i)))
    A = lambda: [x.get('a', 0) for x in tutto(q)['frames']]; e = api('gira', nome=q, k=[tutto(q)['frames'][0]['k']], gradi='abc'); ok('il server rifiuta un valore che non e\' un numero', not e['ok'] and e['msg'].startswith('Rotation: type a number'), e.get('msg')); ERR = []
    with sync_playwright() as p:
        b = p.chromium.launch(); g = b.new_page(viewport={'width': 1560, 'height': 980}); g.on('pageerror', lambda e: ERR.append(str(e))); g.on('console', lambda m: m.type == 'error' and ERR.append(m.text)); J = g.evaluate; W = g.wait_for_timeout; K = g.keyboard.press; att = lambda js: g.wait_for_function(js, timeout=30000)
        g.add_init_script("if(!localStorage.getItem('scn_lang')) localStorage.setItem('scn_lang','en'); localStorage.setItem('scn_job','anim'); window.LENTE=0; const fe=window.fetch; window.fetch=async(u,o)=>{ if(LENTE&&String(u).startsWith('/anim/')) await new Promise(z=>setTimeout(z,LENTE)); return fe(u,o) }")
        def apri(): g.goto(U); att("typeof S!=='undefined'&&S.settings&&S.settings.print_max&&S.device&&AN.st&&AN.st.frames.length"); W(900); J("document.querySelectorAll('.modal.on').forEach(m=>m.classList.remove('on'))"); g.mouse.move(700, 400)
        fermo = lambda: (W(120), att("!GI.on&&!ANCODA&&AN.st.frames.every(x=>anPronto(x.f))")); val = lambda: J("$('#anRotI').value"); tasto = lambda d: g.click(f'#anRot [data-d="{d}"]')
        palco = lambda: angolo(np.array(J("(()=>{ const c=$('#anV'); return [c.height,c.width,...c.getContext('2d').getImageData(0,0,c.width,c.height).data] })()"), dtype=np.int64)[2:].reshape(*J("[$('#anV').height,$('#anV').width]"), 4).astype(np.uint8))
        apri(); K('Home'); fermo(); ok('la riga c\'e\', col valore del fotogramma scelto', g.is_visible('#anRot') and val() == '0.0°', val()); u0 = J("AN.st.indietro")
        for d in ('1', '1', '0.1', '-0.1', '-0.1'): tasto(d); W(60)
        fermo(); ok('i tasti: +1 +1 +0.1 -0.1 -0.1', A() == [1.9, 0, 0, 0] and val() == '+1.9°', (A(), val())); ok('e si vede girato', abs(palco() - 1.9) < .06, round(palco(), 3)); K('Control+z'); fermo(); ok('un UNDO solo per tutti', A()[0] == 0 and J("$('#toast').innerText").strip() == 'UNDONE · ROTATION', J("$('#toast').innerText")); K('Control+y'); fermo(); ok('REDO', A()[0] == 1.9)
        def scrivi(t, come='Enter'): g.click('#anRotI'); g.keyboard.type(t); K(come); fermo()
        for t, r in (('-2,35', -2.35), ('3.4°', 3.4), ('−1.5', -1.5), ('+.5', .5), ('80', 45), ('-99', -45), ('0', 0)): scrivi(t); ok(f'scritto {t}', A()[0] == r, (A()[0], val()))
        scrivi('2'); scrivi('12abc'); ok('scritto male: lo dice, e resta com\'era', A()[0] == 2 and val() == '+2.0°' and 'NOT A NUMBER' in J("$('#toast').innerText"), J("$('#toast').innerText")); scrivi('7', 'Escape'); ok('Esc: resta com\'era', A()[0] == 2 and val() == '+2.0°'); f = len(A()); g.click('#anRotI'); K('Delete'); K('Alt+Period'); K('Escape'); fermo(); ok('mentre si scrive i tasti dell\'app non scattano', A()[0] == 2 and len(A()) == f and not J("$('#delm').classList.contains('on')"))
        scrivi('0'); K('Alt+Period'); K('Alt+Period'); K('Alt+Shift+Period'); K('Alt+Comma'); fermo(); ok('Alt + . e Alt + , (con Maiusc un grado)', A()[0] == 1.1, A()); W(300); K('Control+z'); fermo(); ok('  un passo di UNDO solo', A()[0] == 0, A()); K('Period'); K('Comma'); K('Control+Alt+Period'); fermo(); ok('  senza Alt, o con AltGr, niente', A()[0] == 0)
        ok('  la tastiera francese', J("[['KeyM',',',0],['Comma',';',0],['Comma','.',1],['KeyM','?',1],['Comma',';',1],['Period',':',1],['Comma','≤',0],['KeyM','m',0]].map(([code,key,shiftKey])=>anTastoGira({code,key,shiftKey:!!shiftKey}))") == [-1, 1, 1, -1, -1, 1, -1, 0])
        J('LENTE=1500'); K('Alt+Shift+Period'); W(500); x = J("AN.st.frames[0].a===1&&!AN.img.has(AN.st.frames[0].f)"); v = palco(); J('LENTE=0'); ok('l\'immagine nuova non e\' ancora arrivata: sul palco e\' gia\' girata', x and abs(v - 1) < .1, (x, round(v, 3))); W(1700); fermo(); ok('  e poi arriva quella vera', abs(palco() - 1) < .06 and J("AN.vista.includes('prov')") is False, round(palco(), 3))
        g.click('#anOnion [data-o="1"]'); K('ArrowRight'); fermo(); tasto('0.1'); fermo(); ok('onion skin: sotto c\'e\' il fotogramma di prima, girato com\'e\'', J("AN.vista.split(',')[5]===AN.st.frames[0].f+AN.st.file[AN.st.frames[0].f].r") and A()[:2] == [1, .1], A()); g.click('#anOnion [data-o="0"]')
        K('Control+a'); fermo(); ok('piu\' fotogrammi: il valore e\' del primo', val() == '+1.0°'); tasto('-1'); fermo(); ok('  i tasti sommano a tutti', A() == [0, -.9, -1, -1], A()); scrivi('0.5'); ok('  scritto, vale per tutti', A() == [.5] * 4, A()); K('Control+z'); fermo(); ok('  un UNDO li rimette tutti', A() == [0, -.9, -1, -1], A())
        g.click('#anSel [data-a=dritti]'); fermo(); ok('remove alignment: tutti a zero', A() == [0] * 4 and val() == '0.0°'); K('Escape'); K('Home'); scrivi('2.5'); ok('il titolo di align parla delle due cose', all(t in J("$('#anSel [data-a=allinea]').title||$('#anSel [data-a=allinea]').dataset.tip") for t in ('Alt + arrows', 'Alt + , and Alt + .')))
        ok('quello che ha fatto ALIGN', J("[{mano:0},{mano:1},{mano:3}].map(anRifatti)") == ['', ' · 1 had been moved or turned by hand: ALIGN replaced that', ' · 3 had been moved or turned by hand: ALIGN replaced that']); J("document.activeElement.blur();$('#toast').classList.remove('on')"); W(300); SHOT and g.screenshot(path=os.path.join(SHOT, 'gira_1560_en.png'))
        J("anVista('vetro')"); W(300); ok('sul vetro la riga non c\'e\'', not g.is_visible('#anRot')); J("anVista('anim')"); W(200); ok('e tornando si', g.is_visible('#anRot'))
        api('imposta', nome=q, taglio=True, tipo='dritta'); att("AN.st.taglio&&AN.st.mancano===0"); fermo(); J('anEdita()'); W(900); ok('nell\'editor dello scontorno non c\'e\'', not g.is_visible('#anRot')); K('Alt+Period'); fermo(); ok('  ma i tasti girano, come Alt + frecce', A()[0] == 2.6, A()); K('Escape'); W(300)
        api('imposta', nome=q, taglio=False); W(300)
        for l in ('en', 'it', 'fr', 'es', 'de'):
            for w, h in ((1280, 720), (1100, 700)):
                g.set_viewport_size({'width': w, 'height': h}); J(f"localStorage.setItem('scn_lang','{l}')"); apri(); K('Home'); fermo(); r = J("""(()=>{ const m=$('#anStage').getBoundingClientRect(), R=$('#anRot').getBoundingClientRect(), S_=$('#anSel').getBoundingClientRect(), B=[...$('#anRot').children]; return {giu:$('#anStrip').getBoundingClientRect().bottom<=innerHeight&&R.right<=m.right, tagliati:[...B,...(innerWidth>1200? $('#anSel').children : [])].filter(e=>!e.hidden&&getComputedStyle(e).display!=='none'&&(e.scrollWidth>e.clientWidth+1||e.getBoundingClientRect().right>S_.right)).map(e=>e.value||e.textContent), attaccata:Math.abs(R.top-S_.bottom)<1, tasti:new Set(B.filter(e=>e.tagName==='BUTTON').map(e=>e.offsetWidth+'x'+e.offsetHeight)).size, palco:$('#anView').clientHeight} })()""")
                ok(f'{l} a {w} x {h}: niente tagliato', g.is_visible('#anRot') and r['giu'] and not r['tagliati'] and r['attaccata'] and r['tasti'] == 1 and r['palco'] > 200, r); l == 'de' and w == 1280 and SHOT and g.screenshot(path=os.path.join(SHOT, 'gira_1280_de.png'))
        ok('nessun errore nella pagina', not ERR, ERR[:4]); b.close()


P = None
try:
    tenta('i conti', conti); tenta('le celle', celle); tenta('scontorno, esportazione, ALIGN', contorni); P = subprocess.Popen([sys.executable, '-B', '-c', AVVIO], stdout=open(os.path.join(TMP, 'srv.txt'), 'a'), stderr=subprocess.STDOUT)
    def su():
        try: return json.load(urllib.request.urlopen(U + '/api/ping', timeout=2))['ready']
        except OSError: return None
    if not aspetta(su): print(open(os.path.join(TMP, 'srv.txt')).read()[-3000:]); raise SystemExit('il server non parte')
    tenta('la finestra', pagina)
finally:
    try: P.kill(); P.wait()
    except Exception: pass
    os.chdir('/'); shutil.rmtree(TMP, ignore_errors=True)
print('\nTUTTO BENE' if not KO else f'\n{len(KO)} NON VANNO: ' + ' · '.join(KO)); sys.exit(1 if KO else 0)
