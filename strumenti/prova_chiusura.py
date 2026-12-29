"""SCN - prova della chiusura (5.33): la X non deve mai bloccare la finestra, qualunque cosa faccia il motore.
Gira window.py con una finestra finta (stesso contratto di pywebview: 'closing' chiamato nel filo della finestra) e il motore vero.
Uso: python3 prova_chiusura.py [normale|spento|bloccato|avvio|modifiche|annulla|riapri|resta]   (in una copia di SCN: apre l'archivio di quella copia)
riapri = si riapre SCN mentre il motore di prima finisce un lavoro lungo: deve restare un motore solo, con la finestra attaccata a quello.
resta = quello di prima non se ne va: nessun secondo motore, e la finestra lo dice. La schermata di avvio e' quella vera (splash.html, con node)"""
import os, sys, time, types, signal, threading, subprocess, json, shutil, urllib.request
from dove import PROG as QUI; sys.path.insert(0, QUI)
CASI = ('normale', 'spento', 'bloccato', 'avvio', 'modifiche', 'annulla', 'riapri', 'resta')


def giro(caso):
    import window as W
    log = []; W._log = lambda m: log.append(str(m)); W._shortcuts = lambda: None
    r = {'x': [], 'aperta': True}; fine = threading.Event(); motore = {}
    class Ev(list):
        def __iadd__(s, f): s.append(f); return s
    class Fin:
        events = types.SimpleNamespace(closing=Ev())
        def x(s):                                     # la X: si misura quanto resta fermo il filo della finestra
            t = time.time(); via = all(f() is not False for f in s.events.closing); r['x'].append(time.time() - t)
            if via: r['aperta'] = False; fine.set()
            return via
        def destroy(s): threading.Thread(target=s.x).start()
        def evaluate_js(s, c):
            if 'labAskClose' in c: r['chiesto'] = True; api({'action': 'dirty', 'name': 'CS_0001', 'dirty': True, 'asking': True})
    def api(d): return json.loads(urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{W._porta()}/api/cutlab', json.dumps(d).encode(), {'Content-Type': 'application/json'}), timeout=5).read() or b'{}')
    f = Fin()
    avvia = W._start_engine
    def _st(hosted): motore['p'] = avvia(hosted); return motore['p']
    W._start_engine = _st
    def start(**k):
        if caso != 'avvio':
            t = time.time()
            while not W._porta() and time.time() - t < 60: time.sleep(.1)
            time.sleep(4)
        p = motore['p']
        if caso == 'spento': p.kill(); p.wait()
        if caso == 'bloccato': os.kill(p.pid, signal.SIGSTOP)
        if caso in ('modifiche', 'annulla'): api({'action': 'dirty', 'name': 'CS_0001', 'dirty': True})
        r['t0'] = time.time(); f.x()
        if caso == 'bloccato' and not fine.wait(1.2): f.x()             # chi usa SCN preme di nuovo
        if caso in ('modifiche', 'annulla'):
            time.sleep(1.5); r['resta'] = r['aperta']
            if caso == 'annulla':
                api({'action': 'dirty', 'name': 'CS_0001', 'dirty': True, 'asking': False}); time.sleep(1); r['ancora'] = r['aperta']; api({'action': 'dirty', 'name': None, 'dirty': False}); f.x()
            else: api({'action': 'dirty', 'name': None, 'dirty': False, 'win': True})
        fine.wait(20); r['chiusa'] = time.time() - r['t0']
        if caso == 'bloccato': threading.Timer(3, lambda: os.kill(p.pid, signal.SIGCONT)).start()
    sys.modules['webview'] = types.SimpleNamespace(create_window=lambda *a, **k: f, start=start)
    W.main(); tot = time.time() - r['t0']; p = motore['p']
    ok = not r['aperta'] and max(r['x']) < .1 and p.poll() is not None and not os.path.exists(W._porta_f())
    lim = {'normale': 1, 'spento': .2, 'avvio': .2, 'bloccato': 2.5}.get(caso)
    if lim: ok = ok and r['chiusa'] < lim
    if caso == 'modifiche': ok = ok and r.get('chiesto') and r['resta']
    if caso == 'annulla': ok = ok and r.get('chiesto') and r['resta'] and r['ancora']
    print(f"{'OK ' if ok else 'NO '} {caso:10s} finestra bloccata al massimo {max(r['x']) * 1000:.0f} ms · chiusa dopo {r['chiusa']:.2f} s · SCN spento dopo {tot:.1f} s"); return ok



# ---------------------------------------------------------------- riaprire SCN mentre quello di prima si sta ancora chiudendo
P0 = 18765                               # porte solo di questa prova: un altro SCN acceso sul computer non c'entra
MOTORE = """import sys, time
sys.path.insert(0, %r); sys.argv = ['server.py', '--hosted']; import core
q = [0]; F = %r; S = open(F, encoding='utf-8').read(); assert S.count('\\nPORT = 8765') == 1
def lavoro():                        # una foto che non finisce: chiudi() la aspetta per %d secondi
    q[0] = q[0] or time.time(); return time.time() - q[0] < %d
core.extras_pending = lavoro; exec(compile(S.replace('\\nPORT = 8765', '\\nPORT = %d'), F, 'exec'), {'__name__': '__main__', '__file__': F})"""
def motore(quanto): return MOTORE % (QUI, os.path.join(QUI, 'server.py'), quanto, quanto, P0)
SCHERMATA = """const fs=require('fs'); let h=fs.readFileSync(process.argv[1],'utf8'); h=h.slice(h.indexOf('<script>')+8,h.indexOf('</script>'));
const els={}, el=i=>els[i]=els[i]||{style:{},firstChild:{},set textContent(v){}}; globalThis.window=globalThis; globalThis.document={documentElement:{},getElementById:el,querySelector:el};
globalThis.location={search:process.argv[2],replace(u){ console.log(u); process.exit(0) }}; eval(h); setTimeout(()=>process.exit(1),60000);"""


def ping(p):
    try: return json.loads(urllib.request.urlopen(f'http://127.0.0.1:{p}/api/ping', timeout=1).read())
    except Exception: return None


def finestra(cod_motore, limite=''):
    """window.py intero in un filo a parte (altro processo), con la finestra finta: la X arriva quando si scrive nel suo stdin"""
    cod = f"""import sys, os, types, threading; sys.path.insert(0, {QUI!r}); sys.dont_write_bytecode = True
import window as W, subprocess
W._shortcuts = lambda: None; W._log = lambda m: print('LOG', m, flush=True); fine = threading.Event()
class Ev(list):
    def __iadd__(s, f): s.append(f); return s
class F:
    events = types.SimpleNamespace(closing=Ev())
    def x(s):
        if all(f() is not False for f in s.events.closing): fine.set()
    def destroy(s): threading.Thread(target=s.x).start()
    def evaluate_js(s, c): print('JS', c, flush=True)
f = F(); W.PORT = {P0}
def avvia(hosted):
    try: os.remove(W._porta_f())
    except OSError: pass
    p = subprocess.Popen([sys.executable, '-c', {cod_motore!r}], cwd=W.HERE, env=dict(os.environ, SCN_PORTA_F=W._porta_f(), SCN_ATTESA_CHIUSURA={limite!r})); print('PID', p.pid, flush=True); return p
W._start_engine = avvia
def start(**k):
    threading.Thread(target=lambda: (sys.stdin.readline(), f.x()), daemon=True).start(); fine.wait()
sys.modules['webview'] = types.SimpleNamespace(create_window=lambda *a, **k: f, start=start); W.main(); print('FINITA', flush=True)"""
    p = subprocess.Popen([sys.executable, '-c', cod], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); p.righe = []
    threading.Thread(target=lambda: [p.righe.append(r.strip()) for r in p.stdout], daemon=True).start(); return p


def dice(p, cosa, t=40):
    t0 = time.time()
    while time.time() - t0 < t:
        r = next((r for r in p.righe if cosa in r), None)
        if r: return r
        time.sleep(.05)
    return ''


def vivo(pid):
    try:
        with open(f'/proc/{pid}/stat') as fh: return fh.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except OSError: return False


def riapri(caso):
    import server
    porte = range(P0, P0 + 10); quanto = 12 if caso == 'riapri' else 25; ko = []
    nostri = lambda: [p for p in porte if (ping(p) or {}).get('code') == server.CODE]
    if nostri(): print('NO  c\'e\' gia\' un motore di questa copia aperto'); return False
    A = finestra(motore(quanto)); a = int(dice(A, 'PID').split()[1]); B = None; pids = [a]
    try:
        t0 = time.time()
        while not nostri() and time.time() - t0 < 60: time.sleep(.1)
        pa = nostri()[0]; time.sleep(3); A.stdin.write('x\n'); A.stdin.flush(); time.sleep(1.5)
        if not (ping(pa) or {}).get('closing'): ko.append('il ping non dice che si sta chiudendo')
        t1 = time.time(); B = finestra(motore(0), '4' if caso == 'resta' else ''); b = int(dice(B, 'PID').split()[1]); pids.append(b); node = shutil.which('node')
        sch = subprocess.Popen([node, '-e', SCHERMATA, os.path.join(QUI, 'splash.html'), f'?ports={porte[0]}-{porte[-1]}&v={server.VERSION}'], stdout=subprocess.PIPE, text=True) if node else None
        if caso == 'resta':
            if 'still closing' not in dice(B, 'JS', 20): ko.append('la finestra non dice niente')
            if vivo(b): ko.append('il secondo motore e\' acceso')
            if not vivo(a): ko.append('quello di prima e\' stato fermato a meta\'')
            if nostri() != [pa]: ko.append(f'motori: {nostri()}')
            if sch: sch.kill(); sch.wait()
            B.stdin.write('x\n'); B.stdin.flush(); testo = 'messaggio nella finestra, nessun secondo motore'
        else:
            insieme = 0
            while time.time() - t1 < 60 and not (vivo(a) is False and nostri()): insieme = max(insieme, len(nostri())); time.sleep(.1)
            if insieme > 1: ko.append(f'{insieme} motori insieme')
            dove = sch.communicate(timeout=70)[0].strip() if sch else f'http://127.0.0.1:{nostri()[0]}/'
            pb = int(dove.rsplit(':', 1)[1].strip('/')) if dove else 0; time.sleep(2)
            if not pb or (ping(pb) or {}).get('closing') is not False: ko.append(f'la finestra e\' su un motore spento ({dove or "nessuno"})')
            if nostri() != [pb] or not vivo(b) or vivo(a): ko.append(f'motori vivi: {nostri()}')
            if 'FINITA' not in ' '.join(A.righe): ko.append('la prima finestra non ha finito')
            testo = f'prima ancora al lavoro per {quanto} s · finestra attaccata a {dove} dopo {time.time() - t1 - 2:.1f} s{"" if node else " (senza node: schermata non provata)"}'
            B.stdin.write('x\n'); B.stdin.flush()
        t = time.time(); A.wait(40); B.wait(30)
        if vivo(a) or vivo(b) or nostri(): ko.append('alla fine resta un motore acceso')
    finally:
        for p in (A, B):
            if p and p.poll() is None: p.kill()
        for p in pids:
            if vivo(p): os.kill(p, 9)
    print(f"{'NO ' if ko else 'OK '} {caso:10s} " + ('; '.join(ko) if ko else testo)); return not ko


if __name__ == '__main__':
    if len(sys.argv) > 1: sys.exit(0 if (riapri if sys.argv[1] in ('riapri', 'resta') else giro)(sys.argv[1]) else 1)
    sys.exit(max(subprocess.run([sys.executable, __file__, c]).returncode for c in CASI))
