"""SCN - (5.32) FOLDER: le foto finite anche con i nomi, le sottocartelle e i formati scelti da chi usa SCN.
Dalla proposta di TheTartalex (vedi CREDITS.txt), adattato.

L'archivio resta quello di sempre (cut/CS_0001.png: serve a SCN per abbinare i retri, rifare i tagli, le persone). Qui si
tengono allineate delle COPIE, nella cartella scelta:
  - i nomi e le sottocartelle vengono da un modello con parti fra graffe: {number} {date} {place}... (vedi PARTI);
  - la foto nel formato scelto nella finestra principale e, volendo, altre copie della stessa foto: ognuna col suo formato, bit,
    risoluzione e sottocartella (il TIFF a 48 bit e 1200 dpi, e un JPG a 300 dpi dentro "jpg");
  - retri accanto, in una sottocartella loro o niente; una seconda copia di sicurezza;
  - un indice per cartella dice quali file ha fatto SCN: gli altri non si toccano mai, e una copia cambiata da te non si
    sovrascrive e non si cancella (la nuova si chiama "nome (2)");
  - prima di sovrascrivere, rinominare o cancellare si controlla che il file sia proprio quello scritto da SCN (impronta del
    contenuto); un nome occupato da altro non si tocca, si passa a "nome (2)"; niente si cancella se la cartella e' sparita o vuota
    (disco staccato) o se l'archivio non si legge;
  - ogni mossa si scrive prima in un giornale: interrotta a meta' (corrente, SCN chiuso), al giro dopo si riprende da li';
  - si copia davvero (niente collegamenti): modificare una copia non cambia l'originale.
Spento (cosi' nasce): resta tutto com'era, compresa la copia nel formato scelto in 'export' (core.sync_exports)."""
import os, re, json, time, errno, shutil, hashlib, threading, traceback, unicodedata
import layout as LY

DEF = {'attivo': False, 'dest': '', 'nome': '{number} - {text}', 'sotto': '', 'copie': [], 'retri': 'accanto',
       'parola_retro': '', 'vuoto': '', 'titoli': [], 'ultima': 0, 'auto': True, 'apri': False, 'togli': False, 'sicurezza': ''}
PARTI = ('number', 'n', 'text', 'date', 'year', 'decade', 'place', 'person', 'people', 'title', 'scan_date', 'scan_year', 'scan_month', 'scan_day', 'kind', 'roll')
PAROLE = {'en': ('back', 'To sort', 'Prints', 'Film'), 'it': ('retro', 'Da sistemare', 'Stampe', 'Pellicola'), 'fr': ('dos', 'À trier', 'Tirages', 'Films'),
          'es': ('reverso', 'Por ordenar', 'Copias', 'Película'), 'de': ('Rückseite', 'Zu sortieren', 'Abzüge', 'Film')}
FORMATI = {'png': '.png', 'tiff': '.tif', 'jpeg': '.jpg', 'jxl': '.jxl'}
STATO = {'fase': '', 'fatti': 0, 'totale': 0, 'ultimo': '', 'errore': ''}
OCCUPATO = lambda: False
AVVISA = lambda: None
SCRITTE = lambda quante, dove: None      # (5.33) un giro ha scritto delle copie ({formato: quante}) nella cartella 'dove': lo dice la riga di stato
_FATTE = []                                 # i formati delle copie scritte nella cartella di adesso, una voce per file
_L = threading.RLock(); _GIRO = threading.Lock(); _SV = threading.Event(); _MEM = {}


def _core():
    import core
    return core


def _tec(n):
    c = _core(); d = LY.path(c.OUT, 'tech')
    return os.path.join(d, n if LY.active() == 'en' else '_' + n)


def _leggi_json(p, alt):
    try:
        with open(p, encoding='utf-8') as fh: return json.load(fh)
    except (OSError, ValueError): return alt


def _scrivi_json(p, x):
    with open(p + '.tmp', 'w', encoding='utf-8') as fh: json.dump(x, fh, ensure_ascii=False); fh.flush(); os.fsync(fh.fileno())
    os.replace(p + '.tmp', p)


# ---------------------------------------------------------------- impostazioni e cartelle recenti
def leggi():
    import lingua
    c = dict(DEF, **{k: v for k, v in (_leggi_json(_tec('folder.json'), {}) or {}).items() if k in DEF or k == 'parole'})
    w = c.get('parole') if isinstance(c.get('parole'), list) and len(c['parole']) == 4 else list(PAROLE[lingua.attuale()])
    c['parole'] = w; c['parola_retro'] = _pulisci(c['parola_retro']) or w[0]; c['vuoto'] = _pulisci(c['vuoto']) or w[1]
    return c


