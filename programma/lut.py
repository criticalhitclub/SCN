"""SCN - (5.33) LUT E RULLINI: i colori di una pellicola, o di un LUT fatto altrove, su una foto o un fotogramma.

Un LUT dice, per ogni colore in entrata, quale colore esce. SCN legge i formati che usano Photoshop, Lightroom (nei profili), Resolve,
Premiere, RawTherapee, darktable: .cube (1D, 3D, e 1D + 3D insieme), .3dl, HaldCLUT (.png, .tif) e gli .zip che ne contengono.
Quelli caricati si tengono nell'archivio (.scn/luts), tutti nello stesso formato: griglia a 16 bit, al massimo 65 passi per lato.

I RULLINI che arrivano con SCN sono nella cartella "rullini": una scelta della RawTherapee Film Simulation Collection (CC BY-SA 4.0, vedi
rullini/LICENSE.txt), HaldCLUT normali che si aprono anche con altri programmi. Sono imitazioni dei colori, non misure di laboratorio, e
non mettono la grana.

Si lavora a 16 bit con l'interpolazione a tetraedri, quella dei programmi di color grading: sui grigi non lascia dominanti. I LUT si aspettano
una foto sRGB: se l'archivio e' in Adobe RGB si passa in sRGB e si torna indietro. L'originale non si tocca mai (core.rest_apply)."""
import os, io, re, glob, threading, zipfile
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
SERIE = os.path.join(HERE, 'rullini')
GRUPPI = (('negative', 'colour negative'), ('slide', 'slides'), ('instant', 'instant'), ('bw', 'black and white'))      # cartelle di "rullini"
EXT = ('.cube', '.3dl', '.png', '.tif', '.tiff', '.zip')
MAX_FILE, MAX_ZIP, MAX_N, GRIGLIA = 80 << 20, 200, 256, 65
MAX_MEM = 200 << 20                                       # quanto possono tenere in memoria i LUT gia' letti
_L = threading.RLock(); _MEM = {}


class NonLut(ValueError):
    """il file non e' un LUT che SCN sa leggere: il messaggio va a chi l'ha caricato"""


def cartella():
    import core, layout
    return layout.path(core.OUT, 'luts')


def spazio():
    import colour
    return colour.SETTINGS.get('space', 'srgb')


def pulito(nome):
    """un nome che va bene anche come nome di file su ogni sistema"""
    n = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', ' ', str(nome or '')); n = re.sub(r'\s+', ' ', n).strip(' .')[:80].strip(' .')
    if re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?', n): n = '_' + n
    return n


# ---------------------------------------------------------------- lettura. Tabella: [blu][verde][rosso] -> R, G, B (0..1)
def _numeri(righe, colonne):
    try: a = np.array(' '.join(righe).split(), dtype=np.float64)
    except ValueError: raise NonLut('This LUT has values that are not numbers.')
    if a.size % colonne or not np.isfinite(a).all(): raise NonLut('This LUT is damaged: some values are missing or wrong.')
    return a.reshape(-1, colonne)


def _righe(b):
    for c in (('utf-16',) if b[:2] in (b'\xff\xfe', b'\xfe\xff') else ()) + ('utf-8-sig', 'latin-1'):       # utf-16 solo con la sua firma: un commento con un accento sembrava utf-16
        try: t = b.decode(c); break
        except (UnicodeDecodeError, UnicodeError): continue
    return [x.strip() for x in t.replace('\r', '\n').split('\n')]


