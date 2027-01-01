"""SCN - VOLTI (4.1): ritrova la stessa faccia nelle foto dell'archivio, per metterlo in ordine.

Cosa fa: in ogni foto finita (SCANSIONI\\pronte) cerca le facce, di ognuna calcola un'impronta numerica e mette insieme le
impronte che si somigliano: un gruppo = con buona probabilita' la stessa persona. I gruppi sono PROPOSTE: chi usa SCN
da' il nome, unisce, separa. SCN non da' mai un nome a nessuno e non cerca nessuno fuori dall'archivio: tutto resta sul
PC, niente rete (a parte lo scaricamento dei due modelli la prima volta).

Come: due reti piccole di OpenCV Zoo, che girano dentro OpenCV (gia' nell'app) anche senza scheda video
  - YuNet (0,2 MB, licenza MIT): trova le facce e 5 punti (occhi, naso, bocca)
  - SFace (39 MB, licenza Apache 2.0): l'impronta, 128 numeri
Non e' un modello di linguaggio: per dire "e' la stessa faccia" un'impronta dedicata e' piu' precisa, mille volte piu'
leggera e non inventa. Limiti onesti: facce piccole o sfocate, profili, la stessa persona da bambina e da vecchia.

File: SCANSIONI\\_volti\\indice.json (facce, gruppi, nomi) e SCANSIONI\\_volti\\facce\\<id>.jpg (i ritagli)."""
import os, json, time, base64, hashlib, threading, urllib.request
import numpy as np
import cv2
import upath
import layout                                                             # (5.03)

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = {
    'det': ('face_detection_yunet_2023mar.onnx',
            'https://huggingface.co/opencv/face_detection_yunet/resolve/3cc26e7f1014a5ee5d74a42acee58bafc9d0a310/face_detection_yunet_2023mar.onnx', 232589),
    'rec': ('face_recognition_sface_2021dec.onnx',
            'https://huggingface.co/opencv/face_recognition_sface/resolve/3d7082438a6e4551e840c9b2bb60b71e8da4b524/face_recognition_sface_2021dec.onnx', 38696353),
}
SIDE = 1600            # lato lungo a cui si cercano le facce
MIN_PX = 30            # faccia piu' piccola che si tiene (lato corto, sull'immagine ridotta a SIDE)
MIN_SCORE = 0.80       # sicurezza minima di YuNet
SMALL_PX = 44          # sotto questa misura l'impronta e' meno affidabile: per unirla serve piu' somiglianza
T_AUTO = 0.40          # (4.7) somiglianza MEDIA fra tutte le facce dei due insiemi da cui si uniscono da soli (prima: 0,50
                       # sul centroide, che "scivolava": un gruppo grande si mangiava un'altra persona somigliante)
T_SMALL = 0.50         # lo stesso, quando una delle due e' piccola
EV = 2                 # (4.7) versione dell'impronta: volto preso dal file a piena risoluzione + media con lo specchio
T_FORSE = 0.40         # da qui in su SCN lo PROPONE ("maybe the same") ma decide la persona (SFace indica 0,36: sulle
                       # foto vecchie a quel livello le proposte a vuoto sono troppe)
BATCH = 1500           # facce nuove sistemate per volta (la tabella delle somiglianze cresce col quadrato)

_LOCK = threading.RLock()
_NET = {}
STATE = {'running': False, 'done': 0, 'total': 0, 'error': '', 'stop': False, 'cur': '', 'ultima': None}


def _dirs():
    import core, layout                                                    # (5.03) nomi dal profilo dell'archivio
    d = layout.path(core.OUT, 'people')
    os.makedirs(layout.path(core.OUT, 'faces'), exist_ok=True)
    return d, core.DIR_PRONTE


def _faces():
    import core, layout                                                    # (5.03)
    return layout.path(core.OUT, 'faces')


def _index():
    import core, layout                                                    # (5.03)
    return layout.path(core.OUT, 'people_index')


