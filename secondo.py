"""SCN - (5.34) IL SECONDO MONITOR: una finestra di sole immagini (secondo.html) per chi ha due schermi, meglio se il secondo e' quello calibrato.

A sinistra il vetro completo (o tutta la pellicola), a destra la foto scelta, grande, con le modifiche del pannello R in diretta; se la foto non e'
ancora scansionata, la zona del vetro che si inquadra. I comandi restano nella finestra di sempre, che dice qui che cosa sta mostrando.
I pezzi d'immagine escono ai pixel veri, col profilo colore del file: a portarli nei colori del monitor ci pensa chi disegna la finestra (Edge su
Windows, WebKit sul Mac), col profilo che il sistema usa per quello schermo."""
import os, sys, base64, threading, collections, numpy as np, cv2

_F = collections.OrderedDict(); _L = threading.Lock()                     # le ultime foto aperte: spostarsi e ingrandire non rilegge il file
TITOLO = 'SCN · 2nd screen'


def _jpg(a, icc):
    import colour
    b = cv2.imencode('.jpg', a, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
    return 'data:image/jpeg;base64,' + base64.b64encode(colour.jpeg_with_icc(b, icc) if icc else b).decode()


def _apri(f):
    """file -> (BGR 8 bit sullo stesso fondo scuro del confronto, profilo, dpi)"""
    import colour
    from PIL import Image
    s = os.stat(f); k = (f, s.st_mtime_ns, s.st_size)
    with _L:
        if k in _F: _F.move_to_end(k); return _F[k]
    a = cv2.imdecode(np.fromfile(f, np.uint8), cv2.IMREAD_UNCHANGED)
    if a.dtype == np.uint16: a = (a >> 8).astype(np.uint8)
    if a.ndim == 2: a = cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)
    if a.shape[2] == 4:
        if a[..., 3].min() < 255: q = a[..., 3:].astype(np.uint16); a = ((a[..., :3] * q + 34 * (255 - q) + 127) // 255).astype(np.uint8)
        else: a = a[..., :3]
    try:
        with Image.open(f) as im: icc = im.info.get('icc_profile'); dpi = float((im.info.get('dpi') or (0, 0))[0] or 0)
    except Exception: icc = None; dpi = 0.0
    r = (np.ascontiguousarray(a), icc or colour.icc_profile('srgb'), dpi)
    with _L:
        _F[k] = r
        while len(_F) > 3: _F.popitem(last=False)
    return r


def _taglia(a, q, mx):
    """q = (x, y, w, h) da 0 a 1 -> il pezzo, mai piu' grande di mx punti per lato"""
    H, W = a.shape[:2]; x0, y0 = int(np.clip(q[0] * W, 0, W - 1)), int(np.clip(q[1] * H, 0, H - 1)); x1, y1 = int(np.clip(np.ceil((q[0] + q[2]) * W), x0 + 1, W)), int(np.clip(np.ceil((q[1] + q[3]) * H), y0 + 1, H))
    z = np.ascontiguousarray(a[y0:y1, x0:x1]); s = mx / max(z.shape[:2])
    if s < 1: z = cv2.resize(z, (max(1, round(z.shape[1] * s)), max(1, round(z.shape[0] * s))), interpolation=cv2.INTER_AREA)
    return z, [x0 / W, y0 / H, (x1 - x0) / W, (y1 - y0) / H]


def foto(core, fo, fr, name, p, q, mx, prima=False):
    """un pezzo della foto: com'e' adesso (p None) o con le regolazioni p del pannello R -> dict per la pagina. fo, fr = i file prima e dopo"""
    a, icc, dpi = _apri(fr)
    if p is not None:
        if os.path.exists(core.rest_files(name)[1]):
            import colour
            r = core.rest_tile(name, p, dict(x=q[0], y=q[1], w=q[2], h=q[3], max=mx, rel=True)); W, H = r['size']
            col = lambda u: 'data:image/jpeg;base64,' + base64.b64encode(colour.jpeg_with_icc(base64.b64decode(u.split(',', 1)[1]), icc)).decode()
            return dict(ok=True, dpi=dpi, size=[W, H], q=[r['x'] / W, r['y'] / H, r['w'] / W, r['h'] / H], img=col(r['img']), orig=col(r['orig']) if prima else None)
    z, v = _taglia(a, q, mx); o = None
    if prima and fo != fr and os.path.exists(fo): b, ib, _ = _apri(fo); o = _jpg(_taglia(b, v, mx)[0], ib)
    u = _jpg(z, icc); return dict(ok=True, dpi=dpi, size=[a.shape[1], a.shape[0]], q=v, img=u, orig=(o or u) if prima else None)


def vetro(h, q, mx):
    """una zona del vetro: la lettura nitida se c'e', se no l'anteprima; la pellicola convertita con i cursori di adesso"""
    import colour
    Z = getattr(h, 'zona', None)
    if Z and Z['pv'] == h.preview_ver and all(q[k] >= Z['q'][k] - .002 and q[k] + q[k + 2] <= Z['q'][k] + Z['q'][k + 2] + .002 for k in (0, 1)):
        d = Z['q']; a = Z['img']; z, v = _taglia(a, ((q[0] - d[0]) / d[2], (q[1] - d[1]) / d[3], q[2] / d[2], q[3] / d[3]), mx)
        return dict(ok=True, q=[d[0] + v[0] * d[2], d[1] + v[1] * d[3], v[2] * d[2], v[3] * d[3]], img=_jpg(z, colour.icc_profile('srgb')), dpi=Z['dpi'], nitida=True)
    F = getattr(h.worker, 'film', None) if h.film_live else None
    if F: return _pellicola(F, q, mx)
    a = getattr(h, 'preview_img', None)
    if a is None: return dict(ok=False)
    if a.ndim == 2: a = cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)
    z, v = _taglia(a, q, mx); return dict(ok=True, q=v, img=_jpg(z, colour.icc_profile('srgb')), dpi=100)


