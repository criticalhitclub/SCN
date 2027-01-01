"""SCN - motore: ricerca delle stampe, raddrizzatura e scontorno (lo scanner si comanda da scanners.py)."""
import os, re, time, json, math
import numpy as np
import cv2

BED_W_IN, BED_H_IN = 8.5, 11.7      # aggiornate da set_bed() con le misure vere dello scanner in uso
HERE = os.path.dirname(os.path.abspath(__file__))


# ------------------------------------------------------------------ scanner
from scanners import ScannerBusy  # noqa: E402  (compatibilita')

# (4.17) Windows: un file aperto in Excel, in un visualizzatore o dall'antivirus non si puo' sostituire per un attimo
# ("Accesso negato" / "utilizzato da un altro processo", visto nei log su catalogo.csv e sui PNG). Prima di arrendersi
# si riprova per ~3 s; vale per tutte le scritture "file.tmp -> file" dell'app (catalogo, metadati, XMP, stato).
if os.name == 'nt' and not getattr(os.replace, '_scn_retry', False):
    _os_replace = os.replace

    def _replace_retry(src, dst, *a, **k):
        for i in range(12):
            try:
                return _os_replace(src, dst, *a, **k)
            except PermissionError:
                if i == 11: raise
                time.sleep(0.25)
    _replace_retry._scn_retry = True
    os.replace = _replace_retry


def set_bed(w_in, h_in):
    """Misure del vetro dello scanner in uso (pollici). Lette dallo scanner o dall'immagine intera."""
    global BED_W_IN, BED_H_IN
    if w_in and h_in and 2 < w_in < 40 and 2 < h_in < 40:
        BED_W_IN, BED_H_IN = float(w_in), float(h_in)


class Scanner:
    """Compatibilita' con la versione classica: qualsiasi scanner WIA (non solo Epson)."""

    def __init__(self, log=print, retries=3, wait=1.0, device_id=None):
        import scanners
        self._s = scanners.WiaScanner(device_id, log=log, retries=retries, wait=wait)
        self.name = self._s.name; set_bed(*self._s.bed)

    def scan(self, dpi, x_in=0.0, y_in=0.0, w_in=0, h_in=0, path=None, color=True):
        tmp = path or os.path.join(HERE, '_tmp_scan.png')
        self._s.scan(dpi, x_in, y_in, w_in, h_in, tmp, color=color)
        arr = cv2.imdecode(np.fromfile(tmp, np.uint8), cv2.IMREAD_COLOR if color else cv2.IMREAD_GRAYSCALE)
        if path is None:
            try: os.remove(tmp)
            except OSError: pass
        return arr


# ------------------------------------------------------------------ ricerca stampe
def detect_prints(gray, dpi, min_in=1.0):
    """Trova le stampe sul vetro. Ritorna [(rect_ruotato, contorno)] in pixel dell'immagine data."""
    k = max(3, int(dpi / 50) | 1)
    g = cv2.GaussianBlur(gray, (k, k), 0)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0); gy = cv2.Sobel(g, cv2.CV_32F, 0, 1)
    edges = (cv2.magnitude(gx, gy) > 18).astype(np.uint8) * 255
    border = np.concatenate([g[:5].ravel(), g[-5:].ravel(), g[:, :5].ravel(), g[:, -5:].ravel()])
    bg = float(np.median(border))
    diff = (np.abs(g.astype(np.int16) - bg) > 14).astype(np.uint8) * 255
    m = cv2.bitwise_or(edges, diff)
    m[:3, :] = 0; m[-3:, :] = 0; m[:, :3] = 0; m[:, -3:] = 0
    c = max(3, int(dpi * 0.06))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c, c)))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(m); cv2.drawContours(filled, cs, -1, 255, -1)
    o = max(3, int(dpi * 0.04))
    filled = cv2.morphologyEx(filled, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (o, o)))
    cs, _ = cv2.findContours(filled, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for cnt in cs:
        r = cv2.minAreaRect(cnt)
        w, h = r[1]
        if min(w, h) < min_in * dpi: continue
        if cv2.contourArea(cnt) / max(1.0, w * h) < 0.75: continue
        out.append((r, cnt))
    out.sort(key=lambda x: (round(x[0][0][1] / (dpi * 2)), x[0][0][0]))
    return out


def to_gray(img):
    return img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def to_bgr(img):
    return img if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def background_model(img):
    """Colore dello sfondo sul vetro, in Lab, e se fa contrasto con la carta
    (cartoncino nero o colorato) oppure no (coperchio bianco).
    Prima cerca un cartoncino colorato (le stampe d'epoca non sono mai così sature), poi uno scuro,
    altrimenti prende il colore più diffuso."""
    small = cv2.resize(to_bgr(img), (240, max(1, int(240 * img.shape[0] / img.shape[1]))), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    h, w = small.shape[:2]
    ring = np.zeros((h, w), bool); b = max(3, int(0.06 * min(h, w)))
    ring[:b] = ring[-b:] = True; ring[:, :b] = ring[:, -b:] = True
    ring = ring.reshape(-1)
    # (4.98, buste arancioni) uno sfondo colorato o scuro sta SOTTO le foto: arriva fino ai bordi del vetro. Un oggetto
    # colorato o scuro posato sul coperchio bianco (una busta arancione, una foto scura grande) no: senza questo
    # controllo diventava lui lo "sfondo" e sul vetro non si trovava piu' niente.
    chroma = np.hypot(lab[:, 1] - 128, lab[:, 2] - 128)
    sat = chroma > 28
    if sat.mean() > 0.15:
        ab = (lab[sat][:, 1:] // 8).astype(np.int32); keys = ab[:, 0] * 100 + ab[:, 1]
        vals, counts = np.unique(keys, return_counts=True); mode = vals[np.argmax(counts)]
        c = np.array([mode // 100, mode % 100], np.float32) * 8 + 4
        near = sat.copy(); near[sat] = np.hypot(lab[sat][:, 1] - c[0], lab[sat][:, 2] - c[1]) < 14
        if near.mean() > 0.12 and near[ring].mean() > 0.35:
            return np.median(lab[near], 0).astype(np.float32), True
    dark = lab[:, 0] < 70
    if dark.mean() > 0.25 and dark[ring].mean() > 0.35:
        return np.median(lab[dark], 0).astype(np.float32), True
    # colore piu' diffuso: lo cerco sul BORDO del vetro, dove c'e' quasi sempre solo sfondo. Su tutto il vetro
    # tre cartoline color crema vincerebbero sul foglio bianco e verrebbero prese per sfondo (nessuna foto trovata).
    cand = lab[ring]
    q = cand.astype(np.int32) // np.array([16, 6, 6])
    keys = q[:, 0] * 10000 + q[:, 1] * 100 + q[:, 2]
    vals, counts = np.unique(keys, return_counts=True)
    bg = cand[keys == vals[np.argmax(counts)]].mean(0).astype(np.float32)
    ch = math.hypot(bg[1] - 128, bg[2] - 128)
    return bg, bool(ch > 15 or bg[0] < 110)


def back_score(img, rect):
    """Il riquadro e' il RETRO di una stampa (carta chiara quasi uniforme, con al massimo scritte e timbri) o il
    FRONTE (una fotografia)? -> dict(flat, L, std, lstd, hstd, side, weak). Misurato sull'anteprima a 100 dpi.
    side = 'back' | 'front' | 'unsure'; weak = deciso ma senza certezza (conviene chiedere al modello visivo)."""
    (cx, cy), (w, h), a = rect
    M = cv2.getRotationMatrix2D((cx, cy), a, 1.0)
    rot = cv2.warpAffine(to_bgr(img), M, (img.shape[1], img.shape[0]), flags=cv2.INTER_AREA)
    x0, y0 = int(cx - w * 0.42), int(cy - h * 0.42); x1, y1 = int(cx + w * 0.42), int(cy + h * 0.42)
    crop = rot[max(0, y0):y1, max(0, x0):x1]
    if crop.size == 0 or min(crop.shape[:2]) < 16: return dict(flat=0.0, L=0, std=0.0, lstd=0.0, hstd=0.0, back=False, side='unsure', weak=False)
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype(np.float32)
    H, W = g.shape; bs = 8; H2, W2 = H // bs * bs, W // bs * bs
    blocks = g[:H2, :W2].reshape(H2 // bs, bs, W2 // bs, bs).transpose(0, 2, 1, 3).reshape(-1, bs * bs)
    flat = float((blocks.std(1) < 6).mean())
    L = float(g.mean()); std = float(g.std())
    # Quello che distingue davvero (misurato su 120 riquadri veri dell'archivio, 10/11/2026):
    #   lstd = quanto cambia il tono a GRANDE scala (sfocato 8 px): una fotografia ha masse di chiaro e scuro
    #          (16-78), un retro no, nemmeno se e' pieno di stampa, fregi, scritte o macchie (1-13);
    #   hstd = dettaglio fine (tratti di stampa e di penna).
    # Prima un retro stampato fitto (pubblicita' dello studio: CS_0393, CS_0395) passava per fronte perche' 'pieno',
    # e un cartoncino vuoto ma grigio (CS_0399) perche' 'scuro'.
    lo = cv2.GaussianBlur(g, (0, 0), 8)
    m = 16
    lstd = float((lo[m:-m, m:-m] if min(lo.shape) > 4 * m else lo).std())
    hstd = float((g - cv2.GaussianBlur(g, (0, 0), 2.5)).std())
    weak = False
    if lstd >= 16: side = 'front'
    elif lstd < 6: side = 'back'; weak = flat < 0.6
    elif L < 110: side = 'front'; weak = True              # scuro, senza grandi masse: una foto buia, non carta
    elif hstd >= 7 and L >= 130: side = 'back'; weak = True  # tratti fitti su carta chiara: stampa o scrittura
    else: side = 'unsure'                                   # (una foto sbiadita sta qui: decide il modello visivo)
    return dict(flat=round(flat, 2), L=int(L), std=round(std, 1), lstd=round(lstd, 1), hstd=round(hstd, 1),
                back=side == 'back', side=side, weak=weak)


def box_crop(img, rect, inner=0.95):
    """Il contenuto del riquadro raddrizzato (per mostrarlo al modello visivo)."""
    (cx, cy), (w, h), a = rect
    M = cv2.getRotationMatrix2D((cx, cy), a, 1.0)
    rot = cv2.warpAffine(to_bgr(img), M, (img.shape[1], img.shape[0]), flags=cv2.INTER_AREA, borderValue=(255, 255, 255))
    x0, y0 = int(cx - w * inner / 2), int(cy - h * inner / 2); x1, y1 = int(cx + w * inner / 2), int(cy + h * inner / 2)
    return rot[max(0, y0):y1, max(0, x0):x1]


def dist_map(img, bg_lab):
    """Distanza di colore dallo sfondo: 0 sullo sfondo, alta sulla carta."""
    lab = cv2.cvtColor(to_bgr(img), cv2.COLOR_BGR2LAB).astype(np.float32)
    d = lab - bg_lab
    d[..., 0] *= 0.5                     # la luminosita' pesa meno: ombre e vignettatura non contano
    return np.sqrt((d * d).sum(2))


def _lid_surface(lab, seed):
    """Il bianco del coperchio non è uniforme (ombra verso la cerniera, vignettatura):
    lo modello con una superficie liscia (polinomio di 2° grado) stimata solo sui punti di coperchio."""
    h, w = lab.shape[:2]; st = max(1, int(max(h, w) / 300))
    sl = lab[::st, ::st].reshape(-1, 3); yy, xx = np.mgrid[0:h:st, 0:w:st]
    X = np.stack([np.ones(xx.size), xx.ravel() / w, yy.ravel() / h, (xx.ravel() / w) ** 2, (yy.ravel() / h) ** 2,
                  xx.ravel() * yy.ravel() / (w * h)], 1).astype(np.float32)
    m = seed[::st, ::st].ravel()
    coef = None
    for _ in range(3):
        if m.sum() < 200: break
        coef, *_ = np.linalg.lstsq(X[m], sl[m], rcond=None)
        res = sl - X @ coef
        r = np.sqrt((res[:, 0] * 0.8) ** 2 + (res[:, 1] * 2.5) ** 2 + (res[:, 2] * 3.0) ** 2)
        m = r < max(6.0, float(np.percentile(r[m], 70)) * 1.5)
    if coef is None: return None
    Y, Xg = np.mgrid[0:h, 0:w].astype(np.float32)
    A = np.stack([np.ones_like(Xg), Xg / w, Y / h, (Xg / w) ** 2, (Y / h) ** 2, Xg * Y / (w * h)], -1)
    return A @ coef


def dist_white(img, bg_lab, dpi=100):
    """Fondo bianco (coperchio): la carta si stacca dal bianco del coperchio per il tono (più calda/gialla),
    per la luminosità e per l'ombra sottile che lo scanner disegna lungo il bordo."""
    k = max(3, int(dpi / 50) | 1)
    lab = cv2.GaussianBlur(cv2.cvtColor(to_bgr(img), cv2.COLOR_BGR2LAB), (k, k), 0).astype(np.float32)
    seed = (np.abs(lab[..., 1] - 128) < 4) & (np.abs(lab[..., 2] - bg_lab[2]) < 5) & (lab[..., 0] > bg_lab[0] - 30)
    surf = _lid_surface(lab, seed)
    d = lab - (surf if surf is not None else bg_lab)
    col = np.sqrt((d[..., 0] * 0.8) ** 2 + (d[..., 1] * 2.5) ** 2 + (d[..., 2] * 3.0) ** 2)
    L = lab[..., 0]
    gx = cv2.Sobel(L, cv2.CV_32F, 1, 0, ksize=3); gy = cv2.Sobel(L, cv2.CV_32F, 0, 1, ksize=3)
    edge = cv2.magnitude(gx, gy) * (100.0 / dpi) ** 0.5 * 0.35
    return np.maximum(col, edge)


def dist_paper(img, bg_lab, dpi):
    """Per lo scontorno sul coperchio bianco: conta soprattutto il TONO (la carta è più calda del coperchio).
    L'ombra che la stampa proietta sul coperchio è più scura ma neutra: così non viene presa per carta."""
    k = max(3, int(dpi / 100) | 1)
    lab = cv2.GaussianBlur(cv2.cvtColor(to_bgr(img), cv2.COLOR_BGR2LAB), (k, k), 0).astype(np.float32)
    seed = (np.abs(lab[..., 1] - 128) < 4) & (np.abs(lab[..., 2] - bg_lab[2]) < 4) & (lab[..., 0] > bg_lab[0] - 25)
    surf = _lid_surface(lab, seed)
    d = lab - (surf if surf is not None else bg_lab)
    dL = np.minimum(d[..., 0], 0) * 0.15 + np.maximum(d[..., 0], 0) * 0.5
    return np.sqrt(dL ** 2 + (d[..., 1] * 2.5) ** 2 + (np.maximum(d[..., 2], 0) * 3.5) ** 2 + (np.minimum(d[..., 2], 0) * 2.0) ** 2)


def _separate(cnt, shape, dpi, min_in=1.0, fill_min=0.75, d=None, thr=None):
    """(4.67) FOTO ATTACCATE E CODE: due stampe a dentelli quasi a contatto diventano una zona sola (riempita al 71%:
    scartata, nessuna delle due veniva presa); un'ombra o una striscia attaccata a una stampa allarga il suo riquadro.
    Una zona che non e' gia' un rettangolo pieno si apre (via ponti e strisce sottili, meno di ~3 mm) e, se serve, si
    stringe passo passo finche' si divide in pezzi da foto; ogni pezzo ricresce solo dentro la zona di partenza.
    -> lista di contorni (quello di partenza se non c'e' niente da sistemare)"""
    r0 = cv2.minAreaRect(cnt); w0, h0 = r0[1]; A = cv2.contourArea(cnt)
    fill0 = A / max(1.0, w0 * h0)
    if fill0 >= 0.95: return [cnt]
    x, y, w, h = cv2.boundingRect(cnt); p = 4
    m = np.zeros((h + 2 * p, w + 2 * p), np.uint8); cv2.drawContours(m, [cnt - [x - p, y - p]], -1, 1, -1)
    side = min_in * dpi
    def pieces(mm, grow):
        # ogni pezzo: il riquadro del suo nucleo (senza ponti e code), allargato di quanto lo si e' stretto
        n, lb, st, _ = cv2.connectedComponentsWithStats(mm, 8); out = []
        for i in range(1, n):
            if st[i, cv2.CC_STAT_AREA] < 0.35 * side * side: continue
            cs, _ = cv2.findContours((lb == i).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            c = max(cs, key=cv2.contourArea); (cx, cy), (rw, rh), ra = cv2.minAreaRect(c)
            f = cv2.contourArea(c) / max(1.0, rw * rh)
            rr = ((cx + x - p, cy + y - p), (rw + 2 * grow, rh + 2 * grow), ra)
            if min(rr[1]) < side: continue
            out.append((np.int32(np.round(cv2.boxPoints(rr))).reshape(-1, 1, 2), f, rr[1][0] * rr[1][1]))
        return out
    # 1. via ponti, strisce e ombre attaccate con un collo sottile (meno di ~5 mm)
    r = max(2, int(round(0.1 * dpi)))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    op = cv2.morphologyEx(m, cv2.MORPH_OPEN, k)
    pc = pieces(op, 0)
    if len(pc) >= 2 and all(f >= max(fill_min, 0.85) for _, f, _a in pc) and sum(_a for _, _, _a in pc) >= 0.8 * A:
        return [c for c, _, _a in pc]
    if len(pc) == 1:
        c, f, ar = pc[0]
        if f >= max(fill_min, 0.85) and op.sum() >= 0.88 * A and ar < 0.93 * w0 * h0: return [c]
    # 2. la soglia piu' alta, solo dentro la zona: l'ombra sottile tra due stampe vicine (e quella attaccata a una
    #    stampa) passa sotto, la carta no (CS_0627/0630: faro e grotta, a 2 mm l'una dall'altra)
    if d is not None and thr:
        dz = d[y - p:y + h + p, x - p:x + w + p] if y - p >= 0 and x - p >= 0 else None
        if dz is not None and dz.shape == m.shape:
            for f_ in (1.6, 2.3, 3.2):
                mm = ((dz > thr * f_) & (m > 0)).astype(np.uint8)
                mm = cv2.morphologyEx(mm, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
                cs2, _ = cv2.findContours(mm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                mm = np.zeros_like(mm); cv2.drawContours(mm, cs2, -1, 1, -1)
                r3 = max(2, int(round(0.04 * dpi)))
                mm = cv2.morphologyEx(mm, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r3 + 1, 2 * r3 + 1)))
                pc = pieces(mm, 0)
                if len(pc) >= 2 and all(f >= max(fill_min, 0.85) for _, f, _a in pc) and sum(_a for _, _, _a in pc) >= 0.8 * A:
                    return [c for c, _, _a in pc]
                if len(pc) == 1 and fill0 < 0.93:
                    c, f, ar = pc[0]
                    if f >= 0.9 and mm.sum() >= 0.85 * A and ar < 0.93 * w0 * h0: return [c]
    if fill0 >= fill_min: return [cnt]
    # 3. stringere finche' si divide (stampe attaccate per un tratto lungo)
    for rr_ in range(r + 2, max(r + 3, int(0.3 * dpi)), 2):
        k2 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rr_ + 1, 2 * rr_ + 1))
        pc = pieces(cv2.erode(m, k2), rr_)
        if len(pc) >= 2:
            if all(f >= max(fill_min, 0.85) for _, f, _a in pc) and sum(_a for _, _, _a in pc) >= 0.8 * A:
                return [c for c, _, _a in pc]
            break
    return [cnt]


def detect_prints_white(img, dpi, bg_lab, min_in=1.0, thr=None, fill_min=0.75, d=None):
    if thr is None: thr = 9 * SENS                   # (4.24) SENS: la sensibilita' del LABORATORIO (1 = come sempre)
    if d is None: d = dist_white(img, bg_lab, dpi)
    m = (d > thr).astype(np.uint8) * 255
    # via le linee sottili (bordo del vetro, pieghe del coperchio): la carta è una superficie, non una riga
    t = max(3, int(dpi * 0.03) | 1)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (t, t)))
    b = max(3, int(dpi * 0.04))
    m[:b] = 0; m[-b:] = 0; m[:, :b] = 0; m[:, -b:] = 0
    c = max(3, int(dpi * 0.05))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c, c)))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(m); cv2.drawContours(filled, cs, -1, 255, -1)
    o = max(3, int(dpi * 0.06))
    filled = cv2.morphologyEx(filled, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (o, o)))
    cs, _ = cv2.findContours(filled, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []; area = img.shape[0] * img.shape[1]
    cs = [q for c0 in cs for q in (_separate(c0, img.shape, dpi, min_in, fill_min, d, thr) if cv2.contourArea(c0) > (min_in * dpi) ** 2 else [c0])]
    for cnt in cs:
        r = cv2.minAreaRect(cnt)
        w, h = r[1]
        if min(w, h) < min_in * dpi or w * h > 0.95 * area: continue      # (3.48) prima 0.6: una stampa 18x24 o piu' grande veniva scartata
        if cv2.contourArea(cnt) / max(1.0, w * h) < fill_min: continue
        out.append((r, cnt))
    out.sort(key=lambda x: (round(x[0][0][1] / (dpi * 2)), x[0][0][0]))
    return out


def detect_prints_color(img, dpi, bg_lab, min_in=1.0, thr=None, fill_min=0.75, d=None):
    if thr is None: thr = 22 * SENS
    k = max(3, int(dpi / 50) | 1)
    if d is None: d = cv2.GaussianBlur(dist_map(img, bg_lab), (k, k), 0)
    m = (d > thr).astype(np.uint8)
    # area del cartoncino: tutto cio' che sta fuori (margini bianchi del vetro) non e' una foto
    bgm = (d <= thr).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(bgm, 8)
    if n > 1:
        big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        pts = cv2.findNonZero((lab == big).astype(np.uint8))
        hull = np.zeros_like(m); cv2.fillPoly(hull, [cv2.convexHull(pts)], 1)
        hull = cv2.erode(hull, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
        m &= hull
    m *= 255
    c = max(3, int(dpi * 0.03))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c, c)))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(m); cv2.drawContours(filled, cs, -1, 255, -1)
    o = max(3, int(dpi * 0.04))
    filled = cv2.morphologyEx(filled, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (o, o)))
    cs, _ = cv2.findContours(filled, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cs = [q for c0 in cs for q in (_separate(c0, img.shape, dpi, min_in, fill_min, d, thr) if cv2.contourArea(c0) > (min_in * dpi) ** 2 else [c0])]
    out = []
    for cnt in cs:
        r = cv2.minAreaRect(cnt)
        w, h = r[1]
        if min(w, h) < min_in * dpi or w * h > 0.95 * img.shape[0] * img.shape[1]: continue
        if cv2.contourArea(cnt) / max(1.0, w * h) < fill_min: continue
        out.append((r, cnt))
    out.sort(key=lambda x: (round(x[0][0][1] / (dpi * 2)), x[0][0][0]))
    return out


def detect_at(img, dpi, bg_lab=None, contrast=None, x=0.0, y=0.0):
    """UN CLIC SULLA FOTO (3.49): trova la stampa sotto il punto cliccato nell'anteprima, anche quando il riconoscimento
    automatico non l'ha vista (carta quasi del colore del coperchio, due foto attaccate, foto enorme...).
    Usa la stessa catena del riconoscimento automatico ma con piu' soglie: prima quella normale, poi piu' fini (carta
    che si stacca poco dal coperchio), poi piu' alte (foto incollate a un'altra). Vince la prima forma da foto che
    contiene il clic.  -> rettangolo ruotato ((cx, cy), (w, h), angolo) in pixel dell'anteprima, oppure None"""
    if img.ndim != 3:
        return None
    if bg_lab is None or contrast is None:
        bg_lab, contrast = background_model(img)
    H, W = img.shape[:2]
    pt = (float(min(max(x, 0), W - 1)), float(min(max(y, 0), H - 1)))
    near = dpi * 0.15
    if contrast:
        k = max(3, int(dpi / 50) | 1)
        d = cv2.GaussianBlur(dist_map(img, bg_lab), (k, k), 0); fn = detect_prints_color
        plan = ((22, .75), (16, .75), (11, .72), (7, .7), (30, .75), (40, .75))
    else:
        d = dist_white(img, bg_lab, dpi); fn = detect_prints_white
        plan = ((9, .75), (6.5, .75), (4.5, .72), (3, .7), (13, .75), (18, .75), (25, .75))
    others = []                                                 # le altre foto (a qualsiasi soglia): il clic non deve fonderle
    for thr, fm in plan:
        for r, _ in fn(img, dpi, bg_lab, min_in=0.8, thr=thr, fill_min=fm, d=d):
            if cv2.pointPolygonTest(np.float32(cv2.boxPoints(r)), pt, False) < 0 and min(r[1]) >= dpi: others.append(r[0])
    e = dpi * 0.04
    L = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[..., 0].astype(np.float32), (0, 0), 1.0)
    g = cv2.magnitude(cv2.Sobel(L, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(L, cv2.CV_32F, 0, 1, ksize=3))
    g0 = float(np.median(g)) + 0.5

    def edge_score(r):
        # il bordo vero di una stampa e' una riga dritta e netta (carta + ombra sottile sul coperchio) lungo tutto
        # il perimetro; un contorno 'scappato' nel coperchio passa su zone piatte. Si guarda il gradiente massimo
        # in una fascia di +-2 px attorno a ogni punto del perimetro, e si prende il valore tipico (mediana).
        p = cv2.boxPoints(r); vals = []
        for i in range(4):
            a_, b_ = p[i], p[(i + 1) % 4]; n_ = max(8, int(np.hypot(*(b_ - a_)) / 2))
            t = np.linspace(0.05, 0.95, n_)[:, None]; q = a_ + (b_ - a_) * t
            xs = np.clip(q[:, 0].astype(int), 2, W - 3); ys = np.clip(q[:, 1].astype(int), 2, H - 3)
            vals.append(np.median(np.max(np.stack([g[ys + dy, xs + dx] for dy in (-2, 0, 2) for dx in (-2, 0, 2)]), 0)))
        return float(np.min(vals)) / g0                        # il lato piu' debole decide: tutti e 4 devono essere bordi

    cands = []
    for n_, (thr, fm) in enumerate(plan):
        hit = None
        for r, cnt in fn(img, dpi, bg_lab, min_in=0.8, thr=thr, fill_min=fm, d=d):
            q = cv2.pointPolygonTest(cnt, pt, True)
            if q < -near or (hit is not None and q <= hit[0]): continue
            bx, by, bw, bh = cv2.boundingRect(cnt)
            if (bx <= e) + (by <= e) + (bx + bw >= W - e) + (by + bh >= H - e) >= 3: continue   # si e' presa il coperchio
            if any(cv2.pointPolygonTest(cnt, o, False) > 0 for o in others): continue          # ha inglobato un'altra foto
            hit = (q, r)
        if hit is not None:
            if n_ == 0: return hit[1]                           # la soglia normale la vede: come il riconoscimento automatico
            cands.append(hit[1])
    if not cands:
        cands = [r for r in (_grow_paper(img, dpi, d, pt, others),) if r is not None]
    if not cands:
        return None
    return max(cands, key=edge_score)


def _grow_paper(img, dpi, d, pt, others):
    """Ultima risorsa del clic: il coperchio e' liscio e chiaro, la carta no (grana, immagine, ombra del bordo).
    Si prende la zona 'non coperchio' attorno al clic, si chiudono i buchi e si tiene la forma rettangolare."""
    H, W = img.shape[:2]
    L = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[..., 0].astype(np.float32)
    k = max(3, int(dpi * 0.05) | 1)
    mu = cv2.blur(L, (k, k)); sd = np.sqrt(np.maximum(cv2.blur(L * L, (k, k)) - mu * mu, 0))
    lidsd = float(np.median(sd[d < 3])) if (d < 3).any() else 1.0
    for f in (2.5, 1.8, 3.5):
        m = ((sd > lidsd * f + 0.6) | (d > 4)).astype(np.uint8)
        c = max(3, int(dpi * 0.12) | 1)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c, c)))
        b = max(2, int(dpi * 0.04)); m[:b] = 0; m[-b:] = 0; m[:, :b] = 0; m[:, -b:] = 0
        cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in cs:
            if cv2.pointPolygonTest(cnt, pt, False) < 0: continue
            r = cv2.minAreaRect(cnt); w, h = r[1]
            if min(w, h) < 0.8 * dpi or w * h > 0.95 * H * W: break
            if cv2.contourArea(cnt) / max(1.0, w * h) < 0.7: break
            if any(cv2.pointPolygonTest(cnt, o, False) > 0 for o in others): break
            return r
    return None


def find_prints(img, dpi, instant=False, cornici=True):
    """Ritorna (stampe, colore_sfondo_lab, fondo_a_contrasto). (5.32) instant: cerca prima le istantanee, dalle misure della carta"""
    if instant and img.ndim == 3:
        found, bg, contrast = find_prints(img, dpi, cornici=False)
        return find_instants(img, dpi, found, bg, contrast), bg, contrast
    bg, contrast = background_model(img)
    if contrast and img.ndim == 3:
        return _split_merged(img, dpi, detect_prints_color(img, dpi, bg)), bg, contrast
    if img.ndim == 3:
        found = _split_merged(img, dpi, detect_prints_white(img, dpi, bg))
        return (_frames_white(img, dpi, found, bg) if cornici else found), bg, contrast
    return detect_prints(to_gray(img), dpi), bg, contrast


# (5.32) istantanee: (lato corto, lato lungo) della carta e della finestra dell'immagine, in mm
CORNICI = True


# (5.32) INSTANT: tutti i formati di istantanea che stanno su un vetro (mm): nome, carta, finestra dell'immagine, scarto della
# carta, 1 = finestra tonda. Misure: Polaroid (assistenza) per 600 e Go, schede dei fogli per 500, Spectra, Instax e pellicole a
# strappo; per Kodak / Fotorama e' certa l'immagine (67 x 91), la carta no: scarto piu' largo. Restano fuori l'8x10 (piu' grande
# di un vetro A4) e le i-Zone (strisce: le taglia il taglio normale).
FORMATI_INSTANT = (
    ('Polaroid 600 / SX-70 / i-Type', 88.5, 107.5, 76.8, 78.9, 0.6, 0), ('Polaroid 600 / SX-70 / i-Type', 88.5, 107.5, 79.0, 79.0, 0.6, 0),
    ('Polaroid 600 Round Frame', 88.5, 107.5, 76.8, 76.8, 0.6, 1), ('Polaroid Go', 53.9, 66.6, 46.0, 47.0, 0.6, 0),
    ('Polaroid Spectra / Image', 103.0, 101.0, 91.0, 73.0, 0.9, 0), ('Polaroid 500 / Captiva', 63.5, 111.1, 54.0, 73.0, 0.9, 0),
    ('Instax Mini', 54.0, 86.0, 46.0, 62.0, 0.6, 0), ('Instax Square', 72.0, 86.0, 62.0, 62.0, 0.6, 0), ('Instax Wide', 108.0, 86.0, 99.0, 62.0, 0.6, 0),
    ('Peel-apart (100 series, FP-100C)', 85.0, 108.0, 73.0, 95.0, 0.9, 0), ('Peel-apart (80 series)', 85.0, 85.0, 70.0, 73.0, 0.9, 0),
    ('Peel-apart 4x5', 102.0, 131.0, 90.0, 117.0, 1.5, 0), ('Polaroid roll film (20 / 30 series)', 64.0, 83.0, 54.0, 73.0, 0.9, 0),
    ('Kodak Instant / Fuji Fotorama', 102.0, 97.0, 91.0, 67.0, 1.8, 0))


def instant_nome(w_mm, h_mm, tol=2.0):
    """il formato di istantanea con queste misure di carta, o None"""
    a = sorted((w_mm, h_mm)); best = None
    for f in FORMATI_INSTANT:
        b = sorted(f[1:3]); d = max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        if d <= tol and (best is None or d < best[0]): best = (d, f)
    return best and best[1]


def _instant_dist(img, bg, dpi, contrast):
    """quanto ogni punto e' diverso dal coperchio (bianco o nero)"""
    return cv2.GaussianBlur(dist_map(img, bg), (0, 0), 0.8).astype(np.float32) if contrast else dist_white(img, bg, dpi)


def find_instants(img, dpi, found, bg, contrast):
    """(5.32) IL TASTO INSTANT: Polaroid, Instax, Kodak e pellicole a strappo sul vetro. La carta di un'istantanea ha misure
    fisse: dove la ricerca di sempre ha gia' trovato quelle misure non si tocca niente; attorno alle altre macchie (anche a
    meta', anche con piu' sensibilita' del solito) si cercano le righe dritte della carta e della finestra, e si accetta solo se
    la cornice c'e' davvero: di un colore solo sui quattro lati, con la foto dentro e il coperchio fuori. Il resto resta com'era."""
    mm = dpi / 25.4
    def copre(a, b):
        z = cv2.rotatedRectangleIntersection(a, b)[1]
        return 0.0 if z is None or len(z) < 3 else cv2.contourArea(cv2.convexHull(z)) / max(1.0, min(a[1][0] * a[1][1], b[1][0] * b[1][1]))
    d = _instant_dist(img, bg, dpi, contrast); G = cv2.GaussianBlur(img.astype(np.float32), (0, 0), 0.7)
    lid = np.median(G[d < 4], axis=0) if (d < 4).sum() > 50 else np.float32([245.0] * 3 if not contrast else [15.0] * 3)
    fermi = [r for r, _ in found if instant_nome(r[1][0] / mm, r[1][1] / mm, 1.2)]
    semi = [r for r, _ in found if r not in fermi]
    for t in (5.5, 3.5, 16.0, 30.0):
        semi += [r for r, _ in detect_prints_white(img, dpi, bg, min_in=0.8, thr=t, fill_min=0.6, d=d)]
    for r in list(semi):                                                     # due foto in una macchia sola: si parte anche dalle meta'
        p = cv2.boxPoints(r); l1, l2 = np.linalg.norm(p[1] - p[0]), np.linalg.norm(p[2] - p[1])
        if max(l1, l2) < 100 * mm: continue
        c = p.mean(0); u, v = (p[1] - p[0], p[2] - p[1]) if l1 >= l2 else (p[2] - p[1], p[1] - p[0])
        for k in (-0.25, 0.25):
            for j in ((0.0,) if min(l1, l2) < 125 * mm else (-0.25, 0.25)):
                q = c + k * u + j * v; lt = min(float(min(l1, l2)) * (0.9 if j == 0 else 0.45), 80 * mm); semi.append(((float(q[0]), float(q[1])), (lt, lt), r[2]))
    trovate = []; visti = []
    for r in semi:
        if min(r[1]) < 20 * mm or max(r[1]) > 290 * mm: continue
        dentro = lambda q: cv2.pointPolygonTest(cv2.boxPoints(q), (float(r[0][0]), float(r[0][1])), False) >= 0
        if any(dentro(q) for q in fermi) or any(dentro(q[1]) and q[0] >= 6.6 for q in trovate): continue
        firma = (round(r[0][0] / (3 * mm)), round(r[0][1] / (3 * mm)), round(min(r[1]) / (8 * mm)))
        if firma in visti or len(visti) >= 24: continue
        visti.append(firma); q = _instant_at(G, dpi, r, lid)
        if q is not None: trovate.append(q)
    trovate.sort(key=lambda q: -q[0]); buone = []
    for _, R, _ in trovate:
        if all(copre(R, b) < 0.06 for b in buone + fermi): buone.append(R)
    # una stampa normale piu' grande della carta che le sta sopra non si butta, a meno che dentro ci siano solo istantanee
    def spiegata(r):
        return sum(copre(r, b) * min(r[1][0] * r[1][1], b[1][0] * b[1][1]) for b in buone) / max(1.0, r[1][0] * r[1][1])
    def avanza(r):
        """fuori dalle istantanee il riquadro di prima e' ancora carta, non coperchio: era una stampa piu' grande"""
        m = np.zeros(d.shape, np.uint8); cv2.fillConvexPoly(m, np.int32(np.round(cv2.boxPoints((r[0], (max(1, r[1][0] - 3 * mm), max(1, r[1][1] - 3 * mm)), r[2])))), 1)
        for b in buone + fermi: cv2.fillConvexPoly(m, np.int32(np.round(cv2.boxPoints((b[0], (b[1][0] + 3 * mm, b[1][1] + 3 * mm), b[2])))), 0)
        z = d[m > 0]; return len(z) > 0.03 * r[1][0] * r[1][1] and float((z > 5).mean()) > 0.6
    persi = [r for r, _ in found if r not in fermi and any(copre(r, b) >= 0.25 for b in buone) and (spiegata(r) < 0.70 or avanza(r))]
    buone = [b for b in buone if not any(copre(r, b) >= 0.25 for r in persi)]
    if not buone: return found
    out = [(r, c) for r, c in found if all(copre(r, b) < 0.25 for b in buone)]
    out += [(b, np.int32(np.round(cv2.boxPoints(b))).reshape(-1, 1, 2)) for b in buone]
    out.sort(key=lambda x: (round(x[0][0][1] / (dpi * 2)), x[0][0][0]))
    return out


def instant_attorno(img, dpi, r, bg, contrast):
    """(5.32) INSTANT, clic su una foto: la carta intera dell'istantanea attorno al rettangolo trovato, o il rettangolo com'era"""
    mm = dpi / 25.4
    if img.ndim != 3 or instant_nome(r[1][0] / mm, r[1][1] / mm, 1.2): return r
    d = _instant_dist(img, bg, dpi, contrast); G = cv2.GaussianBlur(img.astype(np.float32), (0, 0), 0.7)
    if (d < 4).sum() < 50: return r
    q = _instant_at(G, dpi, r, np.median(G[d < 4], axis=0))
    return r if q is None else q[1]


def _instant_cornice(I, mm, lid, x0, y0, W_, H_, X, Y, tondo=0, forti=False):
    """la prova della cornice sull'immagine raddrizzata (colore): quanto e' buona (0-1), o None se li' non c'e' un'istantanea"""
    x1, y1 = x0 + W_ * mm, y0 + H_ * mm; fx0, fy0 = x0 + X[0] * mm, y0 + Y[0] * mm; fx1, fy1 = fx0 + X[1] * mm, fy0 + Y[1] * mm
    m = 1.1 * mm; N = len(I)
    def taglia(a, b, c, d):
        a, b, c, d = (int(round(v)) for v in (a, b, c, d)); a, b = max(0, a), max(0, b)
        return I[b:min(N, d), a:min(N, c)].reshape(-1, 3)
    strisce = [taglia(x0 + m, fy0, fx0 - m, fy1), taglia(fx1 + m, fy0, x1 - m, fy1), taglia(x0 + m, y0 + m, x1 - m, fy0 - m), taglia(x0 + m, fy1 + m, x1 - m, y1 - m)]
    if tondo:                                                                # finestra tonda: anche gli angoli del quadrato sono cornice
        k = 0.13 * X[1] * mm
        strisce += [taglia(a, b, a + k, b + k) for a in (fx0, fx1 - k) for b in (fy0, fy1 - k)]
    med = []; pulite = []
    for z in strisce:
        if len(z) < 16: return None
        q = np.median(z, 0); med.append(q); pulite.append(float((np.abs(z - q).max(1) < 9).mean()))
    med = np.float32(med); c = np.median(med, 0); sc = np.abs(med - c).max(1)
    # un materiale solo. Nelle istantanee vere la fascia larga (la tasca della chimica) e' piu' chiara dei lati di 10-15 livelli
    larga = int(np.argmax([X[0], W_ - X[0] - X[1], Y[0], H_ - Y[0] - Y[1]])); toni = med - med.mean(1, keepdims=True); tc = toni - np.median(toni, 0)
    if any(sc[i] > (26 if i == larga else 14) for i in range(len(med))) or float(np.abs(tc).max()) > 9 or min(pulite) < 0.70 or sorted(pulite)[1] < 0.78: return None
    chiara = float(np.abs(c - lid).max())
    if chiara > 60 and not forti: return None                                                        # cornice colorata: solo con tutte le righe
    foto = taglia(fx0 + m, fy0 + m, fx1 - m, fy1 - m)
    if len(foto) < 100 or float((np.abs(foto - c).max(1) > 7).mean()) < 0.22: return None            # dentro c'e' un'immagine
    if float(np.max(np.percentile(foto[::3], 96, axis=0) - np.percentile(foto[::3], 4, axis=0))) < 16: return None      # e non solo il coperchio che sfuma
    e = 1.0 * mm; f = 2.6 * mm; fuori = 0
    for z in (taglia(x0 - f, y0, x0 - e, y1), taglia(x1 + e, y0, x1 + f, y1), taglia(x0, y0 - f, x1, y0 - e), taglia(x0, y1 + e, x1, y1 + f)):
        if len(z) < 20: fuori += 1; continue
        o = np.median(z, 0); do = float(np.abs(o - lid).max())                # fuori c'e' il coperchio, non altra carta uguale alla cornice
        fuori += float((np.abs(z - lid).max(1) < 36).mean()) > 0.75 and (chiara < 8 or do < float(np.abs(o - c).max()) + 2)
    if fuori < 3: return None
    return float(np.mean(pulite)) * (0.8 + 0.05 * fuori)


def _instant_at(G, dpi, r, lid):
    """-> (quanto e' sicura, rettangolo della carta, formato) attorno alla macchia r, o None"""
    mm = dpi / 25.4; (cx, cy), (w, h), a0 = r
    a0 = (a0 + 45.0) % 90.0 - 45.0
    if abs(((r[2] + 45.0) // 90.0) % 2) > 0.5: w, h = h, w                    # misure sugli assi raddrizzati
    N = int(270 * mm) | 1; c = N // 2; FM = 3.2
    def raddrizza(a):
        M = cv2.getRotationMatrix2D((cx, cy), a, 1.0); M[:, 2] += (c - cx, c - cy)
        return cv2.warpAffine(G, M, (N, N), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=[float(v) for v in lid]), M
    def righe(I, mezzo):
        """forza (0-1) della riga verticale in ogni colonna: la stessa in quasi tutti i pezzi della striscia centrale"""
        m = int(np.clip(mezzo * 0.85, 12 * mm, 42 * mm)); S = I[c - m:c + m]; q = 12; z = len(S) // q
        B = np.gradient(S[:q * z].reshape(q, z, N, 3).mean(1), axis=1); g = np.median(B, 0); f = np.zeros(N)
        for k in (0, 1, 2):                                                  # il canale dove la riga si vede di piu'
            gk, Bk = g[:, k], B[:, :, k]
            sd = 1.4826 * float(np.median(np.abs(gk - np.median(gk)))) + 0.03
            co = np.maximum((Bk > 0.35 * np.abs(gk)).mean(0), (Bk < -0.35 * np.abs(gk)).mean(0))
            fk = np.clip(np.abs(gk) / max(9 * sd, 0.36), 0, 1); fk[(np.abs(gk) < np.maximum(4.5 * sd, 0.15)) | (co < 0.75)] = 0
            f = np.maximum(f, fk)
        return f
    k = max(1, int(round(0.9 * mm))); ker = np.ones((1, 2 * k + 1), np.uint8); viste = {}
    def linee(a):
        """le righe a questo angolo, e quanto sono forti le migliori (serve a scegliere l'angolo senza provare i formati)"""
        if a not in viste:
            I, M = raddrizza(a); fx, fy = righe(I, h / 2), righe(I.transpose(1, 0, 2), w / 2); t = 0.0
            for f in (fx, fy):
                z = f.copy()
                for _ in range(4):
                    u = int(np.argmax(z)); t += float(z[u]); z[max(0, u - 2 * k):u + 2 * k + 1] = 0
            viste[a] = (I, M, fx, fy, t)
        return viste[a]
    def prova(a):
        I, M, fx, fy, _ = linee(a)
        gx = cv2.dilate(fx[None].astype(np.float32), ker)[0]; gy = cv2.dilate(fy[None].astype(np.float32), ker)[0]
        if (gx > 0).sum() < 6 * k or (gy > 0).sum() < 6 * k: return None
        def asse(g, lun, fin, libero, tondo):
            """i posti migliori su un asse: (voto, inizio della carta, righe della carta, righe della finestra, margine prima della finestra)"""
            l_ = int(round(lun * mm)); p0 = max(0, int(c - lun * mm + 6 * mm)); p1 = min(N - 1 - l_, int(c - 6 * mm)); out = []
            if p1 - p0 < 3: return out
            e1, e2 = g[p0:p1], g[p0 + l_:p1 + l_]; mezzo = (lun - fin) / 2; f_ = int(round(fin * mm))
            v0 = np.zeros(p1 - p0, np.float32); m0 = np.full(p1 - p0, mezzo, np.float32); n0 = np.zeros(p1 - p0, np.int32)
            for m1 in (() if tondo else np.arange(FM, lun - fin - FM + 0.01, 0.8) if libero and lun - fin > 9 else (mezzo, mezzo - 0.9, mezzo + 0.9)):
                q = int(round(m1 * mm)); i1, i2 = g[p0 + q:p1 + q], g[p0 + q + f_:p1 + q + f_]; v = i1 + i2; z = v > v0 + 1e-6
                if z.any(): v0[z] = v[z]; m0[z] = m1; n0[z] = (i1[z] > 0).astype(np.int32) + (i2[z] > 0)
            v = e1 + e2 + v0
            for _ in range(4):
                j = int(np.argmax(v))
                if v[j] <= 0.8: break
                u1 = j
                while u1 + 1 < len(v) and v[u1 + 1] >= v[j] - 1e-6: u1 += 1
                t = (j + u1) // 2; out.append((float(v[t]), float(p0 + t), int(e1[t] > 0) + int(e2[t] > 0), int(n0[t]), float(m0[t])))
                v[max(0, j - int(1.5 * mm)):u1 + int(1.5 * mm) + 1] = 0
            return out
        cand = []; fatti = {}
        for f in FORMATI_INSTANT:
            nome, pw, ph, iw, ih, tol, tondo = f
            for dw in ((0.0,) if tol < 1 else (-1.2, 0.0, 1.2)):
                for dh in ((0.0,) if tol < 1 else (-1.2, 0.0, 1.2)):
                    for W_, H_, w1, h1, lx, ly in ((pw + dw, ph + dh, iw, ih, False, True), (ph + dh, pw + dw, ih, iw, True, False)):
                        kx, ky = ('x', W_, w1, lx, tondo), ('y', H_, h1, ly, tondo)
                        if kx not in fatti: fatti[kx] = asse(gx, W_, w1, lx, tondo)
                        if ky not in fatti: fatti[ky] = asse(gy, H_, h1, ly, tondo)
                        for ax in fatti[kx]:
                            for ay in fatti[ky]:
                                fuori = ax[2] + ay[2]; dentro = ax[3] + ay[3]
                                if tondo:
                                    if fuori < 3 or ax[2] < 1 or ay[2] < 1: continue
                                    cand.append((ax[0] + ay[0] + 3.0, a, nome, ax[1], W_, ay[1], H_, (ax[4], w1), (ay[4], h1), 1, True))
                                elif ax[2] < 1 or ay[2] < 1 or dentro < 3 or fuori < 3: continue
                                else: cand.append((ax[0] + ay[0] - 0.05 * (abs(dw) + abs(dh)), a, nome, ax[1], W_, ay[1], H_, (ax[4], w1), (ay[4], h1), 0, fuori + dentro >= 7))
        cand.sort(key=lambda q: -q[0]); best = None
        for q in cand[:40]:
            if best is not None and q[0] <= best[0]: break
            cor = _instant_cornice(I, mm, lid, q[3], q[5], q[4], q[6], q[7], q[8], q[9], q[10])
            if cor is not None and (best is None or q[0] * cor > best[0]): best = (q[0] * cor,) + q[1:7] + (fx, fy, M)
        return best
    angoli = [a0 + d for d in (0, -0.5, 0.5, -1, 1, -1.5, 1.5, -2.5, 2.5, -4, 4, -6, 6, -8, 8)]
    ordine = sorted(range(len(angoli)), key=lambda i: (-linee(angoli[i])[4], i)); best = None
    for i in ordine[:5]:
        q = prova(angoli[i])
        if q is not None and (best is None or q[0] > best[0] + 1e-3): best = q
    if best is None: return None
    for d in (-0.25, 0.25):
        q = prova(best[1] + d)
        if q is not None and q[0] > best[0] + 1e-3: best = q
    v, a, nome, x0, W_, y0, H_, fx, fy, M = best
    def fine(f, p, lun):
        """i due bordi veri, se si vedono; quello che non si vede dalla misura della carta"""
        def vicino(q):
            i0, i1 = max(0, int(q - 1.2 * mm)), min(N, int(q + 1.2 * mm) + 1); z = f[i0:i1]
            return None if not len(z) or z.max() <= 0 else float(i0 + (np.arange(len(z)) * z).sum() / z.sum())
        p1, p2 = vicino(p), vicino(p + lun * mm)
        if p1 is None and p2 is None: return p, p + lun * mm
        if p1 is None: p1 = p2 - lun * mm
        if p2 is None: p2 = p1 + lun * mm
        return p1, p2
    x1, x2 = fine(fx, x0, W_); y1, y2 = fine(fy, y0, H_)
    q = cv2.invertAffineTransform(M) @ np.array([(x1 + x2) / 2, (y1 + y2) / 2, 1.0])
    R = ((float(q[0]), float(q[1])), (float(x2 - x1), float(y2 - y1)), float(a))
    p = cv2.boxPoints(R); H, W = G.shape[:2]
    if p[:, 0].min() < -2 * mm or p[:, 1].min() < -2 * mm or p[:, 0].max() > W + 2 * mm or p[:, 1].max() > H + 2 * mm: return None
    return v, R, nome


def _frames_white(img, dpi, found, bg):
    """(5.32, report di un utente: Canon MG5100, polaroid) LA CORNICE CHE NON SI VEDE. Su molti scanner (multifunzione, CIS)
    il coperchio e' bianco quanto la cornice di una polaroid o il bordo di una stampa, e senza ombra: l'anteprima trovava
    solo la foto dentro e la cornice restava fuori dalla scansione. Il bordo della carta pero' una riga la fa sempre, anche
    di mezzo livello: su tutta la lunghezza di un lato si somma e si vede.
      - se il riquadro ha le misure della finestra di un'istantanea si cerca la sua carta come fa INSTANT (_instant_at: righe,
        misure e prova della cornice, che dice anche da che parte sta la fascia larga);
      - per le altre servono quattro righe, una per lato, con la carta appena piu' scura del coperchio.
    Se le righe non ci sono, tutto resta com'era: niente cornici inventate."""
    if not CORNICI or not found or img.ndim != 3: return found
    try:
        G = cv2.GaussianBlur(img.astype(np.float32).mean(2), (0, 0), 0.8); mm = dpi / 25.4; C = lid = None; out = []
        for i, (r, c) in enumerate(found):
            altre = [q[0] for j, q in enumerate(found) if j != i]; m = sorted((r[1][0] / mm, r[1][1] / mm)); n = None
            if any(max(abs(m[0] - min(f[3:5])), abs(m[1] - max(f[3:5]))) <= 2.5 for f in FORMATI_INSTANT):
                if C is None:
                    C = cv2.GaussianBlur(img.astype(np.float32), (0, 0), 0.7); d = dist_white(img, bg, dpi) < 4
                    lid = np.median(C[d], axis=0) if d.sum() > 50 else np.float32([245.0] * 3)
                q = _instant_at(C, dpi, r, lid)
                if q is not None:
                    z = cv2.rotatedRectangleIntersection(q[1], r)[1]
                    if z is not None and cv2.contourArea(cv2.convexHull(z)) > 0.95 * r[1][0] * r[1][1] and _libero(q[1], altre, G.shape): n = q[1]
            else: n = _frame_of(G, dpi, r, altre)
            out.append((n, np.int32(np.round(cv2.boxPoints(n))).reshape(-1, 1, 2)) if n is not None else (r, c))
        return out
    except Exception:
        return found


def _libero(R, altre, forma):
    """il rettangolo sta sul vetro e non copre le altre foto"""
    p = cv2.boxPoints(R)
    if p.min() < 1 or p[:, 0].max() > forma[1] - 2 or p[:, 1].max() > forma[0] - 2: return False
    return all(cv2.rotatedRectangleIntersection(R, a)[0] == cv2.INTERSECT_NONE or
               cv2.contourArea(cv2.convexHull(cv2.rotatedRectangleIntersection(R, a)[1])) < 0.02 * a[1][0] * a[1][1] for a in altre)


def _frame_of(G, dpi, r, altre):
    """-> rettangolo della carta attorno alla foto r, oppure None"""
    H, W = G.shape; mm = dpi / 25.4
    (cx, cy), (w, h), ang = r
    th = math.radians(ang); u = np.array([math.cos(th), math.sin(th)]); v = np.array([-u[1], u[0]]); c0 = np.array([cx, cy])
    lati = []
    for n, t, hn, ht in ((u, v, w / 2, h / 2), (-u, v, w / 2, h / 2), (v, u, h / 2, w / 2), (-v, u, h / 2, w / 2)):
        s = np.arange(-ht * 0.9, ht * 0.9, 1.0, dtype=np.float32)
        d = np.arange(1.2 * mm, 36 * mm, 0.5, dtype=np.float32)
        if len(s) < 40: return None
        best = None
        for tilt in (0.0, -0.4, 0.4, -0.8, 0.8, -1.3, 1.3):
            k = math.tan(math.radians(tilt))
            X = cx + n[0] * (hn + d[None, :] + k * s[:, None]) + t[0] * s[:, None]
            Y = cy + n[1] * (hn + d[None, :] + k * s[:, None]) + t[1] * s[:, None]
            dentro = (X > 3) & (X < W - 4) & (Y > 3) & (Y < H - 4)
            m = int(np.argmin(dentro.all(0))) if not dentro.all() else len(d)
            if m < 12: continue
            P = cv2.remap(G, X[:, :m].astype(np.float32), Y[:, :m].astype(np.float32), cv2.INTER_LINEAR)
            D = np.gradient(P, axis=1)
            b = max(4, len(s) // 12); q = len(s) // b
            B = D[:q * b].reshape(q, b, m).mean(1)                       # il lato in ~12 pezzi: la riga c'e' in (quasi) tutti
            g = np.median(B, 0); sd = 1.4826 * float(np.median(np.abs(g - np.median(g)))) + 0.02
            co = np.maximum((B > 0.4 * np.abs(g)).mean(0), (B < -0.4 * np.abs(g)).mean(0))
            p = np.where((np.abs(g) > np.maximum(6 * sd, 0.18)) & (co >= 0.8))[0]
            if not len(p): continue
            forza = float(np.abs(g[p]).max())
            if best is None or forza > best[0]: best = (forza, p, g, d[:m], P)
        cand = []
        if best is not None:
            _, p, g, dd, P = best
            for z in np.split(p, np.where(np.diff(p) > 3)[0] + 1):
                j = int(z[np.argmax(np.abs(g[z]))]); a = max(0, j - int(5 * mm)); f = min(P.shape[1], j + int(8 * mm))
                e = 3
                car = float(np.median(P[:, a:max(a + 1, j - e)])); lid = float(np.median(P[:, min(P.shape[1] - 1, j + e + 2):f])) if j + e + 2 < P.shape[1] else car
                cand.append((float(dd[j]), abs(float(g[j])), lid - car))
        lati.append(cand)
    dx1, dx2, dy1, dy2 = lati
    def rett(a, b, c, d):
        q = c0 + u * (a - b) / 2 + v * (c - d) / 2
        return ((float(q[0]), float(q[1])), (float(w + a + b), float(h + c + d)), float(ang))
    # una stampa qualsiasi col bordo di carta: servono tutti e quattro i lati, carta piu' scura del coperchio
    if not all(lati): return None
    b = [max((z for z in l if z[0] <= 26 * mm and z[2] > 0.25), key=lambda z: z[1], default=None) for l in lati]
    if any(z is None for z in b): return None
    if min(abs(b[0][0] - b[1][0]), abs(b[2][0] - b[3][0])) > 3 * mm: return None        # un bordo e' uguale almeno su due lati opposti
    R = rett(*[z[0] for z in b])
    return R if _libero(R, altre, G.shape) else None


def _grad_map(img):
    L = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[..., 0].astype(np.float32), (0, 0), 1.0)
    g = cv2.magnitude(cv2.Sobel(L, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(L, cv2.CV_32F, 0, 1, ksize=3))
    return g, float(np.median(g)) + 0.5


def _edge_score(g, g0, r):
    """quanto il perimetro del rettangolo e' un bordo vero (il lato piu' debole decide): carta ~5-25, coperchio ~1"""
    H, W = g.shape; p = cv2.boxPoints(r); vals = []
    for i in range(4):
        a_, b_ = p[i], p[(i + 1) % 4]; n_ = max(8, int(np.hypot(*(b_ - a_)) / 2))
        t = np.linspace(0.05, 0.95, n_)[:, None]; q = a_ + (b_ - a_) * t
        xs = np.clip(q[:, 0].astype(int), 2, W - 3); ys = np.clip(q[:, 1].astype(int), 2, H - 3)
        vals.append(np.median(np.max(np.stack([g[ys + dy, xs + dx] for dy in (-2, 0, 2) for dx in (-2, 0, 2)]), 0)))
    return float(np.min(vals)) / g0


def edge_rects(img, dpi, g=None, g0=None):
    """(4.56) LE FOTO DAL LORO CONTORNO: ogni stampa ha tutto intorno un bordo netto (taglio della carta + ombra
    sottile sul coperchio). Le zone chiuse da un bordo, rettangolari e grandi almeno 2,5 cm, sono stampe, anche
    quando la carta ha quasi il colore del coperchio (retri di cartoline beige su coperchio vignettato)."""
    if g is None: g, g0 = _grad_map(img)
    H, W = img.shape[:2]; best = []
    for f in (4.0, 5.5, 3.0):
        e = (g > g0 * f).astype(np.uint8)
        e = cv2.morphologyEx(e, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        inv = (1 - e).astype(np.uint8); inv[:2] = 0; inv[-2:] = 0; inv[:, :2] = 0; inv[:, -2:] = 0
        n, lb, st, _ = cv2.connectedComponentsWithStats(inv, 4)
        res = []
        for i in range(1, n):
            x, y, w, h, _a = st[i]
            if min(w, h) < 0.8 * dpi or x <= 3 or y <= 3 or x + w >= W - 3 or y + h >= H - 3: continue
            m = (lb[y:y + h, x:x + w] == i).astype(np.uint8)
            m = cv2.copyMakeBorder(m, 6, 6, 6, 6, cv2.BORDER_CONSTANT, value=0)
            m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
            m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))        # + lo spessore del bordo
            cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            c = max(cs, key=cv2.contourArea) + np.int32([x - 6, y - 6])
            r = cv2.minAreaRect(c); rw, rh = r[1]
            if min(rw, rh) < dpi or rw * rh > 0.6 * H * W: continue
            fill = cv2.contourArea(c) / max(1.0, rw * rh)
            if fill < 0.9: continue
            res.append((r, c, fill))
        if len(res) > len(best): best = res
    return best


def _split_merged(img, dpi, found):
    """(4.56) MAI PIU' FOTO FUSE: il riconoscimento a colore puo' prendere piu' stampe come una sola (carta del colore
    del coperchio, coperchio piu' scuro ai lati: CS_0568, 5 retri di cartoline presi come un'unica foto 27x17 cm).
    Una zona trovata si divide nelle stampe che il CONTORNO vede dentro quando: dentro ci sono 2 o piu' rettangoli
    chiusi da un bordo vero (ognuno almeno 2,5 cm, pieni al 90%), e il perimetro della zona stessa NON e' un bordo
    vero (passa sul coperchio). Una foto vera con dentro due finestre ha il suo bordo netto e resta intera."""
    if img.ndim != 3: return found
    try:
        g, g0 = _grad_map(img)
        er = None; out = []; changed = False
        for r, c in found:
            if _edge_score(g, g0, r) >= 2.5:
                out.append((r, c)); continue
            if er is None: er = edge_rects(img, dpi, g, g0)
            ra = r[1][0] * r[1][1]
            inside = [(e, ec) for e, ec, f in er
                      if cv2.pointPolygonTest(c, (float(e[0][0]), float(e[0][1])), False) > 0 and e[1][0] * e[1][1] < 0.8 * ra
                      and _edge_score(g, g0, e) >= 2.5]
            if len(inside) >= 2:
                out.extend(inside); changed = True
            else:
                out.append((r, c))
        if changed:
            out.sort(key=lambda x: (round(x[0][0][1] / (dpi * 2)), x[0][0][0]))
        return out
    except Exception:
        return found


def rect_bbox_in(rect, dpi, margin_in=0.15):
    """Riquadro (x, y, w, h) in pollici che contiene la stampa ruotata, con margine."""
    pts = cv2.boxPoints(rect) / dpi
    x0, y0 = pts.min(0) - margin_in; x1, y1 = pts.max(0) + margin_in
    x0 = max(0.0, x0); y0 = max(0.0, y0); x1 = min(BED_W_IN, x1); y1 = min(BED_H_IN, y1)
    return float(x0), float(y0), float(x1 - x0), float(y1 - y0)


# ------------------------------------------------------------------ raddrizza + scontorna
def _order(pts):
    s = pts.sum(1); d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], np.float32)


def _mask_outside_prior(img, prior, dpi, fill):
    """Cancella (riempie col colore dello sfondo) tutto quello che sta fuori dal riquadro della stampa:
    cosi' le foto vicine non entrano nel ritaglio."""
    if prior is None:
        return img
    (cx, cy), (w, h), ang = prior
    grow = dpi * 0.14
    m = np.zeros(img.shape[:2], np.uint8)
    cv2.fillPoly(m, [np.int32(cv2.boxPoints(((cx, cy), (w + grow, h + grow), ang)))], 1)
    out = img.copy()
    out[m == 0] = fill
    return out


def _bg_value_gray(gray, prior, dpi):
    allb = np.concatenate([gray[:6].ravel(), gray[-6:].ravel(), gray[:, :6].ravel(), gray[:, -6:].ravel()])
    bgv = int(np.median(allb))
    if prior is not None:
        (cx, cy), (w, h), ang = prior; grow = dpi * 0.14
        outer = np.zeros(gray.shape, np.uint8); inner = np.zeros(gray.shape, np.uint8)
        cv2.fillPoly(outer, [np.int32(cv2.boxPoints(((cx, cy), (w + grow, h + grow), ang)))], 1)
        cv2.fillPoly(inner, [np.int32(cv2.boxPoints(((cx, cy), (w + grow * 0.5, h + grow * 0.5), ang)))], 1)
        ring = (outer == 1) & (inner == 0)
        if ring.any(): bgv = int(np.median(gray[ring]))
    return bgv



def clean_rim(bgr, alpha, dpi, thr=4.0, wL=0.25, wB=1.2):
    """Coperchio bianco: toglie l'ombra grigia che la stampa proietta sul coperchio.
    Decide soprattutto il TONO: l'ombra e' grigia neutra, il bordo vero della carta (anche
    se scurito dagli anni o dal taglio) resta caldo e si tiene. Il solo 'piu' scuro' conta poco:
    tararlo sulle scansioni con il cartoncino ha mostrato che tagliava carta vera."""
    al = alpha
    solid = (al > 128).astype(np.uint8)
    if solid.sum() == 0: return bgr, alpha
    dist = cv2.distanceTransform(np.pad(solid, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    r1 = max(4, int(dpi * 0.03)); r2 = max(r1 + 4, int(dpi * 0.06))
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    L = lab[..., 0] / 2.55; A = lab[..., 1] - 128; B = lab[..., 2] - 128
    ref = ((dist >= r1) & (dist < r2)).astype(np.float32)
    k = int(dpi * 0.12) | 1
    cov = cv2.blur(ref, (k, k)); den = cov + 1e-6
    rL = cv2.blur(L * ref, (k, k)) / den
    rA = cv2.blur(A * ref, (k, k)) / den
    rB = cv2.blur(B * ref, (k, k)) / den
    zone = (al > 0) & (dist < r1) & (cov > 0.02) & (rL > 55)
    sc = np.hypot(wL * np.maximum(rL - L, 0), wB * np.maximum(rB - B, 0)).astype(np.float32)
    sc = cv2.GaussianBlur(sc, (0, 0), max(1.0, dpi * 0.003))
    keep = ((al > 0) & ~(zone & (sc > thr))).astype(np.uint8)
    n, lbl = cv2.connectedComponents(keep)
    if n > 2:
        keep = (lbl == (np.bincount(lbl.ravel())[1:].argmax() + 1)).astype(np.uint8)
    inv = 1 - keep
    n, lbl = cv2.connectedComponents(inv)
    border = set(np.unique(np.concatenate([lbl[0], lbl[-1], lbl[:, 0], lbl[:, -1]]))) - {0}
    keep = keep | (inv.astype(bool) & ~np.isin(lbl, list(border))).astype(np.uint8)
    keep = (cv2.GaussianBlur(keep.astype(np.float32), (0, 0), max(1.5, dpi * 0.005)) > 0.5).astype(np.uint8)
    # mai piu' di r1 dentro: oltre resta la forma di prima
    keep = keep | (dist >= r1).astype(np.uint8)
    soft = cv2.GaussianBlur(keep.astype(np.float32), (0, 0), 0.7)
    newal = np.minimum(al.astype(np.float32) / 255.0, soft)
    core = (keep == 1) & (dist >= 3)
    newal[core] = al[core] / 255.0
    na = np.clip(newal * 255 + 0.5, 0, 255).astype(np.uint8)
    out = bgr.copy()
    edge = zone & (na > 0) & (na < 255)
    if edge.any():
        refc = cv2.cvtColor(np.dstack([rL * 2.55, rA + 128, rB + 128]).clip(0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)
        out[edge] = refc[edge]
    return out, na


def _smooth_closed(pts, sigma):
    """Gaussiana circolare lungo un contorno chiuso (punti equidistanti)."""
    n = len(pts)
    r = int(min(n // 2 - 1, max(1, 4 * sigma)))
    x = np.arange(-r, r + 1); k = np.exp(-0.5 * (x / sigma) ** 2); k /= k.sum()
    out = np.empty_like(pts)
    for j in range(2):
        p = np.concatenate([pts[-r:, j], pts[:, j], pts[:r, j]])
        out[:, j] = np.convolve(p, k, mode='valid')
    return out


def vectorize_edge(bgr, alpha, dpi, up=4):
    """Bordo 'vettoriale': il contorno della carta diventa un tracciato liscio sotto il pixel
    (niente seghettature, morsi o pelucchi) e viene ridisegnato con antialias pulito.
    I pixel sul bordo prendono il colore della carta subito dentro: niente alone."""
    h, w = alpha.shape
    m = (alpha > 127).astype(np.uint8)
    if m.sum() < 100: return bgr, alpha
    r = max(2, int(round(dpi * 0.012)))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_CLOSE, ker), cv2.MORPH_OPEN, ker)
    soft = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.0)
    big = cv2.resize(soft, (w * up, h * up), interpolation=cv2.INTER_LINEAR)
    cs, _ = cv2.findContours((big >= 0.5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    del big
    if not cs: return bgr, alpha
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    if len(c) < 50: return bgr, alpha
    # ricampiona a passo costante e liscia: tiene lo smerlo, toglie il rumore del pixel
    seg = np.hypot(*np.diff(np.vstack([c, c[:1]]), axis=0).T)
    cum = np.concatenate([[0], np.cumsum(seg)]); L = cum[-1]
    t = np.arange(0, L, 1.0)
    cc = np.vstack([c, c[:1]])
    pts = np.stack([np.interp(t, cum, cc[:, 0]), np.interp(t, cum, cc[:, 1])], 1)
    pts = _smooth_closed(pts, max(1.5, dpi * 0.005) * up)
    # ridisegno in 4x e riduzione per area = antialias esatto
    canvas = np.zeros((h * up, w * up), np.uint8)
    cv2.fillPoly(canvas, [np.round(pts * 16).astype(np.int32)], 255, lineType=cv2.LINE_8, shift=4)
    na = cv2.resize(canvas, (w, h), interpolation=cv2.INTER_AREA)
    del canvas
    # colore del bordo = carta piu' vicina all'interno
    e = max(2, int(round(dpi * 0.006)))
    core = cv2.erode((na == 255).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * e + 1, 2 * e + 1)))
    out = bgr.copy()
    if core.any():
        src = (core == 0).astype(np.uint8)
        _, lbl = cv2.distanceTransformWithLabels(src, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        coords = np.argwhere(src == 0)
        band = (na > 0) & (core == 0)
        idx = lbl[band] - 1
        out[band] = bgr[coords[idx, 0], coords[idx, 1]]
    return out, na

LAST_CUT = {}
SENS = 1.0                 # (4.24) moltiplica le soglie fondo/carta: <1 vede bordi piu' deboli, >1 solo quelli netti


FINAL_EDGE = True


_SS_DEEP = True
def _straight_sides(p, dpi, notlid=None, only_fill=False):
    """LATI DRITTI (CS_0416): se un lato della carta e' tagliato dritto, il bordo finale e' una retta. Onde e gobbe di
    qualche pixel (ombra presa per carta in un tratto, polvere, una misura che salta) vanno sulla retta; restano
    tacche, strappi e angoli rotti veri (oltre ~0,8 mm). Un lato dentellato o strappato non e' dritto e resta com'e'.
    p: punti del contorno (n, 2) in coordinate della foto raddrizzata. -> (punti, lati raddrizzati)"""
    p = p.copy()
    x0, y0 = p.min(0); x1, y1 = p.max(0); w, h = x1 - x0, y1 - y0
    lim = max(6.0, dpi * 0.03)
    done = []
    for name, pos, alo, edge in (('t', 1, 0, y0), ('b', 1, 0, y1), ('l', 0, 1, x0), ('r', 0, 1, x1)):
        span = w if pos == 1 else h; depth = h if pos == 1 else w
        lo_a = (x0 if alo == 0 else y0) + 0.07 * span; hi_a = (x1 if alo == 0 else y1) - 0.07 * span
        sel = (p[:, alo] > lo_a) & (p[:, alo] < hi_a) & (np.abs(p[:, pos] - edge) < 0.06 * depth)
        if sel.sum() < 80: continue
        A = p[sel, alo]; P = p[sel, pos]
        g = np.ones(len(A), bool)
        for _ in range(4):
            if g.sum() < 40: break
            a_, b_ = np.polyfit(A[g], P[g], 1)
            r = P - (a_ * A + b_)
            g = np.abs(r) <= 3.0
        if g.sum() < 40: continue
        r = P - (a_ * A + b_)
        if np.mean(np.abs(r) <= 1.5) < 0.6 or np.mean(np.abs(r) <= 3.0) < 0.75: continue
        near = np.abs(r) < lim
        idx = np.where(sel)[0][near]
        # only_fill (3.58): il bordo era gia' giusto, si correggono solo le gobbe verso dentro con CARTA misurata in
        # mezzo (sotto). Niente spostamenti a occhio: il fianco chiaro della carta spessa resta (CS_0383).
        if not only_fill: p[idx, pos] = a_ * p[idx, alo] + b_
        # (3.58, CS_0442) il LATO come pezzo continuo del contorno: dal centro del lato si cammina lungo il contorno nei
        # due versi finche' si resta nella fascia del lato (dopo l'angolo il contorno scende sull'altro lato e ne esce).
        # Tutto quello che segue vale SOLO tra il primo e l'ultimo punto che stanno sulla retta: un angolo arrotondato
        # o rotto non torna sulla retta e resta com'e' (prima, ordinando per coordinata, l'angolo tondo diventava
        # quadrato e si prendeva un triangolo di coperchio: CS_0342, CS_0437).
        n_ = len(p); band = np.abs(p[:, pos] - edge) < 0.06 * depth
        mid = idx[np.argmin(np.abs(p[idx, alo] - np.median(p[idx, alo])))] if len(idx) else None
        if mid is None: done.append(name); continue
        chain = [mid]
        for stp in (1, -1):
            i = mid; side = []
            for _ in range(n_):
                i = (i + stp) % n_
                if not band[i] or i == mid: break
                side.append(i)
            chain = (side[::-1] + chain) if stp == -1 else (chain + side)
        ch = np.array(chain)
        rc = p[ch, pos] - (a_ * p[ch, alo] + b_)
        onc = np.where(np.abs(rc) <= 1.5)[0]
        if len(onc) >= 2:
            k0, k1 = onc[0], onc[-1]
            inner = np.arange(k0, k1 + 1)
            # gobbe piccole (< lim) anche vicino agli angoli
            sm_ = inner[np.abs(rc[inner]) < lim]
            if not only_fill: p[ch[sm_], pos] = a_ * p[ch[sm_], alo] + b_
            # (3.58, CS_0442) GOBBE PIU' PROFONDE (fino a ~2,5 mm), chiuse tra due tratti sulla retta: se tra il contorno
            # e la retta c'e' CARTA (o inchiostro, una macchia scura) e non il coperchio, il bordo e' stato preso sulla
            # riga sbagliata: va sulla retta. Se c'e' il coperchio e' una tacca vera (manca la carta) e resta.
            if notlid is not None and _SS_DEEP:
                # gobbe da riempire: oltre ~0,8 mm; se il resto del lato non si tocca (only_fill) gia' da ~0,2 mm
                dmin = max(3.0, dpi * 0.008) if only_fill else lim
                sgn = 1.0 if name in ('t', 'l') else -1.0
                rb = (p[ch, pos] - (a_ * p[ch, alo] + b_)) * sgn
                # carta di riferimento: appena dentro la retta, dove il contorno ci sta sopra
                rp = np.zeros((int(g.sum()), 2)); rp[:, alo] = A[g]; rp[:, pos] = a_ * A[g] + b_ + 2.5 * sgn
                NL = lambda P_: notlid(P_, rp)
                k = k0
                while k <= k1:
                    if not (rb[k] >= 1.5): k += 1; continue
                    j = k
                    while j + 1 <= k1 and rb[j + 1] >= 1.5: j += 1
                    seg = ch[k:j + 1]; dmax = rb[k:j + 1].max()
                    span_a = abs(p[seg[-1], alo] - p[seg[0], alo]) + 1
                    if dmin <= dmax < dpi * 0.1 and span_a >= 2.5 * dmax:
                        tgt = p[seg].copy(); tgt[:, pos] = a_ * tgt[:, alo] + b_
                        mids = np.concatenate([p[seg] + f * (tgt - p[seg]) for f in (0.3, 0.6, 0.9)])
                        try:
                            nl_ = np.asarray(NL(mids)); ns_ = len(seg)
                            ok = float(nl_.mean()) >= 0.7 and float(nl_[2 * ns_:].mean()) >= 0.7    # anche vicino alla retta
                        except Exception: ok = False
                        if ok: p[seg, pos] = tgt[:, pos]
                    k = j + 1
                # (3.58, CS_0442) tratto APERTO verso l'angolo: dopo l'ultimo punto sulla retta il contorno resta sotto
                # (riga d'inchiostro presa per bordo fino all'angolo) e non ci torna piu'. Si va sulla retta punto per
                # punto solo finche' tra contorno e retta c'e' carta; al primo tratto di coperchio (l'angolo vero,
                # tondo o rotto) ci si ferma: l'angolo resta com'e'.
                for kk, stp in ((k1, 1), (k0, -1)):
                    run = []; fails = 0; last_ok = -1
                    i = kk + stp
                    while 0 <= i < len(ch) and 0 < rb[i] < dpi * 0.1:
                        tgt = p[ch[i]].copy(); tgt[pos] = a_ * tgt[alo] + b_
                        smp3 = np.array([p[ch[i]] + f * (tgt - p[ch[i]]) for f in (0.3, 0.6, 0.9)])
                        try: ok = float(np.mean(NL(smp3))) >= 0.66
                        except Exception: ok = False
                        run.append(i)
                        if ok: fails = 0; last_ok = len(run) - 1
                        else:
                            fails += 1
                            if fails > 3: break
                        i += stp
                    if last_ok < 3: continue
                    rr = np.array(run[:last_ok + 1])
                    # pendenza del contorno rispetto al lato: una riga presa per bordo corre PIANA (CS_0442), un angolo
                    # tondo SCENDE sempre di piu'. La coda in discesa (l'inizio dell'angolo) si lascia com'e'.
                    av = p[ch[rr], alo]; dv = rb[rr]
                    sl = np.abs(np.diff(dv)) / np.maximum(np.abs(np.diff(av)), 0.3)
                    sl = np.concatenate([[0.0], np.convolve(sl, np.ones(5) / 5, mode='same')])
                    e = len(rr)
                    while e > 0 and sl[e - 1] > 0.5: e -= 1
                    rr, sl = rr[:e], sl[:e]
                    if len(rr) < 20: continue
                    dmax = rb[rr].max(); span_a = abs(p[ch[rr[-1]], alo] - p[ch[rr[0]], alo]) + 1
                    flat = float(np.mean(sl < 0.2))
                    if dmax >= dmin and span_a >= max(20, 6 * dmax) and flat >= 0.6:
                        p[ch[rr], pos] = a_ * p[ch[rr], alo] + b_
        done.append(name)
    return p, ''.join(done)
_FE_DBG = None


# ------------------------------------------------------------------ (4.86) LAVORO IN PARALLELO, RISULTATO IDENTICO
# Il motore e' una catena lunga, ma alcuni pezzi non dipendono l'uno dall'altro (i due scontorni sul coperchio bianco,
# i tasselli di un'operazione locale, la materia che l'arbitro potrebbe chiedere). Qui si fanno insieme, su piu'
# processori, con la garanzia che il risultato sia lo STESSO del giro in fila:
#  - un pezzo staccato gira su una copia privata di LAST_CUT (le sue scritture si annotano in ordine e si ripetono
#    su quella vera al punto esatto in cui il giro in fila le avrebbe fatte);
#  - si annota anche cosa ha LETTO da LAST_CUT che non aveva scritto lui: se al momento di usarlo quei valori non sono
#    gli stessi, il risultato si butta e il pezzo si rifa' in fila. Mai un risultato diverso.
import threading as _thr
import types as _types
PAR = True                 # spento: tutto in fila come prima
_MISSING = object()


def _par_n():
    """quanti processori puo' usare questo taglio (quelli dati a OpenCV dal lavoro, non piu' di quelli veri)"""
    if not PAR: return 1
    try: n = int(cv2.getNumThreads())
    except Exception: n = 1
    return max(1, min(n, os.cpu_count() or 1))


def _ram_free_mb():
    """memoria libera adesso (MB), o None se non si sa: allora niente lavoro in parallelo (che ne chiede di piu')"""
    try:
        if os.name == 'nt':
            import ctypes
            class MS(ctypes.Structure):
                _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong), ('ullTotalPhys', ctypes.c_ulonglong),
                            ('ullAvailPhys', ctypes.c_ulonglong), ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                            ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong), ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
            m = MS(); m.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)): return m.ullAvailPhys / 2 ** 20
            return None
        if os.path.exists('/proc/meminfo'):
            with open('/proc/meminfo') as fh:
                for ln in fh:
                    if ln.startswith('MemAvailable:'): return int(ln.split()[1]) / 1024.0
            return None
        import subprocess                                  # macOS: pagine libere + inattive
        out = subprocess.run(['vm_stat'], capture_output=True, text=True, timeout=3).stdout
        pg = 4096
        for ln in out.splitlines():
            if 'page size of' in ln: pg = int(ln.split('page size of')[1].split()[0])
        def v(key):
            for ln in out.splitlines():
                if ln.startswith(key): return int(ln.split(':')[1].strip().rstrip('.'))
            return 0
        return (v('Pages free') + v('Pages inactive') + v('Pages speculative')) * pg / 2 ** 20
    except Exception:
        return None


def _par_room(img, bytes_per_px):
    """c'e' memoria per un pezzo in parallelo su questa immagine? (il motore usa ~230 byte per pixel al massimo)"""
    free = _ram_free_mb()
    if free is None: return False
    need = img.shape[0] * img.shape[1] * bytes_per_px / 2 ** 20
    return free > need * 1.3 + 1500


class _LogDict(dict):
    """LAST_CUT privato di un pezzo staccato: annota le scritture (in ordine) e le letture di chiavi non sue"""
    def __init__(self, base):
        super().__init__(base); self.log = []; self.ext = {}; self.own = set(); self.whole = False; self.cleared = False

    def _rd(self, k):
        if not self.cleared and k not in self.own and k not in self.ext:
            try: self.ext[k] = dict.get(self, k, _MISSING)
            except TypeError: self.whole = True
    def __getitem__(self, k): self._rd(k); return dict.__getitem__(self, k)
    def get(self, k, d=None): self._rd(k); return dict.get(self, k, d)
    def __contains__(self, k): self._rd(k); return dict.__contains__(self, k)
    def __setitem__(self, k, v): self.own.add(k); self.log.append(('s', k, v)); dict.__setitem__(self, k, v)
    def __delitem__(self, k): self._rd(k); self.own.add(k); self.log.append(('d', k)); dict.__delitem__(self, k)
    def update(self, *a, **kw):
        for k, v in dict(*a, **kw).items(): self[k] = v
    def setdefault(self, k, d=None):
        if k not in self: self[k] = d
        return self[k]
    def pop(self, k, *d):
        self._rd(k); self.own.add(k); self.log.append(('p', k)); return dict.pop(self, k, *d)
    def popitem(self): self.whole = True; k, v = dict.popitem(self); self.own.add(k); self.log.append(('p', k)); return k, v
    def clear(self): self.log.append(('c',)); self.cleared = True; dict.clear(self)
    def _all(self):
        if not self.cleared: self.whole = True
    def __iter__(self): self._all(); return dict.__iter__(self)
    def keys(self): self._all(); return dict.keys(self)
    def items(self): self._all(); return dict.items(self)
    def values(self): self._all(); return dict.values(self)
    def __len__(self): self._all(); return dict.__len__(self)
    def copy(self): self._all(); return dict(dict.items(self))


def _same(a, b):
    if a is b: return True
    try:
        if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
            return isinstance(a, np.ndarray) and isinstance(b, np.ndarray) and a.shape == b.shape and a.dtype == b.dtype and np.array_equal(a, b)
        if type(a) is not type(b): return False
        if isinstance(a, (list, tuple)): return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
        if isinstance(a, dict): return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
        r = a == b
        return bool(r) if isinstance(r, (bool, np.bool_)) else False
    except Exception:
        return False


def _dc(v):
    """copia dei contenitori (dict, liste, insiemi) di LAST_CUT: un pezzo staccato non deve vedere ne' toccare quelli veri"""
    if isinstance(v, dict): return type(v)((k, _dc(x)) for k, x in v.items()) if type(v) is dict else v
    if isinstance(v, list): return [_dc(x) for x in v]
    if isinstance(v, tuple): return tuple(_dc(x) for x in v)
    if isinstance(v, set): return set(v)
    return v


def _isolated(fn):
    """fn (funzione del motore) legata a una copia del motore in cui LAST_CUT e' privato -> (funzione, LAST_CUT privato)"""
    lc = _LogDict({k: _dc(v) for k, v in dict.items(LAST_CUT)})
    g = globals(); g2 = dict(g); g2['LAST_CUT'] = lc
    for k, v in g.items():
        if isinstance(v, _types.FunctionType) and v.__globals__ is g:
            nf = _types.FunctionType(v.__code__, g2, v.__name__, v.__defaults__, v.__closure__)
            nf.__kwdefaults__ = v.__kwdefaults__
            g2[k] = nf
    return g2[fn.__name__], lc


def _spawn(fn, *a, thread=True, **kw):
    """fa partire fn staccata (in un altro filo, o qui se thread=False) -> lavoro da chiudere con _join"""
    f2, lc = _isolated(fn)
    if os.environ.get('SCN_PAR_RO'):                 # prova: nessun pezzo staccato deve scrivere nelle immagini che riceve
        def ro(x):
            if isinstance(x, np.ndarray): x = x.view(); x.flags.writeable = False
            return x
        a = tuple(ro(x) for x in a); kw = {k: ro(v) for k, v in kw.items()}
    job = {'lc': lc, 'res': None, 'err': None, 't': None}
    def run():
        try: job['res'] = f2(*a, **kw)
        except BaseException as e: job['err'] = e
    if thread:
        job['t'] = _thr.Thread(target=run, daemon=True, name='motore-' + fn.__name__); job['t'].start()
    else:
        run()
    return job


def _join(job, check=True):
    """chiude un lavoro staccato al punto in cui il giro in fila l'avrebbe fatto. check: le letture da LAST_CUT
    devono tornare con quello che c'e' adesso (se no -> (False, None): va rifatto in fila).
    -> (True, risultato) con le scritture ripetute su LAST_CUT (e l'errore, se c'era, rilanciato come in fila)"""
    if job['t'] is not None: job['t'].join()
    lc = job['lc']
    if check:
        if lc.whole: return False, None
        for k, v in lc.ext.items():
            if not _same(v, LAST_CUT.get(k, _MISSING)): return False, None
    for op in lc.log:
        if op[0] == 's': LAST_CUT[op[1]] = op[2]
        elif op[0] == 'c': LAST_CUT.clear()
        else: LAST_CUT.pop(op[1], None)
    if job['err'] is not None: raise job['err']
    return True, job['res']


def _disk_erode(m, r):
    """erosione con un disco di raggio r (px) via distanza euclidea esatta: costo indipendente da r"""
    d = cv2.distanceTransform((m > 0).astype(np.uint8), cv2.DIST_L2, 5)
    return (d > r + 0.5).view(np.uint8) * np.uint8(255)          # (4.86) stesso risultato, senza la tela a 64 bit


def _disk_dilate(m, r):
    d = cv2.distanceTransform((m == 0).astype(np.uint8), cv2.DIST_L2, 5)
    return (d <= r + 0.5).view(np.uint8) * np.uint8(255)


def _tiled(can, fn, pad, band1, up, off, tile=512, out=None, fill_far=None):
    """applica fn (operazione locale, raggio d'azione <= pad px) solo ai tasselli della tela che toccano band1
    (maschera a 1x, la tela e' 'up' volte piu' grande e spostata di 'off' px). Il resto resta com'e' (o fill_far)."""
    H, W = can.shape[:2]
    res = can.copy() if out is None else out
    if fill_far is not None: res[:] = fill_far
    h1, w1 = band1.shape
    todo = []
    for y0 in range(0, H, tile):
        for x0 in range(0, W, tile):
            y1, x1 = min(H, y0 + tile), min(W, x0 + tile)
            by0, by1 = max(0, (y0 - off) // up - 1), min(h1, (y1 - off) // up + 2)
            bx0, bx1 = max(0, (x0 - off) // up - 1), min(w1, (x1 - off) // up + 2)
            if by1 <= by0 or bx1 <= bx0 or not band1[by0:by1, bx0:bx1].any(): continue
            todo.append((y0, y1, x0, x1))
    def one(t):
        y0, y1, x0, x1 = t
        Y0, Y1, X0, X1 = max(0, y0 - pad), min(H, y1 + pad), max(0, x0 - pad), min(W, x1 + pad)
        r = fn(can[Y0:Y1, X0:X1])
        res[y0:y1, x0:x1] = r[y0 - Y0:y0 - Y0 + (y1 - y0), x0 - X0:x0 - X0 + (x1 - x0)]
    # (4.86) i tasselli non si toccano (ognuno legge la tela e scrive solo il suo pezzo): si fanno insieme
    n = _par_n() if res is not can else 1
    if n > 1 and len(todo) > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(min(n, len(todo))) as ex: list(ex.map(one, todo))
    else:
        for t in todo: one(t)
    return res


_RECTS = {}


def _ker_rects(k):
    """(5.0) un nucleo simmetrico 'a righe centrate' (ellisse di OpenCV) come unione di rettangoli centrati (w, h)
    -> lista, o None se il nucleo non e' di quel tipo (allora si usa il nucleo com'e')"""
    key = (k.shape, k.tobytes())
    if key in _RECTS: return _RECTS[key]
    R = None
    try:
        kb = k != 0; kh, kw = kb.shape; cy, cx = kh // 2, kw // 2; ws = []
        for y in range(kh):
            xs = np.where(kb[y])[0]
            if not len(xs) or len(xs) != xs[-1] - xs[0] + 1 or xs[0] + xs[-1] != 2 * cx: raise ValueError
            ws.append(cx - int(xs[0]))
        ws = np.array(ws); R = []
        for w in sorted(set(ws.tolist())):
            rows = np.where(ws >= w)[0]; h = cy - int(rows[0])
            if rows[-1] != cy + h or len(rows) != 2 * h + 1: raise ValueError
            R.append((w, h))
        R = [(w, h) for w, h in R if not any(w2 >= w and h2 >= h and (w2, h2) != (w, h) for w2, h2 in R)]
        chk = np.zeros_like(kb)
        for w, h in R: chk[cy - h:cy + h + 1, cx - w:cx + w + 1] = True
        if not np.array_equal(chk, kb): R = None
    except Exception:
        R = None
    _RECTS[key] = R
    return R


def _dilate_big(m, k):
    """(5.0) = cv2.dilate(m, k) (stesso risultato al bit), piu' svelto per le ellissi grandi: il massimo sull'unione di
    rettangoli e' il massimo dei massimi sui rettangoli, e i rettangoli OpenCV li fa per righe e colonne"""
    R = _ker_rects(k) if k.shape[0] >= 61 and k.shape[0] == k.shape[1] and k.shape[0] % 2 == 1 else None
    if R is None: return cv2.dilate(m, k)
    out = None; hc = m; wp = 0
    for w, h in R:
        if w > wp: hc = cv2.dilate(hc, cv2.getStructuringElement(cv2.MORPH_RECT, (2 * (w - wp) + 1, 1))); wp = w
        d = cv2.dilate(hc, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2 * h + 1)))
        out = d if out is None else np.maximum(out, d, out=out)
    return out


def _disk_open(m, r): return _disk_dilate(_disk_erode(m, r), r)
def _disk_close(m, r): return _disk_erode(_disk_dilate(m, r), r)


def _final_edge(img, res, dpi):
    """BORDO FINALE, uguale per ogni tipo di carta (10/11/2026, CS_0409-0413). Qualunque scontorno abbia vinto, ogni
    punto del bordo va dove la CARTA finisce e comincia il COPERCHIO (o la sua ombra), misurato nella scansione vera:
      - il colore della carta si misura appena dentro, quello del coperchio appena fuori, su quella stampa;
      - l'ombra sul coperchio ha il colore del coperchio (grigio, un po' blu), il filo scuro o marrone del bordo della
        carta ha il colore della carta: cosi' l'ombra resta fuori e il bordino vero resta dentro;
      - dove carta e coperchio hanno lo stesso colore (carta bianca neutra, foto grigia fino al bordo) il punto resta
        dov'era; si sposta al massimo di ~0,4 mm, e solo se il cambio e' chiaro.
    Le crepe strette (la carta e' intera ma spaccata, si vede il coperchio dentro) si chiudono: il contorno e' della carta.
    -> (out, alpha, ang) nuovi oppure None se non serve cambiare."""
    out, al, ang = res
    tr = LAST_CUT.get('_tr')
    if tr is None or out.ndim != 3 or img.ndim != 3: return None
    Minv, ox, oy = tr
    Minv = np.asarray(Minv, np.float64)
    if Minv.shape == (2, 3): Minv = np.vstack([Minv, [0, 0, 1]])
    H, W = al.shape
    m = (al > 127).astype(np.uint8)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    if len(c) < 200: return None
    # contorno ricampionato a 1 px e appena liscio, normali verso fuori
    seg = np.hypot(*np.diff(np.vstack([c, c[:1]]), axis=0).T); cum = np.concatenate([[0], np.cumsum(seg)])
    t = np.arange(0, cum[-1], 1.0); cc = np.vstack([c, c[:1]])
    pts = np.stack([np.interp(t, cum, cc[:, 0]), np.interp(t, cum, cc[:, 1])], 1)
    pts = _smooth_closed(pts, 1.5)
    n = len(pts)
    tg = np.roll(pts, -4, 0) - np.roll(pts, 4, 0)
    nrm = np.stack([tg[:, 1], -tg[:, 0]], 1); nrm /= (np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9)
    q = np.round(pts + 5 * nrm).astype(int)
    if (m[np.clip(q[:, 1], 0, H - 1), np.clip(q[:, 0], 0, W - 1)] > 0).mean() > 0.5: nrm = -nrm
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 0.8).astype(np.float32) / 255, cv2.COLOR_BGR2LAB); lab[..., 0] *= 2.55
    Hi, Wi = img.shape[:2]
    ds = np.arange(-24.0, 18.01, 0.5)
    def to_raw(P):
        Q = (P + np.float64([ox, oy])).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(Q, Minv).reshape(-1, 2).astype(np.float32)
    S = np.empty((len(ds), n, 3), np.float32)
    Tx = cv2.blur(_texture(img), (3, 3)).astype(np.float32)
    T = np.empty((len(ds), n), np.float32)
    for i, d in enumerate(ds):
        p = to_raw(pts + d * nrm)
        S[i] = cv2.remap(lab, p[:, 0].reshape(1, -1), p[:, 1].reshape(1, -1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
        T[i] = cv2.remap(Tx, p[:, 0].reshape(1, -1), p[:, 1].reshape(1, -1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
    k = 2   # media lungo il contorno (+-2 px): meno rumore, il dentello resta
    Sp = np.concatenate([S[:, -k:], S, S[:, :k]], 1)
    S = sum(Sp[:, j:j + n] for j in range(2 * k + 1)) / (2 * k + 1)
    Tq = np.concatenate([T[:, -k:], T, T[:, :k]], 1); T = sum(Tq[:, j:j + n] for j in range(2 * k + 1)) / (2 * k + 1)
    inner = (ds >= -20) & (ds <= -13)
    # coperchio: la parte chiara della cornice della zona (come material_mask), per il colore
    f = max(6, int(dpi * 0.02))
    fr = np.concatenate([lab[:f].reshape(-1, 3), lab[-f:].reshape(-1, 3), lab[:, :f].reshape(-1, 3), lab[:, -f:].reshape(-1, 3)])
    Lq = float(np.percentile(fr[:, 0], 70)); L0, a0, b0 = np.median(fr[fr[:, 0] > Lq - 8], 0)
    P_in = np.median(S[inner], 0)                                   # carta, punto per punto (n, 3)
    P = np.median(P_in, 0)
    v = np.array([P[1] - a0, P[2] - b0]); vn = float(np.hypot(*v))
    info = {'tinta': round(vn, 1)}
    LAST_CUT['finale'] = info
    if vn < 2.0:
        info['esito'] = 'carta dello stesso colore del coperchio: resta'; return None
    u = v / vn
    sc = ((S[..., 1] - a0) * u[0] + (S[..., 2] - b0) * u[1]) / vn          # 0 = coperchio (anche in ombra), 1 = carta
    Ls = S[..., 0]
    # il bordo e' l'ULTIMO salto netto del colore della carta andando verso fuori: da carta (o dal suo filo, piu' scuro
    # e piu' colorato) a coperchio. L'ombra accanto alla carta prende un po' del suo colore (riflesso), ma molto meno:
    # per questo conta il salto e non una soglia fissa.
    Pref = np.median(sc[inner], 0)                                   # livello della carta, punto per punto
    scs = (sc + np.roll(sc, 1, 0)) / 2; scs[0] = sc[0]
    # Carta = almeno il colore pieno della carta (il filo marrone o scuro del bordo ne ha di piu': resta dentro).
    # L'ombra accanto alla carta spessa prende un po' del suo colore per riflesso, ma sempre MENO della carta: resta
    # fuori (CS_0342, CS_0413). Il bordo e' l'ultimo punto 'carta' andando verso fuori, se dopo per 3 px non ce n'e' piu'.
    thr = (0.92 * Pref)[None, :]
    # ...e con la GRANA della carta (o il filo scuro del bordo). Accanto alla carta spessa il coperchio prende una
    # fascia di luce riflessa quasi del colore della carta, ma LISCIA (CS_0325, CS_0369, CS_0370): quella resta fuori.
    Tin = np.median(T[inner], 0); Lin = np.median(Ls[inner], 0)
    Ts = (T + np.roll(T, 1, 0)) / 2
    grain = (Ts >= 0.55 * Tin[None, :]) | (Ls < (Lin - 8)[None, :])
    above = (scs >= thr) & grain
    i0 = int(np.searchsorted(ds, -14.0))
    run = 6
    rest = np.lib.stride_tricks.sliding_window_view(~above[1:], run, axis=0).all(-1)    # rest[j]: j+1..j+run sotto
    cand = above[:rest.shape[0]] & rest
    cand[:i0] = False
    has = cand.any(0)
    last = cand.shape[0] - 1 - np.argmax(cand[::-1], 0)
    jj = np.clip(last, 0, len(ds) - 2); ar = np.arange(n)
    v0, v1 = scs[jj, ar], scs[jj + 1, ar]
    fr_ = np.clip((v0 - thr[0]) / np.maximum(v0 - v1, 1e-3), 0, 1)
    d_e = ds[jj] + 0.5 * fr_ - 0.25
    ok_in = Pref > 0.72
    far = ds >= 12
    Pfar = np.median(sc[far], 0)
    ok_out = (Pfar < 0.75 * Pref) & (np.median(Ls[far], 0) > 0.75 * L0)
    # verso DENTRO il bordo va a META' strada tra il colore della carta e quello di fuori (il passaggio e' sfumato di
    # 2-3 px: la soglia alta stringerebbe troppo), e solo se quello che si toglie sta sotto quella meta': coperchio o
    # ombra, mai carta (CS_0421)
    midl = 0.5 * (Pref + Pfar)
    belowm = scs < midl[None, :]
    staym = np.lib.stride_tricks.sliding_window_view(belowm[1:], 6, axis=0).all(-1)
    crm = (~belowm[:staym.shape[0]]) & staym; crm[:i0] = False
    has_m = crm.any(0)
    lastm = crm.shape[0] - 1 - np.argmax(crm[::-1], 0)
    jm = np.clip(lastm, 0, len(ds) - 2)
    w0, w1 = scs[jm, ar], scs[jm + 1, ar]
    d_mid = ds[jm] + 0.5 * np.clip((w0 - midl) / np.maximum(w0 - w1, 1e-3), 0, 1) - 0.25
    inward = d_e < 0
    d_e = np.where(inward & has_m, np.minimum(0.0, d_mid), d_e)
    cut_lid = np.ones(n, bool)
    for i in np.where(d_e < -1.0)[0]:
        sel_ = (ds > d_e[i]) & (ds <= 0)
        # ...e chiaro come un'ombra sul coperchio: una fascia SCURA e' il fianco della carta spessa (CS_0383), resta
        if sel_.any(): cut_lid[i] = (np.median(sc[sel_, i]) < midl[i] + 0.05) and (np.median(Ls[sel_, i]) > 0.75 * L0)
    # verso FUORI solo su carta chiara come quella appena dentro (il filo scuro del bordo al massimo 1,5 px), e oltre i
    # 4 px solo se lo scontorno ha riconosciuto un bordo bianco vero: una foto scura o un cielo fino al bordo hanno
    # accanto ombra del coperchio, non carta (CS_0369, CS_0370)
    big_ok = str(LAST_CUT.get('bianco', '')).startswith('si')
    out_ok = np.ones(n, bool)
    for i in np.where(d_e > 1.0)[0]:
        sel_ = (ds > 0) & (ds <= d_e[i])
        if not sel_.any(): continue
        # px piu' scuri E meno colorati della carta = ombra (il filo del bordo e' piu' scuro ma PIU' colorato: conta carta)
        dark = ((Ls[sel_, i] < Lin[i] - 12) & (sc[sel_, i] < Pref[i])).sum() * 0.5
        out_ok[i] = (Lin[i] > 0.8 * L0) and dark <= 1.5 and (d_e[i] <= 4.0 or big_ok)
    good = ok_in & ok_out & has & (d_e > -13.5) & (d_e < 11.5) & cut_lid & out_ok
    info['perche'] = dict(dentro=round(float(ok_in.mean()), 2), fuori=round(float(ok_out.mean()), 2), salto=round(float(has.mean()), 2),
                          coperchio=round(float(cut_lid.mean()), 2), fuori_ok=round(float(out_ok.mean()), 2), range=round(float(((d_e > -13.5) & (d_e < 11.5)).mean()), 2))
    info['validi'] = round(float(good.mean()), 2)
    if _FE_DBG is not None:
        _FE_DBG.update(ds=ds, sc=sc, Ls=Ls, L0=L0, ok_in=ok_in, ok_out=ok_out, has=has, d_e=d_e, pts=pts.copy(), nrm=nrm.copy(), P=P, lid=(L0, a0, b0))
    if good.mean() < 0.35:
        info['esito'] = 'bordo poco chiaro: resta'; return None
    idx = np.arange(n); gi = np.where(good)[0]
    off = np.interp(idx, gi, d_e[gi], period=n)
    # dove per un tratto lungo non si misura niente, non si inventa: lo spostamento si spegne
    # (5.0) stessa distanza (interi, esatta) senza la tabella n x 4000: il piu' vicino sul giro e' il precedente o il
    # seguente tra quelli misurati (o il primo/l'ultimo, passando dalla fine all'inizio)
    gs_ = gi[::max(1, len(gi) // 4000)]; p_ = np.searchsorted(gs_, idx)
    dist = np.abs(idx[:, None] - np.stack([gs_[np.minimum(p_, len(gs_) - 1)], gs_[np.maximum(p_ - 1, 0)],
                                           np.full(n, gs_[0]), np.full(n, gs_[-1])], 1))
    dist = np.minimum(dist, n - dist).min(1)
    off = np.where(dist > 12, 0.0, off)
    # lo spostamento corregge un errore che cambia piano lungo il bordo (la forma, dentelli compresi, c'e' gia' nel
    # contorno): mediana larga, cosi' niente scalini dove la misura salta tra carta e ombra
    off = _circ_median(off, 31)
    rr = 12; kg = np.exp(-0.5 * (np.arange(-rr, rr + 1) / 4.0) ** 2); kg /= kg.sum()
    off = np.convolve(np.concatenate([off[-rr:], off, off[:rr]]), kg, mode='valid')
    info['sposta'] = (round(float(np.percentile(off, 5)), 1), round(float(np.median(off)), 1), round(float(np.percentile(off, 95)), 1))
    # (3.58, CS_0442) bordo gia' al posto giusto: si guarda comunque se un lato dritto ha una gobba (riga d'inchiostro
    # presa per bordo). Prima qui si usciva subito e la correzione dei lati non partiva mai (a 600 dpi succede spesso).
    small = np.mean(np.abs(off)) < 0.6 and np.percentile(np.abs(off), 95) < 1.6
    if small: off = np.zeros_like(off)
    newp = pts + off[:, None] * nrm
    def notlid(P_, ref_pts=None):
        q = to_raw(P_)
        smp = cv2.remap(lab, q[:, 0].reshape(1, -1), q[:, 1].reshape(1, -1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
        # carta/inchiostro = di un ALTRO COLORE del coperchio, o nero come l'inchiostro. Solo piu' scuro non basta:
        # accanto alla carta spessa l'ombra sul coperchio e' grigia e scura (CS_0383); nel dubbio non si riempie.
        dL = L0 - smp[:, 0]; dC = np.hypot(smp[:, 1] - a0, smp[:, 2] - b0)
        ink = (dC > max(6.0, 0.8 * vn)) | (dL > 0.6 * L0)
        if ref_pts is None or len(ref_pts) < 20: return ink
        # ...oppure dello stesso colore della carta che sul resto di quel lato arriva fino alla retta (carta chiara
        # quasi come il coperchio, CS_0442): piu' vicino a quella che al coperchio, di molto
        qr = to_raw(ref_pts[::max(1, len(ref_pts) // 200)])
        rs = cv2.remap(lab, qr[:, 0].reshape(1, -1), qr[:, 1].reshape(1, -1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
        ref = np.median(rs, 0)
        def dist(x, c): return np.hypot(0.5 * (x[:, 0] - c[0]), np.hypot(x[:, 1] - c[1], x[:, 2] - c[2]))
        lidc = np.array([L0, a0, b0])
        if float(dist(ref[None], lidc)[0]) < 5.0: return ink           # carta e coperchio uguali: non si capisce
        return ink | (dist(smp, ref) < 0.5 * dist(smp, lidc))
    newp, dritti = _straight_sides(newp, dpi, notlid, only_fill=small)
    if dritti: info['dritti'] = dritti
    if small:
        mv = np.abs(newp - pts).max(1)
        if mv.max() < 1.5 or (mv > 1.0).sum() < 10:
            info['esito'] = 'gia\' giusto'; return None
        info['lati'] = int((mv > 1.0).sum())
    # nuova tela piu' larga, ricampionata dalla scansione con la stessa geometria (solo rotazione: niente deformazioni)
    mg = 18
    A = Minv @ np.array([[1, 0, ox - mg], [0, 1, oy - mg], [0, 0, 1]], np.float64)
    W2, H2 = W + 2 * mg, H + 2 * mg
    big = cv2.warpPerspective(img, A, (W2, H2), flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    keep = al > 0
    big[mg:mg + H, mg:mg + W][keep] = out[keep]                        # dentro: i pixel di prima, identici
    up = 4
    can = np.zeros((H2 * up, W2 * up), np.uint8)
    cv2.fillPoly(can, [np.round((newp + mg) * up * 16).astype(np.int32)], 255, lineType=cv2.LINE_8, shift=4)
    # punte e tacche piu' strette di ~0,4 mm (granelli di polvere sul bordo, l'imbocco di una crepa) non sono forma
    # (3.53) apertura/chiusura con un disco fatte con la distanza esatta invece che col kernel: stesso risultato
    # (al quarto di pixel), ma il tempo non cresce col raggio. Prima qui se ne andavano ~15 s per foto.
    rs = max(3, int(round(dpi * 0.008))) * up
    rc = int(dpi * 0.03) * up
    thr_deep = dpi * 0.06 * up
    # (3.53) si lavora solo a tasselli lungo il bordo: lontano dal bordo la sagoma e' tutta piena o tutta vuota e
    # aperture/chiusure non cambiano niente. Prima si rifaceva tutta la tela a 4x (~70 milioni di pixel) piu' volte.
    m1 = np.zeros((H2, W2), np.uint8)
    cv2.fillPoly(m1, [np.round((newp + mg) * 16).astype(np.int32)], 1, lineType=cv2.LINE_8, shift=4)
    B = int(np.ceil(max(4 * rs, 2 * rc, thr_deep) / up)) + 4
    din = cv2.distanceTransform(m1, cv2.DIST_L2, 3); dout = cv2.distanceTransform(1 - m1, cv2.DIST_L2, 3)
    band1 = (din <= B) & (dout <= B)
    canp = cv2.copyMakeBorder(can, rs + 2, rs + 2, rs + 2, rs + 2, cv2.BORDER_CONSTANT, value=0)
    canp = _tiled(canp, lambda t: _disk_close(_disk_open(t, rs), rs), 4 * rs + 4, band1, up, rs + 2)
    can = canp[rs + 2:-rs - 2, rs + 2:-rs - 2]
    # crepe strette: dentro la sagoma chiusa, profonde, larghe meno di ~1,5 mm
    canp = cv2.copyMakeBorder(can, rc + 2, rc + 2, rc + 2, rc + 2, cv2.BORDER_CONSTANT, value=0)
    clo = _tiled(canp, lambda t: _disk_close(t, rc), 2 * rc + 4, band1, up, rc + 2)[rc + 2:-rc - 2, rc + 2:-rc - 2]
    gap = cv2.bitwise_and(cv2.compare(clo, 0, cv2.CMP_GT), cv2.compare(can, 0, cv2.CMP_EQ))    # (5.0) 0/255 invece di 0/1: usata solo come 'non zero'
    if cv2.countNonZero(gap):
        g0 = gap[:H2 * up, :W2 * up]                                              # anche una crepa di 1 px conta
        g1 = g0[0::up] | g0[1::up]                                                # (5.0) = .reshape(H2, up, W2, up).max((1, 3)), piu' svelto
        for i in range(2, up): g1 |= g0[i::up]
        g2 = g1[:, 0::up] | g1[:, 1::up]
        for i in range(2, up): g2 |= g1[:, i::up]
        g1 = g2 > 0
        g1 = cv2.dilate(g1.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        dtc = _tiled(clo, lambda t: np.minimum(cv2.distanceTransform((t > 0).astype(np.uint8), cv2.DIST_L2, 3), 65000.0),
                     int(thr_deep) + 4, g1, up, 0, out=np.zeros(clo.shape, np.float32), fill_far=thr_deep + 1)
        nl, lb, st, _ = cv2.connectedComponentsWithStats(gap, 8)
        deep = np.zeros(nl, bool)
        for j in range(1, nl):
            x_, y_, w_, h_, a_ = st[j]
            sub = lb[y_:y_ + h_, x_:x_ + w_] == j
            if dtc[y_:y_ + h_, x_:x_ + w_][sub].max() > dpi * 0.06 * up: deep[j] = True
        if deep.any():
            can = can.copy()                                                     # (5.0) solo i pezzi profondi, nel loro riquadro
            for j in np.where(deep)[0]:
                x_, y_, w_, h_ = st[j, :4]; cv_ = can[y_:y_ + h_, x_:x_ + w_]; cv_[lb[y_:y_ + h_, x_:x_ + w_] == j] = 255
            info['crepe'] = int(deep.sum())
    al2 = cv2.resize(can, (W2, H2), interpolation=cv2.INTER_AREA)
    ys, xs = np.where(al2 > 0)
    if not len(ys): return None
    ya, yb, xa, xb = max(ys.min() - 2, 0), min(ys.max() + 3, H2), max(xs.min() - 2, 0), min(xs.max() + 3, W2)
    LAST_CUT['_tr'] = (Minv, ox + xa - mg, oy + ya - mg)
    info['esito'] = 'lati raddrizzati' if small else 'bordo spostato sulla carta vera'
    return big[ya:yb, xa:xb], al2[ya:yb, xa:xb], ang


def _dims(al):
    m = (al > 127).astype(np.uint8)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return (0.0, 0.0)
    (_, _), (w, h), _ = cv2.minAreaRect(max(cs, key=cv2.contourArea))
    return tuple(sorted((float(w), float(h))))


def _ellipse_fit(al):
    """(4.91) quanto la sagoma combacia con l'ellisse che la descrive (1 = cerchio/ovale perfetto)."""
    m = (al > 127).astype(np.uint8)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return 0.0
    c = max(cs, key=cv2.contourArea)
    if len(c) < 20: return 0.0
    e = cv2.fitEllipse(c)
    em = np.zeros_like(m); cv2.ellipse(em, e, 1, -1)
    mm_ = np.zeros_like(m); cv2.drawContours(mm_, [c], -1, 1, -1)
    u = int((mm_ | em).sum())
    return float((mm_ & em).sum()) / u if u else 0.0


def _regular_trim(al, dpi):
    """(4.91, CS_0711) su una forma regolare (cerchio/ovale) toglie solo cio' che SPORGE dalla sua ellisse: il fianco
    chiaro di un cartoncino spesso o un pezzo d'ombra preso col bordo. L'ellisse si trova sui punti del contorno che
    la seguono (i punti che sporgono non contano), poi si taglia solo fuori dall'ellisse + la sua tolleranza: le
    tacche e i morsi veri, verso dentro, restano com'erano; nulla si aggiunge. -> (alpha, nota) o (None, motivo)."""
    m = (al > 127).astype(np.uint8)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None, 'niente contorno'
    P = max(cs, key=cv2.contourArea)[:, 0, :].astype(np.float64)
    if len(P) < 50: return None, 'contorno corto'

    def resid(e):
        (cx, cy), (A, B), th = e; t = math.radians(th); c, s = math.cos(t), math.sin(t)
        x = (P[:, 0] - cx) * c + (P[:, 1] - cy) * s; y = -(P[:, 0] - cx) * s + (P[:, 1] - cy) * c
        return (np.sqrt((x / (A / 2)) ** 2 + (y / (B / 2)) ** 2) - 1) * (A + B) / 4
    Q = P; e = None; med = mad = 0.0
    for _ in range(5):
        e = cv2.fitEllipse(Q.astype(np.float32)); d = resid(e)
        med = float(np.median(d)); mad = float(np.median(np.abs(d - med)) * 1.4826 + 0.5)
        keep = d <= med + max(2.5 * mad, 1.5)
        if keep.sum() < 50: return None, 'ellisse instabile'
        Q = P[keep]
    d = resid(e); fuori = float((d > med + max(2.5 * mad, 1.5) + 1).mean())
    if mad > dpi * 0.01 or fuori > 0.25 or fuori < 0.002: return None, 'niente da togliere'
    mg = med + max(2.5 * mad, 1.5)
    (cx, cy), (A, B), th = e; t = math.radians(th); c, s = math.cos(t), math.sin(t)
    H, W = al.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    x = (xx - cx) * c + (yy - cy) * s; y = -(xx - cx) * s + (yy - cy) * c
    dist = (np.sqrt((x / (A / 2)) ** 2 + (y / (B / 2)) ** 2) - 1) * ((A + B) / 4)
    cov = (np.clip(mg + 0.5 - dist, 0, 1) * 255).astype(np.uint8)
    out = np.minimum(al, cov)
    tolti = int(((al > 127) & (out <= 127)).sum())
    return out, 'tolto quello che sporgeva dall\'ellisse (%.1f%% del bordo, %d px)' % (fuori * 100, tolti)


def _referee(img, dpi, prior, res, spec=None):
    """ARBITRO (10/11/2026, CS_0425). L'anteprima vede sempre la carta intera contro il coperchio bianco: le sue misure
    (prior) sono il riferimento. Se lo scontorno vinto e' piu' piccolo della carta su un lato (ha tagliato dentro:
    tenuto solo la foto, perso il bordo bianco), si rifa' lo scontorno dalla materia SENZA i controlli di prudenza e lo
    si accetta solo se le sue misure tornano con quelle della carta dell'anteprima."""
    if prior is None or img.ndim != 3 or LAST_CUT.get('_contrast'): return res
    if LAST_CUT.get('istantanea'): return res          # (3.70) gia' tagliata sui quattro lati veri della cornice: l'anteprima la vede piu' larga per via dell'ombra
    pd = tuple(sorted((float(prior[1][0]), float(prior[1][1]))))
    if min(pd) < dpi * 0.5: return res
    od = _dims(res[1])
    tol = lambda d: max(dpi * 0.06, 0.03 * d)
    short = [pd[i] - od[i] for i in range(2)]
    LAST_CUT['arbitro'] = 'carta %dx%d, ritaglio %dx%d' % (pd[0], pd[1], od[0], od[1])
    if all(short[i] <= tol(pd[i]) for i in range(2)): return res                    # misure giuste
    keep = {k: LAST_CUT.get(k) for k in ('mode', '_tr', '_contrast', 'bianco', 'istantanea')}
    try:
        done = False
        if spec is not None: done, mt = _join(spec)       # (4.86) gia' fatta in parallelo, se torna tutto
        if not done: mt = cut_material(img, prior, dpi, force=True)
    except Exception as e:
        mt = None; LAST_CUT['arbitro'] += ' · errore %s' % e
    if mt is None:
        LAST_CUT['arbitro'] += ' · la materia non trova la carta: resta (%s)' % LAST_CUT.get('materia', '')
        LAST_CUT.update({k: v for k, v in keep.items() if v is not None}); return res
    md = _dims(mt[1])
    # la carta vista a 100 dpi e' un po' piu' grande del vero (prende anche il bordo dell'ombra): verso il basso piu' larghi
    ok = all(pd[i] * 0.94 - dpi * 0.03 <= md[i] <= pd[i] * 1.03 + dpi * 0.06 for i in range(2)) \
        and all(md[i] > od[i] for i in range(2))
    if not ok:
        # (4.91, CS_0711) FORMA REGOLARE: un sottobicchiere tondo, una foto ovale. L'anteprima lo vede allungato dall'ombra
        # su un lato, quindi una misura non torna; ma se la materia e' un cerchio/ellisse pulito (combacia con l'ellisse
        # che lo descrive), il lato corto torna con la carta, non esce dalla carta e il ritaglio era chiaramente dentro,
        # vale la materia. Un rettangolo non ci arriva mai (contro la sua ellisse combacia al massimo per ~85%).
        try:
            ell = _ellipse_fit(mt[1])
            if ell >= 0.98 and pd[0] * 0.94 - dpi * 0.03 <= md[0] \
                    and all(md[i] <= pd[i] * 1.03 + dpi * 0.06 for i in range(2)) \
                    and all(md[i] > od[i] + tol(od[i]) for i in range(2)):
                ok = True; LAST_CUT['arbitro'] += ' · forma regolare (ellisse %.3f)' % ell
                al_t, nota = _regular_trim(mt[1], dpi)
                if al_t is not None: mt = (mt[0], al_t) + tuple(mt[2:]); LAST_CUT['arbitro'] += ' · ' + nota
        except Exception:
            pass
    if not ok:
        LAST_CUT.pop('istantanea', None)
        LAST_CUT['arbitro'] += ' · materia %dx%d non torna: resta' % md
        LAST_CUT.update({k: v for k, v in keep.items() if v is not None}); return res
    LAST_CUT['arbitro'] += ' · tagliava dentro la carta: vale la materia %dx%d' % md
    LAST_CUT['prima_arbitro'] = keep.get('mode'); LAST_CUT['mode'] = 'materia'
    return mt


def cut_like(raw16, raw8, g8):
    """(3.54) la foto a 16 bit con ESATTAMENTE il taglio appena fatto sulla copia a 8 bit della stessa scansione.
    Controllo: rifaccio la stessa trasformazione sugli 8 bit e deve tornare uguale a quello che e' uscito, altrimenti None
    (meglio salvare solo gli 8 bit che un 16 bit spostato)."""
    tr = LAST_CUT.get('_tr')
    if tr is None or raw16 is None: return None
    Minv, ox, oy = tr
    Minv = np.asarray(Minv, np.float64)
    if Minv.shape == (2, 3): Minv = np.vstack([Minv, [0, 0, 1]])
    M = Minv @ np.array([[1, 0, ox], [0, 1, oy], [0, 0, 1]], np.float64)
    H, W = g8.shape[:2]
    fl = cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP
    chk = cv2.warpPerspective(raw8, M, (W, H), flags=fl, borderMode=cv2.BORDER_REPLICATE)
    m = slice(H // 10, H - H // 10), slice(W // 10, W - W // 10)          # il centro: il bordo puo' essere ritoccato
    diff = float(np.abs(chk[m].astype(np.float32) - g8[m].astype(np.float32)).mean())
    LAST_CUT['controllo_16bit'] = round(diff, 2)
    if diff > 1.5: return None
    return cv2.warpPerspective(raw16, M, (W, H), flags=fl, borderMode=cv2.BORDER_REPLICATE)


WORK_MP_MAX = 14e6        # (3.58) e sopra questi pixel
WORK_DPI_MAX = 1200       # sopra questa risoluzione lo scontorno si calcola su una copia a 1200 dpi (3.46)


# ------------------------------------------------------------------ (3.75) LATI PULITI
CLEAN_SIDES = True


def _clean_sides(out, al, dpi, info):
    """(3.75) STAMPA DRITTA: ogni lato diventa una curva liscia (retta, al piu' un arco) messa dove finisce la CARTA.
    Il difetto (CS_0460-0463, visto su fondo nero): il bordo stava 2-3 px troppo fuori, dentro la sfumatura tra carta e
    coperchio, e lasciava un filo chiaro lungo il lato; in piu' ondeggiava di 3-8 px dove la foto al bordo cambia colore.
    Per ogni lato, punto per punto lungo la normale, si cerca dove il colore e' ancora carta per l'80% (20% di
    coperchio); dove carta e coperchio non si distinguono (foto bianca al bordo, bordo di carta bianca) quel punto non
    vota. Sui voti passa una curva di secondo grado robusta: i punti senza voto la seguono. Il lato si rifa' solo se i
    voti sono tanti e d'accordo, e solo dove il contorno di prima le sta vicino: angoli consumati, tacche e strappi
    restano com'erano. -> alpha nuova, oppure None se nessun lato e' stato rifatto."""
    k = dpi / 600.0
    A0 = al > 127
    if A0.mean() < 0.5: return None
    lab0 = cv2.cvtColor(out, cv2.COLOR_BGR2LAB).astype(np.float32)
    far = cv2.erode((~A0).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))) > 0
    if far.sum() < 300: return None
    lid = np.median(lab0[far], 0)
    w3 = np.float32([1.0, 1.5, 1.5])
    new = al.astype(np.float32) / 255.0
    done = {}
    for name, rot in (('alto', 0), ('destra', 1), ('basso', 2), ('sinistra', 3)):
        A = np.rot90(A0, rot); L = np.rot90(lab0, rot); N = np.rot90(new, rot).copy()
        H, W = A.shape
        cols = np.where(A.any(0))[0]
        if len(cols) < 200 * k: continue
        x0, x1 = int(cols[0]), int(cols[-1]); span = x1 - x0
        yb = A.argmax(0).astype(np.float32)
        xa, xb = x0 + int(0.06 * span), x1 - int(0.06 * span)
        xs = np.arange(xa, xb, max(2, int(4 * k)))
        up, dn = int(10 * k), int(18 * k)
        vx, vy = [], []
        for x in xs:
            y0 = int(yb[x]); r0, r1 = max(0, y0 - up), min(H, y0 + dn + 1)
            if y0 - r0 < 3 or r1 - y0 < 14 * k: continue
            P = L[r0:r1, max(0, x - 1):x + 2].mean(1)                       # profilo lungo la normale, da fuori a dentro
            ins = np.median(P[(y0 - r0) + int(8 * k):], 0)
            d = (lid - ins) * w3; c2 = float(d @ d)
            if c2 < 14.0 ** 2: continue                                     # carta chiara come il coperchio: non vota
            t = ((P - ins) * w3) @ d / c2                                   # 0 = carta, 1 = coperchio
            j = None
            for q in range(len(t) - 1 - int(6 * k), 0, -1):                 # da dentro verso fuori: primo punto col 20% di coperchio
                if t[q] < 0.2 <= t[q - 1]: j = q; break
            if j is None or t[:j].max() < 0.7: continue                     # fuori deve arrivare davvero al coperchio
            # ...e SUBITO: 5 px piu' in la' ci dev'essere proprio il coperchio, col suo colore. Se li' c'e' un'altra
            # cosa chiara (un bordo di carta stretto, una striscia di carta scritta sopra la foto: CS_0365) questo
            # non e' il bordo della stampa e il punto non vota: quella carta non si taglia.
            jo = max(0, j - max(3, int(5 * k)))
            if float(np.hypot(*(P[jo, 1:] - lid[1:]))) > 5.0 or not (lid[0] - 115.0 <= P[jo, 0] <= lid[0] + 8.0): continue   # coperchio, anche in ombra: la sua tinta
            f = (0.2 - t[j]) / max(1e-6, t[j - 1] - t[j])
            yc = r0 + j - f                                                 # riga (anche frazionaria) dove comincia la carta
            if abs(yc - y0) <= 9 * k: vx.append(x); vy.append(yc)
        if len(vx) < max(25, 0.35 * len(xs)): continue
        vx = np.float64(vx); vy = np.float64(vy); xm = (x0 + x1) / 2.0; u = (vx - xm) / max(1.0, span)
        g = np.ones(len(vx), bool); pc = None
        for _ in range(6):
            if g.sum() < 20: break
            pc = np.polyfit(u[g], vy[g], 2); res = vy - np.polyval(pc, u)
            g2 = np.abs(res) <= 1.3 * k
            if (g2 == g).all(): break
            g = g2
        if pc is None or g.sum() < max(20, 0.65 * len(vx)): continue
        if abs(pc[0]) * 0.25 > 10 * k: continue                             # un arco oltre 0,4 mm non e' un lato dritto
        xx = np.arange(W, dtype=np.float64)
        yc = np.polyval(pc, (xx - xm) / max(1.0, span)) + 0.5 * k           # mezzo pixel dentro: niente filo di coperchio
        dlt = yb - yc
        # FORMA VERA: dove un voto sta fuori dalla curva E il contorno di prima gli da' ragione, li' la carta e' fatta
        # cosi' (taglio a mano, lato consumato): la curva si sposta di quel tanto, con un raccordo morbido. Dove il voto
        # sta sulla curva, o non c'e', vale la curva: le onde che il contorno di prima aveva da solo spariscono.
        res = vy - np.polyval(pc, u); xi = vx.astype(int)
        real = (np.abs(res) > CLEAN_REAL_MIN * k) & (np.abs(vy - yb[xi]) <= 1.5 * k)
        if real.any():
            rr_ = np.zeros(W, np.float32); h_ = max(2, int(3 * k))
            for x_ in xi[real]:
                rr_[max(0, x_ - h_):x_ + h_ + 1] = np.clip(dlt[max(0, x_ - h_):x_ + h_ + 1], -6 * k, 6 * k)
            yc = yc + cv2.GaussianBlur(rr_[None, :], (0, 0), CLEAN_REAL_SIG * k)[0].astype(np.float64)
            dlt = yb - yc
        med = float(np.median(dlt[xa:xb]))
        if not (-5 * k <= med <= 6 * k): continue                           # oltre 5 px non e' un filo: e' un bordo di carta, non si tocca
        # si rifa' solo un lato che ne ha bisogno: il contorno di prima sta fuori dalla carta di almeno un pixel (il filo
        # chiaro), oppure ondeggia attorno alla curva senza che i voti gli diano ragione. Un lato gia' giusto, o storto
        # perche' la carta e' fatta cosi' (taglio a mano: CS_0453, CS_0459), resta com'era.
        wave = float(np.percentile(np.abs(dlt[xa:xb] - med), 95))
        if not (med <= -1.0 * k or (wave >= 1.5 * k and float(real.mean()) <= 0.08)): continue
        if med > 0:
            # il contorno di prima stava PIU' DENTRO della curva: la curva si porta alla sua altezza. Il lato si liscia,
            # ma in media non si allarga verso il coperchio rispetto a prima.
            yc = yc + med; dlt = yb - yc
        hp = np.clip(np.arange(H, dtype=np.float32)[:, None] + 1.0 - yc[None, :].astype(np.float32), 0.0, 1.0)
        near = (np.abs(dlt) <= 3 * k) | ((xx >= xa) & (xx <= xb) & (np.abs(dlt) <= 8 * k))
        near &= (xx >= x0) & (xx <= x1)
        nb = cv2.medianBlur(near.astype(np.uint8)[None, :] * 255, 9)[0] > 0
        ylim = np.clip(np.maximum(yb, yc) + 12 * k, 0, H).astype(int)
        rows = np.arange(H)[:, None] < ylim[None, :]                        # solo la fascia del bordo: sotto non si tocca
        far_out = (dlt < -8 * k)                                              # il contorno di prima sporge molto oltre la curva: e' carta, resta
        fo = cv2.dilate(far_out.astype(np.uint8)[None, :], np.ones((1, int(21 * k) | 1), np.uint8))[0] > 0
        N = np.where(rows & nb[None, :] & ~fo[None, :], hp, np.where(rows & ~fo[None, :], np.minimum(N, hp), N))
        new = np.rot90(N, -rot).copy()
        done[name] = (round(float(np.median(dlt[xa:xb])), 1), round(float(g.mean()), 2), round(float(real.mean()), 2))
    if not done: return None
    info['lati_puliti'] = done
    return np.clip(new * 255.0 + 0.5, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ (3.74) IL TIPO DI ORIGINALE
# Un elenco chiuso. Ogni scontorno finisce con un tipo scritto in LAST_CUT['tipo'] (log, scheda, _tipi.json), e ogni tipo
# si puo' anche CHIEDERE (tipo=...): allora il motore non decide, fa quella ricetta. Cosi' una foto che il riconoscimento
# sbaglia si sistema scegliendo il tipo giusto, senza toccare le regole degli altri tipi.
#   dritta         taglio dritto, foto al vivo: lati rifatti dritti, in bolla (sui lati lunghi se e' fuori squadra)
#   dritta-bordo   taglio dritto con bordo di carta chiara
#   dentellata     bordo a dentelli: il contorno segue la carta dentello per dentello
#   forma          ovale, tonda, strappata, tagliata a mano storta: vale la sagoma
#   istantanea     polaroid, instax e simili: cornice chiara piatta, rettangolo sui quattro lati veri
#   rettangolo     (solo a richiesta) rettangolo pieno e dritto dentro la carta: niente trasparenza, niente lati inclinati
#   fondo          scansione su fondo scuro o colorato: scontorno di precisione sulla sagoma
#   ovale          (5.33, solo a richiesta) tonda o ovale: un'ellisse pulita sul bordo vero
#   stondata       (5.33, solo a richiesta) lati dritti e quattro angoli tondi uguali, col raggio misurato
#   semplice       fuori da 400-800 dpi: scontorno di base, senza rifinitura dei lati
TIPI = ('dritta', 'dritta-bordo', 'dentellata', 'forma', 'istantanea', 'rettangolo', 'fondo', 'semplice', 'ovale', 'stondata')
TIPI_FORZABILI = ('dritta', 'forma', 'istantanea', 'rettangolo', 'dentellata', 'cartoncino', 'pezzi', 'bordo', 'poligono', 'ovale', 'stondata')   # (4.78) + bordo bianco · (5.09) + poligono · (5.33) + ovale, stondata
LISCIO = None             # (4.48) lisciatura del contorno vero chiesta dal laboratorio (0..100, None = automatica)
FORCE = None              # tipo chiesto per lo scontorno in corso (None = decide il motore)


CARD_FRAME = True
DECKLE = True             # (4.48) bordo dentellato con bordo di carta: contorno vero coi denti
DECKLE_MIN_MM = 0.10      # scarto dal bordo lisciato (su ~3 mm) oltre il quale il bordo fa i denti (dentellate 0,13-0,18; lisce 0,02-0,06)
DRITTA_VERA = True        # (4.58) stampe dritte dal contorno vero della carta (False = solo il giro di sempre)
MORSO_MM2 = 4.0           # (5.34) foto scura rimasta fuori da un contorno a denti (mm2), oltre la quale quel contorno non vale
DECKLE_MIN_PASSO = 1.6    # passo dei denti (mm): dentellate 2,4-2,7; granello di un cartoncino o bordo consumato 0,6-0,85
CARD_RATIO = 0.7          # il taglio e' meno del 70% della stampa trovata dall'anteprima: forse c'e' un cartoncino


def _sm3(a):
    """media su 3 lungo le righe, con i capi ripetuti (np.convolve 'same' abbassa i capi di un terzo)"""
    p = np.pad(a, ((0, 0), (1, 1)), mode='edge')
    return (p[:, :-2] + p[:, 1:-1] + p[:, 2:]) / 3.0


def _card_edge(dcs, dls, Ls, offs, thr, run, rl, r15, lo6=0, Bs=None, cardb=None):
    """Il filo del cartoncino su un profilo (carta -> fuori), in unita' di offs; None se non si trova.
    Si cerca dal COPERCHIO verso dentro (non dalla carta verso fuori): vicino al bordo un cartoncino spesso ha lo
    smusso giallino, pieghe e righe (CS_0503), che dalla carta sembrano gia' "fuori".
    1) carta per 1 mm; 2) la riga scura dell'ombra del bordo (la piu' scura dopo la carta, almeno 8 punti di luce sotto
    la carta, e dopo di lei la carta non torna: non e' una piega dentro il cartoncino): il filo e' il suo lato interno,
    a meta' tra la carta e il fondo della riga; 3) senza ombra: il primo tratto di coperchio vero (0,5 mm), e indietro
    fin dove e' carta, a meta' strada tra carta e coperchio."""
    isc = dcs < thr
    isl = (dls < thr) & (dls < dcs)
    nn = len(offs)
    if nn <= run: return None
    cs_ = np.concatenate([[0], np.cumsum(isc.astype(np.int32))])
    runs = cs_[run:] - cs_[:-run]
    w_ = np.nonzero(runs[:nn - run] == run)[0]
    if not len(w_): return None
    j_in = int(w_[0])
    cL = float(np.median(Ls[j_in:j_in + run]))
    lo = max(j_in + run, lo6)
    jm = None
    if lo < nn - 1:
        cand = np.argsort(Ls[lo:])[:12] + lo
        for jj in cand:
            if cL - float(Ls[jj]) < 8.0: break
            after = isc[jj:jj + r15]
            if len(after) >= run:
                ca_ = np.concatenate([[0], np.cumsum(after.astype(np.int32))])
                if ((ca_[run:] - ca_[:-run]) == run).any(): continue
            jm = int(jj); break
    if jm is not None:
        th_ = 0.5 * (cL + float(Ls[jm]))
        out_ = None
        if Bs is not None:
            # contorno vero: anche il lato ESTERNO della riga scura e il suo colore (giallino/bruno = spessore della
            # carta, grigio = ombra sul coperchio); la scelta la fa _card_real su tutto il giro
            jo = jm
            while jo < nn - 1 and Ls[jo + 1] < th_: jo += 1
            if jo < nn - 1:
                y0_, y1_ = Ls[jo], Ls[jo + 1]
                fr = (th_ - y0_) / (y1_ - y0_) if y1_ != y0_ else 0.5
                out_ = (offs[jo] + (offs[jo + 1] - offs[jo]) * float(np.clip(fr, 0, 1)), float(np.median(Bs[max(0, jm - 2):jm + 3])))
        jc = jm
        while jc > j_in and Ls[jc - 1] < th_: jc -= 1
        if jc <= j_in: return None
        y0_, y1_ = Ls[jc - 1], Ls[jc]
        fr = (y0_ - th_) / (y0_ - y1_) if y0_ != y1_ else 0.5
        inn = offs[jc - 1] + (offs[jc] - offs[jc - 1]) * float(np.clip(fr, 0, 1))
        if Bs is not None: return (inn, out_[0] if out_ else inn, out_[1] if out_ else -1.0)
        return inn
    else:
        jl = None
        for j_ in range(j_in + run, nn - rl + 1):
            if isl[j_:j_ + rl].all(): jl = j_; break
        if jl is None: return None
        jc = jl
        while jc > j_in and not isc[jc - 1]: jc -= 1
        if jc <= j_in: return None
        if jl - jc > r15: return None                                     # troppa roba tra carta e coperchio
        y0_, y1_ = dcs[jc - 1], dcs[jc]
        fr = (thr - y0_) / (y1_ - y0_) if y1_ != y0_ else 0.5
    inn = offs[jc - 1] + (offs[jc] - offs[jc - 1]) * float(np.clip(fr, 0, 1))
    if Bs is not None: return (inn, inn, -1.0)
    return inn


def _card_real(lab, poly, cardc, lidc, wv, sep, mm, info, Q=None, dentelli=False):
    """Il contorno VERO del cartoncino, non il rettangolo: raggi ogni 2 px che partono 3 mm dentro il poligono
    trovato (angoli arrotondati, cosi' agli angoli i raggi si aprono a ventaglio) e cercano il filo con _card_edge.
    Segue lati storti, onde, angoli tondi, consumati o piegati. Ritorna i punti (grezza) o None."""
    H, W = lab.shape[:2]
    x0, y0, bw, bh = cv2.boundingRect(poly.astype(np.float32))
    pad = int(8 * mm)
    X0, Y0 = max(0, x0 - pad), max(0, y0 - pad); X1, Y1 = min(W, x0 + bw + pad), min(H, y0 + bh + pad)
    m = np.zeros((Y1 - Y0, X1 - X0), np.uint8)
    cv2.fillPoly(m, [np.round((poly - [X0, Y0]) * 16).astype(np.int32)], 255, shift=4)
    dt = cv2.distanceTransform((m > 0).astype(np.uint8), cv2.DIST_L2, 5)
    inner = (dt > 6 * mm).astype(np.uint8)
    dt2 = cv2.distanceTransform(1 - inner, cv2.DIST_L2, 5)
    st_ = (dt2 <= 3 * mm).astype(np.uint8)
    cs, _ = cv2.findContours(st_, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64) + [X0, Y0]
    # ricampionato ogni 2 px lungo il contorno
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(np.vstack([c, c[:1]]), axis=0).T))]
    L = d[-1]; sN = np.arange(0, L, 2.0)
    cx = np.interp(sN, d, np.r_[c[:, 0], c[0, 0]]); cy = np.interp(sN, d, np.r_[c[:, 1], c[0, 1]])
    S = np.stack([cx, cy], 1)
    # normali dal contorno lisciato
    k_ = 6
    T = np.roll(S, -k_, 0) - np.roll(S, k_, 0)
    T /= np.maximum(1e-6, np.linalg.norm(T, axis=1))[:, None]
    N = np.stack([T[:, 1], -T[:, 0]], 1)
    cen = S.mean(0)
    if np.mean(np.sum((S - cen) * N, 1)) < 0: N = -N
    offs = np.arange(0.0, 7.0 * mm, 0.5)
    P = S[:, None, :] + N[:, None, :] * offs[None, :, None]
    V = cv2.remap(lab, P[..., 0].astype(np.float32), P[..., 1].astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    dcs = _sm3(np.linalg.norm((V - cardc) * wv, axis=2)); dls = _sm3(np.linalg.norm((V - lidc) * wv, axis=2)); Ls = _sm3(V[..., 0])
    Bs = _sm3(V[..., 2])
    thr = 0.5 * sep
    run = max(3, int(round(1.0 * mm / 0.5))); rl = max(3, int(round(0.5 * mm / 0.5))); r15 = int(round(1.5 * mm / 0.5))
    # Il filo e' dove finisce la CARTA, riconosciuta dal colore caldo (b* giallo): la carta, anche il suo spessore
    # bruno e gli angoli sollevati, e' calda; l'ombra sul coperchio e il coperchio sono freddi/neutri (CS_0513: carta
    # crema, righina bruna del taglio, poi ombra grigio-azzurra, poi coperchio bianco). Andando verso fuori, il filo e'
    # il primo punto dove smette di essere carta e non lo torna per 0,15 mm. Se carta e coperchio
    # non si distinguono abbastanza per b*, la vecchia ricerca dalla riga d'ombra.
    cb_ = float(cardc[2]); lb_ = float(lidc[2])
    o = np.full(len(S), np.nan)
    if cb_ - lb_ >= 3.0 or (dentelli and (cb_ - lb_ >= 1.5 or float(cardc[1]) - float(lidc[1]) >= 1.5)):
        bmid = 0.5 * (cb_ + lb_)
        As = _sm3(V[..., 1])
        # carta: calda (b* quasi come la carta, o almeno a meta' e chiara come la carta) e non verdina; l'ombra sul
        # coperchio e' piu' scura, fredda e verdina (a* sotto carta e coperchio: CS_0513 a* 124 contro 126-128)
        amin = min(float(cardc[1]), float(lidc[1])) - 1.0
        # uscita dalla carta: 0,15 mm di freddo bastano (l'ombra stretta sotto il bordo, poi il coperchio vicino al
        # cartoncino torna appena tiepido per il riflesso della carta: CS_0513 lato basso)
        rc_n = max(4, int(round(0.15 * mm / 0.5)))
        # chiaro come la carta e almeno a meta' calda; oppure piu' scuro ma DECISAMENTE piu' giallo-bruno della carta
        # (lo spessore del cartoncino, l'angolo sollevato). L'ombra sul coperchio e' scura e non piu' calda della carta
        # (CS_0503 lato destro: b* 132-133 col riflesso della carta, ma scura: fuori).
        # (chiaro: basta non essere azzurrino come il coperchio, b* coperchio + 3: la fascetta bianca del bordo
        # sollevato, che il lato alto ha spesso, e' carta e prima faceva ondeggiare il filo, CS_0502/0513)
        # bruno/sporco: piu' scuro ma col colore della carta (b* almeno quello della carta meno 0,5): lo spessore del
        # cartoncino, un angolo sporco o consumato (CS_0351). L'ombra e' piu' fredda o verdina.
        brown = (As >= amin) & (Bs >= cb_ - 0.5)
        warm = (As >= amin) & (((Bs >= lb_ + 3.0) & (Ls >= float(cardc[0]) - 6.0)) | (Bs >= cb_ - 0.5))
        if dentelli and float(cardc[1]) - float(lidc[1]) >= 1.5:
            # carta sottile con bordo bianco (CS_0519): poco piu' calda del coperchio, ma piu' rossiccia (a*) e piu'
            # scura; il coperchio vicino al bordo e' chiaro e neutro
            warm |= (As >= float(lidc[1]) + 1.0) & (Ls <= float(lidc[0]) - 6.0) & (Ls >= float(cardc[0]) - 12.0)
        nn = len(offs)
        for q in range(len(S)):
            w_ = warm[q]
            cs_ = np.concatenate([[0], np.cumsum(w_.astype(np.int32))])
            rr = cs_[run:] - cs_[:-run]
            st = np.nonzero(rr[:nn - run] == run)[0]
            if not len(st): continue
            j0 = int(st[0]) + run
            # dopo la riga scura del bordo (lo spessore bruno) la carta e' finita: quello che torna chiaro e' coperchio,
            # anche se il riflesso della carta lo fa tiepido (CS_0513 lato destro). Da li' conta solo il bruno.
            dk = np.nonzero(Ls[q, j0:] < float(cardc[0]) - 10.0)[0]
            if len(dk):
                jd = j0 + int(dk[0])
                w_ = w_.copy(); w_[jd:] = brown[q, jd:]
            cold = ~w_
            cc_ = np.concatenate([[0], np.cumsum(cold.astype(np.int32))])
            rc = cc_[rc_n:] - cc_[:-rc_n]
            ex = np.nonzero(rc[j0:nn - rc_n] == rc_n)[0]
            if not len(ex): continue
            je = j0 + int(ex[0])
            y0_, y1_ = Bs[q, je - 1], Bs[q, je]
            fr = 0.5
            o[q] = offs[je - 1] + (offs[je] - offs[je - 1]) * float(np.clip(fr, 0, 1))
        info['contorno_modo'] = 'colore carta (b* %.1f / coperchio %.1f)' % (cb_, lb_)
    else:
        for q in range(len(S)):
            v = _card_edge(dcs[q], dls[q], Ls[q], offs, thr, run, rl, r15, 0, Bs[q], cb_)
            if v is not None: o[q] = v[0]
        info['contorno_modo'] = 'riga d\'ombra'
    ok = np.isfinite(o)
    info['contorno'] = {'raggi': int(len(S)), 'trovati': round(float(ok.mean()), 3)}
    if ok.mean() < 0.8: return None
    idx = np.arange(len(S))
    def fill(a, ok_):
        return np.interp(idx, idx[ok_], a[ok_], period=len(S))
    o = fill(o, ok)
    # punti isolati (mediana su 9, ciclica): via e riempiti dai vicini
    if Q is not None:
        dq = np.min(np.linalg.norm(S[:, None, :] - np.asarray(Q)[None, :, :], axis=2), axis=1)
        nearq = dq < 6.5 * mm                                            # S e' 3-4 mm dentro: 6,5 mm = ~3 mm sul filo
    else:
        nearq = np.zeros(len(S), bool)
    pad9 = np.r_[o[-4:], o, o[:4]]
    med = np.array([np.median(pad9[i:i + 9]) for i in range(len(o))])
    bad = np.abs(o - med) > 0.35 * mm
    # tacche finte verso dentro (una striscia di bordo sollevato piu' fredda, CS_0510/0513 lato alto): rispetto alla
    # mediana su 61 raggi (~5 mm) un punto che rientra di piu' di 0,25 mm e' tolto. Solo verso DENTRO: gli angoli vivi
    # fanno un picco verso fuori e restano.
    pad61 = np.r_[o[-30:], o, o[:30]]
    med61 = np.array([np.median(pad61[i:i + 61]) for i in range(len(o))])
    if not dentelli:
        bad |= (med61 - o) > 0.25 * mm
        # (4.47) e sui lati, lontano dagli angoli, anche i bozzi verso FUORI oltre 0,12 mm (3 px): il filo che
        # sconfina nel coperchio per qualche raggio (CS_0516, dentatura sul lato destro)
        bad |= (~nearq) & ((o - med61) > 0.12 * mm)
    # (4.48) quanto il bordo fa i denti: scarto dal bordo lisciato su ~3 mm, lontano dagli angoli (mm)
    gk3 = np.exp(-0.5 * (np.arange(-120, 121) / 40.0) ** 2); gk3 /= gk3.sum()
    o_ok = fill(o, ~bad)
    o_sl = np.convolve(np.r_[o_ok[-120:], o_ok, o_ok[:120]], gk3, 'same')[120:-120]
    rr_ = (o_ok - o_sl)[~nearq] if (~nearq).sum() > 50 else (o_ok - o_sl)
    info['contorno']['denti_mm'] = round(float(np.std(rr_)) / mm, 3)
    info['contorno']['tolti'] = int(bad.sum())
    o = fill(o, ~bad)
    # mediana su 21 raggi (42 px): via le smerlature e la dentatura di 2-4 px (il colore al filo che balla sulla soglia), restano gli
    # scalini veri e gli angoli
    nmed = 3 if dentelli else 21                                          # i denti si tengono
    sg_side = 1.5 if dentelli else 10.0
    if LISCIO is not None:
        # dal laboratorio: 0 = segue ogni dente e ogni granello, 100 = bordo molto morbido
        sg_side = 0.5 + (LISCIO / 100.0) ** 2 * 24.0
        nmed = max(1, int(round(sg_side * 2.0)) | 1)
    p21 = np.r_[o[-(nmed // 2):], o, o[:nmed // 2]]
    om = np.array([np.median(p21[i:i + nmed]) for i in range(len(o))])
    # vicino agli angoli solo mediana su 5: un angolo vivo o una punta sporca si tiene com'e' (CS_0351)
    p5 = np.r_[o[-2:], o, o[:2]]
    o5 = np.array([np.median(p5[i:i + 5]) for i in range(len(o))])
    o = np.where(nearq, o5, om)
    R = S + N * o[:, None]
    # lisciato sul contorno trovato, non sui raggi: agli angoli i raggi si aprono a ventaglio e lisciare lungo i raggi
    # arrotonderebbe un angolo vivo (CS_0502). Ricampionato ogni 1 px e media gaussiana di 10 px sui lati (bordo
    # liscio, CS_0516), di 2,5 px vicino agli angoli: un angolo vivo resta vivo.
    dR = np.r_[0, np.cumsum(np.hypot(*np.diff(np.vstack([R, R[:1]]), axis=0).T))]
    sr = np.arange(0, dR[-1], 1.0)
    Rx = np.interp(sr, dR, np.r_[R[:, 0], R[0, 0]]); Ry = np.interp(sr, dR, np.r_[R[:, 1], R[0, 1]])
    def gsm(x, sg):
        r_ = int(3 * sg); gk = np.exp(-0.5 * (np.arange(-r_, r_ + 1) / sg) ** 2); gk /= gk.sum()
        return np.convolve(np.r_[x[-r_:], x, x[:r_]], gk, 'same')[r_:-r_]
    Rx5, Ry5 = gsm(Rx, sg_side), gsm(Ry, sg_side); Rx1, Ry1 = gsm(Rx, 2.5), gsm(Ry, 2.5)
    if Q is not None:
        P_ = np.stack([Rx, Ry], 1)
        dq = np.min(np.linalg.norm(P_[:, None, :] - np.asarray(Q)[None, :, :], axis=2), axis=1)
        wc = np.clip((dq - 1.5 * mm) / (1.5 * mm), 0, 1)                # 1 = lontano dagli angoli
    else:
        wc = np.ones(len(Rx))
    Rx = Rx1 + wc * (Rx5 - Rx1); Ry = Ry1 + wc * (Ry5 - Ry1)
    return np.stack([Rx, Ry], 1)


def _pieces_cut(img, dpi, info):
    """(4.53) PEZZI STRAPPATI (CS_0544: un ritaglio di giornale strappato in 8 pezzi, messi sul vetro uno accanto
    all'altro): niente raddrizzare, niente stampa unica. Ogni pezzo si separa dal coperchio PIXEL PER PIXEL (la carta
    e' piu' gialla o rossiccia del coperchio bianco neutro; il nero della stampa e del retino e' pezzo; i buchi dentro un
    pezzo, come le lettere, si riempiono), e i pezzi restano DOVE SONO, con il loro bordo strappato vero (fibre
    comprese). L'ombra grigia neutra resta fuori. La foto e' il riquadro che li contiene tutti, con 2 mm di margine,
    trasparente fuori dai pezzi. Ritorna (out, al, 0, tr) o None."""
    mm = dpi / 25.4
    H, W = img.shape[:2]
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    b = max(8, int(1.5 * mm))
    ring = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3), lab[:, :b].reshape(-1, 3),
                           lab[:, -b:].reshape(-1, 3)]).astype(np.float32)
    lid = np.median(ring, 0); hi = np.percentile(ring, 97, axis=0)
    info['coperchio'] = [round(float(x), 1) for x in lid]
    if lid[0] < 200: info['esito'] = 'coperchio non chiaro: i pezzi non si separano dal fondo'; return None
    sm = cv2.GaussianBlur(lab, (0, 0), 2.0).astype(np.float32)
    warm = (sm[..., 2] >= max(lid[2] + 2.5, hi[2] + 1.0)) | (sm[..., 1] >= max(lid[1] + 2.0, hi[1] + 1.0))
    dark = lab[..., 0].astype(np.float32) < lid[0] - 60
    m = (warm | dark).astype(np.uint8) * 255
    def k_(d): d = max(3, int(round(d)) | 1); return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k_(3))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k_(0.5 * mm))
    n, lb, st, _ = cv2.connectedComponentsWithStats(255 - m, 8)          # buchi dentro i pezzi (lettere, retino)
    for i in range(1, n):
        x, y, w, h, _a = st[i]
        if x > 0 and y > 0 and x + w < W and y + h < H: m[lb == i] = 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k_(0.6 * mm))               # via le lingue d'ombra e i granelli
    n, lb, st, _ = cv2.connectedComponentsWithStats(m, 8)
    big = [i for i in range(1, n) if st[i, 4] >= (5 * mm) ** 2]
    if not big: info['esito'] = 'nessun pezzo di carta trovato'; return None
    keep = np.isin(lb, big).astype(np.uint8) * 255
    info['pezzi'] = len(big)
    ys, xs = np.nonzero(keep)
    mg = int(round(2 * mm))
    x0, y0 = max(0, int(xs.min()) - mg), max(0, int(ys.min()) - mg)
    x1, y1 = min(W, int(xs.max()) + 1 + mg), min(H, int(ys.max()) + 1 + mg)
    out = np.ascontiguousarray(img[y0:y1, x0:x1])
    # bordo morbido di un pixel e mezzo: niente scalini, il bordo resta quello vero
    al = cv2.GaussianBlur(keep[y0:y1, x0:x1].astype(np.float32), (0, 0), 1.2)
    al = np.clip((al - 127.5) * 2.0 + 127.5, 0, 255).astype(np.uint8)
    Hm = np.float64([[1, 0, x0], [0, 1, y0], [0, 0, 1]])
    info['esito'] = '%d pezzi tenuti dove sono, bordo strappato vero · %.1f x %.1f mm' % (len(big), (x1 - x0) / mm, (y1 - y0) / mm)
    return out, al, 0.0, (Hm, 0.0, 0.0)



def _shape_mask(img, dpi, info):
    """(5.09) la sagoma dell'oggetto PIXEL PER PIXEL dal colore, come i pezzi strappati: il coperchio e' bianco e neutro
    (misurato sul giro esterno della grezza), l'oggetto se ne distingue per luce e colore. Le macchioline del coperchio e
    l'ombra grigia lungo i bordi restano fuori. -> maschera 0/255 o None"""
    mm = dpi / 25.4
    H, W = img.shape[:2]
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    b = max(8, int(1.5 * mm))
    ring = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3), lab[:, :b].reshape(-1, 3),
                           lab[:, -b:].reshape(-1, 3)]).astype(np.float32)
    lid = np.median(ring, 0); hi = np.percentile(ring, 97, axis=0); lo = np.percentile(ring, 3, axis=0)
    info['coperchio'] = [round(float(x), 1) for x in lid]
    if lid[0] < 200: info['esito'] = 'lid not light: the object does not separate from it'; return None
    sm = cv2.GaussianBlur(lab, (0, 0), 1.5).astype(np.float32)
    # distanza dal coperchio: la luce conta una volta, il colore due (la carta e' piu' calda, il coperchio neutro).
    # CS_0728: coperchio <= 4, macchioline del coperchio <= 11, busta >= 26. Il taglio sta a meta' strada tra il
    # coperchio e l'oggetto: li' e' il bordo vero, e le macchioline e l'ombra grigia restano fuori.
    d = np.sqrt((sm[..., 0] - lid[0]) ** 2 + (2 * (sm[..., 1] - lid[1])) ** 2 + (2 * (sm[..., 2] - lid[2])) ** 2)
    dr = np.sqrt((ring[:, 0] - lid[0]) ** 2 + (2 * (ring[:, 1] - lid[1])) ** 2 + (2 * (ring[:, 2] - lid[2])) ** 2)
    rumore = float(np.percentile(dr, 99))
    ogg = d[::4, ::4]; ogg = ogg[ogg > max(8.0, 2.5 * rumore)]
    if ogg.size < 1000: info['esito'] = 'no object found on the lid'; return None
    soglia = float(np.clip(0.5 * np.median(ogg), max(8.0, 2.5 * rumore), 30.0))
    info['soglia'] = round(soglia, 1); info['rumore_coperchio'] = round(rumore, 1)
    m = (d > soglia).astype(np.uint8) * 255
    def k_(d): d = max(3, int(round(d)) | 1); return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k_(3))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k_(1.0 * mm))
    n, lb, st, _ = cv2.connectedComponentsWithStats(255 - m, 8)          # i buchi dentro l'oggetto si riempiono
    for i in range(1, n):
        x, y, w, h, _a = st[i]
        if x > 0 and y > 0 and x + w < W and y + h < H: m[lb == i] = 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k_(0.6 * mm))               # via granelli e fili sottili sul coperchio
    n, lb, st, _ = cv2.connectedComponentsWithStats(m, 8)
    if n < 2: info['esito'] = 'no object found on the lid'; return None
    i = 1 + int(np.argmax(st[1:, 4]))
    if st[i, 4] < (10 * mm) ** 2: info['esito'] = 'no object found on the lid'; return None
    return (lb == i).astype(np.uint8) * 255


def _shape_cut(img, dpi, info, forma='poligono'):
    """(5.09) FORME GEOMETRICHE STRANE (buste con la patta a punta, biglietti, cartoncini tagliati, francobolli): il contorno
    vero dell'oggetto, trovato dal colore, fatto di tratti dritti con gli ANGOLI VIVI. I vertici stanno sul contorno vero e
    tra due vertici il bordo vero non si allontana piu' di 0,3 mm dal tratto dritto: segue anche uno strappo o una
    linguetta, ma una punta resta una punta (il motore di sempre la arrotondava o la perdeva nel bianco del coperchio).
    forma='rettangolo': il rettangolo dritto attorno al contorno (ripiego per STRAIGHT / INSTANT / CARD MOUNT);
    forma='bordo': il contorno fitto (0,12 mm), per i denti di una dentellata. -> (out, al, ang, tr) o None"""
    mm = dpi / 25.4
    m = _shape_mask(img, dpi, info)
    if m is None: return None
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea)
    if forma == 'rettangolo':
        pts = cv2.boxPoints(cv2.minAreaRect(c)).astype(np.float64)
    else:
        pts = cv2.approxPolyDP(c, (0.12 if forma == 'bordo' else 0.3) * mm, True).reshape(-1, 2).astype(np.float64)
    if len(pts) < 3: info['esito'] = 'outline too small'; return None
    info['vertici'] = int(len(pts))
    res = _contour_output(img, pts, dpi, info)
    info['esito'] = {'rettangolo': 'straight rectangle around the outline of the object',
                     'bordo': 'outline of the object followed closely'}.get(forma, 'outline of the object, straight sides and sharp corners') + ' · ' + info.get('esito', '')
    return res


# ------------------------------------------------------------------ (5.33) OVALE E STONDATA, solo a richiesta
# Due forme pulite sul bordo vero della carta: l'ellisse (stampe tonde Kodak No.1, ritratti ovali, etichette) e i lati
# dritti con quattro angoli tondi uguali (stampe anni '70, carte da gioco, cartoline). Il bordo si misura con raggi da
# fuori verso dentro, al decimo di pixel; la forma e' quella che i raggi confermano quasi tutti: se no, niente forma.
FORMA_DPI = 600.0         # si misura al massimo a questi dpi (il taglio si fa sulla scansione piena)
FORMA_TOL = 0.3           # mm: un raggio conferma la forma se il bordo e' entro questa distanza (e 8 su 10 entro 0,2: niente dentellate)


def _non_coperchio(V, lid):
    """quanto un colore (BGR) NON e' coperchio: lontananza dal coperchio com'e' o in ombra (fino al 20% piu' scuro, neutro)"""
    s = np.clip(V @ lid / max(1.0, float(lid @ lid)), 0.80, 1.03)
    return np.sqrt(((V - s[..., None] * lid) ** 2).sum(-1))


def _filo_raggi(I, lid, soglia, P, N, mm, win, media, chiuso, filo=2.5):
    """il bordo della carta lungo i raggi P + t N, da fuori (+win mm) verso dentro -> (scarto px, + = fuori; visto).
    La carta comincia dove il colore non e' piu' coperchio ne' ombra; il filo sta a meta' del salto. Carta bianca come il
    coperchio: resta il filo d'ombra, e la carta comincia dal suo lato interno (scuro almeno filo). Ogni raggio
    e' la media dei vicini (media = quanti)."""
    st = 0.5; w = win * mm; dentro = max(4.0, 1.0 * mm)
    ts = np.arange(w, -w - dentro, -st)
    X = (P[:, None, 0] + N[:, None, 0] * ts).astype(np.float32); Y = (P[:, None, 1] + N[:, None, 1] * ts).astype(np.float32)
    V = cv2.remap(I, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    k = max(1, int(round(media))) | 1; h = min(k // 2, len(P) - 1)
    if h:                                                                 # media lungo il bordo (chiuso: si gira; lato: capi ripetuti)
        A = np.cumsum(np.concatenate([np.zeros_like(V[:1]), np.pad(V, ((h, h), (0, 0), (0, 0)), mode='wrap' if chiuso else 'edge')]), 0, dtype=np.float64)
        V = (A[2 * h + 1:] - A[:-2 * h - 1]) / (2 * h + 1)
    V = V.astype(np.float64); q = _non_coperchio(V, lid); L = V.mean(-1)
    nw = int(round(2 * w / st)) + 1; tieni = max(2, int(round(0.25 * mm / st))); pl = max(2, int(round(0.5 * mm / st)))
    off = np.full(len(P), np.nan); fz = max(2, int(round(max(3.0, 0.12 * mm) / st)))
    def primo(sg):                                                        # il primo tratto (0,25 mm) tutto oltre la soglia, raggio per raggio (-1 = nessuno)
        c = np.cumsum(np.pad((q > sg).astype(np.int32), ((0, 0), (1, 0))), 1); p = (c[:, tieni:] - c[:, :-tieni])[:, :nw] == tieni
        return np.where(p.any(1), p.argmax(1), -1)
    # l'ombra accanto a una carta crema prende il suo colore: la carta comincia a meta' strada verso il colore di quella carta
    c0 = primo(soglia); dopo = np.minimum(np.maximum(c0, 0)[:, None] + pl + np.arange(pl), len(ts) - 1)
    c1 = primo(np.clip(0.5 * np.median(np.take_along_axis(q, dopo, 1), 1), soglia, 25.0)[:, None]); c0 = np.where((c0 > 0) & (c1 > 0), c1, c0)
    chiaro = lid.mean() > 180
    for i in range(len(P)):
        col = int(c0[i])
        if col == 0: continue                                             # gia' carta (o altro) a capo raggio: il bordo non si vede
        # carta bianca: il fondo del filo d'ombra, se dopo la luce risale (e se il colore, un disegno, comincia piu' dentro)
        fine = nw - 1 if col < 0 else col - pl; bianca = False
        if fine > 2 and chiaro:
            j = 1 + int(np.argmin(L[i, 1:fine])); dopo = L[i, j:min(j + fz + pl, fine + 1)]
            bianca = min(np.median(L[i, max(0, j - pl - fz):max(1, j - fz)]), dopo.max()) - L[i, j] >= filo
        if bianca: a, m, z = j, min(j + fz + pl, len(ts) - 1), L[i]; fuori, carta = z[j], dopo.max()
        elif col > 0: a, m, z = max(0, col - fz), min(col + fz, len(ts) - 1), q[i]; fuori, carta = z[a], np.median(z[m:m + pl])      # sul colore: l'ombra non sposta il filo
        else: continue
        if carta - fuori < filo: continue
        f = (z[a:m + pl] - fuori) / (carta - fuori); g = np.where(f >= 0.5)[0]
        if len(g) and g[0] > 0: off[i] = ts[a + g[0] - 1] - st * (0.5 - f[g[0] - 1]) / (f[g[0]] - f[g[0] - 1])
    return np.nan_to_num(off), np.isfinite(off)


def _conica(P):
    """l'ellisse che passa meglio tra i punti (distanza vera, i punti fuori posto non contano) -> (cx, cy, a, b, theta) o None"""
    o = P.mean(0); s = max(1e-6, float(P.std())); x, y = ((P - o) / s).T
    D = np.stack([x * x, x * y, y * y, x, y, np.ones_like(x)], 1); w = np.ones(len(x))
    for _ in range(12):
        v = np.linalg.eigh((D * (w * w)[:, None]).T @ D)[1][:, 0]
        g = np.hypot(2 * v[0] * x + v[1] * y + v[3], v[1] * x + 2 * v[2] * y + v[4]) + 1e-9
        d = np.abs(D @ v) / g; w = np.sqrt(np.clip(1 - (d / (4.5 * 1.4826 * float(np.median(d)) + 1e-9)) ** 2, 0, 1)) / g
    A = np.array([[v[0], v[1] / 2], [v[1] / 2, v[2]]])
    if np.linalg.det(A) <= 1e-9: return None
    c = -0.5 * np.linalg.solve(A, v[3:5]); e, R = np.linalg.eigh(A / (c @ A @ c - v[5]))
    if e[0] <= 0: return None
    return (float(c[0] * s + o[0]), float(c[1] * s + o[1]), float(s / math.sqrt(e[0])), float(s / math.sqrt(e[1])), math.atan2(R[1, 0], R[0, 0]))


def _dist_ellisse(X, Y, E):
    """distanza dal bordo dell'ellisse (+ dentro), giusta vicino al bordo"""
    cx, cy, a, b, t = E; c, s = math.cos(t), math.sin(t); X = X - cx; Y = Y - cy
    x = (X * c + Y * s) / a; y = (Y * c - X * s) / b; k = np.hypot(x, y)
    return k * (1 - k) / np.maximum(np.hypot(x / a, y / b), 1e-9)


def _dist_quadro(X, Y, L, r):
    """distanza dal bordo del quadrilatero L = [(normale, scarto)] con gli angoli tondi di raggio r (+ dentro)"""
    D = [o - (X * n[0] + Y * n[1]) for n, o in L]; sd = np.minimum(np.minimum(D[0], D[1]), np.minimum(D[2], D[3]))
    if r > 0:
        for i in range(4):
            c = _line_inter((L[i - 1][0], L[i - 1][1] - r), (L[i][0], L[i][1] - r))
            sd = np.where((D[i - 1] < r) & (D[i] < r), np.minimum(sd, r - np.hypot(X - c[0], Y - c[1])), sd)
    return sd


def _buco(no, passo):
    """il tratto piu' lungo di raggi che non confermano (giro chiuso), nella misura di passo"""
    if no.all(): return len(no) * passo
    z = np.where(~no)[0]; return float(np.max(np.diff(np.r_[z, z[0] + len(no)])) - 1) * passo


def _carta_oltre(S, lid, soglia, sd, ms):
    """c'e' un altro bordo di carta FUORI dalla forma? Andando verso fuori il coperchio schiarisce sempre; se la luce scende
    di colpo (carta bianca, poi il suo filo d'ombra) la forma trovata e' un disegno dentro la carta"""
    H, W = sd.shape; Y, X = np.mgrid[0:H, 0:W]; g = S.mean(-1); q = _non_coperchio(S, lid) > soglia; visti = 0
    cy, cx = (np.array(np.nonzero(sd > 0)).mean(1)); st = np.floor((np.arctan2(Y - cy, X - cx) / math.pi + 1) * 4).astype(int) % 8
    p = max(1.0, 0.2 * ms); fascia = np.floor((-sd - 0.5 * ms) / p).astype(int); nb = int(8 * ms / p); k = max(1, int(round(0.4 * ms / p)))
    for s in range(8):
        z = (st == s) & (fascia >= 0) & (fascia < nb); f, l, c = fascia[z], g[z], q[z]
        L = [(np.median(l[f == i]), c[f == i].mean()) if (f == i).sum() >= 25 else (np.nan, 1.0) for i in range(nb)]
        L, c = np.array(L).T; m = int(1.0 * ms / p) + 1
        visti += any(L[i] - L[i + k] > 1.5 and c[i:i + m].max() < 0.3 for i in range(nb - k))      # colorato poco oltre: un'altra foto, non conta
    return visti >= 2


def _prova_ovale(I, lid, soglia, E, mm):
    """da un'ellisse di partenza a quella vera -> (E, quota di raggi che confermano) o il motivo del no"""
    for win in (5.0, 1.2, 0.8):
        a, b, t = E[2:]
        if b < 4 * mm or a > 4 * b: return 'no oval shape'
        win = min(win, 0.4 * b / mm)
        n = int(2 * math.pi * math.sqrt((a * a + b * b) / 2) / max(1.0, 0.15 * mm)); f = np.linspace(0, 2 * math.pi, 4 * n + 1)
        l = np.r_[0, np.cumsum(np.hypot(np.diff(a * np.cos(f)), np.diff(b * np.sin(f))))]; f = np.interp(np.arange(n) * l[-1] / n, l, f)
        R = np.array([[math.cos(t), math.sin(t)], [-math.sin(t), math.cos(t)]])
        P = np.stack([a * np.cos(f), b * np.sin(f)], 1) @ R + E[:2]; N = np.stack([b * np.cos(f), a * np.sin(f)], 1)
        N = (N / np.hypot(*N.T)[:, None]) @ R
        o, v = _filo_raggi(I, lid, soglia, P, N, mm, win, 0.9 * mm / (l[-1] / n), True)
        if v.mean() < 0.4: return 'edge not visible'
        Q = P + N * o[:, None]; E = _conica(Q[v])
        if E is None: return 'no oval shape'
    z = np.abs(_dist_ellisse(Q[:, 0], Q[:, 1], E)); ok = v & (z < FORMA_TOL * mm)
    if ok.mean() < 0.75 or (z[v] < 0.2 * mm).mean() < 0.8 or _buco(~ok, 1.0 / n) > 0.15: return 'the edge is not an oval'
    return E, float(ok.mean())


def _prova_stondata(I, lid, soglia, Q, mm):
    """da un rettangolo di partenza ai quattro lati veri e al raggio degli angoli -> (lati, raggio, quota) o il motivo del no"""
    cen = Q.mean(0); r = None; L = []
    for i in range(4):                                                    # in ordine: gli angoli sono tra un lato e il prossimo
        d = Q[(i + 1) % 4] - Q[i]; n = np.array([d[1], -d[0]]) / max(1e-6, float(np.hypot(*d)))
        if n @ (Q[i] - cen) < 0: n = -n
        L.append((n, float(n @ Q[i])))
    for win in (5.0, 1.2, 0.8):
        C = [_line_inter(L[i - 1], L[i]) for i in range(4)]; lun = [float(np.hypot(*(C[(i + 1) % 4] - C[i]))) for i in range(4)]
        if min(lun) < 10 * mm: return 'too small'
        N_, quote = [], []; win = min(win, 0.2 * min(lun) / mm)
        for i in range(4):
            e = 0.22 * lun[i] if r is None else min(0.4 * lun[i], r + 1.0 * mm); t = (C[(i + 1) % 4] - C[i]) / lun[i]
            s = np.linspace(e, lun[i] - e, max(12, int((lun[i] - 2 * e) / max(1.0, 0.15 * mm)))); n, o = L[i]
            P = C[i] + s[:, None] * t; d, v = _filo_raggi(I, lid, soglia, P, np.tile(n, (len(s), 1)), mm, win, 0.9 * mm / (s[1] - s[0]), False)
            if v.mean() < 0.6:                                             # carta bianca e ombra debole: si media su 8 mm di lato
                d, v = _filo_raggi(I, lid, soglia, P, np.tile(n, (len(s), 1)), mm, win, 8 * mm / (s[1] - s[0]), False, 1.2)
            if v.mean() < 0.4: return 'edge not visible'
            w = v.astype(np.float64); g = s - s.mean()
            for _ in range(10):                                           # retta sui raggi, quelli fuori posto non contano
                p = np.polyfit(g, d, 1, w=np.sqrt(w) + 1e-9); z = d - np.polyval(p, g)
                w = v * np.clip(1 - (z / (4.5 * 1.4826 * float(np.median(np.abs(z[v]))) + 0.05)) ** 2, 0, 1)
            ok = v & (np.abs(z) < FORMA_TOL * mm); quote.append(float(ok.mean()) if _buco(~ok, 1.0 / len(ok)) < 0.2 and (np.abs(z[v]) < 0.2 * mm).mean() > 0.8 else 0.0)
            n2 = n - t * p[0]; n2 /= np.hypot(*n2); N_.append((n2, float(n2 @ (P.mean(0) + n * p[1]))))
        L = N_; C = [_line_inter(L[i - 1], L[i]) for i in range(4)]
        R = []
        for i in range(4):
            n1, n2 = L[i - 1][0], L[i][0]; u = -(n1 + n2) / np.hypot(*(n1 + n2)); tv = np.array([u[1], -u[0]])
            rm = min(15 * mm, 0.4 * min(lun))
            if r is None:                                                 # prima lungo la diagonale, dal vertice verso dentro
                k = 0.2071 * rm; P = C[i] + u * k + np.linspace(-0.3, 0.3, 7)[:, None] * mm * tv
                d, v = _filo_raggi(I, lid, soglia, P, np.tile(-u, (7, 1)), mm, k / mm + 0.6, 5, False)
                if v.sum() >= 4: R.append(max(0.0, (k - float(np.median(d[v]))) / 0.4142))
            else:                                                          # poi tutto l'arco, a ventaglio dal suo centro: vale il raggio che ci passa meglio
                f = max(r, 0.6 * mm); a = np.radians(np.linspace(8, 82, max(15, int(1.3 * f / max(1.0, 0.1 * mm))))); N = n1 * np.cos(a)[:, None] + n2 * np.sin(a)[:, None]
                c = _line_inter((n1, L[i - 1][1] - f), (n2, L[i][1] - f)); d, v = _filo_raggi(I, lid, soglia, c + N * f, N, mm, min(win, 0.5 * f / mm + 0.3), 3, False)
                p = (c + N * (f + d[:, None]))[v]
                if v.mean() >= 0.5:
                    prove = np.arange(0.0, 1.6 * f + 0.5 * mm, 0.02 * mm)
                    R.append(float(prove[np.argmin([np.abs(_dist_quadro(p[:, 0], p[:, 1], L, x)).sum() for x in prove])]))
        if len(R) < 3: return 'corners not visible'
        r = float(np.median(R))
        if r > 0.4 * min(lun): return 'corners too round'
    if max(abs(float(L[i - 1][0] @ L[i][0])) for i in range(4)) > math.sin(math.radians(2.0)): return 'sides not square'
    if min(quote) < 0.7: return 'sides not straight'
    if max(abs(x - r) for x in R) * 0.4142 > max(0.2 * mm, 0.06 * r): return 'corners not equal'
    return L, r, float(np.mean(quote))


def _forma_cut(img, dpi, prior, info, forma):
    """(5.33) forma = 'ovale' | 'stondata' -> (out, al, ang, tr) o None (info['esito'] dice perche'). Si parte da due posti,
    la sagoma vista dal colore e il riquadro dell'anteprima (carta bianca sul coperchio bianco), e vale la forma piu' larga
    tra quelle confermate: mai un disegno dentro la carta al posto del suo bordo."""
    H, W = img.shape[:2]; k = min(1.0, FORMA_DPI / dpi); B = to_bgr(img)
    I = cv2.resize(B, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else B
    fx, fy = I.shape[1] / W, I.shape[0] / H; mm = dpi * k / 25.4; b = max(3, int(1.0 * mm))
    I = cv2.GaussianBlur(I, (0, 0), 0.7).astype(np.float32)
    giro = np.concatenate([z.reshape(-1, 3) for z in (I[:b], I[-b:], I[:, :b], I[:, -b:])])[::3].astype(np.float64)
    lid = np.median(giro, 0); q = _non_coperchio(giro, lid)
    soglia = float(np.clip(np.median(q) + 6 * 1.4826 * np.median(np.abs(q - np.median(q))), 9.0, 30.0))
    info['coperchio'] = [round(float(x), 1) for x in lid]; info['soglia'] = round(soglia, 1)
    s = min(1.0, 120.0 / (dpi * k)); S = cv2.resize(I, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else I
    sx, sy = S.shape[1] / I.shape[1], S.shape[0] / I.shape[0]; ms = mm * s
    m = (_non_coperchio(S.astype(np.float64), lid) > soglia).astype(np.uint8)
    d_ = max(3, int(round(1.0 * ms)) | 1); m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((d_, d_), np.uint8))
    m = _largest_filled(cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE); via = []
    if cs and m.sum() > (6 * ms) ** 2:
        c = (cv2.convexHull(cs[0]) if forma == 'stondata' else cs[0]).reshape(-1, 2).astype(np.float64); c = (c + 0.5) / [sx, sy] - 0.5
        via.append(cv2.boxPoints(cv2.minAreaRect(c.astype(np.float32))).astype(np.float64) if forma == 'stondata' else _conica(c))
    if prior is not None:
        p4 = (cv2.boxPoints(tuple(prior)).astype(np.float64) + 0.5) * [fx, fy] - 0.5; e1, e2 = p4[1] - p4[0], p4[2] - p4[1]
        if np.hypot(*e1) < np.hypot(*e2): e1, e2 = e2, e1
        via.append(p4 if forma == 'stondata' else (*p4.mean(0), np.hypot(*e1) / 2, np.hypot(*e2) / 2, math.atan2(e1[1], e1[0])))
    Y, X = np.mgrid[0:m.shape[0], 0:m.shape[1]].astype(np.float64); X = (X + 0.5) / sx - 0.5; Y = (Y + 0.5) / sy - 0.5
    best = None; perche = 'no object found on the lid'
    for v in via:
        if v is None: continue
        r = _prova_ovale(I, lid, soglia, v, mm) if forma == 'ovale' else _prova_stondata(I, lid, soglia, v, mm)
        if isinstance(r, str): perche = r; continue
        sd = _dist_ellisse(X, Y, r[0]) if forma == 'ovale' else _dist_quadro(X, Y, r[0], r[1])
        area = float((sd > 0).sum()); fuori = float((m[sd < -0.8 * mm] > 0).sum()) / max(1.0, area)
        if fuori > 0.01 or _carta_oltre(S, lid, soglia, sd / (mm / ms), ms): perche = 'paper outside the shape'; continue
        if best is None or area > best[0]: best = (area, r)
    if best is None: info['esito'] = perche; return None
    r = best[1]; info['confermato'] = round(r[-1], 3); f = (fx + fy) / 2; ds = dpi / 25.4; rit = max(0.5, 0.02 * ds)   # un filo dentro, come gli altri tagli
    pieno = lambda p: (np.asarray(p, np.float64) + 0.5) / [fx, fy] - 0.5
    if forma == 'ovale':
        a, b, t = r[0][2] / f, r[0][3] / f, r[0][4]; c = pieno(r[0][:2])
        if a - b < min(0.015 * b, 0.3 * ds): a = b = (a + b) / 2; t = 0.0       # tonda (il raggio cambia al massimo di 0,15 mm)
        g = (t + math.pi / 4) % (math.pi / 2) - math.pi / 4 if a > 1.06 * b else 0.0   # in bolla solo se e' allungata davvero
        w_, h_ = (2 * math.hypot(a * math.cos(t - g), b * math.sin(t - g)), 2 * math.hypot(a * math.sin(t - g), b * math.cos(t - g)))
        info.update(assi_mm=[round(2 * a / ds, 2), round(2 * b / ds, 2)], tonda=a == b)
    else:
        L = []
        for n, o in r[0]: q = pieno(n * o); L.append((n, float(n @ q)))
        C = np.array([_line_inter(L[i - 1], L[i]) for i in range(4)]); D = np.roll(C, -1, 0) - C; lu = np.hypot(*D.T)
        a4 = np.array([(math.atan2(-n[0], n[1]) + math.pi / 4) % (math.pi / 2) - math.pi / 4 for n, _ in L])
        a4 = a4[0] + (a4 - a4[0] + math.pi / 4) % (math.pi / 2) - math.pi / 4; g = float((a4 * lu).sum() / lu.sum())
        g = (g + math.pi / 4) % (math.pi / 2) - math.pi / 4
        rg = r[1] / f; u, v = np.array([math.cos(g), math.sin(g)]), np.array([-math.sin(g), math.cos(g)])
        c = u * (np.ptp(C @ u) / 2 + (C @ u).min()) + v * (np.ptp(C @ v) / 2 + (C @ v).min()); w_, h_ = float(np.ptp(C @ u)), float(np.ptp(C @ v))
        info.update(lati_mm=[round(w_ / ds, 2), round(h_ / ds, 2)], raggio_mm=round(rg / ds, 2))
    W2, H2 = int(math.ceil(w_)) + 5, int(math.ceil(h_)) + 5; cg, sg = math.cos(g), math.sin(g)
    M = np.array([[cg, -sg, c[0] - cg * (W2 - 1) / 2 + sg * (H2 - 1) / 2], [sg, cg, c[1] - sg * (W2 - 1) / 2 - cg * (H2 - 1) / 2], [0, 0, 1]], np.float64)
    if g == 0: M[:2, 2] = np.round(M[:2, 2])                               # non si gira: i pixel restano quelli della scansione
    q = np.linalg.inv(M); al = np.zeros((H2, W2), np.uint8)
    if forma == 'ovale': c = q[:2, :2] @ c + q[:2, 2]; F = (c[0], c[1], a - rit, b - rit, t - g); sdf = lambda X, Y: _dist_ellisse(X, Y, F)
    else:
        L = [(q[:2, :2] @ n, o + float((q[:2, :2] @ n) @ q[:2, 2]) - rit) for n, o in L]; sdf = lambda X, Y: _dist_quadro(X, Y, L, max(0.0, rg - rit))
    out = cv2.warpPerspective(img, M, (W2, H2), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    for y in range(0, H2, 256):                                           # a strisce: anche a 1200 dpi poca memoria
        Y, X = np.mgrid[y:min(H2, y + 256), 0:W2].astype(np.float64)
        z = np.clip(0.5 + sdf(X, Y), 0, 1); U, V_ = M[0, 0] * X + M[0, 1] * Y + M[0, 2], M[1, 0] * X + M[1, 1] * Y + M[1, 2]
        z[(U < -0.5) | (V_ < -0.5) | (U > W - 0.5) | (V_ > H - 0.5)] = 0      # fuori dalla scansione non c'e' foto
        al[y:y + 256] = np.round(z * 255)
    info['esito'] = '%s · %.1f x %.1f mm' % (forma, w_ / ds, h_ / ds)
    return out, al, -math.degrees(g), (M, 0.0, 0.0)


WB_REFEREE = True


def _wb_referee(img, dpi, prior, r):
    """(4.88) -> (taglio del bordo bianco, info) se il taglio r ha perso la carta intorno, altrimenti None"""
    mm = dpi / 25.4
    od = _dims(r[1]); pd = tuple(sorted((float(prior[1][0]), float(prior[1][1]))))
    if min(pd) < 20 * mm: return None
    short = [pd[i] - od[i] for i in range(2)]
    LAST_CUT['arbitro_bordo'] = 'carta %.1fx%.1f mm, taglio %.1fx%.1f mm' % (pd[0] / mm, pd[1] / mm, od[0] / mm, od[1] / mm)
    if max(short) < 3.0 * mm: return None                       # il taglio ha gia' la misura della carta
    wi = {}; kp = {}
    wb = _white_border_cut(img, dpi, prior, wi, kp)
    if wb is None:
        LAST_CUT['arbitro_bordo'] += ' · bordo bianco non trovato (%s): resta' % wi.get('esito', '')
        if min(short) < 3.0 * mm: return None                   # (5.32) una cornice gira tutto intorno: manca su tutti e due i versi
        pi = {}
        pf = _pale_frame_cut(img, dpi, prior, pi)                # (5.32) cornice bianca come il coperchio
        LAST_CUT['arbitro_bordo'] += ' · cornice chiara: ' + pi.get('esito', '')
        return None if pf is None else (pf, pi)
    md = _dims(wb[1])
    grows = any(md[i] > od[i] + 1.5 * mm for i in range(2)) and all(md[i] >= od[i] - 0.5 * mm for i in range(2))
    fits = all(md[i] <= pd[i] * 1.03 + 1.0 * mm for i in range(2))
    if not (grows and fits):
        LAST_CUT['arbitro_bordo'] += ' · bordo bianco %.1fx%.1f mm non torna: resta' % (md[0] / mm, md[1] / mm)
        return None
    # (5.03) CS_0688/CS_0386 (retri scuri, cartoncino spesso): attorno alla carta il coperchio fa una PENOMBRA, una
    # rampa grigia neutra che scurisce verso la carta e finisce sul suo bordo vero (il salto netto). La sagoma del
    # bordo bianco la prende per carta ('dark') e anche l'anteprima: il 'bordo bianco' era solo coperchio. Si misura
    # la fascia di penombra lato per lato (solo dove la prova e' positiva: rampa monotona, neutra, nessun bordo netto
    # al suo limite esterno) e si rifa' il conto di 'grows' senza: se la crescita era tutta coperchio, resta il taglio.
    try:
        red = _wb_lid_band(img, dpi, kp.get('pm'))
    except Exception:
        red = None
    if red is not None:
        mc = [md[i] - red[i] for i in range(2)]
        if not any(mc[i] > od[i] + 1.5 * mm for i in range(2)):
            LAST_CUT['arbitro_bordo'] += (' · (5.03) bordo bianco %.1fx%.1f mm, ma %.1f/%.1f mm sono penombra del coperchio: resta'
                                          % (md[0] / mm, md[1] / mm, red[0] / mm, red[1] / mm))
            return None
    LAST_CUT['arbitro_bordo'] += ' · il taglio era dentro la carta: vale il bordo bianco %.1fx%.1f mm' % (md[0] / mm, md[1] / mm)
    return wb, wi


def _pale_frame_cut(img, dpi, prior, info):
    """(5.32) CORNICE BIANCA COME IL COPERCHIO (polaroid su uno scanner senza ombra): i colori non la separano, il bordo
    della carta si'. Ogni lato della carta vista nell'anteprima si ricerca a piena risoluzione entro 2 mm, sommando la luce
    lungo il lato: la riga vera c'e' in quasi tutti i pezzi del lato, il rumore no. Servono almeno tre lati veri (il quarto
    lo da' l'anteprima, che conosce le misure della carta). -> (out, al, ang, tr) o None"""
    mm = dpi / 25.4; H, W = img.shape[:2]
    G = cv2.GaussianBlur(img.astype(np.float32).mean(2), (0, 0), max(1.0, dpi / 300.0))
    Q = cv2.boxPoints(prior).astype(np.float64); cen = Q.mean(0); lines = []; visti = 0; lontano = 0.0
    for i in range(4):
        a, b = Q[i], Q[(i + 1) % 4]; dv = b - a; lun = float(np.linalg.norm(dv)); t = dv / lun; n = np.array([t[1], -t[0]])
        if np.dot((a + b) / 2 - cen, n) < 0: n = -n
        mid = (a + b) / 2
        s = np.arange(-lun / 2 + 5 * mm, lun / 2 - 5 * mm, 2.0); d = np.arange(-2.0 * mm, 2.0 * mm, 1.0)
        best = None
        if len(s) >= 60:
            for tilt in np.arange(-0.9, 0.91, 0.15):
                k = math.tan(math.radians(tilt)); o = d[None, :] + k * s[:, None]
                X = (mid[0] + t[0] * s[:, None] + n[0] * o).astype(np.float32); Y = (mid[1] + t[1] * s[:, None] + n[1] * o).astype(np.float32)
                P = cv2.remap(G, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                D = np.gradient(P, axis=1); q = 16; z = len(s) // q
                B = D[:q * z].reshape(q, z, len(d)).mean(1); g = np.median(B, 0)
                sd = 1.4826 * float(np.median(np.abs(g - np.median(g)))) + 0.004
                co = np.maximum((B > 0.4 * np.abs(g)).mean(0), (B < -0.4 * np.abs(g)).mean(0))
                p = np.where((np.abs(g) > np.maximum(7 * sd, 0.03)) & (co >= 0.8))[0]
                if len(p) and (best is None or np.abs(g[p]).max() > best[0] * 1.02):
                    m = float(np.abs(g[p]).max()); forti = p[np.abs(g[p]) >= 0.5 * m]
                    # il bordo della faccia chiara: la prima riga forte venendo da dentro (piu' fuori c'e' il filo d'ombra)
                    best = (m, float(d[forti[0]]), k)
        if best is None:
            nn, off = n, float(mid @ n)
        else:
            visti += 1; lontano = max(lontano, abs(best[1]))
            tt = t + n * best[2]; tt /= np.linalg.norm(tt); nn = np.array([tt[1], -tt[0]])
            if np.dot(nn, n) < 0: nn = -nn
            off = float((mid + n * best[1]) @ nn)
        lines.append((nn, off))
    if visti < 3: info['esito'] = '%d lati visti su 4: resta il taglio' % visti; return None
    try:
        P4 = np.array([np.linalg.solve(np.array([lines[i - 1][0], lines[i][0]]), np.array([lines[i - 1][1], lines[i][1]])) for i in range(4)])
    except np.linalg.LinAlgError:
        info['esito'] = 'lati paralleli'; return None
    if P4.min() < 0 or P4[:, 0].max() > W - 1 or P4[:, 1].max() > H - 1: info['esito'] = 'esce dalla scansione'; return None
    pts = []                                                                   # angoli appena arrotondati, come la carta di un'istantanea
    rg = 1.0 * mm
    for i in range(4):
        p, a, b = P4[i], P4[i - 1], P4[(i + 1) % 4]; ua = (a - p) / np.linalg.norm(a - p); ub = (b - p) / np.linalg.norm(b - p)
        for f in np.linspace(0, 1, 9): pts.append((1 - f) ** 2 * (p + ua * rg) + 2 * f * (1 - f) * p + f ** 2 * (p + ub * rg))
    res = _contour_output(img, np.array(pts), dpi, info)
    info['esito'] = 'white frame as light as the lid: kept whole on the real edge of the paper (%d sides seen)' % visti
    return res


def _wb_lid_band(img, dpi, pm):
    """(5.03) la fascia di COPERCHIO (penombra) dentro la sagoma del bordo bianco, misurata sulla grezza lungo la
    normale ogni ~1 mm del contorno. Un punto e' coperchio solo con prova positiva: dal limite della sagoma verso dentro
    la luce SCENDE senza mai risalire (rampa d'ombra, niente filo d'ombra + carta chiara), colore neutro come il
    coperchio, e il primo salto netto (il bordo vero, il gradiente piu' forte entro 4 mm) e' almeno 0,5 mm dentro.
    Per lato vale la mediana (i punti senza prova contano 0: serve la maggioranza del lato).
    -> (riduzione lato corto, riduzione lato lungo) in px, nell'ordine di _dims, o None"""
    if pm is None: return None
    mm = dpi / 25.4
    H, W = img.shape[:2]
    cs, _ = cv2.findContours(pm.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 1.2), cv2.COLOR_BGR2LAB).astype(np.float32)
    b = max(8, int(1.5 * mm))
    ring = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3), lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    lid = np.median(ring, 0)
    L = np.ascontiguousarray(lab[..., 0]); A = np.ascontiguousarray(lab[..., 1]); B = np.ascontiguousarray(lab[..., 2])
    gm = cv2.magnitude(cv2.Scharr(L, cv2.CV_32F, 1, 0), cv2.Scharr(L, cv2.CV_32F, 0, 1))
    gring = np.concatenate([gm[:b].ravel(), gm[-b:].ravel(), gm[:, :b].ravel(), gm[:, -b:].ravel()])
    gthr = max(float(np.percentile(gring, 99.5)) * 1.3, 40.0)          # come in _white_border_cut
    n = len(c); step = max(1, int(mm)); k = max(3, int(1.5 * mm)); cen = c.mean(0)
    z = int(1.0 * mm); ts = np.arange(-z, int(5.0 * mm) + 1, dtype=np.float32)
    Q = cv2.boxPoints(cv2.minAreaRect(c.astype(np.float32))).astype(np.float64)
    def cr(u, v): return float(u[0] * v[1] - u[1] * v[0])
    res = []
    for i in range(0, n, step):
        p = c[i]; tv = c[(i + k) % n] - c[(i - k) % n]; nt = float(np.linalg.norm(tv))
        if nt < 1e-6: continue
        tv = tv / nt; nv = np.array([-tv[1], tv[0]])
        if np.dot(cen - p, nv) < 0: nv = -nv                              # verso dentro
        px = (p[0] + ts * nv[0]).astype(np.float32)[None]; py = (p[1] + ts * nv[1]).astype(np.float32)[None]
        if px.min() < 0 or py.min() < 0 or px.max() > W - 1 or py.max() > H - 1: continue
        Lp = cv2.remap(L, px, py, cv2.INTER_LINEAR)[0]; Gp = cv2.remap(gm, px, py, cv2.INTER_LINEAR)[0]
        seg = Gp[z:z + int(4.0 * mm)]; m = int(np.argmax(seg)); w_ = 0.0
        if m >= 0.5 * mm and seg[m] > gthr:
            e = m - max(1, int(0.25 * mm)); band = Lp[z:z + e]
            Ap = cv2.remap(A, px, py, cv2.INTER_LINEAR)[0][z:z + e]; Bp = cv2.remap(B, px, py, cv2.INTER_LINEAR)[0][z:z + e]
            neutral = abs(float(Ap.mean()) - lid[1]) < 2.5 and abs(float(Bp.mean()) - lid[2]) < 5.0
            rise = float(np.max(band - np.minimum.accumulate(band)))        # risalita verso dentro (carta chiara)
            ramp = (rise <= 3.0 and float(band[0]) - float(band[len(band) // 2]) >= 2.0 and float(band[0]) - float(band[-1]) >= 6.0
                    and float(Lp[0]) >= float(Lp[z]) - 1.0)                 # fuori continua a schiarire: niente filo
            if neutral and ramp: w_ = float(m)
        side = int(np.argmin([abs(cr(Q[(j + 1) % 4] - Q[j], p - Q[j])) / max(1e-6, float(np.linalg.norm(Q[(j + 1) % 4] - Q[j]))) for j in range(4)]))
        res.append((side, w_))
    if len(res) < 40: return None
    bw = [float(np.median([r[1] for r in res if r[0] == j] or [0.0])) for j in range(4)]
    d0 = float(np.linalg.norm(Q[1] - Q[2])); d1 = float(np.linalg.norm(Q[0] - Q[1]))   # perpendicolari ai lati 0/2 e 1/3
    r0, r1 = bw[0] + bw[2], bw[1] + bw[3]
    return (r0, r1) if d0 <= d1 else (r1, r0)


def _wb_photo_rect(img, dpi, pm, info):
    """(4.88) DUE CARTE UNA SOPRA L'ALTRA (CS_0691: un'altra stampa sotto spunta a destra e in basso) o un lembo di
    carta che sporge: la sagoma della carta non e' un rettangolo e il bordo bianco veniva scartato (allora si tagliava
    sull'immagine dentro). Qui si cercano i lati DRITTI veri della stampa davanti: su una copia a 150 dpi raddrizzata,
    per ogni lato le rette dove il bordo netto della carta corre per quasi tutta la lunghezza; tra i rettangoli
    possibili vince il piu' grande che CHIUDE i suoi quattro angoli (il bordo di ogni lato arriva fino all'angolo e
    non oltre: la carta sotto ha lati che non si chiudono con quelli della stampa davanti). Poi ogni lato si rimisura
    a piena risoluzione sul gradino vero. -> poligono 4x2 sulla grezza (alto-sx, alto-dx, basso-dx, basso-sx) o None"""
    mm = dpi / 25.4
    s = 150.0 / dpi
    sm = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    pms = cv2.resize(pm, (sm.shape[1], sm.shape[0]), interpolation=cv2.INTER_NEAREST)
    h, w = sm.shape[:2]
    L0 = cv2.GaussianBlur(cv2.cvtColor(sm, cv2.COLOR_BGR2LAB)[..., 0].astype(np.float32), (0, 0), 0.8)
    cs, _ = cv2.findContours(pms, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None
    a0 = cv2.minAreaRect(max(cs, key=cv2.contourArea))[2]
    while a0 > 45: a0 -= 90
    while a0 < -45: a0 += 90
    mm1 = 150.0 / 25.4
    best = None
    for da in np.arange(-1.5, 1.51, 0.25):
        ang = a0 + da
        M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), ang, 1.0)
        L = cv2.warpAffine(L0, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        P = cv2.warpAffine(pms, M, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
        gx = np.abs(cv2.Sobel(L, cv2.CV_32F, 1, 0, ksize=3)); gy = np.abs(cv2.Sobel(L, cv2.CV_32F, 0, 1, ksize=3))
        b = 6
        ring = np.concatenate([gx[:b].ravel(), gx[-b:].ravel(), gy[:, :b].ravel(), gy[:, -b:].ravel()])
        thr = max(float(np.percentile(ring, 99)) * 1.5, 12.0)
        ex = cv2.dilate((gx > thr).astype(np.uint8), np.ones((3, 1), np.uint8))
        ey = cv2.dilate((gy > thr).astype(np.uint8), np.ones((1, 3), np.uint8))
        ys, xs = np.where(P > 0)
        if len(ys) < 100: continue
        X0, X1, Y0, Y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())

        def peaks(prof, lo, hi):
            out = []
            for i in range(max(1, lo), min(len(prof) - 1, hi)):
                if prof[i] >= 0.45 and prof[i] >= prof[i - 1] and prof[i] >= prof[i + 1]:
                    if out and i - out[-1] < 3:
                        if prof[i] > prof[out[-1]]: out[-1] = i
                    else:
                        out.append(i)
            return out
        band = int(14 * mm1)                                  # i lati stanno entro 14 mm dal bordo della sagoma
        colp = ex[Y0:Y1 + 1].mean(0); rowp = ey[:, X0:X1 + 1].mean(1)
        Ls = peaks(colp, X0 - 3, X0 + band); Rs = peaks(colp, X1 - band, X1 + 4)
        Ts = peaks(rowp, Y0 - 3, Y0 + band); Bs = peaks(rowp, Y1 - band, Y1 + 4)
        if not (Ls and Rs and Ts and Bs): continue
        cseg = int(3 * mm1)

        def sup(e, fixed, a, b_, vert):
            a, b_ = max(0, int(a)), int(b_)
            if b_ < a: return 0.0
            if vert: seg = e[a:b_ + 1, max(0, fixed - 1):fixed + 2]
            else: seg = e[max(0, fixed - 1):fixed + 2, a:b_ + 1]
            if seg.size == 0: return 0.0
            return float((seg.max(1) if vert else seg.max(0)).mean())

        def side_score(x0, x1, y0, y1):
            if x1 - x0 < 30 * mm1 or y1 - y0 < 30 * mm1: return None
            sl = sup(ex, x0, y0, y1, True); sr = sup(ex, x1, y0, y1, True)
            st = sup(ey, y0, x0, x1, False); sb = sup(ey, y1, x0, x1, False)
            # angoli chiusi: il bordo di ogni lato arriva fino all'angolo...
            cl = min(sup(ey, y0, x0, x0 + cseg, False), sup(ey, y1, x0, x0 + cseg, False))
            cr = min(sup(ey, y0, x1 - cseg, x1, False), sup(ey, y1, x1 - cseg, x1, False))
            ct = min(sup(ex, x0, y0, y0 + cseg, True), sup(ex, x1, y0, y0 + cseg, True))
            cb = min(sup(ex, x0, y1 - cseg, y1, True), sup(ex, x1, y1 - cseg, y1, True))
            # ...e non oltre: appena fuori dall'angolo, sulla stessa retta, non c'e' piu' bordo (se no e' carta sotto)
            ov = max(sup(ey, y0, x1 + 3, x1 + cseg, False), sup(ey, y1, x1 + 3, x1 + cseg, False),
                     sup(ey, y0, x0 - cseg, x0 - 3, False), sup(ey, y1, x0 - cseg, x0 - 3, False),
                     sup(ex, x0, y0 - cseg, y0 - 3, True), sup(ex, x1, y0 - cseg, y0 - 3, True),
                     sup(ex, x0, y1 + 3, y1 + cseg, True), sup(ex, x1, y1 + 3, y1 + cseg, True))
            sc = min(sl, sr, st, sb); cc = min(cl, cr, ct, cb)
            if sc < 0.55 or cc < 0.5: return None
            return sc, cc, ov
        for x0 in Ls:
            for x1 in Rs:
                for y0 in Ts:
                    for y1 in Bs:
                        r = side_score(x0, x1, y0, y1)
                        if r is None: continue
                        area = (x1 - x0) * (y1 - y0)
                        key = (round(area / (mm1 * mm1 * 25)), r[0] + r[1] - r[2])     # il piu' grande (a 25 mm2), poi i lati migliori
                        if best is None or key > best[0]:
                            best = (key, ang, M, (x0, x1, y0, y1), r, (len(Ls), len(Rs), len(Ts), len(Bs)))
    if best is None:
        info['rettangolo'] = 'no closed rectangle'; return None
    _, ang, M, (x0, x1, y0, y1), r, alts = best
    Mi = cv2.invertAffineTransform(M)

    def to_raw(pts):
        q = np.hstack([np.float64(pts), np.ones((len(pts), 1))]) @ Mi.T
        return (q + 0.5) / s - 0.5
    quad = to_raw([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
    info['rettangolo'] = {'lati': round(r[0], 2), 'angoli': round(r[1], 2), 'oltre': round(r[2], 2), 'candidati': list(alts)}
    # ogni lato rimisurato a piena risoluzione: il gradino vero entro +-1,2 mm dalla retta trovata
    Lf = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[..., 0].astype(np.float32), (0, 0), 1.0)
    lines = []
    cen = quad.mean(0)
    for i in range(4):
        a, b2 = quad[i], quad[(i + 1) % 4]; dv = b2 - a; Ls_ = np.linalg.norm(dv); t = dv / Ls_; nrm = np.array([t[1], -t[0]])
        if np.dot((a + b2) / 2 - cen, nrm) < 0: nrm = -nrm
        ts = np.arange(4 * mm, Ls_ - 4 * mm, max(4.0, 1.0 * mm))
        ds = np.arange(-1.2 * mm, 1.2 * mm + 0.01, 0.5)
        Q = (a[None, None, :] + ts[:, None, None] * t[None, None, :] + ds[None, :, None] * nrm[None, None, :]).astype(np.float32)
        prof = cv2.remap(Lf, Q[..., 0], Q[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        g = np.abs(np.gradient(prof, axis=1))
        k = np.argmax(g, 1); gk = g[np.arange(len(ts)), k]
        ok = gk >= 3.0
        if ok.sum() < 12: return None
        p = (a[None, :] + ts[ok, None] * t[None, :] + ds[k[ok], None] * nrm[None, :]).astype(np.float64)
        for _ in range(3):
            vx, vy, xx, yy = cv2.fitLine(p.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
            nn = np.array([vy, -vx], np.float64)
            if np.dot(nn, nrm) < 0: nn = -nn
            res = (p - np.array([xx, yy])) @ nn; med = np.median(res); mad = np.median(np.abs(res - med))
            keep = np.abs(res - med) < max(1.5, 2.5 * mad)
            if keep.sum() < 10: break
            p = p[keep]
        lines.append((nn, float(np.array([xx, yy]) @ nn)))

    def inter(l1, l2):
        return np.linalg.solve(np.array([l1[0], l2[0]]), np.array([l1[1], l2[1]]))
    try:
        poly = np.array([inter(lines[3], lines[0]), inter(lines[0], lines[1]), inter(lines[1], lines[2]), inter(lines[2], lines[3])])
    except np.linalg.LinAlgError:
        return None
    if cv2.contourArea(poly.astype(np.float32)) < 0.8 * cv2.contourArea(quad.astype(np.float32)): return None
    return poly


def _white_border_cut(img, dpi, prior, info, keep=None):
    """(4.78) BORDO BIANCO: stampa con un bordo di carta bianco (anche largo, anche dello stesso bianco del coperchio).
    I tagli dal colore (carta piu' calda del coperchio) vedono solo la foto dentro e buttano via il bordo (CS_0614,
    CS_0634). Qui la carta e' tutto quello che si stacca dal coperchio per COLORE o per BORDO: la carta calda, il nero
    della foto e il filo d'ombra/bordo netto che ogni stampa fa sul coperchio, chiuso e riempito. Poi 4 lati dritti dal
    contorno vero (rette robuste) e angoli come sono; niente oltre i lati. Il riquadro dell'anteprima non decide niente
    (spesso e' solo la foto dentro). Ritorna (out, al, ang, tr) o None (allora si dice che il bordo non si e' trovato)."""
    mm = dpi / 25.4
    H, W = img.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 1.2), cv2.COLOR_BGR2LAB).astype(np.float32)
    b = max(8, int(1.5 * mm))
    ring = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3), lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    lid = np.median(ring, 0); hi = np.percentile(ring, 97, axis=0); lo = np.percentile(ring, 3, axis=0)
    info['coperchio'] = [round(float(x), 1) for x in lid]
    if lid[0] < 200: info['esito'] = 'lid not white'; return None
    L_, A_, B_ = lab[..., 0], lab[..., 1], lab[..., 2]
    warm = (B_ >= max(lid[2] + 2.5, hi[2] + 1.0)) | (A_ >= max(lid[1] + 2.0, hi[1] + 1.0))
    dark = L_ < min(float(lo[0]) - 6.0, float(lid[0]) - 12.0)
    # il bordo netto: gradiente della luce oltre il rumore del coperchio (il filo d'ombra sotto il bordo della carta)
    gx = cv2.Scharr(L_, cv2.CV_32F, 1, 0); gy = cv2.Scharr(L_, cv2.CV_32F, 0, 1); gm = cv2.magnitude(gx, gy)
    gring = np.concatenate([gm[:b].ravel(), gm[-b:].ravel(), gm[:, :b].ravel(), gm[:, -b:].ravel()])
    gthr = max(float(np.percentile(gring, 99.5)) * 1.3, 40.0)
    edge = gm > gthr
    m = (warm | dark | edge).astype(np.uint8) * 255
    def k_(d): d = max(3, int(round(d)) | 1); return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k_(0.8 * mm))
    n, lb, st, _ = cv2.connectedComponentsWithStats(255 - m, 4)        # tutto quello che il bordo chiude e' carta
    for i in range(1, n):
        x, y, w, h, _a = st[i]
        if x > 0 and y > 0 and x + w < W and y + h < H: m[lb == i] = 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k_(0.8 * mm))               # via capelli, granelli, lingue d'ombra
    n, lb, st, _ = cv2.connectedComponentsWithStats(m, 8)
    if n < 2: info['esito'] = 'no paper found'; return None
    i0 = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA])); pm = (lb == i0).astype(np.uint8)
    x, y, w, h, area = st[i0]
    if area < (15 * mm) ** 2: info['esito'] = 'paper too small'; return None
    tocca = int(x <= 1) + int(y <= 1) + int(x + w >= W - 1) + int(y + h >= H - 1)
    if tocca >= 2: info['esito'] = 'the paper runs off the scan'; return None
    cs, _ = cv2.findContours(pm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    if prior is not None:
        pa = float(prior[1][0] * prior[1][1]); ar = float(cv2.contourArea(c.astype(np.float32)))
        info['area_su_anteprima'] = round(ar / max(1.0, pa), 2)
        if ar < 0.8 * pa: info['esito'] = 'paper smaller than the photo found'; return None
    if keep is not None: keep['pm'] = pm                                # (5.03) la sagoma, per l'arbitro
    first = _wb_fit(img, dpi, c, info)
    if first is not None: return first
    # (4.88) la sagoma non e' un rettangolo: forse due carte una sopra l'altra, o un lembo che sporge. Si cerca il
    # rettangolo vero della stampa davanti e la carta si limita a quello.
    why = info.get('esito', '')
    try:
        poly = _wb_photo_rect(img, dpi, pm, info)
    except Exception as e:
        poly = None; info['rettangolo'] = 'error: %s' % e
    if poly is None:
        info['esito'] = why; return None
    clip = np.zeros_like(pm); cv2.fillPoly(clip, [np.round(poly * 16).astype(np.int32)], 1, lineType=cv2.LINE_8, shift=4)
    tol_ = max(1, int(round(0.15 * mm)))
    clip_d = cv2.dilate(clip, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * tol_ + 1, 2 * tol_ + 1)))
    # la carta trovata, tagliata sui lati della stampa davanti (gli angoli restano quelli veri: tondi, consumati)
    pm2 = ((pm > 0) & (clip_d > 0)).astype(np.uint8)
    cs2, _ = cv2.findContours(pm2, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs2:
        info['esito'] = why; return None
    c2 = max(cs2, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    info['esito'] = ''
    if keep is not None: keep['pm'] = pm2
    res = _wb_fit(img, dpi, c2, info)
    if res is None:
        info['esito'] = '%s · rectangle of the front print: %s' % (why, info.get('esito', '')); return None
    info['due_carte'] = 'shape not a rectangle (%s): cut on the straight sides of the print in front' % why
    return res


def _wb_fit(img, dpi, c, info):
    """(4.78) bordo bianco: 4 lati dritti dal contorno vero (rette robuste), angoli come sono -> taglio o None"""
    mm = dpi / 25.4
    r = cv2.minAreaRect(c.astype(np.float32)); Q = cv2.boxPoints(r).astype(np.float64); cen = Q.mean(0)
    lines = []
    for i in range(4):
        a, b2 = Q[i], Q[(i + 1) % 4]; dv = b2 - a; Ls = np.linalg.norm(dv); t = dv / Ls; nrm = np.array([t[1], -t[0]])
        if np.dot((a + b2) / 2 - cen, nrm) < 0: nrm = -nrm
        rel = c - a; sp = rel @ t; dist = rel @ nrm
        p = c[(sp > 5 * mm) & (sp < Ls - 5 * mm) & (np.abs(dist) < 3 * mm)]
        if len(p) < 50: info['esito'] = 'side too short'; return None
        for _ in range(3):
            vx, vy, x0, y0 = cv2.fitLine(p.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
            nn = np.array([vy, -vx], np.float64)
            if np.dot(nn, nrm) < 0: nn = -nn
            res = (p - np.array([x0, y0])) @ nn; med = np.median(res); mad = np.median(np.abs(res - med))
            p = p[np.abs(res - med) < max(2.0, 2.5 * mad)]
            if len(p) < 30: info['esito'] = 'side without points'; return None
        lines.append((nn, float(np.array([x0, y0]) @ nn)))
    for k in range(4):
        if abs(float(np.dot(lines[k][0], lines[(k + 1) % 4][0]))) > math.sin(math.radians(2.5)):
            info['esito'] = 'sides not square'; return None
    tol = 0.12 * mm
    c = c.copy()
    for nn, off in lines:                                  # niente oltre i lati
        dd = c @ nn - off; o = dd > tol
        c[o] -= (dd[o] - tol)[:, None] * nn[None, :]
    D = np.stack([c @ nn - off for nn, off in lines], 1)
    j = np.argmin(np.abs(D), 1); dev = D[np.arange(len(c)), j]
    wgt = _gs_closed(np.clip((np.abs(dev) - tol) / tol, 0, 1), 3.0)
    N_ = np.stack([lines[k][0] for k in j])
    out = (c - dev[:, None] * N_) * (1 - wgt[:, None]) + c * wgt[:, None]
    out = np.stack([_gs_closed(out[:, 0], 1.5), _gs_closed(out[:, 1], 1.5)], 1)
    dritto = float((wgt < 0.5).mean()); info['dritto'] = round(dritto, 3)
    if dritto < 0.75: info['esito'] = 'edge not straight (%.2f)' % dritto; return None
    res = _contour_output(img, out, dpi, info)
    info['esito'] = 'white border kept whole, straight sides on the real edge · ' + info.get('esito', '')
    return res


def _paper_mask_contour(img, dpi, prior, info):
    """(4.58) il contorno della CARTA pixel per pixel (come per le dentellate), per le stampe dritte: carta = piu' calda
    del coperchio bianco neutro; il nero e i grigi scuri della foto sono carta (riempiti come i buchi); l'ombra grigia o
    fredda attorno resta fuori. Ritorna i punti del contorno (grezza) o None se la carta non si separa bene."""
    mm = dpi / 25.4
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 1.2), cv2.COLOR_BGR2LAB).astype(np.float32)
    H, W = lab.shape[:2]; f_ = max(6, int(1.5 * mm))
    lidc = np.median(np.concatenate([lab[:f_].reshape(-1, 3), lab[-f_:].reshape(-1, 3), lab[:, :f_].reshape(-1, 3), lab[:, -f_:].reshape(-1, 3)]), 0)
    info['coperchio'] = [round(float(x), 1) for x in lidc]
    if lidc[0] < 200: info['esito'] = 'coperchio non bianco'; return None
    box = cv2.boxPoints(prior).astype(np.float64); cq = box.mean(0); half = 0.5 * min(prior[1])
    if half < 10 * mm: info['esito'] = 'stampa troppo piccola'; return None
    def shrink(d): return np.round(cq + (box - cq) * (1 - d / half)).astype(np.int32)
    inner = np.zeros((H, W), np.uint8); cv2.fillPoly(inner, [shrink(4.0 * mm)], 1)
    outer = np.zeros((H, W), np.uint8); cv2.fillPoly(outer, [shrink(-2.0 * mm)], 1)
    L_, A_, B_ = lab[..., 0], lab[..., 1], lab[..., 2]
    r1 = np.zeros((H, W), np.uint8); r3 = np.zeros((H, W), np.uint8)
    cv2.fillPoly(r1, [shrink(1.0 * mm)], 1); cv2.fillPoly(r3, [shrink(3.0 * mm)], 1)
    pr_ = lab[(r1 > 0) & (r3 == 0)]; pr_ = pr_[(pr_[:, 0] <= lidc[0] - 3) & (pr_[:, 0] >= lidc[0] - 40)]
    paperc = np.median(pr_, 0) if len(pr_) > 200 else lidc + np.float32([-12, 2, 4])
    info['carta'] = [round(float(x), 1) for x in paperc]
    dark = L_ < min(float(lidc[0]) - 15.0, float(paperc[0]) - 10.0)
    warm_b = (A_ >= lidc[1] + 1.5) | ((B_ >= lidc[2] + 3.5) & (A_ >= lidc[1] - 0.5))
    # (4.58) PENOMBRA: appena piu' scuro del coperchio e appena giallino e' l'ombra sotto il bordo (tra i denti di una
    # dentellata, in basso nella grezza): conta come carta solo se e' gialla almeno a meta' strada verso la carta
    pen_ = (L_ < float(lidc[0]) - 5.0) & (B_ < 0.5 * (float(lidc[2]) + float(paperc[2]))) & (A_ < lidc[1] + 2.5)
    warm_b &= ~pen_
    warm_d = (B_ >= max(float(lidc[2]) + 3.5, float(paperc[2]) - 6.0, 0.5 * (float(lidc[2]) + float(paperc[2])))) & (A_ >= lidc[1] - 0.5)   # (4.58) scuro: b* almeno a meta' tra coperchio e carta (l'ombra in basso fuori)
    image = L_ < float(lidc[0]) - 60.0                     # il nero della foto, mai un'ombra sul coperchio
    # (4.60) solo zone scure larghe (la foto, un bordo nero): i capelli e i fili sul vetro, sottili, non sono carta
    ko_ = max(5, int(round(0.8 * mm)) | 1)
    image = cv2.morphologyEx(image.astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ko_, ko_))) > 0
    paper = np.where(dark, warm_d | image, warm_b) & (outer > 0)
    # (4.60) il riquadro dell'anteprima puo' essere largo di qualche mm (CS_0583 si prendeva una striscia di coperchio
    # sotto): nessuna zona si da' per carta a priori, conta solo il colore.
    # niente 'dentro = carta' forzato: i bianchi della foto chiusi dal bordo della stampa tornano col riempimento dei buchi
    pm = paper.astype(np.uint8) * 255
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)); k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    kb = max(5, int(round(0.55 * mm)) | 1); kB = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kb, kb))
    pm = cv2.morphologyEx(pm, cv2.MORPH_OPEN, k3); pm = cv2.morphologyEx(pm, cv2.MORPH_CLOSE, k5)
    cs, _ = cv2.findContours(pm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    pm = np.zeros_like(pm); cv2.drawContours(pm, cs, -1, 255, -1)
    pm = cv2.morphologyEx(pm, cv2.MORPH_OPEN, kB)
    n_, lb, st, _ = cv2.connectedComponentsWithStats((pm > 0).astype(np.uint8), 8)
    if n_ < 2: return None
    pm = (lb == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
    # (4.60) la fascia si misura sul contorno TROVATO (0,3-1,5 mm dentro), non sul riquadro dell'anteprima (che puo'
    # essere largo di qualche mm: CS_0581/0583 scartate con la carta perfetta): dev'essere carta vera (calda o nero
    # della foto), non buchi riempiti. Con un bordo bianco freddo il contorno sarebbe la foto e la fascia l'immagine.
    dt_ = cv2.distanceTransform(np.pad(pm, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    rin = (dt_ > 0.3 * mm) & (dt_ < 1.5 * mm)
    fr = float(paper[rin].mean()) if rin.any() else 0.0
    info['fascia_carta'] = round(fr, 2)
    if fr < 0.86: info['esito'] = 'carta non separata dal coperchio (%d%%)' % round(100 * fr); return None
    cs, _ = cv2.findContours(pm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    ar = float(cv2.contourArea(c.astype(np.float32))); pa = float(prior[1][0] * prior[1][1])
    info['area'] = round(ar / max(1.0, pa), 3)
    if not (0.80 <= ar / max(1.0, pa) <= 1.06): info['esito'] = 'contorno fuori misura (%.2f)' % (ar / pa); return None
    return c


def _gs_closed(x, sg):
    r_ = max(1, int(3 * sg)); g_ = np.exp(-0.5 * (np.arange(-r_, r_ + 1) / sg) ** 2); g_ /= g_.sum()
    return np.convolve(np.r_[x[-r_:], x, x[:r_]], g_, 'same')[r_:-r_]


def _side_edge(lab, nn, off, c, ts):
    """dove finisce davvero la carta su un lato: profilo perpendicolare medio (mediana su 160 punti del lato), da dentro
    verso fuori. La carta continua finche' resta come la carta di quel lato (luce e colore): quando la luce sale verso il
    coperchio, fino a meta' strada; quando scende (ombra o filo scuro), solo se resta gialla-bruna come un bordo di carta
    vecchia; una fascia scura e fredda (l'ombra, anche quella che lo scanner fa sopra e sotto) resta fuori.
    Ritorna lo spostamento del lato (px, + = fuori) o None se il profilo non e' chiaro."""
    tg = np.array([-nn[1], nn[0]])
    d = c @ nn - off; p = c[np.abs(d) < 4]
    if len(p) < 80: return None
    s_ = p @ tg; lo, hi = np.percentile(s_, [12, 88])
    base = np.array([nn * off + tg * sv for sv in np.linspace(lo, hi, 160)])
    P = base[:, None, :] + ts[None, :, None] * nn[None, None, :]
    mx = P[..., 0].astype(np.float32); my = P[..., 1].astype(np.float32)
    Lp = np.median(cv2.remap(lab[..., 0], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), 0)
    Bp = np.median(cv2.remap(lab[..., 2], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), 0)
    for p0 in (-26.0, -18.0, -12.0):                       # la carta dentro il lato: piu' in la' se il bordo e' largo
        e = _side_edge_from(Lp, Bp, ts, p0)
        if e is not None: return e
    return None


def _side_edge_from(Lp, Bp, ts, p0):
    pin = (ts <= p0) & (ts > p0 - 8.0)                        # 8 px di carta subito dentro
    if pin.sum() < 6 or float(np.std(Lp[pin])) > 6: return None          # dentro il lato non e' carta uniforme
    papL, papB = float(np.median(Lp[pin])), float(np.median(Bp[pin]))
    lidL, lidB = float(np.median(Lp[-10:])), float(np.median(Bp[-10:]))
    if lidL - papL < 4 and abs(papB - lidB) < 2.5: return None           # carta e coperchio uguali: niente da dire
    # il colore decide, non la luce: un bordo di carta vecchia si scurisce ma resta giallo-bruno come la carta (CS_0316),
    # l'ombra e il coperchio sono freddi. Il bordo e' a meta' strada tra il giallo della carta e il piu' freddo di fuori.
    outB = min(lidB, float(np.min(Bp[ts > 0]))) if (ts > 0).any() else lidB
    if papB - outB < 2.5: return None
    thr = 0.5 * (papB + outB)
    # fascia scura e NON piu' calda della carta (il filo grigio sopra e sotto la stampa): fuori; un bordo scurito ma
    # giallo-bruno come la carta o di piu' (carta vecchia, CS_0316) resta dentro
    ok = (Bp >= thr) & ~((Lp < papL - 8.0) & (Bp < papB - 0.5))
    i = int(np.argmax(ts > p0))
    if not ok[pin].all(): return None
    while i < len(ts) and (ok[i] or (i + 1 < len(ts) and ok[i + 1])): i += 1
    if i >= len(ts) - 2: return None
    return float(ts[i - 1] + 0.5 * (ts[1] - ts[0]))


def _straight_cut(img, dpi, prior, info):
    """(4.58) STAMPA DRITTA = carta con 4 lati dritti e angoli veri (tondi, smussati, sbeccati come sono).
    Come fanno gli scanner seri (linee robuste sui punti del bordo, e il bordo vero dove se ne allontana davvero):
    1. il contorno della carta pixel per pixel (colore: carta calda, coperchio neutro, ombra fredda/grigia fuori);
    2. per ogni lato una retta robusta sui punti del lato (lontano dagli angoli);
    3. il lato messo dove finisce davvero la carta, dal profilo medio di tutto il lato (al mezzo pixel): l'ombra che lo
       scanner fa sempre sullo stesso lato (in basso nella grezza: li' erano quasi tutti i ritocchi a pennello) resta fuori;
    4. niente oltre i lati (ombre, granelli, bozzi: mai angoli inventati fuori); dentro, il contorno vero dove la carta
       manca davvero (angoli tondi o rotti, sbeccature), il lato dritto dove il contorno e' dritto entro 0,12 mm.
    Ritorna (out, al, ang, tr) o None (allora il giro di sempre)."""
    mm = dpi / 25.4
    c = _paper_mask_contour(img, dpi, prior, info)
    if c is None: return None
    # (4.60) il contorno dev'essere un bordo VERO tutto intorno: dentro e fuori di colore diverso. Dove il contorno passa
    # nel coperchio (coperchio un po' giallino ai bordi del vetro, un filo, un'altra foto vicina) dentro e fuori sono
    # uguali: allora la carta non e' separata bene e si lascia al giro di sempre (CS_0560/0570/0583 con 4.60 di prova)
    lab_ = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 1.0), cv2.COLOR_BGR2LAB).astype(np.float32)
    cs_ = np.stack([_gs_closed(c[:, 0], 4.0), _gs_closed(c[:, 1], 4.0)], 1)
    tg_ = np.gradient(cs_, axis=0); tg_ /= (np.linalg.norm(tg_, axis=1)[:, None] + 1e-9)
    nr_ = np.stack([tg_[:, 1], -tg_[:, 0]], 1)
    if cv2.pointPolygonTest(c.astype(np.float32).reshape(-1, 1, 2), tuple(map(float, cs_[0] + 6 * nr_[0])), False) > 0: nr_ = -nr_
    def smp(off):
        P = (cs_ + off * nr_).astype(np.float32)
        return np.stack([cv2.remap(lab_[..., k], P[:, 0:1], P[:, 1:2], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[:, 0] for k in range(3)], 1)
    a_in = (smp(-3.0) + smp(-5.0)) / 2; a_out = (smp(4.0) + smp(7.0)) / 2
    dE = np.linalg.norm(a_in - a_out, axis=1)
    debole = float((_gs_closed(dE, 6.0) < 4.0).mean()); info['bordo_debole'] = round(debole, 3)
    if debole > 0.04: info['esito'] = 'contorno nel coperchio per il %.0f%%: carta non separata' % (100 * debole); return None
    r = cv2.minAreaRect(c.astype(np.float32)); Q = cv2.boxPoints(r).astype(np.float64); cen = Q.mean(0)
    lines = []
    for i in range(4):
        a, b = Q[i], Q[(i + 1) % 4]; dv = b - a; Ls = np.linalg.norm(dv); t = dv / Ls; n = np.array([t[1], -t[0]])
        if np.dot((a + b) / 2 - cen, n) < 0: n = -n
        rel = c - a; sp = rel @ t; dist = rel @ n
        p = c[(sp > 5 * mm) & (sp < Ls - 5 * mm) & (np.abs(dist) < 3 * mm)]
        if len(p) < 50: info['esito'] = 'lato troppo corto'; return None
        for _ in range(3):
            vx, vy, x0, y0 = cv2.fitLine(p.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
            nn = np.array([vy, -vx], np.float64)
            if np.dot(nn, n) < 0: nn = -nn
            res = (p - np.array([x0, y0])) @ nn; med = np.median(res); mad = np.median(np.abs(res - med))
            p = p[np.abs(res - med) < max(2.0, 2.5 * mad)]
            if len(p) < 30: info['esito'] = 'lato senza punti'; return None
        lines.append((nn, float(np.array([x0, y0]) @ nn)))
    for k in range(4):                                     # quasi un rettangolo: lati consecutivi a 90 gradi (+-2)
        cz = abs(float(np.dot(lines[k][0], lines[(k + 1) % 4][0])))
        if cz > math.sin(math.radians(2.0)): info['esito'] = 'lati non a squadra'; return None
    # bordo irregolare (carta che esce dai lati dritti qua e la': strappi, bordi ondulati, dentellate leggere): non e'
    # una stampa dritta, si lascia al giro di sempre (che segue il bordo)
    Dout = np.max(np.stack([c @ nn - off for nn, off in lines], 1), 1)
    fuori = float((Dout > 0.25 * mm).mean()); info['fuori_lati'] = round(fuori, 3)
    if fuori > 0.03: info['esito'] = 'carta fuori dai lati dritti (%.0f%%): bordo irregolare' % (100 * fuori); return None
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 0.8), cv2.COLOR_BGR2LAB).astype(np.float32)
    ts = np.arange(-40, 31, 0.5); sh = []
    # (4.60) FUORI dal contorno dev'esserci solo coperchio per qualche mm: se piu' in la' c'e' un altro bordo netto (il
    # vero bordo della stampa, con un bordo bianco freddo in mezzo che il colore non vede), il contorno trovato e' dentro
    # la stampa: si lascia al giro di sempre. (Una foto vicina a meno di 6 mm fa lo stesso: meglio il giro di sempre.)
    to_ = np.arange(1.0 * mm, 6.0 * mm, 1.0)
    for nn, off in lines:
        tg = np.array([-nn[1], nn[0]]); p = c[np.abs(c @ nn - off) < 4]
        if len(p) < 80: continue
        s_ = p @ tg; lo, hi = np.percentile(s_, [15, 85])
        base = np.array([nn * off + tg * sv for sv in np.linspace(lo, hi, 120)])
        P = base[:, None, :] + to_[None, :, None] * nn[None, None, :]
        Lo = np.median(cv2.remap(lab[..., 0], P[..., 0].astype(np.float32), P[..., 1].astype(np.float32), cv2.INTER_LINEAR,
                                 borderMode=cv2.BORDER_REPLICATE), 0)
        Lo = np.convolve(Lo, np.ones(3) / 3, 'same')[2:-2]
        salto = float(np.max(np.abs(Lo[4:] - Lo[:-4]))) if len(Lo) > 6 else 0.0
        if salto > 7.0:
            info['esito'] = 'un altro bordo poco fuori dal contorno (salto %.0f): forse un bordo bianco' % salto; return None
    for k, (nn, off) in enumerate(lines):
        e = _side_edge(lab, nn, off, c, ts)
        if e is not None and abs(e) <= 0.8 * mm: lines[k] = (nn, off + e)
        sh.append(None if e is None else round(e, 1))
    info['lati_spostati_px'] = sh
    if info.get('fascia_carta', 1) < 0.9 and sum(x is not None for x in sh) < 3:
        info['esito'] = 'bordo poco sicuro: carta e coperchio vicini di colore'; return None
    tol = 0.12 * mm
    c = c.copy()
    for nn, off in lines:                                  # niente oltre i lati (al massimo tol)
        dd = c @ nn - off; o = dd > tol
        c[o] -= (dd[o] - tol)[:, None] * nn[None, :]
    D = np.stack([c @ nn - off for nn, off in lines], 1)
    j = np.argmin(np.abs(D), 1); dev = D[np.arange(len(c)), j]
    w = _gs_closed(np.clip((np.abs(dev) - tol) / tol, 0, 1), 3.0)
    N_ = np.stack([lines[k][0] for k in j])
    out = (c - dev[:, None] * N_) * (1 - w[:, None]) + c * w[:, None]
    out = np.stack([_gs_closed(out[:, 0], 1.5), _gs_closed(out[:, 1], 1.5)], 1)
    dritto = float((w < 0.5).mean()); info['dritto'] = round(dritto, 3)
    if dritto < 0.85: info['esito'] = 'contorno poco dritto (%.2f)' % dritto; return None
    res = _contour_output(img, out, dpi, info)
    info['esito'] = 'lati dritti sul bordo vero, angoli come sono · ' + info.get('esito', '')
    return res


def _contour_output(img, pts, dpi, info):
    """(4.48) foto raddrizzata dal contorno vero (punti nella grezza): rettangolo minimo per raddrizzare, tela con un
    filo di margine, alpha = il contorno vero. Ritorna (out, alpha, angolo, tr)."""
    mm = dpi / 25.4
    rect = cv2.minAreaRect(pts.astype(np.float32))
    Q = cv2.boxPoints(rect).astype(np.float64)
    best = min(range(4), key=lambda s_: (Q[s_][1] + Q[(s_ + 1) % 4][1]))
    Qo = np.roll(Q, -best, axis=0)
    e0 = Qo[1] - Qo[0]
    if e0[0] < 0: Qo = Qo[::-1]; Qo = np.roll(Qo, 1, axis=0); e0 = Qo[1] - Qo[0]
    e1 = Qo[2] - Qo[1]
    mg = 2
    w_ = int(round(np.hypot(*e0))) + 2 * mg; h_ = int(round(np.hypot(*e1))) + 2 * mg
    D = np.float64([[mg, mg], [w_ - 1 - mg, mg], [w_ - 1 - mg, h_ - 1 - mg], [mg, h_ - 1 - mg]])
    Hm = cv2.getPerspectiveTransform(D.astype(np.float32), Qo.astype(np.float32))
    out = cv2.warpPerspective(img, Hm, (w_, h_), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    Pc = cv2.perspectiveTransform(pts.reshape(-1, 1, 2).astype(np.float64), np.linalg.inv(Hm)).reshape(-1, 2)
    cc_ = Pc.mean(0); Pc = Pc + (cc_ - Pc) * (0.6 / np.maximum(1.0, np.linalg.norm(cc_ - Pc, axis=1)))[:, None]
    al = np.zeros((h_, w_), np.uint8)
    cv2.fillPoly(al, [np.round(Pc * 16).astype(np.int32)], 255, lineType=cv2.LINE_AA, shift=4)
    ang = -math.degrees(math.atan2(e0[1], e0[0]))
    info['esito'] = 'contorno vero %.1f x %.1f mm' % ((w_ - 2 * mg) / mm, (h_ - 2 * mg) / mm)
    return out, al, ang, (Hm, 0.0, 0.0)


def _paper_cut(img, dpi, prior, info, dentelli=True):
    """(4.48/4.49) BORDO DENTELLATO (deckled) con bordo di carta chiaro (CS_0519/0520/0522-0524): il taglio normale
    perdeva il bordo bianco sottile (quasi del colore del coperchio) e tagliava dentro la foto.
    (4.49) La carta si separa dal coperchio PIXEL PER PIXEL, dal colore: la carta (anche il bordino giallo-bruno del
    taglio a denti e gli angoli sollevati) e' piu' rossiccia (a*) o piu' gialla (b*) del coperchio, che e' bianco
    neutro; l'ombra sotto il bordo e' verdina (a* sotto il coperchio) e resta fuori. Poi pulizia (via i granelli e le
    lingue d'ombra sottili meno di 0,5 mm), il pezzo piu' grande, e il contorno appena lisciato (2,5 px): i denti
    restano tondi e netti come sulla carta. Ritorna (out, al, ang, tr) o None. info['contorno']['denti_mm'] = quanto
    il bordo fa i denti."""
    if img.ndim != 3 or prior is None: return None
    mm = dpi / 25.4
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 1.2), cv2.COLOR_BGR2LAB).astype(np.float32)
    H, W = lab.shape[:2]
    f_ = max(6, int(1.5 * mm))
    lidc = np.median(np.concatenate([lab[:f_].reshape(-1, 3), lab[-f_:].reshape(-1, 3), lab[:, :f_].reshape(-1, 3), lab[:, -f_:].reshape(-1, 3)]), 0)
    info['coperchio'] = [round(float(x), 1) for x in lidc]
    if lidc[0] < 200: info['esito'] = 'coperchio non bianco'; return None
    box = cv2.boxPoints(prior).astype(np.float64)
    cq = box.mean(0)
    half = 0.5 * min(prior[1])
    if half < 10 * mm: info['esito'] = 'stampa troppo piccola'; return None
    def shrink(d): return np.round(cq + (box - cq) * (1 - d / half)).astype(np.int32)
    inner = np.zeros((H, W), np.uint8); cv2.fillPoly(inner, [shrink(4.0 * mm)], 1)
    outer = np.zeros((H, W), np.uint8); cv2.fillPoly(outer, [shrink(-2.0 * mm)], 1)
    L_, A_, B_ = lab[..., 0], lab[..., 1], lab[..., 2]
    # colore della carta del bordo: fascia 1-3 mm dentro la stampa trovata, punti chiari ma non coperchio
    r1 = np.zeros((H, W), np.uint8); r3 = np.zeros((H, W), np.uint8)
    cv2.fillPoly(r1, [shrink(1.0 * mm)], 1); cv2.fillPoly(r3, [shrink(3.0 * mm)], 1)
    pr_ = lab[(r1 > 0) & (r3 == 0)]
    pr_ = pr_[(pr_[:, 0] <= lidc[0] - 3) & (pr_[:, 0] >= lidc[0] - 40)]
    paperc = np.median(pr_, 0) if len(pr_) > 200 else lidc + np.float32([-12, 2, 4])
    info['carta'] = [round(float(x), 1) for x in paperc]
    # (4.52) chiaro: basta essere un po' piu' rossiccio o giallo del coperchio. SCURO (ombra, filo del bordo): conta
    # come carta solo se e' giallo-bruno quasi come la carta (b* fino a 6 sotto); l'ombra grigia sopra il bordo alto
    # (CS_0531: L 200, b* 130-136 contro carta 146) resta fuori, come l'ombra verdina sotto
    dark = L_ < min(float(lidc[0]) - 15.0, float(paperc[0]) - 10.0)          # piu' scuro della carta stessa
    warm_b = (A_ >= lidc[1] + 1.5) | ((B_ >= lidc[2] + 3.5) & (A_ >= lidc[1] - 0.5))
    # (4.58) PENOMBRA: appena piu' scuro del coperchio e appena giallino e' l'ombra sotto il bordo (tra i denti di una
    # dentellata, in basso nella grezza): conta come carta solo se e' gialla almeno a meta' strada verso la carta
    pen_ = (L_ < float(lidc[0]) - 5.0) & (B_ < 0.5 * (float(lidc[2]) + float(paperc[2]))) & (A_ < lidc[1] + 2.5)
    warm_b &= ~pen_
    warm_d = (B_ >= max(float(lidc[2]) + 3.5, float(paperc[2]) - 6.0, 0.5 * (float(lidc[2]) + float(paperc[2])))) & (A_ >= lidc[1] - 0.5)   # (4.58) scuro: b* almeno a meta' tra coperchio e carta (l'ombra in basso fuori)
    paper = np.where(dark, warm_d, warm_b) & (outer > 0)
    paper |= inner > 0
    # la fascia appena dentro il bordo deve essere quasi tutta carta (se no non c'e' un bordo di carta chiaro)
    ring = (outer > 0) & (inner == 0)
    m3 = np.zeros((H, W), np.uint8); cv2.fillPoly(m3, [shrink(1.0 * mm)], 1)
    rin = ring & (m3 > 0)
    fr = float(paper[rin].mean()) if rin.any() else 0.0
    info['fascia_carta'] = round(fr, 2)
    if fr < 0.80: info['esito'] = 'bordo di carta non separato dal coperchio (%d%%)' % round(100 * fr); return None
    pm = paper.astype(np.uint8) * 255
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)); k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    kb = max(5, int(round(0.55 * mm)) | 1)
    kB = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kb, kb))
    pm = cv2.morphologyEx(pm, cv2.MORPH_OPEN, k3); pm = cv2.morphologyEx(pm, cv2.MORPH_CLOSE, k5); pm = cv2.morphologyEx(pm, cv2.MORPH_OPEN, kB)
    n_, lb, st, _ = cv2.connectedComponentsWithStats((pm > 0).astype(np.uint8), 8)
    if n_ < 2: info['esito'] = 'niente carta'; return None
    pm = (lb == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
    cs, _ = cv2.findContours(pm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    def gsm(x, sg):
        r_ = max(1, int(3 * sg)); g_ = np.exp(-0.5 * (np.arange(-r_, r_ + 1) / sg) ** 2); g_ /= g_.sum()
        return np.convolve(np.r_[x[-r_:], x, x[:r_]], g_, 'same')[r_:-r_]
    sg = 2.5 if dentelli else 10.0
    if LISCIO is not None: sg = 0.5 + (LISCIO / 100.0) ** 2 * 24.0
    cl = np.stack([gsm(c[:, 0], sg), gsm(c[:, 1], sg)], 1)
    # quanto fa i denti: scarto (con segno, lungo la normale) dal bordo lisciato su ~3 mm, lontano dagli angoli, e il
    # PASSO dei denti. Dentellate: scarto 0,13-0,18 mm, passo 2,9-3,5 mm; cartoncini e bordi consumati: scarto sotto
    # 0,09 mm e passo sotto 1,6 mm (granello, non denti); stampe lisce: 0,02 mm.
    big = np.stack([gsm(c[:, 0], 1.5 * mm), gsm(c[:, 1], 1.5 * mm)], 1)
    Tg = np.gradient(big, axis=0); Tg /= (np.linalg.norm(Tg, axis=1)[:, None] + 1e-9)
    dev = np.sum((c - big) * np.stack([Tg[:, 1], -Tg[:, 0]], 1), 1)
    Q = cv2.boxPoints(cv2.minAreaRect(c.astype(np.float32)))
    dq = np.min(np.linalg.norm(c[:, None, :] - Q[None, :, :], axis=2), axis=1)
    far = dq > 6 * mm
    d_ = dev[far] if far.sum() > 200 else dev
    sg_ = np.sign(d_ - np.mean(d_)); zc = int(np.sum(sg_[1:] != sg_[:-1]))
    info['contorno'] = {'punti': int(len(c)), 'trovati': 1.0, 'denti_mm': round(float(np.std(d_)) / mm, 3),
                        'passo_mm': round(len(d_) / max(1, zc) * 2 / mm, 2)}
    ar = float(cv2.contourArea(cl.astype(np.float32))); pa = float(prior[1][0] * prior[1][1])
    info['area'] = round(ar / max(1.0, pa), 3)
    if not (0.85 <= ar / max(1.0, pa) <= 1.08): info['esito'] = 'contorno fuori misura (%.2f)' % (ar / pa); return None
    # (5.34) MORSI: una stampa a denti SENZA bordo di carta (CS_0641) dove la foto arriva scura fino al filo non e' ne' gialla ne' chiara, e il
    # contorno ci entrava per millimetri. I denti veri stanno entro 2 mm dalla linea che li unisce: se li' dentro manca della foto scura
    # (un angolo strappato no: li' si vede il coperchio) questo contorno non va, e decide il motore di sempre
    cp = cv2.convexHull(cl.astype(np.float32)); fuori = np.zeros((H, W), np.uint8); cv2.fillPoly(fuori, [np.round(cp).astype(np.int32)], 1)
    ke = 2 * max(1, int(round(0.8 * mm))) + 1; fuori = cv2.erode(cv2.copyMakeBorder(fuori, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ke, ke)))[1:-1, 1:-1]
    cv2.fillPoly(fuori, [np.round(cl).astype(np.int32)], 0); fuori &= (L_ < float(lidc[0]) - 40.0).astype(np.uint8)
    n_, lb, st, _ = cv2.connectedComponentsWithStats(fuori, 8); info['morsi_mm2'] = round(float(st[1:, cv2.CC_STAT_AREA].max()) / mm ** 2, 1) if n_ > 1 else 0.0
    if info['morsi_mm2'] > MORSO_MM2: info['esito'] = 'il contorno entra nella foto (%.0f mm2)' % info['morsi_mm2']; return None
    return _contour_output(img, cl, dpi, info)


def _card_cut(img, dpi, prior, cut_area, info, piena=False):
    """(4.43) il cartoncino intero dalla stampa trovata dall'anteprima (prior, nella grezza): su ogni lato si cerca il
    filo vero della carta (la riga netta tra carta e coperchio) entro ~4 mm dal bordo trovato, punto per punto, e ci si
    passa una retta robusta. Serve un filo dritto e continuo su almeno tre lati, e tra il filo e la foto una fascia
    liscia (il cartoncino, senza disegni). -> (foto, alpha, angolo, tr) oppure None."""
    k = dpi / 600.0
    H, W = img.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 1.5 * k), cv2.COLOR_BGR2LAB).astype(np.float32)
    G = np.zeros((H, W), np.float32)
    for c, w in ((0, 1.0), (1, 1.5), (2, 2.0)):
        ch = lab[..., c]
        G += w * np.hypot(cv2.Sobel(ch, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(ch, cv2.CV_32F, 0, 1, ksize=3))
    box = cv2.boxPoints(prior).astype(np.float64)
    cen = box.mean(0)
    mm = dpi / 25.4
    # colore del coperchio (il giro esterno della grezza) e della carta (una fascia 5-8 mm dentro la stampa trovata)
    f_ = max(4, int(0.015 * min(H, W)))
    lidc = np.median(np.concatenate([lab[:f_].reshape(-1, 3), lab[-f_:].reshape(-1, 3), lab[:, :f_].reshape(-1, 3), lab[:, -f_:].reshape(-1, 3)]), 0)
    def shrinkb(d):
        hw = 0.5 * min(np.hypot(*(box[1] - box[0])), np.hypot(*(box[2] - box[1])))
        return cen + (box - cen) * (1 - d / hw)
    r1 = np.zeros((H, W), np.uint8); r2 = np.zeros((H, W), np.uint8)
    cv2.fillPoly(r1, [np.round(shrinkb(5 * mm)).astype(np.int32)], 1); cv2.fillPoly(r2, [np.round(shrinkb(8 * mm)).astype(np.int32)], 1)
    rg = (r1 > 0) & (r2 == 0)
    if rg.sum() < 500: info['esito'] = 'stampa troppo piccola'; return None
    cardc = np.median(lab[rg], 0)
    wv = np.float32([0.6, 1.5, 2.0])
    sep = float(np.linalg.norm((cardc - lidc) * wv))
    info['colori'] = {'coperchio': [round(float(x), 1) for x in lidc], 'carta': [round(float(x), 1) for x in cardc], 'distanza': round(sep, 1)}
    if sep < 3.0: info['esito'] = 'carta uguale al coperchio'; return None
    offs = np.arange(-10 * mm, 4 * mm + 0.01, 0.5)
    lines = []; rep = []
    for i in range(4):
        A, B = box[i], box[(i + 1) % 4]
        L = float(np.hypot(*(B - A))); u = (B - A) / L
        n = np.float64([u[1], -u[0]])
        if (0.5 * (A + B) - cen) @ n < 0: n = -n                         # normale verso fuori
        ts = np.linspace(0.1, 0.9, 60) * L
        P = A[None, None, :] + u[None, None, :] * ts[:, None, None] + n[None, None, :] * offs[None, :, None]
        mx = P[..., 0].astype(np.float32); my = P[..., 1].astype(np.float32)
        V = cv2.remap(lab, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        dc = np.linalg.norm((V - cardc) * wv, axis=2); dl = np.linalg.norm((V - lidc) * wv, axis=2)
        # il filo = dove, andando verso fuori, si ESCE dalla carta (prima uscita dopo un tratto di carta): fuori puo'
        # esserci l'ombra del cartoncino o il coperchio, tutti e due diversi dalla carta. Prima si prendeva l'ultimo
        # punto "piu' carta che coperchio": l'ombra finiva dentro il taglio (CS_0502, lato alto).
        dcs = _sm3(dc)
        dls = _sm3(dl)
        GP = np.abs(np.gradient(dcs, axis=1))                             # quanto cambia il colore lungo la normale
        thr = 0.5 * sep
        o = np.full(len(ts), np.nan); good = np.zeros(len(ts), bool)
        run = max(3, int(round(1.0 * mm / 0.5)))
        Ls = _sm3(V[..., 0])
        rl = max(3, int(round(0.5 * mm / 0.5))); r15 = int(round(1.5 * mm / 0.5))
        lo6 = int(np.searchsorted(offs, -6 * mm))
        for q in range(len(ts)):
            oq = _card_edge(dcs[q], dls[q], Ls[q], offs, thr, run, rl, r15, lo6)
            if oq is None: continue
            o[q] = oq
            good[q] = True
        if good.sum() < 15: rep.append('senza filo'); lines.append(None); continue
        # il filo VERO, punto per punto: un cartoncino puo' essere un po' curvo o tagliato a mano (CS_0502: lato alto
        # dritto a sinistra e che scende a destra). Si tolgono solo i punti isolati (mediana su 7) e si liscia appena.
        tg, og = ts[good], o[good]
        med = _v_medfilt(og, 7)
        keep = np.abs(og - med) <= 2.5 * k
        frac = float(keep.sum()) / len(ts)
        rep.append('%d%% sul filo' % round(100 * frac))
        if keep.sum() < 15 or frac < 0.4: lines.append(None); continue
        tg, og = tg[keep], og[keep]
        # il lato come curva dolce (cubica) sui punti misurati: segue un cartoncino storto o curvo, ma senza il
        # tremolio di +-1 px dei singoli punti (che con gli angoli faceva gradini). Agli angoli le tangenti della curva.
        c3 = np.polyfit(tg, og, 3 if len(tg) >= 20 else 1)
        info.setdefault('scarto', []).append(round(float(np.percentile(np.abs(og - np.polyval(c3, tg)), 90)), 2))
        og = _v_gauss(og, 1.5)
        q_ = max(4, len(tg) // 4)
        sa = float(np.polyfit(tg[:q_], og[:q_], 1)[0]); sb = float(np.polyfit(tg[-q_:], og[-q_:], 1)[0])
        # verso gli angoli il lato prosegue dritto dal primo/ultimo punto misurato, con la pendenza del suo capo
        c_a = np.array([sa, og[0] - sa * tg[0]]); c_b = np.array([sb, og[-1] - sb * tg[-1]])
        if frac < 0.85 or info['scarto'][-1] > 2.0:
            # filo misurato a tratti o ballerino (ombra leggera, CS_0504 lato destro): seguire i punti farebbe gradini.
            # Il lato si prende come retta robusta sui punti buoni (un cartoncino e' tagliato a macchina).
            c1 = np.polyfit(tg, og, 1)
            for _ in range(3):
                rr_ = np.abs(og - np.polyval(c1, tg)); g_ = rr_ <= max(1.5 * k, np.percentile(rr_, 60))
                if g_.sum() < 10: break
                c1 = np.polyfit(tg[g_], og[g_], 1)
            og = np.polyval(c1, tg); c_a = c1.copy(); c_b = c1.copy()
        lines.append(dict(A=A, u=u, n=n, L=L, t=tg, o=og, ca=c_a, cb=c_b, frac=frac))
    info['lati'] = rep
    okn = sum(1 for l in lines if l is not None)
    if okn < 3: info['esito'] = 'filo del cartoncino non trovato (%d lati)' % okn; return None
    lines0 = list(lines)
    for i in range(4):
        if lines[i] is not None: continue
        # lato senza filo: retta parallela all'opposto, alla stessa distanza dal centro
        A, B = box[i], box[(i + 1) % 4]; L = float(np.hypot(*(B - A))); u = (B - A) / L
        n = np.float64([u[1], -u[0]])
        if (0.5 * (A + B) - cen) @ n < 0: n = -n
        op = lines[(i + 2) % 4]
        P_ = op['A'][None, :] + op['u'][None, :] * op['t'][:, None] + op['n'][None, :] * op['o'][:, None]
        dj = float(np.median((P_ - cen) @ (-n)))
        o0 = dj - float((A - cen) @ n)
        lines[i] = dict(A=A, u=u, n=n, L=L, t=np.array([0.0, L]), o=np.array([o0, o0]), ca=np.array([0.0, o0]), cb=np.array([0.0, o0]))
    def line_pts(l, c):
        return (l['A'] + l['n'] * float(np.polyval(c, 0.0)), l['A'] + l['u'] * l['L'] + l['n'] * float(np.polyval(c, l['L'])))
    def inter(l1, l2):
        p, r_ = l1[0], l1[1] - l1[0]; q, s_ = l2[0], l2[1] - l2[0]
        den = r_[0] * s_[1] - r_[1] * s_[0]
        if abs(den) < 1e-9: return None
        t = ((q - p)[0] * s_[1] - (q - p)[1] * s_[0]) / den
        return p + t * r_
    # angoli: incrocio del capo finale di un lato con il capo iniziale del successivo
    Q = [inter(line_pts(lines[i - 1], lines[i - 1]['cb']), line_pts(lines[i], lines[i]['ca'])) for i in range(4)]
    if any(q is None for q in Q): info['esito'] = 'lati paralleli'; return None
    Q = np.array(Q)
    # contorno vero: angolo, punti del filo del lato, angolo, ...
    poly = []
    for i in range(4):
        l = lines[i]; poly.append(Q[i])
        P_ = l['A'][None, :] + l['u'][None, :] * l['t'][:, None] + l['n'][None, :] * l['o'][:, None]
        poly.extend(list(P_))
    poly = np.array(poly)
    # misure: il cartoncino deve essere la stampa trovata dall'anteprima (70-120%); se il taglio aveva gia' preso il
    # cartoncino (piena), il filo deve dare la stessa stampa (+-7%) con tutti e quattro i lati misurati davvero
    ar = float(cv2.contourArea(poly.astype(np.float32))); pa = float(prior[1][0] * prior[1][1])
    info['area'] = {'filo': round(ar / max(1.0, pa), 3), 'taglio': round(cut_area / max(1.0, ar), 3)}
    if not (0.7 * pa <= ar <= 1.2 * pa): info['esito'] = 'filo fuori misura'; return None
    if piena:
        if not (0.93 <= cut_area / max(1.0, ar) <= 1.07): info['esito'] = 'filo diverso dal taglio'; return None
        if any(l is None or l.get('frac', 1.0) < 0.85 for l in lines0): info['esito'] = 'un lato senza filo sicuro'; return None
        if max(info.get('scarto') or [0]) > 2.0: info['esito'] = 'un lato non segue una curva dolce (strappo, tacca)'; return None
    if any(l is None for l in lines0) and not piena:
        # un lato rifatto a specchio non e' misurato: niente lati inventati
        info['esito'] = 'un lato senza filo: resta il taglio di prima'; return None
    if True:
        # gli angoli devono essere carta: un angolo tondo, consumato o strappato (CS_0352, CS_0504) non si rifa' a
        # spigolo. Si guarda 0,4 mm dentro l'angolo, sulla bisettrice: se e' coperchio, resta il taglio di prima.
        cq_ = Q.mean(0)
        tests = []
        for i_, qv in enumerate(Q):
            dv = cq_ - qv; dv = dv / max(1e-6, np.hypot(*dv))
            tests.append(qv + dv * 0.4 * mm * 1.41)
            # anche 1 mm lungo i due lati, 0,25 mm dentro: un angolo appena smussato o tagliato in diagonale
            for nb in (Q[(i_ + 1) % 4], Q[i_ - 1]):
                ev = nb - qv; ev = ev / max(1e-6, np.hypot(*ev))
                tests.append(qv + ev * 1.0 * mm + dv * 0.25 * mm * 1.41)
        for px, py in tests:
            xi, yi = int(round(px)), int(round(py))
            if not (2 <= xi < W - 2 and 2 <= yi < H - 2): info['esito'] = 'angolo fuori'; return None
            cv_ = np.median(lab[yi - 2:yi + 3, xi - 2:xi + 3].reshape(-1, 3), 0)
            if float(np.linalg.norm((cv_ - lidc) * wv)) <= float(np.linalg.norm((cv_ - cardc) * wv)):      # e' coperchio
                info['esito'] = 'angolo non di carta (tondo o rotto): resta il taglio di prima'; info['angolo'] = [round(float(px)), round(float(py)), [round(float(x)) for x in cv_]]; return None
    # la fascia appena dentro il filo (2-6 mm) deve essere carta liscia: niente immagine
    m_in = np.zeros((H, W), np.uint8); m_in2 = np.zeros((H, W), np.uint8)
    cq = Q.mean(0)
    def shrink(d): return cq + (Q - cq) * (1 - d / (0.5 * min(np.hypot(*(Q[1] - Q[0])), np.hypot(*(Q[2] - Q[1])))))
    cv2.fillPoly(m_in, [np.round(shrink(2.0 / 25.4 * dpi)).astype(np.int32)], 1)
    cv2.fillPoly(m_in2, [np.round(shrink(6.0 / 25.4 * dpi)).astype(np.int32)], 1)
    ring = (m_in > 0) & (m_in2 == 0)
    if ring.sum() < 1000: info['esito'] = 'fascia troppo stretta'; return None
    Lr = lab[..., 0][ring]
    sd = float(np.std(Lr)); gr = float(np.median(G[ring]))
    info['fascia'] = {'std': round(sd, 1), 'grad': round(gr, 1)}
    if sd > 9.0: info['esito'] = 'fascia non liscia (immagine fino al bordo)'; return None
    # raddrizzata: lato lungo orizzontale o verticale come la stampa trovata
    e0 = Q[1] - Q[0]; e1 = Q[2] - Q[1]
    w_ = int(round(np.hypot(*e0))); h_ = int(round(np.hypot(*e1)))
    D = np.float64([[0, 0], [w_ - 1, 0], [w_ - 1, h_ - 1], [0, h_ - 1]])
    # il primo vertice in alto a sinistra: si ruota l'ordine perche' il lato 0 sia quello in alto
    best = min(range(4), key=lambda s: (Q[s][1] + Q[(s + 1) % 4][1]))
    Qo = np.roll(Q, -best, axis=0)
    e0 = Qo[1] - Qo[0]; e1 = Qo[2] - Qo[1]
    if e0[0] < 0: Qo = Qo[::-1]; Qo = np.roll(Qo, 1, axis=0); e0 = Qo[1] - Qo[0]; e1 = Qo[2] - Qo[1]
    w_ = int(round(np.hypot(*e0))); h_ = int(round(np.hypot(*e1)))
    D = np.float64([[0, 0], [w_ - 1, 0], [w_ - 1, h_ - 1], [0, h_ - 1]])
    Hm = cv2.getPerspectiveTransform(D.astype(np.float32), Qo.astype(np.float32))      # tela -> grezza
    out = cv2.warpPerspective(img, Hm, (w_, h_), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    # alpha: il contorno VERO del cartoncino (raggi ogni 2 px), portato nella tela, un filo dentro (0,6 px) come le
    # altre stampe. Se il contorno vero non si legge bene, il poligono dei lati.
    real = None
    try:
        real = _card_real(lab, poly, cardc, lidc, wv, sep, mm, info, Q)
    except Exception as e:
        info['contorno'] = 'errore: %s' % e
    src = real if real is not None else poly
    info['bordo'] = 'contorno vero' if real is not None else 'lati'
    Pc = cv2.perspectiveTransform(src.reshape(-1, 1, 2).astype(np.float64), np.linalg.inv(Hm)).reshape(-1, 2)
    # il bordo vero puo' uscire un poco dal rettangolo dei lati (un angolo che sporge, un lato che pancia): la tela si
    # allarga quanto serve, cosi' niente carta tagliata via
    mg = max(0.0, -Pc[:, 0].min(), -Pc[:, 1].min(), Pc[:, 0].max() - (w_ - 1), Pc[:, 1].max() - (h_ - 1))
    mg = int(math.ceil(min(mg, 3 * mm))) + (1 if mg > 0 else 0)
    if mg > 0:
        D2 = D + mg; w_ += 2 * mg; h_ += 2 * mg
        Hm = cv2.getPerspectiveTransform(D2.astype(np.float32), Qo.astype(np.float32))
        out = cv2.warpPerspective(img, Hm, (w_, h_), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
        Pc = cv2.perspectiveTransform(src.reshape(-1, 1, 2).astype(np.float64), np.linalg.inv(Hm)).reshape(-1, 2)
    cc_ = Pc.mean(0); Pc = Pc + (cc_ - Pc) * (0.6 / np.maximum(1.0, np.linalg.norm(cc_ - Pc, axis=1)))[:, None]
    al = np.zeros((h_, w_), np.uint8)
    cv2.fillPoly(al, [np.round(Pc * 16).astype(np.int32)], 255, lineType=cv2.LINE_AA, shift=4)
    ang = -math.degrees(math.atan2(e0[1], e0[0]))
    info['esito'] = 'cartoncino %.1f x %.1f mm' % (w_ / dpi * 25.4, h_ / dpi * 25.4)
    return out, al, ang, (Hm, 0.0, 0.0)


def _classify():
    v = LAST_CUT.get('vettore') or {}
    if LAST_CUT.get('_contrast'): c = 'fondo'
    elif LAST_CUT.get('istantanea') and LAST_CUT.get('mode') == 'materia': c = 'istantanea'
    elif v.get('taglio') == 'dritto':
        c = 'dritta-bordo' if (str(LAST_CUT.get('bianco', '')).startswith('si') or str(v.get('bordo', '')).startswith('bordo di carta')) else 'dritta'
    elif v.get('taglio') == 'dentellato': c = 'dentellata'
    elif v.get('taglio') == 'non dritto': c = 'forma'
    else: c = 'semplice'
    d = []
    # (5.01) il dettaglio arriva all'utente (scheda, laboratorio): in inglese, tradotto dall'app; le chiavi restano
    if isinstance(v.get('squadra'), float): d.append('out of square %.1f degrees' % abs(v['squadra']))
    if isinstance(v.get('quadro'), dict): d.append('exact rectangle' + (' (worn corners: %d)' % v['quadro']['angoli consumati'] if v['quadro'].get('angoli consumati') else ''))
    if str(v.get('bordo', '')).startswith('al vivo'): d.append('borderless')
    return {'codice': c, 'forzato': False, 'dettaglio': ' · '.join(d)}


def _box_crop(r):
    """RETTANGOLO: il rettangolo pieno e dritto dentro la carta gia' raddrizzata. Su ogni lato si entra fino a dove la
    carta c'e' per (quasi) tutto il lato: spariscono i cunei di una stampa fuori squadra, le onde e gli angoli consumati.
    Costa al massimo il millimetro di foto che sta in quei cunei. -> (foto, alpha tutta piena, angolo)"""
    out, al, ang = r
    A = al > 127; H, W = A.shape
    if A.mean() < 0.5: return r
    def trim(v):
        v = np.sort(v[int(len(v) * 0.04):int(len(v) * 0.96)].astype(np.float64))
        return int(math.ceil(v[int(len(v) * 0.985)])) + 1 if len(v) else 0
    t, b = trim(A.argmax(0)), trim(A[::-1].argmax(0)); l, rg = trim(A.argmax(1)), trim(A[:, ::-1].argmax(1))
    if t + b > 0.25 * H or l + rg > 0.25 * W:
        # ovale, tonda, strappata: un rettangolo DENTRO la carta ne butterebbe via troppa. Vale il rettangolo ATTORNO
        # alla sagoma, tutto pieno: negli angoli si vede il coperchio com'e' nella scansione.
        return out, np.full(al.shape, 255, np.uint8), ang
    out2 = np.ascontiguousarray(out[t:H - b, l:W - rg]); al2 = np.full(out2.shape[:2], 255, np.uint8)
    tr = LAST_CUT.get('_tr')
    if tr is not None: LAST_CUT['_tr'] = (tr[0], tr[1] + l, tr[2] + t)
    return out2, al2, ang


def _instant_carta(img, dpi, prior, info):
    """(5.32) IL TAGLIO DELLE ISTANTANEE. La carta e' un rettangolo di misure note: un angolo solo per i quattro lati, ogni lato
    dove finisce il colore della cornice, a frazioni di pixel; se da un lato l'ombra copre il bordo, vale la misura della carta dal
    lato opposto. Angoli tondi quanto quelli veri. Niente coperchio, niente ombra, niente carta persa.
    -> (out, al, ang, tr, formato) o None se la cornice non c'e' o i conti non tornano (allora vale il taglio di sempre)"""
    k = 1.0 if dpi <= 700 else 600.0 / dpi; dd = dpi * k; mm = dd / 25.4                                        # oltre 700 dpi le misure si prendono a 600
    I0 = img if k == 1.0 else cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    (cx, cy), (w, h), a0 = prior; cx, cy, w, h = ((cx + 0.5) * k - 0.5, (cy + 0.5) * k - 0.5, w * k, h * k); a0 = (a0 + 45.0) % 90.0 - 45.0
    if abs(((prior[2] + 45.0) // 90.0) % 2) > 0.5: w, h = h, w
    fm = [f for f in FORMATI_INSTANT if min(max(abs(w / mm - p), abs(h / mm - q)) for p, q in (f[1:3], f[2:0:-1])) <= max(2.2, f[5] + 1.0)]
    if not fm: return None
    fuo = 3.0 * mm; N_ = (int(w + 2 * fuo) + 2, int(h + 2 * fuo) + 2); c0 = ((N_[0] - 1) / 2.0, (N_[1] - 1) / 2.0)
    S = cv2.GaussianBlur(I0, (0, 0), max(0.6, dd / 420.0)).astype(np.float32); bordo = [float(v) for v in np.median(S[:4].reshape(-1, 3), 0)]
    def gira(a):
        M = cv2.getRotationMatrix2D((cx, cy), a, 1.0); M[:, 2] += (c0[0] - cx, c0[1] - cy)
        return cv2.warpAffine(S, M, N_, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=bordo), M
    dentro = 2.6 * mm; L = int(fuo + dentro)
    def fasce(I):
        """le quattro fasce attorno ai lati, viste da dentro verso fuori: [pezzi, distanza, colore]"""
        r = []
        for z in (I[:, :L][:, ::-1], I[:, -L:], I[:L][::-1].transpose(1, 0, 2), I[-L:].transpose(1, 0, 2)):
            m = int(fuo + 4.5 * mm); z = z[m:-m]; q = 24; n = len(z) // q
            if n < 2: return None
            r.append(z[:q * n].reshape(q, n, L, 3).mean(1))
        return r
    def nitidezza(I):
        r = fasce(I)
        return 0.0 if r is None else sum(min(60.0, float(np.sort(np.abs(np.gradient(z.mean(0), axis=0)).max(1))[-3:].sum())) for z in r)      # la media: con la carta storta il bordo si sfuma
    best = (-1.0, a0)
    for passo, giro in ((0.25, 5), (0.08, 3), (0.025, 3)):
        a1 = best[1]
        for j in range(-giro, giro + 1):
            v = nitidezza(gira(a1 + j * passo)[0])
            if v > best[0]: best = (v, a1 + j * passo)
    ang = best[1]; I, M = gira(ang); F = fasce(I)
    if F is None: return None
    col = np.float32([np.median(z[:, int(0.5 * mm):int(1.4 * mm)].reshape(-1, 3), 0) for z in F])               # il colore della cornice, lato per lato
    sp = np.float32([np.median(np.abs(z[:, int(0.5 * mm):int(1.4 * mm)] - q).max(2)) for z, q in zip(F, col)])
    cm = np.median(col, 0)
    tn = col - col.mean(1, keepdims=True); tn = np.abs(tn - np.median(tn, 0)).max(1)
    male = [i for i in range(4) if float(np.abs(col[i] - cm).max()) > 24 or float(tn[i]) > 8 or float(sp[i]) > 8]                      # li' un'altra stampa copre la carta: vale la misura
    if len(male) > 1: return None                                                                                # non e' una cornice di un colore solo
    info['cornice'] = True
    lati = []
    for n_, (z, q) in enumerate(zip(F, col)):
        if n_ in male: lati.append([]); continue
        P = np.median(z, 0); D = np.gradient(P, axis=0); g = np.sqrt((D ** 2).sum(1)); base = float(np.median(g[:int(1.6 * mm)])) + 0.02
        n0 = 1.4826 * float(np.median(np.abs(g[:int(1.6 * mm)] - base))) + 0.02; c_ = []
        for i in range(max(2, int(0.9 * mm)), L - 2):
            if g[i] < g[i - 1] or g[i] < g[i + 1] or g[i] < base + max(6 * n0, 0.10): continue
            u = D[i] / max(1e-6, float(g[i])); co = float(((np.gradient(z, axis=1)[:, max(0, i - 3):i + 4] @ u).max(1) > 0.3 * g[i]).mean())
            if co < 0.7: continue
            den = float(g[i - 1] - 2 * g[i] + g[i + 1]); sub = 0.5 * float(g[i - 1] - g[i + 1]) / den if abs(den) > 1e-6 else 0.0
            prima = float(np.abs(np.median(P[max(0, i - int(0.9 * mm)):max(1, i - int(0.3 * mm))], 0) - q).max())      # appena dentro c'e' ancora la carta?
            c_.append((i + float(np.clip(sub, -0.6, 0.6)) + 0.5, float(g[i]), prima))
        lati.append(c_)
    Wn, Hn = N_
    def pos(lato, d):                                                        # distanza dentro la fascia -> coordinata
        return {0: L - d, 1: Wn - L + d, 2: L - d, 3: Hn - L + d}[lato] - 0.5
    def coppia(l1, l2, lun, tol):
        """i due bordi opposti che tornano con la misura della carta: il primo che si incontra uscendo dalla cornice costa meno"""
        A = [(pos(l1, c[0]), i, c) for i, c in enumerate(lati[l1])]; B = [(pos(l2, c[0]), i, c) for i, c in enumerate(lati[l2])]; o = []
        costo = lambda c, i: 0.9 * i + min(2.0, c[2] / 6.0) + (0.5 if c[1] < 0.35 else 0.0)
        for x1, i, c in A:
            for x2, j, e in B:
                sc = abs(x2 - x1 - lun * mm) / mm
                if sc <= tol + 0.35: o.append(((sc / max(0.3, tol * 0.6)) ** 2 + costo(c, i) + costo(e, j), x1, x2, 2))
        for x1, i, c in A: o.append((3.4 + costo(c, i), x1, x1 + lun * mm, 1))
        for x2, j, e in B: o.append((3.4 + costo(e, j), x2 - lun * mm, x2, 1))
        return min(o) if o else None
    scelta = None
    for f in fm:
        for W_, H_ in {(f[1], f[2]), (f[2], f[1])}:
            if max(abs(w / mm - W_), abs(h / mm - H_)) > max(2.2, f[5] + 1.0): continue
            X, Y = coppia(0, 1, W_, f[5]), coppia(2, 3, H_, f[5])
            if X is None or Y is None: continue
            v = X[0] + Y[0]
            if scelta is None or v < scelta[0] - 1e-6: scelta = (v, X, Y, f)
    if scelta is None or scelta[0] > 7.5 or (scelta[1][3] + scelta[2][3] < 3): info['esito'] = 'instant: sides not sure'; return None
    _, X, Y, f = scelta; rit = 0.025 * mm                                    # un filo dentro: mai una riga di coperchio
    x1, x2, y1, y2 = X[1] + rit, X[2] - rit, Y[1] + rit, Y[2] - rit
    lid = np.median(np.concatenate([z[:, -max(2, int(0.5 * mm)):].reshape(-1, 3) for z in F]), 0)
    raggi = []                                                               # quanto sono tondi gli angoli: sulla diagonale, dove comincia la carta
    ds = np.arange(0, 1.6 * mm, 0.5)
    for ax, ay, sx, sy in ((x1, y1, 1, 1), (x2, y1, -1, 1), (x2, y2, -1, -1), (x1, y2, 1, -1)):
        r_ = []
        for o in (-0.12 * mm, 0.0, 0.12 * mm):
            px = (ax + sx * (ds * 0.7071 + o)).astype(np.float32)[None]; py = (ay + sy * (ds * 0.7071 - o)).astype(np.float32)[None]
            r_.append(cv2.remap(I, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0])
        z = np.mean(r_, 0); dc = np.abs(z - cm).max(1); fu = float(np.abs(z[0] - cm).max())
        if fu < 4: continue
        j = np.where(dc < 0.5 * fu)[0]
        if len(j): raggi.append(float(ds[j[0]]) / 0.4142)
    rg = float(np.clip(np.median(raggi), 0.0, 3.0 * mm)) if len(raggi) >= 2 else 0.8 * mm
    P4 = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]]); pts = []
    if rg < 0.15 * mm: pts = [tuple(p) for p in P4]
    else:
        for i in range(4):
            p, u, v = P4[i], P4[i - 1], P4[(i + 1) % 4]; ua = (u - p) / np.linalg.norm(u - p); ub = (v - p) / np.linalg.norm(v - p); c_ = p + (ua + ub) * rg
            for t in np.linspace(0, np.pi / 2, 13): pts.append(c_ - ub * rg * np.cos(t) - ua * rg * np.sin(t))
    Mi = cv2.invertAffineTransform(M); pts = (np.array(pts) @ Mi[:, :2].T + Mi[:, 2] + 0.5) / k - 0.5
    lim = np.array([img.shape[1] - 1, img.shape[0] - 1], np.float64)          # carta sul bordo del vetro: si taglia li', se manca solo un filo
    if max(float(-pts.min()), float((pts - lim).max())) > 2.5 * dpi / 25.4: info['esito'] = 'esce dalla scansione'; return None
    pts = np.clip(pts, 0, lim)
    res = _contour_output(img, pts, dpi, info)
    info.update(esito='instant photo: the whole frame, on the edge of the paper · %s' % f[0], lati_visti=X[3] + Y[3], raggio_mm=round(rg / mm, 2))
    return res + (f,)


def _instant_cut(img, dpi, prior, bg_lab, contrast):
    """(5.32) INSTANT acceso: se il riquadro ha le misure di un'istantanea e la cornice c'e' davvero, taglio preciso sulla
    carta intera (_instant_carta). Tutto il resto, e ogni dubbio, passa dal taglio di sempre."""
    if prior is not None and img.ndim == 3:
        info = {}
        try: pf = _instant_carta(img, dpi, prior, info)
        except (cv2.error, ValueError, IndexError, np.linalg.LinAlgError): pf = None
        if pf is not None:
            LAST_CUT.clear()
            LAST_CUT.update(mode='bordo', _tr=pf[3], bordo=info, vettore={'taglio': 'istantanea', 'esito': info.get('esito'), 'bolla': round(float(pf[2]), 2)},
                            tipo={'codice': 'istantanea', 'dettaglio': pf[4][0]})
            return pf[:3]
        res = straighten_and_cut(img, dpi, prior, bg_lab, contrast); mm = dpi / 25.4; f = instant_nome(prior[1][0] / mm, prior[1][1] / mm, 1.6)
        if info.get('cornice') and f and max(abs(u / mm - v) for u, v in zip(_dims(res[1]), sorted(f[1:3]))) > 2.5:
            lim = np.array([img.shape[1] - 1, img.shape[0] - 1], np.float64)  # la cornice c'e' ma i lati non sono sicuri: meglio il riquadro intero che una cornice persa
            i2 = {}; out = _contour_output(img, np.clip(cv2.boxPoints(prior).astype(np.float64), 0, lim), dpi, i2); LAST_CUT.clear()
            LAST_CUT.update(mode='bordo', _tr=out[3], bordo=dict(i2, esito='instant photo: sides not sure, the whole box is kept'),
                            vettore={'taglio': 'istantanea', 'esito': 'riquadro intero', 'bolla': round(float(out[2]), 2)}, tipo={'codice': 'istantanea', 'dettaglio': f[0]})
            return out[:3]
        return res
    return straighten_and_cut(img, dpi, prior, bg_lab, contrast)


def straighten_and_cut(img, dpi, prior=None, bg_lab=None, contrast=None, tipo=None):
    """Raddrizza e scontorna una stampa. Ad alta risoluzione (scansioni oltre 1200 dpi, fino al massimo dello scanner)
    la forma si trova su una copia a 1200 dpi, dove tutte le regole del bordo sono state provate, e la foto finale si
    ricava con UNA sola trasformazione dalla scansione piena: stesso taglio a qualsiasi dpi, memoria e tempi sotto
    controllo (prima: tutto a piena risoluzione, gia' a 2400 dpi una 10x15 sono 130 milioni di pixel per ogni passaggio)."""
    if tipo == 'instant': return _instant_cut(img, dpi, prior, bg_lab, contrast)          # (5.32) il tasto INSTANT
    if tipo in TIPI_FORZABILI and tipo != 'rettangolo' and img.ndim == 3: return _scelta_cut(img, dpi, prior, bg_lab, contrast, tipo)
    if tipo is None and MEMO_OK and CUTAT_MEMO: return _taglio_auto(img, dpi, prior, bg_lab, contrast)[0]      # il laboratorio: AUTO appena fatto serve al confronto
    return _taglio(img, dpi, prior, bg_lab, contrast, tipo)


# (5.33) L'ULTIMO TAGLIO DI AUTO, tenuto da parte: un tipo scelto a mano si confronta con AUTO (_scelta_cut), e chi prova un tipo
# dopo l'altro sulla stessa foto rifaceva AUTO ogni volta (0,6 s -> 14 s su una stampa vera). La chiave e' tutto quello che il
# motore legge: i pixel della grezza, gli argomenti e le regolazioni del laboratorio. Uno solo, e nel processo principale solo se piccolo.
_AUTO1 = [None, None]


def _taglio_auto(img, dpi, prior, bg_lab, contrast):
    """-> (taglio di AUTO, il suo LAST_CUT); LAST_CUT resta quello di AUTO, come dopo _taglio"""
    key = None
    if img.ndim == 3:
        try: key = _cutat_key(img, dpi, prior, bg_lab, contrast) + repr([globals()[v] for v in TUNE_FASI.values()] + [LISCIO, VECTOR_DPI])
        except Exception: key = None
    k0, v = _AUTO1
    if key is not None and k0 == key:
        r, lc = _deep(v); LAST_CUT.clear(); LAST_CUT.update(lc); return r, _deep(lc)
    _AUTO1[:] = None, None; v = k0 = None                                     # quello vecchio libera la memoria prima di cominciare
    r = _taglio(img, dpi, prior, bg_lab, contrast); lc = dict(LAST_CUT)
    if key is not None and r[0] is not None and r[1] is not None and r[0].nbytes + r[1].nbytes <= (300 if MEMO_OK else 48) << 20: _AUTO1[:] = key, _deep((r, lc))
    return r, lc


# ------------------------------------------------------------------ (5.33) SCELTO A MANO: MAI PEGGIO DI AUTO
# Una ricetta scelta a mano puo' non essere adatta alla foto: allora il suo taglio perde carta (il cielo chiaro, il
# cartoncino, il bordo dentellato: quello che ha il colore del coperchio). Il suo taglio si confronta con quello di AUTO sulla
# grezza, e di ogni parte che lascia fuori si guarda il lato che AUTO aveva trovato: se li' c'e' un bordo vero (il colore
# cambia di colpo attraversandolo) quella parte e' CARTA; se di qua e di la' e' uguale era coperchio, e toglierlo e' giusto (i
# triangoli accanto alla patta di una busta). Misurato su 28 grezze vere: carta = bordo visto su almeno il 92% del lato,
# coperchio = sul 3%; le parti perse sono almeno il 7,8% del taglio, le differenze innocue al massimo il 3%.
SCELTA_PERSA = 0.03       # quota del taglio di AUTO: una ricetta che perde piu' carta di cosi' non vale
SCELTA_SALTO = 4.0        # dE (colore doppio): da tanto in su, attraversando il lato, c'e' un bordo (coperchio 0,7-1,5; carta >= 11)
SCELTA_CARTA = 0.5        # il bordo si vede su almeno tanto del lato: e' carta
SCELTA_COPERCHIO = 0.2    # il bordo si vede su meno di tanto del lato: e' coperchio (in mezzo: non si sa)
FORMA_COPERCHIO = 0.03    # FOLLOW EDGE: se nel taglio resta piu' coperchio di cosi', vale il contorno dell'oggetto
FORMA_FUORI = 0.10        # ...e anche se l'oggetto ha piu' carta di cosi' fuori dal taglio (ombre e filo del bordo: al massimo 3,3%)
RAGGIO_MIN = 1.2          # mm: sotto, un angolo e' solo consumato (misurati: 0,2-0,8), non tondo (cartoncini tondi veri: 4,9-7,5; carte da gioco 3)
BORDO_LATI = 3            # lati con una fascia di carta chiara e liscia che fanno un bordo bianco


def _su_grezza(img, al, tr, s):
    """la sagoma di un taglio riportata sulla grezza rimpicciolita di s"""
    W, H = max(8, int(round(img.shape[1] * s))), max(8, int(round(img.shape[0] * s)))
    S = np.array([[W / img.shape[1], 0, 0.5 * W / img.shape[1] - 0.5], [0, H / img.shape[0], 0.5 * H / img.shape[0] - 0.5], [0, 0, 1]])
    return cv2.warpPerspective(al, S @ _canvas_H(tr), (W, H), flags=cv2.INTER_LINEAR) > 127


def _parti_perse(img, dpi, rif, al, tr):
    """cosa lascia fuori il taglio (al, tr) di quello che tiene il taglio rif = (alfa, tr), sulla grezza a 150 dpi ->
    {'carta', 'dubbio', 'coperchio', 'in_piu'} in quote dell'area di rif (in_piu: roba non del colore del coperchio), o None"""
    if tr is None or rif[1] is None: return None
    try: return _parti_perse_run(img, dpi, rif, al, tr)
    except (cv2.error, ValueError, IndexError, np.linalg.LinAlgError): return None


def _parti_perse_run(img, dpi, rif, al, tr):
    s = min(1.0, 150.0 / dpi); mm = dpi * s / 25.4
    A = _su_grezza(img, rif[0], rif[1], s); C = _su_grezza(img, al, tr, s); area = float(A.sum())
    if area < 100: return None
    H, W = A.shape
    S = cv2.cvtColor(cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB).astype(np.float32)
    S = cv2.GaussianBlur(S, (0, 0), 0.7); S[..., 1:] *= 2                    # la luce conta una volta, il colore due
    b = max(3, int(1.5 * mm)); lid = np.median(np.concatenate([z.reshape(-1, 3) for z in (S[:b], S[-b:], S[:, :b], S[:, -b:])]), 0)
    o = {'carta': 0.0, 'dubbio': 0.0, 'coperchio': 0.0, 'in_piu': float((C & ~A & (np.sqrt(((S - lid) ** 2).sum(-1)) > 8)).sum()) / area}
    F = (A & ~C).astype(np.uint8)
    if F.sum() < 0.005 * area: return o
    # il lato di AUTO, appena lisciato, e quanto cambia il colore attraversandolo (da 1,5 mm dentro a 1,5 mm fuori, mediato su 3 mm di lato)
    cs, _ = cv2.findContours(A.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    if len(c) < 60: return None
    sg = max(1.0, 0.7 * mm); c = np.stack([_gs_closed(c[:, 0], sg), _gs_closed(c[:, 1], sg)], 1)
    t = np.roll(c, -2, 0) - np.roll(c, 2, 0); n = np.stack([t[:, 1], -t[:, 0]], 1) / (np.hypot(*t.T)[:, None] + 1e-9)
    d = np.arange(-1.5 * mm, 1.5 * mm + 0.5); X = (c[:, None] + n[:, None] * d[None, :, None]).astype(np.float32)
    V = cv2.remap(S, X[..., 0], X[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    k = min(len(c) - 1, 2 * int(round(1.5 * mm)) + 1) | 1; V = cv2.blur(np.concatenate([V[-k:], V, V[:k]]), (1, k))[k:-k]
    salto = np.sqrt((np.ptp(V, axis=1) ** 2).sum(-1)) > SCELTA_SALTO
    q = np.round(c).astype(int); q = q[:, 1].clip(0, H - 1), q[:, 0].clip(0, W - 1)
    # parte per parte (staccate dai fili sottili lungo i lati): quanto del suo lato ha un bordo vero
    r = max(1, int(round(0.5 * mm))); E = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)); G = cv2.morphologyEx(F, cv2.MORPH_OPEN, E)
    m_, lb, st, _ = cv2.connectedComponentsWithStats(G, 8); resto = float(F.sum()) - float(G.sum())
    for i in range(1, m_):
        a = float(st[i, 4])
        if a < 0.002 * area: resto += a; continue
        v = cv2.dilate((lb == i).astype(np.uint8), np.ones((2 * r + 3, 2 * r + 3), np.uint8))[q] > 0
        p = float(salto[v].mean()) if v.sum() >= 5 else 0.35
        o['carta' if p >= SCELTA_CARTA else 'coperchio' if p <= SCELTA_COPERCHIO else 'dubbio'] += a / area
        o.setdefault('parti', []).append([round(100 * a / area, 1), round(p, 2)])
    if o['carta'] + o['dubbio'] >= o['coperchio']: o['carta'] += resto / area    # i fili seguono la parte piu' grande
    else: o['coperchio'] += resto / area
    return o


def _ha_bordo_bianco(img, al, dpi):
    """c'e' un bordo di carta chiaro? Da 1,2 a 2,2 mm dentro il taglio, su almeno tre lati, la fascia e' chiara e di un colore
    solo. Le stampe al vivo provate ne hanno al massimo una (il cielo); i bordi veri, anche dentellati, almeno tre"""
    mm = dpi / 25.4; s = min(1.0, 150.0 / dpi)
    I = cv2.cvtColor(cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB).astype(np.float32); m = mm * s; n = 0
    for z in (I, I[::-1], I.transpose(1, 0, 2), I[:, ::-1].transpose(1, 0, 2)):
        w = z.shape[1]; z = z[int(1.2 * m):int(2.2 * m) + 1, int(0.1 * w):int(0.9 * w)].reshape(-1, 3)
        if not len(z): return False
        q = np.median(z, 0); n += bool(q[0] >= 200 and (np.sqrt(((z - q) ** 2 * [1, 4, 4]).sum(-1)) < 22).mean() >= 0.7)
    return n >= BORDO_LATI


NON_TROVATO = {'dritta': 'straight sides not found', 'dentellata': 'teeth not found', 'cartoncino': 'card mount not found', 'istantanea': 'instant frame not found',
               'bordo': 'white border not found', 'forma': 'irregular edge not found', 'poligono': 'polygon not used', 'ovale': 'oval edge not found', 'stondata': 'round corners not found'}


def _scelta_cut(img, dpi, prior, bg_lab, contrast, tipo):
    """(5.33) il taglio di un tipo scelto a mano: la sua ricetta, ma mai peggio di AUTO e sempre dicendo la verita'. 'riuscito'
    e' vero solo se si e' fatto quello che si e' chiesto; se la ricetta perde carta che AUTO tiene, resta il taglio di AUTO."""
    global CUTAT_MEMO, _CUTAT, _VF
    memo = CUTAT_MEMO; CUTAT_MEMO = True                                     # la parte lunga del motore serve due volte: si fa una volta
    auto = []
    def fai_auto():
        if not auto:
            auto.extend(_taglio_auto(img, dpi, prior, bg_lab, contrast))
        return auto[0], dict(auto[1].get('tipo') or {})
    def segna(**k): LAST_CUT['tipo'] = dict(LAST_CUT.get('tipo') or {}, forzato=True, chiesto=tipo, **k)
    def come_auto(perche, conto=None):
        r, tp = fai_auto(); LAST_CUT.clear(); LAST_CUT.update(auto[1]); LAST_CUT['tipo'] = tp
        if conto: LAST_CUT['scelta'] = conto
        if tipo == 'dritta' and str(tp.get('codice')).startswith('dritta'): segna(riuscito=True); return r     # AUTO ha gia' i lati dritti, sulla carta intera
        segna(riuscito=False, dettaglio='%s%s: cut as auto' % (NON_TROVATO[tipo], ' (%s)' % perche if perche else '')); return r
    try:
        if tipo == 'istantanea':                                              # la stessa ricetta del tasto INSTANT: le misure vere delle istantanee
            r = _instant_cut(img, dpi, prior, bg_lab, contrast); v = LAST_CUT.get('vettore') or {}
            if LAST_CUT.get('mode') == 'bordo' and v.get('taglio') == 'istantanea':
                intero = v.get('esito') == 'riquadro intero'
                if intero:                                                    # una cornice larga almeno 4 mm per lato: se AUTO e' quasi grande come il riquadro non l'ha persa, e non lascia coperchio
                    lc = dict(LAST_CUT); ra = fai_auto()[0]
                    if all(x - y <= 3.0 * dpi / 25.4 for x, y in zip(_dims(r[1]), _dims(ra[1]))): return come_auto('')
                    LAST_CUT.clear(); LAST_CUT.update(lc)
                segna(riuscito=not intero, **({'dettaglio': 'instant photo: sides not sure, the whole box is kept'} if intero else {})); return r
            segna(riuscito=False, dettaglio='instant frame not found: cut as auto'); return r
        r = _taglio(img, dpi, prior, bg_lab, contrast, tipo); lc = dict(LAST_CUT); tp = dict(lc.get('tipo') or {}); ok = bool(tp.get('riuscito')); rip = bool(tp.get('ripiego'))
        if tipo == 'pezzi': return r
        if tipo == 'stondata' and ok and lc['forma_chiesta']['raggio_mm'] < RAGGIO_MIN:
            rg = lc['forma_chiesta']['raggio_mm']; r = lc = None
            r = _scelta_cut(img, dpi, prior, bg_lab, contrast, 'dritta'); t2 = LAST_CUT['tipo']; come = 'cut with straight sides'
            if not t2['riuscito'] or t2.get('ripiego'): r = come_auto(''); come = 'cut as auto'      # il ripiego sul contorno e' piu' largo della carta
            segna(riuscito=False, dettaglio='corners not round (%.1f mm radius): %s' % (rg, come)); return r
        if tipo == 'bordo' and ok and not rip:
            if not _ha_bordo_bianco(r[0], r[1], dpi): segna(codice='dritta', riuscito=False, dettaglio='no white border on this print: straight sides on the edge of the paper')
            return r
        if ok and not rip and tipo in ('ovale', 'stondata', 'cartoncino'): return r
        if tipo == 'dentellata' and ok and not rip:
            ct = (lc.get('dentellato') or {}).get('contorno') or {}
            if ct.get('denti_mm', 0) >= DECKLE_MIN_MM and ct.get('passo_mm', 0) >= DECKLE_MIN_PASSO: return r
            if fai_auto()[1].get('codice') != 'dentellata': tp.update(codice='forma', riuscito=False, dettaglio='no teeth found (%.2f mm): the edge of the paper followed closely' % ct.get('denti_mm', 0))
        elif not ok and not rip:                                              # la ricetta non ha trovato niente di suo: allora e' AUTO, e si dice
            if tipo not in ('ovale', 'stondata', 'poligono'):
                m_ = re.match(r'white border not found \((.*)\): cut as auto$', tp.get('dettaglio', '')); return come_auto(m_.group(1) if m_ else '')
        ra, ta = fai_auto(); al, tr = r[1], lc.get('_tr'); tra = auto[1].get('_tr')
        pp = _parti_perse(img, dpi, (ra[1], tra), al, tr)
        if pp is None: perde = float((al > 127).sum()) < (1 - SCELTA_PERSA) * float((ra[1] > 127).sum()); dubbio = 0.0      # niente legame con la grezza: contano le aree
        else:
            dubbio = pp['dubbio']; via = pp['carta'] + (0.0 if tipo == 'poligono' else dubbio); perde = via > SCELTA_PERSA and via > pp['in_piu']
        if perde:
            m_ = None if ok else re.match(r'.*? not found \((.*)\): edge followed', tp.get('dettaglio', ''))
            perche = m_.group(1) if m_ else 'the cut would lose paper'
            return come_auto(perche, pp)
        if tipo == 'poligono' and ok and dubbio > SCELTA_PERSA:
            tp['dettaglio'] += ' · check it: %d%% of the automatic cut is left out' % round(100 * (dubbio + pp['carta']))
        if tipo == 'forma' and ok and tr is not None:                         # coperchio rimasto accanto alla carta (la patta di una busta): il contorno vero dell'oggetto
            si = {}
            try: sc = _shape_cut(img, dpi, si, forma='bordo')
            except (cv2.error, ValueError, IndexError, np.linalg.LinAlgError): sc = None
            p2 = _parti_perse(img, dpi, (al, tr), sc[1], sc[3]) if sc is not None else None
            fuori = p2 is not None and p2['in_piu'] > FORMA_FUORI             # carta rimasta fuori dal taglio (un lembo della scatola aperta, CS_0697)
            if p2 is not None and (p2['coperchio'] > FORMA_COPERCHIO and p2['carta'] + p2['dubbio'] < 0.01 or fuori and p2['carta'] + p2['dubbio'] < SCELTA_PERSA):
                LAST_CUT.clear(); LAST_CUT.update(mode='poligono', _tr=sc[3], ripiego=si, scelta=p2, vettore={'taglio': 'non dritto', 'esito': si.get('esito')},
                                                  tipo={'codice': 'forma', 'dettaglio': '%s: the outline of the object followed closely' % ('the first cut was inside the paper' if fuori else 'the lid beside the paper left out')})
                segna(riuscito=True); return sc[:3]
            if fuori: tp.update(riuscito=False, dettaglio='some paper is outside this cut')       # piu' pezzi: ne' questo ne' il contorno li prendono tutti
            if p2 is not None: pp = dict(pp or {}, contorno=p2)
        LAST_CUT.clear(); LAST_CUT.update(lc); LAST_CUT['tipo'] = tp
        if pp: LAST_CUT['scelta'] = pp
        return r
    finally:
        CUTAT_MEMO = memo
        if not memo:
            with _CUTAT_LOCK: _CUTAT = None; _VF = None


def _taglio(img, dpi, prior=None, bg_lab=None, contrast=None, tipo=None):
    """il motore: tipo None = decide lui (AUTO); un tipo di TIPI_FORZABILI = quella ricetta e basta (le regole di una scelta
    fatta a mano stanno in _scelta_cut)"""
    global FORCE
    FORCE = tipo if tipo in TIPI_FORZABILI else None
    try:
        # (3.58) anche a 600 dpi una stampa grande (18x24) sono 27 milioni di pixel: lo scontorno pieno chiedeva 8 GB e
        # 2 minuti. Sopra WORK_MP_MAX la forma si trova su una copia ridotta e si applica con UNA trasformazione.
        wd = float(WORK_DPI_MAX)
        px = float(img.shape[0] * img.shape[1])
        if px > WORK_MP_MAX: wd = min(wd, dpi * (WORK_MP_MAX / px) ** 0.5)
        r = None
        # (4.53) PEZZI STRAPPATI: chiesto a mano (scelta 'cut: torn pieces' o tipo nel laboratorio)
        if FORCE == 'pezzi' and img.ndim == 3:
            pi_ = {}
            try: pz = _pieces_cut(img, dpi, pi_)
            except Exception as e: pz = None; pi_['errore'] = str(e)
            LAST_CUT.clear()
            if pz is not None:
                LAST_CUT.update(mode='pezzi', _tr=pz[3], pezzi=pi_, vettore={'taglio': 'pezzi strappati', 'esito': pi_.get('esito')},
                                tipo={'codice': 'pezzi', 'forzato': True, 'chiesto': 'pezzi', 'riuscito': True,
                                      'dettaglio': 'one piece, not torn apart: kept where it lies' if pi_.get('pezzi') == 1 else '%d torn pieces, kept where they lie' % pi_.get('pezzi', 0)})
                return pz[:3]
            h_, w_ = img.shape[:2]                          # niente pezzi: si tiene il riquadro com'e', non s'inventa
            LAST_CUT.update(mode='intera', _tr=(np.eye(3), 0.0, 0.0), pezzi=pi_, vettore={'taglio': 'intera', 'esito': pi_.get('esito')},
                            tipo={'codice': 'pezzi', 'forzato': True, 'chiesto': 'pezzi', 'riuscito': False,
                                  'dettaglio': 'no pieces found: the whole box is kept'})
            return img.copy(), np.full((h_, w_), 255, np.uint8), 0.0
        # (5.09) POLIGONO chiesto: il contorno vero dell'oggetto a tratti dritti, angoli vivi (buste, biglietti)
        if FORCE == 'poligono' and img.ndim == 3:
            si_ = {}
            try: sc_ = _shape_cut(img, dpi, si_)
            except Exception as e: sc_ = None; si_['esito'] = 'error: %s' % e
            LAST_CUT.clear()
            if sc_ is not None:
                LAST_CUT.update(mode='poligono', _tr=sc_[3], poligono=si_, vettore={'taglio': 'poligono', 'esito': si_.get('esito')},
                                tipo={'codice': 'poligono', 'forzato': True, 'chiesto': 'poligono', 'riuscito': True,
                                      'dettaglio': 'outline with straight sides and sharp corners (%d corners)' % si_.get('vertici', 0)})
                return sc_[:3]
            LAST_CUT['poligono'] = si_; FORCE = 'forma'          # sagoma non trovata: il contorno seguito del motore
            poligono_fallito = si_.get('esito') or 'not found'
        else:
            poligono_fallito = None
        # (5.33) OVALE / STONDATA chieste: la forma pulita sul bordo vero; se il bordo non la conferma, il contorno seguito
        forma_fallita = None
        if FORCE in ('ovale', 'stondata'):
            oi_ = {}; ch_ = FORCE
            try: ov_ = _forma_cut(img, dpi, prior, oi_, ch_)
            except (cv2.error, ValueError, IndexError, np.linalg.LinAlgError) as e: ov_ = None; oi_['esito'] = 'error: %s' % e
            LAST_CUT.clear()
            if ov_ is not None:
                det = ('straight sides and four equal round corners (%.1f mm radius)' % oi_['raggio_mm'] if ch_ == 'stondata' else
                       'clean circle on the real edge (%.1f mm)' % oi_['assi_mm'][0] if oi_['tonda'] else 'clean oval on the real edge (%.1f x %.1f mm)' % tuple(oi_['assi_mm']))
                LAST_CUT.update(mode=ch_, _tr=ov_[3], forma_chiesta=oi_, vettore={'taglio': ch_, 'esito': oi_['esito'], 'bolla': round(float(ov_[2]), 2)},
                                tipo={'codice': ch_, 'forzato': True, 'chiesto': ch_, 'riuscito': True, 'dettaglio': det})
                return ov_[:3]
            forma_fallita = (ch_, oi_.get('esito') or 'not found'); FORCE = 'forma'
        # (4.78) BORDO BIANCO chiesto: la carta intera col suo bordo bianco, lati dritti. Se non si trova, si taglia come
        # AUTO e la scheda e il laboratorio lo dicono (prima una forma chiesta che non trovava niente tagliava in silenzio)
        bordo_fallito = None
        if FORCE == 'bordo' and img.ndim == 3:
            wi = {}
            try: wb = _white_border_cut(img, dpi, prior, wi)
            except Exception as e: wb = None; wi['esito'] = 'error: %s' % e
            if wb is not None:
                LAST_CUT.clear()
                LAST_CUT.update(mode='bordo', _tr=wb[3], bordo=wi,
                                vettore={'taglio': 'bordo', 'esito': wi.get('esito'), 'bolla': round(float(wb[2]), 2)},
                                tipo={'codice': 'dritta-bordo', 'forzato': True, 'chiesto': 'bordo', 'riuscito': True,
                                      'dettaglio': 'white border kept whole'})
                return wb[:3]
            bordo_fallito = wi.get('esito') or 'not found'
            # (5.09) scelto a mano: non si taglia come AUTO. Il rettangolo dritto sul contorno vero dell'oggetto
            ri_ = {}
            try: rp_ = _shape_cut(img, dpi, ri_, forma='rettangolo')
            except Exception as e: rp_ = None; ri_['esito'] = 'error: %s' % e
            if rp_ is not None:
                LAST_CUT.clear()
                LAST_CUT.update(mode='poligono', _tr=rp_[3], bordo=wi, poligono=ri_, vettore={'taglio': 'dritto', 'esito': ri_.get('esito')},
                                tipo={'codice': 'dritta-bordo', 'forzato': True, 'chiesto': 'bordo', 'riuscito': True, 'ripiego': True,
                                      'dettaglio': 'white border edge not found: straight sides on the outline of the object'})
                return rp_[:3]
            FORCE = None
        # (4.52) DENTELLATA PRIMA: il contorno vero della carta costa ~0,4 s; se la stampa ha i denti e' gia' il taglio
        # finale, e il motore lento (15-20 s su una 9x14) non serve. Solo fino a ~40 Mpx (a dpi altissimi, il giro solito).
        deck = None; pre_deck = None
        if DECKLE and prior is not None and FORCE in (None, 'dentellata') and img.ndim == 3 and px <= 40e6:
            di = {}
            try:
                dk = _paper_cut(img, dpi, prior, di, dentelli=True)
                ct_ = di.get('contorno') or {}
                if dk is not None and (FORCE == 'dentellata' or (ct_.get('denti_mm', 0) >= DECKLE_MIN_MM and ct_.get('passo_mm', 0) >= DECKLE_MIN_PASSO)):
                    deck = dk
            except Exception as e:
                di['errore'] = str(e)
            if deck is not None:
                LAST_CUT.clear()
                LAST_CUT.update(mode='dentellata', _tr=deck[3], dentellato=di,
                                vettore={'taglio': 'dentellato', 'esito': 'contorno vero coi denti, bordo di carta tenuto intero',
                                         'denti_mm': (di.get('contorno') or {}).get('denti_mm')})
                tp = {'codice': 'dentellata', 'forzato': bool(FORCE), 'dettaglio': 'paper border with teeth (%.2f mm)' % (di.get('contorno') or {}).get('denti_mm', 0)}   # (5.01) testo in inglese
                if FORCE: tp['chiesto'] = FORCE; tp['riuscito'] = True
                LAST_CUT['tipo'] = tp
                return deck[:3]
            pre_deck = di
        # (4.58) STAMPA DRITTA dal contorno vero della carta (0,2 s): se la carta si separa bene dal coperchio e ha 4 lati
        # dritti, e' gia' il taglio; se no, il giro di sempre
        if DRITTA_VERA and prior is not None and FORCE in (None, 'dritta') and img.ndim == 3 and px <= 40e6:
            si = {}
            try: st_ = _straight_cut(img, dpi, prior, si)
            except Exception as e: st_ = None; si['errore'] = str(e)
            if st_ is not None:
                LAST_CUT.clear()
                LAST_CUT.update(mode='dritta', _tr=st_[3], dritta=si,
                                vettore={'taglio': 'dritto', 'esito': si.get('esito'), 'bolla': round(float(st_[2]), 2)})
                tp = {'codice': 'dritta', 'forzato': bool(FORCE), 'dettaglio': 'straight sides on the real edge'}   # (5.01) testo in inglese
                if FORCE: tp['chiesto'] = FORCE; tp['riuscito'] = True
                LAST_CUT['tipo'] = tp
                if pre_deck: LAST_CUT['dentellato'] = pre_deck
                return st_[:3]
            LAST_CUT['dritta_prova'] = si
        if dpi > wd * 1.05 and min(img.shape[:2]) * wd / dpi > 150:
            try:
                r = _cut_hires(img, dpi, prior, bg_lab, contrast, wd)
            except MemoryError:
                raise
            except Exception as e:
                LAST_CUT['alta_risoluzione'] = 'errore: %s' % e
        if r is None: r = _cut_at(img, dpi, prior, bg_lab, contrast)
        if LAST_CUT.get('istantanea') and LAST_CUT.get('mode') == 'materia':
            # (3.70) istantanea (polaroid): rettangolo dai quattro lati veri, gia' in bolla e liscio: non si ritocca piu'
            LAST_CUT['vettore'] = {'taglio': 'istantanea', 'bordo': 'cornice chiara spessa (%s)' % str(LAST_CUT.get('bianco', ''))[19:],
                                   'esito': 'rettangolo sui quattro lati veri, angoli vivi (come la scansione)'}
        elif VECTOR_EDGE and not LAST_CUT.get('_contrast') and img.ndim == 3 and VECTOR_DPI[0] <= dpi <= VECTOR_DPI[1] and LAST_CUT.get('_tr') is not None:
            info = {}
            LAST_CUT['vettore'] = info
            try:
                out, al, ang = r
                before = (al, LAST_CUT['_tr'])
                r2 = None if FORCE == 'forma' else _vector_finish(img, out, al, dpi, LAST_CUT['_tr'], info)
                if r2 is None and CURVE_EDGE:
                    info['taglio'] = 'dentellato' if 'dentellato' in str(info.get('esito')) else 'non dritto'
                    r2 = _curve_finish(img, out, al, dpi, LAST_CUT['_tr'], info)
                elif r2 is not None: info['taglio'] = 'dritto'
                if r2 is not None:
                    LAST_CUT['_tr'] = r2[2]
                    bl_ = info.get('bolla')
                    r = (r2[0], r2[1], ang + (float(bl_) if isinstance(bl_, float) else 0.0))
                    if CLEAN_SIDES and not isinstance(info.get('bordo'), dict) and info.get('taglio') == 'dritto' and not str(LAST_CUT.get('bianco', '')).startswith('si'):
                        try:
                            al2 = _clean_sides(r[0], r[1], dpi, info)
                            if al2 is not None: r = (r[0], al2, r[2])
                        except Exception as e:
                            info['lati_puliti'] = 'errore: %s' % e
                    ref = bg_lab if bg_lab is not None else background_model(img)[0]
                    if KEEP_PAPER and FORCE != 'rettangolo':
                        ki = {}
                        try:
                            kp = _keep_lost_paper(img, before[0], before[1], r[0], r[1], LAST_CUT['_tr'], dpi, ref, ki)
                            if kp is not None:
                                LAST_CUT['_tr'] = kp[2]; r = (kp[0], kp[1], r[2])
                        except Exception as e:
                            ki['esito'] = 'errore: %s' % e
                        if ki.get('pezzi'): info['carta_persa'] = ki['pezzi']
                    if LID_TRIM and info.get('taglio') == 'dritto' and not str(LAST_CUT.get('bianco', '')).startswith('si'):
                        li = {}
                        try:
                            a3, li = _lid_trim(r[0], r[1], dpi, ref, li)
                            if a3 is not None:
                                o3, a3 = _recrop(r[0], a3, 3, li); r = (o3, a3, r[2])
                                info['coperchio_dentro'] = {k_: v_ for k_, v_ in li.items() if 'tolti' in str(v_)}
                        except Exception as e:
                            info['coperchio_dentro'] = 'errore: %s' % e
            except MemoryError:
                raise
            except Exception as e:
                info['esito'] = 'errore: %s' % e
    
        # (4.43) CARTONCINO: stampa piccola su una cornice di carta spessa e chiara (CS_0502). L'anteprima trova il
        # cartoncino intero, ma il taglio prende solo la foto dentro, perche' il cartoncino ha quasi il colore del coperchio.
        # Se il taglio e' molto piu' piccolo della stampa trovata e sul bordo di quella c'e' un filo vero e dritto su
        # tutti i lati, la stampa e' il cartoncino intero: si taglia li', dritto, angoli come sono.
        card = None
        if CARD_FRAME and prior is not None and FORCE in (None, 'istantanea', 'cartoncino') and r is not None and img.ndim == 3:
            try:
                ci = {}
                (pcx, pcy), (pw, ph), _pa = prior
                cut_area = float((r[1] > 127).sum()) if r[1] is not None else 0.0
                if pw * ph > 0 and (cut_area < CARD_RATIO * pw * ph or FORCE == 'cartoncino'):
                    card = _card_cut(img, dpi, prior, cut_area, ci)
                elif pw * ph > 0 and 0.85 * pw * ph <= cut_area <= 1.15 * pw * ph:
                    # (4.44/4.46) il taglio ha preso il cartoncino (CS_0503, CS_0512: lato alto sull'ombra, bozzi di
                    # coperchio, anche con i lati "dritti"): se e' un cartoncino (fascia di carta liscia, filo netto su
                    # tutti e quattro i lati, stessa stampa), vale il contorno vero del cartoncino
                    ci['quando'] = 'lati non tutti dritti (%s)' % ((LAST_CUT.get('finale') or {}).get('dritti', '') or '-')
                    card = _card_cut(img, dpi, prior, cut_area, ci, piena=True)
                LAST_CUT['cartoncino'] = ci
                if card is not None:
                    r = card[:3]; LAST_CUT['_tr'] = card[3]
                    LAST_CUT['vettore'] = {'taglio': 'cartoncino', 'esito': 'cornice di carta spessa tenuta intera',
                                           'lati': ci.get('lati')}
            except Exception as e:
                LAST_CUT['cartoncino'] = {'errore': str(e)}
        # (4.48) BORDO DENTELLATO con bordo di carta chiaro (CS_0519/0520): il contorno vero coi denti, se il bordo li ha
        if DECKLE and card is None and prior is not None and FORCE in (None, 'dentellata') and img.ndim == 3 and px > 40e6:
            di = {}
            try:
                dk = _paper_cut(img, dpi, prior, di, dentelli=True)
                ct_ = di.get('contorno') or {}
                if dk is not None and (FORCE == 'dentellata' or (ct_.get('denti_mm', 0) >= DECKLE_MIN_MM and ct_.get('passo_mm', 0) >= DECKLE_MIN_PASSO)):
                    deck = dk; r = dk[:3]; LAST_CUT['_tr'] = dk[3]
                    LAST_CUT['vettore'] = {'taglio': 'dentellato', 'esito': 'contorno vero coi denti, bordo di carta tenuto intero',
                                           'denti_mm': ct_.get('denti_mm')}
                elif dk is not None:
                    di['esito'] = 'bordo senza denti (%.2f mm): resta il taglio di prima' % ct_.get('denti_mm', 0)
            except Exception as e:
                di['errore'] = str(e)
            LAST_CUT['dentellato'] = di
        if pre_deck and 'dentellato' not in LAST_CUT: LAST_CUT['dentellato'] = pre_deck
        # (4.88) ARBITRO DEL BORDO BIANCO: se il taglio e' molto piu' piccolo della carta vista nell'anteprima (ha preso
        # solo l'immagine dentro e buttato il bordo bianco, CS_0691), si prova il taglio sul bordo bianco: vale se trova
        # la carta intera, piu' grande del taglio e non piu' grande della carta vista.
        wb_win = None
        if WB_REFEREE and FORCE is None and prior is not None and r is not None and deck is None and card is None and img.ndim == 3 and px <= 40e6:
            try:
                wb_win = _wb_referee(img, dpi, prior, r)
                if wb_win is not None:
                    r = wb_win[0][:3]; LAST_CUT['_tr'] = wb_win[0][3]; LAST_CUT['mode'] = 'bordo'; LAST_CUT['bordo'] = wb_win[1]
                    LAST_CUT['vettore'] = {'taglio': 'bordo', 'esito': wb_win[1].get('esito'), 'bolla': round(float(wb_win[0][2]), 2)}
            except Exception as e:
                LAST_CUT['arbitro_bordo'] = 'errore: %s' % e
        tp = _classify()
        if wb_win is not None:
            tp['codice'] = 'dritta-bordo'
            tp['dettaglio'] = 'white border kept whole (the first cut was inside the paper)' + (' · two papers: front print' if wb_win[1].get('due_carte') else '')
        if card is not None:
            tp['codice'] = 'dritta-bordo'; tp['dettaglio'] = 'card mount with a thick frame'   # (5.01) testo in inglese
        if deck is not None:
            tp['codice'] = 'dentellata'; tp['dettaglio'] = 'paper border with teeth (%.2f mm)' % ((LAST_CUT['dentellato'].get('contorno') or {}).get('denti_mm', 0))   # (5.01)
        if FORCE:
            # quello che e' stato chiesto e quello che e' venuto fuori: se la ricetta chiesta non ha trovato il suo
            # appiglio (nessuna cornice, nessun lato dritto) resta scritto, e la scheda lo dice
            ok_ = {'istantanea': tp['codice'] == 'istantanea', 'dritta': tp['codice'] in ('dritta', 'dritta-bordo'),
                   'forma': tp['codice'] in ('forma', 'dentellata', 'fondo', 'semplice'), 'rettangolo': True,
                   'dentellata': deck is not None, 'cartoncino': card is not None}[FORCE]
            if FORCE == 'rettangolo':
                try: r = _box_crop(r); tp['codice'] = 'rettangolo'
                except Exception as e: tp['dettaglio'] = 'rectangle failed: %s' % e   # (5.01) testo in inglese
            tp['forzato'] = True; tp['chiesto'] = FORCE; tp['riuscito'] = bool(ok_)
            # (5.09) scelto a mano = si fa quello. Se la ricetta non ha trovato il suo bordo (niente denti, niente cornice,
            # niente lati dritti) prima si tagliava come AUTO; ora si taglia con la stessa idea sul contorno vero
            # dell'oggetto: lati dritti per STRAIGHT / INSTANT / CARD MOUNT, contorno fitto per DECKLED.
            if not ok_ and FORCE in ('dritta', 'istantanea', 'cartoncino', 'dentellata') and img.ndim == 3:
                ri_ = {}
                try: rp_ = _shape_cut(img, dpi, ri_, forma='bordo' if FORCE == 'dentellata' else 'rettangolo')
                except Exception as e: rp_ = None; ri_['esito'] = 'error: %s' % e
                LAST_CUT['ripiego'] = ri_
                if rp_ is not None:
                    r = rp_[:3]; LAST_CUT['_tr'] = rp_[3]; LAST_CUT['mode'] = 'poligono'
                    LAST_CUT['vettore'] = {'taglio': 'dritto' if FORCE != 'dentellata' else 'non dritto', 'esito': ri_.get('esito')}
                    tp['codice'] = {'dritta': 'dritta', 'istantanea': 'istantanea', 'cartoncino': 'dritta-bordo', 'dentellata': 'dentellata'}[FORCE]
                    tp['riuscito'] = True; tp['ripiego'] = True
                    tp['dettaglio'] = ('teeth not found: the outline of the object followed closely' if FORCE == 'dentellata'
                                       else 'its own edge not found: straight sides on the outline of the object')
        if poligono_fallito:
            tp['forzato'] = True; tp['chiesto'] = 'poligono'; tp['riuscito'] = False
            tp['dettaglio'] = 'object outline not found (%s): edge followed by the engine' % poligono_fallito
        if forma_fallita:
            tp['forzato'] = True; tp['chiesto'] = forma_fallita[0]; tp['riuscito'] = False
            tp['dettaglio'] = '%s (%s): edge followed by the engine' % ('oval edge not found' if forma_fallita[0] == 'ovale' else 'round corners not found', forma_fallita[1])
        if bordo_fallito:
            tp['forzato'] = True; tp['chiesto'] = 'bordo'; tp['riuscito'] = False
            tp['dettaglio'] = 'white border not found (%s): cut as auto' % bordo_fallito
        if NO_STEPS and tp.get('codice') in ('dritta', 'dritta-bordo') and r is not None:
            try:
                ns_ = {}
                a4 = _no_steps(r[1], dpi, ns_)
                if a4 is not None: r = (r[0], a4, r[2])
                if ns_: LAST_CUT['scalini'] = ns_
            except Exception as e:
                LAST_CUT['scalini'] = 'errore: %s' % e
        LAST_CUT['tipo'] = tp
        return r
    finally:
        FORCE = None


# ------------------------------------------------------------------ (4.40) MAI SCALINI
# Un lato di carta, dritto o un po' ondulato, non fa mai uno scalino netto (un gradino di qualche pixel da una riga
# all'altra, a forma di rettangolo). Gli scalini venivano da pezzi di contorno di prima rimessi accanto a pezzi rifatti
# (CS_0484: tre gradini da 4-8 px sul lato sinistro). Ultimo controllo sulle stampe dritte: su ogni lato si misura il
# bordo riga per riga (al decimo di pixel, dalla trasparenza); se fa un salto, il lato diventa la sua retta piu' le
# onde lente vere (mediana su 6 mm), senza gradini. Gli angoli restano come sono.
NO_STEPS = True


def _edge_profile(A, band):
    """bordo di sinistra riga per riga (px, al decimo): trasparenza accumulata fino alla carta"""
    return (1.0 - A[:, :band]).sum(1)


def _no_steps(al, dpi, info):
    """(4.41) niente scalini, nemmeno da 1 px. Su ogni lato il bordo si misura riga per riga al decimo di pixel. Uno
    scalino e' un salto ISOLATO: da una riga alla successiva il bordo si sposta di piu' di quanto fa li' intorno.
    Ogni salto piccolo (fino a ~0,4 mm) si spalma su una rampa lunga (20 volte il salto, almeno 1 mm): il lato resta
    alla stessa altezza prima e dopo, ma passa dall'una all'altra in pendenza, invisibile. I salti grandi (strappi,
    tacche vere) e gli archi degli angoli (lo spostamento cresce piano, non salta) restano come sono. Vale su tutto il
    lato, fin dentro gli angoli: lo scalino della 4.40 stava proprio dove il lato incontra l'angolo (CS_0487)."""
    k = dpi / 600.0
    A = al.astype(np.float32) / 255.0
    fixed = []
    jmax = 0.42 / 25.4 * dpi
    for _giro in range(2):
        _no_steps_pass(A, dpi, k, jmax, fixed, info)
    if not fixed: return None
    return np.clip(A * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _no_steps_pass(A, dpi, k, jmax, fixed, info):                                     # oltre questo e' un salto vero (strappo, tacca)
    for name in ('sx', 'dx', 'alto', 'basso'):
        V = {'sx': A, 'dx': A[:, ::-1], 'alto': A.T, 'basso': A.T[:, ::-1]}[name]     # viste: il lato sta a sinistra
        n_, m_ = V.shape
        band = max(8, int(0.15 * m_))
        rows = np.where(V[:, :band].max(1) > 0.5)[0]
        if len(rows) < 200 * k: continue
        # bordo = primo passaggio a carta (al decimo di pixel): un buco o una tacca piu' dentro non conta (CS_0458)
        Vb = V[:, :band]
        i1 = np.argmax(Vb > 0.5, axis=1)
        cum = np.cumsum(1.0 - Vb, axis=1)
        e = cum[np.arange(n_), np.minimum(i1 + 1, band - 1)] - (1.0 - Vb[np.arange(n_), np.minimum(i1 + 1, band - 1)])
        med = float(np.median(e[rows]))
        # le righe del lato: dal primo all'ultimo punto dove il bordo sta vicino alla sua linea (fuori: gli archi)
        near = rows[e[rows] <= med + 40 * k]
        if len(near) < 150 * k: continue
        r0, r1 = int(near[0]), int(near[-1]) + 1
        rr = np.arange(r0, r1); ee = e[rr].astype(np.float64)
        d = np.diff(ee)
        if len(d) < 30: continue
        # pendenza di li' intorno (mediana su ~1 mm, senza la riga stessa): cosi' un arco o un lato storto non e' un salto
        w = max(7, int(24 * k)) | 1
        base = _v_medfilt(d, w)
        jump = d - base
        # zone tranquille: il bordo sta vicino alla sua linea lenta e non ci sono salti grandi. Strappi, tacche, angoli
        # consumati e il loro intorno non si toccano (CS_0458: una tacca vera non deve cambiare forma)
        slow = _v_medfilt(ee, max(7, int(70 * k)) | 1)
        wild = (np.abs(ee - slow) > jmax)
        wild[:-1] |= np.abs(d) > jmax; wild[1:] |= np.abs(d) > jmax
        wild = np.convolve(wild.astype(np.float64), np.ones(int(2 * 60 * k) + 1), 'same') > 0
        st = np.where((np.abs(jump) > 0.6) & (np.abs(jump) <= jmax) & ~wild[:-1] & ~wild[1:])[0]
        if not len(st): continue
        d2 = d.copy()
        calm = np.where(~wild[:-1])[0]
        for i in st:
            j = float(jump[i]); L = int(max(24 * k, 20 * abs(j)))
            lo, hi = max(0, i - L), min(len(d2), i + L + 1)
            # la rampa resta nella zona tranquilla
            while lo < i and wild[lo]: lo += 1
            while hi - 1 > i and wild[hi - 1]: hi -= 1
            tri = 1.0 - np.abs(np.arange(lo, hi) - i) / (L + 1.0)
            d2[i] -= j; d2[lo:hi] += j * tri / tri.sum()          # stesso salto, spalmato su una rampa
        e2 = np.concatenate([[ee[0]], ee[0] + np.cumsum(d2)])
        # i capi restano dove sono (gli angoli non si muovono): la piccola differenza si toglie solo vicino ai capi
        dl = ee[-1] - e2[-1]
        if abs(dl) > 0.01:
            Lr = min(len(e2), int(max(24 * k, 20 * abs(dl))))
            e2[-Lr:] += dl * np.linspace(0.0, 1.0, Lr)
        # si ridisegna solo dove il bordo cambia (le rampe), non le righe intatte e non gli archi degli angoli
        ch = np.where(np.abs(e2 - ee) > 0.02)[0]
        if not len(ch): continue
        xs = np.arange(band, dtype=np.float32)[None, :]
        newv = np.clip(xs + 1.0 - e2[ch, None].astype(np.float32), 0.0, 1.0)
        # solo fino al bordo (+2 px), riga per riga: quello che c'e' dopo (carta, un buco vero) resta com'e'
        limr = np.ceil(np.maximum(ee[ch], e2[ch])).astype(int) + 2
        wmask = xs < limr[:, None]
        cur = V[r0 + ch, :band]
        V[r0 + ch, :band] = np.where(wmask, newv, cur)
        fixed.append(name)
        prev = info.get(name, {}).get('scalini', 0)
        info[name] = {'scalini': prev + int(len(st)), 'salto_max': max(info.get(name, {}).get('salto_max', 0), round(float(np.abs(jump[st]).max()), 2))}


# ------------------------------------------------------------------ (4.20) DOPO IL CONTORNO RIFATTO: DUE CONTROLLI
# 1. CARTA PERSA (CS_0352): il contorno rifatto raddrizza i lati e puo' buttare via un pezzo di carta vera che il contorno
#    di prima teneva (la punta di uno strappo, il lembo strappato e girato). Ogni pezzo tolto spesso almeno 1 mm, con la
#    grana della carta e senza il colore del coperchio, torna dentro col contorno di prima.
# 2. COPERCHIO DENTRO (CS_0367): foto chiara quasi quanto il coperchio, carta spessa. Lungo un lato il taglio prende una
#    fascia color coperchio e poi la riga d'ombra dritta del bordo: il lato va subito dopo l'ombra, su una retta.
KEEP_PAPER = True
LID_TRIM = True
KEEP_MIN_MM = 1.0       # un pezzo tolto conta se e' spesso almeno tanto
KEEP_MAX_FRAC = 0.01    # e non piu' grande di tanto della foto

def _canvas_H(tr):
    M = np.asarray(tr[0], np.float64)
    if M.shape == (2, 3): M = np.vstack([M, [0, 0, 1]])
    T = np.array([[1, 0, tr[1]], [0, 1, tr[2]], [0, 0, 1]], np.float64)
    return M @ T                                            # tela -> scansione

def _keep_lost_paper(img, old_al, old_tr, out, al, tr, dpi, bg_lab, info):
    """Il contorno rifatto non deve buttare via pezzi di CARTA che il contorno di prima teneva (la punta di uno strappo,
    un angolo che sporge): un pezzo tolto, spesso almeno 1 mm, con la grana della carta e non il colore del coperchio,
    torna dentro com'era."""
    # tela nuova allargata: un pezzo rimesso puo' uscire dalla tela stretta del contorno rifatto
    pad = int(round(3.0 * dpi / 25.4))
    Hn, Wn = al.shape[0] + 2 * pad, al.shape[1] + 2 * pad
    trp = (tr[0], tr[1] - pad, tr[2] - pad)
    N2O = np.linalg.inv(_canvas_H(old_tr)) @ _canvas_H(trp)               # tela nuova -> tela vecchia
    oa = cv2.warpPerspective(old_al, N2O, (Wn, Hn), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderValue=0)
    al = cv2.copyMakeBorder(al, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    lost = ((oa > 127) & ~(al > 127)).astype(np.uint8)
    # pezzi tolti: si staccano i fili sottili lungo i lati (quelli li liscia apposta il contorno rifatto)
    lost = cv2.morphologyEx(lost, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    r = max(2, int(round(KEEP_MIN_MM * dpi / 25.4 / 2)))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    core_ = cv2.morphologyEx(lost, cv2.MORPH_OPEN, ker)
    if not core_.any(): info['esito'] = 'niente'; return None
    n, lab_, st, _ = cv2.connectedComponentsWithStats(lost, 4)
    outp = cv2.warpPerspective(img, _canvas_H(trp), (Wn, Hn), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    if outp.dtype != out.dtype: outp = outp.astype(out.dtype)
    outp[pad:pad + out.shape[0], pad:pad + out.shape[1]] = out
    out = outp
    o8 = out if out.dtype == np.uint8 else (out / 257).astype(np.uint8)
    lab = cv2.cvtColor(o8, cv2.COLOR_BGR2LAB).astype(np.float32)
    tex = _texture(o8)
    inside = cv2.erode((al > 127).astype(np.uint8), np.ones((15, 15), np.uint8)) > 0
    band = inside & ~(cv2.erode(inside.astype(np.uint8), np.ones((61, 61), np.uint8)) > 0)
    tex_paper = float(np.median(tex[band])) if band.any() else 0.0
    area = float((al > 127).sum())
    al2 = al.copy(); got = []
    for i in range(1, n):
        x, y, w, h, a_ = st[i]
        piece = lab_ == i
        comp = piece & (core_ > 0)
        if not comp.any(): continue
        if a_ > KEEP_MAX_FRAC * area: got.append(('troppo grande', int(a_))); continue
        if x == 0 or y == 0 or x + w >= Wn or y + h >= Hn: got.append(('sul bordo della tela', int(a_))); continue
        got_xy = (int(x), int(y), int(w), int(h))
        dE = float(np.median(np.sqrt(((lab[comp] - np.asarray(bg_lab, np.float32)) ** 2).sum(1))))
        tx = float(np.median(tex[comp]))
        if dE < 10: got.append(('coperchio', int(a_), round(dE, 1))); continue
        if tx < 0.6 * tex_paper: got.append(('liscio (ombra)', int(a_), round(tx, 2), round(tex_paper, 2))); continue
        sel = (cv2.dilate(piece.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) & (oa > al)
        al2[sel] = oa[sel]
        got.append(('carta: rimessa', got_xy, int(a_), round(dE, 1), round(tx, 2), round(tex_paper, 2)))
    info['pezzi'] = got
    if not any(g[0].startswith('carta') for g in got): return None
    # tela di nuovo stretta: stesso margine di prima attorno alla sagoma
    def bb(m):
        ys, xs = np.where(m); return ys.min(), ys.max(), xs.min(), xs.max()
    y0, y1, x0, x1 = bb(al > 0); mt, mb, ml, mr = y0 - pad, (Hn - 1 - y1) - pad, x0 - pad, (Wn - 1 - x1) - pad
    Y0, Y1, X0, X1 = bb(al2 > 0)
    Y0 = max(0, Y0 - mt); X0 = max(0, X0 - ml); Y1 = min(Hn - 1, Y1 + mb); X1 = min(Wn - 1, X1 + mr)
    return (np.ascontiguousarray(out[Y0:Y1 + 1, X0:X1 + 1]), np.ascontiguousarray(al2[Y0:Y1 + 1, X0:X1 + 1]),
            (tr[0], trp[1] + X0, trp[2] + Y0))


LID_MIN_MM, LID_MAX_MM, SHADOW_MAX_MM = 0.5, 4.0, 1.5

def _lid_trim(out, al, dpi, ref, info=None):
    """Lato dritto con dentro una fascia color coperchio e poi una riga d'ombra dritta: il lato va dopo l'ombra."""
    if info is None: info = {}
    o8 = out if out.dtype == np.uint8 else (out / 257).astype(np.uint8)
    lab = cv2.cvtColor(o8, cv2.COLOR_BGR2LAB).astype(np.float32)
    al = al.copy(); changed = False
    ref = np.asarray(ref, np.float32)
    info['coperchio'] = [round(float(v), 1) for v in ref]
    if ref[0] < 150 or abs(ref[1] - 128) > 10 or abs(ref[2] - 128) > 12: info['esito'] = 'fondo non chiaro'; return None, info
    for k, name in enumerate(('alto', 'destra', 'basso', 'sinistra')):          # rot90 gira in senso antiorario
        A = np.rot90(al, k); Lb = np.rot90(lab, k)
        r = _lid_side(Lb, A, dpi, ref)
        info[name] = r['why']
        if r.get('cut') is None: continue
        a_, b_ = r['cut']                                          # alpha=0 sopra la retta y = a*x + b
        H, W = A.shape
        yy = np.arange(H, dtype=np.float32)[:, None]; xx = np.arange(W, dtype=np.float32)[None, :]
        w = np.clip(yy - (a_ * xx + b_) + 0.5, 0, 1)
        A2 = (A.astype(np.float32) * w).astype(al.dtype)
        al = np.ascontiguousarray(np.rot90(A2, -k)); changed = True
    return (al if changed else None), info

def _lid_side(Lb, A, dpi, ref):
    mm = dpi / 25.4
    H, W = A.shape
    on = A > 127
    has = on.any(0)
    xs = np.where(has)[0]
    if xs.size < 1.0 * dpi: return {'why': 'corto'}
    x0, x1 = xs[0], xs[-1]; span = x1 - x0
    cols = np.arange(int(x0 + 0.1 * span), int(x1 - 0.1 * span))
    e = on[:, cols].argmax(0)
    Wd = int(LID_MAX_MM * mm + SHADOW_MAX_MM * mm + 20)
    d = np.arange(Wd)
    rows = np.clip(e[None, :] + d[:, None], 0, H - 1)
    P = Lb[rows, cols[None, :]]                                    # (Wd, n, 3)
    dE = np.sqrt(((P - ref) ** 2).sum(-1))
    nseg = 16; segs = np.array_split(np.arange(len(cols)), nseg)
    F = ((dE < 9.0) & (P[..., 0] < ref[0] + 3)).mean(1)                                         # quanto della riga e' coperchio
    d1 = 0
    while d1 < Wd and F[d1] > 0.8: d1 += 1
    if d1 < LID_MIN_MM * mm: return {'why': 'niente coperchio dentro (%.1f mm)' % (d1 / mm)}
    if d1 > LID_MAX_MM * mm: return {'why': 'coperchio troppo largo'}
    # la riga d'ombra: per ogni tratto il minimo di luminosita' subito dopo il coperchio
    L = P[..., 0]
    hi = int(min(Wd - 8, d1 + SHADOW_MAX_MM * mm))
    vpos, vdep = [], []
    for s in segs:
        m = np.median(L[:, s], 1)
        j = d1 - 2 + int(np.argmin(m[d1 - 2:hi])); vpos.append(j); vdep.append(ref[0] - m[j])
    vpos = np.array(vpos, float); vdep = np.array(vdep)
    if np.median(vdep) < 18: return {'why': 'nessuna ombra (%.0f)' % np.median(vdep)}
    if np.percentile(np.abs(vpos - np.median(vpos)), 80) > 4: return {'why': 'ombra non dritta'}
    if vdep.std() > 10: return {'why': 'ombra non uniforme'}
    M = np.median(L, 1); dv = int(np.median(vpos)); Lmin = M[dv]
    after = np.median(M[dv + 6: dv + int(1.0 * mm)]) if dv + 6 < Wd else Lmin
    if after - Lmin > 15:
        d2 = dv
        while d2 < Wd - 1 and M[d2] < Lmin + 0.6 * (after - Lmin): d2 += 1
        d2 += 1
    else:
        d2 = d1
    # retta: posizione assoluta dell'ombra per tratto -> retta, spostata a d2
    xc = np.array([cols[s].mean() for s in segs]); yc = np.array([np.median(e[s]) for s in segs]) + vpos
    a_, b_ = np.polyfit(xc, yc, 1)
    b_ += d2 - dv
    return {'why': 'coperchio %.1f mm + ombra, tolti %.1f mm' % (d1 / mm, d2 / mm), 'cut': (a_, b_)}


# ------------------------------------------------------------------ (4.23) FOTO PIENA: IL RETTANGOLO DENTRO LA FOTO
# Il JPEG non ha la trasparenza: dove la stampa non e' un rettangolo perfetto (angoli arrotondati, un filo di carta o di
# fondo lungo un lato) usciva bianco, e sulle foto senza bordi si vedevano quattro spicchi bianchi e righe bianche.
# Per le stampe rettangolari il JPEG si taglia sul rettangolo piu' grande tutto dentro la foto, poi si tolgono dai lati
# le strisce chiare che non sono foto (filo di carta, fondo, bordo bianco della stampa). Le forme vere (ovali,
# dentellate, sagomate) restano col bianco dietro.
FULL_RECT_FILL = 0.975      # quanta parte del suo riquadro la sagoma riempie per dirsi "rettangolare"
FULL_EDGE_MM = 1.5          # una striscia chiara qualsiasi lungo un lato: fino a tanto si toglie
FULL_BORDER_MM = 8.0        # un bordo bianco uniforme della stampa: fino a tanto, solo se lo si chiede (border=True)


def full_rect(img, al, dpi, border=False, force=False):
    """(y0, y1, x0, x1, info) del rettangolo pieno dentro la foto, o None se la sagoma non e' rettangolare.
    border=True toglie anche il bordo bianco della stampa (fino a 8 mm): l'esportazione normale non lo fa, perche' sulle
    stampe col bordo il bordo e' della foto. (4.25) force=True: lo chiede a mano il laboratorio, vale anche per una
    sagoma non rettangolare (angolo strappato, lato rovinato): il rettangolo dentro si cerca lo stesso."""
    on = al >= 250
    ys, xs = np.where(on)
    if not len(ys): return None
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    cs, _ = cv2.findContours(on.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea); (_, _), (rw, rh), _ = cv2.minAreaRect(c)
    fill = float(on.sum()) / max(1.0, rw * rh)         # rispetto al suo rettangolo (anche un filo storto)
    info = {'riempie': round(fill, 4)}
    if fill < FULL_RECT_FILL and not force: info['esito'] = 'non rettangolare: bianco dietro'; return None
    # 1. il rettangolo piu' grande tutto dentro: si stringe ogni volta il lato con piu' fuori
    lim = (0.15 if force else 0.06) * max(y1 - y0, x1 - x0); n = 0
    while n < 4 * lim:
        out = {'t': 1 - on[y0, x0:x1].mean(), 'b': 1 - on[y1 - 1, x0:x1].mean(),
               'l': 1 - on[y0:y1, x0].mean(), 'r': 1 - on[y0:y1, x1 - 1].mean()}
        k = max(out, key=out.get)
        if out[k] <= 0: break
        if k == 't': y0 += 1
        elif k == 'b': y1 -= 1
        elif k == 'l': x0 += 1
        else: x1 -= 1
        n += 1
    info['angoli_px'] = n
    # 2. le strisce chiare lungo i lati
    im8 = img if img.dtype == np.uint8 else (img / 257).astype(np.uint8)
    lab = cv2.cvtColor(im8[y0:y1, x0:x1], cv2.COLOR_BGR2LAB).astype(np.int16)
    white = (lab[..., 0] > 228) & (np.abs(lab[..., 1] - 128) < 9) & (np.abs(lab[..., 2] - 128) < 12)
    mm = dpi / 25.4; cut = {}
    for side in ('t', 'b', 'l', 'r'):
        w = {'t': white, 'b': white[::-1], 'l': white.T, 'r': white.T[::-1]}[side]
        frac = w.mean(1)
        hi = int((FULL_BORDER_MM if border else FULL_EDGE_MM) * mm)
        k = 0
        while k < min(hi, len(frac) // 4) and (frac[k] > 0.75 or (k < FULL_EDGE_MM * mm and frac[k] > 0.5)): k += 1
        if k:
            inner = frac[k:k + int(2 * mm)].mean() if k + 2 < len(frac) else 1.0
            if inner > 0.5: k = 0                      # dentro continua chiaro: e' la foto (cielo, muro), non si tocca
        cut[side] = k
    H, W = lab.shape[:2]
    y0 += cut['t']; y1 -= cut['b']; x0 += cut['l']; x1 -= cut['r']
    if cut['t'] or cut['b'] or cut['l'] or cut['r']: info['strisce_px'] = cut
    if y1 - y0 < 0.5 * H or x1 - x0 < 0.5 * W: info['esito'] = 'troppo da togliere: resta il riquadro'; return None
    info['esito'] = 'rettangolo pieno'
    return y0, y1, x0, x1, info


def _recrop(out, al, margin, info):
    """tela di nuovo stretta attorno alla sagoma, col margine di prima; aggiorna la trasformazione"""
    ys, xs = np.where(al > 0)
    if not len(ys): return out, al
    H, W = al.shape
    y0 = max(0, ys.min() - margin); x0 = max(0, xs.min() - margin)
    y1 = min(H, ys.max() + 1 + margin); x1 = min(W, xs.max() + 1 + margin)
    tr = LAST_CUT.get('_tr')
    if tr is not None: LAST_CUT['_tr'] = (tr[0], tr[1] + x0, tr[2] + y0)
    return np.ascontiguousarray(out[y0:y1, x0:x1]), np.ascontiguousarray(al[y0:y1, x0:x1])


# ------------------------------------------------------------------ (3.79) STAMPE DRITTE: PRIMA LA STAMPA INTERA, POI OGNI LATO
# Il contorno va punto per punto: su un lato dritto lascia dentini e, dove la foto al bordo e' chiara quanto il coperchio,
# morsi profondi anche 2 mm (CS_0464). Qui, prima di disegnare la sagoma, si guarda ogni lato per intero:
#  1. lungo il lato si legge la scansione attraverso il bordo, a tratti mediati insieme (quello che sta in fila col bordo
#     resta, la trama della foto si cancella), si trova il salto del bordo (quello accanto a dove il contorno metteva il
#     lato) e lo si segue con una curva rigida. Il lato e' PROVATO se il salto si vede su almeno meta' della lunghezza,
#     senza vuoti lunghi, ed e' netto.
#  2. lato REGOLARE (tutto quello che il contorno fa di diverso dalla curva e' spiegato) -> diventa la curva liscia, alla
#     stessa altezza a cui stava in media.
#  3. lato IRREGOLARE (carta consumata, taglio a mano, strappo) -> resta fedele punto per punto; si riempiono solo i
#     morsi profondi lungo i quali il bordo si vede sulla curva.
#  4. niente che abbia il colore del coperchio, o della sua ombra, entra nel taglio.
RECT_MODEL = True
FOURTH_SIDE = True     # (4.42) il quarto lato di una stampa dritta si rifa' anche se il contorno di prima balla
RECT_WIN_IN = 7.0       # px a 600 dpi: il bordo si cerca da tanto DENTRO la retta di partenza...
RECT_WIN_OUT = 12.0     # ...a tanto FUORI
RECT_GRAD = 1.1         # un salto conta se cambia di almeno tanto (dE per px)
RECT_CHUNK = 6          # profili (12 px) mediati insieme lungo il lato per cercare le rette
RECT_GRAD_C = 0.5       # sui profili mediati un salto conta gia' da tanto
RECT_TOL = 0.7          # px: un salto sta sulla retta se le sta entro tanto
RECT_SURE = 0.40        # una retta e' una PROVA se ha il suo salto su almeno tanto del lato...
RECT_SEEN = 0.50        # seguito lungo il lato, il bordo deve vedersi su almeno tanto
RECT_OVER_FLOOR = 0.20  # ...e tanto piu' del fondo (dentro una foto piena di dettagli qualunque retta ne raccoglie un po')
RECT_TUBE = 1.2         # px: il percorso del bordo si cerca entro tanto dalla curva (che poi lo segue)
RECT_STIFF = 3000.0       # rigidezza della curva del lato (carta: curve dolci, mai scatti)
RECT_TRACK_ITERS = 8
RECT_SHARP = 2.0        # px: mezza larghezza del salto oltre la quale il bordo e' sfocato (carta sollevata dal vetro)
RECT_BITE_MIN = 4.0     # px: fino a tanto e' un dentino e lo liscia la curva; oltre, il tratto si rifa' solo con la prova
RECT_BITE_DEEP = 9.0    # px: su un lato irregolare si riempie solo un morso profondo almeno tanto
RECT_BITE_MAX = 90.0    # px: oltre tanto dentro non si guarda
RECT_BITE_SEEN = 0.6    # un tratto dove il contorno di prima si stacca dalla curva e' un morso se il bordo si vede su tanto del tratto
RECT_MAX_GAP = 0.25     # se il bordo non si vede per piu' di tanto del lato DI FILA, il lato non e' provato
RECT_NEAR = 1.8         # px: la retta del bordo sta entro tanto da dove il contorno di prima metteva il lato
RECT_OLD_IN = -0.3      # px: il contorno di prima sta in media tanto DENTRO il salto del bordo
DEBUG_RECT = None


def _rm_sampler(img, M, ox, oy):
    Mf = np.asarray(M, np.float64)
    if Mf.shape == (2, 3): Mf = np.vstack([Mf, [0, 0, 1]])
    Mf = Mf @ np.array([[1, 0, ox], [0, 1, oy], [0, 0, 1]], np.float64)
    def smp(pts):
        sh = pts.shape[:-1]
        q = cv2.perspectiveTransform(np.asarray(pts, np.float64).reshape(-1, 1, 2), Mf).reshape(-1, 2).astype(np.float32)
        n_ = len(q); W_ = 16384; pad = (-n_) % W_
        if pad: q = np.vstack([q, np.zeros((pad, 2), np.float32)])
        v = cv2.remap(img, q[:, 0].reshape(-1, W_), q[:, 1].reshape(-1, W_), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        lab = cv2.cvtColor(v.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB).reshape(-1, 3)[:n_]
        return lab.reshape(sh + (3,))
    return smp


def _rm_side(smp, A, B, nrm, k, name, info):
    """un lato (da A a B, normale verso fuori) -> dict(t(s) coefficienti, sostegno, buchi...) oppure None"""
    L = float(np.hypot(*(B - A))); u = (B - A) / L
    m = max(20.0 * k, 0.03 * L)
    ss = np.arange(2.0 * k, L - 2.0 * k, 2.0 * k)                             # tutto il lato; le rette si decidono sul tratto
    inter = (ss >= m) & (ss <= L - m)                                         # lontano dagli angoli, poi si guardano anche quelli
    if inter.sum() < 40: return None
    dt = 0.25 * k
    tt = np.arange(-(RECT_WIN_IN + 3) * k, (RECT_WIN_OUT + 3) * k + 1e-6, dt)
    pts = A[None, None, :] + ss[:, None, None] * u[None, None, :] + tt[None, :, None] * nrm[None, None, :]
    lab = smp(pts)                                                           # (posizioni, t, 3)
    w3 = np.float32([1.0, 1.5, 1.5])
    F = lab * w3
    F = cv2.GaussianBlur(F, (0, 0), sigmaX=0.7 / 0.25, sigmaY=1.0)           # liscio: 0,7 px attraverso, 2 px lungo il lato
    g = np.zeros(F.shape[:2], np.float32)
    d = (F[:, 2:] - F[:, :-2]) / (2 * dt / k)                                 # per px a 600 dpi
    g[:, 1:-1] = np.sqrt((d ** 2).sum(2))
    def peaks(gm, thr):
        pk = (gm[:, 1:-1] >= gm[:, :-2]) & (gm[:, 1:-1] > gm[:, 2:]) & (gm[:, 1:-1] >= thr)
        i_, j_ = np.where(pk); j_ = j_ + 1
        a_, b_, c_ = gm[i_, j_ - 1], gm[i_, j_], gm[i_, j_ + 1]
        den = a_ - 2 * b_ + c_
        sub = np.where(den < -1e-9, 0.5 * (a_ - c_) / np.where(den < -1e-9, den, -1.0), 0.0)
        t_ = (tt[j_] + np.clip(sub, -0.5, 0.5) * dt) / k                      # px a 600 dpi
        kp = (t_ >= -RECT_WIN_IN) & (t_ <= RECT_WIN_OUT)
        return i_[kp], t_[kp], b_[kp]
    fi, ft, fw = peaks(g, RECT_GRAD)                                          # salti profilo per profilo (per gli angoli)
    fs = ss[fi] / k
    # LE RETTE SI CERCANO SUI PROFILI MEDIATI A TRATTI lungo il lato: quello che sta in fila col bordo (il bordo, il filo
    # del taglio, l'ombra) resta; la trama della foto e la grana, che in fila non stanno, si cancellano. Cosi' un bordo
    # debole (carta chiara su coperchio chiaro) si vede lo stesso, e una retta qualunque dentro la foto non raccoglie niente.
    nb = RECT_CHUNK; nc = len(ss) // nb
    if nc < 30: return None
    Fc = F[:nc * nb].reshape(nc, nb, F.shape[1], 3).mean(1)
    gc = np.zeros(Fc.shape[:2], np.float32)
    dc = (Fc[:, 2:] - Fc[:, :-2]) / (2 * dt / k)
    gc[:, 1:-1] = np.sqrt((dc ** 2).sum(2))
    ssc = ss[:nc * nb].reshape(nc, nb).mean(1)
    fine_ss, fine_inter = ss, inter
    ii, ct, cw = peaks(gc, RECT_GRAD_C)
    ss = ssc; inter = (ss >= m) & (ss <= L - m)
    if inter.sum() < 25 or len(ii) < 12: return None
    cs = ss[ii] / k
    mi = inter[ii]
    n = int(inter.sum()); smid = (L / 2) / k
    # --- rette in fila: voto su (pendenza, posizione)
    best = []
    bins = np.arange(-RECT_WIN_IN - 1, RECT_WIN_OUT + 1.001, 0.25)
    for sl in np.linspace(-0.006, 0.006, 49):
        r = ct[mi] - sl * (cs[mi] - smid)
        h, _ = np.histogram(r, bins=bins)
        hs = np.convolve(h, np.ones(5), 'same')                               # +-0,6 px
        for j in np.where((hs[1:-1] >= hs[:-2]) & (hs[1:-1] > hs[2:]) & (hs[1:-1] >= 0.08 * n))[0] + 1:
            best.append((float(hs[j]), float(sl), float(bins[j] + 0.125)))
    if not best: return None
    best.sort(reverse=True)
    lines = []
    for sup, sl, r0 in best:
        if any(abs(r0 - l['r0']) < 1.6 for l in lines): continue
        # rifinitura robusta sui salti vicini (retta, o arco leggero se serve)
        res = ct - (r0 + sl * (cs - smid))
        inl = (np.abs(res) <= RECT_TOL) & mi
        x = (cs - smid) / max(1.0, L / k)
        co = np.array([0.0, sl * (L / k), r0])
        for it in range(4):
            if inl.sum() < 8: break
            c1 = np.polyfit(x[inl], ct[inl], 1, w=np.minimum(cw[inl], 6.0))
            co = np.array([0.0, c1[0], c1[1]])
            inl = (np.abs(ct - np.polyval(co, x)) <= RECT_TOL) & mi
        if inl.sum() >= 16:
            c2 = np.polyfit(x[inl], ct[inl], 2, w=np.minimum(cw[inl], 6.0))
            sag = abs(c2[0]) * 0.25
            if 0.35 <= sag <= 6.0:
                inl2 = (np.abs(ct - np.polyval(c2, x)) <= RECT_TOL) & mi
                if inl2.sum() >= 1.04 * inl.sum(): co, inl = c2, inl2
        if any(abs(float(co[2]) - l['r0']) < 1.2 for l in lines): continue    # la stessa retta trovata due volte
        alli = np.abs(ct - np.polyval(co, x)) <= RECT_TOL                    # anche vicino agli angoli
        prof = np.zeros(len(ss), bool); prof[ii[alli]] = True
        lines.append({'r0': float(co[2]), 'co': co, 'sup': float(prof[inter].mean()), 'prof': prof,
                      'rms': float(np.sqrt(np.mean((ct[inl] - np.polyval(co, x[inl])) ** 2))) if inl.any() else 9.0})
        if len(lines) >= 5: break
    lines = [l for l in lines if l['sup'] >= 0.08]
    # il fondo: quanto sostegno raccoglie una retta QUALUNQUE in questa finestra (trama della foto, grana): solo chi lo
    # supera di netto e' una cosa del bordo. E il bordo e' la prova piu' vicina a dove il contorno di prima metteva il
    # lato: quale salto e' la carta (e non il filo del taglio, l'ombra, l'orlo ingiallito) lo sa gia' lui, lato per lato;
    # qui si decide DOVE passa esattamente e che e' dritto.
    hs0 = np.convolve(np.histogram(ct[mi], bins=bins)[0], np.ones(5), 'same') / max(1, n)
    floor = float(np.median(hs0[4:-4]))
    sure = [l for l in lines if l['sup'] >= max(RECT_SURE, floor + RECT_OVER_FLOOR)]
    idx = np.where(inter)[0]; i0, i1 = int(idx[0]), int(idx[-1]) + 1
    core = inter[i0:i1]
    xc = (ss[i0:i1] / k - smid) / max(1.0, L / k)
    tg = tt / k; G = gc[i0:i1]
    loc = np.zeros_like(G, bool)
    loc[:, 1:-1] = (G[:, 1:-1] >= G[:, :-2]) & (G[:, 1:-1] > G[:, 2:]) & (G[:, 1:-1] >= RECT_GRAD_C)
    # Quale salto e' il bordo lo dice il contorno di prima: e' la prova piu' vicina a dove lui metteva il lato.
    near = [l for l in sure if abs(l['r0'] - RECT_OLD_IN) <= RECT_NEAR]
    rette = [(round(l['r0'], 1), round(l['sup'], 2)) for l in sorted(lines, key=lambda l: l['r0'])]
    base = {'L': L, 'u': u, 'n': nrm, 'A': A, 'smid': smid, 'ss': ss, 'rette': rette, 'fondo': round(floor, 2)}
    if not near:
        base.update(co=np.zeros(3), sup=0.0, rms=0.0, hole=0.0, r0=0.0, deciso=False, altre=[], ss=fine_ss,
                    eprof=np.ones(len(fine_ss), bool))
        return base
    edge = min(near, key=lambda l: abs(l['r0'] - RECT_OLD_IN))
    # --- IL BORDO SI SEGUE: una stampa non sta mai piatta del tutto sul vetro e il suo lato nella scansione e' una
    # curva dolce (pancia, punta che si alza), non una retta. La curva e' rigida: la muovono solo i salti che stanno
    # in fila per un lungo tratto, mai un dettaglio della foto. Dove il salto non si vede (foto chiara quanto il
    # coperchio) passa dritta da un tratto visto al successivo: niente morsi.
    tz, wz, z, jz = _rm_track(G, loc, tg, np.polyval(edge['co'], xc))
    seen = wz > 0
    sup = float(seen[core].mean())
    run = 0; gap = 0
    for v in seen[core]:
        run = 0 if v else run + 1; gap = max(gap, run)
    hole = gap / max(1, int(core.sum()))                                            # il tratto piu' lungo senza bordo visto
    # quanto e' netto il bordo: mezza larghezza del salto verso dentro. Dove la carta si alza dal vetro il bordo e'
    # sfocato e il punto giusto del taglio non e' piu' il colmo del salto: quel lato non si tocca.
    wd = _rm_widths(G, tg, jz, seen)
    ws = np.full(len(wd), float(np.median(wd[seen & core])) if (seen & core).any() else 9.0)
    ps = ss[i0:i1].astype(np.float64); pr = z.astype(np.float64); pz = pr.copy()
    ne = min(10, len(ps) // 3)
    sl = lambda a_, b_: float(np.clip(np.polyfit(a_, b_, 1)[0], -0.01 / k, 0.01 / k))
    base.update(ps=ps, pz=pr, sl0=sl(ps[:ne], pr[:ne]), sl1=sl(ps[-ne:], pr[-ne:]))
    # dove il bordo si vede, profilo per profilo (serve agli angoli): i salti fini che stanno sulla curva del salto
    onl = np.abs(ft - _rm_t(base, fs * k, k) / k) <= RECT_TOL
    eprof = np.zeros(len(fine_ss), bool); eprof[fi[onl]] = True
    eprof = cv2.dilate(eprof.astype(np.uint8)[None, :], np.ones((1, 5), np.uint8))[0] > 0         # +-4 px
    base.update(pz=pz, sl0=sl(ps[:ne], pz[:ne]), sl1=sl(ps[-ne:], pz[-ne:]), pr=pr)
    chord = pz - np.interp(ps, [ps[0], ps[-1]], [pz[0], pz[-1]])
    base.update(co=edge['co'], sup=sup, rms=float(np.sqrt(np.mean((tz - z)[seen] ** 2))) if seen.any() else 9.0,
                hole=hole, r0=float(np.median(pz)), deciso=True, eprof=eprof, ss=fine_ss, cover=seen, ssc=ss[i0:i1],
                freccia=float(chord[np.argmax(np.abs(chord))]), retta=edge['r0'], largo=float(np.median(ws)),
                lid=np.median(Fc[i0:i1][:, tg >= 9.0].reshape(-1, 3), 0) / np.float64([1.0, 1.5, 1.5]),
                largo_max=float(ws.max()),
                altre=[round(l['r0'] - edge['r0'], 1) for l in sure if l is not edge and l['r0'] > edge['r0']])
    return base


def _rm_whittaker(y, w, lam):
    """curva liscia per i punti y pesati w (dove w = 0 passa dritta): min sum w (y-z)^2 + lam sum (z'')^2"""
    n = len(y)
    D = np.zeros((n - 2, n)); r = np.arange(n - 2)
    D[r, r] = 1.0; D[r, r + 1] = -2.0; D[r, r + 2] = 1.0
    return np.linalg.solve(np.diag(w) + lam * (D.T @ D), w * y)


def _rm_ridge(G, loc, tg, z, tol):
    """per ogni tratto il salto piu' forte entro tol dalla curva z -> (t al decimo di px, peso, indice)"""
    n, nt = G.shape; rows = np.arange(n)
    Mx = np.where(loc & (np.abs(tg[None, :] - z[:, None]) <= tol), G, 0.0)
    j = np.clip(np.argmax(Mx, 1), 1, nt - 2); w = Mx[rows, j]
    a_, b_, c_ = G[rows, j - 1], G[rows, j], G[rows, j + 1]
    den = a_ - 2 * b_ + c_
    sub = np.where((w > 0) & (den < -1e-9), 0.5 * (a_ - c_) / np.where(den < -1e-9, den, -1.0), 0.0)
    return tg[j] + np.clip(sub, -0.5, 0.5) * (tg[1] - tg[0]), np.minimum(w, 3.0), j


def _rm_track(G, loc, tg, ref):
    """G (tratti, t) forza del salto; ref (tratti) dove passa la retta -> (t del salto, peso, curva liscia, indice)"""
    z = np.asarray(ref, np.float64).copy()
    for it in range(RECT_TRACK_ITERS):
        tz, wz, j = _rm_ridge(G, loc, tg, z, RECT_TUBE)
        z1 = _rm_whittaker(tz, wz + 1e-4, RECT_STIFF)
        wz = np.where(np.abs(tz - z1) <= RECT_TOL, wz, 0.0)                   # chi non sta sulla curva non la tira
        z1 = _rm_whittaker(tz, wz + 1e-4, RECT_STIFF)
        moved = float(np.max(np.abs(z1 - z))); z = z1
        if moved < 0.05: break
    tz, wz, j = _rm_ridge(G, loc, tg, z, RECT_TOL)
    return tz, wz, z, j


def _rm_widths(G, tg, j, on):
    """quanto e' largo il salto verso DENTRO: dal suo colmo a dove e' sceso a meta' (px)"""
    n, nt = G.shape; wd = np.zeros(n); dtg = float(tg[1] - tg[0])
    for i in np.where(on)[0]:
        pk = float(G[i, j[i]]); thr = 0.5 * pk; q = int(j[i])
        lim = max(1, q - int(round(12.0 / dtg)))
        while q > lim and G[i, q - 1] >= thr: q -= 1
        fr = (G[i, q] - thr) / max(1e-6, G[i, q] - G[i, q - 1]) if G[i, q - 1] < thr else 0.0
        wd[i] = (j[i] - q + min(1.0, max(0.0, fr))) * dtg
    return wd


def _rm_t(sd, s, k):
    """scostamento del bordo (px della tela) alla posizione s (px della tela) lungo il lato"""
    if 'pz' in sd:
        s = np.asarray(s, np.float64); ps, pz = sd['ps'], sd['pz']
        v = np.interp(s, ps, pz)
        v = np.where(s < ps[0], pz[0] + sd['sl0'] * (s - ps[0]), v)
        v = np.where(s > ps[-1], pz[-1] + sd['sl1'] * (s - ps[-1]), v)
        return v * k
    x = (s / k - sd['smid']) / max(1.0, sd['L'] / k)
    return np.polyval(sd['co'], x) * k


def _rect_model(img, M, ox, oy, P, dpi, info):
    """poligono (tela) -> lo stesso poligono con i MORSI riempiti (stessa tela), oppure None se non ce ne sono"""
    k = dpi / 600.0
    P = np.asarray(P, np.float64)
    if len(P) < 50 or img is None or img.ndim != 3: return None
    hull = cv2.convexHull(P.astype(np.float32))
    (cx, cy), (rw, rh), ra = cv2.minAreaRect(hull)
    if min(rw, rh) < 300 * k: return None
    areaP = 0.5 * abs(float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])))
    if areaP < 0.90 * rw * rh: info['rettangolo'] = 'forma non rettangolare (%.2f)' % (areaP / (rw * rh)); return None
    box = cv2.boxPoints(((cx, cy), (rw, rh), ra)).astype(np.float64)
    cen = np.float64([cx, cy])
    # verso di percorrenza con la normale verso fuori
    smp = _rm_sampler(img, M, ox, oy)
    sides = []
    for i in range(4):
        A, B = box[i], box[(i + 1) % 4]
        u = (B - A) / np.hypot(*(B - A)); nrm = np.float64([u[1], -u[0]])
        if (0.5 * (A + B) - cen) @ nrm < 0: nrm = -nrm
        # retta di partenza robusta: i punti del contorno di prima vicini a questo lato (i morsi non contano: mediana)
        dP = (P - A) @ nrm; sP = (P - A) @ u
        Ls = float(np.hypot(*(B - A)))
        near = (np.abs(dP) < 25 * k) & (sP > 0.08 * Ls) & (sP < 0.92 * Ls)
        if near.sum() >= 30:
            c1 = np.polyfit(sP[near], dP[near], 1)
            for _ in range(3):
                r = dP - np.polyval(c1, sP); g_ = near & (np.abs(r) <= max(1.5 * k, 2.0 * np.median(np.abs(r[near]))))
                if g_.sum() < 20: break
                c1 = np.polyfit(sP[g_], dP[g_], 1)
            A = A + nrm * float(np.polyval(c1, 0.0)); B = B + nrm * float(np.polyval(c1, Ls))
            u = (B - A) / np.hypot(*(B - A)); nrm2 = np.float64([u[1], -u[0]])
            nrm = nrm2 if nrm2 @ nrm > 0 else -nrm2
        sd = _rm_side(smp, A, B, nrm, k, i, info)
        if DEBUG_RECT is not None: DEBUG_RECT.setdefault('tutti', []).append(sd); DEBUG_RECT['smp'] = smp
        if sd is None: sides.append(None); continue
        if sd['deciso'] and (sd['sup'] < RECT_SEEN or sd['hole'] > RECT_MAX_GAP or sd['largo'] > RECT_SHARP):
            sd['deciso'] = False
            sd['perche'] = 'visto %d%%, vuoto %d%%, largo %.1f' % (round(100 * sd['sup']), round(100 * sd['hole']), sd['largo'])
        sides.append(sd)
    # OGNI LATO PROVATO DIVENTA LA SUA CURVA LISCIA. Il contorno di prima va punto per punto: su un lato dritto lascia
    # dentini di 1-2 px e, dove la foto al bordo e' chiara quanto il coperchio, MORSI profondi anche 2 mm (li' punto per
    # punto il bordo non si distingue, lungo tutto il lato si'). Guardata la stampa intera - lati dritti, e su questo
    # lato il bordo si vede per quasi tutta la lunghezza - il lato e' una linea sola: la curva del bordo, messa alla
    # stessa altezza a cui il contorno di prima stava in media (non si allarga e non si stringe).
    # Resta com'era solo un tratto dove il contorno si stacca molto dalla curva E li' il bordo sulla curva non si vede
    # (la carta puo' mancare davvero: strappo, tacca, punta alzata) e gli angoli, con la loro forma.
    n_p = len(P); rep = []                                                      # (indice da, indice a, punti nuovi)
    rip = []
    for i, sd in enumerate(sides):
        if sd is None or not sd['deciso']: rip.append(None); continue
        tP = (P - sd['A']) @ sd['n'] / k; uP = (P - sd['A']) @ sd['u']
        lo = 90 * k; hi = sd['L'] - 90 * k
        on = (uP > lo) & (uP < hi) & (tP > -RECT_BITE_MAX) & (tP < 12)
        idx = np.where(on)[0]
        if len(idx) < 50: rip.append(None); continue
        gaps = np.where(np.diff(idx) > 1)[0]
        if len(gaps) and idx[0] == 0 and idx[-1] == n_p - 1:                    # il lato passa per l'indice 0
            g_ = gaps[np.argmax(np.diff(idx)[gaps])]; idx = np.concatenate([idx[g_ + 1:], idx[:g_ + 1]])
        d0 = tP[idx] - _rm_t(sd, uP[idx], k) / k
        ok0 = np.abs(d0) <= 2.5                                                 # i tratti buoni stanno accanto al salto
        if ok0.sum() < max(30, 0.15 * len(d0)): rip.append(None); continue
        delta = float(np.median(d0[ok0]))                                       # dove sta il contorno rispetto al salto
        # verso gli angoli il lato continua finche' il contorno sta sulla curva (poi comincia l'angolo, che resta suo)
        def grow(j, step):
            out = []
            for _ in range(int(80 * k)):
                j = (j + step) % n_p
                if not (12 * k < uP[j] < sd['L'] - 12 * k) or abs(tP[j] - _rm_t(sd, uP[j], k) / k - delta) > 1.2: break
                out.append(j)
            return out
        pre = grow(int(idx[0]), -1)[::-1]; post = grow(int(idx[-1]), +1)
        idx = np.concatenate([np.array(pre, int), idx, np.array(post, int)]).astype(int)
        dif = tP[idx] - _rm_t(sd, uP[idx], k) / k - delta
        vis = np.interp(uP[idx], sd['ssc'], sd['cover'].astype(np.float64)) > 0.5
        keep_ = np.zeros(len(idx), bool)                                        # punti che restano del contorno di prima
        nl, lab_ = cv2.connectedComponents((np.abs(dif) > 1.2).astype(np.uint8)[None, :]); lab_ = lab_[0]
        fatti = 0; lasciati = 0; fondo_max = 0.0; lid_ = sd['lid']; w3_ = np.float64([1.0, 1.5, 1.5]); comps = []
        for c_ in range(1, nl):
            w = np.where(lab_ == c_)[0]; depth = float(np.abs(dif[w]).max())
            lung = float(uP[idx[w]].max() - uP[idx[w]].min())
            inward = float(dif[w].min()) < -1.2
            seen_f = float(vis[w].mean())
            # un dentino (corto, basso) lo liscia la curva; tutto il resto si rifa' solo se li' il bordo SI VEDE sulla curva
            ok_ = (depth < RECT_BITE_MIN and lung <= 30 * k) or seen_f >= RECT_BITE_SEEN
            # lungo e basso non e' un morso: e' che curva e contorno non sono d'accordo su dove sta il bordo (bordo
            # debole, cielo chiaro come il coperchio: CS_0461). Li' non c'e' niente da correggere con sicurezza.
            if lung > 150 * k and depth < 12.0: ok_ = False
            if ok_ and inward:
                # quello che entra nel taglio dev'essere carta. Non il coperchio (stesso colore del coperchio), e non
                # l'OMBRA sul coperchio di un lato che rientra davvero (CS_0392): tinta del coperchio, piu' scura,
                # diversa dalla carta accanto.
                dp = w[dif[w] < -1.2]; jj_ = idx[dp]
                c_in = np.median(smp(P[jj_] - (3.5 * k) * sd['n'][None, :]), 0)
                tf_ = (_rm_t(sd, uP[jj_], k) / k + delta + 0.5 * dif[dp]) * k   # a meta' di quello che si aggiunge
                c_fi = np.median(smp(sd['A'][None, :] + np.outer(uP[jj_], sd['u']) + np.outer(tf_, sd['n'])), 0)
                chroma = float(np.hypot(*(c_fi[1:] - lid_[1:])))
                if abs(c_fi[0] - lid_[0]) < 3.0 and chroma < 2.0 and not (seen_f >= 0.8 and depth >= 12.0): ok_ = False
                elif (c_fi[0] < lid_[0] - 6.0 and chroma < 1.5 and float(np.sqrt((((c_fi - c_in) * w3_) ** 2).sum())) > 6.0): ok_ = False
            comps.append((w, ok_, depth, inward, seen_f))
        # LA STAMPA DECIDE QUANTO FIDARSI. Se su questo lato tutto quello che il contorno fa di diverso dalla curva e'
        # spiegato (dentini, morsi col bordo che si vede), il lato e' REGOLARE: diventa una linea sola. Se invece in
        # qualche punto il contorno fa una cosa sua che la curva non spiega (carta consumata, taglio a mano, strappo,
        # punta alzata), il lato e' IRREGOLARE e l'attenzione sale: resta fedele punto per punto com'era, e si
        # riempiono soltanto i morsi profondi con la prova piena.
        regolare = all(ok_ for _, ok_, _, _, _ in comps)
        if not regolare: keep_[:] = True
        for w, ok_, depth, inward, seen_f in comps:
            if regolare:
                fatti += int(depth >= RECT_BITE_MIN); fondo_max = max(fondo_max, depth if depth >= RECT_BITE_MIN else 0.0)
            elif ok_ and inward and depth >= RECT_BITE_DEEP and seen_f >= RECT_BITE_SEEN:
                keep_[w] = False; fatti += 1; fondo_max = max(fondo_max, depth)
            elif not ok_: lasciati += 1
        brk = np.concatenate([[False], np.diff(idx) % n_p != 1])                # dove il contorno salta (fa altro): si spezza li'
        keep_ |= brk; keep_[:-1] |= brk[1:]
        # tratti da rifare: tra due punti che restano (i capi del lato, o i capi di un tratto lasciato)
        keep_[0] = keep_[-1] = True
        kp = np.where(keep_)[0]; lung_rif = 0.0
        for a_, b_ in zip(kp[:-1], kp[1:]):
            if b_ - a_ < 4 or brk[a_ + 1:b_ + 1].any(): continue
            ja, jb = int(idx[a_]), int(idx[b_])
            sa_, sb_ = float(uP[ja]), float(uP[jb]); span = abs(sb_ - sa_)
            if span < 6 * k: continue
            sN = np.linspace(sa_, sb_, max(3, int(span / k) + 1))[1:-1]
            ea = float(np.clip(dif[a_], -2.5, 2.5)); eb = float(np.clip(dif[b_], -2.5, 2.5)); fade = max(1.0, min(12.0 * k, span / 2))
            tN = _rm_t(sd, sN, k) / k + delta + ea * np.clip(1 - np.abs(sN - sa_) / fade, 0, 1) ** 2 + eb * np.clip(1 - np.abs(sN - sb_) / fade, 0, 1) ** 2
            rep.append((ja, jb, sd['A'][None, :] + np.outer(sN, sd['u']) + np.outer(tN * k, sd['n'])))
            lung_rif += span
        rip.append({'morsi': fatti, 'lasciati': lasciati, 'fondo': round(fondo_max, 1), 'visto': round(sd['sup'], 2),
                    'regolare': bool(regolare), 'rifatto': round(lung_rif / sd['L'], 2), 'scarto': round(sd['rms'], 2), 'freccia': round(sd['freccia'], 1),
                    'dal_salto': round(delta, 1)})
    if DEBUG_RECT is not None: DEBUG_RECT.update(sides=sides, P=P)
    stato = [r if r is not None else ((sides[i] or {}).get('perche', 'senza prova del bordo') if sides[i] is not None else 'nessuna retta')
             for i, r in enumerate(rip)]
    if not rep:
        info['rettangolo'] = 'nessun lato provato %s' % stato; return None
    # si rimonta il contorno: i tratti rifatti al posto dei punti di prima, nell'ordine del contorno
    keep = np.ones(n_p, bool); ins = {}
    for ja, jb, pts in rep:
        j = (ja + 1) % n_p
        while j != jb: keep[j] = False; j = (j + 1) % n_p
        ins[ja] = pts
    out = []
    for j in range(n_p):
        if keep[j]: out.append(P[j][None, :])
        if j in ins: out.append(ins[j])
    Q = np.vstack(out)
    areaQ = 0.5 * abs(float(np.sum(Q[:, 0] * np.roll(Q[:, 1], -1) - np.roll(Q[:, 0], -1) * Q[:, 1])))
    if not (0.995 <= areaQ / max(areaP, 1.0) <= 1.08):
        info['rettangolo'] = 'area diversa (%.3f)' % (areaQ / max(areaP, 1.0)); return None
    def nome(n_):
        return 'alto' if n_[1] < -0.7 else 'basso' if n_[1] > 0.7 else 'destra' if n_[0] > 0.7 else 'sinistra'
    info['rettangolo'] = {'morsi': sum(r['morsi'] for r in rip if r), 'lati': stato, 'area': round(areaQ / max(areaP, 1.0), 4),
                          'rifatti': [nome(sides[i]['n']) for i, r in enumerate(rip) if r and r['rifatto'] >= 0.5]}
    if DEBUG_RECT is not None: DEBUG_RECT.update(Q=Q)
    return Q


VECTOR_EDGE = True
# (4.26) NIENTE SCALINI sui lati dritti. Le onde del lato (rj) passavano da un filtro mediano, che tiene i salti netti: un
# lato misurato 2-3 px piu' in la' per un tratto diventava un gradino di 2-3 px su ~50 px (CS_0467-0469). Adesso dopo il
# mediano c'e' una media lunga (sigma 12 campioni = ~2,5 mm): le onde vere restano, i salti diventano rampe invisibili.
VEC_SMOOTH = 12.0
VEC_DEAD = 0.75
# (4.26) "forma vera" di _clean_sides: un voto conta come carta fatta cosi' solo oltre 2,5 px (era 1,3: il rumore della
# misura bastava) e lo spostamento si raccorda su ~20 px per lato (era 5: un gradino di 1-2 px su 15 px).
CLEAN_REAL_MIN = 2.5
CLEAN_REAL_SIG = 20.0
VECTOR_DPI = (400, 800)     # la rifinitura dei lati lavora tra questi dpi (la BOZZA del laboratorio la prova anche sotto)
CURVE_EDGE = True


def _poly_cut(img, out, al, M, ox, oy, P, dpi=None, info=None):
    """poligono (coordinate della tela di prima) -> (tela, maschera disegnata a 4x, trasformazione). Se il poligono esce
    dalla tela di prima se ne fa una piu' larga con la stessa geometria; i pixel vengono dalla scansione."""
    H, W = al.shape
    # ---- tela: se il poligono esce da quella di prima, si rifa' piu' larga (stessa geometria, pixel di prima dentro)
    e = int(max(0, np.ceil(max(-P[:, 0].min(), -P[:, 1].min(), P[:, 0].max() - (W - 1), P[:, 1].max() - (H - 1))))) + 2
    A = M @ np.array([[1, 0, ox - e], [0, 1, oy - e], [0, 0, 1]], np.float64)
    W2, H2 = W + 2 * e, H + 2 * e
    big = cv2.warpPerspective(img, A, (W2, H2), flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    # (3.64) i pixel sono TUTTI quelli della scansione (una sola trasformazione, dentro identici a prima): i ritocchi di
    # colore che i passaggi precedenti facevano sul loro bordo (toppe, anellini chiari a pochi px dal bordo) non servono
    # piu', il bordo adesso e' un altro
    # maschera dal poligono, a 4x, solo sulla fascia del bordo (dentro e' piena)
    up = 4
    Pe = P + e
    al2 = np.zeros((H2, W2), np.uint8)
    cv2.fillPoly(al2, [np.round(Pe * 16).astype(np.int32)], 255, lineType=cv2.LINE_8, shift=4)
    T_ = 256
    for ty in range(0, H2, T_):
        for tx in range(0, W2, T_):
            blk = al2[ty:ty + T_, tx:tx + T_]
            if blk.min() == blk.max(): continue
            hh, ww = blk.shape
            can = np.zeros((hh * up, ww * up), np.uint8)
            cv2.fillPoly(can, [np.round(((Pe - [tx, ty]) + 0.5) * up * 16 - 8).astype(np.int32)], 255, lineType=cv2.LINE_8, shift=4)
            al2[ty:ty + hh, tx:tx + ww] = cv2.resize(can, (ww, hh), interpolation=cv2.INTER_AREA)
    if RIM_COLOUR:
        # (3.64) COLORE DEL BORDO: i pixel a cavallo del bordo sono un miscuglio di carta e coperchio (su fondo scuro
        # si vede come un filo chiaro). Si ricava il colore della sola carta con la stima multilivello del primo piano
        # (Germer et al. 2020, quella di PyMatting), a tasselli lungo il bordo. Dentro non cambia niente.
        try:
            g_ = 24
            for ty in range(0, H2, T_):
                for tx in range(0, W2, T_):
                    blk = al2[ty:ty + T_, tx:tx + T_]
                    if blk.min() == blk.max(): continue
                    y0_, y1_, x0_, x1_ = max(ty - g_, 0), min(ty + T_ + g_, H2), max(tx - g_, 0), min(tx + T_ + g_, W2)
                    a_ = al2[y0_:y1_, x0_:x1_].astype(np.float32) / 255.0
                    am = cv2.GaussianBlur(a_, (0, 0), 0.8)                     # il miscuglio ottico e' un po' piu' largo del bordo disegnato
                    z = (am > 0.02) & (am < 0.98) & (a_ > 0)
                    z[:ty - y0_] = False; z[ty - y0_ + blk.shape[0]:] = False; z[:, :tx - x0_] = False; z[:, tx - x0_ + blk.shape[1]:] = False
                    if not z.any(): continue
                    sub = big[y0_:y1_, x0_:x1_]
                    F_ = _fg_ml(sub.astype(np.float32) / 255.0, am)
                    sub[z] = np.clip(F_[z] * 255.0 + 0.5, 0, 255).astype(np.uint8)
        except MemoryError: raise
        except Exception: pass
    ys, xs = np.where(al2 > 0)
    ya, yb, xa, xb = max(ys.min() - 2, 0), min(ys.max() + 3, H2), max(xs.min() - 2, 0), min(xs.max() + 3, W2)
    return big[ya:yb, xa:xb], al2[ya:yb, xa:xb], (M, ox - e + xa, oy - e + ya)


RIM_COLOUR = True


LEVEL = True              # (3.66) la stampa finita si mette in bolla sui suoi lati veri


def _side_tilt(pts, k=1.0):
    """Di quanto e' storta la stampa: pts = contorno chiuso (N, 2) nello spazio della stampa gia' raddrizzata.
    Per ogni lato (la parte centrale, senza gli angoli) una retta robusta: sui dentelli passa in mezzo, un angolo rotto
    o un pezzo mancante non la sposta. -> (gradi, in senso orario sullo schermo; elenco [(lato, gradi, lunghezza, scarto)])"""
    x, y = pts[:, 0], pts[:, 1]
    x0, x1, y0, y1 = x.min(), x.max(), y.min(), y.max(); W = x1 - x0; H = y1 - y0
    est = []
    for nm, sel, u, v, sg in (('alto', (y < y0 + min(0.1 * H, 70 * k)) & (x > x0 + 0.15 * W) & (x < x1 - 0.15 * W), x, y, 1),
                              ('basso', (y > y1 - min(0.1 * H, 70 * k)) & (x > x0 + 0.15 * W) & (x < x1 - 0.15 * W), x, y, 1),
                              ('sinistra', (x < x0 + min(0.1 * W, 70 * k)) & (y > y0 + 0.15 * H) & (y < y1 - 0.15 * H), y, x, -1),
                              ('destra', (x > x1 - min(0.1 * W, 70 * k)) & (y > y0 + 0.15 * H) & (y < y1 - 0.15 * H), y, x, -1)):
        if sel.sum() < 60: continue
        uu = u[sel].astype(np.float64); vv = v[sel].astype(np.float64); m = np.ones(len(uu), bool); a = 0.0; mad = 99.0
        for _ in range(4):
            a, b = np.polyfit(uu[m], vv[m], 1); r = vv - (a * uu + b); mad = float(np.median(np.abs(r[m]))) + 1e-6
            m = np.abs(r) <= max(2.5 * 1.4826 * mad, 0.8)
            if m.sum() < 40: break
        if m.sum() < 40: continue
        est.append((nm, sg * math.degrees(math.atan(a)), float(uu.max() - uu.min()), mad))
    if len(est) < 2: return 0.0, est
    A = np.array([e[1] for e in est]); w = np.array([e[2] / (1.0 + e[3]) for e in est])
    # stampa tagliata a mano: i lati non sono mai a squadra al decimo di grado. La media pesata (lati lunghi e netti
    # contano di piu') la mette in bolla senza appoggiarla a un lato solo. Lati troppo in disaccordo: non si tocca.
    if A.max() - A.min() > 2.5: return 0.0, est
    return float((A * w).sum() / w.sum()), est


def _level_poly(P, M, ox, oy, dpi, info):
    """(3.66) IN BOLLA. L'angolo del raddrizzamento veniva dal rettangolo della stampa trovato a bassa risoluzione: bastava
    un'ombra o un angolo rotto per sbagliarlo anche di un grado e mezzo (CS_0459: scontorno giusto, foto storta). Adesso
    che il contorno e' quello vero, l'angolo si misura sui suoi lati e la stampa si gira di quel tanto. Costa niente: i
    pixel vengono comunque dalla scansione con una sola trasformazione, a cui si aggiunge la rotazione.
    -> (P ruotato, M, ox, oy) da passare a _poly_cut. Ovali e tondi non si toccano (non hanno lati)."""
    if not LEVEL: return P, M, ox, oy
    k = dpi / 600.0
    try:
        x0, y0 = P.min(0); x1, y1 = P.max(0)
        area = 0.5 * abs(float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])))
        if area < 0.9 * (x1 - x0) * (y1 - y0): info['bolla'] = 'non rettangolare: resta'; return P, M, ox, oy
        t, est = _side_tilt(P, k)
        info['lati'] = [(e[0], round(e[1], 2)) for e in est]
        # (3.73) STAMPA A PARALLELOGRAMMA. Le stampe di laboratorio su carta in rotolo hanno i lati lunghi paralleli (i
        # bordi del rotolo) e i lati corti tagliati dalla taglierina, a volte fuori squadra di mezzo grado o piu'
        # (CS_0460 e CS_0461: 0,7 gradi, 1,2 mm su 10 cm). Li' la media dei quattro lati lasciava storti TUTTI i lati
        # (0,3 gradi i lunghi, 0,45 i corti). La foto e' stampata dritta rispetto ai lati lunghi: si mette in bolla su
        # quelli, e i corti restano inclinati come sono davvero. Vale solo quando e' chiaro: due coppie di lati
        # paralleli tra loro (entro 0,3 gradi), in disaccordo di almeno 0,45, e un lato nettamente piu' lungo.
        try:
            E = {e[0]: e for e in est}
            if len(E) == 4:
                hz, vt = (E['alto'], E['basso']), (E['sinistra'], E['destra'])
                lh, lv = (hz[0][2] + hz[1][2]) / 2.0, (vt[0][2] + vt[1][2]) / 2.0
                lg, sh_ = (hz, vt) if lh >= lv else (vt, hz)
                # (4.27) LA BOLLA SI PRENDE DAL LATO LUNGO: e' il piu' lungo da misurare (l'angolo esce piu' preciso) e la foto
                # e' stampata dritta rispetto a lui. Basta che i due lati lunghi siano d'accordo tra loro; i corti contano
                # solo se i lunghi non si leggono (prima: solo con una stampa vistosamente fuori squadra).
                if max(lh, lv) >= 1.05 * min(lh, lv) and abs(lg[0][1] - lg[1][1]) <= 0.40:
                    wl = [e[2] / (1.0 + e[3]) for e in lg]
                    tl = (lg[0][1] * wl[0] + lg[1][1] * wl[1]) / (wl[0] + wl[1]); ts = (sh_[0][1] + sh_[1][1]) / 2.0
                    t = float(tl); info['bolla_da'] = 'lato lungo'
                    if abs(tl - ts) >= 0.2: info['squadra'] = round(float(ts - tl), 2)       # di quanto i lati corti sono fuori squadra
        except Exception:
            pass
        if abs(t) < 0.03 or abs(t) > 6.0:
            info['bolla'] = "gia' dritta" if abs(t) < 0.03 else 'lati in disaccordo o troppo storta: resta'
            return P, M, ox, oy
        c = np.float64([(x0 + x1) / 2.0, (y0 + y1) / 2.0])
        th = math.radians(t); ca, sa = math.cos(th), math.sin(th)
        R = np.float64([[ca, sa], [-sa, ca]])                                  # porta la direzione dei lati sull'asse
        P2 = (P - c) @ R.T + c
        Ti = np.eye(3); Ti[:2, :2] = R.T; Ti[:2, 2] = c - R.T @ c              # dalla tela nuova a quella di prima
        M2 = np.asarray(M, np.float64) @ np.array([[1, 0, ox], [0, 1, oy], [0, 0, 1]], np.float64) @ Ti
        info['bolla'] = round(t, 2)
        return P2, M2, 0.0, 0.0
    except Exception as e:
        info['bolla'] = 'errore: %s' % e
        return P, M, ox, oy


def _fg_ml(img, alpha, reg=1e-5, n_small=10, n_big=2, small=32, gw=1.0):
    """Stima multilivello del primo piano (Germer, Uelwer, Conrad, Harmeling 2020: e' estimate_foreground_ml di PyMatting,
    riscritta con numpy cosi' non servono numba ne' altri pacchetti). Ogni pixel e' alpha*F + (1-alpha)*B: si cercano F
    (carta) e B (coperchio) lisci dove alpha non cambia, dal livello piu' piccolo a quello pieno.
    img float32 0..1 (h, w, 3), alpha float32 0..1 -> F float32 0..1."""
    img = np.ascontiguousarray(img, np.float32); alpha = np.ascontiguousarray(alpha, np.float32)
    h0, w0 = alpha.shape
    fm = alpha > 0.9; bm = alpha < 0.1
    F = (img[fm].sum(0) / (fm.sum() + 1e-5)).reshape(1, 1, 3).astype(np.float32)
    B = (img[bm].sum(0) / (bm.sum() + 1e-5)).reshape(1, 1, 3).astype(np.float32)
    nl = max(1, int(np.ceil(np.log2(max(w0, h0)))))
    for lv in range(nl + 1):
        w = max(1, int(round(w0 ** (lv / nl)))); h = max(1, int(round(h0 ** (lv / nl))))
        ys = np.minimum(np.arange(h) * h0 // h, h0 - 1); xs = np.minimum(np.arange(w) * w0 // w, w0 - 1)
        im = img[ys][:, xs]; a0 = alpha[ys][:, xs]
        yp = np.minimum(np.arange(h) * F.shape[0] // h, F.shape[0] - 1); xp = np.minimum(np.arange(w) * F.shape[1] // w, F.shape[1] - 1)
        F = F[yp][:, xp].copy(); B = B[yp][:, xp].copy()
        a1 = 1.0 - a0
        ap = np.pad(a0, 1, mode='edge')
        ws = [(reg + gw * np.abs(a0 - ap[1:-1, :-2]))[..., None], (reg + gw * np.abs(a0 - ap[1:-1, 2:]))[..., None],
              (reg + gw * np.abs(a0 - ap[:-2, 1:-1]))[..., None], (reg + gw * np.abs(a0 - ap[2:, 1:-1]))[..., None]]
        sw = (ws[0] + ws[1] + ws[2] + ws[3])[..., 0]
        a00 = a0 * a0 + sw; a01 = a0 * a1; a11 = a1 * a1 + sw
        inv = 1.0 / (a00 * a11 - a01 * a01)
        b00 = (inv * a11)[..., None]; b01 = (-inv * a01)[..., None]; b11 = (inv * a00)[..., None]
        a0c = a0[..., None]; a1c = a1[..., None]
        ai0 = a0c * im; ai1 = a1c * im                     # (4.86) uguali a ogni giro: si calcolano una volta (stessi numeri)
        def pad1(X):                                       # come np.pad(..., 'edge'), molto piu' svelto
            if X.dtype == np.float32 and X.shape[2] == 3:
                return cv2.copyMakeBorder(np.ascontiguousarray(X), 1, 1, 1, 1, cv2.BORDER_REPLICATE).reshape(X.shape[0] + 2, X.shape[1] + 2, 3)
            return np.pad(X, ((1, 1), (1, 1), (0, 0)), mode='edge')
        tmp = np.empty(im.shape, np.float32)
        def acc(a0_, Xp):                                  # (5.0) = a0_ + ws0*X[..] + ws1*X[..] + ...: stesse operazioni nello
            r_ = np.multiply(ws[0], Xp[1:-1, :-2])         # stesso ordine (stessi numeri al bit), senza i temporanei
            np.add(a0_, r_, out=r_)
            for wk, sl in ((ws[1], Xp[1:-1, 2:]), (ws[2], Xp[:-2, 1:-1]), (ws[3], Xp[2:, 1:-1])):
                np.multiply(wk, sl, out=tmp); np.add(r_, tmp, out=r_)
            return r_
        for _ in range(n_small if (w <= small and h <= small) else n_big):
            Fp = pad1(F); Bp = pad1(B)
            r0 = acc(ai0, Fp); r1 = acc(ai1, Bp)
            F = np.multiply(b00, r0); np.multiply(b01, r1, out=tmp); np.add(F, tmp, out=F); np.clip(F, 0, 1, out=F)
            B = np.multiply(b01, r0, out=r0); np.multiply(b11, r1, out=tmp); np.add(B, tmp, out=B); np.clip(B, 0, 1, out=B)
    return F


def _v_medfilt(x, w):
    if len(x) < 3: return x.copy()
    w = min(w, (len(x) - 1) // 2)
    if w < 1: return x.copy()
    p = np.concatenate([np.full(w, x[0]), x, np.full(w, x[-1])])
    return np.median(np.lib.stride_tricks.sliding_window_view(p, 2 * w + 1), 1)


def _v_gauss(x, s):
    r = int(max(1, 3 * s)); t = np.arange(-r, r + 1); kk = np.exp(-0.5 * (t / s) ** 2); kk /= kk.sum()
    p = np.concatenate([np.full(r, x[0]), x, np.full(r, x[-1])])
    return np.convolve(p, kk, mode='valid')


_VF = None


def _vector_finish(img, out, al, dpi, tr, info=None, dbg=None):
    """(4.86) come _vector_finish_run, ma nel laboratorio un risultato gia' calcolato con gli STESSI ingressi (grezza,
    taglio, dpi, trasformazione e le sole regolazioni che legge: bolla, lati, dpi del vettore, 'dritta' chiesta) si
    riprende identico invece di rifarlo (2-5 s). Non scrive in LAST_CUT: solo il suo info, che si ripete uguale."""
    global _VF
    key = None
    if dbg is not None or info is None: return _vector_finish_run(img, out, al, dpi, tr, info, dbg)
    if CUTAT_MEMO:
        try:
            import hashlib
            h = hashlib.blake2b(digest_size=20)
            for a_ in (img, out, al):
                h.update(np.ascontiguousarray(a_).data); h.update(repr((a_.shape, str(a_.dtype))).encode())
            trr = None if tr is None else (np.asarray(tr[0], np.float64).tobytes(), repr(tr[1:]))
            h.update(repr((float(dpi), trr, dict(info), FORCE == 'dritta', LEVEL, RECT_MODEL, VECTOR_DPI)).encode())
            key = h.hexdigest()
            with _CUTAT_LOCK:
                if _VF is None:
                    from collections import OrderedDict
                    _VF = OrderedDict()
                hit = _VF.get(key)
                if hit is not None: _VF.move_to_end(key)
            if hit is not None:
                r, inf = _deep(hit)
                info.clear(); info.update(inf)
                return r
        except Exception:
            key = None
    r = _vector_finish_run(img, out, al, dpi, tr, info)
    if key is not None:
        try:
            v = _deep((r, dict(info)))
            with _CUTAT_LOCK:
                _VF[key] = v
                def mb(x): return sum(a.nbytes for a in (x[0] or ()) if isinstance(a, np.ndarray)) / 2 ** 20
                while len(_VF) > 1 and sum(mb(x) for x in _VF.values()) > 300: _VF.popitem(last=False)
        except Exception:
            pass
    return r


def _vector_finish_run(img, out, al, dpi, tr, info=None, dbg=None):
    """(3.62) CONTORNO VETTORIALE. Ultimo passo dello scontorno, sulla scansione piena: il contorno si rifa' pulito.
    - Ogni lato dritto si misura su una striscia raddrizzata: il bordo e' il FILO della carta (l'ultima riga con grana
      andando verso fuori), a gruppi di ~2 mm. Sui voti passa una retta robusta: il lato diventa quella retta, piu' le
      onde vere e lunghe (oltre ~1 px per almeno ~5 mm). Niente scalini, niente pezzetti.
    - Sopra e sotto la fascia liscia e piu' scura del coperchio oltre il filo (spessore del cartoncino, ombra) resta
      fuori su TUTTO il lato; se invece il filo sta oltre il contorno di prima e in mezzo c'e' la foto, il lato esce.
    - Tacche finte (dentro c'e' carta) si chiudono; quelle vere (dentro c'e' il coperchio) restano.
    - Angoli: l'arco di prima, spostato come i due lati e tagliato sulle loro rette; se il contorno di prima aveva
      mangiato l'angolo e li' c'e' carta fino all'incrocio delle rette, l'angolo torna vivo.
    - La maschera si disegna dal poligono a 4x: bordo liscio. Lati non dritti (ovali, dentelli): restano com'erano.
    -> (out, alpha, tr) oppure None se non c'e' niente da rifare."""
    info = {} if info is None else info
    M, ox, oy = tr
    M = np.asarray(M, np.float64)
    if M.shape == (2, 3): M = np.vstack([M, [0, 0, 1]])
    H, W = al.shape
    k = dpi / 600.0
    m = (al > 127).astype(np.uint8)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    if len(c) < 400: return None
    seg = np.hypot(*np.diff(np.vstack([c, c[:1]]), axis=0).T); cum = np.concatenate([[0], np.cumsum(seg)])
    t = np.arange(0, cum[-1], 1.0); cc = np.vstack([c, c[:1]])
    pts = np.stack([np.interp(t, cum, cc[:, 0]), np.interp(t, cum, cc[:, 1])], 1)
    pts = _smooth_closed(pts, 1.0)
    n = len(pts)
    def normals(P, sig, lag):
        ps = _smooth_closed(P, sig)
        tg = np.roll(ps, -lag, 0) - np.roll(ps, lag, 0)
        nr = np.stack([tg[:, 1], -tg[:, 0]], 1); nr /= (np.linalg.norm(nr, axis=1, keepdims=True) + 1e-9)
        return nr
    nrm = normals(pts, 8 * k, 8)
    q = np.round(pts + 4 * nrm).astype(int)
    if (m[np.clip(q[:, 1], 0, H - 1), np.clip(q[:, 0], 0, W - 1)] > 0).mean() > 0.5: nrm = -nrm; flip = True
    else: flip = False
    x0, y0 = pts.min(0); x1, y1 = pts.max(0)

    def sample(P):                                              # punti (tela) -> Lab dalla scansione
        Q = (P + np.float64([ox, oy])).reshape(-1, 1, 2)
        p = cv2.perspectiveTransform(Q, M).reshape(-1, 2).astype(np.float32)
        v = cv2.remap(img, p[:, 0].reshape(1, -1), p[:, 1].reshape(1, -1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return cv2.cvtColor((v / 255.0).astype(np.float32), cv2.COLOR_BGR2LAB)[0]

    ds = np.arange(-22.0, 18.01, 0.5) * k
    half, step = int(round(25 * k)), max(1, int(round(5 * k)))
    sides = {}
    # (4.42) se tre lati sono dritti e il quarto no solo perche' il contorno di prima li' balla (ombra del bordo, carta
    # chiara come il coperchio: CS_0493), una stampa dritta ha anche il quarto lato dritto: si rifa' anche lui, con
    # una retta robusta e il filo della carta cercato come sugli altri, invece di tenere il contorno che balla.
    _specs = (('t', 1, 0, y0, -1.0), ('b', 1, 0, y1, 1.0), ('l', 0, 1, x0, -1.0), ('r', 0, 1, x1, 1.0))
    for relax in (False, True):
      if relax and (len(sides) < 3 or not FOURTH_SIDE): break
      for name, pos, alo, edge, sgn in _specs:
          if relax and name in sides: continue
          span = (x1 - x0) if alo == 0 else (y1 - y0); depth = (y1 - y0) if pos == 1 else (x1 - x0)
          lo_a = (x0 if alo == 0 else y0); hi_a = (x1 if alo == 0 else y1)
          band = (np.abs(pts[:, pos] - edge) < 0.06 * depth) & (nrm[:, pos] * sgn > 0.3)
          cen = band & (pts[:, alo] > lo_a + 0.07 * span) & (pts[:, alo] < hi_a - 0.07 * span)
          if cen.sum() < 200 * k: continue
          A_, P_ = pts[cen, alo], pts[cen, pos]
          g = np.ones(len(A_), bool)
          for _ in range(8 if relax else 5):
              if g.sum() < 50: break
              a_, b_ = np.polyfit(A_[g], P_[g], 1)
              r = P_ - (a_ * A_ + b_)
              g = np.abs(r) <= (max(3.0 * k, 2.5 * float(np.median(np.abs(r[g])))) if relax else 3.0 * k)
          if relax:
              for _ in range(4):
                  if g.sum() < 50: break
                  a_, b_ = np.polyfit(A_[g], P_[g], 1); r = P_ - (a_ * A_ + b_); g = np.abs(r) <= max(3.0 * k, 1.5 * float(np.median(np.abs(r[g]))))
          if g.sum() < 50: continue
          r = P_ - (a_ * A_ + b_)
          # lato DENTELLATO (o strappato fitto): onde corte e continue attorno alla retta. Li' non si tocca niente, e
          # una stampa dentellata lo e' su tutti i lati: si lascia tutta com'era (CS_0409, CS_0421).
          rough = float(np.mean(np.abs(r - _v_medfilt(r, int(50 * k))) > 1.5 * k))
          if rough > 0.4 and FORCE != 'dritta' and not relax: info['esito'] = 'bordo dentellato: resta'; return None
          if relax:
              # il quarto lato: il contorno puo' ballare (fino a ~1 mm), ma la gran parte deve stare vicino alla retta
              if np.mean(np.abs(r) <= 25 * k) < 0.7: continue
          elif np.mean(np.abs(r) <= 10 * k) < 0.75 or np.mean(np.abs(r) <= 3.0 * k) < 0.5: continue          # lato non dritto
          # catena: il pezzo continuo del contorno che fa questo lato
          ci = np.where(cen)[0]; mid = ci[np.argmin(np.abs(pts[ci, alo] - 0.5 * (lo_a + hi_a)))]
          fw = []; i = mid
          for _ in range(n):
              i = (i + 1) % n
              if not band[i] or i == mid: break
              fw.append(i)
          bw = []; i = mid
          for _ in range(n):
              i = (i - 1) % n
              if not band[i] or i == mid: break
              bw.append(i)
          ch = np.array(bw[::-1] + [mid] + fw)
          off = sgn * (pts[ch, pos] - (a_ * pts[ch, alo] + b_))                # > 0 = fuori dalla retta di prima
          # punti di tangenza: dove comincia l'angolo (la direzione gira e non torna)
          okd = (nrm[ch, pos] * sgn >= 0.9945)
          run = int(30 * k)
          def first_run(v):
              cnt = 0
              for j, o in enumerate(v):
                  cnt = cnt + 1 if o else 0
                  if cnt >= run: return j - run + 1
              return None
          iA = first_run(okd); iB_ = first_run(okd[::-1])
          if iA is None or iB_ is None: continue
          iB = len(ch) - 1 - iB_
          if iB - iA < 200 * k: continue
          ua, ub = pts[ch[iA], alo], pts[ch[iB], alo]
          inc = ub > ua
          # tutto il lato, da un angolo all'altro (anche dove il contorno di prima l'aveva tagliato via)
          u = np.arange(np.floor(lo_a) - half - 3, np.ceil(hi_a) + half + 4)
          cu = np.full(len(u), -1e3)
          bi = np.clip(np.round(pts[ch, alo] - u[0]).astype(int), 0, len(u) - 1)
          np.maximum.at(cu, bi, off)
          miss = cu < -900
          if miss.any() and (~miss).any():
              cu[miss] = np.interp(u[miss], u[~miss], cu[~miss], left=-1e3, right=-1e3)
          tlo, thi = min(ua, ub), max(ua, ub)                                    # tra i punti di tangenza di prima
          # striscia raddrizzata lungo il lato
          S = np.empty((len(ds), len(u), 3), np.float32)
          Pq = np.empty((len(u), 2)); Pq[:, alo] = u
          for di, d in enumerate(ds):
              Pq[:, pos] = a_ * u + b_ + sgn * d
              S[di] = sample(Pq)
          hp = np.zeros(S.shape[:2], np.float32)
          hp[:, 1:-1] = np.abs(S[:, 2:] - S[:, :-2]).sum(2); hp[:, 0] = hp[:, 1]; hp[:, -1] = hp[:, -2]
          js = np.arange(half, len(u) - half, step)
          if len(js) < 10: continue
          v = np.full(len(js), np.nan); cj = np.zeros(len(js)); why = [''] * len(js); wband = []
          lidout = np.zeros(len(js), bool)
          w3_ = np.float32([1.0, 1.5, 1.5])
          # (5.0) le mediane sulle finestre si fanno tutte insieme (finestra dispari: e' il valore di mezzo, identico)
          _sw = np.lib.stride_tricks.sliding_window_view
          CWm = np.median(_sw(cu, 2 * half + 1)[js - half], -1)
          TTm = np.median(_sw(hp, 2 * half + 1, axis=1)[:, js - half], -1)
          MAm = np.median(_sw(S, 2 * half + 1, axis=1)[:, js - half], -1)
          def _is_lid(Ma, zm, pm, fm):
              # la zona zm e' COPERCHIO e non carta? Solo se carta e coperchio qui si distinguono bene dal colore e la
              # zona sta molto piu' vicina al coperchio. Carta chiara come il coperchio (CS_0342, CS_0370): mai.
              if zm.sum() < 2 or pm.sum() < 4 or fm.sum() < 4: return False
              z_ = np.median(Ma[zm], 0); p_ = np.median(Ma[pm], 0); l_ = np.median(Ma[fm], 0)
              pl = float(np.linalg.norm((p_ - l_) * w3_))
              dcl = float(np.hypot(*(z_[1:] - l_[1:]))); dcp = float(np.hypot(*(z_[1:] - p_[1:])))
              # coperchio anche in ombra: della TINTA del coperchio (non della carta) e non piu' chiaro di lui
              return pl >= 10.0 and dcp >= 5.0 and dcl < 0.5 * dcp and float(z_[0]) <= float(l_[0]) + 3.0
          for q_, j in enumerate(js):
              I = slice(j - half, j + half + 1)
              cw = cu[I]; cj[q_] = c0 = float(CWm[q_]); syn = False
              if cw.max() - cw.min() <= 12 * k:
                  Ma0 = MAm[:, q_]; cc_ = float(CWm[q_])
                  lidout[q_] = _is_lid(Ma0, (ds > cc_ + 1.5 * k) & (ds <= cc_ + 8 * k), (ds >= cc_ - 10 * k) & (ds <= cc_ - 2 * k),
                                       ds >= min(cc_ + 14 * k, ds[-1] - 3 * k))
              if cw.max() - cw.min() > 12 * k or c0 < -3 * k: c0 = 0.0; syn = True     # contorno lontano: si cerca sulla retta
              T = TTm[:, q_]
              floor = float(np.median(np.sort(T)[:max(5, len(T) // 4)]))
              win = (ds >= c0 - 14 * k) & (ds <= c0 + 6 * k)
              if not win.any(): why[q_] = 'fuori'; continue
              pk = float(T[win].max())
              if pk < 2.2 * floor: why[q_] = 'senza grana'; continue
              hi = floor + 0.5 * (pk - floor); lo = max(floor + 0.22 * (pk - floor), 1.5 * floor)
              po = int(np.where(win & (T >= hi))[0].max())
              e = po
              while e < len(ds) - 1 and T[e] > lo: e += 1
              gq = ds[e] - 0.25 * k
              if gq < c0 - 1.5 * k:                                              # il contorno di prima sta fuori dal filo
                  bandz = (ds > gq + 0.5 * k) & (ds <= min(c0, gq + 6 * k))
                  smooth_ = bandz.any() and np.mean(T[bandz] < floor + 0.3 * (pk - floor)) >= 0.8
                  keepc = np.nan if syn else c0
                  if not smooth_: v[q_] = keepc; why[q_] = 'fascia con grana'; continue
                  far = ds >= min(c0 + 10 * k, ds[-1] - 3 * k)
                  if name in 'lr':
                      # destra e sinistra non hanno fasce d'ombra: oltre ~0,15 mm si toglie solo se quella fascia e'
                      # proprio COPERCHIO (liscia e del suo colore): carta consumata o tagliata storta (CS_0453)
                      if gq < c0 - 4 * k:
                          Ma = MAm[:, q_]
                          dz = np.median(Ma[(ds > gq + 1.5 * k) & (ds <= c0)], 0) - np.median(Ma[far], 0)
                          if not (abs(float(dz[0])) < 10 and float(np.hypot(dz[1], dz[2])) < 4
                                  and _is_lid(Ma, (ds > gq + 1.5 * k) & (ds <= c0), (ds >= gq - 10 * k) & (ds <= gq - 2 * k), far)):
                              v[q_] = keepc; why[q_] = 'lato: troppo'; continue
                      v[q_] = gq; why[q_] = 'tolta'; continue
                  Mm = MAm[:, q_, 0]
                  if not np.median(Mm[bandz]) < np.median(Mm[far]) - 3: v[q_] = keepc; why[q_] = 'fascia chiara'; continue
                  v[q_] = gq; why[q_] = 'tolta'
                  if not syn: wband.append(c0 - gq)
              elif gq > c0 + 1.5 * k and not syn and ds[po] <= c0 + 0.5 * k:
                  v[q_] = c0; why[q_] = 'giusto'            # il filo sta sul contorno: fuori c'e' solo la sua coda (ombra)
              elif gq > c0 + 1.5 * k:
                  # carta oltre il contorno di prima? Solo se quel pezzo ha il colore della foto appena dentro: accanto al
                  # cartoncino spesso c'e' una fascia piu' chiara (il fianco illuminato), col suo filo in fondo (CS_0325)
                  if not syn:
                      Mm = MAm[:, q_] * np.float32([0.7, 1, 1])
                      zin = (ds >= c0 - 6 * k) & (ds <= c0 - 2 * k); zz = (ds > c0) & (ds < gq)
                      zout = (ds >= gq + 3 * k) & (ds <= gq + 8 * k)
                      if zin.any() and zz.any() and zout.any():
                          cin, cout = np.median(Mm[zin], 0), np.median(Mm[zout], 0)
                          ax = cout - cin; la = float(np.linalg.norm(ax)); Z = Mm[zz] - cin
                          if la < 6: bad = float(np.linalg.norm(Z, axis=1).max()) > 6            # dentro e fuori uguali
                          else:
                              tt = Z @ ax / (la * la); pp = np.linalg.norm(Z - tt[:, None] * ax, axis=1)
                              bad = bool((pp > 6).any() or (tt < -0.3).any() or (tt > 1.3).any())  # non e' una sfumatura
                          if bad:
                              # ...oppure e' carta se quel colore c'e' anche nella foto li' dentro (bianco con disegni)
                              zc = np.median(S[zz][:, I].reshape(-1, 3), 0) * np.float32([0.7, 1, 1])
                              zi = (ds >= c0 - 12 * k) & (ds <= c0 - 2 * k)
                              Sin = S[zi][:, I].reshape(-1, 3) * np.float32([0.7, 1, 1])
                              bad = float(np.mean(np.linalg.norm(Sin - zc, axis=1) <= 6)) < 0.25
                          if bad: v[q_] = c0; why[q_] = 'fianco'; continue
                  v[q_] = gq; why[q_] = 'carta fuori'
              else: v[q_] = gq; why[q_] = 'giusto'
              if syn and why[q_] in ('tolta', 'carta fuori', 'giusto'): why[q_] = 'ritrovata'
          uj = u[js]
          core = (uj >= tlo) & (uj <= thi)
          ok = np.isfinite(v)
          if (ok & core).sum() < max(10, 0.3 * core.sum()):                      # poca grana: vale il contorno di prima
              v = np.where(core & (cj > -3 * k), cj, np.nan); ok = np.isfinite(v); src = 'contorno'
          else: src = 'grana'
          if (ok & core).sum() < 10: continue
          gk = ok & core
          for _ in range(6):
              al_, be_ = np.polyfit(uj[gk], v[gk], 1)
              rr = v - (al_ * uj + be_); g2 = ok & core & (np.abs(rr) <= 1.5 * k)
              if g2.sum() < 8: break
              gk = g2
          rr = v - (al_ * uj + be_)
          rj = np.interp(uj, uj[ok], rr[ok])
          # (3.64) dove il filo non si misura: se il contorno di prima sta DENTRO la retta e appena fuori da lui c'e'
          # proprio coperchio (carta consumata verso l'angolo, CS_0453) vale lui. Se li' fuori c'e' carta (era il
          # contorno di prima a tagliare dentro, CS_0342) o non si distingue, si torna sulla retta come nella 3.62.
          cin = cj - (al_ * uj + be_)
          rj = np.where(~ok & lidout & (cj > -900) & (cin < -1.5 * k), np.minimum(rj, cin), rj)
          # un residuo enorme senza conferma torna sulla retta; ma se anche il contorno di prima sta li' (lato che curva
          # verso un angolo consumato, CS_0386) e' vero, e azzerarlo di colpo lasciava uno scalino
          rj = np.where((np.abs(rj) > 14 * k) & ~((cj > -900) & (np.abs(rj - cin) <= 4 * k) & (np.abs(rj) <= 40 * k)), 0.0, rj)
          rj = _v_gauss(_v_medfilt(rj, 12), 3.0)
          if relax:
              # quarto lato: il filo si misura male (inl basso) -> retta pura, alla mediana robusta dei fili misurati
              rr_ok = rr[ok & core]
              if len(rr_ok) >= 10: be_ = be_ + float(np.median(rr_ok))
              rj = np.zeros_like(rj); rr = v - (al_ * uj + be_)
          rj = np.sign(rj) * np.maximum(0.0, np.abs(rj) - VEC_DEAD * k)
          if VEC_SMOOTH: rj = _v_gauss(rj, VEC_SMOOTH)                    # (4.26) i salti del mediano diventano rampe
          # vicino agli angoli (e oltre) niente gobbe verso fuori: li' la carta puo' solo consumarsi verso dentro
          ramp = np.clip((np.minimum(uj - tlo, thi - uj) - 40 * k) / (80 * k), 0, 1)       # 0 ai capi, 1 da 5 mm in poi
          rj = np.where(rj > 0, rj * ramp, rj)
          inn = np.where((uj >= tlo) & (uj <= thi))[0]                                    # oltre le tangenze: come all'ultima
          if len(inn): rj[:inn[0]] = rj[inn[0]]; rj[inn[-1] + 1:] = rj[inn[-1]]
          Lu = al_ * u + be_; nfill = 0
          f = Lu + np.interp(u, uj, rj)
          # tacche e strappi veri: il contorno di prima sta molto dentro la retta e la grana non dice il contrario
          online = np.interp(u, uj, (ok & (np.abs(rr) <= 3 * k)).astype(float)) > 0.5      # il filo sta sulla retta: carta
          deep = (cu < f - 10 * k) & ~online & (u >= tlo) & (u <= thi) & (not relax)
          elo, ehi = tlo, thi
          if deep.any():
              # ...e nella tacca si vede il COPERCHIO (liscio, del suo colore). Se c'e' carta era un errore del contorno.
              dcol = np.interp(Lu + 14 * k, ds, np.arange(len(ds)))
              lidv = np.median(S[int(np.clip(np.median(dcol), 0, len(ds) - 1))], 0)
              dd = np.diff(np.concatenate([[0], deep.astype(int), [0]]))
              for s0, s1 in zip(np.where(dd == 1)[0], np.where(dd == -1)[0]):
                  cols = np.arange(s0, s1)
                  smp = []
                  for cix in cols[::max(1, len(cols) // 40)]:
                      rows = np.where((ds > cu[cix] + 2 * k) & (ds < Lu[cix] - 2 * k))[0]
                      if len(rows): smp.append(S[rows, cix])
                  if not smp: deep[s0:s1] = False; continue
                  smp = np.concatenate(smp)
                  islid = (np.hypot(smp[:, 1] - lidv[1], smp[:, 2] - lidv[2]) < 5) & (smp[:, 0] > lidv[0] - 25)
                  # (4.40) ...e la carta li' accanto si DISTINGUE dal coperchio: cielo, camicie, calzini bianchi sul bordo
                  # sono del colore del coperchio bianco, e la tacca usciva finta e a scalino (CS_0484). Se carta e
                  # coperchio non si distinguono, una tacca non si puo' vedere: il lato resta dritto.
                  side_cols = np.r_[max(0, s0 - int(60 * k)):s0, s1:min(len(u), s1 + int(60 * k))]
                  pap = []
                  for cix in side_cols[::max(1, len(side_cols) // 30)]:
                      rows = np.where((ds >= Lu[cix] - 12 * k) & (ds <= Lu[cix] - 3 * k))[0]
                      if len(rows): pap.append(S[rows, cix])
                  if pap:
                      pv_ = np.median(np.concatenate(pap), 0)
                      sep = float(np.hypot(0.7 * (pv_[0] - lidv[0]), np.hypot(pv_[1] - lidv[1], pv_[2] - lidv[2])))
                      dl_ = np.hypot(0.7 * (smp[:, 0] - lidv[0]), np.hypot(smp[:, 1] - lidv[1], smp[:, 2] - lidv[2]))
                      dp_ = np.hypot(0.7 * (smp[:, 0] - pv_[0]), np.hypot(smp[:, 1] - pv_[1], smp[:, 2] - pv_[2]))
                      islid = islid & (dl_ < 0.5 * dp_)
                      if sep < 10.0: islid[:] = False
                  if islid.mean() < 0.6: deep[s0:s1] = False; nfill += 1
              # (4.40) mai scalini: la tacca vera entra e esce con pareti in pendenza, non a gradino (una carta non si
              # rompe ad angolo retto)
              wdeep = np.clip(_v_gauss(deep.astype(np.float64), 6.0 * k) * 2.0, 0, 1) if deep.any() else deep.astype(np.float64)
              f = f * (1 - wdeep) + np.minimum(_v_gauss(cu, 2.0 * k), f) * wdeep
          cnt = {}
          for w_ in why: cnt[w_] = cnt.get(w_, 0) + 1
          wside = float(np.median(wband)) if len(wband) >= 10 else 0.0
          e40 = int(40 * k); dlt = f - cu
          il, ih = int(tlo - u[0]), int(thi - u[0])
          d_lo = float(np.clip(np.median(dlt[il:il + e40]), -(wside + 1.5 * k), 6 * k))
          d_hi = float(np.clip(np.median(dlt[max(il, ih - e40):ih + 1]), -(wside + 1.5 * k), 6 * k))
          sides[name] = dict(pos=pos, alo=alo, sgn=sgn, a=a_, b=b_, ch=ch, iA=iA, iB=iB, u=u, f=f, inc=inc, al=al_, be=be_,
                             cu=cu, v=v, uj=uj, why=why, src=src, d_start=(d_lo if inc else d_hi), d_end=(d_hi if inc else d_lo),
                             tlo=tlo, thi=thi, elo=elo, ehi=ehi, m=a_ + sgn * al_, q=b_ + sgn * be_)
          if nfill: cnt['tacche finte chiuse'] = nfill
          info[name] = dict(src=src, inl=round(float(gk.sum() / max(1, ok.sum())), 2), mis=round(float(ok.mean()), 2),
                            sposta=round(float(np.median(f - cu)), 1), **{kk: vv for kk, vv in cnt.items() if kk})
    if dbg is not None: dbg.update(sides=sides, pts=pts, nrm=nrm)
    if not sides: info['esito'] = 'nessun lato dritto'; return None
    # ---- poligono nuovo: lati rifatti + angoli
    order = sorted(sides.items(), key=lambda kv: kv[1]['ch'][kv[1]['iA']])
    ns = len(order)
    def cross(s1, s2):
        """incrocio tra le rette nuove di due lati vicini (uno orizzontale e uno verticale)"""
        if s1['alo'] == s2['alo']: return None
        h, vv = (s1, s2) if s1['alo'] == 0 else (s2, s1)                      # h: y = m x + q   vv: x = m y + q
        den = 1 - h['m'] * vv['m']
        if abs(den) < 1e-6: return None
        y = (h['m'] * vv['q'] + h['q']) / den; x = vv['m'] * y + vv['q']
        return np.array([x, y])
    def side_pt(s, uu):
        p = np.empty(2); p[s['alo']] = uu; p[s['pos']] = s['a'] * uu + s['b'] + s['sgn'] * float(np.interp(uu, s['u'], s['f']))
        return p
    # capi dei lati: di solito le tangenze di prima; se il lato continua dritto oltre, fin li' (al massimo all'incrocio)
    for si, (name, s) in enumerate(order):
        s['u0'], s['u1'] = s['tlo'], s['thi']; s['ext0'] = s['ext1'] = False
    ncorn = 0
    for si, (name, s) in enumerate(order):
        nxt = order[(si + 1) % ns][1]
        if ns < 2 or nxt is s: continue
        X = cross(s, nxt)
        if X is None: continue
        # ANGOLO TAGLIATO VIA dal contorno di prima (carta chiara come il coperchio: CS_0369). Tra l'arco di prima e
        # l'incrocio delle due rette si guarda cosa c'e': se e' tutto diverso dal coperchio di li' accanto (carta, anche
        # con l'inchiostro sopra) l'angolo c'e' ed e' vivo: i due lati arrivano all'incrocio. Se in mezzo c'e' coperchio
        # (angolo consumato, tondo, strappato) resta l'arco di prima.
        i1 = s['ch'][s['iB']]; i2 = nxt['ch'][nxt['iA']]
        idx = np.arange(i1, i2 + 1) if i2 >= i1 else np.concatenate([np.arange(i1, n), np.arange(0, i2 + 1)])
        if len(idx) < 3 or len(idx) > 0.4 * n: continue
        arc = pts[idx]
        if np.hypot(*(arc - X).T).min() < 8 * k: continue                     # l'arco passa gia' dall'angolo
        poly = np.vstack([arc, X[None]])
        bx0, by0 = np.floor(poly.min(0)).astype(int) - 2; bx1, by1 = np.ceil(poly.max(0)).astype(int) + 3
        mk = np.zeros((by1 - by0, bx1 - bx0), np.uint8)
        cv2.fillPoly(mk, [np.round(poly - [bx0, by0]).astype(np.int32)], 1)
        yy, xx = np.nonzero(mk)
        R = np.stack([xx + bx0, yy + by0], 1).astype(np.float64)
        def off_(sd, P_): return sd['sgn'] * (P_[:, sd['pos']] - (sd['m'] * P_[:, sd['alo']] + sd['q']))
        inside = (off_(s, R) < -3 * k) & (off_(nxt, R) < -3 * k)
        R = R[inside]
        if len(R) < 60: continue
        R = R[::max(1, len(R) // 1500)]
        # coperchio di li' accanto: appena fuori dalle due rette, lungo l'angolo
        lidp = []
        for sd in (s, nxt):
            a0_, a1_ = sorted([X[sd['alo']], (arc[0] if sd is s else arc[-1])[sd['alo']]])
            uu_ = np.arange(a0_, a1_ + 1, 2.0)
            for d_ in (5 * k, 8 * k, 11 * k):
                P_ = np.empty((len(uu_), 2)); P_[:, sd['alo']] = uu_; P_[:, sd['pos']] = sd['m'] * uu_ + sd['q'] + sd['sgn'] * d_
                lidp.append(P_)
        lids = sample(np.vstack(lidp)); lidv = np.median(lids, 0)
        def dist(V): return np.hypot(0.7 * (V[:, 0] - lidv[0]), np.hypot(V[:, 1] - lidv[1], V[:, 2] - lidv[2]))
        thr_ = max(4.5, 3.0 * float(np.median(dist(lids))))
        dl = dist(sample(R))
        # conta la PUNTA (il terzo piu' vicino all'incrocio): in un angolo tondo o consumato li' c'e' il coperchio
        dx_ = np.hypot(*(R - X).T); tip = dx_ <= np.percentile(dx_, 35)
        fr_ = min(float(np.mean(dl[tip] > thr_)), float(np.mean(dl > thr_)) + 0.1)
        if fr_ < 0.85: continue
        for sd, at_end in ((s, True), (nxt, False)):
            hi_side = (sd['inc'] == at_end); xu = X[sd['alo']]
            if hi_side: sd['u1'] = xu; sd['ext1'] = True
            else: sd['u0'] = xu; sd['ext0'] = True
    def end_u(sd, at_end):
        hi_side = (sd['inc'] == at_end)
        return (sd['u1'], sd['ext1']) if hi_side else (sd['u0'], sd['ext0'])
    def clamp(Pa, s, lim):
        offp = s['sgn'] * (Pa[:, s['pos']] - (s['a'] * Pa[:, s['alo']] + s['b']))
        over = offp > lim
        Pa[over, s['pos']] = s['a'] * Pa[over, s['alo']] + s['b'] + s['sgn'] * lim
        return Pa
    full = []; fixed = []; free_next = set(); starts = {}
    for si, (name, s) in enumerate(order):
        starts[si] = len(fixed)
        uu = np.arange(np.ceil(s['u0']), np.floor(s['u1']) + 1)
        P = np.empty((len(uu), 2)); P[:, s['alo']] = uu; P[:, s['pos']] = s['a'] * uu + s['b'] + s['sgn'] * np.interp(uu, s['u'], s['f'])
        if not s['inc']: P = P[::-1]
        full.append(P); fixed.append(np.ones(len(P), bool))
        nxt = order[(si + 1) % ns][1]
        (ue, exa), (us, exb) = end_u(s, True), end_u(nxt, False)
        Ea, Eb = side_pt(s, ue), side_pt(nxt, us)
        X = cross(s, nxt) if (ns > 1 and nxt is not s) else None
        # punti del contorno di prima piu' vicini ai due capi
        ia = int(np.argmin(np.hypot(*(pts - Ea).T))); ib = int(np.argmin(np.hypot(*(pts - Eb).T)))
        da = float(np.hypot(*(pts[ia] - Ea))); db = float(np.hypot(*(pts[ib] - Eb)))
        use_old = not (exa and exb) or X is None
        if use_old:
            i1 = s['ch'][s['iB']] if not exa else ia; i2 = nxt['ch'][nxt['iA']] if not exb else ib
            idx = np.arange(i1 + 1, i2) if i2 > i1 else np.concatenate([np.arange(i1 + 1, n), np.arange(0, i2)])
            if len(idx) > 0.6 * n and ns > 1: idx = idx[:0]
            Pa = pts[idx].copy()
            if len(Pa):
                L_ = len(Pa); reach = int(200 * k)
                # l'arco segue i due lati: spostato come loro al punto d'attacco, sempre meno man mano che gira
                na = np.zeros(2); na[s['pos']] = s['sgn']; nb = np.zeros(2); nb[nxt['pos']] = nxt['sgn']
                wa = np.clip(nrm[idx] @ na, 0, 1); wb = np.clip(nrm[idx] @ nb, 0, 1)
                if L_ > 3 * reach:
                    ar = np.arange(L_); wa = wa * np.clip(1 - ar / reach, 0, 1); wb = wb * np.clip(1 - (L_ - 1 - ar) / reach, 0, 1)
                Pa = Pa + (s['d_end'] * wa + nxt['d_start'] * wb)[:, None] * nrm[idx]
                Pa[:min(L_, reach)] = clamp(Pa[:min(L_, reach)], s, float(np.interp(ue, s['u'], s['f'])))
                Pa[max(0, L_ - reach):] = clamp(Pa[max(0, L_ - reach):], nxt, float(np.interp(us, nxt['u'], nxt['f'])))
                full.append(Pa); fixed.append(np.zeros(len(Pa), bool))
        else:
            # angolo ritrovato: i due lati arrivano all'incrocio; gli ultimi punti restano liberi (si arrotonda appena)
            ncorn += 1
            fixed[-1][-int(4 * k):] = False; free_next.add((si + 1) % ns)
    for si in free_next: fixed[starts[si]][:int(4 * k)] = False
    if ncorn: info['angoli ritrovati'] = ncorn
    P = np.vstack(full); fx = np.concatenate(fixed)
    Ps = _smooth_closed(P, 2.5 * k)
    P = np.where(fx[:, None], P, Ps)
    if REFINE_DARK:
        try: P = _refine_dark(img, P, M, ox, oy, dpi, info)
        except MemoryError: raise
        except Exception as e: info['rifinito'] = 'errore: %s' % e
    info['esito'] = 'contorno rifatto'
    if RECT_MODEL and VECTOR_DPI[0] <= dpi <= VECTOR_DPI[1]:
        try:
            Q_ = _rect_model(img, M, ox, oy, P, dpi, info)
        except MemoryError: raise
        except Exception as e_: info['rettangolo'] = 'errore: %s' % e_; Q_ = None
        if Q_ is not None:
            # la stampa si mette in bolla ESATTAMENTE come prima (l'angolo si misura sul contorno di prima) e il
            # contorno coi morsi riempiti fa lo stesso giro: tutto quello che non e' un morso resta identico
            P2, M2, ox2, oy2 = _level_poly(P, M, ox, oy, dpi, info)
            if P2 is P: P = Q_
            else:
                T_ = np.linalg.lstsq(np.hstack([P, np.ones((len(P), 1))]), P2, rcond=None)[0]
                P, M, ox, oy = np.hstack([Q_, np.ones((len(Q_), 1))]) @ T_, M2, ox2, oy2
            return _poly_cut(img, out, al, M, ox, oy, P, dpi, info)
    P, M, ox, oy = _level_poly(P, M, ox, oy, dpi, info)
    return _poly_cut(img, out, al, M, ox, oy, P, dpi, info)


REFINE_DARK = True


def _refine_dark(img, P, M, ox, oy, dpi, info):
    """(3.64) Stampe DRITTE e SCURE fino al bordo: sui lati alto e basso (quelli della lampada) tra il contorno e la
    foto puo' restare un filo chiaro di 1-4 px, lo spessore della carta o il coperchio (CS_0365, CS_0399). Dove la foto
    e' scura il filo della grana non si misura e valeva il contorno di prima. Qui si usa l'altra prova: venendo da fuori
    il coperchio e' liscio e chiaro, la foto comincia al primo salto netto. Ci si muove SOLO verso dentro, al massimo
    6 px, solo se la striscia tolta ha la tinta del coperchio (una carta color crema non si tocca) e solo sopra e sotto."""
    k = dpi / 600.0
    n = len(P)
    if n < 400: return P
    Ps = _smooth_closed(P, 5.0 * k)
    tg = np.roll(Ps, -5, 0) - np.roll(Ps, 5, 0)
    nrm = np.stack([tg[:, 1], -tg[:, 0]], 1); nrm /= (np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9)
    area = 0.5 * float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1]))
    if area < 0: nrm = -nrm                                                    # normale verso FUORI
    tb = np.abs(nrm[:, 1]) > 0.7
    if tb.sum() < 50: return P
    ds = np.arange(-12.0, 14.01, 0.5) * k; nd = len(ds)
    S = np.empty((nd, n, 3), np.float32)
    for i, d in enumerate(ds):
        Q = (P + d * nrm + np.float64([ox, oy])).reshape(-1, 1, 2)
        p = cv2.perspectiveTransform(Q, M).reshape(-1, 2).astype(np.float32)
        S[i] = cv2.remap(img, p[:, 0].reshape(1, -1), p[:, 1].reshape(1, -1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
    S = cv2.cvtColor((S / 255.0).astype(np.float32), cv2.COLOR_BGR2LAB)
    ar = np.arange(n)
    lid1 = np.median(S[ds >= 9 * k], 0)
    w = int(18 * k)
    lid = np.stack([np.median(np.lib.stride_tricks.sliding_window_view(np.concatenate([lid1[-w:, j], lid1[:, j], lid1[:w, j]]), 2 * w + 1), 1)
                    for j in range(3)], 1)
    Sw = S.copy(); Sw[..., 1:] *= 1.5
    def _grad(sig):
        pad = int(4 * sig * max(1.0, k)) + 3
        X = np.concatenate([Sw[:, -pad:], Sw, Sw[:, :pad]], 1)
        B = cv2.GaussianBlur(X, (0, 0), sigmaX=sig * k, sigmaY=2.0 * sig, borderType=cv2.BORDER_REPLICATE)
        gd = np.zeros_like(B); gd[1:-1] = B[2:] - B[:-2]
        gt = np.zeros_like(B); gt[:, 1:-1] = (B[:, 2:] - B[:, :-2]) * (0.5 * k)
        return np.sqrt(((gd ** 2 + gt ** 2)[:, pad:-pad]).sum(2))
    g1 = _grad(1.0); g4 = _grad(4.0)
    dark = S[..., 0] < lid[None, :, 0] - 24
    bar = ((g1 >= 2.2) & (g1 >= 1.6 * g4)) | dark
    sh2 = bar & np.roll(bar, 1, 0); sh2[0] = False
    has = sh2.any(0)
    i0 = np.where(has, nd - 1 - np.argmax(sh2[::-1], 0), 0)
    w7 = np.ones((1, 7), np.uint8)
    pr_ = np.concatenate([i0[-8:], i0, i0[:8]]).astype(np.float32).reshape(1, -1)
    op_ = cv2.dilate(cv2.erode(pr_, w7), w7)[0, 8:-8]
    spk = has & (i0 > op_ + 2)
    if spk.any():
        sh3 = sh2 & (np.arange(nd)[:, None] <= (op_[None, :] + 2)); h3 = sh3.any(0)
        i0 = np.where(spk, np.where(h3, nd - 1 - np.argmax(sh3[::-1], 0), 0), i0); has = np.where(spk, h3, has)
    # il colmo di QUESTO salto: si sale solo finche' la pendenza cresce senza interruzioni. Se subito dopo ce n'e' un altro
    # piu' forte (un filo di carta chiara di 2 px e poi la foto scura, CS_0337) quello non si prende: il filo e' carta.
    ip = np.clip(i0, 1, nd - 2); best = g1[ip, ar].copy()
    for s_ in range(1, 9):
        cand = np.clip(ip - 1, 1, nd - 2); v_ = g1[cand, ar]; up_ = v_ > best
        ip = np.where(up_, cand, ip); best = np.where(up_, v_, best)
    e = ds[ip]
    Lin = np.median(S[(ds >= -10 * k) & (ds <= -6 * k), :, 0], 0)
    # la striscia tra il salto e il contorno di adesso: chiara e della tinta del coperchio
    zs = np.zeros(n, bool); i_zero = int(np.argmin(np.abs(ds)))
    cnt = np.zeros(n, np.float32); sL = np.zeros(n, np.float32); sa = np.zeros(n, np.float32); sb = np.zeros(n, np.float32)
    for i in range(nd):
        mk = (i >= ip + 3) & (i <= i_zero)
        cnt += mk; sL += np.where(mk, S[i, :, 0], 0); sa += np.where(mk, S[i, :, 1], 0); sb += np.where(mk, S[i, :, 2], 0)
    cn_ = np.maximum(cnt, 1)
    zL, za, zb = sL / cn_, sa / cn_, sb / cn_
    zok = (cnt >= 1) & (zL >= lid[:, 0] - 17) & (zL <= lid[:, 0] + 3) & (np.hypot(za - lid[:, 1], zb - lid[:, 2]) < 3.5)
    cond = tb & has & (best >= 3.5) & (e <= -1.0 * k) & (e >= -6.0 * k) & (Lin < lid[:, 0] - 24) & zok
    if cond.mean() < 0.003: return P
    # Un lato dritto deve restare dritto: si interviene solo se la prova vale su almeno META' del lato (se vale a
    # tratti corti resta com'era: niente onde, niente tacche), e lo spostamento e' lungo e liscio.
    off = np.zeros(n); done = []
    for nm_, sd_ in (('alto', tb & (nrm[:, 1] < 0)), ('basso', tb & (nrm[:, 1] > 0))):
        idx = np.where(sd_)[0]
        if len(idx) < 200 * k: continue
        fr_ = float(cond[idx].mean())
        info['rif_' + nm_] = round(fr_, 2)
        if fr_ < 0.5: continue
        gi = idx[cond[idx]]
        o_ = np.interp(idx, gi, e[gi] + 0.1 * k)
        # dentro il lato: solo nei tratti dove la prova c'e' (dove la foto e' chiara fino al bordo non si tocca)
        sp_ = _v_gauss(cond[idx].astype(np.float64), 20.0 * k)
        o_ = _v_gauss(_v_medfilt(o_, 30) * np.clip((sp_ - 0.35) / 0.3, 0, 1), 12.0 * k)
        ramp = np.clip(np.minimum(np.arange(len(idx)), len(idx) - 1 - np.arange(len(idx))) / (30.0 * k), 0, 1)
        off[idx] = np.minimum(o_, 0.0) * ramp; done.append('%s %.1f px' % (nm_, float(-np.median(o_))))
    if not done: return P
    info['rifinito'] = ', '.join(done)
    return P + off[:, None] * nrm


def _curve_finish(img, out, al, dpi, tr, info=None, dbg=None):
    """(3.64) BORDI DENTELLATI, ovali, strappati: il contorno segue la carta punto per punto, sulla scansione piena.
    Prima si guarda la stampa INTERA per capire com'e' fatta:
      - c'e' un BORDO DI CARTA (bianco/crema, uguale tutto intorno)? Allora si sa il colore della carta, e il bordo e'
        dove finisce quel colore e comincia il coperchio (anche se il contorno di prima si era fermato alla foto:
        bordo sottile da un lato, CS_0451). L'ombra sul coperchio non conta: non va verso il colore della carta.
      - foto AL VIVO (niente bordo di carta): il bordo e' dove finisce tutto quello che non e' coperchio (piu' scuro
        di qualsiasi ombra o di un altro colore); li' ci si muove poco e solo con prove chiare.
    Lungo ogni normale si prende il passaggio carta -> coperchio PIU' ESTERNO (dopo c'e' solo coperchio); gli
    spostamenti si lisciano appena (i dentelli restano) e la maschera si disegna dal poligono a 4x.
    -> (out, alpha, tr) oppure None."""
    info = {} if info is None else info
    M, ox, oy = tr
    M = np.asarray(M, np.float64)
    if M.shape == (2, 3): M = np.vstack([M, [0, 0, 1]])
    H, W = al.shape
    k = dpi / 600.0
    m = (al > 127).astype(np.uint8)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    if len(c) < 400: return None
    seg = np.hypot(*np.diff(np.vstack([c, c[:1]]), axis=0).T); cum = np.concatenate([[0], np.cumsum(seg)])
    t = np.arange(0, cum[-1], 1.0); cc = np.vstack([c, c[:1]])
    pts = np.stack([np.interp(t, cum, cc[:, 0]), np.interp(t, cum, cc[:, 1])], 1)
    pts = _smooth_closed(pts, 1.2)
    n = len(pts)
    ps = _smooth_closed(pts, 5.0 * k)
    tg = np.roll(ps, -5, 0) - np.roll(ps, 5, 0)
    nrm = np.stack([tg[:, 1], -tg[:, 0]], 1); nrm /= (np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9)
    q = np.round(pts + 4 * nrm).astype(int)
    if (m[np.clip(q[:, 1], 0, H - 1), np.clip(q[:, 0], 0, W - 1)] > 0).mean() > 0.5: nrm = -nrm
    ds = np.arange(-24.0, 26.01, 0.5) * k
    nd = len(ds)
    S = np.empty((nd, n, 3), np.float32)
    for i, d in enumerate(ds):
        Q = (pts + d * nrm + np.float64([ox, oy])).reshape(-1, 1, 2)
        p = cv2.perspectiveTransform(Q, M).reshape(-1, 2).astype(np.float32)
        S[i] = cv2.remap(img, p[:, 0].reshape(1, -1), p[:, 1].reshape(1, -1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
    S = cv2.cvtColor((S / 255.0).astype(np.float32), cv2.COLOR_BGR2LAB)
    ar = np.arange(n)
    # coperchio di li' accanto, punto per punto (lontano dalla carta, mediana su ~1,5 mm di bordo)
    far = ds >= 16 * k
    lid1 = np.median(S[far], 0)                                               # (n, 3)
    w = int(18 * k)
    lid = np.stack([np.median(np.lib.stride_tricks.sliding_window_view(np.concatenate([lid1[-w:, j], lid1[:, j], lid1[:w, j]]), 2 * w + 1), 1)
                    for j in range(3)], 1)
    lidm = np.median(lid, 0)
    # ---- 1) CHE STAMPA E'? Si guarda il colore appena dentro il contorno sui lati SINISTRO e DESTRO: la' la lampada
    # non lascia fasce (sopra c'e' una fascia chiara calda, sotto un'ombra: luce, non carta). Se su tutti e due c'e' la
    # stessa carta chiara, la stampa ha il BORDO DI CARTA; se no e' AL VIVO.
    cin = np.median(S[(ds >= -10 * k) & (ds <= -4 * k)], 0)                    # (n, 3)
    sideL = nrm[:, 0] < -0.8; sideR = nrm[:, 0] > 0.8
    lr = sideL | sideR
    P = None; fl = fr = 0.0
    cl = cin[lr & (cin[:, 0] > 62)]
    if len(cl) > 0.2 * max(1, lr.sum()):
        hh, xe, ye = np.histogram2d(cl[:, 1], cl[:, 2], bins=[np.arange(-20, 42, 2.0), np.arange(-20, 42, 2.0)])
        hh = cv2.blur(hh.astype(np.float32), (3, 3))
        ia, ib = np.unravel_index(int(np.argmax(hh)), hh.shape)
        nearp = np.hypot(cl[:, 1] - (xe[ia] + 1.0), cl[:, 2] - (ye[ib] + 1.0)) < 4
        if nearp.sum() > 20:
            P = np.median(cl[nearp], 0)
            dP = np.hypot(0.5 * (cin[:, 0] - P[0]), np.hypot(cin[:, 1] - P[1], cin[:, 2] - P[2]))
            fl = float(np.mean(dP[sideL] < 5)) if sideL.any() else 0.0
            fr = float(np.mean(dP[sideR] < 5)) if sideR.any() else 0.0
    border = P is not None and min(fl, fr) >= 0.75
    ax = (P[1:] - lidm[1:]) if border else np.zeros(2); la = float(np.hypot(*ax))
    info['bordo'] = ('bordo di carta chiara (ai lati %d%% e %d%%, colore %.0f dal coperchio)' % (round(fl * 100), round(fr * 100), la)) if border \
        else ('al vivo, senza bordo di carta (ai lati %d%% e %d%%)' % (round(fl * 100), round(fr * 100)))
    # ---- 2) IL BORDO: il salto NETTO piu' esterno. La carta sul vetro e' a fuoco (salto in 2-3 px); ombre e fasce di
    # luce sul coperchio sono sfumate (decine di px): pendenza a scala fine piccola, e non piu' ripida che a scala larga.
    Sw = S.copy(); Sw[..., 1:] *= 1.5
    def _grad(sig):
        pad = int(4 * sig * max(1.0, k)) + 3
        X = np.concatenate([Sw[:, -pad:], Sw, Sw[:, :pad]], 1)
        B = cv2.GaussianBlur(X, (0, 0), sigmaX=sig * k, sigmaY=2.0 * sig, borderType=cv2.BORDER_REPLICATE)
        gd = np.zeros_like(B); gd[1:-1] = B[2:] - B[:-2]                      # per px a 600 dpi
        gt = np.zeros_like(B); gt[:, 1:-1] = (B[:, 2:] - B[:, :-2]) * (0.5 * k)
        q_ = (gd ** 2 + gt ** 2)[:, pad:-pad]
        return np.sqrt(q_.sum(2)), np.sqrt(q_[..., 1:].sum(2)), B[:, pad:-pad]
    g1, c1, B1 = _grad(1.0)                                                    # pendenza fine: tutto il colore, e solo la tinta
    g4, c4, _ = _grad(4.0)
    sharp = (g1 >= 2.2) & (g1 >= 1.6 * g4)
    dark = S[..., 0] < lid[None, :, 0] - 24                                    # piu' scuro di qualsiasi ombra sul coperchio
    # Venendo da fuori il coperchio puo' solo SCURIRSI piano (ombra sotto, fascia di luce sopra). Finisce al primo di:
    #  - un salto netto (stampa piu' scura, o di un altro colore);
    #  - una RISALITA: torna piu' chiaro del punto piu' scuro toccato fin li' (carta o foto chiara: l'ombra e' piu'
    #    scura proprio contro il bordo, poi comincia la carta).
    L1 = B1[..., 0]
    rmo = np.minimum.accumulate(L1[::-1], 0)[::-1]                             # il piu' scuro da li' in fuori
    rise = np.zeros_like(sharp); rise[:-1] = L1[:-1] > rmo[1:] + 2.5
    bar = sharp | dark | rise
    paperc = border and la >= 5.0
    # ---- 3) da fuori verso dentro, il PRIMO di questi segni su ogni normale. Un granello o un pelo sul coperchio
    # fanno lo stesso segno ma sono STRETTI lungo il bordo (pochi px): si tolgono guardando il bordo tutto insieme
    # (apertura di 7 px: le punte strette verso fuori spariscono, i dentelli veri, piu' larghi, restano) e li' si
    # cerca il segno dopo.
    sh2 = bar & np.roll(bar, 1, 0); sh2[0] = False
    has = sh2.any(0)
    i0 = np.where(has, nd - 1 - np.argmax(sh2[::-1], 0), 0)
    w7 = np.ones((1, 7), np.uint8)
    pr_ = np.concatenate([i0[-8:], i0, i0[:8]]).astype(np.float32).reshape(1, -1)
    op_ = cv2.dilate(cv2.erode(pr_, w7), w7)[0, 8:-8]
    spk = has & (i0 > op_ + 2)
    if spk.any():
        rows = np.arange(nd)[:, None]
        sh3 = sh2 & (rows <= (op_[None, :] + 2))
        h3 = sh3.any(0)
        i3 = np.where(h3, nd - 1 - np.argmax(sh3[::-1], 0), 0)
        i0 = np.where(spk, i3, i0); has = np.where(spk, h3, has)
    reach = i0
    # salto netto: il suo colmo (entro 4 px verso dentro, se li' e' chiaramente piu' ripido: l'ombra accelera contro il bordo)
    ipd = np.clip(reach, 1, nd - 2); g00 = g1[ipd, ar].copy(); bestd = g00.copy()
    for s_ in range(1, 9):
        cand = np.clip(reach - s_, 1, nd - 2)
        v_ = g1[cand, ar]; up_ = (v_ > bestd) & (v_ >= 1.3 * g00)
        ipd = np.where(up_, cand, ipd); bestd = np.where(up_, v_, bestd)
    # risalita entro 10 px verso dentro: il bordo e' la risalita (tra il punto piu' scuro e la carta), a meno che il
    # salto di prima sia netto davvero (>= 3: orlo scuro della carta stessa, che si tiene)
    iR = np.full(n, -1)
    for s_ in range(20, -1, -1):
        cand = np.clip(reach - s_, 0, nd - 1)
        iR = np.where(rise[cand, ar] & (reach - s_ >= 0), cand, iR)            # resta la piu' esterna
    useR = has & (iR >= 0) & ((bestd < 3.0) | (iR >= ipd))
    im = np.clip(iR, 0, nd - 1); lm = L1[im, ar].copy()
    for s_ in range(1, 9):                                                    # il punto piu' scuro, appena fuori dalla risalita
        cand = np.clip(iR + s_, 0, nd - 1); v_ = L1[cand, ar]
        lo_ = v_ < lm; im = np.where(lo_, cand, im); lm = np.where(lo_, v_, lm)
    ipr = np.clip(im, 1, nd - 2); bestr = g1[ipr, ar].copy()
    for s_ in range(1, 14):
        cand = np.clip(im - s_, 1, nd - 2)
        v_ = g1[cand, ar]; up_ = (v_ > bestr) & (cand >= iR - 4)
        ipr = np.where(up_, cand, ipr); bestr = np.where(up_, v_, bestr)
    # ne' risalita ne' salto deciso (l'ombra ripida contro una carta scurita sul bordo): entro 10 px verso dentro decide
    # il salto netto di TINTA (l'ombra e' grigia, la carta no)
    csh = (c1 >= 1.5) & (c1 >= 1.6 * c4)
    ipc = np.full(n, -1); bestc = np.zeros(n, np.float32)
    for s_ in range(0, 21):
        cand = np.clip(reach - s_, 1, nd - 2)
        v_ = np.where(csh[cand, ar] & (reach - s_ >= 1), c1[cand, ar], 0.0)
        up_ = v_ > bestc
        ipc = np.where(up_, cand, ipc); bestc = np.where(up_, v_, bestc)
    useC = has & ~useR & (ipc >= 0) & (bestd < 3.0) & (ipc < ipd - 3)
    ip = np.where(useR, ipr, np.where(useC, ipc, ipd)); best = np.where(useR, bestr, np.where(useC, np.maximum(g1[np.clip(ipc, 0, nd - 1), ar], 2.2), bestd))
    if paperc:
        # CARTA CHIARA, e se ne conosce il colore: dei segni trovati (salto, risalita, salto di tinta) vale il PIU' ESTERNO
        # che appena dentro NON ha coperchio. Coperchio, anche in ombra = la sua tinta (non quella della carta) e non piu'
        # scuro di un'ombra (17 livelli). Cosi' l'ombra che corre lungo il taglio resta fuori; il fianco scuro di un
        # cartoncino, una riga di matita o lo sporco sul bordo (l'ovale CS_0393) e l'orlo brunito della carta restano dentro.
        tpr = ((S[..., 1] - lid[None, :, 1]) * ax[0] + (S[..., 2] - lid[None, :, 2]) * ax[1]) / (la * la)   # 0 coperchio, 1 carta
        def _lidfam(ix):
            rr_ = [np.clip(ix - s_, 0, nd - 1) for s_ in (1, 2, 3, 4)]                                      # 0,5-2 px dentro
            zL = np.median(np.stack([S[r_, ar, 0] for r_ in rr_]), 0); zt = np.median(np.stack([tpr[r_, ar] for r_ in rr_]), 0)
            return (zt < 0.4) & (zL >= lid[:, 0] - 17.0) & (zL <= lid[:, 0] + 3.0)
        fD = _lidfam(ipd)
        vR = (iR >= 0) & (ipr <= ipd) & ~_lidfam(ipr); vC = (ipc >= 0) & (ipc <= ipd) & ~_lidfam(ipc)
        rc = np.where(vR & vC, np.maximum(ipr, ipc), np.where(vR, ipr, np.where(vC, ipc, -1)))
        # tra il primo salto e il segno piu' interno non ci deve essere niente di piu' scuro di un'ombra: una riga grigia
        # di matita o di sporco proprio sul bordo ha la tinta del coperchio ma e' piu' scura (CS_0393): e' carta, resta.
        bmin = L1[ipd, ar].copy()
        for s_ in range(1, 21):
            cand = ipd - s_
            v_ = L1[np.clip(cand, 0, nd - 1), ar]
            bmin = np.where((cand >= rc) & (rc >= 0), np.minimum(bmin, v_), bmin)
        fD &= ~(bmin < lid[:, 0] - 17.0)
        pick = np.where(~fD, ipd, rc)
        has = has & (pick >= 0)
        ip = np.clip(np.where(pick >= 0, pick, ipd), 1, nd - 2)
        useR = has & fD                                                        # (qui: bordo deciso piu' dentro del primo salto)
        best = np.where(~fD, bestd, np.maximum(g1[ip, ar], 2.2))
    y0, y1, y2 = g1[ip - 1, ar], g1[ip, ar], g1[ip + 1, ar]
    den = y0 - 2 * y1 + y2
    sub = np.clip(np.where(np.abs(den) > 1e-6, 0.5 * (y0 - y2) / np.where(np.abs(den) > 1e-6, den, 1), 0), -0.5, 0.5)
    e = ds[ip] + sub * 0.5 * k
    i_in = np.clip(ip - 6, 0, nd - 1); i_out = np.clip(ip + 6, 0, nd - 1)
    step = np.sqrt(((B1[i_in, ar] - B1[i_out, ar]) ** 2).sum(1))
    ok = has & (reach >= 4) & (ip <= nd - 9) & (best >= np.where(useR, 1.5, 2.2)) & (step >= 5.0)
    if paperc: lim_out, lim_in = 24.0 * k, 12.0 * k
    elif border: lim_out, lim_in = 4.0 * k, 4.0 * k                           # carta come il coperchio: ci si fida di prima
    else:
        # AL VIVO: le fasce di luce (sopra chiara e calda, sotto ombra) stanno dalla parte della lampada, cioe' sui lati
        # alto e basso: solo li' il bordo vero puo' stare parecchio DENTRO il contorno di prima
        lim_out, lim_in = 10.0 * k, 22.0 * k
        ok &= (e >= -4.0 * k) | (np.abs(nrm[:, 1]) > 0.5)
    if dbg is not None: dbg.update(useR=useR, iR=iR, bestd=bestd, ipd=ipd, ipr=ipr, rise=rise, sharp=sharp, useC=useC, ipc=ipc, bestc=bestc)
    if dbg is not None: dbg.update(g1=g1, g4=g4, S=S, bar=bar, reach=reach, ip=ip, best=best, step=step, e0=e.copy(), ok0=ok.copy(), has=has, pts=pts, nrm=nrm, ds=ds)
    ok &= (e <= lim_out) & (e >= -lim_in)
    info['misurati'] = round(float(ok.mean()), 2)
    if ok.mean() < 0.3: info['esito'] = 'bordo poco chiaro: resta'; return None
    idx = np.arange(n); gi = idx[ok]
    off = np.interp(idx, gi, e[gi], period=n)
    ps_ = np.searchsorted(gi, idx)
    dl = (idx - gi[(ps_ - 1) % len(gi)]) % n; dr = (gi[ps_ % len(gi)] - idx) % n
    dist = np.minimum(dl, dr)
    off = off * np.clip(1.0 - (dist - 15 * k) / (15 * k), 0, 1)               # dove non si misura per un tratto lungo: com'era
    off = _circ_median(off, 9)
    off = _circ_gauss(off, 2.0 * k)
    off = off - 0.4 * k                                                       # il taglio sta sul lato della carta del salto
    info['sposta'] = (round(float(np.percentile(off, 5)), 1), round(float(np.median(off)), 1), round(float(np.percentile(off, 95)), 1))
    newp = _smooth_closed(pts + off[:, None] * nrm, 1.5 * k)
    if dbg is not None: dbg.update(pts=pts, nrm=nrm, off=off, ok=ok, e=e, poly=newp, g1=g1, g4=g4, S=S)
    info['esito'] = 'contorno seguito sul bordo netto'
    newp, M, ox, oy = _level_poly(newp, M, ox, oy, dpi, info)
    return _poly_cut(img, out, al, M, ox, oy, newp, dpi, info)


FACE_EDGE = False            # (3.61) sostituita dal contorno vettoriale
_FACE_DBG = None


def _cut_hires(img, dpi, prior, bg_lab, contrast, wd=None):
    wd = float(wd or WORK_DPI_MAX); s = dpi / wd
    small = cv2.resize(img, None, fx=1.0 / s, fy=1.0 / s, interpolation=cv2.INTER_AREA)
    pr = None
    if prior is not None:
        (cx, cy), (w, h), a = prior
        pr = (((cx + 0.5) / s - 0.5, (cy + 0.5) / s - 0.5), (w / s, h / s), a)
    LAST_CUT.pop('_tr', None)
    out_w, al_w, ang = _cut_at(small, wd, pr, bg_lab, contrast)
    tr = LAST_CUT.get('_tr')
    if tr is None: return None
    Minv, ox, oy = tr
    Minv = np.asarray(Minv, np.float64)
    if Minv.shape == (2, 3): Minv = np.vstack([Minv, [0, 0, 1]])
    c = (s - 1.0) / 2.0                                         # centri dei pixel: x_piena = s * x_copia + (s - 1) / 2
    S = np.array([[s, 0, c], [0, s, c], [0, 0, 1]], np.float64)
    T = np.array([[1, 0, ox], [0, 1, oy], [0, 0, 1]], np.float64)
    M = S @ Minv @ T @ np.linalg.inv(S)                         # foto finale piena -> scansione piena
    Hh, Ww = int(round(al_w.shape[0] * s)), int(round(al_w.shape[1] * s))
    out = cv2.warpPerspective(img, M, (Ww, Hh), flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    al = cv2.resize(al_w, (Ww, Hh), interpolation=cv2.INTER_LINEAR)
    LAST_CUT['_tr'] = (M, 0, 0); LAST_CUT['alta_risoluzione'] = f'forma a {int(wd)} dpi, foto a {int(round(dpi))} dpi'
    return out, al, ang


# (4.86) IL GROSSO DEL MOTORE SI RIFA' SOLO SE SERVE. _cut_at (la ricerca della carta, i due scontorni, l'arbitro, il
# bordo finale: 15-25 s sulle carte col bordo irregolare) dipende SOLO dalla grezza, dai dpi, dalla carta vista
# nell'anteprima, dal fondo e da tre regolazioni: la sensibilita' (SENS), il bordo finale (FINAL_EDGE) e se si e'
# chiesta l'istantanea (controllato riga per riga: nessun'altra regolazione del laboratorio entra li' dentro). Nel
# laboratorio, cambiando forma (auto, forma, rettangolo, cartoncino...), lisciatura o le fasi dopo, quel pezzo e' gia'
# fatto: si riprende identico (risultato e dati del taglio) e si rifanno solo i passi che cambiano.
CUTAT_MEMO = False         # acceso solo dal laboratorio (cut_engine), non durante le scansioni
MEMO_OK = False            # True negli aiutanti (cutworker.py): nel processo principale niente memoria in piu'
CUTAT_MB = 600
_CUTAT = None
_CUTAT_LOCK = _thr.Lock()


def _deep(v):
    if isinstance(v, np.ndarray): return v.copy()
    if isinstance(v, dict): return {k: _deep(x) for k, x in v.items()}
    if isinstance(v, list): return [_deep(x) for x in v]
    if isinstance(v, tuple): return tuple(_deep(x) for x in v)
    if isinstance(v, set): return set(v)
    return v


def _cutat_key(img, dpi, prior, bg_lab, contrast):
    import hashlib
    h = hashlib.blake2b(digest_size=20)
    h.update(np.ascontiguousarray(img).data); h.update(repr((img.shape, str(img.dtype))).encode())
    bl = None if bg_lab is None else np.asarray(bg_lab, np.float64).tobytes()
    h.update(repr((float(dpi), repr(prior), bl, repr(contrast), float(SENS), FORCE == 'istantanea', bool(FINAL_EDGE))).encode())
    return h.hexdigest()


def _cut_at(img, dpi, prior=None, bg_lab=None, contrast=None):
    global _CUTAT
    key = None
    if CUTAT_MEMO:
        try:
            key = _cutat_key(img, dpi, prior, bg_lab, contrast)
            with _CUTAT_LOCK:
                if _CUTAT is None:
                    from collections import OrderedDict
                    _CUTAT = OrderedDict()
                hit = _CUTAT.get(key)
                if hit is not None: _CUTAT.move_to_end(key)
            if hit is not None:
                res, lc, wc, th = _deep(hit)
                LAST_CUT.clear(); LAST_CUT.update(lc); LAST_WC.clear(); LAST_WC.update(wc); LAST_THICK.clear(); LAST_THICK.update(th)
                return res
        except Exception:
            key = None
    res = _cut_at_run(img, dpi, prior, bg_lab, contrast)
    if key is not None:
        try:
            v = _deep((res, dict(LAST_CUT), dict(LAST_WC), dict(LAST_THICK)))
            with _CUTAT_LOCK:
                _CUTAT[key] = v
                def mb(x): return sum(a.nbytes for a in x[0] if isinstance(a, np.ndarray)) / 2 ** 20
                while len(_CUTAT) > 1 and sum(mb(x) for x in _CUTAT.values()) > CUTAT_MB: _CUTAT.popitem(last=False)
        except Exception:
            pass
    return res


def _cut_at_run(img, dpi, prior=None, bg_lab=None, contrast=None):
    # (4.86) la materia che l'arbitro potrebbe chiedere (3-4 s) dipende solo dalla scansione e dalla carta vista
    # nell'anteprima: con processori liberi si comincia subito, in parallelo. Se poi non serve si lascia perdere; se
    # serve vale solo se tutto quello che ha letto e' uguale a quello che avrebbe letto in fila (se no si rifa').
    spec = None
    if prior is not None and img.ndim == 3 and contrast is not None and not contrast and _par_n() >= 4 and _par_room(img, 260):
        try: spec = _spawn(cut_material, img, prior, dpi, force=True)
        except Exception: spec = None
    res = _straighten_and_cut2(img, dpi, prior, bg_lab, contrast)
    try:
        res = _referee(img, dpi, prior, res, spec)
    except Exception as e:
        LAST_CUT['arbitro'] = 'errore: %s' % e
    if FINAL_EDGE and img.ndim == 3 and not LAST_CUT.get('_contrast') and not LAST_CUT.get('istantanea'):     # (3.71) l'istantanea e' gia' un rettangolo liscio: non si ritocca
        try:
            r2 = _final_edge(img, res, dpi)
            if r2 is not None: res = r2
        except Exception as e:
            LAST_CUT['finale'] = 'errore: %s' % e
    return res


def _straighten_and_cut2(img, dpi, prior=None, bg_lab=None, contrast=None):
    """Zona scansionata -> (stampa raddrizzata, alpha, angolo). La stampa viene solo RUOTATA e ritagliata: mai deformata.
    Sul coperchio bianco, per la carta sottile, lo scontorno dalla materia fa da controllo a quello di prima: se quello
    di prima taglia DENTRO la carta (piu' corto di oltre 0,8 mm su un lato), vale quello dalla materia
    (CS_0387 retro, 10/11/2026: tagliato 3 mm sopra e sotto e con una striscia di coperchio di fianco)."""
    res = _straighten_and_cut(img, dpi, prior, bg_lab, contrast)
    alt = LAST_CUT.pop('_materia_alt', None)
    try:
        if alt is not None and LAST_CUT.get('mode') != 'materia':
            (ho, wo), (hm, wm) = res[0].shape[:2], alt['res'][0].shape[:2]
            if (ho > wo) != (hm > wm) and abs(ho - wo) > 0.05 * max(ho, wo): hm, wm = wm, hm      # girata di un quarto
            th = max(dpi * 0.033, 0.008 * max(ho, hm)); tw = max(dpi * 0.033, 0.008 * max(wo, wm))
            LAST_CUT['controllo'] = (int(hm - ho), int(wm - wo))
            if hm - ho > th or wm - wo > tw:
                LAST_CUT.update(mode='materia', prima=LAST_CUT.get('mode'),
                                materia='lo scontorno di prima tagliava dentro la carta (%d x %d px): vale la materia' % (hm - ho, wm - wo))
                LAST_CUT['_tr'] = alt['tr']
                return alt['res']
    except Exception as e:
        LAST_CUT['controllo'] = 'errore: %s' % e
    return res


def _forma_part(img, box, wA, hA, dpi, bg_lab, angle):
    """(4.86) lo scontorno dal tono sul coperchio bianco (pezzo di _straighten_and_cut, staccato per farlo in parallelo
    a quello dai lati). -> forma_res o None"""
    forma_res = None
    # coperchio bianco: scontorno di precisione sulla forma vera, misurando la distanza dal bianco del coperchio
    pad = int(dpi * 0.10)
    W, H = int(round(wA)) + 2 * pad, int(round(hA)) + 2 * pad
    dst = np.array([[pad, pad], [pad + wA, pad], [pad + wA, pad + hA], [pad, pad + hA]], np.float32)
    M = cv2.getPerspectiveTransform(box, dst)
    crop = cv2.warpPerspective(img, M, (W, H), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
    dw = dist_paper(crop, bg_lab, dpi)
    try:
        out, alpha = precise_cut(crop, dw, dpi, t_fixed=16.0, ratio=False)
        # CONTROLLO (CS_0325, 8/11/2026): cartoncino grigio-neutro quasi uguale al coperchio. Il taglio dal
        # tono trovava solo meta' carta; poi la fascia interna forzata 'piena' faceva sembrare buono il
        # risultato e i bordi venivano MANGIATI a morsi. Se la sagoma trovata dal tono non riempie il suo
        # stesso inviluppo convesso (una carta e' piena: anche le dentellature tolgono < 2%), non e' affidabile:
        # si usa il taglio dai 4 lati (gradiente), che su queste carte e' esatto.
        pm0 = (alpha > 128).astype(np.uint8)
        cs0, _ = cv2.findContours(pm0, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cs0: raise ValueError('nessuna sagoma')
        h0 = np.zeros_like(pm0); cv2.fillPoly(h0, [cv2.convexHull(max(cs0, key=cv2.contourArea))], 1)
        solid0 = pm0.sum() / max(1, h0.sum())
        if solid0 < 0.97:
            LAST_CUT.update(mode='lati', why=f'sagoma dal tono incompleta ({solid0:.3f})')
            raise ValueError('sagoma dal tono incompleta')
        # dentro la stampa non ci sono buchi (bianchi della foto uguali al coperchio): la forma vera conta
        # solo nella fascia vicino al bordo; fuori dal rettangolo trovato non c'è carta
        rectm = np.zeros(alpha.shape, np.uint8)
        cv2.rectangle(rectm, (pad, pad), (pad + int(round(wA)), pad + int(round(hA))), 255, -1)
        # la sagoma della carta (dal tono) decide; il rettangolo trovato serve solo come limite largo
        pm = (alpha > 128).astype(np.uint8)
        cs_, _ = cv2.findContours(pm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if cs_:
            hull = np.zeros_like(pm); cv2.fillPoly(hull, [cv2.convexHull(max(cs_, key=cv2.contourArea))], 255)
            rr = cv2.dilate(rectm, cv2.getStructuringElement(cv2.MORPH_RECT, (int(dpi * 0.1) * 2 + 1,) * 2))
            rectm = cv2.bitwise_and(hull, rr)
        e_in = max(3, int(dpi * 0.07)); e_out = max(3, int(dpi * 0.03))
        inner = cv2.erode(rectm, cv2.getStructuringElement(cv2.MORPH_RECT, (2 * e_in + 1, 2 * e_in + 1)))
        outer = cv2.dilate(rectm, cv2.getStructuringElement(cv2.MORPH_RECT, (2 * e_out + 1, 2 * e_out + 1)))
        alpha = np.where(inner > 0, 255, np.where(outer > 0, alpha, 0)).astype(np.uint8)
        out = np.where(inner[..., None] > 0, crop, out)
        try:
            out, alpha = clean_rim(out, alpha, dpi)
        except Exception:
            pass
        try:
            out, alpha = vectorize_edge(out, alpha, dpi)
        except Exception:
            pass
        ys, xs = np.where(alpha > 0)
        fill = (alpha > 128).sum() / float(wA * hA)
        if len(ys) and 0.85 < fill < 1.15:
            y0, y1, x0, x1 = max(ys.min() - 2, 0), ys.max() + 3, max(xs.min() - 2, 0), xs.max() + 3
            forma_res = (out[y0:y1, x0:x1], alpha[y0:y1, x0:x1], angle, np.linalg.inv(M), x0, y0)
    except Exception:
        pass
    return forma_res


def _lati_part(img, work, gray, box, wA, hA, dpi, bg_lab, color):
    """(4.86) fondo bianco, scontorno dai 4 lati (pezzo di _straighten_and_cut) -> (angoli sulla grezza, angolo, res)"""
    pad = int(dpi * 0.12)
    W, H = int(round(wA)) + 2 * pad, int(round(hA)) + 2 * pad
    dst = np.array([[pad, pad], [pad + wA, pad], [pad + wA, pad + hA], [pad, pad + hA]], np.float32)
    M = cv2.getPerspectiveTransform(box, dst)
    D = cv2.warpPerspective(to_gray(work), M, (W, H), flags=cv2.INTER_LINEAR, borderValue=int(np.median(gray[:4])))
    LAST_CUT['mode'] = 'lati'
    corners, edge, insets = _tight_corners(D, dpi, pad)
    Minv = np.linalg.inv(M)
    src = cv2.perspectiveTransform(corners.reshape(-1, 1, 2), Minv).reshape(-1, 2).astype(np.float32)
    angle = math.degrees(math.atan2(src[1][1] - src[0][1], src[1][0] - src[0][0]))
    res = None
    if color:
        try:
            srcE = cv2.perspectiveTransform(edge.reshape(-1, 1, 2), Minv).reshape(-1, 2).astype(np.float32)
            res = _shape_in_rect(img, srcE, bg_lab, dpi)
        except Exception:
            res = None
    return src, angle, res


def _straighten_and_cut(img, dpi, prior=None, bg_lab=None, contrast=None):
    """Zona scansionata ad alta risoluzione -> (stampa raddrizzata, alpha, angolo).
    Fondo a contrasto (nero o colorato): scontorno di precisione che segue la forma vera della carta.
    Fondo bianco: rettangolo pulito appena dentro il bordo della carta."""
    LAST_CUT.clear(); LAST_CUT['mode'] = 'forma'
    if bg_lab is None or contrast is None:
        bg_lab, contrast = background_model(img)
    LAST_CUT['_contrast'] = bool(contrast)
    color = img.ndim == 3
    gray = to_gray(img)
    if contrast and color:
        bg_bgr = cv2.cvtColor(np.uint8([[np.clip(bg_lab, 0, 255)]]), cv2.COLOR_LAB2BGR)[0, 0]
        work = _mask_outside_prior(img, prior, dpi, bg_bgr)
        f = 200.0 / dpi
        small = cv2.resize(work, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        found = detect_prints_color(small, 200.0, bg_lab, min_in=0.8)
    else:
        bgv = _bg_value_gray(gray, prior, dpi)
        work = _mask_outside_prior(img, prior, dpi, bgv if not color else (bgv, bgv, bgv))
        f = 200.0 / dpi
        if color:
            small = cv2.resize(work, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            found = detect_prints_white(small, 200.0, bg_lab, min_in=0.8)
        else:
            small = cv2.resize(to_gray(work), None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            found = detect_prints(small, 200.0, min_in=0.8)
    if found:
        r = max(found, key=lambda x: x[0][1][0] * x[0][1][1])[0]
        rect = ((r[0][0] / f, r[0][1] / f), (r[1][0] / f, r[1][1] / f), r[2])
    elif prior is not None:
        rect = prior
    else:
        return img, np.full(img.shape[:2], 255, np.uint8), 0.0
    box = _order(cv2.boxPoints(rect))
    wA = np.linalg.norm(box[1] - box[0]); hA = np.linalg.norm(box[3] - box[0])
    angle = math.degrees(math.atan2(box[1][1] - box[0][1], box[1][0] - box[0][0]))

    forma_res = None; par_job = None
    if not contrast and color:
        # 1) scontorno dalla MATERIA (colore + grana della carta): l'ombra portata non lo sposta
        # La stampa ritrovata qui a 200 dpi puo' essere solo la FOTO dentro un passe-partout bianco (CS_0407): l'anteprima
        # invece aveva visto tutta la carta. Se la stampa dell'anteprima e' ben piu' grande e contiene questa, la materia
        # la prova prima su quella.
        tries = [rect]
        if prior is not None:
            pa, ra = prior[1][0] * prior[1][1], rect[1][0] * rect[1][1]
            if pa > 1.15 * ra and cv2.pointPolygonTest(cv2.boxPoints(prior).astype(np.float32), tuple(map(float, rect[0])), False) >= 0:
                tries = [prior, rect]
        mt = None
        for k, rr in enumerate(tries):
            try:
                mt = cut_material(img, rr, dpi)
            except Exception as e:
                mt = None; LAST_CUT['materia'] = 'errore: %s' % e
            if mt is not None or '_materia_alt' in LAST_CUT:
                if k == 0 and len(tries) > 1: LAST_CUT['rett_anteprima'] = True
                break
            if k == 0 and len(tries) > 1:
                LAST_CUT['materia_anteprima'] = '%s (%s)' % (LAST_CUT.get('materia', ''), LAST_CUT.get('bianco', ''))
        if mt is not None:
            LAST_CUT['mode'] = 'materia'
            return mt
        wc = None
        if USE_BORDO:
            try:
                wc = cut_white(img, rect, bg_lab, dpi)
            except Exception:
                wc = None
        if wc is not None:
            LAST_CUT.update(mode='bordo', evidence=round(float(LAST_WC.get('evidence', 0)), 3))
            return wc
        # coperchio bianco: scontorno di precisione sulla forma vera, misurando la distanza dal bianco del coperchio
        # (4.86) in parallelo con lo scontorno dai lati (sotto), stesso identico risultato del giro in fila
        if _par_n() > 1 and _par_room(img, 140):
            par_job = _spawn(_forma_part, img, box, wA, hA, dpi, bg_lab, angle)
        else:
            forma_res = _forma_part(img, box, wA, hA, dpi, bg_lab, angle)
        # se la carta è troppo uguale al coperchio: rettangolo pulito come prima

    if contrast and color:
        pad = int(dpi * 0.05)
        W, H = int(round(wA)) + 2 * pad, int(round(hA)) + 2 * pad
        dst = np.array([[pad, pad], [pad + wA, pad], [pad + wA, pad + hA], [pad, pad + hA]], np.float32)
        M = cv2.getPerspectiveTransform(box, dst)
        crop = cv2.warpPerspective(work, M, (W, H), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
        out, alpha = precise_cut(crop, dist_map(crop, bg_lab), dpi)
        try:
            out, alpha = vectorize_edge(out, alpha, dpi)
        except Exception:
            pass
        ys, xs = np.where(alpha > 0)
        y0, y1, x0, x1 = max(ys.min() - 2, 0), ys.max() + 3, max(xs.min() - 2, 0), xs.max() + 3
        return out[y0:y1, x0:x1], alpha[y0:y1, x0:x1], angle

    # fondo bianco: carta e vetro hanno quasi lo stesso grigio. Raddrizzo con margine, poi trovo i 4 lati
    # della carta dal primo gradiente netto venendo da fuori, faccio rette robuste e taglio appena dentro.
    if par_job is not None:
        # (4.86) lo scontorno dai lati gira qui mentre quello dal tono finisce nell'altro filo; poi si rimettono in fila
        lati_job = _spawn(_lati_part, img, work, gray, box, wA, hA, dpi, bg_lab, color, thread=False)
        _ok, forma_res = _join(par_job, check=False)          # partito al suo punto esatto: niente da controllare
        ok_, lr = _join(lati_job)                             # ha letto qualcosa che il tono ha cambiato? allora in fila
        src, angle, res = lr if ok_ else _lati_part(img, work, gray, box, wA, hA, dpi, bg_lab, color)
    else:
        src, angle, res = _lati_part(img, work, gray, box, wA, hA, dpi, bg_lab, color)
    if color:
        if res is not None and forma_res is not None:
            # due scontorni: quello dal tono (segue dentellature e morsi) e quello dai bordi (angoli ad arco, lati
            # lisci). Vince quello che sbaglia meno nella scansione vera: meno coperchio dentro e meno carta fuori,
            # appena al di qua e al di la' del contorno (CS_0384 vs CS_0323/0324, 9/11/2026)
            lm = _raw_lid(img)
            s_f = _contour_score(lm, forma_res[1], forma_res[3], forma_res[4], forma_res[5])
            tr = LAST_CUT.get('_tr')
            s_l = _contour_score(lm, res[1], tr[0], tr[1], tr[2]) if tr else 9.0
            LAST_CUT['score'] = (round(s_f, 3), round(s_l, 3))
            if s_f < s_l - 0.03:          # a pari merito vince il contorno liscio dai bordi
                LAST_CUT['mode'] = 'forma'; LAST_CUT['_tr'] = (forma_res[3], forma_res[4], forma_res[5])
                return forma_res[0], forma_res[1], forma_res[2]
        if res is not None:
            LAST_CUT['mode'] = 'lati+forma'
            return res[0], res[1], angle
    if forma_res is not None:
        LAST_CUT['mode'] = 'forma'; LAST_CUT['_tr'] = (forma_res[3], forma_res[4], forma_res[5])
        return forma_res[0], forma_res[1], forma_res[2]
    Wf = int(round((np.linalg.norm(src[1] - src[0]) + np.linalg.norm(src[2] - src[3])) / 2))
    Hf = int(round((np.linalg.norm(src[3] - src[0]) + np.linalg.norm(src[2] - src[1])) / 2))
    dst2 = np.array([[0, 0], [Wf - 1, 0], [Wf - 1, Hf - 1], [0, Hf - 1]], np.float32)
    out = cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst2), (Wf, Hf), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
    return out, np.full(out.shape[:2], 255, np.uint8), angle


# ------------------------------------------------------------------ scontorno dalla materia (9/11/2026)
# Carta spessa (carte de visite, cartoncini) sul coperchio bianco: l'ombra portata sta FUORI dalla carta ed e'
# coperchio in ombra: grigio neutro (o con una dominante debole nella penombra), liscio. La carta ha un colore
# suo e una grana. Lo scontorno si prende dalla materia, non dal tono: l'ombra non lo puo' spostare (CS_0388).
USE_BORDO = False
MATERIA_MIN_SHADOW = 0.5
MATERIA_MIN_PAPER = 3.6


def _texture(img, sig=0.7):
    """grana fine: derivata seconda minima sulle 4 direzioni (un bordo dritto o una sfumatura non contano)"""
    g = cv2.GaussianBlur(to_gray(img).astype(np.float32), (0, 0), sig)
    outs = []
    for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1)):
        k = np.zeros((5, 5), np.float32); k[2, 2] = -2; k[2 + 2 * dy, 2 + 2 * dx] = 1; k[2 - 2 * dy, 2 - 2 * dx] = 1
        d2 = np.abs(cv2.filter2D(g, cv2.CV_32F, k))
        a = np.zeros((9, 9), np.float32)
        for t in range(-4, 5): a[4 + t * dy, 4 + t * dx] = 1 / 9.0
        outs.append(cv2.filter2D(d2, cv2.CV_32F, a))
    return np.min(outs, 0)


def _fill_holes(m):
    pad = cv2.copyMakeBorder((1 - m).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=1)
    cv2.floodFill(pad, None, (0, 0), 2)
    return (pad[1:-1, 1:-1] != 2).astype(np.uint8)


def _white_border(m, L, L0, sh, da, db, dpi, info=None):
    """BORDO BIANCO (10/11/2026, CS_0404 / 0406 / 0407). Il bordo bianco o grigio chiaro della stampa ha quasi lo stesso
    colore del coperchio: la maschera si fermava sulla foto e lo tagliava via. Lo si riconosce da tre cose insieme:
      - e' un po' piu' scuro del coperchio (5-20%) e appena caldo, piatto (non sfuma come un'ombra);
      - e' una fascia larga attaccata alla foto (la penombra accanto a una carta spessa e' larga pochi pixel);
      - all'esterno finisce con un GRADINO netto verso il coperchio.
    Se non c'e' tutto, la maschera resta quella di prima.
    (3.70, POLAROID) La cornice di una polaroid e' un grigio chiaro NEUTRO (niente dominante: a tratti non passava la
    prova del colore, e la fascia larga sotto veniva tagliata) ed e' SPESSA: subito fuori dal bordo non c'e' il coperchio
    chiaro ma la riga scura dell'ombra di contatto, e il chiaro torna qualche pixel piu' in la'. Se la prova di prima
    dice no, se ne fa una seconda: fascia = piu' scura del coperchio e PIATTA punto per punto (anche senza colore),
    gradino misurato tra il piano della fascia e il coperchio 15-30 px piu' fuori, e bordo esterno NETTO per quasi
    tutto il giro (un'ombra larga sfuma, la carta finisce di colpo). Quello che la prova di prima accettava resta
    identico."""
    if info is not None: info['bianco'] = ''
    H, W = m.shape
    band = (sh < 0.955) & (sh > 0.78)
    ro = max(4, int(dpi * 0.015)); ko = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ro + 1, 2 * ro + 1))
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    e = max(2, int(dpi * 0.006)); ke = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * e + 1, 2 * e + 1))
    ell = lambda r: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    msum = max(1, int(m.sum()))

    def prova(cand, spessa):
        """-> (m2 oppure None, testo)"""
        cand = cv2.morphologyEx(cand.astype(np.uint8), cv2.MORPH_OPEN, ko) & (m == 0)
        if cand.sum() < 0.02 * msum: return None, ''
        n, lb = cv2.connectedComponents(cand, connectivity=8)
        # (3.71) carta spessa: attorno alla foto la fascia 'piatta' comincia qualche pixel piu' in la' (accanto al bordo netto
        # della foto la luce non e' piatta): per dire che 'tocca la foto' si guarda fino a 0,03 pollici, e la fessura si chiude
        kt = ell(max(3, int(dpi * 0.03))) if spessa else k3
        touch = np.unique(lb[(cv2.dilate(m, kt) > 0) & (cand > 0)]); touch = touch[touch > 0]
        if not len(touch): return None, 'no: non tocca la foto'
        add = np.isin(lb, touch)
        m2 = (m | add).astype(np.uint8)
        if spessa: m2 = cv2.morphologyEx(m2, cv2.MORPH_CLOSE, kt)
        m2 = _fill_holes(m2)
        added = (m2 > 0) & (m == 0)
        if added.sum() < 0.02 * msum: return None, ''
        # piatta: dentro la fascia la luce non sale andando verso fuori (l'ombra si')
        dist = cv2.distanceTransform((m == 0).astype(np.uint8), cv2.DIST_L2, 3)
        dw = dist[added]; Lw = L[added]
        half = np.median(dw)
        flat = float(np.median(Lw[dw > half]) - np.median(Lw[dw <= half])) if (dw > half).any() and (dw <= half).any() else 99.0
        wid = float(np.percentile(dw, 90))
        addn = cv2.dilate(added.astype(np.uint8), ell(2 * e))
        if not spessa:
            # gradino all'esterno: subito fuori il coperchio e' chiaro, subito dentro c'e' la carta
            outer = (cv2.dilate(m2, ke) > 0) & (cv2.dilate(m2, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))) == 0)
            inner = (m2 > 0) & (cv2.erode(m2, ke) == 0) & added
            near_out = outer & (addn > 0)
            step = float(np.median(L[near_out]) - np.median(L[inner])) if near_out.any() and inner.any() else 0.0
            ok = flat < 6.0 and step > 0.03 * L0 and wid > dpi * 0.02
            return (m2 if ok else None), '%s: fascia %.0f px, piatta %.1f, gradino %.1f' % ('si' if ok else 'no', wid, flat, step)
        # carta spessa: il coperchio chiaro si misura OLTRE l'ombra di contatto, e il bordo deve essere netto
        # (3.71: l'ombra di una instax, piu' spessa, e' piu' larga da un lato: anello fino a 42 px e si guarda la parte chiara)
        far = (_dilate_big(m2, ell(14 * e)) > 0) & (cv2.dilate(m2, ell(6 * e)) == 0) & (_dilate_big(added.astype(np.uint8), ell(16 * e)) > 0)   # (5.0)
        step = float(np.percentile(L[far], 75) - np.median(Lw)) if far.any() else 0.0
        bd = (cv2.dilate(m2, k3) > 0) & (m2 == 0) & (addn > 0)
        netto = float((gmax[bd] > 1.5).mean()) if bd.any() else 0.0
        tocca = bool(m2[0].any() or m2[-1].any() or m2[:, 0].any() or m2[:, -1].any())
        # (la cornice vicino alla foto scura e' un filo piu' scura che lontano: 'piatta' qui tollera fino al 4% del coperchio;
        #  un'ombra che sfuma ne fa il 15% e non ha il bordo netto)
        ok = flat < 0.04 * L0 and step > 0.05 * L0 and wid > dpi * THICK_MIN_IN and netto >= 0.9 and not tocca      # fascia LARGA (almeno 1 cm): la base di una istantanea
        giro = 0.0
        if not ok and flat < 0.04 * L0 and step > 0.05 * L0 and netto >= 0.9 and not tocca and dpi * THICK_MIN_RING < wid <= dpi * THICK_MIN_IN:
            # (3.74) CORNICE STRETTA MA TUTTO INTORNO (pellicole a strappo tipo FP-100, stampe con la cornice piatta di
            # 4-8 mm): stessa regola delle istantanee, con una condizione in piu': la fascia deve girare attorno alla foto
            # su tutti e quattro i lati. Una fascia chiara da una parte sola (il fianco di un cartoncino, CS_0325) no.
            ring = (dist > dpi * 0.03) & (dist <= dpi * 0.06)
            giro = float(added[ring].mean()) if ring.any() else 0.0
            ok = giro >= 0.85
        if info is not None: info['giro'] = giro
        if FORCE == 'istantanea':
            # (3.74) chiesta a mano: basta una cornice chiara e piatta di almeno 3 mm con il bordo abbastanza netto
            # (pellicole a strappo tipo FP-100: carta sottile, cornice stretta e uguale sui quattro lati)
            ok = flat < 0.06 * L0 and step > 0.03 * L0 and wid > dpi * 0.12 and netto >= 0.6 and not tocca
        if info is not None: info['fascia'] = wid
        return (m2 if ok else None), '%s (carta spessa): fascia %.0f px, piatta %.1f, gradino %.1f, bordo netto %.0f%%' % (
            'si' if ok else 'no', wid, flat, step, 100 * netto)

    colore = (db > 1.0) | (np.abs(da) > 0.8)
    m2, txt = (None, '') if FORCE == 'istantanea' else prova(band & colore, False)
    if m2 is None and WHITE_THICK:
        # gradiente della luce: fine (bordo netto) e lisciato (fascia piatta)
        g1 = np.hypot(cv2.Sobel(L, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(L, cv2.CV_32F, 0, 1, ksize=3)) / 8.0
        gmax = cv2.dilate(g1, ell(2 * e))
        Ls = cv2.GaussianBlur(L, (0, 0), max(2.0, dpi * 0.005))
        gs = np.hypot(cv2.Sobel(Ls, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(Ls, cv2.CV_32F, 0, 1, ksize=3)) / 8.0
        m2b, txtb = prova(band & (colore | (gs < 0.4)), True)
        if m2b is not None:
            try:
                m2b, quad = _thick_rect(m2b, L, dpi)
                if quad is not None and info is not None: info['quad'] = quad
                elif quad is None: txtb += ' · lati non rifatti (%s)' % LAST_THICK.get('no', '?')
            except Exception as ex:
                txtb += ' · lati non rifatti (%s)' % ex
        if m2b is None and FORCE == 'istantanea':
            # chiesta a mano ma la cornice non c'e': si torna alla prova di sempre (un bordo bianco sottile resta preso)
            m2, txt = prova(band & colore, False)
        if m2b is not None or not txt: m2, txt = m2b, (txtb if m2b is not None or not txt else txt)
        elif txtb: txt = txt + ' · ' + txtb
    if info is not None: info['bianco'] = txt
    return m2 if m2 is not None else m


THICK_MIN_RING = 0.14     # ...oppure 3,5 mm se la fascia gira tutto intorno alla foto (cornice stretta)
THICK_MIN_IN = 0.4        # larghezza minima della fascia perche' la cornice si riconosca DA SOLA (pollici): 1 cm
WHITE_THICK = True        # (3.70) seconda prova del bordo bianco per la carta spessa e neutra (polaroid)


LAST_THICK = {}

def _thick_no(m2, why):
    LAST_THICK['no'] = why; return m2, None


def _thick_rect(m2, L, dpi):
    """(3.70) Carta spessa col bordo chiaro (polaroid): la fascia piatta puo' allargarsi nel coperchio in ombra dal lato
    opposto alla lampada e fermarsi qualche pixel prima del bordo dagli altri. La carta pero' e' un rettangolo: ogni lato
    si cerca come la RIGA piu' netta li' vicino (il bordo vero: l'ombra sfuma, non fa una riga), ci si passa una retta
    e si rifa' la sagoma dai quattro lati. Se un lato non si trova bene, la sagoma resta quella di prima."""
    LAST_THICK.clear()
    k = dpi / 600.0
    cs, _ = cv2.findContours(m2.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea)
    (cx, cy), (w, h), ang = cv2.minAreaRect(c)
    if float(m2.sum()) / max(1.0, w * h) < 0.93: return _thick_no(m2, "non e' un rettangolo")                 # non e' un rettangolo: non si tocca
    th = math.radians(ang); ux, uy = math.cos(th), math.sin(th); vx, vy = -uy, ux
    din, dout = int(round(70 * k)), int(round(20 * k))
    ds = np.arange(-din, dout + 1, dtype=np.float32)
    lines = []
    for (tx, ty, nx, ny, half, hn) in ((ux, uy, vx, vy, w / 2, h / 2), (ux, uy, -vx, -vy, w / 2, h / 2),
                                       (vx, vy, ux, uy, h / 2, w / 2), (vx, vy, -ux, -uy, h / 2, w / 2)):
        ss = np.arange(-half * 0.84, half * 0.84, 6 * k, dtype=np.float32)
        if len(ss) < 20: return _thick_no(m2, 'lato troppo corto')
        bx = cx + nx * hn + tx * ss[:, None] + nx * ds[None, :]
        by = cy + ny * hn + ty * ss[:, None] + ny * ds[None, :]
        P = cv2.remap(L, bx.astype(np.float32), by.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        G = np.abs(np.gradient(cv2.GaussianBlur(P, (0, 0), sigmaX=1.0, sigmaY=0.01), axis=1))
        # Il bordo della faccia chiara: venendo da DENTRO la carta, il punto dove la luce LASCIA il piano della cornice.
        # Piu' fuori c'e' la riga scura del fianco della pellicola e dell'ombra di contatto, che verso il coperchio fa un
        # salto anche piu' forte ma non e' la carta: quella resta fuori.
        Pm = np.median(cv2.GaussianBlur(P, (0, 0), sigmaX=1.0, sigmaY=0.01), 0); gm = np.median(G, 0)
        n0 = max(6, int(round(12 * k)))
        p0 = float(np.median(Pm[:n0])); sd = float(np.median(np.abs(Pm[:n0] - p0)))
        # il piano si misura sui pixel appena prima (la cornice vicino alla foto scura non e' perfettamente uniforme)
        ref = np.array([np.median(Pm[max(0, i - n0 - 3):max(1, i - 3)]) for i in range(len(Pm))])
        far = np.where((np.abs(Pm - ref) > max(2.5, 6 * sd)) & (np.arange(len(Pm)) >= n0))[0]
        if not len(far): return _thick_no(m2, 'nessuna riga netta')
        # (finestra stretta attorno al punto dove la luce lascia il piano: se la riga scura del fianco e' sottile, il suo
        #  lato esterno, piu' forte, non deve vincere)
        lo, hi = max(1, far[0] - int(round(4 * k))), min(len(gm) - 1, far[0] + int(round(1 * k)) + 1)
        d0 = lo + int(np.argmax(gm[lo:hi]))
        a, b = max(0, d0 - 2), min(G.shape[1], d0 + 3)
        Gw = G[:, a:b]; j = np.argmax(Gw, 1)
        good = Gw[np.arange(len(j)), j] > 0.5
        if good.sum() < 0.6 * len(ss): return _thick_no(m2, 'riga netta su meno del 60% del lato')
        # sotto il pixel: baricentro del gradiente attorno al massimo
        idx = np.arange(Gw.shape[1])[None, :]
        dd = (idx * Gw).sum(1) / np.maximum(Gw.sum(1), 1e-6) + a - din
        x, y = ss[good].astype(np.float64), dd[good].astype(np.float64)
        keep = np.ones(len(x), bool)
        for _ in range(4):
            pa, pb = np.polyfit(x[keep], y[keep], 1); r = y - (pa * x + pb)
            mad = float(np.median(np.abs(r[keep] - np.median(r[keep])))); keep = np.abs(r) <= max(2.5 * 1.4826 * mad, 0.8)
            if keep.sum() < 0.5 * len(x): return _thick_no(m2, 'lato non dritto')
        if abs(math.degrees(math.atan(pa))) > 1.5: return _thick_no(m2, 'lato fuori squadra')
        # retta nel piano dell'immagine: punto + direzione
        p0 = np.array([cx + nx * (hn + pb), cy + ny * (hn + pb)]); dr = np.array([tx + nx * pa, ty + ny * pa])
        lines.append((p0, dr / np.linalg.norm(dr)))
    def cross(l1, l2):
        (p, d), (q, e) = l1, l2
        A = np.array([[d[0], -e[0]], [d[1], -e[1]]]); t = np.linalg.solve(A, q - p); return p + d * t[0]
    top, bot, rgt, lft = lines            # (+v, -v, +u, -u)
    Q = np.array([cross(top, rgt), cross(rgt, bot), cross(bot, lft), cross(lft, top)])
    w2 = float(np.linalg.norm(Q[0] - Q[3])); h2 = float(np.linalg.norm(Q[0] - Q[1]))
    if not (w - 60 * k <= w2 <= w + 30 * k and h - 60 * k <= h2 <= h + 30 * k): return _thick_no(m2, 'misure diverse dalla sagoma')
    out = np.zeros_like(m2, dtype=np.uint8)
    cv2.fillPoly(out, [np.round(Q * 16).astype(np.int32)], 1, lineType=cv2.LINE_8, shift=4)
    r = max(2, int(round(dpi * 0.012)))                                           # angoli appena arrotondati, come la cornice
    out = cv2.morphologyEx(out, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    if out[0].any() or out[-1].any() or out[:, 0].any() or out[:, -1].any(): return _thick_no(m2, 'tocca il bordo')
    return out, Q


def _round_rect_alpha(Q, shape, r, inset=0.8):
    """(3.70) maschera di un rettangolo dai suoi 4 vertici (sotto il pixel), con gli angoli arrotondati di raggio r e il
    bordo sfumato giusto: e' la sagoma di una istantanea, liscia per costruzione. inset: il bordo sta un filo dentro la
    carta, cosi' non resta la riga dell'ombra o del coperchio."""
    Q = np.asarray(Q, np.float64); c0 = Q.mean(0); pts = []
    rs = list(r) if isinstance(r, (list, tuple)) else [r] * 4      # (4.39) un raggio per angolo, misurato
    for i in range(4):
        p = Q[i]; u = Q[i - 1] - p; v = Q[(i + 1) % 4] - p
        u /= np.linalg.norm(u); v /= np.linalg.norm(v)
        p = p + (u + v) * inset                                   # un filo dentro lungo i due lati
        r = max(0.05, float(rs[i]))
        th = math.acos(float(np.clip(u @ v, -1, 1))); t = r / math.tan(th / 2)
        bis = (u + v) / np.linalg.norm(u + v); cc = p + bis * (r / math.sin(th / 2))
        a1 = math.atan2(*(p + u * t - cc)[::-1]); a2 = math.atan2(*(p + v * t - cc)[::-1])
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        for q in np.linspace(0, 1, 13): pts.append(cc + r * np.array([math.cos(a1 + da * q), math.sin(a1 + da * q)]))
    al = np.zeros(shape, np.uint8)
    cv2.fillPoly(al, [np.round(np.array(pts) * 16).astype(np.int32)], 255, lineType=cv2.LINE_AA, shift=4)
    return al


def material_mask(img, dpi, center=None, info=None):
    """Maschera della carta su coperchio bianco, a prova d'ombra. None se non si trova un nucleo di carta."""
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 1.0).astype(np.float32) / 255, cv2.COLOR_BGR2LAB); lab[..., 0] *= 2.55
    H, W = lab.shape[:2]; f = max(6, int(dpi * 0.02))
    fr = np.concatenate([lab[:f].reshape(-1, 3), lab[-f:].reshape(-1, 3), lab[:, :f].reshape(-1, 3), lab[:, -f:].reshape(-1, 3)])
    # coperchio = la parte chiara della cornice (una stampa vicina o l'ombra non devono spostarlo)
    Lq = float(np.percentile(fr[:, 0], 70)); sel = fr[:, 0] > Lq - 8
    L0, a0, b0 = np.median(fr[sel], 0)
    L = lab[..., 0]; da = lab[..., 1] - a0; db = lab[..., 2] - b0
    sh = L / L0
    # nella penombra chiara il coperchio prende una dominante gialla: la soglia sul giallo sale con la luce
    tb = 2.2 + 3.3 * np.clip((sh - 0.76) / 0.06, 0, 1)
    weak = (db > tb) | (np.abs(da) > 2.5) | (sh < 0.62) | (db < -7)
    strong = (db > 6.0) | (np.abs(da) > 4.0) | (sh < 0.55)
    r = max(2, int(dpi * 0.007)); ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    s = cv2.morphologyEx(strong.astype(np.uint8), cv2.MORPH_OPEN, ker)
    n, lb, st, _ = cv2.connectedComponentsWithStats(s, 8)
    if n < 2: return None
    if center is not None:
        cx, cy, hw, hh = center
        zone = lb[max(0, int(cy - hh)):int(cy + hh), max(0, int(cx - hw)):int(cx + hw)]
        cnt = np.bincount(zone.ravel(), minlength=n); cnt[0] = 0
        if cnt.max() == 0: return None
        core = (lb == int(np.argmax(cnt))).astype(np.uint8)
    else:
        core = (lb == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
    # cresce nella carta debole, ma non attraverso ponti sottili (penombra colorata staccata dalla carta)
    w = weak.astype(np.uint8) | core
    we = cv2.erode(w, ker)
    n, lb = cv2.connectedComponents(we, connectivity=8)
    ov = np.bincount(lb[core > 0], minlength=n); ov[0] = 0
    if ov.max() == 0: return None
    m = _fill_holes(cv2.dilate((lb == int(np.argmax(ov))).astype(np.uint8), ker) & w)
    m0 = m.copy()
    # smusso illuminato (chiaro, poco colore): vicino alla sagoma, dove c'e' grana di carta e un filo di colore, e' carta
    T = cv2.blur(_texture(img), (3, 3))
    Tf = np.concatenate([T[:f].ravel(), T[-f:].ravel(), T[:, :f].ravel(), T[:, -f:].ravel()])
    t0 = float(np.median(Tf)); tthr = max(0.9, 2.0 * t0)
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    rd = int(dpi * 0.035); kd = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rd + 1, 2 * rd + 1))
    near = (cv2.dilate(m, kd) > 0) & (m == 0)
    add = near & (T > tthr) & (db > 3.8)        # (penombra che 'trema' accanto a un bordo strappato: db fino a 3.5)
    m = cv2.morphologyEx(m | add.astype(np.uint8), cv2.MORPH_CLOSE, k5)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, ker) | m0
    n, lb = cv2.connectedComponents(m, connectivity=8)
    if n > 2:
        ov = np.bincount(lb[m0 > 0], minlength=n); ov[0] = 0; m = (lb == int(np.argmax(ov))).astype(np.uint8)
    # tacche residue (smusso liscio): piccole, chiuse dentro la sagoma
    rc = int(dpi * 0.03); kc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rc + 1, 2 * rc + 1))
    mp = cv2.copyMakeBorder(m, rc + 2, rc + 2, rc + 2, rc + 2, cv2.BORDER_CONSTANT, value=0)
    cl = cv2.morphologyEx(mp, cv2.MORPH_CLOSE, kc)[rc + 2:-rc - 2, rc + 2:-rc - 2]
    res = (cl > 0) & (m == 0) & (db > 3.0) & (sh < 0.93)
    m = cv2.morphologyEx(m | res.astype(np.uint8), cv2.MORPH_OPEN, ker) | m0
    m = _fill_holes(m)
    m = _white_border(m, L, L0, sh, da, db, dpi, info)
    if info is not None:
        k12 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(dpi * 0.02) + 1,) * 2)
        ring = (cv2.dilate(m, k12) > 0) & (cv2.dilate(m, k5) == 0)
        info.update(lid=(float(L0), float(a0), float(b0)), tthr=float(tthr), shadow=float((sh[ring] < 0.9).mean()) if ring.any() else 0.0)
    return m


_SNAP_DBG = False


def _circ_median(x, k):
    n = len(x); r = k // 2
    xx = np.concatenate([x[-r:], x, x[:r]])
    return np.median(np.lib.stride_tricks.sliding_window_view(xx, k), axis=1)


WHITE_WALK = True

def _vector_snap(bgr, alpha, dpi, lid=None, tthr=None, up=4, bianco=False):
    """Tracciato vettoriale della sagoma, punto per punto lungo la normale:
    1) dove la carta ha grana, il bordo e' dove FINISCE la grana (o il colore pieno): la fascia liscia e appena
       colorata attaccata alla carta e' coperchio in ombra che riflette la carta, e va via;
    2) poi ogni punto va sul gradino vero li' vicino (entro 2 px);
    3) lisciatura forte dove il bordo e' dritto o curva dolce, leggera dove ha forma (angoli, dentelli, strappi).
    Ridisegno con antialias esatto."""
    h, w = alpha.shape
    m = (alpha > 127).astype(np.uint8)
    r = max(2, int(round(dpi * 0.006)))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_CLOSE, ker), cv2.MORPH_OPEN, ker)
    soft = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.0)
    big = cv2.resize(soft, (w * up, h * up), interpolation=cv2.INTER_LINEAR)
    cs, _ = cv2.findContours((big >= 0.5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    del big
    if not cs: raise ValueError('nessun contorno')
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64) / up
    if len(c) < 200: raise ValueError('contorno corto')
    def resample(c):
        seg = np.hypot(*np.diff(np.vstack([c, c[:1]]), axis=0).T)
        cum = np.concatenate([[0], np.cumsum(seg)]); t = np.arange(0, cum[-1], 1.0)
        cc = np.vstack([c, c[:1]])
        return np.stack([np.interp(t, cum, cc[:, 0]), np.interp(t, cum, cc[:, 1])], 1)
    def normals(pts):
        tg = np.roll(pts, -4, 0) - np.roll(pts, 4, 0)
        nrm = np.stack([tg[:, 1], -tg[:, 0]], 1); nrm /= (np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9)
        q = np.round(pts + 5 * nrm).astype(int)
        if (m[np.clip(q[:, 1], 0, h - 1), np.clip(q[:, 0], 0, w - 1)] > 0).mean() > 0.5: nrm = -nrm
        return nrm
    def along(img, pts, nrm, ds):
        S = []
        for d in ds:
            qx = (pts[:, 0] + d * nrm[:, 0]).astype(np.float32).reshape(1, -1); qy = (pts[:, 1] + d * nrm[:, 1]).astype(np.float32).reshape(1, -1)
            S.append(cv2.remap(img, qx, qy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0])
        return np.stack(S, 0)
    def tang(A, k):                       # media lungo il contorno (chiuso), per ogni offset
        Ap = np.concatenate([A[:, -k:], A, A[:, :k]], 1); ker1 = np.ones(2 * k + 1) / (2 * k + 1)
        return np.stack([np.convolve(Ap[i], ker1, mode='valid') for i in range(A.shape[0])], 0)
    def tang3(A, k):
        return np.stack([tang(A[..., j], k) for j in range(A.shape[2])], 2)
    def gsm(x, sg):
        rr = int(3 * sg); k = np.exp(-0.5 * (np.arange(-rr, rr + 1) / sg) ** 2); k /= k.sum()
        return np.convolve(np.concatenate([x[-rr:], x, x[:rr]]), k, mode='valid')
    pts = _smooth_closed(resample(c), 2.5)
    nrm = normals(pts); n = len(pts); idx = np.arange(n)
    stages = [pts.copy()] if _SNAP_DBG else None
    labf = cv2.cvtColor(cv2.GaussianBlur(bgr, (0, 0), 0.8).astype(np.float32) / 255, cv2.COLOR_BGR2LAB); labf[..., 0] *= 2.55
    snap = {}
    # 1b) BORDO BIANCO: il bordo e' dove finisce il colore della carta (piatto, appena caldo), andando verso fuori.
    #     La striscia d'ombra sotto la carta e' piu' scura e piu' fredda, il coperchio piu' chiaro: tutti e due no.
    if bianco and lid is not None and WHITE_WALK:
        dist_in = cv2.distanceTransform(m, cv2.DIST_L2, 3)
        Lb = labf[..., 0]
        band = (dist_in > dpi * 0.017) & (dist_in < dpi * 0.05) & (Lb > lid[0] - 45)
        if band.sum() > 500:
            P = np.median(labf[band], axis=0)
            dL = max(7.0, 0.35 * (lid[0] - P[0])); dA = max(0.9, 0.5 * abs(P[1] - lid[1])); dB = max(1.4, 0.5 * abs(P[2] - lid[2]))
            ds = np.arange(-24.0, 6.01, 0.5)
            S = tang3(along(labf, pts, nrm, ds), 3)
            paper = (np.abs(S[..., 0] - P[0]) < dL) & (np.abs(S[..., 1] - P[1]) < dA) & (np.abs(S[..., 2] - P[2]) < dB)
            i0 = int(np.searchsorted(ds, -16.0))
            okp = paper[i0 - 4:i0 + 1].mean(0) > 0.6           # ben dentro e' carta: il punto si puo' misurare
            run = 3
            bad = ~paper
            badr = np.lib.stride_tricks.sliding_window_view(bad, run, axis=0).all(-1)     # 1.5 px di fila non carta
            badr[:i0] = False
            first = np.where(badr.any(0), np.argmax(badr, 0), len(ds) - 1)
            d_e = ds[np.clip(first, 0, len(ds) - 1)] - 0.25
            okp &= badr.any(0)
            if okp.mean() > 0.3:
                good = np.where(okp)[0]
                off = np.interp(idx, good, d_e[good], period=n)
                off = gsm(_circ_median(off, 15), 3.0)
                pts = _smooth_closed(resample(pts + off[:, None] * nrm), 1.5)
                nrm = normals(pts); n = len(pts); idx = np.arange(n)
                snap['bianco'] = (round(float(okp.mean()), 2), round(float(np.percentile(off, 5)), 1), round(float(np.percentile(off, 95)), 1))
    # 1) fine della grana
    if lid is not None and tthr is not None and not bianco:
        T = cv2.blur(_texture(bgr), (3, 3))
        ds = np.arange(-22.0, 6.01, 0.5)
        Tp = tang(along(T, pts, nrm, ds), 4)
        Lp = tang3(along(labf, pts, nrm, ds), 4)
        # Carta = ha la GRANA della carta li' dentro (13-22 px) oppure il suo COLORE pieno. La fascia attaccata al
        # bordo, liscia e colorata a meta' (coperchio in ombra che riflette la carta: CS_0388 sopra, CS_0361),
        # non ha ne' l'una ne' l'altro. Uno smusso liscio ma col colore pieno della carta resta.
        # (Il buio da solo non vale: l'ombra piena e' scura quanto una carta scura.)
        inner = (ds >= -22) & (ds <= -13)         # ben dentro: la fascia d'ombra accanto a una carta spessa arriva a 10 px
        C = np.maximum(Lp[..., 2] - lid[2], 0) / 4.0 + np.abs(Lp[..., 1] - lid[1]) / 4.0
        Tin = np.median(Tp[inner], axis=0); Cin = np.median(C[inner], axis=0)
        grainy = Tin > 1.3 * tthr
        evT = (Tp > np.clip(0.5 * Tin, tthr, 2.0 * tthr)[None, :]) & grainy[None, :]
        evC = C > np.clip(0.75 * Cin, 0.9, 3.2)[None, :]
        ev = evT | evC
        ref = Tin / tthr + Cin
        score = Tp / tthr + C
        run = 4                                                   # 2 px di carta di fila
        evr = np.lib.stride_tricks.sliding_window_view(ev, run, axis=0).all(-1)      # evr[i] = ev[i..i+run-1]
        last = evr.shape[0] - 1 - np.argmax(evr[::-1], axis=0)                       # inizio dell'ultima fila buona
        has = evr.any(0)
        d_e = ds[np.clip(last + run - 1, 0, len(ds) - 1)]
        ok = has & (grainy | (Cin > 1.5)) & (d_e < 5.5)
        snap['carta'] = (round(float(np.percentile(ref, 10)), 1), round(float(np.median(ref)), 1))
        if stages is not None: LAST_CUT['_peel'] = (ds, Tp, score, ref, has, d_e, pts.copy(), tthr, Lp, lid)
        if ok.mean() > 0.25:
            # solo verso DENTRO: si toglie la pelle liscia, non si aggiunge niente (un granello di polvere sul
            # coperchio accanto al bordo ha grana anche lui). La grana 'sborda' di mezzo pixel.
            off = np.minimum(np.where(ok, d_e - 0.5, 0.0), 0.0)
            # un granello attaccato al bordo (punta stretta dove si toglie meno) non deve fare gobba; una gobba
            # d'ombra (valle stretta dove si toglie di piu') invece va tolta tutta: apertura lungo il contorno
            off = _circ_median(off, 7); k = 22
            swv = np.lib.stride_tricks.sliding_window_view
            off = swv(np.concatenate([off[-k:], off, off[:k]]), 2 * k + 1).min(1)
            off = swv(np.concatenate([off[-k:], off, off[:k]]), 2 * k + 1).max(1)
            # e una tacca stretta (un pezzetto di smusso liscio e chiaro scambiato per ombra) non si scava: chiusura
            k = 15
            off = swv(np.concatenate([off[-k:], off, off[:k]]), 2 * k + 1).max(1)
            off = swv(np.concatenate([off[-k:], off, off[:k]]), 2 * k + 1).min(1)
            off = gsm(off, 2.0)
            pts = _smooth_closed(resample(pts + off[:, None] * nrm), 2.0)
            nrm = normals(pts); n = len(pts); idx = np.arange(n)
            snap['grana'] = (round(float(ok.mean()), 2), round(float(np.percentile(off, 5)), 1), round(float(np.percentile(off, 95)), 1))
    if stages is not None: stages.append(pts.copy())
    # 2) gradino vero entro 2 px: differenza di colore (il colore pesa piu' della luce: in ombra la luce non stacca)
    lab = labf.copy(); lab[..., 0] *= 0.3; lab[..., 1:] *= 2.0
    ds = np.arange(-3.0, 3.01, 0.5)
    S = along(lab, pts, nrm, ds)
    E = tang(np.linalg.norm(S[4:] - S[:-4], axis=2), 7)          # gradino su 2 px, centrato in ds[2:-2]
    dc = ds[2:-2]
    j = np.argmax(E, 0)
    emax = E[j, idx]
    jj = np.clip(j, 1, len(dc) - 2)
    e0, e1, e2 = E[jj - 1, idx], E[jj, idx], E[jj + 1, idx]
    den = e0 - 2 * e1 + e2
    sub = np.where(np.abs(den) > 1e-6, 0.5 * (e0 - e2) / den, 0.0)
    off = dc[jj] + np.clip(sub, -1, 1) * 0.5
    ok = (emax > 3.0) & (j > 0) & (j < len(dc) - 1)
    if ok.mean() > 0.3:
        good = np.where(ok)[0]
        off = np.interp(idx, good, off[good], period=n)
        off = gsm(_circ_median(off, 15), 4.0)
        pts = pts + (np.clip(off, -2, 2) - 1.0)[:, None] * nrm   # 1 px dentro: il pixel misto resta fuori
        snap['gradino'] = (round(float(ok.mean()), 2), round(float(np.median(np.abs(off))), 2))
    else:
        pts = pts - 1.0 * nrm
        snap['gradino'] = (round(float(ok.mean()), 2), None)
    LAST_CUT['snap'] = snap
    if stages is not None: stages.append(pts.copy()); LAST_CUT['_stages'] = stages; LAST_CUT['_snapimg'] = bgr
    # lati dritti (carta tagliata a lama): dove quasi tutto il lato sta su una retta, le gobbe verso FUORI sono
    # resti d'ombra e tornano sulla retta; le rientranze restano (sono consumo vero della carta)
    try:
        bx0, by0 = pts.min(0); bx1, by1 = pts.max(0); bw, bh = bx1 - bx0, by1 - by0
        fixed = []
        for name, pos, alo, lo, hi, sign, depth in (('T', 1, 0, bx0, bx1, -1, by0), ('B', 1, 0, bx0, bx1, 1, by1), ('L', 0, 1, by0, by1, -1, bx0), ('R', 0, 1, by0, by1, 1, bx1)):
            span = hi - lo
            cm = 0.06 if bianco else 0.14             # (bordo bianco: fino quasi agli angoli, che su queste carte sono piccoli)
            sel = (pts[:, alo] > lo + cm * span) & (pts[:, alo] < hi - cm * span) & (np.abs(pts[:, pos] - depth) < 0.05 * min(bw, bh))
            if sel.sum() < 200: continue
            a_, b_, rr = _fit_line(pts[sel, pos], pts[sel, alo])
            r_out = sign * (pts[sel, pos] - (a_ * pts[sel, alo] + b_))          # > 0 = fuori dalla retta
            if bianco:
                # BORDO BIANCO su un lato tagliato a lama: il lato e' la retta, in tutte e due le direzioni. Le onde di
                # qualche pixel (fuori: striscia d'ombra, macchie del coperchio; dentro: carta un po' piu' scura sul
                # taglio) sono errori di misura, non forma. Restano solo tacche e strappi grandi (oltre ~0,5 mm).
                for _ in range(3):
                    g_ = np.abs(r_out) <= 3.0
                    if g_.sum() < 100: break
                    a2, b2, _r = _fit_line(pts[sel, pos][g_], pts[sel, alo][g_])
                    a_, b_ = a2, b2; r_out = sign * (pts[sel, pos] - (a_ * pts[sel, alo] + b_))
                # (un bordo dentellato oscilla di +-8 px: entro 1,5 px ne sta un terzo, e resta com'e')
                if np.mean(np.abs(r_out) <= 1.5) >= 0.5 and np.mean(np.abs(r_out) <= 3.0) >= 0.68:
                    lim = max(6.0, dpi * 0.03)
                    b_ += sign * float(np.median(r_out[np.abs(r_out) <= 3.0]))
                    r_out = sign * (pts[sel, pos] - (a_ * pts[sel, alo] + b_))
                    near = (np.abs(r_out) < lim) | ((r_out > 0) & (r_out < max(6.0, dpi * 0.045)))
                    pts[sel, pos] = np.where(near, a_ * pts[sel, alo] + b_, pts[sel, pos])
                    fixed.append(name.lower())
                    continue
            if np.mean(np.abs(r_out) <= 1.5) < 0.7: continue                     # non e' un lato dritto
            # la retta della carta e' quella dei punti piu' interni tra i 'buoni' (l'ombra aggiunge soltanto)
            good = np.abs(r_out) <= 1.5
            b_ += sign * float(np.percentile(r_out[good], 35))
            r_out = sign * (pts[sel, pos] - (a_ * pts[sel, alo] + b_))
            # (bordo bianco: anche gobbe piu' grandi, fino a ~1 mm: sotto la carta resta una striscia d'ombra o una
            # macchia del coperchio dello stesso grigio della carta, CS_0406)
            clamp = np.where((r_out > 0.4) & (r_out < (max(6.0, dpi * 0.045) if bianco else 6.0)), 0.4, r_out)
            pts[sel, pos] = (a_ * pts[sel, alo] + b_) + sign * clamp
            fixed.append(name)
        snap['dritti'] = ''.join(fixed)
    except Exception as e:
        snap['dritti'] = 'errore: %s' % e
    # linguette e pelucchi piu' stretti di ~0.6 mm non sono forma: via (apertura sul tracciato ridisegnato a 2x)
    u2 = 2; ro = max(2, int(round(dpi * 0.012))) * u2
    cv2_can = np.zeros((h * u2, w * u2), np.uint8)
    cv2.fillPoly(cv2_can, [np.round(pts * u2 * 16).astype(np.int32)], 255, lineType=cv2.LINE_8, shift=4)
    cv2_can = cv2.morphologyEx(cv2_can, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ro + 1, 2 * ro + 1)))
    cs2, _ = cv2.findContours(cv2_can, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    del cv2_can
    if cs2:
        c2 = max(cs2, key=cv2.contourArea).reshape(-1, 2).astype(np.float64) / u2
        if len(c2) > 200: pts = c2
    pts = resample(pts)
    light = _smooth_closed(pts, max(2.0, dpi * 0.004))
    heavy = _smooth_closed(pts, dpi * 0.06)
    dev = np.linalg.norm(heavy - light, axis=1)
    wl = np.clip((dev - 1.2) / 1.3, 0, 1)
    sg = dpi * 0.015; rr = int(3 * sg); k = np.exp(-0.5 * (np.arange(-rr, rr + 1) / sg) ** 2); k /= k.sum()
    wmax = np.lib.stride_tricks.sliding_window_view(np.concatenate([wl[-rr:], wl, wl[:rr]]), 2 * rr + 1).max(1)
    wl = np.convolve(np.concatenate([wmax[-rr:], wmax, wmax[:rr]]), k, mode='valid')[:, None]
    pts = heavy * (1 - wl) + light * wl
    canvas = np.zeros((h * up, w * up), np.uint8)
    cv2.fillPoly(canvas, [np.round(pts * up * 16).astype(np.int32)], 255, lineType=cv2.LINE_8, shift=4)
    na = cv2.resize(canvas, (w, h), interpolation=cv2.INTER_AREA)
    del canvas
    e = max(2, int(round(dpi * 0.004)))
    core = cv2.erode((na == 255).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * e + 1, 2 * e + 1)))
    out = bgr.copy()
    if core.any():
        src = (core == 0).astype(np.uint8)
        _, lbl = cv2.distanceTransformWithLabels(src, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        coords = np.argwhere(src == 0)
        band = (na > 0) & (core == 0)
        out[band] = bgr[coords[lbl[band] - 1, 0], coords[lbl[band] - 1, 1]]
    return out, na


def cut_material(img, rect, dpi, force=False):
    """Coperchio bianco: taglio lungo il bordo vero della carta preso dalla materia. (out, alpha, angolo) oppure
    None se la sagoma non e' una carta piena e sicura (foto col bordo bianco, carta grigia come il coperchio...)."""
    (cx, cy), (rw, rh), _ = rect
    box = cv2.boxPoints(rect)
    pad = int(dpi * 0.15)
    Hi, Wi = img.shape[:2]
    x0 = max(0, int(box[:, 0].min()) - pad); y0 = max(0, int(box[:, 1].min()) - pad)
    x1 = min(Wi, int(box[:, 0].max()) + pad); y1 = min(Hi, int(box[:, 1].max()) + pad)
    sub = img[y0:y1, x0:x1]
    info = {}
    m = material_mask(sub, dpi, center=(cx - x0, cy - y0, min(rw, rh) * 0.25, min(rw, rh) * 0.25), info=info)
    def no(why):
        LAST_CUT['materia'] = why; return None
    if m is None: return no('nessun nucleo')
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea)
    bx, by, bw, bh = cv2.boundingRect(c)
    h, w = m.shape
    if bx <= 1 or by <= 1 or bx + bw >= w - 1 or by + bh >= h - 1: return no('tocca il bordo della zona')
    one = np.zeros_like(m); cv2.drawContours(one, [c], -1, 1, -1)
    hull = np.zeros_like(m); cv2.fillPoly(hull, [cv2.convexHull(c)], 1)
    # una crepa o uno strappo stretto nella carta (CS_0407, passe-partout spaccato) non e' una 'rientranza': per i
    # controlli conta la sagoma con le fessure strette chiuse; il taglio resta sulla sagoma vera
    rs = max(3, int(dpi * 0.02)); ks = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rs + 1, 2 * rs + 1))
    onep = cv2.copyMakeBorder(one, rs + 2, rs + 2, rs + 2, rs + 2, cv2.BORDER_CONSTANT, value=0)
    oneg = cv2.morphologyEx(onep, cv2.MORPH_CLOSE, ks)[rs + 2:-rs - 2, rs + 2:-rs - 2] | one
    solid = oneg.sum() / max(1.0, float(hull.sum()))
    gap = (hull > 0) & (oneg == 0)
    depth = float(cv2.distanceTransform(hull, cv2.DIST_L2, 3)[gap].max()) if gap.any() else 0.0
    area = float(one.sum()) / max(1.0, rw * rh)
    (mcx, mcy), (mw, mh), ma = cv2.minAreaRect(c)
    # stampa OVALE o TONDA (10/11/2026, CS_0389): piena ma non riempie il suo rettangolo (un ovale ne copre il 78%).
    # Qui un taglio 'dai 4 lati' non ha senso (affettava l'ovale come un rettangolo): vale solo la sagoma.
    rectness = float(one.sum()) / max(1.0, mw * mh)
    tonda = rectness < 0.90
    LAST_CUT.update(solid=round(float(solid), 4), depth=round(depth, 1), shadow=round(info.get('shadow', 0), 2), area=round(area, 3),
                    rett=round(rectness, 3), bianco=info.get('bianco', ''))
    # force: chiamata dall'arbitro (lo scontorno vinto e' piu' piccolo della carta vista nell'anteprima). Qui i
    # controlli 'di prudenza' non servono: decidono le misure, confrontate dopo con l'anteprima.
    if solid < (0.90 if force else 0.975): return no('sagoma non piena (%.3f)' % solid)
    if depth > dpi * (0.25 if force else 0.07): return no('rientranza profonda (%.0f px)' % depth)
    if not 0.55 < area < 1.15: return no('area diversa dalla stampa trovata (%.2f)' % area)
    a_, b_ = sorted((mw, mh)); c_, d_ = sorted((rw, rh))
    # (3.71) istantanea: la cornice e' stata misurata sui suoi quattro lati veri (piatta, gradino, bordo netto): se
    # l'anteprima l'ha vista un po' piu' larga (ombra, scritta a pennarello nella fascia) valgono i lati, entro il 20%
    ist = info.get('quad') is not None
    lo_ = 0.80 if ist else 0.88
    if not (lo_ < a_ / max(1.0, c_) < 1.12 and lo_ < b_ / max(1.0, d_) < 1.12):
        return no('misure diverse dalla stampa trovata (%.0fx%.0f contro %.0fx%.0f)' % (a_, b_, c_, d_))
    if not tonda and not (0.66 if ist else 0.80) < area: return no('area diversa dalla stampa trovata (%.2f)' % area)
    # Dove c'e' l'ombra portata (carta spessa o sollevata: almeno meta' del giro in ombra) o la stampa e' tonda, questo
    # e' lo scontorno. Sulla carta sottile resta quello di prima, ma questo viene tenuto come CONTROLLO: se quello di
    # prima taglia dentro la carta, vale questo (vedi straighten_and_cut).
    weak = (not tonda) and info.get('shadow', 0) < MATERIA_MIN_SHADOW and not force
    # raddrizza sui lati dritti della carta (se ci sono), altrimenti resta l'angolo trovato
    P = c.reshape(-1, 2).astype(np.float64)
    def fit_angle(a0):
        ca, sa = math.cos(math.radians(a0)), math.sin(math.radians(a0))
        u = (P[:, 0] - mcx) * ca + (P[:, 1] - mcy) * sa; v = -(P[:, 0] - mcx) * sa + (P[:, 1] - mcy) * ca
        hu, hv = (u.max() - u.min()) / 2, (v.max() - v.min()) / 2; uc, vc = (u.max() + u.min()) / 2, (v.max() + v.min()) / 2
        est = []
        for pos, along, half, ctr, sign in ((v, u, hu, uc, 1), (v, u, hu, uc, -1), (u, v, hv, vc, 1), (u, v, hv, vc, -1)):
            oc = vc if pos is v else uc; oh = hv if pos is v else hu
            sel = (np.abs(along - ctr) < half * 0.7) & (sign * (pos - oc) > oh * 0.5)
            if sel.sum() < 80: continue
            a, b, rr = _fit_line(pos[sel], along[sel])
            mad = float(np.median(np.abs(rr)))
            if mad <= max(1.2, dpi * 0.002):
                ang = math.degrees(math.atan(a)); est.append((ang if pos is v else -ang, 2 * half))
        return est
    base = ma
    while base > 45: base -= 90
    while base <= -45: base += 90
    est = fit_angle(base)
    res_a = 0.0
    if est:
        # stampa tagliata a mano: i lati non sono mai paralleli/a squadra al decimo di grado. La media (pesata sulla
        # lunghezza) la mette 'in bolla' senza appoggiarla a un lato solo.
        vals = np.array([e[0] for e in est]); wts = np.array([e[1] for e in est])
        res_a = float((vals * wts).sum() / wts.sum())
        if abs(res_a) > 3 or (vals.max() - vals.min()) > 2.5: res_a = 0.0; est = []
    if len(est) >= 2:
        ang = base + res_a
    else:
        # carta senza lati dritti (dentellata, strappata): resta l'angolo della stampa trovata, come prima
        bo = _order(box)
        ang = math.degrees(math.atan2(bo[1][1] - bo[0][1], bo[1][0] - bo[0][0]))
        if tonda and max(mw, mh) / max(1.0, min(mw, mh)) < 1.06: ang = 0.0     # un cerchio non ha un verso: non si ruota
    quad = info.get('quad')
    if quad is not None:
        # (3.70) istantanea: l'angolo e' quello dei quattro lati veri (media pesata sulla lunghezza)
        qa = []
        for i in range(4):
            dq = quad[(i + 1) % 4] - quad[i]
            qa.append(((math.degrees(math.atan2(dq[1], dq[0])) - base + 45) % 90 - 45, float(np.linalg.norm(dq))))
        ang = base + sum(r_ * w_ for r_, w_ in qa) / sum(w_ for _, w_ in qa)
    LAST_CUT.update(sides=len(est), res_angle=round(res_a, 3), est=[round(base + e[0], 2) for e in est])
    # un solo ricampionamento: scansione -> stampa dritta
    R = cv2.getRotationMatrix2D((mcx, mcy), ang, 1.0)
    Pr = P @ R[:, :2].T + R[:, 2]
    mg = int(dpi * 0.03)
    ox, oy = Pr[:, 0].min() - mg, Pr[:, 1].min() - mg
    Wo, Ho = int(math.ceil(Pr[:, 0].max() - ox)) + mg, int(math.ceil(Pr[:, 1].max() - oy)) + mg
    R[0, 2] -= ox; R[1, 2] -= oy
    out = cv2.warpAffine(sub, R, (Wo, Ho), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
    al = cv2.warpAffine(one * 255, R, (Wo, Ho), flags=cv2.INTER_LINEAR, borderValue=0)
    bianco = str(info.get('bianco', '')).startswith('si')
    if quad is not None:
        # sagoma liscia per costruzione: rettangolo dai quattro lati, angoli arrotondati come la cornice (1,4 mm)
        Qr = quad @ R[:, :2].T + R[:, 2]
        # (4.39) angoli come sono sulla stampa: misurati uno per uno sulla sagoma vera, mai inventati
        # (4.39) angoli VIVI, come la carta li mostra nella scansione: prima un'istantanea li aveva sempre tondi da
        # 1,4 mm, anche quando la stampa era una foto normale con il cielo chiaro presa per istantanea (CS_0482): si
        # tagliava via un pezzo di foto inventando una forma. Se l'angolo vero e' tondo, nei due spigoli resta il
        # coperchio com'e' nella scansione (meno di mezzo millimetro), mai un pezzo di foto tolto.
        rr = [0.0] * 4
        LAST_CUT['angoli_mm'] = rr
        al = _round_rect_alpha(Qr, (Ho, Wo), rr)
        weak = False
    else:
      try:
          # col bordo bianco la 'fine della grana' non vale: il bordo bianco e' liscio e poco colorato come l'ombra, e la
          # buccia scavava tacche dentro la carta (CS_0406). Restano il gradino vero e i lati dritti.
          out, al = _vector_snap(out, al, dpi, lid=info.get('lid'), tthr=info.get('tthr'), bianco=bianco)
      except Exception as e:
          LAST_CUT['snap'] = 'errore: %s' % e
          al = cv2.erode(al, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
          out, al = vectorize_edge(out, al, dpi)
    carta = (LAST_CUT.get('snap') or {}).get('carta') if isinstance(LAST_CUT.get('snap'), dict) else None
    if carta is not None and carta[0] < MATERIA_MIN_PAPER and not bianco and not force:
        # (col bordo bianco la carta E' simile al coperchio: li' conta il gradino misurato in _white_border)
        return no('carta troppo simile al coperchio al bordo (%.1f): scontorno di prima' % carta[0])
    ys, xs = np.where(al > 0)
    if not len(ys): return no('maschera vuota')
    ya, yb, xa, xb = max(ys.min() - 2, 0), ys.max() + 3, max(xs.min() - 2, 0), xs.max() + 3
    # verso come gli altri tagli: lato lungo/corto come il rettangolo trovato (niente quarti di giro a sorpresa)
    Rf = R.copy(); Rf[0, 2] -= xa; Rf[1, 2] -= ya
    Minv = np.linalg.inv(np.vstack([Rf, [0, 0, 1]])); Minv[0, 2] += x0; Minv[1, 2] += y0
    res = (out[ya:yb, xa:xb], al[ya:yb, xa:xb], ang)
    if weak:
        LAST_CUT['_materia_alt'] = dict(res=res, tr=(Minv, 0, 0))
        return no('poca ombra al bordo (%.2f): carta sottile, scontorno di prima' % info.get('shadow', 0))
    LAST_CUT['_tr'] = (Minv, 0, 0)
    if quad is not None: LAST_CUT['istantanea'] = True
    return res


# ------------------------------------------------------------------ scontorno sul coperchio bianco (10/11/2026)
# Il contorno vero della carta, punto per punto lungo la normale: il gradino netto piu' esterno tra carta e coperchio,
# senza l'ombra portata della carta spessa (sfumata fuori, fascia piena dal lato della lampada), con gli angoli veri
# (tondi, vivi, strappati) e il bordo liscio sotto il pixel. CS_0388 e le carte de visite.
from numpy.lib.stride_tricks import sliding_window_view

WC_DBG = False
WC_COLS = []
RAMP_T = 6.0
LAST_WC = {}

def _wc_dist(crop, sig=1.3):
    """distanza 'carta' in virgola mobile (niente scalini da 8 bit): conta soprattutto il TONO, poco il buio"""
    f = cv2.GaussianBlur(crop.astype(np.float32) / 255.0, (0, 0), sig)
    lab = cv2.cvtColor(f, cv2.COLOR_BGR2LAB)                      # L 0..100, a b reali
    H, W = lab.shape[:2]; o = max(6, min(H, W) // 40)
    fr = np.concatenate([lab[:o].reshape(-1, 3), lab[-o:].reshape(-1, 3), lab[:, :o].reshape(-1, 3), lab[:, -o:].reshape(-1, 3)])
    lid = np.median(fr, 0)
    dL = (lab[..., 0] - lid[0]) * 2.55; da = lab[..., 1] - lid[1]; db = lab[..., 2] - lid[2]
    dl = np.minimum(dL, 0) * 0.15 + np.maximum(dL, 0) * 0.5
    d = np.sqrt(dl ** 2 + (da * 2.5) ** 2 + (np.maximum(db, 0) * 3.5) ** 2 + (np.minimum(db, 0) * 2.0) ** 2)
    return d.astype(np.float32), np.ascontiguousarray(lab[..., 0])

def _circ_med(x, k):
    r = k // 2; xx = np.concatenate([x[-r:], x, x[:r]]).astype(np.float32)
    return np.median(sliding_window_view(xx, k), axis=1)[:len(x)]

def _circ_gauss(x, s):
    r = int(4 * s); k = np.exp(-0.5 * (np.arange(-r, r + 1) / s) ** 2); k /= k.sum()
    return np.convolve(np.concatenate([x[-r:], x, x[:r]]), k, 'valid')

def _circ_open(b, k):
    r = k // 2; x = np.concatenate([b[:, -r:], b, b[:, :r]], 1).astype(np.uint8)
    ker = np.ones((1, k), np.uint8); y = cv2.dilate(cv2.erode(x, ker), ker)
    return y[:, r:r + b.shape[1]].astype(bool)

def _resample(c, sigma):
    seg = np.hypot(*np.diff(np.vstack([c, c[:1]]), axis=0).T); cum = np.concatenate([[0], np.cumsum(seg)])
    t = np.arange(0, cum[-1], 1.0); cc = np.vstack([c, c[:1]])
    p = np.stack([np.interp(t, cum, cc[:, 0]), np.interp(t, cum, cc[:, 1])], 1)
    p = _smooth_closed(p, sigma)
    tg = np.roll(p, -3, 0) - np.roll(p, 3, 0); nr = np.stack([tg[:, 1], -tg[:, 0]], 1); nr /= np.linalg.norm(nr, axis=1, keepdims=True) + 1e-9
    if ((p - p.mean(0)) * nr).sum() < 0: nr = -nr
    return p, nr

def _snap_contour(crop, R, dpi, valid_side):
    """Contorno vero della carta sul coperchio bianco. R = rettangolo di partenza (cx, cy, hx, hy, ang) nel crop;
    valid_side: i lati di R che vengono da un bordo trovato (L, R, T, B) e valgono come ripiego.
    Per ogni punto del contorno guarda il profilo lungo la normale e prende il GRADINO NETTO PIU' ESTERNO con carta
    dentro (tono) e niente carta fuori: l'ombra della carta spessa (sfumata, anche colorata) non e' un gradino."""
    cx, cy, hx, hy, ang = R
    ca, sa = math.cos(ang), math.sin(ang)
    def to_local(p): q = p - np.array([cx, cy]); return np.stack([q[:, 0] * ca + q[:, 1] * sa, -q[:, 0] * sa + q[:, 1] * ca], 1)
    def to_img(q): return np.stack([q[:, 0] * ca - q[:, 1] * sa + cx, q[:, 0] * sa + q[:, 1] * ca + cy], 1)
    d, Lf = _wc_dist(crop)
    H, W = d.shape
    # partenza: R con angoli appena arrotondati
    r0 = dpi * 0.02; th = np.linspace(0, np.pi / 2, 12)
    loc = []
    for sx, sy, a0 in ((1, -1, -np.pi / 2), (1, 1, 0), (-1, 1, np.pi / 2), (-1, -1, np.pi)):
        loc.append(np.stack([sx * (hx - r0) + r0 * np.cos(a0 + th), sy * (hy - r0) + r0 * np.sin(a0 + th)], 1))
    c = to_img(np.vstack(loc))
    cz = dpi * 0.30
    wi, wo, gap = int(dpi * 0.013), int(dpi * 0.04), 2             # ~8 px dentro, ~24 px fuori
    info = {}; iters = 4
    for it in range(iters):
        last = it == iters - 1
        p, nr = _resample(c, 6.0 if it == 0 else (12.0 if last else 4.0))
        S = len(p)
        Rin = int(dpi * 0.22) if it == 0 else int(dpi * 0.06); Rout = int(dpi * 0.06)
        ts = np.arange(-Rin - wi - gap - 2, Rout + wo + gap + 3); T = len(ts)
        Xs = (p[:, 0][None, :] + ts[:, None] * nr[:, 0][None, :]).astype(np.float32)
        Ys = (p[:, 1][None, :] + ts[:, None] * nr[:, 1][None, :]).astype(np.float32)
        U = cv2.remap(d, Xs, Ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        UL = cv2.remap(Lf, Xs, Ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        big = np.float32(1e6)
        mi = np.full_like(U, big); mo = np.full_like(U, big); mx = np.full_like(U, -big)
        for k in range(gap, gap + wi + 1): mi[k:] = np.minimum(mi[k:], U[:-k])          # minimo negli 8 px dentro
        r_ = 12                                                   # polvere sul coperchio: mediana lungo il bordo
        Um = np.median(sliding_window_view(np.concatenate([U[:, -r_:], U, U[:, :r_]], 1), 2 * r_ + 1, axis=1), axis=-1).astype(np.float32)
        for k in range(gap, gap + 7): mo[:-k] = np.minimum(mo[:-k], Um[k:])              # minimo nei 6 px subito fuori
        for k in range(gap, gap + wo + 1): mx[:-k] = np.maximum(mx[:-k], Um[k:])         # massimo nei 24 px fuori
        drop = np.zeros_like(U); drop[2:-2] = U[:-4] - U[4:]
        # OMBRA: sul coperchio la luce risale andando verso fuori (rampa); la carta vicino al suo bordo e' piatta.
        ULs = cv2.GaussianBlur(np.concatenate([UL[:, -8:], UL, UL[:, :8]], 1), (9, 1), 2.0)[:, 8:-8]
        ramp = np.zeros_like(U); ramp[7:] = ULs[5:-2] - ULs[:-7]                         # L(t-2) - L(t-7)
        okt = (ts[:, None] >= -Rin) & (ts[:, None] <= Rout)
        strong = (drop >= 8.0) & (mi - mo >= 7.0)                 # bordo netto e forte: carta contro ombra/coperchio
        weak = (drop >= 3.5) & (mi - mx >= 5.0) & (ramp < RAMP_T)    # bordo debole: fuori niente carta per 1 mm, e non una rampa
        Sg = _circ_open((strong | weak) & okt, int(dpi * 0.02) | 1)
        mo = np.where(strong, mo, np.maximum(mx, mo))
        if WC_DBG and it == 1:
            np.set_printoptions(linewidth=250, precision=1, suppress=True)
            for s_ in WC_COLS:
                j = int(np.argmin(np.hypot(p[:, 0] - s_[0], p[:, 1] - s_[1]))); z = int(np.where(ts == 0)[0][0])
                sl = slice(z - 30, z + 24, 2)
                print('   COL', p[j].round(), 't', ts[sl][0], '..'); print('    U ', U[sl, j]); print('    L ', UL[sl, j]); print('    dr', drop[sl, j]); print('    mi', np.minimum(mi[sl, j], 99)); print('    mx', np.maximum(mx[sl, j], -9)); print('    ra', ramp[sl, j]); print('    st', strong[sl, j].astype(int), 'wk', weak[sl, j].astype(int), 'Sg', Sg[sl, j].astype(int))
        has = Sg.any(0)
        tc = np.where(has, ts[T - 1 - np.argmax(Sg[::-1], axis=0)], 0).astype(np.float32)   # il piu' esterno
        cols = np.arange(S); ic = np.clip((tc - ts[0]).astype(int), 2, T - 3)
        lev = mo[ic, cols] + 0.65 * (mi[ic, cols] - mo[ic, cols])     # verso la carta: un bordo sfocato (carta sollevata) non lascia alone
        wk_ = has & ~strong[ic, cols]                               # gradino debole (solo tono)
        if has.any():
            lev = _circ_med(np.interp(cols, cols[has], lev[has], period=S).astype(np.float32), int(dpi * 0.1) | 1)
        tsub = tc.copy()
        for off in (-2, -1, 0, 1):
            a = U[ic + off, cols] - lev; b = U[ic + off + 1, cols] - lev
            ok = has & (a > 0) & (b <= 0)
            tsub[ok] = tc[ok] + off + a[ok] / np.maximum(a[ok] - b[ok], 1e-3)
        # ripiego: il lato dritto di R, solo dove quel lato e' valido
        q = to_local(p); ax, ay = np.abs(q[:, 0]) - hx, np.abs(q[:, 1]) - hy
        sdr = np.where((ax <= 0) & (ay <= 0), np.maximum(ax, ay), np.hypot(np.maximum(ax, 0), np.maximum(ay, 0)))
        tB = (-sdr).astype(np.float32)
        corner = (np.abs(ax) < cz) & (np.abs(ay) < cz)
        horiz = ay > ax                                            # piu' vicino a un lato alto/basso
        sname = np.where(horiz, np.where(q[:, 1] < 0, 'T', 'B'), np.where(q[:, 0] < 0, 'L', 'R'))
        vB = np.isin(sname, list(valid_side)) & ~corner
        iF = np.clip((tsub + 3 - ts[0]).astype(int), 0, T - 1); iB = np.clip((tB - 2 - ts[0]).astype(int), 0, T - 1)
        Lfoot = UL[iF, cols]; LB = UL[iB, cols]
        Llid = _circ_med(np.median(UL[-6:], axis=0), int(dpi * 0.2) | 1)
        shadow = ((LB - Lfoot) >= 3.0) | ((Llid - Lfoot) >= 6.0)   # tra gradino e lato: sale verso fuori o e' piu' scuro del coperchio
        # OMBRA PORTATA (carta spessa o sollevata). Dal lato della lampada, tra la foto e il coperchio resta una fascia
        # d'ombra piena, piatta e calda (prende il colore della carta), che al tono sembra carta: larga come lo spessore.
        # Si riconosce cosi': dentro il gradino c'e' un secondo bordo netto a distanza costante lungo il lato; su quel
        # lato la fascia e' PIU' LARGA che sugli altri (un bordino/smusso vero c'e' tutto intorno, l'ombra da una parte
        # sola); fuori c'e' la sfumatura dell'ombra e la luce non fa salti attraversando il gradino.
        dLs = np.zeros_like(U); dLs[2:-2] = np.abs(ULs[4:] - ULs[:-4])
        offs = np.full(S, np.nan, np.float32); found_ = np.zeros(S, bool)
        for o_ in range(6, int(dpi * 0.05) + 1):                   # il PRIMO salto netto di luce dentro il gradino
            ii = np.clip((tsub - o_ - ts[0]).round().astype(int), 3, T - 4)
            v_ = dLs[ii, cols]
            pk = (v_ >= 6.0) & (v_ >= dLs[ii - 1, cols]) & (v_ >= dLs[ii + 1, cols]) & ~found_ & has
            offs[pk] = o_; found_ |= pk
        i3o = np.clip((tsub + 3 - ts[0]).round().astype(int), 0, T - 1); i3i = np.clip((tsub - 3 - ts[0]).round().astype(int), 0, T - 1)
        cont = np.abs(ULs[i3o, cols] - ULs[i3i, cols])
        band = {}
        for nm in 'TBLR':
            sel = (sname == nm) & ~corner & has
            if sel.sum() < 100: continue
            o_ = offs[sel]; ok_ = ~np.isnan(o_)
            if ok_.mean() < 0.35: continue
            md_ = float(np.median(o_[ok_]))
            if float(np.median(np.abs(o_[ok_] - md_))) <= 2.5: band[nm] = md_
        nl = np.stack([nr[:, 0] * ca + nr[:, 1] * sa, -nr[:, 0] * sa + nr[:, 1] * ca], 1)     # normali in coordinate locali
        umb = {}
        for nm in band:
            w_ = band[nm] - float(np.median([band.get(k, 0.0) for k in 'TBLR' if k != nm]))
            sel = (sname == nm) & ~corner & has
            if WC_DBG: print('     fascia', nm, 'w %.1f' % w_, 'Llid-Lfoot %.1f' % float(np.median(Llid[sel] - Lfoot[sel])), 'cont %.1f' % float(np.median(cont[sel])), 'n', int(sel.sum()), 'offs ok %.2f' % float(np.mean(~np.isnan(offs[sel]))))
            if 3.0 <= w_ <= dpi * 0.03 and float(np.median(Llid[sel] - Lfoot[sel])) >= 6.0 and float(np.median(cont[sel])) <= 4.5:
                umb[nm] = w_
                u_ = {'T': (0.0, -1.0), 'B': (0.0, 1.0), 'L': (-1.0, 0.0), 'R': (1.0, 0.0)}[nm]
                sh = w_ * np.maximum(nl[:, 0] * u_[0] + nl[:, 1] * u_[1], 0.0)          # l'ombra e' la carta spostata verso la lampada
                loc_ = sel & ~np.isnan(offs) & (np.abs(offs - band[nm]) <= 3)
                sh = np.where(loc_, w_ + (offs - band[nm]), sh)
                tsub = np.where(has, tsub - sh, tsub).astype(np.float32)
        tgt = np.zeros(S, np.float32); mode = np.zeros(S, np.int8)
        # tra il gradino e il rettangolo c'e' CARTA chiara (muro/cielo/bordo bianco, calda e luminosa quanto il coperchio)?
        # allora quel gradino e' dentro la foto, non e' il bordo
        far = has & (tsub < tB - 8)
        bright = np.zeros(S, bool)
        if far.any():
            tgrid = ts[:, None].astype(np.float32)
            between = (tgrid >= tsub[None, :] + 3) & (tgrid <= np.minimum(tB, Rout)[None, :] - 1)
            nonp = (U < 5.0) | ((U < 18.0) & (UL < Llid[None, :] - 4.0))    # coperchio, oppure ombra (scura e quasi neutra)
            nb = between.sum(0)
            fr_ = _circ_med(((nonp & between).sum(0) / np.maximum(nb, 1)).astype(np.float32), 41)       # deciso a tratti, non colonna per colonna
            bright = far & (nb >= 4) & (fr_ <= 0.4)
        # un gradino che sta piu' di 0,25 mm FUORI da un lato trovato dai bordi e' il margine dell'ombra, non la carta
        vC = np.isin(sname, list(valid_side)) & np.isin(np.where(horiz, np.where(q[:, 0] < 0, 'L', 'R'), np.where(q[:, 1] < 0, 'T', 'B')), list(valid_side))
        i12 = np.clip((tB - 12 - ts[0]).round().astype(int), 0, T - 1); i4 = np.clip((tsub - 4 - ts[0]).round().astype(int), 0, T - 1)
        Lin_ = _circ_med(UL[i12, cols], 31); din_ = _circ_med(U[i12, cols], 31)                # la carta 0,5 mm dentro il lato
        differs = (np.abs(UL[i4, cols] - Lin_) > 6.0) | (mi[ic, cols] < 0.7 * din_)            # ...e quel che c'e' sotto il gradino e' diverso
        r10 = np.zeros_like(U); r10[12:] = ULs[10:-2] - ULs[:-12]                               # sfumatura lunga: L sale verso fuori
        outside = has & wk_ & (tsub - tB > 6.0) & (vB | (corner & vC)) & (mi[ic, cols] < 18.0) & (differs | (r10[ic, cols] >= 6.0))
        use = has & ~bright & ~outside & (corner | ~vB | ~far | shadow)
        tgt[use] = tsub[use]; mode[use] = 1
        # rette dei 4 lati (coordinate locali): dal rettangolo dove quel lato e' valido; meglio ancora, passate per i
        # punti dove il bordo SI vede. Servono dove non c'e' un gradino buono (cielo/muro bianco) e per gli angoli vivi.
        lines = {}                                                  # nome -> (a, b): T/B y = a x + b ; L/R x = a y + b
        for nm in valid_side: lines[nm] = (0.0, {'T': -hy, 'B': hy, 'L': -hx, 'R': hx}[nm])
        pe = to_local(p + tsub[:, None] * nr)
        for nm in 'TBLR':
            ev_ = (sname == nm) & ~corner & use
            if ev_.sum() < 60: continue
            if nm in 'TB': a_, b_, r_s = _fit_line(pe[ev_, 1], pe[ev_, 0])
            else: a_, b_, r_s = _fit_line(pe[ev_, 0], pe[ev_, 1])
            if len(r_s) >= 0.5 * ev_.sum() and float(np.median(np.abs(r_s))) < 2.5 and abs(a_) <= 0.02:
                lines[nm] = (float(a_), float(b_))
                if len(r_s) >= 0.6 * ev_.sum():
                    # lato dritto ben visibile: un gradino DEBOLE che sporge oltre 0,25 mm e' un pezzo d'ombra, non carta
                    dk = (a_ * pe[:, 0] + b_ - pe[:, 1]) * (1.0 if nm == 'T' else -1.0) if nm in 'TB' else (a_ * pe[:, 1] + b_ - pe[:, 0]) * (1.0 if nm == 'L' else -1.0)
                    iin = np.clip(ic - np.round(dk).astype(int) - 12, 0, T - 1)            # 0,5 mm dentro la retta
                    dref = float(np.median(U[iin, cols][ev_]))
                    bad_ = (sname == nm) & use & wk_ & (dk > 6.0) & (mi[ic, cols] < 0.7 * dref)             # e ha meno 'tono carta' della carta li' accanto
                    use = use & ~bad_; mode[bad_] = 0; tgt[bad_] = 0
        def dist_side(nm, pts):                                     # > 0 fuori dal lato
            a_, b_ = lines[nm]
            if nm == 'T': return (a_ * pts[:, 0] + b_) - pts[:, 1]
            if nm == 'B': return pts[:, 1] - (a_ * pts[:, 0] + b_)
            if nm == 'L': return (a_ * pts[:, 1] + b_) - pts[:, 0]
            return pts[:, 0] - (a_ * pts[:, 1] + b_)
        oth = np.where(horiz, np.where(q[:, 0] < 0, 'L', 'R'), np.where(q[:, 1] < 0, 'T', 'B'))   # l'altro lato dell'angolo
        known = np.isin(sname, list(lines)) & (~corner | np.isin(oth, list(lines)))
        dmax = np.full(S, -1e6, np.float32)
        for nm in lines: dmax = np.maximum(dmax, dist_side(nm, q).astype(np.float32))
        rest = ~use & known
        # verso FUORI si va solo se in mezzo c'e' carta chiara (muro/cielo bianco); se c'e' coperchio (angolo strappato,
        # carta che manca) si resta dove si e' e si prosegue dai vicini
        tstar = np.clip(-dmax, -Rin, Rout)
        tg_ = ts[:, None].astype(np.float32)
        btw = (tg_ >= 1) & (tg_ <= tstar[None, :] - 1)
        nb_ = btw.sum(0)
        nonz = (((U < 5.0) | ((U < 18.0) & (UL < Llid[None, :] - 4.0))) & btw).sum(0)
        okout = (tstar <= 3) | (_circ_med((nonz / np.maximum(nb_, 1)).astype(np.float32), 41) <= 0.4)
        rest = rest & okout
        tgt[rest] = tstar[rest]; mode[rest] = np.where(has[rest], 3, 4)
        ev = mode == 1
        if ev.any() and not ev.all():
            G = int(dpi * 0.12)
            e3 = np.concatenate([cols[ev] - S, cols[ev], cols[ev] + S]); v3 = np.tile(tgt[ev], 3)
            pos = np.searchsorted(e3, cols); gl = e3[np.clip(pos, 0, len(e3) - 1)] - e3[np.clip(pos - 1, 0, len(e3) - 1)]
            fill = ~ev & (((gl <= G) & (mode != 3)) | (mode == 0))
            tgt[fill] = np.interp(cols, e3, v3)[fill]; mode[fill] = 5
        # polvere o peli sul bordo: una gobba isolata su un tratto dritto si toglie (i dentelli veri restano)
        med = _circ_med(tgt, int(dpi * 0.1) | 1)
        dv = np.abs(tgt - med)
        calm = _circ_med((dv < 1.5).astype(np.float32), int(dpi * 0.2) | 1) > 0.5       # intorno il bordo e' regolare
        bump = (dv > 2.5) & calm
        tgt = np.where(bump, med, tgt)
        tgt = _circ_med(tgt, 9)
        mv = float(np.percentile(np.abs(tgt), 99))
        info = dict(p=p, nr=nr, tgt=tgt, mode=mode, umb=dict(umb))
        if WC_DBG and it == 2:
            for s_ in WC_COLS:
                j = int(np.argmin(np.hypot(p[:, 0] - s_[0], p[:, 1] - s_[1])))
                for jj in range(j - 60, j + 61, 15):
                    jj %= S; print('   PT', p[jj].round(), 'sname', sname[jj], 'corner', bool(corner[jj]), 'has', bool(has[jj]), 'tsub %.1f tB %.1f' % (tsub[jj], tB[jj]), 'far', bool(far[jj]), 'bright', bool(bright[jj]), 'shadow', bool(shadow[jj]), 'vB', bool(vB[jj]), 'mode', mode[jj], 'tgt %.1f' % tgt[jj])
        if WC_DBG and it >= 2 and False:
            bad = np.where(np.abs(tgt) > 4)[0]
            if len(bad):
                brk = np.where(np.diff(bad) > 5)[0]; st = np.r_[bad[0], bad[brk + 1]]; en = np.r_[bad[brk], bad[-1]]
                for a_, b_ in list(zip(st, en))[:8]: print('     mossa: s', a_, b_, 'p', p[a_].round(), 'tgt %.1f tsub %.1f tB %.1f modo %d has %d' % (tgt[(a_ + b_) // 2], tsub[(a_ + b_) // 2], tB[(a_ + b_) // 2], mode[(a_ + b_) // 2], has[(a_ + b_) // 2]))
        if WC_DBG: print('  it', it, 'S', S, 'fasce', {k: round(v, 1) for k, v in band.items()}, 'ombra', {k: round(v, 1) for k, v in umb.items()}, 'mov %.1f' % mv, 'gradino %.0f%% lato(piatto) %.0f%% lato(niente) %.0f%% riempiti %.0f%% fermi %.0f%%' % tuple(100 * np.mean(mode == k) for k in (1, 3, 4, 5, 0)))
        if last: break
        c = p + _circ_gauss(tgt, 2.0)[:, None] * nr
        mk = np.zeros((H, W), np.uint8); cv2.fillPoly(mk, [np.round(c).astype(np.int32)], 1)
        mk = cv2.morphologyEx(mk, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        cs, _ = cv2.findContours(mk, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not cs: return None, info
        c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
        if it >= 1 and mv < 0.8: iters = it + 2                    # fermo: ancora solo il giro finale
    p, nr, tf = info['p'], info['nr'], info['tgt']
    light = _circ_gauss(tf, 3.0); heavy = _circ_gauss(tf, 25.0)
    dev = _circ_gauss(np.abs(light - heavy), 6.0); wgt = np.clip((dev - 0.5) / 0.7, 0, 1)
    tfin = heavy * (1 - wgt) + light * wgt - 0.75                  # 0,75 px dentro: mai coperchio
    cf = _smooth_closed(p + tfin[:, None] * nr, 2.0)
    up = 4; cv_ = np.zeros((H * up, W * up), np.uint8)
    cv2.fillPoly(cv_, [np.round(cf * up * 16).astype(np.int32)], 255, lineType=cv2.LINE_8, shift=4)
    cv_ = cv2.morphologyEx(cv_, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * up + 1, 2 * up + 1)))
    cs, _ = cv2.findContours(cv_, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE); del cv_
    if not cs: return None, info
    cc = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    seg = np.hypot(*np.diff(np.vstack([cc, cc[:1]]), axis=0).T); cum = np.concatenate([[0], np.cumsum(seg)])
    tt = np.arange(0, cum[-1], float(up)); c2 = np.vstack([cc, cc[:1]])
    cf = _smooth_closed(np.stack([np.interp(tt, cum, c2[:, 0]), np.interp(tt, cum, c2[:, 1])], 1), 2.0) / up
    info['evidence'] = float(np.mean(info['mode'] == 1)); info['stay'] = float(np.mean(info['mode'] == 0))
    return cf, info

def _side_angle(cf, R, dpi):
    """inclinazione residua dai 4 lati del contorno (rette robuste), in radianti; None se non si capisce"""
    cx, cy, hx, hy, ang = R; ca, sa = math.cos(ang), math.sin(ang)
    q = cf - np.array([cx, cy]); q = np.stack([q[:, 0] * ca + q[:, 1] * sa, -q[:, 0] * sa + q[:, 1] * ca], 1)
    cz = dpi * 0.35; est = []
    for name in 'TBLR':
        if name in 'TB':
            sel = (np.abs(q[:, 0]) < hx - cz) & ((q[:, 1] < 0) if name == 'T' else (q[:, 1] > 0)) & (np.abs(np.abs(q[:, 1]) - hy) < dpi * 0.15)
            if sel.sum() < 200: continue
            a, b, r = _fit_line(q[sel, 1], q[sel, 0]); sl = a
        else:
            sel = (np.abs(q[:, 1]) < hy - cz) & ((q[:, 0] < 0) if name == 'L' else (q[:, 0] > 0)) & (np.abs(np.abs(q[:, 0]) - hx) < dpi * 0.15)
            if sel.sum() < 200: continue
            a, b, r = _fit_line(q[sel, 0], q[sel, 1]); sl = -a
        if len(r) < 0.6 * sel.sum() or float(np.median(np.abs(r))) > dpi * 0.004: continue
        est.append((float(sl), int(sel.sum())))
    if len(est) < 2: return None
    v = np.array([e[0] for e in est]); w = np.array([e[1] for e in est], float)
    o = np.argsort(v); cw = np.cumsum(w[o]); return float(v[o][np.searchsorted(cw, cw[-1] / 2)])

def cut_white(img, rect, bg_lab, dpi):
    """Scontorno sul coperchio bianco: -> (immagine raddrizzata, alpha, angolo) oppure None se non e' affidabile."""
    LAST_WC.clear()
    box = _order(cv2.boxPoints(rect))
    wA = np.linalg.norm(box[1] - box[0]); hA = np.linalg.norm(box[3] - box[0])
    m = int(dpi * 0.17)
    W, H = int(round(wA)) + 2 * m, int(round(hA)) + 2 * m
    dst = np.array([[m, m], [m + wA, m], [m + wA, m + hA], [m, m + hA]], np.float32)
    M1 = cv2.getPerspectiveTransform(box, dst)
    crop = cv2.warpPerspective(img, M1, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    d, Lc = _wc_dist(crop)
    # sagoma dal tono (larga): serve a controllare il rettangolo dei bordi
    A = (d > 16).astype(np.uint8)
    n, lb, st, _ = cv2.connectedComponentsWithStats(A, 8)
    if n < 2: return None
    A = (lb == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
    A = cv2.morphologyEx(A, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    cs, _ = cv2.findContours(A, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None
    ca_ = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    ax0, ay0 = np.percentile(ca_[:, 0], 0.5), np.percentile(ca_[:, 1], 0.5); ax1, ay1 = np.percentile(ca_[:, 0], 99.5), np.percentile(ca_[:, 1], 99.5)
    # rettangolo dei bordi (rette dai 4 lati), se sta in piedi
    valid = set(); ang = 0.0; white_border = False
    bx0, by0, bx1, by1 = ax0, ay0, ax1, ay1
    try:
        D = to_gray(crop)
        _, edge, _ = _tight_corners(D, dpi, m)
        e = edge.astype(np.float64)
        angB = math.atan2(e[1][1] - e[0][1], e[1][0] - e[0][0])
        c0 = e.mean(0); wB = (np.linalg.norm(e[1] - e[0]) + np.linalg.norm(e[2] - e[3])) / 2; hB = (np.linalg.norm(e[3] - e[0]) + np.linalg.norm(e[2] - e[1])) / 2
        if abs(angB) < 0.05:
            tol = dpi * 0.06
            cand = {'L': (c0[0] - wB / 2, ax0), 'R': (c0[0] + wB / 2, ax1), 'T': (c0[1] - hB / 2, ay0), 'B': (c0[1] + hB / 2, ay1)}
            if WC_DBG: print('  B', {k: (round(float(v[0])), round(float(v[1]))) for k, v in cand.items()}, 'angB %.4f' % angB)
            Llid = float(np.median(np.concatenate([Lc[:8].ravel(), Lc[-8:].ravel(), Lc[:, :8].ravel(), Lc[:, -8:].ravel()])))
            for k, (bv, av) in cand.items():
                if abs(bv - av) <= tol: valid.add(k); continue
                outside = (bv < av) if k in 'LT' else (bv > av)
                if not outside: continue
                # il lato dei bordi sta piu' fuori della sagoma dal tono: vale se in mezzo c'e' carta (non coperchio chiaro)
                lo, hi = int(min(bv, av)) + 3, int(max(bv, av)) - 3
                if hi - lo < 4: continue
                if k in 'LR': sd, sL = d[int(ay0) + 60:int(ay1) - 60, lo:hi], Lc[int(ay0) + 60:int(ay1) - 60, lo:hi]
                else: sd, sL = d[lo:hi, int(ax0) + 60:int(ax1) - 60], Lc[lo:hi, int(ax0) + 60:int(ax1) - 60]
                if sd.size and float(np.mean((sd < 6) & (sL > Llid - 4))) < 0.5: valid.add(k)
                else: white_border = True       # bordo bianco della foto sul coperchio bianco: qui il tono non vede niente
            if len(valid) >= 2: ang = angB
            if 'L' in valid: bx0 = cand['L'][0]
            if 'R' in valid: bx1 = cand['R'][0]
            if 'T' in valid: by0 = cand['T'][0]
            if 'B' in valid: by1 = cand['B'][0]
    except Exception:
        pass
    if white_border: return None                # resta il taglio dai 4 bordi (che il bordino bianco lo tiene)
    R = ((bx0 + bx1) / 2, (by0 + by1) / 2, (bx1 - bx0) / 2, (by1 - by0) / 2, ang)
    if WC_DBG: print('  R', [round(float(v), 3) for v in R], 'lati validi', ''.join(sorted(valid)), 'A', [round(float(v)) for v in (ax0, ay0, ax1, ay1)])
    cf, info = _snap_contour(crop, R, dpi, valid)
    if cf is None: return None
    area = cv2.contourArea(cf.astype(np.float32)); areaR = 4 * R[2] * R[3]
    LAST_WC.update(evidence=info['evidence'], stay=info['stay'], area=area / max(1.0, areaR), valid=''.join(sorted(valid)))
    if not 0.80 < area / max(1.0, areaR) < 1.08: return None
    if info['evidence'] < 0.35 and len(valid) < 3: return None      # ne' tono ne' bordi: non affidabile
    # raddrizzamento dai lati del contorno, poi UN solo ricampionamento dalla scansione
    th = _side_angle(cf, R, dpi)
    tot = ang + (th if th is not None and abs(th) < 0.03 else 0.0)
    cen = np.array([R[0], R[1]])
    c_, s_ = math.cos(-tot), math.sin(-tot)
    Rm = np.array([[c_, -s_, cen[0] - c_ * cen[0] + s_ * cen[1]], [s_, c_, cen[1] - s_ * cen[0] - c_ * cen[1]], [0, 0, 1]], np.float64)
    cr = (np.hstack([cf, np.ones((len(cf), 1))]) @ Rm.T)[:, :2]
    pd = 2.0
    mn = cr.min(0); mx = cr.max(0)
    Tm = np.array([[1, 0, pd - mn[0]], [0, 1, pd - mn[1]], [0, 0, 1]], np.float64)
    Wo, Ho = int(math.ceil(mx[0] - mn[0] + 2 * pd)), int(math.ceil(mx[1] - mn[1] + 2 * pd))
    M2 = Tm @ Rm @ M1.astype(np.float64)
    out = cv2.warpPerspective(img, M2, (Wo, Ho), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
    cfin = cr + np.array([pd - mn[0], pd - mn[1]])
    up = 4; canvas = np.zeros((Ho * up, Wo * up), np.uint8)
    cv2.fillPoly(canvas, [np.round(cfin * up * 16).astype(np.int32)], 255, lineType=cv2.LINE_8, shift=4)
    alpha = cv2.resize(canvas, (Wo, Ho), interpolation=cv2.INTER_AREA)
    Mi = np.linalg.inv(M2)
    p0 = Mi @ np.array([0, 0, 1.0]); p1 = Mi @ np.array([100.0, 0, 1.0]); p0 /= p0[2]; p1 /= p1[2]
    angle = math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0]))
    LAST_WC.update(contour=cfin, M=M2, theta=th)
    return out, alpha, angle


def _raw_lid(img):
    """mappa 'e' coperchio' della scansione: grigio neutro (anche nella sua ombra blu), colore misurato sul bordo"""
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 1.2), cv2.COLOR_BGR2LAB).astype(np.float32)
    f = max(4, min(img.shape[:2]) // 60)
    fr = np.concatenate([lab[:f].reshape(-1, 3), lab[-f:].reshape(-1, 3), lab[:, :f].reshape(-1, 3), lab[:, -f:].reshape(-1, 3)])
    lc = np.median(fr, 0)
    d = lab - lc
    return ((np.abs(d[..., 1]) < 2.5) & (d[..., 2] < 2.0) & (lab[..., 0] > 0.72 * lc[0]) & (lab[..., 0] < lc[0] + 25)).astype(np.float32)


def _contour_score(lidmap, alpha, Minv, ox, oy, off=2.5):
    """errore del contorno: coperchio rimasto DENTRO + carta lasciata FUORI, guardando appena dentro/fuori dal bordo
    (nelle coordinate della scansione). Piu' basso = migliore."""
    cs, _ = cv2.findContours((alpha > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return 9.0
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float32)
    if len(c) < 50: return 9.0
    k = 6
    t = np.roll(c, -k, 0) - np.roll(c, k, 0)
    nrm = np.stack([t[:, 1], -t[:, 0]], 1); nrm /= (np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-6)
    # verso: la normale deve puntare fuori dalla maschera
    test = (c + 4 * nrm).astype(int)
    h, w = alpha.shape
    inside = alpha[np.clip(test[:, 1], 0, h - 1), np.clip(test[:, 0], 0, w - 1)] > 127
    if inside.mean() > 0.5: nrm = -nrm
    def samp(d):
        q = (c + d * nrm)[::2] + np.float32([ox, oy])
        p = cv2.perspectiveTransform(q.reshape(-1, 1, 2).astype(np.float64), Minv.astype(np.float64)).reshape(-1, 2).astype(np.float32)
        return cv2.remap(lidmap, p[:, 0].reshape(1, -1), p[:, 1].reshape(1, -1), cv2.INTER_LINEAR, borderValue=1.0)[0]
    # dentro (2-6 px): non deve esserci coperchio; fuori (8-16 px, oltre l'ombra): non deve esserci carta
    lid_in = float(np.mean([samp(-d).mean() for d in (2, 4, 6)]))
    paper_out = float(np.mean([1 - samp(d).mean() for d in (8, 12, 16)]))
    if _DBG: print("   score parts", round(lid_in, 3), round(paper_out, 3), "flip", bool(inside.mean() > 0.5))
    return lid_in + paper_out


def _edge_path(G, p0, lo_ok, hi_ok, lam, step=2, E=None):
    """Viterbi: per ogni riga del lato la posizione del bordo (gradiente forte, vicino alla retta p0, continuo).
    G: (righe, posizioni) gradiente normalizzato; lo_ok/hi_ok: posizioni ammesse per riga; lam: (righe,) costo per
    pixel di distanza dalla retta."""
    L, P = G.shape
    pos = np.arange(P, dtype=np.float32)
    big = np.float32(1e9)
    acc = np.empty((L, P), np.float32); back = np.zeros((L, P), np.int16)
    def cost(i):
        c = -np.minimum(G[i], 1.5) + lam[i] * np.abs(pos - p0)
        if E is not None: c = c + E[i]
        c[(pos < lo_ok[i]) | (pos > hi_ok[i])] = big
        return c
    acc[0] = cost(0)
    for i in range(1, L):
        prev = acc[i - 1]; best = prev.copy(); arg = np.arange(P, dtype=np.int16)
        for d in range(1, step + 1):
            pen = np.float32(0.05 * d)
            sh = np.full(P, big); sh[d:] = prev[:-d] + pen
            m = sh < best; best[m] = sh[m]; arg[m] = (np.arange(P) - d)[m]
            sh = np.full(P, big); sh[:-d] = prev[d:] + pen
            m = sh < best; best[m] = sh[m]; arg[m] = (np.arange(P) + d)[m]
        acc[i] = best + cost(i); back[i] = arg
    path = np.zeros(L, np.int32); path[-1] = int(np.argmin(acc[-1]))
    for i in range(L - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    return path


def _shape_in_rect(img, srcE, bg_lab, dpi):
    """La FORMA vera della stampa sul coperchio bianco, riga per riga: percorso continuo (Viterbi) sul salto
    coperchio->carta vicino al lato trovato; poi la fine della sfumatura (ombra morbida: la carta comincia dove finisce,
    non al centro). Sui lati si sposta al massimo ~1 mm (mai nel bianco della foto), negli ANGOLI segue la carta vera
    (arrotondati, smussati, rotti) fino a ~6 mm con la profondita' che cresce solo verso la punta. Togliere pixel che
    non sono coperchio costa. (CS_0375/0376, 9/11/2026)"""
    Wf = int(round((np.linalg.norm(srcE[1] - srcE[0]) + np.linalg.norm(srcE[2] - srcE[3])) / 2))
    Hf = int(round((np.linalg.norm(srcE[3] - srcE[0]) + np.linalg.norm(srcE[2] - srcE[1])) / 2))
    m = max(12, int(dpi * 0.07))
    dst = np.array([[m, m], [m + Wf - 1, m], [m + Wf - 1, m + Hf - 1], [m, m + Hf - 1]], np.float32)
    T = cv2.getPerspectiveTransform(srcE, dst)
    Wc, Hc = Wf + 2 * m, Hf + 2 * m
    crop = cv2.warpPerspective(img, T, (Wc, Hc), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
    g = cv2.GaussianBlur(to_gray(crop).astype(np.float32), (0, 0), 1.2)
    labc = cv2.cvtColor(cv2.GaussianBlur(crop, (0, 0), 1.5), cv2.COLOR_BGR2LAB).astype(np.float32)
    gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)) / 8; gy = np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)) / 8
    nl = np.clip(cv2.GaussianBlur(dist_paper(crop, bg_lab, dpi).astype(np.float32), (0, 0), 1.0) / 16.0, 0, 1)
    side_d, corner_d = int(dpi * 0.04), int(dpi * 0.24)
    cz = int(dpi * 0.30)
    P = m + corner_d + 1
    edges, S = {}, {}
    for side in 'TBLR':
        if side == 'T': A, N, C = gy[:P, :].T, nl[:P, :].T, labc[:P, :].transpose(1, 0, 2)
        elif side == 'B': A, N, C = gy[Hc - P:, :][::-1].T, nl[Hc - P:, :][::-1].T, labc[Hc - P:, :][::-1].transpose(1, 0, 2)
        elif side == 'L': A, N, C = gx[:, :P], nl[:, :P], labc[:, :P]
        else: A, N, C = gx[:, Wc - P:][:, ::-1], nl[:, Wc - P:][:, ::-1], labc[:, Wc - P:][:, ::-1]
        L = A.shape[0]
        n0, n1 = m, (m + Wf if side in 'TB' else m + Hf)
        ref = float(np.percentile(A[n0 + cz:n1 - cz, max(0, m - 3):m + 4].max(1), 60)) + 1e-3
        G = (A / ref).astype(np.float32)
        cin = np.concatenate([np.zeros((L, 1), np.float32), np.cumsum(N, 1)], 1)
        cout = np.concatenate([np.zeros((L, 1), np.float32), np.cumsum(1 - N, 1)], 1)
        pp = np.arange(P)
        E = (np.where(pp[None, :] >= m, cin[:, pp] - cin[:, [m]], cout[:, [m]] - cout[:, pp]) * 0.15).astype(np.float32)
        idx = np.arange(L)
        dend = np.minimum(idx - n0, n1 - 1 - idx).astype(np.float32)
        ramp = np.clip(1 - dend / cz, 0, 1)
        hi = (m + side_d + (corner_d - side_d) * ramp).astype(np.float32); hi[dend < 0] = P - 1
        lo = np.full(L, m - int(dpi * 0.04), np.float32)
        lam = np.where(ramp > 0, 0.15, 1.0).astype(np.float32) / max(1.0, dpi * 0.04)
        # colore: il coperchio (anche nella sua ombra morbida) e' grigio neutro come il coperchio lontano; la carta no
        # (bordo/spessore della carta, carta calda). Da li' sposto il bordo: dentro finche' e' coperchio (max 0,6 mm),
        # fuori finche' e' ancora carta (max 1 mm).
        Cs = cv2.blur(C, (1, 5)) if C.shape[1] > 0 else C
        far = Cs[n0:n1, 2:max(4, m - int(dpi * 0.04) - 2)].reshape(-1, 3)
        lidab = np.median(far[:, 1:], 0); lidL = float(np.median(far[:, 0]))
        da, db = Cs[..., 1] - lidab[0], Cs[..., 2] - lidab[1]
        dab = np.maximum(np.abs(da), db)                         # l'ombra del coperchio e' piu' BLU, la carta piu' calda
        lidlike = (np.abs(da) < 2.0) & (db < 1.5) & (Cs[..., 0] > 0.72 * lidL) & (Cs[..., 0] < lidL + 6)
        # serve un contrasto di colore vero tra carta e coperchio, se no decide solo il gradiente
        inner = dab[n0 + cz:n1 - cz, m + int(dpi * 0.02):m + int(dpi * 0.05)]
        use_col = float(np.mean(inner >= 2.0)) > 0.6
        if use_col:
            # negli angoli togliere carta (non coperchio) costa: niente angoli 'rotti' inventati nel bianco della foto
            nlc = np.concatenate([np.zeros((L, 1), np.float32), np.cumsum(~lidlike, 1).astype(np.float32)], 1)
            E = np.where(pp[None, :] >= m, nlc[:, pp] - nlc[:, [m]], 0).astype(np.float32) * 0.3
            E *= (ramp > 0)[:, None]
        else:
            E = E * 0.0
        path = _edge_path(G, float(m), lo, hi, lam, E=E).astype(np.float32)
        # fine della sfumatura (ombra morbida), max ~0,6 mm
        lim = int(dpi * 0.025)
        for t in range(L):
            p = int(path[t]); gp = G[t, p]; k = 0
            while k < lim and p + k + 1 < P and G[t, p + k + 1] > 0.4 * gp: k += 1
            path[t] = p + k
        ki, ko = int(dpi * 0.025), int(dpi * 0.04)
        if use_col:
            for t in range(n0, n1):
                p = int(path[t])
                if lidlike[t, p]:
                    k = 0
                    while k < ki and p + k + 1 < P and lidlike[t, p + k + 1]: k += 1
                    path[t] = p + k + 1
        if _DBG:
            mid = (n0 + n1) // 2
            print('COL', side, 'use_col', use_col, 'lid', round(lidL), lidab.round(1), 'path mid', path[mid - 300:mid + 300:60].astype(int), 'm', m)
            print('   row', mid, [(q - m, int(Cs[mid, q, 0]), round(float(Cs[mid, q, 1] - lidab[0]), 1), round(float(Cs[mid, q, 2] - lidab[1]), 1), bool(lidlike[mid, q])) for q in range(m - 6, m + 20, 2)])
        straight = ramp == 0
        # fascia di bordo (spessore/smusso della carta, bordino grigio): se lungo TUTTO il lato c'e' un secondo salto
        # netto a distanza costante subito dentro, il bordo dell'immagine e' quello (CS_0375/0376)
        wmax = int(dpi * 0.035)
        lines = np.flatnonzero(straight)[::3]
        offs, strong = [], 0
        for t in lines:
            p = int(path[t]); a0, a1 = p + 3, min(P - 1, p + wmax)
            if a1 <= a0: continue
            seg = G[t, a0:a1]; j = int(np.argmax(seg))
            if seg[j] >= 1.2 * max(G[t, p], 0.3):
                offs.append(a0 + j - p); strong += 1
        if len(lines) and strong >= 0.7 * len(lines):
            offs = np.array(offs, float); mo = float(np.median(offs)); mad = float(np.median(np.abs(offs - mo)))
            if _DBG: print('BAND', side, 'off', mo, 'mad', mad, 'strong', strong, len(lines))
            if mad <= max(2.5, dpi * 0.004) and mo >= 4:
                path = path + mo
        elif _DBG: print('BAND', side, 'no', strong, len(lines))
        # lati: curva liscia (la carta puo' essere un po' storta o imbarcata, ma non fa zig-zag): parabola robusta
        ii = np.flatnonzero(straight).astype(np.float64); yv = path[straight].astype(np.float64)
        keep = np.ones(len(ii), bool)
        for _ in range(4):
            co = np.polyfit(ii[keep], yv[keep], 2)
            r = yv - np.polyval(co, ii); mad = np.median(np.abs(r[keep])) + 0.5
            keep = np.abs(r) < 2.5 * mad
        base = np.polyval(co, np.arange(L)).astype(np.float32)
        # se la parabola non sta in piedi (curva oltre 1 mm) resta la retta
        if float(np.abs(base[n0:n1] - np.polyval(np.polyfit(ii[keep], yv[keep], 1), np.arange(n0, n1))).max()) > dpi * 0.04:
            base = np.polyval(np.polyfit(ii[keep], yv[keep], 1), np.arange(L)).astype(np.float32)
        S[side] = (path, base)
        if _DBG:
            q = np.linspace(n0 + cz, n1 - cz - 1, 8).astype(int)
            print('BASE', side, [(int(t), round(float(base[t]) - m, 1), round(float(np.median(path[max(0, t - 40):t + 40])) - m, 1)) for t in q])
    # angoli: la zona d'angolo parte dal bordo VERO del lato vicino (dopo l'eventuale fascia tolta)
    def at(sd, i):
        return float(S[sd][1][int(np.clip(i, 0, len(S[sd][1]) - 1))])
    for side in 'TBLR':
        path, base = S[side]; L = len(base)
        if side in 'TB':
            yT = at(side, Wc // 2)
            n0 = int(round(at('L', yT if side == 'T' else Hc - 1 - yT))) + 1
            n1 = Wc - 1 - int(round(at('R', yT if side == 'T' else Hc - 1 - yT)))
        else:
            xL = at(side, Hc // 2)
            n0 = int(round(at('T', xL if side == 'L' else Wc - 1 - xL))) + 1
            n1 = Hc - 1 - int(round(at('B', xL if side == 'L' else Wc - 1 - xL)))
        newp = base.copy(); corners_r = []
        if _DBG: print('CORNER', side, n0, n1, corners_r)
        edges[side] = newp + 0.5
    yy, xx = np.mgrid[0:Hc, 0:Wc].astype(np.float32)
    aT = np.clip(yy - edges['T'][None, :] + 0.5, 0, 1)
    aB = np.clip((Hc - 1 - yy) - edges['B'][None, :] + 0.5, 0, 1)
    aL = np.clip(xx - edges['L'][:, None] + 0.5, 0, 1)
    aR = np.clip((Wc - 1 - xx) - edges['R'][:, None] + 0.5, 0, 1)
    af = np.minimum(np.minimum(aT, aB), np.minimum(aL, aR))
    # ANGOLI: arco di cerchio tangente ai due lati, col raggio che separa meglio coperchio (fuori) e carta (dentro),
    # guardando TUTTI i pixel dell'angolo (non riga per riga): angoli vivi, appena smussati o molto tondi (carte de
    # visite, cartoline), sempre lisci e senza coperchio dentro (CS_0384, 9/11/2026)
    fr = np.concatenate([labc[:m // 2].reshape(-1, 3), labc[-(m // 2):].reshape(-1, 3),
                         labc[:, :m // 2].reshape(-1, 3), labc[:, -(m // 2):].reshape(-1, 3)])
    lidc = np.median(fr, 0)
    dl = labc - lidc
    lid2 = (np.abs(dl[..., 1]) < 2.5) & (dl[..., 2] < 2.0) & (labc[..., 0] > 0.72 * lidc[0]) & (labc[..., 0] < lidc[0] + 25)
    paper_col = float(np.mean(~lid2[Hc // 2 - 50:Hc // 2 + 50, Wc // 2 - 50:Wc // 2 + 50])) > 0.5   # la carta si distingue?
    R = int(dpi * 0.40)
    gmag = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)) / 8
    # forza tipica del bordo carta sui lati dritti
    edge_ref = float(np.median([gmag[Hc // 2, int(np.clip(edges['L'][Hc // 2], 0, Wc - 1))],
                                gmag[Hc // 2, int(np.clip(Wc - 1 - edges['R'][Hc // 2], 0, Wc - 1))],
                                gmag[int(np.clip(edges['T'][Wc // 2], 0, Hc - 1)), Wc // 2],
                                gmag[int(np.clip(Hc - 1 - edges['B'][Wc // 2], 0, Hc - 1)), Wc // 2]])) + 1e-3
    radii = {}
    for cy_, cx_ in (('T', 'L'), ('T', 'R'), ('B', 'L'), ('B', 'R')):
        xl = edges['L'][int(np.clip(edges['T'][m + 5] if cy_ == 'T' else Hc - 1 - edges['B'][m + 5], 0, Hc - 1))] \
            if cx_ == 'L' else Wc - 1 - edges['R'][int(np.clip(edges['T'][Wc - m - 6] if cy_ == 'T' else Hc - 1 - edges['B'][Wc - m - 6], 0, Hc - 1))]
        yt = edges['T'][int(np.clip(xl, 0, Wc - 1))] if cy_ == 'T' else Hc - 1 - edges['B'][int(np.clip(xl, 0, Wc - 1))]
        sx = 1 if cx_ == 'L' else -1; sy = 1 if cy_ == 'T' else -1
        x0, y0 = int(round(xl)), int(round(yt))
        xs_ = np.arange(R); ys_ = np.arange(R)
        X = x0 + sx * xs_[None, :]; Y = y0 + sy * ys_[:, None]
        ok = (X >= 0) & (X < Wc) & (Y >= 0) & (Y < Hc)
        Xc, Yc = np.clip(X, 0, Wc - 1), np.clip(Y, 0, Hc - 1)
        lid_box = lid2[Yc, Xc] & ok
        inside = (af[Yc, Xc] > 0.5) & ok
        u = xs_[None, :].astype(np.float32) + 0.5; v = ys_[:, None].astype(np.float32) + 0.5
        # raggio: l'arco che corre sul bordo della carta ha il gradiente piu' forte (bordo netto, qualunque colore)
        best, br = 0.0, 0.0
        th = np.linspace(0.08, np.pi / 2 - 0.08, 48)
        scores = []
        for r in range(4, R, 2):
            px = x0 + sx * (r - r * np.cos(th)); py = y0 + sy * (r - r * np.sin(th))
            vals = cv2.remap(gmag, px.astype(np.float32).reshape(1, -1), py.astype(np.float32).reshape(1, -1), cv2.INTER_LINEAR)[0]
            scores.append((float(np.median(vals)), r))
        if scores:
            sc_max, r_max = max(scores)
            base_sc = float(np.median([s_ for s_, _ in scores]))
            if sc_max > 1.6 * max(base_sc, 1e-3) and sc_max > 0.4 * edge_ref:
                br = float(r_max)
        radii[cy_ + cx_] = br
        if _DBG:
            vis = np.dstack([lid_box * 255, inside * 255, np.zeros_like(inside, np.uint8)]).astype(np.uint8)
            cv2.imwrite('/tmp/aud/cbox_%s%s.png' % (cy_, cx_), cv2.resize(vis, (R * 2, R * 2), interpolation=cv2.INTER_NEAREST))
            cv2.imwrite('/tmp/aud/cimg_%s%s.png' % (cy_, cx_), cv2.resize(crop[np.clip(Y, 0, Hc - 1), np.clip(X, 0, Wc - 1)], (R * 2, R * 2), interpolation=cv2.INTER_NEAREST))
        if br > 0:
            Xa = xx[max(0, min(y0, y0 + sy * R)):max(y0, y0 + sy * R) + 1, :]
            ylo, yhi = (y0, min(Hc, y0 + int(br) + 2)) if sy > 0 else (max(0, y0 - int(br) - 1), y0 + 1)
            xlo, xhi = (x0, min(Wc, x0 + int(br) + 2)) if sx > 0 else (max(0, x0 - int(br) - 1), x0 + 1)
            cxc, cyc = x0 + sx * br, y0 + sy * br
            sub_x = xx[ylo:yhi, xlo:xhi]; sub_y = yy[ylo:yhi, xlo:xhi]
            inq = ((sub_x - cxc) * sx < 0) & ((sub_y - cyc) * sy < 0)
            dd = np.hypot(sub_x - cxc, sub_y - cyc)
            ac = np.where(inq, np.clip(br - dd + 0.5, 0, 1), 1.0)
            af[ylo:yhi, xlo:xhi] = np.minimum(af[ylo:yhi, xlo:xhi], ac)
    if _DBG: print('RADII', radii, 'paper_col', paper_col)
    alpha = (af * 255).astype(np.uint8)
    fill = (alpha > 128).sum() / float(Wf * Hf)
    if not 0.93 < fill <= 1.03:
        return None
    ys, xs = np.where(alpha > 0)
    y0, y1, x0, x1 = max(ys.min(), 0), ys.max() + 1, max(xs.min(), 0), xs.max() + 1
    pd = max(4, int(dpi * 0.03))                                  # margine vuoto: la morfologia del bordo
    y0, x0 = max(0, y0 - pd), max(0, x0 - pd); y1, x1 = min(Hc, y1 + pd), min(Wc, x1 + pd)   # vettoriale lo vuole
    out, alpha = crop[y0:y1, x0:x1], alpha[y0:y1, x0:x1]
    # come lo scontorno di precisione: via l'ombra grigia sul coperchio, poi bordo VETTORIALE liscio (niente scalini)
    try:
        # l'ombra grigia lungo un lato si toglie solo se corre per quasi tutto il lato (una fascia vera); dove toglie
        # a pezzi sono morsi nel bianco della foto (muro, cielo): li' resta com'era
        o2, a2 = clean_rim(out, alpha, dpi)
        rem = (alpha > 128) & (a2 <= 128)
        H2, W2 = alpha.shape; b = int(dpi * 0.04); cz2 = int(dpi * 0.3)
        keep_new = np.zeros_like(rem)
        for sl, ax in (((slice(0, b), slice(cz2, W2 - cz2)), 0), ((slice(H2 - b, H2), slice(cz2, W2 - cz2)), 0),
                       ((slice(cz2, H2 - cz2), slice(0, b)), 1), ((slice(cz2, H2 - cz2), slice(W2 - b, W2)), 1)):
            cov = float(rem[sl].any(axis=ax).mean())
            if cov > 0.7:
                keep_new[sl] = True
        sel = keep_new & (a2 != alpha)
        if _DBG: print('RIM', [round(float(rem[sl].any(axis=ax).mean()), 2) for sl, ax in (((slice(0, b), slice(cz2, W2 - cz2)), 0), ((slice(H2 - b, H2), slice(cz2, W2 - cz2)), 0), ((slice(cz2, H2 - cz2), slice(0, b)), 1), ((slice(cz2, H2 - cz2), slice(W2 - b, W2)), 1))])
        alpha = np.where(sel, a2, alpha); out = np.where(sel[..., None], o2, out)
    except Exception:
        pass
    try:
        out, alpha = vectorize_edge(out, alpha, dpi)
    except Exception:
        pass
    ys, xs = np.where(alpha > 0)
    if not len(ys): return None
    a0, a1, b0, b1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    LAST_CUT['shape_off'] = (int(x0 + b0) - m, int(y0 + a0) - m)
    LAST_CUT['_tr'] = (np.linalg.inv(T), int(x0 + b0), int(y0 + a0))
    return out[a0:a1, b0:b1], alpha[a0:a1, b0:b1]


def _propagate(img, known, unknown, iters):
    """Estende i colori dalla zona 'known' verso 'unknown' (convoluzione normalizzata a passi)."""
    img = img.astype(np.float32).copy(); k = known.astype(np.float32)
    todo = unknown.astype(bool) & ~known.astype(bool)
    for _ in range(iters):
        if not todo.any(): break
        num = cv2.blur(img * k[..., None], (3, 3)); den = cv2.blur(k, (3, 3))
        new = todo & (den > 0.05)
        img[new] = num[new] / den[new][:, None]
        k[new] = 1.0; todo &= ~new
    return img


def precise_cut(crop, dist, dpi, t_fixed=None, ratio=True):
    """Scontorno di precisione con separazione dei colori (matting):
    ogni pixel di bordo e' una miscela di carta e sfondo; ne stimo la copertura sotto il pixel
    e ricostruisco il colore della sola carta. Risultato: bordo esatto e nessun alone dello sfondo."""
    d = cv2.GaussianBlur(dist, (0, 0), 0.6)
    hard0 = d > 25
    paper = float(np.percentile(d[hard0], 50)) if hard0.any() else 60.0
    t = max(16.0, 0.45 * paper) if t_fixed is None else t_fixed
    hard = (d > t).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(hard, 8)
    if n > 1:
        hard = (lab == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
    cs, _ = cv2.findContours(hard, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    filled = np.zeros_like(hard); cv2.drawContours(filled, cs, -1, 1, -1)
    e = max(3, int(round(dpi * 0.0075)))                 # ~0.19 mm: fascia dove la scansione mescola carta e sfondo
    ker = lambda r: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    core = cv2.erode(filled, ker(e))                     # carta sicuramente pulita
    outer = cv2.dilate(filled, ker(e + 1))               # oltre questa linea e' solo sfondo
    band = (outer > 0) & (core == 0)
    # colore dello sfondo misurato qui, vicino al bordo della stampa
    ring = (cv2.dilate(filled, ker(e + 6)) > 0) & (outer == 0)
    B = np.median(crop[ring].reshape(-1, 3), 0).astype(np.float32) if ring.sum() > 50 else \
        np.median(np.concatenate([crop[:3].reshape(-1, 3), crop[-3:].reshape(-1, 3)]), 0).astype(np.float32)
    # colore della carta sul bordo: esteso dall'interno pulito verso l'esterno
    P = _propagate(crop, core, outer, e + 4)
    C = crop.astype(np.float32)
    PB = P - B; CB = C - B
    den = (PB * PB).sum(2)
    cov = np.clip((CB * PB).sum(2) / np.maximum(den, 1.0), 0, 1)          # copertura della carta in ogni pixel
    # dove carta e sfondo hanno colori troppo vicini il rapporto non e' affidabile: uso la soglia classica
    soft = np.clip((d - (t - max(4.0, 0.25 * t))) / (2 * max(4.0, 0.25 * t)), 0, 1)
    cov = np.where(den > 900, cov, soft) if ratio else soft
    cov = np.clip((cov - 0.5) * 1.5 + 0.5, 0, 1)                        # bordo netto, posizione sotto il pixel
    alpha = np.zeros(d.shape, np.float32)
    alpha[core > 0] = 1.0
    alpha[band] = cov[band]
    out = crop.copy()
    out[band] = np.clip(P[band], 0, 255).astype(np.uint8)              # nessun colore dello sfondo sul bordo
    out = _despill(out, filled, B, dpi)
    return out, np.clip(alpha * 255 + 0.5, 0, 255).astype(np.uint8)


def _despill(img, filled, B, dpi):
    """Toglie il riflesso del cartoncino sulla carta vicino al bordo (angoli consumati, carta sottile):
    sottrae solo la parte di colore 'in direzione sfondo' che eccede quella della carta all'interno."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    bl = cv2.cvtColor(np.uint8([[np.clip(B, 0, 255)]]), cv2.COLOR_BGR2LAB)[0, 0].astype(np.float32)
    u = np.array([bl[1] - 128, bl[2] - 128], np.float32)
    nu = float(np.linalg.norm(u))
    if nu < 12:                      # sfondo neutro (nero o grigio): niente da togliere
        return img
    u /= nu
    din = cv2.distanceTransform(filled.astype(np.uint8), cv2.DIST_L2, 5)
    reach = dpi * 0.06                # ~1.5 mm dal bordo
    ab = lab[..., 1:] - 128
    proj = ab[..., 0] * u[0] + ab[..., 1] * u[1]
    ref_zone = (din > reach * 1.5) & (din < reach * 3)
    allowed = float(np.median(proj[ref_zone])) if ref_zone.sum() > 100 else 0.0
    w = np.clip(1.0 - din / reach, 0, 1) * (filled > 0)
    excess = np.clip(proj - allowed, 0, None) * w
    lab[..., 1] -= excess * u[0]; lab[..., 2] -= excess * u[1]
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def mask_to_svg(alpha, dpi, path):
    """Esporta il contorno della stampa come tracciato vettoriale SVG (unita' in mm, precisione sotto il pixel)."""
    up = 4
    big = cv2.resize(alpha, None, fx=up, fy=up, interpolation=cv2.INTER_LINEAR)
    cs, _ = cv2.findContours((big >= 128).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return
    c = max(cs, key=cv2.contourArea)
    c = cv2.approxPolyDP(c, 1.0, True).reshape(-1, 2) / up
    mm = 25.4 / dpi
    h, w = alpha.shape
    d = 'M ' + ' L '.join(f'{x * mm:.3f} {y * mm:.3f}' for x, y in c) + ' Z'
    with open(path, 'w', encoding='utf-8') as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * mm:.2f}mm" height="{h * mm:.2f}mm" '
                f'viewBox="0 0 {w * mm:.3f} {h * mm:.3f}"><path d="{d}" fill="black"/></svg>')


def _fit_line(pos, idx):
    keep = np.ones(len(pos), bool)
    for _ in range(5):
        a, b = np.polyfit(idx[keep], pos[keep], 1)
        r = pos - (a * idx + b)
        mad = np.median(np.abs(r[keep])) + 0.5
        keep = np.abs(r) < 3 * mad
    return a, b, r[keep]


def _edge_peak(p, dm, dpi, o, pad, weak_ok=None):
    """posizione (subpixel) del bordo carta su un profilo medio di gradiente p (da fuori verso dentro); dm = livello
    medio (bianco alto) sullo stesso asse. None se non c'e' un bordo credibile."""
    zone = p[:max(3, min(o, int(dpi * 0.02)))]
    zm = float(np.median(zone)); zs = 1.4826 * float(np.median(np.abs(zone - zm)))
    a_in, b_in = int(dpi * 0.05), int(dpi * 0.2)

    def card_inside(q):
        # un bordo vero: dentro resta carta (piu' scura del coperchio fuori). Una riga scura o il bordo di una foto
        # vicina hanno coperchio da entrambe le parti (CS_0371, 9/11/2026)
        out = dm[max(0, q - a_in):max(1, q - 3)]
        if len(out) == 0: return True
        mo = float(np.median(out))
        # scarto solo se dentro e' PIU' BIANCO di fuori: un bordo bianco su coperchio bianco (CS_0004) resta valido
        return all(len(w) == 0 or float(np.median(w)) - mo < 4 for w in (dm[q + 3:q + a_in], dm[q + a_in:q + b_in]))

    cand = [i for i in range(1, len(p) - 1) if p[i] >= zm + 6 * zs and p[i] >= p[i - 1] and p[i] >= p[i + 1]]
    # 1) regola principale: il primo salto (da fuori) con COPERCHIO fuori e carta piu' scura dentro, anche debole
    #    (bordo bianco della foto su coperchio bianco, cielo chiaro: CS_0004/0374). Righe scure, bordi di foto vicine e
    #    il dentro della foto non hanno coperchio fuori.
    lidlev = float(np.percentile(dm, 98))
    def lid_edge(q):
        out = dm[max(0, q - a_in):max(1, q - 3)]; near = dm[q + 3:q + a_in]
        if len(out) == 0 or len(near) == 0: return False
        # fuori dev'essere coperchio VERO: dove il ritaglio esce dalla scansione i pixel sono ricopiati e il
        # gradiente e' zero (finto salto a ~30 px: CS_0371/0374)
        if float(np.median(p[max(0, q - a_in):max(1, q - 3)])) < 0.02: return False
        mo = float(np.median(out))
        return mo >= lidlev - 16 and mo - float(np.median(near)) >= 4 and card_inside(q)
    first = [q for q in range(1, len(p) - 1) if p[q] >= max(0.5, zm + 6 * zs) and p[q] >= p[q - 1] and p[q] >= p[q + 1]
             and lid_edge(q)] if weak_ok is not None else []
    # un salto debole vale solo se e' un bordo DRITTO e parallelo agli altri riga per riga: l'ombra del coperchio sul
    # bordo del vetro e' storta rispetto alla foto (CS_0373)
    first = [q for q in first if p[q] >= 0.35 * float(p.max()) or weak_ok(q)]
    if first:
        q0 = first[0]
        pk = [q for q in range(q0, min(len(p) - 1, q0 + int(dpi * 0.03) + 1))
              if p[q] >= 0.35 * p[q0] and p[q] >= p[q - 1] and p[q] >= p[q + 1]]
        i = pk[-1] if pk else q0
        # se il primo salto e' gia' forte quanto il successivo non e' un'ombra: e' il bordo (CS_0375, muro bianco)
        if pk and p[q0] >= 0.6 * max(float(p[q]) for q in pk): i = q0
        den = p[i - 1] - 2 * p[i] + p[i + 1]
        return i + (0.5 * (p[i - 1] - p[i + 1]) / den if den != 0 else 0.0)
    good = [q for q in cand if card_inside(q)] or cand
    if not good: return None
    ref = max(float(p[q]) for q in good)
    lim = float(np.clip(zm + 6 * zs, 0.35 * ref, 0.6 * ref))
    pk = [q for q in good if p[q] >= lim]
    # ombra del bordo: due salti vicini (coperchio->ombra, ombra->carta). La carta comincia dopo l'ultimo salto
    # forte entro ~0,8 mm dal primo.
    i = [q for q in pk if q - pk[0] <= dpi * 0.03][-1]
    den = p[i - 1] - 2 * p[i] + p[i + 1]
    return i + (0.5 * (p[i - 1] - p[i + 1]) / den if den != 0 else 0.0)


def _profiles(G, band, H, W):
    """gradiente medio e livello medio per lato, da fuori verso dentro (88% centrale di ogni lato)"""
    sx = np.abs(cv2.Sobel(G, cv2.CV_32F, 1, 0, ksize=3) / 8); sy = np.abs(cv2.Sobel(G, cv2.CV_32F, 0, 1, ksize=3) / 8)
    y0, y1 = int(H * .06), int(H * .94); x0, x1 = int(W * .06), int(W * .94)
    prof = {'L': sx[y0:y1, :band].mean(0), 'R': sx[y0:y1, W - band:].mean(0)[::-1],
            'T': sy[:band, x0:x1].mean(1), 'B': sy[H - band:, x0:x1].mean(1)[::-1]}
    lev = {'L': G[y0:y1, :band].mean(0), 'R': G[y0:y1, W - band:].mean(0)[::-1],
           'T': G[:band, x0:x1].mean(1), 'B': G[H - band:, x0:x1].mean(1)[::-1]}
    return sx, sy, prof, lev


def _side_rows(sx, sy, name, e, win, step, H, W):
    """riga per riga, il punto di gradiente massimo vicino al bordo e (coordinate 'da fuori')"""
    lo, hi = max(0, int(e - win)), int(e + win) + 1
    if name in 'LR':
        idx = np.arange(int(H * .06), int(H * .94), step)
        strip = sx[idx][:, :] if name == 'L' else sx[idx][:, ::-1]
    else:
        idx = np.arange(int(W * .06), int(W * .94), step)
        strip = sy.T[idx] if name == 'T' else sy.T[idx][:, ::-1]
    seg = strip[:, lo:hi]
    if seg.shape[1] < 3: return np.array([]), np.array([]), np.array([])
    am = np.argmax(seg, 1)
    return (am + lo).astype(float), idx.astype(float), seg[np.arange(len(am)), am]


_DBG = False


def _tight_corners(D, dpi, pad):
    """I 4 angoli della carta come RETTANGOLO VERO (lati paralleli e perpendicolari): mai una foto deformata.
    1) posizione grezza di ogni lato dal gradiente medio lungo tutto il lato (un bordo debole, cielo chiaro contro
       il coperchio, diventa netto sommato su 3000 righe), scartando righe scure e bordi di foto vicine;
    2) angolo: riga per riga il bordo vicino a quella posizione, retta robusta, mediana dei lati puliti;
    3) raddrizzo di quell'angolo, riposiziono i 4 lati e taglio appena dentro (dentellature e ombra, max 2 mm).
    (CS_0370/0371/0374, 9/11/2026)"""
    H, W = D.shape
    g = cv2.GaussianBlur(D.astype(np.float32), (0, 0), 2.0)
    o = max(3, int(pad * 0.4))
    # la sagoma trovata puo' includere fino a ~2-3 cm di coperchio (cielo bianco contro il coperchio): cerco largo
    band, step = int(min(dpi * 1.2, 0.4 * min(H, W))), max(2, int(dpi / 150))
    win = dpi * 0.08
    ang = 0.0
    def rot(ang):
        th = math.degrees(math.atan(ang))
        R = cv2.getRotationMatrix2D((W / 2, H / 2), -th, 1.0)
        Dr = cv2.warpAffine(g, R, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) if ang else g
        return (R,) + _profiles(Dr, band, H, W)

    # angolo: solo dai bordi forti (sicuri), due giri
    for it in range(2):
        R, sx, sy, prof, lev = rot(ang)
        es = {k: _edge_peak(prof[k], lev[k], dpi, o, pad) for k in prof}
        cand = []
        for name, e in es.items():
            if e is None: continue
            P, I, v = _side_rows(sx, sy, name, e, win, step, H, W)
            if len(P) < 20: continue
            a, b, r = _fit_line(P, I)
            spread = float(np.median(np.abs(r))) if len(r) else 99.0
            if len(r) < 0.5 * len(P) or spread > dpi * 0.004: continue     # lato rumoroso (cielo, dentellature)
            sl = {'L': a, 'R': -a, 'T': -a, 'B': a}[name]
            cand.append((spread, sl, name))
        if not cand: break
        d = float(np.median([c[1] for c in cand]))
        ang = float(np.clip(ang + d, -0.03, 0.03))
        if abs(d) < 2e-4: break
    # posizione finale, raddrizzato: ora anche i bordi deboli (bordo bianco, cielo), se dritti e paralleli
    R, sx, sy, prof, lev = rot(ang)

    def mk(name):
        def ok(q):
            P, I, v = _side_rows(sx, sy, name, q, dpi * 0.03, step, H, W)
            if len(P) < 20: return False
            a, b, r = _fit_line(P, I)
            res = len(r) >= 0.6 * len(P) and float(np.median(np.abs(r))) <= dpi * 0.005 and abs(a) <= 0.006
            if _DBG: print('   weak?', name, q, round(float(a), 5), round(float(np.median(np.abs(r))), 2), len(r), len(P), res, 'p', round(float(prof[name][q]), 2), 'max', round(float(prof[name].max()), 2))
            return res
        return ok
    es = {k: _edge_peak(prof[k], lev[k], dpi, o, pad, mk(k)) for k in prof}
    pos = {}
    for name, e in es.items():
        if e is None:
            pos[name] = float(pad); continue
        # quanto entrare: dove arriva, riga per riga, il bordo (dentellature, ombra, carta non dritta), max 2 mm
        P, I, v = _side_rows(sx, sy, name, e, dpi * 0.05, step, H, W)
        if len(P) >= 10:
            a, b, r = _fit_line(P, I)
            fitted = a * I + b
            inset = float(np.clip(max(fitted.max() - e, 0) + dpi * 0.006, 0, dpi * 0.07)) + dpi * 0.008
        else:
            inset = dpi * 0.02
        pos[name] = e + inset
    Ri = cv2.invertAffineTransform(R)

    def corners(pp):
        xl, xr = pp['L'], W - 1 - pp['R']; yt, yb = pp['T'], H - 1 - pp['B']
        rect = np.array([[xl, yt], [xr, yt], [xr, yb], [xl, yb]], np.float32)
        return cv2.transform(rect[None], Ri)[0].astype(np.float32)
    # il bordo vero della carta (senza rientro), per lo scontorno della forma
    edge = {k: (es[k] if es[k] is not None else pos[k]) for k in pos}
    return corners(pos), corners(edge), {k: float(pos[k] - edge[k]) for k in pos}


# ------------------------------------------------------------------ verso giusto: scena + volti
# Due giudici insieme:
#  1) la SCENA: una rete ResNet50 (ImageNet) descrive l'immagine girata nei 4 versi; un classificatore addestrato sulle
#     foto d'archivio dritte riconosce quale verso "e' giusto" (cielo, montagne, edifici, persone in piedi, interni...).
#     Su 232 stampe d'archivio (prova incrociata): 94% da solo,
#  2) i VOLTI (YuNet): quando ci sono, sono la prova piu' forte. Insieme: 97% e 98% quando e' sicuro.
# Se i due giudici non bastano (margine basso) la foto resta com'e' e viene segnata "da controllare".
_face = None
_scene = {}
ORIENT_URL = 'https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/image_classification_ppresnet/image_classification_ppresnet50_2022jan.onnx'   # (5.31) commit fisso


def orient_onnx():
    import modelli                                    # (5.32) la cartella dei modelli si puo' scegliere
    return modelli.trova('resnet50_imagenet.onnx')


_MEAN = np.array([0.485, 0.456, 0.406], np.float32); _STD = np.array([0.229, 0.224, 0.225], np.float32)
LAST_ORIENT = {}


def ensure_orient_model(log=lambda m: None):
    """Scarica una volta la rete per il verso (~100 MB). In background all'avvio."""
    import verifica
    pin = verifica.expected('image_classification_ppresnet50_2022jan.onnx')
    p = orient_onnx()
    if verifica.is_good(p, pin): return True            # (5.31) intera e con l'impronta giusta, se no si riscarica
    try:
        verifica.download(ORIENT_URL, p, pin)
        log('verso delle foto: rete scaricata e controllata'); return True
    except Exception as e:
        log(f'verso delle foto: download non riuscito ({e})')
    return False


def _scene_model():
    if _scene.get('sess') is not None: return _scene['sess']
    if time.time() - _scene.get('t', 0) < 60: return None          # riprovo al massimo una volta al minuto (motore in installazione)
    _scene['t'] = time.time(); _scene['sess'] = None
    try:
        import onnxruntime as ort
        if os.path.exists(orient_onnx()):
            w = np.load(os.path.join(HERE, 'modelli', 'verso.npz'))
            _scene['w'] = {k: w[k] for k in w.files}
            _scene['sess'] = ort.InferenceSession(orient_onnx(), providers=['CPUExecutionProvider'])
    except Exception:
        _scene['sess'] = None
    return _scene['sess']


def _prep224(bgr):
    h, w = bgr.shape[:2]; s = 224 / max(h, w)
    a = cv2.resize(bgr, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)
    c = np.full((224, 224, 3), 128, np.uint8); y0 = (224 - a.shape[0]) // 2; x0 = (224 - a.shape[1]) // 2
    c[y0:y0 + a.shape[0], x0:x0 + a.shape[1]] = a
    x = (cv2.cvtColor(c, cv2.COLOR_BGR2RGB).astype(np.float32) / 255 - _MEAN) / _STD
    return x.transpose(2, 0, 1)[None]


def _scene_ll(small):
    """log-verosimiglianza di ogni correzione c (giri orari) secondo la scena. None se la rete non c'e'."""
    sess = _scene_model()
    if sess is None: return None
    W = _scene['w']; out = sess.get_outputs()[1].name if len(sess.get_outputs()) > 1 else sess.get_outputs()[0].name
    inp = sess.get_inputs()[0].name
    f4 = np.concatenate([sess.run([out], {inp: _prep224(np.ascontiguousarray(np.rot90(small, -r)))})[0].reshape(1, -1) for r in range(4)])
    z = ((f4 - W['mean']) / W['scale']) @ W['coef'].T + W['icpt']
    P = z - np.log(np.exp(z - z.max(1, keepdims=True)).sum(1, keepdims=True)) - z.max(1, keepdims=True)
    return np.array([sum(P[r, ((4 - c) % 4 + r) % 4] for r in range(4)) for c in range(4)])


def _faces4(bgr):
    global _face
    model = os.path.join(HERE, 'modelli', 'yunet.onnx')
    if not os.path.exists(model): return np.zeros(4)
    try:
        if _face is None:
            _face = __import__('upath').face_detector(model)
    except Exception:
        return np.zeros(4)
    s = min(1.0, 1000 / max(bgr.shape[:2]))
    small = cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else bgr
    sc = np.zeros(4)
    for k in range(4):
        im = np.ascontiguousarray(np.rot90(small, -k))
        _face.setInputSize((im.shape[1], im.shape[0]))
        _, faces = _face.detect(im)
        sc[k] = 0.0 if faces is None else float(faces[:, -1][faces[:, -1] > 0.75].sum())
    return sc


_LEARN_LOCK = __import__('threading').Lock()


def _train_lr(X, y, C=0.05, W0=None, b0=None, steps=400, lr=0.01):
    """Regressione logistica a 4 classi con L2, solo numpy (Adam). Stessa precisione di scikit-learn sulle foto d'archivio."""
    K, d = 4, X.shape[1]
    W = np.zeros((K, d), np.float32) if W0 is None else W0.astype(np.float32).copy()
    b = np.zeros(K, np.float32) if b0 is None else b0.astype(np.float32).copy()
    Y = np.eye(K, dtype=np.float32)[y]
    mW = np.zeros_like(W); vW = np.zeros_like(W); mb = np.zeros_like(b); vb = np.zeros_like(b)
    for t in range(1, steps + 1):
        z = X @ W.T + b; z -= z.max(1, keepdims=True); p = np.exp(z); p /= p.sum(1, keepdims=True)
        g = (p - Y) * C
        for P, G, m, v in ((W, g.T @ X + W, mW, vW), (b, g.sum(0), mb, vb)):
            m *= 0.9; m += 0.1 * G; v *= 0.999; v += 0.001 * G * G
            P -= lr * (m / (1 - 0.9 ** t)) / (np.sqrt(v / (1 - 0.999 ** t)) + 1e-8)
    return W, b


def learn_orientation(img, alpha=None, log=lambda m: None):
    """La foto e' stata girata a mano: ora e' DRITTA. Diventa un esempio, e ogni 3 esempi nuovi il giudice della scena
    si riaddestra (archivio di base + le tue correzioni, che pesano doppio). Pochi secondi, in sottofondo."""
    sess = _scene_model()
    if sess is None: return False
    if img.dtype != np.uint8: img = (img >> 8).astype(np.uint8) if img.dtype == np.uint16 else img.astype(np.uint8)
    bgr = img if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if alpha is not None and alpha.shape[:2] == bgr.shape[:2]:
        al = (alpha.astype(np.float32) / 255)[..., None]; bgr = (bgr * al + 128 * (1 - al)).astype(np.uint8)
    s = 448 / max(bgr.shape[:2]); small = cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else bgr
    out = sess.get_outputs()[1].name if len(sess.get_outputs()) > 1 else sess.get_outputs()[0].name; inp = sess.get_inputs()[0].name
    f4 = np.concatenate([sess.run([out], {inp: _prep224(np.ascontiguousarray(np.rot90(small, -r)))})[0].reshape(1, -1) for r in range(4)])
    M = os.path.join(HERE, 'modelli')
    with _LEARN_LOCK:
        ep = os.path.join(M, 'verso_esempi.npz')
        old = np.load(ep)['F'] if os.path.exists(ep) else np.zeros((0, 4, f4.shape[1]), np.float16)
        ex = np.concatenate([old, f4[None].astype(np.float16)])
        np.savez_compressed(ep + '.tmp.npz', F=ex); os.replace(ep + '.tmp.npz', ep)
        if len(ex) % 3: return True
        bp = os.path.join(M, 'verso_base.npz')
        if os.path.exists(bp):
            base = np.load(bp)['F'].astype(np.float32)
            F = np.concatenate([base, ex.astype(np.float32), ex.astype(np.float32)])
            D = F.shape[-1]; X = F.reshape(-1, D); y = np.tile(np.arange(4), len(F))
            mu = X.mean(0); sd = X.std(0) + 1e-6
            W, b = _train_lr((X - mu) / sd, y)
        else:
            # (4.65) pacchetto: niente archivio di base (erano le foto di chi ha fatto SCN). Le correzioni restano salvate,
            # ma il giudice non si riaddestra: con poche foto e senza base peggiorava (provato: da 100% a 25% sulla base)
            log('verso delle foto: correzione salvata (senza archivio di base il giudice resta quello del pacchetto)')
            return True
        np.savez_compressed(os.path.join(M, 'verso.npz.tmp.npz'), mean=mu.astype(np.float32), scale=sd.astype(np.float32), coef=W, icpt=b)
        os.replace(os.path.join(M, 'verso.npz.tmp.npz'), os.path.join(M, 'verso.npz'))
        _scene['w'] = {'mean': mu.astype(np.float32), 'scale': sd.astype(np.float32), 'coef': W, 'icpt': b}
    log(f'verso delle foto: riaddestrato con {len(ex)} tue correzioni')
    return True


ORIENT_PRIOR = {}      # (4.27) {'verticali': quota di foto col lato lungo verticale nel tuo archivio} (la riempie core)
LONG_SIDE_W = 1.5      # quanto pesa il lato lungo rispetto a volti e scena (un verso certo ha margine 3 o piu')


def auto_orient(img, alpha=None):
    """Verso giusto della foto. Ritorna k (giri da 90 in senso orario). In LAST_ORIENT: 'sure' e 'margin'."""
    if img.dtype != np.uint8: img = (img >> 8).astype(np.uint8) if img.dtype == np.uint16 else img.astype(np.uint8)
    bgr = img if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if alpha is not None and alpha.shape[:2] == bgr.shape[:2]:
        al = (alpha.astype(np.float32) / 255)[..., None]
        bgr = (bgr * al + 128 * (1 - al)).astype(np.uint8)              # fuori dalla stampa: grigio (come nell'addestramento)
    faces = _faces4(bgr)
    s = 448 / max(bgr.shape[:2])
    small = cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else bgr
    try: ll = _scene_ll(small)
    except Exception: ll = None
    if ll is None:
        # solo volti (rete non ancora scaricata): giro solo se i volti sono netti
        best = int(np.argmax(faces))
        k = best if best and faces[best] >= 0.8 and faces[best] >= 2 * faces[0] + 0.5 else 0
        LAST_ORIENT.update(sure=bool(k) or faces[0] >= 0.8, margin=None, by='faces'); return k
    tot = ll + 10.0 * faces
    # (4.27) IL LATO LUNGO come indizio in piu': com'e' girato il lato lungo nelle foto gia' messe dritte nel tuo archivio
    # (verticali o orizzontali). Pesa poco: decide solo tra due versi che volti e scena lasciano quasi pari.
    try:
        pv = ORIENT_PRIOR.get('verticali')
        if pv is not None and 0.05 < pv < 0.95:
            h0, w0 = bgr.shape[:2]
            if abs(h0 - w0) > 0.05 * max(h0, w0):
                for kk in range(4):
                    vert = (h0 > w0) if kk % 2 == 0 else (w0 > h0)
                    tot[kk] += LONG_SIDE_W * math.log(pv if vert else 1.0 - pv)
    except Exception:
        pass
    o = np.argsort(-tot); k = int(o[0]); margin = float(tot[o[0]] - tot[o[1]])
    sure = margin >= 3
    if not sure and k != 0 and tot[0] > tot[k] - 3:
        k = 0                                                             # nel dubbio non giro: la lascio come l'hai messa
    LAST_ORIENT.update(sure=sure, margin=round(margin, 1), by='scene+faces')
    return k


def rotate_k(a, k):
    return np.ascontiguousarray(np.rot90(a, -k)) if k else a


MONTHS = {'gen': 1, 'genn': 1, 'jan': 1, 'janv': 1, 'feb': 2, 'febb': 2, 'fev': 2, 'fév': 2, 'mar': 3, 'mär': 3, 'mrz': 3,
          'apr': 4, 'avr': 4, 'mag': 5, 'mai': 5, 'may': 5, 'giu': 6, 'jun': 6, 'juin': 6, 'lug': 7, 'jul': 7, 'juil': 7,
          'ago': 8, 'aug': 8, 'aoû': 8, 'aou': 8, 'set': 9, 'sett': 9, 'sep': 9, 'sept': 9, 'ott': 10, 'oct': 10, 'okt': 10,
          'nov': 11, 'dic': 12, 'dec': 12, 'déc': 12, 'dez': 12}
SOURCE_URI = 'http://cv.iptc.org/newscodes/digitalsourcetype/'
MONTH_NAMES = {n: i + 1 for names in (
    ('gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre'),
    ('januar', 'februar', 'märz', 'april', 'mai', 'juni', 'juli', 'august', 'september', 'oktober', 'november', 'dezember'),
    ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'),
    ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'),
    ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'),
    ('jänner', 'feber', 'mar', 'apr', 'mag', 'giu', 'lug', 'ago', 'set', 'ott', 'nov', 'dic')) for i, n in enumerate(names)}


def parse_date(s):
    """data scritta su un retro o su una foto -> (anno, mese o None, giorno o None) oppure None.
    "27.7.70" -> (1970, 7, 27); "Agosto 1941" -> (1941, 8, None); "8 Ottobre 1929 A. VII" -> (1929, 10, 8);
    "1937" -> (1937, None, None). Anni a due cifre: 19xx (archivio 1850-2000). Niente data plausibile -> None."""
    import re
    t = str(s or '').strip().lower()
    if not t: return None
    def ok(y, m=None, d=None):
        if not (1840 <= y <= 2010): return None
        if m is not None and not 1 <= m <= 12: m, d = None, None
        if d is not None and not 1 <= d <= 31: d = None
        return (y, m, d)
    m = re.search(r'(?<!\d)(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4}|\d{2})(?!\d)', t)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100: y += 1900
        if mo > 12 and d <= 12: d, mo = mo, d
        return ok(y, mo, d)
    m = re.search(r'(?<!\d)(\d{4})\s*[./-]\s*(\d{1,2})(?:\s*[./-]\s*(\d{1,2}))?(?!\d)', t)
    if m and 1840 <= int(m.group(1)) <= 2010:
        return ok(int(m.group(1)), int(m.group(2)), int(m.group(3)) if m.group(3) else None)
    m = re.search(r'(?:(?<!\d)(\d{1,2})\s*[°º]?[\s.\-]+)?([a-zàâäçéèêëîïôöûüù]{3,})(?:\.[a-z]{1,3})?\.?[\s\-]*(?:del\s+|de\s+|\'|’)?(\d{4}|\d{2})(?!\d)', t)
    if m:
        name = m.group(2)
        mo = MONTH_NAMES.get(name) or (MONTHS.get(name) if len(name) <= 5 else None)   # "Genova", "Marino": NON sono mesi
        if mo:
            y = int(m.group(3)); y = y + 1900 if y < 100 else y
            return ok(y, mo, int(m.group(1)) if m.group(1) else None)
    m = re.findall(r'(?<!\d)(1[89]\d\d|200\d|2010)(?!\d)', t)
    if m: return ok(int(m[0]))
    return None


def xmp_packet(description, keywords=(), title='', source=None, date=None, digitized=None):
    """Pacchetto XMP (lo standard Adobe): Esplora file di Windows (Dettagli: Titolo, Oggetto, Tag, Commenti),
    Lightroom, Bridge, Photoshop, digiKam, macOS lo leggono dai PNG. Il testo del retro va in Descrizione e Commenti.
    source: tipo di originale IPTC (print = stampa o retro, negativeFilm, positiveFilm = diapositiva).
    date: (anno, mese, giorno) della foto se e' SCRITTA (retro o foto): DateCreated la tiene parziale ("1941-08"),
    DateTimeOriginal (la 'data di scatto' di Windows, Google Foto, Foto di Apple) completa i pezzi mancanti con 01.
    digitized: quando e' stata scansionata (testo ISO)."""
    from xml.sax.saxutils import escape as esc
    kw = ''.join(f'<rdf:li>{esc(str(k))}</rdf:li>' for k in keywords if str(k).strip())
    extra = ''
    if source:
        extra += f'<Iptc4xmpExt:DigitalSourceType>{SOURCE_URI}{source}</Iptc4xmpExt:DigitalSourceType>'
    if date and date[0]:
        y, mo, d = (list(date) + [None, None])[:3]
        part = f'{y:04d}' + (f'-{mo:02d}' if mo else '') + (f'-{d:02d}' if mo and d else '')
        extra += (f'<photoshop:DateCreated>{part}</photoshop:DateCreated>'
                  f'<exif:DateTimeOriginal>{y:04d}-{mo or 1:02d}-{(d if mo and d else 1):02d}T12:00:00</exif:DateTimeOriginal>')
    if digitized:
        extra += f'<exif:DateTimeDigitized>{esc(str(digitized))}</exif:DateTimeDigitized>'
    return ('<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
            'xmlns:exif="http://ns.adobe.com/exif/1.0/" xmlns:MicrosoftPhoto="http://ns.microsoft.com/photo/1.0/" '
            'xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/">'
            f'<xmp:CreatorTool>SCN film &amp; photo scanner</xmp:CreatorTool>' + extra
            + (f'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{esc(title)}</rdf:li></rdf:Alt></dc:title>' if title else '')
            + f'<dc:description><rdf:Alt><rdf:li xml:lang="x-default">{esc(description)}</rdf:li></rdf:Alt></dc:description>'
            f'<exif:UserComment><rdf:Alt><rdf:li xml:lang="x-default">{esc(description)}</rdf:li></rdf:Alt></exif:UserComment>'
            + (f'<dc:subject><rdf:Bag>{kw}</rdf:Bag></dc:subject><MicrosoftPhoto:LastKeywordXMP><rdf:Bag>{kw}</rdf:Bag></MicrosoftPhoto:LastKeywordXMP>' if kw else '')
            + '</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>')


def scn_date(d):
    """data scritta dal JSON 'SCN' di un retro (prima data credibile letta: OCR o modello) -> (a, m, g) o None"""
    for s in (d or {}).get('dates') or []:
        r = parse_date(s)
        if r: return r
    return None


def xmp_from_scn(scn_json, description, title='', date=None, source='print', digitized=None):
    """Parole chiave dal JSON 'SCN' del retro: luoghi, date, carta, studio, nomi."""
    try:
        d = json.loads(scn_json) if isinstance(scn_json, str) else (scn_json or {})
    except Exception:
        d = {}
    dp = d.get('deep') or {}
    kws = list(dict.fromkeys([*(d.get('dates') or []), *(dp.get('places') or []), *(dp.get('names') or []),
                              *(d.get('paper') or []), *[s for s in (d.get('studio') or []) if len(s) < 60]]))
    if date is None: date = scn_date(d)
    return xmp_packet(description or '', kws, title, source=source, date=date, digitized=digitized or d.get('scanned'))


def png_set_xmp(path, xmp):
    """sostituisce SOLO il pacchetto XMP dentro un PNG (niente ricompressione dell'immagine: pochi millisecondi
    anche su un file da 50 MB). -> True se scritto"""
    import struct, zlib
    with open(path, 'rb') as fh: b = fh.read()
    if b[:8] != b'\x89PNG\r\n\x1a\n': return False
    out = [b[:8]]; i = 8; put = False
    key = b'XML:com.adobe.xmp'
    data = key + b'\x00\x00\x00\x00\x00' + xmp.encode('utf-8')
    chunk = struct.pack('>I', len(data)) + b'iTXt' + data + struct.pack('>I', zlib.crc32(b'iTXt' + data) & 0xffffffff)
    while i < len(b):
        n = struct.unpack('>I', b[i:i + 4])[0]; t = b[i + 4:i + 8]
        whole = b[i:i + 12 + n]
        if t == b'iTXt' and b[i + 8:i + 8 + len(key) + 1] == key + b'\x00':
            pass                                           # il vecchio XMP va via
        else:
            if t == b'IDAT' and not put: out.append(chunk); put = True
            out.append(whole)
        i += 12 + n
    if not put: return False
    st = os.stat(path)
    import upath
    upath.scrivi(path, b''.join(out))
    try: os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))   # stessa data del file: per SCN la foto non e' 'nuova'
    except OSError: pass
    return True


def save_png(path, img, alpha, dpi, meta=None):
    """PNG con trasparenza: RGBA a colori, LA in scala di grigi. meta: testi dentro il file (Description letta da Lightroom,
    Bridge, Windows; 'SCN' con i dati strutturati per il catalogo): viaggiano col file anche se lo rinomini."""
    from PIL import Image, PngImagePlugin
    icc = None
    try:
        import colour
        if img.ndim == 3:
            img = colour.convert(img, 'stampe')          # spazio colore scelto + calibrazione dello scanner
            icc = colour.current_icc()
    except Exception:
        pass
    if img.ndim == 3:
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        im = Image.merge('RGBA', [Image.fromarray(np.ascontiguousarray(rgb[..., i])) for i in range(3)] + [Image.fromarray(alpha)])
    else:
        im = Image.merge('LA', [Image.fromarray(img), Image.fromarray(alpha)])
    info = None
    if meta:
        info = PngImagePlugin.PngInfo()
        for k, v in meta.items():
            if v: info.add_itxt(k, str(v))
        if meta.get('Description') or meta.get('SCN'):
            try:
                info.add_itxt('XML:com.adobe.xmp', xmp_from_scn(meta.get('SCN'), meta.get('Description') or '',
                                                                os.path.splitext(os.path.basename(path))[0]))
            except Exception:
                pass
    import upath                                              # (5.33) mai a meta'
    upath.scrivi(path, lambda t: im.save(t, 'PNG', dpi=(dpi, dpi), compress_level=6, pnginfo=info, **({'icc_profile': icc} if icc else {})))


# ------------------------------------------------------------------ abbinamento fronte / retro
SIG_PX_MM = 10.0          # firme di forma a 0,1 mm per pixel


def shape_signature(img, alpha, dpi):
    """Firma della stampa: maschera della forma a 0,1 mm/px, dimensioni in mm, tono della carta vicino al bordo."""
    s = SIG_PX_MM * 25.4 / dpi
    m = cv2.resize(alpha, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    m = (m >= 128).astype(np.uint8) * 255
    h_mm, w_mm = alpha.shape[0] * 25.4 / dpi, alpha.shape[1] * 25.4 / dpi
    # tono della carta: fascia tra 0,3 e 1,5 mm dentro il bordo
    a = (alpha > 250).astype(np.uint8)
    with np.errstate(over='ignore'):             # (4.24) stessa firma di sempre: su una foto tutta piena la distanza e'
        d = cv2.distanceTransform(a, cv2.DIST_L2, 5) * 25.4 / dpi   # enorme e il tono resta quello di serie (niente avviso)
    band = (d > 0.3) & (d < 1.5)
    lab = cv2.cvtColor(to_bgr(img), cv2.COLOR_BGR2LAB)
    tone = np.median(lab[band].reshape(-1, 3), 0).tolist() if band.sum() > 50 else [0, 128, 128]
    return {'mask': m, 'w_mm': float(w_mm), 'h_mm': float(h_mm), 'tone': tone}


def _edge_points(mask, n=2500):
    cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return np.zeros((0, 2), np.float32)
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float32)
    if len(c) > n: c = c[np.linspace(0, len(c) - 1, n).astype(int)]
    return c


def _chamfer(dt, pts, cap):
    h, w = dt.shape
    x = np.clip(np.round(pts[:, 0]).astype(int), 0, w - 1); y = np.clip(np.round(pts[:, 1]).astype(int), 0, h - 1)
    return float(np.minimum(dt[y, x], cap).mean())


def compare_back(front_sig, back_sig):
    """Distanza media (mm) tra il contorno del retro e quello del fronte specchiato, nell'orientamento migliore.
    Ritorna (mm, k) dove k = rotazioni di 90° da dare al retro perche' risulti girato 'come la pagina di un libro'."""
    F = np.ascontiguousarray(front_sig['mask'][:, ::-1])              # il retro e' il fronte specchiato
    pad = int(6 * SIG_PX_MM)
    Fp = cv2.copyMakeBorder(F, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    edge = np.zeros_like(Fp); cv2.drawContours(edge, [_edge_points(Fp, 10 ** 9).astype(np.int32).reshape(-1, 1, 2)], -1, 255, 1)
    dt = cv2.distanceTransform(255 - edge, cv2.DIST_L2, 5) / SIG_PX_MM          # in mm
    fpts = _edge_points(Fp)
    fc = fpts.mean(0)
    best = (1e9, 0); per_k = {}
    for k in range(4):
        B = np.ascontiguousarray(np.rot90(back_sig['mask'], -k))
        bh, bw = B.shape[0] / SIG_PX_MM, B.shape[1] / SIG_PX_MM
        if abs(bw - F.shape[1] / SIG_PX_MM) > 3 or abs(bh - F.shape[0] / SIG_PX_MM) > 3:
            continue                                                  # dimensioni incompatibili
        bp = _edge_points(B)
        if len(bp) < 50: continue
        bc = bp.mean(0); rel = bp - bc
        top = (1e9, None)
        for ang in np.arange(-1.0, 1.01, 0.25):                      # piccole differenze di raddrizzatura
            t = np.deg2rad(ang); R = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]], np.float32)
            p0 = rel @ R.T + fc
            sh = np.zeros(2, np.float32); cur = _chamfer(dt, p0, 3.0)
            for step in (8, 3, 1):                                    # spostamento: ricerca a passi decrescenti
                improved = True
                while improved:
                    improved = False
                    for dx, dy in ((step, 0), (-step, 0), (0, step), (0, -step)):
                        c = _chamfer(dt, p0 + sh + (dx, dy), 3.0)
                        if c < cur: cur, sh, improved = c, sh + (dx, dy), True
            if cur < top[0]: top = (cur, (p0 + sh))
        per_k[k] = top[0]
        if top[0] < best[0]: best = (top[0], k)
    LAST_COMPARE.clear(); LAST_COMPARE.update(per_k)
    return best


LAST_COMPARE = {}


TIE_MM = 0.15; TONE_GAP = 1.5


def match_backs(fronts, backs):
    """fronts/backs: liste di dict con 'sig' e 'pos' (centro sul vetro in mm).
    Abbinamento globale. Ritorna per ogni retro: (indice fronte o None, mm di scarto, k, affidabile)."""
    LAST_FLIP.clear()
    nF, nB = len(fronts), len(backs)
    shape = np.full((nB, nF), 1e9); ks = np.zeros((nB, nF), int); cost = np.full((nB, nF), 1e9); dEm = np.full((nB, nF), np.nan)
    perk = {}
    for i, b in enumerate(backs):
        bh, bw = b['sig']['mask'].shape
        for j, f in enumerate(fronts):
            fh, fw = f['sig']['mask'].shape; P = SIG_PX_MM
            if not ((abs(fw - bw) <= 3 * P and abs(fh - bh) <= 3 * P) or (abs(fw - bh) <= 3 * P and abs(fh - bw) <= 3 * P)):
                continue                                                  # misure incompatibili: salto il confronto
            mm, k = compare_back(f['sig'], b['sig'])
            if mm >= 1e8: continue
            shape[i, j] = mm; ks[i, j] = k; perk[(i, j)] = dict(LAST_COMPARE)
            dE = 0.0; dpos = 0.0
            if f['sig'].get('tone') is not None and b['sig'].get('tone') is not None:
                tf, tb = np.array(f['sig']['tone']), np.array(b['sig']['tone'])
                dE = float(np.linalg.norm((tf - tb) * [0.5, 1, 1])); dEm[i, j] = dE   # tono della carta (peso basso)
            if f.get('pos') is not None and b.get('pos') is not None:
                fx, fy = f['pos']; bx, by = b['pos']; W, H = BED_W_IN * 25.4, BED_H_IN * 25.4
                dpos = min(np.hypot(W - fx - bx, fy - by), np.hypot(fx - bx, H - fy - by))  # girata di lato o dall'alto
            cost[i, j] = mm + 0.004 * dE + 0.002 * dpos + f.get('penalty', 0.0)
    # assegnazione ottimale (gruppi piccoli: ricerca esatta; grandi: avida)
    import itertools
    pairs = {}
    if nB <= 8 and nF <= 9:
        # Permuto il lato piu' numeroso, cosi' anche l'ultimo retro puo' trovare il suo fronte.
        matrix = cost.T if nB > nF else cost
        rows, cols = matrix.shape
        bestp = min(itertools.permutations(range(cols), rows),
                    key=lambda perm: sum(matrix[i, j] for i, j in enumerate(perm)))
        pairs = {i: j for j, i in enumerate(bestp)} if nB > nF else dict(enumerate(bestp))
    else:
        used_b, used_f = set(), set()
        for idx in np.argsort(cost, axis=None):
            i, j = divmod(int(idx), nF)
            if i in used_b or j in used_f or cost[i, j] >= 1e8: continue
            pairs[i] = j; used_b.add(i); used_f.add(j)
    # Stampe con lo stesso identico taglio (contorno uguale entro 0,15 mm): il contorno non basta, decide il COLORE della
    # carta vicino al bordo (davanti e dietro e' lo stesso foglio, ingiallito allo stesso modo). Solo negli spareggi:
    # misurato sui retro veri, il colore da solo sbaglia spesso; come spareggio aggiunge risposte giuste senza errori sicuri.
    tone_ok = set()
    for i in range(nB):
        j = pairs.get(i)
        if j is None or np.isnan(dEm[i, j]): continue
        for jj in range(nF):
            if jj == j or np.isnan(dEm[i, jj]) or abs(shape[i, jj] - shape[i, j]) >= TIE_MM or shape[i, jj] > 0.30: continue
            i2 = next((bb for bb, ff in pairs.items() if ff == jj), None)
            if i2 is None:
                if dEm[i, jj] + TONE_GAP <= dEm[i, j]: pairs[i] = jj; j = jj
                continue
            if np.isnan(dEm[i2, j]) or np.isnan(dEm[i2, jj]) or abs(shape[i2, j] - shape[i2, jj]) >= TIE_MM: continue
            keep = dEm[i, j] + dEm[i2, jj]; swap = dEm[i, jj] + dEm[i2, j]
            if swap + TONE_GAP <= keep:
                pairs[i], pairs[i2] = jj, j; j = jj
            if abs(swap - keep) >= 2 * TONE_GAP: tone_ok.update((i, i2))
    out = []
    for i in range(nB):
        j = pairs.get(i)
        if j is None or cost[i, j] >= 1e8:
            out.append((None, None, 0, False)); continue
        others = [shape[i, jj] for jj in range(nF) if jj != j]
        second = min(others) if others else 9.0
        # affidabile: contorno quasi identico e nettamente migliore di qualsiasi altra stampa
        ok = shape[i, j] <= 0.30 and (second >= 2.5 * shape[i, j] or second - shape[i, j] >= 0.15)
        if not ok and i in tone_ok and shape[i, j] <= 0.30: ok = True
        out.append((j, float(shape[i, j]), int(ks[i, j]), bool(ok)))
    return fix_flip_orientation(out, fronts, perk)


FLIP_MARGIN_MM = 0.05


def fix_flip_orientation(out, fronts, perk):
    """Verso del retro quando il contorno NON lo dice (CS_0325, 8/11/2026). Una carta col bordo dritto e' un
    rettangolo: girata di 180 gradi ha lo stesso contorno, e il confronto sceglieva a caso (0,2521 contro 0,2520 mm):
    il retro poteva finire capovolto. Il modo in cui si gira la carta sul vetro (di lato come la pagina di un libro,
    oppure dall'alto) lo dicono le altre carte della stessa passata col contorno sicuro; se non ce ne sono,
    'pagina di un libro'. Il 'giro sul vetro' e' (k_retro + k_fronte) mod 4: 0 = di lato, 2 = dall'alto."""
    def flip(j, k):
        kf = fronts[j].get('k')
        return None if kf is None else (k + int(kf)) % 4
    votes = []
    for i, (j, mm, k, ok) in enumerate(out):
        if j is None: continue
        d = perk.get((i, j), {})
        alt = d.get((k + 2) % 4)
        if alt is None or alt - mm >= FLIP_MARGIN_MM:
            g = flip(j, k)
            if g is not None: votes.append(g)
    habit = max(set(votes), key=votes.count) if votes else 0
    res = []
    for i, (j, mm, k, ok) in enumerate(out):
        if j is not None:
            d = perk.get((i, j), {})
            alt = d.get((k + 2) % 4)
            if alt is not None and alt - mm < FLIP_MARGIN_MM and fronts[j].get('k') is not None:
                k2 = (k + 2) % 4
                if flip(j, k) != habit and flip(j, k2) == habit:
                    k = k2; mm = min(mm, alt)
                LAST_FLIP[i] = dict(ambiguous=True, habit=habit, votes=len(votes))
        res.append((j, mm, k, ok))
    return res


LAST_FLIP = {}



# ================================================================== (4.24) LABORATORIO DI SCONTORNO
# Quando lo scontorno di UNA foto non va bene, si rifa' con regolazioni valide solo per lei (salvate a parte, riusate da
# RECUT). Senza regolazioni il motore fa esattamente quello di sempre. Le regolazioni:
#   tipo      'auto' | una ricetta di TIPI_FORZABILI | 'manuale' (rettangolo messo a mano sulla grezza)
#   fondo     'auto' | 'bianco' | 'nero' | [L, a, b] (colore preso col contagocce, Lab 0-255 di OpenCV)
#   sens      0..100 (50 = di serie): quanto deve staccarsi la carta dal fondo per contare
#   fasi      {'bolla','lati','vettore','finale','pulisci','carta','coperchio': bool}  (le fasi del motore, tutte accese di serie)
#   margine   mm (+ allarga, - stringe) tutto il contorno
#   lati      {'t','b','l','r': mm}  sposta un lato (+ fuori, - dentro)
#   piena     True: il rettangolo pieno dentro la foto (niente angoli arrotondati ne' strisce)
#   rett      [cx, cy, w, h, gradi] sulla grezza in pixel (solo tipo 'manuale')
#   quadro    [cx, cy, w, h, gradi] sulla grezza in pixel: (4.65) il RIQUADRO di selezione, mosso a mano. SCN taglia
#             quello che c'e' dentro, sul bordo vero della carta (anche col fondo dello stesso colore della carta)
TUNE_FASI = {'bolla': 'LEVEL', 'lati': 'RECT_MODEL', 'vettore': 'VECTOR_EDGE', 'finale': 'FINAL_EDGE',
             'pulisci': 'CLEAN_SIDES', 'carta': 'KEEP_PAPER', 'coperchio': 'LID_TRIM'}
TUNE_DEFAULT = {'tipo': 'auto', 'fondo': 'auto', 'sens': 50, 'fasi': {k: True for k in TUNE_FASI},
                'margine': 0.0, 'lati': {'t': 0.0, 'b': 0.0, 'l': 0.0, 'r': 0.0}, 'piena': False, 'rett': None, 'ruota': 0.0, 'tocchi': [],
                'liscio': 50, 'quadro': None}
_TUNE_LOCK = __import__('threading').RLock()


def tune_clean(t):
    """regolazioni ricevute (anche parziali o sporche) -> regolazioni valide, complete"""
    t = dict(t or {}); o = json.loads(json.dumps(TUNE_DEFAULT))
    tp = t.get('tipo'); o['tipo'] = tp if tp in ('auto', 'manuale') + TIPI_FORZABILI else 'auto'
    f = t.get('fondo')
    if f in ('auto', 'bianco', 'nero'): o['fondo'] = f
    elif isinstance(f, (list, tuple)) and len(f) == 3:
        try: o['fondo'] = [float(np.clip(float(x), 0, 255)) for x in f]
        except Exception: pass
    try: o['sens'] = float(np.clip(float(t.get('sens', 50)), 0, 100))
    except Exception: pass
    try: o['liscio'] = float(np.clip(float(t.get('liscio', 50)), 0, 100))
    except Exception: pass
    for k in TUNE_FASI:
        if isinstance(t.get('fasi'), dict) and k in t['fasi']: o['fasi'][k] = bool(t['fasi'][k])
    try: o['margine'] = float(np.clip(float(t.get('margine', 0)), -5, 5))
    except Exception: pass
    if isinstance(t.get('lati'), dict):
        for k in 'tblr':
            try: o['lati'][k] = float(np.clip(float(t['lati'].get(k, 0)), -15, 15))
            except Exception: pass
    o['piena'] = bool(t.get('piena'))
    try: o['ruota'] = round(float(np.clip(float(t.get('ruota', 0) or 0), -10, 10)), 2)
    except Exception: pass
    # (4.28) tocchi del pennello: [{'m': +1 aggiungi / -1 togli, 'r': raggio mm, 'p': [[x mm, y mm] sulla grezza], 'e': esatto}]
    tc = []
    for k_ in (t.get('tocchi') or [])[:300]:
        try:
            pts = [[round(float(a), 2), round(float(b), 2)] for a, b in (k_.get('p') or [])[:800]]
            if not pts: continue
            mv_ = float(k_.get('m', 1))
            mi_ = int(mv_) if mv_ in (2, 3) else (1 if mv_ > 0 else (0 if mv_ == 0 else -1))     # (4.88) 2 calamita, 3 zona
            d_ = {'m': mi_, 'r': round(float(np.clip(float(k_.get('r', 2)), 0.2, 30)), 2), 'p': pts, 'e': bool(k_.get('e'))}
            if mi_ == 3:
                if len(pts) < 2: continue
                d_['p'] = pts[:2]; d_['h'] = k_.get('h') if k_.get('h') in ('ombra', 'sollevato', 'bianco', 'scuro') else 'auto'
            if k_.get('off'): d_['off'] = True                                 # (4.88) spento nella cronologia
            f_ = float(k_.get('f', 1) if k_.get('f') is not None else 1); s_ = float(k_.get('s', 0) or 0)
            if f_ < 0.995: d_['f'] = round(float(np.clip(f_, 0.1, 1)), 2)         # (4.69) intensita': quanto si allarga il pennello
            tc.append(d_)
        except Exception:
            continue
    o['tocchi'] = tc
    # (4.88) lati su una retta, angoli uno per uno, campioni del contagocce (mm sulla grezza)
    li = {}
    if isinstance(t.get('linee'), dict):
        for k in SIDE_NAMES:
            v = t['linee'].get(k)
            try:
                if v and len(v) == 4: li[k] = [round(float(x), 2) for x in v]
            except Exception: pass
    if li: o['linee'] = li
    an = {}
    if isinstance(t.get('angoli'), dict):
        for k in CORNER_NAMES:
            v = t['angoli'].get(k) or {}
            m_ = v.get('m') if isinstance(v, dict) else None
            if m_ in ('vivo', 'tondo'):
                try: an[k] = {'m': m_, 'r': round(float(np.clip(float(v.get('r', 0) or 0), 0, 15)), 2) if m_ == 'tondo' else 0.0}
                except Exception: pass
    if an: o['angoli'] = an
    ca = {}
    if isinstance(t.get('campioni'), dict):
        for k in ('carta', 'coperchio', 'ombra'):
            v = t['campioni'].get(k)
            try:
                if v and len(v) == 2: ca[k] = [round(float(v[0]), 2), round(float(v[1]), 2)]
            except Exception: pass
    if ca: o['campioni'] = ca
    r = t.get('rett')
    if o['tipo'] == 'manuale' and isinstance(r, (list, tuple)) and len(r) == 5:
        try: o['rett'] = [float(x) for x in r]
        except Exception: pass
    q = t.get('quadro')
    if o['tipo'] != 'manuale' and isinstance(q, (list, tuple)) and len(q) == 5:
        try:
            q = [float(x) for x in q]
            if q[2] >= 8 and q[3] >= 8 and all(math.isfinite(x) for x in q): o['quadro'] = [round(x, 2) for x in q]
        except Exception: pass
    return o


def tune_is_default(t):
    return tune_clean(t) == tune_clean(None)


def _tune_bg(img, fondo):
    """(bg_lab, contrasto) chiesti dal laboratorio, o None = decide il motore"""
    if fondo == 'auto': return None
    if fondo == 'bianco':
        bg, _ = background_model(img)
        if bg[0] < 150: bg = np.float32([240, 128, 128])
        return np.float32(bg), False
    if fondo == 'nero': return np.float32([20, 128, 128]), True
    lab = np.float32(fondo)
    return lab, bool(lab[0] < 150 or abs(lab[1] - 128) > 12 or abs(lab[2] - 128) > 12)


def _rewarp(img, tr, shape, pad):
    """la tela del taglio allargata di pad px per lato, ricavata di nuovo dalla grezza -> (tela, tr nuovo)"""
    H = np.asarray(tr[0], np.float64)
    if H.shape == (2, 3): H = np.vstack([H, [0, 0, 1]])
    tr2 = (tr[0], tr[1] - pad, tr[2] - pad)
    T = np.array([[1, 0, tr2[1]], [0, 1, tr2[2]], [0, 0, 1]], np.float64)
    h, w = shape[0] + 2 * pad, shape[1] + 2 * pad
    out = cv2.warpPerspective(img, H @ T, (w, h), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    return out, tr2


def _raw_mask(img_shape, tr, shape):
    """(4.25) dove la tela del taglio sta DENTRO la grezza (255) e dove ne esce (0): fuori dalla scansione non c'e' foto"""
    inv = np.linalg.inv(_canvas_H(tr)); h, w = img_shape[:2]
    c = np.float64([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]]).reshape(-1, 1, 2)
    p = cv2.perspectiveTransform(c, inv).reshape(-1, 2)
    m = np.zeros(shape[:2], np.uint8); cv2.fillConvexPoly(m, np.round(p).astype(np.int32), 255)
    return m


def _manual_cut(img, rett):
    """rettangolo messo a mano sulla grezza [cx, cy, w, h, gradi] -> (foto dritta, alpha pieno, angolo, tr)"""
    cx, cy, w, h, ang = rett
    w = max(8.0, w); h = max(8.0, h)
    a = math.radians(ang); c, s_ = math.cos(a), math.sin(a)
    # pixel (u, v) della foto dritta -> grezza: centro + R * (u - w/2, v - h/2)
    M = np.array([[c, -s_, cx - c * w / 2 + s_ * h / 2], [s_, c, cy - s_ * w / 2 - c * h / 2], [0, 0, 1]], np.float64)
    W_, H_ = int(round(w)), int(round(h))
    out = cv2.warpPerspective(img, M, (W_, H_), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    al = np.full((H_, W_), 255, np.uint8)
    return out, al, float(ang), (M[:2], 0, 0)


def _frame_cut(img, dpi, rq, liscio=50, bg_lab=None):
    """(4.65) IL RIQUADRO DI SELEZIONE del laboratorio: [cx, cy, w, h, gradi] sulla grezza. Fuori e' fondo di sicuro,
    dentro c'e' la foto: GrabCut (segmentazione a grafo sui colori) la separa dal fondo anche quando carta e coperchio
    sono quasi dello stesso colore (retro crema su coperchio bianco: il motore normale non ci riesce). Prima in piccolo
    su tutto il riquadro, poi a piena risoluzione solo in una striscia attorno al bordo trovato: il bordo resta quello
    vero, denti compresi, niente inventato. Si raddrizza sul rettangolo minimo della carta trovata.
    -> (foto dritta, alpha, angolo, tr, dettaglio)"""
    cx, cy, w, h, ang = rq
    H0, W0 = img.shape[:2]; mm = dpi / 25.4
    g8 = img if img.dtype == np.uint8 else (img >> 8).astype(np.uint8)
    if g8.ndim == 2: g8 = cv2.cvtColor(g8, cv2.COLOR_GRAY2BGR)
    a = math.radians(ang); c, s_ = math.cos(a), math.sin(a)
    P = np.float64([[cx + u * c - v * s_, cy + u * s_ + v * c] for u, v in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))])
    m = int(4 * mm) + 4                                           # un po' di fondo vero attorno, per imparare il suo colore
    x0, y0 = max(0, int(P[:, 0].min()) - m), max(0, int(P[:, 1].min()) - m)
    x1, y1 = min(W0, int(math.ceil(P[:, 0].max())) + m), min(H0, int(math.ceil(P[:, 1].max())) + m)
    if x1 - x0 < 16 or y1 - y0 < 16: raise RuntimeError('frame outside the scan')
    crop = np.ascontiguousarray(g8[y0:y1, x0:x1]); Pc = P - [x0, y0]
    inside = np.zeros(crop.shape[:2], np.uint8); cv2.fillConvexPoly(inside, np.round(Pc).astype(np.int32), 1)
    # il colore del fondo (quello misurato sulla grezza; se manca, la cornice esterna del ritaglio). Fuori dal riquadro
    # tutto diventa fondo: dove il riquadro taglia dentro la carta, il taglio passa sul riquadro, netto
    if bg_lab is not None and np.size(bg_lab) == 3:
        bed = np.float32(bg_lab).reshape(3)
    else:
        e_ = max(2, int(0.01 * max(crop.shape[:2])))
        lab0 = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)
        ring = np.concatenate([lab0[:e_].reshape(-1, 3), lab0[-e_:].reshape(-1, 3), lab0[:, :e_].reshape(-1, 3), lab0[:, -e_:].reshape(-1, 3)])
        bed = np.median(ring.astype(np.float32), 0)
    bed_bgr = cv2.cvtColor(np.uint8([[np.clip(bed, 0, 255)]]), cv2.COLOR_LAB2BGR)[0, 0]
    crop = crop.copy(); crop[inside == 0] = bed_bgr
    # 1. in piccolo (lato lungo ~720 px): tutto il riquadro e' "forse foto", fuori "fondo"
    f = min(1.0, 720.0 / max(crop.shape[:2]))
    sm = cv2.resize(crop, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else crop
    ms = np.full(sm.shape[:2], cv2.GC_BGD, np.uint8)
    cv2.fillConvexPoly(ms, np.round(Pc * f).astype(np.int32), cv2.GC_PR_FGD)
    if not (ms == cv2.GC_BGD).any(): ms[0, :] = ms[-1, :] = ms[:, 0] = ms[:, -1] = cv2.GC_BGD
    # dentro il riquadro, il fondo che tocca il bordo e ha il colore del fondo parte come "forse fondo": un riquadro largo
    # (anche tutta la grezza) non fa prendere il coperchio per foto. Il colore del fondo: fuori dal riquadro, se c'e'
    # abbastanza; se no la cornice esterna della grezza
    lab = cv2.GaussianBlur(cv2.cvtColor(sm, cv2.COLOR_BGR2LAB).astype(np.float32), (0, 0), 1.0)
    dist = np.sqrt(((lab - bed) ** 2).sum(-1))
    ins_s = cv2.resize(inside, (sm.shape[1], sm.shape[0]), interpolation=cv2.INTER_NEAREST) > 0
    e_ = max(2, int(0.02 * max(sm.shape[:2])))
    rb = cv2.dilate(ins_s.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    band_in = ins_s & ~(cv2.erode(ins_s.astype(np.uint8), np.ones((2 * e_ + 1, 2 * e_ + 1), np.uint8)) > 0)
    spread = float(np.percentile(dist[band_in], 30)) if band_in.any() else 2.0
    simile = (dist < max(1.2, min(2.5, 1.4 * spread))).astype(np.uint8)
    simile[~ins_s] = 1                                            # fuori e' fondo (dipinto): il fondo vero vi si attacca
    n_, lb_ = cv2.connectedComponents(simile, connectivity=8)
    bordo = np.unique(np.concatenate([lb_[0], lb_[-1], lb_[:, 0], lb_[:, -1]]))
    tocca = np.isin(lb_, bordo[bordo > 0]) & (simile > 0) & ins_s
    ms[(ms == cv2.GC_PR_FGD) & tocca] = cv2.GC_PR_BGD
    bgm = np.zeros((1, 65), np.float64); fgm = np.zeros((1, 65), np.float64)
    cv2.setRNGSeed(12345)                                         # stesso riquadro, stesso taglio
    cv2.grabCut(sm, ms, None, bgm, fgm, 5, cv2.GC_INIT_WITH_MASK)
    fg = ((ms == cv2.GC_FGD) | (ms == cv2.GC_PR_FGD)).astype(np.uint8)
    fg = _largest_filled(fg)
    if fg.sum() < 64: raise RuntimeError('no print inside the frame')
    # 2. a piena risoluzione (al massimo 600 dpi), solo nella striscia attorno al bordo
    f2 = min(1.0, 600.0 / dpi); big = crop if f2 >= 1 else cv2.resize(crop, None, fx=f2, fy=f2, interpolation=cv2.INTER_AREA)
    ins2 = inside if f2 >= 1 else cv2.resize(inside, (big.shape[1], big.shape[0]), interpolation=cv2.INTER_NEAREST)
    up = cv2.resize(fg * 255, (big.shape[1], big.shape[0]), interpolation=cv2.INTER_LINEAR) > 127
    band = max(3, int(round(1.2 * mm * f2)))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * band + 1, 2 * band + 1))
    sure_f = cv2.erode(up.astype(np.uint8), k) > 0; maybe = cv2.dilate(up.astype(np.uint8), k) > 0
    M2 = np.full(big.shape[:2], cv2.GC_BGD, np.uint8)
    M2[maybe] = cv2.GC_PR_BGD; M2[up] = cv2.GC_PR_FGD; M2[sure_f] = cv2.GC_FGD; M2[ins2 == 0] = cv2.GC_BGD
    ys, xs = np.where(maybe)
    if len(ys):                                                   # GrabCut solo attorno alla striscia (e' il lavoro lento)
        by0, by1 = max(0, ys.min() - band), min(big.shape[0], ys.max() + band + 1)
        bx0, bx1 = max(0, xs.min() - band), min(big.shape[1], xs.max() + band + 1)
        sub = np.ascontiguousarray(M2[by0:by1, bx0:bx1])
        if (sub == cv2.GC_BGD).any() and ((sub == cv2.GC_FGD) | (sub == cv2.GC_PR_FGD)).any():
            bgm = np.zeros((1, 65), np.float64); fgm = np.zeros((1, 65), np.float64)
            cv2.setRNGSeed(12345)
            cv2.grabCut(np.ascontiguousarray(big[by0:by1, bx0:bx1]), sub, None, bgm, fgm, 2, cv2.GC_INIT_WITH_MASK)
            M2[by0:by1, bx0:bx1] = sub
    fin = ((M2 == cv2.GC_FGD) | (M2 == cv2.GC_PR_FGD)).astype(np.uint8)
    fin = _largest_filled(fin)
    # 3. bordo: niente pixel a scalino, i denti veri restano (liscio 50 = 0.12 mm, 0 = 0.03 mm, 100 = 0.4 mm)
    lv = float(liscio if liscio is not None else 50)
    sig_mm = 0.03 + (0.09 * lv / 50.0 if lv <= 50 else 0.12 + 0.28 * (lv - 50) / 50.0)
    sig = max(0.6, sig_mm * mm * f2)
    soft = cv2.GaussianBlur(fin.astype(np.float32), (0, 0), sig)
    fin = (soft > 0.5).astype(np.uint8)
    if f2 < 1: fin = (cv2.resize(fin * 255, (crop.shape[1], crop.shape[0]), interpolation=cv2.INTER_LINEAR) > 127).astype(np.uint8)
    pts = cv2.findNonZero(fin)
    if pts is None: raise RuntimeError('no print inside the frame')
    (rx, ry), (rw, rh), ra = cv2.minAreaRect(pts)
    if ra > 45: ra -= 90; rw, rh = rh, rw                          # il giro piu' piccolo che la mette dritta
    elif ra < -45: ra += 90; rw, rh = rh, rw
    pad = 2
    W_, H_ = int(math.ceil(rw)) + 2 * pad, int(math.ceil(rh)) + 2 * pad
    ar = math.radians(ra); c2, s2 = math.cos(ar), math.sin(ar)
    gx, gy = rx + x0, ry + y0
    M = np.array([[c2, -s2, gx - c2 * W_ / 2 + s2 * H_ / 2], [s2, c2, gy - s2 * W_ / 2 - c2 * H_ / 2], [0, 0, 1]], np.float64)
    out = cv2.warpPerspective(img, M, (W_, H_), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    Mc = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], np.float64) @ M
    al = cv2.warpPerspective(fin.astype(np.float32) * 255, Mc, (W_, H_), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                             borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    al = np.clip(al, 0, 255).astype(np.uint8)
    return out, al, float(ra), (M[:2], 0, 0), 'paper found inside the frame, straightened %.1f°' % ra


def _largest_filled(m):
    """il pezzo piu' grande, con i buchi chiusi (una stampa e' tutta piena)"""
    n, lab, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), 8)
    if n <= 1: return np.zeros_like(m, np.uint8)
    i = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA])); one = (lab == i).astype(np.uint8)
    cs, _ = cv2.findContours(one, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = np.zeros_like(one); cv2.drawContours(out, cs, -1, 1, -1)
    return out


def tune_scaled(t, f):
    """(4.25) le stesse regolazioni per la grezza rimpicciolita di f (la BOZZA del laboratorio): cambia solo il rettangolo
    messo a mano, che e' in pixel; tutto il resto e' in millimetri o non ha misura"""
    t = tune_clean(t)
    if t['rett']: t['rett'] = [t['rett'][0] * f, t['rett'][1] * f, t['rett'][2] * f, t['rett'][3] * f, t['rett'][4]]
    if t['quadro']: t['quadro'] = [t['quadro'][0] * f, t['quadro'][1] * f, t['quadro'][2] * f, t['quadro'][3] * f, t['quadro'][4]]
    return t


def tr_sides(tr):
    """(4.25) da che parte della GREZZA guarda ogni lato della tela del taglio: {'t': 'alto'|'basso'|'sinistra'|'destra', ...}.
    Serve al laboratorio: "sposta il lato in alto" deve muovere il lato che sulla grezza si vede in alto."""
    out = {'t': 'alto', 'b': 'basso', 'l': 'sinistra', 'r': 'destra'}
    try:
        H = np.asarray(tr[0], np.float64)
        A = H[:2, :2]
        for k, (dx, dy) in {'t': (0, -1), 'b': (0, 1), 'l': (-1, 0), 'r': (1, 0)}.items():
            vx, vy = A @ np.float64([dx, dy])
            out[k] = ('destra' if vx > 0 else 'sinistra') if abs(vx) >= abs(vy) else ('basso' if vy > 0 else 'alto')
    except Exception:
        pass
    return out


def tune_engine_key(t):
    """le regolazioni che chiedono di rifare il motore (le altre si applicano al taglio gia' fatto, in un attimo)"""
    t = tune_clean(t)
    return json.dumps([t['tipo'], t['fondo'], t['sens'], t['fasi'], t['rett'] if t['tipo'] == 'manuale' else None, t.get('liscio', 50),
                       t.get('quadro')], sort_keys=True)


def cut_engine(img, dpi, prior=None, bg_lab=None, contrast=None, tune=None, bozza=False):
    """la parte lenta: il motore con tipo, fondo, sensibilita' e fasi chiesti -> (foto, alpha, angolo, LAST_CUT).
    (4.25) bozza=True: img e' la grezza rimpicciolita dell'anteprima del laboratorio; la rifinitura dei lati (che di
    serie lavora solo tra 400 e 800 dpi) si prova anche a questi dpi, cosi' la bozza fa gli stessi passi del taglio vero."""
    t = tune_clean(tune)
    with _TUNE_LOCK:
        if t['tipo'] == 'manuale' and t['rett']:
            LAST_CUT.clear()
            g, al, ang, tr = _manual_cut(img, t['rett'])
            LAST_CUT.update(mode='manuale', _tr=tr, tipo={'codice': 'rettangolo', 'come': 'messo a mano'})
        elif t['quadro']:
            LAST_CUT.clear()
            g, al, ang, tr, det = _frame_cut(img, dpi, t['quadro'], t.get('liscio', 50), bg_lab)
            LAST_CUT.update(mode='riquadro', _tr=tr, tipo={'codice': 'riquadro', 'come': 'dentro il riquadro', 'dettaglio': det})
        else:
            glob_ = globals(); saved = {v: glob_[v] for v in TUNE_FASI.values()}; saved_s = glob_['SENS']
            saved['LISCIO'] = glob_['LISCIO']
            glob_['LISCIO'] = None if abs(float(t.get('liscio', 50)) - 50.0) < 0.5 else float(t['liscio'])
            saved['VECTOR_DPI'] = glob_['VECTOR_DPI']
            saved['CUTAT_MEMO'] = glob_['CUTAT_MEMO']; glob_['CUTAT_MEMO'] = MEMO_OK    # (4.86) solo negli aiutanti del laboratorio
            try:
                if bozza and dpi < VECTOR_DPI[0]: glob_['VECTOR_DPI'] = (min(float(dpi), VECTOR_DPI[0]) - 1.0, VECTOR_DPI[1])
                for k, v in TUNE_FASI.items(): glob_[v] = bool(t['fasi'][k])
                glob_['SENS'] = float(2.0 ** ((50.0 - t['sens']) / 25.0))
                fb = _tune_bg(img, t['fondo'])
                if fb is not None: bg_lab, contrast = fb
                tp = t['tipo'] if t['tipo'] in TIPI_FORZABILI else None
                g, al, ang = straighten_and_cut(img, dpi, prior, bg_lab, contrast, tipo=tp)
            finally:
                glob_.update(saved); glob_['SENS'] = saved_s
        return g, al, ang, dict(LAST_CUT)


def cut_post(img, dpi, base, tune=None):
    """la parte veloce, sul taglio del motore: margine, lati, rettangolo pieno -> (foto, alpha, angolo, tr, fatto)"""
    t = tune_clean(tune)
    g, al, ang, lc = base
    tr = lc.get('_tr'); fatto = []
    mm = dpi / 25.4
    if g is None: return g, al, ang, tr, fatto
    grow = max(0.0, t['margine']) + max([0.0] + [max(0.0, v) for v in t['lati'].values()])
    if grow > 0 and tr is not None:
        pad = int(math.ceil(grow * mm)) + 4
        g, tr = _rewarp(img, tr, g.shape, pad)
        al = cv2.copyMakeBorder(al, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    if t['margine']:
        r = int(round(abs(t['margine']) * mm))
        if r:
            k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
            al = cv2.dilate(al, k) if t['margine'] > 0 else cv2.erode(al, k)
            fatto.append('margine %+.1f mm' % t['margine'])
    for side, v in t['lati'].items():
        d = int(round(abs(v) * mm))
        if not d: continue
        # spostare un lato: la sagoma traslata verso quel lato (fuori: unione; dentro: intersezione)
        dy, dx = {'t': (-1, 0), 'b': (1, 0), 'l': (0, -1), 'r': (0, 1)}[side]
        if v < 0: dy, dx = -dy, -dx
        Msh = np.float32([[1, 0, dx * d], [0, 1, dy * d]])
        sh = cv2.warpAffine(al, Msh, (al.shape[1], al.shape[0]), flags=cv2.INTER_NEAREST, borderValue=0)
        al = np.maximum(al, sh) if v > 0 else np.minimum(al, sh)
        fatto.append('lato %s %+.1f mm' % ({'t': 'alto', 'b': 'basso', 'l': 'sinistra', 'r': 'destra'}[side], v))
    if grow > 0 and tr is not None:
        # allargando (margine, un lato) il taglio non esce dalla scansione: oltre il bordo non ci sono pixel veri
        ins = _raw_mask(img.shape, tr, al.shape)
        if ((al > 127) & (ins == 0)).any(): al = np.minimum(al, ins); fatto.append('fino al bordo della scansione')
    if t['piena']:
        fr = full_rect(g, al, dpi, force=True)
        if fr is not None:
            y0, y1, x0, x1 = fr[:4]; m2 = np.zeros_like(al); m2[y0:y1, x0:x1] = 255; al = np.minimum(al, m2)
            fatto.append('rettangolo pieno')
    if grow > 0 or t['margine'] or any(t['lati'].values()) or t['piena']:
        ys, xs = np.where(al > 0)
        if len(ys):
            y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
            g, al = np.ascontiguousarray(g[y0:y1, x0:x1]), np.ascontiguousarray(al[y0:y1, x0:x1])
            if tr is not None: tr = (tr[0], tr[1] + x0, tr[2] + y0)
    if NO_STEPS and str((lc.get('tipo') or {}).get('codice', '')).startswith('dritta'):
        try:
            a4 = _no_steps(al, dpi, {})
            if a4 is not None: al = a4
        except Exception as e:
            fatto.append('scalini: errore %s' % e)
    if t.get('linee') and tr is not None:                      # (4.88) lati su una retta
        try: g, al, tr = _apply_lines(img, dpi, g, al, tr, t['linee'], fatto)
        except Exception as e: fatto.append('lati: errore %s' % e)
        ys, xs = np.where(al > 0)
        if len(ys):
            y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
            g, al = np.ascontiguousarray(g[y0:y1, x0:x1]), np.ascontiguousarray(al[y0:y1, x0:x1])
            tr = (tr[0], tr[1] + x0, tr[2] + y0)
    if t['tocchi'] and tr is not None:
        try:
            g, al, tr, n_ = _tocchi(img, dpi, g, al, tr, t['tocchi'], t.get('campioni'))
            if n_: fatto.append('%d tocchi di pennello' % n_)
        except Exception as e:
            fatto.append('pennello: errore %s' % e)
    if t.get('angoli') and tr is not None:                     # (4.88) angoli uno per uno, per ultimi
        try: g, al, tr = _apply_corners(img, dpi, g, al, tr, t['angoli'], fatto)
        except Exception as e: fatto.append('angoli: errore %s' % e)
        ys, xs = np.where(al > 0)
        if len(ys):
            y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
            g, al = np.ascontiguousarray(g[y0:y1, x0:x1]), np.ascontiguousarray(al[y0:y1, x0:x1])
            tr = (tr[0], tr[1] + x0, tr[2] + y0)
    if t['ruota']:
        if tr is not None: g, al, tr = _ruota_fine(img, g, al, tr, t['ruota'])
        else: g, al, _ = _ruota_fine(g, g, al, (np.eye(3), 0.0, 0.0), t['ruota'])     # senza il legame con la grezza: si gira la foto
        ang = ang + t['ruota']; fatto.append('ruotata %+.1f gradi' % t['ruota'])
    return g, al, ang, tr, fatto


def _bordo_vettoriale(al, toccato, smussa, mm):
    """(4.80) IL BORDO COME UN TRACCIATO VETTORIALE dove il pennello e' passato. Il pennello lavorava a pixel (GrabCut su
    una versione ridotta, rimessa in grande): restavano gli scalini, impossibili da ripulire a mano. Qui il contorno della
    sagoma si legge punto per punto, si liscia lungo il bordo (come una curva, non sfocando l'immagine: il taglio resta
    netto) e si ridisegna antialiasato al sedicesimo di pixel. Solo dove i tocchi hanno cambiato il bordo (toccato) e,
    piu' forte, dove si e' passato il pennello che smussa (smussa, 0-1): il bordo trovato dal motore altrove non si tocca."""
    B = (al > 127).astype(np.uint8)
    cs, hier = cv2.findContours(B, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if not cs or hier is None: return al
    base_sg = max(1.2, 0.10 * mm)                            # toglie gli scalini, non cambia la forma (circa 0,1 mm)
    max_sg = max(base_sg, 0.9 * mm)                          # pennello che smussa al massimo
    H_, W_ = al.shape[:2]
    out_f = np.zeros((H_, W_), np.uint8); out_h = np.zeros((H_, W_), np.uint8)
    peso = np.zeros((H_, W_), np.float32)
    for k, c in enumerate(cs):
        p = c.reshape(-1, 2).astype(np.float64)
        if len(p) < 8: continue
        xi = np.clip(p[:, 0].astype(int), 0, W_ - 1); yi = np.clip(p[:, 1].astype(int), 0, H_ - 1)
        wt = np.maximum(toccato[yi, xi], np.where(smussa[yi, xi] > 0, 1.0, 0.0))
        if not wt.any(): continue
        wt = np.clip(_gs_closed(wt, 6.0) * 1.5, 0, 1)        # niente gradini dove finisce la zona toccata
        sg = base_sg + (max_sg - base_sg) * _gs_closed(smussa[yi, xi], 6.0)
        # liscio a piu' scale: per ogni punto la scala chiesta (interpolata tra due lisciature)
        p1 = np.stack([_gs_closed(p[:, 0], base_sg), _gs_closed(p[:, 1], base_sg)], 1)
        if (sg > base_sg + 0.01).any():
            p2 = np.stack([_gs_closed(p[:, 0], max_sg), _gs_closed(p[:, 1], max_sg)], 1)
            a_ = ((sg - base_sg) / (max_sg - base_sg))[:, None]; ps = p1 * (1 - a_) + p2 * a_
        else:
            ps = p1
        q = p * (1 - wt[:, None]) + ps * wt[:, None]
        poly = np.round(q * 16).astype(np.int32)
        dst = out_h if hier[0][k][3] >= 0 else out_f
        cv2.fillPoly(dst, [poly], 255, lineType=cv2.LINE_AA, shift=4)
        cv2.polylines(peso, [np.round(p).astype(np.int32)], True, 1.0, thickness=max(3, int(round(2 * max_sg + 4))))
    new = cv2.subtract(out_f, out_h)
    # solo vicino ai contorni ridisegnati (e dove pesano le zone toccate) si prende il bordo nuovo
    zona = (cv2.GaussianBlur(np.maximum(toccato, (smussa > 0).astype(np.float32)), (0, 0), 2.0) > 0.02) & (peso > 0)
    res = al.copy(); res[zona] = new[zona]
    return res


_TOC = []                  # (4.86) stati del pennello gia' calcolati: (chiave, tocchi fatti, taglio, toccato, smussa, n)
_TOC_LOCK = _thr.Lock()


def _reach_disc(st, k):
    """(4.91) come cv2.dilate(st, ellisse (2k+1)) > 0 ma in tempo lineare: distanza euclidea esatta dal tratto <= k.
    Per dischi piccoli resta la dilatazione di prima (identica); oltre, la distanza da' lo stesso disco a meno del
    pixel di bordo (il limite del pennello, non il taglio)."""
    if k <= 24:
        return cv2.dilate(st, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 2 + 1,) * 2)) > 0
    d = cv2.distanceTransform((st == 0).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return d <= k + 0.25


def _tocchi(img, dpi, g, al, tr, tocchi, campioni=None):
    """(4.28) PENNELLO DEL LABORATORIO, come la Selezione rapida di Photoshop. Ogni tocco (in mm sulla grezza, cosi' vale
    uguale sulla bozza e sul taglio pieno) dice 'qui e' carta' (+) o 'qui e' fondo' (-). Il taglio non prende la forma
    del pennello: GrabCut (segmentazione a grafo sui colori) parte dal tocco e si allarga fin dove cambia la materia,
    al massimo poco oltre il pennello. Tocco 'esatto': vale la pennellata cosi' com'e'.
    (4.69) INTENSITA' f (0.1-1): solo per il pennello che segue la carta, quanto puo' allargarsi oltre la pennellata
    (1 = come sempre, fino a due raggi; bassa = resta vicino a dove passi). Il bordo del taglio resta sempre netto: la
    sfumatura della 4.68 (bordi semitrasparenti) e' tolta, un 's' rimasto nei tocchi salvati non conta piu'.
    -> (foto, alfa, tr, tocchi applicati)"""
    mm = dpi / 25.4
    Hc = _canvas_H(tr); Hi = np.linalg.inv(Hc)
    def to_canvas(pts):
        p = np.float64(pts).reshape(-1, 1, 2) * mm
        return cv2.perspectiveTransform(p, Hi).reshape(-1, 2)
    tocchi = [k for k in tocchi if not k.get('off')]          # (4.88) spenti nella cronologia: come se non ci fossero
    def pts_of(k):
        if k['m'] == 3:                                        # zona: rettangolo sulla grezza dai due angoli
            (xa, ya), (xb, yb) = k['p'][:2]
            return [[xa, ya], [xb, ya], [xb, yb], [xa, yb]]
        return k['p']
    strokes = [(k['m'], max(1.0, k['r'] * mm), to_canvas(pts_of(k)), k['e']) for k in tocchi]
    fs_ = [(float(k.get('f', 1)), float(k.get('s', 0))) for k in tocchi]
    hs_ = [str(k.get('h', '')) for k in tocchi]
    samples = {}
    for k_, v_ in (campioni or {}).items():
        try:
            c_ = _sample_color(img, v_, dpi)
            if c_ is not None: samples[k_] = [float(x) for x in c_]
        except Exception: pass
    lid_c = _lid_color(img) if any(k['m'] == 3 for k in tocchi) else None
    # la tela si allarga se un '+' esce dal taglio attuale (fuori dalla grezza non si va: lo ferma _raw_mask)
    h, w = al.shape[:2]; need = 0
    for m_, r_, P, e_ in strokes:
        if m_ in (1, 2, 3):
            need = max(need, int(math.ceil(max(-P[:, 0].min(), -P[:, 1].min(), P[:, 0].max() - w, P[:, 1].max() - h, 0) + 3 * r_)))
    if need > 0:
        pad = need + 4
        g, tr = _rewarp(img, tr, g.shape, pad)
        al = cv2.copyMakeBorder(al, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        strokes = [(m_, r_, P + pad, e_) for m_, r_, P, e_ in strokes]
    al = al.copy(); H_, W_ = al.shape[:2]; n_ok = 0
    toccato = np.zeros((H_, W_), np.float32)               # (4.80) dove i tocchi hanno cambiato il bordo: li' si rende vettoriale
    smussa = np.zeros((H_, W_), np.float32)                # (4.80) dove si e' passato il pennello che smussa (forza 0-1)
    g8 = g if g.dtype == np.uint8 else (g >> 8).astype(np.uint8)
    if g8.ndim == 2: g8 = cv2.cvtColor(g8, cv2.COLOR_GRAY2BGR)
    # (4.86) SOLO IL TOCCO NUOVO. I tocchi si applicano uno dopo l'altro, ognuno sul taglio lasciato dai precedenti:
    # lo stato dopo i tocchi gia' fatti (taglio, zone toccate) si tiene da parte e un tocco nuovo parte da li'. Prima
    # ogni clic col pennello rifaceva tutti i tocchi da capo. Stesso risultato: si riparte solo se taglio, foto,
    # geometria e tocchi precedenti sono identici (anche il passo indietro: lo stato prima dell'ultimo tocco resta).
    ck = None; start = 0; sigs = []
    try:
        import hashlib
        def hh(*xs):
            h = hashlib.blake2b(digest_size=16)
            for x in xs:
                if isinstance(x, np.ndarray): h.update(np.ascontiguousarray(x).data); h.update(repr((x.shape, str(x.dtype))).encode())
                else: h.update(repr(x).encode())
            return h.hexdigest()
        sigs = [hh(float(m_), float(r_), np.asarray(P, np.float64), bool(e_), float(f_), float(s_), h_) for (m_, r_, P, e_), (f_, s_), h_ in zip(strokes, fs_, hs_)]
        trr = (np.asarray(tr[0], np.float64), float(tr[1]), float(tr[2]))
        ck = hh(al, g8, trr[0], trr[1:], float(dpi), int(need), repr(sorted(samples.items())), None if lid_c is None else np.float32(lid_c))
        best = None
        with _TOC_LOCK:
            for e in _TOC:
                if e[0] == ck and len(e[1]) <= len(sigs) and e[1] == sigs[:len(e[1])] and (best is None or len(e[1]) > len(best[1])): best = e
        if best is not None:
            al = best[2].copy(); toccato = best[3].astype(np.float32)
            smussa = best[4].copy() if best[4] is not None else np.zeros((H_, W_), np.float32)
            n_ok = best[5]; start = len(best[1])
    except Exception:
        ck = None; start = 0
    def keep_state(nst):
        if ck is None: return
        try:
            e = (ck, list(sigs[:nst]), al.copy(), (toccato > 0).astype(np.uint8), smussa.copy() if smussa.any() else None, n_ok)
            with _TOC_LOCK:
                _TOC[:] = [x for x in _TOC if not (x[0] == ck and x[1] == e[1])] + [e]
                del _TOC[:-4]
        except Exception:
            pass
    for i_t, ((m_, r_, P, e_), (f_, s_)) in enumerate(zip(strokes, fs_)):
        if i_t < start: continue
        if i_t == len(strokes) - 1 and i_t > start: keep_state(i_t)      # per il passo indietro
        if m_ == 3:                                            # (4.88) RIANALIZZA LA ZONA
            x0 = max(0, int(P[:, 0].min()) - 3); x1 = min(W_, int(P[:, 0].max()) + 4)
            y0 = max(0, int(P[:, 1].min()) - 3); y1 = min(H_, int(P[:, 1].max()) + 4)
            if x1 - x0 < 8 or y1 - y0 < 8: continue
            zm = np.zeros((y1 - y0, x1 - x0), np.uint8)
            cv2.fillPoly(zm, [np.round((P - [x0, y0]) * 16).astype(np.int32)], 1, lineType=cv2.LINE_8, shift=4)
            zmb = zm > 0
            res = _zone_recheck(g8[y0:y1, x0:x1], al[y0:y1, x0:x1], zmb, hs_[i_t], dpi, lid_c, samples)
            cov = (np.clip(cv2.GaussianBlur(res.astype(np.float32), (0, 0), 0.7) * 1.6, 0, 1) * 255).astype(np.uint8)
            w_ = al[y0:y1, x0:x1]; w_[zmb] = np.where(res[zmb], np.maximum(cov[zmb], 128), np.minimum(cov[zmb], 127))
            toccato[y0:y1, x0:x1] = np.maximum(toccato[y0:y1, x0:x1], cv2.dilate(zm, np.ones((5, 5), np.uint8)).astype(np.float32))
            n_ok += 1
            continue
        # tutto si fa in una finestra attorno alla pennellata (prima: tutta la foto, 3-4 s a tocco)
        m0 = int(max(6, 5 * r_))
        x0 = max(0, int(P[:, 0].min()) - m0); x1 = min(W_, int(P[:, 0].max()) + m0 + 1)
        y0 = max(0, int(P[:, 1].min()) - m0); y1 = min(H_, int(P[:, 1].max()) + m0 + 1)
        if x1 - x0 < 3 or y1 - y0 < 3: continue
        Pl = np.round(P - [x0, y0]).astype(np.int32)
        st = np.zeros((y1 - y0, x1 - x0), np.uint8)
        cv2.polylines(st, [Pl], False, 255, thickness=max(1, int(round(2 * r_))), lineType=cv2.LINE_8)
        for x, y in Pl: cv2.circle(st, (int(x), int(y)), int(round(r_)), 255, -1)
        if not st.any(): continue
        if m_ == 2:                                        # (4.88) CALAMITA: il bordo si riattacca al cambio vero dell'immagine
            band = st > 0
            res = _snap_stroke(g8[y0:y1, x0:x1], al[y0:y1, x0:x1], band)
            cov = (np.clip(cv2.GaussianBlur(res.astype(np.float32), (0, 0), 0.7) * 1.6, 0, 1) * 255).astype(np.uint8)
            w_ = al[y0:y1, x0:x1]; w_[band] = np.where(res[band], np.maximum(cov[band], 128), np.minimum(cov[band], 127))
            toccato[y0:y1, x0:x1] = np.maximum(toccato[y0:y1, x0:x1], cv2.dilate(band.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32))
            n_ok += 1
            continue
        if m_ == 0:                                        # (4.80) SMUSSA: niente carta in piu' o in meno, solo il bordo piu' liscio
            sm_ = cv2.GaussianBlur(st.astype(np.float32) / 255.0, (0, 0), max(1.0, 0.35 * r_)) * f_
            smussa[y0:y1, x0:x1] = np.maximum(smussa[y0:y1, x0:x1], np.clip(sm_ * 1.5, 0, f_)); n_ok += 1
            continue
        rr = 2 * r_ * (0.25 + 0.75 * f_) if f_ < 0.995 else 2 * r_          # (4.69) intensita': fin dove il pennello che segue la carta si allarga
        # (4.91) fin dove arriva: distanza dal tratto invece di una dilatazione con un disco enorme. Con un pennello da
        # 30 mm il disco era di ~1400 px e la sola dilatazione durava minuti (il laboratorio sembrava bloccato).
        reach = _reach_disc(st, int(rr))
        s_r = st > 0; a_r = al[y0:y1, x0:x1] > 127
        if e_:
            res = s_r
        else:
            roi = g8[y0:y1, x0:x1]
            sc = min(1.0, 340.0 / max(roi.shape[:2]))
            if sc < 1:
                rz = lambda a, f=cv2.INTER_NEAREST: cv2.resize(a, (max(2, int(a.shape[1] * sc)), max(2, int(a.shape[0] * sc))), interpolation=f)
                roi_s = rz(roi, cv2.INTER_AREA); a_s = rz(a_r.astype(np.uint8)) > 0; s_s = rz(s_r.astype(np.uint8)) > 0
            else:
                roi_s, a_s, s_s = roi, a_r, s_r
            gm = np.where(a_s, cv2.GC_PR_FGD, cv2.GC_PR_BGD).astype(np.uint8)
            if m_ > 0:
                gm[a_s] = cv2.GC_FGD; gm[s_s] = cv2.GC_FGD
                ring = np.zeros_like(a_s); ring[:2] = ring[-2:] = True; ring[:, :2] = ring[:, -2:] = True
                gm[ring & ~a_s & ~s_s] = cv2.GC_BGD
            else:
                gm[~a_s] = cv2.GC_BGD; gm[s_s] = cv2.GC_BGD
            try:
                if (gm == cv2.GC_BGD).any() and ((gm == cv2.GC_FGD) | (gm == cv2.GC_PR_FGD)).any():
                    bgm = np.zeros((1, 65), np.float64); fgm = np.zeros((1, 65), np.float64)
                    cv2.setRNGSeed(4321)                         # (4.68) stesso tocco, stesso taglio (prima cambiava di qualche pixel)
                    cv2.grabCut(np.ascontiguousarray(roi_s), gm, None, bgm, fgm, 3, cv2.GC_INIT_WITH_MASK)
                fg = (gm == cv2.GC_FGD) | (gm == cv2.GC_PR_FGD)
                if sc < 1: fg = cv2.resize(fg.astype(np.uint8), (x1 - x0, y1 - y0), interpolation=cv2.INTER_LINEAR) > 0
            except Exception:
                fg = (a_r | s_r) if m_ > 0 else (a_r & ~s_r)
            res = (fg & reach) | s_r if m_ > 0 else (~fg & reach) | s_r
        # bordo morbido di un pixel (come il resto del taglio): il taglio resta SEMPRE netto, niente bordi sfumati
        cov = np.clip(cv2.GaussianBlur(res.astype(np.float32), (0, 0), 0.7) * 1.6, 0, 1) * 255
        w_ = al[y0:y1, x0:x1]
        al[y0:y1, x0:x1] = np.maximum(w_, cov.astype(np.uint8)) if m_ > 0 else np.minimum(w_, (255 - cov).astype(np.uint8))
        toccato[y0:y1, x0:x1] = np.maximum(toccato[y0:y1, x0:x1], cv2.dilate(reach.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32))
        n_ok += 1
    if len(strokes) > start: keep_state(len(strokes))
    if toccato.any() or smussa.any():
        al = _bordo_vettoriale(al, toccato, smussa, mm)
    if need > 0:
        ins = _raw_mask(img.shape, tr, al.shape); al = np.minimum(al, ins)
    ys, xs = np.where(al > 0)
    if len(ys):
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        g, al = np.ascontiguousarray(g[y0:y1, x0:x1]), np.ascontiguousarray(al[y0:y1, x0:x1])
        tr = (tr[0], tr[1] + x0, tr[2] + y0)
    return g, al, tr, n_ok


def _ruota_fine(img, g, al, tr, gradi):
    """(4.27) rotazione fine chiesta nel laboratorio (gradi, + = senso orario sullo schermo). I pixel della foto si
    riprendono dalla grezza con UNA trasformazione (niente doppia interpolazione); il taglio gira con la foto."""
    h, w = al.shape[:2]
    th = math.radians(gradi); ca, sa = math.cos(th), math.sin(th)
    w2 = int(math.ceil(abs(w * ca) + abs(h * sa))); h2 = int(math.ceil(abs(w * sa) + abs(h * ca)))
    c = np.float64([w / 2.0, h / 2.0]); c2 = np.float64([w2 / 2.0, h2 / 2.0])
    Rt = np.float64([[ca, sa], [-sa, ca]])                     # trasposta della rotazione oraria: nuova -> vecchia
    A = np.eye(3); A[:2, :2] = Rt; A[:2, 2] = c - Rt @ c2      # tela nuova -> tela vecchia
    H = np.asarray(tr[0], np.float64)
    if H.shape == (2, 3): H = np.vstack([H, [0, 0, 1]])
    T = np.array([[1, 0, tr[1]], [0, 1, tr[2]], [0, 0, 1]], np.float64)
    Hn = H @ T @ A
    g2 = cv2.warpPerspective(img, Hn, (w2, h2), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    a2 = cv2.warpAffine(al, A[:2], (w2, h2), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    ys, xs = np.where(a2 > 0)
    if not len(ys): return g, al, tr
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    return np.ascontiguousarray(g2[y0:y1, x0:x1]), np.ascontiguousarray(a2[y0:y1, x0:x1]), (Hn, float(x0), float(y0))


# ------------------------------------------------------------------ (4.88) STRUMENTI DEL LABORATORIO
# Lati, angoli, calamita, zona da rianalizzare, contagocce, affidabilita' del bordo. Tutto in millimetri sulla grezza
# (vale uguale sulla bozza e sul taglio pieno) e tutto DOPO il motore: cambiarli non rifa' la parte lunga.
SIDE_NAMES = ('t', 'r', 'b', 'l')                    # alto, destra, basso, sinistra COME SI VEDONO SULLA GREZZA
CORNER_NAMES = ('tl', 'tr', 'br', 'bl')


def _to_canvas(tr, pts_raw):
    Hi = np.linalg.inv(_canvas_H(tr))
    return cv2.perspectiveTransform(np.float64(pts_raw).reshape(-1, 1, 2), Hi).reshape(-1, 2)


def _to_raw(tr, pts):
    return cv2.perspectiveTransform(np.float64(pts).reshape(-1, 1, 2), _canvas_H(tr)).reshape(-1, 2)


def _grow_to(img, g, al, tr, pts_canvas, margin):
    """allarga la tela se dei punti (piu' margine px) ne escono -> (g, al, tr, spostamento)"""
    h, w = al.shape[:2]; P = np.float64(pts_canvas).reshape(-1, 2)
    need = int(math.ceil(max(-P[:, 0].min(), -P[:, 1].min(), P[:, 0].max() - w, P[:, 1].max() - h, 0) + margin))
    if need <= 0: return g, al, tr, 0
    pad = need + 4
    g, tr = _rewarp(img, tr, g.shape, pad)
    al = cv2.copyMakeBorder(al, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    return g, al, tr, pad


def side_lines(al, tr, dpi):
    """i 4 lati dritti del taglio (rette robuste sul contorno, lontano dagli angoli), con il nome che hanno sulla
    grezza -> {'t': (nn, off), ...} nella tela (nn verso fuori), o None se il taglio non ha 4 lati"""
    mm = dpi / 25.4
    m = (al > 127).astype(np.uint8)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    if len(c) < 40: return None
    r = cv2.minAreaRect(c.astype(np.float32)); Q = cv2.boxPoints(r).astype(np.float64); cen = Q.mean(0)
    out = []
    for i in range(4):
        a, b2 = Q[i], Q[(i + 1) % 4]; dv = b2 - a; Ls = np.linalg.norm(dv)
        if Ls < 4 * mm: return None
        t = dv / Ls; nrm = np.array([t[1], -t[0]])
        if np.dot((a + b2) / 2 - cen, nrm) < 0: nrm = -nrm
        rel = c - a; sp = rel @ t; dist = rel @ nrm
        cut = min(5 * mm, 0.2 * Ls)
        p = c[(sp > cut) & (sp < Ls - cut) & (np.abs(dist) < 4 * mm)]
        if len(p) < 20: return None
        for _ in range(3):
            vx, vy, x0, y0 = cv2.fitLine(p.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
            nn = np.array([vy, -vx], np.float64)
            if np.dot(nn, nrm) < 0: nn = -nn
            res = (p - np.array([x0, y0])) @ nn; med = np.median(res); mad = np.median(np.abs(res - med))
            k = np.abs(res - med) < max(2.0, 2.5 * mad)
            if k.sum() < 15: break
            p = p[k]
        mid = (a + b2) / 2
        out.append((nn, float(np.array([x0, y0]) @ nn), mid))
    # nome sulla grezza: dove guarda la normale del lato, riportata sulla grezza
    cr = _to_raw(tr, [cen])[0]; names = {}
    for nn, off, mid in out:
        q = _to_raw(tr, [mid])[0] - cr
        nm = ('r' if q[0] > 0 else 'l') if abs(q[0]) >= abs(q[1]) else ('b' if q[1] > 0 else 't')
        if nm in names: return None
        names[nm] = (nn, off)
    return names if len(names) == 4 else None


def _line_inter(l1, l2):
    return np.linalg.solve(np.array([l1[0], l2[0]]), np.array([l1[1], l2[1]]))


def corners_of(lines):
    """angoli = incroci dei lati vicini -> {'tl': (x, y), ...} nella tela"""
    pair = {'tl': ('t', 'l'), 'tr': ('t', 'r'), 'br': ('b', 'r'), 'bl': ('b', 'l')}
    out = {}
    for k, (a, b) in pair.items():
        try: out[k] = _line_inter(lines[a], lines[b])
        except Exception: return None
    return out


def _sd_half(X, Y, nn, off):
    """distanza con segno dal lato (positiva dentro la carta)"""
    return off - (X * nn[0] + Y * nn[1])


def _apply_lines(img, dpi, g, al, tr, linee, fatto):
    """(4.88) LATO SU UNA RETTA: il lato scelto (o trascinato) diventa esattamente quella retta, netto; gli altri lati
    e gli angoli restano come sono"""
    mm = dpi / 25.4
    L0 = side_lines(al, tr, dpi)
    if L0 is None: fatto.append('lati: il taglio non ha 4 lati dritti'); return g, al, tr
    pts = []
    for k, v in linee.items():
        pts += [[v[0] * mm, v[1] * mm], [v[2] * mm, v[3] * mm]]
    g, al, tr, pad = _grow_to(img, g, al, tr, _to_canvas(tr, pts), 3 * mm)
    if pad: L0 = {k: (nn, off + pad * (nn[0] + nn[1])) for k, (nn, off) in L0.items()}
    al = al.copy(); H_, W_ = al.shape[:2]
    Y, X = np.mgrid[0:H_, 0:W_].astype(np.float32)
    adj = {'t': ('l', 'r'), 'b': ('l', 'r'), 'l': ('t', 'b'), 'r': ('t', 'b')}
    for k, v in linee.items():
        if k not in L0: continue
        p = _to_canvas(tr, [[v[0] * mm, v[1] * mm], [v[2] * mm, v[3] * mm]])
        d = p[1] - p[0]; Ls = np.linalg.norm(d)
        if Ls < 2: continue
        t = d / Ls; nn = np.array([t[1], -t[0]])
        if np.dot(nn, L0[k][0]) < 0: nn = -nn
        off = float(p[0] @ nn)
        sd = _sd_half(X, Y, nn, off)
        hn = (np.clip(0.5 + sd, 0, 1) * 255).astype(np.uint8)
        # oltre la retta niente carta (si taglia anche negli angoli, lungo la retta)...
        al = np.minimum(al, hn)
        # ...e se la retta e' piu' fuori del lato di prima, la striscia tra i due lati vicini diventa carta
        a1, a2 = adj[k]
        between = (_sd_half(X, Y, *L0[a1]) > 0.5) & (_sd_half(X, Y, *L0[a2]) > 0.5) & (_sd_half(X, Y, *L0[k]) <= 0.5)
        al = np.where(between, np.maximum(al, hn), al)
        fatto.append('lato %s sulla retta' % k)
    if pad:
        ins = _raw_mask(img.shape, tr, al.shape); al = np.minimum(al, ins)
    return g, al, tr


def _apply_corners(img, dpi, g, al, tr, angoli, fatto):
    """(4.88) ANGOLI uno per uno: vivo (i due lati si incontrano netti), tondo col suo raggio (arco tangente ai due
    lati), o come sono (auto). Solo nella zona dell'angolo; il resto del taglio non si tocca."""
    mm = dpi / 25.4
    L0 = side_lines(al, tr, dpi)
    if L0 is None: fatto.append('angoli: il taglio non ha 4 lati dritti'); return g, al, tr
    C = corners_of(L0)
    if C is None: return g, al, tr
    g, al, tr, pad = _grow_to(img, g, al, tr, list(C.values()), 2 * mm)
    if pad:
        L0 = {k: (nn, off + pad * (nn[0] + nn[1])) for k, (nn, off) in L0.items()}; C = corners_of(L0)
    al = al.copy(); H_, W_ = al.shape[:2]
    pair = {'tl': ('t', 'l'), 'tr': ('t', 'r'), 'br': ('b', 'r'), 'bl': ('b', 'l')}
    for k, spec in angoli.items():
        mode = spec.get('m', 'auto')
        if mode not in ('vivo', 'tondo'): continue
        r = float(spec.get('r', 0)) * mm if mode == 'tondo' else 0.0
        a, b = pair[k]; (n1, o1), (n2, o2) = L0[a], L0[b]
        cx, cy = C[k]
        R = int(math.ceil(max(3 * mm, 2.5 * r + 2 * mm)))
        x0, x1 = max(0, int(cx) - R), min(W_, int(cx) + R + 1); y0, y1 = max(0, int(cy) - R), min(H_, int(cy) + R + 1)
        if x1 <= x0 or y1 <= y0: continue
        Y, X = np.mgrid[y0:y1, x0:x1].astype(np.float64)
        d1 = _sd_half(X, Y, n1, o1); d2 = _sd_half(X, Y, n2, o2)
        sd = np.minimum(d1, d2)
        if r > 0:
            # centro dell'arco: a distanza r da tutti e due i lati, dentro
            try: ctr = _line_inter((n1, o1 - r), (n2, o2 - r))
            except Exception: ctr = None
            if ctr is not None:
                inner = (d1 < r) & (d2 < r)
                arc = r - np.hypot(X - ctr[0], Y - ctr[1])
                sd = np.where(inner, np.minimum(sd, arc), sd)
        # la zona dell'angolo: vicino all'angolo lungo tutti e due i lati
        zone = (d1 < R * 0.9) & (d2 < R * 0.9)
        new = (np.clip(0.5 + sd, 0, 1) * 255).astype(np.uint8)
        sub = al[y0:y1, x0:x1]; sub[zone] = new[zone]
        fatto.append('angolo %s %s' % (k, 'vivo' if r == 0 else 'tondo %.1f mm' % (r / mm)))
    if pad:
        ins = _raw_mask(img.shape, tr, al.shape); al = np.minimum(al, ins)
    return g, al, tr


def _lid_color(img):
    """colore del coperchio (Lab di OpenCV) dalla cornice della grezza"""
    b = max(6, int(0.01 * min(img.shape[:2])))
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 1.0), cv2.COLOR_BGR2LAB).astype(np.float32)
    ring = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3), lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    return np.median(ring, 0)


def _sample_color(img, pt_mm, dpi, r_mm=0.6):
    mm = dpi / 25.4; x, y = pt_mm[0] * mm, pt_mm[1] * mm; r = max(2, int(r_mm * mm))
    h, w = img.shape[:2]
    x0, x1, y0, y1 = max(0, int(x) - r), min(w, int(x) + r + 1), max(0, int(y) - r), min(h, int(y) + r + 1)
    if x1 <= x0 or y1 <= y0: return None
    return np.median(cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32), 0)


def _zone_recheck(roi, a_r, zmask, hint, dpi, lid, samples):
    """(4.88) RIANALIZZA LA ZONA: dentro la zona disegnata la carta si ritrova da capo coi colori di QUESTA zona
    (carta = dentro il taglio lontano dal bordo, coperchio = fuori lontano dal bordo, piu' i campioni del contagocce)
    e con quello che si e' detto che c'e':
      ombra     -> l'ombra e' coperchio: conta il colore, quasi niente la luce (un'ombra e' coperchio piu' scuro);
      sollevato -> il fianco della carta e la sua ombra stretta sono carta: e' coperchio solo cio' che e' come il coperchio;
      bianco    -> bordo bianco quasi come il coperchio: conta il giallo della carta e il gradino;
      scuro     -> bordo scuro o nero: lo scuro e' carta.
    Il confine finale lo decide lo spartiacque sull'immagine (passa dove cambia davvero il colore), mai una soglia
    a gradini. -> maschera nuova della zona (bool)"""
    mm = dpi / 25.4
    lab = cv2.cvtColor(cv2.GaussianBlur(roi, (0, 0), 0.8), cv2.COLOR_BGR2LAB).astype(np.float32)
    inside = a_r > 127
    di = cv2.distanceTransform(inside.astype(np.uint8), cv2.DIST_L2, 3)
    do = cv2.distanceTransform((~inside).astype(np.uint8), cv2.DIST_L2, 3)
    far = 1.5 * mm
    ps = lab[inside & (di > far) & zmask]; ls = lab[~inside & (do > far) & zmask]
    paper = np.median(ps, 0) if len(ps) > 50 else None
    lidc = np.median(ls, 0) if len(ls) > 50 else np.float32(lid)
    if samples.get('carta') is not None: paper = np.float32(samples['carta']) if paper is None else 0.5 * (paper + np.float32(samples['carta']))
    if samples.get('coperchio') is not None: lidc = 0.5 * (lidc + np.float32(samples['coperchio']))
    if paper is None: paper = lidc + np.float32([-15, 2, 6])
    shadow = np.float32(samples['ombra']) if samples.get('ombra') is not None else None
    wL = {'ombra': 0.2, 'sollevato': 1.0, 'bianco': 0.3, 'scuro': 1.0}.get(hint, 0.6)
    def dist(c, w_l=wL):
        d = lab - np.float32(c)
        return np.sqrt((w_l * d[..., 0]) ** 2 + d[..., 1] ** 2 + d[..., 2] ** 2)
    dp = dist(paper); dl = dist(lidc)
    if hint == 'bianco':                               # il giallo della carta conta il doppio
        dp = np.abs(lab[..., 2] - paper[2]) * 2 + np.abs(lab[..., 1] - paper[1]); dl = np.abs(lab[..., 2] - lidc[2]) * 2 + np.abs(lab[..., 1] - lidc[1])
    if shadow is not None:
        dl = np.minimum(dl, dist(shadow, 0.3))
    is_paper = dp < dl
    if hint == 'sollevato':                            # carta = tutto quello che non e' proprio coperchio
        is_paper = dl > max(4.0, 0.35 * float(np.linalg.norm(paper - lidc)))
    if hint == 'scuro':
        is_paper |= lab[..., 0] < lidc[0] - 25
    # segni sicuri lontano dal confine delle classi, poi lo spartiacque sull'immagine vera
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    sp = cv2.erode(is_paper.astype(np.uint8), k, iterations=2) > 0
    sl = cv2.erode((~is_paper).astype(np.uint8), k, iterations=2) > 0
    mk = np.zeros(roi.shape[:2], np.int32)
    mk[sl] = 1; mk[sp] = 2
    mk[~zmask & inside] = 2; mk[~zmask & ~inside] = 1       # fuori dalla zona resta il taglio di prima
    try:
        cv2.watershed(np.ascontiguousarray(roi), mk)
        res = mk == 2
        res |= (mk == -1) & is_paper
    except Exception:
        res = is_paper
    rs = max(1, int(round(0.25 * mm)))
    ke = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rs + 1, 2 * rs + 1))
    res = cv2.morphologyEx(cv2.morphologyEx(res.astype(np.uint8), cv2.MORPH_OPEN, ke), cv2.MORPH_CLOSE, ke) > 0
    # solo la carta attaccata alla stampa: un granello o una macchia staccati nella zona restano fuori
    allp = (res & zmask) | (inside & ~zmask)
    n_, lb = cv2.connectedComponents(allp.astype(np.uint8), connectivity=8)
    if n_ > 2:
        keep = np.unique(lb[inside & ~zmask]); keep = keep[keep > 0]
        if not len(keep):
            cnt = np.bincount(lb.ravel()); cnt[0] = 0; keep = [int(np.argmax(cnt))]
        res = res & np.isin(lb, keep)
    return res


def _snap_stroke(roi, a_r, band):
    """(4.88) CALAMITA: nella fascia del pennello il bordo si riattacca dove cambia davvero l'immagine (spartiacque:
    dentro = il taglio fuori dalla fascia, fuori = il coperchio fuori dalla fascia) -> maschera nuova (bool)"""
    inside = a_r > 127
    mk = np.zeros(roi.shape[:2], np.int32)
    mk[inside & ~band] = 2; mk[~inside & ~band] = 1
    if not (mk == 2).any() or not (mk == 1).any(): return inside
    try:
        cv2.watershed(np.ascontiguousarray(roi), mk)
    except Exception:
        return inside
    return (mk == 2) | ((mk == -1) & inside)


def edge_confidence(img, al, tr, dpi):
    """(4.88) QUANTO E' SICURO IL BORDO, punto per punto: sul contorno (ogni ~1 mm) si guarda la grezza di traverso.
    Sicuro = c'e' un gradino netto entro 0,3 mm dal taglio e dentro/fuori hanno colori diversi; da guardare = gradino
    debole o spostato; debole = nessun gradino (il taglio passa in mezzo a un colore uniforme o su un'ombra).
    -> {'pts': [[x, y, livello 0/1/2], ...] sulla grezza, 'lati': {'t': %, ...}, 'deboli': [[x, y], ...], 'tot': %}"""
    mm = dpi / 25.4
    m = (al > 127).astype(np.uint8)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    if len(c) < 50: return None
    seg = np.hypot(*np.diff(np.vstack([c, c[:1]]), axis=0).T); cum = np.concatenate([[0], np.cumsum(seg)])
    step = max(2.0, 1.0 * mm); tt = np.arange(0, cum[-1], step); cc = np.vstack([c, c[:1]])
    pts = np.stack([np.interp(tt, cum, cc[:, 0]), np.interp(tt, cum, cc[:, 1])], 1)
    n = len(pts)
    tg = np.roll(pts, -2, 0) - np.roll(pts, 2, 0)
    nrm = np.stack([tg[:, 1], -tg[:, 0]], 1); nrm /= (np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9)
    q = np.round(pts + 3 * nrm).astype(int); H_, W_ = m.shape
    if (m[np.clip(q[:, 1], 0, H_ - 1), np.clip(q[:, 0], 0, W_ - 1)] > 0).mean() > 0.5: nrm = -nrm     # verso fuori
    ds = np.arange(-1.2 * mm, 1.2 * mm + 0.01, 0.5)
    P = pts[:, None, :] + ds[None, :, None] * nrm[:, None, :]
    R = _to_raw(tr, P.reshape(-1, 2)).reshape(n, len(ds), 2).astype(np.float32)
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (0, 0), 0.8), cv2.COLOR_BGR2LAB).astype(np.float32)
    S = cv2.remap(lab, R[..., 0], R[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)   # (n, d, 3)
    g = np.linalg.norm(np.diff(S, axis=1), axis=2)                                               # (n, d-1)
    lidn = max(0.6, float(np.percentile(g[:, -6:], 60)))                                         # rumore appena fuori
    near = np.abs(ds[:-1] + 0.25) <= 0.3 * mm
    gn = g[:, near].max(1); ga = g.max(1)
    ins = S[:, ds < -0.6 * mm].mean(1); out = S[:, ds > 0.6 * mm].mean(1)
    con = np.linalg.norm((ins - out) * np.float32([0.5, 1, 1]), axis=1)
    lev = np.where((gn >= 0.5 * ga) & (gn >= 2.5 * lidn) & (con >= 2.5), 2, np.where(((gn >= 0.35 * ga) & (gn >= 1.5 * lidn)) | (con >= 2.5), 1, 0))
    lev = np.round(_gs_closed(lev.astype(np.float64), 1.5)).astype(int)
    raw = _to_raw(tr, pts)
    # lato di ogni punto sulla grezza (rispetto al centro)
    cen = raw.mean(0); dv = raw - cen
    L0 = side_lines(al, tr, dpi)
    out_l = {}
    if L0 is not None:
        dd = np.stack([np.abs(_sd_half(pts[:, 0], pts[:, 1], *L0[k])) for k in SIDE_NAMES], 1)
        side = np.argmin(dd, 1)
        for i, k in enumerate(SIDE_NAMES):
            s_ = lev[side == i]
            if len(s_): out_l[k] = int(round(100 * float((s_ == 2).mean())))
    weak = []
    bad = lev == 0; i = 0
    while i < n:
        if bad[i]:
            j = i
            while j + 1 < n and bad[j + 1]: j += 1
            if (j - i + 1) * step >= 2.5 * mm: weak.append([round(float(x), 1) for x in raw[(i + j) // 2]])
            i = j + 1
        else:
            i += 1
    return {'pts': [[round(float(x), 1), round(float(y), 1), int(l)] for (x, y), l in zip(raw, lev)],
            'lati': out_l, 'deboli': weak[:40], 'tot': int(round(100 * float((lev == 2).mean())))}


def side_candidates(img, al, tr, dpi, side):
    """(4.88) LATO: le rette dove sulla grezza c'e' un bordo dritto vicino al lato scelto (entro 9 mm, dentro e fuori)
    -> [{'p': [x1, y1, x2, y2] mm sulla grezza, 'sup': 0-100, 'off': mm dal taglio di adesso}, ...] dalla piu' forte"""
    mm = dpi / 25.4
    L0 = side_lines(al, tr, dpi)
    if L0 is None or side not in L0: return []
    C = corners_of(L0)
    ends = {'t': ('tl', 'tr'), 'r': ('tr', 'br'), 'b': ('bl', 'br'), 'l': ('tl', 'bl')}[side]
    a, b = _to_raw(tr, [C[ends[0]], C[ends[1]]])
    nn_c = L0[side][0]
    d = b - a; Ls = np.linalg.norm(d); t = d / Ls; nrm = np.array([t[1], -t[0]])
    # normale verso fuori anche sulla grezza
    probe = _to_raw(tr, [(C[ends[0]] + C[ends[1]]) / 2, (C[ends[0]] + C[ends[1]]) / 2 + 5 * nn_c])
    if np.dot(probe[1] - probe[0], nrm) < 0: nrm = -nrm
    ts = np.arange(3 * mm, Ls - 3 * mm, max(2.0, 0.5 * mm))
    ds = np.arange(-9 * mm, 9 * mm + 0.01, 0.5)
    Lf = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[..., 0].astype(np.float32), (0, 0), 0.8)
    Q = (a[None, None, :] + ts[:, None, None] * t[None, None, :] + ds[None, :, None] * nrm[None, None, :]).astype(np.float32)
    S = cv2.remap(Lf, Q[..., 0], Q[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    G = np.abs(np.diff(S, axis=1))
    thr = max(2.5, 4.0 * float(np.median(G)))
    E = (G > thr).astype(np.float32)
    E = np.maximum(E, np.maximum(np.roll(E, 1, 1), np.roll(E, -1, 1)))
    best = []
    for sl in np.arange(-0.8, 0.81, 0.2):                       # gradi di inclinazione rispetto al lato di adesso
        sh = np.round((ts - ts[0]) * math.tan(math.radians(sl)) / 0.5).astype(int)
        acc = np.zeros(E.shape[1], np.float32)
        for i, s_ in enumerate(sh):
            acc += np.roll(E[i], -s_)
        acc /= len(ts)
        for j in range(2, len(acc) - 2):
            if acc[j] >= 0.35 and acc[j] == acc[max(0, j - 6):j + 7].max():
                best.append((float(acc[j]), j, sl))
    best.sort(reverse=True)
    out = []
    for sup, j, sl in best:
        d0 = ds[j] + 0.25
        if any(abs(d0 - o[0]) < 0.8 * mm for o in out): continue
        k = math.tan(math.radians(sl))
        p1 = a + nrm * (d0 - ts[0] * k); p2 = b + nrm * (d0 + (Ls - ts[0]) * k)
        out.append((d0, sup, p1, p2))
        if len(out) >= 5: break
    return [{'p': [round(float(p1[0] / mm), 2), round(float(p1[1] / mm), 2), round(float(p2[0] / mm), 2), round(float(p2[1] / mm), 2)],
             'sup': int(round(100 * sup)), 'off': round(float(d0 / mm), 2)} for d0, sup, p1, p2 in out]


def cut_tuned(img, dpi, prior=None, bg_lab=None, contrast=None, tune=None, base=None):
    """lo scontorno con le regolazioni del laboratorio -> (foto, alpha, angolo). Con le regolazioni di serie e' identico
    a straighten_and_cut. LAST_CUT['_tr'] resta giusto (tela -> grezza) e LAST_CUT['laboratorio'] dice cosa si e' fatto.
    (4.25) base: il risultato di cut_engine gia' fatto per QUESTA grezza con QUESTE regolazioni (l'anteprima del
    laboratorio): non si rifa' il motore."""
    if base is None: base = cut_engine(img, dpi, prior, bg_lab, contrast, tune)
    g, al, ang, tr, fatto = cut_post(img, dpi, base, tune)
    LAST_CUT.clear(); LAST_CUT.update(base[3]); LAST_CUT['_tr'] = tr
    LAST_CUT['laboratorio'] = {'regolazioni': tune_clean(tune), 'fatto': fatto}
    return g, al, ang


def rings_on_raw(al, tr, step=2, min_px=40):
    """(4.28) TUTTI i contorni del taglio sulla grezza: i pezzi staccati e i buchi (il pennello puo' toglierne in mezzo)
    -> [[[x, y], ...], ...] (il primo e' il pezzo piu' grande)"""
    if tr is None or al is None: return []
    cs, _ = cv2.findContours((al > 127).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if not cs: return []
    cs = sorted([c for c in cs if cv2.contourArea(c) >= min_px], key=cv2.contourArea, reverse=True)[1:60]
    H = _canvas_H(tr); out = []
    for c in cs:
        c = c[::max(1, step), 0, :].astype(np.float64)
        if len(c) < 3: continue
        p = cv2.perspectiveTransform(c.reshape(-1, 1, 2), H).reshape(-1, 2)
        out.append([[round(float(x), 1), round(float(y), 1)] for x, y in p])
    return out


def contour_on_raw(al, tr, step=2):
    """il contorno del taglio riportato sulla grezza (pixel della grezza): [[x, y], ...]"""
    if tr is None or al is None: return []
    cs, _ = cv2.findContours((al > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return []
    c = max(cs, key=cv2.contourArea)[::max(1, step), 0, :].astype(np.float64)
    H = np.asarray(tr[0], np.float64)
    if H.shape == (2, 3): H = np.vstack([H, [0, 0, 1]])
    T = np.array([[1, 0, tr[1]], [0, 1, tr[2]], [0, 0, 1]], np.float64)
    p = np.hstack([c, np.ones((len(c), 1))]) @ (H @ T).T
    p = p[:, :2] / p[:, 2:3]
    return [[round(float(x), 1), round(float(y), 1)] for x, y in p]
