"""SCN - server locale + interfaccia nel browser (finestra app di Edge).
Avvio: SCN.bat  (oppure: python server.py)"""
import os, re, sys, json, time, threading, queue, traceback, datetime, socket, subprocess, webbrowser, csv
from functools import lru_cache
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
T_START = time.time()
VERSION = '5.34'
JXL_OK = None                 # JPEG XL: componente pillow-jxl presente? (si controlla all'avvio)


def code_stamp():
    """Impronta dei file dell'app (nome, data, dimensione). Se cambia mentre una copia e' aperta (aggiornamento),
    quella copia NON va riusata: va chiusa e riaperta, altrimenti continua a girare il codice vecchio."""
    import hashlib
    h = hashlib.sha1()
    here = os.path.dirname(os.path.abspath(__file__))
    for n in sorted(os.listdir(here)):
        if n.endswith(('.py', '.html')):
            try:
                st = os.stat(os.path.join(here, n)); h.update(f'{n}:{st.st_size}:{int(st.st_mtime)};'.encode())
            except OSError:
                pass
    return h.hexdigest()[:12]


CODE = code_stamp()                 # impronta del codice con cui QUESTA copia e' partita
PORT = 8765
_NOWIN = 0x08000000 if os.name == 'nt' else 0
SPLASH = False


def find_edge():
    for p in (os.path.expandvars(r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe'),
              os.path.expandvars(r'%ProgramFiles%\Microsoft\Edge\Application\msedge.exe'),
              os.path.expandvars(r'%LocalAppData%\Microsoft\Edge\Application\msedge.exe')):
        if os.path.exists(p): return p
    return None


def _edge_window(url):
    edge = find_edge()
    if not edge: return False
    prof = os.path.join(HERE, '.finestra')
    subprocess.Popen([edge, f'--app={url}', '--window-size=1560,980', f'--user-data-dir={prof}',
                      '--no-first-run', '--disable-features=Translate'], creationflags=_NOWIN)
    return True


def open_splash():
    """Finestra di caricamento SUBITO, prima di caricare numpy/OpenCV e di pulire lo scanner: la pagina interroga
    le porte e passa all'app appena il server risponde. Cosi' si vede che sta partendo."""
    global SPLASH
    if '--no-window' in sys.argv or '--hosted' in sys.argv or os.name != 'nt': return
    page = os.path.join(HERE, 'splash.html')
    if not os.path.exists(page): return
    from urllib.request import pathname2url
    url = 'file:' + pathname2url(page) + f'?ports={PORT}-{PORT + 9}&v={VERSION}'
    try:
        SPLASH = _edge_window(url)
    except Exception:
        SPLASH = False


if __name__ == '__main__':
    try:                                               # (5.32) prima di caricare il resto: aperto mentre si aggiorna, si riapre da solo alla fine
        import aggiorna
        _via = aggiorna.in_corso()
    except Exception: _via = False
    if _via: sys.exit(0)
    open_splash()


def _fatal(msg):
    """Un errore all'avvio (pythonw non ha console): lo scrivo in log.txt e lo mostro in una finestra."""
    try:
        with open(os.path.join(HERE, 'log.txt'), 'a', encoding='utf-8') as fh:
            fh.write(f'{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  AVVIO FALLITO\n{msg}\n')
    except Exception:
        pass
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg[-1500:], 'SCN - cannot start', 0x10)   # (5.01) titolo in inglese
        except Exception:
            pass
    sys.exit(1)


try:
    import numpy as np
    import cv2
    from PIL import Image
    import engine
    import core
    import deep
    try: core.MODEL_RANK.update(deep.RANK)          # chi legge meglio: cambiando modello non si rifa' tutto in peggio
    except Exception: pass
    import colour
    from core import NOWIN, log_line, load_state, save_state, PREVIEW_DPI, DIR_PRONTE   # (5.03) OUT: si usa core.OUT
except Exception:
    _fatal('A component is missing or a file is damaged. Run DIAGNOSI.bat and send diagnosi.txt.\n'   # (5.01) prima della finestra: inglese + italiano
           'Manca un componente o un file e\' danneggiato. Esegui DIAGNOSI.bat e manda diagnosi.txt.\n\n'
           f'Python: {sys.executable}\n\n' + traceback.format_exc())

import macchina
import layout as LY                                                     # (5.03) i nomi dell'archivio
DIR_MINI = core.DIR_MINI; os.makedirs(DIR_MINI, exist_ok=True)          # (5.03) quella di core (era definita due volte)


# ------------------------------------------------------------------ archivio: conteggio reale dalla cartella
import re as _re
def backs_count():
    """(4.82) quanti retro ci sono in archivio (le foto con il retro scansionato)"""
    try: return sum(1 for f in os.listdir(DIR_PRONTE) if f.lower().endswith('.png') and LY.mentions_back(f))   # (5.03)
    except OSError: return 0


def folder_stats():
    """(foto in archivio, numero CS più alto). Fronte e retro contano come una foto sola;
    un retro senza il suo fronte conta come una foto."""
    try:
        fs = [f for f in os.listdir(DIR_PRONTE) if f.lower().endswith('.png')]
    except OSError:
        return 0, 0
    fronts = {f[:7] for f in fs if _re.fullmatch(r'CS_\d{4}\.png', f)}
    orphans = [f for f in fs if LY.mentions_back(f) and not (_re.match(r'CS_\d{4}', f) and f[:7] in fronts)]   # (5.03)
    nums = [int(_re.match(r'CS_(\d{4})', f).group(1)) for f in fs if _re.match(r'CS_\d{4}', f)]
    return len(fronts) + len(orphans), (max(nums) if nums else 0)


# ------------------------------------------------------------------ stato condiviso
FILM_OPTS = {'profilo': 'generica', 'bit16': True, 'blocco': False, 'ir': False, 'passate': 1, 'formato_35': 'auto', 'formato_120': 'auto', 'temp': 0.0, 'tinta': 0.0, 'nitid': 0.0, 'bordo': 0.0, 'specchia': False, 'ruota': 0, 'autoimg': True, 'lineare': False}
FMT35 = ('auto', '24x36', 'mezzo formato', 'panoramica')
FMT120 = ('auto', '6x4.5', '6x6', '6x7', '6x8', '6x9', '6x12', '6x17')
def _keep_text(im):
    """I testi dentro il PNG (lettura del retro) devono sopravvivere a rotazioni e abbinamenti a mano."""
    from PIL import PngImagePlugin
    info = PngImagePlugin.PngInfo()
    for k, v in (getattr(im, 'text', None) or {}).items():
        try: info.add_itxt(k, str(v))
        except Exception: pass
    return info


def _num(v, d):
    """Numero dalle impostazioni; qualsiasi valore strano -> il predefinito (mai impostazioni rotte salvate)."""
    try:
        x = float(v)
        return x if x == x and abs(x) < 1e7 else d
    except Exception:
        return d


