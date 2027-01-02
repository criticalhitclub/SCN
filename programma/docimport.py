"""Scansioni per Documents. Una pagina alla volta, senza passare dalla coda di Output."""
import io
import os
import re

import numpy as np
from PIL import Image, ImageOps


EXTENSIONS = ('.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.webp', '.gif', '.pdf')


def _pdf_counts(data, name):
    """Conta solo i marcatori visibili, saltando immagini e testo OCR negli stream."""
    stream = re.compile(rb'>>\s*stream\r?\n')
    page = re.compile(rb'/Type\s*/Page\b')
    tree = re.compile(rb'<<[^<>]*/Type\s*/Pages\b[^<>]*')
    start = leaves = total = 0
    while True:
        body = stream.search(data, start)
        stop = body.start() if body else len(data)
        leaves += sum(1 for _ in page.finditer(data, start, stop))
        for node in tree.finditer(data, start, stop):
            count = re.search(rb'/Count\s+(\d+)\b', node[0])
            if count:
                total = max(total, int(count[1]))
        if not body:
            return leaves, total
        end = data.find(b'endstream', body.end())
        if end < 0:
            raise RuntimeError(f'{name}: incomplete PDF stream')
        start = end + len(b'endstream')


def _pdf(data, name):
    """Come in Output, solo PDF di scansioni con una immagine per pagina."""
    import core

    if b'%PDF-' not in data[:1024] or b'%%EOF' not in data[-1024:]:
        raise RuntimeError(f'{name}: invalid or incomplete PDF')
    # Il lettore salta i formati non supportati anche in modalita' strict.
    # Controlliamo i fogli dichiarati quando l'albero delle pagine e' leggibile.
    declared = _pdf_counts(data, name)
    count = 0
    for img, dpi in core._pdf_pages(data, name, strict=True):
        count += 1
        yield img, max(1, round(dpi))
        del img
    if not count:
        raise RuntimeError(f'{name}: no scanned image inside this PDF')
    for expected in declared:
        if expected and count != expected:
            raise RuntimeError(f'{name}: found {count} scanned images for {expected} PDF pages. '
                               'Each page must contain one scanned image.')


def _frames(im):
    """Come core._split_pages, distingue le miniature TIFF dalle pagine piccole."""
    n = getattr(im, 'n_frames', 1)
    if im.format != 'TIFF' or n == 1:
        yield from range(n)
        return
    sizes, reduced, tagged = [], set(), set()
    for i in range(n):
        im.seek(i)
        sizes.append(im.width * im.height)
        flags = im.tag_v2.get(254, 0)
        if flags & 1 or im.tag_v2.get(255) == 2:
            reduced.add(i)
        elif flags & 2 or 297 in im.tag_v2:
            tagged.add(i)
    largest = max(sizes)
    for i, size in enumerate(sizes):
        if i in reduced:
            continue
        if size * 4 < largest and i not in tagged:
            import core
            if core._tiff_preview(im, i, sizes, reduced):
                continue
        yield i


def _bgr(im):
    im.load()
    if im.getexif().get(274, 1) != 1:
        im = ImageOps.exif_transpose(im)
    if im.mode.startswith('I;16'):
        # La conversione diretta di Pillow a RGB tronca i valori oltre 255.
        gray = (np.asarray(im) >> 8).astype(np.uint8)
        return np.repeat(gray[:, :, None], 3, axis=2)
    if 'A' in im.getbands() or 'transparency' in im.info:
        rgba = im.convert('RGBA')
        rgb = Image.new('RGB', im.size, 'white')
        rgb.paste(rgba, mask=rgba.getchannel('A'))
    else:
        rgb = im if im.mode == 'RGB' else im.convert('RGB')
    return np.ascontiguousarray(np.asarray(rgb)[:, :, ::-1])


def pages(data, name):
    """Genera coppie (BGR uint8, dpi intero). Pubblicare il lotto solo a fine iterazione."""
    ext = os.path.splitext(name)[1].lower()
    if ext not in EXTENSIONS:
        raise ValueError(f'{name}: unsupported document format')
    if ext == '.pdf':
        yield from _pdf(data, name)
        return
    with Image.open(io.BytesIO(data), formats=('PNG', 'JPEG', 'TIFF', 'GIF', 'WEBP', 'BMP')) as im:
        found = False
        for i in _frames(im):
            im.seek(i)
            try:
                dpi = float(im.info['dpi'][0])
            except (KeyError, TypeError, IndexError, ValueError):
                dpi = 300
            found = True
            yield _bgr(im), round(dpi) if 30 <= dpi <= 20000 else 300
        if not found:
            raise RuntimeError(f'{name}: no document pages found')