def _path(k):
    import modelli                                                         # (5.32) la cartella dei modelli si puo' scegliere
    return modelli.trova('volti', MODELS[k][0])


def ready():
    return all(os.path.exists(_path(k)) and os.path.getsize(_path(k)) == MODELS[k][2] for k in MODELS)


def ensure(logf=lambda m: None):
    """scarica i due modelli se mancano (una volta sola, ~39 MB). (5.31) versione fissa e impronta SHA-256 controllata
    (verifica.py): un file a meta' o diverso non viene tenuto."""
    import verifica
    for k, (name, url, size) in MODELS.items():
        p = _path(k); pin = verifica.expected(name)
        if verifica.is_good(p, pin): continue
        logf(f'volti: scarico {name}')
        verifica.download(url, p, pin, timeout=120, ua='SCN')
    return True


def _nets():
    with _LOCK:
        if 'det' not in _NET:
            _NET['det'] = upath.face_detector(_path('det'))
            _NET['rec'] = upath.face_recognizer(_path('rec'))
        return _NET['det'], _NET['rec']


def _plausible(r):
    """i 5 punti stanno come in una faccia dritta? (occhi sopra il naso, naso sopra la bocca, occhi staccati).
    Toglie i quadranti d'orologio, i bottoni e le facce trovate su una foto girata."""
    x, y, w, h = r[:4]
    ey = (r[5] + r[7]) / 2; ny = r[9]; my = (r[11] + r[13]) / 2
    if not (ey < ny < my): return False
    if abs(r[6] - r[4]) < 0.10 * w: return False              # i profili hanno gli occhi vicini: si tengono
    if (my - ey) < 0.25 * h: return False
    return True


def _face_full(im, r, s):
    """(4.7) il volto ritagliato dal file a PIENA risoluzione (non dalla copia ridotta a 1600 px) e portato a ~110 px:
    un volto piccolo nella foto ha cosi' i suoi dettagli veri invece di quelli della copia ridotta"""
    rf = r.copy(); rf[:14] = r[:14] / s
    x, y, w, h = [float(v) for v in rf[:4]]; t = 110.0 / max(1.0, w); m = max(w, h)
    H, W = im.shape[:2]
    x0, y0 = int(max(0, x - m)), int(max(0, y - m)); x1, y1 = int(min(W, x + w + m)), int(min(H, y + h + m))
    cr = im[y0:y1, x0:x1]
    cr = cv2.resize(cr, (max(1, int(cr.shape[1] * t)), max(1, int(cr.shape[0] * t))), interpolation=cv2.INTER_AREA if t < 1 else cv2.INTER_CUBIC)
    rr = rf.copy(); rr[0:14:2] = (rf[0:14:2] - x0) * t; rr[1:14:2] = (rf[1:14:2] - y0) * t; rr[2] = w * t; rr[3] = h * t
    return cr, rr


