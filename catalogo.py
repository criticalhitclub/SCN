"""SCN - (5.34) LE SCANSIONI IN UN CATALOGO di Lightroom Classic o di LightCraft (il programma libero di ArtCraft), nuovo o che c'e' gia'.

Le foto restano dove sono, nell'archivio di SCN: il catalogo le mostra da li', e quando SCN le cambia le vede cambiate. Con loro vanno titolo, testo
letto sul retro, data, etichette, persone, autore, diritti, luogo: tutto quello che SCN sa.

Lightroom   il catalogo e' un formato di Adobe che gli altri programmi non devono toccare: scriverci dentro da fuori puo' rovinarlo. Le foto le
            aggiunge Lightroom stesso, col piccolo plug-in di SCN (lightroom/SCN.lrplugin), che trova l'elenco lasciato qui e risponde quante ne ha messe.
LightCraft  si usa il suo programma a riga di comando, che sta accanto a quello con le finestre: "library.import"."""
import os, re, sys, glob, json, time, shutil, tempfile, threading, subprocess, traceback
import layout as LY, upath, apri_con

HERE = os.path.dirname(os.path.abspath(__file__)); _L = threading.RLock(); _T = [None]; _OFFERTI = {}
DICE = [lambda testo, tipo='ok': None]; CAMBIA = [lambda: None]
NOMI = {'lightroom': 'Lightroom Classic', 'lightcraft': 'LightCraft'}
# campo di SCN (iptc.CAMPI) -> campo del plug-in di Lightroom
CAMPI = {'title': 'title', 'description': 'caption', 'headline': 'headline', 'date': 'dateCreated', 'creator': 'creator', 'copyright': 'copyright', 'sublocation': 'location', 'city': 'city', 'state': 'stateProvince',
         'country': 'country', 'country_code': 'isoCountryCode', 'instructions': 'instructions', 'job': 'jobIdentifier', 'credit': 'provider', 'source': 'source', 'persons': 'personShown', 'event': 'event',
         'usage': 'rightsUsageTerms', 'writer': 'descriptionWriter', 'creator_job': 'creatorJobTitle', 'email': 'creatorEmail', 'website': 'creatorUrl'}


def _core():
    import core
    return core


def _file(): return LY.path(_core().OUT, 'catalogs')
def _norm(p): return os.path.normcase(os.path.abspath(p))


# ---------------------------------------------------------------- i programmi e i cataloghi che ci sono
def programma(k):
    """dove sta Lightroom Classic o LightCraft; '' se non c'e'"""
    if k == 'lightroom': return apri_con.dove('Lightroom.exe', [r'%ProgramFiles%\Adobe\Adobe Lightroom Classic*\Lightroom.exe', r'%ProgramFiles%\Adobe\Adobe Lightroom\Lightroom.exe'], ['Adobe Lightroom Classic*/Adobe Lightroom Classic*.app', 'Adobe Lightroom Classic*.app']) if os.name == 'nt' or sys.platform == 'darwin' else ''
    return apri_con.dove('lightcraft.exe', [r'%ProgramFiles%\LightCraft\lightcraft.exe', r'%LocalAppData%\Programs\LightCraft\lightcraft.exe', r'%LocalAppData%\LightCraft\lightcraft.exe'], ['LightCraft.app'], ['lightcraft', 'ai.storyteller.lightcraft'])


def comando(p):
    """la riga di comando di LightCraft, accanto al programma -> [comando...] o None"""
    if os.path.basename(p) == 'ai.storyteller.lightcraft': return ['flatpak', 'run', '--filesystem=host', '--command=lightcraft-cli', 'ai.storyteller.lightcraft']
    q = os.path.join(p, 'Contents', 'MacOS', 'lightcraft-cli') if p.endswith('.app') else os.path.join(os.path.dirname(p), 'lightcraft-cli' + ('.exe' if os.name == 'nt' else ''))
    q = q if os.path.isfile(q) else shutil.which('lightcraft-cli'); return [q] if q else None