class Hub:
    def __init__(self):
        self.lock = threading.RLock()
        self.clients = []
        self.state = load_state()
        self.state.setdefault('dpi', 600); self.state.setdefault('uscita', 'colore')
        self.state.setdefault('lato', 'fronte'); self.state.setdefault('volti', True); self.state.setdefault('controlla', False)
        self.state.setdefault('ai_auto', True); core.AI_AUTO['on'] = bool(self.state['ai_auto'])
        self.state.setdefault('deep', 'off')   # (4.19) nuova installazione: lettura spenta; ITA-OCR si installa da READING quando serve
        # (3.56) chiavi PROPRIE delle stampe: 'bit16' e 'passate' sono gia' quelle della pellicola
        for k_, v_ in (('pr48', False), ('prpass', 1), ('polvere', False), ('restauro', False), ('svg', False)):
            self.state.setdefault(k_, v_)
        core.QUALITY.update(bit16=bool(self.state['pr48']), passate=int(self.state['prpass'] or 1),
                            polvere=bool(self.state['polvere']), restauro=bool(self.state['restauro']), svg=bool(self.state['svg']))
        # (4.53) SCONTORNO: on (SCN scontorna) / off (il riquadro com'e') / pezzi (strappata in pezzi). 'pezzi' vale per una
        # sessione: alla riapertura si torna a 'on', cosi' le foto normali non escono a pezzi per una scelta dimenticata
        if self.state.get('taglio') not in ('on', 'instant', 'off', 'vetro'): self.state['taglio'] = 'on'      # (5.32) instant resta: le altre foto si tagliano come sempre
        core.QUALITY['taglio'] = self.state['taglio']
        self.state.setdefault('supporto', 'auto'); self.state.setdefault('tipo', 'auto')
        if not self.state.get('auto_328'):                # da questa versione si parte in AUTO (stampe, negativi, diapositive)
            self.state.update(supporto='auto', tipo='auto', auto_328=True)
        self.state['volti'] = True                        # rotazione automatica sempre attiva
        self.state['controlla'] = False                   # niente piu' 'controlla prima': per quello c'e' PREVIEW ONLY
        self.state.setdefault('spazio', 'srgb')
        self.state.setdefault('dpi_film', 3200); self.state.setdefault('luce', 0.0); self.state.setdefault('contrasto', 1.0)
        for k, v in FILM_OPTS.items(): self.state.setdefault(k, v)
        self.state['profilo'] = 'generica'
        self.sync_film()
        self.preview = None; self.preview_ver = 0; self.preview_size = None
        self.preview_raw = None; self.film_live = False; self.film_geo = []; self.film_pv = None; self.film_kind = None
        self.boxes = []; self.bg = None; self.contrast = None; self.reviewed = False; self.source = None
        self.preview_img = None                            # (3.49) anteprima vera, per il clic sulla foto
        self.ready = False                                # True quando la pulizia iniziale dello scanner e' finita
        sc = self.state['scanner'] = core.driver_di_qui(self.state.get('scanner') or {'backend': core.driver_serie(), 'id': None, 'name': ''})      # (5.34)
        core.CFG.update(sc)
        global JXL_OK
        JXL_OK = core.jxl_available()
        if self.state.get('formato') == 'jxl' and not JXL_OK: self.state['formato'] = 'png'
        core.EXPORT['formato'] = self.state.get('formato', 'png') if self.state.get('formato') in core.EXPORT_FORMATS else 'png'
        info = self.state.get('scanner_info') or {}
        self.limita()
        if info.get('bed'): engine.set_bed(*info['bed'])
        self.results = []; self.busy = False; self.status = 'Ready. Place your photos on the glass and press SCAN ALL.'
        self.status_kind = 'ok'; self.progress = (0, 0); self.health = 'sconosciuto'; self.scanner_name = ''
        self.job_t0 = None; self.last_ping = time.time(); self.pinged = False
        self.worker = core.Worker(queue.Queue())

    def sync_film(self):
        s = self.state
        sc = s.get('scanner') or {}; info = s.get('scanner_info') or {}
        colour.SETTINGS.update(space=s.get('spazio', 'srgb'), scanner=core.scanner_name() or sc.get('name') or info.get('name') or '')      # (5.33) quello che si usa davvero
        core.FILM.update(supporto=s['supporto'], tipo=s['tipo'], volti=True, dpi=int(s.get('dpi_film', 3200)),
                         luce=float(s.get('luce', 0.0)), contrasto=float(s.get('contrasto', 1.0)),
                         **{k: s.get(k, v) for k, v in FILM_OPTS.items()})

    def limiti(self): return core.limits_of(self.state.get('film_limits'))      # (5.33) non quelli di un altro scanner

    def info(self):
        """(5.33) quello che si sa dello scanner che si usa ADESSO. scanner_info e' dell'ultima passata: se intanto quello scelto e' stato
        staccato (o e' tornato) si usa quello che si ricorda dell'altro; {} = si sapra' con l'anteprima"""
        i = self.state.get('scanner_info') or {}; ora = core.scanner_name()
        if core.CFG.get('backend', core.driver_serie()) != 'wia' or not ora: return i
        import twain_bridge as TB
        n = str(i.get('name') or '')
        if i and (not n or n.lower() == ora.lower() or (TB.same_model(n, ora) and not TB.is_other(n, ora))): return i
        return (self.state.get('scanner_infos') or {}).get(ora) or {}

    def ricorda(self, info):
        """(5.33) risoluzioni e ottica di ogni scanner WIA visto, per nome (gli ultimi 8)"""
        if info.get('backend') != 'wia' or not info.get('name'): return
        d = dict(self.state.get('scanner_infos') or {}); d.pop(info['name'], None)
        d[info['name']] = {k: info[k] for k in ('name', 'backend', 'bed', 'resolutions', 'res_max', 'ottica') if info.get(k)}
        self.state['scanner_infos'] = dict(list(d.items())[-8:])

    def res_kind(self):
        """(5.33) da dove viene il limite che si mostra: 'optical' lo dichiara lo scanner, 'driver' e' il massimo dell'elenco del driver,
        'none' lo scanner ha gia' lavorato ma non dichiara niente, 'file' modo cartella (i dpi sono del file), '' ancora non si sa"""
        info = self.info()
        if (core.CFG.get('backend') or (self.state.get('scanner') or {}).get('backend')) == 'cartella': return 'file'
        if self._pos(self.limiti().get('ottica')) or self._pos(info.get('ottica')): return 'optical'
        if self._driver_max(info) or info.get('resolutions'): return 'driver'
        return 'none' if info else ''

    @staticmethod
    def _pos(v):
        try: v = float(v or 0)
        except (TypeError, ValueError): return 0.0
        return v if v >= 150 else 0.0

    def _driver_max(self, info):
        rr = info.get('resolutions') or []
        try: return float(info.get('res_max') or (max(rr) if 0 < len(rr) < 60 else 0) or 0)
        except (TypeError, ValueError): return 0.0

    def limita(self, scelto=()):
        """(5.33) il numero non resta mai sopra quello che lo scanner sa fare. Quello scelto (dpi_voluti) si ricorda: con uno scanner che
        ci arriva torna da solo. scelto = quali numeri ha appena messo chi scansiona"""
        s = self.state; v = dict(s.get('dpi_voluti') or {})
        for k, d, mn, mx in (('dpi', 600, 50, self.print_max()), ('dpi_film', 3200, 300, self.film_max())):
            if k in scelto or not _num(v.get(k), 0): v[k] = max(mn, min(mx if k in scelto else 12800, int(_num(s.get(k), d))))
            s[k] = max(mn, min(mx, int(_num(v[k], d))))
        s['dpi_voluti'] = v

    def limiti_ui(self):
        return self.film_max(), self.print_max(), self.res_steps(), self.res_kind(), self.state.get('dpi'), self.state.get('dpi_film')

    def film_max(self):
        # limite misurato sul driver per UN fotogramma 35 mm con la luce del coperchio (mai oltre l'ottica)
        lim = self.limiti()
        v = (lim.get('pellicola') or {}).get('foto_35') or (lim.get('riflessione') or {}).get('foto_35')
        opt = lim.get('ottica') if isinstance(lim.get('ottica'), (int, float)) else None
        top = 6400
        try:
            if v: top = int(min(float(v), float(opt) if opt else float(v), 12800))
            else:
                # (4.0) senza la misura TWAIN: mai offrire piu' di quello che lo scanner dichiara di saper fare
                # (solo verso il basso: il massimo di un driver puo' essere interpolato, quindi non si sale oltre 6400)
                info = self.info()
                rm = self._pos(info.get('ottica')) or self._driver_max(info)         # (5.33) l'ottica, se c'e', vince anche verso il basso
                if 0 < rm < top: top = int(rm)
        except Exception:
            pass
        return max(1200, top) if v else max(300, top)

    def res_steps(self):
        """(4.0) gli scatti VERI di questo scanner per il vetro, quando il driver ne dichiara un elenco (eSCL, WSD, SANE,
        molti WIA): la guida della risoluzione usa quelli, non i nostri. None = intervallo continuo o ancora non si sa."""
        raw = self.info().get('resolutions') or []
        if not (3 <= len(raw) < 60): return None
        try: r = sorted({int(float(x)) for x in raw if float(x) >= 50})
        except Exception: return None
        if len(r) < 3: return None
        # (5.32) l'elenco del driver puo' valere per il vetro intero e fermarsi prima dell'ottica: sopra si aggiungono gli scatti tondi
        m = self.print_max(); r = [d for d in r if d <= m]        # (5.33) gli scatti interpolati (sopra l'ottica) non si offrono
        if len(r) < 2: return None
        return r + [d for d in (1600, 2400, 3200, 4800, 6400, 9600, 12800) if r[-1] < d < m] + ([m] if m > r[-1] else [])

    def print_max(self):
        """il massimo VERO dello scanner per le stampe: risoluzione ottica dal driver (TWAIN), se no la piu' alta che
        il driver accetta (WIA, eSCL, SANE). Prima le stampe erano ferme a 1200 dpi su qualsiasi scanner."""
        info = self.info()
        # l'ottica dichiarata vince sull'elenco del driver, verso l'alto (V600: l'elenco WIA si ferma a 1200) e (5.33) verso il basso
        # (gli scatti sopra sono interpolati); se nessuno la dichiara vale il massimo dell'elenco
        v = self._pos(self.limiti().get('ottica')) or self._pos(info.get('ottica')) or self._driver_max(info) or 1200
        return int(max(75, min(12800, v)))

    def print_budget(self):
        """quanti milioni di pixel il driver accetta in UNA passata (misurato zona per zona con TWAIN). None se non si sa.
        Serve a dire, foto per foto, qual e' il massimo possibile: sul V600 ~140 Mpx = 2400 dpi su una 10x15."""
        lim = self.limiti()
        r = lim.get('riflessione') or {}; opt = float(lim.get('ottica') or 0)
        sizes = {'tutto': tuple(r.get('vetro_pollici') or (8.5, 11.7)), 'striscia_35': (1.125, 9.07), 'striscia_120': (2.4, 9.07),
                 'foto_35': (1.5, 1.0), 'foto_6x7': (2.3, 2.8), 'foto_6x6': (2.3, 2.3)}
        vals = []
        for k, (w, h) in sizes.items():
            try: d = float(r.get(k) or 0)
            except Exception: d = 0
            if d > 0 and (not opt or d < opt * 0.99): vals.append(d * d * w * h / 1e6)
        return round(min(vals), 1) if vals else None

    # --- eventi verso le finestre aperte
    def push(self, kind, **data):
        msg = json.dumps({'kind': kind, **data}, default=float)
        with self.lock:
            for q in list(self.clients):
                q.put(msg)

    def snapshot(self):
        with self.lock:
            return dict(kind='snapshot', version=VERSION, busy=self.busy, status=self.status, status_kind=self.status_kind,
                        progress=self.progress, health=self.health, scanner=self.scanner_name,
                        counter=folder_stats()[0], backs=backs_count(), settings=self.settings(), boxes=self.boxes_json(),
                        preview=self.preview_ver if self.preview is not None else 0, preview_size=self.preview_size,
                        results=self.results[:60], contrast=self.contrast, reviewed=self.reviewed,
                        t0=self.job_t0, pending_fronts=len(self.fronts()), device=self.device_json(),
                        first_run=not self.state.get('setup_done'), film_preview=self.film_live,
                        has_raw=self.preview_raw is not None, film_geo=self.film_geo, fkind=getattr(self, 'film_kind', None),
                        nomi=core.nomi_load(), iptc=__import__('iptc').segnate(), rit=rit_json(), layout=LY.public_info(), update=dict(UPDATE) or None, agg=agg_json(), cond=cond_json(), pan=PANNELLI.json())                         # (5.29) versione nuova                                                        # (5.03) i nomi dell'archivio per la pagina

    def device_json(self):
        sc = self.state.get('scanner') or {}; info = self.info()
        return dict(backend=core.CFG.get('backend') or sc.get('backend', core.driver_serie()), id=sc.get('id'),
                    fallback=core.CFG.get('backend') == 'cartella' and sc.get('backend') != 'cartella', name=sc.get('name') or info.get('name') or '',
                    bed=[engine.BED_W_IN, engine.BED_H_IN], bed_noto=bool(info.get('bed') or ANIM['vetro']), max_dpi=self.print_max() if self.res_kind() in ('optical', 'driver') else None,
                    budget_mp=self.print_budget(),
                    arrivo=len(core.pending_arrivals()), cal=self.cal_json())

    def cal_json(self):
        out = {}
        for m in ('stampe', 'diapo'):
            c = colour.calibration(m)
            if c: out[m] = {'before': c.get('dE_before'), 'after': c.get('dE_after'), 'when': c.get('when')}
        return out

    def cmd_calibrate(self, ref_text, name):
        """Calibrazione IT8 dall'ultima scansione del target (stampa sul vetro o diapositiva nel porta-pellicola)."""
        fp = film_paths(name)
        if fp:
            if self.film_kind and self.film_kind != 'diapo':
                return self.set_status('IT8 on film works with the SLIDE target scanned as SLIDE: choose SLIDE and scan it again.', 'warn')
            medium, path = 'diapo', (fp[0] if os.path.exists(fp[0]) else fp[1])
        else:
            medium, path = 'stampe', os.path.join(DIR_PRONTE, name + '.png')
        if not os.path.exists(path):
            return self.set_status('Scan the IT8 target first (like a normal photo, or as a slide), then press CALIBRATE.', 'warn')
        self.set_status('Calibrating: looking for the IT8 patches in ' + name + '… (about 10 s)')

        def run():
            try:
                img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
                if img is None: raise ValueError('cannot read ' + os.path.basename(path))
                if img.ndim == 2: raise ValueError('the target was saved in black & white: set FILE to COLOUR and scan it again')
                img = colour.undo(img[..., :3], medium)              # come la darebbe SCN senza correzioni
                res = colour.calibrate(img, ref_text, medium, log=log_line)
                what = 'prints' if medium == 'stampe' else 'slides'
                self.set_status(f'Scanner calibrated for {what}: average colour error {res["dE_before"]:.1f} → {res["dE_after"]:.1f} '
                                f'(below 2 the eye cannot see it). From now on every scan uses it.', 'ok')
            except Exception as e:
                log_line(traceback.format_exc())
                self.set_status(f'Calibration failed: {e}', 'err')
            self.push('device', device=self.device_json())
        threading.Thread(target=run, daemon=True).start()

    def settings(self):
        s = self.state
        return dict(dpi=s['dpi'], uscita=s['uscita'], lato=s['lato'], volti=s['volti'], controlla=s['controlla'],
                    supporto=s.get('supporto', 'auto'), tipo=s.get('tipo', 'auto'), dpi_film=int(s.get('dpi_film', 3200)),
                    luce=float(s.get('luce', 0.0)), contrasto=float(s.get('contrasto', 1.0)), film_max=self.film_max(),
                    print_max=self.print_max(), print_steps=self.res_steps(), res_known=self.res_kind() in ('optical', 'driver'), res_kind=self.res_kind(), formato=s.get('formato', 'png'), jxl_ok=JXL_OK,
                    film_speed=core.film_speed(), spazio=s.get('spazio', 'srgb'), deep=s.get('deep', 'off'), aggiorna='on' if s.get('aggiorna', True) else 'off', aggiorna_auto='on' if s.get('aggiorna_auto') else 'off', film_lega='on' if s.get('film_lega') else 'off', ai_auto='on' if s.get('ai_auto', True) else 'off', pr48=bool(s.get('pr48')), taglio=s.get('taglio', 'on'), prpass=str(int(s.get('prpass') or 1)), polvere=bool(s.get('polvere')), restauro=bool(s.get('restauro')), svg=bool(s.get('svg')), deep_status=deep.status(), sempre=bool(s.get('sempre_attivo')),
                    ocr_engine=core.ocr.engine_name(), **{k: s.get(k, v) for k, v in FILM_OPTS.items()})

    def cmd_pick(self, x, y):
        """(3.49) UN CLIC SULLA FOTO: trova da solo i bordi della stampa sotto il punto e la aggiunge come le altre."""
        if self.busy: return {'error': 'busy'}
        img = self.preview_img
        if img is None or self.film_live or self.state.get('supporto') == 'pellicola':
            return {'error': 'nopreview'}
        r = engine.detect_at(img, PREVIEW_DPI, self.bg, self.contrast, float(x), float(y))
        if r is None:
            self.set_status('I can’t see the edges of a photo there. Click right in the middle of the photo, '
                            'or drag a box around it.', 'warn')
            return {'found': False}
        if core.QUALITY.get('taglio') == 'instant':                         # (5.32) la carta intera dell'istantanea
            try: r = engine.instant_attorno(img, PREVIEW_DPI, r, self.bg, self.contrast)
            except Exception as e: core.log_line(f'instant, clic: {e}')
        (cx, cy), (w, h), a = r
        r = ((float(cx), float(cy)), (float(w), float(h)), float(a))
        with self.lock:
            # stessa foto gia' nella lista (centro dentro un riquadro esistente)? si riaccende invece di raddoppiarla
            for b in self.boxes:
                if cv2.pointPolygonTest(np.float32(cv2.boxPoints(b['rect'])), (r[0][0], r[0][1]), False) >= 0:
                    b['rect'] = r; b['on'] = True; b['state'] = 'todo'; break
            else:
                self.boxes.append({'rect': r, 'on': True, 'state': 'todo'})
            self.reviewed = True
        n = sum(1 for b in self.boxes if b['on'])
        wmm, hmm = w / PREVIEW_DPI * 25.4, h / PREVIEW_DPI * 25.4
        self.set_status(f'Photo found ({wmm:.0f} × {hmm:.0f} mm). {n} ready: click any other photo, then SCAN.')
        self.push('boxes', boxes=self.boxes_json())
        return {'found': True, 'n': n}

    def cmd_bianco_neutro(self, x, y):
        """(5.34) un clic su qualcosa di bianco o grigio dell'anteprima della pellicola -> temp e tinta che lo rendono neutro (li mette la pagina)"""
        if self.busy: return {'ok': False, 'perche': 'occupato'}
        F = self.worker.film if hasattr(self.worker, 'film') else None                 # l'anteprima viva della pellicola
        if not F or not self.film_live: return {'ok': False, 'perche': 'anteprima'}
        import film
        try: return film.bianco_neutro(F, dict(core.FILM), x, y)
        except Exception: log_line('bianco neutro: ' + traceback.format_exc()[-400:]); return {'ok': False, 'perche': 'anteprima'}

    def cmd_instant(self, era, ora_):
        """(5.32) INSTANT - e (5.34) WHOLE - acceso o spento con l'anteprima gia' sul vetro: i riquadri si ricalcolano da soli, ma solo se sono
        ancora quelli trovati da SCN (spostati, disegnati a mano o gia' scansionati: non si toccano). WHOLE e' tutto il vetro, comunque"""
        img = self.preview_img; ora = [b['rect'] for b in self.boxes]
        if (self.busy or img is None or self.preview is None or self.film_live or self.state.get('supporto') == 'pellicola'
                or img.ndim != 3 or 'vetro' not in (era, ora_) and (not ora or any(b.get('state') != 'todo' or b.get('whole') for b in self.boxes))): return
        def riquadri(t): return [b['rect'] for b in core.riquadro_vetro(img)] if t == 'vetro' else [r for r, _ in engine.find_prints(img, PREVIEW_DPI, instant=t == 'instant')[0]]
        def lavora():
            try:
                def uguali(a, b): return len(a) == len(b) and all(np.allclose(np.hstack([*x[:2], x[2]]), np.hstack([*y[:2], y[2]]), atol=0.6) for x, y in zip(a, b))
                if ora_ != 'vetro' and not uguali(ora, riquadri(era)):
                    return self.set_status('You changed the boxes by hand, so they stay as they are. To find the photos again, press PREVIEW ONLY.')
                nuove = riquadri(ora_)
                if uguali(ora, nuove): return
                with self.lock:
                    if self.busy or self.preview_img is not img or [b['rect'] for b in self.boxes] != ora: return
                    self.boxes = [{'rect': r, 'on': True, 'state': 'todo', 'whole': False} for r in nuove]
                self.push('boxes', boxes=self.boxes_json())
            except Exception as e: core.log_line(f'instant: {e}')
        threading.Thread(target=lavora, daemon=True).start()

    def boxes_json(self):
        out = []
        for b in self.boxes:
            (cx, cy), (w, h), a = b['rect']
            out.append(dict(cx=cx, cy=cy, w=w, h=h, a=a, on=b['on'], state=b.get('state', 'todo' if b['on'] else 'off'), fi=b.get('fi'), pv=b.get('pv')))
        return out

    def fronts(self):
        return [f for f in self.state.get('last_front', []) if 'w_mm' in f and not f.get('abbinato')]

    def guess_side(self, img):
        """FRONTE/RETRO automatico: guarda cosa c'e' nei riquadri (carta quasi vuota = retro, fotografia = fronte)
        e se le misure coincidono con i fronti appena scansionati. Sposta l'interruttore da solo quando e' sicuro."""
        if not self.boxes or self.state.get('lato_auto', True) is False: return ''
        try:
            scores = [engine.back_score(img, b['rect']) for b in self.boxes]
        except Exception:
            log_line(traceback.format_exc()[-300:]); return ''
        # casi incerti o decisi senza certezza: chiedo al modello visivo locale (se acceso), che distingue una foto
        # da un retro a colpo d'occhio. Se non risponde, resta quello che dicono le misure.
        asked = 0
        t_end = time.time() + 12         # se il modello sta ancora entrando in memoria lo aspetto 12 s IN TUTTO, non per riquadro
        for b, sc in zip(self.boxes, scores):
            if (sc['side'] == 'unsure' or sc.get('weak')) and deep.ready() and core.AI_AUTO['on']:
                try:
                    v = deep.classify_side(engine.box_crop(img, b['rect']), max_wait=max(0.0, t_end - time.time()))
                except Exception:
                    v = None
                asked += 1
                if v: sc['side'] = v; sc['qwen'] = v
        n = len(scores); nb = sum(1 for sc in scores if sc['side'] == 'back'); nf = sum(1 for sc in scores if sc['side'] == 'front')
        fr = self.fronts(); nm = 0
        for b in self.boxes:
            w_mm, h_mm = b['rect'][1][0] / PREVIEW_DPI * 25.4, b['rect'][1][1] / PREVIEW_DPI * 25.4
            lo, hi = min(w_mm, h_mm), max(w_mm, h_mm)
            if any(abs(lo - min(f['w_mm'], f['h_mm'])) < 3 and abs(hi - max(f['w_mm'], f['h_mm'])) < 3 for f in fr): nm += 1
        cur = self.state['lato']; new = cur
        unsure = n - nb - nf
        # sul vetro c'e' un lato solo per volta: decide la maggioranza. A pari merito (o tutti incerti), se le misure
        # sono quelle dei fronti appena scansionati e ancora senza retro, sono i loro retri (10/11/2026: 2 retri
        # stampati fitti presi per fronti + 2 vuoti = pari, e restava FRONTE: CS_0393-0396).
        if nb > nf: new = 'retro'
        elif nf > nb: new = 'fronte'
        elif fr and nm >= 1 and nm * 2 >= n: new = 'retro'
        log_line(f'auto lato: {nb} retro, {nf} fronte, {unsure} incerti ({asked} chiesti al modello) su {n}, {nm} con le misure dei fronti '
                 f'in attesa -> {new} ' + str([(sc["flat"], sc["L"], sc["std"], sc.get("lstd"), sc.get("hstd"), sc["side"] + ("?" if sc.get("weak") and not sc.get("qwen") else "")) for sc in scores]))
        if new == cur: return ''
        self.state['lato'] = new; save_state(self.state)
        self.push('settings', settings=self.settings())
        if new == 'retro':
            return f' AUTO: these look like BACKS{(" of the photo just scanned" if len(fr) == 1 else f" of the {len(fr)} photos just scanned") if fr and nm else ""} → switched to BACK, matching each one to its front.'
        return ' AUTO: these look like photos → switched to FRONT.'

    anim_dice = ''                                              # (5.34) che cosa dire alla fine della passata, al posto del solito
    anim_ora = False                                            # (5.33) True mentre lo scanner lavora per ANIMATION: i messaggi sono suoi, PHOTOS e DOCUMENTS tengono i loro

    def set_status(self, text, kind='ok', anim=False):
        if os.sep == '/' and LY.ROOT_NAME + '\\' in text:      # (4.17) Mac/Linux: i percorsi nei messaggi con la barra giusta (5.03: radice del profilo)
            text = re.sub(re.escape(LY.ROOT_NAME) + r'(?:\\[\w.-]+)+\\?', lambda m: m.group(0).replace('\\', '/'), text)
        if anim or self.anim_ora: return self.push('status', text=text, status_kind=kind, anim=True)
        self.status, self.status_kind = text, kind
        self.push('status', text=text, status_kind=kind)

    def set_busy(self, on):
        self.busy = on
        self.job_t0 = time.time() if on else None
        self.push('busy', on=on, t0=self.job_t0, reviewed=self.reviewed)
        if not on: self.anim_ora = False
        if not on: import copie; copie.sveglia()              # (5.32) finito un lavoro: le copie di FOLDER
        if not on: self.di_copie()

    copie_att, copie_dette = (), ''                             # (5.33) copie scritte e non ancora dette, ultima frase aggiunta

    def copie_scritte(self, quante, dove):
        """(5.33) un giro ha scritto delle copie: la riga di stato dice quante e dove. Durante un lavoro aspetta che finisca"""
        self.copie_att += tuple((n, fmt, dove) for fmt, n in quante.items()); self.di_copie(True)

    def di_copie(self, dopo=False):
        if self.busy or not self.copie_att: return
        v, self.copie_att = self.copie_att, (); tot = {}
        for n, fmt, dove in v: tot[fmt, dove] = tot.get((fmt, dove), 0) + n
        t = ' · '.join(f'{n} {dict(jxl="JPEG XL").get(fmt, fmt.upper())} {"copy" if n == 1 else "copies"} saved in {dove}' for (fmt, dove), n in tot.items())
        s = self.status[:-len(self.copie_dette)] if self.copie_dette and self.status.endswith(self.copie_dette) else self.status
        if dopo and self.status_kind == 'ok': s = ''          # a riposo prende il posto della riga; un avviso, un errore o la fine del lavoro restano davanti
        self.copie_dette = (' · ' if s else '') + t; self.set_status(s + self.copie_dette, self.status_kind)

    # --- comandi
    def cmd_preview(self, auto=False, path=None):
        if self.busy: return
        self.set_busy(True); self.progress = (0, 0); self.push('progress', i=0, n=0)
        self.worker.jobs.put(('preview', {'auto': auto, 'path': path}))
        # il modello locale dorme finche' non serve: comincia a caricarsi ADESSO, mentre lo scanner fa l'anteprima,
        # cosi' e' pronto per dire fronte/retro nei casi incerti e per leggere le foto appena scansionate
        try:
            if self.state.get('supporto', 'stampe') == 'stampe' and core.AI_AUTO['on']: deep.wake()
        except Exception:
            pass

    def cmd_auto(self):
        if self.busy: return
        # (4.57) SCAN ALL fa la preview nuova, a meno che sul vetro ci siano riquadri controllati e NON ancora
        # scansionati: quelli gia' fatti si rifanno solo col tasto RESCAN (prima, dopo una scansione bastava un clic
        # sul vetro e SCAN ALL riscansionava le stesse foto invece di guardare quelle nuove)
        todo = any(b.get('on') and b.get('state', 'todo') == 'todo' for b in self.boxes)
        if self.preview is not None and self.reviewed and todo:
            self.reviewed = False; self.cmd_scan()
            if not self.busy: self.reviewed = True
        else:
            self.cmd_preview(auto=True)

    def cmd_scan(self):
        if self.busy: return
        if self.film_live and self.state.get('supporto') != 'stampe':
            return self.cmd_film_scan()
        sel = [b for b in self.boxes if b['on']]
        if not sel:
            return self.set_status('No photos selected: run a preview first.', 'warn')
        side = self.state['lato']; dpi = int(self.state['dpi'])
        fronts = self.fronts()
        if side == 'fronte':
            names = []
            n0 = folder_stats()[1]                       # si riparte dal numero più alto davvero presente
            self.state['counter'] = n0
            for _ in sel:
                self.state['counter'] += 1; names.append(f'CS_{self.state["counter"]:04d}')
            self.state['last_front'] = []
            save_state(self.state)
            import iptc; iptc.scorda(names)                       # (5.33) e anche i campi di INFO
            if set(names) & set(core.nomi_load()): self.push('nomi', nomi=core.nomi_set({n_: '' for n_ in names}))   # (5.32) numero riusato: il nome era della foto di prima
        else:
            stamp = datetime.datetime.now().strftime('%H%M%S')
            names = [LY.inflight_name(stamp, i + 1) for i in range(len(sel))]   # (5.03)
        for i, b in enumerate(self.boxes):
            b['idx'] = i; b['state'] = 'todo' if b['on'] else 'off'
        for b in sel: b['bbox'] = engine.rect_bbox_in(b['rect'], PREVIEW_DPI)
        self.push('boxes', boxes=self.boxes_json())
        self.set_busy(True); self.progress = (0, len(sel)); self.push('progress', i=0, n=len(sel))
        src = self.source if (self.source and os.path.exists(self.source[0])) else None
        self.worker.jobs.put(('scan', dict(boxes=sel, dpi=dpi, side=side, orient=True, names=names, budget_mp=self.print_budget(),
                                          bg=self.bg, contrast=self.contrast, out_color=self.state['uscita'] == 'colore', fronts=fronts,
                                          source=src[0] if src else None, src_dpi=src[1] if src else None)))
        self.source = None

    def cmd_rescan(self):
        """(4.57) RESCAN: le stesse foto (i riquadri sul vetro, come sono adesso) scansionate di nuovo, senza preview"""
        if self.busy: return
        if self.preview is None or not any(b.get('on') for b in self.boxes):
            return self.set_status('Nothing to scan again: no boxes on the glass. Press SCAN ALL.', 'warn')
        for b in self.boxes:
            if b.get('on'): b['state'] = 'todo'
        log_line('RESCAN: le stesse %d foto di nuovo' % sum(1 for b in self.boxes if b.get('on')))
        self.reviewed = False
        self.cmd_scan()

    def cmd_film_scan(self):
        sel = [{'idx': i, 'rect': b['rect'], 'fi': b.get('fi'), 'pv': b.get('pv')} for i, b in enumerate(self.boxes) if b['on']]
        if not sel:
            return self.set_status('No frames selected: click the boxes to include them, or drag to draw one.', 'warn')
        for b in self.boxes: b['state'] = 'todo' if b['on'] else 'off'
        self.push('boxes', boxes=self.boxes_json())
        self.set_busy(True); self.progress = (0, len(sel)); self.push('progress', i=0, n=len(sel))
        self.worker.jobs.put(('film_scan', dict(boxes=sel, dpi=int(self.state.get('dpi_film', 3200)))))

    def cmd_film_reanalyze(self, job='film_reanalyze'):
        if self.busy or not self.film_live: return
        self.set_busy(True); self.worker.jobs.put((job, {}))

    def cmd_stop(self):
        if not self.busy: return
        if getattr(self, 'tool', None):                    # (3.72) rifai scontorno / PDF in corso: si ferma dopo il file che sta facendo
            self.tool_stop = True
            return self.set_status(f'{self.tool}: stopping after the current one…', 'warn')
        if not self.worker.cancel.is_set():
            self.worker.cancel.set()
            self.set_status('Stopping after the current pass. Press STOP again to stop right now.', 'warn')
            self.push('stopping', level=1)
        else:
            self.worker.hard.set(); self.worker.kill_current()
            self.set_status('Stopping: the scanner has been told to stop…' if core.si_ferma(core.CFG.get('backend', core.driver_serie())) else
                            'Stopping as soon as the current pass ends (a few seconds): cutting it mid-way would lock the scanner.', 'warn')     # (5.33)
            self.push('stopping', level=2)

    # --- messaggi dal worker
    def on_worker(self, kind, kw):
        if kind == 'status':
            self.set_status(kw['text'], kw.get('kind_') or 'ok')
        elif kind == 'busy':
            if not kw['on'] and self.anim_dice: kw['text'], self.anim_dice = self.anim_dice, ''      # (5.34) la passata e' diventata tante celle: il messaggio lo dice
            if kw.get('text'): self.set_status(kw['text'])
            if not kw['on']:
                self.progress = (self.progress[1], self.progress[1]); self.push('progress', i=self.progress[0], n=self.progress[1])
                self.push('speed', tab=core.film_speed())
        elif kind == 'frac':
            self.push('frac', **kw)
        elif kind == 'scanner_stuck':
            self.push('scanner_stuck', on=bool(kw.get('on')))
        elif kind == 'preview':
            self.on_preview(kw)
        elif kind == 'step':
            b = self.boxes[kw['idx']]; b['state'] = 'doing'
            self.push('box_state', idx=kw['idx'], state='doing')
            self.set_status(kw['text'])
        elif kind == 'done_one':
            if 0 <= kw['idx'] < len(self.boxes):
                self.boxes[kw['idx']]['state'] = 'done'; self.push('box_state', idx=kw['idx'], state='done')
            self.progress = (min(self.progress[0] + 1, self.progress[1]), self.progress[1])
            self.push('progress', i=self.progress[0], n=self.progress[1])
            r = dict(name=kw['name'], note=kw.get('note', ''), warn=bool(kw.get('warn')), k=kw['k'], secs=kw['secs'],
                     v=int(time.time() * 1000), retro=LY.mentions_back(kw['name']), film=bool(kw.get('film')))   # (5.03) 'retro': campo per la pagina
            if kw.get('tipo'): r['tipo'] = kw['tipo']; r['tipo_det'] = kw.get('tipo_det', '')
            make_thumb(kw['path'], kw['name'])
            jp = os.path.join(core.DIR_REST, kw['name'] + '.json')      # copia restaurata gia' pronta (foto piccola)
            if kw.get('rest'): r['rest'] = kw['rest']                    # (3.60) restaurata gia' in pronte
            elif os.path.exists(jp):
                try:
                    with open(jp, encoding='utf-8') as fh: r['rest'] = json.load(fh).get('summary') or 'restored copy'
                except Exception: pass
            self.results.insert(0, r); self.push('result', result=r)
            if not r['retro']:                                          # (5.33) il preset di ritocco delle nuove scansioni
                try: __import__('ritocco').nuova(kw['name'])
                except Exception: log_line('preset di ritocco: ' + traceback.format_exc()[-300:])
            self.push('counter', counter=folder_stats()[0], backs=backs_count())
        elif kind == 'backend_switch':
            sc = kw.get('scanner') or {}
            if not kw.get('temp'):                       # driver che funziona: resta scelto anche dopo
                old = self.state.get('scanner') or {}
                self.state['scanner'] = {'backend': sc.get('backend'), 'id': sc.get('id'), 'name': sc.get('name') or old.get('name', '')}
                save_state(self.state)
            self.sync_film()
            self.set_status(kw.get('text', ''), 'warn')
            self.push('device', device=self.device_json())
        elif kind == 'guida_cartella': self.push(kind, **kw)      # (5.33) i passi per scansionare col programma dello scanner
        elif kind == 'scanner_info':
            info = kw['info']
            if info.get('backend') != 'cartella':
                old = self.state.get('scanner_info') or {}
                if info.get('resolutions') is None and old.get('resolutions') and old.get('name') in (None, info.get('name')):
                    for k in ('resolutions', 'res_max', 'ottica'):
                        if old.get(k) and not info.get(k): info[k] = old[k]
                prima = self.limiti_ui(); self.state['scanner_info'] = info; self.ricorda(info)
                sc = self.state.setdefault('scanner', {})
                if not sc.get('name'): sc['name'] = info.get('name', '')
                self.limita(); save_state(self.state); self.sync_film()
                if self.limiti_ui() != prima: self.push('settings', settings=self.settings())       # (5.33) guida e numero: subito quelli veri
            self.push('device', device=self.device_json())
            if info.get('guessed'):
                self.set_status(f'The file has no resolution: estimated {int(info["dpi"])} dpi from its size. '
                                'Save files with their dpi (TIFF or PNG) for exact sizes.', 'warn')
        elif kind == 'film_limits':
            self.state['film_limits'] = kw['limits']; save_state(self.state)
            self.push('settings', settings=self.settings())
        elif kind == 'front_sig':
            self.state.setdefault('last_front', []).append(kw['entry']); save_state(self.state)
        elif kind == 'fronts_matched':
            for f in self.state.get('last_front', []):
                if f['name'] in kw['names']: f['abbinato'] = True
            save_state(self.state)
        elif kind == 'cancelled':
            for b in self.boxes:
                if b.get('state') == 'doing': b['state'] = 'todo'
            self.push('boxes', boxes=self.boxes_json())
            log_line(f'lavoro fermato (STOP): {self.progress[0]} foto finite su {self.progress[1]}')      # (5.34)
            self.set_status('Stopped: no frame was added.' if self.anim_ora else 'Stopped. Finished photos are saved.', 'warn')
        elif kind == 'ding':
            ding(kw['ok']); self.push('ding', ok=kw['ok'])
        elif kind == 'error':
            self.set_status('Error: ' + kw['text'], 'err'); ding(False); self.push('ding', ok=False)
            t = kw['text'].lower()
            if any(k in t for k in ('non vede lo scanner', 'nessuno scanner', 'non trovato', 'non risponde', 'not found', 'not responding', 'cannot see', 'no scanner')):
                self.push('need_scanner', text=kw['text'])      # si apre la scelta dello scanner con le alternative
        elif kind == 'doc':
            self.push('doc', pages=kw.get('pages') or 0)
        elif kind == 'anim_nuovi':                         # (5.33) il fotogramma appena scansionato: la finestra lo sceglie
            if kw.get('nuova'):                               # la sua non c'era piu': si apre quella dove sta il fotogramma
                try: anim_apri(kw['nome']); anim_cambiata(kw['nome'])
                except Exception: log_line('animazione: ' + traceback.format_exc()[-300:])
            self.push('anim_nuovi', nome=kw['nome'], k=kw['k'])
        elif kind == 'anim_vetro': anim_vetro(kw['img'], kw.get('nome', ''), kw.get('dpi', 0))       # (5.33) PREVIEW di ANIMATION
        elif kind == 'anim_visto': anim_visto(**kw)            # (5.34) il vetro dell'ultima passata
        elif kind == 'feeder_done':
            # (3.78) pagine dall'alimentatore: cartella e PDF pronti
            self.set_status(f"Document feeder: {core.quanti(kw.get('pages'), 'page')} · PDF in {LY.display_path('export')} ({os.path.basename(kw.get('pdf') or '')})", 'ok')   # (5.03)
        elif kind == 'idle':
            u_, ANIM['scan'] = ANIM['scan'], None
            if u_: u_.__exit__()                           # (5.33) la scansione di un fotogramma e' finita, bene o male: l'animazione si puo' rinominare
            self.push('device', device=self.device_json())
            self.push('speed', tab=core.film_speed())
            if self.pending_scan:
                # anteprima automatica finita: si passa subito alla scansione senza "spegnere" il pannello
                self.pending_scan = False; self.busy = False
                self.cmd_scan()
                if self.busy: return
            self.set_busy(False)

    pending_scan = False

    def on_preview(self, kw):
        img = kw['img']
        ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        with self.lock:
            self.preview = buf.tobytes(); self.preview_ver = int(time.time() * 1000); self.preview_size = [img.shape[1], img.shape[0]]
        raw = kw.get('raw')
        with self.lock:
            self.preview_raw = cv2.imencode('.jpg', raw, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes() if raw is not None else None
        if kw.get('film') and kw.get('restyle'):
            self.push('preview', ver=self.preview_ver, size=self.preview_size, boxes=self.boxes_json(), contrast=True,
                      reviewed=self.reviewed, film=self.film_live, has_raw=self.preview_raw is not None, geo=self.film_geo,
                      fkind=self.film_kind, reanalyzed=True, restyle=True)
            return
        if kw.get('film'):
            with self.lock:
                self.boxes = [{'rect': b['rect'], 'on': b.get('on', True), 'state': 'todo' if b.get('on', True) else 'off',
                               'fi': b.get('fi'), 'pv': b.get('pv')} for b in kw['boxes']]
                self.source = None; self.film_live = bool(kw.get('live'))
                self.film_geo = kw.get('geo') or []; self.film_pv = kw.get('pv'); self.film_kind = kw.get('fkind')
            n = sum(1 for b in self.boxes if b['on'])
            npart = len(self.boxes) - n
            if not kw.get('live'):                          # file dalla cartella: si converte gia' tutto
                self.reviewed = False
            elif not n:
                self.reviewed = True
                self.set_status('No frames found. Drag on the preview to draw frames by hand, '
                                'or turn LIGHT/CONTRAST or press NEG to see the film holder better.', 'warn')
            elif kw.get('reanalyzed'):
                self.reviewed = True
                self.set_status(f'{core.quanti(n, "frame")} · {kw.get("fmt") or "film"}. If one is off, drag it: it snaps to the strip line and frame spacing.')
            elif kw.get('auto') and not self.state['controlla']:
                self.reviewed = False; self.pending_scan = True
                self.set_status(f'{core.quanti(n, "frame")} found ({kw.get("fmt") or "film"}). Starting: one pass at '
                                f'{self.state.get("dpi_film", 3200)} dpi for each frame.')
            else:
                self.reviewed = True
                self.set_status((f'SAME ROLL {kw["locked"]}: film base and colours locked · ' if kw.get('locked') else '')
                                + f'{core.quanti(n, "frame")} found ({kw.get("fmt") or "film"})'
                                + (f' + {npart} cut off by the holder (excluded, click to include)' if npart else '')
                                + '. Drag a box to move it (Shift: all), arrows to fine-tune, then SCAN.')
            self.push('preview', ver=self.preview_ver, size=self.preview_size, boxes=self.boxes_json(), contrast=True,
                      reviewed=self.reviewed, film=self.film_live, has_raw=self.preview_raw is not None, geo=self.film_geo,
                      fkind=self.film_kind, reanalyzed=bool(kw.get('reanalyzed')))
            return
        self.film_live = False
        with self.lock:
            self.preview_img = img
            self.boxes = [{'rect': b['rect'], 'on': True, 'state': 'todo', 'whole': bool(b.get('whole'))} for b in kw['boxes']]
            self.bg = kw.get('bg'); self.contrast = kw['dark']
            self.source = (kw['source'], kw['src_dpi']) if kw.get('source') else None
        fondo = 'dark backing found: cut along the real shape' if self.contrast else 'white lid: cut along the real shape'
        area = img.shape[0] * img.shape[1]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        dark = float((gray < 35).mean())
        bg_dark = self.bg is not None and float(self.bg[0]) < 110
        def niente(perche):                                  # (5.34) un'anteprima che non diventa una foto lascia sempre scritto il perche'
            fondo_ = ' '.join(f'{float(x):.0f}' for x in self.bg) if self.bg is not None else '-'
            log_line(f'anteprima senza foto ({"file di inbox" if self.source else "scanner"}): {perche} · riquadri {len(self.boxes)}, fondo Lab {fondo_}, '
                     f'nero {dark:.2f}, vetro {img.shape[1] / PREVIEW_DPI * 25.4:.0f}x{img.shape[0] / PREVIEW_DPI * 25.4:.0f} mm · aspetto l\'utente')
        if kw.get('whole'):                                  # (4.24) foto trascinata gia' ritagliata: e' lei la foto
            self.reviewed = False; self.pending_scan = True
            self.set_status(f'{os.path.basename(str(kw.get("source") or ""))}: already a photo (no glass around it) · '
                            'no cutting, everything else as for a scan. Starting.')
        elif core.QUALITY.get('taglio') == 'vetro':          # (5.34) tutto il vetro: niente da riconoscere
            side_note = self.guess_side(img); via = bool(kw.get('auto') and (not self.state['controlla'] or kw.get('drop')))
            self.reviewed = not via; self.pending_scan = via or self.pending_scan
            self.set_status(f'WHOLE: one picture of the whole glass.{side_note} ' + ('Starting.' if via else 'Press SCAN.'))
        elif dark > 0.12 and not bg_dark:
            self.reviewed = True; ding(False); self.push('ding', ok=False); niente('troppo nero sul vetro')
            self.set_status(f'Odd preview: {int(dark * 100)}% of the glass is black. Was the lid open, or did something move? '
                            'Close the lid and preview again.', 'warn')
        elif not self.boxes:
            self.reviewed = True; ding(False); self.push('ding', ok=False); self.push('pick_hint', auto=bool(kw.get('auto')))
            niente('nessuna foto riconosciuta sul coperchio')
            self.set_status('I could not tell the photos apart from the lid. Just click on each photo in the preview: '
                            'SCN finds its edges and scans it like the others.' + FOGLIO_INTERO, 'warn')
        elif any(b['rect'][1][0] * b['rect'][1][1] > 0.92 * area for b in self.boxes):   # (3.49) prima 0.6: una stampa grande e' normale
            self.reviewed = True; ding(False); self.push('ding', ok=False); niente('un riquadro grande quasi come il vetro')
            self.set_status('One box is almost as big as the glass: the background was not recognised. '
                            'Make sure photos don’t touch the edges and the lid is closed.'
                            + FOGLIO_INTERO, 'warn')
        else:
            side_note = self.guess_side(img)
            what = core.quanti(len(self.boxes), 'back' if self.state['lato'] == 'retro' else 'photo')
            if kw.get('auto') and (not self.state['controlla'] or kw.get('drop')):      # (4.24) i trascinati partono da soli
                self.reviewed = False
                self.set_status(f'Found {what} · {fondo}.{side_note} Starting.')
                self.pending_scan = True                     # parte appena il worker e' libero
            else:
                self.reviewed = True
                self.set_status(f'Found {what} · {fondo}.{side_note} Check the boxes and press SCAN.')
        self.push('preview', ver=self.preview_ver, size=self.preview_size, boxes=self.boxes_json(), contrast=self.contrast,
                  reviewed=self.reviewed)


FOGLIO_INTERO = ' · Is it one sheet as big as the glass? Choose WHOLE in CUT, then press SCAN.'      # (5.34)


def ding(ok=True):
    try:
        import winsound
        winsound.PlaySound('SystemAsterisk' if ok else 'SystemHand', winsound.SND_ALIAS | winsound.SND_ASYNC)
    except Exception:
        pass


def make_thumb(path, name):
    try:
        im = Image.open(path).convert('RGBA')
        im.thumbnail((420, 420))
        bg = Image.new('RGBA', im.size, (0, 0, 0, 0)); bg.alpha_composite(im)
        __import__('upath').scrivi(os.path.join(DIR_MINI, name + '.png'), lambda t: bg.save(t, 'PNG'))
    except Exception:
        log_line(traceback.format_exc())


# ------------------------------------------------------------------ (3.72) rifai scontorno · PDF
# (4.52) CODA DEL LABORATORIO: ogni "apply" si salva davvero, anche se SCN e' occupato in quel momento; alla chiusura
# di SCN si aspetta che i salvataggi in coda finiscano (la foto nuova va in pronte al posto della vecchia)
LAB_Q = []
LAB_STATE = {}
LAB_LOCK = threading.Lock()
LAB_RUN = [False]
LAB_DIRTY = {'name': None, 'asking': False, 'winclose': False}


def _lab_push(nm, st, msg=''):
    LAB_STATE[nm] = st
    try: HUB.push('lab_apply', name=nm, stato=st, msg=msg)
    except Exception: pass


def lab_apply_enqueue(nm, tipo):
    with LAB_LOCK:
        LAB_Q[:] = [x for x in LAB_Q if x[0] != nm] + [(nm, tipo)]    # la regolazione piu' nuova vince
        _lab_push(nm, 'in coda' if LAB_RUN[0] else 'in corso')
        if not LAB_RUN[0]:
            LAB_RUN[0] = True
            threading.Thread(target=_lab_worker, daemon=True).start()
    return LAB_STATE[nm]


def lab_pending():
    return bool(LAB_Q) or LAB_RUN[0]


def _lab_worker():
    try:
        while True:
            with LAB_LOCK:
                if not LAB_Q: LAB_RUN[0] = False; return
            with LAB_LOCK:                              # (4.83) non si aspetta la fine della scansione
                if not LAB_Q: LAB_RUN[0] = False; return
                nm, tp = LAB_Q.pop(0)
            _lab_push(nm, 'in corso')
            log_line(f'laboratorio: salvo {nm} (tipo {tp})')
            r = {}
            try: r = lab_save(nm, tp) or {}
            except Exception:
                log_line('laboratorio: ' + traceback.format_exc()[-600:]); r = {'ok': 0, 'error': 'see log.txt'}
            finally:
                try: core.cutlab_close(nm)
                except Exception: pass
            if r.get('error') == 'busy' and not r.get('ok'):          # SCN si e' occupato proprio adesso: si riprova
                with LAB_LOCK:
                    if not any(x[0] == nm for x in LAB_Q): LAB_Q.insert(0, (nm, tp))
                _lab_push(nm, 'in coda'); time.sleep(1); continue
            if r.get('ok'): _lab_push(nm, 'salvata')
            else: _lab_push(nm, 'errore', str(r.get('error') or r.get('last') or 'not saved'))
    except Exception:
        log_line('laboratorio coda: ' + traceback.format_exc()[-600:]); LAB_RUN[0] = False


ESP_VIA = 'edits made by hand removed: they were made on the old cut'       # (5.32)


def lab_save(nm, tipo):
    """(4.83) SALVA DAL LABORATORIO anche mentre SCN scansiona: prima l'apply aspettava la fine della scansione (e il
    laboratorio non si apriva nemmeno). Il taglio rifatto usa il motore in questo processo sotto lo stesso lucchetto
    della scansione (le due cose non si pestano i piedi: la foto e' gia' in pronte, la scansione scrive foto nuove)."""
    h = HUB
    try:
        with __import__('ritocco').LAVORO: r = core.recut_apply(nm, tipo)      # (5.33) mai insieme a un preset sulla stessa foto: rimetterebbe il taglio di prima
    except Exception:
        log_line(traceback.format_exc()); return {'ok': 0, 'error': 'see log.txt'}
    if not r.get('ok'): return {'ok': 0, 'error': r.get('error')}
    make_thumb(r['path'], nm)
    v = int(time.time() * 1000)
    card = next((x for x in h.results if x['name'] == nm), None)
    if card is not None:
        card.update(note=r['note'], warn=bool(r.get('warn')), v=v, secs=r['secs'], tipo=r.get('tipo'), tipo_det=r.get('tipo_det', ''),
                    forzato=bool(r.get('forzato')))
        if r.get('rest') or r.get('esp_via'): card['rest'] = r.get('rest')      # (5.32) una foto che aveva solo ritocchi esperto torna semplice
    if r.get('esp_via'): h.push('results_reset', results=h.results[:60]); h.set_status(f'{nm}: {ESP_VIA}', 'warn')
    h.push('result_update', name=nm, v=v); h.push('result_note', name=nm, note=r['note'])
    h.push('result_tipo', name=nm, tipo=r.get('tipo'), tipo_det=r.get('tipo_det', ''), forzato=bool(r.get('forzato')))
    threading.Thread(target=core.rebuild_catalog, daemon=True).start()
    return {'ok': 1}


def recut_job(names, backs=True, tipo=None):
    """rifa' lo scontorno delle scansioni date (e dei loro retro), una alla volta; ogni foto rifatta torna nel vassoio"""
    h = HUB; todo = []
    for n in names:
        for m in ((n, LY.back_name(n)) if backs and not LY.is_back(n) else (n,)):                # (5.03)
            if m in todo or not os.path.exists(os.path.join(DIR_PRONTE, m + '.png')): continue
            if m != n and not os.path.exists(os.path.join(core.DIR_GREZZE, LY.raw_name(m))): continue
            todo.append(m)
    if not todo:
        h.set_status(f'Recut: none of these names is in {LY.display_path("cut")}.', 'warn'); return {'ok': 0, 'error': f'not in {LY.DIRS["cut"]}'}   # (5.03)
    if h.busy: return {'ok': 0, 'error': 'busy'}
    h.tool, h.tool_stop = 'Recut', False
    h.set_busy(True)
    with __import__('ritocco').LAVORO: pass            # (5.33) la foto che un preset sta scrivendo finisce prima
    ok, bad, last, via = 0, 0, '', 0
    try:
        for i, n in enumerate(todo, 1):
            if h.tool_stop: break
            h.set_status(f'Recut {i}/{len(todo)} · {n} · cutting it again from its raw scan…')
            try: r = core.recut_apply(n, tipo, ora=tipo is not None)     # (5.33) scelto adesso nella finestra RECUT: vince sul tipo rimasto dal laboratorio
            except Exception:
                log_line(traceback.format_exc()); r = {'ok': False, 'error': 'see log.txt'}
            if not r.get('ok'):
                bad += 1; last = f"{n}: {r.get('error')}"; continue
            ok += 1
            make_thumb(r['path'], n)
            v = int(time.time() * 1000)
            card = next((x for x in h.results if x['name'] == n), None)
            if card is None:
                card = dict(name=n, note='', warn=False, k=0, secs=r['secs'], v=v, retro=LY.mentions_back(n), film=False)   # (5.03)
                h.results.insert(0, card)
            card.update(note=r['note'], warn=bool(r.get('warn')), v=v, secs=r['secs'], tipo=r.get('tipo'), tipo_det=r.get('tipo_det', ''),
                        forzato=bool(r.get('forzato')))
            if r.get('rest') or r.get('esp_via'): card['rest'] = r.get('rest')
            via += bool(r.get('esp_via'))
            h.push('results_reset', results=h.results[:60])
    finally:
        stopped = h.tool_stop; h.tool = None; h.tool_stop = False
        h.set_busy(False)
    msg = f'Recut: {ok} redone' + (f' · {bad} untouched ({last})' if bad else '') + (' · stopped' if stopped else '')
    if ok: msg += ' · old files kept in ' + LY.display_path('before_recut')   # (5.03)
    if via: msg += f' · {ESP_VIA}'                                              # (5.32)
    h.set_status(msg, 'warn' if bad else 'ok')
    if ok: threading.Thread(target=core.rebuild_catalog, daemon=True).start()
    return {'ok': ok, 'bad': bad, 'error': last}


def pdf_job(names, backs=True):
    """un PDF in A4 con le scansioni date, nell'ordine dato; ogni fronte seguito dal suo retro"""
    h = HUB; files = []
    def add(f):
        if os.path.exists(f) and f not in files: files.append(f)
    for n in names:
        fp = film_paths(n) if _re.fullmatch(r'R\d{4}_\d{2,3}', n) else None
        if fp:
            add(fp[1]); continue
        add(os.path.join(DIR_PRONTE, n + '.png'))
        if backs and not LY.is_back(n):                                                       # (5.03)
            for suf in LY.back_suffixes(): add(os.path.join(DIR_PRONTE, n + suf + '.png'))
    if not files:
        return h.set_status(f'PDF: none of these names is in {LY.display_path("cut")}.', 'warn')   # (5.03)
    if h.busy: return
    h.tool, h.tool_stop = 'PDF', False
    h.set_busy(True)
    out = None
    try:
        class _Stop(Exception): pass
        def prog(i, n_):
            if h.tool_stop: raise _Stop()
            h.set_status(f'PDF · page {i}/{n_}…')
        try:
            out, n, skipped = core.export_pdf(files, prog)
        except _Stop:
            return h.set_status('PDF stopped: no file written.', 'warn')
        except Exception:
            log_line(traceback.format_exc())
            return h.set_status('PDF not written: see log.txt', 'err')
    finally:
        h.tool = None; h.tool_stop = False
        h.set_busy(False)
    h.set_status(f'PDF ready: {core.quanti(n, "A4 page")} · {LY.display_path("export")}{os.sep}{os.path.basename(out)}'   # (5.03)
                 + (f' · {core.quanti(len(skipped), "file")} skipped' if skipped else ''), 'warn' if skipped else 'ok')
    try:
        core.open_path(out)
    except Exception: pass


# ------------------------------------------------------------------ retro incerti: scelta manuale del fronte
_cand_cache = {}
_assign_lock = threading.Lock()
_TOLTE = {}                                                  # (5.34) nome -> (posto, scheda, scheda che la seguiva, voce di last_front): per rimetterla dov'era


def schede_via(h, via):
    """(5.34) le schede delle foto cancellate escono dall'elenco di questa sessione, e si ricorda dove stavano"""
    lf = h.state.get('last_front') or []; L = h.results
    for i, r in enumerate(L):
        if r['name'] in via: _TOLTE[r['name']] = (i, r, L[i + 1]['name'] if i + 1 < len(L) else None, next(((k, f, lf) for k, f in enumerate(lf) if f.get('name') == r['name']), None))
    L[:] = [r for r in L if r['name'] not in via]
    if lf: lf[:] = [f for f in lf if f.get('name') not in via]; save_state(h.state)


def schede_torna(h, nomi):
    """(5.34) UNDO: ogni scheda torna al suo posto (prima la foto ricompariva in fondo, sotto l'archivio), e un fronte appena scansionato
    torna fra quelli che aspettano il retro"""
    s = set(nomi); mie = sorted((v for n, v in list(_TOLTE.items()) if n in s or LY.has_front(n) and LY.front_of(n) in s), key=lambda v: -v[0]); lf = h.state.get('last_front')
    for i, r, dopo, f in mie:
        _TOLTE.pop(r['name'], None)
        if any(x['name'] == r['name'] for x in h.results) or not any(os.path.exists(p) for p in film_paths(r['name']) or [os.path.join(DIR_PRONTE, r['name'] + '.png')]): continue
        k = len(h.results) if dopo is None else next((k for k, x in enumerate(h.results) if x['name'] == dopo), min(i, len(h.results)))
        h.results.insert(k, r)
        if f and lf is f[2] and not any(x.get('name') == r['name'] for x in lf): lf.insert(min(f[0], len(lf)), f[1])      # e' ancora la stessa passata
    if any(v[3] for v in mie): save_state(h.state)

def rit_json():
    """(5.33) preset di ritocco: quello delle nuove scansioni e il lavoro in corso, per la pagina"""
    import ritocco
    return dict(modello=ritocco.leggi()['modello'], lavoro=ritocco.stato())


def rit_avvia():
    """(5.33) i preset di ritocco dietro le quinte: mai insieme allo scanner, e la scheda si aggiorna quando la foto e' pronta"""
    import ritocco
    def fatta(nome, r):
        import copie; copie.sveglia()
        make_thumb(r['path'], nome); v = int(time.time() * 1000)
        card = next((x for x in HUB.results if x['name'] == nome), None)
        if card is not None: card.update(v=v, rest=r['summary'])
        HUB.push('ritoccata', name=nome, v=v, rest=r['summary'])
    def prima(nome):
        core.extras_wait(nome)
        if film_paths(nome): HUB.worker._bg_wait()
    def avvisa():
        st = ritocco.stato(); HUB.push('ritocco', rit=rit_json())
        if HUB.busy: return
        if st['lavora']: HUB.set_status(f"Preset {st['nome']}: {min(st['fatti'] + 1, st['totale'])} of {core.quanti(st['totale'], 'photo')}…", 'ok')
        elif st['totale']:
            HUB.set_status(f"Preset {st['nome']}: {st['fatti'] - st['errori']} photo{'s' if st['fatti'] - st['errori'] != 1 else ''} ready." + (f" {st['errori']} not done: see log.txt." if st['errori'] else ''), 'warn' if st['errori'] else 'ok')
    ritocco.OCCUPATO = lambda: bool(HUB.busy); ritocco.FATTA[0] = fatta; ritocco.PRIMA[0] = prima; ritocco.AVVISA[0] = avvisa
    ritocco.spegni(); ritocco.riprendi()


def log_rows(limit=3000):
    """registro.csv (+ righe in attesa) -> le scansioni, dalla piu' recente: data, nome, lato, dpi, misura, tempo, nota,
    e se il file c'e' ancora (le foto spostate in _vecchi restano nel registro ma non si aprono)"""
    rows = []
    for f in (core.REGISTRO, getattr(core, 'REGISTRO_ATTESA', '')):
        if not f or not os.path.exists(f): continue
        try:
            with open(f, newline='', encoding='utf-8-sig', errors='replace') as fh:
                rows += [r for r in csv.reader(fh, delimiter=';') if len(r) >= 4 and r[0][:2] == '20']
        except OSError:
            pass
    def num(x):
        try: return float(x)
        except (TypeError, ValueError): return 0.0
    out = []; seen = set()
    import iptc; mie = iptc.leggi()['foto']; nomi = core.nomi_load()                        # (5.33) titolo ed etichette accanto alla foto
    for r in reversed(rows[-limit:]):
        r = r + [''] * (12 - len(r))
        nm = r[1].strip(); side = r[2].strip().lower()
        film = side.startswith('pellicola')
        if film: fp = film_paths(nm); ok = bool(fp and (os.path.exists(fp[0]) or os.path.exists(fp[1])))
        else: ok = os.path.exists(os.path.join(DIR_PRONTE, nm + '.png'))
        w, hh = num(r[6]), num(r[7])
        out.append({'t': r[0][:19], 'n': nm, 'side': 'film' if film else ('back' if side == 'retro' else 'front'),
                    'kind': side.replace('pellicola ', '') if film else '', 'dpi': int(num(r[3])),
                    'mm': [round(w * 25.4), round(hh * 25.4)] if w and hh else None, 'ang': num(r[8]), 'secs': int(num(r[10])),
                    'note': core.old_it_en(' '.join(r[11].split()))[:240], 'ok': ok, 'again': nm in seen,
                    'tit': '' if side == 'retro' else (mie.get(nm) or {}).get('title') or nomi.get(nm, ''), 'tags': [] if side == 'retro' else (mie.get(nm) or {}).get('keywords') or []})   # (5.01) note dei registri vecchi in inglese
        seen.add(nm)
    return {'rows': out, 'total': len(rows), 'file': core.REGISTRO, 'etichette': iptc.tutte_etichette()}


def film_paths(name):
    """R0001_03 -> (tif, jpg) nella cartella unica della pellicola (o nella vecchia cartella del rullino, se e' ancora li')."""
    m = _re.fullmatch(r'(R\d{4})_\d{2,3}', name or '')
    if not m: return None
    for d in (core.DIR_PELLICOLA, os.path.join(core.DIR_PELLICOLA, m.group(1))):
        if os.path.exists(os.path.join(d, name + '.jpg')) or os.path.exists(os.path.join(d, name + '.tif')):
            return os.path.join(d, name + '.tif'), os.path.join(d, name + '.jpg')
    return os.path.join(core.DIR_PELLICOLA, name + '.tif'), os.path.join(core.DIR_PELLICOLA, name + '.jpg')


def archive_cards(n=10):
    """(4.68) le schede delle foto gia' pronte in archivio (SCANSIONI\\pronte), le piu' recenti prima"""
    seen = {r['name'] for r in HUB.results}
    try:
        fs = [(e.stat().st_mtime, e.name[:-4]) for e in os.scandir(DIR_PRONTE)
              if e.is_file() and e.name.lower().endswith('.png') and not e.name.startswith('_')
              and not LY.is_to_check(e.name) and not LY.is_orphan_back(e.name)]   # (5.03)   # (4.76) i retro da abbinare stanno nel loro blocco
    except OSError:
        fs = []
    fs.sort(reverse=True)
    tipi = core.tipi_load(); out = []
    for mt, nm in fs:
        if nm in seen: continue
        r = dict(name=nm, note='', warn=False, k=0, secs=0, v=int(mt * 1000), retro=LY.mentions_back(nm),   # (5.03)
                 film=bool(_re.match(r'R\d{4}_\d', nm)), archivio=True)
        tp = tipi.get(nm) or {}
        if tp.get('tipo'): r['tipo'] = tp['tipo']; r['tipo_det'] = core.old_it_en(tp.get('dettaglio', '')); r['forzato'] = bool(tp.get('chiesto'))   # (5.01) _tipi.json vecchi
        if os.path.exists(os.path.join(core.DIR_ORIG, nm + '.json')) or os.path.exists(os.path.join(core.DIR_REST, nm + '.json')): r['rest'] = 'restored copy'
        if len(out) < 12:                              # (4.76) la lettura gia' fatta, sotto la scheda come nella sessione
            try: r['note'] = core.card_note(nm)
            except Exception: pass
        out.append(r)
        if n and len(out) >= n: break
    ph, bk = folder_stats()[0], backs_count()
    return {'items': out, 'total': len(fs), 'photos': ph, 'backs': bk}   # (4.82) stessi numeri dell'intestazione


def ensure_thumb(name):
    if not os.path.exists(os.path.join(DIR_MINI, name + '.png')):
        fp = film_paths(name)
        f = fp[1] if fp else os.path.join(DIR_PRONTE, name + '.png')
        if os.path.exists(f): make_thumb(f, name)

def front_mask(name):
    return core.front_mask(name)

def back_sig(name):
    im = Image.open(os.path.join(DIR_PRONTE, name + '.png')); dpi = int(round(float(im.info.get('dpi', (400, 400))[0])))
    rgba = np.array(im.convert('RGBA')); bgr = cv2.cvtColor(np.ascontiguousarray(rgba[..., :3]), cv2.COLOR_RGB2BGR)
    return engine.shape_signature(bgr, np.ascontiguousarray(rgba[..., 3]), dpi)

def recent_fronts(n=24):
    names = [f['name'] for f in HUB.state.get('last_front', [])]
    try:
        with open(core.REGISTRO, encoding='utf-8') as fh:
            rows = list(csv.reader(fh, delimiter=';'))
        for r in reversed(rows):
            if len(names) >= n: break
            if len(r) > 2 and r[2] == 'fronte' and r[1] not in names: names.append(r[1])
    except Exception:
        pass
    return [x for x in names if os.path.exists(os.path.join(DIR_PRONTE, x + '.png'))]

def just_scanned(n=16, gap_h=2.0):
    """i fronti dell'ultima sessione di scansione (dal piu' recente): quelli dell'ultimo giro + quelli scansionati
    entro ~2 ore dall'ultimo fronte del registro"""
    names = [f['name'] for f in HUB.state.get('last_front', [])]
    try:
        with open(core.REGISTRO, encoding='utf-8', errors='replace') as fh:
            rows = [r for r in csv.reader(fh, delimiter=';') if len(r) > 2 and r[2] == 'fronte' and r[1].startswith('CS_')
                    and '..' not in r[1]]
        last = None
        for r in reversed(rows):
            try: t = datetime.datetime.fromisoformat(r[0])
            except Exception: continue
            if last is None: last = t
            if (last - t).total_seconds() > gap_h * 3600 or len(names) >= n: break
            if r[1] not in names: names.append(r[1])
    except Exception:
        pass
    return [x for x in names if os.path.exists(os.path.join(DIR_PRONTE, x + '.png'))][:n]

def candidates(back):
    fresh = just_scanned()
    key = (back, tuple(fresh))
    if key in _cand_cache: return _cand_cache[key]
    bs = back_sig(back); bh, bw = bs['mask'].shape; P = engine.SIG_PX_MM; out = []
    pool = list(fresh) + [x for x in recent_fronts() if x not in fresh]
    # più tutte le foto della cartella con misure compatibili (le più simili per formato)
    extra = []
    for fn in core.folder_fronts():
        if fn in pool: continue
        m = front_mask(fn)
        if m is None: continue
        fh, fw = m.shape
        dd = min(abs(fw - bw) + abs(fh - bh), abs(fw - bh) + abs(fh - bw)) / P
        if dd <= 6: extra.append((dd, fn))
    pool += [fn for _, fn in sorted(extra)[:30]]
    for fn in pool:
        if fn == back: continue                                        # (5.33) una foto non e' il retro di se stessa
        m = front_mask(fn)
        if m is None: continue
        fh, fw = m.shape
        ok_size = (abs(fw - bw) / P <= 3 and abs(fh - bh) / P <= 3) or (abs(fw - bh) / P <= 3 and abs(fh - bw) / P <= 3)
        mm, k = engine.compare_back({'mask': m}, bs) if ok_size else (1e9, 0)
        out.append(dict(front=fn, mm=None if mm >= 1e8 else round(float(mm), 3), k=int(k),
                        has_back=os.path.exists(os.path.join(DIR_PRONTE, LY.back_name(fn) + '.png')),   # (5.03)
                        size='%.1f × %.1f mm' % (fw / P, fh / P)))
        ensure_thumb(fn)
    # prima i fronti appena scansionati (dal piu' recente), poi gli altri dal piu' simile; il piu' simile in assoluto
    # ha comunque il bollino
    rank = {fn: i for i, fn in enumerate(fresh)}
    for c in out: c['fresh'] = c['front'] in rank
    good = [c['mm'] for c in out if c['mm'] is not None]
    best = min(good) if good else None
    for c in out: c['best'] = best is not None and c['mm'] == best
    out.sort(key=lambda c: (0, rank[c['front']]) if c['fresh'] else (1, c['mm'] is None, c['mm'] or 0))
    _cand_cache[key] = out
    _cand_cache[back] = out
    return out

def _move_set(a, b):
    """rinomina png, contorni, scansione grezza e miniatura da a a b"""
    for d, suf in ((DIR_PRONTE, '.png'), (DIR_PRONTE, LY.get('outline')), (DIR_PRONTE, '.svg'), (core.DIR_GREZZE, LY.get('raw') + '.png'), (DIR_MINI, '.png')):   # (5.03)
        src = os.path.join(d, a + suf)
        if os.path.exists(src): os.replace(src, os.path.join(d, b + suf))
    core.rename_orig(a, b)

def back_to_front(back):
    """(4.84) "THIS IS NOT A BACK": SCN l'ha preso per un retro ma e' una foto (o un documento) a se'. Diventa una foto con
    il suo numero CS nuovo: file, scansione grezza, originale e miniatura cambiano nome, il registro lo scrive, la scheda
    non e' piu' "da abbinare". Il numero si prende dopo quelli gia' riservati da una scansione in corso."""
    with _assign_lock, core.FILE_LOCK:
        n = max(folder_stats()[1], int(HUB.state.get('counter') or 0)) + 1
        new = f'CS_{n:04d}'
        while os.path.exists(os.path.join(DIR_PRONTE, new + '.png')):
            n += 1; new = f'CS_{n:04d}'
        HUB.state['counter'] = n; save_state(HUB.state)
        _move_set(back, new)
        try: os.remove(os.path.join(DIR_MINI, new + '.png'))
        except OSError: pass
        make_thumb(os.path.join(DIR_PRONTE, new + '.png'), new)
        core.registro_append([datetime.datetime.now().isoformat(timespec='seconds'), new, 'fronte', '', '', '', '', '', '', 0, '',
                              f'not a back: photo on its own (prima: {back})'])
        v = int(time.time() * 1000)
        for r in HUB.results:
            if r['name'] == back: r.update(name=new, note='not a back: photo on its own', warn=False, v=v, retro=False, vecchio=False)
        _cand_cache.clear()
        HUB.push('results_reset', results=HUB.results[:60]); HUB.push('counter', counter=folder_stats()[0], backs=backs_count())
    # il restauro era fatto come per un retro (carta e inchiostro): si rifa' come per una foto, dall'originale
    def _redo():
        try:
            if os.path.exists(os.path.join(core.DIR_ORIG, new + '.json')):
                core.rest_apply(new, core.rest_params(new)); make_thumb(os.path.join(DIR_PRONTE, new + '.png'), new)
                HUB.push('result_update', name=new, v=int(time.time() * 1000))
        except Exception:
            log_line('non e\' un retro, restauro: ' + traceback.format_exc()[-400:])
        core.rebuild_catalog()
    threading.Thread(target=_redo, daemon=True).start()
    log_line(f'{back} non e\' un retro: ora {new}')
    return new


def front_to_back(name, front, k):
    """(5.33) il contrario di "THIS IS NOT A BACK" (idea di depahk, #14): una foto che in realta' e' il retro di un'altra. Diventa un retro
    da abbinare e poi passa dalla strada di sempre (assign_back). Quello che ci avevi scritto (nome, etichette, dati) va al fronte, dove
    il fronte non ha niente di suo. -> (nome nuovo, '') o (None, perche' no)"""
    import cestino, iptc
    if not _re.fullmatch(r'CS_\d{4,}', name) or not _re.fullmatch(r'CS_\d{4,}', front or '') or name == front: return None, 'choose the photo it is the back of'
    if not os.path.exists(os.path.join(DIR_PRONTE, front + '.png')): return None, 'that photo is no longer there'
    if any(os.path.exists(os.path.join(DIR_PRONTE, name + s_ + '.png')) for s_ in LY.back_suffixes()): return None, 'this photo has a back of its own: move that one first'
    with _assign_lock, core.FILE_LOCK:
        i = 0; t = datetime.datetime.now().strftime('%H%M%S'); tmp = LY.orphan_back_name(t)
        while os.path.exists(os.path.join(DIR_PRONTE, tmp + '.png')): i += 1; tmp = LY.orphan_back_name(t, i)
        try: _move_set(name, tmp)
        except OSError:                                            # aperta in un altro programma: tutto come prima
            log_line(f'{name} retro di {front}: ' + traceback.format_exc()[-300:]); _move_set(tmp, name); return None, 'the file is open in another program: close it and try again'
        for r in HUB.results:
            if r['name'] == name: r['name'] = tmp
    try: new = assign_back(tmp, front, k)
    except Exception:
        log_line(f'{name} retro di {front}: ' + traceback.format_exc()[-300:])
        with _assign_lock, core.FILE_LOCK:
            _move_set(tmp, name)
            for r in HUB.results:
                if r['name'] == tmp: r['name'] = name
        return None, 'the file is open in another program: close it and try again'
    HUB.state['last_front'] = [f for f in HUB.state.get('last_front', []) if f.get('name') != name]; save_state(HUB.state)
    try:
        o = cestino._stacca([name]); nn = core.nomi_load()
        if (o.get('nomi') or {}).get(name) and not nn.get(front): core.nomi_set({front: o['nomi'][name]})
        mio = (o.get('iptc') or {}).get(name)
        if mio:
            with iptc._L:
                d = iptc.per_scrivere(); f = d['foto'].setdefault(front, {})
                for c, v in mio.items():
                    if isinstance(v, list) and isinstance(f.get(c), list): f[c] = f[c] + [x for x in v if x not in f[c]]
                    elif not f.get(c): f[c] = v
                iptc._salva(d)
            iptc.controlla([front])
    except Exception: log_line(f'{name} retro di {front}, dati: ' + traceback.format_exc()[-400:])
    log_line(f'{name} e\' il retro di {front}: ora {new}')
    def _redo():                                                   # il restauro da foto diventa quello da retro (carta e inchiostro), dall'originale
        try:
            if os.path.exists(os.path.join(core.DIR_ORIG, new + '.json')):
                core.rest_apply(new, core.rest_params(new)); make_thumb(os.path.join(DIR_PRONTE, new + '.png'), new); HUB.push('result_update', name=new, v=int(time.time() * 1000))
        except Exception: log_line('retro scelto a mano, restauro: ' + traceback.format_exc()[-400:])
    threading.Thread(target=_redo, daemon=True).start()
    return new, ''


def assign_back(back, front, k):
    """collega il retro al fronte scelto: lo gira, lo rinomina FRONTE_retro, aggiorna registro e vassoio.
    Se quel fronte aveva già un retro, i due si scambiano il nome (utile quando due retro sono invertiti)."""
    with _assign_lock, core.FILE_LOCK:
        new = LY.back_name(front) if front else LY.orphan_back_name(datetime.datetime.now().strftime('%H%M%S'))   # (5.03)
        if new == back:                                   # confermato così com'è
            for r in HUB.results:
                if r['name'] == back: r.update(note='confirmed by hand', warn=False)
            HUB.push('results_reset', results=HUB.results[:60]); return new
        displaced = None
        if os.path.exists(os.path.join(DIR_PRONTE, new + '.png')):
            displaced = back + '__scambio'; _move_set(new, displaced)
        src = os.path.join(DIR_PRONTE, back + '.png'); dst = os.path.join(DIR_PRONTE, new + '.png')
        try:
            im = Image.open(src); dpi = im.info.get('dpi', (400, 400))
            im.load(); keep = _keep_text(im)
            if k: im = im.transpose({1: Image.ROTATE_270, 2: Image.ROTATE_180, 3: Image.ROTATE_90}[k])
            __import__('upath').scrivi(dst, lambda t: im.save(t, 'PNG', dpi=dpi, pnginfo=keep))
            for i in range(20):                           # (5.33) su Windows un antivirus lo tiene aperto un attimo
                try: os.remove(src); break
                except PermissionError:
                    if i == 19: raise
                    time.sleep(.1)
        except Exception:                                 # (5.33) non riuscito: tutto come prima, anche il retro che c'era gia'
            if os.path.exists(src):
                if os.path.exists(dst): os.remove(dst)
                if displaced: _move_set(displaced, new)
            raise
        had_svg = False
        for suf in (LY.get('outline'), '.svg'):   # (5.03)
            p = os.path.join(DIR_PRONTE, back + suf)
            if os.path.exists(p): os.remove(p); had_svg = True
        try:
            a = np.array(im.convert('RGBA'))[..., 3]
            if (core.QUALITY.get('svg') or had_svg) and (a < 255).any(): engine.mask_to_svg(a, float(dpi[0]), dst[:-4] + LY.get('outline'))   # (5.03)
        except Exception:
            log_line(traceback.format_exc())
        g = os.path.join(core.DIR_GREZZE, LY.raw_name(back))                             # (5.03)
        if os.path.exists(g): os.replace(g, os.path.join(core.DIR_GREZZE, LY.raw_name(new)))
        core.rename_orig(back, new)                       # (3.63) l'originale prima del restauro segue il retro
        if k: core.rotate_extras(new, {1: 3, 2: 2, 3: 1}[k])
        mini = os.path.join(DIR_MINI, back + '.png')
        if os.path.exists(mini): os.remove(mini)
        make_thumb(dst, new)
        if displaced: _move_set(displaced, back)          # il vecchio retro prende il nome "da verificare"
        mm = next((c['mm'] for c in _cand_cache.get(back, []) if c['front'] == front), None)
        note = (f'matched by hand to {front}' + (f' · edge difference {mm:.2f} mm' if mm is not None else '')) if front else 'no front: set aside'
        core.registro_append([datetime.datetime.now().isoformat(timespec='seconds'), new, 'retro', '', '', '', '', '', '', k * 90, '', note + f' · previous name: {back}'])   # (5.01) nota in inglese, pezzo a se' (si traduce)
        if front:
            for f in HUB.state.get('last_front', []):
                if f['name'] == front: f['abbinato'] = True
            save_state(HUB.state)
        v = int(time.time() * 1000)
        for r in HUB.results:
            if r['name'] == back: r.update(name=new, note=note, warn=not front, v=v, retro=True)
        if displaced:
            for r in HUB.results:
                if r['name'] == new and r['note'] != note:
                    r.update(name=back, note='swapped: to check', warn=True, v=v); break
            if not any(r['name'] == back for r in HUB.results):
                HUB.results.insert(0, dict(name=back, note='swapped: to check', warn=True, k=0, secs=0, v=v, retro=True))
        _cand_cache.clear()
        HUB.push('results_reset', results=HUB.results[:60]); HUB.push('counter', counter=folder_stats()[0], backs=backs_count())
        return new


HUB = Hub()
_doc_lock = threading.Lock()   # controllo di busy e comando sul documento insieme, anche da due finestre


def _pan_spingi(q, tipo, **d):
    """(5.34) un messaggio dei pannelli staccati: None = a tutte le finestre, 'scn' = alla finestra principale (l'ultima aperta), se no a quella sola"""
    if q is None: HUB.push(tipo, **d); return True
    with HUB.lock:
        if q == 'scn': q = next((c for c in reversed(HUB.clients) if not getattr(c, 'pannello', None)), None)
        if q is None: return False
        q.put(json.dumps({'kind': tipo, **d}, default=float)); return True


import pannelli
PANNELLI = pannelli.Registro(_pan_spingi, lambda: HUB.state, lambda: save_state(HUB.state))


def _on_extra(name, summ):
    """(3.58) la copia restaurata e' pronta: la scheda nel vassoio mostra il tasto del confronto prima/dopo"""
    for r in HUB.results:
        if r.get('name') == name: r['rest'] = summ or 'restored copy'
    HUB.push('restored', name=name, rest=summ or 'restored copy')
core.ON_EXTRA = _on_extra


def rest_thumb(name):
    """(3.59) miniatura della copia restaurata per la scheda nel vassoio (rifatta se la copia e' piu' nuova: rotazioni)"""
    src = os.path.join(core.DIR_REST, name + '.png')
    if not os.path.exists(src):                   # (3.60) la foto restaurata e' quella in pronte: miniatura di sempre
        ensure_thumb(name); f = os.path.join(DIR_MINI, name + '.png')
        return f if os.path.exists(f) else None
    d = LY.path(core.OUT, 'thumbs_restored'); os.makedirs(d, exist_ok=True)   # (5.03)
    dst = os.path.join(d, name + '.png')
    if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
        try:
            im = Image.open(src).convert('RGBA'); im.thumbnail((420, 420))
            bg = Image.new('RGBA', im.size, (0, 0, 0, 0)); bg.alpha_composite(im); __import__('upath').scrivi(dst, lambda t: bg.save(t, 'PNG'))
        except Exception:
            log_line(traceback.format_exc()); return None
    return dst


def view_jpeg(name, src, w):
    """foto intera rimpicciolita su fondo scuro, per il confronto: src 'orig' (pronte) o 'rest' (restaurate)"""
    # (3.60) originale in 'originali' e restaurata in 'pronte'; le foto della 3.58-3.59: originale in pronte, copia in restaurate
    fp = film_paths(name)
    if fp: f = fp[1] if src == 'rest' else core.rest_files(name)[1][:-4] + '.jpg'     # (5.32) pellicola: il JPG di adesso e quello com'era
    else: f = os.path.join(core.DIR_REST if src == 'rest' else core.DIR_ORIG, name + '.png')
    if not os.path.exists(f): f = fp[1] if fp else os.path.join(DIR_PRONTE, name + '.png')
    if not os.path.exists(f): return None
    # (5.0) il confronto riaperto (o la stessa foto chiesta di nuovo) non rifa' tutto: si tiene l'ultima manciata di JPEG,
    # riconosciuti da file, data di modifica, peso e misura (un file cambiato ha un'altra chiave e si rifa')
    try:
        st = os.stat(f); key = (f, st.st_mtime_ns, st.st_size, w)
    except OSError: key = None
    with _VIEW_LOCK:
        if key is not None and key in _VIEW_CACHE:
            _VIEW_CACHE.move_to_end(key); return _VIEW_CACHE[key]
    import io
    if f.endswith('.png'):                                 # (5.34) OpenCV legge e rimpicciolisce in un terzo del tempo; e' lo stesso rimpicciolimento dell'anteprima di EDIT
        g, a, _dpi, _gr = core.png8(f); k = min(1.0, w / max(g.shape[:2]))
        if k < 1: g, a = (cv2.resize(z, (max(1, round(g.shape[1] * k)), max(1, round(g.shape[0] * k))), interpolation=cv2.INTER_AREA) for z in (g, a))
        data = core.su_scuro(g, a, 90)
    else:
        im = Image.open(f).convert('RGBA'); im.thumbnail((w, w), Image.LANCZOS)
        bg = Image.new('RGBA', im.size, (34, 34, 34, 255)); bg.alpha_composite(im)
        b = io.BytesIO(); bg.convert('RGB').save(b, 'JPEG', quality=90); data = b.getvalue()
    if key is not None:
        with _VIEW_LOCK:
            _VIEW_CACHE[key] = data
            while len(_VIEW_CACHE) > 12: _VIEW_CACHE.popitem(last=False)
    return data


_VIEW_CACHE = __import__('collections').OrderedDict()     # (5.0) vedi view_jpeg
_VIEW_LOCK = threading.Lock()


def pump():
    while True:
        kind, kw = HUB.worker.ui.get()
        try:
            HUB.on_worker(kind, kw)
        except Exception:
            log_line(traceback.format_exc())


def on_health(state, name):
    altro = name != HUB.scanner_name
    HUB.health, HUB.scanner_name = state, name
    if altro and name:                                   # (5.33) risoluzioni e colore di questo scanner, non di quello di prima
        HUB.limita(); HUB.sync_film(); HUB.push('device', device=HUB.device_json()); HUB.push('settings', settings=HUB.settings())
    HUB.push('health', state=state, scanner=name)


# ------------------------------------------------------------------ HTTP
def _no_home(t):
    """(5.0) privacy del report: la cartella dell'utente diventa ~ (il nome dell'account non parte). (5.31) vale per
    TUTTI i file del report (log compresi, prima partivano cosi' com'erano) e copre anche i percorsi scritti in JSON
    (barre doppie), con le barre al contrario, il nome dell'account da solo e il nome del computer. Il log su disco non
    si tocca: si pulisce solo la copia che va nel report."""
    try:
        fl = re.I if os.name == 'nt' else 0
        home = os.path.expanduser('~').rstrip('\\/')
        if len(home) >= 4:                               # '/' o 'C:' : niente da togliere
            for h in sorted({home, home.replace('\\', '/'), home.replace('/', '\\'), home.replace('\\', '\\\\'),
                             home.replace('/', '\\\\')}, key=len, reverse=True):
                t = re.sub(re.escape(h) + r'(?![\w.-])', '~', t, flags=fl)
        names = set()
        try:
            import getpass; names.add(getpass.getuser())
        except Exception: pass
        names.add(os.path.basename(home)); names.add(os.environ.get('USERNAME') or ''); names.add(os.environ.get('USER') or '')
        def drop(n, tag, f):
            if len(n) >= 5:                              # nome lungo: dovunque compaia come parola
                return re.sub(r'(?<![\w-])' + re.escape(n) + r'(?![\w-])', tag, t_[0], flags=f)
            # nome corto ('max', 'ale'): solo dentro un percorso o un indirizzo, per non rovinare parole del log
            return re.sub(r'(?<=[\\/@])' + re.escape(n) + r'(?=[\\/:]|\b)', tag, t_[0], flags=f)
        t_ = [t]
        for n in sorted({n for n in names if n and len(n) >= 3}, key=len, reverse=True):
            t_[0] = drop(n, '<user>', fl)
        import platform
        pc = platform.node() or os.environ.get('COMPUTERNAME') or ''
        if len(pc) >= 3: t_[0] = drop(pc, '<pc>', re.I)
        t = t_[0]
    except Exception: pass
    return t


def _scrub_file(b):
    """(5.31) un file di testo del report, con _no_home applicato"""
    return _no_home(b.decode('utf-8', 'replace')).encode('utf-8')


def make_report(dest=None, commento=None):
    """(4.17) BETA: un file solo da mandare quando qualcosa non va. Dentro: log, sistema, scanner, impostazioni,
    diagnosi se c'e'. Niente foto e niente testi letti dalle foto. (4.31) dest: cartella; commento: il testo di chi
    manda il report (va nello zip come commento.txt)."""
    import zipfile, platform
    out = os.path.join(dest or os.path.dirname(core.OUT), f'SCN_report_{datetime.datetime.now():%Y%m%d_%H%M%S}.zip')   # (4.24) accanto a SCANSIONI
    info = [f'SCN {VERSION}  codice {CODE}', f'creato {datetime.datetime.now():%Y-%m-%d %H:%M:%S}',
            f'sistema {platform.platform()}  {macchina.descrivi()}  core {os.cpu_count()}',
            f'python {sys.version.split()[0]}  {sys.executable}', f'cartella {HERE}']
    for mod in ('numpy', 'cv2', 'PIL', 'onnxruntime', 'webview', 'rapidocr'):
        try: info.append(f'  {mod} {getattr(__import__(mod), "__version__", "ok")}')
        except Exception as e: info.append(f'  {mod} --  {type(e).__name__}')
    try:
        st = HUB.state if HUB else {}
        info.append(f'scanner {json.dumps(st.get("scanner"), ensure_ascii=False)}  modo {st.get("supporto")}/{st.get("tipo")}')
        info.append(f'occupato {HUB.busy}  pronto {HUB.ready}  stato: {getattr(HUB, "status", "")}')
    except Exception as e: info.append(f'stato non leggibile: {e}')
    try:
        import deep; ds = deep.status(); info.append(f'lettura {ds.get("level")}  installati {ds.get("installed")}')
    except Exception: pass
    try:
        du = __import__('shutil').disk_usage(HERE); info.append(f'spazio libero {du.free // 2**30} GB su {du.total // 2**30} GB')
    except Exception: pass
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('sistema.txt', _no_home('\n'.join(info) + '\n'))    # (5.0) la cartella dell'utente diventa ~ (niente nome dell'account)
        if commento: z.writestr('commento.txt', commento)
        for f, cap in ((core.LOG, 3 * 2**20), (os.path.join(HERE, 'log_vecchio.txt'), 2**20)):
            try:
                with open(f, 'rb') as fh:
                    fh.seek(max(0, os.path.getsize(f) - cap)); z.writestr(os.path.basename(f), _scrub_file(fh.read()))   # (5.31)
            except OSError: pass
        for f in (core.STATE, os.path.join(HERE, 'diagnosi.txt'), os.path.join(HERE, 'twain_sonda.json'),
                  os.path.join(HERE, 'velocita_scanner.json'),
                  os.path.join(HERE, 'avvio.log'), os.path.join(HERE, 'install.log')):   # (4.61) Mac: avvio e installazione
            try:
                if os.path.isfile(f) and os.path.getsize(f) < 4 * 2**20:
                    with open(f, 'rb') as fh: z.writestr(os.path.basename(f), _scrub_file(fh.read()))      # (5.31) anche questi
            except OSError: pass
    return out


# ------------------------------------------------------------------ (4.31) REPORT DENTRO L'APP
# Il report va a un piccolo "postino" (Google Apps Script sull'account del team di SCN (the SCN team), 5.0) che spedisce la mail con lo zip in
# allegato: nell'app non c'e' nessun indirizzo e nessuna password, solo l'indirizzo del postino e una chiave.
REPORT_URL = ''                                   # https://script.google.com/macros/s/.../exec (vuoto = solo coda locale)
REPORT_KEY = ''                                   # (5.31) la chiave non sta piu' nel codice pubblico: e' in report.json (solo nei pacchetti)
REPORT_DIR = os.path.join(HERE, '.report_coda')   # i report non ancora spediti (senza internet): ripartono all'avvio
RUN_MARK = os.path.join(HERE, '.in_corso')        # c'e' mentre SCN e' aperto: se all'avvio c'e' gia', l'ultima volta si e' chiuso male
CRASH_PREV = False
_REP_LOCK = threading.Lock()


def _report_cfg():
    try:
        with open(os.path.join(HERE, 'report.json'), encoding='utf-8') as fh: return json.load(fh) or {}
    except Exception: return {}


def _report_url():
    u = _report_cfg().get('url')
    return u if isinstance(u, str) and u.startswith('https://') else REPORT_URL


def _report_key():
    k = _report_cfg().get('key')
    return k if isinstance(k, str) and k else REPORT_KEY


def _report_post(meta, zpath):
    """spedisce un report (meta + zip) al postino -> (ok, errore)"""
    import base64, urllib.request
    url = _report_url()
    if not url: return False, 'postino non configurato'
    with open(zpath, 'rb') as fh: raw = fh.read()
    body = dict(meta, key=_report_key(), name=os.path.basename(zpath), zip=base64.b64encode(raw).decode('ascii'))
    req = urllib.request.Request(url, data=json.dumps(body).encode('utf-8'), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: ans = r.read().decode('utf-8', 'replace')
        try: j = json.loads(ans)
        except Exception: return False, 'risposta strana dal postino: ' + ans[:120]
        return bool(j.get('ok')), j.get('error') or ''
    except Exception as e:
        return False, '%s: %s' % (type(e).__name__, e)


def send_report(commento, contatto='', crash=False):
    """il tasto REPORT: zip (log, sistema, commento) -> mail al team di SCN (the SCN team). Senza internet resta in coda e riparte da solo. (5.0) Senza destinazione configurata: zip salvato accanto all'archivio."""
    import platform
    commento = (commento or '').strip()[:8000]; contatto = (contatto or '').strip()[:200]
    head = (f'SCN {VERSION} · {platform.platform()} · {datetime.datetime.now():%Y-%m-%d %H:%M}'
            + (' · DOPO UNA CHIUSURA IMPROVVISA' if crash else '') + (f'\ncontatto: {contatto}' if contatto else ''))
    if not _report_url():
        # (5.0) nessuna destinazione configurata (niente report.json, REPORT_URL vuoto): niente coda e niente promesse.
        # Lo stesso zip del tasto /api/report, accanto all'archivio, e si apre la cartella: chi l'ha avuto lo manda a chi
        # gli ha dato SCN. Vale anche per il report dopo una chiusura improvvisa.
        with _REP_LOCK:
            f = make_report(None, head + '\n\n' + (commento or '(nessun commento)') + '\n')
        log_line('report salvato come file (nessuna destinazione configurata): ' + os.path.basename(f))
        try: core.open_path(os.path.dirname(f))
        except Exception: pass
        return {'ok': True, 'sent': False, 'saved': True, 'file': os.path.basename(f), 'path': f, 'folder': os.path.dirname(f)}
    os.makedirs(REPORT_DIR, exist_ok=True)
    with _REP_LOCK:
        f = make_report(REPORT_DIR, head + '\n\n' + (commento or '(nessun commento)') + '\n')
        meta = {'version': VERSION, 'os': platform.platform(), 'machine': macchina.descrivi(), 'comment': commento,
                'contact': contatto, 'crash': bool(crash), 'when': datetime.datetime.now().isoformat(timespec='seconds')}
        with open(f[:-4] + '.json', 'w', encoding='utf-8') as fh: json.dump(meta, fh, ensure_ascii=False)
        ok, err = _report_post(meta, f)
        if ok:
            for x in (f, f[:-4] + '.json'):
                try: os.remove(x)
                except OSError: pass
            log_line('report spedito' + (' (dopo una chiusura improvvisa)' if crash else ''))
            return {'ok': True, 'sent': True}
        log_line('report in coda (riparte da solo): ' + err)
        return {'ok': True, 'sent': False, 'queued': True, 'error': err, 'file': os.path.basename(f)}


# ------------------------------------------------------------------ (5.29) AVVISO DI AGGIORNAMENTO
# All'avvio una sola domanda a GitHub: qual e' l'ultima Release pubblica di SCN. Non si manda niente (nessun dato, nessuna
# statistica): e' la stessa richiesta che fa un browser aprendo la pagina. Se c'e' una versione piu' nuova, la pagina mostra
# un avviso con DOWNLOAD (lo zip giusto per questo sistema, nel browser) e LATER. Si spegne nella finestra SCANNER (updates).
UPDATE = {}
# (5.32) INSTALLAZIONE DA SOLA (aggiorna.py), solo se accesa in SETTINGS > updates. AGG: a che punto e', per la finestra.
# Di serie SCN avvisa soltanto: un clic su UPDATE la scarica, la controlla e la installa; accesa "install by itself" lo fa da solo
# quando SCN si chiude. _AGG_REL: la Release trovata, _AGG_CHIESTA: l'ha chiesta chi usa SCN col tasto.
AGG = {'fase': '', 'perc': None, 'testo': ''}
_AGG_REL, _AGG_CHIESTA, _AGG_PUO = [None], [False], [0.0, None]


def _vtuple(v):
    try: return tuple(int(x) for x in re.findall(r'\d+', str(v))[:3])
    except Exception: return (0,)


def check_update():
    """chiede a GitHub l'ultima Release; se e' piu' nuova di questa, la ricorda e avvisa la pagina"""
    import aggiorna
    if not HUB.state.get('aggiorna', True): return
    try: j = aggiorna.ultima()
    except Exception as e:
        log_line('aggiornamenti: nessuna risposta (%s)' % type(e).__name__); return
    tag = str(j.get('tag_name') or '')
    if not re.fullmatch(r'[vV]?\d+(\.\d+){1,2}', tag) or j.get('draft') or j.get('prerelease') or _vtuple(tag) <= _vtuple(VERSION): return
    p = aggiorna.posto(); asset = aggiorna.scegli(j, p['tipo'] if p else None)
    url = str((asset or {}).get('browser_download_url') or ''); page = str(j.get('html_url') or '')
    if not page.startswith('https://github.com/criticalhitclub/SCN/'): page = 'https://github.com/criticalhitclub/SCN/releases/latest'
    if not url.startswith('https://github.com/criticalhitclub/SCN/'): url = page
    v = re.sub(r'^[vV]', '', tag)
    si = bool(asset and p and aggiorna.impronta(asset) and not aggiorna.puo(p))       # si puo' fare con un clic? se no resta DOWNLOAD
    _AGG_REL[0] = (j, asset) if si else None
    UPDATE.clear(); UPDATE.update(version=v, url=url, page=page)
    log_line('aggiornamenti: c\'e\' SCN ' + v)
    HUB.push('update', **UPDATE)
    if si and HUB.state.get('aggiorna_auto'):
        if HUB.state.get('agg_salta') == v: log_line('aggiornamenti: questa versione non si e\' installata, da sola non si riprova')
        else: prepara_update(j, asset)


def agg_json():
    if _AGG_PUO[1] is None or time.time() - _AGG_PUO[0] > 600:      # la prova di scrittura nella cartella di SCN: non a ogni messaggio
        try:
            import aggiorna
            p = aggiorna.posto(); _AGG_PUO[:] = [time.time(), {'puo': bool(p), 'perche': aggiorna.puo(p)}]
        except Exception as e: _AGG_PUO[:] = [time.time(), {'puo': False, 'perche': str(e)[:200]}]
    return dict(AGG, **_AGG_PUO[1], trovata=bool(_AGG_REL[0]), chiesta=_AGG_CHIESTA[0])


def agg_dico(fase, testo='', perc=None):
    AGG.update(fase=fase, testo=testo, perc=perc); HUB.push('agg', agg=agg_json())


_AGG_LOCK = threading.Lock()


def prepara_update(rel, asset, chiesta=False):
    """(5.32) scarica e controlla la versione nuova in sottofondo; si installa alla chiusura di SCN (o col tasto)"""
    import aggiorna
    if not _AGG_LOCK.acquire(blocking=False): return
    try:
        v = UPDATE['version']; p = aggiorna.posto()
        if not p or aggiorna.puo(p): return                      # il motivo sta scritto nella finestra SCANNER
        male = aggiorna._json(os.path.join(p['lavoro'], 'esito.json'))
        if not chiesta and male.get('versione') == v and not male.get('ok'):     # gia' provata e non andata: resta l'avviso col download
            log_line(f'aggiornamento: SCN {v} non si era installato ({male.get("errore")}), non riprovo da solo'); return
        ult = [-1]

        def avanti(fatto, tot):
            pc = int(fatto * 100 / tot) if tot else 0
            if pc != ult[0]: ult[0] = pc; agg_dico('scarico', '', pc)
        agg_dico('scarico', '', 0)
        aggiorna.prepara(rel, asset, v, VERSION, p, log_line, avanti)
        agg_dico('pronto')
    except Exception as e:
        log_line(f'aggiornamento: {type(e).__name__} {e}'); agg_dico('errore', str(e))
    finally:
        _AGG_LOCK.release()


def installa_update(riapri):
    """SCN si sta chiudendo: se la versione nuova e' pronta, la installa un processo a parte. Non ferma mai la chiusura."""
    try:
        import aggiorna
        if not (HUB.state.get('aggiorna_auto') or riapri or _AGG_CHIESTA[0]) or not aggiorna.pronto(): return False
        pids = [os.getpid()] + ([os.getppid()] if '--hosted' in sys.argv else []) + list(core.CUTPOOL.pids)
        return aggiorna.lancia(riapri, pids, log_line)
    except Exception:
        log_line('aggiornamento: ' + traceback.format_exc()[-600:]); return False


def esito_update():
    """all'avvio: com'e' andato l'aggiornamento fatto mentre SCN era chiuso"""
    try:
        import aggiorna
        r = aggiorna.esito()
        if r.get('ok'):
            log_line(f'aggiornamento: da SCN {r.get("da")} a {r.get("versione")}'); HUB.set_status(f'SCN was updated to {r.get("versione")}.', 'ok')
        elif r and not r.get('vecchio'):
            log_line(f'aggiornamento non riuscito: {r.get("errore")}')
            HUB.state['agg_salta'] = r.get('versione'); save_state(HUB.state)         # (5.32) permesso negato o versione guasta: non si riscarica a ogni avvio
            HUB.set_status(f'SCN {r.get("versione")} could not be installed ({r.get("errore")}): this version keeps working. You can update by hand.', 'warn')
        if aggiorna.pronto(): agg_dico('pronto')                 # scaricata la volta scorsa e non ancora installata
    except Exception:
        log_line('aggiornamento: ' + traceback.format_exc()[-600:])


# ------------------------------------------------------------------ (5.32) SCANNER CONDIVISO (condivisione.py)
def _cond_info():
    """lo scanner di questo computer, come lo vedono le postazioni"""
    c = core.CFG; be = c.get('backend', core.driver_serie()); i = HUB.info()
    ok = be not in ('cartella', 'remoto') and HUB.health != 'scollegato'
    return {'ok': ok, 'name': core.scanner_name() or HUB.scanner_name or be.upper(), 'scn': VERSION, 'bed': i.get('bed'),
            'fogli': be in FEEDER_BE, 'resolutions': i.get('resolutions')}


def _cond_libero():
    # due sguardi: fra "anteprima pronta" e la vera fine del lavoro SCN sembra libero per un attimo
    ok = lambda: HUB.ready and not HUB.busy and not HUB.worker.busy and not _QUITTING[0] and HUB.worker.jobs.empty()
    if not ok(): return False
    time.sleep(0.3); return ok()


def _cond_esegui(p):
    import condivisione
    if core.CFG.get('backend') in ('cartella', 'remoto', None): raise condivisione.Errore('non_trovato', 'no scanner is selected on the computer that shares it')
    if p.ric['tipo'] == 'fogli' and core.CFG.get('backend') not in FEEDER_BE: raise condivisione.Errore('no_feeder', 'the shared scanner has no document feeder that SCN can use')
    fine, esito = threading.Event(), []
    with HUB.lock:
        if HUB.busy: raise condivisione.Errore('occupato', 'the scanner was just taken')
        HUB.busy = True
    HUB.set_busy(True)
    HUB.worker.jobs.put(('remoto', {'p': p, 'fatto': lambda e: (esito.append(e), fine.set())}))
    fine.wait()
    if esito[0]: raise condivisione.Errore(*esito[0])


def _cond_crea():
    import condivisione
    return condivisione.Server(_cond_info, _cond_libero, _cond_esegui, log_line, lambda: HUB.push('condiviso', cond=COND.pubblico()))


COND = _cond_crea()


def cond_json():
    """per la finestra SCANNER, che lo richiede aprendosi: spenta e senza scanner abbinati non si prova niente (None)"""
    try:
        import condivisione
        c = condivisione.leggi()
        return COND.pubblico() if c['attivo'] or c['server'] else None
    except Exception:
        log_line('condivisione: ' + traceback.format_exc()[-300:]); return None


FEEDER_BE = ('wia', 'twain64', 'wsd', 'ipp', 'escl', 'esclusb', 'ica')      # driver con l'alimentatore dei fogli


def flush_reports():
    """all'avvio: i report rimasti in coda (senza internet) ripartono"""
    try: names = sorted(n for n in os.listdir(REPORT_DIR) if n.endswith('.zip'))
    except OSError: return
    for n in names:
        z = os.path.join(REPORT_DIR, n)
        try:
            with open(z[:-4] + '.json', encoding='utf-8') as fh: meta = json.load(fh)
        except Exception: meta = {'version': VERSION, 'comment': '(report rimasto in coda)'}
        meta['queued'] = True
        ok, err = _report_post(meta, z)
        if not ok: return                                      # ancora niente internet: ci si riprova al prossimo avvio
        for x in (z, z[:-4] + '.json'):
            try: os.remove(x)
            except OSError: pass
        log_line('report in coda spedito: ' + n)


def _ultima_riga():
    """(5.34) l'ora dell'ultima riga scritta prima che partisse questo SCN: solo la coda del registro (e di quello vecchio, se si e' appena girato)"""
    try: da = min(T_START, float(os.environ.get('SCN_APERTA') or T_START))       # la finestra parte prima e scrive anche lei
    except ValueError: da = T_START
    ora = f'{datetime.datetime.fromtimestamp(da):%Y-%m-%d %H:%M:%S}'
    for f in (core.LOG, os.path.join(HERE, 'log_vecchio.txt')):
        try:
            with open(f, 'rb') as fh:
                fh.seek(max(0, os.path.getsize(f) - 2**17)); righe = fh.read().decode('utf-8', 'replace').splitlines()
        except OSError: continue
        for r in reversed(righe):
            if re.match(r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d  ', r) and r[:19] < ora: return r[:19]
    return ''


def run_mark_start(chiusa_da_me=False):
    """se il segno c'e' gia', l'ultima volta SCN non si e' chiuso dalla sua finestra (crash, blocco, spento a forza).
    chiusa_da_me: (5.34) quella di prima l'ha appena chiusa questo SCN (vecchia o appesa), e il registro lo dice gia'"""
    global CRASH_PREV
    CRASH_PREV = os.path.exists(RUN_MARK)
    if CRASH_PREV and not chiusa_da_me:                # (5.34) dal registro di un report non si capiva se SCN si era chiuso da solo
        u = _ultima_riga(); log_line('la volta scorsa SCN non si e\' chiuso da solo (chiusura improvvisa, o computer spento)' + (f': ultima riga del registro {u}' if u else ''))
    try:
        with open(RUN_MARK, 'w') as fh: fh.write(str(os.getpid()))
    except OSError: pass


_QUITTING = [False]
_RIAPRI = [False]                                    # (5.32) RESTART AND UPDATE: alla fine SCN si riapre


def quit_now(why='finestra chiusa'):
    """(4.33) LA X CHIUDE SCN DAVVERO. Prima: con la finestra chiusa SCN restava acceso finche' la scansione in corso non
    finiva (con uno scanner in errore: per sempre, e la finestra si riattaccava alla copia vecchia). Adesso: si ferma il
    lavoro, si chiede al ponte dello scanner di chiudere la passata come vuole TWAIN, si aspetta poco, e si spegne tutto."""
    if _QUITTING[0]: return
    _QUITTING[0] = True
    log_line(f'{why}: spengo SCN')
    t_via = time.time()
    run_mark_end()                                     # (5.33) da qui non e' piu' un blocco: chi ha fretta e spegne il computer non trova "si e' chiuso all'improvviso"
    try:
        w = HUB.worker; w.cancel.set(); w.hard.set(); w.kill_current()
    except Exception: pass
    try: COND.ferma()                                  # (5.32) scanner condiviso: porte chiuse, niente immagini lasciate sul disco
    except Exception: pass
    try: core.bridge_stop(2)
    except Exception: pass
    t0 = time.time()
    while time.time() - t0 < 12:                       # una passata TWAIN si chiude in pochi secondi
        try:
            if not HUB.busy and not core.ACTIVE_BRIDGES: break
        except Exception: break
        time.sleep(0.5)
    if core.extras_pending():                          # (4.86) le copie girate in coda finiscono prima di chiudere
        t1 = time.time()
        while core.extras_pending() and time.time() - t1 < 60: time.sleep(0.2)
    try: __import__('ritocco').chiudi()                # (5.33) finisce la foto che sta facendo; le altre in coda riprendono al prossimo avvio
    except Exception: log_line('preset di ritocco: ' + traceback.format_exc()[-300:])
    if lab_pending():                                  # (4.52) un salvataggio del laboratorio in coda o in corso finisce prima
        log_line('chiusura: aspetto il salvataggio del laboratorio')
        t1 = time.time()
        while lab_pending() and time.time() - t1 < 120: time.sleep(0.3)
    if os.name == 'nt':
        import subprocess
        for pid in list(getattr(core, 'ACTIVE_BRIDGES', ())):     # ponte che non ha risposto: scanner gia' fermo
            log_line(f'chiusura: il ponte {pid} non ha chiuso la passata, lo fermo')
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True, creationflags=core.NOWIN)
    try: core.free_scanner(kill_orphans=False)
    except Exception: pass
    try: deep.stop()
    except Exception: pass
    try:
        for pid in list(core.CUTPOOL.pids):
            if os.name == 'nt':
                import subprocess
                subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True, creationflags=core.NOWIN)
            else:
                os.kill(pid, 9)
    except Exception: pass
    run_mark_end()
    log_line(f'motore spento in {time.time() - t_via:.1f} s')
    installa_update(_RIAPRI[0])                        # (5.32) la versione nuova, se e' pronta: con SCN chiuso
    os._exit(0)


def crash_prev_once():
    global CRASH_PREV
    cp = CRASH_PREV; CRASH_PREV = False
    return cp


def run_mark_end():
    try: os.remove(RUN_MARK)
    except OSError: pass


def list_themes():
    """(3.80) i temi dell'interfaccia: i file temi/*.css; il titolo e' la prima riga di commento. 'classico' per primo."""
    d = os.path.join(HERE, 'temi'); out = []
    try:
        for f in sorted(os.listdir(d)):
            if not re.fullmatch(r'[a-z0-9_-]{1,40}\.css', f): continue
            try:
                m = re.match(r'\s*/\*\s*(.*?)\s*(\*/|$)', open(os.path.join(d, f), encoding='utf-8').readline())
            except Exception: m = None
            out.append({'nome': f[:-4], 'titolo': (m.group(1) if m and m.group(1) else f[:-4]).upper()[:24]})
    except OSError: pass
    out.sort(key=lambda t: (t['nome'] != 'classico', t['nome']))
    return out


_REFUSED = [0]                                       # (5.0) richieste rifiutate da _foreign (per non riempire il log)


class Servitore(ThreadingHTTPServer):
    """(5.34) la finestra che chiude una connessione non e' un errore: avvio.log si riempiva di traceback (visto su macOS). Solo se a cadere
    e' la connessione della richiesta: un errore di rete dentro un comando di SCN, e tutto il resto, si scrive come prima"""
    def handle_error(self, request, client_address):
        e = sys.exc_info()[1]
        if isinstance(e, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError)):
            fr = [f.filename.replace('\\', '/') for f in traceback.extract_tb(e.__traceback__)]
            if fr and fr[-1].endswith(('/socket.py', '/socketserver.py')) and not any('/urllib/' in f or f.endswith('/http/client.py') for f in fr): return
        super().handle_error(request, client_address)


