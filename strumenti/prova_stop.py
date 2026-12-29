"""SCN - PROVA DEL TASTO STOP (5.33) (strumento di sviluppo, non serve per usare il programma).

Scanner finti: uno di rete (eSCL) fatto qui dentro e, su Mac e Linux, uno scanimage finto. Dimostra che STOP premuto due volte ferma la
passata dicendolo al driver, che uno scanner che non risponde si chiude lo stesso, e che WIA e TWAIN non si interrompono mai a meta'.

  python strumenti/prova_stop.py        esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, queue, time, threading, io, http.server, stat
from dove import PROG as ROOT; TMP = tempfile.mkdtemp(prefix='scn_stop_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
os.environ['NO_PROXY'] = os.environ['no_proxy'] = '127.0.0.1'
import numpy as np, cv2
import core, scanners
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


CAPS = b'''<?xml version="1.0"?><scan:ScannerCapabilities xmlns:scan="http://schemas.hp.com/imaging/escl/2011/05/03" xmlns:pwg="http://www.pwg.org/schemas/2010/12/sm"><pwg:Version>2.6</pwg:Version><pwg:MakeAndModel>Finto</pwg:MakeAndModel>
%s</scan:ScannerCapabilities>'''
IN = lambda t: ('<scan:%s><scan:MinWidth>16</scan:MinWidth><scan:MaxWidth>2550</scan:MaxWidth><scan:MinHeight>16</scan:MinHeight><scan:MaxHeight>3300</scan:MaxHeight><scan:SettingProfiles><scan:SettingProfile><scan:ColorModes><scan:ColorMode>RGB24</scan:ColorMode></scan:ColorModes><scan:DocumentFormats><pwg:DocumentFormat>image/jpeg</pwg:DocumentFormat></scan:DocumentFormats><scan:SupportedResolutions><scan:DiscreteResolutions><scan:DiscreteResolution><scan:XResolution>100</scan:XResolution><scan:YResolution>100</scan:YResolution></scan:DiscreteResolution></scan:DiscreteResolutions></scan:SupportedResolutions></scan:SettingProfile></scan:SettingProfiles></scan:%s>' % (t, t))
JPG = cv2.imencode('.jpg', np.full((400, 300, 3), 180, np.uint8))[1].tobytes()
S = {'modo': 'lento', 'del': 0, 'annullato': False, 'pagine': 0, 'presa': threading.Event()}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _r(self, c, b=b'', t='text/xml', **h):
        self.send_response(c); self.send_header('Content-Type', t); self.send_header('Content-Length', str(len(b))); [self.send_header(k, v) for k, v in h.items()]; self.end_headers()
        try: self.wfile.write(b)
        except OSError: pass
    def do_GET(self):
        if self.path.endswith('ScannerCapabilities'): return self._r(200, CAPS % (('<scan:Platen>' + IN('PlatenInputCaps') + '</scan:Platen><scan:Adf>' + IN('AdfSimplexInputCaps') + '</scan:Adf>').encode()))
        if self.path.endswith('ScannerStatus'): return self._r(200, b'<scan:ScannerStatus xmlns:scan="http://schemas.hp.com/imaging/escl/2011/05/03" xmlns:pwg="http://www.pwg.org/schemas/2010/12/sm"><pwg:State>Processing</pwg:State><scan:AdfState>ScannerAdfLoaded</scan:AdfState></scan:ScannerStatus>')
        if S['modo'] == 'pagine' and S['pagine'] < 2: S['pagine'] += 1; return self._r(200, JPG, 'image/jpeg')
        S['presa'].set(); t0 = time.time()
        if S['modo'] == 'occupato': return self._r(503)                     # "sto ancora scansionando": chi chiede deve smettere da se'
        while time.time() - t0 < 60:                                         # una passata da un minuto
            if S['annullato'] and S['modo'] != 'sordo': return self._r(404)
            time.sleep(.05)
        self._r(200, JPG, 'image/jpeg')
    def do_POST(self): self.rfile.read(int(self.headers.get('Content-Length') or 0)); S['annullato'] = False; self._r(201, Location='/eSCL/ScanJobs/1')
    def do_DELETE(self): S['del'] += 1; S['annullato'] = True; self._r(200)


srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); srv.daemon_threads = True; threading.Thread(target=srv.serve_forever, daemon=True).start(); URL = f'http://127.0.0.1:{srv.server_port}/eSCL'
def lancia(f, presa=None, dopo=.6, aspetta=40):
    """fa partire f, aspetta che lo scanner lavori, preme STOP due volte -> (come e' finita, secondi dallo STOP)"""
    w = core.Worker(queue.Queue()); r = {}
    def g():
        try: r['e'] = f(w)
        except BaseException as e: r['e'] = e
    t = threading.Thread(target=g, daemon=True); t.start()
    (presa or S['presa']).wait(25); time.sleep(dopo); w.cancel.set(); w.hard.set(); w.kill_current(); t0 = time.time(); t.join(aspetta); return r.get('e'), time.time() - t0
def rete(modo):
    S.update(modo=modo, annullato=False, pagine=0); S['del'] = 0; S['presa'].clear(); core.CFG.update(backend='escl', id=URL, name='Finto')


print('SCANNER DI RETE (eSCL)')
P = os.path.join(TMP, 'x.png'); una = lambda w: w._scan_once(100, 0, 0, 0, 0, P, True, 300)
rete('lento'); e, s = lancia(una); ok('STOP due volte: la passata si ferma subito', isinstance(e, core.Cancelled) and s < 4, f'{type(e).__name__} in {s:.1f} s'); ok('lo scanner ha ricevuto il comando di annullare', S['del'] >= 1)
rete('occupato'); e, s = lancia(una); ok('anche mentre lo scanner risponde "sto lavorando"', isinstance(e, core.Cancelled) and s < 5, f'{s:.1f} s')
rete('sordo'); e, s = lancia(una); ok('uno scanner che non ascolta: SCN si libera lo stesso', isinstance(e, core.Cancelled) and 10 < s < 18, f'{s:.1f} s')
rete('pagine'); e, s = lancia(lambda w: w._feeder_pass(100, True, False, 0, os.path.join(TMP, 'al')) if hasattr(w, '_feeder_pass') else None)
ok('alimentatore: si ferma e le due pagine gia\' fatte restano', isinstance(e, tuple) and len(e[1]) == 2 and s < 5, f'{str(e)[:120]} in {s:.1f} s')
ok('nessun file di STOP dimenticato', not os.path.exists(core.LY.path(core.OUT, 'scan_err') + '.stop'))
S['modo'] = 'pagine'; S['pagine'] = 0; S['presa'].clear(); r = una(core.Worker(queue.Queue())); ok('la scansione dopo riparte', getattr(r, 'shape', None) is not None, r.shape)

if os.name != 'nt':
    print('\nSANE (Mac e Linux)')
    import sane
    f = os.path.join(TMP, 'finto_scanimage'); segno = os.path.join(TMP, 'annullata'); via = os.path.join(TMP, 'partita')
    open(f, 'w').write(f'#!{sys.executable}\nimport signal,sys,time\ndef g(*a): open({segno!r},"w").close(); sys.exit(7)\nsignal.signal(signal.SIGINT,g); open({via!r},"w").close(); time.sleep(60)\n'); os.chmod(f, 0o755)
    sane.SYS = True; sane.SYS_EXE = f; sane.available = lambda: True; sane._env = lambda extra=False: dict(os.environ); r = {}
    def g():
        try: r['e'] = sane._run(['-d', 'x'], 60, ferma=True)
        except BaseException as e: r['e'] = e
    vecchia = scanners.FERMA; scanners.FERMA = scanners._Ferma(); t = threading.Thread(target=g, daemon=True); t.start()
    while not os.path.exists(via): time.sleep(.05)
    t0 = time.time(); scanners.FERMA.chiedi(); t.join(10); ok('scanimage riceve Ctrl-C e annulla la passata', isinstance(r.get('e'), scanners.ScanStopped) and os.path.exists(segno) and time.time() - t0 < 3, repr(r.get('e'))); scanners.FERMA = vecchia

print('\nDRIVER DI WINDOWS')
ok('WIA e TWAIN finiscono sempre la passata', not any(core.si_ferma(b) for b in ('wia', 'wia-film', 'twain', 'twain64', 'prova', None, ''))); ok('rete e macOS si fermano', all(core.si_ferma(b) for b in ('escl', 'esclusb', 'wsd', 'ipp', 'ica')))
class Finto:                                                    # il driver di macOS qui non c'e': si controlla che lo STOP gli arrivi
    def iter_pages(self, st, cancel=None): self.c = cancel; return iter(())
import scandrivers_pubblici as sp
p = scanners.PubScanner.__new__(scanners.PubScanner); p.se = sp; p.sc = Finto(); p.bed = (8.5, 11.7); p.src = type('X', (), {'id': 'flatbed'})(); p.what = 'macOS'; vecchia = scanners.FERMA; scanners.FERMA = scanners._Ferma()
try: p.scan(300, 0, 0, 0, 0, P)
except RuntimeError: pass
prima = p.sc.c.cancelled; scanners.FERMA.chiedi(); ok('lo STOP arriva al driver di macOS', prima is False and p.sc.c.cancelled); scanners.FERMA = vecchia

print('\nLA PULIZIA PRIMA DELLA SCANSIONE NON CHIUDE LA FINESTRA (Windows, SCN avviato dai sorgenti in un venv: segnalato da depahk, #12)')
import subprocess
D = 'C:\\SCN\\'; PY = 'C:\\SCN\\.venv\\Scripts\\python.exe'; IO = os.getpid(); BABBO = os.getppid()
ALBERO = [(10, 1, f'"{PY}" "{D}window.py"'), (11, 10, f'"C:\\Python313\\python.exe" "{D}window.py"'),                      # avviatore del venv e finestra vera
          (BABBO, 11, f'"{PY}" "{D}server.py" --hosted'), (IO, BABBO, f'python "{D}server.py" --hosted'),                       # il server: siamo noi
          (20, IO, f'"{PY}" "{D}cutworker.py"'), (21, 20, f'python "{D}cutworker.py"'), (30, IO, f'"{PY}" "{D}twain_bridge.py"'), (31, 30, f'python "{D}twain_bridge.py"'),
          (40, 1, f'"{PY}" "{D}server.py"'), (41, 40, f'python "{D}server.py"'), (50, 1, f'python "{D}twain_bridge.py"'), (60, 1, f'python "{D}scan_proc.py" 300')]    # rimasti da prima
def finto(a, **k):
    if a[0] == 'powershell': return subprocess.CompletedProcess(a, 0, '\n'.join('%d|%d|%s' % x for x in ALBERO if x[0] not in (IO, BABBO)), '')
    return subprocess.CompletedProcess(a, 0, '', '')
core.CUTPOOL.pids.clear(); core.CUTPOOL.pids.add(20); core.ACTIVE_BRIDGES.clear(); core.ACTIVE_BRIDGES.add(30)
vero = subprocess.run; subprocess.run = finto; trovati = {pid for pid, _ in core._crit_procs()}; subprocess.run = vero
ok('la finestra non si tocca', not {10, 11} & trovati, sorted(trovati)); ok('ne\' gli aiutanti e il ponte TWAIN in uso, coi loro figli', not {20, 21, 30, 31} & trovati); ok('quelli rimasti da prima si trovano ancora', {40, 41, 50, 60} <= trovati)
srv.shutdown(); shutil.rmtree(TMP, ignore_errors=True)
print('\n' + ('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + '; '.join(KO))); sys.stdout.flush(); os._exit(bool(KO))
