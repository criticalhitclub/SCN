"""SCN - (5.34) ANIMAZIONE: il registro. Dove sta il foglio in questa passata, e di quanto va mosso un fotogramma, solo da segni che si vedono.

  posa      le celle di una griglia su una passata. I segni stampati (griglia.trova: crocette, o gli angoli dei riquadri), anche sotto una griglia messa a mano: la prima
            volta che si vedono la griglia li prende come riferimento ('rif'), con il loro angolo e il loro passo; da li' in poi ogni cella segue i suoi quattro. Senza segni
            i bordi della carta (dritto.py), se sono sicuri: angolo e posto. Se no la griglia resta dov'e'
  taglia    una cella, con un ricampionamento solo
  croci     le crocette di un'immagine qualsiasi, anche tre sole (griglia.trova vuole una griglia intera)
  verso     un foglio messo di traverso o capovolto: le stampe attorno alle celle (testata, numeri) contro quelle di un altro foglio della stessa animazione
  combacia  la rotazione e lo spostamento che portano delle crocette su altre: mai la scala, e niente se non tornano
Una griglia trovata da SCN e una messa a mano si tagliano allo stesso modo. Qui non si legge e non si scrive nessun file."""
import math
import numpy as np, cv2
import griglia as GR

DPI = 150.0                      # le crocette si cercano a questa misura
BRACCIO = (2.0, 12.0)            # millimetri: quanto puo' essere larga una crocetta
VICINA = .35                     # parti del passo: il centro di una cella a mano sta al massimo cosi' lontano da quello della cella fra le crocette
MISURA = .01                     # parti: di quanto i quattro segni possono allungare o accorciare un lato della cella (il carrello dello scanner). Oltre uno e' sbagliato, o non e' la stessa stampa
SQUADRA = 1.5                    # gradi: di quanto un angolo fra i quattro segni puo' non essere retto
CARTA = .7                       # millimetri: due lati opposti della carta che dicono posti diversi. Oltre non e' lo stesso foglio
TROVA = 1.0                      # millimetri: una crocetta di un fotogramma e' quella del primo se cade cosi' vicino
RESTO = .4                       # millimetri: quanto possono restare lontane in media. Oltre non e' la stessa stampa
GIRO = 12.0                      # gradi: un foglio piu' storto di cosi' non e' stato rimesso allo stesso posto
SFIORATA = 1.5                   # millimetri: con dei fotogrammi gia' tagliati, un rettangolo mosso di meno e' una mano che lo ha sfiorato, o il passo misurato in un'altra passata: non e' una scelta
PASSO_SEGNI = True               # ogni cella allo stesso posto rispetto ai SUOI segni: restano la misura della cella, il margine e lo scarto medio del rettangolo; lo spazio lo dicono i segni


