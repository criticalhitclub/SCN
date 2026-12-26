"""SCN - (5.34) APRI IN PHOTOSHOP (o in un altro programma) E RITORNO.

Il tasto sulla scheda prepara la foto nella cartella "edited" e la apre nel programma scelto in SETTINGS: Photoshop se c'e', se no PhotoCraft, se no il
primo degli altri che si trova. Un PSD coi passaggi di SCN su livelli separati (psd.py) per chi li sa leggere, un TIFF a 16 bit per gli altri.
Quando il programma SALVA, SCN se ne accorge da solo (guarda la cartella una volta al secondo) e aggiorna foto, anteprima, copia a 16 bit e copie di
FOLDER. Vale anche per quello che si salva con SCN chiuso: si vede alla riapertura.

L'originale non si perde: la prima volta la foto e tutto quello che SCN sapeva di lei vanno in "before_edit", e torna() rimette tutto com'era.
La foto tornata da Photoshop e' la base nuova del pannello EDIT: quello che si fa li' va sopra. Riaprendola si riprende lo stesso PSD, coi livelli
aggiunti in Photoshop; se intanto e' cambiata in SCN se ne fa un altro, e quello di prima resta."""
import os, re, sys, glob, json, time, hashlib, shutil, struct, threading, subprocess, traceback, datetime
import numpy as np, cv2
import layout as LY, upath

EST = {'psd': '.psd', 'tiff': '.tif', 'png': '.png'}; LEGGE = ('.psd', '.psb', '.tif', '.tiff', '.png', '.jpg', '.jpeg')
_L = threading.RLock(); _FA = threading.Lock(); _T = [None]
FATTA = [lambda nome, path: None]; DICE = [lambda testo, tipo='ok': None]; ATTENDI = [lambda nome: None]


def _core():
    import core
    return core


def cartella(): return LY.path(_core().OUT, 'edited')
def _prima(): return LY.path(_core().OUT, 'before_edit')
def _file(): return LY.path(_core().OUT, 'edited_index')


# ---------------------------------------------------------------- i programmi
# nome, formato, le regolazioni di Photoshop le capisce, Windows: App Paths e cartelle, Mac, Linux
NOTI = [
    ('Adobe Photoshop', 'psd', True, 'Photoshop.exe', [r'%ProgramFiles%\Adobe\Adobe Photoshop*\Photoshop.exe'], ['Adobe Photoshop*/Adobe Photoshop*.app', 'Adobe Photoshop*.app'], []),
    ('PhotoCraft', 'psd', True, 'photocraft.exe', [r'%ProgramFiles%\PhotoCraft\photocraft.exe', r'%LocalAppData%\Programs\PhotoCraft\photocraft.exe', r'%LocalAppData%\PhotoCraft\photocraft.exe'], ['PhotoCraft.app'], ['photocraft', 'ai.storyteller.photocraft']),
    ('Affinity', 'psd', True, 'Affinity.exe', [r'%ProgramFiles%\Affinity\Affinity\Affinity.exe', r'%LocalAppData%\Microsoft\WindowsApps\Affinity.exe'], ['Affinity.app'], []),
    ('Affinity Photo', 'psd', True, 'Photo.exe', [r'%ProgramFiles%\Affinity\Photo 2\Photo.exe', r'%LocalAppData%\Microsoft\WindowsApps\AffinityPhoto2.exe', r'%ProgramFiles%\Affinity\Photo\Photo.exe'], ['Affinity Photo 2.app', 'Affinity Photo.app'], []),
    ('Pixelmator Pro', 'psd', True, '', [], ['Pixelmator Pro.app'], []),
    ('Photoshop Elements', 'tiff', False, 'PhotoshopElementsEditor.exe', [r'%ProgramFiles%\Adobe\Photoshop Elements*\PhotoshopElementsEditor.exe'], ['Adobe Photoshop Elements*/Adobe Photoshop Elements Editor.app', 'Adobe Photoshop Elements*/Support Files/Adobe Photoshop Elements Editor.app'], []),
    ('Krita', 'psd', False, 'krita.exe', [r'%ProgramFiles%\Krita (x64)\bin\krita.exe'], ['krita.app', 'Krita.app'], ['krita', 'org.kde.krita']),
    ('GIMP', 'psd', False, '', [r'%ProgramFiles%\GIMP 3\bin\gimp-3*.exe', r'%LocalAppData%\Programs\GIMP 3\bin\gimp-3*.exe', r'%ProgramFiles%\GIMP 2\bin\gimp-2*.exe', r'%LocalAppData%\Programs\GIMP 2\bin\gimp-2*.exe'], ['GIMP*.app'], ['gimp', 'org.gimp.GIMP']),
    ('Paint.NET', 'png', False, '', [r'%ProgramFiles%\paint.net\paintdotnet.exe'], [], []),
]
_num = lambda s: [int(x) if x.isdigit() else x.lower() for x in re.split(r'(\d+)', s)]


