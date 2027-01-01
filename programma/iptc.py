"""SCN - (5.33) INFO: i metadati IPTC scritti a mano, dentro i file delle foto (chiesto da chi usa SCN per un archivio).

SCN scrive gia' da solo un pacchetto XMP in ogni foto (testo e data letti sul retro, tipo di originale). Qui ci si AGGIUNGONO i
campi IPTC Core ed Extension compilati nel LOG (una foto o tante insieme), con i nomi dello standard: li leggono Lightroom, Bridge, Photoshop,
digiKam, i programmi d'archivio. Regole:
  - si salvano solo i campi cambiati a mano: gli altri continuano a essere quelli che SCN trova da solo;
  - una foto senza campi scritti a mano resta byte per byte com'era;
  - se i metadati li ha scritti un altro programma (Lightroom, ExifTool...) SCN li tiene tutti e aggiunge solo quello che manca;
  - l'immagine non si ricomprime mai: si cambia solo il pacchetto di testo (PNG, JPEG, TIFF), e la data del file resta quella.
Le ETICHETTE sono le parole chiave dello standard (dc:subject): si mettono e si tolgono a tante foto senza toccare le altre che hanno."""
import os, re, json, struct, time, threading, traceback, hashlib
import xml.etree.ElementTree as ET
from io import StringIO
import layout as LY, upath

NS = {'x': 'adobe:ns:meta/', 'rdf': 'http://www.w3.org/1999/02/22-rdf-syntax-ns#', 'dc': 'http://purl.org/dc/elements/1.1/',
      'xmp': 'http://ns.adobe.com/xap/1.0/', 'xmpRights': 'http://ns.adobe.com/xap/1.0/rights/', 'exif': 'http://ns.adobe.com/exif/1.0/',
      'photoshop': 'http://ns.adobe.com/photoshop/1.0/', 'MicrosoftPhoto': 'http://ns.microsoft.com/photo/1.0/',
      'Iptc4xmpCore': 'http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/', 'Iptc4xmpExt': 'http://iptc.org/std/Iptc4xmpExt/2008-02-29/'}
_TK = '{adobe:ns:meta/}xmptk'; _LANG = '{http://www.w3.org/XML/1998/namespace}lang'
# campo -> (proprieta' XMP, tipo): testo, alt (testo con la lingua), bag (elenco), seq (elenco ordinato)
CAMPI = {
    'title': ('dc:title', 'alt'), 'headline': ('photoshop:Headline', 'testo'), 'description': ('dc:description', 'alt'),
    'keywords': ('dc:subject', 'bag'), 'persons': ('Iptc4xmpExt:PersonInImage', 'bag'), 'event': ('Iptc4xmpExt:Event', 'alt'),
    'organisations': ('Iptc4xmpExt:OrganisationInImageName', 'bag'), 'date': ('photoshop:DateCreated', 'testo'),
    'sublocation': ('Iptc4xmpCore:Location', 'testo'), 'city': ('photoshop:City', 'testo'), 'state': ('photoshop:State', 'testo'),
    'country': ('photoshop:Country', 'testo'), 'country_code': ('Iptc4xmpCore:CountryCode', 'testo'),
    'creator': ('dc:creator', 'seq'), 'creator_job': ('photoshop:AuthorsPosition', 'testo'), 'credit': ('photoshop:Credit', 'testo'),
    'email': ('CI:CiEmailWork', 'testo'), 'website': ('CI:CiUrlWork', 'testo'),
    'copyright': ('dc:rights', 'alt'), 'usage': ('xmpRights:UsageTerms', 'alt'),
    'source': ('photoshop:Source', 'testo'), 'inventory': ('AO:AOSourceInvNo', 'testo'), 'physical': ('AO:AOPhysicalDescription', 'alt'),
    'job': ('photoshop:TransmissionReference', 'testo'), 'instructions': ('photoshop:Instructions', 'testo'), 'writer': ('photoshop:CaptionWriter', 'testo'),
}
ELENCHI = {k for k, (_p, t) in CAMPI.items() if t in ('bag', 'seq')}
_L = threading.RLock(); _MEM = {'mt': None, 'd': None}


def _core():
    import core
    return core


def _file(): return LY.path(_core().OUT, 'iptc')


def _q(p):
    a, b = p.split(':'); return '{%s}%s' % (NS[{'AO': 'Iptc4xmpExt', 'CI': 'Iptc4xmpCore'}.get(a, a)], b)


