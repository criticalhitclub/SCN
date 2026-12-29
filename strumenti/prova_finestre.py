"""SCN - PROVA DELLE FINESTRE STACCATE, dalla parte di window.py (5.34) (strumento di sviluppo, non serve per usare il programma).

pywebview qui e' finto, ma con lo stesso contratto della 6.2.1: 'closing' chiamato nel filo delle finestre (chi lo ferma blocca tutto: si misura),
'closed' in un filo a parte, destroy() che ripassa da 'closing', start() che finisce solo quando non c'e' piu' NESSUNA finestra. Il motore e' un piccolo
server che risponde e si segna le richieste.
  1. elenco fisso dei pannelli, lo stesso nella pagina; gli argomenti di create_window
  2. posizione e misura: uno schermo, due affiancati, uno che non c'e' piu', coordinate negative, valori assurdi, il mouse
  3. una finestra per pannello; ridotta a icona torna su; rinascere dopo una chiusura
  4. create_window che rifiuta, si rompe o motore spento: un no alla pagina, e niente resta in giro
  5. la x della finestra staccata: chiude, chiede, pagina bloccata
  6. chiudere SCN: via tutte, le posizioni nel saluto al motore; domanda, "resta", "discard"; mai il filo bloccato

  python strumenti/prova_finestre.py        esce con 1 se una prova non passa"""
import sys, os, re, json, math, time, types, threading, http.server
from dove import PROG; sys.path.insert(0, PROG); sys.dont_write_bytecode = True
import pannelli as P, window as W
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def aspetta(f, s=8):
    t = time.time()
    while time.time() - t < s:
        if f(): return True
        time.sleep(.01)
    return bool(f())


LOG = []; W._log = lambda m: LOG.append(str(m)); W._shortcuts = lambda: None
RICHIESTE = []; RISPOSTE = {}


class Motore(http.server.BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def do_POST(s):
        d = json.loads(s.rfile.read(int(s.headers.get('Content-Length') or 0)) or b'{}'); RICHIESTE.append((s.path, d)); b = json.dumps(RISPOSTE.get(s.path, {'ok': True})).encode()
        s.send_response(200); s.send_header('Content-Length', str(len(b))); s.end_headers(); s.wfile.write(b)


srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Motore); threading.Thread(target=srv.serve_forever, daemon=True).start(); PORTA = srv.server_address[1]
W._porta = lambda: PORTA


class Evento:
    def __init__(s, fermo=False): s.f = []; s.fermo = fermo
    def __iadd__(s, g): s.f.append(g); return s
    def dai(s):
        if s.fermo: return any(g() is False for g in list(s.f))          # True = non chiudere
        threading.Thread(target=lambda: [g() for g in list(s.f)], daemon=True).start()


class Finestra:
    """una finestra di pywebview: le cose della finestra passano una alla volta (il filo delle finestre)"""
    def __init__(s, titolo, **k):
        s.titolo, s.k = titolo, k; s.x, s.y, s.width, s.height = k.get('x') if k.get('x') is not None else 100, k.get('y') if k.get('y') is not None else 80, k['width'], k['height']; s.js = []; s.risponde = {}; s.fatto = []; s.viva = True
        s.events = types.SimpleNamespace(closing=Evento(True), **{n: Evento() for n in ('closed', 'minimized', 'restored', 'maximized')})
    def chiudi_x(s):
        """la x: -> si e' chiusa?"""
        with FILO:
            if not s.viva: return True
            t = time.time(); no = s.events.closing.dai(); FERMO.append(time.time() - t)
            if no: return False
            s.viva = False; FINESTRE.remove(s)
        s.events.closed.dai(); return True
    def destroy(s): s.fatto.append('destroy'); s.chiudi_x()
    def evaluate_js(s, c):
        s.js.append(c); r = next((v for k, v in s.risponde.items() if k in c), None)
        if callable(r): return r()
        return r
    def show(s): s.fatto.append('show')
    def restore(s): s.fatto.append('restore')
    def move(s, x, y): s.fatto.append('move'); s.x, s.y = x, y
    def resize(s, w, h): s.fatto.append('resize'); s.width, s.height = w, h


FILO = threading.RLock(); FERMO = []; FINESTRE = []; SCHERMI = [(0, 0, 1920, 1080)]; COME = {'crea': None}


