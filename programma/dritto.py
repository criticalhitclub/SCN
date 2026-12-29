"""SCN - CUT > WHOLE (5.34): tutto il vetro in un file solo, raddrizzato, senza tagliare niente.

Serve per i fogli grandi quanto il vetro: la carta arriva ai bordi (o li passa) e non c'e' niente da scontornare.
  - misura   l'angolo del foglio, solo da qualcosa che si vede: i bordi della carta sul vetro, se no le righe del contenuto
             (testo, righe stampate, riquadri: la maschera dell'inchiostro e' quella di documenti.py). Se non e' sicuro: niente angolo
  - gira     una sola trasformazione dalla scansione piena, con la tela che si allarga: ogni punto scansionato resta. I triangoli
             agli angoli sono di un colore solo, misurato sul coperchio o sul bordo della scansione
Il motore dello scontorno (engine.py) non c'entra e non cambia."""
import numpy as np, cv2
import documenti

DPI = 150.0            # si misura qui: su un A4 0,05 gradi sono piu' di un pixel da un lato all'altro
MAX = 10.0             # un foglio grande quanto il vetro non puo' stare piu' storto di cosi'
MAX_RIGHE = 5.0        # dalle sole righe, senza un bordo che lo confermi: oltre, piu' facile che sia storto il disegno
MIN = 0.05             # sotto, e' gia' dritto: non si ricampiona niente
ACCORDO = 0.4          # gradi fra due lati dello stesso foglio (la carta non e' sempre in squadra)


def _segmenti(g):
    r = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD).detect(g)[0]
    return np.zeros((0, 4), np.float32) if r is None else r.reshape(-1, 4)


def _lato(g, col, seg, mm):
    """il bordo della carta vicino al lato ALTO dell'immagine: una riga lunga e dritta con fuori solo il coperchio -> (gradi, mm, colore fuori, quota, m, q: y = m x + q) o None"""
    H, W = g.shape; s = seg.copy(); gira = s[:, 0] > s[:, 2]; s[gira] = s[gira][:, [2, 3, 0, 1]]
    dx, dy = s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]; lun = np.hypot(dx, dy); ym = (s[:, 1] + s[:, 3]) / 2
    ok = (np.abs(np.degrees(np.arctan2(dy, np.maximum(dx, 1e-3)))) < MAX + 3) & (lun > 2 * mm) & (ym < 0.25 * H); s, lun = s[ok], lun[ok]
    if not len(s): return None
    migliori = []
    for i in np.argsort(-lun)[:25]:
        m = (s[i, 3] - s[i, 1]) / max(1.0, s[i, 2] - s[i, 0]); q = s[i, 1] - m * s[i, 0]
        for tol in (1.0, 0.6, 0.4):                                         # i tratti in fila con questo, e la retta rifatta su tutti
            d = np.maximum(np.abs(m * s[:, 0] + q - s[:, 1]), np.abs(m * s[:, 2] + q - s[:, 3])) < tol * mm
            if not d.any(): break
            x, y, w = np.r_[s[d, 0], s[d, 2]], np.r_[s[d, 1], s[d, 3]], np.sqrt(np.r_[lun[d], lun[d]])
            if np.ptp(x) < 10 * mm: break
            m, q = np.polyfit(x, y, 1, w=w)
        else:
            vista = np.zeros(W, bool)
            for a, b in zip(s[d, 0], s[d, 2]): vista[max(0, int(a)):int(b) + 1] = True
            migliori.append((int(vista.sum()), float(m), float(q)))
    for n, m, q in sorted(migliori, reverse=True)[:6]:
        a = float(np.degrees(np.arctan(m))); x = np.arange(W); y = m * x + q
        dentro = (y > 0) & (y < H); lungo = int(dentro.sum())
        if n < 40 * mm or n < 0.5 * lungo or abs(a) > MAX: continue
        if abs(a) < 0.1 and max(q, y[-1]) < 4 * mm: continue               # la battuta del vetro: sempre dritta, non dice niente del foglio
        # fuori dalla riga, fino a 4 mm, dev'esserci solo il coperchio: tutto dello stesso colore. Di un foglio grande quanto il vetro se ne
        # vede solo uno spicchio sottile
        for da, su, basta in ((1.0, 1.0, 60), (0.5, 0.3, 25)):
            F = []
            for d in np.arange(da, 4.01, 0.25) * mm:
                yy = np.rint(y - d).astype(int); v = (yy >= int(su * mm)) & (yy < H); F.append(col[yy[v], x[v]])
            F = np.concatenate(F)
            if len(F) >= basta * mm: break
        else: continue
        med = np.median(F, 0); lontani = np.abs(F.astype(np.int16) - med).max(1) > 14
        if lontani.mean() > 0.06: continue
        return a, n / mm, med, n / W, m, q
    return None


