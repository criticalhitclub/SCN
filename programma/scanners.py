# SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-or-later
"""SCN - collegamento universale agli scanner.

Tre strade, dalla piu' diretta alla piu' universale:
  wia     -> qualsiasi scanner piano con driver Windows (WIA): quasi tutti gli scanner USB e di rete
  twain   -> scanner che hanno solo il driver TWAIN (molti modelli professionali / vecchi)
  cartella-> QUALSIASI scanner: lo usi con il suo programma (o VueScan, SilverFast, Epson Scan, anche da Mac)
             e salvi la scansione intera del vetro nella cartella SCANSIONI/arrivo: SCN la ritaglia da solo.

Questo modulo gira dentro scan_proc.py (processo separato), cosi' un driver che si pianta non blocca l'app.
"""
import os, sys, json, time, re, threading

HERE = os.path.dirname(os.path.abspath(__file__))

WIA_FMT = {'png': '{B96B3CAF-0728-11D3-9D7B-0000F81EF32E}', 'bmp': '{B96B3CAB-0728-11D3-9D7B-0000F81EF32E}',
           'tif': '{B96B3CB1-0728-11D3-9D7B-0000F81EF32E}', 'jpg': '{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}'}
FLATBED_GUID = '{FB607B1F-43F3-488B-855B-FB703EC342A6}'
FEEDER_GUID = '{FE131934-F84C-42AD-8DA4-6129CDDD7288}'      # WIA_CATEGORY_FEEDER (in piu' si cerca per nome)
DEFAULT_BED = (8.5, 11.7)


class ScannerBusy(RuntimeError):
    pass


class ScannerMissing(RuntimeError):
    pass


class ScannerNeedsUser(RuntimeError):
    """(3.78) lo scanner chiede una mano a chi scansiona (coperchio aperto, carta inceppata, alimentatore vuoto):
    riavviare il servizio non serve, si dice cosa fare. .code = cover_open / jam / no_paper / paper_problem"""
    def __init__(self, code, msg):
        super().__init__(msg); self.code = code


class ScannerDenied(RuntimeError):
    """(5.34) "accesso negato" (E_ACCESSDENIED): Windows o il driver rifiutano la passata. Riavviare il servizio non serve"""


NEGATO = 0x80070005

# (3.78) codici d'errore WIA (wiadef.h, documentazione pubblica Microsoft) -> cosa vuol dire per chi scansiona
WIA_ERRORS = {
    0x80210002: ('jam', 'Paper jam in the scanner: open it, remove the paper and try again.'),
    0x80210003: ('no_paper', 'The document feeder is empty: load the pages and try again.'),
    0x80210004: ('paper_problem', 'The scanner reports a paper problem: check the pages in the feeder.'),
    0x80210016: ('cover_open', 'The scanner lid or cover is open: close it and try again.'),
    0x80210006: ('busy', ''), 0x80210007: ('busy', ''), 0x8021000D: ('busy', ''),          # occupato / lampada che si scalda / bloccato
    NEGATO: ('denied', ''),
    0x80210005: ('offline', ''), 0x8021000A: ('offline', ''), 0x80210015: ('offline', ''),  # spento / comunicazione / sparito
}


def wia_hresult(e):
    """HRESULT WIA (senza segno) dentro un errore COM di pywin32/comtypes, o None. Il codice WIA vero di solito sta
    nell'excepinfo (scode), l'HRESULT esterno e' DISP_E_EXCEPTION."""
    cand = []
    def walk(x):
        if isinstance(x, int): cand.append(x & 0xFFFFFFFF)
        elif isinstance(x, (tuple, list)):
            for y in x: walk(y)
    walk(getattr(e, 'args', ()))
    for a in ('hresult', 'winerror'):
        v = getattr(e, a, None)
        if isinstance(v, int): cand.append(v & 0xFFFFFFFF)
    for c in cand:
        if c in WIA_ERRORS: return c
    for c in cand:
        if (c >> 16) == 0x8021: return c
    return None


def raise_wia(e):
    """rilancia un errore COM di WIA come errore che SCN sa trattare (occupato, non trovato, serve la persona)"""
    hr = wia_hresult(e)
    kind, msg = WIA_ERRORS.get(hr, (None, None)) if hr is not None else (None, None)
    if kind == 'busy': raise ScannerBusy('SCANNER_OCCUPATO') from e
    if kind == 'offline': raise ScannerMissing(f'scanner not reachable (0x{hr:08X})') from e
    if kind == 'denied': raise ScannerDenied('access denied (0x80070005)') from e
    if kind: raise ScannerNeedsUser(kind, msg) from e
    raise e


# ------------------------------------------------------------------ elenco dispositivi
BRANDS = ('epson', 'canon', 'hp ', 'hewlett', 'brother', 'plustek', 'fujitsu', 'ricoh', 'xerox', 'kodak', 'avision', 'microtek',
          'reflecta', 'panasonic', 'lexmark', 'samsung', 'kyocera', 'sharp', 'mustek', 'visioneer', 'scan', 'perfection')


def _is_scanner(di, name):
    """WIA dice il tipo in modi diversi a seconda del driver (1, oppure 1 nella parte alta: 65536...): sono tollerante."""
    try:
        t = int(di.Type)
        if t in (1, 0x10000) or (t >> 16) == 1: return True
        if t in (2, 3) or (t >> 16) in (2, 3): return False          # fotocamera / video
    except Exception:
        pass
    return any(b in name.lower() for b in BRANDS)


def wia_raw():
    """Tutto quello che WIA vede, per il registro (diagnosi)."""
    out = []
    try:
        import pythoncom, win32com.client
        pythoncom.CoInitialize()
        dm = win32com.client.Dispatch('WIA.DeviceManager')
        for i in range(1, dm.DeviceInfos.Count + 1):
            di = dm.DeviceInfos.Item(i)
            try: t = int(di.Type)
            except Exception: t = '?'
            out.append(f'{i}: tipo={t} nome={di.Properties("Name").Value} id={di.DeviceID}')
        if not out: out.append('WIA cannot see any device')
    except Exception as e:
        out.append(f'WIA not available: {e}')
    return out


def pick_wia(dm, device_id=None, name=None):
    """Sceglie lo scanner: stesso id e nome -> stesso nome -> stesso id -> un Epson -> qualsiasi scanner -> qualsiasi dispositivo WIA.
    (5.33) il nome prima dell'id: Windows rinumera gli id quando si stacca e si riattacca. Chi chiama guarda quale ha avuto davvero."""
    infos = []
    for i in range(1, dm.DeviceInfos.Count + 1):
        di = dm.DeviceInfos.Item(i)
        try: n = str(di.Properties('Name').Value)
        except Exception: n = ''
        infos.append((di, n, str(di.DeviceID)))
    for test in (lambda di, n, d: device_id and d == device_id and name and n.lower() == name.lower(),
                 lambda di, n, d: name and n.lower() == name.lower(),
                 lambda di, n, d: device_id and d == device_id,
                 lambda di, n, d: 'epson' in n.lower(),
                 lambda di, n, d: _is_scanner(di, n),
                 lambda di, n, d: True):
        for di, n, d in infos:
            if test(di, n, d): return di, n
    return None, ''


def list_wia():
    out = []
    try:
        import pythoncom, win32com.client
        pythoncom.CoInitialize()
        dm = win32com.client.Dispatch('WIA.DeviceManager')
        for i in range(1, dm.DeviceInfos.Count + 1):
            di = dm.DeviceInfos.Item(i)
            n = str(di.Properties('Name').Value)
            if not _is_scanner(di, n) and dm.DeviceInfos.Count > 1:
                continue
            out.append({'backend': 'wia', 'id': str(di.DeviceID), 'name': n})
    except Exception as e:
        out.append({'backend': 'wia', 'error': str(e)})
    return out


def _twain_parent():
    try:
        import tkinter
        root = tkinter.Tk(); root.withdraw()
        return root
    except Exception:
        import win32gui
        return win32gui.GetDesktopWindow()


def _list_twain_here():
    """(5.0) l'elenco TWAIN vero e proprio. Gira SOLO nel processo figlio di list_twain, che carica la libreria standard,
    questo modulo (che in cima importa solo la libreria standard) e twain: mai OpenCV."""
    try:
        import twain
    except ImportError:
        return [{'backend': 'twain', 'error': 'TWAIN support not installed'}]
    try:
        sm = twain.SourceManager(_twain_parent())
        try:
            names = list(sm.source_list)
        finally:
            sm.close()
        # le sorgenti "WIA-..." sono lo stesso scanner visto da WIA: le tengo lo stesso, ma in fondo
        return [{'backend': 'twain', 'id': n, 'name': n} for n in names]
    except Exception as e:
        return [{'backend': 'twain', 'error': str(e)}]


