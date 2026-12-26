import os
"""SCN - pellicola: trova i fotogrammi nel porta-pellicola (35 mm, 120, diapositive) e li converte.

Flusso:  scansione del porta-pellicola a 16 bit (Epson Scan in 'pellicola positiva', VueScan, o SCN)
         -> finestre del porta-pellicola -> fotogrammi (passo e formato riconosciuti) -> ritaglio dritto
         -> conversione per RULLINO (stesso colore su tutti i fotogrammi) con esposizione per fotogramma.

Negativo colore: la maschera arancione si MISURA sulla pellicola non impressionata (tra i fotogrammi, in testa e in coda),
poi si lavora in densita' (come fa la carta da stampa), canale per canale.

Memoria: l'analisi si fa su una copia ridotta; ogni fotogramma si estrae e si converte da solo a piena risoluzione,
cosi' anche una scansione a 3200 dpi di tutto il porta-pellicola sta in pochi GB.
"""
import numpy as np
import cv2

FORMATS_35 = {'24x36': 36.0, 'mezzo formato': 18.0, 'panoramica': 65.0}
FORMATS_120 = {'6x4.5': 41.5, '6x6': 56.0, '6x7': 69.5, '6x8': 77.0, '6x9': 84.0, '6x12': 112.0, '6x17': 168.0}
ACROSS = {'35': 24.0, '120': 56.0}
GAMMA_EPSON = 2.2          # Epson Scan / WIA: valori con gamma ~2.2. I RAW lineari (VueScan raw) hanno gamma 1
ANALYSIS_DPI = 400.0
SEG35 = 'comb'; USE_AC = False; REFINE_MM = 1.0


# ------------------------------------------------------------------ lettura
def _tiff_plain(path):
    """TIFF non compresso, a una sola striscia, RGB interleaved (come lo scrive il ponte TWAIN): lo leggo direttamente
    dal disco come matrice, senza decodifica. Altrimenti None."""
    import struct
    try:
        with open(path, 'rb') as fh:
            hd = fh.read(8)
            if hd[:2] not in (b'II', b'MM'): return None
            e = '<' if hd[:2] == b'II' else '>'
            off = struct.unpack(e + 'I', hd[4:8])[0]
            fh.seek(off); n = struct.unpack(e + 'H', fh.read(2))[0]
            tags = {}
            for _ in range(n):
                t, typ, cnt, val = struct.unpack(e + 'HHI4s', fh.read(12))
                tags[t] = (typ, cnt, val)

            def one(t, default=None):
                if t not in tags: return default
                typ, cnt, val = tags[t]
                return struct.unpack(e + ('H' if typ == 3 else 'I'), val[:2] if typ == 3 else val)[0]
            W, H, spp = one(256), one(257), one(277, 1)
            comp, planar = one(259, 1), one(284, 1)
            if not W or not H or comp != 1 or planar != 1 or spp not in (1, 3, 4): return None
            if tags.get(273, (0, 0))[1] != 1: return None                 # una sola striscia
            typ, cnt, val = tags[258]
            bps = struct.unpack(e + 'H', val[:2])[0] if cnt <= 2 else None
            if bps is None:
                p = struct.unpack(e + 'I', val)[0]; fh.seek(p); bps = struct.unpack(e + 'H', fh.read(2))[0]
            if bps not in (8, 16): return None
            data_off = one(273)
        dt = np.dtype(np.uint8) if bps == 8 else np.dtype(e + 'u2')
        a = np.fromfile(path, dtype=dt, count=W * H * spp, offset=data_off)
        if a.size != W * H * spp: return None
        a = a.reshape(H, W, spp)
        if dt.byteorder == '>' or (dt.byteorder == '=' and not np.little_endian): a = a.astype(np.uint16)
        if spp == 1: a = np.repeat(a, 3, axis=2)
        if spp == 4: a = np.ascontiguousarray(a[..., :3])
        return a.view(np.uint16) if bps == 16 else a
    except Exception:
        return None


def tiff_grigio(path):
    """(5.32) TIFF in scala di grigi scritto da write_tiff -> (H,W) o (H,W,2) con la trasparenza, 8 o 16 bit; altrimenti None"""
    import struct
    try:
        with open(path, 'rb') as fh:
            hd = fh.read(8)
            if hd[:4] != b'II*\0': return None
            fh.seek(struct.unpack('<I', hd[4:])[0]); T = {}
            for _ in range(struct.unpack('<H', fh.read(2))[0]):
                t, typ, cnt, val = struct.unpack('<HHI4s', fh.read(12)); T[t] = (cnt, struct.unpack('<H', val[:2])[0] if typ == 3 else struct.unpack('<I', val)[0])
            W, H, spp = T[256][1], T[257][1], T.get(277, (1, 1))[1]
            if spp not in (1, 2) or T.get(259, (1, 1))[1] != 1 or T[262][1] != 1 or T[273][0] != 1: return None
            bps = T[258][1]
        if bps not in (8, 16): return None
        a = np.fromfile(path, '<u2' if bps == 16 else np.uint8, W * H * spp, offset=T[273][1])
        return a.reshape((H, W) if spp == 1 else (H, W, spp))
    except Exception:
        return None


def load_raw(path):
    """-> (array RGB uint16/uint8 come nel file, valore massimo, dpi o None)."""
    a = _tiff_plain(path)
    if a is not None:
        return a, (65535.0 if a.dtype == np.uint16 else 255.0), tiff_dpi(path)
    a = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    if a is None: raise RuntimeError('file not readable: ' + path)   # (5.01)
    if a.ndim == 2: a = np.dstack([a] * 3)
    if a.shape[2] == 4: a = a[..., :3]
    a = np.ascontiguousarray(a[..., ::-1])
    mx = 65535.0 if a.dtype == np.uint16 else 255.0
    dpi = tiff_dpi(path)
    if dpi is None:
        try:
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = None
            d = Image.open(path).info.get('dpi')
            if d and float(d[0]) >= 100: dpi = float(d[0])
        except Exception:
            pass
    return a, mx, dpi


def _exif_tag(exif):
    """(5.32) i dati EXIF (Image.Exif().tobytes()) nelle voci di un TIFF -> ([voci principali], [voci della parte Exif]), ognuna
    (numero, tipo, byte). Solo testi e byte: e' tutto quello che SCN ci scrive"""
    from PIL import Image
    ex = Image.Exif(); ex.load(exif)
    def voci(d):
        out = []
        for t, v in d.items():
            if isinstance(v, str): out.append((int(t), 2, v.encode('ascii', 'replace') + b'\0'))
            elif isinstance(v, (bytes, bytearray)): out.append((int(t), 1 if t == 0x9C9C else 7, bytes(v)))
            elif isinstance(v, tuple) and v and all(isinstance(x, int) and 0 <= x < 256 for x in v): out.append((int(t), 1, bytes(v)))
        return sorted(out)
    sotto = voci(ex.get_ifd(0x8769))
    return [v for v in voci(ex) if v[0] not in (0x8769, 700, 34675)], sotto


def write_tiff(path, rgb, dpi=None, icc=None, xmp=None, exif=None):
    """TIFF non compresso a una striscia (8 o 16 bit; RGB, grigio, o uno dei due con la trasparenza in coda): si scrive alla velocita' del disco, senza comprimere.
    Va su un nome temporaneo e poi prende il nome vero: un file a meta' non sembra mai finito."""
    import struct
    if rgb.nbytes > 4.2e9: raise RuntimeError('this image is too big for a TIFF file (more than 4 GB): use a lower resolution')
    ex0, ex1 = _exif_tag(exif) if exif else ([], [])
    a = rgb if rgb.ndim == 3 else rgb[..., None]
    H, W, spp = a.shape
    bps = 16 if a.dtype == np.uint16 else 8
    a = a.astype('<u2' if bps == 16 else np.uint8, copy=False)
    tmp = path + '.parziale'
    with open(tmp, 'wb') as fh:
        fh.write(b'II*\0' + struct.pack('<I', 0))
        a.tofile(fh)
        data_len = W * H * spp * bps // 8
        ifd = fh.tell()
        if ifd % 2: fh.write(b'\0'); ifd += 1
        n_tags = 12 + bool(icc) + (spp in (2, 4)) + bool(xmp) + len(ex0) + bool(ex1); extra = bytearray(); extra_off = ifd + 2 + n_tags * 12 + 4

        def add_extra(b):
            off = extra_off + len(extra); extra.extend(b)
            if len(extra) % 2: extra.extend(b'\0')
            return off
        r = int(round(float(dpi or 300) * 10000))
        tags = [(256, 4, 1, W), (257, 4, 1, H),
                (258, 3, spp, add_extra(struct.pack('<' + 'H' * spp, *([bps] * spp))) if spp > 2 else bps | bps << 16 if spp == 2 else bps),
                (259, 3, 1, 1), (262, 3, 1, 2 if spp >= 3 else 1), (273, 4, 1, 8), (277, 3, 1, spp), (278, 4, 1, H),
                (279, 4, 1, data_len), (282, 5, 1, add_extra(struct.pack('<II', r, 10000))),
                (283, 5, 1, add_extra(struct.pack('<II', r, 10000))), (296, 3, 1, 2)]
        if spp in (2, 4): tags.append((338, 3, 1, 2))                        # l'ultimo canale e' trasparenza
        if xmp: tags.append((700, 1, len(xmp), add_extra(bytes(xmp))))
        if icc: tags.append((34675, 7, len(icc), add_extra(bytes(icc))))      # profilo colore dentro il file
        posto = lambda b: struct.unpack('<I', b.ljust(4, b'\0'))[0] if len(b) <= 4 else add_extra(b)      # fino a 4 byte stanno nella voce stessa
        for t, typ, b in ex0: tags.append((t, typ, len(b), posto(b)))
        if ex1:                                                              # (5.32) la parte Exif: data scritta sulla foto e data di scansione
            v1 = [(t, typ, len(b), posto(b)) for t, typ, b in ex1]
            tags.append((0x8769, 4, 1, add_extra(struct.pack('<H', len(v1)) + b''.join(struct.pack('<HHII', *v) for v in v1) + struct.pack('<I', 0))))
        assert len(tags) == n_tags
        out = struct.pack('<H', len(tags))
        for t, typ, cnt, val in sorted(tags):
            if typ == 3 and cnt == 1: out += struct.pack('<HHIHH', t, typ, cnt, val, 0)
            else: out += struct.pack('<HHII', t, typ, cnt, val)
        fh.write(out + struct.pack('<I', 0)); fh.write(bytes(extra))
        fh.seek(4); fh.write(struct.pack('<I', ifd))
    import upath; upath.al_posto(tmp, path)                                  # (5.33) aperto un attimo da un altro programma: si riprova


def tiff_metti_exif(buf, exif):
    """(5.32) un TIFF gia' scritto (da Pillow, compresso) con in piu' i dati EXIF: Pillow, se gli si danno anche altre voci, li
    lascia fuori e la data scritta sulla foto non arrivava ai programmi. Si riscrive solo l'elenco delle voci, in coda"""
    import struct
    b = bytearray(buf)
    if b[:4] not in (b'II*\0', b'MM\0*'): return bytes(b)
    e = '<' if b[:2] == b'II' else '>'; ex0, ex1 = _exif_tag(exif); ifd = struct.unpack(e + 'I', b[4:8])[0]; n = struct.unpack(e + 'H', b[ifd:ifd + 2])[0]
    V = {struct.unpack(e + 'H', b[ifd + 2 + 12 * i:ifd + 4 + 12 * i])[0]: bytes(b[ifd + 2 + 12 * i:ifd + 14 + 12 * i]) for i in range(n)}; fine = bytes(b[ifd + 2 + 12 * n:ifd + 6 + 12 * n])

    def voce(t, typ, v):
        if len(v) > 4:
            if len(b) % 2: b.append(0)
            v, off = struct.pack(e + 'I', len(b)), v; b.extend(off); return struct.pack(e + 'HHI', t, typ, len(off)) + v
        return struct.pack(e + 'HHI', t, typ, len(v)) + v.ljust(4, b'\0')
    for x in ex0: V[x[0]] = voce(*x)
    if ex1:
        v1 = [voce(*x) for x in ex1]
        if len(b) % 2: b.append(0)
        V[0x8769] = struct.pack(e + 'HHII', 0x8769, 4, 1, len(b)); b.extend(struct.pack(e + 'H', len(v1)) + b''.join(v1) + struct.pack(e + 'I', 0))
    if len(b) % 2: b.append(0)
    b[4:8] = struct.pack(e + 'I', len(b)); b.extend(struct.pack(e + 'H', len(V)) + b''.join(V[t] for t in sorted(V)) + fine)
    return bytes(b)


