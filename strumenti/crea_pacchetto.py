# -*- coding: utf-8 -*-
r"""Costruisce il PACCHETTO di SCN da dare agli altri: uno zip portabile (si scompatta e si lancia, niente da installare).

Dentro ci va SOLO quello che serve a far girare l'app, scelto per elenco (non "tutto tranne..."), cosi' nello zip non
possono finire per sbaglio le scansioni, i log, le impostazioni o i dati di chi lo prepara:
  - i sorgenti dell'app (*.py, ui.html, splash.html, recupero.html), i due .bat, le icone, LEGGIMI.txt e README.txt
  - python\ (Python a 64 bit con tutti i componenti), py32\ (Python a 32 bit per il ponte TWAIN), sane\, sane_extra\
  - modelli\: solo le reti piccole che servono sempre (volti, verso delle foto)
Fuori restano: SCANSIONI, _vecchi, log, stato dello scanner di questo PC (twain_sonda, velocita_scanner, sempre_attivo),
il collegamento SCN.lnk (l'app lo rifa' da sola), la cache della finestra, i modelli della lettura profonda (26 GB: chi
la accende li scarica dall'app) e gli esempi/correzioni imparati dalle foto di questo archivio.

Uso:   python\python.exe strumenti\crea_pacchetto.py      (dalla cartella di SCN; nel repository: programma\python\python.exe)
Esce:  _pacchetto\SCN_<versione>_win64.zip
       --mac          invece: _pacchetto\SCN_<versione>_mac.zip. (5.04) Dentro c'e' UNA cosa sola, "Install SCN.command",
                      con SCN.app compressa in fondo (tar.gz dopo la riga __SCN_APP__) e la sua icona (__MACOSX/._...):
                      doppio clic, "Apri comunque", e lui installa e apre SCN. E' lo schema provato sul Mac il 17.12.2026:
                      tutti i pacchetti Mac da qui in poi sono cosi'. L'app firmata si prepara prima in
                      _build\mac_app\SCN_<versione>_mac_app.zip (da passare a --riusa la volta dopo, insieme allo zip).
                      (4.21) Python e librerie sono DENTRO l'app, per Apple Silicon e Intel: prima va fatto una volta
                      strumenti\prepara_mac_runtime.py (li mette in _build\mac_runtime), oppure --riusa con l'app di prima
       --solo-installer  (5.04, con --mac) rifa' solo lo zip finale dall'app gia' pronta in _build\mac_app
       --unix         invece: _pacchetto\SCN_<versione>_linux.zip (sorgenti + SCN.sh, la prima apertura prepara tutto da sola)
       --continua     riprende uno zip lasciato a meta'
       --tempo N      si ferma in modo pulito dopo N secondi (poi si rilancia con --continua)
"""
import os, re, sys, time, zipfile, signal, struct, zlib, tarfile, gzip

STOP = []                                        # (4.17) "timeout" o chiusura: si finisce il file in corso e si chiude lo zip
try: signal.signal(signal.SIGTERM, lambda *a: STOP.append(1))     # per bene (interrotto a meta' lo zip restava rotto)
except Exception: pass

from dove import RADICE, PROG, MAC as MAC_DIR   # (5.34) il programma sta in "programma" (il repository) o in cima (una cartella di lavoro): lo dice dove.py
DOCS = ('LEGGIMI.txt', 'README.txt', 'BETA.txt')     # (5.32) nel repo stanno in docs, nel pacchetto accanto al programma
IN_CIMA = ('CREDITS.txt', 'LICENSE', 'THIRD_PARTY_LICENSES.txt')      # (5.34) nel repo stanno in cima, nel pacchetto accanto al programma
ROOT = 'SCN'                                    # cartella dentro lo zip
TOP_FILES = ['SCN.bat', 'DIAGNOSI.bat', 'LEGGIMI.txt', 'README.txt', 'BETA.txt', 'CREDITS.txt', 'LICENSE', 'THIRD_PARTY_LICENSES.txt', 'ui.html', 'splash.html', 'recupero.html',
             'scn.ico', 'scn_icon.svg', 'scn_logo.svg']
