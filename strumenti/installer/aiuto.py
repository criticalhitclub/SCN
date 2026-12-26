"""SCN - (5.34) le parti dell'installer che in NSIS sarebbero scomode. Gira col Python di SCN; X = la cartella installata (dentro c'e' "programma").

    aiuto.py aperto X            10 = SCN e' aperto, 11 = sta scansionando
    aiuto.py chiudi X            lo chiude come fa la X della finestra; 2 = sta scansionando, e non si tocca
    aiuto.py riporta X           quello che e' di chi usa SCN passa da X\\programma a X\\.nuovo: impostazioni, log, modelli scaricati, librerie aggiunte
    aiuto.py archivio X cartella dove vanno le foto (solo se non e' gia' scelto)
    aiuto.py togli X             toglie i file di SCN e lascia i dati di chi lo usa (disinstallazione senza la spunta)"""
import os, sys, json, time, shutil, socket, subprocess, urllib.request, urllib.error

NOWIN = 0x08000000 if os.name == 'nt' else 0
SEGNO = '.installato'
NOSTRE = ('python', 'py32', 'sane', 'sane_extra', 'temi', 'lingue', 'licenze', 'rullini', 'lightroom', '__pycache__')


def processi(x):
    """i processi partiti dal Python di questa installazione, tranne questo -> [pid]"""
    if os.name != 'nt': return []
    import ctypes; from ctypes import wintypes as w
    k = ctypes.WinDLL('kernel32', use_last_error=True); k.OpenProcess.restype = w.HANDLE; k.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
    k.QueryFullProcessImageNameW.argtypes = (w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)); k.CloseHandle.argtypes = (w.HANDLE,)
    mio = os.path.normcase(os.path.join(os.path.abspath(x), 'programma')) + '\\'; v = (w.DWORD * 8192)(); n = w.DWORD(); o = []
    if not k.K32EnumProcesses(v, ctypes.sizeof(v), ctypes.byref(n)): return []
    for pid in v[:n.value // ctypes.sizeof(w.DWORD)]:
        h = pid and pid != os.getpid() and k.OpenProcess(0x1000, False, pid)
        if not h: continue
        b = ctypes.create_unicode_buffer(32768); z = w.DWORD(32768)
        if k.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(z)) and os.path.normcase(b.value).startswith(mio): o.append(pid)
        k.CloseHandle(h)
    return o


def porte(attesa=1.5):
    """le finestre di SCN aperte -> [(porta, sta lavorando)]"""
    o = []
    for p in range(8765, 8775):
        try:
            with socket.create_connection(('127.0.0.1', p), .25): pass
            r = json.loads(urllib.request.urlopen(f'http://127.0.0.1:{p}/api/ping', timeout=attesa).read().decode('utf-8', 'replace'))
            if isinstance(r, dict) and r.get('app') == 'SCN': o.append((p, bool(r.get('busy'))))
        except (OSError, ValueError): pass
    return o


def aperto(x):
    if not processi(x): return 0
    return 11 if any(b for _, b in porte()) else 10


def chiudi(x):
    if not processi(x): return 0
    pp = porte()
    if any(b for _, b in pp): return 2
    for p, _ in pp:
        try: urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{p}/api/quit', b'{}', {'Content-Type': 'application/json'}), timeout=5).read()
        except (OSError, ValueError): pass
    t = time.time()
    while processi(x) and time.time() - t < 12: time.sleep(.3)
    for pid in processi(x): subprocess.run([os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'taskkill.exe'), '/F', '/T', '/PID', str(pid)], capture_output=True, creationflags=NOWIN)
    t = time.time()
    while processi(x) and time.time() - t < 5: time.sleep(.3)
    return 3 if processi(x) else 0


def _lega(a, b):
    """lo stesso file in due posti, senza copiarlo se il disco lo permette: se poi qualcosa va storto quello di prima e' ancora al suo posto"""
    os.makedirs(os.path.dirname(b), exist_ok=True)
    if os.path.lexists(b): os.remove(b)
    try: os.link(a, b)
    except OSError: shutil.copy2(a, b)


