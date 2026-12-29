"""SCN - (5.33) ANIMAZIONI: stop motion fatta con lo scanner. Ogni scansione del vetro e' un fotogramma.

Un'animazione e' una cartella dell'archivio:  animations/<nome>/   (archivi vecchi: animazioni/<nome>/)
  anim.json   le scelte: ordine, tenute, velocita', scontorno, sfondo, misura. Scritto accanto e poi messo al posto (upath.scrivi)
  frames/     le scansioni come sono arrivate: NON si toccano mai
  matte/      il contorno di ogni fotogramma (grigio: 0 = vuoto, 255 = oggetto), calcolato in sottofondo
  thumbs/     miniature, si rifanno da sole
  removed/    i fotogrammi tolti, per UNDO       undo.json   i passi indietro e avanti

Niente e' definitivo: scontorno, sfondo, colore, velocita' e misura si applicano quando si guarda o si esporta (componi).
Una voce della pellicola e' {'k': chiave, 'f': numero del file, 't': tenuta}: un fotogramma duplicato usa lo stesso file. In piu', se servono:
'm' = il contorno ritoccato a mano (matte/<f>_h<m>.png), 'x' 'y' 'a' = di quanto e' spostato (millimetri) e girato (gradi, in senso orario), 'w' = il contorno a mano e' arrivato da un RESCAN, da guardare, 'h' = spostato o girato a mano, non solo da ALIGN. Stanno nella voce:
cosi' UNDO li riporta com'erano, e due copie dello stesso fotogramma possono essere diverse. Fuori di qui una voce ritoccata o spostata ha
un nome suo (pezzo): e' quello che la finestra usa per chiedere l'immagine.
La misura del fotogramma e' px = [larghezza, altezza] in pixel, e campo = il rettangolo del vetro [x, y, w, h] in millimetri che lo riempie (None =
il piu' grande che ci sta). Ogni SCAN FRAME scansiona solo il campo: una scansione cosi' (segnata 'c') riempie sempre il fotogramma.
(5.34) griglia = tanti fotogrammi su un foglio (griglia.py): il campo e' il rettangolo che le tiene tutte, libero nelle proporzioni, e px e' la misura di una
cella. Una passata ne fa tanti fotogrammi quante sono le celle, segnati 'g' (la passata) e 'gi' (quale cella). glass.jpg = l'ultimo vetro visto, per la finestra.
sheets/<g>.png = la passata intera, senza perdita, finche' una sua cella e' nella pellicola (poi sta in removed/sheet_<g>.png, per UNDO); 'fogli' in anim.json dice i suoi dpi e
dov'era la griglia. Ogni cella ricorda come e' stata messa a registro ('rg', registro.py) e i suoi quattro angoli sul foglio ('q'): con questi ALIGN la ritaglia da capo.
Senza px il fotogramma e' il vetro intero, come nelle animazioni di prima: la tela e' in pollici (tw, th) e la misura la fa dpi (o lato, il lato lungo).
Tutto il resto (foto, file) sta sulla tela alla misura VERA, centrato. Un file esportato non e' mai piu' grande del fotogramma piu' piccolo: niente pixel inventati."""
import os, re, io, json, time, math, zlib, errno, shutil, struct, threading, hashlib, traceback, contextlib, unicodedata, importlib.util
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import cv2
from PIL import Image, ImageOps, ImageSequence, PngImagePlugin
import layout as LY
import upath
import griglia as GR
import registro as RG

DPI_MIN, DPI_MAX = 50, 1200                      # quanti punti per pollice puo' avere la tela
PASSI_STD = (75, 100, 150, 200, 300, 400, 600)   # i passi di uno scanner che non dichiara i suoi
LATO_AUTO = 3510                                 # la misura presa da sola dai file non supera questo lato lungo
VIDEO = ('mov', 'prores', 'mp4')                 # qui il giro non si puo' scrivere: si ripete l'animazione N volte
CICLI = ('loop', 'once', 'pingpong')
TIPI = ('oggetti', 'dritta', 'bordo', 'dentellata', 'stondata', 'ovale', 'poligono', 'forma')       # come si scontorna: la sagoma di tutto, o una ricetta delle stampe (animatte.STAMPE)
FPS_MAX = 30                                    # sopra non si vede piu' differenza
MAX_FRAMES = 2000                               # fotogrammi in un'animazione
PASSI = 60                                      # quanti passi indietro si tengono
MAX_FOTO = 150_000_000                          # pixel di un'immagine: un A4 a 1200 dpi ci sta
MAX_TUTTI = 6_000_000_000                       # pixel di tutti i fotogrammi di un file: due minuti di 4K
PX_MIN, PX_MAX = 64, 8192                       # un lato del fotogramma
CAMPO_MIN = 5.0                                 # millimetri del lato lungo: sotto, il campo non si riesce piu' a prendere in mano
MAX_PASSATA = 15_000_000                        # pixel di una passata per un fotogramma: un campo largo quanto il vetro a 600 dpi (il 4K) ci sta
MAX_FOGLIO = 40_000_000                         # (5.34) pixel di una passata con la griglia: un A4 intero a 600 dpi ci sta
MAX_TELA = 100_000_000                          # pixel di un fotogramma composto (400 MB in memoria): un A3 a 600 dpi ci sta
FORMATI_IN = ('PNG', 'JPEG', 'TIFF', 'GIF', 'WEBP', 'BMP')       # gli altri no: per certi (EPS) Pillow fa partire programmi esterni
VETRO_LUNGO = 11.7                              # pollici: un file senza dpi si considera grande al massimo quanto il vetro
_L = threading.RLock()
AVVISA = [lambda nome, nuovo=None: None]        # server.py: dice alla finestra che l'animazione e' cambiata; nuovo = il fotogramma appena scansionato, quello da guardare
OCCUPATO = [lambda: False]                      # server.py: True mentre lo scanner lavora (i contorni aspettano)
SCANNER = [lambda: None]                        # (5.34) server.py: (i passi veri, il massimo) dello scanner in uso; None = i dpi li decidono i file, o non c'e' uno scanner
DPI_FOGLIO = 600                                # (5.34) una griglia nuova si scansiona fin qui: oltre, su carta, pesa e basta


class Errore(Exception):
    """una richiesta che non si puo' fare: il messaggio e' per chi usa SCN"""


def _core():
    import core
    return core


def _log(t):
    try: _core().log_line(t)
    except Exception: pass


def radice(): return LY.path(_core().OUT, 'animations')
def tolte(): return os.path.join(LY.path(_core().OUT, 'deleted'), 'animations')


# ---------------------------------------------------------------- nomi
_RISERVATI = re.compile(r'(?i)(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[0-9¹²³])\s*(\..*)?')
_STRANI = '\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff\ud800-\udfff'       # girano il verso di lettura (un nome sembra un altro), o non sono caratteri


def nome_valido(n):
    """un nome che e' anche il nome di una cartella, su qualsiasi sistema: mai un percorso"""
    return (isinstance(n, str) and 1 <= len(n) <= 60 and n == n.strip() and not n.startswith('.') and not n.endswith('.')
            and not re.search(rf'[\x00-\x1f\x7f<>:"/\\|?*{_STRANI}]', n) and not _RISERVATI.fullmatch(n))


def _chiave(n):
    """due nomi con la stessa chiave possono essere la stessa cartella: maiuscole, e accenti scritti in un pezzo o in due"""
    return unicodedata.normalize('NFC', unicodedata.normalize('NFC', n).casefold())


def pulito(n):
    """quello che si e' scritto -> un nome valido ('' se non resta niente)"""
    n = re.sub(rf'[\x00-\x1f\x7f<>:"/\\|?*{_STRANI}]+', ' ', unicodedata.normalize('NFC', str(n or ''))); n = re.sub(r'\s+', ' ', n).strip(' .')[:60].strip(' .')
    return n if nome_valido(n) else ''


SUE = ('frames', 'matte', 'thumbs', 'removed', 'sheets')


def _link(p):
    """un collegamento (anche le giunzioni di Windows): sposterebbe e cancellerebbe file di altri"""
    return os.path.islink(p) or getattr(os.path, 'isjunction', lambda _: False)(p)


_USO = {}                                                                        # animazione -> quante scansioni o importazioni le stanno portando fotogrammi


class in_uso:
    """with in_uso(nome): finche' arrivano fotogrammi l'animazione non cambia nome e non si cancella. Vale anche piu' volte insieme"""
    def __init__(s, nome): s.k = _chiave(nome) if isinstance(nome, str) else ''
    def __enter__(s):
        with _L: _USO[s.k] = _USO.get(s.k, 0) + 1
        return s
    def __exit__(s, *_):
        with _L:
            _USO[s.k] -= 1
            if not _USO[s.k]: del _USO[s.k]


def _libera(nome):
    if ALLINEA['fase'] and _chiave(ALLINEA['nome']) == _chiave(nome): raise Errore('This animation is being aligned: wait for it, or press stop.')       # (5.34)
    if _USO.get(_chiave(nome)): raise Errore('A frame is arriving in this animation: wait for it, then try again.')


def casa(nome, dpi=150, **misura):
    """dove mettere un fotogramma appena scansionato: la sua animazione o, se intanto e' sparita o non si legge, una nuova con la stessa
    misura e lo stesso campo. Mai perso. -> (nome, e' nuova?)"""
    with _L:
        try: _leggi(nome); return nome, False
        except Errore: return nuova(nome, dpi=dpi if DPI_MIN <= dpi <= DPI_MAX else 150, **misura), True


def _dir(nome, esiste=True):
    if not nome_valido(nome): raise Errore('This name cannot be used.')
    r = os.path.abspath(radice()); d = os.path.abspath(os.path.join(r, nome))
    if os.path.dirname(d) != r: raise Errore('This name cannot be used.')
    if esiste and not os.path.isfile(os.path.join(d, 'anim.json')): raise Errore('This animation is no longer there.')
    if any(_link(x) for x in [d] + [os.path.join(d, k) for k in SUE]): raise Errore('This animation contains a link to another folder: SCN does not open it.')
    return d


def _nomi():
    try: return sorted(e.name for e in os.scandir(radice()) if e.is_dir() and nome_valido(e.name) and os.path.isfile(os.path.join(e.path, 'anim.json')))
    except OSError: return []


def _libero(base):
    """un nome che non c'e' ancora (senza badare a maiuscole e a come sono scritti gli accenti: su Windows e Mac sono lo stesso file)"""
    try: ci = {_chiave(x) for x in os.listdir(radice())}
    except OSError: ci = set()
    preso = lambda n: _chiave(n) in ci or os.path.lexists(os.path.join(radice(), n))
    if not preso(base): return base
    m = re.fullmatch(r'(.*?) (\d+)', base); b, i = (m.group(1), int(m.group(2))) if m else (base, 1)
    while True:
        i += 1; n = f'{b[:60 - len(str(i)) - 1]} {i}'
        if not preso(n): return n


def _cartella(base):
    """una cartella NUOVA per un'animazione -> (nome, percorso). os.mkdir non accetta mai una cartella che c'e' gia'"""
    os.makedirs(radice(), exist_ok=True)
    for _ in range(50):
        n = _libero(base); d = _dir(n, False)
        try: os.mkdir(d); break
        except FileExistsError: continue                    # presa in questo momento
    else: raise Errore('This name cannot be used.')
    for k in SUE: os.mkdir(os.path.join(d, k))
    return n, d


# ---------------------------------------------------------------- anim.json
BASE = {'v': 1, 'creata': '', 'dpi': 150.0, 'lato': 0, 'scelta': False, 'px': None, 'campo': None, 'griglia': None, 'griglia_no': False, 'visto': '', 'vetro': None, 'tw': 0.0, 'th': 0.0, 'lotto': '', 'fps': 12.0, 'ciclo': 'loop', 'taglio': True, 'tipo': 'oggetti', 'forza': 50,
        'sfondo': None, 'bn': False, 'preset': '', 'prossimo': 1, 'mano': 1, 'chiave': 1, 'frames': [], 'file': {}, 'fogli': {}, 'export': [],
        'esp': {'fmts': ['gif'], 'lato': 0, 'colori': 256, 'dither': True, 'ripeti': 1, 'nome': ''}}


def _vecchia(a):
    """un anim.json di prima: aveva solo 'dpi' (100, 150, 200, 300: restano quelli, scelti) e un formato solo da esportare"""
    if 'scelta' not in a and a['frames']: a['scelta'] = True
    e = a.get('esp')
    if isinstance(e, dict) and 'fmt' in e: v = e.pop('fmt'); e.setdefault('fmts', [v] if isinstance(v, str) else ['gif'])


NUMERI = {'dpi': (1, 12800), 'tw': (0, 1000), 'th': (0, 1000), 'fps': (1, FPS_MAX), 'forza': (0, 100), 'prossimo': (1, 10**9), 'mano': (1, 10**9), 'chiave': (1, 10**12), 'lato': (0, 32768), 'colori': (2, 256), 'ripeti': (1, 99)}
CHIAVE = re.compile(r'[0-9]{4,9}')                                                # il nome di un fotogramma, come lo scrive _metti


def _numero(v, a, b, serie):
    """v del tipo di 'serie', tra a e b; quello che numero non e' diventa 'serie'"""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v): return serie
    return type(serie)(max(a, min(b, v)))


def _numeri(v, n, a, b):
    """v e' una fila di n numeri veri, tra a e b? -> la fila, o None"""
    if not isinstance(v, (list, tuple)) or len(v) != n: return None
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or not a <= x <= b for x in v): return None
    return list(v)


def _px(v):
    """una misura [larghezza, altezza] scritta da qualcuno -> pari e nei limiti, o None se una misura non e'"""
    v = _numeri(v, 2, PX_MIN, PX_MAX); return v and [_pari_su(x) for x in v]


def _campo(v):
    """un campo [x, y, w, h] in millimetri -> lo stesso, o None se un campo non e'. Dentro il vetro ce lo tiene campo_su"""
    v = _numeri(v, 4, 0, 2000); return [round(float(x), 3) for x in v] if v and max(v[2:]) >= CAMPO_MIN and min(v[2:]) > 0 else None


def _griglia(g):
    """(5.34) una griglia scritta da qualcuno -> le stesse cose, del loro tipo e nei limiti, o None. Una cella sola non e' una griglia. In piu': 'd' = i punti per
    pollice delle celle (0 = la misura l'ha scelta chi usa SCN), 'rif' = dov'erano le crocette, 'carta' = dov'erano i bordi del foglio, 'prima' = le misure di quando la griglia non c'era"""
    if not isinstance(g, dict): return None
    c, r = (g.get(k) for k in 'cr'); mano = isinstance(g.get('rif'), dict) and g['rif'].get('mano') is True; q = _numeri([g.get('gx', 0), g.get('gy', 0), g.get('m', 0), g.get('d', 0)], 4, -1000 if mano else 0, 12800); a = _numeri([g.get('a', 0)], 1, -45, 45)
    if not all(type(v) is int and 1 <= v <= GR.MAX_LATO for v in (c, r)) or not 2 <= c * r <= GR.MAX_CELLE or not q or not a or max(q[:3]) > 1000 or min(q[2:]) < 0: return None         # uno spazio sotto zero: solo in un anim.json delle prime 5.34; registro.sui_segni lo toglie
    o = {'c': c, 'r': r, 'gx': round(q[0], 3), 'gy': round(q[1], 3), 'm': round(q[2], 3), 'v': 'colonne' if g.get('v') == 'colonne' else 'righe', 'a': round(a[0], 3), 'd': q[3]}
    f = g.get('rif'); f = f if isinstance(f, dict) else {}; k = _numeri(f.get('campo'), 4, -2000, 2000); z = _numeri([f.get('gx'), f.get('gy')], 2, 0, 1000); b = _numeri([f.get('a')], 1, -45, 45)
    if k and z and b and min(k[2:]) > 0: o['rif'] = {'campo': k, 'gx': z[0], 'gy': z[1], 'a': b[0], **({'mano': True} if mano else {})}
    elif mano and min(q[:2]) < 0: return None
    if g.get('stretta') is True and 'rif' in o: o['stretta'] = True                                    # le celle erano piu' larghe del passo dei segni: la vista lo dice
    f = g.get('carta'); l = f.get('lati') if isinstance(f, dict) else None; b = _numeri([f.get('a')], 1, -90, 90) if isinstance(f, dict) else None; l = {n: _numeri(l.get(n), 2, -5000, 5000) for n in ('top', 'right', 'bottom', 'left') if n in l} if isinstance(l, dict) else {}
    if b and l and all(l.values()): o['carta'] = {'a': b[0], 'lati': l}                                # dove si vedevano i bordi della carta (registro._su_carta)
    if isinstance(g.get('prima'), dict): o['prima'] = _misure(g['prima'])
    return o


def _misure(a):
    """(5.34) le scelte di misura di un'animazione, per rimetterle com'erano"""
    n = lambda k: _numero(a.get(k), *NUMERI[k], BASE[k]); return {'px': _px(a.get('px')), 'campo': _campo(a.get('campo')), 'dpi': n('dpi'), 'lato': n('lato'), 'tw': n('tw'), 'th': n('th'), 'scelta': a.get('scelta') is True, 'lotto': str(a.get('lotto') or '')[:60]}


COME = ('croci', 'righe', 'carta', 'bordi', '')      # (5.34) da che cosa si sa dove sta una cella: crocette, riquadri, bordi della carta, solo l'angolo della carta, niente (registro.posa)


def _foglio(x):
    """(5.34) la voce di una passata tenuta, scritta da qualcuno -> le stesse cose nei limiti, o None. Il nome del file non c'e': lo fa SCN dal numero della passata"""
    if not isinstance(x, dict): return None
    n = _numeri([x.get('w'), x.get('h')], 2, 1, 200000); d = _numeri([x.get('dpi')], 1, 1, 100000); c = _numeri(x.get('campo'), 4, -2000, 2000); g = _griglia(x.get('griglia'))
    if not n or not d or not c or not g or min(c[2:]) <= 0 or min(GR.passo(c, g)) <= 0 or min(GR.cella(c, g)) <= 0: return None
    v = x.get('vuote'); v = [i for i in v if type(i) is int and 0 <= i < g['c'] * g['r']][:GR.MAX_CELLE] if isinstance(v, list) else []          # i posti vuoti in fondo, che non sono diventati fotogrammi
    g.pop('prima', None); return {'w': int(n[0]), 'h': int(n[1]), 'dpi': float(d[0]), 'campo': c, 'griglia': g, **({'vuote': v} if v else {})}


SPOSTA_MAX = 2000                                # millimetri: di quanto un fotogramma si puo' spostare
_PEZZO = re.compile(r'([0-9]{4,9})(?:_([0-9]{1,9})_(-?[0-9]{1,8})_(-?[0-9]{1,8})_(-?[0-9]{1,7}))?')


def pezzo(x):
    """il nome di una voce com'e' adesso: quello del file, piu' il contorno a mano e lo spostamento se ci sono (in decimillesimi)"""
    q = [int(round(x.get(k, 0) * 1e4)) for k in 'xya']; return f"{x['f']}_{x.get('m', 0)}_{q[0]}_{q[1]}_{q[2]}" if x.get('m') or any(q) else x['f']


def _smonta(f):
    """pezzo -> (file, contorno a mano o 0, x, y, gradi)"""
    m = _PEZZO.fullmatch(f)
    if not m: raise Errore('This frame is no longer there.')
    return (m[1], int(m[2]), *(int(v) / 1e4 for v in m.groups()[2:])) if m[2] else (m[1], 0, 0., 0., 0.)


def _mano(d, f, m): return os.path.join(d, 'matte', f'{f}_h{m}.png')


def _a_mano(d, f, m):
    """il contorno a mano, se c'e' (e se il suo file c'e' davvero)"""
    return bool(m) and os.path.isfile(_mano(d, f, m))


def _voci(ff):
    """le voci di una pellicola lette dal disco; ValueError se una non e' scritta come le scrive SCN"""
    if not isinstance(ff, list) or len(ff) > MAX_FRAMES: raise ValueError('frames')
    o = []
    for x in ff:
        if not (isinstance(x, dict) and isinstance(x.get('f'), str) and CHIAVE.fullmatch(x['f']) and type(x.get('k')) is int and 0 < x['k'] < 10**12): raise ValueError('a frame')
        v = {'k': x['k'], 'f': x['f'], 't': _numero(x.get('t'), 1, 999, 1)}
        if type(x.get('m')) is int and 0 < x['m'] < 10**9: v['m'] = x['m']
        q = [_numero(x.get(k), -l, l, 0.0) for k, l in (('x', SPOSTA_MAX), ('y', SPOSTA_MAX), ('a', 180))]
        if v.get('m') and type(x.get('s')) is int and 0 <= x['s'] <= 100: v['s'] = x['s']
        if v.get('m') and x.get('w') is True: v['w'] = True
        if any(q): v.update(x=round(q[0], 4), y=round(q[1], 4), a=round(q[2], 4), **({'h': True} if x.get('h') is True else {}))
        o.append(v)
    if len({x['k'] for x in o}) != len(o): raise ValueError('two frames with the same key')
    return o


def _formati_scritti(v):
    return [x for x in dict.fromkeys(x for x in v if isinstance(x, str)) if re.fullmatch(r'[a-z0-9]{2,10}', x)][:12] if isinstance(v, list) else list(BASE['esp']['fmts'])


def _sana(a):
    """anim.json puo' arrivare da un altro computer, o da una mano che l'ha cambiato: qui ogni cosa torna del suo tipo e nei suoi limiti.
    Le chiavi dei file sono nomi di file: una che SCN non scriverebbe ferma tutto (ValueError), perche' con quella si sposterebbero file di altri"""
    def scelte(d, base):
        for k, s in base.items():
            v = d.get(k, s)
            if isinstance(s, bool): d[k] = v if isinstance(v, bool) else s
            elif isinstance(s, (int, float)): d[k] = _numero(v, *NUMERI.get(k, (0, 10**9)), s)
            elif isinstance(s, str): d[k] = v[:200] if isinstance(v, str) else s
    scelte(a, BASE); e = a.get('esp'); a['esp'] = e = dict(BASE['esp'], **(e if isinstance(e, dict) else {})); scelte(e, BASE['esp'])
    e['fmts'] = _formati_scritti(e.get('fmts')); e['nome'] = pulito(e['nome'])              # il nome diventa un file: mai un percorso
    if a['ciclo'] not in CICLI: a['ciclo'] = BASE['ciclo']
    if a['tipo'] not in TIPI: a['tipo'] = BASE['tipo']
    c = a.get('sfondo'); a['sfondo'] = [_numero(x, 0, 255, 0) for x in c] if isinstance(c, list) and len(c) == 3 else None
    a['px'], a['campo'], a['vetro'] = _px(a.get('px')), _campo(a.get('campo')), _numeri(a.get('vetro'), 2, 20, 2000)
    a['griglia'] = _griglia(a.get('griglia')) if a['px'] and a['campo'] else None
    if a['griglia'] and min(GR.cella(a['campo'], a['griglia'])) <= 0: a['griglia'] = None
    a['frames'] = _voci(a.get('frames')); file = {}
    if not isinstance(a.get('file'), dict): raise ValueError('file')
    for f, m in a['file'].items():
        if not CHIAVE.fullmatch(f) or not isinstance(m, dict): raise ValueError('a file')
        w, h, dpi = (m.get(k) for k in ('w', 'h', 'dpi'))
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 1 for v in (w, h, dpi)): raise ValueError('the size of a frame')
        v = file[f] = dict(m, w=_numero(w, 1, 200000, 1), h=_numero(h, 1, 200000, 1), dpi=_numero(dpi, 1, 100000, 1.0), da=str(m.get('da') or '')[:80], mr=_numero(m.get('mr'), 0, 10**9, 0))
        if 'mf' in v and v['mf'] != 'own': v['mf'] = _numero(v['mf'], 0, 100, -1)          # -1: da rifare
        if 'no' in v: v['no'] = _numero(v['no'], 0, 100, -1)
        if 'mt' in v and v['mt'] not in TIPI: v['mt'] = TIPI[0]
        if 'rp' in v: v['rp'] = v['rp'] is True
        if 'sicuro' in v: v['sicuro'] = v['sicuro'] is True
        if 'c' in v: v['c'] = v['c'] is True
        if 'g' in v: v.update({k: _numero(v.get(k), 0, 10**15, 0) for k in ('g', 'gi', 'gn')})
        if 'nota' in v: v['nota'] = str(v['nota'] or '')[:200]
        if 'rg' in v and v['rg'] not in COME: v['rg'] = ''
        if 'mm' in v and not _numeri(v['mm'], 2, .1, 5000): del v['mm']
        if 'fit' in v: v['fit'] = v['fit'] is True
        if 'q' in v and not _numeri(v['q'], 8, -5000, 5000): del v['q']
    a['fogli'] = {k: x for k, x in ((k, _foglio(x)) for k, x in a['fogli'].items() if re.fullmatch(r'[0-9]{1,15}', k)) if x} if isinstance(a.get('fogli'), dict) else {}
    a['file'] = file; qq = [file[x['f']] for x in a['frames'] if x['f'] in file]; ex = []
    if qq and not (a['tw'] > 0 and a['th'] > 0): a['tw'], a['th'] = max(m['w'] / m['dpi'] for m in qq), max(m['h'] / m['dpi'] for m in qq)
    for x in a['export'] if isinstance(a.get('export'), list) else []:
        n = x.get('file') if isinstance(x, dict) else None
        if not isinstance(n, str) or not 1 <= len(n) <= 200 or n.startswith('.') or re.search(r'[\x00-\x1f<>:"/\\|?*]', n): continue
        ex.append({'file': n, **{k: _numero(x.get(k), 0, 10**15, 0) for k in ('bytes', 'w', 'h', 'fotogrammi')}, 'secondi': _numero(x.get('secondi'), 0, 10**9, 0.0), **{k: str(x.get(k) or '')[:200] for k in ('fmt', 'nota', 'quando')}})
    a['export'] = ex[:50]; return a