MAC = '--mac' in sys.argv                       # (4.17) SCN.app per macOS
UNIX = '--unix' in sys.argv or MAC              # (4.17) pacchetto per Linux (e il contenuto di SCN.app)
if MAC: ROOT = 'SCN per Mac'                    # (4.21) non "SCN": si confondeva con la cartella SCN dei dati (~/SCN)
MAC_RT = os.environ.get('SCN_MAC_RT') or os.path.join(RADICE, '_build', 'mac_runtime')
MAC_ARCH = ['arm64', 'x86_64']
# (4.24) pacchetto ordinato (Windows e Linux): fuori solo l'avvio con l'icona (SCN.exe / SCN.sh) e il LEGGIMI,
# tutto il resto nella cartella "programma". SCANSIONI la crea SCN accanto all'avvio (core.OUT).
# (4.61) Mac: nella cartella si vede una cosa sola da aprire, "Install SCN" (macOS la ferma, "Apri comunque", e lei
# copia SCN.app in Applicazioni, le toglie la quarantena e la apre). L'app sta in "Manual install", per chi vuole
# trascinarla a mano.
APP = ROOT + '/Manual install/SCN.app'
BASE = APP + '/Contents/Resources/scn' if MAC else ROOT + '/programma'   # dove stanno i file del programma
LEGGIMI_FUORI = 'LEGGIMI - README.txt'
AVVIO_EXE = os.path.join(RADICE, 'strumenti', 'avvio', 'SCN.exe')
RIUSA = sys.argv[sys.argv.index('--riusa') + 1] if '--riusa' in sys.argv else None   # zip di prima: i file uguali si copiano gia' compressi
if UNIX:
    TOP_FILES = ['SCN.command', 'SCN.sh', 'requirements.txt', 'LEGGIMI.txt', 'README.txt', 'BETA.txt', 'CREDITS.txt', 'LICENSE', 'THIRD_PARTY_LICENSES.txt', 'ui.html', 'splash.html', 'recupero.html',
                 'scn.ico', 'scn.icns', 'scn_icon.svg', 'scn_logo.svg']
# (4.65) l'archivio di base del verso (le caratteristiche di 232 foto di chi ha fatto SCN) resta fuori. (4.66) Il giudice
# del verso invece e' quello di questo PC, con le correzioni: solo numeri, nessuna foto (deciso dal team di SCN, the SCN team - 5.0)
DIRS = ['python', 'py32', 'sane', 'sane_extra', 'temi', 'lingue', 'licenze', 'rullini']  # cartelle intere (senza __pycache__); sane_extra = driver aggiuntivi (3.77)
MODELLI = ['yunet.onnx', 'resnet50_imagenet.onnx', 'verso.npz']
SKIP_DIRS = {'__pycache__'}
OBBLIGATORI = ['SCN.bat', 'server.py', 'core.py', 'engine.py', 'window.py', 'ui.html', 'recupero.html', 'python/python.exe',
               'python/pythonw.exe', 'py32/python.exe', 'modelli/yunet.onnx', 'modelli/verso.npz', 'README.txt', 'LEGGIMI.txt']
if UNIX:
    DIRS = ['temi', 'lingue', 'licenze', 'rullini']
    MODELLI = ['yunet.onnx', 'verso.npz']   # (4.19) la rete del verso (100 MB) la scarica SCN al primo avvio
    OBBLIGATORI = ['SCN.command', 'SCN.sh', 'requirements.txt', 'server.py', 'core.py', 'engine.py', 'upath.py', 'ui.html', 'recupero.html',
                   'modelli/yunet.onnx', 'modelli/verso.npz', 'README.txt', 'LEGGIMI.txt']
if MAC:                                          # (4.21) l'app ha tutto dentro: niente SCN.sh / SCN.command (sono per Linux)
    MODELLI = ['yunet.onnx', 'resnet50_imagenet.onnx', 'verso.npz']   # anche la rete del verso: niente download
    TOP_FILES = [f for f in TOP_FILES if f not in ('SCN.command', 'SCN.sh')]
    OBBLIGATORI = [o for o in OBBLIGATORI if o not in ('SCN.command', 'SCN.sh')] + ['window.py', 'splash.html']


def versione():
    m = re.search(r"^VERSION\s*=\s*'([^']+)'", open(os.path.join(PROG, 'server.py'), encoding='utf-8').read(), re.M)
    if not m: raise SystemExit('non trovo VERSION in server.py')
    return m.group(1)


