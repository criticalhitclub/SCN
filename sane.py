"""SCN - driver universali SANE (Scanner Access Now Easy) dentro l'app, anche su Windows.

Perche': tanti scanner vecchi (Nikon Coolscan, Epson Perfection, Canon LiDE, Plustek OpticFilm...) non hanno piu'
un driver per Windows 10/11. SANE e' il progetto open source che li fa funzionare da decenni su Linux; qui usiamo la
sua versione per Windows compilata dal progetto MSYS2 (SANE 1.4, ~60 driver: epson2, coolscan2/3, genesys, gt68xx...).

Come si usa nell'app:
  - la cartella sane\\ (scanimage.exe + librerie + driver + configurazioni) e' nel pacchetto: e' gia' installata.
    Se manca (installazione vecchia) la scarica da sola una volta da MSYS2 (repo ufficiale) con ensure().
  - se Windows non ha un driver per lo scanner collegato e SANE lo conosce, l'app lo propone da sola
    (usb_candidates); per gli scanner USB serve il driver generico WinUSB di Microsoft (gia' dentro Windows):
    l'app spiega come assegnarlo in Gestione dispositivi, si annulla da li'.
  - la scansione passa da scanimage.exe in un processo separato (come il ponte TWAIN): se un driver si pianta
    l'app non si blocca.
SANE e' GPL: i sorgenti sono su sane-project.org e su MSYS2 (vedi LICENZE)."""
import os, re, io, sys, json, time, shutil, hashlib, tarfile, subprocess, threading, traceback, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, 'sane')
BIN = os.path.join(DIR, 'bin')
ETC = os.path.join(DIR, 'etc', 'sane.d')
EXE = os.path.join(BIN, 'scanimage.exe')
DEVICES = os.path.join(DIR, 'devices.json')
MANIFEST = os.path.join(DIR, 'manifest.json')
LOGF = os.path.join(HERE, 'sane_log.txt')
# (3.77) DRIVER AGGIUNTIVI: i driver SANE che MSYS2 non distribuisce per Windows (Canon PIXMA, Avision, Epson/Agfa SnapScan,
# PIE/Reflecta pellicola, Plustek, UMAX, Mustek, HP vecchi...), compilati per SCN dai sorgenti ufficiali 1.4.0. Stanno in un
# insieme a parte (sane_extra\, con il suo scanimage): se uno di questi si pianta, i driver di sempre non ne risentono.
# Tutti SPERIMENTALI: compilano su Windows ma non sono mai stati provati con uno scanner vero.
XDIR = os.path.join(HERE, 'sane_extra')
XBIN = os.path.join(XDIR, 'bin')
XETC = os.path.join(XDIR, 'etc', 'sane.d')
XEXE = os.path.join(XBIN, 'scanimage.exe')
XMANIFEST = os.path.join(XDIR, 'manifest.json')
NOWIN = 0x08000000 if os.name == 'nt' else 0
# (4.0) LINUX E MAC: li' SANE e' di casa. SCN non porta i suoi driver: usa lo scanimage del sistema
# (Linux: pacchetto sane-utils / sane-backends · macOS: brew install sane-backends). Stessi comandi, stessi 2.073 modelli,
# e niente scambio di driver USB come su Windows. I driver "aggiuntivi" di sane_extra\ sono solo per Windows.
SYS = os.name != 'nt'
SYS_EXE = (shutil.which('scanimage') or next((x for x in ('/opt/homebrew/bin/scanimage', '/usr/local/bin/scanimage', '/usr/bin/scanimage')
                                               if os.path.exists(x)), None)) if SYS else None

MIRROR = 'https://mirror.msys2.org/mingw/ucrt64/'
DB = MIRROR + 'ucrt64.db'
ROOT_PKG = 'mingw-w64-ucrt-x86_64-sane'
SKIP = ('poppler', 'cairo', 'glib2', 'gtk', 'python', 'qt', 'gcc-libgfortran', 'tcl', 'tk')   # non servono a scanimage
SYSTEM_DLLS = None                                     # dll di Windows: si cercano in System32

STATE = {'phase': 'off', 'detail': '', 'error': ''}
_LOCK = threading.Lock()


def log(m):
    try:
        with open(LOGF, 'a', encoding='utf-8') as f: f.write(time.strftime('%Y-%m-%d %H:%M:%S  ') + str(m) + '\n')
    except Exception:
        pass


def available():
    return bool(SYS_EXE) if SYS else os.path.exists(EXE)


def extra_available():
    return False if SYS else os.path.exists(XEXE)


_XB = {}

def extra_backends():
    """nomi dei driver aggiuntivi (sperimentali), dal manifest di sane_extra"""
    if 'b' not in _XB:
        try: _XB['b'] = frozenset(b.lower() for b in json.load(open(XMANIFEST, encoding='utf-8')).get('backends', []))
        except Exception: _XB['b'] = frozenset()
    return _XB['b'] if extra_available() else frozenset()


def is_extra(dev):
    """il dispositivo ('pixma:libusb:001:004') va con i driver aggiuntivi?"""
    return str(dev or '').split(':', 1)[0].lower() in extra_backends()