_DETTO = set()


def _log_una(t):
    """l'elenco si rilegge a ogni comando: la stessa animazione rovinata si scrive nel registro una volta"""
    if t not in _DETTO: _DETTO.add(t); _log(t)


def _leggi(nome):
    d = _dir(nome)
    try:
        with open(os.path.join(d, 'anim.json'), encoding='utf-8') as fh: a = json.load(fh)
        if not isinstance(a, dict) or not isinstance(a.get('frames'), list) or not isinstance(a.get('file'), dict): raise ValueError('anim.json')
        _vecchia(a); a = _sana(a)
    except (OSError, ValueError, RecursionError) as e:
        _log_una(f'animazione {nome}: anim.json non si legge ({e})'); raise Errore('The file of this animation is damaged and could not be read.')
    a = dict(json.loads(json.dumps(BASE)), **a); a['esp'] = dict(BASE['esp'], **(a['esp'] if isinstance(a['esp'], dict) else {}))
    a['frames'] = [x for x in a['frames'] if isinstance(x, dict) and x.get('f') in a['file']]
    return a


def _salva(nome, a):
    upath.scrivi(os.path.join(_dir(nome), 'anim.json'), json.dumps(a, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def _passi(nome):
    try:
        with open(os.path.join(_dir(nome), 'undo.json'), encoding='utf-8') as fh: u = json.load(fh)
        return {k: [{'cosa': str(x['cosa'])[:20], 'n': _numero(x['n'], 0, MAX_FRAMES, 1), 'lotto': str(x.get('lotto') or '')[:60], 'frames': _voci(x['frames']), **({'mis': dict(_misure(x['mis']), griglia=_griglia(x['mis'].get('griglia')))} if isinstance(x.get('mis'), dict) else {})} for x in u[k][-PASSI:]] for k in ('u', 'r')}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError): return {'u': [], 'r': []}


def _segna(nome, a, cosa, n, lotto='', mis=None):
    """prima di cambiare la pellicola: com'era. I pezzi di uno stesso lotto (dieci file trascinati insieme) sono un passo solo"""
    p = _passi(nome); u = p['u']
    if lotto and u and u[-1].get('lotto') == lotto and not p['r']: u[-1]['n'] += n
    else: u.append({'cosa': cosa, 'n': n, 'lotto': lotto, 'frames': a['frames'], **({'mis': mis} if mis else {})})
    p['u'] = u[-PASSI:]; p['r'] = []
    upath.scrivi(os.path.join(_dir(nome), 'undo.json'), json.dumps(p, separators=(',', ':')).encode())


def _pota(d, a):
    """i contorni a mano che ne' la pellicola ne' i passi indietro nominano piu', e i contorni messi da parte di file che non ci sono piu'"""
    try:
        with open(os.path.join(d, 'undo.json'), encoding='utf-8') as fh: u = json.load(fh); F = [y for k in 'ur' for x in u[k] for y in x['frames']]
    except FileNotFoundError: F = []
    except (OSError, ValueError, KeyError, TypeError, RecursionError): return                       # non si sa: non si tocca niente
    vivi = {(x.get('f'), x.get('m')) for x in F + a['frames'] if isinstance(x, dict)}
    for k, e in (('matte', r'([0-9]{4,9})_h([0-9]{1,9})\.png'), ('thumbs', r'm_([0-9]{4,9})_[a-z]+_[0-9]{1,3}\.png')):
        try: ff = os.listdir(os.path.join(d, k))
        except OSError: continue
        for x in ff:
            m = re.fullmatch(e, x)
            if m and ((m[1], int(m[2])) not in vivi if k == 'matte' else m[1] not in a['file']):
                try: os.remove(os.path.join(d, k, x))
                except OSError: pass


def _fp(d, f, k='frames'):
    """il file di un fotogramma: al suo posto o, se e' stato tolto, in removed"""
    p = os.path.join(d, k, f + '.png'); q = os.path.join(d, 'removed', ('' if k == 'frames' else 'matte_') + f + '.png')
    return p if os.path.exists(p) or not os.path.exists(q) else q


def _fg(d, g):
    """(5.34) il file di una passata tenuta: al suo posto o, se le sue celle sono state tolte, in removed"""
    p = os.path.join(d, 'sheets', f'{g}.png'); q = os.path.join(d, 'removed', f'sheet_{g}.png'); return p if os.path.exists(p) or not os.path.exists(q) else q


def _foglio_bgr(d, a, g):
    """la passata tenuta di queste celle -> BGR, o None: non c'e', o non e' quella che anim.json dice"""
    m = a['fogli'].get(str(g)); p = _fg(d, g)
    if not m or _link(p) or not os.path.isfile(p): return None
    try:
        with open(p, 'rb') as fh: b = fh.read(24)
        if b[:8] != b'\x89PNG\r\n\x1a\n' or (int.from_bytes(b[16:20], 'big'), int.from_bytes(b[20:24], 'big')) != (m['w'], m['h']) or m['w'] * m['h'] > MAX_FOTO: raise OSError('not the size written in anim.json')
        return _bgr_file(p)
    except Exception as e: _log_una(f'animazione: il foglio {g} non si legge ({type(e).__name__}: {e})'); return None


def _sposta(a, b):
    import cestino
    cestino._sposta(a, b)


def _posto(d, a):
    """i file usati stanno in frames e matte, gli altri in removed. Se un file e' aperto altrove resta dov'e': _fp lo trova lo stesso"""
    usati = {x['f'] for x in a['frames']}
    for f in a['file']:
        for k, pre in (('frames', ''), ('matte', 'matte_')):
            qui, via = os.path.join(d, k, f + '.png'), os.path.join(d, 'removed', pre + f + '.png')
            try:
                if f in usati and not os.path.exists(qui) and os.path.exists(via): _sposta(via, qui)
                elif f not in usati and os.path.exists(qui): _sposta(qui, via)
            except OSError as e: _log(f'animazione: {f} non si sposta: {e}')
    vivi = {a['file'][f].get('g') for f in usati if f in a['file']}                      # (5.34) le passate intere: finche' una loro cella c'e'
    for g in a['fogli']:
        qui, via = os.path.join(d, 'sheets', g + '.png'), os.path.join(d, 'removed', f'sheet_{g}.png')
        try:
            if int(g) in vivi and not os.path.exists(qui) and os.path.exists(via): os.makedirs(os.path.dirname(qui), exist_ok=True); _sposta(via, qui)
            elif int(g) not in vivi and os.path.exists(qui): os.makedirs(os.path.dirname(via), exist_ok=True); _sposta(qui, via)
        except OSError as e: _log(f'animazione: il foglio {g} non si sposta: {e}')


def _cambia(nome, fai, cosa='', n=0, lotto='', nuovi=()):
    """legge, cambia, scrive: una richiesta alla volta"""
    with _L:
        a = _leggi(nome); prima = json.loads(json.dumps(a['frames'])); T = tela(a); mis = dict(_misure(a), griglia=a['griglia']) if cosa in ('split', 'align') else None; r = fai(a)
        if cosa == 'align' and (a['campo'], a['griglia']) == (mis['campo'], mis['griglia']): mis = None                # (5.34) ALIGN tocca la griglia solo se la mette sui segni
        if tela(a) != T and cosa not in ('scan', 'rescan'): _troppo(*tela(a))                                   # la tela non cresce oltre quello che la memoria regge
        if cosa and a['frames'] != prima: _segna(nome, dict(a, frames=prima), cosa, n, lotto, mis)
        _salva(nome, a)
        if a['frames'] != prima: _posto(_dir(nome), a)
    _TAGLIA.set(); AVVISA[0](nome, *nuovi[-1:])
    return r


# ---------------------------------------------------------------- animazioni: nuova, apri, rinomina, togli
def nuova(nome='', **kw):
    with _L:
        n, d = _cartella(pulito(nome) or 'Animation 1')
        a = json.loads(json.dumps(BASE)); a['creata'] = f'{time.strftime("%Y-%m-%dT%H:%M:%S")}.{time.time_ns() % 10**9:09d}'; a.update(kw)
        upath.scrivi(os.path.join(d, 'anim.json'), json.dumps(a, ensure_ascii=False).encode('utf-8'))
    _log(f'animazione nuova: {n}'); return n


def rinomina(nome, nuovo):
    with _L:
        d = _dir(nome); _libera(nome); n = pulito(nuovo)
        if not n: raise Errore('This name cannot be used.')
        if n == nome: return n
        if _chiave(n) != _chiave(nome): n = _libero(n)
        elif os.path.lexists(_dir(n, False)) and not os.path.samefile(d, _dir(n, False)): n = _libero(n)       # Linux: due cartelle diverse solo per le maiuscole
        if ESPORTA['nome'] == nome and ESPORTA['fase']: raise Errore('Wait for the export to finish.')
        try: os.rename(d, _dir(n, False))
        except OSError as e: _log(f'animazione {nome} -> {n}: {e}'); raise Errore('A file of this animation is open in another program: close it and try again.')
    _PEZZI.clear(); return n


def cancella(nome):
    """la cartella intera va tra le cose cancellate; rimetti() la riporta"""
    with _L:
        d = _dir(nome); _libera(nome)
        if ESPORTA['nome'] == nome and ESPORTA['fase']: raise Errore('Wait for the export to finish.')
        q = os.path.join(tolte(), time.strftime('%Y%m%d_%H%M%S')); i = 1; q0 = q
        while os.path.exists(q): i += 1; q = f'{q0}_{i:02d}'
        os.makedirs(q)
        try: os.rename(d, os.path.join(q, nome))
        except OSError as e:
            shutil.rmtree(q, ignore_errors=True); _log(f'animazione {nome} non cancellata: {e}')
            raise Errore('A file of this animation is open in another program: close it and try again.')
    _PEZZI.clear(); _log(f'animazione cancellata: {nome}, sta in {os.path.relpath(q, _core().OUT)}')


def _giri():
    try: return sorted(x for x in os.listdir(tolte()) if re.fullmatch(r'\d{8}_\d{6}(_\d\d)?', x))
    except OSError: return []


def rimetti():
    """l'ultima animazione cancellata torna; se il nome intanto e' di un'altra prende un numero"""
    with _L:
        for g in reversed(_giri()):
            q = os.path.join(tolte(), g)
            if _link(q): continue
            for n in sorted(os.listdir(q)):
                if not os.path.isfile(os.path.join(q, n, 'anim.json')): continue
                try: m = _libero(pulito(n) or 'Animation 1'); os.makedirs(radice(), exist_ok=True); os.rename(os.path.join(q, n), _dir(m, False))
                except (Errore, OSError) as e: _log(f'animazione {n!r} non rimessa: {e}'); continue                 # una che non torna non ferma le altre
                if not any(os.path.isfile(os.path.join(q, x, 'anim.json')) for x in os.listdir(q)): shutil.rmtree(q, ignore_errors=True)
                _log(f'animazione rimessa: {m}'); return m
    raise Errore('There is nothing to put back.')


def peso_tolte():
    """(animazioni cancellate, byte): le animazioni intere piu' i fotogrammi tolti da quelle che ci sono"""
    n = b = 0
    dd = [os.path.join(tolte(), g) for g in _giri()]; n = len(dd); dd += [os.path.join(radice(), x, 'removed') for x in _nomi()]
    for d in dd:
        for r, _, ff in os.walk(d):
            for f in ff:
                try: b += os.path.getsize(os.path.join(r, f))
                except OSError: pass
    return n, b


def svuota():
    """'delete for good' (finestra FOLDER): per sempre. I passi indietro che ne avevano bisogno se ne vanno con i file"""
    with _L:
        n = len(_giri())
        for g in _giri(): shutil.rmtree(os.path.join(tolte(), g), ignore_errors=True)
        for nome in _nomi():
            if ESPORTA['fase'] and ESPORTA['nome'] == nome: _log(f'animazione {nome}: si sta esportando, i fotogrammi tolti restano per ora'); continue
            try: a = _leggi(nome); d = _dir(nome)
            except Exception: continue
            _posto(d, a); usati = {x['f'] for x in a['frames']}
            try: via = os.listdir(os.path.join(d, 'removed'))
            except OSError: via = []
            if not via: continue
            try: os.remove(os.path.join(d, 'undo.json'))
            except OSError: pass
            a['file'] = {f: v for f, v in a['file'].items() if f in usati}; vivi = {str(v.get('g')) for v in a['file'].values()}; a['fogli'] = {g: v for g, v in a['fogli'].items() if g in vivi}; _salva(nome, a); _pota(d, a)
            for x in via:
                m = re.fullmatch(r'(?:matte_)?([0-9]{4,9})\.png', x)                  # solo i file che ci ha messo SCN
                k = re.fullmatch(r'sheet_([0-9]{1,15})\.png', x)                             # (5.34) le passate intere
                if m and m.group(1) not in usati or k and k.group(1) not in vivi:
                    try: os.remove(os.path.join(d, 'removed', x))
                    except OSError: pass
    return n


# ---------------------------------------------------------------- fotogrammi dentro
def _png(im, dpi):
    b = io.BytesIO(); im.save(b, 'PNG', compress_level=3, dpi=(dpi, dpi)); return b.getvalue()


def _png_scan(bgr, dpi):
    """una scansione in PNG, con i dpi. Gli stessi pixel di _png in meno tempo e in meno spazio: nella grana di uno scanner cercare ripetizioni lunghe non serve"""
    ok, b = cv2.imencode('.png', bgr, [cv2.IMWRITE_PNG_COMPRESSION, 1, cv2.IMWRITE_PNG_STRATEGY, cv2.IMWRITE_PNG_STRATEGY_RLE])
    if not ok: raise OSError('png')
    b = b.tobytes(); m = max(1, int(round(dpi / .0254))); q = b'pHYs' + struct.pack('>2IB', m, m, 1)
    return b[:33] + struct.pack('>I', 9) + q + struct.pack('>I', zlib.crc32(q)) + b[33:]                       # subito dopo IHDR


def _metti(nome, *a, **k):
    with in_uso(nome): return _metti_(nome, *a, **k)


def _metti_(nome, voci, dopo=None, al_posto=None, lotto='', cosa='add', n=None, poi=None, celle=None, misura_=None, foglio=None, mani=None):
    """voci: [{'png': byte o percorso da copiare, 'w','h','dpi','da','alfa': maschera o None, 't': tenuta}] -> chiavi nuove.
    I file si scrivono PRIMA di anim.json: se ci si ferma a meta' l'animazione e' quella di prima, e i file gia' scritti si tolgono.
    voci puo' anche produrle una alla volta (n = quante al massimo): in memoria c'e' un fotogramma solo. poi(voci) = l'ultima parola prima dell'elenco.
    (5.34) celle = la passata (file: 'g') di cui queste sono le celle nuove: ognuna va al posto della sua. misura_(a): cambia le misure insieme alla pellicola.
    foglio = la passata intera di queste celle, da tenere: {'g', 'png': byte o un file da copiare, 'w', 'h', 'dpi', 'campo', 'griglia'}. mani = i contorni a mano che RESCAN porta sulle celle nuove, {chiave: contorno} (li riempie poi)"""
    if n is None: n = len(voci)
    messe = []
    try: return _metti_file(nome, voci, dopo, al_posto, lotto, cosa, n, poi, messe, celle, misura_, foglio, mani)
    except BaseException as e:
        try: ci_sono = _leggi(nome)['file']; d = _dir(nome)
        except Errore: ci_sono = d = None
        for f in messe if d else ():
            if f in ci_sono: continue
            for k in ('frames', 'matte'):
                try: os.remove(os.path.join(d, k, f + '.png'))
                except OSError: pass
        if foglio and d and str(foglio['g']) not in _leggi(nome)['fogli']:
            try: os.remove(os.path.join(d, 'sheets', f"{foglio['g']}.png"))
            except OSError: pass
        if isinstance(e, OSError) and (e.errno in (errno.ENOSPC, getattr(errno, 'EDQUOT', -1)) or getattr(e, 'winerror', 0) == 112):
            _log(f'animazione {nome}: disco pieno'); raise Errore('The disk is full: nothing was added to the animation.') from None
        raise


def _numeri_nuovi(nome, n, in_piu=True):
    """(5.34) il primo di n numeri di file mai usati. in_piu: sono fotogrammi che si aggiungono"""
    d = _dir(nome)
    with _L:
        a = _leggi(nome)
        if in_piu and len(a['frames']) + n > MAX_FRAMES: raise Errore(f'An animation can hold {MAX_FRAMES} frames at most.')
        n0 = a['prossimo']
        try:                                             # numeri mai riusati, nemmeno se anim.json fosse tornato indietro
            n0 = max([n0] + [int(m.group(1)) + 1 for k in ('frames', 'removed') for x in os.listdir(os.path.join(d, k)) if (m := re.fullmatch(r'(\d{4,})\.png', x))])
        except OSError: pass
        a['prossimo'] = n0 + n; _salva(nome, a)
    return n0


def _file_scrivi(d, tutte, n0, messe):
    """i file delle voci, uno alla volta, numerati da n0 (messe = quelli scritti, per chi si ferma a meta') -> le voci"""
    voci = []
    for i, v in enumerate(tutte):
        v['f'] = f'{n0 + i:04d}'; messe.append(v['f']); voci.append(v)
        for k in ('frames', 'matte'): os.makedirs(os.path.join(d, k), exist_ok=True)
        if v.get('alfa') is not None:
            ok, buf = cv2.imencode('.png', v['alfa'], [cv2.IMWRITE_PNG_COMPRESSION, 3]); upath.scrivi(os.path.join(d, 'matte', v['f'] + '.png'), buf.tobytes())
        p = os.path.join(d, 'frames', v['f'] + '.png')
        upath.scrivi(p, v['png'] if isinstance(v['png'], bytes) else (lambda t, s=v['png']: shutil.copyfile(s, t)))
        v['png'] = None; v['alfa'] = None if v.get('alfa') is None else True             # scritti: in memoria non servono piu'
    return voci


def _file_voce(v):
    """quello che anim.json tiene di un file"""
    return dict({'w': int(v['w']), 'h': int(v['h']), 'dpi': round(float(v['dpi']), 3), 'da': str(v.get('da') or '')[:80], 'mr': 0},
                **({'mf': 'own'} if v.get('alfa') is not None else {}), **({'c': True} if v.get('c') else {}), **({k: int(v[k]) for k in ('g', 'gi', 'gn')} if v.get('g') else {}), **({'rg': v['rg'], 'q': v['q'], 'mm': v['mm'], 'fit': v['fit']} if v.get('q') else {}))


def _foglio_scrivi(d, x):
    """la passata intera, com'e' uscita dallo scanner. Se e' gia' un file dell'animazione (split sheet) e' lo stesso, senza occupare altro posto dove il disco lo permette"""
    p = os.path.join(d, 'sheets', f"{x['g']}.png"); os.makedirs(os.path.dirname(p), exist_ok=True)
    def copia_(t):
        try: os.link(x['png'], t)
        except (OSError, NotImplementedError): shutil.copyfile(x['png'], t)
    upath.scrivi(p, x['png'] if isinstance(x['png'], bytes) else copia_); x['png'] = None


def _metti_file(nome, voci, dopo, al_posto, lotto, cosa, n, poi, messe, celle=None, misura_=None, foglio=None, mani=None):
    d = _dir(nome); ks = []; n0 = _numeri_nuovi(nome, n)
    if foglio: _foglio_scrivi(d, foglio)
    voci = _file_scrivi(d, voci, n0, messe)
    if poi: poi(voci)

    def fai(a):
        nuovi = []
        if misura_: misura_(a)
        if foglio: a['fogli'][str(foglio['g'])] = _foglio(foglio)
        for v in voci:
            a['file'][v['f']] = _file_voce(v)
            nuovi.append({'k': a['chiave'], 'f': v['f'], 't': max(1, min(999, int(v.get('t') or 1)))}); a['chiave'] += 1
        if not a['frames']: a.update(tw=0.0, th=0.0, lotto='')                      # vuota: la tela la rifanno questi
        F = a['frames']; ks.extend(x['k'] for x in nuovi); i = next((j for j, x in enumerate(F) if x['k'] == al_posto), None) if al_posto is not None else None
        vecchie = [x for x in F if a['file'][x['f']].get('g') == celle] if celle and nuovi else []; era = a['fogli'].get(str(celle)) or {}
        if vecchie and all(a['file'][x['f']].get('gn') == len(nuovi) for x in vecchie):          # (5.34) RESCAN di un foglio: ogni cella al posto della sua, con la stessa tenuta. Quelle cancellate restano cancellate
            ks.clear(); [ks.append(x['k']) for x in vecchie]; via = {x['k']: {'k': x['k'], 'f': nuovi[a['file'][x['f']]['gi']]['f'], 't': x['t']} for x in vecchie}; F[:] = [via.get(x['k'], x) for x in F]; scritti = {}
            ci = {a['file'][x['f']]['gi'] for x in vecchie}; piu = [nuovi[i] for i in era.get('vuote', ()) if i not in ci and i not in (foglio or {}).get('vuote', ())]; j = max(F.index(via[x['k']]) for x in vecchie) + 1; F[j:j] = piu; ks.extend(x['k'] for x in piu)          # un posto che era vuoto e adesso ha un disegno: e' un fotogramma in piu'
            for x in vecchie:                                                       # il contorno dipinto a mano va col suo disegno: 'w' = e' da guardare, finche' non lo si ritocca
                if x['k'] in (mani or {}): c = x['f'], x.get('m', 0); y = via[x['k']]; scritti[c] = scritti.get(c) or _scrivi_mano(_dir(nome), a, y['f'], mani[x['k']]); y.update(m=scritti[c], w=True, **({'s': x['s']} if 's' in x else {}))
        elif vecchie: j = F.index(vecchie[0]); F[:] = [x for x in F if x not in vecchie]; F[j:j] = nuovi       # la griglia e' cambiata: le celle nuove al posto di tutte quelle vecchie
        elif i is not None and nuovi: nuovi[0]['t'] = F[i]['t']; ks[0] = nuovi[0]['k'] = F[i]['k']; F[i:i + 1] = nuovi        # RESCAN: stessa voce, stessa tenuta
        else:
            j = next((j + 1 for j, x in enumerate(F) if x['k'] == dopo), len(F) if dopo != 0 else 0); F[j:j] = nuovi
        if not a['tw'] or (not a['lotto'] or a['lotto'] == lotto) and not all(v.get('c') for v in voci):      # la tela la fanno i primi fotogrammi arrivati insieme; il campo la riempie sempre
            a['lotto'] = lotto or a['lotto'] or 'x'; di_file = all(a['file'][x['f']].get('da') != 'scan' for x in F)
            a['tw'] = max([a['tw']] + [v['w'] / v['dpi'] for v in voci]); a['th'] = max([a['th']] + [v['h'] / v['dpi'] for v in voci])
            if di_file and not a['scelta']:                                      # nessuno ha scelto la misura: ogni file tiene la sua (la piu' piccola, se sono diverse: niente si ingrandisce)
                d = min(a['file'][x['f']]['dpi'] for x in F)
                a['dpi'] = max(DPI_MIN, min(DPI_MAX, d, LATO_AUTO / max(a['tw'], a['th'])))
        for v in voci if cosa != 'scan' else (): (lambda z: _troppo(v['w'] * z, v['h'] * z))(scala(a, a['file'][v['f']]))                  # una scansione non si butta mai
    _cambia(nome, fai, cosa if cosa == 'split' else 'rescan' if al_posto is not None else cosa, len(voci), '' if lotto == 'scan' else lotto, nuovi=ks if lotto == 'scan' and al_posto is None or cosa == 'split' else ())
    return ks


def da_scansione(nome, bgr, dpi, dopo=None, al_posto=None, campo=False):
    """una passata, com'e' uscita dallo scanner: il vetro intero o (campo=True) il campo, gia' alla misura del fotogramma (ritaglia)"""
    h, w = bgr.shape[:2]; png = _png_scan(bgr, dpi)
    return _metti(nome, [{'png': png, 'w': w, 'h': h, 'dpi': dpi, 'da': 'scan', 'c': campo}], dopo, al_posto, 'scan', 'scan')


# ---------------------------------------------------------------- (5.34) la griglia: una passata, tanti fotogrammi
def campo_di(a, V):
    """il campo che vale su questo vetro: con la griglia e' libero nelle proporzioni, se no ha quelle del fotogramma"""
    return GR.dentro(a['campo'], V) if a['griglia'] else campo_su(a['campo'], a['px'], V)


def _px_celle(campo, g, px):
    """i pixel di una cella: a g['d'] punti per pollice, o (d = 0) lunga quanto il fotogramma che e' stato scelto"""
    w, h = GR.cella(campo, g); k = g['d'] / 25.4 if g['d'] else max(px) / max(w, h); k = max(k, PX_MIN / min(w, h)); k = min(k, PX_MAX / max(w, h))
    return [max(PX_MIN, min(PX_MAX, _pari_giu(v * k + .02))) for v in (w, h)]


def griglia_su(a, g, campo=None, V=None, fonte=0):
    """mette (o cambia, o con None toglie) la griglia: il campo, la misura del fotogramma. fonte = i punti per pollice veri del foglio, quando arriva da un file"""
    era, c0 = a['griglia'], a['campo']
    if g is None:
        if era: a.update(px=None, campo=None, griglia=None); a.update({k: v for k, v in (era.get('prima') or {}).items() if k in ('px', 'campo', 'dpi', 'lato', 'scelta')})
        return
    solo_scan = V is None or all(abs(p - q) < 4 for p, q in zip(V, vetro())) and all(a['file'][x['f']].get('da') == 'scan' for x in a['frames'])          # (5.34) un file diviso non si puo' scansionare meglio: resta coi suoi punti
    g = _griglia(g); V = V or [round(x, 2) for x in vetro()]
    if not g: raise ValueError
    c = [round(x, 3) for x in GR.dentro(campo or a['campo'] or [0, 0, *V], V)]
    if g.get('rif') and era and (g['c'], g['r']) != (era['c'], era['r']) and g['rif'] == era.get('rif'): g.pop('rif')             # altre celle: non sono piu' quelle delle crocette
    scritto = bool(era) and max(abs(c[2] - c0[2]), abs(c[3] - c0[3])) < .02 and max(abs(g[k] - era[k]) for k in ('m', 'gx', 'gy')) > .05          # un margine o uno spazio battuti nei loro campi: una scelta, per piccola che sia
    c, g = RG.cambiata(c, g, era, era and a['campo'])               # (5.34) cambiata a mano su un foglio coi segni: segue i segni
    if min(GR.passo(c, g)) <= 0 or min(GR.cella(c, g)) < GR.LATO_MIN: raise Errore('The frames would be too small: make the red rectangle bigger, or use fewer columns, fewer rows or a smaller gap.')
    if era: g['prima'] = era.get('prima'); g['d'] = era['d']
    else: g['prima'] = _misure(a); g['d'] = 0 if a['px'] else risoluzione(a, max(V) / 25.4)
    if not era and not a['px'] and not a['scelta']: g['d'] = (meglio_foglio() if solo_scan else None) or min(DPI_MAX, fonte) or g['d']                 # (5.34) nessuno ha scelto la misura: la migliore che questo scanner da', o quella vera del file
    if not g['prima']: g.pop('prima')
    px0 = a['px']; a.update(px=_px_celle(c, g, a['px']), campo=c, griglia=g, vetro=V, scelta=True)
    _come_le_altre(a, px0 if era and (era['c'], era['r']) == (g['c'], g['r']) else None, era, c0, scritto)


def _come_le_altre(a, px, era, c0, scritto=False):
    """la griglia di a e' appena cambiata, e nella pellicola ci sono gia' celle di fogli con le stesse colonne e righe: la misura del fotogramma e' gia' decisa (px, o quella di quelle
    celle) e non cambia. Se il rettangolo si e' mosso appena, anche le celle sono quelle di prima (registro.come_prima); se no prendono le proporzioni del fotogramma: comanda il lato che e' stato cambiato"""
    g = a['griglia']; F = a['fogli']; m = next((m for m in (a['file'][x['f']] for x in a['frames']) if (q := F.get(str(m.get('g')))) and (q['griglia']['c'], q['griglia']['r']) == (g['c'], g['r'])), None)
    if not m: return
    q = F[str(m['g'])]
    if not px: px = _px_celle(q['campo'], dict(q['griglia'], d=g['d']), a['px']) if era else [m['w'], m['h']]          # si torna da altre colonne o righe: la misura e' quella che avevano queste, agli stessi punti
    if not era or (era['c'], era['r']) != (g['c'], g['r']): era, c0 = q['griglia'], q['campo']
    r = None if scritto else RG.come_prima(a['campo'], g, c0, era)
    if r: c, n = r
    else: c, n = RG.in_proporzione(a['campo'], g, px, GR.cella(c0, era))
    if min(GR.cella(c, n)) < GR.LATO_MIN: return
    a.update(px=list(px), campo=[round(float(v), 3) for v in c], griglia=_griglia(dict(n, d=g['d'], **({'prima': g['prima']} if g.get('prima') else {}))))


def _celle(bgr, dpi, campo, g, px, alfa=None, png=None, tutte=False):
    """le celle di una passata, senza i posti vuoti in fondo al foglio (tutte: anche quelli) -> (quante, chi le produce una alla volta, campo e griglia dove sta il foglio adesso, i pixel di una cella, come lo si sa (per il registro), la passata da tenere). png = il suo file, se c'e' gia'"""
    import dritto
    era = campo, g; dove, campo, g, come = RG.posa(bgr, dpi, campo, g); px = _px_ora(era, campo, g, px); mis = GR.cella(campo, g); fondo = dritto.colore(bgr, dpi); gr = time.time_ns() // 10**6                 # il numero di questa passata
    vuote = _in_fondo(bgr, dpi, dove, mis, fondo); n = len(dove) - (0 if tutte else len(vuote))
    foglio = {'g': gr, 'png': png or _png_scan(bgr, dpi), 'w': bgr.shape[1], 'h': bgr.shape[0], 'dpi': dpi, 'campo': campo, 'griglia': g, 'vuote': vuote}
    def fila():
        for i, q in enumerate(dove[:n]): yield dict(_cella(bgr, dpi, q, mis, px, fondo, come), da='scan', g=gr, gi=i, gn=len(dove), **({} if alfa is None else {'alfa': RG.taglia(alfa, dpi, q, mis, px, 0)[0]}))
    return n, fila(), campo, g, px, _detto(come, g, dove), foglio


def _cella(bgr, dpi, q, mis, px, fondo, come):
    """una cella tagliata -> la sua voce: con i quattro angoli sul foglio, da che cosa si sa dove sta, e se e' tirata sui suoi quattro segni ('fit') o solo girata e spostata"""
    b, d = RG.taglia(bgr, dpi, q, mis, px, fondo); h, w = b.shape[:2]; return {'png': _png_scan(b, d), 'w': w, 'h': h, 'dpi': d, 'c': True, 'rg': come if come in COME else '', 'q': _angoli(q, mis), 'mm': [round(float(v), 4) for v in mis], 'fit': q[3] is not None}


_FIRME = OrderedDict(); _DIRE = {}                       # (5.34) (file, data) -> la firma di un foglio tenuto; animazione -> che cosa ha fatto da solo l'ultimo foglio


def _verso(nome, a, bgr, dpi, g, gr=None):
    """(5.34) il foglio e' appoggiato di traverso o capovolto rispetto agli altri di questa animazione? Lo dicono le stampe attorno alle celle (registro.verso) -> (quarti di giro da fargli
    fare, la voce del foglio con cui si e' confrontato); 0 = sta bene, o non e' sicuro. gr = il foglio che si rifa': chi lo rimette capovolto di proposito va ascoltato"""
    d = _dir(nome); viste = dict.fromkeys(str(a['file'][x['f']].get('g')) for x in a['frames'])
    for k in viste:
        F = a['fogli'].get(k)
        if not F or k == str(gr) or sorted((F['griglia']['c'], F['griglia']['r'])) != sorted((g['c'], g['r'])): continue
        p = _fg(d, k)
        try: c = (p, os.stat(p).st_mtime_ns)
        except OSError: continue
        if c not in _FIRME:
            P = _foglio_bgr(d, a, k); _FIRME[c] = None if P is None else RG.firma(P, F['dpi'], GR.trova(P, F['dpi']))
            while len(_FIRME) > 8: _FIRME.popitem(last=False)
        if _FIRME[c] is None: continue
        q = RG.verso(_FIRME[c], RG.firma(bgr, dpi, GR.trova(bgr, dpi))) or 0; return (0 if gr is not None and q == 2 else q), F
    return 0, None


def _in_fondo(bgr, dpi, dove, mis, fondo):
    """(5.34) i posti vuoti in fondo al foglio (gli ultimi, nell'ordine dei fotogrammi) -> i loro numeri. Un posto vuoto in mezzo puo' essere voluto; un foglio tutto vuoto resta com'e'"""
    v = []; k = 150 / 25.4 if dpi > 150 else dpi / 25.4; px = [max(2, int(m * k / 2) * 2) for m in mis]; carta = GR.carta(bgr)
    for i in reversed(range(len(dove))):
        if not GR.vuota(*RG.taglia(bgr, dpi, dove[i], mis, px, fondo), carta): break
        v.append(i)
    return v[::-1] if len(v) < len(dove) else []


def da_dire(nome, rifatti=0):
    """(5.34) una riga per chi usa SCN su che cosa e' successo da solo all'ultimo foglio, una volta sola; '' = niente. rifatti: erano i fotogrammi di un RESCAN"""
    n, vuote, girato = _DIRE.pop(nome, (0, 0, False)); t = f'Frames scanned again: {n}.' if rifatti else f'Frames added: {n}.'
    return t + (' The sheet was turned: SCN put it the right way up.' if girato else '') + (f' Empty places left out at the end of the sheet: {vuote}.' if vuote else '') if vuote or girato else ''


def _px_ora(era, campo, g, px):
    """i pixel di una cella: quelli di prima, se la cella non ha cambiato misura (si stringe quando era piu' larga del passo dei segni)"""
    return px if max(abs(p - q) for p, q in zip(GR.cella(*era), GR.cella(campo, g))) < .01 else _px_celle(campo, g, px)


def _angoli(q, mis): return [round(float(v), 4) for v in RG.angoli(q, mis).ravel()]


def _detto(come, g, dove=()):
    """per il registro: da che cosa si e' saputo dove sta il foglio, e quali celle non si sono potute tirare sui loro quattro segni"""
    a = f"girato di {g['a']:+.2f} gradi"; no = [q[4] for q in dove if q[4]]
    if no: a += f"; {len(no)} celle su {len(dove)} solo girate e spostate: " + ', '.join(f'{no.count(k)} {t}' for k, t in (('misura', f'cambierebbero misura di piu\' del {100 * RG.MISURA:g}%'), ('squadra', f'coi segni fuori squadra di piu\' di {RG.SQUADRA:g} gradi'), ('segni', 'con meno di quattro segni')) if k in no)
    return {'croci': f'foglio trovato dalle crocette, {a}', 'righe': f'foglio trovato dai riquadri, {a}', 'carta': f'foglio trovato dai bordi della carta, {a}', 'bordi': f'foglio {a} (bordi della carta, solo l\'angolo)',
            '': f"griglia dov'era ({g['a']:+.2f} gradi)" + (', i segni stampati non si vedono' if g.get('rif') else '')}.get(come, f'foglio {a}')


def _piano(m, mis):
    """dai pixel del fotogramma di una cella ai millimetri del suo foglio: la cella (mis) sta in mezzo al fotogramma, i suoi quattro angoli sono m['q']"""
    k = m['dpi'] / 25.4; q = np.float64(m['q']).reshape(4, 2); c = q.mean(0); w, h = mis[0] / 2, mis[1] / 2
    H = cv2.getPerspectiveTransform(np.float32([[-w, -h], [w, -h], [-w, h], [w, h]]), (q - c).astype(np.float32)); return np.float64([[1, 0, c[0]], [0, 1, c[1]], [0, 0, 1]]) @ H @ np.float64([[1 / k, 0, -(m['w'] - 1) / 2 / k], [0, 1 / k, -(m['h'] - 1) / 2 / k], [0, 0, 1]])


def _misura_di(m, F, altre=()):
    """i millimetri di una cella tagliata: scritti con lei o, in quelle di prima, la griglia del suo foglio o una di 'altre', quella che torna meglio coi suoi angoli"""
    if m.get('mm'): return m['mm']
    q = np.float64(m['q']).reshape(4, 2); l = np.array([np.hypot(*(q[1] - q[0])) + np.hypot(*(q[3] - q[2])), np.hypot(*(q[2] - q[0])) + np.hypot(*(q[3] - q[1]))]) / 2
    return min([GR.cella(F['campo'], F['griglia']), *altre], key=lambda z: float(np.abs(l / z - 1).sum()))


def _porta_contorno(al, M, da, a_, dpi):
    """un contorno segue il suo fotogramma: M porta i pixel del fotogramma di prima (da = larghezza, altezza) in quelli del nuovo (a_), dpi = quelli del nuovo. Un ricampionamento solo.
    Ingrandito, il bordo si liscia dei suoi gradini e torna stretto quant'era: un pixel di sfumatura resta un pixel"""
    z = min(1, 300 / dpi); w, h = max(1, round(a_[0] * z)), max(1, round(a_[1] * z)); S = lambda d, b: np.float64([[d[0] / b[0], 0, d[0] / b[0] / 2 - .5], [0, d[1] / b[1], d[1] / b[1] / 2 - .5], [0, 0, 1]])
    T = np.linalg.inv(S(a_, (w, h))) @ M @ S(da, (al.shape[1], al.shape[0])); T /= T[2, 2]; s = math.sqrt(abs(np.linalg.det(T[:2, :2])))
    if s < .8: al = cv2.GaussianBlur(al, (0, 0), .45 * math.sqrt(1 / s ** 2 - 1))
    o = cv2.warpPerspective(al, T, (w, h), flags=cv2.INTER_CUBIC if s > 1.2 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return o if s <= 1.2 else ((cv2.GaussianBlur(o.astype(np.float32), (0, 0), .4 * s) - 127.5) * s + 127.5).clip(0, 255).astype(np.uint8)


def _ritoccato(d, a, x): return _a_mano(d, x['f'], x.get('m', 0)) or a['file'][x['f']].get('mf') == 'own'


def _contorni_rifatti(d, a, gr, bgr, dpi, g, voci):
    """RESCAN di un foglio: i contorni a mano delle sue celle (gr) sul fotogramma nuovo -> {chiave: contorno}. Dal posto dei segni nella passata di prima e in questa; se non si vedono, la
    stessa parte del fotogramma. Dove adesso c'e' un altro disegno il contorno non serve piu'"""
    X = [x for x in a['frames'] if a['file'][x['f']].get('g') == gr and _ritoccato(d, a, x)]; F = a['fogli'].get(str(gr)); o = {}; fatti = {}
    if not X or any(a['file'][x['f']].get('gn') != len(voci) for x in X): return o
    P = _foglio_bgr(d, a, gr) if F else None; n0 = GR.trova(P, F['dpi']).get('nodi') or {} if P is not None else {}; n1 = GR.trova(bgr, dpi).get('nodi') or {}
    for x in X:
        c = x['f'], x.get('m', 0)
        if c in fatti:
            if fatti[c] is not None: o[x['k']] = fatti[c]
            continue
        m = a['file'][x['f']]; v = voci[m['gi']]; al = _contorno_di(d, a, pezzo(x)); fatti[c] = None
        if al is None: continue
        M = np.float64([[v['w'] / m['w'], 0, (v['w'] / m['w'] - 1) / 2], [0, v['h'] / m['h'], (v['h'] / m['h'] - 1) / 2], [0, 0, 1]])
        if F and m.get('q') and v.get('q') and (F['griglia']['c'], F['griglia']['r'], F['griglia']['v']) == (g['c'], g['r'], g['v']):
            ij = GR.ordine(g)[m['gi']]; A, B = ([n.get((*ij, t)) for t in range(4)] for n in (n0, n1)); K0, K1 = _piano(m, _misura_di(m, F)), _piano(v, v['mm'])
            if all(p is not None for p in A + B): A, B = np.float64(A), np.float64(B); p, q = A.mean(0), B.mean(0); M = np.linalg.inv(K1) @ np.float64([[1, 0, q[0]], [0, 1, q[1]], [0, 0, 1]]) @ cv2.getPerspectiveTransform((A - p).astype(np.float32), (B - q).astype(np.float32)) @ np.float64([[1, 0, -p[0]], [0, 1, -p[1]], [0, 0, 1]]) @ K0
        S = lambda w, h: np.float64([[160 / w, 0, 80 / w - .5], [0, 160 / h, 80 / h - .5], [0, 0, 1]]); G = lambda im: cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (0, 0), max(.5, .4 * im.shape[1] / 160))
        era, ora = cv2.warpPerspective(G(_bgr(_fp(d, x['f']))), S(v['w'], v['h']) @ M, (160, 160), borderMode=cv2.BORDER_REPLICATE), cv2.warpPerspective(G(_bgr(_fp(d, v['f'], 'frames'))), S(v['w'], v['h']), (160, 160), borderMode=cv2.BORDER_REPLICATE)
        if min(era.std(), ora.std()) > 2 and float(np.corrcoef(era.ravel(), ora.ravel())[0, 1]) < UGUALI: continue
        fatti[c] = o[x['k']] = _porta_contorno(al, M, (m['w'], m['h']), (v['w'], v['h']), v['dpi'])
    return o


def _griglia_sposta(nome, prima, campo, g, px=None):
    """il foglio e' appoggiato un poco diverso: il rettangolo si vede dove sono state tagliate le celle. Se intanto la griglia e' cambiata, resta quella nuova"""
    def fai(a):
        if a['griglia'] and a['griglia'] == prima[1] and a['campo'] == prima[0]: a.update(campo=[round(float(x), 3) for x in campo], griglia=_griglia(g), px=px or a['px'])
    if [campo, g] != list(prima): _cambia(nome, fai)


def da_foglio(nome, bgr, dpi, dopo=None, al_posto=None, da='scan'):
    """una passata con la griglia: tutte le celle diventano fotogrammi, nell'ordine, in un passo solo -> chiavi. RESCAN di una cella (o di tutte) rifa' le stesse"""
    a = _leggi(nome); prima = (a['campo'], a['griglia']); x = next((x for x in a['frames'] if x['k'] == al_posto), None); gr = x and a['file'][x['f']].get('g'); giro = _verso(nome, a, bgr, dpi, a['griglia'], gr)[0]
    if giro: bgr = np.ascontiguousarray(np.rot90(bgr, giro))                                                              # un quarto di giro non tocca nessun pixel
    n, voci, campo, g, px, detto, foglio = _celle(bgr, dpi, a['campo'], a['griglia'], a['px'], tutte=bool(gr) and a['file'][x['f']].get('gn') == a['griglia']['c'] * a['griglia']['r'])
    if da != 'scan': voci = (dict(v, da=f'{da} {i + 1}') for i, v in enumerate(voci))
    mani = {}; poi = lambda nuove: mani.update(_contorni_rifatti(_dir(nome), a, gr, bgr, dpi, g, nuove))
    ks = _metti(nome, voci, dopo, al_posto if x else None, 'scan', 'scan', n=n, celle=gr, foglio=foglio, poi=poi if gr else None, mani=mani); _DIRE[nome] = len(ks), max(0, len(foglio['vuote']) if n < g['c'] * g['r'] else 0), bool(giro)
    if not giro: _griglia_sposta(nome, prima, campo, g, px)                                                               # di un foglio girato il rettangolo non sta li': resta dov'era
    _log(f"animazione {nome}: griglia {g['c']} x {g['r']}, {n} celle di {px[0]} x {px[1]} px, {detto}" + (f', foglio girato di {90 * giro} gradi' if giro else '') + (f', {len(foglio["vuote"])} posti vuoti in fondo' if foglio['vuote'] else '') + (f', {len(mani)} contorni a mano portati sul foglio nuovo' if mani else ''))
    return ks


def dividi(nome, k, g, campo, tieni=False):
    """un fotogramma che tiene un foglio intero diventa le sue celle, al suo posto. Si parte dalla scansione tenuta in frames/, che resta (UNDO la rimette, con la
    misura di prima). campo: millimetri dentro quell'immagine. tieni: il file di inbox vale come una passata, la griglia resta per il prossimo -> chiavi"""
    a = _leggi(nome); d = _dir(nome); x = next((x for x in a['frames'] if x['k'] == k), None)
    if not x: raise Errore('This frame is no longer there.')
    f = x['f']; m = a['file'][f]; bgr = _bgr(_fp(d, f)); dpi = m['dpi']; V = [m['w'] / dpi * 25.4, m['h'] / dpi * 25.4]; b = json.loads(json.dumps(a)); campo = _numeri(campo, 4, -2000, 2000); g = _griglia(g)
    if not g or not campo or min(campo[2:]) <= 0: raise Errore('This value cannot be used.')
    vista, Vv = bgr, V; giro, F = _verso(nome, dict(a, frames=[y for y in a['frames'] if y['k'] != k]), bgr, dpi, g)
    if giro:                                                                    # messo di traverso: si gira, e la griglia e' quella degli altri fogli
        bgr = np.ascontiguousarray(np.rot90(bgr, giro)); campo, g = list(F['campo']), dict(F['griglia']); V = V[::-1] if giro % 2 else V
    griglia_su(b, g, campo, V, dpi); intero = not m.get('c') and (m.get('da') == 'scan' and all(abs(p - q) < 4 for p, q in zip(V, vetro())) or tieni and all(p - q < 4 for p, q in zip(V, vetro())))
    alfa = cv2.imdecode(np.fromfile(_fp(d, f, 'matte'), np.uint8), cv2.IMREAD_GRAYSCALE) if m.get('mf') == 'own' else None
    if alfa is not None: alfa = alfa if alfa.shape == vista.shape[:2] else None
    if alfa is not None and giro: alfa = np.ascontiguousarray(np.rot90(alfa, giro))
    sul_vetro = b['campo'], b['griglia']
    n, voci, campo, g, b['px'], detto, foglio = _celle(bgr, dpi, b['campo'], b['griglia'], b['px'], alfa, None if giro else _fp(d, f)); nome_ = m.get('da') or ''
    voci = (dict(v, t=x['t'], da='scan' if nome_ == 'scan' else f'{nome_} {i + 1}'[:80]) for i, v in enumerate(voci))
    def misura_(a):
        if not any(y['k'] == k and y['f'] == f for y in a['frames']): raise Errore('The frames have changed in the meantime: try again.')
        if all(a['file'][y['f']].get('c') for y in a['frames'] if y['k'] != k): a.update(tw=0.0, th=0.0)                      # restano solo celle: la tela e' la loro
        a.update(px=b['px'], scelta=True)
        if intero: c, w = sul_vetro if giro else (campo, g); a.update(campo=[round(float(v), 3) for v in c], griglia=_griglia(w), vetro=b['vetro'], griglia_no=False)           # il prossimo foglio si scansiona con la stessa griglia
        else: a.update(griglia=None, campo=a['campo'] and campo_su(a['campo'], b['px'], vetro()))
    ks = _metti(nome, voci, None, k, 'scan', 'split', n=n, misura_=misura_, foglio=foglio)
    _DIRE[nome] = len(ks), len(foglio['vuote']), bool(giro)
    if intero: vetro_salva(nome, vista, Vv)
    _log(f"animazione {nome}: il fotogramma {f} diviso in {n} ({g['c']} x {g['r']}, {detto}" + (f', foglio girato di {90 * giro} gradi' if giro else '') + (f', {len(foglio["vuote"])} posti vuoti in fondo' if foglio['vuote'] else '') + ')'); return ks


# ---------------------------------------------------------------- (5.34) l'ultimo vetro visto: glass.jpg, o la scansione intera di un fotogramma
_VETRI = {}


def _fonte(nome):
    """(5.34) i punti per pollice veri del file di inbox che la vista del vetro mostra (piu' piccolo); 0 = viene dallo scanner, o non si sa"""
    try:
        with Image.open(os.path.join(_dir(nome), 'glass.jpg')) as im: return _numero(json.loads(im.info['comment']).get('dpi'), 0, 12800, 0.0)
    except Exception: return 0


def vetro_salva(nome, bgr, V, zona=None, fonte=0):
    """tiene l'immagine del vetro (V: millimetri). zona = x, y, w, h in millimetri, se la passata ne ha visto solo un pezzo: il resto e' quello
    che si vedeva gia' (l'ultima PREVIEW), o vuoto se un vetro grande uguale non c'era"""
    k = min(1, 150 * max(V) / 25.4 / max(bgr.shape[:2])) if not zona else 1; zona_ = False
    im = cv2.resize(bgr, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < .99 else bgr
    if zona:
        z = 150 / 25.4; era, zona_ = _vetro_prima(nome, V); im = era if era is not None else np.full((round(V[1] * z), round(V[0] * z), 3), (26, 27, 27), np.uint8); z = im.shape[1] / V[0]; x, y = max(0, round(zona[0] * z)), max(0, round(zona[1] * z)); w, h = min(im.shape[1] - x, round(zona[2] * z)), min(im.shape[0] - y, round(zona[3] * z))
        if w > 0 and h > 0: im[y:y + h, x:x + w] = cv2.resize(bgr, (w, h), interpolation=cv2.INTER_AREA)
    b = io.BytesIO(); Image.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB)).save(b, 'JPEG', quality=88, comment=json.dumps({'mm': [round(float(v), 2) for v in V], 'pezzo': zona_, **({'dpi': round(float(fonte), 3)} if fonte else {})}).encode())
    with _L: upath.scrivi(os.path.join(_dir(nome), 'glass.jpg'), b.getvalue())