def rigido(P, Q):
    """la rotazione e lo spostamento che portano P su Q, ai minimi quadrati -> (gradi, x, y): Q = gira(P, gradi) + (x, y)"""
    P, Q = np.asarray(P, float), np.asarray(Q, float); p, q = P.mean(0), Q.mean(0); a, b = P - p, Q - q; t = math.degrees(math.atan2((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum(), (a * b).sum())); s = q - gira(p, t); return t, float(s[0]), float(s[1])


def gira(p, a): c, s = math.cos(math.radians(a)), math.sin(math.radians(a)); return np.asarray(p, float) @ np.array([[c, s], [-s, c]])
def porta(p, T): return gira(p, T[0]) + [T[1], T[2]]
def _attorno_a(m, a): s = np.asarray(m, float) - gira(m, a); return a, float(s[0]), float(s[1])
def _mezzo(c): return [c[0] + c[2] / 2, c[1] + c[3] / 2]


def _col(q, p):
    """i punti p (millimetri) con la trasformazione di q, se ce l'ha"""
    if q[3] is None: return p
    p = np.c_[p, np.ones(len(p))] @ np.asarray(q[3]).T; return p[:, :2] / p[:, 2:]


def angoli(q, mis):
    """i quattro angoli sul vetro (millimetri) di una cella che posa ha messo in q"""
    w, h = mis; return _col(q, gira([[-w / 2, -h / 2], [w / 2, -h / 2], [-w / 2, h / 2], [w / 2, h / 2]], q[2]) + [q[0], q[1]])


# ---------------------------------------------------------------- la griglia su una passata
def _nodi(campo, g):
    """dove dovrebbero stare i segni attorno a ogni cella: {(colonna, riga, angolo 0..3): (x, y)}"""
    w, h = GR.passo(campo, g); x, y, W, H = campo; K = [(i, j, t) for i in range(g['c']) for j in range(g['r']) for t in range(4)]
    return dict(zip(K, gira([(i * (w + g['gx']) + (t % 2) * w - W / 2, j * (h + g['gy']) + (t // 2) * h - H / 2) for i, j, t in K], g['a']) + [x + W / 2, y + H / 2]))


def _viste(t, g):
    """griglia.trova ha visto dei segni (non solo i disegni), e fanno le stesse colonne e righe?"""
    return bool(not t.get('perche') and t.get('nodi') and (t['g']['c'], t['g']['r']) == (g['c'], g['r']))


def _griglia_rif(g): r = g['rif']; return dict(g, gx=r['gx'], gy=r['gy'], a=r['a'], m=0, v='righe')


def _passi(campo, g): w, h = GR.passo(campo, g); return w + g['gx'], h + g['gy']


def sue(campo, g):
    """le celle di campo e g stanno sopra quelle fra i segni del loro riferimento? Ogni centro vicino al suo"""
    r, rg = g['rif']['campo'], _griglia_rif(g); d = gira(GR.centri(campo, dict(rg, gx=g['gx'], gy=g['gy'])) - GR.centri(r, rg), -rg['a']); w, h = _passi(r, rg); return bool((np.abs(d) <= [VICINA * w, VICINA * h]).all())


def _al_passo(campo, g, W, H, w, h):
    """la griglia col passo dei segni e le celle larghe w e alte h, col centro dov'era. Una cella piu' larga del passo si stringe fino al passo ('stretta'): sopra la vicina non ci va"""
    X, Y = _passi(g['rif']['campo'], _griglia_rif(g)); g = dict(g); g.pop('stretta', None); m = _mezzo(campo); o = []
    for n, k, X, w, L in (('c', 'gx', X, w, W), ('r', 'gy', Y, h, H)):
        if g[n] < 2: o.append(L); continue
        if w > X + .02: g['stretta'] = True
        w = min(w, X); g[k] = round(max(0., X - w), 3); o.append(g[n] * w + (g[n] - 1) * g[k])
    return [round(float(v), 3) for v in (m[0] - o[0] / 2, m[1] - o[1] / 2, *o)], g


def _fuori_passo(campo, g): return [k > 1 and abs(a - b) > .02 for k, a, b in zip((g['c'], g['r']), _passi(campo, g), _passi(g['rif']['campo'], _griglia_rif(g)))]


def sui_segni(campo, g):
    """una griglia col suo riferimento prende il passo dei segni: la cella resta grande uguale, il centro di tutte resta dov'era, cambia lo spazio fra una e l'altra
    -> (campo, griglia)"""
    if not PASSO_SEGNI or not g.get('rif') or not any(_fuori_passo(campo, g)): return campo, g
    return _al_passo(campo, g, *campo[2:], *GR.passo(campo, g))


def cambiata(campo, g, era=None, prima=None):
    """chi usa SCN ha cambiato la griglia (era e prima = la griglia e il rettangolo di prima) -> (campo, griglia), le celle che si taglieranno davvero. I segni sotto sono ancora
    quelli, anche se il rettangolo e' disegnato da capo: il passo resta il loro. Un lato tirato resta dov'e' stato lasciato, e si muove quel lato di ogni cella; uno spazio
    scritto resta quello, e cambia la cella. Se cosi' la cella si ridurrebbe a niente il rettangolo e' un'altra cosa: resta com'e' disegnato, senza segni"""
    e = (era or {}).get('rif')
    if not g.get('rif') and e and (era['c'], era['r']) == (g['c'], g['r']):
        n = dict(g, a=e['a'], rif=e)
        if sue(campo, n): g = n
    if not g.get('rif') or not PASSO_SEGNI: return campo, {k: v for k, v in g.items() if k != 'stretta'}
    f = _fuori_passo(campo, g)
    if not any(f): return campo, g
    L0 = prima or g['rif']['campo']; w0 = GR.passo(campo, g); P = _passi(g['rif']['campo'], _griglia_rif(g)); w = list(w0)
    for i in (0, 1):
        n, s = (g['c'], g['gx']) if i == 0 else (g['r'], g['gy'])
        if f[i]: w[i] = campo[2 + i] - (n - 1) * P[i] if abs(campo[2 + i] - L0[2 + i]) > .02 else P[i] - s
        if w[i] < max(.5 * w0[i], GR.LATO_MIN + 2 * g['m']): return campo, {k: v for k, v in g.items() if k not in ('rif', 'stretta')}
    return _al_passo(campo, g, *campo[2:], *w)


def come_prima(campo, g, c0, g0):
    """una griglia (campo, g) che dovrebbe tagliare le stesse celle di un'altra (c0, g0), gia' usata: se ci va vicino (SFIORATA) sono quelle, nello stesso posto rispetto ai segni e
    della stessa misura, anche se il passo misurato e' un filo diverso -> (campo, griglia), o None: e' un'altra scelta"""
    r, r0 = g.get('rif'), g0.get('rif')
    if not r or not r0 or (g['c'], g['r']) != (g0['c'], g0['r']): return None
    a = r['a'] - r0['a']; s = np.array(_mezzo(r['campo'])) - gira(_mezzo(r0['campo']), a); T = (a, float(s[0]), float(s[1])); c1 = _campo(c0, T); g1 = _segue(g0, T); g1.update(a=round(g0['a'] + a, 3), v=g['v'])
    d = np.array(GR.centri(campo, g)) - GR.centri(c1, g1); m = np.array(GR.cella(campo, g)) - GR.cella(c1, g1); return (c1, g1) if np.abs(d).max() + np.abs(m).max() / 2 <= SFIORATA else None


def in_proporzione(campo, g, px, era):
    """le celle con le proporzioni di px -> (campo, griglia). Il lato che e' cambiato di piu' (era = la cella di prima) resta com'e', e l'altro lo segue; se cosi' va oltre il passo dei
    segni, si stringono"""
    w, h = GR.cella(campo, g); r = px[0] / px[1]
    if abs(w / h / r - 1) < .01: return campo, g
    if g.get('rif'):
        m = 2 * g['m']; X, Y = _passi(g['rif']['campo'], _griglia_rif(g)); a, b = (w, w / r) if abs(w - era[0]) >= abs(h - era[1]) else (h * r, h)
        if (g['c'] < 2 or a + m <= X) and (g['r'] < 2 or b + m <= Y): return _al_passo(campo, g, a + m, b + m, a + m, b + m)
    return GR.stringi(campo, g, px)


def aggancia(campo, g, t):
    """la griglia messa a mano prende i segni visti come riferimento, il loro angolo e il loro passo -> (campo, griglia). Se non sono i suoi resta com'e'"""
    if g.get('rif') or not _viste(t, g): return campo, g
    r = t['g']; n = dict(g, a=r['a'], rif={'campo': [round(float(v), 3) for v in t['campo']], 'gx': r['gx'], 'gy': r['gy'], 'a': r['a']}); return sui_segni(campo, n) if sue(campo, n) else (campo, g)


def _segue(g, T, meno=()):
    """i riferimenti sul foglio (carta, segni) si muovono con lui"""
    g = dict(g); c = g.get('carta'); r = g.get('rif')
    if c and 'carta' not in meno: g['carta'] = {'a': round(c['a'] + T[0], 4), 'lati': {k: [round(float(v), 3) for v in porta(p, T)] for k, p in c['lati'].items()}}
    if r and 'rif' not in meno: g['rif'] = dict(r, campo=_campo(r['campo'], T), a=round(r['a'] + T[0], 3))
    return g


def _campo(campo, T): u, v = porta(_mezzo(campo), T); return [round(float(u - campo[2] / 2), 3), round(float(v - campo[3] / 2), 3), campo[2], campo[3]]


def adatta(A, B):
    """i quattro segni di una cella (B) sono abbastanza dove dovrebbero (A: un rettangolo, nell'ordine dei nodi) da tirarci sopra la cella? -> '' = si', 'misura' = un lato
    cambierebbe di piu' di MISURA, 'squadra' = un angolo e' lontano dai 90 gradi piu' di SQUADRA"""
    lati = ((0, 1), (2, 3), (0, 2), (1, 3)); l = lambda P: np.array([np.hypot(*(P[j] - P[i])) for i, j in lati])
    if np.abs(l(B) / l(A) - 1).max() > MISURA: return 'misura'
    for i, j, k in ((0, 1, 2), (1, 3, 0), (3, 2, 1), (2, 0, 3)):
        u, v = B[j] - B[i], B[k] - B[i]
        if abs(math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], u @ v)) - 90) > SQUADRA: return 'squadra'
    return ''


def _su_segni(campo, g, t):
    """una griglia che ha il suo riferimento, sui segni di questa passata -> (celle, campo, griglia) o None"""
    r, rg = g['rif'], _griglia_rif(g)
    if not _viste(t, g) or any(abs(a - b) > .02 * b for a, b in zip(GR.passo(t['campo'], t['g']), GR.passo(r['campo'], rg))): return None
    N = _nodi(r['campo'], rg); n = t['nodi']; K = list(n); T = rigido([N[k] for k in K], [n[k] for k in K]); out = []
    for ij, c in zip(GR.ordine(g), GR.centri(campo, g)):
        k = sorted(z for z in K if tuple(z[:2]) == ij); A, B = np.array([N[z] for z in k]).reshape(-1, 2), np.array([n[z] for z in k], float).reshape(-1, 2); no = adatta(A, B) if len(k) == 4 else 'segni'
        if not no:                                                      # i quattro segni tutti al loro posto: anche un foglio tirato un poco storto dal carrello dello scanner torna in squadra
            V = np.float64([[1, 0, c[0]], [0, 1, c[1]], [0, 0, 1]]); Z = V @ cv2.getPerspectiveTransform((A - c).astype(np.float32), (B - c).astype(np.float32)) @ np.linalg.inv(V); out.append((float(c[0]), float(c[1]), g['a'], Z.tolist(), ''))
        else: M = rigido(A, B) if len(k) >= 3 else T; x, y = porta(c, M); out.append((float(x), float(y), g['a'] + M[0], None, no))          # solo girata e spostata, e si sa perche'
    return out, _campo(campo, T), dict(_segue(g, T), a=round(g['a'] + T[0], 3))


def _su_carta(bgr, dpi, campo, g):
    """i bordi della carta -> (campo, griglia, come): 'carta' = angolo e posto, 'bordi' = solo l'angolo, '' = non si sa"""
    import dritto
    q = dritto.misura(bgr, dpi)
    if q['da'] != 'edges' or q['fiducia'] != 'alta' or abs(q['gradi']) > GR.STORTO: return campo, g, ''
    a = q['gradi']; da = 0.0 if abs(a) < dritto.MIN else round(a, 3); m = np.array(_mezzo(campo)); L = {n: (p, (e - p) / np.hypot(*(e - p))) for n, w, p, e in q['lati'] if abs(w - a) <= dritto.ACCORDO}; c = g.get('carta')
    if c: da = g['a'] + a - c['a']; da = 0.0 if abs(da) < dritto.MIN else round(da, 3)                  # la stampa puo' non essere dritta sulla carta: conta di quanto si e' girato il foglio
    due = lambda v: any(k in v for k in ('top', 'bottom')) and any(k in v for k in ('left', 'right')); K = [k for k in c['lati'] if k in L] if c else []
    if due(K):                                                          # il foglio di adesso e' quello di prima girato e spostato: ogni lato visto tutte e due le volte dice di quanto, nel verso suo
        n = np.array([[-L[k][1][1], L[k][1][0]] for k in K]); P = gira([c['lati'][k] for k in K], a - c['a']); e = np.array([n[i] @ (L[k][0] - P[i]) for i, k in enumerate(K)]); s = np.linalg.lstsq(n, e, rcond=None)[0]
        if np.abs(n @ s - e).max() <= CARTA: T = (a - c['a'], float(s[0]), float(s[1])); return _campo(campo, T), dict(_segue(g, T), a=da), 'carta'
    elif not c and due(L) and not g.get('rif'):                         # la prima volta (se i fogli di prima avevano i segni no: dov'era la loro carta non si sa): il posto della griglia e' quello che ha adesso sulla carta
        l = {k: [round(float(v), 3) for v in p + d * ((m - p) @ d)] for k, (p, d) in L.items()}; return campo, dict(_segue(g, _attorno_a(m, da - g['a'])), a=da, carta={'a': round(a, 4), 'lati': l}), 'carta'
    return campo, dict(_segue(g, _attorno_a(m, da - g['a'])), a=da), 'bordi'


def posa(bgr, dpi, campo, g, anche_carta=False):
    """dove sono le celle in questa passata -> (celle [(x, y, gradi, trasformazione o None, perche' no: '', 'misura', 'squadra', 'segni' = ne mancano)] in millimetri, nell'ordine, campo, griglia, come: 'croci', 'righe' (i riquadri),
    'carta', 'bordi' (solo l'angolo) o ''). campo e griglia tornano com'e' appoggiato il foglio adesso, coi loro riferimenti. anche_carta: il primo foglio di ALIGN, che puo'
    avere i segni quando quelli dopo non li hanno"""
    campo, g = sui_segni(campo, g); t = GR.trova(bgr, dpi); c, n = campo, g
    if not g.get('rif') and g.get('carta') and _viste(t, g):                                # i fogli di prima stavano sui bordi della carta: prima li' anche questo, poi i segni
        q = _su_carta(bgr, dpi, campo, g)
        if q[2] == 'carta': c, n = q[:2]
    c, n = aggancia(c, n, t); r = _su_segni(c, n, t) if n.get('rif') else None
    if r: r = (*r, t.get('come', 'croci'))
    if r:
        if anche_carta and not r[2].get('carta'):
            _, n, come = _su_carta(bgr, dpi, r[1], {k: v for k, v in r[2].items() if k != 'rif'})
            if come == 'carta': r = (r[0], r[1], dict(r[2], carta=n['carta']), r[3])
        return r
    campo, g, come = _su_carta(bgr, dpi, campo, g); return [(float(x), float(y), g['a'], None, '') for x, y in GR.centri(campo, g)], campo, g, come


def esce(mis, dpi, px):
    """quanti pixel avra' davvero una cella -> (larghezza, altezza): px, o di meno (con le stesse proporzioni) se la passata non ne ha abbastanza"""
    k = dpi / 25.4; z = min(mis[0] * k / px[0], mis[1] * k / px[1]); return tuple(px) if z >= .99 else tuple(max(2, int(v * z / 2 + 1e-6) * 2) for v in px)


def taglia(img, dpi, q, mis, px, fondo):
    """la cella in q, come griglia.taglia. Con la trasformazione dei suoi quattro segni il ricampionamento e' sempre uno, con la stessa interpolazione"""
    x, y, a, H = q[:4]; k = dpi / 25.4
    if esce(mis, dpi, px) == tuple(px): mis = max(mis[0], px[0] / k), max(mis[1], px[1] / k)              # le manca meno di un pixel su cento: si prende un filo di carta in piu' attorno, e la misura resta quella di tutte
    if H is None: return GR.taglia(img, dpi, (x, y, a), mis, px, fondo)
    W, h = px; z = min(mis[0] * k / W, mis[1] * k / h)
    if z < .9999: W, h = (max(2, int(v * z / 2 + 1e-6) * 2) for v in px); z = min(mis[0] * k / W, mis[1] * k / h)                  # mai ingrandita
    if abs(z - 1) < .01: z = 1.0
    c, s = math.cos(math.radians(a)) * z / k, math.sin(math.radians(a)) * z / k                                                     # pixel della cella -> millimetri -> i segni di questa passata -> pixel
    M = np.float64([[k, 0, -.5], [0, k, -.5], [0, 0, 1]]) @ np.asarray(H) @ np.float64([[c, -s, x - c * (W - 1) / 2 + s * (h - 1) / 2], [s, c, y - s * (W - 1) / 2 - c * (h - 1) / 2], [0, 0, 1]])
    p = np.float64([[0, 0, 1], [W - 1, 0, 1], [0, h - 1, 1], [W - 1, h - 1, 1]]) @ M.T; p = p[:, :2] / p[:, 2:]; ih, iw = img.shape[:2]
    a0, b0 = max(0, int(p[:, 0].min()) - 12), max(0, int(p[:, 1].min()) - 12); a1, b1 = min(iw, int(p[:, 0].max()) + 13), min(ih, int(p[:, 1].max()) + 13)
    if a1 - a0 < 1 or b1 - b0 < 1: return np.full((h, W) + img.shape[2:], fondo, img.dtype), dpi / z
    o = np.ascontiguousarray(img[b0:b1, a0:a1]); sg = .45 * math.sqrt(max(0, z * z - 1))
    if sg > .3: o = cv2.GaussianBlur(o, (0, 0), sg)                          # rimpicciolendo si toglie prima il dettaglio che non ci sta (non e' un ricampionamento)
    return cv2.warpPerspective(o, np.float64([[1, 0, -a0], [0, 1, -b0], [0, 0, 1]]) @ M, (W, h), flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT, borderValue=fondo), dpi / z


# ---------------------------------------------------------------- il verso del foglio
FIRMA_PX, ORLO = 2.0, 16.0       # pixel per millimetro della firma; millimetri di foglio attorno alla griglia che si guardano
SOMIGLIA, STACCA = .7, .3        # quanto si devono somigliare le stampe di due fogli messi nello stesso verso, e di quanto quel verso deve staccare gli altri


def firma(bgr, dpi, t):
    """che cosa c'e' di stampato attorno alle celle (mai dentro: li' ci sono i disegni, che cambiano), coi segni di griglia.trova (t) sempre nello stesso posto -> (inchiostro,
    dove vale) o None. I segni stessi non contano: sono uguali in tutti i versi"""
    if t.get('perche') or not t.get('nodi'): return None
    c, g = t['campo'], t['g']; Z = FIRMA_PX; w, h = (int(round((v + 2 * ORLO) * Z)) for v in c[2:]); s, kx, ky = GR._piccola(bgr, dpi, 100.); y = cv2.cvtColor(s, cv2.COLOR_BGR2GRAY); n = int(2.5 * kx) | 1
    d = cv2.GaussianBlur((cv2.dilate(y, np.ones((n, n), np.uint8)).astype(np.float32) - y > 50).astype(np.float32), (0, 0), .6 * kx); a = math.radians(g['a']); co, si = math.cos(a) / Z, math.sin(a) / Z; X, Y = _mezzo(c)
    A = np.float64([[co * kx, -si * kx, (X - co * w / 2 + si * h / 2) * kx], [si * ky, co * ky, (Y - si * w / 2 - co * h / 2) * ky]]); f = cv2.warpAffine(d, A, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    m = cv2.warpAffine(np.ones(d.shape, np.uint8), A, (w, h), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP); pw, ph = GR.passo(c, g); q = -1.0 if t.get('come') == 'croci' else 1.5            # dei riquadri via anche le righe
    for i in range(g['c']):
        for j in range(g['r']):
            x, y = ORLO + i * (pw + g['gx']), ORLO + j * (ph + g['gy']); cv2.rectangle(m, (int((x - q) * Z), int((y - q) * Z)), (int((x + pw + q) * Z), int((y + ph + q) * Z)), 0, -1)
            for u, v in ((0, 0), (1, 0), (0, 1), (1, 1)): cv2.circle(m, (int((x + u * pw) * Z), int((y + v * ph) * Z)), int(4.5 * Z), 0, -1)
    return f, m > 0


def verso(F, N):
    """di quanti quarti di giro (antiorari, np.rot90) va girato il foglio di firma N per stare come quello di firma F -> 0, 1, 2, 3, o None se non e' sicuro: senza niente di stampato
    attorno alle celle una griglia di crocette e' uguale anche capovolta"""
    if F is None or N is None: return None
    o = []
    for k in range(4):
        n, m = np.rot90(N[0], k), np.rot90(N[1], k)
        if max(abs(a - b) for a, b in zip(n.shape, F[0].shape)) > 2: continue                    # un'altra griglia
        if n.shape != F[0].shape: n, m = cv2.resize(n, F[0].shape[::-1]), cv2.resize(m.astype(np.uint8), F[0].shape[::-1], interpolation=cv2.INTER_NEAREST) > 0
        q = F[1] & m; a, b = F[0][q], n[q]; pieno = min(float((a * a).sum()), float((b * b).sum())); o.append((float((a * b).sum()) / math.sqrt(max(1e-9, float((a * a).sum()) * float((b * b).sum()))) if pieno > 30 else 0., k))
    o.sort(reverse=True); return o[0][1] if o and o[0][0] >= SOMIGLIA and (len(o) < 2 or o[0][0] - o[1][0] >= STACCA) else None


# ---------------------------------------------------------------- un fotogramma intero con le crocette
def croci(bgr, dpi):
    """le crocette di registro (+), ovunque siano -> [(x, y)] in pixel di bgr, al centro del pixel, con la precisione di una frazione di pixel"""
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY); f = DPI / dpi; H0, W0 = g.shape
    if min(H0, W0) * f < 30 or max(H0, W0) * f > 12000: return []
    if abs(f - 1) > .02: g = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
    H, W = g.shape; mm = DPI / 25.4; lo, hi = BRACCIO[0] * mm, BRACCIO[1] * mm; b = max(1.5, .22 * mm); out = []
    d = cv2.blur(cv2.dilate(g, np.ones((25, 25), np.uint8)), (25, 25)).astype(np.float32) - g                    # quanto e' piu' scuro della carta li' attorno
    n, L, S, _ = cv2.connectedComponentsWithStats((d > 45).astype(np.uint8), connectivity=8)
    for i in range(1, n):
        x, y, w, h, a = S[i]
        if not (lo <= w <= hi and lo <= h <= hi and .7 <= w / h <= 1.43 and a <= .45 * w * h) or x < 2 or y < 2 or x + w > W - 2 or y + h > H - 2: continue          # toccare il bordo = tagliata
        m = L[y:y + h, x:x + w] == i; p = np.where(m, d[y:y + h, x:x + w], 0); cx, cy = float(p.sum(0).argmax()), float(p.sum(1).argmax()); u = v = 0.0; Y, X = np.mgrid[:h, :w].astype(float)
        if not (.3 * w <= cx <= .7 * w and .3 * h <= cy <= .7 * h): continue
        for giro in range(8):                                     # le due righe, sul mezzo del loro inchiostro: y = cy + u (x - cx), x = cx + v (y - cy)
            orizz = giro % 2 == 0; s, t, k = (X - cx, Y - cy, u) if orizz else (Y - cy, X - cx, v); q = m & (np.abs(t - k * s) <= b) & (np.abs(s) > 1.5 * b)
            if q.sum() < 6 or np.ptp(s[q]) < .6 * (w if orizz else h): break
            k, c = np.polyfit(s[q], t[q], 1, w=np.sqrt(p[q]))
            if orizz: u = float(k); cy += float(c)
            else: v = float(k); cx += float(c)
        else:
            br = [cx + .5, w - .5 - cx, cy + .5, h - .5 - cy]; sua = (np.abs(Y - cy - u * (X - cx)) <= b + .5) | (np.abs(X - cx - v * (Y - cy)) <= b + .5)
            if abs(math.degrees(math.atan(u) + math.atan(v))) <= 7 and p[sua].sum() >= .93 * p.sum() and min(br) >= .68 * max(br): out.append(((x + cx + .5) * W0 / W - .5, (y + cy + .5) * H0 / H - .5))
    return out


def basta(P):
    """bastano queste crocette (millimetri) per dire dov'e' un foglio? Tre, non tutte in un punto"""
    return len(P) >= 3 and float(np.hypot(*np.ptp(np.asarray(P, float), axis=0))) >= 20


def combacia(P, Q):
    """la rotazione e lo spostamento che portano le crocette P su Q (millimetri), mai la scala -> (gradi, x, y, quanto restano lontane in media, quante) o None.
    Vince chi ne mette insieme di piu' e, a pari numero, chi muove di meno: una griglia di crocette combacia anche spostata di una cella"""
    if not basta(P) or not basta(Q) or max(len(P), len(Q)) > 1000: return None
    P, Q = np.asarray(P, float), np.asarray(Q, float); lon = lambda A, B: np.hypot(A[:, None, 0] - B[None, :, 0], A[:, None, 1] - B[None, :, 1]); A, B = lon(P, P), lon(Q, Q); i, j = np.triu_indices(len(P), 1); o = np.argsort(-A[i, j], kind='stable')[:80]; prove = []; m = P.mean(0)
    for i, j in zip(i[o], j[o]):
        for k, l in zip(*np.where(np.abs(B - A[i, j]) <= 2 * RESTO)):
            if k == l or A[i, j] < 10: continue
            T = rigido(P[[i, j]], Q[[k, l]])
            if abs(T[0]) <= GIRO: prove.append((int((lon(porta(P, T), Q).min(1) <= 1.5 * TROVA).sum()), T))
    if not prove: return None
    n = max(p[0] for p in prove); T = min((p[1] for p in prove if p[0] == n), key=lambda T: float(np.hypot(*(porta(m, T) - m))) + abs(T[0]))
    for _ in range(4):
        d = lon(porta(P, T), Q); j = d.argmin(1); q = np.flatnonzero((d.min(1) <= TROVA) & (d.argmin(0)[j] == np.arange(len(P))))
        if not basta(P[q]) or 2 * len(q) < min(len(P), len(Q)): return None
        T = rigido(P[q], Q[j[q]])
    r = float(np.sqrt(((porta(P[q], T) - Q[j[q]]) ** 2).sum(1).mean())); return (*T, r, len(q)) if r <= RESTO and abs(T[0]) <= GIRO else None