def _pellicola(F, q, mx):
    import colour, core, film
    G = core.FILM; pl = F['plan']; arr = film.fix_endian(F['arr']); H, W = arr.shape[:2]; z, v = _taglia(arr, q, mx); lin = lambda a: film.linearize(a.astype(np.float32) / F['mx'], pl['gamma'])
    st = pl.get('stats'); c = ((v[0] + v[2] / 2) * W, (v[1] + v[3] / 2) * H)
    if st is None: return dict(ok=True, q=v, img=_jpg((np.clip(z / F['mx'], 0, 1) ** (1 / 2.2 if pl['gamma'] < 1.5 else 1) * 255).astype(np.uint8)[..., ::-1], None), dpi=F['pdpi'])
    d = [cv2.pointPolygonTest(np.float32(f['corners']), c, True) for f in pl['frames']]; i = int(np.argmax(d)) if d else None; s = film.frame_stats(st, i); m = au = None
    if i is not None:                                      # la luce del fotogramma inquadrato, misurata come alla scansione
        k = (F.get('pv'), i, bool(G.get('autoimg'))); C = F.setdefault('_due', {})
        if k not in C: r = lin(film.extract_patch(arr, np.array(pl['frames'][i]['corners']))[0]); C.clear(); C[k] = (film.measure_m(r, s), film.measure_auto(film._inner(r), s) if G.get('autoimg') else None)
        m, au = C[k]
    n = lambda k, x: float(G.get(k, x) if G.get(k) is not None else x)
    o = film.convert_frame(lin(z), s, True, n('luce', 0.0), n('contrasto', 1.0), m=m, temp=n('temp', 0.0), auto=au, tint=n('tinta', 0.0))
    o = (np.clip(o, 0, 1) * 65535 + .5).astype(np.uint16)[..., ::-1]; bn = pl.get('kind') == 'bn'
    if not bn: o = colour.convert(o, 'diapo' if pl.get('kind') == 'diapo' else 'negativo')
    return dict(ok=True, q=v, img=_jpg((o >> 8).astype(np.uint8), None if bn else colour.current_icc()), dpi=F['pdpi'], pellicola=True)


