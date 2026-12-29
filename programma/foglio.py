"""SCN - (5.34) ANIMAZIONE: il foglio vuoto da stampare, su cui disegnare i fotogrammi.

  disposizione  dove va ogni cosa sulla pagina, in millimetri dall'angolo in alto a sinistra
  pdf           il PDF, una pagina per foglio: linee e testo (Helvetica, che ogni lettore di PDF ha gia'), scritto a mano
  immagine      la stessa pagina in pixel: l'anteprima della finestra e le prove
Comanda chi il foglio lo deve riconoscere (griglia.py, registro.py): una crocetta a ogni angolo di ogni cella, larga e spessa come quelle del foglio di disegni che SCN
legge da sempre; fra due colonne le crocette sono in comune, fra due file c'e' lo spazio per i numeri. Il fotogramma e' la cella meno il margine che toglie SCN: e' lui che
ha la forma scelta, e crocette e numeri ne restano fuori. Qui non si legge e non si scrive nessun file."""
import math
import numpy as np, cv2

CARTE = {'A4': (210.0, 297.0), 'Letter': (215.9, 279.4)}         # millimetri, sempre in piedi, come il vetro dello scanner
FORME = {'1:1': (1, 1), '4:3': (4, 3), '3:4': (3, 4), '16:9': (16, 9), '9:16': (9, 16)}
COLONNE, RIGHE, FOGLI, NUMERO = 6, 8, 50, 9999                    # al massimo
BORDO = 10.0                     # millimetri: piu' vicino al bordo non si stampa niente
BRACCIO, SPESSORE = 1.7, .22     # millimetri: mezza crocetta e la sua linea
MARGINE = 2.15                   # millimetri fra i segni e il fotogramma: quelli che griglia.py toglie con queste crocette
SPAZIO = 4.8                     # millimetri fra due file di celle: ci stanno due crocette e i numeri
CORPO = 7.0                      # punti: le cifre sono alte 1,8 mm, meno della crocetta piu' piccola che SCN cerca
SOPRA, SOTTO = 16.0, BORDO + SPAZIO / 2 + 1.0                     # millimetri dal bordo della carta alla prima e all'ultima fila di crocette
NERO, GRIGIO = 0.0, .45          # 0 = nero, 1 = bianco
PT = 72 / 25.4
# Helvetica, solo i caratteri che servono qui: larghezza e riquadro dell'inchiostro (x0, y0, x1, y1 dalla linea di base), in millesimi del corpo
HELV = {' ': (278,), '%': (889, 29, -20, 859, 709), '(': (333, 73, -212, 291, 729), ')': (333, 38, -212, 256, 729), '0': (556, 43, -15, 507, 709), '1': (556, 102, 0, 347, 709),
        '2': (556, 34, 0, 511, 709), '3': (556, 32, -15, 506, 709), '4': (556, 28, 0, 520, 709), '5': (556, 35, -15, 513, 694), '6': (556, 43, -15, 513, 709), '7': (556, 46, 0, 520, 694),
        '8': (556, 37, -15, 513, 709), '9': (556, 38, -15, 509, 709), 'C': (722, 48, -18, 677, 747), 'N': (722, 76, 0, 646, 729), 'S': (667, 48, -18, 621, 747), 'a': (556, 42, -15, 535, 539),
        'c': (500, 31, -15, 477, 539), 'e': (556, 40, -15, 513, 539), 'f': (278, 18, 0, 258, 732), 'h': (556, 70, 0, 486, 729), 'i': (222, 60, 0, 164, 707), 'l': (222, 68, 0, 151, 729),
        'n': (556, 70, 0, 487, 539), 'o': (556, 36, -15, 510, 539), 'p': (556, 55, -218, 523, 539), 'r': (333, 70, 0, 321, 539), 's': (500, 34, -15, 459, 539), 't': (278, 14, -7, 254, 668),
        'u': (556, 65, -15, 482, 524), 'z': (500, 31, 0, 457, 524)}


def _largo(t): return sum(HELV[c][0] for c in t) / 1000 * CORPO / PT


