"""SCN - PDF: le scansioni su pagine A4, dritte, su fondo bianco.

Scrittore minimo, senza pacchetti in piu': ogni pagina e' un JPEG appoggiato sulla pagina. Si scrive una pagina alla
volta, quindi anche un archivio intero non riempie la memoria.

Regole della pagina (niente da scegliere):
  - A4 in piedi, sempre; sdraiata solo per un originale largo che in piedi non ci starebbe alla sua misura vera
    (un foglio A4 messo di traverso): si gira la pagina, non l'originale;
  - l'originale sta alla sua MISURA VERA, al centro; se e' piu' grande della pagina si rimpicciolisce fino a starci;
  - se e' grande quasi quanto la pagina (un documento A4) la riempie tutta;
  - dove la carta non e' rettangolare (scontorno) sotto c'e' il bianco;
  - sulla pagina non si superano i 300 dpi (un A4 a 300 dpi sono 8,7 megapixel).
"""
import os, zlib, datetime
import numpy as np
import cv2

A4 = (595.2756, 841.8898)          # punti tipografici (1/72 di pollice) = 210 x 297 mm
MAX_DPI = 300.0
QUALITY = 90


def load_page(path):
    """file (PNG con trasparenza, JPG, TIFF) -> (immagine 8 bit su fondo bianco: BGR oppure grigio, dpi, profilo ICC o None)"""
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        d = im.info.get('dpi'); icc = im.info.get('icc_profile')
        try: dpi = float(d[0]) if d else 300.0
        except Exception: dpi = 300.0
        if not 30 <= dpi <= 20000: dpi = 300.0
        if im.mode in ('I;16', 'I;16B', 'I;16L', 'I'):
            a = np.array(im).astype(np.float32); a = (a / max(1.0, float(a.max())) * 255.0).astype(np.uint8)
            return a, dpi, None
        gray = im.mode in ('L', 'LA', '1')
        arr = np.array(im.convert('LA' if gray else 'RGBA'))
    al = arr[..., -1:].astype(np.float32) / 255.0
    col = arr[..., :-1].astype(np.float32)
    flat = (col * al + 255.0 * (1.0 - al) + 0.5).astype(np.uint8)
    if gray: return np.ascontiguousarray(flat[..., 0]), dpi, None
    return np.ascontiguousarray(flat[..., ::-1]), dpi, (icc if icc and len(icc) > 128 else None)


def layout(px_w, px_h, dpi):
    """-> (pagina (w, h) in punti, (x, y, w, h) dell'immagine sulla pagina in punti, dpi sulla pagina)"""
    w, h = px_w / dpi * 72.0, px_h / dpi * 72.0
    page = A4
    if w > h * 1.02 and (w > A4[0] * 1.005 or h > A4[1] * 1.005): page = (A4[1], A4[0])   # sdraiata solo se in piedi non ci sta
    s = min(1.0, page[0] / w, page[1] / h)
    if w * s > page[0] * 0.96 and h * s > page[1] * 0.96:      # un foglio grande quanto la pagina: la riempie
        s = min(page[0] / w, page[1] / h)
    W, H = w * s, h * s
    return page, ((page[0] - W) / 2.0, (page[1] - H) / 2.0, W, H), dpi / s


