"""SCN - prova di CUT > WHOLE (5.34): il vetro intero raddrizzato senza tagliare niente (dritto.py, core._vetro_cut).
    python strumenti/prova_dritto.py [cartella con scansioni grezze vere, 600 dpi]
Le misure si fanno su scansioni vere: senza cartella si cercano nell'archivio di SCN (uncut) e nelle copie di lavoro di chi sviluppa.
Una grezza fa da "vetro": il foglio la riempie quasi tutta. Per averla storta di un angolo noto si gira la grezza e si ritaglia al suo
interno, cosi' ogni punto resta scansionato davvero. Se le grezze non ci sono la prova lo dice, ed esce con 1. Tolleranza: 0,15 gradi; dal
contenuto di un pezzo stretto, un quarto di millimetro da un lato all'altro (0,4 gradi su 36 mm)."""
import os, sys, glob, queue, hashlib, tempfile, shutil
from dove import PROG as ROOT, RADICE; sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix='scn_dritto_'); APP = os.path.join(TMP, 'scn')            # una copia: l'archivio vero non si tocca
shutil.copytree(ROOT, APP, ignore=shutil.ignore_patterns('.git', 'SCANS', 'SCANSIONI', '_*', 'python*', 'docs')); sys.path.insert(0, APP); os.chdir(APP)
import numpy as np, cv2
from PIL import Image
import core, dritto as D, engine
TOL = 0.15; KO = []; Image.MAX_IMAGE_PIXELS = None


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


DOVE = sys.argv[1:] or [os.path.join(RADICE, 'SCANS', 'uncut'), '/tmp/orch/m/src/SCANSIONI/grezze', '/tmp/cat/m150']      # l'ultima: le grezze intere, ridotte a 150 dpi
def grezza(n, dpi=600):
    for d in DOVE:
        for p in glob.glob(os.path.join(d, f'CS_{n}*_grezza.{"png" if dpi == 600 else "jpg"}')) + (glob.glob(os.path.join(d, f'CS_{n.replace("_retro", "_back")}*_raw.png')) if dpi == 600 else []): return cv2.imread(p)
def giri(im, a):
    """la grezza girata di a gradi in senso orario, senza niente di aggiunto: solo il rettangolo piu' grande tutto dentro la scansione"""
    h, w = im.shape[:2]; r = cv2.warpAffine(im, cv2.getRotationMatrix2D((w / 2, h / 2), -a, 1), (w, h), flags=cv2.INTER_CUBIC)
    t = abs(np.radians(a)); mx, my = int(np.ceil(h / 2 * np.sin(t))) + 3, int(np.ceil(w / 2 * np.sin(t))) + 3
    return np.ascontiguousarray(r[my:h - my, mx:w - mx])
def interno(im, f=0.17): h, w = im.shape[:2]; return np.ascontiguousarray(im[int(f * h):int((1 - f) * h), int(f * w):int((1 - f) * w)])
sha = lambda *a: hashlib.sha1(b''.join(np.ascontiguousarray(x).tobytes() for x in a)).hexdigest()[:12]


print('l\'angolo, dai bordi del foglio')
peggio = 0; visti = 0
for n in ('0316_retro', '0469', '0337', '0484', '0692', '0200_retro'):
    im = grezza(n)
    if im is None: continue
    a0 = D.misura(im, 600)
    if a0['gradi'] is None: ok(f'CS_{n}: si misura', False, a0['nota']); continue
    d = []
    for a in (-2.0, -0.7, 0.4, 1.5):
        r = D.misura(giri(im, a), 600); d.append(None if r['gradi'] is None else round(r['gradi'] - a0['gradi'] - a, 3))
    v = [abs(x) for x in d if x is not None]; peggio = max([peggio] + v); visti += len(v)
    ok(f'CS_{n} girata di -2 / -0.7 / +0.4 / +1.5 gradi: mai un angolo sbagliato', all(x <= TOL for x in v), f'di suo {a0["gradi"]:+.2f}, scarti {d}')
ok('scansioni vere trovate, e quasi tutti gli angoli misurati', visti >= 20, f'{visti} angoli, scarto massimo {peggio:.2f}')