def elenco():
    """[(percorso sul disco, nome nello zip)] in ordine stabile"""
    out = []
    for f in TOP_FILES:
        out.append(f)
    # (5.30) l'indirizzo del postino dei report: sta solo nei pacchetti (report.json e' fuori dal repo, .gitignore)
    if os.path.isfile(os.path.join(PROG, 'report.json')): out.append('report.json')
    for f in sorted(os.listdir(PROG)):
        if (f.endswith('.py') or f == 'scanner_noti.json') and os.path.isfile(os.path.join(PROG, f)): out.append(f)      # (5.34) i modelli noti
    for f in MODELLI:
        out.append('modelli/' + f)
    for d in DIRS:
        for base, dirs, files in os.walk(os.path.join(PROG, d)):
            dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
            for f in sorted(files):
                if f.endswith('.pyc'): continue
                rel = os.path.relpath(os.path.join(base, f), PROG).replace(os.sep, '/')
                # (5.0) pytwain (GPL-2.0-only) non va nel Python a 64 bit del pacchetto, dove c'e' OpenCV: chi vuole il TWAIN
                # diretto lo installa dal tasto. Resta solo in py32, col ponte che e' un programma a parte.
                if re.match(r'python/Lib/site-packages/(twain/|pytwain-)', rel, re.I): continue
                out.append(rel)
    seen, res = set(), []
    for r in out:
        if r in seen: continue
        src = 'twain_bridge.py' if r == 'py32/twain_bridge.py' else r      # la copia in py32 la rifa' l'app a ogni avvio: nello zip va quella di adesso
        if r in DOCS: src = 'docs/' + r
        da = RADICE if r in DOCS or r in IN_CIMA else PROG
        seen.add(r); res.append((os.path.join(da, src.replace('/', os.sep)), BASE + '/' + r))
    if not MAC:                                  # (4.24) fuori dalla cartella programma: l'avvio e il LEGGIMI
        res += [(os.path.join(RADICE, 'docs', 'BETA.txt'), ROOT + '/' + LEGGIMI_FUORI)]
        res += [(None, ROOT + '/SCN.sh')] if UNIX else [(AVVIO_EXE, ROOT + '/SCN.exe')]
    if MAC:                                      # l'app: avvio, icona, Python con le librerie, istruzioni accanto all'app
        # (4.38) il doppio clic parte da un vero programma per Mac (strumenti/mac/lanciatore, firmato alla fine con firma_mac):
        # lo script di avvio sta in Resources. Il programma firmato e il sigillo dei file si aggiungono in firma_zip().
        res += [(os.path.join(MAC_DIR, 'avvio.sh'), APP + '/Contents/Resources/avvio.sh'),
                (os.path.join(PROG, 'scn.icns'), APP + '/Contents/Resources/scn.icns'),
                # (5.04) "Install SCN", l'aiuto e il LEGGIMI non stanno piu' accanto all'app: lo zip finale contiene solo
                # "Install SCN.command" con l'app dentro (fai_installer). Lo zip qui e' solo l'app firmata.
                ]
        for parte in ['python-' + a for a in MAC_ARCH] + ['ventura-' + a for a in MAC_ARCH]:
            # (4.21) Python di SCN per Apple Silicon e per Intel, dentro l'app; (5.32) ventura-*: le librerie per macOS 13
            d = os.path.join(MAC_RT, parte)
            if not os.path.isdir(d) and RIUSA:   # (4.24) Python per Mac non preparato: si prende identico dallo zip di prima
                with zipfile.ZipFile(RIUSA) as z:
                    for pre in (f'{APP}/Contents/Resources/{parte}/', f'{ROOT}/SCN.app/Contents/Resources/{parte}/'):
                        tro = [('zip:' + n, f'{APP}/Contents/Resources/{parte}/' + n[len(pre):])
                               for n in z.namelist() if n.startswith(pre) and not n.endswith('/')]
                        if tro: res += tro; break      # (4.61) lo zip di prima puo' avere l'app ancora fuori da "Manual install"
                continue
            for base, dirs, files in os.walk(d):
                dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
                for f in sorted(files):
                    if f.endswith('.pyc'): continue
                    rel = os.path.relpath(os.path.join(base, f), d).replace(os.sep, '/')
                    res.append((os.path.join(base, f), f'{APP}/Contents/Resources/{parte}/{rel}'))
        res += [(None, n) for n in generati()]
    return res


_GEN = {}