# Il lock dei documenti serializza anche modifiche da due finestre. L'acquisizione
# e l'esportazione tengono busy fino all'evento idle del worker.
def doc_blocked(st, data):
    if data.get('rev', st['rev']) != st['rev'] or data.get('pages', st['pages']) != st['pages']:
        return 'stale'
    if st['broken'] and data['action'] != 'new': return 'broken'
    if st['resume'] and data['action'] not in ('resume', 'new'): return 'resume'


def doc_command(h, data, upload=None):
    action = data.get('action', 'state')
    if h.busy: return {'ok': False, 'error': 'busy'}
    st = core.doc_state()
    if action == 'state': return dict(st, ok=True)
    err = doc_blocked(st, data)
    if err:
        return dict(st, ok=False, error=err, msg='Check the current draft and try again.')
    if 'rev' not in data and action not in ('pdf', 'undo'):
        return dict(st, ok=False, error='stale')
    if action == 'pdf':
        if not st['pages']: return dict(st, ok=False, error='empty')
        if any(p['missing'] for p in st['items']): return dict(st, ok=False, error='missing')
        h.set_busy(True)
        h.worker.jobs.put(('doc_pdf', dict(text=bool(data.get('text', True)))))
        return dict(st, ok=True)
    try:
        if action == 'resume': core.doc_resume()
        elif action == 'new': core.doc_new()
        elif action == 'undo': core.doc_undo()
        elif action == 'import' and upload is not None:
            import docimport
            core.doc_import(docimport.pages(upload, data['file']))
        elif action in ('move', 'rotate', 'remove'):
            i = data.get('i')
            if type(i) is not int or not 0 <= i < st['pages']: raise ValueError()
            if action == 'move':
                to = data.get('to')
                if type(to) is not int or not 0 <= to < st['pages']: raise ValueError()
                core.doc_move(i, to)
            elif action == 'rotate':
                k = data.get('k')
                if type(k) is not int or k not in (1, 3): raise ValueError()
                core.doc_rotate(i, k)
            else: core.doc_remove(i)
        else: return dict(st, ok=False, error='action')
    except Exception:
        log_line('documenti: ' + traceback.format_exc()[-400:])
        msg = 'The draft could not be updated. Check the files and try again.'
        if action == 'undo': msg = 'The last page is still in the document. Check its file and try again.'
        if action == 'import': msg = 'File not added. Choose an image, a TIFF or a scanned PDF.'
        return dict(core.doc_state(), ok=False, error=action, msg=msg)
    st = core.doc_state()
    h.push('doc', pages=st['pages'], rev=st['rev'])
    if 'rev' not in data: return {'ok': True, 'pages': st['pages']}
    return dict(st, ok=True)


