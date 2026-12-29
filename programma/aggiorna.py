"""SCN - aggiornamento: la versione nuova si scarica, si controlla, si prova e si mette al posto di quella di prima.
Dalla proposta di TheTartalex (vedi CREDITS.txt), adattato.

Di serie SCN avvisa e basta; con un clic (UPDATE) fa tutto da solo, e solo chi lo accende (SETTINGS > updates > AUTOMATIC)
lo trova fatto alla chiusura. Le parti:
  1. CON SCN APERTO, in sottofondo (prepara): scarica lo zip di questo sistema, solo in https e solo dalle Release ufficiali;
     misura e SHA-256 devono essere quelli che GitHub scrive accanto al file (campo digest: se manca non si installa);
     scompatta in .aggiorna/nuovo rifiutando nomi che escono dalla cartella e collegamenti; accende la versione nuova li'
     dentro, isolata, e le fa una domanda. Se non risponde ci si ferma qui, e non e' cambiato niente.
  2. CON SCN CHIUSO (applica): un processo a parte, con un Python copiato in .aggiorna/py, tiene da parte i file di prima
     (.aggiorna/prima), scrive nel giornale (scambio.json) cosa sta per fare e scambia i soli file cambiati, uno per uno:
     in ogni istante ogni file e' quello vecchio o quello nuovo, mai a meta'.
  3. PROVA DI VITA (guardia): la versione nuova deve dire "sono pronta" (esito, dal server) entro qualche minuto. Se si
     chiude, non parte o non risponde torna quella di prima, si riapre e lo dice.
Corrente che manca a meta': il giornale e' ancora li', e il primo avvio (window.py, server.py, SCN.bat se manca Python)
rimette tutto com'era prima di fare qualsiasi altra cosa.

Mai toccati: archivio, impostazioni, report.json, modelli scaricati (tutto quello che non e' nello zip, piu' MAI qui sotto).
L'impronta viene dallo stesso posto dello zip: ferma un file rovinato o cambiato per strada, non un account GitHub rubato.
Sorgenti presi con git o copie fatte a mano: qui non si tocca niente, resta l'avviso.

Vale per lo zip Windows, Linux e l'app del Mac. Solo libreria standard."""
import os, re, sys, json, time, stat, zlib, errno, ctypes, shutil, zipfile, tarfile, tempfile, threading, unicodedata, subprocess
import urllib.request, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
NOWIN = 0x08000000 if os.name == 'nt' else 0
UA = 'SCN film & photo scanner'
API = 'https://api.github.com/repos/criticalhitclub/SCN/releases/latest'
SCARICO = '/criticalhitclub/SCN/releases/download/'
HOSTS = ('github.com', 'api.github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com')
_PROVA = ''                                                # 'http://127.0.0.1:porta': la mettono solo le prove in strumenti/, da codice
MARCA_MAC = b'__SCN_APP__\n'
CHIAVE = {'win64': 'win64', 'linux': 'linux', 'mac': 'mac'}
MB = 2 ** 20
MAX_FILE, MAX_SPAZIO, MAX_ZIP = 100000, 8 * 2 ** 30, 4 * 2 ** 30
ATTESA_VITA = 240                                          # secondi che la versione nuova ha per dire che e' pronta
CARTELLE = ('programma/python', 'programma/.venv', 'programma/.python')      # si scambiano intere: un Python mezzo e mezzo non parte
# file che possono stare accanto al programma e sono di chi usa SCN: se ci sono gia' non si cambiano mai
MAI = {'report.json', 'stato.json', 'condivisione.json', 'vicini.json', 'lingua.txt', 'cartella_archivio.txt', 'cartella_modelli.txt', 'cartelle_recenti.json',
       'twain_sonda.json', 'velocita_scanner.json', 'log.txt', 'log_vecchio.txt', '.cartella_chiesta', '.icona_vista', '.in_corso'}
VIETATE = {'scans', 'scansioni', '.aggiorna', '.venv', '.python', '.git', '.report_coda', '.finestra_wv', '.finestra', '.cache'}
_RIS = re.compile(r'^(con|prn|aux|nul|com\d|lpt\d)(\.|$)', re.I)


class NonSiPuo(RuntimeError):
    """l'aggiornamento qui non si puo' fare: il testo dice perche'"""


def vtuple(v):
    return tuple(int(x) for x in re.findall(r'\d+', str(v))[:3]) or (0,)


def versione_di(prog):
    try:
        with open(os.path.join(prog, 'server.py'), encoding='utf-8') as fh:
            for l in fh:
                if l.startswith('VERSION ='): return l.split("'")[1]
    except (OSError, IndexError, UnicodeDecodeError): pass
    return ''


def posto(here=HERE, exe=None):
    """dov'e' questo SCN -> {'tipo': win64|linux|mac, 'radice': la cartella da aggiornare, 'lavoro': .aggiorna}.
    None: non e' un pacchetto (il codice preso da GitHub, una copia fatta a mano): li' non si tocca niente."""
    fuori = os.path.dirname(here); exe = exe or sys.executable
    if sys.platform == 'darwin':
        m = re.match(r'(.*?/[^/]+\.app)/Contents/Resources/python-', exe)
        return {'tipo': 'mac', 'radice': m.group(1), 'lavoro': os.path.join(here, '.aggiorna')} if m else None
    if os.path.basename(here).lower() != 'programma' or os.path.exists(os.path.join(fuori, '.git')) or os.path.exists(os.path.join(here, '.git')): return None
    if os.path.isdir(os.path.join(fuori, 'strumenti')): return None      # (5.34) i sorgenti scaricati da GitHub come zip: non c'e' .git, ma non sono un pacchetto
    if os.name == 'nt':
        ok, tipo = os.path.exists(os.path.join(fuori, 'SCN.exe')), 'win64'
    else:
        ok, tipo = os.path.exists(os.path.join(fuori, 'SCN.sh')), 'linux'
    return {'tipo': tipo, 'radice': fuori, 'lavoro': os.path.join(fuori, '.aggiorna')} if ok else None