def crea(titolo, url=None, html=None, js_api=None, **k):
    if COME['crea'] is not None and url: return COME['crea']()
    f = Finestra(titolo, url=url, html=html, js_api=js_api, **k); FINESTRE.append(f); return f


sys.modules['webview'] = types.SimpleNamespace(create_window=crea, screens=[])
webview = sys.modules['webview']


class Elenco:
    """webview.screens della 6.2.1 (proxy_tools.Proxy): si scorre, ma callable() dice di si', e chiamarlo e' un errore"""
    def __init__(s, v): s.v = v
    def __iter__(s): return iter(s.v)
    def __call__(s): raise TypeError("'list' object is not callable")


def schermi(*S): webview.screens = Elenco([types.SimpleNamespace(x=x, y=y, width=w, height=h, frame=None) for x, y, w, h in S])


def pulito():
    """una finestra di SCN nuova, come fa main()"""
    for f in list(FINESTRE): f.events.closing.f.clear(); f.events.closed.f.clear(); f.chiudi_x()
    time.sleep(.15); W._STACCATE.clear(); W._CLOSE.update(asking=False, go=False, t=0.0, proc=None); W._CLOSE.pop('di', None); W._PRINC.update(win=None, posti={}, icona=False); RICHIESTE.clear(); RISPOSTE.clear(); LOG.clear(); COME['crea'] = None; schermi((0, 0, 1920, 1080))
    g = W._Guscio(); f = crea('SCN', html='x', js_api=g, width=1560, height=980); W._con_guscio(f); f.events.closing += (lambda: W._on_closing(f)); return g, f


nate = lambda: [f for f in FINESTRE if f.k.get('url')]


def prova_apre():
    print('1. APRIRE'); g, f = pulito(); r = g.stacca('cmp', {}, None); q = nate(); ok('nasce la finestra di EDIT', r == {'ok': True} and len(q) == 1)
    k = q[0].k; ok('titolo, indirizzo (sempre il motore di questa finestra), aspetto', (q[0].titolo, k['url']) == ('SCN · EDIT', f'http://127.0.0.1:{PORTA}/?pannello=cmp') and k['background_color'] == W.BG and k['text_select'] is False and k['zoomable'] is False and k['js_api'] is g and k['min_size'] == P.minimo('cmp'), k)
    ok('col tastino: accanto alla finestra di SCN', (k['x'], k['y'], k['width'], k['height']) == (160, 140, 1280, 860), (k['x'], k['y'], k['width'], k['height']))
    for x in ('delm', 'http://sito.example', '../x', '', None, 5, ['cmp'], {'a': 1}, 'CMP', 'cmp '): r = g.stacca(x); ok(f'{x!r}: no', r == {'ok': False} and len(nate()) == 1) if r != {'ok': False} or len(nate()) != 1 else None
    ok('solo i pannelli dell\'elenco', len(nate()) == 1 and set(W._STACCATE) == {'cmp'}); api = sorted(n for n in dir(g) if not n.startswith('_')); ok('la pagina puo\' chiedere solo questo', api == ['chiudi', 'davanti', 'resta', 'stacca'], api)
    s = open(os.path.join(PROG, 'ui.html'), encoding='utf-8').read(); b = s[s.index('const PANNELLI={'):s.index('const panApi=')]; e = {i: (n, int(w), int(h)) for i, n, w, h in re.findall(r"^\s+(\w+):\{nome:'([^']+)', w:(\d+), h:(\d+)", b, re.M) + re.findall(r"\bP\('(\w+)','([^']+)',(\d+),(\d+)", b)}; ok('lo stesso elenco nella pagina', e == P.ELENCO, (e, P.ELENCO))


