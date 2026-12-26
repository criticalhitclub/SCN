"""SCN - PROVA DEL BILANCIAMENTO DEI NEGATIVI A COLORI (5.34) (strumento di sviluppo, non serve per usare il programma).

Rullini finti: scene inventate (prati, muri, cieli, soggetti colorati) o le foto di una cartella, fotografate con luci ed esposizioni diverse su una
pellicola coi tre strati diversi, la maschera arancione e i coloranti che si sporcano a vicenda. In ogni foto c'e' anche una scala di grigi che le
misure non vedono: quanto colore resta su quei grigi e' l'errore. Si confrontano il peso del grigio medio com'e' adesso (film.MEDI_W), quello di
prima (0,6) e nessun peso.

  python strumenti/prova_bilanciamento.py [CARTELLA DI FOTO]        esce con 1 se il peso di adesso non e' il migliore dei tre"""
import sys, os, glob
from concurrent.futures import ProcessPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT); sys.dont_write_bytecode = True
import numpy as np, cv2, film
lin = lambda v: np.where(v <= .04045, v / 12.92, ((np.maximum(v, 0) + .055) / 1.055) ** 2.4)
GRIGI = np.array([.03, .06, .12, .18, .3, .5, .75])[:, None] * np.ones(3); PESI = (0.0, 0.3, 0.6)
LUCI = [(1, 1, 1)] * 6 + [(1.12, 1, .86), (.88, 1, 1.15), (1.05, 1, .95)]


def croma(x):
    M = np.array([[.4124, .3576, .1805], [.2126, .7152, .0722], [.0193, .1192, .9505]]); v = np.clip(x, 0, None) @ M.T / np.array([.9505, 1, 1.089])
    f = np.where(v > .008856, np.cbrt(v), 7.787 * v + 16 / 116); return 116 * f[:, 1] - 16, np.hypot(500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2]))


def scena(r, H=200, W=300):
    """una foto inventata: un fondo grande (neutro, erba, muro, cielo) con dentro soggetti di tutti i toni, dal nero al bianco"""
    fondo = np.float32([[.35, .35, .35], [.16, .34, .08], [.42, .16, .11], [.22, .38, .62], [.45, .36, .24], [.12, .12, .13]][r.integers(6)])
    n = sum(a * cv2.GaussianBlur(r.standard_normal((H, W)).astype(np.float32), (0, 0), s) * s for s, a in ((40, .9), (9, .5), (2, .25))); a = fondo * np.exp(n * .55)[..., None]
    for _ in range(int(r.integers(8, 26))):
        g = float(np.exp(r.uniform(np.log(.015), np.log(.9)))); c = np.clip(g * np.exp(r.normal(0, r.choice([.04, .2, .7]), 3)), .004, .95); p = (int(r.integers(W)), int(r.integers(H)))
        cv2.ellipse(a, p, (int(r.integers(6, 50)), int(r.integers(6, 40))), float(r.integers(180)), 0, 360, [float(x) for x in c], -1, cv2.LINE_AA)
    return np.clip(a, .002, 1.2)


def pellicola(r):
    g = np.array([.54, .60, .67]) * r.uniform(.93, 1.07, 3); dmin = np.array([.22, .58, .85]) * r.uniform(.9, 1.1); dye = np.array([[1, .04, .01], [.08, 1, .05], [.03, .10, 1]]); vel = r.uniform(-.15, .15, 3)
    def f(x, ev, luce): return np.clip(10 ** -(np.minimum(g * np.log10(1 + 10 ** (np.log10(np.clip(x * luce * 2.0 ** ev, 1e-5, None) / .18) + vel + 1.35)), 2.4) @ dye.T + dmin), 1e-5, 1)
    return f, 10 ** -dmin


def gruppo(a):
    seme, cartella, quanti = a; cv2.setNumThreads(1); foto = []
    for p in sorted(glob.glob(os.path.join(cartella, '*')))[:60] if cartella else []:
        q = cv2.imread(p)
        if q is not None: f = 300 / max(q.shape[:2]); foto.append(lin(cv2.resize(q[..., ::-1], None, fx=f, fy=f, interpolation=cv2.INTER_AREA).astype(np.float32) / 255))
    err = {p: [] for p in PESI}
    for k in range(quanti):
        r = np.random.default_rng(1000 * seme + k); P, base = pellicola(r); fr, car = [], []
        for _ in range(int(r.integers(6, 13))):
            s = foto[r.integers(len(foto))] if foto else scena(r); L = np.array(LUCI[r.integers(len(LUCI))]); ev = float(r.normal(.4, .7))
            fr.append(np.clip(P(s, ev, L) + r.normal(0, .0003, s.shape), 1e-5, 1).astype(np.float32)); car.append(P(GRIGI, ev, L).astype(np.float32))
        for p in PESI:
            film.MEDI_W = p; st = film.roll_stats(fr, 'colore', base)
            for i, (f, c) in enumerate(zip(fr, car)):
                s = film.frame_stats(st, i); L_, C_ = croma(lin(film.convert_frame(c.reshape(-1, 1, 3), s, True, m=film.measure_m(f, s))).reshape(-1, 3)); ok = (L_ > 8) & (L_ < 97); err[p].append(C_[ok].mean() if ok.any() else C_.mean())
    return {p: float(np.mean(v)) for p, v in err.items()}


if __name__ == '__main__':
    dir_ = sys.argv[1] if len(sys.argv) > 1 else ''; adesso = film.MEDI_W
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as ex: R = list(ex.map(gruppo, [(s, dir_, 8) for s in range(1, 9)]))
    print('dominante che resta sui grigi (dE), 8 rullini per riga\n' + ' ' * 8 + ''.join(f'peso {p:<7}' for p in PESI))
    for i, x in enumerate(R, 1): print(f'gruppo {i} ' + ''.join(f'{x[p]:<12.2f}' for p in PESI))
    m = {p: np.mean([x[p] for x in R]) for p in PESI}; print('media    ' + ''.join(f'{m[p]:<12.2f}' for p in PESI)); bene = adesso in PESI and m[adesso] <= min(m.values()) + 0.05
    print(f'\npeso usato da SCN: {adesso} · ' + ('TUTTO BENE' if bene else 'NON E\' IL MIGLIORE')); sys.exit(0 if bene else 1)