def immagini():
    """la cartella Immagini di chi usa il computer: li' stanno di solito i cataloghi"""
    if os.name == 'nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as k: p = os.path.expandvars(str(winreg.QueryValueEx(k, 'My Pictures')[0]))
            if os.path.isdir(p): return p
        except OSError: pass
    p = os.path.join(os.path.expanduser('~'), 'Pictures')
    if not os.path.isdir(p) and shutil.which('xdg-user-dir'):
        try: p = subprocess.run(['xdg-user-dir', 'PICTURES'], capture_output=True, text=True, timeout=5).stdout.strip() or p
        except Exception: pass
    return p


def e_catalogo(k, p): return bool(p) and (os.path.isfile(p) and p.lower().endswith('.lrcat') if k == 'lightroom' else os.path.isdir(p) and any(os.path.isfile(os.path.join(p, f)) for f in ('catalog.snap', 'catalog.log')))


def _leggi():
    try:
        with open(_file(), encoding='utf-8') as fh: d = json.load(fh)
    except (OSError, ValueError): d = {}
    d = d if isinstance(d, dict) else {}; return dict(usati=[u for u in d.get('usati') or [] if isinstance(u, dict) and u.get('prog') in NOMI and u.get('path')], mandate=d.get('mandate') if isinstance(d.get('mandate'), dict) else {}, attese=d.get('attese') if isinstance(d.get('attese'), dict) else {})


def _scrivi(d): os.makedirs(os.path.dirname(_file()), exist_ok=True); upath.scrivi_dati(_file(), d, sort_keys=True)


def cataloghi(k):
    """quelli gia' usati da SCN, poi quelli che stanno nella cartella Immagini -> [percorsi], i piu' recenti prima"""
    o = [u['path'] for u in _leggi()['usati'] if u['prog'] == k and e_catalogo(k, u['path'])]; im = immagini()
    tr = glob.glob(os.path.join(glob.escape(im), 'Lightroom', '*.lrcat')) + glob.glob(os.path.join(glob.escape(im), 'Lightroom', '*', '*.lrcat')) + glob.glob(os.path.join(glob.escape(im), '*.lrcat')) if k == 'lightroom' else glob.glob(os.path.join(glob.escape(im), '*'))
    tr = sorted((p for p in tr if e_catalogo(k, p) and 'backups' not in p.lower()), key=lambda p: -os.path.getmtime(p))
    return list({_norm(p): p for p in reversed(o + tr)}.values())[::-1][:12]


# ---------------------------------------------------------------- le foto
def foto(retri=False):
    """tutte le foto finite dell'archivio, le piu' nuove prima -> [(nome, file, quando)]. Di un fotogramma si da' il TIFF a 16 bit"""
    c = _core(); o = {}
    try: ee = [e for e in os.scandir(c.DIR_PRONTE) if e.is_file() and e.name.lower().endswith('.png')]
    except OSError: ee = []
    for e in ee:
        n = e.name[:-4]
        if re.fullmatch(r'CS_\d{4,}', n) or retri and LY.is_back(n) and not LY.is_to_check(n) and not LY.is_orphan_back(n): o[n] = (n, e.path, e.stat().st_mtime)
    for d in [c.DIR_PELLICOLA] + sorted(glob.glob(os.path.join(glob.escape(c.DIR_PELLICOLA), 'R????'))):
        try: ee = [e for e in os.scandir(d) if e.is_file() and c.FILM_NOME.fullmatch(e.name[:-4]) and e.name.lower().endswith(('.tif', '.jpg'))]
        except OSError: continue
        for e in ee:
            n = e.name[:-4]
            if n not in o or e.name.lower().endswith('.tif'): o[n] = (n, e.path, e.stat().st_mtime)
    return sorted(o.values(), key=lambda x: (-x[2], x[0]))


