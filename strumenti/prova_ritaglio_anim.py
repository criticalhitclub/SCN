"""SCN - PROVA DELL'EDITOR DEL CONTORNO di ANIMATION (EDIT CUT-OUT) con gli strumenti del laboratorio di taglio (5.34) (strumento di sviluppo).

I fotogrammi sono veri: il secondo foglio di disegni a pennarello, diviso in 12 dalla sua griglia. Lo scanner e' finto. Archivio provvisorio e server su una porta libera.
  1. il motore (animatte.ritocca): smart edge si ferma al bordo vero, SNAP rimette il taglio entro un pixel, SMOOTH non tocca niente lontano, i segni sottili restano
  2. dal server: exact dipinge quello che si dipinge, UNDO e REDO esatti, ZONE, i contorni gia' salvati si aprono, chi non passa dall'editor non cambia di un byte
  3. la finestra (Playwright; se manca si salta): ogni tasto e ogni gesto

  python strumenti/prova_ritaglio_anim.py [foglio] [cartella per le schermate]        esce con 1 se una prova non passa"""
import sys, os, glob, json, shutil, socket, subprocess, tempfile, time, urllib.request, urllib.parse
from dove import PROG as ROOT
sys.dont_write_bytecode = True; KO = []
FOGLIO = sys.argv[1] if len(sys.argv) > 1 else '/tmp/griglia/foglio_2di4_vero.jpg'; SHOT = sys.argv[2] if len(sys.argv) > 2 else ''
if not os.path.isfile(FOGLIO): print('manca il foglio vero: ' + FOGLIO); raise SystemExit(1)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def tenta(cosa, fa):
    try: return fa()
    except Exception as e:
        import traceback; traceback.print_exc(); ok(cosa, False, f'{type(e).__name__}: {str(e)[:300]}')