def _app_paths(exe):
    """dove Windows dice che sta un programma"""
    import winreg
    for rad in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for v in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(rad, r'Software\Microsoft\Windows\CurrentVersion\App Paths' + '\\' + exe, 0, winreg.KEY_READ | v) as k: p = os.path.expandvars(str(winreg.QueryValueEx(k, '')[0]).strip().strip('"'))
                if os.path.isfile(p): return p
            except OSError: pass
    return ''


def dove(app_paths='', win=(), mac=(), linux=()):
    """il percorso di un programma installato, la versione piu' nuova; '' se non c'e'"""
    if os.name == 'nt':
        for g in win:                                           # l'alias di un'app dello Store (WindowsApps) e' un file vuoto che si avvia lo stesso
            t = sorted((f for f in glob.glob(os.path.expandvars(g)) if os.path.lexists(f) and not re.search(r'console', os.path.basename(f), re.I)), key=_num)
            if t: return t[-1]
        return _app_paths(app_paths) if app_paths else ''
    if sys.platform == 'darwin':
        for g in mac:
            t = sorted((f for r in ('/Applications', os.path.expanduser('~/Applications')) for f in glob.glob(os.path.join(r, g)) if os.path.isdir(f) and ('Elements' in g or 'Elements' not in f)), key=_num)
            if t: return t[-1]
        return ''
    for c in linux:
        p = shutil.which(c) or next((q for q in (os.path.join(d, c) for d in ('/var/lib/flatpak/exports/bin', os.path.expanduser('~/.local/share/flatpak/exports/bin'), '/snap/bin')) if os.path.exists(q)), '')
        if p: return p
    return ''


_TROV = [0, []]


def trovati(sicuro=False):
    """come trova(), ma senza rifare la ricerca ogni volta che la pagina si ridisegna"""
    if sicuro or time.time() - _TROV[0] > 60: _TROV[:] = [time.time(), trova()]
    return _TROV[1]


def trova():
    """i programmi conosciuti che ci sono qui, nell'ordine in cui SCN li preferisce -> [dict(nome, path, fmt, nativi)]"""
    o = []
    for nome, fmt, nat, ap, win, mac, lin in NOTI:
        try: p = dove(ap, win, mac, lin)
        except Exception: p = ''
        if p: o.append(dict(nome=nome, path=p, fmt=fmt, nativi=nat))
    return o


def conosce(path):
    """un programma scelto a mano: che cosa sa aprire. Quelli mai visti ricevono un TIFF, che si apre ovunque"""
    q = path.replace('\\', '/').lower(); b = os.path.splitext(os.path.basename(q.rstrip('/')))[0]
    for ch, fmt, nat in (('elements', 'tiff', False), ('photoshop', 'psd', True), ('photocraft', 'psd', True), ('affinity', 'psd', True), ('pixelmator', 'psd', True), ('krita', 'psd', False), ('gimp', 'psd', False), ('paintdotnet', 'png', False)):
        if ch in b or ch == 'affinity' and '/affinity/' in q: return dict(fmt=fmt, nativi=nat)
    return dict(fmt='tiff', nativi=False)


def scelta(stato):
    """il programma da usare: quello scelto in SETTINGS se c'e' ancora, se no il primo che si trova -> dict o None"""
    e = stato.get('editor') if isinstance(stato.get('editor'), dict) else {}; p = e.get('path') or ''; auto = not (p and os.path.exists(p))
    if auto: r = next(iter(trovati()), None)
    else: r = dict(nome=e.get('nome') or os.path.splitext(os.path.basename(p))[0], path=p, **conosce(p))
    if r: r = dict(r, auto=auto, proprio=r['fmt']); r['fmt'] = e['fmt'] if e.get('fmt') in EST else r['fmt']
    return r