# Le miniature restano valide spostando una pagina. Per una scansione ad alta risoluzione
# la decodifica del PNG può costare molto più del JPEG restituito al browser.
_doc_decoders = threading.BoundedSemaphore(2)


@lru_cache(maxsize=48)
def _doc_thumb(path, k, stamp):
    return _doc_render(path, k, 'thumb')


def doc_image(query):
    """L'anteprima A4 usa le stesse dimensioni e gli stessi margini di pdfout."""
    i = int(query['i'][0])
    if i < 0: raise ValueError()
    with _doc_lock:
        path, k = core.doc_page(i)
        if (core.DOC['rev'] != query['rev'][0] or os.path.basename(path) != query['file'][0]
                or k != int(query['k'][0])): raise ValueError()
    mode = query.get('mode', ['thumb'])[0]
    with _doc_decoders:
        if mode == 'thumb':
            stat = os.stat(path)
            return _doc_thumb(path, k, (stat.st_ino, stat.st_mtime_ns, stat.st_size))
        return _doc_render(path, k, mode)


def _doc_render(path, k, mode):
    import io, pdfout
    side = 256 if mode == 'thumb' else 1800
    with Image.open(path) as im:
        dpi = im.info.get('dpi', (300,))[0]
        if not 30 <= dpi <= 20000: dpi = 300
        w, h = im.size if not k % 2 else im.size[::-1]
        im.thumbnail((side, side), Image.Resampling.LANCZOS)
        img = im.convert('RGB')
    if k: img = img.rotate(k * 90, expand=True)
    if mode == 'pdf':
        page, (x, y, w, h), _ = pdfout.layout(w, h, dpi)
        scale = side / max(page)
        sheet = Image.new('RGB', tuple(round(t * scale) for t in page), 'white')
        sheet.paste(img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.LANCZOS),
                    (round(x * scale), round(y * scale)))
        img = sheet
    buf = io.BytesIO()
    img.save(buf, 'JPEG', quality=88)
    return buf.getvalue()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def parse_request(self):
        """(5.0) UN SOLO CONTROLLO per ogni richiesta (tutti i metodi): risponde solo a chi parla con QUESTO server.
        Host deve essere 127.0.0.1 / localhost / [::1] con la nostra porta (niente DNS rebinding); un Origin, se c'e',
        deve essere il nostro; senza Origin, le richieste che cambiano qualcosa le accetta solo se il browser non dice
        che arrivano da un altro sito (Sec-Fetch-Site). La finestra dell'app, la scheda del browser, gli script e
        l'altra copia di SCN (urllib, senza Origin) passano; una pagina web qualsiasi no.
        Eccezione: GET /api/ping si puo' leggere da ovunque (Origin 'null' della schermata di caricamento, che e' un file
        o HTML in memoria): solo lettura, dice solo che SCN c'e' e la sua versione."""
        if not super().parse_request(): return False
        why = self._foreign()
        if why is None: return True
        _REFUSED[0] += 1
        if _REFUSED[0] <= 30:                          # una pagina estranea che insiste non riempie il log
            try: log_line(f'richiesta rifiutata ({why}): {self.command} {self.path[:120]}' + (' (le prossime non si scrivono)' if _REFUSED[0] == 30 else ''))
            except Exception: pass
        self.close_connection = True
        self._send(403, {'error': 'forbidden'})
        return False

    def _foreign(self):
        """(5.0) None = richiesta nostra; altrimenti il motivo del rifiuto"""
        port = self.server.server_address[1]
        own = {f'127.0.0.1:{port}', f'localhost:{port}', f'[::1]:{port}'}
        host = (self.headers.get('Host') or '').strip().lower()
        if host not in own: return 'host ' + host[:60]
        p = urlparse(self.path).path
        ping = self.command == 'GET' and p == '/api/ping'
        org = self.headers.get('Origin')
        if org is not None:
            if ping: return None
            if org.strip().lower() not in {'http://' + h for h in own}: return 'origin ' + org[:60]
            return None
        site = (self.headers.get('Sec-Fetch-Site') or '').strip().lower()
        if self.command in ('GET', 'HEAD'):
            # letture: una pagina estranea non puo' leggerne la risposta; si fermano solo le chiamate /api/ (alcune
            # fanno lavorare SCN) chieste da un altro sito. La navigazione verso / (schermata di caricamento) passa.
            if site in ('cross-site', 'same-site') and p.startswith('/api/') and not ping: return 'sec-fetch-site ' + site
            return None
        if site not in ('', 'same-origin', 'none'): return 'sec-fetch-site ' + site
        return None

    def _send(self, code, body, ctype='application/json', cache=False, cors=False):
        if isinstance(body, (dict, list)): body = json.dumps(body, default=float).encode()
        elif isinstance(body, str): body = body.encode()
        self.send_response(code)
        if cors: self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'max-age=3600' if cache else 'no-store')
        try:
            self.end_headers(); self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass          # (4.25) la finestra ha smesso di aspettare la risposta (chiusa, o la domanda e' superata): niente da dire

    def do_GET(self):
        u = urlparse(self.path); p = u.path
        if p.startswith('/api/'):
            try:
                nq_ = parse_qs(u.query).get('name')
                if nq_: core.extras_wait(nq_[0])
            except Exception: pass
        else:
            # (4.95) anche le immagini chiamate per nome nel percorso (/view/CS_0720, /rthumb/...): il confronto prima/dopo
            # mostrava l'originale ancora nel verso vecchio se arrivava mentre la sua copia girata era in coda
            try:
                sg_ = p.split('/')
                if len(sg_) >= 3 and sg_[2]: core.extras_wait(os.path.basename(unquote(sg_[2])))
            except Exception: pass
        try:
            if p in ('/', '/index.html'):
                import lingua
                pagina = open(os.path.join(HERE, 'ui.html'), 'rb').read()      # (5.32) con la lingua scelta con la bandierina, se SCN la sa
                return self._send(200, pagina.replace(b'<html lang="en">', f'<html lang="en" data-lingua="{lingua.scelta()}">'.encode(), 1), 'text/html; charset=utf-8')
            if p == '/events':
                return self.events()
            if p == '/api/temi':
                return self._send(200, {'temi': list_themes()})
            if p.startswith('/temi/') and p.endswith('.css'):
                # (3.80) l'aspetto sta in file a parte: temi/<nome>.css, pochi valori da cambiare (vedi temi/classico.css)
                name = p[6:-4]
                f = os.path.join(HERE, 'temi', name + '.css')
                if not re.fullmatch(r'[a-z0-9_-]{1,40}', name) or not os.path.isfile(f): return self._send(404, b'', 'text/css')
                return self._send(200, open(f, 'rb').read(), 'text/css; charset=utf-8')
            if p.startswith('/lingue/') and p.endswith('.json'):
                # (4.96) dizionari delle lingue dell'interfaccia: lingue/<codice>.json (chiave = la frase inglese)
                name = p[8:-5]
                f = os.path.join(HERE, 'lingue', name + '.json')
                if not re.fullmatch(r'[a-z]{2}', name) or not os.path.isfile(f): return self._send(404, b'', 'application/json')
                return self._send(200, open(f, 'rb').read(), 'application/json; charset=utf-8')
            if p == '/api/outdir':
                sc = core.out_scelta()
                nx, npf = LY.choose(sc, chosen=True) if sc else (core.OUT_STANDARD, core.PROF_STANDARD)   # (5.03) e con quali nomi
                return self._send(200, {'now': core.OUT, 'chosen': sc or '', 'next': nx, 'profile': core.PROFILO, 'next_profile': npf,
                                        'standard': core.OUT_STANDARD, 'failed': bool(core.OUT_SCELTA_AVVIO) and core.OUT == core.OUT_STANDARD})
            if p == '/api/state':
                return self._send(200, HUB.snapshot())
            if p == '/api/archivio':
                # (4.68) le foto pronte dell'archivio per la colonna OUTPUT: le ultime n (0 = tutte), piu' recenti prima,
                # senza quelle gia' nella sessione
                try: n_ = int(parse_qs(urlparse(self.path).query).get('n', ['10'])[0])
                except Exception: n_ = 10
                return self._send(200, archive_cards(n_))
            if p == '/api/ping':
                HUB.last_ping = time.time(); HUB.pinged = True
                return self._send(200, {'app': 'SCN', 'version': VERSION, 'code': CODE, 'busy': HUB.busy, 'ready': HUB.ready, 'closing': _QUITTING[0],
                                        'layout': LY.public_info()}, cors=True)                                    # (5.03)
            if p == '/api/doc_page':
                try: img = doc_image(parse_qs(u.query))
                except (KeyError, IndexError, ValueError, OSError): return self._send(404, b'', 'image/jpeg')
                return self._send(200, img, 'image/jpeg')
            if p == '/preview.jpg':
                if HUB.preview is None: return self._send(404, b'', 'image/jpeg')
                return self._send(200, HUB.preview, 'image/jpeg', cache=False)
            if p == '/preview_raw.jpg':
                if HUB.preview_raw is None: return self._send(404, b'', 'image/jpeg')
                return self._send(200, HUB.preview_raw, 'image/jpeg', cache=False)
            if p == '/api/devices':
                try:
                    res = list_devices(twain='twain' in u.query)
                except Exception:                        # la finestra deve SEMPRE poter mostrare la sezione driver
                    log_line('elenco scanner: ' + traceback.format_exc()[-600:])
                    res = {'devices': [{'backend': 'cartella', 'id': None, 'name': 'FOLDER · any scanner and any program'}],
                           'twain_installed': False, 'current': HUB.state.get('scanner'), 'error': True}
                return self._send(200, res)
            if p == '/api/cartella':                         # (5.32) FOLDER: menu e impostazioni
                import copie
                return self._send(200, copie.info())
            if p == '/api/modelli':                          # (5.32) finestra SETTINGS
                import modelli
                return self._send(200, modelli.elenco())
            if p == '/api/deep':
                return self._send(200, dict(deep.status(), backfill=core.BACKFILL))
            if p == '/api/scanner_aiuto':                    # (5.34) finestra SCANNER: collegati ma non pronti, e che cosa provare
                return self._send(200, scanner_aiuto())
            if p == '/api/scanner_noti':                     # (5.34) "is my scanner supported?": solo l'elenco che c'e' nel programma
                import scanner_noti
                return self._send(200, {'righe': scanner_noti.risposta(parse_qs(u.query).get('q', [''])[0][:80])})
            if p == '/api/sane':
                return self._send(200, sane_info(fresh='fresh' in u.query))
            if p == '/api/candidates':
                name = os.path.basename(parse_qs(u.query).get('name', [''])[0])
                if not os.path.exists(os.path.join(DIR_PRONTE, name + '.png')): return self._send(404, {'error': 'file not found'})
                return self._send(200, {'back': name, 'candidates': candidates(name)})
            if p.startswith('/view/'):
                q = parse_qs(u.query); name = os.path.basename(unquote(p[6:]))
                w = max(400, min(3000, int(_num(q.get('w', ['1600'])[0], 1600))))
                data = view_jpeg(name, q.get('src', ['orig'])[0], w)
                if data is None: return self._send(404, b'', 'image/jpeg')
                return self._send(200, data, 'image/jpeg', cache=False)
            if p == '/api/rest':
                name = os.path.basename(parse_qs(u.query).get('name', [''])[0])
                # (5.03) orig_dir / rest_dir restano i token di sempre (la pagina li confronta: ui.html 'originali'); i nomi
                # veri del profilo, da mostrare, in orig_path / rest_path
                jp = os.path.join(core.DIR_ORIG, name + '.json'); where = ('originali', 'pronte'); keys = ('unrestored', 'cut')
                if not os.path.exists(jp): jp = os.path.join(core.DIR_REST, name + '.json'); where = ('pronte', 'restaurate'); keys = ('cut', 'restored_old')
                if os.path.exists(jp):
                    with open(jp, encoding='utf-8') as fh: d = json.load(fh)
                elif os.path.exists(core.rest_files(name)[1]):       # (5.32) anche le foto senza restauro e la pellicola
                    d = {'info': {}, 'punti': [], 'summary': 'not restored yet', 'senza': True}; where = ('originali', 'pronte'); keys = ('unrestored', 'cut')
                else: return self._send(404, {'error': 'no restored copy'})
                if film_paths(name): d['film'] = True; keys = ('unrestored', 'cut_film')
                d['orig_dir'], d['rest_dir'] = where
                d['dritto'] = core.dritto_stato(name)                # (5.34) l'angolo di adesso, e se la foto si puo' raddrizzare
                d['orig_path'], d['rest_path'] = (LY.display_path(k) for k in keys)
                return self._send(200, d)
            if p == '/api/prova_scontorno':
                # (3.64) rifa' lo scontorno di una scansione dalla sua grezza e lo salva in SCANSIONI\\prove_scontorno:
                # serve a provare il motore nuovo sulle foto gia' fatte. L'archivio non si tocca.
                q = parse_qs(u.query); name = os.path.basename(q.get('name', [''])[0])
                if HUB.busy: return self._send(200, {'ok': False, 'error': 'the scanner is busy: try again in a moment'})
                return self._send(200, dict(core.recut_test(name, _num(q.get('dpi', ['0'])[0], 0) or None), version=VERSION))
            if p.startswith('/rthumb/'):
                f = rest_thumb(os.path.basename(unquote(p[8:])))
                if f is None: return self._send(404, b'', 'image/png')
                return self._send(200, open(f, 'rb').read(), 'image/png', cache=False)
            if p.startswith('/volto/') and p.endswith('.jpg'):
                # (4.1) il ritaglio di una faccia trovata (SCANSIONI\\_volti\\facce)
                import volti
                fid = os.path.basename(unquote(p[7:-4]))
                f = volti.face_file(fid) if re.fullmatch(r'[0-9a-f]{12}', fid) else None
                if not f: return self._send(404, b'', 'image/jpeg')
                return self._send(200, open(f, 'rb').read(), 'image/jpeg', cache=True)
            if p == '/api/anim':                              # (5.33) ANIMATION: elenco, animazione aperta, formati
                return self._send(200, anim_tutto(parse_qs(u.query).get('nome', [None])[0]))
            if p == '/anim_glass.jpg':                        # il vetro dell'ultima PREVIEW di ANIMATION. (5.34) nome: l'ultimo vetro visto di quell'animazione; k: la scansione di quel fotogramma
                q_ = parse_qs(u.query)
                if 'nome' in q_:
                    import animazione
                    try: return self._send(200, animazione.vetro_foto(q_['nome'][0], int(q_['k'][0]) if 'k' in q_ else None), 'image/jpeg', cache=False)
                    except (animazione.Errore, ValueError, OSError): return self._send(404, b'', 'image/jpeg')
                return self._send(200, ANIM['vetro'], 'image/jpeg', cache=False) if ANIM['vetro'] else self._send(404, b'', 'image/jpeg')
            if p.startswith('/anim/') and p.endswith('.webp'):
                import animazione                            # /anim/<nome>/<numero>.webp?w=960&r=...  il fotogramma composto, a misura di schermo
                # (5.34) r = l'impronta che la finestra aspetta. Se intanto il fotogramma e' cambiato si manda quello di adesso, ma il browser non lo tiene: sotto
                # quell'indirizzo lo ritroverebbe quando si torna alla scelta di prima (colore, b/n, colore: restava in b/n)
                try: _, _, nm_, f_ = p.split('/'); q_ = parse_qs(u.query); b_, r_ = anim_immagine(unquote(nm_), f_[:-5], int(_num(q_.get('w', ['960'])[0], 960)), 'intera' in q_); return self._send(200, b_, 'image/webp', cache=q_.get('r', [r_])[0] == r_)
                except (animazione.Errore, ValueError): return self._send(404, b'', 'image/webp')
                except Exception: log_line('animazione, immagine: ' + traceback.format_exc()[-300:]); return self._send(404, b'', 'image/webp')
            if p.startswith('/thumb/'):
                ensure_thumb(os.path.basename(unquote(p[7:])))
                f = os.path.join(DIR_MINI, os.path.basename(unquote(p[7:])) + '.png')
                if not os.path.exists(f): return self._send(404, b'', 'image/png')
                return self._send(200, open(f, 'rb').read(), 'image/png', cache=True)
            return self._send(404, {'error': 'not found'})
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        p = urlparse(self.path).path
        if p == '/api/lut_carica':                      # (5.33) un LUT (o uno zip di LUT) dalla finestra EDIT: corpo binario, nome nella query
            import lut
            try:
                n = int(self.headers.get('Content-Length') or 0)
                if n <= 0 or n > 700 << 20: return self._send(200, {'ok': False, 'msg': 'This file is too big for a LUT.'})
                buf = bytearray()
                while len(buf) < n:
                    chunk = self.rfile.read(min(8 << 20, n - len(buf)))
                    if not chunk: break
                    buf.extend(chunk)
                if len(buf) < n: self.close_connection = True; return self._send(200, {'ok': False, 'msg': 'The file did not arrive whole: try again.'})   # (5.33) pagina ricaricata a meta'
                nomi, no = lut.carica(unquote(parse_qs(urlparse(self.path).query).get('name', ['file'])[0]), bytes(buf))
                log_line(f'LUT: {len(nomi)} caricati, {no} non leggibili'); return self._send(200, {'ok': True, 'nomi': nomi, 'no': no})
            except lut.NonLut as e: return self._send(200, {'ok': False, 'msg': str(e)})
            except Exception as e:
                log_line('LUT: ' + traceback.format_exc()[-400:]); return self._send(200, {'ok': False, 'msg': 'This LUT could not be read.'})
        if p in ('/api/drop', '/api/doc_import'):
            # (4.24) un file trascinato nella colonna OUTPUT: arriva cosi' com'e' (corpo binario, nome nella query)
            try:
                n = int(self.headers.get('Content-Length') or 0)
                if n <= 0 or n > 3 * 1024 ** 3: return self._send(200, {'ok': False, 'error': 'empty or too big'})
                nm_ = unquote(parse_qs(urlparse(self.path).query).get('name', ['file'])[0])
                buf = bytearray()
                while len(buf) < n:
                    chunk = self.rfile.read(min(8 << 20, n - len(buf)))
                    if not chunk: break
                    buf.extend(chunk)
                if len(buf) < n:                          # (5.33) arrivato a meta' (pagina ricaricata, rete caduta): non diventa una foto troncata
                    self.close_connection = True; log_line(f'trascinato {nm_}: arrivato a meta\' ({len(buf)} di {n} byte), non lo prendo')
                    return self._send(200, {'ok': False, 'error': 'The file did not arrive whole: try again.'})
                if p == '/api/doc_import':
                    rev = parse_qs(urlparse(self.path).query).get('rev', [''])[0]
                    with _doc_lock:
                        result = doc_command(HUB, dict(action='import', file=nm_, rev=rev), bytes(buf))
                    return self._send(200, result)
                files = core.save_drop(nm_, bytes(buf))
                DROPS.extend(files)
                log_line(f'trascinato {nm_}: {len(files)} da lavorare')
                return self._send(200, {'ok': True, 'files': len(files)})
            except Exception as e:
                log_line('trascinato: ' + traceback.format_exc()[-400:])
                return self._send(200, {'ok': False, 'error': str(e)[:200]})
        if p == '/api/anim_drop':                       # (5.33) un file trascinato in ANIMATION: corpo binario, il resto nella query
            import animazione
            q_ = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}; int_ = lambda k: int(q_[k]) if re.fullmatch(r'\d{1,9}', q_.get(k, '')) else None
            try:
                n = int(self.headers.get('Content-Length') or 0)
                if n <= 0 or n > 2 << 30: self.close_connection = True; return self._send(200, {'ok': False, 'msg': 'This file is empty or too big.'})
                buf = bytearray()
                while len(buf) < n:
                    chunk = self.rfile.read(min(8 << 20, n - len(buf)))
                    if not chunk: raise animazione.Errore('The file did not arrive whole: try again.')
                    buf.extend(chunk)
                ks = animazione.da_file(q_.get('nome', ''), bytes(buf), q_.get('name', 'file'), int_('dopo'), None, q_.get('lotto', '')[:40])
                return self._send(200, {'ok': True, 'k': ks})
            except (animazione.Errore, ValueError) as e: return self._send(200, {'ok': False, 'msg': str(e)})
            except Exception as e: log_line('animazione: ' + traceback.format_exc()[-400:]); return self._send(200, {'ok': False, 'msg': 'This picture could not be added.'})
        try:                                            # (4.17) una richiesta storta non chiude piu' la connessione senza risposta
            n = int(self.headers.get('Content-Length') or 0)
            data = json.loads(self.rfile.read(n) or b'{}') if n else {}
            if not isinstance(data, dict): data = {}
        except (ValueError, UnicodeDecodeError):
            return self._send(400, {'error': 'bad request'})
        h = HUB
        if p != '/api/rotate':                          # (4.86) le copie girate in coda di queste foto prima di toccarle
            try:
                nn_ = [data.get(k_) for k_ in ('name', 'back', 'front') if isinstance(data.get(k_), str)]
                if isinstance(data.get('names'), list): nn_ += [x for x in data['names'] if isinstance(x, str)]
                if nn_: core.extras_wait(*nn_)
            except Exception: pass
        import ritocco
        blocca = ritocco.LAVORO if p in ('/api/rotate', '/api/rest_apply', '/api/assign', '/api/notback', '/api/nome', '/api/cancella') else None     # (5.33) la foto che il preset sta scrivendo si finisce prima
        if p in ('/api/doc', '/api/feeder'): blocca = _doc_lock
        if blocca: blocca.acquire()
        try:
            if p == '/api/auto': h.cmd_auto()
            elif p == '/api/preview': h.cmd_preview(auto=False)
            elif p == '/api/scan': h.cmd_scan()
            elif p == '/api/rescan': h.cmd_rescan()
            elif p == '/api/stop': h.cmd_stop()
            elif p == '/api/lingua':                         # (5.32) la bandierina in alto
                import lingua; lingua.scegli(data.get('lingua'))
            elif p == '/api/settings':
                if 'aggiorna_auto' in data:                       # (5.32) la versione nuova si installa da sola
                    h.state['aggiorna_auto'] = data['aggiorna_auto'] in (True, 'on'); h.state.pop('agg_salta', None)
                    if h.state['aggiorna_auto'] and AGG['fase'] in ('', 'errore'): threading.Thread(target=check_update, daemon=True).start()
                if 'aggiorna' in data: h.state['aggiorna'] = data['aggiorna'] in (True, 'on')     # (5.29) controllo delle versioni nuove
                before = (h.state.get('tipo'), h.state.get('formato_35'), h.state.get('formato_120')); prof0 = h.state.get('profilo')
                sup0 = h.state.get('supporto'); sc0 = scelte(h.state)
                for k in ('dpi', 'uscita', 'lato', 'volti', 'controlla', 'supporto', 'tipo', 'dpi_film', 'luce', 'contrasto', 'spazio', 'formato') + tuple(FILM_OPTS):
                    if k in data: h.state[k] = data[k]
                import film as _film
                h.state['profilo'] = 'generica'                  # preset pellicola tolti: conversione misurata sul rullino
                if 'profilo' in data and _film.PROFILES[h.state['profilo']].get('tipo'):
                    h.state['tipo'] = _film.PROFILES[h.state['profilo']]['tipo']      # il profilo dice anche che pellicola e'
                h.state['bit16'] = bool(h.state.get('bit16', True)); h.state['blocco'] = bool(h.state.get('blocco'))
                h.state['ir'] = bool(h.state.get('ir'))
                h.state['passate'] = 2 if _num(h.state.get('passate'), 1) >= 2 else 1           # 1 o 2 (il 4 e' stato tolto)
                if h.state.get('formato_35') not in FMT35 and not _film.custom_mm(h.state.get('formato_35')): h.state['formato_35'] = 'auto'
                if h.state.get('formato_120') not in FMT120 and not _film.custom_mm(h.state.get('formato_120')): h.state['formato_120'] = 'auto'   # (5.24) anche 'custom:NN'
                h.state['temp'] = round(max(-1.0, min(1.0, _num(h.state.get('temp'), 0))), 2)
                h.state['tinta'] = round(max(-1.0, min(1.0, _num(h.state.get('tinta'), 0))), 2)
                h.state['nitid'] = round(max(0.0, min(2.0, _num(h.state.get('nitid'), 0))), 2)
                h.state['bordo'] = _num(h.state.get('bordo'), 0) if _num(h.state.get('bordo'), 0) in (0.0, 1.0, 3.0) else 0.0
                h.state['specchia'] = bool(h.state.get('specchia')); h.state['autoimg'] = bool(h.state.get('autoimg'))
                h.state['lineare'] = bool(h.state.get('lineare'))       # (4.62) anche il negativo lineare a 16 bit
                h.state['ruota'] = 0                                   # rotazione in blocco tolta
                if h.state.get('formato') not in core.EXPORT_FORMATS or (h.state.get('formato') == 'jxl' and not JXL_OK): h.state['formato'] = 'png'
                if h.state.get('formato') != core.EXPORT.get('formato'):
                    core.EXPORT['formato'] = h.state['formato']
                    threading.Thread(target=core.rebuild_catalog, daemon=True).start()      # copie nel formato scelto
                h.limita([k_ for k_ in ('dpi', 'dpi_film') if k_ in data])
                h.state['luce'] = round(max(-2.0, min(2.0, _num(h.state.get('luce'), 0.0))), 2)
                h.state['contrasto'] = round(max(0.5, min(2.0, _num(h.state.get('contrasto'), 1.0))), 2)
                if h.state.get('supporto') not in ('auto', 'stampe', 'pellicola'): h.state['supporto'] = 'auto'
                if h.state.get('lato') not in ('fronte', 'retro'): h.state['lato'] = 'fronte'
                if h.state.get('uscita') not in ('colore', 'bn'): h.state['uscita'] = 'colore'
                h.state['volti'] = True; h.state['controlla'] = False   # SCAN ALL fa tutto, PREVIEW ONLY serve a controllare
                if h.state.get('tipo') not in ('auto', 'colore', 'bn', 'diapo'): h.state['tipo'] = 'auto'
                if h.state.get('spazio') not in ('srgb', 'adobe'): h.state['spazio'] = 'srgb'
                for k_, q_ in (('pr48', 'bit16'), ('polvere', 'polvere'), ('restauro', 'restauro'), ('svg', 'svg')):
                    if k_ in data:
                        h.state[k_] = data[k_] in (True, 'true', 'on', 1); core.QUALITY[q_] = h.state[k_]
                if 'formato' in data and h.state.get('formato') not in ('png', 'tiff') and h.state.get('taglio') != 'vetro':
                    h.set_status('JPEG / JPEG XL: CUT is off. Each photo is saved as the box on the glass, nothing cut out '
                                 '(a JPEG has no transparency). Choose PNG or TIFF to cut.', 'warn')
                if 'taglio' in data and h.state.get('formato') not in ('png', 'tiff') and 'vetro' not in (data['taglio'], h.state.get('taglio')):      # (5.34) WHOLE va con ogni formato
                    data.pop('taglio')                       # (4.54) con JPEG lo scontorno non si accende
                if 'taglio' in data:
                    tg = data['taglio'] if data['taglio'] in ('on', 'instant', 'off', 'pezzi', 'vetro') else 'on'
                    era = core.QUALITY.get('taglio'); h.state['taglio'] = tg; core.QUALITY['taglio'] = tg
                    if era != tg and {era, tg} & {'instant', 'vetro'}: h.cmd_instant(era, tg)                # (5.32) e (5.34)
                    h.set_status({'on': 'Cut ON: SCN straightens each photo and cuts it along its real edge.',
                                  'instant': 'INSTANT: SCN looks for Polaroid, Instax and peel-apart photos and keeps the whole white frame. '
                                             'Other photos on the glass are cut as usual.',
                                  'off': 'Cut OFF: each photo is saved as the box you see on the glass, nothing cut away, nothing straightened.',
                                  'vetro': 'WHOLE: the whole glass is saved as one picture, straightened, nothing cut away. For a sheet as big as the glass.',   # (5.34)
                                  'pezzi': 'TORN PIECES: every piece of paper in the box is cut along its torn edge and kept where it lies, '
                                           'all in one file with a transparent background. Lay the pieces close together, not touching if you can. '
                                           'Back to ON when you are done (SCN goes back to ON at the next start).'}[tg], 'ok')
                if 'prpass' in data:
                    try: pv = int(data['prpass'])
                    except Exception: pv = 1
                    h.state['prpass'] = pv if pv in (1, 2, 4) else 1; core.QUALITY['passate'] = h.state['prpass']
                if any(k_ in data for k_ in ('pr48', 'prpass', 'polvere', 'restauro')):
                    q = core.QUALITY
                    h.set_status(' · '.join(x for x in (
                        (f'16-BIT GREY: TIFF master in {LY.display_path("master16")}' if q['bit16'] else '8-bit grey') if h.state['uscita'] == 'bn' else
                        f'48-BIT COLOUR: TIFF master in {LY.display_path("master16")}' if q['bit16'] else '24-bit colour',   # (5.03)
                        f'{q["passate"]} passes per photo' if q['passate'] > 1 else '',
                        'dust removal' if q['polvere'] else '', 'faded colours restored' if q['restauro'] else '') if x)
                        + (f'. Cleaned photos go in {LY.display_path("cut")}, the untouched originals in {LY.display_path("unrestored")}.' if (q['polvere'] or q['restauro']) else '.'))   # (5.03)
                if 'svg' in data:                                  # (5.03) contorno vettoriale accanto alla foto: a scelta
                    h.set_status('OUTLINE SVG ON: next to each cut photo SCN also saves its outline as a vector file.' if h.state['svg'] else
                                 'OUTLINE SVG OFF: no outline file is saved. The ones already saved stay where they are.')
                if 'film_lega' in data: h.state['film_lega'] = data['film_lega'] in (True, 'on', 'true', 1)   # (5.32) i comandi della pellicola seguono i ritocchi applicati nel pannello (di TheTartalex)
                if 'ai_auto' in data:
                    on = data['ai_auto'] in (True, 'on', 'true', 1)
                    h.state['ai_auto'] = on; core.AI_AUTO['on'] = on
                    h.set_status('Automatic reading ON: new scans are read in the background by the chosen reader, '
                                 'when the scanner is free.' if on else
                                 'Automatic reading OFF: scans go at full speed. Press READ on a photo to do just that one.')
                if 'deep' in data:
                    lv = deep.ALIASES.get(data['deep'], data['deep'])
                    lv = lv if lv in deep.LEVELS else 'off'
                    if lv != h.state.get('deep', 'off'):
                        h.state['deep'] = lv; core._DEEP_FAIL.clear(); deep.enable(lv, log_line)   # nuovo modello: si riprova tutto
                        if lv != 'off':
                            nm = {'ita': 'ITA-OCR (1.2 GB)', 'auto': 'ITA-OCR (1.2 GB; olmOCR 6 GB only when a back is in another language)',
                                  'olm': 'olmOCR 2 (6 GB)', 'max': 'the AI model Qwen3.5 9B (6.5 GB)',
                                  'deu': 'German HW (1.5 GB)', 'pad': 'PaddleOCR-VL (2 GB)'}.get(lv, 'the model')
                            # (4.12) gia' sul disco: niente "installing" (prima lo diceva sempre, anche a modello installato)
                            try:
                                have = deep._model_cached(deep.MODELS[lv][0]); deep._INST[0] = 0.0
                            except Exception:
                                have = False
                            if have:
                                h.set_status(f'{deep.MODELS[lv][1] if lv != "auto" else "By language"} chosen: already installed. '
                                             'It loads only while it reads, then frees the graphics card.', 'ok')
                            else:
                                h.set_status(f'Installing {nm}: the progress is in READING and next to the SCANNER button. '
                                             'The app keeps working; backs are read in the background.', 'warn')
                        else:
                            h.set_status('Reading OFF: only the quick OCR of stamps and printed text runs on the backs.', 'ok')
                h.sync_film()
                if h.state['supporto'] == 'stampe': h.film_live = False
                elif before != (h.state.get('tipo'), h.state.get('formato_35'), h.state.get('formato_120')) and not (
                        before[1:] == (h.state.get('formato_35'), h.state.get('formato_120'))
                        and h.state.get('tipo') == getattr(h, 'film_kind', None)):
                    h.cmd_film_reanalyze()                   # formato o tipo cambiati: rifaccio i riquadri sull'anteprima
                elif prof0 != h.state.get('profilo') or before[0] != h.state.get('tipo'):
                    h.cmd_film_reanalyze('film_restyle')     # solo il profilo: cambia l'anteprima, i riquadri restano
                if sup0 != 'pellicola' and h.state['supporto'] == 'pellicola':
                    h.set_status('FILM: remove the white sheet from the lid, insert the film holder and press PREVIEW ONLY '
                                 '(or SCAN ALL to do everything automatically).')
                elif sup0 == 'pellicola' and h.state['supporto'] != 'pellicola':    # (4.99) il messaggio FILM non resta tornando alle stampe
                    h.set_status('Ready.')
                scelte_log(sc0, scelte(h.state))
                save_state(h.state); h.push('settings', settings=h.settings())
            elif p == '/api/film_redetect':
                h.cmd_film_reanalyze()
            elif p == '/api/pick':
                return self._send(200, h.cmd_pick(data.get('x', 0), data.get('y', 0)))
            elif p == '/api/film_neutral': return self._send(200, h.cmd_bianco_neutro(data.get('x'), data.get('y')))      # (5.34)
            elif p == '/api/boxes':
                if h.busy: return self._send(409, {'error': 'busy'})
                nb = []
                def _same(o, b):        # (4.57) stesso riquadro di prima (non spostato): tiene il suo stato (gia' fatto)
                    (ox, oy), (ow, oh), oa = o['rect']
                    return (bool(o.get('on')) == bool(b['on']) and abs(ox - b['cx']) < 0.6 and abs(oy - b['cy']) < 0.6
                            and abs(ow - b['w']) < 0.6 and abs(oh - b['h']) < 0.6 and abs(oa - b['a']) < 0.2)
                for b in data.get('boxes', []):
                    st_ = 'todo' if b['on'] else 'off'
                    for o in h.boxes:
                        if _same(o, b) and o.get('state') in ('done', 'todo', 'off'): st_ = o['state']; break
                    nb.append({'rect': ((b['cx'], b['cy']), (b['w'], b['h']), b['a']), 'on': bool(b['on']), 'state': st_,
                               'fi': b.get('fi') if isinstance(b.get('fi'), int) else None, 'pv': b.get('pv')})
                h.boxes = nb; h.reviewed = True; h.push('boxes', boxes=h.boxes_json())
            elif p == '/api/log':
                # (4.9) il registro come pagina dentro SCN (prima si apriva registro.csv in Excel)
                return self._send(200, log_rows())
            elif p == '/api/bugreport':
                # (4.31) il tasto REPORT: commento + log -> mail al team di SCN, the SCN team (5.0) (in sottofondo: la finestra non aspetta)
                r = send_report(data.get('comment'), data.get('contact'), bool(data.get('crash')))
                return self._send(200, r)
            elif p == '/api/outdir':
                # (4.96) la cartella dell'archivio: scegli (finestra del sistema), scrivi un percorso, o torna standard
                act = data.get('action')
                if act == 'pick':
                    got = core.pick_folder_native(core.out_scelta() or os.path.dirname(core.OUT))
                    if got is None: return self._send(200, {'ok': False, 'nodialog': True})
                    if not got: return self._send(200, {'ok': False, 'cancel': True})
                    ok, msg, nxt = core.set_out_folder(got)
                elif act == 'set':
                    ok, msg, nxt = core.set_out_folder(data.get('path') or '')
                elif act == 'reset':
                    ok, msg, nxt = core.set_out_folder('')
                else:
                    return self._send(400, {'error': 'bad action'})
                h.set_status(msg, 'ok' if ok else 'warn')
                return self._send(200, {'ok': ok, 'msg': msg, 'next': nxt, 'now': core.OUT})
            elif p == '/api/cartella':
                # (5.32) FOLDER: apri, cartelle recenti, nomi / sottocartelle / formati / automazioni
                import copie
                act = data.get('action'); msg = ''
                if not isinstance(data.get('cfg') or {}, dict): return self._send(400, {'error': 'bad settings'})
                try:
                    if act == 'salva': copie.salva(data.get('cfg') or {}); copie.sveglia()
                    elif act == 'anteprima':
                        c = copie.controlla({k: v for k, v in (data.get('cfg') or {}).items() if k not in ('dest', 'sicurezza')})
                        return self._send(200, {'ok': True, 'esempi': copie.anteprima(c)})
                    elif act == 'fai': threading.Thread(target=copie.giro, args=(True,), daemon=True).start()
                    elif act == 'apri':
                        t = data.get('path') or copie.da_aprire()
                        if t not in copie.recenti(): return self._send(400, {'error': 'bad folder'})
                        if os.path.isdir(t): core.open_path(t)
                        else: msg = 'Folder not found: maybe its disk is not connected.'
                    elif act == 'usa': copie.salva({'dest': data.get('path') or '', 'attivo': True}); copie.sveglia()
                    elif act == 'pick':
                        k = data.get('cosa') if data.get('cosa') in ('dest', 'sicurezza') else 'dest'; c = copie.leggi()
                        got = core.pick_folder_native(c[k] or copie.dest(c), 'SCN: choose the folder')
                        if got is None: return self._send(200, {'ok': False, 'nodialog': True})
                        if not got: return self._send(200, {'ok': False, 'cancel': True})
                        copie.salva({k: got}); copie.sveglia()
                    else: return self._send(400, {'error': 'bad action'})
                except ValueError as e: return self._send(200, dict(copie.info(), ok=False, msg=str(e)))
                return self._send(200, dict(copie.info(), ok=not msg, msg=msg))
            elif p == '/api/modelli':
                # (5.32) i modelli AI: scarica / controlla / ferma / elimina, e la cartella
                import modelli
                act = data.get('action'); ok, msg = True, ''
                if act == 'scarica': ok, msg = modelli.scarica(str(data.get('id')))
                elif act == 'elimina': ok, msg = modelli.elimina(str(data.get('id')))
                elif act == 'ferma': modelli.ferma()
                elif act == 'reset': ok, msg = modelli.scegli('')
                elif act == 'set': ok, msg = modelli.scegli(data.get('path') or '')
                elif act == 'pick':
                    got = core.pick_folder_native(modelli.scelta() or modelli.cartella(), 'SCN: choose the folder for the AI models')
                    if got is None: return self._send(200, {'ok': False, 'nodialog': True})
                    if not got: return self._send(200, {'ok': False, 'cancel': True})
                    ok, msg = modelli.scegli(got)
                else: return self._send(400, {'error': 'bad action'})
                return self._send(200, dict(modelli.elenco(), ok=ok, msg=msg))
            elif p == '/api/quit':
                # (4.33) la X della finestra: risponde subito e si spegne in sottofondo
                if data.get('posti'): PANNELLI.posti(data['posti'])      # (5.34) dove stavano le finestre staccate
                threading.Thread(target=quit_now, args=('finestra chiusa con la X',), daemon=True).start()
                for _ in range(50):                                  # (5.33) quando risponde, il ping dice gia' che si sta chiudendo
                    if _QUITTING[0]: break
                    time.sleep(.01)
                return self._send(200, {'ok': True})
            elif p == '/api/bugreport_state':
                cp = crash_prev_once()                               # si chiede una volta sola
                try: q = len([n for n in os.listdir(REPORT_DIR) if n.endswith('.zip')])
                except OSError: q = 0
                return self._send(200, {'crash_prev': cp, 'queued': q, 'online': bool(_report_url())})
            elif p == '/api/report':
                f = make_report(); log_line('report creato: ' + os.path.basename(f))
                try: core.open_path(HERE)
                except Exception: pass
                return self._send(200, {'ok': True, 'file': os.path.basename(f)})
            elif p == '/api/rest_tile':                             # (5.32) zoom del pannello R: un pezzo della foto ai pixel veri
                nm = os.path.basename(data.get('name', ''))
                try: return self._send(200, core.rest_tile(nm, data.get('params') if isinstance(data.get('params'), dict) else {}, data))
                except Exception as e:
                    log_line(f'pannello R {nm}, zoom: ' + traceback.format_exc()[-400:]); return self._send(200, {'ok': False, 'error': str(e)[:200]})
            elif p in ('/api/rest_try', '/api/rest_apply'):
                # (4.69) pannello R: prova e salva il restauro scelto a mano (forza della polvere, puntini da lasciare o
                # da togliere, quanto restauro dei colori)
                nm = os.path.basename(data.get('name', '')); fp = film_paths(nm)
                try:
                    if p == '/api/rest_try':
                        w_ = max(600, min(3000, int(_num(data.get('w', 1600), 1600))))
                        if fp and not os.path.exists(core.rest_files(nm)[1][:-4] + '.tif'): h.worker._bg_wait()   # (5.32) il TIFF di un fotogramma si scrive dopo il JPG
                        return self._send(200, core.rest_try(nm, data.get('params') or {}, w_, data.get('esp') if isinstance(data.get('esp'), dict) else None, orig=data.get('orig') is True))
                    if HUB.busy: return self._send(200, {'ok': False, 'error': 'scanner at work: try again in a moment'})
                    if fp: h.worker._bg_wait()                # (5.32) come per la rotazione: prima finiscono le scritture in coda
                    r_ = core.rest_apply(nm, data.get('params') or {})
                    import copie; copie.sveglia()
                    make_thumb(r_['path'], nm)
                    v_ = int(time.time() * 1000); card = next((x for x in HUB.results if x['name'] == nm), None)
                    if card is not None:
                        card.update(v=v_, rest=r_['summary'])
                        if r_.get('recut'): card.update(note=r_['note'], warn=bool(r_.get('warn')), secs=r_['secs'], tipo=r_.get('tipo'), tipo_det=r_.get('tipo_det', ''), forzato=bool(r_.get('forzato')))      # (5.34) raddrizzata: la foto e' stata ritagliata, come dal laboratorio
                        HUB.push('results_reset', results=HUB.results[:60])
                    if r_.get('recut'):
                        h.push('result_update', name=nm, v=v_); h.push('result_note', name=nm, note=r_['note'])
                        h.push('result_tipo', name=nm, tipo=r_.get('tipo'), tipo_det=r_.get('tipo_det', ''), forzato=bool(r_.get('forzato')))
                        threading.Thread(target=core.rebuild_catalog, daemon=True).start()
                    if PANNELLI.vivi: h.push('pan_fatto', nome=nm)      # (5.34) con un pannello staccato le altre finestre non sanno di questo APPLY
                    return self._send(200, dict(r_, v=v_))
                except Exception as e:
                    log_line(f'pannello R {nm}: ' + traceback.format_exc()[-400:])
                    return self._send(200, {'ok': False, 'error': str(e)})
            elif p == '/api/dritto':                              # (5.34) la sezione "straighten" di EDIT: prepara il taglio, livella, chiudi
                nm = os.path.basename(str(data.get('name') or '')); az = data.get('action')
                try:
                    if az == 'via': core.dritto_via(nm); return self._send(200, {'ok': True})
                    if az == 'livella': return self._send(200, core.dritto_livella(nm, data.get('ruota') or 0, data.get('a') or [0, 0], data.get('b') or [0, 0]))
                    if az == 'prepara': core.dritto_base(nm); return self._send(200, {'ok': True})
                except Exception as e:
                    log_line(f'EDIT, straighten {nm}: ' + traceback.format_exc()[-400:]); return self._send(200, {'ok': False, 'error': str(e)[:200]})
                return self._send(400, {'error': 'unknown action'})
            elif p == '/api/esperto_rete':                        # (5.32) il rumore con la rete SCUNet, su una foto, quando lo chiede chi usa SCN
                import esperto
                nm = os.path.basename(str(data.get('name') or '')); az = data.get('azione')
                if not re.fullmatch(r'[\w\-]{1,80}', nm): return self._send(400, {'error': 'bad name'})
                if az == 'ferma': esperto.rete_ferma(); return self._send(200, {'ok': True, 'stato': esperto.STATO})
                src = core.rest_files(nm)[1]
                if az == 'via' and os.path.exists(src):
                    if HUB.busy: return self._send(200, {'ok': False, 'error': 'scanner at work: try again in a moment'})
                    ok, m = esperto.rete_avvia(nm, lambda: (core.extras_wait(nm), core._rest_load(nm)['g'])[1], core.rest_rete(nm))
                    return self._send(200, {'ok': ok, 'error': m, 'stato': esperto.STATO})
                n = 0
                try:
                    with Image.open(src) as im: n = im.width * im.height
                except Exception: pass
                return self._send(200, {'ok': True, 'modello': bool(esperto.modello()), 'fatta': os.path.exists(core.rest_rete(nm)), 'stato': esperto.STATO, 'mpx': round(n / 1e6, 1)})
            elif p == '/api/update_get':                          # (5.32) UPDATE: scarica e controlla la versione nuova; poi la pagina chiama update_now
                import aggiorna
                if not agg_json()['puo'] or agg_json()['perche']: return self._send(200, {'ok': False, 'error': agg_json()['perche'] or 'not possible here'})
                if AGG['fase'] == 'pronto' and aggiorna.pronto(): _AGG_CHIESTA[0] = True; return self._send(200, {'ok': True, 'pronto': True})
                if not _AGG_REL[0]: return self._send(200, {'ok': False, 'error': 'no new version found'})
                _AGG_CHIESTA[0] = True; h.state.pop('agg_salta', None)
                threading.Thread(target=prepara_update, args=(*_AGG_REL[0], True), daemon=True).start()
                return self._send(200, {'ok': True})
            elif p == '/api/update_now':                          # (5.32) si chiude, si aggiorna e si riapre
                import aggiorna
                if h.busy: return self._send(200, {'ok': False, 'error': 'busy'})
                if not aggiorna.pronto(): return self._send(200, {'ok': False, 'error': 'not ready'})
                _RIAPRI[0] = True; self._send(200, {'ok': True})
                threading.Thread(target=quit_now, args=('aggiornamento',), daemon=True).start(); return
            elif p == '/api/condivisione':                        # (5.32) scanner condiviso: accendi, codice, abbina, togli
                import condivisione
                a_ = data.get('azione')
                try:
                    if a_ == 'attiva':
                        on = bool(data.get('on')); condivisione.modifica(lambda c: c.update(attivo=on))
                        COND.avvia() if on else COND.ferma()
                    elif a_ == 'codice':
                        if not COND.srv: return self._send(200, {'ok': False, 'error': COND.errore or 'turn on sharing first'})
                        COND.crea_codice()
                    elif a_ == 'togli': COND.togli(str(data.get('id')))
                    elif a_ == 'lanusb':                   # (5.32) lo scanner e' condiviso anche con LAN USB: di serie no
                        import vicini
                        if not hasattr(vicini, 'accendi'): return self._send(400, {'error': 'bad action'})
                        vicini.accendi(data.get('on') is True)
                    elif a_ == 'cerca':
                        io_ = condivisione.server_id()
                        return self._send(200, {'ok': True, 'trovati': [v for v in condivisione.cerca() if v['id'] != io_]})
                    elif a_ == 'abbina':
                        sid = condivisione.abbina(data.get('indirizzo'), data.get('codice'))
                        try: condivisione.Remoto(sid, ricorda=True).stato()       # il nome dello scanner, per l'elenco
                        except Exception as e: log_line(f'condivisione: {e}')
                        return self._send(200, {'ok': True, 'cond': COND.pubblico(), 'scanner': {'backend': 'remoto', 'id': sid, 'name': condivisione.nome_remoto(sid)}})
                    elif a_ == 'dimentica':
                        if h.busy: return self._send(200, {'ok': False, 'error': 'busy'})
                        condivisione.dimentica(str(data.get('id')))
                    elif a_ != 'stato': return self._send(400, {'error': 'bad action'})
                except condivisione.Rifiutato:
                    return self._send(200, {'ok': False, 'error': 'the other computer did not accept the code: it is wrong, already used or expired. Make a new one there.'})
                except (OSError, ValueError, RuntimeError) as e:
                    return self._send(200, {'ok': False, 'error': ('no SCN that shares a scanner answers there: check that sharing is on, and the firewall of that computer. ' if isinstance(e, OSError) else '') + str(e)})
                return self._send(200, {'ok': True, 'cond': COND.pubblico()})
            elif p == '/api/update':                              # (5.29) DOWNLOAD dall'avviso: lo zip nel browser
                u_ = UPDATE.get('page' if data.get('what') == 'page' else 'url', '')
                if u_.startswith('https://'): webbrowser.open(u_)
                return self._send(200, {'ok': bool(UPDATE)})
            elif p == '/api/open':
                what = data.get('what')
                nm = os.path.basename(data.get('name', '')); fp = film_paths(nm)
                import copie
                target = {'cartella': copie.da_aprire() if what == 'cartella' else '', 'registro': core.REGISTRO, 'arrivo': core.DIR_ARRIVO, 'copie': copie.dest() if copie.leggi()['attivo'] else core.DIR_EXPORT}.get(what) or \
                    (fp[1] if fp else os.path.join(DIR_PRONTE, nm + '.png'))
                rp = os.path.join(core.DIR_REST, nm + '.png')          # (3.59) c'e' la copia restaurata: si apre quella
                if not what and not fp and os.path.exists(rp): target = rp
                if what == 'copie' and target == core.DIR_EXPORT: os.makedirs(target, exist_ok=True)      # (5.33) prima della prima copia non c'e'
                if os.path.exists(target): core.open_path(target)
            elif p == '/api/nome':                                       # (5.32) il nome scritto a mano sulla scheda
                nm = LY.front_of(os.path.basename(str(data.get('name') or '')))
                if not core.NOMINABILE.fullmatch(nm) or not (film_paths(nm) or os.path.exists(os.path.join(DIR_PRONTE, nm + '.png'))):
                    return self._send(404, {'error': 'no such photo'})
                d = core.nomi_set({nm: str(data.get('nome') or '')[:300]}); h.push('nomi', nomi=d)
                h.set_status(f'{nm} is now called “{d[nm]}”. The copy with this name is in {LY.display_path("named")}.' if d.get(nm) else f'{nm}: name removed.', 'ok')
                threading.Thread(target=core.rebuild_catalog, daemon=True).start()
                return self._send(200, {'ok': True, 'nome': d.get(nm, '')})
            elif p == '/api/iptc':                                       # (5.33) i dati delle foto (IPTC), dal LOG: una foto o tante insieme
                import iptc
                act = data.get('action'); tutte = {x[0] for x in __import__('copie').foto()}
                nomi = [n for n in dict.fromkeys(LY.front_of(os.path.basename(str(x))) for x in (data.get('nomi') or [])[:5000]) if n in tutte]
                def scrivi(ns):
                    try:
                        for i in range(0, len(ns), 10):
                            iptc.scrivi_ora(ns[i:i + 10])
                            if len(ns) > 10 and not h.busy: h.set_status(f'INFO: {min(i + 10, len(ns))} of {len(ns)} photos', 'ok')
                        if ns: core.rebuild_catalog()
                    except Exception: log_line('INFO: ' + traceback.format_exc()[-300:])
                try:
                    if act == 'annulla': fatte = iptc.annulla()
                    elif not nomi: return self._send(200, {'ok': False, 'msg': 'INFO: PHOTO NOT FOUND'})
                    elif act == 'leggi': return self._send(200, iptc.info_tante(nomi))
                    elif act == 'salva' and isinstance(data.get('campi'), dict) and all(isinstance(data.get(k) or [], list) for k in ('piu', 'meno')):
                        fatte = iptc.salva(nomi, data['campi'], data.get('piu') or [], data.get('meno') or [])
                    else: return self._send(400, {'error': 'bad action'})
                    h.push('iptc', iptc=iptc.segnate())
                    if fatte: iptc.scrivi_ora(fatte[:1]); threading.Thread(target=scrivi, args=(fatte[1:] or fatte,), daemon=True).start()
                    if not h.busy: h.set_status(f'INFO written in {len(fatte)} photo{"s" if len(fatte) != 1 else ""}.' if fatte else 'INFO: nothing to change.', 'ok')
                    d_ = iptc.leggi()['foto']; nm_ = core.nomi_load()
                    return self._send(200, dict(iptc.info_tante(nomi) if nomi else {'ok': True}, fatte=len(fatte), tutte=iptc.tutte_etichette(),
                                                righe={n: [(d_.get(n) or {}).get('title') or nm_.get(n, ''), (d_.get(n) or {}).get('keywords') or []] for n in fatte}))
                except ValueError as e: return self._send(200, {'ok': False, 'msg': str(e)})
            elif p == '/api/cancella':                                   # (5.33) cancellare le foto: la conferma, via, UNDO, per sempre
                import cestino, volti
                act = data.get('action'); nomi = [n for n in (data.get('nomi') if isinstance(data.get('nomi'), list) else []) if cestino.valido(n)][:5000]
                if act == 'guarda': return self._send(200, dict(ok=True, **cestino.guarda(nomi)))
                if act == 'stato': return self._send(200, dict(ok=True, **cestino.stato()))
                if act == 'apri': os.makedirs(cestino.cartella(), exist_ok=True); core.open_path(cestino.cartella()); return self._send(200, {'ok': True})
                if act not in ('via', 'rimetti', 'svuota'): return self._send(400, {'error': 'bad action'})
                if act == 'svuota': return self._send(200, dict(ok=True, tolte=cestino.svuota(), **cestino.stato()))
                if h.busy: return self._send(200, {'ok': False, 'msg': 'SCN is working on some photos: try again when it has finished.'})
                if act == 'via':
                    import ritocco
                    ritocco.scarta(nomi); core.extras_wait(*nomi)
                    if any(film_paths(n) for n in nomi): h.worker._bg_wait()
                    with _assign_lock: fatti, no = cestino.cancella(nomi)
                    via = set(fatti) | {r['name'] for r in h.results if LY.has_front(r['name']) and LY.front_of(r['name']) in fatti and not os.path.exists(os.path.join(DIR_PRONTE, r['name'] + '.png'))}
                    schede_via(h, via)
                    r_ = {'ok': bool(fatti), 'fatti': fatti, 'aperti': [n for n, x in no if x == 'open'], 'mancanti': [n for n, x in no if x == 'missing']}
                else:
                    with _assign_lock: ok_, occ = cestino.rimetti()
                    schede_torna(h, ok_)
                    r_ = {'ok': bool(ok_), 'fatti': ok_, 'occupati': occ}
                _cand_cache.clear(); h.push('results_reset', results=h.results[:60]); h.push('counter', counter=folder_stats()[0], backs=backs_count()); h.push('nomi', nomi=core.nomi_load()); h.push('iptc', iptc=__import__('iptc').segnate())
                try: h.push('volti', **volti.public())
                except Exception: pass
                threading.Thread(target=core.rebuild_catalog, daemon=True).start()
                return self._send(200, r_)
            elif p == '/api/lut':                                        # (5.33) rullini e LUT
                import lut
                act = data.get('action')
                if act == 'provini':
                    g = lut.elenco()
                    try: f_ = core.rest_provini(str(data.get('name') or ''), data.get('params') or {}, [n for x in g for n in x['nomi']])
                    except RuntimeError as e: return self._send(200, {'ok': False, 'msg': str(e)})
                    return self._send(200, {'ok': True, 'gruppi': g, 'foto': f_})
                if act == 'togli':
                    lut.togli(str(data.get('nome') or '')); h.push('ritocco', rit=rit_json())
                elif act != 'elenco': return self._send(400, {'error': 'bad action'})
                return self._send(200, {'ok': True, 'gruppi': lut.elenco()})
            elif p == '/api/ritocco':                                    # (5.33) i preset della finestra EDIT
                import ritocco
                act = data.get('action'); q_ = str(data.get('nome') or ''); n_ = 0
                try:
                    if act == 'salva' and isinstance(data.get('params'), dict): q_ = ritocco.salva(q_, data['params'])
                    elif act == 'togli': ritocco.togli(q_)
                    elif act == 'modello': ritocco.modello(bool(data.get('attivo')), q_ or None)
                    elif act == 'dai':
                        tutte = {x[0] for x in __import__('copie').foto()}
                        n_ = ritocco.dai([n for n in (LY.front_of(os.path.basename(str(x))) for x in (data.get('nomi') or [])[:5000]) if n in tutte], q_)
                    elif act == 'annulla': n_ = ritocco.annulla()
                    elif act == 'ferma': n_ = ritocco.ferma()
                    elif act != 'elenco': return self._send(400, {'error': 'bad action'})
                    if act != 'elenco': h.push('ritocco', rit=rit_json())
                    return self._send(200, dict(ok=True, nome=q_, fatte=n_, preset=ritocco.leggi()['preset'], lut=__import__('lut').elenco(), **rit_json()))
                except ValueError as e: return self._send(200, {'ok': False, 'msg': str(e)})
            elif p == '/api/rotate':
                name = os.path.basename(str(data['name'])); k = data.get('k')
                if k not in (1, 2, 3): return self._send(400, {'error': 'invalid rotation'})
                if not any(os.path.exists(x) for x in film_paths(name) or [os.path.join(DIR_PRONTE, name + '.png')]): return self._send(404, {'error': 'no such photo'})      # (5.34) cancellata intanto: non e' un errore del programma
                try:   # ogni tua correzione e' un esempio in piu' per insegnare il verso giusto (per i prossimi aggiornamenti)
                    with open(os.path.join(core.HERE, 'modelli', 'verso_correzioni.jsonl'), 'a', encoding='utf-8') as fh:
                        fh.write(json.dumps({'t': time.time(), 'name': name, 'k': k}) + '\n')
                except Exception: pass
                fp = film_paths(name)
                if fp:                                       # pellicola: TIFF 16 bit e JPG insieme
                    h.worker._bg_wait()                       # (5.31) i TIFF si scrivono dietro le quinte dopo il JPG: prima finiscono
                    with core.FILE_LOCK:
                        core.film_extras(name, k)             # (5.32) prima il suo originale, se era stato ritoccato nel pannello R
                        core.film_rotate(fp[0], fp[1], k)     # (5.31) profilo colore e dpi restano, JPG rifatto dal TIFF, scrittura sicura
                    f = fp[1]
                else:
                    f = os.path.join(DIR_PRONTE, name + '.png')
                    t_rot = time.time(); im = None
                    with core.FILE_LOCK:                      # mai mentre la lettura del retro sta riscrivendo lo stesso file
                        try: im = core.png_rotate_fast(f, k)      # (4.86) 0,5 s invece di 3-4 s
                        except Exception:
                            im = None; core.log_line('rotazione veloce non riuscita, strada di sempre: ' + traceback.format_exc()[-300:])
                        if im is None:
                            with Image.open(f) as im0:
                                im0.load(); dpi = im0.info.get('dpi', (300, 300)); keep = _keep_text(im0); icc = im0.info.get('icc_profile')
                                im = im0.transpose({1: Image.ROTATE_90, 3: Image.ROTATE_270, 2: Image.ROTATE_180}[k])
                            __import__('upath').scrivi(f, lambda t: im.save(t, 'PNG', dpi=dpi, pnginfo=keep, **({'icc_profile': icc} if icc else {})))
                    core.rotate_extras_later(name, k)         # (4.86) master 16 bit e copie: dopo, in coda
                if fp: make_thumb(f, name)
                else:
                    try:                                       # (4.86) la miniatura che c'e' gira e basta (non si rilegge la foto)
                        mp_ = os.path.join(DIR_MINI, name + '.png')
                        if os.path.exists(mp_):
                            with Image.open(mp_) as t_:
                                t_.load(); t2 = t_.transpose({1: Image.ROTATE_90, 3: Image.ROTATE_270, 2: Image.ROTATE_180}[k])
                            t2.save(mp_)
                        else:
                            th = im.convert('RGBA'); th.thumbnail((420, 420)); th.save(mp_)
                    except Exception:
                        make_thumb(f, name)
                    core.log_line(f'girata {name} ({k * 90} gradi) in {time.time() - t_rot:.2f} s · copie in coda')
                if not fp and not LY.is_back(name):   # (5.03)
                    # la forma usata per abbinare i retri deve seguire il fronte girato (prima restava quella vecchia
                    # e il retro veniva abbinato/girato rispetto al verso sbagliato)
                    try:
                        mp = os.path.join(core.DIR_FORME, name + '.png')
                        if os.path.exists(mp):
                            m = __import__('upath').imread(mp, cv2.IMREAD_GRAYSCALE)
                            rk = {1: cv2.ROTATE_90_COUNTERCLOCKWISE, 3: cv2.ROTATE_90_CLOCKWISE, 2: cv2.ROTATE_180}[k]
                            __import__('upath').imwrite(mp, cv2.rotate(m, rk))
                        for e in h.state.get('last_front', []):
                            if e.get('name') == name:
                                if e.get('k') is not None: e['k'] = (int(e['k']) - k) % 4
                                if k % 2: e['w_mm'], e['h_mm'] = e.get('h_mm'), e.get('w_mm')
                        save_state(h.state)
                    except Exception:
                        core.log_line('forma del fronte non girata: ' + traceback.format_exc()[-300:])
                if not LY.is_back(name):   # (5.03)
                    def _learn(path=f):
                        try:
                            a = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
                            if a is None: return
                            al = a[..., 3] if a.ndim == 3 and a.shape[2] == 4 else None
                            core.engine.learn_orientation(a[..., :3] if a.ndim == 3 else a, al, core.log_line)
                        except Exception:
                            core.log_line('verso, esempio non salvato: ' + traceback.format_exc()[-300:])
                    threading.Thread(target=_learn, daemon=True).start()
                for r in h.results:
                    if r['name'] == name: r['v'] = int(time.time() * 1000)
                h.push('result_update', name=name, v=int(time.time() * 1000))
            elif p == '/api/assign':
                back = os.path.basename(data['back']); front = os.path.basename(data['front']) if data.get('front') else None
                if not os.path.exists(os.path.join(DIR_PRONTE, back + '.png')):
                    h.push('results_reset', results=h.results[:60])
                    return self._send(404, {'error': 'this back was already moved or renamed'})
                if not LY.is_back(back):                      # (5.33) una foto che in realta' e' un retro
                    new, no_ = front_to_back(back, front, int(data.get('k', 0)))
                    if not new: return self._send(200, {'ok': False, 'error': no_})
                else: new = assign_back(back, front, int(data.get('k', 0)))
                threading.Thread(target=core.rebuild_catalog, daemon=True).start()
                h.set_status(f'Back filed: {new}.png' if front else f'Back set aside as {new}.png')
                return self._send(200, {'ok': True, 'name': new})
            elif p == '/api/notback':
                back = os.path.basename(str(data.get('back') or ''))
                if not back or not os.path.exists(os.path.join(DIR_PRONTE, back + '.png')):
                    return self._send(404, {'error': 'this back was already moved or renamed'})
                new = back_to_front(back)
                h.set_status(f'{back} is not a back: it is now {new}.png, a photo on its own')
                return self._send(200, {'ok': True, 'name': new})
            elif p == '/api/scanner':
                if h.busy: return self._send(409, {'error': 'busy'})
                be = data.get('backend', core.driver_serie())
                if be not in ('wia', 'twain', 'twain64', 'cartella', 'escl', 'sane', 'wsd', 'ipp', 'esclusb', 'ica', 'remoto'): return self._send(400, {'error': 'invalid scanner type'})
                sc = {'backend': be, 'id': data.get('id') or None, 'name': data.get('name') or ''}
                if be == 'remoto':                            # (5.32) solo uno scanner gia' abbinato
                    import condivisione
                    if sc['id'] not in condivisione.leggi()['server']: return self._send(400, {'error': 'Pair that scanner first: SCANNER, shared scanner.'})
                if be == 'escl':                              # indirizzo scritto a mano: controllo che risponda
                    import escl
                    try:
                        base = escl.normalize(sc['id'])
                        try:
                            caps = escl.capabilities(base, timeout=8)
                        except Exception:
                            # (4.63) non risponde li': stesse porte e strade delle multifunzione (Kyocera 9095/9096, 8080...)
                            b2 = escl.find_on_host(escl.host_of(base))
                            if not b2: raise
                            base = b2; caps = escl.capabilities(base, timeout=8)
                        sc['id'] = base; sc['name'] = sc['name'] or caps['make_model'] + ' · network'
                    except Exception as e:
                        # (5.34) macOS 15: senza il permesso "rete locale" ogni indirizzo di casa risponde "no route to host"
                        mac = ' If the address is right, open System Settings, Privacy & Security, Local Network, turn SCN on, then close and open SCN.' if sys.platform == 'darwin' and 'No route to host' in str(e) else ''
                        return self._send(400, {'error': f'no AirScan / eSCL scanner answers at {sc["id"]} ({e}). On office printers it is '
                                                         f'often switched off: turn on AirPrint / eSCL in the printer web settings.' + mac})
                scanner_log(h.state.get('scanner'), sc)
                h.state['scanner'] = sc; h.state['setup_done'] = True; core.CFG.clear(); core.CFG.update(sc); h.sync_film()
                if be != 'cartella': h.state.pop('scanner_info', None)
                h.limita(); save_state(h.state); h.push('settings', settings=h.settings())          # (5.33) il limite dello scanner di prima non vale piu'
                h.preview = None; h.boxes = []; h.source = None
                h.push('device', device=h.device_json()); h.push('boxes', boxes=[])
                if core_health: threading.Thread(target=lambda: core_health.check(force=True), daemon=True).start()
                msg = {'wia': f'Scanner: {sc["name"] or "WIA"}. Press SCAN ALL: glass size and resolutions are read from the scanner.',
                       'twain': f'TWAIN scanner: {sc["name"]}. Press SCAN ALL.',
                       'twain64': f'TWAIN 64-bit scanner: {sc["name"]}. Press SCAN ALL.',
                       'wsd': f'Network scanner (WSD): {sc["name"]}. Press SCAN ALL.',
                       'ipp': f'Network scanner (IPP Scan): {sc["name"]}. Press SCAN ALL.',
                       'esclusb': f'USB scanner (eSCL): {sc["name"]}. Press SCAN ALL.',
                       'ica': f'Scanner: {sc["name"]}. Press SCAN ALL.',
                       'remoto': f'Shared scanner: {sc["name"]}. Put the photos on that scanner and press SCAN ALL.',
                       'escl': f'Network scanner (AirScan / eSCL, no driver): {sc["name"]}. Press SCAN ALL.',
                       'sane': f'Universal driver (SANE): {sc["name"]}. Press SCAN ALL (prints) or choose FILM for the film unit.',
                       'cartella': f'Folder mode: scan the whole glass with ANY program and save it in {LY.display_path("inbox")}. '   # (5.03)
                                   'It is cropped automatically as soon as it arrives.'}[be]
                h.set_status(msg)
                if be == 'cartella':
                    try: core.open_path(core.DIR_ARRIVO)
                    except Exception: pass
            elif p == '/api/sane_prepare':
                # scanner USB senza driver (o col driver del produttore): gli si assegna WinUSB di Windows a mano,
                # in Gestione dispositivi. Niente certificati ne' driver di terze parti: si annulla da li'.
                import sane
                nm = data.get('model') or data.get('name') or 'the scanner'
                if os.name != 'nt':                     # (4.17) su Mac e Linux SANE usa lo scanner cosi' com'e'
                    return self._send(200, {'ok': False, 'steps': 'On this system nothing to prepare: SANE drives the scanner as it is. '
                                            'If it is not listed, check it is on and connected, then press CHECK.'})
                if not sane.available():
                    threading.Thread(target=lambda: sane.ensure(log_line), daemon=True).start()
                sane.open_device_manager()
                warn = (' NOTE: it currently uses the maker\'s driver: after this, the maker\'s program will not see it until you undo.'
                        if data.get('state') == 'driver_originale' else '')
                h.set_status('Universal driver for ' + nm + ': ' + sane.WINUSB_STEPS.format(name=data.get('name') or nm) + warn, 'warn')
                return self._send(200, {'ok': True, 'steps': sane.WINUSB_STEPS.format(name=data.get('name') or nm) + warn})
            elif p == '/api/setup_done':
                h.state['setup_done'] = True; save_state(h.state)
            elif p == '/api/calibrate':
                if h.busy: return self._send(409, {'error': 'busy'})
                ref = data.get('ref') or ''
                if len(ref) < 50: return self._send(400, {'error': 'reference file missing'})
                h.cmd_calibrate(ref, os.path.basename(data.get('name') or ''))
            elif p == '/api/calibration_reset':
                colour.remove_calibration(data.get('medium') or 'stampe')
                h.push('device', device=h.device_json()); h.set_status('Calibration removed: back to the scanner\'s own colours.')
            elif p == '/api/twain':
                def inst():
                    h.set_status('Installing TWAIN support (internet needed, once only)…', 'warn')
                    import scanners
                    ok = scanners.ensure_twain()
                    h.set_status('TWAIN support ready: open the SCANNER list again.' if ok else
                                 'Could not install TWAIN support (check your connection).', 'ok' if ok else 'warn')
                    h.push('twain_ready', ok=ok)
                threading.Thread(target=inst, daemon=True).start()
            elif p == '/api/always':
                if h.busy: return self._send(409, {'error': 'busy'})
                threading.Thread(target=always_on, daemon=True).start()
            elif p == '/api/usb':
                ok = core.usb_no_suspend()
                h.set_status('USB sleep disabled: Windows will no longer power down the scanner port.' if ok else
                             'Could not change the USB power settings.', 'ok' if ok else 'warn')
            elif p == '/api/reanalyse':
                # tasto AI su una scheda: il modello locale rifa' l'analisi di QUELLA foto (un altro tentativo)
                name = os.path.basename(str(data.get('name') or ''))
                if not deep.ready():
                    h.set_status('The reader is off or still installing: choose ITA-OCR (or 9B) in SCANNER to read a photo again.', 'warn')
                    return self._send(200, {'ok': False})
                if isinstance(data.get('nomi'), list):        # (5.33) piu' foto insieme (#16): una per volta
                    nn_ = [os.path.basename(str(x)) for x in data['nomi'][:5000]]; nn_ = [x for x in dict.fromkeys(nn_) if x not in _REAN_Q and x not in _REAN_RUN]
                    _REAN_Q.extend(nn_)
                    if not _REAN_VIA[0] and _REAN_Q: _REAN_VIA[0] = True; threading.Thread(target=reanalyse_tante, daemon=True).start()
                    return self._send(200, {'ok': True, 'n': len(nn_)})
                if name in _REAN_RUN: return self._send(200, {'ok': True, 'running': True})
                threading.Thread(target=reanalyse_one, args=(name,), daemon=True).start()
            elif p == '/api/reread':
                # rilettura dell'archivio col modello di adesso: parte (e si ferma) solo quando lo chiede l'utente
                on = bool(data.get('on'))
                core.BACKFILL['rileggi'] = on; h.state['rileggi'] = on; save_state(h.state)
                log_line('rilettura dell\'archivio: ' + (f"chiesta ({core.BACKFILL['vecchie']} foto lette da un modello o da domande piu' vecchie)" if on else 'fermata'))
                h.push('deep', deep=deep.status(), backfill=dict(core.BACKFILL))
                if on and deep.ready() and not core.BACKFILL['running']:
                    threading.Thread(target=lambda: core.ocr_backfill(lambda: HUB.busy, on_front=front_done), daemon=True).start()
                h.set_status(('Re-reading the archive with the current model, in the background. Press STOP in ARCHIVE to pause it.' if on else
                              'Archive re-reading stopped. New scans are still analysed.'), 'ok')
            elif p == '/api/cutlab':
                # (4.24) LABORATORIO DI SCONTORNO: open / preview non toccano niente; apply salva le regolazioni della foto
                # e la rifa' come RECUT (il file di prima va in scontorno_prima)
                act = data.get('action'); nm_ = os.path.basename(str(data.get('name') or ''))
                try:
                    if act == 'open': return self._send(200, core.cutlab_open(nm_))
                    if act == 'preview':
                        return self._send(200, core.cutlab_preview(nm_, data.get('tune'), data.get('mode') if data.get('mode') in ('fast', 'draft') else 'full',
                                                                   int(data.get('seq') or 0), data.get('result', True) is not False))
                    if act == 'side':       # (4.88) strumento LATO: le rette candidate
                        return self._send(200, core.cutlab_side(nm_, data.get('tune'), str(data.get('side') or '')))
                    if act == 'level':      # (4.96) strumento LIVELLA: di quanto girare perche' la linea sia dritta
                        return self._send(200, core.cutlab_level(nm_, data.get('tune'), data.get('a') or [0, 0], data.get('b') or [0, 0]))
                    if act == 'tile':
                        return self._send(200, core.cutlab_tile(nm_, data.get('x', 0), data.get('y', 0), data.get('w', 1), data.get('h', 1), data.get('max', 1600)))
                    if act == 'close':
                        core.cutlab_close(nm_ or None, data.get('sid')); LAB_DIRTY.update(name=None, asking=False)
                        if data.get('win'): LAB_DIRTY['winclose'] = True
                        return self._send(200, {'ok': True})
                    if act == 'dirty':      # (4.52) la finestra sa se nel laboratorio ci sono modifiche non salvate
                        LAB_DIRTY.update(name=(nm_ or None) if data.get('dirty') else None, asking=bool(data.get('asking')))
                        if data.get('win'): LAB_DIRTY['winclose'] = True
                        return self._send(200, {'ok': True})
                    if act == 'dirty?':
                        return self._send(200, {'ok': True, 'dirty': bool(LAB_DIRTY.get('name')) and 'labm' not in PANNELLI.vivi, 'asking': bool(LAB_DIRTY.get('asking')),
                                                'winclose': bool(LAB_DIRTY.get('winclose'))})
                    if act == 'apply':
                        # (4.52) SALVA SEMPRE: se SCN e' occupato (scansione, altro recut) la modifica va in coda e si fa appena
                        # si libera, invece di andare persa; la finestra riceve 'lab_apply' (in coda / in corso / salvata / errore)
                        tune_ = data.get('tune') if isinstance(data.get('tune'), dict) else None
                        core.tagli_set(nm_, tune_)
                        tp_ = (tune_ or {}).get('tipo'); tp_ = tp_ if tp_ in core.engine.TIPI_FORZABILI else 'auto'
                        st_ = lab_apply_enqueue(nm_, tp_)
                        LAB_DIRTY.update(name=None, asking=False)
                        if data.get('win'): LAB_DIRTY['winclose'] = True
                        return self._send(200, {'ok': True, 'stato': st_})
                    if act == 'status':
                        return self._send(200, {'ok': True, 'stati': dict(LAB_STATE)})
                except Exception as e:
                    log_line('laboratorio: ' + traceback.format_exc()[-600:])
                    return self._send(200, {'ok': False, 'error': str(e)[:200]})
                return self._send(200, {'ok': False, 'error': 'unknown action'})
            elif p == '/api/pannelli':                             # (5.34) i pannelli staccati (pannelli.py)
                if data.get('azione') == 'ce':                       # la foto aperta di la' c'e' ancora?
                    nm = os.path.basename(str(data.get('nome') or '')); return self._send(200, {'ok': True, 'ce': bool(nm) and os.path.exists(core.rest_files(nm)[1])})
                r_ = PANNELLI.fai(data); return self._send(200, r_) if r_ is not None else self._send(400, {'error': 'bad request'})
            elif p == '/api/recut':
                names = [os.path.basename(str(x)) for x in (data.get('names') or [])] or core.expand_names(data.get('range', ''))
                if h.busy: return self._send(200, {'ok': False, 'error': 'busy'})
                if not names:
                    h.set_status('Recut: write which scans (for example CS_0001-CS_0010) or use the ✂ on a card.', 'warn')
                    return self._send(200, {'ok': False, 'error': 'no names'})
                tp_ = data.get('tipo'); tp_ = tp_ if tp_ in ('auto',) + tuple(core.engine.TIPI_FORZABILI) else None
                threading.Thread(target=recut_job, args=(names, bool(data.get('backs', True)), tp_), daemon=True).start()
            elif p == '/api/feeder':
                # (3.78) documenti dall'alimentatore (ADF), anche fronte/retro · (3.82) anche dal vetro, pagine pulite, PDF cercabile
                if h.busy: return self._send(200, {'ok': False, 'error': 'busy'})
                st = core.doc_state()
                err = doc_blocked(st, dict(data, action='scan'))
                if err: return self._send(200, dict(st, ok=False, error=err))
                src_ = 'glass' if data.get('source') == 'glass' else 'feeder'
                be_ = (h.state.get('scanner') or {}).get('backend', core.driver_serie())
                if src_ == 'feeder' and be_ not in FEEDER_BE + ('remoto', 'sane') + (('twain',) if os.name == 'nt' else ()):   # (5.31) anche eSCL di rete
                    h.set_status("The document feeder works with the WIA or the 64-bit TWAIN driver: choose one in SCANNER, or scan the pages FROM THE GLASS.", 'warn')
                    return self._send(200, {'ok': False, 'error': 'not wia'})
                if src_ == 'glass' and be_ == 'cartella':
                    h.set_status("Choose a scanner or add files to this document.", 'warn')
                    return self._send(200, {'ok': False, 'error': 'folder'})
                dpi_ = max(75, min(600, h.print_max(), int(_num(data.get('dpi'), 300) or 300)))       # (5.33) quella che si vede: 100 (o un numero scritto) diventava 300 senza dirlo
                mode_ = data.get('mode') if data.get('mode') in ('color', 'gray', 'bw') else ('color' if data.get('color', True) else 'gray')
                o_ = data.get('opts') if isinstance(data.get('opts'), dict) else {}
                opts_ = {k_: bool(o_[k_]) for k_ in core.DOC_OPTS if k_ in o_}
                h.set_busy(True)
                h.worker.jobs.put(('feeder', dict(dpi=dpi_, color=mode_ == 'color', duplex=bool(data.get('duplex')), max_pages=int(data.get('max') or 0),
                                                  source=src_, mode=mode_, opts=opts_, review=True)))
            elif p == '/api/doc':
                return self._send(200, doc_command(h, data))
            elif p == '/api/anim':                              # (5.33) ANIMATION
                import animazione
                try: return self._send(200, dict(anim_fai(h, data), ok=True))
                except animazione.Errore as e: return self._send(200, {'ok': False, 'msg': str(e)})
            elif p == '/api/volti':
                # (4.1) PEOPLE: le stesse facce nelle foto dell'archivio. Tutto sul PC; i nomi li da' chi usa SCN.
                import volti
                act = data.get('action') or 'state'
                if act == 'scan':
                    if not volti.STATE['running']:
                        threading.Thread(target=lambda: volti.scan(push=lambda **k: h.push('volti', **k), logf=log_line), daemon=True).start()
                    return self._send(200, dict(volti.public(), ok=True, running=True))
                if act == 'stop':
                    volti.STATE['stop'] = True; return self._send(200, dict(volti.public(), ok=True))
                if act in ('name', 'merge', 'split', 'noface', 'move', 'diversi'):
                    if volti.STATE['running']: return self._send(200, {'ok': False, 'error': 'busy'})
                    volti.act(act, data)
                return self._send(200, dict(volti.state(), ok=True))
            elif p == '/api/pdf':
                names = [os.path.basename(str(x)) for x in (data.get('names') or [])] or core.expand_names(data.get('range', ''))
                if h.busy: return self._send(200, {'ok': False, 'error': 'busy'})
                if not names:
                    h.set_status('PDF: write which scans (for example CS_0001-CS_0010) or scan something first.', 'warn')
                    return self._send(200, {'ok': False, 'error': 'no names'})
                threading.Thread(target=pdf_job, args=(names, bool(data.get('backs', True))), daemon=True).start()
            elif p == '/api/check':
                h.set_status('Checking the scanner…')
                threading.Thread(target=lambda: (core_health.check(force=True), h.set_status(
                    {'pronto': 'Scanner ready.', 'scollegato': 'Scanner not visible: turn it on and check the USB cable.',
                     'servizio': 'Windows scanner service stopped: it will be restarted at the next scan.'}.get(core_health.state, 'No scanner is chosen, or it does not answer: open SCANNER and choose one.'),
                    'ok' if core_health.state == 'pronto' else 'warn')), daemon=True).start()
            else:
                return self._send(404, {'error': 'unknown command'})
            return self._send(200, {'ok': True})
        except KeyError as e:                           # (4.17) manca un dato nella richiesta: 400, non un errore del programma
            return self._send(400, {'error': 'missing ' + str(e)})
        except Exception as e:
            log_line(traceback.format_exc())
            return self._send(500, {'error': str(e)})
        finally:
            if blocca: blocca.release()

    def events(self):
        q = queue.Queue()
        u_ = parse_qs(urlparse(self.path).query); pn = u_.get('pannello', [''])[0]; pn = pn if pn in pannelli.ELENCO else ''      # (5.34) una finestra staccata si presenta
        if pn: q.pannello = pn
        with HUB.lock: HUB.clients.append(q)
        HUB.pinged = True; HUB.last_ping = time.time()
        try:
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream'); self.send_header('Cache-Control', 'no-store')
            self.send_header('Connection', 'keep-alive'); self.end_headers()
            if pn: PANNELLI.arriva(pn, u_.get('t', [''])[0][:40], q)
            self.wfile.write(f'data: {json.dumps(HUB.snapshot(), default=float)}\n\n'.encode()); self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=10)
                    self.wfile.write(f'data: {msg}\n\n'.encode())
                except queue.Empty:
                    self.wfile.write(b': ka\n\n')
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            with HUB.lock:
                if q in HUB.clients: HUB.clients.remove(q)
            if pn: PANNELLI.via(pn, q=q)


