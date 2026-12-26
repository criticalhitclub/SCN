"""SCN - (5.34) GLI SCANNER PER PELLICOLA COL CARICATORE (Nikon Coolscan coi driver universali): strisce e rullini (SA-21, SA-30) e
diapositive intelaiate (SF-200, SF-210).

STRISCE E RULLINI: si passa in fretta tutta la pellicola, un fotogramma del caricatore per volta, e la si ricuce lunga com'e'. Il passo del
motore (38,1 mm) non e' quello della macchina fotografica: su un rullino intero lo scarto arriva a mezzo fotogramma. Cosi' i fotogrammi si cercano
sulla pellicola vera, come col porta-pellicola di uno scanner piano, e si mostrano in un foglio di provini. Alla scansione ognuno si legge dal
punto giusto (--frame e --subframe), a fuoco, coi bit pieni e, se si vuole, con l'infrarosso nella stessa passata.
DIAPOSITIVE: PREVIEW carica e mostra la prima; SCAN la fa, la espelle, carica la prossima e va avanti finche' il caricatore e' vuoto."""
import os, time, datetime, numpy as np, cv2

PDPI = 200                                                 # l'anteprima: pochi secondi a fotogramma
COLONNE, BORDO_MM, MARGINE_MM = 6, 3.0, 1.0                # il foglio di provini: fotogrammi per colonna, nero tra uno e l'altro, pellicola attorno
VUOTO = 0.012                                              # sotto questa variazione (in densita') il fotogramma non ha niente


def ricuci(pezzi, passo_px):
    """i fotogrammi del caricatore, uno sotto l'altro al loro passo -> la striscia intera (i 0,3 mm tra uno e l'altro si ripetono)"""
    H = int(round(passo_px * len(pezzi))); W = min(p.shape[1] for p in pezzi); out = np.zeros((H, W, 3), pezzi[0].dtype)
    for k, p in enumerate(pezzi):
        y = int(round(k * passo_px)); fine = int(round((k + 1) * passo_px)); h = min(p.shape[0], fine - y); out[y:y + h] = p[:h, :W]
        if y + h < fine: out[y + h:fine] = p[h - 1:h, :W]
    return out


