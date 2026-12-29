"""SCN - (5.32) MODALITA' ESPERTO del pannello R (si accende col suo interruttore, in cima al pannello).
Dalla proposta di TheTartalex (vedi CREDITS.txt), adattato.

Sopra il restauro automatico e le regolazioni di LIGHT e COLOUR: livelli per canale (punto di nero, gamma, punto di bianco,
uscita), curve, contagocce, rumore (veloce, o con la rete SCUNet su richiesta), nitidezza, e gli strumenti del tipo di immagine: occhi rossi e retino di stampa (foto),
carta e inchiostro (testo), bilanciamento dei canali (pellicola).

Ordine: rumore -> retino -> carta/inchiostro -> occhi | livelli -> curve -> nitidezza. Tutto a 16 bit: una curva ripida su
8 bit farebbe gli scalini. La stessa strada serve l'anteprima (rimpicciolita), il dettaglio 1:1 (un ritaglio) e la foto
intera: 'ctx' dice dove si trova il pezzo che si sta guardando. L'originale non si tocca mai."""
import os, math, threading, time
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
CANALI = ('m', 'r', 'g', 'b')
LIV0 = [0, 1.0, 255, 0, 255]                          # nero, gamma, bianco, uscita nero, uscita bianco
CUR0 = [[0, 0], [255, 255]]
NUMERI = {'rumore': (0, 100, 0), 'rumore_col': (0, 100, 0), 'ai': (0, 100, 0), 'nitidezza': (0, 200, 0), 'raggio': (0.3, 6.0, 1.0), 'soglia': (0, 40, 2),
          'retino': (0, 100, 0), 'carta': (0, 100, 0), 'inchiostro': (0, 100, 0)}
TIPI = ('foto', 'testo', 'negativo')
YUNET = os.path.join(HERE, 'modelli', 'yunet.onnx')
log = lambda m: None


# ---------------------------------------------------------------- i parametri
def base():
    return dict({k: v[2] for k, v in NUMERI.items()}, tipo='', livelli={c: list(LIV0) for c in CANALI},
                curve={c: [list(x) for x in CUR0] for c in CANALI}, occhi=[], film=None, lut=None)


def _num(v, lo, hi, d):
    try: v = float(v)
    except (TypeError, ValueError): return d
    return min(hi, max(lo, v)) if math.isfinite(v) else d


def pulisci(e):
    """qualunque cosa arrivi dalla pagina -> parametri completi e dentro i limiti"""
    o = base(); e = e if isinstance(e, dict) else {}
    for k, (lo, hi, d) in NUMERI.items(): o[k] = round(_num(e.get(k, d), lo, hi, d), 2)
    if e.get('tipo') in TIPI: o['tipo'] = e['tipo']
    lv, cu = e.get('livelli'), e.get('curve')
    for c in CANALI:
        v = lv.get(c) if isinstance(lv, dict) else None
        if isinstance(v, (list, tuple)) and len(v) == 5:
            n = _num(v[0], 0, 253, 0); o['livelli'][c] = [round(n, 1), round(_num(v[1], 0.1, 9.99, 1.0), 2), round(_num(v[2], n + 2, 255, 255), 1),
                                                         round(_num(v[3], 0, 255, 0), 1), round(_num(v[4], 0, 255, 255), 1)]
        p = cu.get(c) if isinstance(cu, dict) else None
        if isinstance(p, (list, tuple)):
            q = sorted([_num(x[0], 0, 255, 0), _num(x[1], 0, 255, 0)] for x in p[:16] if isinstance(x, (list, tuple)) and len(x) == 2)
            r = []
            for x, y in q:
                if not r or x - r[-1][0] >= 1: r.append([round(x, 1), round(y, 1)])
            if len(r) >= 2: o['curve'][c] = r
    if isinstance(e.get('film'), dict):                        # i comandi della pellicola (exposure, contrast, temp, tint, sharpen)
        import film
        o['film'] = film.ritocchi(e['film'])
    if isinstance(e.get('lut'), dict):                         # (5.33) i colori di un rullino o di un LUT: {'nome', 'quanto'}
        import lut
        n = e['lut'].get('nome')
        if isinstance(n, str) and n and lut.pulito(n) == n: o['lut'] = {'nome': n, 'quanto': round(_num(e['lut'].get('quanto', 100), 0, 100, 100))}
    if isinstance(e.get('occhi'), (list, tuple)):
        for x in e['occhi'][:60]:
            if isinstance(x, (list, tuple)) and len(x) == 3: o['occhi'].append([round(_num(v, 0, 1e6, 0), 1) for v in x])
    return o


def neutro(e):
    """niente da fare?"""
    if not e: return True
    return (not any(e[k] for k in ('rumore', 'rumore_col', 'ai', 'nitidezza', 'retino', 'carta', 'inchiostro')) and not e['occhi'] and not (e.get('lut') or {}).get('quanto')
            and all(e['livelli'][c] == LIV0 and e['curve'][c] == CUR0 for c in CANALI))