def finestra(titolo, tipo, est, dove_=''):
    """la finestra del sistema per scegliere un file (tipo, est: 'Programs', 'exe'); su Mac est='app' sceglie un programma
    -> percorso, '' se si annulla, None se la finestra non c'e'"""
    c = _core(); t = titolo.replace("'", '').replace('"', '')
    try:
        if os.name == 'nt':
            q = lambda x: "'" + str(x).replace("'", "''") + "'"
            ps = ("Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Application]::EnableVisualStyles(); $o = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false; Opacity=0}; $o.Show(); $o.Activate(); "
                  f"$d = New-Object System.Windows.Forms.OpenFileDialog; $d.Title = {q(t)}; $d.Filter = {q(f'{tipo} (*.{est})|*.{est}')}; $d.InitialDirectory = {q(dove_)}; $r = $d.ShowDialog($o); $o.Close(); [Console]::OutputEncoding = [Text.Encoding]::UTF8; "
                  "if ($r -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.FileName }")
            r = subprocess.run(['powershell', '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-Command', ps], capture_output=True, timeout=1800, creationflags=c.NOWIN)
        elif sys.platform == 'darwin': r = subprocess.run(['osascript', '-e', f'POSIX path of (choose application with prompt "{t}" as alias)' if est == 'app' else f'POSIX path of (choose file with prompt "{t}" of type {{"{est}"}})'], capture_output=True, timeout=1800)
        elif shutil.which('zenity'): r = subprocess.run(['zenity', '--file-selection', '--title', t, '--filename', (dove_ or os.path.expanduser('~')).rstrip('/') + '/'], capture_output=True, timeout=1800)
        elif shutil.which('kdialog'): r = subprocess.run(['kdialog', '--getopenfilename', dove_ or os.path.expanduser('~'), '--title', t], capture_output=True, timeout=1800)
        else: return None
        p = r.stdout.decode('utf-8', 'replace').strip().splitlines(); p = p[-1].strip().rstrip('/') if p else ''
        return p if p and os.path.exists(p) and (os.name != 'nt' or p.lower().endswith('.' + est)) else ''
    except Exception: c.log_line('scelta di un file: ' + traceback.format_exc()[-300:]); return None


def scegli_a_mano():
    """il programma che apre le foto, scelto da chi usa SCN"""
    T = 'SCN: choose the program that opens the photos'
    return finestra(T, 'Programs', 'exe', os.environ.get('ProgramFiles', '')) if os.name == 'nt' else finestra(T, '', 'app' if sys.platform == 'darwin' else '', '/usr/bin')


def _ambiente():
    """l'ambiente di SCN senza le cose sue: il Python di SCN non deve finire dentro un altro programma"""
    e = {k: v for k, v in os.environ.items() if not re.match(r'(PYTHON|SCN_|_MEI|QT_|OPENCV)', k)}; qui = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))
    if 'PATH' in e: e['PATH'] = os.pathsep.join(p for p in e['PATH'].split(os.pathsep) if not os.path.normcase(p).startswith(qui))
    if e.pop('LD_LIBRARY_PATH_ORIG', None) is not None: e.pop('LD_LIBRARY_PATH', None)
    return e


def lancia(prog, ff):
    """apre i file nel programma, tutti insieme: se e' gia' aperto li prende lui. Resta aperto anche se SCN si chiude"""
    if sys.platform == 'darwin':
        r = subprocess.run(['open', '-a', prog, *ff], capture_output=True, timeout=60)
        if r.returncode: raise OSError(r.stderr.decode('utf-8', 'replace').strip()[:200] or 'it does not start')
        return
    if os.name != 'nt': subprocess.Popen([prog, *ff], env=_ambiente(), cwd=os.path.expanduser('~'), start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); return
    try: subprocess.Popen([prog, *ff], env=_ambiente(), cwd=os.path.dirname(prog), creationflags=0x8 | 0x200, close_fds=True)
    except OSError as x:
        if getattr(x, 'winerror', 0) not in (740, 5, 1920): raise          # vuole i permessi di amministratore, o e' un alias dello Store: lo avvia Windows
        os.startfile(prog, 'open', subprocess.list2cmdline(ff))


# ---------------------------------------------------------------- l'elenco: di che foto e' ogni file, e com'era l'ultima volta
def _leggi():
    try:
        with open(_file(), encoding='utf-8') as fh: d = json.load(fh)
    except (OSError, ValueError): d = {}
    d = d if isinstance(d, dict) else {}
    return {k: d[k] if isinstance(d.get(k), dict) else {} for k in ('foto', 'file')}


def _scrivi(d): os.makedirs(os.path.dirname(_file()), exist_ok=True); upath.scrivi_dati(_file(), d, sort_keys=True)
def _come(p): s = os.stat(p); return [s.st_mtime_ns, s.st_size]


