"""SCN - (5.33) CANCELLARE UNA FOTO (richiesta di depahk, issue #13).

La foto esce dall'archivio con tutto quello che SCN ha fatto per lei: il file finito, il suo retro sicuro, la scansione grezza, l'originale
prima del restauro, il TIFF a 16 bit, i tagli di prima, le copie di "export", il nome, le etichette, le facce. Un retro ancora DA VERIFICARE
resta: potrebbe essere di un'altra foto. I file scelti con FOLDER li toglie FOLDER, se li' e' acceso "remove copies of deleted photos".

Niente si perde subito: ogni volta si fa una cartella in .scn/deleted (archivi vecchi: _cancellate) con i file e un elenco (elenco.json) che
dice dov'erano. UNDO li rimette al loro posto; solo "delete for good", nella finestra FOLDER, li toglie davvero dal disco. L'elenco si scrive
PRIMA di spostare: se si interrompe a meta', la foto torna com'era. Se un file e' aperto in un altro programma la foto resta intera."""
import os, re, json, time, shutil, threading, traceback
import layout as LY, upath

NOMI = re.compile(r'(CS_\d{4,}|R\d{4}_\d{2,3})')
_L = threading.RLock()
CARTELLE = ('cut', 'cut_film', 'master16', 'uncut', 'uncut_film', 'unrestored', 'restored_old', 'before_recut', 'cut_tests', 'shapes', 'thumbs', 'thumbs_restored')
PESO = CARTELLE[:9]                                             # miniature e forme non si contano


def _core():
    import core
    return core


def cartella(): return LY.path(_core().OUT, 'deleted')


def valido(n):
    """il nome di una foto, di un fotogramma o di un retro dell'archivio (mai un percorso)"""
    return isinstance(n, str) and bool(re.fullmatch(r'[A-Za-z0-9_]{3,80}', n)) and bool(NOMI.fullmatch(n) or LY.is_back(n))


def _regola(n):
    if LY.is_back(n):                                           # solo quel retro: CS_0001_back, non CS_0001_back_TO_CHECK
        dopo = r'(?![0-9A-Za-z])(?!_\d)' + ('' if LY.is_to_check(n) else f'(?!{re.escape(LY.get("check"))})')
    else: dopo = r'(?![0-9])' + f'(?!{re.escape(LY.get("back") + LY.get("check"))})'
    return re.compile(r'(?:\d{8}_\d{6}_)?' + re.escape(n) + dopo)


def file_di(n):
    """i file di questa foto, dal piu' importante -> [percorso dentro l'archivio]"""
    c = _core(); r = _regola(n); o = []; viste = set()
    for k in CARTELLE:
        d = LY.path(c.OUT, k); dd = [d]
        if k in ('cut_film', 'uncut_film') and not LY.is_back(n): dd.append(os.path.join(d, n[:5]))         # le cartelle vecchie, una per rullino
        for q in dd:
            if os.path.normcase(q) in viste: continue
            viste.add(os.path.normcase(q))
            try: ee = sorted(e.name for e in os.scandir(q) if e.is_file(follow_symlinks=False))
            except OSError: continue
            o += [os.path.relpath(os.path.join(q, f), c.OUT) for f in ee if r.match(f) and not f.endswith('.tmp')]
    for m in _json(LY.path(c.OUT, 'export_index'), {}).items():
        if isinstance(m[1], dict) and m[1].get('file') and (m[0] == n or not LY.is_back(n) and m[0] == LY.back_name(n)):
            q = os.path.join(LY.path(c.OUT, 'export'), os.path.basename(m[1]['file']))
            if os.path.isfile(q): o.append(os.path.relpath(q, c.OUT))
    return list(dict.fromkeys(o))


def _finiti(ff):
    """le foto finite tra questi file: quelle di "cut" e di "cut/film" (non i TIFF a 16 bit, i contorni, le copie)"""
    a, b = (LY.DIRS[k].replace('/', os.sep) for k in ('cut', 'cut_film'))
    return [f for f in ff if os.path.dirname(f) in (a, b) or os.path.dirname(os.path.dirname(f)) == b if f.lower().endswith(('.png', '.tif', '.jpg'))]


