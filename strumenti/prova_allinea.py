"""SCN - PROVA DI ALIGN E DI PLAY SUBITO DOPO (5.34) (strumento di sviluppo, non serve per usare il programma).

Dieci fogli di carta disegnati qui (una pallina che si sposta, ogni foglio appoggiato un po' storto sul coperchio), in un archivio provvisorio, con lo scontorno vero e
un server vero su una porta libera: l'archivio di chi lancia la prova non si tocca. La pagina si prova con Playwright; se manca, quelle prove si saltano.
  1. il conto di ALIGN e' lo stesso di prima, bit per bit, e ci mette meno
  2. ALIGN risponde subito, dice a che foglio e', si ferma, non blocca le altre richieste, non si mescola con EXPORT
  3. nella finestra: PLAY premuto subito dopo ALIGN fa vedere solo i fogli allineati, anche se le immagini arrivano piano; cosi' pellicola, onion skin e anteprima di EXPORT
  4. quello che sta in memoria: colore, b/n, colore di corsa; un'immagine non arrivata si richiede; cambiare scontorno mentre si esporta non tocca il file

  python strumenti/prova_allinea.py        esce con 1 se una prova non passa"""
import sys, os, glob, json, math, shutil, socket, subprocess, tempfile, time, urllib.request, urllib.parse, urllib.error
from dove import PROG as ROOT
sys.dont_write_bytecode = True; KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def tenta(cosa, fa):
    """una prova che si rompe e' una prova che non passa, e le altre vanno avanti"""
    try: return fa()
    except Exception as e: ok(cosa, False, f'{type(e).__name__}: {str(e)[:200]}')


