"""Colore: spazio di uscita (sRGB / Adobe RGB) con il profilo ICC dentro il file, e la correzione colore dello scanner
misurata con un target IT8 (come la calibrazione di VueScan e SilverFast).

Come lavora:
  immagine sRGB come la produce SCN -> lineare -> correzione dello scanner (matrice 3x3 misurata sul target, il bianco
  resta bianco) -> primari dello spazio scelto -> curva dello spazio -> file + profilo ICC.
Senza calibrazione e in sRGB il file resta identico a prima (nessun lavoro in piu')."""
import os, io, json, re, struct, zlib, time, datetime
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CAL_FILE = os.path.join(HERE, 'modelli', 'calibrazione.json')

SETTINGS = {'space': 'srgb', 'scanner': ''}      # lo aggiorna il server

# matrici lineari -> XYZ (D65)
M_SRGB = np.array([[0.4124564, 0.3575761, 0.1804375],
                   [0.2126729, 0.7151522, 0.0721750],
                   [0.0193339, 0.1191920, 0.9503041]])
M_ADOBE = np.array([[0.5767309, 0.1855540, 0.1881852],
                    [0.2973769, 0.6273491, 0.0752741],
                    [0.0270343, 0.0706872, 0.9911085]])
D65 = np.array([0.95047, 1.0, 1.08883]); D50 = np.array([0.9642, 1.0, 0.8249])           # bianco del PCS ICC (valori esatti della norma)
BRADFORD = np.array([[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]])
ADOBE_GAMMA = 563.0 / 256.0

SPACES = {'srgb': 'sRGB', 'adobe': 'Adobe RGB (1998)'}


def adapt(src_w, dst_w):
    """Matrice di Bradford: XYZ con bianco src -> XYZ con bianco dst."""
    a = BRADFORD @ src_w; b = BRADFORD @ dst_w
    return np.linalg.inv(BRADFORD) @ np.diag(b / a) @ BRADFORD


# ------------------------------------------------------------------ curve
def srgb_to_lin(x):
    return np.where(x <= 0.04045, x / 12.92, np.power((np.clip(x, 0, None) + 0.055) / 1.055, 2.4))


def lin_to_srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def lin_to_space(x, space):
    if space == 'adobe': return np.power(np.clip(x, 0, 1), 1 / ADOBE_GAMMA)
    return lin_to_srgb(x)


# ------------------------------------------------------------------ calibrazione salvata
def scanner_key(name=None):
    """Chiave dello scanner: il modello (V600, 9000F...), cosi' WIA e TWAIN dello stesso scanner usano la stessa calibrazione."""
    n = ((name if name is not None else SETTINGS.get('scanner')) or 'scanner').lower()
    words = re.sub(r'[^a-z0-9 ]', ' ', n).split()
    models = sorted({w for w in words if re.search(r'\d', w) and len(w) >= 2})
    return '_'.join(models) or '_'.join(words) or 'scanner'


def load_cal():
    try: return json.load(open(CAL_FILE, encoding='utf-8'))
    except Exception: return {}


def save_cal(data):
    os.makedirs(os.path.dirname(CAL_FILE), exist_ok=True)
    tmp = CAL_FILE + '.tmp'
    json.dump(data, open(tmp, 'w', encoding='utf-8'), indent=1)
    os.replace(tmp, CAL_FILE)


def calibration(medium, name=None):
    """medium: 'stampe' (riflessione) o 'diapo' (trasparenza). None se lo scanner non e' calibrato."""
    c = load_cal().get(scanner_key(name), {}).get(medium)
    return c if c and c.get('M') else None


def remove_calibration(medium, name=None):
    d = load_cal(); k = scanner_key(name)
    if medium in d.get(k, {}): d[k].pop(medium); save_cal(d)