def _json(p, alt):
    try:
        with open(p, encoding='utf-8') as fh: d = json.load(fh)
        return d if isinstance(d, type(alt)) else alt
    except (OSError, ValueError): return alt


def _scrivi(p, d): upath.scrivi_dati(p, d)


# ---------------------------------------------------------------- quello che si sa della foto (nomi, etichette, tagli, facce)
def _tre(c): return (('tagli', c.TAGLI_FILE, c._TAGLI_LOCK), ('tipi', c.TIPI_FILE, c._TIPI_LOCK), ('export', LY.path(c.OUT, 'export_index'), _L))


def _stacca(nomi, segna=lambda o: None):
    """toglie le voci di queste foto dai file di dati e le restituisce. Prima si leggono tutte e si danno a segna (che le scrive
    nell'elenco), poi si tolgono: se ci si ferma in mezzo il nome e le etichette ci sono ancora da qualche parte"""
    c = _core(); import iptc; o = {}
    d = c.nomi_load(); o['nomi'] = {n: d[n] for n in nomi if n in d}
    d = iptc.leggi()['foto']; o['iptc'] = {n: d[n] for n in nomi if n in d}
    for k, p, lk in _tre(c):
        with lk: d = _json(p, {}); o[k] = {n: d[n] for n in nomi if n in d}
    segna(o)
    def via():
        if o['nomi']: c.nomi_set({n: '' for n in o['nomi']})
    def via_iptc():
        if o['iptc']: iptc.scorda(list(o['iptc']))
    def via_tre(k, p, lk):
        if not o[k]: return
        with lk: d = upath.leggi_dati(p); [d.pop(n, None) for n in nomi]; _scrivi(p, d)
    for f, a in [(via, ()), (via_iptc, ())] + [(via_tre, x) for x in _tre(c)]:
        try: f(*a)                                              # un file occupato non ferma gli altri: la voce rimasta non fa danni
        except OSError: c.log_line('cestino, dati: ' + traceback.format_exc()[-300:])
    try: o['facce'] = _facce_via(nomi)
    except Exception: c.log_line('cestino, facce: ' + traceback.format_exc()[-300:])
    return o


def _riattacca(o):
    c = _core(); import iptc
    if o.get('nomi'): c.nomi_set(o['nomi'])
    if o.get('iptc'):
        with iptc._L:
            d = iptc.per_scrivere()
            for n, v in o['iptc'].items(): d['foto'].setdefault(n, v)
            iptc._salva(d)
    for k, p, lk in _tre(c):
        if o.get(k):
            with lk: d = upath.leggi_dati(p); [d.setdefault(n, v) for n, v in o[k].items()]; _scrivi(p, d)
    try: _facce_torna(o.get('facce') or {})
    except Exception: c.log_line('cestino, facce: ' + traceback.format_exc()[-300:])


def _facce_via(nomi):
    import volti
    with volti._LOCK:
        if volti.STATE['running'] or not os.path.exists(volti._index()): return {}          # se sta guardando le foto, a fine giro se ne accorge da se'
        ix = volti._load(); s = set(nomi); o = {'foto': {}, 'facce': {}, 'gruppi': {}}
        for n in s & set(ix['foto']): o['foto'][n] = ix['foto'].pop(n)
        for f in [f for f, v in ix['facce'].items() if v.get('foto') in s]: o['facce'][f] = ix['facce'].pop(f)
        usati = {v.get('g') for v in ix['facce'].values()}
        for g in {v.get('g') for v in o['facce'].values()} - usati:
            if g in ix['gruppi']: o['gruppi'][g] = ix['gruppi'].pop(g)
        if o['foto'] or o['facce']: volti._save(ix)
    return o if o['foto'] or o['facce'] else {}


def _facce_torna(o):
    if not o: return
    import volti
    with volti._LOCK:
        if volti.STATE['running']: return                      # le ritrova da se' al prossimo giro
        ix = volti._load()
        for g, v in o['gruppi'].items(): ix['gruppi'].setdefault(g, v)
        for f, v in o['facce'].items():
            if v.get('g') is not None and v['g'] not in ix['gruppi']: v = dict(v, g=None)
            ix['facce'].setdefault(f, v)
        for n, v in o['foto'].items(): ix['foto'].setdefault(n, v)
        volti._save(ix)


