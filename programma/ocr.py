"""SCN - lettura del retro delle stampe (OCR in locale, niente cloud).

Due livelli:
  1. OCR classico (PP-OCRv6 via `rapidocr`, modelli ONNX inclusi nel pacchetto, ~30 MB): timbri, scritte stampate,
     studio fotografico, citta', carta (Agfa/Kodak/Ferrania...), date. Veloce (1-3 s per retro).
     Se e' installato solo il vecchio `rapidocr_onnxruntime` (PP-OCRv4) funziona lo stesso, con risultati peggiori.
  2. Lettura profonda (deep.py): modello visivo locale via llama.cpp per il corsivo a mano. Opzionale, si attiva
     dalle impostazioni; qui viene solo richiamato se disponibile.

La scrittura a mano antica si legge male con qualsiasi OCR classico: la segnalo ("handwriting") e passo al livello 2
quando c'e'; nel catalogo non metto parole inventate."""
import os, re, sys, threading, difflib
import numpy as np
import cv2

VERSION = 2            # versione della lettura: i retro letti con una versione piu' vecchia vengono riletti in background
_ENG = None
_LOCK = threading.Lock()
STATE = {'ok': None, 'error': None, 'engine': None}

BRANDS = ['Agfa Lupex', 'Agfa Brovira', 'Agfa-Gevaert', 'Agfacolor', 'Agfa', 'Gevaert', 'Gevaluxe', 'Ferrania', 'Ferraniacolor',
          'Kodacolor', 'Kodak', 'Velox', 'Ilford', 'Fujicolor', 'Fuji', 'Konica', 'Sakuracolor', 'Sakura', 'Orwo', 'Tensi', 'Mimosa',
          'Bromofoto', 'Durst', 'Cappelli', 'Guilleminot', 'Lumiere', 'Lumière', 'Mignon', 'Vergara', 'Perutz', 'Kodak Royal',
          'Polaroid', 'Leonar', 'Azo', 'Kodabromide', 'Portriga', 'Record Rapid']
STUDIO_KEYS = ('foto', 'fotografia', 'fotografo', 'fotografico', 'studio', 'photo', 'premiata', 'ritratt', 'laboratorio', 'atelier',
               'fotoreporter', 'cine', 'ottica', 'publifoto')
POSTCARD = ('cartolina postale', 'carte postale', 'post card', 'postcard', 'postkarte', 'correspondenz', 'cartolina')
MONTHS = {  # italiano, inglese, tedesco, francese: tutti i modi in cui una data puo' essere scritta su un retro
    1: 'gennaio gen genn january jan januar jänner janvier', 2: 'febbraio feb febb february februar février fevrier',
    3: 'marzo mar march märz marz mars', 4: 'aprile apr april avril', 5: 'maggio mag may mai',
    6: 'giugno giu june jun juni juin', 7: 'luglio lug july jul juli juillet', 8: 'agosto ago august aug augustus août aout',
    9: 'settembre set sett september sep sept septembre', 10: 'ottobre ott october oct oktober okt octobre',
    11: 'novembre nov november', 12: 'dicembre dic december dec dezember dez décembre decembre'}
_MONTH = {w: m for m, ws in MONTHS.items() for w in ws.split()}
LATIN = re.compile(r'[A-Za-zÀ-ÿ0-9]')
NONLATIN = re.compile(r'[Ͱ-ϿЀ-ӿ֐-ۿऀ-෿฀-๿　-鿿가-힯＀-￯]')


def available():
    if STATE['ok'] is None:
        for mod in ('rapidocr', 'rapidocr_onnxruntime'):
            try:
                __import__(mod)
                STATE['ok'] = True; STATE['engine'] = mod; break
            except Exception as e:
                STATE['error'] = f'{type(e).__name__}: {e}'
        else:
            STATE['ok'] = False
    return STATE['ok']


def engine_name():
    if not available(): return 'none'
    return 'PP-OCRv6' if STATE['engine'] == 'rapidocr' else 'PP-OCRv4 (legacy)'