def generati():
    """(4.17) file scritti al momento dentro SCN.app: Info.plist e .versione (cambia a ogni pacchetto: l'app
    ricopia il programma in ~/SCN quando e' diversa). (4.24) Linux: l'avvio fuori dalla cartella programma."""
    if UNIX and not MAC:
        if not _GEN:
            _GEN[ROOT + '/SCN.sh'] = ('#!/bin/sh\n# SCN: avvio. Il programma e\' nella cartella "programma", le scansioni in '
                                      'SCANSIONI qui accanto.\ncd "$(dirname "$0")/programma" || exit 1\nexec sh ./SCN.sh "$@"\n').encode()
        return _GEN
    if not _GEN:
        ver = versione()
        _GEN[APP + '/Contents/Info.plist'] = ('''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>SCN</string>
  <key>CFBundleDisplayName</key><string>SCN</string>
  <key>CFBundleIdentifier</key><string>club.criticalhit.scn</string>
  <key>CFBundleVersion</key><string>%s</string>
  <key>CFBundleShortVersionString</key><string>%s</string>
  <key>CFBundleExecutable</key><string>SCN</string>
  <key>CFBundleIconFile</key><string>scn</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>LSMinimumSystemVersion</key><string>13.4</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.photography</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSHumanReadableCopyright</key><string>CRIT - Critical Hit Club</string>
  <key>NSDesktopFolderUsageDescription</key><string>SCN salva ed esporta le scansioni dove scegli tu.</string>
  <key>NSDocumentsFolderUsageDescription</key><string>SCN salva ed esporta le scansioni dove scegli tu.</string>
  <key>NSDownloadsFolderUsageDescription</key><string>SCN salva ed esporta le scansioni dove scegli tu.</string>
  <key>NSRemovableVolumesUsageDescription</key><string>SCN salva ed esporta le scansioni dove scegli tu.</string>
  <key>NSLocalNetworkUsageDescription</key><string>SCN cerca gli scanner collegati alla rete di casa.</string>
  <key>NSBonjourServices</key>
  <array><string>_uscan._tcp</string><string>_uscans._tcp</string><string>_scanner._tcp</string></array>
</dict>
</plist>
''' % (ver, ver)).encode('utf-8')
        _GEN[BASE + '/.versione'] = f'{ver} {time.strftime("%Y%m%d%H%M%S")}\n'.encode('utf-8')
    return _GEN


MAC_EXE = APP + '/Contents/MacOS/SCN'
MAC_SIGILLO = APP + '/Contents/_CodeSignature/CodeResources'


def firma_zip(zp):
    """(4.38) firma ad hoc di SCN.app dentro lo zip finito: legge tutti i file dell'app, li sigilla (CodeResources) e
    aggiunge il programma di avvio firmato. Senza firma macOS diceva "Impossibile aprire l'applicazione SCN" senza
    "Apri comunque" (vedi firma_mac.py)."""
    import firma_mac
    pre = APP + '/Contents/'
    with zipfile.ZipFile(zp) as z:
        nomi = set(z.namelist())
        if MAC_EXE in nomi and MAC_SIGILLO in nomi: return 'gia\' firmata'
        files, info = {}, None
        for i in z.infolist():
            n = i.filename
            if not n.startswith(pre) or n.endswith('/'): continue
            rel = n[len(pre):]
            if rel == 'Info.plist': info = z.read(n); continue
            if rel.startswith(('MacOS/', '_CodeSignature/')): continue
            files[rel] = firma_mac.hash_file(z.read(n))
    if info is None: raise SystemExit('firma: manca Info.plist')
    with open(os.path.join(MAC_DIR, 'lanciatore'), 'rb') as fh: lan = fh.read()
    exe, cr = firma_mac.firma_app(lan, info, files, 'club.criticalhit.scn')
    with zipfile.ZipFile(zp, 'a', zipfile.ZIP_DEFLATED) as z:
        for n, data, mode in ((MAC_SIGILLO, cr, 0o100644), (MAC_EXE, exe, 0o100755)):
            zi = zipfile.ZipInfo(n, time.localtime()[:6]); zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3; zi.external_attr = mode << 16
            z.writestr(zi, data, compresslevel=6)
    return f'firmata: {len(files)} file sigillati'


def _chiave(n):
    """nome nello zip senza la cartella esterna e senza programma/: lo stesso file tra il pacchetto di prima e questo"""
    r = n.split('/', 1)[1] if '/' in n else n
    for pre in ('programma/', 'Manual install/'):          # (4.61) anche l'app del Mac spostata in "Manual install"
        if r.startswith(pre): return r[len(pre):]
    return r


