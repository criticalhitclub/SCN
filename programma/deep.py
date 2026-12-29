"""SCN - lettura profonda del retro: modello visivo locale (llama.cpp + Qwen3.5) per il corsivo a mano.

Tutto gira sul PC, niente cloud. E' opzionale: si attiva dalle impostazioni ("Deep reading"), e la prima volta scarica
  - llama.cpp (binari ufficiali da GitHub, ~30 MB; Vulkan = usa la scheda video di qualsiasi marca, con fallback CPU)
  - ACCURATE: Qwen3.5 4B (~3.5 GB), modello visivo generale: legge e in piu' estrae date, luoghi, nomi, studio
  - MAX: Qwen3.5 9B (~6.5 GB), stesso tipo ma piu' grande: legge meglio il corsivo e riconosce meglio i luoghi
  - CHANDRA: Chandra OCR 2 (solo trascrizione)
Oltre ai retro, con Qwen descrive anche i FRONTI: luoghi (scritti o monumenti riconoscibili), epoca, scena.
poi avvia llama-server in locale (porta 8766) e gli manda i retro come immagini chiedendo una trascrizione in JSON.

Tempi indicativi: con scheda video 3-15 s per retro, solo CPU 30-120 s. Per questo lavora in background (backfill)
e durante una scansione legge solo se il modello e' gia' pronto."""
import os, sys, re, io, json, time, base64, shutil, zipfile, threading, subprocess, traceback, urllib.request, urllib.error
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
import modelli                                        # (5.32) la cartella dei modelli si puo' scegliere (SETTINGS)


def _cache(): return os.path.join(modelli.cartella(), 'gguf')         # modelli scaricati (LLAMA_CACHE)
def _caches(): return [os.path.join(r, 'gguf') for r in modelli.radici()]
LOGF = os.path.join(HERE, 'lettura_profonda_log.txt')
PORT = 8766
VERSION = 8            # (8 = 3.42: verso scelto dalla sicurezza del modello, zoom sulla scritta, campionamento da trascrizione; 7 = le domande della 5) versione della lettura profonda
FRONT_VERSION = 3      # versione della descrizione dei fronti (3 = indizi prima delle conclusioni, eta' apparente per persona, piu' risoluzione)
REDO = (6,)            # letture fatte con le domande della versione 6 (peggiori): si rifanno da sole


# (4.15) i lettori anche su macOS e Linux: la stessa llama.cpp, nella build del sistema. 'vulkan' = quella con la scheda
# video (su Mac la build arm64 usa Metal da sola), 'cpu' = senza.
# (5.32, di TheTartalex) il processore vero, non quello del Python: su Windows ARM SCN e' x64 emulato ma il lettore puo' essere nativo
import macchina, verifica
_ARM = macchina.ARM
WIN_ARM = os.name == 'nt' and _ARM
TAG = 'b12110' if WIN_ARM else 'b11669'               # la build provata; quella nuova solo dove serve: Windows ARM (e German HW)
# le impronte della b11669, per ogni sistema (quelle della b12110 stanno in verifica.py)
verifica.PINS_LLAMA.update({
    'llama-b11669-bin-win-vulkan-x64.zip': (32182350, '2c07574e7bde71321cb785282b20cc821e951132149eeceeea32ddebdbf0598e'),
    'llama-b11669-bin-win-cpu-x64.zip': (19537886, '37b3efcf962847ca869745fd4ccf7f5e7e8dacfeff9fa3523b4ca8cdc66d632b'),
    'llama-b11669-bin-macos-arm64.tar.gz': (12191582, 'dbed55493d72bc1ba2babc8770d669c2289b5bc4ee9fb2a4dfc158d45b7d13fd'),
    'llama-b11669-bin-macos-x64.tar.gz': (11677404, 'cab28238d78158109b48deb27b05d50e0dcef56275d2e76da9ca8281526c7532'),
    'llama-b11669-bin-ubuntu-vulkan-x64.tar.gz': (30497889, 'e8709e5ba6c1b093dea7f3de57f4aba842f9a188fba6b465782d65d6fcfa4d9f'),
    'llama-b11669-bin-ubuntu-vulkan-arm64.tar.gz': (24187561, 'd283522e479c0d532e3a04d715dd852ffb2d95925caa6d41ef2ba53a65e46a51'),
    'llama-b11669-bin-ubuntu-x64.tar.gz': (17851611, 'cf07c1c112d709bd67e522017471de57ed0ec8bea031d732c5422351c07f65ac'),
    'llama-b11669-bin-ubuntu-arm64.tar.gz': (13900160, '9ac6fda2058d35677608a06f751a50122ddfa4ce0ddb7f084466b8e79b6d4a99'),
})
if os.name == 'nt': _OSB = {'vulkan': 'win-cpu-arm64' if _ARM else 'win-vulkan-x64', 'cpu': 'win-cpu-arm64' if _ARM else 'win-cpu-x64'}; _EXT = '.zip'
elif sys.platform == 'darwin': _OSB = {'vulkan': 'macos-arm64' if _ARM else 'macos-x64', 'cpu': 'macos-arm64' if _ARM else 'macos-x64'}; _EXT = '.tar.gz'
else: _OSB = {'vulkan': 'ubuntu-vulkan-arm64' if _ARM else 'ubuntu-vulkan-x64', 'cpu': 'ubuntu-arm64' if _ARM else 'ubuntu-x64'}; _EXT = '.tar.gz'
EXE_NAME = 'llama-server.exe' if os.name == 'nt' else 'llama-server'


def _build_url(kind, tag=None):
    t = tag or TAG
    return f'https://github.com/ggml-org/llama.cpp/releases/download/{t}/llama-{t}-bin-{_OSB[kind]}{_EXT}'
NOWIN = 0x08000000 if os.name == 'nt' else 0


def gpu_vram_gb():
    """Memoria della scheda video in GB (la piu' grande, se sono due), oppure None se non si riesce a saperlo.
    NVIDIA: nvidia-smi. Tutte le marche su Windows: il registro (HardwareInformation.qwMemorySize)."""
    try:
        out = subprocess.run(['nvidia-smi', '--query-gpu=memory.total', '--format=csv,noheader,nounits'],
                             capture_output=True, text=True, timeout=6, creationflags=NOWIN).stdout
        vals = [int(x) for x in out.split() if x.strip().isdigit()]
        if vals: return max(vals) / 1024.0
    except Exception:
        pass
    try:
        import winreg
        base = r'SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
        best = 0
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
            for i in range(32):
                try: sub = winreg.EnumKey(k, i)
                except OSError: break
                try:
                    with winreg.OpenKey(k, sub) as sk:
                        v, _ = winreg.QueryValueEx(sk, 'HardwareInformation.qwMemorySize')
                        if isinstance(v, bytes): v = int.from_bytes(v, 'little')
                        best = max(best, int(v))
                except OSError:
                    continue
        if best > 0: return best / 1024.0 ** 3
    except Exception:
        pass
    return None


# (4.5) TOLTO Qwen3.8 27B: sui retro dell'archivio non leggeva meglio del 9B (10 retro controllati a mano: 4 meglio il 9B,
# 2 meglio il 27B, 4 pari) e occupava 24 GB sul disco e quasi tutta la scheda video. Chi lo aveva scelto passa al 9B.
import contextlib


@contextlib.contextmanager
def heavy():
    """(3.51) era la richiesta singola sul 27B piu' ricco: senza il 27B non cambia niente, resta per chi la chiama"""
    yield


_OVR = threading.local()        # (4.8) per una lettura sola un altro modello (OCR per lingua: olmOCR)


def _cur():
    """il livello con cui si sta leggendo adesso: quello scelto, o quello di una lettura singola"""
    return getattr(_OVR, 'lv', None) or STATE['level']


def _want(level):
    o = getattr(_OVR, 'lv', None)
    return MODELS[o] if o in MODELS else MODELS[level]


_RUN = [None]                   # quale file gira adesso in llama-server


def _repo_dir(model):
    org, _, rest = model.partition('/')
    n = 'models--%s--%s' % (org, rest.partition(':')[0])
    return next((os.path.join(c, n) for c in _caches() if os.path.isdir(os.path.join(c, n))), os.path.join(_cache(), n))


