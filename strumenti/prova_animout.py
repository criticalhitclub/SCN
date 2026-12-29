"""Prove di animout.py (esportazione delle animazioni). (5.33)

    python strumenti/prova_animout.py [cartella con delle foto PNG] [--senza4k]

Fotogrammi veri: foto ritagliate col bordo morbido che si muovono sul trasparente. Quello che esce si rilegge con programmi
diversi da chi l'ha scritto: ffmpeg / ffprobe e Pillow. Senza ffmpeg le prove che lo usano falliscono: qui serve, in SCN no."""
import os, sys, glob, json, math, time, shutil, subprocess, tempfile, threading
from dove import PROG   # (5.34)
sys.path.insert(0, PROG)
import numpy as np
import cv2
from PIL import Image
import animout as A

ARG = [a for a in sys.argv[1:] if not a.startswith('--')]
FOTO = sorted(glob.glob(os.path.join(ARG[0] if ARG else '/tmp/demo/foto', '*.png')))
NO = []
T = tempfile.mkdtemp(prefix='animout_')


def dice(cosa, va, extra=''):
    va = bool(va)
    if not va: NO.append(cosa)
    print(('  ok   ' if va else '  NO   ') + cosa + (f'  [{extra}]' if str(extra) else ''), flush=True)


def prova(nome, f):
    try: f()
    except Exception as e: dice(nome, False, f'{type(e).__name__}: {e}')


def errore(f, tipo=Exception):
    try: f()
    except tipo as e: return e
    return None


# ================================================================== fotogrammi e letture
_foto = {}


