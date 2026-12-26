"""SCN - (5.03) i NOMI dell'archivio, in un posto solo.

Due profili, scelti UNA volta per archivio all'avvio (core), mai mescolati:
  legacy  i nomi italiani di sempre (SCANSIONI, pronte, grezze, _retro...): gli archivi esistenti non si rinominano mai
  en      gli archivi nuovi: SCANS con cut / uncut / documents / inbox (+ export solo quando si esporta) e una cartella
          tecnica nascosta .scn; file _back, _back_TO_CHECK, back_no_front_..., _raw, log.csv, catalog.csv
Nessun import da core. I percorsi relativi usano '/', path() li monta col separatore del sistema.
I token interni (lato fronte/retro/pellicola nel registro, chiavi delle impostazioni, campi json) NON sono qui."""
import os, json

PROFILES = {
    'legacy': {
        'root': 'SCANSIONI',
        'dirs': {
            'cut': 'pronte', 'cut_film': 'pronte/pellicola', 'named': 'pronte_con_nomi', 'master16': 'master16',
            'uncut': 'grezze', 'uncut_film': 'grezze/pellicola', 'documents': 'documenti',
            'inbox': 'arrivo', 'inbox_done': 'arrivo/fatte', 'inbox_dropped': 'arrivo/trascinate', 'export': 'esportate', 'animations': 'animazioni',
            'tech': '', 'tmp': '', 'luts': '_lut', 'deleted': '_cancellate', 'edited': 'modificate', 'before_edit': '_prima_di_modificate', 'thumbs': '_miniature', 'thumbs_restored': '_miniature/_restaurate',
            'people': '_volti', 'faces': '_volti/facce', 'unrestored': 'originali', 'restored_old': 'restaurate',
            'before_recut': 'scontorno_prima', 'cut_tests': 'prove_scontorno', 'previews': 'anteprime', 'shapes': 'forme',
        },
        'files': {
            'layout': None, 'state': 'stato.json', 'log': 'registro.csv', 'log_pending': '_registro_in_attesa.csv',
            'log_pending_done': '.fatto', 'catalog': 'catalogo.csv', 'catalog_backs': 'catalogo_retro.csv',
            'cut_settings': '_tagli.json', 'cut_types': '_tipi.json', 'names': '_nomi.json', 'iptc': '_iptc.json', 'retouch': '_ritocco.json', 'edited_index': '_modificate.json', 'catalogs': '_cataloghi.json', 'xmp_cache': '_metadati.json',
            'film_rolls': 'grezze/pellicola/catalogo.json', 'export_index': 'esportate/_scn_copie.json',
            'people_index': '_volti/indice.json',
            'preview_tmp': '_anteprima_tmp.png', 'scan_err': '_scan_err.txt', 'film_test': '_prova_pellicola.png',
        },
        'back': '_retro', 'check': '_DA_VERIFICARE', 'orphan': 'retro_senza_fronte_', 'raw': '_grezza',
        'film_raw': '_grezzo', 'film_pass': '_passata', 'film_inbox': 'pellicola_', 'inflight': '_retro_',
        'named': {'back': ' retro - ', 'back2': ' retro bis - '},
        'doc': {'page': 'pag_', 'front': '_fronte', 'back': '_retro', 'removed': '_tolte'},
        'outline': '_contorno.svg', 'bak': {'orig': '_originale', 'rest': '_restaurata', 'manual': '_restauro'},
        'prev': {'glass': 'anteprima_', 'film': 'anteprima_pellicola_', 'film_twain': 'pellicola_anteprima_'},
    },
    'en': {
        'root': 'SCANS',
        'dirs': {
            'cut': 'cut', 'cut_film': 'cut/film', 'named': 'cut/named', 'master16': 'cut/16bit',
            'uncut': 'uncut', 'uncut_film': 'uncut/film', 'documents': 'documents',
            'inbox': 'inbox', 'inbox_done': 'inbox/done', 'inbox_dropped': 'inbox/dropped', 'export': 'export', 'animations': 'animations',
            'tech': '.scn', 'tmp': '.scn/tmp', 'luts': '.scn/luts', 'deleted': '.scn/deleted', 'edited': 'edited', 'before_edit': '.scn/before_edit', 'thumbs': '.scn/thumbs', 'thumbs_restored': '.scn/thumbs/restored',
            'people': '.scn/people', 'faces': '.scn/people/faces', 'unrestored': '.scn/unrestored',
            'restored_old': '.scn/restored_old', 'before_recut': '.scn/before_recut', 'cut_tests': '.scn/cut_tests',
            'previews': '.scn/previews', 'shapes': '.scn/shapes',
        },
        'files': {
            'layout': '.scn/layout.json', 'state': '.scn/state.json', 'log': 'log.csv', 'log_pending': '.scn/log_pending.csv',
            'log_pending_done': '.done', 'catalog': 'catalog.csv', 'catalog_backs': 'catalog_backs.csv',
            'cut_settings': '.scn/cut_settings.json', 'cut_types': '.scn/cut_types.json', 'names': '.scn/names.json', 'iptc': '.scn/iptc.json', 'retouch': '.scn/retouch.json', 'edited_index': '.scn/edited.json', 'catalogs': '.scn/catalogs.json', 'xmp_cache': '.scn/xmp_cache.json',
            'film_rolls': '.scn/film_rolls.json', 'export_index': '.scn/export_index.json',
            'people_index': '.scn/people/index.json',
            'preview_tmp': '.scn/tmp/preview_tmp.png', 'scan_err': '.scn/tmp/scan_err.txt', 'film_test': '.scn/tmp/film_test.png',
        },
        'back': '_back', 'check': '_TO_CHECK', 'orphan': 'back_no_front_', 'raw': '_raw',
        'film_raw': '_raw', 'film_pass': '_pass', 'film_inbox': 'film_', 'inflight': '_back_',
        'named': {'back': ' back - ', 'back2': ' back 2 - '},
        'doc': {'page': 'page_', 'front': '_front', 'back': '_back', 'removed': '_removed'},
        'outline': '_outline.svg', 'bak': {'orig': '_unrestored', 'rest': '_restored', 'manual': '_restore'},
        'prev': {'glass': 'preview_', 'film': 'preview_film_', 'film_twain': 'film_preview_'},
    },
}
LAYOUT_VERSION = 2