def controlla(d, vecchio=None):
    """impostazioni arrivate dalla finestra -> impostazioni valide (ValueError con un messaggio inglese)"""
    v = dict(vecchio or leggi())
    for k in ('attivo', 'auto', 'apri', 'togli'):
        if k in d: v[k] = d[k] in (True, 1, 'on', 'true')
    for k in ('nome', 'sotto', 'parola_retro', 'vuoto'):
        if k in d: v[k] = str(d[k]).strip()[:200]
    if d.get('retri') in ('accanto', 'sotto', 'no'): v['retri'] = d['retri']
    if isinstance(d.get('copie'), list):
        v['copie'] = []
        for r in [x for x in d['copie'] if isinstance(x, dict)][:8]:
            f = r.get('fmt') if r.get('fmt') in FORMATI else 'jpeg'
            try: dpi = int(r.get('dpi') or 0)
            except (TypeError, ValueError): dpi = 0
            i = str(r.get('id') or ''); usati = [x['id'] for x in v['copie']]
            if not re.fullmatch(r'c\d{1,6}', i) or i in usati:
                v['ultima'] = max([v['ultima']] + [int(x['id'][1:]) for x in v['copie']]) + 1; i = f"c{v['ultima']}"
            v['copie'].append({'id': i, 'fmt': f, 'bit': 16 if f == 'tiff' and r.get('bit') in (16, '16') else 8, 'dpi': dpi if 50 <= dpi <= 4800 else 0,
                               'cart': str(r.get('cart') or '').strip()[:120]})
    for t in re.findall(r'\{([^{}]*)\}', v['nome'] + v['sotto'] + ''.join(r['cart'] for r in v['copie'])):
        if t not in PARTI: raise ValueError(f'unknown part in the name: {t}')
    if not re.search(r'\{(number|n|text|date|place|person|people|title|scan_date)\}', v['nome']): v['nome'] = (v['nome'] + ' {number}').strip()
    if 'titolo' in d:
        t = _pulisci(str(d['titolo']))[:80]
        if t != titolo_ora(v): v['titoli'] = (v['titoli'] + [[time.strftime('%Y-%m-%dT%H:%M:%S'), t]])[-500:]
    for k in ('dest', 'sicurezza'):
        if k in d: v[k] = _cartella_ok(d[k])
    if v['sicurezza'] and _norm(v['sicurezza']) == _norm(dest(v)): raise ValueError('The safety copy needs a folder of its own.')
    return v


def salva(d):
    with _L:
        v = controlla(d); _scrivi_json(_tec('folder.json'), v)
    if v['attivo']: ricorda(dest(v))
    return v


def _norm(p): return os.path.normcase(os.path.abspath(p))


def _cartella_ok(p):
    p = str(p or '').strip().strip('"')
    if not p: return ''
    p = os.path.expanduser(p)
    if not os.path.isabs(p): raise ValueError('Not a full folder path.')
    c = _core(); p = os.path.abspath(p); q = _norm(p) + os.sep
    for r in (c.HERE, c.DIR_PRONTE, c.DIR_GREZZE, c.DIR_ARRIVO, LY.path(c.OUT, 'documents'), os.path.join(c.OUT, '.scn')):
        if q.startswith(_norm(r) + os.sep): raise ValueError('Choose another folder: this one is used by SCN for its own files.')
    try:
        os.makedirs(p, exist_ok=True)
        t = os.path.join(p, '.scn_prova'); open(t, 'w').close(); os.remove(t)
    except OSError as e: raise ValueError(f'SCN cannot write in that folder: {e}')
    return p


def dest(c=None):
    c = c or leggi()
    return c['dest'] or _core().DIR_EXPORT


def da_aprire():
    """il tasto FOLDER: la cartella di destinazione (accesa) o quella delle foto finite, come sempre"""
    c = leggi(); d = dest(c)
    return d if c['attivo'] and os.path.isdir(d) else _core().DIR_PRONTE


def _rec(): return os.path.join(_core().BASE, 'cartelle_recenti.json')


def recenti():
    c = _core(); out = []
    for p in [da_aprire(), c.DIR_PRONTE] + [x for x in _leggi_json(_rec(), []) if isinstance(x, str)]:
        if _norm(p) not in [_norm(x) for x in out]: out.append(p)
    return out[:10]


def ricorda(p):
    v = [x for x in _leggi_json(_rec(), []) if isinstance(x, str) and _norm(x) != _norm(p)]
    try: _scrivi_json(_rec(), ([p] + v)[:12])
    except OSError: pass


def titolo_ora(c): return c['titoli'][-1][1] if c['titoli'] else ''


# ---------------------------------------------------------------- nomi
_RIS = re.compile(r'^(con|prn|aux|nul|com\d|lpt\d)(\.|$)', re.I)


def _pulisci(x, n=100):
    x = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', str(x or ''))
    x = re.sub(r'\s+', ' ', x).strip(' .')[:n].strip(' .')
    return '_' + x if _RIS.match(x) else x