def prova_posto():
    print('2. DOVE'); uno = [(0, 0, 1920, 1040)]; due = uno + [(1920, 0, 2560, 1400)]; sin = uno + [(-1280, 100, 1280, 984)]; D = lambda p, S, m=None, i='cmp': P.dentro(i, p, S, m); T = lambda q: tuple(q[c] for c in 'xywh')
    def sta(q, S): return any(s[0] <= q['x'] and s[1] <= q['y'] and q['x'] + q['w'] <= s[0] + s[2] and q['y'] + q['h'] <= s[1] + s[3] for s in S)
    ok('sta gia\' bene: non si tocca', T(D({'x': 100, 'y': 50, 'w': 1200, 'h': 800}, uno)) == (100, 50, 1200, 800)); ok('secondo schermo a destra', T(D({'x': 2500, 'y': 200, 'w': 1400, 'h': 900}, due)) == (2500, 200, 1400, 900)); ok('secondo schermo a sinistra (coordinate negative)', T(D({'x': -1200, 'y': 120, 'w': 1000, 'h': 800}, sin)) == (-1200, 120, 1000, 800))
    q = D({'x': 2500, 'y': 200, 'w': 1400, 'h': 900}, uno); ok('lo schermo non c\'e\' piu\': tutta dentro quello che c\'e\'', sta(q, uno) and (q['w'], q['h']) == (1400, 900), T(q)); ok('piu\' grande dello schermo: si stringe', T(D({'x': -50, 'y': -50, 'w': 4000, 'h': 3000}, uno)) == (0, 0, 1920, 1040)); ok('a cavallo: nello schermo che copre di piu\'', T(D({'x': 1700, 'y': 10, 'w': 1000, 'h': 700}, due)) == (1920, 10, 1000, 700))
    ok('niente posizione: al centro del principale', T(D({}, due)) == (320, 90, 1280, 860)); ok('il mouse sceglie lo schermo', D({'x': 1800, 'y': 30, 'w': 900, 'h': 700}, due, (1950, 40))['x'] == 1920)
    strani = [None, 'boh', [], {'x': 'a', 'y': 1}, {'x': float('nan'), 'y': 0, 'w': float('inf'), 'h': 9}, {'x': 1e300, 'y': -1e300, 'w': -5, 'h': 0}, {'x': True, 'y': False}, {'x': -32000, 'y': -32000, 'w': 160, 'h': 28}, {'w': 10 ** 400, 'h': 5}]
    ok('valori assurdi: sempre una finestra buona', all(sta(D(p, S), S) and D(p, S)['w'] >= P.minimo('cmp')[0] and D(p, S, i='labm')['w'] >= P.minimo('labm')[0] for p in strani for S in (uno, due, sin))); ok('schermi assurdi: non contano', D({}, [(0, 0, 0, 0), ('a', 1, 2, 3), None and 1, (0, 0, float('nan'), 5)][:2]) is None and D({}, []) is None and D({}, None) is None and T(D({}, [(0, 0, 0, 0), (0, 0, 1000, 700)])) == (0, 0, 1000, 700))
    schermo = [(0, 0, 640, 400)]; ok('uno schermo piccolissimo: ci sta', sta(D({}, schermo), schermo))
    g, f = pulito(); schermi((0, 0, 1920, 1080), (1920, 0, 2560, 1440)); g.stacca('cmp', {'x': 2000, 'y': 100, 'w': 1500, 'h': 1000}); k = nate()[0].k; ok('window.py: si riapre dov\'era', (k['x'], k['y'], k['width'], k['height']) == (2000, 100, 1500, 1000))
    g, f = pulito(); g.stacca('cmp', {'x': 2000, 'y': 100, 'w': 1500, 'h': 1000}); k = nate()[0].k; ok('window.py: senza il secondo schermo, dentro il primo', (k['x'], k['y']) == (420, 80), (k['x'], k['y'])); m0 = W._mouse
    g, f = pulito(); schermi((0, 0, 1920, 1080), (1920, 0, 2560, 1440)); W._mouse = lambda: (3000.0, 300.0); g.stacca('labm', {'x': 5, 'y': 5}, [200, 16]); k = nate()[0].k; ok('trascinata: sotto il mouse, sull\'altro schermo', (k['x'], k['y']) == (2800, 284), (k['x'], k['y']))
    g, f = pulito(); W._mouse = lambda: None; g.stacca('labm', {'x': 700, 'y': 100}, ['x', float('nan')]); k = nate()[0].k; ok('senza la posizione vera del mouse: quella della pagina', (k['x'], k['y']) == (640, 100), (k['x'], k['y'])); W._mouse = m0
    g, f = pulito(); webview.screens = None; ok('schermi sconosciuti: si apre lo stesso, al centro', g.stacca('cmp', {'x': 9000, 'y': 9000})['ok'] and nate()[0].k['x'] is None)
    g, f = pulito(); g.stacca('cmp', {'x': 100, 'y': 100}); q = nate()[0]; q.x, q.y = 5000, 5000; ok('finita fuori (zoom diversi fra gli schermi): la si riporta dentro', aspetta(lambda: 'move' in q.fatto, 3) and q.x + q.width <= 1920 and q.y + q.height <= 1080, (q.x, q.y))