# ---------------------------------------------------------------- via, indietro, per sempre
def guarda(nomi):
    """quello che la finestra di conferma deve dire: quali file spariscono dalla cartella"""
    c = _core(); foto = []
    for n in dict.fromkeys(x for x in nomi if valido(x)):
        ff = file_di(n); fin = _finiti(ff)
        if not fin: continue
        foto.append({'nome': n, 'file': [LY.ROOT_NAME + os.sep + f for f in fin], 'altri': len([f for f in ff if f not in fin and not re.search(r'thumbs|shapes|_miniature|forme', f)]),
                     'retro': not LY.is_back(n) and any(LY.is_back(os.path.basename(f)) for f in fin)})
    import copie; k = copie.leggi()
    return {'foto': foto, 'copie': bool(k['attivo'] and not k['togli']), 'dove': cartella()}


def _sposta(a, b):
    os.makedirs(os.path.dirname(b), exist_ok=True)
    for i in range(6):                                          # un antivirus o l'anteprima di Windows lo tengono aperto un attimo
        try: os.replace(a, b); return
        except PermissionError:
            if i == 5: raise
            time.sleep(.15)
        except OSError as e:
            if e.errno != 18: raise                             # un altro disco (cartella collegata): si copia, poi si toglie
            shutil.copy2(a, b + '.tmp'); os.replace(b + '.tmp', b); os.remove(a); return


def cancella(nomi):
    """-> (nomi spostati, [(nome, perche' no)]). Il giro intero e' UNA cartella: UNDO rimette tutto insieme"""
    c = _core(); nomi = list(dict.fromkeys(n for n in nomi if valido(n))); fatti = []; no = []
    with _L:
        g = os.path.join(cartella(), time.strftime('%Y%m%d_%H%M%S')); i = 1
        g0 = g
        while os.path.exists(g): i += 1; g = f'{g0}_{i:02d}'
        os.makedirs(g); e = {'quando': time.strftime('%Y-%m-%dT%H:%M:%S'), 'nomi': [], 'file': [], 'dati': {}}; ep = os.path.join(g, 'elenco.json')
        for n in nomi:
            with c.FILE_LOCK:
                ff = file_di(n)
                if not _finiti(ff): no.append((n, 'missing')); continue
                e['nomi'].append(n); e['file'] += ff; _scrivi(ep, e); mossi = []
                try:
                    for f in ff: _sposta(os.path.join(c.OUT, f), os.path.join(g, 'file', f)); mossi.append(f)
                except OSError as x:
                    for f in mossi: _sposta(os.path.join(g, 'file', f), os.path.join(c.OUT, f))
                    e['nomi'].remove(n); e['file'] = [f for f in e['file'] if f not in ff]; _scrivi(ep, e)
                    c.log_line(f'cestino: {n} resta dov\'era: {x}'); no.append((n, 'open')); continue
            tutti = [n] + ([] if LY.is_back(n) else sorted({os.path.splitext(os.path.basename(f))[0] for f in _finiti(ff)} - {n}))
            def segna(o):
                for k, v in o.items():
                    if k == 'facce':
                        for a, b in v.items(): e['dati'].setdefault(k, {}).setdefault(a, {}).update(b)
                    else: e['dati'].setdefault(k, {}).update(v)
                _scrivi(ep, e)
            segna(_stacca(tutti, segna))
            fatti.append(n)
        if not fatti: shutil.rmtree(g, ignore_errors=True)
    if fatti: c.log_line(f'cancellate {len(fatti)} foto ({", ".join(fatti[:8])}{"…" if len(fatti) > 8 else ""}): i file sono in {os.path.relpath(g, c.OUT)}')
    return fatti, no


def _giri():
    try: return sorted(d for d in os.listdir(cartella()) if os.path.isfile(os.path.join(cartella(), d, 'elenco.json')))
    except OSError: return []


