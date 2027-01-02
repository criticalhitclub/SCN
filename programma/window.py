"""SCN - finestra dell'app (WebView2 nativo, barra del titolo integrata nel look dell'app).

Questo processo fa SOLO la finestra: parte in un secondo e mostra la schermata di caricamento, mentre il motore
(server.py) viene avviato come processo separato e la finestra passa all'app appena risponde.
Barra del titolo: colore dell'app con i tasti nativi di Windows (riduci a icona, ingrandisci, chiudi).
Se WebView2 / pywebview non ci sono, apre la finestra classica di Edge (server.py fa da solo).
(4.18) Mac: stessa finestra, con il motore di Safari (WKWebView) al posto di Edge; nome SCN e icona SCN nel Dock,
barra del titolo scura. Se pywebview non c'e', SCN si apre nel browser."""
import os, sys, time, subprocess, threading, ctypes

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 8765
NOWIN = 0x08000000 if os.name == 'nt' else 0
BG = '#0e0e0d'
IS_MAC = sys.platform == 'darwin'
APERTA = time.time()                     # (5.34) da qui le righe del registro sono di questa apertura


def _mac_identity():
    """(4.18) Mac: nel menu e nel Dock SCN, non "Python"; icona SCN; aspetto scuro come l'app (barra del titolo
    compresa). Va fatto prima che pywebview prepari l'app."""
    try:
        from Foundation import NSBundle
        info = NSBundle.mainBundle().infoDictionary()
        if info is not None:
            info['CFBundleName'] = 'SCN'; info['CFBundleDisplayName'] = 'SCN'
    except Exception as e:
        _log(f'nome dell\'app: {e}')
    try:
        from AppKit import NSApplication, NSImage, NSAppearance
        app = NSApplication.sharedApplication()
        icns = os.path.join(HERE, 'scn.icns')
        if os.path.exists(icns):
            img = NSImage.alloc().initWithContentsOfFile_(icns)
            if img is not None: app.setApplicationIconImage_(img)
        dark = NSAppearance.appearanceNamed_('NSAppearanceNameDarkAqua')
        if dark is not None: app.setAppearance_(dark)
    except Exception as e:
        _log(f'icona/aspetto Mac: {e}')


def _log(msg):
    try:
        with open(os.path.join(HERE, 'log.txt'), 'a', encoding='utf-8') as fh:
            fh.write(time.strftime('%Y-%m-%d %H:%M:%S') + '  finestra: ' + msg + '\n')
    except Exception:
        pass


def _version():
    try:
        with open(os.path.join(HERE, 'server.py'), encoding='utf-8') as fh:
            for line in fh:
                if line.startswith('VERSION ='): return line.split("'")[1]
    except Exception:
        pass
    return ''


def _start_engine(hosted):
    py = sys.executable
    args = [py, os.path.join(HERE, 'server.py')] + (['--hosted'] if hosted else [])
    try: os.remove(_porta_f())
    except OSError: pass
    return subprocess.Popen(args, cwd=HERE, creationflags=NOWIN, env=dict(os.environ, SCN_PORTA_F=_porta_f(), SCN_APERTA=str(APERTA)))


def _porta_f():
    import tempfile
    return os.path.join(tempfile.gettempdir(), f'scn_porta_{os.getpid()}.txt')


def _porta():
    """(5.33) la porta del motore di QUESTA finestra: la scrive lui appena e' su. None = non e' ancora partito"""
    try:
        with open(_porta_f()) as f: return int(f.read())
    except (OSError, ValueError): return None


def _colorref(hexcol):
    r, g, b = int(hexcol[1:3], 16), int(hexcol[3:5], 16), int(hexcol[5:7], 16)
    return ctypes.c_uint((b << 16) | (g << 8) | r)


def _paint_titlebar(title):
    """DWM: barra del titolo e bordo del colore dell'app, testo chiaro (Windows 11; su Windows 10 solo tema scuro)."""
    try:
        hwnd = 0
        for _ in range(50):
            hwnd = ctypes.windll.user32.FindWindowW(None, title)
            if hwnd: break
            time.sleep(0.1)
        if not hwnd: return
        dwm = ctypes.windll.dwmapi
        dark = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), 4)          # DWMWA_USE_IMMERSIVE_DARK_MODE
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(_colorref(BG)), 4)        # DWMWA_CAPTION_COLOR (Win11)
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(_colorref('#2a2a28')), 4)  # DWMWA_BORDER_COLOR
        dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(_colorref('#e8e6df')), 4)  # DWMWA_TEXT_COLOR
    except Exception as e:
        _log(f'barra del titolo: {e}')
        return
    _set_icon(hwnd)


ICON = os.path.join(HERE, 'scn.ico')


def _set_icon(hwnd):
    """icona SCN nella barra del titolo, nella barra delle applicazioni e in Alt+Tab (al posto di quella di Python)"""
    try:
        if not os.path.exists(ICON): return
        u = ctypes.windll.user32
        u.LoadImageW.restype = ctypes.c_void_p
        u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
        for kind, size in ((0, u.GetSystemMetrics(49) or 16), (1, u.GetSystemMetrics(11) or 32)):   # piccola, grande
            h = u.LoadImageW(None, ICON, 1, size, size, 0x10)                                        # IMAGE_ICON, LR_LOADFROMFILE
            if h: u.SendMessageW(hwnd, 0x80, kind, h)                                                # WM_SETICON
    except Exception as e:
        _log(f'icona: {e}')


def _version_at(target):
    """(4.24) la versione di SCN che avvia un collegamento (SCN.bat / SCN.exe), o None"""
    import re
    d = os.path.dirname(target)
    for f in (os.path.join(d, 'programma', 'server.py'), os.path.join(d, 'server.py')):
        try:
            m = re.search(r"^VERSION\s*=\s*'([^']+)'", open(f, encoding='utf-8').read(), re.M)
            if m: return tuple(int(x) for x in re.findall(r'\d+', m.group(1)))
        except Exception:
            continue
    return None


