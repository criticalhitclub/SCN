"""SCN - (5.32) i modelli AI: cosa c'e', che versione e', dove sta; scarica, controlla, elimina (finestra SETTINGS).
Dalla proposta di TheTartalex (vedi CREDITS.txt), adattato.

Le versioni sono quelle fisse con cui SCN e' stato provato (indirizzi in engine/volti/deep, impronte SHA-256 in
verifica.py): cambiano solo con una versione nuova di SCN. I download passano tutti da verifica.download.

LA CARTELLA: di solito 'modelli' accanto al programma; se ne puo' scegliere un'altra (cartella_modelli.txt accanto a SCN),
per esempio su un disco piu' grande. Dentro ci fa SCN_models. I modelli gia' scaricati nella cartella di prima non si
spostano e si usano da li': SCN guarda prima nella cartella scelta, poi in quella di serie."""
import os, json, shutil, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE) if os.path.basename(HERE).lower() == 'programma' else HERE
SERIE = os.path.join(HERE, 'modelli')
CFG = os.path.join(BASE, 'cartella_modelli.txt')
NOME = 'SCN_models'
ALTRE = []                      # altre cartelle da cui leggere soltanto
STATO = {'id': '', 'coda': [], 'fatti': 0, 'totale': 0, 'errore': '', 'errore_id': '', 'fase': ''}
_L = threading.RLock()
_STOP = [False]
_AVVISA = [lambda: None]
log = lambda m: None


# ---------------------------------------------------------------- dove
def scelta():
    try:
        with open(CFG, encoding='utf-8') as fh: p = fh.read().strip()
    except (OSError, ValueError): return ''
    return p if p and os.path.isabs(p) else ''


def _dentro(p):
    """la cartella che SCN usa dentro quella scelta: una sua, a meno che sia gia' una cartella dei modelli di SCN"""
    if os.path.basename(os.path.normpath(p)) == NOME or any(os.path.isdir(os.path.join(p, x)) for x in ('gguf', 'llama', 'volti')): return p
    return os.path.join(p, NOME)


def cartella():
    """dove si scarica adesso: quella scelta, se c'e' (un disco staccato -> quella di serie)"""
    p = scelta()
    return _dentro(p) if p and os.path.isdir(p) else SERIE


def radici():
    out = []
    for r in [cartella(), SERIE] + ALTRE:
        if r not in out: out.append(r)
    return out


def trova(*rel):
    """il percorso di quel file (o cartella) dove c'e' gia'; se non c'e' da nessuna parte, quello dove va scaricato"""
    for r in radici():
        p = os.path.join(r, *rel)
        if os.path.exists(p): return p
    return os.path.join(cartella(), *rel)


def scegli(p):
    """-> (ok, messaggio inglese)"""
    with _L:
        if STATO['id']: return False, 'Wait: a model is being downloaded.'
        if not p:
            try: os.remove(CFG)
            except FileNotFoundError: pass
            except OSError as e: return False, f'SCN cannot write in that folder: {e}'
            return True, 'Models folder: back to the standard one.'
        p = os.path.expanduser(str(p).strip().strip('"'))
        if not os.path.isabs(p): return False, 'Not a full folder path.'
        d = _dentro(os.path.abspath(p))
        try:
            os.makedirs(d, exist_ok=True)
            t = os.path.join(d, '.scn_prova'); open(t, 'w').close(); os.remove(t)
            with open(CFG, 'w', encoding='utf-8') as fh: fh.write(os.path.abspath(p))
        except OSError as e: return False, f'SCN cannot write in that folder: {e}'
        log(f'cartella dei modelli: {d}')
        return True, 'Models folder saved: new models are downloaded there. The ones you already have are still used from where they are.'


# ---------------------------------------------------------------- quali
def _deep():
    try:
        import deep
        return deep if hasattr(deep, 'DIRECT') else None
    except Exception: return None


LICENZE = {'max': 'Apache-2.0', 'ita': 'MIT', 'olm': 'Apache-2.0', 'deu': 'CC BY-SA 4.0', 'pad': 'Apache-2.0'}
USO = {'ita': 'reads Italian handwriting on the backs', 'deu': 'reads old German handwriting', 'pad': 'reads print and handwriting, 109 languages',
       'olm': 'reads the other languages', 'max': 'reads the backs and describes the fronts'}