TMP = tempfile.mkdtemp(prefix='scn_rit_')
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b != 'log.txt': shutil.copy(f, TMP)
    elif b in ('rullini', 'lingue', 'temi', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
os.chdir(TMP); sys.path.insert(0, TMP)
# (5.34) adesso lo scontorno automatico apre da solo la stella bianca in mezzo ai disegni (prova_animatte.py). Qui si provano gli strumenti a mano, e la stella e' cio' che devono togliere: nella copia di prova resta chiusa
q_ = open('animatte.py', encoding='utf-8').read(); assert 'RETTA = 0.95 ' in q_; open('animatte.py', 'w', encoding='utf-8').write(q_.replace('RETTA = 0.95 ', 'RETTA = 0.90 '))
import numpy as np, cv2
import griglia as GR, animatte as M
VERO = cv2.imread(FOGLIO); t_ = GR.trova(VERO, 150); m_ = GR.cella(t_['campo'], t_['g']); px_ = [int(v / 25.4 * 150 / 2) * 2 for v in m_]
CELLE = [GR.taglia(VERO, 150, q, m_, px_, (250, 250, 250))[0] for q in GR.posa(VERO, 150, t_['campo'], t_['g'])[0]]
C = CELLE[5]; A0, _ = M.sagoma(C.copy(), 150)                                     # il sesto: la forma tratteggiata con la stella bianca al centro
INK = cv2.erode(((C[..., 2] < 150) & (C[..., 0].astype(int) - C[..., 2] > 25)).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
STELLA = np.zeros(A0.shape, bool); STELLA[130:200, 110:200] = True; STELLA &= cv2.erode((C.min(2) > 225).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
def lontano(a, b, dove):
    """i pixel del bordo di a dentro 'dove': quanto distano dal bordo di b"""
    o = lambda x: cv2.morphologyEx((x > 127).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
    def b1(x): m = (x > 127).astype(np.uint8); return (m > 0) & (cv2.erode(m, np.ones((3, 3), np.uint8)) == 0)
    d = cv2.distanceTransform((~b1(b)).astype(np.uint8), cv2.DIST_L2, 5); q = b1(a) & dove; return d[q] if q.any() else np.float32([99])
def perso(e): return int(((A0 > 127) & (e <= 127) & INK).sum())                       # inchiostro andato via
def sfumato(e): return int(((A0.astype(int) - e > 64) & INK).sum())              # sul bordo della stella, ammorbidito
def disco(p, r, forma): y, x = np.ogrid[:forma[0], :forma[1]]; return (x - p[0]) ** 2 + (y - p[1]) ** 2 <= r * r


def motore():
    print('1. il motore, su un disegno vero'); H, W = A0.shape; s = (150, 165)
    ok('la stella bianca e\' dentro lo scontorno automatico', STELLA.sum() > 1500 and A0[STELLA].min() == 255, int(STELLA.sum()))
    e = M.ritocca(C, A0, 150, 'erase', [s], 22); ok('ERASE smart, un clic nella stella: via la stella', (e[STELLA] == 0).mean() > .97, round(float((e[STELLA] == 0).mean()), 3)); ok('  e l\'inchiostro resta tutto', perso(e) == 0 and sfumato(e) <= .0005 * INK.sum(), (perso(e), sfumato(e)))
    e = M.ritocca(C, A0, 150, 'erase', [s, (105, 165), (215, 165), s, (150, 100), (150, 230)], 9); ok('  anche se la mano scappa sul disegno', (e[STELLA] == 0).mean() > .95 and perso(e) == 0 and sfumato(e) <= .0005 * INK.sum(), (round(float((e[STELLA] == 0).mean()), 3), perso(e), sfumato(e)))
    b = M.ritocca(C, e, 150, 'add', [(130, 165), (170, 165)], 20); ok('ADD smart la rimette', b[STELLA].min() == 255, int(b[STELLA].min()))
    # le punte della stella, su tutti i fogli veri che ci sono: un clic, e resta solo l'inchiostro
    def carta(c): r = c[..., 2].astype(np.float32); lo = cv2.erode(r, np.ones((7, 7))); hi = np.maximum(cv2.dilate(r, np.ones((7, 7))), 200); return np.where(hi - lo > 60, (r - lo) / (hi - lo + 1e-3), (r > 200) * 1.)
    n = resta = tolto = tot = 0
    for foglio in (FOGLIO, '/tmp/griglia3/foglio2.png', '/tmp/griglia3/foglio3.png'):
        if not os.path.isfile(foglio): continue
        im = cv2.imread(foglio); t = GR.trova(im, 150)
        if t['perche']: continue
        mm = GR.cella(t['campo'], t['g']); px = [int(v / 25.4 * 150 / 2) * 2 for v in mm]
        for q in GR.posa(im, 150, t['campo'], t['g'])[0]:
            c = GR.taglia(im, 150, q, mm, px, (250, 250, 250))[0]; a, _ = M.sagoma(c.copy(), 150); w = carta(c); bianco = ((w > .6) & (a > 127)).astype(np.uint8); d = cv2.distanceTransform(bianco, cv2.DIST_L2, 5); d[:90] = d[250:] = 0; d[:, :90] = d[:, 250:] = 0
            if d.max() < 14: continue
            y, x = np.unravel_index(d.argmax(), d.shape); _, lb = cv2.connectedComponents(bianco, connectivity=8); st_ = lb == lb[y, x]; e = M.ritocca(c, a, 150, 'erase', [(int(x), int(y))], 20); n += 1; tot += int(st_.sum()); resta += int((st_ & (e > 127)).sum()); tolto += int(((w < .3) & (c[..., 2] < 170) & (a > 127) & (e <= 127)).sum())
    ok(f'  le punte strette: {n} stelle vere, resta meno dello 0,3% di bianco e nessun pixel di inchiostro se ne va', n >= 5 and resta < .003 * tot and tolto == 0, (tot, resta, tolto))
    d = A0.copy(); cv2.circle(d, (250, 45), 42, 0, -1); buco = disco((250, 45), 42, A0.shape); a = M.ritocca(C, d, 150, 'add', [(232, 50), (268, 45), (262, 70), (240, 70)], 17); q = lontano(a, A0, cv2.dilate(buco.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0)
    ok('ADD smart su un pezzo mancante: torna fino al bordo vero e si ferma li\'', float(np.percentile(q, 97)) <= 1.5 and a[INK & buco].min() > 200, (round(float(np.percentile(q, 97)), 2), round(float(q.max()), 2))); ok('  niente carta bianca in piu\'', int(((a > 127) & (A0 < 20)).sum()) <= 12, int(((a > 127) & (A0 < 20)).sum()))
    ok('una pennellata non cambia niente fuori dalla sua portata', (a[~disco((250, 55), 100, A0.shape)] == d[~disco((250, 55), 100, A0.shape)]).all())
    # SNAP: un tratto rientrato e uno sporgente
    f = np.zeros(A0.shape, bool); f[116:184, 10:60] = True; d = A0.copy(); d[122:178, 10:44] = 0; n = M.ritocca(C, d, 150, 'snap', [(36, 112), (36, 188)], 14); q = lontano(n, A0, f); ok('SNAP, tratto rientrato: il taglio torna entro un pixel da quello automatico', q.max() <= 1.01, (round(float(q.mean()), 2), round(float(q.max()), 2)))
    f = np.zeros(A0.shape, bool); f[116:184, 5:60] = True; d = A0.copy(); d[122:178, 20:60] = 255; n = M.ritocca(C, d, 150, 'snap', [(28, 112), (28, 188)], 12); q = lontano(n, A0, f); ok('SNAP, tratto sporgente: lo stesso', q.max() <= 1.01, (round(float(q.mean()), 2), round(float(q.max()), 2)))
    # SMOOTH
    p, r = [(80, 28), (130, 26), (180, 24)], 12; n = M.ritocca(C, A0, 150, 'smooth', p, r); t = np.zeros(A0.shape, np.uint8); cv2.polylines(t, [np.int32(p)], False, 1, 1); lon = cv2.distanceTransform(1 - t, cv2.DIST_L2, 5); ok('SMOOTH: cambia il bordo sotto il pennello e niente altro', (n != A0).any() and (n[lon > r + 5] == A0[lon > r + 5]).all(), int((n != A0).sum())); ok('  niente aggiunto o tolto', abs(float(n.sum()) - A0.sum()) / 255 < 12, round((float(n.sum()) - A0.sum()) / 255, 1))
    x = np.zeros((120, 200), np.uint8); x[59:61] = 255; dente = np.zeros((120, 200), np.uint8); dente[60:] = 255
    for i in range(0, 200, 8): dente[56:60, i:i + 4] = 255
    g = np.full((120, 200, 3), 240, np.uint8); ok('  un segno di due pixel resta', (M.ritocca(g, x, 150, 'smooth', [(20, 60), (180, 60)], 20)[59:61, 5:195] > 100).all()); n = M.ritocca(g, dente, 150, 'smooth', [(0, 58), (199, 58)], 20); riga = (n[:, 40:160] > 127).sum(0); ok('  un bordo a denti diventa dritto', riga.max() - riga.min() <= 1, int(riga.max() - riga.min()))
    ok('stessa pennellata, stesso risultato', all((M.ritocca(C, A0, 150, k, [s, (190, 165)], 15) == M.ritocca(C, A0, 150, k, [s, (190, 165)], 15)).all() for k in M.STRUMENTI)); t0 = time.time(); g = cv2.resize(C, (2400, 2400)); M.ritocca(g, cv2.resize(A0, (2400, 2400)), 300, 'erase', [(300, 1200), (2100, 1200)], 200); ok('un pennello enorme su un fotogramma grande: meno di sei secondi', time.time() - t0 < 6, round(time.time() - t0, 1))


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
def tutto(n=None): return json.load(urllib.request.urlopen(U + '/api/anim' + (f'?nome={urllib.parse.quote(n)}' if n is not None else ''), timeout=60))
def aspetta(fa, t=90):
    t0 = time.time()
    while time.time() - t0 < t:
        r = fa()
        if r: return r
        time.sleep(.1)
def fermo(): time.sleep(.3); return aspetta(lambda: not json.load(urllib.request.urlopen(U + '/api/state', timeout=30))['busy'])
def st(): return tutto(NOME)['anim']
def voce(i): return st()['frames'][i]
def alfa(i, larga=9999):
    x = voce(i); s = st(); b = urllib.request.urlopen(f"{U}/anim/{urllib.parse.quote(NOME)}/{x['f']}.webp?w={larga}&r={s['file'][x['f']]['r']}", timeout=60).read(); return cv2.imdecode(np.frombuffer(b, np.uint8), -1)[..., 3]
def voce_(n): return tutto(n)['anim']['frames'][0]['f']
def disco_(x): return open(os.path.join(TMP, 'SCANS', 'animations', NOME, 'matte', x), 'rb').read()


NOME = ''
def prepara():
    global NOME
    cv2.imwrite(VETRO, VERO); su(); NOME = api('nuova', nome='Ritaglio')['anim']['nome']; api('imposta', nome=NOME, dpi=150); assert api('scansiona', nome=NOME)['ok']; fermo()
    if len(st()['frames']) == 1: k = voce(0)['k']; p = api('trova', nome=NOME, voce=k)['proposta']; assert api('dividi', nome=NOME, voce=k, griglia=p['g'], campo=p['campo'])['ok']          # (5.34) di solito il foglio si divide gia' da solo
    aspetta(lambda: st()['mancano'] == 0, 180)


def dal_server():
    print('2. dal server'); s = st(); W, H = s['w'], s['h']; ok('12 fotogrammi veri, scontornati', len(s['frames']) == 12 and s['mancano'] == 0, (W, H)); k = voce(5)['k']; prima = alfa(5); altri = {i: alfa(i).tobytes() for i in (0, 3, 11)}; auto = {f: disco_(f) for f in os.listdir(os.path.join(TMP, 'SCANS', 'animations', NOME, 'matte'))}
    r = api('pennello', nome=NOME, voce=k, punti=[[.1, .08], [.3, .08]], raggio=8 / W, piu=True); a = alfa(5); t = np.zeros((H, W), np.uint8); cv2.line(t, (round(.1 * W), round(.08 * W)), (round(.3 * W), round(.08 * W)), 255, 13); ok('ADD exact: quello che si dipinge, ne\' piu\' ne\' meno', r['ok'] and a[t > 0].min() > 240 and (a[cv2.dilate(t, np.ones((9, 9), np.uint8)) == 0] == prima[cv2.dilate(t, np.ones((9, 9), np.uint8)) == 0]).all(), (int(a[t > 0].min()), int((a != prima)[cv2.dilate(t, np.ones((9, 9), np.uint8)) == 0].sum())))
    api('annulla', nome=NOME); ok('UNDO: esatto', (alfa(5) == prima).all()); passi = [prima]
    for c, p, z in (('erase', [[.44, .485]], 22), ('snap', [[.1, .33], [.1, .55]], 12), ('smooth', [[.3, .08], [.6, .07]], 12), ('add', [[.4, .485], [.5, .485]], 15)): r = api('strumento', nome=NOME, voce=k, cosa=c, punti=p, raggio=z / W, forza=50, quanto=1); r['ok'] or ok(c, False, r); passi.append(alfa(5))
    ok('i quattro strumenti dal server', (passi[1] != prima).sum() > 1500 and all(len(p) == H for p in passi)); bene = True
    for p in passi[-2::-1]: api('annulla', nome=NOME); bene &= bool((alfa(5) == p).all())
    for p in passi[1:]: api('rifai', nome=NOME); bene &= bool((alfa(5) == p).all())
    ok('UNDO e REDO di tutti: ogni passo identico', bene)
    a = alfa(5); r = api('zona', nome=NOME, voce=k, da=[.25, .25], a=[.65, .7], forza=50); b = alfa(5); z = np.zeros((H, W), bool); z[int(.25 * W) + 2:int(.7 * W) - 2, int(.25 * W) + 2:int(.65 * W) - 2] = True; f = np.ones((H, W), bool); f[int(.25 * W) - 3:int(.7 * W) + 3, int(.25 * W) - 3:int(.65 * W) + 3] = False; ok('ZONE: dentro torna l\'automatico, fuori resta il lavoro a mano', r['ok'] and (b[z] == prima[z]).all() and (b[f] == a[f]).all())
    ok('valori senza senso: rifiutati', not any(api('strumento', nome=NOME, voce=k, **dict(dict(cosa='add', punti=[[.5, .5]], raggio=.05), **x))['ok'] for x in ({'cosa': 'x'}, {'cosa': []}, {'punti': []}, {'punti': [['a', 1]]}, {'raggio': 'z'}, {'forza': 900}, {'quanto': None})) and not api('zona', nome=NOME, voce=k, da=[0], a=[1, 1], forza=50)['ok'])
    ok('i fotogrammi mai aperti: gli stessi byte', all(alfa(i).tobytes() == v for i, v in altri.items()) and all(disco_(f) == v for f, v in auto.items()))
    api('sposta', nome=NOME, k=[k], dx=6, dy=0); a = alfa(5); api('strumento', nome=NOME, voce=k, cosa='erase', punti=[[(158 + 0) / W, 165 / W]], raggio=20 / W); ok('un fotogramma spostato: la pennellata cade dove la si vede', alfa(5)[165, 158] == 0); api('annulla', nome=NOME); api('annulla', nome=NOME)
    b = alfa(5); giu(); su(); ok('un contorno a mano gia\' salvato si apre uguale dopo un riavvio', (alfa(5) == b).all()); api('automatico', nome=NOME, k=[k]); ok('reset: l\'automatico, uguale', (alfa(5) == prima).all())


COLONNA = """()=>['add','erase','erase1','snap','smooth','zone'].map(T=>{ const ex=ED.ex.erase; if(T==='erase1') ED.ex.erase=false; anEdTool(T.replace('1','')); ED.ex.erase=ex; const e=$('#anEd'), q=e.getBoundingClientRect(), E=[...e.querySelectorAll('button,.nc,output:not(.fsl output),#anForza,.edh,dt,dd,.edt')].filter(b=>b.offsetWidth&&!b.closest('.ar')), R=E.map(b=>b.getBoundingClientRect()), o=[]; const n=i=>E[i].id||E[i].textContent.trim().slice(0,12)||E[i].className;
 if(e.scrollHeight>e.clientHeight) o.push('scroll '+(e.scrollHeight-e.clientHeight)); R.forEach((r,i)=>{ if(r.top<q.top-.6||r.bottom>q.bottom+.6||r.left<q.left-.6||r.right>q.right+.6||r.bottom>innerHeight||r.right>innerWidth) o.push('out '+n(i)); for(let j=0;j<i;j++){ const s=R[j]; if(!E[i].contains(E[j])&&!E[j].contains(E[i])&&Math.min(r.right,s.right)-Math.max(r.left,s.left)>1&&Math.min(r.bottom,s.bottom)-Math.max(r.top,s.top)>1) o.push(n(i)+' x '+n(j)) } }); const D=$('#anEdD').getBoundingClientRect(); if(D.height<24||D.bottom>q.bottom+.6) o.push('done'); return [e.dataset.s,Math.round(q.height),o] })"""
LISTA = """()=>{ const c=$('#anEd'), d=c.firstElementChild, k=c.querySelector('.edk'), giu=c.querySelector('.giu'), vede=k.offsetHeight>0, p=[...d.children].map(x=>Math.round(x.getBoundingClientRect().top)).join();
 d.style.gap=''; c.dataset.s='0'; const prima=c.scrollHeight<=c.clientHeight; c.dataset.s='b'; const fitta=k.offsetHeight+parseFloat(getComputedStyle(d).rowGap); const senza=(s,m)=>{ c.dataset.s=s; if(m) k.style.display='none'; const v=c.scrollHeight>c.clientHeight? -1 : giu.offsetHeight; k.style.display=''; return v }, libero=Math.max(senza('0',true),senza('2')); anEdStringi(); return [vede,prima,libero,Math.ceil(fitta)] }"""
TASTO = """()=>{ const f=e=>e.getBoundingClientRect(), k=f($('#kScan')), s=f($('#kScanSub')), l=f($('#kScanLbl')), o=[]; if(!s.height) o.push('no sub'); if(l.right>k.right-4||s.right>k.right-4) o.push('right'); if(l.bottom>k.bottom||s.top<k.top) o.push('high'); if(s.bottom>l.top+3) o.push('over'); return o.join() }"""


def finestra():
    print('3. la finestra')
    try: from playwright.sync_api import sync_playwright
    except ImportError: print('  SALTATE: manca Playwright'); return
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1600, 'height': 1000}); err = []; pg.on('pageerror', lambda e: err.append(str(e))); SHOT and os.makedirs(SHOT, exist_ok=True)
        foto = lambda n: SHOT and pg.screenshot(path=os.path.join(SHOT, n + '.png')); J = pg.evaluate; att = lambda: (pg.wait_for_timeout(120), pg.wait_for_function('!ED.att&&!ED.p&&ED.r===AN.st.file[anEdX().f].r&&!ED.tr.length', timeout=20000), pg.wait_for_timeout(120))
        pg.add_init_script("localStorage.setItem('scn_lang','en');localStorage.setItem('scn_job','anim');localStorage.setItem('scnLang','en')"); pg.goto(U + '/'); pg.wait_for_timeout(3500); pg.keyboard.press('Escape'); pg.wait_for_timeout(400)
        if not J("document.body.classList.contains('anim')"): pg.click('[data-j=anim]')
        pg.wait_for_function('AN.st&&anF().length===12'); J('anScegli(anF()[5].k)'); pg.wait_for_timeout(900); pg.click('#anSel [data-a=edita]'); pg.wait_for_function('ED.on&&ED.b&&ED.mk===AN.cur'); pg.wait_for_timeout(500); W = J('AN.st.w'); cv = pg.locator('#anEdV').bounding_box()
        J("document.querySelectorAll('.toast button,#crash button,button').forEach(b=>{ if(b.textContent.trim()==='✕'&&b.offsetWidth&&/closed unexpectedly/.test(b.parentElement.textContent)) b.click() })")
        def schermo(x, y): q = J('anEdFit()'); return cv['x'] + q['ox'] + x * q['s'], cv['y'] + q['oy'] + y * q['s']
        def tira(*pp):
            pg.mouse.move(*schermo(*pp[0])); pg.mouse.down()
            for q in pp[1:]: pg.mouse.move(*schermo(*q), steps=8)
            pg.mouse.up()
        c = pg.locator('#anEd').bounding_box(); ok('a 1600 x 1000 la colonna non scorre', J("$('#anEd').scrollHeight<=$('#anEd').clientHeight"), round(c['height'])); ok('si apre su ADD, smart edge; ERASE e\' exact, come nel laboratorio', J("[ED.tool,ED.ex.add,ED.ex.erase].join()") == 'add,false,true'); pg.mouse.move(*schermo(60, 200)); foto('01_add')
        ok('le lettere sono quelle del laboratorio', J("['add','erase','snap','smooth','zone'].every(t=>$('#anEdM [data-tool='+t+'] kbd').textContent===$('#labRail [data-tool='+t+'] kbd').textContent)"))
        w0 = [pg.locator('#anEdM button').nth(i).bounding_box() for i in range(5)]
        for k, t in (('e', 'erase'), ('m', 'snap'), ('s', 'smooth'), ('r', 'zone'), ('b', 'add')):
            pg.keyboard.press(k); pg.wait_for_timeout(150); ok(f'tasto {k.upper()}: {t}', J('ED.tool') == t and J("$('#anEdM .on').dataset.tool") == t and pg.locator('#anEdM .on').count() == 1); foto({'e': '02_erase', 'm': '03_snap', 's': '04_smooth', 'r': '05_zone', 'b': '06_add'}[k])
        ok('i tasti degli strumenti non cambiano misura', [pg.locator('#anEdM button').nth(i).bounding_box() for i in range(5)] == w0); pg.keyboard.press('x'); a = J('ED.tool'); pg.keyboard.press('x'); ok('X scambia add ed erase', a == 'erase' and J('ED.tool') == 'add')
        pg.mouse.move(*schermo(60, 200)); pg.keyboard.down('Alt'); a = J('anEdChi(ED.alt)'); pg.keyboard.up('Alt'); ok('Alt scambia add ed erase finche\' e\' premuto', a == 'erase' and J('anEdChi(ED.alt)') == 'add')
        d = J('ED.d'); pg.keyboard.press(']'); d1 = J('ED.d'); pg.keyboard.press('['); ok('[ ] cambiano il pennello', d1 > d and J('ED.d') == d, (d, d1)); I = pg.locator('#anEdS input'); I.click(); I.fill('30'); pg.keyboard.press('e'); pg.keyboard.press('Space'); ok('mentre si scrive la misura le lettere non fanno niente', J('ED.tool') == 'add' and not J('ED.space')); I.fill('30'); pg.keyboard.press('Enter'); ok('la misura scritta', J('ED.d') == 30)
        I.hover(); pg.mouse.wheel(0, -100); a = J('ED.d'); I.click(); pg.keyboard.press('ArrowDown'); pg.keyboard.press('ArrowDown'); pg.keyboard.press('Enter'); ok('rotella sul numero e freccine', a == 31 and J('ED.d') == 29, (a, J('ED.d'))); q = pg.locator('#anEdS label').bounding_box(); pg.mouse.move(q['x'] + 20, q['y'] + 8); pg.mouse.down(); pg.mouse.move(q['x'] + 60, q['y'] + 8, steps=4); pg.mouse.up(); ok('trascinare la parola', J('ED.d') == 39, J('ED.d'))
        pg.mouse.move(*schermo(60, 200)); d = J('ED.d'); s = J('anEdFit().s'); pg.keyboard.down('Alt'); pg.mouse.down(button='right'); x, y = schermo(60, 200); pg.mouse.move(x + 20 * s, y, steps=4); pg.mouse.up(button='right'); pg.keyboard.up('Alt'); ok('Alt + tasto destro: il diametro', abs(J('ED.d') - d - 20) <= 1, J('ED.d'))
        # zoom e spostamento
        x, y = schermo(240, 90); pg.mouse.move(x, y); pt = "([x,y])=>{ const F=anEdFit(), b=$('#anEdV').getBoundingClientRect(); return [(x-b.left-F.ox)/F.s,(y-b.top-F.oy)/F.s] }"; p0 = J(pt, [x, y]); pg.mouse.wheel(0, -600); pg.wait_for_timeout(200); z = J('ED.z'); p1 = J(pt, [x, y]); ok('rotella: zoom attorno al puntatore, entro due pixel', z > 1.5 and max(abs(a - b) for a, b in zip(p0, p1)) * J('anEdFit().s') < 2, (round(z, 2), p1))
        x, y = x - 60, y + 40; pg.mouse.move(x, y); p0 = J(pt, [x, y]); pg.keyboard.down('Control'); pg.mouse.wheel(0, -40); pg.keyboard.up('Control'); pg.wait_for_timeout(150); p1 = J(pt, [x, y]); ok('Ctrl + rotella (pizzico): lo stesso', J('ED.z') > z and max(abs(a - b) for a, b in zip(p0, p1)) * J('anEdFit().s') < 2, round(J('ED.z'), 2))
        pg.wait_for_timeout(700); a = J('ED.pc'); pg.mouse.wheel(14, 9); pg.wait_for_timeout(100); q = J('ED.pc'); ok('due dita: si sposta', q[0] > a[0] and q[1] > a[1] and abs(q[0] - a[0] - 14 / J('anEdFit().s')) < .2); u = voce(5)['f']; a = J('ED.pc'); pg.keyboard.down('Space'); pg.mouse.down(); pg.mouse.move(x + 50, y + 30, steps=5); pg.mouse.up(); pg.keyboard.up('Space'); q = J('ED.pc'); ok('Spazio + trascina: si sposta e non dipinge', abs(a[0] - q[0] - 50 / J('anEdFit().s')) < .3 and voce(5)['f'] == u and not J('AN.play'), (a, q))
        a = J('ED.pc'); pg.mouse.down(button='right'); pg.mouse.move(x + 20, y + 30, steps=5); pg.mouse.up(button='right'); ok('tasto destro + trascina: lo stesso', J('ED.pc')[0] > a[0]); J("anEdMis(26)"); pg.mouse.move(x, y); pg.wait_for_timeout(500); foto('07_zoom_pennello')
        im = J("(()=>{ const c=$('#anEdV'), F=anEdFit(), d=devicePixelRatio, [X,Y]=[F.ox+ED.qui[0]*F.s,F.oy+ED.qui[1]*F.s], r=anEdR()*F.s, g=c.getContext('2d').getImageData(Math.round((X+r)*d)-1,Math.round(Y*d)-1,3,3).data; let m=0; for(let i=0;i<36;i+=4) m=Math.max(m,Math.min(g[i],g[i+1],g[i+2])); return m })()"); ok('il cerchio del pennello e\' alla misura vera', im > 200, im)
        pg.keyboard.press('0'); ok('0: adattato', J('ED.z') == 1 and pg.inner_text('#anEdZo') == '100%'); pg.keyboard.press('+'); a = J('ED.z'); pg.keyboard.press('-'); ok('+ e -', a == 1.6 and abs(J('ED.z') - 1) < 1e-6); pg.click('#anEdZ [data-z="1"]'); pg.click('#anEdZ [data-z="0"]'); ok('fit', J('ED.z') == 1)
        # dipingere davvero
        pg.keyboard.press('e'); pg.click('#anEdX [data-x="0"]'); J('anEdMis(40)'); n0 = J("document.activeElement.closest('#anEd')?1:0"); tira((150, 165), (170, 165)); att(); a = alfa(5); ok('ERASE smart nella finestra: via la stella, l\'inchiostro resta', (a[STELLA] == 0).mean() > .97 and int((a[INK] < 200).sum()) <= .004 * INK.sum(), (round(float((a[STELLA] == 0).mean()), 3), int((a[INK] < 200).sum()))); foto('08_stella_tolta')
        pg.keyboard.press('Control+z'); att(); ok('Ctrl+Z', alfa(5)[165, 150] == 255); pg.keyboard.press('Control+Shift+z'); att(); ok('Ctrl+Shift+Z', (alfa(5) == a).all()); pg.keyboard.press('Control+z'); att(); pg.keyboard.press('Control+y'); att(); ok('Ctrl+Y', (alfa(5) == a).all()); ok('il motivo di undo e redo: accesi e spenti', not pg.is_disabled('#anEdU') and pg.is_disabled('#anEdR'))
        pg.click('#anEdX [data-x="1"]'); J('anEdMis(12)'); tira((60, 60), (60, 60)); att(); pg.keyboard.down('Shift'); tira((60, 120), (60, 120)); pg.keyboard.up('Shift'); att(); a = alfa(5); ok('Shift: linea dritta dall\'ultimo punto', (a[62:118, 60] == 0).all()); pg.keyboard.down('Alt'); tira((60, 90), (60, 91)); pg.keyboard.up('Alt'); att(); ok('Alt con ERASE: si aggiunge (smart, come ADD)', alfa(5)[90, 60] > 200)
        pg.keyboard.press('r'); pg.wait_for_timeout(100); tira((40, 40), (90, 140)); att(); ok('ZONE: il riquadro torna automatico', (alfa(5)[64:116, 60] == 255).all()); pg.locator('#anForza').fill('80'); ok('detection non rifa\' niente da sola', J('anEdDet()') == 80 and J('ED.att') == 0); pg.click('#anEdZa'); att(); ok('whole frame: rifatto con quella detection', voce(5).get('s') == 80); pg.keyboard.press('Control+z'); att()
        for k in 'ms': pg.keyboard.press(k); J('anEdMis(30)'); u = voce(5)['f']; tira((70, 28), (120, 26), (170, 24)); att(); ok({'m': 'SNAP', 's': 'SMOOTH'}[k] + ' dalla finestra', voce(5)['f'] != u)
        # la vista
        v = []; [(pg.click('#anEdC'), pg.wait_for_timeout(120), v.append(pg.inner_text('#anEdCt')), foto('09_fuori_' + v[-1])) for _ in range(5)]; ok('il colore di cio\' che va via: quelli del laboratorio, in giro', v == ['magenta', 'green', 'cyan', 'black', 'dark'], v); ok('e il laboratorio tiene il suo', J("localStorage.getItem('scn_lab_out')") is None)
        pg.click('#anEdW [data-v=res]'); pg.wait_for_timeout(300); foto('10_result'); pg.click('#anEdW [data-v=cmp]'); pg.wait_for_function('ED.a'); pg.wait_for_timeout(400); foto('11_before_after'); ok('before / after', pg.locator('.anedc:visible').count() == 2); pg.keyboard.press('b'); ok('uno strumento riporta alla vista cut', J('ED.vista') == 'cut')
        pg.keyboard.press('ArrowRight'); pg.wait_for_function('ED.mk===AN.cur&&ED.b.k===AN.cur'); ok('freccia: il fotogramma dopo, sempre nell\'editor', J('anI(AN.cur)') == 6 and J('ED.on')); pg.click('#anEdP'); pg.wait_for_function('ED.mk===AN.cur&&ED.b.k===AN.cur'); ok('previous', J('anI(AN.cur)') == 5); pg.click('#anEdT'); pg.wait_for_timeout(200); ok('copy to all frames chiede', pg.is_visible('#anEdQ')); pg.keyboard.press('Escape'); ok('Esc toglie la domanda, non l\'editor', not pg.is_visible('#anEdQ') and J('ED.on')); pg.click('#anEdT'); pg.click('#anEdY'); pg.wait_for_timeout(300); att(); ok('e copia', all(st()['file'][x['f']]['mano'] for x in st()['frames'])); pg.keyboard.press('Control+z'); att(); pg.click('#anEdA'); att(); ok('reset: torna automatico', not st()['file'][voce(5)['f']]['mano'])
        for w, h in ((1100, 700), (1280, 720), (1600, 1000), (1920, 1080)):
            pg.set_viewport_size({'width': w, 'height': h}); pg.wait_for_timeout(700); foto(f'12_{w}x{h}'); r = J("(()=>{ const e=$('#anEd'), q=e.getBoundingClientRect(); return [e.scrollHeight-e.clientHeight, e.scrollWidth-e.clientWidth, [...e.querySelectorAll('button,.nc,input')].filter(b=>b.offsetWidth&&(b.scrollWidth>b.clientWidth+1&&b.tagName==='BUTTON'||b.getBoundingClientRect().right>q.right+.5)).map(b=>b.id||b.textContent).join()] })()"); v = pg.locator('#anView').bounding_box(); ok(f'{w} x {h}: la colonna ci sta tutta', r[0] <= 0 and r[1] <= 0 and not r[2] and v['width'] > 250, (r, round(v['width']), round(v['height'])))
        ok('spigoli vivi', J("[...document.querySelectorAll('#anEd *')].every(e=>parseFloat(getComputedStyle(e).borderRadius||0)===0)")); pg.keyboard.press('Escape'); pg.wait_for_timeout(300); ok('Esc chiude; fuori i tasti tornano quelli della scheda', not J('ED.on') and pg.is_visible('#anV')); pg.keyboard.press('Space'); pg.wait_for_timeout(500); ok('Spazio: play', J('AN.play')); pg.keyboard.press('Space'); pg.wait_for_timeout(300); pg.dblclick('#anV'); pg.wait_for_timeout(300); ok('doppio clic apre l\'editor', J('ED.on'))
        pg.click('#anEdD'); ok('done', not J('ED.on'))
        # ogni finestra da 1100 x 700 a 2560 x 1440: tutti i tasti della colonna interi, dentro, senza sovrapporsi, senza scorrere; e SCAN FRAME con la sua riga
        J('anEdita()'); pg.wait_for_function('ED.b&&ED.mk===AN.cur'); W_ = sorted({*range(1100, 2561, 80), 1440, 1680, 2560}); H_ = sorted({*range(700, 1441, 35), 720, 810, 1080}); poi = "()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(r))))"
        for tema in ('light', 'dark'):
            pg.emulate_media(color_scheme=tema); pg.evaluate("t=>{ const l=$('#temaCss'); if(l) l.href='/temi/'+(t==='dark'? 'grafite' : 'chiaro')+'.css' }", tema); pg.wait_for_timeout(600); male, passi, stabile, tasto, spreco, viste, viste0, ritardo = [], set(), True, [], [], 0, 0, 0
            for w in W_:
                for h in H_:
                    pg.set_viewport_size({'width': w, 'height': h}); J(poi); era = J("$('#anEd').dataset.s+$('#anEd>div').style.gap"); J('anEdStringi()'); ritardo += era != J("$('#anEd').dataset.s+$('#anEd>div').style.gap"); v = J(COLONNA); passi |= {x[0] for x in v}; stabile &= len({x[0] for x in v}) == 1; male += [(w, h, t, x[2][:3]) for t, x in zip(('add', 'erase', 'erase smart', 'snap', 'smooth', 'zone'), v) if x[2]]; q = J(TASTO); q and tasto.append((w, h, q)); vede, prima, libero, fitta = J(LISTA); viste += vede; viste0 += prima; libero >= fitta and not vede and spreco.append((w, h, libero, fitta))
            ok(f'  dove l\'elenco dei tasti ci sta, si vede: in {viste} finestre su {len(W_) * len(H_)} (solo con la forma larga: {viste0})', not spreco and viste > viste0, spreco[:4]); ok(f'{tema}: {len(W_) * len(H_)} finestre x 6 strumenti, la colonna ci sta sempre tutta', not male, male[:4] or sorted(passi)); ok('  e cambiare strumento non fa andare e venire i pezzi', stabile); ok('  la colonna si misura da sola a ogni cambio di finestra', ritardo == 0, ritardo); ok('  SCAN FRAME: scritta intera, riga dei fotogrammi in vista, dentro il tasto', not tasto, tasto[:4])
        pg.set_viewport_size({'width': 1100, 'height': 700}); pg.click('#anEdT'); J(poi); ok('anche con la domanda di copy to all frames, a 1100 x 700', not [x for x in J(COLONNA) if x[2]], J(COLONNA)[0][:2]); pg.keyboard.press('Escape'); pg.set_viewport_size({'width': 1600, 'height': 1000}); pg.wait_for_timeout(300); pg.click('#anEdD')
        # un fotogramma piu' grande del palco: zoomando arrivano i pixel veri
        n = api('nuova', nome='Foglio')['anim']['nome']; api('imposta', nome=n, griglia_no=True); api('scansiona', nome=n); fermo(); aspetta(lambda: tutto(n)['anim']['mancano'] == 0, 90); pg.emulate_media(color_scheme='dark'); pg.reload(); pg.wait_for_function("window.AN===undefined&&typeof AN!=='undefined'&&AN.st&&AN.st.nome==='Foglio'&&anF().length===1", timeout=20000); pg.wait_for_timeout(1500); pg.keyboard.press('Escape'); pg.set_viewport_size({'width': 1280, 'height': 720}); pg.wait_for_timeout(800); J('anEdita()'); pg.wait_for_function('ED.b&&ED.mk===AN.cur'); a = J('[ED.b.w,ED.m.width]'); cv = pg.locator('#anEdV').bounding_box(); pg.mouse.move(*schermo(600, 900)); [pg.mouse.wheel(0, -600) for _ in range(3)]; pg.wait_for_function('ED.b.w===AN.st.w&&ED.m.width===AN.st.w', timeout=15000); ok('zoom su un fotogramma grande: immagine e maschera alla misura vera', a[0] < 1276, (a, J('[ED.b.w,ED.m.width]')))
        t0 = time.time(); J("new Promise(r=>{ let n=0; const f=()=>{ ED.mv++; anEdDisegna(); ++n<20? requestAnimationFrame(f) : r() }; f() })"); ok('ridisegnare tutto: meno di 60 ms', (time.time() - t0) / 20 < .06, round((time.time() - t0) * 50, 1)); J('anEdMis(60)'); q = voce_(n); tira((600, 880), (640, 920)); att(); ok('e si dipinge', voce_(n) != q); foto('13_foglio_intero_scuro')
        ok('nessun errore nella pagina', not err, err[:3]); b.close()


try: tenta('motore', motore); tenta('prepara', prepara); tenta('server', dal_server); tenta('finestra', finestra)
finally:
    giu(); KO and print(open(os.path.join(TMP, 'srv.txt')).read()[-1500:] if os.path.exists(os.path.join(TMP, 'srv.txt')) else ''); shutil.rmtree(TMP, ignore_errors=True)
print(f'{len(KO)} NON VANNO: ' + '; '.join(KO) if KO else 'TUTTO BENE'); raise SystemExit(1 if KO else 0)