def _replace_desktop(old_target):
    """(4.24) il collegamento sul desktop passa a questa copia solo se quello di adesso non avvia piu' niente, avvia una
    copia di prova (dentro _pacchetto) o una versione piu' vecchia. Due copie della stessa versione: resta com'e'."""
    if not old_target or not os.path.exists(old_target): return True
    if '\\_pacchetto\\' in os.path.normcase(old_target): return True
    old_v = _version_at(old_target)
    if old_v is None: return True
    try:
        import re
        m = re.search(r"^VERSION\s*=\s*'([^']+)'", open(os.path.join(HERE, 'server.py'), encoding='utf-8').read(), re.M)
        mine = tuple(int(x) for x in re.findall(r'\d+', m.group(1)))
    except Exception:
        return False
    return mine > old_v


def _shortcuts():
    """collegamento "SCN" con l'icona SCN sul desktop (e, se l'avvio e' SCN.bat, anche nella cartella dell'app).
    Un .bat non puo' avere un'icona sua: il collegamento si'. (4.24) Col pacchetto ordinato l'avvio e' SCN.exe, che
    l'icona ce l'ha gia': nella cartella niente collegamento in piu', sul desktop un collegamento a SCN.exe.
    Se c'e' gia' non lo tocco (il nome o la posizione li puo' cambiare chi lo usa); lo rifaccio solo se manca, se punta
    a un'icona che non c'e' piu' o (3.69) se avvia ancora il file di avvio di prima."""
    if os.name != 'nt': return
    try:
        import win32com.client
        sh = win32com.client.Dispatch('WScript.Shell')
        up = os.path.dirname(HERE)
        exe = next((p for p in ((os.path.join(up, 'SCN.exe') if os.path.basename(HERE).lower() == 'programma' else None),
                                os.path.join(HERE, 'SCN.exe')) if p and os.path.exists(p)), None)
        bat = os.path.join(HERE, 'SCN.bat')
        target = exe or bat
        icon = exe or ICON
        if not (os.path.exists(target) and os.path.exists(icon)): return
        desk = sh.SpecialFolders('Desktop')
        prova = '\\_pacchetto\\' in os.path.normcase(HERE) + '\\'   # (4.24) copia di prova dentro _pacchetto: non tocca il desktop
        folders = ((desk,) if not prova else ()) + (() if exe else (HERE,))
        for folder in folders:
            if not folder or not os.path.isdir(folder): continue
            p = os.path.join(folder, 'SCN.lnk')
            if os.path.exists(p):
                try:
                    old = sh.CreateShortcut(p)
                    if (old.IconLocation.split(',')[0].strip().lower() == icon.lower()
                            and os.path.normcase(old.TargetPath or '') == os.path.normcase(target)): continue
                    if folder == desk and not _replace_desktop(old.TargetPath or ''): continue
                except Exception:
                    continue
            lnk = sh.CreateShortcut(p)
            lnk.TargetPath = target
            lnk.WorkingDirectory = os.path.dirname(target)
            lnk.IconLocation = icon + ',0'
            if not exe: lnk.WindowStyle = 7          # la finestrella nera del .bat parte ridotta a icona
            lnk.Description = 'SCN - film & photo scanner'
            lnk.Save()
            _log(f'collegamento con icona SCN: {p}')
    except Exception as e:
        _log(f'collegamento SCN: {e}')
    _icona_nuova()


def _icona_nuova():
    """(5.07) quando cambia l'icona di SCN (scn.ico o SCN.exe), Windows continua a mostrare quella vecchia nel
    collegamento e nella barra delle applicazioni finche' non rifa' la sua cache delle icone: la prima volta che parte
    una copia con l'icona nuova glielo diciamo noi (SHChangeNotify), una volta sola."""
    if os.name != 'nt': return
    try:
        import hashlib
        up = os.path.dirname(HERE)
        exe = os.path.join(up, 'SCN.exe') if os.path.basename(HERE).lower() == 'programma' else os.path.join(HERE, 'SCN.exe')
        h = hashlib.sha1()
        for f in (ICON, exe):
            if os.path.exists(f):
                with open(f, 'rb') as fh: h.update(fh.read())
        firma = h.hexdigest()
        segno = os.path.join(HERE, '.icona_vista')
        try: prima = open(segno, encoding='ascii').read().strip()
        except Exception: prima = ''
        if prima == firma: return
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x1000, None, None)   # SHCNE_ASSOCCHANGED, SHCNF_FLUSH
        with open(segno, 'w', encoding='ascii') as fh: fh.write(firma)
        _log('icona di SCN nuova: aggiornata la cache delle icone di Windows')
    except Exception as e:
        _log(f'cache icone: {e}')


def _fit_size(w, h):
    """(3.56) la finestra deve stare TUTTA nello schermo (barra delle applicazioni esclusa), anche con lo zoom di Windows
    al 125-150%: prima 980 punti di altezza su uno schermo piccolo tagliavano i tasti SCAN ALL / STOP in fondo.
    -> (larghezza, altezza, massimizza)"""
    if IS_MAC:                                    # (4.18) Mac: lo spazio utile dello schermo (senza Dock e barra dei menu)
        try:
            from AppKit import NSScreen
            f = NSScreen.mainScreen().visibleFrame(); aw, ah = float(f.size.width), float(f.size.height)
            if aw < 400 or ah < 300 or (w <= aw - 16 and h <= ah - 40): return w, h, False
            return int(min(w, aw - 16)), int(min(h, ah - 40)), True
        except Exception:
            return w, h, False
    try:
        class RECT(ctypes.Structure):
            _fields_ = [('l', ctypes.c_long), ('t', ctypes.c_long), ('r', ctypes.c_long), ('b', ctypes.c_long)]
        r = RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)       # SPI_GETWORKAREA, in pixel veri
        try: sc = ctypes.windll.user32.GetDpiForSystem() / 96.0
        except Exception: sc = 1.0
        aw, ah = (r.r - r.l) / sc, (r.b - r.t) / sc                                      # in punti, come la finestra
        if aw < 400 or ah < 300: return w, h, False
        if w <= aw - 16 and h <= ah - 40: return w, h, False
        _log(f'schermo utile {int(aw)}x{int(ah)} punti: la finestra si adatta')
        return int(min(w, aw - 16)), int(min(h, ah - 40)), True
    except Exception:
        return w, h, False


