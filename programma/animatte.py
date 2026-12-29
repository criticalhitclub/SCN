"""SCN - la sagoma di TUTTO quello che sta sul vetro, per i fotogrammi dell'animazione (stop motion).

    sagoma(bgr, dpi, forza=50, vuoto=None) -> (alpha, info)

Niente si raddrizza, si sposta o si ritaglia: l'alpha e' grande come la scansione e ogni pixel sta dove stava.

Come lavora:
  1. il coperchio: il colore si legge sul giro del vetro, poi diventa una superficie liscia (non e' mai uniforme);
  2. si entra dal coperchio verso l'interno finche' il tono cambia PIANO (vignettatura, ombre morbide) e ci si ferma dove
     cambia di colpo (il bordo di una cosa) o dove il colore non e' piu' quello del coperchio in ombra. Quello che
     resta e' oggetto, e tutto cio' che l'oggetto racchiude e' oggetto;
  3. su un coperchio chiaro le stampe trovate da engine.find_prints fanno da controllo: se il motore vede carta dove qui si e'
     tolto, la carta torna;
  4. il bordo morbido si ricava dai colori veri, alla risoluzione piena, solo nella fascia del contorno.
Regola: mai inventare, mai mangiare. Nel dubbio il pixel resta e 'sicuro' diventa False."""
import cv2, numpy as np
import engine

LAVORO_DPI = 150.0        # la decisione (cosa e' oggetto) si prende qui; il bordo si rifinisce a risoluzione piena
MIN_MM2 = 3.0             # sotto quest'area (e corto) e' polvere
MIN_LUNGO_MM = 6.0        # un filo, un rametto: sottile ma lungo