def ensure(log=lambda m: None):
    """Nel pacchetto il motore e' gia' incluso. Se manca (installazione vecchia) lo prende da pip, in background all'avvio."""
    if available(): return True
    import subprocess
    py = sys.executable.replace('pythonw.exe', 'python.exe')
    try:
        # (5.31) versioni fisse, le stesse dei pacchetti Windows/Mac (un ambiente vecchio con Python 3.10/3.11 non le ha: li' com'era)
        want = ['rapidocr==3.10.0', 'onnxruntime==1.32.0', 'opencv-python-headless==5.0.0.93'] if sys.version_info >= (3, 12) else ['rapidocr', 'onnxruntime']
        if sys.platform == 'darwin':              # (5.32) Mac Intel e macOS 13 ne hanno una versione piu' vecchia, gia' messa da SCN.sh: si tiene quella
            import importlib.util
            want = [w for w in want if not (w.startswith('onnxruntime') and importlib.util.find_spec('onnxruntime'))
                    and not (w.startswith('opencv') and importlib.util.find_spec('cv2'))]
        r = subprocess.run([py, '-m', 'pip', 'install', '--disable-pip-version-check', '-q'] + want,
                           capture_output=True, text=True, creationflags=0x08000000 if os.name == 'nt' else 0, timeout=900)
        log('lettura retro: motore OCR installato' if r.returncode == 0 else f'lettura retro: installazione fallita {r.stderr[-300:]}')
    except Exception as e:
        log(f'lettura retro: installazione fallita {e}')
    STATE['ok'] = None
    return available()


def _engine():
    global _ENG
    if _ENG is None:
        if STATE['engine'] == 'rapidocr':
            from rapidocr import RapidOCR
            # det a 1280 px (default 736): le scritte piccole di un retro altrimenti spariscono
            _ENG = RapidOCR(params={'Global.log_level': 'error', 'Det.limit_side_len': 1280, 'Det.limit_type': 'max',
                                    'Global.max_side_len': 4000})
        else:
            from rapidocr_onnxruntime import RapidOCR
            _ENG = RapidOCR()
    return _ENG


def _run(im):
    """-> [dict(t, c, box)] gia' puliti: niente ideogrammi/cirillico (il modello e' multilingue e a volte li inventa)."""
    eng = _engine()
    out = []
    try:
        if STATE['engine'] == 'rapidocr':
            r = eng(im)
            items = zip(r.boxes, r.txts, r.scores) if r.txts else []
        else:
            r, _ = eng(im)
            items = r or []
    except Exception:
        return out
    for box, t, c in items:
        t = NONLATIN.sub('', str(t)).strip(' \t"\'`´‘’“”«»')
        if len(LATIN.findall(t)) < 2: continue
        out.append(dict(t=t, c=float(c), box=np.asarray(box, dtype=float)))
    return out


def _prep(bgr, alpha):
    im = bgr.copy()
    if alpha is not None: im[alpha < 128] = 255                     # fuori dalla stampa: bianco, niente bordi finti
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) if im.ndim == 3 else im
    s = min(1.0, 1800 / max(g.shape))
    if s < 1: g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return cv2.createCLAHE(2.0, (8, 8)).apply(g)                    # matita e timbri sbiaditi


def _score(lines):
    return sum((l['c'] ** 2) * min(len(LATIN.findall(l['t'])), 25) for l in lines if l['c'] >= 0.75)


def _key(t):
    return re.sub(r'[^a-z0-9]', '', t.lower())