def _engine_call(path, body=b'{}', timeout=1.5):
    """(4.52) una domanda al motore di questa finestra -> dict o None. (5.33) Solo alla SUA porta: prima si provavano 10 porte in fila, e
    su Windows una porta chiusa fa aspettare tutto il tempo dato: 10 secondi di finestra bloccata ("Non risponde") a motore spento"""
    import urllib.request, json as _j
    p_ = _porta()
    if not p_: return None
    try:
        r = urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{p_}{path}', data=body, method='POST',
                                                          headers={'Content-Type': 'application/json'}), timeout=timeout).read()
        return _j.loads(r.decode('utf-8', 'replace') or '{}')
    except Exception:
        return None


_CLOSE = {'asking': False, 'go': False, 't': 0.0, 'proc': None}


# ---------------------------------------------------------------- (5.34) PANNELLI STACCATI
# EDIT, il laboratorio di taglio e gli altri riquadri in una finestra loro (vedi pannelli.py). La pagina chiede con window.pywebview.api
# (_Guscio qui sotto: niente porte, niente rete): dice QUALE pannello, mai che indirizzo aprire. L'indirizzo lo compone window.py, sempre la porta
# del motore di questa finestra. Le finestre staccate si chiudono con quella di SCN; se di la' c'e' qualcosa da salvare lo chiede la loro pagina
_STACCATE = {}                           # pannello -> {'win', 'go': puo' chiudersi, 'chiesto': quando, 'ev': risposta alla domanda, 'resta', 'via' e 'fine': non c'e' piu' (e il motore lo sa), 'icona': ridotta}
_ST_LOCK = threading.Lock()
_PRINC = {'win': None, 'posti': {}}      # la finestra di SCN, e dove stavano le staccate quando si e' chiusa


def _scala():
    """Windows: le finestre si danno in punti, schermi e mouse arrivano in pixel (come in _fit_size)"""
    if os.name != 'nt': return 1.0
    try: return ctypes.windll.user32.GetDpiForSystem() / 96.0 or 1.0
    except Exception: return 1.0


def _schermi():
    """gli schermi che ci sono adesso, in punti dall'alto a sinistra, senza la barra delle applicazioni: [(x, y, w, h)], il principale per primo"""
    if IS_MAC:
        try:
            from AppKit import NSScreen
            S = NSScreen.screens(); H = S[0].frame().size.height; V = [s.visibleFrame() for s in S]
            return [(v.origin.x, H - v.origin.y - v.size.height, v.size.width, v.size.height) for v in V]
        except Exception as e: _log(f'schermi: {e}')
    try:
        import webview
        S = webview.screens; k = _scala(); out = []                    # in pywebview 6 e' un rappresentante: si scorre come un elenco, ma dice di essere anche una funzione
        try: S = list(S)
        except TypeError: S = list(S())
        for s in S:
            f = getattr(s, 'frame', None)
            try: q = (f.X, f.Y, f.Width, f.Height)                      # Windows: lo spazio utile
            except AttributeError: q = (s.x, s.y, s.width, s.height)
            out.append((s.x != 0 or s.y != 0, tuple(v / k for v in q)))
        return [q for _, q in sorted(out, key=lambda t: t[0])]
    except Exception as e: _log(f'schermi: {e}'); return []


def _mouse():
    """dove sta il mouse adesso, in punti, o None"""
    try:
        if IS_MAC:
            from AppKit import NSEvent, NSScreen
            m = NSEvent.mouseLocation(); return m.x, NSScreen.screens()[0].frame().size.height - m.y
        if os.name == 'nt':
            from ctypes import wintypes
            q = wintypes.POINT(); k = _scala()
            return (q.x / k, q.y / k) if ctypes.windll.user32.GetCursorPos(ctypes.byref(q)) else None
    except Exception as e: _log(f'mouse: {e}')
    return None


_QT = []


def _qt_insieme():
    """Linux, finestra Qt: pywebview da' a ogni finestra un archivio del browser suo ma nello stesso posto, e la seconda blocca tutte e due. Le
    staccate usano quello della finestra di SCN (e restano in _QT: quell'archivio tiene un filo verso di loro anche da chiuse)"""
    Q = sys.modules.get('webview.platforms.qt')
    if Q is None or not getattr(Q, 'is_webengine', False): return
    di_scn = _PRINC['win'].native.profile; Q.QWebEngineProfile = lambda *a, **k: di_scn


def _js(win, codice, attesa=2.0):
    """evaluate_js con un limite: una pagina bloccata non tiene fermo nessuno -> la risposta, o None"""
    r = []; f = threading.Event()
    def fa():
        try: r.append(win.evaluate_js(codice))
        except Exception as e: _log(f'pagina staccata: {e}')
        f.set()
    threading.Thread(target=fa, daemon=True).start(); f.wait(attesa); return r[0] if r else None


def _dov_e(st):
    """posizione e misura di una finestra staccata, o {} (ridotta a icona, o gia' andata)"""
    if st['icona']: return {}
    try: w = st['win']; return {'x': w.x, 'y': w.y, 'w': w.width, 'h': w.height}
    except Exception: return {}


def _davanti(win, icona=False):
    try:
        if icona: win.restore()
        win.show(); return True
    except Exception as e: _log(f'finestra davanti: {e}'); return False


def _via_staccata(id_, st):
    """si chiude una finestra staccata: prima si guarda dov'era, e il motore se lo segna"""
    st['go'] = True; st['posto'] = _dov_e(st)
    try: st['win'].destroy(); return True
    except Exception as e: _log(f'chiusura di {id_}: {e}'); return False


def _chiusa_staccata(id_, st):
    """la finestra non c'e' piu', comunque sia andata"""
    import json as _j
    st['via'].set()
    if not _CLOSE['go']: _engine_call('/api/pannelli', _j.dumps({'azione': 'chiusa', 'id': id_, 'finestra': True, 'posto': st.get('posto') or {}}).encode())
    with _ST_LOCK:
        if _STACCATE.get(id_) is st: del _STACCATE[id_]
    st['fine'].set(); st['ev'].set()