# ----------------------------------------------------------------------------- installazione (una volta)
def _get(url, timeout=120):
    req = urllib.request.Request(url, headers={'User-Agent': 'SCN-scanner'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _decompress(data):
    """tar.zst / tar.gz / tar.xz -> bytes del tar"""
    if data[:4] == b'\x28\xb5\x2f\xfd':
        import zstandard
        return zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data)).read()
    if data[:2] == b'\x1f\x8b':
        import gzip; return gzip.decompress(data)
    if data[:6] == b'\xfd7zXZ\x00':
        import lzma; return lzma.decompress(data)
    return data


def _strip_ver(dep):
    return re.split(r'[<>=]', dep, 1)[0].strip()


def _parse_db(raw):
    """repo pacman -> {nome: {'file':..., 'deps': [...]}} + chi 'fornisce' cosa"""
    pk, prov = {}, {}
    with tarfile.open(fileobj=io.BytesIO(_decompress(raw)), mode='r:') as t:
        for m in t:
            if not m.name.endswith('/desc'): continue
            txt = t.extractfile(m).read().decode('utf-8', 'replace')
            sec, cur = {}, None
            for line in txt.splitlines():
                if line.startswith('%') and line.endswith('%'): cur = line.strip('%'); sec[cur] = []
                elif cur and line: sec[cur].append(line)
            name = (sec.get('NAME') or [''])[0]
            if not name: continue
            pk[name] = {'file': (sec.get('FILENAME') or [''])[0], 'deps': [_strip_ver(d) for d in sec.get('DEPENDS', [])],
                        'version': (sec.get('VERSION') or [''])[0], 'sha256': (sec.get('SHA256SUM') or [''])[0].lower(),
                        'size': int((sec.get('CSIZE') or ['0'])[0] or 0)}
            for p in sec.get('PROVIDES', []): prov.setdefault(_strip_ver(p), name)
    return pk, prov


def _closure(pk, prov):
    want, todo = [], [ROOT_PKG]
    while todo:
        n = todo.pop()
        n = n if n in pk else prov.get(n, n)
        if n in want or n not in pk: continue
        if any(s in n for s in SKIP) and n != ROOT_PKG: continue
        want.append(n); todo += pk[n]['deps']
    return want


def pe_imports(path):
    """nomi delle DLL importate da un .exe/.dll (lettura minima del formato PE, niente dipendenze)"""
    import struct
    with open(path, 'rb') as f: d = f.read()
    if d[:2] != b'MZ': return []
    pe = struct.unpack_from('<I', d, 0x3c)[0]
    if d[pe:pe + 4] != b'PE\0\0': return []
    nsec = struct.unpack_from('<H', d, pe + 6)[0]; optsz = struct.unpack_from('<H', d, pe + 20)[0]
    opt = pe + 24; magic = struct.unpack_from('<H', d, opt)[0]
    dd = opt + (112 if magic == 0x20b else 96)
    imp_rva = struct.unpack_from('<I', d, dd + 8)[0]
    secs = []
    for i in range(nsec):
        s = opt + optsz + 40 * i
        vsize, va, rsize, raw = struct.unpack_from('<IIII', d, s + 8)
        secs.append((va, max(vsize, rsize), raw))
    def off(rva):
        for va, sz, raw in secs:
            if va <= rva < va + sz: return rva - va + raw
        return None
    out = []; p = off(imp_rva) if imp_rva else None
    while p is not None and p + 20 <= len(d):
        name_rva = struct.unpack_from('<I', d, p + 12)[0]
        if name_rva == 0: break
        q = off(name_rva)
        if q is None: break
        out.append(d[q:d.index(b'\0', q)].decode('ascii', 'replace'))
        p += 20
    return out


def _system_has(dll):
    sysdir = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32')
    n = dll.lower()
    return n.startswith(('api-ms-', 'ext-ms-')) or os.path.exists(os.path.join(sysdir, dll))