def finita(nome):
    """il file della foto finita: il PNG, o il JPG di un fotogramma"""
    c = _core(); return os.path.join(c.film_dir(nome), nome + '.jpg') if c.FILM_NOME.fullmatch(nome) else os.path.join(c.DIR_PRONTE, nome + '.png')


def firma(p):
    """la firma dei PIXEL di un file: i metadati riscritti non la cambiano"""
    try:
        with open(p, 'rb') as fh: b = fh.read()
    except OSError: return ''
    h = hashlib.sha1()
    if b[:4] == b'\x89PNG':
        i = 8
        while i + 12 <= len(b):
            n = struct.unpack('>I', b[i:i + 4])[0]
            if b[i + 4:i + 8] in (b'IHDR', b'IDAT'): h.update(b[i + 8 + n:i + 12 + n])          # il controllo del pezzo basta
            i += 12 + n
    else: h.update(b[max(0, b.find(b'\xff\xda')):])
    return h.hexdigest()[:20]


def di_chi(f):
    """CS_0001.psd, CS_0001 (2).psd, CS_0001 copy.tif -> CS_0001; None se non e' una foto di SCN"""
    import cestino
    s, x = os.path.splitext(f)
    if x.lower() not in LEGGE: return None
    s = re.split(r'[ .(]|-(?=\d+$)', s)[0]; return s if cestino.valido(s) else None


# ---------------------------------------------------------------- andata
def prepara(nome, ed):
    """il file da aprire per questa foto: quello di prima se la foto non e' cambiata in SCN, se no uno nuovo -> percorso"""
    import psd
    c = _core(); fin = finita(nome)
    if not os.path.exists(fin): raise RuntimeError('the photo is not in the archive any more')
    with _L:
        d = _leggi(); v = d['foto'].get(nome) or {}; p = os.path.join(cartella(), v.get('file') or ''); est = EST[ed['fmt']]; sua = firma(fin)
        if v.get('file') and os.path.isfile(p) and v.get('firma') == sua and (v.get('fmt') == ed['fmt'] or d['file'].get(v['file'], {}).get('toccato')): return p
        os.makedirs(cartella(), exist_ok=True); f = nome + est; i = 1
        while os.path.exists(os.path.join(cartella(), f)) and (d['file'].get(f, {}).get('toccato', True) or d['file'][f]['come'] != _come(os.path.join(cartella(), f))): i += 1; f = f'{nome} ({i}){est}'
        dst = os.path.join(cartella(), f); tmp = dst + '.scn_tmp'
    try:
        if ed['fmt'] == 'psd':
            try: fai_psd(nome, tmp, ed.get('nativi', True))
            except psd.Troppo: c.log_line(f'{nome}: troppo grande per un PSD, esce in TIFF'); return prepara(nome, dict(ed, fmt='tiff'))
        else: (c.export_film if c.FILM_NOME.fullmatch(nome) else c.export_file)(fin, tmp, ed['fmt'], 16) if ed['fmt'] == 'tiff' else _png(nome, fin, tmp)
        with _L:
            upath.al_posto(tmp, dst); d = _leggi(); d['foto'][nome] = dict(file=f, firma=sua, fmt=ed['fmt']); d['file'][f] = dict(foto=nome, come=_come(dst), toccato=False); _scrivi(d)
    finally:
        if os.path.exists(tmp): os.remove(tmp)
    return dst


def _png(nome, fin, tmp):
    c = _core()
    if c.FILM_NOME.fullmatch(nome): c.export_film(fin, tmp, 'png')
    else: shutil.copyfile(fin, tmp)