def list_twain():
    """(5.0) pytwain e' GPL-2.0-only: si carica in un processo a parte (libreria standard + twain), non insieme a OpenCV
    (Apache-2.0). Stesso risultato di prima: [{'backend','id','name'}] oppure [{'backend','error'}]."""
    import subprocess
    py = sys.executable.replace('pythonw.exe', 'python.exe')
    code = 'import sys, json; sys.path.insert(0, sys.argv[1]); import scanners; print(json.dumps(scanners._list_twain_here()), flush=True)'
    try:
        r = subprocess.run([py, '-c', code, HERE], capture_output=True, text=True, timeout=45,
                           creationflags=0x08000000 if os.name == 'nt' else 0)
        out = json.loads((r.stdout or '').strip().splitlines()[-1])
        if isinstance(out, list): return out
        return [{'backend': 'twain', 'error': 'unexpected answer: ' + repr(out)[:200]}]
    except Exception as e:
        return [{'backend': 'twain', 'error': f'{type(e).__name__}: {e}'}]


def limite(elenco, ottica):
    """(5.33) SOLO RISOLUZIONI VERE. elenco = quelle che dichiara il driver, ottica = quella vera dello scanner (None: non la dice).
    -> (elenco senza gli scatti interpolati, ottica da dichiarare o None). Un'ottica piu' bassa di tutto l'elenco e' un errore del driver"""
    try: o = int(float(ottica or 0))
    except (TypeError, ValueError): o = 0
    if o < 150: o = 0
    sotto = [r for r in elenco if not o or r <= o]
    return (sotto, o or None) if sotto else (list(elenco), None)


# ------------------------------------------------------------------ (3.79) TWAIN A 64 BIT, senza ponte
# scanengine_lite.py (licenza MIT, nella cartella dell'app) parla col gestore TWAIN 2 (twaindsm.dll) direttamente dal
# Python a 64 bit di SCN: si vedono i driver TWAIN a 64 bit, che il ponte a 32 bit di sempre non puo' caricare. Molti
# scanner per documenti recenti hanno solo questi. Piano, alimentatore e fronte/retro.
def _se_engine(**kw):
    import scanengine_lite as se
    return se, se.Engine(wia=False, twain=True, **kw)


def list_twain64():
    try:
        se, eng = _se_engine()
    except Exception as e:
        return [{'backend': 'twain64', 'error': str(e)}]
    try:
        with eng:
            devs = [d for d in eng.discover() if d.match and d.match.family == 'twain']
            return [{'backend': 'twain64', 'id': d.id, 'name': d.label} for d in devs]
    except Exception as e:
        return [{'backend': 'twain64', 'error': str(e)}]


class ScanStopped(RuntimeError):
    """(5.33) la passata interrotta con STOP"""


class _Ferma:
    """(5.33) STOP premuto due volte: chi sta scansionando lo dice al driver, col comando di annullamento del driver stesso (DELETE in
    eSCL, cancelScan sul Mac, Ctrl-C a scanimage). Solo dove e' sicuro: vedi core.si_ferma(). WIA e TWAIN finiscono la passata"""
    def __init__(self):
        import threading
        self._e = threading.Event(); self._l = threading.Lock(); self._cb = []
    def adesso(self): return self._e.is_set()
    def controlla(self):
        if self._e.is_set(): raise ScanStopped('stopped')
    def quando(self, f):
        with self._l: self._cb.append(f); gia = self._e.is_set()
        if gia: self._prova(f)
        def via():
            with self._l:
                if f in self._cb: self._cb.remove(f)
        return via
    @staticmethod
    def _prova(f):
        try: f()
        except Exception: pass
    def chiedi(self):
        with self._l:
            if self._e.is_set(): return
            self._e.set(); cb = list(self._cb)
        for f in cb: self._prova(f)
    def guarda(self, path):
        """un filo che aspetta il file di STOP scritto da core"""
        import threading
        def giro():
            while not os.path.exists(path): time.sleep(.15)
            self.chiedi()
        threading.Thread(target=giro, daemon=True, name='ferma').start()


FERMA = _Ferma()


def _se_raise(se, e):
    """errori di scanengine -> errori che SCN sa trattare"""
    if isinstance(e, se.MediaError):
        msg = {'no_paper': 'The document feeder is empty: load the pages and try again.',
               'jam': 'Paper jam in the scanner: open it, remove the paper and try again.',
               'cover_open': 'The scanner lid or cover is open: close it and try again.'}.get(e.reason, 'The scanner reports a paper problem: check the pages.')
        raise ScannerNeedsUser(e.reason or 'paper_problem', msg) from e
    if isinstance(e, (se.DeviceBusy, se.DeviceTimeout)): raise ScannerBusy('SCANNER_OCCUPATO') from e
    if isinstance(e, (se.DeviceDisconnected, se.UnsupportedDevice, se.DeviceAccessDenied)): raise ScannerMissing(str(e)) from e
    raise e


class Twain64Scanner:
    """Stessa interfaccia degli altri: scan(dpi, x, y, w, h, path, color) in pollici; in piu' scan_feeder."""
    backend = 'twain64'

    family = 'twain'; what = '64-bit TWAIN'

    def _engine(self):
        return _se_engine()

    def __init__(self, device_id=None, log=print):
        self.log = log
        self.se, self.eng = self._engine()
        se = self.se
        try:
            devs = [d for d in self.eng.discover() if d.match and d.match.family == self.family]
            if not devs: raise ScannerMissing(f'no {self.what} scanner found' + (': ' + '; '.join(self.eng.problems) if self.eng.problems else ''))
            pick = next((d for d in devs if d.id == device_id or d.label == device_id), None) or (devs[0] if not device_id else None)
            if pick is None: raise ScannerMissing(f'{self.what} scanner not found: {device_id}')
            self.sc = self.eng.open(pick)
        except se.ScanEngineError as e:
            _se_raise(se, e)
        self.id, self.name = pick.id, pick.label
        caps = self.sc.capabilities
        self.src = next((x for x in caps.sources if x.kind.value == 'flatbed'), caps.sources[0])
        self.bed = (self.src.max_width_mm / 25.4, self.src.max_height_mm / 25.4)

    def _limiti(self):
        # il motore, se lo scanner non dichiara l'ottica, mette il massimo dell'elenco: uguali = non si sa chi dei due e'
        tutte = [int(r) for r in getattr(self.src, 'resolution_list', tuple)()]; ott = int(getattr(self.src, 'optical_dpi', 0) or 0)
        rr, o = limite(tutte, ott)
        if o and hasattr(self.src.resolutions, 'maximum') and tutte[0] < o < tutte[-1] and o not in rr: rr.append(o)     # intervallo continuo
        return rr, (o if tutte and o and o < max(tutte) else None)

    def resolutions(self):
        return self._limiti()[0]

    def _snap(self, dpi):
        rs = self.resolutions()
        if not rs: return int(dpi)
        if hasattr(getattr(self.src, 'resolutions', None), 'maximum'): return int(min(max(dpi, rs[0]), rs[-1]))
        return min([r for r in rs if r >= dpi] or [rs[-1]])              # mai meno dettaglio di quanto chiesto

    def feeder_info(self):
        kinds = [x.kind.value for x in self.sc.capabilities.sources]
        return {'feeder': 'adf' in kinds or 'adf_duplex' in kinds, 'duplex': 'adf_duplex' in kinds}

    def _save(self, page, path):
        import numpy as np, cv2
        a = page.to_array()
        if a.dtype != np.uint8: a = (a >> 8).astype(np.uint8)
        if page.format.bit_depth == 1: a = (a * 255).astype(np.uint8)
        a = cv2.cvtColor(a[:, :, 0], cv2.COLOR_GRAY2BGR) if a.shape[2] == 1 else cv2.cvtColor(a[:, :, :3], cv2.COLOR_RGB2BGR)
        if os.path.exists(path): os.remove(path)
        cv2.imencode(os.path.splitext(path)[1] or '.png', a)[1].tofile(path)

    def _token(self):
        t = self.se.CancelToken(); FERMA.quando(t.cancel); return t                # (5.33) STOP arriva fino al driver

    def scan(self, dpi, x_in, y_in, w_in, h_in, path, color=True):
        se = self.se
        bw, bh = self.bed
        if w_in <= 0 or h_in <= 0: x_in, y_in, w_in, h_in = 0.0, 0.0, bw, bh
        x_in = max(0.0, min(x_in, bw - 0.1)); y_in = max(0.0, min(y_in, bh - 0.1))
        w_in = min(w_in, bw - x_in); h_in = min(h_in, bh - y_in)
        st = se.ScanSettings(source=self.src.id, resolution=self._snap(dpi), color_mode=se.ColorMode.COLOR if color else se.ColorMode.GRAY,
                             area=se.Area(x_in * 25.4, y_in * 25.4, w_in * 25.4, h_in * 25.4), max_pages=1)
        try:
            page = next(iter(self.sc.iter_pages(st, cancel=self._token())), None)
        except se.ScanEngineError as e:
            _se_raise(se, e)
        if page is None: raise RuntimeError(f'{self.what}: the scanner returned no image')
        self._save(page, path)
        return {'dpi': int(page.format.xres), 'bed': [bw, bh], 'name': self.name, 'id': self.id, 'backend': self.backend,
                'area': [x_in, y_in, w_in, h_in], 'resolutions': self.resolutions()[:60], 'res_max': max(self.resolutions() or [int(dpi)]), 'ottica': self._limiti()[1]}

    def scan_feeder(self, dpi, out_prefix, color=True, duplex=False, max_pages=None):
        se = self.se
        fi = self.feeder_info()
        if not fi['feeder']:
            raise ScannerNeedsUser('no_feeder', 'This scanner has no document feeder (ADF): place the pages on the glass instead.')
        st = se.ScanSettings(source='adf_duplex' if (duplex and fi['duplex']) else 'adf', resolution=self._snap(dpi),
                             color_mode=se.ColorMode.COLOR if color else se.ColorMode.GRAY, max_pages=max_pages or None)
        pages = []; real = int(dpi)
        try:
            for page in self.sc.iter_pages(st, cancel=self._token()):
                f = f'{out_prefix}_{len(pages) + 1:03d}.png'
                self._save(page, f); pages.append(f); real = self.dpi_fogli = int(page.format.xres)
                self.log(f'alimentatore: pagina {len(pages)}')
        except se.ScanEngineError as e:
            if not (isinstance(e, se.MediaError) and e.reason == 'no_paper' and pages) and not (pages and FERMA.adesso()): _se_raise(se, e)      # (5.33) STOP: le pagine gia' fatte restano
        return {'pages': pages, 'dpi': real, 'duplex': bool(duplex and fi['duplex']), 'name': self.name, 'id': self.id, 'backend': self.backend}

    def close(self):
        try: self.sc.close()
        finally: self.eng.close()


