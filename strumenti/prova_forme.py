"""SCN - PROVA DELLE DUE FORME CHIESTE A MANO: 'ovale' (tonde e ovali) e 'stondata' (lati dritti, quattro angoli tondi uguali).

Dalle foto vere (cartella data, solo lette) si fanno scansioni finte di cui si sa tutto: forma, misure, inclinazione, dpi,
coperchio chiaro / grigio / scuro, rumore, ombra morbida. Si taglia e si misura, punto per punto lungo il bordo vero, quanto
il taglio ne sta lontano (mm; + = coperchio rimasto, - = carta mangiata). Poi i casi che devono dire di no, l'anteprima
del laboratorio contro il taglio applicato, e il contorno SVG.

  python strumenti/prova_forme.py [cartella delle foto] [cartella dove lasciare i risultati ridotti]
"""
import sys, os, glob, math, time, tempfile, re
from dove import PROG as ROOT   # (5.34)
sys.path.insert(0, ROOT)
import numpy as np, cv2

FOTO = sys.argv[1] if len(sys.argv) > 1 else '/tmp/demo/foto'
DOVE = sys.argv[2] if len(sys.argv) > 2 else None
COPERCHI = {'chiaro': (241, 243, 240), 'grigio': (150, 152, 149), 'scuro': (26, 27, 28)}
CARTE = {'crema': (196, 224, 232), 'bianca': (238, 240, 238), None: None}      # colore del bordo di carta (None = foto al vivo)


def bordo_vero(forma, mis, ang, cen, mm):
    """punti (grezza) e normali verso fuori del bordo vero. mis: (asse, asse) o (lato, lato, raggio) in mm"""
    if forma == 'ovale':
        a, b = mis[0] / 2, mis[1] / 2; t = np.linspace(0, 2 * np.pi, 3000, endpoint=False)
        P = np.stack([a * np.cos(t), b * np.sin(t)], 1); N = np.stack([b * np.cos(t), a * np.sin(t)], 1)
    else:
        w, h, r = mis; P, N = [], []
        for sx, sy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
            t = np.radians(a0 + np.linspace(0, 90, 120)); n = np.stack([np.cos(t), np.sin(t)], 1)
            P.append(np.array([sx * (w / 2 - r), sy * (h / 2 - r)]) + r * n); N.append(n)
        P, N = np.concatenate(P), np.concatenate(N)
        s = np.r_[0, np.cumsum(np.hypot(*np.diff(np.r_[P, P[:1]], axis=0).T))]; q = np.linspace(0, s[-1], 3000, endpoint=False)
        P = np.stack([np.interp(q, s, np.r_[P[:, k], P[0, k]]) for k in (0, 1)], 1); N = np.stack([np.interp(q, s, np.r_[N[:, k], N[0, k]]) for k in (0, 1)], 1)
    N = N / np.hypot(*N.T)[:, None]; c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang)); R = np.array([[c, s], [-s, c]])
    return P * mm @ R + cen, N @ R


