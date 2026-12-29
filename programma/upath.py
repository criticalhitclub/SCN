"""SCN - file di immagini e modelli anche quando la cartella ha lettere accentate (4.17).

Su Windows OpenCV apre i file con il nome in UTF-8 e una cartella come C:\\Users\\José\\... non la trova:
cv2.imread da' None, cv2.imwrite non scrive e i rilevatori di volti non partono. Qui gli stessi comandi passano
dalla memoria (numpy legge e scrive il file, OpenCV lavora sui byte). Con un percorso normale si usa il comando
di sempre, quindi il risultato e' identico."""
import os
import numpy as np
import cv2

_PLAIN = os.name != 'nt'


def _ok(p):
    return _PLAIN or str(p).isascii()


def imread(path, flags=cv2.IMREAD_COLOR):
    if _ok(path): return cv2.imread(path, flags)
    try:
        buf = np.fromfile(path, dtype=np.uint8)
    except (OSError, ValueError):
        return None
    return cv2.imdecode(buf, flags) if buf.size else None


def imwrite(path, img, params=()):
    if _ok(path): return cv2.imwrite(path, img, list(params))
    ok, buf = cv2.imencode(os.path.splitext(path)[1] or '.png', img, list(params))
    if ok: buf.tofile(path)
    return bool(ok)


def face_detector(path, size=(320, 320), score=0.6, nms=0.3, top_k=5000):
    if _ok(path): return cv2.FaceDetectorYN.create(path, '', size, score, nms, top_k)
    return cv2.FaceDetectorYN.create('onnx', np.fromfile(path, dtype=np.uint8), np.zeros(0, np.uint8), size, score, nms, top_k)


def face_recognizer(path):
    if _ok(path): return cv2.FaceRecognizerSF.create(path, '')
    return cv2.FaceRecognizerSF.create('onnx', np.fromfile(path, dtype=np.uint8), np.zeros(0, np.uint8))


# ---------------------------------------------------------------- (5.33) SCRIVERE UNA FOTO SENZA MAI LASCIARLA A META'
# Si scrive accanto, con un nome che nessun altro sta usando, si aspetta che i dati siano sul disco e poi si prende il posto del
# file di prima in un colpo solo. Se SCN o il PC si spegne a meta' resta la foto di prima; se due lavori toccano la stessa foto
# insieme vince l'ultimo, intero (prima i due si mescolavano e la foto restava troncata).
import itertools, threading, time
_N = itertools.count()


def accanto(path):
    """il nome provvisorio, unico. Finisce per .tmp: nessun elenco di foto lo prende per una foto"""
    return f'{path}.{os.getpid():x}_{threading.get_ident() & 0xffffff:x}_{next(_N):x}.tmp'


def al_posto(tmp, path):
    """tmp prende il posto di path. Su Windows un file aperto da un altro (una miniatura, l'antivirus) si libera in un attimo: si riprova"""
    try:
        with open(tmp, 'rb+') as fh: os.fsync(fh.fileno())
    except OSError: pass
    for i in range(40):
        try: os.replace(tmp, path); return
        except PermissionError:
            if i == 39: raise
            time.sleep(.05)


def scrivi(path, fa):
    """fa = i byte, oppure una funzione che scrive il file col nome che riceve"""
    tmp = accanto(path)
    try:
        if callable(fa): fa(tmp)
        else:
            with open(tmp, 'wb') as fh: fh.write(fa)
        al_posto(tmp, path)
    except BaseException:
        try: os.remove(tmp)
        except OSError: pass
        raise


def leggi_dati(path):
    """un file di dati (json) che si sta per RISCRIVERE: nomi, etichette, preset. Un file che non si riesce a leggere non e' un file vuoto:
    scriverci sopra cancellerebbe tutto quello che c'era. Occupato da un altro programma: si riprova, poi errore e non si scrive niente.
    Rovinato: prima se ne mette da parte una copia (.damaged). Non c'e' ancora: {}"""
    import json, shutil
    for i in range(40):
        try:
            with open(path, encoding='utf-8') as fh: d = json.load(fh)
            if isinstance(d, dict): return d
            break
        except FileNotFoundError: return {}
        except ValueError: break
        except OSError:
            if i == 39: raise
            time.sleep(.05)
    shutil.copy2(path, f'{path}.{time.strftime("%Y%m%d_%H%M%S")}.damaged'); return {}


def scrivi_dati(path, d, **k):
    import json
    scrivi(path, json.dumps(d, ensure_ascii=False, indent=0, **k).encode('utf-8'))


def pulisci(cartella):
    """all'avvio: i provvisori lasciati da uno spegnimento"""
    import re
    n = 0
    try: ee = [e.path for e in os.scandir(cartella) if e.is_file() and re.search(r'\.[0-9a-f]+_[0-9a-f]+_[0-9a-f]+\.tmp$', e.name)]
    except OSError: return 0
    for f in ee:
        try: os.remove(f); n += 1
        except OSError: pass
    return n
