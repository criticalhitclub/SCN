"""SCN - prova della sagoma per i fotogrammi dell'animazione (animatte.py), contro una verita' costruita qui.
    python strumenti/prova_animatte.py [cartella con le stampe vere: *.png a 600 dpi e vetro.png] [--tempi]
Senza cartella le stampe si disegnano. Con --tempi misura anche tempo e memoria di un A4 a 100, 150, 200 e 300 dpi."""
import os, sys, glob, time, subprocess
from dove import PROG   # (5.34)
sys.path.insert(0, PROG)
import numpy as np, cv2
import animatte as A

DPI = 150; MM = DPI / 25.4; SS = 4
male = 0


def dice(cosa, ok, extra=''):
    global male; male += not ok
    print(('  ok  ' if ok else '  NO  ') + cosa + (' · ' + extra if extra else ''), flush=True)


def leggi(p): return cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)


# ---- gli oggetti: (bgr float, maschera 0/1) alla scala SS * DPI
def stampa_vera(p, k):
    """una stampa vera senza il suo coperchio: rettangolo della carta, 1 mm dentro il bordo vero"""
    im = leggi(p); g = cv2.resize(im, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(g, cv2.COLOR_BGR2LAB).astype(np.float32)
    lab = cv2.GaussianBlur(lab, (0, 0), 1)
    m = ((lab[..., 2] > 135) | (lab[..., 0] < 170)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    c = max(cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=cv2.contourArea)
    (cx, cy), (w, h), a = cv2.minAreaRect(c)
    if a > 45: a -= 90; w, h = h, w
    d = 1.0 / 25.4 * 600
    w, h = int(w * 4 - 2 * d), int(h * 4 - 2 * d)
    M = cv2.getRotationMatrix2D((cx * 4 + 1.5, cy * 4 + 1.5), a, 1); M[:, 2] += [w / 2 - cx * 4 - 1.5, h / 2 - cy * 4 - 1.5]
    o = cv2.warpAffine(im, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    o = cv2.resize(o, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    return o.astype(np.float32), np.ones(o.shape[:2], np.float32)


def stampa_finta(seme, k):
    r = np.random.default_rng(seme); h, w = int(1400 * k), int(2000 * k)
    x = cv2.resize(r.random((7, 10, 1)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    x = 40 + 170 * np.clip(x + 0.08 * r.standard_normal((h, w)).astype(np.float32), 0, 1)
    o = np.stack([x * 0.86, x * 0.96, x], -1); b = int(50 * k)
    q = np.full((h, w, 3), (190, 219, 230), np.float32); q[b:-b, b:-b] = o[b:-b, b:-b]
    return q, np.ones((h, w), np.float32)


def bianca(o, tinta=(243, 246, 248), mm=4):
    """la stessa stampa con un bordo quasi bianco"""
    q = o[0].copy(); b = int(mm * MM * SS); q[:b] = q[-b:] = tinta; q[:, :b] = tinta; q[:, -b:] = tinta
    return q, o[1]


def moneta(tono=135, d_mm=24):
    n = int(d_mm * MM * SS); y, x = np.mgrid[0:n, 0:n].astype(np.float32); c = (n - 1) / 2
    r = np.hypot(x - c, y - c) / (n / 2)
    v = tono + 25 * np.cos(r * 9) + 18 * np.cos(np.arctan2(y - c, x - c) * 5) * (r < .7)
    return np.stack([v * .99, v, v], -1).astype(np.float32), (r <= 1).astype(np.float32)


def foglia():
    n = int(60 * MM * SS); y, x = np.mgrid[0:n, 0:n].astype(np.float32); u = x / n; v = (y / n - .5)
    larg = .30 * np.sin(np.pi * np.clip(u, 0, 1)) ** .8 * (1 + .12 * np.sin(u * 60))
    m = (np.abs(v) < np.maximum(larg, 0.008)) & (u > .01) & (u < .99)
    t = 1 + .25 * np.cos((u * 14 - np.abs(v) * 18) * 3)
    return np.stack([40 * t, 105 * t, 70 * t], -1).astype(np.float32), m.astype(np.float32)


def mano():
    n = int(90 * MM * SS); m = np.zeros((n, n), np.uint8); s = n / 90
    cv2.ellipse(m, (int(45 * s), int(62 * s)), (int(24 * s), int(22 * s)), 0, 0, 360, 1, -1)
    for x0, y0, x1, y1 in ((27, 52, 16, 14), (39, 46, 34, 5), (51, 46, 53, 6), (62, 52, 71, 16)):
        cv2.line(m, (int(x0 * s), int(y0 * s)), (int(x1 * s), int(y1 * s)), 1, int(9 * s))
    o = np.empty((n, n, 3), np.float32); o[:] = (125, 155, 205)
    o *= cv2.resize(np.random.default_rng(3).uniform(.85, 1.1, (9, 9)).astype(np.float32), (n, n), interpolation=cv2.INTER_CUBIC)[..., None]
    return o, m.astype(np.float32)


def anello():
    n = int(50 * MM * SS); y, x = np.mgrid[0:n, 0:n].astype(np.float32); r = np.hypot(x - n / 2, y - n / 2) / (n / 2)
    o = np.empty((n, n, 3), np.float32); o[:] = (60, 60, 190)
    return o, ((r < 1) & (r > .6)).astype(np.float32)


def tinta_unita(w, h, c):
    o = np.empty((int(h * MM * SS), int(w * MM * SS), 3), np.float32); o[:] = c
    return o, np.ones(o.shape[:2], np.float32)


def vetro(cose, lid=238, W=850, H=600, ombra=True, rumore=1.2, seme=0, polvere=0):
    """un vetro: cose = [(oggetto, x mm, y mm del centro, gradi)] -> (scansione, copertura vera 0-1)"""
    r = np.random.default_rng(seme)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    fondo = lid * (1 - .045 * (yy / H) * (xx / W) - .02 * (1 - yy / H)) if lid > 60 else lid + 3 * xx / W
    tela = np.stack([fondo * .995, fondo * 1.005, fondo], -1); vero = np.zeros((H, W), np.float32)
    for (o, m), cx, cy, a in cose:
        h, w = m.shape; M = cv2.getRotationMatrix2D(((w - 1) / 2, (h - 1) / 2), a, 1)
        c, s = abs(M[0, 0]), abs(M[0, 1]); W2, H2 = int(w * c + h * s) + 8 * SS, int(h * c + w * s) + 8 * SS
        W2 += -W2 % SS; H2 += -H2 % SS
        M[:, 2] += [(W2 - w) / 2, (H2 - h) / 2]
        al = cv2.warpAffine(m, M, (W2, H2), flags=cv2.INTER_LINEAR)
        ob = cv2.warpAffine(o, M, (W2, H2), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        ob = cv2.resize(ob * al[..., None], (W2 // SS, H2 // SS), interpolation=cv2.INTER_AREA)
        al = cv2.resize(al, (W2 // SS, H2 // SS), interpolation=cv2.INTER_AREA)
        x0, y0 = int(round(cx * MM - al.shape[1] / 2)), int(round(cy * MM - al.shape[0] / 2))
        X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(W, x0 + al.shape[1]), min(H, y0 + al.shape[0])
        q = (slice(Y0 - y0, Y1 - y0), slice(X0 - x0, X1 - x0)); z = (slice(Y0, Y1), slice(X0, X1))
        if ombra and lid > 60:
            pieno = np.zeros((H, W), np.float32); pieno[z] = al[q]
            t = cv2.warpAffine(pieno, np.float32([[1, 0, .5 * MM], [0, 1, .5 * MM]]), (W, H))
            tela *= (1 - .28 * cv2.GaussianBlur(t, (0, 0), 1.0 * MM))[..., None]
        tela[z] = tela[z] * (1 - al[q][..., None]) + ob[q]
        vero[z] = np.maximum(vero[z], al[q])
    for _ in range(polvere): cv2.circle(tela, (int(r.integers(5, W - 5)), int(r.integers(5, H - 5))), 1, (90, 95, 100), -1)
    tela = cv2.GaussianBlur(tela, (0, 0), .55) + r.standard_normal((H, W, 1)).astype(np.float32) * rumore + r.standard_normal((H, W, 3)).astype(np.float32) * rumore * .4
    return np.clip(np.round(tela), 0, 255).astype(np.uint8), vero


def errore(al, vero):
    """scarto del bordo (mm) dal bordo vero, coperchio rimasto e carta mangiata (mm2, oltre 0,3 mm dal bordo)"""
    k = 3
    def su(x): return cv2.resize(x.astype(np.float32), None, fx=k, fy=k, interpolation=cv2.INTER_LINEAR) >= .5
    a, v = su(al / 255.), su(vero); mm = MM * k
    e3 = np.ones((3, 3), np.uint8)
    def bordo(x): return (x.astype(np.uint8) - cv2.erode(x.astype(np.uint8), e3)) > 0
    ba, bv = bordo(a), bordo(v)
    if not bv.any() or not ba.any(): return dict(med=99., p95=99., mx=99., lid=0., paper=0.)
    dv = cv2.distanceTransform((~bv).astype(np.uint8), cv2.DIST_L2, 5) / mm
    da = cv2.distanceTransform((~ba).astype(np.uint8), cv2.DIST_L2, 5) / mm
    s = np.concatenate([dv[ba], da[bv]])
    return dict(med=float(np.median(s)), p95=float(np.percentile(s, 95)), mx=float(s.max()),
                lid=float((a & ~v & (dv > .3)).sum()) / mm ** 2, paper=float((~a & v & (dv > .3)).sum()) / mm ** 2)


def prova(nome, cose, n=None, med=.12, mx=.9, lid_=6., paper=1., forza=50, vuoto=None, sicuro=None, **kv):
    im, vero = vetro(cose, **kv); prima = im.copy()
    al, i = A.sagoma(im, DPI, forza=forza, vuoto=vuoto); e = errore(al, vero)
    ok = al.shape == im.shape[:2] and al.dtype == np.uint8 and (im == prima).all()
    ok &= e['med'] <= med and e['mx'] <= mx and e['lid'] <= lid_ and e['paper'] <= paper
    ok &= (n is None or i['oggetti'] == n) and (sicuro is None or i['sicuro'] == sicuro)
    dice(nome, ok, 'edge median %.2f, 95%% %.2f, max %.2f mm; lid left %.1f, paper eaten %.1f mm2; %d obj, sure %s'
         % (e['med'], e['p95'], e['mx'], e['lid'], e['paper'], i['oggetti'], i['sicuro']) + ('' if i['sicuro'] and ok else ' (%s)' % i['nota']))
    if '--vedi' in sys.argv:
        q = np.where(((np.indices(al.shape) // 10).sum(0) % 2)[..., None], (255, 0, 255), (0, 160, 0)); f = al[..., None] / 255.
        cv2.imwrite('/tmp/animatte_%s.png' % ''.join(c if c.isalnum() else '_' for c in nome)[:40], np.hstack([im, (im * f + q * (1 - f)).astype(np.uint8)]))
    return im, al, i


def misura_a4(dpi):
    """(in un processo a parte) tempo e picco di memoria di un A4"""
    def mem(k):
        try: return int([l for l in open('/proc/self/status') if l.startswith(k)][0].split()[1]) / 1024
        except Exception: return 0.          # solo su Linux
    H, W = int(11.69 * dpi), int(8.27 * dpi)
    r = np.random.default_rng(0); im = np.full((H, W, 3), 238, np.uint8)
    p = np.clip(stampa_finta(1, dpi / 600.)[0], 0, 255).astype(np.uint8); h, w = p.shape[:2]
    for i in range(3):
        for j in range(2):
            y, x = int((.8 + i * 3.4) * dpi), int((.3 + j * 4) * dpi); im[y:y + h, x:x + w] = p
    im = cv2.add(im, r.integers(0, 4, im.shape, dtype=np.uint8))
    base = mem('VmRSS')
    t = time.time(); _, i = A.sagoma(im, dpi); t = time.time() - t
    pic = mem('VmHWM')
    print('%.2f %.0f %.0f %d' % (t, pic, pic - base, i['oggetti']))


def main():
    arg = [a for a in sys.argv[1:] if not a.startswith('--')]
    cart = arg[0] if arg else ''
    k = DPI * SS / 600.
    vere = [p for p in sorted(glob.glob(os.path.join(cart, '*.png'))) if os.path.basename(p) != 'vetro.png'] if cart else []
    P = [stampa_vera(p, k) for p in vere[2:6]] if len(vere) >= 6 else [stampa_finta(i, k) for i in range(4)]
    print('prints: ' + ('real, ' + cart if len(vere) >= 6 else 'drawn'))
    due = [(P[0], 70 - 12, 50, 0), (P[1], 105, 50, 90)]
    if len(vere) >= 6: due = [(P[2], 50, 28, 0), (P[3], 50, 72, 0)]
    else: due = [(P[2], 60, 28, 0), (P[3], 60, 72, 0)]
    # due stampe a 2 mm: la seconda va messa a misura
    h0, h1 = P[2][1].shape[0] / SS / MM, P[3][1].shape[0] / SS / MM
    w0 = P[2][1].shape[1] / SS / MM
    un = lambda a=0: [(P[0], 70, 50, a)]
    for nome, lid in (('white', 238), ('grey', 150), ('black', 12)):
        prova('one print, straight, %s lid' % nome, un(), 1, lid=lid)
        prova('one print, 7.3 degrees (stays tilted), %s lid' % nome, un(7.3), 1, lid=lid)
    vicine = [(P[2], w0 / 2 + 20, 1 + h0 / 2 - 0, 0), (P[3], w0 / 2 + 20, 1 + h0 + 2 + h1 / 2, 0)]
    vicine = [(o, x, y + 3, a) for o, x, y, a in vicine]
    HH = int((h0 + h1 + 12) * MM)
    for nome, lid in (('white', 238), ('black', 12)):
        prova('two prints 2 mm apart, %s lid' % nome, vicine, 2, lid=lid, H=HH)
    prova('a print over the edge of the scan', [(P[1], 20, 60, 4)], 1)
    prova('a print across the corner, black lid', [(P[1], 21, 17, 30)], 1, lid=12)
    prova('white border (248) on a white lid', [(bianca(P[0]), 70, 50, 3)], 1, med=.15, mx=.8, lid_=12)
    prova('white border, almost the colour of the lid', [(bianca(P[0], (236, 239, 238)), 70, 50, 3)], 1, med=.15, mx=1.5, lid_=20, paper=2.)
    prova('grey neutral card (175) on a white lid', [(tinta_unita(70, 50, (175, 176, 175)), 70, 50, 5)], 1)
    prova('grey card (200) of the same tone as its own shadow: some shadow may stay, the card is not eaten',
          [(tinta_unita(70, 50, (200, 201, 200)), 70, 50, 5)], 1, med=.7, mx=2., lid_=90, sicuro=False)
    for nome, lid in (('white', 238), ('grey', 150), ('black', 12)):
        prova('leaf, coin and hand, %s lid' % nome, [(foglia(), 35, 45, 20), (moneta(200 if lid == 150 else 135), 20, 85, 0), (mano(), 100, 48, -8)], 3, med=.15, mx=1.0, lid_=15, lid=lid)
    prova('a ring: the hole shows the glass', [(anello(), 70, 50, 0)], 1, med=.15, mx=.8)
    # un foglio da disegno, quasi il tono del coperchio: si riconosce dal bordo chiuso, non solo il disegno
    for c in (246, 244):
        f = tinta_unita(80, 60, (c, c, c)); h, w = f[1].shape; cv2.circle(f[0], (w // 2, h // 2), h // 5, (60, 60, 60), 4, cv2.LINE_AA)
        im, v = vetro([(f, 70, 50, 3)]); al, i = A.sagoma(im, DPI); g = v > .5; dice('white sheet (%d) with a drawing on a white lid (238)' % c, ((al > 127) & g).sum() > .985 * g.sum() and ((al > 127) & ~g).sum() < .02 * g.sum(), '%.4f kept, %.4f lid' % (((al > 127) & g).sum() / g.sum(), ((al > 127) & ~g).sum() / g.sum()))
    prova('dust on the glass is not an object', un(-4), 1, polvere=25, mx=1.7)
    prova('noisy scan', un(2), 1, rumore=4., med=.15, mx=2.0, lid_=15)
    for nome, lid in (('white', 238), ('grey', 150), ('black', 12)):
        im, _ = vetro([], lid=lid); al, i = A.sagoma(im, DPI)
        dice('empty glass, %s lid' % nome, al.max() == 0 and i['oggetti'] == 0 and i['coperto'] == 0, '%s' % i)
    vu, _ = vetro([], seme=9)
    prova('with the scan of the empty glass', un(3), 1, vuoto=vu)
    im, _ = vetro([(P[2], 60, 50, 0)], W=700, H=600); im = im[190:400, 260:450]
    al, i = A.sagoma(im, DPI); dice('a scan full of one print: everything is kept, not sure', (al > 127).mean() > .97 and not i['sicuro'], '%s' % i)
    im, _ = vetro(un(3)); a1, i1 = A.sagoma(im, DPI); a2, i2 = A.sagoma(im, DPI)
    dice('same input, same output', (a1 == a2).all() and i1 == i2)
    im2, v = vetro(un(3), seme=77); a3, _ = A.sagoma(im2, DPI)
    e = errore(a1, (a3 / 255.).astype(np.float32)); dice('the edge does not dance between two scans', e['p95'] < .18, 'median %.2f, 95%% %.2f, max %.2f mm' % (e['med'], e['p95'], e['mx']))
    c = [A.sagoma(im, DPI, forza=f)[1] for f in (0, 50, 100)]
    dice('strength 0, 50, 100 on a plain print', all(x['oggetti'] == 1 for x in c), ' / '.join('%.4f' % x['coperto'] for x in c))
    if cart and os.path.exists(os.path.join(cart, 'vetro.png')):
        al, i = A.sagoma(leggi(os.path.join(cart, 'vetro.png')), 99.9998)
        dice('the real glass: 8 prints', i['oggetti'] == 8 and .60 < i['coperto'] < .64, '%s' % i)
    # (5.34) un disegno a pennarello quasi quadrato con gli angoli tondi e un buco in mezzo: tagliato giusto, quindi niente segno rosso; con un pezzo di carta chiara in un angolo il dubbio resta
    def segno_(carta=0):
        im = np.full((340, 340, 3), 251, np.float32); m = np.zeros((340, 340), np.uint8); cv2.rectangle(m, (30, 90), (310, 250), 1, -1); cv2.rectangle(m, (90, 30), (310, 310), 1, -1)
        for c in ((90, 90), (90, 250)): cv2.circle(m, c, 60, 1, -1)
        cv2.fillPoly(m, [np.int32([[310, 105], [250, 170], [310, 235]])], 0); cv2.fillPoly(m, [np.int32([[170, 110], [188, 152], [230, 170], [188, 188], [170, 230], [152, 188], [110, 170], [152, 152]])], 0)
        if carta: cv2.rectangle(im, (29, 29), (120, 120), (251 - carta,) * 3, -1)
        t = np.random.default_rng(3).normal(0, 14, (340, 340)).astype(np.float32); im[m > 0] = np.float32([150, 60, 50]) + cv2.GaussianBlur(t, (9, 9), 0)[m > 0, None]
        return (cv2.GaussianBlur(im, (0, 0), .8) + np.random.default_rng(4).normal(0, .7, im.shape)).clip(0, 255).astype(np.uint8), m
    for z in (1, 2):
        im, m = segno_(); im, m = (cv2.resize(im, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC), cv2.resize(m, None, fx=z, fy=z, interpolation=cv2.INTER_NEAREST)) if z > 1 else (im, m); al, i = A.sagoma(im, DPI * z)
        dice('a round-cornered marker drawing, %d dpi: sure, the hole is a hole' % (DPI * z), i['sicuro'] and ((al > 127) != (m > 0)).mean() < .01 and al[170 * z, 170 * z] == 0, '%s' % i)
    al, i = A.sagoma(segno_(9)[0], DPI); dice('the same with a corner of pale paper: SCN keeps it, or says it is not sure', not i['sicuro'] or (al[40:60, 40:60] > 127).all(), '%s' % i)
    veri = [os.path.join('/tmp/griglia3', 'foglio%d.png' % i) for i in (1, 2, 3)]
    if all(map(os.path.isfile, veri)):
        import griglia as GR, registro as RG
        for z in (1, 4):
            no = []; stella = []
            for n, f in enumerate(veri):
                s_ = leggi(f); s_ = cv2.resize(s_, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC) if z > 1 else s_; t = GR.trova(s_, DPI * z); dove, c, g, _ = RG.posa(s_, DPI * z, t['campo'], t['g']); mis = GR.cella(c, g)
                for j, q in enumerate(dove):
                    b, d = RG.taglia(s_, DPI * z, q, mis, [int(v * DPI * z / 50.8) * 2 for v in mis], (250, 250, 250)); b = cv2.resize(b, None, fx=300 / d, fy=300 / d, interpolation=cv2.INTER_AREA) if d > 300 else b; al, i = A.sagoma(b, min(d, 300)); k = 12 * n + j + 1
                    if not i['sicuro']: no.append(k)
                    if 17 <= k <= 28 and (al[al.shape[0] * 9 // 20:al.shape[0] * 11 // 20, al.shape[1] * 9 // 20:al.shape[1] * 11 // 20] < 128).mean() < .5: stella.append(k)
            dice('36 real drawings at %d dpi: no red mark, the star in the middle is open in all twelve' % (DPI * z), not no and not stella, 'marked %s, closed %s' % (no, stella))
    if '--tempi' in sys.argv:
        for d in (100, 150, 200, 300):
            q = subprocess.run([sys.executable, os.path.abspath(__file__), '--a4=%d' % d], capture_output=True, text=True).stdout.split()
            dice('A4 at %d dpi' % d, len(q) == 4 and float(q[0]) < 12 and q[3] == '6', q and '%s s, peak %s MB (%s MB more than before the call), %s objects' % tuple(q) or 'no answer')
    print('all fine' if not male else '%d failed' % male)
    sys.exit(1 if male else 0)


if __name__ == '__main__':
    a4 = [a for a in sys.argv if a.startswith('--a4=')]
    if a4: misura_a4(int(a4[0][5:]))
    else: main()