def _vetro_prima(nome, V):
    """il vetro tenuto, se e' grande quanto V, per metterci sopra il pezzo appena visto -> (immagine o None, che cosa sara' adesso: True = solo dei pezzi, 'misto' = intero, ma di due momenti)"""
    p = os.path.join(_dir(nome), 'glass.jpg')
    try:
        with Image.open(p) as im: c = json.loads(im.info['comment']); mm = _numeri(c['mm'], 2, 10, 2000); im = cv2.cvtColor(np.asarray(im.convert('RGB')), cv2.COLOR_RGB2BGR)
        if mm and all(abs(a - b) < 1 for a, b in zip(mm, V)): return im, True if c.get('pezzo') is True else 'misto'
    except FileNotFoundError: pass
    except Exception as e: _log_una(f'animazione {nome}: glass.jpg non si legge ({type(e).__name__})')
    return None, True


def _vetro_info(nome, a):
    """che cosa mostra la vista del vetro -> (percorso, impronta, [larghezza, altezza] in millimetri, solo un pezzo? 'misto' = tutto, con un pezzo piu' nuovo) o None"""
    d = _dir(nome); p = os.path.join(d, 'glass.jpg')
    try:
        t = os.stat(p); k = (t.st_mtime_ns, t.st_size)
        if _VETRI.get(p, (0,))[0] != k:
            with Image.open(p) as im: c = json.loads(im.info['comment']); _VETRI[p] = (k, _numeri(c['mm'], 2, 10, 2000), c.get('pezzo') if c.get('pezzo') in (True, 'misto') else False)
        if _VETRI[p][1]: return p, f'g{t.st_mtime_ns // 1000}', *_VETRI[p][1:]
    except FileNotFoundError: pass
    except Exception as e: _log_una(f'animazione {nome}: glass.jpg non si legge ({type(e).__name__})')
    for f in sorted({x['f'] for x in a['frames']}, key=int, reverse=True):                 # le animazioni di prima: l'ultima scansione intera
        m = a['file'][f]
        if m.get('da') == 'scan' and not m.get('c'): return _fp(d, f), 'f' + f, [m['w'] / m['dpi'] * 25.4, m['h'] / m['dpi'] * 25.4], False
    return None