def ensure(logf=log, force=False):
    """Mette SANE in sane\\ se non c'e' (scarica i pacchetti ufficiali MSYS2). -> True se pronto."""
    if available() and not force: return True
    if SYS:                                           # niente da scaricare: SANE si installa dal sistema
        STATE.update(phase='off', detail='', error='SANE not found: install sane-utils (Linux) or sane-backends (macOS, with Homebrew)')
        return False
    with _LOCK:
        if available() and not force: return True
        STATE.update(phase='installing', detail='downloading SANE (universal drivers)…', error='')
        tmp = os.path.join(HERE, 'modelli', '_sane_tmp')
        try:
            shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp, exist_ok=True)
            pk, prov = _parse_db(_get(DB))
            names = _closure(pk, prov)
            logf(f'SANE: {len(names)} pacchetti da MSYS2 ({pk[ROOT_PKG]["version"]})')
            stage = os.path.join(tmp, 'stage')
            for i, n in enumerate(names, 1):
                STATE['detail'] = f'downloading SANE {i}/{len(names)}…'
                blob = _get(MIRROR + pk[n]['file'], timeout=300)
                # (5.31) il pacchetto deve essere quello descritto dall'indice di MSYS2: misura e impronta SHA-256
                if pk[n].get('size') and len(blob) != pk[n]['size']: raise RuntimeError(f'{n}: download incomplete')
                if not pk[n].get('sha256') or hashlib.sha256(blob).hexdigest() != pk[n]['sha256']:
                    raise RuntimeError(f'{n}: the downloaded package does not match the MSYS2 index (SHA-256)')
                raw = _decompress(blob)
                with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as t:
                    for m in t:
                        nm = m.name.replace('\\', '/')
                        if not m.isfile() or not nm.startswith('ucrt64/'): continue
                        rel = nm[len('ucrt64/'):]
                        if not (rel.startswith('bin/') and rel.lower().endswith(('.dll', '.exe'))
                                or rel.startswith('lib/bin/') and rel.lower().endswith('.dll')
                                or rel.startswith('etc/sane.d/')
                                or rel.startswith('share/licenses/')): continue
                        dst = os.path.normpath(os.path.join(stage, rel))
                        if not dst.startswith(os.path.normpath(stage) + os.sep): continue      # niente percorsi strani
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        with t.extractfile(m) as src, open(dst, 'wb') as out: shutil.copyfileobj(src, out)
            # tengo SOLO quello che serve davvero: scanimage + i driver + le DLL che importano (a catena)
            pool = {}
            for sub in ('bin', os.path.join('lib', 'bin')):
                d = os.path.join(stage, sub)
                for f in os.listdir(d) if os.path.isdir(d) else []:
                    pool.setdefault(f.lower(), os.path.join(d, f))
            start = ['scanimage.exe', 'sane-find-scanner.exe', 'libsane-1.dll'] + [f for f in pool if f.startswith('libsane-') and f != 'libsane-1.dll']
            need, todo, missing = set(), [s for s in start if s in pool], set()
            while todo:
                f = todo.pop()
                if f in need: continue
                need.add(f)
                for imp in pe_imports(pool[f]):
                    k = imp.lower()
                    if k in pool: todo.append(k)
                    elif not _system_has(imp): missing.add(imp)
            new = DIR + '_new'
            shutil.rmtree(new, ignore_errors=True)
            os.makedirs(os.path.join(new, 'bin'), exist_ok=True)
            for f in sorted(need): shutil.copy2(pool[f], os.path.join(new, 'bin', os.path.basename(pool[f])))
            shutil.copytree(os.path.join(stage, 'etc', 'sane.d'), os.path.join(new, 'etc', 'sane.d'))
            lic = os.path.join(stage, 'share', 'licenses')
            if os.path.isdir(lic): shutil.copytree(lic, os.path.join(new, 'licenze'))
            if os.path.exists(DEVICES): shutil.copy2(DEVICES, os.path.join(new, 'devices.json'))
            man = {'sane': pk[ROOT_PKG]['version'], 'packages': {n: pk[n]['version'] for n in names}, 'files': sorted(need),
                   'missing': sorted(missing), 'source': MIRROR, 'date': time.strftime('%Y-%m-%d')}
            json.dump(man, open(os.path.join(new, 'manifest.json'), 'w', encoding='utf-8'), indent=1)
            if os.path.isdir(DIR):
                old = os.path.join(HERE, '_vecchi', 'sane_' + time.strftime('%Y%m%d_%H%M%S'))
                os.makedirs(os.path.dirname(old), exist_ok=True); shutil.move(DIR, old)
            os.replace(new, DIR)
            logf(f'SANE pronto: {len(need)} file, driver: {sum(1 for f in need if f.startswith("libsane-"))}'
                 + (f' · DLL mancanti: {", ".join(sorted(missing))}' if missing else ''))
            STATE.update(phase='ready', detail='')
            return True
        except Exception as e:
            logf('SANE: installazione non riuscita: ' + traceback.format_exc()[-800:])
            STATE.update(phase='error', detail='', error=str(e)[:200])
            return False
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ----------------------------------------------------------------------------- scanimage
def _env(extra=False):
    if SYS: return dict(os.environ)                  # SANE del sistema: la sua configurazione, i suoi driver
    b, etc = (XBIN, XETC) if extra else (BIN, ETC)
    e = dict(os.environ)
    e['SANE_CONFIG_DIR'] = etc
    e['LD_LIBRARY_PATH'] = b                         # dove il "dll" di SANE cerca i driver
    e['PATH'] = b + os.pathsep + e.get('PATH', '')
    return e


def _run(args, timeout=60, extra=False, ferma=False):
    if not (extra_available() if extra else available()): raise RuntimeError('SANE is not installed')
    exe, b = (SYS_EXE, None) if SYS else (XEXE, XBIN) if extra else (EXE, BIN)
    if ferma and os.name != 'nt':                             # (5.33) STOP = Ctrl-C: scanimage annulla la passata (sane_cancel) ed esce
        import signal
        from scanners import FERMA
        p = subprocess.Popen([exe] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_env(extra), cwd=b)
        via = FERMA.quando(lambda: p.poll() is None and p.send_signal(signal.SIGINT))
        try: o, e = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired: p.kill(); p.communicate(); raise
        finally: via()
        FERMA.controlla(); return p.returncode, o.decode('utf-8', 'replace'), e.decode('utf-8', 'replace')
    r = subprocess.run([exe] + args, capture_output=True, timeout=timeout, env=_env(extra), creationflags=NOWIN, cwd=b)
    return r.returncode, r.stdout.decode('utf-8', 'replace'), r.stderr.decode('utf-8', 'replace')


_VER = {}