# ------------------------------------------------------------------ (3.81) PROTOCOLLI PUBBLICI (scandrivers_pubblici, MIT)
# Scanner che parlano un protocollo pubblico, senza driver del produttore: WSD-Scan (rete), IPP Scan (rete), eSCL sul
# cavo USB (serve pyusb), e su macOS quelli che vede il sistema (ImageCaptureCore). L'eSCL di rete SCN lo ha gia' (escl.py).
PUB_FAMILIES = {'wsd': ('wsd', 'WSD network'), 'ipp': ('ipp_scan', 'IPP Scan network'),
                'esclusb': ('escl_usb', 'eSCL over USB'), 'ica': ('ica', 'macOS')}


SESSIONE = 'la sessione con lo scanner non si e\' aperta'          # (5.34) solo macOS: core la riconosce da queste parole


def _pub_families():
    import importlib.util
    fam = ['wsd', 'ipp_scan']
    if importlib.util.find_spec('usb') is not None: fam.append('escl_usb')
    if sys.platform == 'darwin': fam.append('ica')
    return fam


def list_pub(timeout=2.0):
    """scanner trovati con i protocolli pubblici: [{'backend','id','name'}]"""
    try:
        import scandrivers_pubblici as sp
        back = {v[0]: k for k, v in PUB_FAMILIES.items()}
        with sp.Engine(families=_pub_families(), discovery_timeout=timeout) as eng:
            trovati_ = [{'backend': back[d.match.family], 'id': d.id, 'name': d.label}
                        for d in eng.discover() if d.match and d.match.family in back]
            # (5.34) Mac e Linux: un pezzo che manca (pyobjc) o una ricerca bloccata non e' "niente scanner": si dice
            return trovati_ + ([{'backend': 'ica' if sys.platform == 'darwin' else 'wsd', 'error': str(x)} for x in getattr(eng, 'problems', ())] if os.name != 'nt' else [])
    except Exception as e:
        return [{'backend': 'wsd', 'error': str(e)}]


class PubScanner(Twain64Scanner):
    """Uno scanner di scandrivers_pubblici con l'interfaccia degli altri (piano e alimentatore)."""

    def __init__(self, backend, device_id=None, log=print):
        self.backend = backend; self.family, self.what = PUB_FAMILIES[backend]
        try: super().__init__(device_id, log=log)
        except ScannerBusy as e:
            fase = getattr(e.__cause__, 'phase', '')
            if backend != 'ica' or fase not in ('apertura', 'sorgente'): raise
            raise ScannerBusy(f'{SESSIONE} ({fase}): {self._chiudi_sessione(device_id)}') from e.__cause__

    def _chiudi_sessione(self, device_id):
        """(5.34) macOS non ha aperto la sessione in tempo: gli si dice di chiuderla, se no resta a meta' anche per la prova dopo. E' il comando
        di ImageCaptureCore, sulla sessione chiesta da questo processo: gli altri programmi non si toccano -> in che stato era, per il registro"""
        try:
            import scandrivers_pubblici as sp
            dev = getattr(self.eng._provider('ica'), '_devices', {}).get(str(device_id).split(':', 2)[-1])
            if dev is None: return 'scanner sparito'
            aperta = bool(dev.hasOpenSession()); dev.requestCloseSession()
            chiusa = sp._ica_pump(lambda: not dev.hasOpenSession(), 3.0)
            return ('macOS la da\' aperta ma lo scanner non risponde' if aperta else 'macOS non l\'ha mai aperta') + ('' if chiusa else ', e non si e\' chiusa in 3 s')
        except Exception as e: return f'stato non letto, {type(e).__name__}'

    def _engine(self):
        import scandrivers_pubblici as sp
        return sp, sp.Engine(families=[self.family], discovery_timeout=3.0)


def list_escl():
    try:
        import escl
        if os.name != 'nt':
            import importlib.util
            if importlib.util.find_spec('zeroconf') is None: return [{'backend': 'escl', 'error': 'zeroconf is missing: network scanners cannot be searched'}]
        return escl.discover()
    except Exception as e:
        return [{'backend': 'escl', 'error': str(e)}]


def list_sane():
    try:
        import sane
        return sane.discover() if (sane.available() or sane.extra_available()) else []
    except Exception as e:
        return [{'backend': 'sane', 'error': str(e)}]


def _escl_beside_wsd(pub, have):
    """(4.63) Una multifunzione di rete trovata solo con WSD quasi sempre parla anche eSCL (AirPrint / Mopria), che
    scansiona senza toccare il pannello: alcune (Kyocera) con WSD vogliono prima "Invia > Scansione WSD > Da computer"
    sul pannello. Si cerca l'eSCL sullo stesso indirizzo e, se risponde, si mette in elenco prima del WSD."""
    try:
        import escl
    except Exception:
        return []
    hosts = {escl.host_of(d.get('id')) for d in have if d.get('backend') == 'escl'}
    out, todo = [], []
    for d in pub:
        if d.get('backend') != 'wsd': continue
        h = escl.host_of(d.get('id'))
        if h and h not in hosts:
            hosts.add(h); todo.append((h, d))
    res = {}

    def one(h):
        try: res[h] = escl.find_on_host(h, timeout=2.5)
        except Exception: res[h] = None
    th = [threading.Thread(target=one, args=(h,), daemon=True) for h, _ in todo]
    for t in th: t.start()
    for t in th: t.join(6)
    for h, d in todo:
        if res.get(h):
            name = re.sub(r'\s*\(WSD\)\s*$', '', d.get('name') or '') or h
            out.append({'backend': 'escl', 'id': res[h], 'name': f'{name} · network'})
    return out