def puo(p=None):
    """'' se qui SCN si puo' aggiornare da solo, se no il motivo (per la finestra SETTINGS)"""
    p = p or posto()
    if not p: return 'This copy of SCN was not installed from the packaged zip: it cannot update itself.'
    if p['tipo'] == 'mac':
        if '/AppTranslocation/' in p['radice']: return 'Move SCN to Applications first (Install SCN does it): from here macOS does not let it update itself.'
        d = os.path.dirname(p['radice'])
    else:
        d = p['radice']
    try:                                                   # si prova a scrivere davvero: os.access su Windows non basta
        f = tempfile.mkdtemp(prefix='.scn_prova_', dir=d); os.rmdir(f)
    except OSError:
        return 'SCN cannot write in its own folder: move it to a folder of yours, or update by hand.'
    return ''


# ------------------------------------------------------------------ file scritti in modo che la corrente possa mancare
def _a_terra(path):
    """il contenuto e' davvero sul disco, non solo in memoria"""
    try:
        with open(path, 'r+b') as fh: os.fsync(fh.fileno())
    except OSError: pass


def _dir_a_terra(d):
    if os.name == 'nt': return
    try:
        fd = os.open(d, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    except OSError: pass


def _json(path, d=None):
    if d is None:
        try:
            with open(path, encoding='utf-8') as fh: r = json.load(fh)
            return r if isinstance(r, dict) else {}
        except (OSError, ValueError, RecursionError): return {}
    with open(path + '.nuovo', 'w', encoding='utf-8') as fh:
        json.dump(d, fh, ensure_ascii=False); fh.flush(); os.fsync(fh.fileno())
    _insisti(os.replace, path + '.nuovo', path); _dir_a_terra(os.path.dirname(path))


def _togli(path):
    try: os.remove(path)
    except OSError: pass


def _insisti(f, *a, volte=40):
    """su Windows l'antivirus tiene aperto un file appena scritto per qualche secondo: si riprova"""
    for i in range(volte):
        try: return f(*a)
        except PermissionError:
            if os.name != 'nt' or i == volte - 1: raise
            time.sleep(0.25)


# ================================================================== 1. CON SCN APERTO: scaricare, controllare, provare
def _url_ok(url):
    try: u = urllib.parse.urlparse(str(url)); porta = u.port
    except ValueError: return False
    if _PROVA and str(url).startswith(_PROVA + '/'): return True
    return u.scheme == 'https' and u.hostname in HOSTS and porta in (None, 443) and '@' not in u.netloc


def ultima(timeout=12):
    """l'ultima Release pubblica, com'e' scritta nell'API di GitHub. Non si manda niente (nessun dato, nessuna statistica)"""
    import verifica
    req = urllib.request.Request(_PROVA + '/release' if _PROVA else API, headers={'User-Agent': UA, 'Accept': 'application/vnd.github+json'})
    with verifica.apri(req, timeout, _url_ok) as r: b = r.read(4 * MB + 1)
    if len(b) > 4 * MB: raise NonSiPuo('unexpected answer from GitHub')
    j = json.loads(b.decode('utf-8', 'replace'))
    if not isinstance(j, dict): raise NonSiPuo('unexpected answer from GitHub')
    return j


def scegli(rel, tipo=None):
    """lo zip di questo sistema fra i file della Release -> asset o None"""
    k = CHIAVE.get(tipo) or ('mac' if sys.platform == 'darwin' else 'win64' if os.name == 'nt' else 'linux')
    for a in rel.get('assets') or []:
        if isinstance(a, dict) and re.fullmatch(r'SCN_[0-9][0-9.]*_' + k + r'\.zip', str(a.get('name') or ''), re.I): return a
    return None


def impronta(asset):
    """lo SHA-256 che GitHub ha calcolato per quel file, o ''"""
    m = re.fullmatch(r'sha256:([0-9a-f]{64})', str(asset.get('digest') or '').lower())
    return m.group(1) if m else ''


def _nome_ok(n):
    """un percorso dentro lo zip: relativo, senza trucchi, valido su Windows"""
    if not n or n.startswith('/') or '\\' in n or re.search(r'[<>:"|?*\x00-\x1f]', n) or len(n) > 400: return False
    return all(x and x not in ('.', '..') and not x.endswith((' ', '.')) and not _RIS.match(x) for x in n.split('/'))


def _scompatta(zp, dove):
    """lo zip in dove, senza la cartella SCN/ che sta attorno a tutto -> [[percorso, misura, crc]]. Un nome che esce dalla cartella,
    un collegamento, un doppione o qualcosa che non deve esserci ferma tutto"""
    base = os.path.realpath(dove); out = []; visti = set(); cart = set()
    with zipfile.ZipFile(zp) as z:
        ii = z.infolist(); tot = sum(i.file_size for i in ii)
        if len(ii) > MAX_FILE or tot > MAX_SPAZIO: raise NonSiPuo('the zip is too big')
        if shutil.disk_usage(base).free < tot * 1.3 + 200 * MB: raise NonSiPuo(f'not enough free disk space for the update ({int(tot * 1.3 / MB) + 200} MB needed)')
        for i in ii:
            n = i.filename; m = i.external_attr >> 16
            if stat.S_IFMT(m) not in (0, stat.S_IFREG, stat.S_IFDIR): raise NonSiPuo(f'unexpected link in the zip: {n[:80]!r}')
            if i.flag_bits & 1 or not _nome_ok(n.rstrip('/')) or n.split('/')[0] != 'SCN': raise NonSiPuo(f'unsafe name in the zip: {n[:80]!r}')
            rel = n.rstrip('/').partition('/')[2]
            if not rel: continue
            s = rel.split('/')
            if s[0].lower() in VIETATE or s[0].lower() == 'programma' and len(s) > 1 and s[1].lower() in VIETATE:
                raise NonSiPuo(f'the zip contains something that is not part of SCN: {rel[:80]!r}')
            d = os.path.join(base, *s)
            if i.is_dir(): os.makedirs(d, exist_ok=True); continue
            k = unicodedata.normalize('NFC', rel).casefold()
            if k in visti: raise NonSiPuo(f'the same name twice in the zip: {rel[:80]!r}')
            visti.add(k)
            if os.path.dirname(d) not in cart: cart.add(os.path.dirname(d)); os.makedirs(os.path.dirname(d), exist_ok=True)
            with z.open(i) as a, open(d, 'xb') as b:       # misura e CRC li controlla zipfile
                shutil.copyfileobj(a, b, MB)
                if os.name == 'nt': b.flush(); os.fsync(b.fileno())
            if m & 0o777 and os.name != 'nt': os.chmod(d, (m & 0o755) | 0o600)
            try: t = time.mktime(i.date_time + (0, 0, -1)); os.utime(d, (t, t))
            except (OverflowError, ValueError, OSError): pass
            out.append([rel, i.file_size, i.CRC])
    if os.name != 'nt': os.sync()
    return out


def _app_mac(zp, dove):
    """SCN.app dentro "Install SCN.command": uno script con in coda il tar.gz dell'app, dopo la riga __SCN_APP__"""
    with zipfile.ZipFile(zp) as z:
        n = next((n for n in z.namelist() if n.endswith('Install SCN.command') and not n.startswith('__MACOSX')), None)
        if not n: raise NonSiPuo('the zip does not contain Install SCN')
        with z.open(n) as fh:
            l = b''
            for _ in range(5000):
                l = fh.readline(MB)
                if l == MARCA_MAC or not l: break
            if l != MARCA_MAC: raise NonSiPuo('Install SCN does not contain the app')
            tot = quanti = 0; libero = shutil.disk_usage(dove).free
            with tarfile.open(fileobj=fh, mode='r|gz') as t:
                for m in t:
                    tot += m.size; quanti += 1; k = m.name[2:] if m.name.startswith('./') else m.name
                    if quanti > MAX_FILE or tot > MAX_SPAZIO: raise NonSiPuo('the app is too big')
                    if tot * 2 + 300 * MB > libero: raise NonSiPuo('not enough free disk space for the update')
                    if k.split('/')[0] != 'SCN.app' or '..' in k.split('/'): raise NonSiPuo(f'unsafe name in the app: {m.name[:80]!r}')
                    t.extract(m, dove, filter='data')      # 'data': niente percorsi, collegamenti o file speciali fuori da dove
    app = os.path.join(dove, 'SCN.app')
    if not os.path.isfile(os.path.join(app, 'Contents', 'Info.plist')): raise NonSiPuo('the app in the zip is incomplete')
    if os.name != 'nt': os.sync()
    return app


def _ambiente():
    return {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', '_PYI', 'SCN_'))}


def _prova(py, prog, versione, lav):
    """la versione nuova si accende, isolata in una copia sua, e risponde? (prova_avvio, dentro il SUO aggiorna.py). In una copia: quello
    che scrive accendendosi (impostazioni, archivio vuoto) non deve finire fra i file da installare"""
    qui = os.path.join(lav, 'prova', 'programma'); _via_tutto(os.path.dirname(qui))
    shutil.copytree(prog, qui, ignore=shutil.ignore_patterns('python', '.venv', '.python', 'py32', 'sane', 'sane_extra', '__pycache__', 'resnet50_imagenet.onnx'))
    try:
        r = subprocess.run([py, '-B', os.path.join(qui, 'aggiorna.py'), '--prova-avvio', versione], capture_output=True, text=True, errors='replace',
                           timeout=300, cwd=qui, env=dict(_ambiente(), PYTHONNOUSERSITE='1', PYTHONUTF8='1'), creationflags=NOWIN)
    except subprocess.TimeoutExpired: raise RuntimeError('the new version does not start (no answer)') from None
    finally: _via_tutto(os.path.dirname(qui))
    if r.returncode or 'SCN-PROVA-OK' not in (r.stdout or ''):
        raise RuntimeError('the new version does not start: ' + ((r.stderr or r.stdout or '').strip().splitlines() or [f'code {r.returncode}'])[-1][:300])


def prova_avvio(versione):
    """gira in una copia dei file appena scompattati: carica tutto SCN, apre il suo server su una porta a caso di questo computer e gli chiede
    chi e'. Niente finestra, niente scanner, archivio finto li' accanto."""
    import glob, http.server
    sys.path.insert(0, HERE)
    if os.name == 'nt': ctypes.windll.user32.MessageBoxW = lambda *a: 0      # un errore si legge nel codice d'uscita, non in una finestra
    for f in glob.glob(os.path.join(HERE, '*.py')):
        with open(f, encoding='utf-8') as fh: compile(fh.read(), f, 'exec')
    __import__('window'); import server
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with o.open(f'http://127.0.0.1:{srv.server_port}/api/ping', timeout=60) as r: j = json.loads(r.read(MB))
    ok = j.get('app') == 'SCN' and vtuple(j.get('version')) == vtuple(versione)
    print('SCN-PROVA-OK' if ok else f'unexpected answer: {j.get("app")} {j.get("version")}', flush=True)
    return 0 if ok else 1


def _copia_python(p, lav):
    """il Python di chi aggiorna: quello di adesso va bene se sta fuori da SCN, se no una copia (senza librerie: non servono)"""
    vero = os.path.realpath(sys.executable); r = os.path.realpath(p['radice'])
    if not os.path.normcase(vero).startswith(os.path.normcase(r + os.sep)): return vero
    radice = os.path.dirname(vero) if os.name == 'nt' else os.path.dirname(os.path.dirname(vero)); py = os.path.join(lav, 'py')
    shutil.rmtree(py, ignore_errors=True)
    shutil.copytree(radice, py, symlinks=True, ignore=shutil.ignore_patterns('site-packages', '__pycache__', 'test', 'tests', 'idlelib', 'tkinter', 'turtledemo', 'ensurepip', 'Scripts', 'include', 'libs', 'tcl', 'share'))
    q = os.path.join(py, os.path.relpath(vero, radice))
    if os.name == 'nt': q = os.path.join(py, 'python.exe')
    if subprocess.run([q, '-I', '-B', '-c', 'import json,ctypes,shutil,zipfile,tarfile,subprocess,urllib.request'], capture_output=True, timeout=120, creationflags=NOWIN).returncode:
        raise NonSiPuo('the updater could not be prepared')
    return q


def _righe_req(sh):
    try:
        with open(sh, encoding='utf-8') as fh: return re.findall(r'^(?:PBS_\w+|REQ|OPT_\w+)=.*$|^\[ "\$OS-\$ARCH".*$', fh.read(), re.M)
    except OSError: return []


def prepara(rel, asset, versione, attuale, p=None, log=print, progresso=None, prova=False):
    """scarica, controlla e prova la versione nuova; torna quando e' pronta da installare. Errore -> eccezione, niente resta a meta'.
    (prova: non conta piu', resta per chi lo passa: l'indirizzo delle prove lo mette solo il codice, in _PROVA)"""
    import verifica
    p = p or posto(); perche = puo(p)
    if perche: raise NonSiPuo(perche)
    for t in list(_BUTTO): t.join(70)
    lav = p['lavoro']; pr = pronto(p)
    if pr.get('versione') == versione: return pr
    if _json(os.path.join(lav, 'scambio.json')): raise NonSiPuo('the last update is still being checked: try again in a few minutes')
    if rel.get('draft') or rel.get('prerelease') or vtuple(versione) <= vtuple(attuale): raise NonSiPuo('there is no newer version')
    url = str(asset.get('browser_download_url') or '')
    if not _url_ok(url) or not _PROVA and not urllib.parse.urlparse(url).path.startswith(SCARICO): raise NonSiPuo('the download address is not the one of SCN on GitHub')
    sha = impronta(asset)
    if not sha: raise NonSiPuo('this release has no SHA-256 to check the zip with: download it by hand')
    try: mb = int(asset.get('size') or 0)
    except (TypeError, ValueError): mb = 0
    if not 0 < mb <= MAX_ZIP: raise NonSiPuo('this release does not say how big the zip is: download it by hand')
    _via_tutto(lav); os.makedirs(lav, exist_ok=True)
    libero = shutil.disk_usage(lav).free
    if libero < mb * 3 + 300 * MB: raise NonSiPuo(f'not enough free disk space for the update ({libero // MB} MB free)')
    zp = os.path.join(lav, 'nuovo.zip')
    try:
        log(f'aggiornamento: scarico SCN {versione} ({mb // MB} MB)')
        verifica.download(url, zp, (mb, sha), progresso, ua=UA, ok=_url_ok)
        dove = os.path.join(lav, 'nuovo'); os.makedirs(dove); venv = False
        if p['tipo'] == 'mac':
            nuovo = _app_mac(zp, dove); prog = os.path.join(nuovo, 'Contents', 'Resources', 'scn'); voci = []
        else:
            voci = _scompatta(zp, dove); nuovo = dove; prog = os.path.join(nuovo, 'programma'); ci = {v[0] for v in voci}
            for f in ('SCN.sh' if p['tipo'] == 'linux' else 'SCN.exe', 'programma/server.py', 'programma/core.py', 'programma/window.py', 'programma/aggiorna.py', 'programma/ui.html') \
                    + (() if p['tipo'] == 'linux' else ('programma/python/python.exe', 'programma/python/pythonw.exe')):
                if f not in ci: raise NonSiPuo(f'the zip is incomplete: {f} is missing')
        os.remove(zp)
        v = versione_di(prog)
        if vtuple(v) != vtuple(versione) or vtuple(v) <= vtuple(attuale): raise NonSiPuo(f'the zip contains SCN {v or "?"}, not {versione}')
        if p['tipo'] == 'mac': py = _python_mac(nuovo)
        elif p['tipo'] == 'linux':
            py = sys.executable
            if _righe_req(os.path.join(prog, 'SCN.sh')) != _righe_req(os.path.join(p['radice'], 'programma', 'SCN.sh')):
                log('aggiornamento: preparo le librerie della versione nuova'); venv = True      # adesso, con internet: non al primo avvio
                r = subprocess.run(['/bin/sh', os.path.join(prog, 'SCN.sh'), '--prepara'], capture_output=True, text=True, errors='replace', timeout=3600, env=_ambiente(), stdin=subprocess.DEVNULL)
                py = next((q for q in (os.path.join(prog, d, 'bin', n) for d, n in (('.python', 'python3'), ('.venv', 'python'))) if os.path.exists(q)), '')
                if r.returncode or not py: raise NonSiPuo('the libraries of the new version could not be installed')
        else: py = os.path.join(prog, 'python', 'python.exe')
        log('aggiornamento: provo la versione nuova'); _prova(py, prog, v, lav)
        chi = _copia_python(p, lav)
        _json(os.path.join(lav, 'elenco.json'), {'voci': voci})
        r = {'versione': v, 'da': attuale, 'tipo': p['tipo'], 'nuovo': nuovo, 'radice': p['radice'], 'here': HERE, 'py': chi, 'venv': venv}
        _json(os.path.join(lav, 'pronto.json'), r)
        log(f'aggiornamento: SCN {v} scaricato, controllato e provato')
        return r
    except BaseException:
        _via_tutto(lav); raise


def pronto(p=None):
    p = p or posto()
    r = _json(os.path.join(p['lavoro'], 'pronto.json')) if p else {}
    return r if r.get('versione') and r.get('py') and os.path.exists(r.get('nuovo') or '') and vtuple(r['versione']) > vtuple(versione_di(HERE)) else {}


def _via_tutto(d):
    shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------ parte la seconda meta'
def _lancia(lav, py, *args):
    """un processo staccato da SCN: esegui.py nella cartella di lavoro, col Python copiato"""
    kw = {'creationflags': NOWIN | 0x200 | 0x01000000} if os.name == 'nt' else {'start_new_session': True}   # nuovo gruppo, fuori dal job di SCN

    def via(kw):
        with open(os.path.join(lav, 'aggiorna.log'), 'a', encoding='utf-8') as lf:
            return subprocess.Popen([py, '-I', '-B', os.path.join(lav, 'esegui.py'), *args], cwd=lav, env=_ambiente(), stdin=subprocess.DEVNULL, stdout=lf, stderr=lf, **kw)
    try: return via(kw)
    except OSError:
        if os.name != 'nt': raise
        return via({'creationflags': NOWIN | 0x200})       # il job non lascia uscire: si parte lo stesso


def lancia(riapri, pids, log=print):
    """SCN si sta chiudendo: un processo a parte aspetta che questi finiscano e installa. -> True se e' partito"""
    p = posto(); r = pronto(p)
    if not r: return False
    lav = p['lavoro']
    try:
        _json(os.path.join(lav, 'ordine.json'), dict(r, riapri=bool(riapri), pids=[int(x) for x in pids], lavoro=lav))
        shutil.copyfile(os.path.join(HERE, 'aggiorna.py'), os.path.join(lav, 'esegui.py')); _a_terra(os.path.join(lav, 'esegui.py'))
        q = _lancia(lav, r['py'], '--applica')
        _json(os.path.join(lav, 'in_corso.json'), {'pid': q.pid, 't': time.time()})
    except (OSError, ValueError) as e:
        log(f'aggiornamento: non parte ({e})')
        try: _json(os.path.join(lav, 'esito.json'), {'versione': r['versione'], 'da': r['da'], 'ok': False, 'errore': f'the updater did not start: {e}'[:400]}); _togli(os.path.join(lav, 'pronto.json'))
        except OSError: pass
        return False
    log(f'aggiornamento: installo SCN {r["versione"]} (processo {q.pid})')
    return True


def si_installa(here=HERE):
    """c'e' un processo che sta installando proprio adesso? (window.py: se il motore si e' spento per questo, si chiude anche la finestra)"""
    p = posto(here); c = _json(os.path.join(p['lavoro'], 'in_corso.json')) if p else {}
    return bool(c) and time.time() - c.get('t', 0) < 1800 and vivo(c.get('pid'))


def si_chiude_per_aggiornare():
    """window.py: il motore si e' appena spento da solo per installare la versione nuova?"""
    p = posto()
    try: return bool(p) and (si_installa() or time.time() - os.path.getmtime(os.path.join(p['lavoro'], 'ordine.json')) < 60)
    except OSError: return False


def in_corso(here=HERE):
    """la prima cosa all'avvio (window.py e server.py). -> True = questa copia deve chiudersi, SCN si riapre da solo:
      - si sta installando proprio adesso;
      - l'ultima installazione si e' interrotta a meta' (corrente, blocco): si rimette la versione di prima;
      - la versione nuova, all'avvio di prima, non e' mai arrivata in fondo: idem.
    Se la versione nuova e' alla prima partenza la fa seguire dalla guardia."""
    p = posto(here)
    if not p: return False
    lav = p['lavoro']
    if si_installa(here):
        try: open(os.path.join(lav, 'riapri'), 'w').close()
        except OSError: return False
        return True
    j = _json(os.path.join(lav, 'scambio.json'))
    if not j: return False
    io = os.path.join(lav, f'pid_{os.getpid()}')
    try:
        if j.get('fase') == 'prova':
            if '--hosted' in sys.argv or os.environ.get('SCN_PARTITA'):      # il motore: a questa partenza ha gia' pensato window.py
                with open(io, 'w'): pass
                return False
            altri = [x for x in _pids(lav) if vivo(x)]
            if altri: return False                         # sta gia' partendo (doppio clic due volte)
            for x in _pids(lav, True): _togli(os.path.join(lav, f'pid_{x}'))
            if not _json(os.path.join(lav, 'avvii.json')).get('n'):
                with open(io, 'w'): pass
                os.environ['SCN_PARTITA'] = '1'; _json(os.path.join(lav, 'avvii.json'), {'n': 1})
                if not vivo(j.get('guardia')): _lancia(lav, j['py'], '--guardia')
                return False
            q = _lancia(lav, j['py'], '--annulla', 'the new version did not finish starting', str(os.getpid()))
            _json(os.path.join(lav, 'in_corso.json'), {'pid': q.pid, 't': time.time()}); return True
        giri = _json(os.path.join(lav, 'giri.json')).get('n', 0)
        if giri >= 4: return False                         # non si riesce a rimettere (file bloccati): si prova ad aprire lo stesso
        _json(os.path.join(lav, 'giri.json'), {'n': giri + 1})
        q = _lancia(lav, j['py'], '--annulla', 'the update was interrupted', str(os.getpid()))
        _json(os.path.join(lav, 'in_corso.json'), {'pid': q.pid, 't': time.time()}); return True
    except (OSError, KeyError, ValueError):
        if os.name == 'nt' or j.get('fase') == 'prova': return False
        try: indietro(lav, 'the update was interrupted')   # il Python copiato non c'e' piu': si rimette da qui
        except OSError: pass
        return False


def chiusa_da_chi_usa():
    """window.py: la finestra e' stata chiusa mentre SCN stava ancora partendo. Non vuol dire che la versione nuova non va"""
    p = posto()
    if p and _json(os.path.join(p['lavoro'], 'scambio.json')).get('fase') == 'prova':
        try: _json(os.path.join(p['lavoro'], 'avvii.json'), {'n': 0, 'chiusa': True})
        except OSError: pass


def motore_morto(codice):
    """window.py: il motore si e' chiuso con un errore. Se e' la prima volta della versione nuova, la guardia rimette quella di prima"""
    p = posto()
    if p and _json(os.path.join(p['lavoro'], 'scambio.json')).get('fase') == 'prova':
        try: _json(os.path.join(p['lavoro'], 'morto.json'), {'codice': codice}); return True
        except OSError: pass
    return False


_BUTTO = []


def _butta(*dd):
    """in sottofondo, insistendo: su Windows chi ha installato sta ancora finendo e tiene aperti i suoi file"""
    def via():
        for _ in range(20):
            for d in dd: _via_tutto(d)
            if not any(os.path.exists(d) for d in dd): return
            time.sleep(3)
    t = threading.Thread(target=via, daemon=True); _BUTTO.append(t); t.start()


def esito():
    """dal server, quando e' pronto: E' LA PROVA DI VITA della versione nuova. Dice com'e' andata -> {'ok', 'versione', 'errore'} o {};
    butta via i file di lavoro e la copia di prima."""
    p = posto()
    if not p: return {}
    lav = p['lavoro']; f = os.path.join(lav, 'esito.json')
    j = _json(os.path.join(lav, 'scambio.json'))
    if j.get('fase') == 'prova' and vtuple(j.get('versione')) == vtuple(versione_di(HERE)) and _decide(lav):
        _togli(f); _togli(os.path.join(lav, 'pronto.json')); _togli(os.path.join(lav, 'scambio.json'))       # via il giornale: da qui non si torna indietro
        _butta(lav, *(j.get('resti') or []))
        return {'versione': j['versione'], 'da': j.get('da'), 'ok': True}
    r = _json(f)
    if j: return {}
    if not r:
        if os.path.isdir(lav) and not pronto(p) and not si_installa(): _butta(lav)
        return {}
    try: nomi = os.listdir(lav)
    except OSError: nomi = []
    for n in nomi:                                         # si tiene l'esito (questa versione non si riprova da sola) e il registro
        q = os.path.join(lav, n)
        if n not in ('esito.json', 'aggiorna.log') and not pronto(p):
            if os.path.isdir(q) and not os.path.islink(q): _butta(q)
            else: _togli(q)
    if r.get('detto'): return dict(r, vecchio=True)
    try: _json(f, dict(r, detto=True))
    except OSError: pass
    return r


def _decide(lav):
    """uno solo decide: il server (va bene) o la guardia (si torna indietro)"""
    try: os.mkdir(os.path.join(lav, 'deciso')); return True
    except OSError: return False


# ================================================================== 2. CON SCN CHIUSO: installare
def vivo(pid):
    try: pid = int(pid or 0)
    except (TypeError, ValueError): return False
    if pid <= 0: return False
    if os.name == 'nt':
        k = ctypes.windll.kernel32; k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)          # SYNCHRONIZE
        if not h: return False
        h = ctypes.c_void_p(h)
        try: return k.WaitForSingleObject(h, 0) == 0x102   # WAIT_TIMEOUT = ancora in piedi
        finally: k.CloseHandle(h)
    try: os.kill(pid, 0)
    except ProcessLookupError: return False
    except PermissionError: return True
    try:                                                   # Linux: un processo finito ma non ancora raccolto non conta
        with open(f'/proc/{pid}/stat') as fh: return fh.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except (OSError, IndexError): return True


def dico(*a):
    print(time.strftime('%Y-%m-%d %H:%M:%S'), *a, flush=True)


def _crc(path):
    c = 0
    with open(path, 'rb') as fh:
        for b in iter(lambda: fh.read(MB), b''): c = zlib.crc32(b, c)
    return c


def _uguale(path, mis, crc):
    try: return os.path.getsize(path) == mis and os.path.isfile(path) and not os.path.islink(path) and _crc(path) == crc
    except OSError: return False


def _distribuzioni(site):
    """{nome: cartella .dist-info} delle librerie in un site-packages"""
    try: return {re.sub(r'[-_.]+', '-', n[:-10].rsplit('-', 1)[0]).lower(): n for n in os.listdir(site) if n.endswith('.dist-info')}
    except OSError: return {}


def _porta_librerie(vecchio, nuovo):
    """le librerie aggiunte da chi usa SCN (pytwain, dal tasto TWAIN) seguono il Python nuovo; quelle del pacchetto no"""
    a, b = (os.path.join(x, 'Lib', 'site-packages') for x in (vecchio, nuovo)); ci = _distribuzioni(b)
    if not ci: return
    for n, d in _distribuzioni(a).items():
        if n in ci: continue
        try:
            with open(os.path.join(a, d, 'RECORD'), encoding='utf-8') as fh: ff = [l.split(',')[0].strip('"') for l in fh if l.strip()]
        except OSError: continue
        for f in ff:
            if not _nome_ok(f) or '__pycache__' in f or not os.path.isfile(os.path.join(a, *f.split('/'))): continue
            q = os.path.join(b, *f.split('/'))
            if os.path.exists(q): continue
            os.makedirs(os.path.dirname(q), exist_ok=True); shutil.copy2(os.path.join(a, *f.split('/')), q); _a_terra(q)
        dico(f'libreria aggiunta tenuta: {n}')


def _mio(radice, rel):
    """un file di chi usa SCN, che lo zip non deve cambiare"""
    s = rel.split('/'); b = os.path.join(radice, *s)
    if len(s) <= 2 and s[-1].lower() in MAI: return s[-1] != 'report.json' or os.path.exists(b)
    if rel == 'programma/modelli/verso.npz': return os.path.exists(os.path.join(radice, 'programma', 'modelli', 'verso_correzioni.jsonl')) and os.path.exists(b)     # il verso imparato dalle tue correzioni
    return False


def piano(nuovo, radice, voci, venv=False):
    """cosa cambia -> [[percorso, 'f' file | 'd' cartella intera, c'era, c'e' nella nuova]]"""
    out = []; per = {}
    for v in voci:
        c = next((c for c in CARTELLE if v[0].startswith(c + '/')), None)
        if c: per.setdefault(c, []).append(v)
    for c, vv in per.items():
        b = os.path.join(radice, *c.split('/'))
        if all(_uguale(os.path.join(radice, *v[0].split('/')), v[1], v[2]) for v in vv): continue
        for v in vv:
            if not _uguale(os.path.join(nuovo, *v[0].split('/')), v[1], v[2]): raise RuntimeError(f'a file of the new version is damaged: {v[0]}')
        out.append([c, 'd', os.path.isdir(b), True])
    if venv:
        for c in CARTELLE[1:]:
            a, b = (os.path.isdir(os.path.join(x, *c.split('/'))) for x in (nuovo, radice))
            if a or b: out.append([c, 'd', b, a])
    for rel, mis, crc in voci:
        if any(rel.startswith(c + '/') for c in CARTELLE) or _mio(radice, rel): continue
        b = os.path.join(radice, *rel.split('/'))
        if _uguale(b, mis, crc): continue
        if os.path.isdir(b): raise RuntimeError(f'{rel} is a folder')
        if not _uguale(os.path.join(nuovo, *rel.split('/')), mis, crc): raise RuntimeError(f'a file of the new version is damaged: {rel}')
        out.append([rel, 'f', os.path.lexists(b), True])
    return out


def scambia(o, lav):
    """i file nuovi al posto dei vecchi, con la copia di prima da parte e il giornale. Errore -> tutto com'era"""
    nuovo, radice, prima = o['nuovo'], o['radice'], os.path.join(lav, 'prima'); f = lambda x, rel: os.path.join(x, *rel.split('/'))
    _via_tutto(prima); os.makedirs(prima)
    voci = piano(nuovo, radice, _json(os.path.join(lav, 'elenco.json')).get('voci') or [], o.get('venv'))
    if not voci: raise RuntimeError('there is nothing to update')
    dico(f'{sum(v[1] == "f" for v in voci)} file e {sum(v[1] == "d" for v in voci)} cartelle da cambiare')
    for rel, t, era, _c in voci:                           # la copia di prima: il file vecchio resta dov'e', ne nasce un secondo nome
        if t == 'd':
            if rel == CARTELLE[0] and era: _porta_librerie(f(radice, rel), f(nuovo, rel))
            continue
        os.makedirs(os.path.dirname(f(radice, rel)), exist_ok=True)
        if not era: continue
        v = f(prima, rel); os.makedirs(os.path.dirname(v), exist_ok=True)
        try: os.link(f(radice, rel), v)
        except OSError: shutil.copy2(f(radice, rel), v); _a_terra(v)       # exFAT e simili: una copia vera
    if os.name != 'nt': os.sync()
    j = {'versione': o['versione'], 'da': o['da'], 'tipo': o['tipo'], 'radice': radice, 'nuovo': nuovo, 'py': o['py'], 'fase': 'scambio', 'voci': voci}
    _json(os.path.join(lav, 'scambio.json'), j)            # da qui, se si interrompe, il prossimo avvio rimette tutto
    try:
        for rel, t, era, c in sorted(voci, key=lambda v: v[1] != 'd'):
            if t == 'd':
                v = f(prima, rel); os.makedirs(os.path.dirname(v), exist_ok=True)
                if era: _insisti(os.rename, f(radice, rel), v)
                if c: _insisti(os.rename, f(nuovo, rel), f(radice, rel))
            else: _insisti(os.replace, f(nuovo, rel), f(radice, rel))
        if os.name != 'nt': os.sync()
        _json(os.path.join(lav, 'scambio.json'), dict(j, fase='prova'))
    except BaseException as e:
        indietro(lav, str(e) or type(e).__name__); raise


def indietro(lav, perche=''):
    """rimette la versione di prima, dal giornale. Si puo' interrompere e rifare quante volte si vuole"""
    J = os.path.join(lav, 'scambio.json'); j = _json(J)
    if not j: return False
    if j.get('fase') == 'prova':                           # d'ora in poi non e' piu' "in prova": un avvio in mezzo riprende da qui
        try: _json(J, dict(j, fase='ritorno'))
        except OSError as e: dico('giornale:', e)
    male = []
    if j['tipo'] == 'mac': _indietro_mac(j)
    else:
        prima, scarto = os.path.join(lav, 'prima'), os.path.join(lav, 'scarto'); f = lambda x, rel: os.path.join(x, *rel.split('/'))
        for n, (rel, t, era, c) in enumerate(sorted(j['voci'], key=lambda v: v[1] == 'd')):
            b, v = f(j['radice'], rel), f(prima, rel)
            try:
                if t == 'f':
                    if era:
                        if os.path.lexists(v): _insisti(os.replace, v, b)
                    elif os.path.lexists(b) and not os.path.lexists(f(j['nuovo'], rel)): _insisti(os.remove, b)
                elif os.path.isdir(v) or not era and c and not os.path.isdir(f(j['nuovo'], rel)):
                    if os.path.isdir(b):
                        os.makedirs(scarto, exist_ok=True); s = os.path.join(scarto, f'{n}_{time.time_ns()}'); _insisti(os.rename, b, s)
                    if era: _insisti(os.rename, v, b)
            except OSError as e: male.append(rel); dico(f'NON rimesso {rel}: {e}')
    if male: raise OSError(errno.EBUSY, f'{len(male)} file{"" if len(male) == 1 else "s"} could not be put back')
    if os.name != 'nt': os.sync()
    _json(os.path.join(lav, 'esito.json'), {'versione': j['versione'], 'da': j['da'], 'ok': False, 'errore': perche[:400]})
    for n in ('pronto.json', 'scambio.json'): _togli(os.path.join(lav, n))
    dico(f'rimessa SCN {j["da"]}: {perche}')
    return True


# ------------------------------------------------------------------ Mac: l'app si scambia intera
def _python_mac(app):
    return os.path.join(app, 'Contents', 'Resources', 'python-' + ('arm64' if os.uname().machine == 'arm64' else 'x86_64'), 'bin', 'python3.13')


def _segno(app):
    try:
        with open(os.path.join(app, 'Contents', 'Resources', 'scn', '.versione'), encoding='utf-8') as fh: return fh.read().strip()
    except OSError: return ''


def _scambia_nomi(a, b):
    """a e b si scambiano il nome in un colpo solo. False: questo disco non lo sa fare"""
    try:
        l = ctypes.CDLL(None, use_errno=True)
        if sys.platform == 'darwin': return l.renamex_np(os.fsencode(a), os.fsencode(b), ctypes.c_uint(2)) == 0            # RENAME_SWAP
        return l.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), ctypes.c_uint(2)) == 0                              # RENAME_EXCHANGE
    except (AttributeError, OSError): return False