# ---------------------------------------------------------------- attrezzi
def a16(x):
    return x if x.dtype == np.uint16 else x.astype(np.uint16) * 257


def a8(x):
    return x if x.dtype == np.uint8 else ((x.astype(np.uint32) + 128) // 257).astype(np.uint8)


def _strisce(fn, h, passo=512):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as ex: list(ex.map(fn, range(0, h, passo)))


def curva(punti, x):
    """curva morbida che passa dai punti senza mai tornare indietro tra uno e l'altro (cubica monotona di Fritsch-Carlson)"""
    p = np.asarray(punti, np.float64); X, Y = p[:, 0], p[:, 1]; n = len(X)
    if n == 2: return np.interp(x, X, Y)
    h = np.diff(X); d = np.diff(Y) / h; m = np.zeros(n)
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0:
            a, b = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]; m[i] = (a + b) / (a / d[i - 1] + b / d[i])
    def capo(h0, h1, d0, d1):
        v = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        return 0.0 if v * d0 <= 0 else 3 * d0 if d0 * d1 < 0 and abs(v) > 3 * abs(d0) else v
    m[0], m[-1] = capo(h[0], h[1], d[0], d[1]), capo(h[-1], h[-2], d[-1], d[-2])
    xc = np.clip(x, X[0], X[-1]); i = np.clip(np.searchsorted(X, xc, 'right') - 1, 0, n - 2)
    t = (xc - X[i]) / h[i]; t2, t3 = t * t, t * t * t
    return np.clip((2 * t3 - 3 * t2 + 1) * Y[i] + (t3 - 2 * t2 + t) * h[i] * m[i] + (3 * t2 - 2 * t3) * Y[i + 1] + (t3 - t2) * h[i] * m[i + 1], 0, 255)


def _livello(v, x):
    n, g, b, on, ob = v
    return np.clip((x - n) / max(1.0, b - n), 0, 1) ** (1.0 / g) * (ob - on) + on


def tabella(e, c):
    """la strada di un canale, dal valore in entrata (65536) a quello in uscita: prima il suo canale, poi RGB"""
    x = np.arange(65536, dtype=np.float64) / 257.0
    for k in (c, 'm'):
        if e['livelli'][k] != LIV0: x = _livello(e['livelli'][k], x)
        if e['curve'][k] != CUR0: x = curva(e['curve'][k], x)
    return np.clip(x * 257.0 + 0.5, 0, 65535).astype(np.uint16)


