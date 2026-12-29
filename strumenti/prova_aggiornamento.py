"""Prove dell'aggiornamento (aggiorna.py), senza pubblicare niente e senza toccare SCN.

    python strumenti/prova_aggiornamento.py            automatiche (qualche minuto): SCN finti e piccoli in una cartella temporanea, una
                                                       Release finta su 127.0.0.1, zip cattivi, versioni che non partono, corrente che manca
                                                       a ogni passo, disco pieno. Il codice provato e' quello vero di aggiorna.py
    ... --vero [--rotta | --impronta]                  sul programma INSTALLATO (Windows, Linux, Mac), da avviare col suo Python e a SCN chiuso:
                                                       fa lo zip di una versione finta, uguale a quella che c'e' ma col numero piu' alto, e
                                                       apre SCN dicendogli di chiedere li'. --rotta: la versione finta non parte, deve tornare
                                                       quella di prima. --impronta: SHA-256 sbagliato, non deve installare.
                                                       Windows: programma\\python\\python.exe programma\\strumenti\\prova_aggiornamento.py --vero
L'indirizzo finto lo mette solo questo file, da codice (aggiorna._PROVA): in SCN non c'e' nessuna impostazione che lo cambi."""
import os, re, sys, json, time, random, shutil, socket, hashlib, tarfile, tempfile, threading, subprocess, zipfile, http.server, urllib.request

from dove import PROG   # (5.34)
sys.path.insert(0, PROG)
import aggiorna

VERI = ('aggiorna.py', 'verifica.py')
OK, NO = [], []


def dice(cosa, va, extra=''):
    (OK if va else NO).append(cosa); print(('  ok   ' if va else '  NO   ') + cosa + (f'  [{extra}]' if extra else ''), flush=True)


# ================================================================== un SCN finto e piccolo, col vero aggiorna.py
SERVER = '''import os, sys, json, time, threading, http.server
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
VERSION = '@V@'
import aggiorna
aggiorna._PROVA = '@URL@'
if os.path.exists(os.path.join(os.path.dirname(HERE), 'SCN.exe')): aggiorna.posto = lambda *a: {'tipo': 'win64', 'radice': os.path.dirname(HERE), 'lavoro': os.path.join(os.path.dirname(HERE), '.aggiorna')}
if __name__ == '__main__' and aggiorna.in_corso(): sys.exit(0)
@IMPORT@
import core
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _j(self, d):
        b = json.dumps(d).encode(); self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self._j({'app': 'SCN', 'version': VERSION, 'esito': ESITO})
    def do_POST(self):
        self._j({'ok': 1})
        if self.path == '/quit': threading.Thread(target=spegni, args=(False,), daemon=True).start()
ESITO = {}
def log(*a):
    with open(os.path.join(HERE, 'log.txt'), 'a') as fh: print(time.strftime('%H:%M:%S'), os.getpid(), VERSION, *a, file=fh)
def spegni(riapri):
    if aggiorna.pronto(): aggiorna.lancia(riapri, [os.getpid()], log)
    os._exit(0)
def aggiornamento():
    try:
        r = aggiorna.ultima(); a = aggiorna.scegli(r, aggiorna.posto()['tipo']); v = r['tag_name'].lstrip('v')
        if aggiorna.vtuple(v) <= aggiorna.vtuple(VERSION) or ESITO: return
        aggiorna.prepara(r, a, v, VERSION, log=log)
        if '@RIAPRI@' == 'si': spegni(True)
        open(os.path.join(HERE, 'log_pronto'), 'w').close()
    except Exception as e: log('errore', type(e).__name__, e)
if __name__ == '__main__':
    @AVVIO@
    with open(os.path.join(os.path.dirname(HERE), 'porta.txt')) as fh: porta = int(fh.read())
    for _ in range(100):
        try: srv = http.server.ThreadingHTTPServer(('127.0.0.1', porta), Handler); break
        except OSError: time.sleep(0.1)
    ESITO.update(aggiorna.esito()); log('acceso', ESITO)
    threading.Thread(target=aggiornamento, daemon=True).start()
    srv.serve_forever()
'''
AVVIO = '#!/bin/sh\ncd "$(dirname "$0")/programma" || exit 1\n@PEZZO@exec "@PY@" server.py "$@"\n'
SENZA_PY = '''if [ ! -e python/pythonw.exe ] && [ -e ../.aggiorna/scambio.json ]; then exec "@PY@" -I -B ../.aggiorna/esegui.py --annulla "the update was interrupted"; fi
[ -e python/pythonw.exe ] || exit 9
'''