def finta(foto, forma, mis, ang, dpi, cop, carta, ombra, seme, extra=None):
    """la scansione finta -> (grezza, riquadro dell'anteprima, punti e normali veri, maschera vera)"""
    rng = np.random.default_rng(seme); mm = dpi / 25.4; c, s = abs(math.cos(math.radians(ang))), abs(math.sin(math.radians(ang)))
    W, H = int((mis[0] * c + mis[1] * s + 8) * mm), int((mis[0] * s + mis[1] * c + 8) * mm)
    cen = np.array([W / 2 + rng.uniform(-1, 1), H / 2 + rng.uniform(-1, 1)]); P, N = bordo_vero(forma, mis, ang, cen, mm)
    S = 4; big = np.zeros((H * S, W * S), np.uint8); cv2.fillPoly(big, [np.round(((P + 0.5) * S - 0.5) * 16).astype(np.int32)], 255, shift=4)
    if extra: extra(big, cen * S, mm * S)
    al = cv2.resize(big, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255; dentro = al > 0.5
    f = foto; h, w = f.shape[:2]; f = f[int(.12 * h):int(.88 * h), int(.1 * w):int(.9 * w)]; k = max(W / f.shape[1], H / f.shape[0])
    f = cv2.resize(f, None, fx=k * 1.001, fy=k * 1.001, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)[:H, :W].astype(np.float32)
    if CARTE[carta]:
        dt = cv2.distanceTransform(dentro.astype(np.uint8), cv2.DIST_L2, 5); f = np.where((dt > 3.2 * mm)[..., None], f, np.float32(CARTE[carta]))
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); lum = 1 + 0.02 * (xx / W - 0.5) + 0.012 * (yy / H - 0.5)
    L = np.float32(COPERCHI[cop]) * lum[..., None]
    if ombra:                                                             # come sulle scansioni vere: 14% al filo, morbida, forte in alto e a sinistra, dall'altra parte almeno la quota 'ombra'
        d, lb = cv2.distanceTransformWithLabels((~dentro).astype(np.uint8), cv2.DIST_L2, 5); lato = np.clip(0.5 - ((xx - cen[0]) / W + (yy - cen[1]) / H), ombra, 1)
        L = L * (1 - 0.14 * lato * np.exp(-d / (0.3 * mm)))[..., None]
        if carta == 'crema' and cop == 'chiaro': L = L * (np.float32(CARTE[carta]) / np.float32(COPERCHI[cop])) ** (0.3 * np.exp(-(d / (0.4 * mm)) ** 2))[..., None]   # e col riflesso della carta
    I = cv2.GaussianBlur(L * (1 - al[..., None]) + f * al[..., None], (0, 0), 0.0012 * dpi + 0.25) + rng.normal(0, 1.8, (H, W, 3)).astype(np.float32)
    e = (mis[0] * mm, mis[1] * mm)
    return np.clip(np.round(I), 0, 255).astype(np.uint8), (tuple(map(float, cen + rng.uniform(-0.5, 0.5, 2) * mm)), (e[0] * 1.01, e[1] * 1.01), float(ang)), P, N, dentro


def scarti(engine, al, tr, P, N, mm):
    """distanza (mm) tra il bordo del taglio (alfa 0,5) e il bordo vero, lungo le normali; + = coperchio rimasto"""
    ts = np.arange(-2 * mm, 2 * mm, 0.1); X = P[:, None] + N[:, None] * ts[None, :, None]; Hi = np.linalg.inv(engine._canvas_H(tr))
    X = X @ Hi[:2, :2].T + Hi[:2, 2]
    A = cv2.remap(al.astype(np.float32) / 255, X[..., 0].astype(np.float32), X[..., 1].astype(np.float32), cv2.INTER_LINEAR, borderValue=0)
    return ts[(A >= 0.5).cumsum(1).argmax(1)] / mm