# ---------------------------------------------------------------- rumore, retino, testo
def _rumore(y, quanto, scala, livelli):
    """toglie dai dettagli fini cio' che sta sotto il rumore misurato, a piu' grandezze; i bordi veri sono ben sopra e restano.
    scala = grandezza del pezzo rispetto alla foto intera (anteprima < 1): i dettagli piu' fini di un suo punto li' non ci sono"""
    r = y; fuori = np.zeros_like(y); s = 1.0
    for _ in range(livelli):
        sp = s * scala; s *= 2
        if sp < 0.45: continue
        b = cv2.GaussianBlur(r, (0, 0), sp); d = r - b; r = b
        q = d[::max(1, d.shape[0] // 600), ::max(1, d.shape[1] // 600)]
        t = float(np.median(np.abs(q))) / 0.6745 * quanto * 3.0
        if t > 0: d = d * np.clip(1.0 - (t / np.maximum(np.abs(d), 1e-6)) ** 2, 0, 1)
        fuori += d
    return r + fuori


def passo_retino(img, dpi):
    """il passo in pixel del retino di una stampa tipografica (0 = non c'e'): un picco isolato nello spettro, fuori dal centro"""
    g = cv2.cvtColor(a8(img), cv2.COLOR_BGR2GRAY).astype(np.float32); H, W = g.shape; n = 512
    if min(H, W) < n: return 0.0
    P = 0
    for fy in (.3, .5, .7):
        for fx in (.3, .5, .7):
            y, x = int((H - n) * fy), int((W - n) * fx); q = g[y:y + n, x:x + n]; w = np.hanning(n)[:, None] * np.hanning(n)[None]
            P = P + np.abs(np.fft.fftshift(np.fft.fft2((q - q.mean()) * w)))
    yy, xx = np.mgrid[:n, :n] - n // 2; R = np.hypot(xx, yy); lp = np.log1p(P)
    ring = np.clip(R.astype(int), 0, n - 1); med = np.bincount(ring.ravel(), lp.ravel()) / np.maximum(np.bincount(ring.ravel()), 1)
    z = lp - med[ring]; z[(R < n * max(0.055, 60.0 / max(dpi, 150.0))) | (R > n * 0.47)] = -9
    s = float(np.std(lp[R > n * .1] - med[ring][R > n * .1])) or 1.0; soglia = max(1.6, 5.0 * s)
    # un retino e' una griglia: un picco e un altro ad angolo retto. Righe dello scanner o di un tessuto ne hanno uno solo
    for i in np.argsort(z.ravel())[::-1][:12]:
        if z.ravel()[i] < soglia: break
        y, x = int(yy.ravel()[i]), int(xx.ravel()[i]); cy, cx = n // 2 + x, n // 2 - y
        if z[max(0, cy - 4):cy + 5, max(0, cx - 4):cx + 5].max(initial=-9) > soglia * 0.8: return n / math.hypot(x, y)
    return 0.0


def _fondo(img, alpha):
    """la luce della carta, punto per punto (ombra della piega, giallo, bordi scuri), da una copia piccola"""
    f = min(1.0, 700.0 / max(img.shape[:2])); s = cv2.resize(a8(img), None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    if alpha is not None:
        m = cv2.resize(alpha, (s.shape[1], s.shape[0]), interpolation=cv2.INTER_AREA) < 250
        if m.any() and not m.all(): s = s.copy(); s[m] = np.median(s[~m], axis=0)
    k = max(9, int(max(s.shape[:2]) * 0.045)) | 1
    b = cv2.dilate(s, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))); b = cv2.erode(b, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return np.maximum(cv2.GaussianBlur(cv2.medianBlur(b, min(k, 31)), (0, 0), k / 2.5).astype(np.float32), 24.0)


def fase1(img, alpha, e, dpi, ctx=None):
    """rumore, retino, carta e inchiostro, occhi. -> BGR uint16"""
    c = ctx or {}; sc = float(c.get('sc', 1.0)); r = a16(img[..., :3])
    if e['rumore'] or e['rumore_col']:
        f = cv2.cvtColor(r.astype(np.float32) / 65535, cv2.COLOR_BGR2YCrCb)
        if e['rumore']: f[..., 0] = _rumore(np.ascontiguousarray(f[..., 0]), e['rumore'] / 100.0, sc, 3)
        if e['rumore_col']:
            for k in (1, 2): f[..., k] = _rumore(np.ascontiguousarray(f[..., k]), e['rumore_col'] / 60.0, sc, 5)
        r = np.clip(cv2.cvtColor(f, cv2.COLOR_YCrCb2BGR) * 65535 + 0.5, 0, 65535).astype(np.uint16)
    if e['retino'] and c.get('passo'):
        p = c['passo'] * sc; s = p * 0.55 * e['retino'] / 100.0
        if s > 0.35:
            b = cv2.GaussianBlur(r, (0, 0), s).astype(np.float32); b += (b - cv2.GaussianBlur(b, (0, 0), max(0.6, p))) * 0.7      # senza puntini, e i contorni tornano netti
            r = np.clip(b, 0, 65535).astype(np.uint16)
    if e['carta'] or e['inchiostro']:
        H, W = r.shape[:2]; f = r.astype(np.float32) / 65535; q = e['carta'] / 100.0
        if q:
            F = c['fondo'] if c.get('fondo') is not None else _fondo(r, alpha)
            if c.get('box'):                                                   # solo il pezzo che si guarda
                x0, y0, w0, h0 = c['box']; mx = np.linspace(x0, x0 + w0, W, dtype=np.float32) * F.shape[1] - .5; my = np.linspace(y0, y0 + h0, H, dtype=np.float32) * F.shape[0] - .5
                F = cv2.remap(F, *np.meshgrid(mx, my), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            else: F = cv2.resize(F, (W, H), interpolation=cv2.INTER_LINEAR)
            n = np.clip(f * 255 / F / 0.97, 0, 1); f = f * (1 - q) + n * q
        if e['inchiostro']:
            k = e['inchiostro'] / 100.0; y = f @ np.float32([.114, .587, .299]); t = np.clip((0.80 - y) / 0.45, 0, 1)
            f *= (1 - k * 0.75 * t * t * (3 - 2 * t))[..., None]
        r = np.clip(f * 65535 + 0.5, 0, 65535).astype(np.uint16)
    if e['occhi']: r = _via_rosso(r, e['occhi'], c.get('ox', 0), c.get('oy', 0), sc)
    return r


def fase2(r, e, ctx=None):
    """livelli, curve, rullino o LUT, nitidezza (BGR uint16)"""
    sc = float((ctx or {}).get('sc', 1.0))
    if any(e['livelli'][c] != LIV0 or e['curve'][c] != CUR0 for c in CANALI):
        T = [tabella(e, c) for c in ('b', 'g', 'r')]; o = np.empty_like(r)
        def st(y):
            for k in range(3): o[y:y + 512, :, k] = T[k][r[y:y + 512, :, k]]
        _strisce(st, r.shape[0]); r = o
    if (e.get('lut') or {}).get('quanto'):                     # (5.33) dopo luce, livelli e curve: come in una stampa, prima si espone e poi c'e' la carta
        import lut
        r = lut.applica(r, e['lut']['nome'], e['lut']['quanto'], (ctx or {}).get('sp') or lut.spazio())
    s = e['raggio'] * sc
    if e['nitidezza'] and s >= 0.25:
        g = cv2.cvtColor(r, cv2.COLOR_BGR2GRAY).astype(np.float32); d = g - cv2.GaussianBlur(g, (0, 0), s); t = e['soglia'] * 257.0
        if t: d = np.sign(d) * np.maximum(0, np.abs(d) - t)
        d *= e['nitidezza'] / 100.0; o = np.empty_like(r)
        def st(y): o[y:y + 512] = np.clip(r[y:y + 512].astype(np.float32) + d[y:y + 512, :, None], 0, 65535)
        _strisce(st, r.shape[0]); r = o
    return r


# ---------------------------------------------------------------- automatismi e contagocce
def _dentro(img, alpha):
    p = a8(img).reshape(-1, 3)
    return p if alpha is None else p[alpha.reshape(-1) > 250]


def auto_livelli(img, alpha, e, canali):
    """punti di nero e di bianco dalla foto: insieme (i colori non cambiano) o canale per canale (toglie la dominante: pellicola)"""
    p = _dentro(img, alpha)
    if len(p) < 500: return
    lo, hi = np.percentile(p, 0.1, axis=0), np.percentile(p, 99.9, axis=0)
    if canali:
        e['livelli']['m'] = list(LIV0); md = [np.median(p[:, k]) for k in range(3)]
        t = [np.clip((md[k] - lo[k]) / max(4.0, hi[k] - lo[k]), .02, .98) for k in range(3)]; v = float(np.mean(t))
        for k, c in enumerate('bgr'):                                              # stessi mezzi toni, ma senza forzare: al massimo gamma 0.7-1.4
            g = float(np.clip(math.log(t[k]) / math.log(v), 0.7, 1.4)); e['livelli'][c] = [round(float(lo[k]), 1), round(g, 2), round(float(max(hi[k], lo[k] + 4)), 1), 0, 255]
    else:
        for c in 'rgb': e['livelli'][c] = list(LIV0)
        e['livelli']['m'] = [round(float(lo.min()), 1), 1.0, round(float(max(hi.max(), lo.min() + 4)), 1), 0, 255]


def contagocce(img, x, y, e, cosa):
    """il punto toccato (sull'immagine prima dei livelli, coordinate 0-1) diventa nero, bianco o grigio neutro"""
    H, W = img.shape[:2]; px, py = int(np.clip(x, 0, 1) * (W - 1)), int(np.clip(y, 0, 1) * (H - 1)); q = 2
    v = a16(img)[max(0, py - q):py + q + 1, max(0, px - q):px + q + 1].reshape(-1, 3).mean(0) / 257.0
    for k, c in enumerate('bgr'):
        L = e['livelli'][c]
        if cosa == 'nero': L[0] = round(float(min(v[k], L[2] - 4)), 1)
        elif cosa == 'bianco': L[2] = round(float(max(v[k], L[0] + 4)), 1)
    if cosa == 'grigio':
        t = [float(np.clip((v[k] - e['livelli'][c][0]) / max(4.0, e['livelli'][c][2] - e['livelli'][c][0]), .02, .98)) for k, c in enumerate('bgr')]; m = float(np.mean(t))
        for k, c in enumerate('bgr'): e['livelli'][c][1] = round(float(np.clip(math.log(t[k]) / math.log(m), 0.2, 5.0)), 2)


# (5.34) IL FRENO DEL CONTAGOCCE. Temperatura e tinta spostano tutta la foto dello stesso tanto, ma in una stampa vecchia la carta e' ingiallita molto piu' delle
# ombre: togliere tutto il giallo della carta portava il resto al blu. Prima di offrire la correzione si guarda dove finiscono gli altri toni quasi neutri
OLTRE = 2.0                                           # di quanto (Lab, circa un colore appena visibile) un tono puo' finire dal lato opposto del neutro
QUOTA = 0.25                                          # la parte di una fascia che puo' andare piu' in la'
FASCE = (('ombre', 8, 35), ('mezzi', 35, 70), ('luci', 70, 97))      # L; sotto e sopra e' nero o bianco pieno, la tinta non si vede
FASCIA_MIN = 0.02                                     # una fascia piu' piccola di cosi' non conta
VICINO = 8.0                                          # foto a colori: una fascia conta solo se e' di un tono solo e con meno croma di cosi'; se no sono colori veri (un prato in ombra sotto una dominante magenta sembra grigio)
CARTA = 0.5                                           # la carta e' "piu' ingiallita della foto" se la fascia che ferma la correzione ha meno di meta' della sua dominante
UN_TONO = 3.0                                         # a parita' di luce il colore varia meno di cosi': foto in bianco e nero (ingiallita, seppia), e li' contano tutti i toni


def un_tono(lab):
    """una foto in bianco e nero, anche ingiallita o virata: a parita' di luce il colore e' uno solo (la carta puo' essere gialla e le ombre no)"""
    f = (lab[:, 0] // 5).astype(int); s = n = 0.0
    for k in range(1, 20):
        q = lab[f == k, 1:]
        if len(q) >= 20: s += len(q) * float(np.hypot(*(np.percentile(q, 75, axis=0) - np.percentile(q, 25, axis=0)))); n += len(q)
    return n > 0 and s / n < UN_TONO


def freno(lab, punto):
    """lab = i toni della foto com'e' adesso (N x 3), punto = (L, a, b) toccato -> (fuori, carta). fuori(lab dopo) = la fascia che la correzione porta
    di piu' oltre il neutro, o None se vanno bene tutte; una fascia che era gia' dall'altra parte non ci va di piu'. carta(fascia) = il punto e' carta
    ingiallita di una foto in bianco e nero, molto piu' di quella fascia"""
    Lp, *c = (float(v) for v in punto); S = math.hypot(*c); u = -np.float32(c) / max(S, 1e-6); mono = un_tono(lab); V = []; era = {}
    for nome, lo, hi in FASCE:
        m = (lab[:, 0] >= lo) & (lab[:, 0] < hi); n = int(m.sum())
        if n < max(20, len(lab) * FASCIA_MIN): continue
        if not mono and (np.median(np.hypot(lab[m, 1], lab[m, 2])) > VICINO or not un_tono(lab[m])): continue
        lim = max(OLTRE, float(np.percentile(lab[m, 1:] @ u, 100 * (1 - QUOTA))))
        if not mono: lim += S * max(0.0, 1 - float(np.median(lab[m, 0])) / max(Lp, 1.0))      # una dominante vera cala con la luce: in una foto a colori le ombre un po' oltre sono quelle di sempre
        V.append((nome, m, lim)); era[nome] = float(np.hypot(*np.median(lab[m, 1:], axis=0)))
    def fuori(dopo):
        d = [(float(np.percentile(dopo[m, 1:] @ u, 100 * (1 - QUOTA))) - lim, nome) for nome, m, lim in V]
        return max(d)[1] if d and max(d)[0] > 0 else None
    return fuori, lambda nome: mono and Lp >= 70 and c[1] > abs(c[0]) and era[nome] <= S * CARTA


def quanta(va_bene, passi=8):
    """la parte piu' grande (0-1) della correzione che va_bene accetta"""
    lo, hi = 0.0, 1.0
    for _ in range(passi):
        k = (lo + hi) / 2
        if va_bene(k): lo = k
        else: hi = k
    return lo


# (5.34) IL BIANCO NEUTRO: temperatura e tinta che rendono grigio il punto toccato. Lo usano EDIT (core) e l'anteprima della pellicola (film)
GRIGIO = 0.6                                          # croma (Lab) sotto cui un punto e' gia' neutro: l'occhio non la vede
MERITA = 0.5                                          # sotto questo guadagno al punto, col freno tirato, non si tocca niente


XYZ = np.float64([[.412453, .357580, .180423], [.212671, .715160, .072169], [.019334, .119193, .950227]]); XYZ /= XYZ.sum(1, keepdims=True)      # sRGB -> XYZ diviso il bianco: un grigio ha a = b = 0


def lab_di(img, rgb=False):
    """0..1 -> Lab. Un colore solo si calcola per intero: la tabella di OpenCV va a scatti di un decimo, e chi cerca il grigio a piccoli passi si perdeva"""
    v = np.clip(np.asarray(img, np.float32), 0, 1)
    if v.ndim > 1: return cv2.cvtColor(np.ascontiguousarray(v), cv2.COLOR_RGB2LAB if rgb else cv2.COLOR_BGR2LAB)
    v = np.float64(v if rgb else v[::-1]); q = XYZ @ np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4); X, Y, Z = np.where(q > .008856, np.cbrt(q), 7.787 * q + 16 / 116); return np.float64([116 * Y - 16, 500 * (X - Y), 200 * (Y - Z)])


def _verso(J, r, basso, alto):
    """lo spostamento dei due cursori che, coi conti in linea retta (J), porta r piu' vicino a zero senza uscire dai limiti: quello libero, o uno dei quattro lati"""
    d = np.linalg.lstsq(J, -r, rcond=None)[0]
    if (d >= basso).all() and (d <= alto).all(): return d
    V = []
    for k in (0, 1):
        j = J[:, 1 - k]
        for v in (basso[k], alto[k]): q = np.zeros(2); q[k] = v; q[1 - k] = np.clip(-j @ (r + J[:, k] * v) / max(1e-9, j @ j), basso[1 - k], alto[1 - k]); V.append(q)
    return min(V, key=lambda q: float(np.hypot(*(r + J @ q))))


def cerca_neutro(misura, da, lim, passo):
    """i due cursori (temp, tinta) che portano piu' vicino al grigio. misura(temp, tinta) -> (a, b) del punto alla fine della catena VERA: qui non si sa com'e' fatta,
    la si prova. Si va per tangenti sui soli valori che i cursori possono avere, e alla fine si guardano i vicini"""
    N = int(round(lim / passo)); visti = {}; val = lambda k: round(int(k) * passo, 4)
    def f(x):
        x = tuple(int(v) for v in x)
        if x not in visti: visti[x] = np.float64(misura(val(x[0]), val(x[1])))
        return visti[x]
    c = lambda x: float(np.hypot(*f(x))); x = np.clip(np.round(np.float64(da) / passo), -N, N).astype(int); h = max(1, int(round(N * .04)))
    for _ in range(12):
        r = f(x)
        if np.hypot(*r) < .05: break
        J = np.zeros((2, 2))
        for k in (0, 1): s = h if x[k] + h <= N else -h; y = x.copy(); y[k] += s; J[:, k] = (f(y) - r) / s
        d = _verso(J, r, -N - x, N - x); t = 1.0
        while t > .1:
            y = np.clip(np.round(x + t * d), -N, N).astype(int)
            if c(y) < c(x) - 1e-3: break
            t /= 2
        else: break
        x = y
    s = 1 if c(x) < .3 else h
    while s >= 1:                                              # i vicini, prima lontani: anche se la tangente si e' persa (un canale pieno, un LUT)
        y = min((np.clip(x + s * np.int64(q), -N, N) for q in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))), key=c)
        if c(y) < c(x) - 1e-3: x = y
        else: s //= 2
    return val(x[0]), val(x[1])


def con_freno(da, a, passo, toni, punto, croma, tutta):
    """la correzione da -> a passata dal freno. toni(v) = i toni della foto coi cursori v, tutta = i toni con la correzione intera (livelli compresi), punto = il Lab
    toccato, croma(v) = quella del punto. -> None se va bene tutta, se no (cursori, fascia che ferma, 'niente' | 'carta' | '')"""
    fuori, carta = freno(toni(da), punto); chi = [fuori(tutta)]
    if chi[0] is None: return None
    parte = lambda k: tuple(round(x + int((y - x) * k / passo + math.copysign(1e-6, y - x)) * passo, 4) for x, y in zip(da, a))      # a scatti, verso i valori di prima
    def va(k):
        z = fuori(toni(parte(k))); chi[0] = z or chi[0]; return z is None
    v = parte(1.0 if va(1.0) else quanta(va)); f = chi[0]
    if croma(da) - croma(v) < MERITA: return tuple(da), f, 'niente'
    return v, f, 'carta' if carta(f) else ''


# ---------------------------------------------------------------- occhi rossi
def _rossezza(f):
    b, g, r = f[..., 0], f[..., 1], f[..., 2]; m = np.maximum(g, b)
    return np.clip((r - m * 1.35 - 0.03) / np.maximum(r, 0.12) * 1.9, 0, 1)


def _pupilla(f, x, y, rmax):
    """la pupilla rossa piu' vicina a quel punto: una macchia rossa, tonda, piu' rossa della pelle attorno -> [x, y, raggio] o None"""
    H, W = f.shape[:2]; R = int(max(4, rmax * 1.7)); x0, y0 = max(0, int(x) - R), max(0, int(y) - R); q = f[y0:int(y) + R + 1, x0:int(x) + R + 1]
    if min(q.shape[:2]) < 5: return None
    z = _rossezza(q); fuori = float(np.median(z)); m = (z > max(0.33, fuori + 0.22)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)); n, lb, st, ce = cv2.connectedComponentsWithStats(m, 8); best = None
    for i in range(1, n):
        a = st[i, 4]; w, h = st[i, 2], st[i, 3]; r = math.sqrt(a / math.pi); d = math.hypot(ce[i][0] + x0 - x, ce[i][1] + y0 - y)
        if a < 6 or r > rmax or max(w, h) > 2.2 * min(w, h) or a / float(w * h) < 0.5 or d > rmax * 1.25: continue          # palpebre, trucco, labbra: allungati o larghi
        if best is None or d - r < best[0]: best = (d - r, [round(float(ce[i][0] + x0), 1), round(float(ce[i][1] + y0), 1), round(float(max(w, h)) / 2.0 + 1.0, 1)])
    return best and best[1]