def sane_uniti():
    try:
        import sane
        return sane.unisci(list_sane())
    except Exception as e: return [{'backend': 'sane', 'error': str(e)}]


def trovati():
    """(5.34) per il registro: che cosa vede ogni strada, senza id ne' indirizzi -> [testo]. Un telefono o una fotocamera si contano e basta:
    il loro nome lo sceglie chi li usa"""
    def dice(nome, elenco):
        ok = [d for d in elenco if 'error' not in d]; no = [' '.join(str(d['error']).split())[:120] for d in elenco if 'error' in d]
        return f'{nome}: ' + (', '.join(str(d.get('name') or '?')[:60] for d in ok[:8]) or ('errore, ' + no[0] if no else 'niente'))
    if os.name != 'nt': return [dice('sistema e rete', list_pub()), dice('eSCL', list_escl()), dice('SANE', sane_uniti())]
    altri = 0; wia = []
    try:
        import pythoncom, win32com.client
        pythoncom.CoInitialize(); infos = win32com.client.Dispatch('WIA.DeviceManager').DeviceInfos
        for i in range(1, infos.Count + 1):
            di = infos.Item(i); n = str(di.Properties('Name').Value)
            if _is_scanner(di, n): wia.append({'name': n})
            else: altri += 1
    except Exception as e: wia.append({'error': e})
    return [dice('WIA', wia) + (f' (e {altri} che non sono scanner)' if altri else ''), dice('TWAIN', list_twain()), dice('TWAIN 64', list_twain64())]


def _elenco_unix():
    """(5.34) Linux e Mac: SANE si cerca intanto che si cercano gli altri (certi driver di rete ci mettono mezzo minuto, e prima finiva il
    tempo di tutto l'elenco), e un apparecchio visto da piu' driver e' una riga sola"""
    import sane
    s = []; t = threading.Thread(target=lambda: s.extend(list_sane()), daemon=True); t.start()
    rete, tutti = list_escl(), list_pub(); t.join(45)
    for d in rete + tutti + list(s):
        if 'error' in d: print(f'SCN-NOTE {d.get("backend")}: ' + ' '.join(str(d['error']).split())[:300], file=sys.stderr, flush=True)
    devs = [d for d in rete if 'error' not in d]; pub = [d for d in tutti if 'error' not in d]
    if t.is_alive(): print('SCN-NOTE sane: the drivers of this computer did not finish the search in time', file=sys.stderr, flush=True)
    devs += [d for d in list(s) if 'error' not in d]
    return sane.unisci(devs + _escl_beside_wsd(pub, devs) + pub)


def list_devices(twain_too=True):
    if os.name != 'nt': return _elenco_unix()
    devs = [d for d in list_wia() if 'error' not in d]
    devs += [d for d in list_escl() if 'error' not in d]      # scanner di rete senza driver (AirScan / Mopria)
    devs += [d for d in list_sane() if 'error' not in d]      # driver universali SANE (scanner vecchi senza driver)
    # (4.15) i protocolli pubblici (WSD, IPP Scan, eSCL via USB, macOS) sempre, non solo con "cerca anche TWAIN":
    # prima, senza quel tasto, non comparivano mai
    pub = [d for d in list_pub() if 'error' not in d]
    devs += _escl_beside_wsd(pub, devs) + pub
    if twain_too:
        tw = list_twain(); tw64 = list_twain64()
        devs += [d for d in tw if 'error' not in d]
        devs += [d for d in tw64 if 'error' not in d]   # (3.79) driver TWAIN a 64 bit
        # (5.03) prima un errore della ricerca TWAIN spariva nel nulla (niente in elenco, niente nel registro): ora va su
        # stderr, una riga per errore, e il server la scrive in log.txt e la mostra nella finestra SCANNER
        for d in tw + tw64:
            if 'error' in d:
                try: print('SCN-NOTE ' + d.get('backend', 'twain') + ': ' + ' '.join(str(d['error']).split())[:300], file=sys.stderr, flush=True)
                except Exception: pass
    return devs