def _x_staccata(id_, st):
    """la X di una finestra staccata: come quella di SCN non aspetta mai (qui siamo nel filo delle finestre). La pagina chiude, o chiede se c'e'
    da salvare; una seconda X mentre la pagina non risponde chiude comunque"""
    if st['go'] or _CLOSE['go']: return True
    if st['chiesto']: return time.time() - st['chiesto'] > 1.0
    st['chiesto'] = time.time()
    def chiedi():
        r = _js(st['win'], 'window.staccoX?staccoX():"chiudi"', 600); st['chiesto'] = 0
        if r != 'chiede': _via_staccata(id_, st)
    threading.Thread(target=chiedi, daemon=True).start(); return False


def _staccate_libere():
    """SCN si chiude: ogni finestra staccata dice se ha qualcosa da salvare, e se si' lo chiede. -> False se si e' scelto di restare"""
    for id_, st in list(_STACCATE.items()):
        if not st['win']: continue
        st['ev'].clear(); st['resta'] = False
        if _js(st['win'], 'window.staccoEsce?staccoEsce():""') != 'chiede': continue
        _CLOSE.update(asking='utente', di=st); _davanti(st['win'], st['icona'])
        if not st['ev'].wait(600): continue                        # dieci minuti, come per il laboratorio
        if st['resta']: return False
    return True


def _chiudi_staccate():
    """la finestra di SCN e' chiusa: le altre vanno via con lei. Dove stavano lo si dice al motore insieme a "spegniti" """
    _CLOSE['go'] = True
    vive = [(k, st) for k, st in list(_STACCATE.items()) if st['win']]
    for id_, st in vive: _PRINC['posti'][id_] = _dov_e(st)
    for id_, st in vive: _via_staccata(id_, st)


class _Guscio:
    """quello che la pagina puo' chiedere alla finestra vera. Ogni cosa che arriva si controlla: pannello dell'elenco, numeri dentro uno schermo"""

    def stacca(self, id, posto=None, mouse=None):
        """apre la finestra di un pannello (una sola per pannello). mouse = [dx, dy]: si e' lasciato il pannello qui, preso a dx, dy dal suo angolo"""
        try:
            import webview, pannelli
            if id not in pannelli.ELENCO or _CLOSE['go']: return {'ok': False}
            with _ST_LOCK:
                st = _STACCATE.get(id)
                if st is None: _STACCATE[id] = {'win': None, 'go': False, 'chiesto': 0, 'ev': threading.Event(), 'fine': threading.Event(), 'via': threading.Event(), 'resta': False, 'icona': False}
            if st is not None:
                if not st['go']: return {'ok': st['win'] is not None and _davanti(st['win'], st['icona'])}
                st['fine'].wait(3); return {'ok': False} if _STACCATE.get(id) else self.stacca(id, posto, mouse)      # quella di prima si sta chiudendo
            try: return {'ok': self._crea(webview, pannelli, id, posto, mouse)}
            except Exception:
                with _ST_LOCK: _STACCATE.pop(id, None)
                raise
        except Exception as e: _log(f'pannello {str(id)[:20]!r} non staccato: {e}'); return {'ok': False}

    def _crea(self, webview, pannelli, id_, posto, mouse):
        st = _STACCATE[id_]; porta = _porta(); S = _schermi(); p = pannelli.posto(posto); m = None
        if not porta: raise RuntimeError('il motore non c\'e\'')
        if isinstance(mouse, (list, tuple)) and len(mouse) == 2:
            m = _mouse() or ((p['x'], p['y']) if 'x' in p else None); d = [pannelli.numero(v, 0, 5000) or 0 for v in mouse]
            if m: p.update(x=int(m[0] - d[0]), y=int(m[1] - d[1]))
        elif 'x' not in p:                                         # col tastino, la prima volta: accanto alla finestra di SCN
            try: p.update(x=_PRINC['win'].x + 60, y=_PRINC['win'].y + 60)
            except Exception: pass
        q = pannelli.dentro(id_, p, S, m) or {'w': pannelli.ELENCO[id_][1], 'h': pannelli.ELENCO[id_][2], 'x': None, 'y': None}
        k = {}; _qt_insieme()
        if IS_MAC:                                                 # sul Mac x e y si contano dallo schermo dato: sempre il principale
            try: k['screen'] = next(s for s in webview.screens if s.x == 0 and s.y == 0)
            except Exception: pass
        win = webview.create_window(pannelli.titolo(id_), url=f'http://127.0.0.1:{porta}/?pannello={id_}', js_api=self, width=q['w'], height=q['h'], x=q['x'], y=q['y'],
                                    min_size=(min(pannelli.minimo(id_)[0], q['w']), min(pannelli.minimo(id_)[1], q['h'])), background_color=BG, text_select=False, zoomable=False, **k)
        if win is None: raise RuntimeError('finestra rifiutata')
        if 'webview.platforms.qt' in sys.modules: _QT.append(win)
        st['win'] = win; win.events.closing += (lambda: _x_staccata(id_, st)); win.events.closed += (lambda: _chiusa_staccata(id_, st))
        for ev, si in (('minimized', True), ('restored', False), ('maximized', False)):
            try: e = getattr(win.events, ev); e += (lambda si=si: st.update(icona=si))
            except Exception: pass
        if os.name == 'nt': threading.Thread(target=_paint_titlebar, args=(pannelli.titolo(id_),), daemon=True).start()
        if q['x'] is not None: threading.Thread(target=self._riporta, args=(pannelli, id_, st, S), daemon=True).start()
        if _CLOSE['go']: _via_staccata(id_, st)                    # SCN si e' chiuso mentre nasceva
        return True

    def _riporta(self, pannelli, id_, st, S):
        """a finestra aperta si guarda dov'e' finita davvero: se non sta in uno schermo (zoom diversi fra gli schermi) la si riporta dentro"""
        try:
            time.sleep(.4); p = _dov_e(st); q = pannelli.dentro(id_, p, S) if 'x' in pannelli.posto(p) else None
            if q and not st['go'] and max(abs(q[c] - p[c]) for c in 'xywh') > 40: _log(f'{id_} era fuori dagli schermi: {p} -> {q}'); st['win'].resize(q['w'], q['h']); st['win'].move(q['x'], q['y'])
        except Exception as e: _log(f'posizione di {id_}: {e}')

    def davanti(self, id):
        """porta davanti un pannello staccato, o SCN ('scn')"""
        if id == 'scn': return {'ok': bool(_PRINC['win']) and _davanti(_PRINC['win'], _PRINC.get('icona'))}
        st = _STACCATE.get(id); return {'ok': bool(st and st['win']) and _davanti(st['win'], st['icona'])}

    def chiudi(self, id):
        """la pagina staccata ha finito (chiusa, salvata, rimessa dentro SCN)"""
        st = _STACCATE.get(id); r = bool(st and st['win']) and _via_staccata(id, st)
        if r: st['via'].wait(3)                                    # pywebview risponde alla pagina che ha chiesto: se la finestra se ne sta andando in quel momento la risposta non torna, e il suo filo terrebbe SCN acceso per sempre
        return {'ok': r}

    def resta(self, id):
        """alla domanda "ci sono modifiche" si e' scelto di restare: SCN non si chiude"""
        st = _STACCATE.get(id)
        if st: st['resta'] = True; st['ev'].set()
        return {'ok': bool(st)}