# ------------------------------------------------------------------ avvio
def open_window(port, force=False):
    """Apre la finestra dell'app. Se c'e' gia' la schermata di caricamento, e' lei a passare all'app da sola."""
    if '--hosted' in sys.argv: return                  # la finestra e' di window.py (WebView2): si aggancia da sola
    if SPLASH and not force: return
    url = f'http://127.0.0.1:{port}/'
    if not _edge_window(url):
        webbrowser.open(url)


def running_info(port):
    """Copia di SCN gia' aperta su questa porta: {'version', 'busy'} oppure None."""
    try:
        import urllib.request
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/ping', timeout=1.5) as r:
            d = json.loads(r.read())
            return d if d.get('app') in ('SCN', 'CRIT SCAN') else None
    except Exception:
        return None


def already_running(port):
    """Versione della copia di SCN gia' aperta su questa porta, oppure None."""
    try:
        import urllib.request
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/ping', timeout=1.5) as r:
            d = json.loads(r.read())
            return (d.get('version') or '?') if d.get('app') in ('SCN', 'CRIT SCAN') else None
    except Exception:
        return '?' if _port_busy(port) else None


def _porta_di_chi(port):
    """(5.34) macOS e Linux: i processi che ascoltano su quella porta (lsof; senza, ss)"""
    try:
        r = subprocess.run(['lsof', '-nP', f'-iTCP:{port}', '-sTCP:LISTEN', '-t'], capture_output=True, text=True, timeout=10).stdout
        return {int(x) for x in r.split() if x.isdigit()}
    except FileNotFoundError: pass
    r = subprocess.run(['ss', '-ltnpH', f'sport = :{port}'], capture_output=True, text=True, timeout=10).stdout
    return {int(x) for x in re.findall(r'pid=(\d+)', r)}