# ---------------------------------------------------------------- quello che ha scritto chi usa SCN
def _foto():
    """{nome: {campo: valore}} com'e' in memoria, SOLO DA LEGGERE: niente copia (con 2000 foto la copia a ogni foto costava 12 secondi a giro)"""
    p = _file()
    with _L:
        try: mt = os.stat(p).st_mtime_ns
        except OSError: return {}
        if _MEM['mt'] != mt:
            try:
                with open(p, encoding='utf-8') as fh: d = json.load(fh)
            except (OSError, ValueError):
                d = {}
            f = d.get('foto') if isinstance(d, dict) and isinstance(d.get('foto'), dict) else {}
            _MEM.update(mt=mt, d={'foto': {k: v for k, v in f.items() if isinstance(v, dict)}})
        return _MEM['d']['foto']


def leggi():
    """{'foto': {nome: {campo: valore}}}, una copia che si puo' cambiare"""
    return {'foto': json.loads(json.dumps(_foto()))}


def per_scrivere():
    """come leggi(), per chi poi salva: se il file c'e' ma non si legge non si riparte da vuoto (upath.leggi_dati)"""
    f = upath.leggi_dati(_file()).get('foto')
    return {'foto': {k: v for k, v in f.items() if isinstance(v, dict)} if isinstance(f, dict) else {}}


def _salva(d):
    p = _file(); os.makedirs(os.path.dirname(p), exist_ok=True)
    upath.scrivi_dati(p, d, sort_keys=True); _MEM['mt'] = None


def segnate():
    """le foto con dei campi scritti a mano: il loro tasto INFO e' acceso"""
    return {k: 1 for k, v in _foto().items() if any(v.values())}


def data_info(v):
    """Anno, mese e giorno di INFO. Un anno esplicito in formato ISO non è una stima dell'OCR."""
    m = re.fullmatch(r'(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?', v)
    if not m: return _core().engine.parse_date(v)
    y, mo, d = (int(s) if s else None for s in m.groups())
    if (mo is not None and not 1 <= mo <= 12) or (d is not None and not 1 <= d <= 31): return None
    return y, mo, d


def pulisci(k, v):
    """un campo come arriva dalla finestra -> testo (o elenco) in ordine"""
    togli = lambda s: re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]', '', str(s))
    if k in ELENCHI:
        v = v if isinstance(v, list) else re.split(r'[;\n]' if k in ('creator', 'organisations') else r'[;,\n]', togli(v or ''))
        return list(dict.fromkeys(x for x in (re.sub(r'\s+', ' ', togli(s)).strip()[:200] for s in v) if x))[:200]
    v = togli(v or '').replace('\r\n', '\n').strip()
    if k in ('description', 'usage', 'instructions', 'physical'): return v[:8000]
    v = re.sub(r'\s+', ' ', v)[:500]
    if k == 'country_code': return re.sub(r'[^A-Za-z]', '', v).upper()[:3]
    if k == 'date' and v:
        t = data_info(v)
        if not t:
            raise ValueError('Date not understood. Write it like 1958, 1958-07 or 1958-07-27.')
        return f'{t[0]:04d}' + (f'-{t[1]:02d}' if t[1] else '') + (f'-{t[2]:02d}' if t[1] and t[2] else '')
    return v


def di(nome):
    """i campi scritti a mano di questa foto (un retro prende quelli del suo fronte, tranne cio' che descrive l'immagine)"""
    c = _core(); f = LY.front_of(nome) if not c.FILM_NOME.fullmatch(nome) else nome
    r = {k: list(v) if isinstance(v, list) else v for k, v in (_foto().get(f) or {}).items()}
    if f == nome or c.FILM_NOME.fullmatch(nome):
        t = c.nomi_load().get(nome) if 'title' not in r else None
        if t: r['title'] = t                                   # il nome scritto sulla scheda e' anche il titolo
    else:
        for k in ('title', 'headline', 'description'): r.pop(k, None)
    return r


def impronta(nome):
    """'' se non c'e' niente di scritto a mano (tutto resta come nella 5.32); altrimenti cambia quando cambiano i campi"""
    r = di(nome)
    return hashlib.blake2b(json.dumps(r, sort_keys=True).encode(), digest_size=6).hexdigest() if r else ''