def bordi(bgr, dpi):
    """i lati della carta che si vedono sul vetro -> [(lato, gradi, mm, colore del coperchio, quota del lato)]. Gradi: quanto e' ruotato, positivo = orario"""
    mm = dpi / 25.4; out = []
    for k, nome in enumerate(('top', 'right', 'bottom', 'left')):
        im = np.ascontiguousarray(np.rot90(bgr, k)); g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        r = _lato(g, im, _segmenti(g), mm)
        if r:                                                               # (5.34) in fondo: due punti del lato, nei pixel di bgr (registro.py ci aggancia la griglia)
            H, W = g.shape; P = [(x, r[4] * x + r[5]) for x in (0.0, W - 1.0)]
            out.append((nome,) + r[:4] + tuple([(x, y), (H - 1 - y, x), (W - 1 - x, H - 1 - y), (y, W - 1 - x)][k] for x, y in P))
    return out


def righe(bgr, dpi):
    """l'angolo delle righe del contenuto -> (gradi, quanto sono nette) o None. Le due meta' dell'inchiostro devono dire lo stesso
    angolo: una fotografia, un disegno o una scritta di traverso non lo fanno"""
    m = documenti.ink_mask(bgr, dpi); b = int(round(3.4 / 25.4 * dpi)); m[:b] = 0; m[-b:] = 0; m[:, :b] = 0; m[:, -b:] = 0
    q = float(m.mean())
    if not 0.002 <= q <= 0.25: return None                                   # quasi vuota, o non e' inchiostro su carta
    trovati = []
    for asse in (0, 1):                                                     # righe da sinistra a destra, poi dall'alto in basso
        f = cv2.GaussianBlur((m if asse == 0 else np.ascontiguousarray(np.rot90(m))).astype(np.float32), (0, 0), 0.8); h, w = f.shape
        t = np.cumsum(f.sum(0)); q2 = int(np.searchsorted(t, t[-1] / 2))         # le due meta' dell'inchiostro, non del foglio: le righe possono stare da una parte sola
        def somme(a):                                                       # mezzo pixel di lato: se no a 0 gradi esatti, senza interpolare, vince sempre lo zero
            R = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0); R[:, 2] += 0.5; r = cv2.warpAffine(f, R, (w, h), flags=cv2.INTER_LINEAR)
            return r[:, :q2].sum(1), r[:, q2:].sum(1)
        def punti(a):
            s, d = somme(a); return [float((np.diff(v) ** 2).sum()) for v in (s + d, s, d)]
        A = np.arange(-MAX - 1, MAX + 1.01, 0.25); P = np.array([punti(a) for a in A]); i = int(P[:, 0].argmax())
        if abs(A[i]) > MAX_RIGHE: continue
        B = np.arange(A[i] - 0.5, A[i] + 0.501, 0.05); Q = np.array([punti(a) for a in B]); best = [float(B[j]) for j in Q.argmax(0)]
        fondo = np.median(P, 0) + 1e-6; netto = Q.max(0) / fondo
        mm = w / dpi * 25.4; tol = max(0.3, np.degrees(0.4 / mm)); via = max(1.5, np.degrees(4.0 / mm))      # su una pagina stretta un angolo si vede meno
        lontano = P[np.abs(A - A[i]) > via, 0].max()                        # un altro angolo quasi altrettanto buono: non si sa
        s = sum(somme(best[0])); on = s > 0.3 * s.max(); n = int(on[0]) + int((on[1:] & ~on[:-1]).sum())
        if netto[0] >= 4.3 and min(netto[1:]) >= 1.5 and Q[:, 0].max() > 1.6 * lontano and max(abs(best[1] - best[0]), abs(best[2] - best[0])) <= tol and n >= 3:
            trovati.append((best[0], float(netto[0])))
    if len(trovati) == 2 and abs(trovati[0][0] - trovati[1][0]) > ACCORDO: return None
    return max(trovati, key=lambda t: t[1]) if trovati else None


