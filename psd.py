"""SCN - (5.34) PSD A LIVELLI: la foto con le modifiche di SCN staccate una dall'altra, da cambiare o spegnere in Photoshop.

Sotto c'e' la foto com'e' uscita dallo scanner, a 16 bit se il master c'e'; sopra, un livello per ogni passaggio del pannello EDIT:
  livelli e curve        regolazioni native di Photoshop: doppio clic e si cambiano i numeri
  polvere, occhi rossi   solo i punti rifatti, su un livello trasparente
  il resto               la differenza che il passaggio fa, in Luce lineare al 50%: spegnerlo la toglie, l'opacita' la dosa
Tutti insieme danno la foto finita di SCN, punto per punto. I programmi che non hanno le regolazioni di Photoshop (Krita, GIMP) ricevono anche
livelli e curve come differenza. Oltre i limiti del formato (30000 punti per lato, 2 GB) chi chiama passa al TIFF.

leggi() fa il contrario: la foto finita dentro un PSD o un PSB (il composito che il programma ci mette salvando)."""
import os, struct, zlib, numpy as np, cv2
from concurrent.futures import ThreadPoolExecutor

NOMI = {'ai': 'AI noise removal', 'polvere': 'dust and scratches', 'restauro': 'restore', 'film': 'film controls', 'luce': 'light and colour', 'rumore': 'noise', 'retino': 'print dots',
        'carta': 'paper and ink', 'occhi': 'red eyes', 'livelli': 'levels', 'curve': 'curves', 'lut': 'film look', 'nitidezza': 'sharpness', 'resto': 'the rest'}
class Troppo(Exception): """piu' grande di quello che un PSD puo' tenere"""


# ---------------------------------------------------------------- pezzi del formato
def _canale(c):
    """un canale a 16 bit: differenze tra un punto e il prossimo, poi ZIP (compressione 3, quella che usa Photoshop)"""
    d = c.astype(np.uint16, copy=True); d[:, 1:] -= c[:, :-1]
    return struct.pack('>H', 3) + zlib.compress(d.astype('>u2').tobytes(), 3)


def _blocco(chiave, dati, passo=4):
    d = dati + b'\0' * (-len(dati) % passo); return b'8BIM' + chiave + struct.pack('>I', len(d)) + d