VRAM_GB = gpu_vram_gb()
# 10/11/2026: Qwen3.5 9B (veloce, legge timbri, date e testi a mano; descrive i fronti). Tolti Qwen3.5 4B, Chandra OCR 2
# e (4.5) Qwen3.8 27B.
MODELS = {'max': ('unsloth/Qwen3.5-9B-GGUF:UD-Q4_K_XL', 'Qwen3.5 9B', 6.5)}
# (4.2) DUE LETTORI SPECIALIZZATI, a scelta accanto ai Qwen. Trascrivono soltanto: niente luoghi, niente descrizione dei
# fronti (con loro scelti i fronti non vengono descritti). Servono a confrontarli sui retro veri col tasto AI.
#   ita = ITA-OCR (ueuegio/ITA-OCR, licenza MIT): GLM-OCR da 0,9B riaddestrato sul corsivo ITALIANO. 1,1 GB in tutto.
#         E' il lavoro di un privato (dati di addestramento non pubblici): si usa cosi' com'e', non e' di SCN.
#   olm = olmOCR 2 (allenai/olmOCR-2-7B-1025, licenza Apache 2.0; GGUF di lmstudio-community): 7B, per le altre lingue.
#         ~6 GB di scheda video. Addestrato soprattutto su documenti a stampa in inglese.
# MAI AVVIATI DA CHI LI HA SCRITTI QUI: il codice segue le istruzioni delle due schede, la prima prova vera e' sul PC.
MODELS['ita'] = ('ueuegio/ITA-OCR:Q8_0', 'ITA-OCR', 1.2)
MODELS['olm'] = ('lmstudio-community/olmOCR-2-7B-1025-GGUF:Q4_K_M', 'olmOCR 2', 6.0)
# (4.8) auto = OCR PER LINGUA: legge con ITA-OCR; se la trascrizione e' chiaramente in un'altra lingua (tedesco,
#       inglese, francese, spagnolo, ceco) rilegge quel retro con olmOCR 2. olmOCR si scarica la prima volta che serve.
MODELS['auto'] = MODELS['ita']
# (4.10) altri lettori OCR, scaricati file per file (il file esatto, con l'avanzamento vero):
#   deu = LightOnOCR-3-1B Historic German Handwriting (b-straub, pesi CC BY-SA 4.0, base LightOnOCR-3-1B Apache 2.0):
#         corsivo tedesco, Kurrent e scrittura latina, 1790-meta' '900; CER 4,7% sulle sue 610 pagine di prova. Vuole
#         l'immagine sola, senza testo, temperatura 0, penalita' 1,1 sugli ultimi 20 gettoni. Non addestrato su righe
#         sciolte e cartoncini: sui retro e' da provare. Gira con una build di llama.cpp piu' nuova (b12110), tenuta a parte.
#   pad = PaddleOCR-VL 1.6 (PaddlePaddle, Apache 2.0): 0,9B, 109 lingue, stampa e scritto a mano. Prompt "OCR:".
# MAI AVVIATI DA CHI LI HA SCRITTI QUI: la prima prova vera e' sul PC.
MODELS['deu'] = ('b-straub/LightOnOCR-3-1B-Historic-German-Handwriting:direct', 'German HW', 1.5)
MODELS['pad'] = ('PaddlePaddle/PaddleOCR-VL-1.6-GGUF:direct', 'PaddleOCR-VL', 2.0)
DIRECT = {
    MODELS['deu'][0]: {'files': ('text-q8_0.gguf', 'mmproj-bf16.gguf'), 'tag': 'b12110', 'commit': '88e5812e76894e89d95595ba67f5111661407726'},
    MODELS['pad'][0]: {'files': ('PaddleOCR-VL-1.6-GGUF.gguf', 'PaddleOCR-VL-1.6-GGUF-mmproj.gguf', 'chat_template.jinja'), 'tag': None,
                       'commit': '511b09642bb324401f15f97cc23bc67e8f0a291d'},
    # (5.31) anche questi file per file, a un commit fisso e con l'impronta SHA-256 (verifica.py): prima li scaricava
    # llama-server da solo (-hf) dall'ultima versione caricata dall'autore, senza nessun controllo
    MODELS['max'][0]: {'files': ('Qwen3.5-9B-UD-Q4_K_XL.gguf', 'mmproj-BF16.gguf'), 'tag': None,
                       'commit': '3885219b6810b007914f3a7950a8d1b469d598a5'},
    MODELS['ita'][0]: {'files': ('glm-ocr-ocr-ita-v8-native-3ep-clean-q8_0.gguf', 'glm-ocr-base-mmproj-q8_0.gguf'), 'tag': None,
                       'commit': 'f01db12cc7e316459d7675a907082ef00cea2ac0'},
    MODELS['olm'][0]: {'files': ('olmOCR-2-7B-1025-Q4_K_M.gguf', 'mmproj-olmOCR-2-7B-1025-F16.gguf'), 'tag': None,
                       'commit': '9191740ee2b180bd47741c588d71fcacb40cf200'},
}
AUTO_ROUTE = {'de': 'deu'}                              # per lingua: tedesco -> German HW; le altre -> olmOCR
LANG_OF = {'ita': ['it'], 'deu': ['de'], 'auto': ['it', 'de', 'multi'], 'pad': ['multi'], 'olm': ['multi']}
OCR_ONLY = ('chandra', 'ita', 'olm', 'auto', 'deu', 'pad')           # lettori OCR: trascrivono soltanto (non descrivono i fronti)
RANK = {'Qwen3.5 4B': 1, 'Chandra OCR 2': 1, 'Qwen3.5 9B': 2, 'ITA-OCR': 2, 'olmOCR 2': 2, 'Qwen3.8 27B': 2, 'German HW': 2, 'PaddleOCR-VL': 2}    # chi legge meglio (per non rifare in peggio)
# (ITA-OCR e olmOCR stanno alla pari del 9B finche' non si misura: scegliendoli l'archivio gia' letto NON si rilegge da solo)
LEVELS = ('off', 'ita', 'deu', 'auto', 'pad', 'olm', 'max')
DEFAULT_LEVEL = 'ita'                                   # (4.8) il lettore principale: ITA-OCR
ALIASES = {'fast': 'max', 'accurate': 'max', 'chandra': 'max', 'ultra': 'max'}    # livelli tolti: chi li aveva scelti passa al 9B
SIDE = {'max': 1792, 'ita': 1248, 'olm': 1288, 'auto': 1248, 'deu': 1540, 'pad': 1600}     # lato lungo dell'immagine data al modello
ITA_PROMPT = 'Text Recognition:'                       # il prompt di GLM-OCR, da solo: cosi' e' stato addestrato ITA-OCR
ITA_CANVAS = (960, 1248)                               # la pagina va su una tela fissa 960x1248, come nell'addestramento
OLM_PROMPT = (                                         # il prompt ufficiale di olmOCR 2 (olmocr/prompts/prompts.py, v4)
    "Attached is one page of a document that you must process. "
    "Just return the plain text representation of this document as if you were reading it naturally. Convert equations to LateX and tables to HTML.\n"
    "If there are any figures or charts, label them with the following markdown syntax ![Alt text describing the contents of the figure](page_startx_starty_width_height.png)\n"
    "Return your output as markdown, with a front matter section on top specifying values for the primary_language, is_rotation_valid, rotation_correction, is_table, and is_diagram parameters."
)
CHANDRA_PROMPT = (
    "OCR this image to HTML, arranged as layout blocks. Each layout block should be a div "
    "with the data-bbox attribute representing the bounding box of the block in x0 y0 x1 y1 "
    "format. Bboxes are normalized 0-1000. The data-label attribute is the label for the block.\n\n"
    "Use the following labels:\n"
    "- Caption\n"
    "- Footnote\n"
    "- Equation-Block\n"
    "- List-Group\n"
    "- Page-Header\n"
    "- Page-Footer\n"
    "- Image\n"
    "- Section-Header\n"
    "- Table\n"
    "- Text\n"
    "- Complex-Block\n"
    "- Code-Block\n"
    "- Form\n"
    "- Table-Of-Contents\n"
    "- Figure\n"
    "- Chemical-Block\n"
    "- Diagram\n"
    "- Bibliography\n"
    "- Blank-Page\n\n"
    "Only use these tags ['math', 'br', 'i', 'b', 'u', 'del', 'sup', 'sub', 'table', 'tr', "
    "'td', 'p', 'th', 'div', 'pre', 'h1', 'h2', 'h3', 'h4', 'h5', 'ul', 'ol', 'li', 'input', "
    "'a', 'span', 'img', 'hr', 'tbody', 'small', 'caption', 'strong', 'thead', 'big', 'code', "
    "'chem'], and these attributes ['class', 'colspan', 'rowspan', 'display', 'checked', "
    "'type', 'border', 'value', 'style', 'href', 'alt', 'align', 'data-bbox', 'data-label'].\n\n"
    "Guidelines:\n"
    "* Inline math: Surround math with <math>...</math> tags. Math expressions should be rendered "
    "in KaTeX-compatible LaTeX. Use display for block math.\n"
    "* Tables: Use colspan and rowspan attributes to match table structure.\n"
    "* Formatting: Maintain consistent formatting with the image, including spacing, indentation, "
    "subscripts/superscripts, and special characters.\n"
    "* Images: Include a description of any images in the alt attribute of an <img> tag. Do not "
    "fill out the src property. Describe in detail inside the div tag. Also convert charts to high "
    "fidelity data, and convert diagrams to mermaid.\n"
    "* Forms: Mark checkboxes and radio buttons properly.\n"
    "* Text: join lines together properly into paragraphs using <p>...</p> tags. Use <br> tags for "
    "line breaks within paragraphs, but only when absolutely necessary to maintain meaning.\n"
    "* Chemistry: Use <chem>...</chem> tags for chemical formulas with reactive SMILES.\n"
    "* Lists: Preserve indents and proper list markers.\n"
    "* Use the simplest possible HTML structure that accurately represents the content of the block.\n"
    "* Make sure the text is accurate and easy for a human to read and interpret. Reading order "
    "should be correct and natural."
)
# (prompt ufficiale di Chandra OCR 2, dal toolkit churro-ocr: il modello e' addestrato su questo)

STATE = {'level': 'off', 'phase': 'off', 'detail': '', 'progress': None, 'model': '', 'backend': '', 'read': 0, 'avg_secs': None, 'error': '',
         'awake': False, 'wakes': 0}
_PROC = None
_LOCK = threading.Lock()        # una lettura alla volta
_START_LOCK = threading.Lock()
# IL MODELLO STA IN MEMORIA SOLO MENTRE ANALIZZA (10/11/2026). Prima llama-server restava acceso con 6-12 GB di scheda
# video occupati per tutto il tempo dell'app, anche a far niente. Ora 'ready' vuol dire "scelto, scaricato, a
# disposizione": viene caricato alla prima cosa da leggere e scaricato dopo IDLE_SECS senza lavoro.
IDLE_SECS = 120
BUSY = lambda: False            # l'app sta scansionando? (lo imposta server.py): durante una passata il modello non si scarica
_LAST_USE = [0.0]
_BACKEND = [None]               # (tipo, strati GPU) con cui e' partito l'ultima volta: il risveglio riparte da li'
_FAILS = [0]
_WAKING = [False]
_WATCH = [None]
_GEN = [0]                      # ogni scelta di livello ha un numero: vince sempre l'ultima
_log_fn = lambda m: None


def _log(m):
    try:
        with open(LOGF, 'a', encoding='utf-8') as fh: fh.write(time.strftime('%Y-%m-%d %H:%M:%S  ') + m + '\n')
    except Exception: pass
    _log_fn('deep reading: ' + m)


def status():
    s = dict(STATE)
    s['levels'] = {k: {'name': v[1], 'gb': v[2]} for k, v in MODELS.items()}
    s['ready'] = ready()
    s['awake'] = awake()
    if s['ready'] and not s['awake'] and not _WAKING[0]: s['detail'] = _asleep_detail()
    s['quant'] = MODELS.get(STATE['level'], ('',))[0].partition(':')[2]
    s['installed'] = installed()
    s['langs'] = LANG_OF
    return s


_INST = [0.0, {}]


def installed():
    """(4.10) quali lettori sono gia' sul disco (per le bandiere nella finestra READING); si rilegge ogni 15 s"""
    if time.time() - _INST[0] > 15:
        try: _INST[1] = {k: _model_cached(v[0]) for k, v in MODELS.items()}
        except Exception: pass
        _INST[0] = time.time()
    return _INST[1]


def ready():
    """la lettura profonda e' a disposizione (modello scelto e scaricato). NON vuol dire che e' in memoria:
    dorme finche' non c'e' qualcosa da analizzare (vedi _ensure) e torna a dormire da solo."""
    return STATE['phase'] == 'ready'


def awake():
    return _PROC is not None and _PROC.poll() is None and bool(STATE.get('awake'))


def _name():
    if STATE['level'] == 'auto': return 'by language'
    return MODELS[STATE['level']][1] if STATE['level'] in MODELS else ''


def _asleep_detail():
    return f'{_name()} · asleep (loads only while it analyses)'


def _set(phase=None, detail=None, progress=None, **kw):
    if phase is not None: STATE['phase'] = phase
    if detail is not None: STATE['detail'] = detail
    STATE['progress'] = progress
    STATE.update(kw)


# ----------------------------------------------------------------------------- download
def _download(url, dst, label, expect_mb=None, pin=None):
    """(5.31) da verifica.download: il file compare solo se e' arrivato intero e con l'impronta giusta"""
    import verifica
    t0 = time.time(); got = [0]
    def prog(done, total):
        got[0] = done
        if total: _set(detail=f'{label}: {done / 2 ** 20:.0f} / {total / 2 ** 20:.0f} MB', progress=min(0.99, done / total))
        else: _set(detail=f'{label}: {done / 2 ** 20:.0f} MB', progress=None)
    pin = pin or verifica.expected(os.path.basename(dst))
    if pin is None: _log(f'attenzione: nessuna impronta nota per {os.path.basename(dst)}, controllo solo che arrivi intero')
    verifica.download(url, dst, pin, prog, ua='CRIT-SCAN')
    _log(f'scaricato e controllato {os.path.basename(dst)} ({got[0] / 2 ** 20:.0f} MB in {time.time() - t0:.0f} s)')


def _bin_dir(kind, tag=None):
    n = f'arm64-{tag or TAG}' if WIN_ARM else kind if not tag or tag == TAG else f'{kind}-{tag}'
    return next((d for d in (os.path.join(r, 'llama', n) for r in modelli.radici()) if os.path.exists(os.path.join(d, EXE_NAME))), os.path.join(modelli.cartella(), 'llama', n))


def _ensure_binaries(kind, tag=None, scarica=None):
    """-> llama-server.exe per quel backend (scaricata se manca). tag: una build diversa per un lettore che la vuole."""
    d = _bin_dir(kind, tag)
    exe = os.path.join(d, EXE_NAME)
    if os.path.exists(exe): return exe
    os.makedirs(os.path.dirname(d), exist_ok=True)
    z = d + _EXT
    if not scarica: _set('download_bin', f'downloading llama.cpp ({kind}{" " + tag if tag else ""})…', 0)
    import verifica
    u = _build_url(kind, tag)
    pin = verifica.expected(u.rsplit('/', 1)[1])
    if scarica: scarica(u, z, pin)                      # (5.32) dalla finestra SETTINGS: lo stato del lettore non cambia
    else: _download(u, z, f'llama.cpp {kind}', pin=pin)    # (5.31) la build esatta del tag
    tmpd = d + '_tmp'
    shutil.rmtree(tmpd, ignore_errors=True)
    if _EXT == '.zip':
        with zipfile.ZipFile(z) as zf: zf.extractall(tmpd)
    else:
        import tarfile
        with tarfile.open(z) as tf:
            try: tf.extractall(tmpd, filter='data')
            except TypeError: tf.extractall(tmpd)
    # alcune release mettono i file in una sottocartella
    inner = next((r for r, _, fs in os.walk(tmpd) if EXE_NAME in fs), None)
    if not inner: raise RuntimeError(EXE_NAME + ' not found in the downloaded archive')
    if os.name != 'nt':
        for f in os.listdir(inner):
            fp = os.path.join(inner, f)
            if os.path.isfile(fp) and (f.startswith('llama-') or f.endswith(('.so', '.dylib')) or '.so.' in f):
                try: os.chmod(fp, 0o755)
                except OSError: pass
    shutil.rmtree(d, ignore_errors=True)
    shutil.move(inner, d); shutil.rmtree(tmpd, ignore_errors=True)
    try: os.remove(z)
    except OSError: pass
    return exe


def _exe_path(kind, tag=None):
    return os.path.join(_bin_dir(kind, tag), EXE_NAME)