def fai_psd(nome, dst, nativi=True):
    """la foto finita come PSD a livelli. Comanda la foto finita: se i passaggi rifatti non la danno (fatta da una versione di SCN diversa, master di
    un altro taglio) si riprova dagli 8 bit, e se ancora non torna la foto finita va sopra a tutto, intera"""
    import psd, iptc, esperto, queue
    from PIL import Image
    c = _core(); fin = finita(nome); film_ = bool(c.FILM_NOME.fullmatch(nome)); a8 = esperto.a8
    if film_: v = cv2.imdecode(np.fromfile(fin[:-4] + '.tif' if os.path.exists(fin[:-4] + '.tif') else fin, np.uint8), cv2.IMREAD_UNCHANGED); v = v if v.ndim == 3 else cv2.cvtColor(v, cv2.COLOR_GRAY2BGR); vera, al = a8(v[..., :3]), np.full(v.shape[:2], 255, np.uint8)
    else:
        with Image.open(fin) as im: q = np.asarray(im.convert('RGBA'))
        vera, al = q[..., 2::-1], q[..., 3]
    icc = c.colour.read_icc(fin[:-4] + '.tif' if film_ and os.path.exists(fin[:-4] + '.tif') else fin); xmp = (iptc.leggi_file(fin) or '').encode('utf-8'); dentro = al > 250
    for sedici in (True, False):
        coda = queue.Queue(2); basta = [False]; E = []
        def tappa(cosa, r, d):
            while not basta[0]:
                try: coda.put((cosa, r, d), timeout=.5); return
                except queue.Full: pass
            raise InterruptedError
        def fa():
            try: c.rest_strati(nome, tappa, sedici)
            except InterruptedError: pass
            except Exception as x: E.append(x); c.log_line(f'livelli di {nome}: ' + traceback.format_exc()[-400:])
            coda.put(None)
        t = threading.Thread(target=fa, daemon=True); t.start(); g = coda.get()
        if g is None: raise E[0] if E else RuntimeError('no layers')
        base, L = g[1], g[2]; bn = L['gray']; icc = icc if icc and (icc[16:20] == b'GRAY') == bn else c.colour.icc_profile('grigio' if bn else 'srgb')      # senza profilo Photoshop metterebbe il suo
        uno = (lambda r: r[..., :1]) if bn else (lambda r: r); esito = [0.0]
        def passi():
            ora = base
            while True:
                g = coda.get()
                if g is None: break
                ora = g[1]; yield g[0], uno(g[1]), g[2]
            if ora.shape != vera.shape: esito[0] = 1.0; return
            s = np.abs(ora.astype(np.int32) - (vera.astype(np.int32) * 257)).max(2); k = s > (1152 if sedici else 200); q = max(1, int(dentro.sum())); no = float((k & dentro).sum()) / q
            if sedici and float(((s > 400) & dentro).sum()) / q > .1: no = 1.0      # poco diversa, ma dappertutto
            esito[0] = no
            if k.any() and (no <= .02 or not sedici): yield 'resto', uno(np.where(k[..., None], vera.astype(np.uint16) * 257, ora)), None
        try: n = psd.scrivi(dst, uno(base), al, passi(), L['dpi'], icc, xmp, nativi)
        finally: basta[0] = True
        while t.is_alive():
            try: coda.get(timeout=.2)
            except queue.Empty: pass
        if E: raise E[0]
        if base.shape == vera.shape and (esito[0] <= .02 or not sedici): return n
        c.log_line(f'{nome}: il master a 16 bit non da\' la foto finita ({100 * esito[0]:.1f}% dei punti): PSD dagli 8 bit')
    raise RuntimeError('the photo and its original have different sizes')


def apri(nomi, ed):
    """prepara e apre queste foto, dietro le quinte. Un giro alla volta"""
    def fa():
        import ritocco
        with _FA:
            ff = []; male = []
            for i, n in enumerate(nomi):
                DICE[0](f'Preparing {n} for {ed["nome"]}…' if len(nomi) == 1 else f'Preparing {i + 1} of {len(nomi)} photos for {ed["nome"]}…')
                try:
                    ATTENDI[0](n)
                    with ritocco.LAVORO: ff.append(prepara(n, ed))
                except Exception as x: male.append(n); _core().log_line(f'apri {n}: ' + traceback.format_exc()[-500:]); err = str(x)
            if not ff: return DICE[0](f'{male[0]} cannot be opened: {err}', 'err')
            try: lancia(ed['path'], ff)
            except Exception as x: _core().log_line(f'apri con {ed["path"]}: {x}'); return DICE[0](f'{ed["nome"]} does not start: choose another program in SETTINGS.', 'err')
            DICE[0](f'{len(ff)} photo{"s" if len(ff) != 1 else ""} open in {ed["nome"]}. When you save there, the photo changes here too.' + (f' · Not done: {", ".join(male)}: see log.txt' if male else ''), 'warn' if male else 'ok')
    guarda(); t = threading.Thread(target=fa, daemon=True, name='apri-con'); t.start(); return t


