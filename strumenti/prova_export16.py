"""SCN - PROVA DELLE COPIE TIFF A 16 BIT E DEL BIANCO E NERO (5.32) (strumento di sviluppo, non serve per usare il programma).

Immagini finte fatte qui, nessuna foto vera. Il programma si copia in una cartella provvisoria e si prova li': l'archivio di
chi lo lancia non si tocca. Dimostra che la copia TIFF a 16 bit ha lo stesso contenuto della foto finita: la polvere tolta non
ritorna, il restauro e i ritocchi del pannello R ci sono, il taglio e il verso sono gli stessi, e dentro ci sono EXIF, XMP,
profilo colore e dpi; che un master di un'altra foto non si usa; e che la pellicola in bianco e nero resta a 16 bit.

  python strumenti/prova_export16.py        esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, json, queue
from dove import PROG as ROOT   # (5.34)
TMP = tempfile.mkdtemp(prefix='scn_export16_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np, cv2
from PIL import Image
import core, colour, engine, film, esperto, layout as LY
KO = []; DPI = 600


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def stampa(seme=1, h=1300, w=1900):
    """una stampa finta scansionata a 16 bit: sfumature larghe, grana, colori sbiaditi, e polvere bianca -> (BGR uint16, [granelli])"""
    r = np.random.default_rng(seme); s = cv2.GaussianBlur(r.random((h // 100, w // 100, 3)).astype(np.float32), (0, 0), 1.5)
    s = cv2.resize(s, (w, h), interpolation=cv2.INTER_CUBIC); s = (s - s.min()) / (s.max() - s.min()) * .5 + .22 + r.normal(0, .003, (h, w, 3))
    g = (np.clip(s, 0, 1) * 65535).astype(np.uint16); P = []
    for k in range(40):
        x, y, q = int(r.integers(60, w - 60)), int(r.integers(60, h - 60)), int(r.integers(2, 5)); cv2.circle(g, (x, y), q, (62000, 62500, 63000), -1); P.append((x, y, q))
    return g, P


def scansiona(nome, g16, polvere=True, restauro=False, bn=False):
    """la strada vera di una foto dopo il taglio: _finish_cut -> restore_now, _save, _save_extras"""
    for d in (core.DIR_PRONTE, core.DIR_ORIG, core.DIR_MASTER, core.DIR_EXPORT): os.makedirs(d, exist_ok=True)
    a = np.full(g16.shape[:2], 255, np.uint8); a[:9, :9] = 0; g8 = (g16 >> 8).astype(np.uint8)
    if bn: g8, g16 = engine.to_gray(g8), cv2.cvtColor(g16, cv2.COLOR_BGR2GRAY)
    core.QUALITY.update(polvere=polvere, restauro=restauro); g, rest = core.restore_now(nome, g8, g16, a, DPI)
    final = os.path.join(core.DIR_PRONTE, nome + '.png'); W._save(final, nome, g, a, DPI)
    core._EXTRAS.submit(core._save_extras, nome, g, g16, a, DPI).result(); core.QUALITY.update(polvere=False, restauro=False); return final


def leggi(p):
    with Image.open(p) as im:
        im.load(); ex = im.getexif(); sub = ex.get_ifd(0x8769)
        i = dict(dpi=tuple(round(float(v)) for v in im.info.get('dpi', (0, 0))), icc=im.info.get('icc_profile'), soft=ex.get(0x0131), digit=sub.get(0x9004), xmp=im.tag_v2.get(700), desc=ex.get(0x010E), data=sub.get(0x9003))
    return cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_UNCHANGED), i


def resta(t, P):
    """i granelli che si vedono ancora: il centro molto piu' chiaro di quel che c'e' attorno"""
    n = set(); q = t if t.ndim == 2 else t[..., 1]; q = q.astype(np.float32) / (257 if t.dtype == np.uint16 else 1)
    for x, y, r in P:
        d = q[y - r - 14:y + r + 15, x - r - 14:x + r + 15]; q[y, x] - np.median(d) > 25 and n.add((x, y))
    return n