# ----------------------------------------------------------------------------- server
def _http(path, data=None, timeout=10):
    req = urllib.request.Request(f'http://127.0.0.1:{PORT}{path}', data=json.dumps(data).encode() if data is not None else None,
                                 headers={'Content-Type': 'application/json'}, method='POST' if data is not None else 'GET')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode('utf-8', 'replace') or '{}')
    except urllib.error.HTTPError as e:
        try: msg = e.read().decode('utf-8', 'replace')[:400]
        except Exception: msg = ''
        raise RuntimeError(f'HTTP {e.code}: {msg or e.reason}') from None


# Se llama-server rifiuta una domanda (HTTP 400: parametro che questa versione non accetta, immagine troppo grande
# per il contesto...) la si rifa' da sola in modo prudente e lo si ricorda: 1 = campionamento della 3.41 (che
# funzionava), 2 = anche immagine piu' piccola. Il motivo esatto finisce in lettura_profonda_log.txt.
_SAFE = [0]
SAFE_DROP = ('min_p', 'presence_penalty', 'dry_multiplier', 'dry_base', 'dry_allowed_length', 'dry_penalty_last_n', 'logprobs')


def _safe_body(body, level):
    b = {k: v for k, v in body.items() if k not in SAFE_DROP}
    b['repeat_penalty'] = 1.1
    if level >= 2:
        try:
            msgs = json.loads(json.dumps(b['messages']))
            part = msgs[0]['content'][0]
            head, data = part['image_url']['url'].split(',', 1)
            im = cv2.imdecode(np.frombuffer(base64.b64decode(data), np.uint8), cv2.IMREAD_COLOR)
            im = cv2.resize(im, None, fx=0.7, fy=0.7, interpolation=cv2.INTER_AREA)
            part['image_url']['url'] = head + ',' + base64.b64encode(cv2.imencode('.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()).decode()
            b['messages'] = msgs
        except Exception:
            pass
    return b


def _kill():
    global _PROC
    p = _PROC; _PROC = None
    STATE['awake'] = False
    if p and p.poll() is None:
        try:
            p.terminate(); p.wait(10)
        except Exception:
            try: p.kill()
            except Exception: pass


def kill_orphans():
    """llama-server rimasti vivi da una sessione precedente di SCN (app chiusa di colpo): tengono occupata
    la porta e la memoria della scheda video, e il nuovo non parte. Chiudo solo quelli della nostra cartella."""
    if os.name != 'nt':
        try:                                            # (4.15) macOS / Linux: i llama-server partiti dalla nostra cartella
            pids = []
            for d in (os.path.join(r_, 'llama', '') for r_ in modelli.radici()):
                r = subprocess.run(['pgrep', '-f', re.escape(d)], capture_output=True, text=True, timeout=10)
                pids += [int(x) for x in (r.stdout or '').split() if x.strip().isdigit() and int(x) != os.getpid()]
            for pid in pids:
                try: os.kill(pid, 15)
                except OSError: pass
            if pids: _log(f'chiusi llama-server rimasti aperti: {pids}'); time.sleep(1.5)
        except Exception as e:
            _log(f'pulizia llama-server: {e}')
        return
    try:
        noi = ','.join("'" + os.path.join(r_, 'llama', '').replace("'", "''") + "'" for r_ in modelli.radici())
        ps = (f"$n = @({noi}); Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" | "
              "Where-Object { $e = [string]$_.ExecutablePath; @($n | Where-Object { $e.StartsWith($_, 'OrdinalIgnoreCase') }).Count } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; $_.ProcessId }")
        r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=30,
                           creationflags=0x08000000)
        pids = [x for x in (r.stdout or '').split() if x.strip().isdigit()]
        if pids: _log(f'chiusi llama-server rimasti aperti: {pids}'); time.sleep(1.5)
    except Exception as e:
        _log(f'pulizia llama-server: {e}')


def _port_free():
    import socket
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(('127.0.0.1', PORT)) != 0


def _direct_dir(model):
    return os.path.join(_cache(), 'direct', model.partition(':')[0].replace('/', '--'))


def _direct_files(model, full=False):
    """(4.10) i file di un lettore scaricato file per file, se ci sono tutti -> lista di percorsi, altrimenti None"""
    spec = DIRECT.get(model)
    if not spec: return None
    import verifica
    out = []
    for f in spec['files']:
        pin = _pin(model, f)
        p = modelli.trova('gguf', 'direct', model.partition(':')[0].replace('/', '--'), f)
        if not verifica.is_good(p, pin) if full else not _size_ok(p, pin):
            p = _legacy_file(model, f, pin, full)              # (5.31) gia' scaricato da llama-server (-hf) prima della 5.31
        if not p: return None
        out.append(p)
    return out


def _pin(model, f):
    import verifica
    return verifica.expected(f, model.partition(':')[0].replace('/', '--') + '/' + f)


def _size_ok(p, pin):
    try: sz = os.path.getsize(p)
    except OSError: return False
    return sz > 0 and (not pin or not pin[0] or sz == pin[0])


def _legacy_file(model, f, pin, full):
    """lo stesso file nella cache di llama-server (versioni prima della 5.31), se e' quello giusto"""
    import verifica
    d = _repo_dir(model)
    if not pin or not os.path.isdir(d): return None
    for root, _dd, files in os.walk(d):
        if f in files:
            p = os.path.join(root, f)
            if (verifica.is_good(p, pin) if full else _size_ok(p, pin)): return p
    return None


def _download_direct(model, name, gen=None):
    """scarica i file del lettore da Hugging Face uno per uno, con MB e percentuale"""
    repo = model.partition(':')[0]; d = _direct_dir(model); os.makedirs(d, exist_ok=True)
    files = DIRECT[model]['files']
    for i, f in enumerate(files, 1):
        if gen is not None and gen != _GEN[0]: raise _Superseded()
        dst = os.path.join(d, f); pin = _pin(model, f)
        import verifica
        if verifica.is_good(modelli.trova('gguf', 'direct', repo.replace('/', '--'), f), pin) or _legacy_file(model, f, pin, True): continue
        _set('download_model', f'downloading {name} {i}/{len(files)}…', 0.0)
        rev = DIRECT[model].get('commit') or 'main'          # (5.31) sempre la stessa versione dei file
        _download(f'https://huggingface.co/{repo}/resolve/{rev}/{f}', dst, f'downloading {name} {i}/{len(files)}', pin=pin)


def _tag_for(model):
    return (DIRECT.get(model) or {}).get('tag')


def _local_files(model):
    if model in DIRECT:
        ps = _direct_files(model, full=True)
        return (ps[0], ps[1]) if ps else None
    """(modello.gguf, mmproj.gguf) gia' sul disco per quel modello, oppure None. Con i file locali llama-server parte
    con -m/--mmproj: niente controllo su internet a ogni risveglio (prima ogni risveglio chiedeva a Hugging Face e
    provava a creare collegamenti che Windows rifiuta), risveglio piu' veloce e funziona anche senza rete."""
    quant = model.partition(':')[2].lower()
    d = _repo_dir(model)
    if not quant or not os.path.isdir(d): return None
    ref = ''
    try:
        with open(os.path.join(d, 'refs', 'main'), encoding='utf-8') as fh: ref = fh.read().strip()
    except OSError:
        pass
    gg, mm = [], []
    for root, _dd, files in os.walk(d):
        for f in files:
            fl = f.lower()
            if not fl.endswith('.gguf'): continue
            p = os.path.join(root, f)
            if os.path.getsize(p) < 50 * 2 ** 20: continue                      # file troncati / segnaposto
            pri = 0 if (ref and ref in root) else 1                              # prima la versione attuale
            if 'mmproj' in fl: mm.append((pri, 'f16' not in fl, p))     # (4.2) anche 'glm-ocr-base-mmproj-q8_0.gguf'
            elif ('-' + quant + '.gguf') in fl or fl.endswith(quant + '.gguf'): gg.append((pri, p))
    if not gg or not mm: return None
    return sorted(gg)[0][1], sorted(mm)[0][2]


def _launch(exe, model, ngl, ctx=6144):
    """avvia llama-server: dai file sul disco se ci sono, altrimenti -hf (scarica modello + mmproj in CACHE). -> Popen"""
    global _PROC
    os.makedirs(_cache(), exist_ok=True)
    env = dict(os.environ, LLAMA_CACHE=_cache())
    if os.name != 'nt':                                 # (4.15) le librerie della build stanno accanto al programma
        k_ = 'DYLD_LIBRARY_PATH' if sys.platform == 'darwin' else 'LD_LIBRARY_PATH'
        env[k_] = os.path.dirname(exe) + (os.pathsep + env[k_] if env.get(k_) else '')
    loc = _local_files(model)
    if not loc and model in DIRECT:                    # (5.31) mai -hf per i lettori con l'impronta: si riscaricano i file giusti
        _download_direct(model, MODELS_NAME.get(model, model))
        loc = _local_files(model)
        if not loc: raise RuntimeError('model files missing or damaged')
    src = ['-m', loc[0], '--mmproj', loc[1]] if loc else ['--hf-repo', model]
    for f in (_direct_files(model) or []):
        if f.endswith('.jinja'): src += ['--chat-template-file', f]          # (4.10) PaddleOCR-VL: il suo modello di chat
    _OFFLOAD[0] = None
    args = [exe] + src + ['--host', '127.0.0.1', '--port', str(PORT), '--n-gpu-layers', str(ngl), '--ctx-size', str(ctx),
            '--jinja', '--reasoning-budget', '0', '--no-webui', '--parallel', '1', '--temp', '0.1', '--top-k', '20',
            '--top-p', '0.9', '--image-min-tokens', '1024', '--image-max-tokens', '2304', '--log-colors', 'off']
    flags = 0x08000000 if os.name == 'nt' else 0
    _PROC = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                             cwd=os.path.dirname(exe), env=env, creationflags=flags, bufsize=1)
    threading.Thread(target=_pump, args=(_PROC, model), daemon=True).start()
    return _PROC


_LAST_LINES = []
_OFFLOAD = [None]               # (strati sulla scheda video, strati totali) dal log di llama-server
def _pump(p, model):
    """legge il log del server: progresso del download del modello e messaggi d'errore utili"""
    pct = re.compile(r'(\d{1,3})(?:\.\d+)?%')
    for line in p.stdout:
        line = line.rstrip()
        if not line: continue
        _LAST_LINES.append(line); del _LAST_LINES[:-40]
        mo = re.search(r'offloaded (\d+)/(\d+) layers to GPU', line)
        if mo: _OFFLOAD[0] = (int(mo.group(1)), int(mo.group(2)))
        if STATE['phase'] in ('download_model', 'starting'):
            m = pct.findall(line)
            if m and ('download' in line.lower() or 'curl' in line.lower() or '%' in line):
                v = int(m[-1])
                if 0 <= v <= 100 and (STATE['progress'] is None or STATE['phase'] != 'download_model'):
                    _set('download_model', f'downloading {MODELS_NAME.get(model, model)}: {v}%', v / 100)
        if 'error' in line.lower() or 'failed' in line.lower():
            _log(line[:300])


MODELS_NAME = {v[0]: v[1] for v in MODELS.values()}


_model_cached_quick = [True]


class _Superseded(Exception):
    pass


def _cache_bytes():
    n = 0
    for root, _d, files in os.walk(_cache()):
        for f in files:
            try: n += os.path.getsize(os.path.join(root, f))
            except OSError: pass
    return n


def _wait_ready(p, max_secs, gen=None, dl=None):
    """dl = (nome, GB attesi, byte nella cartella dei modelli prima di partire): mentre scarica, l'avanzamento si misura
    da quanto cresce la cartella (4.8: il log di llama-server non lo dice sempre, e la percentuale restava ferma)"""
    t0 = time.time(); last = ''
    while time.time() - t0 < max_secs:
        if gen is not None and gen != _GEN[0]: raise _Superseded()
        if p.poll() is not None:
            time.sleep(0.5)
            bad = [l for l in _LAST_LINES if any(w in l.lower() for w in ('error', 'fail', 'out of memory', 'unable', 'cannot', 'bind'))]
            return False, 'llama-server exited (code %s): %s' % (p.returncode, ' | '.join((bad or _LAST_LINES)[-4:])[:700])
        try:
            st, j = _http('/health', timeout=5)
            if st == 200 and j.get('status') == 'ok': return True, ''
        except Exception as e:
            last = str(e)[:120]
        if dl and STATE['phase'] in ('download_model', 'starting') and not _model_cached_quick[0]:
            got = max(0, _cache_bytes() - dl[2]); tot = dl[1] * 1e9
            if got > 2 ** 20:
                v = min(0.99, got / tot)
                if v < 0.99: _set('download_model', f'downloading {dl[0]} · {got / 1e6:,.0f} / {tot / 1e6:,.0f} MB'.replace(',', '.'), v)
                else: _set('starting', f'installing {dl[0]}…', None)
        if STATE['phase'] == 'download_model' and STATE['progress'] is not None and STATE['progress'] >= 0.99:
            _set('starting', 'loading the model…', None)
        time.sleep(2)
    return False, 'timeout waiting for llama-server (' + last + ')'