class Writer:
    """PDF 1.4 scritto in avanti: add() per ogni pagina, close() alla fine."""

    def __init__(self, path, title='SCN', producer='SCN'):
        self.path = path; self.tmp = path + '.tmp'
        self.fh = open(self.tmp, 'wb'); self.off = {}; self.n = 2; self.pages = []; self.icc = {}
        self.title, self.producer = title, producer
        self._w(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')

    def _w(self, b): self.fh.write(b)

    def _obj(self, i, body, stream=None):
        self.off[i] = self.fh.tell()
        self._w(b'%d 0 obj\n' % i); self._w(body)
        if stream is not None:
            self._w(b'\nstream\n'); self._w(stream); self._w(b'\nendstream')
        self._w(b'\nendobj\n')

    def _new(self):
        self.n += 1; return self.n

    def _icc(self, icc):
        k = (len(icc), zlib.crc32(icc))
        if k not in self.icc:
            i = self._new(); z = zlib.compress(icc, 9)
            self._obj(i, b'<< /N 3 /Alternate /DeviceRGB /Filter /FlateDecode /Length %d >>' % len(z), z)
            self.icc[k] = i
        return self.icc[k]

    @staticmethod
    def _pdfstr(t):
        """testo -> stringa PDF in WinAnsi (quello che non ci sta diventa '?')"""
        b = t.encode('cp1252', 'replace')
        return b'(' + b.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)') + b')'

    def add(self, img, dpi, icc=None, lines=None):
        """img: BGR oppure grigio, 8 bit, gia' su fondo bianco. lines (3.82): il testo letto sulla pagina,
        [(testo, x0, y0, x1, y1)] in frazioni della pagina: va SOTTO l'immagine, invisibile, cosi' il PDF si puo'
        cercare e il testo si puo' selezionare e copiare."""
        ph, pw = img.shape[:2]
        page, (x, y, W, H), eff = layout(pw, ph, dpi)
        if eff > MAX_DPI * 1.02:
            f = MAX_DPI / eff
            img = cv2.resize(img, (max(1, int(round(pw * f))), max(1, int(round(ph * f)))), interpolation=cv2.INTER_AREA)
            ph, pw = img.shape[:2]
        ok, jpg = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])
        if not ok: raise RuntimeError('JPEG not written')   # (5.01)
        jpg = jpg.tobytes()
        if img.ndim == 2: cs = b'/DeviceGray'
        elif icc: cs = b'[/ICCBased %d 0 R]' % self._icc(icc)
        else: cs = b'/DeviceRGB'
        im = self._new()
        self._obj(im, b'<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace %s /BitsPerComponent 8 '
                      b'/Filter /DCTDecode /Length %d >>' % (pw, ph, cs, len(jpg)), jpg)
        c = ('q %.4f 0 0 %.4f %.4f %.4f cm /Im0 Do Q' % (W, H, x, y)).encode('ascii')
        font = b''
        if lines:
            if not getattr(self, 'font', None):
                self.font = self._new()
                self._obj(self.font, b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
            font = b' /Font << /F1 %d 0 R >>' % self.font
            t = [b'BT 3 Tr']                                           # 3 Tr = testo invisibile
            for txt, x0, y0, x1, y1 in lines:
                txt = ' '.join(str(txt).split())
                if not txt: continue
                bw_, bh_ = (x1 - x0) * W, (y1 - y0) * H
                size = max(3.0, min(72.0, bh_ * 0.82))
                est = 0.5 * size * len(txt)                            # larghezza media di Helvetica: mezzo corpo a lettera
                tz = max(20.0, min(400.0, 100.0 * bw_ / max(est, 0.1)))
                t.append(b'/F1 %.2f Tf %.1f Tz 1 0 0 1 %.2f %.2f Tm ' % (size, tz, x + x0 * W, y + H - y1 * H + 0.18 * bh_) + self._pdfstr(txt) + b' Tj')
            t.append(b'ET')
            c = b'\n'.join(t) + b'\n' + c
        ct = self._new(); self._obj(ct, b'<< /Length %d >>' % len(c), c)
        pg = self._new()
        self._obj(pg, b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.4f %.4f] /Resources << /XObject << /Im0 %d 0 R >>%s >> '
                      b'/Contents %d 0 R >>' % (page[0], page[1], im, font, ct))
        self.pages.append(pg)

    @staticmethod
    def _txt(s):
        b = s.encode('utf-16-be')
        return b'<FEFF' + b.hex().upper().encode('ascii') + b'>'

    def close(self):
        if not self.pages:
            self.fh.close(); os.remove(self.tmp); raise RuntimeError('no pages')   # (5.01)
        info = self._new()
        d = datetime.datetime.now().strftime("D:%Y%m%d%H%M%S").encode('ascii')
        self._obj(info, b'<< /Title ' + self._txt(self.title) + b' /Producer ' + self._txt(self.producer) + b' /CreationDate (' + d + b') >>')
        self._obj(1, b'<< /Type /Catalog /Pages 2 0 R >>')
        self._obj(2, b'<< /Type /Pages /Count %d /Kids [%s] >>' % (len(self.pages), b' '.join(b'%d 0 R' % p for p in self.pages)))
        x = self.fh.tell()
        self._w(b'xref\n0 %d\n' % (self.n + 1)); self._w(b'0000000000 65535 f \n')
        for i in range(1, self.n + 1): self._w(b'%010d 00000 n \n' % self.off[i])
        self._w(b'trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (self.n + 1, info, x))
        self.fh.close()
        os.replace(self.tmp, self.path)
        return len(self.pages)

    def abort(self):
        try: self.fh.close(); os.remove(self.tmp)
        except Exception: pass


def write(path, files, title='SCN', producer='SCN', progress=None, texts=None, *, strict=False):
    """files: percorsi nell'ordine delle pagine. texts (3.82): {percorso: righe di testo} per il PDF cercabile.
    -> (pagine scritte, [file saltati])"""
    w = Writer(path, title, producer); skipped = []
    try:
        for i, f in enumerate(files):
            try:
                img, dpi, icc = load_page(f)
                w.add(img, dpi, icc, lines=(texts or {}).get(f))
            except Exception as e:
                if strict:
                    raise RuntimeError(f'PDF not saved. Check page {i + 1} ({os.path.basename(f)}) and retry. {e}') from e
                skipped.append((os.path.basename(f), str(e)[:80]))
            if progress: progress(i + 1, len(files))
        return w.close(), skipped
    except Exception:
        w.abort(); raise