print('l\'angolo dal contenuto, con i bordi del foglio fuori dal vetro (righe stampate, timbri, scritte a mano, un ritaglio di giornale)')
visti = 0
for n, z, dpi in (('0335_retro', None, 150), ('0346_retro', None, 150), ('0190_retro', None, 150), ('0161_retro', None, 150), ('0544', (.17, .76, .52, .93), 600)):
    im = grezza(n, dpi)
    if im is None: continue
    h, w = im.shape[:2]; x0, y0, x1, y1 = (int(v * k) for v, k in zip(z or (.14, .14, .86, .86), (w, h, w, h))); G = []; T = (-2, -1.5, -1, -.6, -.3, 0, .3, .8, 1.2, 1.6)
    largo = (x1 - x0) / dpi * 25.4; tol = max(TOL, np.degrees(0.25 / largo))
    for a in T: r = D.misura(np.ascontiguousarray(cv2.warpAffine(im, cv2.getRotationMatrix2D((w / 2, h / 2), -a, 1), (w, h), flags=cv2.INTER_CUBIC)[y0:y1, x0:x1]), dpi); G.append(None if r['gradi'] is None else (r['gradi'] - a, r['da']))
    v = [x[0] for x in G if x]; m = float(np.median(v)) if v else 0; visti += len(v)
    ok(f'CS_{n}, {largo:.0f} mm di larghezza: mai un angolo sbagliato (oltre {tol:.2f} gradi)', len(v) >= 4 and max(abs(x - m) for x in v) <= tol and sum(x[1] == 'content' for x in G if x) >= 4, f'di suo {m:+.2f}, misurato {len(v)} volte su {len(T)}, scarto massimo {max(abs(x - m) for x in v) if v else 0:.2f}')
ok('dal contenuto si misura', visti >= 25, visti)

print('il foglio passa i bordi del vetro: se ne vede uno spicchio (ritagli di grezze vere, il bordo della carta tocca tutti i lati)')
for n, m, atteso, tol in (('0337', (.055, .075), 1.9, .2), ('0316_retro', (.065, .045), -1.65, .35)):       # 0316: carta -1.4, righe stampate -1.9
    im = grezza(n)
    if im is None: continue
    h, w = im.shape[:2]; r = D.misura(np.ascontiguousarray(im[int(m[1] * h):int((1 - m[1]) * h), int(m[0] * w):int((1 - m[0]) * w)]), 600)
    ok(f'CS_{n}: l\'angolo giusto', r['gradi'] is not None and abs(r['gradi'] - atteso) <= tol, r['nota'])

print('una fotografia senza bordi in vista: niente angolo, e resta byte per byte')
for n in ('0469', '0466', '0650', '0657', '0367'):
    im = grezza(n)
    if im is None: continue
    c = interno(im); g, a, ang, lc, _ = core._vetro_cut(c, 600).result()
    ok(f'CS_{n}: non si tocca, e lo dice', lc['dritto']['gradi'] is None and g is c and ang == 0 and sha(g) == sha(interno(im)) and 'not straightened' in lc['tipo']['dettaglio'] and (a == 255).all())

print('raddrizzare non perde niente')
im = grezza('0316_retro'); a = D.misura(im, 600)['gradi']; h, w = im.shape[:2]
M, W, H = D.matrice(w, h, a); inv = np.linalg.inv(np.vstack([M, [0, 0, 1]])); q = inv @ np.array([[0, w - 1, 0, w - 1], [0, 0, h - 1, h - 1], [1, 1, 1, 1]], float)
ok('i quattro angoli della scansione stanno nella tela', q[0].min() >= 0 and q[1].min() >= 0 and q[0].max() <= W - 1 and q[1].max() <= H - 1, f'{w}x{h} -> {W}x{H}')
g, al, ang, lc, _ = core._vetro_cut(im, 600).result(); fondo = lc['dritto']['lid']
back = cv2.warpAffine(g, inv[:2], (w, h), flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE); dif = np.abs(back.astype(int) - im).mean(2)
ok('girata all\'indietro torna la scansione, bordi compresi', dif.mean() < 2 and max(dif[0].mean(), dif[-1].mean(), dif[:, 0].mean(), dif[:, -1].mean()) < 4, f'{dif.mean():.2f} su 255, prime e ultime righe {dif[0].mean():.2f} {dif[-1].mean():.2f} {dif[:, 0].mean():.2f} {dif[:, -1].mean():.2f}')
Y, X = np.mgrid[0:H, 0:W]; sx, sy = M[0, 0] * X + M[0, 1] * Y + M[0, 2], M[1, 0] * X + M[1, 1] * Y + M[1, 2]; tri = (sx < -1.01) | (sy < -1.01) | (sx > w + .01) | (sy > h + .01)
ok('nei triangoli un colore solo, quello del coperchio di questa scansione', tri.any() and len(np.unique(g[tri], axis=0)) == 1 and np.abs(g[tri][0] - fondo).max() <= 1, f'{100 * tri.mean():.1f}% della tela, BGR {g[tri][0].tolist()}')
r2 = D.misura(g, 600); ok('il risultato e\' dritto', r2['gradi'] is not None and abs(r2['gradi']) <= TOL, r2['gradi'])
ok('la copertura e\' tutta piena: niente trasparenza', al.shape == g.shape[:2] and (al == 255).all())