# ------------------------------------------------------------------ WIA (qualsiasi marca)
class WiaScanner:
    backend = 'wia'

    def __init__(self, device_id=None, log=print, retries=3, wait=1.0, name=None, film=False):
        import win32com.client, pythoncom
        pythoncom.CoInitialize()
        self.log = log
        dm = win32com.client.Dispatch('WIA.DeviceManager')
        pick, n = pick_wia(dm, device_id, name)
        if pick is None:
            raise ScannerMissing('No scanner found by Windows. ' + ' | '.join(wia_raw()))
        self.name = n; self.id = str(pick.DeviceID)
        last = None
        for t in range(retries):
            try:
                self.dev = pick.Connect(); break
            except Exception as ex:
                last = ex
                if t < retries - 1: time.sleep(wait)
        if not hasattr(self, 'dev'):
            # (5.34) "non online" non e' "occupato": Windows lo elenca ma non lo raggiunge (spento, cavo). Va detto cosi': cambia cosa fare
            if WIA_ERRORS.get(wia_hresult(last), ('',))[0] in ('denied', 'offline'): raise_wia(last)
            raise ScannerBusy('SCANNER_OCCUPATO') from last
        self.film = film
        if film:
            self.item = self._film_item()
            if self.item is None:
                raise RuntimeError('NO_FILM_ITEM: the WIA driver of this scanner does not offer the film light')
            self.bed = self._film_area()
        else:
            self.item = self._flatbed_item()
            self.bed = self._bed_size()

    # --- scelta del piano (WIA 2: piano, alimentatore, pellicole sono "item" diversi)
    def _flatbed_item(self):
        items = [self.dev.Items.Item(i) for i in range(1, self.dev.Items.Count + 1)]
        for it in items:
            try:
                for p in it.Properties:
                    if p.PropertyID == 4125 and str(p.Value).upper() == FLATBED_GUID: return it   # WIA_IPA_ITEM_CATEGORY
            except Exception:
                pass
        for it in items:
            try:
                n = str(it.Properties('Item Name').Value).lower()
                if 'flatbed' in n or 'piano' in n or 'vetro' in n: return it
            except Exception:
                pass
        return items[0]

    def _film_item(self):
        items = []

        def walk(coll):
            for i in range(1, coll.Count + 1):
                it = coll.Item(i); items.append(it)
                try:
                    if it.Items.Count: walk(it.Items)
                except Exception:
                    pass
        walk(self.dev.Items)
        for it in items:
            try:
                for p in it.Properties:
                    if p.PropertyID == 4125 and str(p.Value).upper() == FILM_GUID: return it
            except Exception:
                pass
        for it in items:
            try:
                nm = str(it.Properties('Item Name').Value).lower()
                if any(k in nm for k in ('film', 'pellicol', 'trasparen', 'transparen', 'tpu', 'tma')): return it
            except Exception:
                pass
        return None

    def _film_area(self):
        try:
            r = int(self._prop(self.item, 6147).Value)
            return self._prop(self.item, 6151).SubTypeMax / r, self._prop(self.item, 6152).SubTypeMax / r
        except Exception:
            return 68.6 / 25.4, 242.4 / 25.4           # unita' trasparenze del V600

    def _prop(self, obj, pid):
        for p in obj.Properties:
            if p.PropertyID == pid: return p
        return None

    def _bed_size(self):
        """Misure del vetro in pollici, lette dallo scanner (3074/3075, millesimi di pollice)."""
        try:
            w = self._prop(self.dev, 3074); h = self._prop(self.dev, 3075)
            if w is not None and h is not None and int(w.Value) > 1000 and int(h.Value) > 1000:
                return int(w.Value) / 1000.0, int(h.Value) / 1000.0
        except Exception:
            pass
        try:   # in alternativa dai limiti di estensione alla risoluzione corrente
            r = int(self._prop(self.item, 6147).Value)
            w = self._prop(self.item, 6151).SubTypeMax; h = self._prop(self.item, 6152).SubTypeMax
            return w / r, h / r
        except Exception:
            return DEFAULT_BED

    def resolutions(self):
        if getattr(self, '_res', None) is not None: return self._res
        tutte = self._resolutions(); self._res, o = limite(tutte, self.optical()); self._ott = o if tutte else self.optical()
        if getattr(self, '_continuo', False) and o and tutte[0] < o < tutte[-1] and o not in self._res: self._res.append(o)
        if len(self._res) < len(tutte): self.log(f'WIA: il driver elenca fino a {tutte[-1]} dpi, lo scanner ne vede {o}: gli scatti interpolati non si usano')
        return self._res

    def _resolutions(self):
        p = self._prop(self.item, 6147)
        try:
            vals = list(p.SubTypeValues)
            if vals: return sorted(int(v) for v in vals)
        except Exception:
            pass
        try:
            lo, hi, st = int(p.SubTypeMin), int(p.SubTypeMax), max(1, int(p.SubTypeStep)); self._continuo = True
            return list(range(lo, hi + 1, st)) if (hi - lo) // st < 5000 else [lo, hi]
        except Exception:
            return []

    def _snap_dpi(self, dpi):
        rs = self.resolutions()
        if not rs: return int(dpi)
        if getattr(self, '_continuo', False) and len(rs) == 2 and rs[1] - rs[0] > 50 and dpi not in rs:     # intervallo continuo
            return int(min(max(dpi, rs[0]), rs[1]))
        bigger = [r for r in rs if r >= dpi]
        return bigger[0] if bigger else rs[-1]                           # mai meno dettaglio di quanto chiesto

    def _set(self, pid, val, required=True):
        p = self._prop(self.item, pid)
        if p is None:
            if required: raise KeyError(pid)
            return False
        try:
            p.Value = val; return True
        except Exception as e:
            if required and wia_hresult(e) == NEGATO: raise_wia(e)       # (5.34)
            if required: raise
            return False

    def scan(self, dpi, x_in, y_in, w_in, h_in, path, color=True):
        bw, bh = self.bed
        intero = w_in <= 0 or h_in <= 0
        if intero: x_in, y_in, w_in, h_in = 0.0, 0.0, bw, bh      # tutto il vetro
        x_in = max(0.0, min(x_in, bw - 0.1)); y_in = max(0.0, min(y_in, bh - 0.1))
        w_in = min(w_in, bw - x_in); h_in = min(h_in, bh - y_in)
        real = self._snap_dpi(dpi)
        dpi = min(dpi, self._ott or max(self.resolutions() or [dpi]))       # (5.33) oltre l'ottica (o, se non la dice, oltre l'elenco) solo pixel inventati
        if dpi > real + 1:
            # (3.48) il massimo che il driver dichiara puo' valere solo per il vetro intero (V600 in WIA: 1200):
            # su una foto piccola si chiede quanto vuoi e si legge cosa ha accettato davvero
            try:
                self._set(6147, int(dpi)); self._set(6148, int(dpi), required=False)
                got = int(self._prop(self.item, 6147).Value)
                if got > real: real = got
            except Exception:
                pass
        # colore: intento (6146) o tipo di dato (4103); se il driver non li accetta si converte dopo
        if not self._set(6146, 1 if color else 2, required=False):
            self._set(4103, 3 if color else 2, required=False)
        self._set(6147, int(real)); self._set(6148, int(real), required=False)
        avuta = self._dpi_adesso()
        if avuta and avuta != int(real):                  # (5.33) il driver ne ha messa un'altra senza dirlo: si richiede una volta, poi vale la sua
            self._set(6147, int(real)); self._set(6148, int(real), required=False); avuta = self._dpi_adesso()
            if avuta and avuta != int(real): self.log(f'WIA: chiesti {int(real)} dpi, il driver ne ha messi {avuta}'); real = avuta
        self._set(6149, int(x_in * real)); self._set(6150, int(y_in * real))
        # area gia' limitata al vetro qui sopra; i limiti che il driver espone (SubTypeMax) possono essere
        # quelli di una risoluzione precedente, quindi non li uso: se il driver rifiuta, riduco di poco e riprovo
        W = max(1, int(w_in * real)); H = max(1, int(h_in * real))
        for shrink in (0, 2, 8, 32):
            try:
                self._set(6151, max(1, W - shrink)); self._set(6152, max(1, H - shrink)); W, H = max(1, W - shrink), max(1, H - shrink); break
            except Exception:
                if shrink == 32: raise
        if self.film:
            for p in self.item.Properties:              # pellicola: positiva (niente inversione del driver), 16 bit per canale se c'e'
                nm = str(p.Name).lower()
                try:
                    if 'film scan mode' in nm: p.Value = 0
                    elif p.PropertyID == 4104: p.Value = 48
                except Exception:
                    pass
        img = None
        for fmt in (('tif', 'png', 'bmp', None) if self.film else ('png', 'bmp', None)):   # non tutti i driver danno PNG
            try:
                img = self.item.Transfer(WIA_FMT[fmt]) if fmt else self.item.Transfer()
                break
            except Exception as e:
                # si prova un altro formato SOLO se il driver dice "formato non supportato / parametro non valido";
                # per qualsiasi altro errore (occupato, inceppato) si esce subito: insistere blocca lo scanner
                if wia_hresult(e) is not None: raise_wia(e)
                m = str(e).lower()
                fmt_err = ('-2147024809' in m or '-2147467263' in m or '-2145320948' in m or 'format' in m
                           or 'non valid' in m or 'invalid' in m or 'not supported' in m or 'non support' in m)
                if not fmt_err or fmt is None: raise
        if os.path.exists(path): os.remove(path)
        img.SaveFile(path)                            # cv2 riconosce il formato dal contenuto
        return {'dpi': real, 'bed': [bw, bh], 'name': self.name, 'id': self.id, 'backend': 'wia',
                'area': [x_in, y_in, W / real, H / real], 'resolutions': self.resolutions()[:60],
                'res_max': max(self.resolutions() or [int(real)]), 'ottica': self._ott, **({'film_item': self._ha_pellicola()} if intero else {})}

    def _ha_pellicola(self):
        """(5.33) c'e' l'elemento pellicola in questo driver WIA? None = non si e' potuto leggere"""
        try: return self._film_item() is not None
        except Exception: return None

    def optical(self):
        """(5.32) la risoluzione ottica dichiarata dallo scanner (WIA_DPS_OPTICAL_XRES/YRES), o None. Il massimo dell'elemento
        (6147) in molti driver vale per il vetro intero: 1200 anche su scanner da 4800 o 6400"""
        v = []
        for i in (3090, 3091):
            try: v.append(int(self._prop(self.dev, i).Value))
            except Exception: pass
        return min(v) if v and min(v) >= 150 else None

    def _dpi_adesso(self):
        """la risoluzione che il driver ha adesso, o None"""
        try: v = int(self._prop(self.item, 6147).Value)
        except Exception: return None
        return v if v >= 25 else None

    # --- (3.78) ALIMENTATORE (ADF), anche fronte/retro: documenti a piu' pagine dai multifunzione
    # WIA 2: l'alimentatore e' un elemento a parte (categoria FEEDER); WIA 1: lo stesso elemento, scelto sulla radice con
    # DOCUMENT_HANDLING_SELECT (3088). Le pagine si trasferiscono una alla volta finche' il driver dice "carta finita".
    def feeder_info(self):
        try: cap = int(self._prop(self.dev, 3086).Value)                  # WIA_DPS_DOCUMENT_HANDLING_CAPABILITIES
        except Exception: cap = 0
        it = self._feeder_item()
        return {'feeder': bool(cap & 0x001) or it is not None, 'duplex': bool(cap & 0x004)}

    def _feeder_item(self):
        items = []
        def walk(coll):
            for i in range(1, coll.Count + 1):
                it = coll.Item(i); items.append(it)
                try:
                    if it.Items.Count: walk(it.Items)
                except Exception:
                    pass
        try: walk(self.dev.Items)
        except Exception: return None
        for it in items:
            try:
                for p in it.Properties:
                    if p.PropertyID == 4125 and str(p.Value).upper() == FEEDER_GUID: return it
            except Exception:
                pass
        for it in items:                                                  # per nome, se la categoria non c'e'
            try:
                nm = str(it.Properties('Item Name').Value).lower()
                if any(k in nm for k in ('feeder', 'adf', 'alimentator', 'chargeur', 'einzug')) and 'back' not in nm: return it
            except Exception:
                pass
        return None

    def _stato_fogli(self):
        """WIA_DPS_DOCUMENT_HANDLING_STATUS (1 = ci sono fogli nell'alimentatore), o None se il driver non lo dice"""
        try: return int(self._prop(self.dev, 3087).Value)
        except Exception: return None

    def _misure(self):
        """area del foglio in pollici com'e' adesso nel driver: (larghezza, altezza) o None"""
        try: return tuple(int(self._prop(self.item, p).Value) / int(self._prop(self.item, r).Value) for p, r in ((6151, 6147), (6152, 6148)))
        except Exception: return None

    def _foglio_intero(self, pollici, dpi):
        """(5.33) certi driver, cambiando la risoluzione, lasciano l'area coi punti di prima: a 300 dpi usciva solo un angolo del foglio"""
        if not pollici: return
        for pid, inc in ((6151, pollici[0]), (6152, pollici[1])):
            try:
                if int(self._prop(self.item, pid).Value) < inc * dpi * .98: self._set(pid, int(inc * dpi), required=False)
            except Exception: pass

    def feeder_dice(self):
        """quello che il driver dice dell'alimentatore, per il registro"""
        def v(p):
            try: return int(self._prop(self.dev, p).Value)
            except Exception: return None
        return f'WIA: puo\' {v(3086)} · stato {v(3087)} · scelta {v(3088)} · elemento a parte {"si" if self._feeder_item() is not None else "no"}'

    def scan_feeder(self, dpi, out_prefix, color=True, duplex=False, max_pages=None):
        """-> {'pages': [file...], 'dpi', 'duplex'}; file out_prefix_001.png, _002 ... Fronte/retro: in ordine di arrivo
        (fronte 1, retro 1, fronte 2...)."""
        fi = self.feeder_info()
        if not fi['feeder']:
            raise ScannerNeedsUser('no_feeder', 'This scanner has no document feeder (ADF): place the pages on the glass instead.')
        item = self._feeder_item()
        if item is None:
            # WIA 1: si sceglie l'alimentatore sulla radice (1 = alimentatore, 4 = fronte/retro), poi l'elemento di sempre
            sel = 0x001 | (0x004 if duplex and fi['duplex'] else 0)
            p = self._prop(self.dev, 3088)
            if p is None: raise ScannerNeedsUser('no_feeder', 'The scanner driver does not let SCN choose the document feeder.')
            try: p.Value = sel
            except Exception as e:
                if wia_hresult(e) is not None: raise_wia(e)
                raise ScannerNeedsUser('no_feeder', 'The scanner driver refused the document feeder.') from e
            try:
                pg = self._prop(self.dev, 3096)                           # WIA_DPS_PAGES: 0 = tutte
                if pg is not None: pg.Value = 0 if not max_pages else int(max_pages)
            except Exception:
                pass
            item = self.item
        else:
            try:
                dp = self._prop(item, 3088)                               # alcuni driver WIA 2 lo vogliono anche qui
                if dp is not None and duplex and fi['duplex']: dp.Value = 0x001 | 0x004
            except Exception:
                pass
        old = self.item; self.item = item; r0 = self._misure()
        try:
            real = self.dpi_fogli = self._snap_dpi(dpi)
            if not self._set(6146, 1 if color else 2, required=False):
                self._set(4103, 3 if color else 2, required=False)
            self._set(6147, int(real)); self._set(6148, int(real), required=False)
            real = self.dpi_fogli = self._dpi_adesso() or real; self._foglio_intero(r0, real)          # (5.33) quella che il driver ha messo davvero
            pages = []; fmt = 'bmp'; dubbio = ''
            while not max_pages or len(pages) < max_pages:
                try:
                    try: img = item.Transfer(WIA_FMT[fmt]) if fmt else item.Transfer()
                    except Exception as e:                                # (5.33) un driver che non da' BMP: il formato che vuole lui
                        if pages or not fmt or wia_hresult(e) is not None or not any(k in str(e).lower() for k in ('-2147024809', '-2147467263', '-2145320948', 'format')): raise
                        fmt = None; img = item.Transfer()
                except Exception as e:
                    hr = wia_hresult(e)
                    if hr == 0x80210003 and pages: break                  # carta finita: fine normale del lotto
                    if hr is not None and hr != NEGATO: raise_wia(e)
                    st = self._stato_fogli()
                    if pages and st is not None and not st & 0x001:       # (5.33) finita anche per i driver che non lo dicono con quel codice. Ma potrebbe essere un foglio inceppato: si dice
                        dubbio = f'{type(e).__name__}: {e}'[:300]; self.log(f'alimentatore: vuoto dopo {len(pages)} pagine, ma il driver ha dato un errore sconosciuto: {dubbio}'); break
                    if st is not None and not st & 0x001: raise ScannerNeedsUser('no_paper', 'The document feeder is empty: load the pages and try again.') from e
                    if hr == NEGATO: raise_wia(e)
                    raise
                f = f'{out_prefix}_{len(pages) + 1:03d}.bmp'
                if os.path.exists(f): os.remove(f)
                img.SaveFile(f); pages.append(f)
                self.log(f'alimentatore: pagina {len(pages)}')
        finally:
            self.item = old
        return {'pages': pages, 'dpi': real, 'duplex': bool(duplex and fi['duplex']), 'name': self.name, 'id': self.id, 'backend': 'wia', **({'dubbio': dubbio} if dubbio else {})}