def vetro_foto(nome, k=None):
    """il JPEG della vista del vetro; k = la scansione di quel fotogramma, per dividerlo"""
    a = _leggi(nome)
    if k is None:
        q = _vetro_info(nome, a)
        if q and q[0].endswith('glass.jpg'):
            with open(q[0], 'rb') as fh: return fh.read()
        p = q and q[0]
    else: x = next((x for x in a['frames'] if x['k'] == k), None); p = x and _fp(_dir(nome), x['f'])
    if not p: raise Errore('This frame is no longer there.')
    im = _bgr(p); z = min(1, 2000 / max(im.shape[:2])); im = cv2.resize(im, None, fx=z, fy=z, interpolation=cv2.INTER_AREA) if z < 1 else im
    return cv2.imencode('.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def _cerca(bgr, dpi, zona=None):
    """griglia.trova su tutta l'immagine o solo dentro un rettangolo (millimetri): campo e crocette tornano in millimetri dell'immagine. Si guarda dentro e anche 3 mm
    piu' in la', e vale la griglia con piu' celle: chi disegna a mano taglia facilmente a meta' le crocette del bordo, e senza di loro resterebbe solo il mezzo"""
    if not zona: return GR.trova(bgr, dpi)
    z = dpi / 25.4; H, W = bgr.shape[:2]; o = []; no = {'perche': 'il rettangolo e\' troppo piccolo'}
    for largo in (0, 3):
        x0, y0 = (max(0, int((v - largo) * z)) for v in zona[:2]); x1, y1 = min(W, math.ceil((zona[0] + zona[2] + largo) * z)), min(H, math.ceil((zona[1] + zona[3] + largo) * z))
        if min(x1 - x0, y1 - y0) < 2 * GR.LATO_MIN * z: continue
        t = GR.trova(bgr[y0:y1, x0:x1], dpi)
        if t['perche']: no = t; continue
        qui = lambda c: [round(float(c[0]) + x0 / z, 3), round(float(c[1]) + y0 / z, 3), *c[2:]]; g = dict(t['g'])
        if g.get('rif'): g['rif'] = dict(g['rif'], campo=qui(g['rif']['campo']))
        o.append(dict(t, g=g, campo=qui(t['campo'])))
    return max(o, key=lambda t: t['g']['c'] * t['g']['r']) if o else no


def proponi(nome, k=None, bgr=None, dpi=0, zona=None):
    """la griglia dell'ultimo vetro (o di un fotogramma, k, o di questa immagine) -> {'campo', 'g', 'mm': la misura dell'immagine, 'da': k}; g None = niente di chiaro.
    zona: solo dentro questo rettangolo, quello appena disegnato; li' un vetro che manca non e' un errore"""
    a = _leggi(nome); mm = None
    if zona is not None:
        zona = _campo(zona)
        if not zona: raise Errore('This value cannot be used.')
    if bgr is None and k is not None:
        x = next((x for x in a['frames'] if x['k'] == k), None)
        if not x: raise Errore('This frame is no longer there.')
        m = a['file'][x['f']]; bgr, dpi = _bgr(_fp(_dir(nome), x['f'])), m['dpi']
    elif bgr is None:
        q = _vetro_info(nome, a)
        if not q or q[3] is True:
            if zona: return {'campo': None, 'g': None, 'mm': vetro(), 'da': k}
            raise Errore('Press PREVIEW first: SCN looks for the frames on the whole glass.')
        bgr = _bgr_file(q[0]); dpi = bgr.shape[1] / q[2][0] * 25.4
    mm = [bgr.shape[1] / dpi * 25.4, bgr.shape[0] / dpi * 25.4]; t = _cerca(bgr, dpi, zona); dove = ' dentro il rettangolo disegnato' if zona else ''
    if t['perche']: _log(f"animazione {nome}: nessuna griglia proposta{dove} ({t['perche']})"); return {'campo': None, 'g': None, 'mm': mm, 'da': k}
    come = {'croci': 'dalle crocette', 'righe': 'dai riquadri', 'disegni': 'dai disegni'}.get(t.get('come', 'croci'), '')
    _log(f"animazione {nome}: griglia {t['g']['c']} x {t['g']['r']} {come}{dove}, foglio girato di {t['g']['a']:+.2f} gradi")
    return {'campo': [round(x, 3) for x in t['campo']], 'g': dict(t['g'], d=0), 'mm': mm, 'da': k, 'come': t.get('come', 'croci')}


# ---------------------------------------------------------------- (5.34) il riconoscimento da solo: ogni immagine del vetro si guarda una volta
_AUTO = threading.Lock(); _ATTESE = {}                      # cartella -> (impronta del vetro, la proposta che aspetta un si', o None: guardato, niente)


def _impronta_vetro(nome, a): v = _vetro_info(nome, a); return v[1] if v else ''


def _da_guardare(a, vv):
    """c'e' un vetro intero, nessuna griglia, nessuno ha detto di no (per l'animazione: 'griglia_no'; per questa immagine: 'visto')"""
    return bool(vv and not vv[3] and not a['griglia'] and not a['griglia_no'] and a['visto'] != vv[1])


def _solo_celle(a, tranne=None): return all(a['file'][x['f']].get('g') for x in a['frames'] if x['k'] != tranne)


def _di_chi(nome, a, vv):
    """il fotogramma che e' proprio questa immagine del vetro (l'ultima passata intera), o None"""
    v = max((x for x in a['frames'] if not a['file'][x['f']].get('c')), key=lambda x: int(x['f']), default=None)
    if not v: return None
    if vv[1] == 'f' + v['f']: return v['k']
    m = a['file'][v['f']]
    if any(abs(p - q) > 4 for p, q in zip((m['w'] / m['dpi'] * 25.4, m['h'] / m['dpi'] * 25.4), vv[2])): return None
    p, q = (cv2.resize(im, (160, 220), interpolation=cv2.INTER_AREA).astype(np.float32) for im in (_bgr_file(vv[0]), _bgr(_fp(_dir(nome), v['f']))))
    return v['k'] if float(np.abs(p - q).mean()) < 3 else None


def sul_vetro(nome, k):
    """(5.34) questo fotogramma e' proprio l'ultima passata del vetro intero? Allora il suo foglio, di regola, e' ancora li'"""
    a = _leggi(nome); vv = _vetro_info(nome, a); return bool(vv and not vv[3] and any(x['k'] == k and a['file'][x['f']].get('da') == 'scan' for x in a['frames']) and _di_chi(nome, a, vv) == k)


def automatica(nome, k=None, bgr=None, dpi=0, rifatta=False, file_=False, aperta=False):
    """nessuno ha premuto niente: si guarda l'immagine nuova del vetro e, se c'e' una griglia chiara,
      animazione vuota o fatta solo di celle: la griglia si mette ({'fatto': 'messa'}), e una passata intera (k) diventa le sue celle ({'fatto': 'divisa'});
      altri fotogrammi, un campo messo a mano, un RESCAN: solo la proposta, che aspetta un si'.
    file_: k arriva da inbox. aperta: si guarda il vetro tenuto con l'animazione, aprendola -> come sopra, o None"""
    with _AUTO:
        a = _leggi(nome); vv = _vetro_info(nome, a); d = _dir(nome)
        if not _da_guardare(a, vv): return None
        era = _ATTESE.get(d)
        if era and era[0] == vv[1] and (not era[1] or era[1]['da'] is None or any(x['k'] == era[1]['da'] for x in a['frames'])): return era[1]
        if aperta: k = _di_chi(nome, a, vv)
        q = proponi(nome, k)                                  # senza k si guarda il vetro tenuto (glass.jpg), lo stesso di 'find the grid': le stesse celle, la stessa misura
        if not q['g']: _ATTESE[d] = (vv[1], None); return None
        g, n = q['g'], q['g']['c'] * q['g']['r']; fatto = {'n': n, 'c': g['c'], 'r': g['r']}
        try:
            if k is not None and not aperta and not rifatta and _solo_celle(a, k) and q.get('come') != 'disegni': ks = dividi(nome, k, g, q['campo'], file_); return dict(fatto, fatto='divisa', nuovi=ks, n=len(ks))          # (5.34) dai soli disegni (niente crocette ne' riquadri) una passata non si divide da sola: potrebbero essere oggetti messi in fila. Resta la proposta
            if k is None and _solo_celle(a) and not a['campo']:
                def fai(a):
                    if a['griglia'] or a['griglia_no'] or a['campo'] or not _solo_celle(a): return False               # intanto qualcuno ha scelto
                    griglia_su(a, g, q['campo'], fonte=_fonte(nome)); return True
                return dict(fatto, fatto='messa') if _cambia(nome, fai) else None
        except Errore as e: _log(f'animazione {nome}: la griglia trovata non si mette ({e})'); _ATTESE[d] = (vv[1], None); return None
        _ATTESE[d] = (vv[1], q); return q


def celle_ora(nome):
    """quante celle ha la griglia messa adesso (0 = nessuna)"""
    g = _leggi(nome)['griglia']; return g['c'] * g['r'] if g else 0


def segui(nome, bgr, dpi):
    """PREVIEW con la griglia gia' messa: il rettangolo va dov'e' il foglio adesso"""
    a = _leggi(nome); era = a['campo'], a['griglia']; _, campo, g, _ = RG.posa(bgr, dpi, *era); _griglia_sposta(nome, era, campo, g, _px_ora(era, campo, g, a['px']))


# ---------------------------------------------------------------- il campo: il rettangolo del vetro che diventa il fotogramma
def vetro():
    """il vetro dello scanner in uso, in millimetri"""
    e = _core().engine; return [e.BED_W_IN * 25.4, e.BED_H_IN * 25.4]


def solo_file(a):
    """solo foto e file, e nessuno ha scelto la misura: quando arriva la prima scansione il fotogramma resta il loro, e il campo ne prende le proporzioni"""
    return bool(not a['px'] and a['frames'] and all(a['file'][x['f']].get('da') != 'scan' for x in a['frames']))


def campo_su(c, px, V):
    """il campo che vale su questo vetro: le proporzioni di px, lo stesso centro, lungo quanto era, mai fuori. c None = il piu' grande che ci sta"""
    x, y, w, h = c or [0, 0, *V]; cx, cy = x + w / 2, y + h / 2; L = max(w, h); r = px[0] / px[1]
    w, h = (L, L / r) if r >= 1 else (L * r, L)
    z = min(1, V[0] / w, V[1] / h); w, h = w * z, h * z
    return [max(0., min(V[0] - w, cx - w / 2)), max(0., min(V[1] - h, cy - h / 2)), w, h]


def passata(px, campo, passi=None, massimo=0, g=None):
    """come si scansiona il campo (millimetri) per averne px pixel: il primo passo VERO dello scanner che basta, mai oltre la sua ottica, mai oltre
    MAX_PASSATA. -> {'dpi', 'w', 'h': i pixel che il fotogramma avra' davvero, 'perche': '' = quelli chiesti, 'scanner' o 'grande' = di meno, e chi lo impedisce}"""
    W, H = px; w, h = campo[2] / 25.4, campo[3] / 25.4; P = passi_scanner(passi, massimo); Q = [p for p in P if p * p * w * h <= MAX_PASSATA] or P[:1]
    if g: V = vetro(); w, h = (v / 25.4 for v in GR.cella(campo, g)); Q = [p for p in P if p * p * V[0] * V[1] / 645.16 <= MAX_FOGLIO] or P[:1]          # (5.34) la griglia vuole il vetro intero, e i pixel li conta la cella
    serve = max(W / w, H / h); dpi = next((p for p in Q if p >= serve * .9999), Q[-1]); z = dpi / serve
    if z >= .9999: return {'dpi': int(dpi), 'w': W, 'h': H, 'perche': ''}
    return {'dpi': int(dpi), 'w': _pari_giu(W * z), 'h': _pari_giu(H * z), 'perche': 'grande' if Q[-1] < P[-1] else 'scanner'}


def passi_foglio(passi=None, massimo=0):
    """(5.34) i passi veri con cui tutto il vetro sta in MAX_FOGLIO, dal piu' piccolo: le scelte di Resolution con la griglia (gli stessi di passata)"""
    P = passi_scanner(passi, massimo); V = vetro(); return [p for p in P if p * p * V[0] * V[1] / 645.16 <= MAX_FOGLIO] or P[:1]


def meglio_foglio():
    """(5.34) i dpi di una griglia nuova: il passo piu' alto fino a DPI_FOGLIO. None = non lo decide lo scanner"""
    s = SCANNER[0]()
    if not s: return None
    P = passi_foglio(*s); return max([p for p in P if p <= DPI_FOGLIO] or P[:1])


def da_rifare(nome, ks):
    """(5.34) queste celle, appena tagliate da una passata, verrebbero piu' grandi scansionando di nuovo il foglio che e' ancora sul vetro? -> {'dpi', 'w', 'h'} o None"""
    a = _leggi(nome); s = SCANNER[0](); x = next((x for x in a['frames'] if x['k'] in ks), None)
    if not s or not x or not a['griglia'] or not a['px']: return None
    m = a['file'][x['f']]; p = passata(a['px'], a['campo'], *s, a['griglia'])
    return {k: p[k] for k in ('dpi', 'w', 'h')} if p['w'] > m['w'] * 1.005 and p['dpi'] > m['dpi'] * 1.005 else None


def zona(campo, V):
    """i pollici da chiedere allo scanner -> (x, y, w, h). Un millimetro in piu' per lato: certi driver arrotondano la zona. Quasi tutto il vetro = il vetro intero, zeri"""
    x, y, w, h = campo
    if w >= V[0] - 3 and h >= V[1] - 3: return 0.0, 0.0, 0.0, 0.0
    x0, y0, x1, y1 = max(0, x - 1), max(0, y - 1), min(V[0], x + w + 1), min(V[1], y + h + 1)
    return tuple(v / 25.4 for v in (x0, y0, x1 - x0, y1 - y0))


def ritaglia(bgr, dpi, x, y, w, h, px):
    """il pezzo x, y, w, h (pollici, dentro l'immagine) di un'immagine a dpi veri, ridotto a px pixel. Se di pixel ne ha meno resta coi suoi, nelle stesse
    proporzioni: niente si ingrandisce. -> (immagine, i suoi dpi)"""
    ih, iw = bgr.shape[:2]; W, H = px; r = W / H; cw, ch = min(iw, w * dpi), min(ih, h * dpi)
    if abs(cw - W) < 3 and iw >= W and abs(ch - H) < 3 and ih >= H: cw, ch = W, H                       # un pixel in meno per un arrotondamento: si prende quello accanto
    cw, ch = (ch * r, ch) if cw / ch > r else (cw, cw / r)
    nw, nh = max(1, min(iw, int(cw + 1e-3))), max(1, min(ih, int(ch + 1e-3))); x0 = max(0, min(iw - nw, round(x * dpi + (w * dpi - cw) / 2))); y0 = max(0, min(ih - nh, round(y * dpi + (h * dpi - ch) / 2)))
    q = bgr[y0:y0 + nh, x0:x0 + nw]
    if (nw, nh) != (W, H) and nw >= W and nh >= H: q = cv2.resize(q, (W, H), interpolation=cv2.INTER_AREA)
    elif (nw, nh) != (W, H): q = q[:max(1, nh // 2 * 2), :max(1, nw // 2 * 2)]                                                         # pari: i video lo vogliono
    return np.ascontiguousarray(q), dpi * q.shape[1] / nw if q.shape[1] == W else float(dpi)


def ritaglia_file(a, bgr, dpi):
    """un file della cartella inbox, scansionato fuori da SCN: lo stesso campo per tutti. Coi suoi dpi si misura in millimetri; senza, nelle stesse
    parti dell'immagine (il file e' il vetro) -> (immagine, dpi)"""
    h, w = bgr.shape[:2]
    if dpi: V = [w / dpi * 25.4, h / dpi * 25.4]; c = campo_su(a['campo'], a['px'], V)
    else:
        G = a['vetro'] or vetro(); dpi = max(w, h) / (max(G) / 25.4); V = [w / dpi * 25.4, h / dpi * 25.4]; c = a['campo'] and [a['campo'][i] * V[i % 2] / G[i % 2] for i in range(4)]; c = campo_su(c, a['px'], V)
    return ritaglia(bgr, dpi, *(v / 25.4 for v in c), a['px'])


def _alfa_vera(im):
    """la trasparenza di un'immagine Pillow, se dice qualcosa -> uint8 o None"""
    if im.mode in ('RGBA', 'LA', 'PA') or 'transparency' in im.info:
        a = np.asarray(im.convert('RGBA').getchannel('A'))
        if a.min() < 250: return a.copy()
    return None


def _misura_foto(titolo, w, h, n=1):
    """prima di decodificare: un file piccolo puo' dichiarare un'immagine che riempie la memoria"""
    if w * h > MAX_FOTO: raise Errore(f'{titolo}: {w} × {h} pixels is too big for an animation. Make it smaller first.')
    if w * h * n > MAX_TUTTI: raise Errore(f'{titolo}: too many frames of {w} × {h} pixels. Make it smaller or shorter first.')


def _dpi_senza(w, h, dpi):
    """un file che non dice i dpi: uno a uno nella misura dell'animazione, ma mai piu' grande del vetro"""
    return max(float(dpi), max(w, h) / VETRO_LUNGO)


def da_file(nome, *a, **k):
    with in_uso(nome): return _da_file(nome, *a, **k)


def _dpi_file(im):
    """i dpi scritti in un file, se dicono qualcosa; 0 = non si sa. 72 e 96 sono i valori di serie di chi non lo sa"""
    try: d = float(im.info.get('dpi', (0, 0))[0] or 0)
    except (TypeError, ValueError, IndexError): return 0
    return d if 90 <= d <= 12800 and not 95 < d < 97 else 0


def _srgb(im):
    """RGB a 8 bit in sRGB: il ritaglio non si porta dietro il profilo di colore del file"""
    icc = im.info.get('icc_profile'); im = _otto(im)
    if icc and im.mode in ('RGB', 'RGBA'):
        try:
            from PIL import ImageCms
            return ImageCms.profileToProfile(im.convert('RGB'), ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile('sRGB'), renderingIntent=1)
        except Exception as e: _log(f'animazione, profilo di colore: {e}')
    return im.convert('RGB')


def guarda_file(p):
    """un file della cartella inbox come anteprima del vetro -> (BGR piccolo, [larghezza, altezza] del vetro in millimetri, i suoi punti per pollice veri)"""
    titolo = os.path.basename(p)[:80]
    try:
        if os.path.splitext(p)[1].lower() in _core().RAW_EXT: im = Image.fromarray(cv2.cvtColor(_core().load_any(p)[0], cv2.COLOR_BGR2RGB)); d = 0
        else:
            im = Image.open(p, formats=FORMATI_IN); _misura_foto(titolo, *im.size); d = _dpi_file(im); im = _srgb(ImageOps.exif_transpose(im))
    except Errore: raise
    except Exception as e: _log(f'animazione, {titolo}: {e}'); raise Errore(f'{titolo}: this picture could not be read.') from None
    w, h = im.size; V = [w / d * 25.4, h / d * 25.4] if d else [w * VETRO_LUNGO * 25.4 / max(w, h), h * VETRO_LUNGO * 25.4 / max(w, h)]
    z = min(1, 1600 / max(w, h)); im = im.resize((max(1, round(w * z)), max(1, round(h * z))), Image.LANCZOS) if z < 1 else im
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR), V, w / V[0] * 25.4


def _da_file(nome, dati, chiamato='file', dopo=None, al_posto=None, lotto='', campo=False):
    """un file trascinato (byte): un'immagine, o tutti i fotogrammi di GIF, APNG, WebP e TIFF a piu' pagine -> chiavi.
    campo: arriva dalla cartella inbox al posto dello scanner, e se l'animazione ha la sua misura se ne prende il campo"""
    a = _leggi(nome); ext = os.path.splitext(chiamato)[1].lower(); titolo = os.path.basename(chiamato)[:80]
    raw = ext in _core().RAW_EXT; campo = campo and a['px'] is not None
    def foglio(ii, dpi):                                                      # (5.34) con la griglia ogni immagine e' un foglio di celle
        ks = []; ap = al_posto; dp = dopo
        for i, q in enumerate(ii):
            q = cv2.cvtColor(np.asarray(q.convert('RGB')), cv2.COLOR_RGB2BGR); V = vetro(); d = dpi or max(q.shape[:2]) / (max(V) / 25.4); vetro_salva(nome, q, [q.shape[1] / d * 25.4, q.shape[0] / d * 25.4])
            ks += da_foglio(nome, q, d, dp, ap, titolo); ap = None; dp = ks[-1]
        return ks
    def pezzo(q, dpi):                                                        # q in RGB -> la voce col solo campo
        b, d = ritaglia_file(a, cv2.cvtColor(np.asarray(q.convert('RGB')), cv2.COLOR_RGB2BGR), dpi)
        return {'png': _png_scan(b, d), 'w': b.shape[1], 'h': b.shape[0], 'dpi': d, 'da': titolo, 'c': True}
    if raw:
        t = os.path.join(LY.path(_core().OUT, 'tmp') or radice(), f'anim_{os.getpid()}_{time.time_ns()}{ext}'); os.makedirs(os.path.dirname(t), exist_ok=True)
        try:
            with open(t, 'xb') as fh: fh.write(dati)
            img, _ = _core().load_any(t)
        except Exception as e: _log(f'animazione, {titolo}: {e}'); raise Errore(f'{titolo}: this picture could not be read.')
        finally:
            try: os.remove(t)
            except OSError: pass
        h, w = img.shape[:2]; d = _dpi_senza(w, h, risoluzione(a)); _misura_foto(titolo, w, h)
        if campo and a['griglia']: return foglio([Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))], 0)
        if campo: return _metti(nome, [pezzo(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), 0)], dopo, al_posto, lotto)
        return _metti(nome, [{'png': _png(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), d), 'w': w, 'h': h, 'dpi': d, 'da': titolo}], dopo, al_posto, lotto)
    try:
        im = Image.open(io.BytesIO(dati), formats=FORMATI_IN); fmt = im.format; _misura_foto(titolo, *im.size)
        n = 1 if fmt == 'MPO' else getattr(im, 'n_frames', 1); _misura_foto(titolo, *im.size, 1 if fmt == 'TIFF' else n)      # MPO: la foto di un telefono con la sua mappa di luce; TIFF: ogni pagina ha la sua misura
    except Errore: raise
    except Exception as e: _log(f'animazione, {titolo}: {e}'); raise Errore(f'{titolo}: not a picture SCN can read.')
    if len(a['frames']) + n > MAX_FRAMES: raise Errore(f'An animation can hold {MAX_FRAMES} frames at most.')
    dd = _dpi_file(im)
    try:
        if campo and a['griglia']: return foglio((_srgb(ImageOps.exif_transpose(q)) for q in ([im] if n == 1 else ImageSequence.Iterator(im))), dd)
        if n == 1:
            if campo: return _metti(nome, [pezzo(_srgb(ImageOps.exif_transpose(im)), dd)], dopo, al_posto, lotto)
            if fmt == 'PNG' and im.mode in ('RGB', 'RGBA', 'L', 'LA', 'P') and not im.getexif().get(274): im.load(); png = dati      # il file com'e'
            else: im = ImageOps.exif_transpose(im); png = None
            w, h = im.size; d = dd or _dpi_senza(w, h, risoluzione(a)); al = _alfa_vera(im)
            if png is None: png = _png(_otto(im), d)
            return _metti(nome, [{'png': png, 'w': w, 'h': h, 'dpi': d, 'da': titolo, 'alfa': al}], dopo, al_posto, lotto)
        durate = []; anim = fmt in ('GIF', 'PNG', 'WEBP'); c = {'prima': 0, 'px': 0}
        def una(i, fr):                                                       # un fotogramma alla volta: si scrive e si dimentica
            w, h = fr.size; c['px'] += w * h; _misura_foto(titolo, w, h)
            if c['px'] > MAX_TUTTI: _misura_foto(titolo, w, h, MAX_TUTTI)
            if not anim and c['prima'] and w * h < .25 * c['prima']: return None              # TIFF: le anteprime piccole
            c['prima'] = c['prima'] or w * h
            if campo: durate.append(0.); return dict(pezzo(_srgb(fr), dd), da=f'{titolo} {i + 1}')
            d = dd or _dpi_senza(w, h, risoluzione(a)); q = fr.convert('RGBA') if anim else _otto(fr); durate.append(float(fr.info.get('duration') or 0))
            al = np.asarray(q.getchannel('A')).copy() if anim else _alfa_vera(q)                    # gia' un'animazione: il suo contorno e' quello che ha
            return {'png': _png(q.convert('RGB') if anim else q, d), 'w': w, 'h': h, 'dpi': d, 'da': f'{titolo} {i + 1}', 'alfa': al}
        def poi(voci):
            buone = [x for x in durate if x > 0]
            if not (anim and buone): return                                   # le durate diventano tenute; la velocita' solo se l'animazione e' vuota
            passo = max(min(buone), 1000 / 60)
            for v, x in zip(voci, durate): v['t'] = max(1, round((x or passo) / passo))
            if not a['frames']: imposta(nome, fps=round(min(FPS_MAX, 1000 / passo), 2))
        return _metti(nome, (v for v in (una(i, fr) for i, fr in enumerate(ImageSequence.Iterator(im))) if v), dopo, al_posto, lotto, n=n, poi=poi)
    except Errore: raise
    except Exception as e: _log(f'animazione, {titolo}: ' + traceback.format_exc()[-300:]); raise Errore(f'{titolo}: this picture could not be read.')