# ---------------------------------------------------------------- il pacchetto XMP
def _radice(xmp):
    if not xmp or '<!DOCTYPE' in xmp or '<!ENTITY' in xmp: return None
    a, b = xmp.find('<x:xmpmeta'), xmp.rfind('</x:xmpmeta>')
    t = xmp[a:b + 12] if a >= 0 and b > a else re.sub(r'<\?xpacket.*?\?>', '', xmp).strip('\ufeff\0 \r\n\t')
    try:
        for _e, (p, u) in ET.iterparse(StringIO(t), events=('start-ns',)):      # i prefissi degli altri programmi restano i loro
            if p and u not in NS.values() and p not in NS and not re.fullmatch(r'ns\d+', p): ET.register_namespace(p, u)
        r = ET.fromstring(t)
    except (ET.ParseError, ValueError): return None
    if r.tag == '{%s}RDF' % NS['rdf']: w = ET.Element('{%s}xmpmeta' % NS['x']); w.append(r); r = w
    return r if r.find('{%s}RDF' % NS['rdf']) is not None else None


for _p, _u in NS.items(): ET.register_namespace(_p, _u)


def _desc(r): return r.findall('{%s}RDF/{%s}Description' % (NS['rdf'], NS['rdf']))


def _scrivi_xmp(r):
    return '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>' + ET.tostring(r, encoding='unicode') + '<?xpacket end="w"?>'


def esterno(xmp):
    """il pacchetto l'ha riscritto un altro programma? (chi scrive XMP si firma in x:xmptk; SCN mette il suo nome o niente)"""
    m = re.search(r'x:xmptk\s*=\s*["\']([^"\']*)', xmp or '')
    return bool(m and m.group(1).strip() != 'SCN')


def _togli(r, q):
    for d in _desc(r):
        d.attrib.pop(q, None)
        for e in d.findall(q): d.remove(e)


def _nodo(q, tipo, v):
    e = ET.Element(q); R = '{%s}' % NS['rdf']
    if tipo == 'testo': e.text = v; return e
    g = ET.SubElement(e, R + {'alt': 'Alt', 'bag': 'Bag', 'seq': 'Seq'}[tipo])
    for x in ([v] if tipo == 'alt' else v):
        li = ET.SubElement(g, R + 'li'); li.text = x
        if tipo == 'alt': li.set(_LANG, 'x-default')
    return e


def _valore(e, tipo):
    li = e.findall('.//{%s}li' % NS['rdf'])
    if tipo in ('bag', 'seq'): return [x.text.strip() for x in li if x.text and x.text.strip()] or ([e.text.strip()] if not li and (e.text or '').strip() else [])
    if li: e = next((x for x in li if x.get(_LANG) == 'x-default'), li[0])
    return (e.text or '').strip()


def valori(xmp):
    """i campi che ci sono in un pacchetto, di chiunque sia -> {campo: valore}"""
    r = _radice(xmp); out = {}
    if r is None: return out
    for k, (p, t) in CAMPI.items():
        q = _q(p)
        for d in _desc(r):
            if p[:3] in ('AO:', 'CI:'): e = d.find(_q('Iptc4xmpExt:ArtworkOrObject' if p[0] == 'A' else 'Iptc4xmpCore:CreatorContactInfo') + '//' + q); a = next((x.get(q) for x in d.iter() if x.get(q)), None)
            else: e, a = d.find(q), d.get(q)
            v = _valore(e, t) if e is not None else ([a] if t in ('bag', 'seq') else a) if a else None
            if v: out[k] = v; break
    return out


def _gruppo(r, prop, elenco, voci):
    """un gruppo di dati dello standard (l'oggetto, il luogo, i contatti dell'autore): si cambiano solo le voci date, le altre che ci
    ha messo un altro programma restano. voci: [(nome, tipo, valore)], valore vuoto = via"""
    R = '{%s}' % NS['rdf']; q = _q(prop); e = next((x for d in _desc(r) for x in d.findall(q)), None); n = None
    if e is not None:
        n = e.find(R + 'Bag/' + R + 'li') if elenco else e
        if n is None: n = e
        if n.find(R + 'Description') is not None: n = n.find(R + 'Description')      # la forma lunga, usata da altri programmi
    elif any(v for _n, _t, v in voci):
        e = ET.SubElement(_desc(r)[0], q); n = ET.SubElement(ET.SubElement(e, R + 'Bag'), R + 'li') if elenco else e; n.set(R + 'parseType', 'Resource')
    if n is None: return
    u = q[:q.index('}') + 1]
    for k, t, v in voci:
        n.attrib.pop(u + k, None)
        for x in n.findall(u + k): n.remove(x)
        if v: n.append(_nodo(u + k, t, v))
    if not len(n) and not [a for a in n.attrib if a != R + 'parseType']: _togli(r, q)


