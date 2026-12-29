"""SCN - prova (5.33): le pagine appoggiate storte sul vetro si raddrizzano, quelle dritte non si toccano.
    python strumenti/prova_inclinazione.py
Non serve lo scanner: le pagine si disegnano qui."""
import os, sys
from dove import PROG   # (5.34)
sys.path.insert(0, PROG)
import numpy as np, cv2, documenti as D

DPI, W, H = 150, 1240, 1754
rng = np.random.default_rng(1); male = 0


def dice(cosa, ok, extra=''):
    global male; male += not ok
    print(('ok   ' if ok else 'MALE ') + cosa + (f' · {extra}' if extra else ''))


def bianca(): return np.full((H, W), 250, np.uint8)


def testo(p, x0, y0, x1, y1, passo=34):
    for y in range(y0, y1, passo):
        x = x0
        while x < x1 - 60:
            s = ''.join(chr(97 + c) for c in rng.integers(0, 26, rng.integers(2, 8)))
            cv2.putText(p, s, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 30, 2, cv2.LINE_AA); x += int(len(s) * 13.6) + 14
    return p


def quadretti():
    p = bianca()
    for y in range(400, 1301, 30): cv2.line(p, (300, y), (950, y), 130, 2)
    for x in range(300, 951, 30): cv2.line(p, (x, 400), (x, 1300), 130, 2)
    return p


def gira(p, a, bordo=False):
    r = cv2.warpAffine(p, cv2.getRotationMatrix2D((W / 2, H / 2), a, 1), (W, H), borderValue=250)
    if bordo: cv2.rectangle(r, (0, 0), (W - 1, H - 1), 70, 5)
    return r


def pulita(p, **k): return D.clean_page(cv2.cvtColor(p, cv2.COLOR_GRAY2BGR), DPI, holes=False, mode='gray', **k)


def inchiostro(p): return int((D._gray(p)[8:-8, 8:-8] < 128).sum())


blocco = testo(bianca(), 300, 450, 950, 1250)
for nome, p in (('testo', blocco), ('quadretti', quadretti()), ('scontrino', testo(bianca(), 500, 500, 760, 1200))):
    for a in (0, -3, 5, 8, 14, -21, 30, -34):
        for bordo in (False, True):
            g = pulita(gira(p, a, bordo))[1]['gradi']
            dice(f'{nome} a {a}°{", bordo del vetro scuro" if bordo else ""}', abs(g - a) <= 0.4, f'{g}')
for a in (14, -21, 30):
    s = gira(blocco, a, True); out, _ = pulita(s, clean=False)
    dice(f'testo a {a}°: stessa misura, tutto l\'inchiostro, niente bordo di traverso', out.shape[:2] == (H, W) and
         abs(inchiostro(out) / inchiostro(gira(blocco, a)) - 1) < 0.06, f'{out.shape[:2]} {inchiostro(out)} / {inchiostro(gira(blocco, a))}')
    out, inf = pulita(s, crop=True)
    dice(f'testo a {a}°, ritagliato', inf['ritagliata'] and abs(out.shape[1] - 720) < 60 and abs(out.shape[0] - 880) < 60, f'{out.shape[:2]}')