def version():
    """'1.4.0' se scanimage parte davvero su questo PC (controllo una volta), '' se no"""
    if not available(): return ''
    if 'v' in _VER: return _VER['v']
    try:
        rc, out, err = _run(['-V'], 20)
        m = re.search(r'sane-backends\)?\s*([\d.]+)', out + err)
        _VER['v'] = m.group(1) if m else ''
        if not _VER['v']: log('scanimage -V: ' + (out + err)[-300:])
    except Exception as e:
        log(f'scanimage -V: {e}'); _VER['v'] = ''
    return _VER['v']


def n_drivers():
    if SYS:                                           # i driver che il SANE del sistema ha installati
        for d in ('/usr/lib/x86_64-linux-gnu/sane', '/usr/lib/aarch64-linux-gnu/sane', '/usr/lib64/sane', '/usr/lib/sane',
                  '/opt/homebrew/lib/sane', '/usr/local/lib/sane'):
            try:
                n = len({f.split('.')[0] for f in os.listdir(d) if f.startswith('libsane-') and not f.startswith('libsane-dll')})
                if n: return n
            except OSError: pass
        return 0
    try: base = sum(1 for f in os.listdir(BIN) if f.startswith('libsane-') and f not in ('libsane-1.dll', 'libsane-dll-1.dll'))
    except OSError: base = 0
    return base + len(extra_backends())


def extra_check(timeout=90):
    """(3.77) i driver aggiuntivi partono su questo PC? scanimage -V e -L dell'insieme a parte -> testo per il registro"""
    if not extra_available(): return 'driver aggiuntivi: non presenti'
    try:
        rc, out, err = _run(['-V'], 30, extra=True)
        v = (out + err).strip().splitlines()
        v = v[-1] if v else f'uscita {rc}'
        t = time.time()
        rc2, out2, err2 = _run(['-f', '%d\t%v\t%m%n'], timeout, extra=True)
        devs = [l.split('\t')[0] for l in out2.splitlines() if l.strip()]
        msg = (f'driver aggiuntivi ({len(extra_backends())}, sperimentali): {v} · ricerca {time.time() - t:.1f} s, uscita {rc2}, '
               f'trovati: {", ".join(devs) or "nessuno"}')
        if rc2 not in (0, 1) and err2.strip(): msg += ' · ' + err2.strip().splitlines()[-1][:200]
        return msg
    except Exception as e:
        return f'driver aggiuntivi: non partono su questo PC ({e})'


def _discover_one(timeout, extra):
    try:
        rc, out, err = _run(['-f', '%d\t%v\t%m\t%t%n'], timeout, extra=extra)
    except Exception as e:
        log(f'discover{" (aggiuntivi)" if extra else ""}: {e}'); return []
    devs = []
    for line in out.splitlines():
        p = line.split('\t')
        if len(p) >= 4 and p[0].strip():
            d = {'backend': 'sane', 'id': p[0].strip(), 'name': f'{p[1].strip()} {p[2].strip()}'.strip(), 'type': p[3].strip()}
            if extra:
                if not is_extra(d['id']): continue          # solo i driver di questo insieme
                d['sperimentale'] = True
            devs.append(d)
    if err.strip(): log(f'discover{" (aggiuntivi)" if extra else ""} stderr: ' + err.strip()[-500:])
    return devs


def discover(timeout=60):
    """scanner che SANE vede adesso -> [{'backend': 'sane', 'id', 'name', 'type'(, 'sperimentale')}]
    (3.77) i due insiemi (driver di sempre e aggiuntivi) si cercano insieme, ognuno col suo scanimage"""
    sets = [False] * available() + [True] * extra_available()
    if not sets: return []
    if len(sets) == 1: return _discover_one(timeout, sets[0])
    out = {}
    ths = [threading.Thread(target=lambda x=x: out.__setitem__(x, _discover_one(timeout, x)), daemon=True) for x in sets]
    for t in ths: t.start()
    for t in ths: t.join(timeout + 5)
    return out.get(False, []) + out.get(True, [])


_OPT = re.compile(r'^\s+(--?[\w-]+)(?:\[=\(.*?\)\])?\s*(.*?)\s*(?:\[(.*?)\])?\s*$')

def options(dev, source=None, timeout=60):
    """opzioni del driver (scanimage -A) -> {nome: {'values': [...]|None, 'range': (min, max)|None, 'unit', 'default'}}"""
    args = ['-d', dev] + (['--source', source] if source else []) + ['-A']
    rc, out, err = _run(args, timeout, extra=is_extra(dev))
    if rc != 0 and not out: raise RuntimeError((err or 'scanimage -A failed').strip().splitlines()[-1])
    opts = {}
    for line in out.splitlines():
        m = _OPT.match(line)
        if not m or not m.group(1).startswith('-'): continue
        name = m.group(1).lstrip('-'); spec = m.group(2) or ''; dflt = (m.group(3) or '').strip()
        unit = ''; um = re.search(r'(mm|dpi|%|us|bit|pel)\b', spec)
        if um: unit = um.group(1)
        spec_n = re.sub(r'(mm|dpi|%|us|bit|pel)\b', '', spec).strip()
        rng = re.match(r'^(-?[\d.]+)\.\.(-?[\d.]+)', spec_n)
        o = {'unit': unit, 'default': dflt, 'values': None, 'range': None}
        if rng: o['range'] = (float(rng.group(1)), float(rng.group(2)))
        elif '|' in spec_n: o['values'] = [v.strip() for v in spec_n.split('|') if v.strip()]
        elif spec_n: o['values'] = [spec_n]
        opts[name] = o
    return opts