def _model_cached(model):
    """il modello e' gia' sul disco? llama.cpp li tiene o direttamente in CACHE (org_repo_file.gguf) o, le versioni
    nuove, in CACHE/models--org--repo/snapshots/<id>/file.gguf: prima guardavo solo il primo posto, il modello risultava
    sempre 'da scaricare' e all'avvio veniva caricato in memoria anche senza niente da leggere."""
    if model in DIRECT: return bool(_direct_files(model))
    repo, _, quant = model.partition(':')
    name = repo.split('/')[-1].lower()                       # qwen3.8-27b-gguf
    stem = name[:-5] if name.endswith('-gguf') else name     # qwen3.8-27b
    try:
        for root, _dirs, files in (x for c in _caches() for x in os.walk(c)):
            here = (os.path.relpath(root, os.path.dirname(os.path.dirname(root))) + '/').replace('\\', '/').lower()
            for f in files:
                fl = f.lower()
                if not fl.endswith('.gguf') or 'mmproj' in fl: continue
                if (name in fl or name in here or stem in fl) and (not quant or quant.lower() in fl):
                    return True
    except OSError:
        pass
    return False


def _start(level, gen=None, wake=False, mt=None):
    """scala di tentativi: vulkan+GPU -> vulkan solo CPU -> build CPU. Ritorna True se pronto.
    Se nel frattempo l'utente sceglie un altro livello (gen cambiato) si ferma subito: vince l'ultima scelta.
    wake=True: e' un risveglio (modello gia' scelto e scaricato): la fase resta 'ready', cambia solo la scritta,
    e si riparte dalla configurazione che ha funzionato l'ultima volta."""
    model, name, gb = mt or MODELS[level]
    kill_orphans()
    cached = _model_cached(model)
    if model in DIRECT and not cached:
        try:
            _download_direct(model, name, gen)
        except _Superseded:
            raise
        except Exception as e:
            _log(f'download {name}: {e}'); _set('error', f'could not download {name}', None, error=str(e)[:300]); return False
        cached = _model_cached(model)
    base = 0 if cached else _cache_bytes()
    ladder = [('vulkan', 99), ('vulkan', 24), ('vulkan', 0), ('cpu', 0)]
    if _BACKEND[0] in ladder: ladder.remove(_BACKEND[0]); ladder.insert(0, _BACKEND[0])
    for kind, ngl in ladder:
        if gen is not None and gen != _GEN[0]: raise _Superseded()
        try:
            exe = _ensure_binaries(kind, _tag_for(model))
        except Exception as e:
            _log(f'binari {kind}: {e}'); continue
        if not _port_free():
            _kill(); time.sleep(1)
        back = f'{kind}{" GPU" if ngl else " CPU"}'
        if wake and cached:
            STATE['detail'] = f'{name} · waking up…'; STATE['backend'] = back
        else:
            _set('download_model' if not cached else 'starting', (f'downloading {name} ({gb:.1f} GB, once)…' if not cached else f'loading {name}…'), None,
                 model=name, backend=back)
        _log(f'avvio {kind} ngl={ngl} modello {model}' + (' (risveglio)' if wake else ''))
        try:
            p = _launch(exe, model, ngl)
        except Exception as e:
            _log(f'avvio {kind} fallito: {e}'); continue
        _model_cached_quick[0] = cached
        ok, err = _wait_ready(p, max(3600, int(gb * 600)) if not cached else 600, gen,
                              None if cached else (name, gb, base))    # modelli grandi: piu' tempo per scaricarli
        if ok:
            _BACKEND[0] = (kind, ngl); _LAST_USE[0] = time.time(); _RUN[0] = model
            _set('ready', f'{name} · {back} · in memory', None, error='', awake=True, model=name, backend=back)
            _log(f'pronto: {name} su {kind} ngl={ngl}')
            _watch()
            return True
        _log(f'{kind} ngl={ngl}: {err}')
        _kill()
        cached = _model_cached(model)
        if 'exited' not in err and not cached:
            break                                   # il download e' fallito: inutile cambiare backend
    _set('error', 'could not start the local model', None, error=' | '.join(_LAST_LINES[-2:])[:300])
    return False


def _ensure():
    """Il modello e' in memoria? Se dorme lo carica adesso (chi arriva nel frattempo aspetta in coda). -> True se risponde.
    Va chiamata con _LOCK preso."""
    if STATE['phase'] != 'ready': return False
    level, gen = STATE['level'], _GEN[0]
    if level not in MODELS: return False
    mt = _want(level)
    if awake():
        if _RUN[0] in (None, mt[0]):
            _LAST_USE[0] = time.time(); return True
        _log(f'cambio modello: {_RUN[0]} -> {mt[0]}' + (' (richiesta singola)' if mt is not MODELS[level] else ' (analisi automatica)'))
        _kill()
    with _START_LOCK:
        if gen != _GEN[0] or STATE['phase'] != 'ready': return False
        if awake() and _RUN[0] in (None, mt[0]):
            _LAST_USE[0] = time.time(); return True
        t0 = time.time(); _WAKING[0] = True
        try:
            _kill()
            ok = _start(level, gen, wake=True, mt=mt)
        except _Superseded:
            _kill(); return False
        except Exception:
            _log(traceback.format_exc()[-600:]); ok = False
            _set('error', 'unexpected error, see lettura_profonda_log.txt', None)
        finally:
            _WAKING[0] = False
        if ok:
            STATE['wakes'] += 1
            _log(f'svegliato in {time.time() - t0:.0f} s: resta in memoria finche\' lavora, poi si scarica dopo {IDLE_SECS} s')
        _LAST_USE[0] = time.time()
        return ok


def _chat(body, timeout, what):
    """una domanda al modello (svegliandolo se dorme). -> risposta JSON di llama-server oppure None"""
    with _LOCK:
        if not _ensure(): return None
        try:
            if _SAFE[0]: body = _safe_body(body, _SAFE[0])
            try:
                st, j = _http('/v1/chat/completions', body, timeout=timeout)
            except RuntimeError as e:
                if 'HTTP 400' not in str(e) or _SAFE[0] >= 2: raise
                _log(f'{what}: il server rifiuta la domanda ({e}): la rifaccio in modo prudente')
                j = None
                for lv in range(_SAFE[0] + 1, 3):
                    try:
                        st, j = _http('/v1/chat/completions', _safe_body(body, lv), timeout=timeout)
                        _SAFE[0] = lv; _log(f'domande prudenti (livello {lv}) accettate: le uso da qui in poi'); break
                    except RuntimeError as e2:
                        if 'HTTP 400' not in str(e2): raise
                        _log(f'livello {lv} rifiutato anche: {e2}')
                if j is None: raise RuntimeError('the server refuses even the cautious questions')   # (5.01)
            _FAILS[0] = 0
            return j
        except Exception as e:
            _log(f'{what}: {e}')
            if _PROC is None or _PROC.poll() is not None:        # il server e' morto durante la domanda
                _kill(); _FAILS[0] += 1
                if _FAILS[0] >= 3 and STATE['phase'] == 'ready':
                    _set('error', 'the local model keeps stopping', None, error=' | '.join(_LAST_LINES[-2:])[:300])
                elif STATE['phase'] == 'ready':
                    STATE['detail'] = _asleep_detail()
            return None
        finally:
            _LAST_USE[0] = time.time()


def sleep_now(why=''):
    """scarica il modello dalla memoria (resta scelto: si ricarica da solo alla prossima analisi)"""
    if not _LOCK.acquire(blocking=False): return False
    try:
        if not _START_LOCK.acquire(blocking=False): return False
        try:
            if not awake() or STATE['phase'] != 'ready': return False
            _kill()
            STATE['detail'] = _asleep_detail()
            _log('modello scaricato dalla memoria' + (f' ({why})' if why else ''))
            return True
        finally:
            _START_LOCK.release()
    finally:
        _LOCK.release()


def _watch():
    """sentinella: senza niente da analizzare da IDLE_SECS, il modello esce dalla memoria"""
    if _WATCH[0] is not None and _WATCH[0].is_alive(): return
    def run():
        while True:
            time.sleep(2)
            try:
                if awake() and BUSY(): _LAST_USE[0] = time.time()      # passata in corso: alla fine ci sono i retro da leggere
                if awake() and STATE['phase'] == 'ready' and time.time() - _LAST_USE[0] > IDLE_SECS:
                    sleep_now(f'niente da analizzare da {IDLE_SECS} s')
            except Exception:
                pass
    _WATCH[0] = threading.Thread(target=run, daemon=True); _WATCH[0].start()


def wake():
    """comincia a caricare il modello SENZA aspettare (es. parte un'anteprima: tra poco servira')"""
    if awake(): _LAST_USE[0] = time.time()          # gia' in memoria: tra poco serve, non scaricarlo proprio adesso
    if STATE['phase'] != 'ready' or awake() or _WAKING[0]: return
    def run():
        try:
            with _LOCK: _ensure()
        finally:
            _WAKING[0] = False
    _WAKING[0] = True
    threading.Thread(target=run, daemon=True).start()


def wait_awake(secs):
    """aspetta al massimo secs che il modello sia in memoria (dopo wake()). -> True se lo e'"""
    t0 = time.time()
    while time.time() - t0 < secs:
        if awake(): return True
        if STATE['phase'] != 'ready' or not _WAKING[0]: break
        time.sleep(0.3)
    return awake()


def enable(level, log=lambda m: None):
    """Attiva (o cambia livello). Torna subito: il lavoro e' in un thread, lo stato si legge con status().
    Clic veloci (off -> qwen -> max): parte SOLO l'ultimo livello scelto; un avvio in corso di un livello
    vecchio viene interrotto (prima un clic veloce veniva scartato e restava il modello sbagliato)."""
    global _log_fn
    _log_fn = log
    level = ALIASES.get(level, level)
    if level not in LEVELS: level = 'off'
    _GEN[0] += 1; gen = _GEN[0]
    STATE['level'] = level
    _log(f'livello scelto: {level}' + (f' -> {MODELS[level][0]} (scheda video: {"?" if VRAM_GB is None else round(VRAM_GB, 1)} GB)' if level in MODELS else ''))
    if level == 'off':
        _kill(); _set('off', '', None, model='', backend='')
        return
    model, name, gb = MODELS[level]
    if ready() and STATE.get('model') == name:
        return                                      # gia' scelto quel modello
    _kill()                                         # ferma subito il modello vecchio (anche se stava caricando)
    _FAILS[0] = 0; _BACKEND[0] = None
    if _model_cached(model) and any(os.path.exists(_exe_path(k, _tag_for(model))) for k in ('vulkan', 'cpu')):
        # gia' scaricato: a disposizione subito, SENZA caricarlo. Entra in memoria alla prima cosa da analizzare.
        _set('ready', '', None, model=name, backend='', error='')
        STATE['detail'] = _asleep_detail()
        _log(f'{name} a disposizione: si carica solo quando c\'e\' da analizzare')
        _watch()
        return
    _set('starting', f'switching to {name}…', None, model=name, backend='')
    def run():
        with _START_LOCK:                           # aspetta che l'avvio precedente si sia fermato
            if gen != _GEN[0]: return               # nel frattempo e' stato scelto un altro livello
            try:
                _kill()
                _start(level, gen)
            except _Superseded:
                _log(f'avvio di {name} interrotto: scelto un altro livello')
                _kill()
            except Exception:
                _log(traceback.format_exc()[-600:])
                _set('error', 'unexpected error, see lettura_profonda_log.txt', None)
    threading.Thread(target=run, daemon=True).start()


def stop():
    _GEN[0] += 1
    _kill()
    if STATE['phase'] == 'ready': _set('off', '', None)