def trova_occhi(img):
    """volti con YuNet (sta dentro SCN), poi la pupilla rossa dentro ogni occhio -> (quanti volti, [[x, y, r]]). -1 = manca il file che trova i volti"""
    import upath
    if not os.path.exists(YUNET): return -1, []
    H, W = img.shape[:2]; f = min(1.0, 1280.0 / max(H, W)); s = cv2.resize(a8(img), None, fx=f, fy=f, interpolation=cv2.INTER_AREA); s = np.ascontiguousarray(s); V = []
    for giro in (None, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_180, cv2.ROTATE_90_COUNTERCLOCKWISE):            # anche una foto di traverso
        t = s if giro is None else cv2.rotate(s, giro); d = upath.face_detector(YUNET, (t.shape[1], t.shape[0]), 0.7, 0.3, 200)
        v = d.detect(np.ascontiguousarray(t))[1]
        if v is None: continue
        h, w = s.shape[:2]
        back = {None: lambda x, y: (x, y), cv2.ROTATE_90_CLOCKWISE: lambda x, y: (y, h - 1 - x), cv2.ROTATE_180: lambda x, y: (w - 1 - x, h - 1 - y),
                cv2.ROTATE_90_COUNTERCLOCKWISE: lambda x, y: (w - 1 - y, x)}[giro]
        q = [([back(float(r[4]), float(r[5])), back(float(r[6]), float(r[7]))], float(r[-1])) for r in v]
        if sum(x[1] for x in q) > sum(x[1] for x in V) * 1.15: V = q
    out = []
    for oc, _p in V:
        dist = math.hypot(oc[0][0] - oc[1][0], oc[0][1] - oc[1][1]) / f; rm = max(3.0, dist * 0.17)
        for x, y in oc:
            x, y = x / f, y / f; R = int(rm * 3) + 2; x0, y0 = max(0, int(x) - R), max(0, int(y) - R)
            p = _pupilla(a16(img[y0:int(y) + R, x0:int(x) + R]).astype(np.float32) / 65535, x - x0, y - y0, rm)
            if p: out.append([round(p[0] + x0, 1), round(p[1] + y0, 1), p[2]])
    return len(V), out