# ---------------------------------------------------------------- ritorno
def leggi_immagine(p):
    """la foto salvata dal programma -> dict(img = BGR o grigio, 8 o 16 bit; a = trasparenza o None; icc; dpi)"""
    import psd
    x = os.path.splitext(p)[1].lower()
    if x in ('.psd', '.psb'): return psd.leggi(p)
    from PIL import Image
    c = _core(); Image.MAX_IMAGE_PIXELS = None; m = None
    try:
        with Image.open(p) as im: m, dpi = im.mode, float((im.info.get('dpi') or (0, 0))[0] or 0)
    except Exception: dpi = 0.0                                 # il TIFF a 16 bit RGB Pillow non lo apre: OpenCV si'
    if m in ('CMYK', 'LAB', 'YCbCr') and x not in ('.jpg', '.jpeg') or m in ('CMYK', 'LAB'): raise ValueError(f'the image is in {m} mode: save it in RGB or Grayscale')
    a = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_UNCHANGED)
    if a is None: raise ValueError('the file cannot be read')
    if a.dtype not in (np.uint8, np.uint16): raise ValueError('the image has 32 bits per channel: save it with 8 or 16')
    al = None
    if a.ndim == 3 and a.shape[2] in (2, 4): al = a[..., -1]; al = al if al.dtype == np.uint8 else ((al.astype(np.uint32) + 128) // 257).astype(np.uint8); a = a[..., :-1]
    if a.ndim == 3 and a.shape[2] == 1: a = a[..., 0]
    if x in ('.tif', '.tiff'):
        import film; dpi = film.tiff_dpi(p) or dpi
    return dict(img=np.ascontiguousarray(a), a=al, icc=c.colour.read_icc(p), dpi=dpi)


def _metti_via(nome):
    """la foto com'e' adesso, con tutto quello che SCN sa di lei, prima che cambi. La prima volta in "before_edit", che torna() sa rimettere; dopo,
    quello che SCN ha aggiunto nel frattempo va con le versioni di prima"""
    c = _core(); film_ = c.FILM_NOME.fullmatch(nome); fin = finita(nome); d = _prima(); prima = not os.path.exists(os.path.join(d, nome + '.json')); ora = f'{datetime.datetime.now():%Y%m%d_%H%M%S}'
    suoi = [(os.path.join(c.DIR_ORIG, nome + x), 'o' + x) for x in ('.json', '.png', '.tif', '.jpg', '.rete.png')]
    if prima:
        os.makedirs(d, exist_ok=True); ee = []
        for f, x in [(fin, os.path.splitext(fin)[1])] + ([(fin[:-4] + '.tif', '.tif')] if film_ else [(os.path.join(c.DIR_MASTER, nome + '.tif'), 'm.tif')]) + suoi:
            if os.path.exists(f): c._copia_safe(f, os.path.join(d, nome + ('.' if x[0] != '.' else '') + x)); ee.append(x)
        c._json_safe(os.path.join(d, nome + '.json'), dict(file=ee, quando=ora))        # per ultimo: c'e' solo se c'e' tutto
    elif not film_: os.makedirs(c.DIR_PRIMA, exist_ok=True); shutil.copy2(fin, os.path.join(c.DIR_PRIMA, f'{nome}_{ora}{LY.backup_suffix("manual")}.png'))
    for f, x in suoi:
        if not os.path.exists(f): continue
        if prima: os.remove(f)
        else: os.makedirs(c.DIR_PRIMA, exist_ok=True); os.replace(f, os.path.join(c.DIR_PRIMA, f'{nome}_{ora}_{x}'))


def importa(nome, f):
    """quello che il programma ha salvato diventa la foto finita di SCN: file, copia a 16 bit, profilo colore. I metadati restano quelli di SCN"""
    import film
    from PIL import Image, PngImagePlugin
    c = _core(); p = os.path.join(cartella(), f); n = leggi_immagine(p); g, al = n['img'], n['a']; fin = finita(nome); film_ = bool(c.FILM_NOME.fullmatch(nome)); neutra = lambda z: z.ndim == 2 or int((z.max(2).astype(np.int32) - z.min(2)).max()) <= (2 if z.dtype == np.uint8 else 512)
    if min(g.shape[:2]) < 8: raise ValueError('the image is too small')
    otto = lambda z: z if z.dtype == np.uint8 else ((z.astype(np.uint32) + 128) // 257).astype(np.uint8); rgb = lambda z: z if z.ndim == 2 else z[..., ::-1]
    with c.FILE_LOCK:
        if not os.path.exists(fin): raise RuntimeError('the photo is not in the archive any more')
        if film_:
            tif = fin[:-4] + '.tif'; bn = cv2.imdecode(np.fromfile(fin, np.uint8), cv2.IMREAD_ANYCOLOR).ndim == 2; dpi = n['dpi'] or (film.tiff_dpi(tif) if os.path.exists(tif) else 0) or 300; icc = n['icc'] or c.colour.read_icc(fin)
            if bn and neutra(g): g = g if g.ndim == 2 else cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)
            elif g.ndim == 2 and not bn: g = cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
            icc = icc if g.ndim == 3 and icc and icc[16:20] != b'GRAY' or g.ndim == 2 and icc and icc[16:20] == b'GRAY' else c.colour.icc_profile('grigio' if g.ndim == 2 else 'srgb')
            _metti_via(nome); film.write_tiff(tif, np.ascontiguousarray(rgb(g)), dpi, icc=icc); b = c.colour.jpeg_set_dpi(cv2.imencode('.jpg', otto(g), [cv2.IMWRITE_JPEG_QUALITY, 95])[1], dpi); c._write_safe(fin, c.colour.jpeg_with_icc(b, icc) if icc else b)
        else:
            with Image.open(fin) as o: o.load(); testi = dict(getattr(o, 'text', None) or {}); modo, dpi0, icc0, (W, H) = o.mode, float((o.info.get('dpi') or (300, 300))[0]), o.info.get('icc_profile'), o.size; a0 = np.asarray(o.getchannel('A')) if 'A' in modo else None
            if al is None: al = a0 if a0 is not None and a0.shape == g.shape[:2] else np.full(g.shape[:2], 255, np.uint8)          # spianata nel programma: la forma del ritaglio e' ancora quella
            bn = modo in ('L', 'LA') and neutra(g); dpi = n['dpi'] or dpi0
            if bn: g = g if g.ndim == 2 else cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)
            elif g.ndim == 2: g = cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
            icc = icc0 if bn else n['icc'] if n['icc'] and n['icc'][16:20] == b'RGB ' else icc0 if icc0 and icc0[16:20] == b'RGB ' else c.colour.icc_profile('srgb'); pi = PngImagePlugin.PngInfo()
            for k, v in testi.items(): pi.add_itxt(k, str(v))
            im = Image.fromarray(np.dstack([rgb(otto(g)), al]), 'LA' if bn else 'RGBA'); tmp = upath.accanto(fin); im.save(tmp, 'PNG', dpi=(dpi, dpi), compress_level=6, pnginfo=pi, **({'icc_profile': icc} if icc else {}))
            _metti_via(nome); m = os.path.join(c.DIR_MASTER, nome + '.tif')
            if g.dtype == np.uint16: os.makedirs(c.DIR_MASTER, exist_ok=True); film.write_tiff(m, np.ascontiguousarray(rgb(g) if (al == 255).all() else np.dstack([rgb(g), al.astype(np.uint16) * 257])), dpi, icc=icc)
            elif os.path.exists(m): os.remove(m)                # salvata a 8 bit: quella a 16 di prima non e' piu' questa foto (e' in "before_edit")
            upath.al_posto(tmp, fin)
        c._mask_cache.pop(nome, None)
        with c._RC_LOCK: c._RC.clear()
    c.log_line(f'{nome}: aggiornata da {f} ({g.dtype}, {g.shape[1]}x{g.shape[0]})'); return fin