def _otto(im):
    """8 bit, RGB o RGBA o grigio"""
    if im.mode.startswith('I') or im.mode == 'F':
        a = np.asarray(im).astype(np.float32); a = a / 257 if a.max() > 255 else a
        return Image.fromarray(a.clip(0, 255).astype(np.uint8))
    return im if im.mode in ('RGB', 'RGBA', 'L') else im.convert('RGBA' if im.mode in ('LA', 'PA') or 'transparency' in im.info else 'RGB')


def da_foto(nome, *a, **k):
    with in_uso(nome): return _da_foto(nome, *a, **k)


def _da_foto(nome, nomi, lotto='', avanti=None, dopo=None):
    """foto finite dell'archivio, nell'ordine dato, col contorno che hanno gia' -> quante"""
    c = _core(); import cestino; fatte = 0
    for i, n in enumerate(nomi):
        if not cestino.valido(n): continue
        pp = [os.path.join(c.DIR_REST, n + '.png'), os.path.join(c.DIR_PRONTE, n + '.png'), os.path.join(c.DIR_PELLICOLA, n + '.jpg'), os.path.join(c.DIR_PELLICOLA, n[:5], n + '.jpg')]
        p = next((x for x in pp if os.path.isfile(x)), None)
        if not p: _log(f'animazione: {n} non c\'e\''); continue
        with c.FILE_LOCK:
            with open(p, 'rb') as fh: dati = fh.read()
        im = Image.open(io.BytesIO(dati), formats=FORMATI_IN); w, h = im.size
        try: _misura_foto(n, w, h)
        except Errore as e: _log(f'animazione: {e}'); continue
        im.load()
        try: d = float(im.info.get('dpi', (0, 0))[0] or 0)
        except (TypeError, ValueError, IndexError): d = 0
        d = d if d >= 50 else _dpi_senza(w, h, risoluzione(_leggi(nome))); al = _alfa_vera(im)
        if al is None: al = np.full((h, w), 255, np.uint8)                       # una foto finita e' gia' tagliata: intera
        if im.format != 'PNG': b = io.BytesIO(); im.convert('RGB').save(b, 'PNG', compress_level=3, dpi=(d, d), icc_profile=im.info.get('icc_profile')); dati = b.getvalue()
        ks = _metti(nome, [{'png': dati, 'w': w, 'h': h, 'dpi': d, 'da': n, 'alfa': al}], dopo, None, lotto); dopo = ks[-1]; fatte += 1
        if avanti: avanti(i + 1, len(nomi))
    return fatte


# ---------------------------------------------------------------- la pellicola: ordine, tenute, copie, via, indietro
def _scelti(a, ks):
    s = {int(x) for x in ks if isinstance(x, (int, float)) and not isinstance(x, bool)}; r = [x for x in a['frames'] if x['k'] in s]
    if not r: raise Errore('No frames selected.')
    return r


def ordina(nome, ks):
    """l'ordine nuovo: le stesse chiavi, tutte"""
    def fai(a):
        m = {x['k']: x for x in a['frames']}
        if not isinstance(ks, list) or sorted(map(str, ks)) != sorted(map(str, m)): raise Errore('The frames have changed in the meantime: try again.')
        a['frames'] = [m[k] for k in ks]
    _cambia(nome, fai, 'order', 1)


def tieni(nome, ks, d=0, v=None):
    def fai(a):
        for x in _scelti(a, ks): x['t'] = max(1, min(999, int(v) if v is not None else x['t'] + int(d)))
    _cambia(nome, fai, 'hold', len(ks))


def copia(nome, ks):
    """copie subito dopo l'ultimo dei scelti -> chiavi nuove"""
    def fai(a):
        s = _scelti(a, ks)
        if len(a['frames']) + len(s) > MAX_FRAMES: raise Errore(f'An animation can hold {MAX_FRAMES} frames at most.')
        i = a['frames'].index(s[-1]) + 1; q = []
        for x in s: q.append(dict(x, k=a['chiave'])); a['chiave'] += 1
        a['frames'][i:i] = q; return [x['k'] for x in q]
    return _cambia(nome, fai, 'copy', len(ks))


def inverti(nome, ks):
    """i scelti (o tutti) in ordine contrario, nei loro posti"""
    def fai(a):
        s = _scelti(a, ks) if ks and len(ks) > 1 else list(a['frames']); posti = [i for i, x in enumerate(a['frames']) if x in s]
        for i, x in zip(posti, reversed(s)): a['frames'][i] = x
    _cambia(nome, fai, 'reverse', len(ks or []))


def togli(nome, ks):
    def fai(a):
        s = {x['k'] for x in _scelti(a, ks)}; a['frames'] = [x for x in a['frames'] if x['k'] not in s]; return len(s)
    return _cambia(nome, fai, 'delete', len(ks))


# ---------------------------------------------------------------- lo scontorno di un fotogramma, a mano
TRATTI = 4000                                                                    # punti di una pennellata


def _scrivi_mano(d, a, f, al):
    """un contorno a mano nuovo per il file f -> il suo numero. Mai sopra uno che c'e'"""
    m = a['mano']
    while os.path.lexists(_mano(d, f, m)): m += 1
    a['mano'] = m + 1; ok, buf = cv2.imencode('.png', al, [cv2.IMWRITE_PNG_COMPRESSION, 3]); os.makedirs(os.path.join(d, 'matte'), exist_ok=True); upath.scrivi(_mano(d, f, m), buf.tobytes()); return m


def _mano_cambia(nome, k, fai, forza=None):
    """fai(a, voce, alfa di adesso) -> l'alfa nuova; diventa quella del fotogramma, ed e' un passo di UNDO"""
    d = _dir(nome); a = _leggi(nome); x = next((x for x in a['frames'] if x['k'] == k), None)
    if not x: raise Errore('This frame is no longer there.')
    if not a['taglio']: raise Errore('The cut-out is off: choose a type first.')
    if matte_ok() and _da_fare(a, pezzo(x)): contorno(nome, x['f'], a['forza'], a['tipo'])
    with _L:
        a = _leggi(nome); x = next((x for x in a['frames'] if x['k'] == k), None)
        if not x: raise Errore('This frame is no longer there.')
        al = _contorno_di(d, a, pezzo(x)); m = a['file'][x['f']]
        if al is None: z = min(1, 300 / m['dpi']); al = np.full((max(1, round(m['h'] * z)), max(1, round(m['w'] * z))), 255, np.uint8)
    nuova_ = fai(a, x, al)
    def segna(b):
        y = next((y for y in b['frames'] if y['k'] == k), None)
        if not y or pezzo(y) != pezzo(x): raise Errore('The frames have changed in the meantime: try again.')
        y['m'] = _scrivi_mano(d, b, y['f'], nuova_); y.pop('w', None)
        if forza is not None: y['s'] = forza                              # con che forza e' nato: il cursore lo ritrova
    _cambia(nome, segna, 'mask', 1)
    with _L: _pota(d, _leggi(nome))


def pennello(nome, k, punti, raggio, aggiungi):
    """una pennellata tonda: punti = [[x, y], ...] e raggio in parti della larghezza del fotogramma, come si vedono"""
    P = []
    for p in punti[:TRATTI] if isinstance(punti, list) else []:
        p = _numeri(p, 2, -10, 10)
        if not p: raise Errore('This value cannot be used.')
        P.append(p)
    r = _numeri([raggio], 1, 1e-4, 1)
    if not P or not r: raise Errore('This value cannot be used.')
    def fai(a, x, al):
        W, H = tela(a); h, w = al.shape; M = np.linalg.inv(matrice(a, pezzo(x), W, H, w, h)); q = np.float64([[u * W - .5, v * W - .5, 1] for u, v in P]) @ M.T
        gr = r[0] * W * math.sqrt(abs(np.linalg.det(M[:2, :2]))); t = np.zeros((h, w), np.uint8); q = np.round(q[:, :2].clip(-1e5, 1e5) * 16).astype(np.int32)
        cv2.polylines(t, [q.reshape(-1, 1, 2)], False, 255, max(1, int(round(2 * gr)) - 1), cv2.LINE_AA, 4)              # cv2 ne disegna mezzo in piu' per lato
        for u in q[[0, -1]]: cv2.circle(t, (int(u[0]), int(u[1])), max(8, int(round((gr - .5) * 16))), 255, -1, cv2.LINE_AA, 4)
        return np.maximum(al, t) if aggiungi else np.minimum(al, 255 - t)
    _mano_cambia(nome, k, fai)


def _punti(punti):
    """i punti di una pennellata mandati dalla finestra, controllati"""
    P = [_numeri(p, 2, -10, 10) for p in (punti[:TRATTI] if isinstance(punti, list) else [])]
    if not P or None in P: raise Errore('This value cannot be used.')
    return P


def strumento(nome, k, cosa, punti, raggio, forza=50, quanto=1):
    """(5.34) gli strumenti che guardano l'immagine (animatte.STRUMENTI): add ed erase col bordo intelligente, snap, smooth. Come pennello(), un passo di UNDO"""
    import animatte
    P = _punti(punti); r = _numeri([raggio], 1, 1e-4, 1); f = _numeri([forza], 1, 0, 100); q = _numeri([quanto], 1, .1, 1)
    if cosa not in animatte.STRUMENTI or not (r and f and q): raise Errore('This value cannot be used.')
    def fai(a, x, al):
        W, H = tela(a); h, w = al.shape; M = np.linalg.inv(matrice(a, pezzo(x), W, H, w, h)); p = (np.float64([[u * W - .5, v * W - .5, 1] for u, v in P]) @ M.T)[:, :2]
        im = _bgr(_fp(_dir(nome), x['f'])); dpi = a['file'][x['f']]['dpi'] * w / im.shape[1]
        if im.shape[:2] != (h, w): im = cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA)
        return animatte.ritocca(im, al, dpi, cosa, p, r[0] * W * math.sqrt(abs(np.linalg.det(M[:2, :2]))), f[0], q[0])
    _mano_cambia(nome, k, fai)


def rifai_zona(nome, k, da, a_, forza):
    """(5.34) ZONE: dentro il riquadro (due angoli, in parti della larghezza) torna lo scontorno automatico, rifatto con questa forza. Fuori non cambia niente"""
    P = _punti([da, a_]); f = _numeri([forza], 1, 0, 100)
    if not f or not matte_ok(): raise Errore('This value cannot be used.')
    def fai(a, x, al):
        try:
            with _TAGLIO: n = calcola(_dir(nome), a, x['f'], int(f[0]), a['tipo'])[0]
        except Exception: _log(f'animazione {nome}, contorno di {x["f"]}: ' + traceback.format_exc()[-300:]); raise Errore('This frame could not be cut out.')
        W, H = tela(a); h, w = al.shape; M = np.linalg.inv(matrice(a, pezzo(x), W, H, w, h)); (x0, y0), (x1, y1) = P
        q = np.float64([[u * W - .5, v * W - .5, 1] for u, v in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]) @ M.T; t = np.zeros((h, w), np.uint8); cv2.fillPoly(t, [np.round(q[:, :2].clip(-1e5, 1e5)).astype(np.int32)], 1)
        if n.shape != al.shape: n = cv2.resize(n, (w, h), interpolation=cv2.INTER_AREA)
        return np.where(t > 0, n, al)
    _mano_cambia(nome, k, fai)


def rileva(nome, k, forza):
    """lo scontorno automatico di questo fotogramma solo, con un'altra forza: le pennellate di prima se ne vanno (UNDO le riporta)"""
    f = _numeri([forza], 1, 0, 100)
    if not f or not matte_ok(): raise Errore('This value cannot be used.')
    def fai(a, x, al):
        try:
            with _TAGLIO: return calcola(_dir(nome), a, x['f'], int(f[0]), a['tipo'])[0]
        except Exception: _log(f'animazione {nome}, contorno di {x["f"]}: ' + traceback.format_exc()[-300:]); raise Errore('This frame could not be cut out.')
    _mano_cambia(nome, k, fai, int(f[0]))


def automatico(nome, ks):
    """via i ritocchi a mano: torna lo scontorno di tutti"""
    def fai(a):
        for x in _scelti(a, ks): x.pop('m', None); x.pop('s', None); x.pop('w', None)
    _cambia(nome, fai, 'mask', len(ks))


def a_tutti(nome, k):
    """lo scontorno di questo fotogramma su tutti gli altri: lo stesso posto della tela, non lo stesso pixel del file"""
    d = _dir(nome); a = _leggi(nome); x = next((x for x in a['frames'] if x['k'] == k), None); al = x and _contorno_di(d, a, pezzo(x))
    if al is None: raise Errore('This frame has no cut-out yet.')
    W, H = tela(a); M0 = matrice(a, pezzo(x), W, H, al.shape[1], al.shape[0]); fatti = {}
    def fai(b):
        for y in b['frames']:
            if y['k'] == k or y['f'] == x['f'] and y.get('m') == x.get('m') and pezzo(y) == pezzo(x): continue
            c = pezzo(dict(y, m=0))
            if c not in fatti:
                m = b['file'][y['f']]; z = min(1, 300 / m['dpi']); w, h = max(1, round(m['w'] * z)), max(1, round(m['h'] * z)); M = np.linalg.inv(matrice(b, c, W, H, w, h)) @ M0
                fatti[c] = _scrivi_mano(d, b, y['f'], cv2.warpPerspective(al, M, (w, h), flags=cv2.INTER_LINEAR))
            y['m'] = fatti[c]; y.pop('s', None); y.pop('w', None)
    _cambia(nome, fai, 'mask', len(a['frames']))
    with _L: _pota(d, _leggi(nome))


# ---------------------------------------------------------------- spostare e allineare
STORTO = 0.6                                                                     # millimetri: due contorni piu' lontani di cosi' non sono lo stesso foglio


def _muovi(x, dx, dy, a=0.0):
    """somma uno spostamento (millimetri, gradi) a una voce; a zero le chiavi se ne vanno"""
    v = [max(-SPOSTA_MAX, min(SPOSTA_MAX, x.get('x', 0) + dx)), max(-SPOSTA_MAX, min(SPOSTA_MAX, x.get('y', 0) + dy)), (x.get('a', 0) + a + 180) % 360 - 180]; [x.pop(k, None) for k in 'xya']
    v = [round(q, 4) for q in v]
    if any(v): x.update(zip('xya', v))


def sposta(nome, ks, dx, dy, lotto=''):
    """di quanti pixel del fotogramma; quelli dati di seguito (stesso lotto) sono un passo di UNDO solo"""
    q = _numeri([dx, dy], 2, -PX_MAX, PX_MAX)
    if not q: raise Errore('This value cannot be used.')
    def fai(a):
        z = 25.4 / risoluzione(a)
        for x in _scelti(a, ks): _muovi(x, q[0] * z, q[1] * z); _a_mano_si(x)
    _cambia(nome, fai, 'move', len(ks), str(lotto or '')[:40])


GIRA_MAX = 45                                                                    # gradi: di quanto si gira a mano un fotogramma, in tutto