def occhio_a_mano(img, x, y):
    """un clic su un occhio: la pupilla rossa li' vicino; se non si trova, niente"""
    H, W = img.shape[:2]; best = None
    for rm in (max(H, W) * 0.006, max(H, W) * 0.014, max(H, W) * 0.03):
        R = int(rm * 3) + 4; x0, y0 = max(0, int(x) - R), max(0, int(y) - R)
        p = _pupilla(a16(img[y0:int(y) + R, x0:int(x) + R]).astype(np.float32) / 65535, x - x0, y - y0, rm)
        if p: best = [round(p[0] + x0, 1), round(p[1] + y0, 1), p[2]]; break
    return best


def _via_rosso(r, occhi, ox, oy, sc):
    """dentro la pupilla il rosso diventa il grigio scuro che c'e' sotto; il riflesso bianco e l'iride restano"""
    r = r.copy(); H, W = r.shape[:2]
    for x, y, q in occhi:
        x, y, q = (x - ox) * sc, (y - oy) * sc, max(1.0, q * sc); R = int(q * 1.6) + 2
        x0, x1, y0, y1 = max(0, int(x) - R), min(W, int(x) + R + 1), max(0, int(y) - R), min(H, int(y) + R + 1)
        if x1 - x0 < 2 or y1 - y0 < 2: continue
        f = r[y0:y1, x0:x1].astype(np.float32) / 65535; yy, xx = np.mgrid[y0:y1, x0:x1]
        t = np.clip((q * 1.35 - np.hypot(xx - x, yy - y)) / (q * 0.35), 0, 1); m = np.clip(_rossezza(f) * 2.2, 0, 1) * t
        m = cv2.GaussianBlur(m.astype(np.float32), (0, 0), max(0.5, q * 0.08))[..., None]; g = (f[..., 0] + f[..., 1]) * 0.5
        r[y0:y1, x0:x1] = np.clip((f * (1 - m) + np.dstack([g, g, g]) * 0.85 * m) * 65535 + 0.5, 0, 65535)
    return r