# ----------------------------------------------------------------------------- lettura
PROMPT = ("This is the back of an old photograph (Italy, 1900-1980; sometimes German, English, French or Czech). "
          "Transcribe ALL the writing: handwriting in ink or pencil (often old-fashioned cursive, with abbreviations), rubber stamps, printed text. "
          "Read it letter by letter and write exactly what is written, line by line, in the original language and spelling. Do not translate, "
          "do not modernise, do not complete words that are not there. If ONE word is truly unreadable write [?] in its place, but always try "
          "your best reading first. Dates are often written like 12.8.29, 4/1/59, 11 Luglio 1928. "
          "Ignore the faint repeated paper brand watermark (Ferrania, Agfa, Kodak...) and the printed postcard lines unless they are the only text. "
          "Answer ONLY with a JSON object with these keys: "
          "\"upright\" (first look: false if in this image the writing is upside down or sideways, true if it is the right way up), "
          "\"text\" (the full transcription, lines separated by \\n), \"lang\" (ISO code), \"handwritten\" (true if most of the text is handwritten), "
          "\"dates\" (list of dates/years found, as written), \"places\" (list of place names), \"names\" (list of person names), "
          "\"studio\" (photographer/studio name and city if stamped, else \"\"). Keep it short: never repeat a line, never output empty lines. "
          "Only list dates, places, names and studio that are literally written in your transcription. "
          "If there is no writing at all (blank back, only printed postcard lines or a paper watermark), return {\"text\": \"\", \"dates\": [], \"places\": [], \"names\": [], \"studio\": \"\"}.")


def line_dir(bgr, alpha=None):
    """Le righe scritte a mano sono orizzontali ('h') o verticali ('v', retro da girare di 90 gradi)?
    -> (direzione o None, rapporto). Serve perche' l'OCR non riesce a dirlo sul corsivo, e il modello legge
    molto peggio una scritta di traverso."""
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
    g = g.copy()
    if alpha is not None: g[alpha < 128] = 255
    f = 800 / max(g.shape); s = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else g
    b = int(0.04 * min(s.shape)); s = s[b:-b, b:-b]
    if min(s.shape) < 40: return None, 1.0
    bg = cv2.medianBlur(s, 31).astype(np.int16)
    ink = ((bg - s.astype(np.int16)) > 12).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(ink, 8)
    ok = np.zeros(n, bool)
    for i in range(1, n):
        x, y, w, h, area = st[i]
        ok[i] = area >= 6 and max(w, h) <= 0.5 * max(s.shape)       # niente puntini ne' righe lunghe della cartolina
    keep = ok[lab].astype(np.float32)
    if keep.sum() < 80: return None, 1.0
    k = max(9, int(0.06 * max(s.shape))) | 1
    ph = cv2.blur(keep, (k, 1)).sum(1); pv = cv2.blur(keep, (1, k)).sum(0)
    a = float((ph / (ph.mean() + 1e-6)).std()); c = float((pv / (pv.mean() + 1e-6)).std())
    r = a / (c + 1e-6)
    if 0.8 < r < 1.25: return None, round(r, 2)
    return ('h' if r > 1 else 'v'), round(r, 2)


def ink_box(bgr, alpha=None):
    """riquadro che contiene TUTTA la scrittura del retro (inchiostro, matita, timbri), con margine largo.
    -> (x0, y0, x1, y1) nelle coordinate dell'immagine, oppure None se la scrittura occupa gran parte del retro
    (ritagliare non serve) o non si trova niente. Segni = tratti con un nucleo ben scuro (isteresi: la grana della
    carta non passa, la matita sbiadita attaccata a un tratto si'); il riquadro li prende TUTTI, anche quelli isolati."""
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
    g = g.copy()
    if alpha is not None: g[alpha < 128] = 255
    H, W = g.shape
    f = min(1.0, 1000.0 / max(H, W)); s = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else g
    b = max(2, int(0.04 * min(s.shape)))                  # fascia del bordo (ombra del bordo smerlato): fuori
    d = cv2.medianBlur(s, 31).astype(np.int16) - s.astype(np.int16)
    weak = (d > 8).astype(np.uint8); strong = d > 20
    weak[:b] = 0; weak[-b:] = 0; weak[:, :b] = 0; weak[:, -b:] = 0
    if alpha is not None:
        a = cv2.resize(alpha, (s.shape[1], s.shape[0]), interpolation=cv2.INTER_NEAREST) if f < 1 else alpha
        e = max(7, int(0.05 * min(s.shape))) | 1
        weak &= cv2.erode((a >= 128).astype(np.uint8), np.ones((e, e), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(weak, 8)
    if n < 2: return None
    nstrong = np.bincount(lab[strong & (weak > 0)], minlength=n)
    S = max(s.shape)
    keep = [i for i in range(1, n) if st[i][4] >= 40 and nstrong[i] >= 8 and max(st[i][2], st[i][3]) >= 10
            and max(st[i][2], st[i][3]) <= 0.6 * S]
    if sum(st[i][4] for i in keep) < 150: return None
    x0 = min(st[i][0] for i in keep); y0 = min(st[i][1] for i in keep)
    x1 = max(st[i][0] + st[i][2] for i in keep); y1 = max(st[i][1] + st[i][3] for i in keep)
    px = 0.05 * s.shape[1] + 14; py = 0.05 * s.shape[0] + 14
    x0 = max(0, x0 - px); y0 = max(0, y0 - py); x1 = min(s.shape[1], x1 + px); y1 = min(s.shape[0], y1 + py)
    if (x1 - x0) * (y1 - y0) > 0.6 * s.shape[0] * s.shape[1]: return None
    return (int(x0 / f), int(y0 / f), min(W, int(x1 / f) + 1), min(H, int(y1 / f) + 1))


def _text_conf(j):
    """sicurezza media del modello sulle lettere che ha trascritto nel campo "text" (media del log-probabilita' dei
    gettoni con lettere o cifre). Leggere una scritta capovolta o di traverso = tirare a indovinare = numero basso.
    -> float (0 = sicurissimo, -1 = molto incerto) oppure None se il server non da' le probabilita'."""
    try:
        lp = ((j.get('choices') or [{}])[0].get('logprobs') or {}).get('content') or []
        toks = [(str(t.get('token') or ''), float(t.get('logprob'))) for t in lp if t.get('logprob') is not None]
    except Exception:
        return None
    if not toks: return None
    pos, S = [], ''
    for t, l in toks: pos.append(len(S)); S += t
    m = re.search(r'"text"\s*:\s*"', S)
    if not m: return None
    e = m.end()
    while e < len(S) and not (S[e] == '"' and S[e - 1] != '\\'): e += 1
    sel = [l for (t, l), p in zip(toks, pos) if m.end() <= p < e and re.search(r'[0-9A-Za-zÀ-ÿ]', t)]
    if len(sel) < 3: return None
    return sum(sel) / len(sel)


def _score(d):
    """quanto e' 'leggibile' una trascrizione: lettere in parole vere, meno i [?] e le parole senza vocali"""
    if not d or not d.get('text'): return 0.0
    t = d['text']
    unk = t.count('[?]')
    words = re.findall(r"[A-Za-zÀ-ÿ']{3,}", t)
    good = sum(len(w) for w in words if re.search(r'[aeiouàèéìòùAEIOU]', w) and not re.search(r'(.)\1\1', w))
    return good - 8 * unk + 2 * len(re.findall(r'\d', t)) ** 0.5


PIX_MAX = 2.2e6        # pixel al modello: ~2150 gettoni d'immagine (32x32 px l'uno), sotto il tetto di 2304 del server


def _prep(bgr, alpha, side, look=0, up=1.0):
    """look: come viene preparata l'immagine. 0 = solita (un po' di contrasto). I nuovi tentativi (tasto AI sulla scheda)
    la guardano in un altro modo: 1 = piu' contrasto e piu' nitida (matita e inchiostro sbiaditi), 2 = cosi' com'e'.
    up: quanto si puo' ingrandire (ritaglio sulla scritta: lettere piu' grandi = piu' gettoni per lettera = meno
    parole 'indovinate'). Mai oltre side di lato lungo ne' oltre PIX_MAX pixel."""
    im = bgr.copy()
    if alpha is not None: im[alpha < 128] = 255
    if im.ndim == 2: im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    h, w = im.shape[:2]
    s = min(up, side / max(h, w), (PIX_MAX / float(h * w)) ** 0.5)
    if s < 1: im = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    elif s > 1.05: im = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    if look != 2:
        lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB)
        lab[..., 0] = cv2.createCLAHE(2.6 if look == 1 else 1.5, (8, 8)).apply(lab[..., 0])   # matita sbiadita: un po' di contrasto, colori intatti
        im = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    if look == 1:
        im = cv2.addWeighted(im, 1.6, cv2.GaussianBlur(im, (0, 0), 1.2), -0.6, 0)
    ok, buf = cv2.imencode('.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return base64.b64encode(buf.tobytes()).decode()


def _clean_text(t):
    """il modello a volte va in loop (righe ripetute, decine di a-capo): tengo una riga ripetuta al massimo 2 volte"""
    t = t.replace('\\n', '\n')
    out, count = [], {}
    for line in t.split('\n'):
        line = line.strip()
        if not line:
            if out and out[-1] != '': out.append('')
            continue
        count[line] = count.get(line, 0) + 1
        if count[line] <= 2: out.append(line)
    while out and out[-1] == '': out.pop()
    return '\n'.join(out)[:1500]


def _parse(txt):
    txt = re.sub(r'<think>.*?</think>', '', txt, flags=re.S).strip()
    txt = re.sub(r'^```(?:json)?\s*|\s*```$', '', txt.strip(), flags=re.S).strip()
    m = re.search(r'\{.*\}', txt, flags=re.S)
    d = None
    if m:
        for cand in (m.group(0), m.group(0).replace('\n', '\\n')):
            try: d = json.loads(cand); break
            except Exception: pass
    if d is None:
        # JSON tagliato o rotto: recupero almeno il campo "text" (fino alla prima virgoletta non scappata)
        mt = re.search(r'"text"\s*:\s*"((?:[^"\\]|\\.)*)', txt, flags=re.S)
        if mt:
            raw = mt.group(1)
            try: raw = json.loads('"' + raw + '"')
            except Exception: raw = raw.replace('\\n', '\n')
            d = {'text': raw}
        elif txt and not txt.startswith('{'):
            d = {'text': txt}
        else:
            return None
    if not isinstance(d, dict): return None
    out = {'text': _clean_text(str(d.get('text') or '')), 'lang': str(d.get('lang') or '')[:5], 'handwritten': bool(d.get('handwritten')),
           'studio': str(d.get('studio') or '').strip()[:120]}
    for k in ('dates', 'places', 'names'):
        v = d.get(k) or []
        if isinstance(v, str): v = [v]
        out[k] = list(dict.fromkeys(str(x).strip() for x in v if str(x).strip()))[:8]
    # righe fatte solo di [?] (illeggibile) non dicono niente: via. Il [?] dentro una riga leggibile resta.
    out['text'] = '\n'.join(l for l in out['text'].split('\n') if re.sub(r'\[\?\]|[\s.,;:\-]', '', l)).strip()
    # ancoraggio al testo: luoghi, nomi, date e studio valgono SOLO se compaiono davvero nella trascrizione.
    # (su un retro vuoto il modello a volte "inventa" citta' plausibili: testo vuoto ma places pieni)
    def norm(x): return re.sub(r'[^a-z0-9]', '', x.lower())
    T = norm(out['text'])
    def grounded(x):
        k = norm(x)
        if len(k) < 2 or not T: return False
        if k in T: return True
        toks = [norm(t) for t in re.split(r'[\s,./\-]+', x) if len(norm(t)) >= 3]
        return bool(toks) and all(t in T for t in toks)
    for k in ('dates', 'places', 'names'):
        out[k] = [x for x in out[k] if grounded(x)]
    if out['studio'] and not grounded(out['studio']): out['studio'] = ''
    return out


def _xml_to_text(x):
    """Chandra risponde in HTML/XML (righe, paragrafi, zone): lo riduco a testo semplice, una riga per riga."""
    import html
    x = re.sub(r'<\?xml[^>]*>|<!--.*?-->', '', x, flags=re.S)
    x = re.sub(r'<img\b[^>]*>', ' ', x)                 # Chandra descrive le immagini nell'alt: non e' testo scritto
    x = re.sub(r'</?(?:Line|line|TextLine|l|br|p|div|li|h[1-6]|tr|Paragraph|paragraph|Zone|zone|region|Region|Header|Footer|Note|note|Page|page)\b[^>]*>', '\n', x)
    x = re.sub(r'<[^>]+>', ' ', x)
    x = html.unescape(x)
    lines = [re.sub(r'[ \t]+', ' ', l).strip() for l in x.split('\n')]
    return '\n'.join(l for l in lines if l)


def _ask_chandra(img, a, side):
    b64 = _prep(np.ascontiguousarray(img), None if a is None else np.ascontiguousarray(a), side)
    body = {'messages': [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
                                                       {'type': 'text', 'text': CHANDRA_PROMPT}]}],
            'max_tokens': 1200, 'temperature': 0.0, 'repeat_penalty': 1.05}
    with _LOCK:
        try:
            st, j = _http('/v1/chat/completions', body, timeout=600)
        except Exception as e:
            _log(f'lettura fallita: {e}')
            return None
    raw = ((j.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
    raw = re.sub(r'<div[^>]*data-label="(?:Image|Figure|Blank-Page)"[^>]*>.*?</div>', '', raw, flags=re.S)
    text = _clean_text(_xml_to_text(raw))
    if not re.sub(r'[\W_]', '', text): text = ''
    try:
        import ocr as _ocr
        dates = _ocr._dates(text.split('\n'))
    except Exception:
        dates = []
    return {'text': text, 'lang': '', 'handwritten': None, 'studio': '', 'dates': dates, 'places': [], 'names': []}


def _ocr_dict(text, lang='', **kw):
    """la risposta di un lettore solo-OCR nella forma delle altre (le date si cercano nel testo con le regole dell'OCR)"""
    text = _clean_text(text)
    if not re.sub(r'[\W_]', '', text): text = ''
    try:
        import ocr as _ocr
        dates = _ocr._dates(text.split('\n'))
    except Exception:
        dates = []
    return dict({'text': text, 'lang': str(lang or '')[:5], 'handwritten': None, 'studio': '', 'dates': dates, 'places': [], 'names': []}, **kw)


def _ita_canvas(img, a, look=0):
    """ITA-OCR e' stato addestrato su pagine messe su una tela 960x1248: il retro (o il ritaglio sulla scritta) va li',
    intero, senza deformarlo, su fondo bianco. Una scritta piu' larga che alta sta in alto, come su un foglio."""
    im = np.ascontiguousarray(img).copy()
    if a is not None: im[np.ascontiguousarray(a) < 128] = 255
    if im.ndim == 2: im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    if look != 2:
        lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB)
        lab[..., 0] = cv2.createCLAHE(2.6 if look == 1 else 1.5, (8, 8)).apply(lab[..., 0])
        im = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    W, H = ITA_CANVAS; h, w = im.shape[:2]
    s = min(W / w, H / h)
    r = cv2.resize(im, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    c = np.full((H, W, 3), 255, np.uint8)
    x = (W - r.shape[1]) // 2; y = 0 if r.shape[0] < H * 0.8 else (H - r.shape[0]) // 2
    c[y:y + r.shape[0], x:x + r.shape[1]] = r
    ok, buf = cv2.imencode('.png', c)
    return base64.b64encode(buf.tobytes()).decode()


def _ask_ita(img, a, retry=0):
    """ITA-OCR: prima lettura senza casualita'; se non finisce da sola (il modello a volte non si ferma: lo dice la sua
    scheda) si riprova con le due penalita' che la scheda indica (frequenza 0,35 + presenza 0,20). Tetto 600 gettoni."""
    look, _dt = _retry_look(retry)
    b64 = _ita_canvas(img, a, look)
    msg = [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + b64}},
                                        {'type': 'text', 'text': ITA_PROMPT}]}]
    base = {'messages': msg, 'max_tokens': 600, 'temperature': 0.0, 'top_k': 1, 'repeat_penalty': 1.0,
            'stop': ['<|endoftext|>', '<|user|>', '<|observation|>']}
    best = None
    for step, extra in enumerate(({}, {'frequency_penalty': 0.35, 'presence_penalty': 0.20})):
        j = _chat(dict(base, **extra), 600, 'lettura fallita (ITA-OCR)')
        if j is None: break
        ch = (j.get('choices') or [{}])[0]
        raw = (ch.get('message') or {}).get('content') or ''
        raw = re.sub(r'^\s*Text Recognition:\s*', '', raw).strip()
        best = raw if (best is None or ch.get('finish_reason') != 'length') else best
        if ch.get('finish_reason') != 'length': break
        _log('ITA-OCR non si e\' fermato da solo' + (': riprovo con le penalita\'' if step == 0 else ': tengo la lettura tagliata'))
    if best is None: return None
    return _ocr_dict(best, 'it')


