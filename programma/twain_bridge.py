# SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-or-later
"""SCN - ponte TWAIN a 32 bit (gira con il Python a 32 bit nella cartella py32 dell'app).

Serve per gli scanner il cui driver completo esiste solo come TWAIN a 32 bit (es. Epson Scan del V600):
cosi' si puo' accendere la luce del coperchio (unita' trasparenze) senza aprire il programma del produttore.

Uso:  python.exe twain_bridge.py list
      python.exe twain_bridge.py scan <uscita senza estensione> <dpi> <film 1/0> [sorgente] [ui 0/1] [zone l,t,r,b;l,t,r,b...]
      python.exe twain_bridge.py limits [sorgente]   (massimi dpi veri per zona)
Stampa una riga JSON con il risultato.
"""
import sys, os, json, ctypes, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def hidden_window():
    try:
        u = ctypes.windll.user32
        u.CreateWindowExW.restype = ctypes.c_void_p
        h = u.CreateWindowExW(0, 'STATIC', 'SCN TWAIN', 0, 0, 0, 0, 0, None, None, None, None)
        return int(h or 0)
    except Exception:
        return 0


GUARD = {'popups': []}
NOCOMM_KEYS = ('comunicare', 'communicate', 'communiquer', 'kommunizier', 'comunicar', 'kommunikation')
STOP = {'level': 0}
_PARENT = {'h': None}


class StopNow(Exception):
    """Richiesta di fermarsi subito: chiudo la passata in modo pulito (lo scanner non resta a meta')."""


def stop_init():
    """SCN mi passa il suo numero di processo: se si chiude (anche di colpo) me ne accorgo e mi fermo per bene."""
    try:
        pid = int(os.environ.get('CRIT_PARENT') or 0)
        if pid:
            k = ctypes.WinDLL('kernel32')
            k.OpenProcess.restype = ctypes.c_void_p
            k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
            _PARENT['h'] = k.OpenProcess(0x00100000, 0, pid)          # SYNCHRONIZE
    except Exception:
        _PARENT['h'] = None


def stop_level():
    """0 = avanti, 1 = fermati dopo questa zona, 2 = interrompi adesso (sempre in modo pulito)."""
    lv = STOP['level']
    f = os.environ.get('CRIT_STOP')
    try:
        if f and os.path.exists(f):
            with open(f) as fh: t = fh.read().strip()
            lv = max(lv, 2 if t == '2' else 1)
    except Exception:
        pass
    if _PARENT['h'] is None and os.name != 'nt' and os.environ.get('CRIT_PARENT'):
        try: os.kill(int(os.environ['CRIT_PARENT']), 0)
        except OSError: lv = 2
    if _PARENT['h']:
        try:
            k = ctypes.WinDLL('kernel32')
            k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            if k.WaitForSingleObject(_PARENT['h'], 0) == 0: lv = 2          # SCN non c'e' piu'
        except Exception:
            pass
    STOP['level'] = lv
    return lv


def popup_guard(only_comm=False):
    """Sicura: qualunque problema della guardia non deve mai fermare la scansione."""
    try:
        _popup_guard(only_comm)
    except Exception as e:
        GUARD['guard_error'] = f'{type(e).__name__} {e}'