print('16 bit')
i16 = im.astype(np.uint16) * 257 - (im > 0) * np.uint16(3); g16 = core.vetro_16(i16, im, lc['dritto'], 600)
ok('stessa tela, 16 bit veri', g16 is not None and g16.dtype == np.uint16 and g16.shape == g.shape and len(np.unique(g16[::7, ::7] % 257)) > 50, g16 is not None and g16.shape)
ok('stessi punti degli 8 bit', np.abs(g16 / 257.0 - g).mean() < 1, round(float(np.abs(g16 / 257.0 - g).mean()), 3))
c = interno(grezza('0469')); c16 = c.astype(np.uint16) * 257; ok('senza angolo i 16 bit non si toccano', core.vetro_16(c16, c, core._vetro_cut(c, 600).result()[3]['dritto'], 600) is c16)

print('la strada vera: anteprima e scansione da un file di inbox')
def giro(taglio, im, fmt='png', bit16=None):
    core.QUALITY.update(taglio=taglio, bit16=False, passate=1, polvere=False, restauro=False); core.FILM['supporto'] = 'stampe'; core.CFG.clear(); core.CFG['backend'] = 'cartella'; core.EXPORT['formato'] = fmt
    W_ = core.Worker(queue.Queue()); os.makedirs(core.DIR_ARRIVO, exist_ok=True); p = os.path.join(core.DIR_ARRIVO, 'vetro.png'); Image.fromarray(im[..., ::-1]).save(p, dpi=(600, 600))
    W_.do_import(p); ev = []
    while not W_.ui.empty(): ev.append(W_.ui.get())
    pv = next(k for t, k in ev if t == 'preview'); B = [dict(b, idx=i, bbox=engine.rect_bbox_in(b['rect'], core.PREVIEW_DPI)) for i, b in enumerate(pv['boxes'])]
    W_.do_scan(B, 600, 'fronte', False, [f'CS_{i + 1:04d}' for i in range(len(B))], bg=pv['bg'], contrast=pv['dark'], source=p, src_dpi=600); core._EXTRAS.submit(int).result()
    ev = []
    while not W_.ui.empty(): ev.append(W_.ui.get())
    fin = [k for t, k in ev if t == 'done_one']; out = [Image.open(k['path']) for k in fin]; [o.load() for o in out]
    return pv, B, out, fin, next(k['text'] for t, k in reversed(ev) if t == 'busy' and not k['on'])
pv, B, out, fin, testo = giro('vetro', im); o = out[0]
ok('un riquadro solo, tutto il vetro', len(B) == 1 and abs(B[0]['bbox'][2] - w / 600) < .01 and abs(B[0]['bbox'][3] - h / 600) < .01, [round(x, 3) for x in B[0]['bbox']])
ok('il file: tutta la tela, dpi veri', o.size == (W, H) and round(o.info['dpi'][0]) == 600, (o.size, o.info['dpi']))
ok('gli stessi pixel di dritto.gira: un solo ricampionamento', sha(np.asarray(o.convert('RGB'))[..., ::-1]) == sha(g))
pv, B, out, fin, testo = giro('vetro', c); ok('senza angolo: la scansione com\'e\', e si dice alla fine e sulla scheda', sha(np.asarray(out[0].convert('RGB'))[..., ::-1]) == sha(c) and core.NON_DRITTO in testo and core.NON_DRITTO in fin[0]['note'], testo)
pv, B, out, fin, testo = giro('vetro', im, 'jpeg'); ok('anche con JPEG', out[0].size == (W, H)); core.EXPORT['formato'] = 'png'

print('il taglio di sempre non cambia')
pv, B, out, fin, testo = giro('on', im); f, bg, con = engine.find_prints(pv['img'], core.PREVIEW_DPI)
ok('CUT on: i riquadri sono quelli del motore', [b['rect'] for b in B] == [r for r, _ in f])
x, y, bw, bh = B[0]['bbox']; raw = np.ascontiguousarray(im[int(round(y * 600)):int(round((y + bh) * 600)), int(round(x * 600)):int(round((x + bw) * 600))]); (cx, cy), (rw, rh), ra = B[0]['rect']; k = 600 / core.PREVIEW_DPI
gg, aa, _ = engine.straighten_and_cut(raw, 600, ((cx * k - x * 600, cy * k - y * 600), (rw * k, rh * k), ra), bg, con); z = np.asarray(out[0].convert('RGBA'))
ok('CUT on: i pixel sono quelli del motore', sha(z[..., 3]) == sha(aa) and sha(z[..., :3][aa > 0]) == sha(gg[..., ::-1][aa > 0]), f'{z.shape[1]}x{z.shape[0]}')
os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
print(('TUTTO BENE' if not KO else f'{len(KO)} NON VANNO: ' + ' · '.join(KO))); sys.exit(1 if KO else 0)