def _uni(s): return struct.pack('>I', len(s.encode('utf-16-be')) // 2) + s.encode('utf-16-be')


class _Livello:
    def __init__(self, nome, canali=None, dove=(0, 0, 0, 0), fusione=b'norm', ritaglio=False, extra=b'', n=3):
        """canali = [(id, matrice uint16)]; senza, e' una regolazione. dove = alto, sinistra, basso, destra"""
        self.nome, self.dove, self.fus, self.rit, self.extra = nome, dove, fusione, ritaglio, extra; self.reg = canali is None
        if canali is None: self.d = [(i, b'\0\0') for i in [-1] + list(range(n))]
        else:
            with ThreadPoolExecutor(4) as ex: self.d = list(zip([i for i, _ in canali], ex.map(_canale, [c for _, c in canali])))

    def scheda(self, k):
        p = self.nome.encode('mac-roman', 'replace')[:255]; p = bytes([len(p)]) + p; p += b'\0' * (-len(p) % 4)
        x = struct.pack('>II', 0, 0) + p + self.extra + _blocco(b'luni', _uni(self.nome)) + _blocco(b'lyid', struct.pack('>I', k))
        return struct.pack('>4iH', *self.dove, len(self.d)) + b''.join(struct.pack('>hI', i, len(b)) for i, b in self.d) + b'8BIM' + self.fus + bytes([255, int(self.rit), 24 if self.reg else 8, 0]) + struct.pack('>I', len(x)) + x


def _riquadro(m):
    r, c = np.flatnonzero(m.any(1)), np.flatnonzero(m.any(0))
    return None if not len(r) else (int(r[0]), int(c[0]), int(r[-1]) + 1, int(c[-1]) + 1)


# ---------------------------------------------------------------- livelli e curve, coi numeri di Photoshop
def _levl(e, canali):
    from esperto import LIV0
    v = [e['livelli'][c] if c in canali else LIV0 for c in ('m', 'r', 'g', 'b')]; r = []
    for n, g, b, on, ob in v:
        n = int(np.clip(round(n), 0, 253)); r.append((n, int(np.clip(round(b), n + 2, 255)), int(round(on)), int(round(ob)), int(np.clip(round(g * 100), 10, 999))))
    r += [(0, 255, 0, 255, 100)] * (62 - len(r)); f = lambda q: b''.join(struct.pack('>5h', *x) for x in q)
    return _blocco(b'levl', struct.pack('>H', 2) + f(r[:29]) + b'Lvls' + struct.pack('>HH', 3, 62) + f(r[29:]))


def spline(p, x):
    """la curva che Photoshop fa passare dai punti: spline cubica naturale, piatta fuori dai capi"""
    p = np.asarray(p, np.float64); X, Y = p[:, 0], p[:, 1]; n = len(X); xc = np.clip(x, X[0], X[-1])
    if n == 2: return np.interp(xc, X, Y)
    h = np.diff(X); A = np.eye(n); b = np.zeros(n)
    for i in range(1, n - 1): A[i, i - 1:i + 2] = h[i - 1], 2 * (h[i - 1] + h[i]), h[i]; b[i] = 6 * ((Y[i + 1] - Y[i]) / h[i] - (Y[i] - Y[i - 1]) / h[i - 1])
    m = np.linalg.solve(A, b); i = np.clip(np.searchsorted(X, xc, 'right') - 1, 0, n - 2); t0, t1 = X[i + 1] - xc, xc - X[i]
    return np.clip((m[i] * t0 ** 3 + m[i + 1] * t1 ** 3) / (6 * h[i]) + (Y[i] / h[i] - m[i] * h[i] / 6) * t0 + (Y[i + 1] / h[i] - m[i + 1] * h[i] / 6) * t1, 0, 255)


def punti_ps(c):
    """i punti di SCN, e quelli in piu' che servono perche' la curva di Photoshop (che tra un punto e l'altro puo' sporgere) sia la stessa"""
    import esperto
    x = np.arange(256.0); y = esperto.curva(c, x); p = {int(round(a)): int(round(b)) for a, b in c}
    while len(p) < 16:
        e = np.abs(spline(sorted(p.items()), x) - y); e[[k for k in range(256) if any(abs(k - q) < 4 for q in p)]] = 0; k = int(e.argmax())
        if e[k] < .8: break
        p[k] = int(round(y[k]))
    return sorted(p.items())


def _curv(e, canali):
    from esperto import CUR0
    u = [(i, punti_ps(e['curve'][c])) for i, c in enumerate(('m', 'r', 'g', 'b')) if c in canali and e['curve'][c] != CUR0]; f = lambda p: struct.pack('>H', len(p)) + b''.join(struct.pack('>HH', y, x) for x, y in p)
    return _blocco(b'curv', struct.pack('>BHI', 0, 1, sum(1 << i for i, _ in u)) + b''.join(f(p) for _, p in u) + b'Crv ' + struct.pack('>HI', 4, len(u)) + b''.join(struct.pack('>H', i) + f(p) for i, p in u))


def regolazioni(e):
    """i livelli e le curve di SCN come regolazioni, nello stesso ordine di esperto.tabella: prima i canali, poi RGB -> [(che cosa, blocco)]"""
    from esperto import LIV0, CUR0
    l = [c for c in 'rgb' if e['livelli'][c] != LIV0]; k = [c for c in 'rgb' if e['curve'][c] != CUR0]; lm, km = e['livelli']['m'] != LIV0, e['curve']['m'] != CUR0; o = []
    if k and lm:                                               # le curve di un canale stanno in mezzo ai livelli: non si possono unire
        if l: o.append(('livelli', _levl(e, l)))
        o += [('curve', _curv(e, k)), ('livelli', _levl(e, 'm'))]
        if km: o.append(('curve', _curv(e, 'm')))
    else:
        if l or lm: o.append(('livelli', _levl(e, l + ['m'] * lm)))
        if k or km: o.append(('curve', _curv(e, k + ['m'] * km)))
    return o


# ---------------------------------------------------------------- scrivere
def scrivi(dst, base, alpha, tappe, dpi, icc=None, xmp=b'', nativi=True):
    """base = BGR o grigio uint16 (H, W, 1 o 3); alpha uint8; tappe = generatore di (che cosa, foto dopo, dati). -> quanti livelli. I passaggi
    arrivano uno alla volta: in memoria ci sono due foto, non dieci"""
    H, W, n = base.shape; pieno = bool((alpha == 255).all())
    if max(H, W) > 30000 or H * W * 2 * (n + 1) * 1.6 > 1.9e9: raise Troppo()
    rgb = lambda a: [(i, a[..., n - 1 - i]) for i in range(n)]; a16 = alpha.astype(np.uint16) * 257; tutto = (0, 0, H, W); L = [_Livello('Original', ([] if pieno else [(-1, a16)]) + rgb(base), tutto)]; ora = base; rit = not pieno
    for cosa, dopo, dati in tappe:
        nome = 'SCN · ' + NOMI.get(cosa, cosa) + (f': {dati["lut"]["nome"]}' if cosa == 'lut' else '')
        if cosa == 'livelli' and nativi and n == 3:
            for k, b in regolazioni(dati): L.append(_Livello('SCN · ' + NOMI[k], None, ritaglio=rit, extra=b, n=n))
            ora = dopo; continue
        m = (dopo != ora).any(2); q = _riquadro(m)
        if q is None: ora = dopo; continue
        z = (slice(q[0], q[2]), slice(q[1], q[3]))
        if cosa in ('polvere', 'occhi', 'resto'): L.append(_Livello(nome, [(-1, m[z].astype(np.uint16) * 65535)] + rgb(dopo[z] * m[z][..., None]), q, ritaglio=rit))
        else: d = np.clip((dopo[z].astype(np.int32) - ora[z].astype(np.int32) + 65536) >> 1, 0, 65535).astype(np.uint16); L.append(_Livello(nome, [(-1, np.full(d.shape[:2], 65535, np.uint16))] + rgb(d), q, b'lLit', rit)); del d
        ora = dopo
    R = lambda i, d: b'8BIM' + struct.pack('>HHI', i, 0, len(d)) + d + b'\0' * (len(d) % 2); f = int(round(dpi * 65536))
    ris = R(1005, struct.pack('>IHHIHH', f, 1, 2, f, 1, 2)) + (R(1039, icc) if icc else b'') + (R(1060, xmp) if xmp else b'') + R(1057, struct.pack('>IB', 1, 1) + _uni('SCN') + _uni('SCN') + struct.pack('>I', 1))
    sch = struct.pack('>h', len(L) * (1 if pieno else -1)) + b''.join(l.scheda(i + 1) for i, l in enumerate(L)); nd = sum(len(b) for l in L for _, b in l.d); nl = len(sch) + nd; giu = -nl % 4
    if nl > 1.9e9: raise Troppo()
    with open(dst, 'wb') as fh:
        fh.write(b'8BPS' + struct.pack('>H6xHIIHH', 1, n + (not pieno), H, W, 16, 3 if n == 3 else 1) + struct.pack('>I', 0) + struct.pack('>I', len(ris)) + ris)
        fh.write(struct.pack('>III', 8 + 12 + nl + giu, 0, 0) + b'8BIMLr16' + struct.pack('>I', nl + giu) + sch)
        for l in L:
            for _, b in l.d: fh.write(b)
        fh.write(b'\0' * giu + struct.pack('>H', 0))
        for _, c in rgb(ora):                                  # la foto finita, per chi non legge i livelli: dove e' trasparente, su bianco
            if not pieno: w = a16.astype(np.float32) / 65535; c = (c * w + 65535 * (1 - w) + .5).astype(np.uint16)
            fh.write(c.astype('>u2').tobytes())
        if not pieno: fh.write(a16.astype('>u2').tobytes())
    return len(L)


# ---------------------------------------------------------------- leggere
def _packbits(b, n):
    o = bytearray(); i = 0
    while len(o) < n and i < len(b):
        k = b[i]; i += 1
        if k < 128: o += b[i:i + k + 1]; i += k + 1
        elif k > 128: o += b[i:i + 1] * (257 - k); i += 1
    return bytes(o[:n]).ljust(n, b'\0')


def leggi(f):
    """la foto finita dentro un PSD / PSB -> dict(img = BGR o grigio a 8 o 16 bit, a = trasparenza a 8 bit o None, icc, dpi). ValueError in inglese se non si puo'"""
    try: return _leggi(f)
    except struct.error: raise ValueError('the file is not complete') from None


def _leggi(f):
    with open(f, 'rb') as fh:
        t = fh.read(26)
        if len(t) < 26 or t[:4] != b'8BPS': raise ValueError('this is not a Photoshop file')
        ver, nc, H, W, bit, modo = struct.unpack('>H6xHIIHH', t[4:]); u4 = lambda: struct.unpack('>I', fh.read(4))[0]; grande = ver == 2
        if modo not in (1, 3): raise ValueError('the image is in ' + {0: 'Bitmap', 2: 'Indexed Color', 4: 'CMYK', 7: 'Multichannel', 8: 'Duotone', 9: 'Lab'}.get(modo, 'an unknown') + ' mode: save it in RGB or Grayscale')
        if bit not in (8, 16): raise ValueError(f'the image has {bit} bits per channel: save it with 8 or 16')
        fh.seek(u4(), 1); fine = u4(); fine += fh.tell(); icc = None; dpi = 0.0; vero = True
        while fh.tell() + 12 <= fine:
            s, i, p = struct.unpack('>4sHB', fh.read(7)); fh.seek(p + (p + 1) % 2, 1); k = u4(); q = fh.tell()
            if i == 1039: icc = fh.read(k)
            elif i == 1005: dpi = u4() / 65536
            elif i == 1057: vero = fh.read(5)[4:] != b'\0'
            fh.seek(q + k + k % 2)
        fh.seek(fine); ll = struct.unpack('>Q', fh.read(8))[0] if grande else u4(); fine = fh.tell() + ll; liv = 0
        if ll:                                                  # quanti livelli, e se il primo canale in piu' e' la trasparenza (numero negativo)
            k = struct.unpack('>Q', fh.read(8))[0] if grande else u4()
            if k: liv = struct.unpack('>h', fh.read(2))[0]
            else:
                fh.seek(u4(), 1)
                while fh.tell() + 12 <= fine:
                    s, c = struct.unpack('>4s4s', fh.read(8)); k = struct.unpack('>Q', fh.read(8))[0] if grande and c in (b'LMsk', b'Lr16', b'Lr32', b'Layr', b'Mt16', b'Mt32', b'Mtrn', b'Alph', b'FMsk', b'lnk2', b'FEid', b'FXid', b'PxSD') else u4()
                    if s not in (b'8BIM', b'8B64'): break
                    if c in (b'Lr16', b'Layr'): liv = struct.unpack('>h', fh.read(2))[0]; break
                    fh.seek(k + (-k % 4), 1)
        if liv and not vero: raise ValueError('the file was saved without the finished image: in Photoshop choose Preferences > File Handling > Maximize PSD Compatibility > Always, then save again')
        fh.seek(fine); comp = struct.unpack('>H', fh.read(2))[0]; n = 3 if modo == 3 else 1; serve = n + (nc > n and liv < 0); riga = W * bit // 8
        if nc < n: raise ValueError('the image has no colour channels')
        if comp == 0: d = fh.read(riga * H * serve)
        elif comp == 1:
            r = np.frombuffer(fh.read(H * nc * (4 if grande else 2)), '>u4' if grande else '>u2').astype(np.int64); o = []
            if len(r) < H * nc or fh.tell() + int(r.sum()) > os.fstat(fh.fileno()).st_size: raise ValueError('the file is not complete')
            for k in r[:H * serve]: o.append(_packbits(fh.read(int(k)), riga))
            d = b''.join(o)
        else: raise ValueError('the finished image is saved in a way SCN does not read')
        if len(d) < riga * H * serve: raise ValueError('the file is not complete')
    a = np.frombuffer(d, np.uint8 if bit == 8 else '>u2').reshape(serve, H, W); a = a if bit == 8 else a.astype(np.uint16); mx = 255 if bit == 8 else 65535; al = None
    img = a[0].copy() if n == 1 else np.dstack([a[2], a[1], a[0]])
    if serve > n and a[n].min() < mx:                           # il composito sta su bianco: il bianco si toglie
        w = a[n].astype(np.float32) / mx; w3 = w if n == 1 else w[..., None]; img = np.where(w3 > 0, np.clip((img - mx * (1 - w3)) / np.maximum(w3, 1e-4) + .5, 0, mx), mx).astype(a.dtype); al = (w * 255 + .5).astype(np.uint8)
    return dict(img=np.ascontiguousarray(img), a=al, icc=icc, dpi=dpi)