def _ask_olm(img, a, side, retry=0, up=1.0):
    """olmOCR 2: il suo prompt, immagine a 1288 di lato lungo. Risponde in markdown con un'intestazione (lingua, verso
    giusto o no, tabella, disegno): l'intestazione dice lingua e verso, il resto e' la trascrizione."""
    look, dt = _retry_look(retry)
    b64 = _prep(np.ascontiguousarray(img), None if a is None else np.ascontiguousarray(a), side, look, up)
    body = {'messages': [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
                                                       {'type': 'text', 'text': OLM_PROMPT}]}],
            'max_tokens': 1200, 'temperature': 0.1 + dt, 'repeat_penalty': 1.0}
    if retry: body['seed'] = int(time.time() * 1000) % 2147483647
    j = _chat(body, 600, 'lettura fallita (olmOCR)')
    if j is None: return None
    raw = ((j.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
    raw = re.sub(r'^```(?:markdown|yaml)?\s*|\s*```$', '', raw.strip()).strip()
    head = {}; body_txt = raw
    m = re.match(r'^---\s*\n(.*?)\n---\s*\n?(.*)$', raw, flags=re.S)
    if m:
        body_txt = m.group(2)
        for ln in m.group(1).split('\n'):
            k, _, v = ln.partition(':')
            if k.strip(): head[k.strip()] = v.strip()
    body_txt = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' ', body_txt)          # le figure: non sono testo scritto
    text = _xml_to_text(body_txt) if re.search(r'</?(?:table|tr|td|th|br|p)\b', body_txt) else body_txt
    text = re.sub(r'^\s{0,3}#{1,6}\s*', '', text, flags=re.M)             # titoli markdown -> righe normali
    text = re.sub(r'(\*\*|__)(.+?)\1', r'\2', text)
    lang = head.get('primary_language', '')
    d = _ocr_dict(text, '' if lang.lower() in ('null', 'none', '') else lang)
    if 'is_rotation_valid' in head: d['upright'] = head['is_rotation_valid'].strip().lower() == 'true'
    return d


def _plain_ocr(j):
    raw = ((j.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
    raw = re.sub(r'^```(?:markdown|text)?\s*|\s*```$', '', raw.strip()).strip()
    raw = re.sub(r'<[^>]{1,40}>', ' ', raw)                               # segni di formato del modello
    raw = re.sub(r'^\s{0,3}#{1,6}\s*', '', raw, flags=re.M)
    return re.sub(r'[ \t]+', ' ', raw).strip()


def _ask_deu(img, a, side, retry=0, up=1.0):
    """(4.10) German HW (LightOnOCR-3): solo l'immagine, nessun testo; temperatura 0, penalita' 1,1 sugli ultimi 20"""
    look, dt = _retry_look(retry)
    b64 = _prep(np.ascontiguousarray(img), None if a is None else np.ascontiguousarray(a), side, look, up)
    body = {'messages': [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}}]}],
            'max_tokens': 700, 'temperature': 0.0 + dt, 'repeat_penalty': 1.1, 'repeat_last_n': 20}
    j = _chat(body, 600, 'lettura fallita (German HW)')
    return None if j is None else _ocr_dict(_plain_ocr(j), 'de')


def _ask_pad(img, a, side, retry=0, up=1.0):
    """(4.10) PaddleOCR-VL: immagine + "OCR:", temperatura 0"""
    look, dt = _retry_look(retry)
    b64 = _prep(np.ascontiguousarray(img), None if a is None else np.ascontiguousarray(a), side, look, up)
    body = {'messages': [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
                                                       {'type': 'text', 'text': 'OCR:'}]}],
            'max_tokens': 700, 'temperature': 0.0 + dt, 'repeat_penalty': 1.05}
    j = _chat(body, 600, 'lettura fallita (PaddleOCR-VL)')
    if j is None: return None
    t = _plain_ocr(j)
    return _ocr_dict(t, guess_lang(t)[0])


def _retry_look(retry):
    """tentativo n (0 = il primo, automatico) -> (come preparare l'immagine, temperatura in piu').
    Ogni nuovo tentativo e' davvero diverso dal precedente: altra preparazione dell'immagine, un po' piu' di liberta'."""
    if not retry: return 0, 0.0
    return (1, 2, 0)[(retry - 1) % 3], min(0.2, 0.05 + 0.05 * retry)


# Campionamento da trascrizione (3.42). Prima: repeat_penalty 1.12 + presence_penalty 1.0 sugli ultimi 64 gettoni =
# il modello veniva SPINTO a non riscrivere lettere e cifre appena scritte (27.7.70, 1911, doppie, la data copiata in
# "dates"...) e a cambiare parola. Ora niente penalita' sui singoli gettoni; contro i giri a vuoto c'e' DRY, che punisce
# solo i pezzi lunghi ripetuti (piu' di 8 gettoni: una riga intera ricopiata), non una data o un nome ripetuti.
SAMPLE_BACK = {'temperature': 0.1, 'top_p': 0.9, 'top_k': 20, 'min_p': 0.0, 'repeat_penalty': 1.0, 'presence_penalty': 0.0,
               'dry_multiplier': 0.8, 'dry_base': 1.75, 'dry_allowed_length': 8, 'dry_penalty_last_n': 4096}