def bit_veri(a):
    """(5.32) quanti bit porta davvero una lettura: 8 per uint8; per uint16 si guarda se i bit bassi sono sempre zero (12 o 14 bit
    spostati in alto) o solo la copia di quelli alti (8 bit allargati a 16 dal driver). -> 8..16"""
    if a.dtype != np.uint16: return 8
    s = max(1, int((a.size / 3e6) ** 0.5)); v = a[::s, ::s].ravel()
    if not v.size or v.max() == v.min(): return 16                    # tutta uguale: non si puo' dire
    b = int(np.bitwise_or.reduce(v)); z = 0
    while z < 8 and not (b >> z) & 1: z += 1
    if z >= 2: return 16 - z
    for n in (8, 10, 12, 14):
        t = (v >> (16 - n)).astype(np.uint32)
        if np.array_equal((t << (16 - n)) | (t >> (2 * n - 16)), v): return n
    return 16


def otto(a):
    """uint16 -> uint8 arrotondato (0..65535 -> 0..255)"""
    return a if a.dtype == np.uint8 else ((np.arange(65536, dtype=np.uint32) * 255 + 32767) // 65535).astype(np.uint8)[a]


def tiff_dpi(path):
    """Legge la risoluzione direttamente dai tag TIFF (Pillow non apre tutti i TIFF a 48 bit)."""
    import struct
    try:
        with open(path, 'rb') as fh:
            hd = fh.read(8)
            if hd[:2] not in (b'II', b'MM'): return None
            e = '<' if hd[:2] == b'II' else '>'
            off = struct.unpack(e + 'I', hd[4:8])[0]
            fh.seek(off); n = struct.unpack(e + 'H', fh.read(2))[0]
            tags = {}
            for _ in range(n):
                t, typ, cnt, val = struct.unpack(e + 'HHI4s', fh.read(12))
                tags[t] = (typ, cnt, val)
            if 282 not in tags: return None
            typ, cnt, val = tags[282]
            p = fh.tell()
            fh.seek(struct.unpack(e + 'I', val)[0]); num, den = struct.unpack(e + 'II', fh.read(8))
            x = num / den if den else 0
            unit = struct.unpack(e + 'H', tags[296][2][:2])[0] if 296 in tags else 2
            if unit == 3: x *= 2.54
            return float(x) if x >= 100 else None
    except Exception:
        return None


def fix_endian(a):
    """16 bit dal driver: se i byte arrivano nell'ordine sbagliato l'immagine e' rumore. Scelgo l'ordine piu' 'liscio'."""
    if a.dtype != np.uint16: return a
    smp = a[::7, ::7]
    s = smp.astype(np.float32); b = smp.byteswap().astype(np.float32)
    rough = lambda x: float(np.abs(np.diff(x, axis=1)).mean())
    return a.byteswap() if rough(b) < 0.6 * rough(s) else a


def linearize(img, gamma=GAMMA_EPSON):
    return np.power(np.clip(img, 0, 1), gamma, dtype=np.float32)


# ------------------------------------------------------------------ finestre del porta-pellicola
def _window_threshold(lum, dark):
    """Soglia tra plastica del porta-pellicola e zone dove passa luce. Le strisce di negativo sono chiare (soglia fissa
    0.004 lineare); le diapositive dense sono 100 volte piu' scure ma sempre 1000 volte piu' chiare della plastica:
    per loro la soglia si trova da sola (Otsu sui logaritmi), senza mai scendere sotto il rumore."""
    fixed = max(dark * 6, 0.004)
    lg = np.log10(np.clip(lum, 1e-7, 1.0))
    u8 = ((lg + 7) / 7 * 255).astype(np.uint8)
    t, _ = cv2.threshold(u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    otsu = max(10 ** (t / 255 * 7 - 7), dark * 6, 1e-5)
    return min(fixed, otsu)


def free_glass(lum):
    """(4.36) PELLICOLA SUL VETRO, SENZA PORTA-PELLICOLA: intorno alla striscia passa tutta la luce del coperchio, quindi
    la maggior parte della scansione e' luce piena (col porta-pellicola e' plastica nera)."""
    top = float(np.percentile(lum, 99.5)) + 1e-9
    return float((lum > 0.6 * top).mean()) > 0.45


def find_strips_on_glass(lum, dpi, f):
    """(4.36) strisce appoggiate sul vetro: zone piu' scure della luce piena. I fori della perforazione (luce piena) si
    chiudono; le strisce si separano dal vetro anche se sono quasi trasparenti (inizio rullino, fotogrammi chiari)."""
    mm = dpi / 25.4
    glass = float(np.percentile(lum, 90)) + 1e-9
    m = (lum < 0.80 * glass).astype(np.uint8)
    k = max(3, int(round(4 * mm * f))) | 1               # 4 mm: chiude i fori della perforazione e i fotogrammi chiari
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    k2 = max(3, int(round(1.5 * mm * f))) | 1            # via polvere, peli e graffi sul vetro
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k2, k2)))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in cs:
        (cx, cy), (w, h), a = cv2.minAreaRect(c)
        if min(w, h) / f < 6 * mm or max(w, h) / f < 20 * mm: continue
        out.append(((cx / f, cy / f), (w / f, h / f), a))
    out.sort(key=lambda r: (round(r[0][0] / (20 * mm)), r[0][1]))
    return out


def find_windows(lin, dpi):
    """Rettangoli (ruotati) dove passa luce: strisce di pellicola o diapositive. lin = immagine lineare (anche ridotta)."""
    mm = dpi / 25.4
    f = min(1.0, 150.0 / dpi)
    small = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else lin
    lum = small.max(2)
    if free_glass(lum):
        return find_strips_on_glass(lum, dpi, f)
    dark = np.percentile(lum, 5)                         # plastica del porta-pellicola
    thr = _window_threshold(lum, dark)
    m = (lum > thr).astype(np.uint8)
    k = max(3, int(3 * mm * f)) | 1                      # chiude le parti dense dentro i fotogrammi
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in cs:
        (cx, cy), (w, h), a = cv2.minAreaRect(c)
        if min(w, h) / f < 15 * mm or max(w, h) / f < 20 * mm: continue
        out.append(((cx / f, cy / f), (w / f, h / f), a))
    out.sort(key=lambda r: (round(r[0][0] / (20 * mm)), r[0][1]))
    return out


SLIDE_WIN = (22.5, 34.3)      # finestra del telaietto standard 5x5 cm, in mm
MOUNT_MM = (44.0, 53.0)       # lato del telaietto (50 mm nominali) come lo vede lo scanner


def find_mounts(lin, dpi):
    """Telaietti delle diapositive: la luce filtra lungo i bordi del telaietto e disegna un quadrato sottile (~50 mm)
    piu' chiaro della plastica. Ritorna i rettangoli (centro, (w, h), angolo) dei telaietti trovati."""
    mm = dpi / 25.4
    f = min(1.0, 150.0 / dpi)
    small = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else lin
    lum = small.max(2)
    dark = float(np.percentile(lum, 5))
    thr = max(dark * 20, 1e-5)
    m = (lum > thr).astype(np.uint8)
    k = max(3, int(round(2.5 * mm * f))) | 1
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in cs:
        (cx, cy), (w, h), a = cv2.minAreaRect(c)
        wm, hm = w / f / mm, h / f / mm
        if MOUNT_MM[0] <= wm <= MOUNT_MM[1] and MOUNT_MM[0] <= hm <= MOUNT_MM[1]:
            out.append(((cx / f, cy / f), (w / f, h / f), a))
    out.sort(key=lambda r: (round(r[0][0] / (20 * mm)), r[0][1]))
    return out


def snap_slides(wins, mounts, mm):
    """Diapositive: una finestra per telaietto, grande come la finestra standard (22,5 x 34,3 mm) e centrata sul
    telaietto. Cosi' anche una diapositiva densa (quasi nera in anteprima) viene presa intera, e non ne manca nessuna."""
    if not mounts: return wins
    def inside(w, mnt):
        (cx, cy), (mw, mh), _ = mnt
        return abs(w[0][0] - cx) < mw / 2 and abs(w[0][1] - cy) < mh / 2
    # orientamento: dalle finestre trovate (lato lungo in x o in y); se nessuna e' chiara, lato lungo come il telaietto
    votes = []
    for w in wins:
        (_, _), (ww, wh), a = w
        if abs(a) > 45: ww, wh = wh, ww
        if max(ww, wh) / max(1.0, min(ww, wh)) > 1.2: votes.append(ww > wh)
    landscape = (sum(votes) * 2 >= len(votes)) if votes else True
    out, used = [], set()
    for mnt in mounts:
        (cx, cy), (mw, mh), _ = mnt
        mine = [i for i, w in enumerate(wins) if inside(w, mnt)]
        used.update(mine)
        ori = landscape
        if len(mine) == 1:
            (_, _), (ww, wh), a = wins[mine[0]]
            if abs(a) > 45: ww, wh = wh, ww
            if max(ww, wh) / max(1.0, min(ww, wh)) > 1.2: ori = ww > wh
        W, H = (SLIDE_WIN[1] * mm, SLIDE_WIN[0] * mm) if ori else (SLIDE_WIN[0] * mm, SLIDE_WIN[1] * mm)
        out.append(((cx, cy), (W, H), 0.0))
    out += [w for i, w in enumerate(wins) if i not in used]      # finestre fuori dai telaietti (strisce nello stesso vetro)
    out.sort(key=lambda r: (round(r[0][0] / (20 * mm)), r[0][1]))
    return out


def strip_matrix(rect):
    """Matrice che porta la finestra in verticale (lato lungo), inizio striscia in alto come sul vetro."""
    (cx, cy), (w, h), a = rect
    if w > h: w, h = h, w; a += 90
    W, H = int(round(w)), int(round(h))
    M = cv2.getRotationMatrix2D((cx, cy), a, 1.0)
    M[0, 2] += W / 2 - cx; M[1, 2] += H / 2 - cy
    Mi = cv2.invertAffineTransform(M)
    top = Mi @ np.array([W / 2, 0, 1.0]); bot = Mi @ np.array([W / 2, H, 1.0])
    d = bot - top
    if (abs(d[1]) >= abs(d[0]) and d[1] < 0) or (abs(d[0]) > abs(d[1]) and d[0] < 0):
        R = np.array([[-1, 0, W], [0, -1, H], [0, 0, 1.0]])
        M = (R @ np.vstack([M, [0, 0, 1]]))[:2]
    return M, W, H


def warp(img, M, W, H, x0=0, y0=0, w=None, h=None, interp=cv2.INTER_LANCZOS4):
    """Estrae dalla scansione la zona (x0,y0,w,h) del sistema 'striscia' definito da M."""
    T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1.0]])
    Mf = (T @ np.vstack([M, [0, 0, 1]]))[:2]
    return cv2.warpAffine(img, Mf, (int(w or W), int(h or H)), flags=interp, borderMode=cv2.BORDER_REPLICATE)


# ------------------------------------------------------------------ base della pellicola e fotogrammi
def film_base(strips_lin):
    """Colore della pellicola non impressionata: la zona piu' chiara e uniforme lungo la striscia (testa, coda, spazi)."""
    px = []
    for s in strips_lin:
        rm = np.median(s.mean(2), 1)
        top = np.percentile(rm, 97)
        sel = rm >= top * 0.97
        if sel.sum() > 3:
            px.append(np.median(s[sel].reshape(-1, 3), 0))
    if px: return np.median(np.array(px), 0)
    allp = np.concatenate([s.reshape(-1, 3) for s in strips_lin])
    return np.percentile(allp, 99.7, axis=0)


def gapness(strip_lin, base, kind):
    """Per ogni riga della striscia: quanto somiglia allo spazio tra due fotogrammi (0..1)."""
    h, w = strip_lin.shape[:2]
    core = strip_lin[:, int(w * 0.12):int(w * 0.88)]
    if kind == 'diapo':
        lum = core.max(2)
        ref = np.percentile(lum, 99)
        return np.clip(1 - (lum / (ref * 0.08 + 1e-6)), 0, 1).mean(1)
    d = np.log10(np.clip(core, 1e-6, None) / np.clip(base, 1e-6, None))
    return (np.abs(d).max(2) < 0.06).mean(1)


