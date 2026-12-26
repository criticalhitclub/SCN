"""SCN - PROVA DI "APRI IN PHOTOSHOP", DEL PSD A LIVELLI E DEL RITORNO (5.34) (strumento di sviluppo, non serve per usare il programma).

Foto finte in una cartella provvisoria, un finto Photoshop. Il PSD si rilegge con un lettore scritto qui apposta, che non usa niente di psd.py, e che
sovrappone i livelli come fa Photoshop: devono dare la foto finita di SCN; spento un livello, quel passaggio sparisce. Poi il ritorno: quello che si
salva aggiorna la foto, la copia a 16 bit e l'anteprima, i dati restano, e si puo' tornare alla scansione.

  python strumenti/prova_photoshop.py [livelli | ritorno]        senza niente: tutte e due insieme. Esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, json, queue, struct, zlib, time, subprocess, threading
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PARTI = sys.argv[1:]
if not PARTI:
    pp = [subprocess.Popen([sys.executable, os.path.abspath(__file__), k], stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for k in ('livelli', 'ritorno')]; male = 0
    for p in pp: print(p.communicate()[0].decode('utf-8', 'replace'), end=''); male |= p.returncode
    print('TUTTO BENE' if not male else 'QUALCOSA NON PASSA'); sys.exit(1 if male else 0)
TMP = tempfile.mkdtemp(prefix='scn_psd_')
for f in glob.glob(os.path.join(ROOT, '*.py')) + [os.path.join(ROOT, 'ui.html')]: shutil.copy(f, TMP)
shutil.copytree(os.path.join(ROOT, 'rullini'), os.path.join(TMP, 'rullini')) if os.path.isdir(os.path.join(ROOT, 'rullini')) else None
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np, cv2
from PIL import Image
import core, colour, engine, film, esperto, psd, apri_con, cestino, ritocco, layout as LY
KO = []; DPI = 600; W = core.Worker(queue.Queue())


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def stampa(seme=1, h=900, w=1300, polvere=30):
    r = np.random.default_rng(seme); s = cv2.GaussianBlur(r.random((h // 100, w // 100, 3)).astype(np.float32), (0, 0), 1.2)
    s = cv2.resize(s, (w, h), interpolation=cv2.INTER_CUBIC); s = (s - s.min()) / (s.max() - s.min()) * .5 + .22 + r.normal(0, .003, (h, w, 3)); g = (np.clip(s, 0, 1) * 65535).astype(np.uint16)
    for k in range(polvere): cv2.circle(g, (int(r.integers(60, w - 60)), int(r.integers(60, h - 60))), int(r.integers(2, 5)), (62000, 62500, 63000), -1)
    return g


def scansiona(nome, g16, polvere=False, restauro=False, bn=False, forma=False):
    for d in (core.DIR_PRONTE, core.DIR_ORIG, core.DIR_MASTER): os.makedirs(d, exist_ok=True)
    h, w = g16.shape[:2]; a = np.full((h, w), 255, np.uint8)
    if forma: a[:] = 0; cv2.ellipse(a, (w // 2, h // 2), (w // 2 - 20, h // 2 - 20), 0, 0, 360, 255, -1, cv2.LINE_AA)
    g8 = (g16 >> 8).astype(np.uint8)
    if bn: g8, g16 = engine.to_gray(g8), cv2.cvtColor(g16, cv2.COLOR_BGR2GRAY)
    core.QUALITY.update(polvere=polvere, restauro=restauro); g, rest = core.restore_now(nome, g8, g16, a, DPI); final = os.path.join(core.DIR_PRONTE, nome + '.png'); W._save(final, nome, g, a, DPI)
    core._EXTRAS.submit(core._save_extras, nome, g, g16, a, DPI).result(); core.QUALITY.update(polvere=False, restauro=False); return final


def png(p):
    with Image.open(p) as im: im.load(); return np.asarray(im.convert('RGBA')).astype(np.int32), im.mode, dict(getattr(im, 'text', None) or {}), im.info


# ---------------------------------------------------------------- un lettore di PSD per conto suo
def apri(f):
    b = open(f, 'rb').read(); u = lambda k, i: struct.unpack_from('>' + k, b, i); v, nc, H, Wd, bit, modo = struct.unpack('>H6xHIIHH', b[4:26]); assert b[:4] == b'8BPS' and v == 1 and bit == 16
    i = 26; i += 4 + u('I', i)[0]; fr = i + 4 + u('I', i)[0]; i += 4; ris = {}
    while i < fr: s, k, n = b[i:i + 4], u('H', i + 4)[0], u('I', i + 8)[0]; assert s == b'8BIM' and b[i + 6:i + 8] == b'\0\0'; ris[k] = b[i + 12:i + 12 + n]; i += 12 + n + n % 2
    fl = i + 4 + u('I', i)[0]; i += 4; assert u('II', i) == (0, 0) and b[i + 8:i + 16] == b'8BIMLr16'; i += 16; n = u('I', i)[0]; i += 4; assert i + n == fl; cnt = u('h', i)[0]; i += 2; L = []
    for _ in range(abs(cnt)):
        t, l, bo, r, k = u('4iH', i); i += 18; can = [u('hI', i + 6 * j) for j in range(k)]; i += 6 * k; assert b[i:i + 4] == b'8BIM'; fus = b[i + 4:i + 8]; op, rit, fl_, _z = b[i + 8:i + 12]; i += 12; fe = i + 4 + u('I', i)[0]; i += 4; assert u('II', i) == (0, 0); i += 8
        i += (b[i] + 1 + 3) // 4 * 4; x = {}
        while i < fe: assert b[i:i + 4] == b'8BIM'; m = u('I', i + 8)[0]; assert m % 4 == 0; x[b[i + 4:i + 8]] = b[i + 12:i + 12 + m]; i += 12 + m
        assert i == fe; L.append(dict(box=(t, l, bo, r), can=can, fus=fus, rit=rit, x=x, nome=x[b'luni'][4:].decode('utf-16-be').rstrip('\0'), on=True))
    for q in L:
        t, l, bo, r = q['box']; q['px'] = {}
        for k, m in q['can']:
            if m > 2: assert u('H', i)[0] == 3; d = np.frombuffer(zlib.decompress(b[i + 2:i + m]), '>u2').reshape(bo - t, r - l); q['px'][k] = np.cumsum(d, 1, dtype=np.uint16)
            i += m
    assert 0 <= fl - i < 4; i = fl; assert u('H', i)[0] == 0; c = np.frombuffer(b, '>u2', offset=i + 2).reshape(nc, H, Wd); return dict(H=H, W=Wd, modo=modo, L=L, unito=c, ris=ris, alfa=cnt < 0)


def reg(q, z):
    """livelli e curve come li calcola Photoshop, su valori 0-255"""
    if b'levl' in q['x']:
        r = [struct.unpack_from('>5h', q['x'][b'levl'], 2 + 10 * k) for k in range(4)]; f = lambda v, x: np.clip((x - v[0]) / (v[1] - v[0]), 0, 1) ** (100 / v[4]) * (v[3] - v[2]) + v[2]
        return np.stack([f(r[0], f(r[k + 1], z[..., k])) for k in range(3)], -1)
    b = q['x'][b'curv']; _, _, m = struct.unpack_from('>BHI', b); i = 7; P = {}
    for k in range(4):
        if m >> k & 1: n = struct.unpack_from('>H', b, i)[0]; P[k] = [struct.unpack_from('>2H', b, i + 2 + 4 * j)[::-1] for j in range(n)]; i += 2 + 4 * n
    assert b[i:i + 4] == b'Crv '; t = np.arange(0, 255.01, .05); f = lambda k, x: x if k not in P else np.interp(x, t, psd.spline(P[k], t)); return np.stack([f(0, f(k + 1, z[..., k])) for k in range(3)], -1)


def componi(D):
    """dal basso in alto -> (RGB o grigio 0-65535, alpha)"""
    n = 3 if D['modo'] == 3 else 1; b = D['L'][0]; z = np.stack([b['px'][k] for k in range(n)], -1).astype(np.float64); al = b['px'].get(-1, np.full(z.shape[:2], 65535))
    for q in D['L'][1:]:
        assert bool(q['rit']) == D['alfa']
        if not q['on']: continue
        if not q['px']: z = np.clip(reg(q, z / 257) * 257, 0, 65535); continue
        t, l, bo, r = q['box']; s = np.stack([q['px'][k] for k in range(n)], -1).astype(np.float64); w = q['px'][-1][..., None] / 65535; d = z[t:bo, l:r]
        o = s if q['fus'] == b'norm' else np.clip(d + 2 * (s - 32768), 0, 65535); assert q['fus'] in (b'norm', b'lLit'); z[t:bo, l:r] = d * (1 - w) + o * w
    return z, al


def quadra(cosa, nome, attesi, tol=1.0, nativi=True, senza=(), **k):
    f = os.path.join(TMP, 'x.psd'); t0 = time.time(); apri_con.fai_psd(nome, f, nativi); s = time.time() - t0; D = apri(f); nn = [q['nome'] for q in D['L']]; ok(f'{cosa}: i livelli giusti', nn == ['Original'] + ['SCN · ' + x for x in attesi], nn)
    z, al = componi(D); fin = apri_con.finita(nome); film_ = fin.endswith('.jpg'); v = cv2.imdecode(np.fromfile(fin[:-4] + '.tif', np.uint8), -1) if film_ else None
    v = (v if v.ndim == 3 else v[..., None])[..., ::-1].astype(np.float64) if film_ else png(fin)[0][..., :z.shape[2]] * 257.0; m = al > 250 * 257
    e = np.abs(z - v)[m] / 257; ok(f'{cosa}: sovrapposti danno la foto finita', np.percentile(e, 99) < tol + .51 and e.mean() < .5 * tol + .3, f'media {e.mean():.2f}, 99% {np.percentile(e, 99):.2f} livelli su 255 · {s:.1f} s · {os.path.getsize(f) / 1e6:.0f} MB')
    u = D['unito'][:z.shape[2]].transpose(1, 2, 0); e = np.abs(u - v)[m] / 257; ok(f'{cosa}: anche l\'immagine unita', np.percentile(e, 99) < 1.1, round(float(np.percentile(e, 99)), 2)); l = psd.leggi(f); q = l['img'] if l['img'].ndim == 3 else l['img'][..., None]
    ok(f'{cosa}: SCN la rilegge uguale', np.abs(q[..., ::-1].astype(int) - u)[al == 65535].max() <= 2 and l['icc'] and l['icc'] == colour.icc_profile('grigio' if D['modo'] == 1 else 'srgb') and abs(l['dpi'] - DPI) < 1 and (l['a'] is None) == (not D['alfa']), l['dpi']); return D, z, v


if 'livelli' in PARTI:
    print('IL PSD A LIVELLI')
    scansiona('CS_0001', stampa(1), True, True); D, z, v = quadra('restauro alla scansione', 'CS_0001', ['dust and scratches', 'restore'])
    L = core._rest_load('CS_0001'); base = np.stack([D['L'][0]['px'][k] for k in range(3)], -1); m16 = core._master16('CS_0001', L); ok('sotto c\'e\' il master dello scanner, a 16 bit', (base == m16[..., ::-1]).all(), f'{len(np.unique(base))} toni')
    q = D['L'][1]; p = (q['px'][-1] > 0).mean(); ok('la polvere e\' solo i punti rifatti', 0 < p < .1, f'{100 * p:.2f}% dei punti'); D['L'][1]['on'] = D['L'][2]['on'] = False; ok('spenti tutti: la scansione com\'era', (componi(D)[0] == base).all())
    f = scansiona('CS_0002', stampa(2)); e = esperto.base(); e.update(rumore=40, nitidezza=80, occhi=[[400, 300, 12]]); e['livelli'].update(m=[12, 1.2, 240, 0, 255], r=[5, .9, 250, 0, 250]); e['curve'].update(m=[[0, 0], [70, 50], [180, 205], [255, 255]], b=[[0, 10], [128, 120], [255, 245]])
    r = core.rest_apply('CS_0002', dict(polvere=True, reg=dict(espo=.3, temp=20, ombre=25), esperto=e)); D, z, v = quadra('tutto il pannello EDIT', 'CS_0002', ['dust and scratches', 'light and colour', 'noise', 'levels', 'curves', 'levels', 'curves', 'sharpness'], 1.6)
    v = [struct.unpack_from('>5h', q['x'][b'levl'], 2) for q in D['L'] if b'levl' in q['x']]; ok('i livelli sono regolazioni di Photoshop coi numeri di SCN', v[1] == (12, 240, 0, 255, 120), v)
    quadra('per i programmi senza regolazioni', 'CS_0002', ['dust and scratches', 'light and colour', 'noise', 'levels', 'sharpness'], nativi=False)
    scansiona('CS_0003', stampa(3), forma=True); e = esperto.base(); e['livelli']['m'] = [20, 1.0, 230, 0, 255]; core.rest_apply('CS_0003', dict(reg=dict(contrasto=30), esperto=e)); D, z, v = quadra('foto ovale, con la trasparenza', 'CS_0003', ['light and colour', 'levels'], 1.2); ok('i livelli sono agganciati alla foto', all(q['rit'] for q in D['L'][1:]) and D['alfa'])
    scansiona('CS_0004', stampa(4), True, False, bn=True); core.rest_apply('CS_0004', dict(polvere=True, reg=dict(contrasto=20), esperto=dict(esperto.base(), livelli=dict(esperto.base()['livelli'], m=[10, 1.1, 245, 0, 255])))); D, z, v = quadra('bianco e nero', 'CS_0004', ['dust and scratches', 'light and colour', 'levels']); ok('un canale solo', D['modo'] == 1 and D['unito'].shape[0] == 1)
    os.makedirs(core.DIR_PELLICOLA, exist_ok=True); t = os.path.join(core.DIR_PELLICOLA, 'R0001_01.tif'); g = stampa(5); film.write_tiff(t, np.ascontiguousarray(g[..., ::-1]), DPI, icc=colour.icc_profile('srgb')); cv2.imwrite(t[:-4] + '.jpg', (g >> 8).astype(np.uint8)); b = open(t[:-4] + '.jpg', 'rb').read(); open(t[:-4] + '.jpg', 'wb').write(colour.jpeg_with_icc(b, colour.icc_profile('srgb')))
    e = esperto.base(); e['film'] = dict(film.ritocchi({}), luce=.4, temp=10); core.rest_apply('R0001_01', dict(polvere=False, esperto=e)); quadra('un fotogramma', 'R0001_01', ['film controls'])
    scansiona('CS_0005', stampa(6)); quadra('foto mai toccata', 'CS_0005', []); m = os.path.join(core.DIR_MASTER, 'CS_0005.tif'); shutil.copy(os.path.join(core.DIR_MASTER, 'CS_0002.tif'), m); quadra('master di un\'altra foto: non si usa', 'CS_0005', [])
    im = Image.open(f := os.path.join(core.DIR_PRONTE, 'CS_0005.png')); q = np.array(im); q[200:500, 300:700, :3] = 255 - q[200:500, 300:700, :3]; Image.fromarray(q).save(f, dpi=(DPI, DPI), icc_profile=im.info['icc_profile']); os.remove(m); json.dump(dict(summary='', info={}, params=dict(reg={'espo': .1})), open(os.path.join(core.DIR_ORIG, 'CS_0005.json'), 'w')); im.save(os.path.join(core.DIR_ORIG, 'CS_0005.png'), dpi=(DPI, DPI))
    quadra('i passaggi non danno la foto finita: comanda lei', 'CS_0005', ['light and colour', 'the rest'])
    try: psd.scrivi('y.psd', np.zeros((2, 30001, 1), np.uint16), np.full((2, 30001), 255, np.uint8), [], 300); ok('oltre 30000 punti: rifiutata', False)
    except psd.Troppo: ok('oltre 30000 punti: rifiutata', True)

if 'ritorno' in PARTI:
    print('APRIRE E TORNARE'); dette = []; fatte = []; apri_con.DICE[0] = lambda t, k='ok': dette.append((k, t)); apri_con.FATTA[0] = lambda n, p: fatte.append(n); aperti = []; apri_con.lancia = lambda p, ff: aperti.append((p, list(ff))); apri_con.guarda = lambda: None
    ED = dict(nome='Adobe Photoshop', path='/x/ps', fmt='psd', nativi=True); E = apri_con.cartella()
    def gira(n=3): return [x for _ in range(n) for x in apri_con.giro()]
    def rle(z): return b''.join(bytes([len(r) - 1]) + r for r in (z[i:i + 128] for i in range(0, len(z), 128)))
    def salva_ps(f, rgb, bit=8, alfa=None, liv=2, modo=3, vero=1, comp=1, icc=b''):
        """come lo salva Photoshop: livelli che qui non si guardano, e l'immagine unita compressa RLE"""
        if alfa is not None: w = alfa[..., None] / 65535; rgb = (rgb * w + 65535 * (1 - w) + .5).astype(np.int64)      # Photoshop l'immagine unita la mette su bianco
        H, Wd = rgb.shape[:2]; cc = [rgb[..., k] for k in range(rgb.shape[2])] + ([alfa] if alfa is not None else []); T = '>u2' if bit == 16 else np.uint8; R = lambda i, d: b'8BIM' + struct.pack('>HHI', i, 0, len(d)) + d + b'\0' * (len(d) % 2)
        ris = R(1005, struct.pack('>IHHIHH', 600 << 16, 1, 2, 600 << 16, 1, 2)) + R(1057, struct.pack('>IB', 1, vero) + b'\0' * 12) + (R(1039, icc) if icc else b''); s = struct.pack('>h', -liv if alfa is not None else liv) + b'\0' * 6; lm = struct.pack('>I', len(s)) + s + b'\0\0\0\0' if bit == 8 else struct.pack('>II', 0, 0) + b'8BIMMt16\0\0\0\0' + b'8BIMLr16' + struct.pack('>I', len(s)) + s
        righe = [rle(c[y].astype(T).tobytes()) for c in cc for y in range(H)]; dati = struct.pack('>H', 1) + b''.join(struct.pack('>H', len(r)) for r in righe) + b''.join(righe) if comp else b'\0\0' + b''.join(c.astype(T).tobytes() for c in cc)
        t = f + '.tmp'; open(t, 'wb').write(b'8BPS' + struct.pack('>H6xHIIHH', 1, len(cc), H, Wd, bit, modo) + b'\0\0\0\0' + struct.pack('>I', len(ris)) + ris + struct.pack('>I', len(lm)) + lm + dati); os.replace(t, f)
    fin = scansiona('CS_0001', stampa(1), True, True, forma=True); import iptc; core.nomi_set({'CS_0001': 'Nonna al mare'}); g0, _, t0, _ = png(fin); prima = open(fin, 'rb').read(); m0 = open(os.path.join(core.DIR_MASTER, 'CS_0001.tif'), 'rb').read(); j0 = open(os.path.join(core.DIR_ORIG, 'CS_0001.json'), 'rb').read()
    apri_con.apri(['CS_0001'], ED).join(); f = os.path.join(E, 'CS_0001.psd'); ok('la foto si apre come PSD', aperti == [('/x/ps', [f])] and os.path.exists(f), dette[-1]); ok('aprirla non la cambia', gira() == [] and open(fin, 'rb').read() == prima)
    d = psd.leggi(f); z = d['img'][..., ::-1].astype(np.int64); z[100:300, 400:800] = [60000, 2000, 3000]; salva_ps(f, z, 16, d['a'].astype(np.uint16) * 257, icc=d['icc'])
    ok('salvato in Photoshop: al primo giro si aspetta che il file sia fermo', apri_con.giro() == []); ok('poi la foto si aggiorna', gira() == ['CS_0001'] and fatte == ['CS_0001'], dette[-1]); g, modo, t, info = png(fin)
    ok('la modifica c\'e\', il resto e\' uguale', (np.abs(g[200, 600, :3] - [233, 8, 12]) <= 1).all() and np.abs(g - g0)[500:][g0[500:, :, 3] == 255].max() <= 2, (g[200, 600].tolist(), int(np.abs(g - g0)[500:][g0[500:, :, 3] == 255].max()))); ok('nomi e dati dentro la foto restano, forma e profilo pure', t == t0 and info['icc_profile'] == d['icc'] and (g[..., 3] == g0[..., 3]).all() and round(info['dpi'][0]) == DPI, [set(t) ^ set(t0), len(info['icc_profile']), len(d['icc'] or b'')] + [int(np.abs(g[..., 3] - g0[..., 3]).max()), info['dpi']])
    mm = cv2.imdecode(np.fromfile(os.path.join(core.DIR_MASTER, 'CS_0001.tif'), np.uint8), -1); ok('anche la copia a 16 bit', mm.dtype == np.uint16 and abs(int(mm[200, 600, 2]) - 60000) <= 2, mm[200, 600].tolist()); L = core._rest_load('CS_0001'); ok('la base del pannello EDIT e\' la foto nuova, senza ritocchi, e il master la segue', L['rj'] == {} and core._master16('CS_0001', L) is not None)
    aperti.clear(); apri_con.apri(['CS_0001'], ED).join(); ok('riaprendola torna lo stesso PSD', aperti[0][1] == [f] and gira() == [])
    core.rest_apply('CS_0001', dict(reg=dict(espo=.5))); aperti.clear(); apri_con.apri(['CS_0001'], ED).join(); f2 = os.path.join(E, 'CS_0001 (2).psd'); ok('cambiata in SCN: un PSD nuovo, quello di prima resta', aperti[0][1] == [f2] and os.path.exists(f), [os.path.basename(x) for x in aperti[0][1]]); ok('con sotto la foto di Photoshop e sopra la modifica nuova', [q['nome'] for q in apri(f2)['L']] == ['Original', 'SCN · light and colour'])
    salva_ps(f2, z[50:700, 100:1000] >> 8, 8, None); ok('ritagliata e spianata, a 8 bit: prende la misura nuova', gira() == ['CS_0001'] and png(fin)[0].shape == (650, 900, 4) and not os.path.exists(os.path.join(core.DIR_MASTER, 'CS_0001.tif')), png(fin)[0].shape)
    buona = open(fin, 'rb').read()
    for cosa, k, pezzo in (('CMYK', dict(rgb=np.zeros((90, 90, 4), int), modo=4), 'CMYK'), ('senza l\'immagine unita', dict(rgb=z >> 8, vero=0), 'Maximize')):
        salva_ps(f2, **k); r = gira(); ok(f'{cosa}: la foto non cambia e lo dice', r == [] and open(fin, 'rb').read() == buona and dette[-1][0] == 'err' and pezzo in dette[-1][1] and gira() == [], dette[-1][1])
    open(f2, 'wb').write(open(f, 'rb').read()[:9000]); r = gira(12); ok('file a meta\': riprova, poi lo dice una volta', r == [] and open(fin, 'rb').read() == buona and dette[-1][0] == 'err', dette[-1][1])
    salva_ps(os.path.join(E, 'CS_0001 copy.psd'), np.full((900, 1300, 3), 77), 8); ok('anche un "salva con nome" nella stessa cartella', gira() == ['CS_0001'] and png(fin)[0][5, 5, 0] == 77)
    ok('torna alla scansione: tutto com\'era, byte per byte', apri_con.modificata('CS_0001') and apri_con.torna('CS_0001') == fin and open(fin, 'rb').read() == prima and open(os.path.join(core.DIR_MASTER, 'CS_0001.tif'), 'rb').read() == m0 and open(os.path.join(core.DIR_ORIG, 'CS_0001.json'), 'rb').read() == j0 and not apri_con.modificata('CS_0001') and gira() == [])
    fin3 = scansiona('CS_0003', stampa(3), bn=True); apri_con.apri(['CS_0003'], dict(ED, fmt='tiff')).join(); f3 = os.path.join(E, 'CS_0003.tif'); q = cv2.imdecode(np.fromfile(f3, np.uint8), -1); ok('come TIFF: 16 bit, un canale', q.dtype == np.uint16 and q.ndim == 2, q.shape); q[10:90, 10:90] = 65535; cv2.imwrite(f3, q); ok('salvato: resta in bianco e nero', gira() == ['CS_0003'] and png(fin3)[1] == 'LA' and png(fin3)[0][50, 50, 0] == 255)
    os.makedirs(core.DIR_PELLICOLA, exist_ok=True); t = os.path.join(core.DIR_PELLICOLA, 'R0001_01.tif'); g = stampa(5); film.write_tiff(t, np.ascontiguousarray(g[..., ::-1]), 3200, icc=colour.icc_profile('srgb')); open(t[:-4] + '.jpg', 'wb').write(colour.jpeg_with_icc(cv2.imencode('.jpg', (g >> 8).astype(np.uint8))[1].tobytes(), colour.icc_profile('srgb')))
    tb = open(t, 'rb').read(); apri_con.apri(['R0001_01'], ED).join(); fr = os.path.join(E, 'R0001_01.psd'); d = psd.leggi(fr); salva_ps(fr, 65535 - d['img'][..., ::-1].astype(np.int64), 16, icc=d['icc']); r = gira(); n = cv2.imdecode(np.fromfile(t, np.uint8), -1); ok('un fotogramma: TIFF e JPG rifatti a 16 bit', r == ['R0001_01'] and np.abs(65535 - g.astype(int) - n).max() <= 2 and film.tiff_dpi(t) == 600 and abs(int(cv2.imread(t[:-4] + '.jpg')[50, 50, 1]) - (n[50, 50, 1] >> 8)) < 6, dette[-1]); apri_con.torna('R0001_01'); ok('e torna alla scansione', open(t, 'rb').read() == tb)
    n = len(aperti); apri_con.apri(['CS_0001', 'CS_0003', 'CS_0009'], ED).join(); ok('tre insieme, una non c\'e\': le altre due si aprono, in un colpo solo', len(aperti) == n + 1 and len(aperti[-1][1]) == 2 and 'CS_0009' in dette[-1][1] and dette[-1][0] == 'warn', dette[-1][1])
    ff = cestino.file_di('CS_0003'); ok('cancellando la foto vanno via anche i suoi file', any('edited' in x for x in ff) and any('before_edit' in x for x in ff)); cestino.cancella(['CS_0003']); ok('e non si importa niente', gira() == []); cestino.rimetti(); ok('ANNULLA li rimette', os.path.exists(f3) and gira() == [])
    core.rename_orig('CS_0003', 'CS_0008'); ok('cambia nome: la seguono', os.path.exists(os.path.join(E, 'CS_0008.tif')) and apri_con.modificata('CS_0008') and not os.path.exists(f3) and gira() == [])
    # ---- i programmi
    fatto = {}; vero = apri_con.dove; apri_con.dove = lambda ap='', win=(), mac=(), lin=(): next((v for k, v in fatto.items() if k in ' '.join([ap, *win])), '')
    apri_con.trovati = lambda sicuro=False: apri_con.trova(); ok('nessun programma: niente', apri_con.scelta({}) is None); fatto['gimp'] = '/g'; ok('solo GIMP: lui, senza regolazioni native', apri_con.scelta({})['nome'] == 'GIMP' and not apri_con.scelta({})['nativi']); fatto['photocraft'] = '/pc'; ok('PhotoCraft viene prima', apri_con.scelta({})['nome'] == 'PhotoCraft' and apri_con.scelta({})['fmt'] == 'psd'); fatto['Photoshop.exe'] = '/ps'; ok('Photoshop prima di tutti', apri_con.scelta({})['nome'] == 'Adobe Photoshop')
    r = apri_con.scelta({'editor': dict(path=sys.executable, nome='Mio', fmt='png')}); ok('scelto a mano: lui, col formato scelto', r['nome'] == 'Mio' and r['fmt'] == 'png' and not r['auto'] and r['proprio'] == 'tiff'); ok('disinstallato: si torna a quello che c\'e\'', apri_con.scelta({'editor': dict(path='/non/c/e', nome='X')})['nome'] == 'Adobe Photoshop')
    ok('riconosciuti dal percorso', [apri_con.conosce(p)['fmt'] for p in (r'C:\Program Files\Adobe\Adobe Photoshop 2026\Photoshop.exe', '/Applications/Affinity Photo 2.app', r'C:\Program Files\Affinity\Photo 2\Photo.exe', r'C:\x\PhotoshopElementsEditor.exe', '/usr/bin/darktable')] == ['psd', 'psd', 'psd', 'tiff', 'tiff'])
    if os.name != 'nt' and sys.platform != 'darwin':
        import importlib; importlib.reload(apri_con); s = os.path.join(TMP, 'finto.sh'); open(s, 'w').write('#!/bin/sh\nprintf "%s\\n" "$@" > "' + TMP + '/args"\nenv > "' + TMP + '/env"\n'); os.chmod(s, 0o755); os.environ['PYTHONPATH'] = '/x'; apri_con.lancia(s, ['/a b/CS 1.psd', '/c"d.psd']); time.sleep(.6)
        ok('avviato per davvero, con gli spazi nei nomi e senza il Python di SCN', open('args').read() == '/a b/CS 1.psd\n/c"d.psd\n' and 'PYTHONPATH' not in open('env').read())
if os.environ.get('SCN_TIENI') and 'livelli' in PARTI: [apri_con.fai_psd(n, os.path.join(os.environ['SCN_TIENI'], n + '.psd')) for n in ('CS_0001', 'CS_0002', 'CS_0003', 'CS_0004')]      # per guardarli con altri programmi
os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True); print('TUTTO BENE' if not KO else 'NON PASSANO: ' + '; '.join(KO)); sys.stdout.flush(); os._exit(1 if KO else 0)