def _ask(img, a, side, retry=0, up=1.0):
    lv = _cur()
    if lv == 'chandra': return _ask_chandra(img, a, side)
    if lv in ('ita', 'auto'): return _ask_ita(img, a, retry)
    if lv == 'olm': return _ask_olm(img, a, side, retry, up)
    if lv == 'deu': return _ask_deu(img, a, side, retry, up)
    if lv == 'pad': return _ask_pad(img, a, side, retry, up)
    look, dt = _retry_look(retry)
    b64 = _prep(np.ascontiguousarray(img), None if a is None else np.ascontiguousarray(a), side, look, up)
    body = dict(SAMPLE_BACK, messages=[{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
                                                                   {'type': 'text', 'text': PROMPT}]}],
                max_tokens=900, logprobs=True, chat_template_kwargs={'enable_thinking': False})
    body['temperature'] = SAMPLE_BACK['temperature'] + dt
    if retry: body['seed'] = int(time.time() * 1000) % 2147483647
    j = _chat(body, 600, 'lettura fallita')
    if j is None: return None
    txt = ((j.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
    d = _parse(txt)
    if d is not None:
        c = _text_conf(j)
        if c is not None: d['conf'] = round(c, 3)
        m = re.search(r'"upright"\s*:\s*(true|false)', txt)
        if m: d['upright'] = m.group(1) == 'true'
    return d


def _pick(cands):
    """quale lettura tenere tra i versi provati. cands: [(k, d, punteggio)], il primo e' il verso suggerito (OCR o dritto).
    Prima decideva solo il punteggio (lettere in parole 'vere'): una frase inventata e scorrevole letta su un retro
    capovolto ("Ciao ciao 1941 / Baci bacio tuo" al posto di "Cabiaglio / Agosto 1941") batteva la lettura giusta di
    un nome di paese. Ora decide la sicurezza del modello sulle lettere; il punteggio serve solo se il server non la da'."""
    ok = [c for c in cands if c[1] is not None]
    if not ok: return None
    txt = [c for c in ok if c[1].get('text')]
    if len(txt) <= 1: return txt[0] if txt else ok[0]
    first = txt[0]
    if all(c[1].get('conf') is not None for c in txt):
        def val(c):
            v = c[1]['conf'] + (0.06 if c is first else 0.0)
            if c[1].get('upright') is False: v -= 0.25                 # il modello stesso dice che e' capovolta / di traverso
            v -= 0.04 * (c[1].get('text') or '').count('[?]')
            return v + 0.0015 * min(c[2], 80)                          # a pari sicurezza vince chi ha letto di piu'
        return max(txt, key=val)
    # senza probabilita': un altro verso vince solo se legge MOLTO di piu' del primo
    best = first
    for c in txt[1:]:
        if c[1].get('upright') is False and best[1].get('upright') is not False: continue
        if c[2] > 1.3 * max(best[2], 0) + 6 or (best[1].get('upright') is False and c[1].get('upright') is not False): best = c
    return best


def read(bgr, alpha=None, rot=0, retry=0):
    """-> dict(text, lang, handwritten, dates, places, names, studio, model, secs, rot) oppure None.
    Prova il retro dritto e capovolto nella direzione delle righe scritte (o tutte e 4 se non si capisce)
    e tiene la lettura migliore: il modello legge male il corsivo di traverso."""
    if not ready(): return None
    side = SIDE.get(_cur(), 1280)
    t0 = time.time()
    bgr0, alpha0 = bgr, alpha
    dirn, _ = line_dir(bgr, alpha)
    fam = [0, 2] if dirn == 'h' else [1, 3] if dirn == 'v' else [0, 1, 3, 2]
    if rot in fam: fam.remove(rot); fam.insert(0, rot)        # prima l'orientamento suggerito dall'OCR
    # zoom sulla scritta: se occupa solo una parte del retro, il modello vede il ritaglio ingrandito (fino a 2x).
    # Il terzo tentativo del tasto AI (look 2) guarda invece il retro intero, cosi' com'e'.
    box = ink_box(bgr, alpha) if _retry_look(retry)[0] != 2 else None
    if box:
        x0, y0, x1, y1 = box
        bgr = bgr[y0:y1, x0:x1]; alpha = alpha[y0:y1, x0:x1] if alpha is not None else None
    up = 2.0 if box else 1.0
    cands = []
    for i, k in enumerate(fam):
        img = np.rot90(bgr, k) if k else bgr
        a = np.rot90(alpha, k) if (k and alpha is not None) else alpha
        d = _ask(img, a, side, retry, up)
        cands.append((k, d, _score(d)))
        # niente scritte dritto: inutile capovolgere. Lettura pulita, lunga e sicura: basta cosi'.
        if i == 0 and dirn and d is not None and not d.get('text') and not retry: break
        b = _pick(cands)
        if i >= 1 and b and b[2] > 40 and '[?]' not in (b[1].get('text') or '') and (b[1].get('conf') or 0) > -0.15: break
    b = _pick(cands)
    if b is None: return None
    best_k, best = b[0], b[1]
    if box: best['box'] = list(box)
    secs = time.time() - t0
    STATE['read'] += 1
    STATE['avg_secs'] = round(secs if STATE['avg_secs'] is None else STATE['avg_secs'] * 0.8 + secs * 0.2, 1)
    best['model'] = _want(STATE['level'])[1] if STATE['level'] in MODELS else STATE['model']
    best['secs'] = round(secs, 1); best['v'] = VERSION; best['rot'] = best_k
    if retry: best['try'] = retry
    # (4.8) OCR per lingua: ITA-OCR ha letto un'altra lingua? Quel retro lo rilegge olmOCR (multilingua)
    if STATE['level'] == 'auto' and not getattr(_OVR, 'lv', None):
        lg, sure = guess_lang(best.get('text'))
        if lg and lg != 'it' and sure >= 0.5:
            to = AUTO_ROUTE.get(lg, 'olm')
            _log(f'lingua {lg}: rileggo con {MODELS[to][1]}')
            _OVR.lv = to
            try:
                b2 = read(bgr0, alpha0, rot, retry)
            finally:
                _OVR.lv = None
            if b2 and (b2.get('text') or '').strip():
                b2['lang'] = guess_lang(b2['text'])[0] or lg; b2['ita'] = best.get('text', '')
                return b2
        if lg and not best.get('lang'): best['lang'] = lg
    return best


# (4.8) che lingua e' una trascrizione: parole frequenti e lettere tipiche (nessun modello)
_LW = {
    'it': 'il lo la le gli di del della dei delle da dal dalla in nel nella con per su e ed che non un una al alla ai sono è ricordo caro cara '
          'cari mio mia tuo tua anni anno gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre '
          'fotografia foto mamma papà nonna nonno zia zio figlio figlia bacio baci saluti affettuosi tanti auguri sposi matrimonio prima '
          'comunione dopo come anche questa questo sua suo ciao abbiamo sposato nostra nostro quella quello',
    'de': 'der die das den dem des und ist ein eine einer mit von zu zum zur im auf für bei aus nach sich nicht ich du wir ihr mein meine '
          'meinem lieber liebe herzliche grüße gruß gruss erinnerung andenken jahre januar februar märz juni juli oktober dezember tante '
          'onkel oma opa mutter vater schwester bruder hochzeit jetzt bin ganz auch hier guten mich strasse straße',
    'en': 'the of and to is was with for on at from my your his her our love dear best wishes memory taken year years january february '
          'march june july october december mother father sister brother wedding christmas here after view general',
    'fr': 'le les du des et est une avec pour dans sur aux à mon ma mes ton ta tes son sa ses souvenir affectueux amitiés bons baisers '
          'cher chère janvier février mars avril juin juillet août septembre octobre novembre décembre maman mariage',
    'es': 'el los las y es una para por mis tu tus sus recuerdo querido querida abrazo besos enero febrero marzo abril mayo junio julio '
          'agosto septiembre octubre noviembre diciembre mamá papá boda',
    'cs': 'je na ve se ze do od ke pro po za mé moje můj milá milý vzpomínka památka leden únor březen duben květen červen červenec '
          'srpen září říjen listopad prosinec maminka tatínek babička dědeček svatba',
}
_LWS = {k: set(v.split()) for k, v in _LW.items()}
_LCH = {'de': 'äöüß', 'cs': 'čřšžěůťďň', 'fr': 'çêëîïôûœ', 'es': 'ñ¿¡', 'it': 'òù'}


def guess_lang(text):
    """-> (codice ISO, sicurezza 0..1) oppure ('', 0) quando le parole sono troppo poche per dirlo (nomi, date, numeri)"""
    t = (text or '').lower()
    words = re.findall(r"[a-zà-ÿčřšžěůťďňœ]+", t)
    if len(words) < 3: return '', 0.0
    sc = {k: float(sum(1 for w in words if w in st)) for k, st in _LWS.items()}
    for k, ch in _LCH.items(): sc[k] += 0.5 * sum(t.count(c) for c in ch)
    best = sorted(sc.items(), key=lambda kv: -kv[1])
    if best[0][1] < 2: return '', 0.0
    return best[0][0], round((best[0][1] - best[1][1]) / best[0][1], 2)


def classify_side(bgr, max_wait=12):
    """FRONTE o RETRO? Per i casi incerti del riconoscimento automatico. -> 'front' | 'back' | None"""
    if not ready() or bgr is None or bgr.size == 0: return None
    if STATE['level'] in OCR_ONLY: return None             # modello solo-OCR: decidono le regole
    b64 = _prep(np.ascontiguousarray(bgr), None, 640)
    q = ("This is a low-resolution scan of one object lying on a scanner. Is it the FRONT of a photograph or the BACK?\n"
         "FRONT: there is an actual photographic picture on it (a portrait, people, a place, objects), even if it is faded, dark, "
         "overexposed or small, and even if the card mount around or below the picture carries the photographer's name.\n"
         "BACK: there is NO photographic picture: plain or stained paper or card, or only handwriting, stamps, printed postcard "
         "lines, a paper brand, or a photographer's studio advertisement (ornate printed lettering, studio name and address, "
         "coats of arms, medals, floral decorations).\n"
         "Answer with one word: front or back.")
    body = {'messages': [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
                                                       {'type': 'text', 'text': q}]}],
            'max_tokens': 4, 'temperature': 0.0, 'chat_template_kwargs': {'enable_thinking': False}}
    # l'anteprima non aspetta un modello che dorme: wake() parte quando comincia l'anteprima (server.py), qui si
    # aspetta ancora qualche secondo al massimo; se non e' pronto decidono le misure, come senza modello
    if not awake():
        wake()
        if not wait_awake(max_wait): return None
    j = _chat(body, 60, 'fronte/retro')
    if j is None: return None
    a = (((j.get('choices') or [{}])[0].get('message') or {}).get('content') or '').strip().lower()
    return 'back' if 'back' in a else 'front' if 'front' in a else None


def test_image(path):
    """prova su un file (per DIAGNOSI e per chi vuole vedere cosa legge)"""
    im = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None: return None
    a = None
    if im.ndim == 3 and im.shape[2] == 4: a = im[..., 3]; im = im[..., :3]
    return read(im, a)


# ----------------------------------------------------------------------------- fronti: luoghi, epoca, scena
FRONT_PROMPT = (
    "This is the FRONT of an old photograph or picture postcard from a family archive (mostly Italy, 1880-1990; sometimes "
    "elsewhere in Europe or in the former Italian colonies). Catalogue it for the archive. Look at the whole picture first, then "
    "zoom into every part of it: captions and signs, shop signs and posters, number plates, buildings and mountains in the "
    "background, vehicles, clothes, faces. First collect the visible clues, then conclude: the JSON keys are in that order.\n"
    "WHERE, in this order:\n"
    "1. WRITTEN: a place name written anywhere on the picture (printed postcard caption, sign, shop sign, station name, boat name, "
    "street name, handwriting on the front): copy it exactly, basis \"written\".\n"
    "2. RECOGNISED: a specific place you really recognise from what is visible: a monument, church, tower, bridge, square, castle, "
    "harbour, seafront, skyline, a well-known mountain profile, lake or island (e.g. Duomo di Milano, Colosseo, Torre di Pisa, "
    "Piazza San Marco, Ponte Vecchio, Vesuvio, Cervino, Tre Cime di Lavaredo, Isola Bella). basis \"landmark\", and say in "
    "\"landmark\" exactly WHAT you recognised. confidence 90-100 only if unmistakable, 60-89 if likely; below 60 do not list it.\n"
    "3. AREA: when you cannot name the town but the picture really shows which part of the world it is, give the wider area. "
    "Useful clues: the shape of the mountains (Dolomite towers and pale rock walls, Alpine glaciers, rounded Apennine hills), "
    "the coast (Ligurian cliffs with tall coloured houses, sandy Adriatic beaches with rows of umbrellas, volcanic or rocky "
    "southern coasts), prealpine lakes with villas and palms, the Venetian lagoon, the Po plain with poplars and rice fields, "
    "vegetation (olive trees, vineyards, umbrella pines, cypresses, palms, chestnut woods, larches), building style (stone "
    "mountain chalets, porticoes, farmhouses, whitewashed southern houses, trulli), the language of signs, old Italian number "
    "plates with the province letters (MI, TO, GE, FI, NA...). Put the area in \"area\" (e.g. Dolomiti, Alpi, Riviera ligure, "
    "Laguna veneta, lago prealpino, Pianura padana, Appennino, Italia meridionale, Africa orientale) and the reason in "
    "\"area_clues\". Otherwise \"\".\n"
    "Never invent a town for a generic street, garden, beach, room or courtyard. A painted backdrop in a photographer's studio is "
    "NOT a real place.\n"
    "WHEN: a date written on the picture if any; otherwise estimate the period from clothes, hairstyles, hats, uniforms, cars, "
    "buildings and from the print itself (card mount with the studio name, sepia or toned print, white deckled border, colour "
    "print), as a range of years: 10-20 years wide when the clues are good, never wider than 30.\n"
    "PEOPLE: describe who is in the picture WITHOUT naming or identifying anyone. For each clearly visible person estimate the "
    "APPARENT AGE from what you see: face (wrinkles, skin, baby fat), hair (grey or white hair, baldness), body proportions "
    "and height compared with the others, posture, clothes typical of an age (school smock, first-communion dress, military "
    "uniform of a young conscript). Give a range: about 10 years wide for adults (e.g. 30-40), 2-4 years for children "
    "(e.g. 6-9), 0-2 for babies; wider only if the face is too small or blurred. In group photos list the most visible people "
    "first (at most 12) and count everybody in \"people\".\n"
    "Answer ONLY with a JSON object with these keys, in this order:\n"
    "\"written_text\": all text readable ON THE PICTURE, exactly as written, lines separated by \\n (\"\" if none),\n"
    "\"place_clues\": short Italian list of what in the picture tells where it is (\"\" if nothing),\n"
    "\"places\": list of objects {\"name\": place name, \"basis\": \"written\" | \"landmark\", \"landmark\": what you recognised (\"\" if written), "
    "\"confidence\": 0-100}; empty list if you cannot tell,\n"
    "\"area\": wider area or \"\", \"area_clues\": short Italian reason or \"\",\n"
    "\"dates\": dates or years written on the picture (as written),\n"
    "\"era_clues\": short Italian list of the clues for the period, \"era_from\": first likely year (number) or null, "
    "\"era_to\": last likely year (number) or null,\n"
    "\"people\": number of people visible (0 if none),\n"
    "\"persons\": list (most visible first, at most 12) of objects {\"pos\": where in the picture, in Italian (sinistra, centro, "
    "destra, in piedi dietro, seduta davanti, in braccio...), \"who\": one of uomo, donna, ragazzo, ragazza, bambino, bambina, "
    "neonato, neonata, \"age_clues\": very short Italian reason, \"age\": apparent age range like \"30-40\"}; [] if nobody,\n"
    "\"people_desc\": one Italian sentence, at most 30 words: what the people wear (which uniform if recognisable, wedding "
    "dress, first-communion dress, work clothes, swimsuit, traditional costume), pose and expression, and what they seem to be "
    "to each other (couple, family, school class, soldiers, friends) (\"\" if none),\n"
    "\"photo_type\": one of: ritratto in studio, ritratto, foto di gruppo, istantanea, paesaggio, veduta di citta', cartolina, "
    "fototessera, cerimonia, altro,\n"
    "\"setting\": the kind of place in Italian, 1-3 words (mare, porto, lago, montagna, citta', piazza, chiesa, campagna, interno, "
    "studio fotografico, giardino, strada...),\n"
    "\"occasion\": in Italian, 1-3 words, only if evident (matrimonio, prima comunione, battesimo, servizio militare, vacanza al "
    "mare, gita in montagna, scuola, lavoro, festa, carnevale, sport...), else \"\",\n"
    "\"scene\": one or two short sentences IN ITALIAN saying concretely who / what / where / doing what "
    "(e.g. \"Due donne e un bambino in posa sul molo di un porto, alle spalle barche a vela\"),\n"
    "\"keywords\": up to 10 Italian keywords (objects, activities, vehicles, clothes, landscape).\n"
    "Do not invent: when unsure, leave the field empty. Output the JSON object only."
)