def copia(nome, final, come='tiff', **k):
    dst = os.path.join(core.DIR_EXPORT, nome + '.tif'); core.export_file(final, dst, come, **k); return leggi(dst)


def confronta(cosa, nome, final, P=(), bn=False, icc=None):
    t, i = copia(nome, final); f = cv2.imdecode(np.fromfile(final, np.uint8), cv2.IMREAD_UNCHANGED)
    f = f[..., 0] if bn else f[..., :3]; c = t if t.ndim == 2 else t[..., :3]
    ok(f'{cosa}: TIFF a 16 bit' + (', un canale solo' if bn else ''), t.dtype == np.uint16 and (t.ndim == 2) == bn, f'{t.dtype} {t.shape}, {len(np.unique(c))} toni')
    m = slice(20, -20); d = np.abs((c[m, m] >> 8).astype(int) - f[m, m].astype(int))
    ok(f'{cosa}: stessi contenuti della foto finita', c.shape == f.shape and d.max() <= 5, f'differenza media {d.mean():.3f}, massima {d.max()} livelli su 255')
    if P: ok(f'{cosa}: la polvere tolta NON ritorna', resta(t, P) == resta(f, P) and len(resta(t, P)) <= 4, f'granelli: {len(resta(M16[nome], P))} nel master, {len(resta(f, P))} nella foto finita (quelli che il filtro non trova), {len(resta(t, P))} nel TIFF, gli stessi')
    ok(f'{cosa}: EXIF, XMP, profilo e dpi', i['dpi'] == (DPI, DPI) and i['soft'] == 'SCN film & photo scanner' and i['digit'] and i['xmp'] and i['icc'] == (icc or colour.icc_profile('grigio' if bn else 'srgb')),
       f"{i['dpi'][0]} dpi · {i['soft']} · scansione {i['digit']} · profilo {len(i['icc'] or b'')} byte")
    return t


M16 = {}
W = core.Worker(queue.Queue()); engine.auto_orient = lambda *a, **k: 0          # il verso non c'entra con questa prova
core._scan_time = lambda n: '2026-12-22T10:20:30'


def prova_stampe():
    print('1. stampe a 48 bit: la copia TIFF contro la foto finita')
    for n, (pol, res, bn, che) in enumerate([(True, False, False, 'polvere'), (True, True, False, 'polvere e colori'), (False, False, False, 'senza restauro'), (True, True, True, 'bianco e nero')], 1):
        nome = f'CS_{n:04d}'; g, P = stampa(n); M16[nome] = g; final = scansiona(nome, g, pol, res, bn); confronta(che, nome, final, P if pol else (), bn)
    colour.SETTINGS['space'] = 'adobe'; nome = 'CS_0005'; g, P = stampa(5); M16[nome] = g; final = scansiona(nome, g, True, True); confronta('Adobe RGB', nome, final, P, icc=colour.icc_profile('adobe')); colour.SETTINGS['space'] = 'srgb'


