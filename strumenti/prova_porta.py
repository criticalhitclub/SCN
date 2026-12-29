# -*- coding: utf-8 -*-
"""(5.34) macOS e Linux: una copia appesa di SCN sulla porta si chiude, un altro programma no.
   python3 strumenti/prova_porta.py        (su Windows non prova niente: li' c'e' la strada di sempre)"""
import ast, os, re, socket, subprocess, sys, time, traceback
from dove import PROG as HERE   # (5.34)
if os.name == 'nt': print('Windows: niente da provare qui'); print('TUTTO BENE'); sys.exit(0)
src = open(os.path.join(HERE, 'server.py'), encoding='utf-8').read(); t = ast.parse(src); RIGHE = []
ns = {'os': os, 're': re, 'subprocess': subprocess, 'time': time, 'traceback': traceback, 'log_line': RIGHE.append, 'NOWIN': 0}
for n in t.body:
    if isinstance(n, ast.FunctionDef) and n.name in ('_porta_di_chi', '_chiudi_copia_unix', 'kill_port_owner'): exec(compile(ast.Module([n], []), 'server.py', 'exec'), ns)
NO = []
def ok(nome, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + nome + (f'  [{extra}]' if extra else '')); NO.append(nome) if not bene else None
def porta():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p
ASCOLTA = "import socket,sys,time,signal\ns=socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(('127.0.0.1', int(sys.argv[-1]))); s.listen(1)\n%s\ntime.sleep(60)"
def parte(nome, p, sordo=False):
    d = os.path.join('/tmp', f'scn_prova_porta_{os.getpid()}'); os.makedirs(d, exist_ok=True); f = os.path.join(d, nome)
    open(f, 'w').write(ASCOLTA % ('signal.signal(signal.SIGTERM, signal.SIG_IGN)' if sordo else ''))
    pr = subprocess.Popen([sys.executable, f, str(p)]); t0 = time.time()
    while time.time() - t0 < 5:
        try: socket.create_connection(('127.0.0.1', p), timeout=.3).close(); break
        except OSError: time.sleep(.1)
    return pr
p1, p2, p3 = porta(), porta(), porta()
a = parte('server.py', p1); b = parte('altro_programma.py', p2); c = parte('window.py', p3, sordo=True)
try:
    ns['kill_port_owner'](p1); ok('una copia di SCN sulla porta viene chiusa', a.wait(6) is not None, RIGHE[-1:] )
    ns['kill_port_owner'](p2); time.sleep(.5); ok('un altro programma sulla stessa porta non viene toccato', b.poll() is None, RIGHE[-1:])
    t0 = time.time(); ns['kill_port_owner'](p3)
    try: c.wait(3); morto = True
    except subprocess.TimeoutExpired: morto = False
    ok('una copia che non ascolta la richiesta gentile viene chiusa di forza dopo 5 secondi', morto and time.time() - t0 >= 4.5, round(time.time() - t0, 1))
    ok('nessun errore nel registro', not any('Traceback' in r for r in RIGHE), [r[:80] for r in RIGHE])
    ns['kill_port_owner'](porta()); ok('porta libera: non succede niente', not any('Traceback' in r for r in RIGHE))
finally:
    for x in (a, b, c):
        try: x.kill()
        except Exception: pass
print('TUTTO BENE' if not NO else f'{len(NO)} PROVE NON PASSATE: ' + '; '.join(NO)); sys.exit(1 if NO else 0)