# ------------------------------------------------------------------ conversione dei pixel
def pipeline(medium, space=None):
    """Matrice unica: lineare sRGB di SCN -> lineare dello spazio di uscita (con la correzione dello scanner).
    Restituisce None quando non serve far niente."""
    space = space or SETTINGS.get('space', 'srgb')
    cal = calibration(medium) if medium in ('stampe', 'diapo') else None
    if space == 'srgb' and cal is None: return None
    M = np.eye(3)
    if cal is not None: M = np.array(cal['M'], np.float64)                    # scanner -> sRGB lineare corretto
    if space == 'adobe': M = np.linalg.inv(M_ADOBE) @ M_SRGB @ M               # stesso bianco D65: niente adattamento
    return M


def undo(img, medium, space=None):
    """File salvato da SCN -> come sarebbe senza spazio colore e senza calibrazione (serve a misurare il target)."""
    space = space or SETTINGS.get('space', 'srgb')
    M = pipeline(medium, space)
    if M is None or img.ndim != 3: return img
    mx = 65535.0 if img.dtype == np.uint16 else 255.0
    x = img[..., :3][..., ::-1].astype(np.float64) / mx
    lin = np.power(x, ADOBE_GAMMA) if space == 'adobe' else srgb_to_lin(x)
    cam = lin @ np.linalg.inv(M).T
    out = np.round(lin_to_srgb(cam) * mx)[..., ::-1]
    return out.astype(img.dtype)


def convert(img, medium, space=None, rows=512):
    """img: BGR uint8 o uint16 codificata sRGB (come esce da SCN). Restituisce lo stesso tipo, nello spazio scelto."""
    space = space or SETTINGS.get('space', 'srgb')
    M = pipeline(medium, space)
    if M is None or img is None or img.ndim != 3 or img.shape[2] < 3: return img
    mx = 65535.0 if img.dtype == np.uint16 else 255.0
    n = 65536 if img.dtype == np.uint16 else 256
    lut_in = srgb_to_lin(np.arange(n, dtype=np.float64) / (n - 1)).astype(np.float32)        # decodifica a tabella
    K = 16384
    lut_out = np.round(lin_to_space(np.arange(K, dtype=np.float64) / (K - 1), space) * mx).astype(img.dtype)
    Mb = M[::-1, ::-1].astype(np.float32)          # i pixel sono BGR
    out = img.copy()
    for y in range(0, img.shape[0], rows):
        s = img[y:y + rows, :, :3]
        lin = lut_in[s]
        o = lin @ Mb.T
        if space == 'adobe':                   # curva a potenza: niente tabella (vicino al nero sarebbe a gradini)
            np.clip(o, 0, 1, out=o)
            out[y:y + rows, :, :3] = (np.power(o, np.float32(1 / ADOBE_GAMMA)) * np.float32(mx) + np.float32(0.5)).astype(img.dtype)
        else:
            idx = np.clip(o * (K - 1) + 0.5, 0, K - 1).astype(np.int32)
            out[y:y + rows, :, :3] = lut_out[idx]
    return out


# ------------------------------------------------------------------ profilo ICC (v2, matrice + curve)
def _s15(v): return struct.pack('>i', int(round(v * 65536)))


def _xyz_tag(xyz): return b'XYZ ' + b'\0' * 4 + b''.join(_s15(v) for v in xyz)


def _desc_tag(text):
    a = text.encode('ascii', 'replace') + b'\0'
    return b'desc' + b'\0' * 4 + struct.pack('>I', len(a)) + a + b'\0' * 8 + b'\0' * 3 + b'\0' * 67


def _text_tag(text): return b'text' + b'\0' * 4 + text.encode('ascii', 'replace') + b'\0'


def _curve(space):
    if space == 'adobe':
        return b'curv' + b'\0' * 4 + struct.pack('>I', 1) + struct.pack('>H', int(round(ADOBE_GAMMA * 256)))
    x = np.linspace(0, 1, 1024)
    t = np.round(srgb_to_lin(x) * 65535).astype('>u2').tobytes()
    return b'curv' + b'\0' * 4 + struct.pack('>I', 1024) + t


_ICC = {}


