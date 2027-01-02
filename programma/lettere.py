"""Lettere: un ordine di fronti dell'archivio, senza rinominare o ricopiare le foto fino all'esportazione."""
import json
import os
import re
import shutil
import tempfile
import threading
import uuid

from PIL import Image

import animazione
import core
import layout as LY
import upath

_L = threading.Lock()
_ULTIME = {}                                           # solo le cartelle esportate in questa sessione
_FORMATI = {'png': '.png', 'jpeg': '.jpg', 'tiff': '.tif'}
_MANCA = 'A page is missing or has been replaced. Restore it or remove it from the letter.'
_CAMBIATA = 'A photo changed during export. Please try again.'
_ERRORE = 'This folder or file cannot be used.'
_INDICE = 'The letter list cannot be read.'


def _percorso(cartella, nome):
    p = os.path.join(cartella, nome)
    if animazione._link(cartella) or animazione._link(p): raise ValueError(_ERRORE)
    return p


def _indice():
    return _percorso(LY.path(core.OUT, 'tech'), 'letters.json' if LY.active() == 'en' else '_lettere.json')


def _pagine(v):
    return (isinstance(v, list) and len(v) >= 2 and
            all(isinstance(n, str) and re.fullmatch(r'CS_[0-9]{4,}', n) for n in v) and len(set(v)) == len(v))


def _id(x):
    return isinstance(x, str) and bool(re.fullmatch('[0-9a-f]{32}', x))


def _leggi():
    """Un indice che non si legge non equivale a una raccolta vuota."""
    try:
        with open(_indice(), encoding='utf-8') as f: gruppi = json.load(f)
    except FileNotFoundError: return {}
    except ValueError: raise ValueError(_INDICE) from None
    if not isinstance(gruppi, dict): raise ValueError(_INDICE)
    for k, g in gruppi.items():
        if not (_id(k) and isinstance(g, dict) and animazione.nome_valido(g.get('title')) and _pagine(g.get('pages'))
                and isinstance(g.get('uid'), dict) and all(_id(g['uid'].get(n)) for n in g['pages'])):
            raise ValueError(_INDICE)
    return gruppi


def _foto(n):
    return _percorso(core.DIR_PRONTE, n + '.png')


def _marca(n):
    # cestino.file_di sposta questo file con il fronte. UNDO lo riporta con lui, una nuova scansione no.
    return _percorso(core.DIR_FORME, n + '.letter.json')


def _uid(n):
    try:
        with open(_marca(n), encoding='utf-8') as f: d = json.load(f)
    except FileNotFoundError: return None
    except ValueError: raise ValueError(_INDICE) from None
    if not isinstance(d, dict) or not _id(d.get('uid')): raise ValueError(_INDICE)
    return d['uid']


def _gruppo(k, g):
    missing = [n for n in g['pages'] if not os.path.isfile(_foto(n)) or _uid(n) != g['uid'][n]]
    return dict(id=k, title=g['title'], pages=g['pages'], missing=missing)


def _salva(gruppi, k, titolo, pagine):
    if not animazione.nome_valido(titolo): raise ValueError('Choose a valid letter title (up to 60 characters).')
    if not _pagine(pagine): raise ValueError('Choose at least two different photo fronts.')
    prima = gruppi[k]['uid'] if k else {}
    uid = {}
    for n in pagine:
        if not os.path.isfile(_foto(n)): raise ValueError(_MANCA)
        uid[n] = _uid(n)
        if n in prima and uid[n] != prima[n]: raise ValueError(_MANCA)
    os.makedirs(core.DIR_FORME, exist_ok=True)
    for n in pagine:
        if not uid[n]:
            uid[n] = uuid.uuid4().hex
            upath.scrivi_dati(_marca(n), {'uid': uid[n]})
    k = k or uuid.uuid4().hex
    gruppi[k] = dict(title=titolo, pages=pagine, uid=uid)
    upath.scrivi_dati(_indice(), gruppi)
    return dict(ok=True, group=_gruppo(k, gruppi[k]))


