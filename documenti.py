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


# La ricerca fine originale arriva a 6 + 0,5 gradi.
_SMALL_SKEW = 6.5


def skew_angle(bgr, dpi):
    """gradi di cui la pagina e' ruotata (positivo = antiorario), dalle righe di testo. 0 se non si capisce."""
    f = min(1.0, 75.0 / max(dpi, 1))
    g = cv2.resize(_gray(bgr), None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    m = ink_mask(g, 75)
    if m.mean() < 0.002: return 0.0
    h, w = m.shape; c = (w / 2, h / 2); mf = m.astype(np.float32)

    def score(a):
        r = cv2.warpAffine(mf, cv2.getRotationMatrix2D(c, a, 1.0), (w, h), flags=cv2.INTER_LINEAR)
        p = r.sum(1); return float(((p[1:] - p[:-1]) ** 2).sum())      # righe nette = profilo a gradini

    cand = np.arange(-6.0, 6.01, 0.5); sc = [score(a) for a in cand]
    a0 = float(cand[int(np.argmax(sc))])
    fine = np.arange(a0 - 0.5, a0 + 0.51, 0.1); sf = [score(a) for a in fine]
    # Un quaderno sul vetro puo' superare i 6 gradi. Il rettangolo dell'inchiostro
    # suggerisce un solo altro angolo, da confermare con le righe del testo.
    # Ignora il bordo del vetro solo nella stima, mai nell'immagine salvata.
    margin = 10  # circa 3 mm a 75 dpi
    inner = m[margin:-margin, margin:-margin]
    if inner.size and cv2.countNonZero(inner) >= 0.002 * m.size:
        _, (rw, rh), angle = cv2.minAreaRect(cv2.findNonZero(inner))
        angle = (angle + 45) % 90 - 45
        if min(rw, rh) >= 75 and _SMALL_SKEW < abs(angle) <= 35:
            wide = np.arange(angle - 0.8, angle + 0.81, 0.1)
            scores = [score(a) for a in wide]
            i = int(np.argmax(scores))
            if abs(wide[i]) > _SMALL_SKEW and scores[i] > 2 * max(max(sc), max(sf)):
                return -float(wide[i])
    best = float(fine[int(np.argmax(sf))])
    if max(sf) < 1.15 * score(0.0) or abs(best) < 0.12: return 0.0     # gia' dritta, o niente righe chiare
    return -best                                                       # la pagina e' ruotata dell'opposto di cio' che la raddrizza


def rotate(bgr, angle, fill=255):
    """per inclinazioni forti allarga la tela per conservare gli angoli; i triangoli scoperti diventano bianchi"""
    if abs(angle) < 1e-3: return bgr
    h, w = bgr.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), -angle, 1.0)
    if abs(angle) > _SMALL_SKEW:
        nw, nh = np.ceil(np.abs(M[:, :2]) @ [w, h]).astype(int)
        M[:, 2] += ((nw - w) / 2, (nh - h) / 2)
        w, h = int(nw), int(nh)
    return cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=(fill, fill, fill) if bgr.ndim == 3 else fill)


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


def crop_small(bgr, dpi, margin_mm=5.0, glass=None):
    """un foglio piccolo sul vetro: si ritaglia sul contenuto se occupa molto meno della scansione. -> (img, ritagliato)"""
    m = ink_mask(bgr, dpi); h, w = m.shape
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    if glass is not None:
        # Dopo la rotazione il bordo del vetro cade dentro la pagina e sembra
        # inchiostro. Escludilo solo dalla maschera del ritaglio (margine 5 mm).
        cv2.polylines(m, [glass], True, 0, max(2, round(6 * dpi / 25.4)))
        # Ignora polvere isolata, senza cancellare i tratti sottili di una riga.
        k = max(3, round(dpi / 25.4))  # 1 mm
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
    glass = None
    if straighten:
        a = skew_angle(bgr, dpi)
        if a:
            g = _gray(bgr); fill = int(np.percentile(g, 90))
            h, w = bgr.shape[:2]
            bgr = rotate(bgr, a, fill); info['gradi'] = round(a, 2)
            if crop and abs(a) > _SMALL_SKEW:
                center = (bgr.shape[1] / 2, bgr.shape[0] / 2)
                glass = np.rint(cv2.boxPoints((center, (w, h), a))).astype(np.int32)
    raw = bgr
    out = flatten(bgr, dpi, mode) if clean else (_gray(bgr) if mode in ('gray', 'bw') else bgr)
    if holes:
        out, info['buchi'] = remove_holes(out, dpi, raw=raw)
    if crop:
        out, info['ritagliata'] = crop_small(out, dpi, glass=glass)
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
    best = (-1.0, 0, [], 1, 1)
    for k in ((0, 1, 2, 3) if turn else (0,)):
        im = np.ascontiguousarray(np.rot90(img, k)); h, w = im.shape[:2]
        f = min(1.0, 2600.0 / max(h, w))
        sm = cv2.resize(im, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else im
        with ocr._LOCK:
            lines = ocr._run(sm)
        sc = sum(len(l['t']) * l['c'] for l in lines if l['c'] >= 0.5)
        if sc > best[0]: best = (sc, k, lines, sm.shape[1], sm.shape[0])
        if k == 0 and sc >= 120: break                                   # si legge bene cosi': e' dritta
        if k == 1 and best[0] >= 120: break
    sc, k, lines, w, h = best
    out = []
    for l in lines:
        b = l['box']; x0, y0, x1, y1 = b[:, 0].min() / w, b[:, 1].min() / h, b[:, 0].max() / w, b[:, 1].max() / h
        if l['c'] >= 0.5 and x1 > x0 and y1 > y0: out.append((l['t'], float(x0), float(y0), float(x1), float(y1)))
    return out, k
