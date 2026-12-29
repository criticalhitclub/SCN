"""SCN - (5.33) IL TAGLIO DI AUTO GIA' FATTO NON SI RIFA'. Un tipo scelto a mano si confronta con AUTO: provando piu' tipi sulla stessa
foto AUTO si fa una volta sola, e ogni taglio resta identico (pixel, alfa, angolo) a quello fatto da capo. Solo immagini disegnate."""
import os, sys, hashlib
from dove import PROG as HERE; sys.path.insert(0, HERE); sys.dont_write_bytecode = True
import numpy as np, cv2, engine
KO = []
def ok(t, v):
    print(('ok   ' if v else 'NO   ') + t)
    if not v: KO.append(t)

def foto(seme):
    r = np.random.default_rng(seme); im = np.full((900, 1100, 3), 244, np.uint8)
    f = cv2.resize(r.integers(20, 200, (12, 16, 3), np.uint8), (800, 600), interpolation=cv2.INTER_CUBIC)
    im[150:750, 150:950] = f; M = cv2.getRotationMatrix2D((550, 450), 1.3 + seme, 1)
    return cv2.warpAffine(im, M, (1100, 900), borderValue=(244, 244, 244))

def firma(x, lc): return hashlib.sha256(x[0].tobytes() + x[1].tobytes() + repr((x[0].shape, float(x[2]), lc.get('tipo'))).encode()).hexdigest()
def via(): engine._AUTO1[:] = [None, None]

conta = [0]; vero = engine._taglio
def spia(img, dpi, prior=None, bg_lab=None, contrast=None, tipo=None):
    conta[0] += tipo is None; return vero(img, dpi, prior, bg_lab, contrast, tipo)
engine._taglio = spia
P = ((550.0, 450.0), (800.0, 600.0), 0.0); TIPI = ('forma', 'poligono', 'cartoncino', 'dentellata'); I = foto(0)
def fai(img, t, dpi=300.0):
    r = engine.straighten_and_cut(img, dpi, P, None, None, tipo=t); return firma(r, engine.LAST_CUT)
capo = {}; quanti = 0
for t in TIPI: via(); conta[0] = 0; capo[t] = fai(I, t); quanti += conta[0]
via(); conta[0] = 0; fila = {t: fai(I, t) for t in TIPI}
ok('ogni taglio e\' identico a quello fatto da capo', fila == capo)
ok(f'AUTO fatto una volta sola in fila ({quanti} volte da capo, {conta[0]} ora)', quanti > 1 and conta[0] == 1)
n = conta[0]; fai(foto(1), 'poligono'); ok('un\'altra foto: AUTO si rifa\'', conta[0] == n + 1)
fai(foto(1), 'poligono', 301.0); ok('altri dpi: AUTO si rifa\'', conta[0] == n + 2)
via(); s = engine.SENS; fai(I, 'poligono'); n = conta[0]; engine.SENS = s * 1.5; fai(I, 'poligono'); engine.SENS = s; ok('altra sensibilita\': AUTO si rifa\'', conta[0] == n + 1)
engine.MEMO_OK = True; via(); n = conta[0]
a = engine.cut_engine(I, 300.0, P, None, None, {'tipo': 'auto'}); b = engine.cut_engine(I, 300.0, P, None, None, {'tipo': 'poligono'})
ok('laboratorio: AUTO e poi un tipo, AUTO una volta sola', conta[0] == n + 1); ok('laboratorio: stesso taglio', firma(b[:3], b[3]) == capo['poligono'])
engine._taglio = vero
print('TUTTO BENE' if not KO else 'ERRORI: %s' % KO); sys.exit(bool(KO))