def prova_pannello():
    print('2. dopo il pannello R, girata, rifatta')
    nome = 'CS_0006'; g, P = stampa(6); M16[nome] = g; final = scansiona(nome, g)
    p = core.rest_params(nome); x, y, r = next(q for q in P); p.update(restauro=True, quanto=.6, reg=dict(p['reg'], contrasto=20, sat=15)); core.rest_apply(nome, p); confronta('pannello R', nome, final, P)
    p = core.rest_params(nome); p['esperto'] = dict(livelli={'m': [20, 1.2, 235, 0, 255]}, curve={'m': [[0, 0], [64, 48], [192, 210], [255, 255]]}, nitidezza=60, rumore=20); core.rest_apply(nome, p); t = confronta('livelli e curve', nome, final, P)
    ok('livelli e curve: niente scalini', len(np.unique(t[..., 1])) > 5000, f'{len(np.unique(t[..., 1]))} toni')
    core.rotate_extras_later(nome, 1); core.png_rotate_fast(final, 1); core.extras_wait(nome); r1 = copia(nome, final)[0]
    ok('girata: gira anche il TIFF, coi suoi 16 bit', r1.dtype == np.uint16 and np.abs((np.rot90(t[..., :3]).astype(int) - r1[..., :3]) >> 8).max() <= 6, r1.shape)
    im = Image.open(final); b = np.array(im); b[300:900, 300:1500, :3] = 255 - b[300:900, 300:1500, :3]; Image.fromarray(b).save(final, dpi=(DPI, DPI)); t, i = copia(nome, final)
    ok('il master non e\' piu\' questa foto: vince la foto finita', t.dtype == np.uint8 and np.array_equal(np.array(Image.open(os.path.join(core.DIR_EXPORT, nome + '.tif'))), b), t.dtype)
    nome = 'CS_0007'; g, P = stampa(7); M16[nome] = g; final = scansiona(nome, g); im = Image.open(final); b = np.array(im); cv2.circle(b, (900, 600), 30, (10, 200, 10, 255), -1); Image.fromarray(b).save(final, dpi=(DPI, DPI)); t, i = copia(nome, final)
    ok('un ritocco piccolo fatto sulla foto finita resta nel TIFF a 16 bit', t.dtype == np.uint16 and (t[600, 900] // 257).tolist()[:3] == [10, 200, 10], (t[600, 900] // 257).tolist())
    t, i = copia('CS_0001', os.path.join(core.DIR_PRONTE, 'CS_0001.png'), dpi_max=300); ok('rimpicciolito a 300 dpi: 16 bit, dpi giusti, polvere via', t.dtype == np.uint16 and i['dpi'] == (300, 300) and t.shape[:2] == (650, 950) and len(resta(t, [(x // 2, y // 2, r) for x, y, r in stampa(1)[1]])) <= 4, t.shape)
    t, i = copia('CS_0001', os.path.join(core.DIR_PRONTE, 'CS_0001.png'), bit=8); ok('chiesto a 8 bit: 8 bit, con gli stessi metadati', t.dtype == np.uint8 and i['digit'] and i['soft'] and i['xmp'] and i['icc'] and i['dpi'] == (DPI, DPI), (str(t.dtype), i['soft'], i['digit']))
    e = core._exif_bytes('x', (1937, 5, 0), 'Berlin è 1937', '2026-12-22T10:20:30', 600); film.write_tiff('e.tif', np.zeros((30, 40, 3), np.uint16), 600, icc=colour.icc_profile('srgb'), xmp=b'<x/>', exif=e); _t, i = leggi('e.tif')
    ok('EXIF: data scritta sulla foto e descrizione', i['data'] == '1937:05:01 12:00:00' and i['desc'] == 'Berlin ? 1937', (i['data'], i['desc']))


def prova_pellicola():
    print('3. pellicola in bianco e nero: 16 bit, un canale')
    h, w = 900, 1350; r = np.random.default_rng(3); s = cv2.resize(cv2.GaussianBlur(r.random((12, 18)).astype(np.float32), (0, 0), 1.3), (w, h), interpolation=cv2.INTER_CUBIC); s = (s - s.min()) / (s.max() - s.min())
    lin = .6 * 10 ** -(np.clip(s, .02, .98)); base = np.dstack([lin] * 3)
    for bits in (16, 8):
        raw = (base ** (1 / 2.2) * 255 + .5).astype(np.uint8) if bits == 8 else (base * 65535).astype(np.uint16); gm = 2.2 if bits == 8 else 1.0; src = os.path.join(TMP, f'striscia{bits}.tif'); film.write_tiff(src, raw, 1200)
        L = film.linearize(raw.astype(np.float32) / (255 if bits == 8 else 65535), gm); st = film.roll_stats([L], 'bn', None); C = np.float64([[0, 0], [w, 0], [w, h], [0, h]])
        piano = dict(kind='bn', gamma=gm, frames=[dict(box=(0, 0, w, h), M=np.float64([[1, 0, 0], [0, 1, 0]]), corners=C)], stats=st, crops=[L], base=None, format='35'); core.FILM.update(luce=0.0, contrasto=1.0, ir=False)
        vera, film.analyze = film.analyze, lambda *a, **k: dict(piano, frames=[dict(f) for f in piano['frames']]); W._show_film_preview = lambda *a, **k: None
        try: W.do_film(src)
        finally: film.analyze = vera
        n = sorted(x for x in os.listdir(core.DIR_PELLICOLA) if x.endswith('.tif'))[-1]; p = os.path.join(core.DIR_PELLICOLA, n); t = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_UNCHANGED); j = Image.open(p[:-4] + '.jpg')
        ok(f'file da {bits} bit: TIFF a 16 bit, un canale, profilo grigio, dpi', t.dtype == np.uint16 and t.ndim == 2 and colour.read_icc(p) == colour.icc_profile('grigio') and round(film.tiff_dpi(p)) == 1200 and j.mode == 'L', f'{t.dtype} {t.shape}, {len(np.unique(t))} toni, JPG {j.mode}')
        # la stessa cosa dalla passata dello scanner
        q = os.path.join(TMP, f'passata{bits}.tif'); film.write_tiff(q, raw, 1200); W.film = dict(pdpi=1200.0, arr=raw, inv=False, gamma=gm, bits=16, plan=piano); meta = dict(kind='bn', st=st, exp=0.0, con=1.0, roll=f'R009{bits % 10}', dout=core.DIR_PELLICOLA, dgr=core.DIR_PELL_GREZZE, frames=[], names={}, n=1)
        W._film_frame(dict(corners=C, area=(0, 0, w / 1200, h / 1200), idx=0), 0, dict(file=q, xres_img=1200, area=(0, 0, w / 1200, h / 1200), gamma=gm), meta, 1.0); W._bg_wait(); p = os.path.join(core.DIR_PELLICOLA, meta['roll'] + '_01.tif'); t = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_UNCHANGED)
        ok(f'passata da {bits} bit: TIFF a 16 bit, un canale', t.dtype == np.uint16 and t.ndim == 2 and len(np.unique(t)) > 100 and colour.read_icc(p) == colour.icc_profile('grigio'), f'{t.dtype}, {len(np.unique(t))} toni')
        core.export_film(p[:-4] + '.jpg', os.path.join(TMP, 'c.tif'), 'tiff', 16); c = cv2.imdecode(np.fromfile(os.path.join(TMP, 'c.tif'), np.uint8), -1); ok('copia di FOLDER del fotogramma: identica', np.array_equal(c, t))


def prova_taglio_spento():
    """(5.34) CUT off con 48 bit: i 16 bit della passata restano (prima si salvavano solo gli 8 bit)"""
    print('taglio spento a 16 bit')
    g16, _ = stampa(11, 400, 600); g8 = (g16 >> 8).astype(np.uint8); _, _, _, last, _ = core._whole_cut(g8, 'cut off: the box as drawn on the glass').result()
    engine.LAST_CUT.clear(); engine.LAST_CUT.update(last)
    ok('la strada di prima qui non trova niente (per questo c\'erano solo gli 8 bit)', engine.cut_like(g16, g8, g8) is None)
    ok('taglio spento: i 16 bit sono quelli della passata', core.sedici_intera(g16, g8, g8, last) is g16)
    ok('una copia ritoccata degli 8 bit non vale', core.sedici_intera(g16, g8, g8.copy(), last) is None)
    ok('un taglio vero non passa di qui', core.sedici_intera(g16, g8, g8, {'mode': 'forma', '_tr': None}) is None and core.sedici_intera(g16, g8, g8, dict(last, _tr=(np.eye(3), 0, 0))) is None)
    ok('misure diverse: niente', core.sedici_intera(g16[:-2], g8, g8, last) is None and core.sedici_intera(None, g8, g8, last) is None)


def prova_memoria():
    print('4. oltre 1200 dpi: la foto sta nella memoria')
    v = engine._ram_free_mb
    try:
        core.QUALITY.update(bit16=False, passate=1); engine._ram_free_mb = lambda: 16000; a = core._mem_mp(); core.QUALITY.update(bit16=True, passate=4); b = core._mem_mp(); engine._ram_free_mb = lambda: 1000; c = core._mem_mp(3); engine._ram_free_mb = lambda: 900000; d = core._mem_mp()
    finally: engine._ram_free_mb = v; core.QUALITY.update(bit16=False, passate=1)
    ok('il limite segue memoria, bit e passate, e si ferma a 500', 300 < a < 400 and b < a * .6 and 5 <= c <= 25 and d == 500, f'{a:.0f} · {b:.0f} · {c:.0f} · {d:.0f} milioni di pixel')


def prova_rete():
    print('5. rumore con la rete: la strada intera, con una rete finta al posto di SCUNet (qui non si scarica niente)')
    nome = 'CS_0008'; g, P = stampa(8); M16[nome] = g; final = scansiona(nome, g, False); ok('senza modello lo dice e non parte', esperto.rete_avvia(nome, lambda: None, core.rest_rete(nome)) == (False, 'model'))

    class Finta:
        def get_inputs(self): return [type('I', (), {'name': 'image'})]
        def run(self, _o, d): x = next(iter(d.values()))[0].transpose(1, 2, 0); return [cv2.GaussianBlur(x, (0, 0), 1.2).transpose(2, 0, 1)[None]]
    esperto.modello, esperto._sessione = lambda: 'finta', Finta; leggi_ = lambda: core._rest_load(nome)['g']
    import time
    def aspetta():
        t = time.time()
        while esperto.STATO['nome'] and time.time() - t < 60: time.sleep(.05)
    ok('parte', esperto.rete_avvia(nome, leggi_, core.rest_rete(nome))[0]); aspetta(); f = core.rest_rete(nome); q = cv2.imdecode(np.fromfile(f, np.uint8), -1); L = core._rest_load(nome)['g']
    ok('salvata a 16 bit accanto all\'originale, senza cuciture', q.dtype == np.uint16 and q.shape == L.shape and np.abs(q.astype(int) / 257 - cv2.GaussianBlur(L.astype(np.float32), (0, 0), 1.2))[60:-60, 60:-60].max() < 1.5, f'{q.dtype} {q.shape}')
    p = core.rest_params(nome); p['esperto'] = dict(ai=100); core.rest_apply(nome, p); t = confronta('AI cleaning', nome, final); r0 = np.std((g[..., 1] / 257.) - cv2.GaussianBlur(g[..., 1] / 257., (0, 0), 3)); r1 = np.std((t[..., 1] / 257.) - cv2.GaussianBlur(t[..., 1] / 257., (0, 0), 3)); ok('AI cleaning: c\'e\' davvero, anche nel TIFF', r1 < r0 * .75, f'rumore {r0:.2f} -> {r1:.2f}')
    core.rotate_extras_later(nome, 3); core.png_rotate_fast(final, 3); core.extras_wait(nome); q2 = cv2.imdecode(np.fromfile(f, np.uint8), -1); ok('girata: resta a 16 bit e gira', q2.dtype == np.uint16 and np.array_equal(q2, np.rot90(q, 3)))
    esperto.rete_avvia(nome, lambda: (time.sleep(.4), leggi_())[1], f); ok('girata mentre lavora: gira alla fine', esperto.girata(nome, 1)); esperto.rete_ferma(); aspetta()


if __name__ == '__main__':
    try:
        for f in (prova_stampe, prova_pannello, prova_pellicola, prova_taglio_spento, prova_memoria, prova_rete): f()
        log = os.path.join(TMP, 'log.txt'); t = open(log, encoding='utf-8').read() if os.path.exists(log) else ''; ok('nessun errore nel registro', 'Traceback' not in t, '' if 'Traceback' not in t else t[-1500:])
    finally:
        os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
    print('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(bool(KO))