def _popup_guard(only_comm=False):
    """Il driver Epson, quando qualcosa non va, apre un avviso e resta fermo finche' qualcuno preme OK.
    Lo intercetto nel momento in cui compare (aggancio agli eventi di Windows), lo nascondo, premo OK e passo il testo
    a SCN, che lo spiega a modo suo. Le finestre di avanzamento (con la barra) non le tocco mai.
    only_comm: con la finestra Epson aperta (ui) chiudo solo l'avviso di comunicazione."""
    import threading, time
    from ctypes import wintypes as W
    try:
        u = ctypes.WinDLL('user32')
    except Exception:
        return
    ENUM = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    HOOK = ctypes.WINFUNCTYPE(None, W.HANDLE, W.DWORD, W.HWND, W.LONG, W.LONG, W.DWORD, W.DWORD)
    u.EnumWindows.argtypes = [ENUM, W.LPARAM]; u.EnumChildWindows.argtypes = [W.HWND, ENUM, W.LPARAM]
    for f in ('GetWindowTextLengthW', 'IsWindowVisible', 'IsWindow', 'GetDlgCtrlID'): getattr(u, f).argtypes = [W.HWND]
    u.PostMessageW.restype = W.BOOL
    u.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]; u.GetClassNameW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
    u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    u.ShowWindow.argtypes = [W.HWND, ctypes.c_int]
    u.GetAncestor.argtypes = [W.HWND, W.UINT]; u.GetAncestor.restype = W.HWND
    u.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
    u.SendMessageTimeoutW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPVOID, W.UINT, W.UINT, ctypes.POINTER(ctypes.c_size_t)]
    u.SetWinEventHook.argtypes = [W.DWORD, W.DWORD, W.HMODULE, HOOK, W.DWORD, W.DWORD, W.DWORD]
    u.SetWinEventHook.restype = W.HANDLE
    u.MsgWaitForMultipleObjects.argtypes = [W.DWORD, ctypes.c_void_p, W.BOOL, W.DWORD, W.DWORD]
    u.PeekMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT]
    u.TranslateMessage.argtypes = [ctypes.POINTER(W.MSG)]; u.DispatchMessageW.argtypes = [ctypes.POINTER(W.MSG)]
    me = os.getpid(); seen = {}; hidden = set()

    def klass(h):
        b = ctypes.create_unicode_buffer(80); u.GetClassNameW(h, b, 80); return b.value or ''

    def caption(h):
        n = u.GetWindowTextLengthW(h)
        b = ctypes.create_unicode_buffer(n + 2); u.GetWindowTextW(h, b, n + 1); return b.value or ''

    def gettext(h):
        # WM_GETTEXT funziona anche sui controlli di un altro processo (GetWindowText no)
        b = ctypes.create_unicode_buffer(1024); r = ctypes.c_size_t(0)
        if u.SendMessageTimeoutW(h, 0x000D, 1024, ctypes.cast(b, W.LPVOID), 0x0002, 300, ctypes.byref(r)):
            return b.value or ''
        return ''

    def press(h, btn):
        bid = u.GetDlgCtrlID(btn) if btn else 1
        u.PostMessageW(h, 0x0111, bid & 0xFFFF, btn or 0)                    # WM_COMMAND: come premere il tasto

    def check(h):
        try:
            if not h or not u.IsWindow(h): return
            if h in hidden:                                                      # avanzamento gia' nascosto: se riappare
                if u.IsWindowVisible(h): u.ShowWindow(h, 0)                      # lo rinascondo, nient'altro
                return
            if h in seen:
                t0, btn = seen[h]
                if time.time() - t0 > 2.0:                                   # non si e' chiuso: insisto, poi WM_CLOSE
                    press(h, btn); u.PostMessageW(h, 0x0010, 0, 0); seen[h] = (time.time(), btn)
                return
            if klass(h) != '#32770' or u.GetAncestor(h, 2) != h: return
            pid = W.DWORD(0); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            cap = caption(h)
            if pid.value != me and 'epson' not in cap.lower(): return
            texts, buttons, progress = [], [], False

            def child(c, _):
                nonlocal progress
                k = klass(c).lower()
                if 'progress' in k: progress = True
                t = gettext(c).strip()
                if k == 'button': buttons.append((c, t.replace('&', '').strip().lower()))
                elif t: texts.append(t)
                return True
            u.EnumChildWindows(h, ENUM(child), 0)
            if progress:
                # finestra "Progressione" del driver: la nascondo e basta (mai premere Annulla), l'avanzamento e' in SCN
                if not (only_comm or GUARD.get('ui')):
                    hidden.add(h); u.ShowWindow(h, 0)
                return
            if not buttons: return
            if len(buttons) == 1: btn = buttons[0][0]
            else:
                btn = next((c for c, t in buttons if t in ('ok', 'chiudi', 'close')), None)
                if btn is None: return                                           # una domanda (si/no): non decido io
            text = ' '.join(texts)[:400]
            comm = any(k in text.lower() for k in NOCOMM_KEYS)
            if (only_comm or GUARD.get('ui')) and not comm: return
            seen[h] = (time.time(), btn)
            u.ShowWindow(h, 0)                                                   # sparisce subito
            press(h, btn)
            if comm: GUARD['no_comm'] = text
            GUARD['popups'].append(text)
            say(popup=text, comm=comm)
        except Exception:
            pass

    def sweep():
        try: u.EnumWindows(ENUM(lambda h, _: (check(h), True)[1]), 0)
        except Exception: pass

    def on_event(hook, event, hwnd, id_obj, id_child, thread, t):
        if id_obj == 0 and hwnd: check(hwnd)                                     # OBJID_WINDOW

    def loop():
        cb = HOOK(on_event)
        try: u.SetWinEventHook(0x8002, 0x8002, None, cb, 0, 0, 0)               # EVENT_OBJECT_SHOW, tutti i processi
        except Exception: pass
        msg = W.MSG()
        while True:
            try:
                u.MsgWaitForMultipleObjects(0, None, False, 250, 0x04FF)
                while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    u.TranslateMessage(ctypes.byref(msg)); u.DispatchMessageW(ctypes.byref(msg))
            except Exception:
                time.sleep(0.25)
            sweep()                                                              # rete di sicurezza
    threading.Thread(target=loop, daemon=True).start()

# (5.33) le marche, dal nome o dalla linea di prodotto: 'Samsung Scanner Class Driver' non ha il modello nel nome, ma non e' mai un Epson
BRANDS = {'epson': 'epson|perfection|expression|workforce', 'canon': 'canon|canoscan|lide|pixma|sensys', 'hp': r'\bhp\b|hewlett|scanjet|officejet|laserjet|deskjet',
          'plustek': 'plustek|opticfilm|opticbook', 'fujitsu': 'fujitsu|scansnap', 'nikon': 'nikon|coolscan', 'konica': 'konica|minolta',
          'microtek': 'microtek|scanmaker', **{b: b for b in ('samsung', 'brother', 'ricoh', 'xerox', 'kodak', 'lexmark', 'kyocera', 'sharp', 'mustek',
                                                             'avision', 'panasonic', 'reflecta', 'visioneer', 'pantum', 'toshiba')}}


def brands(name):
    import re
    return {b for b, rx in BRANDS.items() if re.search(rx, (name or '').lower())}


def _models(name):
    """i modelli in un nome, come (lettere, numero): 'EPSON Perfection V800/V850' -> {('V', '800'), ('V', '850')}"""
    import re
    n = re.sub(r'(?i)\b(32|64)[- ]?bits?\b|\b(usb|lpt|com|twain|wia)[-_ ]?\d+\b', ' ', name or '')
    return {(p.upper(), d) for p, d in re.findall(r'(?<![A-Za-z0-9.])((?:[A-Za-z]{1,2} )?|[A-Za-z]*-?)(\d{2,})(?!\.?\d)', n)
            for p in [re.sub('[^A-Za-z]', '', p)]}


def same_model(a, b):
    """(5.33) stesso numero e lettere che non si contraddicono: V600 = 'Perfection V600 Photo', ma non XP-600"""
    return any(d == e and (not p or not q or p.endswith(q) or q.endswith(p)) for p, d in _models(a) for q, e in _models(b))


def is_other(want, n):
    """(5.33) il driver n e' di sicuro di un altro scanner? (marca diversa, o modello diverso)"""
    bw, bn = brands(want), brands(n)
    return bool(bw and bn and not bw & bn) or bool(_models(want) and _models(n) and not same_model(want, n))


def is_same(want, n):
    """(5.33) il driver n e' di sicuro di questo scanner? Stesso modello, o stessa marca quando uno dei due nomi non dice il modello"""
    return not is_other(want, n) and (same_model(want, n) or bool(brands(want) & brands(n)))


