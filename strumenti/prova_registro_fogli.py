"""SCN - PROVA DEL REGISTRO DEI FOGLI (5.34) (strumento di sviluppo, non serve per usare il programma). Il registro delle scansioni, non quello di log.txt (prova_registro.py).

VERI: i due fogli (scansioni a 150 dpi, 12 disegni l'uno, 32 crocette stampate) e la griglia messa a mano da chi li ha scansionati.
FATTI QUI, con quei due: il foglio 2 girato e spostato; gli stessi senza crocette (coperte di bianco); gli stessi ritagliati a 180 x 262 mm e appoggiati storti su un coperchio
grigio (la carta vera copre tutto il vetro: i suoi bordi non si vedono); le copie di un foglio intero, mosse di quanto si sa. Lo scanner e' finto, l'archivio provvisorio.
  a. griglia a mano (e a2, trovata da SCN), foglio dopo foglio: in ogni cella le quattro crocette stanno nello stesso punto (0,5 px fra due celle qualsiasi), dritte (0,05 gradi). a3: segni fuori posto (spostati dal programma), la cella non si deforma. a4: la griglia cambiata a mano, e le celle piu' larghe del passo
  b. senza crocette: i bordi della carta se sono sicuri, se no la griglia resta dov'e'
  c. ALIGN su un'animazione tagliata come prima: coi fogli tenuti a registro, senza no e lo dice
  d. ALIGN di fogli interi con le crocette: 0,5 px e 0,03 gradi; chi non le ha resta dov'e'
  e. stop motion senza crocette: come sempre
  i. i TRE fogli veri dell'animazione di chi usa SCN (/tmp/griglia3, 150 dpi), nell'ordine: 36 celle tutte uguali di misura, anche se il rettangolo viene sfiorato fra un foglio e
     l'altro (com'era successo a lui); la sua animazione rifatta da quei fogli e dal suo anim.json, e ALIGN. Il contorno a mano del fotogramma 18 e' il suo, vero; gli altri 15 li fa
     qui una soglia sull'inchiostro
  l. i contorni a mano seguono ALIGN e RESCAN. La "scansione nuova" a 300 e 600 dpi e' FATTA QUI: gli stessi fogli veri ingranditi 2 e 4 volte dal programma, girati e spostati
  f. UNDO, REDO e stop: tutto com'era       g. la passata tenuta va via con le sue celle e torna con loro       h. la finestra (Playwright; se manca si salta)

  python strumenti/prova_registro_fogli.py [cartella coi fogli] [cartella per le schermate]        esce con 1 se una prova non passa"""
import sys, os, glob, json, hashlib, shutil, socket, subprocess, tempfile, time, urllib.request, urllib.parse
from dove import PROG as ROOT
sys.dont_write_bytecode = True; KO = []; QUI = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else '/tmp/griglia'; SHOT = sys.argv[2] if len(sys.argv) > 2 else ''
FILE = [os.path.join(QUI, x) for x in ('foglio_3x4_vero.png', 'foglio_2di4_vero.jpg', 'anim_dopo_griglia_a_mano.json')]
for f in FILE:
    if not os.path.isfile(f): print('manca ' + f); raise SystemExit(1)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def tenta(cosa, fa):
    try: return fa()
    except Exception as e:
        import traceback; traceback.print_exc(); ok(cosa, False, f'{type(e).__name__}: {str(e)[:300]}')


