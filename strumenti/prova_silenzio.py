"""SCN - PROVA DEGLI ARRIVI SENZA RISULTATO (5.34) (strumento di sviluppo, non serve per usare il programma).

Vetri disegnati qui, in una cartella provvisoria. Un'anteprima (dallo scanner o da un file di inbox) che non diventa una foto lascia
una riga nel log col perche' e lo dice nella barra di stato; un file salvato di nuovo in inbox con lo stesso nome riparte.

  python strumenti/prova_silenzio.py      esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, threading, time
from dove import PROG as ROOT; TMP = tempfile.mkdtemp(prefix='scn_silenzio_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np
from PIL import Image
import core, engine, server
KO = []; H = server.HUB; IN = core.DIR_ARRIVO


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def leggi():
    try:
        with open(core.LOG, encoding='utf-8') as fh: return fh.read()
    except OSError: return ''


def vetro(foto=None, tono=238):
    im = np.clip(np.random.default_rng(1).normal(tono, 1.2, (1170, 850, 3)), 0, 255).astype(np.uint8)
    if foto:
        x, y, w, h = foto; g = np.add.outer(np.linspace(40, 200, h), np.linspace(0, 30, w)); im[y:y + h, x:x + w] = g[..., None] * (1, .8, .6)
    return im


def anteprima(img, source=None, boxes=None):
    """come do_preview / do_import: trova le foto e avvisa la finestra -> righe nuove del log"""
    found, bg, dark = engine.find_prints(img, core.PREVIEW_DPI); prima = len(leggi()); H.pending_scan = False; H.set_status('-')
    H.on_worker('preview', dict(img=img, boxes=[{'rect': r, 'on': True} for r, _ in found] if boxes is None else boxes, secs=0, auto=True,
                                dark=dark, bg=bg, **({'source': source, 'src_dpi': 100} if source else {})))
    return leggi()[prima:]


print('ANTEPRIME')
r = anteprima(vetro((150, 200, 500, 350))); ok('una foto sul vetro: parte da sola', H.pending_scan and 'auto lato' in r and 'senza foto' not in r)
macchia = vetro(); macchia[200:900, 250:600] = 0
tutto = [{'rect': ((425.0, 585.0), (848.0, 1168.0), 0.0), 'on': True}]
for cosa, img, src, box, perche, stato in (
        ('niente di riconoscibile, dallo scanner', vetro(), None, None, 'nessuna foto riconosciuta', 'I could not tell the photos apart'),
        ('niente di riconoscibile, da inbox', vetro(), os.path.join(IN, 'x.png'), None, 'nessuna foto riconosciuta', 'I could not tell the photos apart'),
        ('una macchia nera in mezzo al vetro', macchia, None, [], 'troppo nero', 'Odd preview'),
        ('un riquadro grande come il vetro', vetro(), None, tutto, 'grande quasi come il vetro', 'One box is almost')):
    r = anteprima(img, src, box)
    ok(cosa + ': il perche\' e\' nel log', 'anteprima senza foto' in r and perche in r and ('inbox' in r) == bool(src), r.strip()[21:] or 'NIENTE')
    ok(cosa + ': detto nella barra di stato, e non parte', H.status.startswith(stato) and H.status_kind == 'warn' and not H.pending_scan, H.status[:50])
prima = len(leggi()); H.progress = (1, 3); H.on_worker('cancelled', {}); r = leggi()[prima:]
ok('STOP: resta scritto quante foto erano finite', 'fermato' in r and '1 foto finite su 3' in r, r.strip()[21:] or 'NIENTE')

print('INBOX (stesso nome)')
presi = []; H.cmd_preview = lambda auto=False, path=None: presi.append(os.path.basename(path)); core.CFG.clear(); core.CFG['backend'] = 'cartella'
os.makedirs(IN, exist_ok=True); p = os.path.join(IN, 'scan.png'); salva = lambda im: Image.fromarray(im).save(p, dpi=(100, 100))
def aspetta(n, sec=12):
    t = time.time()
    while len(presi) < n and time.time() - t < sec: time.sleep(.2)
    return len(presi)
salva(vetro()); threading.Thread(target=server.arrivals_watcher, daemon=True).start()
ok('il file arriva e parte', aspetta(1) == 1); time.sleep(6.5); ok('se resta li\' uguale non riparte da solo', len(presi) == 1, len(presi))
salva(vetro((150, 200, 500, 350))); ok('salvato di nuovo con lo stesso nome: riparte', aspetta(2) == 2, len(presi)); time.sleep(6.5); ok('una volta sola', len(presi) == 2, len(presi))
print('TUTTO BENE' if not KO else 'NON VA: ' + '; '.join(KO)); os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True); sys.exit(1 if KO else 0)