def ultime(ff):
    """l'ultima seduta: dalla scansione piu' nuova indietro, finche' non c'e' un buco di piu' di sei ore"""
    o = []; c = _core()
    def q(x):
        try: s = c._scan_time(x[0]); return time.mktime(time.strptime(str(s)[:19].replace('T', ' '), '%Y-%m-%d %H:%M:%S')) if s else x[2]
        except Exception: return x[2]
    for t, x in sorted(((q(x), x) for x in ff), key=lambda z: -z[0]):
        if o and o[-1][0] - t > 6 * 3600: break
        o.append((t, x))
    return [x for _, x in o]


def scheda(nome, f):
    """quello che SCN sa di una foto -> ({campo di Lightroom: testo}, [etichette])"""
    import iptc
    c = _core(); v = {}
    for p in dict.fromkeys((f, os.path.splitext(f)[0] + '.jpg')):
        try: v = dict(iptc.valori(iptc.leggi_file(p)), **v)
        except Exception: pass
    if not v.get('title'): v['title'] = c.nomi_load().get(LY.front_of(nome), '') if LY.is_back(nome) else c.nomi_load().get(nome, '')
    v = {k: x for k, x in v.items() if x}; v.setdefault('job', nome)
    if not v.get('source'):
        tipo = {'bn': 'black and white negative', 'colore': 'colour negative', 'diapo': 'slide'}.get((c.catalog_load().get(nome[:5]) or {}).get('tipo'), 'film') if c.FILM_NOME.fullmatch(nome) else 'back of a print' if LY.is_back(nome) else 'print'
        try: s = str(c._scan_time(nome) or '')[:10]
        except Exception: s = ''
        v['source'] = 'Scanned with SCN · ' + tipo + (f' · {s}' if s else '')
    return {CAMPI[k]: '; '.join(map(str, x)) if isinstance(x, (list, tuple)) else str(x) for k, x in v.items() if k in CAMPI}, [str(x) for x in v.get('keywords') or []]


# ---------------------------------------------------------------- quello che vede la finestra
def stato(scelte=(), k=None, cat=None):
    """per la finestra di SCN: programmi, cataloghi, quante foto"""
    pp = [dict(id=x, nome=NOMI[x], c=bool(programma(x))) for x in NOMI if not (x == 'lightroom' and os.name != 'nt' and sys.platform != 'darwin')]; d = _leggi(); ff = foto()
    k = k if k in NOMI else next((u['prog'] for u in d['usati'] if programma(u['prog'])), None) or next((p['id'] for p in pp if p['c']), pp[0]['id']); cc = cataloghi(k) if programma(k) else []
    cat = next((p for p in cc if cat and _norm(p) == _norm(cat)), cc[0] if cc else None); fatte = set(d['mandate'].get(_norm(cat), [])) if cat else set(); _OFFERTI[k] = cc; s = set(scelte)
    return dict(ok=True, programmi=pp, prog=k, c=bool(programma(k)), cataloghi=[dict(nome=os.path.splitext(os.path.basename(p))[0] if k == 'lightroom' else os.path.basename(p), path=p, scelto=p == cat) for p in cc],
                dove=_OFFERTI.setdefault('dove', immagini()), quante=dict(scelte=len([f for f in ff if f[0] in s]), ultime=len(ultime(ff)), nuove=len([f for f in ff if f[0] not in fatte]), tutte=len(ff)), attese=len(d['attese']))


def scegli(k, cosa):
    """la finestra del sistema: un catalogo che c'e' gia', o la cartella dove fare la libreria nuova -> dict per la pagina"""
    if cosa == 'dove':
        p = _core().pick_folder_native(_OFFERTI.get('dove') or immagini(), 'SCN: choose where to make the new library')
        if p: _OFFERTI['dove'] = p
        return dict(stato(k=k), msg='' if p is not None else 'NO SYSTEM WINDOW HERE')
    p = apri_con.finestra('SCN: choose the Lightroom catalog', 'Lightroom catalogs', 'lrcat', immagini()) if k == 'lightroom' else _core().pick_folder_native(immagini(), 'SCN: choose the folder of the LightCraft library')
    if p is None: return dict(stato(k=k), msg='NO SYSTEM WINDOW HERE')
    if not p: return stato(k=k)
    if not e_catalogo(k, p): return dict(stato(k=k), msg='THAT IS NOT A LIGHTROOM CATALOG' if k == 'lightroom' else 'THERE IS NO LIGHTCRAFT LIBRARY IN THAT FOLDER')
    _usato(k, p); return stato(k=k, cat=p)