def icc_profile(space='srgb'):
    if space in _ICC: return _ICC[space]
    M = M_ADOBE if space == 'adobe' else M_SRGB; bn = space == 'grigio'
    A = adapt(D65, D50) @ M                             # primari adattati al bianco D50 del PCS
    name = 'SCN sRGB IEC61966-2.1' if space == 'srgb' else 'SCN Adobe RGB (1998) compatible'
    if bn: name = 'SCN Grey, sRGB tone curve'                    # (5.32) un canale solo, per i file in bianco e nero
    trc = _curve('srgb' if bn else space)
    tags = [(b'desc', _desc_tag(name)), (b'cprt', _text_tag('No copyright, use freely')),
            (b'wtpt', _xyz_tag(D50)), (b'rXYZ', _xyz_tag(A[:, 0])), (b'gXYZ', _xyz_tag(A[:, 1])), (b'bXYZ', _xyz_tag(A[:, 2])),
            (b'rTRC', trc), (b'gTRC', trc), (b'bTRC', trc)]
    if bn: tags = tags[:3] + [(b'kTRC', trc)]
    n = len(tags); off = 128 + 4 + 12 * n
    table = b''; data = b''; seen = {}
    for sig, body in tags:
        if body in seen:
            o, ln = seen[body]
        else:
            while (off + len(data)) % 4: data += b'\0'
            o, ln = off + len(data), len(body); data += body; seen[body] = (o, ln)
        table += sig + struct.pack('>II', o, ln)
    while len(data) % 4: data += b'\0'
    size = off + len(data)
    now = datetime.datetime(2026, 1, 1)
    hdr = struct.pack('>I', size) + b'lcms' + struct.pack('>I', 0x02100000) + b'mntr' + (b'GRAY' if bn else b'RGB ') + b'XYZ ' + \
        struct.pack('>6H', now.year, now.month, now.day, 0, 0, 0) + b'acsp' + b'MSFT' + b'\0' * 4 + b'\0' * 8 + \
        b'\0' * 8 + struct.pack('>I', 0) + b''.join(_s15(v) for v in D50) + b'\0' * 4 + b'\0' * 16 + b'\0' * 28
    assert len(hdr) == 128, len(hdr)
    prof = hdr + struct.pack('>I', n) + table + data
    _ICC[space] = prof
    return prof


def current_icc(medium=None):
    """Profilo da mettere nel file: sempre (anche sRGB: chi legge il file sa cos'e')."""
    return icc_profile(SETTINGS.get('space', 'srgb'))


# ------------------------------------------------------------------ profilo dentro JPEG e TIFF gia' scritti
def jpeg_with_icc(buf, icc):
    """Aggiunge il segmento APP2 ICC_PROFILE dopo SOI."""
    buf = bytes(buf)
    if buf[:2] != b'\xff\xd8': return buf
    chunk = 65519
    parts = [icc[i:i + chunk] for i in range(0, len(icc), chunk)]
    seg = b''
    for i, p in enumerate(parts, 1):
        body = b'ICC_PROFILE\0' + bytes([i, len(parts)]) + p
        seg += b'\xff\xe2' + struct.pack('>H', len(body) + 2) + body
    return buf[:2] + seg + buf[2:]


def jpeg_set_dpi(buf, dpi):
    """(5.31) scrive i dpi nell'intestazione JFIF (cv2 la lascia a 0): il JPG dice a che risoluzione e' stato scansionato."""
    buf = bytearray(buf)
    try:
        d = int(round(float(dpi)))
        if 0 < d < 65536 and buf[:4] == b'\xff\xd8\xff\xe0' and buf[6:11] == b'JFIF\0':
            buf[13] = 1; buf[14:16] = struct.pack('>H', d); buf[16:18] = struct.pack('>H', d)
    except Exception:
        pass
    return bytes(buf)