def componi(modello, dati):
    """'{number} - {place}' + dati -> testo. Le parti senza dato spariscono con il separatore che le precede (o le segue)."""
    def gruppo(m):                                             # "({place})" senza luogo: via anche le parentesi
        ps = re.findall(r'\{([a-z_]+)\}', m.group(0))
        if not ps: return m.group(0)
        x = componi(m.group(0)[1:-1], dati)
        return m.group(0)[0] + x + m.group(0)[-1] if x else ''
    modello = re.sub(r'\([^()]*\)|\[[^\[\]]*\]', gruppo, modello)
    pz = re.split(r'(\{[a-z_]+\})', modello); out = ''; sep = ''; pieno = False
    for p in pz:
        if p.startswith('{') and p.endswith('}'):
            v = _pulisci(dati.get(p[1:-1]), 80)
            if v: out += sep + v; sep = ''; pieno = True
            elif not re.search(r'\w', sep): sep = sep if not out else ''
            else: out += re.sub(r'\W+$', '', sep); sep = ''
        else:
            if sep and not re.search(r'\w', sep) and re.search(r'^\W+$', p or ' '): sep = p or sep
            else: sep += p
    if re.search(r'\w', sep) or sep.strip() in (')', ']'): out += sep
    if not pieno and '{' in modello: return ''
    return _pulisci(re.sub(r'^[\s\-_·,.]+|[\s\-_·,]+$|\(\s*\)|\[\s*\]', '', out), 120)


def _taglia(x, n):
    """al massimo n caratteri e n byte: un file system conta gli uni (Windows, exFAT) o gli altri (Linux)"""
    while len(x.encode('utf-8', 'replace')) > n or len(x.encode('utf-16-le', 'replace')) // 2 > n: x = x[:-1]
    return x.rstrip(' .')


def percorso(c, d, retro=False, cart='', radice=''):
    """-> cartella relativa e nome senza estensione. cart: la sottocartella di una copia in piu', dentro quella della foto. radice: su Windows
    tutto il percorso deve stare in 259 caratteri, e il nome si accorcia"""
    segs = []
    for s in re.split(r'[\\/]+', c['sotto']) + re.split(r'[\\/]+', cart):
        if s.strip(): segs.append(componi(s, d) or _pulisci(c['vuoto']) or '_')
    nome = componi(c['nome'], d) or d['number']
    if retro:
        if c['retri'] == 'sotto': segs.append(_pulisci(c['parola_retro']) or 'back')
    segs = [_taglia(s, 200) or '_' for s in segs]
    coda = f" - {_taglia(_pulisci(c['parola_retro']) or 'back', 60)}" if retro else ''
    n = 235 - len(coda.encode('utf-8'))                        # 255 meno l'estensione e " (999)"
    if os.name == 'nt': n = max(12, min(n, 240 - len(os.path.join(os.path.abspath(radice or dest(c)), *segs)) - len(coda)))
    return segs, (_taglia(nome, n) or d['number']) + coda


def _persone():
    try:
        import volti
        ix = _leggi_json(LY.path(_core().OUT, 'people_index'), {}); out = {}
        g = ix.get('gruppi') or {}
        for f in (ix.get('facce') or {}).values():
            n = (g.get(f.get('g')) or {}).get('nome')
            q = os.path.splitext(str(f.get('foto')))[0]
            if n and n not in out.setdefault(q, []): out[q].append(n)
        return out
    except Exception: return {}


def _scn(p):
    try: mt = os.path.getmtime(p)
    except OSError: return {}
    if _MEM.get(p, (0,))[0] != mt: _MEM[p] = (mt, _core()._png_scn(p, full=True))
    return _MEM[p][1]


def _dati(c, nome, file, pers, retro='', film=False):
    k = _core(); fd = (_scn(file) or {}).get('fdeep') or {} if not film else {}
    bd = _scn(os.path.join(k.DIR_PRONTE, retro + '.png')) if retro else {}
    luogo, _h, data, come = k.where_when(fd, bd) if (fd or bd) else ('', '', '', '')
    a = k._year(data) if come.startswith('written') else None
    t = k._scan_time(nome) or time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(os.path.getmtime(file)))
    tit = next((x[1] for x in reversed(c['titoli']) if x[0] <= t), '')
    ps = pers.get(nome) or []; rl = re.match(r'R(\d{4})_', nome) if film else None
    return {'number': nome, 'n': re.sub(r'^\D+', '', nome), 'text': k.label_full(fd, bd) if (fd or bd) else '', 'date': str(data).replace('/', '-'), 'year': str(a or ''),
            'decade': f'{a // 10 * 10}' if a else '', 'place': luogo, 'person': ps[0] if ps else '', 'people': ', '.join(ps[:3]), 'title': tit, 'scan_date': t[:10],
            'scan_year': t[:4], 'scan_month': t[5:7], 'scan_day': t[8:10], 'kind': c['parole'][3 if film else 2], 'roll': 'R' + rl.group(1) if rl else ''}


def foto():
    """[(nome, file, retro, film?)] dell'archivio"""
    k = _core(); out = []; pr = set(os.listdir(k.DIR_PRONTE))
    for f in sorted(pr):
        if re.fullmatch(r'CS_\d{4,}\.png', f):
            n = f[:-4]; r = next((n + s for s in LY.back_suffixes() if n + s + '.png' in pr), '')
            out.append((n, os.path.join(k.DIR_PRONTE, f), r, False))
    if os.path.isdir(k.DIR_PELLICOLA):
        for q, _d, fs in os.walk(k.DIR_PELLICOLA):
            out += [(f[:-4], os.path.join(q, f), '', True) for f in sorted(fs) if re.fullmatch(r'R\d{4}_\d{2,3}\.jpg', f)]
    return out