def scena(w, h, n, tenute=None, pieno=False):
    """n fotogrammi: tre foto ritagliate (ovale, bordo morbido) che girano su un foglio trasparente (o su una foto intera)."""
    d = int(min(w, h) * .55)
    for i in range(3):
        if (i, d) not in _foto:
            im = cv2.imread(FOTO[i % len(FOTO)], cv2.IMREAD_COLOR); k = min(im.shape[:2]); im = cv2.cvtColor(cv2.resize(im[:k, :k], (d, d), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
            m = np.zeros((d, d), np.uint8); cv2.ellipse(m, (d // 2, d // 2), (int(d * .45), int(d * .33)), 30 * i, 0, 360, 255, -1)
            _foto[i, d] = im, cv2.GaussianBlur(m, (0, 0), max(1, d / 150))
    if pieno and (w, h) not in _foto: _foto[w, h] = cv2.cvtColor(cv2.resize(cv2.imread(FOTO[-2]), (w, h), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    def fai(j):
        def leggi():
            c = np.zeros((h, w, 4), np.uint8)
            if pieno: c[..., :3] = _foto[w, h]; c[..., 3] = 255
            for i in range(3):
                im, m = _foto[i, d]; g = 2 * math.pi * (j / n + i / 3)
                x, y = int((w - d) * (.5 + .48 * math.cos(g))), int((h - d) * (.5 + .48 * math.sin(g))); z = c[y:y + d, x:x + d]
                if pieno: q = m[..., None].astype(np.uint16); z[..., :3] = (im * q + z[..., :3] * (255 - q)) // 255
                else: su = m > z[..., 3]; z[su] = np.dstack([im, m])[su]
            return c
        return leggi
    return [(fai(j), (tenute or [1])[j % len(tenute or [1])]) for j in range(n)]


def pulito(im):
    im = im.copy(); im[im[..., 3] == 0] = 0; return im


def su(im, col):
    a = im[..., 3:].astype(float) / 255; return im[..., :3] * a + np.array(col) * (1 - a)


def ff(p, w, h, pix='rgba', prima=(), poi=()):
    """Fotogrammi decodificati da ffmpeg, uno alla volta (niente frequenza forzata: esattamente quelli del file)."""
    e = subprocess.Popen(['/usr/local/bin/ffmpeg' if os.path.exists('/usr/local/bin/ffmpeg') else 'ffmpeg', '-v', 'error', *prima, '-i', p, *poi, '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', pix, '-'], stdout=subprocess.PIPE)
    c = len(pix) if pix in ('rgba', 'rgb24') else 0; c = 3 if pix == 'rgb24' else c
    while True:
        b = e.stdout.read(w * h * c)
        if len(b) < w * h * c: break
        yield np.frombuffer(b, np.uint8).reshape(h, w, c)
    e.wait()


def sonda(p):
    r = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-show_streams', '-show_format', '-of', 'json', p], capture_output=True, text=True)
    d = json.loads(r.stdout or '{}'); return (d.get('streams') or [{}])[0], d.get('format', {}), r.stderr


def uguali(p, fot, w, h, sfondo=None):
    """Ogni pixel di ogni tick, alfa compresa."""
    g = ff(p, w, h); n = male = 0
    for leggi, t in fot:
        s = leggi(); s = pulito(s) if sfondo is None else A._pieno(A._piatto(s, sfondo))
        for _ in range(t):
            d = next(g, None)
            if d is None: return n, 'missing frames'
            n += 1; male += int((d != s).sum())
    return n, male + sum(1 for _ in g)


def psnr(a, b, m=None):
    d = (np.asarray(a, float) - np.asarray(b, float)) ** 2; d = d[m] if m is not None else d; return 99. if not d.mean() else 10 * math.log10(65025 / d.mean())


def sporco():
    return [f for f in os.listdir(T) if f.endswith('.tmp')]


def D(n): return os.path.join(T, n)


# ================================================================== MOV
def mov():
    for (w, h), n, fps, r in (((320, 240), 24, 12, '12/1'), ((321, 241), 12, 23.976, '24000/1001'), ((1280, 720), 12, 29.97, '30000/1001'), ((1920, 1080), 12, 25, '25/1'), ((640, 480), 12, 12.5, '25/2'), ((320, 240), 12, 60, '60/1')):
        f = scena(w, h, n, [1, 1, 3, 1, 2]); e = A.esporta('mov', f, D(f'mov{w}_{fps}'), fps); s, fo, err = sonda(e['file']); k = sum(t for _, t in f)
        dice(f'mov {w}x{h} {fps} fps: ffprobe', s.get('codec_name') == 'qtrle' and s.get('pix_fmt') == 'argb' and (s['width'], s['height']) == (w, h) and s['r_frame_rate'] == s['avg_frame_rate'] == r and s['nb_read_frames'] == str(k) == s['nb_frames'] and not err,
             f"{s.get('codec_name')} {s.get('pix_fmt')} {s.get('r_frame_rate')} {s.get('nb_read_frames')} frames")
        dice(f'mov {w}x{h} {fps} fps: every pixel and alpha identical', uguali(e['file'], f, w, h) == (k, 0), f"{k} frames, {e['bytes'] / 1e6:.1f} MB")
        dice(f'mov {w}x{h} {fps} fps: returned values', e['fotogrammi'] == k and abs(e['secondi'] - float(fo['duration'])) < .002 and e['bytes'] == os.path.getsize(e['file']) and (e['w'], e['h']) == (w, h), e['secondi'])
    p = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'packet=flags', '-of', 'csv=p=0', e['file']], capture_output=True, text=True).stdout.split()
    dice('mov: every frame is a key frame', len(p) == k and all(x.startswith('K') for x in p))
    f = scena(320, 240, 4); e = A.esporta('mov', f, D('mov_fondo'), 12, sfondo=(20, 200, 90)); dice('mov flattened on a colour', uguali(e['file'], f, 320, 240, (20, 200, 90)) == (4, 0))
    # casi cattivi: ripetizioni lunghe 1..400, a cavallo delle righe e delle fasce, larghezze minime
    g = np.random.default_rng(5); tutto = True
    for w, h in ((1, 1), (1, 7), (2, 3), (127, 5), (128, 5), (129, 5), (255, 4), (257, 9), (1000, 40), (3000, 720)):
        v = np.repeat(g.integers(0, 1 << 32, w * h, dtype=np.uint32) | 0xFF000000, g.choice([1, 1, 1, 2, 3, 126, 127, 128, 129, 130, 256, 257, 400], w * h))[:w * h] if w * h < 1e5 else np.tile(g.integers(0, 3, 7919, dtype=np.uint32) * 77 | 0x80000000, w * h // 7919 + 1)[:w * h]
        im = v.astype('<u4').view(np.uint8).reshape(h, w, 4); e = A.esporta('mov', [(lambda: im, 1)], D('casi'), 10); tutto &= uguali(e['file'], [(lambda: im, 1)], w, h) == (1, 0)
    dice('mov: random runs, widths 1 to 3000', tutto)
    c = A._rle(np.zeros((1080, 1920, 4), np.uint8)); dice('mov: an empty full HD frame packs', len(c) == 7 + 1080 * (2 + 15 * 5), f'{len(c)} bytes')
    prima, A.LIM32 = A.LIM32, 60000                     # finge di essere oltre i 4 GB: mdat a 64 bit e co64
    try: f = scena(320, 240, 6); e = A.esporta('mov', f, D('grande'), 24)
    finally: A.LIM32 = prima
    b = open(e['file'], 'rb').read(); dice('mov: the layout for more than 4 GB (64-bit mdat, co64)', b'co64' in b and b'stco' not in b and b[20:28] == b'\0\0\0\x01mdat' and uguali(e['file'], f, 320, 240) == (6, 0))


# ================================================================== GIF
def blocchi_gif(p):
    """Letti dai byte: ritardi, disposal, trasparenza, giri."""
    d = open(p, 'rb').read(); q = 13 + (3 << (d[10] & 7) + 1 if d[10] & 128 else 0); r = {'rit': [], 'disp': set(), 'tr': set(), 'giri': None, 'locali': 0, 'n': 0}
    while d[q] != 0x3B:
        if d[q] == 0x21:
            if d[q + 1] == 0xF9: r['rit'].append(d[q + 4] | d[q + 5] << 8); r['disp'].add(d[q + 3] >> 2 & 7); r['tr'].add(d[q + 6] if d[q + 3] & 1 else None)
            if d[q + 3:q + 14] == b'NETSCAPE2.0': r['giri'] = d[q + 16] | d[q + 17] << 8
            q += 2
        else: r['locali'] += d[q + 9] >> 7; r['n'] += 1; q += 11
        while d[q]: q += d[q] + 1
        q += 1
    r['resto'] = len(d) - q - 1; return r


def pil(p):
    im = Image.open(p)
    for i in range(getattr(im, 'n_frames', 1)): im.seek(i); im.load(); yield im.info.get('duration'), np.array(im.convert('RGBA'))


def gif():
    for w, h, fps, ten in ((320, 240, 12, [1, 4, 1]), (321, 241, 23.976, [1]), (1280, 720, 30, [1, 1, 2]), (1920, 1080, 7, [1])):
        f = scena(w, h, 12, ten); e = A.esporta('gif', f, D(f'g{w}_{fps}'), fps); b = blocchi_gif(e['file']); L = list(pil(e['file'])); vero = sum(t for _, t in f) / float(A._razione(fps))
        dice(f'gif {w}x{h} {fps} fps: frames and size (Pillow)', len(L) == b['n'] == 12 and Image.open(e['file']).size == (w, h) and not b['locali'] and not b['resto'], f"{len(L)} frames, {e['bytes'] / 1e6:.1f} MB")
        dice(f'gif {w}x{h} {fps} fps: total duration', abs(sum(b['rit']) / 100 - vero) <= .0051 and abs(e['secondi'] - sum(b['rit']) / 100) < 1e-9 and min(b['rit']) >= 2 and [x for x, _ in L] == [10 * x for x in b['rit']], f"{sum(b['rit']) / 100} s, wanted {vero:.3f}; delays {sorted(set(b['rit']))}")
        al = all(((d[..., 3] == 255) == (l()[..., 3] >= 128)).all() and set(np.unique(d[..., 3])) <= {0, 255} for (_, d), (l, _) in zip(L, f)); dice(f'gif {w}x{h} {fps} fps: transparency is the 50% threshold, in every frame', al and b['disp'] == {2} and b['tr'] == {255})
        q = []; bordo = []
        for (_, d), (l, _) in zip(L, f):
            s = l(); m = s[..., 3] >= 128; o = s[..., :3].astype(float)
            q.append(psnr(d[..., :3], o, m)); mb = m & (s[..., 3] < 200); bordo.append(float((d[..., :3][mb].astype(float) - o[mb]).mean()))
        dice(f'gif {w}x{h} {fps} fps: colours close to the source, edge neither lighter nor darker', min(q) > 25 and max(map(abs, bordo)) < 2, f'PSNR {min(q):.1f} dB with dither, mean error on the edge {min(bordo):+.1f}')
    f = scena(1280, 720, 6)                             # il filo attorno al soggetto, su pagine diverse: ultimo pixel rimasto contro il colore vero del soggetto
    for nome, pag in (('dark grey', (60, 60, 60)), ('white', (255, 255, 255))):
        for b, che in ((None, 'the subject itself'), (pag, 'the edge blended on that colour')):
            e = A.esporta('gif', f, D('filo'), 12, bordo=b); err = []
            for (_, d), (l, _) in zip(pil(e['file']), f):
                s = l(); m = (s[..., 3] >= 128) & (s[..., 3] < 250); v = s[..., :3].astype(float) if b is None else su(s, b); err.append(float((su(d, pag)[m] - v[m]).mean()))
            dice(f"gif over {nome}, bordo={b}: the kept edge is {che}", max(map(abs, err)) < 2, f'mean error {max(err, key=abs):+.2f} levels of 255')
    A.esporta('gif', f, D('sf1'), 12, sfondo=(20, 200, 90)); A.esporta('gif', f, D('sf2'), 12, sfondo=(20, 200, 90), bordo=(255, 0, 0)); dice('gif with sfondo: bordo changes nothing', open(D('sf1.gif'), 'rb').read() == open(D('sf2.gif'), 'rb').read())
    f = scena(320, 240, 6); s0 = f[0][0]
    for giri, atteso in ((0, 0), (1, None), (2, 1), (5, 4)):
        e = A.esporta('gif', f, D('giri'), 10, loop=giri); dice(f'gif loop={giri}: NETSCAPE block', blocchi_gif(e['file'])['giri'] == atteso, atteso)
    f2 = [(s0, 1), (s0, 1), (s0, 2), (f[1][0], 1)]; e = A.esporta('gif', f2, D('uguali'), 10); dice('gif: identical frames are not merged', blocchi_gif(e['file'])['rit'] == [10, 10, 20, 10] and len(list(pil(e['file']))) == 4)
    e = A.esporta('gif', f, D('g60'), 60); dice('gif at 60 fps: delays never below 2/100, and it says so', set(blocchi_gif(e['file'])['rit']) == {2} and e['nota'] and e['secondi'] == .12, e['nota'])
    e = A.esporta('gif', [(s0, 700), (f[1][0], 1)], D('lungo'), 1); b = blocchi_gif(e['file']); dice('gif: a frame held for 700 seconds', sum(b['rit']) == 70100 and min(b['rit']) >= 2, b['rit'])
    f = scena(480, 360, 8, pieno=True); e = A.esporta('gif', f, D('piena'), 12, dither=False); b = blocchi_gif(e['file']); L = list(pil(e['file']))
    dice('gif without transparency: no transparent index, every frame right', b['tr'] == {None} and len(L) == 8 and min(psnr(d[..., :3], l()[..., :3]) for (_, d), (l, _) in zip(L, f)) > 25, f"PSNR {min(psnr(d[..., :3], l()[..., :3]) for (_, d), (l, _) in zip(L, f)):.1f} dB")
    f = scena(320, 240, 6); e = A.esporta('gif', f, D('colorata'), 12, sfondo=(20, 200, 90)); L = list(pil(e['file'])); dice('gif flattened on a colour', all((d[..., 3] == 255).all() and np.abs(d[:5, :5, :3].astype(int) - (20, 200, 90)).max() <= 3 for _, d in L), L[0][1][0, 0])
    for c in (2, 16, 256):
        e = A.esporta('gif', f, D('colori'), 12, colori=c); t = {tuple(x) for _, d in pil(e['file']) for x in np.unique(d[d[..., 3] == 255], axis=0)}; dice(f'gif colori={c}: at most {c - 1} colours + transparent, one palette', len(t) <= c - 1, len(t))
    vuoto = np.zeros((50, 60, 4), np.uint8); e = A.esporta('gif', [(lambda: vuoto, 1), (s0 and (lambda: s0()[:50, :60].copy()), 1), (lambda: vuoto, 1)], D('vuoto'), 10); L = list(pil(e['file'])); dice('gif: fully empty frames', len(L) == 3 and not L[0][1][..., 3].any() and not L[2][1][..., 3].any())
    f = scena(320, 240, 6); e = A.esporta('gif', f, D('gff'), 10); g = list(ff(e['file'], 320, 240)); L = list(pil(e['file'])); dice('gif: ffmpeg and Pillow see the same frames', len(g) == 6 and all((pulito(a) == pulito(b)).all() for a, (_, b) in zip(g, L)))


# ================================================================== PNG, APNG, WebP
def altri():
    f = scena(321, 241, 12, [1, 3, 1]); k = sum(t for _, t in f)
    e = A.esporta('png', f, D('seq'), 12); L = sorted(os.listdir(e['file'])); att = [l for l, t in f for _ in range(t)]
    dice('png sequence: names, one file per tick', L == [f'seq_{i:04d}.png' for i in range(1, k + 1)] and e['bytes'] == sum(os.path.getsize(os.path.join(e['file'], x)) for x in L), f'{len(L)} files')
    dice('png sequence: identical pixels', all((np.array(Image.open(os.path.join(e['file'], x))) == pulito(l())).all() for x, l in zip(L, att)))
    dice('png sequence: held frames are hard links', len({os.stat(os.path.join(e['file'], x)).st_ino for x in L}) == 12)
    vero, os.link = os.link, lambda *a: (_ for _ in ()).throw(OSError('no links here'))
    try: e = A.esporta('png', f, D('seq'), 12)
    finally: os.link = vero
    L = sorted(os.listdir(e['file'])); dice('png sequence: copies where links are not possible, and a second folder', e['file'] == D('seq_2') and len(L) == k and L[0] == 'seq_2_0001.png' and (np.array(Image.open(os.path.join(e['file'], L[2]))) == pulito(att[2]())).all())
    for fmt in ('apng', 'webp'):
        if not [x for x in A.formati() if x['id'] == fmt][0]['ok']: dice(f'{fmt}: not available here', True); continue
        for w, h, fps, ten in ((321, 241, 23.976, [1, 3, 1]), (1280, 720, 30, [1])):
            f = scena(w, h, 12, ten); e = A.esporta(fmt, f, D(f'{fmt}{w}'), fps, loop=3); L = list(pil(e['file'])); im = Image.open(e['file']); vero = sum(t for _, t in f) / float(A._razione(fps))
            dice(f'{fmt} {w}x{h}: 12 frames, size, loop, duration', len(L) == 12 and im.size == (w, h) and im.info.get('loop') == 3 and abs(sum(x for x, _ in L) / 1000 - vero) < .002 and abs(e['secondi'] - vero) < .001, f"{sum(x for x, _ in L) / 1000:.3f} s, {e['bytes'] / 1e6:.1f} MB")
            dice(f'{fmt} {w}x{h}: every pixel and alpha identical (Pillow)', all((pulito(d) == pulito(l())).all() for (_, d), (l, _) in zip(L, f)))
        s0 = f[0][0]; e = A.esporta(fmt, [(s0, 1), (s0, 200), (f[1][0], 1)], D(fmt + 'fermi'), 23.976); L = list(pil(e['file'])); dice(f'{fmt}: identical and long held frames', abs(sum(x for x, _ in L) - 202 / 24 * 1001) < 2 and (pulito(L[-1][1]) == pulito(f[1][0]())).all(), f'{len(L)} frames in the file')
        e = A.esporta(fmt, f[:2], D(fmt + 'piatto'), 10, sfondo=(1, 2, 3)); dice(f'{fmt} flattened on a colour', all((d == A._pieno(A._piatto(l(), (1, 2, 3)))).all() for (_, d), (l, _) in zip(pil(e['file']), f)))
    f = scena(320, 240, 6); g = list(ff(A.esporta('apng', f, D('apngff'), 10, loop=1)['file'], 320, 240)); dice('apng: every pixel identical in ffmpeg too', len(g) == 6 and all((pulito(a) == pulito(l())).all() for a, (l, _) in zip(g, f)))


# ================================================================== ProRes e MP4
def tubi():
    for w, h, fps, r in ((1280, 720, 23.976, '24000/1001'), (321, 241, 12, '12/1')):
        f = scena(w, h, 12, [1, 1, 2]); k = sum(t for _, t in f); e = A.esporta('prores', f, D(f'pr{w}'), fps); s, _, err = sonda(e['file'])
        dice(f'prores {w}x{h}: ffprobe', s['codec_name'] == 'prores' and s['profile'] == '4444' and s['pix_fmt'].startswith('yuva444p') and (s['width'], s['height']) == (w, h) == (e['w'], e['h']) and s['r_frame_rate'] == r and s['nb_read_frames'] == str(k), f"{s['profile']} {s['pix_fmt']} {s['r_frame_rate']} {s['nb_read_frames']} frames")
        L = list(ff(e['file'], w, h, poi=('-vf', 'scale=in_color_matrix=bt709:in_range=tv'))); att = [l for l, t in f for _ in range(t)]; a = max(int(np.abs(d[..., 3].astype(int) - l()[..., 3]).max()) for d, l in zip(L, att))
        q = [psnr(d[..., :3], l()[..., :3], l()[..., 3] == 255) for d, l in zip(L, att)]; b = [psnr(su(d, (128,) * 3), su(l(), (128,) * 3), (l()[..., 3] > 0) & (l()[..., 3] < 255)) for d, l in zip(L, att)]
        dice(f'prores {w}x{h}: alpha and colours', a <= 1 and min(q) > 36 and min(b) > 36, f'alpha off by {a} at most, PSNR inside {min(q):.1f} dB, on the edge {min(b):.1f} dB')
    for w, h, sf in ((1280, 720, None), (321, 241, (20, 200, 90))):
        f = scena(w, h, 12, [1, 1, 2]); k = sum(t for _, t in f); e = A.esporta('mp4', f, D(f'mp{w}'), 29.97, sfondo=sf); s, _, _ = sonda(e['file']); W, H = w + (w & 1), h + (h & 1); b = open(e['file'], 'rb').read()
        dice(f'mp4 {w}x{h}: ffprobe, even size, faststart', s['codec_name'] == 'h264' and s['pix_fmt'] == 'yuv420p' and (s['width'], s['height']) == (W, H) == (e['w'], e['h']) and s['r_frame_rate'] == '30000/1001' and s['nb_read_frames'] == str(k) and b.index(b'moov') < b.index(b'mdat') and bool(e['nota']) == ((W, H) != (w, h)), e['nota'] or f"{s['pix_fmt']} {s['r_frame_rate']}")
        L = ff(e['file'], W, H, 'rgb24', poi=('-vf', 'scale=in_color_matrix=bt709:in_range=tv')); q = min(psnr(d[:h, :w], su(l(), sf or (255,) * 3)) for d, l in zip(L, [l for l, t in f for _ in range(t)])); dice(f'mp4 {w}x{h}: colours', q > 32, f'PSNR {q:.1f} dB')
    path, posti = os.environ.get('PATH', ''), A._posti; os.environ['PATH'] = ''; A._posti = lambda: []
    try:
        v = {x['id']: x for x in A.formati()}; dice('no ffmpeg: ProRes and MP4 off with the reason, the others on', all(not v[i]['ok'] and 'ffmpeg' in v[i]['perche'] for i in ('prores', 'mp4')) and all(v[i]['ok'] for i in ('gif', 'mov', 'png', 'apng')), v['mp4']['perche'])
        for i in ('prores', 'mp4'): e = errore(lambda: A.esporta(i, f, D('senza'), 12)); dice(f'no ffmpeg: esporta({i}) says why', e and 'ffmpeg' in str(e) and not os.path.exists(D('senza') + v[i]['ext']), e)
        e = A.esporta('mov', scena(320, 240, 3), D('mov_senza'), 12); dice('no ffmpeg: the MOV with alpha is written all the same', e['bytes'] > 1000)
    finally: os.environ['PATH'] = path; A._posti = posti
    if os.name != 'nt':                                 # un ffmpeg che muore a meta'
        q = D('finto'); os.mkdir(q); x = os.path.join(q, 'ffmpeg'); open(x, 'w').write('#!/bin/sh\ncase "$*" in *-encoders*) echo " V..... libx264 x"; exit 0;; esac\necho "disk is broken" >&2; exit 3\n'); os.chmod(x, 0o755); os.environ['PATH'] = q + os.pathsep + path
        try: e = errore(lambda: A.esporta('mp4', f, D('rotto'), 12)); dice('ffmpeg fails: its message, nothing left', e and 'disk is broken' in str(e) and not sporco() and not os.path.exists(D('rotto.mp4')), e); dice('an ffmpeg without prores_ks: ProRes off with the reason', 'prores_ks' in A.formati()[5]['perche'], A.formati()[5]['perche'])
        finally: os.environ['PATH'] = path


# ================================================================== contratto, stop, errori, nomi
def contratto():
    v = A.formati(); dice('formati(): ids, names, extensions, alpha', [(x['id'], x['ext'], x['alpha']) for x in v] == [('gif', '.gif', '1bit'), ('mov', '.mov', 'full'), ('png', '', 'full'), ('apng', '.png', 'full'), ('webp', '.webp', 'full'), ('prores', '.mov', 'full'), ('mp4', '.mp4', 'no')] and all(set(x) == {'id', 'nome', 'ext', 'alpha', 'ok', 'perche'} for x in v), ', '.join(x['nome'] for x in v if x['ok']))
    f = scena(320, 240, 12, [1, 2])
    for x in v:
        i = x['id']
        if not x['ok']: continue
        passi = []; e = A.esporta(i, f, D('nome.con.punti ' + i), 12, avanzamento=lambda a, b: passi.append((a, b))); e2 = A.esporta(i, f, D('nome.con.punti ' + i), 12)
        dice(f'{i}: name, _2 when it exists, progress up to 12 of 12', e['file'] == D('nome.con.punti ' + i) + x['ext'] and e2['file'] == D('nome.con.punti ' + i) + '_2' + x['ext'] and passi[-1] == (12, 12) and all(b == 12 for _, b in passi) and passi == sorted(passi) and {a for a, _ in passi} >= set(range(1, 13)))
        n = [0]
        def fermo(): n[0] += 1; return n[0] > 8
        s = errore(lambda: A.esporta(i, f, D('stop ' + i), 12, fermo=fermo), A.Fermato); g = [(f[0][0], 1)] * 5 + [(lambda: 1 / 0, 1)]; z = errore(lambda: A.esporta(i, g, D('stop ' + i), 12), ZeroDivisionError)
        dice(f'{i}: stop and errors leave nothing', s is not None and z is not None and not sporco() and not os.path.lexists(D('stop ' + i) + x['ext']))
    a, b = f[0][0], scena(322, 240, 3)[0][0]
    dice('wrong input: clear errors', all(errore(lambda q=q: A.esporta('mov', q[0], D('male'), q[1]), ValueError) for q in (([], 12), ([(a, 0)], 12), ([(a, 1), (b, 1)], 12), ([(a, 1)], 0), ([(a, 1)], 61), ([(lambda: np.zeros((4, 4, 3), np.uint8), 1)], 12))) and errore(lambda: A.esporta('avi', f, D('male'), 12), ValueError) and not sporco() and not os.path.exists(D('male.mov')))
    es = []; q = [threading.Thread(target=lambda: es.append(A.esporta('mov', f[:2], D('insieme'), 12)['file'])) for _ in range(6)]; [t.start() for t in q]; [t.join() for t in q]; dice('six exports to the same name together: six files', len(set(es)) == 6 and all(os.path.getsize(p) > 1000 for p in es))
    vivi = [0, 0]; import weakref                       # quanti fotogrammi restano in memoria insieme
    def conta(l):
        def leggi():
            im = l(); vivi[0] += 1; vivi[1] = max(vivi); weakref.finalize(im, lambda: vivi.__setitem__(0, vivi[0] - 1)); return im
        return leggi
    for x in v:
        if x['ok']: A.esporta(x['id'], [(conta(l), t) for l, t in f], D('memoria ' + x['id']), 12)
    dice('at most two frames alive at once, in every format', vivi[1] <= 2, vivi[1])


# ================================================================== tempi: 24 fotogrammi full HD, e un 4K
def tempi():
    f = scena(1920, 1080, 24); mem = [l() for l, _ in f]; g = [(lambda m=m: m, 1) for m in mem]
    for x in A.formati():
        if not x['ok']: continue
        t = time.perf_counter(); c = time.process_time(); e = A.esporta(x['id'], g, D('hd ' + x['id']), 24); t = time.perf_counter() - t; c = time.process_time() - c
        dice(f"full HD, 24 frames, {x['nome']}", t / 24 < 3, f"{1000 * t / 24:.0f} ms per frame (CPU of SCN {1000 * c / 24:.0f}), {e['bytes'] / 1e6:.1f} MB")
    t = min(_t(lambda: A._rle(mem[0])) for _ in range(3)); dice('mov: one full HD frame well under a second', t < .5, f'{1000 * t:.0f} ms')
    m = A._pieno(cv2.resize(cv2.imread(FOTO[0]), (1920, 1080), interpolation=cv2.INTER_AREA)); t = min(_t(lambda: A._rle(m)) for _ in range(3)); dice('mov: a full photo, nothing transparent, full HD', t < .8, f'{1000 * t:.0f} ms')


def _t(f): t = time.perf_counter(); f(); return time.perf_counter() - t


QK = '''import sys, time
DOVE = sys.argv[1]; sys.argv = ['x', sys.argv[2]]; sys.path.insert(0, %r)
import prova_animout as P, animout as A; P.os.rmdir(P.T)
def picco():                                            # VmHWM: ru_maxrss si porterebbe dietro quello di chi ci ha lanciati
    return int([l for l in open('/proc/self/status') if l.startswith('VmHWM')][0].split()[1])
f = P.scena(3840, 2160, 12); f[0][0]()
t = time.perf_counter()
for l, _ in f[:3]: l()
b = picco(); fare = (time.perf_counter() - t) / 3
for i in ('mov', 'gif'):
    t = time.perf_counter(); e = A.esporta(i, f, DOVE + '/quattro', 24); t = (time.perf_counter() - t) / 12 - fare * (2 if i == 'gif' else 1)
    print(i, round(t * 1000), round(e['bytes'] / 1e6), round((picco() - b) / 1024), e['file'], sep='|')
'''


def quattrok():
    r = subprocess.run([sys.executable, '-c', QK % os.path.dirname(os.path.abspath(__file__)), T, os.path.dirname(FOTO[0])], capture_output=True, text=True)
    if r.returncode: return dice('4K', False, r.stderr[-300:])
    for l in r.stdout.splitlines():
        i, ms, mb, mem, p = l.split('|'); dice(f'4K, 12 frames, {i}: time and memory', int(ms) < 4000 and int(mem) < 900, f'{ms} ms per frame, {mb} MB on disk, {mem} MB of memory over the source frames')
        if i == 'mov': dice('4K mov: every pixel identical', uguali(p, scena(3840, 2160, 12), 3840, 2160) == (12, 0))


if __name__ == '__main__':
    if not FOTO: print('  NO   no photos to test with'); sys.exit(1)
    try:
        for n, f in (('mov', mov), ('gif', gif), ('png / apng / webp', altri), ('prores / mp4', tubi), ('contract', contratto), ('times', tempi)) + (() if '--senza4k' in sys.argv else (('4K', quattrok),)): prova(n, f)
    finally: shutil.rmtree(T, ignore_errors=True)
    print(f'\n{len(NO)} failed' if NO else '\nall ok'); sys.exit(1 if NO else 0)