def gira(nome, ks, gradi, lotto='', assoluto=False):
    """(5.34) di quanti gradi (orario = positivo, come nel laboratorio del taglio), attorno al centro del fotogramma; assoluto = a quanti gradi. Quelli dati di seguito (stesso lotto) sono un
    passo di UNDO solo. Si scrive solo l'angolo: l'immagine si rifa' ogni volta dall'originale (componi), quindi +2 e -2 ridanno gli stessi pixel. Mai la scala"""
    q = _numeri([gradi], 1, -360, 360)
    if not q: raise Errore('Rotation: type a number of degrees, from −45 to +45.')
    def fai(a):
        for x in _scelti(a, ks):
            era = x.get('a', 0); g = q[0] if assoluto else era + q[0]
            m = (GIRA_MAX, GIRA_MAX) if assoluto else (max(GIRA_MAX, -era), max(GIRA_MAX, era))              # chi ALIGN ha girato di piu' non salta indietro
            _muovi(x, 0, 0, max(-m[0], min(m[1], g)) - era); _a_mano_si(x)
    _cambia(nome, fai, 'turn', len(ks), str(lotto or '')[:40])


def _a_mano_si(x):
    """segna che questo posto l'ha scelto chi usa SCN: ALIGN, se lo cambia, lo dice. Tornato dov'era, niente segno"""
    x.pop('h', None)
    if any(_dov_e(x)): x['h'] = True


def dritti(nome, ks):
    """via gli spostamenti: ognuno torna dov'era"""
    def fai(a):
        for x in _scelti(a, ks): [x.pop(k, None) for k in 'xyah']
    _cambia(nome, fai, 'move', len(ks))


def _giro_di(d, a, x, chiuso=False):
    """il contorno dell'oggetto piu' grande di una voce, in millimetri dal centro della tela, senza il suo spostamento -> (punti equidistanti, area) o None.
    chiuso: _TAGLIO ce l'ha gia' chi chiama (allinea, che ne fa piu' d'uno insieme)"""
    f = x['f']; al = _contorno_di(d, a, pezzo(x)) if _a_mano(d, f, x.get('m', 0)) or a['file'][f].get('mf') == 'own' else None
    if al is None:
        try:
            with contextlib.nullcontext() if chiuso else _TAGLIO: al = calcola(d, a, f, a['forza'], TIPI[0])[0]
        except Exception: _log(f'animazione, contorno di {f}: ' + traceback.format_exc()[-300:]); return None
    cs, _ = cv2.findContours((al > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs: return None
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float64); h, w = al.shape
    if len(c) < 40 or (c.min(0) <= 1).any() or (c.max(0) >= [w - 2, h - 2]).any(): return None              # tagliato dal bordo della scansione: il suo contorno non e' tutto suo
    W, H = tela(a); M = matrice(a, f, W, H, w, h); p = (np.c_[c, np.ones(len(c))] @ M.T)[:, :2]; p = (p - [(W - 1) / 2, (H - 1) / 2]) * 25.4 / risoluzione(a)
    p = np.stack([cv2.blur(np.r_[p[-4:, k], p[:, k], p[:4, k]].reshape(1, -1), (5, 1)).ravel()[4:-4] for k in (0, 1)], 1)         # i gradini dei pixel
    q = np.r_[p, p[:1]]; l = np.r_[0, np.cumsum(np.hypot(*np.diff(q, axis=0).T))]; t = np.linspace(0, l[-1], 600, endpoint=False)
    return np.stack([np.interp(t, l, q[:, k]) for k in (0, 1)], 1), float(cv2.contourArea(p.astype(np.float32)))


def _quadri(P, Q):
    """(5.34) il quadrato della distanza di ogni punto di P da ogni punto di Q. Gli stessi numeri, fino all'ultimo bit, di ((P[:, None] - Q[None]) ** 2).sum(-1):
    due coordinate sommate a mano, senza passare da una tabella a tre dimensioni. Erano nove decimi del tempo di _combacia"""
    x = P[:, 0:1] - Q[:, 0]; y = P[:, 1:2] - Q[:, 1]; x *= x; y *= y; x += y; return x


def _vicino(P, Q):
    """per ogni punto di P il quadrato della distanza dal piu' vicino di Q; a pezzi, cosi' la tabella sta nella memoria svelta del processore"""
    return np.concatenate([_quadri(P[i:i + 25], Q).min(1) for i in range(0, len(P), 25)])


def _combacia(P, Q):
    """la rotazione e lo spostamento che portano il contorno P su Q (mai la scala) -> (gradi, x, y, quanto restano lontani in millimetri)"""
    n = np.roll(Q, -2, 0) - np.roll(Q, 2, 0); n = np.stack([n[:, 1], -n[:, 0]], 1) / (np.hypot(*n.T)[:, None] + 1e-9); cp, cq = P.mean(0), Q.mean(0); prove = []
    an = lambda z: cv2.minAreaRect(z.astype(np.float32))[2]
    for g in sorted({0.0, *((an(Q) - an(P) + 90 * k + 180) % 360 - 180 for k in range(4))}, key=abs):
        t = math.radians(g); v = np.array([0., 0., 0.])
        def porta(t, dx, dy): c, z = math.cos(t), math.sin(t); return (P - cp) @ np.array([[c, z], [-z, c]]) + cq + [dx, dy]
        dx = dy = 0.0
        for giro in range(40):
            R = porta(t, dx, dy); D = _quadri(R, Q); j = D.argmin(1); e = ((R - Q[j]) * n[j]).sum(1); u = np.sqrt(D[np.arange(len(R)), j]); ok = u <= max(np.percentile(u, 90), .05)
            c = R - cq - [dx, dy]; A = np.c_[-c[:, 1] * n[j, 0] + c[:, 0] * n[j, 1], n[j]][ok]; v = np.linalg.lstsq(A.T @ A + 1e-6 * np.eye(3), -A.T @ e[ok], rcond=None)[0]
            t += float(np.clip(v[0], -.2, .2)); dx += float(v[1]); dy += float(v[2])
            if abs(v[0]) < 1e-6 and max(abs(v[1]), abs(v[2])) < 1e-4: break
        R = porta(t, dx, dy)
        # la distanza dal CONTORNO, non dal punto piu' vicino: attorno a un foglio grande i 600 punti stanno a piu' di un millimetro uno dall'altro
        fitto = lambda z: (z[:, None] + (np.roll(z, -1, 0) - z)[:, None] * np.linspace(0, 1, 8, endpoint=False)[None, :, None]).reshape(-1, 2)
        lon = lambda u, v: float(np.percentile(np.sqrt(_vicino(u, fitto(v))), 97)); male = max(lon(R, Q), lon(Q, R))
        c, z = math.cos(t), math.sin(t); s = cq + [dx, dy] - np.array([c * cp[0] - z * cp[1], z * cp[0] + c * cp[1]]); prove.append(((math.degrees(t) + 180) % 360 - 180, float(s[0]), float(s[1]), male))
    m = min(p[3] for p in prove); return min((p for p in prove if p[3] <= m * 1.3 + .08), key=lambda p: abs(p[0]))                 # un rettangolo combacia anche capovolto: vince chi gira meno


#  (5.34) come va ALIGN, per la finestra: fase '' = fermo. i di n = i fogli gia' guardati
#  mossi = quanti si sono spostati, e da che cosa: croci, righe (riquadri stampati), carta (i bordi); gli altri sul foglio, l'oggetto piu' grande, come sempre. no = i numeri di quelli che non tornano col primo
#  mano = quanti di quelli mossi erano stati spostati o girati a mano: ALIGN li ha rifatti da capo
#  griglia = quante celle c'erano; gia = erano gia' a registro; fermi = il loro foglio non ha segni; senza = il loro foglio intero non c'e'
ESITO = {'mossi': 0, 'no': [], 'griglia': 0, 'croci': 0, 'righe': 0, 'carta': 0, 'gia': 0, 'fermi': 0, 'senza': 0, 'mano': 0}
ALLINEA = {'nome': '', 'fase': '', 'i': 0, 'n': 0, 'ok': None, 'msg': '', **ESITO}
UGUALI = .5                                                                      # quanto si somigliano (1 = uguali) il disegno di prima e quello di RESCAN: di meno e' un altro disegno
FERMO_MM = .02                                                                   # millimetri: una cella ritagliata con gli angoli cosi' vicini a prima e' la stessa
_BASTA = threading.Event()                                                       # stop di ALIGN
FILI = max(1, min(3, os.cpu_count() or 1))                                       # quanti fogli insieme: ognuno vuole circa 300 MB per un A4 a 300 dpi


def _croci_di(d, a, x):
    """(5.34) le crocette di una voce, in millimetri dal centro della tela, senza il suo spostamento"""
    f = x['f']; bgr = _bgr(_fp(d, f)); h, w = bgr.shape[:2]; P = RG.croci(bgr, a['file'][f]['dpi'])
    if not P: return np.zeros((0, 2))
    W, H = tela(a); p = (np.c_[P, np.ones(len(P))] @ matrice(a, f, W, H, w, h).T)[:, :2]; return (p - [(W - 1) / 2, (H - 1) / 2]) * 25.4 / risoluzione(a)


def _dov_e(x): return tuple(x.get(k, 0) for k in 'xya')


def _spostate(x, P): return RG.porta(P, (x.get('a', 0), x.get('x', 0), x.get('y', 0)))


def _su_croci(d, a, s, passo, fermo):
    """le voci di s sulle crocette della prima -> ({chiave: (gradi, x, y, resto, quante) o None}, o None se fermato), o {} se la prima non ha crocette che bastano"""
    P0 = _croci_di(d, a, s[0])
    if not RG.basta(P0): return {}
    Q = _spostate(s[0], P0); visti = {}; o = {}; passo()
    for y in s[1:]:
        if fermo(): return None
        if y['f'] not in visti: visti[y['f']] = RG.combacia(_croci_di(d, a, y), Q)
        o[y['k']] = visti[y['f']]; passo()
    return o


def _ritaglia_fogli(nome, d, a, celle, passo, fermo, messe):
    """(5.34) le celle di cui c'e' ancora la passata intera, ritagliate da li' col registro migliore che si vede adesso. La prima fa da riferimento: le altre stanno rispetto ai segni
    (o ai bordi della carta) dove sta lei -> ({chiave: (come, la voce del file nuovo o None = basta togliere lo spostamento, o 'gia', 'fermi', 'senza')}, la griglia da mettere:
    (foglio, campo, griglia) o None, i contorni a mano che le seguono {chiave: contorno}), o None se fermato. messe = i file scritti"""
    import dritto
    o = {}; per = {}; rifer = []; ult = None; n0 = None; i = 0; nuovi = {}; mani = {}; strada = {}; portati = {}; px = None
    for y in celle: per.setdefault(a['file'][y['f']]['g'], []).append(y)
    for gr, yy in per.items():
        if fermo(): return None
        bgr = _foglio_bgr(d, a, gr); F = a['fogli'].get(str(gr)); G = F and F['griglia']
        if bgr is None or any(a['file'][y['f']]['gn'] != G['c'] * G['r'] or a['file'][y['f']]['gi'] >= G['c'] * G['r'] for y in yy):
            for y in yy: o[y['k']] = ('senza', None); passo()
            continue
        # il riferimento: il primo foglio con le stesse celle (colonne, righe, misura) che ha dei segni
        stesso = lambda g, z: (g['c'], g['r'], g['v'], g['m']) == (G['c'], G['r'], G['v'], G['m']) and all(abs(p - q) <= .02 * q for p, q in zip(z, GR.cella(F['campo'], G)))
        k = next((k for k, (_, g, _, z) in enumerate(rifer) if stesso(g, z)), None); dove, campo, g, come = RG.posa(bgr, F['dpi'], *(rifer[k][:2] if k is not None else (F['campo'], G)))
        if k is not None and come in ('', 'bordi') and rifer[k][2] is not None:         # questo foglio non ha segni: si guarda (una volta) se quello di riferimento aveva anche i bordi della carta
            p = rifer[k][2]; c, w = rifer[k][:2]; P = _foglio_bgr(d, a, p)
            if P is not None: _, c, w, _ = RG.posa(P, a['fogli'][str(p)]['dpi'], c, w, anche_carta=True)
            rifer[k] = (c, w, None, rifer[k][3])
            if w.get('carta'): dove, campo, g, come = RG.posa(bgr, F['dpi'], c, w)
        if come in ('', 'bordi'):                                                       # niente che dica il posto: non si tira a indovinare
            for y in yy: o[y['k']] = ('fermi', None); passo()
            continue
        if k is None: rifer.append((campo, g, None if g.get('carta') else gr, GR.cella(F['campo'], G)))
        mis = GR.cella(campo, g); fondo = dritto.colore(bgr, F['dpi']); prima = None
        px = tuple(a['px']) if a['griglia'] and a['px'] and (a['griglia']['c'], a['griglia']['r']) == (g['c'], g['r']) else px or _px_ora((F['campo'], G), campo, g, (a['file'][yy[0]['f']]['w'], a['file'][yy[0]['f']]['h'])); misura = RG.esce(mis, F['dpi'], px)          # una misura sola per tutte
        if (a['campo'], {**(a['griglia'] or {}), 'prima': 0, 'd': 0}) == (F['campo'], {**G, 'prima': 0, 'd': 0}): ult = (F['campo'], campo, g)       # la griglia di adesso e' quella di questo foglio
        for y in yy:
            if fermo(): return None
            m = a['file'][y['f']]; q = _angoli(dove[m['gi']], mis); passo()
            if m.get('q') and max(abs(u - v) for u, v in zip(q, m['q'])) <= FERMO_MM and (m['w'], m['h']) == misura: o[y['k']] = (come, None) if any(_dov_e(y)) else ('gia', None)
            else:
                if y['f'] not in nuovi:                                                 # le copie dello stesso fotogramma si ritagliano una volta
                    if n0 is None: n0 = messe['da'] = _numeri_nuovi(nome, len(celle), False); messe['a'] = n0 + len(celle)
                    v = dict(_cella(bgr, F['dpi'], dove[m['gi']], mis, px, fondo, come), da=m.get('da') or 'scan', g=gr, gi=m['gi'], gn=m['gn'])
                    with open(_fp(d, y['f']), 'rb') as fh: uguale = fh.read() == v['png']                        # gli stessi pixel di prima: non si e' mossa
                    if not uguale and _ritoccato(d, a, y) and m.get('q'):                       # il contorno a mano fa la stessa strada dell'immagine: fotogramma di prima -> foglio -> fotogramma nuovo
                        if prima is None and not m.get('mm'): prima = [_angoli(z, GR.cella(F['campo'], G)) for z in RG.posa(bgr, F['dpi'], F['campo'], G)[0]]          # tagliata dalla griglia del suo foglio?
                        sua = not m.get('mm') and max(abs(u - w) for u, w in zip(prima[m['gi']], m['q'])) < .05; M = np.linalg.inv(_piano(v, mis)) @ _piano(m, GR.cella(F['campo'], G) if sua else _misura_di(m, F, (mis,)))
                        strada[y['f']] = lambda al, M=M, da=(m['w'], m['h']), v=v: _porta_contorno(al, M, da, (v['w'], v['h']), v['dpi'])
                        if m.get('mf') == 'own': al = _contorno_di(d, a, y['f']); v['alfa'] = None if al is None else strada[y['f']](al)
                    if not uguale: _file_scrivi(d, [v], n0 + i, messe['f']); i += 1
                    nuovi[y['f']] = None if uguale else v
                if nuovi[y['f']] and _a_mano(d, y['f'], y.get('m', 0)) and y['f'] in strada:
                    c = y['f'], y['m']; al = _contorno_di(d, a, pezzo(y)) if c not in portati else None
                    if al is not None: portati[c] = strada[y['f']](al)
                    if c in portati: mani[y['k']] = portati[c]
                o[y['k']] = (come, nuovi[y['f']]) if nuovi[y['f']] or any(_dov_e(y)) else ('gia', None)
    return o, ult, mani


def allinea(nome, ks, passo=lambda i, n: None, fermo=lambda: False):
    """i fotogrammi scelti (tutti, se e' uno solo o nessuno) a registro col primo. (5.34) Ognuno con quello che ha:
      le celle di un foglio: ritagliate dalla passata intera, sulle crocette o sui bordi della carta (_ritaglia_fogli);
      gli altri, se il primo ha almeno tre crocette: si spostano e si girano finche' le loro stanno sopra quelle. Chi non le ha, o non tornano, resta dov'e';
      se no come sempre: il foglio, l'oggetto piu' grande, sopra quello del primo. Mai la scala.
    passo(i, n): quanti ne ha guardati; fermo(): si smette, e non si e' mosso niente.
    -> 'mossi', 'no' e le altre chiavi di ESITO che non sono a zero, o None se fermato"""
    messe = {'f': []}
    try: r = _allinea(nome, ks, passo, fermo, messe)
    except BaseException: r = None; raise
    finally:
        if messe['f']:                                                                  # quelli che nessuno nomina non restano
            with _L:
                try: a = _leggi(nome); d = _dir(nome)
                except Errore: a = None
                if a:
                    for f in messe['f']:
                        if f not in a['file']:
                            for k in ('frames', 'matte'):
                                try: os.remove(os.path.join(d, k, f + '.png'))
                                except OSError: pass
                    if r is None and a['prossimo'] == messe['a'] and not any(f in a['file'] for f in messe['f']): a['prossimo'] = messe['da']; _salva(nome, a)
    return r


def _allinea(nome, ks, passo, fermo, messe):
    d = _dir(nome); a = _leggi(nome); F = a['frames']; s = _scelti(a, ks) if ks and len(ks) > 1 else list(F); tutti = s
    gr = [y for y in s if a['file'][y['f']].get('g')]; esito = json.loads(json.dumps(ESITO)); esito['griglia'] = len(gr); cat = {}; ult = None; n1 = 0; o = {}; no = set(); primi = []; mani = {}
    if len(s) < 2: raise Errore('Align needs at least two frames.')
    voce = {y['k']: pezzo(y) for y in s}; s = [y for y in s if not a['file'][y['f']].get('g')]; n = len(gr) + (len({(y['f'], y.get('m')) for y in s[1:]}) + 1 if len(s) > 1 else 0); passo(0, n)
    def avanti(): nonlocal n1; n1 += 1; passo(min(n1, n), n)
    if gr:
        q = _ritaglia_fogli(nome, d, a, gr, avanti, fermo, messe)
        if q is None: return None
        cat, ult, mani = q; sole = [y for y in gr if cat[y['k']][0] == 'senza']                # senza il foglio: si guarda se le crocette sono finite dentro la cella
        if len(sole) > 1:
            q = _su_croci(d, a, sole, lambda: None, fermo)
            if q is None: return None
            for k, m in q.items():
                if m: o[k] = m; cat[k] = ('croci', None)
            if any(q.values()): cat[sole[0]['k']] = ('gia', None); primi.append(sole[0])
    if len(s) == 1 and gr: cat[s[0]['k']] = ('fermi', None)
    elif len(s) > 1:
        q = _su_croci(d, a, s, avanti, fermo); come = 'croci'
        if q is None: return None
        if not q:
            come = 'foglio'
            try: q = _su_foglio(d, a, s, lambda i, _: passo(len(gr) + i, n), fermo)
            except Errore:
                if not gr: raise
                q = {}; cat.update({y['k']: ('fermi', None) for y in s})
            if q is None: return None
        for k, m in q.items():
            if m: o[k] = m; cat[k] = (come, None)
            else: no.add(k)
        if any(q.values()): primi.append(s[0])
    if fermo(): return None
    def fai(b):                                                                         # intanto la pellicola puo' essere cambiata: il primo no, gli altri si riconoscono dalla chiave
        if any(not any(y['k'] == x['k'] and pezzo(y) == pezzo(x) for y in b['frames']) for x in primi): raise Errore('The first frame has changed in the meantime: align again.')
        scritti = {}
        for y in b['frames']:
            c, v = cat.get(y['k'], ('', None)); intera = y['k'] in o
            if c not in ('croci', 'righe', 'carta', 'foglio') or (y['f'], y.get('m', 0)) != _smonta(voce[y['k']])[:2]: continue
            if intera:
                era = _dov_e(y); z = dict(y); [z.pop(k, None) for k in 'xya']; g, u, w, *_ = o[y['k']]; _muovi(z, u, w, g)
                if _dov_e(z) == era or c == 'croci' and max(abs(p - q) for p, q in zip(_dov_e(z), era)) <= FERMO_MM / 2: esito['gia'] += 1; continue          # ci stava gia'
                [y.pop(k, None) for k in 'xya']; y.update(z)
            else:
                [y.pop(k, None) for k in 'xya']
                if v:
                    b['file'].setdefault(v['f'], _file_voce(v)); p = y['f'], y.get('m', 0); y['f'] = v['f']; y.pop('m', None)
                    if y['k'] in mani: scritti[p] = scritti.get(p) or _scrivi_mano(d, b, y['f'], mani[y['k']]); y['m'] = scritti[p]
                    else: y.pop('s', None); y.pop('w', None)
            esito['mossi'] += 1; esito['mano'] += bool(y.pop('h', None))
            if c != 'foglio': esito[c] += 1
        if ult and b['griglia'] and b['campo'] == ult[0] and esito['mossi']: b.update(px=_px_ora((b['campo'], b['griglia']), ult[1], ult[2], b['px']), campo=[round(float(v), 3) for v in ult[1]], griglia=_griglia(dict(ult[2], d=b['griglia']['d'], **({'prima': b['griglia']['prima']} if b['griglia'].get('prima') else {}))))
    if any(c in ('croci', 'righe', 'carta', 'foglio') for c, _ in cat.values()): _cambia(nome, fai, 'align', len(tutti))
    for c, _ in cat.values():
        if c in ('gia', 'fermi', 'senza'): esito[c] += 1
    esito['no'] = [i + 1 for i, y in enumerate(_leggi(nome)['frames']) if y['k'] in no]; return {k: v for k, v in esito.items() if v or k in ('mossi', 'no')}


def _su_foglio(d, a, s, passo, fermo):
    """il foglio, l'oggetto piu' grande, sopra quello del primo -> {chiave: (gradi, x, y, resto) o None}, o None se fermato"""
    x = s[0]; chi = lambda x: (x['f'], x.get('m')); altri = {}
    for y in s[1:]: altri.setdefault(chi(y), y)                                         # le copie dello stesso fotogramma si guardano una volta
    fatti = {}; n = len(altri) + 1; L = threading.Lock(); conto = [0]
    def uno(y):
        """il contorno di un foglio, e di quanto va girato e spostato"""
        if fermo(): return None
        p = _giro_di(d, a, y, True); m = _combacia(p[0], Q) if p and abs(p[1] / q[1] - 1) < .04 else None
        with L: conto[0] += 1; passo(conto[0], n)
        return m if m and m[3] <= STORTO else None
    q = _giro_di(d, a, x)
    if not q: raise Errore('The first frame has no whole object to align the others to.')
    t = math.radians(x.get('a', 0)); c, z = math.cos(t), math.sin(t); Q = q[0] @ np.array([[c, z], [-z, c]]) + [x.get('x', 0), x.get('y', 0)]; conto[0] = 1; passo(1, n)
    V = list(altri)
    with ThreadPoolExecutor(FILI) as fili:
        for i in range(0, len(V), FILI):                                                # a gruppi: fra uno e l'altro _TAGLIO si lascia a chi aspetta (un ritocco, i contorni in sottofondo)
            if fermo(): return None
            with _TAGLIO: fatti.update(zip(V[i:i + FILI], fili.map(uno, [altri[k] for k in V[i:i + FILI]])))
    return None if fermo() else {y['k']: fatti[chi(y)] for y in s[1:]}


def annulla(nome, avanti=False):
    """un passo indietro (o avanti) sulla pellicola -> che cosa era"""
    with _L:
        d = _dir(nome); p = _passi(nome); da, a_ = ('r', 'u') if avanti else ('u', 'r'); a = _leggi(nome)
        while p[da] and [x for x in p[da][-1]['frames']] == a['frames']: p[da].pop()                 # scritto undo.json ma non anim.json: passo mai fatto
        if not p[da]: raise Errore('Nothing to redo.' if avanti else 'Nothing to undo.')
        x = p[da].pop(); p[a_].append(dict(x, frames=a['frames'], lotto='', **({'mis': dict(_misure(a), griglia=a['griglia'])} if x.get('mis') else {})))
        if x.get('mis'): a.update(x['mis'])                                                                 # (5.34) diviso in celle: torna anche la misura
        a['frames'] = [y for y in x['frames'] if y['f'] in a['file']]
        if x.get('mis') and not a['griglia']: a['visto'] = _impronta_vetro(nome, a)                         # (5.34) chi torna al foglio intero non se lo rivede proporre: su questa immagine no
        _posto(d, a); _salva(nome, a)                                                                       # prima tornano i file, poi l'elenco che li nomina
        upath.scrivi(os.path.join(d, 'undo.json'), json.dumps(p, separators=(',', ':')).encode())
    _TAGLIA.set(); AVVISA[0](nome)
    return {'cosa': x['cosa'], 'n': x['n']}


# ---------------------------------------------------------------- le scelte
def imposta(nome, **kw):
    def num(v, a, b):
        v = float(v)
        if not math.isfinite(v): raise ValueError
        return max(a, min(b, v))

    def fai(a):
        for k, v in kw.items():
            try:
                if k == 'fps': a['fps'] = round(num(v, 1, FPS_MAX), 3)
                elif k == 'ciclo' and v in CICLI: a['ciclo'] = v
                elif k in ('taglio', 'bn'): a[k] = v is True
                elif k == 'tipo':
                    if v not in TIPI: raise ValueError
                    a.update(tipo=v, taglio=True)
                elif k == 'preset':
                    if v and not (isinstance(v, str) and _preset(v)): raise Errore('This preset is no longer there.')
                    a['preset'] = v or ''
                elif k == 'forza': a['forza'] = int(num(v, 0, 100))
                elif k == 'px':
                    if v is None: a['visto'] = _impronta_vetro(nome, a) if a['griglia'] else a['visto']; _vetro_intero(a); continue
                    v = _px(v)
                    if not v: raise ValueError
                    if a['griglia']:                                                                                   # (5.34) la misura e' quella di una cella
                        w, h = GR.cella(a['campo'], a['griglia']); c, g = (a['campo'], a['griglia']) if abs(w / h * v[1] / v[0] - 1) < .01 else GR.stringi(a['campo'], a['griglia'], v)
                        if min(GR.cella(c, g)) < GR.LATO_MIN: raise Errore('The frames would be too small: make the red rectangle bigger, or use fewer columns, fewer rows or a smaller gap.')
                        a.update(px=v, campo=[round(x, 3) for x in c], griglia=_griglia(dict(g, d=0)), scelta=True); continue
                    a.update(px=v, scelta=True)
                    if a['campo']: a['campo'] = campo_su(a['campo'], v, vetro())                                      # le proporzioni sono cambiate: stesso centro, stesso lato lungo
                elif k == 'campo':
                    if 'griglia' in kw: continue                                                                       # l'ha gia' presa la griglia
                    v = _campo(v)
                    if not v: raise ValueError
                    if a['griglia']: griglia_su(a, a['griglia'], v); continue
                    if not a['px']: a.update(px=[max(PX_MIN, min(PX_MAX, x)) for x in tela(a)] if a['tw'] else _px_vetro(), scelta=True)
                    a['vetro'] = [round(x, 2) for x in vetro()]; a['campo'] = [round(x, 3) for x in campo_su(v, a['px'], a['vetro'])]
                elif k == 'griglia':                                                                                   # (5.34) con 'campo' insieme, se cambia anche il rettangolo
                    c = kw.get('campo'); c = c if c is None else _campo(c)
                    if v is not None and (not _griglia(v) or kw.get('campo') is not None and not c): raise ValueError
                    if v is None and a['griglia']: a['visto'] = _impronta_vetro(nome, a)                               # tolta da chi usa SCN: su questo vetro non torna da sola
                    griglia_su(a, v, c, fonte=_fonte(nome))
                elif k == 'griglia_no': a[k] = v is True
                elif k == 'passo':                                                                                     # (5.34) con la griglia, un passo dello scanner: le celle ne prendono i pixel, il rettangolo non si tocca
                    s = SCANNER[0]()
                    if not a['griglia'] or type(v) is not int or v not in (passi_foglio(*s) if s else PASSI_STD): raise ValueError
                    g = _griglia(dict(a['griglia'], d=v)); a.update(griglia=g, px=_px_celle(a['campo'], g, a['px']), scelta=True)
                elif k == 'dpi': v = num(v, DPI_MIN, DPI_MAX); a.update(griglia=None, dpi=int(v) if v == int(v) else v, lato=0, px=None, campo=None, scelta=True)      # un passo dello scanner: un pixel della passata = un pixel
                elif k == 'sfondo': a['sfondo'] = None if v is None else [int(num(x, 0, 255)) for x in (v[0], v[1], v[2])]
                elif k == 'esp' and isinstance(v, dict):
                    e = a['esp']
                    if 'fmts' in v: e['fmts'] = _formati_scritti(v['fmts'])
                    if 'fmt' in v: e['fmts'] = _formati_scritti([v['fmt']])
                    if 'ripeti' in v: e['ripeti'] = int(num(v['ripeti'], 1, 99))
                    if 'nome' in v: e['nome'] = pulito(v['nome'])
                    if 'lato' in v: e['lato'] = int(num(v['lato'], 0, 8192))
                    if 'colori' in v: e['colori'] = int(num(v['colori'], 2, 256))
                    if 'dither' in v: e['dither'] = v['dither'] is True
            except (TypeError, ValueError, OverflowError, IndexError, KeyError): raise Errore('This value cannot be used.')
    _cambia(nome, fai)


def _px_vetro():
    """il vetro intero alla misura di serie: i pixel di una passata a 150 dpi"""
    return [_pari_su(x / 25.4 * BASE['dpi']) for x in vetro()]


def _vetro_intero(a):
    """'Whole glass': via la misura scelta e il campo. La tela torna il vetro"""
    a.update(px=None, campo=None, griglia=None, dpi=BASE['dpi'], lato=0, scelta=True)
    if a['frames']: V = vetro(); a.update(tw=V[0] / 25.4, th=V[1] / 25.4, lotto='scan')


def adatta(nome):
    """la tela torna grande quanto il piu' largo e il piu' alto dei fotogrammi che ci sono"""
    def fai(a):
        q = [m for m in (a['file'][x['f']] for x in a['frames']) if not a['px'] or not m.get('c')]
        if not q: a.update(tw=0.0, th=0.0, lotto=''); return
        a.update(tw=max(m['w'] / m['dpi'] for m in q), th=max(m['h'] / m['dpi'] for m in q), lotto=a['lotto'] or 'x')
    _cambia(nome, fai)


# ---------------------------------------------------------------- misure e composizione
def _pari(v): return max(2, int(round(v / 2 - 1e-6)) * 2)
def _pari_giu(v): return max(2, int(v / 2 + 1e-6) * 2)
def _pari_su(v): return max(2, math.ceil(round(v, 2) / 2) * 2)


def risoluzione(a, lungo=0.0):
    """i punti per pollice della tela: quelli scelti, o quelli che fanno il lato lungo scritto. lungo = il lato del vetro, finche' la tela non c'e'"""
    if a['px']:
        w, h = (a['tw'], a['th']) if a['tw'] else (x / 25.4 for x in (GR.cella(a['campo'], a['griglia']) if a['griglia'] else campo_su(a['campo'], a['px'], vetro())[2:]))
        return min(a['px'][0] / w, a['px'][1] / h)
    L = max(a['tw'], a['th']) or lungo or VETRO_LUNGO
    return a['lato'] / L if a['lato'] else a['dpi']


def scala(a, m):
    """quanti pixel della tela fa un pixel di questo file. Una scansione del campo riempie il fotogramma, tutto il resto sta alla sua misura vera"""
    if a['px'] and m.get('c'): return min(a['px'][0] / m['w'], a['px'][1] / m['h'])
    return risoluzione(a) / m['dpi']


def passi_scanner(passi=None, massimo=0):
    """i passi veri: quelli che lo scanner dichiara, o quelli di tutti fino alla sua ottica"""
    return sorted(passi or [p for p in PASSI_STD if not massimo or p <= massimo] + ([massimo] if massimo and massimo not in PASSI_STD else []))


def passo_scanner(dpi, passi=None, massimo=0):
    """i dpi veri della passata: il primo passo dello scanner che basta. Mai di meno, se lo scanner ci arriva"""
    P = passi_scanner(passi, massimo)
    return int(next((p for p in P if p >= dpi - .5), P[-1]))


def tela(a):
    """pixel della tela alla misura dell'animazione, sempre pari (i video lo vogliono)"""
    if a['px']: return (a['px'][0], a['px'][1]) if a['frames'] else (0, 0)
    if not a['tw'] or not a['th']: return 0, 0
    d = risoluzione(a); return _pari_su(a['tw'] * d), _pari_su(a['th'] * d)


def _piccolo(a, f):
    """questo file ha meno pixel di quelli che la tela gli chiede?"""
    return scala(a, a['file'][f]) > 1.005


def piena(a):
    """la misura piu' grande che si puo' esportare: la tela, o quella del fotogramma scansionato piu' piccolo. SCN non inventa pixel"""
    w, h = tela(a); pp = [x['f'] for x in a['frames'] if _piccolo(a, x['f'])]
    if not pp: return w, h
    if a['px']: z = max(scala(a, a['file'][f]) for f in pp); return _pari_su(w / z), _pari_su(h / z)
    d = min(a['file'][f]['dpi'] for f in pp); return _pari_su(a['tw'] * d), _pari_su(a['th'] * d)


def misura(a, lato=0):
    """pixel di un'uscita col lato lungo dato (0 = tutta). Mai piu' grande di piena()"""
    w, h = piena(a)
    if not w or not lato or lato >= max(w, h): return w, h
    s = lato / max(w, h); return _pari(w * s), _pari(h * s)


_LETTE = OrderedDict(); _LETTE_L = threading.Lock(); LETTE_MAX = 96 << 20         # le ultime scansioni decodificate: lo stesso fotogramma serve al contorno, al palco e alla pellicola


def _bgr(p):
    """una scansione dal disco (di sola lettura: chi la cambia ne fa una copia). La stessa, chiesta piu' volte di fila, si decodifica una volta"""
    t = os.stat(p); k = (p, t.st_mtime_ns, t.st_size)
    with _LETTE_L:
        if k in _LETTE: _LETTE.move_to_end(k); return _LETTE[k]
    im = _bgr_file(p); im.setflags(write=False)
    with _LETTE_L:
        if im.nbytes <= LETTE_MAX // 2:
            _LETTE[k] = im
            while sum(x.nbytes for x in _LETTE.values()) > LETTE_MAX: _LETTE.popitem(last=False)
    return im


def _bgr_file(p):
    """un'immagine dal disco: 8 bit, BGR, in sRGB"""
    with open(p, 'rb') as fh: b = fh.read()
    if b[:4] == b'\x89PNG' and int.from_bytes(b[16:20], 'big') * int.from_bytes(b[20:24], 'big') > 2 * MAX_FOTO: raise OSError(f'{os.path.basename(p)}: too big')
    im = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None: raise OSError(f'{os.path.basename(p)}: not readable')
    if im.dtype != np.uint8: im = (im >> 8).astype(np.uint8)
    im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR) if im.ndim == 2 else im[..., :3] if im.shape[2] == 4 else cv2.cvtColor(im[..., 0], cv2.COLOR_GRAY2BGR) if im.shape[2] == 2 else im
    if b'iCCP' in b[:4096]:                                                       # foto salvate in Adobe RGB o col profilo dello scanner
        try:
            from PIL import ImageCms
            icc = Image.open(io.BytesIO(b)).info.get('icc_profile'); pr = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            if 'srgb' not in ImageCms.getProfileDescription(pr).lower():
                q = ImageCms.profileToProfile(Image.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB)), pr, ImageCms.createProfile('sRGB'), renderingIntent=1)
                im = cv2.cvtColor(np.asarray(q), cv2.COLOR_RGB2BGR)
        except Exception: pass
    return np.ascontiguousarray(im)