def _principale():
    k = _core(); p = k.EXPORT.get('formato', 'png')
    return p if p in FORMATI and (p != 'jxl' or k.jxl_available()) else 'png'


def _regole(c, fm, film):
    """la foto stessa ('p', nel formato della finestra principale) e le copie in piu' -> [(id, formato, bit, dpi, sottocartella)]"""
    k = _core(); fm = ('tiff' if fm == 'tiff' else 'jpeg') if film else fm
    return [('p', fm, 16, 0, '')] + [(r['id'], r['fmt'], r['bit'], r['dpi'], r['cart']) for r in c['copie'] if r['fmt'] != 'jxl' or k.jxl_available()]


def piano(c, ix=None, radice=''):
    """{chiave: (sorgente, come farla, segmenti, nome, estensione)}, nell'ordine dell'archivio. Una foto gia' consegnata tiene il formato
    che aveva: cambiare quello della finestra principale vale per le prossime"""
    out = {}; pers = _persone(); k = _core(); ora = _principale()
    for n, file, retro, film in foto():
        try: d = _dati(c, n, file, pers, retro, film)
        except OSError: continue
        for nm, src, dietro in [(n, file, False)] + ([(retro, os.path.join(k.DIR_PRONTE, retro + '.png'), True)] if retro and c['retri'] != 'no' else []):
            for i, fm, bit, dpi, cart in _regole(c, ((ix or {}).get(f'{nm}|p') or {}).get('fm') or ora, film):
                segs, nome = percorso(c, d, dietro, cart, radice)
                if film and fm != 'jpeg' and not os.path.exists(src[:-4] + '.tif') and fm == 'tiff': fm = 'jpeg'
                out[f'{nm}|{i}'] = (src, (fm, bit, dpi, film), segs, nome, FORMATI[fm])
    return out


# ---------------------------------------------------------------- le copie: file toccati uno per uno, e solo se sono nostri
TMP = '.scn-tmp-'


class Staccato(RuntimeError):
    """la cartella di destinazione non e' piu' quella di prima: ci si ferma, non si tocca niente"""


def _P(radice, rel): return os.path.join(radice, *rel.split('/'))


def _k(rel):
    """lo stesso nome per tutti i dischi: 'Anna.png' e 'anna.PNG', e gli accenti scritti in due modi (Mac)"""
    return unicodedata.normalize('NFC', rel).casefold()


def _imp(p):
    h = hashlib.blake2b(digest_size=16)
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''): h.update(b)
    return h.hexdigest()


def _nostra(p, r, sicura=False):
    """il file e' ancora quello scritto da SCN? Di solito bastano misura e data; sicura (prima di sovrascrivere o cancellare): il contenuto"""
    try:
        st = os.lstat(p)
        if not os.path.isfile(p) or os.path.islink(p) or st.st_size != (r.get('st') or [None])[0]: return False
        data = int(st.st_mtime) == r['st'][1]
        if not r.get('h'): return data
        if data and not sicura: return True
        if _imp(p) != r['h']: return False
        r['st'] = [st.st_size, int(st.st_mtime)]; return True  # stesso contenuto con un'altra data (ora legale su exFAT, disco copiato): e' nostro
    except (OSError, IndexError, TypeError): return False


def _sposta(da, a):
    """da -> a, mai sopra un file che c'e' (FileExistsError)"""
    if os.name == 'nt': os.rename(da, a); return
    try: os.link(da, a, follow_symlinks=False)
    except FileExistsError: raise
    except OSError:                                            # exFAT e simili non hanno i collegamenti
        if os.path.lexists(a): raise FileExistsError(errno.EEXIST, 'exists', a) from None
        os.rename(da, a); return
    try: os.unlink(da)
    except OSError:                                            # il nome vecchio non si toglie: via quello nuovo, e' lo stesso file
        os.unlink(a); raise


def _stesso(a, b):
    try: return os.path.samefile(a, b)
    except OSError: return False


def _vuote(cart, radice):
    """toglie le sottocartelle rimaste vuote (solo quelle vuote), mai la radice"""
    while _norm(cart).startswith(_norm(radice) + os.sep):
        try: os.rmdir(cart)
        except OSError: return
        cart = os.path.dirname(cart)


class Giornale:
    """una riga per ogni mossa, scritta prima di farla: l'indice intero si salva solo alla fine del giro"""
    def __init__(self, path, radice): self.p = path; self.r = radice; self.fh = None

    def __call__(self, op, **k):
        try:
            if self.fh is None: self.fh = open(self.p, 'a', encoding='utf-8')
            self.fh.write(json.dumps(dict(k, op=op, r=self.r), ensure_ascii=False) + '\n'); self.fh.flush(); os.fsync(self.fh.fileno())
        except OSError:
            if op not in ('fatto', 'scorda'): raise            # non si riesce ad annunciare la mossa: non si fa. Fatta e non annotata: lo dice l'indice, o la riga di prima

    def chiudi(self):
        if self.fh: self.fh.close(); self.fh = None