# ------------------------------------------------------------------ TWAIN
class TwainScanner:
    backend = 'twain'

    def __init__(self, source_name=None, log=print, **kw):
        try:
            import twain, twain.exceptions  # noqa
        except ImportError:
            raise RuntimeError('TWAIN scanners need TWAIN support: SCANNER menu → INSTALL TWAIN SUPPORT.')
        self.twain = twain; self.log = log
        self._parent = _twain_parent()
        self.sm = twain.SourceManager(self._parent)
        self.src = self.sm.open_source(source_name) if source_name else None
        if self.src is None:
            names = self.sm.source_list
            if not names: raise ScannerMissing('No TWAIN source found.')
            # il driver del produttore prima del ponte "WIA-..." di Windows (che e' solo WIA travestito)
            best = next((n for n in names if not n.lower().startswith('wia')), names[0])
            self.src = self.sm.open_source(best); source_name = best
        self.name = source_name or 'TWAIN'; self.id = self.name
        self.bed = self._bed_size()

    def _cap(self, cap):
        try:
            v = self.src.get_capability_current(cap)        # (tipo, valore)
            return v[1] if isinstance(v, tuple) and len(v) == 2 else v
        except Exception:
            return None

    def _bed_size(self):
        t = self.twain
        try: self.src.set_capability(t.ICAP_UNITS, t.TWTY_UINT16, t.TWUN_INCHES)
        except Exception: pass
        w = self._cap(t.ICAP_PHYSICALWIDTH); h = self._cap(t.ICAP_PHYSICALHEIGHT)
        try:
            if w and h and float(w) > 2 and float(h) > 2: return float(w), float(h)
        except Exception:
            pass
        return DEFAULT_BED

    def _limiti(self):
        """(5.33) -> (risoluzioni vere, ottica o None, intervallo continuo?) come le dichiara la sorgente TWAIN"""
        t = self.twain; elenco, cont = [], False
        try:
            v = self.src.get_capability(t.ICAP_XRESOLUTION)
            if isinstance(v, tuple) and len(v) == 2: v = v[1]            # (tipo, valore)
            if isinstance(v, dict): elenco = [v['MinValue'], v['MaxValue']]; cont = True
            elif isinstance(v, (tuple, list)): elenco = v[-1] if v and isinstance(v[-1], (tuple, list)) else v      # (attuale, di serie, [valori])
            elif v: elenco = [v]
            elenco = sorted({int(round(float(x))) for x in elenco if float(x) > 0})
        except Exception: elenco, cont = [], False
        nat = []
        for c in ('ICAP_XNATIVERESOLUTION', 'ICAP_YNATIVERESOLUTION'):
            try: nat.append(float(self._cap(getattr(t, c))))
            except Exception: pass
        rr, o = limite(elenco, min(nat) if nat else None)
        if cont and o and o < elenco[-1] and o not in rr: rr.append(o)
        if not elenco: return [], (int(min(nat)) if nat and min(nat) >= 150 else None), False
        return rr, o, cont

    def scan(self, dpi, x_in, y_in, w_in, h_in, path, color=True):
        t = self.twain
        bw, bh = self.bed
        if w_in <= 0 or h_in <= 0: x_in, y_in, w_in, h_in = 0.0, 0.0, bw, bh
        try: self.src.set_capability(t.ICAP_UNITS, t.TWTY_UINT16, t.TWUN_INCHES)
        except Exception: pass
        try: self.src.set_image_layout((x_in, y_in, x_in + w_in, y_in + h_in))           # il massimo di certi driver dipende dalla zona
        except Exception: pass
        rr, ott, cont = self._limiti(); chiesti = dpi
        if rr: dpi = min(max(dpi, rr[0]), rr[-1]) if cont else min([r for r in rr if r >= dpi] or [rr[-1]])
        elif ott: dpi = min(dpi, ott)
        if dpi != chiesti: self.log(f'twain: chiesti {chiesti} dpi, questo scanner ne ha {dpi}')
        for cap, typ, val in ((t.ICAP_UNITS, t.TWTY_UINT16, t.TWUN_INCHES),
                              (t.ICAP_PIXELTYPE, t.TWTY_UINT16, t.TWPT_RGB if color else t.TWPT_GRAY),
                              (t.ICAP_XRESOLUTION, t.TWTY_FIX32, float(dpi)), (t.ICAP_YRESOLUTION, t.TWTY_FIX32, float(dpi))):
            try: self.src.set_capability(cap, typ, val)
            except Exception as e: self.log(f'twain: capacita {cap} non accettata ({e})')
        try:
            self.src.set_image_layout((x_in, y_in, x_in + w_in, y_in + h_in))
        except Exception as e:
            self.log(f'twain: zona non accettata ({e})')
            if type(e).__name__ != 'CheckStatus': x_in, y_in, w_in, h_in = 0.0, 0.0, bw, bh       # esce il vetro intero
        real = dpi
        try: real = float(self._cap(t.ICAP_XRESOLUTION)) or dpi
        except Exception: pass
        bmp = os.path.splitext(path)[0] + '_twain.bmp'
        got = []; info = {}

        def after(image, more):
            image.save(bmp); got.append(1)
            if more: raise t.exceptions.CancelAll

        def before(i):
            try: info.update(dict(i))
            except Exception: pass

        last = None
        # prima senza finestra; se il driver la pretende (molti scanner economici) riprovo con la sua finestra
        for ui in (False, True):
            try:
                self.src.acquire_natively(after=after, before=before, show_ui=ui, modal=False)
            except t.exceptions.CancelAll:
                pass
            except Exception as e:
                last = e; self.log(f'twain: acquisizione {"con" if ui else "senza"} finestra: {type(e).__name__} {e}')
            if got: break
        if not got: raise RuntimeError(f'The TWAIN source returned no images ({type(last).__name__ if last else "nothing"}).')
        try:
            if float(info.get('XResolution') or 0) > 10: real = float(info['XResolution'])
        except Exception:
            pass
        import cv2, numpy as np
        im = cv2.imdecode(np.fromfile(bmp, np.uint8), cv2.IMREAD_COLOR)
        cv2.imencode('.png', im)[1].tofile(path)
        try: os.remove(bmp)
        except OSError: pass
        out = {'dpi': int(round(real)), 'bed': [bw, bh], 'name': self.name, 'id': self.id, 'backend': 'twain', 'area': [x_in, y_in, w_in, h_in]}
        if rr: out.update(resolutions=rr, res_max=rr[-1])
        if ott: out['ottica'] = ott
        return out

    def close(self):
        for o in (self.src, self.sm):
            try: o.close()
            except Exception: pass


