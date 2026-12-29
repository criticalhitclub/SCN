"""SCN - PROVA DEI FILE CON PIU' PAGINE (5.32) (strumento di sviluppo, non serve per usare il programma).

File finti fatti qui, in una cartella provvisoria: l'archivio di chi lo lancia non si tocca. Dimostra che un TIFF a piu' pagine
non sovrascrive mai un originale gia' messo via ne' una pagina in attesa, che ogni pagina tiene i suoi dpi, che guardare la
cartella non sposta niente, che se qualcosa va storto resta tutto com'era, e che un PDF con '/Length 123 0 R' si legge tutto.

  python strumenti/prova_arrivo.py        esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, hashlib, threading, queue
from dove import PROG as ROOT   # (5.34)
TMP = tempfile.mkdtemp(prefix='scn_arrivo_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np
from PIL import Image
import core, pdfout
KO = []; IN, FATTE = core.DIR_ARRIVO, core.DIR_ARRIVO_FATTE


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


elenco = lambda d: sorted(f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f)))


def vuota():
    for d in (IN, FATTE):
        for f in elenco(d): os.remove(os.path.join(d, f))


def tiff(nome, toni, dpi=None):
    p = os.path.join(IN, nome); P = [Image.fromarray(np.full((300, 260), t, np.uint8)) for t in toni]
    if dpi is None: P[0].save(p, save_all=True, append_images=P[1:], dpi=(300, 300)); return p
    from PIL import TiffImagePlugin
    with TiffImagePlugin.AppendingTiffWriter(p, True) as w:
        for im, d in zip(P, dpi): im.save(w, format='TIFF', dpi=(d, d)); w.newFrame()
    return p


sha = lambda p: hashlib.sha1(open(p, 'rb').read()).hexdigest()
tono = lambda p: int(np.asarray(Image.open(p).convert('L')).mean())

vuota(); a = tiff('scan.tif', (30, 90)); ha = sha(a); prima = core._split_pages(a)
ok('un file per pagina, ritorna la prima', os.path.basename(prima) == 'scan_pag01.tif' and elenco(IN) == ['scan_pag01.tif', 'scan_pag02.tif'], elenco(IN))
b = tiff('scan.tif', (150, 210)); hb = sha(b); core._split_pages(b)
ok('due file con lo stesso nome: restano tutti e due gli originali', sorted(sha(os.path.join(FATTE, f)) for f in elenco(FATTE)) == sorted((ha, hb)), elenco(FATTE))
ok('e tutte e quattro le pagine in attesa', sorted(tono(os.path.join(IN, f)) for f in elenco(IN)) == [30, 90, 150, 210], elenco(IN))

vuota(); core._split_pages(tiff('d.tif', (40, 200), (300, 600)))
ok('ogni pagina coi suoi dpi', [round(Image.open(os.path.join(IN, f)).info['dpi'][0]) for f in elenco(IN)] == [300, 600])

vuota(); p = tiff('g.tif', (10, 20, 30)); h = sha(p); fs = core.pending_arrivals()
ok('guardare la cartella non tocca niente', elenco(IN) == ['g.tif'] and not elenco(FATTE) and [os.path.basename(f) for f in fs] == ['g.tif'] and sha(p) == h)

vero = os.replace
def rotto(*a): raise PermissionError('file in uso')
os.replace = rotto
try: core._split_pages(p); errore = False
except RuntimeError as e: errore = 'g.tif' in str(e)
finally: os.replace = vero
ok('se il file e\' in uso: errore chiaro e tutto com\'era', errore and elenco(IN) == ['g.tif'] and not elenco(FATTE) and sha(p) == h, elenco(IN))

vuota(); p = tiff('una.tif', (77,)); h = sha(p); ok('una pagina sola: resta dov\'e\'', core._split_pages(p) is None and elenco(IN) == ['una.tif'] and sha(p) == h)
p = os.path.join(IN, 'rotto.tif'); open(p, 'wb').write(b'II*\0' + b'x' * 50); ok('un file illeggibile non si sposta', core._split_pages(p) is None and 'rotto.tif' in elenco(IN))
big = Image.fromarray(np.full((800, 800), 120, np.uint8)); p = os.path.join(IN, 'mini.tif'); big.save(p, save_all=True, append_images=[big.resize((80, 80))])
ok('la miniatura dentro il TIFF non e\' una pagina', core._split_pages(p) is None)

vuota(); P = [tiff(f's{i}.tif', (20 + i, 120 + i)) for i in range(6)]
T = [threading.Thread(target=core._split_pages, args=(q,)) for q in P]; [t.start() for t in T]; [t.join() for t in T]
ok('sei file insieme: dodici pagine, sei originali', len(elenco(IN)) == 12 and len(elenco(FATTE)) == 6)

# nel lavoro vero: do_import separa le pagine, lavora la prima e lascia le altre in fila
vuota(); core.FILM['supporto'] = 'stampe'; letti = []; vera = core.load_any
class Basta(Exception): pass
def finta(q): letti.append(os.path.basename(q)); raise Basta
class Finto:
    say = lambda s, *a, **k: None
    _looks_film = lambda s, *a, **k: False
core.load_any = finta
try: core.Worker.do_import(Finto(), path=tiff('vetro.tif', (60, 160)))
except Basta: pass
finally: core.load_any = vera
ok('do_import: parte dalla prima pagina, la seconda aspetta', letti == ['vetro_pag01.tif'] and 'vetro_pag02.tif' in elenco(IN) and elenco(FATTE) == ['vetro.tif'], letti)


class Rimando(pdfout.Writer):
    """come fanno altri programmi: la lunghezza dell'immagine sta in un oggetto a parte"""
    def _obj(self, i, body, stream=None):
        if stream is not None and b'/Subtype /Image' in body:
            n = self._new(); super()._obj(n, str(len(stream)).encode()); body = body.replace(b'/Length %d ' % len(stream), b'/Length %d 0 R ' % n)
        super()._obj(i, body, stream)


for cosa, C in (('PDF normale', pdfout.Writer), ('PDF con la lunghezza a parte', Rimando)):
    p = os.path.join(TMP, 'x.pdf'); w = C(p); [w.add(np.full((297, 210), t, np.uint8), 25.4) for t in (40, 120, 200)]; w.close()
    ok(cosa + ': tre pagine giuste', [round(float(i.mean())) for i, d in core.pdf_images(p)] == [40, 120, 200], [round(float(i.mean())) for i, d in core.pdf_images(p)])
print('TUTTO BENE' if not KO else 'NON VA: ' + '; '.join(KO)); os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True); sys.exit(1 if KO else 0)
