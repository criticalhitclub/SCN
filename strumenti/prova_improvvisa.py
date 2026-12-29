"""SCN - PROVA DELLA CHIUSURA IMPROVVISA NEL REGISTRO (5.34) (strumento di sviluppo, non serve per usare il programma).

Il motore vero, acceso e spento in una cartella provvisoria su porte sue. Se la volta prima e' stato ucciso, alla riapertura una riga del
registro lo dice con l'ora dell'ultima riga; mai al primo avvio, dopo una chiusura normale, riaprendo SCN mentre quello di prima si sta
ancora chiudendo, quando la copia appesa l'ha chiusa SCN stesso o quando la finestra non parte e il motore riparte da solo.

  python strumenti/prova_improvvisa.py      esce con 1 se una prova non passa (su Linux o Mac)"""
import sys, os, re, glob, json, time, shutil, signal, subprocess, tempfile, urllib.request
from dove import PROG as ROOT; BASE = tempfile.mkdtemp(prefix='scn_improvvisa_'); TMP = os.path.join(BASE, 'app'); os.makedirs(TMP)
for f in glob.glob(os.path.join(ROOT, '*.*')): os.path.isfile(f) and os.path.basename(f) not in ('log.txt', 'stato.json', 'report.json') and shutil.copy(f, TMP)
for d in ('lingue', 'temi', 'rullini'): os.path.isdir(os.path.join(ROOT, d)) and shutil.copytree(os.path.join(ROOT, d), os.path.join(TMP, d))
P0 = 18865; KO = []; LOG = os.path.join(TMP, 'log.txt'); SEGNO = os.path.join(TMP, '.in_corso'); FRASE = 'la volta scorsa SCN non si e\' chiuso da solo'
# un lavoro in coda che dura 'quanto' secondi dopo la chiusura; niente rete
MOTORE = """import sys, time
sys.path.insert(0, %r); sys.argv = ['server.py', '--hosted']; import core
q = [0]; F = %r; S = open(F, encoding='utf-8').read(); assert S.count('\\nPORT = 8765') == 1
def lavoro(): q[0] = q[0] or time.time(); return time.time() - q[0] < %d
core.extras_pending = lavoro; exec(compile(S.replace('\\nPORT = 8765', '\\nPORT = %d'), F, 'exec'), {'__name__': '__main__', '__file__': F})"""


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def leggi():
    try:
        with open(LOG, encoding='utf-8') as fh: return fh.read()
    except OSError: return ''


def accendi(quanto=0, finestra=False):
    """-> (processo, righe del registro da qui a quando e' pronto)"""
    n = len(leggi()) if os.path.exists(LOG) else 0
    da = str(time.time())
    if finestra:                                               # window.py scrive la sua riga prima che il motore si svegli
        time.sleep(1.1)
        with open(LOG, 'a', encoding='utf-8') as fh: fh.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")}  finestra: finestra pronta in 0.2 s\n')
        time.sleep(1.1)
    p = subprocess.Popen([sys.executable, '-B', '-c', MOTORE % (TMP, os.path.join(TMP, 'server.py'), quanto, P0)], cwd=TMP, env=dict(os.environ, SCN_APERTA=da, https_proxy='http://127.0.0.1:9', http_proxy='http://127.0.0.1:9', no_proxy='127.0.0.1'),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); t = time.time(); TUTTI.append(p)
    while 'avviato sulla porta' not in leggi()[n if len(leggi()) >= n else 0:] and time.time() - t < 60 and p.poll() is None: time.sleep(.1)
    return p, [x for x in leggi()[n if len(leggi()) >= n else 0:].splitlines()]


def chiudi(p, aspetta=True):
    porta = [x for x in range(P0, P0 + 10) if ping(x)][0]
    try: urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{porta}/api/quit', b'{}', {'Content-Type': 'application/json'}), timeout=5).read()
    except OSError: pass                                       # senza niente da finire si spegne prima di rispondere
    if aspetta: p.wait(40)


def ping(p):
    try: return json.loads(urllib.request.urlopen(f'http://127.0.0.1:{p}/api/ping', timeout=1).read())
    except Exception: return None


def uccidi(p): p.kill(); p.wait(); time.sleep(1.2)
def quante(r): return [x[21:] for x in r if FRASE in x]


TUTTI = []
try:
    p, r = accendi(); ok('primo avvio: niente', p.poll() is None and not quante(r), quante(r))
    chiudi(p); p, r = accendi(); ok('dopo una chiusura normale: niente', p.poll() is None and not quante(r), quante(r))
    uccidi(p); ultima = [x[:19] for x in leggi().splitlines() if re.match(r'\d{4}-', x)][-1]
    with open(LOG, 'a', encoding='utf-8') as fh: fh.write('Traceback (most recent call last):\n  riga senza ora\n')
    p, r = accendi(finestra=True); ok('ucciso: una riga, con l\'ora dell\'ultima di prima', quante(r) == [FRASE + ' (chiusura improvvisa, o computer spento): ultima riga del registro ' + ultima], (quante(r), ultima))
    uccidi(p); ultima = [x[:19] for x in leggi().splitlines() if re.match(r'\d{4}-', x)][-1]
    with open(LOG, 'a', encoding='utf-8') as fh: fh.write('x' * 2**20 * 4 + '\n' + ultima + '  fine\n')
    p, r = accendi(); ok('ucciso, e il registro si e\' girato: l\'ora viene da quello vecchio', os.path.exists(os.path.join(TMP, 'log_vecchio.txt')) and [x[-19:] for x in quante(r)] == [ultima], (quante(r), ultima))
    chiudi(p); p, r = accendi(5); ok('poi, chiuso bene: niente', not quante(r), quante(r))
    chiudi(p, False); p2, r = accendi(); ok('riaperto mentre quello di prima finisce un lavoro: niente', p.poll() is not None and p2.poll() is None and any('si sta ancora chiudendo' in x for x in r) and not quante(r), [x[21:] for x in r[:4]])
    chiudi(p2)
    # la finestra che non parte (window.py): il motore si ferma e se ne accende un altro
    p, r = accendi(); cod = f"import sys; sys.path.insert(0, {TMP!r}); sys.dont_write_bytecode = True\nimport window as W\nclass P:\n    pid = {p.pid}\n    def terminate(s):\n        import os; os.kill({p.pid}, 15)\n    def wait(s, t):\n        import time; time.sleep(1)\ngetattr(W, '_ferma_motore', P.terminate)(P())"
    subprocess.run([sys.executable, '-c', cod], cwd=TMP); p.wait(10); p, r = accendi(); ok('la finestra non parte e il motore riparte: niente', p.poll() is None and not quante(r), quante(r)); uccidi(p)
    # la copia appesa l'ha chiusa SCN stesso (solo Windows sa farlo davvero: qui si guarda la funzione)
    n = len(leggi()); cod = "import server; server.run_mark_start(True)"
    r = subprocess.run([sys.executable, '-B', '-c', cod], cwd=TMP, capture_output=True, text=True); ok('la copia appesa l\'ha chiusa SCN: niente', r.returncode == 0 and FRASE not in leggi()[n:], r.stderr[-120:])
    os.path.exists(SEGNO) and os.remove(SEGNO)
finally:
    for p in TUTTI:
        if p.poll() is None: p.kill(); p.wait()

print('TUTTO BENE' if not KO else 'NON VA: ' + '; '.join(KO)); os.chdir(ROOT); shutil.rmtree(BASE, ignore_errors=True); sys.exit(1 if KO else 0)