def _usato(k, p, nomi=()):
    with _L:
        d = _leggi(); d['usati'] = [dict(prog=k, path=p)] + [u for u in d['usati'] if _norm(u['path']) != _norm(p)][:11]
        if nomi: d['mandate'][_norm(p)] = sorted(set(d['mandate'].get(_norm(p), [])) | set(nomi))
        _scrivi(d)


# ---------------------------------------------------------------- mandare
def _pulito(s, alt): return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', str(s or '')).strip(' .')[:80] or alt


def manda(k, quali, scelte=(), nuovo=False, cat=None, nome='', album='', retri=False):
    """-> dict(ok, msg). cat = un percorso tra quelli offerti da stato() o scegli(): mai uno inventato dalla pagina"""
    p = programma(k)
    if k not in NOMI or not p: return dict(ok=False, msg=NOMI.get(k, 'THE PROGRAM').upper() + ' IS NOT ON THIS COMPUTER')
    cat = None if nuovo else next((x for x in _OFFERTI.get(k) or [] if x == cat), None)
    if not nuovo and not e_catalogo(k, cat): return dict(ok=False, msg='CHOOSE A CATALOG FIRST')
    ff = foto(retri); fr = [f for f in ff if not LY.is_back(f[0])]; s = set(scelte); fatte = set(_leggi()['mandate'].get(_norm(cat), [])) if cat else set()
    q = {f[0] for f in (fr if quali == 'tutte' else ultime(fr) if quali == 'ultime' else [f for f in fr if f[0] in s] if quali == 'scelte' else [f for f in fr if f[0] not in fatte])}
    ff = sorted((f for f in ff if f[0] in q or LY.is_back(f[0]) and LY.front_of(f[0]) in q), key=lambda f: f[0])
    if not ff: return dict(ok=False, msg='NO PHOTOS TO ADD')
    album = str(album or '').strip()[:120]
    if k == 'lightroom': return _a_lightroom(p, ff, cat, album)
    if nuovo:
        base = os.path.join(_OFFERTI.get('dove') or immagini(), _pulito(nome, 'SCN')); cat = base; i = 1
        while os.path.exists(cat) and (not os.path.isdir(cat) or os.listdir(cat)): i += 1; cat = f'{base} {i}'
    if not comando(p): return dict(ok=False, msg='THIS LIGHTCRAFT HAS NO COMMAND LINE: UPDATE IT')
    threading.Thread(target=_a_lightcraft, args=(p, ff, cat, album), daemon=True, name='lightcraft').start(); return dict(ok=True, msg=f'ADDING {len(ff)} PHOTOS TO LIGHTCRAFT…')