def read_icc(path):
    """(5.31) il profilo ICC che c'e' gia' nel file (JPEG: segmenti APP2 ICC_PROFILE; TIFF: tag 34675; (5.34) PNG: iCCP) -> bytes o None.
    Letto dai byte, senza Pillow (non apre tutti i TIFF a 48 bit)."""
    try:
        with open(path, 'rb') as fh: data = fh.read()
    except OSError:
        return None
    try:
        if data[:2] == b'\xff\xd8':
            parts, i = {}, 2
            while i + 4 <= len(data) and data[i] == 0xFF:
                mk = data[i + 1]
                if mk in (0xD9, 0xDA): break
                ln = struct.unpack('>H', data[i + 2:i + 4])[0]
                seg = data[i + 4:i + 2 + ln]
                if mk == 0xE2 and seg[:12] == b'ICC_PROFILE\0': parts[seg[12]] = seg[14:]
                i += 2 + ln
            return b''.join(parts[k] for k in sorted(parts)) or None
        if data[:4] == b'\x89PNG':
            import zlib; i = 8
            while i + 8 <= len(data) and data[i + 4:i + 8] not in (b'IDAT', b'IEND'):
                n = struct.unpack('>I', data[i:i + 4])[0]
                if data[i + 4:i + 8] == b'iCCP': s = data[i + 8:i + 8 + n]; return zlib.decompress(s[s.index(b'\0') + 2:])
                i += 12 + n
        if data[:2] in (b'II', b'MM'):
            e = '<' if data[:2] == b'II' else '>'
            ifd = struct.unpack(e + 'I', data[4:8])[0]
            n = struct.unpack(e + 'H', data[ifd:ifd + 2])[0]
            for k in range(n):
                t, typ, cnt, off = struct.unpack(e + 'HHII', data[ifd + 2 + 12 * k: ifd + 14 + 12 * k])
                if t == 34675 and cnt > 4: return bytes(data[off:off + cnt])
    except Exception:
        return None
    return None


def tiff_with_icc(buf, icc):
    """Aggiunge il tag 34675 (profilo ICC) alla prima IFD di un TIFF: IFD riscritta in coda, dati dove sono."""
    buf = bytearray(buf)
    bo = buf[:2]
    if bo not in (b'II', b'MM'): return bytes(buf)
    e = '<' if bo == b'II' else '>'
    if struct.unpack(e + 'H', buf[2:4])[0] != 42: return bytes(buf)
    ifd = struct.unpack(e + 'I', buf[4:8])[0]
    n = struct.unpack(e + 'H', buf[ifd:ifd + 2])[0]
    ents = [bytes(buf[ifd + 2 + 12 * i: ifd + 14 + 12 * i]) for i in range(n)]
    nxt = buf[ifd + 2 + 12 * n: ifd + 6 + 12 * n]
    ents = [x for x in ents if struct.unpack(e + 'H', x[:2])[0] != 34675]
    while len(buf) % 2: buf.append(0)
    icc_off = len(buf); buf += icc
    while len(buf) % 2: buf.append(0)
    ents.append(struct.pack(e + 'HHII', 34675, 7, len(icc), icc_off))
    ents.sort(key=lambda x: struct.unpack(e + 'H', x[:2])[0])
    new_ifd = len(buf)
    buf += struct.pack(e + 'H', len(ents)) + b''.join(ents) + bytes(nxt)
    buf[4:8] = struct.pack(e + 'I', new_ifd)
    return bytes(buf)


def finish(buf, ext, medium=None, grigio=False):
    """Bytes del file (cv2.imencode) -> con il profilo ICC dello spazio scelto."""
    try:
        icc = icc_profile('grigio') if grigio else current_icc(medium)
        if ext.lower() in ('.jpg', '.jpeg'): return jpeg_with_icc(buf, icc)
        if ext.lower() in ('.tif', '.tiff'): return tiff_with_icc(buf, icc)
    except Exception:
        pass
    return bytes(buf)