def rank_sources(names, want=None, last=None):
    """(5.31) quali driver TWAIN provare, in ordine, per lo scanner scelto in SCN (want = il suo nome in Windows).
    Prima si prendeva il primo con 'epson' nel nome: con una stampante Epson collegata insieme allo scanner si apriva
    quello della stampante. Adesso: quelli con lo stesso modello; se nessuno ha il modello nel nome, quello che ha gia'
    funzionato (last) e quelli generici. MAI il driver di un altro modello, ne' (5.33) di un'altra marca: lista vuota = nessuno."""
    real = [n for n in names if 'wia' not in n.lower() and 'freeimage' not in n.lower() and 'software scanner' not in n.lower()]
    def order(n):
        l = n.lower()
        return (0 if want and l == want.lower() else 1, 0 if 'perfection' in l else 1, 0 if 'epson' in l else 1)
    if not want: return sorted(real, key=order) or list(names)
    real = [n for n in real if not is_other(want, n)]
    same = [n for n in real if same_model(want, n)]
    if same: return sorted(same, key=order)
    out = [last] if last and last in real else []
    return out + sorted((n for n in real if n not in out), key=order)


def film_light(src, T):
    """(5.33) il driver ha la luce della pellicola? True / False = lo dichiara lui, None = non si capisce"""
    try: v = src.get_capability(T.ICAP_LIGHTPATH)
    except Exception as e: return False if type(e).__name__ in ('CapUnsupported', 'BadCapability') else None
    def lista(x):
        if isinstance(x, list): return x
        return next((l for l in map(lista, x) if l), None) if isinstance(x, tuple) else None
    v = lista(v)
    return T.TWLP_TRANSMISSIVE in v if v else None


def open_best(sm, want=None):
    """apre il driver giusto -> (sorgente, nome, tutti i nomi). Se due driver sono dello stesso scanner (Epson Scan ed
    Epson Scan 2) e il primo non riesce ad aprirlo, si prova l'altro."""
    names = list(sm.source_list)
    cand = rank_sources(names, want or os.environ.get('SCN_TWAIN_WANT'), os.environ.get('SCN_TWAIN_LAST'))
    GUARD['sources'] = names; GUARD['tried'] = []
    err = None
    for n in cand:
        GUARD['tried'].append(n)
        try:
            src = sm.open_source(n)
            if err is not None:                       # il primo non rispondeva, questo si': l'avviso di prima non conta piu'
                GUARD['no_comm'] = None; del GUARD['popups'][:]
            return src, n, names
        except Exception as e:
            err = e
    if err is not None: raise err
    return None, None, names


def cur(src, cap):
    try:
        v = src.get_capability_current(cap)
        return v[1] if isinstance(v, tuple) and len(v) == 2 else v
    except Exception as e:
        return f'? {type(e).__name__}'


def setcap(src, cap, typ, val, log):
    """Imposta e RILEGGE: CheckStatus vuol dire 'accettato ma cambiato', quindi conta il valore riletto."""
    import twain
    ok = True
    try:
        src.set_capability(cap, typ, val)
    except twain.exceptions.CheckStatus:
        pass
    except Exception as e:
        log.append(f'cap {cap}={val}: rifiutata ({type(e).__name__} {e})'); ok = False
    now = cur(src, cap)
    if not ok or (isinstance(now, (int, float)) and abs(float(now) - float(val)) > 0.5):
        log.append(f'cap {cap}: chiesto {val}, ora {now}')
        return False
    return True


# ------------------------------------------------------------------ 48 bit: trasferimento a buffer di memoria
# Documentazione Epson del driver TWAIN: il trasferimento "native" non puo' dare 48 bit (16 per canale);
# serve il buffered memory (TWSX_MEMORY), impostato PRIMA della profondita'. ICAP_BITDEPTH su Epson e' per canale (16)
# nelle versioni fino a 3.9.0, totale (48) dalla 3.9.1: li provo tutti e due.
import struct
import ctypes as ct


class TW_SETUPMEMXFER(ct.Structure):
    _pack_ = 2
    _fields_ = [('MinBufSize', ct.c_uint32), ('MaxBufSize', ct.c_uint32), ('Preferred', ct.c_uint32)]


class TW_MEMORY(ct.Structure):
    _pack_ = 2
    _fields_ = [('Flags', ct.c_uint32), ('Length', ct.c_uint32), ('TheMem', ct.c_void_p)]


class TW_IMAGEMEMXFER(ct.Structure):
    _pack_ = 2
    _fields_ = [('Compression', ct.c_uint16), ('BytesPerRow', ct.c_uint32), ('Columns', ct.c_uint32), ('Rows', ct.c_uint32),
                ('XOffset', ct.c_uint32), ('YOffset', ct.c_uint32), ('BytesWritten', ct.c_uint32), ('Memory', TW_MEMORY)]


def tiff_finish(fh, W, H, spp, bps, dpi, data_len):
    """Scrive l'IFD in fondo al file (dati gia' scritti dall'offset 8) e aggiorna l'intestazione. TIFF non compresso, Intel."""
    fh.seek(0, 2)
    ifd = fh.tell()
    if ifd % 2: fh.write(b'\0'); ifd += 1
    tags = []
    extra = bytearray()
    n_tags = 12
    extra_off = ifd + 2 + n_tags * 12 + 4

    def add_extra(b):
        off = extra_off + len(extra); extra.extend(b)
        if len(extra) % 2: extra.extend(b'\0')
        return off
    bps_val = struct.pack('<HHH', bps, bps, bps) if spp == 3 else None
    r = int(round(dpi * 10000))
    tags.append((256, 4, 1, W)); tags.append((257, 4, 1, H))
    tags.append((258, 3, spp, add_extra(bps_val) if spp == 3 else bps))
    tags.append((259, 3, 1, 1)); tags.append((262, 3, 1, 2 if spp == 3 else 1))
    tags.append((273, 4, 1, 8)); tags.append((277, 3, 1, spp)); tags.append((278, 4, 1, H))
    tags.append((279, 4, 1, data_len))
    tags.append((282, 5, 1, add_extra(struct.pack('<II', r, 10000))))
    tags.append((283, 5, 1, add_extra(struct.pack('<II', r, 10000))))
    tags.append((296, 3, 1, 2))
    out = struct.pack('<H', len(tags))
    for t, typ, cnt, val in sorted(tags):
        if typ == 3 and cnt == 1: out += struct.pack('<HHIHH', t, typ, cnt, val, 0)
        else: out += struct.pack('<HHII', t, typ, cnt, val)
    out += struct.pack('<I', 0)
    fh.write(out); fh.write(bytes(extra))
    fh.seek(4); fh.write(struct.pack('<I', ifd))