def leggi_cube(b):
    n1 = n3 = 0; lo, hi = [0.0] * 3, [1.0] * 3; ent1 = ent3 = None; dati = []
    for x in _righe(b):
        if not x or x[0] == '#': continue
        if x[0] in '+-.0123456789': dati.append(x); continue
        k = x.split(); c = k[0].upper()
        try:
            if c == 'LUT_3D_SIZE': n3 = int(k[1])
            elif c == 'LUT_1D_SIZE': n1 = int(k[1])
            elif c == 'DOMAIN_MIN': lo = [float(v) for v in k[1:4]]
            elif c == 'DOMAIN_MAX': hi = [float(v) for v in k[1:4]]
            elif c == 'LUT_3D_INPUT_RANGE': ent3 = [float(k[1]), float(k[2])]
            elif c == 'LUT_1D_INPUT_RANGE': ent1 = [float(k[1]), float(k[2])]
        except (IndexError, ValueError): raise NonLut('This .cube file is damaged.')
    if not n1 and not n3: raise NonLut('This .cube file has no LUT inside.')
    if n3 and not 2 <= n3 <= MAX_N or n1 and not 2 <= n1 <= 65536 or len(lo) != 3 or len(hi) != 3: raise NonLut('This .cube file is damaged.')
    a = _numeri(dati, 3)
    if len(a) != n1 + n3 ** 3 * bool(n3): raise NonLut('This .cube file is damaged: it does not have all its colours.')
    e = lambda r: ([r[0]] * 3, [r[1]] * 3) if r else (lo, hi)
    o = {}
    if n1: o['uno'] = a[:n1]; o['uno_da'] = e(ent1)
    if n3: o['tre'] = a[n1:].reshape(n3, n3, n3, 3); o['tre_da'] = e(ent3)
    return o


def leggi_3dl(b):
    dati = []; nodi = None; fondo = None
    for x in _righe(b):
        if not x or x[0] in '#<': continue
        if x[0] not in '-0123456789.':
            k = x.split()
            if k[0].lower() == 'mesh' and len(k) >= 3 and k[2].isdigit(): fondo = 2 ** min(16, int(k[2])) - 1
            continue
        v = x.split()
        if len(v) != 3 or (nodi is None and not dati and len(v) > 3):
            if nodi is None and not dati: nodi = v; continue
            raise NonLut('This .3dl file is damaged.')
        dati.append(x)
    a = _numeri(dati, 3) if dati else np.zeros((0, 3)); n = round(len(a) ** (1 / 3))
    if n < 2 or n > MAX_N or n ** 3 != len(a): raise NonLut('This .3dl file is damaged: it does not have all its colours.')
    if not fondo:
        m = a.max(); fondo = 1.0 if m <= 1.5 else next((f for f in (255, 1023, 4095, 16383, 65535) if m <= f * 1.02), m)
    o = {'tre': np.transpose(a.reshape(n, n, n, 3), (2, 1, 0, 3)) / fondo, 'tre_da': ([0.0] * 3, [1.0] * 3)}       # nei .3dl scorre prima il blu
    try:                                                    # i nodi in entrata, quando non sono a passo uguale
        q = np.array([float(v) for v in nodi]) if nodi else None
        if q is not None and len(q) == n and q[-1] > q[0] and (np.diff(q) > 0).all():
            q = (q - q[0]) / (q[-1] - q[0])
            if np.abs(q - np.linspace(0, 1, n)).max() > 0.6 / (n - 1): o['uno'] = np.repeat(np.interp(np.linspace(0, 1, 4096), q, np.linspace(0, 1, n))[:, None], 3, 1); o['uno_da'] = o['tre_da']
    except ValueError: pass
    return o