def disposizione(carta='A4', colonne=3, righe=4, forma='1:1', fogli=1, primo=1):
    """tutto cio' che si stampa, in millimetri. ValueError = una scelta che non c'e'.
      celle       (x, y, larghezza, altezza) fra le sue quattro crocette, da sinistra a destra e poi giu'; fotogrammi: lo stesso, senza il margine
      croci       i centri delle crocette, tutte grandi 'braccio' e spesse 'spessore'
      campo, g    la stessa griglia come la dice griglia.trova
      testi       per ogni foglio: [(testo, x, y della linea di base, grigio)]"""
    intero = lambda v, su: type(v) is int and 1 <= v <= su
    if carta not in CARTE or forma not in FORME or not intero(colonne, COLONNE) or not intero(righe, RIGHE) or not intero(fogli, FOGLI) or not intero(primo, NUMERO): raise ValueError('foglio: scelta non valida')
    W, H = CARTE[carta]; c, r = colonne, righe; q = FORME[forma][0] / FORME[forma][1]; largo, alto = W - 2 * (BORDO + BRACCIO), H - SOPRA - SOTTO
    f = min(largo / c - 2 * MARGINE, q * ((alto + SPAZIO) / r - SPAZIO - 2 * MARGINE)); w, h = f + 2 * MARGINE, f / q + 2 * MARGINE                       # il fotogramma piu' grande che ci sta
    L, A = c * w, r * h + (r - 1) * SPAZIO; x0, y0 = (W - L) / 2, min(max(SOPRA, (H - A) / 2), H - SOTTO - A)                                             # al centro della pagina, se non tocca le scritte
    celle = [(x0 + i * w, y0 + j * (h + SPAZIO), w, h) for j in range(r) for i in range(c)]; n = c * r; cifre = max(2, len(str(primo + n * fogli - 1))); base = .355 * CORPO / PT     # .355: mezza altezza di una cifra
    def testi(k):
        o = [('SCN', BORDO, BORDO + 2 * base, NERO), (f'sheet {k + 1} of {fogli}', BORDO + _largo('SCN') + 4, BORDO + 2 * base, NERO)]; t = 'print at 100% (actual size)'; o.append((t, W - BORDO - _largo(t), BORDO + 2 * base, NERO))
        for i, (x, y, _, _) in enumerate(celle): t = str(primo + k * n + i).zfill(cifre); o.append((t, x + w / 2 - _largo(t) / 2, y + h + SPAZIO / 2 + base, GRIGIO))        # sotto la sua cella, in mezzo allo spazio
        return o
    return {'carta': carta, 'forma': forma, 'w': W, 'h': H, 'c': c, 'r': r, 'fogli': fogli, 'primo': primo, 'braccio': BRACCIO, 'spessore': SPESSORE, 'celle': celle,
            'fotogrammi': [(x + MARGINE, y + MARGINE, w - 2 * MARGINE, h - 2 * MARGINE) for x, y, _, _ in celle], 'croci': [(x0 + i * w, y0 + j * (h + SPAZIO) + k * h) for j in range(r) for k in (0, 1) for i in range(c + 1)],
            'campo': [x0, y0, L, A], 'g': {'c': c, 'r': r, 'gx': 0.0, 'gy': SPAZIO if r > 1 else 0.0, 'm': MARGINE, 'v': 'righe', 'a': 0.0}, 'testi': [testi(k) for k in range(fogli)]}


def _linee(d):
    """le crocette come rettangoli pieni: (x, y, larghezza, altezza)"""
    b, s = d['braccio'], d['spessore']
    for x, y in d['croci']: yield x - b, y - s / 2, 2 * b, s; yield x - s / 2, y - b, s, 2 * b


