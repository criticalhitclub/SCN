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


# (5.34) I DIALETTI DI SANE. Su Linux e Mac l'elenco lo fanno i driver installati nel sistema, ognuno a modo suo: webcam, lo stesso
# apparecchio visto da tre driver, nomi con "eSCL" o "Hewlett-Packard" davanti. Nomi e formati ricavati dai sorgenti pubblici di
# sane-backends 1.4, sane-airscan, HPLIP, iscan, utsushi e brscan. prova_sane_dialetti.py li ripassa tutti
NON_SCANNER = {'v4l', 'v4l2', 'gphoto2', 'dc210', 'dc240', 'dc25', 'dmc', 'qcam', 'stv680', 'pnm'}       # webcam, fotocamere, file finti


def _driver(dev):
    """'net:192.168.1.5:epson2:libusb:001:004' -> 'epson2': il driver vero, anche dietro un SANE di rete (saned)"""
    m = re.match(r'net:(?:\[[^\]]*\]|[^:]*):(.+)', dev or '')
    return (m.group(1) if m else dev or '').split(':', 1)[0].lower()


def non_scanner(dev, tipo=''):
    b = _driver(dev); return b in NON_SCANNER or (b != 'test' and any(k in (tipo or '').lower() for k in ('still camera', 'video camera', 'virtual device', 'webcam')))


def _nome(dev, marca, modello, tipo=''):
    """il nome da mostrare. Su Windows com'e' sempre stato; fuori, senza il protocollo al posto della marca e senza la marca due volte"""
    marca, modello = marca.strip(), modello.strip()
    if not SYS: return f'{marca} {modello}'.strip()
    b = _driver(dev); modello = modello.lstrip('*').strip()                       # brother4: "*MFC-L2710DW"
    if b == 'airscan': return f'{modello or "Network scanner"} ({marca})'         # la "marca" qui e' il protocollo: eSCL o WSD
    if b == 'hpaio': marca = 'HP'
    if b in ('hpaio', 'imagescan', 'utsushi') or b.startswith('brother'): modello = modello.replace('_', ' ')
    if b.startswith('brother') and not re.search(r'\d', modello) and re.search(r'\d', tipo): modello = tipo.strip()       # "*Brother", e il modello e' nel tipo
    if marca and modello.lower().startswith(marca.lower()): return modello
    return f'{marca} {modello}'.strip()


# quale tenere quando piu' driver vedono lo stesso apparecchio: prima quelli fatti per quel modello (tutte le risoluzioni, la pellicola),
# poi AirScan, poi i driver dei produttori, poi quelli generici. Gli altri non si perdono: stanno in "doppioni"
def _grado(dev):
    b = _driver(dev)
    if b == 'airscan': return 2 if re.match(r'airscan:e', dev) else 6
    if b == 'escl': return 7
    if b == 'hpaio': return 5
    if b in ('epkowa', 'utsushi', 'imagescan', 'smfp', 'samsung', 'kds_s2000w', 'lexmark_nscan', 'dsseries') or b.startswith('brother'): return 3
    return 9 if b == 'test' else 1


def _dove(d):
    """-> (indirizzi IP, posto sulla presa USB o None) di un dispositivo dell'elenco. 127.0.0.1 e' ipp-usb (un USB travestito): non conta"""
    t = f'{d.get("id") or ""} {d.get("type") or ""}'
    m = re.search(r'libusb:(\d+):(\d+)', t) or re.search(r'bus(\d+);dev(\d+)', t)
    ip = {x for x in re.findall(r'(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])', t) if not x.startswith('127.')}
    return ip, (int(m.group(1)), int(m.group(2))) if m else None


