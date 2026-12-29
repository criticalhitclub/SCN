"""SCN - (5.34) ANIMAZIONE: tanti fotogrammi su un foglio solo.

Una griglia e' {'c': colonne, 'r': righe, 'gx' 'gy': lo spazio fra una cella e l'altra, 'm': il margine tolto a ogni cella, 'v': 'righe' (da sinistra a
destra, poi giu') o 'colonne' (dall'alto in basso, poi a destra), 'a': gradi, in senso orario}. Tutto in millimetri. Sta dentro un rettangolo [x, y, w, h]
del vetro, girato di 'a' attorno al suo centro; le celle sono tutte uguali.
  trova    cerca la griglia sul foglio, in ordine di fiducia: le crocette di registro (+), le righe dei riquadri stampati o tirati col righello, i disegni in
           fila. Solo conti sull'immagine, nessun modello. Se non e' chiara: niente, e il perche'
  posa     dov'e' il foglio in questa passata: le crocette (o le righe) di adesso contro quelle di quando la griglia e' stata messa ('rif'), cella per cella.
           Se non ci sono vale l'angolo dei bordi della carta (dritto.py), se e' sicuro; se no la griglia resta dov'e'
  taglia   una cella, dritta, con un ricampionamento solo (nessuno se il foglio e' dritto e i pixel sono quelli)
Qui non si legge e non si scrive nessun file."""
import math
import numpy as np, cv2

DPI = 150.0                      # le crocette si cercano a questa misura
BRACCIO = (2.0, 9.0)             # millimetri: quanto puo' essere larga una crocetta
STORTO = 10.0                    # gradi: un foglio piu' girato di cosi' non e' stato appoggiato per farne una griglia
LATO_MIN = 5.0                   # millimetri: una cella piu' piccola non e' un fotogramma
MAX_LATO, MAX_CELLE = 20, 200    # colonne o righe; celle in un foglio
# (5.34) le righe dei riquadri
DPI_RIGHE = 120.0                # si cercano a questa misura
TRATTO_MIN = 5.0                 # millimetri: un pezzo di riga piu' corto non conta
SPESSA = 2.0                     # millimetri: una riga piu' spessa di cosi' e' una striscia, non un bordo
LATO_VISTO, LATI_VISTI = .5, .8  # quanta parte di ogni lato di ogni cella si deve vedere; e in media su tutto il foglio
# (5.34) i disegni in fila
DPI_DISEGNI = 50.0
SEGNO, OMBRA = 36, 13            # livelli sotto la carta: da qui e' inchiostro; da qui non e' piu' carta
COPERCHIO = 14                   # quanto puo' variare il coperchio attorno al foglio, in livelli
CARTA_MIN, MEZZI_MAX = .35, .12  # quanta carta pulita ci vuole; quanti mezzi toni al massimo: una fotografia ne e' piena
DISEGNO_MIN, SOTTILE = 5.0, 3.5  # millimetri: un segno piu' piccolo o piu' sottile e' un numero, una parola stampata o polvere...
VICINO = 3.0                     # ...a meno che non stia cosi' vicino a un disegno
PASSO_MIN = 15.0                 # millimetri fra un disegno e il prossimo: piu' fitti sono righe di scrittura
STACCO_MIN, STACCHI = 1.5, .5    # millimetri di carta fra due file; il vuoto dentro un disegno e' meno di meta' di quello fra le file
FUORI, FUORI_4 = .1, .04         # parti del passo: quanto un disegno puo' stare lontano dal suo posto; quando le celle sono solo 2 x 2, e in fila sola
DISEGNI_MIN = 4                  # con meno non si puo' dire che il passo e' uguale
GRANDI, GRANDI_4 = 3.0, 1.6      # quante volte un disegno puo' essere piu' grande o piu' piccolo degli altri; quando le celle sono 2 x 2 o in fila sola
LUNGO = 4.0                      # quante volte piu' largo che alto (di piu': una riga scritta)
PIENO = .88                      # un rettangolo pieno e' una stampa appoggiata, non un disegno


# ---------------------------------------------------------------- i conti della griglia
def passo(campo, g):
    """la cella senza margine -> (larghezza, altezza) in millimetri"""
    return (campo[2] - (g['c'] - 1) * g['gx']) / g['c'], (campo[3] - (g['r'] - 1) * g['gy']) / g['r']


def cella(campo, g):
    """la cella com'e' tagliata, col margine -> (larghezza, altezza) in millimetri"""
    w, h = passo(campo, g); return w - 2 * g['m'], h - 2 * g['m']


def ordine(g):
    """(colonna, riga) nell'ordine in cui diventano fotogrammi"""
    if g['v'] == 'colonne': return [(i, j) for i in range(g['c']) for j in range(g['r'])]
    return [(i, j) for j in range(g['r']) for i in range(g['c'])]


def _gira(p, a):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a)); return np.asarray(p, float) @ np.array([[c, s], [-s, c]])


def centri(campo, g):
    """i centri delle celle sul vetro (millimetri), nell'ordine"""
    w, h = passo(campo, g); x, y, W, H = campo
    p = [(i * (w + g['gx']) + w / 2 - W / 2, j * (h + g['gy']) + h / 2 - H / 2) for i, j in ordine(g)]
    return _gira(p, g['a']) + [x + W / 2, y + H / 2]


def dentro(campo, V):
    """il rettangolo tenuto dentro il vetro, libero nelle proporzioni"""
    x, y, w, h = campo; w, h = min(w, V[0]), min(h, V[1]); return [max(0., min(V[0] - w, x)), max(0., min(V[1] - h, y)), w, h]