def _applica_mac(o, lav):
    app, nuova = o['radice'], o['nuovo']; accanto = app + '.scn-nuovo'; prima = app + '.scn-prima'
    for x in (accanto, prima): _via_tutto(x)
    try:
        subprocess.run(['/usr/bin/ditto', nuova, accanto], check=True, capture_output=True)
        subprocess.run(['/usr/bin/xattr', '-dr', 'com.apple.quarantine', accanto], capture_output=True)
        subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', accanto], check=True, capture_output=True)          # come Install SCN
        subprocess.run(['/usr/bin/codesign', '--verify', accanto], check=True, capture_output=True)
        vs, ns = _segno(app), _segno(accanto)
        if not ns or vs == ns: raise RuntimeError('the new app is incomplete')
        os.sync()
        j = {'versione': o['versione'], 'da': o['da'], 'tipo': 'mac', 'radice': app, 'nuovo': nuova, 'py': o['py'], 'fase': 'scambio', 'segno': vs, 'resti': [accanto, prima]}
        _json(os.path.join(lav, 'scambio.json'), j)
    except subprocess.CalledProcessError as e:
        _via_tutto(accanto); raise RuntimeError('macOS did not let SCN prepare the new app: ' + (e.stderr or b'').decode('utf-8', 'replace').strip()[:200]) from None
    except BaseException: _via_tutto(accanto); raise
    try:
        if not _scambia_nomi(accanto, app): os.rename(app, prima); os.rename(accanto, app)
        os.sync(); _json(os.path.join(lav, 'scambio.json'), dict(j, fase='prova'))
    except BaseException as e: indietro(lav, str(e) or type(e).__name__); raise