FILM_WORDS = ('transparen', 'tpu', 'film', 'negative', 'positive', 'slide')

def film_source(opts):
    vals = (opts.get('source') or {}).get('values') or []
    pos = [v for v in vals if any(w in v.lower() for w in FILM_WORDS) and 'neg' not in v.lower()]
    anyf = [v for v in vals if any(w in v.lower() for w in FILM_WORDS)]
    return (pos or anyf or [None])[0]


class SaneScanner:
    """Stessa interfaccia degli altri (WIA, TWAIN, eSCL): scan(dpi, x, y, w, h, path, color) in pollici."""
    backend = 'sane'

    def __init__(self, dev, log=print, film=False):
        self.extra = is_extra(dev)                       # (3.77) driver aggiuntivo (sperimentale): il suo scanimage
        if not (extra_available() if self.extra else available()): raise RuntimeError('SANE is not installed')
        self.id = dev; self.log = log; self.film = film
        base = options(dev)
        self.source = film_source(base) if film else None
        if film and not self.source and not base.get('source'):
            self.source = None                            # scanner solo-pellicola (Coolscan): niente da scegliere
        elif film and not self.source:
            raise RuntimeError('this scanner has no film unit in SANE')
        if not film and base.get('source') and base['source'].get('values'):
            fl = [v for v in base['source']['values'] if 'flat' in v.lower() or 'platen' in v.lower()]
            self.source = fl[0] if fl else None
        self.opts = options(dev, self.source) if self.source else base
        self.name = dev
        bx = (self.opts.get('x') or {}).get('range') or (0, 215.9)
        by = (self.opts.get('y') or {}).get('range') or (0, 297.0)
        unit = (self.opts.get('x') or {}).get('unit') or 'mm'
        self.k = 25.4 if unit == 'mm' else float(max(self.resolutions())) if unit == 'pel' else 1.0      # (5.34) Coolscan: in punti della risoluzione massima
        self.bed = (bx[1] / self.k, by[1] / self.k); self.unit_mm = unit == 'mm'

    def resolutions(self):
        r = self.opts.get('resolution') or {}
        if r.get('values'):
            out = []
            for v in r['values']:
                try: out.append(int(float(v)))
                except ValueError: pass
            return sorted(out) or [300]
        lo, hi = r.get('range') or (75, 1200)
        std = [75, 100, 150, 200, 240, 300, 400, 600, 800, 1200, 1600, 2400, 3200, 4000, 4800, 6400]
        return [d for d in std if lo <= d <= hi] or [int(hi)]

    def _snap(self, dpi):
        rs = self.resolutions(); up = [r for r in rs if r >= dpi]
        return min(up) if up else max(rs)

    # --- (5.33) ALIMENTATORE con SANE (Epson DS, Fujitsu, Canon DR, multifunzione su Linux e Mac): scanimage --batch, un file per pagina
    def _sorg_fogli(self):
        """-> (sorgente per un lato, argomenti per fronte/retro o None)"""
        vv = (options(self.id).get('source') or {}).get('values') or []
        adf = [v for v in vv if any(w in v.lower() for w in ('adf', 'feeder', 'document'))]
        uno = [v for v in adf if 'duplex' not in v.lower() and 'back' not in v.lower()]; due = [v for v in adf if 'duplex' in v.lower()]
        s = (uno or due or [None])[0]
        if s is None: return None, None
        if due: return s, ['--source', due[0]]
        o = options(self.id, s); m = [v for v in ((o.get('adf-mode') or {}).get('values') or []) if v.lower() == 'duplex']
        if m: return s, ['--source', s, '--adf-mode', m[0]]
        return s, ['--source', s, '--duplex=yes'] if 'duplex' in o else None

    def feeder_info(self):
        s, d = self._sorg_fogli(); return {'feeder': s is not None, 'duplex': d is not None}

    def scan_feeder(self, dpi, out_prefix, color=True, duplex=False, max_pages=None):
        import glob
        from scanners import ScannerNeedsUser
        s, due = self._sorg_fogli()
        if s is None: raise ScannerNeedsUser('no_feeder', 'This scanner has no document feeder (ADF): place the pages on the glass instead.')
        self.opts = options(self.id, s); real = self.dpi_fogli = self._snap(dpi)
        mode = next((m for m in ((self.opts.get('mode') or {}).get('values') or []) if m.lower().startswith('color' if color else 'gray')), None)
        dup = bool(duplex and due)
        args = ['-d', self.id] + (due if dup else ['--source', s]) + (['--mode', mode] if mode else []) + ['--resolution', str(real), '--format=tiff',
                f'--batch={out_prefix.replace("%", "%%")}_%03d.tif'] + ([f'--batch-count={int(max_pages)}'] if max_pages else [])
        self.log('SANE: scanimage ' + ' '.join(args[2:]))
        rc, out, err = _run(args, timeout=3600, extra=self.extra, ferma=True)
        ff = sorted(f for f in glob.glob(glob.escape(out_prefix) + '_[0-9]*.tif') if os.path.getsize(f))
        m = ((err or out).strip().splitlines() or [f'scanimage exit {rc}']); testo = ' '.join(m).lower()
        guai = next((x for x in (('jam', 'jam', 'Paper jam in the scanner: open it, remove the paper and try again.'), ('cover', 'cover_open', 'The scanner lid or cover is open: close it and try again.'),
                                 ('out of documents', 'no_paper', 'The document feeder is empty: load the pages and try again.')) if x[0] in testo), None)
        if guai and (guai[1] != 'no_paper' or not ff): raise ScannerNeedsUser(guai[1], guai[2])
        if not ff:
            if 'busy' in testo: raise BusyError(m[-1])
            raise RuntimeError('SANE: ' + m[-1])
        if rc not in (0, 7): raise RuntimeError('SANE: ' + m[-1])
        return {'pages': ff, 'dpi': real, 'duplex': dup, 'name': self.name, 'id': self.id, 'backend': 'sane'}

    def scan(self, dpi, x_in, y_in, w_in, h_in, path, color=True):
        import numpy as np, cv2
        bw, bh = self.bed
        if w_in <= 0 or h_in <= 0: x_in, y_in, w_in, h_in = 0.0, 0.0, bw, bh
        x_in = max(0.0, min(x_in, bw - 0.05)); y_in = max(0.0, min(y_in, bh - 0.05))
        w_in = min(w_in, bw - x_in); h_in = min(h_in, bh - y_in)
        real = self._snap(dpi)
        k = self.k
        modes = (self.opts.get('mode') or {}).get('values') or []
        want = 'Color' if color else 'Gray'
        mode = next((m for m in modes if m.lower().startswith(want.lower())), None)
        deep = self._bit() if self.film else None
        tif = path if path.lower().endswith(('.tif', '.tiff')) else path + '.sane.tif'
        ft = [v for v in ((self.opts.get('film-type') or {}).get('values') or []) if v.lower().startswith('positive')]
        args = ['-d', self.id] + (['--source', self.source] if self.source else []) + (['--mode', mode] if mode else []) \
               + (['--film-type', ft[0]] if (self.film and ft) else []) \
               + (['--depth', deep] if deep else []) + (['--autofocus=yes'] if self.film and self._c('autofocus') else []) + ['--resolution', str(real), '--format=tiff',
               '-l', f'{x_in * k:.2f}', '-t', f'{y_in * k:.2f}', '-x', f'{w_in * k:.2f}', '-y', f'{h_in * k:.2f}', '-o', tif]
        self.log(('SANE (driver aggiuntivo, sperimentale)' if self.extra else 'SANE') + ': scanimage ' + ' '.join(args[2:]))
        if os.path.exists(tif): os.remove(tif)
        rc, out, err = _run(args, timeout=1800, extra=self.extra, ferma=True)
        if rc != 0 or not os.path.exists(tif) or os.path.getsize(tif) == 0:
            msg = (err or out or f'scanimage exit {rc}').strip().splitlines()
            m = msg[-1] if msg else f'scanimage exit {rc}'
            if 'busy' in m.lower(): raise BusyError(m)
            raise RuntimeError('SANE: ' + m)
        if tif != path:
            img = cv2.imdecode(np.fromfile(tif, np.uint8), cv2.IMREAD_UNCHANGED)
            if img is None: raise RuntimeError('SANE: unreadable image')
            if img.dtype != np.uint8: img = (img / 257).astype(np.uint8)
            if img.ndim == 2: img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
            cv2.imencode('.png', img)[1].tofile(path)
            os.remove(tif)
        return {'dpi': real, 'bed': [bw, bh], 'name': self.name, 'id': self.id, 'backend': 'sane',
                'area': [x_in, y_in, w_in, h_in], 'resolutions': self.resolutions(), 'res_max': max(self.resolutions()), 'source': self.source or ''}


    # --- (5.34) SCANNER PER PELLICOLA COL CARICATORE (Nikon Coolscan: LS-30, 2000, 40, 4000, 50, 5000, 8000). Il driver dice da solo che cosa
    # c'e' montato: "frame" con piu' di un numero = strisce o rullino (SA-21, SA-30); "load" acceso = diapositive (SF-200, SF-210 o il
    # telaietto singolo). Si rilegge ogni volta: gli adattatori si cambiano a macchina accesa.
    def _c(self, nome):
        """l'opzione c'e' ed e' accesa in questo momento"""
        o = self.opts.get(nome); return o is not None and o.get('default') != 'inactive'

    def _bit(self):
        """i bit per canale piu' alti (10, 12, 14 o 16: il file e' sempre a 16), None se il driver ne ha solo 8"""
        v = [int(float(x)) for x in (self.opts.get('depth') or {}).get('values') or [] if re.fullmatch(r'[\d.]+', x)]
        return str(max(v)) if v and max(v) > 8 else None

    def caricatore(self):
        """-> {'tipo': 'striscia'|'diapo'|None, 'n', 'passo' (pollici da un fotogramma al successivo), 'alto', 'largo', 'ir', 'campioni', 'espelle'}"""
        n = int(((self.opts.get('frame') or {}).get('range') or (1, 1))[1]) if self._c('frame') else 1; mx = max(self.resolutions())
        t = None if not self.id.startswith('coolscan') else 'striscia' if n > 1 else 'diapo' if self._c('load') else None       # solo i Nikon: altri driver usano gli stessi nomi per altro
        return dict(tipo=t, n=n, passo=(int(mx * 1.5) + 1) / mx, alto=self.bed[1], largo=self.bed[0], ir=self._c('infrared') and self.id.startswith('coolscan3'),
                    campioni=int((self.opts['samples-per-scan'].get('range') or (1, 1))[1]) if self._c('samples-per-scan') else 1, espelle=self._c('eject'))

    def fotogramma(self, dpi, path, n=1, sub=0.0, area=None, ir=False, campioni=1, fuoco=True, carica=False):
        """un fotogramma: n = quale, sub = di quanto spostarsi lungo la pellicola (pollici), area = (x, y, w, h) in pollici dentro il
        fotogramma. carica: diapositiva; se nello scanner non c'e' niente si carica la prossima (cosi' riprovare non ne salta nessuna)"""
        from scanners import ScannerNeedsUser
        bw, bh = self.bed; x, y, w, h = area or (0.0, 0.0, bw, bh); real = self._snap(dpi); k = self.k
        x, y = max(0.0, min(x, bw - .05)), max(0.0, min(y, bh - .05)); w, h = min(w, bw - x), min(h, bh - y); bit = self._bit(); ir = bool(ir and bit and self._c('infrared'))
        base = ['-d', self.id] + (['--depth', bit] if bit else []) + ['--resolution', str(real)] + ([f'--infrared={"yes" if ir else "no"}'] if self._c('infrared') else []) \
            + ([f'--samples-per-scan={int(campioni)}'] if campioni > 1 and self._c('samples-per-scan') else []) + (['--autofocus=yes'] if fuoco and self._c('autofocus') else []) \
            + (['--frame', str(int(n))] if self._c('frame') else []) + (['--subframe', f'{max(0.0, sub) * 25.4:.3f}'] if sub > 0 and self._c('subframe') else [])
        q = lambda v: f'{v * k:.0f}' if k > 25.4 else f'{v * k:.2f}'
        zona = ['-l', q(x), '-t', q(y), '-x', q(w), '-y', q(h), '--format=tiff', '-o', path]; tutto = ''
        for car in ((False, True) if carica else (False,)):
            args = base + (['--autoload=yes'] if car else []) + zona; self.log('SANE: scanimage ' + ' '.join(args[2:]))
            if os.path.exists(path): os.remove(path)
            rc, out, err = _run(args, timeout=1800, extra=self.extra, ferma=True); tutto = (err or out or f'scanimage exit {rc}').strip()
            if rc == 0 and os.path.exists(path) and os.path.getsize(path): break
            if 'out of documents' not in tutto.lower(): break
        else:
            raise ScannerNeedsUser('no_paper', VUOTO_DIAPO if carica else VUOTO_FILM)
        if rc != 0 or not os.path.exists(path) or not os.path.getsize(path):
            m = tutto.splitlines()[-1] if tutto else f'scanimage exit {rc}'
            if 'busy' in m.lower(): raise BusyError(m)
            if 'out of documents' in m.lower(): raise ScannerNeedsUser('no_paper', VUOTO_DIAPO if carica else VUOTO_FILM)
            if 'jam' in m.lower(): raise ScannerNeedsUser('jam', INCEPPATO)
            raise RuntimeError('SANE: ' + m)
        irf = _separa_ir(path, int(w * real + .5), int(h * real + .5)) if ir else None
        return {'dpi': real, 'name': self.name, 'id': self.id, 'backend': 'sane', 'area': [x, y, w, h], 'ir': irf, 'bit': int(bit or 8), 'resolutions': self.resolutions(), 'res_max': max(self.resolutions())}

    def espelli(self):
        if 'eject' not in self.opts: return False
        rc, out, err = _run(['-d', self.id, '--eject', '-n'], timeout=180, extra=self.extra)
        if rc != 0: self.log('SANE: espulsione: ' + (err or out).strip()[-200:])
        return rc == 0


