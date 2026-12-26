"""SCN - PROVA DEL SECONDO MONITOR (5.34) (strumento di sviluppo, non serve per usare il programma).

Un motore vero in una cartella provvisoria, con lo scanner finto e un vetro disegnato qui: la seconda finestra riceve il vetro, la zona riletta nitida,
la foto con le modifiche in diretta uguali a quelle del pannello R, si chiude subito e da sola non tiene acceso SCN. Poi window.py con un pywebview
finto: su quale monitor si apre, il tasto che la chiude, la X, la chiusura di SCN.

  python strumenti/prova_secondo.py        esce con 1 se una prova non passa"""
import sys, os, glob, json, time, shutil, types, base64, tempfile, threading, subprocess, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); TMP = tempfile.mkdtemp(prefix='scn_secondo_')
for f in glob.glob(os.path.join(ROOT, '*.py')) + glob.glob(os.path.join(ROOT, '*.html')) + [os.path.join(ROOT, 'VERSION')]:
    if os.path.exists(f): shutil.copy(f, TMP)
for d in ('lingue', 'temi'): shutil.copytree(os.path.join(ROOT, d), os.path.join(TMP, d))
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np, cv2
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


# ------------------------------------------------------------------ la finestra
class Ev(list):
    def __iadd__(self, f): self.append(f); return self
class Win:
    def __init__(self, t, **k): self.t, self.k, self.pieno = t, k, 0; self.events = types.SimpleNamespace(closed=Ev(), closing=Ev()); self.x, self.y, self.width, self.height = 100, 50, 1200, 800
    def destroy(self): [f() for f in self.events.closed]
    def toggle_fullscreen(self): self.pieno += 1
Sc = lambda x, y, w, h: types.SimpleNamespace(x=x, y=y, width=w, height=h)
fatte = []; W = types.ModuleType('webview'); W.create_window = lambda t, **k: fatte.append(Win(t, **k)) or fatte[-1]; sys.modules['webview'] = W
import window
chieste = []; window._porta = lambda: 8765; window._engine_call = lambda *a, **k: chieste.append(a); window._log = lambda *a: None; P = window._Ponte()
A, B, C = Sc(0, 0, 1920, 1080), Sc(1920, 0, 2560, 1440), Sc(-1280, 0, 1280, 1024); window._DUE['prima'] = Win('SCN')
W.screens = [A]; ok('un monitor solo, all\'avvio: non si apre niente', P.secondo(True) == {'aperta': False} and not fatte)
r = P.secondo(); ok('un monitor solo, col tasto: finestra normale, e lo dice', r == {'aperta': True, 'unico': True} and 'screen' not in fatte[-1].k)
ok('il tasto di nuovo la chiude', P.secondo() == {'aperta': False} and window._DUE['win'] is None)
W.screens = [A, B, C]; r = P.secondo(); ok('tre monitor: si apre a tutto schermo sul piu\' grande degli altri', r == {'aperta': True, 'unico': False} and fatte[-1].k['screen'] is B and fatte[-1].k['maximized'] and fatte[-1].k['url'].endswith('/secondo')); P.secondo()
window._DUE['prima'].x = 2200; P.secondo(); ok('SCN spostato sul secondo: la finestra va sul primo', fatte[-1].k['screen'] is A)
P.pieno(); ok('tutto schermo', fatte[-1].pieno == 1); chieste.clear(); fatte[-1].destroy(); time.sleep(.2)
ok('chiusa con la X: la prossima volta non si riapre da sola', window._DUE['win'] is None and [c[0] for c in chieste] == ['/api/secondo'])
P.secondo(True); chieste.clear(); window._prima_chiusa(); time.sleep(.3); ok('si chiude SCN: va via anche lei, e resta segnato che era aperta', window._DUE['win'] is None and not chieste)

# ------------------------------------------------------------------ il motore
V = np.full((2340, 1700, 3), 246, np.uint8); rn = np.random.default_rng(4)
for i, (x, y) in enumerate(((100, 120), (900, 140), (110, 1000))):
    f = cv2.resize(rn.integers(30, 220, (9, 12, 3), np.uint8), (700, 500), interpolation=cv2.INTER_CUBIC); f[::20, :, :] = 20; f[:, ::20, :] = 235; V[y:y + 500, x:x + 700] = f