def prova_una():
    print('3. UNA SOLA'); g, f = pulito(); [g.stacca('cmp') for _ in range(3)]; q = nate()[0]; ok('tre volte: una finestra, portata davanti', len(nate()) == 1 and q.fatto.count('show') == 2 and 'restore' not in q.fatto); q.events.minimized.dai(); time.sleep(.05); g.davanti('cmp'); ok('ridotta a icona: torna su', 'restore' in q.fatto)
    g.stacca('labm'); ok('ogni pannello la sua', len(nate()) == 2); T = [threading.Thread(target=g.stacca, args=('cmp',)) for _ in range(6)]; [t.start() for t in T]; [t.join() for t in T]; ok('sei richieste insieme: sempre una', len([x for x in nate() if 'cmp' in x.k['url']]) == 1)
    q.x, q.y = 333, 222; q.events.restored.dai(); time.sleep(.05); ok('chiusa dalla pagina', g.chiudi('cmp')['ok'] and aspetta(lambda: 'cmp' not in W._STACCATE)); d = [d for p, d in RICHIESTE if p == '/api/pannelli']; ok('il motore sa che e\' chiusa e dov\'era', d == [{'azione': 'chiusa', 'id': 'cmp', 'finestra': True, 'posto': {'x': 333, 'y': 222, 'w': 1280, 'h': 860}}], d)
    ok('e si puo\' riaprire', g.stacca('cmp')['ok'] and len(nate()) == 2); ok('chiudere una che non c\'e\'', g.chiudi('boh') == {'ok': False} and g.davanti(['x'] and 'boh') == {'ok': False} and g.resta('boh') == {'ok': False})


def prova_errori():
    print('4. QUANDO NON SI PUO\'')
    def rotta(): raise RuntimeError('WebView2 non parte')
    for nome, c in (('create_window si rompe', rotta), ('create_window rifiuta', lambda: None)):
        g, f = pulito(); COME['crea'] = c; ok(nome + ': un no, niente resta', g.stacca('cmp') == {'ok': False} and not W._STACCATE and any('non staccato' in x for x in LOG), LOG); COME['crea'] = None; ok('...e la volta dopo si puo\'', g.stacca('cmp') == {'ok': True})
    g, f = pulito(); p0 = W._porta; W._porta = lambda: None; ok('motore spento: un no', g.stacca('cmp') == {'ok': False} and not W._STACCATE); W._porta = p0


def prova_x():
    print('5. LA X DELLA FINESTRA STACCATA'); g, f = pulito(); g.stacca('cmp'); q = nate()[0]; FERMO.clear(); q.risponde = {'staccoX': 'chiudi'}; r = q.chiudi_x(); ok('niente da salvare: si chiude', r is False and aspetta(lambda: not q.viva and not W._STACCATE)); ok('SCN resta', f.viva)
    g.stacca('cmp'); q = nate()[0]; q.risponde = {'staccoX': 'chiede'}; q.chiudi_x(); time.sleep(.15); ok('da salvare: resta aperta, chiede la pagina', q.viva and 'staccoX' in q.js[-1]); time.sleep(1.1); n = len(q.js); q.chiudi_x(); time.sleep(.1); ok('un\'altra x: chiede ancora, non chiude', q.viva and len(q.js) == n + 1); g.chiudi('cmp'); ok('risposto: si chiude', aspetta(lambda: not q.viva))
    g.stacca('cmp'); q = nate()[0]; via = threading.Event(); q.risponde = {'staccoX': lambda: via.wait(20)}; q.chiudi_x(); time.sleep(.2); a = q.chiudi_x(); time.sleep(1); b = q.chiudi_x(); via.set(); ok('pagina bloccata: la seconda x dopo un secondo chiude', a is False and b is True and not q.viva); ok('il filo delle finestre non si e\' mai fermato', max(FERMO) < .05, f'{max(FERMO) * 1000:.1f} ms')