def file_scn(v, url, tipo='linux', guasto='', riapri='si', attesa=8):
    """{percorso: (contenuto, permessi)} di una versione finta"""
    r = random.Random(v); f = {}
    s = SERVER.replace('@V@', v).replace('@URL@', url).replace('@RIAPRI@', riapri)
    s = s.replace('@IMPORT@', 'import manca_questo' if guasto == 'import' else '').replace('@AVVIO@', {'avvio': 'sys.exit(3)', 'muta': 'time.sleep(3600)'}.get(guasto, 'pass'))
    f['programma/server.py'] = s.encode()
    for n in VERI:
        with open(os.path.join(PROG, n), encoding='utf-8') as fh: t = fh.read()
        if n == 'aggiorna.py': t = re.sub(r'^ATTESA_VITA = \d+', f'ATTESA_VITA = {attesa}', t, flags=re.M) + f'# {v}\n'
        f['programma/' + n] = t.encode()
    f['programma/window.py'] = b'def main(): pass\n'; f['programma/core.py'] = f'V = "{v}"\n'.encode(); f['programma/ui.html'] = f'<b>{v}</b>'.encode()
    f['programma/modelli/verso.npz'] = b'verso ' + v.encode(); f['programma/uguale.bin'] = b'sempre lo stesso' * 1000
    f['programma/report.json'] = b'{"postino": "nuovo %s"}' % v.encode()
    for i in range(6): f[f'programma/temi/t{i}.css'] = f'{i} {v if i % 2 else ""} {r.random() if i % 2 else 0}'.encode()
    f[f'programma/lingue/solo_{v}.json'] = v.encode()
    pezzo = ''
    if tipo == 'win64':
        w = f'#!/bin/sh\n# {v}\nexec "{sys.executable}" "$@"\n'.encode()
        f['programma/python/python.exe'] = f['programma/python/pythonw.exe'] = w
        f['programma/python/Lib/os.py'] = v.encode(); f['programma/python/Lib/site-packages/numpy-1.dist-info/RECORD'] = b'numpy/x.py,,\n'; f['programma/python/Lib/site-packages/numpy/x.py'] = v.encode()
        pezzo = SENZA_PY
    f['SCN.exe' if tipo == 'win64' else 'SCN.sh'] = AVVIO.replace('@PEZZO@', pezzo).replace('@PY@', sys.executable).encode(); f['LEGGIMI - README.txt'] = v.encode()
    return {k: (b, 0o755 if k.endswith(('.sh', '.exe')) else 0o644) for k, b in f.items()}


DI_CHI_USA = {'SCANS/cut/CS_0001.png': b'una foto', 'SCANS/.scn/state.json': b'{"impostazioni": 1}', 'programma/report.json': b'{"postino": "mio"}', 'cartella_archivio.txt': b'/altrove',
              'programma/modelli/gguf/grande.gguf': b'modello' * 999, 'programma/condivisione.json': b'{"chiavi": 1}', 'programma/modelli/verso_correzioni.jsonl': b'{}', 'cartella_modelli.txt': b'x'}


def scrivi(radice, f):
    for k, v in f.items():
        b, m = v if isinstance(v, tuple) else (v, 0o644); p = os.path.join(radice, *k.split('/')); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as fh: fh.write(b)
        os.chmod(p, m)


def fai_zip(zp, f, prima='SCN/', extra=()):
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
        for k, (b, m) in f.items():
            i = zipfile.ZipInfo(prima + k, (2026, 12, 20, 10, 0, 0)); i.external_attr = (0o100000 | m) << 16; z.writestr(i, b)
        for i, b in extra: z.writestr(i, b)


def foto(radice):
    """tutto quello che c'e' (senza la cartella di lavoro e i registri): {percorso: impronta}"""
    out = {}
    for d, dd, ff in os.walk(radice):
        dd[:] = [x for x in dd if x not in ('.aggiorna', '__pycache__')]
        for n in ff:
            p = os.path.join(d, n); k = os.path.relpath(p, radice)
            if n in ('log.txt', 'porta.txt', 'log_pronto'): continue
            with open(p, 'rb') as fh: out[k.replace(os.sep, '/')] = hashlib.sha256(fh.read()).hexdigest()[:16]
    return out


class GitHub:
    """la Release finta. cambia(asset) la rovina"""
    def __init__(self):
        fuori = self; self.zip = self.v = None; self.cambia = lambda a: a; self.rel = {}; self.corpo = None; self.scarichi = 0

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                if self.path == '/release':
                    with open(fuori.zip, 'rb') as fh: b = fh.read()
                    n = f'SCN_{fuori.v}_{fuori.tipo}.zip'
                    a = fuori.cambia({'name': n, 'size': len(b), 'digest': 'sha256:' + hashlib.sha256(b).hexdigest(), 'browser_download_url': f'{fuori.url}/zip/{n}'})
                    b = json.dumps(dict({'tag_name': 'v' + fuori.v, 'draft': False, 'prerelease': False, 'assets': [{'name': 'altro.txt'}, a]}, **fuori.rel)).encode()
                elif self.path == '/rinvio':
                    self.send_response(302); self.send_header('Location', 'http://example.invalid/x.zip'); self.end_headers(); return
                else:
                    fuori.scarichi += 1
                    with open(fuori.zip, 'rb') as fh: b = fh.read()
                    if fuori.corpo: b = fuori.corpo(b)
                self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers()
                try: self.wfile.write(b)
                except OSError: pass
        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); self.srv.daemon_threads = True; self.url = f'http://127.0.0.1:{self.srv.server_port}'
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def offri(self, zp, v, tipo='linux'):
        self.zip, self.v, self.tipo = zp, v, tipo; self.cambia = lambda a: a; self.rel = {}; self.corpo = None