# ------------------------------------------------------------------ target IT8: dati di riferimento
def parse_reference(text):
    """File CGATS del target (Wolf Faust, LaserSoft, Kodak Q-60...): SAMPLE_ID + XYZ o Lab (D50)."""
    lines = [l.strip() for l in text.replace('\r', '\n').split('\n')]
    fmt = None; rows = []; in_fmt = in_data = False
    for l in lines:
        u = l.upper()
        if u.startswith('BEGIN_DATA_FORMAT'): in_fmt = True; fmt = []; continue
        if u.startswith('END_DATA_FORMAT'): in_fmt = False; continue
        if u.startswith('BEGIN_DATA') and not u.startswith('BEGIN_DATA_FORMAT'): in_data = True; continue
        if u.startswith('END_DATA'): in_data = False; continue
        if in_fmt and l: fmt += l.split()
        elif in_data and l and fmt: rows.append(l.split())
    if not fmt or not rows: raise ValueError('reference file not recognised (no CGATS data block)')
    up = [f.upper() for f in fmt]
    ix = lambda k: up.index(k) if k in up else None
    iid = ix('SAMPLE_ID') if ix('SAMPLE_ID') is not None else ix('SAMPLE_NAME')
    ref = {}
    for r in rows:
        if len(r) < len(fmt) or iid is None: continue
        sid = r[iid].upper()
        try:
            if ix('XYZ_X') is not None:
                X, Y, Z = (float(r[ix(k)].replace(',', '.')) for k in ('XYZ_X', 'XYZ_Y', 'XYZ_Z'))
                xyz = np.array([X, Y, Z]) / 100.0
            else:
                L, a, b = (float(r[ix(k)].replace(',', '.')) for k in ('LAB_L', 'LAB_A', 'LAB_B'))
                xyz = lab_to_xyz(np.array([L, a, b]))
        except (ValueError, TypeError):
            continue
        ref[norm_id(sid)] = xyz
    if len(ref) < 24: raise ValueError(f'reference file has only {len(ref)} patches')
    return ref


def norm_id(s):
    """A1 / A01 -> A01 ; GS0 / GS00 -> GS00"""
    m = re.match(r'^(GS|[A-Z])(\d+)$', s.strip().upper())
    return f'{m.group(1)}{int(m.group(2)):02d}' if m else s.strip().upper()


def lab_to_xyz(lab, w=D50):
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    fy = (L + 16) / 116; fx = fy + a / 500; fz = fy - b / 200
    f = lambda t: np.where(t ** 3 > 0.008856, t ** 3, (t - 16 / 116) / 7.787)
    return np.stack([f(fx) * w[0], f(fy) * w[1], f(fz) * w[2]], -1)