def _disco(r):
    r = max(1, int(round(r)))
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def _lab(bgr):
    """Lab in scala 0-255 per la luce e centrata sullo zero per il colore, senza gli arrotondamenti a 8 bit"""
    x = cv2.cvtColor(bgr.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    x[..., 0] *= 2.55
    return x


def _colore_coperchio(lab, mm):
    """(colore, quota del giro) del coperchio: il tono liscio piu' diffuso lungo il giro del vetro"""
    H, W = lab.shape[:2]
    b = max(4, int(round(1.0 * mm)))
    h, w = H // b, W // b
    if h < 3 or w < 3: return np.median(lab.reshape(-1, 3), 0), 0.0
    q = lab[:h * b, :w * b].reshape(h, b, w, b, 3)
    med = q.mean((1, 3)); dev = q.std((1, 3)).max(-1)
    giro = np.zeros((h, w), bool); g = max(1, min(int(round(4 * mm / b)), min(h, w) // 4))
    giro[:g] = giro[-g:] = True; giro[:, :g] = giro[:, -g:] = True
    c = med[giro]; liscio = dev[giro] < 6.0
    if liscio.sum() < 6: return np.median(c, 0), 0.0
    p = c[liscio]
    k = np.round(p / np.float32([16, 5, 5])).astype(int)
    _, inv, cnt = np.unique(k, axis=0, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    best, voto = None, -1.0
    for i in np.argsort(-cnt, kind='stable')[:6]:
        c0 = np.median(p[inv == i], 0)
        d = np.abs(c - c0)
        dentro = (d[:, 0] < 20) & (d[:, 1] < 4) & (d[:, 2] < 4) & liscio
        n = dentro.mean()
        v = n * (1.0 if np.hypot(c0[1], c0[2]) < 7 else 0.6)          # un coperchio e' neutro, la carta quasi mai
        if v > voto: best, voto, quota = np.median(c[dentro], 0) if dentro.any() else c0, v, n
    return best, float(quota)


def _superficie(lab, seme, base):
    """il coperchio come superficie liscia: polinomio di 2o grado sui soli punti di coperchio, piu' lo scarto locale"""
    H, W = lab.shape[:2]
    st = max(1, int(max(H, W) / 300))
    yy, xx = np.mgrid[0:H:st, 0:W:st].astype(np.float32)
    def mat(x, y): return np.stack([np.ones_like(x), x, y, x * x, y * y, x * y], -1)
    X = mat(xx.ravel() / W, yy.ravel() / H); v = lab[::st, ::st].reshape(-1, 3); m = seme[::st, ::st].ravel().copy()
    if m.sum() < 150: return np.broadcast_to(np.float32(base), lab.shape).copy()
    m0 = m.copy()
    for _ in range(4):
        # piccola penalita': dove non c'e' coperchio da misurare la superficie non scappa via
        A = X[m]; y = v[m] - base
        R = np.diag([0, 1, 1, 2, 2, 2]).astype(np.float32) * 0.01 * len(A)
        co = np.linalg.solve(A.T @ A + R * 0.1 + 1e-6 * np.eye(6, dtype=np.float32), A.T @ y)
        r = np.abs(v - base - X @ co).max(1)
        m = m0 & (r < max(4.0, 2.5 * float(np.median(r[m]))))
        if m.sum() < 150: break
    hh, ww = yy.shape
    s = (X @ co).reshape(hh, ww, 3) + np.float32(base)
    res = np.where(m[:, None], v - (X @ co) - base, 0).reshape(hh, ww, 3).astype(np.float32)
    pes = m.reshape(hh, ww).astype(np.float32)
    sg = max(hh, ww) / 25.0                                              # ~1 cm su un A4
    den = cv2.GaussianBlur(pes, (0, 0), sg)
    s = s + cv2.GaussianBlur(res, (0, 0), sg) / (den[..., None] + 0.05)
    return cv2.resize(s.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)


def _pendenza(lab):
    """quanto cambia il tono da un pixel all'altro (la luce una volta, il colore due)"""
    s = cv2.GaussianBlur(lab, (0, 0), 0.7)
    g = np.zeros(lab.shape[:2], np.float32)
    k = np.float32([[-0.5, 0, 0.5]])
    for c, w in ((0, 1.0), (1, 2.0), (2, 2.0)):
        gx = cv2.filter2D(s[..., c], -1, k, borderType=cv2.BORDER_REPLICATE)
        gy = cv2.filter2D(s[..., c], -1, k.T, borderType=cv2.BORDER_REPLICATE)
        g = np.maximum(g, w * cv2.magnitude(gx, gy))
    return g


def _isole(seme, pen, mm):
    """i pezzi di 'coperchio' chiusi tutt'attorno da un bordo, anche debole: un foglio bianco sul coperchio bianco e' liscio e quasi dello stesso
    tono, e si riconosce solo cosi'. Un'ombra sfuma e non si chiude. -> (etichette, area di ognuno, [quelli da guardare])"""
    muro = max(1.8, 4.0 * float(np.percentile(pen[seme], 75))) if seme.any() else 1.8
    libero = cv2.erode((seme & (pen < muro)).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3)), borderType=cv2.BORDER_REPLICATE)      # un varco di un pixel nel bordo non conta
    n, lb, st, _ = cv2.connectedComponentsWithStats(libero, connectivity=4)
    giro = np.zeros(n, bool)
    for r_ in (lb[0], lb[-1], lb[:, 0], lb[:, -1]): giro[np.unique(r_)] = True
    giro[0] = True
    return lb, st, giro, [i for i in np.flatnonzero(~giro & (st[:, 4] > (8 * mm) ** 2))]


def _riempi(m, poco=0):
    """tutto cio' che l'oggetto racchiude (senza arrivare ai bordi della scansione) e' oggetto; anche un
    forellino sul bordo della scansione, se e' piu' piccolo di 'poco' pixel"""
    H, W = m.shape
    n, lb, st, _ = cv2.connectedComponentsWithStats((m == 0).astype(np.uint8), connectivity=4)
    if n < 2: return m.copy()
    x, y, w, h = st[:, 0], st[:, 1], st[:, 2], st[:, 3]
    chiuso = (x > 0) & (y > 0) & (x + w < W) & (y + h < H)
    chiuso |= st[:, 4] < poco; chiuso[0] = False
    out = m.copy(); out[chiuso[lb]] = 1
    return out


def _da_coperchio(libero, sicuro, r):
    """la parte di 'libero' che si raggiunge dal coperchio sicuro passando solo per varchi larghi piu' di 2r: da una
    crepa di un pixel nel bordo di una stampa non si entra"""
    # (si collegano i CENTRI dei dischi: due dischi ai due lati di un muro sottile possono toccarsi in una crepa)
    d = _disco(r) if r >= 1 else np.ones((1, 1), np.uint8)
    centri = cv2.erode(libero, d, borderType=cv2.BORDER_REPLICATE)
    n, lb = cv2.connectedComponents(centri, connectivity=4)
    ok = np.bincount(lb[sicuro & (centri > 0)], minlength=n) > 0; ok[0] = False
    fuori = cv2.dilate(ok[lb].astype(np.uint8), d) & libero
    # quello che l'apertura ha smussato (angoli, strettoie) torna, ma solo li' attorno
    # (un passo per volta, senza scavalcare una linea sottile: la linea puo' essere l'unico segno di una carta bianca)
    cr = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    for _ in range(int(1.5 * r) + 1 if r >= 1 else 0): fuori = cv2.dilate(fuori, cr) & libero
    return fuori


def _via_ombra(dentro, lab, sup, mm, TC):
    """il filo d'ombra di contatto (grigio neutro, piu' scuro del coperchio) attorno a carta di un colore uniforme: si toglie
    solo se la carta li' dietro ha una tinta sua e il filo no, e solo fino a 0,7 mm"""
    s = cv2.GaussianBlur(lab, (0, 0), 0.5)
    di = cv2.distanceTransform(cv2.copyMakeBorder(dentro, 1, 1, 1, 1, cv2.BORDER_REPLICATE), cv2.DIST_L2, 5)[1:-1, 1:-1]
    nucleo = (di > 1.1 * mm).astype(np.float32); sg = max(1.0, 0.6 * mm)
    w = cv2.GaussianBlur(nucleo, (0, 0), sg) + 1e-6
    ab = s[..., 1:] - sup[..., 1:]
    F = cv2.GaussianBlur(ab * nucleo[..., None], (0, 0), sg) / w[..., None]
    F2 = cv2.GaussianBlur((ab * ab).sum(-1) * nucleo, (0, 0), sg) / w
    q = (F * F).sum(-1)
    piena = (q > max(5.0, 2 * TC) ** 2) & (F2 - q < 0.25 * q) & (w > 0.02)       # tinta vera e uniforme
    r = s[..., 0] / np.maximum(sup[..., 0], 1)
    # carta senza una tinta sua ma di un tono unito: il filo d'ombra e' piu' scuro di lei
    L = s[..., 0]; Lf = cv2.GaussianBlur(L * nucleo, (0, 0), sg) / w; Lv = cv2.GaussianBlur(L * L * nucleo, (0, 0), sg) / w - Lf * Lf
    unita = ~piena & (Lv < 16) & (F2 - q < 4) & (w > 0.02) & (L < Lf - 10) & ((ab * ab).sum(-1) < TC * TC)
    ombra = (unita | piena & ((ab * F).sum(-1) < 0.45 * q)) & (r > 0.6) & (r < 1.02) & (dentro > 0) & (di <= 0.75 * mm)
    via = (dentro == 0).astype(np.uint8); cr = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    for _ in range(int(np.ceil(0.75 * mm))):
        nuovo = cv2.dilate(via, cr) & ombra.astype(np.uint8)
        nuovo |= via
        if (nuovo == via).all(): break
        via = nuovo
    return (1 - via).astype(np.uint8), piena


def _bordo(bgr, dentro, tinta, fm):
    """alpha alla risoluzione piena: nella fascia del contorno il colore vero dice quanto c'e' di oggetto e quanto di
    fondo. dentro = maschera di lavoro (0/1), fm = pixel pieni per pixel di lavoro; tinta = dove la carta ha un colore suo e
    uniforme: li' conta solo la tinta, cosi' il filo d'ombra (grigio) non passa per carta"""
    H, W = bgr.shape[:2]
    m = cv2.resize(dentro.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR) if fm != 1 else dentro.astype(np.float32)
    if fm > 1.05: m = cv2.GaussianBlur(m, (0, 0), 0.5 * fm)
    duro = (m > 0.5).astype(np.uint8)
    alpha = duro * np.uint8(255)
    if not duro.any(): return alpha
    if tinta is not None and tinta.any(): tinta = cv2.resize(tinta.astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST)
    else: tinta = None
    ri, re = 2.4 * fm + 0.3, 1.1 * fm                                      # il contorno di lavoro sta dal lato di fuori
    sg = 1.3 * fm + 0.5
    pad = int(np.ceil(re + 4 * sg)) + 3
    T = 512
    for y0 in range(0, H, T):
        for x0 in range(0, W, T):
            Y0, X0, Y1, X1 = max(0, y0 - pad), max(0, x0 - pad), min(H, y0 + T + pad), min(W, x0 + T + pad)
            d = duro[Y0:Y1, X0:X1]
            if d.all() or not d.any(): continue
            di = cv2.distanceTransform(d, cv2.DIST_L2, 5); do = cv2.distanceTransform(1 - d, cv2.DIST_L2, 5)
            I = bgr[Y0:Y1, X0:X1].astype(np.float32)
            cf = (di > ri).astype(np.float32); cb = (do > re).astype(np.float32)
            def media(c, s):
                w = cv2.GaussianBlur(c, (0, 0), s)
                return cv2.GaussianBlur(I * c[..., None], (0, 0), s) / (w[..., None] + 1e-6), w
            F, wf = media(cf, sg); B, wb = media(cb, sg)
            v = F - B; q = (v * v).sum(-1)
            a = ((I - B) * v).sum(-1) / (q + 1e-3)
            # un pixel lontano dal fondo quanto l'oggetto e' oggetto, anche se di un altro colore (foto piena di dettagli)
            a = np.maximum(a, np.sqrt(((I - B) ** 2).sum(-1) / (q + 1e-3)))
            if tinta is not None and tinta[Y0:Y1, X0:X1].any():
                ab = _lab(bgr[Y0:Y1, X0:X1])[..., 1:]
                def med2(c, w): return cv2.GaussianBlur(ab * c[..., None], (0, 0), sg) / (w[..., None] + 1e-6)
                Fc, Bc = med2(cf, wf), med2(cb, wb); vc = Fc - Bc
                ac = ((ab - Bc) * vc).sum(-1) / ((vc * vc).sum(-1) + 1e-3)
                a = np.where((tinta[Y0:Y1, X0:X1] > 0) & ((vc * vc).sum(-1) > 25), ac, a)
            a = np.clip((a - 0.06) / 0.86, 0, 1)
            # rampa geometrica dove i colori non bastano (carta e fondo quasi uguali, cose piu' sottili della fascia)
            g = np.clip(0.5 + np.where(d > 0, di - 0.5, 0.5 - do) / 1.6, 0, 1)
            f = np.clip((np.sqrt(q) - 8.0) / 10.0, 0, 1) * (wf > 0.01) * (wb > 0.01)
            a = a * f + g * (1 - f)
            a = np.where(di > ri, 1.0, np.where(do > re, 0.0, a))
            r = (slice(y0 - Y0, y0 - Y0 + min(T, H - y0)), slice(x0 - X0, x0 - X0 + min(T, W - x0)))
            alpha[y0:y0 + T, x0:x0 + T] = np.round(a[r] * 255).astype(np.uint8)
    return alpha


RETTA = 0.95              # (5.34) quanta parte del suo rettangolo riempie una stampa: li' un'area bianca come il coperchio e' carta. Tra 0,9 e questa e' un disegno quasi quadrato solo se il buco ha inchiostro tutto attorno
PALLIDO = 'an object with almost the tone of the lid: kept'


def _tutti_fogli(dentro, mm):
    """(5.34) ogni cosa trovata ha quattro lati dritti e riempie il suo rettangolo? (piu' di 4 cm di lato: sotto, i gradini dei pixel contano troppo)"""
    for c in cv2.findContours(dentro.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        w, h = cv2.minAreaRect(c)[1]
        if min(w, h) < 40 * mm or cv2.contourArea(c) < 0.985 * w * h: return False
    return True


def _carta_li(liscia, dL, dentro, q, m2, vicino, segno, TL, mm):
    """(5.34) nel riquadro q di una stampa manca qualcosa: e' carta chiara non vista, o soltanto il coperchio che si vede agli angoli di un disegno tondo? La carta ha un
    lato: un segno di bordo lungo il riquadro lontano da quello che si e' gia' tenuto, o un tono suo, anche appena diverso da quello subito fuori"""
    orlo = (cv2.dilate(m2, _disco(1.5 * mm)) > 0) & (dentro > 0) & (cv2.erode(dentro, _disco(1)) == 0); scuro = cv2.dilate((dL < -6 * TL).astype(np.uint8), _disco(1.5 * mm)) > 0
    if not orlo.any() or scuro[orlo].mean() < 0.95: return True              # il confine con quello che manca non e' tutto inchiostro: un oggetto che sfuma nel chiaro
    via = cv2.dilate(dentro, _disco(1.0 * mm)) == 0; lato = vicino & via
    if lato.sum() < 2 * mm: return True                                      # troppo poco per dirlo: resta il dubbio
    if segno[lato].mean() > 0.12: return True
    largo = cv2.dilate(lato.astype(np.uint8), _disco(3 * mm)) > 0; lon = cv2.distanceTransform(1 - q, cv2.DIST_L2, 5); den = cv2.distanceTransform(q, cv2.DIST_L2, 5); via = cv2.dilate(dentro, _disco(2.0 * mm)) == 0
    qui, la = largo & via & (den > 1.0 * mm) & (den < 2.5 * mm), largo & via & (lon > 1.0 * mm) & (lon < 2.5 * mm)          # subito di qua e subito di la': la luce che un disegno scuro toglie alla carta attorno sfuma, un lato fa un gradino
    if min(qui.sum(), la.sum()) < 100: return False
    v = float(np.median(liscia[qui][:, 0]) - np.median(liscia[la][:, 0])); return v > 1.2 or v < -3.5          # vicino all'inchiostro la carta e' un poco piu' scura (fino a tre livelli), mai piu' chiara


def _dentro_inchiostro(z, dL, riq, TL, mm):
    """(5.34) il buco z (nel riquadro riq) ha inchiostro tutto attorno? Il bianco di una fotografia confina quasi sempre anche col suo margine, chiaro"""
    x, y, w, h = riq; v = int(2.5 * mm) + 2; x0, y0 = max(0, x - v), max(0, y - v); d = dL[y0:y + h + v, x0:x + w + v]; m = np.zeros(d.shape, np.uint8); m[y - y0:y - y0 + h, x - x0:x - x0 + w] = z
    scuro = cv2.dilate((d < -6 * TL).astype(np.uint8), _disco(1.5 * mm)); orlo = (cv2.dilate(m, _disco(1)) > 0) & (m == 0); return bool(scuro[orlo].mean() > 0.97)


def sagoma(bgr, dpi, *, forza=50, vuoto=None):
    """La sagoma di tutto quello che sta sul vetro. bgr uint8 HxWx3; alpha uint8 HxW, stessa posizione.
    info: oggetti, coperto (0-1), sicuro, nota (inglese)."""
    if bgr.ndim == 2: bgr = cv2.cvtColor(bgr, cv2.COLOR_GRAY2BGR)
    H, W = bgr.shape[:2]; dpi = float(dpi) if dpi and dpi > 0 else 150.0
    forza = float(np.clip(forza, 0, 100))
    dubbi = []; note = []
    def tutto(perche):
        return np.full((H, W), 255, np.uint8), dict(oggetti=1, coperto=1.0, sicuro=False, nota=perche)
    s = min(1.0, LAVORO_DPI / dpi)
    w_, h_ = max(1, int(round(W * s))), max(1, int(round(H * s)))
    pic = cv2.resize(bgr, (w_, h_), interpolation=cv2.INTER_AREA) if s < 1 else bgr
    mm = dpi * s / 25.4
    if min(h_, w_) < 12: return tutto('scan too small to tell lid and object apart: everything kept')
    lab = _lab(pic)
    liscia = cv2.GaussianBlur(lab, (0, 0), max(0.7, 0.14 * mm))

    # ---- il coperchio
    vlab = isole = None
    if vuoto is not None:
        if vuoto.ndim == 2: vuoto = cv2.cvtColor(vuoto, cv2.COLOR_GRAY2BGR)
        if abs(vuoto.shape[0] - H) <= 2 and abs(vuoto.shape[1] - W) <= 2:
            vlab = cv2.GaussianBlur(_lab(cv2.resize(vuoto, (w_, h_), interpolation=cv2.INTER_AREA)), (0, 0), max(0.7, 0.14 * mm))
        else: note.append('empty-glass scan has another size: not used')
    lid, quota = _colore_coperchio(liscia, mm)
    if vlab is not None:
        d = liscia - vlab
        giu = np.abs(d).max(-1) < 14
        off = np.median(d[giu], 0) if giu.mean() > 0.02 else np.zeros(3, np.float32)
        sup = vlab + off.astype(np.float32); lid = np.median(sup.reshape(-1, 3)[::7], 0); quota = max(quota, 0.5)
    else:
        cr = float(np.hypot(lid[1], lid[2]))
        if quota < 0.12: return tutto('no lid seen around the edge of the scan: everything kept')
        if quota < 0.3 and (lid[0] < 170 or cr > 5): return tutto('hardly any lid seen around the edge: everything kept')
        if 6.5 < cr < 24 and lid[0] > 120:
            return tutto('the edge of the scan has the colour of paper, not of a lid: everything kept')
        d = np.abs(liscia - lid)
        pen = _pendenza(lab)
        seme = (d[..., 0] < 22) & (d[..., 1] < 4) & (d[..., 2] < 4) & (pen < 5)
        isole = _isole(seme, pen, mm)
        if isole[3] and isole[2][isole[0]][seme].mean() > 0.1:
            # il coperchio e' quello che arriva al giro del vetro: un'isola con un altro tono non deve piegare la superficie verso di se'
            lb, _, giro, chi = isole; s0 = _superficie(liscia, seme & giro[lb] & (lb > 0), lid)
            for i in chi:
                z = lb == i
                if abs(float(np.median((liscia[..., 0] - s0[..., 0])[z]))) > 3.0: seme &= cv2.dilate(z.astype(np.uint8), _disco(2)) == 0
        sup = _superficie(liscia, seme, lid)
    if quota < 0.25: dubbi.append('little lid visible around the edge')
    chiaro = lid[0] > 70                                                     # su un fondo nero le ombre non si vedono

    # ---- quanto un pixel e' diverso dal coperchio (il coperchio in ombra perde luce, non cambia tinta)
    dL = liscia[..., 0] - sup[..., 0]
    k = np.clip(liscia[..., 0] / np.maximum(sup[..., 0], 1), 0, 1) if chiaro else 1.0
    col = np.sqrt((liscia[..., 1] - sup[..., 1] * k) ** 2 + (liscia[..., 2] - sup[..., 2] * k) ** 2)
    vic = (np.abs(dL) < 12) & (col < 4)
    if vic.sum() < 50: vic = np.abs(dL) <= np.percentile(np.abs(dL), 10)
    sL = 1.4826 * float(np.median(np.abs(dL[vic]))) + 0.2
    sC = float(np.median(col[vic])) + 0.1
    f = 2.0 ** ((50.0 - forza) / 80.0) * (0.75 if vlab is not None else 1.0)
    TL = max(6.0 * f, 3.5 * sL); TC = max(2.6 * f, 3.0 * sC)
    if isole is None: pen = _pendenza(lab)
    sP = float(np.percentile(pen[vic], 90))
    G0 = max(4.5 * (150.0 / max(100.0, dpi * s)) ** 0.7 * 2.0 ** ((50.0 - forza) / 150.0), 1.6 * sP)
    diverso = (np.abs(dL) > TL) | (col > TC)
    forte = (col > TC) | (dL > 1.3 * TL)
    forte |= (dL < -0.55 * sup[..., 0]) if chiaro else (np.abs(dL) > TL)
    sicuro_cop = ~diverso & (pen < G0)
    if sicuro_cop.sum() < 30: return tutto('no empty glass found: everything kept')
    libero = (~forte & (pen < G0)).astype(np.uint8)
    seme = cv2.erode(sicuro_cop.astype(np.uint8), _disco(0.5 * mm), borderType=cv2.BORDER_REPLICATE)
    n, lb, st, _ = cv2.connectedComponentsWithStats(seme, connectivity=4)
    # e' coperchio cio' che arriva al giro del vetro
    tocca = np.zeros(n, bool)
    for r_ in (lb[0], lb[-1], lb[:, 0], lb[:, -1]): tocca[np.unique(r_)] = True
    tocca[0] = False
    tocca_px = tocca[lb]
    fuori = _da_coperchio(libero, tocca_px, int(round(0.35 * mm)))

    # ---- un foglio chiuso dal suo bordo, piu' chiaro del coperchio (un'ombra non schiarisce), o un oggetto pallido e neutro: attorno a lui c'e' coperchio
    for i in isole[3] if isole else ():
        z = isole[0] == i; q = float(np.median(dL[z]))
        if fuori[z].mean() < 0.002 or not (q > max(3.0, 3 * sL) or chiaro and q < -TL): continue
        z = z.astype(np.uint8); x, y, w, h = cv2.boundingRect(z); v_ = int(2 * mm) + 2; r_ = (slice(max(0, y - v_), y + h + v_), slice(max(0, x - v_), x + w + v_)); z = z[r_]
        piena = _riempi(cv2.copyMakeBorder(z, 1, 1, 1, 1, cv2.BORDER_CONSTANT))[1:-1, 1:-1]
        if q < 0:                                                        # l'ombra stretta tra due cose e' chiusa dalle cose, non dal coperchio
            orlo = (cv2.dilate(piena, _disco(1.2 * mm)) > 0) & (cv2.dilate(piena, _disco(0.5 * mm)) == 0)
            if (fuori[r_][orlo] == 0).mean() > 0.3:
                if isole[1][i, 4] > (10 * mm) ** 2: dubbi.append('part of a light object may be missing')
                continue
        fuori[r_][cv2.dilate(piena, _disco(2)) > 0] = 0
        dubbi.append(PALLIDO)

    # ---- una zona PIATTA piu' scura del coperchio, tolta come ombra: un'ombra sfuma, un cartoncino grigio no
    tolta = (fuori > 0) & (np.abs(dL) > TL)
    if tolta.any():
        piatta = cv2.GaussianBlur(lab[..., 0], (0, 0), 0.5 * mm)
        gx = cv2.Sobel(piatta, cv2.CV_32F, 1, 0, scale=0.125); gy = cv2.Sobel(piatta, cv2.CV_32F, 0, 1, scale=0.125)
        z = (tolta & (cv2.magnitude(gx, gy) * mm < 1.5 + 2.0 * sL)).astype(np.uint8)
        z = cv2.morphologyEx(z, cv2.MORPH_OPEN, _disco(1.5 * mm))
        n, lb, st, _ = cv2.connectedComponentsWithStats(z)
        for i in range(1, n):
            if st[i, 4] < (5 * mm) ** 2: continue
            gi = (lb == i).astype(np.uint8)
            # il confine sta sul salto piu' netto tra la zona piatta e il coperchio, non dove finisce l'ombra
            v_ = int(3 * mm) + 2; x, y, w, h = st[i, :4]
            r_ = (slice(max(0, y - v_), min(h_, y + h + v_)), slice(max(0, x - v_), min(w_, x + w + v_)))
            lon = cv2.distanceTransform(1 - gi[r_], cv2.DIST_L2, 5)
            seg = np.where(gi[r_] > 0, 2, np.where((~tolta[r_] & (fuori[r_] > 0)) | (lon > 2.5 * mm), 1, 0)).astype(np.int32)
            seg[(fuori[r_] == 0) & (gi[r_] == 0) & forte[r_]] = 3
            pp = cv2.convertScaleAbs(cv2.GaussianBlur(pic[r_], (0, 0), 0.7))
            cv2.watershed(np.ascontiguousarray(pp), seg)
            zona = np.zeros((h_, w_), np.uint8); zona[r_] = cv2.dilate((seg == 2).astype(np.uint8), _disco(1)) & (seg != 3)
            fuori[r_][(seg == 1) & (lon < 2.0 * mm)] = 1
            anello = cv2.morphologyEx(zona, cv2.MORPH_GRADIENT, _disco(1)) > 0
            pm = cv2.dilate(pen, _disco(0.4 * mm))
            if (pm[anello] > 0.5 * G0).mean() < 0.6: continue               # senza un bordo: vignettatura, macchia
            fuori[zona > 0] = 0
            dubbi.append('a flat grey area could be an object: kept')
    # si e' entrati in un oggetto da una fessura? quello che sta oltre una strettoia e non somiglia al coperchio torna
    # (o in un contorno sottile: carta bianca su coperchio bianco, si vede solo la riga del bordo)
    for largo in (0.7, 2.0):
        oltre = fuori & (1 - _da_coperchio(libero, tocca_px, int(round(largo * mm))))
        oltre = cv2.morphologyEx(oltre, cv2.MORPH_OPEN, _disco(0.7 * mm))
        n, lb, st, _ = cv2.connectedComponentsWithStats(oltre, connectivity=4)
        if n < 2: continue
        strano = np.bincount(lb.ravel(), weights=(np.abs(dL) > TL).ravel(), minlength=n) / st[:, 4]
        pieno = (fuori == 0).astype(np.uint8)
        sottile = pieno & (1 - cv2.morphologyEx(pieno, cv2.MORPH_OPEN, _disco(0.6 * mm), borderType=cv2.BORDER_REPLICATE))
        orlo = (oltre > 0) & (cv2.erode(oltre, _disco(1)) == 0)
        riga = cv2.dilate(sottile, _disco(1.0 * mm)) > 0
        q_ = np.bincount(lb[orlo & riga], minlength=n) / np.maximum(np.bincount(lb[orlo], minlength=n), 1)
        torna = (st[:, 4] > (4 * mm) ** 2) & ((q_ > 0.35) | ((strano > 0.4) & (largo < 1.5))); torna[0] = False
        if torna.any():
            fuori[cv2.dilate(torna[lb].astype(np.uint8), _disco(0.8 * mm)) > 0] = 0
            dubbi.append(PALLIDO)
    dentro = _riempi((fuori == 0).astype(np.uint8), (3 * mm) ** 2)
    # una macchia pallida del coperchio: piccola, appena diversa e senza un bordo
    pallida = ((dentro > 0) & (col < 2.2 * TC) & (np.abs(dL) < 1.3 * TL)).astype(np.uint8)
    n, lb, st, _ = cv2.connectedComponentsWithStats(pallida, connectivity=4)
    if n > 1:
        ester = (cv2.dilate((dentro == 0).astype(np.uint8), _disco(1)) > 0) & (pallida > 0)
        c1 = np.bincount(lb[ester], minlength=n); p1 = np.bincount(lb[ester], weights=pen[ester], minlength=n)
        via = (c1 > 0) & (p1 < 0.6 * G0 * np.maximum(c1, 1)) & (st[:, 4] < (5 * mm) ** 2) & (c1 ** 2 > 2.0 * st[:, 4])
        via[0] = False
        if via.any():
            dentro[via[lb]] = 0
            resti = dentro & (1 - cv2.morphologyEx(dentro, cv2.MORPH_OPEN, _disco(0.5 * mm), borderType=cv2.BORDER_REPLICATE))
            resti &= cv2.dilate(via[lb].astype(np.uint8), _disco(1.0 * mm)) & (np.abs(dL) < 1.3 * TL)
            dentro[resti > 0] = 0
    # i pixel di pendenza attorno al vuoto della polvere e del rumore: via cio' che non ha corpo
    n, lb, st, _ = cv2.connectedComponentsWithStats(dentro, connectivity=8)
    if n > 1:
        idx = lb.ravel()
        massimo = np.zeros(n, np.float32)
        np.maximum.at(massimo, idx[idx > 0], np.maximum(np.abs(dL) / TL, col / TC).ravel()[idx > 0])
        lungo = np.hypot(st[:, 2], st[:, 3]) / mm
        tieni = ((st[:, 4] >= MIN_MM2 * f * mm * mm) | ((lungo > MIN_LUNGO_MM * f) & (massimo > 2.0))) & (massimo > 1.0)
        # la riga scura che molti scanner lasciano lungo il bordo della scansione
        spess = np.minimum(st[:, 2], st[:, 3]) / mm
        orlata = (st[:, 0] == 0) | (st[:, 1] == 0) | (st[:, 0] + st[:, 2] == w_) | (st[:, 1] + st[:, 3] == h_)
        tieni &= ~(orlata & (spess < 1.0))
        tieni[0] = False
        dentro = tieni[lb].astype(np.uint8)

    # ---- le stampe che vede il motore, su un coperchio chiaro: la carta tolta torna
    if chiaro and lid[0] > 180 and mm > 1.5:
        try:
            s2 = min(1.0, 100.0 / (dpi * s))
            p2 = cv2.resize(pic, None, fx=s2, fy=s2, interpolation=cv2.INTER_AREA) if s2 < 1 else pic
            trovate = engine.find_prints(p2, dpi * s * s2)[0]
        except Exception: trovate = []
        for tr in trovate:
            (cx, cy), (bw, bh), an = tr[0]
            sx, sy = w_ / p2.shape[1], h_ / p2.shape[0]
            q = np.zeros((h_, w_), np.uint8)
            lato = 1.2 * mm                                                  # il riquadro del motore e' largo mezzo mm
            pts = cv2.boxPoints(((cx * sx, cy * sy), (max(1, bw * sx - 2 * lato), max(1, bh * sy - 2 * lato)), an))
            cv2.fillPoly(q, [np.round(pts).astype(np.int32)], 1)
            ar = int(q.sum()); manca = q & (1 - dentro)
            if not ar: continue
            if dentro[q > 0].mean() < 0.5: continue                          # non e' la stessa cosa: non si inventa
            m2 = cv2.morphologyEx(manca, cv2.MORPH_OPEN, _disco(0.8 * mm))
            if m2.sum() > 0.004 * ar:
                # torna solo se il lato del riquadro ha un segno di bordo: un oggetto non rettangolare resta com'e'
                orlo = cv2.morphologyEx(cv2.dilate(q, _disco(1.6 * mm)), cv2.MORPH_GRADIENT, _disco(1.2 * mm)) > 0
                vicino = orlo & (cv2.dilate(m2, _disco(3 * mm)) > 0)
                segno = cv2.dilate((pen > max(2.2, 1.3 * sP)).astype(np.uint8), _disco(0.5 * mm)) > 0
                if vicino.any() and segno[vicino].mean() > 0.6:
                    dentro = _riempi(dentro | q); dubbi.append('paper almost as white as the lid: its box is kept')
                elif dentro[q > 0].mean() > 0.9 and _carta_li(liscia, dL, dentro, q, m2, vicino, segno, TL, mm): dubbi.append('part of a light object may be missing')

    # ---- un buco che mostra il coperchio (manico, anello, dita chiuse)
    n, lb, st, _ = cv2.connectedComponentsWithStats(dentro, connectivity=8)
    quanti = n - 1
    buchi = ((dentro > 0) & (cv2.morphologyEx((~diverso & (pen < G0)).astype(np.uint8), cv2.MORPH_OPEN, _disco(1.0 * mm)) > 0)).astype(np.uint8)
    if quanti and buchi.any():
        nb, lbb, sb, _ = cv2.connectedComponentsWithStats(buchi)
        for i in range(1, nb):
            if sb[i, 4] < (3 * mm) ** 2: continue
            x, y, w, h = sb[i, :4]
            z = lbb[y:y + h, x:x + w] == i
            o = lb[y:y + h, x:x + w][z][0]
            cs, _ = cv2.findContours((lb == o).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            c = max(cs, key=cv2.contourArea); (_, (rw, rh), _) = cv2.minAreaRect(c)
            rett = cv2.contourArea(c) / max(1.0, rw * rh); rett = rett > RETTA or rett > 0.9 and not _dentro_inchiostro(z, dL, (x, y, w, h), TL, mm)
            dl = dL[y:y + h, x:x + w][z]; dc = col[y:y + h, x:x + w][z]
            uguale = abs(float(dl.mean())) < 1.5 + sL and float(dc.mean()) < 0.8 + sC and float(dl.std()) < 1.0 + 1.5 * sL
            if uguale and not rett and chiaro:
                gi = cv2.dilate((lbb == i).astype(np.uint8), _disco(1.0 * mm)) & libero
                dentro[gi > 0] = 0
            elif uguale and not rett: dubbi.append('a hole may show the empty glass: kept as object')

    tinta = None
    if chiaro and quanti: dentro, tinta = _via_ombra(dentro, lab, sup, mm, TC)
    if tinta is not None:                                                    # briciole d'ombra rimaste staccate
        n2, l2, s2_, _ = cv2.connectedComponentsWithStats(dentro, connectivity=4)
        if n2 - 1 > quanti:
            t2 = (s2_[:, 4] >= MIN_MM2 * mm * mm) | (np.hypot(s2_[:, 2], s2_[:, 3]) > MIN_LUNGO_MM * mm)
            t2[0] = False; dentro = t2[l2].astype(np.uint8)
    alpha = _bordo(bgr, dentro, tinta, 1.0 / s)
    coperto = float(np.count_nonzero(alpha >= 128)) / alpha.size
    # (5.34) un foglio bianco sul coperchio bianco: il tono e' quasi lo stesso, ma se quello che si e' trovato e' un rettangolo pieno il foglio e' quello. Senza questo ogni
    # disegno su carta portava il segno rosso, anche tagliato giusto. La nota resta
    if dubbi and set(dubbi) == {PALLIDO} and _tutti_fogli(dentro, mm): dubbi = []; note.append(PALLIDO)
    if quanti == 0: note.insert(0, 'empty glass')
    else:
        note.insert(0, '%d object%s, cut by difference from the %s' % (quanti, '' if quanti == 1 else 's',
                    'empty glass scan' if vlab is not None else 'lid' if chiaro else 'dark background (lid open or black)'))
    if coperto > 0.97: dubbi.append('almost no lid left')
    nota = '; '.join(note + list(dict.fromkeys(dubbi)))
    return alpha, dict(oggetti=int(quanti), coperto=round(coperto, 4), sicuro=not dubbi, nota=nota)


# ---------------------------------------------------------------- le ricette delle stampe, per le animazioni fatte di foto e carta
# il nome della ricetta nel motore (engine.TIPI_FORZABILI) -> quanta carta in piu' di 'sagoma' puo' tenere: un bordo bianco come il
# coperchio la sagoma puo' non vederlo, il resto della carta si'
STAMPE = {'dritta': .12, 'bordo': .35, 'dentellata': .35, 'stondata': .12, 'ovale': .12, 'poligono': .12, 'forma': .12}
PERSA = 0.03              # carta in meno della sagoma: oltre, quella ricetta non e' per questa stampa


def _nel_vuoto(pezzo, al, ogg, dpi):
    """la ricetta ha messo il lato fuori dalla cosa, dove non c'e' nessun bordo? E' una striscia di coperchio, non carta che la sagoma non vedeva"""
    s = min(1.0, LAVORO_DPI / dpi); mm = dpi * s / 25.4
    def giu(m): return (cv2.resize(m.astype(np.uint8) * 255, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) > 127).astype(np.uint8)
    a, o = giu(al > 127), giu(ogg); lon = cv2.distanceTransform(1 - o, cv2.DIST_L2, 5); orlo = (a > 0) & (cv2.erode(a, _disco(1), borderType=cv2.BORDER_REPLICATE) == 0)
    fuori = orlo & (lon > 0.35 * mm)
    if fuori.sum() < max(10 * mm, 0.08 * orlo.sum()): return False
    p = cv2.resize(pezzo, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA) if s < 1 else pezzo
    pen = cv2.dilate(_pendenza(_lab(p)), _disco(0.25 * mm)); q = float(np.median(pen[fuori]))
    if q < 2.2: return True
    # a meno di due millimetri dalla cosa: e' la sua ombra, se il salto vero sta sul bordo della cosa (un bordo bianco e' piu' largo di cosi')
    qui = (o > 0) & (cv2.erode(o, _disco(1), borderType=cv2.BORDER_REPLICATE) == 0); vicino = cv2.dilate(fuori.astype(np.uint8), _disco(2.0 * mm)) > 0
    return float(np.percentile(lon[fuori], 95)) < 1.8 * mm and (qui & vicino).any() and q < 0.85 * float(np.median(pen[qui & vicino]))


def _dalla_sagoma(al0, trovate, tipo, mm):
    """le stampe che find_prints non ha visto (due che si toccano, un vetro affollato) ma che la sagoma ha gia' staccate: il loro riquadro"""
    d = (cv2.morphologyEx((al0 > 127).astype(np.uint8), cv2.MORPH_OPEN, _disco(1.5 * mm))); c = np.zeros_like(d); o = []
    for tr in trovate: cv2.fillPoly(c, [np.round(cv2.boxPoints(tr[0])).astype(np.int32)], 1)
    n, lb, st, _ = cv2.connectedComponentsWithStats(d)
    for i in range(1, n):
        x, y, w, h, ar = st[i]
        if min(w, h) < 20 * mm: continue
        z = (lb[y:y + h, x:x + w] == i).astype(np.uint8)
        if c[y:y + h, x:x + w][z > 0].mean() > 0.2: continue
        q = max(cv2.findContours(z, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE, offset=(int(x), int(y)))[0], key=cv2.contourArea); (cx, cy), (bw, bh), an = cv2.minAreaRect(q)
        if min(bw, bh) >= 20 * mm and ar > (0.6 if tipo in ('ovale', 'poligono', 'forma') else 0.93) * bw * bh: o.append((((cx, cy), (bw + mm, bh + mm), an), q))
    return o


def sagoma_stampe(bgr, dpi, tipo, *, forza=50, lucchetto=None):
    """Come sagoma(), ma ogni stampa trovata nel fotogramma si taglia con la ricetta 'tipo' del motore e il suo contorno torna DOVE STAVA:
    niente si raddrizza o si sposta. Una stampa a cui la ricetta non va bene, e tutto quello che stampa non e', tengono la sagoma.
    lucchetto: engine.LAST_CUT e' uno solo per processo. info: come sagoma, piu' stampe (trovate) e riuscite"""
    import contextlib
    al0, info = sagoma(bgr, dpi, forza=forza); info = dict(info, stampe=0, riuscite=0)
    if bgr.ndim == 2: bgr = cv2.cvtColor(bgr, cv2.COLOR_GRAY2BGR)
    H, W = al0.shape; mm = dpi / 25.4
    if tipo not in STAMPE: return al0, info
    s = min(1.0, 100.0 / dpi)
    with lucchetto or contextlib.nullcontext():
        try: trovate, bg, con = engine.find_prints(cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else bgr, dpi * s)
        except Exception: trovate, bg, con = [], None, None
    trovate = [(tuple((v[0] / s, v[1] / s) for v in tr[0][:2]) + (tr[0][2],),) for tr in trovate]; trovate += _dalla_sagoma(al0, trovate, tipo, mm)
    info['stampe'] = len(trovate); out = al0.copy(); fatte = []; tenute = []
    for tr in trovate:
        (cx, cy), (bw, bh), an = tr[0]; box = cv2.boxPoints(((cx, cy), (bw, bh), an)); m = 8 * mm
        x0, y0 = (max(0, int(v)) for v in box.min(0) - m); x1, y1 = (min(l, int(np.ceil(v))) for v, l in zip(box.max(0) + m, (W, H)))
        q = np.zeros((y1 - y0, x1 - x0), np.uint8); r = (slice(y0, y1), slice(x0, x1))
        cv2.fillPoly(q, [np.round(cv2.boxPoints(((cx - x0, cy - y0), (bw + 5 * mm, bh + 5 * mm), an))).astype(np.int32)], 1)          # la stampa e l'ombra che le sta attorno
        try:
            pezzo = np.ascontiguousarray(bgr[r])
            with lucchetto or contextlib.nullcontext():
                _, al, _ = engine.straighten_and_cut(pezzo, dpi, ((cx - x0, cy - y0), (bw, bh), an), bg, con, tipo=tipo); lc = dict(engine.LAST_CUT)
            if not (lc.get('tipo') or {}).get('riuscito') or lc.get('_tr') is None: raise ValueError('non trovato')
            M = engine._canvas_H(lc['_tr']); al = cv2.copyMakeBorder(al, 1, 1, 1, 1, cv2.BORDER_CONSTANT); M = M @ np.float64([[1, 0, -1], [0, 1, -1], [0, 0, 1]])
            al = cv2.warpPerspective(al, M, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR)
            # le stesse misure che decidono: niente carta persa (mezzo millimetro di bordo e' ombra), niente coperchio inventato
            ogg = ((al0[r] > 127) & (q > 0)).astype(np.uint8); area = float(ogg.sum()); dentro = cv2.erode(ogg, _disco(.5 * mm)) if min(bw, bh) > 8 * mm else ogg
            if area and (float((dentro & (al < 128)).sum()) > PERSA * area or float(((al > 127) & (ogg == 0)).sum()) > STAMPE[tipo] * area): raise ValueError('non torna')
            if not (al > 127).any() or area and _nel_vuoto(pezzo, al, ogg, dpi): raise ValueError('vuoto')
        except Exception: tenute.append((r, q)); continue
        fatte.append((r, q, al))
    prima = out.copy()
    for r, q, _ in fatte: out[r][q > 0] = 0
    for r, q in tenute: out[r] = np.maximum(out[r], np.where(q > 0, prima[r], 0))           # la vicina che resta com'era non perde il lembo
    for r, _, al in fatte: out[r] = np.maximum(out[r], al)
    info['riuscite'] = len(fatte); return out, info


# ---------------------------------------------------------------- (5.34) gli strumenti dell'editor (EDIT CUT-OUT): gli stessi del laboratorio di taglio, per una sagoma libera.
# Cambiano solo l'alfa, mai i pixel, e solo attorno alla pennellata: il resto dell'alfa torna identico, byte per byte
def _linea(forma, P, x0, y0):
    """quanto dista ogni pixel del riquadro dal centro della pennellata"""
    t = np.full(forma, 255, np.uint8); q = np.round((P - [x0, y0]) * 16).astype(np.int32)
    cv2.polylines(t, [q.reshape(-1, 1, 2)], False, 0, 1, cv2.LINE_8, 4)
    for u in q[[0, -1]]:
        x, y = int(round(u[0] / 16)), int(round(u[1] / 16))
        if 0 <= x < forma[1] and 0 <= y < forma[0]: t[y, x] = 0
    return cv2.distanceTransform(t, cv2.DIST_L2, 5) if (t == 0).any() else np.full(forma, 1e6, np.float32)


def _morbido(bgr, m):
    """la maschera m (0/1) col bordo morbido (0-1) messo sul cambio vero di colore, fino a due pixel di qua o di la'. Dove i due lati sono dello
    stesso colore resta il bordo di m"""
    d = m.astype(np.uint8); di = cv2.distanceTransform(d, cv2.DIST_L2, 5); do = cv2.distanceTransform(1 - d, cv2.DIST_L2, 5)
    I = bgr.astype(np.float32); cf, cb = (di > 2.2).astype(np.float32), (do > 2.2).astype(np.float32)
    def media(c):
        w = cv2.GaussianBlur(c, (0, 0), 1.8); return cv2.GaussianBlur(I * c[..., None], (0, 0), 1.8) / (w[..., None] + 1e-6), w
    F, wf = media(cf); B, wb = media(cb); v = F - B; q = (v * v).sum(-1); a = ((I - B) * v).sum(-1) / (q + 1e-3)
    a = np.clip((a - .06) / .86, 0, 1); g = np.clip(.5 + np.where(d > 0, di - .5, .5 - do) / 1.6, 0, 1)
    f = np.clip((np.sqrt(q) - 12) / 14, 0, 1) * (wf > .01) * (wb > .01); a = a * f + g * (1 - f)
    return np.where(di > 2.2, 1., np.where(do > 2.2, 0., a)).astype(np.float32)


def _materia(bgr, al, lon, r, mm, forza, piu, qui):
    """la cosa che sta sotto il centro del pennello, seguita fin dove cambia (0/1): il colore non e' piu' uno dei suoi, o c'e' un bordo. Al massimo due
    raggi oltre la pennellata, come nel laboratorio. forza: quanto puo' essere debole un bordo e fermarla lo stesso; qui: dove si e' premuto"""
    lab = cv2.GaussianBlur(_lab(bgr), (0, 0), .7); pen = _pendenza(_lab(bgr)); x = lab * np.float32([1, 2, 2]); z = 2.0 ** ((50 - forza) / 40)
    T, G = 26 * z, 9 * z; cuore = lon <= max(.8, .35 * r); p = x[cuore]
    if len(p) < 1: return np.zeros(al.shape, np.uint8)
    if len(p) > 6000: p = p[::len(p) // 6000 + 1]
    k = min(5, max(1, len(p) // 8)); cv2.setRNGSeed(4321)                         # stesso tratto, stesso risultato
    if k > 1: _, e, c = cv2.kmeans(np.ascontiguousarray(p), k, None, (3, 20, .5), 2, cv2.KMEANS_PP_CENTERS); peso = np.bincount(e.ravel(), minlength=k) / len(p)
    else: c, peso = p.mean(0, keepdims=True), np.ones(1)
    tieni = peso >= (.05 if piu else .15)
    if piu:                                                                       # si passa anche sul fondo: quello non si aggiunge, se sotto c'e' altro
        via = (al < 10) & (lon > r + 2) & (lon < 5 * r + 6)
        if via.sum() > 30:
            lontani = np.linalg.norm(c - np.median(x[via], 0), axis=1) > T
            if peso[lontani].sum() >= .2: tieni &= lontani
    else:                                                                         # si toglie la cosa su cui si e' premuto: se la mano scappa sul disegno, il disegno resta
        yy, xx = np.ogrid[:al.shape[0], :al.shape[1]]; v = x[(xx - qui[0]) ** 2 + (yy - qui[1]) ** 2 <= max(1.5, .5 * r) ** 2]
        if len(v): tieni &= np.bincount(((v[:, None] - c[None]) ** 2).sum(-1).argmin(1), minlength=k) >= .08 * len(v)
    if not tieni.any(): return np.zeros(al.shape, np.uint8)
    dist = np.min([((x - v) ** 2).sum(-1) for v in c[tieni]], 0); simile = dist < T * T; dentro = cuore & simile
    if dentro.any(): G = max(G, 1.2 * float(np.percentile(pen[dentro], 90)))      # un tratteggio e' pieno di bordi suoi
    libero = (simile & (pen < G) & (lon <= 3 * r) | dentro).astype(np.uint8); _, lb = cv2.connectedComponents(libero, connectivity=4)
    si = np.zeros(lb.max() + 1, bool); si[np.unique(lb[dentro])] = True; si[0] = False; m = si[lb].astype(np.uint8)
    # fin qui ci si e' fermati un passo prima del bordo: dove il cambio e' netto si arriva a meta' strada tra i due colori, e nelle punte strette
    dist = np.sqrt(dist); alto = cv2.dilate(dist.astype(np.float32), _disco(3)); netto = (alto > 2 * T) & (dist < .5 * alto); meta = (netto & (lon <= 3 * r)).astype(np.uint8) | m; cr = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    for _ in range(int(min(8, max(3, r / 2)))): m = cv2.dilate(m, cr) & meta
    if not piu:                                                                   # le punte: la stessa cosa che, oltre la portata, continua piu' stretta del pennello (fino a un pixel) tra due bordi. Dove si riallarga ci si ferma
        tutta = (netto | simile & (pen < G)).astype(np.uint8); q = max(2., r); larga = cv2.distanceTransform((cv2.distanceTransform(cv2.copyMakeBorder(tutta, 1, 1, 1, 1, cv2.BORDER_REPLICATE), cv2.DIST_L2, 5)[1:-1, 1:-1] <= q).astype(np.uint8), cv2.DIST_L2, 5) <= q
        code = tutta & ~larga & (lon <= 8 * r) | m
        _, lb = cv2.connectedComponents(code, connectivity=4); si = np.zeros(lb.max() + 1, bool); si[np.unique(lb[m > 0])] = True; si[0] = False; m = si[lb].astype(np.uint8)
    # i forellini: un granello nel bianco; tra i segni di un pennarello, quelli che ha anche lo scontorno automatico (tre millimetri)
    n, lb, st, _ = cv2.connectedComponentsWithStats(1 - m, connectivity=4); poco = st[:, 4] < ((3 * mm) ** 2 if piu else max(4., (.35 * mm) ** 2)); poco[0] = False
    bordo = np.unique(np.concatenate([lb[0], lb[-1], lb[:, 0], lb[:, -1]])); poco[bordo] = False; m[poco[lb]] = 1; return m


def _segui(bgr, al, lon, r, mm, forza, piu, qui):
    m = _materia(bgr, al, lon, r, mm, forza, piu, qui)
    if not m.any(): return al
    c = _morbido(bgr, m); vic = cv2.dilate(m, _disco(3)) > 0; c3 = np.ones((3, 3), np.uint8)
    if piu:
        o = np.maximum(al, np.round(c * 255).astype(np.uint8)); u = cv2.morphologyEx(((al > 127) | (c > .5)).astype(np.uint8), cv2.MORPH_CLOSE, c3, borderType=cv2.BORDER_REPLICATE)
        o[(cv2.erode(u, c3, borderType=cv2.BORDER_REPLICATE) > 0) & vic] = 255; return o          # niente riga tra quello che c'era e quello che arriva
    o = np.minimum(al, np.round((1 - c) * 255).astype(np.uint8)); k = (o > 127).astype(np.uint8)
    # il filo rimasto tra quello che si toglie e quello che era gia' fuori
    orlo = (cv2.dilate(m, _disco(2)) > 0) & (cv2.dilate((al < 128).astype(np.uint8), _disco(2)) > 0); n, lb = cv2.connectedComponents(k, connectivity=8)
    altro = np.bincount(lb[~orlo], minlength=n) == 0; altro[0] = False; k[altro[lb]] = 0; o[altro[lb]] = 0; o[vic & (cv2.dilate(k, c3) == 0)] = 0; return o


def _calamita(bgr, al, lon, r):
    """dentro la pennellata il confine va sul cambio vero tra cio' che resta e cio' che va via (spartiacque, come nel laboratorio)"""
    fascia = lon <= r; dentro = al > 127; s = np.zeros(al.shape, np.int32); s[dentro & ~fascia] = 2; s[~dentro & ~fascia] = 1
    if not (s == 1).any() or not (s == 2).any(): return al
    cv2.watershed(np.ascontiguousarray(cv2.GaussianBlur(bgr, (0, 0), .7)), s); m = (s == 2) | (s == -1) & dentro
    m[0], m[-1], m[:, 0], m[:, -1] = dentro[0], dentro[-1], dentro[:, 0], dentro[:, -1]              # watershed lascia -1 tutt'attorno al riquadro
    o = al.copy(); o[fascia] = np.round(_morbido(bgr, m) * 255).astype(np.uint8)[fascia]; return o


def _liscia(al, lon, r, mm, quanto):
    """il contorno sotto il pennello, liscio come una curva: si muovono i punti del contorno, non si sfoca, cosi' un segno sottile resta"""
    z = 4 if al.size < 3e6 else 2; H, W = al.shape; g = (cv2.resize(al, (W * z, H * z), interpolation=cv2.INTER_LINEAR) > 127).astype(np.uint8)
    cs, ge = cv2.findContours(g, cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE)
    if ge is None: return al
    sg = max(1.2, .9 * mm * quanto) * z; n = int(np.ceil(3 * sg)); ker = np.exp(-.5 * (np.arange(-n, n + 1) / sg) ** 2); ker /= ker.sum(); giri = []; mosso = False
    def media(v): return np.stack([np.convolve(np.take(v[:, i], np.arange(-n, len(v) + n), mode='wrap'), ker, 'valid') for i in (0, 1)], 1)
    for c, q in zip(cs, ge[0]):
        p = c.reshape(-1, 2).astype(np.float64); l = lon[np.clip((p[:, 1] / z).astype(int), 0, H - 1), np.clip((p[:, 0] / z).astype(int), 0, W - 1)]
        w = np.clip((r - l) / max(1., .35 * r), 0, 1); w = w * w * (3 - 2 * w); piano = 0; su = q[3]; nuovo = c
        while su >= 0: piano += 1; su = ge[0][su][3]
        if len(p) >= 8 * z and w.any():
            a = media(p); a = 2 * a - media(a); mosso = True                      # due passate: la curva non si stringe
            nuovo = np.round(p * (1 - w[:, None]) + a * w[:, None]).astype(np.int32).reshape(-1, 1, 2)
        giri.append((piano, c, nuovo))
    if not mosso: return al
    giri.sort(key=lambda v: v[0])                                                 # pieno, buco, isola nel buco...
    def rifai(i):
        t = np.zeros_like(g)
        for v in giri:
            buco = v[0] % 2; cv2.fillPoly(t, [v[i]], 0 if buco else 255)
            if buco: cv2.polylines(t, [v[i]], True, 255, 1)                       # la riga di un buco e' ancora oggetto
        return cv2.resize(t, (W, H), interpolation=cv2.INTER_AREA).astype(np.int16)
    return np.clip(al + (rifai(2) - rifai(1)), 0, 255).astype(np.uint8)           # solo la differenza: dove il contorno non si e' mosso non cambia niente


STRUMENTI = ('add', 'erase', 'snap', 'smooth')


def ritocca(bgr, al, dpi, cosa, punti, raggio, forza=50, quanto=1.):
    """una pennellata intelligente sull'alfa: add / erase (seguono la cosa fino al suo bordo), snap (il taglio va sul bordo vero), smooth.
    bgr e al grandi uguali; punti (n x 2) e raggio in pixel -> l'alfa nuova. Fuori dalla portata della pennellata e' identica"""
    P = np.asarray(punti, np.float64).reshape(-1, 2); H, W = al.shape; r = max(1., float(raggio)); mm = dpi / 25.4
    m = int(np.ceil((8 * r if cosa == 'erase' else 3 * r if cosa == 'add' else r) + 8 + (3 * mm if cosa == 'smooth' else 0) + (2 * r if cosa == 'add' else 0)))
    x0, y0 = (max(0, int(v) - m) for v in P.min(0)); x1, y1 = (min(l, int(v) + m + 1) for v, l in zip(P.max(0), (W, H)))
    if x1 - x0 < 8 or y1 - y0 < 8: return al.copy()
    q = (slice(y0, y1), slice(x0, x1)); a = al[q].copy(); lon = _linea(a.shape, P, x0, y0)
    if cosa == 'smooth': n = _liscia(a, lon, r, mm, float(np.clip(quanto, .1, 1)))
    elif cosa == 'snap': n = _calamita(np.ascontiguousarray(bgr[q]), a, lon, r)
    else: n = _segui(np.ascontiguousarray(bgr[q]), a, lon, r, mm, float(np.clip(forza, 0, 100)), cosa == 'add', P[0] - [x0, y0])
    o = al.copy(); o[q] = n; return o