def modificate():
    """le foto che adesso sono quelle salvate in un altro programma: si puo' tornare alla scansione"""
    try: return sorted(e.name[:-5] for e in os.scandir(_prima()) if e.name.endswith('.json') and not e.name.startswith('.'))
    except OSError: return []


def modificata(nome): return os.path.exists(os.path.join(_prima(), nome + '.json'))


def torna(nome):
    """la foto com'era prima di aprirla in Photoshop, coi suoi dati. Il file di Photoshop resta in "edited" -> percorso della foto"""
    c = _core(); d = _prima(); j = os.path.join(d, nome + '.json'); film_ = c.FILM_NOME.fullmatch(nome); fin = finita(nome)
    with open(j, encoding='utf-8') as fh: ee = json.load(fh)['file']
    dove_ = lambda x: fin if x == os.path.splitext(fin)[1] else fin[:-4] + '.tif' if x == '.tif' else os.path.join(c.DIR_MASTER, nome + '.tif') if x == 'm.tif' else os.path.join(c.DIR_ORIG, nome + x[1:])
    da = lambda x: os.path.join(d, nome + ('.' if x[0] != '.' else '') + x)
    if not all(os.path.exists(da(x)) for x in ee): raise RuntimeError('the photo as it was before is not complete')
    with _L, c.FILE_LOCK:
        os.makedirs(c.DIR_PRIMA, exist_ok=True); shutil.copy2(fin, os.path.join(c.DIR_PRIMA, f'{nome}_{datetime.datetime.now():%Y%m%d_%H%M%S}{LY.backup_suffix("manual")}{os.path.splitext(fin)[1]}'))
        for x in ('.json', '.png', '.tif', '.jpg', '.rete.png'):
            f = os.path.join(c.DIR_ORIG, nome + x)
            if os.path.exists(f) and 'o' + x not in ee: os.remove(f)
        if not film_ and 'm.tif' not in ee and os.path.exists(dove_('m.tif')): os.remove(dove_('m.tif'))
        for x in ee: os.makedirs(os.path.dirname(dove_(x)), exist_ok=True); c._copia_safe(da(x), dove_(x))
        for x in ee: os.remove(da(x))
        os.remove(j); v = _leggi(); (v['foto'].get(nome) or {}).pop('firma', None); _scrivi(v); c._mask_cache.pop(nome, None)
        with c._RC_LOCK: c._RC.clear()
    c.log_line(f'{nome}: tornata com\'era prima del programma esterno'); return fin


