"""SCN - (5.33) PRESET DI RITOCCO: i valori della finestra EDIT salvati con un nome e usati su altre foto.

Un preset tiene tutto quello che nella finestra EDIT vale per qualunque foto: polvere, restauro automatico, luce, colore, livelli,
curve, rumore, nitidezza, carta. NON tiene quello che e' di una foto sola: i puntini segnati a mano, gli occhi rossi, la pulizia con
l'AI, i comandi della pellicola di quel fotogramma. Dandolo a una foto, quelle cose restano com'erano.
Si usa in due modi: acceso prima di scansionare (va su ogni foto nuova, non sui retri) o sulle foto scelte in OUTPUT. Le foto si
fanno una alla volta, dietro le quinte, mai mentre lo scanner lavora. L'originale non si tocca mai (core.rest_apply), quindi l'ultimo
giro si puo' annullare."""
import os, re, json, copy, threading, time, traceback
import layout as LY, upath

_L = threading.RLock()
LAVORO = threading.RLock()                                    # una foto alla volta: chi gira, ritaglia o ritocca a mano aspetta che finisca questa
_CHIUSO = [False]; _CODA = []; _T = [None]; _PRESA = [None]                                       # [(nome, preset o None, regolazioni da rimettere)]
STATO = {'nome': '', 'fatti': 0, 'totale': 0, 'ora': '', 'errori': 0}
ULTIMO = {'preset': '', 'prima': {}}                          # per ANNULLA: le regolazioni di prima, foto per foto
OCCUPATO = lambda: False
AVVISA = [lambda: None]; FATTA = [lambda nome, r: None]; PRIMA = [lambda nome: None]
SOLO_SUE = ('occhi', 'ai', 'film')
NOMI = re.compile(r'CS_\d{4,}|R\d{4}_\d{2,3}')


def _core():
    import core
    return core


def _file(): return LY.path(_core().OUT, 'retouch')


def _trova(ps, nome):
    """un preset salvato, oppure "lut:Kodak Portra 400": solo i colori di quel rullino, il resto della foto resta com'e'"""
    if nome in ps: return ps[nome]
    import lut
    return {'solo_lut': nome[4:]} if nome.startswith('lut:') and lut.c_e(nome[4:]) else None


def leggi(scrivo=False):
    """{'preset': {nome: regolazioni}, 'modello': {'attivo', 'nome'}}. scrivo = chi chiama poi salva (upath.leggi_dati)"""
    with _L:
        try:
            if scrivo: d = upath.leggi_dati(_file())
            else:
                with open(_file(), encoding='utf-8') as fh: d = json.load(fh)
        except (OSError, ValueError):
            if scrivo: raise
            d = {}
        if not isinstance(d, dict): d = {}
        ps = d.get('preset') if isinstance(d.get('preset'), dict) else {}; m = d.get('modello') if isinstance(d.get('modello'), dict) else {}
        ps = {str(k): v for k, v in ps.items() if isinstance(v, dict)}; n = str(m.get('nome') or ''); c = _trova(ps, n) is not None
        return {'preset': ps, 'modello': {'attivo': bool(m.get('attivo')) and c, 'nome': n if c else ''},
                'coda': [x for x in (d.get('coda') if isinstance(d.get('coda'), list) else []) if isinstance(x, list) and len(x) == 3 and isinstance(x[1], dict)]}


def _salva(d):
    p = _file(); os.makedirs(os.path.dirname(p), exist_ok=True)
    upath.scrivi_dati(p, d, sort_keys=True)


BASE = {'polvere': False, 'forza': 1.0, 'tieni': [], 'aggiungi': [], 'restauro': False, 'quanto': 1.0,
        'reg': {k: 0 for k in ('espo', 'contrasto', 'alte', 'ombre', 'bianchi', 'neri', 'temp', 'tinta', 'sat', 'vivid')}}