def applica(xmp, campi):
    """il pacchetto con i campi scritti a mano al posto dei suoi; tutto il resto non si tocca. '' in un campo = toglierlo"""
    r = _radice(xmp) if campi else None
    if r is None: return xmp
    D = _desc(r)
    if not D: return xmp
    d = D[0]; tutti = dict(valori(xmp), **campi)
    for k, v in campi.items():
        if k not in CAMPI: continue
        p, t = CAMPI[k]
        if p[:3] in ('AO:', 'CI:'): continue                    # stanno dentro un gruppo: sotto
        _togli(r, _q(p))
        if v: d.append(_nodo(_q(p), t, v))
    if 'description' in campi:                                  # i Commenti di Windows
        _togli(r, _q('exif:UserComment'))
        if campi['description']: d.append(_nodo(_q('exif:UserComment'), 'alt', campi['description']))
    if 'keywords' in campi:                                     # i Tag di Windows
        _togli(r, _q('MicrosoftPhoto:LastKeywordXMP'))
        if campi['keywords']: d.append(_nodo(_q('MicrosoftPhoto:LastKeywordXMP'), 'bag', campi['keywords']))
    if 'date' in campi:                                         # la "data di scatto" dei programmi: i pezzi che mancano diventano 01, come sempre in SCN
        _togli(r, _q('exif:DateTimeOriginal'))
        if campi['date']: ET.SubElement(d, _q('exif:DateTimeOriginal')).text = (campi['date'] + '-01-01')[:10] + 'T12:00:00'
    if 'copyright' in campi:
        _togli(r, _q('xmpRights:Marked'))
        if campi['copyright']: ET.SubElement(d, _q('xmpRights:Marked')).text = 'True'
    if {'sublocation', 'city', 'state', 'country', 'country_code'} & set(campi):      # lo stesso luogo anche nella forma nuova dello standard
        _gruppo(r, 'Iptc4xmpExt:LocationShown', True, [(n, 'testo', tutti.get(k)) for n, k in (('Sublocation', 'sublocation'), ('City', 'city'), ('ProvinceState', 'state'), ('CountryName', 'country'), ('CountryCode', 'country_code'))])
    if {'inventory', 'physical'} & set(campi) or {'source', 'title'} & set(campi) and tutti.get('inventory'):      # l'oggetto fotografato e' la stampa: il suo numero nell'archivio
        c_e = tutti.get('inventory') or tutti.get('physical')
        _gruppo(r, 'Iptc4xmpExt:ArtworkOrObject', True, [(n, t, tutti.get(k) if c_e else '') for n, k, t in (('AOTitle', 'title', 'alt'), ('AOSource', 'source', 'testo'), ('AOSourceInvNo', 'inventory', 'testo'), ('AOPhysicalDescription', 'physical', 'alt'))])
    if {'email', 'website'} & set(campi):
        _gruppo(r, 'Iptc4xmpCore:CreatorContactInfo', False, [(n, 'testo', tutti.get(k)) for n, k in (('CiEmailWork', 'email'), ('CiUrlWork', 'website'))])
    if not esterno(xmp): r.set(_TK, 'SCN')
    return _scrivi_xmp(r)


def _completa(vecchio, auto):
    """pacchetto di un altro programma + le cose di SCN che li' mancano: niente di suo si perde"""
    r, a = _radice(vecchio), _radice(auto)
    if r is None or a is None or not _desc(r): return vecchio if r is not None else auto
    ci = {e.tag for d in _desc(r) for e in d} | {k for d in _desc(r) for k in d.attrib}
    for d in _desc(a):
        for e in d:
            if e.tag in ci or not ''.join(e.itertext()).strip(): continue
            _desc(r)[0].append(e)
    return _scrivi_xmp(r)


def finale(nome, auto, vecchio=''):
    """il pacchetto da mettere nel file: quello di SCN (o quello di un altro programma, completato) con sopra i campi scritti a mano"""
    try:
        base = _completa(vecchio, auto) if vecchio and esterno(vecchio) else auto
        return applica(base, di(nome))
    except Exception:
        _core().log_line(f'metadati di {nome}: ' + traceback.format_exc()[-300:]); return auto