def _parte(dati, sospesi, resta):
    """Separa i dati delle foto ripristinate da quelli di un futuro UNDO."""
    def prendi(n): return (n in sospesi) == resta
    parte = {k: {n: v for n, v in d.items() if prendi(n)} for k, d in dati.items() if k != 'facce'}
    volti = dati.get('facce')
    if volti:
        foto = {n: v for n, v in volti['foto'].items() if prendi(n)}
        facce = {f: v for f, v in volti['facce'].items() if prendi(v.get('foto'))}
        gruppi = {v.get('g') for v in facce.values()}
        if foto or facce:
            parte['facce'] = dict(foto=foto, facce=facce, gruppi={g: v for g, v in volti['gruppi'].items() if g in gruppi})
    return parte


def _dati_occupati(dati):
    """Un'altra foto può aver lasciato i suoi dati anche se il PNG è già stato spostato."""
    import iptc
    c = _core()
    presenti = {'nomi': c.nomi_load(), 'iptc': iptc.leggi()['foto']}
    for k, p, lk in _tre(c):
        with lk: presenti[k] = _json(p, {})
    return {n for k, valori in presenti.items() for n, v in valori.items() if v != dati.get(k, {}).get(n)}


def rimetti():
    """l'ultimo giro torna al suo posto -> (nomi tornati, nomi occupati da un'altra foto)"""
    c = _core()
    with _L:
        gg = _giri()
        if not gg: return [], []
        g = os.path.join(cartella(), gg[-1]); ep = os.path.join(g, 'elenco.json'); e = _json(ep, {}); A = lambda f: os.path.join(g, 'file', f); B = lambda f: os.path.join(c.OUT, f)
        dentro = lambda f: isinstance(f, str) and os.path.abspath(B(f)).startswith(os.path.abspath(c.OUT) + os.sep)
        ff = [f for f in e.get('file') or [] if dentro(f) and os.path.isfile(A(f))]; occ = []
        dati = e.get('dati') or {}; sospesi = set()
        occupati = _dati_occupati(dati) if e.get('sospeso') else set()
        # Una copia in export può avere un nome scelto a mano, senza il numero della foto.
        esportate = {os.path.join(LY.DIRS['export'], os.path.basename(v['file'])): n
                     for n, v in dati.get('export', {}).items() if isinstance(v, dict) and v.get('file')}
        with c.FILE_LOCK:
            for n in e.get('nomi') or []:
                r = _regola(n); suoi = [f for f in ff if r.match(esportate.get(f) or os.path.basename(f))]
                nomi = {n} | {os.path.splitext(os.path.basename(f))[0] for f in _finiti(suoi)}
                if nomi & occupati or any(os.path.lexists(B(f)) for f in suoi):
                    occ.append(n); sospesi.update(nomi)
                    ff = [f for f in ff if f not in suoi]
            for f in ff:
                _sposta(A(f), B(f))
        ok = [n for n in e.get('nomi') or [] if n not in occ]
        if ok: _riattacca(_parte(dati, sospesi, False) if occ else dati)
        if occ:
            e.update(nomi=occ, sospeso=True, file=[f for f in e['file'] if dentro(f) and os.path.isfile(A(f))],
                     dati=_parte(dati, sospesi, True))
            _scrivi(ep, e)
        else: shutil.rmtree(g, ignore_errors=True)
    c.log_line(f'rimesse {len(ok)} foto cancellate' + (f', {len(occ)} no: il numero ora e\' di un\'altra foto' if occ else ''))
    return ok, occ


def svuota():
    """per sempre. Si tolgono solo le cartelle fatte da qui (quelle con l'elenco)"""
    with _L:
        n = 0
        for d in _giri(): n += len(_json(os.path.join(cartella(), d, 'elenco.json'), {}).get('nomi') or []); shutil.rmtree(os.path.join(cartella(), d), ignore_errors=True)
        import animazione; na = animazione.svuota()             # (5.33) anche le animazioni cancellate e i fotogrammi tolti
    _core().log_line(f'cestino svuotato: {n} foto' + (f', {na} animazioni' if na else '')); return n


def stato():
    n = b = 0
    for d in _giri():
        n += len(_json(os.path.join(cartella(), d, 'elenco.json'), {}).get('nomi') or [])
        for r, _, ff in os.walk(os.path.join(cartella(), d)):
            for f in ff:
                try: b += os.path.getsize(os.path.join(r, f))
                except OSError: pass
    import animazione; na, ba = animazione.peso_tolte()
    return {'foto': n, 'byte': b + ba, 'animazioni': na}
