"""SCN - DOCUMENTI (3.82): le pagine di carta scritta, dal vetro o dall'alimentatore.

Una pagina di documento non e' una fotografia: non va scontornata, va resa LEGGIBILE. Qui dentro:
  - skew_angle    di quanto e' storta la pagina (dalle righe di testo), per raddrizzarla
  - is_blank      pagina vuota (il retro bianco di un foglio scritto da un lato solo)
  - flatten       carta pulita: il fondo ingiallito, le ombre e le pieghe diventano bianco, l'inchiostro resta;
                  a colori, in grigio o in bianco e nero
  - remove_holes  i buchi dei raccoglitori lungo i margini
  - crop_small    un foglio piccolo sul vetro (scontrino, biglietto) ritagliato sul suo contenuto
  - clean_page    tutte insieme, nell'ordine giusto
  - read_lines    il testo della pagina con la sua posizione (per il PDF cercabile) e da che parte e' girata

Tutto e' misurato in millimetri veri (servono i dpi). Niente qui tocca lo scontorno delle fotografie."""
import numpy as np, cv2


def _gray(bgr):
    return bgr if bgr.ndim == 2 else cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)


def _paper(gray, dpi):
    """il fondo della pagina senza l'inchiostro (stessa misura dell'immagine)"""
    f = min(1.0, 50.0 / max(dpi, 1))                                  # si lavora a 50 dpi: il fondo cambia piano
    s = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    k = max(3, int(round(6.0 / 25.4 * 50)) | 1)                       # 6 mm: piu' largo di qualunque tratto
    s = cv2.morphologyEx(s, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    s = cv2.medianBlur(s, 5); s = cv2.GaussianBlur(s, (0, 0), 3)
    return cv2.resize(s, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_CUBIC)


def ink_mask(bgr, dpi):
    """dove c'e' inchiostro (scritto, stampato, timbri): piu' scuro del fondo che ha intorno"""
    g = _gray(bgr); p = _paper(g, dpi)
    d = p.astype(np.int16) - g.astype(np.int16)
    return (d > np.maximum(22, p.astype(np.int16) // 6)).astype(np.uint8)


def is_blank(bgr, dpi):
    """pagina vuota: quasi niente inchiostro, lontano dai bordi (dove ci sono ombre e buchi)"""
    m = ink_mask(bgr, dpi); mg = int(8.0 / 25.4 * dpi)
    if m.shape[0] <= 4 * mg or m.shape[1] <= 4 * mg: return False
    m = m[mg:-mg, mg:-mg]
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))   # via la polvere
    return float(m.mean()) < 0.0006


STORTA = 6.5            # (5.33) fin qui bastano le righe; oltre, l'angolo lo suggerisce il rettangolo dell'inchiostro
STORTA_MAX = 35.0       # piu' in la' non si sa piu' quale lato del foglio stia in alto
_BORDO = 10             # 3,4 mm a 75 dpi: il bordo del vetro, che in certi scanner si vede scuro


def _concorde(m, a, rows):
    """(5.34) le righe dicono davvero l'angolo a? Ogni meta' dell'inchiostro (sinistra, destra, sopra, sotto), da sola, deve dare lo stesso angolo, e le righe devono
    essere almeno tre. Quattro righe scritte a mano (il retro di una cartolina) vanno ognuna per conto suo: li' non si sa, e non si gira niente"""
    t = np.cumsum(m.sum(0)); k = int(np.searchsorted(t, t[-1] / 2)); x = np.where(m.any(0))[0]; tol = max(0.5, np.degrees(1.5 / max(1, min(k - x[0], x[-1] - k))))
    p = rows(a); on = p > 0.3 * p.max()
    if int(on[0]) + int((on[1:] & ~on[:-1]).sum()) < 3: return False
    t = np.cumsum(m.sum(1)); j = int(np.searchsorted(t, t[-1] / 2)); tutto = slice(None)
    for s in ((tutto, slice(0, k)), (tutto, slice(k, None)), (slice(0, j), tutto), (slice(j, None), tutto)):
        f = np.zeros(m.shape, np.float32); f[s] = m[s]; A = np.arange(-7.0, 7.01, 0.25)
        if abs(float(A[int(np.argmax([float((np.diff(rows(b, f)) ** 2).sum()) for b in A]))]) - a) > tol: return False
    return True


def _lati_dicono(bgr, dpi, a):
    """(5.34) poche righe, ma sul vetro si vede il foglio: un lato lungo della carta che dice lo stesso angolo basta, e due lati che dicono altro no"""
    import dritto
    f = min(1.0, dritto.DPI / max(dpi, 1)); s = cv2.resize(bgr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else bgr
    if min(s.shape[:2]) < 100: return False
    v = [abs(x[1] - a) <= 0.7 for x in dritto.bordi(s if s.ndim == 3 else cv2.cvtColor(s, cv2.COLOR_GRAY2BGR), dpi * f) if x[2] >= 40]
    return sum(v) > len(v) - sum(v)


def skew_angle(bgr, dpi):
    """gradi di cui la pagina e' ruotata (positivo = antiorario), dalle righe di testo. 0 se non si capisce.
    (5.33) fino a 35 gradi, di sickn33 (pull request #5 su GitHub); e il bordo scuro del vetro non conta piu'
    come una riga dritta (con quello in vista non si raddrizzava niente)."""
    f = min(1.0, 75.0 / max(dpi, 1))
    g = cv2.resize(_gray(bgr), None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    m = ink_mask(g, 75); h, w = m.shape
    if min(h, w) > 8 * _BORDO:
        m[:_BORDO] = 0; m[-_BORDO:] = 0; m[:, :_BORDO] = 0; m[:, -_BORDO:] = 0
    if m.mean() < 0.002: return 0.0
    c = (w / 2, h / 2); mf = m.astype(np.float32)

    def rows(a, f=mf):
        return cv2.warpAffine(f, cv2.getRotationMatrix2D(c, a, 1.0), (w, h), flags=cv2.INTER_LINEAR).sum(1)

    def score(a):
        p = rows(a); return float(((p[1:] - p[:-1]) ** 2).sum())      # righe nette = profilo a gradini

    cand = np.arange(-6.0, 6.01, 0.5); sc = [score(a) for a in cand]
    a0 = float(cand[int(np.argmax(sc))])
    fine = np.arange(a0 - 0.5, a0 + 0.51, 0.1); sf = [score(a) for a in fine]
    best = float(fine[int(np.argmax(sf))])
    # molto storta: un angolo solo da provare, e le righe devono dirlo chiaro (il doppio di qualunque angolo piccolo, e almeno
    # tre righe: un riquadro o un titolo messi di traverso non girano la pagina)
    _, (rw, rh), ang = cv2.minAreaRect(cv2.findNonZero(m)); ang = (ang + 45) % 90 - 45
    if min(rw, rh) >= 60 and STORTA < abs(ang) <= STORTA_MAX:          # 60 = 2 cm
        wide = np.arange(ang - 0.8, ang + 0.81, 0.1); sw = [score(a) for a in wide]
        a1 = float(wide[int(np.argmax(sw))])
        chiaro = 1.15 if abs(best) >= 6 and best * a1 > 0 else 2.0      # le righe puntavano gia' da quella parte, oltre il limite
        if abs(a1) > STORTA and max(sw) > chiaro * max(max(sc), max(sf)):
            p = rows(a1); on = p > 0.3 * p.max()
            if int(on[0]) + int((on[1:] & ~on[:-1]).sum()) >= 3: return -a1
    if max(sf) < 1.15 * score(0.0) or abs(best) < 0.12: return 0.0     # gia' dritta, o niente righe chiare
    if not _concorde(m, best, rows) and not _lati_dicono(bgr, dpi, best): return 0.0       # (5.34) nel dubbio non si gira
    return -best                                                       # la pagina e' ruotata dell'opposto di cio' che la raddrizza


def rotate(bgr, angle, fill=255):
    """ruota la pagina; i triangoli scoperti diventano bianchi. Pochi gradi: la misura resta quella. (5.33) Tanti gradi: la tela si
    allarga, cosi' nessun angolo va perso (straighten_big la riporta poi alla misura di prima, se ci sta tutto)."""
    if abs(angle) < 1e-3: return bgr
    h, w = bgr.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), -angle, 1.0)
    if abs(angle) > STORTA:
        nw, nh = (int(v) for v in np.ceil(np.abs(M[:, :2]) @ np.array([w, h], float)))
        M[:, 2] += ((nw - w) / 2, (nh - h) / 2); w, h = nw, nh
    return cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=(fill, fill, fill) if bgr.ndim == 3 else fill)