def find(bgr):
    """-> (k, [facce]): k = quarti di giro con cui la foto e' dritta; ogni faccia {'box' (frazioni, sulla foto girata),
    'px', 'q', 'e' (impronta normalizzata), 'crop' (112x112 allineato)}"""
    det, rec = _nets()
    best = (0, [], 0.0)
    for k in (0, 1, 3, 2):
        im = np.ascontiguousarray(np.rot90(bgr, k)) if k else bgr
        h, w = im.shape[:2]; s = min(1.0, SIDE / max(h, w))
        sm = cv2.resize(im, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA) if s < 1 else im
        with _LOCK:
            det.setInputSize((sm.shape[1], sm.shape[0]))
            _, f = det.detect(sm)
        out = []
        for r in (f if f is not None else []):
            px = float(min(r[2], r[3]))
            if px < MIN_PX or r[14] < MIN_SCORE or not _plausible(r): continue
            with _LOCK:
                try:
                    cr, rr = _face_full(im, r, s); al = rec.alignCrop(cr, rr)
                except Exception:
                    al = rec.alignCrop(sm, r)
                # (4.7) la stessa faccia vista anche allo specchio: l'impronta media e' piu' stabile (pose, luce di lato)
                e = rec.feature(al).flatten().astype(np.float32); e = e / max(1e-6, float(np.linalg.norm(e)))
                e2 = rec.feature(cv2.flip(al, 1)).flatten().astype(np.float32); e = e + e2 / max(1e-6, float(np.linalg.norm(e2)))
            n = float(np.linalg.norm(e))
            if n < 1e-6: continue
            out.append({'box': [float(r[0] / sm.shape[1]), float(r[1] / sm.shape[0]), float(r[2] / sm.shape[1]), float(r[3] / sm.shape[0])],
                        'px': round(px, 1), 'q': round(float(r[14]), 3), 'e': e / n, 'crop': al})
        tot = sum(x['q'] for x in out)
        if tot > best[2]: best = (k, out, tot)
        if k == 0 and out and max(x['q'] for x in out) >= 0.9: break      # dritta e sicura: inutile provare a girarla
    return best[0], best[1]


# ----------------------------------------------------------------------------- indice
def _load():
    _dirs()
    try:
        with open(_index(), encoding='utf-8') as fh: ix = json.load(fh)   # (5.03)
        if isinstance(ix, dict) and ix.get('v') == 1: return ix
    except Exception:
        pass
    return {'v': 1, 'foto': {}, 'facce': {}, 'gruppi': {}, 'next': 1}


def _save(ix):
    _dirs()
    p = _index()   # (5.03)
    with open(p + '.tmp', 'w', encoding='utf-8') as fh: json.dump(ix, fh)
    os.replace(p + '.tmp', p)


def _enc(e): return base64.b64encode(np.asarray(e, np.float16).tobytes()).decode()
def _dec(s): return np.frombuffer(base64.b64decode(s), np.float16).astype(np.float32)


def _new_group(ix):
    g = 'g%d' % ix['next']; ix['next'] += 1; ix['gruppi'][g] = {'nome': ''}
    return g


def _centroids(ix):
    """-> {gruppo: (centroide normalizzato, n, insieme delle foto, c'e' una faccia piccola soltanto?)}"""
    acc = {}
    for fid, f in ix['facce'].items():
        g = f.get('g')
        if not g or f.get('no'): continue
        a = acc.setdefault(g, [np.zeros(128, np.float32), 0, set(), 0.0])
        a[0] += _dec(f['e']); a[1] += 1; a[2].add(f['foto']); a[3] = max(a[3], f.get('px', 0))
    out = {}
    for g, (s, n, ph, mx) in acc.items():
        nn = float(np.linalg.norm(s))
        if nn > 1e-6: out[g] = (s / nn, n, ph, mx)
    return out


def _nonlinks(ix):
    """(4.7) le correzioni della persona come vincoli: una faccia tolta da un gruppo non ci torna da sola"""
    out = {}
    for fid, f in ix['facce'].items():
        for o in f.get('non') or []:
            out.setdefault(fid, set()).add(o); out.setdefault(o, set()).add(fid)
    return out