PROG = {'k': 0}


def _rm(path):
    try: os.remove(path)
    except Exception: pass


def abort_xfer(src, log, why=''):
    """Chiude la passata in corso come prevede TWAIN (fine immagine + niente in coda): lo scanner smette di leggere,
    il carrello torna a casa e il driver resta pronto. Mai chiudere il ponte a forza nel mezzo: lo scanner resta bloccato."""
    try:
        if src._end_xfer(): src._end_all_xfers()
        log.append(f'passata chiusa in modo pulito ({why})')
    except Exception as e:
        log.append(f'chiusura passata ({why}): {type(e).__name__} {e}')


def mem_transfer(src, T, path, dpi, log):
    """Riceve l'immagine a blocchi (DAT_IMAGEMEMXFER) e la scrive subito su disco come TIFF: niente immagine intera in RAM.
    Blocchi grandi (meno chiamate al driver: lo scanner non deve mai fermarsi ad aspettarci) e avanzamento riga per riga."""
    import time
    info = dict(src.image_info)
    W, H = int(info['ImageWidth']), int(info['ImageLength'])
    spp = max(1, int(info.get('SamplesPerPixel') or 3)); bpp_bits = int(info.get('BitsPerPixel') or 24)
    bps = bpp_bits // spp; Bpp = bpp_bits // 8
    setup = TW_SETUPMEMXFER()
    src._call(T.DG_CONTROL, T.DAT_SETUPMEMXFER, T.MSG_GET, ct.byref(setup))
    lo = setup.MinBufSize if setup.MinBufSize not in (0, 0xFFFFFFFF) else 64 * 1024
    hi = setup.MaxBufSize if setup.MaxBufSize not in (0, 0xFFFFFFFF) else 8 << 20
    pref = setup.Preferred if setup.Preferred not in (0, 0xFFFFFFFF) else 1 << 20
    size = max(lo, min(hi, max(pref, 4 << 20)))           # ~4 MB a blocco, dentro i limiti del driver
    buf = ct.create_string_buffer(size)
    rows_done = 0; t_last = 0.0; t0 = time.time(); t_first = None
    aborted = None
    fh = open(path, 'wb')
    try:
        fh.write(b'II*\0' + struct.pack('<I', 0))
        while True:
            if stop_level() >= 2:
                aborted = 'stop'; break
            mx = TW_IMAGEMEMXFER()
            mx.Memory.Flags = T.TWMF_APPOWNS | T.TWMF_POINTER; mx.Memory.Length = size
            mx.Memory.TheMem = ct.cast(buf, ct.c_void_p)
            rv = src._call(T.DG_IMAGE, T.DAT_IMAGEMEMXFER, T.MSG_GET, ct.byref(mx),
                           (T.TWRC_SUCCESS, T.TWRC_XFERDONE, T.TWRC_CANCEL))
            if rv == T.TWRC_CANCEL:
                aborted = 'driver'; break
            if mx.Rows and mx.Columns:
                if t_first is None: t_first = time.time()
                if W <= 0: W = mx.Columns
                line = mx.Columns * Bpp; n = mx.Rows * mx.BytesPerRow
                raw = ct.string_at(buf, n)
                if mx.XOffset == 0 and mx.Columns == W and mx.BytesPerRow == line:
                    fh.seek(8 + mx.YOffset * W * Bpp); fh.write(raw)          # righe intere: un solo blocco
                else:
                    for r in range(mx.Rows):
                        fh.seek(8 + ((mx.YOffset + r) * W + mx.XOffset) * Bpp)
                        fh.write(raw[r * mx.BytesPerRow: r * mx.BytesPerRow + line])
                rows_done = max(rows_done, mx.YOffset + mx.Rows)
                now = time.time()
                if H > 0 and now - t_last > 0.7:
                    t_last = now; say(row=round(min(1.0, rows_done / H), 4), k=PROG['k'])
            if rv == T.TWRC_XFERDONE: break
        if not aborted:
            if H <= 0: H = rows_done
            tiff_finish(fh, W, H, spp, bps, dpi, W * H * Bpp)
    except BaseException as e:
        aborted = aborted or f'errore {type(e).__name__}'
        fh.close(); abort_xfer(src, log, aborted)
        _rm(path)
        raise
    fh.close()
    if aborted:
        abort_xfer(src, log, aborted)          # fine passata come vuole TWAIN: lo scanner si ferma e il carrello torna
        _rm(path)
        raise StopNow(aborted)
    PROG['lines'] = H; PROG['secs_data'] = time.time() - (t_first or t0); PROG['secs_wait'] = (t_first or t0) - t0
    log.append(f'blocchi da {size // 1024} KB · {H} righe in {PROG["secs_data"]:.0f} s (+{PROG["secs_wait"]:.0f} s prima dei dati)')
    return info, bps


TWPT_INFRARED = 16                       # TWAIN 2.1: canale infrarosso


class TW_CUSTOMDSDATA(ct.Structure):
    _pack_ = 2
    _fields_ = [('InfoLength', ct.c_uint32), ('hData', ct.c_void_p)]


def dsdata_get(src, T):
    """Impostazioni del driver come blocco di dati (Epson: 'salvataggio come testo', DAT_CUSTOMDSDATA MSG_GET)."""
    d = TW_CUSTOMDSDATA()
    src._call(T.DG_CONTROL, T.DAT_CUSTOMDSDATA, T.MSG_GET, ct.byref(d))
    if not d.hData or not d.InfoLength: return b''
    p = src._lock(d.hData)
    try:
        return ct.string_at(p, d.InfoLength)
    finally:
        src._unlock(d.hData); src._free(d.hData)