def _chiudi_copia_unix(port):
    """(5.34) macOS e Linux: qui netstat e taskkill di Windows non ci sono (dieci errori nel registro, e la copia appesa restava).
    Si chiude solo un processo che e' davvero SCN (server.py o window.py nella sua riga di comando): prima con garbo, poi di forza."""
    import signal
    try:
        for pid in _porta_di_chi(port) - {os.getpid()}:
            cmd = subprocess.run(['ps', '-p', str(pid), '-o', 'command='], capture_output=True, text=True, timeout=5).stdout
            if 'server.py' not in cmd and 'window.py' not in cmd:
                log_line(f'porta {port}: la tiene un altro programma (PID {pid}), non lo tocco'); continue
            os.kill(pid, signal.SIGTERM); t0 = time.time(); vivo = True
            while vivo and time.time() - t0 < 5:
                time.sleep(.1)
                try: os.kill(pid, 0)
                except OSError: vivo = False
            if vivo:
                try: os.kill(pid, signal.SIGKILL)
                except OSError: pass
            log_line(f'chiusa la copia appesa (PID {pid}, porta {port})')
    except FileNotFoundError: log_line(f'porta {port}: non so di chi e\' (mancano lsof e ss)')
    except Exception: log_line(traceback.format_exc())


def kill_port_owner(port):
    """Chiude il processo che tiene occupata la porta (una copia vecchia o appesa di SCN) e i suoi figli."""
    if os.name != 'nt': return _chiudi_copia_unix(port)      # (5.34)
    try:
        out = subprocess.run(['netstat', '-ano', '-p', 'tcp'], capture_output=True, text=True, creationflags=NOWIN, timeout=20).stdout
        pids = set()
        for ln in out.splitlines():
            p = ln.split()
            U = ln.upper()
            if len(p) >= 5 and p[1].endswith(f':{port}') and ('LISTEN' in U or 'ASCOLTO' in U) and p[-1].isdigit():
                pids.add(int(p[-1]))
        for pid in pids - {os.getpid()}:
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True, creationflags=NOWIN, timeout=20)
            log_line(f'chiusa la copia appesa (PID {pid}, porta {port})')
    except Exception:
        log_line(traceback.format_exc())