def leggi_hald(b):
    try:                                                    # la misura prima di aprirla: un PNG di 400 KB puo' chiedere giga di memoria
        import warnings
        from PIL import Image
        with warnings.catch_warnings(): warnings.simplefilter('ignore'); w, h = Image.open(io.BytesIO(b)).size
    except Image.DecompressionBombError: w, h = 1, 0
    except Exception: w = h = 0                             # un formato che Pillow non conosce: decide OpenCV
    if w != h or w > 4096: raise NonLut('This image is not a LUT. SCN reads images only when they are HaldCLUT.')
    try: i = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_UNCHANGED)
    except cv2.error: i = None
    if i is None: raise NonLut('This image cannot be opened.')
    if i.ndim == 2: i = np.repeat(i[..., None], 3, 2)
    h, w = i.shape[:2]; liv = round(w ** (1 / 3)); n = liv * liv
    if h != w or liv < 2 or liv ** 3 != w or n > MAX_N or i.shape[2] < 3: raise NonLut('This image is not a LUT. SCN reads images only when they are HaldCLUT.')
    fondo = {np.dtype(np.uint8): 255.0, np.dtype(np.uint16): 65535.0}.get(i.dtype, 1.0)
    t = i[..., 2::-1].astype(np.float64).reshape(n, n, n, 3) / fondo
    g = np.linspace(0, 1, n); Y = t @ [.299, .587, .114]; X = .114 * g[:, None, None] + .587 * g[None, :, None] + .299 * g[None, None, :]
    if not np.isfinite(t).all() or Y.std() < 1e-3 or abs(np.corrcoef(X.ravel()[::7], Y.ravel()[::7])[0, 1]) < 0.5: raise NonLut('This image is not a LUT. SCN reads images only when they are HaldCLUT.')
    return {'tre': t, 'tre_da': ([0.0] * 3, [1.0] * 3)}


def compatta(o):
    """qualunque LUT -> una griglia sola a 16 bit, al massimo di 65 passi; un 1D resta una tabella per canale"""
    lisc = lambda x, da: np.stack([(x[..., k] - da[0][k]) / max(1e-9, da[1][k] - da[0][k]) for k in range(3)], -1)
    def uno(x):
        q = np.clip(lisc(x, o['uno_da']), 0, 1); g = np.linspace(0, 1, len(o['uno'])); return np.stack([np.interp(q[..., k], g, o['uno'][:, k]) for k in range(3)], -1)
    if 'tre' not in o:
        g = np.repeat(np.linspace(0, 1, 4096)[:, None], 3, 1); return {'uno': np.round(np.clip(uno(g), 0, 1) * 65535).astype(np.uint16)}
    t = o['tre']; n = t.shape[0]; piatto = 'uno' not in o and tuple(map(list, o['tre_da'])) == ([0.0] * 3, [1.0] * 3)
    if not (piatto and n <= GRIGLIA):
        m = GRIGLIA if n > 33 or not piatto else 33; g = np.linspace(0, 1, m); B, V, R = np.meshgrid(g, g, g, indexing='ij'); x = np.stack([R, V, B], -1).reshape(-1, 3)
        if 'uno' in o: x = uno(x)
        t = _tetra(t.astype(np.float32), np.clip(lisc(x, o['tre_da']), 0, 1).astype(np.float32) * (n - 1)).reshape(m, m, m, 3)
    return {'tre': np.round(np.clip(t, 0, 1) * 65535).astype(np.uint16)}


def leggi(nome, b):
    e = os.path.splitext(nome)[1].lower()
    if len(b) > MAX_FILE: raise NonLut('This file is too big for a LUT.')
    if e == '.cube': return compatta(leggi_cube(b))
    if e == '.3dl': return compatta(leggi_3dl(b))
    if e in ('.png', '.tif', '.tiff'): return compatta(leggi_hald(b))
    if e in ('.xmp', '.lrtemplate', '.dcp', '.lrcat', '.atn'): raise NonLut('This is a Lightroom or Photoshop preset, not a LUT. Export or download the look as .cube.')
    raise NonLut('Not a LUT. SCN reads .cube, .3dl, HaldCLUT images (.png, .tif) and .zip files with them inside.')