def segment_frames(g, mm, family, kind, only=None):
    """Divide la striscia in fotogrammi. g = gapness per riga. -> [(y0, y1)], formato riconosciuto."""
    n = len(g)
    gs = cv2.GaussianBlur(g.reshape(-1, 1).astype(np.float32), (1, 0), sigmaX=0.1, sigmaY=max(1.0, 0.25 * mm)).ravel()
    is_gap = gs > 0.6
    runs = []
    y = 0
    while y < n:
        if not is_gap[y]:
            y0 = y
            while y < n and not is_gap[y]: y += 1
            runs.append((y0, y))
        y += 1
    runs = [r for r in runs if r[1] - r[0] > 5 * mm]
    fmts = FORMATS_35 if family == '35' else FORMATS_120
    if only in fmts: fmts = {only: fmts[only]}
    if not runs: return [], None
    lens = np.array([r[1] - r[0] for r in runs]) / mm
    best, bscore = None, 1e9
    for name, L in fmts.items():
        k = np.maximum(1, np.round(lens / (L + 2.0)))
        err = np.abs(lens - (k * L + (k - 1) * 2.0)).mean() / L + 0.02 * (k - 1).sum()
        if err < bscore: best, bscore = name, err
    L = fmts[best] * mm
    frames = []
    for y0, y1 in runs:
        ln = y1 - y0
        k = max(1, int(round(ln / (L + 2 * mm))))
        if k == 1:
            if ln < 0.6 * L: continue                    # pezzetto: luce di bordo o polvere
            if abs(ln - L) <= 0.05 * L:
                frames.append((y0, y1))                  # bordi netti: li tengo come sono
            else:
                c = (y0 + y1) / 2                        # bordo sfumato o fotogramma sottoesposto: misura del formato
                frames.append((int(round(c - L / 2)), int(round(c + L / 2))))
        else:
            step = ln / k                                # fotogrammi attaccati o spazio molto denso: divido col passo
            for j in range(k):
                c = y0 + step * (j + 0.5)
                frames.append((int(round(c - L / 2)), int(round(c + L / 2))))
    frames = [(max(0, a), min(n, b)) for a, b in frames if b - a > 0.5 * L]
    return frames, best


def segment_fixed(strip_lin, mm, base, kind, Lmm, gmin=0.8, gmax=8.0):
    """Formato SCELTO (lunghezza Lmm nota): scelgo gli spazi tra i fotogrammi con distanza tra Lmm+gmin e Lmm+gmax mm,
    massimizzando quanto sembrano spazi. Il passo puo' cambiare da foto a foto (dorsi 120 e macchine a leva)."""
    n = strip_lin.shape[0]
    I = image_profile(strip_lin, base, mm)
    S = gap_scores(I, mm, 1.5 * mm)
    L = Lmm * mm; lo, hi = int((Lmm + gmin) * mm), int((Lmm + gmax) * mm)
    pad = hi
    N = n + 2 * pad
    Sx = np.zeros(N, np.float32); Sx[pad:pad + n] = np.clip(S, -1, None)
    best = np.full(N, -1e9, np.float32); prev = np.full(N, -1, np.int64)
    K = pad + int(L * 0.55); best[:K] = Sx[:K]                            # il primo spazio puo' stare anche prima dell'inizio
    for y in range(lo, N):
        a, b = y - hi, y - lo + 1
        a = max(0, a)
        if b <= a: continue
        j = a + int(np.argmax(best[a:b]))
        v = best[j] + Sx[y]
        if v > best[y]: best[y] = v; prev[y] = j
    end0 = pad + n - int(L * 0.55)
    y = end0 + int(np.argmax(best[end0:]))
    gaps = []
    while y >= 0:
        gaps.append(y - pad); y = prev[y]
    gaps = gaps[::-1]
    frames = []
    for k in range(len(gaps) - 1):
        cen = (gaps[k] + gaps[k + 1]) / 2
        y0, y1 = cen - L / 2, cen + L / 2
        vis0, vis1 = max(0, y0), min(n, y1)
        if vis1 - vis0 < 0.45 * L: continue
        seg = strip_lin[int(vis0):int(vis1)]
        v = np.log10(np.clip(seg[:, int(seg.shape[1] * .15):int(seg.shape[1] * .85)].mean(2), 1e-5, None))
        if np.std(v) < 0.012: continue
        frames.append((y0, y1, y0 < -0.6 * mm or y1 > n + 0.6 * mm))
    return frames


def image_profile(strip_lin, base, mm):
    """Quanta 'immagine' c'e' in ogni riga: 0 = base nuda e uniforme (spazio tra fotogrammi)."""
    w = strip_lin.shape[1]
    c = strip_lin[:, int(w * 0.08):int(w * 0.92)]
    b = np.asarray(base if base is not None else np.percentile(c.reshape(-1, 3), 99.5, axis=0), np.float32)
    D = np.log10(np.clip(b, 1e-5, None) / np.clip(c, 1e-5, None)).mean(2)       # densita' sopra la base
    sd = D.std(1)
    hi = np.percentile(np.abs(D), 75, axis=1)                                     # anche righe uniformi ma dense = immagine
    I = sd + 0.5 * hi
    I = cv2.GaussianBlur(I.reshape(-1, 1).astype(np.float32), (1, 0), max(0.6, 0.15 * mm)).ravel()
    return I / (np.percentile(I, 90) + 1e-6)

def gap_scores(I, mm, gw):
    """Per ogni riga: (immagine ai due lati) - (immagine nello spazio). Positivo = spazio tra due fotogrammi."""
    n = len(I); cu = np.concatenate([[0], np.cumsum(I)])
    def band(a, b):
        a = np.clip(a, 0, n); b = np.clip(b, 0, n)
        return (cu[b] - cu[a]) / np.maximum(1, b - a), (b - a)
    y = np.arange(n)
    h = max(1, int(round(gw / 2)))
    g, _ = band(y - h, y + h + 1)
    f0, f1 = int(round(gw / 2 + 0.4 * mm)), int(round(gw / 2 + 2.8 * mm))
    L, nl = band(y - f1, y - f0); R, nr = band(y + f0, y + f1)
    # ai bordi della finestra un lato manca: conta solo quello che c'e'
    side = np.where((nl > 0) & (nr > 0), np.minimum(L, R) * 0.6 + (L + R) * 0.2, np.maximum(L, R) * 0.5)
    return side - g

def segment_35v2(strip_lin, mm, base, kind, Lmm=36.0, prange=(37.0, 39.8)):
    n = strip_lin.shape[0]
    I = image_profile(strip_lin, base, mm)
    best = None
    for gw_mm in (1.0,):
        gw = gw_mm * mm
        S = gap_scores(I, mm, gw)
        cS = S
        for p_mm in np.arange(prange[0], prange[1], 0.05):
            p = p_mm * mm
            for o in np.arange(0, p, max(1.0, 0.1 * mm)):
                c = o + np.arange(-1, int(n / p) + 2) * p
                c = c[(c >= 0.5 * mm) & (c < n - 0.5 * mm)].astype(int)
                if len(c) < 2: continue
                sc = cS[c].mean()
                if best is None or sc > best[0]: best = (sc, p, o, S)
    sc, p, o, S = best
    # rifinitura di ogni spazio (+-0,8 mm) solo dove il segnale e' netto
    cs = o + np.arange(-2, int(n / p) + 3) * p
    r = int(0.8 * mm)
    ref = []
    for c in cs:
        ci = int(round(c))
        a, b = max(0, ci - r), min(n, ci + r + 1)
        if b - a > 2 and 0 <= ci < n:
            j = a + int(np.argmax(S[a:b]))
            if S[j] > 0.35 and S[j] > S[min(max(ci, 0), n - 1)] + 0.1: ci = j
        ref.append(ci if 0 <= c < n else c)
    Lp = Lmm * mm
    frames = []
    for k in range(len(ref) - 1):
        cen = (ref[k] + ref[k + 1]) / 2
        y0, y1 = cen - Lp / 2, cen + Lp / 2
        vis0, vis1 = max(0, y0), min(n, y1)
        if vis1 - vis0 < 0.45 * Lp: continue
        seg = strip_lin[int(vis0):int(vis1)]
        v = np.log10(np.clip(seg[:, int(seg.shape[1] * .15):int(seg.shape[1] * .85)].mean(2), 1e-5, None))
        if np.std(v) < 0.012: continue
        part = y0 < -0.6 * mm or y1 > n + 0.6 * mm
        frames.append((y0, y1, part))
    return frames, p / mm, sc


def segment_35(strip_lin, mm, base, kind):
    """35 mm: cerco gli SPAZI tra i fotogrammi con un pettine a passo costante (il passo lo decide la macchina).
    Funziona anche con fotogrammi quasi trasparenti o quasi neri: decidono gli spazi dove c'e' immagine ai due lati."""
    fr, p, sc = segment_35v2(strip_lin, mm, base, kind, 36.0, (37.0, 39.8))
    try:
        # mezzo formato: stesso segnale a passo meta'. Lo scelgo solo se a meta' di ogni 24x36 c'e' davvero uno spazio
        I = image_profile(strip_lin, base, mm); S = gap_scores(I, mm, 1.0 * mm)
        mids = [int((y0 + y1) / 2) for y0, y1, pt in fr if not pt and 0 <= (y0 + y1) / 2 < len(S)]
        if mids and np.mean(S[mids]) > max(0.3, 0.6 * sc):
            fh, ph, sh = segment_35v2(strip_lin, mm, base, kind, 18.0, (18.6, 20.2))
            return fh, 'mezzo formato'
    except Exception:
        pass
    return fr, '24x36'


def lateral_edges(fr, base, kind, across):
    """Bordi del fotogramma attraverso la striscia: dove finisce l'immagine e comincia la base (o la plastica)."""
    w = fr.shape[1]
    lum = fr.max(2)
    holder = lum < max(np.percentile(lum, 1) * 3, 1e-3)
    if base is not None and kind != 'diapo':
        d = np.log10(np.clip(fr, 1e-6, None) / np.clip(base, 1e-6, None))
        isbase = np.abs(d).max(2) < 0.06
    else:
        isbase = np.zeros_like(holder)
    col = (~(holder | isbase)).mean(0)
    sm = np.convolve(col, np.ones(5) / 5, mode='same')
    good = np.where(sm > 0.5)[0]
    exp_w = min(across, w)
    if len(good) and abs((good[-1] - good[0]) - exp_w) < 0.08 * exp_w:
        return int(good[0]), int(good[-1]) + 1
    c = (good[0] + good[-1]) / 2 if len(good) and (good[-1] - good[0]) > exp_w else w / 2
    return int(max(0, round(c - exp_w / 2))), int(min(w, round(c + exp_w / 2)))


def classify(strip_w_mm):
    return '35' if strip_w_mm < 40 else '120'


def guess_kind(strips):
    allp = np.concatenate([s[::4, ::4].reshape(-1, 3) for s in strips])
    bright = allp[allp.max(1) >= np.percentile(allp.max(1), 90)]          # (5.34) >=: con la base satura (tutta uguale) non restava niente
    r, g, b = np.median(bright, 0) + 1e-6
    if r / b > 2.0 and r / g > 1.25: return 'colore'           # base arancione
    lum = allp.max(1)
    dark_frac = (lum < np.percentile(lum, 99) * 0.05).mean()
    sat = (allp.max(1) - allp.min(1)) / (allp.max(1) + 1e-6)
    if dark_frac > 0.08 and np.median(sat) > 0.08: return 'diapo'
    return 'bn'