def _port_busy(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.5): return True
    except OSError:
        return False


def _port_free(port):
    """(3.76) nessuno ascolta su questa porta? Si prova a PRENDERLA (senza connettersi): e' istantaneo. Bussare a una
    porta chiusa invece su Windows fa aspettare ~2 s, e prima si bussava a 10 porte una dopo l'altra: 20 s all'avvio."""
    s_ = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'): s_.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s_.bind(('127.0.0.1', port)); return True
    except OSError:
        return False
    finally:
        s_.close()


def aspetta_chi_chiude(trovate, limite=None):
    """(5.33) UN MOTORE CHE SI STA CHIUDENDO NON SI RIUSA: finisce una foto o un taglio (anche un paio di minuti) e poi sparisce, e la finestra
    nuova restava senza motore. Si aspetta che la sua porta sia libera -> (le copie aperte adesso, True se si e' aspettato). None = dopo il
    limite e' ancora li'. La finestra vecchia lo ferma dopo 150 secondi: il limite e' poco di piu'"""
    limite = limite or float(os.environ.get('SCN_ATTESA_CHIUSURA') or 170); t0 = time.time(); atteso = False
    while True:
        via = [p_ for p_, (_v, i) in trovate.items() if i and i.get('closing')]
        if not via: return trovate, atteso
        if not atteso: atteso = True; log_line(f'SCN si sta ancora chiudendo (porta {via[0]}): aspetto che finisca, poi parto')
        while any(not _port_free(p_) and _port_busy(p_) for p_ in via):       # su Linux una porta appena chiusa non si puo' prendere per un minuto, ma non risponde piu' nessuno
            if time.time() - t0 > limite: return None, True
            time.sleep(.3)
        log_line(f'la copia di prima ha finito: riparto dopo {time.time() - t0:.1f} s'); trovate = probe_ports()


def probe_ports():
    """le copie di SCN gia' aperte: {porta: (versione, info)}, solo per le porte occupate, tutte insieme"""
    busy = [p_ for p_ in range(PORT, PORT + 10) if not _port_free(p_)]
    if not busy: return {}
    import concurrent.futures as cf
    def one(p_):
        v_ = already_running(p_); return p_, (v_, running_info(p_) if v_ is not None else None)
    with cf.ThreadPoolExecutor(len(busy)) as ex:
        return dict(ex.map(one, busy))


# (5.34) le scelte che cambiano una scansione, una riga corta nel registro quando cambiano: dai report non si capiva con che impostazioni
SCELTE = (('taglio', 'taglio'), ('formato', 'FILE'), ('polvere', 'DUST'), ('restauro', 'RESTORE'), ('supporto', 'supporto'), ('tipo', 'modo'), ('uscita', 'colore'))


def scelte(st):
    d = {'taglio': 'on', 'formato': 'png', 'polvere': False, 'restauro': False}
    return {k: st.get(k, d.get(k)) for k, _ in SCELTE}


def scelte_log(prima, dopo):
    v = lambda x: {True: 'on', False: 'off', None: '-'}[x] if x is None or isinstance(x, bool) else str(x)[:20]
    c = [f'{nome} {v(prima[k])} -> {v(dopo[k])}' for k, nome in SCELTE if prima[k] != dopo[k]]
    if c: log_line('impostazioni: ' + ' · '.join(c))


def scanner_log(prima, sc):
    """lo scanner scelto a mano. Senza indirizzi, e di quello condiviso da un altro computer non si scrive il nome"""
    prima = prima or {}
    if all((prima.get(k) or '') == (sc.get(k) or '') for k in ('backend', 'id', 'name')): return
    n = lambda s: (s.get('backend') or 'nessuno') + (f' "{s["name"]}"' if s.get('name') and s.get('backend') not in ('remoto', 'cartella') else '')
    log_line(f'scanner scelto: {n(sc)} (prima {n(prima)})')


_SANE_INFO = {'t': 0.0, 'data': None, 'busy': False}
_SANE_LOCK = threading.Lock()

def _sane_compute():
    import sane
    try: cands = sane.usb_candidates()
    except Exception: cands = []; log_line('sane candidati: ' + traceback.format_exc()[-300:])
    data = {'available': sane.available(), 'state': sane.STATE, 'candidates': cands,
            'version': sane.version(), 'drivers': sane.n_drivers()}
    _SANE_INFO.update(t=time.time(), data=data)
    return data


def sane_info(fresh=False):
    """Stato dei driver universali per la finestra SCANNER. Chiedere a Windows l'elenco USB (PowerShell) costa
    secondi: la finestra riceve SUBITO l'ultimo stato conosciuto e, se e' vecchio, lo si rinfresca in background.
    fresh=True (SEARCH AGAIN): aspetta lo stato vero di adesso."""
    d = _SANE_INFO['data']
    if d is not None and not fresh:
        if time.time() - _SANE_INFO['t'] > 30 and not _SANE_INFO['busy']:
            def bg():
                _SANE_INFO['busy'] = True
                try:
                    with _SANE_LOCK: _sane_compute()
                except Exception: log_line(traceback.format_exc()[-300:])
                finally: _SANE_INFO['busy'] = False
            threading.Thread(target=bg, daemon=True).start()
        import sane
        return dict(d, state=sane.STATE, available=sane.available())
    with _SANE_LOCK:
        if not fresh and _SANE_INFO['data'] is not None: return _SANE_INFO['data']
        return _sane_compute()


_ELENCO = {'devs': [], 'note': []}                    # (5.34) l'ultimo elenco letto, per scanner_aiuto

def scanner_aiuto():
    """(5.34) gli apparecchi USB collegati che gli elenchi pubblici danno per scanner ma che nessun driver mostra, con la strada giusta per
    quel modello. Si chiede solo a finestra SCANNER aperta; quelli che il driver universale offre gia' non si ripetono"""
    try:
        import scanner_noti
        r = scanner_noti.aiuto(_ELENCO['devs'], _ELENCO['note']); gia = {(c['vid'], c['pid']) for c in (_SANE_INFO['data'] or {}).get('candidates') or []}
        r['collegati'] = [x for x in r['collegati'] if (x['vid'], x['pid']) not in gia]
        return r
    except Exception:
        log_line('aiuto scanner: ' + traceback.format_exc()[-400:]); return {'collegati': [], 'frasi': []}


def _scelto_davanti(devs, sc):
    """(5.34) lo scanner scelto resta la riga che si vede, anche se e' uno dei modi raccolti sotto un altro"""
    for i, d in enumerate(devs):
        for k in d.get('doppioni') or []:
            if (k['backend'], k['id']) == (sc.get('backend'), sc.get('id')):
                altri = [x for x in d['doppioni'] if x is not k] + [{q: v for q, v in d.items() if q != 'doppioni'}]; devs[i] = dict(k, doppioni=altri); return devs
    return devs


def list_devices(twain=False):
    """Elenco scanner (in un processo a parte: un driver lento o rotto non blocca l'app)."""
    py = sys.executable.replace('pythonw.exe', 'python.exe')
    devs = []; twain_note = ''
    try:
        r = subprocess.run([py, os.path.join(HERE, 'scan_proc.py'), '--list'] + (['--twain'] if twain else []),
                           capture_output=True, text=True, timeout=60, creationflags=NOWIN)
        devs = json.loads((r.stdout or '[]').strip().splitlines()[-1])
        if not isinstance(devs, list):                   # l'ultima riga non era l'elenco (un avviso del driver, 'null'...)
            log_line('elenco scanner: risposta inattesa: ' + repr((r.stdout or '')[-300:]) + ' ' + repr((r.stderr or '')[-300:]))
            devs = []
        devs = [d for d in devs if isinstance(d, dict) and d.get('backend')]
        devs = _scelto_davanti(devs, HUB.state.get('scanner') or {})
        import condivisione
        devs += condivisione.elenco()                    # (5.32) gli scanner condivisi gia' abbinati
        # (5.03) le note della ricerca (un errore del gestore TWAIN, per esempio) prima sparivano: ora nel registro e, se
        # si e' chiesto TWAIN e non ne e' uscito nessuno, anche nella finestra SCANNER
        notes = [ln[9:].strip() for ln in (r.stderr or '').splitlines() if ln.startswith('SCN-NOTE ')]
        for n_ in notes: log_line('elenco scanner, nota: ' + n_)
        _ELENCO.update(devs=devs, note=notes)
        if twain and notes and not any(d.get('backend') in ('twain', 'twain64') for d in devs):
            tw_ = [n_ for n_ in notes if n_.startswith('twain')]
            if any('twaindsm' in n_.lower() for n_ in tw_):
                twain_note = 'TWAIN: this computer has no 64-bit TWAIN manager (twaindsm.dll), so there are no TWAIN scanners to list. The other drivers are not affected.'
            elif tw_:
                twain_note = 'TWAIN search: ' + tw_[0].split(': ', 1)[-1][:200]
    except Exception:
        log_line('elenco scanner: ' + traceback.format_exc()[-600:])
        devs = []
    try:
        import importlib.util
        has_twain = importlib.util.find_spec('twain') is not None
    except Exception:
        has_twain = False
    devs.append({'backend': 'cartella', 'id': None, 'name': 'FOLDER · any scanner and any program'})
    return {'devices': devs, 'twain_installed': has_twain, 'current': HUB.state.get('scanner'), 'twain_note': twain_note}


DROPS = []                                           # (4.24) file trascinati in attesa, nell'ordine


# ------------------------------------------------------------------ (5.33) ANIMATION: la porta tra la finestra e animazione.py
# scheda: quando la finestra ha detto che la scheda ANIMATION e' davanti (0 = non lo e'). vetro: l'ultima PREVIEW (JPEG) e quando.
# Con FOLDER: visto = il file di inbox mostrato da PREVIEW, che aspetta SCAN FRAME; guarda = il prossimo che arriva si mostra soltanto; fonte = l'ultimo diventato fotogramma
ANIM = {'scheda': 0.0, 'scan': None, 'nomi': {}, 'vetro': None, 'quando': 0, 'visto': '', 'guarda': False, 'fonte': ''}


def anim_aperta():
    """quella aperta (ricordata fra una volta e l'altra), se c'e' ancora; se no la piu' recente"""
    import animazione
    nn = [x['nome'] for x in animazione.elenco()]; n = HUB.state.get('anim')
    return n if n in nn else nn[0] if nn else ''


def anim_apri(nome):
    import animazione
    if HUB.state.get('anim') != nome: HUB.state['anim'] = nome; save_state(HUB.state)
    animazione.VISTA[0] = nome; animazione._TAGLIA.set()


def anim_tutto(nome=None):
    import animazione
    n = nome if nome is not None else anim_aperta()
    try: st = animazione.stato(n) if n else None
    except animazione.Errore: st = None
    except Exception: st = None; log_line('animazione, stato: ' + traceback.format_exc()[-300:])
    if st and nome is None: anim_apri(n)
    return {'elenco': animazione.elenco(), 'anim': st, 'vetro': ANIM['quando'], 'formati': animazione.formati(), 'esporta': dict(animazione.ESPORTA), 'allinea': dict(animazione.ALLINEA)}


def anim_immagine(nome, f, largo, intera=False):
    """una miniatura chiesta un attimo prima di rinominare l'animazione arriva lo stesso"""
    import animazione
    try: return animazione.immagine_r(nome, f, largo, intera)
    except Exception:
        n = ANIM['nomi'].get(nome)
        if not n: raise
        return animazione.immagine_r(n, f, largo, intera)


def anim_cambiata(nome, nuovo=None):
    import animazione
    try: HUB.push('anim', anim=dict(animazione.stato(nome), **({'nuovo': nuovo} if nuovo is not None else {})))          # (5.34) nuovo: la finestra ci va subito, se no per un attimo il contatore dice il posto di prima col conto di adesso
    except animazione.Errore: pass
    except Exception: log_line('animazione, stato: ' + traceback.format_exc()[-300:])


def anim_griglia(nome, img, dpi, k=None, **kw):
    """(5.34) dopo una passata di tutto il vetro: con la griglia il rettangolo va dov'e' il foglio; senza, SCN guarda da solo se il foglio ha tanti fotogrammi
    (animazione.automatica): la griglia e' gia' messa, o la passata e' gia' divisa, o e' una proposta per la finestra"""
    import animazione as A
    try:
        if A._leggi(nome)['griglia']: A.segui(nome, img, dpi); return None
        return A.automatica(nome, k, img, dpi, **kw)
    except Exception: log_line('animazione, griglia: ' + traceback.format_exc()[-400:]); return None


ANIM_CELLE = '{} frames added: put the next sheet on the glass and scan it.'
ANIM_RIFAI = '{} frames added. Keep the sheet there for a {} dpi scan.'          # (5.34)


def anim_visto(nome, img, dpi, zona=None, k=None, rifatta=False):
    """(5.34) una passata diventata fotogramma (k = la sua chiave, se il fotogramma e' il vetro intero): la vista del vetro la mostra"""
    import animazione as A
    h, w = img.shape[:2]
    try: A.vetro_salva(nome, img, A.vetro() if zona else [w / dpi * 25.4, h / dpi * 25.4], zona)
    except Exception: log_line('animazione, vetro: ' + traceback.format_exc()[-300:]); return
    q = anim_griglia(nome, img, dpi, k, rifatta=rifatta) if k is not None else None; detto = A.da_dire(nome, rifatta)
    if q and q.get('fatto') == 'divisa':
        HUB.anim_dice = ANIM_CELLE.format(q['n']); r = A.da_rifare(nome, q['nuovi'])             # (5.34) la prima passata di un'animazione vuota e' piccola: un tasto la rifa' grande
        if r: q = dict(q, rifai=r); HUB.anim_dice = ANIM_RIFAI.format(q['n'], r['dpi'])
    if detto: HUB.anim_dice = detto                                                # posti vuoti lasciati fuori, un foglio raddrizzato: prima questo, il tasto per rifarlo e' nella riga
    HUB.push('anim_visto', nome=nome, proposta=q)


def anim_vetro(img, nome='', dpi=0, fonte=0):
    """PREVIEW: il vetro com'e' adesso, per la finestra"""
    ANIM['vetro'] = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes(); ANIM['quando'] = int(time.time() * 1000)
    HUB.push('device', device=HUB.device_json()); q = None
    if nome:                                                                       # (5.34) resta nella cartella dell'animazione: si rivede riaprendo SCN
        import animazione as A
        dpi = dpi or img.shape[1] / A.vetro()[0] * 25.4
        try: A.vetro_salva(nome, img, [img.shape[1] / dpi * 25.4, img.shape[0] / dpi * 25.4], fonte=fonte)
        except Exception: log_line('animazione, vetro: ' + traceback.format_exc()[-300:])
        q = anim_griglia(nome, img, dpi)
        try: n = A.celle_ora(nome)
        except A.Errore: n = 0
        HUB.anim_dice = f'{n} frames on this sheet: press SCAN FRAME.' if n else ''
    HUB.push('anim_vetro', vetro=ANIM['quando'], nome=nome, proposta=q)


def anim_guarda(f, nome=''):
    """PREVIEW con FOLDER: un file al posto del vetro. Il file resta dov'e'"""
    import animazione as A
    img, (w, h), fonte = A.guarda_file(f); engine.set_bed(w / 25.4, h / 25.4); ANIM['guarda'] = False; anim_vetro(img, nome or anim_aperta(), fonte=fonte); t, HUB.anim_dice = HUB.anim_dice, ''
    HUB.set_status(t or 'Place the field over the part of the glass you want, then press SCAN FRAME.', 'ok', anim=True)


def anim_esporta(nome):
    """nel suo filo: lo scanner intanto puo' lavorare"""
    import animazione as A, animout
    t = [0.0]
    def avvisa():
        if time.time() - t[0] > .15 or A.ESPORTA['i'] >= A.ESPORTA['n']: t[0] = time.time(); HUB.push('anim_export', stato=dict(A.ESPORTA))
    try:
        v = A.esporta(nome, avvisa)
        A.ESPORTA.update(ok=True, msg=' · '.join(dict.fromkeys(x['nota'] for x in v if x['nota'])), file=v[-1]['file'])
    except animout.Fermato: A.ESPORTA.update(ok=None, msg='Export stopped: the files already finished are kept.' if A.ESPORTA['fatti'] else 'Export stopped: nothing was saved.')
    except (A.Errore, RuntimeError, ValueError) as e: log_line(f'animazione, export: {e}'); A.ESPORTA.update(ok=False, msg=str(e)[:300])      # i messaggi di animout sono gia' per chi usa SCN
    except Exception as e:
        log_line('animazione, export: ' + traceback.format_exc()[-800:])
        A.ESPORTA.update(ok=False, msg='The export did not work: ' + ('the disk is full.' if getattr(e, 'errno', 0) == 28 else (str(e) or type(e).__name__)[:200]))
    finally:
        A.ESPORTA['fase'] = ''; HUB.push('anim_export', stato=dict(A.ESPORTA)); A._TAGLIA.set()                    # (5.34) i contorni che aspettavano la fine


def anim_allinea(nome, ks):
    """(5.34) ALIGN nel suo filo: la finestra resta libera, vede a che foglio e' e puo' fermarlo"""
    import animazione as A
    S = A.ALLINEA; t0 = time.time(); t = [0.0, t0]
    def passo(i, n):
        S.update(i=i, n=n); ora = time.time()
        if i == 0: log_line(f'animazione {nome}: ALIGN, {n} fotogrammi da guardare')
        elif ora - t[1] > 5 and i < n: t[1] = ora; log_line(f'animazione {nome}: ALIGN, fotogramma {i} di {n}')
        if ora - t[0] > .15 or i >= n: t[0] = ora; HUB.push('anim_align', stato=dict(S))
    try:
        r = A.allinea(nome, ks, passo, A._BASTA.is_set)
        if r is None: S.update(ok=None, msg='ALIGN stopped: nothing was moved.'); log_line(f'animazione {nome}: ALIGN fermato a {S["i"]} di {S["n"]}, niente e\' cambiato')
        else: S.update(ok=True, **r); log_line(f'animazione {nome}: ALIGN finito in {time.time() - t0:.1f} s, {r["mossi"]} spostati' + "".join(f", {r[k]} {t}" for k, t in (("croci", "sulle crocette"), ("righe", "sui riquadri"), ("carta", "sui bordi della carta"), ("gia", "gia\' a registro"), ("fermi", "senza segni"), ("senza", "senza la passata intera")) if r.get(k)) + (f', non combaciano: {r["no"]}' if r['no'] else ''))
    except A.Errore as e: S.update(ok=False, msg=str(e)[:300]); log_line(f'animazione {nome}: ALIGN, {e}')
    except Exception as e: log_line('animazione, ALIGN: ' + traceback.format_exc()[-800:]); S.update(ok=False, msg='ALIGN did not work: nothing was moved.')
    finally:
        S['fase'] = ''; HUB.push('anim_align', stato=dict(S))


_ANIM_E = threading.Lock()


def anim_fai(h, d):
    """un comando della scheda ANIMATION -> {'anim': stato, ...}. animazione.Errore = non si puo', col motivo"""
    import animazione as A
    act = d.get('action'); n = d.get('nome') if isinstance(d.get('nome'), str) else ''; ks = d.get('k') if isinstance(d.get('k'), list) else []
    intero = lambda k: d[k] if isinstance(d.get(k), int) and not isinstance(d.get(k), bool) else None
    o = {}
    if act == 'scheda': ANIM['scheda'] = time.time() if d.get('on') is True else 0.0; return {}
    if act == 'nuova':
        da = [os.path.basename(x) for x in d.get('da') or [] if isinstance(x, str)][:A.MAX_FRAMES] if isinstance(d.get('da'), list) else []
        n = A.nuova(n); anim_apri(n)
        if da: threading.Thread(target=anim_da_foto, args=(n, da), daemon=True).start()
        o['attese'] = len(da)
    elif act == 'apri': A._dir(n); anim_apri(n)
    elif act == 'rinomina':
        aperta = HUB.state.get('anim'); ANIM['nomi'].pop(n, None); n2 = A.rinomina(n, d.get('nuovo')); ANIM['nomi'].update({n: n2} if n2 != n else {})
        if aperta == n or d.get('resta') is not True: anim_apri(n2)          # rinominata dalla scheda di un'altra: quella aperta resta aperta
        h.push('anim_nome', da=n, a=n2); n = n2
    elif act == 'via': A.cancella(n); h.push('anim_via', nome=n); return anim_tutto()
    elif act == 'rimetti':
        m = A.rimetti(); o['rimessa'] = m
        if d.get('apri') is not False or not n: anim_apri(m); n = m
    elif act == 'imposta': A.imposta(n, **{k: d[k] for k in ('fps', 'ciclo', 'taglio', 'tipo', 'forza', 'preset', 'sfondo', 'dpi', 'px', 'griglia', 'griglia_no', 'campo', 'passo', 'bn', 'esp') if k in d})
    elif act == 'trova': o['proposta'] = A.proponi(n, intero('voce'), zona=d.get('zona'))              # (5.34) la griglia del foglio, chiesta col tasto o disegnando il rettangolo (zona)
    elif act == 'riconosci': o['proposta'] = None if h.busy else A.automatica(n, aperta=True)           # (5.34) la vista del vetro aperta su un'immagine mai guardata
    elif act == 'dividi': o['rifai'] = A.sul_vetro(n, intero('voce')); o['nuovi'] = A.dividi(n, intero('voce'), d.get('griglia'), d.get('campo')); h.set_status(A.da_dire(n) or f"{len(o['nuovi'])} frames added: put the next sheet on the glass and scan it.", 'ok', anim=True); o['rifai'] = A.da_rifare(n, o['nuovi']) if o['rifai'] else None          # (5.34) come quando si divide da solo: il tasto per la stessa passata coi punti che lo scanner puo' dare
    elif act == 'adatta': A.adatta(n)
    elif act == 'ordina': A.ordina(n, ks)
    elif act == 'tieni': A.tieni(n, ks, intero('d') or 0, intero('v'))
    elif act == 'copia': o['nuovi'] = A.copia(n, ks)
    elif act == 'inverti': A.inverti(n, ks)
    elif act == 'togli': o['tolti'] = A.togli(n, ks)
    elif act == 'pennello': A.pennello(n, intero('voce'), d.get('punti'), d.get('raggio'), d.get('piu') is True)
    elif act == 'strumento': A.strumento(n, intero('voce'), d.get('cosa'), d.get('punti'), d.get('raggio'), d.get('forza', 50), d.get('quanto', 1))          # (5.34) smart edge, SNAP, SMOOTH
    elif act == 'zona': A.rifai_zona(n, intero('voce'), d.get('da'), d.get('a'), d.get('forza'))
    elif act == 'rileva': A.rileva(n, intero('voce'), d.get('forza'))
    elif act == 'automatico': A.automatico(n, ks)
    elif act == 'a_tutti': A.a_tutti(n, intero('voce'))
    elif act == 'sposta': A.sposta(n, ks, d.get('dx'), d.get('dy'), d.get('lotto'))
    elif act == 'gira': A.gira(n, ks, d.get('gradi'), d.get('lotto'), d.get('assoluto') is True)          # (5.34) raddrizzare a mano
    elif act == 'dritti': A.dritti(n, ks)
    elif act == 'allinea':                                               # (5.34) risponde subito: il resto lo dicono i messaggi anim_align
        a = A._leggi(n)
        if len(a['frames']) < 2 or len(ks) > 1 and len(A._scelti(a, ks)) < 2: raise A.Errore('Align needs at least two frames.')
        with _ANIM_E:
            if A.ALLINEA['fase']: raise A.Errore('Wait for ALIGN to finish.')
            A._BASTA.clear(); A.ALLINEA.update(nome=n, fase='align', i=0, n=0, ok=None, msg='', **A.ESITO)
        threading.Thread(target=anim_allinea, args=(n, ks), daemon=True).start(); return {'allinea': dict(A.ALLINEA)}
    elif act == 'basta': A._BASTA.set(); return {}
    elif act in ('annulla', 'rifai'): o['passo'] = A.annulla(n, act == 'rifai')
    elif act == 'anteprima':
        if h.busy: raise A.Errore('SCN is busy: wait for the current job.')
        if core.CFG.get('backend') == 'cartella':
            # il prossimo file di inbox; se no quello dell'ultimo fotogramma; se no quello che arrivera'
            ff = core.pending_arrivals(); a = A._leggi(n); u = os.path.join(core.DIR_ARRIVO_FATTE, os.path.basename(next((a['file'][x['f']]['da'] for x in reversed(a['frames'])), '')))
            f = ff[0] if ff else next((x for x in (ANIM['fonte'], u) if x and os.path.isfile(x)), '')
            if not f: ANIM['guarda'] = True; h.set_status(f'Scan the whole glass with your own program and save the file in {LY.display_path("inbox")}: it is shown here, and SCAN FRAME takes it.', anim=True); return {'attende': True}
            ANIM['visto'] = ff[0] if ff else ''; anim_guarda(f, n); return {}
        h.anim_ora = True; h.set_busy(True); h.progress = (0, 0); h.push('progress', i=0, n=0); h.worker.jobs.put(('anim_vetro', {'nome': n})); return {}
    elif act == 'scansiona':
        if h.busy: raise A.Errore('SCN is busy: wait for the current job.')
        if core.CFG.get('backend') == 'cartella':
            # come le foto con FOLDER: si prende cio' che aspetta in inbox; se non c'e' niente si dice cosa fare
            if not core.pending_arrivals(): h.set_status(f'Scan with your own program and save the file in {LY.display_path("inbox")}: it becomes the next frame.', anim=True); return {'attende': True}
            o['nuovi'] = anim_arrivo(core.pending_arrivals()[0], n)
        else:
            a = A._leggi(n); al = intero('al_posto'); campo = gri = None
            if A.solo_file(a): A.imposta(n, px=[max(A.PX_MIN, min(A.PX_MAX, x)) for x in A.tela(a)]); a = A._leggi(n)
            if a['griglia']: gri = {k: a[k] for k in ('px', 'campo', 'griglia')}; dpi = A.passata(a['px'], a['campo'], h.res_steps(), h.print_max(), a['griglia'])['dpi']            # (5.34) un foglio di celle
            elif a['px']: campo = {'px': a['px'], 'mm': A.campo_su(a['campo'], a['px'], A.vetro())}; dpi = A.passata(a['px'], campo['mm'], h.res_steps(), h.print_max())['dpi']
            else: dpi = A.passo_scanner(A.risoluzione(a, max(core.engine.BED_W_IN, core.engine.BED_H_IN)), h.res_steps(), h.print_max())
            u_, ANIM['scan'] = ANIM['scan'], A.in_uso(n).__enter__(); u_ and u_.__exit__(); h.anim_ora = True; h.set_busy(True); h.progress = (0, 0); h.push('progress', i=0, n=0)
            h.worker.jobs.put(('anim', dict(nome=n, dpi=dpi, dopo=intero('dopo'), al_posto=al if any(x['k'] == al for x in a['frames']) else None, campo=campo, griglia=gri))); return {}
    elif act == 'esporta':
        ff = {f['id']: f for f in A.formati() or []}; a = A._leggi(n); F = a['esp']['fmts']
        if A.formati() is None: raise A.Errore('SCN is still checking the formats: try again in a moment.')
        if not F: raise A.Errore('Choose at least one format.')
        no = next((ff.get(x) or {'perche': ''} for x in F if not (ff.get(x) or {}).get('ok')), None)
        if no: raise A.Errore(no.get('perche') or 'This format is not available on this computer.')
        if not a['frames']: raise A.Errore('There are no frames to export.')
        with _ANIM_E:
            if A.ALLINEA['fase'] and A.ALLINEA['nome'] == n: raise A.Errore('Wait for ALIGN to finish.')            # (5.34) se no nel file finiscono i fogli non allineati
            if A.ESPORTA['fase']: raise A.Errore('Wait for the export to finish.')
            A._FERMA.clear(); A.ESPORTA.update(nome=n, fase='write', i=0, n=0, msg='', ok=None, file='', fmt=F[0], fmts=F, q=0, fatti=[])
        threading.Thread(target=anim_esporta, args=(n,), daemon=True).start(); return {'esporta': dict(A.ESPORTA)}
    elif act == 'ferma': A._FERMA.set(); return {}
    elif act == 'stima': return {'stima': A.stima(n)}
    elif act == 'foglio': return anim_foglio(d)                              # (5.34) il foglio vuoto da stampare
    elif act == 'cartella': p = LY.path(core.OUT, 'export'); os.makedirs(p, exist_ok=True); core.open_path(p); return {}
    elif act in ('apri_file', 'mostra_file'):
        p = A.file_esportato(n, str(d.get('file') or '')); core.open_path(p if act == 'apri_file' else os.path.dirname(p)); return {}
    else: raise A.Errore('unknown command')
    return dict(o, anim=A.stato(n), elenco=A.elenco())


