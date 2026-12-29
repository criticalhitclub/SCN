"""SCN - PROVA DELLA MODALITA' ESPERTO (5.32) (strumento di sviluppo, non serve per usare il programma).

Immagini finte fatte qui, nessuna foto vera. Il programma si copia in una cartella provvisoria e si prova li': l'archivio
di chi lo lancia non si tocca. Controlla i conti di esperto.py, i comandi della pellicola rifatti dopo la scansione
(film.ritocca) contro la conversione vera, e che ogni foto e ogni fotogramma tornino com'erano, byte per byte.

  python strumenti/prova_esperto.py        esce con 1 se una prova non passa (con un nome, per esempio pellicola, solo quella parte)"""
import sys, os, glob, shutil, tempfile, hashlib, json, re
from dove import PROG as ROOT   # (5.34)
TMP = tempfile.mkdtemp(prefix='scn_esperto_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np, cv2
from PIL import Image, PngImagePlugin
import core, colour, engine, film, esperto, layout as LY
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def md(p):
    with open(p, 'rb') as fh: return hashlib.md5(fh.read()).hexdigest()


def scena(h=600, w=900, seme=1):
    """una foto finta: sfumature, macchie morbide di colore, un po' di grana. BGR 0..1"""
    r = np.random.default_rng(seme); s = cv2.GaussianBlur(r.random((h // 20, w // 20, 3)).astype(np.float32), (0, 0), 1.2)
    s = cv2.resize(s, (w, h), interpolation=cv2.INTER_CUBIC); s = (s - s.min()) / (s.max() - s.min())
    y, x = np.mgrid[:h, :w].astype(np.float32); s = 0.75 * s + 0.25 * (x / w)[..., None]
    return np.clip(s + r.normal(0, 0.006, s.shape), 0, 1).astype(np.float32)


# ---------------------------------------------------------------- 1. i conti
def prova_conti():
    print('1. esperto.py')
    g = (scena() * 65535).astype(np.uint16); e = esperto.pulisci({}); a = np.full(g.shape[:2], 255, np.uint8)
    ok('tutto a zero: 16 bit identici', np.array_equal(esperto.fase2(esperto.fase1(g, a, e, 600), e), g))
    g8 = (g >> 8).astype(np.uint8); ok('tutto a zero: 8 bit identici', np.array_equal(esperto.a8(esperto.fase2(esperto.fase1(g8, a, e, 600), e)), g8))
    ok('neutro', esperto.neutro(e) and esperto.neutro(esperto.pulisci({'livelli': 'x', 'curve': [1], 'occhi': 3, 'rumore': 'nan'})))
    x = np.arange(65536, dtype=np.uint16).reshape(256, 256); r = np.dstack([x] * 3)
    e = esperto.pulisci({'livelli': {'m': [20, 1, 230, 0, 255]}}); o = esperto.fase2(r, e)[..., 0].ravel()
    ok('livelli: sotto il nero 0, sopra il bianco 65535, mai indietro', o[20 * 257] == 0 and o[230 * 257] == 65535 and (np.diff(o.astype(int)) >= 0).all(), f'{o[20 * 257]} {o[230 * 257]}')
    e = esperto.pulisci({'livelli': {'m': [0, 1, 255, 30, 200]}}); o = esperto.fase2(r, e)[..., 0].ravel(); ok('livelli: uscita', o[0] == 30 * 257 and o[-1] == 200 * 257, f'{o[0] / 257:.1f} {o[-1] / 257:.1f}')
    e = esperto.pulisci({'curve': {'m': [[0, 0], [64, 42], [192, 214], [255, 255]]}}); o = esperto.fase2(r, e)[..., 0].ravel()
    ok('curva: estremi e punti', o[0] == 0 and o[-1] == 65535 and abs(o[64 * 257] / 257 - 42) < .01 and abs(o[192 * 257] / 257 - 214) < .01 and (np.diff(o.astype(int)) >= 0).all())
    ramp = np.dstack([np.tile(np.linspace(20000, 26000, 4000).astype(np.uint16), (8, 1))] * 3); e = esperto.pulisci({'livelli': {'m': [77, 1, 102, 0, 255]}})
    n16 = len(np.unique(esperto.a8(esperto.fase2(ramp, e)))); n8 = len(np.unique(esperto.a8(esperto.fase2(esperto.a16((ramp >> 8).astype(np.uint8)), e))))
    ok('livelli molto stretti a 16 bit: niente scalini', n16 >= 230, f'{n16} toni su 256 dal 16 bit, {n8} partendo da 8 bit')
    grigia = (cv2.cvtColor(scena(), cv2.COLOR_BGR2GRAY)[..., None].repeat(3, 2) * 65535).astype(np.uint16); e = esperto.pulisci({'occhi': [[300, 300, 20], [600, 200, 9]]})
    ok('occhi rossi: senza rosso non cambia niente', np.array_equal(esperto.fase1(grigia, a, e, 600), grigia))
    v = np.full((400, 400, 3), (120, 150, 190), np.uint8); cv2.circle(v, (200, 200), 30, (90, 70, 60), -1); cv2.circle(v, (200, 200), 12, (40, 30, 200), -1); cv2.circle(v, (204, 196), 2, (250, 250, 250), -1)
    q = esperto.occhio_a_mano(v, 205, 203); ok('occhi rossi: la pupilla rossa si trova', bool(q) and abs(q[0] - 200) < 2 and abs(q[1] - 200) < 2, q)
    if q:
        o = esperto.a8(esperto.fase1(v, None, esperto.pulisci({'occhi': [q]}), 600)); d = np.abs(o.astype(int) - v).max(2)
        ok('occhi rossi: la pupilla non e\' piu\' rossa, il resto resta', int(o[205, 197, 2]) - int(o[205, 197, 1]) < 12 and d[:160].max() == 0 and d[:, :160].max() == 0, f'{v[205, 197].tolist()} -> {o[205, 197].tolist()}')
    ok('occhi rossi: sulla pelle non si trova niente', esperto.occhio_a_mano(np.full((300, 300, 3), (120, 150, 200), np.uint8), 150, 150) is None)
    f = scena(); s = np.clip(f + np.random.default_rng(3).normal(0, .04, f.shape), 0, 1); s16 = (s * 65535).astype(np.uint16); o = esperto.fase1(s16, a, esperto.pulisci({'rumore': 80, 'rumore_col': 80}), 600)
    e0, e1 = np.abs(s - f).mean(), np.abs(o / 65535. - f).mean(); ok('rumore: ne resta meno', e1 < e0 * .75, f'errore {e0 * 255:.1f} -> {e1 * 255:.1f} su 255')


# ---------------------------------------------------------------- 2. la pellicola
def negativo(kind, seme=1):
    """la scansione lineare di un fotogramma finto, come la vede convert_frame"""
    p = np.clip(scena(seme=seme)[..., ::-1], .02, .98)
    if kind == 'bn': p = cv2.cvtColor(p, cv2.COLOR_RGB2GRAY)[..., None].repeat(3, 2)
    if kind == 'diapo': return (p ** 2.2 * .8 + .01).astype(np.float32)
    base = np.float32([.62, .36, .22]) if kind == 'colore' else np.float32([.6, .6, .6]); gam = np.float32([.95, 1.05, 1.15]) if kind == 'colore' else np.float32([1, 1, 1])
    return (base * 10 ** (-(p * gam))).astype(np.float32)


A = dict(luce=0.0, contrasto=1.0, temp=0.0, tinta=0.0, nitid=0.0)
B = dict(luce=0.4, contrasto=1.25, temp=0.35, tinta=-0.3, nitid=0.0)
C = dict(luce=-0.3, contrasto=1.1, temp=-0.2, tinta=0.2, nitid=0.8)


def converti(lin, st, kind, v, dpi, finito=True):
    med = 'diapo' if kind == 'diapo' else 'negativo'
    o = film.to16(film.convert_frame(lin, st, True, v['luce'], v['contrasto'], temp=v['temp'], tint=v['tinta']))
    if v['nitid']: o = film.sharpen16(o, v['nitid'], dpi)
    o = np.ascontiguousarray(o[..., ::-1])
    return colour.convert(o, med) if finito else o


def prova_pellicola():
    print('2. film.ritocca: i comandi cambiati dopo, contro la conversione vera (errori su 255; "tagliati" = gia\' neri o bianchi pieni)')
    for sp in ('srgb', 'adobe'):
        colour.SETTINGS['space'] = sp
        for kind in ('colore', 'bn', 'diapo'):
            lin = [negativo(kind, s) for s in (1, 2, 3)]; st = film.roll_stats(lin, kind, None); med = 'diapo' if kind == 'diapo' else 'negativo'; M = colour.pipeline(med)
            for nome, va, vb in (('A->B', A, B), ('B->A', B, A), ('A->C nitidezza', A, C), ('C->B nitidezza', C, B)):
                da, vero = converti(lin[0], st, kind, va, 2400), converti(lin[0], st, kind, vb, 2400)
                reg = dict(va, tipo=kind, dpi=2400, spazio=sp, M=None if M is None else np.asarray(M).tolist())
                r = film.ritocca(da, reg, vb, 2400); d = np.abs(r.astype(int) - vero.astype(int)) / 257.0
                pr = converti(lin[0], st, kind, va, 2400, False); buoni = ((pr > 300) & (pr < 65235)).all(2)      # neri e bianchi pieni si contano prima dello spazio colore: e' li' che il dettaglio si perde
                tg = 100 * (1 - buoni.mean()); m, p, x = d[buoni].mean(), np.percentile(d[buoni], 99.9), d[buoni].max()
                ok(f'{sp:5} {kind:6} {nome}', m < 0.6 and p < 6, f'medio {m:.3f}  99.9% {p:.2f}  massimo {x:.2f}  tagliati {tg:.1f}% (li\' medio {d[~buoni].mean() if tg else 0:.1f})')
                if nome == 'A->B': ok(f'{sp:5} {kind:6} A->A identico', film.ritocca(da, reg, dict(va), 2400) is da)
    colour.SETTINGS['space'] = 'srgb'


# ---------------------------------------------------------------- 3. applica e torna indietro
def icc_dpi(p):
    with Image.open(p) as im: return im.info.get('icc_profile'), tuple(round(float(v)) for v in im.info.get('dpi', (0, 0)))


def fotogramma(name, kind='colore', v=A, seme=1):
    for d in (core.DIR_PELLICOLA, core.DIR_ORIG): os.makedirs(d, exist_ok=True)
    lin = [negativo(kind, s) for s in (seme, 2, 3)]; o = converti(lin[0], film.roll_stats(lin, kind, None), kind, v, 2400)
    tif, jpg = (os.path.join(core.DIR_PELLICOLA, name + x) for x in ('.tif', '.jpg'))
    core.film_reg_save(name, kind, v, 2400); film.write_tiff(tif, np.ascontiguousarray(o[..., ::-1]), 2400, icc=colour.current_icc())
    core._write_safe(jpg, colour.finish(colour.jpeg_set_dpi(cv2.imencode('.jpg', (o >> 8).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 95])[1], 2400), '.jpg'))
    return tif, jpg


def zero(name):
    """RESET ALL del pannello: come rpInit / xpNuovo in ui.html"""
    p = {'polvere': False, 'restauro': False, 'forza': 1, 'quanto': 1, 'tieni': [], 'aggiungi': [], 'reg': {k: 0 for k in ('espo', 'contrasto', 'alte', 'ombre', 'bianchi', 'neri', 'temp', 'tinta', 'sat', 'vivid')}, 'esperto': esperto.base()}
    if core.FILM_NOME.fullmatch(name): p['esperto']['film'] = film.ritocchi(core.film_reg(name))
    return p


ESP = dict(livelli={'m': [12, 1.1, 240, 0, 255]}, curve={'m': [[0, 0], [118, 148], [255, 255]]}, rumore=30, nitidezza=60)


def prova_film_file():
    print('3. fotogramma della pellicola: applica, gira, torna')
    n = 'R0001_01'; colour.SETTINGS['space'] = 'adobe'; tif, jpg = fotogramma(n); T0, J0 = md(tif), md(jpg); I0 = colour.read_icc(tif), colour.read_icc(jpg), film.tiff_dpi(tif), icc_dpi(jpg)
    colour.SETTINGS['space'] = 'srgb'                                     # l'impostazione cambiata dopo non deve contare
    t = core.rest_try(n, {'esperto': {}}, 800, {'dett': {'x': .5, 'y': .5, 'w': 320, 'h': 190}}); ok('anteprima: comandi della scansione noti', t['reg']['noto'] and t['params']['esperto']['film'] == film.ritocchi(A) and t['dett'][:10] == 'data:image')
    ok('applicare senza cambi non scrive niente', core.rest_apply(n, zero(n))['summary'] == '' and (md(tif), md(jpg)) == (T0, J0) and not os.path.exists(core.rest_files(n)[0]))
    p = zero(n); p['esperto'].update(ESP, film=dict(film.ritocchi(A), luce=.4, contrasto=1.2)); r = core.rest_apply(n, p); o = os.path.join(core.DIR_ORIG, n)
    ok('applicato: file nuovi, originali tenuti identici', r['summary'].startswith('edited by hand') and md(tif) != T0 and md(jpg) != J0 and (md(o + '.tif'), md(o + '.jpg')) == (T0, J0), r['summary'])
    ok('profilo colore e dpi come prima (TIFF e JPG)', (colour.read_icc(tif), colour.read_icc(jpg), film.tiff_dpi(tif), icc_dpi(jpg)) == I0 and I0[0] == colour.icc_profile('adobe'), f'{film.tiff_dpi(tif)} dpi')
    im = cv2.imdecode(np.fromfile(tif, np.uint8), -1); ok('TIFF ancora a 16 bit', im.dtype == np.uint16 and len(np.unique(im)) > 5000, f'{len(np.unique(im))} toni')
    M1 = md(tif); core.rest_apply(n, core.rest_params(n)); ok('applicato due volte: non si somma', md(tif) == M1)
    p = core.rest_params(n); p['esperto']['occhi'] = [[100, 50, 9]]; core.rest_apply(n, p); prima = cv2.imdecode(np.fromfile(tif, np.uint8), -1)
    for k in (1, 3): core.film_extras(n, k); core.film_rotate(tif, jpg, k); k == 1 and core._json_safe('g.json', json.load(open(o + '.json')))
    g = json.load(open('g.json')); W = im.shape[1]
    ok('girato: girano anche originale e occhi', g['params']['esperto']['occhi'] == [[50, W - 1 - 100, 9]] and g['size'] == [im.shape[0], W], g['params']['esperto']['occhi'])
    ok('girato e rigirato: stessi pixel', np.array_equal(cv2.imdecode(np.fromfile(tif, np.uint8), -1), prima))
    core.rest_apply(n, core.rest_params(n)); ok('girato: si puo\' riapplicare', np.array_equal(cv2.imdecode(np.fromfile(tif, np.uint8), -1), prima))
    r = core.rest_apply(n, zero(n)); ok('torna com\'era dopo le rotazioni: TIFF byte per byte', r['summary'] == '' and md(tif) == T0 and (colour.read_icc(tif), colour.read_icc(jpg), film.tiff_dpi(tif), icc_dpi(jpg)) == I0)
    ok('torna com\'era: niente file lasciati in originali', sorted(x for x in os.listdir(core.DIR_ORIG) if x.startswith(n)) == [n + '.pellicola.json'], os.listdir(core.DIR_ORIG))
    tif, jpg = fotogramma('R0001_02', 'bn'); T0, J0 = md(tif), md(jpg); p = zero('R0001_02'); p['esperto'].update(ESP); core.rest_apply('R0001_02', p); c = md(tif) != T0; core.rest_apply('R0001_02', zero('R0001_02'))
    ok('senza rotazioni: TIFF e JPG byte per byte', c and (md(tif), md(jpg)) == (T0, J0))
    n = 'R0001_03'; tif, jpg = fotogramma(n, 'diapo'); p = zero(n); p['esperto'].update(ESP); core.rest_apply(n, p); V = md(os.path.join(core.DIR_ORIG, n + '.tif'))
    tif, jpg = fotogramma(n, 'colore', seme=5); d = os.listdir(core.DIR_PRIMA); ok('nome riusato: i dati del fotogramma di prima vanno in DIR_PRIMA', not os.path.exists(core.rest_files(n)[0]) and any(x.endswith(n + '.tif') and md(os.path.join(core.DIR_PRIMA, x)) == V for x in d) and any(x.endswith(n + '.json') for x in d))
    os.remove(core._film_reg_f(n)); t = core.rest_try(n, {'esperto': {}}, 800, {}); ok('fotogramma di prima della 5.32: comandi non noti, da zero', not t['reg']['noto'] and t['params']['esperto']['film'] == film.ritocchi({}))
    os.remove(tif); J = md(jpg); p = zero(n); p['esperto'].update(ESP); core.rest_apply(n, p); ok('solo il JPG: dpi e profilo restano', icc_dpi(jpg)[1] == (2400, 2400) and md(jpg) != J and not os.path.exists(tif)); core.rest_apply(n, zero(n)); ok('solo il JPG: torna byte per byte', md(jpg) == J)


def stampa(name, seme=7, dpi=300, master=True):
    """una stampa finita senza restauro, con la sua grezza (un rettangolo sul coperchio bianco) e il master a 16 bit"""
    for d in (core.DIR_PRONTE, core.DIR_GREZZE, core.DIR_MASTER, core.DIR_ORIG): os.makedirs(d, exist_ok=True)
    f = scena(900, 1200, seme) * .75 + .05; g16 = (f * 65535).astype(np.uint16); g = (g16 >> 8).astype(np.uint8); a = np.full(g.shape[:2], 255, np.uint8); a[:6, :6] = 0
    raw = np.full((1200, 1500, 3), 250, np.uint8); raw[150:1050, 150:1350] = g; raw = np.clip(raw + np.random.default_rng(1).normal(0, 1.2, raw.shape), 0, 255).astype(np.uint8)
    engine.save_png(os.path.join(core.DIR_GREZZE, LY.raw_name(name)), raw, np.full(raw.shape[:2], 255, np.uint8), dpi)
    final = os.path.join(core.DIR_PRONTE, name + '.png'); engine.save_png(final, g, a, dpi, meta={'Description': 'prova'})
    if master: core._master_write(os.path.join(core.DIR_MASTER, name + '.tif'), g16, a, dpi)
    return final


def prova_stampa_file():
    print('4. stampa senza restauro: applica, gira, rifai lo scontorno, torna')
    n = 'CS_0001'; final = stampa(n); F0 = md(final); I0 = icc_dpi(final); px = lambda: np.array(Image.open(final)); P0 = px(); jo, po = os.path.join(core.DIR_ORIG, n + '.json'), os.path.join(core.DIR_ORIG, n + '.png')
    core.rest_try(n, {'esperto': ESP}, 800, {}); ok('la sola anteprima non scrive niente', md(final) == F0 and not os.path.exists(jo) and not os.path.exists(po))
    p = zero(n); p['esperto'].update(ESP); core.rest_apply(n, p)
    ok('applicato: originale tenuto identico, profilo e dpi come prima', md(po) == F0 and md(final) != F0 and icc_dpi(final) == I0 and Image.open(final).text.get('Description') == 'prova', I0[1])
    L = core._rest_load(n); q = zero(n); q['esperto'].update({'livelli': {'m': [100, 1, 125, 0, 255]}}); q = core._rest_clean(q, q); r16 = core._rest_16(n, q, L); ok('col master a 16 bit: niente scalini', r16 is not None and len(np.unique(esperto.a8(r16))) > 230, f'{len(np.unique(esperto.a8(r16)))} toni')
    core.rotate_extras_later(n, 1); core.png_rotate_fast(final, 1); core.extras_wait(n); ok('girata: l\'originale segue', np.array_equal(np.array(Image.open(po)), np.rot90(P0)))
    core.rest_apply(n, zero(n)); ok('torna com\'era (girata): stessi pixel, niente dati lasciati', np.array_equal(px(), np.rot90(P0)) and not os.path.exists(jo) and not os.path.exists(po) and icc_dpi(final) == I0)
    n = 'CS_0002'; final = stampa(n, 8); F0 = md(final); p = zero(n); p['esperto'].update(ESP); core.rest_apply(n, p); core.rest_apply(n, zero(n)); ok('senza rotazioni: PNG byte per byte', md(final) == F0)
    n = 'CS_0003'; final = stampa(n, 9); jo, po = os.path.join(core.DIR_ORIG, n + '.json'), os.path.join(core.DIR_ORIG, n + '.png'); p = zero(n); p['esperto'].update(ESP); core.rest_apply(n, p); medio = px()[..., :3].mean(); r = core.recut_apply(n)
    ok('scontorno rifatto: ritocchi esperto tolti dalla foto E dai dati, e lo dice', r.get('ok') and r['esp_via'] and 'edits made by hand removed' in r['note'] and not os.path.exists(jo) and not os.path.exists(po) and r['rest'] is None and px()[..., :3].mean() < medio - 5, r.get('note') or r.get('error'))
    n = 'CS_0004'; final = stampa(n, 10); jo = os.path.join(core.DIR_ORIG, n + '.json'); p = zero(n); p['polvere'] = True; p['esperto'].update(ESP); core.rest_apply(n, p); r = core.recut_apply(n); j = json.load(open(jo))
    ok('scontorno rifatto, con la polvere: la polvere resta, esperto no', r.get('ok') and 'polvere' in j['info'] and 'esperto' not in j['params'] and 'expert' not in j['summary'], j['summary'])

def prova_spenta():
    print('5. pannello aperto senza toccare niente: come nella 5.31')
    n = 'CS_0005'; stampa(n, 11); p = core.rest_params(n); ok('nessuna voce nuova nei parametri', 'esperto' not in p)
    t = core.rest_try(n, {'polvere': True, 'esperto': None}, 800); ok('nessuna voce nuova nell\'anteprima', set(t) == {'ok', 'img', 'params', 'hist', 'punti', 'tenuti', 'aggiunti', 'size', 'dpi', 'info', 'summary', 'secs'} and 'esperto' not in t['params'])


# ---------------------------------------------------------------- 6. il bianco neutro (5.34); il freno, sulle scansioni vere: prova_neutro.py
def croma(rgb, bgr=False): return float(np.hypot(*cv2.cvtColor(np.float32(rgb).reshape(1, 1, 3), cv2.COLOR_BGR2LAB if bgr else cv2.COLOR_RGB2LAB)[0, 0, 1:]))


def al_punto(n, p, x, y):
    """il colore che il punto ha nel file intero reso con p (non nell'anteprima) -> croma"""
    r = core.rest_render(n, p)[0]; H, W = r.shape[:2]; X, Y = int(x * W), int(y * H); r = r[Y - 6:Y + 7, X - 6:X + 7].astype(np.float32) / (65535 if r.dtype == np.uint16 else 255); return croma(r.mean((0, 1)), True)


def prova_bianco():
    print('6. il bianco neutro in EDIT'); G = (.5, .5); os.makedirs(core.DIR_PRONTE, exist_ok=True); vuole = lambda n, p, x, y: core.rest_try(n, json.loads(json.dumps(p)), 1000, {'azione': 'bianco_neutro', 'x': x, 'y': y})
    def salva(n, da=(0, 0), grigi=()):
        lab = cv2.cvtColor(scena(900, 1200, 4) * .6 + .15, cv2.COLOR_BGR2LAB); lab[390:510, 540:660] = (62, 0, 0); lab[..., 1:] += np.float32(da); g = (np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2BGR), 0, 1) * 255 + .5).astype(np.uint8); a = np.full(g.shape[:2], 255, np.uint8); a[:200, :200] = 0
        for (y, x), v in grigi: g[y:y + 80, x:x + 80] = v
        engine.save_png(os.path.join(core.DIR_PRONTE, n + '.png'), g, a, 300)
    for k, (cosa, da, livelli) in enumerate((('gialla', (3, 12), False), ('verde', (-10, 4), False), ('blu', (2, -13), False), ('fortissima: cursori a fondo corsa, il resto ai livelli', (-6, 40), True))):
        n = f'CS_{61 + k:04d}'; salva(n, da); r = vuole(n, zero(n), *G); m, q = r['msg'], r['params']; c = al_punto(n, q, *G)
        ok(f'stampa con dominante {cosa}: il punto e\' neutro nel file', m[0] == 'neutro' and m[1] > 9 and c < .9 and (q['esperto']['livelli'] != esperto.base()['livelli']) == livelli and all(abs(q['reg'][z]) <= 99 and abs(q['reg'][z] * 10 - round(q['reg'][z] * 10)) < 1e-6 for z in ('temp', 'tinta')), f'{m} nel file {c:.2f} · temp {q["reg"]["temp"]} tint {q["reg"]["tinta"]}')
        h = vuole(n, q, *G); ok('... e un secondo clic non sposta niente', h['params'] == q, h['msg'])
    salva('CS_0065', (3, 12)); p = zero('CS_0065'); p['reg'].update(espo=.4, contrasto=20, sat=30); p['esperto'].update(curve={**esperto.base()['curve'], 'r': [[0, 0], [128, 140], [255, 255]]}, rumore=40, nitidezza=80); r = vuole('CS_0065', p, *G); c = al_punto('CS_0065', r['params'], *G)
    ok('con luce, saturazione e una curva: si misura alla fine della catena', r['msg'][0] == 'neutro' and c < .9 and {k: v for k, v in r['params']['reg'].items() if k not in ('temp', 'tinta')} == {k: v for k, v in p['reg'].items() if k not in ('temp', 'tinta')} and r['params']['esperto']['nitidezza'] == 80, f'{r["msg"]} nel file {c:.2f}')
    n = 'CS_0066'; salva(n, (3, 12), (((600, 200), 2), ((600, 400), 255), ((600, 600), (131, 130, 130)))); p = core.rest_try(n, zero(n), 1000)['params']
    for cosa, xy, m in (('quasi nero', (.2, .71), ('neutro_no', 'nero', 0)), ('bruciato', (.367, .71), ('neutro_no', 'bruciato', 0)), ('fuori dalla foto (trasparente)', (.05, .05), ('neutro_no', 'fuori', 0))): r = vuole(n, p, *xy); ok(f'{cosa}: rifiuto, niente cambia', r['msg'] == m and r['params'] == p, r['msg'])
    r = vuole(n, p, .533, .71); ok('gia\' neutro: niente cambia', r['msg'][0] == 'neutro' and r['msg'][1] <= .6 and r['params'] == p, r['msg'])
    for x, y in ((None, None), ('a', 'b'), (float('nan'), .5), (float('inf'), .5), ([1], {}), (10 ** 400, 0)): r = core.rest_try(n, p, 1000, {'azione': 'bianco_neutro', 'x': x, 'y': y}); ok(f'coordinate assurde {str(x)[:8]!r}: rifiuto, niente cambia', r['msg'] == ('neutro_no', 'fuori', 0) and r['params'] == p)
    a, b = vuole(n, p, 9, 7), vuole(n, p, 1, 1); ok('fuori scala: si ferma al bordo', a['msg'] == b['msg'] and a['params'] == b['params'], a['msg']); g = cv2.imread(os.path.join(core.DIR_PRONTE, n + '.png'), 0); cv2.imwrite(os.path.join(core.DIR_PRONTE, 'CS_0067.png'), g); r = vuole('CS_0067', zero('CS_0067'), *G); ok('foto grigia: rifiuto', r['msg'] == ('neutro_no', 'bn', 0))
    print('   ... e sui fotogrammi della pellicola')
    for k, kind in enumerate(('colore', 'diapo', 'bn')):
        n = f'R0006_{k + 1:02d}'; fotogramma(n, kind, dict(A, temp=.3, tinta=-.4)); p = zero(n); L = core._rest_load(n); g = L['g'].astype(np.float32) / 65535; lab = None if kind == 'bn' else cv2.cvtColor(cv2.GaussianBlur(g, (0, 0), 3), cv2.COLOR_BGR2LAB)
        if kind == 'bn': r = vuole(n, p, *G); ok('bianco e nero: rifiuto, niente cambia', r['msg'] == ('neutro_no', 'bn', 0) and r['params']['esperto']['film'] == p['esperto']['film'], r['msg']); continue
        z = np.hypot(lab[..., 1] , lab[..., 2]); z[(z < 5) | (lab[..., 0] < 40) | (lab[..., 0] > 80)] = 1e3; z[:40] = z[-40:] = 1e3; z[:, :40] = z[:, -40:] = 1e3; y, x = np.unravel_index(np.argmin(z), z.shape); xy = ((x + .5) / z.shape[1], (y + .5) / z.shape[0]); r = vuole(n, p, *xy); f, m = r['params']['esperto']['film'], r['msg']; c = al_punto(n, r['params'], *xy)
        ok(f'{kind}: si muovono i cursori della pellicola, non quelli di COLOUR', m[0] == 'neutro' and m[1] > 4 and c < 1 and (f['temp'], f['tinta']) != (.3, -.4) and not r['params']['reg'].get('temp') and {k: f[k] for k in ('luce', 'contrasto', 'nitid')} == {k: p['esperto']['film'][k] for k in ('luce', 'contrasto', 'nitid')}, f'{m} nel file {c:.2f} · temp {f["temp"]} tint {f["tinta"]}'); h = vuole(n, r['params'], *xy); ok('... e un secondo clic non sposta niente', h['params'] == r['params'], h['msg'])


def prova_bianco_anteprima():
    print('7. il bianco neutro sull\'anteprima della pellicola, col server vero'); import server, threading, types, urllib.request, urllib.error
    H = server.HUB; sv = server.Servitore(('127.0.0.1', 0), server.Handler); url = f'http://127.0.0.1:{sv.server_address[1]}/api/film_neutral'; threading.Thread(target=sv.serve_forever, daemon=True).start(); prima, F0 = (H.worker, H.film_live, H.busy), dict(core.FILM)
    def manda(x, y, corpo=None, **t): return json.loads(urllib.request.urlopen(urllib.request.Request(url, corpo or json.dumps({'x': x, 'y': y}).encode(), {'Content-Type': 'application/json', **t}), timeout=60).read())
    def rullo(kind, swap=False):
        """tre fotogrammi su un porta-pellicola scuro; nel secondo tre riquadri: grigio con una dominante, pellicola quasi trasparente, pellicola quasi opaca"""
        lin = [negativo(kind, s)[:480, :720].copy() for s in (1, 2, 3)]; md = np.median(lin[1].reshape(-1, 3), 0); lin[1][200:240, 300:340] = md * np.float32([1.05, 1, .93]); st = film.roll_stats(lin, kind, None); lin[1][30:70, 30:70] = 1 if kind != 'diapo' else 1e-4; lin[1][400:440, 30:70] = 1e-3 if kind != 'diapo' else 1
        arr = np.full((560, 2400, 3), .02, np.float32); fr = []
        for k, a in enumerate(lin): x = 40 + k * 780; arr[40:520, x:x + 720] = a; fr.append({'corners': [[x, 40], [x + 720, 40], [x + 720, 520], [x, 520]]})
        arr = (np.clip(arr, 0, 1) ** (1 / 2.2) * 65535 + .5).astype(np.uint16); H.worker = types.SimpleNamespace(film={'arr': arr.byteswap() if swap else arr, 'mx': 65535.0, 'plan': {'gamma': 2.2, 'stats': st, 'kind': kind, 'frames': fr}, 'pdpi': 300}, busy=False); return lin[1], film.frame_stats(st, 1), lin[1][220, 320]
    q = lambda x, y: ((820 + x) / 2400, (40 + y) / 560)
    try:
        H.busy = False; H.film_live = True
        for kind in ('colore', 'diapo'):      # negativo a colori, diapositiva
            for au, con, luce in ((False, 1.0, 0.0), (True, 1.0, 0.0), (True, 1.4, .3), (False, .7, -.2)):
                core.FILM.update(luce=luce, contrasto=con, temp=0.0, tinta=0.0, autoimg=au); f, st, v = rullo(kind); M = film.measure_m(f, st), film.measure_auto(film._inner(f), st) if au else None
                esce = lambda t, ti: croma(np.clip(film.convert_frame(np.float32(v).reshape(1, 1, 3), st, True, luce, con, m=M[0], temp=t, tint=ti, auto=M[1])[0, 0], 0, 1)); r = manda(*q(320, 220)); T = f'{kind}, tone {"per frame" if au else "whole roll"}, contrast {con}'
                if not r.get('ok') or 'meno' in r: ok(T, False, r); continue
                best = min((esce(a / 20, b / 20), a / 20, b / 20) for a in range(-20, 21) for b in range(-20, 21)); ok(f'{T}: il meglio che i cursori possono fare', esce(r['temp'], r['tinta']) <= best[0] + .25 and esce(0, 0) > 1, f'{esce(0, 0):.2f} -> {esce(r["temp"], r["tinta"]):.2f} (provandoli tutti {best[0]:.2f}) · temp {r["temp"]} tint {r["tinta"]} {"forte" if r.get("forte") else ""}')
                rullo(kind, True); ok('... e coi byte in ordine contrario lo stesso', manda(*q(320, 220)) == r); rullo(kind); core.FILM.update(temp=r['temp'], tinta=r['tinta']); h = manda(*q(320, 220)); ok('... e un secondo clic non sposta niente', h['ok'] and (h['temp'], h['tinta']) == (r['temp'], r['tinta']), h)
            core.FILM.update(luce=0.0, contrasto=1.0, temp=0.0, tinta=0.0, autoimg=False); rullo(kind); R = [manda(*q(50, 50)), manda(*q(50, 420))]; ok(f'{kind}: troppo scuro e bruciato', sorted(x.get('perche', '') for x in R) == ['bruciato', 'nero'], R)
        f, st, v = rullo('colore'); st['off'] = np.asarray(st['off']) + [.16, 0, -.16]; r = manda(*q(320, 220)); ok('dominante oltre il fondo corsa: si ferma al limite e lo dice', r.get('ok') and abs(r['temp']) <= 1 and abs(r['tinta']) <= 1 and (r.get('forte') or 'meno' in r), r)
        rullo('colore'); ok('fuori dai fotogrammi', all(manda(*z) == {'ok': False, 'perche': 'fuori'} for z in ((.002, .5), (.5, .01), (800 / 2400, .5)))); ok('coordinate assurde o fuori scala: "fuori", mai un errore', all(manda(x, y) == {'ok': False, 'perche': 'fuori'} for x, y in ((None, None), ('a', .5), (float('nan'), .5), (float('inf'), .5), (-.2, .5), (.5, 1.2), ([.5], {}), (10 ** 400, .5))))
        ok('una richiesta vuota', manda(0, 0, b'{}') == {'ok': False, 'perche': 'fuori'}); rullo('bn'); ok('rullino in bianco e nero', manda(*q(320, 220)) == {'ok': False, 'perche': 'bn'})
        try: manda(.5, .5, Origin='http://example.com'); c = 200
        except urllib.error.HTTPError as e: c = e.code
        ok('da un altro sito: rifiutata come le altre', c == 403, c); rullo('colore'); H.busy = True; ok('durante un lavoro', manda(*q(320, 220)) == {'ok': False, 'perche': 'occupato'}); H.busy = False; H.film_live = False; ok('senza anteprima viva', manda(*q(320, 220)) == {'ok': False, 'perche': 'anteprima'}); H.film_live = True; H.worker = types.SimpleNamespace(busy=False); ok('senza anteprima', manda(*q(320, 220)) == {'ok': False, 'perche': 'anteprima'})
    finally: sv.shutdown(); sv.server_close(); H.worker, H.film_live, H.busy = prima; core.FILM.clear(); core.FILM.update(F0)


if __name__ == '__main__':
    try:
        SOLO = sys.argv[1] if len(sys.argv) > 1 else ''
        for f in (prova_conti, prova_pellicola, prova_film_file, prova_stampa_file, prova_spenta, prova_bianco, prova_bianco_anteprima):
            if SOLO in f.__name__: f()                      # senza nome: tutte
        log = os.path.join(TMP, 'log.txt'); t = open(log, encoding='utf-8').read() if os.path.exists(log) else ''
        ok('nessun errore nel registro', 'Traceback' not in t and 'Error' not in t, '' if 'Traceback' not in t else t[-1500:]); v = [l for l in t.splitlines() if TMP in l and '  archivio: ' not in l]; ok('nessun percorso nuovo nel registro', not v, v[:3] or '')      # la riga 'archivio:' c'e' da sempre
    finally:
        os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
    print('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(bool(KO))
