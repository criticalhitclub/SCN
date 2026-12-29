"""SCN - restauro delle stampe (3.54). Lavora SEMPRE su una copia: l'originale scansionato non si tocca.

  dust(img, alpha, dpi)  polvere e graffi sottili: solo i puntini piccoli e le righe sottili che si staccano dal
                         dintorno molto piu' della grana della foto; i volti sono protetti (occhi, denti, riflessi).
  fade(img, alpha)       colori sbiaditi: livelli per canale (il ciano che se ne va lascia la foto rossa/magenta),
                         un po' di saturazione indietro. Le foto in bianco e nero o seppia restano del loro tono.
"""
import os
import threading
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
_FACE = [None]


def _mx(img):
    return 65535.0 if img.dtype == np.uint16 else 255.0


def _faces(bgr8):
    """riquadri dei volti (x, y, w, h) nella foto, allargati: dentro non si ritocca niente."""
    model = os.path.join(HERE, 'modelli', 'yunet.onnx')
    if not os.path.exists(model): return []
    try:
        if _FACE[0] is None:
            _FACE[0] = __import__('upath').face_detector(model)
        s = min(1.0, 1400.0 / max(bgr8.shape[:2]))
        sm = cv2.resize(bgr8, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else bgr8
        _FACE[0].setInputSize((sm.shape[1], sm.shape[0]))
        _, f = _FACE[0].detect(np.ascontiguousarray(sm))
    except Exception:
        return []
    out = []
    if f is None: return out
    for r in f:
        if r[-1] < 0.6: continue
        x, y, w, h = (r[:4] / s)
        g = 0.35
        out.append((int(x - w * g), int(y - h * g), int(w * (1 + 2 * g)), int(h * (1 + 2 * g))))
    return out


def dust(img, alpha, dpi, strength=1.0, info=None, back=False, grain=True, skip=None, extra=None, memo=None):
    """-> immagine pulita (stesso tipo). strength 1 = prudente (meglio lasciare un puntino che togliere un dettaglio).
    (4.69) dal pannello R: skip = [[x, y]] puntini trovati da NON toccare (era un dettaglio o la grana); extra =
    [[x, y, r]] puntini segnati a mano da togliere (r in pixel).
    (5.34) memo = un dict della stessa foto: i conti che non dipendono da forza, skip ed extra si fanno una volta sola."""
    memo = {} if memo is None else memo
    def una(k, f):
        if k not in memo: memo[k] = f()
        return memo[k]
    if img is None or img.ndim != 3: return img
    mx = _mx(img)
    H, W = img.shape[:2]
    px_mm = dpi / 25.4
    L = una('L', lambda: cv2.cvtColor((img.astype(np.float32) / mx * 255.0).clip(0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY))
    r = max(2, int(round(0.45 * px_mm)))                        # i difetti sono piu' piccoli di ~1 mm
    kb = max(31, int(3 * px_mm) | 1)
    lenti = {'med': lambda: cv2.medianBlur(L, 2 * r + 1), 'medB': lambda: cv2.medianBlur(L, kb),
             'inside': lambda: cv2.erode((alpha > 250).astype(np.uint8) if alpha is not None else np.ones((H, W), np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(1.2 * px_mm) + 1,) * 2))}
    if any(k not in memo for k in lenti):                       # (5.34) i tre conti piu' lunghi non dipendono uno dall'altro: insieme
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(3) as ex: memo.update(zip(lenti, ex.map(lambda f: f(), list(lenti.values()))))
    med = memo['med'].astype(np.float32)
    res = L.astype(np.float32) - med
    # rumore e grana del posto: la mediana del residuo assoluto su ~3 mm (texture vera = soglia piu' alta)
    win = max(5, int(3 * px_mm) | 1)
    mad = cv2.blur(np.abs(res), (win, win)) * 1.25 + 0.5
    thr = np.maximum(16.0 / strength, 6.0 * mad / strength)
    thr1 = np.maximum(16.0, 6.0 * mad) if strength != 1.0 else thr   # (4.69) la calma attorno si misura sempre a forza 1:
    # cosi' piu' forza = piu' puntini (prima, con tanti candidati, la zona sembrava 'piena di dettagli' e ne toglieva meno)
    ares = np.abs(res)
    cand = (ares > thr).astype(np.uint8)
    # un granello di polvere e' ISOLATO: intorno (~2,5 mm) il resto e' calmo. Foglie, capelli, ghiaia, pizzi hanno
    # tanti dettagli piccoli vicini tra loro: li' non si tocca niente.
    # (contano i dettagli 'medi' tra un granello e l'altro: tanti granelli vicini su un cielo liscio restano polvere)
    weak = ((ares > 0.45 * thr1) & (cv2.dilate((ares > thr1).astype(np.uint8), np.ones((5, 5), np.uint8)) == 0)).astype(np.float32)
    wn = max(7, int(2.5 * px_mm) | 1)
    busy = cv2.boxFilter(weak, -1, (wn, wn), normalize=False)
    # niente vicino al bordo della carta (il bordo non e' polvere) e niente fuori dalla carta
    inside = memo['inside']
    cand &= inside
    if not back:
        for (x, y, w, h) in una('volti', lambda: _faces(cv2.cvtColor(L, cv2.COLOR_GRAY2BGR))):
            cand[max(0, y):max(0, y + h), max(0, x):max(0, x + w)] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand, 8)
    a_max = (0.9 * px_mm) ** 2                                # puntino: al massimo ~0,8 mm²
    w_thin = max(1.5, 0.22 * px_mm)                           # graffio: largo meno di ~0,2 mm...
    # dettagli GRANDI della foto (luci tra le foglie, finestre, bottoni): accanto a loro un puntino e' immagine, non polvere
    large = (st[:, cv2.CC_STAT_AREA] > a_max) | (np.maximum(st[:, cv2.CC_STAT_WIDTH], st[:, cv2.CC_STAT_HEIGHT]) > 1.6 * px_mm)
    large[0] = False
    near_big = cv2.boxFilter(large[lab].astype(np.float32), -1, (wn, wn), normalize=False)
    # (3.63) RETRO: li' i puntini isolati sono anche scrittura (punti delle i, punti fermi, timbri). Niente si tocca
    # entro ~4 mm da un tratto di penna, di matita o di timbro (anche chiaro), e niente graffi: una riga sottile e
    # lunga su un retro e' una riga di penna.
    ink = None
    if back:
        soft = (ares > np.maximum(8.0, 3.0 * mad)).astype(np.uint8)          # tratti anche deboli (matita, timbri sbiaditi)
        ns_, ls_, ss_, _c = cv2.connectedComponentsWithStats(soft, 8)
        stroke = (np.maximum(ss_[:, cv2.CC_STAT_WIDTH], ss_[:, cv2.CC_STAT_HEIGHT]) > 1.0 * px_mm) | (ss_[:, cv2.CC_STAT_AREA] > a_max)
        stroke[0] = False
        sm_ = cv2.resize((stroke[ls_]).astype(np.uint8), None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
        rr_ = max(2, int(round(4.0 * px_mm / 4)))
        sm_ = cv2.dilate((sm_ > 0).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rr_ + 1, 2 * rr_ + 1)))
        ink = cv2.resize(sm_, (W, H), interpolation=cv2.INTER_NEAREST) > 0
    # quanta 'immagine' c'e' intorno alla scala di qualche mm (sul fondo gia' senza puntini): cielo, muro, carta,
    # vestito liscio = poco; foglie, folla, ghiaia = tanto. Si pulisce solo dove la foto e' calma.
    mf = med
    mu = cv2.blur(mf, (wn, wn)); struct = np.sqrt(np.maximum(cv2.blur(mf * mf, (wn, wn)) - mu * mu, 0))
    # luci e ombre GRANDI della foto vicino al puntino, dello stesso segno (foglie col cielo dietro: tanti buchi chiari
    # accanto a macchie chiare grandi) -> e' immagine. La polvere sta su un fondo che non ha niente del genere.
    medB = memo['medB'].astype(np.float32)
    away = cv2.dilate(cand, np.ones((7, 7), np.uint8)) == 0
    dB = L.astype(np.float32) - medB
    w3 = max(9, int(5 * px_mm) | 1)
    lit = cv2.boxFilter(((dB > 18) & away).astype(np.float32), -1, (w3, w3))
    shade = cv2.boxFilter(((dB < -18) & away).astype(np.float32), -1, (w3, w3))
    # (4.14) tre cose che NON sono polvere, viste sulle stampe vere dell'archivio:
    #  1. un MOTIVO: tanti puntini uguali (stessa misura, stesso contrasto) a distanza regolare = pois di un vestito,
    #     una stoffa, una retina. La polvere e' casuale: misure e contrasti diversi.
    #  2. un SEGNO COLORATO su una foto neutra (penna blu, matita rossa sul bordo bianco): e' storia della foto, non polvere.
    #  3. il PEZZO di una cosa piu' grande (la punta chiara di un palo, il riflesso su un oggetto): attorno, con una soglia
    #     piu' bassa, il puntino continua in una forma lunga che e' dell'immagine.
    cen = np.array([[st[j, 0] + st[j, 2] / 2.0, st[j, 1] + st[j, 3] / 2.0] for j in range(n)], np.float32)
    con = np.zeros(n, np.float32)
    for j in range(1, n):
        x, y, w, h, a = st[j]
        con[j] = float(np.abs(res[y:y + h, x:x + w][lab[y:y + h, x:x + w] == j]).mean()) if a else 0.0
    small_ok = (st[:, cv2.CC_STAT_AREA] >= 3) & ~large; small_ok[0] = False
    idx = np.where(small_ok)[0]
    pattern = np.zeros(n, bool)
    if len(idx) >= 4:
        R = 5.0 * px_mm
        P = cen[idx]; A = st[idx, cv2.CC_STAT_AREA].astype(np.float32); C = con[idx]
        order = np.argsort(P[:, 0]); Ps, As, Cs = P[order], A[order], C[order]
        for ii in range(len(idx)):
            x0_ = Ps[ii, 0]; lo_ = np.searchsorted(Ps[:, 0], x0_ - R); hi_ = np.searchsorted(Ps[:, 0], x0_ + R)
            d = np.hypot(Ps[lo_:hi_, 0] - x0_, Ps[lo_:hi_, 1] - Ps[ii, 1])
            same = (d < R) & (d > 0.3 * px_mm) & (As[lo_:hi_] > 0.6 * As[ii]) & (As[lo_:hi_] < 1.65 * As[ii]) \
                   & (Cs[lo_:hi_] > 0.7 * Cs[ii]) & (Cs[lo_:hi_] < 1.45 * Cs[ii])
            if int(same.sum()) >= 3: pattern[idx[order[ii]]] = True
    chroma = None
    if img.shape[2] >= 3:
        # colore del fondo su una copia ridotta (un fotogramma a 6400 dpi in Lab a piena risoluzione e' mezzo GB);
        # il colore del puntino si misura solo nel suo riquadro
        fq = 4 if max(H, W) > 3000 else 1
        smc = cv2.resize(img[..., :3], (max(1, W // fq), max(1, H // fq)), interpolation=cv2.INTER_AREA) if fq > 1 else img[..., :3]
        labs = cv2.cvtColor((smc.astype(np.float32) / mx).astype(np.float32), cv2.COLOR_BGR2Lab)
        kq = max(3, (wn // fq) | 1)
        abg = cv2.blur(labs[..., 1], (kq, kq)); bbg = cv2.blur(labs[..., 2], (kq, kq))
        chroma = True
        def lab_of(y0_, y1_, x0_, x1_):
            return cv2.cvtColor((np.ascontiguousarray(img[y0_:y1_, x0_:x1_, :3]).astype(np.float32) / mx).astype(np.float32), cv2.COLOR_BGR2Lab)
    softc = (ares > 0.45 * thr1).astype(np.uint8)
    ns2, ls2, ss2, _c2 = cv2.connectedComponentsWithStats(softc, 8)
    keep = np.zeros(n, bool); spots = scratches = 0; skipped = {'motivo': 0, 'colore': 0, 'pezzo': 0}
    for j in range(1, n):
        x, y, w, h, a = st[j]
        if a < 3: continue
        cy, cx = min(H - 1, y + h // 2), min(W - 1, x + w // 2)
        if ink is not None and (large[j] or ink[cy, cx]): continue
        if pattern[j]: skipped['motivo'] += 1; continue
        sub_ = lab[y:y + h, x:x + w] == j
        # sfumato come la foto (i pois di un vestito, una macchia del disegno): la polvere sta sul vetro o sulla carta,
        # ha il bordo netto. Bordo morbido = immagine.
        if max(w, h) >= 3:
            Y0_, X0_ = max(0, y - 3), max(0, x - 3)
            Lp = L[Y0_:y + h + 3, X0_:x + w + 3].astype(np.float32)
            gmax = float(np.hypot(cv2.Sobel(Lp, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(Lp, cv2.CV_32F, 0, 1, ksize=3)).max()) / 8.0
            if gmax / max(1.0, float(con[j])) < 0.40: skipped['motivo'] += 1; continue
        if chroma is not None:
            lb_ = lab_of(y, y + h, x, x + w)
            ca = float(lb_[..., 1][sub_].mean()); cb = float(lb_[..., 2][sub_].mean())
            ga, gb = float(abg[min(abg.shape[0] - 1, cy // fq), min(abg.shape[1] - 1, cx // fq)]), float(bbg[min(bbg.shape[0] - 1, cy // fq), min(bbg.shape[1] - 1, cx // fq)])
            cm, gm = float(np.hypot(ca, cb)), float(np.hypot(ga, gb))
            # un colore DIVERSO da quello del fondo (penna blu su carta giallina) o un colore su una foto neutra
            cos_ = (ca * ga + cb * gb) / max(1e-3, cm * gm)
            if (cm > 3.0 and gm > 2.0 and cos_ < 0.3) or (gm <= 2.0 and cm > 6.0) or (cm > 12.0 and cm > 2.5 * gm + 4.0):
                skipped['colore'] += 1; continue
        k2 = ls2[cy, cx] if lab[cy, cx] == j else 0
        if k2 and max(ss2[k2, 2], ss2[k2, 3]) > max(2.5 * max(w, h), 1.6 * px_mm) and max(w, h) < 2.5 * px_mm:
            skipped['pezzo'] += 1; continue
        if float(busy[cy, cx]) / float(wn * wn) > 0.01: continue
        if not large[j] and float(near_big[cy, cx]) > 0.004 * wn * wn: continue
        if float(struct[cy, cx]) > 5.0 * strength: continue
        sg = res[cy, cx] if lab[cy, cx] == j else res[y:y + h, x:x + w][lab[y:y + h, x:x + w] == j].mean()
        if float((lit if sg > 0 else shade)[cy, cx]) > 0.008 * strength: continue
        if a <= a_max and max(w, h) <= 1.6 * px_mm:
            keep[j] = True; spots += 1; continue
        if max(w, h) >= 2.5 * px_mm and a <= 40 * px_mm * px_mm:
            sub = (lab[y:y + h, x:x + w] == j).astype(np.uint8)
            if cv2.distanceTransform(sub, cv2.DIST_L2, 3).max() <= w_thin / 2 + 0.5:
                keep[j] = True; scratches += 1                    # ...e lungo
    tenuti = []
    if skip:
        pm = max(2, int(0.5 * px_mm))
        for j in np.where(keep)[0]:
            x, y, w, h = st[j, 0], st[j, 1], st[j, 2], st[j, 3]
            for sx, sy in skip:
                if x - pm <= sx <= x + w + pm and y - pm <= sy <= y + h + pm:
                    keep[j] = False; tenuti.append([int(x + w // 2), int(y + h // 2), int(max(w, h))]); break
    mask = keep[lab].astype(np.uint8) * 255
    added = []
    for e_ in (extra or [])[:400]:
        try:
            ex, ey, er = int(round(e_[0])), int(round(e_[1])), max(1, int(round(e_[2])))
            if 0 <= ex < W and 0 <= ey < H:
                cv2.circle(mask, (ex, ey), er, 255, -1); added.append([ex, ey, 2 * er])
        except Exception:
            continue
    if added and alpha is not None: mask[alpha < 128] = 0
    if info is not None:
        info.update(puntini=spots, graffi=scratches, pct=round(float((mask > 0).mean()) * 100, 3), lasciati=skipped)
        # dove: per segnarli nel confronto prima/dopo (al massimo 600)
        info['punti'] = [[int(st[j, 0] + st[j, 2] // 2), int(st[j, 1] + st[j, 3] // 2), int(max(st[j, 2], st[j, 3]))]
                         for j in np.where(keep)[0][:600]]
        info['tenuti'] = tenuti; info['aggiunti'] = added
    if not mask.any(): return img
    mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    return _fill(img, mask, max(2, int(round(0.25 * px_mm))), grain)


def _fill(img, mask, rad, grain=True):
    """(4.14) a pezzi, solo attorno a ogni difetto: il riempimento e' liscio (inpaint), poi gli si rimette sopra la GRANA
    presa dalla foto accanto, cosi' la toppa non diventa una macchia di plastica su una pellicola o una carta granulosa"""
    mx = _mx(img)
    H, W = img.shape[:2]
    out = img.copy()
    n2, lab2, st2, _ = cv2.connectedComponentsWithStats((mask > 0).astype(np.uint8), 8)
    pad = rad * 3 + 6
    for j in range(1, n2):
        x, y, w, h, _a = st2[j]
        y0, y1, x0, x1 = max(0, y - pad), min(H, y + h + pad), max(0, x - pad), min(W, x + w + pad)
        m = ((lab2[y0:y1, x0:x1] == j) * 255).astype(np.uint8)
        src = np.ascontiguousarray(img[y0:y1, x0:x1, :3])
        if img.dtype == np.uint8:
            fill = cv2.inpaint(src, m, rad, cv2.INPAINT_TELEA)
        else:
            fill = np.stack([cv2.inpaint(np.ascontiguousarray(src[..., c]), m, rad, cv2.INPAINT_TELEA) for c in range(3)], -1)
        if grain: fill = _regrain(src, fill, m > 0, max(w, h), mx)
        out[y0:y1, x0:x1, :3] = fill
    return out


def _regrain(src, fill, m, size, mx):
    """la grana fine della foto intorno al difetto, ricopiata dentro la toppa (spostata di poco, dove la foto e' sana)"""
    f = src.astype(np.float32)
    hp = f - cv2.GaussianBlur(f, (0, 0), 1.2)
    out = fill.astype(np.float32)
    have = np.zeros(m.shape, bool)
    d = int(size) + 4
    for dy, dx in ((0, d), (0, -d), (d, 0), (-d, 0), (d, d), (-d, -d), (d, -d), (-d, d)):
        sm = np.roll(m, (dy, dx), axis=(0, 1)); sh = np.roll(hp, (dy, dx), axis=(0, 1))
        ok = np.ones(m.shape, bool)                         # niente pixel arrivati dall'altro lato (np.roll gira)
        if dy > 0: ok[:dy, :] = False
        elif dy < 0: ok[dy:, :] = False
        if dx > 0: ok[:, :dx] = False
        elif dx < 0: ok[:, dx:] = False
        take = m & ~have & ~sm & ok
        out[take] += sh[take]
        have |= take
        if have[m].all(): break
    return np.clip(out, 0, mx).astype(src.dtype)


def dust_film(img, dpi, strength=1.0, info=None, neg=True):
    """(4.37) polvere e peli su un fotogramma di pellicola GIA' CONVERTITO, quando l'infrarosso non c'e' (bianco e nero
    all'argento, Kodachrome, scanner senza IR). Sul negativo un granello ferma la luce: nel positivo diventa un puntino
    CHIARO e netto, un pelo una riga chiara sottile (sulla diapositiva il contrario: scuri).
    Si cercano le cose piu' strette di ~0,25 mm sulla pellicola che spiccano sulla grana del posto (top-hat), con due
    soglie: un seme forte e i pixel deboli attaccati, cosi' i peli vengono interi. Restano fuori le cose grandi della
    foto, i dettagli spessi e tutto quello che non ha un seme forte. Prima (4.14) si usava la pulizia delle stampe
    'ingrandita': sui fotogrammi veri lasciava quasi tutto (6 puntini su un 35 mm che ne aveva centinaia)."""
    if img is None or img.ndim != 3: return img
    mx = _mx(img)
    L = cv2.cvtColor((img[..., :3].astype(np.float32) / mx).astype(np.float32), cv2.COLOR_BGR2GRAY)
    if not neg: L = 1.0 - L
    pxmm = float(dpi) / 25.4
    r = max(2, int(round(0.12 * pxmm)))
    sc = max(1.0, r / 20.0)                                    # alta risoluzione: la ricerca si fa su una copia ridotta
    Ls = cv2.resize(L, None, fx=1 / sc, fy=1 / sc, interpolation=cv2.INTER_AREA) if sc > 1 else L
    rs = max(2, int(round(r / sc)))
    th = Ls - cv2.morphologyEx(Ls, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rs + 1, 2 * rs + 1)))
    pm = pxmm / sc
    w = max(15, int(1.5 * pm) | 1)                             # grana del posto su ~1,5 mm
    med = cv2.blur(th, (w, w))
    dev = np.sqrt(np.maximum(cv2.blur(th * th, (w, w)) - med * med, 0)) + 1e-4
    z = (th - med) / dev
    k = 7.0 / max(0.5, float(strength))
    strong = ((z > k) & (th > 0.05)).astype(np.uint8)
    # peli deboli: una riga sottile e LUNGA che spicca un po' meno sulla grana e' comunque un pelo (la grana fa puntini,
    # non righe di mezzo millimetro)
    mid = ((z > 4.0) & (th > 0.025)).astype(np.uint8)
    nm_, lm_, sm_, _c = cv2.connectedComponentsWithStats(mid, 8)
    if nm_ > 1:
        dtm = cv2.distanceTransform(mid, cv2.DIST_L2, 3)
        ln = np.zeros(nm_, bool)
        for j in np.where(np.maximum(sm_[:, 2], sm_[:, 3]) >= 0.4 * pxmm / sc)[0]:
            if j == 0: continue
            x, y, ww, hh, a = sm_[j]
            tk = float(dtm[y:y + hh, x:x + ww][lm_[y:y + hh, x:x + ww] == j].max())
            if tk <= 0.04 * pxmm / sc + 1.5 and a <= 3.0 * max(ww, hh) * (tk + 1): ln[j] = True
        strong |= ln[lm_].astype(np.uint8)
    weak = ((z > 2.5) & (th > 0.02)).astype(np.uint8)
    # i deboli contano solo vicino a un seme forte (la coda di un pelo, non la pelliccia chiara accanto)
    weak &= cv2.dilate(strong, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    weak |= strong
    n, lab, st, _ = cv2.connectedComponentsWithStats(weak, 8)
    dt = cv2.distanceTransform(weak, cv2.DIST_L2, 3)
    keep = np.zeros(n, bool); spots = hairs = 0
    for j in range(1, n):
        x, y, ww, hh, a = st[j]
        if a < 2: continue
        sub = lab[y:y + hh, x:x + ww] == j
        thick = float(dt[y:y + hh, x:x + ww][sub].max())
        ext = max(ww, hh)
        if ext <= 0.5 * pm and thick <= 0.1 * pm + 1.0:                       # granello (fino a ~0,5 mm sulla pellicola)
            keep[j] = True; spots += 1
        elif thick <= 0.04 * pm + 1.5 and ext >= 6 * thick and ext <= 15 * pm:  # pelo o graffio: sottile e lungo
            keep[j] = True; hairs += 1
    m = keep[lab].astype(np.uint8)
    m = cv2.dilate(m, np.ones((3, 3), np.uint8))
    if sc > 1: m = cv2.resize(m, (L.shape[1], L.shape[0]), interpolation=cv2.INTER_NEAREST)
    if info is not None:
        info.update(puntini=spots, graffi=hairs, pct=round(float(m.mean()) * 100, 3))
    if not m.any(): return img
    m = cv2.dilate(m * 255, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    return _fill(img, m, max(2, int(round(0.03 * pxmm))), True)


def _carta(Ls):
    """(5.08) un OGGETTO DI CARTA (busta, lettera, cartolina dal lato scritto, biglietto), non una foto: quasi tutto e' la
    stessa carta (il 90% dei punti a meno di 8 livelli dalla carta) e i toni stanno in poco spazio. Nelle foto, anche
    sbiadite, al massimo il 84% e' cosi' (CS_0709); nelle buste e nelle cartoline il 97-99% (CS_0568, CS_0727, CS_0728)."""
    med = float(np.median(Ls))
    p5, p95 = np.percentile(Ls, (5, 95))
    piatta = float((np.abs(Ls - med) < 8).mean())
    return piatta >= 0.9 and (p95 - p5) <= 20, med, piatta


def _rettangolo(alpha):
    """(5.08) quanto la forma ritagliata riempie il suo rettangolo: le foto ~1 (anche con gli angoli smussati, 0,97-0,99),
    un sottobicchiere rotondo 0,79, una scatola aperta o un pezzo strappato molto meno."""
    if alpha is None: return 1.0
    sm = cv2.resize(alpha, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA) > 128
    cs, _ = cv2.findContours(sm.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cs: return 1.0
    c = max(cs, key=cv2.contourArea)
    (_, _), (w, h), _ = cv2.minAreaRect(c)
    return float(cv2.contourArea(c) / max(1.0, w * h))


FINE = threading.local()                          # FINE.on = True: L*a*b* preciso (il lavoro a 16 bit di core._rest_16)


def _lab(f):
    """BGR 0..1 float -> L*a*b*. (5.32) COLOR_BGR2LAB di OpenCV passa da una tabella: la luminosita' esce a ~500 gradini, quanti
    ne bastano a un file a 8 bit ma non a uno a 16. Col lavoro a 16 bit la luce lineare si calcola qui, poi il conto e' esatto"""
    if not getattr(FINE, 'on', False): return cv2.cvtColor(f, cv2.COLOR_BGR2LAB)
    out = np.empty_like(f)
    for y in range(0, f.shape[0], 512):
        x = f[y:y + 512]; out[y:y + 512] = cv2.cvtColor(np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32), cv2.COLOR_LBGR2LAB)
    return out


def _posa(lo, hi, g, out_lo, out_hi):
    """(5.08) dove va il nero dopo i livelli. Con tutto il guadagno che serve, il nero va a out_lo e il bianco a out_hi.
    Se il guadagno e' limitato, i toni si allargano attorno al loro centro, senza uscire da out_lo..out_hi: prima il nero
    andava sempre a out_lo e il bianco restava molto piu' in basso (CS_0728: la carta da L 85 a L 35, busta nera)."""
    w = (hi - lo) * g
    c = (lo + hi) / 2.0
    return float(np.clip(c - w / 2.0, out_lo, max(out_lo, out_hi - w)))


def fade(img, alpha, info=None, back=False):
    """-> copia con i colori riportati: livelli per canale sulla carta (0,4%-99,6%), guadagno limitato, saturazione
    ripresa con misura. Bianco e nero / seppia: solo i livelli della luminosita', il tono resta.
    (5.08) Piu' delicato: un oggetto di carta (busta, lettera) ha solo un ritocco leggero e tiene il suo colore; con il
    guadagno limitato i toni si allargano attorno al loro centro (non si scurisce mai tutta la foto); guadagni massimi
    piu' bassi (bianco e nero 1,8 -> 1,5; colore 2,6 -> 2,0; saturazione 1,3 -> 1,2); un oggetto a colori non rettangolare
    (sottobicchiere, scatola) ha solo un po' di luce e tiene i suoi colori."""
    if img is None or img.ndim != 3: return img
    mx = _mx(img)
    f = img[..., :3].astype(np.float32) / mx
    sel = (alpha > 250) if alpha is not None else np.ones(img.shape[:2], bool)
    if sel.sum() < 1000: return img
    step = max(1, int(np.sqrt(sel.sum() / 400000)))            # percentili su un campione: veloce anche a 2400 dpi
    px = f[::step, ::step][sel[::step, ::step]]
    lab = _lab(f)
    ab = lab[..., 1:][::step, ::step][sel[::step, ::step]]
    # bianco e nero (anche su carta ingiallita o virata seppia): il colore e' quasi lo stesso dappertutto
    mono = float(np.sqrt(ab.var(0).sum())) < 6.0
    if back:
        # (3.63) RETRO: e' carta con scrittura sopra. Si riprende il contrasto (carta piu' chiara, inchiostro piu'
        # scuro) e cala un po' l'ingiallimento; i colori di penne e timbri restano.
        Lc = lab[..., 0]
        Ls = Lc[::step, ::step][sel[::step, ::step]]
        # il bianco e' la CARTA (quasi tutto il retro): va a ~95; il contrasto cresce attorno a lei, con misura
        # (anche le macchie della carta crescono)
        hi = float(np.percentile(Ls, 90)); lo = float(np.percentile(Ls, 0.1))
        g = float(np.clip(87.0 / max(1.0, hi - lo), 1.0, 1.35))
        lab2 = lab.copy(); lab2[..., 0] = np.clip(95.0 - (hi - Lc) * g, 0, 100)
        pa, pb = np.median(ab, 0)                                  # il colore della carta (la maggior parte del retro)
        lab2[..., 1] -= 0.5 * pa; lab2[..., 2] -= 0.5 * pb         # meta' dell'ingiallimento via, il resto com'e'
        out = cv2.cvtColor(lab2, cv2.COLOR_LAB2BGR)
        if info is not None: info.update(tipo='retro', guadagno=round(g, 2), carta=round(hi, 1), nero=round(lo, 1), giallo_tolto=50,
                                          carta_ab=[round(float(pa), 1), round(float(pb), 1)])
        res = img.copy()
        res[..., :3] = (np.clip(out, 0, 1) * mx + 0.5).astype(img.dtype)
        return res
    Lc = lab[..., 0]
    Ls = Lc[::step, ::step][sel[::step, ::step]]
    carta, med, piatta = _carta(Ls)
    if carta:
        # (5.08) OGGETTO DI CARTA: un ritocco appena. La carta un po' piu' chiara (al massimo +3, mai oltre 93),
        # inchiostro e segni un po' piu' scuri (x1,12 attorno alla carta). Il colore resta tutto: il giallo della carta,
        # l'arancio di una busta, il rosa della fodera sono l'oggetto, non uno sbiadimento.
        g = 1.12
        dopo = float(min(93.0, max(med, med + 3.0)))
        Ln = dopo + (Lc - med) * g
        Ln = np.where(Ln > 96.0, 96.0 + (Ln - 96.0) * 0.25, Ln)    # le alte si piegano, non bruciano
        lab2 = lab.copy(); lab2[..., 0] = np.clip(Ln, 0, 100)
        out = cv2.cvtColor(lab2, cv2.COLOR_LAB2BGR)
        if info is not None: info.update(tipo='carta', guadagno=g, carta=round(med, 1), carta_dopo=round(dopo, 1),
                                          piatta=round(piatta, 2), giallo_tolto=0)
    elif not mono and (rett := _rettangolo(alpha)) < 0.93:
        # (5.08) OGGETTO A COLORI (non rettangolare: sottobicchiere, scatola, pezzo ritagliato): i suoi colori sono veri,
        # non sbiaditi (CS_0711 diventava giallo, CS_0697 giallo fluo). Solo un po' di luce: i livelli della luminosita'
        # con poco guadagno (al massimo x1,25), attorno al centro dei toni; il colore resta com'e'.
        lo, hi = np.percentile(Ls, 0.4), np.percentile(Ls, 99.6)
        g = float(min(1.25, max(1.0, 92.0 / max(1.0, hi - lo))))
        nero = _posa(lo, hi, g, 3.0, 95.0)
        lab2 = lab.copy(); lab2[..., 0] = np.clip((Lc - lo) * g + nero, 0, 100)
        out = cv2.cvtColor(lab2, cv2.COLOR_LAB2BGR)
        if info is not None: info.update(tipo='oggetto', guadagno=round(g, 2), nero=round(float(lo), 1), bianco=round(float(hi), 1),
                                          nero_dopo=round(nero, 1), bianco_dopo=round(float(nero + (hi - lo) * g), 1), forma=round(rett, 2))
    elif mono:
        lo, hi = np.percentile(Ls, 0.4), np.percentile(Ls, 99.6)
        g = min(1.5, 92.0 / max(1.0, hi - lo))
        nero = _posa(lo, hi, g, 3.0, 95.0)
        Ln = np.clip((Lc - lo) * g + nero, 0, 100)
        lab2 = lab.copy(); lab2[..., 0] = Ln
        # il tono resta (virata seppia), ma l'ingiallimento della carta cala: 70% del colore di prima (era 60%)
        lab2[..., 1] *= 0.7; lab2[..., 2] *= 0.7
        out = cv2.cvtColor(lab2, cv2.COLOR_LAB2BGR)
        if info is not None: info.update(tipo='bianco e nero / seppia', guadagno=round(g, 2), nero=round(float(lo), 1), bianco=round(float(hi), 1),
                                          nero_dopo=round(nero, 1), bianco_dopo=round(float(nero + (hi - lo) * g), 1), giallo_tolto=30)
    else:
        out = np.empty_like(f); gains = []; los = []; his = []; neri_dopo = []; bianchi_dopo = []
        lo3 = [float(np.percentile(px[:, c], 0.4)) for c in range(3)]
        hi3 = [float(np.percentile(px[:, c], 99.6)) for c in range(3)]
        # (4.93, CS_0719) un canale che non scende mai (carte da gioco rosse: il rosso non va sotto 196) non e' una
        # dominante da sbiadimento: e' il colore vero dell'oggetto. Nelle foto sbiadite il nero dei tre canali differisce
        # di 5-12 livelli; qui si concede fino a 15 sopra il nero piu' basso, oltre e' colore e resta (4.94: era 30,
        # troppo per sottobicchieri e carte stampate: CS_0711 diventava giallo).
        lmin = min(lo3); limitato = False
        for c in range(3):
            if lo3[c] > lmin + 0.06: lo3[c] = lmin + 0.06; limitato = True
        g3 = [0.97 / max(0.02, hi3[c] - lo3[c]) for c in range(3)]
        # e nessun canale spinto molto piu' degli altri (nelle foto vere al massimo ~1,3 volte): niente viraggi
        gmin = min(g3)
        if max(g3) > gmin * 1.6: g3 = [min(g, gmin * 1.6) for g in g3]; limitato = True
        # (5.08) al massimo x2 (era x2,6, canale per canale): se serve di piu', tutti e tre i canali calano INSIEME, cosi'
        # il bianco resta neutro (prima il canale fermato a 2,6 restava indietro e la foto prendeva una dominante)
        k = min(1.0, 2.0 / max(g3)); g3 = [g * k for g in g3]
        # (5.08) con il guadagno limitato il bianco restava sotto 251 e tutta la foto si scuriva: ora i tre canali salgono
        # insieme (stesso spostamento per tutti, i colori non cambiano) fino a riportare il centro dei toni dov'era,
        # senza far bruciare il canale piu' alto. Con tutto il guadagno che serviva lo spostamento e' zero, come prima.
        hi_o = [(hi3[c] - lo3[c]) * g3[c] + 0.015 for c in range(3)]
        c_in = float(np.mean([(lo3[c] + hi3[c]) / 2 for c in range(3)]))
        c_out = float(np.mean([(0.015 + h) / 2 for h in hi_o]))
        sposta = float(np.clip(c_in - c_out, 0.0, max(0.0, 0.985 - max(hi_o))))
        for c in range(3):
            lo, hi, g = lo3[c], hi3[c], g3[c]
            gains.append(round(g, 2)); los.append(round(lo * 255, 1)); his.append(round(hi * 255, 1))
            neri_dopo.append(round((0.015 + sposta) * 255, 1)); bianchi_dopo.append(round((hi_o[c] + sposta) * 255, 1))
            out[..., c] = (f[..., c] - lo) * g + 0.015 + sposta
        out = np.clip(out, 0, 1)
        lab2 = _lab(out)
        ch2 = np.hypot(lab2[..., 1], lab2[..., 2])[::step, ::step][sel[::step, ::step]]
        s = float(np.clip(18.0 / max(4.0, float(np.median(ch2))), 1.0, 1.2))   # saturazione: solo se e' rimasta spenta
        lab2[..., 1] *= s; lab2[..., 2] *= s
        out = cv2.cvtColor(lab2, cv2.COLOR_LAB2BGR)
        if info is not None:
            info.update(tipo='colore', guadagni_bgr=gains, saturazione=round(s, 2), neri_bgr=los, bianchi_bgr=his,
                        neri_dopo_bgr=neri_dopo, bianchi_dopo_bgr=bianchi_dopo)
            if limitato: info.update(colore_vero_protetto=True)
    res = img.copy()
    res[..., :3] = (np.clip(out, 0, 1) * mx + 0.5).astype(img.dtype)
    return res


REG_KEYS = ('espo', 'contrasto', 'alte', 'ombre', 'bianchi', 'neri', 'temp', 'tinta', 'sat', 'vivid')


def adjust(img, alpha, reg):
    """(4.80) REGOLAZIONI A MANO DEL PANNELLO R, come il pannello Base di Lightroom, sopra il restauro automatico.
    reg: espo (stop, -2..+2), contrasto, alte (luci), ombre, bianchi, neri, temp, tinta, sat, vivid (-100..+100).
    Si lavora in L*a*b* (la luce separata dal colore): le luci/ombre/bianchi/neri sono curve morbide sulla luminosita'
    (maschere sfumate per zona, niente tagli netti), la temperatura e la tinta spostano b* e a*, la saturazione e la
    vividezza scalano il colore (la vividezza di piu' dove e' spento, poco sui toni pelle gia' saturi)."""
    if img is None or img.ndim != 3 or not reg or not any(float(reg.get(k, 0) or 0) for k in REG_KEYS): return img
    # (5.34) a strisce: gli stessi conti punto per punto, ma sulla foto intera non servono piu' decine di copie da centinaia di MB, e i processori lavorano insieme
    from concurrent.futures import ThreadPoolExecutor
    mx = _mx(img); res = img.copy(); fine = getattr(FINE, 'on', False)
    def striscia(y):
        FINE.on = fine; res[y:y + 128, :, :3] = _adjust(img[y:y + 128], reg, mx)
    with ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as ex: list(ex.map(striscia, range(0, img.shape[0], 128)))
    return res


def _adjust(img, reg, mx):
    f = np.clip(img[..., :3].astype(np.float32) / mx, 0, 1)
    gv = lambda k: float(reg.get(k, 0) or 0)
    ev = float(np.clip(gv('espo'), -3, 3))
    if ev:
        lin = np.where(f <= 0.04045, f / 12.92, ((f + 0.055) / 1.055) ** 2.4) * (2.0 ** ev)
        lin = lin / (1.0 + np.maximum(0, lin - 1.0))                 # le alte si piegano invece di bruciare
        f = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.maximum(lin, 0), 1 / 2.4) - 0.055)
        f = np.clip(f, 0, 1).astype(np.float32)
    lab = _lab(f)
    L = lab[..., 0] / 100.0
    def ss(a, b, x):                                               # smoothstep
        t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)
    c = gv('contrasto') / 100.0
    if c:
        k = 1 + 1.2 * c if c > 0 else 1 + 0.7 * c
        L = 0.5 + (L - 0.5) * k * (1 - (abs(c) * 0.35) * np.abs(L - 0.5) * 2) if c > 0 else 0.5 + (L - 0.5) * k
    h = gv('alte') / 100.0
    if h: L = L + h * 0.22 * ss(0.45, 0.95, L) * (1 - ss(0.97, 1.0, L) * 0.5)
    o = gv('ombre') / 100.0
    if o: L = L + o * 0.22 * (1 - ss(0.05, 0.55, L)) * ss(0.0, 0.08, L + 0.08)
    w = gv('bianchi') / 100.0
    if w: L = L + w * 0.12 * ss(0.65, 1.0, L)
    n = gv('neri') / 100.0
    if n: L = L + n * 0.12 * (1 - ss(0.0, 0.35, L))
    lab[..., 0] = np.clip(L, 0, 1) * 100.0
    t, ti = gv('temp') / 100.0, gv('tinta') / 100.0
    if t: lab[..., 2] += t * 18.0; lab[..., 1] += t * 2.0
    if ti: lab[..., 1] += ti * 16.0
    sa, vi = gv('sat') / 100.0, gv('vivid') / 100.0
    if sa or vi:
        ch = np.hypot(lab[..., 1], lab[..., 2])
        fac = (1 + sa) * (1 + vi * (1 - np.clip(ch / 45.0, 0, 1)))
        lab[..., 1] *= fac; lab[..., 2] *= fac
    out = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    return (np.clip(out, 0, 1) * mx + 0.5).astype(img.dtype)