class _Vecchio:
    """(4.24) lo zip di prima: un file identico (stessa misura e stesso CRC del file sul disco) si copia gia' compresso,
    senza rifare la compressione. Il contenuto e' lo stesso byte per byte: il CRC lo garantisce."""
    def __init__(self, path):
        self.z = zipfile.ZipFile(path); self.f = open(path, 'rb')
        self.by_name = {i.filename: i for i in self.z.infolist()}
        self.by_key = {}
        for i in self.z.infolist(): self.by_key.setdefault(_chiave(i.filename), i)

    def uguale(self, p, n, size):
        i = self.by_key.get(_chiave(n))
        if i is None or i.file_size != size: return None
        c = 0
        with open(p, 'rb') as fh:
            for b in iter(lambda: fh.read(1 << 22), b''): c = zlib.crc32(b, c)
        return i if c == i.CRC else None

    def raw(self, i):
        self.f.seek(i.header_offset); h = self.f.read(30)
        ln, le = struct.unpack('<HH', h[26:30])
        self.f.seek(i.header_offset + 30 + ln + le)
        return self.f.read(i.compress_size)


def _scrivi_crudo(z, zi, i, data):
    zi.compress_type = i.compress_type; zi.CRC = i.CRC; zi.compress_size = i.compress_size; zi.file_size = i.file_size
    zi.flag_bits = i.flag_bits & ~0x08            # niente data descriptor: misure e CRC stanno nell'intestazione
    with z._lock:
        if z._seekable: z.fp.seek(z.start_dir)
        z._writecheck(zi)
        z._didModify = True
        zi.header_offset = z.fp.tell()
        z.fp.write(zi.FileHeader(None))
        z.fp.write(data)
        z.start_dir = z.fp.tell()
        z.filelist.append(zi); z.NameToInfo[zi.filename] = zi