TMP = tempfile.mkdtemp(prefix='scn_reg_')
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b != 'log.txt': shutil.copy(f, TMP)
    elif b in ('rullini', 'lingue', 'temi', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
os.chdir(TMP); sys.path.insert(0, TMP)
import numpy as np, cv2
import animazione as AN, griglia as GR, registro as RG
D = 150; mm = D / 25.4; S1, S2 = cv2.imread(FILE[0]), cv2.imread(FILE[1]); J = json.load(open(FILE[2])); CAMPO = J['campo']; G = {k: v for k, v in J['griglia'].items() if k not in ('prima', 'd')}; R = AN.radice()


def storto(im, a, dx=0, dy=0, fondo=(250, 250, 250)):
    """la stessa scansione girata (gradi, positivo = orario) e spostata (millimetri)"""
    h, w = im.shape[:2]; M = cv2.getRotationMatrix2D(((w - 1) / 2, (h - 1) / 2), -a, 1); M[:, 2] += (dx * mm, dy * mm); return cv2.warpAffine(im, M, (w, h), flags=cv2.INTER_LANCZOS4, borderValue=fondo)


def senza(im):
    """lo stesso foglio con le crocette coperte"""
    im = im.copy()
    for x, y in RG.croci(im, D): cv2.rectangle(im, (round(x) - 14, round(y) - 14), (round(x) + 14, round(y) + 14), (250, 250, 250), -1)
    return im


S3 = storto(S2, 1.5, 3, -2)
def leggi(n): return AN._leggi(n)
def celle(n): a = leggi(n); return [a['file'][x['f']] for x in a['frames']]
def tenuta(n, g): return cv2.imread(os.path.join(R, n, 'sheets', f'{g}.png'))
def manda(p, H): p = np.c_[p, np.ones(len(p))] @ H.T; return p[:, :2] / p[:, 2:]


def centro(im, x, y):
    """il centro di una crocetta, con un conto che il programma non fa: il baricentro del nero, riga per riga lungo ogni braccio, e la retta che ne viene"""
    g = 255 - cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(float) if im.ndim == 3 else im; o = []
    for A, a, b in ((g, x, y), (g.T, y, x)):
        t = []
        for i in range(-9, 10):
            k, lo, hi = round(b + i), round(a - 3), round(a + 3); v = np.clip(A[k, lo:hi + 1] - np.median(np.r_[A[k, lo - 3:lo], A[k, hi + 1:hi + 4]]) - 12, 0, None)
            if abs(i) > 2 and v.sum() > 20: t.append((k - b, (v * np.arange(lo, hi + 1)).sum() / v.sum() - a, v.sum() ** .5))
        t = np.array(t); o.append(np.polyfit(t[:, 0], t[:, 1], 1, w=t[:, 2]))
    (m, p), (u, q) = o; dx = (m * q + p) / (1 - m * u); return x + dx, y + u * dx + q


def crocette(im): g = 255 - cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(float); return np.array([centro(g, *c) for c in RG.croci(im, D)])


def quadro(w, h, mis, mm=mm):
    """gli angoli della cella nei pixel del suo fotogramma: a scala uno, al centro (il fotogramma puo' tenerne un pixel in meno)"""
    return np.float32([[(w - 1) / 2 + x * mis[0] * mm / 2, (h - 1) / 2 + y * mis[1] * mm / 2] for y in (-1, 1) for x in (-1, 1)])


def grande(n, m):
    """i millimetri di una cella"""
    if m.get('mm'): return m['mm']
    F = leggi(n)['fogli']; p = next(iter(F.values())); return AN._misura_di(m, F[str(m['g'])], (GR.cella(p['campo'], p['griglia']),))          # tagliata prima che si scrivesse


def misura(n):
    """le quattro crocette di ogni cella, misurate sulla passata tenuta e portate nella cella coi suoi quattro angoli -> (celle, 4, 2) in pixel"""
    o = []; viste = {}
    for m in celle(n):
        z = leggi(n)['fogli'][str(m['g'])]['dpi'] / D                                 # la passata puo' essere salita di dpi: si misura sempre a 150
        if m['g'] not in viste: s = tenuta(n, m['g']); viste[m['g']] = crocette(s if z == 1 else cv2.resize(s, None, fx=1 / z, fy=1 / z, interpolation=cv2.INTER_AREA))
        w, h = m['w'], m['h']; p = manda(viste[m['g']], cv2.getPerspectiveTransform(np.float32(m['q']).reshape(4, 2) * mm - .5, quadro(w, h, grande(n, m))).astype(float)); m_ = (w - 1) / 2, (h - 1) / 2
        o.append([p[np.argmin(np.hypot(*(p - (m_[0] + sx * 183.03, m_[1] + sy * 182.85)).T))] for sy in (-1, 1) for sx in (-1, 1)])               # la cella fra le crocette: 61,98 x 61,89 mm
    return np.array(o)


def accordo(P): return float(np.hypot(*(P[:, None] - P[None]).transpose(3, 0, 1, 2)).max())
def gradi(P): v = (P[:, 1] - P[:, 0] + P[:, 3] - P[:, 2]) / 2; u = (P[:, 2] - P[:, 0] + P[:, 3] - P[:, 1]) / 2; return np.degrees(np.arctan2(v[:, 1] - u[:, 0], v[:, 0] + u[:, 1]))
def racconta(P): return f'{accordo(P):.2f} px fra due celle qualsiasi, {np.abs(gradi(P)).max():.3f} gradi'


def vere(n):
    """i pixel dei fotogrammi sono proprio quelli che dicono i loro angoli"""
    peggio = 0
    for x, m in zip(leggi(n)['frames'], celle(n)):
        b = cv2.imread(os.path.join(R, n, 'frames', x['f'] + '.png')); w, h = m['w'], m['h']; H = cv2.getPerspectiveTransform(quadro(w, h, m['mm'], m['dpi'] / 25.4), np.float32(m['q']).reshape(4, 2) * leggi(n)['fogli'][str(m['g'])]['dpi'] / 25.4 - .5)
        peggio = max(peggio, float(np.abs(cv2.warpPerspective(tenuta(n, m['g']), H, (w, h), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP).astype(int) - b)[4:-4, 4:-4].mean()))
    return peggio


def foto(n):
    """tutto quello che c'e' nella cartella, tranne miniature e contorni che si rifanno"""
    o = {}
    for r, _, ff in os.walk(os.path.join(R, n)):
        for f in ff:
            if os.path.basename(r) not in ('thumbs', 'matte') and f != 'undo.json': o[os.path.relpath(os.path.join(r, f), os.path.join(R, n))] = hashlib.sha1(open(os.path.join(r, f), 'rb').read()).hexdigest()
    return o


def allinea(*a, **k): r = AN.allinea(*a, **k); return r and dict(AN.ESITO, **r)


def a_mano(n): n = AN.nuova(n, scelta=True); AN.imposta(n, griglia=dict(G), campo=list(CAMPO)); AN.imposta(n, taglio=False); return n


def vecchia(n, fogli):
    """tagliata come prima: la griglia dov'era, senza guardare le crocette"""
    n = a_mano(n); era = RG.posa; RG.posa = rigida
    try: [AN.da_foglio(n, s, D) for s in fogli]
    finally: RG.posa = era
    return n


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
    im=cv2.imread({VETRO!r}); return im if dpi==150 else cv2.resize(im,None,fx=dpi/150,fy=dpi/150,interpolation=cv2.INTER_AREA if dpi<150 else cv2.INTER_CUBIC)
core.Worker.scan=finta
sys.argv=['server.py','--no-window']; exec(compile(s,'server.py','exec'),{{'__name__':'__main__','__file__':os.path.join({TMP!r},'server.py')}})"""
P = None


def aspetta(fa, t=90):
    t0 = time.time()
    while time.time() - t0 < t:
        r = fa()
        if r: return r
        time.sleep(.1)
def su():
    """se un altro SCN di prova tiene il posto si riprova dopo un po'"""
    global P
    for _ in range(6):
        P = subprocess.Popen([sys.executable, '-B', '-c', AVVIO], stdout=open(os.path.join(TMP, 'srv.txt'), 'a'), stderr=subprocess.STDOUT)
        def va():
            try: return json.load(urllib.request.urlopen(U + '/api/ping', timeout=2))['ready']
            except OSError: return P.poll() is not None and 'morto'
        if aspetta(va, 45) is True: return
        P.kill(); P.wait(); time.sleep(20)
    print(open(os.path.join(TMP, 'srv.txt')).read()[-3000:]); raise SystemExit('il server non parte')
def api(action, **k): return json.load(urllib.request.urlopen(urllib.request.Request(U + '/api/anim', json.dumps(dict(k, action=action)).encode(), {'Content-Type': 'application/json'}), timeout=120))
def tutto(n=None): return json.load(urllib.request.urlopen(U + '/api/anim' + (f'?nome={urllib.parse.quote(n)}' if n is not None else ''), timeout=60))
def allineato(n, **k): api('allinea', nome=n, k=[]); aspetta(lambda: not tutto()['allinea']['fase']); return tutto()['allinea']


def a():
    print('a. la griglia a mano, foglio dopo foglio, dallo scanner finto'); n = api('nuova', nome='Mano')['anim']['nome']; api('imposta', nome=n, taglio=False, dpi=150); st = api('imposta', nome=n, griglia=G, campo=CAMPO)['anim']; ok('la griglia e\' quella messa a mano', st['campo'] == CAMPO and 'rif' not in st['griglia'] and st['px'] == [360, 376], st['px'])
    for i, s in enumerate((S1, S2, S3)):
        cv2.imwrite(VETRO, s); r = api('scansiona', nome=n); assert r['ok'], r; time.sleep(.3); aspetta(lambda: not json.load(urllib.request.urlopen(U + '/api/state', timeout=30))['busy']); st = tutto(n)['anim']; ok(f'foglio {i + 1}: 12 fotogrammi, misura di prima', len(st['frames']) == 12 * (i + 1) and (st['w'], st['h']) == (360, 376))
        if i == 0: ok('la griglia ha preso le crocette, il loro angolo e il loro passo', st['griglia'].get('rif') and abs(st['griglia']['a'] + .506) < .02 and abs(GR.passo(st['campo'], st['griglia'])[0] + st['griglia']['gx'] - 61.983) < .02 and all(abs(p - q) < .01 for p, q in zip(GR.cella(st['campo'], st['griglia']), GR.cella(CAMPO, G))), (st['campo'], round(st['griglia']['gx'], 2), round(st['griglia']['gy'], 2)))
    Q = misura(n); ok('due celle qualsiasi, di qualsiasi foglio: le crocette nello stesso punto', accordo(Q) < .5, racconta(Q)); ok('e dritte', np.abs(gradi(Q)).max() < .05); ok('ognuna dice come', {(m['rg'], m['fit']) for m in celle(n)} == {('croci', True)}); d = vere(n); ok('i fotogrammi sono i pixel di quel posto', d < 1, f'{d:.2f}')
    z = tutto(n)['anim']; m = np.mean([np.array(GR.centri(z['campo'], z['griglia']))[i] - np.float64(celle(n)[24 + i]['q']).reshape(4, 2).mean(0) for i in range(12)], 0); ok('il rettangolo si vede dove sono state tagliate', np.abs(m).max() < .1, m.round(3).tolist())
    log = open(os.path.join(TMP, 'log.txt'), encoding='utf-8').read(); ok('il registro lo dice', log.count('foglio trovato dalle crocette') == 3)
    f0 = tutto(n)['anim']['frames']; r = allineato(n); ok('ALIGN: niente da muovere, e lo dice', r['ok'] and r['mossi'] == 0 and r['gia'] == 36 and tutto(n)['anim']['frames'] == f0, r)
    cv2.imwrite(VETRO, S1); g = celle(n)[20]['g']; api('scansiona', nome=n, al_posto=f0[20]['k']); time.sleep(.3); aspetta(lambda: not json.load(urllib.request.urlopen(U + '/api/state', timeout=30))['busy']); q = os.listdir(os.path.join(R, n, 'sheets')); ok('RESCAN: la passata nuova al posto di quella di prima', len(q) == 3 and f'{g}.png' not in q and os.path.exists(os.path.join(R, n, 'removed', f'sheet_{g}.png')) and len(tutto(n)['anim']['frames']) == 36); Q = misura(n); ok('  e ancora tutte a registro', accordo(Q) < .5, racconta(Q))
    api('imposta', nome=n, griglia={k: v for k, v in tutto(n)['anim']['griglia'].items() if k != 'rif'} | {'a': 0, 'gx': 1.0}, campo=[13.0, 16.5, 187.5, 262.0]); cv2.imwrite(VETRO, S3); n0 = len(leggi(n)['frames']); api('scansiona', nome=n); time.sleep(.3); aspetta(lambda: not json.load(urllib.request.urlopen(U + '/api/state', timeout=30))['busy']); Q = misura(n)[n0:]; ok('rettangolo ridisegnato, un altro foglio: ancora sulle crocette', len(Q) == 12 and accordo(Q) < .5 and {m['rg'] for m in celle(n)[n0:]} == {'croci'}, racconta(Q))


TRE = [cv2.imread(f'/tmp/griglia3/foglio{i}.png') for i in (1, 2, 3)]; SUA = '/tmp/griglia3/anim_animation2.json'
def inchiostro(b): return cv2.morphologyEx(((b[..., 0].astype(int) - b[..., 2] > 25) & (b[..., 2] < 150)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
def fotogramma(n, f): return next(b for x in ('frames', 'removed') if (b := cv2.imread(os.path.join(R, n, x, f + '.png'))) is not None)


def copre(n, x):
    """quanto dell'inchiostro sta dentro il contorno a mano, e quanto lontano sta in media il bordo del contorno da quello dell'inchiostro (pixel del fotogramma di 340)"""
    b = fotogramma(n, x['f']); al = cv2.imread(os.path.join(R, n, 'matte', f"{x['f']}_h{x['m']}.png"), 0); al = cv2.resize(al, b.shape[1::-1]) if al.shape != b.shape[:2] else al; k = b.shape[1] / 340; q = inchiostro(cv2.resize(b, (340, round(b.shape[0] / k)), interpolation=cv2.INTER_AREA)); a = cv2.resize(al, q.shape[::-1], interpolation=cv2.INTER_AREA) > 127
    return float((a & q).sum() / q.sum()), float(q[a].mean()), a


def nuova_passata(im, k, a, dx, dy):
    """lo stesso foglio vero, ingrandito k volte dal programma, girato e spostato (millimetri): fa le veci di una scansione nuova"""
    h, w = im.shape[:2]; M = np.vstack([cv2.getRotationMatrix2D(((w - 1) / 2, (h - 1) / 2), -a, 1), [0, 0, 1]]); M[:2, 2] += (dx * mm, dy * mm); return cv2.warpAffine(im, (np.float64([[k, 0, (k - 1) / 2], [0, k, (k - 1) / 2], [0, 0, 1]]) @ M)[:2], (w * k, h * k), flags=cv2.INTER_CUBIC, borderValue=(250, 250, 250))


def tre():
    print('i. i tre fogli veri, nell\'ordine')
    for come in ('', 'sfiorata', 'trova'):
        n = api('nuova', nome='Tre ' + come)['anim']['nome']; api('imposta', nome=n, taglio=False, dpi=150)          # 150 scelti: i fogli veri sono a 150 dpi, e qui si misura il registro, non la risoluzione
        for i, s in enumerate(TRE):
            if i == 1 and come == 'sfiorata': a_ = leggi(n); g = a_['griglia']; r_ = api('imposta', nome=n, griglia=g, campo=[a_['campo'][0] + .16, a_['campo'][1] - .46, a_['campo'][2] - .173, a_['campo'][3] - .323])['anim']; ok('  il rettangolo sfiorato: la misura e le celle non cambiano', r_['px'] == [340, 340] and abs(r_['griglia']['gx'] - g['gx']) < .005 and abs(r_['griglia']['gy'] - g['gy']) < .005 and np.allclose(r_['campo'], a_['campo'], atol=.01), (r_['px'], r_['campo'], r_['griglia']['gx'], r_['griglia']['gy']))
            if i and come == 'trova': t = GR.trova(TRE[i - 1], D); api('imposta', nome=n, griglia=dict(t['g'], d=0), campo=t['campo'])
            cv2.imwrite(VETRO, s); assert api('scansiona', nome=n)['ok']; aspetta_libero()
            if not i: aspetta(lambda: len(leggi(n)['frames']) == 12, 20)
        m = celle(n); Q = misura(n); g = [leggi(n)['fogli'][k]['griglia'] for k in dict.fromkeys(str(x['g']) for x in m)]; ok({'': 'uno dopo l\'altro', 'sfiorata': 'col rettangolo sfiorato dopo il primo', 'trova': 'con find the grid a ogni foglio'}[come] + ': 36 celle, una misura sola', len(m) == 36 and {(x['w'], x['h']) for x in m} == {(340, 340)} and len({(round(x['gx'], 2), round(x['gy'], 2), x['m']) for x in g}) == 1, ({(x['w'], x['h']) for x in m}, [(x['gx'], x['gy']) for x in g])); ok('  ogni crocetta nello stesso punto', accordo(Q) < .5 and np.abs(gradi(Q)).max() < .05, racconta(Q))
    print('   la sua animazione, com\'e\' adesso'); j = json.load(open(SUA)); n = AN.nuova('Sua'); d_ = AN._dir(n); j['export'] = []; j['preset'] = ''; F = j['fogli']; pose = {}
    for (k, f), s in zip(F.items(), TRE): cv2.imwrite(os.path.join(d_, 'sheets', k + '.png'), s); pose[int(k)] = [(RG.posa(s, D, c, g)[0], GR.cella(c, g), s) for c, g in ((f['campo'], f['griglia']), (next(iter(F.values()))['campo'], next(iter(F.values()))['griglia']))]
    import dritto
    for f, m in j['file'].items():
        if m.get('g') not in pose: continue
        v = min((AN._cella(s, D, o[m['gi']], z, (m['w'], m['h']), dritto.colore(s, D), 'croci') for o, z, s in pose[m['g']]), key=lambda v: max(abs(p - q) for p, q in zip(v['q'], m['q']))); open(os.path.join(d_, 'frames' if any(x['f'] == f for x in j['frames']) else 'removed', f + '.png'), 'wb').write(v['png'])
        if f == '0018': dd = np.abs(cv2.imdecode(np.frombuffer(v['png'], np.uint8), 1).astype(int) - cv2.imread('/tmp/griglia3/frame_0018.png')); ok('  il fotogramma 18 rifatto dal foglio e\' il suo', dd.mean() < .1, f'differenza media {dd.mean():.3f}, massima {dd.max()}')
    for x in j['frames']:
        if x.get('m'): al = cv2.imread('/tmp/griglia3/matte_0018_a_mano.png', 0) if x['f'] == '0018' else cv2.GaussianBlur(cv2.dilate(inchiostro(fotogramma(n, x['f'])).astype(np.uint8), np.ones((3, 3), np.uint8)) * 255, (0, 0), .6); cv2.imwrite(os.path.join(d_, 'matte', f"{x['f']}_h{x['m']}.png"), al)
    json.dump(j, open(os.path.join(d_, 'anim.json'), 'w')); fr = leggi(n)['frames']; a_ = foto(n); hh = {x['f']: open(os.path.join(d_, 'matte', f"{x['f']}_h{x['m']}.png"), 'rb').read() for x in fr if x.get('m')}; prima = {x['k']: copre(n, x) for x in fr if x.get('m')}
    P0 = misura(n); r = allinea(n, []); Q = misura(n); a1 = leggi(n)['frames']; ok('  ALIGN: le 13 voci del foglio 2 rimaste indietro si muovono coi loro contorni', r['mossi'] == r['croci'] == 13 and r['gia'] == 26 and len(a1) == 39, r); ok('  adesso una misura sola, e a registro', {(m['w'], m['h']) for m in celle(n)} == {(340, 340)} and accordo(Q) < .5, f'prima {racconta(P0)}; dopo {racconta(Q)}')
    dopo = {x['k']: copre(n, x) for x in a1 if x.get('m')}; x18 = next(x for x in fr if x['f'] == '0018')['k']; ok('  il contorno vero del 18 copre lo stesso inchiostro', abs(dopo[x18][0] - prima[x18][0]) < .003 and abs(dopo[x18][1] - prima[x18][1]) < .003, f'inchiostro coperto {prima[x18][0]:.4f} -> {dopo[x18][0]:.4f}, contorno sull\'inchiostro {prima[x18][1]:.4f} -> {dopo[x18][1]:.4f}'); ok('  e tutti gli altri', set(dopo) == set(prima) and all(abs(dopo[k][i] - prima[k][i]) < .012 for k in prima for i in (0, 1)), round(max(abs(dopo[k][i] - prima[k][i]) for k in prima for i in (0, 1)), 4))
    st = AN.stato(n); ok('  restano ritoccati a mano; le copie dividono lo stesso contorno', all(st['file'][x['f']]['mano'] and st['file'][x['f']]['m'] == 'own' for x in st['frames'] if '_' in x['f']) and len({(x['f'], x['m']) for x in a1 if x['k'] in (23, 38)}) == 1); AN.annulla(n); b_ = foto(n); ok('  UNDO: le voci, i file, i contorni di prima', leggi(n)['frames'] == fr and all(b_.get(k) == v for k, v in a_.items() if k != 'anim.json') and all(open(os.path.join(d_, 'matte', f"{x['f']}_h{x['m']}.png"), 'rb').read() == hh[x['f']] for x in fr if x.get('m'))); AN.annulla(n, True); ok('  REDO', leggi(n)['frames'] == a1); r = allinea(n, []); ok('  di nuovo ALIGN: niente', r['mossi'] == 0 and r['gia'] == 39, r)
    print('l. RESCAN del foglio 2 coi contorni a mano'); k0 = next(x['k'] for x in a1 if x['f'] == a1[14]['f']); base = {x['k']: copre(n, x) for x in a1 if x.get('m')}
    for k, a, dx, dy, px in ((1, .8, 1.5, -1, 340), (2, -.6, -1, 1.5, 680), (4, .4, 1, 1, 1360)):
        fr = leggi(n)['frames']; hh = foto(n); AN.imposta(n, px=[px, px]); AN.da_foglio(n, nuova_passata(TRE[1], k, a, dx, dy), D * k, al_posto=k0); a2_ = leggi(n)['frames']; S = [x for x in a2_ if leggi(n)['file'][x['f']]['gi'] is not None and x['k'] in base and x['k'] in range(16, 26) or x['k'] in (38, 39, 40)]; st = AN.stato(n); V = {x['k']: st['file'][x['f']] for x in st['frames']}
        c_ = {x['k']: copre(n, x) for x in S if x.get('m')}; e = max(abs(c_[q][i] - base[q][i]) for q in c_ for i in (0, 1)); u = [float((c_[q][2] != base[q][2]).sum() / cv2.morphologyEx(base[q][2].astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)).sum() * 2) for q in c_]
        ok(f'  a {D * k} dpi: 13 contorni sui fotogrammi nuovi di {px} px, sullo stesso inchiostro', len(c_) == 13 and e < .02 and {(leggi(n)['file'][x['f']]['w'], leggi(n)['file'][x['f']]['h']) for x in S} == {(px, px)}, f'il 18: {c_[x18][0]:.4f} coperto, {c_[x18][1]:.4f} sull\'inchiostro; differenza massima {e:.4f}; bordo spostato al massimo di {max(u):.2f} px (su 340)'); ok('  segnati da guardare, e sempre ritoccati a mano', all(V[x['k']]['mano'] and V[x['k']]['m'] == 'ok' and not V[x['k']]['sicuro'] for x in S))
        al = cv2.imread(os.path.join(d_, 'matte', '{f}_h{m}.png'.format(**next(x for x in a2_ if x['k'] == x18))), 0); g_ = float(((al > 25) & (al < 230)).sum() / cv2.morphologyEx((al > 127).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)).sum() * 2); ok('  il bordo resta netto', g_ < 2.5, f'{g_:.2f} pixel di sfumatura, contorno di {al.shape[1]} px'); SHOT and cv2.imwrite(os.path.join(SHOT, f'c18_{k}.png'), np.hstack([fotogramma(n, next(x for x in a2_ if x['k'] == x18)['f']), cv2.merge([cv2.resize(al, (px, px))] * 3)]))
        if k == 4: AN.pennello(n, x18, [[.5, .5]], .02, True); st = AN.stato(n); ok('  ritoccato: non e\' piu\' da guardare', next(st['file'][x['f']]['m'] for x in st['frames'] if x['k'] == x18) == 'own'); AN.annulla(n)
        AN.annulla(n); ok('  UNDO: le voci e i contorni di prima', leggi(n)['frames'] == fr and all(foto(n).get(q) == v for q, v in hh.items() if q != 'anim.json')); AN.imposta(n, px=[340, 340])
    AN.da_foglio(n, TRE[0], D, al_posto=k0); ok('  un altro foglio al suo posto: i contorni di quei disegni non restano', sum('m' in x for x in leggi(n)['frames'] if x['k'] in range(16, 26)) < 5, [x.get('m') for x in leggi(n)['frames'] if x['k'] in range(16, 26)])


def aspetta_libero(): time.sleep(.3); aspetta(lambda: not json.load(urllib.request.urlopen(U + '/api/state', timeout=30))['busy'])
def rigida(b, d, c, g, **k): o = GR.posa(b, d, c, g); return ([(*q, None, '') for q in o[0]], *o[1:])                       # come si tagliava prima: solo girate e spostate


def a2():
    print('a2. la griglia trovata da SCN, foglio dopo foglio, dallo scanner finto'); n = api('nuova', nome='Da sola')['anim']['nome']; api('imposta', nome=n, taglio=False, dpi=150)
    for i, s in enumerate((S1, S2, S3)):
        cv2.imwrite(VETRO, s); assert api('scansiona', nome=n)['ok']; aspetta_libero()
        if i == 0: aspetta(lambda: len(leggi(n)['frames']) == 12, 20)
    a_ = leggi(n); Q = misura(n); m = celle(n); ok('tre fogli, 36 fotogrammi, nessun tasto premuto in piu\'', len(m) == 36 and a_['griglia']['c'] == 3); ok('due celle qualsiasi, di qualsiasi foglio: le crocette nello stesso punto', accordo(Q) < .5 and np.abs(gradi(Q)).max() < .05, racconta(Q)); ok('tutte tirate sulle loro quattro crocette', all(x['rg'] == 'croci' and x['fit'] for x in m)); d = vere(n); ok('i fotogrammi sono i pixel di quel posto', d < 1, f'{d:.2f}')
    # le stesse, tagliate come prima, e poi ALIGN
    t = GR.trova(S1, D); n = AN.nuova('Da sola, prima'); AN.imposta(n, griglia=t['g'], campo=t['campo'], taglio=False); era = RG.posa; RG.posa = rigida
    try: [AN.da_foglio(n, s, D) for s in (S1, S2, S3)]
    finally: RG.posa = era
    P0 = misura(n); f = leggi(n)['frames']; r = allinea(n, []); Q = misura(n); ok('prima, solo girate e spostate; ALIGN le tira sulle crocette', r['croci'] == 36 and accordo(Q) < .5, f'prima {racconta(P0)}; dopo {racconta(Q)}; solo i due fogli veri: prima {racconta(P0[:24])}, dopo {racconta(Q[:24])}'); r = allinea(n, []); ok('  di nuovo: niente si muove', r['mossi'] == 0 and r['gia'] == 36, r); AN.annulla(n); ok('  UNDO', leggi(n)['frames'] == f)


def guardia():
    print('a3. i segni fuori posto: la cella si gira e si sposta e basta'); t = GR.trova(S1, D); K = {(0, 0): (3, (1.2, 0)), (2, 3): (0, (0, -1.0))}; vera = GR.trova
    def finta(b, d):                                                                      # le crocette vere, due spostate dal programma: un lato cambierebbe di quasi il 2%
        t = vera(b, d); t['nodi'] = dict(t['nodi'])
        for (i, j), (k, v) in K.items(): t['nodi'][i, j, k] = t['nodi'][i, j, k] + np.array(v)
        del t['nodi'][1, 1, 2]; return t
    n = AN.nuova('Guardia'); AN.imposta(n, griglia=t['g'], campo=t['campo'], taglio=False); GR.trova = finta
    try: AN.da_foglio(n, S1, D); q = RG.posa(S1, D, t['campo'], t['g'])[0]
    finally: GR.trova = vera
    m = celle(n); ok('le due celle coi segni spostati, e quella con tre: solo girate e spostate', [i for i, x in enumerate(m) if not x['fit']] == [0, 4, 11] and [x[4] for x in q if x[4]] == ['misura', 'segni', 'misura'] and all(x['rg'] == 'croci' for x in m)); z = [np.float64(m[i]['q']).reshape(4, 2) for i in (0, 4, 11)]; mis = GR.cella(t['campo'], t['g']); ok('  e tengono la loro misura', all(abs(np.hypot(*(a[1] - a[0])) - mis[0]) < .001 and abs(np.hypot(*(a[2] - a[0])) - mis[1]) < .001 for a in z))
    log = open(os.path.join(TMP, 'log.txt'), encoding='utf-8').read(); x = "3 celle su 12 solo girate e spostate: 2 cambierebbero misura di piu' del 1%, 1 con meno di quattro segni"; ok('  il registro lo dice', x in log, [l[21:] for l in log.splitlines() if 'solo girate' in l][-1:])
    A = np.float64([[0, 0], [60, 0], [0, 50], [60, 50]]); s_ = lambda *v: RG.adatta(A, A + np.float64(v)); ok('i limiti: 1% di un lato, 1,5 gradi', s_((0, 0), (.55, 0), (0, 0), (.55, 0)) == '' and s_((0, 0), (.65, 0), (0, 0), (.65, 0)) == 'misura' and s_((0, 0), (-.65, 0), (0, 0), (-.65, 0)) == 'misura' and s_((0, 0), (0, 0), (1.2, 0), (1.2, 0)) == '' and s_((0, 0), (0, 0), (1.5, 0), (1.5, 0)) == 'squadra')


def mano():
    print('a4. la griglia cambiata a mano: si vedono subito le celle vere'); n = a_mano('Cambiata'); AN.da_foglio(n, S1, D); a_ = leggi(n); c0, g0 = a_['campo'], a_['griglia']; passo = lambda a: [p + a['griglia'][k] for p, k in zip(GR.passo(a['campo'], a['griglia']), ('gx', 'gy'))]; P0 = passo(a_); w0 = GR.passo(c0, g0)[0]
    AN.imposta(n, griglia=g0, campo=[c0[0] + 4, c0[1], c0[2] - 4, c0[3]]); a_ = leggi(n); ok('un lato tirato di 4 mm resta li\', ogni cella si stringe di 4 mm da quella parte, e il fotogramma resta della sua misura: l\'altezza segue', np.allclose(a_['campo'][::2], [c0[0] + 4, c0[2] - 4], atol=.01) and a_['px'] == [360, 376] and abs(np.divide(*GR.cella(a_['campo'], a_['griglia'])) / (360 / 376) - 1) < .01 and np.allclose(passo(a_), P0, atol=.01) and abs(GR.passo(a_['campo'], a_['griglia'])[0] - w0 + 4) < .01, (a_['campo'], a_['griglia']['gx']))
    AN.imposta(n, griglia=dict(a_['griglia'], gx=3.0), campo=a_['campo']); a_ = leggi(n); ok('uno spazio scritto resta quello, il passo e\' sempre delle crocette', a_['griglia']['gx'] == 3 and np.allclose(passo(a_), P0, atol=.01)); AN.da_foglio(n, S3, D); b_ = leggi(n); ok('  e si taglia quello che si vedeva', np.allclose(GR.cella(a_['campo'], a_['griglia']), GR.cella(b_['campo'], b_['griglia']), atol=.01) and a_['px'] == [360, 376] and [round(v * D / 25.4) for v in GR.cella(b_['campo'], b_['griglia'])] == [348, 364] and (celle(n)[-1]['w'], celle(n)[-1]['h']) == (348, 362), (a_['px'], celle(n)[-1]['w'], celle(n)[-1]['h'], 'la passata a 150 dpi non ne ha 360: dallo scanner sale di passo'))
    n = AN.nuova('Larga'); AN.imposta(n, griglia=dict(G, gx=0, gy=0), campo=[9, 13, 196, 268], taglio=False); AN.da_foglio(n, S1, D); AN.da_foglio(n, S2, D); a_ = leggi(n); Q = misura(n); ok('celle piu\' larghe del passo: strette fino al passo, mai uno spazio sotto zero', a_['griglia']['gx'] == 0 and a_['griglia']['gy'] == 0 and a_['griglia']['stretta'] and np.allclose(GR.passo(a_['campo'], a_['griglia']), P0, atol=.01), (a_['campo'], a_['px'])); ok('  il fotogramma ha la misura della cella', {(m['w'], m['h']) for m in celle(n)} == {tuple(a_['px'])} and accordo(Q) < .5, racconta(Q))
    AN.imposta(n, griglia=a_['griglia'], campo=[a_['campo'][0], a_['campo'][1], a_['campo'][2] - 5, a_['campo'][3] - 5]); ok('  tirata piu\' stretta: non lo dice piu\'', 'stretta' not in leggi(n)['griglia'] and leggi(n)['griglia']['gx'] > 4)
    AN.imposta(n, griglia=leggi(n)['griglia'], campo=[20, 20, 60, 60]); a_ = leggi(n); ok('un rettangolo che coi segni non c\'entra: resta li\', con le proporzioni del fotogramma', np.allclose([a_['campo'][i] + a_['campo'][i + 2] / 2 for i in (0, 1)], 50, atol=.01) and 'rif' not in a_['griglia'] and a_['px'] == [366, 392])


CARTA = (180.0, 262.0)                                                               # millimetri
def su_coperchio(im, a, x, y, da=(16, 17), carta=CARTA):
    """il foglio ritagliato, appoggiato storto su un coperchio grigio -> (scansione, dove finisce un punto del foglio)"""
    w, h = (round(v * mm) for v in carta); q = im[round(da[1] * mm):, round(da[0] * mm):][:h, :w]; h, w = q.shape[:2]; M = cv2.getRotationMatrix2D(((w - 1) / 2, (h - 1) / 2), -a, 1); M[:, 2] += (x * mm, y * mm); H, W = S1.shape[:2]
    k = cv2.warpAffine(np.ones(q.shape[:2], np.float32), M, (W, H), flags=cv2.INTER_LINEAR)[..., None]; b = cv2.warpAffine(q, M, (W, H), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE).astype(np.float32); r = np.random.default_rng(3)
    return (cv2.GaussianBlur(b * k + (205., 208., 206.) * (1 - k), (0, 0), .5) + r.normal(0, 1, b.shape)).clip(0, 255).astype(np.uint8), M


def b():
    print('b. senza crocette'); n = a_mano('Senza'); V1, V2 = senza(S1), senza(S2); ok('coperte davvero', not RG.croci(V1, D) and not RG.croci(V2, D)); AN.da_foglio(n, V1, D); AN.da_foglio(n, V2, D); a = leggi(n)
    ok('fogli veri, la carta copre il vetro, nessun bordo: la griglia resta dov\'era', a['campo'] == CAMPO and a['griglia']['a'] == 0 and {m['rg'] for m in celle(n)} == {''}); x0, y0 = [int(round((v + CAMPO[i] + GR.passo(CAMPO, G)[i] / 2) * mm - .5 - ((360, 376)[i] - 1) / 2)) for i, v in enumerate((0, 0))]; ok('  gli stessi pixel di prima', np.array_equal(cv2.imread(os.path.join(R, n, 'frames', a['frames'][0]['f'] + '.png')), V1[y0:y0 + 376, x0:x0 + 360]))
    P0 = [su_coperchio(s, *k) for s, k in ((V1, (.4, 15, 14)), (V2, (-1.1, 19, 11)), (V1, (1.7, 12, 18)))]; c = [15.0, 16.0, 176.0, 250.0]; n = AN.nuova('Carta'); AN.imposta(n, griglia=dict(G), campo=c, taglio=False); [AN.da_foglio(n, s, D) for s, _ in P0]; m = celle(n); ok('la carta coi bordi in vista: presa dai bordi, tutti e tre i fogli', [m[i]['rg'] for i in (0, 12, 24)] == ['carta'] * 3, [m[i]['rg'] for i in (0, 12, 24)])
    # gli angoli di ogni cella riportati sul foglio: devono cadere nello stesso punto della carta
    A = np.array([[cv2.transform((np.float64(x['q']).reshape(1, 4, 2) * mm - .5), cv2.invertAffineTransform(P0[k][1]))[0] for x in m[12 * k:12 * k + 12]] for k in range(3)]); e = max(float(np.hypot(*(A[k] - A[0]).transpose(2, 0, 1)).max()) for k in (1, 2)); ok('  a registro sui bordi', e < 2, f'{e:.2f} px al massimo fra un foglio e l\'altro'); d = vere(n); ok('  i pixel sono quelli', d < 1, f'{d:.2f}')


def b2():
    s1, s2, s3 = [su_coperchio(s, *k, (7, 9), (200, 278)) for s, k in ((S1, (.4, 7, 8)), (senza(S2), (-.6, 9, 9)), (S2, (.9, 6, 10)))]; n = AN.nuova('Mista carta'); AN.imposta(n, griglia=dict(G), campo=[13.0, 15.0, 188.0, 263.0], taglio=False); era = RG.posa; RG.posa = lambda b, d, c, g, **k: ([(float(x), float(y), 0, None, '') for x, y in GR.centri(c, g)], c, g, '')
    try: [AN.da_foglio(n, s, D) for s, _ in (s1, s2, s3)]
    finally: RG.posa = era
    r = allinea(n, []); m = celle(n); A = np.array([[cv2.transform((np.float64(x['q']).reshape(1, 4, 2) * mm - .5), cv2.invertAffineTransform(p[1]))[0] for x in m[12 * k:12 * k + 12]] for k, p in enumerate((s1, s2, s3))]); e = [float(np.hypot(*(A[k] - A[0]).transpose(2, 0, 1)).max()) for k in (1, 2)]
    ok('ALIGN, fogli misti: due sulle crocette e quello senza sui bordi della carta, allo stesso posto della carta (la stampa vera non e\' in squadra: 1 mm sul foglio intero)', r['croci'] == 24 and r['carta'] == 12 and max(e) < 8, (r, [round(v, 2) for v in e]))


def c():
    print('c. ALIGN su un\'animazione tagliata come prima'); n = vecchia('Vecchia', (S1, S2, S3)); P0 = misura(n); ok('prima: la griglia dov\'era', {m['rg'] for m in celle(n)} == {''} and accordo(P0) > 5, racconta(P0) + f'; solo i fogli 1 e 2: {racconta(P0[:24])}'); prima = foto(n); fr = leggi(n)['frames']; z = AN.annulla
    AN.tieni(n, [fr[3]['k']], v=4); AN.copia(n, [fr[5]['k']]); prima = foto(n); fr = leggi(n)['frames']; visti = []
    r = allinea(n, [], lambda i, t: visti.append((i, t))); Q = misura(n); ok('tutte spostate, sulle crocette', r['mossi'] == r['croci'] == 37 and not r['no'], r); ok('dopo: a registro', accordo(Q) < .5 and np.abs(gradi(Q)).max() < .05, racconta(Q)); d = vere(n); ok('  i pixel sono quelli', d < 1, f'{d:.2f}'); ok('  dice a che punto e\'', visti[0] == (0, 37) and visti[-1] == (37, 37) and len(visti) == 38)
    a1 = leggi(n); ok('le tenute e le chiavi restano, la copia e\' ancora una copia', [(x['k'], x['t']) for x in a1['frames']] == [(x['k'], x['t']) for x in fr] and a1['frames'][5]['f'] == a1['frames'][6]['f']); ok('anche la griglia per il prossimo foglio', 'rif' in a1['griglia']); AN.da_foglio(n, S1, D); Q = misura(n); ok('  che viene a registro con gli altri', accordo(Q) < .5, racconta(Q)); z(n)
    dopo = foto(n); u = z(n); f = foto(n); ok('f. UNDO, un passo solo: tutto com\'era', u['cosa'] == 'align' and leggi(n)['frames'] == fr and all(f.get(k) == v for k, v in prima.items() if k != 'anim.json') and (leggi(n)['campo'], leggi(n)['griglia']) == (CAMPO, dict(leggi(n)['griglia'])) and 'rif' not in leggi(n)['griglia'], [k for k, v in prima.items() if f.get(k) != v]); z(n, True); ok('   REDO', foto(n) == dopo); z(n)
    q = foto(n); conto = [0]
    def fermo(): conto[0] += 1; return conto[0] > 20
    r = allinea(n, [], fermo=fermo); ok('f. stop a meta\': niente e\' cambiato, nemmeno un file', r is None and foto(n) == q)
    # un contorno dipinto a mano
    AN.imposta(n, taglio=True); AN._cambia(n, lambda a: a['frames'][2].update(m=AN._scrivi_mano(AN._dir(n), a, a['frames'][2]['f'], np.full((376, 360), 255, np.uint8)))); e = leggi(n)['frames'][2]; r = allinea(n, []); ok('un contorno dipinto a mano segue il suo fotogramma', r['croci'] == 37 and (y := leggi(n)['frames'][2])['f'] != e['f'] and y['m'] != e['m'] and cv2.imread(os.path.join(R, n, 'matte', f"{y['f']}_h{y['m']}.png"), 0).min() == 255, r); z(n)
    ks = [x['k'] for x in fr[:3] + fr[14:16]]; AN.automatico(n, [e['k']]); r = allinea(n, ks); ok('solo i scelti', r['mossi'] == 5 and sum(x != y for x, y in zip(leggi(n)['frames'], fr)) == 5, r); z(n)
    n = vecchia('Senza passate', (S1, S2)); a = leggi(n); shutil.rmtree(os.path.join(R, n, 'sheets')); os.makedirs(os.path.join(R, n, 'sheets')); r = allinea(n, []); ok('senza le passate intere: niente si muove, e lo dice', r['mossi'] == 0 and r['senza'] == 24 and leggi(n)['frames'] == a['frames'], r)
    # una griglia presa dalle crocette in un'altra animazione, ma con un foglio in mezzo che non le ha
    n = vecchia('Mista', (S1, senza(S2), S2)); r = allinea(n, []); m = celle(n); ok('un foglio senza segni in mezzo: resta dov\'e\', gli altri a registro', r['croci'] == 24 and r['fermi'] == 12 and [x['rg'] for x in m[::12]] == ['croci', '', 'croci'], r)


def g():
    print('g. la passata tenuta'); n = a_mano('Tenuta'); k = AN.da_foglio(n, S1, D); AN.da_foglio(n, S2, D); a = leggi(n); q = str(a['file'][a['frames'][0]['f']]['g']); p = os.path.join(R, n, 'sheets', q + '.png'); ok('senza perdita', np.array_equal(cv2.imread(p), S1) and len(a['fogli']) == 2); prima = foto(n)
    AN.togli(n, k[:11]); ok('undici celle su dodici: resta', os.path.exists(p)); AN.togli(n, k[11:]); ok('tolta l\'ultima: va in removed', not os.path.exists(p) and os.path.exists(os.path.join(R, n, 'removed', f'sheet_{q}.png'))); AN.annulla(n); AN.annulla(n); ok('UNDO: celle e passata, gli stessi file', {k: v for k, v in foto(n).items() if k != 'anim.json'} == {k: v for k, v in prima.items() if k != 'anim.json'} and leggi(n)['frames'] == a['frames'])
    AN.togli(n, k); AN.svuota(); ok('"delete for good": via anche dal disco', not os.listdir(os.path.join(R, n, 'removed')) and len(leggi(n)['fogli']) == 1)
    # anim.json di un estraneo
    p = os.path.join(R, n, 'anim.json'); j = json.load(open(p)); g1 = next(iter(j['fogli'])); buono = json.dumps(j); male = []; F = os.path.join(TMP, 'altrui.png'); cv2.imwrite(F, S1)
    for cosa, fa in (('chiave percorso', lambda j: j['fogli'].update({'../../altrui': j['fogli'][g1]})), ('fogli testo', lambda j: j.update(fogli='x')), ('misura falsa', lambda j: j['fogli'][g1].update(w=60000, h=60000)), ('dpi NaN', lambda j: j['fogli'][g1].update(dpi=float('nan'))), ('griglia', lambda j: j['fogli'][g1].update(griglia={'c': 9e9})),
                     ('cella fuori', lambda j: j['file'][j['frames'][0]['f']].update(gi=10**6)), ('angoli', lambda j: j['file'][j['frames'][0]['f']].update(q=['x'] * 8, rg=5)), ('spazio sotto zero', lambda j: j['griglia'].update(gx=-900)), ('carta', lambda j: j['griglia'].update(carta={'a': 'x', 'lati': {'top': 5, '../x': [1, 2]}}))):
        j = json.loads(buono); fa(j); json.dump(j, open(p, 'w'))
        try: AN.stato(n); AN.pulisci(); AN.allinea(n, [])
        except AN.Errore: pass
        except Exception as e: male.append(f'{cosa}: {type(e).__name__} {e}')
    open(p, 'w').write(buono); s = os.path.join(R, n, 'sheets', g1 + '.png'); os.rename(s, s + '.x'); os.symlink(F, s); r = allinea(n, []); os.remove(s); os.rename(s + '.x', s); ok('anim.json rovinato: nessun errore di programma', not male and os.path.exists(F), male); ok('un collegamento al posto della passata: non si apre', r['senza'] == 12 and r['mossi'] == 0, r)
    # split sheet e file: la passata resta anche li'
    n = AN.nuova('Divisa'); AN.imposta(n, taglio=False); k = AN.da_scansione(n, S1, D)[0]; AN.dividi(n, k, dict(G), CAMPO); a = leggi(n); q = str(celle(n)[0]['g']); ok('split sheet: tenuta anche li\', a registro', np.array_equal(tenuta(n, q), S1) and {m['rg'] for m in celle(n)} == {'croci'} and accordo(misura(n)) < .5, racconta(misura(n)))
    cv2.imwrite(os.path.join(TMP, 'x.png'), S1)
    for d in (150, 300, 600):
        im = S1 if d == 150 else cv2.resize(S1, None, fx=d / D, fy=d / D, interpolation=cv2.INTER_CUBIC); r = np.random.default_rng(0); im = im if d == 150 else np.vstack([(im[i:i + 500] + r.normal(0, 2, im[i:i + 500].shape)).clip(0, 255).astype(np.uint8) for i in range(0, len(im), 500)])
        t = time.time(); b_ = len(AN._png_scan(im, d)); print(f'      un A4 a {d} dpi: {b_ / 1e6:.1f} MB, scritto in {time.time() - t:.1f} s' + ('' if d == 150 else ' (foglio vero ingrandito, con la grana di uno scanner)'))


def d():
    print('d. fogli interi, un disegno per foglio'); mosse = [(0, 0, 0), (1.2, 2.5, -1.5), (-.8, -3, 2), (3, 1, 4), (.3, 0, 0), (-2.2, 4, -3)]; n = AN.nuova('Interi'); AN.imposta(n, taglio=False)
    for q in mosse: AN.da_scansione(n, storto(S1, *q) if any(q) else S1, D)
    AN.da_scansione(n, storto(senza(S1), 1, 2, 1), D); prima = leggi(n)['frames']; r = allinea(n, []); a = leggi(n); W, H = AN.tela(a); C0 = np.array(RG.croci(S1, D)); peggio = [0, 0]
    ok('cinque a posto, quella senza crocette lasciata', r['mossi'] == r['croci'] == 5 and r['no'] == [7] and a['frames'][6] == prima[6] and a['frames'][0] == prima[0], r)
    for x, q in zip(a['frames'][1:6], mosse[1:]):
        h, w = S1.shape[:2]; M = cv2.getRotationMatrix2D(((w - 1) / 2, (h - 1) / 2), -q[0], 1); M[:, 2] += (q[1] * mm, q[2] * mm); p = cv2.transform(C0[None], M)[0]; p = manda(p, AN.matrice(a, AN.pezzo(x), W, H, w, h)); p0 = manda(C0, AN.matrice(a, a['frames'][0]['f'], W, H, w, h)); t = RG.rigido(p0, p); peggio = [max(peggio[0], float(np.hypot(*(p - p0).T).max())), max(peggio[1], abs(t[0]))]
    ok('rimesse sul primo', peggio[0] < .5 and peggio[1] < .03, f'{peggio[0]:.3f} px, {peggio[1]:.4f} gradi'); ok('mai la scala, le scansioni non si toccano', all(np.array_equal(cv2.imread(os.path.join(R, n, 'frames', x['f'] + '.png')), storto(S1, *q) if any(q) else S1) for x, q in zip(a['frames'], mosse))); r = allinea(n, []); ok('di nuovo: niente da muovere, e lo dice', r['mossi'] == 0 and r['gia'] == 5 and leggi(n)['frames'] == a['frames'], r); AN.annulla(n); ok('UNDO', leggi(n)['frames'] == prima)
    n = AN.nuova('Due stampe'); AN.imposta(n, taglio=False); AN.da_scansione(n, S1, D); AN.da_scansione(n, S2, D); r = allinea(n, []); x = leggi(n)['frames'][1]; ok('due scansioni VERE della stessa stampa: combaciano', r['croci'] == 1, {k: x.get(k) for k in 'xya'}); im = cv2.resize(S1, None, fx=1.02, fy=1.02)[:1755, :1276]; AN.da_scansione(n, im, D); r = allinea(n, []); ok('una stampa piu\' grande del 2%: rifiutata, mai ridotta', r['no'] == [3], r)


def e():
    print('e. stop motion senza crocette'); n = AN.nuova('Normale'); w, h = 700, 900; ims = []
    for a_, x, y in ((0, 0, 0), (2, 3, -2), (-1.5, -4, 3)):
        im = np.full((h, w, 3), 228, np.uint8); p = cv2.boxPoints(((w / 2 + x * mm, h / 2 + y * mm), (420, 600), a_)); cv2.fillPoly(im, [np.round(p * 16).astype(np.int32)], (246, 246, 246), cv2.LINE_AA, 4); cv2.polylines(im, [np.round(p * 16).astype(np.int32)], True, (190, 190, 190), 1, cv2.LINE_AA, 4); cv2.circle(im, (350 + int(5 * x), 450), 40, (30, 30, 30), 3); ims.append(im); AN.da_scansione(n, im, D)
    a_ = leggi(n); d_ = AN._dir(n); q = [AN._giro_di(d_, a_, x) for x in a_['frames']]; att = []
    for z in q[1:]: v = {}; m = AN._combacia(z[0], q[0][0]); AN._muovi(v, m[1], m[2], m[0]); att.append(v)
    r = allinea(n, []); b_ = leggi(n)['frames']; ok('ALIGN: il conto di sempre, gli stessi numeri', r['mossi'] == 2 and not r['croci'] + r['carta'] and [{k: x[k] for k in 'xya' if k in x} for x in b_[1:]] == att, att); ok('le scansioni sono i pixel della passata', all(np.array_equal(cv2.imread(os.path.join(R, n, 'frames', x['f'] + '.png')), im) for x, im in zip(b_, ims))); ok('niente passate tenute', not leggi(n)['fogli'] and not os.listdir(os.path.join(R, n, 'sheets')))


def finestra():
    print('h. la finestra')
    try: from playwright.sync_api import sync_playwright
    except ImportError: print('  SALTATE: manca Playwright'); return
    n = vecchia('Finestra', (S1, S2)); err = []
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1600, 'height': 940}); pg.on('pageerror', lambda e: err.append(str(e))); pg.add_init_script("localStorage.setItem('scn_lang','en');localStorage.setItem('scn_job','anim')"); api('apri', nome=n); pg.goto(U + '/'); pg.wait_for_timeout(3500); pg.keyboard.press('Escape'); pg.wait_for_timeout(300); riga = lambda: pg.inner_text('#anBarN')
        def va(): pg.evaluate("$('#anBar').hidden=true"); pg.click('#anSel [data-a=allinea]'); aspetta(lambda: pg.is_visible('#anBar'), 60); return riga()
        t = va(); pg.wait_for_timeout(800); ok('ALIGN dice che cosa ha usato', t == '24 frames put in register on the printed crosses' and pg.is_visible('#anBarU'), t); SHOT and (os.makedirs(SHOT, exist_ok=True), pg.screenshot(path=os.path.join(SHOT, 'align.png'))); t = va(); ok('di nuovo: niente si e\' mosso, senza undo', t == 'Nothing moved · 24 already in place' and not pg.is_visible('#anBarU'), t)
        api('annulla', nome=n); shutil.rmtree(os.path.join(R, n, 'sheets')); pg.wait_for_timeout(500); t = va(); ok('senza le passate intere', t.startswith('Nothing moved · 24 left where they were: the whole sheet was not kept') and not pg.is_visible('#anBarU'), t); # il vetro: una griglia a mano troppo larga, poi un lato tirato
        m = AN.nuova('Vetro'); AN.imposta(m, griglia=dict(G, gx=0, gy=0), campo=[9, 13, 196, 268], taglio=False); AN.da_foglio(m, S1, D); AN.vetro_salva(m, S1, [S1.shape[1] / mm, S1.shape[0] / mm]); api('apri', nome=m); pg.reload(); pg.wait_for_timeout(3000); pg.keyboard.press('Escape'); pg.click('#anVista [data-v=vetro]'); pg.wait_for_timeout(900); t = pg.inner_text('#anGt'); ok('celle strette: la riga sotto il vetro lo dice', t.endswith('· narrowed to fit the marks') and pg.evaluate("$('#anGt').scrollWidth<=$('#anGt').clientWidth") and pg.input_value('.angs[data-g=gx] input') == '0', t); SHOT and pg.screenshot(path=os.path.join(SHOT, 'vetro.png'))
        q = pg.locator('#anC [data-h=e]').bounding_box(); x, y = q['x'] + q['width'] / 2, q['y'] + q['height'] / 2; pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x - 12, y, steps=4); c1 = pg.evaluate('anCampo()'); g1 = leggi(m)['griglia']; pg.mouse.up(); pg.wait_for_timeout(1200); c2 = pg.evaluate('anCampo()'); g2 = pg.evaluate('anGri()'); w = GR.passo(c2, g2)[0]
        ok('un lato lasciato: resta li\', e le celle prendono il passo delle crocette senza PREVIEW', all(abs(u - v) < .01 for u, v in zip(c1[::2], c2[::2])) and abs(w + g2['gx'] - 61.983) < .01 and g2['gx'] > 1 and g1['gx'] == 0 and 'narrowed' not in pg.inner_text('#anGt'), (c1, c2, g2['gx'])); ok('nessun errore nella pagina', not err, err[:3]); b.close()


try:
    su(); tenta('a', a); [tenta(f.__name__, f) for f in (a2, tre, guardia, mano)]; [tenta(f.__name__, f) for f in (b, b2, c, d, e, g)]; tenta('la finestra', finestra)
finally:
    try: P.kill(); P.wait()
    except Exception: pass
    os.chdir('/'); shutil.rmtree(TMP, ignore_errors=True)
print('\nTUTTO BENE' if not KO else f'\n{len(KO)} NON VANNO: ' + ' · '.join(KO)); sys.exit(1 if KO else 0)