VUOTO_DIAPO = 'There are no slides in the scanner: load them in the feeder and press PREVIEW again.'
VUOTO_FILM = 'There is no film in the scanner: insert it in the adapter and press PREVIEW again.'
INCEPPATO = 'The feeder is jammed: take out the slide or the film that is stuck, then try again. What was already scanned is safe.'


def _separa_ir(path, w0, h0):
    """scanimage non conosce l'immagine a quattro canali del Coolscan (rosso, verde, blu, infrarosso): scrive l'intestazione a tre canali (o nessuna)
    e sotto tutti i dati. Qui diventano due file: la foto (path) e l'infrarosso -> percorso dell'infrarosso, None se i dati sono di tre canali"""
    import numpy as np, film
    with open(path, 'rb') as f: testa = f.read(4096)
    tot = os.path.getsize(path); w = h = off = None; ordine = '<'
    if testa[:4] in (b'II*\0', b'MM\0*'):
        import struct
        ordine = '<' if testa[:2] == b'II' else '>'; p = struct.unpack(ordine + 'I', testa[4:8])[0]; tag = {}
        for i in range(struct.unpack(ordine + 'H', testa[p:p + 2])[0]):
            t, ty, c, v = struct.unpack(ordine + 'HHI4s', testa[p + 2 + i * 12:p + 14 + i * 12]); tag[t] = struct.unpack(ordine + ('H' if ty == 3 else 'I'), v[:2 if ty == 3 else 4])[0]
        w, h, off = tag.get(256), tag.get(257), tag.get(273)
        if not w or not h or off is None or tot - off < w * h * 8: return None
    else:
        off = 0
        for q in sorted(range(max(1, w0 - 4), w0 + 5), key=lambda q: abs(q - w0)):
            if tot % (q * 8) == 0 and abs(tot // (q * 8) - h0) <= 4: w, h = q, tot // (q * 8); break
        if w is None: return None
    a = np.array(np.memmap(path, ordine + 'u2', 'r', off, (h, w, 4))).astype(np.uint16); irf = os.path.splitext(path)[0] + '_ir.tif'
    film.write_tiff(path + '.tmp', a[..., :3]); film.write_tiff(irf, a[..., 3]); os.replace(path + '.tmp', path)
    return irf


class BusyError(RuntimeError):
    pass


# ----------------------------------------------------------------------------- scanner senza driver
def _devices_db():
    p = DEVICES if os.path.exists(DEVICES) else os.path.join(HERE, 'sane', 'devices.json')
    try:
        d = json.load(open(p, encoding='utf-8'))
    except Exception:
        return {}, set()
    by = {}
    for r in d.get('devices', []):
        if r.get('usb'): by.setdefault((r['usb'][0].lower(), r['usb'][1].lower()), []).append(r)
    return by, set(b.lower() for b in (d.get('msys_backends') or [])) | set(extra_backends())


def usb_devices():
    """dispositivi USB collegati -> [{'vid','pid','name','status','problem','service','instance'}] (PowerShell, senza admin)"""
    if os.name != 'nt': return []
    ps = ("Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -like 'USB\\VID_*' } | "
          "ForEach-Object { $s = (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName 'DEVPKEY_Device_Service' -ErrorAction SilentlyContinue).Data; "
          "[pscustomobject]@{i=$_.InstanceId; n=$_.FriendlyName; s=[string]$_.Status; p=$_.Problem; c=$_.Class; v=$s} } | ConvertTo-Json -Compress")
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps], capture_output=True, text=True,
                           timeout=40, creationflags=NOWIN)
        data = json.loads(r.stdout or '[]')
    except Exception as e:
        log(f'usb_devices: {e}'); return []
    if isinstance(data, dict): data = [data]
    out = []
    for d in data:
        m = re.search(r'VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})', d.get('i') or '')
        if not m or '&MI_' in (d.get('i') or '').upper(): continue
        out.append({'vid': m.group(1).lower(), 'pid': m.group(2).lower(), 'name': d.get('n') or '', 'status': d.get('s') or '',
                    'problem': str(d.get('p') or ''), 'service': (d.get('v') or '').lower(), 'class': d.get('c') or '',
                    'instance': d.get('i')})
    return out


