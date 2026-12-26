"""SCN - (5.34) DIGITAL ICE dal canale infrarosso: polvere e graffi via dalla pellicola a colori e dalle diapositive.

E' il motore "filmscan" di TheTartalex (github.com/TheTartalex/gretag_masterflex, MIT), portato qui su OpenCV e a riquadri. La base e'
l'algoritmo di Digital ICE (Applied Science Fiction, Nikon Scan 4) come l'ha ricostruito openICE (github.com/marcinz606/openICE) e
riscritto nkscan (github.com/activexray/nkscan, src/dust.rs, MIT): stessi passi, stesse costanti, nomi compresi. Qui non c'e' codice di openICE.

I coloranti della pellicola sono quasi trasparenti all'infrarosso, polvere e graffi no. In densita': all'infrarosso si toglie il po' di
colorante rosso che ci passa (calibra), quello che resta dice quanta luce ha fermato la polvere (gate) e quanto fidarsi di ogni punto (w).
La foto si ricostruisce a quattro grandezze di dettaglio, pesate con quella fiducia, ridando la luce persa. Dove la polvere e' quasi opaca
sotto non c'e' piu' niente da ridare: li' si riempie dai bordi, con la grana di attorno (film.ir_clean).

A riquadri con l'orlo: stesso risultato dell'immagine intera, ma a 6400 dpi non servono 5 GB. Non vale per il bianco e nero
all'argento (l'argento ferma anche l'infrarosso) ne' per la Kodachrome."""
import numpy as np, cv2

M = 65535.0
TAU = 8847.23                                              # infrarosso sopra il quale la pellicola e' "chiara"
SLOPE_LIMIT, W_FLOOR, B_ANCHOR, PHI_ANCHOR, MIN3_DPI, GUADAGNO = 0.2, 0.02, 0.98, 0.065, 550, 1.25
LIVELLO_IR = 0.98                                          # dove si porta la pellicola chiara nell'infrarosso
# il profilo LS-5000 (kind 8), quello di serie di openICE
THETA, GAMMA, DITHER, CONTRAST_DPI, RAMP = 1.0, 1.1, (0.01, 0.99), 1600, -960.42
A = (((1.210, 1.090), (1.170, 1.080), (1.040, 0.960)), ((1.230, 1.130), (1.140, 1.050), (0.930, 0.840)), ((1.130, 1.040), (1.080, 1.020), (0.970, 0.890)))
ALPHA = (0.015, 0.015, 0.025)
LATO, ORLO = 1024, 16


def _ottagono(r_max, r_somma):
    y, x = np.mgrid[-r_max:r_max + 1, -r_max:r_max + 1]
    k = (np.abs(x) + np.abs(y) <= r_somma).astype(np.float32)
    return k / k.sum()


KERNEL = (_ottagono(4, 6), _ottagono(2, 3), (np.outer([1, 2, 1], [1, 2, 1]) / 16.0).astype(np.float32))


def densita(v): return (np.log2(np.asarray(v, np.float32) + 1.0) * np.float32(M / 16.0)).astype(np.float32)
def da_densita(d): return np.clip(np.rint(np.exp2(np.asarray(d, np.float32) * np.float32(16.0 / M)) - 1.0), 0, M)
def _ancora(f): return float(densita(np.float32(np.floor(M * f))))