# ------------------------------------------------------------------ il profilo del monitor (solo per dirlo: lo applica chi disegna la finestra)
def profilo_monitor(x=0, y=0):
    """il nome del profilo colore che il sistema usa per lo schermo dove sta la seconda finestra, '' se non si sa"""
    try: return _prof_win() if os.name == 'nt' else _prof_mac(x, y) if sys.platform == 'darwin' else ''
    except Exception: return ''


def _prof_win():
    import ctypes
    from ctypes import wintypes as T
    u, g = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32'); P = ctypes.WINFUNCTYPE(T.BOOL, T.HWND, T.LPARAM); tr = []
    u.GetWindowTextW.argtypes = [T.HWND, T.LPWSTR, ctypes.c_int]; u.EnumWindows.argtypes = [P, T.LPARAM]; u.IsWindowVisible.argtypes = [T.HWND]
    def una(w, _):
        b = ctypes.create_unicode_buffer(200); u.GetWindowTextW(w, b, 200)
        if b.value.startswith(TITOLO) and u.IsWindowVisible(w): tr.append(w)
        return True
    u.EnumWindows(P(una), 0)
    if not tr: return ''
    class MI(ctypes.Structure): _fields_ = [('n', T.DWORD), ('m', T.RECT), ('w', T.RECT), ('f', T.DWORD), ('d', T.WCHAR * 32)]
    u.MonitorFromWindow.argtypes = [T.HWND, T.DWORD]; u.MonitorFromWindow.restype = T.HANDLE; u.GetMonitorInfoW.argtypes = [T.HANDLE, ctypes.POINTER(MI)]
    i = MI(); i.n = ctypes.sizeof(MI); u.GetMonitorInfoW(u.MonitorFromWindow(tr[0], 2), ctypes.byref(i))
    g.CreateDCW.argtypes = [T.LPCWSTR, T.LPCWSTR, T.LPCWSTR, ctypes.c_void_p]; g.CreateDCW.restype = T.HDC; g.GetICMProfileW.argtypes = [T.HDC, ctypes.POINTER(T.DWORD), T.LPWSTR]; g.DeleteDC.argtypes = [T.HDC]
    dc = g.CreateDCW('DISPLAY', i.d, None, None); n = T.DWORD(520); b = ctypes.create_unicode_buffer(520); ok = g.GetICMProfileW(dc, ctypes.byref(n), b); g.DeleteDC(dc)
    return os.path.basename(b.value) if ok else ''


def _prof_mac(x, y):
    import ctypes, ctypes.util
    cg = ctypes.CDLL(ctypes.util.find_library('CoreGraphics')); cf = ctypes.CDLL(ctypes.util.find_library('CoreFoundation')); V = ctypes.c_void_p
    class Pt(ctypes.Structure): _fields_ = [('x', ctypes.c_double), ('y', ctypes.c_double)]
    cg.CGGetDisplaysWithPoint.argtypes = [Pt, ctypes.c_uint32, V, V]; d, n = (ctypes.c_uint32 * 4)(), ctypes.c_uint32(0); cg.CGGetDisplaysWithPoint(Pt(x, y), 4, d, ctypes.byref(n))
    if not n.value: return ''
    cg.CGDisplayCopyColorSpace.argtypes = [ctypes.c_uint32]; cg.CGDisplayCopyColorSpace.restype = V; cs = cg.CGDisplayCopyColorSpace(d[0])
    cg.CGColorSpaceCopyICCData.argtypes = [V]; cg.CGColorSpaceCopyICCData.restype = V; dt = cg.CGColorSpaceCopyICCData(cs)
    cf.CFDataGetLength.argtypes = [V]; cf.CFDataGetLength.restype = ctypes.c_long; cf.CFDataGetBytePtr.argtypes = [V]; cf.CFDataGetBytePtr.restype = V; b = ctypes.string_at(cf.CFDataGetBytePtr(dt), cf.CFDataGetLength(dt))
    cf.CFRelease.argtypes = [V]; cf.CFRelease(dt); cf.CFRelease(cs)
    import io
    from PIL import ImageCms
    return (ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(b))) or '').strip()