def read(bgr, alpha=None, deep=True):
    """-> dict(lines, text, brands, studio, dates, handwriting, conf, rot, v, deep)."""
    if not available(): return None
    g = _prep(bgr, alpha)
    with _LOCK:
        tries = []
        for k in (0, 1):                     # dritto e di lato: il 180 lo gira il classificatore interno del motore
            im = cv2.cvtColor(np.ascontiguousarray(np.rot90(g, k)), cv2.COLOR_GRAY2BGR)
            lines = _run(im); tries.append((_score(lines), k, lines))
        if max(t[0] for t in tries) < 8:      # poco o niente: provo anche capovolto (il classificatore a volte sbaglia)
            for k in (2, 3):
                im = cv2.cvtColor(np.ascontiguousarray(np.rot90(g, k)), cv2.COLOR_GRAY2BGR)
                lines = _run(im); tries.append((_score(lines), k, lines))
    tries.sort(key=lambda x: -x[0])
    best_s, k, res = tries[0]
    # ordine di lettura: dall'alto in basso, poi da sinistra
    res = sorted(res, key=lambda l: (round(l['box'][:, 1].min() / 25), l['box'][:, 0].min()))
    seen, good, weak = set(), [], []
    def dup(kk):
        return kk in seen or any(len(kk) >= 6 and difflib.SequenceMatcher(None, kk, s).ratio() >= 0.85 for s in seen)
    for l in res:
        kk = _key(l['t'])
        if l['c'] >= 0.72 and len(l['t']) >= 2 and not dup(kk):
            seen.add(kk); good.append(l['t'])
        elif l['c'] < 0.65 and len(l['t']) >= 6:
            weak.append(l['t'])
    for s, k2, lines in tries[1:]:           # dagli altri orientamenti solo le righe sicurissime (un timbro di traverso)
        for l in lines:
            kk = _key(l['t'])
            if l['c'] >= 0.9 and len(l['t']) >= 3 and not dup(kk):
                seen.add(kk); good.append(l['t'])
    lines = good
    text = ' · '.join(lines)
    low = text.lower().replace('agfo', 'agfa').replace('agfe', 'agfa')
    brands = []
    for b in BRANDS:
        if _fuzzy_in(b.lower(), low) and not any(b.lower() in x.lower() for x in brands): brands.append(b)
    studio = [t for t in lines if any(s in t.lower() for s in STUDIO_KEYS)
              or re.search(r'\b(via|v\.le|viale|piazza|p\.zza|corso|c\.so|tel|telef|strasse|straße|str\.|rue)\b', t.lower())]
    studio = [s for s in studio if not any(b.lower() in s.lower() for b in brands) and not any(p in s.lower() for p in POSTCARD)]
    dates = _dates(lines)
    # corsivo: righe lette male, o righe "lunghe" con tante minuscole e confidenza media (l'OCR prova a leggerle ma inventa)
    cursive = [t for t in lines if _cursive(t) and not any(s in t.lower() for s in STUDIO_KEYS + POSTCARD)]
    hand = len(weak) >= 2 or (len(weak) >= 1 and len(cursive) >= 1) or len(cursive) >= 3
    if hand:   # "foto" dentro una riga di corsivo letta a caso non e' uno studio
        studio = [t for t in studio if not (_cursive(t) and not re.search(r'[A-Z]{3}', t))]
    out = {'lines': lines, 'text': text, 'brands': brands, 'studio': studio, 'dates': dates,
           'handwriting': hand, 'conf': round(best_s, 1), 'rot': k, 'v': VERSION, 'deep': None, 'cursive': cursive}
    if deep:
        try:
            import deep as _deep
            if _deep.ready():
                d = _deep.read(bgr, alpha, k)       # al modello passo il retro gia' raddrizzato
                if d: out['deep'] = d; _merge_deep(out, d)
        except Exception:
            pass
    return out


def _merge_deep(out, d):
    """Il modello visivo legge il corsivo: completo date e luoghi, e segno che il corsivo e' stato letto."""
    for dt in _dates([d.get('text', '')] + [str(x) for x in d.get('dates', [])]):
        if dt not in out['dates']: out['dates'].append(dt)
    out['dates'] = out['dates'][:4]
    for s in d.get('places', []) or []:
        if s and not any(_key(s) in _key(x) for x in out['studio']): out['studio'].append(s)
    if d.get('text'): out['handwriting'] = False if not d.get('handwritten') else True


def _cursive(t):
    """riga che sembra corsivo letto a caso: lunga, molte minuscole, nessun numero/sigla"""
    return len(t) >= 8 and sum(ch.islower() for ch in t) >= 5 and not re.search(r'\d{2}', t)


def _fuzzy_in(word, text):
    if word in text: return True
    n = len(word)
    if n < 5: return False
    toks = re.findall(r'[a-zà-ü]+', text)
    for i, tok in enumerate(toks):
        for cand in (tok, tok + (toks[i + 1] if i + 1 < len(toks) else '')):
            if abs(len(cand) - n) <= 1 and difflib.SequenceMatcher(None, cand, word).ratio() >= 0.8: return True
    return False