# ---------------------------------------------------------------- i colori
def _tetra(t, p):
    """t: griglia [b][g][r] float32 · p: (N, 3) R, G, B gia' in passi della griglia. Interpolazione a tetraedri"""
    n = t.shape[0]; T = t.reshape(-1, 3); i = np.minimum(p.astype(np.int32), n - 2); np.maximum(i, 0, out=i); f = p - i
    r, g, b = f[:, 0], f[:, 1], f[:, 2]; k0 = (i[:, 2] * n + i[:, 1]) * n + i[:, 0]; sr, sg, sb = 1, n, n * n
    rg, gb, rb = r >= g, g >= b, r >= b
    alto = np.where(rg & rb, sr, np.where(gb & ~rg, sg, sb)).astype(np.int32)                              # il passo del valore piu' alto, poi del piu' basso
    basso = np.where(gb & rb, sb, np.where(rg & ~gb, sg, sr)).astype(np.int32)
    M = np.maximum(np.maximum(r, g), b); m = np.minimum(np.minimum(r, g), b); c = r + g + b - M - m; S = sr + sg + sb
    return T[k0] * (1 - M)[:, None] + T[k0 + alto] * (M - c)[:, None] + T[k0 + S - basso] * (c - m)[:, None] + T[k0 + S] * m[:, None]


def _serie(b):
    """(5.34) i rullini di SCN sono HaldCLUT semplici gia' della misura giusta: la stessa tabella di compatta(leggi_hald()), senza i conti di controllo. None = non e' cosi'"""
    i = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_UNCHANGED)
    if i is None or i.ndim != 3 or i.shape[2] != 3 or i.dtype not in (np.uint8, np.uint16) or i.shape[0] != i.shape[1]: return None
    n = round(round(i.shape[0] ** (1 / 3)) ** 2)
    if n > GRIGLIA or n ** 3 != i.shape[0] ** 2: return None
    return {'tre': _a16(i[..., ::-1]).reshape(n, n, n, 3)}


def _a16(x): return x if x.dtype == np.uint16 else x.astype(np.uint16) * 257


def scalda():
    """(5.34) i rullini in memoria prima che servano, dopo che una foto si e' aperta in EDIT: una volta sola, in sottofondo"""
    if _CALDI[0]: return
    _CALDI[0] = True
    def va():
        try:
            for g, _t in GRUPPI:
                for f in os.listdir(os.path.join(SERIE, g)): f.endswith('.png') and tabella(f[:-4])
        except Exception: pass                                  # lo dira' chi apre l'elenco
    threading.Thread(target=va, daemon=True, name='rullini').start()


_CALDI = [False]


def tabella(nome):
    """il LUT con questo nome, pronto da usare (gli ultimi restano in memoria). None se non c'e' piu'"""
    p = dove(nome)
    if not p: return None
    k = (p, os.path.getmtime(p))
    with _L:
        if nome in _MEM and _MEM[nome][0] == k: _MEM[nome] = _MEM.pop(nome); return _MEM[nome][1]
    if p.endswith('.npz'):
        with np.load(p, allow_pickle=False) as z: d = {x: z[x] for x in z.files if x in ('uno', 'tre')}
    else:
        with open(p, 'rb') as fh: b = fh.read()
        d = _serie(b) or compatta(leggi_hald(b))
    d = {x: v.astype(np.float32) for x, v in d.items()}
    with _L:
        _MEM[nome] = (k, d)
        while len(_MEM) > 90 and sum(v.nbytes for _k, t in _MEM.values() for v in t.values()) > MAX_MEM: _MEM.pop(next(iter(_MEM)))      # (5.34) con piu' di 90 LUT ogni apertura dell'elenco li rileggeva tutti
    return d