class ProvaScanner:
    """Scanner finto per i test: ritaglia da un'immagine del vetro (SCN_PROVA) e finge di avere solo 75/150/300/1200 dpi."""
    backend = 'prova'

    def __init__(self, path=None, **kw):
        import cv2, numpy as np
        self.src = cv2.imdecode(np.fromfile(path or os.environ['SCN_PROVA'], np.uint8), cv2.IMREAD_COLOR)
        self.sdpi = float(os.environ.get('SCN_PROVA_DPI', 400)); self.name = 'Test scanner A3'; self.id = 'prova'
        self.bed = (self.src.shape[1] / self.sdpi, self.src.shape[0] / self.sdpi)

    def scan(self, dpi, x_in, y_in, w_in, h_in, path, color=True):
        import cv2
        if w_in <= 0 or h_in <= 0: x_in, y_in, w_in, h_in = 0.0, 0.0, *self.bed
        real = min([r for r in (75, 150, 300, 1200) if r >= dpi] or [1200])
        c = self.src[int(y_in * self.sdpi):int((y_in + h_in) * self.sdpi), int(x_in * self.sdpi):int((x_in + w_in) * self.sdpi)]
        f = real / self.sdpi
        c = cv2.resize(c, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
        cv2.imencode('.png', c)[1].tofile(path)
        return {'dpi': real, 'bed': list(self.bed), 'name': self.name, 'id': self.id, 'backend': 'prova', 'resolutions': [75, 150, 300, 1200]}


# ------------------------------------------------------------------ pellicola (luce del coperchio / unita' trasparenze)
FILM_GUID = '{FCF65BE7-3CE8-4473-AF85-F5D37D21B68A}'      # WIA_CATEGORY_FILM


def _props_dump(obj, ind='  '):
    out = []
    for p in obj.Properties:
        try: v = p.Value
        except Exception as e: v = f'<{e}>'
        extra = ''
        try:
            if p.SubType == 2:
                vals = list(p.SubTypeValues); extra = f' valori={vals[:24]}{"..." if len(vals) > 24 else ""}'
            elif p.SubType == 1:
                extra = f' intervallo={p.SubTypeMin}..{p.SubTypeMax}/{p.SubTypeStep}'
            elif p.SubType == 3:
                extra = f' flag={list(p.SubTypeValues)}'
        except Exception:
            pass
        try: ro = ' (sola lettura)' if p.IsReadOnly else ''
        except Exception: ro = ''
        out.append(f'{ind}{p.PropertyID:>5} {p.Name} = {v}{extra}{ro}')
    return out


def film_probe(device_id=None, out_txt=None, test_png=None):
    """Guarda come il driver espone l'unita' trasparenze (luce del coperchio) e prova una passata minima.
    Ritorna dict(metodo=..., ok=bool, note=...). Scrive tutto in out_txt."""
    import pythoncom, win32com.client
    pythoncom.CoInitialize()
    lines = []; res = {'metodo': None, 'ok': False, 'note': ''}
    try:
        dm = win32com.client.Dispatch('WIA.DeviceManager')
        di, n = pick_wia(dm, device_id, os.environ.get('SCN_SCANNER'))
        lines.append(f'scanner: {n}'); res['name'] = n
        dev = di.Connect()
        lines.append('== proprieta del dispositivo'); lines.extend(_props_dump(dev))
        items = []

        def walk(coll, depth):
            for i in range(1, coll.Count + 1):
                it = coll.Item(i); items.append(it)
                try: nm = str(it.Properties('Item Name').Value)
                except Exception: nm = '?'
                lines.append(f'== item {"  " * depth}{nm}'); lines.extend(_props_dump(it, '  ' + '  ' * depth))
                try:
                    if it.Items.Count: walk(it.Items, depth + 1)
                except Exception:
                    pass
        walk(dev.Items, 0)
        film_it = None
        for it in items:
            try:
                for p in it.Properties:
                    if p.PropertyID == 4125 and str(p.Value).upper() == FILM_GUID: film_it = it
            except Exception:
                pass
            if film_it is None:
                try:
                    nm = str(it.Properties('Item Name').Value).lower()
                    if any(k in nm for k in ('film', 'pellicol', 'trasparen', 'transparen', 'tpu', 'tma')): film_it = it
                except Exception:
                    pass
        if film_it is not None:
            res['metodo'] = 'item_pellicola'
            lines.append('>> trovato un elemento PELLICOLA nel driver')
        else:
            # WIA 1: selezione della sorgente sul dispositivo (Document Handling Select) o proprieta del produttore
            for p in dev.Properties:
                nm = str(p.Name).lower()
                if any(k in nm for k in ('film', 'transparen', 'tpu', 'tma', 'light source', 'document handling select')):
                    lines.append(f'>> proprieta candidata: {p.PropertyID} {p.Name}')
            res['note'] = 'no film item offered by the WIA driver'
        if film_it is not None and test_png:
            try:
                for pid, val in ((6146, 1), (6147, 50), (6148, 50)):
                    for p in film_it.Properties:
                        if p.PropertyID == pid:
                            try: p.Value = val
                            except Exception as e: lines.append(f'  {pid} rifiutata: {e}')
                for p in film_it.Properties:
                    if 'film scan mode' in str(p.Name).lower():
                        lines.append(f'  modo pellicola disponibile: {p.Value}')
                img = film_it.Transfer(WIA_FMT['bmp'])
                if os.path.exists(test_png): os.remove(test_png)
                img.SaveFile(test_png); res['ok'] = True
                lines.append('>> PASSATA DI PROVA CON LA LUCE DEL COPERCHIO RIUSCITA')
            except Exception as e:
                lines.append(f'>> passata di prova fallita: {e}')
    except Exception as e:
        import traceback
        lines.append('errore: ' + str(e)); lines.append(traceback.format_exc())
    # TWAIN: e' la strada di Epson Scan
    win = os.environ.get('WINDIR', r'C:\Windows')
    for d in ('twain_32', 'twain_64'):
        p = os.path.join(win, d)
        try:
            lines.append(f'== {p}: ' + ', '.join(sorted(os.listdir(p))[:40]))
        except Exception:
            lines.append(f'== {p}: assente')
    for f in (os.path.join(win, 'System32', 'TWAINDSM.dll'), os.path.join(win, 'SysWOW64', 'TWAINDSM.dll'), os.path.join(win, 'twain_32.dll')):
        lines.append(f'{f}: {"presente" if os.path.exists(f) else "assente"}')
    if out_txt:
        with open(out_txt, 'w', encoding='utf-8') as fh: fh.write('\n'.join(lines))
    return res


def _modelli(n):
    """le sigle di modello in un nome: 'EPSON DS-1630 (USB)' -> {'DS1630'}"""
    import re
    return {x.replace('-', '').replace(' ', '').upper() for x in re.findall(r'(?<![A-Za-z0-9])[A-Za-z]{0,6}[- ]?\d{2,5}[A-Za-z]{0,3}(?![A-Za-z0-9])', n or '')}


def _altri_driver(backend, nome):
    """(5.33) lo STESSO scanner visto da un altro driver di Windows, per l'alimentatore: [(backend, id)]. Mai un altro modello"""
    if os.name != 'nt' or backend not in ('wia', 'twain', 'twain64', 'sane'): return
    for be, elenco in (('wia', list_wia), ('twain64', list_twain64)):
        if be == backend: continue
        try: dd = [d for d in elenco() if d.get('id') and 'error' not in d]
        except Exception: continue
        m = _modelli(nome); ug = [d for d in dd if m & _modelli(d.get('name'))]
        if ug: yield be, ug[0]['id']


def fogli(backend, device_id, dpi, prefix, color=True, duplex=False, max_pages=None, nome='', log=print):
    """(5.33) TUTTE LE PAGINE DELL'ALIMENTATORE. Se il driver scelto non sa usarlo si prova con un altro driver dello stesso scanner; se
    un foglio si inceppa a meta' lotto le pagine gia' fatte restano (info['interrotto'] dice perche' si e' fermato)"""
    import glob, itertools
    no = None
    for be, dev in itertools.chain([(backend, device_id)], _altri_driver(backend, nome or device_id or '')):
        if be == 'twain': no = no or ScannerNeedsUser('no_feeder', 'The 32-bit TWAIN driver of this scanner cannot use the document feeder: in SCANNER choose the same scanner with the WIA or the 64-bit TWAIN driver.'); continue
        if be != backend: log(f'alimentatore: provo con il driver {be} dello stesso scanner ({dev})')
        sc = None
        try:
            sc = open_scanner(be, dev, log=log)
            if hasattr(sc, 'feeder_dice'): log('alimentatore: ' + sc.feeder_dice())
            info = sc.scan_feeder(dpi, prefix, color=color, duplex=duplex, max_pages=max_pages)
            return info
        except ScannerNeedsUser as e:
            if e.code != 'no_feeder': errore = e
            else: no = no or e; log(f'alimentatore, {be}: {e}'); continue
        except Exception as e:
            if FERMA.adesso() or (be != backend and no is not None and not glob.glob(glob.escape(prefix) + '_[0-9]*')):
                if FERMA.adesso(): raise
                log(f'alimentatore, {be}: {e}'); continue
            errore = e
        finally:
            if sc is not None and hasattr(sc, 'close') and (be != backend or FERMA.adesso()):
                try: sc.close()
                except Exception: pass
        ff = sorted(f for f in glob.glob(glob.escape(prefix) + '_[0-9]*') if f.lower().endswith(('.png', '.bmp', '.jpg', '.tif')))
        if ff and not _si_apre(ff[-1]): ff.pop()
        if not ff: raise errore
        log(f'alimentatore: fermo dopo {len(ff)} pagine: {errore}')
        return {'pages': ff, 'dpi': int(getattr(sc, 'dpi_fogli', 0) or dpi), 'duplex': bool(duplex), 'backend': be, 'interrotto': str(errore)[:300]}
    raise no or ScannerNeedsUser('no_feeder', 'This scanner has no document feeder (ADF): place the pages on the glass instead.')


def _si_apre(f):
    """un file scritto a meta' non e' una pagina"""
    try:
        from PIL import Image
        with Image.open(f) as im: im.load()
        return True
    except Exception: return False


def open_scanner(backend='wia', device_id=None, log=print):
    import importlib.util
    if os.name != 'nt' and backend in ('wia', 'wia-film', 'twain', 'twain64', '', None) and importlib.util.find_spec('win32com') is None:
        # (5.34) mai il driver di Windows su Mac e Linux (win32com c'e' solo su Windows, e nelle prove che ne mettono uno finto)
        raise ScannerNeedsUser('windows_only', 'WIA and TWAIN drivers only exist on Windows: open SCANNER and choose your scanner.')
    if not device_id and backend in ('ica', 'sane'):     # (5.34) nessuno scelto: il primo che vede il sistema, come fa WIA
        d = [x for x in (list_sane() if backend == 'sane' else list_pub()) if x.get('id') and x.get('backend') == backend]
        if not d: raise ScannerNeedsUser('no_scanner', 'No scanner is chosen yet: open SCANNER and choose yours, or choose FOLDER.')
        device_id = d[0]['id']; log(f'nessuno scanner scelto: uso il primo, {d[0].get("name")}')
    if backend == 'wia-film':
        return WiaScanner(device_id, log=log, film=True, name=os.environ.get('SCN_SCANNER'))
    if backend == 'prova':
        return ProvaScanner(device_id)
    if backend == 'twain':
        return TwainScanner(device_id, log=log)
    if backend == 'twain64':
        return Twain64Scanner(device_id, log=log)
    if backend in PUB_FAMILIES:
        return PubScanner(backend, device_id, log=log)
    if backend in ('sane', 'sane-film'):
        import sane
        try:
            return sane.SaneScanner(device_id, log=log, film=backend == 'sane-film')
        except sane.BusyError:
            raise ScannerBusy()
        except RuntimeError as e:
            if 'Invalid argument' in str(e) or 'not found' in str(e).lower(): raise ScannerMissing(str(e))
            raise
    if backend == 'remoto':                              # (5.32) lo scanner condiviso da un altro SCN della rete
        import condivisione
        return condivisione.ScannerRemoto(device_id, log=log)
    if backend == 'escl':
        import escl
        try:
            return escl.EsclScanner(device_id, log=log)
        except ConnectionError as e:
            raise ScannerMissing(str(e))
    return WiaScanner(device_id, log=log, name=os.environ.get('SCN_SCANNER'))     # (5.33) il nome scelto in SCN


def ensure_twain():
    """Installa pytwain la prima volta che serve (licenza GPL: non lo includo, lo scarica pip)."""
    import subprocess
    py = sys.executable.replace('pythonw.exe', 'python.exe')
    # (5.0) "c'e' gia'?" in un processo a parte: questa funzione gira nel server, che ha OpenCV; pytwain (GPL-2.0-only) no
    try:
        if subprocess.run([py, '-c', 'import twain'], capture_output=True, timeout=60,
                          creationflags=0x08000000 if os.name == 'nt' else 0).returncode == 0: return True
    except Exception:
        pass
    r = subprocess.run([py, '-m', 'pip', 'install', '--disable-pip-version-check', 'pytwain==2.3.0'],     # (5.31) versione fissa
                       capture_output=True, text=True, creationflags=0x08000000 if os.name == 'nt' else 0, timeout=300)
    return r.returncode == 0