def _nostri(p):
    """i file di serie di quella installazione, dall'elenco scritto dall'installer (e dai nomi, se era uno zip)"""
    try:
        with open(os.path.join(p, SEGNO), encoding='utf-8') as fh: d = json.load(fh)
        ff = {str(f).lower() for f in d.get('file') or []}
    except (OSError, ValueError, AttributeError): ff = set()
    return lambda r: r.lower() in ff or r.split('/')[0] in NOSTRE or '/' not in r and r.lower().endswith(('.py', '.bat', '.pyc')) or r in (SEGNO, '.in_corso')


def riporta(x):
    v, n = os.path.join(x, 'programma'), os.path.join(x, '.nuovo'); sys.path.insert(0, n); import aggiorna
    aggiorna.dico = lambda *a: None; mio = _nostri(v); c = 0; ore = time.time()
    for d, dd, ff in os.walk(v):
        rel = os.path.relpath(d, v).replace(os.sep, '/'); rel = '' if rel == '.' else rel + '/'
        dd[:] = [q for q in dd if not (rel == '' and q in ('python', '__pycache__'))]
        for f in ff:
            r = rel + f; b = os.path.join(n, *r.split('/'))
            suo = aggiorna._mio(x, 'programma/' + r) if os.path.exists(b) else not (mio(r) and r.split('/')[0] not in ('sane', 'sane_extra', 'temi'))
            if suo and r not in (SEGNO, '.in_corso'): _lega(os.path.join(d, f), b); c += 1
    try: aggiorna._porta_librerie(os.path.join(v, 'python'), os.path.join(n, 'python'))
    except OSError as e: print('librerie:', e)
    print(f'{c} file in {time.time() - ore:.1f} s'); return 0


def archivio(x, dove):
    p = os.path.join(x, 'cartella_archivio.txt')
    if os.path.exists(p) and open(p, encoding='utf-8').read().strip() or any(os.path.isdir(os.path.join(x, d)) for d in ('SCANS', 'SCANSIONI')): return 0
    dove = os.path.expandvars(dove); os.makedirs(dove, exist_ok=True)
    with open(p, 'w', encoding='utf-8') as fh: fh.write(dove)
    return 0


def elenco(x):
    """scritto quando tutto e' al suo posto: i file di serie di questa versione"""
    p = os.path.join(x, '.nuovo'); o = []
    for d, dd, ff in os.walk(p):
        rel = os.path.relpath(d, p).replace(os.sep, '/'); rel = '' if rel == '.' else rel + '/'
        if rel == '': dd[:] = [q for q in dd if q != 'python']
        o += [rel + f for f in ff]
    with open(os.path.join(p, SEGNO), 'w', encoding='utf-8') as fh: json.dump({'file': sorted(o)}, fh)
    return 0


def togli(x):
    p = os.path.join(x, 'programma'); mio = _nostri(p)
    for d, dd, ff in os.walk(p, topdown=False):
        rel = os.path.relpath(d, p).replace(os.sep, '/'); rel = '' if rel == '.' else rel + '/'
        if rel.startswith('python/'): continue                       # il Python che sta girando: lo toglie l'installer
        for f in ff:
            if mio(rel + f):
                try: os.remove(os.path.join(d, f))
                except OSError: pass
        if rel:
            try: os.rmdir(d)
            except OSError: pass
    with open(os.path.join(p, SEGNO), 'w', encoding='utf-8') as fh: fh.write('{}')          # reinstallando qui SCN riconosce la sua cartella e riprende i dati
    return 0


if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) < 2 or a[0] not in ('aperto', 'chiudi', 'riporta', 'archivio', 'elenco', 'togli'): print(__doc__); sys.exit(9)
    try: sys.exit(globals()[a[0]](*a[1:]))
    except Exception as e: print(f'{type(e).__name__}: {e}'); sys.exit(8)