def applica(img, nome, quanto=100, spazio='srgb'):
    """img BGR uint16 -> BGR uint16 con i colori del LUT, mischiati quanto si vuole"""
    d = tabella(nome); q = min(1.0, max(0.0, quanto / 100.0))
    if d is None or q <= 0: return img
    r = img
    if spazio == 'adobe':
        import colour, film
        M = np.linalg.inv(colour.M_ADOBE) @ colour.M_SRGB; r = film._matrice(img, M, 'adobe', True)
    o = np.empty_like(r)
    if 'uno' in d:
        x = np.arange(65536) * ((len(d['uno']) - 1) / 65535.0); T = [np.interp(x, np.arange(len(d['uno'])), d['uno'][:, k]) for k in range(3)]
        for c, k in ((0, 2), (1, 1), (2, 0)): o[..., c] = np.round(T[k] * q + np.arange(65536) * (1 - q)).astype(np.uint16)[r[..., c]]
    else:
        t = d['tre']; s = np.float32((t.shape[0] - 1) / 65535.0)
        def st(y):
            z = r[y:y + 128, :, 2::-1].reshape(-1, 3); v = _tetra(t, z.astype(np.float32) * s)
            if q < 1: v = v * np.float32(q) + z * np.float32(1 - q)
            o[y:y + 128] = np.clip(v + .5, 0, 65535).astype(np.uint16)[:, ::-1].reshape(o[y:y + 128].shape)
        import esperto
        esperto._strisce(st, r.shape[0], 128)
    if spazio == 'adobe': o = film._matrice(o, M, 'adobe', False)
    return o


def tanti(img, nomi, spazio='srgb'):
    """(5.34) una foto piccola con tanti LUT: (nome, BGR uint16), gli stessi colori di applica(img, nome). Il posto di ogni punto nella griglia si calcola una volta per tutti"""
    H, W = img.shape[:2]; r = img; M = None; fatti = {}
    if spazio == 'adobe':
        import colour, film
        M = np.linalg.inv(colour.M_ADOBE) @ colour.M_SRGB; r = film._matrice(img, M, 'adobe', True)
    z = r[..., 2::-1].reshape(-1, 3).astype(np.float32)
    for x in nomi:
        d = tabella(x)
        if d is None or 'tre' not in d: yield x, applica(img, x, 100, spazio); continue
        t = d['tre']; n = t.shape[0]
        if n not in fatti:
            p = z * np.float32((n - 1) / 65535.0); i = np.maximum(np.minimum(p.astype(np.int32), n - 2), 0); f = p - i; o = np.argsort(-f, 1, kind='stable'); v = np.take_along_axis(f, o, 1)
            q = np.int32([1, n, n * n])[o]; k = (i[:, 2] * n + i[:, 1]) * n + i[:, 0]; K = np.stack([k, k + q[:, 0], k + q[:, 0] + q[:, 1], k + 1 + n + n * n])
            fatti[n] = K, [np.float32(w)[:, None] for w in (1 - v[:, 0], v[:, 0] - v[:, 1], v[:, 1] - v[:, 2], v[:, 2])]
        K, w = fatti[n]; T = t.reshape(-1, 3); q = T[K[0]] * w[0]
        for j in (1, 2, 3): q += T[K[j]] * w[j]
        o = np.clip(q + .5, 0, 65535).astype(np.uint16)[:, ::-1].reshape(H, W, 3); yield x, o if M is None else film._matrice(np.ascontiguousarray(o), M, 'adobe', False)


# ---------------------------------------------------------------- l'elenco
def firma():
    """(5.34) i LUT caricati, coi loro tempi: se cambia, i provini gia' fatti non valgono piu'"""
    c = cartella()
    if not os.path.isdir(c): return ()
    with os.scandir(c) as d: return tuple(sorted((x.name, x.stat().st_mtime_ns) for x in d if x.name.endswith('.npz')))


def dove(nome):
    """il file di un LUT: prima quelli caricati, poi i rullini di SCN, poi quelli tolti (una foto gia' fatta deve poterlo ritrovare)"""
    n = pulito(nome)
    if not n or n != nome: return None
    c = cartella()
    for p in [os.path.join(c, n + '.npz')] + [os.path.join(SERIE, g, n + '.png') for g, _ in GRUPPI] + [os.path.join(c, 'removed', n + '.npz')]:
        if os.path.isfile(p): return p
    return None


def c_e(nome):
    p = dove(nome); return bool(p) and os.path.basename(os.path.dirname(p)) != 'removed'