# ---------------------------------------------------------------- dentro JPEG e TIFF, senza toccare l'immagine
_APP1 = b'http://ns.adobe.com/xap/1.0/\0'


def jpeg_leggi(b):
    i = 2
    while b[:2] == b'\xff\xd8' and i + 4 <= len(b) and b[i] == 0xFF and b[i + 1] not in (0xDA, 0xD9):
        n = struct.unpack('>H', b[i + 2:i + 4])[0]
        if b[i + 1] == 0xE1 and b[i + 4:i + 4 + len(_APP1)] == _APP1: return b[i + 4 + len(_APP1):i + 2 + n].decode('utf-8', 'replace')
        i += 2 + n
    return ''


def jpeg_scrivi(b, xmp):
    """-> i byte del JPEG con questo pacchetto (None se non ci sta: il limite del formato e' 64 KB)"""
    x = _APP1 + xmp.encode('utf-8')
    if b[:2] != b'\xff\xd8' or len(x) > 65533: return None
    testa = [b[:2]]; i = 2; prima = b''; dopo = []
    while i + 4 <= len(b) and b[i] == 0xFF and b[i + 1] not in (0xDA, 0xD9):
        n = 2 + struct.unpack('>H', b[i + 2:i + 4])[0]; s = b[i:i + n]; i += n
        if s[1] == 0xE1 and s[4:4 + len(_APP1)] == _APP1: continue
        if (s[1] == 0xE0 or s[1:2] == b'\xe1' and s[4:10] == b'Exif\0\0') and not dopo: prima += s      # JFIF ed EXIF restano davanti
        else: dopo.append(s)
    return b''.join(testa + [prima, b'\xff\xe1' + struct.pack('>H', len(x) + 2) + x] + dopo + [b[i:]])


def _tiff_voci(fh):
    hd = fh.read(8)
    if hd[:4] not in (b'II*\0', b'MM\0*'): return None
    e = '<' if hd[:2] == b'II' else '>'; fh.seek(struct.unpack(e + 'I', hd[4:])[0]); n = struct.unpack(e + 'H', fh.read(2))[0]
    return e, [fh.read(12) for _ in range(n)], fh.read(4)


def tiff_leggi(path):
    with open(path, 'rb') as fh:
        v = _tiff_voci(fh)
        for t in (v[1] if v else ()):
            tag, _y, n, off = struct.unpack(v[0] + 'HHII', t)
            if tag == 700 and n > 4: fh.seek(off); return fh.read(n).rstrip(b'\0').decode('utf-8', 'replace')
    return ''


def tiff_scrivi(path, xmp):
    """il pacchetto in coda al TIFF e un elenco delle voci nuovo; per ultimo, in 4 byte, l'indirizzo dell'elenco: se salta la
    corrente prima, il file e' ancora quello di prima. L'immagine (anche centinaia di MB) non si riscrive"""
    x = xmp.encode('utf-8')
    with open(path, 'r+b') as fh:
        v = _tiff_voci(fh)
        if not v: return False
        e, voci, prossimo = v; fh.seek(0, 2); fine = fh.tell()
        if fine + len(x) + 20000 > 0xFFFFFFFF: return False
        if fine % 2: fh.write(b'\0'); fine += 1
        fh.write(x + (b'\0' if len(x) % 2 else b'')); ifd = fh.tell()
        voci = [t for t in voci if struct.unpack(e + 'H', t[:2])[0] != 700] + [struct.pack(e + 'HHII', 700, 1, len(x), fine)]
        voci.sort(key=lambda t: struct.unpack(e + 'H', t[:2])[0])
        fh.write(struct.pack(e + 'H', len(voci)) + b''.join(voci) + prossimo); fh.flush(); os.fsync(fh.fileno())
        fh.seek(4); fh.write(struct.pack(e + 'I', ifd)); fh.flush(); os.fsync(fh.fileno())
    return True


# ---------------------------------------------------------------- nei file dell'archivio
def film_file(nome):
    d = _core().DIR_PELLICOLA; m = nome.split('_')[0]
    return [p for q in (d, os.path.join(d, m)) for p in (os.path.join(q, nome + '.jpg'), os.path.join(q, nome + '.tif')) if os.path.isfile(p)]


def _auto_film(nome): return _core().engine.xmp_packet('', (), nome)