def _assign(ix, fids):
    """mette le facce nuove nei gruppi: si uniscono via via i due insiemi piu' somiglianti, finche' la somiglianza
    resta sopra la soglia. (4.7) La somiglianza fra due insiemi e' la MEDIA fra tutte le loro facce (non piu' il centroide).
    Due facce della STESSA foto non sono mai la stessa persona; una faccia che la persona ha tolto da un gruppo non torna
    con quelle facce. Due gruppi che esistevano gia' non si fondono da soli (quello lo decide la persona: SCN lo propone)."""
    non = _nonlinks(ix)
    for i0 in range(0, len(fids), BATCH):
        part = fids[i0:i0 + BATCH]
        items = {}
        for fid, f in ix['facce'].items():
            g = f.get('g')
            if g and not f.get('no'): items.setdefault(g, {'g': g, 'old': True, 'f': [], 'm': []})['m'].append(fid)
        items = list(items.values())
        for fid in part: items.append({'g': None, 'old': False, 'f': [fid], 'm': [fid]})
        n = len(items)
        if n < 2: 
            for it in items:
                if not it['old']: g = _new_group(ix); [ix['facce'][x].__setitem__('g', g) for x in it['f']]
            continue
        mem = [fid for it in items for fid in it['m']]
        E = np.stack([_dec(ix['facce'][fid]['e']) for fid in mem]).astype(np.float32)
        E /= np.maximum(1e-6, np.linalg.norm(E, axis=1, keepdims=True))
        A = np.zeros((n, len(mem)), np.float32); k = 0
        for i, it in enumerate(items):
            A[i, k:k + len(it['m'])] = 1; k += len(it['m'])
        sz = A.sum(1); P = A @ E
        S = (P @ P.T) / np.outer(sz, sz)                    # media delle somiglianze fra tutte le coppie dei due insiemi
        ph = [{ix['facce'][x]['foto'] for x in it['m']} for it in items]
        px = np.array([max(ix['facce'][x].get('px', 0) for x in it['m']) for it in items], np.float32)
        ok = np.ones((n, n), bool); np.fill_diagonal(ok, False)
        old = np.array([it['old'] for it in items]); ok &= ~(old[:, None] & old[None, :])
        for a in range(n):
            na = set().union(*[non.get(x, set()) for x in items[a]['m']])
            for b in range(a + 1, n):
                if ph[a] & ph[b] or (na and na & set(items[b]['m'])): ok[a, b] = ok[b, a] = False
        small = px < SMALL_PX
        thr = np.where(small[:, None] | small[None, :], T_SMALL, T_AUTO).astype(np.float32)
        alive = np.ones(n, bool)
        while True:
            M = np.where(ok & alive[:, None] & alive[None, :] & (S >= thr), S, -1.0)
            j = int(np.argmax(M)); a, b = divmod(j, n)
            if M[a, b] < 0: break
            if items[b]['old']: a, b = b, a                      # il gruppo che esisteva gia' resta lui
            na, nb = sz[a], sz[b]
            row = (na * S[a] + nb * S[b]) / (na + nb)           # media fra tutte le coppie, aggiornata (Lance-Williams)
            S[a, :] = row; S[:, a] = row; sz[a] = na + nb
            items[a]['f'] += items[b]['f']; items[a]['m'] += items[b]['m']; alive[b] = False
            ok[a, :] &= ok[b, :]; ok[:, a] &= ok[:, b]; ok[a, a] = False
            px[a] = max(px[a], px[b]); small[a] = px[a] < SMALL_PX
            thr[a, :] = np.where(small | small[a], T_SMALL, T_AUTO); thr[:, a] = thr[a, :]
        for it, al in zip(items, alive):
            if not al or not it['f']: continue
            g = it['g'] or _new_group(ix)
            for fid in it['f']: ix['facce'][fid]['g'] = g