def main():
    import engine
    foto = [cv2.imread(p) for p in sorted(glob.glob(os.path.join(FOTO, '[0-9]*.png')))]
    if not foto: print('nessuna foto in', FOTO); return 2
    male = 0; tutti = []; t0 = time.time()
    if DOVE: os.makedirs(DOVE, exist_ok=True)
    def caso(nome, forma, mis, ang, dpi, cop, carta, ombra, seme):
        nonlocal male
        raw, prior, P, N, vero = finta(foto[seme % len(foto)], forma, mis, ang, dpi, cop, carta, ombra, seme); mm = dpi / 25.4; t = time.time()
        g, al, an = engine.straighten_and_cut(raw, dpi, prior, tipo=forma); lc = dict(engine.LAST_CUT); tp = lc['tipo']; t = time.time() - t
        if DOVE: cv2.imwrite(os.path.join(DOVE, '%02d_%s.png' % (seme, nome)), cv2.resize(np.dstack([g, al]), None, fx=700 / max(al.shape), fy=700 / max(al.shape), interpolation=cv2.INTER_AREA))
        if not tp['riuscito']:
            onesto = carta == 'bianca' and cop == 'chiaro'                # carta e coperchio dello stesso bianco: puo' non vedersi, e allora si dice
            male += not onesto; print('  %-34s %s: %s' % (nome, 'non si vede' if onesto else 'NO!', tp['dettaglio'])); return
        e = scarti(engine, al, lc['_tr'], P, N, mm); i = lc['forma_chiesta']; m = mis[:2]; mi = i['assi_mm'] if forma == 'ovale' else i['lati_mm']
        ea = max(abs(x - y) for x, y in zip(sorted(mi), sorted(m))); er = abs(i['raggio_mm'] - mis[2]) if forma == 'stondata' else 0.0
        lev = 0.0 if (forma == 'ovale' and max(m) / min(m) < 1.06) else abs((an + ang + 45) % 90 - 45)
        px = 1 / mm; ok = np.abs(e).max() < 0.05 + 1.5 * px and ea < 0.05 + px and er < 0.35 and lev < 0.15 and g.shape[:2] == al.shape
        male += not ok; tutti.append((dpi, forma, float(np.median(np.abs(e))), float(e.max()), float(-e.min()), ea, er, lev))
        print('  %-34s %s bordo: mediana %.3f  coperchio rimasto %.3f  carta mangiata %.3f mm · %s %.3f%s · bolla %.2f° · conferma %.2f · %.1f s' % (
            nome, 'ok ' if ok else 'NO!', np.median(np.abs(e)), max(0, e.max()), max(0, -e.min()), 'assi' if forma == 'ovale' else 'lati', ea,
            ' raggio %.2f (vero %.2f)' % (i['raggio_mm'], mis[2]) if forma == 'stondata' else '', lev, i['confermato'], t))

    k = 0
    for dpi in (200, 400, 600):
        for cop in COPERCHI:
            print('%d dpi, coperchio %s' % (dpi, cop))
            for forma, mis, ang, carta in (('ovale', (64, 64), 0, 'crema'), ('ovale', (50, 70), 4, None if cop != 'chiaro' else 'crema'), ('ovale', (90, 40), 27, 'crema'), ('ovale', (60, 63), -35, 'crema'),
                                           ('stondata', (89, 63, 1.5), -3, 'crema'), ('stondata', (63, 88, 3.2), 2, 'bianca'), ('stondata', (90, 90, 5), 6, 'crema'), ('stondata', (100, 70, 8), -6, None if cop != 'chiaro' else 'crema')):
                k += 1; nome = '%s %s %+d° %s' % (forma, 'x'.join('%g' % x for x in mis), ang, carta or 'al vivo')
                caso(nome, forma, mis, ang, dpi, cop, carta, 0.35, k)
    print('\nTUTTI (%d tagli su %d, %.0f s)' % (len(tutti), k, time.time() - t0))
    for d in (200, 400, 600):
        Z = np.array([t[2:] for t in tutti if t[0] == d]); print('  %d dpi: bordo mediana %.3f mm (peggiore %.3f) · coperchio rimasto max %.3f · carta mangiata max %.3f · misure max %.3f · raggio max %.3f · bolla max %.2f°' % ((d, np.median(Z[:, 0]), Z[:, 0].max(), max(0, Z[:, 1].max())) + tuple(Z[:, 2:].max(0))))
    # ---- quello che deve dire di no: niente forma inventata, il contorno seguito dal motore e la nota
    print('\nDEVONO DIRE DI NO')
    def linguetta(big, c, m): cv2.fillPoly(big, [np.int32([c + np.array(v) * m for v in ((-20, 25), (20, 25), (25, 45), (-15, 41))])], 255)
    def strappo(big, c, m):
        r = np.random.default_rng(5); v = [c + m * np.array([x, 22 + r.uniform(-6, 6)]) for x in np.linspace(-60, 60, 25)]; cv2.fillPoly(big, [np.int32(v + [c + [60 * m, 80 * m], c + [-60 * m, 80 * m]])], 0)
        v = [c + m * np.array([30 + r.uniform(-5, 5), y]) for y in np.linspace(-60, 60, 25)]; cv2.fillPoly(big, [np.int32(v + [c + [80 * m, 60 * m], c + [80 * m, -60 * m]])], 0)
    for nome, forma, vera, mis, ang, carta, ombra, extra in (
            ('rettangolo chiesto ovale', 'ovale', 'stondata', (90, 65, 0.01), 2, 'crema', 0.35, None), ('quadrato chiesto ovale', 'ovale', 'stondata', (60, 60, 0.01), 0, None, 0.35, None),
            ('stondata chiesta ovale', 'ovale', 'stondata', (90, 65, 6), 0, 'crema', 0.35, None),
            ('strappata chiesta stondata', 'stondata', 'stondata', (89, 63, 2), 2, 'crema', 0.35, strappo), ('ovale chiesta stondata', 'stondata', 'ovale', (90, 60), 0, 'crema', 0.35, None),
            ('ovale con linguetta', 'ovale', 'ovale', (80, 60), 0, 'crema', 0.35, linguetta), ('carta bianca, ombra invisibile', 'stondata', 'stondata', (63, 88, 3), 0, 'bianca', 0.02, None),
            ('tonda bianca, ombra invisibile', 'ovale', 'ovale', (70, 70), 0, 'bianca', 0.02, None)):
        for dpi in (200, 600):
            raw, prior = finta(foto[0], vera, mis, ang, dpi, 'chiaro', carta, ombra, 7, extra)[:2]
            g, al, _ = engine.straighten_and_cut(raw, dpi, prior, tipo=forma); tp = engine.LAST_CUT['tipo']
            ok = not tp['riuscito'] and tp['chiesto'] == forma and al is not None and al.max() > 0; male += not ok
            print('  %s %-32s %d dpi -> %s · %s' % ('ok ' if ok else 'NO!', nome, dpi, tp['codice'], tp['dettaglio']))
    # ---- laboratorio: l'anteprima piena e il taglio applicato sono lo stesso taglio; la bozza gli somiglia; stesso taglio due volte
    print('\nLABORATORIO E SVG')
    for forma, vera in (('ovale', (50, 70)), ('stondata', (89, 63, 3))):
        dpi = 600; raw, prior, P, N, _ = finta(foto[1], forma, vera, 3, dpi, 'chiaro', 'crema', 0.35, 3); bg, con = engine.background_model(raw)
        t = engine.tune_clean({'tipo': forma}); base = engine.cut_engine(raw, dpi, prior, bg, con, t); a = engine.cut_post(raw, dpi, base, t)
        b = engine.cut_tuned(raw, dpi, prior, bg, con, tune=t); c = engine.straighten_and_cut(raw, dpi, prior, bg, con, tipo=forma)
        pari = all(np.array_equal(a[0], z[0]) and np.array_equal(a[1], z[1]) for z in (b, c)) and base[3]['tipo']['codice'] == forma
        f = 0.25; sm = cv2.resize(raw, None, fx=f, fy=f, interpolation=cv2.INTER_AREA); pz = (tuple(x * f for x in prior[0]), tuple(x * f for x in prior[1]), prior[2])
        z = engine.cut_engine(sm, dpi * f, pz, bg, con, engine.tune_scaled(t, f), bozza=True); e = scarti(engine, z[1], z[3]['_tr'], (P + 0.5) * f - 0.5, N, dpi * f / 25.4)
        with tempfile.TemporaryDirectory() as d:
            engine.mask_to_svg(a[1], dpi, os.path.join(d, 'c.svg')); v = np.array([[float(x) for x in q.split()] for q in re.findall(r'[\d.]+ [\d.]+', re.search(r'd="M ([^"]*)Z', open(os.path.join(d, 'c.svg')).read()).group(1))])
        sv = np.ptp(v, axis=0); at = sorted(vera[:2]); ok = pari and np.abs(e).max() < 0.3 and max(abs(x - y) for x, y in zip(sorted(sv), at)) < 0.12; male += not ok
        print('  %s %-9s anteprima piena = applica = recut: %s · bozza a 150 dpi: scarto max %.3f mm · SVG %.2f x %.2f mm, %d punti' % ('ok ' if ok else 'NO!', forma, pari, np.abs(e).max(), sv[0], sv[1], len(v)))
        w = engine.cut_tuned(raw, dpi, prior, bg, con, tune={'tipo': forma, 'margine': -1.0}); ok = abs((a[1].shape[1] - w[1].shape[1]) / dpi * 25.4 - 2) < 0.3; male += not ok
        print('  %s %-9s con margine -1 mm: %.1f x %.1f -> %.1f x %.1f mm' % (('ok ' if ok else 'NO!', forma) + tuple(x / dpi * 25.4 for x in (a[1].shape[1], a[1].shape[0], w[1].shape[1], w[1].shape[0]))))
    print('\n%s' % ('TUTTO A POSTO' if not male else '%d COSE CHE NON TORNANO' % male))
    return male


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