TMP = tempfile.mkdtemp(prefix='scn_all_')
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b != 'log.txt': shutil.copy(f, TMP)
    elif b in ('rullini', 'lingue', 'temi', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
os.chdir(TMP); sys.path.insert(0, TMP)
import numpy as np, cv2
import animazione as AN
D = 150; N = 10


def foglio(n):
    """un A5 bianco sul coperchio, con la pallina e la riga per terra; storto e spostato ogni volta in un modo diverso, il primo dritto"""
    r = np.random.default_rng(n + 5); mm = D / 25.4; W, H = round(8.5 * D), round(11.7 * D); w, h = round(148 * mm), round(210 * mm); c = np.full((h, w, 3), 246, np.uint8)
    u = n / (N - 1); cv2.circle(c, (round((25 + 95 * u) * mm), round((130 - 80 * abs(math.cos(3 * math.pi * u))) * mm)), round(12 * mm), (30, 30, 30), 3, cv2.LINE_AA); cv2.line(c, (round(12 * mm), round(145 * mm)), (round(136 * mm), round(145 * mm)), (30, 30, 30), 3, cv2.LINE_AA)
    g, dx, dy = (0, 0, 0) if not n else (r.uniform(-2.5, 2.5), r.uniform(-4, 4) * mm, r.uniform(-4, 4) * mm); M = cv2.getRotationMatrix2D((w / 2, h / 2), g, 1); M[:, 2] += [(W - w) / 2 + dx, (H - h) / 2 + dy]
    v = np.full((H, W, 3), 228, np.float32); a = cv2.warpAffine(np.ones((h, w), np.float32), M, (W, H))[..., None]; o = cv2.GaussianBlur(np.roll(a[..., 0], (2, 2), (0, 1)), (0, 0), 1.5)[..., None]
    v = (v * (1 - .12 * o)) * (1 - a) + cv2.warpAffine(c, M, (W, H), borderMode=cv2.BORDER_REPLICATE).astype(np.float32) * a; return (cv2.GaussianBlur(v, (0, 0), .6) + r.normal(0, 1, v.shape)).clip(0, 255).astype(np.uint8)


FOGLI = [cv2.imencode('.png', foglio(n))[1].tobytes() for n in range(N)]


def png(b):
    """i dpi nel file"""
    import io; from PIL import Image
    o = io.BytesIO(); Image.open(io.BytesIO(b)).save(o, 'PNG', dpi=(D, D), compress_level=1); return o.getvalue()


def conto():
    print('1. lo stesso conto, in meno tempo')
    q = AN.nuova('Conto'); [AN.da_file(q, png(b), f'{i}.png', None, None, 'uno') for i, b in enumerate(FOGLI[:4])]; a = AN._leggi(q); d = AN._dir(q); G = [AN._giro_di(d, a, x)[0] for x in a['frames']]
    prima = {'_quadri': lambda P, Q: ((P[:, None] - Q[None]) ** 2).sum(-1), '_vicino': lambda P, Q: ((P[:, None] - Q[None]) ** 2).sum(-1).min(1)}; adesso = {k: getattr(AN, k, None) for k in prima}
    t = time.time(); r1 = [AN._combacia(g, G[0]) for g in G[1:]]; t1 = time.time() - t
    [setattr(AN, k, f) for k, f in prima.items()]; t = time.time(); r0 = [AN._combacia(g, G[0]) for g in G[1:]]; t0 = time.time() - t; [setattr(AN, k, f) for k, f in adesso.items()]
    ok('spostamenti e rotazioni identici a prima, bit per bit', r0 == r1, [round(x[0], 3) for x in r1]); ok('almeno il doppio piu\' svelto', t1 < t0 / 2, f'{t0:.2f} -> {t1:.2f} s'); AN.cancella(q)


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
def tutto(n=None): return json.load(urllib.request.urlopen(U + '/api/anim' + (f'?nome={urllib.parse.quote(n)}' if n else ''), timeout=60))
def aspetta(fa, t=90):
    t0 = time.time()
    while time.time() - t0 < t:
        r = fa()
        if r: return r
        time.sleep(.05)


def nuova(nome, n=N, **scelte):
    q = api('nuova', nome=nome)['anim']['nome']; api('imposta', nome=q, **scelte) if scelte else None
    for i, b in enumerate(FOGLI[:n]): r = post('/api/anim_drop?' + urllib.parse.urlencode(dict(nome=q, name=f'{i}.png', lotto='uno')), png(b)); assert r['ok'], r
    return q


def servizio():
    print('2. ALIGN mentre lavora'); q = nuova('Fogli', taglio=False); prima = tutto(q)['anim']['frames']; fermo = lambda: not tutto(q)['allinea']['fase']
    t = time.time(); r = api('allinea', nome=q, k=[]); s = time.time() - t; ok('risponde subito', r['ok'] and s < 1, f'{s:.2f} s')
    visti = set(); a = aspetta(lambda: (lambda x: (visti.add(x['i']), x if 2 <= x['i'] < x['n'] else None)[1])(tutto(q)['allinea'])); ok('dice a che foglio e\'', bool(a) and a['n'] == N and a['nome'] == q, a)
    t = time.time(); r = [api('imposta', nome=q, fps=9), api('allinea', nome=q, k=[]), api('esporta', nome=q), api('rinomina', nome=q, nuovo='Altro')]; s = time.time() - t
    ok('le altre richieste non aspettano', r[0]['ok'] and s < 2, f'{s:.2f} s'); ok('un altro ALIGN, EXPORT e il nome nuovo: no, e dice perche\'', [x.get('msg') for x in r[1:]] == ['Wait for ALIGN to finish.', 'Wait for ALIGN to finish.', 'This animation is being aligned: wait for it, or press stop.'], [x.get('msg') for x in r[1:]])
    api('basta'); aspetta(fermo); z = tutto(q); ok('stop: si ferma, e niente si e\' mosso', z['allinea']['ok'] is None and 'stopped' in z['allinea']['msg'] and z['anim']['frames'] == prima, z['allinea'])
    t = time.time(); api('allinea', nome=q, k=[]); aspetta(fermo); z = tutto(q); ok('rifatto fino in fondo: tutti sul primo', z['allinea']['ok'] and z['allinea']['mossi'] == N - 1 and z['allinea']['no'] == [] and z['anim']['indietro'] == 'align', f'{time.time() - t:.1f} s')
    api('annulla', nome=q); api('allinea', nome=q, k=[]); k0 = prima[0]['k']; api('sposta', nome=q, k=[k0], dx=30, dy=0); aspetta(fermo); z = tutto(q); ok('il primo spostato intanto: niente si muove su un posto vecchio' if not z['allinea']['ok'] else 'aveva gia\' finito', z['allinea']['ok'] or 'changed in the meantime' in z['allinea']['msg'], z['allinea']['msg'])
    log = open(os.path.join(TMP, 'log.txt'), encoding='utf-8').read(); ok('e il registro lo racconta', all(x in log for x in (f'ALIGN, {N} fotogrammi da guardare', 'ALIGN fermato', 'ALIGN finito in')), [x[21:] for x in log.splitlines() if 'ALIGN' in x][:4]); api('ferma')


SPIA = """()=>{ const v=document.querySelector('#anV'), x0=document.querySelector('#anxC'), d=CanvasRenderingContext2D.prototype.drawImage; window.ZSP={v:null,x:null,male:[],giuste:0};
  const chi=b=>{ for(const [f,x] of AN.img) if(x.b===b) return f+'|'+x.r }; CanvasRenderingContext2D.prototype.drawImage=function(b,...a){ if(this.canvas===v&&this.globalAlpha===1) ZSP.v=chi(b); if(this.canvas===x0) ZSP.x=chi(b); return d.apply(this,[b,...a]) };
  const giro=()=>{ const F=AN.st&&AN.st.frames, giusto=k=>{ const x=F.find(y=>y.k===k); return x&&x.f+'|'+AN.st.file[x.f].r }; if(ZSP.on&&AN.play&&AN.vis!=null){ const g=giusto(AN.vis); if(ZSP.v!==g) ZSP.male.push([ZSP.v,g]); else ZSP.giuste++ }
    if(ZSP.onx&&AX.i>=0&&F[AX.i]&&ZSP.x!=null){ const g=giusto(F[AX.i].k); if(ZSP.x!==g) ZSP.male.push(['export',ZSP.x,g]); else ZSP.giuste++ } requestAnimationFrame(giro) }; requestAnimationFrame(giro) }"""


def pagina():
    print('3. nella finestra')
    try: from playwright.sync_api import sync_playwright
    except ImportError: print('SALTATA: manca Playwright'); return
    q = nuova('Palla'); aspetta(lambda: tutto(q)['anim']['mancano'] == 0); ERR = []; rotte = set()
    with sync_playwright() as p:
        b = p.chromium.launch(); g = b.new_page(viewport={'width': 1440, 'height': 810}); g.on('pageerror', lambda e: ERR.append(str(e))); g.add_init_script("localStorage.setItem('scn_job','anim'); window.LENTE=0; const fe=window.fetch; window.fetch=async(u,o)=>{ if(LENTE&&String(u).startsWith('/anim/')) await new Promise(z=>setTimeout(z,LENTE)); return fe(u,o) }"); J = g.evaluate; W = g.wait_for_timeout; att = lambda js, t=60000: g.wait_for_function(js, timeout=t)
        def strada(r):
            u = r.request.url
            if any(x in u for x in rotte) and 'w=240' not in u: rotte.clear(); return r.fulfill(status=404)
            r.continue_()
        g.route('**/anim/**', strada); g.goto(U); att("typeof S!=='undefined'&&S.settings&&S.settings.print_max&&S.device&&AN.st&&AN.st.frames.length"); W(800); J("document.querySelectorAll('.modal.on').forEach(m=>m.classList.remove('on'))")
        pronte = "AN.st.frames.every(x=>AN.img.has(x.f)&&AN.img.get(x.f).r===AN.st.file[x.f].r)"; att(pronte); J(SPIA); g.keyboard.press('End'); W(300); J("AN.vista='';anDisegna()")
        J("""()=>{ window.ZST=new Set(); new MutationObserver(()=>{ const s=document.querySelector('#anStat'); if(!s.hidden) ZST.add(s.innerText.replace(/\\s+/g,' ').trim()) }).observe(document.querySelector('#anStat'),{subtree:true,childList:true,characterData:true,attributes:true}) }""")
        J('LENTE=700'); g.click('#anSel [data-a=allinea]'); att("AN.st.indietro==='align'"); J('ZSP.on=true'); g.keyboard.press('Space'); W(400); t = J("document.querySelector('#anStat').hidden? '' : document.querySelector('#anStat').innerText"); v0 = J("(()=>{ const x=AN.st.frames[anI(AN.cur)], c=document.querySelector('#anV'); return AN.img.has(x.f)||!c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(v=>v) })()"); W(9000); r = J("ZSP"); g.keyboard.press('Space'); J('ZSP.on=false')
        ok('PLAY subito dopo ALIGN: solo i fogli allineati, mai uno di prima', not r['male'] and r['giuste'] > 50, f'giuste {r["giuste"]}, sbagliate {len(r["male"])} {r["male"][:2]}'); ok('e intanto il palco non tiene il foglio storto di prima', v0); ok('mentre aspetta lo dice', 'getting the pictures ready' in t, t); s = J('[...ZST]'); ok('durante ALIGN si leggeva a che foglio era', any(x.startswith('aligning · ') and f'of {N}' in x for x in s), s[:4])
        att(pronte); g.keyboard.press('Control+z'); att("AN.st.indietro!=='align'"); g.keyboard.press('Control+y'); att("AN.st.indietro==='align'"); W(250)
        x = J("[...document.querySelectorAll('#anStrip img')].map((i,n)=>i.src.includes('/'+AN.st.frames[n].f+'.webp')&&i.src.endsWith(AN.st.file[AN.st.frames[n].f].r)&&(i.complete||+i.style.opacity===0||!i.style.opacity))"); ok('la pellicola chiede subito le miniature allineate', all(x), x); W(4000); ok('e si vedono', J("[...document.querySelectorAll('#anStrip img')].every(i=>i.style.opacity!=='0'&&(i.naturalWidth>0||!i.complete))"))
        att(pronte); J('AN.onion=2'); J('LENTE=0'); g.keyboard.press('Home'); g.keyboard.press('ArrowRight'); W(300); ok('onion skin: i vicini sono quelli allineati', J("AN.vista.split(',').slice(5).join()===[0,2].map(i=>AN.st.frames[i].f+AN.st.file[AN.st.frames[i].f].r).join()"), J('AN.vista')); J('AN.onion=0')
        g.keyboard.press('Control+z'); att("AN.st.indietro!=='align'"); att(pronte); J('LENTE=700'); g.click('.anc.on [data-a=export]'); W(300); J('ZSP.x=null;ZSP.male=[];ZSP.giuste=0;AN.img.forEach(x=>x.b.close());AN.img.clear();AX.ch="";ZSP.onx=true;anCarica()'); W(6000); r = J("ZSP"); J('ZSP.onx=false'); J('LENTE=0')
        ok('anteprima di EXPORT: aspetta il fotogramma giusto', not r['male'] and r['giuste'] > 30, f'giuste {r["giuste"]}, sbagliate {len(r["male"])} {r["male"][:2]}'); g.click('#anxX'); att(pronte)
        print('4. le immagini tenute in memoria'); q3 = J('AN.st.frames[3].f'); rotte.add(f'/{q3}.webp'); J("anFa('imposta',{bn:true})"); att('AN.st.bn'); tenta('un\'immagine non arrivata si richiede da sola', lambda: (att(pronte, 8000), ok('un\'immagine non arrivata si richiede da sola', not rotte)))
        ok('nessun errore nella pagina', not ERR, ERR[:3]); b.close()


def memoria():
    q = 'Palla'; api('imposta', nome=q, bn=False); st = tutto(q)['anim']; f = st['frames'][1]['f']; r0 = st['file'][f]['r']; api('imposta', nome=q, bn=True)
    def chiedi(r): x = urllib.request.urlopen(U + f'/anim/{q}/{f}.webp?w=300&r={r}'); x.read(); return x.headers['Cache-Control']
    a, b = chiedi(r0), chiedi(tutto(q)['anim']['file'][f]['r']); ok('chiesto a colori quando e\' gia\' in b/n: il browser non lo tiene come quello a colori', a == 'no-store' and 'max-age' in b, (a, b)); api('imposta', nome=q, bn=False)
    import animazione as A                             # lo stesso archivio, qui dentro: cosi' si puo' cambiare lo scontorno proprio a meta' del file
    a = A._leggi(q); f0 = a['frames'][0]['f']; A.VISTA[0] = q; A.ESPORTA.update(nome=q, fase='write'); A.imposta(q, tipo='dritta'); x = A._prossimo(); A.ESPORTA['fase'] = ''; y = A._prossimo(); ok('tipo di scontorno cambiato mentre si scrive il file: i contorni aspettano la fine', (x is None or x[0] != q) and y and y[0] == q, (x, y))


P = None
try:
    tenta('il conto', conto); P = subprocess.Popen([sys.executable, '-B', '-c', AVVIO], stdout=open(os.path.join(TMP, 'srv.txt'), 'a'), stderr=subprocess.STDOUT)
    def su():
        try: return json.load(urllib.request.urlopen(U + '/api/ping', timeout=2))['ready']
        except OSError: return None
    if not aspetta(su, 60): print(open(os.path.join(TMP, 'srv.txt')).read()[-3000:]); raise SystemExit('il server non parte')
    tenta('ALIGN mentre lavora', servizio); tenta('la finestra', pagina); tenta('le immagini in memoria', memoria)
finally:
    try: P.kill(); P.wait()
    except Exception: pass
    os.chdir('/'); shutil.rmtree(TMP, ignore_errors=True)
print('\nTUTTO BENE' if not KO else f'\n{len(KO)} NON VANNO: ' + ' · '.join(KO)); sys.exit(1 if KO else 0)