# ---------------------------------------------------------------- rumore con la rete (SCUNet), su richiesta
MODELLO = 'scunet_color_real_psnr.onnx'
COMMIT = '6d11417ee2fbcc73783c502a238ac115097754fe'
URL = f'https://huggingface.co/Heliosoph/scunet-onnx/resolve/{COMMIT}/'
STATO = {'nome': '', 'fatti': 0, 'totale': 0, 'secondi': 0, 'errore': ''}
_L = threading.RLock(); _STOP = [False]; _AVVISA = [lambda s: None]
_GIRI = [0]                                                    # quarti di giro fatti alla foto mentre la rete lavora


def modello():
    """il percorso della rete, se c'e' tutta"""
    import modelli
    p = modelli.trova('rumore', MODELLO)
    return p if os.path.exists(p) and os.path.exists(p + '.data') else None


def _sessione():
    import verifica
    for n in (MODELLO, MODELLO + '.data'):                      # intera e con l'impronta giusta (letta una volta sola), se no non si apre
        if not verifica.is_good(os.path.join(os.path.dirname(modello()), n), verifica.expected(n), remove_bad=False): raise RuntimeError('the SCUNet model is damaged: press CHECK in SETTINGS, ai models')
    import onnxruntime as o
    s = o.SessionOptions(); s.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1); s.log_severity_level = 3
    return o.InferenceSession(modello(), s, providers=['CPUExecutionProvider'])


