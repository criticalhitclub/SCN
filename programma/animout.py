"""Esporta un'animazione (sezione GIF) in piu' formati. (5.33)

    formati()                                   che cosa si puo' scrivere su questo computer
    esporta(fmt, fotogrammi, dest, fps, ...)    scrive un formato; fotogrammi = [(leggi, tenuta), ...]

Il MOV bucato (QuickTime, codec Animation 32 bit), i contenitori GIF, APNG e WebP e la sequenza PNG li scrive questo file da
solo: Pillow comprime il singolo fotogramma, il resto lo mettiamo noi, cosi' in memoria c'e' un fotogramma alla volta e nessuno
unisce o salta fotogrammi di nascosto. ProRes e MP4 usano ffmpeg SOLO se c'e' gia' sul computer: SCN non lo scarica mai."""
import io, os, re, time, uuid, zlib, shutil, struct, subprocess, tempfile, threading
from fractions import Fraction
import numpy as np
import cv2
from PIL import Image, features


class Fermato(Exception):
    """Fermato da chi ha chiesto l'esportazione: niente resta sul disco."""


#            id        nome             ext      alpha    codificatore di ffmpeg
FORMATI = (('gif',    'GIF',           '.gif',  '1bit', None),
           ('mov',    'MOV',           '.mov',  'full', None),
           ('png',    'PNG sequence',  '',      'full', None),
           ('apng',   'APNG',          '.png',  'full', None),
           ('webp',   'WebP',          '.webp', 'full', None),
           ('prores', 'ProRes 4444',   '.mov',  'full', 'prores_ks'),
           ('mp4',    'MP4',           '.mp4',  'no',   'libx264'))
LIM32 = 0xFFFFFFFF                                      # oltre: mdat a 64 bit e co64 (le prove lo abbassano)
NOWIN = 0x08000000 if os.name == 'nt' else 0
MUTO = 180                                              # secondi senza che ffmpeg prenda un fotogramma o scriva un byte: e' bloccato
LATO = {'gif': 65535, 'webp': 16383, 'mov': 32767}      # lato massimo che il formato sa scrivere


# ================================================================== ffmpeg, se c'e' gia'
def _posti():
    """I posti soliti, oltre al PATH (un'app aperta dal Finder non ha il PATH del terminale)."""
    e = os.environ.get
    if os.name == 'nt':
        d = [('SystemDrive', r'\ffmpeg\bin'), ('ProgramFiles', r'\ffmpeg\bin'), ('LOCALAPPDATA', r'\Microsoft\WinGet\Links'),
             ('USERPROFILE', r'\scoop\shims'), ('ProgramData', r'\chocolatey\bin')]
        return [e(k) + c + r'\ffmpeg.exe' for k, c in d if e(k)]
    return [d + '/ffmpeg' for d in ('/opt/homebrew/bin', '/usr/local/bin', '/opt/local/bin', '/usr/bin', '/snap/bin', os.path.expanduser('~/bin'), os.path.expanduser('~/.local/bin'))]


def _ffmpeg():
    """Il PATH guardato da qui: shutil.which su Windows comincia dalla cartella corrente, e un ffmpeg.exe lasciato li' non si esegue."""
    qui = {os.path.realpath(x) for x in (os.getcwd(), os.path.dirname(os.path.abspath(__file__)))}
    dd = [d.strip('"') for d in os.environ.get('PATH', '').split(os.pathsep)]; nome = 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'
    pp = [os.path.join(d, nome) for d in dd if os.path.isabs(d) and os.path.realpath(d) not in qui] + _posti()
    return next((p for p in pp if os.path.isfile(p) and os.access(p, os.X_OK)), None)


_codif = {}                                             # (percorso, data) -> codificatori di quel ffmpeg


def _codificatori(exe):
    try: k = (exe, os.path.getmtime(exe))
    except OSError: return set()
    if k not in _codif:
        try: r = subprocess.run([exe, '-hide_banner', '-encoders'], stdin=subprocess.DEVNULL, capture_output=True, timeout=30, creationflags=NOWIN).stdout
        except (OSError, subprocess.SubprocessError): return set()
        _codif[k] = {t[1] for t in (l.split() for l in r.decode('utf-8', 'replace').splitlines()) if len(t) > 1}
    return _codif[k]