def _indietro_mac(j):
    app = j['radice']; resti = [x for x in j['resti'] if os.path.isdir(x)]
    if _segno(app) != j['segno'] or not os.path.isdir(app):
        v = next((x for x in resti if _segno(x) == j['segno']), None)
        if not v: raise OSError(errno.ENOENT, 'the app of before is not there any more')
        if not os.path.isdir(app): os.rename(v, app)
        elif not _scambia_nomi(v, app): s = app + '.scn-scarto'; _via_tutto(s); os.rename(app, s); os.rename(v, app); _via_tutto(s)
    for x in j['resti']: _via_tutto(x)


# ------------------------------------------------------------------ chi installa
def riapri(o):
    kw = {'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL, 'cwd': o['radice'], 'env': _ambiente()}
    if o['tipo'] == 'win64' and os.name == 'nt': return subprocess.Popen([os.path.join(o['radice'], 'SCN.exe')], creationflags=0x200, **kw)
    if o['tipo'] == 'mac': return subprocess.Popen(['/usr/bin/open', o['radice']], **dict(kw, cwd='/'))
    return subprocess.Popen(['/bin/sh', os.path.join(o['radice'], 'SCN.sh' if o['tipo'] == 'linux' else 'SCN.exe')], start_new_session=True, **kw)


def _aspetta(pids, quanto):
    t0 = time.time()
    while any(vivo(x) for x in pids):
        if time.time() - t0 > quanto: return False
        time.sleep(0.3)
    if os.name == 'nt': time.sleep(1)                      # i processi aiutanti lasciano andare i loro file
    return True


def applica(lav):
    o = _json(os.path.join(lav, 'ordine.json')); r = {'versione': o['versione'], 'da': o['da'], 'ok': False}
    dico(f'SCN {o["da"]} -> {o["versione"]} in {o["radice"]}')
    try:
        if not _aspetta(o['pids'], 240): raise RuntimeError('SCN did not close')
        (_applica_mac if o['tipo'] == 'mac' else scambia)(o, lav)
        r['ok'] = True; dico('scambiata: adesso deve partire')
    except BaseException as e:
        r['errore'] = (str(e) or type(e).__name__)[:400]; dico('NON RIUSCITO, resta la versione di prima:', r['errore'])
        if not _json(os.path.join(lav, 'scambio.json')):
            _togli(os.path.join(lav, 'pronto.json'))
            try: _json(os.path.join(lav, 'esito.json'), r)
            except OSError: pass
    apri = o.get('riapri') or os.path.exists(os.path.join(lav, 'riapri'))
    if r['ok'] and apri: _json(os.path.join(lav, 'scambio.json'), dict(_json(os.path.join(lav, 'scambio.json')), guardia=os.getpid()))
    _togli(os.path.join(lav, 'in_corso.json')); _togli(os.path.join(lav, 'riapri'))
    if apri:
        riapri(o)
        if r['ok']: return guardia(lav)
    return 0 if r['ok'] else 1


def _pids(lav, tutti=False):
    """i processi della versione nuova alla sua prima partenza (solo di adesso: un numero di ieri puo' essere di un altro programma)"""
    out = []
    try:
        for n in os.listdir(lav):
            if re.fullmatch(r'pid_\d+', n) and (tutti or time.time() - os.path.getmtime(os.path.join(lav, n)) < 900): out.append(int(n[4:]))
    except OSError: pass
    return out


def guardia(lav, quanto=None):
    """segue il primo avvio della versione nuova finche' il server non dice che e' pronto (esito: toglie il giornale)"""
    fatti = soli = 0; quanto = quanto or ATTESA_VITA      # si contano i giri, non l'orologio: un PC che va in pausa non conta
    while True:
        j = _json(os.path.join(lav, 'scambio.json'))
        if j.get('fase') != 'prova': return 0
        if _json(os.path.join(lav, 'avvii.json')).get('chiusa'): dico('chiusa prima di essere pronta: si vede al prossimo avvio'); return 0
        pp = _pids(lav); m = _json(os.path.join(lav, 'morto.json')); soli = soli + 1 if pp and not any(vivo(x) for x in pp) else 0
        if m: return annulla(lav, f'the new version closed by itself (code {m.get("codice")})')
        if soli > 12: return annulla(lav, 'the new version closed by itself')
        if fatti > quanto * 2: return annulla(lav, 'the new version did not start in time')
        time.sleep(0.5); fatti += 1


def annulla(lav, perche, aspetta=()):
    """la versione nuova non va, o l'installazione si e' interrotta: chiude quello che e' rimasto aperto, rimette quella di prima, riapre"""
    j = _json(os.path.join(lav, 'scambio.json'))
    if not j: return 0
    if j.get('fase') == 'prova' and not _decide(lav):      # il server sta dicendo proprio adesso che va?
        time.sleep(3)
        if not _json(os.path.join(lav, 'scambio.json')): return 0
    _aspetta(aspetta, 30)
    for pid in _pids(lav):
        if pid == os.getpid() or not vivo(pid): continue
        dico('chiudo', pid)
        try:
            if os.name == 'nt': subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True, creationflags=NOWIN)
            else: os.kill(pid, 9)
        except OSError: pass
    _aspetta(_pids(lav), 15)
    try: indietro(lav, perche)
    except OSError as e: dico('ritorno non finito, si riprova al prossimo avvio:', e)
    _togli(os.path.join(lav, 'in_corso.json')); _togli(os.path.join(lav, 'riapri'))
    for pid in _pids(lav, True): _togli(os.path.join(lav, f'pid_{pid}'))
    riapri(j)
    return 1


if __name__ == '__main__' and len(sys.argv) > 1:
    a = sys.argv[1:]
    if a[0] == '--prova-avvio' and len(a) == 2: c = prova_avvio(a[1]); sys.stdout.flush(); os._exit(c)
    elif a[0] == '--applica': sys.exit(applica(HERE))
    elif a[0] == '--guardia': sys.exit(guardia(HERE))
    elif a[0] == '--annulla': sys.exit(annulla(HERE, a[1] if len(a) > 1 else 'the update was interrupted', [int(x) for x in a[2:] if x.isdigit()]))