def rinomina(a, b):
    """un retro ha cambiato nome: i suoi file lo seguono"""
    with _L:
        d = _leggi()
        for x in ('', 'o', 'm'):
            for e in ('.json', '.png', '.tif', '.jpg', '.rete.png'):
                f = os.path.join(_prima(), a + ('.' if x else '') + x + e)
                if os.path.exists(f): os.replace(f, os.path.join(_prima(), b + ('.' if x else '') + x + e))
        for f in [f for f, v in d['file'].items() if v.get('foto') == a]:
            n = b + f[len(a):]; p, q = os.path.join(cartella(), f), os.path.join(cartella(), n)
            if f.startswith(a) and os.path.exists(p) and not os.path.exists(q):
                try: os.replace(p, q)
                except OSError: n = f                           # aperto nel programma: resta col nome di prima, SCN sa di chi e'
            d['file'][n] = dict(d['file'].pop(f), foto=b)
            if (d['foto'].get(a) or {}).get('file') == f: d['foto'][a]['file'] = n
        if a in d['foto']: d['foto'][b] = d['foto'].pop(a)
        if d['foto'] or d['file']: _scrivi(d)


# ---------------------------------------------------------------- la guardia
_VISTI = {}; _MALE = {}


def giro():
    """un'occhiata alla cartella: i file cambiati e fermi da un giro all'altro si importano -> i nomi delle foto aggiornate"""
    import ritocco
    try: ee = {e.name: [e.stat().st_mtime_ns, e.stat().st_size] for e in os.scandir(cartella()) if e.is_file() and e.name.lower().endswith(LEGGE) and not e.name.startswith(('.', '~'))}
    except OSError: return []
    d = _leggi(); o = []
    for f, s in ee.items():
        k = d['file'].get(f) or {}; nome = k.get('foto') or di_chi(f)
        if not nome or k.get('come') == s: _VISTI.pop(f, None); continue
        if _VISTI.get(f) != s: _VISTI[f] = s; continue           # si sta ancora scrivendo: si guarda al prossimo giro
        with ritocco.LAVORO:
            try:
                ATTENDI[0](nome)
                if _come(os.path.join(cartella(), f)) != s: continue
                p = importa(nome, f); male = None
            except Exception as x:
                _MALE[f] = _MALE.get(f, 0) + 1; male = str(x)
                if not isinstance(x, ValueError) or 'not complete' in male:
                    if _MALE[f] < 6: _core().log_line(f'{f}: riprovo ({male[:200]})'); continue
                    if not isinstance(x, ValueError): _core().log_line(f'{f}: ' + traceback.format_exc()[-500:])
            _MALE.pop(f, None); _VISTI.pop(f, None)
            with _L:
                d = _leggi(); d['file'][f] = dict(foto=nome, come=s, toccato=True)
                if male is None: d['foto'][nome] = dict(file=f, firma=firma(p), fmt={'.psb': 'psd', '.psd': 'psd', '.png': 'png'}.get(os.path.splitext(f)[1].lower(), 'tiff'))
                _scrivi(d)
        if male is not None: DICE[0](f'{f} was saved, but {nome} does not change: {male}.', 'err'); continue
        o.append(nome); FATTA[0](nome, p); DICE[0](f'{nome} updated with what you saved in {f}.')
    return o


def guarda():
    """accende la guardia (una sola)"""
    if _T[0] is not None and _T[0].is_alive(): return
    def fa():
        while True:
            try: giro()
            except Exception: _core().log_line('guardia di edited: ' + traceback.format_exc()[-400:]); time.sleep(20)
            time.sleep(1)
    _T[0] = threading.Thread(target=fa, daemon=True, name='edited'); _T[0].start()