def _uguali(a, b):
    """lo stesso apparecchio visto da due strade? Mai due dello stesso driver (sono due scanner uguali), mai nel dubbio"""
    from scanners import _modelli
    if a.get('backend') == b.get('backend') == 'sane' and _driver(a['id']) == _driver(b['id']) != 'airscan': return False
    (ia, ua), (ib, ub) = _dove(a), _dove(b)
    if ia and ib: return bool(ia & ib)
    if ua and ub: return ua == ub
    if (ia and ub) or (ib and ua) or a.get('id') == b.get('id'): return False
    if _driver(a['id']) == _driver(b['id']) == 'airscan' and a['id'][:9] == b['id'][:9]: return False      # e0 ed e1: due apparecchi
    return bool(_modelli(a.get('name')) & _modelli(b.get('name')))


def unisci(devs):
    """(5.34) solo Linux e Mac: un apparecchio, una riga. Quelle nascoste restano in d['doppioni'], la finestra SCANNER le mostra a
    richiesta. Le righe che non vengono da SANE non si toccano; un driver fatto per il modello non si nasconde dietro uno generico"""
    if not SYS: return devs
    altri = [d for d in devs if d.get('backend') != 'sane' or 'error' in d]
    tenuti = [d for d in altri if d.get('backend') in ('escl', 'ica', 'esclusb') and d.get('id')]
    for d in sorted((d for d in devs if d.get('backend') == 'sane' and 'error' not in d), key=lambda d: _grado(d['id'])):
        chi = next((k for k in tenuti if _uguali(k, d) and (k['backend'] == 'sane' or _grado(d['id']) in (2, 5, 6, 7) or k['backend'] == 'escl' and _grado(d['id']) == 3)), None)
        if chi is None: tenuti.append(d)
        else: chi.setdefault('doppioni', []).append({k: v for k, v in d.items() if k != 'doppioni'})
    sane_ = iter([d for d in tenuti if d['backend'] == 'sane']); fuori = []; messi = False
    for d in devs:                                        # l'ordine di prima: SANE al suo posto, dal migliore al piu' generico
        if d.get('backend') != 'sane' or 'error' in d: fuori.append(d)
        elif not messi: fuori += list(sane_); messi = True
    return fuori


def _discover_one(timeout, extra):
    try:
        rc, out, err = _run(['-f', '%d\t%v\t%m\t%t%n'], timeout, extra=extra)
    except Exception as e:
        log(f'discover{" (aggiuntivi)" if extra else ""}: {e}'); return []
    devs = []; saltati = []
    for line in out.splitlines():
        p = line.split('\t')
        if len(p) >= 4 and p[0].strip():
            if non_scanner(p[0].strip(), p[3]) or 'SPECIFY_DEVICE' in p[0]: saltati.append(p[0].strip().split(':', 1)[0]); continue      # (5.34) webcam, fotocamere
            d = {'backend': 'sane', 'id': p[0].strip(), 'name': _nome(p[0].strip(), p[1], p[2], p[3]), 'type': p[3].strip()}
            if extra:
                if not is_extra(d['id']): continue          # solo i driver di questo insieme
                d['sperimentale'] = True
            devs.append(d)
    if saltati: log('discover: non sono scanner, non li elenco: ' + ', '.join(saltati))
    if err.strip(): log(f'discover{" (aggiuntivi)" if extra else ""} stderr: ' + err.strip()[-500:])
    return devs


def discover(timeout=60):
    """scanner che SANE vede adesso -> [{'backend': 'sane', 'id', 'name', 'type'(, 'sperimentale')}]
    (3.77) i due insiemi (driver di sempre e aggiuntivi) si cercano insieme, ognuno col suo scanimage"""
    sets = [False] * available() + [True] * extra_available()
    if not sets: return []
    if SYS: return sorted(_discover_one(timeout, False), key=lambda d: _grado(d['id']))      # (5.34) senza scelta si usa il primo: che sia il migliore
    if len(sets) == 1: return _discover_one(timeout, sets[0])
    out = {}
    ths = [threading.Thread(target=lambda x=x: out.__setitem__(x, _discover_one(timeout, x)), daemon=True) for x in sets]
    for t in ths: t.start()
    for t in ths: t.join(timeout + 5)
    return out.get(False, []) + out.get(True, [])