_P = PROFILES['legacy']; _NAME = 'legacy'
DIRS = dict(_P['dirs']); FILES = dict(_P['files'])
ROOT_NAME = _P['root']


def use(name):
    """sceglie il profilo (core, all'avvio, prima di creare qualsiasi cartella)"""
    global _P, _NAME, ROOT_NAME
    if name not in PROFILES: raise ValueError(f'unknown layout profile: {name}')
    _P = PROFILES[name]; _NAME = name; ROOT_NAME = _P['root']
    DIRS.clear(); DIRS.update(_P['dirs']); FILES.clear(); FILES.update(_P['files'])
    return name


def active():
    return _NAME


def get(k):
    """un pezzo della grammatica del profilo attivo ('back', 'check', 'orphan', 'raw', ...)"""
    return _P[k]


def path(root, key):
    """cartella (DIRS) o file (FILES) dell'archivio -> percorso completo col separatore del sistema"""
    rel = DIRS[key] if key in DIRS else FILES[key]
    if rel is None: return None
    return os.path.join(root, *rel.split('/')) if rel else root


def display_path(key=None, sep=None):
    """percorso da mostrare nei messaggi: 'SCANSIONI\\pronte' / 'SCANS/cut' (dalla radice, separatore del sistema)"""
    sep = sep or os.sep
    if key is None: return ROOT_NAME
    rel = DIRS[key] if key in DIRS else (FILES[key] if key in FILES else key)
    return ROOT_NAME + (sep + rel.replace('/', sep) if rel else '')


# ------------------------------------------------------------------ grammatica dei nomi (sempre del profilo attivo)
def starts_as_back(n):
    """'retro_...' / 'back_...': un retro senza fronte (anche nei nomi di versioni vecchie)"""
    return n.startswith(_P['back'].lstrip('_') + '_')


def is_back(n):
    """un retro (sicuro, da verificare, senza fronte, o in arrivo dallo scanner)"""
    return _P['back'] in n or starts_as_back(n) or n.startswith(_P['orphan'])


def mentions_back(n):
    """la prova 'larga' delle versioni vecchie ('retro' in n): stessa risposta, parola del profilo"""
    return _P['back'].lstrip('_') in n


def has_front(n):
    """un retro abbinato (o da verificare) a un fronte: CS_0012_retro..."""
    return _P['back'] in n and not starts_as_back(n)


def is_to_check(n):
    return _P['check'] in n


def is_orphan_back(n):
    return n.startswith(_P['orphan'])