def _posti():
    """il corpo di /api/quit: vuoto come sempre, se non c'erano finestre staccate"""
    import json as _j
    return _j.dumps({'posti': _PRINC['posti']}).encode() if _PRINC['posti'] else b'{}'


def _con_guscio(win):
    """la finestra di SCN: quando si chiude si porta via le staccate"""
    _PRINC['win'] = win
    try:
        win.events.closed += _chiudi_staccate
        for ev, si in (('minimized', True), ('restored', False), ('maximized', False)): e = getattr(win.events, ev); e += (lambda si=si: _PRINC.update(icona=si))
    except Exception as e: _log(f'pannelli staccati: {e}')


def _on_closing(win):
    """(4.52) la X della finestra con il laboratorio aperto e modifiche non salvate: prima si chiede (salva / scarta /
    annulla) dentro SCN; la finestra si chiude dopo la risposta. Ritorna False = non chiudere adesso.
    (5.33) LA X NON ASPETTA MAI: qui siamo nel filo della finestra, e ogni attesa e' una finestra bloccata. Motore spento = si chiude e
    basta; motore acceso = la domanda la fa un altro filo. Una seconda X mentre il motore non risponde chiude comunque"""
    if _CLOSE['go']: return True
    pr = _CLOSE['proc']
    if (pr is not None and pr.poll() is not None) or not _porta(): return True
    if _CLOSE['asking']:
        for st in list(_STACCATE.values()):                        # (5.34) la domanda sta su una finestra staccata, magari su un altro schermo: si riporta davanti
            if st['win'] and _CLOSE['asking'] == 'utente' and _CLOSE.get('di') is st: threading.Thread(target=_davanti, args=(st['win'], st['icona']), daemon=True).start()
        return _CLOSE['asking'] == 'motore' and time.time() - _CLOSE['t'] > 1.0
    _CLOSE.update(asking='motore', t=time.time())

    def _chiudi():
        _CLOSE['go'] = True; _CLOSE['asking'] = False
        try: win.destroy()
        except Exception as e: _log(f'chiusura della finestra: {e}')

    def _ask():
        if _STACCATE and not _staccate_libere(): _CLOSE['asking'] = False; return      # (5.34)
        r = _engine_call('/api/cutlab', b'{"action":"dirty?"}', 2.0) or {}
        if not r.get('dirty'): return _chiudi()
        _CLOSE['asking'] = 'utente'
        try: win.evaluate_js("try{labAskClose(true)}catch(e){}")
        except Exception: pass
        t0 = time.time(); seen = False
        while time.time() - t0 < 600:
            time.sleep(0.4)
            q = _engine_call('/api/cutlab', b'{"action":"dirty?"}', 1.0)
            if q is None or q.get('winclose') or (not seen and time.time() - t0 > 4 and not q.get('asking')):
                break                              # salvato / scartato (o la domanda non si e' vista): si chiude
            if q.get('asking'): seen = True
            elif seen:                             # annullato: la finestra resta aperta
                _CLOSE['asking'] = False; return
        _chiudi()
    threading.Thread(target=_ask, daemon=True).start()
    return False


def _ferma_motore(proc):
    """(5.34) la finestra non parte: il motore appena lanciato si ferma e ne riparte un altro. Non e' una chiusura improvvisa: il suo segno si toglie"""
    try: proc.terminate(); proc.wait(5)
    except Exception: pass
    f = os.path.join(HERE, '.in_corso')
    try:
        with open(f) as fh: suo = fh.read().strip() == str(proc.pid)
        if suo: os.remove(f)
    except OSError: pass


def _watch_engine(proc, win):
    """(4.16) il motore si chiude da solo nei primi secondi (un componente non si carica): lo dico nella schermata.
    (5.32) RESTART AND UPDATE: il motore si spegne e lascia il posto a chi installa, che aspetta anche questa finestra: si chiude"""
    giri = 0
    while True:
        time.sleep(0.2); giri += 1
        rc = proc.poll()
        if rc is None: continue
        if rc == 0:
            try: import aggiorna; via = aggiorna.si_chiude_per_aggiornare()
            except Exception: via = False
            if via:
                _log('SCN si aggiorna: chiudo la finestra'); _CLOSE['go'] = True
                try: win.destroy()
                except Exception as e: _log(f'chiusura per aggiornare: {e}')
            return
        if rc == 75:                               # (5.33) server.aspetta_chi_chiude: quello di prima non se ne va
            _log('la copia di prima non si chiude: SCN non parte'); _CLOSE['go'] = True
            msg = 'The previous SCN is still closing and did not finish. Close this window, wait a minute and open SCN again; if it happens again, restart the computer.'
            try: win.evaluate_js("(function(){var d=document.getElementById('dead');if(d){window.FERMO=1;d.textContent=%r;d.style.display='block'}})()" % msg)
            except Exception: pass
            return
        if giri > 600: return
        try: import aggiorna; aggiorna.motore_morto(rc)    # la versione appena installata non va: torna quella di prima
        except Exception: pass
        _log(f'il motore si e\' chiuso all\'avvio (codice {rc})')
        msg = ('The engine did not start: a component of the package does not load. '
               + ('Close SCN, open it again; if it happens again, send log.txt from the SCN folder in your home folder.' if IS_MAC else
                  'Run DIAGNOSI.bat and send diagnosi.txt; if the zip was not fully extracted, extract it again.'))
        try:
            win.evaluate_js("(function(){var d=document.getElementById('dead');if(d){d.textContent=%r;d.style.display='block'}})()" % msg)
        except Exception:
            pass
        return


