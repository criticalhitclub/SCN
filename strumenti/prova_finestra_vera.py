"""SCN - PROVA D'INSIEME CON LA FINESTRA VERA (5.34) (strumento di sviluppo, non serve per usare il programma).

Gira window.main() intero col pywebview VERO e il motore grafico Qt senza schermo (QT_QPA_PLATFORM=offscreen): schermata di avvio, motore vero, pagina
vera, finestre staccate vere. Il programma e l'archivio sono una copia provvisoria, con scansioni vere (la cartella di SCN_FOTO, se no /tmp/demo/foto).
Gli schermi sono finti (due, uno accanto
all'altro, per il motore Qt sono veri). Quello che NON si prova qui: WebView2 e WKWebView, zoom diversi fra gli schermi.
  giro 1: EDIT col tastino, un'altra foto, rimetti dentro, create_window che si rompe, trascinato fuori, il laboratorio; la x di una finestra; chiudere
          SCN con modifiche di la': domanda, "resta", poi "discard and quit"
  giro 2: SCN riaperto: EDIT nasce di nuovo staccato, sul secondo schermo, dov'era; chiuso con niente da salvare
  giro 3: SCN riaperto senza il secondo schermo: EDIT compare tutto dentro quello che c'e'

  pip install pywebview PyQt6 PyQt6-WebEngine qtpy
  python strumenti/prova_finestra_vera.py        esce con 1 se una prova non passa, con 0 e SALTATA se mancano i pezzi"""
import sys, os, glob, json, shutil, signal, socket, subprocess, tempfile, threading, time, urllib.request
sys.dont_write_bytecode = True
from dove import PROG
FOTO = os.environ.get('SCN_FOTO') or '/tmp/demo/foto'; KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa); return bene


def aspetta(f, s=20):
    t = time.time()
    while time.time() - t < s:
        try: r = f()
        except Exception: r = None
        if r: return r
        time.sleep(.1)
    return None


# ---------------------------------------------------------------- il processo della finestra: window.main() vero
MOTORE = '''
import sys, os
d, porta = sys.argv[1], sys.argv[2]; os.chdir(d); sys.path.insert(0, d); sys.dont_write_bytecode = True
s = open(d + '/server.py', encoding='utf-8').read()
for a, b in (('_probe = probe_ports()', '_probe = {}'), ('PORT = 8765', 'PORT = ' + porta), ('flush_reports()), daemon=True).start()', 'None), daemon=True).start()'),
             ('check_update()), daemon=True).start()', 'None), daemon=True).start()'), ('core.ocr.ensure(core.log_line), core.engine.ensure_orient_model(core.log_line)', 'None, None')):
    assert a in s, a
    s = s.replace(a, b)
import core; core.open_path = lambda *a, **k: None
sys.argv = [d + '/server.py', '--hosted']; exec(compile(s, d + '/server.py', 'exec'), {'__name__': '__main__', '__file__': d + '/server.py'})
'''
VERI = {}


def J(w, codice, attesa=15):
    """una domanda alla pagina, con un limite. Passa da un oggetto JSON: cosi' il valore e' quello, non un testo"""
    r = []; f = threading.Event()
    def fa():
        try: r.append(w.evaluate_js('JSON.stringify([(' + codice + ')()])'))
        except Exception as e: r.append(e)
        f.set()
    threading.Thread(target=fa, daemon=True).start()
    if not f.wait(attesa): raise TimeoutError('pagina muta: ' + codice[:70])
    x = r[0]
    if isinstance(x, Exception): raise x
    x = json.loads(x) if isinstance(x, str) else x; return x[0] if x else None