_RIGA = re.compile(r'^ {4}(--?)([^\s\[(]+)(.*)$')
_NUM = r'-?\d+(?:\.\d+)?(?:e[+-]?\d+)?'
_INTERVALLO = re.compile(rf'^({_NUM})\.\.({_NUM})(pel|bit|mm|dpi|%|us)?(?:,\.\.\.)?(?:\s*\(in steps of ({_NUM})\))?$')
_ELENCO = re.compile(rf'^({_NUM}(?:\|{_NUM})*)(pel|bit|mm|dpi|%|us)?(?:,\.\.\.)?$')


def leggi_opzioni(testo):
    """(5.34) l'uscita di "scanimage -A" -> {nome: {'values', 'range', 'unit', 'default', 'inattiva', 'auto'}}, come la scrive
    print_option() di scanimage. Le unita' si tolgono solo dai numeri ("24bit Color" e' un nome) e le parentesi quadre dei valori restano
    ("Gray[Error Diffusion]": prima li' si tagliava l'elenco e il colore spariva)"""
    opts = {}
    for line in testo.splitlines():
        m = _RIGA.match(line)
        if not m: continue
        nome, r = m.group(2), m.group(3).rstrip()
        o = {'unit': '', 'default': '', 'values': None, 'range': None, 'inattiva': False, 'auto': False}
        q = re.search(r' \[(inactive|hardware|read-only|advanced)\]$', r)
        if q: r = r[:q.start()]; o['inattiva'] = q.group(1) != 'advanced'
        b = re.match(r'^(?:\[=| )\((?:auto\|)?yes\|no\)\]?(?: \[(.*)\])?$', r)
        if b: o['default'] = b.group(1) or ''; opts[nome] = o; continue
        r = r.strip(); tagli = [x.start() for x in re.finditer(r' \[', r)] if r.endswith(']') else []
        # il valore di adesso e' fra le ultime quadre; se i nomi hanno quadre loro, vale il taglio dove il valore e' uno dell'elenco
        for t in tagli:
            if r[t + 2:-1] in r[:t].split('|'): tagli = [t]; break
        if tagli: o['default'] = r[tagli[-1] + 2:-1].strip(); r = r[:tagli[-1]].strip()
        if r.startswith('auto|'): o['auto'] = True; r = r[5:]
        rng, num = _INTERVALLO.match(r), _ELENCO.match(r)
        if rng: o['range'] = (float(rng.group(1)), float(rng.group(2))); o['unit'] = rng.group(3) or ''
        elif num: o['values'] = num.group(1).split('|'); o['unit'] = num.group(2) or ''
        elif r and not re.match(r'^[<{].*[>}](?:,\.\.\.)?$', r): o['values'] = [v.strip() for v in r.split('|') if v.strip()]
        opts[nome] = o
    return opts


_RUMORE = ('rounded value of', 'warning:', 'ignored request', 'output format is not set', 'scanning page', 'scanning infinity', 'bytes in total', 'batch terminated')

def riga_errore(testo, ripiego=''):
    """(5.34) la riga che dice che cosa e' andato storto: i driver dei produttori scrivono anche altro, prima e dopo"""
    rr = [l.strip() for l in (testo or '').splitlines() if l.strip() and not any(k in l.lower() for k in _RUMORE)]
    sue = [l for l in rr if re.match(r'\S*scanimage(\.exe)?: ', l)]
    return (sue or rr or [ripiego])[-1]


def permessi_linux():
    return ('Linux does not let your user open this scanner. In a terminal run: sudo usermod -aG scanner,lp $USER  then log out and log in again. '
            'If the scanner still does not open, unplug it and plug it back in.')