def porta_libera():
    with socket.socket() as s: s.bind(('127.0.0.1', 0)); return s.getsockname()[1]


def chiedi(porta, via='/api/ping', post=False):
    try:
        with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{porta}{via}', data=b'{}' if post else None), timeout=2) as r: return json.loads(r.read())
    except (OSError, ValueError, http.client.HTTPException): return None


def aspetta(f, quanto=60):
    t0 = time.time()
    while time.time() - t0 < quanto:
        r = f()
        if r: return r
        time.sleep(0.15)
    return None


class Finto:
    """una copia installata del SCN finto, versione 5.32, coi file di chi la usa"""
    def __init__(self, tmp, gh, tipo='linux', **kw):
        self.r = tempfile.mkdtemp(prefix='scn_', dir=tmp); self.porta = porta_libera(); self.tipo = tipo; self.gh = gh
        self.serie = file_scn('5.32', gh.url, tipo, **kw); scrivi(self.r, self.serie); scrivi(self.r, DI_CHI_USA)
        with open(os.path.join(self.r, 'porta.txt'), 'w') as fh: fh.write(str(self.porta))
        self.prima = foto(self.r)

    def apri(self): subprocess.Popen(['/bin/sh', os.path.join(self.r, 'SCN.sh' if self.tipo == 'linux' else 'SCN.exe')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    def chi(self): return (chiedi(self.porta) or {}).get('version')
    def log(self):
        out = ''
        for f in ('programma/log.txt', '.aggiorna/aggiorna.log'):
            try:
                with open(os.path.join(self.r, *f.split('/'))) as fh: out += fh.read()
            except OSError: pass
        return out

    def chiudi(self):
        chiedi(self.porta, '/quit', True); aspetta(lambda: not chiedi(self.porta), 10)

    def miei(self): return all(self.prima[k] == v for k, v in foto(self.r).items() if k in DI_CHI_USA) and all(os.path.exists(os.path.join(self.r, *k.split('/'))) for k in DI_CHI_USA)

    def come(self, nuovi):
        """i file del programma sono quelli della versione data, e basta (piu' quelli di chi usa SCN e quelli tolti nella nuova)?"""
        f = foto(self.r)
        for k, (b, _m) in nuovi.items():
            if k in DI_CHI_USA or k == 'programma/modelli/verso.npz': continue
            if f.get(k) != hashlib.sha256(b).hexdigest()[:16]: return k
        return ''


def nuova(tmp, gh, v='5.33', tipo='linux', extra=(), togli=(), **kw):
    f = file_scn(v, gh.url, tipo, **kw)
    for k in togli: f.pop(k)
    zp = os.path.join(tmp, f'n_{time.time_ns()}.zip'); fai_zip(zp, f, extra=extra); gh.offri(zp, v, tipo); return f


# ================================================================== le prove
def buone(tmp, gh):
    print('\n1. aggiornamento buono, da capo a fondo (scarica, prova, chiude, scambia, riapre, conferma)')
    for tipo in ('linux', 'win64'):
        f = nuova(tmp, gh, tipo=tipo); s = Finto(tmp, gh, tipo)
        if tipo == 'win64':                                # una libreria aggiunta da chi usa SCN (pytwain) deve seguire il Python nuovo
            sp = 'programma/python/Lib/site-packages/'; scrivi(s.r, {sp + 'pytwain-2.3.0.dist-info/RECORD': b'twain/__init__.py,,\npytwain-2.3.0.dist-info/RECORD,,\n', sp + 'twain/__init__.py': b'twain'})
        s.apri(); v = aspetta(lambda: s.chi() == '5.33', 60)
        dice(f'{tipo}: si riapre con la versione nuova', bool(v), '' if v else s.log()[-600:])
        dice(f'{tipo}: lo dice', (chiedi(s.porta) or {}).get('esito') == {'versione': '5.33', 'da': '5.32', 'ok': True})
        dice(f'{tipo}: file del programma tutti nuovi', not s.come(f), s.come(f)); dice(f'{tipo}: file di chi usa SCN mai toccati', s.miei())
        dice(f'{tipo}: verso imparato dalle correzioni tenuto', foto(s.r)['programma/modelli/verso.npz'] == s.prima['programma/modelli/verso.npz'])
        dice(f'{tipo}: file di lavoro tolti', bool(aspetta(lambda: not os.path.exists(os.path.join(s.r, '.aggiorna')), 30)))
        if tipo == 'win64': dice('win64: la libreria aggiunta (pytwain) c\'e\' ancora', os.path.exists(os.path.join(s.r, 'programma/python/Lib/site-packages/twain/__init__.py')))
        s.chiudi()


def cattive(tmp, gh):
    print('\n2. Release sbagliate o cattive: niente deve cambiare')
    link = zipfile.ZipInfo('SCN/programma/ponte'); link.external_attr = 0o120777 << 16
    casi = [('senza digest', {}, lambda a: dict(a, digest=None)), ('digest sbagliato', {}, lambda a: dict(a, digest='sha256:' + '0' * 64)), ('digest non SHA-256', {}, lambda a: dict(a, digest='md5:' + '0' * 32)),
            ('misura sbagliata', {}, lambda a: dict(a, size=a['size'] - 1)), ('senza misura', {}, lambda a: dict(a, size=0)),
            ('indirizzo http di un altro', {}, lambda a: dict(a, browser_download_url='http://example.invalid/SCN_5.33_linux.zip')),
            ('indirizzo https di un altro', {}, lambda a: dict(a, browser_download_url='https://example.invalid/SCN_5.33_linux.zip')),
            ('altro progetto su GitHub', {}, lambda a: dict(a, browser_download_url='https://github.com@example.invalid/x/SCN_5.33_linux.zip')),
            ('rinvio verso un altro sito', {}, lambda a: dict(a, browser_download_url=gh.url + '/rinvio')),
            ('zip che esce con ..', {'extra': [('SCN/../../fuori.txt', b'x')]}, None), ('zip con percorso assoluto', {'extra': [('/tmp/fuori_scn.txt', b'x')]}, None),
            ('zip con C:', {'extra': [('SCN/C:/fuori.txt', b'x')]}, None), ('zip con barra rovescia', {'extra': [('SCN/programma/..\\..\\fuori.txt', b'x')]}, None),
            ('zip con un collegamento', {'extra': [(link, b'/etc/passwd')]}, None), ('zip con un nome doppio (maiuscole)', {'extra': [('SCN/programma/SERVER.py', b'x')]}, None),
            ('zip che scrive nell\'archivio', {'extra': [('SCN/SCANS/cut/CS_0001.png', b'x')]}, None), ('zip con un nome riservato', {'extra': [('SCN/programma/con.txt', b'x')]}, None),
            ('zip senza core.py', {'togli': ['programma/core.py']}, None), ('versione che non si carica', {'guasto': 'import'}, None)]
    s = Finto(tmp, gh); g = os.path.join(s.r, 'programma'); vecchio = aggiorna.HERE, aggiorna._PROVA
    aggiorna.HERE, aggiorna._PROVA = g, gh.url; p = aggiorna.posto(g)
    os.makedirs(os.path.join(s.r, 'strumenti')); dice('i sorgenti scaricati come zip (strumenti accanto a programma, senza .git) non si aggiornano da soli', aggiorna.posto(g) is None)      # (5.34)
    os.rmdir(os.path.join(s.r, 'strumenti')); dice('un pacchetto vero si\'', bool(p) and aggiorna.posto(g) == p)
    try:
        for nome, kw, cambia in casi + [('piu\' byte del dichiarato', {}, 'lungo'), ('scaricamento a meta\'', {}, 'corto'), ('prerelease', {}, 'pre'), ('versione piu\' vecchia', {}, 'vecchia'), ('il numero non e\' quello dichiarato', {}, 'altra')]:
            nuova(tmp, gh, **kw)
            if callable(cambia): gh.cambia = cambia
            if cambia == 'lungo': gh.corpo = lambda b: b + b'x' * 9999999
            if cambia == 'corto': gh.corpo = lambda b: b[:len(b) // 2]
            if cambia == 'pre': gh.rel = {'prerelease': True}
            if cambia == 'vecchia': nuova(tmp, gh, v='5.31')
            if cambia == 'altra': gh.rel = {'tag_name': 'v5.40'}
            try:
                r = aggiorna.ultima(); a = aggiorna.scegli(r, 'linux'); aggiorna.prepara(r, a, r['tag_name'][1:], '5.32', p, log=lambda *a: None); e = ''
            except Exception as x: e = f'{type(x).__name__}: {x}'
            dice(nome, bool(e) and foto(s.r) == s.prima and not os.path.exists(p['lavoro']) and not os.path.exists('/tmp/fuori_scn.txt') and not os.path.exists(os.path.join(tmp, 'fuori.txt')), e[:110])
    finally: aggiorna.HERE, aggiorna._PROVA = vecchio
    vera = aggiorna._url_ok
    dice('indirizzi: solo https e solo GitHub', vera(aggiorna.API) and vera('https://github.com/criticalhitclub/SCN/releases/download/v1/x.zip') and not any(map(vera, (
        'http://github.com/x', 'https://github.com.example.invalid/x', 'https://github.com:8443/x', 'https://u@github.com/x', 'file:///etc/passwd', 'http://127.0.0.1:1/x', ''))))


def rotte(tmp, gh):
    print('\n3. versioni nuove che passano i controlli ma poi non partono: deve tornare quella di prima, da sola')
    for guasto, riapri in (('avvio', 'si'), ('muta', 'si'), ('avvio', 'no'), ('muta', 'no')):
        nuova(tmp, gh, guasto=guasto); s = Finto(tmp, gh, riapri=riapri); s.apri(); t0 = time.time()
        if riapri == 'no':
            aspetta(lambda: os.path.exists(os.path.join(s.r, 'programma', 'log_pronto'))); s.chiudi()
            aspetta(lambda: aggiorna._json(os.path.join(s.r, '.aggiorna', 'scambio.json')).get('fase') == 'prova', 30); time.sleep(1); s.apri()     # chiuso, installato; poi chi usa SCN lo riapre
        e = aspetta(lambda: (chiedi(s.porta) or {}).get('esito') or None, 60)
        n = 'si chiude subito' if guasto == 'avvio' else 'resta muta'; q = 'riavvio subito' if riapri == 'si' else 'installata alla chiusura'
        dice(f'{n}, {q}: torna la 5.32 e lo dice', s.chi() == '5.32' and bool(e) and not e.get('ok'), f'{(e or {}).get("errore")} · {time.time() - t0:.0f} s' if e else s.log()[-800:])
        dice(f'{n}, {q}: tutto identico a prima', foto(s.r) == s.prima, str(set(foto(s.r).items()) ^ set(s.prima.items()))[:200] if foto(s.r) != s.prima else '')
        s.chiudi()


# ---- la corrente che manca: il processo muore (o il disco dice di no) proprio prima della n-esima operazione sui file
COLPO = '''
import os, sys, json, shutil, errno
sys.path.insert(0, os.path.dirname(@ESEGUI@)); import importlib.util
sp = importlib.util.spec_from_file_location('esegui', @ESEGUI@); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
n = [@N@]; modo = '@MODO@'
def colpo(f):
    def g(*a, **k):
        n[0] -= 1
        if n[0] == 0:
            if modo == 'muore': os._exit(77)
            raise OSError(errno.ENOSPC, 'No space left on device')
        return f(*a, **k)
    return g
for x in ('replace', 'rename', 'link', 'remove', 'makedirs', 'mkdir', 'rmdir', 'fsync', 'unlink'): setattr(os, x, colpo(getattr(os, x)))
m.time.sleep = lambda s: None
lav = @LAV@
@FA@
print(n[0])
'''


def colpisci(s, n, fa, modo='muore'):
    lav = os.path.join(s.r, '.aggiorna'); c = COLPO
    for a, b in (('@ESEGUI@', repr(os.path.join(lav, 'esegui.py'))), ('@N@', str(n)), ('@MODO@', modo), ('@LAV@', repr(lav)), ('@FA@', fa)): c = c.replace(a, b)
    return subprocess.run([sys.executable, '-B', '-c', c], capture_output=True, text=True, timeout=120)


SCAMBIA = "m.scambia(json.load(open(os.path.join(lav, 'pronto.json'))), lav)"
INDIETRO = "m.indietro(lav, 'interrotto')"


def pronto(tmp, gh, tipo):
    """una copia con la 5.33 gia' scaricata e provata, ferma prima dello scambio; e i file della 5.33"""
    f = nuova(tmp, gh, tipo=tipo); s = Finto(tmp, gh, tipo, riapri='no'); g = os.path.join(s.r, 'programma')
    vecchio = aggiorna.HERE, aggiorna._PROVA; aggiorna.HERE, aggiorna._PROVA = g, gh.url
    try:
        r = aggiorna.ultima(); aggiorna.prepara(r, aggiorna.scegli(r, tipo), '5.33', '5.32', {'tipo': tipo, 'radice': s.r, 'lavoro': os.path.join(s.r, '.aggiorna')}, log=lambda *a: None)
        shutil.copyfile(os.path.join(g, 'aggiorna.py'), os.path.join(s.r, '.aggiorna', 'esegui.py'))
    finally: aggiorna.HERE, aggiorna._PROVA = vecchio
    return s, f


def corrente(tmp, gh):
    print('\n4. corrente che manca (il processo muore) prima di OGNI operazione sul disco, poi SCN si riapre')
    for tipo in ('linux', 'win64'):
        s0, f = pronto(tmp, gh, tipo); passi = tornate = avanti = avvii = 0; male = []
        for n in range(1, 2000):
            s = Finto.__new__(Finto); s.__dict__.update(s0.__dict__); shutil.rmtree(s.r, ignore_errors=True) if s.r != s0.r else None; s.r = os.path.join(tmp, f'colpo{time.time_ns()}'); shutil.copytree(s0.r, s.r, symlinks=True)
            pj = os.path.join(s.r, '.aggiorna', 'pronto.json'); o = aggiorna._json(pj); o.update(radice=s.r, nuovo=os.path.join(s.r, '.aggiorna', 'nuovo')); json.dump(o, open(pj, 'w'))
            r = colpisci(s, n, SCAMBIA)
            if r.returncode != 77:
                if r.returncode: male.append((n, r.stderr[-300:]))
                break
            passi += 1; j = aggiorna._json(os.path.join(s.r, '.aggiorna', 'scambio.json'))
            if n % (9 if tipo == 'linux' else 5) == 0:     # ogni tanto per davvero: si riapre SCN e si guarda chi risponde
                s.apri(); v = aspetta(s.chi, 40); avvii += 1
                giusto = v == '5.32' and foto(s.r) == s.prima or v == '5.33' and not s.come(f) and s.miei() and j.get('fase') == 'prova'
                if not giusto: male.append((n, 'riaperto', v, s.log()[-300:]))
                s.chiudi(); aspetta(lambda: not aggiorna.si_installa(os.path.join(s.r, 'programma')), 5); continue
            if j:                                          # il ritorno, interrotto anche lui a un passo a caso, e poi rifatto
                k = random.Random(n).randrange(1, 60)
                if colpisci(s, k, INDIETRO).returncode == 77: colpisci(s, 0, INDIETRO)
                tornate += 1
            else: avanti += 1
            if foto(s.r) != s.prima: male.append((n, str(set(foto(s.r).items()) ^ set(s.prima.items()))[:200]))
        dice(f'{tipo}: {passi} interruzioni, {tornate} rimesse (anche interrompendo il ritorno), {avanti} prima di cambiare qualcosa, {avvii} riaprendo SCN davvero', not male and passi > 40, str(male[:2]) if male else '')
        dice(f'{tipo}: senza interruzioni la nuova c\'e\' tutta', not s.come(f) and s.miei(), s.come(f))
    print('\n5. disco pieno (errore, non morte) prima di ogni operazione')
    s0, f = pronto(tmp, gh, 'win64'); male = []; passi = 0
    for n in range(1, 2000):
        s = Finto.__new__(Finto); s.__dict__.update(s0.__dict__); shutil.rmtree(s.r, ignore_errors=True) if s.r != s0.r else None; s.r = os.path.join(tmp, f'colpo{time.time_ns()}'); shutil.copytree(s0.r, s.r, symlinks=True)
        pj = os.path.join(s.r, '.aggiorna', 'pronto.json'); o = aggiorna._json(pj); o.update(radice=s.r, nuovo=os.path.join(s.r, '.aggiorna', 'nuovo')); json.dump(o, open(pj, 'w'))
        r = colpisci(s, n, SCAMBIA, 'errore')
        if r.returncode == 0 and int(r.stdout.split()[-1]) > 0: break
        passi += 1
        if r.returncode == 0: va = not s.come(f)           # un errore che non conta (fsync, una cartella che c'e' gia')
        else: va = foto(s.r) == s.prima
        if not va: male.append((n, r.stderr[-200:]))
    dice(f'{passi} errori di disco: o e\' tutta la versione nuova o e\' tutta quella di prima', not male and passi > 40, str(male[:2]) if male else '')


def mac(tmp):
    print('\n6. app del Mac (ditto, xattr e codesign finti: qui non c\'e\' un Mac)')
    vero = subprocess.run

    def finto(c, **k):
        if c[0] == '/usr/bin/ditto': shutil.copytree(c[1], c[2], symlinks=True)
        elif c[0] not in ('/usr/bin/xattr', '/usr/bin/codesign'): return vero(c, **k)
        elif c[0] == '/usr/bin/codesign' and rotto[0]: raise subprocess.CalledProcessError(1, c, stderr=b'no')
        return subprocess.CompletedProcess(c, 0, b'', b'')

    def app(d, v): scrivi(d, {'Contents/Info.plist': b'x', 'Contents/Resources/scn/.versione': f'{v} 2026'.encode(), 'Contents/Resources/scn/server.py': f"VERSION = '{v}'\n".encode(), f'Contents/Resources/solo_{v}': b''})
    rotto = [0]; aggiorna.subprocess.run = finto; ren, scn = os.rename, aggiorna._scambia_nomi
    try:
        for atomico in (True, False):
            aggiorna._scambia_nomi = scn if atomico else lambda a, b: False
            passi = 0; male = []
            for n in range(0, 12):
                d = os.path.join(tmp, f'mac_{atomico}_{n}'); lav = os.path.join(d, 'casa', '.aggiorna'); a = os.path.join(d, 'SCN.app'); os.makedirs(lav); app(a, '5.32'); app(os.path.join(lav, 'nuovo', 'SCN.app'), '5.33'); p = foto(a)
                o = {'versione': '5.33', 'da': '5.32', 'radice': a, 'nuovo': os.path.join(lav, 'nuovo', 'SCN.app'), 'py': sys.executable, 'tipo': 'mac'}; conta = [n]

                class Buio(BaseException): pass

                def r2(x, y):
                    conta[0] -= 1
                    if conta[0] == 0: raise Buio()
                    return ren(x, y)
                ind = aggiorna.indietro; aggiorna.os.rename = r2; aggiorna.indietro = lambda *a: None if conta[0] <= 0 and n else ind(*a)
                try: aggiorna._applica_mac(o, lav); finito = True
                except Buio: finito = False
                finally: aggiorna.os.rename = ren; aggiorna.indietro = ind
                if finito:
                    if aggiorna._segno(a) != '5.33 2026' or aggiorna._json(os.path.join(lav, 'scambio.json')).get('fase') != 'prova': male.append(('nuova', n))
                else: passi += 1
                aggiorna.indietro(lav, 'prova')            # torna indietro dalla nuova, o dallo scambio interrotto
                if foto(a) != p or os.path.exists(a + '.scn-nuovo') or os.path.exists(a + '.scn-prima'): male.append(('ritorno', n, os.listdir(d)))
                if finito and n: break
            dice(f'scambio {"in un colpo solo" if atomico else "in due passi (disco che non lo sa fare)"}: va, torna indietro, {passi} interruzioni', not male, str(male))
        rotto[0] = 1; d = os.path.join(tmp, 'mac_firma'); a = os.path.join(d, 'SCN.app'); lav = os.path.join(d, 'l'); os.makedirs(lav); app(a, '5.32'); app(os.path.join(lav, 'n'), '5.33'); p = foto(d)
        try: aggiorna._applica_mac({'versione': '5.33', 'da': '5.32', 'radice': a, 'nuovo': os.path.join(lav, 'n'), 'py': '', 'tipo': 'mac'}, lav); e = ''
        except RuntimeError as x: e = str(x)
        dice('firma non riuscita: resta l\'app di prima', bool(e) and foto(d) == p, e)
    finally: aggiorna.subprocess.run = vero; aggiorna._scambia_nomi = scn
    zp = os.path.join(tmp, 'mac.zip'); d = os.path.join(tmp, 'mac_zip'); app(os.path.join(tmp, 'fatta', 'SCN.app'), '5.33')
    for nome, voci, va in (('buona', [], True), ('con un nome che esce', ['SCN.app/../../fuori.txt'], False), ('con un collegamento che esce', ['LINK'], False)):
        cmd = os.path.join(tmp, 'i.command')
        with open(cmd, 'wb') as fh:
            fh.write(b'#!/bin/bash\nexit 0\n' + aggiorna.MARCA_MAC)
            with tarfile.open(fileobj=fh, mode='w|gz') as t:
                t.add(os.path.join(tmp, 'fatta', 'SCN.app'), 'SCN.app')
                for v in voci:
                    i = tarfile.TarInfo('SCN.app/ponte' if v == 'LINK' else v)
                    if v == 'LINK': i.type = tarfile.SYMTYPE; i.linkname = '/etc'
                    t.addfile(i)
        with zipfile.ZipFile(zp, 'w') as z: z.write(cmd, 'Install SCN.command')
        shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
        try: r = os.path.isfile(os.path.join(aggiorna._app_mac(zp, d), 'Contents', 'Info.plist')); e = ''
        except Exception as x: r = False; e = f'{type(x).__name__}: {x}'
        dice(f'app dentro lo zip {nome}: {"si apre" if va else "rifiutata"}', r == va and not os.path.exists(os.path.join(tmp, 'fuori.txt')), e[:100])


def automatiche():
    t0 = time.time(); tmp = tempfile.mkdtemp(prefix='scn_prove_'); gh = GitHub()
    print(f'Python {sys.version.split()[0]} · {sys.platform} · in {tmp}')
    try: buone(tmp, gh); cattive(tmp, gh); rotte(tmp, gh); corrente(tmp, gh); mac(tmp)
    finally:
        gh.srv.shutdown(); subprocess.run(['pkill', '-9', '-f', tmp], capture_output=True); shutil.rmtree(tmp, ignore_errors=True)
    print(f'\nAGGIORNAMENTO: {len(OK)} prove riuscite, {len(NO)} no · {time.time() - t0:.0f} s'); [print('   NO:', x) for x in NO]
    return 1 if NO else 0


# ================================================================== --vero: sul programma installato
SALTA = {'__pycache__', '.aggiorna', '.venv', '.python', '.cache', '.finestra_wv', '.finestra', 'SCANS', 'SCANSIONI', 'modelli'}


def vero():
    p = aggiorna.posto(PROG)
    if not p: sys.exit('Questo SCN non viene da un pacchetto: la prova va fatta su SCN installato.')
    male = aggiorna.puo(p)
    if male: sys.exit(male)
    ora = aggiorna.versione_di(PROG); a, b = (aggiorna.vtuple(ora) + (0,))[:2]; v = f'{a}.{b + 1}'; rotta = '--rotta' in sys.argv
    tmp = tempfile.mkdtemp(prefix='scn_prova_'); k = aggiorna.CHIAVE[p['tipo']]; nome = f'SCN_{v}_{k}.zip'; zp = os.path.join(tmp, nome)

    def cambia(t):
        t = re.sub(r"^VERSION = '[^']+'", f"VERSION = '{v}'", t, flags=re.M)
        return t.replace("\n    stale = False\n", "\n    raise SystemExit(3)\n    stale = False\n", 1) if rotta else t      # si carica, ma quando parte davvero si chiude

    def del_programma(prog):
        for d, dd, ff in os.walk(prog):
            dd[:] = [x for x in dd if x not in SALTA]
            for f in ff:
                if not f.endswith(('.pyc', '.log', '.jsonl')) and f not in aggiorna.MAI and not f.startswith('.'): yield os.path.join(d, f), os.path.relpath(os.path.join(d, f), prog).replace(os.sep, '/')
    print(f'SCN {ora} in {p["radice"]}\nPreparo la versione finta {v} (qualche minuto)...', flush=True)
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_STORED) as z:
        if p['tipo'] == 'mac':
            app = os.path.join(tmp, 'SCN.app'); subprocess.run(['/usr/bin/ditto', p['radice'], app], check=True); f = os.path.join(app, 'Contents', 'Resources', 'scn')
            with open(os.path.join(PROG, 'server.py'), encoding='utf-8') as fh: t = cambia(fh.read())
            with open(os.path.join(f, 'server.py'), 'w', encoding='utf-8') as fh: fh.write(t)
            with open(os.path.join(f, '.versione'), 'w') as fh: fh.write(f'{v} {time.strftime("%Y%m%d%H%M%S")}\n')
            cmd = os.path.join(tmp, 'Install SCN.command')
            with open(cmd, 'wb') as fh:
                fh.write(b'#!/bin/bash\nexit 0\n' + aggiorna.MARCA_MAC)
                with tarfile.open(fileobj=fh, mode='w|gz', compresslevel=1) as tg: tg.add(app, 'SCN.app')
            z.write(cmd, 'Install SCN.command'); shutil.rmtree(app)
        else:
            capo = 'SCN.sh' if p['tipo'] == 'linux' else 'SCN.exe'; z.write(os.path.join(p['radice'], capo), 'SCN/' + capo)
            for src, n in del_programma(PROG):
                if n == 'server.py':
                    with open(src, encoding='utf-8') as fh: z.writestr('SCN/programma/server.py', cambia(fh.read()))
                else: z.write(src, 'SCN/programma/' + n)
    gh = GitHub(); gh.offri(zp, v, k)
    if '--impronta' in sys.argv: gh.cambia = lambda a: dict(a, digest='sha256:' + '0' * 64)
    print('\nApro SCN. Nell\'avviso in alto a destra premi UPDATE: scarica la versione finta, si chiude, si aggiorna e si riapre.\n'
          'Alla fine SCN dice di essere la ' + v + ('' if not rotta else ' ... anzi no: questa non parte, deve tornare da sola la ' + ora) + '.\nPer tornare a quella vera si scompatta il suo zip sopra.\nQuando hai finito: INVIO qui.', flush=True)
    c = f'import sys,runpy; sys.path.insert(0,{PROG!r}); import aggiorna; aggiorna._PROVA={gh.url!r}; sys.argv=["server.py"]; runpy.run_path({os.path.join(PROG, "server.py")!r}, run_name="__main__")'
    subprocess.Popen([sys.executable, '-c', c], cwd=PROG, env={k: v for k, v in os.environ.items() if k not in ('PYTHONHOME', 'PYTHONPATH')}, start_new_session=os.name != 'nt')
    try: input()
    except (EOFError, KeyboardInterrupt): pass
    gh.srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    print('SCN adesso e\' la versione', aggiorna.versione_di(PROG if p['tipo'] != 'mac' else os.path.join(p['radice'], 'Contents', 'Resources', 'scn')))


if __name__ == '__main__':
    if '--vero' in sys.argv: vero()
    elif os.name == 'nt': sys.exit('Le prove automatiche girano su Linux o Mac; su Windows: --vero')
    else: sys.exit(automatiche())