# ------------------------------------------------------------------ conversione
def roll_stats(frames_lin, kind, base):
    """Misure del RULLINO (su copie ridotte di tutti i fotogrammi): stesso colore per tutte le foto."""
    eps = 1e-6
    st = {'kind': kind}
    if kind == 'diapo':
        allp = np.concatenate([f.reshape(-1, 3) for f in frames_lin])
        white = np.percentile(allp, 99.7, axis=0)
        wb = white.mean() / np.clip(white, eps, None); wb = 1 + 0.5 * (wb - 1)
        st.update(white=white, black=np.percentile(allp, 0.05, axis=0), wb=wb)
        return st
    if base is None:
        base = np.percentile(np.concatenate([f.reshape(-1, 3) for f in frames_lin]), 99.8, axis=0)
    D = [_density(f, base, kind) for f in frames_lin]
    # (4.62) i fotogrammi sbagliati (sottoesposti, sovraesposti, velati, piatti) non decidono luce e colore del rullino:
    # una foto quasi vuota o bruciata spostava nero, bianco e colore di tutte le altre
    per = [_frame_class(d) for d in D]
    _classify_roll(per)
    keep = [i for i, p in enumerate(per) if p['classe'] == 'normale']
    if len(keep) < max(2, (len(D) + 2) // 3): keep = list(range(len(D)))          # troppo pochi normali: tutti

    def misura(idx):
        samp = np.concatenate([D[i].reshape(-1, 3) for i in idx])
        lo = np.percentile(samp, 0.1, axis=0); hi = np.percentile(samp, 99.85, axis=0)
        span = np.clip(hi - lo, 0.05, None)
        n_all = (samp - lo) / span
        mid = (n_all.mean(1) > 0.25) & (n_all.mean(1) < 0.75)
        off = np.zeros(3)
        if mid.sum() > 1000 and kind != 'bn':
            mch = n_all[mid].mean(0); off = (mch.mean() - mch) * MEDI_W
        return lo, span, off
    lo, span, off = misura(keep)
    # (4.62) luce al tungsteno: una foto normale molto piu' calda delle altre del rullino (rosso contro blu) e' una
    # lampadina, non la pellicola: quella foto si corregge di piu' (0,7 dello scarto) e non entra nel colore del rullino.
    # Soglie in unita' del rullino (la sua escursione di densita'), non in densita' assolute: ogni scanner e ogni driver
    # danno densita' su scale diverse (il V600 a 48 bit le comprime), un minilab calibrato no.
    if kind == 'colore' and len(keep) >= 2:
        croma = np.median(np.array([per[i]['croma'] for i in keep]), axis=0)
        sm = float(np.mean(span))
        for i in keep:
            p = per[i]
            if per[i]['classe'] != 'normale': continue
            sc = (p['croma'] - croma) / sm
            if sc[0] - sc[2] > TUNGSTEN_THR:
                p['tungsteno'] = True
                p['extra'] = (-np.clip(sc, -TUNGSTEN_LIM, TUNGSTEN_LIM) * TUNGSTEN_W).tolist()
        k2 = [i for i in keep if not per[i].get('tungsteno')]
        if 2 <= len(k2) < len(keep): lo, span, off = misura(k2); keep = k2
    st.update(base=np.asarray(base, np.float64), lo=lo, span=span, off=off,
              frames=[{k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in p.items()} for p in per],
              usati=len(keep))
    return st


# (5.34) il colore del rullino lo decidono nero e bianco di ogni canale; il grigio medio solo per un terzo. Con 0,6 un prato, un muro o
# un cielo grandi spostavano tutte le foto: strumenti/prova_bilanciamento.py, 64 rullini simulati, la dominante sui grigi cala da 6,2 a 5,7 dE.
MEDI_W = 0.3
# (4.62) le classi del rullino e la luce al tungsteno: idea e soglie da filmscan di TheTartalex
# (github.com/TheTartalex/gretag_masterflex, MIT), a sua volta ripresa dal Digital EyeTech dei minilab Kodak.
# Le loro soglie (0,15 e 0,30 D su un C-41 con circa 1,1 D di escursione) qui sono in frazioni dell'escursione.
TUNGSTEN_THR, TUNGSTEN_W, TUNGSTEN_LIM = 0.14, 0.70, 0.27       # peso 0,7 (loro 0,8): meglio un filo caldo che freddo


def _frame_class(d):
    """Misure di un fotogramma in densita' sopra la base, sul 60% centrale (i bordi sono pellicola nuda e cornice)."""
    h, w = d.shape[:2]; my, mx = int(h * 0.2), int(w * 0.2)
    c = d[my:h - my or h, mx:w - mx or w][::2, ::2].reshape(-1, 3)
    dm = c.mean(1)
    use = (dm > 0.04) & (dm < 3.0)
    sel = c[use] if use.sum() >= 50 else c
    m = sel.mean(0)
    return dict(livello=float(m.mean()), croma=m - m.mean(), minimo=float(np.percentile(dm, 2)),
                escursione=float(np.percentile(dm, 98) - np.percentile(dm, 2)), classe='normale')


def _classify_roll(per):
    """Sottoesposto, sovraesposto, velato, piatto o normale, SOLO rispetto al rullino: le densita' assolute cambiano da
    scanner a scanner, e un rullino intero un po' chiaro non e' fatto di foto tutte sottoesposte. Con meno di tre foto non
    c'e' niente da confrontare: tutte normali."""
    if len(per) < 3: return
    med = max(1e-3, float(np.median([p['livello'] for p in per])))
    med_esc = max(1e-3, float(np.median([p['escursione'] for p in per])))
    med_min = float(np.median([p['minimo'] for p in per]))
    for p in per:
        r = p['livello'] / med
        if r < 0.45: p['classe'] = 'sottoesposto'
        elif r > 3.0: p['classe'] = 'sovraesposto'
        elif p['minimo'] > med_min + 0.6 * med and p['escursione'] < med_esc: p['classe'] = 'velato'
        elif p['escursione'] < 0.35 * med_esc: p['classe'] = 'piatto'


def frame_stats(st, i):
    """(4.62) Le misure del rullino per il fotogramma i: uguali per tutti, tranne la correzione della luce al tungsteno."""
    try:
        p = (st or {}).get('frames') or []
        if i is None or not (0 <= i < len(p)) or not p[i].get('extra'): return st
        return dict(st, off=np.asarray(st['off']) + np.asarray(p[i]['extra']))
    except Exception:
        return st


def frame_note(st, i):
    """(4.62) per il catalogo e il registro: classe del fotogramma nel rullino, e se c'era la luce al tungsteno."""
    try:
        p = st['frames'][i]
        return {'classe': p['classe'], **({'tungsteno': True} if p.get('tungsteno') else {})}
    except Exception:
        return None


def _density(f, base, kind):
    d = np.log10(np.clip(base, 1e-6, None) / np.clip(f, 1e-6, None))
    if kind == 'bn': d = np.repeat(d.mean(2, keepdims=True), 3, 2)
    return d


# ------------------------------------------------------------------ profili pellicola
# I preset per pellicola sono stati tolti: la conversione si misura sul rullino stesso. Resta solo 'generica'.
PROFILES = {'generica': dict(nome='Generica (automatica)', tipo=None)}


def profile(key=None):
    return PROFILES['generica']


def stats_for(st, crops, base, prof, kind):
    return st


def measure_m(f, st, prof=None):
    """Esposizione del fotogramma (per la stampa automatica fotogramma per fotogramma)."""
    return frame_exposure((_density(f, st['base'], st['kind']) - st['lo']) / st['span'] + st['off']) if st['kind'] != 'diapo' else None


def measure_auto(f, st):
    """(4.37) AUTO: luce e contrasto di QUESTO fotogramma, come uno stampatore che sceglie tempo e gradazione della carta
    per ogni foto. Il nero piu' profondo della foto va quasi al nero della carta, la luce piu' alta quasi al bianco, i
    toni medi restano nel mezzo; il colore resta quello del rullino. Gradazione limitata (0,7-1,9): una foto nella
    nebbia resta morbida, non diventa un muro di grana. -> (gain, shift) da usare come n' = gain * n + shift."""
    if st['kind'] == 'diapo':
        y = f.mean(2)[::2, ::2]
        lo, hi = np.percentile(y, 0.3), np.percentile(y, 99.7)
        return ('diapo', float(lo), float(hi))
    n = ((_density(f, st['base'], st['kind']) - st['lo']) / st['span'] + st['off']).mean(2)[::2, ::2]
    lo, hi = float(np.percentile(n, 0.4)), float(np.percentile(n, 99.6))
    med = float(np.median(n))
    gain = float(np.clip(0.90 / max(0.05, hi - lo), 0.85, 1.9))
    # due richieste: il centro dell'intervallo a 0,53 (nero e bianco pieni) e la mediana a 0,62 (toni medi giusti)
    s_rng = 0.53 - gain * (lo + hi) / 2
    s_med = 0.62 - gain * med
    if gain * (hi - lo) <= 1.02:
        # c'e' posto per tutto: luci che non si bruciano, ombre che non si chiudono
        shift = min(max(0.35 * s_rng + 0.65 * s_med, 0.02 - gain * lo), 1.04 - gain * hi)
        # ...ma i toni medi (le persone) non scendono mai molto sotto il giusto per salvare un cielo
        shift = float(np.clip(shift, s_med - 0.06, s_med + 0.10))
    else:
        # controluce, cielo bianco: conta la gente, non il cielo -> toni medi giusti, il cielo puo' andare al bianco
        shift = s_med
    return (round(gain, 4), round(float(shift), 4))


def convert_frame(f, st, exposure=True, exp_stops=0.0, contrast=1.0, m=None, temp=0.0, prof=None, auto=None, tint=0.0):
    """Un fotogramma lineare 0..1 -> sRGB 0..1 con le misure del rullino.
    exp_stops / contrast / temp: le manopole. m: esposizione gia' misurata (per lavorare a pezzi).
    prof con dati: inversione con le curve sensitometriche della pellicola.
    tint (5.24): + magenta, - verde."""
    if st['kind'] == 'diapo':
        x = np.clip((f - st['black']) * st['wb'] / np.clip(st['white'] - st['black'], 1e-6, None), 0, 1)
        if auto and auto[0] == 'diapo':                          # (4.37) AUTO: livelli di questa diapositiva
            w_ = float(np.mean((np.asarray(st['white']) - np.asarray(st['black']))))
            lo_ = max(0.0, (auto[1] - float(np.mean(st['black']))) / max(1e-6, w_))
            hi_ = min(1.0, (auto[2] - float(np.mean(st['black']))) / max(1e-6, w_))
            if hi_ - lo_ > 0.05: x = np.clip((x - lo_) / (hi_ - lo_), 0, 1)
        if contrast != 1.0: x = 0.18 * np.power(np.clip(x, 1e-6, None) / 0.18, contrast)
        if temp: x = x * np.array([1 + 0.12 * temp, 1.0, 1 - 0.12 * temp], np.float32)
        if tint: x = x * np.array([1.0, 1 - 0.10 * tint, 1.0], np.float32)          # (5.24) + magenta, - verde
        return _srgb(x * (2 ** exp_stops))
    n = (_density(f, st['base'], st['kind']) - st['lo']) / st['span'] + st['off']
    if auto and auto[0] != 'diapo':
        n = n * auto[0] + auto[1]                                # (4.37) AUTO: luce e gradazione misurate su questa foto
    elif exposure:
        # ogni foto la sua esposizione (come lo stampatore), ma il colore resta quello del rullino
        if m is None: m = frame_exposure(n)
        n = n + (0.62 - m) * 0.7
    if contrast != 1.0: n = 0.62 + (n - 0.62) * contrast        # come cambiare gradazione della carta
    if temp and st['kind'] != 'bn':                              # filtri colore dell'ingranditore: caldo / freddo
        n = n + np.array([0.035 * temp, 0.0, -0.035 * temp], np.float32)
    if tint and st['kind'] != 'bn':                              # (5.24) tinta: + magenta, - verde (filtro M dell'ingranditore)
        n = n + np.array([0.0, -0.030 * tint, 0.0], np.float32)
    lin = np.power(10.0, (n - 1.0) * 2.4)               # 'carta' di circa 8 stop
    return _srgb(_tone(lin, exp_stops))


def neutro_qui(f, st, exp=1.0, auto=None):
    """(5.34) CONTAGOCCE: il punto f (lineare 0..1, RGB) di un fotogramma doveva essere grigio -> (temp, tint) dei cursori, senza limiti"""
    f = np.asarray(f, np.float32).reshape(1, 1, 3)
    if st['kind'] == 'diapo':
        x = np.clip((f - st['black']) * st['wb'] / np.clip(st['white'] - st['black'], 1e-6, None), 1e-4, None).ravel() ** exp
        t = (x[2] - x[0]) / (x[2] + x[0]) / 0.12; tt = float(np.clip(t, -1, 1)); return float(t), float((1 - (x[0] * (1 + .12 * tt) + x[2] * (1 - .12 * tt)) / 2 / x[1]) / 0.10)
    n = ((_density(f, st['base'], st['kind']) - st['lo']) / st['span'] + st['off']).ravel() * (auto[0] if auto else 1.0) * exp
    return float((n[2] - n[0]) / 0.07), float((n[1] - (n[0] + n[2]) / 2) / 0.030)


def _inner(f, k=0.04):
    """il fotogramma senza il filo di pellicola o di bordo attorno (per le misure)"""
    h, w = f.shape[:2]; dy, dx = int(h * k), int(w * k)
    return f[dy:h - dy or h, dx:w - dx or w]


def frame_exposure(n):
    return float(np.median(n.mean(2)[::4, ::4]))


def convert_big(raw, mx, gamma, st, exp_stops=0.0, contrast=1.0, rows=768, temp=0.0, prof=None, auto=False, info=None, tint=0.0):
    """Come convert_frame ma a strisce di righe: un fotogramma a 6400 dpi (55 Mpx) non riempie la memoria. Esce uint16.
    auto=True: luce e contrasto misurati su questo fotogramma (measure_auto); le manopole restano come ritocco sopra."""
    step = max(1, int(np.ceil(np.sqrt(raw.shape[0] * raw.shape[1] / 2.5e6))))
    small = linearize(raw[::step, ::step].astype(np.float32) / mx, gamma)
    m = measure_m(small, st, prof)
    au = measure_auto(_inner(small), st) if auto else None
    if info is not None and au: info['auto'] = au
    fast = _convert_lut(raw, mx, gamma, st, exp_stops, contrast, m, temp, prof, rows, auto=au, tint=tint)
    if fast is not None: return fast
    out = np.empty(raw.shape[:2] + (3,), np.uint16)

    def strip(y):
        lin = linearize(raw[y:y + rows].astype(np.float32) / mx, gamma)
        out[y:y + rows] = to16(convert_frame(lin, st, True, exp_stops, contrast, m=m, temp=temp, prof=prof, auto=au, tint=tint))
    _parallel(strip, range(0, raw.shape[0], rows))
    return out


def _convert_lut(raw, mx, gamma, st, exp_stops, contrast, m, temp, prof, rows=768, auto=None, tint=0.0):
    """Stessa conversione di convert_frame, ma calcolata UNA volta per ognuno dei 65536 valori possibili e poi applicata
    con una tabella: su un 6x9 a 4000 dpi (115 Mpx) passa da decine di secondi a uno o due.
    Vale perche' ogni canale in uscita dipende solo dal suo valore (colore, diapositive) o, nel bianco e nero, solo
    dalla densita' media dei tre canali. I profili a dati (se mai tornassero) usano la via normale."""
    try:
        if raw.dtype not in (np.uint16, np.uint8) or raw.ndim != 3 or raw.shape[2] != 3: return None
        N = 65536 if raw.dtype == np.uint16 else 256
        v = np.arange(N, dtype=np.float32)
        ramp = linearize(np.repeat(v[:, None, None], 3, axis=2) / mx, gamma)              # (N,1,3)
        out = np.empty(raw.shape[:2] + (3,), np.uint16)
        if st['kind'] != 'bn':
            lut = to16(convert_frame(ramp, st, True, exp_stops, contrast, m=m, temp=temp, prof=prof, auto=auto, tint=tint))[:, 0, :]
            lut = np.ascontiguousarray(lut.T)                                              # (3,N)

            def strip(y):
                r = raw[y:y + rows]
                for c in range(3): out[y:y + rows, :, c] = lut[c][r[..., c]]
        else:
            # b/n: densita' per canale da tabella, media, poi la curva da una seconda tabella sulla densita'
            D = _density(ramp, st['base'], 'colore')[:, 0, :].astype(np.float32)          # (N,3)
            D = np.ascontiguousarray(D.T)
            dmin, dmax = float(D.min()), float(D.max())
            if not np.isfinite(dmin) or not np.isfinite(dmax) or dmax - dmin < 1e-6: return None
            K = 65536; dk = dmin + (dmax - dmin) * np.arange(K, dtype=np.float64) / (K - 1)
            lb = float(np.mean(np.log10(np.clip(np.broadcast_to(np.asarray(st['base'], np.float64), (3,)), 1e-6, None))))
            x = np.power(10.0, lb - dk).astype(np.float32)                                 # grigio con quella densita'
            G = to16(convert_frame(np.repeat(x[:, None, None], 3, axis=2), st, True, exp_stops, contrast, m=m, temp=temp, prof=prof, auto=auto))[:, 0, :]
            scale = (K - 1) / (dmax - dmin)

            def strip(y):
                r = raw[y:y + rows]
                d = (D[0][r[..., 0]] + D[1][r[..., 1]] + D[2][r[..., 2]]) * np.float32(1 / 3)
                idx = np.clip(((d - dmin) * scale + 0.5).astype(np.int32), 0, K - 1)
                out[y:y + rows] = G[idx]
        _parallel(strip, range(0, raw.shape[0], rows))
        return out
    except Exception:
        return None


def _parallel(fn, items):
    """Strisce indipendenti su tutti i processori (numpy e OpenCV lavorano fuori dal GIL)."""
    items = list(items)
    workers = max(1, min(len(items), (os.cpu_count() or 2)))
    if workers == 1:
        for it in items: fn(it)
        return
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(workers) as ex:
        for _ in ex.map(fn, items): pass


def sharpen16(img, amount, dpi, rows=1024):
    """Nitidezza (maschera di contrasto) a strisce di righe: raggio in proporzione ai dpi, come la grana."""
    if amount <= 0: return img
    sig = max(0.6, 1.1 * dpi / 2400.0)
    pad = int(sig * 4) + 2
    out = np.empty_like(img)

    def strip(y):
        a, b = max(0, y - pad), min(img.shape[0], y + rows + pad)
        t = img[a:b].astype(np.float32)
        bl = cv2.GaussianBlur(t, (0, 0), sig)
        r = np.clip(t + amount * (t - bl), 0, 65535)
        out[y:min(img.shape[0], y + rows)] = r[y - a:y - a + min(rows, img.shape[0] - y)].astype(np.uint16)
    _parallel(strip, range(0, img.shape[0], rows))
    return out


# ---------------------------------------------------------------- (5.32) i comandi della pellicola cambiati dopo la scansione
# di TheTartalex (pull request #1), adattata: serve alla modalita' esperto del pannello R (esperto.py)
RITOCCHI = {'luce': (-2.0, 2.0, 0.0), 'contrasto': (0.5, 2.0, 1.0), 'temp': (-1.0, 1.0, 0.0), 'tinta': (-1.0, 1.0, 0.0), 'nitid': (0.0, 2.0, 0.0)}


def ritocchi(v):
    """exposure, contrast, temp, tint, sharpen: completi e dentro i limiti dei cursori della pellicola"""
    o = {}
    for k, (lo, hi, d) in RITOCCHI.items():
        try: x = float((v or {}).get(k, d))
        except (TypeError, ValueError): x = d
        o[k] = round(min(hi, max(lo, x if np.isfinite(x) else d)), 2)
    return o


def _tone_inv(y):
    """al contrario di _tone (senza esposizione): dal tono della stampa alla luce"""
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    q = np.clip(y, 0, 1) * ((a + b) / (c + d + e))
    A, B = a - q * c, b - q * d
    return (-B + np.sqrt(np.maximum(B * B + 4 * A * q * e, 0))) / (2 * A)


def ritocco_curve(da, a, tipo):
    """(3, 65536) RGB: dal valore del fotogramma convertito coi comandi 'da' a quello che avrebbe coi comandi 'a'. Ogni passo di
    convert_frame dopo le misure del rullino e' una curva per canale: si torna indietro e si rifa' coi numeri nuovi, senza
    riscansionare. Cio' che era gia' bianco o nero pieno resta senza dettaglio."""
    v = np.arange(65536, dtype=np.float64) / 65535
    y = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4); out = []
    for c in range(3):
        if tipo == 'diapo':
            f = lambda k: (1 + 0.12 * k['temp'], 1 - 0.10 * k['tinta'], 1 - 0.12 * k['temp'])[c] * 2.0 ** k['luce']
            x = 0.18 * np.power(np.maximum(y / f(da), 1e-9) / 0.18, a['contrasto'] / da['contrasto']) * f(a) if a['contrasto'] != da['contrasto'] else y / f(da) * f(a)
            r = np.clip(x, 0, 1)
        else:
            f = lambda k: 0.0 if tipo == 'bn' else (0.035 * k['temp'], -0.030 * k['tinta'], -0.035 * k['temp'])[c]
            n = np.log10(np.maximum(_tone_inv(y) / 2.0 ** da['luce'], 1e-7)) / 2.4 + 1.0
            n = 0.62 + (n - f(da) - 0.62) / da['contrasto'] * a['contrasto'] + f(a)
            r = _tone(np.power(10.0, (n - 1.0) * 2.4), a['luce'])
        s = np.where(r <= 0.0031308, r * 12.92, 1.055 * np.power(r, 1 / 2.4) - 0.055)
        if tipo != 'diapo': s[0] = 0.0
        out.append(np.clip(s * 65535 + 0.5, 0, 65535).astype(np.uint16))
    return np.stack(out)