def pulisci_rete(img, S, avanza=lambda a, b: None, lato=384, orlo=24):
    """la rete a riquadri che si accavallano (sfumati: niente cuciture). BGR 8 o 16 bit -> BGR uint16"""
    H, W = img.shape[:2]; f = a16(img); pn = lambda n: [0] if n <= lato else list(range(0, n - lato, lato - 2 * orlo)) + [n - lato]
    out = np.zeros((H, W, 3), np.float32); peso = np.zeros((H, W, 1), np.float32); T = [(y, x) for y in pn(H) for x in pn(W)]
    rampa = np.minimum(1, np.minimum(np.arange(lato) + 1, np.arange(lato)[::-1] + 1) / float(orlo * 2)).astype(np.float32); w = (rampa[:, None] * rampa[None])[..., None]
    n = S.get_inputs()[0].name
    for i, (y, x) in enumerate(T):
        if _STOP[0]: raise InterruptedError
        q = f[y:y + lato, x:x + lato].astype(np.float32) / 65535; h0, w0 = q.shape[:2]
        if h0 < lato or w0 < lato: q = cv2.copyMakeBorder(q, 0, lato - h0, 0, lato - w0, cv2.BORDER_REFLECT_101 if min(h0, w0) > lato // 2 else cv2.BORDER_REPLICATE)
        r = S.run(None, {n: np.ascontiguousarray(q[..., ::-1].transpose(2, 0, 1)[None])})[0][0].transpose(1, 2, 0)[..., ::-1]
        out[y:y + h0, x:x + w0] += r[:h0, :w0] * w[:h0, :w0]; peso[y:y + h0, x:x + w0] += w[:h0, :w0]; avanza(i + 1, len(T))
    return np.clip(out / peso * 65535 + 0.5, 0, 65535).astype(np.uint16)


def rete_avvia(nome, leggi, dst):
    """in un altro filo: la foto intera, salvata a 16 bit accanto all'originale. leggi() -> BGR"""
    with _L:
        if STATO['nome']: return False, 'Wait: another photo is being cleaned.'
        if not modello(): return False, 'model'
        STATO.update(nome=nome, fatti=0, totale=0, secondi=0, errore=''); _STOP[0] = False; _GIRI[0] = 0
    def va():
        t0 = time.time(); u = [0.0]; err = ''
        def avanza(a, b):
            STATO.update(fatti=a, totale=b, secondi=round((time.time() - t0) / a * (b - a)))
            if time.time() - u[0] > 0.7 or a == b: u[0] = time.time(); _AVVISA[0](dict(STATO))
        try:
            r = pulisci_rete(leggi(), _sessione(), avanza); os.makedirs(os.path.dirname(dst), exist_ok=True)
            with _L:                                            # da qui una rotazione aspetta e gira il file gia' scritto
                if _STOP[0]: raise InterruptedError
                buf = cv2.imencode('.png', np.ascontiguousarray(np.rot90(r, _GIRI[0])), [cv2.IMWRITE_PNG_COMPRESSION, 3])[1]
                with open(dst + '.tmp', 'wb') as fh: fh.write(buf.tobytes())
                os.replace(dst + '.tmp', dst); STATO['nome'] = ''
            log(f'esperto: {nome} pulita con SCUNet in {time.time() - t0:.0f} s')
        except InterruptedError: err = 'stopped'
        except Exception as e: err = str(e)[:200] or type(e).__name__; log(f'esperto: SCUNet su {nome}: {err}')
        with _L: fine = dict(STATO, nome=nome, finito=True, errore=err); STATO.update(nome='', fatti=0, totale=0, errore=err)
        _AVVISA[0](fine)
    threading.Thread(target=va, daemon=True).start(); return True, ''


def rete_ferma(nome=None):
    with _L:                                                    # se sta scrivendo il risultato si aspetta che abbia finito
        if nome is None or STATO['nome'] == nome: _STOP[0] = True


def girata(nome, k):
    """la foto e' stata girata mentre la rete la pulisce: il risultato si gira alla fine. False = la rete non ci sta lavorando"""
    with _L:
        if STATO['nome'] != nome: return False
        _GIRI[0] = (_GIRI[0] + k) % 4; return True