def usb_candidates():
    """scanner USB collegati che SANE conosce. stato: 'pronto' (gia' su WinUSB), 'senza_driver', 'driver_originale'"""
    by, msys = _devices_db()
    out = []
    for d in usb_devices():
        rows = by.get((d['vid'], d['pid']))
        if not rows: continue
        ok = [r for r in rows if r['backend'].lower() in msys and r.get('status') not in ('unsupported',)]
        if not ok: continue
        # (3.77) a parita' di scanner, prima i driver di sempre, poi quelli aggiuntivi (sperimentali)
        r = sorted(ok, key=lambda r: (r['backend'].lower() in extra_backends(),
                                      ['complete', 'good', 'basic', 'minimal', 'untested'].index(r['status'])
                                      if r['status'] in ('complete', 'good', 'basic', 'minimal', 'untested') else 9))[0]
        st = 'pronto' if d['service'] == 'winusb' else ('senza_driver' if (d['status'].upper() != 'OK' or not d['service']) else 'driver_originale')
        out.append(dict(d, model=f"{r['mfg']} {r['model']}", backend=r['backend'].lower(), support=r['status'], state=st,
                        sperimentale=r['backend'].lower() in extra_backends()))
    return out


WINUSB_STEPS = ("1) Device Manager opens. 2) Right-click the scanner ({name}) > Update driver > Browse my computer > "
                "Let me pick from a list > Universal Serial Bus devices > WinUsb Device > Next > Yes. "
                "3) Come back to SCN and press RETRY. To undo: right-click it > Uninstall device, then unplug and replug it.")


def open_device_manager():
    if os.name != 'nt': return False                   # (4.17) Gestione dispositivi esiste solo su Windows
    try: subprocess.Popen(['mmc', 'devmgmt.msc'], creationflags=NOWIN)
    except Exception: os.startfile('devmgmt.msc')
    return True


if __name__ == '__main__':                               # prova a mano: python sane.py [install|list|usb|opt DEV]
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'list'
    if cmd == 'install': print(ensure(print, force='--force' in sys.argv))
    elif cmd == 'usb': print(json.dumps(usb_candidates(), indent=1))
    elif cmd == 'opt': print(json.dumps(options(sys.argv[2]), indent=1))
    else: print(json.dumps(discover(), indent=1))