def sfoca_indietro(img, amount, dpi, giri=14):
    """toglie la nitidezza messa da sharpen16 (stesso raggio): si cerca l'immagine che, resa nitida, da' questa"""
    if amount <= 0: return img
    sig = max(0.6, 1.1 * dpi / 2400.0); out = np.empty_like(img)
    for c in range(img.shape[2]):                                 # un canale per volta: un fotogramma a 6400 dpi non riempie la memoria
        y = img[..., c].astype(np.float32); t = y
        for _ in range(giri): t = (y + amount * cv2.GaussianBlur(t, (0, 0), sig)) / (1 + amount)
        out[..., c] = np.clip(t + 0.5, 0, 65535).astype(np.uint16)
    return out


def _matrice(img, M, spazio, indietro):
    """spazio colore e calibrazione del fotogramma (colour.convert): tolti per lavorare come durante la conversione, poi rimessi"""
    import colour
    A = np.linalg.inv(np.asarray(M, np.float64)) if indietro else np.asarray(M, np.float64)
    v = np.arange(65536, dtype=np.float64) / 65535
    dec = (np.power(v, colour.ADOBE_GAMMA) if indietro and spazio == 'adobe' else colour.srgb_to_lin(v)).astype(np.float32)
    out = np.empty_like(img); Mb = A[::-1, ::-1].astype(np.float32); sp = 'srgb' if indietro else spazio
    def st(i): out[i:i + 512] = np.round(np.clip(colour.lin_to_space(np.clip(dec[img[i:i + 512]] @ Mb.T, 0, 1), sp), 0, 1) * 65535).astype(np.uint16)
    _parallel(st, range(0, img.shape[0], 512)); return out


def ritocca(img, reg, a, dpi, intera=True):
    """img BGR (8 o 16 bit) di un fotogramma scansionato coi comandi 'reg' -> BGR a 16 bit coi comandi 'a'. intera=False: anteprima
    rimpicciolita, la nitidezza li' non si vede e non si tocca"""
    da, a = ritocchi(reg), ritocchi(a); tipo = reg.get('tipo') or 'colore'
    if tipo == 'bn': da.update(temp=0.0, tinta=0.0); a.update(temp=0.0, tinta=0.0)
    if da == a: return img
    r = img if img.dtype == np.uint16 else img.astype(np.uint16) * 257; M = reg.get('M'); nit = intera and da['nitid'] != a['nitid']
    if M: r = _matrice(r, M, reg.get('spazio') or 'srgb', True)
    if nit: r = sfoca_indietro(r, da['nitid'], reg.get('dpi') or dpi)
    if any(da[k] != a[k] for k in ('luce', 'contrasto', 'temp', 'tinta')):
        L = ritocco_curve(da, a, tipo); q = np.empty_like(r)
        def st(i):
            for c in range(3): q[i:i + 512, :, c] = L[2 - c][r[i:i + 512, :, c]]
        _parallel(st, range(0, r.shape[0], 512)); r = q
    if nit and a['nitid']: r = sharpen16(r, a['nitid'], reg.get('dpi') or dpi)
    return _matrice(r, M, reg.get('spazio') or 'srgb', False) if M else r


def expand_corners(c, m):
    """Allarga il riquadro di m pixel su tutti i lati (BORDO: si vede un po' di pellicola attorno)."""
    c = np.asarray(c, np.float64)
    u = (c[1] - c[0]) / max(1e-6, np.hypot(*(c[1] - c[0]))); v = (c[3] - c[0]) / max(1e-6, np.hypot(*(c[3] - c[0])))
    return np.array([c[0] - m * u - m * v, c[1] + m * u - m * v, c[2] + m * u + m * v, c[3] - m * u + m * v])


def _tone(x, exp_stops=0.0):
    """Curva morbida tipo stampa: spalla sulle luci, ombre aperte."""
    x = np.clip(x * (2 ** exp_stops), 0, None)
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    y = (x * (a * x + b)) / (x * (c * x + d) + e)
    return np.clip(y / ((a + b) / (c + d + e)), 0, 1)


def _srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055).astype(np.float32)


# ------------------------------------------------------------------ analisi del porta-pellicola (su copia ridotta)
def custom_mm(v):
    """(5.24) 'custom:72' -> 72.0 (lunghezza del fotogramma lungo la pellicola, in mm), altrimenti None.
    Per le macchine che i formati della lista non conoscono (dorsi 120 lunghi, panoramiche fatte in casa, ...)."""
    try:
        if isinstance(v, str) and v.startswith('custom:'):
            x = float(v.split(':', 1)[1])
            if 12.0 <= x <= 250.0: return x
    except Exception:
        pass
    return None


def custom_name(L):
    return f'custom {L:g} mm'