def _togli_tmp(p):
    """un file provvisorio di SCN, e quello che chi lo scriveva gli ha lasciato accanto"""
    b = os.path.basename(p)
    if not b.startswith(TMP): return
    for x in (p, p + '.tmp', p + '.scn-tmp'):
        try: os.remove(x)
        except OSError: pass


def conserva(nomi, giro, annulla=False):
    """Dal cestino, con _GIRO preso. Prima che il numero torni libero, sgancia tutte le sue copie, anche su dischi staccati."""
    g = _tec('folder_index.log')
    f = _tec('folder_index.json')
    if not nomi or not any(os.path.exists(p) for p in (f, f + '.prima', g)): return
    if not annulla and leggi()['togli']: return
    with open(g, 'a', encoding='utf-8') as fh:
        # Anche se il giro precedente si e' interrotto a meta' riga, questa resta intera.
        m = dict(op='conserva', r='', nomi=nomi, giro=giro, annulla=annulla)
        fh.write('\n' + json.dumps(m) + '\n')
        fh.flush(); os.fsync(fh.fileno())


def riattacca(nomi, giro):
    # Se il giornale e' pieno la copia resta separata, ma l'originale deve tornare al suo posto.
    try: conserva(nomi, giro, annulla=True)
    except OSError as x: _core().log_line(f'cestino: copie non riagganciate: {x}')


def riprendi(tutto, path):
    """il giro di prima si e' interrotto: dal giornale, com'e' andata davvero ogni mossa. -> righe di dischi che adesso non ci sono (si tengono)"""
    # Una riga troncata (anche a meta' carattere UTF-8) non invalida le altre. Se il giornale non si legge, fermarsi.
    with open(path, 'rb') as fh: rr = fh.read().split(b'\n')
    resta = []; cambi = {}
    for l in rr:
        try: m = json.loads(l); rad, op = m['r'], m['op']
        except (ValueError, KeyError, TypeError): continue     # l'ultima riga puo' essere a meta'
        if op == 'conserva':
            for n in m['nomi']:
                pref = '@' + m['giro'] + ':'
                cambi.setdefault(n, []).append((pref, '') if m['annulla'] else ('', pref))
            continue
        ix = tutto.setdefault(_norm(rad), {}); q = m.get('q')
        if op == 'fatto': ix[q] = m['v']; continue
        if op == 'scorda': ix.pop(q, None); continue
        if not os.path.isdir(rad): resta.append(l.decode('utf-8')); continue
        if op == 'tmp': _togli_tmp(_P(rad, m['f']))
        elif op == 'muovi' and q in ix:
            da, a = _P(rad, m['da']), _P(rad, m['a'])
            if ix[q]['file'] != m['da'] or not _nostra(a, ix[q]): continue
            if not os.path.lexists(da): ix[q]['file'] = m['a']
            elif _stesso(da, a) and _k(m['da']) != _k(m['a']): os.unlink(da); ix[q]['file'] = m['a']       # i due nomi dello stesso file: finito a meta'
        elif op == 'posa':
            t, a = _P(rad, m['f']), _P(rad, m['v']['file'])
            if _nostra(a, m['v'], True): ix[q] = m['v']
            _togli_tmp(t)
        elif op == 'via' and q in ix and not os.path.lexists(_P(rad, m['f'])): ix.pop(q)
    if cambi:
        # Una copia conservata occupa ancora il suo nome, anche se la prossima foto e' identica.
        # Solo UNDO dello stesso giro puo' riattaccarla a quel numero.
        for ix in tutto.values():
            for q in list(ix):
                chiave = q.rsplit(':', 1)[-1]; nuova = q
                for da, a in cambi.get(chiave.split('|')[0], ()):
                    if nuova == da + chiave: nuova = a + chiave
                if nuova == q: continue
                if nuova in ix: continue
                ix[nuova] = ix.pop(q)
        resta = [l for l in resta if json.loads(l).get('q', '').split('|')[0] not in cambi]
    return resta


def _c_e(radice, ix):
    """nella cartella c'e' ancora almeno una delle copie fatte da SCN? (se no: disco staccato, o svuotata)"""
    return not ix or any(os.path.lexists(_P(radice, r['file'])) for r in ix.values())


