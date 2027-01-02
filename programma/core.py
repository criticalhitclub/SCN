"""SCN - nucleo: lavoro con lo scanner (anteprima, scansione, ritaglio, abbinamento retro), recupero dai blocchi."""
import os, sys, json, time, threading, queue, traceback, csv, datetime, re, math
NOWIN = 0x08000000 if os.name == 'nt' else 0      # subprocess senza finestra nera (solo Windows)
import numpy as np
import cv2
from PIL import Image
Image.MAX_IMAGE_PIXELS = None      # (5.32) una stampa a 2400 dpi supera il limite di Pillow (179 milioni di pixel): sono i file di chi usa SCN

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engine
import upath
import ocr
import colour

# (4.24) pacchetto ordinato: SCN.exe e il LEGGIMI fuori, il programma in "programma". Le scansioni stanno fuori,
# accanto a SCN.exe, dove si trovano subito (e restano se si sostituisce la cartella del programma).
BASE = os.path.dirname(HERE) if os.path.basename(HERE).lower() == 'programma' else HERE
# (4.96) la cartella dell'archivio si puo' scegliere (FOLDER -> archive): la scelta sta in cartella_archivio.txt accanto
# a SCN e vale dall'avvio dopo. Dentro la cartella scelta SCN usa una sua SCANSIONI (se la cartella scelta non si chiama gia'
# cosi'), cosi' pronte, grezze, originali... restano insieme e i messaggi "SCANSIONI\pronte" restano veri.
CARTELLA_CFG = os.path.join(BASE, 'cartella_archivio.txt')
# (5.03) DUE PROFILI DI NOMI (layout.py): gli archivi che esistono (SCANSIONI, nomi italiani) restano come sono per sempre;
# quelli nuovi nascono in SCANS con i nomi inglesi. Il profilo si sceglie qui, una volta, PRIMA di creare qualsiasi cartella.
import layout as LY                                                                                 # (5.03)
import originali                                                                                    # (5.32) i valori di Windows com'erano prima
OUT_STANDARD, PROF_STANDARD = LY.choose(BASE)                                                         # (5.03)


def app_version():
    """(5.03) la versione (sta in server.py, che importa core: la leggo dal file)"""
    try:
        with open(os.path.join(HERE, 'server.py'), encoding='utf-8') as fh:
            m = re.search(r"^VERSION = '([^']+)'", fh.read(), re.M)
        return m.group(1) if m else ''
    except Exception:
        return ''


def out_scelta():
    try:
        with open(CARTELLA_CFG, encoding='utf-8') as fh:
            p = fh.read().strip()
    except Exception:
        return None
    return p if p and os.path.isabs(p) else None


def out_da_cartella(p):
    return LY.choose(p, chosen=True)[0]                                                               # (5.03) non crea niente


def _out_all_avvio():
    p = out_scelta()
    if p:
        try:
            o, prof = LY.choose(p, chosen=True); os.makedirs(o, exist_ok=True)                       # (5.03)
            t = os.path.join(o, '.scn_prova'); open(t, 'w').close(); os.remove(t)
            return o, prof
        except Exception:
            pass          # disco staccato o cartella non scrivibile: si torna a quella standard (il log lo dice)
    return OUT_STANDARD, PROF_STANDARD


OUT, PROFILO = _out_all_avvio()                                                                      # (5.03)
LY.use(PROFILO)                                                                                       # (5.03)
if PROFILO == 'en':                                                                                  # (5.03) .scn nascosta + layout.json
    os.makedirs(OUT, exist_ok=True); LY.ensure_en(OUT, app_version()); os.makedirs(LY.path(OUT, 'tmp'), exist_ok=True)
OUT_SCELTA_AVVIO = out_scelta()      # quella letta all'avvio (per dire se non e' stato possibile usarla)
DIR_PRONTE = LY.path(OUT, 'cut')                                                                      # (5.03) cartelle dal profilo
DIR_GREZZE = LY.path(OUT, 'uncut')
DIR_ANTE = LY.path(OUT, 'previews')
DIR_FORME = LY.path(OUT, 'shapes')
for d in (DIR_PRONTE, DIR_GREZZE): os.makedirs(d, exist_ok=True)
STATE = LY.path(OUT, 'state')
REGISTRO = LY.path(OUT, 'log')
DIR_EXPORT = LY.path(OUT, 'export')        # copie nel formato scelto (TIFF, JPEG, JPEG XL), con il nome dal retro
DIR_TMP = LY.path(OUT, 'tmp')                                                                         # (5.03) file di lavoro (legacy: la radice)
EXPORT_FORMATS = ('png', 'tiff', 'jpeg', 'jxl')
EXPORT = {'formato': 'png'}
LOG = os.path.join(HERE, 'log.txt')
PREVIEW_DPI = 100
DIR_ARRIVO = LY.path(OUT, 'inbox')          # modalita' cartella: qualsiasi scanner salva qui la scansione del vetro
DIR_ARRIVO_FATTE = LY.path(OUT, 'inbox_done')
DIR_PELLICOLA = LY.path(OUT, 'cut_film')     # TUTTI i fotogrammi convertiti in un'unica cartella: R0001_01.tif (+ .jpg)
DIR_PELL_GREZZE = LY.path(OUT, 'uncut_film')   # passate grezze a 16 bit, anche loro in un'unica cartella
CATALOGO_PELL = LY.path(OUT, 'film_rolls')   # dati di ogni rullino (tipo, dpi, ritagli...)
DIR_MINI = LY.path(OUT, 'thumbs')
FILM = {'supporto': 'stampe', 'tipo': 'auto'}
def film_force():
    return {'35': FILM.get('formato_35') if FILM.get('formato_35') not in (None, 'auto') else None,
            '120': FILM.get('formato_120') if FILM.get('formato_120') not in (None, 'auto') else None}             # lo imposta il server dalle impostazioni
for d in (DIR_ARRIVO, DIR_ARRIVO_FATTE): os.makedirs(d, exist_ok=True)
RAW_EXT = ('.dng', '.cr2', '.cr3', '.nef', '.arw', '.orf', '.rw2', '.raf', '.pef', '.srw')   # (3.78) fotocamera (rawpy)
IMG_EXT = ('.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.webp', '.gif') + RAW_EXT

# scanner in uso (lo imposta il server dalle impostazioni): backend wia / twain / cartella
# (5.34) finche' non se ne sceglie uno: quello che da' il sistema. WIA (e TWAIN) ci sono solo su Windows
SOLO_WINDOWS = ('wia', 'twain', 'twain64')


def driver_serie(): return 'wia' if os.name == 'nt' else 'ica' if sys.platform == 'darwin' else 'sane'


def driver_di_qui(sc):
    """lo scanner salvato, se il suo driver esiste su questo sistema; se no quello di serie, ancora da scegliere (il WIA di serie salvato su
    un Mac dalle versioni di prima, o le impostazioni copiate da un PC)"""
    if os.name == 'nt' or (sc.get('backend') or 'wia') not in SOLO_WINDOWS: return sc
    log_line(f'scanner: il driver {(sc.get("backend") or "wia").upper()} c\'e\' solo su Windows, qui si parte da {driver_serie().upper()}')
    return {'backend': driver_serie(), 'id': None, 'name': ''}


_SOLO_W = set()

def non_windows(cosa):
    """True se qui non c'e' Windows: quella cosa non si prova neanche, e lo dice una riga del registro (una volta sola)"""
    if os.name == 'nt': return False
    if cosa not in _SOLO_W: _SOLO_W.add(cosa); log_line(f'{cosa}: solo su Windows, qui non si fa')
    return True


CFG = {'backend': driver_serie(), 'id': None, 'name': ''}


PY32_URL = 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-win32.zip'
PYTWAIN_URL = 'https://files.pythonhosted.org/packages/59/4e/e3206ca8de413b086b3a2e42b09cdaa7157d0e2841063433c16141dd3fdc/pytwain-2.3.0.tar.gz'


def ensure_py32(say=lambda t: None):
    """Python a 32 bit (embeddable, ~10 MB) + modulo TWAIN, scaricati una volta sola nella cartella py32 dell'app.
    (5.34) l'unica porta del ponte TWAIN: fuori da Windows non si apre"""
    if non_windows('ponte TWAIN a 32 bit'): return None
    d = os.path.join(HERE, 'py32'); exe = os.path.join(d, 'python.exe')
    try:
        import shutil
        if not os.path.exists(exe):
            say('Setting up the direct link to the scanner driver (once only, internet needed)…')
            import urllib.request, zipfile, io
            import verifica                          # (5.31) intero e con l'impronta giusta
            data = verifica.download_bytes(PY32_URL, verifica.expected(PY32_URL.rsplit('/', 1)[1]))
            os.makedirs(d, exist_ok=True)
            zipfile.ZipFile(io.BytesIO(data)).extractall(d)
        if not os.path.isdir(os.path.join(d, 'twain')):
            import tarfile, io, verifica              # (5.31) il file esatto da PyPI, con l'impronta: niente pip di mezzo
            raw = verifica.download_bytes(PYTWAIN_URL, verifica.expected('pytwain-2.3.0.tar.gz'))
            with tarfile.open(fileobj=io.BytesIO(raw)) as tf:
                for m in tf.getmembers():
                    if '/src/twain/' in m.name and m.isfile():
                        rel = m.name.split('/src/', 1)[1]
                        os.makedirs(os.path.join(d, os.path.dirname(rel)), exist_ok=True)
                        with open(os.path.join(d, rel), 'wb') as fo: fo.write(tf.extractfile(m).read())
        shutil.copy(os.path.join(HERE, 'twain_bridge.py'), os.path.join(d, 'twain_bridge.py'))
        return exe
    except Exception:
        log_line(traceback.format_exc()); return None


def is_wia():
    return CFG.get('backend', driver_serie()) == 'wia'


def load_any(path):
    """Apre qualsiasi immagine di scanner (PNG, JPG, TIFF anche a 16 bit, BMP, WebP, GIF) o file grezzo di fotocamera
    (DNG, CR2, NEF, ARW... con rawpy) -> (BGR 8 bit, dpi o None)."""
    if path.lower().endswith(RAW_EXT):
        try:
            import rawpy
        except ImportError:
            raise RuntimeError(f'{os.path.basename(path)}: camera RAW files need the rawpy component (missing in this install)')
        with rawpy.imread(path) as r:
            rgb = r.postprocess(use_camera_wb=True, output_bps=16, no_auto_bright=False)
        return cv2.cvtColor((rgb >> 8).astype(np.uint8), cv2.COLOR_RGB2BGR), None
    a = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_ANYCOLOR)
    if a is None:
        im = Image.open(path); im.load()
        a = cv2.cvtColor(np.array(im.convert('RGB')), cv2.COLOR_RGB2BGR)
    if a.dtype == np.uint16: a = (a >> 8).astype(np.uint8)
    elif a.dtype != np.uint8: a = cv2.normalize(a, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    if a.ndim == 2: a = cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)
    elif a.shape[2] == 4: a = cv2.cvtColor(a, cv2.COLOR_BGRA2BGR)
    dpi = None
    try:
        with Image.open(path) as im: d = im.info.get('dpi')      # (5.34) chiuso subito: su Windows un file aperto non si sposta
        if d and float(d[0]) >= 50: dpi = float(d[0])
    except Exception:
        pass
    return a, dpi


def dpi_veri(w_px, h_px, info, chiesti):
    """(5.33) i dpi che l'immagine ha DAVVERO: quelli che dice il driver, controllati coi pixel (pixel / pollici della zona).
    Se i due lati dicono insieme un altro numero (oltre l'1%) vincono i pixel; se lo dice un lato solo non e' la risoluzione, e' la zona
    che e' uscita piu' corta o piu' lunga: vale il driver. -> (dpi, riga per il registro o None)"""
    dice = float(info.get('dpi') or chiesti); a = info.get('area')
    try: w, h = float(a[2]), float(a[3])
    except (TypeError, ValueError, IndexError): return dice, None
    if min(w, h) <= 0 or min(w_px, h_px) <= 0 or dice <= 0: return dice, None
    fuori = lambda px, inc: abs(px - inc * dice) > max(4, inc * dice * .01)
    if not fuori(w_px, w) and not fuori(h_px, h): return dice, None
    rx, ry = w_px / w, h_px / h; vero = (w_px + h_px) / (w + h); giro = max(4 / min(w_px, h_px), .02)
    testo = f'risoluzione: il driver dice {dice:g} dpi, l\'immagine e\' {w_px}x{h_px} px per {w:.2f}x{h:.2f} pollici ({rx:.0f} x {ry:.0f})'
    if fuori(w_px, w) and fuori(h_px, h) and abs(rx / ry - 1) <= giro: return float(round(vero)), testo + f': vale {round(vero)}'
    return dice, testo + ': la zona non e\' quella chiesta, la risoluzione resta quella del driver'


def grezza_png(path, dpi=0):
    """(5.33) certi driver danno solo BMP (o TIFF) e lo scrivono col nome .png: qui diventa un PNG vero, stessi pixel, scritto per
    intero o niente. Gira dopo la foto (_EXTRAS): lo scanner non aspetta. -> True se l'ha riscritta"""
    try:
        with open(path, 'rb') as fh:
            if fh.read(8) == b'\x89PNG\r\n\x1a\n': return False
        st0 = os.stat(path); st0 = (st0.st_size, st0.st_mtime_ns)
        come = cv2.IMREAD_ANYDEPTH | cv2.IMREAD_ANYCOLOR                      # come load_any: SCN vede gli stessi pixel di prima
        a = cv2.imdecode(np.fromfile(path, np.uint8), come)
        if a is None: log_line(f'grezza {os.path.basename(path)}: non si apre, resta com\'e\''); return False
        buf = cv2.imencode('.png', a, [cv2.IMWRITE_PNG_COMPRESSION, 3])[1]
        if not np.array_equal(cv2.imdecode(buf, come), a): log_line(f'grezza {os.path.basename(path)}: il PNG non torna, resta com\'e\''); return False
        b = buf.tobytes()
        if dpi:                                                               # il BMP portava i dpi: li porta anche il PNG (pHYs, dopo IHDR)
            import struct, zlib
            m = int(round(float(dpi) / .0254)); c = b'pHYs' + struct.pack('>IIB', m, m, 1)
            b = b[:33] + struct.pack('>I', 9) + c + struct.pack('>I', zlib.crc32(c)) + b[33:]
        def fa(tmp):
            with open(tmp, 'wb') as fh: fh.write(b)
            st1 = os.stat(path)                                               # nel frattempo tolta o rinominata: non si ricrea
            if (st1.st_size, st1.st_mtime_ns) != st0: raise FileNotFoundError(path)      # o scansionata di nuovo: resta quella nuova
        upath.scrivi(path, fa); return True
    except FileNotFoundError: return False
    except Exception: log_line(f'grezza {os.path.basename(path)}: ' + traceback.format_exc()[-300:]); return False


_PAG_LOCK = threading.Lock()


def _tiff_preview(im, index, sizes, reduced):
    """Treat an untagged frame as a preview only with evidence from a nearby page."""
    im.seek(index)
    if max(im.size) > 256: return False
    small = np.asarray(im.convert('RGB'), dtype=np.int16)
    h, w = small.shape[:2]
    for i in (index - 1, index + 1):
        if not 0 <= i < len(sizes) or i in reduced or sizes[i] < 4 * sizes[index]: continue
        im.seek(i)
        if abs(im.width * h / (im.height * w) - 1) > 0.02: continue
        preview = im.resize((w, h)).convert('RGB')
        if np.max(np.abs(small - np.asarray(preview))) <= 2: return True
    return False


def _posto_libero(path):
    """(5.32) crea un file vuoto con un nome che non c'e' ancora (scan.tif, scan_2.tif...): cosi' niente si sovrascrive"""
    stem, ext = os.path.splitext(path); i = 1
    while True:
        p = path if i == 1 else f'{stem}_{i}{ext}'
        try:
            open(p, 'xb').close(); return p
        except FileExistsError: i += 1


def _split_pages(path, *, all_pages=False):
    """(3.78) un TIFF (o GIF/WebP) con piu' pagine diventa un file per pagina, coi dpi di quella pagina; l'originale va in
    arrivo\\fatte. Ritorna la prima pagina, o None se il file ha una pagina sola.
    (5.32) si chiama quando il file si apre davvero (do_import), non mentre si guarda la cartella: potrebbe essere ancora a meta'.
    Non sovrascrive ne' un originale gia' messo via ne' una pagina in attesa; se qualcosa va storto resta tutto com'era.
    Gli errori di prima li ha segnalati sickn33 (vedi CREDITS.txt)"""
    if not path.lower().endswith(('.tif', '.tiff', '.gif', '.webp')): return None
    # all_pages returns all generated paths in frame order, or None for a single image.
    # Dropped files stay in the drop queue, separate from the inbox watcher.
    folder = os.path.dirname(path)
    nome = os.path.basename(path); fatti = []
    with _PAG_LOCK:
        try:
            with Image.open(path) as im:
                n = getattr(im, 'n_frames', 1)
                if n <= 1: return None
                sizes, reduced, pages = [], set(), set()
                for i in range(n):
                    im.seek(i)
                    sizes.append(im.width * im.height)
                    if im.format == 'TIFF':
                        flags = im.tag_v2.get(254, 0)  # NewSubfileType
                        if flags & 1 or im.tag_v2.get(255) == 2:
                            reduced.add(i)
                        elif flags & 2 or 297 in im.tag_v2:
                            pages.add(i)
                largest = max(sizes)
                big = []
                for i, size in enumerate(sizes):
                    if i in reduced: continue
                    if size < 0.25 * largest and i not in pages:
                        if im.format != 'TIFF': continue
                        # Untagged previews are common. Only discard a small frame
                        # if it actually resembles a reduced copy of a larger page.
                        if _tiff_preview(im, i, sizes, reduced): continue
                    big.append(i)
                if not big or big == [0]: return None
                for i in big:
                    im.seek(i); dpi = im.info.get('dpi'); fr = im.copy()
                    if fr.mode not in ('RGB', 'L', 'I;16', 'I;16B', 'I;16L', 'RGBA'): fr = fr.convert('RGB')
                    out = _posto_libero(os.path.join(folder, f'{os.path.splitext(nome)[0]}_pag{i + 1:02d}.tif')); fatti.append(out)
                    fr.save(out, format='TIFF', **({'dpi': dpi} if dpi else {}))
            os.makedirs(DIR_ARRIVO_FATTE, exist_ok=True)
            via = _posto_libero(os.path.join(DIR_ARRIVO_FATTE, nome)); fatti.append(via)
            os.replace(path, via)
        except Exception as e:
            for f in fatti:
                try: os.remove(f)
                except OSError: pass
            log_line('arrivo, pagine: ' + traceback.format_exc()[-300:])
            if not fatti: return None                                      # non si contano nemmeno le pagine: ci prova load_any, come prima
            raise RuntimeError(f'{nome}: its pages could not be separated, the file was left where it is') from e
    log_line(f'arrivo: {nome} ha {len(big)} pagine -> un file per pagina')
    # The last reserved path is the archived original.
    return fatti[:-1] if all_pages else fatti[0]


DIR_DROP = LY.path(OUT, 'inbox_dropped')   # (5.03) (4.24) i file trascinati nella colonna OUTPUT (non li vede la modalita' cartella)
DROP_EXT = IMG_EXT + ('.pdf',)


def _pdf_png_unfilter(raw, w, bpp):
    """PNG predictor (10-15) di FlateDecode -> byte delle righe"""
    stride = w * bpp; rows = len(raw) // (stride + 1); out = np.zeros((rows, stride), np.uint8); prev = np.zeros(stride, np.int32)
    for r in range(rows):
        ft = raw[r * (stride + 1)]; line = np.frombuffer(raw, np.uint8, stride, r * (stride + 1) + 1).astype(np.int32)
        if ft == 1:
            for i in range(bpp, stride): line[i] = (line[i] + line[i - bpp]) & 255
        elif ft == 2: line = (line + prev) & 255
        elif ft == 3:
            for i in range(stride): line[i] = (line[i] + (((line[i - bpp] if i >= bpp else 0) + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0; b = prev[i]; c = prev[i - bpp] if i >= bpp else 0
                p_ = a + b - c; pa, pb, pc = abs(p_ - a), abs(p_ - b), abs(p_ - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 255
        out[r] = line; prev = line
    return out.tobytes()


def _pdf_image_size(data, end, w, h):
    """Read the placement emitted by pdfout.Writer, including pages with OCR."""
    if end < 0: return None
    # In SCN exports the image is followed by an optional font and the
    # uncompressed content stream. Its final command places /Im0 on the sheet.
    header = re.compile(rb'endstream\s+endobj\s+(?:\d+ 0 obj\s+<< /Type /Font [^>]+>>\s+endobj\s+)?'
                        rb'\d+ 0 obj\s+<< /Length (\d{1,9}) >>\s+stream\r?\n').match(data, end)
    if not header: return None
    stop = header.end() + int(header[1])
    if not data.startswith(b'\nendstream', stop): return None
    command = data[max(header.end(), stop - 128):stop].split(b'\n')[-1]
    match = re.fullmatch(rb'q (\d+\.\d+) 0 0 (\d+\.\d+) -?[\d.]+ -?[\d.]+ cm /Im0 Do Q', command)
    if not match: return None
    width, height = map(float, match.groups())
    if min(width, height) <= 0 or abs(width * h / (height * w) - 1) > 0.01: return None
    return width, height


def pdf_images(path):
    """Interfaccia per chi chiede la lista delle immagini del PDF."""
    with open(path, 'rb') as fh: return list(_pdf_pages(fh.read(), os.path.basename(path)))


def _pdf_pages(data, name, *, strict=False):
    """(4.24) le immagini dentro un PDF di scansioni (una per pagina, come le fanno scanner e multifunzione) ->
    [(BGR 8 bit, dpi)]. Si prendono le immagini come sono, senza ricomprimerle: JPEG (DCT), JPEG 2000, Flate RGB/grigio.
    I dpi vengono dalla pagina; se l'immagine ha i pixel non quadrati (es. 200x400 ppi) si porta tutta al dpi piu' alto."""
    import zlib
    boxes = [[float(x) for x in m.groups()] for m in re.finditer(rb'/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]', data)]
    pages = [(b[2] - b[0], b[3] - b[1]) for b in boxes if b[2] - b[0] > 10 and b[3] - b[1] > 10]
    index = 0
    for m in re.finditer(rb'<<((?:(?!>>\s*stream).)*?/Subtype\s*/Image(?:(?!>>\s*stream).)*?)>>\s*stream\r?\n', data, re.S):
        d = m.group(1); st = m.end()
        num = lambda k: (lambda mm: int(mm.group(1)) if mm else None)(re.search(rb'/' + k + rb'\s+(\d+)\b(?!\s+\d+\s+R\b)', d))       # (5.32) '/Length 123 0 R' e' un rimando, non 12
        w, h = num(b'Width'), num(b'Height')
        if not w or not h or w < 64 or h < 64: continue
        ln = num(b'Length'); en = data.find(b'endstream', st)
        raw = data[st:st + ln] if ln and st + ln <= en + 2 else data[st:en].rstrip(b'\r\n')
        img = None
        try:
            if b'/DCTDecode' in d:
                img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
                if b'/DeviceCMYK' in d and img is not None:          # JPEG CMYK di Adobe: spesso invertito
                    pass
            elif b'/JPXDecode' in d:
                import io
                with Image.open(io.BytesIO(raw)) as im:
                    img = cv2.cvtColor(np.array(im.convert('RGB')), cv2.COLOR_RGB2BGR)
            elif b'/FlateDecode' in d:
                bpc = num(b'BitsPerComponent') or 8
                if bpc != 8: continue
                nc = 3 if b'/DeviceRGB' in d else (1 if b'/DeviceGray' in d else None)
                if nc is None: continue
                buf = zlib.decompress(raw)
                pr = re.search(rb'/Predictor\s+(\d+)', d)
                if pr and int(pr.group(1)) >= 10: buf = _pdf_png_unfilter(buf, w, nc)
                a = np.frombuffer(buf[:w * h * nc], np.uint8).reshape(h, w, nc) if nc == 3 else np.frombuffer(buf[:w * h], np.uint8).reshape(h, w)
                img = cv2.cvtColor(a, cv2.COLOR_RGB2BGR) if nc == 3 else cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)
                del a, buf
            else: continue
        except Exception:
            log_line(f'pdf {name}: immagine {w}x{h} non letta: ' + traceback.format_exc()[-160:])
            img = None
        if img is None:
            if strict: raise RuntimeError(f'{name}: could not read image {index + 1} in this PDF')
            continue
        pw, ph = pages[min(index, len(pages) - 1)] if pages else (595.0, 842.0)
        if (w > h) != (pw > ph): pw, ph = ph, pw                      # pagina girata
        # A small scan can be centered on A4 without filling the page.
        pw, ph = _pdf_image_size(data, en, w, h) or (pw, ph)
        dx, dy = w / (pw / 72.0), h / (ph / 72.0)
        if abs(dx - dy) > 0.03 * max(dx, dy):                         # pixel non quadrati: tutto al dpi piu' alto
            dmax = max(dx, dy)
            img = cv2.resize(img, (int(round(w * dmax / dx)), int(round(h * dmax / dy))), interpolation=cv2.INTER_LANCZOS4)
            dx = dy = dmax
        dpi = float(dx)
        near = min([75, 100, 150, 200, 240, 300, 400, 600, 800, 1200, 1600, 2400, 3200, 4800], key=lambda v: abs(v - dpi))
        if abs(near - dpi) < 0.04 * near: dpi = float(near)
        index += 1
        yield img, dpi


def _drop_pdf(path, data, name):
    """Scrive una pagina per volta. Solo a lavoro finito le mette in coda, in ordine."""
    import tempfile
    pagine, info, outs = [], [], []
    with tempfile.TemporaryDirectory(dir=DIR_DROP, prefix='.pdf-', ignore_cleanup_errors=True) as tmp:
        for img, dpi in _pdf_pages(data, name, strict=True):
            h, w = img.shape[:2]
            if len(info) < 4: info.append(f'{w}x{h} a {int(dpi)} dpi')
            p = os.path.join(tmp, f'{len(pagine) + 1}.png')
            Image.frombytes('RGB', (w, h), img, 'raw', 'BGR').save(p, dpi=(dpi, dpi))
            pagine.append(p)
            del img
        os.makedirs(DIR_ARRIVO_FATTE, exist_ok=True)
        cifre = max(2, len(str(len(pagine))))  # ordine anche al riavvio, oltre 99 pagine
        with _PAG_LOCK:
            via = _posto_libero(os.path.join(DIR_ARRIVO_FATTE, os.path.basename(path)))
            try:
                for i, p in enumerate(pagine, 1):
                    suf = f'_pag{i:0{cifre}d}' if len(pagine) > 1 else ''
                    outs.append(_posto_libero(path[:-4] + suf + '.png'))
                    os.replace(p, outs[-1])
                os.replace(path, via)
            except Exception:
                for f in outs + [via]:
                    try: os.remove(f)
                    except OSError: log_line('PDF: ' + traceback.format_exc()[-200:])
                raise
    if not outs: raise RuntimeError(f'{name}: no scanned image inside this PDF')
    log_line(f'trascinato {name}: {len(outs)} immagini dal PDF ({", ".join(info)})')
    return outs


def save_drop(name, data):
    """(4.24) un file trascinato in OUTPUT -> i file da lavorare in arrivo\\trascinate (un PDF: uno per immagine)"""
    os.makedirs(DIR_DROP, exist_ok=True)
    stem, ext = os.path.splitext(re.sub(r'[^\w.\- ]+', '_', os.path.basename(name or 'file')) or 'file'); ext = ext.lower()
    stem = stem[:max(1, 80 - len(ext))]; base = stem + ext              # (5.34) si accorcia il nome, non l'estensione: "not an image" per una foto col nome lungo
    if ext not in DROP_EXT: raise RuntimeError(f'{base}: not an image or a PDF')
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')[:-3]
    p = os.path.join(DIR_DROP, f'_drop_{stamp}_{stem}{ext}')
    with open(p, 'xb') as fh: fh.write(data)
    if ext != '.pdf': return _split_pages(p, all_pages=True) or [p]      # (5.33) TIFF, GIF e WebP a piu' pagine: tutte, in ordine (di sickn33, #10)
    return _drop_pdf(p, data, base)


def pending_drops():
    with _PAG_LOCK:
        try: fs = [os.path.join(DIR_DROP, f) for f in os.listdir(DIR_DROP) if f.lower().endswith(IMG_EXT)]
        except OSError: return []
    return sorted(fs, key=lambda f: os.path.basename(f))


def pending_arrivals():
    try:
        fs = [os.path.join(DIR_ARRIVO, f) for f in os.listdir(DIR_ARRIVO) if f.lower().endswith(IMG_EXT)]
    except OSError:
        return []
    return sorted(fs, key=os.path.getmtime)

def log_line(msg):
    try:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(f'{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n')
    except OSError:
        pass                                             # log aperto/bloccato da un altro programma: mai fermare il lavoro


REGISTRO_ATTESA = LY.path(OUT, 'log_pending')                                                  # (5.03)
_REG_LOCK = threading.Lock()

# (5.01) TESTI ITALIANI DEGLI ARCHIVI VECCHI: le note di registro.csv e i dettagli di _tipi.json scritti fino alla 5.0
# erano in parte in italiano. Solo per mostrarli (pagina LOG, schede): qui diventano inglesi, poi l'app li traduce nella
# lingua scelta. I file non si toccano. Una tabella sola, pezzo per pezzo (separati da ' · ').
_OLD_IT = [(re.compile(a), b) for a, b in (
    (r'^fuori squadra (-?[\d.]+) gradi$', r'out of square \1 degrees'),
    (r'^rettangolo esatto(?: \(angoli consumati: (\d+)\))?$', lambda m: 'exact rectangle' + (f' (worn corners: {m.group(1)})' if m.group(1) else '')),
    (r'^al vivo$', 'borderless'),
    (r'^mezzo formato$', 'half frame'), (r'^panoramica$', 'panoramic'), (r'^diapositiva$', 'slide'),
    (r'^bordo di carta coi denti \(([\d.]+) mm\)$', r'paper border with teeth (\1 mm)'),
    (r'^lati dritti sul bordo vero$', 'straight sides on the real edge'),
    (r'^cartoncino con cornice spessa$', 'card mount with a thick frame'),
    (r'^rettangolo non riuscito: (.*)$', r'rectangle failed: \1'),
    (r'^(.*) \(prima: ([^()]*)\)$', r'\1 · previous name: \2'),
)]

# (5.01) i formati della pellicola restano chiavi italiane (impostazioni, catalogo.json); solo per mostrarli
FMT_EN = {'mezzo formato': 'half frame', 'panoramica': 'panoramic', 'diapositiva': 'slide'}

def old_it_en(s):
    """(5.01) un testo di un archivio vecchio -> inglese dove lo riconosce (il resto resta com'e')"""
    if not s or not isinstance(s, str): return s
    out = []
    for p in s.split(' · '):
        for rx, en in _OLD_IT:
            if rx.search(p): p = rx.sub(en, p, count=1); break
        out.append(p)
    return ' · '.join(out)


def registro_append(row):
    """Una riga nel registro. Se registro.csv e' aperto in Excel (bloccato), la riga va in _registro_in_attesa.csv
    e viene aggiunta appena il file si libera: una scansione non si ferma MAI per questo (CS 9/11/2026)."""
    with _REG_LOCK:
        rows = []
        try:
            if os.path.exists(REGISTRO_ATTESA):
                with open(REGISTRO_ATTESA, newline='', encoding='utf-8') as f: rows = list(csv.reader(f, delimiter=';'))
        except OSError:
            rows = []
        had = len(rows)
        if row is not None: rows.append([str(x) for x in row])
        if not rows: return True
        try:
            with open(REGISTRO, 'a', newline='', encoding='utf-8') as f:
                csv.writer(f, delimiter=';').writerows(rows)
            if had:
                try: os.replace(REGISTRO_ATTESA, REGISTRO_ATTESA + LY.FILES['log_pending_done'])   # (5.03)
                except OSError: pass
                log_line(f'registro: aggiunte {had} righe rimaste in attesa (il file era aperto)')
            return True
        except OSError:
            if row is not None:
                try:
                    with open(REGISTRO_ATTESA, 'a', newline='', encoding='utf-8') as f:
                        csv.writer(f, delimiter=';').writerow([str(x) for x in row])
                except OSError:
                    pass
                if not had: log_line(f'{os.path.basename(REGISTRO)} e\' aperto in un altro programma: le righe aspettano in {os.path.basename(REGISTRO_ATTESA)}')   # (5.03)
            return False


def quanti(n, cosa):
    """(5.34) '1 photo', '2 photos': il numero con la sua parola, per i messaggi (prima diceva '1 photos')"""
    return f'{n} {cosa}' + ('' if n == 1 else 's')


def load_state():
    try:
        with open(STATE, encoding='utf-8') as fh: d = json.load(fh)
        if isinstance(d, dict): return d
    except Exception: pass
    return {'counter': 0, 'last_front': []}                    # (5.33) mancante o rovinato: si riparte, i numeri li danno le foto nella cartella


CORE_KEYS = ('rullino', 'twain_probe', 'ice_caps', 'ice_none', 'film_wia_no', 'film_limits', 'film_known', 'feeder_fine')


_STATE_LOCK = threading.Lock()


def save_state(s):
    """(4.17) un salvataggio alla volta e mai un errore che fermi il lavoro: due thread che salvavano insieme si
    rubavano lo stesso stato.json.tmp (FileNotFoundError nel log)."""
    with _STATE_LOCK:
        try:
            _save_state(s)
        except Exception:
            log_line(os.path.basename(STATE) + ' non salvato: ' + traceback.format_exc()[-300:])   # (5.03)


def _save_state(s):
    # chi salva con una copia vecchia non deve cancellare quello che il motore ha scritto nel frattempo
    try:
        with open(STATE, encoding='utf-8') as fh: disk = json.load(fh)
        if not isinstance(disk, dict): disk = {}
    except Exception:
        disk = {}
    for k in CORE_KEYS:
        if k not in disk: continue
        if k == 'rullino':
            s[k] = max(int(disk.get(k) or 0), int(s.get(k) or 0))      # il numero del rullino non torna mai indietro
        elif k in ('film_known', 'feeder_fine') or k not in s or s[k] is None:          # (5.33) film_known lo scrive solo film_known_put, feeder_fine solo feeder_fine
            s[k] = disk[k]
    upath.scrivi(STATE, json.dumps(dict(s), indent=1).encode('utf-8'))


# ------------------------------------------------------------------ worker (unico thread che parla con lo scanner)
class Cancelled(Exception):
    pass


class ScanNeedsUser(Exception):
    """(3.78) lo scanner ha bisogno di chi scansiona (coperchio aperto, carta inceppata, alimentatore vuoto): niente riavvii"""


class ScanDenied(Exception):
    """(5.34) Windows o il driver hanno risposto "accesso negato" alla passata"""


class ScanTimeout(Exception):
    pass


class ScanFailed(Exception):
    pass


class ScannerMissing(Exception):
    pass


def _plan_passes(bboxes, dpi, budget_mp=None, gap_in=0.6, cap_mp=160.0):
    """(3.53) quali foto fare insieme in UNA passata. Lo scanner impiega quasi lo stesso tempo per una riga larga o
    stretta: due foto affiancate costano come una. Si uniscono le foto che si sovrappongono in altezza o che distano
    meno di gap_in pollici, se la passata comune resta sotto il limite del driver e della memoria.
    -> {indice foto: gruppo} solo per i gruppi con almeno 2 foto"""
    n = len(bboxes)
    if n < 2: return {}
    lim = min(cap_mp, (budget_mp or cap_mp) * 0.9) * 1e6
    order = sorted(range(n), key=lambda i: bboxes[i][1])
    groups, cur, U = [], [], None
    def area(u): return (u[2] - u[0]) * (u[3] - u[1]) * dpi * dpi
    for i in order:
        x, y, w, h = bboxes[i]
        if w * h * dpi * dpi > lim:                       # da sola e' gia' al limite: passata sua
            if cur: groups.append(cur)
            groups.append([i]); cur, U = [], None; continue
        b = (x, y, x + w, y + h)
        if U is not None:
            nu = (min(U[0], b[0]), min(U[1], b[1]), max(U[2], b[2]), max(U[3], b[3]))
            if b[1] - U[3] <= gap_in and area(nu) <= lim:
                cur.append(i); U = nu; continue
            groups.append(cur)
        cur, U = [i], b
    if cur: groups.append(cur)
    return {i: g for g, mem in enumerate(groups) if len(mem) > 1 for i in mem}


def _GROUPS_INFO(plan, bboxes, gid):
    mem = sorted(i for i, g in plan.items() if g == gid)
    x0 = min(bboxes[i][0] for i in mem); y0 = min(bboxes[i][1] for i in mem)
    x1 = max(bboxes[i][0] + bboxes[i][2] for i in mem); y1 = max(bboxes[i][1] + bboxes[i][3] for i in mem)
    return x0, y0, x1 - x0, y1 - y0, mem


def _user_msg(errf):
    """(3.78) il messaggio per chi scansiona scritto da scan_proc (riga SCANNER_UTENTE:codice:messaggio)"""
    try:
        for l in open(errf, encoding='utf-8', errors='replace').read().splitlines():
            if l.startswith('SCANNER_UTENTE:'): return l.split(':', 2)[2].strip()
    except OSError:
        pass
    return 'The scanner needs you: check the lid and the paper, then try again.'


def _mem_mp(n=1):
    """(5.32) quanti milioni di pixel puo' avere una foto con la memoria libera adesso: ~40 byte per pixel fra lettura, taglio e
    restauro, di piu' a 48 bit e con piu' passate; con piu' foto in fila ce ne sono due in lavorazione. Mai oltre 500 (4 GB in un TIFF)"""
    hq, ps = bool(QUALITY.get('bit16')), max(1, min(4, int(QUALITY.get('passate') or 1)))
    per_px = 40 + (24 if hq else 0) + (ps - 1) * (6 if hq else 3)
    libera = (engine._ram_free_mb() or 4000) * 2 ** 20 * 0.85
    return max(20.0, min(500.0, libera / per_px / (1.5 if n > 1 else 1) / 1e6))


def si_ferma(backend):
    """(5.33) i driver che si possono fermare a meta' passata: quelli di rete, quello di macOS, SANE su Mac e Linux hanno un comando di
    annullamento. WIA e TWAIN no: interrotti mentre trasmettono bloccano il V600 (e molti altri) finche' non lo si spegne"""
    return backend in ('escl', 'esclusb', 'wsd', 'ipp', 'ica') or backend in ('sane', 'sane-film') and os.name != 'nt'


class Worker(threading.Thread):
    def __init__(self, ui_q):
        super().__init__(daemon=True)
        self.jobs = queue.Queue(); self.ui = ui_q; self.cancel = threading.Event(); self.hard = threading.Event()
        self.proc = None; self.needs_reset = False; self.last_ok = 0.0; self.busy = False
        self._riavviato = False                 # (5.34) il servizio di Windows si riavvia una volta sola per richiesta (run la fa ripartire)
        self.health = None                      # monitor dello stato dello scanner (impostato dal server)

    def say(self, kind, **kw):
        self.ui.put((kind, kw))

    def scan(self, dpi, x=0.0, y=0.0, w=0.0, h=0.0, path=None, color=True, backend=None):
        """Una passata dello scanner con recupero automatico (occupato, bloccato, servizio inceppato)."""
        if self.needs_reset:
            self.reset_scanner()
        if getattr(self, 'after_kill', False):
            self.after_kill = False
            self.say('status', text='The last scan was interrupted: letting the scanner settle a few seconds…')
            try: free_scanner(kill_orphans=True)
            except Exception: log_line(traceback.format_exc())
            time.sleep(4)
        mpx = (w * dpi) * (h * dpi) / 1e6
        limit = 45 + mpx * 4.0
        if backend in ('sane-film', 'wia-film'): limit = max(limit, 1800)   # tutta la pellicola ad alta risoluzione: minuti
        if (backend or CFG.get('backend')) == 'escl':            # (5.31) scanner di rete: piu' lenti, e aspetta gia' escl.py finche' lavorano
            limit = max(limit, 150 + (mpx or 8.5 * 11.7 * dpi * dpi / 1e6) * 8)
        if (backend or CFG.get('backend')) == 'ica': limit += 35       # (5.34) macOS puo' metterci 30 s solo ad aprire lo scanner: la passata non va uccisa prima
        if getattr(self, '_want16', False): limit *= 2           # (5.31) 48 bit: il doppio dei dati da trasferire
        if (backend or CFG.get('backend')) == 'remoto':          # (5.32) scanner condiviso: la fila e i recuperi li fa l'SCN che ce l'ha
            try:
                img = self._scan_once(dpi, x, y, w, h, path, color, 7200, backend)
                self.last_ok = time.time(); return img
            except engine.ScannerBusy as e:
                raise ScanNeedsUser('The shared scanner is still busy: ' + (str(e) or 'try again later') + '.')
        if time.time() - self.last_ok > 8 * 60:
            # dopo una pausa molti scanner spengono la lampada: la prima passata include il riscaldamento
            limit += 90
            self.say('status', text='The scanner is getting ready (after a pause the lamp can take up to 60 s)…')
        m = getattr(self, '_mem', None)                  # (5.34) appena fallita per la memoria, uguale o piu' grande: non si richiede
        if m and not backend and m[:2] == (_cfg_key(), dpi) and (w * h or 1e9) >= m[2] * .99 and time.time() - m[3] < 300:
            return self._meno_memoria(dpi, x, y, w, h, path, color, limit, backend)
        calma = fuori = chiusa = False
        giri = 5 if os.name == 'nt' else 3                 # (5.34) su Mac e Linux non c'e' un servizio da riavviare: tre prove, con 3 e 6 secondi in mezzo
        for attempt in range(giri):
            if self.cancel.is_set(): raise Cancelled()
            try:
                img = self._scan_once(dpi, x, y, w, h, path, color, limit, backend)
                self.last_ok = time.time()
                # (5.34) il riavvio di prima e' servito e sono passati dieci minuti: un blocco nuovo, piu' avanti nello stesso lavoro, ha di nuovo il suo
                if self._riavviato and self.last_ok - getattr(self, '_riavviato_t', self.last_ok) > 600: self._riavviato = False
                return img
            except (Cancelled, ScanNeedsUser):
                raise
            except ScanDenied as e:
                # (5.34) riavviare il servizio non cambia niente e chiede i permessi di amministratore ogni volta: una prova con l'altro
                # driver dello stesso scanner, se c'e', e poi si dice cosa fare
                log_line(f'accesso negato dallo scanner ({e}): lo rifiuta Windows o il driver, non riavvio il servizio e non riprovo')
                img = None if backend else self._try_other_drivers(dpi, x, y, w, h, path, color, limit)
                if img is not None: return img
                raise ScanNeedsUser(DENIED_MSG)
            except engine.ScannerBusy as e:
                why = 'occupato'
                if str(e): log_line(f'scanner occupato: {e}')
                be_now = backend or CFG.get('backend', driver_serie())
                if be_now == 'ica' and 'la sessione con lo scanner non si e\' aperta' in str(e):
                    # (5.34) mezzo minuto di attesa ogni volta. Chi l'ha chiesta l'ha anche chiusa: si riprova una volta, poi si dice cosa fare
                    if chiusa: raise ScanNeedsUser(SESSION_MSG)
                    chiusa = True
                if be_now == 'wsd':
                    # (4.63) scanner di rete WSD (multifunzione da ufficio): riavviare servizi non serve. Prima si
                    # passa all'eSCL dello stesso apparecchio, se c'e'; se no si dice cosa premere sul pannello.
                    img = self._wsd_to_escl(dpi, x, y, w, h, path, color, limit)
                    if img is not None: return img
                    raise ScanNeedsUser(WSD_PANEL_MSG)
            except ScanTimeout:
                why = 'bloccato'
            except ScannerMissing as e:
                why = 'non trovato'; fuori = 'not reachable' in str(e)       # (5.34) Windows lo elenca, ma non si apre
                if str(e): log_line(f'scanner non trovato: {e}')
            except Exception as e:                       # qualsiasi altro intoppo: si recupera comunque
                if senza_memoria(backend or CFG.get('backend'), e): return self._meno_memoria(dpi, x, y, w, h, path, color, limit, backend)     # (5.34)
                why = 'in errore'; log_line(f'passata fallita: {e}')
            log_line(f'scanner {why} (tentativo {attempt + 1})')
            if self.cancel.is_set(): raise Cancelled()
            if attempt == 1 and why == 'in errore' and not backend:
                # il driver risponde ma sbaglia: prima dei riavvii pesanti provo l'altro driver dello stesso scanner
                img = self._try_other_drivers(dpi, x, y, w, h, path, color, limit)
                if img is not None: return img
            if os.name != 'nt':                           # (5.34) dopo l'ultima prova non si aspetta
                if attempt == giri - 1: break
                self.say('status', text=f'Scanner {WHY_EN.get(why, why)}: retrying…'); time.sleep(3 * (attempt + 1)); continue
            if not is_wia():                              # TWAIN: niente servizio Windows da riavviare, si riprova
                self.say('status', text=f'Scanner {WHY_EN.get(why, why)}: retrying…'); free_scanner(kill_orphans=True); time.sleep(3 + 2 * attempt); continue
            if attempt == 0 and why in ('occupato', 'in errore') and wia_state() == 'RUNNING':
                self.say('status', text=f'Scanner {WHY_EN.get(why, why)}: closing stuck programs and passes, retrying…')
                try: free_scanner(kill_orphans=True)
                except Exception: log_line(traceback.format_exc())
                time.sleep(2); continue
            if why == 'non trovato' and attempt == 0:
                self.say('status', text='Scanner not found: waiting for Windows to reconnect it…'); time.sleep(5); continue
            # (5.34) riavviare il servizio chiede quasi sempre i permessi di amministratore: una volta sola per richiesta. Se dopo non va
            # ancora si aspetta un attimo e si riprova senza toccare niente; poi l'altro driver, e si dice cosa fare
            if not self._riavviato: self.reset_scanner(f'Scanner {WHY_EN.get(why, why)}: '); continue
            if calma or why not in ('occupato', 'in errore'): break
            calma = True; log_line('servizio scanner gia\' riavviato per questa richiesta: aspetto e riprovo senza riavviarlo')
            self.say('status', text=f'Scanner {WHY_EN.get(why, why)}: retrying…'); time.sleep(6)
        if os.name == 'nt' and is_wia() and why == 'non trovato':
            # un altro riavvio non fa ricomparire uno scanner che Windows non vede
            img = self._try_other_drivers(dpi, x, y, w, h, path, color, limit) if fuori and not backend else None
            if img is not None: return img
            import vicini
            raise RuntimeError(vicini.in_prestito(CFG) or 'Windows cannot see the scanner. Turn it off and on, or unplug and replug the USB cable, then try again.')
        if not backend:
            img = self._try_other_drivers(dpi, x, y, w, h, path, color, limit)
            if img is not None: return img
            if why != 'non trovato' and not getattr(self, '_grezza', False) and self._fallback_folder():     # (5.32) non per chi scansiona da lontano
                raise RuntimeError(FOLDER_FALLBACK_MSG)
        if os.name != 'nt': raise RuntimeError(NOANSWER_MSG)
        if is_wia(): raise RuntimeError(NOANSWER_MSG if getattr(self, '_non_dato', False) else RESET_MSG)
        raise RuntimeError('The scanner is not responding even after 4 resets. Turn it off, wait 5 seconds and turn it on again. '
                           'If it keeps happening with this scanner: SCANNER → try its TWAIN driver, or FOLDER mode.')

    def _meno_memoria(self, dpi, x, y, w, h, path, color, limit, backend):
        """(5.34) lo scanner ha detto che non ha abbastanza memoria: la stessa richiesta fallirebbe ancora. Uno scanner WSD si prova con
        l'eSCL dello stesso apparecchio; se no si scende alle risoluzioni piu' basse che LUI dichiara. L'immagine resta coi suoi dpi veri
        (_dpi_img): chi l'ha chiesta lo legge e lo scrive sulla foto"""
        be = backend or CFG.get('backend')
        self._mem = (_cfg_key(), dpi, w * h or 1e9, time.time())
        log_line(f'lo scanner non ha abbastanza memoria per {f"{w:.1f}x{h:.1f} pollici" if w * h else "tutto il vetro"} a {dpi} dpi ({be}): non ripeto la stessa passata')
        if be == 'wsd' and not backend:
            img = self._wsd_to_escl(dpi, x, y, w, h, path, color, limit)
            if img is not None: return img
        i = getattr(self, '_info_piena', None) or {}
        for r in piu_basse(dpi, i.get('resolutions') or []) if i.get('backend') == be and CFG.get('id') in (None, i.get('id')) else ():
            if self.cancel.is_set(): raise Cancelled()
            self.say('status', text=f'The scanner does not have enough memory for this scan at {dpi} dpi: trying {r} dpi…')
            try: img = self._scan_once(r, x, y, w, h, path, color, limit, backend)
            except (Cancelled, ScanNeedsUser): raise
            except Exception as e:
                if senza_memoria(be, e): log_line(f'niente memoria neanche a {r} dpi'); continue
                log_line(f'a {r} dpi: {type(e).__name__} {e}'); break
            self.last_ok = time.time(); log_line(f'memoria dello scanner: fatta a {r} dpi al posto di {dpi}')
            self.say('status', kind_='warn', text=f'The scanner does not have enough memory for {dpi} dpi: this scan was made at {r} dpi.')
            return img
        raise ScanNeedsUser(MEMORY_MSG)

    def _wsd_to_escl(self, dpi, x, y, w, h, path, color, limit):
        """(4.63) Lo scanner WSD non accetta la scansione: si cerca l'eSCL (AirPrint / Mopria) sullo stesso apparecchio.
        Se risponde lo si usa da subito e resta scelto (con l'eSCL non serve toccare il pannello)."""
        if getattr(self, '_wsd_escl_tried', 0) and time.time() - self._wsd_escl_tried < 120: return None
        self._wsd_escl_tried = time.time()
        try:
            import escl
            host = escl.host_of(CFG.get('id') or '')
            self.say('status', text=f'The printer does not accept the WSD scan: looking for its AirScan / eSCL at {host}…')
            base = escl.find_on_host(host)
        except Exception:
            log_line(traceback.format_exc()); base = None
        log_line(f'WSD occupato: eSCL sullo stesso apparecchio: {base or "non risponde"}')
        if not base: return None
        try:
            img = self._scan_once(dpi, x, y, w, h, path, color, limit + 60, 'escl', base)
        except Cancelled:
            raise
        except Exception as e:
            log_line(f'eSCL al posto di WSD non va ({e})'); return None
        name = re.sub(r'\s*\(WSD\)\s*$', '', CFG.get('name') or '') or host
        CFG.update(backend='escl', id=base, name=f'{name} · network')
        self.last_ok = time.time()
        log_line(f'uso eSCL {base} al posto di WSD')
        self.say('backend_switch', scanner={'backend': 'escl', 'id': base, 'name': CFG['name']}, temp=False,
                 text='SCN switched this printer to AirScan / eSCL: it scans without touching its panel, and it stays selected.')
        return img

    # ------------------------------------------------------------------ catena di riserva: WIA -> TWAIN -> cartella
    def _other_drivers(self):
        """Lo stesso scanner visto da un altro driver (WIA <-> TWAIN), riconosciuto dal modello nel nome."""
        import subprocess, re
        if os.name != 'nt': return []                    # (5.34) WIA e TWAIN: solo Windows
        cur = CFG.get('backend', driver_serie())
        py = sys.executable.replace('pythonw.exe', 'python.exe')
        try:
            r = subprocess.run([py, os.path.join(HERE, 'scan_proc.py'), '--list', '--twain'], capture_output=True, text=True,
                               timeout=60, creationflags=NOWIN)
            devs = json.loads((r.stdout or '[]').strip().splitlines()[-1])
        except Exception:
            log_line(traceback.format_exc()); return []
        others = [d for d in devs if d.get('backend') in ('wia', 'twain') and d.get('backend') != cur and not d.get('error')]
        return match_devices(CFG.get('name') or '', others)

    def _try_other_drivers(self, dpi, x, y, w, h, path, color, limit):
        if getattr(self, '_chain_tried', 0) and time.time() - self._chain_tried < 120: return None
        self._chain_tried = time.time()
        for d in self._other_drivers():
            if self.cancel.is_set(): raise Cancelled()
            lab = 'TWAIN' if d['backend'] == 'twain' else 'WIA'
            self.say('status', text=f'The {CFG.get("backend", driver_serie()).upper()} driver is not working: trying the {lab} driver of the same scanner…')
            log_line(f'catena di riserva: provo {d}')
            for _ in range(2):
                try:
                    try: free_scanner(kill_orphans=True)
                    except Exception: pass
                    img = self._scan_once(dpi, x, y, w, h, path, color, limit + 60, d['backend'], d.get('id'))
                except Cancelled:
                    raise
                except Exception as e:
                    log_line(f'catena di riserva: {lab} non va ({e})'); time.sleep(2); continue
                old = dict(CFG); CFG.update(backend=d['backend'], id=d.get('id'), name=d.get('name') or CFG.get('name', ''))
                self.last_ok = time.time()
                log_line(f'catena di riserva: uso {lab} al posto di {old.get("backend")}')
                self.say('backend_switch', scanner={'backend': CFG['backend'], 'id': CFG.get('id'), 'name': CFG.get('name', '')}, temp=False,
                         text=f'SCN switched to the {lab} driver of this scanner: it works, and it stays selected.')
                return img
        return None

    def _fallback_folder(self):
        """Ultimo anello: nessun driver va. Passo alla modalita' cartella SOLO per questa sessione (alla prossima
        apertura SCN riprova lo scanner): si scansiona col programma dello scanner e SCN fa il resto."""
        h = self.health
        try:
            if h is not None and h.check(force=True) == 'scollegato': return False   # scanner spento: non e' colpa dei driver
        except Exception:
            pass
        CFG.update(backend='cartella')
        log_line('catena di riserva: nessun driver va, modalita\' cartella per questa sessione')
        self.say('backend_switch', scanner={'backend': 'cartella', 'id': None, 'name': ''}, temp=True, text=FOLDER_FALLBACK_MSG)
        self.guida_cartella('nodriver')
        return True

    def guida_cartella(self, motivo):
        """(5.33) Qui SCN non puo' scansionare da solo: lo spiega la finestra, coi passi da fare. La cartella la apre chi usa SCN, col
        tasto. motivo: film (nessun driver che accenda la luce), film_nolight (provato: non l'accende), nodriver (nessun driver risponde)"""
        uni = False
        if motivo != 'nodriver' and os.name != 'nt':         # su Mac e Linux SCANNER elenca anche i driver SANE del sistema, e film_sane li usa
            try: import sane; uni = bool(sane.available())
            except Exception: pass
        self.say('guida_cartella', motivo=motivo, cartella=LY.display_path('inbox'), percorso=os.path.abspath(DIR_ARRIVO), universale=uni)

    def reset_scanner(self, prefix=''):
        if non_windows('riavvio del servizio scanner'): self.needs_reset = False; return      # (5.34)
        if self._riavviato: log_line('servizio scanner gia\' riavviato per questa richiesta: non lo rifaccio'); return      # (5.34)
        self._riavviato = True; self._riavviato_t = time.time()
        self.say('status', text=prefix + 'restarting the Windows scanner service. If Windows asks, press Yes…')
        try: free_scanner(kill_orphans=True)
        except Exception: log_line(traceback.format_exc())
        try:
            ok = restart_wia()
        except Exception:
            log_line(traceback.format_exc()); ok = False
        self._non_dato = ok is None; self.needs_reset = ok is False                          # (5.34) permesso rifiutato (None): non lo si richiede da soli
        self.say('status', text='Scanner restored.' if ok else 'The scanner service was not restarted: Windows did not get your permission.' if ok is None else 'Reset not confirmed: will retry at the next pass.')
        time.sleep(3)

    def _scan_once(self, dpi, x, y, w, h, path, color, limit, backend=None, dev_id=None):
        import subprocess
        out = path or LY.path(OUT, 'preview_tmp')                                                # (5.03)
        if os.path.exists(out): os.remove(out)
        errf = LY.path(OUT, 'scan_err'); ff = self._via_stop()                                   # (5.03)
        py = sys.executable.replace('pythonw.exe', 'python.exe')
        with open(errf, 'w', encoding='utf-8') as ef:
            p = subprocess.Popen([py, os.path.join(HERE, 'scan_proc.py'), str(int(dpi)), f'{x:.4f}', f'{y:.4f}', f'{w:.4f}', f'{h:.4f}',
                                  '1' if color else '0', out, backend or CFG.get('backend', driver_serie()), (dev_id or CFG.get('id')) or ''],
                                 stdout=ef, stderr=ef, env=dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8', SCN_STOP=ff, SCN_SCANNER='' if dev_id else str(CFG.get('name') or ''),
                                                                **({'SCN_BITS16': '1'} if getattr(self, '_want16', False) else {})),
                                 creationflags=NOWIN)
            self.proc = p; t0 = time.time(); warned = False; warned_stop = False; t_stop = 0; sa = si_ferma(backend or CFG.get('backend', driver_serie()))
            remoto = (backend or CFG.get('backend')) == 'remoto'; detto = ''
            try:
                while p.poll() is None:
                    if remoto:                         # (5.32) la passata la fa un altro computer: STOP e' subito, e si dice a che punto e'
                        warned = True; detto = self._stato_remoto(errf, detto)
                        if self.hard.is_set() or (self.cancel.is_set() and 'waiting' in detto): p.kill(); p.wait(); raise Cancelled()
                    if sa and self.hard.is_set(): t_stop = self._ferma_passata(p, ff, t_stop)      # (5.33)
                    elif self.hard.is_set() and not warned_stop:
                        warned_stop = True       # la passata finisce da sola (ucciderla blocca lo scanner), poi mi fermo
                        self.say('status', text='Stopping: letting this pass finish so the scanner does not lock up…')
                    el = time.time() - t0
                    if el > limit:
                        p.kill(); p.wait(); raise ScanTimeout()
                    if not warned and el > min(25, limit * 0.5):
                        warned = True
                        self.say('status', text=f'The scanner is taking longer than usual… if it does not respond within {int(limit - el)} s it will be unlocked automatically.')
                    time.sleep(0.2)
            finally:
                self.proc = None; self._via_stop()
        if self.hard.is_set(): raise Cancelled()
        if p.returncode == 3:
            try:                                          # (4.63) il motivo che ha dato lo scanner, se c'e'
                det = [l.strip() for l in open(errf, encoding='utf-8', errors='replace').read().splitlines() if l.strip() and not l.startswith(('SCN-STATO', 'SCANNER_OCCUPATO'))]
            except OSError:
                det = []
            raise engine.ScannerBusy(det[0] if det else '')
        if p.returncode == 4:
            try:                                          # (5.34) perche', per il registro. L'elenco di quello che vede Windows no: ha i nomi dei telefoni
                with open(errf, encoding='utf-8', errors='replace') as fh: det = [l.strip()[:200] for l in fh if 'not reachable' in l or 'apertura dello scanner non riuscita' in l]
            except OSError: det = []
            raise ScannerMissing(det[0] if det else '')
        if p.returncode == 5:
            raise ScanNeedsUser(_user_msg(errf))
        if p.returncode == 7: raise ScanDenied('0x80070005')
        if p.returncode != 0:
            full = open(errf, encoding='utf-8', errors='replace').read().strip()
            log_line(f'errore della passata (codice {p.returncode}):\n' + (full[-3000:] if full else '(nessun messaggio)'))
            err = [l for l in full.splitlines() if l.strip() and not l.startswith(' ') and 'Traceback' not in l]
            raise ScanFailed(err[-1] if err else f'scan pass failed (code {p.returncode})')   # (5.01) testo in inglese
        self._last16 = None
        if getattr(self, '_want16', False):                  # (5.31) eSCL a 48 bit: si tiene anche l'immagine a 16 bit
            try:
                a16 = cv2.imdecode(np.fromfile(out, np.uint8), cv2.IMREAD_UNCHANGED)
                if a16 is not None and a16.dtype == np.uint16:
                    self._last16 = cv2.cvtColor(a16, cv2.COLOR_GRAY2BGR) if a16.ndim == 2 else a16[..., :3]
            except Exception:
                pass
        img, _ = load_any(out)
        info = {}
        try:
            info = json.load(open(out + '.json', encoding='utf-8')); os.remove(out + '.json')
        except Exception:
            pass
        if info.get('bed'): engine.set_bed(*info['bed'])
        if info:
            info['dpi'], riga = dpi_veri(img.shape[1], img.shape[0], info, dpi)                    # (5.33) il driver, controllato coi pixel
            if info['dpi'] == int(info['dpi']): info['dpi'] = int(info['dpi'])
            if riga: log_line(riga)
        self._info = info
        if not backend and not dev_id and is_wia(): scanner_seen(info.get('name'), info.get('film_item'))     # (5.33)
        if info.get('resolutions') or info.get('res_max'): self._info_piena = info
        if info: self.say('scanner_info', info=info)
        real = info.get('dpi') or dpi
        self._dpi_img = dpi if abs(real - dpi) <= 0.5 else int(round(real))           # (5.33) i dpi dell'immagine che si restituisce
        if real - dpi > 0.5 and not getattr(self, '_grezza', False):
            # lo scanner non ha quella risoluzione esatta: ha scansionato piu' fine, riporto ai dpi chiesti. (5.33) Se invece ne ha dati
            # MENO resta com'e': ingrandirla farebbe solo un numero finto. Chi l'ha chiesta legge _dpi_img
            f = dpi / float(real); self._dpi_img = dpi
            img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            if path is not None: cv2.imencode('.png', img)[1].tofile(out)
        if not color: img = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        if path is None:
            try: os.remove(out)
            except OSError: pass
        return img

    def _stato_remoto(self, errf, detto):
        """(5.32) l'ultima riga 'SCN-STATO ...' della passata su uno scanner condiviso, nella barra di stato quando cambia"""
        if CFG.get('backend') != 'remoto': return detto
        try:
            with open(errf, encoding='utf-8', errors='replace') as fh: r = [l[10:].strip() for l in fh if l.startswith('SCN-STATO ')]
        except OSError: return detto
        if r and r[-1] != detto: self.say('status', text=r[-1]); return r[-1]
        return detto

    def _via_stop(self):
        """il file con cui si dice alla passata di fermarsi (scan_proc.py lo guarda)"""
        f = LY.path(OUT, 'scan_err') + '.stop'
        try: os.remove(f)
        except OSError: pass
        return f

    def _ferma_passata(self, p, f, t):
        """(5.33) STOP due volte dove il driver sa fermarsi: glielo si chiede; se dopo 12 secondi e' ancora li' si chiude la passata.
        t = quando gliel'ho chiesto (0 = non ancora) -> t"""
        if not t:
            self.say('status', text='Stopping: the scanner has been told to stop…'); log_line('STOP: chiedo al driver di fermare la passata')
            open(f, 'w').close(); return time.time()
        if time.time() - t > 12 and p.poll() is None:
            log_line('STOP: il driver non ha risposto in 12 s, chiudo la passata'); p.terminate()
            try: p.wait(3)
            except Exception: p.kill(); p.wait()
        return t

    def kill_current(self):
        p = getattr(self, 'proc', None)
        if p is None or p.poll() is not None: return
        if getattr(self, 'proc_kind', '') == 'twain':
            bridge_stop(2)                 # il ponte chiude la passata come vuole TWAIN ed esce: lo scanner resta sano
            return
        # WIA: NON si uccide una passata in corso. Interromperla a meta' trasferimento lascia il V600 (e molti altri)
        # bloccato finche' non lo si spegne: si aspetta la fine della passata (pochi secondi) e poi ci si ferma.

    def run(self):
        while True:
            job, kw = self.jobs.get()
            self.cancel.clear(); self.hard.clear(); self.busy = True; esito = None; self._riavviato = False
            keep_awake(True)
            try:
                # (4.24) un file (trascinato o da ritagliare) non usa lo scanner: niente controllo dello scanner
                from_file = (job == 'preview' and kw.get('path')) or (job == 'scan' and kw.get('source'))
                if job not in ('film_reanalyze', 'film_restyle', 'doc_pdf') and not from_file:
                    self.prenota(); self.preflight()
                getattr(self, 'do_' + job)(**kw)
            except Cancelled:
                esito = ('fermata', 'the scan was stopped at the computer with the scanner')
                self.cancel.clear(); self.hard.clear()
                try: free_scanner(kill_orphans=True)
                except Exception: log_line(traceback.format_exc())
                if is_wia() and (self.needs_reset or wia_state() != 'RUNNING'):
                    self.reset_scanner('Stopped: ')
                self.say('cancelled')
            except Exception as e:
                log_line(traceback.format_exc()); esito = ('errore', str(e))
                self.say('error', text=str(e))
            finally:
                try: self._bg_wait()
                except Exception: log_line(traceback.format_exc())
                p_, self.presa = getattr(self, 'presa', None), None
                if p_:
                    try: p_.lascia()                       # (5.32) lo scanner torna a LanUSB
                    except Exception: log_line(traceback.format_exc())
                self.busy = False
                keep_awake(False)
                self.say('idle')
                if job == 'remoto': kw['fatto'](esito)

    def prenota(self):
        """(5.32) se LanUSB condivide questo scanner, glielo si chiede e lo si tiene per tutto il lavoro (vicini.py)"""
        import vicini
        if not vicini.attivo() or not vicini.e_locale(CFG): return      # di serie spento: non si chiama nessuno
        try:
            self.presa = vicini.prendi(CFG, lambda t: self.say('status', text=t),
                                       lambda: self.cancel.is_set() or self.hard.is_set(), log_line)
        except vicini.Annullata:
            raise Cancelled()

    def do_remoto(self, p, fatto=None):
        """(5.32) una passata per la postazione di un altro (condivisione.py): stessa strada delle passate di qui, col
        recupero automatico; l'immagine resta com'e' uscita dallo scanner. A fatto(errore o None) pensa run()."""
        r = p.ric; self._info = None
        self.say('busy', on=True, text=f'Shared scanner: scanning for {p.nome}…')
        if r['tipo'] == 'fogli':
            p.info, p.file = self._feeder_pass(r['dpi'], r['colore'], r['duplex'], r['max'], os.path.join(p.dir, 'pag'))
        else:
            f = os.path.join(p.dir, 'vetro.png'); a = (r['x'], r['y'], r['w'], r['h']); raw16 = None
            if r['bit16'] and r['w'] > 0 and r['h'] > 0:              # 48 bit: per la strada delle stampe (TWAIN o eSCL)
                q = dict(QUALITY); QUALITY.update(bit16=True, passate=1)
                try: img, raw16 = self._grab(r['dpi'], *a, 'fronte')
                finally: QUALITY.clear(); QUALITY.update(q)
                self._info = dict(getattr(self, '_info_piena', None) or {}, dpi=getattr(self, '_dpi_img', None) or r['dpi'])      # la postazione tiene anche risoluzioni e ottica
                cv2.imencode('.png', img if raw16 is None else raw16)[1].tofile(f)
            else:
                self._grezza = True
                try: self.scan(r['dpi'], *a, path=f, color=r['colore'])
                finally: self._grezza = False
            p.info = dict(self._info or {'dpi': r['dpi']}, bits=16 if raw16 is not None else 8); p.file = [f]
            p.info.setdefault('bed', [engine.BED_W_IN, engine.BED_H_IN])
        p.info.pop('pages', None)
        self.say('busy', on=False, text=f'Shared scanner: done for {p.nome}.')

    def do_feeder(self, dpi=300, color=True, duplex=False, max_pages=0, source='feeder', mode=None, opts=None, review=False):
        """DOCUMENTI. (3.78) dall'ALIMENTATORE (ADF): tutte le pagine caricate, anche fronte/retro. (3.82) anche dal
        VETRO, una pagina per volta, e ogni pagina viene resa leggibile (documenti.py): raddrizzata, carta pulita, via
        i buchi, via le pagine vuote. Le pagine vanno in SCANSIONI\\documenti\\DOC_data_ora\\ (una PNG per pagina).
        Dal vetro e dall'alimentatore con review le pagine si accumulano finche' non si chiede il PDF."""
        opts = dict(DOC_OPTS, **(opts or {})); mode = mode if mode in ('color', 'gray', 'bw') else ('color' if color else 'gray')
        dout = doc_dir()
        if source == 'glass':
            self.say('busy', on=True, text=f'Documents: scanning the page on the glass at {dpi} dpi…')
            self._dpi_img = None; img = self.scan(dpi, color=(mode == 'color'))
            self._doc_pages([(img, self._dpi_img or dpi)], dout, mode, opts, duplex=False)
            n = len(DOC['pages'])
            self.say('doc', pages=n, folder=dout)
            self.say('busy', on=False, text=f'Document: {n} page{"s" if n != 1 else ""} so far · put the next page on the glass and press SCAN ALL, or press MAKE PDF')
            self.say('ding', ok=True)
            return
        prefix = os.path.join(dout, '_pag')
        self.say('busy', on=True, text=f'Document feeder: scanning all the pages at {dpi} dpi' + (' (both sides)' if duplex else '') + '…')
        info, files = self._feeder_pass(dpi, color, duplex, max_pages, prefix)
        if not files: raise RuntimeError('Document feeder: no pages came out of the scanner.')
        for i, f in enumerate(files):
            img, _ = load_any(f)
            self._doc_pages([(img, info.get('dpi') or dpi)], dout, mode, opts, duplex=bool(info.get('duplex')), start=i, total=len(files))
            del img
            try: os.remove(f)
            except OSError: pass
        if not DOC['pages']: raise RuntimeError('Document feeder: every page was blank.')
        if info.get('interrotto'):                             # (5.33) inceppato a meta': le pagine fatte restano nel documento, il PDF si fa quando ci sono tutte
            n = len(DOC['pages']); self.say('doc', pages=n, folder=dout)
            self.say('busy', on=False, text=f'The feeder stopped after {n} page{"s" if n != 1 else ""}: they are kept. Load the other pages and press SCAN ALL, or press MAKE PDF.'); log_line('alimentatore interrotto: ' + info['interrotto'])
            self.say('ding', ok=False); return
        if review:
            self.say('doc', pages=len(DOC['pages']), folder=dout)
            self.say('busy', on=False, text='Documents: review the pages, then press MAKE PDF.')
            self.say('ding', ok=True)
        else:
            self.do_doc_pdf(text=bool(opts.get('text')))
        if info.get('dubbio'):                                 # (5.33) finito con un errore che non si conosce: il PDF c'e', ma l'ultimo foglio si controlla
            n = len(files); nuovo = feeder_fine(str(info.get('name') or scanner_name() or CFG.get('id') or CFG.get('backend') or ''), info['dubbio'])
            log_line(f'alimentatore: errore sconosciuto dopo {n} pagine, a vassoio vuoto: {info["dubbio"]}' + ('' if nuovo else ' (come le altre volte: questo scanner dice cosi\' che i fogli sono finiti)'))
            if nuovo:                                          # certi driver finiscono SEMPRE cosi': avvisare ogni volta insegnerebbe solo a non leggere l'avviso
                self.say('status', kind_='warn', text=f'The feeder ended with an unknown code after {n} page{"s" if n != 1 else ""}: check that the last page is there. SCN will not warn again for this code.'); self.say('ding', ok=False)

    def do_anim(self, nome, dpi=150, dopo=None, al_posto=None, campo=None, griglia=None):
        """(5.33) ANIMAZIONE: una passata = un fotogramma. campo None: il vetro intero, com'e'; se no {'px': i pixel del fotogramma, 'mm': il rettangolo
        del vetro}: si scansiona solo quello, e si riduce a quei pixel. Sempre a colori: il b/n e' una scelta dell'animazione e si puo' cambiare dopo
        (5.34) griglia: le misure dell'animazione (px, campo, griglia): il vetro intero, e ogni cella e' un fotogramma. L'immagine del vetro va anche alla finestra"""
        import animazione
        self.say('busy', on=True, text=f'Animation: scanning the sheet at {dpi} dpi…' if griglia else f'Animation: scanning the frame at {dpi} dpi…')
        with animazione.in_uso(nome):                          # finche' lo scanner va, l'animazione non cambia nome e non si cancella
            q = animazione.zona(campo['mm'], animazione.vetro()) if campo else ()
            self._dpi_img = None; img = self.scan(dpi, *q, color=True); dpi = self._dpi_img or dpi            # se lo scanner ne ha dati meno, il fotogramma lo dice
            vista = dict(img=img, dpi=dpi, zona=[v * 25.4 for v in q] if any(q) else None)
            if campo: img, dpi = animazione.ritaglia(img, dpi, *(campo['mm'][k] / 25.4 - q[k] for k in (0, 1)), campo['mm'][2] / 25.4, campo['mm'][3] / 25.4, campo['px'])
            n, altra = animazione.casa(nome, dpi, **(griglia or ({'px': campo['px'], 'campo': campo['mm']} if campo else {})))
            if griglia: ks = animazione.da_foglio(n, img, dpi, *((None, None) if altra else (dopo, al_posto)))
            else: ks = animazione.da_scansione(n, img, dpi, *((None, None) if altra else (dopo, al_posto)), campo=bool(campo))
        self.say('anim_nuovi', nome=n, k=ks, nuova=altra)
        self.say('anim_visto', nome=n, k=ks[0] if len(ks) == 1 and not campo and not griglia else None, rifatta=al_posto is not None, **vista)          # (5.34) la vista del vetro mostra l'ultima passata
        if altra: self.say('busy', on=False, text=''); self.say('status', kind_='warn', text=f'That animation is no longer there: the frame is safe in a new one, {n}.')
        elif griglia: self.say('busy', on=False, text=f'{len(ks)} frames scanned again.' if al_posto is not None else f'{len(ks)} frames added: put the next sheet on the glass and scan it.')
        else: self.say('busy', on=False, text='Frame scanned again.' if al_posto is not None else 'Frame added: move the objects and scan the next one.')
        self.say('ding', ok=True)

    def do_anim_vetro(self, nome=''):
        """(5.33) ANIMAZIONE, PREVIEW: tutto il vetro, svelto, per mettere il campo. Non diventa un fotogramma"""
        self.say('busy', on=True, text='Previewing the whole glass…')
        self._dpi_img = None; img = self.scan(PREVIEW_DPI, color=True); dpi = self._dpi_img or PREVIEW_DPI
        if self.cancel.is_set(): raise Cancelled()
        engine.set_bed(img.shape[1] / dpi, img.shape[0] / dpi)
        self.say('anim_vetro', img=img, nome=nome, dpi=dpi); self.say('busy', on=False, text='Place the field over the part of the glass you want, then press SCAN FRAME.'); self.say('ding', ok=True)

    def _feeder_pass(self, dpi, color, duplex, max_pages, prefix):
        """tutte le pagine dell'alimentatore in file prefix_NNN.png -> (info, file). (5.32) a parte: serve anche a chi scansiona da lontano"""
        import subprocess
        errf = LY.path(OUT, 'scan_err'); ff = self._via_stop(); t_stop = 0; sa = si_ferma(CFG.get('backend', driver_serie()))     # (5.03)
        py = sys.executable.replace('pythonw.exe', 'python.exe')
        with open(errf, 'w', encoding='utf-8') as ef:
            p = subprocess.Popen([py, os.path.join(HERE, 'scan_proc.py'), '--feeder', str(int(dpi)), '1' if color else '0', prefix,
                                  CFG.get('backend', driver_serie()), CFG.get('id') or '', '1' if duplex else '0', str(int(max_pages or 0))],
                                 stdout=ef, stderr=ef, env=dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8', SCN_STOP=ff, SCN_SCANNER=str(CFG.get('name') or '')), creationflags=NOWIN)
            self.proc = p
            detto = ''
            try:
                while p.poll() is None:                    # un lotto lungo puo' durare minuti: non si interrompe a meta' pagina
                    if CFG.get('backend') == 'remoto' and (self.hard.is_set() or (self.cancel.is_set() and 'waiting' in detto)):
                        p.kill(); p.wait(); raise Cancelled()       # (5.32) lo scanner e' altrove: ci pensa quel SCN
                    if sa and self.hard.is_set(): t_stop = self._ferma_passata(p, ff, t_stop)      # (5.33)
                    elif self.hard.is_set():
                        self.say('status', text='Stopping after the page being scanned…')
                    detto = self._stato_remoto(errf, detto)
                    time.sleep(0.3)
            finally:
                self.proc = None; self._via_stop()
        if t_stop and p.returncode != 0: raise Cancelled()     # con qualche pagina gia' fatta esce con 0: si tengono
        try:                                                   # (5.33) cosa ha detto il driver, sempre nel registro: dai report si capiva solo "non va"
            with open(errf, encoding='utf-8', errors='replace') as fh: dice = [l.strip() for l in fh if 'alimentatore' in l or 'SANE:' in l and 'scanimage' in l]
            for l in dice[:12]: log_line('  ' + l[:300])
        except OSError: pass
        if p.returncode == 5: log_line('alimentatore: ' + _user_msg(errf)); raise RuntimeError(_user_msg(errf))
        if p.returncode == 7: log_line('alimentatore: accesso negato (0x80070005), lo rifiuta Windows o il driver'); raise RuntimeError(DENIED_MSG)
        if p.returncode == 3: raise RuntimeError('The scanner is busy: close other scanning programs and try again.')
        if p.returncode == 4: raise RuntimeError(non_visto())
        if p.returncode != 0:
            full = open(errf, encoding='utf-8', errors='replace').read().strip()
            log_line('alimentatore non riuscito:\n' + full[-2000:])
            err = [l for l in full.splitlines() if l.strip() and not l.startswith(' ') and 'Traceback' not in l]
            raise RuntimeError('Document feeder: ' + (err[-1] if err else f'scan failed (code {p.returncode})'))
        info = json.load(open(prefix + '.json', encoding='utf-8')); os.remove(prefix + '.json')
        return info, info.get('pages') or []

    def _doc_pages(self, raw, dout, mode, opts, duplex=False, start=0, total=None):
        """pagine grezze [(immagine, dpi)] -> pulite e salvate nella cartella del documento"""
        import documenti
        _doc_ready()
        for i, (img, d) in enumerate(raw, start + 1):
            self.say('status', text=f'Documents: cleaning page {i} of {total or len(raw)}…')
            if opts.get('blank') and documenti.is_blank(img, d):
                if DOC['pages']: _doc_commit(DOC['pages'], vuote=DOC['vuote'] + 1)
                else: DOC['vuote'] += 1
                log_line(f'documenti: pagina {i} vuota, saltata'); continue
            out, inf = documenti.clean_page(img, d, straighten=bool(opts.get('straighten')), clean=bool(opts.get('clean')),
                                            holes=bool(opts.get('holes')), mode=mode, crop=bool(opts.get('crop')))
            if out.ndim == 2: out = cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)
            side = '' if not duplex else ('front' if i % 2 else 'back')
            n = _doc_add(dout, [(out, d)], side, scan=True)
            log_line(f'documenti: pagina {n} · {inf}')

    def do_doc_pdf(self, text=True):
        """PDF cercabile in ordine di bozza. Si ruota l'immagine in memoria, mai il PNG dell'archivio."""
        import documenti, pdfout, tempfile
        _doc_ready()
        pages, turns = DOC['pages'], DOC['turns']
        if not pages: raise RuntimeError('Documents: there are no pages yet. Scan a page first.')

        def check():
            if self.cancel.is_set() or self.hard.is_set(): raise Cancelled()

        check()
        self.say('busy', on=True, text=f'Documents: {quanti(len(pages), "page")} · making the PDF…')
        os.makedirs(DIR_EXPORT, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=DIR_EXPORT) as tmp:
            pdf = os.path.join(tmp, 'document.pdf')
            writer = pdfout.Writer(pdf, title='SCN · ' + datetime.datetime.now().strftime('%Y-%m-%d'), producer='SCN')
            read = 0
            try:
                for i, f in enumerate(pages, 1):
                    check()
                    try:
                        img, dpi, icc = pdfout.load_page(f)
                        k = turns.get(f, 0)
                        if k: img = np.ascontiguousarray(np.rot90(img, k))
                        lines = []
                        if text:
                            self.say('busy', on=True, text=f'Documents: reading the text of page {i} of {len(pages)}…')
                            lines, auto = documenti.read_lines(img, turn=f not in turns)
                            if auto and f not in turns: img = np.ascontiguousarray(np.rot90(img, auto))
                            if lines: read += 1
                        check()
                        writer.add(img, dpi, icc, lines=lines)
                        del img
                    except Cancelled: raise
                    except Exception as e:
                        raise RuntimeError(f'PDF not saved. Check page {i} ({os.path.basename(f)}) and retry. {e}') from e
                check()
                n = writer.close()
            except Exception:
                writer.abort()
                raise
            check()
            out = _doc_move_file(pdf, os.path.join(DIR_EXPORT, f'DOC_{datetime.datetime.now():%Y%m%d_%H%M%S}.pdf'))
        dout, vuote = DOC['dir'], DOC['vuote']
        log_line(f'documenti: {n} pagine in {dout} · testo su {read} · vuote saltate {vuote} · PDF {out}')
        doc_new()
        self.say('doc', pages=0, folder=None)
        self.say('feeder_done', folder=dout, pdf=out, pages=n)
        extra = (f' · {vuote} blank skipped' if vuote else '') + (f' · searchable text on {read}' if read else '')
        self.say('busy', on=False, text=f'Done: {quanti(n, "page")} in {LY.display_path("documents")} · PDF in {LY.display_path("export")}' + extra)   # (5.03)
        self.say('ding', ok=True)
        try: open_path(out)
        except Exception: pass

    def preflight(self):
        """Controllo prima di partire: scanner collegato, servizio attivo, nessun processo appeso."""
        h = self.health
        if h is None or CFG.get('backend') in ('cartella', 'remoto'): return      # (5.32) lo scanner di un altro computer: lo controlla lui
        h._svc_t = 0; h.check(force=True)              # niente valori vecchi: controllo adesso
        if is_wia() and (wia_state() != 'RUNNING' or h.state == 'servizio'):
            self.reset_scanner('Scanner service stopped: ')
        if h.state == 'scollegato':
            self.say('status', text='Scanner not visible: check it is on and connected. Waiting for it…')
            for _ in range(30):
                if self.cancel.is_set(): raise Cancelled()
                time.sleep(1); h.check(force=True)
                if h.state != 'scollegato': break
            else:
                import vicini                              # (5.32) forse c'e', ma e' in mano a un altro computer
                raise RuntimeError(vicini.in_prestito(CFG) or 'Scanner not found. Turn it on, check the USB cable and try again.')
        try: free_scanner(kill_orphans=True)    # nessuna passata rimasta appesa da prima
        except Exception: log_line(traceback.format_exc())

    def do_preview(self, auto=False, path=None):
        if CFG.get('backend') == 'cartella' or (path and os.path.dirname(path) == DIR_DROP):    # (4.24) file trascinati
            return self.do_import(path=path, auto=auto)
        if FILM.get('supporto') == 'pellicola':
            if path or pending_arrivals():
                return self.do_import(path=path, auto=auto)
            if CFG.get('backend') == 'sane':
                return self.film_sane()
            if is_wia() and self.film_direct(auto):
                return
            if is_wia(): return
            self.say('status', text=FILM_FOLDER_MSG); self.guida_cartella('film')
            return
        mode = FILM.get('supporto')
        if CFG.get('backend') in ('escl', 'sane', 'remoto') and mode == 'auto': mode = 'stampe'   # rete / SANE: stampe (pellicola: scegli FILM)
        tried = False
        if mode == 'auto' and getattr(self, '_auto_last', None) == 'film' and self._auto_can():      # (5.33)
            tried = True                                  # l'ultima volta era pellicola: provo prima la luce del coperchio
            if self._auto_film(auto): return
        self.say('busy', on=True, text='Previewing the whole glass…', total=1)
        if stand_in(): self.say('status', text=stand_in())     # (5.33) quello scelto non c'e': si dice quale si usa
        t = time.time()
        self._dpi_img = None; img = self.scan(PREVIEW_DPI, color=True)
        if self.cancel.is_set(): raise Cancelled()
        if self._dpi_img and self._dpi_img != PREVIEW_DPI:                 # solo per guardare: i riquadri si misurano a questa scala
            f = PREVIEW_DPI / float(self._dpi_img); img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        engine.set_bed(img.shape[1] / PREVIEW_DPI, img.shape[0] / PREVIEW_DPI)
        os.makedirs(DIR_ANTE, exist_ok=True)
        upath.imwrite(os.path.join(DIR_ANTE, f'{LY.preview_prefix()}{datetime.datetime.now():%Y%m%d_%H%M%S}.png'), img)
        if mode == 'auto':
            sus, why, fp = glass_suspects_film(img)
            log_line(f'auto: vetro {"senza foglio bianco / plastica nera" if sus else "con foglio bianco"} ({why})')
            old = getattr(self, '_auto_noflm', None)          # stesso vetro scuro appena controllato: niente pellicola
            same = old and time.time() - old[0] < 1800 and abs(old[1] - fp[0]) < 15 and abs(old[2] - fp[1]) < 0.03
            if sus and not tried and not same and self._auto_can():          # (5.33) solo se questo scanner puo' fare pellicola
                if self._auto_film(auto): return
                self._auto_noflm = (time.time(),) + fp
                self.say('busy', on=True, text='AUTO: no film in the holder → prints', total=1)
                t = time.time()
            self._auto_last = 'prints'
        found, bg, contrast = engine.find_prints(img, PREVIEW_DPI, instant=QUALITY.get('taglio') == 'instant')      # (5.32)
        boxes = [{'rect': r, 'on': True} for r, c in found]
        if QUALITY.get('taglio') == 'vetro': boxes = riquadro_vetro(img)       # (5.34)
        self.say('preview', img=img, boxes=boxes, secs=time.time() - t, auto=auto, dark=contrast, bg=bg)
        note, self._auto_note = getattr(self, '_auto_note', None), None
        if not note and stand_in(): note = stand_in(detto=True)       # (5.33) e una volta resta scritto alla fine
        if note: self.say('status', text=note)
        if not auto or not boxes:
            self.say('ding', ok=bool(boxes))

    def _auto_can(self):
        """(5.33) AUTO pensa alla pellicola solo se questo scanner puo' farla: lo dicono quello che SCN ricorda e i driver installati,
        senza aprirne nessuno. Una multifunzione col coperchio scuro costava 40 s di tentativi col driver di un altro scanner."""
        key, name = film_key(), scanner_name()
        try:
            fp = ds_mark(ds_files())
            if key in getattr(self, '_film_ko', ()): no = 'gia\' provata in questa sessione, non va'
            elif film_known().get('no', {}).get(key) == fp: no = 'il suo driver non ha la luce per la pellicola'
            elif film_last(): return True                 # ha gia' funzionato con questo scanner
            else:
                src = twain_sources(name, lambda t: self.say('status', text=t))
                import twain_bridge as TB
                if src is None or any(TB.is_same(name, n) for n in TB.rank_sources(src, name)): return True      # None: non si sa, decide il ponte
                no = 'nessun driver TWAIN di questo scanner' + (' (elemento pellicola solo in WIA: va scelta a mano)' if _SEEN.get('item') else '')
        except Exception:
            log_line(traceback.format_exc()); return True
        log_line(f'auto: niente pellicola con "{name or key}": {no} -> stampe')
        return False

    def _film_forget(self, pr=None):
        """(5.33) la pellicola con questo scanner: pr = la prova di AUTO fallita (la ricordo), None = funziona (dimentico i no)"""
        key = film_key(); ko = self.__dict__.setdefault('_film_ko', set())
        if pr is None:
            ko.discard(key); self._auto_noflm = None
            if key in film_known().get('no', {}): film_known_put(no={key: None})
            return
        ko.add(key)
        if pr.get('film_light') is False: film_known_put(no={key: ds_mark(ds_files())})      # lo dichiara il driver: vale anche domani

    def film_retry(self):
        """(5.33) Health: lo scanner e' stato spento o staccato. Quando torna, AUTO ci riprova"""
        if getattr(self, '_film_ko', None): self._film_ko.clear(); self._auto_noflm = None

    def _auto_film(self, auto):
        """AUTO: anteprima con la luce del coperchio; se c'e' un porta-pellicola si va in pellicola (il tipo -
        negativo colore, b/n o diapositiva - lo riconosce l'analisi), se no si torna alle stampe."""
        self.say('busy', on=True, text='AUTO: checking for film with the lid light…', total=1)
        try:
            r = self.film_twain(auto, verify=True)
        except Cancelled:
            raise
        except Exception as e:
            m, fida = str(e), film_trust()                 # (5.33)
            muto = fida and m.startswith(NOCOMM_MSG[:40]); hint = any(m == h[2] for h in HW_HINTS)
            if muto or m == FILM_DRIVER_MSG or not (film_last() or hint): self._film_forget({})      # basta per questa sessione, o finche' non lo si spegne e riaccende
            if muto: raise                                 # scanner che non risponde: lo dico, non e' un 'niente pellicola'
            if fida and m == FILM_DRIVER_MSG:              # (5.31) il vetro funziona: le stampe si fanno lo stesso, e lo si dice
                log_line('auto: il driver per la pellicola non risponde, si continua con le stampe')
                self._auto_note = FILM_DRIVER_AUTO_MSG; self._auto_last = 'prints'
                return False
            if hint: self._auto_note = m
            log_line(f'auto: prova pellicola fallita: {e}'); r = False
        if r is True:
            self._auto_last = 'film'; self._auto_noflm = None
            return True
        self._auto_last = 'prints'
        return False

    def film_sane(self):
        """Pellicola con un driver universale SANE: tutta l'area pellicola in 16 bit, poi la solita ricerca dei fotogrammi."""
        dpi = int(FILM.get('dpi') or 2400)
        name = LY.film_inbox_name(f'{datetime.datetime.now():%Y%m%d_%H%M%S}')   # (5.03)
        path = os.path.join(DIR_ARRIVO_FATTE, name)
        os.makedirs(DIR_ARRIVO_FATTE, exist_ok=True)
        self.say('busy', on=True, text=f'Film (universal driver): scanning the film area at {dpi} dpi (a few minutes)…', total=1)
        self._dpi_img = None; self.scan(dpi, 0, 0, 0, 0, path=path, color=True, backend='sane-film')
        self.do_film(path, FILM.get('tipo', 'auto'), orient=True, dpi_hint=self._dpi_img or dpi)
        return True

    def film_direct(self, auto=False):
        """Pellicola con la luce del coperchio comandata da SCN (se il driver lo permette)."""
        import subprocess
        fk, fd = getattr(self, '_film_fd', None) or (None, None)
        if fk != film_key(): fd = None                   # (5.33) era un altro scanner
        if fd is None and scanner_name() and (load_state().get('film_wia_no') == wia_key() or _SEEN.get('item') is False):
            fd = False                                   # gia' visto: il driver WIA di questo scanner non ha la pellicola
        if fd is None:
            self.say('busy', on=True, text='Film: checking whether the scanner driver controls the lid light…', total=1)
            txt = os.path.join(HERE, 'diagnosi_pellicola.txt'); png = LY.path(OUT, 'film_test')   # (5.03)
            py = sys.executable.replace('pythonw.exe', 'python.exe')
            try:
                free_scanner(kill_orphans=True)
                r = subprocess.run([py, os.path.join(HERE, 'scan_proc.py'), '--film-probe', CFG.get('id') or '', txt, png],
                                   capture_output=True, text=True, timeout=180, creationflags=NOWIN,
                                   env=dict(os.environ, SCN_SCANNER=str(CFG.get('name') or '')))
                res = json.loads((r.stdout or '{}').strip().splitlines()[-1] or '{}')
            except Exception as e:
                log_line(traceback.format_exc()); res = {'ok': False, 'note': str(e)}
            log_line(f'prova pellicola diretta: {res} (dettagli in diagnosi_pellicola.txt)')
            fd = bool(res.get('ok'))
            if res.get('name'): scanner_seen(res['name'])         # (5.33) quale scanner ha risposto davvero
            self._film_fd = (film_key(), fd)
            if not fd and 'no film item' in str(res.get('note', '')):
                st = load_state(); st['film_wia_no'] = wia_key(); save_state(st); _SEEN['item'] = False
        if not fd and (_SEEN.get('item') is False or load_state().get('film_wia_no') == wia_key()):
            # (5.33) ne' in WIA ne' un driver TWAIN di questo scanner: lo dico subito, senza aprire il driver di un altro
            import twain_bridge as TB
            src = twain_sources(scanner_name(), lambda t: self.say('status', text=t))
            if src is not None and not TB.rank_sources(src, scanner_name(), film_last()):
                log_line(f'pellicola: nessuna luce per la pellicola e nessun driver TWAIN di "{scanner_name()}" (installati: {src})')
                if stand_in(sempre=True):
                    raise RuntimeError(f'FILM: {CFG["name"]} is not connected, and {scanner_name()}, used in its place, has no film light. '
                                       f'Connect {CFG["name"]}, then press PREVIEW again.')
                raise RuntimeError(FILM_NOUNIT_MSG)
        if not fd and self.film_twain(auto):
            return True
        if not fd:
            self.say('status', text=FILM_FOLDER_MSG); self.guida_cartella('film_nolight')      # il perche' sta in diagnosi_pellicola.txt
            return True
        dpi = int(FILM.get('dpi') or 2400)
        name = LY.film_inbox_name(f'{datetime.datetime.now():%Y%m%d_%H%M%S}')   # (5.03)
        path = os.path.join(DIR_ARRIVO_FATTE, name)
        self.say('busy', on=True, text=f'Film: scanning with the lid light at {dpi} dpi (1-2 minutes)…', total=1)
        img = self.scan(dpi, 0, 0, 0, 0, path=path, color=True, backend='wia-film')
        self.do_film(path, FILM.get('tipo', 'auto'), orient=True)
        return True

    def _bridge(self, py32, base, dpi, ui=False, area=None, timeout=900, on_line=None, ir=False, once=False):
        """Ponte TWAIN con recupero automatico.
        1) se il driver non riesce a parlare con lo scanner (occupato da un programma, una passata rimasta appesa, appena
           sveglio) libero lo scanner, aspetto e riprovo una volta, senza chiedere niente;
        2) se e' davvero bloccato, chiedo di spegnerlo e riaccenderlo e RIPARTO DA SOLO appena lo vedo tornare.
        once: (5.33) una prova sola, senza recuperi (l'ha scelta AUTO, non chi scansiona)."""
        self._wait_warm()
        if once:
            res = self._bridge_once(py32, base, dpi, ui, area, timeout, on_line, ir)
            if comm_failed(res): res['no_comm'] = res.get('no_comm') or True
            return res
        res = self._bridge_try(py32, base, dpi, ui, area, timeout, on_line, ir)
        if res.get('hint') and not res.get('ok'):
            # (4.32) niente riavvio dei servizi, niente attese: cosa fare sullo scanner, detto chiaro
            msg = res['hint'][1]
            self.say('status', text=msg)
            raise RuntimeError(msg)
        if (not res.get('ok') and res.get('no_comm') and not res.get('n_done') and not self.cancel.is_set()
                and os.name == 'nt' and time.time() - getattr(self, '_repair_t', 0) > 120
                and not self._riavviato and not getattr(self, '_repair_ko', False)):       # (5.31) se non e' servito, la conferma di Windows non si richiede piu'
            # prima di chiederti di spegnere lo scanner: riavvio il servizio Epson che tiene la USB (di solito basta questo)
            self._repair_t = self._riavviato_t = time.time(); self._riavviato = True       # (5.34) riavvia anche quello di Windows
            self.say('status', text='Repairing the scanner connection: click YES on the Windows prompt…')
            if restart_epson_service():
                for _ in range(10):
                    if self.cancel.is_set(): raise Cancelled()
                    time.sleep(0.5)
                res = self._bridge_try(py32, base, dpi, ui, area, timeout, on_line, ir)
                if res.get('ok'): log_line('scanner ripreso dopo il riavvio dei servizi')
                else: self._repair_ko = True
        if (not res.get('ok') and res.get('no_comm') and not res.get('n_done') and not self.cancel.is_set()):
            if self._glass_ok() or getattr(self, '_power_cycled', False):
                log_line('il vetro funziona (o lo scanner e\' gia\' stato spento e riacceso): il problema e\' il driver TWAIN, non chiedo di spegnerlo')
            elif self._wait_scanner_back():
                res = self._bridge_try(py32, base, dpi, ui, area, timeout, on_line, ir)
                self._power_cycled = not res.get('ok')
        if res.get('ok'): self._repair_ko = self._power_cycled = False
        return res

    def _glass_ok(self):
        """(5.31) una scansione dal vetro (WIA) riuscita da poco: lo scanner e il cavo vanno, chi non risponde e' il driver
        TWAIN del produttore. Prima SCN diceva 'scanner bloccato' e chiedeva di spegnerlo, all'infinito."""
        return CFG.get('backend', driver_serie()) != 'twain' and time.time() - self.last_ok < 600

    def _wait_warm(self):
        """Scanner appena acceso (o Windows non lo vede ancora): aprirlo adesso fa fallire il driver e lo blocca.
        Aspetto che Windows lo veda e che finisca di scaldare la lampada (25 s dall'accensione)."""
        h = self.health
        if h is None or CFG.get('backend', driver_serie()) == 'cartella': return
        t0, said = time.time(), False
        while time.time() - t0 < 90:
            try: st = h.check(force=True)
            except Exception: return
            if st == 'pronto':
                left = 25 - (time.time() - (getattr(h, 'ready_since', 0) or 0))
                if left <= 0 or not getattr(h, 'ready_since', 0): return
                self.say('status', text=f'Scanner just switched on: warming up the lamp ({int(left)} s)…')
                end = time.time() + left
                while time.time() < end:
                    if self.cancel.is_set(): raise Cancelled()
                    time.sleep(0.5)
                return
            if st == 'sconosciuto': return
            if not said:
                self.say('status', text=non_visto(True))
                said = True
            if self.cancel.is_set(): raise Cancelled()
            time.sleep(1)

    def _bridge_try(self, py32, base, dpi, ui, area, timeout, on_line, ir):
        for attempt in range(2):
            res = self._bridge_once(py32, base, dpi, ui, area, timeout, on_line, ir)
            if res.get('hint'): return res            # (4.32) lo scanner chiede un intervento: riprovare non serve
            # se qualche fotogramma e' gia' arrivato non ripeto (lo rifarei due volte)
            if res.get('ok') or not comm_failed(res) or res.get('n_done') or attempt == 1 or self.cancel.is_set():
                if res.get('ok') and attempt: log_line('scanner ripreso al secondo tentativo')
                if not res.get('ok') and comm_failed(res): res['no_comm'] = res.get('no_comm') or True
                return res
            self.say('status', text='The scanner is not responding: freeing it and retrying…')
            log_line('scanner non risponde: libero e riprovo tra 6 s')
            diag_epson()
            try: free_scanner(kill_orphans=True)
            except Exception: log_line(traceback.format_exc())
            for _ in range(12):
                if self.cancel.is_set(): raise Cancelled()
                time.sleep(0.5)
        return res

    def _wait_scanner_back(self, limit=600):
        """Scanner bloccato (succede solo se una passata e' stata interrotta di colpo, per esempio da un blackout o
        da SCN chiuso a forza): l'unica cura e' spegnerlo e riaccenderlo. Lo vedo sparire e tornare e riparto da solo."""
        h = self.health
        if h is None or CFG.get('backend') == 'cartella': return False
        self.say('status', text='The scanner is stuck. Turn it off and on with its power button: SCN resumes as soon as it is back.')
        self.say('scanner_stuck', on=True)
        log_line('scanner bloccato: aspetto che venga spento e riacceso')
        seen_off, t0 = False, time.time()
        try:
            while time.time() - t0 < limit:
                if self.cancel.is_set(): raise Cancelled()
                time.sleep(1)
                try: st = h.check(force=True)
                except Exception: continue
                if st == 'scollegato':
                    if not seen_off: log_line('scanner spento: aspetto che torni')
                    seen_off = True
                elif seen_off and st == 'pronto':
                    log_line('scanner riacceso')
                    self.say('status', text='Scanner back on: waiting for it to warm up, then resuming…')
                    for _ in range(25):                    # all'accensione il V600 porta a casa il carrello e scalda la lampada
                        if self.cancel.is_set(): raise Cancelled()
                        time.sleep(1)
                    return True
            log_line('scanner non spento entro il tempo: mi fermo')
            return False
        finally:
            self.say('scanner_stuck', on=False)

    def _bridge_once(self, py32, base, dpi, ui=False, area=None, timeout=900, on_line=None, ir=False):
        """Lancia il ponte TWAIN a 32 bit. area: una zona 'l,t,r,b' o una lista di zone (una passata per fotogramma).
        REGOLA D'ORO: il ponte non si chiude MAI a forza mentre lo scanner trasmette (lo scanner resterebbe bloccato a meta').
        STOP, chiusura della finestra e silenzi lunghi gli chiedono di fermarsi: chiude la passata come vuole TWAIN ed esce."""
        import subprocess
        areas = area if isinstance(area, (list, tuple)) else ([area] if area else [])
        bo = getattr(self, '_bopts', None) or {}          # (3.54) stampe a 16 bit: luce del coperchio, gamma del driver
        prints = bool(bo.get('prints'))
        args = [py32, os.path.join(os.path.dirname(py32), 'twain_bridge.py'), 'scan', base, str(int(dpi)), '0' if prints else '1', '',
                '1' if ui else '0', ';'.join(areas), '1' if prints else ('0' if FILM.get('bit16') is False else '1'),
                '1' if ir == 'raw' else '0', '' if prints else (FILM.get('dsdata') or ''),
                json.dumps(load_state().get('ice_caps') or {}) if ir == 'driver' else '', '0' if prints else '1']
        res, err, n_done, popups = None, '', 0, []
        cancelled = False
        errf = os.path.join(HERE, 'twain_errori.txt')
        try:
            with open(errf, 'w', encoding='utf-8', errors='replace') as ef:
                bridge_stop(0)
                p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=ef, text=True, cwd=os.path.dirname(py32),
                                     env=bridge_env(), creationflags=NOWIN)
                self.proc = p; self.proc_kind = 'twain'; ACTIVE_BRIDGES.add(p.pid)
                alive = [time.time()]; stop = threading.Event(); hint = [None]; hint_t = [0.0]
                idle = max(300, min(timeout, 600))

                def watch():
                    sent, t_sent = 0, 0.0
                    while not stop.wait(1):
                        if p.poll() is not None: return
                        lv = 2 if self.hard.is_set() else (1 if self.cancel.is_set() else 0)
                        if time.time() - alive[0] > idle and sent < 2:
                            log_line(f'ponte TWAIN zitto da {idle} s: gli chiedo di chiudere la passata'); lv = 2
                        if lv > sent:
                            bridge_stop(lv); sent, t_sent = lv, time.time()
                        # ultima risorsa: il ponte non risponde nemmeno alla richiesta di fermarsi
                        if sent >= 2 and time.time() - t_sent > 180 and time.time() - alive[0] > 180:
                            log_line('il ponte non risponde da 3 minuti: lo chiudo'); p.kill(); return
                        # (4.32) scanner in errore per un motivo detto dal driver: nessun trasferimento in corso, non si
                        # aspettano 3 minuti
                        if hint[0] and time.time() - hint_t[0] > 25:
                            log_line('scanner in errore (intervento richiesto): chiudo il ponte'); p.kill(); return
                threading.Thread(target=watch, daemon=True).start()
                try:
                    for line in p.stdout:
                        alive[0] = time.time()
                        line = line.strip()
                        if not line.startswith('{'): continue
                        try: obj = json.loads(line)
                        except Exception: continue
                        if 'popup' in obj:
                            popups.append(obj['popup']); log_line(f'avviso del driver chiuso da SCN: {obj["popup"]}')
                            hh = hw_hint([obj['popup']])
                            if hh and not hint[0]:
                                # lo scanner chiede un intervento (coperchio, blocco, pannello bianco): inutile insistere
                                hint[0] = hh; hint_t[0] = time.time(); log_line(f'lo scanner chiede un intervento ({hh[0]}): mi fermo e te lo dico')
                                bridge_stop(2)
                            continue
                        if 'prog' in obj or 'done' in obj or 'row' in obj:
                            if 'done' in obj: n_done += 1
                            if on_line:
                                try: on_line(obj)
                                except Cancelled:
                                    # niente chiusure a forza: il ponte finisce o chiude la passata e poi esce da solo
                                    if not cancelled: bridge_stop(2 if self.hard.is_set() else 1)
                                    cancelled = True
                                except Exception: log_line(traceback.format_exc())
                            continue
                        res = obj
                    try: p.wait(timeout=60)
                    except subprocess.TimeoutExpired:
                        bridge_stop(2)
                        try: p.wait(timeout=120)
                        except subprocess.TimeoutExpired:
                            log_line('il ponte non esce: lo chiudo'); p.kill(); p.wait()
                finally:
                    stop.set()
            try: err = open(errf, encoding='utf-8', errors='replace').read()[-800:]
            except Exception: pass
            if res is None: res = {'ok': False, 'error': err or f'the TWAIN bridge closed (code {p.returncode})'}   # (5.01) testo in inglese
        except Exception as e:
            res = {'ok': False, 'error': str(e)}
        finally:
            try: ACTIVE_BRIDGES.discard(p.pid)
            except Exception: pass
            self.proc = None; self.proc_kind = ''
            bridge_stop(0)
        res['n_done'] = n_done
        if popups: res['popups'] = popups
        try:
            if hint[0] and not res.get('ok'): res['hint'] = list(hint[0])
        except NameError:
            pass
        log_line(f'{"stampe a 16 bit" if prints else "pellicola"} via TWAIN ({int(dpi)} dpi{", finestra Epson" if ui else ""}{f", {len(areas)} zone" if len(areas) > 1 else ""}): {json.dumps(res)[:3000]}')
        if res.get('ok'):
            res['real_dpi'] = self._real_dpi(res)
        if cancelled or (self.cancel.is_set() and (res.get('stopped') or not res.get('ok'))):
            raise Cancelled()
        return res

    def _real_dpi(self, r):
        # risoluzione vera: quella dichiarata dal driver per l'immagine, altrimenti dalla larghezza dell'area
        real = r.get('xres_img')
        if not real and r.get('file') and r.get('w_in'):
            try:
                im = cv2.imdecode(np.fromfile(r['file'], np.uint8), cv2.IMREAD_REDUCED_COLOR_2)
                real = im.shape[1] * 2 / float(r['w_in'])
            except Exception:
                pass
        return real or r.get('xres')

    def _ice_mode(self, py32):
        """Come avere la pulizia a infrarosso: 'raw' = canale IR dal driver (la facciamo noi), 'driver' = DIGITAL ICE di Epson
        acceso con la funzione privata imparata, False = non disponibile."""
        import subprocess
        st = load_state()
        if st.get('ice_caps'): return 'driver'
        if st.get('ice_none'): return False
        if time.time() - float(st.get('ice_fail') or 0) < 1800:      # appena fallito: niente finestra Epson ad ogni scansione
            return False
        try:
            sonda = json.load(open(os.path.join(HERE, 'twain_sonda.json'), encoding='utf-8'))
            if 'ok' in str(sonda.get('tries', {}).get('infrarosso', '')).split(' ')[0]: return 'raw'
        except Exception:
            pass
        # La finestra Epson Scan per "imparare" ICE lascia lo scanner bloccato (GeneralFailure) se viene chiusa o non finisce:
        # non la apro piu' da sola durante una scansione. Si scansiona senza infrarosso e lo dico chiaramente.
        if not os.environ.get('SCN_LEARN_ICE'):
            self.say('status', text='DUST IR: dust cleaning is not available yet on this scanner. Scanning without it.')
            return False
        self.say('busy', on=True, total=1, text='ONE TIME ONLY, in the scanner window that just opened: 1) MODE (top right) → Professional Mode · '
                                                '2) Document Type: Film · Film Type: Positive Film · 3) tick DIGITAL ICE Technology · '
                                                '4) press SCAN. Change nothing else: SCN learns how to turn ICE on by itself.')
        out = os.path.join(HERE, 'twain_impara.json')
        try:
            r = subprocess.run([py32, os.path.join(os.path.dirname(py32), 'twain_bridge.py'), 'learn', out,
                                os.path.join(DIR_ANTE, 'impara_ice')], capture_output=True, text=True, timeout=900,
                               cwd=os.path.dirname(py32), env=bridge_env())
            res = json.loads((r.stdout or '{}').strip().splitlines()[-1] or '{}')
        except Exception as e:
            res = {'ok': False, 'error': str(e)}
        log_line(f'impara ICE: {json.dumps(res)[:1500]}')
        # Epson Scan ha appena avuto lo scanner: gli lascio il tempo di liberarlo, se no la scansione dopo non lo apre
        time.sleep(8)
        diff = (res.get('cambiate') or {}) if res.get('ok') else {}
        # tengo solo interruttori (si/no o scelte piccole): niente risoluzione, aree o testi
        caps = {k: v['dopo'] for k, v in diff.items()
                if isinstance(v.get('dopo'), list) and v['dopo'][0] in (4, 6) and isinstance(v['dopo'][1], (int, bool))
                and int(v['dopo'][1]) <= 8}
        st = load_state()
        if caps and len(caps) <= 4:
            st['ice_caps'] = caps; save_state(st)
            self.say('status', text=f'Learned: DIGITAL ICE turns on with {", ".join(caps)}. From now on SCN does it.')
            return 'driver'
        st['ice_fail'] = time.time(); save_state(st)
        if not res.get('ok'):
            self.say('status', text='ICE not learned (the Epson window was closed): scanning now WITHOUT dust cleaning. '
                                    'It will ask again in 30 minutes, or set DUST to NO to stop it.')
        else:
            self.say('status', text='No clear ICE switch found: scanning without dust cleaning. Send me twain_impara.json (it is in the SCN folder).')
        return False

    def _film_limits(self, py32):
        """Una volta per scanner: quanti dpi accetta DAVVERO il driver con la luce del coperchio, zona per zona."""
        import subprocess
        key = film_key()                                   # (5.33)
        st = load_state()
        if (st.get('film_limits') or {}).get('scanner') == key: return st['film_limits']
        self.say('status', text='Film: measuring the real resolution limit of your scanner (once only)…')
        try:
            r = subprocess.run([py32, os.path.join(os.path.dirname(py32), 'twain_bridge.py'), 'limits'], capture_output=True, text=True,
                               timeout=120, cwd=os.path.dirname(py32), env=bridge_env(), creationflags=NOWIN)
            out = (r.stdout or '').strip().splitlines()
            lim = json.loads(out[-1]) if out else {}
        except Exception as e:
            lim = {'ok': False, 'error': str(e)}
        log_line(f'limiti risoluzione pellicola: {json.dumps(lim)[:1500]}')
        if lim.get('ok'):
            lim['scanner'] = key
            st = load_state(); st['film_limits'] = lim; save_state(st)
            self.say('film_limits', limits=lim)
        return lim

    def film_twain(self, auto=False, verify=False):
        """Pellicola con il driver TWAIN del produttore (Epson Scan e' solo a 32 bit).
        1) anteprima veloce di tutto il porta-pellicola -> fotogrammi trovati, mostrati in positivo (o in negativo col tasto NEG)
        2) quando premi SCANSIONA: una passata ad alta risoluzione per OGNI fotogramma scelto (do_film_scan)."""
        import film
        py32 = ensure_py32(lambda t: self.say('status', text=t))
        if not py32:
            log_line('ponte TWAIN a 32 bit non disponibile'); return False
        try: free_scanner(kill_orphans=False)
        except Exception: pass
        if not verify: self._film_limits(py32)                 # (5.33) AUTO: solo se la pellicola c'e' davvero (sotto)
        stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        os.makedirs(DIR_ANTE, exist_ok=True); os.makedirs(DIR_ARRIVO_FATTE, exist_ok=True)
        self.say('busy', on=True, text='Film: preview with the lid light…', total=1)
        fida = verify and film_trust()                       # (5.33) col suo driver AUTO tiene tutti i recuperi: quello del V600 manca il primo contatto una volta su cinque
        pr = self._bridge(py32, os.path.join(DIR_ANTE, f'{LY.preview_prefix("film_twain")}{stamp}'), 200,
                          once=(verify and not fida) or film_known().get('no', {}).get(film_key()) is not None)
        if not pr.get('ok'):
            if verify and not (fida and pr.get('no_comm')):  # (5.33) scelta di AUTO: una prova, la ricordo e si fanno le stampe
                if self.cancel.is_set(): raise Cancelled()
                log_line(f'auto: la pellicola non va con questo driver ({pr.get("error") or pr.get("stopped") or pr.get("no_comm")}), si continua con le stampe')
                if pr.get('film_light') is False or not film_last(): self._film_forget(pr)
                if pr.get('hint'): self._auto_note = pr['hint'][1]
                elif pr.get('no_comm'): self._auto_note = FILM_DRIVER_AUTO_MSG
                return False
            if 'no TWAIN source' in str(pr.get('error', '')):      # (5.31) il driver di questo scanner non c'e'
                raise RuntimeError(FILM_NODRIVER_MSG)
            if pr.get('film_light') is False: self._film_forget(pr)
            if pr.get('hint'): raise RuntimeError(pr['hint'][1])
            if pr.get('no_comm') and (self._glass_ok() or getattr(self, '_power_cycled', False)):
                raise RuntimeError(FILM_DRIVER_MSG)           # (5.31) non e' lo scanner bloccato: e' il driver per la pellicola
            if pr.get('no_comm'):
                raise RuntimeError(NOCOMM_MSG + ('' if load_state().get('sempre_attivo') else
                                   ' To avoid this: SCANNER → connection → ALWAYS ON, once, and confirm with Yes.'))
            if self.cancel.is_set(): raise Cancelled()
            if pr.get('stopped') == 'driver':
                raise RuntimeError('The preview was cancelled by the scanner (a button on it, or the driver). Press PREVIEW again.')
            if not any(k_ in str(pr.get('error', '')) for k_ in ('pellicola', 'film light')) and (pr.get('error') or pr.get('stopped')):   # (5.01) ponte nuovo (inglese) e vecchio (italiano)
                raise RuntimeError('The scanner driver did not give an image: ' + str(pr.get('error') or pr.get('stopped'))[:120]
                                   + '. Press PREVIEW again; if it repeats, switch the scanner off and on.')
            return False
        if self.cancel.is_set(): raise Cancelled()
        self._film_forget()                                  # (5.33)
        arr, mx, _ = film.load_raw(pr['file'])
        arr = film.fix_endian(arr)
        inv = self._is_inverted(arr, mx)
        if inv: arr = (mx - arr.astype(np.float32)).astype(arr.dtype)
        pdpi = float(pr.get('real_dpi') or 200)
        if verify:
            ok, why = film.looks_like_holder(arr, mx, pdpi)
            log_line(f'auto: luce del coperchio -> {"porta-pellicola" if ok else "niente pellicola"} ({why})')
            if not ok: return 'none'
            self._film_limits(py32)                          # (5.33)
        else:
            # (4.34) la luce per la pellicola (nel coperchio) non si e' accesa: la scansione e' buio puro, che invertito
            # diventa rumore colorato e "fotogrammi" finti. Si dice subito invece di mostrarlo.
            top = film.light_level(arr, mx, pdpi)
            if top < 0.3:
                log_line(f'pellicola: la luce del coperchio non si e\' accesa (livello {top:.2f})')
                raise RuntimeError(FILM_NOLIGHT_MSG)
        gam = float(pr.get('gamma') or film.GAMMA_EPSON)
        plan = film.analyze(arr, mx, pdpi, FILM.get('tipo', 'auto'), gamma=gam, force=film_force())
        self._roll_lock(plan)
        self.film = dict(py32=py32, arr=arr, mx=mx, plan=plan, pdpi=pdpi, inv=inv, file=pr['file'], pv=int(time.time() * 1000),
                         gamma=gam, bits=16 if mx > 255 else 8)
        log_line(f'pellicola: anteprima a {16 if mx > 255 else 8} bit per canale, gamma {gam}')
        self._show_film_preview(arr, mx, plan, pdpi, live=True, auto=auto)
        if not plan['frames']:
            self.say('ding', ok=False)
        return True

    def _roll_lock(self, plan):
        """STESSO RULLINO: base della pellicola, colori e misure restano quelli del rullino (come 'Lock film base color'
        di VueScan), cosi' le strisce caricate dopo escono identiche alle prime."""
        ref = getattr(self, 'roll_ref', None)
        if not FILM.get('blocco') or not ref or not plan.get('frames'): return
        if ref.get('gamma') != plan.get('gamma'): return
        plan.update(base=ref['base'], stats=ref['stats'], crops=ref['crops'], kind=ref['kind'], locked=ref['roll'])
        log_line(f'pellicola: stesso rullino {ref["roll"]} (base {ref["base"]}, tipo {ref["kind"]})')

    def do_film_reanalyze(self):
        """Formato o tipo cambiati: rifaccio l'analisi sull'anteprima gia' fatta (niente scanner, meno di un secondo)."""
        import film
        F = getattr(self, 'film', None)
        if not F: return
        F['plan'] = film.analyze(F['arr'], F['mx'], F['pdpi'], FILM.get('tipo', 'auto'), gamma=F.get('gamma', film.GAMMA_EPSON), force=film_force())
        self._roll_lock(F['plan'])
        F['pv'] = int(time.time() * 1000)
        self._show_film_preview(F['arr'], F['mx'], F['plan'], F['pdpi'], live=True, reanalyzed=True)

    def do_film_restyle(self):
        """Profilo cambiato: rifaccio solo l'anteprima in positivo, i riquadri restano come li hai sistemati."""
        F = getattr(self, 'film', None)
        if F: self._show_film_preview(F['arr'], F['mx'], F['plan'], F['pdpi'], live=True, restyle=True)

    def do_film_scan(self, boxes, dpi):
        """Una passata ad alta risoluzione per ogni fotogramma scelto: i dpi valgono per la FOTO, non per tutto il porta-pellicola."""
        import film
        F = getattr(self, 'film', None)
        if not F: raise RuntimeError('Run a film preview first.')
        plan, pdpi, arr, mx = F['plan'], F['pdpi'], F['arr'], F['mx']
        Hp, Wp = arr.shape[:2]
        bordo = float(FILM.get('bordo', 0) or 0)
        m_in = (1.2 + bordo) / 25.4                         # 1,2 mm attorno (il carrello non torna mai al decimo) + il bordo scelto
        items = []
        for b in boxes:
            c, fi = film.frame_corners(plan, b['rect'], pdpi, PREVIEW_DPI, b.get('fi') if b.get('pv') == F.get('pv') else None)
            x0, y0 = c.min(0) / pdpi - m_in; x1, y1 = c.max(0) / pdpi + m_in
            items.append(dict(idx=b['idx'], corners=c, fi=fi,
                              area=(max(0.0, x0), max(0.0, y0), min(Wp / pdpi, x1), min(Hp / pdpi, y1))))
        if not items: return
        st, kind = plan.get('stats'), plan['kind']
        by_fi = st is not None and all(it['fi'] is not None for it in items)   # (4.62) misure per fotogramma: indice nel piano
        if st is None or any(it['fi'] is None for it in items):
            st, kind = self._film_stats(items, arr, mx, plan, st, kind)
        names = {'colore': 'colour negative', 'bn': 'black & white negative', 'diapo': 'slides'}
        ref = getattr(self, 'roll_ref', None)
        if plan.get('locked') and ref and ref['roll'] == plan['locked']:
            roll, start = ref['roll'], ref['next']                       # continuo lo stesso rullino: numerazione di seguito
        else:
            roll, start = new_roll(), 0
        dout, dgr = DIR_PELLICOLA, DIR_PELL_GREZZE
        for d in (dout, dgr, DIR_MINI, DIR_ARRIVO_FATTE): os.makedirs(d, exist_ok=True)
        n = len(items)
        exp, con = float(FILM.get('luce', 0.0)), float(FILM.get('contrasto', 1.0))
        out_opts = dict(profilo=FILM.get('profilo') or 'generica', temp=float(FILM.get('temp', 0.0) or 0), tinta=float(FILM.get('tinta', 0.0) or 0), nitid=float(FILM.get('nitid', 0.0) or 0), bordo=bordo,
                        specchia=bool(FILM.get('specchia')), ruota=0, auto=bool(FILM.get('autoimg')), lineare=bool(FILM.get('lineare')))   # rotazione in blocco tolta: si gira dal risultato (o AUTO ROTATE)
        secs = {1200: 30, 1600: 35, 2400: 40, 3200: 60, 4800: 95, 6400: 125}
        each = secs[min(secs, key=lambda d: abs(d - dpi))] * max(1, min(2, int(FILM.get('passate') or 1))) * (2 if FILM.get('ir') and (load_state().get('ice_caps') or os.environ.get('SCN_LEARN_ICE')) else 1)   # IR raddoppia solo se si fa davvero
        self.say('busy', on=True, text=f'{roll}: {quanti(n, "frame")} at {dpi} dpi each · about {max(1, round(n * each / 60))} min '
                                        f'({names.get(kind, kind)} · {FMT_EN.get(plan.get("format"), plan.get("format")) or ""})', total=n)   # (5.01) formato in inglese
        prof = film.profile(out_opts['profilo'])
        st = film.stats_for(st, plan.get('crops'), plan.get('base'), prof, kind)
        meta = dict(roll=roll, start=start, dout=dout, dgr=dgr, st=st, kind=kind, exp=exp, con=con, names=names, n=n, frames=[], by_fi=by_fi, **out_opts)
        try:                                                      # (4.62) cosa ha deciso il rullino, nel registro
            fr_ = (st or {}).get('frames') or []
            if fr_:
                cl = {}
                for p_ in fr_: cl[p_['classe']] = cl.get(p_['classe'], 0) + 1
                log_line(f'pellicola {roll}: rullino misurato su {st.get("usati")} foto di {len(fr_)} · ' + ', '.join(f'{v} {k}' for k, v in cl.items())
                         + (f' · luce al tungsteno in {sum(1 for p_ in fr_ if p_.get("tungsteno"))}' if any(p_.get('tungsteno') for p_ in fr_) else ''))
        except Exception:
            pass
        base = os.path.join(DIR_ARRIVO_FATTE, LY.film_pass_name(roll))   # (5.03)
        t_start = [time.time()]

        P = max(1, min(2, int(FILM.get('passate') or 1)))
        use_ir = bool(FILM.get('ir')) and kind in ('colore', 'diapo')
        if FILM.get('ir') and not use_ir:
            self.say('status', text='DUST on black & white: infrared does not work on silver film, so SCN cleans the dust in software, keeping the grain.')
        ir_mode = False
        if use_ir:
            ir_mode = self._ice_mode(F['py32'])
            if not ir_mode:
                use_ir = False
                self.say('status', text='DUST: the driver did not provide infrared, SCN cleans the dust in software, keeping the grain (details in log.txt).')
        meta['ir'] = use_ir; meta['passate'] = P
        meta['polv_sw'] = bool(FILM.get('ir')) and not use_ir      # (4.14) senza infrarosso: pulizia della polvere che rispetta la grana
        got = {}

        last_frac = [0.0]

        def on_line(obj):
            if 'row' in obj:
                k = obj.get('k', 0) // P; p = obj.get('k', 0) % P
                if k < n and time.time() - last_frac[0] > 0.9:
                    last_frac[0] = time.time()
                    self.say('frac', i=k, n=n, f=(p + float(obj['row'])) / P, t=time.time() - t_start[0])
                return
            if 'prog' in obj:
                k = obj['prog'] // P; p = obj['prog'] % P
                if k < n and p == 0:
                    t_start[0] = time.time()
                    self.say('step', i=k + 1, n=n, idx=items[k]['idx'],
                             text=f'{roll} · frame {k + 1}/{n}: scanning at {dpi} dpi' + (f' · {P} passes' if P > 1 else '')
                                  + (' + infrared' if use_ir else '') + '…')
            elif 'done' in obj:
                r = obj['done']; k = r['k'] // P
                if r.get('file'): learn_speed(dpi, r)
                if k < n and r.get('file'):
                    got.setdefault(k, []).append(r)
                    if len(got[k]) == P:                     # tutte le passate di questo fotogramma: unisco e converto
                        rr = dict(got[k][0]); rr['passes'] = [x['file'] for x in got[k]]
                        rr['ir'] = next((x.get('ir') for x in got[k] if x.get('ir')), None)
                        self._film_frame(items[k], k, rr, meta, time.time() - t_start[0])
                if self.cancel.is_set(): raise Cancelled()

        def area_s(it):
            return ','.join(f'{v:.4f}' for v in it['area'])
        res = self._bridge(F['py32'], base, dpi, area=[area_s(it) for it in items for _ in range(P)], on_line=on_line, ir=ir_mode)
        if res.get('no_comm') and not res.get('n_done'):
            raise RuntimeError(FILM_DRIVER_MSG if self._glass_ok() else NOCOMM_MSG.replace('PREVIEW', 'SCAN'))
        # fotogrammi non arrivati: uno alla volta, ognuno con il suo ponte
        for k, it in enumerate(items):
            if it.get('ok'): continue
            if self.cancel.is_set(): raise Cancelled()
            self.say('step', i=k + 1, n=n, idx=it['idx'], text=f'{roll} · frame {k + 1}/{n}: retrying automatically…')
            t0 = time.time()
            r1 = self._bridge(F['py32'], f'{base}_r{k + 1:02d}', dpi, area=area_s(it))
            if r1.get('ok') and r1.get('files'):
                self._film_frame(it, k, dict(r1['files'][0], file=r1['files'][0]['file'] or r1['file']), meta, time.time() - t0)
        ok = [it for it in items if it.get('ok')]
        if not ok:
            if res.get('no_comm'): raise RuntimeError(NOCOMM_MSG.replace('PREVIEW', 'SCAN'))
            raise RuntimeError('The scanner did not deliver the frames: ' + str(res.get('error') or 'see log.txt'))
        self._bg_wait(say=True)
        catalog_put(roll, {'dpi_chiesti': dpi, 'tipo': kind, 'formato': plan.get('format'), 'base_pellicola': plan.get('base'),
                           'luce': exp, 'contrasto': con, **out_opts, 'gamma': plan['gamma']}, meta['frames'], append=bool(start))
        # memoria del rullino per le strisce successive (STESSO RULLINO)
        self.roll_ref = dict(roll=roll, next=start + n, base=plan.get('base'), stats=plan.get('stats'), crops=plan.get('crops'),
                             kind=plan.get('kind'), gamma=plan.get('gamma'))
        miss = n - len(ok)
        got = int(round(ok[0]['dpi']))
        if got < 0.9 * dpi:
            log_line(f'pellicola: chiesti {dpi} dpi, il driver ha dato {got} dpi')
            self.say('status', text=f'{roll}: warning, asked for {dpi} dpi but the driver gave {got}. '
                                    f'See log.txt ("zona" lines) and send it over.')
            self.say('ding', ok=False); return
        self.say('status', text=f'{roll}: {quanti(len(ok), "frame")} ready at {got} dpi · {ok[0].get("nota_bit") or "24 bit"}' +
                                 (f' · {miss} missing (see log.txt)' if miss else '') + ' · in ' + LY.display_path('cut_film'))   # (5.03)
        self.say('ding', ok=not miss)

    def _film_stats(self, items, arr, mx, plan, st, kind):
        """Riquadri disegnati a mano o nessun fotogramma trovato: misuro il rullino sui riquadri scelti."""
        import film
        crops = []
        for it in items:
            raw, _ = film.extract_patch(arr, it['corners'])
            if raw.size: crops.append(film.linearize(raw.astype(np.float32) / mx, plan['gamma']))
        if st is not None or not crops: return st, kind
        if kind == 'auto': kind = film.guess_kind(crops)
        return film.roll_stats(crops, kind, None if kind == 'diapo' else plan.get('base')), kind

    def _film_frame(self, it, k, r, meta, secs):
        """Passata del singolo fotogramma -> allineo all'anteprima, ritaglio esatto, converto con LUCE/CONTRASTO, salvo."""
        import film
        F = self.film; pdpi, arr = F['pdpi'], F['arr']
        passes = [film.fix_endian(film.load_raw(fp)[0]) for fp in (r.get('passes') or [r['file']]) if fp and os.path.exists(fp)]
        patch = film.merge_passes(passes) if len(passes) > 1 else passes[0]
        bit = film.bit_veri(passes[0]); bn = meta['kind'] == 'bn'      # (5.32) i bit veri della lettura
        pmx = 65535.0 if patch.dtype == np.uint16 else 255.0
        if F['inv']: patch = (pmx - patch.astype(np.float32)).astype(patch.dtype)
        ice = {}
        if r.get('ir') and os.path.exists(r['ir']):
            try:
                ira, imx, _ = film.load_raw(r['ir']); ira = film.fix_endian(ira)
                rd0 = float(r.get('xres_img') or 0) or 2400.0
                patch = film.ir_clean(patch, ira, pmx, imx, rd0, meta['kind'], info=ice)
            except Exception:
                log_line(traceback.format_exc())
        pg = float(r.get('gamma') or (F.get('gamma') if pmx > 255 and F.get('bits') == 16 else film.GAMMA_EPSON))
        a = r.get('area') or it['area']
        rdpi = float(r.get('xres_img') or 0) or patch.shape[1] / max(1e-3, float(r.get('w_in') or (a[2] - a[0])))
        rdpi, riga = dpi_veri(patch.shape[1], patch.shape[0], {'dpi': rdpi, 'area': [0, 0, r.get('w_in'), r.get('h_in')]}, rdpi)      # (5.33)
        if riga: log_line(riga)
        kf = pdpi / rdpi
        # allineamento fine: la passata vs la stessa zona dell'anteprima
        X0, Y0 = int(round(a[0] * pdpi)), int(round(a[1] * pdpi))
        small = cv2.resize(patch, (max(1, int(round(patch.shape[1] * kf))), max(1, int(round(patch.shape[0] * kf)))),
                           interpolation=cv2.INTER_AREA).astype(np.float32).mean(2)
        pc = arr[Y0:Y0 + small.shape[0], X0:X0 + small.shape[1]].astype(np.float32).mean(2)
        try:
            hh, ww = min(pc.shape[0], small.shape[0]), min(pc.shape[1], small.shape[1])
            cc = float(np.corrcoef(pc[:hh, :ww].ravel(), small[:hh, :ww].ravel())[0, 1])
        except Exception:
            cc = 1.0
        if cc < -0.2:                                    # il driver ha invertito questa passata (es. modo negativo Epson)
            log_line(f'pellicola: passata invertita dal driver (correlazione {cc:.2f}), la riporto al grezzo')
            patch = (pmx - patch.astype(np.float32)).astype(patch.dtype); small = small.max() - small
        dx, dy, resp = film.align_shift(pc, small)
        if resp < 0.08 or np.hypot(dx, dy) > 1.5 * pdpi / 25.4: dx = dy = 0.0
        cp = (it['corners'] - (X0, Y0) + (dx, dy)) / kf
        if meta.get('bordo'): cp = film.expand_corners(cp, meta['bordo'] / 25.4 * rdpi)
        raw, rot = film.extract_patch(patch, cp)
        tone = {}
        si = it.get('fi') if meta.get('by_fi') else k                  # (4.62) il fotogramma nel rullino misurato
        stk = film.frame_stats(meta['st'], si)
        out16 = film.convert_big(raw, pmx, pg, stk, meta['exp'], meta['con'], temp=meta.get('temp', 0.0), tint=meta.get('tinta', 0.0),
                                 prof=film.profile(meta.get('profilo')), auto=meta.get('auto'), info=tone)
        if meta.get('nitid'): out16 = film.sharpen16(out16, meta['nitid'], rdpi)
        out16 = out16[..., ::-1]
        if not bn: out16 = colour.convert(out16, 'diapo' if meta.get('kind') == 'diapo' else 'negativo')   # spazio colore + calibrazione
        dust_sw = {}
        if meta.get('polv_sw'):
            try:
                import restore
                out16 = restore.dust_film(np.ascontiguousarray(out16), rdpi, info=dust_sw, neg=meta.get('kind') != 'diapo')
            except Exception:
                log_line('polvere pellicola: ' + traceback.format_exc()[-400:])
        if bn: out16 = out16[..., 0]                     # (5.32, di TheTartalex) bianco e nero: un canale solo, sempre a 16 bit (i toni della conversione)
        if rot: raw, out16 = np.rot90(raw), np.rot90(out16)
        if meta.get('specchia'): raw, out16 = raw[:, ::-1], out16[:, ::-1]      # pellicola messa dal lato sbagliato
        if meta.get('ruota'):
            q = meta['ruota'] // 90
            raw, out16 = np.rot90(raw, -q), np.rot90(out16, -q)
        kk = 0
        if not meta.get('ruota'):
            try: kk = engine.auto_orient(engine.to_bgr(film.otto(out16)) if bn else (out16 >> 8).astype(np.uint8))
            except Exception: kk = 0
        if kk:
            out16 = engine.rotate_k(np.ascontiguousarray(out16), kk); raw = engine.rotate_k(np.ascontiguousarray(raw), kk)
        name = f'{meta["roll"]}_{meta.get("start", 0) + k + 1:02d}'
        tif = os.path.join(meta['dout'], name + '.tif'); jpg = os.path.join(meta['dout'], name + '.jpg')
        film_reg_save(name, meta.get('kind') or 'colore', {'luce': meta['exp'], 'contrasto': meta['con'], 'temp': meta.get('temp'), 'tinta': meta.get('tinta'), 'nitid': meta.get('nitid')}, rdpi)   # (5.32)
        # prima il JPG (pochi secondi) e il risultato a schermo; i TIFF a piena risoluzione (centinaia di MB)
        # si scrivono dietro le quinte, senza compressione: alla velocita' del disco
        with open(jpg, 'wb') as fh:
            fh.write(colour.finish(colour.jpeg_set_dpi(cv2.imencode('.jpg', np.ascontiguousarray(film.otto(out16)) if bn else (out16 >> 8).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 95])[1], rdpi), '.jpg', grigio=bn))   # (5.31) anche i dpi
        icc = colour.icc_profile('grigio') if bn else colour.current_icc()
        grezzo = os.path.join(meta['dgr'], LY.film_raw_name(name)); passata = r['file']   # (5.03)
        out_rgb, raw_rgb = out16 if bn else out16[..., ::-1], raw
        lin_path = None
        if meta.get('lineare'):
            # (4.62) il negativo del fotogramma com'e' uscito dallo scanner (ritagliato, dritto, polvere tolta con l'infrarosso
            # se c'era), 16 bit lineari, senza profilo colore: per Negative Lab Pro e gli altri convertitori
            if pmx > 255: lin_path = os.path.join(meta['dout'], name + '_linear.tif')
            else: log_line(f'pellicola {name}: negativo lineare non salvato, la scansione e\' a 24 bit')

        def write_big():
            film.write_tiff(tif, out_rgb, rdpi, icc=icc)
            if lin_path:
                try:
                    lin = raw_rgb if abs(pg - 1.0) < 0.05 else film.to16(film.linearize(raw_rgb.astype(np.float32) / pmx, pg))
                    film.write_tiff(lin_path, np.ascontiguousarray(lin), rdpi)
                except Exception:
                    log_line('negativo lineare: ' + traceback.format_exc()[-400:])
            # il grezzo E' la passata dello scanner (16 bit lineari, con un filo di pellicola attorno): la sposto e basta,
            # invece di riscrivere un altro file da 1 GB. Il ritaglio esatto e' nel catalogo.
            try: os.replace(passata, grezzo)
            except Exception:
                try: os.replace(passata, os.path.join(os.path.dirname(passata), LY.film_pass_name(name) + os.path.splitext(passata)[1]))
                except Exception: pass
        self._bg_write(write_big)
        it['ok'] = True; it['dpi'] = rdpi; it['bits'] = 16 if pmx > 255 else 8; it['nota_bit'] = _bit_nota(bn, out16, bit, pmx)
        if pmx > 255 and bit < 16: log_line(f'pellicola {name}: file a 16 bit, ma la lettura ne porta {bit}')
        meta['frames'].append(dict(nome=name, dpi=round(rdpi, 1), pixel=[int(out16.shape[1]), int(out16.shape[0])],
                                   zona_pollici=[round(v, 4) for v in a], spostamento_px=[round(dx / kf, 1), round(dy / kf, 1)],
                                   passate=len(passes), infrarosso=ice or None, auto=tone.get('auto'), rullino=film.frame_note(meta['st'], si),
                                   polvere=({k: dust_sw.get(k) for k in ('puntini', 'graffi', 'pct')} if dust_sw else None)))
        if dust_sw or tone.get('auto'):
            log_line(f"pellicola {name}: " + (f"polvere tolta: {dust_sw.get('puntini', 0)} puntini, {dust_sw.get('graffi', 0)} peli ({dust_sw.get('pct', 0)}% della foto)" if dust_sw else 'polvere: spenta')
                     + (f" · auto luce/contrasto {tone['auto']}" if tone.get('auto') else ''))
        fmt = F['plan'].get('format') or ''; fmt = FMT_EN.get(fmt, fmt)   # (5.01) nella nota del registro: in inglese
        self._log(name, 'pellicola ' + meta['kind'], int(round(rdpi)), (0, 0, 0, 0), 0.0, kk, secs, fmt)
        self.say('done_one', path=jpg, name=name, i=k + 1, n=meta['n'], idx=it['idx'], secs=secs, angle=0, k=kk,
                 note=f'{meta["names"].get(meta["kind"], "")} · {int(round(rdpi))} dpi · {_bit_nota(bn, out16, bit, pmx)}'
                      + (f' · {len(passes)} passes' if len(passes) > 1 else '') + (' · IR cleaned' if ice else '')
                      + (f" · dust cleaned ({dust_sw.get('puntini', 0) + dust_sw.get('graffi', 0)})" if dust_sw else '') + (' · auto tone' if tone.get('auto') else '')
                      + f' · {out16.shape[1]}×{out16.shape[0]}', film=True)

    def _bg_write(self, fn):
        """Scritture grandi in coda dietro le quinte (una alla volta: la memoria resta sotto controllo)."""
        import queue
        if getattr(self, '_wq', None) is None:
            self._wq = queue.Queue(maxsize=1)

            def run():
                while True:
                    f = self._wq.get()
                    try: f()
                    except Exception: log_line(traceback.format_exc())
                    finally: self._wq.task_done()
            threading.Thread(target=run, daemon=True).start()
        self._wq.put(fn)

    def _bg_wait(self, say=False):
        q = getattr(self, '_wq', None)
        if q is None or not q.unfinished_tasks: return
        if say: self.say('status', text='Saving full-resolution TIFFs…')
        q.join()

    def _is_inverted(self, arr, mx):
        sm = cv2.resize(arr, None, fx=0.05, fy=0.05, interpolation=cv2.INTER_AREA).astype(np.float32) / mx
        # (4.35) SPENTO. La regola "quasi tutto chiaro = il driver ha gia' invertito" scambiava per invertita ogni
        # scansione col vetro libero (scanner vuoto, o pellicola appoggiata senza porta-pellicola, come l'8 mm): la
        # ribaltava in nero e usciva rumore colorato con fotogrammi finti. In un mese di registro non e' mai scattata
        # per un'inversione vera (SCN chiede sempre al driver la scansione positiva, grezza).
        if FILM_UNINVERT and np.percentile(sm.max(2), 8) > 0.6:
            log_line('pellicola: scansione gia\' invertita dal driver, la riporto al grezzo'); return True
        return False

    def _uninvert(self, arr, mx):
        # se il driver ha gia' invertito (modo 'negativo' del produttore) la plastica nera del porta-pellicola esce bianca
        sm = cv2.resize(arr, None, fx=0.05, fy=0.05, interpolation=cv2.INTER_AREA).astype(np.float32) / mx
        if FILM_UNINVERT and np.percentile(sm.max(2), 8) > 0.6:
            log_line('pellicola: scansione gia\' invertita dal driver, la riporto al grezzo')
            return (mx - arr.astype(np.float32)).astype(arr.dtype)
        return arr

    def _show_film_preview(self, arr, mx, plan, dpi, live=False, auto=False, reanalyzed=False, restyle=False):
        import film
        f = PREVIEW_DPI / dpi
        prev = film.positive_preview(arr, mx, plan, PREVIEW_DPI, prof=film.profile(FILM.get('profilo')))[..., ::-1].copy()
        try: raw = film.raw_preview(arr, mx, plan, PREVIEW_DPI)[..., ::-1].copy()
        except Exception: raw = None
        if raw is not None and raw.shape != prev.shape: raw = cv2.resize(raw, (prev.shape[1], prev.shape[0]))
        pv = (getattr(self, 'film', None) or {}).get('pv') if live else None
        boxes = [{'rect': self._film_rect(fr['corners'], f, plan, fr['window']), 'on': not fr.get('partial'), 'fi': i, 'pv': pv}
                 for i, fr in enumerate(plan['frames'])]
        try: geo = film.film_geo(plan, PREVIEW_DPI)
        except Exception: log_line(traceback.format_exc()); geo = []
        os.makedirs(DIR_ANTE, exist_ok=True)
        upath.imwrite(os.path.join(DIR_ANTE, f'{LY.preview_prefix("film")}{datetime.datetime.now():%Y%m%d_%H%M%S}.png'), prev)
        self.say('preview', img=prev, raw=raw, boxes=boxes, secs=0, auto=auto, dark=True, bg=None, film=True, live=live,
                 fmt=plan.get('format'), fkind=plan.get('kind'), geo=geo, pv=pv, reanalyzed=reanalyzed, restyle=restyle,
                 locked=plan.get('locked'))

    def _film_rect(self, corners, f, plan, wi):
        """Riquadro come lo usa la UI: centro, (larghezza attraverso, lunghezza lungo la striscia), angolo della striscia."""
        c = np.array(corners, np.float64) * f
        ctr = c.mean(0)
        across = float(np.hypot(*(c[1] - c[0]))); along = float(np.hypot(*(c[3] - c[0])))
        v = c[3] - c[0]                                   # direzione lungo la striscia
        a = float(np.degrees(np.arctan2(-v[0], v[1])))
        return ((float(ctr[0]), float(ctr[1])), (across, along), a)

    def do_film(self, path, kind='auto', orient=False, auto=False, dpi_hint=None):
        """Pellicola: scansione del porta-pellicola -> fotogrammi ritagliati e convertiti (rullino)."""
        import film
        t = time.time()
        self.say('busy', on=True, text=f'Film: reading {os.path.basename(path)}…', total=1)
        arr, mx, dpi = film.load_raw(path)
        arr = self._uninvert(arr, mx)
        if dpi_hint: dpi = float(dpi_hint)               # la risoluzione dichiarata dal driver vale piu' di quella scritta nel file
        guessed = dpi is None
        if guessed:
            # il file non dice i dpi: li stimo dalla lunghezza del porta-pellicola del V600 (circa 23 cm)
            est = max(arr.shape[:2]) / (230 / 25.4)
            dpi = float(min([300, 400, 600, 800, 1200, 1600, 2400, 3200, 4800, 6400], key=lambda d: abs(d - est)))
        if self.cancel.is_set(): raise Cancelled()
        self.say('status', text='Film: finding strips and frames…')
        plan = film.analyze(arr, mx, dpi, kind, force=film_force())
        plan['frames'] = [fr for fr in plan['frames'] if not fr.get('partial')]
        n = len(plan['frames'])
        self._show_film_preview(arr, mx, plan, dpi)
        if not n:
            self.say('status', text='Film: no frames found. Check that the scan covers the whole film holder '
                                    'and was made as "positive film" (no inversion).')
            self.say('ding', ok=False); return
        names = {'colore': 'colour negative', 'bn': 'black & white negative', 'diapo': 'slides'}
        roll = new_roll()
        dout, dgr = DIR_PELLICOLA, DIR_PELL_GREZZE
        for d in (dout, dgr, DIR_MINI): os.makedirs(d, exist_ok=True)
        self.say('busy', on=True, text=f'{roll}: {quanti(n, "frame")} · {names.get(plan["kind"], plan["kind"])} · {FMT_EN.get(plan["format"], plan["format"]) or ""}', total=n)   # (5.01)
        st_c = film.stats_for(plan['stats'], plan.get('crops'), plan.get('base'), film.profile(FILM.get('profilo')), plan['kind'])
        for i, fr in enumerate(plan['frames']):
            if self.cancel.is_set(): raise Cancelled()
            ti = time.time()
            name = f'{roll}_{i + 1:02d}'
            self.say('step', i=i + 1, n=n, idx=i, text=f'{roll} · frame {i + 1}/{n}: cropping and converting…')
            raw, lin, rot = film.extract(arr, mx, plan, i)
            au = film.measure_auto(film._inner(lin), st_c) if FILM.get('autoimg') else None
            bn = plan['kind'] == 'bn'
            pos = film.convert_frame(lin, st_c, True, float(FILM.get('luce', 0.0)), float(FILM.get('contrasto', 1.0)),
                                     temp=float(FILM.get('temp', 0.0) or 0), tint=float(FILM.get('tinta', 0.0) or 0), prof=film.profile(FILM.get('profilo')), auto=au)
            if rot: raw, pos = np.rot90(raw), np.rot90(pos)
            k = 0
            out16 = film.to16(pos)[..., ::-1]
            if not bn: out16 = colour.convert(out16, 'diapo' if plan['kind'] == 'diapo' else 'negativo')
            if FILM.get('ir'):                                   # (4.14) file da un altro programma: niente IR, pulizia software
                try:
                    import restore
                    out16 = restore.dust_film(np.ascontiguousarray(out16), dpi, neg=plan['kind'] != 'diapo')
                except Exception:
                    log_line('polvere pellicola: ' + traceback.format_exc()[-400:])
            if bn: out16 = out16[..., 0]                         # (5.32, di TheTartalex) un canale solo, sempre a 16 bit
            if orient:
                try:
                    k = engine.auto_orient(engine.to_bgr(film.otto(out16)) if bn else (out16 >> 8).astype(np.uint8))
                except Exception:
                    k = 0
            if k:
                out16 = engine.rotate_k(np.ascontiguousarray(out16), k); raw = engine.rotate_k(np.ascontiguousarray(raw), k)
            out16 = np.ascontiguousarray(out16)
            tif = os.path.join(dout, name + '.tif'); jpg = os.path.join(dout, name + '.jpg')
            film_reg_save(name, plan['kind'], dict({k_: FILM.get(k_) for k_ in ('luce', 'contrasto', 'temp', 'tinta')}, nitid=0), dpi)   # (5.32)
            dflags = [cv2.IMWRITE_TIFF_RESUNIT, 2, cv2.IMWRITE_TIFF_XDPI, int(dpi), cv2.IMWRITE_TIFF_YDPI, int(dpi)]
            upath.scrivi(tif, bytes(colour.finish(cv2.imencode('.tif', out16, dflags)[1], '.tif', grigio=bn)))
            upath.scrivi(jpg, bytes(colour.finish(colour.jpeg_set_dpi(cv2.imencode('.jpg', film.otto(out16) if bn else (out16 >> 8).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 95])[1], dpi), '.jpg', grigio=bn)))   # (5.31) anche i dpi
            upath.scrivi(os.path.join(dgr, LY.film_raw_name(name)), cv2.imencode('.tif', np.ascontiguousarray(raw[..., ::-1]), dflags)[1].tobytes())   # (5.03)
            self._log(name, 'pellicola ' + plan['kind'], int(dpi), (0, 0, 0, 0), 0.0, k, time.time() - ti, FMT_EN.get(plan['format'], plan['format']) or '')   # (5.01)
            self.say('done_one', path=jpg, name=name, i=i + 1, n=n, idx=i, secs=time.time() - ti, angle=0, k=k,
                     note=f'{names.get(plan["kind"], "")} · {FMT_EN.get(plan["format"], plan["format"]) or ""}', film=True)   # (5.01)
        catalog_put(roll, {'file': os.path.basename(path), 'dpi': dpi, 'tipo': plan['kind'], 'formato': plan['format'],
                           'base_pellicola': plan.get('base'), 'gamma': plan['gamma'], 'n_fotogrammi': n}, [])
        if path.startswith(DIR_ARRIVO):
            try:
                import shutil
                dst = os.path.join(DIR_ARRIVO_FATTE, os.path.basename(path))
                if os.path.exists(dst): dst = os.path.join(DIR_ARRIVO_FATTE, f'{time.time():.0f}_' + os.path.basename(path))
                shutil.move(path, dst)
            except Exception:
                log_line(traceback.format_exc())
        msg = f'Done: {roll} · {quanti(n, "frame")} in {LY.display_path("cut_film")} (16-bit {"grey " if bn else ""}TIFF + JPG)'   # (5.03)
        if guessed: msg += f' · the file had no dpi: estimated {int(dpi)}'
        self.say('busy', on=False, text=msg)
        self.say('ding', ok=True)

    def do_import(self, path=None, auto=False, fallback_dpi=600):
        """Modalita' cartella: prende una scansione del vetro fatta con QUALSIASI scanner/programma
        e la tratta come un'anteprima; poi le foto si ritagliano dall'originale, senza ripassare lo scanner."""
        path = path or next(iter(pending_arrivals()), None)
        if not path and FILM.get('supporto') == 'pellicola':       # (5.33) modalita' cartella, pellicola e niente da leggere: gli stessi passi
            self.say('status', text=FILM_FOLDER_MSG); self.guida_cartella('film'); return
        if not path:
            self.say('status', text=f'The "{LY.DIRS["inbox"]}" folder is empty: scan the whole glass with the scanner software and save it in '
                                    f'{LY.display_path("inbox")} (PNG, TIFF or top-quality JPG). It starts automatically when it arrives.')   # (5.03)
            return
        if os.path.dirname(path) == DIR_ARRIVO: path = _split_pages(path) or path       # (5.32) le altre pagine restano in fila nella cartella
        sup = FILM.get('supporto')
        if sup == 'pellicola' or (sup == 'auto' and self._looks_film(path, holder=True)):
            return self.do_film(path, FILM.get('tipo', 'auto'), orient=True, auto=auto)
        self.say('busy', on=True, text=f'Reading {os.path.basename(path)}…', total=1)
        t = time.time()
        nome_ = re.sub(r'^_drop_\d{8}_\d{6}_\d{3}_', '', os.path.basename(path))
        try: full, dpi = load_any(path)
        except (OSError, ValueError, SyntaxError) as e:                 # (5.34) prima si leggeva l'errore di chi apre le immagini, col percorso intero
            log_line(f'{os.path.basename(path)}: non si apre come immagine ({type(e).__name__})'); raise RuntimeError(f'{nome_}: this file cannot be opened as a picture.') from None
        if min(full.shape[:2]) < 20: raise RuntimeError(f'{nome_}: this picture is too small to work on ({full.shape[1]} x {full.shape[0]} pixels).')
        guessed = dpi is None
        if guessed:
            # il file non dice i dpi: li ricavo supponendo che sia il vetro intero di uno scanner A4/Letter
            dpi = max(full.shape[1] / 8.5, full.shape[0] / 11.7) if full.shape[0] >= full.shape[1] else max(full.shape[0] / 8.5, full.shape[1] / 11.7)
            dpi = float(min([75, 100, 150, 200, 300, 400, 600, 800, 1200, 1600, 2400, 3200, 4800, 6400], key=lambda d: abs(d - dpi)))
        if guessed and os.path.dirname(path) == DIR_DROP and dpi < 200:
            dpi = 300.0                                  # (4.24) una foto trascinata senza dpi: non e' un vetro A4
        engine.set_bed(full.shape[1] / dpi, full.shape[0] / dpi)
        f = PREVIEW_DPI / dpi
        img = cv2.resize(full, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        os.makedirs(DIR_ANTE, exist_ok=True)
        upath.imwrite(os.path.join(DIR_ANTE, f'{LY.preview_prefix()}{datetime.datetime.now():%Y%m%d_%H%M%S}.png'), img)
        found, bg, contrast = engine.find_prints(img, PREVIEW_DPI, instant=QUALITY.get('taglio') == 'instant')      # (5.32)
        boxes = [{'rect': r, 'on': True} for r, c in found]
        drop = os.path.dirname(path) == DIR_DROP
        whole = False
        if QUALITY.get('taglio') == 'vetro': boxes = riquadro_vetro(img)       # (5.34) tutto il file, e si raddrizza
        elif drop and (not boxes or any(b['rect'][1][0] * b['rect'][1][1] > 0.92 * img.shape[0] * img.shape[1] for b in boxes)
                     or not _has_bed(img, bg)):
            # (4.24) trascinata una foto GIA' RITAGLIATA (nessun vetro attorno): e' lei la foto. Niente scontorno; tutto il
            # resto (verso, letture, restauro, nomi...) come per le altre
            h_, w_ = img.shape[:2]
            boxes = [{'rect': ((w_ / 2.0, h_ / 2.0), (w_ - 0.5, h_ - 0.5), 0.0), 'on': True, 'whole': True}]
            whole = True; contrast = False
            log_line(f'trascinata {os.path.basename(path)}: foto gia\' ritagliata ({full.shape[1]}x{full.shape[0]} px a {dpi:.0f} dpi{" stimati" if guessed else ""})')
        self._source = (path, full, dpi); self._stimata = path if guessed else None
        self.say('scanner_info', info={'backend': 'cartella', 'name': os.path.basename(path), 'dpi': dpi, 'bed': [engine.BED_W_IN, engine.BED_H_IN],
                                       'guessed': guessed})
        self.say('preview', img=img, boxes=boxes, secs=time.time() - t, auto=auto, dark=contrast, bg=bg, source=path, src_dpi=dpi,
                 drop=drop, whole=whole)
        if not auto or not boxes:
            self.say('ding', ok=bool(boxes))

    def _looks_film(self, path, holder=False):
        """Il file in 'arrivo' e' un porta-pellicola (negativi, diapositive) o un vetro di stampe?"""
        try:
            import film
            im = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_REDUCED_COLOR_8)
            if im is None: return False
            if film.looks_like_film(im[..., ::-1]): return True
            # b/n e diapositive: porta-pellicola lungo e stretto (il vetro intero ha le proporzioni di un A4)
            h, w = im.shape[:2]
            if not holder or max(h, w) < 2.2 * min(h, w): return False
            # i dpi veri del file (ridotto 8 volte); se mancano li stimo come fa do_import (vetro intero A4/Letter)
            dpi = None
            try:
                d = Image.open(path).info.get('dpi')
                if d and float(d[0]) >= 50: dpi = float(d[0])
            except Exception:
                pass
            if not dpi:
                H, W = h * 8, w * 8
                dpi = max(W / 8.5, H / 11.7) if H >= W else max(H / 8.5, W / 11.7)
                dpi = float(min([75, 100, 150, 200, 300, 400, 600, 800, 1200, 1600, 2400, 3200, 4800, 6400], key=lambda d: abs(d - dpi)))
            dpi8 = dpi / 8.0
            ok, why = film.looks_like_holder(im, 255, dpi8)
            if ok: return True
            # diapositive dense: finestre quasi nere, ma i telaietti si vedono dal bordo di luce
            lin = film.linearize(im[..., ::-1].astype(np.float32) / 255.0, film.GAMMA_EPSON)
            if film.find_mounts(lin, dpi8):
                return True
            log_line(f'arrivo {os.path.basename(path)}: non sembra pellicola ({why}) -> stampe')
            return False
        except Exception:
            log_line(traceback.format_exc()[-300:])
            return False

    def _crop_source(self, source, dpi_src, x, y, w, h):
        src = getattr(self, '_source', None)
        if not src or src[0] != source:
            full, d = load_any(source); self._source = (source, full, dpi_src)
        full = self._source[1]
        x0, y0 = int(round(x * dpi_src)), int(round(y * dpi_src))
        x1, y1 = int(round((x + w) * dpi_src)), int(round((y + h) * dpi_src))
        return np.ascontiguousarray(full[max(0, y0):y1, max(0, x0):x1])

    def do_scan(self, boxes, dpi, side, orient, names, bg=None, contrast=None, out_color=True, fronts=None, source=None, src_dpi=None,
                budget_mp=None):
        self._bn = not out_color; self._detto8 = False; self._storte = 0
        if source:
            dpi = int(round(src_dpi))                    # dall'originale: si usa la sua risoluzione
        dpi_req = dpi
        n = len(boxes)
        self.say('busy', on=True, text=f'{"Cropping" if source else "Scanning"} {quanti(n, "back" if side == "retro" else "photo")} at {dpi} dpi', total=n)
        backs = []
        # (5.32) oltre 1200 dpi (scala fino all'ottica vera dello scanner, di TheTartalex) la foto deve stare nella memoria libera
        lim_mp = _mem_mp(len(boxes)) if not source and dpi_req > 1200 else None
        stima = 'dpi estimated: the file does not say its resolution' if source and getattr(self, '_stimata', None) == source else ''   # (5.33)
        plan = {} if source else _plan_passes([b['bbox'] for b in boxes], dpi_req, budget_mp, **({'cap_mp': min(160.0, lim_mp)} if lim_mp else {}))
        shared = {}                                        # gruppo -> (immagine della passata comune, x0, y0)
        detto = None
        pending = []                                       # (3.76) foto scansionate il cui scontorno e' in corso
        for i, (b, name) in enumerate(zip(boxes, names), 1):
            x, y, w, h = b['bbox']
            dpi = dpi_req
            if budget_mp and not source:
                # il driver accetta al massimo ~budget milioni di pixel per passata: su una foto grande il massimo e' piu' basso
                top = int((budget_mp * 1e6 / max(0.01, w * h)) ** 0.5 / 10) * 10
                if dpi > top:
                    dpi = max(300, top)
                    self.say('status', text=f'{"Back" if side == "retro" else "Photo"} {i}: {w * 2.54:.0f}×{h * 2.54:.0f} cm at {dpi_req} dpi is more '
                                            f'than the scanner driver accepts in one pass: scanning at its maximum for this size, {dpi} dpi.')
            if lim_mp and dpi > 1200:
                top = max(1200, int((lim_mp * 1e6 / max(0.01, w * h)) ** 0.5 / 10) * 10)      # fino a 1200 come sempre
                if dpi > top:
                    self.say('status', text=f'{"Back" if side == "retro" else "Photo"} {i}: {w * 2.54:.0f}×{h * 2.54:.0f} cm at {dpi} dpi does not fit '
                                            f'in the free memory of this computer: scanning at {top} dpi.')
                    dpi = top
            self.say('step', i=i, n=n, idx=b['idx'], text=f'{"Back" if side == "retro" else "Photo"} {i}/{n} · ' +
                     (f'cropping from the original at {dpi} dpi' if source else f'scanning at {dpi} dpi') + f' ({w * 2.54:.0f}×{h * 2.54:.0f} cm)…')
            t = time.time(); dpi_c = dpi
            raw_path = os.path.join(DIR_GREZZE, LY.raw_name(name))   # (5.03)
            if self.cancel.is_set(): raise Cancelled()
            gid = plan.get(i - 1)
            raw16 = None
            if source:
                raw = self._crop_source(source, dpi, x, y, w, h)
                upath.scrivi(raw_path, cv2.imencode('.png', raw)[1].tobytes())
            elif gid is not None and dpi == dpi_req:
                # (3.53) PASSATA COMUNE: le foto una accanto all'altra (o quasi attaccate) si fanno in una sola passata dello
                # scanner, poi ognuna si ritaglia come se fosse stata scansionata da sola. Stessi pixel, meno andate e ritorni.
                if gid not in shared:
                    gx, gy, gw, gh, members = _GROUPS_INFO(plan, [bb['bbox'] for bb in boxes], gid)
                    self.say('step', i=i, n=n, idx=b['idx'], text=f'{"Backs" if side == "retro" else "Photos"} '
                             f'{", ".join(str(m + 1) for m in members)} of {n} · one pass together at {dpi} dpi…')
                    t_pass = time.time()
                    shared.clear()
                    self._dpi_img = None
                    f8, f16 = self._grab(dpi, gx, gy, gw, gh, side)
                    shared[gid] = (f8, f16, gx, gy, self._dpi_img or dpi)
                    log_line(f'passata comune: {len(members)} foto in {time.time() - t_pass:.0f} s '
                             f'({gw * 2.54:.0f}x{gh * 2.54:.0f} cm a {int(dpi)} dpi)')
                full, full16, gx, gy, dpi = shared[gid]
                x0, y0 = int(round((x - gx) * dpi)), int(round((y - gy) * dpi))
                x1, y1 = int(round((x - gx + w) * dpi)), int(round((y - gy + h) * dpi))
                raw = np.ascontiguousarray(full[max(0, y0):y1, max(0, x0):x1])
                raw16 = np.ascontiguousarray(full16[max(0, y0):y1, max(0, x0):x1]) if full16 is not None else None
                upath.scrivi(raw_path, cv2.imencode('.png', raw)[1].tobytes())
            elif side == 'fronte' and _hq_on():
                self._dpi_img = None
                raw, raw16 = self._grab(dpi, x, y, w, h, side); dpi = self._dpi_img or dpi
                upath.scrivi(raw_path, cv2.imencode('.png', raw)[1].tobytes())
            else:
                self._dpi_img = None
                raw = self.scan(dpi, x, y, w, h, path=raw_path, color=True); dpi = self._dpi_img or dpi
            nota = stima
            if not source and dpi < dpi_c * .99:                 # (5.33) lo scanner ne ha dati meno: si dice, e da qui in poi vale il numero vero
                nota = f'scanned at {dpi} dpi: the scanner does not give {dpi_c}'
                if (dpi_c, dpi) != detto: detto = (dpi_c, dpi); log_line(f'{name}: chiesti {dpi_c} dpi, lo scanner ne ha dati {dpi}')
            self.say('step', i=i, n=n, idx=b['idx'], text=f'{"Back" if side == "retro" else "Photo"} {i}/{n} · straightening and cutting out…')
            (cx, cy), (rw, rh), ra = b['rect']; kk = dpi / PREVIEW_DPI
            prior = ((cx * kk - x * dpi, cy * kk - y * dpi), (rw * kk, rh * kk), ra)
            t_raw = time.time() - t
            # (3.76) lo scontorno parte negli aiutanti; intanto lo scanner passa alla foto dopo
            pending.append(dict(i=i, b=b, name=name, x=x, y=y, w=w, h=h, dpi=dpi, gid=gid, t=t, t_raw=t_raw, raw=raw, raw16=raw16,
                                raw_path=raw_path, cx=cx, cy=cy, nota=nota, fut=_cut_by_choice(raw, dpi, prior, bg, contrast, b.get('whole'))))
            while pending and (pending[0]['fut'].done() or len(pending) > CUTPOOL.size):
                self._finish_cut(pending.pop(0), n, side, orient, out_color, backs)
        while pending:
            if self.cancel.is_set(): raise Cancelled()
            self._finish_cut(pending.pop(0), n, side, orient, out_color, backs)
        if side == 'retro' and backs:
            self.match_and_save(backs, fronts or [], dpi, out_color)
        if source:
            try:
                import shutil
                dst = os.path.join(DIR_ARRIVO_FATTE, os.path.basename(source))
                if os.path.exists(dst): dst = os.path.join(DIR_ARRIVO_FATTE, f'{time.time():.0f}_' + os.path.basename(source))
                shutil.move(source, dst)
            except Exception:
                log_line(traceback.format_exc())
            self._source = None
        self.say('busy', on=False, text=f'Done: {quanti(n, "back" if side == "retro" else "photo")} in {LY.display_path("cut")}'   # (5.03)
                                        + (f' · {NON_DRITTO}' if self._storte else ''))                                       # (5.34)
        self.say('ding', ok=True)

    def _finish_cut(self, it, n, side, orient, out_color, backs):
        """(3.76) La seconda meta' di una foto: risultato dello scontorno (dagli aiutanti) -> 16 bit, orientamento, salvataggio.
        Le foto si chiudono sempre nell'ordine in cui sono state scansionate."""
        i, b, name, x, y, w, h, dpi = it['i'], it['b'], it['name'], it['x'], it['y'], it['w'], it['h'], it['dpi']
        gid, t, t_raw, raw, raw16, raw_path, cx, cy = it['gid'], it['t'], it['t_raw'], it['raw'], it['raw16'], it['raw_path'], it['cx'], it['cy']
        t_wait = time.time()
        g, a, ang, last, t_cut = it['fut'].result()
        cutmem_scan(raw, dpi, (g, a, ang, last), b.get('whole'))     # (4.86) il laboratorio lo mostra subito
        engine.LAST_CUT.clear(); engine.LAST_CUT.update(last)        # i dati del taglio, come se fosse stato fatto qui
        log_line(f'tempi {name}: passata {t_raw:.1f} s{" (comune)" if gid is not None else ""} · scontorno {t_cut:.1f} s'
                 f' (atteso {time.time() - t_wait:.1f} s)')
        try:
            v_ = engine.LAST_CUT.get('vettore') or {}
            if v_:
                bl_ = v_.get('bolla')          # (3.66) di quanti gradi la stampa finita e' stata messa in bolla sui suoi lati
                bl_ = f" · in bolla {bl_:+.2f} gradi" if isinstance(bl_, float) else (f" · {bl_}" if bl_ else '')
                if v_.get('squadra'): bl_ += f" sui lati lunghi (stampa fuori squadra di {abs(v_['squadra']):.2f} gradi)"
                log_line(f"taglio {name}: tipo {(engine.LAST_CUT.get('tipo') or {}).get('codice', '-')} · {v_.get('taglio', '-')} · {v_.get('bordo', '-')} · {v_.get('esito', '-')}{bl_}")
        except Exception: pass
        dr = last.get('dritto')                                       # (5.34) CUT > WHOLE
        if dr:
            log_line(f"{name}: vetro intero, {dr['riga']}")
            if dr['gradi'] is None: self._storte += 1; it['nota'] = ' · '.join(x_ for x_ in (it.get('nota'), NON_DRITTO) if x_)
        pos = (cx / PREVIEW_DPI * 25.4, cy / PREVIEW_DPI * 25.4)
        tp_ = dict(engine.LAST_CUT.get('tipo') or {})
        if side == 'retro':
            # il nome si decide dopo, confrontando la forma con i fronti
            backs.append(dict(img=g, alpha=a, ang=ang, pos=pos, sig=engine.shape_signature(g, a, dpi), tmp=name,
                              idx=b['idx'], bbox=(x, y, w, h), secs=time.time() - t, raw=raw_path, dpi=dpi, nota=it.get('nota') or ''))
            return
        g16 = None
        if raw16 is not None:
            try:
                g16 = vetro_16(raw16, raw, dr, dpi) if dr else sedici_intera(raw16, raw, g, last)      # (5.34) tutto il vetro, o taglio spento
                if g16 is None and not dr: g16 = engine.cut_like(raw16, raw, g)        # stessa geometria dello scontorno, sui 16 bit
            except Exception: log_line('16 bit: ' + traceback.format_exc()[-300:])
            if g16 is None: log_line(f'{name}: il taglio a 16 bit non torna con quello a 8 bit: salvo solo gli 8 bit')
        k = engine.auto_orient(g, a) if orient else 0
        onote = '' if not orient or engine.LAST_ORIENT.get('sure', True) else 'rotation not certain: check it (↶ ↷)'
        onote = ' · '.join(x_ for x_ in (it.get('nota'), onote) if x_)
        g, a = engine.rotate_k(g, k), engine.rotate_k(a, k)
        if g16 is not None: g16 = engine.rotate_k(g16, k)
        sig = engine.shape_signature(g, a, dpi)
        os.makedirs(DIR_FORME, exist_ok=True)
        upath.imwrite(os.path.join(DIR_FORME, name + '.png'), sig['mask'])
        self.say('front_sig', entry={'name': name, 'w_mm': sig['w_mm'], 'h_mm': sig['h_mm'], 'tone': sig['tone'], 'pos': pos, 'k': k})
        if not out_color:
            g = engine.to_gray(g)   # il ritaglio usa il colore, l'uscita e' in bianco e nero
            if g16 is not None: g16 = cv2.cvtColor(g16, cv2.COLOR_BGR2GRAY)
        final = os.path.join(DIR_PRONTE, name + '.png')
        rest = None
        if QUALITY['polvere'] or QUALITY['restauro']:
            self.say('step', i=i, n=n, idx=b['idx'], text=f'Photo {i}/{n} · dust and colours…')
            g, rest = restore_now(name, g, g16, a, dpi)
        self._save(final, name, g, a, dpi)
        if g16 is not None:
            _EXTRAS.submit(_save_extras, name, g, g16, a, dpi)
        _EXTRAS.submit(grezza_png, raw_path, dpi)                  # (5.33)
        secs = time.time() - t
        self._log(name, side, dpi, (x, y, w, h), ang, k, secs, onote)
        tipi_set(name, tp_)
        self.say('done_one', path=final, name=name, i=i, n=n, idx=b['idx'], secs=secs, angle=ang, k=k, note=onote, rest=rest,
                 tipo=tp_.get('codice'), tipo_det=tp_.get('dettaglio', ''))

    def _veri16(self, a, passate=1):
        """(5.32) la lettura porta davvero 16 bit? Un driver puo' allargare 8 bit a 16: il file resta a 16 bit (come prima), ma
        si dice, una volta per lavoro, che non ci sono toni in piu' -> la stessa immagine"""
        import film
        b = film.bit_veri(a)
        if b < 16: log_line(f'stampe: file a 16 bit, ma la lettura ne porta {b}')
        if b <= 8 and passate < 2 and not getattr(self, '_detto8', False):
            self._detto8 = True
            self.say('status', text='The scanner driver delivers 8-bit data in a 16-bit file: the files are 16-bit but hold no extra tones.')
        return a

    def _grab(self, dpi, x, y, w, h, side):
        """(3.54) una zona del vetro -> (immagine 8 bit, immagine 16 bit o None). Con 16 BIT acceso passa dal driver
        TWAIN del produttore (il WIA di Windows sul V600 arriva a 24 bit); con PASSATE > 1 legge la zona piu' volte e fa
        la media allineata (meno rumore nelle ombre). Se il driver TWAIN non risponde si torna agli 8 bit, senza fermarsi."""
        import film
        P = max(1, min(4, int(QUALITY.get('passate') or 1))) if side == 'fronte' else 1
        if QUALITY.get('bit16') and side == 'fronte' and CFG.get('backend') in ('escl', 'remoto') and not getattr(self, '_no16', False):
            # (5.31) scanner di rete eSCL: i 48 bit si chiedono direttamente allo scanner (modo RGB48, PNG a 16 bit)
            imgs, arrs = [], []
            self._want16 = True
            try:
                for _ in range(P):
                    imgs.append(self.scan(dpi, x, y, w, h, path=None, color=True))
                    if getattr(self, '_last16', None) is not None: arrs.append(self._last16)
            finally:
                self._want16 = False
            if len(arrs) == len(imgs) and arrs:
                raw16 = film.merge_passes(arrs) if len(arrs) > 1 else arrs[0]
                if raw16.shape[:2] != imgs[0].shape[:2]:
                    raw16 = cv2.resize(raw16, (imgs[0].shape[1], imgs[0].shape[0]), interpolation=cv2.INTER_AREA)
                log_line(f'stampe 16 bit via eSCL: {len(arrs)} passate, {raw16.shape[1]}x{raw16.shape[0]} px')
                return (raw16 >> 8).astype(np.uint8), self._veri16(raw16, len(arrs))
            if getattr(self, '_bn', False):
                # (5.32) bianco e nero: molti scanner di rete danno 16 bit solo in grigio. Il ritaglio usa la lettura a colori,
                # i toni quella in grigio della stessa zona
                self._want16 = True
                try: self.scan(dpi, x, y, w, h, path=None, color=False)
                finally: self._want16 = False
                if getattr(self, '_last16', None) is not None:
                    raw16 = self._last16
                    if raw16.shape[:2] != imgs[0].shape[:2]: raw16 = cv2.resize(raw16, (imgs[0].shape[1], imgs[0].shape[0]), interpolation=cv2.INTER_AREA)
                    log_line(f'stampe in grigio a 16 bit via eSCL: {raw16.shape[1]}x{raw16.shape[0]} px')
                    return (film.merge_passes(imgs) if P > 1 else imgs[0]), self._veri16(raw16)
                log_line('eSCL: niente 16 bit neanche in grigio, si resta a 8 bit'); self._no16 = True
                self.say('status', text='16-BIT GREY: this network scanner only delivers 8-bit images: the files are 8-bit grey.')
                return (film.merge_passes(imgs) if P > 1 else imgs[0]), None
            self._no16 = True
            log_line('eSCL: lo scanner non ha dato immagini a 16 bit, si resta a 8 bit')
            self.say('status', text='48-BIT COLOUR: this network scanner does not deliver 48-bit images, scanning at 24-bit colour. The rest works as usual.')
            return (film.merge_passes(imgs) if P > 1 else imgs[0]), None
        if QUALITY.get('bit16') and side == 'fronte' and os.name == 'nt' and CFG.get('backend') != 'remoto' and not getattr(self, '_no16', False):
            py32 = ensure_py32(lambda t: self.say('status', text=t))
            if py32:
                base = os.path.join(DIR_GREZZE, f'_hq_{datetime.datetime.now():%H%M%S%f}')
                area = f'{x:.4f},{y:.4f},{x + w:.4f},{y + h:.4f}'
                self._bopts = {'prints': True}
                try:
                    try: free_scanner(kill_orphans=False)
                    except Exception: pass
                    res = self._bridge(py32, base, dpi, area=[area] * P)
                finally:
                    self._bopts = None
                files = [r for r in (res.get('files') or []) if r.get('file') and os.path.exists(r['file'])]
                if res.get('ok') and files:
                    arrs, bits = [], max(int(r.get('bits') or 8) for r in files)
                    for r in files:
                        try:
                            a_, mx, _ = film.load_raw(r['file']); a_ = film.fix_endian(a_)
                            a_ = np.ascontiguousarray(a_[..., ::-1])               # RGB -> BGR
                            if a_.dtype != np.uint16: a_ = a_.astype(np.uint16) * 257
                            arrs.append(a_)
                        finally:
                            try: os.remove(r['file'])
                            except OSError: pass
                    raw16 = film.merge_passes(arrs) if len(arrs) > 1 else arrs[0]
                    real, riga = dpi_veri(raw16.shape[1], raw16.shape[0], {'dpi': self._real_dpi(files[0]), 'area': [0, 0, files[0].get('w_in'), files[0].get('h_in')]}, dpi)
                    if riga: log_line(riga)
                    self._dpi_img = dpi if float(real) - dpi > -0.5 else int(round(float(real)))
                    if float(real) - dpi > 0.5:                  # (5.33) solo in giu': mai pixel inventati
                        f = dpi / float(real)
                        raw16 = cv2.resize(raw16, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
                    log_line(f'stampe {bits} bit via TWAIN: {len(arrs)} passate, {raw16.shape[1]}x{raw16.shape[0]} px, dpi {real}')
                    return (raw16 >> 8).astype(np.uint8), (self._veri16(raw16, len(arrs)) if bits > 8 else None)
                self._no16 = True
                log_line(f'16 bit non riusciti ({res.get("error") or res.get("stopped") or "nessun file"}): torno agli 8 bit')
                self.say('status', text='16-BIT GREY: the scanner driver did not deliver 16-bit images: the files are 8-bit grey (details in log.txt).'
                         if getattr(self, '_bn', False) else
                         '48-BIT COLOUR: the scanner driver did not deliver 48-bit images, scanning at 24-bit colour '
                                        '(details in log.txt). The rest works as usual.')
        imgs = []
        for _ in range(P):
            im = self.scan(dpi, x, y, w, h, path=None, color=True)
            if imgs and self._dpi_img != d0: self._dpi_img = d0; log_line('passata in piu\' a un\'altra risoluzione: non la uso'); break      # (5.34)
            imgs.append(im); d0 = self._dpi_img
        return (film.merge_passes(imgs) if P > 1 else imgs[0]), None

    def _save(self, final, name, g, a, dpi, meta=None):
        engine.save_png(final, g, a, dpi, meta)
        if not meta:
            try: engine.png_set_xmp(final, engine.xmp_packet('', (), name, source='print', digitized=_now_iso()))
            except Exception: log_line(traceback.format_exc()[-300:])
        if QUALITY.get('svg') and (a < 255).any():   # fondo a contrasto: salva anche il tracciato vettoriale del contorno (5.03: se richiesto)
            try: engine.mask_to_svg(a, dpi, final[:-4] + LY.get('outline'))
            except Exception: log_line(traceback.format_exc())

    def _log(self, name, side, dpi, bbox, ang, k, secs, note):
        x, y, w, h = bbox
        registro_append([datetime.datetime.now().isoformat(timespec='seconds'), name, side, dpi,
                         f'{x:.2f}', f'{y:.2f}', f'{w:.2f}', f'{h:.2f}', f'{ang:.1f}', k * 90, f'{secs:.0f}', note])

    def match_and_save(self, backs, fronts, dpi, out_color):
        """Abbina ogni retro al suo fronte confrontando il contorno della carta (specchiato) al decimo di mm."""
        self.say('status', text='Matching 1 back to its front by comparing outlines…' if len(backs) == 1 else f'Matching {len(backs)} backs to their fronts by comparing outlines…')
        F = []
        for f in fronts:
            p = os.path.join(DIR_FORME, f['name'] + '.png')
            m = upath.imread(p, cv2.IMREAD_GRAYSCALE) if os.path.exists(p) else None
            if m is not None:
                F.append({'name': f['name'], 'pos': tuple(f['pos']), 'k': f.get('k'),
                          'sig': {'mask': m, 'w_mm': f['w_mm'], 'h_mm': f['h_mm'], 'tone': f['tone']}})
        if not F:
            # nessun fronte in attesa: cerco tra tutte le foto già nella cartella
            self.say('status', text='No fronts waiting: looking for the right front among all photos in the folder…')
            for name in folder_fronts():
                m = front_mask(name)
                if m is None: continue
                has = os.path.exists(os.path.join(DIR_PRONTE, LY.back_name(name) + '.png'))   # (5.03)
                F.append({'name': name, 'pos': None, 'penalty': 0.05 if has else 0.0,
                          'sig': {'mask': m, 'w_mm': m.shape[1] / engine.SIG_PX_MM, 'h_mm': m.shape[0] / engine.SIG_PX_MM, 'tone': None}})
        res = engine.match_backs(F, backs) if F else [(None, None, 0, False)] * len(backs)
        used = []
        dpi_job = dpi
        for n_, (b, (j, mm, k, ok)) in enumerate(zip(backs, res), 1):
            dpi = b.get('dpi') or dpi_job                          # (5.33) i dpi di QUESTO retro (uno grande puo' averne meno)
            g, a = engine.rotate_k(b['img'], k), engine.rotate_k(b['alpha'], k)   # girato come la pagina di un libro
            if not out_color: g = engine.to_gray(g)
            if j is None:
                name = LY.orphan_back_name(f'{datetime.datetime.now():%H%M%S}', n_)   # (5.03)
                note = 'no matching front (different shape or size)'
            else:
                name = LY.back_name(F[j]['name'], sure=ok)   # (5.03)
                if os.path.exists(os.path.join(DIR_PRONTE, name + '.png')):
                    # quel fronte ha già un retro: non lo sovrascrivo, lo lascio da verificare a mano
                    name = LY.back_name(F[j]['name'], sure=False); ok = False   # (5.03)
                    if os.path.exists(os.path.join(DIR_PRONTE, name + '.png')):
                        name += datetime.datetime.now().strftime('_%H%M%S')
                note = f'matched to {F[j]["name"]} · edge difference {mm:.2f} mm' + ('' if ok else ' · uncertain')
                if ok: used.append(F[j]['name'])
                if not ok: note += ' · pick the right front'
                fl = engine.LAST_FLIP.get(n_ - 1)
                if fl:
                    note += (' · straight edges: back turned the way you flipped the other cards' if fl['votes']
                             else ' · straight edges: back turned like a book page (check ↶↷)')
            if b.get('nota'): note += ' · ' + b['nota']
            final = os.path.join(DIR_PRONTE, name + '.png')
            meta = None
            if ocr.available():
                # lettura del retro (timbri, studio, carta, date): in locale, ~1 s. (3.50) La lettura del corsivo col modello
                # NON si fa piu' qui dentro: bloccava la scansione per minuti (fino a 4 orientamenti col 27B). Il retro si
                # salva subito e il modello lo legge in background appena lo scanner e' libero (ocr_backfill).
                self.say('step', i=n_, n=len(backs), idx=b['idx'], text=f'Back {n_}/{len(backs)} · reading the writing on the back…')
                try:
                    rd = ocr.read(g if g.ndim == 3 else cv2.cvtColor(g, cv2.COLOR_GRAY2BGR), a, deep=False)
                    sm = ocr.summary(rd)
                    if sm: note += ' · back: ' + sm
                    meta = {'Description': sm, 'SCN': json.dumps(ocr.meta(rd, F[j]['name'] if j is not None else None), ensure_ascii=False)}
                except Exception:
                    log_line('lettura retro: ' + traceback.format_exc()[-600:])
            rest = None
            if QUALITY['polvere'] or QUALITY['restauro']:
                # (3.63) DUST e RESTORE anche sui retro, DOPO la lettura (che resta sull'originale): la scrittura non si tocca
                self.say('step', i=n_, n=len(backs), idx=b['idx'], text=f'Back {n_}/{len(backs)} · dust and paper…')
                g, rest = restore_now(name, g, None, a, dpi, back=True)
            self._save(final, name, g, a, dpi, meta)
            try: os.replace(b['raw'], os.path.join(DIR_GREZZE, LY.raw_name(name)))   # (5.03)
            except OSError: pass
            _EXTRAS.submit(grezza_png, os.path.join(DIR_GREZZE, LY.raw_name(name)), dpi)
            self._log(name, 'retro', dpi, b['bbox'], b['ang'], k, b['secs'], note)
            self.say('done_one', path=final, name=name, i=n_, n=len(backs), idx=b['idx'], secs=b['secs'], angle=b['ang'], k=k,
                     note=note, warn=(j is None or not ok or LY.is_to_check(name)), rest=rest)   # (5.03)
        self.say('fronts_matched', names=used)
        threading.Thread(target=rebuild_catalog, daemon=True).start()


CATALOGO_RETRO = LY.path(OUT, 'catalog_backs')   # (5.03)
DIR_NOMI = LY.path(OUT, 'named')   # (5.03)
FILE_LOCK = threading.RLock()        # una sola scrittura per volta sui PNG finiti (rotazione, abbinamento, lettura retro)


DEEP_TOLTI = ('CHURRO',)            # modelli tolti: le loro letture non contano (CHURRO descriveva invece di trascrivere)

def _dp(d):
    dp = (d or {}).get('deep') or {}
    return {} if str(dp.get('model') or '').startswith(DEEP_TOLTI) else dp


def _label(d):
    """Etichetta breve e leggibile per il nome del file: data, luogo, studio, nomi, oppure l'inizio della scritta."""
    import re
    dp = _dp(d)
    parts = []
    for x in (d.get('dates') or [])[:1]: parts.append(str(x).replace('/', '-'))
    for x in (dp.get('places') or [])[:2]: parts.append(str(x))
    for x in (d.get('studio') or [])[:1]:
        x = re.split(r'\s*[-,·|]\s*|\s+(?:via|v\.le|viale|piazza|corso|tel|ruf)\b', str(x), flags=re.I)[0]
        if x: parts.append(' '.join(x.split()[:4]))
    for x in (dp.get('names') or [])[:2]: parts.append(str(x))
    if len(parts) <= 1:                                   # niente luoghi/nomi/studio: l'inizio della scritta
        t = (dp.get('text') or '').replace('[?]', ' ')
        t = ' '.join(l.strip() for l in t.split('\n') if re.sub(r'\W', '', l))
        # niente marca della carta stampata (LEONAR, AGFA…: non e' una scritta) e niente frammenti senza lettere ("31)")
        brands = {re.sub(r'\W', '', str(p)).lower() for p in (d.get('paper') or [])}
        words = [w for w in t.split() if re.sub(r'\W', '', w).lower() not in brands and sum(ch.isalpha() for ch in w) >= 2]
        if sum(len(w) for w in words) >= 4: parts.append(' '.join(words[:6]).replace('/', '-'))
    if not parts and d.get('paper'): parts.append('paper ' + d['paper'][0])     # (5.02) etichette dei nomi in inglese
    lab = ' · '.join(dict.fromkeys(p.strip() for p in parts if p and p.strip()))
    lab = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', lab)          # caratteri vietati nei nomi di Windows
    lab = re.sub(r'\s+', ' ', lab).strip(' .·')
    return lab[:70].rstrip(' .·')


# (5.32) IL NOME SCRITTO A MANO sulla scheda di una foto o di un fotogramma ({"CS_0012": "Nonna al mare"}). Il file in 'cut' tiene
# il suo numero, che serve ad abbinare fronte, retro, grezzo e originale; il nome va nelle copie di 'cut/named' (hard link) e di 'export'
NOMI_FILE = LY.path(OUT, 'names'); _NOMI_LOCK = threading.Lock(); _NOMI_FATTI = {}
NOMINABILE = re.compile(r'CS_\d{4,}|R\d{4}_\d{2,3}')


def _nomi_buoni(d): return {k: v for k, v in d.items() if isinstance(v, str) and v and NOMINABILE.fullmatch(k)}


def nomi_load():
    try:
        with open(NOMI_FILE, encoding='utf-8') as fh: d = json.load(fh)
        return _nomi_buoni(d) if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}


def nome_pulito(t):
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', ' ', str(t or ''))
    return re.sub(r'\s+', ' ', t).strip(' .')[:80].rstrip(' .')


def nomi_set(nuovi):
    """{foto: nome} ('' toglie il nome) -> tutti i nomi"""
    with _NOMI_LOCK:
        d = _nomi_buoni(upath.leggi_dati(NOMI_FILE)); prima = dict(d)             # (5.33) un file occupato non e' un file vuoto
        for k, t in nuovi.items():
            if not NOMINABILE.fullmatch(k): continue
            t = nome_pulito(t)
            if t: d[k] = t
            else: d.pop(k, None)
        if d != prima:
            os.makedirs(os.path.dirname(NOMI_FILE), exist_ok=True)
            upath.scrivi_dati(NOMI_FILE, d, sort_keys=True)
        return d


def _nome_copia(src, dst):
    """collegamento fisico; dove il disco non li ha (exFAT, dischi di rete) una copia"""
    try: os.link(src, dst)
    except FileExistsError: raise
    except OSError: shutil.copy2(src, dst)


def nomi_rifai(src):
    """(5.33) il file src e' stato riscritto (solo metadati): la copia col suo nome torna uguale"""
    for dst, s in list(_NOMI_FATTI.items()):
        if s != src: continue
        try:
            if os.path.samefile(src, dst): continue
            os.remove(dst); _nome_copia(src, dst)
        except OSError: _NOMI_FATTI.pop(dst, None)


def nomi_controlla():
    """una foto rifatta o girata dopo e' un file nuovo: la copia col suo nome va rifatta"""
    for dst, src in list(_NOMI_FATTI.items()):
        try:
            a, b = os.stat(src), os.stat(dst)
            if (a.st_mtime_ns, a.st_size) == (b.st_mtime_ns, b.st_size): continue
        except OSError:
            if not os.path.exists(src): continue
        try:
            with FILE_LOCK:
                if os.path.exists(dst): os.remove(dst)
                _nome_copia(src, dst)
        except OSError: _NOMI_FATTI.pop(dst, None)                 # aperto in un altro programma: si rifa' al prossimo catalogo


def update_named_links(rows, nomi={}):
    """SCANSIONI\\pronte_con_nomi: le stesse foto (fronte + retro) con nel nome quello che c'e' scritto sul retro,
    es. "CS_0309 - 1937 · Berlin · Foto Meinen.png". Sono collegamenti fisici (hard link): zero spazio in piu',
    gli originali in "pronte" restano con il loro nome (servono all'app per abbinare fronti e retri)."""
    try:
        os.makedirs(DIR_NOMI, exist_ok=True)
        for f in os.listdir(DIR_NOMI):
            if f.lower().endswith('.png') or re.match(r'R\d{4}_\d{2,3} - .*\.(tif|jpg)$', f):
                try: os.remove(os.path.join(DIR_NOMI, f))
                except OSError: pass
        n = 0; _NOMI_FATTI.clear()
        for k, t in sorted(nomi.items()):                         # (5.32) i fotogrammi della pellicola con un nome scritto a mano
            if not k.startswith('R'): continue
            for x in ('.tif', '.jpg'):
                p = os.path.join(film_dir(k), k + x); q = os.path.join(DIR_NOMI, f'{k} - {t}{x}')
                if not os.path.exists(p): continue
                try: _nome_copia(p, q); _NOMI_FATTI[q] = p; n += 1
                except OSError as e: log_line(f'{LY.DIRS["named"]}: {k}: {e}')
        used = set()
        for back, front, lab in rows:
            if not lab: continue
            pairs = ((back, f'{lab}.png'),) if (lab.startswith('CS_') and LY.named_label('back2') in lab) else \
                    ((front, f'{front} - {lab}.png'), (back, f'{front or back}{LY.named_label("back")}{lab}.png'))   # (5.03)
            for src, dst in pairs:
                if not src: continue
                p = os.path.join(DIR_PRONTE, src + '.png')
                if not os.path.exists(p): continue
                base, i = dst[:-4], 2
                while dst.lower() in used: dst = f'{base} ({i}).png'; i += 1      # due foto con lo stesso nome: (2)
                used.add(dst.lower())
                q = os.path.join(DIR_NOMI, dst)
                try:
                    if (front or LY.front_of(back or '')) in nomi: _nome_copia(p, q); _NOMI_FATTI[q] = p      # (5.32) nome scritto a mano
                    else: os.link(p, q)
                    n += 1
                except FileExistsError:
                    continue
                except OSError as e:
                    log_line(f'{LY.DIRS["named"]}: collegamento non riuscito ({e}): disco che non li supporta?'); return   # (5.03)
        if n: log_line(f'{LY.DIRS["named"]}: {n} file con il nome dal retro')
    except Exception:
        log_line(LY.DIRS['named'] + ': ' + traceback.format_exc()[-300:])


def _now_iso():
    return datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')


_REG_TIMES = {'mt': None, 'd': {}}

def _scan_time(name):
    """quando e' stata scansionata una foto (dal registro) -> testo ISO o None"""
    try:
        mt = os.path.getmtime(REGISTRO)
        if _REG_TIMES['mt'] != mt:
            d = {}
            with open(REGISTRO, newline='', encoding='utf-8-sig', errors='replace') as fh:
                for r in csv.reader(fh, delimiter=';'):
                    if len(r) > 1 and r[1] and r[0][:4].isdigit(): d.setdefault(r[1], r[0][:19])
            _REG_TIMES.update(mt=mt, d=d)
        return _REG_TIMES['d'].get(name)
    except Exception:
        return None


def _back_scn(front):
    for suf in LY.back_suffixes():   # (5.03)
        p = os.path.join(DIR_PRONTE, front + suf + '.png')
        if os.path.exists(p): return _png_scn(p, full=True)
    return {}


def photo_date(fd, bd):
    """data della foto SOLO se e' scritta (sul retro o sulla foto): -> (anno, mese, giorno) o None.
    L'epoca stimata dall'aspetto ("c. 1925-1940") resta nella descrizione: messa come data di scatto sarebbe un'invenzione."""
    try:
        place, how, date, dhow = where_when(fd or {}, bd or {})
    except Exception:
        return None
    if dhow in ('written on the back', 'written on the photo', 'scritta sul retro', 'scritta sulla foto'): return engine.parse_date(date)   # (5.01) inglese + vecchi
    return None


def _front_kws(nd):
    return list(dict.fromkeys([x['name'] for x in nd.get('places') or []] + (nd.get('dates') or [])
                              + ([era_text(nd['era'])] if nd.get('era') and not nd.get('dates') else []) + ([nd['setting']] if nd.get('setting') else [])
                              + [nd[k] for k in ('occasion', 'kind', 'area') if nd.get(k)] + (nd.get('keywords') or [])))


def front_xmp(name, d=None, desc=None):
    """XMP di un fronte: descrizione, parole chiave, tipo di originale (stampa), DATA presa dal suo retro, data di scansione"""
    p = os.path.join(DIR_PRONTE, name + '.png')
    if d is None: d = _png_scn(p, full=True)
    nd = (d or {}).get('fdeep') or {}
    if desc is None: desc = front_description(nd) if nd else ''
    return engine.xmp_packet(desc or '', _front_kws(nd) if nd else [], name, source='print',
                             date=photo_date(nd, _back_scn(name)), digitized=_scan_time(name))


def back_xmp(name, d=None, desc=None):
    p = os.path.join(DIR_PRONTE, name + '.png')
    if d is None or desc is None:
        t = png_texts(p)                         # (5.0) senza decodificare la foto
        d = d if d is not None else json.loads(t.get('SCN') or '{}')
        desc = desc if desc is not None else (t.get('Description') or '')
    return engine.xmp_from_scn(d, desc or '', name, digitized=_scan_time(name))


def _png_set_texts(path, items):
    """(5.02) come engine.png_set_xmp, per piu' testi iTXt insieme (XMP + Description): si sostituiscono SOLO quei pezzi di
    testo, l'immagine resta byte per byte (niente ricompressione), file provvisorio + replace, stessa data del file. -> True"""
    import struct, zlib
    with open(path, 'rb') as fh: b = fh.read()
    if b[:8] != b'\x89PNG\r\n\x1a\n': return False
    keys = {k.encode('latin-1') + b'\x00': k for k in items}
    new = b''.join(struct.pack('>I', len(dt)) + b'iTXt' + dt + struct.pack('>I', zlib.crc32(b'iTXt' + dt) & 0xffffffff)
                   for dt in (k.encode('latin-1') + b'\x00\x00\x00\x00\x00' + str(v).encode('utf-8') for k, v in items.items() if v))
    out = [b[:8]]; i = 8; put = False
    while i < len(b):
        n = struct.unpack('>I', b[i:i + 4])[0]; t = b[i + 4:i + 8]
        if t == b'iTXt' and any(b[i + 8:i + 8 + len(k)] == k for k in keys): pass      # il testo vecchio va via
        else:
            if t == b'IDAT' and not put: out.append(new); put = True
            out.append(b[i:i + 12 + n])
        i += 12 + n
    if not put: return False
    st = os.stat(path); upath.scrivi(path, b''.join(out))
    try: os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    except OSError: pass
    return True


def _front_meta_texts(nm, p):
    """(5.02) XMP del fronte e, se la descrizione dentro il file e' diversa (etichette italiane delle versioni vecchie),
    anche la Description: cosi' quando l'XMP si riscrive per altri motivi le due restano uguali e in inglese."""
    d = _png_scn(p, full=True); nd = (d or {}).get('fdeep') or {}
    desc = front_description(nd) if nd else ''
    import iptc
    items = {'XML:com.adobe.xmp': iptc.finale(nm, front_xmp(nm, d, desc), iptc.leggi_file(p))}      # (5.33) con i campi scritti in INFO; quelli di un altro programma restano
    if nd and desc and (png_texts(p).get('Description') or '') != desc: items['Description'] = desc
    return items


def refresh_front_xmp(back_path):
    """il retro e' stato letto: il suo fronte prende subito la data scritta (solo il pacchetto XMP, l'immagine non si tocca)"""
    try:
        nm = os.path.splitext(os.path.basename(back_path))[0]
        if not LY.has_front(nm): return                                                              # (5.03)
        fp = os.path.join(DIR_PRONTE, LY.front_of(nm) + '.png')
        if not os.path.exists(fp): return
        with FILE_LOCK: _png_set_texts(fp, _front_meta_texts(LY.front_of(nm), fp))    # (5.02) XMP + Description
    except Exception:
        log_line('xmp fronte: ' + traceback.format_exc()[-300:])


META_V = 1
_SYNC_LOCK = threading.Lock()
META_CACHE = LY.path(OUT, 'xmp_cache')   # (5.03)


def sync_metadata(is_busy=lambda: False):
    """Tutti i file in 'pronte' con i metadati di adesso (tipo di originale, data scritta, data di scansione).
    Si riscrive solo il pacchetto XMP (veloce, l'immagine resta identica) e solo dove e' cambiato: un indice
    ricorda cosa e' gia' a posto. -> quanti file aggiornati"""
    try:
        with open(META_CACHE, encoding='utf-8') as fh: cache = json.load(fh)
        if cache.get('v') != META_V: cache = {'v': META_V, 'f': {}}
    except Exception:
        cache = {'v': META_V, 'f': {}}
    import iptc                                                          # (5.33) INFO
    done = 0; seen = set()
    files = sorted(os.listdir(DIR_PRONTE))
    files = [f for f in files if LY.is_back(f)] + [f for f in files if not LY.is_back(f)]   # (5.03)
    for f in files:                                # prima i retro: il fronte prende la data dal retro gia' aggiornato
        if not f.endswith('.png') or f.endswith('.tmp.png'): continue
        nm = f[:-4]; p = os.path.join(DIR_PRONTE, f)
        if not (re.fullmatch(r'CS_\d{4}', nm) or LY.is_back(nm)): continue   # (5.03)
        if is_busy(): break
        seen.add(f)
        try:
            mt = os.path.getmtime(p)
            bk = ''
            if re.fullmatch(r'CS_\d{4}', nm):
                for suf in LY.back_suffixes():   # (5.03)
                    q = os.path.join(DIR_PRONTE, nm + suf + '.png')
                    if os.path.exists(q): bk = f'{os.path.getmtime(q):.0f}'; break
            im_ = iptc.impronta(nm); key = f'{mt:.0f}|{bk}' + (f'|i{im_}' if im_ else '')
            if cache['f'].get(f) == key: continue
            with FILE_LOCK:                        # (5.02) fronti: XMP + Description insieme (solo pezzi di testo)
                if re.fullmatch(r'CS_\d{4}', nm): _png_set_texts(p, _front_meta_texts(nm, p))
                else: engine.png_set_xmp(p, iptc.finale(nm, back_xmp(nm), iptc.leggi_file(p)))
            cache['f'][f] = key; done += 1
        except Exception:
            log_line(f'metadati {f}: ' + traceback.format_exc()[-200:])
    cache['f'] = {k: v for k, v in cache['f'].items() if k in seen or not os.path.exists(os.path.join(DIR_PRONTE, k))}
    try:
        with open(META_CACHE + '.tmp', 'w', encoding='utf-8') as fh: json.dump(cache, fh)
        os.replace(META_CACHE + '.tmp', META_CACHE)
    except Exception:
        pass
    if done: log_line(f'metadati: {done} file con tipo di originale e data aggiornati')
    return done


def _exif_bytes(name, date, desc, digitized, dpi, autore='', diritti=''):
    """EXIF per JPEG / TIFF / JPEG XL: data di scatto (quella scritta), data di scansione, descrizione, programma"""
    from PIL import Image
    ex = Image.Exif()
    ex[0x0131] = 'SCN film & photo scanner'
    if desc: ex[0x9C9C] = (desc[:2000] + '\0').encode('utf-16-le')          # Commenti di Windows (Unicode)
    if desc: ex[0x010E] = desc.encode('ascii', 'replace').decode('ascii')[:2000]
    if autore and autore.isascii(): ex[0x013B] = autore[:500]                 # EXIF tiene solo lettere semplici: con gli accenti resta l'XMP
    if diritti and diritti.isascii(): ex[0x8298] = diritti[:500]
    ifd = ex.get_ifd(0x8769)
    if date and date[0]:
        y, mo, d = (list(date) + [None, None])[:3]
        ifd[0x9003] = f'{y:04d}:{mo or 1:02d}:{(d if mo and d else 1):02d} 12:00:00'
    if digitized:
        ifd[0x9004] = str(digitized).replace('-', ':', 2).replace('T', ' ')[:19]
    return ex.tobytes()


def export_file(src, dst, fmt, bit=16, dpi_max=0):
    """una copia nel formato scelto, con metadati (XMP + EXIF). JPEG: (4.23) le stampe rettangolari si tagliano sul
    rettangolo pieno dentro la foto (niente angoli e strisce bianche); fondo bianco solo dove la forma non e' rettangolare.
    (5.32) bit=16: il TIFF prende i toni a 16 bit dal master, se la foto e' stata scansionata cosi'; dpi_max: rimpicciolita a quella
    risoluzione (mai ingrandita)."""
    from PIL import Image
    with Image.open(src) as im:
        t = dict(getattr(im, 'text', None) or {}); im.load()
        dpi = im.info.get('dpi', (300, 300)); icc = im.info.get('icc_profile')
        img = im.copy()
    nm = os.path.splitext(os.path.basename(src))[0]
    try:
        d = json.loads(t.get('SCN') or '{}')
    except Exception:
        d = {}
    xmp = t.get('XML:com.adobe.xmp') or (front_xmp(nm, d) if re.fullmatch(r'CS_\d{4}', nm) else back_xmp(nm, d, t.get('Description') or ''))
    if re.fullmatch(r'CS_\d{4}', nm):
        nd = d.get('fdeep') or {}; date = photo_date(nd, _back_scn(nm)); desc = front_description(nd) if nd else ''
    else:
        date = engine.scn_date(d); desc = t.get('Description') or ''
    try:                                                                # (5.33) INFO: autore, diritti, data e testo anche come EXIF
        import iptc; mio = iptc.valori(xmp) if iptc.di(nm) else {}
    except Exception: mio = {}
    if mio.get('date'): date = engine.parse_date(mio['date']) or date
    ex = _exif_bytes(nm, date, mio.get('description') or desc, _scan_time(nm), dpi, '; '.join(mio.get('creator') or []), mio.get('copyright') or '')
    kw = {'dpi': tuple(int(round(float(v))) for v in dpi), 'exif': ex}
    if icc: kw['icc_profile'] = icc
    tmp = dst + '.tmp'
    f = dpi_max / float(dpi[0]) if dpi_max and dpi and float(dpi[0]) > dpi_max * 1.01 else 0
    if f: kw['dpi'] = (int(dpi_max), int(dpi_max))
    if fmt == 'tiff' and bit == 16:
        g = _pixel16(nm, img)
        if g is not None:
            import film
            if f: g = _riduci16(g, f)
            if (g[..., -1] == 65535).all(): g = g[..., :-1]
            elif g.shape[2] == 2:             # grigio: fondo bianco. Un canale solo lo apre qualsiasi programma, grigio + trasparenza no (il PNG ce l'ha)
                w = g[..., 1].astype(np.float32) / 65535; g = (g[..., 0] * w + 65535 * (1 - w) + 0.5).astype(np.uint16)
            bn = g.ndim == 2 or g.shape[2] == 1
            film.write_tiff(dst, np.ascontiguousarray(g[..., 0] if bn and g.ndim == 3 else g), kw['dpi'][0], xmp=xmp.encode('utf-8'),
                            icc=colour.icc_profile('grigio') if bn else icc or colour.current_icc(), exif=ex)
            return
    piccola = lambda m: m.resize((max(1, int(round(m.width * f))), max(1, int(round(m.height * f)))), Image.LANCZOS) if f else m
    if fmt == 'jpeg':
        if img.mode == 'RGBA':                         # (4.23) stampa rettangolare: il rettangolo pieno, niente bianco
            try:
                arr = np.asarray(img); fr = engine.full_rect(cv2.cvtColor(arr[..., :3], cv2.COLOR_RGB2BGR), arr[..., 3],
                                                             float(dpi[0]) if dpi else 300.0)
                if fr is not None: img = img.crop((fr[2], fr[0], fr[3], fr[1])).convert('RGB')
            except Exception as e:
                log_line(f'esporta {nm}: rettangolo pieno non riuscito ({e}): fondo bianco')
        if img.mode in ('RGBA', 'LA'):
            bgc = Image.new(img.mode[:-1] if img.mode != 'LA' else 'L', img.size, 255)
            bgc.paste(img.convert(img.mode[:-1] if img.mode != 'LA' else 'L'), mask=img.getchannel('A')); img = bgc
        piccola(img).save(tmp, 'JPEG', quality=95, subsampling=0, xmp=xmp.encode('utf-8'), **kw)
    elif fmt == 'tiff':
        piccola(img).save(tmp, 'TIFF', compression='tiff_adobe_deflate', tiffinfo={700: xmp.encode('utf-8')}, **kw)
        try:                                               # (5.32) la data scritta e quella di scansione anche come EXIF (vedi film.tiff_metti_exif)
            import film
            with open(tmp, 'rb') as fh: b_ = fh.read()
            _write_safe(tmp, film.tiff_metti_exif(b_, ex))
        except Exception: log_line('EXIF nel TIFF: ' + traceback.format_exc()[-300:])
    elif fmt == 'jxl':
        import pillow_jxl  # noqa: F401  (registra il formato JPEG XL in Pillow)
        kw.pop('dpi', None)
        piccola(img).save(tmp, 'JXL', lossless=True, effort=5, use_container=True, xmp=xmp.encode('utf-8'), **kw)
    elif fmt == 'png':                                        # (5.32) solo quando si rimpicciolisce: senno' FOLDER copia il file com'e'
        from PIL import PngImagePlugin
        pi = PngImagePlugin.PngInfo()
        for k_, v_ in t.items(): pi.add_itxt(k_, str(v_))
        piccola(img).save(tmp, 'PNG', dpi=kw['dpi'], compress_level=6, pnginfo=pi, **({'icc_profile': icc} if icc else {}))
    os.replace(tmp, dst)


def _pixel16(nm, img):
    """(5.32) i toni a 16 bit della foto FINITA nm (img = il suo file in cut) -> L oppure RGB, con la trasparenza in coda, uint16;
    None se non si puo': allora la copia si fa dalla foto finita a 8 bit.
    Si parte dal master (com'e' uscito dallo scanner) e si rifa' lo stesso lavoro: polvere, restauro, ritocchi del pannello R.
    Comanda sempre la foto finita: dove il conto non torna con i suoi pixel (un granello rimasto, per esempio) vale lei, e se non
    torna in troppi punti il master e' di un'altra foto (rifatta, ritagliata) e non si usa."""
    if img.mode not in ('RGBA', 'LA', 'RGB', 'L'): return None
    if threading.current_thread() not in getattr(_EXTRAS, '_threads', ()):
        try: _EXTRAS.submit(int).result(180)               # il master si scrive dopo la foto: si aspetta che ci sia
        except Exception: return None
        extras_wait(nm)                                    # e che sia girato con lei
    if not os.path.exists(os.path.join(DIR_MASTER, nm + '.tif')): return None
    try:
        bn = img.mode in ('LA', 'L'); la = np.asarray(img); f8 = la[..., :1] if bn and la.ndim == 3 else la[..., None] if bn else la[..., :3]
        a = la[..., -1] if img.mode in ('RGBA', 'LA') else np.full(la.shape[:2], 255, np.uint8)
        L = _rest_load(nm)                                 # l'originale e i dati del suo restauro (senza restauro: la foto com'e')
        g = None if L is None else _rest_16(nm, rest_params(nm, L['rj']), L, L['rj'])
        if g is None or g.shape[:2] != f8.shape[:2]: return None
        g = g[..., :1] if bn else g[..., 2::-1]
        out = np.empty(f8.shape[:2] + (f8.shape[2] + 1,), np.uint16); out[..., -1] = a.astype(np.uint16) * 257; diversi = tot = 0
        for y in range(0, f8.shape[0], 512):               # a fasce: una foto grande non riempie la memoria
            v = g[y:y + 512].astype(np.int32); e = f8[y:y + 512].astype(np.int32)
            no = (np.abs(v - (e * 256 + 128)) > 1152).any(2)        # piu' di 4 livelli su 255
            out[y:y + 512, :, :-1] = np.where(no[..., None], e * 257, v)
            se = a[y:y + 512] > 250; diversi += int((no & se).sum()); tot += int(se.sum())
        if not tot or diversi > 0.02 * tot:
            log_line(f'copia a 16 bit di {nm}: il master non corrisponde piu\' alla foto finita ({100.0 * diversi / max(1, tot):.1f}% dei punti): la copia esce dalla foto finita'); return None
        return out
    except Exception:
        log_line(f'copia a 16 bit di {nm}: ' + traceback.format_exc()[-300:]); return None


def _riduci16(a, f):
    """rimpicciolisce (H,W,n + trasparenza) uint16 senza portare dentro i colori delle zone trasparenti"""
    W, H = max(1, int(round(a.shape[1] * f))), max(1, int(round(a.shape[0] * f)))
    al = a[..., -1].astype(np.float32) / 65535; al2 = cv2.resize(al, (W, H), interpolation=cv2.INTER_AREA); out = np.empty((H, W, a.shape[2]), np.uint16)
    for c in range(a.shape[2] - 1):
        out[..., c] = np.clip(cv2.resize(a[..., c].astype(np.float32) * al, (W, H), interpolation=cv2.INTER_AREA) / np.maximum(al2, 1e-4) + 0.5, 0, 65535).astype(np.uint16)
    out[..., -1] = np.clip(al2 * 65535 + 0.5, 0, 65535).astype(np.uint16)
    return out


def export_film(jpg, dst, fmt, bit=16):
    """(5.32) una copia di un fotogramma della pellicola: dal TIFF che SCN ha fatto (o dal JPG se il TIFF non c'e'). I pixel restano tutti"""
    from PIL import Image
    import film, colour, shutil
    tif = jpg[:-4] + '.tif'; tmp = dst + '.tmp'
    if fmt == 'jpeg' or not os.path.exists(tif): 
        if fmt == 'jpeg': shutil.copyfile(jpg, tmp); os.replace(tmp, dst); return
        a = cv2.imdecode(np.fromfile(jpg, np.uint8), cv2.IMREAD_ANYCOLOR); icc = colour.read_icc(jpg); dpi = 300
    else:
        if fmt == 'tiff' and bit == 16: shutil.copyfile(tif, tmp); os.replace(tmp, dst); return
        a = cv2.imdecode(np.fromfile(tif, np.uint8), cv2.IMREAD_UNCHANGED); icc = colour.read_icc(tif); dpi = film.tiff_dpi(tif) or 300
    if a is None: raise RuntimeError('film copy: unreadable ' + os.path.basename(tif))
    a = film.otto(a); a = a if a.ndim == 2 else np.ascontiguousarray(a[..., 2::-1])
    import iptc; xmp = (iptc.leggi_file(jpg) or iptc.leggi_file(tif)).encode('utf-8')      # (5.33) i metadati seguono la copia
    if fmt == 'tiff': film.write_tiff(dst, a, dpi, icc=icc, xmp=xmp or None); return
    kw = {'icc_profile': icc} if icc else {}
    if fmt == 'jxl':
        import pillow_jxl  # noqa: F401
        Image.fromarray(a).save(tmp, 'JXL', lossless=True, effort=5, use_container=True, **({'xmp': xmp} if xmp else {}), **kw)
    else:
        from PIL import PngImagePlugin
        pi = PngImagePlugin.PngInfo()
        if xmp: pi.add_itxt('XML:com.adobe.xmp', xmp.decode('utf-8'))
        Image.fromarray(a).save(tmp, 'PNG', dpi=(dpi, dpi), compress_level=6, pnginfo=pi, **kw)
    os.replace(tmp, dst)


EXPORT_EXT = {'tiff': '.tif', 'jpeg': '.jpg', 'jxl': '.jxl'}


def jxl_available():
    try:
        import pillow_jxl  # noqa: F401
        return True
    except Exception:
        return False


def sync_exports(rows, is_busy=lambda: False):
    """SCANSIONI\\esportate: le foto (fronte + retro) nel formato scelto, con il nome dal retro come in
    pronte_con_nomi e i metadati dentro (in JPEG/TIFF/JXL la data scritta diventa la 'data di scatto' che leggono
    Windows, Google Foto e Foto di Apple). Le copie si rifanno quando la foto o il suo nome cambiano; con PNG
    (il formato di SCN) non si fa nessuna copia. -> quante copie scritte"""
    fmt = EXPORT.get('formato', 'png')
    if fmt not in EXPORT_EXT: return 0
    import copie
    if copie.leggi()['attivo']: return 0                    # (5.32) le fa FOLDER, coi nomi e nella cartella scelti
    ext = EXPORT_EXT[fmt]
    if fmt == 'jxl':
        try:
            import pillow_jxl  # noqa: F401
        except Exception as e:
            if not EXPORT.get('_jxl_warned'): log_line(f'JPEG XL non disponibile ({e}): copie non fatte'); EXPORT['_jxl_warned'] = True
            return 0
    want = {}
    for back, front, lab in rows:
        pairs = ((back, f'{lab}'),) if (lab and lab.startswith('CS_') and LY.named_label('back2') in lab) else \
                ((front, f'{front} - {lab}' if lab else front), (back, f'{front or back}{LY.named_label("back")}{lab}' if lab else (back or '')))   # (5.03)
        for src, dst in pairs:
            if src and dst and dst.lower() not in {v.lower() for v in want.values()}: want[src] = dst
    for f in sorted(os.listdir(DIR_PRONTE)):                       # foto senza retro letto: anche loro, col loro nome
        if re.fullmatch(r'CS_\d{4}\.png', f) and f[:-4] not in want: want[f[:-4]] = f[:-4]
    os.makedirs(DIR_EXPORT, exist_ok=True)
    man_p = LY.path(OUT, 'export_index')   # (5.03) en: .scn/export_index.json
    try:
        with open(man_p, encoding='utf-8') as fh: man = json.load(fh)
    except Exception:
        man = {}
    n = 0
    tgt = {(v + ext).lower() for v in want.values()}           # (5.02) i nomi che servono adesso: quelli non si spostano ne' cancellano
    for src, dst in sorted(want.items()):
        if is_busy(): break
        sp = os.path.join(DIR_PRONTE, src + '.png')
        if not os.path.exists(sp): continue
        dp = os.path.join(DIR_EXPORT, dst + ext)
        bk = ''
        if re.fullmatch(r'CS_\d{4}', src):                      # il fronte prende data e testo dal suo retro
            for suf in LY.back_suffixes():   # (5.03)
                q = os.path.join(DIR_PRONTE, src + suf + '.png')
                if os.path.exists(q): bk = f'{os.path.getmtime(q):.0f}'; break
        import iptc; im_ = iptc.impronta(src)
        key = f'{os.path.getmtime(sp):.0f}|{bk}|{fmt}' + (f'|i{im_}' if im_ else '')
        old = man.get(src) or {}
        if old.get('file') == dst + ext and old.get('key') == key and os.path.exists(dp): continue
        op = os.path.join(DIR_EXPORT, old.get('file') or '')
        if old.get('file') and old.get('key') == key and os.path.isfile(op) and not os.path.exists(dp) and old['file'].lower() not in tgt:
            try:                                   # (5.02) cambia solo il nome (es. 'forse' -> 'maybe'): si rinomina, niente copia nuova
                os.replace(op, dp); man[src] = {'file': dst + ext, 'key': key}; n += 1; continue
            except OSError:
                pass
        try:
            export_file(sp, dp, fmt)
            if old.get('file') and old['file'] != dst + ext and old['file'].lower() not in tgt:   # (5.02) non la copia nuova di un'altra foto
                try: os.remove(os.path.join(DIR_EXPORT, old['file']))      # la copia col nome vecchio
                except OSError: pass
            man[src] = {'file': dst + ext, 'key': key}; n += 1
        except Exception:
            log_line(f'copia {fmt} di {src}: ' + traceback.format_exc()[-300:])
    try:
        with open(man_p + '.tmp', 'w', encoding='utf-8') as fh: json.dump(man, fh, ensure_ascii=False)
        os.replace(man_p + '.tmp', man_p)
    except Exception:
        pass
    if n:
        log_line(f'{LY.DIRS["export"]}: {n} copie {fmt.upper()} in {LY.display_path("export")}')   # (5.03)
        copie.SCRITTE({fmt: n}, LY.display_path('export'))        # (5.33) e lo dice anche la riga di stato
    return n


CATALOGO = LY.path(OUT, 'catalog')   # (5.03)


def _norm(x):
    import re
    return re.sub(r'[^a-z0-9]', '', str(x).lower())


PHOTO_BRANDS = ('ferrania', 'agfa', 'kodak', 'leonar', 'gevaert', 'tensi', 'ilford', 'mimosa', 'cappelli', 'bromostampa',
                'velox', 'lupex', 'orwo', 'fotoplast', 'luminos', 'satrap', 'guilleminot', 'lumiere', 'kentmere', 'tura')


def _year(s):
    import re
    m = re.findall(r'(?<!\d)(1[89]\d\d|20\d\d)(?!\d)', str(s))
    if m: return int(m[-1])
    m = re.search(r'(?<!\d)\d{1,2}[./-]\d{1,2}[./-](\d{2})(?!\d)', str(s))
    return 1900 + int(m.group(1)) if m else None


def _plausible_date(s, fd):
    """una data letta sul retro e' credibile? (anni 2014 o 2030 su una foto d'epoca sono letture sbagliate)"""
    y = _year(s)
    if y is None: return True
    if y < 1840 or y > 2005: return False
    era = (fd or {}).get('era')
    if era and not (era[0] - 25 <= y <= era[1] + 25): return False
    return True


def where_when(fd, bd):
    """Luogo e data migliori di una foto, mettendo insieme fronte (Qwen) e retro, con quanto sono sicuri.
    -> (luogo, come, data, come)"""
    fd = fd or {}; bd = bd or {}
    brands = {_norm(p) for p in (bd.get('paper') or [])} | set(PHOTO_BRANDS)
    back_places = [p for p in (_dp(bd).get('places') or []) if _norm(p) not in brands and len(_norm(p)) >= 3]
    fpl = fd.get('places') or []
    fw = [p['name'] for p in fpl if p.get('how') == 'scritto']
    fr = [p for p in fpl if p.get('how') == 'riconosciuto']
    def same(a, b):
        na, nb = _norm(a), _norm(b)
        return len(na) >= 3 and len(nb) >= 3 and (na in nb or nb in na)
    place, how = '', ''
    conf = [bp for bp in back_places if any(same(p['name'], bp) for p in fr)] + \
           [bp for bp in back_places if any(same(w, bp) for w in fw)]
    match = [bp for bp in back_places if fd.get('back_match') and same(fd['back_match'], bp)]
    # (5.01) i valori di "come" vanno nel catalogo: in inglese (chi li controlla accetta anche i vecchi italiani)
    if conf: place, how = conf[0], 'confirmed (back + photo)'
    elif fw: place, how = fw[0], 'written on the photo'
    elif match: place, how = match[0], 'written on the back, consistent with the photo'
    elif back_places: place, how = ', '.join(back_places[:2]), 'written on the back'
    elif fr: place, how = fr[0]['name'], f"probable ({fr[0].get('what') or 'recognised'})"
    date, dhow = '', ''
    bdates = [d for d in (bd.get('dates') or []) if _plausible_date(d, fd)]
    fdates = [d for d in (fd.get('dates') or []) if _plausible_date(d, fd)]
    if bdates: date, dhow = str(bdates[0]), 'written on the back'
    elif fdates: date, dhow = str(fdates[0]), 'written on the photo'
    elif fd.get('era'): date, dhow = era_text(fd['era']), 'estimated from the photo'
    return place, how, date, dhow


def label_full(fd, bd):
    """Nome leggibile: data o epoca, luogo ("maybe Venezia" se solo riconosciuto), poi studio/nomi/scritta del retro."""
    import re
    place, how, date, dhow = where_when(fd, bd)
    parts = []
    if date: parts.append(date.replace('/', '-'))
    if place: parts.append(('maybe ' if how.startswith(('probable', 'probabile')) else '') + place)   # (5.02) 'maybe' (era 'forse'): nomi in inglese
    if bd:
        have = _norm(' '.join(parts))
        others = {_norm(p) for p in (_dp(bd).get('places') or [])} if place else set()
        for x in _label(bd).split(' · '):
            if not x or not _norm(x) or _norm(x) in have or (_norm(x).isdigit() and date): continue
            if _norm(x) in others: continue          # un luogo l'abbiamo gia' scelto: gli altri del retro (tipografia, mittente) no
            if _norm(x) in {_norm(b) for b in PHOTO_BRANDS} or not _plausible_date(x, fd) and _year(x): continue
            parts.append(x); have += _norm(x)
    if len(parts) < 2 and fd and fd.get('setting'): parts.append(fd['setting'])
    lab = ' · '.join(dict.fromkeys(p.strip() for p in parts if p and p.strip()))
    lab = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', lab)
    lab = re.sub(r'\s+', ' ', lab).strip(' .·')
    return lab[:80].rstrip(' .·')


def png_texts(path):
    """(5.0) i testi dentro un PNG, come Image.text di Pillow, ma leggendo solo i pezzi di testo: Image.text decodifica
    tutta la foto (0,2-1 s per file grosso) per cercare testi anche dopo l'immagine. Se il file non torna: come prima."""
    import struct, zlib
    try:
        out = {}
        with open(path, 'rb') as fh:
            if fh.read(8) != b'\x89PNG\r\n\x1a\n': raise ValueError('not png')
            while True:
                h = fh.read(8)
                if len(h) < 8: raise ValueError('truncated')
                ln, cid = struct.unpack('>I4s', h)
                if cid == b'IEND': break
                if cid not in (b'tEXt', b'zTXt', b'iTXt'):
                    fh.seek(ln + 4, 1); continue
                s = fh.read(ln); fh.seek(4, 1)
                if len(s) < ln: raise ValueError('truncated')
                if cid == b'tEXt':
                    k, v = s.split(b'\0', 1) if b'\0' in s else (s, b'')
                    if k: out[k.decode('latin-1', 'strict')] = v.decode('latin-1', 'replace')
                elif cid == b'zTXt':
                    k, v = s.split(b'\0', 1) if b'\0' in s else (s, b'')
                    if v[:1] not in (b'\0', b''): raise ValueError('zTXt')      # Pillow si rifiuta: si lascia decidere a lui
                    try: v = zlib.decompress(v[1:])
                    except zlib.error: v = b''
                    if k: out[k.decode('latin-1', 'strict')] = v.decode('latin-1', 'replace')
                else:
                    if b'\0' not in s: continue
                    k, r = s.split(b'\0', 1)
                    if len(r) < 2: continue
                    cf, cm, r = r[0], r[1], r[2:]
                    if r.count(b'\0') < 2: continue
                    lang, tk, v = r.split(b'\0', 2)
                    if cf:
                        if cm != 0: continue
                        try: v = zlib.decompress(v)
                        except zlib.error: continue
                    try: k_, _, _, v_ = k.decode('latin-1', 'strict'), lang.decode('utf-8', 'strict'), tk.decode('utf-8', 'strict'), v.decode('utf-8', 'strict')
                    except UnicodeError: continue
                    out[k_] = v_
        return out
    except Exception:
        from PIL import Image
        with Image.open(path) as im: return dict(getattr(im, 'text', None) or {})


def _png_scn(path, full=False):
    from PIL import Image
    try:
        with Image.open(path) as im:
            s = im.info.get('SCN')
        if s is None and full: s = png_texts(path).get('SCN')       # (5.0) senza decodificare la foto
        return json.loads(s or '{}')
    except Exception:
        return {}


_REBUILD_LOCK = threading.RLock()


def rebuild_catalog():
    """(3.73) un catalogo alla volta: piu' rifacimenti insieme (avvio, abbinamenti, rifai scontorno) si pestavano i piedi sul
    file provvisorio ("file utilizzato da un altro processo" nel log) e uno dei due restava a meta'."""
    with _REBUILD_LOCK:
        return _rebuild_catalog()


def _rebuild_catalog():
    """Cataloghi (si aprono con Excel), rifatti dai testi DENTRO i file, cosi' restano giusti anche dopo
    un abbinamento corretto a mano o un file rinominato:
      catalogo.csv        una riga per foto: luogo, data/epoca, scena, parole chiave, testo del retro
      catalogo_retro.csv  il dettaglio dei retro (come prima)"""
    rows = []; links = []; backs = {}; nomi = nomi_load()
    registro_append(None)                                # righe rimaste in attesa (registro aperto in Excel)
    try:
        for f in sorted(os.listdir(DIR_PRONTE)):
            if not (f.endswith('.png') and LY.is_back(f)) or f.endswith('.tmp.png'): continue   # (5.03)
            d = _png_scn(os.path.join(DIR_PRONTE, f), full=True)
            if not d: continue
            nm = f[:-4]; dp = _dp(d)
            fr = LY.front_of(nm) if LY.has_front(nm) else ''   # (5.03)
            if fr and (fr not in backs or LY.is_to_check(backs[fr][0])): backs.setdefault(fr + '#', []).extend([backs[fr]] if fr in backs else []); backs[fr] = (nm, d)
            elif fr: backs.setdefault(fr + '#', []).append((nm, d))
            else: links.append((nm, '', _label(d)))
            rows.append([nm, LY.front_of(nm) if not LY.is_orphan_back(nm) else '', 'yes' if LY.is_to_check(nm) else '',   # (5.03)
                         ' | '.join(d.get('studio') or []), ', '.join(d.get('paper') or []), ', '.join(d.get('dates') or []),
                         'yes' if d.get('handwriting') else '', d.get('text') or '',
                         (dp.get('text') or '').replace('\n', ' / '), ', '.join(dp.get('names') or []), ', '.join(dp.get('places') or []),
                         dp.get('lang') or '', dp.get('model') or ''])
        tmp = CATALOGO_RETRO + '.tmp'
        with open(tmp, 'w', newline='', encoding='utf-8-sig') as fh:
            w = csv.writer(fh, delimiter=';')
            w.writerow(['file', 'front', 'to check', 'studio / place', 'paper', 'dates', 'handwriting', 'all printed text (OCR)',
                        'transcription (deep reading)', 'names', 'places', 'language', 'model'])
            w.writerows(rows)
        os.replace(tmp, CATALOGO_RETRO)
    except PermissionError:                         # (4.17) aperto in Excel: si aggiorna da solo la prossima volta
        log_line('catalogo retro: ' + os.path.basename(CATALOGO_RETRO) + ' e\' aperto in un altro programma (Excel?): lo aggiorno la prossima volta')
        try: os.remove(tmp)
        except Exception: pass
    except Exception:
        log_line('catalogo retro: ' + traceback.format_exc()[-400:])
    try:
        frows = []
        for f in _front_files():
            nm = f[:-4]
            fd = (_png_scn(os.path.join(DIR_PRONTE, f)) or {}).get('fdeep') or {}
            bnm, bd = backs.get(nm, ('', {}))
            place, how, date, dhow = where_when(fd, bd)
            lab = nomi.get(nm) or (label_full(fd, bd) if (fd or bd) else '')      # (5.32) il nome scritto a mano vince
            links.append((bnm, nm, lab))
            for xnm, xd in backs.get(nm + '#', []):            # un secondo retro per lo stesso fronte (da verificare)
                links.append((xnm, '', f'{nm}{LY.named_label("back2")}' + (label_full(fd, xd) or 'to check')))   # (5.03)   # (5.02) inglese
            other = [p['name'] + ('' if p.get('how') == 'scritto' else f" ({p.get('what') or 'recognised'}, {p.get('conf')}%)")   # (5.01) testo del catalogo
                     for p in fd.get('places') or []]
            frows.append([nm, bnm, place, how, date, dhow, era_text(fd.get('era')) if fd.get('era') else '',
                          fd.get('scene') or '', fd.get('setting') or '', fd.get('people', '') if fd else '',
                          ', '.join(fd.get('keywords') or []), (fd.get('written') or '').replace('\n', ' / '),
                          '; '.join(other), (_dp(bd).get('text') or '').replace('\n', ' / '),
                          fd.get('model') or '', fd.get('kind') or '', fd.get('occasion') or '', fd.get('people_desc') or '',
                          (fd.get('area') or '') + (f" ({fd['area_clues']})" if fd.get('area') and fd.get('area_clues') else ''),
                          _ages(fd), fd.get('place_clues') or ''])      # (5.02) eta' con le parole in inglese
        tmp = CATALOGO + '.tmp'
        with open(tmp, 'w', newline='', encoding='utf-8-sig') as fh:
            w = csv.writer(fh, delimiter=';')
            w.writerow(['file', 'back', 'place', 'place: how sure', 'date / period', 'date: how', 'period (from the picture)',
                        'scene', 'setting', 'people', 'keywords', 'text on the picture', 'places seen on the picture',
                        'back transcription', 'model', 'kind of photo', 'occasion', 'who is in the picture', 'area (from the picture)',
                        'apparent ages', 'clues for the place'])
            w.writerows(frows)
        os.replace(tmp, CATALOGO)
    except PermissionError:                         # (4.17) aperto in Excel: si aggiorna da solo la prossima volta
        log_line('catalogo: ' + os.path.basename(CATALOGO) + ' e\' aperto in un altro programma (Excel?): lo aggiorno la prossima volta')
        try: os.remove(tmp)
        except Exception: pass
    except Exception:
        log_line('catalogo: ' + traceback.format_exc()[-400:])
    update_named_links(links, nomi)
    if _SYNC_LOCK.acquire(blocking=False):          # metadati e copie: un giro alla volta, in background
        try:
            sync_metadata()
            sync_exports(links)
            import copie; copie.sveglia()                    # (5.32) le copie coi nomi e le cartelle scelte (FOLDER)
        except Exception:
            log_line('metadati/copie: ' + traceback.format_exc()[-300:])
        finally:
            _SYNC_LOCK.release()


def _back_files():
    return [f for f in sorted(os.listdir(DIR_PRONTE))
            if f.endswith('.png') and LY.is_back(f) and not f.endswith('.tmp.png')]   # (5.03)


def _read_back_png(p):
    from PIL import Image
    with Image.open(p) as im:
        meta = dict(getattr(im, 'text', None) or {}); im.load(); dpi = im.info.get('dpi', (400, 400)); mode = im.mode
        arr = np.array(im)
    if mode == 'RGBA': g, a = cv2.cvtColor(arr[..., :3], cv2.COLOR_RGB2BGR), arr[..., 3]
    elif mode == 'LA': g, a = cv2.cvtColor(arr[..., 0], cv2.COLOR_GRAY2BGR), arr[..., 1]
    elif mode == 'RGB': g, a = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR), None
    elif mode == 'L': g, a = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR), None
    else: return None
    return g, a, dpi, meta


def _write_back_meta(p, dpi, desc, scn):
    with FILE_LOCK:
        _write_back_meta_(p, dpi, desc, scn)


def _write_back_meta_(p, dpi, desc, scn, xmp=None):
    from PIL import Image, PngImagePlugin
    info = PngImagePlugin.PngInfo()
    if desc: info.add_itxt('Description', desc)
    info.add_itxt('SCN', json.dumps(scn, ensure_ascii=False))
    nm = os.path.splitext(os.path.basename(p))[0]
    try:
        import iptc
        info.add_itxt('XML:com.adobe.xmp', iptc.finale(nm, xmp or engine.xmp_from_scn(scn, desc or '', nm, digitized=_scan_time(nm)), iptc.leggi_file(p)))
    except Exception: pass
    with Image.open(p) as im:
        im.load()
        icc = im.info.get('icc_profile')              # il profilo colore resta (prima si perdeva a ogni riscrittura)
        kw = {'icc_profile': icc} if icc else {}
        upath.scrivi(p, lambda t: im.save(t, 'PNG', dpi=tuple(int(round(float(v))) for v in dpi), compress_level=6, pnginfo=info, **kw))


# ----------------------------------------------------------------------------- fronti: luoghi, epoca, scena (Qwen)
MODEL_RANK = {'Qwen3.5 4B': 1, 'Qwen3.5 9B': 2}

def _better_model(stored, current):
    """rileggo solo se il modello di adesso e' migliore (o di un altro tipo): passare da 9B a 4B non deve rifare tutto in peggio"""
    if not stored: return True
    if stored == current: return False
    rs, rc = MODEL_RANK.get(stored), MODEL_RANK.get(current)
    if rs and rc: return rc > rs
    return True


def era_text(era, short=False):
    """[1950, 1960] -> "1950s"; [1945, 1965] -> "c. 1945-1965" (stima dall'aspetto della foto). (5.02) in inglese: finisce
    nel catalogo, nelle parole chiave e nei nomi dei file (prima "anni 50": chi lo rilegge accetta tutti e due)"""
    if not era: return ''
    a, b = int(era[0]), int(era[1])
    if b == a + 10 and a % 10 == 0: b = a + 9                 # 1950-1960 = anni 50
    if a // 10 == b // 10:
        dec = a // 10 * 10
        return f'{dec}s'
    return f'c. {a}-{b}'


WHO_EN = {'uomo': 'man', 'donna': 'woman', 'ragazzo': 'boy', 'ragazza': 'girl', 'bambino': 'little boy', 'bambina': 'little girl',
          'neonato': 'baby boy', 'neonata': 'baby girl', 'persona': 'person'}     # (5.02) le parole fisse di deep._persons


def ages_text(persons, people=0):
    """(5.02) 'woman 30-40 years (sinistra), man 35-45 years and 8 more people': le eta' apparenti con le parole di SCN in
    inglese (la posizione e' testo del modello e resta com'e'). Le letture vecchie hanno in 'ages' la frase italiana: si
    rifa' da 'persons', che c'e' sempre quando c'e' 'ages'."""
    out = []
    for p in persons or []:
        try: a, b = int(p['age'][0]), int(p['age'][1])
        except Exception: continue
        e = 'a few months' if b == 0 else (f'{a}-{b} years' if a != b else ('1 year' if a == 1 else f'{a} years'))
        w = str(p.get('who') or '').strip()
        out.append(f"{WHO_EN.get(w.lower(), w) or 'person'} {e}" + (f" ({p['pos']})" if p.get('pos') else ''))
    if not out: return ''
    t = ', '.join(out); rest = (people or 0) - len(out)
    if rest == 1: t += ' and 1 more person'
    elif rest > 1: t += f' and {rest} more people'
    return t


def _ages(fd):
    return ages_text(fd.get('persons'), fd.get('people') or 0) if fd.get('persons') else (fd.get('ages') or '')


def front_description(fd):
    """testo leggibile per Windows/Lightroom (Descrizione) dalla descrizione del fronte. (5.02) Le etichette di SCN in
    inglese ("Place:", "Date:"...); quello che il modello ha letto o scritto (scena, luoghi, scritte) resta com'e'."""
    if not fd: return ''
    parts = [fd.get('scene') or '']
    pl = [p['name'] + ('' if p.get('how') == 'scritto' else ' (probable)') for p in fd.get('places') or []]
    if pl: parts.append('Place: ' + ', '.join(pl))
    elif fd.get('area'): parts.append('Area: ' + fd['area'] + ' (probable' + (f": {fd['area_clues']}" if fd.get('area_clues') else '') + ')')
    if fd.get('dates'): parts.append('Date: ' + ', '.join(fd['dates']))
    elif fd.get('era'): parts.append('Estimated period: ' + era_text(fd['era']) + (f" ({fd['era_clues']})" if fd.get('era_clues') else ''))
    if fd.get('people_desc'): parts.append('People: ' + fd['people_desc'])
    if _ages(fd): parts.append('Apparent ages: ' + _ages(fd))
    if fd.get('occasion'): parts.append('Occasion: ' + fd['occasion'])
    if fd.get('written'): parts.append('Written on the photo: ' + fd['written'].replace('\n', ' / '))
    return ' · '.join(p for p in parts if p)


def _back_places(front):
    """luoghi letti sul retro di questo fronte (per il controllo incrociato)"""
    for suf in LY.back_suffixes():   # (5.03)
        p = os.path.join(DIR_PRONTE, front + suf + '.png')
        if os.path.exists(p):
            return list(_dp(_png_scn(p, full=True)).get('places') or [])
    return []


def _front_files():
    import re
    return [f for f in sorted(os.listdir(DIR_PRONTE)) if re.fullmatch(r'CS_\d{4}\.png', f)]


_CHECKED = {}                      # file -> (mtime, chiave) gia' a posto: il controllo periodico non riapre 600 PNG

def front_note(name, fd=None):
    """riga breve per la scheda nell'app: luogo · data/epoca · scena"""
    if fd is None: fd = (_png_scn(os.path.join(DIR_PRONTE, name + '.png')) or {}).get('fdeep') or {}
    if not fd: return ''
    bd = {}
    for suf in LY.back_suffixes():   # (5.03)
        p = os.path.join(DIR_PRONTE, name + suf + '.png')
        if os.path.exists(p): bd = _png_scn(p, full=True); break
    place, how, date, dhow = where_when(fd, bd)
    parts = []
    if place: parts.append(('maybe ' if how.startswith(('probable', 'probabile')) else '') + place)   # (5.01)
    elif fd.get('area'): parts.append('area: ' + fd['area'])
    if date: parts.append(re.sub(r"^anni (\d\d)$", lambda m: '19' + m.group(1) + 's', re.sub(r"^anni (\d{4})$", r"\1s", date)))     # (4.76) scheda in inglese
    if fd.get('scene'): parts.append(fd['scene'])
    if fd.get('persons'):
        wh = lambda p: WHO_EN.get(str(p.get('who') or '').lower(), p.get('who')) or 'person'      # (5.02) uomo -> man
        ag = ', '.join(f"{wh(p)} {p['age'][0]}-{p['age'][1]}" if p['age'][0] != p['age'][1] else
                       f"{wh(p)} {p['age'][0]}" for p in fd['persons'][:6] if p.get('age'))
        if ag: parts.append('age ' + ag + (' ...' if len(fd['persons']) > 6 else ''))
    return ' · '.join(parts)


def _newest_first(files):
    """le foto appena scansionate per prime: chi ha appena scansionato vede subito la sua analisi, l'archivio viene dopo"""
    def mt(f):
        try: return os.path.getmtime(os.path.join(DIR_PRONTE, f))
        except OSError: return 0
    return sorted(files, key=mt, reverse=True)


def _known_old(p, mt, budget):
    """file gia' visto e letto da un modello/versione piu' vecchi: si salta senza riaprirlo, a meno che la rilettura
    dell'archivio sia stata chiesta e in questo giro ce ne sia ancora da fare (budget)."""
    return _OLD.get(p) == mt and not (BACKFILL['rileggi'] and budget[0] > 0)


def _save_front(p, f, d, nd, dpi):
    """scrive nel PNG la descrizione del fronte (descrizione leggibile, parole chiave, dati per il catalogo)"""
    d['side'] = 'front'; d['fdeep'] = nd
    desc = front_description(nd)
    kws = [x['name'] for x in nd.get('places') or []] + (nd.get('dates') or []) \
          + ([era_text(nd['era'])] if nd.get('era') and not nd.get('dates') else []) + ([nd['setting']] if nd.get('setting') else []) \
          + [nd[k] for k in ('occasion', 'kind', 'area') if nd.get(k)] + (nd.get('keywords') or [])
    with FILE_LOCK:
        if not os.path.exists(p): return False
        _write_back_meta_(p, dpi, desc, d, front_xmp(f[:-4], d, desc))
    return True


def front_backfill(is_busy=lambda: False, on_done=None, budget=None):
    """Descrive i fronti (luoghi, epoca, scena) con Qwen, in background. -> quanti fatti"""
    try:
        import deep
    except Exception:
        return 0
    if not deep.ready() or deep.STATE['level'] in deep.OCR_ONLY or not AI_AUTO['on']: return 0
    budget = budget if budget is not None else [REDO_PER_GIRO]
    done = 0
    for f in _newest_first(_front_files()):
        if not deep.ready(): break
        p = os.path.join(DIR_PRONTE, f)
        key = (deep.STATE['model'], deep.FRONT_VERSION)
        try:
            mt = os.path.getmtime(p)
            if _CHECKED.get(p) == (mt, key) or _known_old(p, mt, budget): continue
            r = _read_back_png(p)
            if not r: continue
            g, a, dpi, meta = r
            d = json.loads(meta.get('SCN') or '{}') if meta.get('SCN') else {}
            fd = d.get('fdeep') or {}
            bp = _back_places(f[:-4])
            vecchia = bool(fd) and (int(fd.get('v') or 0) < deep.FRONT_VERSION or _better_model(fd.get('model'), deep.STATE['model']))
            same_hint = sorted(fd.get('hint') or []) == sorted(bp)
            if fd and not vecchia and same_hint:
                _OLD.pop(p, None); _CHECKED[p] = (mt, key); continue
            if fd and vecchia and same_hint and not (BACKFILL['rileggi'] and budget[0] > 0):
                # descritta da un modello piu' debole / con le domande vecchie: si rifa' solo su richiesta
                _OLD[p] = mt; continue
            if _DEEP_FAIL.get(p, 0) >= 2:
                _CHECKED[p] = (mt, key); continue
            while is_busy(): time.sleep(5)
            nd = deep.describe_front(g, a, bp)
            if not nd:
                if deep.ready(): _deep_failed(p, f)
                continue
            if fd and vecchia and same_hint: budget[0] -= 1
            _OLD.pop(p, None); _DEEP_FAIL.pop(p, None)
            if BACKFILL['rileggi']: BACKFILL['vecchie'] = len(_OLD)
            if not _save_front(p, f, d, nd, dpi): continue
            _CHECKED[p] = (os.path.getmtime(p), key)
            done += 1
            if on_done:
                try: on_done(f[:-4], nd)
                except Exception: pass
            if done % 10 == 0: rebuild_catalog()
        except Exception: _lettura_ko('descrizione fronte', f, p)
    if done:
        log_line(f'fronti descritti in background: {done}')
    return done


# RILETTURA DELL'ARCHIVIO SOLO SU RICHIESTA (10/11/2026). Le foto nuove (mai analizzate) si leggono subito, da sole.
# Quelle gia' lette da un modello piu' debole o con una versione vecchia delle domande NON si rifanno piu' da sole:
# passando al 27B ripartiva tutto l'archivio e la scheda video restava occupata per ore senza che nessuno l'avesse
# chiesto. Ora si contano ('vecchie') e si rifanno quando l'utente preme RE-READ nell'app ('rileggi').
QUALITY = {'bit16': False, 'passate': 1, 'polvere': False, 'restauro': False, 'taglio': 'on', 'svg': False}   # (3.54) MODE > prints > qualita'; (5.03) svg = salva anche il contorno vettoriale
DIR_MASTER = LY.path(OUT, 'master16')   # (5.03)        # TIFF a 16 bit per canale (con trasparenza), copia d'archivio
DIR_REST = LY.path(OUT, 'restored_old')         # (3.54-3.59) copie restaurate a parte; dalla 3.60 la foto pulita va in pronte
DIR_ORIG = LY.path(OUT, 'unrestored')          # (3.60) con DUST/RESTORE accesi: la foto com'era prima del restauro
DIR_PROVE = LY.path(OUT, 'cut_tests')   # (3.64) prove di scontorno rifatte dalle grezze: l'archivio non si tocca


def recut_test(name, dpi=None):
    """(3.64) PROVA: rifa' lo scontorno di una scansione gia' fatta partendo dalla sua grezza, con il motore di adesso, e
    salva il risultato in SCANSIONI\\prove_scontorno. Pronte, originali, registro: niente di tutto questo viene toccato.
    -> dict con quello che il motore ha riconosciuto (taglio, bordo, esito) e i tempi."""
    p = os.path.join(DIR_GREZZE, LY.raw_name(name))   # (5.03)
    if not os.path.exists(p): return {'ok': False, 'error': 'raw scan not found: ' + name}   # (5.01) testi in inglese
    raw = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
    if raw is None: return {'ok': False, 'error': 'raw scan unreadable'}
    if not dpi:
        dpi = 600.0
        try:
            # i dpi veri della scansione stanno nel registro (data;nome;lato;dpi;...): le prime erano a 400
            base = LY.front_of(name); lato = 'retro' if LY.get('back') in name else 'fronte'   # (5.03) lato: token interno
            with open(REGISTRO, encoding='utf-8-sig') as fh:
                for row in csv.reader(fh, delimiter=';'):
                    if len(row) > 3 and row[1] == base and row[2] == lato: dpi = float(row[3])
        except Exception: pass
    dpi = float(dpi); s = dpi / 100.0
    small = cv2.resize(raw, None, fx=1.0 / s, fy=1.0 / s, interpolation=cv2.INTER_AREA)
    found, bg, con = engine.find_prints(small, 100)
    if not found: return {'ok': False, 'error': 'no print found in the raw scan'}   # (5.01)
    r = max(found, key=lambda z: z[0][1][0] * z[0][1][1])[0]
    prior = ((r[0][0] * s, r[0][1] * s), (r[1][0] * s, r[1][1] * s), r[2])
    t = time.time()
    g, a, ang = engine.straighten_and_cut(raw, dpi, prior, bg, con)
    dt = time.time() - t
    v = dict(engine.LAST_CUT.get('vettore') or {})
    os.makedirs(DIR_PROVE, exist_ok=True)
    out = os.path.join(DIR_PROVE, name + '.png')
    engine.save_png(out, g, a, dpi)
    info = {k: (list(x) if isinstance(x, tuple) else x) for k, x in v.items() if k in ('taglio', 'bordo', 'esito', 'misurati', 'sposta', 'angoli ritrovati', 'bolla')}
    bl_ = info.get('bolla')
    bl_ = f" · in bolla {bl_:+.2f} gradi" if isinstance(bl_, float) else (f" · {bl_}" if bl_ else '')
    log_line(f"prova scontorno {name}: {dt:.1f} s · {info.get('taglio', '-')} · {info.get('bordo', '-')} · {info.get('esito', '-')}{bl_}")
    return {'ok': True, 'name': name, 'dpi': dpi, 'secondi': round(dt, 1), 'larghezza': int(g.shape[1]), 'altezza': int(g.shape[0]),
            'file': out, 'taglio': info}


# ------------------------------------------------------------------ (3.72) RIFAI SCONTORNO · PDF
DIR_PRIMA = LY.path(OUT, 'before_recut')   # (5.03)   # i file com'erano prima di rifare lo scontorno: non si cancella niente
RECUT_LOCK = threading.Lock()
TIPI_FILE = LY.path(OUT, 'cut_types')   # (5.03)        # (3.74) il tipo di ogni originale: quello riconosciuto e quello scelto a mano
_TIPI_LOCK = threading.Lock()


def tipi_load():
    try:
        with open(TIPI_FILE, encoding='utf-8') as fh: d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception: return {}


def tipi_set(name, tp):
    """ricorda il tipo di una scansione. Se il tipo era stato scelto a mano la scelta resta scritta ('chiesto'): un RECUT
    fatto piu' avanti, anche con un motore nuovo, la rispetta finche' non scegli AUTO."""
    if not tp or not tp.get('codice'): return
    with _TIPI_LOCK:
        try: d = upath.leggi_dati(TIPI_FILE)
        except OSError: return log_line('tipi: ' + traceback.format_exc()[-200:])
        e = {'tipo': tp['codice'], 'dettaglio': tp.get('dettaglio', '')}
        if tp.get('forzato') and tp.get('chiesto'): e['chiesto'] = tp['chiesto']; e['riuscito'] = bool(tp.get('riuscito'))
        d[name] = e
        try:
            upath.scrivi_dati(TIPI_FILE, d, sort_keys=True)
        except Exception: log_line('tipi: ' + traceback.format_exc()[-200:])


TAGLI_FILE = LY.path(OUT, 'cut_settings')   # (5.03)      # (4.24) le regolazioni del laboratorio di scontorno, foto per foto
_TAGLI_LOCK = threading.Lock()


def tagli_load():
    try:
        with open(TAGLI_FILE, encoding='utf-8') as fh: d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception: return {}


def tagli_set(name, tune):
    """salva (o toglie, se sono quelle di serie) le regolazioni di una foto"""
    with _TAGLI_LOCK:
        try: d = upath.leggi_dati(TAGLI_FILE)
        except OSError: return log_line('tagli: ' + traceback.format_exc()[-200:])
        if tune is None or engine.tune_is_default(tune): d.pop(name, None)
        else: d[name] = engine.tune_clean(tune)
        try:
            upath.scrivi_dati(TAGLI_FILE, d, sort_keys=True)
        except Exception: log_line('tagli: ' + traceback.format_exc()[-200:])


def scan_dpi(name, final=None):
    """i dpi veri di una scansione: dal file in pronte, se no dal registro, se no 600"""
    dpi = 0.0
    try:
        with Image.open(final or os.path.join(DIR_PRONTE, name + '.png')) as im0:
            d0 = im0.info.get('dpi'); dpi = float(round(float(d0[0]))) if d0 else 0.0
    except Exception: dpi = 0.0
    if 100 <= dpi <= 6400: return dpi
    dpi = 600.0
    try:
        base = LY.front_of(name); lato = 'retro' if LY.is_back(name) else 'fronte'   # (5.03) lato: token interno
        with open(REGISTRO, encoding='utf-8-sig') as fh:
            for row in csv.reader(fh, delimiter=';'):
                if len(row) > 3 and row[1] == base and row[2] == lato: dpi = float(row[3])
    except Exception: pass
    return dpi


# ------------------------------------------------------------------ (4.24) LABORATORIO DI SCONTORNO
# Si apre dal ✂ di una foto: la sua grezza col contorno sopra, il risultato, e le regolazioni (engine.TUNE_DEFAULT).
# L'anteprima non tocca niente; APPLICA rifa' la foto come RECUT (il file di prima va in scontorno_prima) e ricorda
# le regolazioni per quella foto.
# (4.25) ANTEPRIMA IMMEDIATA. Il motore a piena risoluzione costa secondi: mentre si muove un comando si mostra la BOZZA,
# cioe' lo stesso motore sulla grezza rimpicciolita a 150 dpi (decimi di secondo, scarto medio 0,1 mm), e quando ci si
# ferma arriva il taglio a piena risoluzione, che e' quello che APPLICA scrive. Bozza e taglio pieno girano in processi
# aiutanti: le regolazioni di una foto non toccano mai il motore di questo processo, che resta quello di serie.
LAB = {'cur': None}                                 # la foto aperta nel laboratorio (un dict nuovo per ogni foto)
LAB_VIEW = 1400                                     # lato lungo della grezza mostrata nel laboratorio (px)
LAB_DRAFT_DPI = 150.0                               # la bozza
LAB_DRAFT_SLOW = 100.0                              # la bozza sulle macchine lente
_LAB_LOCK = threading.RLock()
_LAB_FULL = threading.BoundedSemaphore(2)           # tagli a piena risoluzione insieme: quello in corso e l'ultimo chiesto
_LABW = {'w': None, 'lock': threading.Lock(), 'bad': False}
_LABF = {'w': None, 'lock': threading.Lock(), 'bad': False}    # (4.86) l'aiutante dei tagli pieni del laboratorio


def _b64png(img, alpha=None, maxside=900, jpeg=False, q=90):
    import base64
    h, w = img.shape[:2]; f = min(1.0, maxside / float(max(h, w)))
    if f < 1: img = cv2.resize(img, (max(1, int(w * f)), max(1, int(h * f))), interpolation=cv2.INTER_AREA)
    if img.dtype == np.uint16: img = (img >> 8).astype(np.uint8)
    if alpha is not None:
        if f < 1: alpha = cv2.resize(alpha, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA)
        img = np.dstack([img if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR), alpha])
    if jpeg: ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 88]); mt = 'image/jpeg'
    else:
        ok, buf = cv2.imencode('.webp', img, [cv2.IMWRITE_WEBP_QUALITY, q]); mt = 'image/webp'   # con la trasparenza, leggera
        if not ok: ok, buf = cv2.imencode('.png', img); mt = 'image/png'
    return 'data:%s;base64,' % mt + base64.b64encode(buf.tobytes()).decode()


def _labw_boot():
    """(con _LABW['lock'] preso) l'aiutante delle bozze, acceso se non c'e' -> aiutante o None"""
    if _LABW['w'] is None and not _LABW['bad']:
        try:
            w = _CutWorker(max(1, (os.cpu_count() or 2) // 2)); CUTPOOL.pids.add(w.p.pid); w.wait_ready(); _LABW['w'] = w
        except Exception:
            _LABW['bad'] = True
            log_line('laboratorio: l\'aiutante delle bozze non e\' partito, si usano gli altri: ' + traceback.format_exc()[-300:])
    return _LABW['w']


def _labf_boot():
    """(con _LABF['lock'] preso) (4.86) l'aiutante dei tagli a piena risoluzione del laboratorio: sempre lo stesso
    processo, cosi' quello che il motore ha gia' fatto per questa foto (la parte lunga) resta li' e non si rifa'
    cambiando forma, lisciatura o fasi"""
    if _LABF['w'] is None and not _LABF['bad']:
        try:
            w = _CutWorker(max(1, (os.cpu_count() or 2) - 2)); CUTPOOL.pids.add(w.p.pid); w.wait_ready(); _LABF['w'] = w
        except Exception:
            _LABF['bad'] = True
            log_line('laboratorio: l\'aiutante dei tagli pieni non e\' partito, si usano gli altri: ' + traceback.format_exc()[-300:])
    return _LABF['w']


def _labf_stop():
    """(4.86) laboratorio chiuso: l'aiutante dei tagli pieni si spegne quando ha finito (libera la memoria). Un APPLY
    che sta aspettando il suo taglio lo riceve lo stesso: si spegne solo da libero."""
    def stop():
        with _LABF['lock']:
            if LAB.get('cur') is not None: return          # riaperto nel frattempo: resta
            w, _LABF['w'] = _LABF['w'], None
            if w is not None:
                try: CUTPOOL.pids.discard(w.p.pid)
                except Exception: pass
                w.close()
    threading.Thread(target=stop, daemon=True).start()


def _labw_start():
    """l'aiutante delle bozze: un processo tutto per il laboratorio, cosi' una bozza non aspetta mai un taglio pieno"""
    def boot():
        with _LABW['lock']: _labw_boot()
    def bootf():
        with _LABF['lock']: _labf_boot()
    threading.Thread(target=boot, daemon=True).start()
    threading.Thread(target=bootf, daemon=True).start()


def _labw_stop():
    """spegne l'aiutante delle bozze, anche se sta lavorando (una bozza per un laboratorio chiuso non serve a nessuno)"""
    _labf_stop()
    w, _LABW['w'] = _LABW['w'], None
    if w is not None:
        try: CUTPOOL.pids.discard(w.p.pid)
        except Exception: pass
        w.close()
        try: w.p.kill()
        except Exception: pass


def _lab_engine(args, tune, draft, fine=False, alive=None):
    """il motore con le regolazioni di una foto, in un processo aiutante -> (foto, alpha, angolo, LAST_CUT, secondi).
    alive(): il laboratorio e' ancora aperto su quella foto? Se no il lavoro si lascia perdere."""
    job = {'fn': 'cut_engine', 'args': args, 'kw': {'tune': tune, 'bozza': bool(draft and fine)}}
    if not draft: job['threads'] = max(1, (os.cpu_count() or 2) - 2)     # un taglio solo alla volta: puo' usare (quasi) tutti i processori
    if draft:
        with _LABW['lock']:
            if alive is not None and not alive(): raise RuntimeError('cut lab closed')
            w = _labw_boot()
            if w is not None:
                try: return w.run(job)[:5]
                except Exception:
                    if _LABW['w'] is w: _LABW['w'] = None
                    w.close()
                    if alive is not None and not alive(): raise RuntimeError('cut lab closed')
                    log_line('laboratorio: aiutante delle bozze perso, si usano gli altri: ' + traceback.format_exc()[-300:])
    if alive is not None and not alive(): raise RuntimeError('cut lab closed')
    if not draft:                                   # (4.86) sempre lo stesso aiutante: la parte lunga gia' fatta resta
        with _LABF['lock']:
            w = _labf_boot()
            if w is not None:
                try: return w.run(job)[:5]
                except Exception:
                    if _LABF['w'] is w: _LABF['w'] = None
                    w.close()
                    try: w.p.kill()
                    except Exception: pass
                    if alive is not None and not alive(): raise RuntimeError('cut lab closed')
                    log_line('laboratorio: aiutante dei tagli pieni perso, si usano gli altri: ' + traceback.format_exc()[-300:])
    return CUTPOOL.submit_job(job).result()[:5]


# (4.86) TAGLI GIA' FATTI, tenuti in memoria: il taglio della scansione appena fatta (stesse regolazioni di serie) e i tagli
# a piena risoluzione del laboratorio. Riaprire il laboratorio su una foto appena scansionata, o riaprirlo dopo averlo
# chiuso, mostra subito il taglio vero invece di rifare il motore (15-35 s sulle carte col bordo irregolare).
# La chiave e' un'impronta della grezza (pixel, misura, dpi) piu' le regolazioni che chiedono il motore.
from collections import OrderedDict as _OD
_CUTMEM = _OD()
_CUTMEM_LOCK = threading.Lock()
CUTMEM_MB = 450


def raw_fp(raw, dpi):
    import hashlib
    h = hashlib.blake2b(digest_size=16)
    h.update(np.ascontiguousarray(raw[::7, ::5]).tobytes()); h.update(repr((raw.shape, str(raw.dtype), round(float(dpi), 3))).encode())
    return h.hexdigest()


def _cutmem_mb():
    return sum(getattr(v[0], 'nbytes', 0) + getattr(v[1], 'nbytes', 0) for v in _CUTMEM.values()) / 2 ** 20


def cutmem_put(fp, key, base):
    """base = (foto, alpha, angolo, LAST_CUT) del motore: se ne tiene una copia (nessuno la puo' cambiare da fuori)"""
    try:
        g, a, ang, lc = base
        if g is None or a is None: return
        v = (g.copy(), a.copy(), ang, dict(lc))
        with _CUTMEM_LOCK:
            _CUTMEM[(fp, key)] = v; _CUTMEM.move_to_end((fp, key))
            while len(_CUTMEM) > 1 and _cutmem_mb() > CUTMEM_MB: _CUTMEM.popitem(last=False)
    except Exception:
        pass


def cutmem_get(fp, key):
    with _CUTMEM_LOCK:
        v = _CUTMEM.get((fp, key))
        if v is None: return None
        _CUTMEM.move_to_end((fp, key))
    return (v[0].copy(), v[1].copy(), v[2], dict(v[3]))


def cutmem_scan(raw, dpi, res, whole=False):
    """il taglio di una scansione appena fatta (motore di serie): vale come anteprima di serie del laboratorio"""
    try:
        if whole or QUALITY.get('taglio', 'on') not in ('on', 'instant') or EXPORT.get('formato', 'png') not in ('png', 'tiff'): return
        g, a, ang, lc = res[:4]
        if lc.get('mode') in ('intera', 'pezzi') or lc.get('_tr') is None: return
        cutmem_put(raw_fp(raw, dpi), engine.tune_engine_key(engine.tune_clean(None)), (g, a, ang, lc))
    except Exception:
        pass


def _lab_small(raw, dpi, prior, ddpi):
    """la grezza della bozza: (immagine, dpi, riquadro di partenza, scala)"""
    f = min(1.0, ddpi / float(dpi)) if dpi > ddpi * 1.34 else 1.0
    if f >= 1.0: return raw, float(dpi), prior, 1.0
    small = cv2.resize(raw, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    (cx, cy), (w, h), ang = prior
    return small, float(dpi) * f, ((cx * f, cy * f), (w * f, h * f), ang), f


def _lab_load(name):
    name = os.path.basename(name)
    with _LAB_LOCK:
        L = LAB.get('cur')
        if L is not None and L['name'] == name: return L
        gp = os.path.join(DIR_GREZZE, LY.raw_name(name)); final = os.path.join(DIR_PRONTE, name + '.png')   # (5.03)
        if not os.path.exists(gp): raise RuntimeError(f'no raw scan in {LY.DIRS["uncut"]} for ' + name)
        def old_gray():
            old = None
            try:
                o_ = cv2.imdecode(np.fromfile(final, np.uint8), cv2.IMREAD_UNCHANGED)     # (4.86) OpenCV: piu' svelto di PIL
                old = o_ if o_.ndim == 2 else cv2.cvtColor(np.ascontiguousarray(o_[..., :3]), cv2.COLOR_BGR2GRAY)
                if old.dtype != np.uint8: old = (old >> 8).astype(np.uint8)
            except Exception:
                try:
                    with Image.open(final) as im0: old = np.array(im0.convert('L'))
                except Exception: pass
            return old
        old_ = _bg(old_gray)                            # (5.0) la foto di prima si legge mentre si legge e si guarda la grezza
        raw = cv2.imdecode(np.fromfile(gp, np.uint8), cv2.IMREAD_COLOR)
        if raw is None: raise RuntimeError('raw scan unreadable')
        dpi = scan_dpi(name, final)
        prior, bg, con, how = _recut_prior(raw, dpi)
        old = old_()
        L = dict(name=name, raw=raw, dpi=dpi, prior=prior, bg=bg, con=con, how=how, old=old, k=None, full={}, draft={}, fp=raw_fp(raw, dpi),
                 dv=_lab_small(raw, dpi, prior, LAB_DRAFT_DPI), want=0, slow=False, fly={}, sid=int(time.time() * 1000))
        LAB['cur'] = L
        return L


def _lab_trim(cache, max_mb, max_n):
    """le anteprime tenute da parte non crescono senza fine: le piu' vecchie escono"""
    def mb(v): return sum(getattr(x, 'nbytes', 0) for x in v[:2]) / 2 ** 20
    while len(cache) > 1 and (len(cache) > max_n or sum(mb(v) for v in cache.values()) > max_mb):
        cache.pop(next(iter(cache)))


def is_whole(name):
    """(4.25) foto arrivata gia' ritagliata (file trascinato senza vetro attorno): la sua 'grezza' e' gia' la foto"""
    try: return str((tipi_load().get(name) or {}).get('dettaglio', '')).startswith('already cropped')
    except Exception: return False


def cutlab_open(name):
    """-> la grezza ridotta per il laboratorio, i dpi, le regolazioni salvate (o di serie) e il riquadro di partenza"""
    _labw_start()
    L = _lab_load(name)
    with _LAB_LOCK: L['want'] = 0      # (5.33) chi apre riparte da capo coi numeri delle richieste: dopo una pagina ricaricata col laboratorio aperto sulla stessa foto, il taglio a piena risoluzione risultava sempre "superato" e non arrivava piu'
    raw = L['raw']; H, W = raw.shape[:2]; f = min(1.0, LAB_VIEW / float(max(H, W)))
    (cx, cy), (rw, rh), ra = L['prior']
    saved = tagli_load().get(L['name'])
    tune = engine.tune_clean(saved)
    if not saved and is_whole(L['name']):
        # foto gia' ritagliata: non c'e' un bordo da cercare. Si parte dal rettangolo a mano su tutta l'immagine.
        tune['tipo'] = 'manuale'; tune['rett'] = [W / 2.0, H / 2.0, float(W), float(H), 0.0]
    # il tipo scelto a mano col RECUT di prima vale anche qui: l'anteprima deve mostrare quello che APPLICA scrivera'
    ch = (tipi_load().get(L['name']) or {}).get('chiesto')
    if tune['tipo'] == 'auto' and ch in engine.TIPI_FORZABILI: tune['tipo'] = ch
    return {'ok': True, 'name': L['name'], 'dpi': L['dpi'], 'raw': _b64png(raw, maxside=LAB_VIEW, jpeg=True),
            'raw_w': W, 'raw_h': H, 'scale': f, 'tune': tune, 'saved': not engine.tune_is_default(tune),
            'default': engine.tune_clean(None), 'prior': [cx, cy, rw, rh, ra], 'how': L['how'],
            'mm_raw': [round(W / L['dpi'] * 25.4, 1), round(H / L['dpi'] * 25.4, 1)], 'draft_dpi': round(L['dv'][1]), 'sid': L['sid'],
            'whole': bool(not saved and is_whole(L['name']))}


def cutlab_tile(name, x, y, w, h, maxside=1600):
    """(4.50) zoom del laboratorio: un pezzo della grezza a piena risoluzione (coordinate della grezza, px)"""
    L = _lab_load(name)
    raw = L['raw']; H, W = raw.shape[:2]
    x0 = int(max(0, min(W - 1, round(float(x))))); y0 = int(max(0, min(H - 1, round(float(y)))))
    x1 = int(max(x0 + 1, min(W, round(float(x) + float(w))))); y1 = int(max(y0 + 1, min(H, round(float(y) + float(h)))))
    crop = raw[y0:y1, x0:x1]
    ms = int(max(200, min(4000, float(maxside))))
    return {'ok': True, 'x': x0, 'y': y0, 'w': x1 - x0, 'h': y1 - y0, 'img': _b64png(crop, maxside=ms, jpeg=True)}


def cutlab_preview(name, tune, mode='full', seq=0, result=True):
    """rifa' lo scontorno con le regolazioni (senza toccare niente) -> contorno sulla grezza, risultato, misure.
    mode 'fast':  la bozza piu' svelta (motore di base sulla grezza a 150 dpi): mentre si trascina un comando;
    mode 'draft': la bozza fedele (stessi passi del taglio vero, a 150 dpi): appena ci si ferma;
    mode 'full':  il taglio vero, a piena risoluzione: quello che APPLICA scrive."""
    t0 = time.time()
    L = LAB.get('cur')
    if L is None or L['name'] != os.path.basename(name):          # chiuso (o passato a un'altra foto) nel frattempo
        return {'ok': False, 'closed': True, 'error': 'cut lab closed: open the photo again', 'seq': seq}
    alive = lambda: LAB.get('cur') is L
    t = engine.tune_clean(tune); key = engine.tune_engine_key(t)
    draft = mode in ('fast', 'draft'); fresh = False; q = {'fast': 0, 'draft': 1}.get(mode, 2)
    if draft:
        img, dpi, prior, f = L['dv']; tt = engine.tune_scaled(t, f); fk = round(f, 5)
        base = L['draft'].get((fk, key, 1))
        if base is None and mode == 'fast': base = L['draft'].get((fk, key, 0))
        else: q = 1 if base is not None else q
        if base is None:
            r5 = _lab_engine((img, dpi, prior, L['bg'], L['con']), tt, True, fine=mode == 'draft', alive=alive); fresh = True
            base = r5[:4]
            with _LAB_LOCK:
                L['draft'][(fk, key, q)] = base; _lab_trim(L['draft'], 250, 120)
                if mode == 'fast' and r5[4] > 0.6 and not L['slow'] and dpi > LAB_DRAFT_SLOW * 1.2:
                    # macchina lenta: le prossime bozze a 100 dpi (questa resta buona)
                    L['slow'] = True; L['dv'] = _lab_small(L['raw'], L['dpi'], L['prior'], LAB_DRAFT_SLOW)
    else:
        img, dpi, f, tt = L['raw'], L['dpi'], 1.0, t
        with _LAB_LOCK: L['want'] = max(L['want'], int(seq or 0))
        base = L['full'].get(key)
        if base is None:
            base = cutmem_get(L['fp'], key)                # (4.86) gia' fatto (scansione o laboratorio di prima)
            if base is not None:
                with _LAB_LOCK: L['full'][key] = base; _lab_trim(L['full'], 400, 6)
        if base is None:
            with _LAB_LOCK: ev = L['fly'].get(key)
            if ev is not None: ev.wait(180); base = L['full'].get(key)     # lo stesso taglio e' gia' in corso: si aspetta quello
        if base is None:
            with _LAB_FULL:
                # nel frattempo si e' chiesto altro (o un'altra foto): questo taglio non serve piu'
                if LAB.get('cur') is not L or int(seq or 0) < L['want']: return {'ok': False, 'stale': True, 'seq': seq}
                base = L['full'].get(key)
                if base is None:
                    ev = threading.Event()
                    with _LAB_LOCK: L['fly'][key] = ev
                    try:
                        r5 = _lab_engine((img, dpi, L['prior'], L['bg'], L['con']), tt, False, alive=alive); fresh = True
                        base = r5[:4]
                        log_line(f"laboratorio {L['name']}: taglio a piena risoluzione in {r5[4]:.1f} s")
                        with _LAB_LOCK: L['full'][key] = base; _lab_trim(L['full'], 400, 6)
                        cutmem_put(L['fp'], key, base)
                    finally:
                        with _LAB_LOCK: L['fly'].pop(key, None)
                        ev.set()
    g, a, ang, tr, fatto = engine.cut_post(img, dpi, base, tt)
    if g is None or a is None or min(g.shape[:2]) < (8 if draft else 20):
        return {'ok': False, 'error': 'the engine found no print with these settings', 'mode': mode, 'seq': seq}
    if L['k'] is None and L['old'] is not None:
        try: L['k'] = _match_k(cv2.cvtColor(g, cv2.COLOR_BGR2GRAY), L['old'])[0]
        except Exception: L['k'] = 0
    k = L['k'] or 0
    lc = base[3]; v = lc.get('vettore') or {}; tp = lc.get('tipo') or {}
    cont = engine.contour_on_raw(a, tr, step=1 if draft else max(1, int(dpi / 150)))
    if f != 1.0: cont = [[round(x / f, 1), round(y / f, 1)] for x, y in cont]
    # (4.28) gli altri contorni (buchi e pezzi tolti/aggiunti col pennello), solo se ci sono tocchi
    altri = []
    if (tt.get('tocchi') if isinstance(tt, dict) else False) or tp.get('codice') == 'pezzi':   # (4.53) pezzi: tutti i contorni
        try:
            altri = engine.rings_on_raw(a, tr, step=1 if draft else max(1, int(dpi / 150)))
            if f != 1.0: altri = [[[round(x / f, 1), round(y / f, 1)] for x, y in r] for r in altri]
        except Exception:
            altri = []
    wh = (a.shape[1], a.shape[0]) if k % 2 == 0 else (a.shape[0], a.shape[1])
    mm = [round(wh[0] / dpi * 25.4, 1), round(wh[1] / dpi * 25.4, 1)]
    out = {'ok': True, 'name': L['name'], 'mode': mode if draft else 'full', 'q': q, 'seq': seq, 'contour': cont, 'rings': altri, 'mm': mm,
           'px': [int(round(wh[0] / f)), int(round(wh[1] / f))], 'engine': fresh, 'tipo': tp.get('codice'),
           'tipo_det': tp.get('dettaglio', ''), 'taglio': v.get('taglio') or lc.get('mode'), 'esito': v.get('esito', ''),
           'chiesto': tp.get('chiesto'), 'riuscito': tp.get('riuscito'), 'ripiego': bool(tp.get('ripiego')),
           'fatto': fatto, 'fill': round(float((a > 127).mean()), 3), 'k': k, 'sides': engine.tr_sides(tr),
           'draft_dpi': round(dpi) if draft else None}
    if result: out['result'] = _b64png(engine.rotate_k(g, k), engine.rotate_k(a, k), 760 if draft else 900, q=82 if draft else 90)
    # (4.88) per gli strumenti: lati e angoli del taglio sulla grezza, e quanto e' sicuro il bordo punto per punto
    try:
        sl = engine.side_lines(a, tr, dpi)
        if sl is not None:
            C = engine.corners_of(sl)
            if C is not None:
                out['corners'] = {kk: [round(float(v[0]) / f, 1), round(float(v[1]) / f, 1)] for kk, v in
                                  zip(C.keys(), engine._to_raw(tr, list(C.values())))}
    except Exception:
        pass
    if mode != 'fast':
        try:
            ec = engine.edge_confidence(img, a, tr, dpi)
            if ec is not None:
                if f != 1.0:
                    ec['pts'] = [[round(x / f, 1), round(y / f, 1), l] for x, y, l in ec['pts']]
                    ec['deboli'] = [[round(x / f, 1), round(y / f, 1)] for x, y in ec['deboli']]
                out['conf'] = ec
        except Exception:
            pass
    out['secs'] = round(time.time() - t0, 2)
    return out


def cutlab_side(name, tune, side):
    """(4.88) strumento LATO: le rette dritte vere vicino a un lato del taglio di adesso (mm sulla grezza)"""
    L = LAB.get('cur')
    if L is None or L['name'] != os.path.basename(name) or side not in engine.SIDE_NAMES:
        return {'ok': False, 'error': 'cut lab closed'}
    t = engine.tune_clean(tune); key = engine.tune_engine_key(t)
    t2 = dict(t); t2.pop('linee', None)
    base = L['full'].get(key)
    img, dpi = L['raw'], L['dpi']
    if base is None:
        img, dpi, prior, f = L['dv']; fk = round(f, 5)
        base = L['draft'].get((fk, key, 1)) or L['draft'].get((fk, key, 0))
        t2 = engine.tune_scaled(t2, f)
        if base is None: return {'ok': False, 'error': 'no preview yet'}
    g, a, ang, tr, fatto = engine.cut_post(img, dpi, base, t2)
    if a is None or tr is None: return {'ok': False, 'error': 'no cut'}
    return {'ok': True, 'side': side, 'cands': engine.side_candidates(img, a, tr, dpi, side)}


def cutlab_level(name, tune, p1, p2):
    """(4.96) strumento LIVELLA: una linea tirata sulla grezza lungo qualcosa che deve stare dritto (un bordo, l'orizzonte,
    un muro). Si porta la linea sulla foto come viene adesso (con la rotazione che ha gia') e si trova di quanto girarla
    perche' diventi orizzontale o verticale, quella piu' vicina. -> {'ruota': nuovo valore, 'delta': gradi aggiunti}"""
    L = LAB.get('cur')
    if L is None or L['name'] != os.path.basename(name):
        return {'ok': False, 'error': 'cut lab closed'}
    t = engine.tune_clean(tune); key = engine.tune_engine_key(t)
    base = L['full'].get(key); img, dpi, f = L['raw'], L['dpi'], 1.0
    tt = t
    if base is None:
        img, dpi, prior, f = L['dv']; fk = round(f, 5)
        base = L['draft'].get((fk, key, 1)) or L['draft'].get((fk, key, 0))
        tt = engine.tune_scaled(t, f)
        if base is None: return {'ok': False, 'error': 'no preview yet'}
    g, a, ang, tr, fatto = engine.cut_post(img, dpi, base, tt)
    if a is None or tr is None: return {'ok': False, 'error': 'no cut'}
    try:
        q = engine._to_canvas(tr, [[float(p1[0]) * f, float(p1[1]) * f], [float(p2[0]) * f, float(p2[1]) * f]])
    except Exception:
        return {'ok': False, 'error': 'not possible'}
    dx, dy = float(q[1][0] - q[0][0]), float(q[1][1] - q[0][1])
    return _livella(dx, dy, float(t.get('ruota') or 0))


def _livella(dx, dy, cur):
    """una linea (dx, dy) sulla foto girata di cur gradi -> di quanto girarla perche' la linea diventi orizzontale o verticale. La usano il
    laboratorio (cutlab_level) e la finestra EDIT (dritto_livella)"""
    if math.hypot(dx, dy) < 4: return {'ok': False, 'error': 'line too short'}
    th = math.degrees(math.atan2(dy, dx)); fold = th - 90.0 * round(th / 90.0)
    want = cur - fold
    new = round(float(np.clip(want, -10, 10)), 2)
    return {'ok': True, 'ruota': new, 'delta': round(new - cur, 2), 'clipped': abs(want) > 10, 'verso': 'h' if abs(round(th / 90.0)) % 2 == 0 else 'v'}


def _lab_take(name, raw, dpi, prior, bg, con, tune):
    """(4.25) il taglio a piena risoluzione che il laboratorio ha gia' fatto (o sta finendo) per QUESTA grezza con QUESTE
    regolazioni: APPLICA non rifa' il motore e scrive esattamente quello dell'anteprima. -> risultato di cut_engine, o None"""
    try:
        with _LAB_LOCK:
            L = LAB.get('cur')
            if L is None or L['name'] != name or float(L['dpi']) != float(dpi) or L['raw'].shape != raw.shape: return None
            if repr(L['prior']) != repr(prior) or bool(L['con']) != bool(con): return None
            if not np.array_equal(np.float32(L['bg']), np.float32(bg)) or not np.array_equal(L['raw'], raw): return None
            key = engine.tune_engine_key(tune)
            base = L['full'].pop(key, None); ev = L['fly'].get(key)
        if base is None and ev is not None:              # lo sta finendo un aiutante: si aspetta quello
            ev.wait(240)
            with _LAB_LOCK: base = L['full'].pop(key, None)
        if base is None and L.get('fp'): base = cutmem_get(L['fp'], key)     # (4.86)
        return base
    except Exception:
        return None


def cutlab_close(name=None, sid=None):
    """chiude il laboratorio. name / sid: solo se quello aperto e' ancora quello (una chiusura arrivata tardi non deve
    spegnere il laboratorio riaperto nel frattempo su un'altra foto)"""
    with _LAB_LOCK:
        L = LAB.get('cur')
        if L is not None and name and L['name'] != os.path.basename(name): return
        if L is not None and sid and L['sid'] != sid: return
        LAB['cur'] = None
    _labw_stop()


RECUT_MIN_SIM = 0.40        # sotto questa somiglianza la grezza non e' la stessa foto: non si sostituisce niente


def expand_names(text):
    """'CS_0012, CS_0020-CS_0025 31-33 R0001_03' -> nomi in ordine, senza doppioni. Un numero da solo e' una CS_."""
    out = []
    def add(n):
        if n and n not in out and len(out) < 5000: out.append(n)
    for tok in re.split(r'[,;\s]+', str(text or '').strip()):
        if not tok: continue
        m = re.fullmatch(r'(?:([A-Za-z]+_?)?(\d+))\s*[-–]\s*(?:[A-Za-z]+_?)?(\d+)', tok)
        if m:
            pre = (m.group(1) or 'CS_'); a_, b_ = int(m.group(2)), int(m.group(3)); wd = max(4, len(m.group(2))) if not m.group(1) else len(m.group(2))
            if pre.upper() == 'CS_' or pre.upper() == 'CS': pre, wd = 'CS_', 4
            for k in range(min(a_, b_), max(a_, b_) + 1): add(f'{pre}{k:0{wd}d}')
            continue
        if re.fullmatch(r'\d+', tok): add(f'CS_{int(tok):04d}'); continue
        if re.fullmatch(r'(?i)cs_?\d+', tok): add('CS_%04d' % int(re.sub(r'\D', '', tok))); continue
        add(os.path.basename(tok[:-4] if tok.lower().endswith('.png') else tok))
    return out


def _lid_of(raw):
    """colore del coperchio dagli angoli della zona scansionata (Lab a 8 bit) e se e' il coperchio BIANCO"""
    # (5.0) Lab solo dei quattro angoli (prima: tutta la grezza a 600 dpi per leggerne 4 quadratini). Pixel per pixel: stessi valori
    h, w = raw.shape[:2]; k = max(8, min(40, h // 8, w // 8))
    lab = lambda p: (cv2.cvtColor(np.ascontiguousarray(p), cv2.COLOR_BGR2LAB).astype(np.float32).reshape(-1, 3) if p.size
                     else np.zeros((0, 3), np.float32))
    c = np.concatenate([lab(raw[4:k, 4:k]), lab(raw[4:k, w - k:w - 4]), lab(raw[h - k:h - 4, 4:k]), lab(raw[h - k:h - 4, w - k:w - 4])])
    med = np.median(c, 0)
    white = bool(med[0] > 200 and abs(med[1] - 128) < 10 and abs(med[2] - 128) < 14 and float(np.percentile(c[:, 0], 10)) > 170)
    return med, white


def _frame_bg(small):
    """(4.5) colore dello sfondo dalla cornice della grezza (immagine a 100 dpi): la fascia esterna di 0,08 pollici, dove
    attorno alla stampa c'e' solo sfondo. -> (Lab, a_contrasto) se la cornice e' uniforme, altrimenti None"""
    h, w = small.shape[:2]; b = 8
    if h < 6 * b or w < 6 * b: return None
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)
    ring = np.zeros((h, w), bool); ring[:b] = ring[-b:] = True; ring[:, :b] = ring[:, -b:] = True
    c = lab[ring]; med = np.median(c, 0)
    if float((np.linalg.norm(c - med, axis=1) < 18).mean()) < 0.6: return None      # cornice non uniforme: non si sa
    ch = math.hypot(med[1] - 128, med[2] - 128)
    return med.astype(np.float32), bool(ch > 15 or med[0] < 110)


def _tilt_from_lines(small):
    """(4.5) inclinazione (gradi, entro +-10) dalle righe lunghe e dritte dell'immagine a 100 dpi: servono almeno due righe
    lunghe d'accordo entro 0,6 gradi e un'inclinazione di almeno 0,4 gradi. -> gradi oppure None"""
    g = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (3, 3), 0); h, w = g.shape
    L = cv2.HoughLinesP(cv2.Canny(g, 40, 120), 1, np.pi / 720, 60, minLineLength=int(0.3 * min(h, w)), maxLineGap=6)
    if L is None: return None
    L = np.asarray(L).reshape(-1, 4).astype(np.float64)
    a = np.degrees(np.arctan2(L[:, 3] - L[:, 1], L[:, 2] - L[:, 0])); a = (a + 45) % 90 - 45
    wt = np.hypot(L[:, 2] - L[:, 0], L[:, 3] - L[:, 1]); ok = np.abs(a) <= 10
    if ok.sum() < 2: return None
    a, wt = a[ok], wt[ok]; a0 = a[np.argmax(wt)]; near = np.abs(a - a0) <= 0.6
    if near.sum() < 2: return None
    t = float(np.average(a[near], weights=wt[near]))
    return t if abs(t) >= 0.4 else None


def _recut_prior(raw, dpi):
    """La stampa dentro la sua grezza, come la vedeva l'anteprima: (rettangolo, fondo, contrasto).
    La grezza e' la zona scansionata: la stampa piu' circa 0,15 pollici di margine. Su una zona cosi' stretta una foto
    scura grande puo' sembrare 'fondo scuro' (polaroid, instax): se gli angoli sono coperchio bianco, vale il bianco."""
    s = dpi / 100.0
    small = cv2.resize(raw, None, fx=1.0 / s, fy=1.0 / s, interpolation=cv2.INTER_AREA)
    H, W = raw.shape[:2]; mg = 0.15 * dpi
    def zona(ang):
        c_, s_ = abs(math.cos(math.radians(ang))), abs(math.sin(math.radians(ang)))
        det = c_ * c_ - s_ * s_; Wb, Hb = W - 2 * mg, H - 2 * mg
        if abs(det) < 0.2: return ((W / 2.0, H / 2.0), (Wb, Hb), 0.0)
        w_, h_ = (Wb * c_ - Hb * s_) / det, (Hb * c_ - Wb * s_) / det
        if w_ <= 0 or h_ <= 0: return ((W / 2.0, H / 2.0), (Wb, Hb), 0.0)
        return ((W / 2.0, H / 2.0), (w_, h_), ang)
    def big(found):
        r = max(found, key=lambda z: z[0][1][0] * z[0][1][1])[0]
        return ((r[0][0] * s, r[0][1] * s), (r[1][0] * s, r[1][1] * s), r[2])
    found, bg, con = engine.find_prints(small, 100)
    lid, white = _lid_of(raw)
    how = ''
    fb = _frame_bg(small)
    if fb is not None and float(np.linalg.norm(np.float32(bg) - fb[0])) > 20:
        # (4.5) la grezza e' stretta attorno alla foto: una foto scura o colorata ne copre quasi tutto e il modello dello
        # sfondo prende LA FOTO per sfondo (CS_0251, CS_0021: foto scure su cartoncino rosa ritagliate a pezzi; CS_0027,
        # CS_0068...: nessuna foto trovata, restava una striscia rosa). Lo sfondo vero e' quello della cornice della
        # grezza, attorno alla foto: se la cornice e' uniforme e diversa da quello che si era preso, vale la cornice.
        bg, con = fb
        found = engine.detect_prints_color(small, 100, bg) if con else engine.detect_prints_white(small, 100, bg)
        how = 'sfondo dalla cornice della grezza'
    if con and white:
        found = engine.detect_prints_white(small, 100, lid); bg, con = lid, False; how = 'coperchio bianco dagli angoli'
    if not found: return zona(0.0), bg, con, (how + ' · ' if how else '') + 'zona intera'
    r = big(found)
    if not con:
        # coperchio bianco: il rettangolo che usava l'app e' quello dell'anteprima, cioe' la zona meno il margine. Ritrovarlo
        # sulla zona stretta puo' perdere un pezzo (la cornice di un'istantanea, un bordo bianco): da qui si prende solo
        # l'inclinazione, le misure le da' la zona.
        ang = r[2]
        while ang > 45: ang -= 90
        while ang <= -45: ang += 90
        hs, ws = small.shape[:2]; rw, rh = sorted(r[1])[::-1] if ws >= hs else sorted(r[1])
        if abs(ang) < 0.01 and rw >= 0.93 * ws * s and rh >= 0.93 * hs * s:
            # (4.5) la carta tocca i bordi della grezza (foto storta, CS_0407, CS_0419): il rettangolo trovato e' tagliato
            # dai bordi e viene dritto anche se la foto e' storta. L'inclinazione la danno le righe lunghe e dritte
            # (bordo bianco, bordo dell'immagine), se almeno due sono d'accordo.
            t = _tilt_from_lines(small)
            if t is not None:
                ang = t; how = (how + ' · ' if how else '') + f'inclinazione dalle righe {t:+.1f} gradi'
        return zona(ang), bg, con, (how + ' · ' if how else '') + 'stampa presa dalla zona'
    return r, bg, con, how


def _match_k(new_gray, old_gray):
    """di quanti quarti di giro va girato il taglio nuovo per stare nel verso del file che c'era (girato in automatico
    o a mano): confronto delle due foto rimpicciolite alla stessa scala. -> (k, somiglianza)"""
    f = 110.0 / max(old_gray.shape[:2] + new_gray.shape[:2])
    o = cv2.resize(old_gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    best = (0, -2.0)
    for k in range(4):
        n = cv2.resize(engine.rotate_k(new_gray, k), None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        if abs(math.log((n.shape[1] / max(1, n.shape[0])) / (o.shape[1] / max(1, o.shape[0])))) > 0.30: continue
        t = o
        hh, ww = min(t.shape[0], n.shape[0]), min(t.shape[1], n.shape[1])
        y0, x0 = (t.shape[0] - hh) // 2, (t.shape[1] - ww) // 2
        t = t[y0:y0 + hh, x0:x0 + ww]
        pad = 14
        npad = cv2.copyMakeBorder(n, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        if t.shape[0] < 12 or t.shape[1] < 12 or float(t.std()) < 1e-3: continue
        sc = float(cv2.matchTemplate(npad, np.ascontiguousarray(t), cv2.TM_CCOEFF_NORMED).max())
        if sc > best[1]: best = (k, sc)
    return best


def _bg(fn):
    """(5.0) fa partire fn() in un thread -> funzione che ne aspetta il risultato (o rilancia il suo errore).
    Per leggere insieme due file grossi: OpenCV e Pillow lasciano lavorare gli altri thread mentre decodificano."""
    box = {}
    def run():
        try: box['r'] = fn()
        except BaseException as e: box['e'] = e
    t = threading.Thread(target=run, daemon=True); t.start()
    def get():
        t.join()
        if 'e' in box: raise box['e']
        return box.get('r')
    return get


def _png_put_chunks(path, chunks):
    """(5.0) aggiunge pezzi (iTXt) a un PNG senza toccare la foto: dopo IHDR e i pezzi di colore (iCCP, sRGB...), prima di
    pHYs/IDAT, come li scrive Pillow con pnginfo. -> True se fatto (False: file non riconosciuto, non si tocca)"""
    import zlib, struct
    with open(path, 'rb') as fh: data = fh.read()
    if data[:8] != b'\x89PNG\r\n\x1a\n': return False
    pos, at = 8, None
    while pos + 12 <= len(data):
        ln, cid = struct.unpack('>I4s', data[pos:pos + 8])
        if pos + 12 + ln > len(data): return False
        if at is None and cid not in (b'IHDR', b'cHRM', b'cICP', b'gAMA', b'sBIT', b'sRGB', b'tIME', b'iCCP'): at = pos
        if cid == b'IEND': break
        pos += 12 + ln
    else:
        return False
    if at is None or at == 8: return False
    add = b''.join(struct.pack('>I', len(d)) + c + d + struct.pack('>I', zlib.crc32(c + d) & 0xffffffff) for c, d in chunks)
    upath.scrivi(path, data[:at] + add + data[at:])
    return True


def _riserva(f, dove):
    """la foto di prima in "before_recut": un secondo nome dello stesso file dove si puo' (niente copia), se no una copia"""
    try: os.link(f, dove)
    except OSError: shutil.copy2(f, dove)


def _retext(path, texts, dpi, title):
    """rimette nel PNG i testi che aveva (lettura del retro, descrizione, XMP): viaggiano col file"""
    from PIL import PngImagePlugin
    if not texts:
        try: engine.png_set_xmp(path, engine.xmp_packet('', (), title, source='print', digitized=_now_iso()))
        except Exception: log_line(traceback.format_exc()[-300:])
        return
    info = PngImagePlugin.PngInfo()
    for k, v in texts.items():
        try: info.add_itxt(k, str(v))
        except Exception: pass
    # (5.0) i testi si infilano tra i pezzi del PNG appena scritto, nel punto dove li mette Pillow: prima si rileggeva tutta
    # la foto e la si ricomprimeva da capo (2-4 s a foto). Stessi byte di prima; se il file non e' come ci si aspetta, si fa
    # come prima.
    try:
        if _png_put_chunks(path, [c[:2] for c in info.chunks]): return
    except Exception:
        log_line('testi nel PNG: ' + traceback.format_exc()[-300:])
    with Image.open(path) as im:
        im.load(); icc = im.info.get('icc_profile'); im2 = im.copy()
    upath.scrivi(path, lambda t: im2.save(t, format='PNG', dpi=(dpi, dpi), compress_level=6, pnginfo=info, **({'icc_profile': icc} if icc else {})))


def recut_apply(name, tipo=None, tune=None, ora=False, dritto=None):
    """(3.72) RIFAI SCONTORNO: rifa' il taglio di una scansione gia' fatta partendo dalla sua grezza, col motore di adesso,
    e lo mette al posto di quello vecchio in SCANSIONI\\pronte. Stesso verso di prima, stessi testi dentro il file, stesso
    restauro (polvere / colori) se la foto era restaurata. I file di prima NON si cancellano: vanno in
    SCANSIONI\\scontorno_prima con data e ora. Se qualcosa va storto non cambia niente. -> dict
    (5.33) ora=True: il tipo e' stato scelto ADESSO nella finestra RECUT. Vince su quello rimasto nelle regolazioni del
    laboratorio di quella foto (prima restava quello vecchio, senza dirlo) e ci resta scritto; le altre regolazioni
    restano. Un taglio messo a mano (rettangolo o riquadro) non si tocca: lo dice la nota.
    (5.34) dritto: chiede la finestra EDIT (dritto_apply), che ha gia' il taglio del motore ('base'), il verso ('k', 'sim'), la foto coi
    ritocchi scelti ('ritocchi') e, se la foto torna a un angolo che aveva gia' avuto, i file di allora ('torna')."""
    name = os.path.basename(name)
    if re.fullmatch(r'R\d{4}_\d{2,3}', name): return {'ok': False, 'name': name, 'error': 'film frame: nothing to recut'}
    extras_wait(name)                                    # (4.86) prima le copie girate in coda
    final = os.path.join(DIR_PRONTE, name + '.png')
    gp = os.path.join(DIR_GREZZE, LY.raw_name(name))                                               # (5.03)
    if not os.path.exists(final): return {'ok': False, 'name': name, 'error': f'not in {LY.DIRS["cut"]}'}
    if not os.path.exists(gp): return {'ok': False, 'name': name, 'error': f'no raw scan in {LY.DIRS["uncut"]}'}
    back = LY.is_back(name)
    with RECUT_LOCK:
        t0 = time.time()
        try:
            # (5.0) la grezza si decodifica in parallelo alla foto di prima (due file grossi, uno dopo l'altro prima)
            raw_ = _bg(lambda: cv2.imdecode(np.fromfile(gp, np.uint8), cv2.IMREAD_COLOR))
            with FILE_LOCK:
                with Image.open(final) as im0:
                    im0.load(); gray_out = im0.mode in ('L', 'LA'); d0 = im0.info.get('dpi')
                    texts = dict(getattr(im0, 'text', None) or {}); old = np.array(im0.convert('RGBA'))
            dpi = 0.0
            try: dpi = float(round(float(d0[0]))) if d0 else 0.0
            except Exception: dpi = 0.0
            if not 100 <= dpi <= 6400:                  # (5.0) lo stesso intervallo di scan_dpi (prima 2400: oltre, APPLICA usava altri dpi dell'anteprima)
                dpi = 600.0
                try:
                    base = LY.front_of(name); lato = 'retro' if back else 'fronte'   # (5.03) lato: token interno
                    with open(REGISTRO, encoding='utf-8-sig') as fh:
                        for row in csv.reader(fh, delimiter=';'):
                            if len(row) > 3 and row[1] == base and row[2] == lato: dpi = float(row[3])
                except Exception: pass
            raw = raw_()
            if raw is None: return {'ok': False, 'name': name, 'error': 'raw scan unreadable'}
            prior, bg, con, how = _recut_prior(raw, dpi)
            # (3.74) il tipo: quello chiesto adesso; se non si chiede niente, quello scelto a mano l'ultima volta; 'auto' = decide SCN
            forced = tipo if tipo in engine.TIPI_FORZABILI else (None if tipo == 'auto' else (tipi_load().get(name) or {}).get('chiesto'))
            if forced not in engine.TIPI_FORZABILI: forced = None
            # (4.24) le regolazioni del LABORATORIO valgono solo per questa foto e restano: RECUT le riusa
            tn = tune if tune is not None else tagli_load().get(name)
            tn_nuovo = None; tenuto_a_mano = False
            if is_whole(name) and (not tn or engine.tune_is_default(tn)):
                # (4.25) file arrivato gia' ritagliato: la grezza E' la foto, attorno non c'e' il vetro. Rifare lo scontorno
                # cercherebbe un bordo che non c'e' e ne taglierebbe via un pezzo: resta com'e'. (Nel laboratorio si rifila a mano.)
                return {'ok': False, 'name': name, 'error': 'already-cropped file: nothing to cut again (trim it by hand in the cut lab)'}
            if tn and not engine.tune_is_default(tn):
                tn = engine.tune_clean(tn)
                a_mano = tn['tipo'] == 'manuale' or bool(tn.get('quadro'))
                if ora and tipo is not None and a_mano: tenuto_a_mano = True
                elif ora and tipo is not None and tn['tipo'] != tipo: tn['tipo'] = tipo; tn_nuovo = tn     # (5.33) scelto adesso: vince
                elif forced and tn['tipo'] == 'auto': tn['tipo'] = forced
                pre = dritto['base'] if dritto else _lab_take(name, raw, dpi, prior, bg, con, tn)       # (4.25) gia' fatto dall'anteprima del laboratorio?
                with _CUT_HERE_LOCK:
                    g, a, ang = engine.cut_tuned(raw, dpi, prior, bg, con, tune=tn, base=pre); lc_ = dict(engine.LAST_CUT)
                how = (how + ' · ' if how else '') + 'regolazioni del laboratorio: ' + (', '.join(lc_.get('laboratorio', {}).get('fatto') or []) or 'motore regolato')
            else:
                pre = dritto['base'] if dritto else _lab_take(name, raw, dpi, prior, bg, con, dict(engine.tune_clean(None), tipo=forced or 'auto'))
                with _CUT_HERE_LOCK:
                    if pre is not None:
                        g, a, ang = pre[0], pre[1], pre[2]; engine.LAST_CUT.clear(); engine.LAST_CUT.update(pre[3])
                    else:
                        g, a, ang = engine.straighten_and_cut(raw, dpi, prior, bg, con, tipo=forced)
                    lc_ = dict(engine.LAST_CUT)
            # (4.83) la copia presa dentro il lucchetto: ora il laboratorio salva anche mentre SCN scansiona
            v = dict(lc_.get('vettore') or {}); tp = dict(lc_.get('tipo') or {})
            if g is None or a is None or min(g.shape[:2]) < 20: return {'ok': False, 'name': name, 'error': 'the engine found no print in the raw scan'}
            # verso: come il file che c'era
            og = cv2.cvtColor(np.ascontiguousarray(old[..., :3]), cv2.COLOR_RGB2GRAY)
            k, sc = (dritto['k'], dritto['sim']) if dritto else _match_k(cv2.cvtColor(g, cv2.COLOR_BGR2GRAY), og)
            if sc < RECUT_MIN_SIM:
                # la grezza con questo nome non e' la stessa foto (file rinominati, retro abbinato a mano, numeri riusati):
                # mettere al suo posto un'altra immagine sarebbe il danno peggiore. Non si tocca niente.
                log_line(f'rifai scontorno {name}: la grezza non somiglia alla foto in {LY.DIRS["cut"]} (somiglianza {sc:.2f}): lasciata com\'era')
                return {'ok': False, 'name': name, 'sim': round(sc, 2),
                        'error': 'its raw scan is a different picture'}
            g, a = engine.rotate_k(g, k), engine.rotate_k(a, k)
            sig = None
            if not back:
                try: sig = engine.shape_signature(g, a, dpi)
                except Exception: sig = None
            if gray_out: g = engine.to_gray(g)
            # restauro: lo stesso che aveva
            jo, jr = os.path.join(DIR_ORIG, name + '.json'), os.path.join(DIR_REST, name + '.json')
            po, pr = os.path.join(DIR_ORIG, name + '.png'), os.path.join(DIR_REST, name + '.png')
            mode = 'orig' if (os.path.exists(jo) and os.path.exists(po)) else ('rest' if (os.path.exists(jr) and os.path.exists(pr)) else None)
            rj = None; rimg = None; esp_via = solo_esp = False; rit = (dritto or {}).get('ritocchi')
            if rit is not None:                                    # (5.34) i ritocchi di EDIT, gia' rifatti su questo taglio (gli stessi pixel dell'anteprima)
                rimg, rj = rit['foto'], rit['dati']; mode = 'orig' if rj else None; solo_esp = not rj and os.path.exists(jo)
            elif mode:
                import restore
                with open(jo if mode == 'orig' else jr, encoding='utf-8') as fh: rj = json.load(fh)
                inf0 = rj.get('info') or {}
                src = g if g.ndim == 3 else cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
                info = {}; r = src
                if 'polvere' in inf0:
                    d_ = {}; r = restore.dust(r, a, dpi, info=d_, back=back); info['polvere'] = d_
                if 'colori' in inf0:
                    d_ = {}; r = restore.fade(r, a, info=d_, back=back); info['colori'] = d_
                if g.ndim == 2: r = cv2.cvtColor(r, cv2.COLOR_BGR2GRAY)
                rimg = (r >> 8).astype(np.uint8) if r.dtype == np.uint16 else r
                pts = (info.get('polvere') or {}).pop('punti', [])
                pr_ = rj.get('params') or {}
                # (5.32) le regolazioni della modalita' esperto erano fatte sul taglio di prima: la foto rifatta non le ha, quindi
                # si tolgono anche dai dati (e si dice). Una foto che aveva solo quelle torna com'e' uscita dallo scanner.
                esp_via = isinstance(pr_.get('esperto'), dict) or bool(rj.get('senza') and not info)
                rj = dict(rj, summary=rest_summary(info) or ('restored' if esp_via else rj.get('summary')), info=info, punti=pts, size=[int(rimg.shape[1]), int(rimg.shape[0])])
                if esp_via:
                    rj['params'] = pr_ = {k_: v_ for k_, v_ in pr_.items() if k_ != 'esperto'}
                    if mode == 'orig' and rj.get('senza') and not info: mode, rj, solo_esp = None, None, True
                if rj and isinstance(rj.get('params'), dict) and (pr_.get('tieni') or pr_.get('aggiungi')):     # (di TheTartalex) il taglio e' nuovo: i puntini segnati a mano stavano su quello di prima
                    rj['params'] = dict(rj['params'], tieni=[], aggiungi=[])
            # scrivo tutto in file provvisori, poi sposto i vecchi e metto i nuovi
            stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            while os.path.exists(os.path.join(DIR_PRIMA, f'{name}__{stamp}.png')):      # (5.34) due tagli nello stesso secondo: la copia di prima non si riscrive
                time.sleep(0.1); stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            os.makedirs(DIR_PRIMA, exist_ok=True); os.makedirs(DIR_ORIG, exist_ok=True); torna = (dritto or {}).get('torna') or {}
            tmp_main = upath.accanto(final)
            main_img = rimg if mode == 'orig' else g
            if torna: _dritto_rimetti(torna['foto'], tmp_main, final, texts)          # (5.34) lo stesso angolo di allora: il file di allora
            elif rit is not None and rj: _png_com_e(tmp_main, rimg, a, dpi, None if gray_out else colour.current_icc()); _retext(tmp_main, texts, dpi, name)
            else: engine.save_png(tmp_main, main_img, a, dpi); _retext(tmp_main, texts, dpi, name)
            side = []                                              # (provvisorio, definitivo, nome di riserva)
            if mode == 'orig':
                t_ = upath.accanto(po)
                if torna.get('orig'): shutil.copy2(torna['orig'], t_)
                else: engine.save_png(t_, g, a, dpi)
                side.append((t_, po, LY.backup_suffix('orig') + '.png'))   # (5.03)
                t_ = upath.accanto(jo)
                with open(t_, 'w', encoding='utf-8') as fh: json.dump(rj, fh, default=float)
                side.append((t_, jo, LY.backup_suffix('orig') + '.json'))
            elif mode == 'rest':
                t_ = upath.accanto(pr); engine.save_png(t_, rimg, a, dpi); side.append((t_, pr, LY.backup_suffix('rest') + '.png'))
                t_ = upath.accanto(jr)
                with open(t_, 'w', encoding='utf-8') as fh: json.dump(rj, fh, default=float)
                side.append((t_, jr, LY.backup_suffix('rest') + '.json'))
            stale = []
            if mode is None:                                       # copie restaurate senza i loro dati: non si possono rifare
                for p_, suf in ((pr, LY.backup_suffix('rest') + '.png'), (po, LY.backup_suffix('orig') + '.png')):   # (5.03)
                    if os.path.exists(p_): stale.append((p_, suf))
                if solo_esp: stale.append((jo, LY.backup_suffix('orig') + '.json'))   # (5.32)
            with FILE_LOCK:
                _riserva(final, os.path.join(DIR_PRIMA, f'{name}__{stamp}.png'))      # (5.33) una copia, poi il posto in un colpo solo: mai un momento senza la foto
                upath.al_posto(tmp_main, final)
                for t_, dst, suf in side:
                    if os.path.exists(dst): _riserva(dst, os.path.join(DIR_PRIMA, f'{name}__{stamp}{suf}'))
                    upath.al_posto(t_, dst)
                import esperto; esperto.rete_ferma(name)                     # (di TheTartalex) la foto pulita dalla rete era del taglio di prima: si rifa' quando serve
                if os.path.exists(rest_rete(name)): os.remove(rest_rete(name))
                for p_, suf in stale:
                    os.replace(p_, os.path.join(DIR_PRIMA, f'{name}__{stamp}{suf}'))
                svg = final[:-4] + LY.get('outline')
                if os.path.exists(svg): os.replace(svg, os.path.join(DIR_PRIMA, f'{name}__{stamp}' + LY.get('outline')))   # (5.03)
            if QUALITY.get('svg') and (a < 255).any():   # (5.03) il contorno vettoriale solo se richiesto; quello vecchio e' gia' in DIR_PRIMA
                try: engine.mask_to_svg(a, dpi, final[:-4] + LY.get('outline'))
                except Exception: log_line(traceback.format_exc()[-300:])
            if sig is not None:
                try:
                    os.makedirs(DIR_FORME, exist_ok=True); upath.imwrite(os.path.join(DIR_FORME, name + '.png'), sig['mask'])
                except Exception: pass
            mm = lambda px: px / dpi * 25.4
            was = (mm(old.shape[1]), mm(old.shape[0])); now = (mm(g.shape[1]), mm(g.shape[0]))
            ratio = (now[0] * now[1]) / max(1e-6, was[0] * was[1])
            master = os.path.exists(os.path.join(DIR_MASTER, name + '.tif'))
            note = 'recut · %.0f×%.0f mm (was %.0f×%.0f)' % (now[0], now[1], was[0], was[1])
            warn = False
            if ratio < 0.90: note += ' · SMALLER than before: check it'; warn = True
            if sc < 0.60: note += ' · rotation not certain: check it (↶ ↷)'; warn = True
            if tenuto_a_mano: note += ' · cut placed by hand in the cut lab: kept'          # (5.33)
            if tp.get('forzato') and not tp.get('riuscito'):
                if tp.get('dettaglio'): note += ' · ' + str(tp['dettaglio'])      # (5.33) quello che il motore ha fatto davvero, con le sue parole
                else: note += {'istantanea': ' · no light frame found: cut as ', 'dritta': ' · no straight sides found: cut as '}.get(tp.get('chiesto'), ' · cut as ') + str(tp.get('codice'))
                warn = True
            elif tp.get('ripiego'):                                   # (5.09) la ricetta scelta, sul contorno dell'oggetto
                note += ' · its own edge was not found: cut on the outline of the object'
            if stale and not solo_esp: note += ' · old restored copy set aside'
            if esp_via: note += ' · edits made by hand removed: they were made on the old cut'; warn = True   # (5.32)
            if master: note += ' · 16-bit master keeps the old cut'
            dt = time.time() - t0
            tipi_set(name, tp)
            if tn_nuovo is not None: tagli_set(name, tn_nuovo)
            if dritto: tagli_set(name, tune)                              # (5.34) lo stesso valore di "05 rotation" nel laboratorio
            log_line(f"rifatto lo scontorno di {name}: {dt:.1f} s · tipo {tp.get('codice', '-')}{' (scelto a mano)' if tp.get('forzato') else ''} · {v.get('taglio', '-')} · {v.get('bordo', '-')} · {v.get('esito', '-')}"
                     f" · {now[0]:.1f}x{now[1]:.1f} mm (prima {was[0]:.1f}x{was[1]:.1f}) · verso {k * 90} ({sc:.2f})"
                     f"{' · fuori squadra %.2f gradi: in bolla sui lati lunghi' % abs(v['squadra']) if v.get('squadra') else ''}"
                     f"{' · ' + how if how else ''}{' · restauro rifatto' if mode else ''} · il file di prima e' in {LY.DIRS['before_recut']}\\{name}__{stamp}.png")   # (5.03)
            return {'ok': True, 'name': name, 'path': final, 'secs': round(dt, 1), 'note': note, 'warn': warn, 'k': k,
                    'rest': (rj or {}).get('summary') if mode else None, 'esp_via': esp_via, 'taglio': v.get('taglio'), 'tipo': tp.get('codice'), 'tipo_det': tp.get('dettaglio', ''),
                    'forzato': bool(tp.get('forzato')), 'mm': [round(now[0], 1), round(now[1], 1)],
                    'was_mm': [round(was[0], 1), round(was[1], 1)], 'stamp': stamp, 'sim': round(sc, 2), 'backup': os.path.join(DIR_PRIMA, f'{name}__{stamp}.png')}
        except Exception:
            log_line(f'rifai scontorno {name}: ' + traceback.format_exc()[-700:])
            for f_ in [locals().get('tmp_main') or ''] + [x[0] for x in (locals().get('side') or [])]:
                try:
                    if os.path.exists(f_): os.remove(f_)       # solo i provvisori di questa prova, mai un file dell'archivio
                except OSError: pass
            return {'ok': False, 'name': name, 'error': 'failed, nothing changed: see log.txt'}


# ---- DOCUMENTI: una bozza per archivio. Il server serializza le modifiche, anche durante l'importazione.
DOC = {'dir': None, 'pages': [], 'vuote': 0, 'turns': {}}
DOC_OPTS = {'straighten': True, 'clean': True, 'holes': True, 'blank': True, 'crop': False, 'text': True}
_DOC_LOAD = threading.Lock()


def _doc_rev():
    import uuid
    return uuid.uuid4().hex


def _doc_load():
    """Prima lettura della sessione (doc_state), anche se il primo comando arriva prima della pagina."""
    root = LY.path(OUT, 'documents')
    with _DOC_LOAD:
        if DOC.get('root') == root: return
        path = os.path.join(root, '.scn-draft.json')
        state = dict(root=root, path=path, dir=None, pages=[], vuote=0, turns={}, resume=False, broken=False, rev=_doc_rev())
        try:
            with open(path, encoding='utf-8') as fh: d = json.load(fh)
            if d['version'] != 1 or not re.fullmatch(r'DOC_[0-9]{8}_[0-9]{6}(?:_[0-9]+)?', d['dir']):
                raise ValueError('Unexpected document folder')
            folder = os.path.join(root, d['dir'])
            if os.path.islink(folder) or type(d['vuote']) is not int or d['vuote'] < 0:
                raise ValueError('Invalid draft')
            pages, turns, seen = [], {}, set()
            for item in d['pages']:
                name, k = item['name'], item.get('k')
                if not re.fullmatch(r'(?:pag|page)_[0-9]{3,}(?:_(?:fronte|retro|front|back))?\.png', name) or name in seen:
                    raise ValueError('Unexpected document page')
                f = os.path.join(folder, name)
                if os.path.islink(f): raise ValueError('Unexpected page link')
                if k is not None:
                    if type(k) is not int or k not in range(4): raise ValueError('Invalid rotation')
                    turns[f] = k
                pages.append(f); seen.add(name)
            if not pages: raise ValueError('Empty draft')
            state.update(dir=folder, pages=pages, turns=turns, vuote=d['vuote'], resume=True)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            log_line('documenti: bozza illeggibile ' + traceback.format_exc()[-300:])
            state['broken'] = True
        DOC.update(state)


def _doc_ready():
    _doc_load()
    if DOC['broken'] or DOC['resume']: raise ValueError('Choose whether to resume the document or start a new one.')


def _doc_commit(pages, turns=None, vuote=None):
    """Pubblica la lista solo dopo la scrittura atomica. k assente = lascia scegliere il verso alla lettura del testo."""
    if not pages:
        doc_new()
        return 0
    if turns is None: turns = DOC['turns']
    if vuote is None: vuote = DOC['vuote']
    items = [dict(name=os.path.basename(f), k=turns.get(f)) for f in pages]
    data = dict(version=1, dir=os.path.basename(DOC['dir']), pages=items, vuote=vuote)
    upath.scrivi_dati(DOC['path'], data)
    DOC.update(pages=pages, turns=turns, vuote=vuote, rev=_doc_rev())
    return len(pages)


def doc_state():
    _doc_load()
    d = DOC.copy()
    items = [dict(name=os.path.basename(f), k=d['turns'].get(f, 0), missing=not os.path.isfile(f)) for f in d['pages']]
    return dict(pages=len(items), rev=d['rev'], items=items, resume=d['resume'], broken=d['broken'])


def doc_page(i):
    """Anteprima anche prima di decidere se riprendere la bozza."""
    _doc_load()
    d = DOC.copy()
    if type(i) is not int or not 0 <= i < len(d['pages']): raise ValueError('Invalid page number')
    f = d['pages'][i]
    return f, d['turns'].get(f, 0)


def doc_resume():
    _doc_load()
    if DOC['broken']: raise ValueError('Cannot read the document draft.')
    if DOC['resume']: DOC.update(resume=False, rev=_doc_rev())
    return len(DOC['pages'])


def doc_dir():
    _doc_ready()
    os.makedirs(DOC['root'], exist_ok=True)
    if DOC['dir']:
        os.makedirs(DOC['dir'], exist_ok=True)
        return DOC['dir']
    base = os.path.join(DOC['root'], f'DOC_{datetime.datetime.now():%Y%m%d_%H%M%S}')
    i = 1
    while True:
        folder = base if i == 1 else f'{base}_{i}'
        try:
            os.mkdir(folder)
            DOC['dir'] = folder
            return folder
        except FileExistsError: i += 1


def doc_new():
    """Chiude la bozza. Le pagine restano nella loro cartella, anche se il manifest era danneggiato."""
    _doc_load()
    try:
        if DOC['broken']: _doc_move_file(DOC['path'], DOC['path'] + '.damaged')
        else: os.remove(DOC['path'])
    except FileNotFoundError:
        pass
    DOC.update(dir=None, pages=[], turns={}, vuote=0, resume=False, broken=False, rev=_doc_rev())


def doc_rotate(i, k):
    _doc_ready()
    f, current = doc_page(i)
    if type(k) is not int or k not in (-1, 1, 2, 3): raise ValueError('Invalid rotation')
    turns = DOC['turns'].copy()
    turns[f] = (current + k) % 4
    return _doc_commit(DOC['pages'], turns)


def doc_move(i, to):
    _doc_ready()
    doc_page(i); doc_page(to)
    pages = DOC['pages'].copy()
    pages.insert(to, pages.pop(i))
    return _doc_commit(pages)


def _doc_move_file(f, target):
    dst = _posto_libero(target)
    try: os.replace(f, dst)
    except OSError:
        try: os.remove(dst)
        except OSError: log_line('documenti: ' + traceback.format_exc()[-300:])
        raise
    return dst


def doc_remove(i):
    """Sposta la pagina fra le tolte, se esiste ancora. Se la bozza non si salva la rimette al suo posto."""
    _doc_ready()
    f, _ = doc_page(i)
    pages = DOC['pages'].copy(); pages.pop(i)
    turns = DOC['turns'].copy(); turns.pop(f, None)
    dst = None
    try: os.stat(f, follow_symlinks=False)
    except FileNotFoundError: pass  # esclusione esplicita di una pagina mancante
    else:
        if os.path.islink(f) or not os.path.isfile(f): raise OSError('Not a document page')
        d = os.path.join(os.path.dirname(f), LY.doc_removed_dir()); os.makedirs(d, exist_ok=True)
        dst = _doc_move_file(f, os.path.join(d, os.path.basename(f)))
    try:
        return _doc_commit(pages, turns)
    except Exception:
        if dst: os.replace(dst, f)
        raise


def doc_undo():
    _doc_ready()
    return doc_remove(len(DOC['pages']) - 1) if DOC['pages'] else 0


def _doc_add(folder, raw, side='', scan=False):
    """Una pagina in memoria per volta. Solo il file importato per intero entra nella bozza."""
    used = set(DOC['pages'])
    added = []
    n = len(used)
    try:
        for img, dpi in raw:
            while True:
                n += 1
                dst = os.path.join(folder, LY.doc_page_name(n, side))
                if dst in used: continue                     # pagina mancante ancora in bozza
                try:
                    open(dst, 'xb').close()
                    break
                except FileExistsError: pass
            added.append(dst)
            if scan:
                engine.save_png(dst, img, np.full(img.shape[:2], 255, np.uint8), dpi)
            else:                                           # niente calibrazione dello scanner su file gia' pronti
                rgb = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
                upath.scrivi(dst, lambda p: rgb.save(p, 'PNG', dpi=(dpi, dpi)))
                del rgb
            del img
        if not added: raise ValueError('The file has no pages.')
        return _doc_commit(DOC['pages'] + added)
    except Exception:
        for f in added:
            try: os.remove(f)
            except OSError: log_line('documenti: ' + traceback.format_exc()[-300:])
        raise


def doc_import(raw):
    _doc_ready()
    new = not DOC['dir']
    folder = doc_dir()
    try: return _doc_add(folder, raw)
    except Exception:
        if new:
            DOC['dir'] = None
            try: os.rmdir(folder)
            except OSError: log_line('documenti: ' + traceback.format_exc()[-300:])
        raise


def export_pdf(files, progress=None):
    """(3.72) PDF in A4 dei file dati (percorsi, nell'ordine delle pagine) -> (percorso del PDF, pagine, saltati)"""
    import pdfout
    os.makedirs(DIR_EXPORT, exist_ok=True)
    out = os.path.join(DIR_EXPORT, f'SCN_{datetime.datetime.now():%Y%m%d_%H%M%S}.pdf')
    n, skipped = pdfout.write(out, files, title='SCN · ' + datetime.datetime.now().strftime('%Y-%m-%d'), producer='SCN', progress=progress)
    log_line(f'PDF: {n} pagine A4 in {out}' + (f' · saltati {len(skipped)}: {skipped[:5]}' if skipped else ''))
    return out, n, skipped


def _hq_on():
    return bool(QUALITY.get('bit16')) or int(QUALITY.get('passate') or 1) > 1


import concurrent.futures as _cf
_EXTRAS = _cf.ThreadPoolExecutor(1)               # copie a 16 bit e restaurate: dopo, mentre lo scanner va avanti


# (3.76) SCONTORNO IN PARALLELO. Lo scontorno di una foto non dipende dalle altre: lo fanno alcuni processi aiutanti
# (cutworker.py) mentre lo scanner fa la foto dopo, o tutti insieme quando le foto arrivano da una passata comune o da un
# file. Stesso codice del motore, quindi stesso risultato al pixel. Se gli aiutanti non partono, si fa come prima.
def _ram_gb():
    try:
        if os.name == 'nt':
            import ctypes
            class MS(ctypes.Structure):
                _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong), ('ullTotalPhys', ctypes.c_ulonglong),
                            ('ullAvailPhys', ctypes.c_ulonglong), ('ullTotalPageFile', ctypes.c_ulonglong),
                            ('ullAvailPageFile', ctypes.c_ulonglong), ('ullTotalVirtual', ctypes.c_ulonglong),
                            ('ullAvailVirtual', ctypes.c_ulonglong), ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
            m = MS(); m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 2 ** 30
        return os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2 ** 30
    except Exception:
        return 8.0


class _CutWorker:
    def __init__(self, threads=0):
        import subprocess
        py = sys.executable.replace('pythonw.exe', 'python.exe')
        env = dict(os.environ, SCN_CV_THREADS=str(threads or 0))
        self.p = subprocess.Popen([py, '-u', os.path.join(HERE, 'cutworker.py')], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, cwd=HERE, creationflags=NOWIN, env=env)

    def _read(self):
        import struct, pickle
        f = self.p.stdout
        hdr = f.read(8)
        if len(hdr) < 8: raise RuntimeError('cut helper closed')   # (5.01) testo in inglese
        size = struct.unpack('<Q', hdr)[0]
        buf = bytearray()
        while len(buf) < size:
            c = f.read(size - len(buf))
            if not c: raise RuntimeError('cut helper closed')   # (5.01)
            buf.extend(c)
        return pickle.loads(bytes(buf))

    def wait_ready(self):
        kind, v = self._read()
        if kind != 'ready': raise RuntimeError(str(v)[-300:])

    def run(self, job):
        import struct, pickle
        data = pickle.dumps(job, protocol=pickle.HIGHEST_PROTOCOL)
        self.p.stdin.write(struct.pack('<Q', len(data))); self.p.stdin.write(data); self.p.stdin.flush()
        kind, v = self._read()
        if kind != 'ok': raise RuntimeError(str(v)[-600:])
        return v

    def close(self):
        try: self.p.stdin.close()
        except Exception: pass


class CutPool:
    """Alcuni processi aiutanti gia' pronti (partono in sottofondo all'avvio). submit() -> future con (g, a, ang, LAST_CUT)."""

    def __init__(self):
        self.idle = queue.Queue()
        self.ready = 0
        self.size = 0
        self.lock = threading.Lock()
        self.exe = None
        self.pids = set()                         # i processi aiutanti di questo SCN: la pulizia dello scanner non li chiude

    def start(self, n=None):
        if self.exe is not None: return
        cpu = os.cpu_count() or 2
        if n is None:
            ram = _ram_gb()
            n = max(1, min(4, cpu - 1, int((ram - 3) // 2.5)))   # ~2.5 GB a testa nel caso peggiore (foto grandi a 16 bit)
        self.size = n
        self.exe = _cf.ThreadPoolExecutor(n, thread_name_prefix='scontorno')
        t0 = time.time()

        def boot(k):
            try:
                w = _CutWorker(max(1, cpu // n)); self.pids.add(w.p.pid); w.wait_ready()
                with self.lock: self.ready += 1
                self.idle.put(w)
                log_line(f'scontorno in parallelo: aiutante {k + 1}/{n} pronto in {time.time() - t0:.1f} s')
            except Exception:
                log_line('scontorno in parallelo: un aiutante non e\' partito, si continua senza: ' + traceback.format_exc()[-300:])
        for k in range(n):
            threading.Thread(target=boot, args=(k,), daemon=True).start()

    def available(self):
        return self.exe is not None and self.ready > 0

    def _run(self, args):
        w = self.idle.get()
        try:
            res = w.run({'args': args})
        except Exception:
            # un aiutante che si e' rotto non torna in coda: questo scontorno si rifa' qui, uguale
            with self.lock: self.ready -= 1
            w.close()
            log_line('scontorno in parallelo: aiutante perso, rifaccio qui: ' + traceback.format_exc()[-300:])
            return _cut_here(args)
        self.idle.put(w)
        return res

    def submit(self, args):
        if not self.available():
            f = _cf.Future()
            try: f.set_result(_cut_here(args))
            except Exception as e: f.set_exception(e)
            return f
        return self.exe.submit(self._run, args)

    def _run_job(self, job):
        w = self.idle.get()
        try:
            res = w.run(job)
        except Exception:
            with self.lock: self.ready -= 1
            w.close()
            log_line('scontorno in parallelo: aiutante perso, rifaccio qui: ' + traceback.format_exc()[-300:])
            return _job_here(job)
        self.idle.put(w)
        return res

    def submit_job(self, job):
        """(4.25) il motore con le regolazioni del laboratorio ({'fn': 'cut_engine', 'args', 'kw'}) -> future"""
        if not self.available():
            f = _cf.Future()
            try: f.set_result(_job_here(job))
            except Exception as e: f.set_exception(e)
            return f
        return self.exe.submit(self._run_job, job)


def _cut_by_choice(raw, dpi, prior, bg, contrast, whole=False):
    """(4.53) scontorno secondo la scelta CUT: on = il motore; off = il riquadro sul vetro com'e'; pezzi = pezzi strappati; vetro = tutto il vetro, raddrizzato (5.34)"""
    tg = QUALITY.get('taglio', 'on')
    if whole: return _whole_cut(raw)
    if tg == 'vetro': return _vetro_cut(raw, dpi)                  # (5.34) con qualunque formato: non serve la trasparenza
    if EXPORT.get('formato', 'png') not in ('png', 'tiff'):       # (4.54) JPEG / JXL: niente scontorno, lavoro inutile
        return _whole_cut(raw, 'cut off: JPEG output, the box as drawn on the glass')
    if tg == 'off': return _whole_cut(raw, 'cut off: the box as drawn on the glass')
    if tg in ('pezzi', 'instant'): return CUTPOOL.submit((raw, dpi, prior, bg, contrast, tg))              # (5.32) instant
    return CUTPOOL.submit((raw, dpi, prior, bg, contrast))


NON_DRITTO = 'not straightened: no paper edge or line clear enough to measure the angle'      # (5.34)


def riquadro_vetro(img):
    """(5.34) CUT > WHOLE: un riquadro solo, tutto il vetro"""
    h, w = img.shape[:2]
    return [{'rect': ((w / 2.0, h / 2.0), (float(w), float(h)), 0.0), 'on': True}]


def _vetro_cut(raw, dpi):
    """(5.34) CUT > WHOLE: la scansione intera, raddrizzata senza perdere niente (dritto.py). Se l'angolo non si misura con
    sicurezza, o qualcosa va storto, resta com'e' uscita dallo scanner, byte per byte"""
    import dritto
    t = time.time(); g = raw; r = {'gradi': None}; riga = ''
    try:
        r = dritto.misura(raw, dpi); a = r['gradi']
        if a is None: riga = 'angolo non misurabile, resta com\'e\''
        elif abs(a) < dritto.MIN: riga = f'gia\' dritto ({a:+.2f} gradi, da {r["da"]}, affidabilita\' {r["fiducia"]})'
        else:
            r['colore'] = dritto.colore(raw, dpi, r['coperchio']); g = dritto.gira(raw, a, r['colore'])
            riga = f'raddrizzato di {a:+.2f} gradi (da {r["da"]}, affidabilita\' {r["fiducia"]}), {raw.shape[1]}x{raw.shape[0]} -> {g.shape[1]}x{g.shape[0]} px, angoli BGR {r["colore"]}'
        riga += f' · {r["nota"]}'
    except Exception:
        log_line('vetro intero: ' + traceback.format_exc()[-400:]); g = raw; r = {'gradi': None}; riga = 'non raddrizzato (errore), resta com\'e\''
    a = r['gradi']; det = NON_DRITTO if a is None else 'already straight' if g is raw else 'straightened'
    f = _cf.Future()
    f.set_result((g, np.full(g.shape[:2], 255, np.uint8), 0.0 if g is raw else a,
                  {'mode': 'intera', 'tipo': {'codice': 'rettangolo', 'dettaglio': 'whole glass, nothing cut · ' + det},
                   'dritto': {'gradi': a, 'girato': g is not raw, 'lid': r.get('coperchio'), 'riga': riga}}, time.time() - t))
    return f


def vetro_16(raw16, raw, dr, dpi):
    """(5.34) i 16 bit della stessa scansione, girati uguale -> immagine o None"""
    if raw16.shape[:2] != raw.shape[:2]: return None
    if not dr['girato']: return raw16
    import dritto
    return dritto.gira(raw16, dr['gradi'], dritto.colore(raw16, dpi, dr['lid']))


def sedici_intera(raw16, raw, g, last):
    """(5.34) taglio spento (o file gia' ritagliato): la foto E' il riquadro com'e', senza trasformazione da rifare, e i 16 bit
    sono quelli della passata. Prima qui engine.cut_like non trovava niente da seguire e si salvavano solo gli 8 bit.
    Vale solo se la foto a 8 bit e' proprio la passata (lo stesso oggetto, non una copia ritoccata) e le misure coincidono."""
    if raw16 is None or g is not raw or (last or {}).get('mode') != 'intera' or (last or {}).get('_tr') is not None: return None
    return raw16 if raw16.shape[:2] == raw.shape[:2] else None


def _whole_cut(raw, why='already cropped (dropped file)'):
    """(4.24) foto trascinata gia' ritagliata: il 'taglio' e' tutta l'immagine (come uscirebbe dagli aiutanti)"""
    f = _cf.Future()
    f.set_result((raw, np.full(raw.shape[:2], 255, np.uint8), 0.0,
                  {'mode': 'intera', 'tipo': {'codice': 'rettangolo', 'dettaglio': why}}, 0.0))
    return f


def _has_bed(img, bg):
    """(4.24) attorno alla foto c'e' il vetro? Il bordo dell'immagine (1,5%) deve essere quasi tutto del colore del fondo"""
    try:
        h, w = img.shape[:2]; b = max(2, int(0.015 * min(h, w)))
        ring = np.concatenate([img[:b].reshape(-1, 3), img[-b:].reshape(-1, 3), img[:, :b].reshape(-1, 3), img[:, -b:].reshape(-1, 3)])
        lab = cv2.cvtColor(ring.reshape(1, -1, 3), cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
        return float((np.linalg.norm(lab - np.float32(bg), axis=1) < 18).mean()) > 0.6
    except Exception:
        return True


_CUT_HERE_LOCK = threading.Lock()


def _cut_here(args):
    with _CUT_HERE_LOCK:                          # LAST_CUT e' uno solo per processo
        t0 = time.time()
        g, a, ang = engine.straighten_and_cut(*args)
        return g, a, ang, dict(engine.LAST_CUT), time.time() - t0


def _job_here(job):
    """il lavoro del laboratorio fatto in questo processo (nessun aiutante disponibile)"""
    with _CUT_HERE_LOCK:
        t0 = time.time()
        g, a, ang, lc = engine.cut_engine(*job['args'], **job.get('kw', {}))
        return g, a, ang, lc, time.time() - t0


CUTPOOL = CutPool()


def _tiff_alpha(buf):
    """OpenCV scrive il quarto canale senza dire che e' trasparenza: aggiungo il tag ExtraSamples = 2 (alfa)."""
    import struct
    buf = bytearray(buf)
    bo = bytes(buf[:2])
    if bo not in (b'II', b'MM'): return bytes(buf)
    e = '<' if bo == b'II' else '>'
    ifd = struct.unpack(e + 'I', buf[4:8])[0]
    n = struct.unpack(e + 'H', buf[ifd:ifd + 2])[0]
    ents = [bytes(buf[ifd + 2 + 12 * i: ifd + 14 + 12 * i]) for i in range(n)]
    nxt = bytes(buf[ifd + 2 + 12 * n: ifd + 6 + 12 * n])
    if any(struct.unpack(e + 'H', x[:2])[0] == 338 for x in ents): return bytes(buf)
    ents.append(struct.pack(e + 'HHI', 338, 3, 1) + (struct.pack(e + 'H', 2) + b'\0\0'))
    ents.sort(key=lambda x: struct.unpack(e + 'H', x[:2])[0])
    while len(buf) % 2: buf.append(0)
    new_ifd = len(buf)
    buf += struct.pack(e + 'H', len(ents)) + b''.join(ents) + nxt
    buf[4:8] = struct.pack(e + 'I', new_ifd)
    return bytes(buf)


def _bit_nota(bn, img, bit, pmx):
    """(5.32) la profondita' di un fotogramma, detta com'e': bit per colore, o del grigio"""
    if not bn: return f'{48 if pmx > 255 else 24} bit'
    return '16-bit grey' + (f' ({bit} from the scanner)' if bit < 16 else '')


def _master_write(path, img16, a, dpi):
    try:
        import colour
        if img16.ndim == 3: img16 = colour.convert(img16, 'stampe')
    except Exception:
        colour = None
    a16 = a.astype(np.uint16) * 257
    if img16.ndim == 2:                                     # (5.32) bianco e nero: un canale solo (e la trasparenza, se c'e')
        import film
        film.write_tiff(path, img16 if (a == 255).all() else np.dstack([img16, a16]), dpi, icc=colour.icc_profile('grigio') if colour else None); return
    bgra = np.dstack([img16, a16])
    ok, buf = cv2.imencode('.tif', bgra, [cv2.IMWRITE_TIFF_XDPI, int(dpi), cv2.IMWRITE_TIFF_YDPI, int(dpi),
                                         cv2.IMWRITE_TIFF_RESUNIT, 2, cv2.IMWRITE_TIFF_COMPRESSION, 5])
    buf = _tiff_alpha(buf)
    data = colour.finish(buf, '.tif') if colour is not None else bytes(buf)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as fh: fh.write(data)
    os.replace(tmp, path)


ON_EXTRA = None                                   # server: avvisa la finestra che la copia restaurata e' pronta


def rest_summary(info):
    """riga breve per la finestra: cosa e' stato fatto davvero sulla copia restaurata"""
    out = []
    if info.get('esperto'): out.append('edited by hand')                          # (5.32)
    d = info.get('polvere')
    if d is not None:
        n = int(d.get('puntini', 0)); g = int(d.get('graffi', 0))
        out.append('dust: ' + (f'{n} speck' + ('s' if n != 1 else '') + (f', {g} scratch' + ('es' if g != 1 else '') if g else '') if (n or g) else 'none found'))
    c = info.get('colori')
    if c is not None:
        if c.get('tipo') == 'retro':
            out.append(f"restore: paper cleared, contrast x{c['guadagno']:.2f}")
        elif c.get('tipo') == 'carta':                                    # (5.08)
            out.append("restore: light touch (paper item)")
        elif c.get('tipo') == 'oggetto':                                  # (5.08)
            out.append(f"restore: light only (object), contrast x{c['guadagno']:.2f}")
        elif 'guadagno' in c:
            out.append(f"restore: B/W contrast x{c['guadagno']:.2f}")
        elif 'guadagni_bgr' in c:
            gm = max(c['guadagni_bgr']); out.append(f"restore: colour levels up to x{gm:.2f}" + (f", saturation x{c['saturazione']:.2f}" if c.get('saturazione', 1) > 1.01 else ''))
    return ' · '.join(out)


def restore_now(name, g8, g16, a, dpi, back=False):
    """(3.60) polvere e colori PRIMA di salvare: in SCANSIONI\\pronte va la foto pulita, l'originale com'e' uscito dallo
    scanner resta in SCANSIONI\\originali (con i puntini tolti segnati, per il confronto prima/dopo). -> (foto, riga)"""
    if not (QUALITY.get('polvere') or QUALITY.get('restauro')): return g8, None
    try:
        import restore
        t0 = time.time()
        src = g16 if g16 is not None else g8                    # a 16 bit i toni si spostano senza scalini
        if src.ndim == 2: src = cv2.cvtColor(src, cv2.COLOR_GRAY2BGR)
        info = {}; r = src
        if QUALITY.get('polvere'):
            d = {}; r = restore.dust(r, a, dpi, info=d, back=back); info['polvere'] = d
        if QUALITY.get('restauro'):
            d = {}; r = restore.fade(r, a, info=d, back=back); info['colori'] = d
        if g8.ndim == 2: r = cv2.cvtColor(r, cv2.COLOR_BGR2GRAY)
        out8 = (r >> 8).astype(np.uint8) if r.dtype == np.uint16 else r
        if back: _save_orig(name, g8, a, dpi)                      # retro: subito (puo' essere rinominato a mano poco dopo)
        else: _EXTRAS.submit(_save_orig, name, g8, a, dpi)         # l'originale si scrive dopo: lo scanner non aspetta
        pts = (info.get('polvere') or {}).pop('punti', [])
        summ = rest_summary(info)
        log_line(f'restaurata {name} in {time.time() - t0:.1f} s: {json.dumps(info, default=float)}')
        try:
            os.makedirs(DIR_ORIG, exist_ok=True)
            with open(os.path.join(DIR_ORIG, name + '.json'), 'w', encoding='utf-8') as fh:
                json.dump(dict(summary=summ, info=info, punti=pts, size=[int(out8.shape[1]), int(out8.shape[0])]), fh, default=float)
        except Exception: pass
        return out8, summ or 'restored'
    except Exception:
        log_line(f'restauro di {name}: ' + traceback.format_exc()[-500:])
        return g8, None


# ------------------------------------------------------------------ (4.69) pannello R: il restauro di una foto, a mano
import base64, shutil
# (5.32) MODALITA' ESPERTO (esperto.py) e pellicola nel pannello R: di TheTartalex (pull request #1), adattate
FILM_NOME = re.compile(r'R\d{4}_\d{2,3}')
def _film_reg_f(name): return os.path.join(DIR_ORIG, name + '.pellicola.json')


def _json_safe(path, d):
    upath.scrivi(path, json.dumps(d, default=float).encode('utf-8'))


def film_reg_save(name, tipo, v, dpi):
    """(5.32) i comandi della pellicola con cui e' stato convertito questo fotogramma: la modalita' esperto riparte da li'.
    M = la matrice di colour.convert di quel momento (spazio colore e calibrazione), None se non serviva"""
    try:
        import film
        sp = colour.SETTINGS.get('space', 'srgb'); M = None if tipo == 'bn' else colour.pipeline('diapo' if tipo == 'diapo' else 'negativo', sp)
        if name in nomi_load(): nomi_set({name: ''})                      # il nome scritto a mano era della foto di prima
        os.makedirs(DIR_ORIG, exist_ok=True)
        with FILE_LOCK:
            for p in (os.path.join(DIR_ORIG, name + x) for x in ('.json', '.tif', '.jpg', '.rete.png')):     # stesso nome di un fotogramma di prima: e' un'altra foto
                if os.path.exists(p):
                    os.makedirs(DIR_PRIMA, exist_ok=True); os.replace(p, os.path.join(DIR_PRIMA, f'{datetime.datetime.now():%Y%m%d_%H%M%S}_{os.path.basename(p)}'))
            _json_safe(_film_reg_f(name), dict(film.ritocchi(v), tipo=tipo, dpi=float(dpi), spazio=sp, M=None if M is None else np.asarray(M).tolist()))
    except Exception: log_line(f'comandi della pellicola di {name}: ' + traceback.format_exc()[-200:])


def film_reg(name, gray=False):
    """-> i comandi salvati con la scansione; 'noto' dice se ci sono (i fotogrammi di prima della 5.32 partono da zero)"""
    import film
    try:
        with open(_film_reg_f(name), encoding='utf-8') as fh: d = json.load(fh)
        return dict(d, **film.ritocchi(d), noto=True)
    except (OSError, ValueError, TypeError): pass
    t = (catalog_load().get(name[:5]) or {}).get('tipo')
    return dict(film.ritocchi({}), tipo='bn' if gray else t if t in ('colore', 'bn', 'diapo') else 'colore', noto=False)


def film_dir(name):
    """la cartella di un fotogramma: quella unica della pellicola, o quella vecchia del suo rullino se e' ancora li'"""
    v = os.path.join(DIR_PELLICOLA, name[:5])
    ce = lambda d: any(os.path.exists(os.path.join(d, name + x)) for x in ('.tif', '.jpg'))
    return v if not ce(DIR_PELLICOLA) and ce(v) else DIR_PELLICOLA


def rest_files(name):
    """(5.32) (dati del restauro, immagine di partenza) di una foto o di un fotogramma della pellicola. Coi dati, l'immagine di
    partenza e' SOLO quella in 'originali' (se manca non si lavora su una foto gia' ritoccata); senza, e' la foto com'e' adesso"""
    jo = os.path.join(DIR_ORIG, name + '.json'); d = DIR_ORIG if os.path.exists(jo) else None
    if FILM_NOME.fullmatch(name or ''):
        d = d or film_dir(name); t = os.path.join(d, name + '.tif')
        return jo, t if os.path.exists(t) else os.path.join(d, name + '.jpg')
    return jo, os.path.join(d or DIR_PRONTE, name + '.png')


def png8(p):
    """(5.34) un PNG a 8 bit -> (BGR, alpha, dpi o None, grigia): gli stessi pixel di PIL in meno di meta' del tempo (OpenCV); i tipi rari per la strada di PIL"""
    with Image.open(p) as im:
        dpi = im.info.get('dpi'); gray = im.mode in ('L', 'LA'); veloce = im.format == 'PNG' and im.mode in ('L', 'LA', 'RGB', 'RGBA') and 'transparency' not in im.info
    q = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_UNCHANGED) if veloce else None
    if q is None or q.dtype != np.uint8:
        with Image.open(p) as im: q = np.array(im.convert('RGBA'))
        return cv2.cvtColor(np.ascontiguousarray(q[..., :3]), cv2.COLOR_RGB2BGR), np.ascontiguousarray(q[..., 3]), dpi, gray
    if q.ndim == 2: return cv2.cvtColor(q, cv2.COLOR_GRAY2BGR), np.full(q.shape, 255, np.uint8), dpi, gray
    return (q, np.full(q.shape[:2], 255, np.uint8), dpi, gray) if q.shape[2] == 3 else (cv2.cvtColor(q, cv2.COLOR_BGRA2BGR), cv2.extractChannel(q, 3), dpi, gray)


def _rest_load(name):
    """l'originale (SCANSIONI\\originali, com'e' uscito dallo scanner) e i dati del suo restauro. (5.32) anche le foto senza
    restauro e i fotogrammi della pellicola, dal loro TIFF a 16 bit: l'originale e' la foto stessa, finche' non si applica qualcosa"""
    jo, po = rest_files(name)
    if not os.path.exists(po): return None
    rj = {}
    if os.path.exists(jo):
        with open(jo, encoding='utf-8') as fh: rj = json.load(fh)
    if FILM_NOME.fullmatch(name):
        import film
        g = cv2.imdecode(np.fromfile(po, np.uint8), cv2.IMREAD_UNCHANGED if po.endswith('.tif') else cv2.IMREAD_ANYCOLOR)
        if g is None: raise RuntimeError('this film frame cannot be read (is it still being saved?)')
        gray = g.ndim == 2; g = cv2.cvtColor(g, cv2.COLOR_GRAY2BGR) if gray else g[..., :3]; dpi = 0
        if po.endswith('.tif'): dpi = film.tiff_dpi(po) or 0
        else:
            with Image.open(po) as im: dpi = (im.info.get('dpi') or (0, 0))[0]
        return dict(g=np.ascontiguousarray(g), a=np.full(g.shape[:2], 255, np.uint8), dpi=float(dpi or 300), gray=gray, rj=rj, film=True, reg=film_reg(name, gray))
    g, a, dpi, gray = png8(po)
    return dict(g=g, a=a, dpi=float((dpi or (600, 600))[0]) or 600.0, gray=gray, rj=rj)


def rest_rete(name): return os.path.join(DIR_ORIG, name + '.rete.png')          # (5.32) la foto pulita dalla rete SCUNet, a 16 bit (di TheTartalex)


def rest_params(name, rj=None):
    """le regolazioni del restauro di questa foto: quelle scelte nel pannello R, se no quelle con cui e' stata fatta"""
    if rj is None:
        L = _rest_load(name); rj = L['rj'] if L else {}
    inf = rj.get('info') or {}
    p = {'polvere': 'polvere' in inf, 'forza': 1.0, 'tieni': [], 'aggiungi': [], 'restauro': 'colori' in inf, 'quanto': 1.0,
         'reg': {k: 0 for k in ('espo', 'contrasto', 'alte', 'ombre', 'bianchi', 'neri', 'temp', 'tinta', 'sat', 'vivid')}}   # (4.80)
    p.update({k: v for k, v in (rj.get('params') or {}).items() if k in p})
    if isinstance((rj.get('params') or {}).get('esperto'), dict): p['esperto'] = rj['params']['esperto']   # (5.32) modalita' esperto: la voce c'e' solo se usata
    return p


def _rest_clean(p, base):
    o = dict(base)
    try:
        if 'polvere' in p: o['polvere'] = bool(p['polvere'])
        if 'restauro' in p: o['restauro'] = bool(p['restauro'])
        if 'forza' in p: o['forza'] = round(float(np.clip(float(p['forza']), 0.3, 3.0)), 2)
        if 'quanto' in p: o['quanto'] = round(float(np.clip(float(p['quanto']), 0.0, 1.0)), 2)
        if 'tieni' in p: o['tieni'] = [[round(float(x), 1), round(float(y), 1)] for x, y in (p['tieni'] or [])[:600]]
        if 'aggiungi' in p: o['aggiungi'] = [[round(float(x), 1), round(float(y), 1), round(float(r), 1)] for x, y, r in (p['aggiungi'] or [])[:400]]
        if isinstance(p.get('reg'), dict):                 # (4.80) regolazioni a mano, tipo Lightroom
            rg = dict.fromkeys(o.get('reg') or {}, 0)      # (5.34) quello che arriva e' tutto: con RESET ALL ({}) tornavano i valori salvati, a schermo e nel file
            for k, v in p['reg'].items():
                if k in ('espo', 'contrasto', 'alte', 'ombre', 'bianchi', 'neri', 'temp', 'tinta', 'sat', 'vivid'):
                    lim = 3.0 if k == 'espo' else 100.0
                    rg[k] = round(float(np.clip(float(v or 0), -lim, lim)), 2)
            o['reg'] = rg
        if 'esperto' in p:                                 # (5.32)
            import esperto
            if isinstance(p['esperto'], dict): o['esperto'] = esperto.pulisci(p['esperto'])
            else: o.pop('esperto', None)
    except Exception:
        pass
    return o


_RC = {}                                          # (5.08) l'ultima foto del pannello R: originale, polvere tolta, restauro
_RC_LOCK = threading.RLock()                      # due anteprime insieme (cursore mosso veloce) non si pestano i piedi


def _rest_k0(name, p=None):
    jo, po = rest_files(name); th = _ruota_chiesta(name, p)       # (5.34) un angolo in prova: un'altra foto di partenza
    try: return jo, (name, po, os.path.getmtime(po) if th is None else (os.path.getmtime(po), th), os.path.getmtime(jo) if os.path.exists(jo) else 0)
    except OSError: return jo, (name, po, None, None)


def _rest_stadi(name, p):
    with _RC_LOCK: return _rest_stadi_(name, p)


def _rest_carica(name, p=None):
    """la foto di partenza in _RC, se non c'e' gia' (_RC_LOCK preso da chi chiama)"""
    jo, k0 = _rest_k0(name, p)                      # (5.32)
    if _RC.get('k0') != k0 and k0[3] and (_RC.get('k0') or ())[:3] == k0[:3]:      # (5.34) salvata una modifica: cambiano solo i suoi dati, la foto di partenza e' quella
        with open(jo, encoding='utf-8') as fh: _RC['L']['rj'] = json.load(fh)
        _RC['k0'] = k0
    if _RC.get('k0') != k0:
        th = _ruota_chiesta(name, p); _RC.clear(); L = _rest_load(name) if th is None else _dritto_foto(name, th)
        if L is None: raise RuntimeError('no original kept for this photo')
        _RC.update(k0=k0, L=L)
    return _RC['L']


def _rest_stadi_(name, p):
    """(5.08) i passaggi lenti del restauro (leggere l'originale, togliere la polvere, il restauro automatico) si fanno una
    volta sola e si ricordano per l'ultima foto aperta: muovendo "amount" o le regolazioni a mano si rifa' solo la miscela.
    Prima ogni movimento di un cursore rifaceva tutto sulla foto intera (polvere compresa): secondi ogni volta.
    -> (L, p, foto senza polvere, foto restaurata o None, info polvere, info restauro)"""
    import restore, copy
    L = _rest_carica(name, p); p = _dritto_punti(name, p, L)
    p = _rest_clean(p or {}, rest_params(name, L['rj']))
    back = LY.is_back(name)   # (5.03)
    ai = (p.get('esperto') or {}).get('ai') or 0; fr = rest_rete(name)
    if ai and (L.get('dritto') is not None or not os.path.exists(fr)): p['esperto']['ai'] = ai = 0             # la foto pulita non c'e' (piu'): non si promette una pulizia che manca
    ai = (ai, os.path.getmtime(fr)) if ai and os.path.exists(fr) else None     # (5.32) la foto pulita dalla rete, mischiata quanto si vuole
    kd = (bool(p['polvere']), p['forza'], json.dumps(p['tieni']), json.dumps(p['aggiungi']), ai)
    if _RC.get('kd') != kd:
        r = L['g']; d_ = None
        if ai:
            q = cv2.imdecode(np.fromfile(fr, np.uint8), cv2.IMREAD_UNCHANGED)
            if q is not None and q.shape == r.shape: r = _mischia(r, q, ai[0])
            del q
        if p['polvere']:
            d_ = {}; r = restore.dust(r, L['a'], L['dpi'], strength=p['forza'], info=d_, back=back, skip=p['tieni'], extra=p['aggiungi'], memo=None if ai else _RC.setdefault('memo', {}))
        _RC.update(kd=kd, rd=r, dinfo=d_, kf=None, rf=None, finfo=None, small={})
    if p['restauro'] and _RC.get('kf') != kd:
        f_ = {}; _RC.update(rf=restore.fade(_RC['rd'], L['a'], info=f_, back=back), finfo=f_, kf=kd)
    rf = _RC['rf'] if p['restauro'] else None
    return L, p, _RC['rd'], rf, copy.deepcopy(_RC['dinfo']), copy.deepcopy(_RC['finfo']) if rf is not None else None


def _mischia(r, q, quanto):
    """la foto e quella pulita dalla rete (16 bit), nella profondita' della foto"""
    import esperto
    q = q if r.dtype == np.uint16 else esperto.a8(q)
    return q if quanto >= 100 else cv2.addWeighted(r, 1 - quanto / 100.0, q, quanto / 100.0, 0)


def _rest_finish(r, rf, a, p, gray, info, ctx=None):
    """la miscela "amount" e le regolazioni a mano: veloci, si rifanno a ogni movimento (sulla foto intera o sull'anteprima).
    (5.32) ctx (modalita' esperto): L = la foto aperta, sc = quanto e' rimpicciolito il pezzo, e per un ritaglio dove si trova"""
    import restore
    if rf is not None and p['quanto'] > 0:
        r = rf if p['quanto'] >= 1 else cv2.addWeighted(r, 1 - p['quanto'], rf, p['quanto'], 0)
        if p['quanto'] < 1 and info.get('colori') is not None: info['colori']['quanto'] = p['quanto']
    elif 'colori' in info:
        del info['colori']
    e = p.get('esperto'); c = ctx if ctx is not None else {}; L = c.get('L') or {}; dpi = L.get('dpi') or 600
    if e and e.get('film') and L.get('reg'):                  # (5.32) i comandi della pellicola, cambiati dopo la scansione
        import film
        r0 = r; r = film.ritocca(r, L['reg'], e['film'], dpi, c.get('sc', 1.0) >= 1)
        if r is not r0: info['esperto'] = True
    rg = p.get('reg') or {}
    if any(float(v or 0) for v in rg.values()):
        r = restore.adjust(r, a, rg); info['regolazioni'] = {k: v for k, v in rg.items() if v}
    if e:                                                     # (5.32) modalita' esperto
        import esperto
        c['prima'] = r
        if not esperto.neutro(e):
            if e['retino']: c['passo'] = _retino_di(L)
            r = c['prima'] = esperto.fase1(r, a, e, dpi, c); r = esperto.fase2(r, e, c); info['esperto'] = True
    if gray: r = cv2.cvtColor(cv2.cvtColor(r, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    return r


def _retino_di(L):
    """(5.32) il passo del retino di stampa, misurato sulla foto intera e ricordato finche' e' aperta"""
    import esperto
    if 'retino' not in L: L['retino'] = esperto.passo_retino(L['g'], L['dpi']) if 'g' in L else 0.0
    return L['retino']


def rest_render(name, p):
    """il restauro con queste regolazioni, sull'originale -> (foto 8 bit, alpha, dpi, info, regolazioni, L)"""
    L, p, rd, rf, dinfo, finfo = _rest_stadi(name, p)
    info = {}
    if dinfo is not None: info['polvere'] = dinfo
    if finfo is not None: info['colori'] = finfo
    r = _rest_finish(rd, rf, L['a'], p, L['gray'], info, {'L': L})
    return r, L['a'], L['dpi'], info, p, L


def rest_su(g, a, dpi, p, gray=False, sc=1.0):
    """(5.33) le regolazioni di un preset su un'immagine qualunque in sRGB (i fotogrammi di ANIMATION), senza file: gli stessi passaggi del
    pannello R. sc = quanto e' rimpicciolita -> BGR 8 bit"""
    import restore, esperto, lut
    p = _rest_clean(p, {'polvere': False, 'forza': 1.0, 'tieni': [], 'aggiungi': [], 'restauro': False, 'quanto': 1.0, 'reg': {}}); info = {}
    if p['polvere']: g = restore.dust(g, a, dpi, strength=p['forza'], info={})
    rf = restore.fade(g, a, info={}) if p['restauro'] else None
    return esperto.a8(_rest_finish(g, rf, a, p, gray, info, {'L': {'g': g, 'dpi': dpi}, 'sc': sc, 'sp': 'srgb'}))


def _rest_16(name, p, L, rj=None):
    """(5.32) lo stesso restauro rifatto sul master a 16 bit: una curva ripida su 8 bit lascerebbe gli scalini. None se il
    master non c'e' (o non e' piu' questa foto). rj: i dati del restauro com'e' adesso nel file (copie a 16 bit)"""
    import restore, film
    m = os.path.join(DIR_MASTER, name + '.tif'); a = L['a']
    if not os.path.exists(m): return None
    try:
        g = film.tiff_grigio(m)                               # (di TheTartalex) il master in bianco e nero ha un canale solo
        if g is not None: g = cv2.cvtColor(np.ascontiguousarray(g if g.ndim == 2 else g[..., 0]), cv2.COLOR_GRAY2BGR)
        else:
            g = cv2.imdecode(np.fromfile(m, np.uint8), cv2.IMREAD_UNCHANGED)
            g = None if g is None or g.ndim != 3 else np.ascontiguousarray(g[..., :3])
        if g is None or g.dtype != np.uint16 or g.shape != L['g'].shape: return None
        s = max(1, int((g.shape[0] * g.shape[1] / 2e6) ** 0.5)); q = np.abs((g[::s, ::s] >> 8).astype(np.int32) - L['g'][::s, ::s])[a[::s, ::s] > 250]
        if not q.size or q.mean() > 1.0: return None                          # un altro taglio, o girata dopo
        ai = (p.get('esperto') or {}).get('ai') or 0; fr = rest_rete(name)
        if ai and os.path.exists(fr):
            q = cv2.imdecode(np.fromfile(fr, np.uint8), cv2.IMREAD_UNCHANGED)
            if q is not None and q.shape == g.shape: g = _mischia(g, q, ai)
            del q
        # il restauro fatto alla scansione (restore_now) lavora prima dello spazio colore, quello del pannello R sul file gia' convertito
        M = colour.pipeline('stampe') if rj and not rj.get('params') and not L['gray'] else None; sp = colour.SETTINGS.get('space', 'srgb')
        if M is not None: g = film._matrice(g, M, sp, True)
        back = LY.is_back(name)
        restore.FINE.on = True                                # niente gradini nella luminosita' (restore._lab)
        if p['polvere']: g = restore.dust(g, a, L['dpi'], strength=p['forza'], info={}, back=back, skip=p['tieni'], extra=p['aggiungi'])
        rf = restore.fade(g, a, info={}, back=back) if p['restauro'] else None
        g = _rest_finish(g, rf, a, p, L['gray'], {}, {'L': L, 'sp': 'srgb' if M is not None else None})
        return g if M is None else colour.convert(g, 'stampe')
    except Exception:
        log_line(f'pannello R {name}, 16 bit: ' + traceback.format_exc()[-300:]); return None
    finally: restore.FINE.on = False


def su_scuro(img, a, q):
    """(5.34) BGR 8 bit sul fondo scuro della finestra -> i byte di un jpeg"""
    if a.min() < 255:
        m = cv2.merge([a, a, a]); img = cv2.add(cv2.multiply(img, m, scale=1 / 255.0), cv2.multiply(np.full_like(img, 34), 255 - m, scale=1 / 255.0))
    return cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()


def _in_pagina(b): return 'data:image/jpeg;base64,' + base64.b64encode(b).decode()


def rest_try(name, p, w=1600, esp=None, orig=False):
    """anteprima per il pannello R: la foto restaurata (jpeg su fondo scuro, come il confronto) e i puntini.
    (5.08) la miscela e le regolazioni si fanno sull'anteprima, non sulla foto intera: il cursore risponde subito."""
    t0 = time.time(); esp = esp or {}; solo = esp.get('solo') == 'dett'      # (5.34) solo il riquadro ai pixel veri: l'anteprima non si rifa'
    with _RC_LOCK:
        L, p, rd, rf, dinfo, finfo = _rest_stadi(name, p)
        H0, W0 = L['g'].shape[:2]
        if solo and (_RC.get('small') or {}): w = max(next(iter(_RC['small']))[0])
        sc = min(1.0, float(w) / max(H0, W0)); size = (max(1, round(W0 * sc)), max(1, round(H0 * sc)))
        sm_ = _RC.setdefault('small', {})
        ks = (size, rf is not None)
        if ks not in sm_:
            rz = lambda x: x if sc >= 1 else cv2.resize(x, size, interpolation=cv2.INTER_AREA)
            sm_.clear(); sm_[ks] = (rz(rd), rz(rf) if rf is not None else None, rz(L['a']), rz(L['g']))
        sd, sf, sa, so = sm_[ks]
    info = {}
    if dinfo is not None: info['polvere'] = dinfo
    if finfo is not None: info['colori'] = finfo
    extra = {}; ctx = {'sc': size[0] / float(W0), 'L': L}
    if p.get('esperto'):                                      # (5.32) i tasti che guardano la foto e il dettaglio ai pixel veri
        import esperto
        if solo: return {'ok': True, 'dett': _esperto_dettaglio(p, esp.get('dett') or {}, L, rd, rf, sd, sf, sa)}
        extra = _esperto_azioni(name, p, esp or {}, L, sd, sf, sa, info, ctx)
        if isinstance((esp or {}).get('dett'), dict): extra['dett'] = _esperto_dettaglio(p, esp['dett'], L, rd, rf, sd, sf, sa)
    sm = _rest_finish(sd, sf, sa, p, L['gray'], info, ctx)
    if p.get('esperto'):
        extra['hist_in'] = _isto(esperto.a8(ctx['prima']), sa); extra['retino'] = round(ctx.get('passo') or 0, 2)
    if sm.dtype == np.uint16: sm = ((sm.astype(np.uint32) + 128) // 257).astype(np.uint8)
    if so.dtype == np.uint16: so = (so >> 8).astype(np.uint8)
    if p.get('esperto') and (esp or {}).get('tagli'):         # dove il dettaglio e' perso: rosso = bianco pieno, blu = nero pieno
        hi, lo = sm.max(2) >= 254, sm.min(2) <= 1; sm = cv2.cvtColor(cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR); sm[hi] = (42, 51, 230); sm[lo] = (230, 90, 30)
    jpg = _in_pagina(su_scuro(sm, sa, 88))
    d_ = info.get('polvere') or {}
    # (4.80) istogramma della foto (dentro il taglio). (5.34) la mappa di dove e' cambiata non c'e' piu': con un cambio su tutta la foto era un foglio giallo
    am = sa > 200
    hist = {}
    if am.sum() > 100:
        for k_, v_ in _isto(sm, sa).items(): hist[k_] = np.add.reduceat(v_, np.arange(0, 256, 4)).tolist()
    import lut; lut.scalda()
    if orig: extra['orig'] = _in_pagina(su_scuro(so, sa, 88))              # (5.34) cambiato l'angolo: anche il "prima" e' della foto girata
    return {'ok': True, 'img': jpg, 'params': p, 'hist': hist,
            'punti': d_.get('punti', []), 'tenuti': d_.get('tenuti', []), 'aggiunti': d_.get('aggiunti', []),
            'size': [int(W0), int(H0)], 'dpi': L['dpi'], 'info': {k: v for k, v in info.items()},
            'summary': rest_summary(info), 'secs': round(time.time() - t0, 2), **extra}


_PROV = _OD()                 # (5.34) gli ultimi elenchi di provini: stessa foto, stessi valori, stessi LUT


def _rest_mini(name, p, lato):
    """(5.34) la foto dei provini, gia' piccola: (L, p, senza polvere, restaurata, alpha). Se l'anteprima non ha ancora finito di togliere la polvere (secondi, su una
    foto grande) non si aspetta: a questa misura un puntino non si vede, e il restauro si fa su una copia ridotta"""
    import restore
    while True:
        if _RC_LOCK.acquire(timeout=0.02):
            try: _rest_carica(name, p); c = dict(_RC); break
            finally: _RC_LOCK.release()
        c = dict(_RC)
        if 'L' in c and c.get('k0') == _rest_k0(name, p)[1]: break
    L = c['L']; p1 = p; p = _dritto_punti(name, p, L); p = _rest_clean(p or {}, rest_params(name, L['rj'])); H, W = L['g'].shape[:2]
    rz = lambda z, m: None if z is None else z if m >= max(z.shape[:2]) else cv2.resize(z, (max(1, round(z.shape[1] * m / max(z.shape[:2]))), max(1, round(z.shape[0] * m / max(z.shape[:2])))), interpolation=cv2.INTER_AREA)
    kd = (bool(p['polvere']), p['forza'], json.dumps(p['tieni']), json.dumps(p['aggiungi']), None)
    if c.get('kd') == kd and (not p['restauro'] or c.get('kf') == kd): rd, rf = c['rd'], c['rf'] if p['restauro'] else None; a = L['a']      # gli stadi dell'anteprima ci sono gia'
    elif (p.get('esperto') or {}).get('ai'):                    # la foto pulita con l'AI e' un altro file: ci pensano gli stadi
        L, p, rd, rf, _d, _f = _rest_stadi(name, p1); a = L['a']
    else:
        rd, a = rz(L['g'], 900), rz(L['a'], 900); rf = restore.fade(rd, a, info={}, back=LY.is_back(name)) if p['restauro'] else None
    return L, p, rz(rd, lato), rz(rf, lato), rz(a, lato), min(1.0, lato / max(H, W))


def rest_provini(name, p, nomi, lato=170):
    """(5.33) la foto aperta con ognuno di questi rullini / LUT, piccola -> {nome: jpeg}"""
    import esperto, lut
    chi = (_rest_k0(name, p)[1], json.dumps(p, sort_keys=True, default=float), tuple(nomi), lato, lut.spazio(), lut.firma())
    if chi in _PROV: _PROV.move_to_end(chi); return _PROV[chi]
    L, p, rd, rf, a, k = _rest_mini(name, p, lato); e = p.setdefault('esperto', esperto.base()); e.update(lut=None, nitidezza=0)
    r = esperto.a16(_rest_finish(rd, rf, a, p, False, {}, {'L': L, 'sc': k})); o = {}
    for n, q in lut.tanti(r, nomi, lut.spazio()):
        q = esperto.a8(q)
        if L['gray']: q = cv2.cvtColor(cv2.cvtColor(q, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        o[n] = _in_pagina(su_scuro(q, a, 84))
    _PROV[chi] = o
    while len(_PROV) > 6: _PROV.popitem(last=False)
    return o


def _isto(img, a):
    am = (a > 200).astype(np.uint8)
    f = lambda c: cv2.calcHist([c], [0], am, [256], [0, 256]).ravel().astype(int).tolist()
    return dict(b=f(img[..., 0]), g=f(img[..., 1]), r=f(img[..., 2]), l=f(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)))


def _bianco_neutro(p, esp, L, sd, sf, sa):
    """(5.34) il punto toccato era bianco o grigio: temperatura e tinta (della pellicola, o di COLOUR) si spostano finche' esce neutro ALLA FINE della catena; se non
    bastano, il resto ai livelli. Cambia p e -> ('neutro_no', perche', 0) | ('neutro', croma prima, dopo) | ('neutro_meno', prima, dopo, fascia, 'niente' | 'carta' | '')"""
    import esperto, copy
    e = p['esperto']; no = lambda perche: ('neutro_no', perche, 0); pel = bool(e.get('film') and L.get('reg'))
    if L['gray'] or (L.get('reg') or {}).get('tipo') == 'bn': return no('bn')
    try: x, y = float(esp.get('x')), float(esp.get('y'))
    except (TypeError, ValueError, OverflowError): return no('fuori')
    if not (math.isfinite(x) and math.isfinite(y)): return no('fuori')
    H, W = sa.shape[:2]; R = max(3, round(max(H, W) / 400)); px, py = int(np.clip(x, 0, 1) * (W - 1)), int(np.clip(y, 0, 1) * (H - 1)); k = min(1.0, 400.0 / max(H, W))
    if sa[max(0, py - R):py + R + 1, max(0, px - R):px + R + 1].min() < 200: return no('fuori')
    z16 = lambda z, f: None if z is None else esperto.a16(np.ascontiguousarray(f(z))); qui = lambda z: z[max(0, py - R):py + R + 1, max(0, px - R):px + R + 1]; piccola = lambda z: z if k >= 1 else cv2.resize(z, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    Q, T = [(z16(sd, f), z16(sf, f), np.ascontiguousarray(f(sa))) for f in (qui, piccola)]; dentro = T[2] > 250
    base = dict(e, occhi=[], **{v: 0 for v in ('rumore', 'rumore_col', 'ai', 'nitidezza', 'retino', 'carta', 'inchiostro')})      # si misura solo il colore
    def coi(v, liv):                                          # i parametri con questi cursori e questi livelli
        t = {'temp': v[0], 'tinta': v[1]}; return dict(p, reg=p['reg'] if pel else dict(p['reg'], **t), esperto=dict(base, livelli=liv, film=dict(e['film'], **t) if pel else e.get('film')))
    def esce(z, v, liv, c=None): return _rest_finish(*z, coi(v, liv), False, {}, dict({'L': L, 'sc': .5}) if c is None else c).astype(np.float32) / 65535
    punto = lambda v, liv: esperto.lab_di(esce(Q, v, liv).mean((0, 1))); croma = lambda v, liv: float(np.hypot(*punto(v, liv)[1:])); toni = lambda v, liv: esperto.lab_di(esce(T, v, liv))[dentro]
    s = e['film'] if pel else p['reg']; da = float(s.get('temp') or 0), float(s.get('tinta') or 0); L0 = e['livelli']; c = esce(Q, da, L0).mean((0, 1))
    if c.min() < .02: return no('nero')
    if c.max() > .992: return no('bruciato')
    c0 = croma(da, L0); fermo = ('neutro', round(c0, 2), round(c0, 2))
    if c0 <= esperto.GRIGIO: return fermo
    a = esperto.cerca_neutro(lambda t, ti: punto((t, ti), L0)[1:], da, *((.99, .01) if pel else (99, .1))); L1, c1 = L0, croma(a, L0)
    if c1 > 1.5:                                              # cursori a fondo corsa (una stampa virata, un negativo non convertito): il resto ai livelli
        t = {'L': L, 'sc': .5}; esce(Q, a, L0, t); q = dict(e, livelli=copy.deepcopy(L0)); esperto.contagocce(np.full((5, 5, 3), esperto.a16(t['prima']).mean((0, 1)) + .5, np.uint16), .5, .5, q, 'grigio'); c2 = croma(a, q['livelli'])
        if c2 < c1: L1, c1 = q['livelli'], c2
    if c0 - c1 < .3: return fermo                             # di piu' non si puo': un altro clic non sposta niente
    f = esperto.con_freno(da, a, .01 if pel else .1, lambda v: toni(v, L0), punto(da, L0), lambda v: croma(v, L0), toni(a, L1)); esito = ('neutro', round(c0, 2), round(c1, 2))
    if f:
        if f[2] == 'niente': return ('neutro_meno',) + fermo[1:] + f[1:]
        a, L1 = f[0], L0; c1 = croma(a, L0); esito = ('neutro', round(c0, 2), round(c1, 2)) if c1 <= esperto.GRIGIO else ('neutro_meno', round(c0, 2), round(c1, 2)) + f[1:]
    s.update(temp=round(a[0], 2), tinta=round(a[1], 2)); e['livelli'] = L1; return esito


def _esperto_azioni(name, p, esp, L, sd, sf, sa, info, ctx):
    """(5.32) i tasti della modalita' esperto che guardano la foto: automatici, contagocce, occhi rossi. Cambiano p['esperto']"""
    import esperto
    e = p['esperto']; az = esp.get('azione') or ''; out = {}
    if not e['tipo']:                                             # gli strumenti giusti per l'immagine, finche' non li sceglie chi usa SCN
        t = (info.get('colori') or (L['rj'].get('info') or {}).get('colori') or {}).get('tipo')
        e['tipo'] = 'negativo' if L.get('film') else 'testo' if t in ('retro', 'carta') or LY.is_back(name) else 'foto'
    if L.get('reg') is not None:
        import film
        if not e['film']: e['film'] = film.ritocchi(L['reg'])      # aprendo il fotogramma: i valori della scansione
        out['reg'] = dict(film.ritocchi(L['reg']), tipo=L['reg'].get('tipo'), noto=L['reg'].get('noto'))
    if not az: return out
    if az == 'bianco_neutro': out['msg'] = _bianco_neutro(p, esp, L, sd, sf, sa); return out      # (5.34)
    x, y = (float(np.clip(float(esp.get(k) or 0), 0, 1)) for k in 'xy')
    def prima():
        c = dict(ctx); _rest_finish(sd, sf, sa, p, L['gray'], {}, c); return c['prima']
    if az in ('auto', 'canali'): esperto.auto_livelli(prima(), sa, e, az == 'canali')
    elif az in ('nero', 'grigio', 'bianco'): esperto.contagocce(prima(), x, y, e, az)
    elif az == 'occhi':
        n, o = esperto.trova_occhi(L['g']); vecchi = [q for q in e['occhi'] if not any(abs(q[0] - v[0]) + abs(q[1] - v[1]) < v[2] * 2 for v in o)]
        e['occhi'] = vecchi + o; out['msg'] = ('red_found', len(o), n)
    elif az == 'occhio':
        H, W = L['g'].shape[:2]; x, y = x * W, y * H
        gia = [q for q in e['occhi'] if (q[0] - x) ** 2 + (q[1] - y) ** 2 <= max(q[2] * 1.6, W / 160.0) ** 2]
        if gia: e['occhi'] = [q for q in e['occhi'] if q not in gia]          # un altro clic: lo si lascia com'era
        else:
            q = esperto.occhio_a_mano(L['g'], x, y)
            if q: e['occhi'].append(q)
            else: out['msg'] = ('red_none', 0, 0)
    return out


def _esperto_dettaglio(p, d, L, rd, rf, sd, sf, sa):
    """(5.32) un pezzo della foto ai suoi pixel veri, con le regolazioni di adesso: rumore e nitidezza si giudicano solo cosi'"""
    import esperto
    n = lambda k, v: float(d[k]) if isinstance(d.get(k), (int, float)) else v
    H, W = L['g'].shape[:2]; w, h = min(W, int(np.clip(n('w', 480), 120, 900))), min(H, int(np.clip(n('h', 300), 80, 700)))
    x0, y0 = int(np.clip(n('x', .5) * W - w / 2, 0, W - w)), int(np.clip(n('y', .5) * H - h / 2, 0, H - h)); m = 48
    X0, Y0, X1, Y1 = max(0, x0 - m), max(0, y0 - m), min(W, x0 + w + m), min(H, y0 + h + m); q = lambda z: None if z is None else np.ascontiguousarray(z[Y0:Y1, X0:X1])
    c = {'sc': 1.0, 'L': L, 'ox': X0, 'oy': Y0, 'box': (X0 / W, Y0 / H, (X1 - X0) / W, (Y1 - Y0) / H)}
    if p['esperto']['carta']: c['fondo'] = esperto._fondo(sd, sa)
    r = esperto.a8(_rest_finish(q(rd), q(rf), q(L['a']), p, L['gray'], {}, c))[y0 - Y0:y0 - Y0 + h, x0 - X0:x0 - X0 + w]
    ok, enc = cv2.imencode('.jpg', r, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return 'data:image/jpeg;base64,' + base64.b64encode(enc.tobytes()).decode()


def rest_tile(name, p, d):
    """(5.32) lo zoom del pannello R: il pezzo che si sta guardando, prima e dopo, ai pixel veri (o ridotto a "max" pixel per
    lato), con le regolazioni di adesso. L'anteprima intera e' ridotta: ingrandita si vedrebbe sgranata. x, y, w, h in pixel della foto"""
    import esperto
    with _RC_LOCK:
        L, p, rd, rf, _d, _f = _rest_stadi(name, p); e = p.get('esperto') or {}
        fondo = None
        if e.get('carta'):
            k = min(1.0, 1600.0 / max(L['g'].shape[:2])); rz = lambda z: z if k >= 1 else cv2.resize(z, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
            fondo = esperto._fondo(rz(rd), rz(L['a']))
    H, W = L['g'].shape[:2]; n = lambda k, v: float(d[k]) if isinstance(d.get(k), (int, float)) and math.isfinite(d[k]) else float(v)
    x0, y0 = int(np.clip(n('x', 0), 0, W - 1)), int(np.clip(n('y', 0), 0, H - 1))
    x1, y1 = int(np.clip(math.ceil(n('x', 0) + n('w', W)), x0 + 1, W)), int(np.clip(math.ceil(n('y', 0) + n('h', H)), y0 + 1, H))
    sc = min(1.0, float(np.clip(n('max', 2000), 200, 3000)) / max(x1 - x0, y1 - y0)); m = int(math.ceil(48 / sc))     # un po' di bordo: rumore e nitidezza guardano i vicini
    X0, Y0, X1, Y1 = max(0, x0 - m), max(0, y0 - m), min(W, x1 + m), min(H, y1 + m); size = (max(1, round((X1 - X0) * sc)), max(1, round((Y1 - Y0) * sc)))
    def q(z):
        if z is None: return None
        z = np.ascontiguousarray(z[Y0:Y1, X0:X1]); return z if sc >= 1 else cv2.resize(z, size, interpolation=cv2.INTER_AREA)
    c = {'sc': sc, 'L': L, 'ox': X0, 'oy': Y0, 'box': (X0 / W, Y0 / H, (X1 - X0) / W, (Y1 - Y0) / H)}
    if fondo is not None: c['fondo'] = fondo
    a = q(L['a']); o = esperto.a8(q(L['g'])); r = esperto.a8(_rest_finish(q(rd), q(rf), a, p, L['gray'], {}, c))
    i0, j0 = round((y0 - Y0) * sc), round((x0 - X0) * sc); i1, j1 = i0 + max(1, round((y1 - y0) * sc)), j0 + max(1, round((x1 - x0) * sc))
    al = (a[i0:i1, j0:j1, None].astype(np.float32) / 255)
    def out(z):
        z = z[i0:i1, j0:j1, :3]
        if al.min() < 1: z = (z * al + 34 * (1 - al) + .5).astype(np.uint8)          # lo stesso fondo scuro dell'anteprima
        return 'data:image/jpeg;base64,' + base64.b64encode(cv2.imencode('.jpg', z, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()).decode()
    return {'ok': True, 'x': x0, 'y': y0, 'w': x1 - x0, 'h': y1 - y0, 'size': [int(W), int(H)], 'img': out(r), 'orig': out(o)}


def _rest_niente(p, L):
    """(5.32) con queste regolazioni la foto e' proprio quella di partenza?"""
    e = p.get('esperto')
    if p['polvere'] or p['restauro'] or any(float(v or 0) for v in (p.get('reg') or {}).values()): return False
    if not e: return True
    import esperto, film
    return esperto.neutro(e) and (not e.get('film') or not L.get('reg') or film.ritocchi(e['film']) == film.ritocchi(L['reg']))


def _copia_safe(src, dst):
    """copia accanto e poi prende il nome vero: una copia a meta' non sembra mai l'originale"""
    try: shutil.copy2(src, dst + '.scn_tmp'); os.replace(dst + '.scn_tmp', dst)
    finally:
        if os.path.exists(dst + '.scn_tmp'): os.remove(dst + '.scn_tmp')


def _json_via(name):
    os.makedirs(DIR_PRIMA, exist_ok=True); jo = os.path.join(DIR_ORIG, name + '.json')
    if os.path.exists(jo): os.replace(jo, os.path.join(DIR_PRIMA, f"{name}_{datetime.datetime.now():%Y%m%d_%H%M%S}{LY.backup_suffix('manual')}.json"))


def _rest_dati(rj, info, p, r):
    """i dati del restauro di una foto, da scrivere accanto al suo originale"""
    d_ = info.get('polvere') or {}
    if not info.get('esperto'): p = {k: v for k, v in p.items() if k != 'esperto'}     # livelli, curve e il resto non toccati: non si scrivono
    return dict(rj, summary=rest_summary(info) or 'restored', info={k: {kk: vv for kk, vv in v.items() if kk not in ('punti', 'tenuti', 'aggiunti')} if isinstance(v, dict) else v for k, v in info.items()},
                punti=d_.get('punti', []), size=[int(r.shape[1]), int(r.shape[0])], params=p)


def _rest_apply_film(name, p):
    """(5.32) un fotogramma della pellicola: TIFF a 16 bit e JPG rifatti, con lo stesso profilo colore e gli stessi dpi. La prima
    volta l'originale (TIFF e JPG, byte per byte) va in 'originali'; con tutto a zero torna al suo posto. FILE_LOCK preso da
    chi chiama, dopo che i TIFF in coda sono stati scritti."""
    import film
    r, a, dpi, info, p, L = rest_render(name, p)
    jo = os.path.join(DIR_ORIG, name + '.json'); d = film_dir(name); ce = os.path.exists(jo)
    tif, jpg = os.path.join(d, name + '.tif'), os.path.join(d, name + '.jpg'); og = lambda f: os.path.join(DIR_ORIG, os.path.basename(f))
    if _rest_niente(p, L):
        if ce:
            for f in (jpg, tif):                              # il TIFF per ultimo: finche' e' in 'originali' si puo' riprovare
                if os.path.exists(og(f)): os.replace(og(f), f)
            _json_via(name); log_line(f'pannello R: fotogramma {name} tornato com\'era')
        return {'ok': True, 'name': name, 'summary': '', 'path': jpg}
    if not ce:
        os.makedirs(DIR_ORIG, exist_ok=True)
        for f in (tif, jpg):
            if os.path.exists(f): _copia_safe(f, og(f))
        _json_safe(jo, dict(summary='', info={}, punti=[], size=[int(r.shape[1]), int(r.shape[0])], senza=True)); L['rj'] = {'senza': True}
    out = cv2.cvtColor(r, cv2.COLOR_BGR2GRAY) if L['gray'] else r
    if os.path.exists(og(tif)):
        film.write_tiff(tif, np.ascontiguousarray(out if out.ndim == 2 else out[..., ::-1]), dpi, icc=colour.read_icc(og(tif)))
    icc = colour.read_icc(og(jpg) if os.path.exists(og(jpg)) else og(tif))
    b = cv2.imencode('.jpg', (out >> 8).astype(np.uint8) if out.dtype == np.uint16 else out, [cv2.IMWRITE_JPEG_QUALITY, 95])[1]   # come film_rotate
    b = colour.jpeg_set_dpi(b, dpi); _write_safe(jpg, colour.jpeg_with_icc(b, icc) if icc else b)
    rj = _rest_dati(L['rj'], info, p, r); _json_safe(jo, rj)
    log_line(f'pannello R: fotogramma {name} rifatto a mano')
    return {'ok': True, 'name': name, 'summary': rj['summary'], 'path': jpg}


# ------------------------------------------------------------------ (5.34) RADDRIZZARE DALLA FINESTRA EDIT
# L'angolo e' quello del laboratorio ("05 rotation", tagli[nome]['ruota']): qui lo si cambia mentre si ritocca la foto. Non si gira mai la
# foto gia' tagliata: il taglio del motore (la parte lenta) si fa una volta e si tiene, e per ogni angolo i pixel si riprendono dalla
# grezza con una trasformazione sola (engine.cut_post). La pagina manda l'angolo dentro le regolazioni: 'ruota' = l'angolo chiesto, 'da' =
# l'angolo della foto su cui sono segnati i punti a mano (puntini, occhi rossi), che vengono riportati al loro posto. Senza 'ruota', o
# con l'angolo che la foto ha gia', EDIT lavora come prima, sul file.
_DR = {}                                          # la foto che si sta raddrizzando: grezza, taglio del motore, verso
_DR_LOCK = threading.RLock()
DRITTO_NO = {'film': 'Film frames cannot be straightened here: they are not cut from a photo on the glass.',
             'grezza': 'The raw scan of this photo is not there any more, and SCN always cuts from the raw scan.',
             'arrivata': 'This file arrived already cropped: there is no scan of the glass to cut it from again.',
             'intera': 'This picture is the whole glass, not cut (CUT > WHOLE): there is no cut to turn.',
             'spento': 'This photo was scanned with CUT off: there is no cut to turn.',
             'altra': 'The raw scan with this name is a different picture, so SCN does not cut it again.',
             'vecchia': 'SCN keeps no untouched copy of this photo, so it cannot cut it again from here.'}


def ruota_di(name):
    """i gradi della rotazione fine che la foto ha adesso (gli stessi del laboratorio)"""
    try: return float(engine.tune_clean(tagli_load().get(name))['ruota'])
    except Exception: return 0.0


def dritto_stato(name):
    """-> {'ruota': gradi di adesso, 'puo': si puo' ritagliare di nuovo?, 'perche': se no, in parole semplici}"""
    no = lambda k: {'ruota': 0.0 if k == 'film' else ruota_di(name), 'puo': False, 'perche': DRITTO_NO[k]}
    if FILM_NOME.fullmatch(name or ''): return no('film')
    if not os.path.exists(os.path.join(DIR_GREZZE, LY.raw_name(name))): return no('grezza')
    if not os.path.exists(os.path.join(DIR_ORIG, name + '.json')) and os.path.exists(os.path.join(DIR_REST, name + '.json')): return no('vecchia')
    t = str((tipi_load().get(name) or {}).get('dettaglio', ''))
    for inizio, k in (('already cropped', 'arrivata'), ('whole glass', 'intera'), ('cut off', 'spento')):
        if t.startswith(inizio): return no(k)
    return {'ruota': ruota_di(name), 'puo': True, 'perche': ''}


def _ruota_chiesta(name, p):
    """l'angolo che la pagina sta provando, o None se e' quello che la foto ha gia' (o non se ne parla)"""
    v = p.get('ruota') if isinstance(p, dict) else None
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or FILM_NOME.fullmatch(name or ''): return None
    v = round(float(np.clip(v, -10, 10)), 2); return None if abs(v - ruota_di(name)) < 0.005 else v


def _dritto_tune(name, gradi=None):
    """(regolazioni salvate, le stesse col tipo scelto col RECUT di prima: quelle con cui si taglia davvero, come cutlab_open)"""
    t = engine.tune_clean(tagli_load().get(name))
    if gradi is not None: t['ruota'] = round(float(gradi), 2)
    v = dict(t); ch = (tipi_load().get(name) or {}).get('chiesto')
    if v['tipo'] == 'auto' and ch in engine.TIPI_FORZABILI: v['tipo'] = ch
    return t, v


def dritto_base(name):
    """la grezza, il taglio del motore e il verso di questa foto (_DR). La prima volta puo' volerci qualche secondo; poi ogni angolo e' svelto"""
    with _DR_LOCK:
        st = dritto_stato(name)
        if not st['puo']: raise RuntimeError(st['perche'])
        gp = os.path.join(DIR_GREZZE, LY.raw_name(name)); po = rest_files(name)[1]; final = os.path.join(DIR_PRONTE, name + '.png')
        s = os.stat(gp); _t, v = _dritto_tune(name); dpi = scan_dpi(name, final)
        kg = (name, s.st_size, s.st_mtime_ns, dpi, json.dumps(dict(v, ruota=0), sort_keys=True))
        if _DR.get('kg') != kg:
            _DR.clear(); raw = cv2.imdecode(np.fromfile(gp, np.uint8), cv2.IMREAD_COLOR)
            if raw is None: raise RuntimeError('raw scan unreadable')
            prior, bg, con, _how = _recut_prior(raw, dpi); fp = raw_fp(raw, dpi); ke = engine.tune_engine_key(v); base = cutmem_get(fp, ke)
            if base is None:
                r5 = CUTPOOL.submit_job({'fn': 'cut_engine', 'args': (raw, dpi, prior, bg, con), 'kw': {'tune': v, 'bozza': False}}).result(); base = r5[:4]
                log_line(f'EDIT, straighten {name}: taglio a piena risoluzione in {r5[4]:.1f} s'); cutmem_put(fp, ke, base)
            if base[0] is None or base[1] is None or min(base[0].shape[:2]) < 20: raise RuntimeError('the engine found no print in the raw scan')
            if base[3].get('_tr') is None: raise RuntimeError(DRITTO_NO['spento'])
            _DR.update(kg=kg, raw=raw, dpi=dpi, base=base, fp=fp, tr={})
        kf = os.stat(po).st_mtime_ns
        if _DR.get('kf') != kf:                               # il verso (girata a mano di un quarto?): dal taglio di adesso, non da quello nuovo, che puo' essere molto piu' storto
            g = _dritto_taglia(name, st['ruota'])[0]; k, sim = _match_k(cv2.cvtColor(g, cv2.COLOR_BGR2GRAY), cv2.cvtColor(png8(po)[0], cv2.COLOR_BGR2GRAY))
            if sim < RECUT_MIN_SIM: _DR.clear(); raise RuntimeError(DRITTO_NO['altra'])
            _DR.update(kf=kf, k=k, sim=sim)
        return _DR


def _dritto_taglia(name, gradi):
    """il taglio a quell'angolo, nel verso della grezza -> (foto, alpha). _DR_LOCK preso, base pronta"""
    t, v = _dritto_tune(name, gradi)
    if engine.tune_is_default(t): g, a = _DR['base'][:2]; tr = _DR['base'][3]['_tr']      # niente da aggiungere: e' il taglio del motore
    else: g, a, _ang, tr, _f = engine.cut_post(_DR['raw'], _DR['dpi'], _DR['base'], v)
    _DR['tr'][round(float(gradi), 2)] = (tr, a.shape[:2]); return g, a


def _dritto_foto(name, gradi):
    """la foto di partenza del pannello R (come _rest_load) tagliata a un altro angolo: nel file non c'e' ancora"""
    with _DR_LOCK:
        D = dritto_base(name); g, a = _dritto_taglia(name, gradi); k = D['k']; dpi = D['dpi']
    jo, po = rest_files(name); rj = {}
    if os.path.exists(jo):
        with open(jo, encoding='utf-8') as fh: rj = json.load(fh)
    with Image.open(po) as im: gray = im.mode in ('L', 'LA')
    g, a = engine.rotate_k(g, k), engine.rotate_k(a, k)
    if gray: g = cv2.cvtColor(engine.to_gray(g), cv2.COLOR_GRAY2BGR)
    else: g = colour.convert(g, 'stampe')                     # come engine.save_png: EDIT lavora sulla foto gia' nel suo spazio colore
    return dict(g=np.ascontiguousarray(g), a=np.ascontiguousarray(a), dpi=float(dpi), gray=gray, rj=rj, dritto=gradi)


def _dritto_mappa(name, pts, da, a):
    """punti (x, y in pixel) della foto all'angolo 'da' -> dove stanno all'angolo 'a'"""
    with _DR_LOCK:
        D = dritto_base(name); k = D['k'] % 4
        for q in (da, a):
            if round(q, 2) not in D['tr']: _dritto_taglia(name, q)
        (t0, (h0, w0)), (t1, (h1, w1)) = D['tr'][round(da, 2)], D['tr'][round(a, 2)]
    P = np.float64(pts).reshape(-1, 2); x, y = P[:, 0].copy(), P[:, 1].copy()
    if k == 1: x, y = y, h0 - 1 - x                            # via il quarto di giro della foto (engine.rotate_k)...
    elif k == 2: x, y = w0 - 1 - x, h0 - 1 - y
    elif k == 3: x, y = w0 - 1 - y, x
    q = engine._to_canvas(t1, engine._to_raw(t0, np.stack([x, y], 1))); x, y = q[:, 0], q[:, 1]
    if k == 1: x, y = h1 - 1 - y, x                            # ...e rimesso
    elif k == 2: x, y = w1 - 1 - x, h1 - 1 - y
    elif k == 3: x, y = y, w1 - 1 - x
    return np.stack([x, y], 1)


def _dritto_punti(name, p, L):
    """i puntini e gli occhi segnati a mano seguono la foto quando cambia l'angolo. Tornati all'angolo salvato sono quelli salvati"""
    if not isinstance(p, dict) or ('ruota' not in p and 'da' not in p): return p
    ora = ruota_di(name); a = L['dritto'] if L.get('dritto') is not None else ora; da = p.get('da'); da = float(da) if isinstance(da, (int, float)) else ora
    p = {k: v for k, v in p.items() if k not in ('ruota', 'da')}
    if abs(da - a) < 0.005: return p
    e = p.get('esperto') if isinstance(p.get('esperto'), dict) else None; mie = rest_params(name, L['rj']) if a == ora else {}
    def sposta(v, salvati):
        try: v = [[float(z) for z in x] for x in v]
        except (TypeError, ValueError): return v
        if not v: return v
        n = _dritto_mappa(name, [x[:2] for x in v], da, a); o = []
        for x, (nx, ny) in zip(v, n):
            s = next((s for s in salvati or [] if len(s) == len(x) and math.hypot(s[0] - nx, s[1] - ny) < 1.5), None)
            o.append(list(s) if s else [round(float(nx), 1), round(float(ny), 1)] + x[2:])
        return o
    for k in ('tieni', 'aggiungi'):
        if p.get(k): p[k] = sposta(p[k], mie.get(k))
    if e and e.get('occhi'): p['esperto'] = dict(e, occhi=sposta(e['occhi'], (mie.get('esperto') or {}).get('occhi')))
    return p


def _rest_uguali(p, q):
    """due regolazioni del pannello R che danno la stessa foto (i punti segnati a mano possono spostarsi di un pixel: vengono da conti)"""
    import esperto
    def f(p):
        e = p.get('esperto'); e = esperto.pulisci(dict(e, tipo='', film=None)) if e else None; occhi = (e or {}).get('occhi') or []
        if e and esperto.neutro(e): e = None
        if e:
            e = dict(e, occhi=[])
            if not e['nitidezza']: e['raggio'] = e['soglia'] = 0
        po = p['polvere']
        return ([bool(po), float(p['forza']) if po else 0, bool(p['restauro']), float(p['quanto']) if p['restauro'] else 0,
                 sorted((k, float(v)) for k, v in (p.get('reg') or {}).items() if float(v or 0)), e], [p['tieni'] if po else [], p['aggiungi'] if po else [], occhi])
    (a, x), (b, y) = f(p), f(q)
    return a == b and all(len(m) == len(n) and all(math.hypot(i[0] - j[0], i[1] - j[1]) < 2 and i[2:] == j[2:] for i, j in zip(m, n)) for m, n in zip(x, y))


def _png_com_e(path, img, a, dpi, icc):
    """la foto cosi' com'e' (gia' nel suo spazio colore) in un PNG con la trasparenza"""
    im = Image.fromarray(np.dstack([img, a]), 'LA') if img.ndim == 2 else Image.fromarray(cv2.cvtColor(np.dstack([img, a]), cv2.COLOR_BGRA2RGBA), 'RGBA')
    im.save(path, 'PNG', dpi=(dpi, dpi), compress_level=6, **({'icc_profile': icc} if icc else {}))


def _dritto_rimetti(src, tmp, final, texts):
    """la foto di allora (src) nel provvisorio tmp: byte per byte, o con i testi che il file ha adesso se nel frattempo sono cambiati"""
    with open(src, 'rb') as fh: b = fh.read()
    with open(final, 'rb') as fh: uguali = _png_texts(b) == _png_texts(fh.read())
    if uguali:
        with open(tmp, 'wb') as fh: fh.write(b)
        return
    with Image.open(src) as im:
        im.load(); im2 = im.copy(); dpi = im.info.get('dpi') or (600, 600); icc = im.info.get('icc_profile')
    im2.save(tmp, 'PNG', dpi=dpi, compress_level=6, **({'icc_profile': icc} if icc else {})); _retext(tmp, texts, float(dpi[0]), os.path.basename(final)[:-4])


def _dritto_storia(name, scrivi=None):
    """gli angoli che la foto ha gia' avuto, con i loro file in "before_recut" (accanto a loro): tornando a uno di quelli torna proprio quel file"""
    f = os.path.join(DIR_PRIMA, name + '__dritto.json')
    if scrivi is not None: return upath.scrivi_dati(f, scrivi[-20:])
    try:
        with open(f, encoding='utf-8') as fh: d = json.load(fh)
        return d if isinstance(d, list) else []
    except (OSError, ValueError): return []


def dritto_apply(name, p):
    """la foto ritagliata dalla grezza con l'angolo nuovo, insieme ai ritocchi scelti: una scrittura sola (recut_apply), coi file di prima in
    "before_recut" come per il laboratorio. Riportata a un angolo che aveva gia' avuto, con gli stessi ritocchi, torna il file di allora"""
    th = _ruota_chiesta(name, p); prima = ruota_di(name)
    r, _a, _d, info, pc, L = rest_render(name, p)                 # gli stessi conti dell'anteprima (di solito gia' fatti)
    import esperto
    rj = L['rj']; mie = rest_params(name, rj); ai = bool((mie.get('esperto') or {}).get('ai') or ((p.get('esperto') or {}).get('ai')))
    pari = _rest_uguali(pc, _dritto_punti(name, dict(mie, da=prima, ruota=th), L))
    with _DR_LOCK:
        D = dritto_base(name); dr = {k: D[k] for k in ('base', 'k', 'sim')}; chi = [D['fp'], D['kg'][4]]
    if not pari or rj.get('params'):                              # se no resta il restauro automatico della scansione: lo rifa' recut_apply
        if _rest_niente(pc, L) and (not rj or rj.get('senza')): dr['ritocchi'] = {'foto': None, 'dati': None}
        else:
            f = esperto.a8(r); f = np.ascontiguousarray(f[..., 0]) if L['gray'] else f
            dr['ritocchi'] = {'foto': f, 'dati': _rest_dati(rj or {'senza': True}, info, pc, r)}
    storia = _dritto_storia(name); resta = lambda n: os.path.join(DIR_PRIMA, n) if n else None
    for e in reversed(storia):
        try:
            if e['chi'] != chi or e['k'] != dr['k'] or abs(e['ruota'] - th) > 0.004 or not all(os.path.exists(resta(e[k])) for k in ('foto', 'orig', 'json') if e.get(k)): continue
            q = {}
            if e.get('json'):
                with open(resta(e['json']), encoding='utf-8') as fh: q = json.load(fh)
            if not _rest_uguali(pc, rest_params(name, q)): continue
            dr['torna'] = {'foto': resta(e['foto']), 'orig': resta(e.get('orig'))}
            if q: dr['ritocchi'] = {'foto': r, 'dati': q}
            else: dr['ritocchi'] = {'foto': None, 'dati': None}
            break
        except (KeyError, TypeError, OSError, ValueError): continue
    out = recut_apply(name, None, tune=_dritto_tune(name, th)[0], dritto=dr)
    if not out.get('ok'): raise RuntimeError(out.get('error') or 'not saved')
    with _DR_LOCK:                                                # il verso e' rimasto quello: non serve cercarlo di nuovo
        if (_DR.get('kg') or (None,))[0] == name: _DR['kf'] = os.stat(rest_files(name)[1]).st_mtime_ns
    b = lambda x: x if os.path.exists(os.path.join(DIR_PRIMA, x)) else None; n0 = f"{name}__{out['stamp']}"; o_ = n0 + LY.backup_suffix('orig')
    try: _dritto_storia(name, storia + [dict(ruota=prima, chi=chi, k=dr['k'], foto=n0 + '.png', orig=b(o_ + '.png'), json=b(o_ + '.json'))])
    except Exception: log_line('raddrizza, storia: ' + traceback.format_exc()[-300:])
    log_line(f'EDIT, straighten {name}: {prima:+.2f} -> {th:+.2f} gradi' + (' · tornato il file di allora' if dr.get('torna') else ''))
    s = (dr['ritocchi']['dati'] or {}).get('summary') if 'ritocchi' in dr else out.get('rest')
    return dict(out, rest=s or None, summary=s or '', recut=True, ruota=th, ai_via=ai)


def dritto_livella(name, gradi, p1, p2):
    """lo strumento LEVEL di EDIT: la linea e' in pixel della foto che si vede, girata di 'gradi' (il quarto di giro non conta: si cerca il piu' vicino)"""
    return _livella(float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1]), round(float(np.clip(float(gradi), -10, 10)), 2))


def dritto_via(name=None):
    """EDIT chiusa: la grezza e il taglio non restano in memoria"""
    with _DR_LOCK:
        if name is None or (_DR.get('kg') or (None,))[0] == name: _DR.clear()


def rest_apply(name, p):
    """il restauro scelto nel pannello R va in pronte al posto di quello di prima (la foto di prima resta in
    SCANSIONI\\scontorno_prima). L'originale non si tocca. Metadati e profilo colore del file restano gli stessi."""
    if FILM_NOME.fullmatch(name):                             # (5.32)
        with FILE_LOCK: return _rest_apply_film(name, p)
    if _ruota_chiesta(name, p) is not None: return dritto_apply(name, p)       # (5.34) un altro angolo: si ritaglia dalla grezza, una volta sola
    r, a, dpi, info, p, L = rest_render(name, p)
    final = os.path.join(DIR_PRONTE, name + '.png')
    # (5.32) foto salvata senza restauro: la prima volta l'originale e' quella in pronte; con tutto a zero torna al suo posto
    po, jo = os.path.join(DIR_ORIG, name + '.png'), os.path.join(DIR_ORIG, name + '.json')
    nuova = not os.path.exists(jo); torna = bool(L['rj'].get('senza')) and _rest_niente(p, L)
    if nuova and _rest_niente(p, L): return {'ok': True, 'name': name, 'summary': '', 'path': final}
    if nuova:
        with FILE_LOCK:
            os.makedirs(DIR_ORIG, exist_ok=True); os.makedirs(DIR_PRIMA, exist_ok=True)
            if os.path.exists(po): os.replace(po, os.path.join(DIR_PRIMA, f"{name}_{datetime.datetime.now():%Y%m%d_%H%M%S}{LY.backup_suffix('orig')}.png"))   # senza i suoi dati: non si sa di che foto e'
            _copia_safe(final, po)
            _json_safe(jo, dict(summary='', info={}, punti=[], size=[int(r.shape[1]), int(r.shape[0])], senza=True)); L['rj'] = {'senza': True}
    if info.get('esperto'):
        import esperto
        r16 = _rest_16(name, p, L); r = esperto.a8(r if r16 is None else r16)
    old = Image.open(final) if os.path.exists(final) else None
    icc = old.info.get('icc_profile') if old is not None else None
    from PIL import PngImagePlugin
    pinfo = PngImagePlugin.PngInfo()
    if old is not None:
        for k, v in (getattr(old, 'text', None) or {}).items():
            try: pinfo.add_itxt(k, str(v))
            except Exception: pass
        old.close()
    rgb = cv2.cvtColor(r, cv2.COLOR_BGR2RGB)
    im = Image.fromarray(np.dstack([rgb, a]), 'RGBA')
    if L['gray']: im = Image.merge('LA', [im.convert('L'), im.getchannel('A')])
    tmp = upath.accanto(final)
    im.save(tmp, 'PNG', dpi=(dpi, dpi), compress_level=6, pnginfo=pinfo, **({'icc_profile': icc} if icc else {}))
    with FILE_LOCK:
        if not os.path.exists(final):                         # (5.33) nel frattempo e' stata cancellata, o ha cambiato nome: non torna da sola
            os.remove(tmp); raise FileNotFoundError(final)
        if os.path.exists(final):
            os.makedirs(DIR_PRIMA, exist_ok=True)
            shutil.copy2(final, os.path.join(DIR_PRIMA, f"{name}_{datetime.datetime.now():%Y%m%d_%H%M%S}{LY.backup_suffix('manual')}.png"))
        if torna:                                             # (5.32) se nel frattempo i testi dentro il file non sono cambiati, e' l'originale byte per byte
            with open(final, 'rb') as f1, open(po, 'rb') as f2: uguali = _png_texts(f1.read()) == _png_texts(f2.read())
            if uguali: os.remove(tmp); os.replace(po, final)
            else: os.replace(tmp, final); os.replace(po, os.path.join(DIR_PRIMA, f"{name}_{datetime.datetime.now():%Y%m%d_%H%M%S}{LY.backup_suffix('orig')}.png"))
            _json_via(name); log_line(f'pannello R: {name} tornata com\'era')
            return {'ok': True, 'name': name, 'summary': '', 'path': final}
        upath.al_posto(tmp, final)
    rj = _rest_dati(L['rj'], info, p, r); _json_safe(jo, rj)   # (5.32)
    log_line(f'pannello R: {name} restauro rifatto a mano ({json.dumps({k: v for k, v in p.items() if k not in ("tieni", "aggiungi", "esperto")})}, '
             f'{len(p["tieni"])} puntini lasciati, {len(p["aggiungi"])} aggiunti)' + (' · esperto' if info.get('esperto') else ''))
    return {'ok': True, 'name': name, 'summary': rj['summary'], 'path': final}


def rename_orig(a_, b_):
    """(3.63) un retro cambia nome (abbinato a mano): anche il suo originale e i puntini segnati.
    (4.89) e anche la copia restaurata, il master a 16 bit, le regolazioni del laboratorio e il tipo di taglio: prima
    restavano col nome vecchio (un retro abbinato o diventato foto perdeva i suoi tocchi di pennello al recut dopo)"""
    for d_, suf in ((DIR_ORIG, '.png'), (DIR_ORIG, '.json'), (DIR_ORIG, '.rete.png'), (DIR_REST, '.png'), (DIR_REST, '.json'), (DIR_MASTER, '.tif')):
        src = os.path.join(d_, a_ + suf)
        if os.path.exists(src):
            try: os.replace(src, os.path.join(d_, b_ + suf))
            except OSError: log_line(f'copia {a_} -> {b_}: ' + traceback.format_exc()[-200:])
    for fn_, lk_ in ((TAGLI_FILE, _TAGLI_LOCK), (TIPI_FILE, None)):
        try:
            if lk_ is not None: lk_.acquire()
            try:
                with open(fn_, encoding='utf-8') as fh: d = json.load(fh)
            except Exception:
                d = None
            if d and a_ in d:
                d[b_] = d.pop(a_)
                with open(fn_ + '.tmp', 'w', encoding='utf-8') as fh: json.dump(d, fh, ensure_ascii=False, indent=0, sort_keys=True)
                os.replace(fn_ + '.tmp', fn_)
        except Exception:
            log_line(f'regolazioni {a_} -> {b_}: ' + traceback.format_exc()[-200:])
        finally:
            if lk_ is not None: lk_.release()


def _save_orig(name, g8, a, dpi):
    try:
        os.makedirs(DIR_ORIG, exist_ok=True)
        engine.save_png(os.path.join(DIR_ORIG, name + '.png'), g8, a, dpi)
    except Exception:
        log_line(f'originale di {name}: ' + traceback.format_exc()[-500:])


def _save_extras(name, g8, g16, a, dpi):
    """master a 16 bit (com'e' uscito dallo scanner, senza restauro): dopo, mentre lo scanner va avanti"""
    try:
        if g16 is not None:
            os.makedirs(DIR_MASTER, exist_ok=True)
            _master_write(os.path.join(DIR_MASTER, name + '.tif'), g16, a, dpi)
    except Exception:
        log_line(f'master di {name}: ' + traceback.format_exc()[-500:])

def _png_texts(buf):
    """(4.86) i testi di un PNG (tEXt, zTXt, iTXt, ovunque nel file) letti dai byte, senza decomprimere l'immagine.
    Stessi testi che dava PIL con im.text (che pero' per trovarli caricava tutta la foto: 1-2 s)."""
    import struct, zlib
    b = bytes(buf); out = {}; i = 8
    if b[:8] != b'\x89PNG\r\n\x1a\n': return None
    while i + 8 <= len(b):
        n = struct.unpack('>I', b[i:i + 4])[0]; t = b[i + 4:i + 8]; d = b[i + 8:i + 8 + n]; i += 12 + n
        try:
            if t == b'tEXt':
                k_, v_ = d.split(b'\0', 1); out[k_.decode('latin-1')] = v_.decode('latin-1')
            elif t == b'zTXt':
                k_, v_ = d.split(b'\0', 1); out[k_.decode('latin-1')] = zlib.decompress(v_[1:]).decode('latin-1')
            elif t == b'iTXt':
                k_, r_ = d.split(b'\0', 1); cf, cm = r_[0], r_[1]; r_ = r_[2:]
                _lang, r_ = r_.split(b'\0', 1); _tk, v_ = r_.split(b'\0', 1)
                out[k_.decode('latin-1')] = (zlib.decompress(v_) if cf else v_).decode('utf-8')
        except Exception:
            return None                       # un testo che non so leggere: meglio la strada lenta che perderlo
        if t == b'IEND': break
    return out


def png_rotate_fast(p, k, texts=True, level=1, default_dpi=(300, 300)):
    """(4.86) gira un PNG a 8 bit senza la strada lenta di PIL (decodifica 1,3 s + salvataggio 1,8 s su una 10x15 a
    600 dpi): OpenCV decodifica in 0,25 s, PIL scrive con compressione veloce (0,3 s, file ~7% piu' grande).
    Pixel, trasparenza, dpi, profilo colore e testi uguali. -> l'immagine girata (PIL), o None se il file e' di un
    tipo che qui non si tratta (16 bit, palette...): allora si usa la strada di sempre."""
    from PIL import Image, PngImagePlugin
    rk = {1: cv2.ROTATE_90_COUNTERCLOCKWISE, 3: cv2.ROTATE_90_CLOCKWISE, 2: cv2.ROTATE_180}.get(k)
    if rk is None: return None
    with Image.open(p) as h:
        if h.format != 'PNG': return None
        mode = h.mode; dpi = h.info.get('dpi', default_dpi); icc = h.info.get('icc_profile')
    if mode not in ('RGBA', 'RGB', 'L', 'LA'): return None
    buf = np.fromfile(p, np.uint8)
    tx = _png_texts(buf) if texts else {}
    if tx is None: return None
    a = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED)
    if a is None or a.dtype != np.uint8: return None
    a = cv2.rotate(a, rk)
    if mode == 'RGBA' and a.ndim == 3 and a.shape[2] == 4: im = Image.fromarray(cv2.cvtColor(a, cv2.COLOR_BGRA2RGBA), 'RGBA')
    elif mode == 'RGB' and a.ndim == 3 and a.shape[2] == 3: im = Image.fromarray(cv2.cvtColor(a, cv2.COLOR_BGR2RGB), 'RGB')
    elif mode == 'L' and a.ndim == 2: im = Image.fromarray(a, 'L')
    elif mode == 'LA' and a.ndim == 3 and a.shape[2] == 4: im = Image.fromarray(np.ascontiguousarray(a[..., [0, 3]]), 'LA')
    else: return None
    info = PngImagePlugin.PngInfo()
    for k_, v_ in tx.items():
        try: info.add_itxt(k_, str(v_))
        except Exception: pass
    kw = {'compress_level': level, 'pnginfo': info}
    if dpi: kw['dpi'] = dpi
    if icc: kw['icc_profile'] = icc
    upath.scrivi(p, lambda t: im.save(t, 'PNG', **kw))
    return im


# (4.86) le copie della foto (master 16 bit, originale, restaurata) girano DOPO, in coda e nell'ordine dei clic:
# la foto in pronte e la miniatura girano subito. Chi deve leggere quelle copie aspetta che la coda di quella foto sia finita.
_ROT_Q = queue.Queue()
_ROT_PEND = {}
_ROT_CV = threading.Condition()
_ROT_T = [None]


def _rot_worker():
    while True:
        name, k = _ROT_Q.get()
        try:
            rotate_extras(name, k)
        except Exception:
            log_line(f'rotazione copie {name}: ' + traceback.format_exc()[-300:])
        finally:
            with _ROT_CV:
                _ROT_PEND[name] = _ROT_PEND.get(name, 1) - 1
                if _ROT_PEND[name] <= 0: _ROT_PEND.pop(name, None)
                _ROT_CV.notify_all()


def rotate_extras_later(name, k):
    with _ROT_CV:
        _ROT_PEND[name] = _ROT_PEND.get(name, 0) + 1
        if _ROT_T[0] is None or not _ROT_T[0].is_alive():
            _ROT_T[0] = threading.Thread(target=_rot_worker, daemon=True, name='rotazione-copie'); _ROT_T[0].start()
    _ROT_Q.put((name, k))


def extras_wait(*names, timeout=60):
    """aspetta che le copie girate in coda per queste foto siano a posto (di solito non c'e' niente da aspettare)"""
    nm = [os.path.basename(str(n)) for n in names if n]
    if not nm: return
    with _ROT_CV:
        if not any(_ROT_PEND.get(n) for n in nm): return
        _ROT_CV.wait_for(lambda: not any(_ROT_PEND.get(n) for n in nm), timeout)


def extras_pending():
    with _ROT_CV: return bool(_ROT_PEND)


def _write_safe(path, data):
    """(5.31) scrive accanto e poi sostituisce: se il PC si spegne a meta', il file di prima resta intero."""
    upath.scrivi(path, data)


def film_rotate(tif, jpg, k):
    """(5.31) gira un fotogramma della pellicola (TIFF 16 bit + JPG). Il TIFF tiene profilo ICC e dpi che aveva; il JPG
    si rifa' dal TIFF girato (niente perdita che si somma a ogni giro), con lo stesso profilo e i dpi. Ogni file si scrive
    accanto e poi sostituisce l'originale."""
    import colour, film
    rk = {1: cv2.ROTATE_90_COUNTERCLOCKWISE, 3: cv2.ROTATE_90_CLOCKWISE, 2: cv2.ROTATE_180}[k]
    t16 = None
    dpi = (film.tiff_dpi(tif) if os.path.exists(tif) else None) or 0
    if os.path.exists(tif):
        a = cv2.imdecode(np.fromfile(tif, np.uint8), cv2.IMREAD_UNCHANGED)
        if a is None: raise RuntimeError('film rotate: unreadable TIFF ' + os.path.basename(tif))
        icc = colour.read_icc(tif)
        t16 = np.ascontiguousarray(cv2.rotate(a, rk))
        rgb = t16 if t16.ndim == 2 else t16[..., ::-1] if t16.shape[2] == 3 else cv2.cvtColor(t16, cv2.COLOR_BGRA2RGB)
        film.write_tiff(tif, np.ascontiguousarray(rgb), dpi or 300, icc=icc)      # lo stesso scrittore di quando nasce (gia' con nome provvisorio)
    if os.path.exists(jpg):
        icc = colour.read_icc(jpg)
        if t16 is not None:                  # dal master: stessa qualita' di quando e' stato fatto
            src = (t16 >> 8).astype(np.uint8) if t16.dtype == np.uint16 else t16
            if src.ndim == 3 and src.shape[2] == 4: src = src[..., :3]
        else:                                 # c'e' solo il JPG: un giro, una sola ricompressione
            src = cv2.rotate(cv2.imdecode(np.fromfile(jpg, np.uint8), cv2.IMREAD_ANYCOLOR), rk)      # un grigio resta grigio
        buf = cv2.imencode('.jpg', src, [cv2.IMWRITE_JPEG_QUALITY, 95])[1]
        data = colour.jpeg_set_dpi(buf, dpi) if dpi else bytes(buf)
        _write_safe(jpg, colour.jpeg_with_icc(data, icc) if icc else data)


def film_extras(name, k):
    """(5.32) un fotogramma girato: anche il suo originale e i punti segnati a mano, se era stato ritoccato nel pannello R"""
    _rete_gira(name, k); jo = os.path.join(DIR_ORIG, name + '.json')
    if not os.path.exists(jo): return
    film_rotate(os.path.join(DIR_ORIG, name + '.tif'), os.path.join(DIR_ORIG, name + '.jpg'), k); _rot_json(jo, k)


def _rete_gira(name, k):
    """(di TheTartalex) la copia pulita dalla rete gira con la foto, a 16 bit; se la rete ci sta lavorando, gira lei il risultato"""
    import esperto
    f = rest_rete(name)
    if esperto.girata(name, k) or not os.path.exists(f): return
    im = cv2.imdecode(np.fromfile(f, np.uint8), cv2.IMREAD_UNCHANGED)
    _write_safe(f, bytes(cv2.imencode('.png', np.ascontiguousarray(np.rot90(im, k)), [cv2.IMWRITE_PNG_COMPRESSION, 3])[1]))


def rotate_extras(name, k):
    """la foto e' stata girata a mano: giro anche il master a 16 bit e la copia restaurata"""
    rk = {1: cv2.ROTATE_90_COUNTERCLOCKWISE, 3: cv2.ROTATE_90_CLOCKWISE, 2: cv2.ROTATE_180}.get(k)
    if rk is None: return
    for p in (os.path.join(DIR_MASTER, name + '.tif'), os.path.join(DIR_REST, name + '.png'), os.path.join(DIR_ORIG, name + '.png')):
        if not os.path.exists(p): continue
        try:
            if p.endswith('.png'):
                try:          # (4.86) strada veloce, stessi pixel, dpi e profilo colore di prima
                    if png_rotate_fast(p, k, texts=False, level=3) is not None: continue
                except Exception:
                    log_line(f'rotazione copia {p}, strada veloce non riuscita: ' + traceback.format_exc()[-200:])
            if p.endswith('.tif'):
                import film
                gr = film.tiff_grigio(p)                     # (5.32) master in bianco e nero: resta a un canale
                if gr is not None:
                    import colour
                    film.write_tiff(p, np.ascontiguousarray(np.rot90(gr, k)), film.tiff_dpi(p) or 600, icc=colour.read_icc(p)); continue
            im = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_UNCHANGED)
            if im is None: continue
            im = cv2.rotate(im, rk)
            if p.endswith('.tif'):
                try:
                    import colour, film
                    dp = int(film.tiff_dpi(p) or 600)
                    data = colour.finish(_tiff_alpha(cv2.imencode('.tif', im, [cv2.IMWRITE_TIFF_XDPI, dp, cv2.IMWRITE_TIFF_YDPI, dp,
                                                                   cv2.IMWRITE_TIFF_RESUNIT, 2, cv2.IMWRITE_TIFF_COMPRESSION, 5])[1]), '.tif')
                except Exception:
                    data = bytes(cv2.imencode('.tif', im)[1])
                upath.scrivi(p, data)
            else:
                from PIL import Image
                with Image.open(p) as im0:
                    im0.load(); dpi = im0.info.get('dpi', (300, 300)); icc = im0.info.get('icc_profile')
                    im1 = im0.transpose({1: Image.ROTATE_90, 3: Image.ROTATE_270, 2: Image.ROTATE_180}[k])
                upath.scrivi(p, lambda t: im1.save(t, 'PNG', dpi=dpi, **({'icc_profile': icc} if icc else {})))
        except Exception:
            log_line(f'rotazione copia {p}: ' + traceback.format_exc()[-300:])
    try: _rete_gira(name, k)
    except Exception: log_line(f'rotazione della copia pulita di {name}: ' + traceback.format_exc()[-300:])
    for jp in (os.path.join(DIR_REST, name + '.json'), os.path.join(DIR_ORIG, name + '.json')):   # i puntini girano con la foto
        _rot_json(jp, k)


def _rot_json(jp, k):
    if os.path.exists(jp):
        try:
            with open(jp, encoding='utf-8') as fh: d = json.load(fh)
            W, H = d.get('size', [0, 0])
            f = {1: lambda x, y: (y, W - 1 - x), 3: lambda x, y: (H - 1 - y, x), 2: lambda x, y: (W - 1 - x, H - 1 - y)}[k]
            d['punti'] = [[*f(x, y), r] for x, y, r in d.get('punti', [])]
            pr_ = d.get('params')                                             # (5.32) girano anche i puntini segnati a mano e gli occhi rossi
            if isinstance(pr_, dict):
                pr_['tieni'] = [[*f(x, y)] for x, y in pr_.get('tieni') or []]; pr_['aggiungi'] = [[*f(x, y), r] for x, y, r in pr_.get('aggiungi') or []]
                if isinstance(pr_.get('esperto'), dict): pr_['esperto']['occhi'] = [[*f(x, y), r] for x, y, r in pr_['esperto'].get('occhi') or []]
            if k in (1, 3): d['size'] = [H, W]
            with open(jp + '.tmp', 'w', encoding='utf-8') as fh: json.dump(d, fh)
            os.replace(jp + '.tmp', jp)
        except Exception:
            log_line(f'rotazione punti {jp}: ' + traceback.format_exc()[-300:])


AI_AUTO = {'on': True}  # (3.51) analisi AI automatica dopo le scansioni: si puo' spegnere (resta il tasto AI sulla singola foto)
BACKFILL = {'running': False, 'todo': 0, 'done': 0, 'vecchie': 0, 'rileggi': False}
_OLD = {}               # file letti/descritti da un modello o una versione piu' vecchi -> data del file quando l'ho visto
REDO_PER_GIRO = 8       # rilettura dell'archivio: tante foto vecchie per giro, poi si ricomincia dalle NUOVE (che passano avanti)
_DEEP_FAIL = {}         # file su cui il modello non ha risposto: dopo 2 volte basta (se no resta sveglio a riprovare)

def _deep_failed(p, f):
    _DEEP_FAIL[p] = _DEEP_FAIL.get(p, 0) + 1
    if _DEEP_FAIL[p] == 2: log_line(f'lettura profonda: {f} senza risposta per 2 volte, non riprovo fino al prossimo avvio')


def _back_one(p, f, g, a, dpi, d, need_ocr, need_deep, deep, retry=0):
    """legge UN retro (OCR e/o modello locale) e scrive il risultato nel PNG. -> True se ha scritto"""
    if need_ocr:
        rd = ocr.read(g, a, deep=need_deep and not retry)
        front = d.get('front') or (LY.front_of(f[:-4]) if LY.get('back') in f else None)   # (5.03)
        if retry:
            dd = deep.read(g, a, rd['rot'], retry=retry)
            if not dd: return False
            rd['deep'] = dd; ocr._merge_deep(rd, dd)
    else:
        # ocr gia' buono: ricostruisco il risultato dal file e aggiungo solo la lettura profonda
        rd = {'lines': (d.get('text') or '').split(' · ') if d.get('text') else [], 'text': d.get('text') or '',
              'brands': d.get('paper') or [], 'studio': d.get('studio') or [], 'dates': d.get('dates') or [],
              'handwriting': bool(d.get('handwriting')), 'conf': 0, 'rot': int(d.get('rot') or 0), 'v': int(d.get('v') or 1),
              'deep': None, 'cursive': []}
        dd = deep.read(g, a, rd['rot'])
        if not dd:
            if deep.ready(): _deep_failed(p, f)
            return False
        rd['deep'] = dd; ocr._merge_deep(rd, dd)
        front = d.get('front')
    if need_deep:
        if rd.get('deep'): _DEEP_FAIL.pop(p, None)
        elif deep.ready(): _deep_failed(p, f)
    _write_back_meta(p, dpi, ocr.summary(rd), ocr.meta(rd, front))
    refresh_front_xmp(p)
    return True


def reanalyse(name, n=1):
    """Tasto AI sulla scheda: il modello locale rifa' l'analisi di UNA foto, con un tentativo diverso dal precedente
    (immagine preparata in un altro modo, un po' piu' di liberta'). -> (riuscito, 'back'|'front', testo per la scheda)"""
    try:
        import deep
    except Exception:
        return False, '', 'reading not available'
    f = name + '.png'; p = os.path.join(DIR_PRONTE, f)
    if not os.path.exists(p): return False, '', 'file not found'
    if not deep.ready(): return False, '', 'the reader is off or still loading: choose one in READING'
    r = _read_back_png(p)
    if not r: return False, '', 'cannot open the file'
    g, a, dpi, meta = r
    d = json.loads(meta.get('SCN') or '{}') if meta.get('SCN') else {}
    if LY.is_back(name):   # (5.03)
        # l'OCR veloce si rifa' (1 s): cosi' date e luoghi presi dalla lettura sbagliata di prima non restano attaccati
        with deep.heavy():
            ok_ = _back_one(p, f, g, a, dpi, d, True, True, deep, retry=max(1, n))
        if not ok_: return False, 'back', 'no answer from the model'
        _CHECKED.pop(p, None); _OLD.pop(p, None); _DEEP_FAIL.pop(p, None)
        return True, 'back', _back_summary(p)
    with deep.heavy():
        if deep.STATE.get('level') in deep.OCR_ONLY:          # (4.8) gli OCR leggono i retro; i fronti li descrive solo il 9B
            return False, 'front', 'the OCR readers only read backs: choose 9B (AI) in SCANNER to describe a front'
        nd = deep.describe_front(g, a, _back_places(name), retry=max(1, n))
    if not nd: return False, 'front', 'no answer from the model'
    if not _save_front(p, f, d, nd, dpi): return False, 'front', 'file not found'
    _CHECKED.pop(p, None); _OLD.pop(p, None); _DEEP_FAIL.pop(p, None)
    return True, 'front', front_note(name, nd)


def card_note(name):
    """(4.76) la riga di lettura per una scheda dell'archivio: retro = il testo letto, fronte = luogo · data · scena"""
    p = os.path.join(DIR_PRONTE, name + '.png')
    if LY.is_back(name):   # (5.03)
        t = _back_summary(p)
        return ('back: ' + t) if t else ''
    return front_note(name)


def _back_summary(p):
    try:
        return png_texts(p).get('Description') or ''           # (5.0) senza decodificare la foto
    except Exception:
        return ''


def _lettura_ko(cosa, f, p):
    """(5.34) fra l'elenco e la lettura un file puo' essere stato tolto o rinominato (l'archivio e' vivo): si salta, non e' un errore"""
    if os.path.exists(p): log_line(f'{cosa} {f}: ' + traceback.format_exc()[-300:])
    else: log_line(f'{cosa} {f}: il file non c\'e\' piu\', lo salto')


def ocr_backfill(is_busy=lambda: False, deep_too=True, on_front=None):
    """In background, quando l'app non lavora: legge i retro mai letti, rilegge quelli letti con un motore piu' vecchio
    e, se la lettura profonda e' attiva, aggiunge la trascrizione del corsivo. Si puo' richiamare piu' volte.
    Ordine: prima le scansioni piu' recenti. I FRONTI NUOVI passano davanti alla rilettura dei retro vecchi."""
    if not ocr.available() or BACKFILL['running']: return
    deep_too = deep_too and AI_AUTO['on']
    try:
        import deep
    except Exception:
        deep = None
    BACKFILL['running'] = True
    done = 0
    budget = [REDO_PER_GIRO]
    try:
        files = _newest_first(_back_files())
        BACKFILL['todo'] = len(files); BACKFILL['done'] = 0
        redo = []                                           # retro vecchi da rileggere: dopo i fronti nuovi
        for f in files:
            BACKFILL['done'] += 1
            p = os.path.join(DIR_PRONTE, f)
            key = ('back', ocr.VERSION, deep.STATE['model'] if deep and deep.ready() else '', getattr(deep, 'VERSION', 0))
            try:
                mt = os.path.getmtime(p)
                if _CHECKED.get(p) == (mt, key) or _known_old(p, mt, [budget[0] - len(redo)]): continue
                r = _read_back_png(p)
                if not r: continue
                g, a, dpi, meta = r
                d = json.loads(meta.get('SCN') or '{}') if meta.get('SCN') else {}
                need_ocr = not d or int(d.get('v') or 1) < ocr.VERSION
                on = bool(deep_too and deep and deep.ready())
                dv = int((d.get('deep') or {}).get('v') or 1)
                rifare = bool(on and d.get('deep') and dv in getattr(deep, 'REDO', ()))          # domande sbagliate: si rifa' da sola
                vecchia = bool(on and d.get('deep') and not rifare and (_better_model(d['deep'].get('model'), deep.STATE['model']) or dv < deep.VERSION))
                if vecchia and not need_ocr:
                    _OLD[p] = mt
                    if BACKFILL['rileggi'] and len(redo) < budget[0]: redo.append((f, p))
                    continue
                need_deep = bool(on and (not d.get('deep') or rifare) and _DEEP_FAIL.get(p, 0) < 2)
                need_ocr = need_ocr or (rifare and need_deep)       # si rifa' anche l'OCR: via date e luoghi della lettura sbagliata
                if on and not vecchia: _OLD.pop(p, None)
                if not need_ocr and not need_deep:
                    _CHECKED[p] = (mt, key); continue
                while is_busy(): time.sleep(5)
                if _back_one(p, f, g, a, dpi, d, need_ocr, need_deep, deep): done += 1
                if done and done % 10 == 0: rebuild_catalog()
            except Exception: _lettura_ko('lettura retro', f, p)
        if deep_too and deep is not None:
            done += front_backfill(is_busy, on_front, budget)       # i fronti nuovi prima dei retro vecchi
            for f, p in redo:
                if not BACKFILL['rileggi'] or not deep.ready() or budget[0] <= 0: break
                try:
                    if not os.path.exists(p): continue
                    r = _read_back_png(p)
                    if not r: continue
                    g, a, dpi, meta = r
                    d = json.loads(meta.get('SCN') or '{}') if meta.get('SCN') else {}
                    while is_busy(): time.sleep(5)
                    budget[0] -= 1
                    if _back_one(p, f, g, a, dpi, d, False, True, deep):
                        done += 1; _OLD.pop(p, None)
                    BACKFILL['vecchie'] = len(_OLD)
                except Exception: _lettura_ko('rilettura retro', f, p)
        for x in [x for x in _OLD if not os.path.exists(x)]: _OLD.pop(x, None)
        BACKFILL['vecchie'] = len(_OLD)
        if BACKFILL['rileggi'] and not BACKFILL['vecchie'] and deep is not None and deep.ready():
            BACKFILL['rileggi'] = False; log_line('rilettura dell\'archivio finita')
    finally:
        BACKFILL['running'] = False
    if done:
        log_line(f'retro/fronti letti in background: {done}')
        rebuild_catalog()


_mask_cache = {}
def folder_fronts():
    """tutti i fronti già nella cartella (CS_0001.png …), dal più recente"""
    import re
    names = [f[:-4] for f in os.listdir(DIR_PRONTE) if re.fullmatch(r'CS_\d{4}\.png', f)]
    return sorted(names, reverse=True)

def front_mask(name):
    """maschera della forma a 0,1 mm/px: dalla cartella 'forme' se c'è, altrimenti dalla trasparenza del PNG"""
    if name in _mask_cache: return _mask_cache[name]
    m = None
    p = os.path.join(DIR_FORME, name + '.png')
    if os.path.exists(p):
        m = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_GRAYSCALE)
    else:
        f = os.path.join(DIR_PRONTE, name + '.png')
        if os.path.exists(f):
            from PIL import Image
            im = Image.open(f); dpi = float(im.info.get('dpi', (400, 400))[0])
            if im.mode in ('RGBA', 'LA'):
                a = np.array(im.getchannel('A')); s = engine.SIG_PX_MM * 25.4 / dpi
                m = ((cv2.resize(a, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) >= 128) * 255).astype(np.uint8)
    _mask_cache[name] = m
    return m


def open_path(p):
    """(4.0) apre una cartella o un file col programma del sistema: Windows, macOS (open), Linux (xdg-open)"""
    import subprocess
    if os.name == 'nt': return os.startfile(p)
    subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def single_instance():
    try:
        import ctypes
        h = ctypes.windll.kernel32.CreateMutexW(None, False, 'SCN_unica_istanza')
        return ctypes.windll.kernel32.GetLastError() != 183, h
    except Exception:
        return True, None


def single_lascia(h):
    try:
        import ctypes
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h))
    except Exception: pass


def new_roll():
    """Numero del rullino nuovo: sempre crescente, mai uno gia' usato (nella cartella unica o nel catalogo)."""
    import glob
    st = load_state(); n = int(st.get('rullino', 0)) + 1
    cat = catalog_load()
    while (f'R{n:04d}' in cat or glob.glob(os.path.join(DIR_PELLICOLA, f'R{n:04d}_*'))
           or os.path.isdir(os.path.join(DIR_PELLICOLA, f'R{n:04d}'))):
        n += 1
    st['rullino'] = n; save_state(st)
    return f'R{n:04d}'


_CAT_LOCK = threading.Lock()


def catalog_load():
    try: return json.load(open(CATALOGO_PELL, encoding='utf-8'))
    except Exception: return {}


def catalog_put(roll, info, frames, append=False):
    """Un solo file con i dati di tutti i rullini (al posto di una cartella per rullino)."""
    with _CAT_LOCK:
        os.makedirs(DIR_PELL_GREZZE, exist_ok=True)
        cat = catalog_load(); old = cat.get(roll) or {}
        rec = dict(info); rec['data'] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
        rec['fotogrammi'] = (old.get('fotogrammi', []) if append else []) + list(frames)
        cat[roll] = rec
        tmp = CATALOGO_PELL + '.tmp'
        json.dump(cat, open(tmp, 'w', encoding='utf-8'), indent=1); os.replace(tmp, CATALOGO_PELL)


def match_devices(name, devs):
    """Stesso scanner con un altro driver: conta il modello (V600, LiDE 300, 9000F...), non la marca o 'Photo'."""
    import re
    norm = lambda t: re.sub(r'[^a-z0-9 ]', ' ', (t or '').lower())
    def models(t): return {w for w in norm(t).split() if re.search(r'\d', w) and len(w) >= 2}
    want = models(name)
    if not want:                                   # nome sconosciuto: va bene solo se c'e' un unico candidato
        return devs[:1] if len(devs) == 1 else []
    return [d for d in devs if want & models(d.get('name'))]


def glass_suspects_film(img):
    """Anteprima a riflessione del vetro: con il foglio bianco nel coperchio il fondo e' chiaro e la pellicola non si
    puo' scansionare -> stampe. Fondo scuro (foglio tolto o coperchio aperto) o tanta plastica nera -> da controllare
    con la luce del coperchio."""
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if g.dtype != np.uint8: g = (g.astype(np.float32) / (65535.0 if g.dtype == np.uint16 else 1.0) * 255).astype(np.uint8)
    h, w = g.shape; b = max(3, int(min(h, w) * 0.04))
    band = np.concatenate([g[:b].ravel(), g[-b:].ravel(), g[:, :b].ravel(), g[:, -b:].ravel()])
    edge = float(np.median(band)); black = float((g < 40).mean())
    # (3.48) bordo del vetro chiaro = c'e' il foglio bianco del coperchio: niente pellicola anche se la foto e' scura
    # (una stampa grande e scura dava 'black 0.12' e faceva provare la pellicola, con l'avviso di Epson sul tappetino)
    return (edge < 90 or (black > 0.10 and edge < 180)), f'edge {edge:.0f}, black {black:.2f}', (edge, black)


def prune_previews(keep=40):
    """Le anteprime sono di lavoro (si rifanno in 30 s): tengo le ultime 40, il resto occupa solo disco."""
    try:
        fs = sorted((os.path.join(DIR_ANTE, f) for f in os.listdir(DIR_ANTE)), key=os.path.getmtime, reverse=True)
        n = 0
        for f in fs[keep:]:
            if os.path.isfile(f) and time.time() - os.path.getmtime(f) > 3600:
                try: os.remove(f); n += 1
                except OSError: pass
        if n: log_line(f'anteprime vecchie tolte: {n}')
    except Exception:
        pass


def flatten_film_folders():
    """Una volta: porta i fotogrammi dalle vecchie cartelle R0001, R0002... nella cartella unica, i loro rullino.json nel
    catalogo, e toglie le cartelle rimaste vuote. Non sovrascrive mai niente."""
    import re, shutil
    moved = 0
    for base in (DIR_PELLICOLA, DIR_PELL_GREZZE):
        if not os.path.isdir(base): continue
        for d in sorted(os.listdir(base)):
            sub = os.path.join(base, d)
            if not (os.path.isdir(sub) and re.fullmatch(r'R\d{4}', d)): continue
            for f in os.listdir(sub):
                src = os.path.join(sub, f)
                if f == 'rullino.json':
                    try:
                        info = json.load(open(src, encoding='utf-8'))
                        with _CAT_LOCK:
                            cat = catalog_load()
                            if d not in cat:
                                frames = info.pop('fotogrammi', []) if isinstance(info.get('fotogrammi'), list) else []
                                info['fotogrammi'] = frames; cat[d] = info
                                os.makedirs(DIR_PELL_GREZZE, exist_ok=True)
                                tmp = CATALOGO_PELL + '.tmp'
                                json.dump(cat, open(tmp, 'w', encoding='utf-8'), indent=1); os.replace(tmp, CATALOGO_PELL)
                        os.remove(src)
                    except Exception:
                        log_line(traceback.format_exc())
                    continue
                dst = os.path.join(base, f)
                if os.path.exists(dst) or not os.path.isfile(src): continue
                try: shutil.move(src, dst); moved += 1
                except Exception: log_line(traceback.format_exc())
            try:
                if not os.listdir(sub): os.rmdir(sub)
            except Exception:
                pass
    if moved: log_line(f'pellicola: {moved} file spostati dalle cartelle dei rullini alla cartella unica')
    return moved


STOP_F = os.path.join(HERE, '.ponte_stop')


def bridge_stop(level):
    """Chiede al ponte TWAIN di fermarsi: 1 = dopo il fotogramma in corso, 2 = subito (chiudendo la passata per bene).
    0 = nessuna richiesta."""
    try:
        if level:
            with open(STOP_F, 'w') as f: f.write(str(int(level)))
        elif os.path.exists(STOP_F):
            os.remove(STOP_F)
    except Exception:
        pass


# ------------------------------------------------------------------ (5.33) quale scanner e', e se puo' fare pellicola
# Lo scanner scelto (CFG) puo' non esserci: WIA ne usa un altro (caso vero: scelto il V600, staccato, e scansionava il Samsung). La
# scelta salvata non si tocca, ma pellicola, ponte, limiti e colore seguono quello che risponde davvero: scanner_name().
_SEEN = {}                     # chi ha risposto alla scelta in CFG, e se in WIA ha l'elemento pellicola (item): lo dicono le passate e Health
_SRC = {}                      # {firma: nomi} dei driver TWAIN gia' elencati in questa sessione
_MARCHE = {}                   # {firma: marche} dei file dei driver: si leggono una volta per sessione
_DETTO = set()                 # (scelto, usato) gia' detto a chi scansiona


def _cfg_key(): return CFG.get('backend', driver_serie()), CFG.get('id'), CFG.get('name') or ''


def scanner_seen(name, item=None):
    global _SEEN
    if not name: return
    if item is None and _SEEN.get('cfg') == _cfg_key() and _SEEN.get('name') == name: item = _SEEN.get('item')     # una passata su una zona non lo dice
    if _SEEN.get('name') != name and _altro(name): log_line(f'"{CFG.get("name")}" non c\'e\': uso "{name}"')
    _SEEN = dict(cfg=_cfg_key(), name=name, item=item)


def _altro(name):
    """name e' un altro scanner, non quello scelto scritto in un altro modo?"""
    import twain_bridge as TB
    c = CFG.get('name') or ''
    return bool(c) and c.lower() != name.lower() and not (TB.same_model(c, name) and not TB.is_other(c, name))


def scanner_name():
    """lo scanner che si usa davvero; di solito quello scelto"""
    global _SEEN
    if _SEEN.get('cfg') != _cfg_key(): _SEEN = {}                    # scelto un altro scanner
    n = _SEEN.get('name') or ''
    return n if n and (not CFG.get('name') or _altro(n)) else CFG.get('name') or ''


def stand_in(detto=False, sempre=False):
    """la frase da dire se si sta usando un altro scanner al posto di quello scelto, o ''. detto = da adesso e' stata detta"""
    n, c = scanner_name(), CFG.get('name') or ''
    if not c or n == c: _DETTO.clear(); return ''                  # e' tornato: la prossima volta si ridice
    if (c, n) in _DETTO and not sempre: return ''
    if detto: _DETTO.add((c, n))
    return f'{c} is not connected: using {n}. SCN goes back to {c} as soon as it is connected.'


def limits_of(lim):
    """i limiti ricordati, solo se sono dello scanner che si usa adesso"""
    if not lim: return {}
    if lim.get('scanner') == film_key(): return lim
    if CFG.get('name') and scanner_name() != CFG['name']: return {}       # (5.33) un altro al posto di quello scelto: valgono solo i suoi
    return lim if lim.get('scanner') in (None, CFG.get('id'), 'twain') else {}


def film_key(): return scanner_name() or CFG.get('id') or 'twain'


def wia_key():
    n = scanner_name()
    return n if CFG.get('name') and n != CFG['name'] else CFG.get('id') or CFG.get('name')


def film_last():
    """il driver TWAIN che ha gia' funzionato con questo scanner, o ''"""
    import twain_bridge as TB
    lim = load_state().get('film_limits') or {}
    s = (lim.get('source') or '') if lim.get('ok') and lim.get('scanner') == film_key() else ''
    return '' if s and TB.is_other(scanner_name(), s) else s


def film_trust():
    """(5.33) vale la pena insistere con la pellicola? Si' se ha gia' funzionato, o se il driver che si aprirebbe e' proprio il suo: stesso
    MODELLO, non solo la stessa marca"""
    import twain_bridge as TB
    if film_last(): return True
    n = scanner_name(); src = TB.rank_sources(twain_sources(n) or [], n) if n else []
    return bool(src) and TB.same_model(n, src[0])


def film_known(): return load_state().get('film_known') or {}


def feeder_fine(scanner, testo):
    """(5.33) certi driver dicono 'fogli finiti' con un errore che non e' quello previsto, sempre lo stesso. La prima volta si avvisa
    (potrebbe essere l'ultimo foglio inceppato), poi quel codice per quello scanner e' la fine normale. -> True se e' la prima volta"""
    import re
    cod = ' '.join(sorted(set(re.findall(r'-?\d{6,}', str(testo))))) or str(testo)[:80]
    with _STATE_LOCK:
        try:
            with open(STATE, encoding='utf-8') as fh: st = json.load(fh)
        except FileNotFoundError: st = {'counter': 0, 'last_front': []}
        except Exception: return True                         # rovinato: ci pensa chi salva lo stato
        if not isinstance(st, dict): return True
        d = dict(st.get('feeder_fine') or {}); visti = list(d.get(scanner) or [])
        if cod in visti: return False
        d[scanner] = (visti + [cod])[-6:]; st['feeder_fine'] = d
        try: upath.scrivi(STATE, json.dumps(st, indent=1).encode('utf-8'))
        except Exception: log_line('stato non salvato: ' + traceback.format_exc()[-300:])
    return True


def film_known_put(no=None, **kw):
    """nello stato: i driver TWAIN elencati (mark, names) e gli scanner senza luce per la pellicola (no = {scanner: firma dei driver})"""
    with _STATE_LOCK:
        try:
            with open(STATE, encoding='utf-8') as fh: st = json.load(fh)
        except FileNotFoundError: st = {'counter': 0, 'last_front': []}
        except Exception: return                              # rovinato: ci pensa chi salva lo stato
        d = dict(st.get('film_known') or {}, **kw)
        d['no'] = {k: v for k, v in {**d.get('no', {}), **(no or {})}.items() if v}
        st['film_known'] = d
        try: upath.scrivi(STATE, json.dumps(st, indent=1).encode('utf-8'))
        except Exception: log_line('stato non salvato: ' + traceback.format_exc()[-300:])


def ds_files():
    """i driver TWAIN a 32 bit installati (i file .ds), senza caricarli. wiatwain.ds e' WIA, non un driver"""
    top = os.path.join(os.environ.get('WINDIR') or r'C:\Windows', 'twain_32')
    return sorted(os.path.join(d, f) for d, _, fs in os.walk(top) for f in fs if f.lower().endswith('.ds') and f.lower() != 'wiatwain.ds')


def ds_mark(files):
    out = []
    for f in files:
        try: s = os.stat(f); out.append(f'{f}|{s.st_size}|{int(s.st_mtime)}')
        except OSError: pass
    import hashlib
    return hashlib.sha1('\n'.join(out).encode('utf-8', 'replace')).hexdigest()


def ds_brands(f):
    """la marca di un driver, dalle sue informazioni di versione (CompanyName, ProductName...) lette nel file"""
    import twain_bridge as TB
    try:
        with open(f, 'rb') as fh: b = fh.read(32 << 20)
    except OSError: return set()
    t = ''
    for k in ('CompanyName', 'ProductName', 'FileDescription'):
        i = b.find(k.encode('utf-16le') + b'\0\0')
        if i >= 0: t += ' ' + b[i + 2 * len(k):][:200].decode('utf-16le', 'ignore').lstrip('\0').split('\0')[0]
    return TB.brands(t)


def twain_sources(name, say=lambda t: None):
    """i nomi dei driver TWAIN a 32 bit che possono essere di questo scanner; [] = nessuno, None = non si e' riusciti a saperlo.
    Prima i file: niente driver, o tutti di un'altra marca, e non si lancia niente. Poi l'elenco del gestore TWAIN (non apre
    nessuno scanner), una volta sola finche' i driver installati restano quelli."""
    import subprocess, twain_bridge as TB
    files = ds_files(); mio = TB.brands(name)
    if not files: return []
    mark = ds_mark(files)
    if mark not in _MARCHE: _MARCHE[mark] = [ds_brands(f) for f in files]
    if mio and all(b and not b & mio for b in _MARCHE[mark]): return []
    known = film_known()
    if mark in _SRC: return _SRC[mark]
    if known.get('mark') == mark and isinstance(known.get('names'), list): return known['names']
    names = None
    py32 = ensure_py32(say)
    if py32:
        try:
            r = subprocess.run([py32, os.path.join(os.path.dirname(py32), 'twain_bridge.py'), 'list'], capture_output=True, text=True,
                               timeout=30, cwd=os.path.dirname(py32), env=bridge_env(), creationflags=NOWIN)
            res = json.loads((r.stdout or '{}').strip().splitlines()[-1])
            if res.get('ok'): names = [str(n) for n in res['sources']]
        except Exception as e: log_line(f'elenco dei driver TWAIN non riuscito: {e}')
    _SRC[mark] = names
    if names is not None: film_known_put(mark=mark, names=names)
    log_line(f'driver TWAIN a 32 bit installati: {names}')
    return names


def bridge_env():
    """Il ponte sa chi lo ha lanciato (se SCN si chiude di colpo se ne accorge) e dove guardare per fermarsi."""
    return dict(os.environ, CRIT_STOP=STOP_F, CRIT_PARENT=str(os.getpid()),
                SCN_TWAIN_WANT=scanner_name(),                          # (5.31) quale scanner: il ponte apre il SUO driver, non il primo Epson
                SCN_TWAIN_LAST=film_last())


SPEED_F = os.path.join(HERE, 'velocita_scanner.json')


def film_speed():
    try: return json.load(open(SPEED_F, encoding='utf-8'))
    except Exception: return {}


def learn_speed(dpi, r):
    """Misuro la velocita' vera dello scanner: secondi per pollice di pellicola (nel verso del carrello) a ogni dpi.
    Serve a dire PRIMA quanto dura la scansione, invece di indovinare."""
    try:
        lines, secs = r.get('lines'), r.get('secs')
        if not lines or not secs or lines < 200: return
        spi = secs / (lines / float(dpi))                    # secondi per pollice di lunghezza scansionata
        tab = film_speed()
        key = str(int(round(dpi / 100.0) * 100)); old = tab.get(key)
        tab[key] = round(spi if not old else old * 0.6 + spi * 0.4, 2)
        tmp = SPEED_F + '.tmp'; json.dump(tab, open(tmp, 'w', encoding='utf-8')); os.replace(tmp, SPEED_F)
        log_line(f'velocità misurata a {key} dpi: {spi:.1f} s per pollice ({lines} righe in {secs:.0f} s)')
    except Exception:
        log_line(traceback.format_exc())


# (4.63) multifunzione di rete col solo WSD: alcune (Kyocera, alcune Ricoh/Sharp) accettano la scansione dal computer
# solo dopo che la si e' avviata dal pannello (sane-airscan: "Send -> WSD Scan -> From Computer")
WSD_PANEL_MSG = ('The printer did not accept the scan. Many office printers (Kyocera and others) want it started from their own panel '
                 'first: on the printer press SEND (or SCAN) → WSD SCAN → FROM COMPUTER, then press SCAN ALL here within a minute. '
                 'Better: switch on AirPrint / eSCL scanning in the printer web settings, then SCANNER → SEARCH AGAIN and pick the '
                 'NETWORK one: it scans without touching the panel.')

MEMORY_MSG = ('The scanner does not have enough memory for this scan. Choose a lower DPI, or scan smaller photos or fewer photos together, then try '
              'again. Turning the scanner off and on frees its memory.')      # (5.34)


def senza_memoria(backend, e):
    """(5.34) lo dice lo scanner (di rete o visto da macOS), non questo computer. Il testo arriva dal sistema, nella sua lingua"""
    t = str(e)
    return backend in ('wsd', 'ipp', 'esclusb', 'ica') and 'MemoryError' not in t and bool(re.search(r'memor|m[eé]moire|speicher', t, re.I))


def piu_basse(dpi, elenco):
    """le risoluzioni dichiarate sotto quella chiesta, ognuna almeno un quarto piu' bassa di quella prima (se no la memoria e' la stessa), mai
    sotto 150: al massimo 3"""
    ee = sorted({int(r) for r in elenco}); out = []
    v = next((r for r in ee if r >= dpi), ee[-1] if ee else 0)        # quella che lo scanner ha usato davvero
    for r in reversed(ee):
        if 150 <= r <= v * .75 and len(out) < 3: out.append(r); v = r
    return out


DENIED_MSG = ('Windows or the driver of this scanner refused the scan (access denied). Another program may be using the scanner, or this driver '
              'does not work on this version of Windows. Close the other scanning programs and try again. If it happens again, choose the other '
              'driver of the same scanner in SCANNER, if there is one, or scan with the scanner\'s own program and use FOLDER.')      # (5.34)

RESET_MSG = ('The scanner is not responding, even after a restart of the Windows scanner service. Turn it off, wait 5 seconds and turn it on again. '
             'If it keeps happening with this scanner: SCANNER → try its TWAIN driver, or FOLDER mode.')      # (5.34)

SESSION_MSG = ('macOS sees the scanner but cannot open it. Close the other programs that use it (Image Capture, the scanner\'s own program), '
               'turn the scanner off and on, then try again. If it happens again, scan with the scanner\'s own program and use FOLDER.')      # (5.34)


def non_visto(aspetto=False):
    """(5.34) lo scanner non si vede. Solo il WIA lo chiede a Windows: su Mac, su Linux e con uno scanner di rete era una frase sbagliata"""
    if os.name == 'nt' and is_wia():
        return ('Windows does not see the scanner yet: waiting for it (check it is on and the USB cable is in)…' if aspetto else
                'Windows cannot see the scanner: check it is on and connected.')
    return 'SCN does not see the scanner yet: waiting for it (check it is on and connected)…' if aspetto else 'SCN cannot see the scanner: check it is on and connected.'


NOANSWER_MSG = ('The scanner is not responding. Turn it off, wait 5 seconds and turn it on again, then open SCANNER and press SEARCH AGAIN. '
                'If it keeps happening, scan with the scanner\'s own program and use FOLDER.')      # (5.34) Mac e Linux, e su Windows quando il servizio non si e' potuto riavviare

FOLDER_FALLBACK_MSG = ('No driver answers for this scanner: FOLDER mode for this session. Scan with the scanner\'s own program and save in '
                       f'{LY.display_path("inbox")}.')
FILM_FOLDER_MSG = f'FILM: scan it with the scanner\'s own program and save the file in {LY.display_path("inbox")}. SCN does the rest.'
NOCOMM_MSG = ('The scanner is not responding after 3 attempts: turn it off and on, wait until the light stops '
              'blinking and press PREVIEW again.')
# (5.31) dal primo report di un utente (V850 + stampante Epson): il vetro andava, il driver TWAIN della pellicola no
FILM_DRIVER_MSG = ('FILM: the scanner works on the glass, but the maker\'s driver that lights the film lid does not answer. Turn the '
                   'scanner off and on, then press PREVIEW again. If it happens again, make a film preview in the maker\'s own '
                   'program (for Epson: Epson Scan): if it fails there too, reinstall it from the maker\'s website; if it works '
                   'there, press REPORT in SCN.')
FILM_DRIVER_AUTO_MSG = ('AUTO: the film driver does not answer, so SCN is treating this as prints. If you have film on the glass, '
                        'choose COL NEG, B/W NEG or SLIDE instead of AUTO: SCN tells you what to check.')
FILM_NODRIVER_MSG = ('FILM: SCN cannot find the maker\'s TWAIN driver for this scanner, and film needs it. Install the full scanner '
                     'driver from the maker\'s website (for Epson: Epson Scan), then restart SCN.')
FILM_NOUNIT_MSG = ('FILM: SCN found no film light on this scanner. Film needs a scanner with a light in the lid, and most printers with a '
                   'scanner do not have one: choose AUTO or PRINTS to scan paper photos. If yours does have a film unit, install the full '
                   'scanner driver from the maker\'s website, then restart SCN.')          # (5.33)
WHY_EN = {'occupato': 'busy', 'bloccato': 'stuck', 'non trovato': 'not found', 'in errore': 'error'}


# (4.32) AVVISI DEL DRIVER CHE DICONO COSA FARE SULLO SCANNER. Prima SCN li chiudeva e riprovava (4 tentativi e il riavvio
# dei servizi Epson) su uno scanner fermo in errore: luce arancione e nessuna spiegazione. Adesso si ferma subito e te lo dice.
HW_HINTS = [
    ('mat', re.compile(r'coprilampad|document mat|reflective document|documenti opachi|opaque document|tapis|vorlagenmatte|'
                       r'alfombrilla|documentos opacos', re.I),
     'FILM: the scanner could not calibrate its film light. Three things block it: (1) film or a holder covering the top '
     'strip of the film area, near the hinge: keep that strip clear; (2) the lid not fully closed; (3) the white panel '
     'still inside the lid. The scanner light is now orange: turn it off and on, wait for green, fix it, press PREVIEW.'),
    ('lock', re.compile(r'trasporto|transportation lock|transport lock|transportsicherung|verrou de transport|bloqueo de transporte', re.I),
     'The scanner is locked for transport: move the lock on its side to "unlocked", turn it off and on, then try again.'),
    ('cover', re.compile(r'coperchio.{0,30}apert|cover is open|cover open|capot.{0,20}ouvert|deckel.{0,20}offen', re.I),
     'The scanner lid is open: close it, then try again.'),
]


FILM_UNINVERT = False     # (4.35) vedi Worker._is_inverted
FILM_NOLIGHT_MSG = ('FILM: the light in the scanner lid did not switch on (the scan is completely dark). Switch the scanner '
                    'off, check the small cable from the lid to the back of the scanner is plugged in firmly, switch it on and wait '
                    'for the green light, then press PREVIEW ONLY. If it stays dark, try the scanner\'s own program in film mode: if it is dark there '
                    'too, the lid lamp or its cable is faulty.')


def hw_hint(texts):
    """(4.32) un avviso del driver che chiede un intervento sullo scanner -> (codice, messaggio) o None"""
    t = ' '.join(str(x) for x in (texts or []))
    for k, rx, msg in HW_HINTS:
        if rx.search(t): return k, msg
    return None


def comm_failed(res):
    """Il driver non e' riuscito ad aprire lo scanner o a parlarci (non un errore dei dati)."""
    if res.get('ok'): return False
    t = str(res.get('trace', '')) + ' ' + str(res.get('error', ''))
    return bool(res.get('no_comm')) or any(k in t for k in ('open_source', 'GeneralFailure', 'CheckStatus', 'OperationError', 'SeqError'))


ACTIVE_BRIDGES = set()          # ponti TWAIN che questo SCN sta usando adesso: non si toccano mai


def _crit_procs():
    """Leftover SCN Python processes: [(pid, command line)]. Excludes this one and its parent, any native window
    (it never holds the scanner) and the helpers and bridges in use. In a .venv each python.exe is a launcher with
    the real Python as its child, so os.getppid() alone does not reach the window."""
    import subprocess
    # (3.69) i processi dell'app si riconoscono dalla CARTELLA dell'app nella riga di comando (i figli partono tutti con il
    # percorso intero), non piu' da un nome fisso di cartella: cosi' funziona in qualunque cartella venga scompattato il pacchetto
    here = re.escape(HERE.rstrip('\\/') + os.sep).replace("'", "''")
    ps = ("$me=%d; $dad=%d; Get-CimInstance Win32_Process | Where-Object { ($_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe') "
          "-and $_.CommandLine -match '%s' -and $_.ProcessId -ne $me -and $_.ProcessId -ne $dad } "
          "| ForEach-Object { '{0}|{1}|{2}' -f $_.ProcessId, $_.ParentProcessId, $_.CommandLine }") % (os.getpid(), os.getppid(), here)
    r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True,
                       creationflags=NOWIN, timeout=30)
    procs = {}
    for ln in (r.stdout or '').splitlines():
        pid, _, rest = ln.partition('|')
        dad, _, cmd = rest.partition('|')
        if pid.strip().isdigit() and dad.strip().isdigit(): procs[int(pid)] = (int(dad), cmd)
    used = set(CUTPOOL.pids) | set(ACTIVE_BRIDGES)    # helpers and bridges in use, with their children
    while True:
        kids = {pid for pid, (dad, _) in procs.items() if dad in used and pid not in used}
        if not kids: break
        used |= kids
    return [(pid, cmd) for pid, (_, cmd) in procs.items()
            if pid not in used and not re.search(r'(^|[\\/\s"])window\.py(["\s]|$)', cmd)]


def _pid_alive(pid):
    import subprocess
    r = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH', '/FO', 'CSV'], capture_output=True, text=True,
                       creationflags=NOWIN, timeout=15)
    return f'"{pid}"' in (r.stdout or '')


def free_scanner(kill_orphans=True):
    """Libera lo scanner: chiude i programmi Epson aperti e i processi di SCN rimasti appesi (non questa finestra).
    I ponti TWAIN rimasti vivi NON si uccidono: gli chiedo di chiudere la passata come vuole TWAIN e aspetto che escano
    (ucciderli mentre lo scanner trasmette lo lascerebbe bloccato fino a quando non lo si spegne)."""
    import subprocess
    if os.name != 'nt': return                     # (4.0) su Linux e Mac non ci sono ne' i programmi Epson ne' i ponti TWAIN
    for exe in ('escndv.exe', 'escfg.exe', 'EEventManager.exe', 'EPSONScan.exe', 'EPSON Scan.exe'):
        subprocess.run(['taskkill', '/F', '/IM', exe], capture_output=True, creationflags=NOWIN)
    if not kill_orphans: return
    try:
        procs = _crit_procs()
    except Exception:
        log_line(traceback.format_exc()); return
    bridges = [pid for pid, cmd in procs if 'twain_bridge' in cmd and pid not in ACTIVE_BRIDGES]
    # (3.76) gli aiutanti dello scontorno di QUESTO SCN non si toccano (quelli di un SCN chiuso male escono da soli)
    others = [pid for pid, cmd in procs if 'twain_bridge' not in cmd and pid not in CUTPOOL.pids]
    if bridges:
        log_line(f'ponti TWAIN rimasti vivi {bridges}: chiedo di chiudere la passata e aspetto')
        bridge_stop(2)
        t0 = time.time()
        while bridges and time.time() - t0 < 45:
            time.sleep(1.5)
            bridges = [pid for pid in bridges if _pid_alive(pid)]
        for pid in bridges:                                   # ultima risorsa: non rispondono piu' da 45 s
            log_line(f'ponte TWAIN {pid} non risponde: lo chiudo')
            subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True, creationflags=NOWIN)
        if not ACTIVE_BRIDGES: bridge_stop(0)
    for pid in others:
        subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True, creationflags=NOWIN)


_DIAG_T = [0.0]


def diag_epson():
    """Una volta ogni 10 minuti: nel log cosa vede Windows (dispositivo USB, servizi e programmi Epson), per capire chi tiene lo scanner."""
    import subprocess
    if time.time() - _DIAG_T[0] < 600: return
    _DIAG_T[0] = time.time()
    ps = ("Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match 'EPSON|Perfection|V600|scanner' } "
          "| ForEach-Object { 'DEV ' + $_.Status + ' | ' + $_.Class + ' | ' + $_.FriendlyName + ' | ' + $_.InstanceId }; "
          "Get-Service -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'stisvc|Epson|EPSON|esc' -or $_.DisplayName -match 'EPSON|Epson|Immagini|Image' } "
          "| ForEach-Object { 'SVC ' + $_.Status + ' | ' + $_.Name + ' | ' + $_.DisplayName }; "
          "Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -match 'esc|epson|EEvent|twain' } "
          "| ForEach-Object { 'PROC ' + $_.Id + ' | ' + $_.ProcessName }")
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, creationflags=NOWIN, timeout=40)
        for ln in (r.stdout or '').splitlines()[:40]:
            if ln.strip(): log_line('  diag ' + ln.strip())
    except Exception as e:
        log_line(f'  diag non riuscita: {e}')


def _sc(args, t=20):
    import subprocess
    if os.name != 'nt': raise OSError('sc: Windows only')      # (5.34) su Linux "sc" puo' essere un altro programma
    return subprocess.run(['sc'] + args, capture_output=True, text=True, creationflags=NOWIN, timeout=t)


def wia_state():
    try:
        out = _sc(['query', 'stisvc']).stdout or ''
    except Exception:
        return '?'
    for s in ('RUNNING', 'STOP_PENDING', 'START_PENDING', 'STOPPED'):
        if s in out: return s
    return '?'


def _wait_state(target, secs):
    for _ in range(int(secs * 2)):
        if wia_state() == target: return True
        time.sleep(0.5)
    return False


def restart_epson_service():
    """Il servizio Epson (EpsonScanSvc / escsvc64) tiene la porta USB dello scanner: se resta appeso il driver dice
    'Impossibile comunicare' anche con lo scanner appena riacceso. Lo riavvio (con la richiesta di Windows: tu premi Si),
    insieme al servizio scanner di Windows."""
    import subprocess
    if non_windows('riavvio dei servizi Epson'): return False
    p = os.path.join(HERE, 'ripara_scanner.ps1')
    with open(p, 'w', encoding='utf-8-sig') as f:
        f.write("$names = @('EpsonScanSvc','stisvc')\r\n"
                "foreach ($n in $names) { Stop-Service $n -Force -ErrorAction SilentlyContinue }\r\n"
                "Start-Sleep 2\r\n"
                "Get-Process escsvc64,escsvc,escndv,EEventManager -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue\r\n"
                "foreach ($n in $names) { $s = Get-CimInstance Win32_Service | Where-Object Name -eq $n; "
                "if ($s.Started -and $s.ProcessId) { Stop-Process -Id $s.ProcessId -Force -ErrorAction SilentlyContinue } }\r\n"
                "Start-Sleep 1\r\n"
                "foreach ($n in @('stisvc','EpsonScanSvc')) { Start-Service $n -ErrorAction SilentlyContinue }\r\n")
    cmd = f"Start-Process powershell -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"{p}\"'"
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-Command', cmd], capture_output=True, text=True, creationflags=NOWIN, timeout=180)
        ok = r.returncode == 0
    except Exception as e:
        log_line(f'riparazione servizio Epson non riuscita: {e}'); return False
    log_line('servizi Epson e scanner riavviati' if ok else f'riavvio servizi rifiutato: {(r.stderr or "")[:200]}')
    return ok


def restart_wia():
    """Riavvia il servizio scanner di Windows (stisvc).
    1) prima prova senza permessi di amministratore (funziona solo se Windows lo consente);
    2) altrimenti con l'autorizzazione di Windows, chiudendo anche il processo se il servizio resta appeso.
    -> True riavviato, False no, None = la persona non ha dato il permesso (5.34)"""
    import subprocess
    if non_windows('riavvio del servizio scanner'): return False
    try:
        r = _sc(['stop', 'stisvc'])
        if r.returncode != 5:                                   # 5 = accesso negato
            if _wait_state('STOPPED', 15) or wia_state() == 'STOPPED':
                _sc(['start', 'stisvc'])
                if _wait_state('RUNNING', 20):
                    log_line('servizio scanner riavviato (senza amministratore)'); return True
    except Exception:
        log_line(traceback.format_exc())
    p = os.path.join(HERE, 'riavvia_scanner.ps1')
    with open(p, 'w', encoding='utf-8-sig') as f:
        f.write("Stop-Service stisvc -Force -ErrorAction SilentlyContinue\r\nStart-Sleep 2\r\n"
                "$s = Get-CimInstance Win32_Service | Where-Object Name -eq 'stisvc'\r\n"
                "if ($s.Started -and $s.ProcessId) { Stop-Process -Id $s.ProcessId -Force }\r\n"
                "Start-Sleep 1\r\nStart-Service stisvc\r\n")
    cmd = f"Start-Process powershell -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"{p}\"'"
    r = subprocess.run(['powershell', '-NoProfile', '-Command', cmd + ' -ErrorAction Stop'], capture_output=True, creationflags=NOWIN, timeout=180)
    if r.returncode:                                            # (5.34) permesso non dato: lo script non e' partito. Il servizio di prima gira ancora, e il registro diceva "riavviato"
        log_line(f'servizio scanner NON riavviato: il permesso di amministratore non e\' stato dato (codice {r.returncode})'); return None
    if _wait_state('RUNNING', 20):
        log_line('servizio scanner riavviato (con autorizzazione)'); return True
    log_line('servizio stisvc non ripartito')
    return False


SETUP_PS = r'''
$ErrorActionPreference = 'Continue'
$log = @()
# 1) (5.32) gli scanner (classe "Image" di Windows) con la loro porta USB e gli hub: prima di cambiare si scrive com'era (originali.py)
$ids = @()
Get-PnpDevice -Class Image -ErrorAction SilentlyContinue | ForEach-Object {
  $ids += $_.InstanceId
  $p = (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName 'DEVPKEY_Device_Parent' -ErrorAction SilentlyContinue).Data
  if ($p) { $ids += $p }
}
$ids = @($ids | Select-Object -Unique)
$hubs = @(Get-CimInstance -Namespace root\wmi -ClassName MSPower_DeviceEnable -ErrorAction SilentlyContinue | Where-Object { $_.InstanceName -like '*USB*' -and $_.Enable })
$log += (@($ids | ForEach-Object { "dev|$_" }) + @($hubs | ForEach-Object { "hub|$($_.InstanceName)" }) | & '@PY@' -I -B '@ORIG@' --salva 2>&1 | Out-String).Trim()
# 2) se il servizio cade, Windows lo riavvia da solo; parte con il PC
sc.exe failure stisvc reset= 60 actions= restart/2000/restart/2000/restart/5000 | Out-Null; $log += "riavvio automatico: $LASTEXITCODE"
sc.exe config stisvc start= auto | Out-Null; $log += "avvio automatico: $LASTEXITCODE"
# 3) niente sospensione USB nel piano energetico attivo
powercfg /setacvalueindex SCHEME_CURRENT 2a737441-1930-4402-8d77-b2bebba308a3 48e6b7a6-50f5-4782-a5d4-53bb8f07e226 0
powercfg /setdcvalueindex SCHEME_CURRENT 2a737441-1930-4402-8d77-b2bebba308a3 48e6b7a6-50f5-4782-a5d4-53bb8f07e226 0
powercfg /setactive SCHEME_CURRENT
# 4) QUALSIASI scanner collegato e la sua porta USB non vanno mai a riposo
foreach ($id in $ids) {
  $dp = "HKLM:\SYSTEM\CurrentControlSet\Enum\$id\Device Parameters"
  if (Test-Path $dp) {
    foreach ($n in 'EnhancedPowerManagementEnabled','SelectiveSuspendEnabled','AllowIdleIrpInD3','DeviceSelectiveSuspended') { New-ItemProperty -Path $dp -Name $n -Value 0 -PropertyType DWord -Force | Out-Null }
    $log += "scanner usb: $id"
  }
}
# 5) "consenti al computer di spegnere questo dispositivo" disattivato sugli hub USB
$hubs | ForEach-Object { Set-CimInstance -InputObject $_ -Property @{Enable=$false} -ErrorAction SilentlyContinue; $log += "hub: $($_.InstanceName)" }
$log | Out-File -Encoding utf8 (Join-Path $PSScriptRoot 'sempre_attivo.txt')
'''


def setup_always_on():
    """Configurazione una tantum (una sola richiesta di autorizzazione di Windows)."""
    import subprocess
    if non_windows('scanner sempre attivo'): return False
    p = os.path.join(HERE, 'sempre_attivo.ps1')
    try: originali.salva_energia()                                                                    # (5.32)
    except Exception: log_line(traceback.format_exc())
    q = lambda x: x.replace("'", "''")
    py = os.path.join(os.path.dirname(sys.executable), 'python.exe')
    with open(p, 'w', encoding='utf-8-sig') as f: f.write(SETUP_PS.replace('@PY@', q(py)).replace('@ORIG@', q(os.path.join(HERE, 'originali.py'))))
    done = os.path.join(HERE, 'sempre_attivo.txt')
    if os.path.exists(done): os.remove(done)
    cmd = f"Start-Process powershell -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"{p}\"'"
    subprocess.run(['powershell', '-NoProfile', '-Command', cmd], capture_output=True, creationflags=NOWIN, timeout=300)
    ok = os.path.exists(done)
    log_line('configurazione sempre attivo: ' + (open(done, encoding='utf-8-sig').read().replace('\n', ' | ') if ok else 'annullata o non riuscita'))
    return ok


def epson_settings_exe():
    """EPSON Scan Settings (timer di sospensione e spegnimento dello scanner)"""
    win = os.environ.get('WINDIR', r'C:\Windows')
    for p in (os.path.join(win, 'twain_32', 'escndv', 'escfg.exe'), os.path.join(win, 'escndv', 'escfg.exe'),
              r'C:\Program Files (x86)\epson\escndv\escfg.exe', r'C:\Program Files\epson\escndv\escfg.exe'):
        if os.path.exists(p): return p
    return None


_AWAKE = [None]


def keep_awake(on):
    """Durante il lavoro impedisce al PC di andare in sospensione (niente scansioni interrotte dallo stand-by).
    (4.15) Windows: SetThreadExecutionState · macOS: caffeinate · Linux: systemd-inhibit (se c'e')."""
    if os.name == 'nt':
        try:
            import ctypes
            ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))
        except Exception:
            pass
        return
    import shutil as _sh, subprocess as _sp
    p = _AWAKE[0]
    if on:
        if p is not None and p.poll() is None: return
        if sys.platform == 'darwin' and _sh.which('caffeinate'): cmd = ['caffeinate', '-i', '-w', str(os.getpid())]
        elif _sh.which('systemd-inhibit'): cmd = ['systemd-inhibit', '--what=sleep:idle', '--who=SCN', '--why=scanning', 'sleep', '86400']
        else: return
        try: _AWAKE[0] = _sp.Popen(cmd, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
        except Exception: _AWAKE[0] = None
    elif p is not None:
        try: p.terminate()
        except Exception: pass
        _AWAKE[0] = None


class Health(threading.Thread):
    """Controlla di continuo, senza muovere lo scanner, che sia collegato e che il servizio di Windows sia attivo.
    Stati: pronto, scollegato, servizio (servizio scanner fermo), sconosciuto."""

    def __init__(self, on_change):
        super().__init__(daemon=True)
        self.state = 'sconosciuto'; self.name = ''; self.on_change = on_change; self._last = 0.0
        self._lock = threading.Lock(); self._svc_t = 0.0; self._svc = True; self.ready_since = 0.0

    def _service_ok(self):
        import subprocess
        if time.time() - self._svc_t > 15:
            try:
                r = subprocess.run(['sc', 'query', 'stisvc'], capture_output=True, text=True, creationflags=NOWIN, timeout=10)
                self._svc = 'RUNNING' in (r.stdout or '')
            except Exception:
                self._svc = True
            self._svc_t = time.time()
        return self._svc

    def _andato(self):
        w = getattr(self, 'worker', None)                               # (5.33) quello di prima non c'e' piu'
        if w: w.film_retry()

    def check(self, force=False):
        with self._lock:
            if not force and time.time() - self._last < 3: return self.state
            self._last = time.time()
            new, name = 'sconosciuto', ''
            be = CFG.get('backend', driver_serie())
            try:
                if be == 'cartella':
                    n = len(pending_arrivals())
                    new, name = 'pronto', 'INBOX FOLDER' + (f' · {n} WAITING' if n else '')    # (4.99) era in italiano
                elif os.name != 'nt' and (be in SOLO_WINDOWS or not CFG.get('id')): pass         # (5.34) nessuno scelto: non si sa
                elif be in ('twain', 'twain64', 'wsd', 'ipp', 'esclusb', 'ica'):
                    # TWAIN non si interroga senza aprire il driver: lo verifico alla passata
                    new, name = 'pronto', CFG.get('name') or 'TWAIN'
                elif be == 'escl':
                    import escl
                    st = escl.status(escl.normalize(CFG.get('id') or ''))
                    new, name = ('scollegato', '') if st is None else ('pronto', CFG.get('name') or 'NETWORK SCANNER')
                elif be == 'remoto':                       # (5.32) l'altro SCN risponde? (non serve che sia libero: c'e' la fila)
                    import condivisione
                    try:
                        cerca = force or time.time() - getattr(self, '_cerca_t', 0) > 30     # ha cambiato indirizzo? ogni tanto si cerca
                        if cerca: self._cerca_t = time.time()
                        st = condivisione.Remoto(CFG.get('id'), ricorda=True).stato(cercalo=cerca)
                        new, name = ('pronto' if st.get('ok') else 'scollegato'), condivisione.nome_remoto(CFG.get('id'))
                    except (OSError, RuntimeError): new, name = 'scollegato', ''
                elif be == 'sane':
                    # SANE non si interroga ogni 3 secondi (aprire il driver muove lo scanner): si verifica alla passata
                    new, name = 'pronto', CFG.get('name') or 'UNIVERSAL DRIVER'
                else:
                    import pythoncom, win32com.client
                    pythoncom.CoInitialize()
                    if not self._service_ok():
                        new = 'servizio'
                    else:
                        import scanners
                        dm = win32com.client.Dispatch('WIA.DeviceManager')
                        di, n = scanners.pick_wia(dm, CFG.get('id'), CFG.get('name'))
                        new, name = ('pronto', n) if di is not None else ('scollegato', '')
            except Exception:
                new = 'sconosciuto'
            if be == 'wia' and new == 'pronto' and name:                # (5.33) anche se resta 'pronto' puo' essere cambiato lo scanner
                scanner_seen(name)
                if new == self.state and name != self.name: self._andato(); self.name = name; self.on_change(new, name)
            if new != self.state:
                if new == 'scollegato': self._andato()
                if new == 'pronto': self.ready_since = time.time()
                self.state, self.name = new, name
                if new in ('scollegato', 'servizio'):
                    log_line(f'stato scanner: {new}')
                    try:
                        import scanners
                        for ln in scanners.wia_raw() if os.name == 'nt' else (): log_line('  WIA ' + ln)
                    except Exception:
                        pass
                self.on_change(new, name)
            return self.state

    def run(self):
        while True:
            w = getattr(self, 'worker', None)
            if not (w and w.busy):            # mentre scansiona non lo disturbo
                try: self.check()
                except Exception: pass
            time.sleep(4)


def usb_no_suspend():
    """Disattiva la sospensione selettiva USB nel piano di alimentazione attuale (lo scanner non 'sparisce' piu')."""
    import subprocess
    if os.name != 'nt': return False               # (4.0) solo Windows mette a dormire le porte USB in questo modo
    try: originali.salva_energia()                 # (5.32) com'era prima (originali.py --ripristina lo rimette)
    except Exception: log_line(traceback.format_exc())
    sub, sett = '2a737441-1930-4402-8d77-b2bebba308a3', '48e6b7a6-50f5-4782-a5d4-53bb8f07e226'
    ok = True
    for kind in ('/setacvalueindex', '/setdcvalueindex'):
        r = subprocess.run(['powercfg', kind, 'SCHEME_CURRENT', sub, sett, '0'], capture_output=True, text=True, creationflags=NOWIN)
        ok &= r.returncode == 0
    subprocess.run(['powercfg', '/setactive', 'SCHEME_CURRENT'], capture_output=True, creationflags=NOWIN)
    return ok


# ------------------------------------------------------------------ (4.27) VERSO: IL LATO LUNGO DEL TUO ARCHIVIO
def _orient_prior():
    """quante foto del tuo archivio, gia' messe dritte, hanno il lato lungo verticale: e' l'indizio del lato lungo per il
    verso automatico (engine.auto_orient). Si leggono solo le intestazioni dei PNG: un attimo anche con mille foto."""
    import struct
    try:
        v = o = 0
        for f in os.listdir(DIR_PRONTE):
            if not f.lower().endswith('.png') or LY.get('back') in f: continue   # (5.03)
            try:
                with open(os.path.join(DIR_PRONTE, f), 'rb') as fh: hd = fh.read(24)
                if hd[:8] != b'\x89PNG\r\n\x1a\n': continue
                w, h = struct.unpack('>II', hd[16:24])
            except Exception:
                continue
            if abs(w - h) < 0.05 * max(w, h): continue
            if h > w: v += 1
            else: o += 1
        if v + o >= 20:
            engine.ORIENT_PRIOR['verticali'] = (v + 1.0) / (v + o + 2.0)
            log_line(f'verso: nel tuo archivio {v} foto verticali e {o} orizzontali (indizio del lato lungo)')
    except Exception:
        pass


threading.Thread(target=_orient_prior, daemon=True).start()



# (4.96) scelta della cartella dell'archivio con la finestra del sistema
def pick_folder_native(iniziale=None, titolo='SCN: choose the folder for your archive'):
    """-> percorso scelto, '' se annullato, None se non c'e' una finestra di sistema da usare"""
    import subprocess
    ini = iniziale if iniziale and os.path.isdir(iniziale) else os.path.expanduser('~')
    try:
        if os.name == 'nt':
            q = lambda x: "'" + str(x).replace("'", "''") + "'"
            ps = ("Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Application]::EnableVisualStyles(); "
                  "$o = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false; Opacity=0}; $o.Show(); $o.Activate(); "
                  "$d = New-Object System.Windows.Forms.FolderBrowserDialog; $d.ShowNewFolderButton = $true; "
                  f"$d.Description = {q(titolo)}; $d.SelectedPath = {q(ini)}; "
                  "$r = $d.ShowDialog($o); $o.Close(); [Console]::OutputEncoding = [Text.Encoding]::UTF8; "
                  "if ($r -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }")
            r = subprocess.run(['powershell', '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-Command', ps],
                               capture_output=True, timeout=1800, creationflags=NOWIN)
            return r.stdout.decode('utf-8', 'replace').strip().splitlines()[-1].strip() if r.stdout.strip() else ''
        if sys.platform == 'darwin':
            sc = f'POSIX path of (choose folder with prompt "{titolo}" default location (POSIX file "{ini}"))'
            r = subprocess.run(['osascript', '-e', sc], capture_output=True, timeout=1800)
            return r.stdout.decode('utf-8', 'replace').strip().rstrip('/') if r.returncode == 0 else ''
        import shutil
        if shutil.which('zenity'):
            r = subprocess.run(['zenity', '--file-selection', '--directory', '--title', titolo, '--filename', ini.rstrip('/') + '/'],
                               capture_output=True, timeout=1800)
            return r.stdout.decode('utf-8', 'replace').strip() if r.returncode == 0 else ''
        if shutil.which('kdialog'):
            r = subprocess.run(['kdialog', '--getexistingdirectory', ini, '--title', titolo], capture_output=True, timeout=1800)
            return r.stdout.decode('utf-8', 'replace').strip() if r.returncode == 0 else ''
    except Exception:
        log_line('scelta cartella: finestra di sistema non riuscita: ' + traceback.format_exc()[-300:])
    return None


def set_out_folder(p):
    """salva la cartella scelta (None/'' = torna a quella standard) -> (ok, messaggio inglese, cartella che si usera')"""
    if not p:
        try:
            if os.path.exists(CARTELLA_CFG): os.remove(CARTELLA_CFG)
        except Exception:
            with open(CARTELLA_CFG, 'w', encoding='utf-8') as fh: fh.write('')
        log_line('cartella archivio: di nuovo quella standard ' + OUT_STANDARD)
        return True, 'Archive folder: back to the standard one. Close SCN and open it again to use it.', OUT_STANDARD
    p = os.path.abspath(os.path.expanduser(str(p).strip().strip('"')))
    if not os.path.isabs(p): return False, 'Not a full folder path.', None
    o, prof = LY.choose(p, chosen=True)                                                              # (5.03) archivio vecchio -> legacy, se no SCANS
    if os.path.normcase(os.path.abspath(o)).startswith(os.path.normcase(os.path.abspath(HERE)) + os.sep):
        return False, 'Choose a folder outside the program folder.', None
    try:
        os.makedirs(o, exist_ok=True)
        t = os.path.join(o, '.scn_prova'); open(t, 'w').close(); os.remove(t)
        if prof == 'en': LY.ensure_en(o, app_version())                                              # (5.03) mai in un archivio legacy
    except Exception as e:
        return False, f'SCN cannot write in that folder: {e}', None
    with open(CARTELLA_CFG, 'w', encoding='utf-8') as fh: fh.write(p)
    log_line(f'cartella archivio scelta: {p} (archivio in {o}, nomi {prof}, dal prossimo avvio)')    # (5.03)
    return True, 'Archive folder saved. Close SCN and open it again: from then on the photos are saved there.', o


if OUT_SCELTA_AVVIO and OUT == OUT_STANDARD:
    log_line(f'cartella archivio scelta non usabile ({OUT_SCELTA_AVVIO}): uso quella standard {OUT_STANDARD}')
log_line(f'archivio: {OUT} · nomi {PROFILO}')                                                  # (5.03) profilo e radice, una volta
