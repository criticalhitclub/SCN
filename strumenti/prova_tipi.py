"""SCN - PROVA DEI TIPI DI TAGLIO SCELTI A MANO: la ricetta scelta non fa mai peggio di AUTO, e quello che scrive e' vero.

Tutto disegnato qui (nessuna foto): stampe, cartoncini, buste, istantanee e pezzi strappati su un coperchio bianco, con ombra e
rumore. Di ogni oggetto si sa la carta vera: si misura quanta ne perde il taglio e quanto coperchio resta, e si guarda cosa dice.

  python strumenti/prova_tipi.py [cartella dove lasciare i tagli]
"""
import sys, os, math, time
from dove import PROG as ROOT   # (5.34)
sys.path.insert(0, ROOT)
import numpy as np, cv2

DOVE = sys.argv[1] if len(sys.argv) > 1 else None
LID = (243, 245, 242)


def disegno(w, h, seme, cielo=0.0):
    """una foto finta (BGR): macchie di colore, righe, grana; la quota 'cielo' in basso e' chiara quasi come il coperchio"""
    r = np.random.default_rng(seme); I = cv2.resize(r.uniform(30, 190, (7, 9, 3)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    for _ in range(40):
        x, y = int(r.uniform(0, w)), int(r.uniform(0, h)); cv2.ellipse(I, (x, y), (int(r.uniform(.01, .07) * w) + 1, int(r.uniform(.01, .09) * h) + 1), float(r.uniform(0, 180)), 0, 360, [float(v) for v in r.uniform(10, 200, 3)], -1, cv2.LINE_AA)
    I = np.clip(I, 8, 215)
    if cielo:
        y0 = int(h * (1 - cielo)); xx = np.arange(w); on = (y0 + 0.03 * h * np.sin(xx / w * 19)).astype(int)
        I[np.arange(h)[:, None] > on[None]] = (236, 229, 219)
    return I + r.normal(0, 2, I.shape).astype(np.float32)


def scansione(W, H, dpi, ang, carte, seme=1):
    """carte: [(poligono in mm attorno al centro, funzione che colora -> BGR o colore)] -> (grezza, riquadro, maschera vera)"""
    mm = dpi / 25.4; w, h = int(W * mm), int(H * mm); c = np.array([w / 2, h / 2]); a = math.radians(ang); R = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
    I = np.full((h, w, 3), LID, np.float32); tutto = np.zeros((h, w), np.uint8); S = 4; punti = []
    for P, col in carte:
        P = np.asarray(P, np.float64); Q = P * mm @ R + c; punti.append(Q)
        big = np.zeros((h * S, w * S), np.uint8); cv2.fillPoly(big, [np.round((Q + 0.5) * S * 16 - 8).astype(np.int32)], 255, shift=4); m = cv2.resize(big, (w, h), interpolation=cv2.INTER_AREA)
        d = cv2.distanceTransform((m < 128).astype(np.uint8), cv2.DIST_L2, 5); yy, xx = np.mgrid[:h, :w]; lato = np.clip(0.55 - (xx - c[0]) / w - (yy - c[1]) / h, 0.35, 1)
        I *= (1 - 0.15 * lato * np.exp(-d / (0.3 * mm)))[..., None]
        if callable(col):
            x0, y0 = P.min(0); ww, hh = np.ptp(P, axis=0); f = col(int(ww * mm), int(hh * mm)); fh, fw = f.shape[:2]
            q = np.array([[x0, y0], [x0 + ww, y0], [x0 + ww, y0 + hh]]) * mm @ R + c
            z = cv2.warpAffine(f, cv2.getAffineTransform(np.float32([[0, 0], [fw, 0], [fw, fh]]), q.astype(np.float32)), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        else: z = np.full_like(I, col)
        al = (m / 255.0)[..., None]; I = (I * (1 - al) + z * al).astype(np.float32); tutto |= m
    rng = np.random.default_rng(seme); I = cv2.GaussianBlur(I, (0, 0), 0.0012 * dpi + 0.25) + rng.normal(0, 1.5, I.shape)
    q = np.concatenate(punti) @ R.T; lo, hi = q.min(0), q.max(0); cen = (lo + hi) / 2 @ R
    return np.clip(I, 0, 255).astype(np.uint8), (tuple(map(float, cen)), tuple(map(float, (hi - lo) * 1.01)), float(ang)), tutto > 127


def rett(w, h, r=0.0):
    if r <= 0: return np.array([[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]], np.float64)
    o = []
    for sx, sy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        t = np.radians(np.linspace(a0, a0 + 90, 24)); o.append(np.stack([sx * (w / 2 - r) + r * np.cos(t), sy * (h / 2 - r) + r * np.sin(t)], 1))
    return np.concatenate(o)


def denti(w, h, passo=2.8, alto=0.45):
    P = rett(w, h); o = []
    for i in range(4):
        a, b = P[i], P[(i + 1) % 4]; L = np.hypot(*(b - a)); t = (b - a) / L; n = np.array([t[1], -t[0]]); s = np.linspace(0, L, int(L * 6), endpoint=False)
        o.append(a + s[:, None] * t - n * (alto * 0.5 * (1 + np.sin(2 * np.pi * s / passo)))[:, None])
    return np.concatenate(o)


def con_bordo(carta, bordo, seme, dentro=None):
    """foto dentro un bordo di carta: bordo in mm (uno, o sinistra-destra-alto-basso)"""
    def f(w, h, mm=None):
        b = (bordo,) * 4 if np.isscalar(bordo) else bordo; I = np.full((h, w, 3), carta, np.float32); k = w / f.larga
        x0, x1, y0, y1 = int(b[0] * k), w - int(b[1] * k), int(b[2] * k), h - int(b[3] * k); I[y0:y1, x0:x1] = disegno(x1 - x0, y1 - y0, seme); return I
    f.larga = dentro; return f


def main():
    import engine
    male = 0; t00 = time.time(); dpi = 400
    if DOVE: os.makedirs(DOVE, exist_ok=True)
    def taglia(raw, prior, tipo, d=dpi):
        bg, con = engine.background_model(raw); r = engine.straighten_and_cut(raw, d, prior, bg, con, tipo=tipo); return r, dict(engine.LAST_CUT)
    def segno(ok, testo):
        nonlocal male
        male += not ok; print('  %s %s' % ('ok ' if ok else 'NO!', testo), flush=True)
    def caso(nome, scena, tipo, riuscito, testo, persa=1.5, coperchio=6.0, d=dpi, ripiego=None, pari_auto=False):
        raw, prior, vera = scena; t = time.time(); (g, al, an), lc = taglia(raw, prior, tipo, d); t = time.time() - t; tp = lc['tipo']
        m = cv2.warpPerspective(al, engine._canvas_H(lc['_tr']), vera.shape[::-1], flags=cv2.INTER_LINEAR) > 127; v = float(vera.sum())
        p, c = 100 * float((vera & ~m).sum()) / v, 100 * float((m & ~vera).sum()) / v
        ok = tp.get('chiesto') == tipo and tp.get('riuscito') is riuscito and testo in tp.get('dettaglio', '') and p <= persa and c <= coperchio and (ripiego is None or bool(tp.get('ripiego')) == ripiego)
        if pari_auto: r2, l2 = taglia(raw, prior, None, d); ok = ok and np.array_equal(r2[0], g) and np.array_equal(r2[1], al) and l2['tipo']['codice'] == tp['codice']
        if DOVE: cv2.imwrite(os.path.join(DOVE, '%s_%s.png' % (nome.replace(' ', '_'), tipo)), np.dstack([g, al]))
        segno(ok, '%-26s %-10s -> %-12s %s %s· %s · carta persa %.1f%%, coperchio %.1f%% · %.1f s' % (nome, tipo, tp.get('codice'), 'riuscito' if tp.get('riuscito') else 'non riuscito', '(ripiego) ' if tp.get('ripiego') else '', tp.get('dettaglio'), p, c, t))
        return tp

    print('LA PROVA DELLE PARTI PERSE: carta o coperchio?')
    raw, _, _ = scansione(100, 80, 200, 0, [(rett(80, 60), (150, 170, 190))]); mm = 200 / 25.4; Id = (np.eye(3), 0.0, 0.0)
    def rq(x0, y0, x1, y1): a = np.zeros(raw.shape[:2], np.uint8); a[int(y0 * mm):int(y1 * mm), int(x0 * mm):int(x1 * mm)] = 255; return a
    for nome, rif, tag, attesa in (('lascia fuori un terzo di carta', rq(10, 10, 90, 70), rq(10, 10, 90, 50), 'carta'), ('toglie solo coperchio', rq(10, 3, 90, 70), rq(10, 10, 90, 70), 'coperchio'),
                                   ('uguale', rq(10, 10, 90, 70), rq(10, 10, 90, 70), None), ('piu\' largo', rq(10, 10, 90, 70), rq(8, 8, 92, 72), None)):
        o = engine._parti_perse(raw, 200, (rif, Id), tag, Id); q = {k: o[k] for k in ('carta', 'dubbio', 'coperchio')}
        segno((max(q.values()) < 0.005) if attesa is None else (q[attesa] > 0.08 and sum(q.values()) - q[attesa] < 0.005), '%-32s %s' % (nome, {k: round(100 * x, 1) for k, x in o.items() if k != 'parti'}))

    print('STAMPA AL VIVO COL CIELO CHIARO COME IL COPERCHIO: nessuna ricetta butta via il cielo')
    cielo = scansione(112, 86, dpi, 1.2, [(rett(100, 74), lambda w, h: disegno(w, h, 3, 0.4))])
    for t in ('dritta', 'istantanea', 'cartoncino', 'dentellata', 'forma', 'poligono'):
        raw, prior, vera = cielo; (g, al, _), lc = taglia(raw, prior, t); m = cv2.warpPerspective(al, engine._canvas_H(lc['_tr']), vera.shape[::-1]) > 127; p = 100 * float((vera & ~m).sum()) / vera.sum()
        segno(p < 2, '%-10s carta persa %.1f%% · %s · %s' % (t, p, 'riuscito' if lc['tipo']['riuscito'] else 'non riuscito', lc['tipo']['dettaglio']))

    print('FOTO PICCOLA SU UN CARTONCINO CHIARO: resta il cartoncino')
    f = con_bordo((222, 232, 236), 16, 5, 72); carton = scansione(84, 104, dpi, -1.5, [(rett(72, 92), f)])
    for t in ('istantanea', 'poligono', 'forma'):
        raw, prior, vera = carton; (g, al, _), lc = taglia(raw, prior, t); m = cv2.warpPerspective(al, engine._canvas_H(lc['_tr']), vera.shape[::-1]) > 127; p = 100 * float((vera & ~m).sum()) / vera.sum()
        segno(p < 2, '%-10s carta persa %.1f%% · %s · %s' % (t, p, 'riuscito' if lc['tipo']['riuscito'] else 'non riuscito', lc['tipo']['dettaglio']))

    print('BUSTA CON LA PATTA APERTA: il coperchio accanto alla patta non resta')
    busta = scansione(132, 142, dpi, 1.5, [(np.array([[-60, -25], [0, -65], [60, -25], [60, 65], [-60, 65]], float), (178, 200, 214))])
    caso('busta', busta, 'poligono', True, 'outline with straight sides and sharp corners', 1, 1.5); caso('busta', busta, 'forma', True, '', 1, 1.5)

    print('STAMPA AL VIVO, ANGOLI VIVI: ogni nota e\' vera')
    viva = scansione(112, 86, dpi, 1.0, [(rett(100, 74), lambda w, h: disegno(w, h, 8))]); usurata = scansione(112, 86, dpi, 1.0, [(rett(100, 74, 0.7), lambda w, h: disegno(w, h, 8))])
    caso('al vivo', viva, 'bordo', False, 'no white border on this print'); caso('al vivo', viva, 'pezzi', True, 'one piece, not torn apart')
    caso('angoli consumati 0,7 mm', usurata, 'stondata', False, 'corners not round (0.'); caso('al vivo', viva, 'istantanea', False, 'instant frame not found: cut as auto', pari_auto=True)
    caso('angoli tondi 3 mm', scansione(112, 86, dpi, 1.0, [(rett(100, 74, 3), lambda w, h: disegno(w, h, 8))]), 'stondata', True, 'four equal round corners (3.')
    caso('angoli tondi 1,5 mm', scansione(112, 86, dpi, 1.0, [(rett(100, 74, 1.5), lambda w, h: disegno(w, h, 8))]), 'stondata', True, 'four equal round corners (1.')

    print('BORDO DI CARTA, LISCIO E DENTELLATO')
    f = con_bordo((200, 218, 226), 4, 9, 90); liscia = scansione(102, 76, dpi, 1.0, [(rett(90, 64), f)]); dente = scansione(102, 76, dpi, 1.0, [(denti(90, 64), f)])
    caso('bordo liscio', liscia, 'bordo', True, 'white border kept whole'); caso('bordo liscio', liscia, 'dentellata', False, 'no teeth found (0.0'); caso('bordo dentellato', dente, 'dentellata', True, 'paper border with teeth')

    caso('bordo dentellato', dente, 'pezzi', True, 'one piece, not torn apart')

    print('PEZZI STRAPPATI')
    zig = [(-2 + 1.5 * math.sin(k * 2.1), y) for k, y in enumerate(np.linspace(-30, 30, 25))]; A = np.array([(-40, -30)] + zig + [(-40, 30)], float); B = np.array([(40, -30)] + [(x + 6, y) for x, y in zig] + [(40, 30)], float)
    caso('due pezzi', scansione(100, 76, dpi, 0, [(A, (170, 195, 210)), (B, (170, 195, 210))]), 'pezzi', True, '2 torn pieces, kept where they lie', 3)

    print('ISTANTANEE: la stessa ricetta del tasto INSTANT')
    for nome, w, h, b in (('Polaroid 600', 88.5, 107.5, (4.8, 4.8, 7, 21.6)), ('Instax Mini', 54, 86, (4, 4, 7, 17))):
        f = con_bordo((232, 236, 236), b, 12, w); sc = scansione(w + 12, h + 12, dpi, 1.5, [(rett(w, h, 0.8), f)]); tp = caso(nome, sc, 'istantanea', True, nome, 1.5, 1.5)
        a, _ = taglia(sc[0], sc[1], 'istantanea'); b_, _ = taglia(sc[0], sc[1], 'instant'); mis = sorted((x - 4) / dpi * 25.4 for x in a[1].shape)
        segno(np.array_equal(a[0], b_[0]) and np.array_equal(a[1], b_[1]) and abs(mis[0] - w) < 0.5 and abs(mis[1] - h) < 0.5, '%s: uguale al tasto INSTANT, %.1f x %.1f mm' % (nome, *mis))
    print('\n%s · %.0f s' % ('TUTTO A POSTO' if not male else '%d COSE CHE NON TORNANO' % male, time.time() - t00))
    return male


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