def prova_scn():
    print('6. CHIUDERE SCN'); FERMO.clear(); g, f = pulito(); RISPOSTE['/api/cutlab'] = {'dirty': False}; t = time.time(); f.chiudi_x(); ok('senza finestre staccate: come prima', aspetta(lambda: not f.viva) and time.time() - t < .5 and [p for p, _ in RICHIESTE] == ['/api/cutlab'] and W._posti() == b'{}', RICHIESTE)
    g, f = pulito(); RISPOSTE['/api/cutlab'] = {'dirty': False}; g.stacca('cmp'); g.stacca('labm'); A, B = nate(); A.risponde = B.risponde = {'staccoEsce': 'chiudi'}; A.x, A.y = 40, 50; t = time.time(); f.chiudi_x(); ok('niente da salvare: via tutte, subito', aspetta(lambda: not FINESTRE) and time.time() - t < 1, f'{time.time() - t:.2f} s')
    aspetta(lambda: not W._STACCATE); d = json.loads(W._posti()); ok('le posizioni vanno col saluto al motore, non una per una', d == {'posti': {'cmp': {'x': 40, 'y': 50, 'w': 1280, 'h': 860}, 'labm': {'x': 160, 'y': 140, 'w': 1280, 'h': 860}}} and not [1 for p, _ in RICHIESTE if p == '/api/pannelli'], d); ok('dopo la chiusura non se ne aprono altre', g.stacca('cmp') == {'ok': False})
    g, f = pulito(); RISPOSTE['/api/cutlab'] = {'dirty': False}; g.stacca('cmp'); A = nate()[0]; A.risponde = {'staccoEsce': 'chiede'}; f.chiudi_x(); ok('di la\' c\'e\' da salvare: SCN aspetta, e la porta davanti', aspetta(lambda: 'show' in A.fatto) and f.viva and A.viva); time.sleep(1.2); n = A.fatto.count('show'); f.chiudi_x(); ok('un\'altra x su SCN: non chiude, riporta davanti la domanda', aspetta(lambda: A.fatto.count('show') > n) and f.viva)
    g.resta('cmp'); time.sleep(.2); ok('KEEP EDITING: tutto resta aperto', f.viva and A.viva and not W._CLOSE['asking']); f.chiudi_x(); time.sleep(.2); g.chiudi('cmp'); ok('DISCARD AND QUIT: si chiude tutto', aspetta(lambda: not FINESTRE))
    g, f = pulito(); RISPOSTE['/api/cutlab'] = {'dirty': False}; g.stacca('cmp'); A = nate()[0]; via = threading.Event(); A.risponde = {'staccoEsce': lambda: via.wait(30)}; t = time.time(); f.chiudi_x(); ok('pagina staccata bloccata: SCN si chiude lo stesso', aspetta(lambda: not FINESTRE, 6) and time.time() - t < 3, f'{time.time() - t:.1f} s'); via.set()
    g, f = pulito(); W._CLOSE['proc'] = types.SimpleNamespace(poll=lambda: 1); g.stacca('cmp'); g.stacca('labm'); ok('motore morto: la x chiude tutto subito', f.chiudi_x() and aspetta(lambda: not FINESTRE)); ok('il filo delle finestre non si e\' mai fermato', max(FERMO) < .05, f'{max(FERMO) * 1000:.1f} ms')
    g, f = pulito(); COME['crea'] = lambda: (time.sleep(.3), W._CLOSE.update(go=True), COME.update(crea=None), crea('SCN · EDIT', url='u', width=9, height=9))[3]; g.stacca('cmp'); ok('SCN chiuso mentre la finestra nasceva: se ne va anche lei', aspetta(lambda: not nate())); f.events.closing.f.clear(); f.chiudi_x()


if __name__ == '__main__':
    for p in (prova_apre, prova_posto, prova_una, prova_errori, prova_x, prova_scn): p()
    vivi = [t.name for t in threading.enumerate() if not t.daemon and t is not threading.main_thread()]; ok('niente resta appeso', not vivi, vivi)
    print('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(bool(KO))