def calibra(rosso, ir):
    """-> (quanto colorante rosso passa nell'infrarosso, densita' infrarossa della pellicola chiara); None se di chiaro non c'e' niente"""
    d_r, d_ir = densita(rosso), densita(ir); chiaro = ir > TAU
    if not chiaro.any(): return None
    w = ir.astype(np.float64) ** 2 * chiaro; den = w.sum()
    r_ref, ir_raw = float((w * d_r).sum() / den), float((w * d_ir).sum() / den); h, l = ir.shape[0] // 8 * 8, ir.shape[1] // 8 * 8
    if not h or not l: return None
    tess = lambda a: a[:h, :l].reshape(h // 8, 8, l // 8, 8).transpose(0, 2, 1, 3)
    ch = tess(chiaro).all(axis=(2, 3)); c = 0.0
    if ch.any():
        tr, ti, tirr = tess(d_r)[ch], tess(d_ir)[ch], tess(ir.astype(np.float32))[ch]; m_r, m_i, s_irr = tr.mean(axis=(1, 2)), ti.mean(axis=(1, 2)), tirr.sum(axis=(1, 2)); num = den2 = 0.0
        for dy in (0, 4):
            for dx in (0, 4):
                q_r, q_i = tr[:, dy:dy + 4, dx:dx + 4].mean(axis=(1, 2)) - m_r, ti[:, dy:dy + 4, dx:dx + 4].mean(axis=(1, 2)) - m_i
                with np.errstate(divide='ignore', invalid='ignore'): pend = q_i / q_r
                ok = np.isfinite(pend) & (np.abs(pend) <= SLOPE_LIMIT); peso = q_r.astype(np.float64) ** 2 * s_irr.astype(np.float64) ** 2
                num += float((pend[ok] * peso[ok]).sum()); den2 += float(peso[ok].sum())
        c = num / den2 if den2 > 0 else 0.0
    return c, (ir_raw - c * r_ref) / (1.0 - c)


def _correla(a, k): return cv2.filter2D(a, cv2.CV_32F, k, borderType=cv2.BORDER_REPLICATE)


def _sposta(a, dy, dx):
    """il punto a (y + dy, x + dx), coi bordi ripetuti"""
    H, W = a.shape
    if dy: a = a[np.clip(np.arange(H) + dy, 0, H - 1)]
    if dx: a = a[:, np.clip(np.arange(W) + dx, 0, W - 1)]
    return a


def _uniforme(n, canale):
    """0..1 fisso per punto e canale (Mix13 di Stafford, come nkscan): lo stesso fotogramma esce sempre uguale"""
    x = (n.astype(np.uint64) << np.uint64(2)) | np.uint64(canale)
    with np.errstate(over='ignore'):
        x = (x ^ (x >> np.uint64(30))) * np.uint64(0xbf58476d1ce4e5b9); x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94d049bb133111eb)
    return ((x ^ (x >> np.uint64(31))) & np.uint64(0x00ffffff)).astype(np.float32) / float(1 << 24)


def _riquadro(col, ir16, n, dpi, c, ir_ref):
    """col (H,W,3) e infrarosso, 0..65535 -> col ripulito. n = il numero di ogni punto nell'immagine intera"""
    d = [densita(col[..., k]) for k in range(3)]
    gate = (densita(ir16) - c * d[0]) / (1.0 - c) - (THETA + _ancora(1.0) - M)
    g3 = np.minimum(np.minimum(_sposta(gate, 0, -1), gate), _sposta(gate, 0, 1)) if dpi > MIN3_DPI else gate
    w = np.clip(1.0 + (ir_ref + _ancora(B_ANCHOR) - M - g3) / RAMP, W_FLOOR, 1.0).astype(np.float32)
    scuro = gate < _ancora(PHI_ANCHOR)                     # tutto scuro attorno: difetto troppo grande, Digital ICE "rinuncia"
    def e3(a, k, asse): return a & _sposta(a, *((-k, 0) if asse == 0 else (0, -k))) & _sposta(a, *((k, 0) if asse == 0 else (0, k)))
    ri, co = e3(e3(scuro, 1, 1), 3, 1), e3(e3(scuro, 1, 0), 3, 0)
    sel = np.flatnonzero((~(_sposta(ri, -4, 0) | _sposta(ri, 4, 0) | _sposta(co, 0, -4) | _sposta(co, 0, 4)) & (w < 1.0)).ravel())
    if not sel.size: return col
    P, C, L = [None] * 3 + [gate], [None] * 3 + [w], [[None] * 3 + [d[k]] for k in range(3)]; wg = w * gate; wd = [w * x for x in d]
    for l, k in enumerate(KERNEL):
        C[l] = _correla(w, k); inv = 1.0 / np.maximum(C[l], 1e-12); P[l] = _correla(wg, k) * inv
        for ch in range(3): L[ch][l] = _correla(wd[ch], k) * inv
    pr = lambda a: a.ravel()[sel]; lo, hi = [None], [None]
    for l in (1, 2, 3):
        banda = P[l] - P[l - 1]; b = pr(banda); lo.append(b); hi.append(b)
        if dpi > CONTRAST_DPI:
            for dy, dx in ((0, -1), (0, 1), (-1, 0), (1, 0)): v = pr(_sposta(banda, dy, dx)); lo[l] = np.minimum(lo[l], v); hi[l] = np.maximum(hi[l], v)
    fid = (None, np.minimum(2.0 * pr(C[1]), 1.0), pr(C[2]), pr(C[3]) ** 2); e0, e1 = _ancora(DITHER[0]), _ancora(DITHER[1]); acc = []; nn = pr(n)
    for ch in range(3):
        a = pr(L[ch][0]) + GAMMA * (ir_ref - pr(P[0]))
        for l in (1, 2, 3):
            det = (pr(L[ch][l]) - pr(L[ch][l - 1])) * GUADAGNO; ah, al = A[ch][l - 1]; neg = hi[l] < 0
            t0, t1 = np.where(neg, ah, al) * lo[l], np.where(neg, al, ah) * hi[l]
            a = a + np.where(det < t0, det - t0, np.where(det > t1, det - t1, 0.0)) * fid[l]
        dd = 4.0 / (e1 - e0) ** 2 * (a - e0) * (e1 - a) * (_uniforme(nn, ch) - 0.5) * ALPHA[ch] * a          # il rumore di Nikon sui punti rifatti
        acc.append((a + np.where((a > e0) & (a < e1) & (a + dd > e0) & (a + dd < e1), dd, 0.0)).astype(np.float32))
    ok = (acc[0] > 0) & (acc[1] > 0) & (acc[2] > 0); out = col.copy().reshape(-1, 3); s = sel[ok]
    for ch in range(3): out[s, ch] = np.maximum(da_densita(np.maximum(acc[ch][ok], pr(L[ch][3])[ok])), out[s, ch])       # la polvere toglie luce: si puo' solo ridarne
    return out.reshape(col.shape)


