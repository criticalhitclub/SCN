"""LOG. Filtri sull'intero registro e pagine da 250 righe per la finestra."""
import csv
import os
import re
import threading

import core
import iptc
import layout as LY

PAGINA = 250
_ID = re.compile(r'^(CS_\d{4,}|R\d{4}_\d{2,3})(?!\d)')
_CAMPI = ('q', 'side', 'label', 'person', 'place', 'date', 'event', 'source', 'inventory', 'ocr')


def _firma():
    def stato(p):
        try:
            s = os.stat(p)
            return s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
        except OSError:
            return None

    return core.OUT, tuple(stato(p) for p in (
        core.REGISTRO, core.REGISTRO_ATTESA, core.DIR_PRONTE, core.DIR_PELLICOLA,
        core.NOMI_FILE, LY.path(core.OUT, 'iptc'), LY.path(core.OUT, 'people_index'),
        core.CATALOGO, core.CATALOGO_RETRO))


def _catalogo(percorso):
    try:
        with open(percorso, encoding='utf-8-sig', errors='replace', newline='') as f:
            yield from csv.DictReader(f, delimiter=';')
    except FileNotFoundError:
        return


def _persone(testo):
    # Solo i nomi già attribuiti in PEOPLE. Non avvia il riconoscimento.
    if not os.path.isfile(LY.path(core.OUT, 'people_index')):
        return set()
    import volti
    with volti._LOCK:
        ix = volti._load()
    gruppi = {k for k, g in ix['gruppi'].items() if testo in g.get('nome', '').casefold()}
    return {f['foto'] for f in ix['facce'].values() if not f.get('no') and f.get('g') in gruppi}


def _filtro(campi):
    """I cataloghi servono solo per luogo e OCR. Del testo lungo teniamo solo gli ID corrispondenti."""
    q, lato, et, persona, luogo, data, evento, fonte, inv, ocr = campi
    persone = _persone(persona) if persona else set()
    posti, letti = set(), set()
    if luogo or ocr:
        for r in _catalogo(core.CATALOGO):
            if luogo and luogo in (r.get('place') or '').casefold():
                posti.add(r.get('file'))
            if ocr and any(ocr in (r.get(k) or '').casefold() for k in ('text on the picture', 'back transcription')):
                letti.add(r.get('file'))
    if ocr:
        for r in _catalogo(core.CATALOGO_RETRO):
            if any(ocr in (r.get(k) or '').casefold() for k in ('all printed text (OCR)', 'transcription (deep reading)')):
                letti.update((r.get('file'), r.get('front')))
    info = iptc._foto() if any((persona, luogo, data, evento, fonte, inv)) else None

    def corrisponde(r):
        if lato and lato != r['side']: return False
        if et and not any(et == t.casefold() for t in r['tags']): return False
        n = r['n']
        if q and q not in ' '.join((n, r['t'], r['note'], r['kind'], r['tit'], *r['tags'])).casefold(): return False
        if ocr and n not in letti: return False
        if info is None: return True
        nome = LY.front_of(n)
        d = info.get(nome, {})
        if data and not d.get('date', '').startswith(data): return False
        if persona and nome not in persone and not any(persona in p.casefold() for p in d.get('persons', [])): return False
        if luogo and nome not in posti and not any(luogo in d.get(k, '').casefold() for k in
                                                  ('sublocation', 'city', 'state', 'country', 'country_code')): return False
        return (evento in d.get('event', '').casefold() and fonte in d.get('source', '').casefold()
                and inv in d.get('inventory', '').casefold())

    return corrisponde


class Registro:
    """Conserva una sola vista. Le richieste di altre finestre possono sostituirla."""
    def __init__(self):
        self.lock = threading.Lock()
        self.firma = self.campi = None
        self.versione = 0

    def _filtra(self, campi):
        righe, pos, giorni = [], {}, {}
        filtra = _filtro(campi) if any(campi) else None
        for r in self.registro['rows']:
            if filtra and not filtra(r): continue
            g = giorni.setdefault(r['t'][:10], [0, {}])
            g[0] += 1
            m = r['ok'] and _ID.match(r['n'])
            if m:
                nome = m[1]
                pos.setdefault(nome, len(righe))
                if len(g[1]) <= 5000: g[1][nome] = None  # il 5001° fa scattare l'avviso di INFO
            righe.append(r)
        self.righe, self.pos, self.giorni = righe, pos, giorni
        self.campi = campi
        self.versione += 1

    def pagina(self, dati, leggi):
        filtri = dati.get('filters') or {}
        if not isinstance(filtri, dict): raise ValueError('filters')
        campi = tuple(str(filtri.get(k) or '').strip().casefold() for k in _CAMPI)
        with self.lock:
            firma = _firma()
            if firma != self.firma or dati.get('refresh'):
                self.registro = leggi()
                self.conti = {k: 0 for k in ('front', 'back', 'film')}
                for r in self.registro['rows']: self.conti[r['side']] += 1
                self.firma, self.campi = firma, None
            if campi != self.campi: self._filtra(campi)
            p = min(max(0, int(dati['page'])), max(0, (len(self.righe) - 1) // PAGINA))
            righe = self.righe[p * PAGINA:(p + 1) * PAGINA]
            giorni = {}
            for d in dict.fromkeys(r['t'][:10] for r in righe):
                n, ids = self.giorni[d]
                giorni[d] = dict(n=n, ids=list(ids))
            risposta = dict(rows=righe, page=p, size=PAGINA, matched=len(self.righe), total=self.registro['total'],
                            counts=self.conti, days=giorni, version=self.versione)
            # Shift, seleziona tutto e le frecce di INFO usano le posizioni anche fuori pagina.
            if dati.get('version') != self.versione:
                risposta.update(pos=self.pos, etichette=self.registro['etichette'])
            return risposta


registro = Registro()