def _troppo(w, h):
    if w * h > MAX_TELA: raise Errore(f'The animation would be too big ({round(w)} × {round(h)} pixels): choose a smaller size, or make the pictures smaller.')


# ---------------------------------------------------------------- un preset di PHOTOS su tutta l'animazione
_PRE = {}                                                                        # nome -> (quando, stato del file dei preset, regolazioni, impronta)


def _preset(nome):
    """le regolazioni di un preset salvato, di un rullino o di un LUT ('lut:nome') -> (regolazioni, impronta), o None. Il nome puo' arrivare da
    un anim.json qualunque: si cerca solo tra quelli che ci sono, non diventa mai un percorso"""
    if not nome or not isinstance(nome, str) or len(nome) > 200: return None
    import ritocco
    try: t = os.stat(ritocco._file()); t = (t.st_mtime_ns, t.st_size)
    except OSError: t = None
    v = _PRE.get(nome)
    if v and v[1] == t and time.time() - v[0] < 1: return v[2]
    try: ps = ritocco._trova(ritocco.leggi()['preset'], nome); p = ps and ritocco.pulisci(ritocco.sopra(ps, ritocco.BASE)); o = p and (p, hashlib.sha1((nome + json.dumps(p, sort_keys=True)).encode()).hexdigest()[:10])
    except Exception as e: _log_una(f'animazione, preset {nome!r}: {type(e).__name__}: {e}'); o = None
    if len(_PRE) > 50: _PRE.clear()
    _PRE[nome] = (time.time(), t, o); return o


def posa(a, f, W, H):
    """dove sta un pezzo in una tela W x H -> (scala, larghezza, altezza, x, y, gradi): prima di girarlo, attorno al centro della tela"""
    b, _, dx, dy, an = _smonta(f); m = a['file'][b]; s = scala(a, m) * W / max(1, tela(a)[0]); rw, rh = max(1, round(m['w'] * s)), max(1, round(m['h'] * s)); mm = risoluzione(a) * W / max(1, tela(a)[0]) / 25.4
    return s, rw, rh, (W - rw) // 2 + dx * mm, (H - rh) // 2 + dy * mm, an


def matrice(a, f, W, H, w, h):
    """i pixel del file (w x h) -> i pixel della tela: la stessa strada di componi, per chi disegna sul fotogramma"""
    b, _, dx, dy, an = _smonta(f); _, rw, rh, x, y, _ = posa(a, b, W, H); mm = risoluzione(a) * W / max(1, tela(a)[0]) / 25.4; c, z = math.cos(math.radians(an)), math.sin(math.radians(an)); cx, cy = (W - 1) / 2, (H - 1) / 2
    A = np.float64([[rw / w, 0, x + (rw / w - 1) / 2], [0, rh / h, y + (rh / h - 1) / 2], [0, 0, 1]])
    return np.float64([[c, -z, cx - c * cx + z * cy + dx * mm], [z, c, cy - z * cx - c * cy + dy * mm], [0, 0, 1]]) @ A


def _contorno_di(d, a, f):
    """il contorno di un pezzo, com'e' sul disco: quello a mano, o quello calcolato. None = non c'e' (ancora)"""
    b, h = _smonta(f)[:2]; m = a['file'][b]
    p = _mano(d, b, h) if _a_mano(d, b, h) else _fp(d, b, 'matte') if m.get('mf') is not None else ''
    return cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_GRAYSCALE) if p and os.path.exists(p) else None


_FOGLIO = {}; _FOGLIO_L = threading.Lock()                                       # l'ultima passata intera decodificata, per chi si gira a mano: un minuto senza usarla e si lascia


def _foglio_tenuto(d, a, g):
    """_foglio_bgr, ma la stessa passata chiesta di seguito si decodifica una volta"""
    try: t = os.stat(_fg(d, g))
    except OSError: return None
    k = (_fg(d, g), t.st_mtime_ns, t.st_size)
    with _FOGLIO_L:
        if _FOGLIO.get('k') != k: _FOGLIO.clear(); _FOGLIO.update(k=k, bgr=_foglio_bgr(d, a, g))
        im = _FOGLIO['bgr']; _FOGLIO['t'] = time.time()
        if im is not None and not _FOGLIO.get('via'): _FOGLIO['via'] = True; _lascia_dopo(60)
    return im


def _lascia_dopo(s):
    def via():
        with _FOGLIO_L:
            if not _FOGLIO: return
            q = _FOGLIO['t'] + 60 - time.time()
            if q <= 0: _FOGLIO.clear()
        if q > 0: _lascia_dopo(q + .1)
    t = threading.Timer(s, via); t.daemon = True; t.start()


def _dal_foglio(d, a, b):
    """(5.34) una cella girata si riprende dalla passata intera, non dal suo ritaglio (che e' gia' stato ricampionato una volta): il pezzo di foglio che la contiene, e la matrice dai suoi
    pixel a quelli della cella -> (BGR, matrice), o None: non e' una cella, il foglio non c'e' piu', o la cella esce dal foglio (li' il ritaglio ha il colore del coperchio)"""
    m = a['file'][b]; F = a['fogli'].get(str(m.get('g')))
    if not F or not m.get('q') or m.get('gn') != F['griglia']['c'] * F['griglia']['r']: return None
    k = F['dpi'] / 25.4; T = np.float64([[k, 0, -.5], [0, k, -.5], [0, 0, 1]]) @ _piano(m, _misura_di(m, F)); w, h = m['w'], m['h']
    p = np.float64([[0, 0, 1], [w - 1, 0, 1], [0, h - 1, 1], [w - 1, h - 1, 1]]) @ T.T; p = p[:, :2] / p[:, 2:]; x0, y0 = np.floor(p.min(0)).astype(int); x1, y1 = np.ceil(p.max(0)).astype(int) + 1
    if x0 < 0 or y0 < 0 or x1 > F['w'] or y1 > F['h']: return None
    P = _foglio_tenuto(d, a, m['g'])
    if P is None: return None
    x0, y0 = max(0, x0 - 16), max(0, y0 - 16); return np.ascontiguousarray(P[y0:y1 + 16, x0:x1 + 16]), np.linalg.inv(np.float64([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]]) @ T)


def componi(nome, a, f, W, H):
    """un fotogramma pronto: RGBA W x H, trasparenza diritta. Misura vera, centrato (e spostato o girato, se lo e'), scontornato se lo
    scontorno e' acceso, col preset dell'animazione. Dove e' trasparente il colore e' zero; il bordo morbido ha il colore dell'oggetto, non
    quello del coperchio. f = un file o un pezzo. La scansione si ricampiona una volta sola, anche girata (una cella: dal suo foglio, _dal_foglio)"""
    d = _dir(nome); b = _smonta(f)[0]; m = a['file'][b]; TW, TH = tela(a); z = scala(a, m) * W / max(1, TW)
    _troppo(W, H); _troppo(m['w'] * z, m['h'] * z)
    bgr = _bgr(_fp(d, b)); h, w = bgr.shape[:2]; _troppo(w * z, h * z); alfa = _contorno_di(d, a, f) if a['taglio'] else None; pre = _preset(a.get('preset'))
    grigia = lambda im: cv2.cvtColor(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR) if a['bn'] and not pre else im
    bgr = grigia(bgr)
    s = scala(a, m) * W / TW; rw, rh = max(1, round(w * s)), max(1, round(h * s)); _, _, _, x, y, an = posa(a, f, W, H); intero = None
    if alfa is not None and alfa.shape != (h, w) and (an or (rw, rh) == (w, h)): alfa = cv2.resize(alfa, (w, h), interpolation=cv2.INTER_LINEAR)
    if an:
        # girato: un passaggio solo, dalla scansione alla tela. Rimpicciolendo si toglie prima il dettaglio che non ci sta (non e' un ricampionamento)
        M = matrice(a, f, W, H, w, h); sc = s; k = np.ones((h, w), np.float32) if alfa is None else alfa.astype(np.float32) / 255; foglio = _dal_foglio(d, a, b) if (h, w) == (m['h'], m['w']) else None
        if foglio:                                                                       # una cella: dal foglio alla tela, e il contorno (o il bordo) della cella sopra quel pezzo di foglio
            bgr, C = grigia(foglio[0]), foglio[1]; M = M @ C; sc = math.sqrt(abs(np.linalg.det(M[:2, :2]))); k = cv2.warpPerspective(k, np.linalg.inv(C), bgr.shape[1::-1], flags=cv2.INTER_LINEAR, borderValue=0)
        sg = .45 * math.sqrt(max(0, 1 / sc ** 2 - 1)) if sc < 1 else 0; pieno = lambda im: np.dstack([im * k[..., None], k])
        p = pieno(bgr) if sg <= .3 else pieno(cv2.GaussianBlur(bgr, (0, 0), sg)) if alfa is None else cv2.GaussianBlur(pieno(bgr), (0, 0), sg)
        p = (cv2.warpPerspective if foglio else cv2.warpAffine)(p.astype(np.float32), M if foglio else M[:2], (W, H), flags=cv2.INTER_LANCZOS4 if foglio else cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        q = p[..., 3].clip(0, 1); r = np.maximum(p[..., 3], 1e-3) if foglio else np.maximum(q, 1e-3)              # dal foglio, con la stessa interpolazione delle celle dritte: al bordo sale appena sopra 1, e si divide per quello che e'
        bgr = (p[..., :3] / r[..., None] + .5).clip(0, 255).astype(np.uint8); alfa = (q * 255 + .5).astype(np.uint8); rw, rh, x, y = W, H, 0, 0
    elif (rw, rh) != (w, h):
        come = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
        if alfa is None: bgr = cv2.resize(bgr, (rw, rh), interpolation=come)
        else:
            if alfa.shape != (h, w): alfa = cv2.resize(alfa, (w, h), interpolation=cv2.INTER_LINEAR)
            if pre: intero = cv2.resize(bgr, (rw, rh), interpolation=come)
            k = alfa.astype(np.float32)[..., None] / 255; p = cv2.resize(bgr * k, (rw, rh), interpolation=come); q = cv2.resize(k, (rw, rh), interpolation=come).clip(0, 1)
            alfa = (q * 255 + .5).astype(np.uint8); bgr = (p / np.maximum(q, 1e-3)[..., None] + .5).clip(0, 255).astype(np.uint8)
    if pre:
        if not bgr.flags.writeable: bgr = bgr.copy()
        if intero is not None: bgr[alfa == 0] = intero[alfa == 0]                        # nitidezza e polvere guardano anche accanto al bordo: niente nero
        bgr = _core().rest_su(bgr, np.full(bgr.shape[:2], 255, np.uint8) if alfa is None else alfa, m['dpi'] * s, pre[0], a['bn'], min(1., s))
    out = np.zeros((H, W, 4), np.uint8); x, y = int(round(x)), int(round(y))
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + rw), min(H, y + rh)
    if x1 <= x0 or y1 <= y0: return out                                                  # spostato tutto fuori
    z = out[y0:y1, x0:x1]; t = (slice(y0 - y, y1 - y), slice(x0 - x, x1 - x))
    z[..., :3] = bgr[t][..., ::-1]; z[..., 3] = 255 if alfa is None else alfa[t]
    out[out[..., 3] == 0] = 0
    return out


def impronta(a, f):
    """cambia quando il fotogramma si vedrebbe diverso (non con lo sfondo: quello lo mette la finestra)"""
    b, h = _smonta(f)[:2]; m = a['file'][b]; taglio = a['taglio'] and (bool(h) or m.get('mf') is not None); pre = _preset(a.get('preset'))
    return hashlib.sha1(f"{a['creata']}|{f}|{tela(a)}|{scala(a, m):.6f}|{taglio and (-h or m.get('mr', 0))}|{a['bn']}{'|' + pre[1] if pre else ''}".encode()).hexdigest()[:12]