def errore(msg):
    """(5.34) l'errore di scanimage (messaggi di sane_strstatus) -> l'eccezione che SCN sa trattare"""
    from scanners import ScannerNeedsUser
    m = msg.lower()
    if 'busy' in m: return BusyError(msg)
    for k, cod, t in (('feeder jammed', 'jam', 'Paper jam in the scanner: open it, remove the paper and try again.'),
                      ('cover is open', 'cover_open', 'The scanner lid or cover is open: close it and try again.'),
                      ('out of documents', 'no_paper', 'The document feeder is empty: load the pages and try again.'),
                      ('locked for transport', 'locked', 'The scanner is locked for transport: move its lock switch to the open position, turn it off and on, then try again.')):
        if k in m: return ScannerNeedsUser(cod, t)
    if SYS and ('access to resource has been denied' in m or 'permission denied' in m):
        return ScannerNeedsUser('permission', permessi_linux() if sys.platform.startswith('linux') else
                                'macOS does not let SCN open this scanner: close the other scanning programs, unplug the scanner, plug it back in and try again.')
    return RuntimeError('SANE: ' + msg)


def options(dev, source=None, timeout=60):
    """opzioni del driver (scanimage -A) -> vedi leggi_opzioni"""
    args = ['-d', dev] + (['--source', source] if source else []) + ['-A']
    rc, out, err = _run(args, timeout, extra=is_extra(dev))
    o = leggi_opzioni(out)
    if rc != 0 and not o: raise errore(riga_errore(err or out, 'scanimage -A failed'))
    return o


def _attiva(opts, nome):
    o = opts.get(nome); return o if o and not o['inattiva'] else None


def _valori(opts, nome):
    return (_attiva(opts, nome) or {}).get('values') or []


def modo(valori, color=True):
    """(5.34) il modo giusto fra i nomi di ogni driver: Color, 24bit Color[Fast], 48 bits color, Color (16 bit), RGB, True Gray, 16bit Gray,
    Grayscale, Monochrome... -> il nome com'e', o None se nessuno va bene (allora resta quello del driver). Fra piu' colori quello a 8 bit
    per canale; se manca il colore il grigio, se manca il grigio il colore; il bianco e nero puro solo se c'e' solo quello"""
    def voto(v):
        t = v.lower()
        if any(k in t for k in ('infrared', 'rgbi', 'negative', 'raw', 'thumbnail', 'viewfinder')): return None
        col = 'colo' in t or 'rgb' in t; gri = 'gray' in t or 'grey' in t
        if any(k in t for k in ('halftone', 'dither', 'lineart', 'line art', 'black', 'binary', 'error diffusion')) or t in ('bw', 'mono', 'monochrome') or re.search(r'\(?\b1[ -]?bit', t):
            return 90 + col if not color else 90 - col
        if not (col or gri): return None
        n = [int(x) for x in re.findall(r'\d+', t)]; n = max(n) if n else 0
        return (0 if col == color else 50) + (0 if t in ('color', 'gray') else 4 if n in (0, 8, 24) else 8 if n > 8 else 12) + ('fast' in t)
    vv = [(voto(v), i, v) for i, v in enumerate(valori)]; vv = [x for x in vv if x[0] is not None]
    return min(vv)[2] if vv else None


PIANO = ('document table', 'normal', 'opaque', 'reflective', 'glass')

def piano(opts):
    """la sorgente del vetro, o None = quella che il driver ha gia'. (5.34) anche Document Table, FB, Normal, Reflective, ma solo se
    il driver sta su un'altra (alimentatore, pellicola)"""
    vv = _valori(opts, 'source'); fl = [v for v in vv if 'flat' in v.lower() or 'platen' in v.lower()]
    if fl: return fl[0]
    adesso = (opts.get('source') or {}).get('default') or ''
    alt = [v for v in vv if v.lower() in ('fb',) or any(k in v.lower() for k in PIANO)]
    return alt[0] if alt and adesso not in alt else None