os.makedirs(os.path.join(TMP, 'SCANS', '.scn')); json.dump(dict(scanner=dict(backend='prova', id=os.path.join(TMP, 'vetro.png'), name='Finto'), setup_done=True, supporto='stampe', medium='stampe', dpi=300, deep='off', volti=False, ai_auto=False, controlla=False), open(os.path.join(TMP, 'SCANS', '.scn', 'state.json'), 'w'))
json.dump(dict(layout=2, created='5.33'), open(os.path.join(TMP, 'SCANS', '.scn', 'layout.json'), 'w')); cv2.imwrite(os.path.join(TMP, 'vetro.png'), V); pf = os.path.join(TMP, 'porta')
env = dict(os.environ, SCN_PROVA=os.path.join(TMP, 'vetro.png'), SCN_PROVA_DPI='200', SCN_PORTA_F=pf); srv = subprocess.Popen([sys.executable, 'server.py', '--no-window'], env=env, stdout=open('out.txt', 'w'), stderr=subprocess.STDOUT)
try:
    for _ in range(150):
        if os.path.exists(pf) and open(pf).read().strip(): break
        time.sleep(.1)
    BASE = f'http://127.0.0.1:{int(open(pf).read())}'
    def get(p): return urllib.request.urlopen(BASE + p, timeout=30).read()
    def post(p, **b): return json.loads(urllib.request.urlopen(urllib.request.Request(BASE + p, json.dumps(b).encode(), {'Content-Type': 'application/json', 'Origin': BASE}), timeout=60).read() or b'{}')
    class Ascolto:
        def __init__(self, q=''):
            self.m = []; self.fine = False; self.r = urllib.request.urlopen(BASE + '/events' + q, timeout=120); threading.Thread(target=self.giro, daemon=True).start()
        def giro(self):
            try:
                for ln in self.r:
                    if ln.startswith(b'data: '): self.m.append(json.loads(ln[6:]))
            except Exception: pass
            self.fine = True
        def aspetta(self, k, t=40, se=lambda m: True, da=0):
            t0 = time.time()
            while time.time() - t0 < t:
                z = [m for m in self.m[da:] if m.get('kind') == k and se(m)]
                if z: return z[-1]
                time.sleep(.05)
            raise SystemExit(f'non arriva: {k}\n' + open('out.txt').read()[-1500:])
    def img(u): return cv2.imdecode(np.frombuffer(base64.b64decode(u.split(',', 1)[1]), np.uint8), 1).astype(np.float32)
    post('/api/lingua', lingua='it'); pag = get('/secondo').decode(); ok('la pagina ha carattere, logo e lingua di SCN', "font-family:'Inter SCN'" in pag and '<svg viewBox="0 0 2272' in pag and 'data-lingua="it"' in pag)
    m = Ascolto(); s = Ascolto('?secondo=prova1'); ok('la finestra di sempre sa che la seconda e\' aperta', m.aspetta('viste')['n'] == 1)
    ok('senza anteprima: niente immagini e nessun errore', post('/api/secondo_img', name='', q=[0, 0, 1, 1]).get('ok') is False)
    post('/api/preview'); m.aspetta('preview'); m.aspetta('busy', se=lambda k: not k['on'], da=2)
    a = post('/api/secondo_img', name='', q=[.05, .04, .45, .25], max=600); ok('una zona del vetro, dall\'anteprima', a['ok'] and a['dpi'] == 100 and abs(a['q'][2] - .45) < .01, a.get('q'))
    n = len(s.m); r = post('/api/zona', q=[.05, .04, .45, .25]); z = s.aspetta('zona', da=n); b = post('/api/secondo_img', name='', q=[.06, .05, .4, .2], max=900)
    ok('la zona riletta nitida arriva alla seconda finestra', r['ok'] and b.get('nitida') and b['dpi'] >= 200, z['dpi'])
    x, y, w, h = b['q']; att = cv2.resize(V[round(y * 2340):round((y + h) * 2340), round(x * 1700):round((x + w) * 1700)], img(b['img']).shape[1::-1], interpolation=cv2.INTER_AREA).astype(np.float32); e = float(np.abs(att - img(b['img'])).mean())
    ok('ed e\' proprio quel pezzo di vetro', e < 14, round(e, 1)); ok('fuori dalla zona letta resta l\'anteprima', not post('/api/secondo_img', name='', q=[.5, .5, .4, .3]).get('nitida'))
    ok('la zona non ha scritto niente nell\'archivio', not [f for f in glob.glob('**/CS_*', recursive=True)])
    m.aspetta('busy', se=lambda k: not k['on'], da=len(m.m) - 6); n = len(m.m); post('/api/scan'); ris = m.aspetta('result', 60, da=n)['result']['name']; bx = m.aspetta('box_state', se=lambda k: k['state'] == 'done')
    ok('il riquadro fatto sa il nome della sua foto', bx.get('name') == ris, ris); m.aspetta('busy', 60, se=lambda k: not k['on'], da=n)
    n = len(s.m); par = {'reg': {'temp': 50}}; post('/api/secondo', name=ris, params=par, box=0); d = s.aspetta('secondo', da=n)['secondo']; ok('la foto aperta e le sue modifiche arrivano di la\'', d['name'] == ris and d['params'] == par)
    f0, f1 = (post('/api/secondo_img', name=ris, params=p_, q=[0, 0, 1, 1], max=500, prima=True) for p_ in (None, par)); d = img(f1['img']).mean((0, 1)) - img(f0['img']).mean((0, 1))
    ok('la temperatura si vede in diretta: piu\' rosso, meno blu', d[2] - d[0] > 4, [round(float(v), 1) for v in d]); ok('nel confronto l\'originale non cambia', np.abs(img(f1['orig']) - img(f0['img'])).mean() < 3)
    f2 = post('/api/secondo_img', name=ris, params=None, q=[.25, .25, .1, .1], max=2000); W_, H_ = f2['size']; ok('ingrandendo escono i pixel veri', abs(img(f2['img']).shape[1] - f2['q'][2] * W_) < 1.5, (f2['size'], img(f2['img']).shape))
    ok('una foto che non c\'e\'', post('/api/secondo_img', name='../../etc/passwd', q=[0, 0, 1, 1]).get('ok') is False)
    n = len(m.m); t0 = time.time(); post('/api/secondo', via='prova1'); v = m.aspetta('viste', 5, da=n); ok('chiusa la seconda finestra, il tasto si spegne subito', v['n'] == 0 and time.time() - t0 < 1.5, round(time.time() - t0, 2))
finally:
    srv.terminate()
    try: srv.wait(10)
    except Exception: srv.kill()
# da sola non tiene acceso SCN: la conta del watchdog
import inspect, server
ok('il controllo "la finestra c\'e\'" non conta la seconda', 'len(HUB.clients) > len(HUB.viste)' in inspect.getsource(server.watchdog))
os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True); print('TUTTO BENE' if not KO else 'NON PASSANO: ' + '; '.join(KO)); os._exit(1 if KO else 0)