def pulisci(p):
    """le regolazioni di una foto -> quelle che valgono per tutte, complete e dentro i limiti"""
    import esperto
    o = _core()._rest_clean(p if isinstance(p, dict) else {}, copy.deepcopy(BASE)); o['tieni'] = []; o['aggiungi'] = []
    e = o.pop('esperto', None)
    if e:
        e.update(occhi=[], ai=0, film=None)
        if not esperto.neutro(e): o['esperto'] = e
    return {k: v for k, v in o.items() if k not in ('tieni', 'aggiungi')}


def niente(p):
    return not (p['polvere'] or p['restauro'] or any(p['reg'].values()) or p.get('esperto'))


def sopra(preset, mie):
    """il preset su una foto: le cose segnate a mano su quella foto restano sue"""
    import esperto
    if 'solo_lut' in preset:
        o = copy.deepcopy(mie); o['esperto'] = esperto.pulisci(dict(o.get('esperto') or {}, lut={'nome': preset['solo_lut'], 'quanto': 100})); return o
    o = copy.deepcopy(preset); o['tieni'] = list(mie.get('tieni') or []); o['aggiungi'] = list(mie.get('aggiungi') or [])
    em = mie.get('esperto') or {}; sue = {k: em[k] for k in SOLO_SUE if em.get(k)}
    o['esperto'] = esperto.pulisci(dict(o.get('esperto') or {}, **sue)) if sue or o.get('esperto') else None
    return o


def salva(nome, p):
    nome = re.sub(r'\s+', ' ', re.sub(r'[\x00-\x1f\x7f]', ' ', str(nome or ''))).strip()[:60]
    if not nome: raise ValueError('Write a name for the preset.')
    if nome.casefold().startswith('lut:'): nome = nome[4:].strip() or 'LUT'
    c = pulisci(p)
    with _L:
        d = leggi(True); nome = next((k for k in d['preset'] if k.casefold() == nome.casefold()), nome); d['preset'][nome] = c; _salva(d)
    return nome


def togli(nome):
    """il preset sparisce; le foto che lo hanno ricevuto restano come sono"""
    with _L:
        d = leggi(True); d['preset'].pop(nome, None)
        if d['modello']['nome'] == nome: d['modello'] = {'attivo': False, 'nome': ''}
        _salva(d)


def modello(attivo, nome=None):
    """il preset delle nuove scansioni, acceso o spento"""
    with _L:
        d = leggi(True); m = d['modello']
        if nome is not None:
            if nome and _trova(d['preset'], nome) is None: raise ValueError('This preset is no longer there.')
            m['nome'] = nome
        if attivo and not m['nome']: raise ValueError('Choose a preset first.')
        m['attivo'] = bool(attivo); _salva(d)
    return m


def spegni():
    """SCN riparte: nessun preset acceso senza che chi scansiona lo sappia. Il nome resta, basta un clic"""
    if leggi()['modello']['attivo']: modello(False)


# ---------------------------------------------------------------- il lavoro
def nuova(nome):
    """una foto appena scansionata: se c'e' un preset acceso lo riceve"""
    d = leggi(); m = d['modello']
    if not (m['attivo'] and NOMI.fullmatch(nome or '')): return False
    metti([nome], copy.deepcopy(_trova(d['preset'], m['nome'])), m['nome'], annulla=False); return True


def dai(nomi, nome):
    d = leggi()
    ps = _trova(d['preset'], nome)
    if ps is None: raise ValueError('This preset is no longer there.')
    nomi = [n for n in dict.fromkeys(nomi) if NOMI.fullmatch(n)]
    if nomi: metti(nomi, copy.deepcopy(ps), nome)
    return len(nomi)


def annulla():
    """le foto dell'ultimo giro tornano con le regolazioni che avevano"""
    with _L: p, ULTIMO['prima'], n = dict(ULTIMO['prima']), {}, ULTIMO['preset']
    if p: metti(list(p), None, n, prima=p, annulla=False)
    return len(p)


def ferma():
    with _L: n = len(_CODA); _CODA.clear(); STATO['totale'] = STATO['fatti'] + bool(STATO['ora'])
    AVVISA[0](); return n