def leggi_file(p):
    """il pacchetto che c'e' adesso in un file"""
    try:
        if p.lower().endswith('.png'): return _core().png_texts(p).get('XML:com.adobe.xmp') or ''
        if p.lower().endswith('.tif'): return tiff_leggi(p)
        with open(p, 'rb') as fh: return jpeg_leggi(fh.read())
    except Exception: return ''


def base(nome):
    """il pacchetto della foto SENZA i campi scritti a mano: quello che SCN sa da solo, o quello di un altro programma"""
    c = _core()
    if c.FILM_NOME.fullmatch(nome):
        f = film_file(nome); v = leggi_file(f[0]) if f else ''; a = _auto_film(nome)
    else:
        p = os.path.join(c.DIR_PRONTE, nome + '.png'); v = leggi_file(p); a = c.back_xmp(nome) if LY.is_back(nome) else c.front_xmp(nome)
    return _completa(v, a) if v and esterno(v) else a


def _film_scrivi(nome, p):
    c = _core(); v = leggi_file(p); a = _auto_film(nome); x = finale(nome, a, v)
    if x == v or (x == a and not v): return False
    st = os.stat(p)
    if p.endswith('.tif'): ok = tiff_scrivi(p, x)
    else:
        with open(p, 'rb') as fh: b = jpeg_scrivi(fh.read(), x)
        ok = b is not None
        if ok: c._write_safe(p, b)
    if ok:
        try: os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        except OSError: pass
    return ok


_FILM = {}                                                     # file -> (data, impronta) gia' a posto


def controlla(solo=None):
    """la pellicola non passa da sync_metadata: qui ogni fotogramma con dei campi li riceve, anche dopo essere stato rifatto. Costa
    niente quando non c'e' niente da fare -> quanti file scritti"""
    c = _core(); n = 0
    for nome in list(solo or leggi()['foto']) + ([k for k in c.nomi_load()] if solo is None else []):
        if not c.FILM_NOME.fullmatch(nome): continue
        im = impronta(nome)
        for p in film_file(nome):
            try:
                k = (os.stat(p).st_mtime_ns, os.path.getsize(p), im)
                if _FILM.get(p) == k: continue
                if time.time() - k[0] / 1e9 < 2: continue      # ancora in scrittura: al giro dopo
                with c.FILE_LOCK:
                    if _film_scrivi(nome, p): n += 1; c.nomi_rifai(p)
                _FILM[p] = (os.stat(p).st_mtime_ns, os.path.getsize(p), im)
            except Exception: c.log_line(f'metadati di {os.path.basename(p)}: ' + traceback.format_exc()[-300:])
    return n


def scrivi_ora(nomi):
    """i file di queste foto (e dei loro retri) subito, senza aspettare il giro in background"""
    c = _core(); n = 0
    for nome in nomi:
        if c.FILM_NOME.fullmatch(nome): n += controlla([nome]); continue
        for k in [nome] + [nome + s for s in LY.back_suffixes()]:
            p = os.path.join(c.DIR_PRONTE, k + '.png')
            if not os.path.isfile(p): continue
            try:
                with c.FILE_LOCK:
                    if k == nome: c._png_set_texts(p, c._front_meta_texts(k, p))
                    else: c.engine.png_set_xmp(p, finale(k, c.back_xmp(k), leggi_file(p)))
                    c.nomi_rifai(p)
                n += 1
            except Exception: c.log_line(f'metadati di {k}: ' + traceback.format_exc()[-300:])
    return n


# ---------------------------------------------------------------- la finestra INFO
def esiste(nome):
    c = _core()
    return bool(film_file(nome)) if c.FILM_NOME.fullmatch(nome) else bool(re.fullmatch(r'CS_\d{4,}', nome) and os.path.isfile(os.path.join(c.DIR_PRONTE, nome + '.png')))


def info(nome):
    c = _core(); b = valori(base(nome)); m = di(nome)
    if b.get('title') == nome: b.pop('title')                    # il numero del file non e' un titolo
    v = {k: m[k] if k in m else b.get(k, [] if k in ELENCHI else '') for k in CAMPI}
    return {'ok': True, 'name': nome, 'nome': c.nomi_load().get(nome, ''), 'campi': v, 'auto': [k for k in CAMPI if b.get(k) and k not in m]}