def misura(bgr, dpi):
    """-> dict: gradi (positivo = il foglio e' girato in senso orario; None = non si sa), da ('edges' / 'content' / ''), nota per il
    registro, coperchio (colore BGR visto fuori dal foglio, o None), lati (5.34): [(lato, gradi, due suoi punti in millimetri)]"""
    f = min(1.0, DPI / float(dpi)); s = cv2.resize(bgr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else bgr
    if min(s.shape[:2]) < 100: return {'gradi': None, 'da': '', 'fiducia': 'nessuna', 'lati': [], 'nota': 'troppo piccola', 'coperchio': None}
    L = bordi(s, dpi * f); r = righe(s, dpi * f); lid = np.median([x[3] for x in L], 0) if L else None
    nota = f"bordi: {', '.join(f'{n} {a:+.2f} ({mm:.0f} mm)' for n, a, mm, *_ in L) or 'nessuno'} · righe: {f'{r[0]:+.2f} (nette {r[1]:.1f})' if r else 'nessuna'}"
    def esce(a, da, fid): return {'gradi': None if a is None else float(a), 'da': da, 'fiducia': fid, 'nota': nota, 'coperchio': lid, 'lati': [(x[0], x[1], *((np.array(p) + .5) / (dpi * f) * 25.4 for p in x[5:7])) for x in L]}
    # il coperchio e' lo stesso tutto intorno: un lato con un altro colore fuori (un cielo, il margine di una foto) non e' un bordo del foglio
    if len(L) > 1:
        vic = [[y for y in L if np.abs(y[3] - x[3]).max() <= 20] for x in L]; L = max(vic, key=lambda v: (len(v), sum(y[2] for y in v)))
    media = lambda v: float(np.average([x[1] for x in v], weights=[x[2] for x in v]))
    coppie = [v for v in ([x for x in L if x[0] in n] for n in (('top', 'bottom'), ('left', 'right'))) if len(v) == 2 and abs(v[0][1] - v[1][1]) <= ACCORDO]
    if len(coppie) == 2:                                                    # stampa fuori squadra: valgono i lati lunghi, come nel taglio di sempre
        a, b = coppie; return esce(media(a + b) if abs(media(a) - media(b)) <= ACCORDO else media(max(a, b, key=lambda v: v[0][2] + v[1][2])), 'edges', 'alta')
    if coppie: return esce(media(coppie[0]), 'edges', 'alta' if r and abs(r[0] - media(coppie[0])) <= ACCORDO else 'media')
    gruppo = max(([y for y in L if abs(y[1] - x[1]) <= ACCORDO] for x in L), key=lambda g: (len(g), sum(y[2] for y in g)), default=[])
    if len(gruppo) == 2: return esce(media(gruppo), 'edges', 'media')
    forte = max(L, key=lambda x: x[2], default=None)                        # un lato solo ma visto per intero, e nessun altro cosi' lungo che dica diverso
    if forte and forte[4] >= 0.7 and forte[2] >= 80 and all(x is forte or x[2] < 0.7 * forte[2] for x in L) and (not r or abs(r[0] - forte[1]) <= ACCORDO):
        return esce(forte[1], 'edges', 'alta' if r else 'media')
    if L and r:                                                             # un lato solo, o lati discordi: vale se torna con il contenuto
        v = [x for x in L if abs(x[1] - r[0]) <= ACCORDO]
        if v: return esce(media(v), 'edges', 'alta')
        return esce(None, '', 'nessuna') if r[1] < 8 or len(L) > 1 else esce(r[0], 'content', 'media')      # righe nettissime contro un pezzo di bordo
    if r: return esce(r[0], 'content', 'alta' if r[1] >= 4 else 'media')
    return esce(None, '', 'nessuna')


def colore(img, dpi, lid=None):
    """il colore per i triangoli scoperti: il coperchio visto accanto al foglio, se no il bordo della scansione (fra 1 e 4 mm dai lati)"""
    n = img.shape[2] if img.ndim == 3 else 1
    if lid is not None: return [int(v) for v in np.rint((lid if n == 3 else [np.mean(lid)]) * np.float64(257 if img.dtype == np.uint16 else 1))]
    a, b = max(1, int(dpi / 25.4)), max(3, int(4 * dpi / 25.4)); c = img[a:-a, a:-a]; p = max(1, int(dpi / 50))
    F = np.concatenate([x[::p, ::p].reshape(-1, n) for x in (c[:b], c[-b:], c[:, :b], c[:, -b:])])
    return [int(v) for v in np.median(F, 0)]


def matrice(w, h, gradi):
    """-> (matrice dalla tela nuova alla scansione, larghezza, altezza): la tela tiene tutti e quattro gli angoli"""
    t = np.radians(gradi); c, s = np.cos(t), np.sin(t); W, H = int(np.ceil(w * abs(c) + h * abs(s))) + 2, int(np.ceil(w * abs(s) + h * abs(c))) + 2
    return np.array([[c, -s, (w - 1) / 2 - c * (W - 1) / 2 + s * (H - 1) / 2], [s, c, (h - 1) / 2 - s * (W - 1) / 2 - c * (H - 1) / 2]]), W, H


def gira(img, gradi, fondo):
    """raddrizza di 'gradi' con UNA trasformazione (Lanczos, come il taglio di sempre), a 8 o 16 bit. Si lavora a riquadri: con le scansioni
    oltre 32.000 pixel OpenCV non arriva, e la memoria resta quella del risultato"""
    h, w = img.shape[:2]; M, W, H = matrice(w, h, gradi); out = np.empty((H, W) + img.shape[2:], img.dtype); T = 4096
    fondo = np.float32(fondo).reshape(-1); top = np.iinfo(img.dtype).max
    for y0 in range(0, H, T):
        for x0 in range(0, W, T):
            x1, y1 = min(W, x0 + T), min(H, y0 + T); p = M @ np.array([[x0, x1, x0, x1], [y0, y0, y1, y1], [1, 1, 1, 1]], float)
            a0, b0 = (max(0, int(np.floor(v)) - 8) for v in p.min(1)); a1, b1 = min(w, int(p[0].max()) + 9), min(h, int(p[1].max()) + 9)
            if a1 - a0 < 1 or b1 - b0 < 1: out[y0:y1, x0:x1] = fondo; continue
            m = M.copy(); m[:, 2] = M @ np.array([x0, y0, 1.0]) - (a0, b0)
            r = cv2.warpAffine(np.ascontiguousarray(img[b0:b1, a0:a1]), m, (x1 - x0, y1 - y0), flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
            if p.min() < 1 or p[0].max() > w - 2 or p[1].max() > h - 2:         # un riquadro sul bordo: fuori dalla scansione il colore solo
                X, Y = np.arange(x0, x1, dtype=np.float64), np.arange(y0, y1, dtype=np.float64)[:, None]
                sx, sy = M[0, 0] * X + M[0, 1] * Y + M[0, 2], M[1, 0] * X + M[1, 1] * Y + M[1, 2]
                cop = np.clip(np.minimum(np.minimum(sx, w - 1 - sx), np.minimum(sy, h - 1 - sy)) + 1.0, 0, 1).astype(np.float32)      # 1 = scansione, 0 = triangolo
                if img.ndim == 3: cop = cop[..., None]
                k = (cop < 1).reshape(cop.shape[:2]); r[k] = np.clip(np.rint(r[k] * cop[k] + fondo * (1 - cop[k])), 0, top).astype(img.dtype) if img.ndim == 3 else np.clip(np.rint(r[k] * cop[k] + fondo[0] * (1 - cop[k])), 0, top).astype(img.dtype)
            out[y0:y1, x0:x1] = r
    return out