def _unblock_dotnet():
    """(4.63) Uno zip scaricato da internet e scompattato con Esplora file marca ogni file come "arrivato da internet"
    (Zone.Identifier). .NET allora rifiuta le DLL di pythonnet ("Failed to resolve Python.Runtime.Loader.Initialize")
    e la finestra di SCN non parte (si apriva quella di Edge). Si toglie il segno solo alle librerie della finestra."""
    if os.name != 'nt': return
    n = 0
    site = os.path.join(sys.prefix, 'Lib', 'site-packages')
    for sub in ('pythonnet', 'clr_loader', 'webview'):
        for root, _d, files in os.walk(os.path.join(site, sub)):
            for f in files:
                if not f.lower().endswith(('.dll', '.exe', '.pyd', '.json', '.config')): continue
                try:
                    os.remove(os.path.join(root, f) + ':Zone.Identifier'); n += 1
                except OSError:
                    pass
    if n: _log(f'sbloccati {n} file della finestra arrivati da internet (Zone.Identifier)')


# (5.05) PRIMO AVVIO SUL MAC: dove vanno le scansioni. Prima finivano sempre in ~/SCN/SCANS, nascoste nella cartella
# Inizio. Qui, prima che parta il motore, SCN chiede (Scrivania, Documenti, Immagini, Download o un'altra cartella) e la
# scelta va in cartella_archivio.txt, la stessa di SCANNER > CHOOSE FOLDER: il motore crea li' la cartella SCANS.
# Sta qui in Python e non nell'avvio dell'app (avvio.sh), che resta identico a quello provato: qualsiasi errore qui
# si scrive nel log e SCN parte come sempre. Non chiede se c'e' gia' una scelta, se e' gia' stato chiesto, o se in ~/SCN
# ci sono gia' foto scansionate (non le si nasconde).
_TESTI = {
    'it': ("Dove vuoi le tue scansioni? SCN ci crea una cartella chiamata SCANS. Puoi cambiarla dopo da SCANNER > CHOOSE FOLDER.",
           "Scegli", "Non ora", ["Scrivania", "Documenti", "Immagini", "Download", "Un'altra cartella..."],
           "Scegli la cartella per le scansioni (SCN ci crea dentro SCANS)",
           "macOS non ha lasciato scrivere SCN in questa cartella:",
           "Scegline un'altra, oppure consenti SCN in Impostazioni di Sistema > Privacy e sicurezza > File e cartelle."),
    'fr': ("Où voulez-vous vos numérisations ? SCN y crée un dossier appelé SCANS. Vous pourrez le changer ensuite dans SCANNER > CHOOSE FOLDER.",
           "Choisir", "Plus tard", ["Bureau", "Documents", "Images", "Téléchargements", "Un autre dossier..."],
           "Choisissez le dossier des numérisations (SCN y crée SCANS)",
           "macOS n'a pas laissé SCN écrire dans ce dossier :",
           "Choisissez-en un autre, ou autorisez SCN dans Réglages Système > Confidentialité et sécurité > Fichiers et dossiers."),
    'es': ("¿Dónde quieres tus escaneos? SCN crea allí una carpeta llamada SCANS. Puedes cambiarla después en SCANNER > CHOOSE FOLDER.",
           "Elegir", "Ahora no", ["Escritorio", "Documentos", "Imágenes", "Descargas", "Otra carpeta..."],
           "Elige la carpeta para los escaneos (SCN crea SCANS dentro)",
           "macOS no ha dejado que SCN escriba en esta carpeta:",
           "Elige otra, o permite SCN en Ajustes del Sistema > Privacidad y seguridad > Archivos y carpetas."),
    'de': ("Wo sollen deine Scans hin? SCN legt dort einen Ordner namens SCANS an. Du kannst das später unter SCANNER > CHOOSE FOLDER ändern.",
           "Auswählen", "Später", ["Schreibtisch", "Dokumente", "Bilder", "Downloads", "Anderer Ordner..."],
           "Wähle den Ordner für die Scans (SCN legt darin SCANS an)",
           "macOS hat SCN nicht erlaubt, in diesen Ordner zu schreiben:",
           "Wähle einen anderen oder erlaube SCN unter Systemeinstellungen > Datenschutz & Sicherheit > Dateien und Ordner."),
    'en': ("Where do you want your scans? SCN creates a folder called SCANS there. You can change it later in SCANNER > CHOOSE FOLDER.",
           "Choose", "Not now", ["Desktop", "Documents", "Pictures", "Downloads", "Another folder..."],
           "Choose the folder for your scans (SCN creates SCANS inside it)",
           "macOS did not let SCN write in this folder:",
           "Choose another one, or allow SCN in System Settings > Privacy & Security > Files and Folders."),
}
_AS_LISTA = """on run argv
  activate
  set L to items 4 thru 8 of argv
  set r to choose from list L with title "SCN" with prompt (item 1 of argv) default items {item 4 of argv} OK button name (item 2 of argv) cancel button name (item 3 of argv)
  if r is false then return ""
  return item 1 of r
end run"""
_AS_ALTRA = """on run argv
  activate
  try
    return POSIX path of (choose folder with prompt (item 1 of argv) default location (path to home folder))
  on error
    return ""
  end try
end run"""
_AS_AVVISO = """on run argv
  activate
  display alert "SCN" message ((item 1 of argv) & return & (item 2 of argv) & return & return & (item 3 of argv)) as warning
end run"""