def _vuoto(z, mx):
    d = np.log10(np.clip(z[::2, ::2].astype(np.float32) / mx, 1e-4, 1)).mean(2); h, w = d.shape
    return float(d[h // 10:h - h // 10, w // 8:w - w // 8].std()) < VUOTO


def _righe(film, striscia, mx, dpi, kind, force):
    """-> (piano di film.analyze o None, [(inizio, fine, tagliato)] lungo la striscia, in punti)"""
    mm = dpi / 25.4; b = int(5 * mm); H, W = striscia.shape[:2]
    if kind != 'diapo':
        nero = cv2.copyMakeBorder(striscia, b, b, b, b, cv2.BORDER_CONSTANT, value=(0, 0, 0))
        plan = film.analyze(nero, mx, dpi, kind, gamma=1.0, force=force)
        if plan['kind'] != 'diapo' and plan['frames']:
            fr = []
            for f in plan['frames']:
                c = np.array(f['corners']) - b; fr.append((float(c[:, 1].min()), float(c[:, 1].max()), bool(f.get('partial')), float(c[:, 0].min()), float(c[:, 0].max())))
            return plan, fr
        if plan['kind'] not in ('diapo', 'auto'): return plan, []
    lin = striscia.astype(np.float32) / mx; g = film.gapness(lin, None, 'diapo')          # diapositive non tagliate: tra una e l'altra e' nero
    fr, _ = film.segment_frames(g, mm, '35', 'diapo'); return None, [(float(a), float(z), False, 0.0, float(W)) for a, z in (t[:2] for t in fr)]


def foglio(film, striscia, mx, dpi, passo_px, n, kind='auto', force=None):
    """La pellicola intera -> (foglio di provini, piano come quello di film.analyze, celle). celle[i] = (x, y nel foglio, x, y nella striscia, w, h)"""
    mm = dpi / 25.4; H, W = striscia.shape[:2]; plan, fr = _righe(film, striscia, mx, dpi, kind, force)
    if not fr:                                             # niente trovato: i fotogrammi come li conta il caricatore
        L = min(passo_px, 36.0 * mm); fr = [(k * passo_px + (passo_px - L) / 2, k * passo_px + (passo_px + L) / 2, False, 0.0, float(W)) for k in range(n)]
    trovati = plan is not None and len(plan['frames']) == len(fr); m = MARGINE_MM * mm; b = int(BORDO_MM * mm)
    ordine = sorted(range(len(fr)), key=lambda i: fr[i][0]); hc = int(max(z - a for a, z, *_ in fr) + 2 * m); nc = (len(fr) - 1) // COLONNE + 1; nr = min(len(fr), COLONNE)
    foglio_ = np.zeros((b + nr * (hc + b), b + nc * (W + b), 3), striscia.dtype); celle, frames, windows, winfo = [None] * len(fr), [None] * len(fr), [None] * len(fr), []
    for posto, i in enumerate(ordine):
        a, z, part, xa, xz = fr[i]; ox, oy = b + (posto // COLONNE) * (W + b), b + (posto % COLONNE) * (hc + b)
        y0 = int(round((a + z) / 2 - hc / 2)); s0, s1 = max(0, y0), min(H, y0 + hc); foglio_[oy + s0 - y0:oy + s1 - y0, ox:ox + W] = striscia[s0:s1]
        celle[i] = (ox, oy, 0, y0, W, hc); rect = ((ox + W / 2.0, oy + hc / 2.0), (float(W), float(hc)), 0.0); M, _, _ = film.strip_matrix(rect)
        box = (max(0.0, xa), a - y0, min(float(W), xz), z - y0); q = np.array([[box[0], box[1]], [box[2], box[1]], [box[2], box[3]], [box[0], box[3]]]) + (ox, oy)
        frames[i] = dict(window=i, M=M, box=list(box), corners=q.tolist(), partial=part); windows[i] = rect
    base, k_ = (plan or {}).get('base'), (plan or {}).get('kind') or kind; st, crops = (plan or {}).get('stats'), (plan or {}).get('crops')
    if not trovati or st is None:
        crops = [striscia[max(0, int(a)):int(z), int(xa):int(xz)][::2, ::2].astype(np.float32) / mx for a, z, _, xa, xz in fr]; crops = [c for c in crops if c.size]
        if k_ == 'auto': k_ = film.guess_kind(crops)
        if k_ == 'diapo': base = None
        elif base is None: base = film.film_base([striscia.astype(np.float32) / mx])
        st = film.roll_stats(crops, k_, base)
    for i, f in enumerate(frames):                         # caricatore da 40 con un rullino da 36: in fondo non c'e' niente da scansionare
        a, z = fr[i][:2]; pezzo = striscia[max(0, int(a)):int(z)]
        if pezzo.size == 0 or _vuoto(pezzo, mx): f['partial'] = True
    fmt = (plan or {}).get('format') or ('diapositiva' if k_ == 'diapo' else '24x36')
    piano = dict(dpi=dpi, gamma=1.0, scale=1.0, kind=k_, frames=frames, format=fmt, windows=windows, winfo=[dict(fam='35', fmt=fmt, forced=False)] * len(fr),
                 base=None if base is None else [float(v) for v in base], stats=st, crops=crops, glass=False)
    return foglio_, piano, celle


def piano(film, F, kind, force):
    """l'anteprima del caricatore analizzata (di nuovo, se tipo o formato cambiano) -> mette arr, plan e celle in F"""
    C = F['car']
    if C['tipo'] == 'striscia': F['arr'], F['plan'], C['celle'] = foglio(film, C['striscia'], F['mx'], F['pdpi'], C['passo'] * F['pdpi'], C['fatti'], kind, force)
    else: F['arr'], F['plan'] = diapositiva(film, C['foto'], F['mx'], F['pdpi'], kind)
    return F['plan']


def dove(C, area, pdpi):
    """un'area del foglio di provini (x0, y0, x1, y1 in pollici) -> (numero del fotogramma del caricatore, spostamento, (x, y, w, h) dentro, area letta davvero nel foglio)"""
    cx, cy = (area[0] + area[2]) / 2 * pdpi, (area[1] + area[3]) / 2 * pdpi
    ox, oy, sx, sy, w, h = min(C['celle'], key=lambda c: max(c[0] - cx, cx - c[0] - c[4], 0) + max(c[1] - cy, cy - c[1] - c[5], 0))
    x0, x1 = max(0.0, area[0] - ox / pdpi), min(C['largo'], area[2] - ox / pdpi); y0, y1 = area[1] + (sy - oy) / pdpi, area[3] + (sy - oy) / pdpi
    if y1 - y0 > C['alto']: m = (y0 + y1) / 2; y0, y1 = m - C['alto'] / 2, m + C['alto'] / 2       # il motore legge al massimo un passo per volta
    y0, y1 = max(0.0, y0), min(C['passo'] * C['n'], y1); n = min(C['n'], int(y0 / C['passo'] + 1e-6) + 1); sub = max(0.0, y0 - (n - 1) * C['passo'])
    return n, sub, (x0, 0.0, x1 - x0, y1 - y0), (x0 + ox / pdpi, y0 - (sy - oy) / pdpi, x1 + ox / pdpi, y1 - (sy - oy) / pdpi)


def diapositiva(film, a, mx, dpi, kind):
    """una diapositiva (o un negativo intelaiato): la finestra del telaietto, la foto e' quello che c'e' dentro. -> (immagine col nero attorno, piano)"""
    mm = dpi / 25.4; b = int(BORDO_MM * mm); nero = cv2.copyMakeBorder(a, b, b, b, b, cv2.BORDER_CONSTANT, value=(0, 0, 0)); H, W = a.shape[:2]
    lum = a.astype(np.float32).max(2) / mx; on = lum > max(0.004, float(np.percentile(lum, 99)) * 0.02)
    def lati(v, n):                                        # la prima e l'ultima riga (o colonna) con dentro la foto, se la finestra ha senso
        i = np.flatnonzero(v > 0.12); return (int(i[0]), int(i[-1]) + 1) if len(i) and i[-1] - i[0] > n else (0, len(v))
    x0, x1 = lati(on.mean(0), 18 * mm); y0, y1 = lati(on.mean(1), 18 * mm); q = 0.25 * mm; x0, y0, x1, y1 = x0 + q, y0 + q, x1 - q, y1 - q
    k_ = 'diapo' if kind == 'auto' else kind; f = np.clip(a[int(y0):int(y1), int(x0):int(x1)].astype(np.float32) / mx, 0, 1); base = None if k_ == 'diapo' else np.percentile(f.reshape(-1, 3), 99.8, axis=0)
    rect = ((b + W / 2.0, b + H / 2.0), (float(W), float(H)), 0.0); M, w_, h_ = film.strip_matrix(rect); c = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]) + b
    if W > H: c = c[[1, 2, 3, 0]]                          # nel verso della striscia: il lato lungo
    s = (M @ np.vstack([c.T, np.ones(4)])).T; box = [float(s[:, 0].min()), float(s[:, 1].min()), float(s[:, 0].max()), float(s[:, 1].max())]
    return nero, dict(dpi=dpi, gamma=1.0, scale=1.0, kind=k_, frames=[dict(window=0, M=M, box=box, corners=c.tolist(), partial=False)], format='diapositiva', windows=[rect],
                      winfo=[dict(fam='diapo', fmt='diapositiva', forced=False)], base=None if base is None else [float(v) for v in base], stats=film.roll_stats([f[::2, ::2]], k_, base),
                      crops=[f[::3, ::3].copy()], glass=False)


# ----------------------------------------------------------------------------- il lavoro (W = core.Worker)
def apri(W, core):
    """che cosa c'e' montato sullo scanner adesso -> dizionario di sane.caricatore() o None (nessun caricatore: si fa come sempre)"""
    import sane
    try: c = sane.SaneScanner(core.CFG.get('id'), log=lambda m: None, film=True).caricatore()
    except Exception as e: core.log_line(f'caricatore: {e}'); return None
    core.log_line(f'caricatore: {c}'); return c if c['tipo'] else None


def _leggi(W, core, film, dpi, path, una=False, **kw):
    """una passata del caricatore, coi recuperi di sempre -> (percorso, dati del driver)"""
    W._fotogramma = kw; W._una = una
    try: W._grezza = True; W._info = {}; W.scan(dpi, 0, 0, 0, 0, path=path, color=True, backend='sane-film')
    finally: W._fotogramma = None; W._una = W._grezza = False
    return path, dict(W._info or {})


def anteprima(W, core, c):
    """PREVIEW con un caricatore montato"""
    import film
    os.makedirs(core.DIR_ANTE, exist_ok=True); os.makedirs(core.DIR_ARRIVO_FATTE, exist_ok=True); W._film_forget()
    nome = lambda k: os.path.join(core.DIR_ANTE, f'{core.LY.preview_prefix("film_twain")}{datetime.datetime.now():%Y%m%d_%H%M%S}_{k:02d}.tif'); C = dict(c); real = float(PDPI)
    if c['tipo'] == 'diapo':
        W.say('busy', on=True, text='Slide feeder: loading the first slide…', total=1); p, i = _leggi(W, core, film, PDPI, nome(1), carica=True, fuoco=False)
        a, mx, _ = film.load_raw(p); C['foto'] = film.fix_endian(a); real = float(i.get('dpi') or PDPI); C['fatti'] = 1
    else:
        W.say('busy', on=True, text=f'Film feeder: quick look at {c["n"]} frames…', total=c['n']); pezzi = []; vuoti = 0; mx = 65535.0
        for k in range(1, c['n'] + 1):
            if W.cancel.is_set(): raise core.Cancelled()
            W.say('status', text=f'Film feeder: quick look, frame {k}/{c["n"]}…')
            try: p, i = _leggi(W, core, film, PDPI, nome(k), una=k > 1, n=k, fuoco=False)
            except (core.Cancelled, core.ScanNeedsUser): raise
            except Exception as e:                         # oltre la fine della pellicola certi modelli danno errore: si tiene quello che c'e'
                if k == 1: raise
                core.log_line(f'caricatore: il fotogramma {k} non si legge ({e}), la pellicola finisce qui'); break
            a, mx, _ = film.load_raw(p); a = film.fix_endian(a); real = float(i.get('dpi') or PDPI); pezzi.append(a)
            try: os.remove(p)
            except OSError: pass
            vuoti = vuoti + 1 if _vuoto(a, mx) else 0
            if vuoti >= 3 and c['n'] > 6: core.log_line(f'caricatore: tre fotogrammi vuoti di fila, la pellicola finisce al {k - 3}'); pezzi = pezzi[:-2]; break
        C['fatti'] = len(pezzi); C['striscia'] = ricuci(pezzi, c['passo'] * real)
    F = dict(py32=None, mx=mx, pdpi=real, inv=False, file=None, pv=int(time.time() * 1000), gamma=1.0, bits=16 if mx > 255 else 8, car=C)
    plan = piano(film, F, core.FILM.get('tipo', 'auto'), core.film_force()); W._roll_lock(plan); W.film = F
    W._show_film_preview(F['arr'], mx, plan, real, live=True)
    n = sum(1 for f in plan['frames'] if not f.get('partial'))
    if c['tipo'] == 'diapo': W.say('status', text='First slide loaded. SCAN does this one and then all the others in the feeder, one after the other, with the same settings.')
    else: W.say('status', text=f'{n} frames found on the film. Choose the ones you want, then press SCAN.')
    W.say('ding', ok=bool(n)); return True


def _dato(p, i, area, mx=None):
    return dict(file=p, passes=[p], ir=i.get('ir'), gamma=1.0, xres_img=float(i['dpi']), area=list(area), w_in=area[2] - area[0], h_in=area[3] - area[1])


def scansiona(W, core, items, dpi, base, meta, ir, P):
    """SCAN sui fotogrammi scelti nel foglio di provini: ognuno dal suo punto preciso della pellicola"""
    import film
    F = W.film; C = F['car']; n = len(items); err = ''; piu = min(P, C['campioni']); ir = bool(ir and C['ir'])
    if C['tipo'] == 'diapo': return diapositive(W, core, items[0], dpi, base, meta, ir, piu)
    for k, it in enumerate(items):
        if W.cancel.is_set(): raise core.Cancelled()
        t = time.time(); num, sub, dentro, area = dove(C, it['area'], F['pdpi'])
        W.say('step', i=k + 1, n=n, idx=it['idx'], text=f'{meta["roll"]} · frame {k + 1}/{n}: scanning at {dpi} dpi' + (' + infrared' if ir else '') + '…')
        try: p, i = _leggi(W, core, film, dpi, f'{base}_{k + 1:02d}.tif', n=num, sub=sub, area=dentro, ir=ir, campioni=piu)
        except (core.Cancelled, core.ScanNeedsUser): raise
        except Exception as e: err = str(e); core.log_line(f'caricatore: fotogramma {num} non letto: {e}'); continue
        W._film_frame(it, k, _dato(p, i, area), meta, time.time() - t)
    return {'ok': any(it.get('ok') for it in items), 'error': err}


def diapositive(W, core, primo, dpi, base, meta, ir, piu):
    """tutte le diapositive del caricatore: scansione, espulsione, la prossima; la prima col riquadro scelto nell'anteprima"""
    import film, sane
    prima = W.film; C = prima['car']; sc = sane.SaneScanner(core.CFG.get('id'), log=core.log_line, film=True); k = 0; crops = []; fatte = []; fermo = ''; b = BORDO_MM / 25.4; b = int(b * prima['pdpi']) / prima['pdpi']
    try:
        while True:
            t = time.time(); W.say('step', i=k + 1, n=k + 1, idx=primo['idx'], text=f'{meta["roll"]} · slide {k + 1}: scanning at {dpi} dpi' + (' + infrared' if ir else '') + '…')
            try: p, i = _leggi(W, core, film, dpi, f'{base}_{k + 1:02d}.tif', carica=True, ir=ir, campioni=piu)
            except core.ScanNeedsUser as e:
                if str(e) == sane.VUOTO_DIAPO and k: break
                if not k: raise
                fermo = str(e); break
            except core.Cancelled: raise
            except Exception as e:
                if not k: raise
                fermo = str(e); core.log_line(f'caricatore: diapositiva {k + 1}: {e}'); break
            a, mx, _ = film.load_raw(p); a = film.fix_endian(a); real = float(i['dpi']); it = primo; H, Wd = a.shape[:2]
            if k:
                q = prima['pdpi'] / real; sm = cv2.resize(a, (max(1, round(Wd * q)), max(1, round(H * q))), interpolation=cv2.INTER_AREA); F = dict(prima)
                F['arr'], F['plan'] = diapositiva(film, sm, mx, prima['pdpi'], meta['kind']); F['mx'] = mx; W.film = F
                it = dict(idx=primo['idx'], corners=np.array(F['plan']['frames'][0]['corners']), fi=0, area=None)
                if meta.get('bordo'): pass                 # il bordo scelto lo aggiunge _film_frame
            crops += W.film['plan']['crops']               # nero e bianco: su tutte quelle passate finora, cosi' una foto di notte resta di notte
            if meta['kind'] == 'diapo': meta['st'] = film.roll_stats(crops, 'diapo', None)
            else: meta['st'] = W.film['plan']['stats']
            meta['by_fi'] = False; meta['n'] = k + 1; W._film_frame(it, k, _dato(p, i, (b, b, b + Wd / real, b + H / real)), meta, time.time() - t); fatte.append(it); k += 1
            if C['espelle']: sc.espelli()
            if W.cancel.is_set(): fermo = 'stopped'; break
    finally:
        W.film = prima
    primo['ok'] = primo.get('ok') or bool(fatte); meta['fatte'] = k; W._bg_wait(say=True)
    if fermo and fermo != 'stopped': W.say('status', text=f'{k} slides done, then the feeder stopped: {fermo}')
    return {'ok': bool(fatte), 'error': fermo, 'fermo': fermo}


def espelli(core):
    import sane
    return sane.SaneScanner(core.CFG.get('id'), log=core.log_line, film=True).espelli()