def allinea(c, radice, ix, fermo=lambda: False, segna=lambda op, **k: None):
    """porta la cartella a corrispondere al piano. ix = indice di quella cartella {chiave: {file, key, fm, st, h}} -> nuove foto copiate"""
    k = _core(); pl = piano(c, ix, radice); nuove = []; os.makedirs(radice, exist_ok=True)
    dove = os.stat(radice)

    def qui():                                                 # il disco e' ancora quello? Staccato, al suo posto puo' restare una cartella vuota
        try: x = os.stat(radice)
        except OSError: x = None
        if x is None or (x.st_dev, x.st_ino) != (dove.st_dev, dove.st_ino): raise Staccato('folder not found (disk not connected?): ' + radice)

    def male(q, x):
        qui(); STATO['errore'] = str(x)[:200]; k.log_line(f'copie: {q}: {type(x).__name__} {x}')
        if isinstance(x, OSError) and x.errno in (errno.ENOSPC, getattr(errno, 'EDQUOT', -1), errno.EROFS, errno.EIO, errno.ENODEV): raise Staccato(str(x)[:200])     # disco pieno o guasto: inutile insistere
    # 1) il nome di ognuna: chi l'ha gia' (anche col "(2)") lo tiene, poi le altre in ordine
    base = {q: '/'.join(s + [nm]) for q, (_f, _fm, s, nm, _e) in pl.items()}
    preso = {}; meta = {}
    for q, b in base.items():
        r = ix.get(q); e = pl[q][4]
        if r and r['file'].endswith(e) and re.fullmatch(re.escape(b) + r'( \(\d+\))?', r['file'][:-len(e)]) and _k(r['file']) not in preso:
            meta[q] = r['file']; preso[_k(r['file'])] = q
    # una copia tolta e poi rimessa uguale: il file che c'e' gia' torna suo
    orfane = {_k(r['file']): q for q, r in ix.items() if q not in pl}
    for q, b in base.items():
        o = orfane.pop(_k(b + pl[q][4]), None) if q not in ix else None
        if o and o.split('|')[0] == q.split('|')[0]:
            ix[q] = ix.pop(o); segna('fatto', q=q, v=ix[q]); segna('scorda', q=o); meta[q] = ix[q]['file']; preso[_k(ix[q]['file'])] = q
    mosse = {}
    for q in [q for q in base if q not in meta and q in ix]:   # quelle che devono cambiare nome
        p = _P(radice, ix[q]['file'])
        if _nostra(p, ix[q]): mosse[q] = p
        else: ix.pop(q); segna('scorda', q=q)                  # spostata, cancellata o cambiata da te: resta tua
    suoi = {_k(ix[q]['file']) for q in mosse}                  # nomi che si stanno per liberare
    altre = {_k(r['file']) for q, r in ix.items() if q not in pl and os.path.lexists(_P(radice, r['file']))}      # copie di foto tolte dall'archivio: il loro nome, anche con altre maiuscole, e' preso

    def nome(q, i=1):
        b, e = base[q], pl[q][4]; f = f'{b} ({i}){e}' if i > 1 else b + e
        while _k(f) in preso or _k(f) in altre or os.path.lexists(_P(radice, f)) and _k(f) not in suoi: i += 1; f = f'{b} ({i}){e}'
        if q in meta and preso.get(_k(meta[q])) == q: del preso[_k(meta[q])]
        meta[q] = f; preso[_k(f)] = q; return f
    for q in base:
        if q not in meta: nome(q)
    STATO.update(fatti=0, totale=len(pl))

    # 2) le rinominate: ognuna quando il suo nome si libera; in un giro chiuso (due foto che si scambiano il nome) una aspetta su un nome provvisorio
    def muovi(q, a):
        da = ix[q]['file']; p, v = _P(radice, da), _P(radice, a); os.makedirs(os.path.dirname(v), exist_ok=True); segna('muovi', q=q, da=da, a=a)
        if _k(da) == _k(a) and (not os.path.lexists(v) or _stesso(p, v)): os.rename(p, v)      # solo maiuscole/minuscole
        else: _sposta(p, v)
        ix[q] = dict(ix[q], file=a); segna('fatto', q=q, v=ix[q]); _vuote(os.path.dirname(p), radice)
    while mosse:
        qui(); fatte = 0
        occupati = {_k(ix[q]['file']): q for q in mosse}
        for q in list(mosse):
            v = _P(radice, meta[q]); altro = occupati.get(_k(meta[q]))
            if altro not in (None, q) and altro in mosse: continue                       # si libera fra poco
            try:
                if os.path.lexists(v) and not (altro == q and _stesso(_P(radice, ix[q]['file']), v)): suoi.discard(_k(meta[q])); nome(q)      # c'e' un file che non e' nostro
                muovi(q, meta[q])
            except FileExistsError: suoi.discard(_k(meta[q])); nome(q); fatte += 1; continue
            except OSError as x:
                male(q, x)                                     # aperto in un altro programma: resta col nome che ha, si riprova al giro dopo
                if preso.get(_k(meta[q])) == q: del preso[_k(meta[q])]
                meta[q] = ix[q]['file']; preso.setdefault(_k(meta[q]), q)
            mosse.pop(q); fatte += 1
        if not fatte:
            q = next(iter(mosse)); da = ix[q]['file']; e = pl[q][4]
            a = '/'.join(da.split('/')[:-1] + [TMP + hashlib.blake2b(f'{q}|{time.time_ns()}'.encode(), digest_size=8).hexdigest() + e])
            try: muovi(q, a)
            except OSError as x:
                male(q, x); mosse.pop(q)
                if preso.get(_k(meta[q])) == q: del preso[_k(meta[q])]
                meta[q] = ix[q]['file']; preso.setdefault(_k(meta[q]), q)

    # 3) le nuove e quelle cambiate
    for q, (src, come, _s, _n, e) in pl.items():
        if fermo(): break
        STATO['fatti'] += 1
        try: mt = os.path.getmtime(src)
        except OSError: continue
        if 0 <= time.time() - mt < 2: _SV.set(); continue      # appena scritta (o ancora in scrittura): al giro dopo
        n0 = q.split('|')[0]; bk = ''
        if not come[3] and come[0] != 'png' and not LY.is_back(n0):                          # il fronte prende data e testo dal suo retro
            b = next((x for x in (os.path.join(k.DIR_PRONTE, n0 + s + '.png') for s in LY.back_suffixes()) if os.path.exists(x)), '')
            bk = f'{os.path.getmtime(b):.0f}' if b else ''
        import iptc; im = iptc.impronta(n0)                      # (5.33) i campi di INFO: cambiati quelli, la copia si rifa'
        key = f'{mt:.0f}|{bk}|{come[0]}|{come[1]}|{come[2]}' + (f'|i{im}' if im else ''); r = ix.get(q); v = _P(radice, meta[q])
        if r and r['key'] == key and r['file'] == meta[q] and os.path.lexists(v): continue
        t = ''
        try:
            qui()
            if os.path.lexists(v) and not (r and r['file'] == meta[q] and _nostra(v, r, True)): nome(q, 2); v = _P(radice, meta[q])        # l'hai modificata: la nuova accanto
            os.makedirs(os.path.dirname(v), exist_ok=True)
            tr = '/'.join(meta[q].split('/')[:-1] + [TMP + hashlib.blake2b(q.encode(), digest_size=8).hexdigest() + e]); t = _P(radice, tr)
            segna('tmp', f=tr); _togli_tmp(t)
            if come[3]: k.export_film(src, t, come[0], come[1])
            elif come[0] != 'png' or come[2]: k.export_file(src, t, *come[:3])
            else: shutil.copyfile(src, t)
            with open(t, 'r+b') as fh: os.fsync(fh.fileno())
            if os.path.getmtime(src) != mt: _togli_tmp(t); _SV.set(); continue               # la foto e' cambiata intanto: al giro dopo
            st = os.stat(t); h = _imp(t)
            if not r:                                          # c'e' gia', identica, ma l'indice non lo sapeva: si tiene quella
                g = [base[q] + e] + [f'{base[q]} ({i}){e}' for i in range(2, 30)]; mie = {_k(x['file']) for x in ix.values()}
                g = next((x for x in g[:g.index(meta[q])] if _k(x) not in mie and preso.get(_k(x)) in (None, q) and _nostra(_P(radice, x), {'st': [st.st_size, -1], 'h': h})), '') if meta[q] in g else ''
                if g:
                    _togli_tmp(t); s2 = os.stat(_P(radice, g)); del preso[_k(meta[q])]; meta[q] = g; preso[_k(g)] = q
                    ix[q] = {'file': g, 'key': key, 'fm': come[0], 'st': [s2.st_size, int(s2.st_mtime)], 'h': h}; segna('fatto', q=q, v=ix[q]); continue
            while True:
                x = {'file': meta[q], 'key': key, 'fm': come[0], 'st': [st.st_size, int(st.st_mtime)], 'h': h}; segna('posa', q=q, f=tr, v=x); qui()
                if r and r['file'] == meta[q] and _nostra(v, r, True): os.replace(t, v); break
                try: _sposta(t, v); break
                except FileExistsError: nome(q, 2); v = _P(radice, meta[q])
            ix[q] = x; segna('fatto', q=q, v=x); _FATTE.append(come[0])
            if not r and n0 not in nuove: nuove.append(n0)
        except Staccato: raise
        except Exception as x:
            if t: _togli_tmp(t)
            male(q, x)
        if STATO['fatti'] % 5 == 0: AVVISA()
    # 4) quelle che non servono piu': i retri tolti si', le foto sparite dall'archivio solo se richiesto. I file di una copia tolta
    #    dalle impostazioni restano dove sono (SCN smette solo di farne di nuovi). Archivio che non si legge o vuoto: non si toglie niente
    try: vive = {n for n, *_ in foto()}
    except OSError: vive = set()
    if not vive: return nuove
    for q in [x for x in ix if x not in pl]:
        if q.startswith('@'): continue                    # copia conservata di una foto cancellata
        n = q.split('|')[0]; retro = LY.is_back(n)
        if not (retro and LY.front_of(n) in vive and c['retri'] == 'no'):
            if not c['togli'] or n in vive: continue
            # Anche un retro puo' sparire da solo. Si cancella solo se il file manca davvero.
            try: os.lstat(os.path.join(k.DIR_PRONTE, n + '.png'))
            except FileNotFoundError:
                if not os.path.isdir(k.DIR_PRONTE): return nuove
            except OSError: continue
            else: continue
        qui(); f = ix[q]['file']; p = _P(radice, f)
        if _nostra(p, ix[q], True):
            segna('via', q=q, f=f)
            try: os.remove(p); _vuote(os.path.dirname(p), radice)
            except OSError: continue
        ix.pop(q); segna('scorda', q=q)
    return nuove