def main():
    a = sys.argv[1:]
    cont = '--continua' in a
    tempo = float(a[a.index('--tempo') + 1]) if '--tempo' in a else 0
    t0 = time.time(); ver = versione()
    leggimi = os.path.join(RADICE, 'README.md')                      # (5.33) i nomi dei file nel README sono quelli veri: vanno cambiati a ogni versione
    if os.path.isfile(leggimi) and f'SCN_{ver}_win64.zip' not in open(leggimi, encoding='utf-8').read():
        raise SystemExit(f'README.md parla di un\'altra versione: metti SCN_{ver}_... nella tabella dei download')
    outd = os.path.join(RADICE, '_pacchetto'); os.makedirs(outd, exist_ok=True)
    zp = os.path.join(outd, f'SCN_{ver}_mac.zip' if MAC else f'SCN_{ver}_linux.zip' if UNIX else f'SCN_{ver}_win64.zip')
    if MAC:                                      # (5.04) prima l'app firmata (zip di lavoro), poi lo zip finale con l'installer
        zp_fin = zp
        zp = os.path.join(RADICE, '_build', 'mac_app', f'SCN_{ver}_mac_app.zip'); os.makedirs(os.path.dirname(zp), exist_ok=True)
        if '--solo-installer' in a:
            return fai_installer(zp, zp_fin, t0)
    files = elenco()
    size = {}                                    # (4.17) un solo giro di controlli sul disco: sul PC lento ne bastava uno
    for p, n in files:
        if p is None or p.startswith('zip:'): continue                   # scritto al momento (SCN.app: Info.plist, .versione)
        try: size[p] = os.path.getsize(p)
        except OSError: pass
    manca = [n for p, n in files if p is not None and not p.startswith('zip:') and p not in size]
    manca += [BASE + '/' + o for o in OBBLIGATORI if BASE + '/' + o not in {n for _, n in files}]
    if manca:
        print('MANCANO file che devono stare nel pacchetto:'); [print('   ', m) for m in manca]; raise SystemExit(2)
    fatti = set()
    if cont and os.path.exists(zp):
        with zipfile.ZipFile(zp) as z: fatti = set(z.namelist())
    todo = [(p, n) for p, n in files if n not in fatti]
    print(f'SCN {ver}: {len(files)} file, {sum(size.values()) / 1e6:.0f} MB da comprimere'
          + (f' · gia\' dentro {len(fatti)}, ne restano {len(todo)}' if fatti else ''), flush=True)
    vec = _Vecchio(RIUSA) if RIUSA else None; riusati = 0
    finito = True; t1 = time.time()             # (4.17) --tempo conta da quando si comincia a scrivere lo zip
    with zipfile.ZipFile(zp, 'a' if fatti else 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for i, (p, n) in enumerate(todo):
            if STOP or (tempo and time.time() - t1 > tempo):
                finito = False; print(f'  pausa dopo {i} file: rilancia con --continua', flush=True); break
            crudo = data = None
            if p is None:                        # scritto al momento (SCN.app: Info.plist, .versione; Linux: SCN.sh)
                zi = zipfile.ZipInfo(n, time.localtime()[:6]); data = generati()[n]
            elif p.startswith('zip:'):           # identico dallo zip di prima (il Python per Mac)
                crudo = vec.by_name[p[4:]]; zi = zipfile.ZipInfo(n, crudo.date_time)
            else:
                zi = zipfile.ZipInfo.from_file(p, n)
                if vec: crudo = vec.uguale(p, n, size[p])
                if crudo is None:
                    with open(p, 'rb') as fh: data = fh.read()
            zi.compress_type = zipfile.ZIP_DEFLATED
            if UNIX:                             # permessi Unix scritti a mano: anche se lo zip si fa su Windows,
                zi.create_system = 3             # SCN.sh e l'avvio di SCN.app devono arrivare eseguibili
                exe = n.endswith(('.sh', '.command', '/Contents/MacOS/SCN', '.so', '.dylib')) or '/bin/' in n
                zi.external_attr = (0o100755 if exe else 0o100644) << 16
            if crudo is not None:
                _scrivi_crudo(z, zi, crudo, vec.raw(crudo)); riusati += 1
            else:
                z.writestr(zi, data, compresslevel=6)
    if vec: print(f'  copiati gia\' compressi dallo zip di prima: {riusati}', flush=True)
    if not finito:
        print('CONTINUA'); return 3
    if MAC: print('  SCN.app ' + firma_zip(zp), flush=True)
    # ---- controllo: lo zip si legge tutto, c'e' quello che deve esserci e niente di personale
    with zipfile.ZipFile(zp) as z:
        rotto = z.testzip()
        nomi = z.namelist()
        peso = sum(i.file_size for i in z.infolist())
    # cartelle e file di chi prepara il pacchetto: guardo solo dove starebbero davvero (le librerie in python\ hanno
    # cartelle con nomi simili, es. onnxruntime\...\models\llama, che sono roba loro)
    vietati = [n for n in nomi if re.search(r'^%s/(SCANSIONI|SCANS|_vecchi|_pacchetto|_video_interfacce|_confronto_modelli|\.finestra_wv|modelli/gguf|modelli/llama)(/|$)' % re.escape(BASE), n)
               or re.search(r'(^|/)__pycache__(/|$)', n)
               or re.search(r'^%s/(modelli/)?(log\.txt|lettura_profonda_log\.txt|twain_errori\.txt|diagnosi.*\.txt|twain_sonda\.json|velocita_scanner\.json|'
                            r'sempre_attivo\..*|riavvia_scanner\.ps1|.*\.lnk|verso_esempi\.npz|verso_correzioni\.jsonl|verso_base\.npz|verso_pulito\.npz|qwen38_q3\.json|crea_pacchetto\.py|report_coda.*|stato\.json|cartella_archivio\.txt|condivisione\.json.*|vicini\.json.*)$' % re.escape(BASE), n)]
    assenti = [o for o in OBBLIGATORI if BASE + '/' + o not in nomi]
    if MAC: assenti += [n for n in [MAC_EXE, MAC_SIGILLO, APP + '/Contents/Resources/avvio.sh', APP + '/Contents/Info.plist',
                                    APP + '/Contents/Resources/scn.icns']
                        + [f'{APP}/Contents/Resources/python-{a}/{x}' for a in MAC_ARCH for x in
                           ('bin/python3.13', 'lib/python3.13/site-packages/cv2/__init__.py', 'lib/python3.13/site-packages/webview/__init__.py',
                            'lib/python3.13/site-packages/numpy/__init__.py', 'lib/python3.13/site-packages/certifi/cacert.pem')]
                        + [f'{APP}/Contents/Resources/ventura-{x}' for x in ('arm64/numpy/__init__.py', 'arm64/onnxruntime/__init__.py',
                                                                            'x86_64/numpy/__init__.py', 'x86_64/cv2/__init__.py')] if n not in nomi]
    doppi = len(nomi) - len(set(nomi))
    ok = not rotto and not vietati and not assenti and not doppi and len(nomi) == len(files) + (2 if MAC else 0)
    print(f'zip: {zp}')
    print(f'     {len(nomi)} file · {peso / 1e6:.0f} MB -> {os.path.getsize(zp) / 1e6:.0f} MB · {time.time() - t0:.0f} s')
    if rotto: print('     ROTTO:', rotto)
    if vietati: print('     NON DOVEVANO ESSERCI:', vietati[:10])
    if assenti: print('     MANCANO:', assenti)
    if doppi: print('     nomi doppi:', doppi)
    if MAC and ok:
        print('     (app firmata, zip di lavoro: lo zip da dare e\' il prossimo)', flush=True)
        return fai_installer(zp, zp_fin, t0)
    print('PACCHETTO PRONTO' if ok else 'PACCHETTO DA RIFARE')
    return 0 if ok else 1


def appledouble_icona(icns):
    """(5.04) il file __MACOSX/._Install SCN.command: quando il Mac scompatta lo zip, da' a "Install SCN" l'icona di SCN.
    FinderInfo con kHasCustomIcon + resource fork con una sola risorsa 'icns' -16455 (come lo fa il Finder: provato
    byte per byte sul pacchetto che funziona)."""
    dati = struct.pack('>I', len(icns)) + icns
    do, dl = 256, len(dati); mo = do + dl
    mappa = struct.pack('>IHHHH', 0, 0, 0, 28, 50) + struct.pack('>H4sHH', 0, b'icns', 0, 10) + struct.pack('>hhB3sI', -16455, -1, 0, b'\0\0\0', 0)
    testa = struct.pack('>IIII', do, mo, dl, 16 + len(mappa))
    rf = testa + b'\0' * (do - 16) + dati + testa + mappa
    fi = bytearray(32); fi[8:10] = b'\x04\x00'
    h = struct.pack('>II16sH', 0x00051607, 0x00020000, b'Mac OS X        ', 2) + struct.pack('>III', 9, 50, 32) + struct.pack('>III', 2, 82, len(rf))
    return h + bytes(fi) + rf


INSTALLER = 'Install SCN.command'
# (5.06) accanto a "Install SCN", visibili nello zip: il video dei passaggi (dati personali mascherati) e un README in inglese
MAC_EXTRA = ['How to install SCN.mp4', 'README.txt']


def extra_scrivi(zf):
    for nome in MAC_EXTRA:
        zi = zipfile.ZipInfo(nome, time.localtime()[:6]); zi.create_system = 3; zi.external_attr = 0o100644 << 16
        zi.compress_type = zipfile.ZIP_STORED if nome.endswith('.mp4') else zipfile.ZIP_DEFLATED
        with open(os.path.join(MAC_DIR, 'extra', nome), 'rb') as fh: zf.writestr(zi, fh.read())


def fai_installer(zp_app, zp_fin, t0):
    """(5.04) lo zip per Mac come quello provato il 17.12.2026: UNA cosa sola, "Install SCN.command" = lo script
    strumenti/mac/installa.command + la riga __SCN_APP__ + SCN.app in tar.gz (permessi 700/600, proprietario 0). Accanto, nascosto,
    __MACOSX/._Install SCN.command con l'icona. Lo script, se trova la riga, scompatta l'app da se' e la installa."""
    if not os.path.exists(zp_app): print('manca l\'app pronta:', zp_app); return 2
    with open(os.path.join(MAC_DIR, 'installa.command'), 'rb') as fh: sc = fh.read().replace(b'\r\n', b'\n')
    if not sc.startswith(b'#!/bin/bash') or b'\n__SCN_APP__\n' in sc or not sc.endswith(b'\nexit 0\n'):
        print('strumenti/mac/installa.command non e\' quello giusto (deve iniziare con #!/bin/bash, finire con exit 0 e non avere la riga __SCN_APP__)'); return 2
    pre = APP + '/'
    nfile = ndir = 0
    with open(os.path.join(PROG, 'scn.icns'), 'rb') as fh: icona = fh.read()
    # tutto in un passaggio, senza file temporanei: lo script e l'app compressa vanno dritti nella voce dello zip
    with zipfile.ZipFile(zp_app) as z, zipfile.ZipFile(zp_fin, 'w') as zf:
        zi = zipfile.ZipInfo(INSTALLER, time.localtime()[:6]); zi.create_system = 3; zi.external_attr = 0o100755 << 16
        zi.compress_type = zipfile.ZIP_STORED     # e' gia' compresso: lo zip lo tiene com'e' (come nello zip provato)
        with zf.open(zi, 'w') as fh:                 # sotto i 2 GB: intestazione zip normale, come il Finder
            fh.write(sc + b'__SCN_APP__\n')
            with gzip.GzipFile(filename='', mode='wb', compresslevel=6, fileobj=fh, mtime=0) as gz, \
                    tarfile.open(fileobj=gz, mode='w', format=tarfile.GNU_FORMAT) as tf:
                fatte = set(); ora = int(time.time())
                def cartella(d):
                    nonlocal ndir
                    if not d or d in fatte: return
                    cartella(d.rsplit('/', 1)[0] if '/' in d else '')
                    ti = tarfile.TarInfo(d); ti.type = tarfile.DIRTYPE; ti.mode = 0o700; ti.mtime = ora
                    ti.uid = ti.gid = 0; ti.uname = ti.gname = ''
                    tf.addfile(ti); fatte.add(d); ndir += 1
                for i in z.infolist():
                    if not i.filename.startswith(pre) or i.filename.endswith('/'): continue
                    rel = 'SCN.app/' + i.filename[len(pre):]
                    cartella(rel.rsplit('/', 1)[0])
                    ti = tarfile.TarInfo(rel); ti.size = i.file_size
                    ti.mode = 0o700 if ((i.external_attr >> 16) & 0o111) else 0o600
                    ti.mtime = int(time.mktime(i.date_time + (0, 0, -1))); ti.uid = ti.gid = 0; ti.uname = ti.gname = ''
                    with z.open(i) as src: tf.addfile(ti, src)
                    nfile += 1
        extra_scrivi(zf)
        zi = zipfile.ZipInfo('__MACOSX/._' + INSTALLER, time.localtime()[:6]); zi.create_system = 3
        zi.external_attr = 0o100600 << 16; zi.compress_type = zipfile.ZIP_STORED   # come nello zip provato
        zf.writestr(zi, appledouble_icona(icona))
    # ---- controllo: le voci giuste, lo script giusto, l'app che si legge tutta, video e README uguali ai file
    errori = []
    with zipfile.ZipFile(zp_fin) as z:
        nomi = z.namelist()
        if nomi != [INSTALLER] + MAC_EXTRA + ['__MACOSX/._' + INSTALLER]: errori.append(f'voci nello zip: {nomi}')
        for nome in MAC_EXTRA:
            with open(os.path.join(MAC_DIR, 'extra', nome), 'rb') as fh:
                if z.read(nome) != fh.read(): errori.append(f'{nome} diverso da strumenti/mac/extra/{nome}')
        with z.open(INSTALLER) as fh:
            testa = fh.read(len(sc) + 12)
            if testa != sc + b'__SCN_APP__\n': errori.append('lo script dentro non e\' strumenti/mac/installa.command')
            with gzip.GzipFile(fileobj=fh) as gz, tarfile.open(fileobj=gz, mode='r|') as tf:
                tn = [m.name for m in tf]
        if z.read('__MACOSX/._' + INSTALLER)[82 + 256 + 4:82 + 256 + 4 + len(icona)] != icona: errori.append('icona diversa da scn.icns')
    serve = ['SCN.app/Contents/Info.plist', 'SCN.app/Contents/MacOS/SCN', 'SCN.app/Contents/_CodeSignature/CodeResources',
             'SCN.app/Contents/Resources/avvio.sh', 'SCN.app/Contents/Resources/scn.icns', 'SCN.app/Contents/Resources/scn/server.py',
             'SCN.app/Contents/Resources/scn/.versione']
    errori += ['manca ' + x for x in serve if x not in tn]
    if len(tn) != nfile + ndir: errori.append(f'voci dell\'app: {len(tn)} invece di {nfile + ndir}')
    print(f'zip: {zp_fin}')
    print(f'     dentro: "{INSTALLER}" (script + SCN.app: {nfile} file, {ndir} cartelle) e la sua icona, ' + ', '.join(MAC_EXTRA) + ' · '
          f'{os.path.getsize(zp_fin) / 1e6:.0f} MB · {time.time() - t0:.0f} s')
    for e in errori: print('     ERRORE:', e)
    print('PACCHETTO PRONTO' if not errori else 'PACCHETTO DA RIFARE')
    return 0 if not errori else 1


if __name__ == '__main__':
    sys.exit(main())