_PEZZI = OrderedDict(); _PEZZI_L = threading.Lock(); PEZZI_MAX = 160 << 20
_FAI = threading.Semaphore(2)                                                    # due composizioni alla volta: la memoria non si riempie


def immagine(nome, f, largo, intera=False): return immagine_r(nome, f, largo, intera)[0]


def immagine_r(nome, f, largo, intera=False):
    """il fotogramma per la finestra: WebP trasparente, largo quanto serve (a scatti di 60 px) -> (byte, l'impronta di quello che c'e' dentro).
    intera: senza scontorno, per ritoccarlo"""
    b = _smonta(f)[0]; a = _leggi(nome)
    if b not in a['file']: raise Errore('This frame is no longer there.')
    R = impronta(a, f)
    if intera: a['taglio'] = False
    TW, TH = tela(a); W = max(2, min(TW, math.ceil(max(40, largo) / 60) * 60)); H = max(2, round(TH * W / TW)); r = impronta(a, f); k = (r, W); mini = W <= 240
    with _PEZZI_L:
        if k in _PEZZI: _PEZZI.move_to_end(k); return _PEZZI[k], R
    t = os.path.join(_dir(nome), 'thumbs', f'{f}_{r}_{W}.webp')
    if mini and os.path.exists(t):
        with open(t, 'rb') as fh: b = fh.read()
    else:
        with _FAI: q = componi(nome, a, f, W, H)
        _dir(nome)                                               # rinominata proprio adesso: il contorno poteva gia' non esserci. Questa non si tiene (server.anim_immagine la richiede col nome nuovo)
        ok, buf = cv2.imencode('.webp', cv2.cvtColor(q, cv2.COLOR_RGBA2BGRA), [cv2.IMWRITE_WEBP_QUALITY, 92]); b = buf.tobytes()
        if mini:
            try:
                os.makedirs(os.path.dirname(t), exist_ok=True); upath.scrivi(t, b)
                for x in os.listdir(os.path.dirname(t)):                    # le miniature di com'era prima
                    if x.startswith(f + '_') and r not in x:
                        try: os.remove(os.path.join(os.path.dirname(t), x))
                        except OSError: pass
            except OSError: pass
    with _PEZZI_L:
        _PEZZI[k] = b
        while sum(map(len, _PEZZI.values())) > PEZZI_MAX and len(_PEZZI) > 1: _PEZZI.popitem(last=False)
    return b, R


# ---------------------------------------------------------------- lo stato per la finestra
def _fatto(a, m):
    """il contorno che c'e' e' quello delle scelte di adesso (tipo e forza)?"""
    return m.get('mf') == 'own' or m.get('mf') == a['forza'] and m.get('mt', TIPI[0]) == a['tipo']


def _da_fare(a, f):
    """il contorno di questo pezzo e' da calcolare (o da rifare con le scelte di adesso)? Uno a mano no"""
    b, h = _smonta(f)[:2]; m = a['file'][b]; return bool(a['taglio'] and not h and not _fatto(a, m) and (m.get('no'), m.get('nt', TIPI[0])) != (a['forza'], a['tipo']))


_REV = [int(time.time() * 1000)]                                                 # ogni stato ha un numero che cresce (anche dopo un riavvio): la finestra scarta i vecchi


def stato(nome):
    with _L: a = _leggi(nome); p = _passi(nome); _REV[0] += 1; rev = _REV[0]
    w, h = tela(a); motore = matte_ok(); d = _dir(nome); V_ = {pezzo(x): x['f'] for x in a['frames']}; guarda = {pezzo(x) for x in a['frames'] if x.get('w')}; usati = set(V_.values())
    F = {}; pw, ph = piena(a)
    for v, f in V_.items():
        m = a['file'][f]; mano = _a_mano(d, f, _smonta(v)[1]); auto = 'no' if (m.get('no'), m.get('nt', TIPI[0])) == (a['forza'], a['tipo']) else 'wait' if motore else 'no'
        F[v] = {'r': impronta(a, v), 'da': m.get('da', ''), 'dpi': m['dpi'], 'piccolo': _piccolo(a, f), **({'cella': True} if m.get('g') else {}), 'm': '' if not a['taglio'] else 'ok' if mano and v in guarda else 'own' if mano or m.get('mf') == 'own' else 'ok' if _fatto(a, m) else auto,
                'sicuro': v not in guarda if mano else m.get('sicuro', True), 'nota': m.get('nota', ''), 'mano': mano, 'rp': not mano and bool(m.get('rp')), 'mosso': any(_smonta(v)[2:])}
        if m.get('g'): F[v].update(g=m['g'], gd=(a['fogli'].get(str(m['g'])) or m)['dpi'])                                 # (5.34) di quale foglio e', e a quanti dpi e' stato scansionato
    libero = [f for f in usati if not a['px'] or not a['file'][f].get('c')]                      # quelli che riempiono il campo non sono mai fuori
    fuori = sum(1 for f in libero if a['file'][f]['w'] / a['file'][f]['dpi'] > a['tw'] + .02 or a['file'][f]['h'] / a['file'][f]['dpi'] > a['th'] + .02)
    q = [a['file'][f] for f in libero]; V = vetro(); fr = [{'k': x['k'], 'f': pezzo(x), 't': x['t'], **({'s': x['s']} if 's' in x else {}), **({'a': x['a']} if x.get('a') else {})} for x in a['frames']]
    stretta = bool(q) and (abs(max(m['w'] / m['dpi'] for m in q) - a['tw']) > .02 or abs(max(m['h'] / m['dpi'] for m in q) - a['th']) > .02)
    vv = _vetro_info(nome, a)
    return {'nome': nome, 'rev': rev, 'w': w, 'h': h, 'pw': pw, 'ph': ph, 'dpi': risoluzione(a), 'piccoli': sum(1 for x in fr if F[x['f']]['piccolo']), **{k: a[k] for k in ('tw', 'th', 'px', 'fps', 'ciclo', 'taglio', 'tipo', 'forza', 'sfondo', 'bn', 'esp')}, 'frames': fr, 'file': F, 'motore': motore,
            'preset': a['preset'] if _preset(a['preset']) else '', 'mancano': len({V_[v] for v in F if F[v]['m'] == 'wait'}), 'fuori': fuori, 'adatta': stretta, 'indietro': p['u'][-1]['cosa'] if p['u'] else '', 'avanti': p['r'][-1]['cosa'] if p['r'] else '',
            'export': _esportati(a), 'vetro': V, 'campo': campo_di(a, V) if a['px'] else [0, 0, *V], 'griglia': a['griglia'] and {k: v for k, v in a['griglia'].items() if k != 'prima'}, 'gv': vv[1] if vv else '', 'gmm': vv[2] if vv else None, 'cerca': _da_guardare(a, vv) and _ATTESE.get(d) != (vv[1], None), 'px0': _px_vetro(), 'solo_file': solo_file(a)}


def _esportati(a):
    d = LY.path(_core().OUT, 'export')
    return [x for x in a['export'] if isinstance(x, dict) and x.get('file') and os.path.exists(os.path.join(d, x['file']))]


def elenco():
    """le schede della colonna: tutte, dalla cambiata per ultima. Una rovinata si salta (il registro lo dice)"""
    o = []
    for n in _nomi():
        try: a = _leggi(n); t = os.path.getmtime(os.path.join(_dir(n), 'anim.json')); (w, h), S = tela(a), sequenza(a)
        except Exception as e: _log_una(f'animazione {n}: saltata ({type(e).__name__}: {e})'); continue
        o.append({'nome': n, 'n': len(a['frames']), 't': t, 'w': w, 'h': h, 'fps': a['fps'], 'sfondo': a['sfondo'], 'secondi': sum(x['t'] for x in S) / a['fps'], 'export': _esportati(a)[:12],
                  'giro': [[pezzo(x), x['t'], impronta(a, pezzo(x))] for x in S[:60]]})            # quelli che si muovono sotto il mouse
    return sorted(o, key=lambda x: -x['t'])


def pulisci():
    """all'avvio: i provvisori di una scrittura interrotta; i file nominati tornano al loro posto"""
    try:
        import animout
        n = animout.pulisci(LY.path(_core().OUT, 'export'))
        if n: _log(f'animazione: tolte {n} esportazioni interrotte')
    except Exception as e: _log(f'animazione, esportazioni interrotte: {e}')
    for n in _nomi():
        try:
            d = _dir(n)
            for k in ('', *SUE): upath.pulisci(os.path.join(d, k))
            with _L: _posto(d, _leggi(n))
        except Exception as e: _log_una(f'animazione {n}: saltata ({type(e).__name__}: {e})')


# ---------------------------------------------------------------- i contorni, in sottofondo (animatte.py)
_TAGLIA = threading.Event(); _TAGLIO = threading.Lock()
VISTA = ['']                                                                     # l'animazione aperta passa davanti


def matte_ok(): return importlib.util.find_spec('animatte') is not None


def contorno(nome, f, forza, tipo=TIPI[0]):
    """il contorno di un file: calcolato, scritto accanto. La scansione non si tocca"""
    with _TAGLIO: _contorno(nome, f, forza, tipo)


def calcola(d, a, f, forza, tipo):
    """il contorno di un file, fatto adesso -> (alfa, info). Quelli gia' fatti si tengono da parte: tornare a un tipo di prima e' subito"""
    import animatte
    da = os.path.join(d, 'thumbs', f'm_{f}_{tipo}_{int(forza)}.png'); dpi = a['file'][f]['dpi']
    try:
        with Image.open(da) as im: nota = json.loads(im.text['scn']); al = np.array(im.convert('L'))
        if isinstance(nota, dict): return al, nota
    except Exception: pass
    bgr = _bgr(_fp(d, f))
    if dpi > 300: s = 300 / dpi; bgr = cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA); dpi = 300.0            # oltre i 300 dell'animazione non serve
    else: bgr = bgr.copy()                                                       # il motore puo' scriverci sopra
    al, info = animatte.sagoma(bgr, dpi, forza=forza) if tipo == TIPI[0] else animatte.sagoma_stampe(bgr, dpi, tipo, forza=forza, lucchetto=_core()._CUT_HERE_LOCK)
    if al.shape != bgr.shape[:2] or al.dtype != np.uint8: raise ValueError(f'sagoma: {al.shape} {al.dtype}')
    info = {'sicuro': bool(info.get('sicuro', True)), 'nota': str(info.get('nota') or '')[:200], 'rp': tipo != TIPI[0] and info['riuscite'] < max(1, info['stampe'])}
    try:
        t = PngImagePlugin.PngInfo(); t.add_text('scn', json.dumps(info)); b = io.BytesIO(); Image.fromarray(al).save(b, 'PNG', compress_level=3, pnginfo=t); os.makedirs(os.path.dirname(da), exist_ok=True); upath.scrivi(da, b.getvalue())
        q = sorted((x for x in os.scandir(os.path.dirname(da)) if x.name.startswith(f'm_{f}_')), key=lambda x: -x.stat().st_mtime)
        for x in q[len(TIPI) + 2:]: os.remove(x.path)
    except OSError: pass
    return al, info


def _contorno(nome, f, forza, tipo=TIPI[0]):
    a = _leggi(nome); d = _dir(nome)
    if f not in a['file'] or _fatto(dict(a, forza=forza, tipo=tipo), a['file'][f]): return                 # nel frattempo l'ha fatto l'altro filo
    try:
        al, info = calcola(d, a, f, forza, tipo)
        ok, buf = cv2.imencode('.png', al, [cv2.IMWRITE_PNG_COMPRESSION, 3])
    except Exception:
        _log(f'animazione {nome}, contorno di {f}: ' + traceback.format_exc()[-400:]); buf = None; info = {}
    with _L:
        a = _leggi(nome)
        if f not in a['file']: return
        if buf is None: a['file'][f].update(no=forza, nt=tipo)
        else:
            k = os.path.join(d, 'matte'); usato = any(x['f'] == f for x in a['frames']); os.makedirs(k, exist_ok=True)
            upath.scrivi(os.path.join(k, f + '.png') if usato else os.path.join(d, 'removed', 'matte_' + f + '.png'), buf.tobytes())
            [a['file'][f].pop(x, None) for x in ('no', 'nt', 'rp', 'mt')]; a['file'][f].update(mf=forza, **({'mt': tipo} if tipo != TIPI[0] else {}), **({'rp': True} if info.get('rp') else {}), mr=a['file'][f].get('mr', 0) + 1, sicuro=bool(info.get('sicuro', True)), nota=str(info.get('nota') or '')[:200])
        _salva(nome, a)
    AVVISA[0](nome)


_SALTA = {}                                                                      # animazione -> fino a quando si lascia stare: un errore non ferma le altre


def _prossimo():
    for n in ([VISTA[0]] if VISTA[0] else []) + [x for x in _nomi() if x != VISTA[0]]:
        if _SALTA.get(n, 0) > time.time(): continue
        if ESPORTA['fase'] == 'write' and ESPORTA['nome'] == n: continue           # (5.34) si sta scrivendo il file: un contorno rifatto adesso (tipo cambiato intanto) finirebbe a meta' animazione
        try: a = _leggi(n)
        except Exception: continue
        for x in a['frames']:
            if _da_fare(a, pezzo(x)): return n, x['f'], a['forza'], a['tipo']
    return None


def ciclo_contorni():
    """il filo che li fa, uno alla volta, quando lo scanner e' fermo"""
    while True:
        _TAGLIA.wait(20); _TAGLIA.clear()
        while matte_ok():
            if OCCUPATO[0](): time.sleep(1); continue
            p = None
            try:
                p = _prossimo()
                if not p: break
                contorno(*p)
            except Exception as e:
                if not isinstance(e, Errore): _log('animazione, contorni: ' + traceback.format_exc()[-300:])
                if p is None: time.sleep(5); break
                _SALTA[p[0]] = time.time() + 60


# ---------------------------------------------------------------- esportare (animout.py)
#  fmts = i formati chiesti, q = quale si sta scrivendo, fatti = i file gia' finiti di questo giro
ESPORTA = {'nome': '', 'fase': '', 'i': 0, 'n': 0, 'msg': '', 'ok': None, 'file': '', 'fmt': '', 'fmts': [], 'q': 0, 'fatti': []}
_FERMA = threading.Event()


_FORMATI = [None]                                                                # None = non si sa ancora


def formati():
    """quello gia' saputo, subito: la prima volta animout puo' dover provare ffmpeg, e la finestra non deve aspettare"""
    return _FORMATI[0]


def cerca_formati():
    """all'avvio, in sottofondo"""
    try:
        import animout
        _FORMATI[0] = list(animout.formati())
    except ImportError: _FORMATI[0] = []
    except Exception: _log('animazione, formati: ' + traceback.format_exc()[-300:]); _FORMATI[0] = []
    return _FORMATI[0]


def sequenza(a):
    """le voci nell'ordine in cui si vedono. Avanti e indietro: il primo e l'ultimo una volta sola, cosi' il giro non inciampa"""
    F = a['frames']; return F + F[-2:0:-1] if a['ciclo'] == 'pingpong' else list(F)


class _Pronti:
    """I fotogrammi composti per l'uscita. Un filo prepara i prossimi mentre animout scrive quello di adesso; quelli gia' fatti si tengono finche' ci
    stanno (la GIF fa due giri, i formati sono piu' d'uno). Quando non ci sta piu' niente esce l'ULTIMO usato, non il primo: in un giro e' quello che
    servira' piu' tardi. giro = i pezzi nell'ordine in cui verranno chiesti"""
    AVANTI = 2

    def __init__(s, a, nome, W, H):
        s.a, s.nome, s.W, s.H = a, nome, W, H; s.fatti = OrderedDict(); s.L = threading.Condition(); s.giro = []; s.i = 0; s.via = False; s.fa = set()
        s.quanti = max(1, (320 << 20) // max(1, W * H * 4)); s.avanti = s.AVANTI if W * H <= 24_000_000 else 0             # un A3 a 600 dpi: uno alla volta
        if s.avanti: threading.Thread(target=s.filo, daemon=True).start()

    def nuovo(s, giro):
        with s.L: s.giro, s.i = giro, 0; s.L.notify_all()

    def chiudi(s):
        with s.L: s.via = True; s.fatti.clear(); s.L.notify_all()

    def servono(s): return [f for f in dict.fromkeys(s.giro[(s.i + k) % len(s.giro)] for k in range(min(s.avanti + 1, len(s.giro))))] if s.giro else []

    def metti(s, f, im):
        s.fa.discard(f); q = s.servono()
        while len(s.fatti) >= s.quanti + s.avanti:
            x = next((k for k in reversed(s.fatti) if k not in q), None)
            if x is None: break
            del s.fatti[x]
        if im is not None: s.fatti[f] = im
        s.L.notify_all()

    def filo(s):
        while True:
            with s.L:
                while not s.via and (f := next((x for x in s.servono() if x not in s.fatti and x not in s.fa), None)) is None: s.L.wait()
                if s.via: return
                s.fa.add(f)
            try: im = componi(s.nome, s.a, f, s.W, s.H)
            except BaseException: im = None                                      # lo rifa' chi lo chiede: l'errore arriva a lui
            with s.L:
                s.metti(f, im)
                if im is None: return

    def leggi(s, i, f):
        with s.L:
            s.i = i; s.L.notify_all()
            while f in s.fa: s.L.wait()
            if f in s.fatti: s.fatti.move_to_end(f); return s.fatti[f].copy()
            s.fa.add(f)
        try: im = componi(s.nome, s.a, f, s.W, s.H)
        except BaseException:
            with s.L: s.metti(f, None)
            raise
        with s.L: s.metti(f, im)
        return im.copy()


def esporta(nome, avvisa=lambda: None):
    """nel filo di chi chiama. Prima finisce i contorni che mancano, poi scrive un formato dopo l'altro, un fotogramma alla volta -> i file"""
    import animout
    a = _leggi(nome); e = a['esp']; W, H = misura(a, e['lato']); d = LY.path(_core().OUT, 'export'); os.makedirs(d, exist_ok=True); fatti = []
    if not a['frames']: raise Errore('There are no frames to export.')
    def passo(fase, i, n): ESPORTA.update(fase=fase, i=int(i), n=int(n)); avvisa()
    def fermo(): return _FERMA.is_set()
    for g in range(3):                                                            # la forza puo' cambiare mentre si aspetta
        da = list(dict.fromkeys(x['f'] for x in a['frames'] if _da_fare(a, pezzo(x)))) if matte_ok() else []
        if not da: break
        for i, f in enumerate(da):
            if fermo(): raise animout.Fermato()
            passo('cut', i, len(da))
            if _da_fare(_leggi(nome), f): contorno(nome, f, a['forza'], a['tipo'])
        b = _leggi(nome); a = dict(b, esp=e, fps=a['fps'], ciclo=a['ciclo'], sfondo=a['sfondo'])             # le scelte sono quelle di quando si e' premuto EXPORT
        W, H = misura(a, e['lato'])
    S = sequenza(a); base = os.path.join(d, e['nome'] or nome)
    pronti = _Pronti(a, nome, W, H)
    try: return _scrivi_formati(nome, a, e, S, base, pronti, passo, fermo, fatti)
    finally: pronti.chiudi()


def _scrivi_formati(nome, a, e, S, base, pronti, passo, fermo, fatti):
    import animout
    for q, fmt in enumerate(e['fmts']):
        if fermo(): raise animout.Fermato()
        giri = 2 if fmt == 'gif' else 1; c = {'g': 0, 'i': 0}; T = S * (e['ripeti'] if fmt in VIDEO else 1); ESPORTA.update(fmt=fmt, q=q, i=0)
        def avanti(i, n, c=c, giri=giri):                                     # il conto non torna mai indietro, nemmeno al secondo giro della GIF
            if i < c['i']: c['g'] = min(c['g'] + 1, giri - 1)
            c['i'] = i; passo('write', max(ESPORTA['i'], min(giri * n, c['g'] * n + i)), giri * n)
        passo('write', 0, giri * len(T))
        P = [pezzo(x) for x in T]; pronti.nuovo(P)
        r = animout.esporta(fmt, [(lambda i=i, f=f: pronti.leggi(i, f), x['t']) for i, (f, x) in enumerate(zip(P, T))], base, a['fps'], loop=1 if a['ciclo'] == 'once' else 0,
                            sfondo=tuple(a['sfondo']) if a['sfondo'] else None, colori=e['colori'], dither=e['dither'], avanzamento=avanti, fermo=fermo)
        v = {'file': os.path.basename(os.path.normpath(r['file'])), 'fmt': fmt, **{k: r[k] for k in ('bytes', 'w', 'h', 'fotogrammi', 'secondi')}, 'nota': r.get('nota') or '', 'quando': time.strftime('%Y-%m-%dT%H:%M:%S')}
        def segna(a, v=v): a['export'] = [v] + [x for x in a['export'] if x.get('file') != v['file']][:49]
        _cambia(nome, segna); fatti.append(v); ESPORTA['fatti'] = list(fatti)
        _log(f'animazione {nome}: {v["file"]} · {v["fotogrammi"]} fotogrammi · {v["w"]}x{v["h"]} · {v["bytes"]} byte')
    return fatti


_STIME = OrderedDict(); _STIMA_L = threading.Lock()


def stima(nome):
    """quanto peseranno i file, circa: si scrive DAVVERO un fotogramma in ogni formato scelto, in una cartella provvisoria, e si moltiplica -> {formato: byte}"""
    import animout, tempfile
    a = _leggi(nome); e = a['esp']; o = {}
    if not a['frames'] or ESPORTA['fase']: return o
    W, H = misura(a, e['lato']); S = sequenza(a); f = pezzo(S[len(S) // 2]); voci = len(S); battute = sum(x['t'] for x in S); buoni = {x['id'] for x in formati() or [] if x['ok']}
    with _STIMA_L:
        im = None
        for fmt in e['fmts']:
            if fmt not in buoni: continue
            k = (impronta(a, f), W, H, fmt, str(a['sfondo'])) + ((e['colori'], e['dither']) if fmt == 'gif' else ())
            if k not in _STIME:
                if im is None: im = componi(nome, a, f, W, H)
                try:
                    with tempfile.TemporaryDirectory(prefix='scn_') as t:
                        r = animout.esporta(fmt, [(lambda: im.copy(), 1)], os.path.join(t, 'x'), a['fps'], sfondo=tuple(a['sfondo']) if a['sfondo'] else None, colori=e['colori'], dither=e['dither'], avanzamento=lambda i, n: None, fermo=lambda: False)
                except Exception as x: _log(f'animazione, stima {fmt}: {x}'); continue                       # e' solo una stima: senza, si esporta lo stesso
                _STIME[k] = r['bytes']
                while len(_STIME) > 200: _STIME.popitem(last=False)
            # GIF, APNG e WebP scrivono una volta un fotogramma tenuto fermo; i video e la fila di PNG ogni volta. Nell'MP4 quelli dopo il primo pesano meno
            o[fmt] = int(_STIME[k] * (voci if fmt in ('gif', 'apng', 'webp') else battute * (e['ripeti'] if fmt in VIDEO else 1) * (.4 if fmt == 'mp4' and battute > 1 else 1)))
    return o


def file_esportato(nome, f):
    """il percorso di un file di questa animazione in export; mai altro"""
    if not any(x.get('file') == f for x in _leggi(nome)['export']): raise Errore('This file is no longer there.')
    p = os.path.join(LY.path(_core().OUT, 'export'), os.path.basename(f))
    if not os.path.exists(p): raise Errore('This file is no longer there.')
    return p