def _indice():
    """l'indice, o la copia di prima se si e' rovinato; piu' quello che il giornale sa di un giro interrotto"""
    f = _tec('folder_index.json'); g = _tec('folder_index.log'); t = _leggi_json(f, None)
    if not isinstance(t, dict): t = _leggi_json(f + '.prima', {})
    t = {r: {q: v for q, v in ix.items() if isinstance(v, dict) and isinstance(v.get('file'), str) and 'key' in v} for r, ix in (t if isinstance(t, dict) else {}).items() if isinstance(ix, dict)}
    if os.path.exists(g): _salva_indice(t, riprendi(t, g))
    return t


def _salva_indice(t, resta=()):
    f = _tec('folder_index.json'); g = _tec('folder_index.log')
    if os.path.exists(f):
        try: shutil.copyfile(f, f + '.prima')
        except OSError: pass
    _scrivi_json(f, t)
    if resta:
        with open(g + '.tmp', 'w', encoding='utf-8') as fh: fh.write('\n'.join(resta) + '\n'); fh.flush(); os.fsync(fh.fileno())
        os.replace(g + '.tmp', g)
    else:
        try: os.remove(g)
        except OSError: pass


def giro(manuale=False):
    """un allineamento completo (cartella + copia di sicurezza)"""
    c = leggi()
    if not c['attivo'] or not (manuale or c['auto']): return []
    k = _core(); tutte = []; scritte = []
    with _GIRO:
        STATO.update(fase='copio', errore=''); AVVISA()
        try:
            tutto = _indice(); g = _tec('folder_index.log')
            for r in [dest(c)] + ([c['sicurezza']] if c['sicurezza'] else []):
                if r != k.DIR_EXPORT and not os.path.isdir(r): STATO['errore'] = 'folder not found (disk not connected?): ' + r; continue
                ix = tutto.setdefault(_norm(r), {})
                if not manuale and not _c_e(r, ix):            # vuota: quasi sempre e' il disco staccato. Riempirla di nuovo lo decide chi usa SCN
                    STATO['errore'] = 'the folder is empty (disk not connected?): nothing was copied. COPY NOW fills it again: ' + r; continue
                resta = [l for l in _righe(g)]; gg = Giornale(g, os.path.abspath(r))
                _FATTE.clear()
                try: n = allinea(c, r, ix, OCCUPATO, gg)
                except Staccato as x: STATO['errore'] = str(x); n = []
                finally: gg.chiudi(); _salva_indice(tutto, resta)
                if r == dest(c): tutte = n; scritte = _FATTE[:]
            if tutte: k.log_line(f'copie: {len(tutte)} foto nuove in {dest(c)}')
        except Exception as x: STATO['errore'] = str(x)[:200]; k.log_line('copie: ' + traceback.format_exc()[-400:])
        finally: STATO.update(fase='', ultimo=time.strftime('%H:%M')); AVVISA()
    if scritte: SCRITTE({fm: scritte.count(fm) for fm in scritte}, dest(c))
    return tutte