def finestra(porta, giro):
    import faulthandler; faulthandler.dump_traceback_later(240, exit=True)
    import window as W, webview, pannelli
    W._shortcuts = lambda: None; W.PORT = porta
    def motore(hosted):
        try: os.remove(W._porta_f())
        except OSError: pass
        p = subprocess.Popen([sys.executable, '-c', MOTORE, W.HERE, str(porta)], cwd=W.HERE, env=dict(os.environ, SCN_PORTA_F=W._porta_f(), SCN_APERTA=str(W.APERTA)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); VERI['motore'] = p; return p
    W._start_engine = motore
    vera, parte = webview.create_window, webview.start; NATE = VERI['nate'] = []
    def crea(titolo, *a, **k):
        if VERI.get('rotta') and k.get('url'): raise RuntimeError('forzato dalla prova')
        w = vera(titolo, *a, **k); NATE.append((w, k)); return w
    webview.create_window = crea
    fine = threading.Event()
    def guida():
        try: {'1': giro1, '2': giro2, '3': giro3}[giro](W, webview, pannelli, NATE)
        except Exception as e:
            import traceback; traceback.print_exc(); ok('la prova arriva in fondo', False, repr(e)[:300])
            W._CLOSE['go'] = True; NATE[0][0].destroy()
        fine.set()
    webview.start = lambda **k: parte(guida, **dict(k, gui='qt'))
    W.main(); t = time.time()
    ok('window.main() finisce, motore spento', fine.wait(20) and VERI['motore'].poll() is not None and not W._STACCATE and not webview.windows, (VERI['motore'].poll(), list(W._STACCATE)))
    ok('nessun filo resta appeso', bool(aspetta(lambda: not [t for t in threading.enumerate() if not t.daemon and t is not threading.main_thread()], 5)), [t.name for t in threading.enumerate() if not t.daemon and t is not threading.main_thread()])
    faulthandler.cancel_dump_traceback_later(); sys.exit(bool(KO))


# ---------------------------------------------------------------- quello che fa chi usa SCN
PRONTA = {'cmp': "()=>typeof RP!=='undefined'&&!!RP.name&&!!RP.last&&!RP.volo&&!RP.t", 'labm': "()=>typeof LAB!=='undefined'&&!!(LAB.res&&LAB.res.ok&&LAB.shown&&LAB.shown.ok&&LAB.shown.q===2)"}
def post(W, u, d): return json.loads(urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{W._porta()}{u}', json.dumps(d).encode(), {'Content-Type': 'application/json'}), timeout=60).read() or b'{}')
def pronta(w, id='cmp', s=60): return aspetta(lambda: J(w, PRONTA[id]), s)
def registro(W): return json.loads(urllib.request.urlopen(f'http://127.0.0.1:{W._porta()}/api/state', timeout=10).read())['pan']
def aperto(w, q): return J(w, f"()=>document.querySelector('{q}').classList.contains('on')")
def tasto(w, q): return J(w, f"()=>{{ document.querySelector('{q}').click(); return true }}")
def misure(w): return tuple(round(v) for v in (w.x, w.y, w.width, w.height))
def vicine(a, b, t=3): return max(abs(x - y) for x, y in zip(a, b)) <= t              # Qt conta la posizione con o senza il bordo della finestra: 2 pixel
def chieste(k): return tuple(k[c] for c in ('x', 'y', 'width', 'height'))


def carica(W, NATE):
    """la pagina di SCN nella finestra vera, passando dalla schermata di avvio"""
    p = NATE[0][0]; si = aspetta(lambda: J(p, "()=>typeof S!=='undefined'&&!!S.device&&!!(window.pywebview&&pywebview.api&&pywebview.api.stacca)"), 90)
    ok('dalla schermata di avvio alla pagina di SCN, con window.pywebview.api', bool(si) and J(p, "()=>location.port") == str(W._porta())); return p


def stacca(W, p, NATE, id, fa=None):
    """il tastino -> la finestra nuova e gli argomenti con cui e' nata, o None"""
    n = len(NATE); fa() if fa else tasto(p, f'#{id} .mstac'); aspetta(lambda: len(NATE) > n, 15)
    if len(NATE) == n: ok(f'{id}: nasce una finestra', False, J(p, "()=>[document.querySelector('#toast').textContent,PAN.va]")); return None, None
    w, k = NATE[-1]; aspetta(lambda: J(w, "()=>typeof PAN!=='undefined'&&PAN.su")); aspetta(lambda: J(p, "()=>!PAN.va"), 20); return w, k


def giro1(W, webview, pannelli, NATE):
    print('GIRO 1', flush=True); p = carica(W, NATE); post(W, '/api/scanner', {'backend': 'cartella', 'name': 'FOLDER'}); post(W, '/api/setup_done', {}); aspetta(lambda: not J(p, '()=>S.busy'))
    import layout as LY, core
    for f in ('5_0657.png', '3_0641.png'): os.makedirs(core.DIR_ARRIVO, exist_ok=True); shutil.copy(os.path.join(FOTO, f), os.path.join(core.DIR_ARRIVO, f + '.tmp')); os.replace(os.path.join(core.DIR_ARRIVO, f + '.tmp'), os.path.join(core.DIR_ARRIVO, f))
    post(W, '/api/auto', {}); pronte = lambda: sorted(f[:-4] for f in os.listdir(core.DIR_PRONTE) if f.startswith('CS_') and f.endswith('.png')); aspetta(lambda: len(pronte()) >= 2, 120); aspetta(lambda: not J(p, '()=>S.busy'), 60); n, n2 = pronte()[:2]; J(p, "()=>{ document.querySelectorAll('.modal.on').forEach(x=>x.classList.remove('on')); return 1 }")
    J(p, "()=>{ window._r=null; pywebview.api.davanti('scn').then(x=>window._r=x); return 1 }"); ok('l\'api risponde alla pagina (promessa)', aspetta(lambda: J(p, '()=>_r'), 10) == {'ok': True}, J(p, '()=>_r')); J(p, "()=>{ window._r=null; pywebview.api.stacca('delm',{},null).then(x=>window._r=x); return 1 }"); ok('un pannello fuori elenco: no', aspetta(lambda: J(p, '()=>_r'), 10) == {'ok': False} and len(NATE) == 1)
    S_ = W._schermi(); ok('gli schermi veri', len(S_) >= 1 and all(len(s) == 4 and s[2] > 200 for s in S_), S_)

    print(' EDIT', flush=True); J(p, f"()=>{{ openCmp('{n}'); return 1 }}"); pronta(p); J(p, "()=>{ rpSet('espo',.4); return 1 }"); pronta(p); q, k = stacca(W, p, NATE, 'cmp')
    ok('create_window vero: la seconda finestra c\'e\'', q in webview.windows and len(webview.windows) == 2 and q.native is not None and q.native.isVisible() and q.title == 'SCN · EDIT', q and q.title); ok('la pagina staccata: ?pannello=cmp, pronta', pronta(q) and J(q, '()=>location.search') == '?pannello=cmp')
    ok('si vede solo EDIT, grande quanto la finestra', J(q, "()=>[...document.querySelectorAll('.chassis,.modal')].filter(x=>x.getClientRects().length).map(x=>x.id)") == ['cmp'] and J(q, "()=>{ const r=document.querySelector('#cmp .mbox').getBoundingClientRect(); return Math.abs(r.width-innerWidth)<1&&Math.abs(r.height-innerHeight)<1 }"))
    ok('con la modifica non applicata; in SCN il riquadro e\' chiuso', J(q, '()=>[RP.name,RP.p.reg.espo,RP.dirty]') == [n, .4, True] and not aperto(p, '#cmp')); ok('il registro del motore la vede viva', aspetta(lambda: registro(W)['vivi'].get('cmp') == {'nome': n, 'sporco': True}, 8), registro(W))
    m = misure(q); ok('posizione e misura: quelle chieste, dentro lo schermo', vicine(m, chieste(k)) and any(s[0] <= m[0] and s[1] <= m[1] and m[0] + m[2] <= s[0] + s[2] and m[1] + m[3] <= s[1] + s[3] for s in S_), (m, chieste(k)))
    J(p, f"()=>{{ openCmp('{n2}'); return 1 }}"); ok('un\'altra foto da SCN: di la\' chiede, perche\' c\'e\' da salvare', aspetta(lambda: aperto(q, '#cmpAsk'), 8) and J(q, '()=>RP.name') == n and not aperto(p, '#cmp')); tasto(q, '#cmpAskN'); ok('DISCARD: la foto arriva di la\', senza un\'altra finestra', aspetta(lambda: J(q, '()=>RP.name') == n2, 20) and pronta(q) and len(webview.windows) == 2)
    J(q, "()=>{ rpSet('sat',-30); return 1 }"); pronta(q); f = os.path.join(core.DIR_PRONTE, n2 + '.png'); t = os.path.getmtime(f); tasto(q, '#rpApply'); ok('APPLY di la\' scrive la foto', aspetta(lambda: os.path.getmtime(f) != t and J(q, '()=>!RP.salva&&!RP.dirty'), 40)); q.move(37, 45); q.resize(1000, 640); time.sleep(.5); mossa = misure(q); ok('spostata e ristretta', vicine(mossa, (37, 45, 1000, 640)), mossa)
    tasto(q, '#cmp .mstac'); ok('RIMETTI DENTRO: la finestra vera sparisce, EDIT e\' in SCN', aspetta(lambda: len(webview.windows) == 1 and aperto(p, '#cmp'), 15) and pronta(p) and J(p, '()=>RP.name') == n2 and aspetta(lambda: 'cmp' not in W._STACCATE)); ok('...e il ricordo e\' spento', registro(W) == {'vivi': {}, 'fuori': []}, registro(W))

    print(' create_window CHE SI ROMPE', flush=True); VERI['rotta'] = True; J(p, "()=>{ rpSet('espo',.3); return 1 }"); pronta(p); tasto(p, '#cmp .mstac'); aspetta(lambda: J(p, '()=>!PAN.va'), 15); ok('EDIT resta in SCN con le modifiche, e lo si dice', aperto(p, '#cmp') and J(p, "()=>[RP.p.reg.espo,RP.dirty,getComputedStyle(document.querySelector('#cmp')).visibility]") == [.3, True, 'visible'] and 'STAYS INSIDE SCN' in J(p, "()=>document.querySelector('#toast').textContent") and len(webview.windows) == 1 and not W._STACCATE); VERI['rotta'] = False

    print(' TRASCINATO FUORI, E LA X', flush=True)
    def tira(): J(p, """()=>{ const B=document.querySelector('#cmp .mtop'), r=B.getBoundingClientRect(), e=(t,x,y,b)=>B.dispatchEvent(new PointerEvent(t,{bubbles:true,cancelable:true,isPrimary:true,pointerId:1,pointerType:'mouse',button:t==='pointermove'?-1:0,buttons:b,clientX:x,clientY:y,screenX:x,screenY:y})); B.setPointerCapture=()=>{};
        e('pointerdown',r.left+200,r.top+20,1); e('pointermove',r.left+260,r.top+60,1); e('pointermove',-90,120,1); e('pointerup',-90,120,0); return 1 }""")
    q, k = stacca(W, p, NATE, 'cmp', tira); ok('lasciato fuori da SCN: nasce, dentro uno schermo', bool(q) and bool(pronta(q)) and J(q, '()=>[RP.name,RP.p.reg.espo]') == [n2, .3] and any(s[0] <= k['x'] and s[1] <= k['y'] and k['x'] + k['width'] <= s[0] + s[2] for s in S_), k and chieste(k))
    q.native.on_destroy_window() if False else q.destroy(); ok('la x con una modifica: resta, e chiede', aspetta(lambda: aperto(q, '#cmpAsk'), 8) and q in webview.windows); tasto(q, '#cmpAskC'); q.destroy(); aspetta(lambda: aperto(q, '#cmpAsk'), 8); tasto(q, '#cmpAskN'); ok('DISCARD: si chiude, SCN resta aperto', aspetta(lambda: webview.windows == [p], 10) and aspetta(lambda: not registro(W)['vivi'], 8)); ok('si ricorda staccata', registro(W)['fuori'] == ['cmp'])

    print(' IL LABORATORIO', flush=True); J(p, f"()=>{{ openLab('{n}'); return 1 }}"); pronta(p, 'labm', 90); q, k = stacca(W, p, NATE, 'labm'); ok('nella sua finestra', q in webview.windows and q.title == 'SCN · CUT LAB' and bool(pronta(q, 'labm', 90)) and J(q, '()=>[location.search,LAB.name]') == ['?pannello=labm', n] and not aperto(p, '#labm'))
    J(q, "()=>{ LAB.tune.margine=.3; labChange(true); return 1 }"); ok('una modifica: il motore lo sa', aspetta(lambda: registro(W)['vivi']['labm']['sporco'], 8)); tasto(q, '#labm .mstac'); ok('rimesso dentro con la modifica', aspetta(lambda: webview.windows == [p] and aperto(p, '#labm') and J(p, '()=>LAB.tune&&LAB.tune.margine') == .3, 20), [w.title for w in webview.windows] + [J(p, "()=>[LAB.name,LAB.opening,LAB.tune&&LAB.tune.margine,document.querySelector('#labSub').textContent,document.querySelector('#toast').textContent,S.pan]")]); pronta(p, 'labm', 90); q, k = stacca(W, p, NATE, 'labm'); pronta(q, 'labm', 90); tasto(q, '#labApply'); ok('staccato di nuovo, APPLY: la foto si ritaglia', aspetta(lambda: core.tagli_load().get(n, {}).get('margine') == .3 and J(p, "()=>document.querySelector('#toast').textContent.includes('IS READY')"), 60)); ok('...e la finestra resta li\', vuota', q in webview.windows and J(q, "()=>document.querySelector('#panV').getClientRects().length>0"))

    print(' CHIUDERE SCN', flush=True); e, k = stacca(W, p, NATE, 'cmp', lambda: J(p, f"()=>{{ openCmp('{n}'); return 1 }}")); pronta(e); e.move(2060, 170); J(e, "()=>{ rpSet('espo',.6); return 1 }"); pronta(e); ok('due finestre staccate insieme', len(webview.windows) == 3); p.destroy()
    ok('con una modifica di la\': la domanda, e SCN resta aperto', aspetta(lambda: aperto(e, '#cmpAsk'), 8) and J(e, "()=>document.querySelector('#cmpAskN').textContent") == 'discard and quit' and p in webview.windows); tasto(e, '#cmpAskC'); time.sleep(1.5); ok('KEEP EDITING: tutto resta aperto', len(webview.windows) == 3 and J(e, '()=>RP.dirty') and not W._CLOSE['asking'])
    VERI['t'] = time.time(); p.destroy(); aspetta(lambda: aperto(e, '#cmpAsk'), 8); tasto(e, '#cmpAskN'); ok('DISCARD AND QUIT: si chiudono tutte', aspetta(lambda: not webview.windows, 10), f'{time.time() - VERI["t"]:.1f} s')


def giro3(W, webview, pannelli, NATE):
    print('GIRO 3, il secondo schermo non c\'e\' piu\'', flush=True); p = carica(W, NATE); import core; n = sorted(f[:-4] for f in os.listdir(core.DIR_PRONTE) if f.startswith('CS_'))[0]; S_ = W._schermi(); q, k = stacca(W, p, NATE, 'cmp', lambda: J(p, f"()=>{{ openCmp('{n}'); return 1 }}"))
    m = q and misure(q); ok('EDIT compare tutta dentro lo schermo rimasto', len(S_) == 1 and bool(pronta(q)) and m[0] >= 0 and m[1] >= 0 and m[0] + m[2] <= S_[0][2] + 3 and m[1] + m[3] <= S_[0][3] + 3, (S_, m)); p.destroy(); ok('chiuso', aspetta(lambda: not webview.windows, 6))


def giro2(W, webview, pannelli, NATE):
    print('GIRO 2, SCN riaperto', flush=True); p = carica(W, NATE); import core; n = sorted(f[:-4] for f in os.listdir(core.DIR_PRONTE) if f.startswith('CS_'))[0]; r = json.load(open(core.STATE, encoding='utf-8')).get('staccati'); ok('dove stavano sta in stato.json', set(r or {}) == {'cmp', 'labm'} and vicine((r['cmp']['x'], r['cmp']['y']), (2060, 170)), r)
    q, k = stacca(W, p, NATE, 'cmp', lambda: J(p, f"()=>{{ openCmp('{n}'); return 1 }}")); ok('EDIT nasce staccato, dov\'era', q is not None and bool(pronta(q)) and chieste(k) == tuple(r['cmp'][c] for c in 'xywh') and not aperto(p, '#cmp'), k and chieste(k))
    m = misure(q); ok('...sul secondo schermo, la finestra vera', vicine(m, chieste(k)) and m[0] > 1920, m)
    t = time.time(); p.destroy(); ok('niente da salvare: SCN e la finestra si chiudono subito', aspetta(lambda: not webview.windows, 6) and time.time() - t < 2, f'{time.time() - t:.2f} s')


# ---------------------------------------------------------------- chi lancia: copia, tre giri, e nessun processo dimenticato
def vivi(gruppo):
    n = []
    for d in glob.glob('/proc/[0-9]*/stat'):
        try: x = open(d).read().rsplit(')', 1)[1].split()
        except OSError: continue
        if int(x[2]) == gruppo and x[0] != 'Z': n.append(int(d.split('/')[2]))
    return n


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--finestra': sys.path.insert(0, os.getcwd()); finestra(int(sys.argv[2]), sys.argv[3])
    if not os.path.isdir('/proc'): print('SALTATA: gira solo su Linux'); sys.exit(0)
    if not os.path.exists(os.path.join(FOTO, '5_0657.png')): print(f'SALTATA: servono le scansioni vere in {FOTO}'); sys.exit(0)
    if subprocess.run([sys.executable, '-c', 'import webview, PyQt6.QtWebEngineWidgets, qtpy'], capture_output=True, env=dict(os.environ, QT_QPA_PLATFORM='offscreen')).returncode: print('SALTATA: servono pywebview, PyQt6, PyQt6-WebEngine e qtpy'); sys.exit(0)
    BASE = tempfile.mkdtemp(prefix='scn_finestra_vera_'); TMP = os.path.join(BASE, 'SCN'); os.makedirs(TMP)
    for f in glob.glob(os.path.join(PROG, '*')):
        b = os.path.basename(f)
        if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b not in ('log.txt', 'cartella_archivio.txt'): shutil.copy(f, TMP)
        elif b in ('rullini', 'lingue', 'temi', 'modelli', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
    amb = dict(os.environ, QT_QPA_PLATFORM='offscreen:configfile=' + os.path.join(BASE, 'schermi.json'), QTWEBENGINE_CHROMIUM_FLAGS='--no-sandbox --disable-gpu', PYTHONPATH=os.path.dirname(os.path.abspath(__file__)))
    def schermi(*S): json.dump({'synchronousWindowSystemEvents': False, 'windowFrameMargins': True, 'screens': [dict(name=f'S{i}', x=x, y=0, width=w, height=h, logicalDpi=96, logicalBaseDpi=96, dpr=1) for i, (x, w, h) in enumerate(S)]}, open(os.path.join(BASE, 'schermi.json'), 'w'))
    try:
        for giro in '123':
            schermi(*((0, 1920, 1080), (1920, 2560, 1440))[:1 if giro == '3' else 2])
            for porta in range(18801, 18890, 10):
                with socket.socket() as s:
                    if s.connect_ex(('127.0.0.1', porta)): break
            p = subprocess.Popen([sys.executable, os.path.abspath(__file__), '--finestra', str(porta), giro], cwd=TMP, env=amb, start_new_session=True, stderr=open(os.path.join(BASE, 'err.txt'), 'w'))
            try: rc = p.wait(260)
            except subprocess.TimeoutExpired: rc = 'tempo scaduto'
            time.sleep(1); resto = vivi(p.pid)
            if not ok(f'giro {giro}: esce con 0, nessun processo rimasto', rc == 0 and not resto, (rc, [open(f'/proc/{x}/cmdline').read().replace('\0', ' ')[:80] for x in resto])): print(open(os.path.join(BASE, 'err.txt')).read()[-3500:])
            if resto: os.killpg(p.pid, signal.SIGKILL)
        t = open(os.path.join(TMP, 'log.txt'), encoding='utf-8').read(); ok('nessun errore nel registro', 'Traceback' not in t, t[t.find('Traceback'):][:700] if 'Traceback' in t else ''); print('\n'.join('    ' + r for r in t.splitlines() if 'finestra:' in r))
    finally: os.environ.get('SCN_TIENI') or shutil.rmtree(BASE, ignore_errors=True)
    print('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(bool(KO))
