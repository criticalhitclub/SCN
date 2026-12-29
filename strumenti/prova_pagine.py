"""SCN - PROVA DEI FILE A PIU' PAGINE E DEL PDF (5.33) (strumento di sviluppo, non serve per usare il programma).

Le correzioni proposte da sickn33 (#6 - #10), provate con file finti nostri in una cartella provvisoria: niente scanner, niente archivio vero.

  python strumenti/prova_pagine.py [cartella di un'altra versione]        esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, queue, io
from dove import PROG   # (5.34)
ROOT = sys.argv[1] if len(sys.argv) > 1 else PROG; TMP = tempfile.mkdtemp(prefix='scn_pagine_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np, cv2
from PIL import Image, TiffImagePlugin
import core, documenti as D, pdfout
KO = []; core.open_path = lambda *a, **k: None; rng = np.random.default_rng(4)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)
def prova(cosa, f):
    try: r = f(); ok(cosa, *(r if isinstance(r, tuple) else (r,)))
    except Exception as e: ok(cosa, False, repr(e)[:200])


def pagina(w, h, tono): a = np.full((h, w), tono, np.uint8); cv2.putText(a, str(tono), (w // 8, h // 2), 0, w / 200, max(0, tono - 45), 3); return Image.fromarray(a)
def media(f): return int(round(float(np.median(core.load_any(f)[0]))))
def vuota():
    for d in (core.DIR_DROP, core.DIR_ARRIVO, core.DIR_ARRIVO_FATTE):
        for f in glob.glob(os.path.join(d, '*')):
            if os.path.isfile(f): os.remove(f)
def byte(im, piu=(), fmt='TIFF', **k): b = io.BytesIO(); im.save(b, fmt, save_all=True, append_images=list(piu), **k); return b.getvalue()

print('#6 IL BORDO DEL VETRO NEL RITAGLIO')
def bordo(a, dpi=200):
    H, W = int(11.7 * dpi), int(8.3 * dpi); s = np.full((H, W), 250, np.uint8)
    for y in range(int(H * .32), int(H * .62), int(dpi * .17)):
        for x in range(int(W * .27), int(W * .72), int(dpi * .11)): cv2.rectangle(s, (x, y), (x + int(dpi * .08), y + int(dpi * .06)), 40, -1)
    M = cv2.getRotationMatrix2D((W / 2, H / 2), a, 1); s = cv2.warpAffine(s, M, (W, H), borderValue=250)
    cv2.line(s, (int(W * .05), H - 4), (W // 2, H - 4), 80, 4); s = cv2.cvtColor(s, cv2.COLOR_GRAY2BGR)
    out, inf = D.clean_page(s, dpi, clean=False, holes=False, crop=True); at = (int(H * .30) + int(dpi * .4), int(W * .45) + int(dpi * .4)); return abs(out.shape[0] - at[0]) < dpi * .35 and abs(out.shape[1] - at[1]) < dpi * .35, f'{a} gradi: {out.shape[:2]}, attesi circa {at}'
for a in (-24, -12, 12, 24): prova(f'pagina storta di {a} gradi con un pezzo di bordo', lambda: bordo(a))
def al_bordo():                                             # testo che arriva a 3 mm dal bordo: non si taglia
    dpi = 200; H, W = 2340, 1660; s = np.full((H, W), 250, np.uint8); m = int(3 / 25.4 * dpi)
    for y in range(m, H // 2, 34): cv2.rectangle(s, (m, y), (W - m, y + 12), 40, -1)
    tinta = lambda i: float((250 - np.minimum(i, 250).astype(float)).sum()); r = cv2.cvtColor(D.rotate(s, 15), cv2.COLOR_GRAY2BGR); out, _ = D.clean_page(r, dpi, clean=False, holes=False, crop=True); k = tinta(D._gray(out)) / tinta(s); return abs(k - 1) < .03, f'inchiostro {k:.3f}'
prova('testo vicino al bordo del foglio: non si perde', al_bordo)

print('\n#7 IL PDF CON UNA PAGINA ROVINATA')
def documento():
    core.doc_new(); d = core.doc_dir() if not core.DOC.get('dir') else core.DOC['dir']; os.makedirs(d, exist_ok=True); core.DOC['pages'] = []
    for i, t in enumerate((90, 140, 190), 1): p = os.path.join(d, f'prova_{i}.png'); pagina(300, 420, t).save(p, dpi=(100, 100)); core.DOC['pages'].append(p)
    return list(core.DOC['pages'])
w = core.Worker(queue.Queue()); pdf = lambda: glob.glob(os.path.join(core.DIR_EXPORT, 'DOC_*'))
for come in ('rovinata', 'sparita'):
    def f():
        pp = documento(); buono = open(pp[1], 'rb').read(); open(pp[1], 'wb').write(b'x') if come == 'rovinata' else os.remove(pp[1])
        try: w.do_doc_pdf(text=False); return False, 'PDF fatto lo stesso'
        except RuntimeError as e: t = str(e)
        a = core.DOC['pages'] == pp and not pdf() and 'page 2' in t; open(pp[1], 'wb').write(buono); w.do_doc_pdf(text=False); q = pdf(); n = len(core.pdf_images(q[0])) if q else 0; [os.remove(x) for x in q]
        return a and n == 3 and not core.DOC['pages'], t[:90]
    prova(f'pagina 2 {come}: niente PDF, la lista resta, e dopo si riesce', f)
def salta(): p = os.path.join(TMP, 'x.png'); pagina(200, 200, 90).save(p); n, s = pdfout.write(os.path.join(TMP, 'x.pdf'), [p, 'non_c_e.png']); return n == 1 and len(s) == 1
prova('il PDF delle foto continua a dire quali ha saltato', salta)

print('\n#8 UN PDF DI SCN RIAPERTO IN SCN')
def giro(w_, h_, dpi, testo=False):
    p = os.path.join(TMP, 'g.pdf'); W = pdfout.Writer(p); a = np.full((h_, w_, 3), 240, np.uint8); cv2.circle(a, (w_ // 2, h_ // 2), min(w_, h_) // 3, (20, 20, 20), -1); W.add(a, dpi, lines=[('ciao', 0, 0, 1, .1)] if testo else None); W.close()
    (b, d), = core.pdf_images(p); return b.shape[:2] == (h_, w_) and abs(d - dpi) < 1.5, f'{w_}x{h_} a {dpi} -> {b.shape[1]}x{b.shape[0]} a {d:.0f}'
for x in ((600, 600, 300), (400, 900, 300), (900, 400, 300), (1240, 1754, 150), (700, 300, 100)): prova('misura e dpi', lambda: giro(*x))
prova('anche col testo cercabile', lambda: giro(700, 500, 200, True))

print('\n#9 PAGINE GRANDI E PICCOLE NELLO STESSO TIFF')
def dividi(im, piu, **k): vuota(); p = os.path.join(core.DIR_ARRIVO, 'm.tif'); os.makedirs(core.DIR_ARRIVO, exist_ok=True); open(p, 'wb').write(byte(im, piu, **k)); core._split_pages(p); return [media(f) for f in sorted(glob.glob(os.path.join(core.DIR_ARRIVO, '*pag*')))]
prova('una pagina piccola in mezzo resta', lambda: ((r := dividi(pagina(900, 1200, 60), [pagina(360, 480, 125), pagina(900, 1200, 200)])) == [60, 125, 200], r))
prova('una pagina minuscola ma diversa resta', lambda: ((r := dividi(pagina(900, 1200, 60), [pagina(90, 120, 125), pagina(900, 1200, 200)])) == [60, 125, 200], r))
g = pagina(900, 1200, 90); prova('la miniatura di una pagina non e\' una pagina', lambda: ((r := dividi(g, [g.resize((90, 120)), pagina(900, 1200, 200)])) == [90, 200], r)); prova('foto con la sua miniatura: resta un file solo', lambda: ((r := dividi(g, [g.resize((90, 120))])) == [], r))
def sedici():
    a = Image.fromarray((np.asarray(g).astype(np.uint16) * 257)); return dividi(a, [g.resize((90, 120)), Image.fromarray(np.full((1200, 900), 200 * 257, np.uint16))])
prova('pagine a 16 bit con una miniatura a 8 bit: nessuna pagina persa', lambda: (len(r := sedici()) >= 2, r))

print('\n#10 PIU\' PAGINE TRASCINATE IN OUTPUT')
def lascia(nome, b): vuota(); r = core.save_drop(nome, b); return r, [media(f) for f in r]
for nome, fmt in (('tre.tif', 'TIFF'), ('tre.gif', 'GIF')):
    b = byte(pagina(900, 1200, 60), [pagina(900, 1200, 125), pagina(900, 1200, 200)], fmt)
    def f(): r, t = lascia(nome, b); return len(t) == 3 and all(abs(x - y) <= 2 for x, y in zip(t, (60, 125, 200))) and set(r) <= set(core.pending_drops()) and any(open(x, 'rb').read() == b for x in glob.glob(os.path.join(core.DIR_ARRIVO_FATTE, '*'))) and not glob.glob(os.path.join(core.DIR_ARRIVO, '*.tif')), t
    prova(f'{nome}: tutte, in ordine, l\'originale messo via', f)
b1 = byte(pagina(500, 400, 80)); prova('una pagina sola: il file resta identico', lambda: (len(r := lascia('una.tif', b1)[0]) == 1 and open(r[0], 'rb').read() == b1))
shutil.rmtree(TMP, ignore_errors=True)
print('\n' + ('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + '; '.join(KO))); sys.exit(bool(KO))