def info_tante(nomi):
    """una o piu' foto insieme: i valori uguali in tutte, i campi dove sono diversi ('misti'), le etichette con quante foto le hanno"""
    I = [info(n) for n in nomi]; campi, misti, et = {}, [], {}
    for k in CAMPI:
        if k == 'keywords': continue
        a = I[0]['campi'][k]
        if all(x['campi'][k] == a for x in I): campi[k] = a
        else: campi[k] = [] if k in ELENCHI else ''; misti.append(k)
    for x in I:
        for t in x['campi']['keywords']: et[t] = et.get(t, 0) + 1
    return {'ok': True, 'nomi': list(nomi), 'campi': campi, 'misti': misti, 'auto': [k for k in campi if k not in misti and all(k in x['auto'] for x in I)],
            'etichette': [[t, n] for t, n in sorted(et.items(), key=lambda q: (-q[1], q[0].casefold()))]}


def tutte_etichette():
    """le etichette scritte a mano in tutto l'archivio, le piu' usate prima (i suggerimenti mentre si scrive)"""
    n = {}
    for v in leggi()['foto'].values():
        for t in v.get('keywords') or (): n[t] = n.get(t, 0) + 1
    return sorted(n, key=lambda t: (-n[t], t.casefold()))


def _campi_foto(nome, puliti, prima, soprannome):
    """i campi cambiati nella finestra -> quelli da tenere scritti a mano (solo cio' che e' diverso da quello che si sa gia')"""
    b = valori(base(nome)); mio = dict(prima or {})
    if b.get('title') == nome: b.pop('title')
    for k, v in puliti.items():
        if v != b.get(k, [] if k in ELENCHI else ''): mio[k] = v
        else: mio.pop(k, None)
    if 'title' in puliti:
        if mio.get('title') and mio['title'] == soprannome: mio.pop('title')      # e' gia' il nome della scheda
        elif soprannome and not puliti['title']: mio['title'] = ''
    return mio


ULTIMA = {'foto': {}}                                          # per ANNULLA: com'erano le foto toccate dall'ultimo salvataggio


def salva(nomi, campi, piu=(), meno=()):
    """a tutte queste foto SOLO i campi cambiati (gli altri di ogni foto restano i suoi); piu' / meno: etichette da mettere e da togliere
    -> le foto toccate"""
    nomi = [nomi] if isinstance(nomi, str) else list(dict.fromkeys(nomi))
    puliti = {k: pulisci(k, v) for k, v in campi.items() if k in CAMPI}
    piu, meno = pulisci('keywords', list(piu)), {t.casefold() for t in pulisci('keywords', list(meno))}
    toccate = []; com_erano = {}; sn = _core().nomi_load()
    with _L:
        d = per_scrivere()
        for nome in nomi:
            prima = d['foto'].get(nome); p = dict(puliti)
            if piu or meno:
                ha = p.get('keywords') if 'keywords' in p else di(nome).get('keywords')
                if ha is None: ha = valori(base(nome)).get('keywords') or []
                ha = [t for t in ha if t.casefold() not in meno]; gia = {t.casefold() for t in ha}
                p['keywords'] = ha + [t for t in piu if t.casefold() not in gia]
            mio = _campi_foto(nome, p, prima, sn.get(nome, ''))
            if mio == (prima or {}): continue
            b = valori(base(nome)); com_erano[nome] = (prima, {k: b.get(k, [] if k in ELENCHI else '') for k in p if k not in (prima or {})})
            d['foto'][nome] = mio; toccate.append(nome)
        if toccate: _salva(d); ULTIMA['foto'] = com_erano
    return toccate


def annulla():
    """le foto dell'ultimo salvataggio tornano com'erano -> quali"""
    with _L:
        d = per_scrivere(); f, ULTIMA['foto'] = ULTIMA['foto'], {}
        for n, (v, sapeva) in f.items():
            fl = film_file(n) if _core().FILM_NOME.fullmatch(n) else [os.path.join(_core().DIR_PRONTE, n + '.png')]
            if fl and esterno(leggi_file(fl[0])): v = dict(sapeva, **(v or {}))      # metadati di un altro programma: i nostri campi sono gia' in mezzo ai suoi, si rimettono i valori di prima
            if v is None: d['foto'].pop(n, None)
            else: d['foto'][n] = v
        if f: _salva(d)
    return list(f)


def scorda(nomi):
    """numeri riusati: i campi erano della foto di prima"""
    with _L:
        d = per_scrivere(); via = [n for n in nomi if n in d['foto']]
        if via:
            for n in via: d['foto'].pop(n)
            _salva(d)