def _year(y):
    yy = int(y) if len(y) == 4 else (1900 + int(y) if int(y) > 30 else 2000 + int(y))
    return yy if 1850 <= yy <= 2035 else None


def _dates(lines):
    full, partial, years = [], [], []
    for t in lines:
        t = str(t); tl = t.lower()
        # 24.6.59  11/8/71  -8.GEN1943  14 BEN 1954 (B al posto di G)  12-4-88  3 agosto 1932  12 Juli 61
        for m in re.finditer(r'(?<!\d)(\d{1,2})\s*[-./\s]\s*(\d{1,2}|[a-zäöüéè]{3,9})\.?\s*[-./\s]?\s*(\d{4}|\d{2})(?!\d)', tl):
            d, mo, y = m.group(1), m.group(2), m.group(3)
            if mo.isdigit(): mo = int(mo)
            else:
                mo = _MONTH.get(mo) or _MONTH.get(mo.replace('ben', 'gen').replace('6en', 'gen'))
                if not mo:
                    cand = difflib.get_close_matches(m.group(2), list(_MONTH), n=1, cutoff=0.75)
                    mo = _MONTH.get(cand[0]) if cand else None
            yy = _year(y) if y else None
            if mo and 1 <= int(d) <= 31 and 1 <= mo <= 12 and yy: full.append(f'{int(d):02d}/{mo:02d}/{yy}')
        for w, mo in _MONTH.items():                       # luglio 1958, Natale non conta
            if len(w) < 3: continue
            mm = re.search(r'\b' + re.escape(w) + r'\b\.?\s*(\d{4}|\d{2})\b', tl)
            if mm:
                yy = _year(mm.group(1))
                if yy: partial.append(f'{mo:02d}/{yy}')
        for m in re.finditer(r'(?<![\d.])(18[5-9]\d|19\d\d|20[0-3]\d)(?![\d.])', t):
            years.append(m.group(1))
    out = list(dict.fromkeys(full))
    for p in partial:
        if not any(o.endswith(p) for o in out): out.append(p)
    for y in years:
        if not any(o.endswith(y) for o in out): out.append(y)
    return out[:4]


def summary(r):
    """Una riga leggibile per la scheda nell'app e per il catalogo."""
    if not r: return ''
    parts = []
    d = r.get('deep') or {}
    if d.get('text'):
        t = re.sub(r'[ \t]*\[\?\][ \t]*', ' ', d['text'])
        t = ' | '.join(l.strip() for l in t.split('\n') if l.strip())
        if re.sub(r'[\W_]', '', t): parts.append(t[:120])
    skip = {t for t in r['lines'] if _cursive(t) and t not in r['studio']} if r['handwriting'] else set()   # corsivo letto a caso: non lo mostro
    clean = [t for t in r['lines'] if t not in skip]
    if r['studio']:
        rest = [t for t in clean if t not in r['studio'] and not any(_fuzzy_in(b.lower(), t.lower()) for b in r['brands'])
                and not re.fullmatch(r'[\d\s.\-/]{1,6}', t)]
        parts.append(' '.join((r['studio'] + rest)[:5]))
    if r['brands']: parts.append('paper: ' + ', '.join(r['brands'][:2]))
    if r['dates']: parts.append('date: ' + ', '.join(r['dates'][:2]))
    if not parts and clean: parts.append(' · '.join(clean[:3]))
    if r['handwriting'] and not d.get('text'): parts.append('handwriting (not read)')
    return ' · '.join(parts)[:220]


def meta(r, front=None):
    """Il JSON che finisce dentro il PNG (chiave 'SCN') e da cui si rifa' il catalogo."""
    d = r.get('deep') or {}
    return {'front': front, 'text': r['text'], 'studio': r['studio'], 'paper': r['brands'], 'dates': r['dates'],
            'handwriting': r['handwriting'], 'v': r.get('v', VERSION), 'rot': r.get('rot', 0),
            'deep': {'text': d.get('text', ''), 'lang': d.get('lang', ''), 'names': d.get('names', []), 'places': d.get('places', []),
                     'model': d.get('model', ''), 'v': d.get('v', 1), 'secs': d.get('secs')} if d else None}