def _stato(g):
    stato = []
    for n in g['pages']:
        p = _foto(n)
        if not os.path.isfile(p) or _uid(n) != g['uid'][n]: raise ValueError(_MANCA)
        st = os.stat(p)
        stato.append((st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size, st.st_ctime_ns))
    return stato


def _posa(tmp, titolo):
    i = 1
    while True:
        nome = titolo if i == 1 else f'{titolo} ({i})'
        dest = os.path.abspath(os.path.join(core.DIR_EXPORT, nome))
        if not os.path.lexists(dest):
            try:
                os.rename(tmp, dest)
                return dest
            except OSError:
                if not os.path.lexists(dest): raise
        i += 1


def _esporta(k, g, fmt, prima):
    """Una directory temporanea sullo stesso disco diventa visibile solo a lavoro completo."""
    if fmt not in ('png', 'jpeg', 'tiff'): raise ValueError('Choose PNG, JPEG or TIFF.')
    if animazione._link(core.DIR_EXPORT): raise ValueError(_ERRORE)
    os.makedirs(core.DIR_EXPORT, exist_ok=True)
    titolo = g['title']
    righe = []
    with tempfile.TemporaryDirectory(dir=core.DIR_EXPORT, prefix='.scn-letter-') as tmp:
        for i, n in enumerate(g['pages'], 1):
            nome = f'{titolo}_{i}{_FORMATI[fmt]}'
            src, dst = _foto(n), os.path.join(tmp, nome)
            if fmt == 'png':
                shutil.copyfile(src, dst)
                try:
                    with Image.open(dst, formats=['PNG']) as im: im.verify()
                except SyntaxError: raise ValueError(_ERRORE) from None
            else:
                # Il TIFF aspetta i master e le rotazioni in coda, quindi senza FILE_LOCK.
                core.export_file(src, dst, fmt)
            if not os.path.getsize(dst): raise ValueError(_ERRORE)
            righe.append(dict(page=i, id=n, file=nome))
        upath.scrivi_dati(os.path.join(tmp, 'manifest.json'), dict(id=k, title=titolo, format=fmt, pages=righe))
        with _L, core.FILE_LOCK:
            if _leggi().get(k) != g or _stato(g) != prima: raise ValueError(_CAMBIATA)
            st = os.stat(tmp)
            cartella = _posa(tmp, titolo)
            _ULTIME[k] = cartella, st
    return dict(ok=True, folder=cartella, files=[r['file'] for r in righe])


def apri(k):
    """Il client indica solo il gruppo. Il percorso arriva dall'ultima esportazione effettuata qui."""
    with _L:
        if not _id(k) or k not in _ULTIME: raise ValueError('Export this letter first.')
        p, st = _ULTIME[k]
        if (os.path.dirname(p) != os.path.abspath(core.DIR_EXPORT) or animazione._link(core.DIR_EXPORT)
                or animazione._link(p) or not os.path.isdir(p) or not os.path.samestat(st, os.stat(p))):
            raise ValueError('Export this letter first.')
        core.open_path(p)
    return dict(ok=True)


def azione(data):
    """Elenca, salva, dimentica o esporta le lettere dell'archivio corrente."""
    if not isinstance(data, dict): raise ValueError('Unknown letter command.')
    op, k = data.get('action'), data.get('id', '')
    with _L, core.FILE_LOCK:
        gruppi = _leggi()
        if op == 'list': return dict(ok=True, groups=[_gruppo(i, g) for i, g in gruppi.items()])
        if op not in ('save', 'delete', 'export'): raise ValueError('Unknown letter command.')
        if not (op == 'save' and k == '') and (not _id(k) or k not in gruppi):
            raise ValueError('This letter is no longer available.')
        if op == 'save':
            return _salva(gruppi, k, data.get('title'), data.get('pages'))
        if op == 'delete':
            del gruppi[k]
            upath.scrivi_dati(_indice(), gruppi)
            _ULTIME.pop(k, None)
            return dict(ok=True)
        g = gruppi[k]
        prima = _stato(g)
    return _esporta(k, g, data.get('fmt'), prima)