def anim_foglio(d):
    """(5.34) il foglio vuoto su cui disegnare (foglio.py). Le animazioni non si toccano -> {'mm': il fotogramma, 'n': quanti in un foglio, 'png': il primo foglio, piccolo};
    con crea: il PDF nella cartella export, col primo nome libero -> {'file', 'percorso'}"""
    import animazione as A, animout, base64, cv2, foglio as F, upath
    try: q = F.disposizione(*(d.get(k, v) for k, v in (('carta', 'A4'), ('c', 3), ('r', 4), ('forma', '1:1'), ('fogli', 1))))
    except (ValueError, TypeError): raise A.Errore('This value cannot be used.') from None
    if d.get('crea') is not True: return {'mm': [round(v, 1) for v in q['fotogrammi'][0][2:]], 'n': len(q['celle']), 'png': base64.b64encode(cv2.imencode('.png', F.immagine(q, 0, 100))[1]).decode('ascii')}
    p = os.path.join(LY.path(core.OUT, 'export'), f"SCN animation sheet {q['c']}x{q['r']} {q['carta']}"); t = upath.accanto(p)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(t, 'wb') as fh: fh.write(F.pdf(q)); fh.flush(); os.fsync(fh.fileno())
        p = animout._posa(t, p, '.pdf')
    except OSError as e:
        log_line(f'foglio da stampare: {e}')
        try: os.remove(t)
        except OSError: pass
        raise A.Errore('The export did not work: ' + ('the disk is full.' if e.errno == 28 else (e.strerror or type(e).__name__)[:200])) from None
    log_line(f"foglio da stampare: {os.path.basename(p)}, {q['fogli']} pagine"); return {'file': os.path.basename(p), 'percorso': p}


def anim_da_foto(nome, da):
    """foto scelte in OUTPUT -> fotogrammi, uno alla volta: si vedono arrivare"""
    import animazione as A
    try: core.extras_wait(*da)
    except Exception: pass
    try:
        k = A.da_foto(nome, da, f'foto{time.time_ns()}', lambda i, t: HUB.push('anim_arriva', nome=nome, i=i, n=t))
        if k < len(da): HUB.set_status(f'{len(da) - k} photos could not be added to the animation.', 'warn', anim=True)
    except A.Errore as e: HUB.set_status(str(e), 'warn', anim=True)
    except Exception: log_line('animazione, foto: ' + traceback.format_exc()[-400:]); HUB.set_status('Some photos could not be added to the animation.', 'warn', anim=True)
    HUB.push('anim_arriva', nome=nome, i=len(da), n=len(da))


_ARRIVO = threading.Lock()


def anim_arrivo(f, nome=''):
    """modalita' FOLDER con la scheda ANIMATION davanti: il file arrivato in inbox e' il prossimo fotogramma -> le sue chiavi. (5.34) Uno alla volta: un foglio grande ci mette
    secondi, e intanto SCAN FRAME e chi guarda inbox lo prendevano tutti e due (fotogrammi doppi). [] = l'ha gia' preso l'altro"""
    with _ARRIVO: return _anim_arrivo(f, nome) if os.path.isfile(f) else []


def _anim_arrivo(f, nome):
    import animazione as A
    nome = A.casa(nome or anim_aperta() or A.nuova())[0]; anim_apri(nome)
    with open(f, 'rb') as fh: b = fh.read()
    prima = A._leggi(nome)
    try: ks = A.da_file(nome, b, os.path.basename(f), None, None, 'scan', campo=True)
    finally:
        os.makedirs(core.DIR_ARRIVO_FATTE, exist_ok=True); ANIM['fonte'] = core._posto_libero(os.path.join(core.DIR_ARRIVO_FATTE, os.path.basename(f))); os.replace(f, ANIM['fonte'])
    HUB.push('anim_nuovi', nome=nome, k=ks); q = anim_arrivato(nome, ks, prima)
    if q and q.get('fatto') == 'divisa': ks = q['nuovi']
    HUB.set_status(A.da_dire(nome) or ('Frame added: move the objects and scan the next one.' if len(ks) == 1 else f'{len(ks)} frames added: put the next sheet on the glass and scan it.'), 'ok', anim=True); HUB.push('device', device=HUB.device_json()); return ks


def anim_arrivato(nome, ks, prima):
    """(5.34) FOLDER: la vista del vetro mostra il file appena arrivato e, se e' un foglio di fotogrammi, lo divide o propone di dividerlo -> che cosa ha fatto. Con la griglia l'ha gia' fatto _da_file"""
    import animazione as A
    if prima['griglia'] or not ANIM['fonte']: HUB.push('anim_visto', nome=nome, proposta=None); return None
    try: img, V, fonte = A.guarda_file(ANIM['fonte'])
    except Exception as e: log_line(f'animazione, vetro: {e}'); return None
    q = None
    try:
        A.vetro_salva(nome, img, V, fonte=fonte)
        if len(ks) == 1 and not prima['px']: q = A.automatica(nome, ks[0], file_=True)
    except Exception: log_line('animazione, vetro: ' + traceback.format_exc()[-300:])
    HUB.push('anim_visto', nome=nome, proposta=q); return q


def drops_runner():
    """(4.24) i file trascinati in OUTPUT, uno alla volta, appena SCN e' libero: come una scansione del vetro (o, se il file
    e' gia' una foto ritagliata, come una foto). Restano in arrivo\\trascinate finche' non sono fatti: anche dopo un riavvio."""
    try: DROPS.extend(f for f in core.pending_drops() if f not in DROPS)
    except Exception: pass
    cur = None; idle = 0
    while True:
        time.sleep(1.5)
        try:
            free = not HUB.busy and not HUB.worker.busy and not HUB.pending_scan
            if cur:
                if not os.path.exists(cur):                  # do_scan lo ha spostato in "fatte": fatto
                    if free: cur = None
                    continue
                idle = idle + 1 if free else 0
                if idle >= 6:
                    # anteprima fatta ma nessuna foto da tagliare (lo dice la riga di stato): lo metto da parte e vado avanti
                    try:
                        import shutil
                        shutil.move(cur, os.path.join(core.DIR_ARRIVO_FATTE, os.path.basename(cur)))
                    except Exception: pass
                    log_line(f'trascinato {os.path.basename(cur)}: nessuna foto da tagliare, messo in {LY.DIRS["inbox_done"]}')   # (5.03)
                    cur = None
                continue
            if not DROPS or not free: continue
            f = DROPS.pop(0)
            if not os.path.exists(f): continue
            cur, idle = f, 0
            HUB.reviewed = False
            HUB.cmd_preview(auto=True, path=f)
        except Exception:
            log_line(traceback.format_exc()); cur = None


def arrivals_watcher():
    """Modalita' cartella: appena un file nuovo e' completo (dimensione ferma), parte da solo."""
    seen = {}; handled = {}                              # (5.34) file -> (misura, data): salvato di nuovo con lo stesso nome e' un arrivo nuovo
    while True:
        time.sleep(2)
        try:
            if core.CFG.get('backend') != 'cartella' and core.FILM.get('supporto') != 'pellicola':
                seen.clear(); handled.clear(); continue
            files = core.pending_arrivals()
            for f in set(handled) - set(files): del handled[f]      # i file gia' spostati in "fatte" escono dalla lista
            for f in files:
                try: st = os.stat(f); ora = (st.st_size, st.st_mtime_ns)
                except OSError: continue
                if handled.get(f) == ora: continue
                prev = seen.get(f); seen[f] = ora
                if prev == ora and ora[0] > 0 and not HUB.busy and not HUB.worker.busy:
                    if f in handled: log_line('arrivo: un file di inbox salvato di nuovo con lo stesso nome, lo riprendo')
                    handled[f] = ora
                    if ANIM['scheda'] and HUB.clients and core.CFG.get('backend') == 'cartella' and not f.lower().endswith('.pdf'):      # (5.33)
                        import animazione
                        if f == ANIM['visto']: continue                 # lo sta mostrando PREVIEW: lo prende SCAN FRAME
                        try:
                            if ANIM['guarda']: ANIM['visto'] = f; anim_guarda(f)
                            else: anim_arrivo(f)
                        except animazione.Errore as e: HUB.set_status(str(e), 'warn', anim=True)
                        break
                    HUB.push('device', device=HUB.device_json())
                    HUB.reviewed = False
                    HUB.cmd_preview(auto=not HUB.state['controlla'], path=f)
                    break
        except Exception:
            log_line(traceback.format_exc())


def watchdog():
    """Quando chiudi la finestra il server si spegne da solo, ma PRIMA finisce la scansione in corso: chiudere a meta'
    lascerebbe lo scanner bloccato. Se riapri SCN nel frattempo ritrovi tutto dov'era.
    Una finestra aperta tiene sempre un canale /events collegato: anche ridotta a icona conta come viva."""
    told = False
    while True:
        time.sleep(5)
        if HUB.clients:
            HUB.last_ping = time.time(); HUB.pinged = True; told = False
        gone = time.time() - HUB.last_ping
        if not HUB.pinged or gone < 25: continue
        # (4.33) finestra sparita senza la X (chiusa a forza): niente piu' "finisco la scansione e poi mi spengo"
        quit_now('finestra sparita' + (' durante una scansione' if HUB.busy else ''))


core_health = None


def deep_monitor():
    """Lettura profonda: la riaccende all'avvio se era attiva, manda lo stato alle finestre quando cambia e,
    appena il modello e' pronto, fa trascrivere in background i retro che non lo sono ancora."""
    time.sleep(8)
    lv = deep.ALIASES.get(HUB.state.get('deep', 'off'), HUB.state.get('deep', 'off'))
    if lv not in deep.LEVELS: lv = 'off'
    if lv != HUB.state.get('deep'): HUB.state['deep'] = lv; save_state(HUB.state)
    core.BACKFILL['rileggi'] = bool(HUB.state.get('rileggi'))      # rilettura dell'archivio chiesta e non finita: riprende
    deep.BUSY = lambda: bool(HUB.busy)                             # durante una passata il modello resta in memoria
    if lv != 'off': deep.enable(lv, log_line)
    last = None; was_ready = False; last_fill = 0.0; was_dl = ''; giro = 0; segnate_ = None
    while True:
        time.sleep(2); giro += 1
        if giro % 5 == 0 and not HUB.busy:
            core.nomi_controlla()                                               # (5.32)
            try:                                                                # (5.33) INFO: la pellicola
                import iptc; iptc.controlla(); sg = iptc.segnate()
                if sg != segnate_: segnate_ = sg; HUB.push('iptc', iptc=sg)
            except Exception: log_line('INFO: ' + traceback.format_exc()[-300:])
        st = deep.status()
        if bool(HUB.state.get('rileggi')) != core.BACKFILL['rileggi']:          # finita (o fermata): me lo ricordo
            HUB.state['rileggi'] = core.BACKFILL['rileggi']; save_state(HUB.state)
        key = (st['phase'], st['detail'], None if st['progress'] is None else round(st['progress'], 2), st['read'], core.BACKFILL['done'],
               core.BACKFILL['running'], core.BACKFILL['vecchie'], core.BACKFILL['rileggi'])
        if key != last:
            last = key; HUB.push('deep', deep=st, backfill=dict(core.BACKFILL))
        # appena pronto, e poi ogni 2 minuti a riposo: retro nuovi da trascrivere e fronti nuovi da descrivere
        # (i file gia' a posto sono in memoria: il giro a vuoto non riapre le foto)
        if st['ready'] and not core.BACKFILL['running'] and (not was_ready or (time.time() - last_fill > 20 and not HUB.busy)):
            last_fill = time.time()
            threading.Thread(target=lambda: core.ocr_backfill(lambda: HUB.busy, on_front=front_done), daemon=True).start()
        # (4.12) un download finito: la scritta "installing" al centro diventa "installed"
        if st['phase'] in ('download_bin', 'download_model'): was_dl = st.get('model') or 'the reader'
        elif st['ready'] and was_dl:
            HUB.set_status(f'{was_dl} installed: ready on this PC.', 'ok'); was_dl = ''
        elif st['phase'] == 'error': was_dl = ''
        was_ready = st['ready']


_REAN_N = {}            # foto -> quanti tentativi in piu' ha gia' chiesto l'utente (ognuno e' diverso dal precedente)
_REAN_RUN = set()

def _reader_name():
    lv = deep.STATE.get('level')
    return 'AI (Qwen3.5 9B)' if lv == 'max' else 'OCR by language' if lv == 'auto' else 'OCR ' + (deep.STATE.get('model') or '')


_REAN_Q, _REAN_VIA = [], [False]


def reanalyse_tante():
    """(5.33) READ AGAIN su piu' foto (#16): in fila, ferme mentre lo scanner lavora"""
    fatte = 0
    try:
        while _REAN_Q and not _QUITTING[0]:
            if HUB.busy or not deep.ready(): time.sleep(1); continue
            n = _REAN_Q.pop(0)
            if os.path.exists(os.path.join(DIR_PRONTE, n + '.png')): reanalyse_one(n); fatte += 1
    finally:
        _REAN_VIA[0] = False
    if fatte: HUB.set_status(f'Read again: {core.quanti(fatte, "photo")}.', 'ok')


def reanalyse_one(name):
    _REAN_RUN.add(name)
    n = _REAN_N[name] = _REAN_N.get(name, 0) + 1
    HUB.push('reanalyse', name=name, on=True)
    HUB.set_status(f'{_reader_name()}: reading {name} again (try {n + 1})…')
    try:
        ok, side, text = core.reanalyse(name, n)
        if ok:
            log_line(f'analisi rifatta su richiesta: {name} (tentativo {n + 1}): {text[:160]}')
            note = None
            for r in HUB.results:
                if r.get('name') != name: continue
                if side == 'back':
                    base = _re.sub(r'(?: · )?back: .*$', '', r.get('note') or '', flags=_re.S)
                    r['note'] = (base + ' · ' if base else '') + ('back: ' + text if text else 'back: no writing found')
                else:
                    r['note'] = text or r.get('note') or ''
                note = r['note']
            if note is None:
                note = ('back: ' + text if text else 'back: no writing found') if side == 'back' else text
            HUB.push('result_note', name=name, note=note)
            HUB.set_status(f'{name}: read again. Not right yet? Press it once more: every try looks at it in a different way.', 'ok')
            threading.Thread(target=core.rebuild_catalog, daemon=True).start()
        else:
            HUB.set_status(f'{name}: could not analyse it again ({text}).', 'warn')
    except Exception:
        log_line('analisi rifatta: ' + traceback.format_exc()[-600:])
        HUB.set_status(f'{name}: could not analyse it again (see log.txt).', 'warn')
    finally:
        _REAN_RUN.discard(name)
        HUB.push('reanalyse', name=name, on=False)


def front_done(name, fd):
    """fronte appena descritto (luogo, data, scena): la scheda nell'app si aggiorna subito"""
    note = core.front_note(name, fd)
    if not note: return
    for r in HUB.results:
        if r.get('name') == name: r['note'] = note
    HUB.push('result_note', name=name, note=note)


def trovati_log(cands):
    """(5.34) nessuno scanner scelto: nel registro resta che cosa si e' trovato (dai report non si capiva se lo scanner si vedeva o no). In
    sottofondo e in un processo a parte, mai mentre si scansiona"""
    def scelto():
        sc = HUB.state.get('scanner') or {}; return sc.get('id') or sc.get('name') or sc.get('backend') == 'cartella'
    try:
        if scelto(): return
        while HUB.busy: time.sleep(5)
        if scelto(): return
        py = sys.executable.replace('pythonw.exe', 'python.exe')
        r = subprocess.run([py, os.path.join(HERE, 'scan_proc.py'), '--trovati'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90,
                           creationflags=NOWIN, env=dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8'))
        log_line('nessuno scanner scelto. ' + ' · '.join(json.loads(r.stdout.strip().splitlines()[-1])))
        if os.name != 'nt':
            import scanner_noti
            log_line('  ' + scanner_noti.per_registro())
    except Exception as e: log_line(f'nessuno scanner scelto, ricerca non riuscita: {type(e).__name__}')
    if os.name == 'nt': log_line('  USB che il driver universale conosce: ' + (', '.join(f'{c["model"]} ({c["vid"]}:{c["pid"]}, {c["state"]})' for c in cands[:8]) or 'niente'))


def sane_startup():
    """Driver universali: li prepara una volta (se il pacchetto non li ha gia') e, se c'e' uno scanner collegato che
    Windows non sa usare ma SANE si', lo dice subito."""
    time.sleep(12)
    try:
        import sane
        if not sane.available():
            sane.ensure(log_line)
        if sane.extra_available():
            msg = sane.extra_check()                     # (3.77) i driver aggiuntivi partono davvero su questo PC?
            log_line(msg); sane.log(msg)
        cands = sane_info(fresh=True).get('candidates') or []                    # e la finestra SCANNER lo trova gia' pronto
        threading.Thread(target=trovati_log, args=(cands,), daemon=True).start()
        cands = [c for c in cands if c['state'] in ('senza_driver', 'pronto')]
        if not cands: return
        c = cands[0]
        log_line(f"driver universale: trovato {c['model']} ({c['vid']}:{c['pid']}, {c['state']}, driver SANE {c['backend']}, {c['support']})")
        if (HUB.state.get('scanner') or {}).get('backend') == 'sane': return
        HUB.push('sane_found', candidate=c)
        if c['state'] == 'senza_driver':
            HUB.set_status(f"Found {c['model']}: Windows has no driver for it, but SCN can drive it with its universal driver. "
                           "Open SCANNER and press USE UNIVERSAL DRIVER.", 'warn')
        else:
            HUB.set_status(f"{c['model']} is ready on the universal driver: open SCANNER and pick it (UNIVERSAL).", 'warn')
    except Exception:
        log_line('driver universali: ' + traceback.format_exc()[-400:])


def always_on(open_epson=True):
    if os.name != 'nt':                               # (4.17) servizio WIA e sospensione USB: cose solo di Windows
        return HUB.set_status('ALWAYS ON is only needed on Windows: on this system there is nothing to set.')
    HUB.set_status('Setting the scanner to "always on": Windows will ask ONCE, press Yes…', 'warn')
    ok = core.setup_always_on()
    if ok:
        HUB.state['sempre_attivo'] = True; save_state(HUB.state)
        HUB.set_status('Done: if the scanner service crashes Windows restarts it, and the scanner USB port never sleeps.')
    else:
        HUB.set_status('Setup cancelled: when Windows asks, press Yes (SCANNER → connection → ALWAYS ON).', 'warn')
    nm = ((HUB.state.get('scanner') or {}).get('name') or HUB.scanner_name or '').lower()
    exe = core.epson_settings_exe() if (open_epson and ('epson' in nm or not nm)) else None
    if exe:
        try:
            try:
                subprocess.Popen([exe])
            except OSError as e:                      # (4.17) il programma Epson chiede i permessi: WinError 740
                if getattr(e, 'winerror', 0) != 740: raise
                os.startfile(exe)                         # ShellExecute: Windows mostra la richiesta di permesso
            time.sleep(1.5)
            HUB.set_status('The scanner settings window is open: click "Energy Saving", set Power Off Timer = 0 '
                           '(never) and Sleep Timer to the maximum, then OK. Only once.', 'warn')
        except Exception:
            log_line(traceback.format_exc())
    return ok


def first_run_tuning():
    """Una volta sola: scanner sempre attivo (servizio, USB, timer del produttore)."""
    st = HUB.state
    if not st.get('setup_done'):
        time.sleep(1.5)
        HUB.push('first_run')                         # primo avvio: l'app cerca lo scanner e lo propone
    elif not st.get('sempre_attivo') and os.name == 'nt' and (st.get('scanner') or {}).get('backend') in ('wia', 'twain', None):
        time.sleep(2.5)
        HUB.set_status('Tip: in SCANNER → connection press ALWAYS ON once, so the scanner never goes to sleep.', 'warn')
    if st.get('usb_ok'): return
    try:
        if core.usb_no_suspend():
            st['usb_ok'] = True; save_state(st); log_line('sospensione selettiva USB disattivata')
    except Exception:
        log_line(traceback.format_exc())


if __name__ == '__main__':
    stale = False
    T_IMPORT = time.time() - T_START
    _probe = probe_ports()
    _probe, _atteso = aspetta_chi_chiude(_probe)
    if _probe is None:
        log_line('la copia di prima non si chiude: non ne apro una seconda'); sys.exit(75)          # window.py lo dice nella finestra
    if _atteso:
        try:                                     # chiudendosi ha lanciato l'aggiornamento: si riapre SCN da solo, a cose fatte
            import aggiorna
            for _ in range(50 if aggiorna.si_chiude_per_aggiornare() else 0):
                if aggiorna.si_installa(): break
                time.sleep(.1)
            if aggiorna.si_installa() and aggiorna.in_corso(): log_line('SCN si sta aggiornando: si riapre da solo'); sys.exit(0)
        except Exception: log_line(traceback.format_exc())
    T_PROBE = time.time() - T_START - T_IMPORT
    for port in range(PORT, PORT + 10):
        ver, info = _probe.get(port, (None, None))
        if ver == VERSION and info and info.get('code') == CODE:
            open_window(port); sys.exit(0)        # stessa versione e stesso codice: riuso la copia aperta
        if ver == VERSION and info and not info.get('busy'):
            log_line(f'codice aggiornato ({info.get("code")} -> {CODE}): chiudo la copia aperta e riparto con il codice nuovo')
        if info and info.get('busy'):
            # una copia (anche di una versione vecchia) sta scansionando: NON la interrompo (lo scanner resterebbe
            # bloccato a meta'). Riapro la sua finestra; la versione nuova parte la prossima volta.
            log_line(f'SCN {info.get("version")} sta ancora scansionando: riapro la sua finestra')
            open_window(port, force=True); sys.exit(0)
        if ver is not None:
            stale = True                         # copia vecchia o appesa: va chiusa, non riusata
    if stale:
        log_line('trovata una copia vecchia o bloccata di SCN: la chiudo')
        for port in range(PORT, PORT + 10):
            kill_port_owner(port)
        try: core.free_scanner(kill_orphans=True)
        except Exception: log_line(traceback.format_exc())
        time.sleep(2)
    ok, _mutex = core.single_instance()
    for _ in range(50 if _atteso else 0):        # (5.33) la porta si libera un attimo prima che il processo sparisca
        if ok: break
        time.sleep(.1); core.single_lascia(_mutex); ok, _mutex = core.single_instance()
    if ok:                                       # (4.17) log.txt non cresce all'infinito: oltre 4 MB passa in log_vecchio.txt
        try:
            if os.path.getsize(core.LOG) > 4 * 2**20: os.replace(core.LOG, os.path.join(HERE, 'log_vecchio.txt'))
        except OSError: pass
    if not ok:                                   # un'altra copia sta partendo proprio ora
        time.sleep(3)
        for port, (ver, info) in sorted(probe_ports().items()):
            if ver: open_window(port); break
        sys.exit(0)
    srv = None
    for port in range(PORT, PORT + 10):
        try:
            srv = Servitore(('127.0.0.1', port), Handler); break
        except OSError:
            continue
    if srv is None:
        log_line('nessuna porta libera tra 8765 e 8774'); sys.exit(1)
    if os.environ.get('SCN_PORTA_F'):                                  # (5.33) window.py parla solo con questa porta, senza cercarla
        try:
            with open(os.environ['SCN_PORTA_F'], 'w') as fh_: fh_.write(str(port))
        except OSError: log_line('porta non scritta: ' + traceback.format_exc()[-200:])
    srv.daemon_threads = True
    # il server risponde SUBITO (la schermata di caricamento passa all'app), la pulizia dello scanner va dopo
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    HUB.status, HUB.status_kind = 'Starting: freeing the scanner…', 'warn'
    try:                                               # (5.33) i file provvisori rimasti se SCN o il PC si e' spento a meta' di una scrittura
        import upath
        n_ = sum(upath.pulisci(d_) for d_ in {DIR_PRONTE, DIR_MINI, core.DIR_GREZZE, core.DIR_ORIG, core.DIR_REST, core.DIR_MASTER, LY.path(core.OUT, 'cut_film'), LY.path(core.OUT, 'uncut_film')})
        if n_: log_line(f'tolti {n_} file provvisori di una scrittura interrotta')
    except Exception: log_line('file provvisori: ' + traceback.format_exc()[-200:])
    log_line(f'SCN {VERSION}: server su in {time.time() - T_START:.1f} s (moduli {T_IMPORT:.1f} s · controllo copie aperte {T_PROBE:.1f} s, porte occupate: {len(_probe)})')
    try:
        core.free_scanner(kill_orphans=True)
    except Exception:
        pass
    try:
        core.CUTPOOL.start()          # (3.76) gli aiutanti dello scontorno si scaldano in sottofondo, dopo la pulizia
    except Exception:
        log_line('scontorno in parallelo non avviato: ' + traceback.format_exc()[-300:])
    state = HUB.state
    if state.pop('ripristina', False):
        save_state(state); HUB.worker.needs_reset = True
    try:
        pend = sorted((f[:-4] for f in os.listdir(DIR_PRONTE) if f.endswith('.png') and (LY.is_to_check(f) or LY.is_orphan_back(f))),   # (5.03)
                      key=lambda n: os.path.getmtime(os.path.join(DIR_PRONTE, n + '.png')), reverse=True)
        for n in pend[:30]:
            HUB.results.append(dict(name=n, note='to check: pick the right front', warn=True, k=0, secs=0,
                                    v=int(os.path.getmtime(os.path.join(DIR_PRONTE, n + '.png')) * 1000), retro=True,
                                    vecchio=True))     # (4.79) da una sessione di prima: va nel blocco in fondo, non tra le scansioni nuove
    except Exception:
        log_line(traceback.format_exc())
    HUB.worker.start()
    core_health = core.Health(on_health); core_health.worker = HUB.worker; HUB.worker.health = core_health; core_health.start()
    threading.Thread(target=pump, daemon=True).start()
    threading.Thread(target=watchdog, daemon=True).start()
    run_mark_start(stale)
    import condivisione                                  # (5.32) lo scanner di qui per gli altri SCN, se e' acceso
    if condivisione.leggi()['attivo']: threading.Thread(target=COND.avvia, daemon=True).start()
    threading.Thread(target=lambda: (time.sleep(20), flush_reports()), daemon=True).start()   # (4.31) report rimasti in coda
    threading.Thread(target=lambda: (time.sleep(8), check_update()), daemon=True).start()     # (5.29) c'e' una versione nuova?
    import copie                                         # (5.32) FOLDER
    copie.OCCUPATO = lambda: HUB.busy; copie.AVVISA = lambda: HUB.push('copie', stato=dict(copie.STATO)); copie.SCRITTE = HUB.copie_scritte
    threading.Thread(target=copie.ciclo, daemon=True).start()
    import modelli                                       # (5.32) i download dei modelli si vedono nella finestra SETTINGS
    modelli.log = log_line; modelli._AVVISA[0] = lambda: HUB.push('modelli', lavoro=modelli.stato())
    import esperto; esperto.log = log_line; esperto._AVVISA[0] = lambda s: HUB.push('esperto_rete', stato=s)
    threading.Thread(target=first_run_tuning, daemon=True).start()
    threading.Thread(target=lambda: (core.flatten_film_folders(), core.prune_previews()) if not HUB.busy else None, daemon=True).start()
    # lettura dei retro: il motore si installa da solo la prima volta (serve internet), poi legge anche i retro vecchi
    threading.Thread(target=lambda: (core.ocr.ensure(core.log_line), core.engine.ensure_orient_model(core.log_line),
                                     core.ocr_backfill(lambda: HUB.busy), core.rebuild_catalog()), daemon=True).start()
    import animazione                                    # (5.33) ANIMATION: i contorni si fanno in sottofondo, quando lo scanner e' fermo
    animazione.AVVISA[0] = anim_cambiata; animazione.OCCUPATO[0] = lambda: HUB.busy
    animazione.SCANNER[0] = lambda: None if core.CFG.get('backend') == 'cartella' else (HUB.res_steps(), HUB.print_max())          # (5.34)
    threading.Thread(target=lambda: HUB.push('anim_formati', formati=animazione.cerca_formati()), daemon=True).start()
    threading.Thread(target=lambda: (animazione.pulisci(), animazione.ciclo_contorni()), daemon=True).start()
    threading.Thread(target=arrivals_watcher, daemon=True).start()
    threading.Thread(target=drops_runner, daemon=True).start()
    threading.Thread(target=deep_monitor, daemon=True).start()
    threading.Thread(target=sane_startup, daemon=True).start()
    try: rit_avvia()                                     # (5.33) i preset di ritocco (quello delle nuove scansioni riparte sempre spento)
    except Exception: log_line('preset di ritocco: ' + traceback.format_exc()[-300:])
    HUB.ready = True
    if HUB.status.startswith('Starting'): HUB.set_status('Ready.', 'ok')
    esito_update()                                       # (5.32)
    log_line(f'SCN {VERSION} avviato sulla porta {port} in {time.time() - T_START:.1f} s')
    if '--no-window' not in sys.argv:
        open_window(port)
    while True: time.sleep(3600)
