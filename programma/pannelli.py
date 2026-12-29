"""SCN - PANNELLI STACCATI (5.34): EDIT, il laboratorio di taglio e gli altri riquadri in una finestra loro, anche su un altro schermo.

La finestra staccata e' la stessa pagina aperta con ?pannello=<nome>: mostra solo quel pannello. Qui stanno le cose che servono sia al
motore (server.py: chi e' staccato, che cosa mostra, dove l'ultima volta) sia alla finestra (window.py: elenco fisso, misure, schermi).
Solo libreria standard: window.py lo carica in un attimo."""
import math, threading, time

# I SOLI pannelli che si possono aprire in una finestra loro: nome -> (titolo, larghezza, altezza)
ELENCO = {'cmp': ('EDIT', 1280, 860), 'labm': ('CUT LAB', 1280, 860), 'aned': ('CUT-OUT', 1280, 860),
          'logm': ('LOG', 1280, 800), 'ppl': ('PEOPLE', 1120, 840), 'devm': ('SCANNER', 800, 860), 'foldm2': ('FOLDER', 800, 860), 'setm': ('SETTINGS', 800, 860),
          'readm': ('READING', 800, 860)}
MASSIMO = 3          # finestre staccate insieme: ognuna tiene aperto un canale col motore, e un browser ne concede sei in tutto per indirizzo
MINIMO = {'labm': (1040, 660), 'aned': (900, 640)}      # sotto queste misure gli strumenti non ci stanno; gli altri 720 x 480
NASCE = 20           # secondi: oltre, una finestra che non si e' presentata non nasce piu'


def minimo(id_): return MINIMO.get(id_, (720, 480))
def titolo(id_): return 'SCN · ' + ELENCO[id_][0]


def numero(v, lo, hi):
    """un numero vero dentro i limiti -> intero, se no None (testi, vuoti, infiniti, NaN, vero/falso)"""
    if isinstance(v, bool) or not isinstance(v, (int, float)): return None
    try: return int(round(v)) if math.isfinite(v) and lo <= v <= hi else None
    except (OverflowError, ValueError): return None


def posto(d):
    """posizione e misura -> {'x','y','w','h'} con i soli valori buoni (posizione e misura vanno a coppie)"""
    d = d if isinstance(d, dict) else {}; r = {}
    for a, b, lo in (('x', 'y', -30000), ('w', 'h', 200)):          # una finestra ridotta a icona su Windows sta a -32000: non e' una posizione
        p, q = numero(d.get(a), lo, 30000), numero(d.get(b), lo, 30000)
        if p is not None and q is not None: r[a], r[b] = p, q
    return r


def ricordo(v):
    """quello che c'e' in stato.json, ripulito: {pannello: posto}. Un valore vecchio o strano non conta"""
    return {k: posto(p) for k, p in v.items() if k in ELENCO and isinstance(p, dict)} if isinstance(v, dict) else {}


def dentro(id_, p, schermi, punto=None):
    """la finestra del pannello TUTTA dentro uno schermo che c'e': -> {'x','y','w','h'}, o None se non si sa niente degli schermi.
    schermi = [(x, y, larghezza, altezza)], il primo e' il principale; punto = dove si e' lasciato il mouse (vince lui), se no lo schermo che
    la finestra copre di piu', se no il piu' vicino a dov'era"""
    S = []
    for s in schermi or []:
        try: q = [numero(float(v), -1e5, 1e5) for v in s]
        except (TypeError, ValueError): continue
        if len(q) == 4 and None not in q and q[2] >= 200 and q[3] >= 200: S.append(q)
    if not S: return None
    p = posto(p); w, h = p.get('w', ELENCO[id_][1]), p.get('h', ELENCO[id_][2]); x, y = p.get('x'), p.get('y'); scelto = None
    if punto: scelto = next((s for s in S if s[0] <= punto[0] < s[0] + s[2] and s[1] <= punto[1] < s[1] + s[3]), None)
    if scelto is None and x is not None:
        sopra = lambda s: max(0, min(x + w, s[0] + s[2]) - max(x, s[0])) * max(0, min(y + h, s[1] + s[3]) - max(y, s[1]))
        lontano = lambda s: math.hypot(x + w / 2 - s[0] - s[2] / 2, y + h / 2 - s[1] - s[3] / 2)
        scelto = max(S, key=sopra) if any(map(sopra, S)) else min(S, key=lontano)
    X, Y, W, H = scelto or S[0]; mw, mh = minimo(id_); w, h = min(max(w, mw), W), min(max(h, mh), H)
    if x is None: x, y = X + (W - w) // 2, Y + (H - h) // 2
    return {'x': max(X, min(x, X + W - w)), 'y': max(Y, min(y, Y + H - h)), 'w': w, 'h': h}