def elenco():
    """[{'gruppo', 'nomi'}]: prima quelli caricati, poi i rullini"""
    nomi = lambda d, e: sorted((os.path.splitext(f)[0] for f in (os.listdir(d) if os.path.isdir(d) else ()) if f.endswith(e)), key=lambda x: [int(y) if y.isdigit() else y.casefold() for y in re.split(r'(\d+)', x)])
    miei = nomi(cartella(), '.npz'); o = [{'gruppo': 'yours', 'nomi': miei}] if miei else []
    for g, t in GRUPPI:
        n = [x for x in nomi(os.path.join(SERIE, g), '.png') if x not in miei]
        if n: o.append({'gruppo': t, 'nomi': n})
    return o


def carica(nome, b):
    """un file (o uno zip di LUT) nell'archivio -> (nomi caricati, quanti file dello zip non erano LUT). Stesso nome e stessi colori: resta quello che c'e'"""
    e = os.path.splitext(nome)[1].lower(); fatti = []; no = 0; ultimo = None
    if e == '.zip':
        try: z = zipfile.ZipFile(io.BytesIO(b))
        except zipfile.BadZipFile: raise NonLut('This .zip file is damaged.')
        with z:
            v = [i for i in z.infolist() if not i.is_dir() and os.path.splitext(i.filename)[1].lower() in EXT[:-1] and '__MACOSX' not in i.filename and not os.path.basename(i.filename).startswith('.')]
            if not v: raise NonLut('There are no LUTs in this .zip file.')
            if len(v) > MAX_ZIP: raise NonLut(f'This .zip file has {len(v)} files: SCN takes up to {MAX_ZIP} at a time. Unzip it and choose the ones you want.')
            for i in v:
                try:
                    if i.file_size > MAX_FILE: raise NonLut('This file is too big for a LUT.')
                    with z.open(i) as fh: q = fh.read(MAX_FILE + 1)
                    fatti.append(_metti(os.path.basename(i.filename), leggi(i.filename, q)))
                except NonLut as x: no += 1; ultimo = x
                except (RuntimeError, zipfile.BadZipFile, NotImplementedError, EOFError, OSError): no += 1; ultimo = NonLut('This .zip file is damaged or has a password.')
        if not fatti: raise ultimo
    else: fatti.append(_metti(nome, leggi(nome, b)))
    return fatti, no


def _metti(nome, d):
    c = cartella(); os.makedirs(c, exist_ok=True); base = pulito(os.path.splitext(os.path.basename(nome.replace('\\', '/')))[0].replace('_', ' ')) or 'LUT'
    with _L:
        n, k = base, 1; altri = {x.casefold(): x for g in elenco() for x in g['nomi']}     # "kodak portra 400" e "Kodak Portra 400" su Windows sono lo stesso file
        while True:                                             # stesso nome ma altri colori: "nome 2". Vale anche per quelli tolti e per i rullini
            n = altri.get(n.casefold(), n); p = dove(n)
            if not p: break
            v = tabella(n)
            if set(v) == set(d) and all(v[x].shape == d[x].shape and np.abs(v[x] - d[x]).max() < 1 for x in d):
                if os.path.basename(os.path.dirname(p)) == 'removed': os.replace(p, os.path.join(c, n + '.npz'))
                return n
            k += 1; n = f'{base[:76].rstrip(" .")} {k}'
        p = os.path.join(c, n + '.npz')
        with open(p + '.tmp', 'wb') as fh: np.savez_compressed(fh, **d); fh.flush(); os.fsync(fh.fileno())
        os.replace(p + '.tmp', p)
    return n


def togli(nome):
    """fuori dall'elenco. Il file resta da parte (.scn/luts/removed): le foto che lo usano si possono ancora ritoccare"""
    c = cartella(); p = os.path.join(c, pulito(nome) + '.npz')
    with _L:
        if not os.path.isfile(p): return False
        os.makedirs(os.path.join(c, 'removed'), exist_ok=True); os.replace(p, os.path.join(c, 'removed', os.path.basename(p))); _MEM.pop(nome, None)
    return True