def catalogo():
    """[{id, nome, uso, versione, licenza, fonte, file: [(rel, url, pin)]}]"""
    import verifica, engine, volti, esperto
    commit = lambda u: u.split('/resolve/')[1].split('/')[0] if '/resolve/' in u else u.split('/opencv_zoo/')[1].split('/')[0]
    out = [{'id': 'verso', 'nome': 'PP-ResNet50', 'uso': 'turns the photos the right way up', 'versione': '2022jan · ' + commit(engine.ORIENT_URL)[:7],
            'licenza': 'Apache-2.0', 'fonte': 'OpenCV Zoo', 'serve': True,
            'file': [(('resnet50_imagenet.onnx',), engine.ORIENT_URL, verifica.expected('image_classification_ppresnet50_2022jan.onnx'))]},
           {'id': 'volti', 'nome': 'YuNet + SFace', 'uso': 'finds the faces for PEOPLE', 'versione': '2023mar + 2021dec', 'licenza': 'MIT + Apache-2.0', 'fonte': 'OpenCV Zoo',
            'file': [(('volti', n), u, verifica.expected(n)) for n, u, _ in volti.MODELS.values()]},
           {'id': 'rumore', 'nome': 'SCUNet', 'uso': 'removes noise and grain from a photo', 'versione': 'color real psnr · ' + esperto.COMMIT[:7], 'licenza': 'Apache-2.0', 'fonte': 'cszn/SCUNet',
            'file': [(('rumore', n), esperto.URL + n, verifica.expected(n)) for n in (esperto.MODELLO, esperto.MODELLO + '.data')]}]
    d = _deep()
    for k in ('ita', 'deu', 'pad', 'olm', 'max') if d else ():
        m, nome, _gb = d.MODELS[k]; s = d.DIRECT[m]; repo = m.partition(':')[0]; q = m.partition(':')[2]
        out.append({'id': k, 'nome': nome, 'uso': USO[k], 'licenza': LICENZE[k], 'fonte': repo, 'lettore': True, 'tag': s.get('tag'),
                    'versione': ' · '.join(x for x in (q if q != 'direct' else '', s['commit'][:7]) if x),
                    'file': [(('gguf', 'direct', repo.replace('/', '--'), f), f'https://huggingface.co/{repo}/resolve/{s["commit"]}/{f}', d._pin(m, f)) for f in s['files']]})
    return out


def _trovato(v, rel, pin):
    """(percorso, misura giusta?) di un file sul disco, o (None, False)"""
    import verifica
    visto = None
    for r in radici():
        p = os.path.join(r, *rel)
        try: sz = os.path.getsize(p)
        except OSError: continue
        if sz and (not pin or sz == pin[0]): return p, True
        visto = visto or p
    d = _deep()
    if v.get('lettore') and d:                                # scaricato da llama-server prima della 5.31
        p = d._legacy_file(v['fonte'] + ':x', rel[-1], pin, False)
        if p: return p, True
    return visto, False


def elenco():
    import verifica
    d = _deep(); out = []; usato = d.STATE.get('level') if d else ''
    for v in catalogo():
        fs = [_trovato(v, rel, pin) for rel, _u, pin in v['file']]
        st = 'ok' if all(b for _p, b in fs) else 'guasto' if any(p for p, _b in fs) else 'manca'
        dove = os.path.dirname(fs[0][0]) if fs[0][0] else ''
        qui = next((r for r in radici() if dove and (dove + os.sep).startswith(r + os.sep)), '')
        out.append({'id': v['id'], 'nome': v['nome'], 'uso': v['uso'], 'versione': v['versione'], 'licenza': v['licenza'], 'fonte': v['fonte'],
                    'byte': sum(p[0] for _r, _u, p in v['file'] if p), 'stato': st, 'dove': dove, 'altrove': bool(qui and qui != cartella()),
                    'fisso': bool(v.get('serve')) or qui in ALTRE, 'in_uso': bool(v.get('lettore')) and (usato == v['id'] or usato == 'auto' and v['id'] in ('ita', 'deu', 'olm'))})
    try: libero = shutil.disk_usage(cartella() if os.path.isdir(cartella()) else HERE).free
    except OSError: libero = None
    altri = []
    if d:
        for tag, chi in ((d.TAG, ''), ) + tuple(sorted({(s['tag'], k) for k in d.MODELS for s in [d.DIRECT.get(d.MODELS[k][0]) or {}] if s.get('tag')})):
            ce = [k for k in ('vulkan', 'cpu') if os.path.exists(d._exe_path(k, tag))]
            altri.append({'nome': 'llama.cpp', 'versione': tag, 'uso': 'runs the readers' if not chi else 'runs ' + d.MODELS[chi][1], 'stato': 'ok' if ce else 'manca'})
    try:
        from importlib.metadata import version
        altri.append({'nome': 'PP-OCRv6', 'versione': 'rapidocr ' + version('rapidocr'), 'uso': 'reads stamps and printed text', 'stato': 'dentro'})
    except Exception: pass
    return {'modelli': out, 'motori': altri, 'cartella': cartella(), 'scelta': scelta(), 'staccata': bool(scelta()) and not os.path.isdir(scelta()),
            'libero': libero, 'lavoro': stato()}


def stato():
    with _L: return dict(STATO, coda=list(STATO['coda']))