def scarta(nomi):
    """foto cancellate: fuori dalla coda e dall'ultimo giro"""
    s = set(nomi)
    with _L:
        n = len(_CODA); _CODA[:] = [x for x in _CODA if x[0] not in s]; STATO['totale'] -= n - len(_CODA)
        for x in s: ULTIMO['prima'].pop(x, None)


def metti(nomi, preset, nome, prima=None, annulla=True):
    with _L:
        viva = _T[0] is not None and _T[0].is_alive()
        if not viva: STATO.update(fatti=0, totale=0, errori=0)
        if annulla: ULTIMO.update(preset=nome, prima={})
        STATO.update(nome=nome[4:] if nome.startswith('lut:') else nome, totale=STATO['totale'] + len(nomi))
        _CODA.extend((n, preset, (prima or {}).get(n), annulla) for n in nomi)
        if not viva: _T[0] = threading.Thread(target=_gira, daemon=True, name='ritocco'); _T[0].start()
    AVVISA[0]()


def _gira():
    while True:
        while OCCUPATO() and not _CHIUSO[0]: time.sleep(.3)   # prima lo scanner
        with _L:
            if not _CODA or _CHIUSO[0]: _T[0] = None; STATO['ora'] = ''; break
            _PRESA[0] = x = _CODA.pop(0); n, ps, rimetti, segna = x; STATO['ora'] = n
        AVVISA[0]()
        try:
            PRIMA[0](n)                                        # copie girate in coda, TIFF ancora in scrittura
            with LAVORO:
                PRIMA[0](n)                                    # di nuovo: mentre si aspettava il turno puo' averla girata chi usa SCN
                with _L:                                       # presa ma non cominciata, e SCN si chiude: l'ha gia' rimessa in coda chiudi()
                    if _CHIUSO[0]: _T[0] = None; STATO['ora'] = ''; return
                    _PRESA[0] = None                           # da qui si finisce
                r = applica(n, ps, rimetti, segna)
            FATTA[0](n, r)
        except Exception:
            STATO['errori'] += 1; _core().log_line(f'preset di ritocco su {n}: ' + traceback.format_exc()[-400:])
        with _L: STATO['fatti'] += 1; STATO['ora'] = ''; _PRESA[0] = None
    AVVISA[0]()


def chiudi(attesa=60):
    """SCN si chiude: la foto in lavorazione finisce, quelle in coda (e quella presa ma non ancora cominciata) si scrivono e riprendono al prossimo avvio"""
    with _L:
        _CHIUSO[0] = True; resto = [[n, r if ps is None else ps, 'prima' if ps is None else 'preset'] for n, ps, r, _s in ([_PRESA[0]] if _PRESA[0] else []) + _CODA if ps is not None or r]
        if resto or leggi()['coda']: d = leggi(True); d['coda'] = resto; _salva(d)
    if LAVORO.acquire(timeout=attesa): LAVORO.release()


def riprendi():
    with _L:
        d = leggi(True); c = d['coda']
        if not c: return 0
        d['coda'] = []; _salva(d)
    for n, p, che in c:
        if NOMI.fullmatch(str(n)): metti([n], p if che == 'preset' else None, '', prima={n: p}, annulla=False)
    return len(c)


def mie(nome):
    """le regolazioni che questa foto ha adesso"""
    c = _core(); jo, po = c.rest_files(nome); rj = {}
    if not os.path.exists(po): raise RuntimeError('photo not found')
    if os.path.exists(jo):
        with open(jo, encoding='utf-8') as fh: rj = json.load(fh)
    return c.rest_params(nome, rj)


def applica(nome, preset, rimetti=None, segna=False):
    p0 = mie(nome); p = dict(rimetti, esperto=rimetti.get('esperto')) if preset is None else sopra(preset, p0)
    if segna:
        with _L: ULTIMO['prima'][nome] = p0
    return _core().rest_apply(nome, p)


def stato():
    with _L: return dict(STATO, lavora=bool(_CODA or STATO['ora']), annulla=len(ULTIMO['prima']), ultimo=ULTIMO['preset'])