def carta(bgr):
    """il colore della carta di un foglio: il piu' diffuso"""
    z = max(1, max(bgr.shape[:2]) // 600); s = bgr[::z, ::z]; y = cv2.cvtColor(np.ascontiguousarray(s), cv2.COLOR_BGR2GRAY); l = int(np.convolve(np.bincount(y.ravel(), minlength=256), [1] * 7, 'same').argmax()); return np.median(s[np.abs(y.astype(int) - l) <= 3], 0)


def vuota(b, dpi, foglio):
    """una cella senza niente disegnato? Solo se e' carta e basta, dello stesso colore del foglio: nel dubbio no. Un puntino di penna (mezzo millimetro) o una riga a matita appena visibile
    sono un disegno; la grana, la polvere e l'ombra larga del coperchio no"""
    k = dpi / 25.4; q = b[:max(1, b.shape[0]), :max(1, b.shape[1])].astype(np.float32); largo = cv2.GaussianBlur(q, (0, 0), 3 * k)[::4, ::4]
    if np.abs(np.median(q, (0, 1)) - foglio).max() > 12 or np.ptp(largo, (0, 1)).max() > 14: return False
    d = np.abs(cv2.GaussianBlur(q, (0, 0), .12 * k) - cv2.GaussianBlur(q, (0, 0), 4 * k)).max(2)
    for soglia, lungo in ((22, .45), (9, 1.6)):
        S = cv2.connectedComponentsWithStats((d > soglia).astype(np.uint8), connectivity=8)[2][1:]
        if len(S) and np.maximum(S[:, 2], S[:, 3]).max() >= lungo * k: return False
    return True


def stringi(campo, g, px):
    """le celle prendono le proporzioni di px: il passo resta, si stringono attorno al loro centro e lo spazio fra loro cresce -> (campo, griglia)"""
    w, h = cella(campo, g); r = px[0] / px[1]; nw, nh = (h * r, h) if w / h > r else (w, w / r); dw, dh = w - nw, h - nh; x, y, W, H = campo
    return [x + dw / 2, y + dh / 2, W - dw, H - dh], dict(g, gx=g['gx'] + dw, gy=g['gy'] + dh)


# ---------------------------------------------------------------- le crocette
def _crocette(bgr, dpi):
    """le crocette di registro -> [(x, y, gradi, braccio)] in millimetri"""
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr; f = DPI / dpi
    if abs(f - 1) > .02: g = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
    else: f = 1.0
    fx, fy = g.shape[1] / bgr.shape[1], g.shape[0] / bgr.shape[0]; mm = DPI / 25.4
    d = cv2.blur(cv2.dilate(g, np.ones((25, 25), np.uint8)), (25, 25)).astype(np.float32) - g                    # quanto e' piu' scuro della carta li' attorno
    n, L, S, _ = cv2.connectedComponentsWithStats((d > 45).astype(np.uint8), connectivity=8); out = []; H, W = g.shape
    lo, hi = BRACCIO[0] * mm, BRACCIO[1] * mm
    for i in range(1, n):
        x, y, w, h, a = S[i]
        if not (lo <= w <= hi and lo <= h <= hi and .7 <= w / h <= 1.43 and a <= .45 * w * h): continue
        m = L[y:y + h, x:x + w] == i; p = np.where(m, d[y:y + h, x:x + w], 0); cx, cy = float(p.sum(0).argmax()), float(p.sum(1).argmax()); b = max(1.5, .22 * mm)
        if not (.3 * w <= cx <= .7 * w and .3 * h <= cy <= .7 * h): continue
        X, Y = np.meshgrid(np.arange(w, dtype=float), np.arange(h, dtype=float)); u = v = 0.0; buona = True
        for _ in range(3):                                        # le due righe, rifatte sui loro punti: y = cy + u (x - cx), x = cx + v (y - cy)
            for asse in (0, 1):
                s, t = (X - cx, Y - cy) if asse == 0 else (Y - cy, X - cx); k = u if asse == 0 else v
                q = m & (np.abs(t - k * s) <= b) & (np.abs(s) > 1.5 * b); z = p[q]
                if q.sum() < 6 or np.ptp(s[q]) < .6 * (w if asse == 0 else h): buona = False; break
                k, c0 = np.polyfit(s[q], t[q], 1, w=np.sqrt(z))
                if asse == 0: u = float(k); cy += float(c0)
                else: v = float(k); cx += float(c0)
            if not buona: break
        if not buona or abs(math.degrees(math.atan(u) + math.atan(v))) > 7: continue                                # non sono in squadra
        riga = np.abs(Y - cy - u * (X - cx)) <= b + .5; colonna = np.abs(X - cx - v * (Y - cy)) <= b + .5
        if p[riga | colonna].sum() < .93 * p.sum(): continue                                                       # c'e' altro: una lettera, una stella
        braccia = [cx + .5, w - .5 - cx, cy + .5, h - .5 - cy]
        if min(braccia) < .68 * max(braccia): continue
        out.append(((x + cx + .5) / fx / dpi * 25.4, (y + cy + .5) / fy / dpi * 25.4, math.degrees(math.atan(u) - math.atan(v)) / 2, max(braccia) / mm))
    return out


def _gruppi(v, stacco):
    """i valori vicini insieme -> (a quale gruppo sta ognuno, i centri)"""
    o = np.argsort(v); k = np.zeros(len(v), int); n = 0
    for a, b in zip(o[:-1], o[1:]):
        if v[b] - v[a] > stacco: n += 1
        k[b] = n
    return k, np.array([np.median(v[k == i]) for i in range(n + 1)])


def _righe(q, spazio=.6):
    """le righe di crocette su un asse -> (celle, lato, spazio, indici delle righe di ogni cella) o None. Una riga in comune fra due celle, o due righe
    con uno spazio in mezzo"""
    d = np.diff(q); tol = lambda m: 1.2 + .015 * m
    if len(d) and np.abs(d - d.mean()).max() <= tol(d.mean()): return len(d), float(d.mean()), 0.0, [(i, i + 1) for i in range(len(d))]
    if len(q) >= 4 and len(q) % 2 == 0:
        a, b = d[0::2], d[1::2]
        if np.abs(a - a.mean()).max() <= tol(a.mean()) and np.abs(b - b.mean()).max() <= tol(b.mean()) and b.mean() < spazio * a.mean():
            return len(a), float(a.mean()), float(b.mean()), [(2 * i, 2 * i + 1) for i in range(len(a))]
    return None


def _rigido(P, Q):
    """la rotazione e lo spostamento che portano P su Q -> (gradi, centro di P, centro di Q)"""
    p, q = P.mean(0), Q.mean(0); a, b = P - p, Q - q
    return math.degrees(math.atan2((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum(), (a * b).sum())), p, q


def _nodi(campo, g):
    """dove dovrebbero stare le crocette di una griglia: {(colonna, riga, angolo): (x, y)}, angolo 0..3"""
    w, h = passo(campo, g); x, y, W, H = campo; k = []; p = []
    for i in range(g['c']):
        for j in range(g['r']):
            for t in range(4): k.append((i, j, t)); p.append((i * (w + g['gx']) + (t % 2) * w - W / 2, j * (h + g['gy']) + (t // 2) * h - H / 2))
    return dict(zip(k, _gira(p, g['a']) + [x + W / 2, y + H / 2]))


def _da_croci(bgr, dpi):
    """la griglia delle crocette di registro -> come trova"""
    C = _crocette(bgr, dpi)
    if len(C) < 6: return {'perche': f'{len(C)} crocette: troppo poche'}
    b = np.array([c[3] for c in C]); C = [c for c in C if abs(c[3] - np.median(b)) <= .25 * np.median(b)]; P = np.array([c[:2] for c in C]); a = float(np.median([c[2] for c in C]))
    # l'angolo del foglio: quello delle crocette, poi quello delle righe che fanno insieme
    D = (P[None] - P[:, None])[np.triu_indices(len(P), 1)]; lun = np.hypot(*D.T); t = (np.degrees(np.arctan2(D[:, 1], D[:, 0])) + 45) % 90 - 45
    for largo in (1.5, .8):
        ok = (lun > 15) & (np.abs(t - a) < largo)
        if ok.sum() >= 3: o = np.argsort(t[ok]); s = np.cumsum(lun[ok][o]); a = float(t[ok][o][np.searchsorted(s, s[-1] / 2)])
    if abs(a) > STORTO: return {'perche': f'{len(C)} crocette, ma girate di {a:.1f} gradi'}
    Q = _gira(P, -a); vivi = np.ones(len(Q), bool)
    for _ in range(3):                                               # via le righe con poche crocette: un segno del disegno non fa una riga
        kx, X = _gruppi(Q[vivi, 0], 2.2); ky, Y = _gruppi(Q[vivi, 1], 2.2); nx, ny = np.bincount(kx, minlength=len(X)), np.bincount(ky, minlength=len(Y))
        male = (nx[kx] < .5 * len(Y)) | (ny[ky] < .5 * len(X))
        if not male.any(): break
        vivi[np.flatnonzero(vivi)[male]] = False
        if vivi.sum() < 6: return {'perche': f'{len(C)} crocette, sparse: non fanno una griglia'}
    if len(X) < 2 or len(Y) < 2: return {'perche': f'{len(C)} crocette in fila: non fanno una griglia'}
    if len({*zip(kx, ky)}) != len(kx) or len(kx) < .9 * len(X) * len(Y): return {'perche': f'{len(C)} crocette su {len(X)} x {len(Y)} incroci: ne mancano troppe'}
    rx, ry = _righe(X), _righe(Y)
    if not rx or not ry: return {'perche': f'{len(C)} crocette su {len(X)} x {len(Y)} incroci: non sono a distanze uguali'}
    c, w, gx, ix = rx; r, h, gy, iy = ry
    if c * r < 2 or c > MAX_LATO or r > MAX_LATO or c * r > MAX_CELLE or min(w, h) < 2 * LATO_MIN: return {'perche': f'una griglia di {c} x {r} celle di {w:.0f} x {h:.0f} mm: no'}
    dove = {(i, j): p for i, j, p in zip(kx, ky, P[vivi])}; nodi = {}
    for i in range(c):
        for j in range(r):
            for t in range(4):
                p = dove.get((ix[i][t % 2], iy[j][t // 2]))
                if p is not None: nodi[i, j, t] = p
    W, H = c * w + (c - 1) * gx, r * h + (r - 1) * gy; m = round(float(np.percentile([c_[3] for c_ in C], 90)) + .35, 2)       # il margine: mezza crocetta e un filo di carta
    g = {'c': c, 'r': r, 'gx': round(gx, 3), 'gy': round(gy, 3), 'm': m, 'v': 'righe', 'a': 0.0}; N = _nodi([0, 0, W, H], g); K = list(nodi)
    ang, p, q = _rigido(np.array([N[k] for k in K]), np.array([nodi[k] for k in K])); x, y = q + _gira(np.array([W / 2, H / 2]) - p, ang)
    g['a'] = round(ang, 3); campo = [round(float(v), 3) for v in (x - W / 2, y - H / 2, W, H)]
    N = _nodi(campo, g); fuori = max(float(np.hypot(*(N[k] - nodi[k]))) for k in K)
    if fuori > 2.5: return {'perche': f'{len(C)} crocette, ma fuori posto fino a {fuori:.1f} mm'}
    if min(cella(campo, g)) < LATO_MIN: return {'perche': 'celle troppo piccole'}
    g['rif'] = {'campo': list(campo), 'gx': g['gx'], 'gy': g['gy'], 'a': g['a']}
    return {'campo': campo, 'g': g, 'nodi': nodi, 'perche': '', 'n': len(K), 'fuori': fuori, 'come': 'croci'}


# ---------------------------------------------------------------- (5.34) le righe dei riquadri
def _piccola(bgr, dpi, a):
    """l'immagine a non piu' di 'a' punti per pollice -> (immagine, pixel per millimetro in x, in y)"""
    f = a / dpi; h, w = bgr.shape[:2]; s = cv2.resize(bgr, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA) if f < .98 else bgr
    return s, s.shape[1] / w * dpi / 25.4, s.shape[0] / h * dpi / 25.4


def _coperto(a, b, da, su):
    """quanta parte di da..su e' coperta dai tratti a..b"""
    a, b = np.clip(a, da, su), np.clip(b, da, su); v = b > a; fine = da; tot = 0.0
    for x, y in sorted(zip(a[v], b[v])): tot += max(0., y - max(x, fine)); fine = max(fine, y)
    return tot / (su - da)


def _da_righe(bgr, dpi):
    """la griglia dei riquadri: righe scure e sottili che fanno celle uguali, attaccate o con uno spazio in mezzo -> come trova. Una riga ha due bordi, uno per
    parte: l'orlo di una stampa o di una macchia ne ha uno solo e non conta"""
    s, kx, ky = _piccola(bgr, dpi, DPI_RIGHE); s = cv2.cvtColor(s, cv2.COLOR_BGR2GRAY) if s.ndim == 3 else s
    if min(s.shape) < 60: return {'perche': 'immagine troppo piccola'}
    t = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD).detect(s)[0]
    if t is None: return {'perche': 'nessuna riga'}
    t = (t.reshape(-1, 4) + .5) / (kx, ky, kx, ky); d = t[:, 2:] - t[:, :2]; lun = np.hypot(*d.T); q = lun >= TRATTO_MIN; t, d, lun = t[q], d[q], lun[q]
    ang = (np.degrees(np.arctan2(d[:, 1], d[:, 0])) + 45) % 90 - 45; q = np.abs(ang) <= STORTO + 1
    if q.sum() < 6: return {'perche': 'nessuna riga'}
    I = np.histogram(ang[q], np.arange(-STORTO - 1, STORTO + 1.01, .25), weights=lun[q])[0]; a = -STORTO - .875 + .25 * int(np.convolve(I, [1, 1, 1], 'same').argmax())
    for largo in (1.0, .6): v = np.abs(ang - a) < largo; o = np.argsort(ang[v]); z = np.cumsum(lun[v][o]); a = float(ang[v][o][np.searchsorted(z, z[-1] / 2)]) if len(z) else a
    if abs(a) > STORTO: return {'perche': f'righe girate di {a:.1f} gradi'}
    q = np.abs(ang - a) < 1.5; A, B = _gira(t[q, :2], -a), _gira(t[q, 2:], -a); L = lun[q]; oriz = np.abs(B - A)[:, 0] > np.abs(B - A)[:, 1]; T = []; assi = []
    for x in (0, 1):                                                 # x = 0: le righe verticali, che dividono le colonne; 1: le orizzontali
        v = oriz == bool(x); p, r = A[v], B[v]; o = 1 - x; verso = np.sign(r[:, o] - p[:, o]) * (1 if x else -1)      # verso: il bordo dove comincia lo scuro (+) o dove finisce (-)
        u = dict(p=(p[:, x] + r[:, x]) / 2, a=np.minimum(p[:, o], r[:, o]), b=np.maximum(p[:, o], r[:, o]), v=verso, k=(r[:, x] - p[:, x]) / (r[:, o] - p[:, o])); T.append(u)
        if len(u['p']) < 2: return {'perche': 'righe in un verso solo'}
        k, _ = _gruppi(u['p'], .8); da, su = u['a'].min(), u['b'].max(); C = []
        for i in range(k.max() + 1):
            e, f = ((k == i) & (u['v'] == w) for w in (1, -1))
            if not e.any() or not f.any(): continue
            pe, pf = (float(np.average(u['p'][w], weights=u['b'][w] - u['a'][w])) for w in (e, f))
            if 0 < pf - pe <= SPESSA: C.append(((pe + pf) / 2, min(_coperto(u['a'][w], u['b'][w], da, su) for w in (e, f)), pf - pe))
        C = [c for c in C if c[1] >= .5 * max(c[1] for c in C)]; assi.append(C)
    X, Y = (np.array([c[0] for c in C]) for C in assi)
    if len(X) < 2 or len(Y) < 2: return {'perche': f'{len(X)} righe verticali e {len(Y)} orizzontali: non fanno riquadri'}
    rx, ry = _righe(X, .9), _righe(Y, .9)
    if not rx or not ry: return {'perche': f'{len(X)} righe verticali e {len(Y)} orizzontali: non sono a distanze uguali'}
    c, w, gx, ix = rx; r, h, gy, iy = ry
    if c * r < 2 or c > MAX_LATO or r > MAX_LATO or c * r > MAX_CELLE or min(w, h) < 2 * LATO_MIN: return {'perche': f'riquadri: {c} x {r} di {w:.0f} x {h:.0f} mm: no'}
    def lato(x, dove, da, su):                                       # un lato di una cella -> (quanto se ne vede, dov'e' davvero)
        u = T[x]; vis = []; pos = []
        for z in (1, -1):
            q = (u['v'] == z) & (np.abs(u['p'] - dove) <= SPESSA / 2 + 1.2) & (u['b'] > da) & (u['a'] < su); e, f = np.maximum(u['a'][q], da), np.minimum(u['b'][q], su)
            if not q.any(): return 0., dove
            vis.append(_coperto(e, f, da, su)); pos.append(np.average(u['p'][q] + u['k'][q] * ((e + f) / 2 - (u['a'][q] + u['b'][q]) / 2), weights=f - e))
        return min(vis), float(sum(pos) / 2)
    visti = []; nodi = {}
    for i in range(c):
        for j in range(r):
            x0, x1, y0, y1 = X[ix[i][0]], X[ix[i][1]], Y[iy[j][0]], Y[iy[j][1]]; S = [lato(0, x0, y0, y1), lato(0, x1, y0, y1), lato(1, y0, x0, x1), lato(1, y1, x0, x1)]; visti += [z[0] for z in S]
            for k in range(4): nodi[i, j, k] = _gira(np.array([S[k % 2][1], S[2 + k // 2][1]]), a)
    if min(visti) < LATO_VISTO or np.mean(visti) < LATI_VISTI: return {'perche': f'{len(X)} righe verticali e {len(Y)} orizzontali, ma i riquadri non sono chiusi (un lato si vede al {100 * min(visti):.0f}%)'}
    W, H = c * w + (c - 1) * gx, r * h + (r - 1) * gy; g = {'c': c, 'r': r, 'gx': round(gx, 3), 'gy': round(gy, 3), 'm': 0.0, 'v': 'righe', 'a': 0.0}; N = _nodi([0, 0, W, H], g); K = list(nodi)
    a, p, q = _rigido(np.array([N[k] for k in K]), np.array([nodi[k] for k in K])); x, y = q + _gira(np.array([W / 2, H / 2]) - p, a); g['a'] = round(a, 3)
    campo = [round(float(v), 3) for v in (x - W / 2, y - H / 2, W, H)]; N = _nodi(campo, g); E = np.array([N[k] - nodi[k] for k in K]); fuori = float(np.hypot(*E.T).max())
    if fuori > 2.5: return {'perche': f'riquadri {c} x {r}, ma fuori posto fino a {fuori:.1f} mm'}
    g['m'] = round(max(z[2] for C in assi for z in C) / 2 + float(np.abs(E).max()) + .4, 2)        # il margine: mezza riga, quanto le celle sono fuori squadra e un filo di carta
    if min(cella(campo, g)) < LATO_MIN: return {'perche': 'riquadri troppo piccoli'}
    g['rif'] = {'campo': list(campo), 'gx': g['gx'], 'gy': g['gy'], 'a': g['a']}
    return {'campo': campo, 'g': g, 'nodi': nodi, 'perche': '', 'n': len(K), 'fuori': fuori, 'come': 'righe'}


# ---------------------------------------------------------------- (5.34) i disegni in fila
def _file(v):
    """le file di disegni su un asse, dai vuoti fra i punti v -> [i tagli in mezzo ai vuoti], uno per ogni modo di leggerle che regge. Un vuoto molto piu' piccolo
    degli altri sta dentro un disegno"""
    v = np.sort(v); d = np.diff(v); i = np.flatnonzero(d >= STACCO_MIN); i = i[np.argsort(-d[i])]; b = d[i]; t = (v[i] + v[i + 1]) / 2
    return [np.sort(t[:n]) for n in range(min(1, len(b)), len(b) + 1) if n == len(b) or b[n] <= STACCHI * b[n - 1]]


def _reticolo(i, j, C, c, r):
    """i centri dei disegni -> (x0, y0, passo x, passo y, gradi, errore dei gradi, scarti). Un angolo solo per le righe e per le colonne"""
    n = len(i); u, o = np.ones(n), np.zeros(n); px = py = 1.0; th = 0.0
    sx = np.polyfit(i, C[:, 0], 1)[0] if c > 1 else 0.; sy = np.polyfit(j, C[:, 1], 1)[0] if r > 1 else 0.; px, py = sx, sy
    M = np.r_[np.c_[u, o, i, o, -j * py], np.c_[o, u, o, j, i * px]]; y = np.r_[C[:, 0], C[:, 1]]; z, *_ = np.linalg.lstsq(M, y, rcond=None); e = y - M @ z
    err = math.sqrt((e ** 2).sum() / max(1, 2 * n - 3 - (c > 1) - (r > 1)) * np.linalg.pinv(M.T @ M)[4, 4]); return z[0], z[1], z[2], z[3], math.degrees(z[4]), math.degrees(err), e.reshape(2, n).T


def _leggi_file(P, a):
    """i punti dei disegni, con il foglio girato di a gradi -> [(colonne, righe, a quale cella sta ogni punto)] che stanno in piedi: ogni cella ha un disegno (possono
    mancare gli ultimi, se ci sono almeno due righe piene)"""
    Q = _gira(P, -a); out = []; fx, fy = _file(Q[:, 0]), _file(Q[:, 1])
    for tx in fx:
        for ty in fy:
            c, r = len(tx) + 1, len(ty) + 1
            if c * r < DISEGNI_MIN or c > MAX_LATO or r > MAX_LATO or c * r > MAX_CELLE: continue
            k = np.searchsorted(ty, Q[:, 1]) * c + np.searchsorted(tx, Q[:, 0]); pieno = np.bincount(k, minlength=c * r) > 0; n = int(pieno.sum())
            if pieno[:n].all() and (n == c * r or r > 2 and n > c * (r - 1)): out.append((c, r, k))
    return out


def _regola(P, a, c, r, k):
    """i disegni nelle celle k: sono grandi uguali e a passo uguale? -> (dizionario del reticolo, '') o (None, il perche')"""
    Q = _gira(P, -a); n = int(k.max()) + 1; lo, hi = np.full((n, 2), 1e9), np.full((n, 2), -1e9); np.minimum.at(lo, k, Q); np.maximum.at(hi, k, Q); D = np.maximum(hi - lo, .5); j, i = np.divmod(np.arange(n), c)
    m = np.median(D, 0); x0, y0, px, py, th, err, e = _reticolo(i, j, (lo + hi) / 2, c, r); px, py = px if c > 1 else 1.6 * D[:, 0].max(), py if r > 1 else 1.6 * D[:, 1].max(); tol = FUORI_4 if min(c, r) == 1 or c * r == 4 else FUORI
    if min(px, py) < PASSO_MIN: return None, f'segni {c} x {r} ogni {min(px, py):.0f} mm: troppo fitti, e\' scrittura'
    if m[0] > LUNGO * m[1] or m[1] > LUNGO * m[0]: return None, 'segni lunghi e stretti: righe, non disegni'
    z = np.sqrt(D.prod(1) / m.prod()); gr = GRANDI_4 if tol == FUORI_4 else GRANDI
    if z.max() > gr or z.min() * gr < 1: return None, f'segni {c} x {r} di grandezze troppo diverse'
    f = float((np.abs(e) / (px, py)).max())
    if f > tol: return None, f'disegni {c} x {r} ma non a passo uguale (fuori posto fino al {100 * f:.0f}% del passo)'
    return {'c': c, 'r': r, 'px': px, 'py': py, 'th': th, 'err': err, 'fuori': f, 'x0': x0, 'y0': y0, 'i': i, 'j': j}, ''


def _foglio(s, dpi):
    """i gradi del foglio dai bordi della carta, solo se sono sicuri: tutti e quattro, a due a due d'accordo (e' il caso 'alta' di dritto.misura che non chiede di
    leggere il contenuto, che costa); se no None"""
    import dritto
    if min(s.shape[:2]) < 100: return None
    L = {x[0]: x for x in dritto.bordi(s, dpi)}
    if len(L) < 4 or max(abs(L[a][1] - L[b][1]) for a, b in (('top', 'bottom'), ('left', 'right'))) > dritto.ACCORDO: return None
    a = float(np.average([x[1] for x in L.values()], weights=[x[2] for x in L.values()])); return None if max(abs(x[1] - a) for x in L.values()) > 2 * dritto.ACCORDO or abs(a) > STORTO else 0.0 if abs(a) < dritto.MIN else a


def _da_disegni(bgr, dpi):
    """la griglia dei disegni: segni d'inchiostro su carta chiara, uno per cella, in file a passo uguale -> come trova. Le celle sono tutte uguali, col taglio in
    mezzo alla carta fra un disegno e l'altro"""
    s, kx, ky = _piccola(bgr, dpi, DPI_DISEGNI); s = s if s.ndim == 3 else cv2.cvtColor(s, cv2.COLOR_GRAY2BGR); H, W = s.shape[:2]; V = (W / kx, H / ky); k = (kx + ky) / 2
    if min(H, W) < 40: return {'perche': 'immagine troppo piccola'}
    y = cv2.cvtColor(s, cv2.COLOR_BGR2GRAY); I = np.convolve(np.bincount(y.ravel(), minlength=256), [1] * 7, 'same')
    l = int(max(v for v in range(256) if I[v] == I[max(0, v - 6):v + 7].max() and I[v] >= max(.12 * H * W, .3 * I.max())) if I.max() >= .12 * H * W else 0)      # la carta: il colore piu' chiaro fra quelli diffusi (un coperchio grigio non lo e')
    if l < 170: return {'perche': 'non e\' carta chiara'}
    carta = np.median(s[np.abs(y.astype(int) - l) <= 3], 0); d = carta - s.astype(np.float32); giu = d.max(2); tinta = np.abs(d).max(2)
    m = (giu > SEGNO).astype(np.uint8); n, E, S, _ = cv2.connectedComponentsWithStats(m, connectivity=8); x0, y0, x1, y1 = S[:, 0], S[:, 1], S[:, 0] + S[:, 2], S[:, 1] + S[:, 3]; b = max(1, round(k))
    lembo = (x0 <= b) | (y0 <= b) | (x1 >= W - b) | (y1 >= H - b); lembo[0] = True
    for i in np.flatnonzero(~lembo & (np.maximum(S[:, 2], S[:, 3]) > 60 * k)):                                          # l'orlo di un foglio piu' piccolo del vetro, o una cornice intorno a tutto
        q = np.argwhere(E[y0[i]:y1[i], x0[i]:x1[i]] == i)[:, ::-1].astype(np.float32); lembo[i] = min(cv2.minAreaRect(q)[1]) < SOTTILE * k or S[i, 2] * S[i, 3] > .5 * W * H and S[i, 4] < .06 * S[i, 2] * S[i, 3]
    m[lembo[E]] = 0                     # quello che tocca il bordo della scansione e' il coperchio, un'ombra o l'orlo del foglio
    fuori = np.zeros((H, W), bool)                                   # il coperchio attorno a un foglio piu' piccolo: tocca il bordo ed e' di un colore solo
    for q in (tinta > OMBRA) & (giu <= SEGNO), giu > SEGNO:
        _, E2, S2, _ = cv2.connectedComponentsWithStats(q.astype(np.uint8), connectivity=4)
        for i in range(1, len(S2)):
            x, z, w, h, n = S2[i]
            if n > .02 * W * H and (x <= b or z <= b or x + w >= W - b or z + h >= H - b): q = E2 == i; fuori |= q & (np.ptp(np.percentile(y[q], (5, 95))) <= COPERCHIO)
    resto = ~fuori & ~(cv2.dilate((giu > SEGNO).astype(np.uint8), np.ones((2 * b + 1,) * 2, np.uint8)) > 0); puliti = float((tinta <= OMBRA).sum() / max(1, (~fuori).sum())); mezzi = float((resto & (tinta > OMBRA)).mean())
    if puliti < CARTA_MIN or mezzi > MEZZI_MAX: return {'perche': f'non e\' inchiostro su carta (carta pulita {100 * puliti:.0f}%, mezzi toni {100 * mezzi:.0f}%)'}
    seme = ~lembo & (np.maximum(S[:, 2], S[:, 3]) >= DISEGNO_MIN * k) & (np.minimum(S[:, 2], S[:, 3]) >= SOTTILE * k); nc = int(seme.sum())
    if nc < DISEGNI_MIN: return {'perche': f'{nc} disegni: troppo pochi'}
    z = max(3, int(round(VICINO * k)) | 1); G = cv2.connectedComponents(cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (z, z))), connectivity=8)[1]; buoni = np.zeros(G.max() + 1, bool); buoni[np.unique(G[seme[E]])] = True; buoni[0] = False
    dis = ((m > 0) & buoni[G]).astype(np.uint8); altro = ~lembo & (S[:, 4] >= .25 * k * k); altro[np.unique(E[dis > 0])] = False
    # un rettangolo pieno e' una stampa o una fotografia appoggiata: di quelle che si vedono, conta anche il margine chiaro
    pieni = 0; tinte = cv2.morphologyEx((tinta > OMBRA).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)); cc = cv2.findContours(tinte, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]; grandi = 0
    for q in cc:
        (_, (w, h), _) = cv2.minAreaRect(q)
        if min(w, h) < 2 * DISEGNO_MIN * k: continue
        x, y_, w_, h_ = cv2.boundingRect(q); M = np.zeros((h_, w_), np.uint8); cv2.drawContours(M, [q], -1, 1, -1, offset=(-x, -y_)); grandi += 1; pieni += int((M & tinte[y_:y_ + h_, x:x + w_]).sum()) >= PIENO * (w + 1) * (h + 1)
    if pieni > .3 * grandi: return {'perche': f'{pieni} rettangoli pieni: stampe appoggiate, non disegni'}
    orlo = dis & ~cv2.erode(dis, np.ones((3, 3), np.uint8)); Y, X = np.nonzero(orlo); P = np.c_[(X + .5) / kx, (Y + .5) / ky]
    trovati = []; no = ''
    def rifa(a, c, r):                                               # la stessa griglia, riletta a un altro angolo
        k = next((k for c2, r2, k in _leggi_file(P, a) if (c2, r2) == (c, r)), None) if abs(a) <= STORTO else None; t, male = (None, '') if k is None else _regola(P, a, c, r, k)
        return (dict(t, a=a, k=k), '') if t else (None, male)
    for a in [0.0] + [z * v for v in np.arange(.75, STORTO + .1, .75) for z in (1, -1)]:
        for c, r, k_ in _leggi_file(P, a):
            t, male = _regola(P, a, c, r, k_)
            if t:                                                    # l'angolo lo dicono i disegni stessi, se lo dicono con sicurezza; se no il foglio si prende per dritto
                a2 = a + t['th']; t, male = rifa(0.0 if abs(a2) < max(.25, 2.5 * t['err']) else a2, c, r)
                if t and abs(t['th']) > max(1.0, 3 * t['err']): t, male = None, f'disegni {c} x {r} in file storte'
            if t: trovati.append(t)
            no = no or male
    if not trovati: return {'perche': no or f'{nc} disegni sparsi: non fanno file e colonne'}
    if len({(t['c'], t['r']) for t in trovati}) > 1: return {'perche': 'disegni in fila, ma si possono leggere in piu\' modi: ' + ', '.join(f'{c} x {r}' for c, r in sorted({(t['c'], t['r']) for t in trovati}))}
    t = min(trovati, key=lambda t: t['fuori']); f = _foglio(s, k * 25.4)
    if f is not None:                                                # la carta si vede: vale il suo angolo, e i disegni devono stare in fila anche cosi'
        q, _ = rifa(f, t['c'], t['r'])
        if not q or abs(q['th']) > max(1.0, 3 * q['err']): return {'perche': f"disegni {t['c']} x {t['r']}, ma storti rispetto alla carta ({f:+.1f} gradi)"}
        t = q
    c, r, px, py, a = (t[v] for v in ('c', 'r', 'px', 'py', 'a')); Q = _gira(P, -a)
    def piega(Q, x0, y0):                                            # dove sta un punto dentro la sua cella, dal centro
        i, j = np.clip(np.rint((Q[:, 0] - x0) / px), 0, c - 1), np.clip(np.rint((Q[:, 1] - y0) / py), 0, r - 1); return np.c_[Q[:, 0] - x0 - i * px, Q[:, 1] - y0 - j * py], (j * c + i).astype(int)
    k_ = t['k']; U = Q - np.c_[t['x0'] + (k_ % c) * px, t['y0'] + (k_ // c) * py]; lo, hi = U.min(0), U.max(0); x0, y0 = np.array([t['x0'], t['y0']]) + (lo + hi) / 2; e = (hi - lo) / 2 + .5 / k       # il centro della cella e' in mezzo a tutti i disegni sovrapposti
    if e[0] > px / 2 - .4 or e[1] > py / 2 - .4: return {'perche': f'disegni {c} x {r}, ma escono dalle celle: uno sta nel posto del vicino'}
    cx, cy = _gira(np.array([x0 + (c - 1) * px / 2, y0 + (r - 1) * py / 2]), a); mezzo = np.array([min(px / 2, cx - (c - 1) * px / 2, V[0] - cx - (c - 1) * px / 2), min(py / 2, cy - (r - 1) * py / 2, V[1] - cy - (r - 1) * py / 2)])
    if (mezzo < e + .3).any(): return {'perche': f'disegni {c} x {r}, ma le celle escono dal vetro'}
    if altro.any():                                                  # numeri e segni fra un disegno e l'altro restano fuori dalle celle, se c'e' posto
        Y, X = np.nonzero(altro[E]); u, q = piega(_gira(np.c_[(X + .5) / kx, (Y + .5) / ky], -a), x0, y0); u = np.abs(u)
        for x in (1, 0):
            v = (u <= mezzo).all(1) & (u[:, x] > e[x] + 2)
            if len(np.unique(q[v])) >= .5 * c * r: mezzo[x] = u[v, x].min() - 1.5
    w, h = 2 * mezzo; gx, gy = (px - w if c > 1 else 0.), (py - h if r > 1 else 0.); L, A = c * w + (c - 1) * gx, r * h + (r - 1) * gy
    g = {'c': c, 'r': r, 'gx': round(max(0., float(gx)), 3), 'gy': round(max(0., float(gy)), 3), 'm': 0.0, 'v': 'righe', 'a': round(float(a), 3)}
    if min(w, h) < LATO_MIN: return {'perche': 'celle troppo piccole'}
    return {'campo': [round(float(v), 3) for v in (cx - L / 2, cy - A / 2, L, A)], 'g': g, 'nodi': {}, 'perche': '', 'n': int(k_.max()) + 1, 'fuori': t['fuori'], 'come': 'disegni'}


def trova(bgr, dpi):
    """-> {'campo', 'g', 'nodi': gli angoli visti, {(colonna, riga, angolo): (x, y)}, 'perche': '', 'come': 'croci', 'righe' o 'disegni'}, o {'perche': il motivo,
    per il registro}. (5.34) Prima le crocette; se non bastano le righe dei riquadri; se no i disegni stessi, che non lasciano un 'rif': cambiano da un foglio all'altro"""
    no = []
    for nome, fa in (('', _da_croci), ('righe: ', _da_righe), ('disegni: ', _da_disegni)):
        t = fa(bgr, dpi)
        if not t['perche']: return t
        no.append(nome + t['perche'])
    return {'perche': '; '.join(no)}


# ---------------------------------------------------------------- la griglia su una passata
def posa(bgr, dpi, campo, g, carta=True):
    """dove sono le celle in questa passata -> (celle [(x, y, gradi)] in millimetri, nell'ordine, campo, griglia, come: 'croci', 'righe', 'bordi' o '').
    campo e griglia tornano com'e' appoggiato il foglio adesso"""
    r = g.get('rif'); fermo = [(float(x), float(y), g['a']) for x, y in centri(campo, g)]
    if r:
        rg = dict(g, gx=r['gx'], gy=r['gy'], a=r['a']); stessa = lambda t: not t['perche'] and (t['g']['c'], t['g']['r']) == (g['c'], g['r']) and all(abs(a - b) <= .02 * b for a, b in zip(passo(t['campo'], t['g']), passo(r['campo'], rg)))
        t = _da_croci(bgr, dpi)
        if t['perche']: t = _da_righe(bgr, dpi)                                                                                 # (5.34) i riquadri tengono il posto come le crocette; i disegni no
        if stessa(t):
            N = _nodi(r['campo'], rg); K = list(t['nodi']); T = _rigido(np.array([N[k] for k in K]), np.array([t['nodi'][k] for k in K])); out = []
            for (i, j), (x, y, a) in zip(ordine(g), fermo):
                k = [z for z in K if z[:2] == (i, j)]; ang, p, q = _rigido(np.array([N[z] for z in k]), np.array([t['nodi'][z] for z in k])) if len(k) >= 3 else T      # ogni cella dalle sue quattro crocette: un foglio che si e' mosso un poco durante la passata non sposta i disegni
                x, y = q + _gira(np.array([x, y]) - p, ang); out.append((float(x), float(y), a + ang))
            def porta(c, a):
                x, y = T[2] + _gira(np.array([c[0] + c[2] / 2, c[1] + c[3] / 2]) - T[1], T[0]); return [round(float(x - c[2] / 2), 3), round(float(y - c[3] / 2), 3), c[2], c[3]], round(a + T[0], 3)
            nc, na = porta(campo, g['a']); rc, ra = porta(r['campo'], r['a'])
            return out, nc, dict(g, a=na, rif=dict(r, campo=rc, a=ra)), t['come']
    if carta:
        import dritto
        q = dritto.misura(bgr, dpi)
        if q['da'] == 'edges' and q['fiducia'] == 'alta' and abs(q['gradi']) <= STORTO:
            n = dict(g, a=0.0 if abs(q['gradi']) < dritto.MIN else round(q['gradi'], 3)); return [(float(x), float(y), n['a']) for x, y in centri(campo, n)], campo, n, 'bordi'
    return fermo, campo, g, ''


def taglia(img, dpi, dove, mis, px, fondo):
    """la cella di mis (larghezza, altezza in millimetri) col centro e l'angolo di dove, in px pixel: mai ingranditi -> (immagine, i suoi dpi).
    fondo: il colore del coperchio, per una cella che esce dalla scansione"""
    W, H = px; k = dpi / 25.4; z = min(mis[0] * k / W, mis[1] * k / H)
    if z < .9999: W, H = (max(2, int(v * z / 2 + 1e-6) * 2) for v in px); z = min(mis[0] * k / W, mis[1] * k / H)
    if abs(z - 1) < .01: z = 1.0                                              # un pixel della passata = un pixel
    x, y, a = dove; c, s = math.cos(math.radians(a)) * z, math.sin(math.radians(a)) * z; X, Y = x * k - .5, y * k - .5; ih, iw = img.shape[:2]
    if a == 0 and z == 1.0:
        x0, y0 = int(round(X - (W - 1) / 2)), int(round(Y - (H - 1) / 2))
        if x0 >= 0 and y0 >= 0 and x0 + W <= iw and y0 + H <= ih: return np.ascontiguousarray(img[y0:y0 + H, x0:x0 + W]), dpi
    r = math.hypot(W, H) / 2 * z + 12; a0, b0, a1, b1 = max(0, int(X - r)), max(0, int(Y - r)), min(iw, int(X + r) + 1), min(ih, int(Y + r) + 1)
    p = np.ascontiguousarray(img[b0:b1, a0:a1]); sg = .45 * math.sqrt(max(0, z * z - 1))
    if sg > .3: p = cv2.GaussianBlur(p, (0, 0), sg)                          # rimpicciolendo si toglie prima il dettaglio che non ci sta (non e' un ricampionamento)
    M = np.float64([[c, -s, X - a0 - c * (W - 1) / 2 + s * (H - 1) / 2], [s, c, Y - b0 - s * (W - 1) / 2 - c * (H - 1) / 2]])
    return cv2.warpAffine(p, M, (W, H), flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT, borderValue=fondo), dpi / z