# A partial edge is too short to trigger full-side removal, but can dominate the crop.
for a in (-21, 21):
    scan = gira(blocco, a)
    cv2.line(scan, (80, H - 5), (W // 2, H - 5), 80, 4)
    out, info = pulita(scan, crop=True)
    dice(f'Partial glass edge at {a} degrees', info['ritagliata'] and
         abs(out.shape[1] - 720) < 60 and abs(out.shape[0] - 880) < 60, str(out.shape[:2]))

s = np.full((H, W), 250, np.uint8); testo(s, 60, 100, 1200, 1700); r = D.rotate(s, 21)
dice('pagina piena: gli angoli non si perdono', abs(inchiostro(r) / inchiostro(s) - 1) < 0.06)
r = D.straighten_big(s, DPI, 21.0, 250); dice('pagina piena: se non ci sta, la tela resta larga', r.shape[0] > H and r.shape[1] > W, f'{r.shape[:2]}')

# pagine DRITTE che possono ingannare: devono restare come sono
D0 = {}
D0['pagina piena'] = testo(bianca(), 150, 200, 1100, 1500)
p = testo(bianca(), 150, 200, 1100, 700); [cv2.line(p, (200 + i * 40, 800), (600 + i * 40, 1400), 40, 4) for i in range(12)]; D0['testo e disegno obliquo'] = p
q = bianca(); cv2.putText(q, 'BOZZA', (200, 950), cv2.FONT_HERSHEY_SIMPLEX, 9, 150, 40); D0['filigrana obliqua'] = np.minimum(D0['pagina piena'], gira(q, 30))
q = bianca(); cv2.putText(q, 'SCONTI', (150, 900), cv2.FONT_HERSHEY_SIMPLEX, 7, 30, 30); D0['titolo di traverso'] = gira(q, 20)
D0['titolo di traverso e righe dritte'] = testo(gira(q, 15), 350, 1350, 900, 1450)
q = bianca(); cv2.rectangle(q, (400, 650), (850, 1050), 30, 5); D0['riquadro di traverso'] = gira(q, 25)
p = bianca(); cv2.polylines(p, [np.int32([(300, 1200), (900, 1200), (300, 800)])], True, 30, 5); D0['triangolo'] = p
p = bianca(); cv2.polylines(p, [np.int32([(300 + i * 45, 1200 - i * 18 + rng.normal(0, 12)) for i in range(15)])], False, 30, 6); D0['curva in salita'] = p
p = bianca(); [cv2.putText(p, 'parola qui'[:3 + n % 8], (250 + n * 35, 450 + n * 40), cv2.FONT_HERSHEY_SIMPLEX, 1, 30, 2) for n in range(18)]; D0['elenco a scala'] = p
D0['bianca'] = bianca()
for n, p in D0.items():
    for bordo in (False, True):
        s = gira(p, 0, bordo); out, inf = pulita(s, clean=False)
        dice(f'dritta: {n}{", bordo scuro" if bordo else ""}', inf['gradi'] == 0 and np.array_equal(D._gray(out), s), f"{inf['gradi']}")


# (5.34) IL RETRO DI UNA CARTOLINA: poche righe scritte a mano, ognuna con la sua pendenza. Il cartoncino e' dritto: non si gira
def cartolina():
    """148 x 105 mm: la riga in mezzo, qualche riga a mano a sinistra, l'indirizzo a destra"""
    w, h = 874, 620; p = np.full((h, w), 246, np.uint8)
    if rng.random() < .6: cv2.line(p, (w // 2, 75), (w // 2, 558), 120, 1)
    for x0, y0, quante, base in ((44, .28, rng.integers(2, 6), rng.uniform(0, 4)), (481, .4, rng.integers(2, 5), rng.uniform(-1, 3))):
        for i in range(quante):
            x = xi = x0 + rng.uniform(0, 20); y = (y0 + .13 * i) * h; t = rng.uniform(9, 15); fine = x + rng.uniform(.2, .36) * w; s = np.tan(np.radians(base + rng.normal(0, 1.3)))
            while x < fine:
                n = int(rng.integers(2, 8)); X = x + np.arange(n * 6) / 6 * t * .8
                cv2.polylines(p, [np.int32(np.round(np.stack([X, y - (X - xi) * s - t / 2 + t / 2 * np.sin(np.arange(n * 6) * 1.05 + rng.normal(0, .25, n * 6)) + rng.normal(0, .6, n * 6)], 1) * 8))], False, 50, 2, cv2.LINE_AA, 3); x += n * t * .8 + t * .9
    return p


C = [cartolina() for _ in range(60)]; g = [D.skew_angle(p, DPI) for p in C]; dice('60 cartoline scritte a mano: girate per sbaglio al massimo 6 (prima erano la meta\')', sum(x != 0 for x in g) <= 6, f'{sum(x != 0 for x in g)}')
import types
def lettore(voti):
    """un lettore finto: voti = quanto si legge in ognuno dei quattro versi"""
    v = list(voti); box = np.float32([[0, 0], [9, 0], [9, 5], [0, 5]]); sys.modules['ocr'] = types.SimpleNamespace(available=lambda: True, _LOCK=__import__('threading').Lock(), _run=lambda im: [{'t': 'x' * v.pop(0), 'c': 1.0, 'box': box}])
    return D.read_lines(np.full((60, 90, 3), 255, np.uint8))[1]
dice('PDF: una pagina capovolta si gira', lettore((8, 5, 200, 3)) == 2); dice('PDF: due parole lette a fatica no', lettore((6, 4, 14, 9)) == 0); dice('PDF: due versi quasi uguali no', lettore((70, 4, 90, 9)) == 0)

s = gira(blocco, 21); dice('spento: non si tocca', np.array_equal(pulita(s, straighten=False, clean=False)[0], s))
print('\nTUTTO BENE' if not male else f'\n{male} MALE'); sys.exit(bool(male))