def analyze(arr, mx, dpi, kind='auto', gamma=GAMMA_EPSON, inset_mm=0.25, force=None):
    """Trova finestre, tipo di pellicola, formato e fotogrammi. Non tocca la piena risoluzione.
    force = {'35': '24x36'|'mezzo formato'|'panoramica'|None, '120': '6x7'|...|None}: formato scelto a mano."""
    force = force or {}
    f = min(1.0, ANALYSIS_DPI / dpi)
    small = cv2.resize(arr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else arr
    lin_s = linearize(small.astype(np.float32) / mx, gamma)
    sdpi = dpi * f; mm = sdpi / 25.4
    wins_s = find_windows(lin_s, sdpi)
    glass = free_glass(lin_s.max(2))
    mounts = [] if kind in ('colore', 'bn') else find_mounts(lin_s, sdpi)
    if mounts and (kind == 'diapo' or len(mounts) >= 2 or all(max(w[1]) < 42 * mm for w in wins_s)):
        wins_s = snap_slides(wins_s, mounts, mm)
        if kind == 'auto': kind = 'diapo'
    strips = []
    for r in wins_s:
        M, W, H = strip_matrix(r)
        strips.append((r, warp(lin_s, M, W, H, interp=cv2.INTER_AREA), M, W, H))
    plan = dict(dpi=dpi, gamma=gamma, scale=f, kind=kind, frames=[], format=None, windows=[])
    if strips:
        # finestre VUOTE (luce piena, nessuna pellicola): non sono fotogrammi e non sono la base della pellicola
        allv = np.concatenate([s[::3, ::3].max(2).ravel() for _, s, *_ in strips])
        L = np.percentile(allv, 99.5) + 1e-6
        keep = []
        for t in strips:
            v = t[1].max(2)
            c = v[int(v.shape[0] * .05):int(v.shape[0] * .95), int(v.shape[1] * .1):int(v.shape[1] * .9)]
            if np.median(c) > 0.88 * L and np.percentile(c, 5) > 0.75 * L:
                continue
            keep.append(t)
        strips = keep
    if not strips: return plan
    if kind == 'auto': kind = guess_kind([s for _, s, _, _, _ in strips])
    base = None if kind == 'diapo' else film_base([s for _, s, _, _, _ in strips])
    frames, fmts, smalls, winfo = [], [], [], []
    for wi, (r, s, M, W, H) in enumerate(strips):
        w_mm, h_mm = s.shape[1] / mm, s.shape[0] / mm
        i = int(round(inset_mm * mm))
        if kind == 'diapo' or (h_mm < 45 and w_mm < 45):
            box = (i, i, s.shape[1] - i, s.shape[0] - i)
            Hs, Ws = s.shape[:2]
            if Hs > 1.58 * Ws:
                # la finestra ha preso anche luce che filtra dal telaietto (fioca e uniforme): tengo solo le righe con
                # dentro l'immagine vera (punti luminosi), il tratto continuo piu' lungo
                # finestra lunga ~36 mm (lato corto x 1,45) dove c'e' piu' 'disegno': la luce del telaietto e' uniforme,
                # l'immagine ha dettaglio (anche nelle zone scure)
                lg = np.log10(np.clip(s.max(2), 1e-4, None))
                tex = lg[:, int(Ws * .1):int(Ws * .9)].std(1) + np.abs(np.diff(lg, axis=1)).mean(1)
                L = min(Hs, int(round(Ws * 1.45)))
                cs = np.concatenate([[0], np.cumsum(tex)]); y0 = int(np.argmax(cs[L:] - cs[:-L]))
                box = (i, y0 + i, Ws - i, y0 + L - i)
            # telaietto standard 35 mm (5x5 cm): finestra 22,5 x 34,3 mm, rapporto 3:2. Stesso formato per tutte le diapo,
            # centrato su quello che ho trovato (le finestre misurate variano di 1-2 mm per telaietto e per luce che filtra)
            bw, bh = box[2] - box[0], box[3] - box[1]
            if 1.3 < max(bw, bh) / max(1, min(bw, bh)) < 2.0:
                cxb, cyb = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                hw, hh = 22.5 * mm / 2, 34.3 * mm / 2
                box = (int(round(cxb - hw)), int(round(cyb - hh)), int(round(cxb + hw)), int(round(cyb + hh)))
            fmts.append('diapositiva'); winfo.append(dict(fam='diapo', fmt='diapositiva', forced=False))
            frames.append((wi, box, False)); smalls.append(s[box[1]:box[3], box[0]:box[2]])
            continue
        fam = classify(w_mm)
        want = force.get(fam) if force.get(fam) in (FORMATS_35 if fam == '35' else FORMATS_120) else None
        Lcus = custom_mm(force.get(fam))                 # (5.24) CUSTOM: lunghezza del fotogramma scritta a mano (mm)
        if Lcus:
            fr = segment_fixed(s, mm, base, kind, Lcus); want = fmt = custom_name(Lcus)
        elif fam == '35' and want == '24x36':
            fr = segment_35v2(s, mm, base, kind, 36.0, (37.0, 39.8))[0]; fmt = want
        elif fam == '35' and want == 'mezzo formato':
            fr = segment_35v2(s, mm, base, kind, 18.0, (18.6, 20.2))[0]; fmt = want
        elif want:
            # formato scelto: prima gli spazi veri tra i fotogrammi con quella misura, se non bastano il programma a passo libero
            fr = segment_frames(gapness(s, base, kind), mm, fam, kind, only=want)[0]
            if len(fr) < 1: fr = segment_fixed(s, mm, base, kind, (FORMATS_35 if fam == '35' else FORMATS_120)[want])
            fmt = want
        elif fam == '35' and SEG35 == 'comb':
            fr, fmt = segment_35(s, mm, base, kind)
        else:
            fr, fmt = segment_frames(gapness(s, base, kind), mm, fam, kind)
        winfo.append(dict(fam=fam, fmt=fmt, forced=bool(want)))
        fmts.append(fmt)
        Lfmt = Lcus or (FORMATS_35 if fam == '35' else FORMATS_120).get(fmt, None)
        for t in fr:
            y0, y1 = t[0], t[1]; part = bool(t[2]) if len(t) > 2 else False
            ya, yb = int(max(0, y0)), int(min(s.shape[0], y1))
            x0, x1 = lateral_edges(s[ya:yb], base, kind, ACROSS[fam] * mm)
            # misure ESATTE del formato (35 mm = 36x24, 3:2): stessi fotogrammi tutti uguali, centrati su quello trovato
            if Lfmt:
                cy, cx = (y0 + y1) / 2, (x0 + x1) / 2
                hl = Lfmt * mm / 2 - i
                hw = hl * ACROSS[fam] / Lfmt                     # stesso rapporto del formato (35 mm = 3:2 esatto)
                cx = min(max(cx, hw), s.shape[1] - hw)
                box = (cx - hw, cy - hl, cx + hw, cy + hl)
                if part:                                         # tagliato dal porta-pellicola: solo la parte visibile
                    box = (box[0], max(box[1], i), box[2], min(box[3], s.shape[0] - i))
            else:
                box = (x0 + i, y0 + i, x1 - i, y1 - i)
            frames.append((wi, box, part))
            b = [int(round(v)) for v in box]
            smalls.append(s[max(0, b[1]):b[3], max(0, b[0]):b[2]])
    # (4.36) sul vetro libero la finestra E' la striscia: i fotogrammi di una striscia stanno tutti alla stessa altezza
    # di traverso (stessa x), si allineano sulla mediana (uno spostato dalla parte scura del fotogramma torna in fila)
    if glass and frames:
        for wi in set(fr[0] for fr in frames):
            idx = [k for k, fr in enumerate(frames) if fr[0] == wi and not fr[2]]
            if len(idx) < 2: continue
            cxm = float(np.median([(frames[k][1][0] + frames[k][1][2]) / 2 for k in idx]))
            for k in [k for k, fr in enumerate(frames) if fr[0] == wi]:
                wi_, b, part = frames[k]; d = cxm - (b[0] + b[2]) / 2
                frames[k] = (wi_, (b[0] + d, b[1], b[2] + d, b[3]), part)
                bb = [int(round(v)) for v in frames[k][1]]; ss = strips[wi_][1]
                smalls[k] = ss[max(0, bb[1]):bb[3], max(0, bb[0]):bb[2]]
    # (4.36) nessun fotogramma trovato: la conversione si calcola sulla striscia intera, cosi' l'anteprima POS e'
    # comunque un positivo vero (prima restava il negativo con un'altra esposizione)
    if not smalls and strips and kind != 'diapo':
        smalls = [t[1][int(t[1].shape[0] * .05):int(t[1].shape[0] * .95), int(t[1].shape[1] * .15):int(t[1].shape[1] * .85)] for t in strips]
    st = roll_stats(smalls, kind, base) if smalls else None
    # tutto riportato alla piena risoluzione
    S = np.array([[1 / f, 0, 0], [0, 1 / f, 0], [0, 0, 1.0]])
    out = []
    for wi, (x0, y0, x1, y1), part in frames:
        r, s, M, W, H = strips[wi]
        Mfull = (S @ np.vstack([M, [0, 0, 1]]) @ np.linalg.inv(S))[:2]      # stessa geometria in pixel pieni
        Mi = cv2.invertAffineTransform(M)
        pts = np.array([[x0, y0, 1], [x1, y0, 1], [x1, y1, 1], [x0, y1, 1]], np.float64)
        corners = ((Mi @ pts.T).T / f).tolist()
        out.append(dict(window=wi, M=Mfull, box=[x0 / f, y0 / f, x1 / f, y1 / f], corners=corners, partial=part))
    keepw = sorted(set(fr['window'] for fr in out))
    plan.update(kind=kind, frames=out, format=max(set(fmts), key=fmts.count) if fmts else None,
                windows=[((r[0][0] / f, r[0][1] / f), (r[1][0] / f, r[1][1] / f), r[2]) for r, *_ in strips],
                base=None if base is None else [float(v) for v in base], stats=st, winfo=winfo,
                crops=[c[::3, ::3].copy() for c in smalls if c.size], glass=bool(glass))
    return plan


def film_geo(plan, out_dpi=100.0):
    """Per la UI: ogni striscia (centro, direzione lungo la striscia, larghezza, lunghezza), passo e misure del fotogramma,
    in pixel dell'anteprima. Serve ad agganciare i riquadri sulla linea dritta e sul passo."""
    f = out_dpi / plan['dpi']; mm = out_dpi / 25.4
    out = []
    for wi, rect in enumerate(plan.get('windows') or []):
        M, W, H = strip_matrix(rect)
        Mi = cv2.invertAffineTransform(M)
        top = Mi @ np.array([W / 2, 0, 1.0]); bot = Mi @ np.array([W / 2, H, 1.0])
        u = (bot - top) / max(1e-6, np.hypot(*(bot - top)))
        info = (plan.get('winfo') or [{}] * (wi + 1))[wi] if wi < len(plan.get('winfo') or []) else {}
        fam = info.get('fam') or classify(W / (plan['dpi'] / 25.4))
        fmt = info.get('fmt')
        frs = [fr for fr in plan['frames'] if fr['window'] == wi]
        ts = sorted(float(np.dot((np.mean(fr['corners'], 0) - top), u)) for fr in frs)
        dmm = plan['dpi'] / 25.4
        if frs:
            c = np.array(frs[0]['corners']); along = np.hypot(*(c[3] - c[0])); across = np.hypot(*(c[1] - c[0]))
        elif fam in ACROSS:
            L = (FORMATS_35 if fam == '35' else FORMATS_120).get(fmt) or (36.0 if fam == '35' else 56.0)
            along, across = L * dmm, ACROSS[fam] * dmm
        else:
            along, across = H * 0.96, W * 0.96
        d = np.diff(ts) if len(ts) > 1 else []
        d = [x for x in d if x > along * 0.9]
        pitch = float(np.median(d)) if len(d) else along + (2.0 if fam == '35' else 3.0) * plan['dpi'] / 25.4
        cen = (top + bot) / 2
        out.append(dict(cx=cen[0] * f, cy=cen[1] * f, ux=float(u[0]), uy=float(u[1]), width=W * f, len=H * f,
                        fam=fam, fmt=fmt, forced=bool(info.get('forced')), pitch=pitch * f, along=along * f, across=across * f,
                        mm=mm))
    return out


def positive_preview(arr, mx, plan, out_dpi=100.0, prof=None):
    """Anteprima GIA' convertita (positivo) con contrasto e luce per vedere bene i fotogrammi; fuori dalle strisce: grigio scuro."""
    f = out_dpi / plan['dpi']
    sm = cv2.resize(arr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA).astype(np.float32) / mx
    lin = linearize(sm, plan['gamma'])
    st = stats_for(plan.get('stats'), plan.get('crops'), plan.get('base'), prof, plan.get('kind'))
    if st is None:
        out = np.clip(sm, 0, 1)
    else:
        out = convert_frame(lin, st, exposure=False, prof=prof)
        mask = np.zeros(sm.shape[:2], np.uint8)
        for (c, wh, a) in plan['windows']:
            pts = cv2.boxPoints(((c[0] * f, c[1] * f), (wh[0] * f, wh[1] * f), a)).astype(np.int32)
            cv2.fillPoly(mask, [pts], 1)
        m = mask.astype(bool)
        def stretch(img, sel):
            v = img[sel].mean(1)
            lo, hi = np.percentile(v, 0.5), np.percentile(v, 99.5)
            o = np.clip((img - lo) / max(1e-3, hi - lo), 0, 1)
            med = float(np.median(np.clip((v - lo) / max(1e-3, hi - lo), 1e-3, 1)))
            if 0.03 < med < 0.9:
                o = np.power(o, np.log(0.45) / np.log(med))               # toni medi a meta' scala
            return o
        base_img = stretch(out, m) if m.any() else out
        res = base_img.copy()
        for fr in plan['frames']:
            fm = np.zeros(sm.shape[:2], np.uint8)
            cv2.fillPoly(fm, [(np.array(fr['corners']) * f).astype(np.int32)], 1)
            sel = fm.astype(bool)
            if sel.sum() > 50:
                # ogni fotogramma con la sua luce e il suo contrasto: si vede bene anche un fotogramma sottoesposto
                res[sel] = stretch(out, sel)[sel]
        out = res
        out[~m] = 0.09
    return (out * 255 + 0.5).astype(np.uint8)


def extract(arr, mx, plan, i):
    """Fotogramma i a piena risoluzione: (grezzo nel formato del file, lineare float, ruotato?)."""
    fr = plan['frames'][i]
    x0, y0, x1, y1 = fr['box']
    raw = warp(arr, fr['M'], 0, 0, x0, y0, int(round(x1 - x0)), int(round(y1 - y0)))
    lin = linearize(raw.astype(np.float32) / mx, plan['gamma'])
    rot = raw.shape[0] > raw.shape[1] * 1.15             # foto in orizzontale (35 mm, 6x9...)
    return raw, lin, rot


def frame_corners(plan, rect, pdpi, prev_dpi, fi=None):
    """Angoli (TL,TR,BR,BL nel verso della striscia) di un riquadro dell'anteprima, in pixel della scansione di anteprima.
    Fotogramma trovato (fi): la sua geometria esatta, spostata di quanto l'hai spostato tu. Disegnato a mano: il rettangolo."""
    k = pdpi / prev_dpi
    (cx, cy), (w, h), a = rect
    cx, cy, w, h = cx * k, cy * k, w * k, h * k
    frs = plan.get('frames') or []
    if isinstance(fi, int) and 0 <= fi < len(frs):
        c = np.array(frs[fi]['corners'], np.float64)
        return c + (np.array([cx, cy]) - c.mean(0)), fi
    best, bd = None, 1e9
    for i, fr in enumerate(plan.get('frames') or []):
        c = np.array(fr['corners']); fc = c.mean(0)
        d = float(np.hypot(*(fc - (cx, cy))))
        if d < bd: best, bd = i, d
    if best is not None and bd < 0.8 * (pdpi / 25.4):       # entro 0,8 mm: e' quel fotogramma
        fr = plan['frames'][best]
        return np.array(fr['corners'], np.float64), best
    P = cv2.boxPoints(((cx, cy), (w, h), a))
    # ordino: in alto a sinistra per primo, poi in senso orario
    o = np.argsort(P[:, 1])
    top, bot = P[o[:2]], P[o[2:]]
    tl, tr = top[np.argsort(top[:, 0])]; bl, br = bot[np.argsort(bot[:, 0])]
    return np.array([tl, tr, br, bl], np.float64), None


def align_shift(prev_crop, patch_small):
    """Spostamento (dx, dy) in pixel di anteprima tra anteprima e passata ad alta risoluzione (il carrello non torna al decimo di mm)."""
    try:
        h = min(prev_crop.shape[0], patch_small.shape[0]); w = min(prev_crop.shape[1], patch_small.shape[1])
        if h < 24 or w < 24: return 0.0, 0.0, 0.0
        a = prev_crop[:h, :w].astype(np.float32); b = patch_small[:h, :w].astype(np.float32)
        a = (a - a.mean()) / (a.std() + 1e-6); b = (b - b.mean()) / (b.std() + 1e-6)
        win = cv2.createHanningWindow((w, h), cv2.CV_32F)
        (dx, dy), resp = cv2.phaseCorrelate(a, b, win)
        return float(dx), float(dy), float(resp)
    except Exception:
        return 0.0, 0.0, 0.0


def extract_patch(patch, corners_patch):
    """Ritaglia il fotogramma dalla passata ad alta risoluzione con gli angoli gia' riportati nei pixel della passata."""
    c = np.asarray(corners_patch, np.float64)
    W = int(round(np.hypot(*(c[1] - c[0])))); H = int(round(np.hypot(*(c[3] - c[0]))))
    M = cv2.getAffineTransform(c[[0, 1, 3]].astype(np.float32), np.float32([[0, 0], [W, 0], [0, H]]))
    raw = cv2.warpAffine(patch, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return raw, raw.shape[0] > raw.shape[1] * 1.15


# ------------------------------------------------------------------ polvere con l'infrarosso (principio Digital ICE)
# (4.62) due migliorie prese da filmscan di TheTartalex (github.com/TheTartalex/gretag_masterflex, MIT), che le ha
# provate sul Digital ICE ricostruito da nkscan (MIT/Apache-2.0): l'infrarosso allineato al rosso prima del confronto,
# e la grana rimessa dove la polvere era opaca. Il codice qui e' scritto per SCN (OpenCV), le idee e le soglie sono loro.
IR_MAX_SHIFT = 4.0          # pixel: oltre, lo spostamento trovato non e' credibile e non si sposta niente
IR_MIN_RESP = 0.10          # affidabilita' minima della correlazione di fase
IR_GRAIN = 0.5              # quanta della grana misurata attorno si rimette nelle zone ricostruite


def _ir_shift(red, ir):
    """(4.62) Di quanto e' spostato l'infrarosso rispetto al rosso (pixel, sub-pixel). L'IR si legge in un secondo momento
    e va a fuoco in un punto un po' diverso: polvere, bordi del fotogramma e perforazioni ci sono in tutti e due, e la
    correlazione di fase sui dettagli fini li sovrappone. Se il picco non e' affidabile: nessuno spostamento (meglio niente
    che uno inventato). -> (dx, dy, risposta)"""
    H, W = red.shape
    hh, hw = min(H, 2048) // 2, min(W, 2048) // 2
    if hh < 32 or hw < 32: return 0.0, 0.0, 0.0
    cy, cx = H // 2, W // 2

    def prep(a):
        d = np.log10(np.clip(a[cy - hh:cy + hh, cx - hw:cx + hw], 1e-4, None)).astype(np.float32)
        return d - cv2.GaussianBlur(d, (0, 0), 6)
    win = cv2.createHanningWindow((2 * hw, 2 * hh), cv2.CV_32F)
    try:
        (dx, dy), resp = cv2.phaseCorrelate(prep(red), prep(ir), win)
    except cv2.error:
        return 0.0, 0.0, 0.0
    if resp < IR_MIN_RESP or abs(dx) > IR_MAX_SHIFT or abs(dy) > IR_MAX_SHIFT: return 0.0, 0.0, float(resp)
    return float(dx), float(dy), float(resp)


def _add_grain(out, orig, zone, dpi, amount=IR_GRAIN, skip=None):
    """(4.62) Le zone ricostruite (polvere opaca) escono lisce e su una pellicola con la grana si vedono come macchie
    piatte: ci si rimette una parte della grana misurata attorno, canale per canale, in densita'. La grana si misura
    lontano da ogni difetto (skip) e senza i salti forti (bordi, aloni): solo la grana vera. Si lavora solo attorno a
    ogni zona (a 6400 dpi l'immagine intera in virgola mobile non sta in memoria). Rumore fisso per posizione."""
    if not zone.any(): return out
    H, W = zone.shape
    bad = zone if skip is None else (zone | skip)
    k = max(9, int(dpi / 25.4 * 0.35) | 1)                       # finestra di circa 0,35 mm
    # quanto e' grande la grana vera: al centro del fotogramma, lontano dai difetti (per tagliare bordi e aloni)
    cy, cx, h2 = H // 2, W // 2, min(H, W, 1024) // 2
    lims = []
    for c in range(3):
        d = np.log10(np.clip(orig[cy - h2:cy + h2, cx - h2:cx + h2, c], 1e-5, None)).astype(np.float32)
        f = (d - cv2.GaussianBlur(d, (0, 0), 1.0))[~bad[cy - h2:cy + h2, cx - h2:cx + h2]]
        lims.append(3.0 * 1.4826 * float(np.median(np.abs(f))) + 1e-4 if f.size > 100 else 1.0)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(zone.astype(np.uint8), 8)
    pad = k + 4
    for j in range(1, n):
        x, y, w, h = stats[j, :4]
        x0, y0, x1, y1 = max(0, x - pad), max(0, y - pad), min(W, x + w + pad), min(H, y + h + pad)
        z = lab[y0:y1, x0:x1] == j
        around = (cv2.dilate(bad[y0:y1, x0:x1].astype(np.uint8), np.ones((7, 7), np.uint8)) == 0).astype(np.float32)
        nn = cv2.boxFilter(around, -1, (k, k), normalize=True, borderType=cv2.BORDER_REPLICATE)
        rng = np.random.default_rng((y0 * 7919 + x0) & 0x7fffffff)
        for c in range(3):
            d = np.log10(np.clip(orig[y0:y1, x0:x1, c], 1e-5, None)).astype(np.float32)
            fine = np.clip((d - cv2.GaussianBlur(d, (0, 0), 1.0)) * around, -lims[c], lims[c])
            v = cv2.boxFilter(fine * fine, -1, (k, k), normalize=True, borderType=cv2.BORDER_REPLICATE)
            g = np.sqrt(np.maximum(v / np.maximum(nn, 1e-3), 0.0))[z]
            o = out[y0:y1, x0:x1, c]
            o[z] = np.power(10.0, np.log10(np.clip(o[z], 1e-5, None)) + amount * g * rng.standard_normal(g.size).astype(np.float32))
    return out


def _riempi(out, strong, r):
    """i difetti opachi (strong) rifatti dai bordi, uno per uno, dentro out"""
    H, W = strong.shape; n, lab, stats, _ = cv2.connectedComponentsWithStats(strong, 8); pad = 6 * r + 6
    for j in range(1, n):
        x, y, w, h = stats[j, :4]
        x0, y0, x1, y1 = max(0, x - pad), max(0, y - pad), min(W, x + w + pad), min(H, y + h + pad)
        m = (lab[y0:y1, x0:x1] == j).astype(np.uint8)
        for c in range(3):                                       # (OpenCV ricostruisce bene a 16 bit, non in virgola mobile)
            ch = (np.clip(out[y0:y1, x0:x1, c], 0, 1) * 65535 + 0.5).astype(np.uint16)
            out[y0:y1, x0:x1, c] = cv2.inpaint(ch, m, 3, cv2.INPAINT_TELEA).astype(np.float32) / 65535


# (5.34) con l'infrarosso meno nitido del rosso (sotto questo rapporto) la polvere leggera la toglie meglio il motore Digital ICE di
# ice.py, che pesa ogni punto con quello che ha attorno; con l'infrarosso nitido vince la divisione punto per punto qui sotto.
# Misurato in strumenti/prova_ice.py (errore in densita'): 0,039 contro 0,049 con l'infrarosso sfocato, 0,036 contro 0,030 con quello nitido.
IR_NITIDO = 0.60


def _ir_nitidezza(t, i):
    """quanto e' nitida la polvere nell'infrarosso rispetto al rosso (1 = uguale); None se di polvere ce n'e' troppo poca per dirlo"""
    H, W = i.shape; hh, hw = min(H, 3000) // 2, min(W, 3000) // 2; z = (slice(H // 2 - hh, H // 2 + hh), slice(W // 2 - hw, W // 2 + hw))
    d = lambda a: -np.log10(np.clip(a[z], 1e-5, 1)).astype(np.float32); hp = lambda a, s: a - cv2.GaussianBlur(a, (0, 0), s); di, dr = d(i), d(t[..., 0])
    m = cv2.dilate((hp(di, 8) > 0.05).astype(np.uint8), np.ones((3, 3), np.uint8)); fuori = cv2.dilate(m, np.ones((9, 9), np.uint8)) == 0; m = m > 0
    if m.sum() < 400 or fuori.sum() < 400: return None
    q = []
    for a in (di, dr):
        e = [float(np.var(hp(a, s)[m]) - np.var(hp(a, s)[fuori])) for s in (1.0, 4.0)]
        if min(e) <= 0: return None
        q.append(e[0] / e[1])
    return (q[0] / q[1]) ** 0.5


def _ice(t, i, dpi, info):
    """(5.34) il motore Digital ICE per la polvere leggera, i bordi con la grana per quella opaca -> t pulito"""
    import ice
    out, perso = ice.pulisci(t, i, dpi, info); r = max(1, int(round(dpi / 2400)))
    strong = cv2.dilate((perso > 0.3).astype(np.uint8), np.ones((2 * r + 3, 2 * r + 3), np.uint8))
    if strong.any():
        _riempi(out, strong, r)
        if strong.mean() < 0.05: out = _add_grain(out, t, strong > 0, dpi, skip=cv2.dilate((perso > 0.03).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
    return out


def _finestra(i):
    """(5.34) il telaietto (o il bordo dell'adattatore) e' opaco all'infrarosso come la polvere, ma e' grande e sta attorno: -> (y0, y1, x0, x1)
    di quello che c'e' dentro. Senza, i suoi punti falsavano la misura del ciano e le zone scure della foto uscivano rifatte"""
    H, W = i.shape; b = i[::4, ::4] < 0.12 * np.percentile(i[::4, ::4], 90); lati = []
    for v, n in ((b.mean(1), H), (b.mean(0), W)):
        d = np.flatnonzero(v < 0.5); lati += [int(d[0]) * 4, min(n, int(d[-1]) * 4 + 4)] if len(d) and (d[-1] - d[0]) * 4 > n * 0.4 else [0, n]
    y0, y1, x0, x1 = lati; m = max(2, int(0.004 * max(H, W)))          # tagliato storto di qualche decimo: un filo piu' dentro
    return y0 + m * (y0 > 0), y1 - m * (y1 < H), x0 + m * (x0 > 0), x1 - m * (x1 < W)


def ir_clean(patch, ir, mx, imx, dpi, kind='colore', strength=1.0, info=None):
    """patch: scansione grezza RGB (trasmissione), ir: canale infrarosso della STESSA passata (stessa griglia).
    I coloranti della pellicola sono quasi trasparenti all'infrarosso, polvere e graffi no: dove l'IR cala c'e' un difetto.
    Difetti leggeri: si restituisce la luce persa (divisione per l'attenuazione). Difetti opachi: ricostruzione dai bordi.
    Non vale per il b/n all'argento (l'argento blocca anche l'IR) e per la Kodachrome."""
    t = patch.astype(np.float32) / mx
    i = (ir[..., 0] if ir.ndim == 3 else ir).astype(np.float32) / imx
    if i.shape != t.shape[:2]:
        i = cv2.resize(i, (t.shape[1], t.shape[0]), interpolation=cv2.INTER_LINEAR)
    y0, y1, x0, x1 = _finestra(i)
    if (y1 - y0, x1 - x0) != i.shape:                      # (5.34) si lavora solo dentro il telaietto
        out = patch.copy(); out[y0:y1, x0:x1] = ir_clean(patch[y0:y1, x0:x1], i[y0:y1, x0:x1] * np.float32(imx), mx, imx, dpi, kind, strength, info); return out
    H, W = i.shape                                         # (4.62) dopo il ridimensionamento (prima: misure dell'IR originale)
    # 0) (4.62) l'infrarosso sovrapposto al rosso: spostato anche di un pixel, ogni granello diventa un alone a meta'
    sdx, sdy, sresp = _ir_shift(t[..., 0], i)
    if sdx or sdy:
        i = cv2.warpAffine(i, np.float32([[1, 0, -sdx], [0, 1, -sdy]]), (W, H), flags=cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_REPLICATE)
    # 1) l'IR "vede" un po' di colorante ciano: densita' IR = a * densita' rosso + b. La stimo su tutta l'immagine
    #    (robusta: i difetti sono pochi) e la tolgo. Quello che resta e' solo polvere e graffi.
    Di_raw = np.log10(1.0 / np.clip(i, 1e-5, None))
    Dr = np.log10(1.0 / np.clip(t[..., 0], 1e-5, None))
    s = (slice(None, None, 5), slice(None, None, 5))
    x, y = Dr[s].ravel(), Di_raw[s].ravel()
    a_, b_ = 0.0, float(np.median(y)); keep = y < b_ + 1.0              # (5.34) niente punti opachi: nessun colorante arriva a tanto
    for _ in range(4):
        if keep.sum() < 100: break
        A = np.vstack([x[keep], np.ones(keep.sum())]).T
        a_, b_ = np.linalg.lstsq(A, y[keep], rcond=None)[0]
        res = y - (a_ * x + b_)
        keep = res < np.percentile(res, 85)                # i difetti alzano la densita' IR: li lascio fuori
    if a_ > 0.5 and keep.sum() > 100 and np.corrcoef(x[keep], y[keep])[0, 1] > 0.9:       # (5.34) nessun colorante copre tanto: e' argento
        if info is not None: info.update(ir_no=True, diafonia_ciano=round(float(a_), 3))
        return patch
    nit = _ir_nitidezza(t, i)
    if nit is not None and nit < IR_NITIDO:
        d_ = {}
        try:
            out = _ice(t, i, dpi, d_)
            if info is not None: info.update(d_, ir_nitidezza=round(nit, 2), ir_spostato=[round(sdx, 2), round(sdy, 2)], ir_risposta=round(sresp, 3))
            return (np.clip(out, 0, 1) * mx + 0.5).astype(patch.dtype)
        except (ValueError, cv2.error) as e:
            if info is not None: info['ice_no'] = str(e)
    a = float(min(max(a_, 0.0), 0.6))
    e = Di_raw - (a * Dr + b_)
    # 2) deriva lenta (luce non uniforme, base): riferimento locale = il livello basso dei dintorni (~1,5 mm)
    k = max(4, int(dpi / 25.4 * 1.5)); f = max(1, k // 24)
    sm = cv2.resize(e, (max(1, W // f), max(1, H // f)), interpolation=cv2.INTER_AREA)
    ks = max(3, (k // f) | 1)
    base_s = cv2.GaussianBlur(cv2.erode(sm, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ks, ks))), (0, 0), max(1.0, ks / 3))
    noise = float(np.percentile(np.abs(e[s] - np.median(e[s])), 68))
    d = np.clip(e - cv2.resize(base_s, (W, H), interpolation=cv2.INTER_LINEAR) - noise, 0, None)
    thr = max(0.03, 3 * noise) / max(0.3, strength)
    mask = (d > thr).astype(np.uint8)
    r = max(1, int(round(dpi / 2400)))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))          # niente puntini di rumore
    mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    if mask.mean() > 0.15:                                       # (5.34) non e' polvere: e' la foto (argento, Kodachrome). Non si tocca
        if info is not None: info.update(ir_no=True, difetti_pct=round(float(mask.mean()) * 100, 1))
        return patch
    out = t.copy()
    mild = (mask > 0) & (d < 0.3)
    if mild.any(): out[mild] = t[mild] * np.power(10.0, d[mild])[:, None]                # luce restituita
    strong = ((d >= 0.3) & (mask > 0)).astype(np.uint8)
    if strong.any():
        strong = cv2.dilate(strong, np.ones((2 * r + 3, 2 * r + 3), np.uint8))
        _riempi(out, strong, r)
        if strong.mean() < 0.05:                                 # (4.62) la grana attorno, rimessa nelle zone ricostruite
            out = _add_grain(out, t, strong > 0, dpi, skip=mask > 0)
    if info is not None:
        info.update(difetti_pct=round(float(mask.mean()) * 100, 3), opachi=int((strong > 0).sum()), diafonia_ciano=round(a, 3),
                    ir_spostato=[round(sdx, 2), round(sdy, 2)], ir_risposta=round(sresp, 3))
    return (np.clip(out, 0, 1) * mx + 0.5).astype(patch.dtype)


def merge_passes(patches):
    """Multi-passata: piu' letture della stessa zona, allineate al sub-pixel e mediate (rumore / sqrt(N))."""
    if len(patches) == 1: return patches[0]
    ref = patches[0]; H, W = ref.shape[:2]
    acc = ref.astype(np.float32)
    cy, cx, hh = H // 2, W // 2, min(H, W, 1536) // 2
    g0 = ref[cy - hh:cy + hh, cx - hh:cx + hh].astype(np.float32).mean(-1)
    win = cv2.createHanningWindow((g0.shape[1], g0.shape[0]), cv2.CV_32F)
    n = 1
    for p in patches[1:]:
        if p.shape != ref.shape: p = cv2.resize(p, (W, H), interpolation=cv2.INTER_LINEAR)
        g = p[cy - hh:cy + hh, cx - hh:cx + hh].astype(np.float32).mean(-1)
        (dx, dy), resp = cv2.phaseCorrelate(g0, g, win)
        M = np.float32([[1, 0, -dx], [0, 1, -dy]])
        acc += cv2.warpAffine(p.astype(np.float32), M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        n += 1
    return np.clip(acc / n + 0.5, 0, np.iinfo(ref.dtype).max if ref.dtype.kind == 'u' else None).astype(ref.dtype)


def raw_preview(arr, mx, plan, out_dpi=100.0):
    """La pellicola COSI' COM'E' (negativo arancione), ridotta e un po' aperta per vedere bordi e spazi tra i fotogrammi."""
    f = out_dpi / plan['dpi']
    sm = cv2.resize(arr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA).astype(np.float32) / mx
    hi = np.percentile(sm.max(2), 99.5) + 1e-6
    out = np.clip(sm / hi, 0, 1)
    if plan.get('gamma', GAMMA_EPSON) < 1.5: out = np.power(out, 1 / 2.2)          # scansione lineare (48 bit): per l'occhio
    return (out * 255 + 0.5).astype(np.uint8)


def looks_like_film(img_small):
    """Scansione del porta-pellicola con negativo colore: tanta plastica nera e base arancione."""
    lum = img_small.max(2) if img_small.ndim == 3 else img_small
    lum = lum.astype(np.float32) / (65535.0 if lum.dtype == np.uint16 else (255.0 if lum.dtype == np.uint8 else 1.0))
    if (lum < 0.12).mean() < 0.30: return False
    if img_small.ndim == 3:
        px = img_small.reshape(-1, 3).astype(np.float32)
        br = px[px.max(1) > np.percentile(px.max(1), 92)]
        if len(br):
            r, g, b = np.median(br, 0) + 1e-6
            if r / b > 1.6: return True
    return False                     # b/n e diapositive: lo dice l'interruttore PELLICOLA (il fondo nero lo usano anche le stampe)



def light_level(arr, mx, dpi):
    """(4.34) quanta luce arriva alla scansione pellicola (0..1, il punto piu' chiaro): sotto 0.3 la luce del coperchio
    non si e' accesa (anche una pellicola densissima lascia passare luce dai bordi e dalle finestre del porta-pellicola)"""
    f = min(1.0, 50.0 / float(dpi or 200))
    a = arr if arr.ndim == 2 else arr.max(2)
    a = cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else a
    return float(np.percentile(a.astype(np.float32) / float(mx), 99.9))


def looks_like_holder(arr, mx, dpi):
    """Scansione con la luce del coperchio: c'e' davvero un porta-pellicola? Plastica nera intorno e almeno una
    finestra chiara grande come un fotogramma (negativi, strisce vuote, diapositive nei telaietti). Con le stampe
    il foglio bianco del coperchio blocca la luce, col coperchio aperto la luce non arriva: in entrambi i casi no."""
    f = min(1.0, 50.0 / float(dpi or 200))
    a = arr if arr.ndim == 2 else arr.max(2)
    a = cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else a
    lum = a.astype(np.float32) / float(mx)
    top = float(np.percentile(lum, 99.9))
    if top < 0.3: return False, f'no light ({top:.2f})'
    dark = float((lum < 0.12).mean())
    if dark < 0.15: return False, f'little black plastic ({dark:.2f})'
    mm = dpi * f / 25.4
    bright = (lum > 0.01).astype(np.uint8)
    k = max(3, int(round(4 * mm)) | 1)                 # 4 mm: unisce i pezzi chiari di un fotogramma scuro
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    bright = cv2.morphologyEx(bright, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    cs, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = 0.0
    for c in cs:
        area = cv2.contourArea(c)
        amm = area / (mm * mm)
        if amm < 350: continue                         # piu' piccolo di un fotogramma 24x36
        (_, _), (w, h), _ = cv2.minAreaRect(c)
        if area / max(1.0, w * h) >= 0.7: best = max(best, amm)
    return best > 0, f'black {dark:.2f}, window {best:.0f} mm2'

def to16(img):
    return (np.clip(img, 0, 1) * 65535 + 0.5).astype(np.uint16)