SAMPLE_FRONT = {'temperature': 0.15, 'top_p': 0.9, 'top_k': 20, 'min_p': 0.0, 'repeat_penalty': 1.0, 'presence_penalty': 0.0,
                'dry_multiplier': 0.8, 'dry_base': 1.75, 'dry_allowed_length': 6, 'dry_penalty_last_n': 4096}
FRONT_SIDE = (1664, 1856)      # lato lungo dato al modello (normale, nuovi tentativi): volti e cartelli piu' grandi


def _loads_loose(txt):
    """JSON del modello -> dict. Se la risposta e' stata troncata (finiti i token) tengo i campi arrivati interi."""
    i = txt.find('{')
    if i < 0: return None
    body = txt[i:]
    j = body.rfind('}')
    for cand in ((body[:j + 1], body[:j + 1].replace('\n', '\\n')) if j > 0 else ()):
        try:
            d = json.loads(cand)
            if isinstance(d, dict): return d
        except Exception:
            pass
    cuts = [m.start() for m in re.finditer(r',\s*"', body)]
    for c in reversed(cuts[-40:]):
        for cand in (body[:c] + '}', body[:c].replace('\n', '\\n') + '}'):
            try:
                d = json.loads(cand)
                if isinstance(d, dict): return d
            except Exception:
                pass
    return None


def _num(x):
    try:
        v = int(round(float(x)))
        return v if 1840 <= v <= 2010 else None
    except Exception:
        return None


WHO = ('uomo', 'donna', 'ragazzo', 'ragazza', 'bambino', 'bambina', 'neonato', 'neonata')


def _persons(v):
    """lista delle persone del modello -> [{pos, who, age: [da, a], why}] pulita: eta' come intervallo di numeri,
    larghezza ragionevole (mai piu' di 20 anni; un bambino non ha 'tra 5 e 30 anni'), chi e' coerente con l'eta'."""
    out = []
    if not isinstance(v, list): return out
    for p in v[:12]:
        if not isinstance(p, dict): continue
        who = re.sub(r'\s+', ' ', str(p.get('who') or '')).strip().lower()
        who = next((w for w in WHO if who.startswith(w)), who[:12])
        nums = [int(x) for x in re.findall(r'\d{1,3}', str(p.get('age') or ''))][:2]
        if not nums: continue
        a, b = (nums[0], nums[1]) if len(nums) == 2 else (nums[0], nums[0])
        if a > b: a, b = b, a
        if not (0 <= a <= 100 and 0 <= b <= 105): continue
        if b - a > 20: continue                                 # 'tra 10 e 60': non e' una stima
        if len(nums) == 1:                                      # 'circa 30' -> un intervallo onesto intorno
            w = 1 if a < 3 else 2 if a < 14 else 5
            a, b = max(0, a - w), a + w
        if who in ('neonato', 'neonata') and a > 3: who = 'bambino' if who == 'neonato' else 'bambina'
        if who in ('uomo', 'donna') and b < 14: who = 'bambino' if who == 'uomo' else 'bambina'
        out.append({'pos': re.sub(r'\s+', ' ', str(p.get('pos') or '')).strip()[:30], 'who': who, 'age': [a, b],
                    'why': re.sub(r'\s+', ' ', str(p.get('age_clues') or '')).strip()[:80]})
    return out


WHO_EN = {'uomo': 'man', 'donna': 'woman', 'ragazzo': 'boy', 'ragazza': 'girl', 'bambino': 'little boy', 'bambina': 'little girl',
          'neonato': 'baby boy', 'neonata': 'baby girl'}


def ages_text(persons, people=0):
    """'woman 30-40 years (sinistra), man 35-45 years' (+ 'and 8 more people' nelle foto di gruppo). (5.02) Le parole di SCN in
    inglese (finiscono nei metadati e nel catalogo); 'who' resta in italiano nei dati, la posizione e' testo del modello.
    Stesso testo di core.ages_text, che lo rifa' anche per le letture vecchie."""
    if not persons: return ''
    def one(p):
        a, b = p['age']
        e = 'a few months' if b == 0 else (f'{a}-{b} years' if a != b else ('1 year' if a == 1 else f'{a} years'))
        return f"{WHO_EN.get(p['who'] or '', p['who']) or 'person'} {e}" + (f" ({p['pos']})" if p.get('pos') else '')
    t = ', '.join(one(p) for p in persons)
    rest = (people or 0) - len(persons)
    if rest == 1: t += ' and 1 more person'
    elif rest > 1: t += f' and {rest} more people'
    return t


def _parse_front(txt):
    txt = re.sub(r'<think>.*?</think>', '', txt or '', flags=re.S).strip()
    txt = re.sub(r'^```(?:json)?\s*|\s*```$', '', txt.strip(), flags=re.S).strip()
    d = _loads_loose(txt)
    if not isinstance(d, dict): return None
    def s(k, n=200):
        v = d.get(k)
        return re.sub(r'\s+', ' ', str(v if isinstance(v, (str, int, float)) and v is not None else '')).strip()[:n]
    out = {'scene': s('scene', 320), 'setting': s('setting', 40).lower(),
           'written': _clean_text(str(d.get('written_text') or ''))[:600], 'era_clues': s('era_clues', 160),
           'kind': s('photo_type', 30).lower(), 'occasion': s('occasion', 40).lower(), 'people_desc': s('people_desc', 260),
           'area': s('area', 50), 'area_clues': s('area_clues', 160)}
    pc = d.get('place_clues')
    if isinstance(pc, list): pc = ', '.join(str(x) for x in pc)
    out['place_clues'] = re.sub(r'\s+', ' ', str(pc or '')).strip()[:200]
    ec = d.get('era_clues')
    if isinstance(ec, list): out['era_clues'] = ', '.join(str(x) for x in ec)[:160]
    if out['occasion'] in ('none', 'nessuna', 'null', 'n/a', '-'): out['occasion'] = ''
    if out['area'].lower() in ('none', 'null', 'n/a', '-', 'italia', 'italy', 'europa', 'europe', 'sconosciuta', 'sconosciuto'):
        out['area'] = ''
    if not out['area']: out['area_clues'] = ''
    elif not out['area_clues']: out['area_clues'] = out['place_clues'][:160]
    def norm(x): return re.sub(r'[^a-z0-9]', '', str(x).lower())
    W = norm(out['written'])
    places = []
    for p in (d.get('places') or [])[:6]:
        if isinstance(p, str): p = {'name': p, 'basis': 'landmark', 'confidence': 50}
        if not isinstance(p, dict): continue
        name = re.sub(r'\s+', ' ', str(p.get('name') or '')).strip()[:60]
        if len(norm(name)) < 3: continue
        basis = str(p.get('basis') or '').lower()
        try: conf = int(float(p.get('confidence') or 0))
        except Exception: conf = 0
        lm = re.sub(r'\s+', ' ', str(p.get('landmark') or '')).strip()[:80]
        if basis == 'written':
            # "scritto" vale solo se e' davvero nel testo letto sulla foto (ancoraggio, come per i retro)
            toks = [norm(t) for t in re.split(r'[\s,./\-]+', name) if len(norm(t)) >= 3]
            if W and (norm(name) in W or (toks and all(t in W for t in toks))):
                places.append({'name': name, 'how': 'scritto', 'conf': max(conf, 90)}); continue
            basis = 'landmark'
        if basis == 'landmark' and lm and conf >= 60:
            places.append({'name': name, 'how': 'riconosciuto', 'what': lm, 'conf': conf})
    out['places'] = places
    dates = [str(x).strip() for x in (d.get('dates') or []) if str(x).strip()]
    out['dates'] = [x for x in dates if norm(x) and norm(x) in W][:4]   # solo date davvero scritte sulla foto
    a, b = _num(d.get('era_from')), _num(d.get('era_to'))
    if a and b and a <= b and b - a <= 30: out['era'] = [a, b]
    elif a and not b: out['era'] = [a, a + 10]
    else: out['era'] = None
    try: out['people'] = max(0, min(200, int(float(d.get('people') or 0))))
    except Exception: out['people'] = 0
    out['persons'] = _persons(d.get('persons'))
    if out['persons'] and out['people'] < len(out['persons']): out['people'] = len(out['persons'])
    out['ages'] = ages_text(out['persons'], out['people'])
    kw = d.get('keywords') or []
    if isinstance(kw, str): kw = re.split(r'[,;]', kw)
    out['keywords'] = list(dict.fromkeys(re.sub(r'\s+', ' ', str(k)).strip().lower()[:30] for k in kw if str(k).strip()))[:10]
    if not out['people']: out['people_desc'] = ''
    return out


def describe_front(bgr, alpha=None, back_places=(), retry=0):
    """FRONTE -> dict(scene, setting, written, places[{name, how: scritto|riconosciuto, what, conf}], dates, era[a,b],
    era_clues, people, keywords, back_match, model, v, secs) oppure None. Solo con Qwen (Chandra trascrive soltanto).
    back_places: luoghi scritti sul retro. Il modello sceglie quale (se uno) e' compatibile con quello che si VEDE
    (mare -> Rapallo, non Torino della tipografia): la scelta deve essere uno di quei nomi, altrimenti niente."""
    if not ready() or STATE['level'] in OCR_ONLY or bgr is None: return None
    t0 = time.time()
    look, dt = _retry_look(retry)
    b64 = _prep(np.ascontiguousarray(bgr), None if alpha is None else np.ascontiguousarray(alpha), FRONT_SIDE[1 if retry else 0], look, 1.3)
    prompt = FRONT_PROMPT
    bp = [str(x) for x in back_places if str(x).strip()][:8]
    if bp:
        prompt += ("\nThe back of this photo mentions these places: " + ', '.join(bp) + ". Some may be the photographer's or "
                   "printer's town, the sender's address or the destination. Add the key \"back_match\": the ONE of these names that "
                   "fits what you SEE in the picture (sea, mountains, a known building...), or \"\" if none fits or you cannot tell. "
                   "Do not choose just because it is the only one. These names are only for \"back_match\": \"places\", \"area\" and "
                   "\"area_clues\" must come from the picture alone.")
    body = dict(SAMPLE_FRONT, messages=[{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
                                                                    {'type': 'text', 'text': prompt}]}],
                max_tokens=1600, chat_template_kwargs={'enable_thinking': False})
    body['temperature'] = SAMPLE_FRONT['temperature'] + dt
    if retry: body['seed'] = int(time.time() * 1000) % 2147483647
    j = _chat(body, 600, 'descrizione fronte fallita')
    if j is None: return None
    raw = ((j.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
    d = _parse_front(raw)
    if d is None:
        _log('descrizione fronte: risposta non leggibile: ' + raw[:200].replace('\n', ' ')); return None
    d['back_match'] = ''
    if bp:
        m = re.search(r'"back_match"\s*:\s*"([^"]*)"', raw)
        cand = (m.group(1) if m else '').strip()
        def nz(x): return re.sub(r'[^a-z0-9]', '', x.lower())
        hit = [x for x in bp if cand and (nz(x) == nz(cand) or (len(nz(cand)) >= 4 and nz(cand) in nz(x)))]
        d['back_match'] = hit[0] if hit else ''
    d['hint'] = sorted(bp)
    try:
        import ocr as _ocr
        d['dates'] = list(dict.fromkeys(d['dates'] + _ocr._dates(d['written'].split('\n'))))[:4] if d['written'] else d['dates']
    except Exception:
        pass
    d['model'] = STATE['model']; d['v'] = FRONT_VERSION; d['secs'] = round(time.time() - t0, 1)
    return d