def front_of(n):
    """CS_0012_retro(_DA_VERIFICARE) -> CS_0012 · per un nome senza retro torna il nome com'e' (come split)"""
    return n.split(_P['back'])[0]


def back_name(front, sure=True, stamp=None):
    return front + _P['back'] + ('' if sure else _P['check'] + (f'_{stamp}' if stamp else ''))


def back_suffixes():
    """i suffissi possibili del retro di un fronte, nell'ordine in cui si cercano"""
    return (_P['back'], _P['back'] + _P['check'])


def orphan_back_name(stamp, i=None):
    return _P['orphan'] + str(stamp) + (f'_{i}' if i is not None else '')


def inflight_name(stamp, i):
    """nome provvisorio di un retro appena scansionato, prima dell'abbinamento"""
    return f"{_P['inflight']}{stamp}_{i}"


def raw_name(n):
    """la scansione grezza (zona dello scanner) di una foto"""
    return n + _P['raw'] + '.png'


def film_raw_name(n, ext='.tif'):
    return n + _P['film_raw'] + ext


def film_pass_name(base):
    return base + _P['film_pass']


def film_inbox_name(stamp):
    return f"{_P['film_inbox']}{stamp}.tif"


def outline_name(n):
    """il contorno vettoriale accanto alla foto finita"""
    return n + _P['outline']


def backup_suffix(kind):
    """copie messe da parte prima di un RECUT / restauro: 'orig', 'rest', 'manual'"""
    return _P['bak'][kind]


def preview_prefix(kind='glass'):
    """anteprime di lavoro: 'glass', 'film', 'film_twain'"""
    return _P['prev'][kind]


def named_label(kind):
    """etichette dei nomi leggibili (pronte_con_nomi, esportate): 'back' / 'back2'"""
    return _P['named'][kind]


def doc_page_name(i, side=''):
    """documenti: pagina i (side '', 'front', 'back')"""
    d = _P['doc']
    return f"{d['page']}{i:03d}{d[side] if side else ''}.png"


def doc_removed_dir():
    """documenti: dove va una pagina tolta (dentro la cartella del documento)"""
    return _P['doc']['removed']


# ------------------------------------------------------------------ scelta del profilo (pura: non crea niente)
LEGACY_MARKS = ('pronte', 'grezze', 'stato.json', 'registro.csv')


def has_legacy_archive(d):
    return os.path.isdir(d) and any(os.path.exists(os.path.join(d, m)) for m in LEGACY_MARKS)


def choose(parent, chosen=False):
    """regola del contratto -> (radice, profilo). parent = cartella dell'app (o ~/SCN sul Mac) o quella scelta."""
    p = os.path.normpath(parent)
    if chosen:
        b = os.path.basename(p).upper()
        if b == 'SCANSIONI': return p, 'legacy'
        if b == 'SCANS': return p, 'en'
    en = os.path.join(p, 'SCANS')
    if os.path.exists(os.path.join(en, '.scn', 'layout.json')): return en, 'en'
    old = os.path.join(p, 'SCANSIONI')
    if has_legacy_archive(old): return old, 'legacy'
    return en, 'en'


def hide(p):
    """Windows: attributo nascosto (best effort, mai un errore)"""
    if os.name != 'nt': return False
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.SetFileAttributesW(str(p), 0x2))
    except Exception:
        return False


def ensure_en(root, version=''):
    """archivio en: .scn (nascosta) con layout.json. Solo per il profilo en."""
    tech = os.path.join(root, '.scn'); os.makedirs(tech, exist_ok=True); hide(tech)
    lj = os.path.join(tech, 'layout.json')
    if not os.path.exists(lj):
        tmp = lj + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh: json.dump({'layout': LAYOUT_VERSION, 'created': str(version)}, fh)
        os.replace(tmp, lj)
    return lj


def public_info(sep=None):
    """l'oggetto 'layout' per l'interfaccia (stato e /api/ping)"""
    return {'profile': _NAME, 'root': ROOT_NAME, 'sep': sep or os.sep,
            'suffix': {'back': _P['back'], 'check': _P['check'], 'orphan': _P['orphan'], 'raw': _P['raw']},
            'dirs': dict({k: v for k, v in DIRS.items() if k not in ('tech', 'tmp') or v}, doc_removed=_P['doc']['removed']),
            'files': {k: FILES[k] for k in ('log', 'catalog', 'catalog_backs')}}