def _osa(script, *args):
    r = subprocess.run(['/usr/bin/osascript', '-'] + list(args), input=script.encode('utf-8'), capture_output=True, timeout=1800)
    return r.stdout.decode('utf-8', 'replace').strip()


def _mac_chiedi_cartella():
    # (5.34) la scelta e l'archivio stanno dove li cerca core.BASE: accanto a "programma", se il programma e' li' dentro (i sorgenti presi
    # da GitHub). Nell'app per Mac la cartella non si chiama cosi' e non cambia niente
    base = os.path.dirname(HERE) if os.path.basename(HERE).lower() == 'programma' else HERE
    cfg = os.path.join(base, 'cartella_archivio.txt')
    segno = os.path.join(HERE, '.cartella_chiesta')
    try:
        if os.path.exists(segno): return
        with open(cfg, encoding='utf-8') as fh:
            if fh.read().strip(): return
    except FileNotFoundError:
        pass
    except Exception as e:
        _log(f'cartella delle scansioni: {e}'); return
    for d in (os.path.join(base, 'SCANSIONI', 'pronte'), os.path.join(base, 'SCANS', 'cut')):
        try:
            if any(n.lower().endswith(('.png', '.tif', '.tiff', '.jpg', '.jpeg', '.jxl')) for n in os.listdir(d)): return
        except Exception:
            pass
    lingua = 'en'
    try:
        out = subprocess.run(['/usr/bin/defaults', 'read', '-g', 'AppleLanguages'], capture_output=True, timeout=10).stdout.decode('utf-8', 'replace')
        for riga in out.splitlines():
            x = riga.strip().strip('",()').strip()
            if x: lingua = x[:2].lower(); break
    except Exception:
        pass
    q, ok, no, voci, qa, err, err2 = _TESTI.get(lingua, _TESTI['en'])
    casa = os.path.expanduser('~')
    dove = dict(zip(voci, [os.path.join(casa, 'Desktop'), os.path.join(casa, 'Documents'), os.path.join(casa, 'Pictures'),
                           os.path.join(casa, 'Downloads'), None]))
    for _ in range(3):
        scelta = _osa(_AS_LISTA, q, ok, no, *voci)
        if scelta not in dove:
            _log('cartella delle scansioni: non scelta (restano in ' + HERE + ')'); return
        p = dove[scelta] or _osa(_AS_ALTRA, qa).rstrip('/')
        if not p: continue
        try:
            import layout, tempfile
            os.makedirs(p, exist_ok=True)
            # La prima creazione e' una scelta esplicita, ai successivi avvii la cartella deve esserci.
            radice, _ = layout.choose(p, chosen=True)
            if not os.path.isdir(radice): os.mkdir(radice)
            with tempfile.NamedTemporaryFile(dir=radice, prefix='.scn_prova_') as prova:
                prova.write(b'SCN')
        except Exception as e:
            _log(f'cartella delle scansioni non scrivibile: {p} ({e})')
            try: _osa(_AS_AVVISO, err, p, err2)
            except Exception: pass
            continue
        with open(cfg, 'w', encoding='utf-8') as fh: fh.write(p)
        open(segno, 'w').close()
        _log('cartella delle scansioni scelta: ' + p)
        return
    _log('cartella delle scansioni: tre tentativi non riusciti (restano in ' + HERE + ')')


def _lingua():
    try: import lingua; return lingua.attuale()      # (5.32)
    except Exception: return 'en'


_UNICA = []


def _finestre(u, k, titolo='SCN'):
    """le finestre di questo SCN gia' aperte: stesso titolo e stesso Python (una cartella di nome "SCN" aperta in Esplora file non conta)"""
    from ctypes import wintypes as T
    PROC = ctypes.WINFUNCTYPE(T.BOOL, T.HWND, T.LPARAM); trovate = []; io_ = {os.path.normcase(os.path.abspath(x)) for x in (sys.executable, getattr(sys, '_base_executable', None)) if x}
    u.GetWindowTextW.argtypes = [T.HWND, T.LPWSTR, ctypes.c_int]; u.GetWindowThreadProcessId.argtypes = [T.HWND, ctypes.POINTER(T.DWORD)]
    u.IsWindowVisible.argtypes = [T.HWND]; u.EnumWindows.argtypes = [PROC, T.LPARAM]
    k.OpenProcess.argtypes = [T.DWORD, T.BOOL, T.DWORD]; k.OpenProcess.restype = T.HANDLE; k.CloseHandle.argtypes = [T.HANDLE]
    k.QueryFullProcessImageNameW.argtypes = [T.HANDLE, T.DWORD, T.LPWSTR, ctypes.POINTER(T.DWORD)]
    def una(h, _):
        b = ctypes.create_unicode_buffer(64); u.GetWindowTextW(h, b, 64)
        if b.value != titolo or not u.IsWindowVisible(h): return True
        pid = T.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == os.getpid(): return True
        p = k.OpenProcess(0x1000, False, pid.value)                    # PROCESS_QUERY_LIMITED_INFORMATION
        if p:
            n = T.DWORD(1024); e = ctypes.create_unicode_buffer(1024)
            if k.QueryFullProcessImageNameW(p, 0, e, ctypes.byref(n)) and os.path.normcase(e.value) in io_: trovate.append(h)
            k.CloseHandle(p)
        return True
    u.EnumWindows(PROC(una), 0); return trovate