class Registro:
    """i pannelli staccati di questo motore. Ogni finestra staccata tiene un canale /events suo (e' quello che dice che c'e'), con un segno
    diverso a ogni caricamento: una chiusura arrivata tardi non spegne la finestra riaperta nel frattempo"""
    def __init__(s, spingi, stato, salva):
        s.spingi, s.stato, s.salva = spingi, stato, salva          # spingi(coda, tipo, **dati); stato() -> il dizionario di stato.json
        s.lock = threading.RLock(); s.vivi = {}; s.attesa = {}; s.presi = {}; s.n = 0

    def fuori(s): return ricordo(s.stato().get('staccati'))

    def _scrivi(s, d):
        if d == s.stato().get('staccati') or not d and 'staccati' not in s.stato(): return
        if d: s.stato()['staccati'] = d
        else: s.stato().pop('staccati', None)
        s.salva()

    def _nasce(s, id_): a = s.attesa.get(id_); return bool(a and time.time() - a[1] < NASCE)

    def json(s):
        with s.lock: return {'vivi': {k: {'nome': v['nome'], 'sporco': v['sporco']} for k, v in s.vivi.items()}, 'fuori': sorted(s.fuori())}

    def _dillo(s): s.spingi(None, 'pannelli', pan=s.json())

    def arriva(s, id_, tok, q):
        """una finestra staccata ha aperto il suo canale: da qui e' staccata, e si ricorda"""
        with s.lock:
            s.vivi[id_] = {'q': q, 'tok': tok, 'nome': '', 'sporco': False}; d = s.fuori(); d.setdefault(id_, {}); s._scrivi(d)
        s._dillo()

    def via(s, id_, q=None, tok=None, forza=False):
        with s.lock:
            v = s.vivi.get(id_)
            if v is None or not forza and v['q'] is not q and v['tok'] != tok: return False
            s.vivi.pop(id_)
        s._dillo(); return True

    def apri(s, id_, dati, attendi=2.0):
        """una foto per un pannello staccato: se la finestra c'e' la riceve lei (e risponde), se no resta in attesa della finestra che nasce"""
        if id_ not in ELENCO: return {'ok': False, 'error': 'unknown'}
        with s.lock:
            v = s.vivi.get(id_)
            if v is not None: s.n += 1; n, ev = s.n, threading.Event(); s.presi[n] = ev
        if v is not None:
            s.spingi(v['q'], 'pan_apri', id=id_, dati=dati, n=n); ok = ev.wait(attendi); s.presi.pop(n, None)
            if ok: return {'ok': True, 'vivo': True}
            s.via(id_, q=v['q'])                                   # non risponde: la finestra non c'e' piu' (chiusa di forza)
        with s.lock:
            if s._nasce(id_): s.attesa[id_] = (dati, s.attesa[id_][1]); return {'ok': True, 'nasce': True}
            if len(set(s.vivi) | {k for k in s.attesa if s._nasce(k)}) >= MASSIMO: return {'ok': False, 'error': 'many'}
            s.attesa[id_] = (dati, time.time()); return {'ok': True, 'posto': s.fuori().get(id_) or {}}

    def fai(s, d):
        """POST /api/pannelli -> la risposta (None = richiesta sbagliata)"""
        az, id_, tok = d.get('azione'), d.get('id'), d.get('tok'); dati = d.get('dati') if isinstance(d.get('dati'), dict) else {}
        if az == 'scn': return {'ok': s.principale('pan_scn', id=str(id_)[:20], dati=dati)}
        if not isinstance(id_, str) or id_ not in ELENCO: return None
        if az == 'apri': return s.apri(id_, dati)
        if az == 'pronto': a = s.attesa.pop(id_, None); return {'ok': True, 'dati': a[0] if a and time.time() - a[1] < NASCE else None}
        if az == 'preso':
            ev = s.presi.get(d.get('n')); ev and ev.set(); return {'ok': True}
        if az == 'annulla': s.attesa.pop(id_, None); return {'ok': True}
        if az == 'stato':
            with s.lock:
                v = s.vivi.get(id_)
                if v and v['tok'] == tok: v.update(nome=str(d.get('nome') or '')[:200], sporco=d.get('sporco') is True)
            s._dillo(); return {'ok': True}
        if az == 'dentro':                                         # rimesso dentro SCN: il ricordo si spegne
            if not s.principale('pan_dentro', id=id_, dati=dati): return {'ok': False}
            with s.lock: f = s.fuori(); f.pop(id_, None); s._scrivi(f)
            s.via(id_, tok=tok) or s._dillo(); return {'ok': True}
        if az == 'chiusa': s.posti({id_: d.get('posto')}); s.via(id_, tok=tok, forza=d.get('finestra') is True); return {'ok': True}
        return None

    def posti(s, d):
        """dove stavano le finestre che si chiudono: solo di quelle che si ricordano staccate"""
        with s.lock:
            f = s.fuori()
            for k, p in (d.items() if isinstance(d, dict) else ()):
                if k in f and posto(p): f[k] = posto(p)
            s._scrivi(f)

    def principale(s, tipo, **k): return bool(s.spingi('scn', tipo, **k))

    def sporchi(s):
        with s.lock: return [k for k, v in s.vivi.items() if v['sporco']]