# ---------------------------------------------------------------- scarica, controlla, elimina
def scarica(i):
    """in coda; se c'e' gia' lo ricontrolla con l'impronta e riscarica solo cio' che non torna"""
    with _L:
        if i not in [v['id'] for v in catalogo()]: return False, 'unknown model'
        d = _deep()
        if d and d.STATE.get('phase') in ('download_bin', 'download_model'): return False, 'Wait: READING is already downloading a reader.'
        if i == STATO['id'] or i in STATO['coda']: return True, ''
        STATO['coda'].append(i)
        if not STATO['id']: _prossimo()
    return True, ''


def ferma():
    with _L: STATO['coda'] = []; _STOP[0] = True


def _prossimo():
    i = STATO['coda'].pop(0); _STOP[0] = False
    STATO.update(id=i, fatti=0, totale=0, errore='', errore_id='', fase='controllo')
    threading.Thread(target=_lavora, args=(i,), daemon=True).start()


def _lavora(i):
    import verifica
    v = next(x for x in catalogo() if x['id'] == i); err = ''; t = [0.0]
    try:
        fare = []
        for rel, url, pin in v['file']:
            p, _ok = _trovato(v, rel, pin)
            if p and verifica.is_good(p, pin, remove_bad=False, rileggi=True): continue
            if p and os.path.basename(os.path.dirname(os.path.dirname(p))) != 'snapshots':
                try: os.remove(p)                             # guasto o vecchio: al suo posto arriva quello giusto
                except OSError: pass
            fare.append((os.path.join(cartella(), *rel), url, pin))
            if _STOP[0]: raise verifica.Fermato()
        tot = sum(p[0] for _d, _u, p in fare if p); fatti = 0
        os.makedirs(cartella(), exist_ok=True)
        if tot and shutil.disk_usage(cartella()).free < tot + 300 * 2 ** 20:
            raise RuntimeError(f'not enough free space: {tot / 1e9:.1f} GB needed')
        STATO.update(fase='scarico' if fare else 'controllo', totale=tot)
        def avanza(done, _t):
            STATO['fatti'] = fatti + done
            if time.time() - t[0] > 0.7: t[0] = time.time(); _AVVISA[0]()
        for dst, url, pin in fare:
            verifica.download(url, dst, pin, avanza, timeout=120, stop=lambda: _STOP[0]); fatti += pin[0] if pin else 0
        d = _deep()
        if v.get('lettore') and d and not any(os.path.exists(d._exe_path(k, v.get('tag'))) for k in ('vulkan', 'cpu')):
            STATO.update(fase='motore', fatti=0, totale=0)
            d._ensure_binaries('vulkan', v.get('tag'), scarica=lambda u, z, pin: verifica.download(u, z, pin, lambda a, b: (STATO.update(totale=b), avanza(a, b)), stop=lambda: _STOP[0]))
        log(f'modelli: {v["nome"]} ' + ('scaricato e controllato' if fare else 'controllato, a posto'))
    except verifica.Fermato: log(f'modelli: {v["nome"]} fermato')
    except Exception as e: err = str(e)[:300]; log(f'modelli: {v["nome"]}: {err}')
    d = _deep()
    if d: d._INST[0] = 0
    with _L:
        STATO.update(id='', fase='', errore=err, errore_id=i if err else '')
        if STATO['coda']: _prossimo()
    _AVVISA[0]()


def elimina(i):
    with _L:
        v = next((x for x in elenco()['modelli'] if x['id'] == i), None)
        if not v: return False, 'unknown model'
        if v['fisso']: return False, 'This model is needed by SCN.'
        if v['in_uso']: return False, 'This reader is in use: choose another one (or OFF) in READING first.'
        if STATO['id'] == i or i in STATO['coda']: return False, 'Wait: a model is being downloaded.'
        c = next(x for x in catalogo() if x['id'] == i)
        for rel, _u, pin in c['file']:
            for r in [x for x in radici() if x not in ALTRE]:
                p = os.path.join(r, *rel)
                try: os.remove(p)
                except FileNotFoundError: continue
                except OSError as e: return False, f'could not delete: {e}'
                if c.get('lettore'):                          # la sua cartella, solo se non c'e' altro
                    q = os.path.dirname(p)
                    if set(os.listdir(q)) <= {'.scn_verificati.json'}: shutil.rmtree(q, ignore_errors=True)
            if c.get('lettore'):                              # la copia di llama-server (prima della 5.31)
                p = _deep()._legacy_file(c['fonte'] + ':x', rel[-1], pin, False)
                if p:
                    try: vero = os.path.realpath(p); os.remove(p); os.path.exists(vero) and os.remove(vero)
                    except OSError as e: return False, f'could not delete: {e}'
        if i == 'volti':
            import volti
            with volti._LOCK: volti._NET.clear()
        if _deep(): _deep()._INST[0] = 0
        log(f'modelli: eliminato {v["nome"]}')
        return True, ''
