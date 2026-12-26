"""SCN - PROVA DELLA PULIZIA A INFRAROSSI (5.34) (strumento di sviluppo, non serve per usare il programma).

Pellicole finte con polvere, peli e graffi noti: si sa com'era la foto sotto. Dimostra che SCN sceglie da solo, dalla nitidezza dell'infrarosso, il
metodo che sbaglia meno (il motore Digital ICE di ice.py o quello punto per punto di film.py), che il motore da' lo stesso risultato comunque si
divida l'immagine, che la pellicola all'argento non viene toccata e che il telaietto di una diapositiva non e' scambiato per polvere.

  python strumenti/prova_ice.py        esce con 1 se una prova non passa"""
import sys, os
from concurrent.futures import ProcessPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT); sys.dont_write_bytecode = True
import numpy as np, cv2, film, ice
KO = []; U16 = lambda a: (np.clip(a, 0, 1) * 65535 + .5).astype(np.uint16)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def scena(seme, sfoca=.7, H=800, W=1100, argento=False):
    """-> (la foto pulita, la scansione sporca, l'infrarosso, la densita' della polvere)"""
    r = np.random.default_rng(seme); g = np.zeros((H, W, 3), np.float32); so = lambda s: cv2.GaussianBlur(r.standard_normal((H, W, 3)).astype(np.float32), (0, 0), s)
    for s, a in ((120, 1.), (40, .5), (12, .22), (3, .12)): n = so(s); g += a * n / n.std()
    for _ in range(35): p = (r.integers(0, [W, H], (1, 2)) + r.integers(-130, 130, (4, 2))).astype(np.int32); cv2.fillConvexPoly(g, cv2.convexHull(p), [float(x) for x in r.normal(0, 1.6, 3)], cv2.LINE_AA)
    g = (g - g.mean()) / g.std(); gr = so(.8); D = np.float32([.25, .55, .75]) + np.clip(.45 + .28 * g, 0, 1.6) + .035 * gr / gr.std(); X = np.zeros((H, W), np.float32)
    for _ in range(110): cv2.ellipse(X, (int(r.integers(W)), int(r.integers(H))), (int(r.integers(1, 9)), int(r.integers(1, 7))), float(r.integers(180)), 0, 360, float(r.choice([.08, .15, .25, .4, .8, 1.5])), -1)
    for _ in range(4): cv2.polylines(X, [(np.cumsum(r.normal(0, 22, (26, 2)), 0) + r.integers(0, [W, H])).astype(np.int32)], False, float(r.choice([.2, .5, 1.])), int(r.integers(1, 4)))
    for _ in range(2): cv2.line(X, (int(r.integers(W)), 0), (int(r.integers(W)), H), .18, 1)
    X = cv2.GaussianBlur(X, (0, 0), .9); t = 10 ** -(D + X[..., None]) + r.normal(0, .0008, D.shape); vede = (.9 if argento else .06) * D[..., 0]
    ir = cv2.warpAffine((10 ** -(cv2.GaussianBlur(X, (0, 0), sfoca) + vede + .05)).astype(np.float32), np.float32([[1, 0, .8], [0, 1, -.6]]), (W, H), borderMode=cv2.BORDER_REPLICATE)
    return (10 ** -D).astype(np.float32), np.clip(t, 1e-5, 1).astype(np.float32), np.clip(ir + r.normal(0, .0015, ir.shape), 1e-5, 1).astype(np.float32), X


def errore(x, v, X): return float(np.abs(np.log10(np.clip(x, 1e-5, 1)) - np.log10(v))[X > .02].mean())


def confronto(a):
    seme, sfoca = a; cv2.setNumThreads(1); v, t, ir, X = scena(seme, sfoca); e = [errore(t, v, X)]
    for soglia in (0.0, 9.0, film.IR_NITIDO):              # mai il motore ICE, sempre, come decide SCN
        film.IR_NITIDO = soglia; i = {}; e.append(errore(film.ir_clean(U16(t), U16(ir), 65535., 65535., 2400, info=i).astype(np.float32) / 65535, v, X))
    return sfoca, e, i.get('motore', 'punto per punto')


if __name__ == '__main__':
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as ex: R = list(ex.map(confronto, [(s, q) for q in (.7, 1.8) for s in (1, 2, 3)]))
    for q, nome in ((.7, 'infrarosso nitido'), (1.8, 'infrarosso sfocato')):
        x = [r for r in R if r[0] == q]; s, p, d, scelto = np.mean([r[1] for r in x], 0); print(f'{nome}: errore sulla polvere, in densita\' - sporca {s:.4f}, punto per punto {p:.4f}, Digital ICE {d:.4f}, scelto da SCN {scelto:.4f} ({x[0][2]})')
        ok(nome + ': SCN sceglie il migliore', scelto <= min(p, d) + .0005 and scelto < s * .5)
    v, t, ir, X = scena(9, 1.8); a, _ = ice.pulisci(t, ir, 2400); vecchio, ice.LATO = ice.LATO, 300; b, _ = ice.pulisci(t, ir, 2400); ice.LATO = vecchio
    ok('lo stesso risultato comunque si divida l\'immagine', float((np.abs(a - b).max(2) > 1e-6).mean()) < 1e-5); ok('la polvere toglie luce: si puo\' solo ridarne', bool((a >= t - 1e-4).all()))
    v, t, ir, X = scena(4, argento=True); i = {}; o = film.ir_clean(U16(t), U16(ir), 65535., 65535., 2400, info=i); ok('pellicola all\'argento: non si tocca, e si sa', i.get('ir_no') is True and np.array_equal(o, U16(t)), i)
    for buio in (np.zeros_like(ir), np.full_like(ir, .8)):
        try: ice.pulisci(t, buio, 2400); e = ''
        except ValueError as x: e = str(x)
        ok('infrarosso senza immagine: lo dice', bool(e), e)
    v, t, ir, X = scena(5); H, W = ir.shape; v2, t2, i2 = (np.full((H + 160, W + 200) + a.shape[2:], .004, np.float32) for a in (v, t, ir))
    for q, a in ((v2, v), (t2, t), (i2, ir)): q[70:70 + H, 110:110 + W] = a
    x = film.ir_clean(U16(t2), U16(i2), 65535., 65535., 2400).astype(np.float32) / 65535; X = X.copy(); X[:8] = X[-8:] = X[:, :8] = X[:, -8:] = 0             # il filo contro il telaietto si taglia comunque
    e0 = errore(film.ir_clean(U16(t), U16(ir), 65535., 65535., 2400).astype(np.float32) / 65535, v, X); e1 = errore(x[70:70 + H, 110:110 + W], v, X)
    fuori = np.ones(i2.shape, bool); fuori[70:70 + H, 110:110 + W] = False; ok('col telaietto attorno pulisce come senza', e1 < e0 * 1.15 and np.array_equal(U16(x)[fuori], U16(t2)[fuori]), f'{e0:.4f} / {e1:.4f}')
    print('\nTUTTO BENE' if not KO else f'\n{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(1 if KO else 0)