def pulisci(t, ir, dpi, info=None):
    """t (H,W,3) RGB in trasmissione 0..1 e l'infrarosso gia' sovrapposto -> (t ripulito, densita' persa nell'infrarosso punto per punto).
    Errore se l'infrarosso non serve: saturo, senza immagine, o la pulizia toccherebbe troppo (pellicola all'argento, Kodachrome)"""
    H, W = ir.shape; q = ir[::4, ::4]
    if float(np.median(q.std(axis=0))) < 1e-4: raise ValueError('the infrared channel has no picture')
    chiaro = float(np.percentile(q, 90))
    if chiaro < 1e-3: raise ValueError('the infrared channel is black')
    scala = LIVELLO_IR * M / chiaro; f16 = lambda a: np.clip(np.rint(a * scala), 0, M).astype(np.float32)
    p = max(1, int(round(dpi / 400.0))); h, l = H // p * p, W // p * p
    rid = lambda a: cv2.resize(a[:h, :l], (l // p, h // p), interpolation=cv2.INTER_AREA)
    cal = calibra(np.rint(rid(np.clip(t[..., 0], 0, 1) * np.float32(M))), np.rint(rid(f16(ir))))
    if cal is None: raise ValueError('no clear film in the infrared channel')
    c, ir_ref = cal; out = np.empty((H, W, 3), np.float32); cambiati = 0
    for y in range(0, H, LATO):
        for x in range(0, W, LATO):
            y0, x0, y1, x1 = max(0, y - ORLO), max(0, x - ORLO), min(H, y + LATO + ORLO), min(W, x + LATO + ORLO); ye, xe = min(H, y + LATO), min(W, x + LATO)
            col = np.clip(t[y0:y1, x0:x1], 0, 1).astype(np.float32) * np.float32(M)
            n = (np.arange(y0, y1, dtype=np.uint64)[:, None] * np.uint64(W) + np.arange(x0, x1, dtype=np.uint64)[None])
            r = _riquadro(col, f16(ir[y0:y1, x0:x1]), n, dpi, c, ir_ref); z = (slice(y - y0, ye - y0), slice(x - x0, xe - x0))
            cambiati += int((np.abs(r[z] - col[z]).max(2) > 0.002 * M).sum()); out[y:ye, x:xe] = r[z] / np.float32(M)
    if info is not None: info.update(motore='digital ice', diafonia_ciano=round(c, 3), cambiati_pct=round(100.0 * cambiati / (H * W), 3))
    if cambiati > 0.15 * H * W: raise ValueError(f'the cleaning would change {100.0 * cambiati / (H * W):.0f}% of the picture')
    return out, np.log10(chiaro / np.clip(ir, 1e-5, None)).astype(np.float32)