def dsdata_set(src, T, blob):
    h = src._alloc(len(blob))
    p = src._lock(h)
    try:
        ct.memmove(p, blob, len(blob))
    finally:
        src._unlock(h)
    d = TW_CUSTOMDSDATA(InfoLength=len(blob), hData=h)
    try:
        src._call(T.DG_CONTROL, T.DAT_CUSTOMDSDATA, T.MSG_SET, ct.byref(d))
    finally:
        src._free(h)


def read_private(src):
    """Valori attuali delle funzioni private del driver (>= 0x8000), come (tipo, valore) leggibili."""
    out = {}
    for c in range(0x8000, 0x8100):
        try:
            v = src.get_capability_current(c)
        except Exception:
            continue
        typ, val = (v if isinstance(v, tuple) and len(v) == 2 else (None, v))
        if hasattr(val, 'value'): val = val.value
        try:
            if hasattr(val, 'raw'): val = bytes(val.raw).split(b'\0')[0].decode('latin-1')
        except Exception:
            val = str(val)
        if isinstance(val, (list, tuple)): val = str(val)[:120]
        out[hex(c)] = [typ, val if isinstance(val, (int, float, str, bool)) else str(val)[:120]]
    return out


def learn(sm, T, out_path, base_out):
    """Impara dal driver: leggo le funzioni private, apro la finestra Epson (tu accendi DIGITAL ICE e premi Scansione),
    le rileggo. Quella che cambia e' l'interruttore. Nessun reverse engineering: solo osservare le impostazioni."""
    src, name, names = open_best(sm)
    log = []
    rep = {'ok': False, 'source': name}
    try:
        setcap(src, T.ICAP_UNITS, T.TWTY_UINT16, T.TWUN_INCHES, log)
        setcap(src, T.ICAP_LIGHTPATH, T.TWTY_UINT16, T.TWLP_TRANSMISSIVE, log)
        before = read_private(src)
        got = {}

        def after(image, more):
            image.save(base_out + '.bmp'); got['file'] = base_out + '.bmp'
            if more: raise T.exceptions.CancelAll
        try:
            src.acquire_natively(after=after, show_ui=True, modal=False)
        except T.exceptions.CancelAll:
            pass
        aft = read_private(src)
        diff = {k: {'prima': before.get(k), 'dopo': v} for k, v in aft.items() if before.get(k) != v}
        rep.update(ok=True, cambiate=diff, file=got.get('file'), prima=before, dopo=aft)
    except Exception as e:
        rep.update(error=f'{type(e).__name__} {e}')
    finally:
        src.close()
    rep['log'] = log
    json.dump(rep, open(out_path, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    print(json.dumps({'ok': rep['ok'], 'cambiate': rep.get('cambiate'), 'error': rep.get('error')}))


def apply_extra(src, T, extra, log):
    """Funzioni private imparate (es. DIGITAL ICE): {"0x80..": [tipo, valore]}."""
    for k, (typ, val) in (extra or {}).items():
        try:
            src.set_capability(int(k, 16), int(typ), val)
        except Exception as e:
            if type(e).__name__ != 'CheckStatus':
                log.append(f'funzione {k}={val}: {type(e).__name__}'); continue
        log.append(f'funzione {k}={val} -> {cur(src, int(k, 16))}')


def rng(src, T):
    try:
        r = src.get_capability(T.ICAP_XRESOLUTION)
        r = r[1] if isinstance(r, tuple) else r
        return r if isinstance(r, dict) else {}
    except Exception:
        return {}


def layout(src, a, log):
    try:
        src.set_image_layout(a)
    except Exception as e:
        if type(e).__name__ != 'CheckStatus': log.append(f'layout {a}: {type(e).__name__} {e}')


class _LineOut:
    """stdout a righe intere: la guardia degli avvisi e il ponte scrivono da due thread senza mescolare le righe."""
    def __init__(self, f):
        import threading
        self.f = f; self.lock = threading.Lock(); self.tl = threading.local()

    def write(self, s):
        b = getattr(self.tl, 'b', '') + s
        while '\n' in b:
            line, b = b.split('\n', 1)
            with self.lock:
                self.f.write(line + '\n'); self.f.flush()
        self.tl.b = b
        return len(s)

    def flush(self):
        b = getattr(self.tl, 'b', '')
        with self.lock:
            if b: self.f.write(b); self.tl.b = ''
            self.f.flush()


def say(**kw):
    try:
        print(json.dumps(kw), flush=True)
    except Exception:
        STOP['level'] = 2                     # SCN non mi ascolta piu': chiudo la passata per bene


def main():
    import twain
    T = twain
    log = []
    mode = sys.argv[1]
    stop_init()
    if mode != 'list': popup_guard(only_comm=(mode == 'learn' or (mode == 'scan' and len(sys.argv) > 6 and sys.argv[6] == '1')))
    sm = twain.SourceManager(hidden_window())
    try:
        if mode == 'list':
            print(json.dumps({'ok': True, 'sources': list(sm.source_list)})); return
        if mode == 'learn':
            learn(sm, T, sys.argv[2], sys.argv[3]); return
        if mode == 'limits':
            # limite VERO della risoluzione: il driver lo calcola in base alla zona (tetto di pixel per passata)
            src, name, names = open_best(sm, sys.argv[2] if len(sys.argv) > 2 else None)
            if src is None:
                print(json.dumps({'ok': False, 'error': 'no TWAIN source', 'sources': names})); return
            try:
                setcap(src, T.ICAP_UNITS, T.TWTY_UINT16, T.TWUN_INCHES, log)
                out = {'ok': True, 'source': name}
                try: out['ottica'] = cur(src, T.ICAP_XNATIVERESOLUTION)
                except Exception: pass
                sizes = {'tutto': None, 'striscia_35': (1.125, 9.07), 'striscia_120': (2.4, 9.07),
                         'foto_35': (1.5, 1.0), 'foto_6x7': (2.3, 2.8), 'foto_6x6': (2.3, 2.3)}
                for light in ('riflessione', 'pellicola'):
                    if light == 'pellicola':
                        setcap(src, T.ICAP_LIGHTPATH, T.TWTY_UINT16, T.TWLP_TRANSMISSIVE, log)
                    try:
                        W = float(src.get_capability_current(T.ICAP_PHYSICALWIDTH)[1]); H = float(src.get_capability_current(T.ICAP_PHYSICALHEIGHT)[1])
                    except Exception:
                        W, H = 2.7, 9.54
                    res = {'vetro_pollici': [round(W, 3), round(H, 3)]}
                    for k, wh in sizes.items():
                        a = (0.0, 0.0, W, H) if wh is None else (0.0, 0.0, min(W, wh[0]), min(H, wh[1]))
                        layout(src, a, log)
                        res[k] = rng(src, T).get('MaxValue')
                    out[light] = res
                out['log'] = log[-10:]
                print(json.dumps(out))
            finally:
                src.close()
            return
        out, want, film = sys.argv[2], float(sys.argv[3]), sys.argv[4] == '1'
        src, name, names = open_best(sm, sys.argv[5] if len(sys.argv) > 5 and sys.argv[5] else None)
        if not name:
            print(json.dumps({'ok': False, 'error': 'no TWAIN source', 'sources': names})); return   # (5.01) testo in inglese (nessuno lo confronta)
        ui = len(sys.argv) > 6 and sys.argv[6] == '1'
        areas = []
        if len(sys.argv) > 7 and sys.argv[7]:
            for part in sys.argv[7].split(';'):
                try: areas.append(tuple(float(v) for v in part.split(',')))
                except Exception as e: log.append(f'zona {part}: {e}')
        try:
            uictl = cur(src, T.CAP_UICONTROLLABLE)
            log.append(f'controllabile senza finestra: {uictl}')
            if not ui and uictl in (0, False):
                # driver che lavora SOLO con la sua finestra (molti scanner economici): la uso, invece di fallire
                ui = True; GUARD['ui'] = True; log.append('il driver vuole la sua finestra: la uso')
            try: log.append(f'risoluzione ottica: {cur(src, T.ICAP_XNATIVERESOLUTION)}')
            except Exception: pass
            if len(sys.argv) > 10 and sys.argv[10] and os.path.exists(sys.argv[10]):
                try:
                    dsdata_set(src, T, open(sys.argv[10], 'rb').read()); log.append('impostazioni driver caricate da file')
                except Exception as e:
                    log.append(f'impostazioni driver: {type(e).__name__} {e}')
            setcap(src, T.ICAP_UNITS, T.TWTY_UINT16, T.TWUN_INCHES, log)
            if not ui:
                # niente finestra "Progressione" del driver: l'avanzamento (percentuale e tempo) lo mostra SCN
                if setcap(src, getattr(T, 'CAP_INDICATORS', 4107), getattr(T, 'TWTY_BOOL', 6), False, log):
                    log.append('finestra di avanzamento del driver spenta')

            def target():
                # il massimo dipende dalla ZONA impostata: va letto dopo il layout
                mx = rng(src, T).get('MaxValue')
                t = want
                if mx and want > float(mx):
                    log.append(f'risoluzione chiesta {want:g} oltre il massimo {mx} per questa zona: uso {mx}')
                    t = float(mx)
                if not film:
                    # (5.33) stampe: mai oltre l'ottica dichiarata, sopra ci sono solo pixel inventati
                    try: nat = float(cur(src, T.ICAP_XNATIVERESOLUTION) or 0)
                    except Exception: nat = 0
                    if nat >= 150 and t > nat: log.append(f'risoluzione {t:g} oltre l\'ottica {nat:g}: uso {nat:g}'); t = nat
                return t, mx

            def try_res(t):
                # il driver Epson rifiuta la risoluzione in certi ordini (CapSeqError): provo piu' sequenze e tipi
                for typ, val in ((T.TWTY_FIX32, float(t)), (T.TWTY_UINT32, int(t)), (T.TWTY_UINT16, int(t))):
                    for order in ((T.ICAP_XRESOLUTION, T.ICAP_YRESOLUTION), (T.ICAP_YRESOLUTION, T.ICAP_XRESOLUTION)):
                        for c in order:
                            try: src.set_capability(c, typ, val)
                            except Exception: pass
                        x = cur(src, T.ICAP_XRESOLUTION)
                        if isinstance(x, (int, float)) and abs(float(x) - t) < 1:
                            return True
                return False

            def res_ok_now(t):
                x = cur(src, T.ICAP_XRESOLUTION)
                return isinstance(x, (int, float)) and abs(float(x) - t) < 1

            # 1) in riflessione (qui il V600 accetta la risoluzione): prima la zona, poi i dpi
            if areas: layout(src, areas[0], log)
            t0, mx0 = target()
            res_ok = try_res(t0)
            log.append(f'riflessione: massimo {mx0} · impostati {cur(src, T.ICAP_XRESOLUTION)}')
            setcap(src, T.ICAP_PIXELTYPE, T.TWTY_UINT16, T.TWPT_RGB, log)
            if not film:
                # (3.54) stampe: luce riflessa, sempre (il driver si ricorda l'ultima usata, magari quella della pellicola)
                setcap(src, T.ICAP_LIGHTPATH, T.TWTY_UINT16, T.TWLP_REFLECTIVE, log)
            if film:
                if not setcap(src, T.ICAP_LIGHTPATH, T.TWTY_UINT16, T.TWLP_TRANSMISSIVE, log):
                    print(json.dumps({'ok': False, 'error': 'the source does not accept the film light', 'film_light': film_light(src, T), 'log': log, 'source': name})); return   # (5.01) core.py cerca 'film light' (e il vecchio 'pellicola')
            want_deep = not (len(sys.argv) > 8 and sys.argv[8] == '0')
            deep, gamma = False, None
            if want_deep:
                if setcap(src, T.ICAP_XFERMECH, T.TWTY_UINT16, T.TWSX_MEMORY, log):
                    for bd in (16, 48):                      # per canale (Epson Scan fino a 3.9.0) o totale (dalla 3.9.1)
                        if setcap(src, T.ICAP_BITDEPTH, T.TWTY_UINT16, bd, log):
                            deep = bd; break
                    try: log.append(f'profondita possibili: {str(src.get_capability(T.ICAP_BITDEPTH))[:200]}')
                    except Exception: pass
                    if deep:
                        # dati lineari (come il RAW di VueScan): gamma 1.0 se il driver lo accetta.
                        # (3.54) Stampe a 16 bit: argomento 12 = '0' -> si lascia la gamma del driver (stesso aspetto degli 8 bit)
                        lin = not (len(sys.argv) > 12 and sys.argv[12] == '0')
                        if lin:
                            try:
                                src.set_capability(T.ICAP_GAMMA, T.TWTY_FIX32, 1.0)
                            except Exception as e:
                                if type(e).__name__ != 'CheckStatus': log.append(f'gamma 1.0: {type(e).__name__}')
                        g = cur(src, T.ICAP_GAMMA)
                        gamma = float(g) if isinstance(g, (int, float)) and abs(float(g) - 1.0) < 0.05 else None
                        log.append(f'48 bit attivi (bitdepth {deep}) · gamma {g}' + ('' if lin else ' (del driver)'))
                        # esposizione regolabile? (per una futura esposizione multipla vera): solo lettura
                        for nm in ('ICAP_EXPOSURETIME', 'ICAP_SHADOW', 'ICAP_HIGHLIGHT', 'ICAP_BRIGHTNESS'):
                            cp = getattr(T, nm, None)
                            if cp is None: continue
                            try: log.append(f'{nm}: {str(src.get_capability(cp))[:120]}')
                            except Exception as e: log.append(f'{nm}: no ({type(e).__name__})')
                    else:
                        setcap(src, T.ICAP_XFERMECH, T.TWTY_UINT16, T.TWSX_NATIVE, log)
                        log.append('48 bit non accettati: resto a 24 bit')
            if len(sys.argv) > 11 and sys.argv[11]:
                try: apply_extra(src, T, json.loads(sys.argv[11]), log)
                except Exception as e: log.append(f'funzioni imparate: {e}')
            try:
                W = float(src.get_capability_current(T.ICAP_PHYSICALWIDTH)[1]); H = float(src.get_capability_current(T.ICAP_PHYSICALHEIGHT)[1])
            except Exception:
                W, H = (68.6 / 25.4, 242.4 / 25.4) if film else (8.5, 11.7)
            if not areas: areas = [(0.0, 0.0, W, H)]
            results = []
            file_ok = [True]
            want_ir = len(sys.argv) > 9 and sys.argv[9] == '1'
            ir_ok = [True]
            stopped = None
            k = 0; ui_retry = False
            while k < len(areas):
                a = areas[k]
                if stop_level() >= 1:
                    stopped = 'richiesta'; log.append(f'fermo prima della zona {k + 1}'); break
                a = (max(0.0, a[0]), max(0.0, a[1]), min(W, a[2]), min(H, a[3]))
                layout(src, a, log)
                t, mx = target()
                if not res_ok_now(t):
                    ok = try_res(t)
                    if not ok and film:
                        # dopo la luce pellicola il V600 a volte rifiuta (CapSeqError): torno un attimo in riflessione
                        setcap(src, T.ICAP_LIGHTPATH, T.TWTY_UINT16, T.TWLP_REFLECTIVE, log)
                        layout(src, a, log); ok = try_res(t)
                        setcap(src, T.ICAP_LIGHTPATH, T.TWTY_UINT16, T.TWLP_TRANSMISSIVE, log)
                    res_ok = res_ok and ok
                layout(src, a, log)                      # la zona per ultima: alcuni driver la azzerano cambiando i dpi
                log.append(f'zona {k + 1}: {a[2] - a[0]:.2f}x{a[3] - a[1]:.2f} in · massimo {mx} · uso {cur(src, T.ICAP_XRESOLUTION)}')
                say(prog=k, n=len(areas))
                PROG['k'] = k; PROG.pop('lines', None); t_area = __import__('time').time()
                base = out if len(areas) == 1 else f'{out}_{k + 1:02d}'
                got = {}
                if deep:
                    tpath = base + '.tif'

                    def cbm():
                        try:
                            info, bps = mem_transfer(src, T, tpath, float(cur(src, T.ICAP_XRESOLUTION) or want), log)
                        except StopNow as e:
                            got['stopped'] = str(e); return 0
                        got['info'] = info; got['file'] = tpath; got['bps'] = bps
                        more = src._end_xfer()
                        if more: raise T.exceptions.CancelAll
                        return more
                    try:
                        try:
                            src._acquire(cbm, show_ui=ui, modal=False)
                        except T.exceptions.CancelAll:
                            pass
                    except Exception as e:
                        if got.get('stopped'): raise
                        log.append(f'48 bit zona {k + 1}: {type(e).__name__} {e} · torno a 24 bit')
                        got = {}
                        deep = False; gamma = None
                        setcap(src, T.ICAP_BITDEPTH, T.TWTY_UINT16, 8, log)
                        setcap(src, T.ICAP_XFERMECH, T.TWTY_UINT16, T.TWSX_NATIVE, log)
                if got.get('stopped'):
                    stopped = got['stopped']; log.append(f'zona {k + 1}: fermata ({stopped})'); break
                if not got.get('file') and file_ok[0]:
                    try:
                        # trasferimento su FILE scritto dal driver (meno memoria del trasferimento in RAM a 6400 dpi):
                        # TIFF se lo accetta, altrimenti il suo formato (il V600 da' solo BMP)
                        fmt = T.TWFF_TIFF if setcap(src, T.ICAP_IMAGEFILEFORMAT, T.TWTY_UINT16, T.TWFF_TIFF, log) else cur(src, T.ICAP_IMAGEFILEFORMAT)
                        if not isinstance(fmt, int): fmt = T.TWFF_BMP
                        ext = {T.TWFF_TIFF: '.tif', T.TWFF_BMP: '.bmp', T.TWFF_PNG: '.png'}.get(fmt)
                        if not ext: raise RuntimeError(f'formato file {fmt} non gestito')
                        fpath = base + ext

                        def cb():
                            try: got['info'] = dict(src.image_info)
                            except Exception: pass
                            src.file_xfer_params = (fpath, fmt)
                            src._get_file_image()
                            more = src._end_xfer()
                            got['file'] = fpath
                            if more: raise T.exceptions.CancelAll
                            return more
                        if not setcap(src, T.ICAP_XFERMECH, T.TWTY_UINT16, T.TWSX_FILE, log):
                            raise RuntimeError('niente trasferimento su file')
                        try:
                            src._acquire(cb, show_ui=ui, modal=False)
                        except T.exceptions.CancelAll:
                            pass
                    except Exception as e:
                        log.append(f'file: {e}'); file_ok[0] = False
                if not got.get('file') or not os.path.exists(got['file']):
                    bmp = base + '.bmp'

                    def after(image, more):
                        image.save(bmp); got['file'] = bmp
                        if more: raise T.exceptions.CancelAll
                    try:
                        src.acquire_natively(after=after, before=lambda info: got.update(info=dict(info)), show_ui=ui, modal=False)
                    except T.exceptions.CancelAll:
                        pass
                    except Exception as e:
                        log.append(f'zona {k + 1} acquisizione: {type(e).__name__} {e}')
                info = got.get('info') or {}
                xr = cur(src, T.ICAP_XRESOLUTION)
                if want_ir and ir_ok[0] and got.get('file'):
                    try:
                        ok_px = setcap(src, T.ICAP_PIXELTYPE, T.TWTY_UINT16, TWPT_INFRARED, log)
                        if not ok_px: raise RuntimeError('il driver non accetta il tipo infrarosso')
                        setcap(src, T.ICAP_XFERMECH, T.TWTY_UINT16, T.TWSX_MEMORY, log)
                        setcap(src, T.ICAP_BITDEPTH, T.TWTY_UINT16, 16, log)
                        layout(src, a, log)
                        irp = base + '_ir.tif'

                        def cbi():
                            try:
                                mem_transfer(src, T, irp, float(cur(src, T.ICAP_XRESOLUTION) or want), log)
                            except StopNow as e:
                                got['ir_stopped'] = str(e); return 0
                            got['ir'] = irp
                            more = src._end_xfer()
                            if more: raise T.exceptions.CancelAll
                            return more
                        try:
                            src._acquire(cbi, show_ui=ui, modal=False)
                        except T.exceptions.CancelAll:
                            pass
                    except Exception as e:
                        log.append(f'infrarosso: {type(e).__name__} {e}'); ir_ok[0] = False
                    finally:
                        setcap(src, T.ICAP_PIXELTYPE, T.TWTY_UINT16, T.TWPT_RGB, log)
                        if deep:
                            setcap(src, T.ICAP_XFERMECH, T.TWTY_UINT16, T.TWSX_MEMORY, log)
                            setcap(src, T.ICAP_BITDEPTH, T.TWTY_UINT16, deep, log)
                if (not got.get('file') or not os.path.exists(got['file'])) and not ui and not ui_retry and not got.get('stopped'):
                    # niente immagine senza finestra: alcuni driver lo permettono solo con la loro finestra. Riprovo una volta.
                    ui = ui_retry = True; GUARD['ui'] = True; log.append(f'zona {k + 1}: nessuna immagine senza finestra, riprovo con la finestra del driver')
                    continue
                r = {'k': k, 'file': got.get('file') if got.get('file') and os.path.exists(got['file']) else None,
                     'ir': got.get('ir') if got.get('ir') and os.path.exists(got['ir']) else None,
                     'bits': got.get('bps') or 8, 'gamma': gamma if got.get('bps', 8) > 8 else None,
                     'xres_img': float(info.get('XResolution') or 0) or None, 'xres': xr if isinstance(xr, (int, float)) else None,
                     'area': list(a), 'w_in': a[2] - a[0], 'h_in': a[3] - a[1], 'max': mx,
                     'secs': round(__import__('time').time() - t_area, 1), 'lines': PROG.get('lines'),
                     'secs_data': round(PROG.get('secs_data') or 0, 1)}
                results.append(r)
                say(done=r)
                if got.get('ir_stopped'):
                    stopped = got['ir_stopped']; break
                k += 1
            if not results:
                print(json.dumps({'ok': False, 'stopped': stopped or 'nessuna zona', 'files': [], 'source': name,
                                  'no_comm': GUARD.get('no_comm'), 'popups': GUARD['popups'], 'log': log[-40:]}))
                return
            first = results[0]
            print(json.dumps({'ok': any(r['file'] for r in results), 'file': first['file'], 'files': results, 'source': name, 'no_comm': GUARD.get('no_comm'),
                              'stopped': stopped, 'popups': GUARD['popups'], 'guard_error': GUARD.get('guard_error'),
                              'deep': bool(results[0].get('bits', 8) > 8), 'gamma': results[0].get('gamma'), 'res_ok': res_ok, 'xres_img': first['xres_img'], 'xres': first['xres'],
                              'w_in': first['w_in'], 'h_in': first['h_in'], 'log': log[-40:]}))
        finally:
            src.close()
    finally:
        sm.close()


if __name__ == '__main__':
    sys.stdout = _LineOut(sys.stdout)
    try:
        main()
    except Exception as e:
        print(json.dumps({'ok': False, 'error': str(e), 'trace': traceback.format_exc()[-1500:], 'no_comm': GUARD.get('no_comm'),
                          'popups': GUARD['popups'], 'stopped': 'richiesta' if STOP['level'] else None,
                          'tried': GUARD.get('tried'), 'sources': GUARD.get('sources')}))      # (5.31) quale driver si e' provato