def sorgenti_fogli(vv, adesso=''):
    """-> (sorgente dell'alimentatore a un lato, sorgente fronte/retro), None se non c'e'"""
    adf = [v for v in vv if any(w in v.lower() for w in ('adf', 'feeder', 'duplex')) and 'slide' not in v.lower()]
    due = [v for v in adf if 'duplex' in v.lower()]; uno = [v for v in adf if v not in due and not any(k in v.lower() for k in ('back', 'rear'))]
    s = adesso if adesso in uno else (uno or due or [None])[0]
    d = next((v for v in due if ('central' in v.lower()) == ('central' in (s or '').lower())), due[0] if due else None)
    return s, d


FILM_WORDS = ('transparen', 'tpu', 'film', 'negative', 'positive', 'slide', 'tma', 'xpa')

def film_source(opts):
    vals = [v for v in _valori(opts, 'source') if 'infrared' not in v.lower()]
    pos = [v for v in vals if any(w in v.lower() for w in FILM_WORDS) and 'neg' not in v.lower()]
    anyf = [v for v in vals if any(w in v.lower() for w in FILM_WORDS)]
    return (pos or anyf or [None])[0]


PIXEL = {'lexmark': 600, 'lexmark_x2600': 600, 'ibm': 1200, 'ricoh': 1200}        # (5.34) a quanti dpi contano i pixel della zona, dove non e' il massimo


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
        if not film: self.source = piano(base)
        self.opts = options(dev, self.source) if self.source else base
        self.name = dev
        self.bed = self._vetro()

    def _vetro(self):
        """(5.34) misure del vetro in pollici. La zona puo' essere in mm o in pixel (Coolscan, Lexmark, UMAX: pixel alla risoluzione piu' alta
        del driver); k = unita' per pollice. Senza zona, o con misure impossibili: k None, si legge tutto e si ritaglia dopo"""
        def lato(n, tl, serie):
            o, z = _attiva(self.opts, n) or {}, _attiva(self.opts, tl) or {}
            if not o.get('range'): return None, serie
            ordine = list(self.opts)
            try: z0 = max(0.0, float(z.get('default') or 0)) if z and ordine.index(tl) < ordine.index(n) else 0.0       # scanimage scrive il massimo gia' senza l'origine di adesso
            except ValueError: z0 = 0.0
            return o['unit'] or 'mm', o['range'][1] + z0
        (ux, w), (uy, h) = lato('x', 'l', 215.9), lato('y', 't', 297.0)
        self.k = 25.4 if ux == uy == 'mm' else None; self.unit_mm = self.k is not None
        if ux == uy == 'pel':
            b = _driver(self.id); m = max(self._dichiarate() or [0]); self.k = float(PIXEL.get(b) or (m / 2 if b == 'umax_pp' else m))
            if not (self.k and .3 <= w / self.k <= 20 and .3 <= h / self.k <= 60): self.k = None
        self.origine = bool(_attiva(self.opts, 'l') and _attiva(self.opts, 't'))
        if self.k is not None: return w / self.k, h / self.k
        return (w if ux == 'mm' else 215.9) / 25.4, (h if uy == 'mm' else 297.0) / 25.4

    def _res(self):
        """il nome dell'opzione della risoluzione: alcuni hanno solo x-resolution e y-resolution"""
        return next((n for n in ('resolution', 'x-resolution') if _attiva(self.opts, n)), None)

    def _dichiarate(self):
        r = self.opts.get(self._res() or '') or {}; out = []
        for v in r.get('values') or []:
            try: out.append(int(float(v)))
            except ValueError: pass
        return out or [int(x) for x in r.get('range') or ()]

    def resolutions(self):
        r = self.opts.get(self._res() or '') or {}
        if r.get('values'): return sorted(self._dichiarate()) or [300]
        lo, hi = r.get('range') or (75, 1200)
        std = [75, 100, 150, 200, 240, 300, 400, 600, 800, 1200, 1600, 2400, 3200, 4000, 4800, 6400]
        return [d for d in std if lo <= d <= hi] or [int(hi)]

    def _snap(self, dpi):
        rs = self.resolutions(); up = [r for r in rs if r >= dpi]
        return min(up) if up else max(rs)

    # --- (5.33) ALIMENTATORE con SANE (Epson DS, Fujitsu, Canon DR, multifunzione su Linux e Mac): scanimage --batch, un file per pagina
    def _sorg_fogli(self):
        """-> (sorgente per un lato, argomenti per fronte/retro o None)"""
        base = options(self.id); vv = _valori(base, 'source')
        s, due = sorgenti_fogli(vv, base['source']['default'] if vv else '')
        if s is None:                                     # (5.34) scanner a soli fogli: niente sorgenti, ma le opzioni dell'alimentatore
            if vv or not any(_attiva(base, k) for k in ('feeder-mode', 'adf-mode', 'duplex')): return None, None
            s = ''; o = base
        else:
            if due: return s, ['--source', due]
            o = options(self.id, s)
        so = ['--source', s] if s else []
        m = [v for v in _valori(o, 'adf-mode') if v.lower() == 'duplex']
        if m: return s, so + ['--adf-mode', m[0]]
        return s, so + ['--duplex=yes'] if _attiva(o, 'duplex') else None

    def feeder_info(self):
        s, d = self._sorg_fogli(); return {'feeder': s is not None, 'duplex': d is not None}

    def scan_feeder(self, dpi, out_prefix, color=True, duplex=False, max_pages=None):
        import glob
        from scanners import ScannerNeedsUser
        s, due = self._sorg_fogli()
        if s is None: raise ScannerNeedsUser('no_feeder', 'This scanner has no document feeder (ADF): place the pages on the glass instead.')
        self.opts = options(self.id, s or None); real = self.dpi_fogli = self._snap(dpi)
        mode = modo(_valori(self.opts, 'mode'), color)
        dup = bool(duplex and due)
        solo = ['--duplex=no'] if not dup and (_attiva(self.opts, 'duplex') or {}).get('default') == 'yes' else []       # (5.34) un lato vuol dire un lato
        args = [('d', ['-d', self.id]), ('source', due if dup else (['--source', s] if s else []) + solo), ('mode', ['--mode', mode] if mode else [])] + self._a_dpi(real) \
               + [('format', ['--format=tiff']), ('batch', [f'--batch={out_prefix.replace("%", "%%")}_%03d.tif'] + ([f'--batch-count={int(max_pages)}'] if max_pages else []))]
        rc, out, err = self._passa(args, 3600, lambda: bool(glob.glob(glob.escape(out_prefix) + '_[0-9]*.tif')))
        real = self.dpi_fogli = self._dpi_vera(err, real)
        ff = sorted(f for f in glob.glob(glob.escape(out_prefix) + '_[0-9]*.tif') if os.path.getsize(f))
        m = ((err or out).strip().splitlines() or [f'scanimage exit {rc}']); testo = ' '.join(m).lower()
        guai = next((x for x in (('jam', 'jam', 'Paper jam in the scanner: open it, remove the paper and try again.'), ('cover', 'cover_open', 'The scanner lid or cover is open: close it and try again.'),
                                 ('out of documents', 'no_paper', 'The document feeder is empty: load the pages and try again.')) if x[0] in testo), None)
        if guai and (guai[1] != 'no_paper' or not ff): raise ScannerNeedsUser(guai[1], guai[2])
        if not ff or rc not in (0, 7): raise errore(riga_errore(err or out, m[-1]))
        return {'pages': ff, 'dpi': real, 'duplex': dup, 'name': self.name, 'id': self.id, 'backend': 'sane'}

    def _a_dpi(self, real):
        """gli argomenti della risoluzione, come li vuole questo driver"""
        n = self._res()
        if n != 'x-resolution' and _driver(self.id) not in ('ibm', 'ricoh'): return [('resolution', ['--resolution', str(real)] if n else [])]
        return [(n, ['--' + n, str(real)] if n else []), ('y-resolution', ['--y-resolution', str(real)] if _attiva(self.opts, 'y-resolution') else [])]

    @staticmethod
    def _dpi_vera(err, real):
        """(5.34) il driver ne ha messa un'altra e lo dice ("rounded value of resolution from 240 to 300"): vale la sua"""
        m = re.findall(r'rounded value of (?:x-)?resolution from \S+ to ([\d.]+)', err or '')
        try: return int(float(m[-1])) or real if m else real
        except ValueError: return real

    @staticmethod
    def _dpi_misurata(tif, real, pollici):
        """il driver non fa scegliere la risoluzione: si ricava dai pixel"""
        try:
            from PIL import Image
            with Image.open(tif) as im: v = im.size[0] / pollici
            return min((75, 100, 150, 200, 240, 300, 400, 600, 1200), key=lambda r: abs(r - v)) if 50 < v < 1400 else real
        except Exception: return real

    def _passa(self, args, timeout, fatto):
        """(5.34) lancia scanimage. Se il driver rifiuta un'opzione prima di muovere la testina, si toglie o si corregge quella e si
        richiede: mai la sorgente (uscirebbe un'altra cosa), mai dopo che un'immagine c'e'. Se va al primo colpo e' il comando di sempre"""
        for giro in range(6):
            a = [x for _, v in args for x in v]
            self.log(('SANE (driver aggiuntivo, sperimentale)' if self.extra else 'SANE') + ': scanimage ' + ' '.join(a[2:]))
            rc, out, err = _run(a, timeout=timeout, extra=self.extra, ferma=True)
            if rc == 0 or fatto(): break
            nuovi = self._corretti(args, err)
            if nuovi is None: break
            self.log('SANE: ' + riga_errore(err) + ' · riprovo senza'); args = nuovi
        return rc, out, err

    @staticmethod
    def _corretti(args, err):
        t = err or ''; zona = {'tl-x': 'l', 'tl-y': 't', 'br-x': 'x', 'br-y': 'y', 'width': 'x', 'height': 'y'}
        m = re.search(r'attempted to set inactive option (\S+)', t) or re.search(r'unrecognized option [`\'"]--([\w-]+)', t) \
            or re.search(r'option -- [`\'"]?(\w)\b', t)
        ha = {n for n, v in args if v}
        if m:
            n = zona.get(m.group(1), m.group(1))
            return [(k, [] if k == n else v) for k, v in args] if n in ha & {'mode', 'depth', 'film-type', 'y-resolution'} else None
        m = re.search(r'setting of option --(\S+) failed \(Invalid argument\)', t); n = m and zona.get(m.group(1), m.group(1))
        if n in ha & {'depth', 'film-type', 'y-resolution'}: return [(k, [] if k == n else v) for k, v in args]
        if n in ha & {'x', 'y'}:                                  # un pelo oltre il bordo per l'arrotondamento
            return [(k, [v[0], f'{float(v[1]) - 1:.2f}' if '.' in v[1] else str(int(v[1]) - 8)] if k == n and float(v[1]) > 20 else v) for k, v in args]
        if re.search(r'option --\S+: (illegal separator|bad option value)', t) and any(k in zona.values() and v and '.' in v[1] for k, v in args):
            return [(k, [v[0], str(int(float(v[1])))] if k in zona.values() and v else v) for k, v in args]        # millimetri interi
        return None

    def _ritaglia(self, tif, dpi, x_in, y_in, w_in, h_in):
        """il driver ha letto tutto: si tiene la zona chiesta, sullo stesso file"""
        import numpy as np, cv2
        bw, bh = self.bed
        if x_in <= .01 and y_in <= .01 and w_in >= bw - .01 and h_in >= bh - .01: return
        img = cv2.imdecode(np.fromfile(tif, np.uint8), cv2.IMREAD_UNCHANGED)
        if img is None: raise RuntimeError('SANE: unreadable image')
        c = img[int(y_in * dpi):int((y_in + h_in) * dpi), int(x_in * dpi):int((x_in + w_in) * dpi)]
        if not c.size: raise RuntimeError('SANE: the driver returned an area without the requested one')
        if c.shape == img.shape: return
        cv2.imencode('.tif', c)[1].tofile(tif + '.tmp'); os.replace(tif + '.tmp', tif)

    def scan(self, dpi, x_in, y_in, w_in, h_in, path, color=True):
        import numpy as np, cv2
        bw, bh = self.bed
        if w_in <= 0 or h_in <= 0: x_in, y_in, w_in, h_in = 0.0, 0.0, bw, bh
        x_in = max(0.0, min(x_in, bw - 0.05)); y_in = max(0.0, min(y_in, bh - 0.05))
        w_in = min(w_in, bw - x_in); h_in = min(h_in, bh - y_in)
        real = self._snap(dpi)
        mode = modo(_valori(self.opts, 'mode'), color)
        deep = self.film and '16' in ((self.opts.get('depth') or {}).get('values') or [])       # puo' accendersi solo dopo --mode: non si guarda se e' inattiva
        tif = path if path.lower().endswith(('.tif', '.tiff')) else path + '.sane.tif'
        ft = [v for v in _valori(self.opts, 'film-type') if v.lower().startswith('positive')]
        args = [('d', ['-d', self.id]), ('source', ['--source', self.source] if self.source else []), ('mode', ['--mode', mode] if mode else []),
                ('film-type', ['--film-type', ft[0]] if (self.film and ft) else []), ('depth', ['--depth', '16'] if deep else [])] \
               + self._a_dpi(real) + [('format', ['--format=tiff'])]
        taglia = self.k is None or (not self.origine and (x_in > .01 or y_in > .01))             # (5.34) la zona non si puo' chiedere: si ritaglia dopo
        if not taglia:
            n = (lambda v: f'{v * self.k:.2f}') if self.unit_mm else (lambda v: str(int(round(v * self.k))))
            args += ([('l', ['-l', n(x_in)]), ('t', ['-t', n(y_in)])] if self.origine else []) + [('x', ['-x', n(w_in)]), ('y', ['-y', n(h_in)])]
        args.append(('o', ['-o', tif]))
        if os.path.exists(tif): os.remove(tif)
        rc, out, err = self._passa(args, 1800, lambda: os.path.exists(tif) and os.path.getsize(tif) > 0)
        if rc != 0 or not os.path.exists(tif) or os.path.getsize(tif) == 0: raise errore(riga_errore(err or out, f'scanimage exit {rc}'))
        real = self._dpi_vera(err, real)
        if not self._res(): real = self._dpi_misurata(tif, real, bw if taglia else w_in)
        if taglia: self._ritaglia(tif, real, x_in, y_in, w_in, h_in)
        if tif != path:
            img = cv2.imdecode(np.fromfile(tif, np.uint8), cv2.IMREAD_UNCHANGED)
            if img is None: raise RuntimeError('SANE: unreadable image')
            if img.dtype != np.uint8: img = (img / 257).astype(np.uint8)
            if img.ndim == 2: img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
            cv2.imencode('.png', img)[1].tofile(path)
            os.remove(tif)
        return {'dpi': real, 'bed': [bw, bh], 'name': self.name, 'id': self.id, 'backend': 'sane',
                'area': [x_in, y_in, w_in, h_in], 'resolutions': self.resolutions(), 'res_max': max(self.resolutions()), 'source': self.source or ''}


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