def pdf(d):
    """i byte del PDF: una pagina per foglio, grande come la carta. Chiede al lettore di non cambiare la scala (/PrintScaling /None)"""
    H = d['h']; o = {}; scrivi = lambda *v: ' '.join(f'{x:.4f}' for x in v)
    croci = '0 g\n' + '\n'.join(f'{scrivi(x * PT, (H - y - h) * PT, w * PT, h * PT)} re' for x, y, w, h in _linee(d)) + '\nf\n'
    o[1] = b'<< /Type /Catalog /Pages 2 0 R /ViewerPreferences << /PrintScaling /None >> >>'; o[3] = b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>'
    o[4] = f'<< /Title (SCN animation sheet {d["c"]}x{d["r"]} {d["carta"]}) /Producer (SCN) >>'.encode('ascii'); pagine = []
    for tt in d['testi']:
        s = croci + f'BT\n/F1 {CORPO:g} Tf\n' + ''.join('{:g} g 1 0 0 1 {} Tm ({}) Tj\n'.format(g, scrivi(x * PT, (H - y) * PT), t.replace('(', '\\(').replace(')', '\\)')) for t, x, y, g in tt) + 'ET\n'
        s = s.encode('ascii'); k = 5 + 2 * len(pagine); o[k] = b'<< /Length %d >>\nstream\n' % len(s) + s + b'endstream'; pagine.append(k + 1)
        o[k + 1] = f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {scrivi(d["w"] * PT, H * PT)}] /Resources << /Font << /F1 3 0 R >> >> /Contents {k} 0 R >>'.encode('ascii')
    o[2] = b'<< /Type /Pages /Count %d /Kids [%s] >>' % (len(pagine), b' '.join(b'%d 0 R' % p for p in pagine))
    b = bytearray(b'%PDF-1.6\n%\xe2\xe3\xcf\xd3\n'); dove = []
    for i in sorted(o): dove.append(len(b)); b += b'%d 0 obj\n' % i + o[i] + b'\nendobj\n'
    x = len(b); b += b'xref\n0 %d\n0000000000 65535 f \n' % (len(o) + 1) + b''.join(b'%010d 00000 n \n' % v for v in dove)
    return bytes(b + b'trailer\n<< /Size %d /Root 1 0 R /Info 4 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(o) + 1, x))


# gli stessi caratteri per immagine(): i tratti, in parti del riquadro dell'inchiostro. Due numeri = un punto; sei = un arco d'ellisse (da, a in gradi, x0, y0, x1, y1). Non sono
# quelli di Helvetica: hanno la stessa altezza, la stessa larghezza e lo stesso posto, tanto basta per l'anteprima, e non dipendono dai caratteri del computer
TONDO = (0, 360, 0, 0, 1, 1); ESSE = [[(-30, -270, .04, 0, .96, .5), (-90, 150, 0, .5, 1, 1)]]
TRATTI = {'0': [[TONDO]], '1': [[(0, .24), (.6, .17), (1, 0), (1, 1)]], '2': [[(-180, 30, 0, 0, 1, .56), (0, 1), (1, 1)]], '3': [[(-150, 90, 0, 0, .95, .47)], [(-90, 150, 0, .47, 1, 1)]], '4': [[(1, .7), (0, .7), (.75, 0), (.75, 1)]],
          '5': [[(.9, 0), (.2, 0), (.08, .5), (-140, 150, 0, .33, 1, 1)]], '6': [[(0, 360, 0, .38, 1, 1)], [(-180, -60, 0, 0, 1, 1.3)]], '7': [[(0, 0), (1, 0), (.35, 1)]], '8': [[(0, 360, .06, 0, .94, .46)], [(0, 360, 0, .46, 1, 1)]],
          '9': [[(0, 360, 0, 0, 1, .62)], [(0, 120, 0, -.3, 1, 1)]], 'S': ESSE, 's': ESSE, 'C': [[(40, 320, 0, 0, 1.1, 1)]], 'c': [[(45, 315, 0, 0, 1.1, 1)]], 'N': [[(0, 1), (0, 0), (1, 1), (1, 0)]], 'h': [[(0, 0), (0, 1)], [(-180, 0, 0, .27, 1, .75), (1, 1)]],
          'n': [[(0, 0), (0, 1)], [(-180, 0, 0, 0, 1, .7), (1, 1)]], 'e': [[(0, .48), (1, .48), (0, -310, 0, 0, 1, 1)]], 't': [[(.45, 0), (.45, .88), (1, 1)], [(0, .22), (1, .22)]], 'o': [[TONDO]], 'f': [[(1, 0), (.6, .03), (.45, .15), (.45, 1)], [(0, .28), (1, .28)]],
          'p': [[(0, 0), (0, 1)], [(0, 360, 0, 0, 1, .73)]], 'r': [[(0, 0), (0, 1)], [(0, .35), (.4, .05), (1, 0)]], 'i': [[(.5, .28), (.5, 1)], [(.5, 0), (.5, .02)]], 'l': [[(.5, 0), (.5, 1)]], 'u': [[(0, 0), (180, 0, 0, .3, 1, 1)], [(1, 0), (1, 1)]], 'z': [[(0, 0), (1, 0), (0, 1), (1, 1)]],
          'a': [[(-160, 0, .05, 0, .9, .6), (.9, 1)], [(0, 360, 0, .42, .9, 1)]], '%': [[(0, 360, 0, 0, .4, .5)], [(0, 360, .6, .5, 1, 1)], [(.75, 0), (.25, 1)]], '(': [[(1, 0), (.3, .2), (0, .5), (.3, .8), (1, 1)]], ')': [[(0, 0), (.7, .2), (1, .5), (.7, .8), (0, 1)]]}


def _tratto(L):
    """i punti di un tratto, con gli archi sciolti in tante corde"""
    for q in L:
        if len(q) == 2: yield q; continue
        a, b, x0, y0, x1, y1 = q
        for t in np.radians(np.linspace(a, b, 33)): yield (x0 + x1) / 2 + (x1 - x0) / 2 * math.cos(t), (y0 + y1) / 2 + (y1 - y0) / 2 * math.sin(t)


def immagine(d, foglio=0, dpi=150):
    """la pagina di un foglio (0 = il primo) in pixel, BGR a 8 bit, carta bianca: dove stanno i segni e' quello del PDF, con i bordi sfumati alla frazione di pixel"""
    k = dpi / 25.4; W, H = round(d['w'] * k), round(d['h'] * k); im = np.ones((H, W), np.float32)
    def copre(a, b, n): p0, p1 = max(0, math.floor(a)), min(n, math.ceil(b)); i = np.arange(p0, p1); return p0, p1, np.clip(np.minimum(i + 1, b) - np.maximum(i, a), 0, 1).astype(np.float32)
    for x, y, w, h in _linee(d): x0, x1, a = copre(x * k, (x + w) * k, W); y0, y1, b = copre(y * k, (y + h) * k, H); im[y0:y1, x0:x1] *= 1 - (1 - NERO) * b[:, None] * a
    z = CORPO / PT / 1000 * k
    for t, x, y, g in d['testi'][foglio]:
        x, y = x * k, y * k
        for c in t:
            if len(HELV[c]) > 1:
                _, a0, b0, a1, b1 = HELV[c]; x0, x1, y0, y1 = x + a0 * z, x + a1 * z, y - b1 * z, y - b0 * z; p, q = math.floor(x0), math.floor(y0); u, v = math.ceil(x1) - p, math.ceil(y1) - q; s = 8              # 8 volte piu' fitto, poi la media
                m = np.zeros((v * s, u * s), np.uint8); e = 84 * z / 2                                # e: mezza asta di Helvetica
                for L in TRATTI[c]: cv2.polylines(m, [np.int32([[((x0 - p + e + a * (x1 - x0 - 2 * e)) * s - .5) * 16, ((y0 - q + e + b * (y1 - y0 - 2 * e)) * s - .5) * 16] for a, b in _tratto(L)])], False, 255, max(1, round(2 * e * s)), cv2.LINE_AA, 4)
                im[q:q + v, p:p + u] *= 1 - (1 - g) * cv2.resize(m, (u, v), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
            x += HELV[c][0] * z
    return cv2.cvtColor(np.rint(im * 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)