def _gia_aperta():
    """(5.33) UNA FINESTRA SOLA (Windows). Con due clic di troppo sull'icona si aprivano due finestre sullo stesso motore: chiudendone una il
    motore si spegneva e l'altra restava li' senza rispondere piu'. La seconda volta adesso si porta davanti quella che c'e' -> True.
    Se la prima sta ancora partendo si aspetta un attimo; se non si trova (si sta chiudendo) si parte come sempre"""
    if os.name != 'nt': return False
    import hashlib
    from ctypes import wintypes as T
    k = ctypes.WinDLL('kernel32', use_last_error=True); u = ctypes.WinDLL('user32', use_last_error=True)
    k.CreateMutexW.argtypes = [ctypes.c_void_p, T.BOOL, T.LPCWSTR]; k.CreateMutexW.restype = T.HANDLE
    nome = 'Local\\SCN_finestra_' + hashlib.md5(os.path.normcase(HERE).encode('utf-8', 'replace')).hexdigest()[:16]; k.CloseHandle.argtypes = [T.HANDLE]
    def mio():                                                         # True = nessun altro SCN aperto (il segno si tiene finche' questo processo vive)
        h = k.CreateMutexW(None, False, nome); c_era = ctypes.get_last_error() == 183      # ERROR_ALREADY_EXISTS
        if h and c_era: k.CloseHandle(h)
        elif h: _UNICA.append(h)
        return not c_era
    if mio(): return False
    u.IsIconic.argtypes = [T.HWND]; u.ShowWindow.argtypes = [T.HWND, ctypes.c_int]; u.SetForegroundWindow.argtypes = [T.HWND]
    for _ in range(20):
        v = _finestre(u, k)
        if v:
            if u.IsIconic(v[0]): u.ShowWindow(v[0], 9)                 # SW_RESTORE
            u.SetForegroundWindow(v[0]); return True
        time.sleep(.2)
        if mio(): return False                                         # quello di prima ha finito di chiudersi: si parte
    h = k.CreateMutexW(None, False, nome)                              # (5.33) si parte lo stesso (il motore aspetta che l'altro finisca), col segno: un altro clic trova questa finestra
    if h: _UNICA.append(h)
    return False


def main():
    try:                                                   # (5.32) prima di tutto: si sta aggiornando, o l'aggiornamento si e' interrotto a meta'?
        import aggiorna
        if aggiorna.in_corso(): _log('SCN si sta aggiornando (o rimette la versione di prima): si riapre da solo appena finito'); return
    except Exception as e: _log(f'aggiornamento: {e}')
    try:
        if _gia_aperta(): _log('SCN e\' gia\' aperto: porto davanti la sua finestra'); return
    except Exception as e: _log(f'finestra gia\' aperta?: {e}')
    # (5.05) Mac, primo avvio: prima chiede dove vanno le scansioni (il motore legge la scelta quando parte)
    if IS_MAC:
        try: _mac_chiedi_cartella()
        except Exception as e: _log(f'domanda sulla cartella delle scansioni non riuscita ({e}): SCN parte come sempre')
    # (4.16) il motore parte PRIMA di tutto il resto: carica numpy e OpenCV mentre qui si prepara la finestra
    t0 = time.time()
    proc = _CLOSE['proc'] = _start_engine(hosted=True)
    try: _unblock_dotnet()
    except Exception as e: _log(f'sblocco librerie: {e}')
    try:
        import webview
    except Exception as e:
        _log(f'pywebview non disponibile ({e}): finestra Edge')
        _ferma_motore(proc)
        _start_engine(hosted=False)
        return
    ver = _version()
    if IS_MAC: _mac_identity()
    threading.Thread(target=_shortcuts, daemon=True).start()
    try:   # finestra raggruppata come app SCN nella barra delle applicazioni, non come "Python"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('CRIT.SCN')
    except Exception:
        pass
    # la schermata di caricamento va passata come HTML (un file:// con parametri non viene trovato da WebView2)
    try:
        with open(os.path.join(HERE, 'splash.html'), encoding='utf-8') as fh: html = fh.read()
    except Exception:
        html = '<body style="background:#0e0e0d"></body>'
    html = html.replace("new URLSearchParams(location.search)", f"new URLSearchParams('ports={PORT}-{PORT + 9}&v={ver}&l={_lingua()}')")
    title = 'SCN'
    W, H, big = _fit_size(1560, 980)
    try:
        win = webview.create_window(title, html=html, width=W, height=H, min_size=(min(1100, W), min(700, H)), background_color=BG,
                                    text_select=False, zoomable=False, maximized=big, js_api=_Guscio())
    except TypeError:          # pywebview vecchio: senza 'maximized'
        win = webview.create_window(title, html=html, width=W, height=H, min_size=(min(1100, W), min(700, H)), background_color=BG,
                                    text_select=False, zoomable=False, js_api=_Guscio())
    _con_guscio(win)                                          # (5.34)
    if os.name == 'nt': threading.Thread(target=_paint_titlebar, args=(title,), daemon=True).start()
    threading.Thread(target=_watch_engine, args=(proc, win), daemon=True).start()
    try: win.events.closing += (lambda: _on_closing(win))     # (4.52) chiede prima di perdere le modifiche del laboratorio
    except Exception as e: _log(f'chiusura con domanda non disponibile ({e})')
    _log(f'finestra pronta in {time.time() - t0:.1f} s')
    storage = os.path.join(HERE, '.finestra_wv')
    try:
        webview.start(gui='edgechromium' if os.name == 'nt' else None, private_mode=False, storage_path=storage)
    except Exception as e:
        _log(f'la finestra non parte ({e}): ' + ('browser' if IS_MAC else 'finestra Edge'))
        _ferma_motore(proc)
        _start_engine(hosted=False)
        return
    # (4.33) finestra chiusa con la X: SCN si spegne del tutto (motore, aiutanti, ponte dello scanner), subito
    _log('chiusa dall\'utente: spengo SCN')
    if proc.poll() is None:
        try: import aggiorna; aggiorna.chiusa_da_chi_usa()
        except Exception: pass
    # (5.33) solo al motore di questa finestra: le altre 9 porte costavano 1,5 secondi l'una, e a finestra chiusa SCN restava li' a chiudersi
    t0 = time.time(); ok = False
    while proc.poll() is None and time.time() - t0 < 6 and not ok:
        ok = _engine_call('/api/quit', _posti(), 1.5) is not None
        if not ok: time.sleep(.3)
    try:
        proc.wait(timeout=150 if ok else 15)          # (4.52) un salvataggio del laboratorio in corso finisce prima (max ~2 minuti)
    except Exception:
        try: proc.kill()
        except Exception: pass
    try: os.remove(_porta_f())
    except OSError: pass
    _log(f'SCN spento in {time.time() - t0:.1f} s')


if __name__ == '__main__':
    main()