def analyse(ix, name, path):
    """una foto: toglie le sue facce vecchie non toccate a mano, trova quelle di adesso -> ids delle facce nuove"""
    d, _ = _dirs()
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None: return []
    if img.dtype != np.uint8: img = (img / 257).astype(np.uint8)
    if img.ndim == 2: img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 4:                                       # fondo trasparente -> grigio medio, non nero
        a = img[..., 3:4].astype(np.float32) / 255.0
        img = (img[..., :3].astype(np.float32) * a + 128.0 * (1 - a)).astype(np.uint8)
    k, faces = find(img)
    olds = [fid for fid, f in ix['facce'].items() if f['foto'] == name]
    used = set(); new = []
    for i, f in enumerate(faces):
        # (4.7) la stessa faccia gia' nell'indice (stesso punto della foto): si aggiorna l'impronta e resta dov'era,
        # con il suo gruppo e il suo nome; prima veniva tolta e rifatta, e un gruppo con un nome poteva sparire
        hit = next((o for o in olds if o not in used and ix['facce'][o].get('rot') == k and
                    abs(ix['facce'][o]['box'][0] - f['box'][0]) < 0.03 and abs(ix['facce'][o]['box'][1] - f['box'][1]) < 0.03), None)
        if hit:
            used.add(hit); x = ix['facce'][hit]
            x.update(box=[round(v, 4) for v in f['box']], px=f['px'], q=f['q'], e=_enc(f['e']), ev=EV)
            cv2.imencode('.jpg', f['crop'], [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tofile(os.path.join(_faces(), hit + '.jpg'))
            continue
        fid = hashlib.sha1(f'{name}|{k}|{f["box"][0]:.3f}|{f["box"][1]:.3f}'.encode()).hexdigest()[:12]
        ix['facce'][fid] = {'foto': name, 'rot': k, 'box': [round(v, 4) for v in f['box']], 'px': f['px'], 'q': f['q'], 'e': _enc(f['e']),
                            'g': None, 'ev': EV}
        cv2.imencode('.jpg', f['crop'], [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tofile(os.path.join(_faces(), fid + '.jpg'))
        new.append(fid)
    for fid in olds:                                   # facce che non ci sono piu': via, tranne quelle sistemate a mano
        if fid in used: continue
        f = ix['facce'][fid]
        if f.get('fisso') or f.get('no'): continue
        ix['facce'].pop(fid, None)
        try: os.remove(os.path.join(_faces(), fid + '.jpg'))
        except OSError: pass
    return new


def _photos():
    _, pr = _dirs()
    out = []
    try: names = sorted(os.listdir(pr))
    except OSError: names = []
    for n in names:
        if not n.lower().endswith('.png') or layout.mentions_back(n.lower()): continue   # (5.03) i retro non sono facce
        p = os.path.join(pr, n)
        try: out.append((n[:-4], p, int(os.path.getmtime(p))))
        except OSError: pass
    return out


def scan(push=lambda **k: None, logf=lambda m: None):
    """tutte le foto non ancora guardate (o cambiate da allora). Gira in un filo a parte; si ferma con STATE['stop']."""
    with _LOCK:
        if STATE['running']: return False
        STATE.update(running=True, done=0, total=0, error='', stop=False, cur='', ultima=None)
    try:
        ensure(logf)
        ix = _load()
        if ix.get('ev') != EV:
            # (4.7) impronte nuove: tutte le foto si riguardano. Restano come sono i gruppi con un nome e le facce
            # sistemate a mano; le altre facce si rimettono in gruppo con la regola nuova.
            named = {g for g, x in ix['gruppi'].items() if x.get('nome')}
            for f in ix['facce'].values():
                if not f.get('fisso') and not f.get('no') and f.get('g') not in named: f['g'] = None
            for g in [g for g in ix['gruppi'] if g not in named and not any(f.get('g') == g for f in ix['facce'].values())]:
                ix['gruppi'].pop(g, None)
            ix['ev'] = EV; _save(ix)
        todo = [(n, p, t) for n, p, t in _photos() if (ix['foto'].get(n) or {}).get('t') != t or (ix['foto'].get(n) or {}).get('ev') != EV]
        gone = set(ix['foto']) - {n for n, _p, _t in _photos()}
        for n in gone:                                           # foto tolte dall'archivio: via anche le loro facce
            ix['foto'].pop(n, None)
            for fid in [fid for fid, f in ix['facce'].items() if f['foto'] == n]: ix['facce'].pop(fid, None)
        STATE['total'] = len(todo); new = []; t0 = time.time()
        for i, (n, p, t) in enumerate(todo):
            if STATE['stop']: break
            STATE['cur'] = n
            try: got = analyse(ix, n, p)
            except Exception as e:
                logf(f'volti: {n}: {e}'); got = []
            ix['foto'][n] = {'t': t, 'n': sum(1 for f in ix['facce'].values() if f['foto'] == n and not f.get('no')), 'ev': EV}
            STATE['done'] = i + 1
            # (4.6) ogni foto guardata va all'interfaccia: la miniatura si accende e le facce trovate compaiono subito
            STATE['ultima'] = {'n': n, 'f': got}
            push(**public())
            if i % 40 == 39:
                with _LOCK: _assign(ix, _pending(ix)); _save(ix)
        with _LOCK:
            _assign(ix, _pending(ix))
            for g in [g for g in ix['gruppi'] if not any(f.get('g') == g for f in ix['facce'].values())]: ix['gruppi'].pop(g, None)
            _save(ix)
        logf(f'volti: {len(todo)} foto guardate in {time.time() - t0:.0f} s · {len(ix["facce"])} facce · {len(ix["gruppi"])} gruppi')
    except Exception as e:
        STATE['error'] = str(e); logf(f'volti: errore: {e}')
    finally:
        STATE['running'] = False; STATE['cur'] = ''; STATE['ultima'] = None
        push(**public())
    return True


def _pending(ix):
    return [fid for fid, f in ix['facce'].items() if not f.get('g') and not f.get('no')]


def public():
    return {'running': STATE['running'], 'done': STATE['done'], 'total': STATE['total'], 'error': STATE['error'], 'ready': ready(),
            'cur': STATE.get('cur', ''), 'ultima': STATE.get('ultima')}


# ----------------------------------------------------------------------------- quello che vede l'interfaccia
PER_PAGINA = 26


def _gruppi(ix, solo=None):
    groups = {}
    for fid, f in ix['facce'].items():
        if f.get('no') or not f.get('g') or (solo is not None and f['g'] != solo): continue
        groups.setdefault(f['g'], []).append((fid, f))
    return groups


def _pagina(fs, page):
    """Un ordinamento stabile anche a pari qualità. Se l'ultima pagina si svuota si torna alla precedente."""
    fs.sort(key=lambda x: (-x[1].get('px', 0) * x[1].get('q', 0), x[1]['foto'], x[0]))
    n = len(fs)
    if type(page) is not int: page = 0
    page = max(0, min(page, (n - 1) // PER_PAGINA))
    start = page * PER_PAGINA
    return dict(n=n, foto=len({f['foto'] for _, f in fs}), page=page, start=start,
                facce=[dict(id=fid, foto=f['foto']) for fid, f in fs[start:start + PER_PAGINA]])


def pagina(g, page):
    """Sfoglia solo il gruppo richiesto, senza rifare i confronti tra persone."""
    if not isinstance(g, str) or not g: return None
    with _LOCK:
        ix = _load()
    fs = _gruppi(ix, g).get(g)
    return _pagina(fs, page) if fs else None


def state(pagine=None):
    if not isinstance(pagine, dict): pagine = {}
    with _LOCK:
        ix = _load()
    cen = _centroids(ix)
    groups = _gruppi(ix)
    gids = [g for g in groups if g in cen]
    forse = {}
    no = {tuple(sorted(x)) for x in ix.get('diversi') or []}       # (4.7) "non sono la stessa persona": non si ripropone
    non = _nonlinks(ix); memb = {}
    for fid, f in ix['facce'].items():
        if f.get('g'): memb.setdefault(f['g'], set()).add(fid)
    if len(gids) > 1:
        C = np.stack([cen[g][0] for g in gids]); S = C @ C.T; np.fill_diagonal(S, -1)
        for i, g in enumerate(gids):
            for j in np.argsort(-S[i])[:4]:
                if S[i, j] < T_FORSE: break
                if cen[g][2] & cen[gids[j]][2]: continue          # compaiono nella stessa foto: non sono la stessa persona
                if tuple(sorted((g, gids[j]))) in no: continue
                if any(non.get(x, set()) & memb.get(gids[j], set()) for x in memb.get(g, ())): continue
                forse[g] = {'id': gids[j], 'sim': round(float(S[i, j]), 2)}; break
    out = []
    for g, fs in groups.items():
        out.append(dict(id=g, nome=(ix['gruppi'].get(g) or {}).get('nome', ''), forse=forse.get(g),
                        **_pagina(fs, pagine.get(g, 0))))
    out.sort(key=lambda x: (-(1 if x['nome'] else 0), -x['n'], x['id']))
    ph = _photos()
    # (4.6) tutte le foto dell'archivio, per le miniature: quante facce ha ognuna, -1 se e' ancora da guardare
    tutte = [[n, (ix['foto'][n].get('n', 0) if (ix['foto'].get(n) or {}).get('t') == t else -1)] for n, _p, t in ph]
    return dict(public(), gruppi=out, facce=sum(g['n'] for g in out), foto=len(ix['foto']), da_fare=sum(1 for x in tutte if x[1] < 0), tutte=tutte)


def _remember_non(ix, fid, g):
    """(4.7) la faccia tolta da un gruppo: SCN ricorda con quali facce NON va, e non ce la rimette da solo"""
    if not g: return
    others = [o for o, x in ix['facce'].items() if x.get('g') == g and o != fid][:200]
    f = ix['facce'][fid]; f['non'] = sorted(set(f.get('non') or []) | set(others))[:400]


def act(action, data):
    """le correzioni della persona: nome, unisci, separa, non e' una faccia. Restano anche se le foto si riguardano."""
    with _LOCK:
        ix = _load()
        if action == 'name':
            g = data.get('g')
            if g in ix['gruppi']: ix['gruppi'][g]['nome'] = str(data.get('nome') or '').strip()[:80]
        elif action == 'merge':
            a, b = data.get('a'), data.get('b')              # a entra in b
            if a in ix['gruppi'] and b in ix['gruppi'] and a != b:
                for f in ix['facce'].values():
                    if f.get('g') == a: f['g'] = b; f['fisso'] = True
                if not ix['gruppi'][b].get('nome'): ix['gruppi'][b]['nome'] = ix['gruppi'][a].get('nome', '')
                ix['gruppi'].pop(a, None)
        elif action == 'diversi':                         # (4.7) la proposta "forse la stessa persona" e' sbagliata
            a, b = data.get('a'), data.get('b')
            if a in ix['gruppi'] and b in ix['gruppi'] and a != b:
                ix.setdefault('diversi', []).append(sorted([a, b]))
        elif action == 'split':
            f = ix['facce'].get(data.get('f'))
            if f:
                old = f.get('g'); _remember_non(ix, data.get('f'), old); f['g'] = _new_group(ix); f['fisso'] = True
                if old and not any(x.get('g') == old for x in ix['facce'].values()): ix['gruppi'].pop(old, None)
        elif action == 'move':                               # una faccia trascinata su un altro gruppo
            f = ix['facce'].get(data.get('f')); g = data.get('g')
            if f and g in ix['gruppi'] and f.get('g') != g:
                old = f.get('g'); _remember_non(ix, data.get('f'), old); f['g'] = g; f['fisso'] = True; f.pop('no', None)
                if old and not any(x.get('g') == old for x in ix['facce'].values()): ix['gruppi'].pop(old, None)
        elif action == 'noface':
            f = ix['facce'].get(data.get('f'))
            if f:
                old = f.get('g'); f['no'] = True; f['g'] = None
                if old and not any(x.get('g') == old for x in ix['facce'].values()): ix['gruppi'].pop(old, None)
        else:
            return False
        _save(ix)
    return True


def face_file(fid):
    _dirs()
    p = os.path.join(_faces(), os.path.basename(fid) + '.jpg')   # (5.03)
    return p if os.path.exists(p) else None