def _no_glass_edge(bgr, dpi, fill):
    """(5.33) il bordo scuro del vetro, ruotando di molto, finirebbe di traverso sulla pagina: dove corre lungo piu' di meta' del lato
    si copre con il colore della carta. Un lato senza quel bordo non si tocca."""
    b = max(2, int(round(3.4 / 25.4 * dpi))); h, w = bgr.shape[:2]
    if min(h, w) <= 8 * b: return bgr
    g = _gray(bgr); limite = fill - max(22, fill // 6); out = bgr
    for sl, asse in (((slice(0, b), slice(None)), 0), ((slice(h - b, h), slice(None)), 0),
                     ((slice(None), slice(0, b)), 1), ((slice(None), slice(w - b, w)), 1)):
        if (g[sl] < limite).any(asse).mean() > 0.5:
            if out is bgr: out = bgr.copy()
            out[sl] = fill
    return out


def straighten_big(bgr, dpi, angle, fill, *, with_border=False):
    """(5.33) una pagina molto storta: dritta, con tutto l'inchiostro, e della misura di prima quando ci sta (nel PDF resta in scala)"""
    h, w = bgr.shape[:2]
    r = rotate(_no_glass_edge(bgr, dpi, fill), angle, fill); H, W = r.shape[:2]
    m = cv2.morphologyEx(ink_mask(r, dpi), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    ys, xs = np.where(m.any(1))[0], np.where(m.any(0))[0]
    border = None
    if with_border:
        border = cv2.boxPoints(((W / 2, H / 2), (w, h), angle))
    if not len(ys) or not len(xs): return (r, border) if with_border else r
    mg = int(5.0 / 25.4 * dpi); lim = []
    for lo, hi, n, N in ((int(xs[0]), int(xs[-1]), w, W), (int(ys[0]), int(ys[-1]), h, H)):
        if hi - lo + 2 * mg > n: lim.append((0, N)); continue
        p = min(max((N - n) // 2, hi + mg - n), lo - mg); p = min(max(p, 0), max(0, N - n)); lim.append((p, min(N, p + n)))
    (x0, x1), (y0, y1) = lim
    result = r[y0:y1, x0:x1].copy()
    if with_border: return result, border - (x0, y0)
    return result


def flatten(bgr, dpi, mode='color'):
    """carta pulita. mode: 'color' | 'gray' | 'bw'"""
    if mode in ('gray', 'bw') or bgr.ndim == 2:
        g = _gray(bgr); p = np.maximum(_paper(g, dpi), 1).astype(np.float32)
        out = np.clip(g.astype(np.float32) / p * 255.0, 0, 255)
        out = np.clip((out - 20.0) * (255.0 / (238.0 - 20.0)), 0, 255).astype(np.uint8)   # il quasi bianco diventa bianco
        if mode == 'bw':
            k = max(15, int(dpi / 8) | 1)
            out = cv2.adaptiveThreshold(cv2.GaussianBlur(out, (0, 0), 0.6), 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, k, 14)
        return out
    out = np.empty_like(bgr)
    for c in range(3):
        p = np.maximum(_paper(bgr[:, :, c], dpi), 1).astype(np.float32)
        v = np.clip(bgr[:, :, c].astype(np.float32) / p * 255.0, 0, 255)
        out[:, :, c] = np.clip((v - 14.0) * (255.0 / (240.0 - 14.0)), 0, 255).astype(np.uint8)
    return out


def remove_holes(bgr, dpi, raw=None):
    """i buchi dei raccoglitori: dischi scuri (o del colore del coperchio, con l'ombra) di 4,5-9 mm entro 3 cm da un
    bordo. -> (immagine, quanti). raw: la pagina prima della pulizia, dove i buchi si vedono meglio."""
    src = _gray(raw if raw is not None else bgr); h, w = src.shape
    p = _paper(src, dpi).astype(np.int16)
    dark = ((p - src.astype(np.int16)) > 28).astype(np.uint8)
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(dark, 8)
    mm = dpi / 25.4; edge = 30 * mm; out = bgr.copy(); cnt = 0
    for i in range(1, n):
        x, y, bw, bh, area = st[i]
        d = max(bw, bh)
        if not (4.5 * mm <= d <= 9.0 * mm) or min(bw, bh) < 0.8 * d: continue
        if area < 0.62 * bw * bh: continue                                # un disco riempie il 78% del suo quadrato
        cx, cy = cen[i]
        if min(cx, cy, w - cx, h - cy) > edge: continue
        r = int(d / 2 + 0.9 * mm)
        ring = np.zeros((h, w), np.uint8); cv2.circle(ring, (int(cx), int(cy)), r + int(1.5 * mm), 255, max(1, int(mm)))
        col = cv2.mean(out, mask=ring)[:3] if out.ndim == 3 else cv2.mean(out, mask=ring)[0]
        cv2.circle(out, (int(cx), int(cy)), r, col, -1, cv2.LINE_AA); cnt += 1
    return out, cnt


def crop_small(bgr, dpi, margin_mm=5.0, border=None):
    """un foglio piccolo sul vetro: si ritaglia sul contenuto se occupa molto meno della scansione. -> (img, ritagliato)"""
    m = ink_mask(bgr, dpi); h, w = m.shape
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    if border is not None:
        # Keep the tilted edge of the glass out of the crop estimate only.
        # Limit the strip to the margin added back below.
        strip = min(5.0, margin_mm)
        cv2.polylines(m, [np.rint(border).astype(np.int32)], True, 0, max(1, round(2 * strip * dpi / 25.4)))
        # Ignore isolated specks while keeping thin lines.
        k = max(3, round(dpi / 25.4))
        m[cv2.boxFilter(m, cv2.CV_16U, (k, k), normalize=False) < k + 1] = 0
    ys, xs = np.where(m.any(1))[0], np.where(m.any(0))[0]
    if len(ys) < 10 or len(xs) < 10: return bgr, False
    x0, x1, y0, y1 = int(xs[0]), int(xs[-1]), int(ys[0]), int(ys[-1])
    if (x1 - x0) > 0.8 * w and (y1 - y0) > 0.8 * h: return bgr, False
    mg = int(margin_mm / 25.4 * dpi)
    return bgr[max(0, y0 - mg):min(h, y1 + mg), max(0, x0 - mg):min(w, x1 + mg)].copy(), True


def clean_page(bgr, dpi, straighten=True, clean=True, holes=True, mode='color', crop=False):
    """una pagina pronta. -> (immagine BGR o grigia, dict con quello che e' stato fatto)"""
    info = {'gradi': 0.0, 'buchi': 0, 'ritagliata': False}
    if bgr.ndim == 3 and bgr.shape[2] == 4: bgr = bgr[:, :, :3]
    border = None
    if straighten:
        a = skew_angle(bgr, dpi)
        if a:
            g = _gray(bgr); fill = int(np.percentile(g, 90))
            if abs(a) <= STORTA:
                bgr = rotate(bgr, a, fill)
            elif crop:
                bgr, border = straighten_big(bgr, dpi, a, fill, with_border=True)
            else:
                bgr = straighten_big(bgr, dpi, a, fill)
            info['gradi'] = round(a, 2)
    raw = bgr
    out = flatten(bgr, dpi, mode) if clean else (_gray(bgr) if mode in ('gray', 'bw') else bgr)
    if holes:
        out, info['buchi'] = remove_holes(out, dpi, raw=raw)
    if crop:
        out, info['ritagliata'] = crop_small(out, dpi, border=border)
    return out, info


def read_lines(bgr, turn=True):
    """il testo della pagina, per il PDF cercabile. -> (righe, k): righe = [(testo, x0, y0, x1, y1)] con le posizioni
    in frazioni della pagina GIA' GIRATA di k quarti di giro (np.rot90(pagina, k) e' la pagina dritta). Senza motore
    di lettura: ([], 0)."""
    try:
        import ocr
        if not ocr.available(): return [], 0
    except Exception:
        return [], 0
    img = bgr if bgr.ndim == 3 else cv2.cvtColor(bgr, cv2.COLOR_GRAY2BGR)
    best = dritta = (-1.0, 0, [], 1, 1)
    for k in ((0, 1, 2, 3) if turn else (0,)):
        im = np.ascontiguousarray(np.rot90(img, k)); h, w = im.shape[:2]
        f = min(1.0, 2600.0 / max(h, w))
        sm = cv2.resize(im, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else im
        with ocr._LOCK:
            lines = ocr._run(sm)
        sc = sum(len(l['t']) * l['c'] for l in lines if l['c'] >= 0.5)
        if sc > best[0]: best = (sc, k, lines, sm.shape[1], sm.shape[0])
        if k == 0: dritta = best
        if k == 0 and sc >= 120: break                                   # si legge bene cosi': e' dritta
        if k == 1 and best[0] >= 120: break
    if best[1] and (best[0] < 25 or best[0] < 1.5 * dritta[0]): best = dritta      # (5.34) due parole lette a fatica (una cartolina scritta a mano) non bastano per girare la pagina
    sc, k, lines, w, h = best
    out = []
    for l in lines:
        b = l['box']; x0, y0, x1, y1 = b[:, 0].min() / w, b[:, 1].min() / h, b[:, 0].max() / w, b[:, 1].max() / h
        if l['c'] >= 0.5 and x1 > x0 and y1 > y0: out.append((l['t'], float(x0), float(y0), float(x1), float(y1)))
    return out, k