def _perche(fmt, cod, exe):
    if cod:
        if not exe: return 'It needs ffmpeg, which is not on this computer'
        if cod not in _codificatori(exe): return f'The ffmpeg on this computer cannot write it ({cod} is missing)'
    if fmt == 'webp' and not features.check('webp'): return 'WebP is not supported here'
    return ''


def formati():
    exe, out = _ffmpeg(), []
    for i, nome, ext, alpha, cod in FORMATI:
        p = _perche(i, cod, exe); out.append({'id': i, 'nome': nome, 'ext': ext, 'alpha': alpha, 'ok': not p, 'perche': p})
    return out


# ================================================================== tempo e pixel
def _razione(fps):
    """fps come frazione esatta: 23.976, 23.98, 29.97... sono k*1000/1001."""
    fps = float(fps)
    if not 1 <= fps <= 60: raise ValueError('fps must be between 1 and 60')
    for k in (12, 15, 24, 30, 48, 60):
        if abs(fps - k * 1000 / 1001) < 0.005: return Fraction(k * 1000, 1001)
    return Fraction(fps).limit_denominator(1000)


def _piatto(im, col):
    """RGBA appoggiata su un colore pieno -> RGB."""
    a = im[..., 3:]
    if a.min() == 255: return im[..., :3].copy()
    a = a.astype(np.uint16); c = np.array(col, np.uint16)
    return ((im[..., :3] * a + c * (255 - a) + 127) // 255).astype(np.uint8)


def _pieno(rgb):
    return np.dstack([rgb, np.full(rgb.shape[:2], 255, np.uint8)])


def _riquadro(m):
    """x0, y0, x1, y1 di quel che e' acceso (1x1 in alto a sinistra se non c'e' niente)."""
    r, c = np.flatnonzero(m.any(1)), np.flatnonzero(m.any(0))
    return (int(c[0]), int(r[0]), int(c[-1]) + 1, int(r[-1]) + 1) if len(r) else (0, 0, 1, 1)


class _Lavoro:
    """I fotogrammi uno alla volta, con i controlli, lo stop e l'avanzamento."""
    def __init__(s, fot, fps, sfondo, avanzamento, fermo, passate=1):
        s.fot = [(l, int(t)) for l, t in fot]
        if not s.fot: raise ValueError('There are no frames to export')
        if min(t for _, t in s.fot) < 1: raise ValueError('A frame must stay on screen for at least one tick')
        s.fps = _razione(fps); s.sfondo = None if sfondo is None else tuple(max(0, min(255, int(v))) for v in sfondo[:3])
        s.av, s.fermo, s.passate, s.fatti, s.forma, s.nota = avanzamento, fermo, passate, 0, None, ''
        s.tick = sum(t for _, t in s.fot); s.secondi = float(s.tick / s.fps)

    def stop(s):
        if s.fermo and s.fermo(): raise Fermato()

    def leggi(s, i):
        s.stop(); im = np.ascontiguousarray(s.fot[i][0]())
        if im.dtype != np.uint8 or im.ndim != 3 or im.shape[2] != 4: raise ValueError(f'Frame {i + 1} is not an 8-bit RGBA picture')
        if s.forma is None: s.forma = im.shape[:2]
        if im.shape[:2] != s.forma: raise ValueError(f'Frame {i + 1} is {im.shape[1]}x{im.shape[0]}, the others are {s.forma[1]}x{s.forma[0]}')
        return im

    def rgba(s, i):
        """Il fotogramma come va nel file: sullo sfondo, oppure bucato (e dove e' trasparente del tutto il colore e' zero)."""
        im = s.leggi(i)
        if s.sfondo is not None: return _pieno(_piatto(im, s.sfondo))
        im = im.copy(); im.view('<u4')[(im[..., 3] == 0)[..., None]] = 0; return im

    def fatto(s):
        s.fatti += 1
        if s.av: s.av(s.fatti // s.passate, len(s.fot))

    def tutti(s):
        for i, (_, t) in enumerate(s.fot): yield i, t, s.rgba(i); s.fatto()


# ================================================================== MOV: QuickTime, Animation ('rle '), 32 bit ARGB
def _rle_righe(p):
    """Righe di pixel (h x w, uint32 coi byte A R G B in memoria) -> righe RLE di QuickTime. Tutto numpy, nessun ciclo sui pixel."""
    h, w = p.shape; p = p.reshape(-1); n = p.size
    cam = np.empty(n, bool); cam[0] = True; np.not_equal(p[1:], p[:-1], out=cam[1:]); cam[::w] = True
    ini = np.flatnonzero(cam); lun = np.diff(ini, append=n); rip = lun > 1            # tratti di pixel uguali
    capo = ini % w == 0; tag = rip | capo; tag[1:] |= rip[:-1]                          # i pixel soli vicini fanno un pezzo solo
    k = np.flatnonzero(tag); ini, rip = ini[k], rip[k]; lun = np.diff(ini, append=n)
    mx = np.where(rip, 128, 127); q = (lun + mx - 1) // mx                              # un codice: 128 ripetuti o 127 diversi al massimo
    if q.max() > 1:
        s = np.repeat(np.arange(len(q)), q); j = np.arange(len(s)) - np.repeat(np.cumsum(q) - q, q)
        ini, lun, rip = ini[s] + j * mx[s], np.minimum(lun[s] - j * mx[s], mx[s]), rip[s]
    capo = ini % w == 0; coda = np.append(capo[1:], True)
    dim = np.where(rip, 5, 1 + 4 * lun) + capo + coda                                   # +1 il byte di salto a inizio riga, +1 il -1 in fondo
    fine = np.cumsum(dim); da = fine - dim; tot = int(fine[-1]); cod = da + capo
    out = np.empty(tot, np.uint8); dati = np.ones(tot, bool)
    out[da[capo]] = 1; out[cod] = np.where(rip & (lun > 1), 256 - lun, lun); out[fine[coda] - 1] = 255
    dati[da[capo]] = False; dati[cod] = False; dati[fine[coda] - 1] = False
    tieni = np.repeat(~rip, lun); tieni[ini] = True                                     # dei ripetuti si scrive solo il primo
    out[dati] = p[tieni].view(np.uint8); return out.tobytes()


def _rle(im):
    """Un fotogramma RGBA -> un campione Animation completo (sempre chiave)."""
    v = im.view('<u4')[..., 0]; p = ((v << 8) | (v >> 24)).astype('<u4'); b = max(1, (1 << 20) // p.shape[1])     # RGBA -> ARGB
    q = [_rle_righe(p[y:y + b]) for y in range(0, len(p), b)]
    return b''.join([struct.pack('>IH', sum(map(len, q)) + 7, 0)] + q + [b'\0'])


def _atomo(tipo, *dati):
    d = b''.join(dati); return struct.pack('>I4s', len(d) + 8, tipo) + d


def _moov(w, h, scala, durata, pesi, posti):
    """L'indice in fondo al file. scala / durata = fps esatti; un pezzo (chunk) per ogni fotogramma."""
    n = len(pesi); tot = n * durata; P = struct.pack
    mat = P('>9I', 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
    def lista(a, tipo): return np.asarray(a, tipo).tobytes()
    def hdlr(a, b, nome): return _atomo(b'hdlr', P('>I4s4s3I', 0, a, b, 0, 0, 0), bytes([len(nome)]), nome)
    voce = P('>6xH2H4s2I2H2IIH', 1, 0, 0, b'SCN ', 0, 1024, w, h, 72 << 16, 72 << 16, 0, 1) + b'\x09Animation'.ljust(32, b'\0') + P('>Hh', 32, -1)
    grandi = posti[-1] > LIM32
    stbl = _atomo(b'stbl', _atomo(b'stsd', P('>2I', 0, 1), _atomo(b'rle ', voce)),
                  _atomo(b'stts', P('>4I', 0, 1, n, durata)), _atomo(b'stsc', P('>5I', 0, 1, 1, 1, 1)),
                  _atomo(b'stsz', P('>3I', 0, 0, n), lista(pesi, '>u4')),
                  _atomo(b'co64' if grandi else b'stco', P('>2I', 0, n), lista(posti, '>u8' if grandi else '>u4')))
    minf = _atomo(b'minf', _atomo(b'vmhd', P('>I4H', 1, 0, 0, 0, 0)), hdlr(b'dhlr', b'url ', b'DataHandler'),
                  _atomo(b'dinf', _atomo(b'dref', P('>2I', 0, 1), _atomo(b'url ', P('>I', 1)))), stbl)
    mdia = _atomo(b'mdia', _atomo(b'mdhd', P('>5I2H', 0, 0, 0, scala, tot, 0x7FFF, 0)), hdlr(b'mhlr', b'vide', b'VideoHandler'), minf)
    trak = _atomo(b'trak', _atomo(b'tkhd', P('>6I8x4H', 15, 0, 0, 1, 0, tot, 0, 0, 0, 0), mat, P('>2I', w << 16, h << 16)), mdia)
    return _atomo(b'moov', _atomo(b'mvhd', P('>5IIH10x', 0, 0, 0, scala, tot, 0x10000, 0x100), mat, P('>7I', 0, 0, 0, 0, 0, 0, 2)), trak)


def _mov(L, f):
    k = -(-600 // L.fps.numerator); scala, durata = L.fps.numerator * k, L.fps.denominator * k
    f.write(_atomo(b'ftyp', b'qt  ', struct.pack('>I', 0x20050300), b'qt  ')); testa = f.tell()
    f.write(_atomo(b'wide') + _atomo(b'mdat')); pesi, posti = [], []                    # 'wide' tiene il posto per la misura a 64 bit
    for _, t, im in L.tutti():
        c = _rle(im)
        for _ in range(t): L.stop(); posti.append(f.tell()); pesi.append(len(c)); f.write(c)
    fine = f.tell(); f.write(_moov(L.forma[1], L.forma[0], scala, durata, pesi, posti)); misura = fine - testa - 8
    if misura <= LIM32: f.seek(testa + 8); f.write(struct.pack('>I', misura))
    else: f.seek(testa); f.write(struct.pack('>I4sQ', 1, b'mdat', misura + 8))


# ================================================================== GIF
def _lzw(idx):
    """Gli indici compressi come li vuole una GIF: li comprime Pillow, si tiene solo il blocco dei dati."""
    b = io.BytesIO(); Image.fromarray(np.ascontiguousarray(idx)).save(b, 'GIF', optimize=False, interlace=0); d = b.getvalue()
    p = 13 + (3 << (d[10] & 7) + 1 if d[10] & 128 else 0)
    while d[p] == 0x21:                                 # estensioni
        p += 2
        while d[p]: p += d[p] + 1
        p += 1
    if d[p] != 0x2C or d[p + 9] & 64: raise RuntimeError('This Pillow writes GIF data in an unexpected way')
    p += 10 + (3 << (d[p + 9] & 7) + 1 if d[p + 9] & 128 else 0)
    return d[p:d.rindex(b';')]


def _tavolozza(L, piatto, n):
    """Una tavolozza per tutta l'animazione, da un campione di tutti i fotogrammi. -> colori (k x 3), c'e' del trasparente?"""
    buchi, camp, quota = False, [], max(4000, 800000 // len(L.fot))
    for i in range(len(L.fot)):
        im = L.leggi(i); px = piatto(im).reshape(-1, 3)
        if L.sfondo is None:
            m = im[..., 3].reshape(-1) >= 128
            if not m.all(): buchi = True; px = px[m]
        camp.append(px[::max(1, len(px) // quota) | 1].copy()); L.fatto()              # passo dispari: non segue le colonne
    c = np.concatenate(camp); n -= buchi
    if not len(c): return np.full((1, 3), 255, np.uint8), buchi
    u = np.unique(c.astype(np.uint32) @ np.array([65536, 256, 1], np.uint32))
    if len(u) <= n: return np.stack([u >> 16, u >> 8 & 255, u & 255], 1).astype(np.uint8), buchi
    c = c[:len(c) // 512 * 512].reshape(-1, 512, 3) if len(c) >= 512 else c[None]
    q = Image.fromarray(np.ascontiguousarray(c)).quantize(n, method=0, kmeans=2)
    k = int(np.asarray(q).max()) + 1; return np.array(q.getpalette()[:k * 3], np.uint8).reshape(-1, 3), buchi


def _gif(L, f, loop, colori, dither, bordo):
    base = L.sfondo or (bordo and tuple(max(0, min(255, int(v))) for v in bordo[:3]))    # niente sfondo ne' bordo: chi resta tiene il suo colore pieno,
    def piatto(im): return _piatto(im, base) if base else im[..., :3].copy()            # cosi' non c'e' un filo chiaro o scuro su nessuna pagina
    tav, buchi = _tavolozza(L, piatto, max(2, min(256, int(colori)))); n = len(tav); h, w = L.forma
    tab = np.concatenate([tav, np.repeat(tav[:1], 256 - n, 0)])                         # i posti vuoti ripetono il primo colore
    pal = Image.new('P', (1, 1)); pal.putpalette(tab.reshape(-1).tolist())
    vuoto = tav[np.argmin(((tav.astype(int) - (base or (255, 255, 255))) ** 2).sum(1))]                     # sotto il trasparente: un colore esatto, niente errore da spargere
    f.write(b'GIF89a' + struct.pack('<2H3B', w, h, 0xF7, n if buchi else 0, 0) + tab.tobytes())
    if loop != 1: f.write(b'\x21\xFF\x0BNETSCAPE2.0\x03\x01' + struct.pack('<HB', min(65535, max(0, loop - 1)), 0))    # conta le RIpetizioni; una volta sola = niente blocco
    prima, tick, cs = None, 0, 0
    for i, (_, t) in enumerate(L.fot):
        im = L.leggi(i); rgb = piatto(im)
        if buchi: tr = im[..., 3] < 128; rgb[tr] = vuoto
        idx = np.array(Image.fromarray(rgb).quantize(palette=pal, dither=3 if dither else 0)); idx[idx >= n] = 0
        if buchi: idx[tr] = n; r = _riquadro(~tr)
        else: r = (0, 0, w, h) if prima is None else _riquadro(idx != prima); prima = idx
        x0, y0, x1, y1 = r; dati = struct.pack('<B4HB', 0x2C, x0, y0, x1 - x0, y1 - y0, 0) + _lzw(idx[y0:y1, x0:x1])
        tick += t; att = max(2, round(100 * tick / L.fps) - cs); cs += att              # centesimi: l'errore non si accumula
        while att:                                                                       # oltre 655 secondi: lo stesso fotogramma piu' volte
            a = att if att <= 65535 else min(65535, att - 2); att -= a
            f.write(struct.pack('<4BHBB', 0x21, 0xF9, 4, 9 if buchi else 4, a, n if buchi else 0, 0) + dati)
        L.fatto()
    f.write(b';')
    if cs > round(100 * L.tick / L.fps): L.nota = 'GIF cannot go faster than 50 frames per second: it plays a little slower'
    L.secondi = cs / 100


# ================================================================== PNG, APNG, WebP
def _png(im):
    b = io.BytesIO(); Image.fromarray(im).save(b, 'PNG', compress_level=4); return b.getvalue()


def _apng(L, f, loop):
    seq = 0
    def pezzo(tipo, d): f.write(struct.pack('>I', len(d)) + tipo + d + struct.pack('>I', zlib.crc32(tipo + d)))
    N, D = L.fps.numerator, L.fps.denominator; mx = 65535 // D                          # tenuta massima in un solo fotogramma (numeri a 16 bit)
    tot = sum(-(-t // mx) for _, t in L.fot)
    for i, t, im in L.tutti():
        x0, y0, x1, y1 = _riquadro(im[..., 3]) if i else (0, 0, L.forma[1], L.forma[0])
        d, p, dati = _png(np.ascontiguousarray(im[y0:y1, x0:x1])), 8, []
        while p < len(d):
            m, tipo = struct.unpack('>I4s', d[p:p + 8])
            if tipo == b'IDAT': dati.append(d[p + 8:p + 8 + m])
            if tipo == b'IHDR' and not i: f.write(d[:8]); pezzo(tipo, d[16:16 + m]); pezzo(b'acTL', struct.pack('>2I', tot, max(0, loop)))
            p += m + 12
        while t:
            k = min(t, mx); t -= k; r = Fraction(k * D, N)
            pezzo(b'fcTL', struct.pack('>5I2H2B', seq, x1 - x0, y1 - y0, x0, y0, r.numerator, r.denominator, 1, 0)); seq += 1    # poi si ripulisce, senza fondere
            for z in dati:
                if seq == 1: pezzo(b'IDAT', b''.join(dati)); break                      # il primo fotogramma e' anche il PNG normale
                pezzo(b'fdAT', struct.pack('>I', seq) + z); seq += 1
    pezzo(b'IEND', b'')


def _webp(L, f, loop):
    def u24(v): return struct.pack('<I', v)[:3]
    f.write(b'RIFF\0\0\0\0WEBP'); tick = ms = 0
    for i, t, im in L.tutti():
        x0, y0, x1, y1 = _riquadro(im[..., 3]); x0 &= ~1; y0 &= ~1                      # l'angolo sta su numeri pari
        if not i: f.write(struct.pack('<4sIB3x', b'VP8X', 10, 2 | (16 if L.sfondo is None else 0)) + u24(L.forma[1] - 1) + u24(L.forma[0] - 1) + struct.pack('<4sIIH', b'ANIM', 6, 0, min(65535, max(0, loop))))
        b = io.BytesIO(); Image.fromarray(np.ascontiguousarray(im[y0:y1, x0:x1])).save(b, 'WEBP', lossless=True, quality=25, method=2); d, p = b.getvalue(), 12
        while d[p:p + 4] != b'VP8L': p += 8 + (struct.unpack('<I', d[p + 4:p + 8])[0] + 1 & ~1)
        d = d[p:]; m = struct.unpack('<I', d[4:8])[0]; d = d[:8 + (m + 1 & ~1)]
        tick += t; dur = round(1000 * tick / L.fps) - ms; ms += dur
        f.write(struct.pack('<4sI', b'ANMF', 16 + len(d)) + u24(x0 // 2) + u24(y0 // 2) + u24(x1 - x0 - 1) + u24(y1 - y0 - 1) + u24(min(dur, 0xFFFFFF)) + b'\x03' + d)
    m = f.tell() - 8
    if m > LIM32: raise ValueError('The animation is too big for a WebP file (4 GB)')
    f.seek(4); f.write(struct.pack('<I', m)); L.secondi = ms / 1000


def _sequenza(L, cart, base):
    n, cif = 0, max(4, len(str(L.tick)))
    for _, t, im in L.tutti():
        d = _png(im); primo = None
        for _ in range(t):
            n += 1; p = os.path.join(cart, f'{base}_{n:0{cif}d}.png')
            if primo:                                   # tenuto fermo: lo stesso file con un altro nome, o una copia dove non si puo'
                L.stop()
                try: os.link(primo, p); continue
                except (OSError, NotImplementedError, AttributeError): pass
            with open(p, 'wb') as f: f.write(d)
            primo = primo or p


# ================================================================== ProRes e MP4, attraverso ffmpeg
def _chiudi(p):
    if p.poll() is not None: return
    if os.name == 'nt':                                 # winget, scoop e chocolatey mettono un programmino davanti: si chiude anche quello vero
        try: subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], stdin=subprocess.DEVNULL, capture_output=True, timeout=10, creationflags=NOWIN)
        except (OSError, subprocess.SubprocessError): pass
    try: p.kill()
    except OSError: pass


class _Guardia:
    """Guarda ffmpeg da un altro filo: chi gli passa i fotogrammi resta fermo nella scrittura se lui non legge, e STOP non arriverebbe mai."""
    def __init__(s, L, p, tmp):
        s.L, s.p, s.tmp, s.perche, s.t, s.fine = L, p, tmp, '', time.monotonic(), threading.Event()
        s.filo = threading.Thread(target=s.gira, daemon=True); s.filo.start()

    def gira(s):
        prima, giro = None, time.monotonic()
        while not s.fine.wait(.1):
            t, giro = giro, time.monotonic()
            if giro - t > 5: s.t = giro                 # il computer dormiva: non e' colpa di ffmpeg
            try: st = os.stat(s.tmp); ora = (st.st_size, st.st_mtime_ns)
            except OSError: ora = None
            if ora != prima: prima = ora; s.t = time.monotonic()
            if s.L.fermo and s.L.fermo(): s.perche = 'stop'
            elif s.dentro and time.monotonic() - s.t > MUTO: s.perche = 'muto'
            if s.perche: _chiudi(s.p); return

    dentro = False                                      # True solo mentre si aspetta ffmpeg: comporre un fotogramma puo' durare quanto vuole

    def scrivi(s, d):
        s.t = time.monotonic(); s.dentro = True; s.p.stdin.write(d); s.dentro = False

    def controlla(s):
        if s.perche == 'stop': raise Fermato()
        if s.perche: raise RuntimeError('ffmpeg stopped answering, so the export was closed. Try again, or choose another format.')


def _tubo(L, tmp, fmt, exe):
    h, w = L.forma = L.leggi(0).shape[:2]; W, H = w, h; mp4 = fmt == 'mp4'
    if mp4 and (w | h) & 1: W, H = w + (w & 1), h + (h & 1); L.nota = f'Size made even: {W} x {H}'
    if mp4: cod = ['-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-f', 'mp4']
    else: cod = ['-c:v', 'prores_ks', '-profile:v', '4', '-pix_fmt', 'yuva444p10le', '-alpha_bits', '16', '-vendor', 'apl0', '-f', 'mov']
    cmd = [exe, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24' if mp4 else 'rgba', '-video_size', f'{W}x{H}',
           '-framerate', f'{L.fps.numerator}/{L.fps.denominator}', '-i', 'pipe:0', '-an', '-vf', 'scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int',
           '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv'] + cod + [tmp]
    with tempfile.TemporaryFile() as err:
        def rotto(): g.controlla(); err.seek(0); return RuntimeError('ffmpeg could not write the file: ' + (err.read().decode('utf-8', 'replace').strip()[-400:] or f'exit code {p.returncode}'))
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err, creationflags=NOWIN); g = _Guardia(L, p, tmp)
        try:
            for i, (_, t) in enumerate(L.fot):
                im = L.leggi(i) if mp4 else L.rgba(i)
                if mp4:
                    im = _piatto(im, L.sfondo or (255, 255, 255))
                    if (W, H) != (w, h): im = cv2.copyMakeBorder(im, 0, H - h, 0, W - w, cv2.BORDER_REPLICATE)
                d = np.ascontiguousarray(im).tobytes()
                for _ in range(t):
                    L.stop()
                    try: g.scrivi(d)
                    except OSError: p.wait(10); raise rotto() from None
                L.fatto()
            g.t = time.monotonic(); g.dentro = True
            try: p.stdin.close()
            except OSError: pass
            while p.poll() is None: L.stop(); time.sleep(.02)
            g.controlla()
            if p.returncode: raise rotto()
        finally:
            g.fine.set()
            if p.poll() is None: _chiudi(p)
            try: p.wait(10)
            except subprocess.TimeoutExpired: pass
            try: p.stdin.close()
            except OSError: pass
    L.forma = (H, W)


# ================================================================== il file finito al suo posto
def _nomi(dest, ext):
    yield dest + ext
    k = 2
    while True: yield f'{dest}_{k}{ext}'; k += 1


def _libero(dest, ext):
    return next(p for p in _nomi(dest, ext) if not os.path.lexists(p))


def _posa(tmp, dest, ext):
    """Il temporaneo prende il primo nome libero: prima lo si prenota (cosi' non si copre mai niente), poi ci si mette sopra il file."""
    for p in _nomi(dest, ext):
        try: os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError: continue
        except PermissionError:
            if os.path.lexists(p): continue             # Windows risponde cosi' se il nome e' di una cartella
            raise
        try: os.replace(tmp, p)
        except BaseException: os.remove(p); raise
        return p


def _posa_cartella(tmp, dest, base):
    while True:
        p = _libero(dest, ''); b = os.path.basename(p)
        if b != base:                                   # il nome e' stato preso nel frattempo
            for f in os.listdir(tmp): os.rename(os.path.join(tmp, f), os.path.join(tmp, b + f[len(base):]))
            base = b
        try: os.rename(tmp, p); return p
        except OSError:
            if not os.path.lexists(p): raise


_VIVI = set()                                           # i temporanei di adesso
_TMP = re.compile(r'\.scn_[0-9a-f]{12}\.tmp')


def _togli(tmp):
    for i in range(10):                                 # Windows: un ffmpeg appena chiuso tiene il file ancora un attimo
        try:
            if os.path.isdir(tmp) and not os.path.islink(tmp): shutil.rmtree(tmp)
            elif os.path.lexists(tmp): os.remove(tmp)
            return True
        except OSError: time.sleep(.1)
    return False                                        # lo toglie pulisci() al prossimo avvio


def pulisci(cartella):
    """All'avvio: i temporanei di un'esportazione interrotta con SCN chiuso di colpo. -> quanti"""
    try: nn = [n for n in os.listdir(cartella) if _TMP.fullmatch(n) and n not in _VIVI]
    except OSError: return 0
    return sum(_togli(os.path.join(cartella, n)) for n in nn)


def esporta(fmt, fotogrammi, dest, fps, *, loop=0, sfondo=None, colori=256, dither=True, avanzamento=None, fermo=None, bordo=None):
    """Scrive l'animazione. dest = percorso senza estensione. Non copre mai un file che c'e' gia' (_2, _3...) e se si ferma non lascia niente.
    bordo = (r, g, b): solo per la GIF trasparente, il colore della pagina su cui sfumare il bordo morbido; None = il colore del soggetto."""
    voce = next((v for v in FORMATI if v[0] == fmt), None)
    if not voce: raise ValueError(f'Unknown format: {fmt}')
    exe = _ffmpeg() if voce[4] else None; no = _perche(fmt, voce[4], exe)
    if no: raise RuntimeError(f'{voce[1]} is not available: {no}')
    L = _Lavoro(fotogrammi, fps, sfondo, avanzamento, fermo, 2 if fmt == 'gif' else 1); ext = voce[2]; loop = max(0, int(loop))
    h, w = L.leggi(0).shape[:2]
    if max(w, h) > LATO.get(fmt, 1 << 30): raise ValueError(f'{voce[1]} cannot be larger than {LATO[fmt]} pixels per side')
    dest = os.path.abspath(dest); cart = os.path.dirname(dest); os.makedirs(cart, exist_ok=True)
    tmp = os.path.join(cart, f'.scn_{uuid.uuid4().hex[:12]}.tmp'); _VIVI.add(os.path.basename(tmp))
    try:
        if fmt == 'png':
            os.mkdir(tmp); base = os.path.basename(_libero(dest, '')); _sequenza(L, tmp, base); L.stop()
            peso = sum(os.path.getsize(os.path.join(tmp, f)) for f in os.listdir(tmp)); p = _posa_cartella(tmp, dest, base)
        else:
            if voce[4]: _tubo(L, tmp, fmt, exe)
            else:
                with open(tmp, 'wb') as f:
                    if fmt == 'mov': _mov(L, f)
                    elif fmt == 'gif': _gif(L, f, loop, colori, dither, bordo)
                    elif fmt == 'apng': _apng(L, f, loop)
                    else: _webp(L, f, loop)
                    f.flush(); os.fsync(f.fileno())
            L.stop(); peso = os.path.getsize(tmp); p = _posa(tmp, dest, ext)
    finally:
        _togli(tmp); _VIVI.discard(os.path.basename(tmp))
    return {'file': p, 'bytes': peso, 'w': L.forma[1], 'h': L.forma[0], 'fotogrammi': L.tick, 'secondi': L.secondi, 'nota': L.nota}