def xyz_to_lab(xyz, w=D50):
    t = xyz / w
    f = np.where(t > 0.008856, np.cbrt(t), 7.787 * t + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


# ------------------------------------------------------------------ target IT8: trovare i riquadri nella scansione
GRID_ROWS = 'ABCDEFGHIJKL'; GRID_COLS = 22


def _grid_ids():
    return [f'{r}{c:02d}' for r in GRID_ROWS for c in range(1, GRID_COLS + 1)]


class _Integral:
    """Somme cumulate: la media di qualsiasi rettangolo costa 4 letture (la ricerca della griglia prova migliaia di posizioni)."""
    def __init__(self, lin):
        self.H, self.W = lin.shape[:2]
        z = np.zeros((self.H + 1, self.W + 1, 3)); z[1:, 1:] = lin.cumsum(0).cumsum(1); self.s = z
        q = np.zeros((self.H + 1, self.W + 1)); q[1:, 1:] = (lin ** 2).mean(2).cumsum(0).cumsum(1); self.q = q

    def box(self, ya, yb, xa, xb):
        s, q = self.s, self.q
        n = np.maximum((yb - ya) * (xb - xa), 1)[..., None]
        m = (s[yb, xb] - s[ya, xb] - s[yb, xa] + s[ya, xa]) / n
        m2 = (q[yb, xb] - q[ya, xb] - q[yb, xa] + q[ya, xa]) / n[..., 0]
        return m, np.sqrt(np.clip(m2 - (m ** 2).mean(-1), 0, None))


def _sample(I, x0, y0, x1, y1, nr=12, nc=22, frac=0.45):
    """Media del centro di ogni riquadro di una griglia nr x nc tra (x0,y0) e (x1,y1)."""
    cw = (x1 - x0) / nc; ch = (y1 - y0) / nr
    cx = x0 + (np.arange(nc) + 0.5) * cw; cy = y0 + (np.arange(nr) + 0.5) * ch
    rx = max(1.0, cw * frac / 2); ry = max(1.0, ch * frac / 2)
    xa = np.clip(np.round(cx - rx), 0, I.W).astype(int); xb = np.clip(np.round(cx + rx) + 1, 0, I.W).astype(int)
    ya = np.clip(np.round(cy - ry), 0, I.H).astype(int); yb = np.clip(np.round(cy + ry) + 1, 0, I.H).astype(int)
    if (xb <= xa).any() or (yb <= ya).any(): return None, None
    YA, XA = np.meshgrid(ya, xa, indexing='ij'); YB, XB = np.meshgrid(yb, xb, indexing='ij')
    return I.box(YA, YB, XA, XB)


def _target_lin(ref):
    """Riferimento -> sRGB lineare (D65), il 'giusto' che vogliamo in uscita."""
    ids = _grid_ids()
    X = np.array([ref.get(i, [np.nan] * 3) for i in ids])
    XYZ65 = (adapt(D50, D65) @ X.T).T
    return (np.linalg.inv(M_SRGB) @ XYZ65.T).T, X


def fit_ccm(cam, tgt):
    """Matrice 3x3 cam -> tgt con il vincolo che il grigio resti grigio (ogni riga somma 1), dopo aver allineato
    l'esposizione sui riquadri neutri."""
    ok = np.isfinite(tgt).all(1) & np.isfinite(cam).all(1) & (cam.max(1) > 1e-4)
    cam, tgt = cam[ok], tgt[ok]
    if len(cam) < 12: raise ValueError('too few usable patches')
    # esposizione: rapporto di luminanza sui riquadri piu' neutri del riferimento
    ty = tgt @ np.array([0.2126, 0.7152, 0.0722]); cy = cam @ np.array([0.2126, 0.7152, 0.0722])
    chroma = tgt.std(1) / np.clip(tgt.mean(1), 1e-4, None)
    neutral = chroma < np.percentile(chroma, 15)
    s = float(np.median(ty[neutral] / np.clip(cy[neutral], 1e-5, None)))
    A = cam * s; B = tgt
    w = 1.0 / np.clip(B.mean(1), 0.02, None) ** 0.5            # i riquadri scuri contano (l'occhio li vede), senza esagerare
    Aw = A * w[:, None]; M = np.zeros((3, 3))
    K = np.block([[Aw.T @ Aw, np.ones((3, 1))], [np.ones((1, 3)), np.zeros((1, 1))]])
    for r in range(3):
        rhs = np.concatenate([Aw.T @ (B[:, r] * w), [1.0]])
        M[r] = np.linalg.solve(K, rhs)[:3]
    return M, s


def delta_e(cam_lin, tgt_xyz50, M=None, s=1.0):
    """dE76 medio tra quello che esce (con o senza correzione) e il riferimento."""
    rgb = cam_lin * s if M is None else (cam_lin * s) @ M.T
    xyz = (adapt(D65, D50) @ (M_SRGB @ np.clip(rgb, 0, None).T)).T
    d = np.linalg.norm(xyz_to_lab(xyz) - xyz_to_lab(tgt_xyz50), axis=1)
    return float(np.nanmean(d)), float(np.nanpercentile(d, 95))


def find_and_fit(img_bgr, ref, log=print):
    """Cerca la griglia 12x22 dentro l'immagine del target (in qualsiasi verso) e calcola la correzione.
    Restituisce dict con M, dE prima/dopo e dove ha trovato i riquadri."""
    import cv2
    im = img_bgr[..., :3]
    mx = 65535.0 if im.dtype == np.uint16 else 255.0
    small = im if max(im.shape[:2]) <= 900 else cv2.resize(im, None, fx=900 / max(im.shape[:2]), fy=900 / max(im.shape[:2]),
                                                            interpolation=cv2.INTER_AREA)
    tgt, X50 = _target_lin(ref)
    best = None
    for k in range(4):                                   # il target puo' essere girato
        for flip in (False, True):
            t = np.rot90(small, k)
            if flip: t = t[:, ::-1]
            lin = srgb_to_lin(t[..., ::-1].astype(np.float64) / mx)
            H, W = lin.shape[:2]
            if W < H * 0.9: continue
            I = _Integral(lin)                     # la griglia e' piu' larga che alta (22 x 12)
            # ricerca a passi: margini sinistro/destro/alto e altezza della griglia
            for x0f in np.linspace(0.0, 0.12, 7):
                for x1f in np.linspace(0.80, 1.0, 9):
                    for y0f in np.linspace(0.0, 0.15, 7):
                        for hf in np.linspace(0.50, 0.85, 8):
                            x0, x1 = x0f * W, x1f * W; y0 = y0f * H; y1 = y0 + hf * H
                            if y1 > H or x1 - x0 < W * 0.6: continue
                            cell_ratio = ((x1 - x0) / 22) / ((y1 - y0) / 12)
                            if not 0.6 < cell_ratio < 1.7: continue        # riquadri circa quadrati
                            cam, sd = _sample(I, x0, y0, x1, y1, frac=0.35)
                            if cam is None: continue
                            c = cam.reshape(-1, 3)
                            try:
                                M, s = fit_ccm(c, tgt)
                            except Exception:
                                continue
                            de, _ = delta_e(c, X50, M, s)
                            score = de + 0.02 * float(sd.mean() / max(1e-4, c.mean())) * 100
                            if best is None or score < best[0]:
                                best = (score, k, flip, (x0f, x1f, y0f, hf))
    if best is None: raise ValueError('target grid not found')
    # rifinitura a passi piccoli attorno al migliore, a risoluzione piena della copia
    _, k, flip, (x0f, x1f, y0f, hf) = best
    t = np.rot90(small, k)
    if flip: t = t[:, ::-1]
    lin = srgb_to_lin(t[..., ::-1].astype(np.float64) / mx); H, W = lin.shape[:2]; I = _Integral(lin)
    cur = np.array([x0f, x1f, y0f, hf]); step = np.array([0.01, 0.01, 0.01, 0.02])

    def score_of(p):
        x0, x1, y0 = p[0] * W, p[1] * W, p[2] * H; y1 = y0 + p[3] * H
        if y1 > H or x1 > W or x0 < 0 or y0 < 0: return 1e9, None
        cam, sd = _sample(I, x0, y0, x1, y1, frac=0.35)
        if cam is None: return 1e9, None
        try: M, s = fit_ccm(cam.reshape(-1, 3), tgt)
        except Exception: return 1e9, None
        return delta_e(cam.reshape(-1, 3), X50, M, s)[0], cam
    bs, _ = score_of(cur)
    for _ in range(4):
        improved = False
        for i in range(4):
            for d in (-1, 1):
                p = cur.copy(); p[i] += d * step[i]
                sc, _ = score_of(p)
                if sc < bs: bs, cur, improved = sc, p, True
        if not improved: step = step / 2
    _, cam = score_of(cur)
    c = cam.reshape(-1, 3)
    M, s = fit_ccm(c, tgt)
    before = delta_e(c, X50, None, s); after = delta_e(c, X50, M, s)
    log(f'IT8: griglia trovata (giro {k * 90}, specchio {flip}), dE medio {before[0]:.1f} -> {after[0]:.1f}')
    return {'M': M.tolist(), 'exposure': s, 'dE_before': round(before[0], 2), 'dE_after': round(after[0], 2),
            'dE95_after': round(after[1], 2), 'grid': [float(v) for v in cur], 'rot': int(k), 'flip': bool(flip)}


def calibrate(img_bgr, ref_text, medium, name=None, log=print):
    ref = parse_reference(ref_text)
    res = find_and_fit(img_bgr, ref, log)
    if res['dE_after'] > 12:
        raise ValueError(f'the target was found but the colours do not match the reference (average error {res["dE_after"]:.0f}). '
                         'Check that the reference file belongs to this target and batch.')
    res.update(when=time.strftime('%Y-%m-%d %H:%M'), patches=len(ref))
    d = load_cal(); d.setdefault(scanner_key(name), {})[medium] = res; save_cal(d)
    return res