def _righe(p):
    """le righe del giornale rimaste per un disco che adesso non c'e'"""
    try:
        with open(p, encoding='utf-8') as fh: return [l for l in fh.read().split('\n') if l]
    except (OSError, UnicodeError): return []


def sveglia(): _SV.set()


def ciclo():
    """in sottofondo: dopo una scansione (o un cambio) aspetta che sia tutto fermo e allinea"""
    while True:
        _SV.wait(); _SV.clear(); time.sleep(3)
        while OCCUPATO(): time.sleep(1)
        try:
            n = giro(); c = leggi()
            if n and c['apri']: _core().open_path(dest(c))
        except Exception: _core().log_line('copie: ' + traceback.format_exc()[-300:])


def anteprima(c, quante=2):
    """i file delle ultime foto con queste impostazioni: la foto e, sotto, le sue copie"""
    pers = _persone(); out = []; tutte = foto()[-quante:]
    dati = [(_dati(c, n, file, pers, retro, film), film) for n, file, retro, film in tutte] or [(
        {'number': 'CS_0001', 'n': '0001', 'text': '1937 · Berlin', 'date': '1937', 'year': '1937', 'decade': '1930', 'place': 'Berlin', 'person': 'Anna', 'people': 'Anna, Paul',
         'title': titolo_ora(c), 'kind': c['parole'][2], 'roll': '', 'scan_date': time.strftime('%Y-%m-%d'), 'scan_year': time.strftime('%Y'), 'scan_month': time.strftime('%m'), 'scan_day': time.strftime('%d')}, False)]
    for d, film in dati:
        for i, fm, bit, dpi, cart in _regole(c, _principale(), film):
            s, nm = percorso(c, d, False, cart); out.append(('' if i == 'p' else '+ ') + '/'.join(s + [nm]) + FORMATI[fm])
    return out


def info(c=None):
    c = c or leggi(); k = _core()
    return {'cfg': dict({x: y for x, y in c.items() if x not in ('titoli', 'parole', 'ultima')}, titolo=titolo_ora(c)), 'dest': dest(c), 'archivio': k.DIR_PRONTE, 'apre': da_aprire(),
            'recenti': [{'p': p, 'ok': os.path.isdir(p)} for p in recenti()], 'esempi': anteprima(c), 'foto': len(foto()), 'jxl': k.jxl_available(), 'principale': _principale(), 'bit16': bool(k.QUALITY.get('bit16')), 'stato': dict(STATO)}