# ---- LightCraft
def _a_lightcraft(p, ff, cat, album):
    c = _core(); f = None
    try:
        DICE[0](f'Adding {len(ff)} photo{"s" if len(ff) != 1 else ""} to LightCraft…'); par = dict(paths=[x[1] for x in ff], mode='add', **({'albumName': album} if album else {}))
        h, f = tempfile.mkstemp('.jsonl', 'scn_'); os.write(h, (json.dumps(dict(command='library.import', params=par)) + '\n').encode()); os.close(h)
        r = subprocess.run(comando(p) + ['run', '--library', cat, '--script', f], capture_output=True, timeout=3600, env=apri_con._ambiente(), stdin=subprocess.DEVNULL, **({'creationflags': c.NOWIN} if os.name == 'nt' else {}))
        t = r.stdout.decode('utf-8', 'replace') + '\n' + r.stderr.decode('utf-8', 'replace'); j = {}
        for ln in t.splitlines():
            try: x = json.loads(ln)
            except ValueError: continue
            if isinstance(x, dict) and 'ok' in x: j = x
        if not j.get('ok'):
            c.log_line(f'LightCraft: esce con {r.returncode}: {t[-600:]}')
            return DICE[0]('This library is open in LightCraft: close LightCraft, then try again.' if 'already open' in t or 'open in' in t else 'LightCraft did not take the photos: see log.txt.', 'err')
        e = j.get('result') or {}; qt = lambda v: len(v) if isinstance(v, list) else int(v or 0) if isinstance(v, (int, float)) else 0; male = qt(e.get('failed')); _usato('lightcraft', cat, [x[0] for x in ff] if not male else [])
        c.log_line(f'LightCraft: {qt(e.get("imported"))} aggiunte, {qt(e.get("duplicates"))} c\'erano gia\', {male} no, in {cat}'); _detto('LightCraft', os.path.basename(cat), qt(e.get('imported')), qt(e.get('duplicates')), male); CAMBIA[0]()
        if p.endswith('.app'): subprocess.Popen(['open', '-a', p, '--args', '--library', cat])
        else: subprocess.Popen([p, '--library', cat], env=apri_con._ambiente(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **({'creationflags': 0x8 | 0x200} if os.name == 'nt' else {'start_new_session': True}))
    except Exception: c.log_line('LightCraft: ' + traceback.format_exc()[-500:]); DICE[0]('LightCraft did not take the photos: see log.txt.', 'err')
    finally:
        if f and os.path.exists(f): os.remove(f)


def _detto(prog, cat, nuove, gia, male):
    DICE[0](f'{nuove} photo{"s" if nuove != 1 else ""} added to {cat} in {prog}' + (f' · {gia} already there' if gia else '') + (f' · {male} not added' if male else ''), 'warn' if male else 'ok')


# ---- Lightroom
def moduli():
    """la cartella dove Lightroom Classic cerca da solo i plug-in"""
    r = os.environ.get('APPDATA') or os.path.expanduser('~') if os.name == 'nt' else os.path.expanduser('~/Library/Application Support'); return os.path.join(r, 'Adobe', 'Lightroom', 'Modules')


def _plugin():
    """mette (o aggiorna) il plug-in di SCN -> (la sua cartella "queue", True se Lightroom va riavviato per vederlo)"""
    da = os.path.join(HERE, 'lightroom', 'SCN.lrplugin'); a = os.path.join(moduli(), 'SCN.lrplugin'); os.makedirs(os.path.join(a, 'queue'), exist_ok=True); cambia = False
    for f in sorted(os.listdir(da)):
        with open(os.path.join(da, f), 'rb') as fh: b = fh.read()
        try:
            with open(os.path.join(a, f), 'rb') as fh: uguale = fh.read() == b
        except OSError: uguale = False
        if not uguale: upath.scrivi(os.path.join(a, f), b); cambia = True
    return os.path.join(a, 'queue'), cambia


def togli_plugin():
    """per il disinstallatore: via il plug-in di SCN da Lightroom (i cataloghi non si toccano)"""
    a = os.path.join(moduli(), 'SCN.lrplugin')
    if os.path.isfile(os.path.join(a, 'Info.lua')): shutil.rmtree(a, ignore_errors=True)


def aperto(prog):
    """Lightroom sta gia' girando?"""
    try:
        if os.name == 'nt': return b'Lightroom.exe' in subprocess.run(['tasklist', '/FI', 'IMAGENAME eq Lightroom.exe', '/NH'], capture_output=True, timeout=15, creationflags=_core().NOWIN).stdout
        return subprocess.run(['pgrep', '-f', os.path.join(prog, 'Contents', 'MacOS')], capture_output=True, timeout=15).returncode == 0
    except Exception: return False


def elenco(ff, cat, album):
    """l'elenco per il plug-in: una voce per riga, "nome<tab>valore\""""
    e = lambda s: str(s).replace('\\', '\\\\').replace('\r\n', '\n').replace('\r', '\n').replace('\n', '\\n').replace('\t', '\\t'); r = ['SCN1', 'mode\t' + ('existing' if cat else 'new')]
    if cat: r.append('catalog\t' + e(cat))
    if album: r.append('album\t' + e(album))
    for n, f, _ in ff:
        c, kk = scheda(n, f); r.append('photo\t' + e(os.path.abspath(f))); r += [f'{a}\t{e(b)}' for a, b in sorted(c.items())] + ['keyword\t' + e(x) for x in kk]
    return ('\n'.join(r) + '\n').encode('utf-8')


def _a_lightroom(p, ff, cat, album):
    c = _core()
    try:
        q, nuovo = _plugin(); gira = aperto(p); i = str(int(time.time() * 1000)); upath.scrivi(os.path.join(q, f'coda_{i}.scn'), elenco(ff, cat, album))
        with _L: d = _leggi(); d['attese'][i] = dict(nomi=[x[0] for x in ff], path=cat or '', quando=time.time()); _scrivi(d)
        c.log_line(f'Lightroom: {len(ff)} foto in attesa per {cat or "un catalogo nuovo"} (plug-in {"messo adesso" if nuovo else "gia\' a posto"}, Lightroom {"aperto" if gira else "chiuso"})')
        if not (gira and nuovo): apri_con.lancia(p, [cat] if cat else [])
        guarda()
        if gira and nuovo: DICE[0](f'{len(ff)} photos are waiting for Lightroom: close it and open it again, so that it sees the SCN plug-in.', 'warn'); return dict(ok=True, msg='CLOSE LIGHTROOM AND OPEN IT AGAIN')
        DICE[0](f'{len(ff)} photo{"s are" if len(ff) != 1 else " is"} waiting for Lightroom' + (': it adds them by itself as soon as it opens.' if cat else ': there choose File > New Catalog, and the photos go in by themselves.')); return dict(ok=True, msg='LIGHTROOM IS OPENING…')
    except Exception as x: c.log_line('Lightroom: ' + traceback.format_exc()[-500:]); return dict(ok=False, msg='LIGHTROOM DOES NOT START: SEE LOG.TXT')


def risposte():
    """quello che il plug-in ha risposto -> quante risposte lette"""
    q = os.path.join(moduli(), 'SCN.lrplugin', 'queue'); n = 0; d = _leggi()
    if not d['attese']: return 0
    try: ee = os.listdir(q)
    except OSError: return 0
    for f in ee:
        m = re.fullmatch(r'(fatto|annullato|errore)_(\d+)(?:_(\d+)_(\d+)_(\d+))?\.scn', f)
        if not m or m[2] not in d['attese']: continue
        with _L: d = _leggi(); a = d['attese'].pop(m[2], None); _scrivi(d)
        n += 1
        try: os.remove(os.path.join(q, f))
        except OSError: pass
        if m[1] == 'fatto':
            v = [int(x) for x in m.groups()[2:]]; nome = os.path.splitext(os.path.basename(a['path']))[0] if a['path'] else 'the new catalog'
            if a['path']: _usato('lightroom', a['path'], a['nomi'] if not v[2] else [])
            _detto('Lightroom', nome, *v)
        elif m[1] == 'errore': DICE[0]('Lightroom did not add all the photos: it says why in its own window.', 'err')
        else: DICE[0]('The photos were not added to Lightroom.', 'warn')
        CAMBIA[0]()
    return n


def guarda():
    """finche' c'e' qualcosa in attesa, ogni due secondi si guarda se Lightroom ha risposto"""
    if _T[0] is not None and _T[0].is_alive(): return
    def fa():
        while _leggi()['attese']:
            try: risposte()
            except Exception: _core().log_line('Lightroom, risposte: ' + traceback.format_exc()[-300:]); time.sleep(20)
            time.sleep(2)
    _T[0] = threading.Thread(target=fa, daemon=True, name='lightroom'); _T[0].start()


if __name__ == '__main__' and sys.argv[1:] == ['--togli']: togli_plugin()
