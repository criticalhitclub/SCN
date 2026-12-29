"""SCN - PROVA DEI LUT E DEI RULLINI (5.33) (strumento di sviluppo, non serve per usare il programma).

Foto e LUT finti fatti qui, in una cartella provvisoria: l'archivio di chi lo lancia non si tocca. Dimostra che ogni formato da' i colori
giusti, che un file rovinato o sbagliato viene rifiutato con un messaggio, che i grigi restano grigi, e che un LUT su tante foto si annulla.

  python strumenti/prova_lut.py        esce con 1 se una prova non passa"""
import sys, os, io, glob, shutil, tempfile, hashlib, time, zipfile
from dove import PROG as ROOT   # (5.34)
TMP = tempfile.mkdtemp(prefix='scn_lut_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
shutil.copytree(os.path.join(ROOT, 'rullini'), os.path.join(TMP, 'rullini'))
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np, cv2
from PIL import Image
import core, engine, film, ritocco, esperto, lut
KO = []; CUT = core.DIR_PRONTE; rng = np.random.default_rng(3)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def rifiuta(cosa, nome, b):
    try: r = lut.carica(nome, b); ok(cosa, False, r)
    except lut.NonLut as e: ok(cosa, True, str(e))
    except Exception as e: ok(cosa, False, repr(e))


# un colore "difficile" ma noto: si puo' confrontare con la formula, non con un altro programma
F = lambda x: np.stack([np.clip(x[..., 0] ** 1.2 * .9 + .05 * x[..., 1] + .03, 0, 1), np.clip(x[..., 1] ** .9 * .95 + .02, 0, 1), np.clip(.1 + .8 * x[..., 2] ** 1.1 - .04 * x[..., 0], 0, 1)], -1)
def griglia(n, f=F):                                                   # [b][g][r]
    g = np.linspace(0, 1, n); B, V, R = np.meshgrid(g, g, g, indexing='ij'); return f(np.stack([R, V, B], -1))
def cube(n, f=F, testa='', righe=None):
    v = griglia(n, f).reshape(-1, 3); return ('TITLE "prova"\n# commento\n' + testa + f'LUT_3D_SIZE {n}\n' + '\n'.join('%.7f %.7f %.7f' % tuple(x) for x in v[:righe]) + '\n').encode()
def hald(liv, bit, f=F):
    n = liv * liv; v = f(griglia(n, lambda x: x)).reshape(liv ** 3, liv ** 3, 3)[..., ::-1]; m = 2 ** bit - 1
    return cv2.imencode('.png', np.round(v * m).astype(np.uint16 if bit == 16 else np.uint8))[1].tobytes()
P = rng.integers(0, 65536, (300, 400, 3)).astype(np.uint16); PF = P[..., ::-1] / 65535.0
def errore(nome, f=F, img=P):
    r = lut.applica(img, nome)[..., ::-1] / 65535.0; return np.abs(r - f(img[..., ::-1] / 65535.0)).max() * 255
def prova(cosa, nome, b, lim, f=F):
    try: (n,), no = lut.carica(nome, b); e = errore(n, f); ok(cosa, e <= lim and no == 0, f'errore massimo {e:.2f} su 255')
    except Exception as x: ok(cosa, False, repr(x))


print('FORMATI')
prova('.cube 3D 33', 'a_33.cube', cube(33), 1.2)
prova('.cube 3D 17, righe Windows', 'b 17.cube', cube(17).replace(b'\n', b'\r\n'), 2.5)
prova('.cube 3D 65', 'c65.cube', cube(65), .6)
u = np.linspace(0, 1, 1024); G = lambda x: np.stack([x[..., 0] ** 1.3, x[..., 1] ** .8, x[..., 2] * .9], -1)
prova('.cube 1D', 'd1.cube', ('LUT_1D_SIZE 1024\n' + '\n'.join('%.7f %.7f %.7f' % (a ** 1.3, a ** .8, a * .9) for a in u)).encode(), 1.0, G)
v = griglia(33).reshape(-1, 3)
prova('.cube 1D + 3D insieme', 'e13.cube', ('LUT_1D_SIZE 1024\nLUT_3D_SIZE 33\n' + '\n'.join('%.7f %.7f %.7f' % ((a ** 2,) * 3) for a in u) + '\n' + '\n'.join('%.7f %.7f %.7f' % tuple(x) for x in v)).encode(), 2.0, lambda x: F(x ** 2))
prova('.cube con DOMAIN 0..2', 'f_dom.cube', ('DOMAIN_MIN 0 0 0\nDOMAIN_MAX 2 2 2\nLUT_3D_SIZE 33\n' + '\n'.join('%.7f %.7f %.7f' % tuple(x) for x in griglia(33, lambda x: F(np.clip(x, 0, .5) * 2)).reshape(-1, 3))).encode(), 5.0, lambda x: F(np.clip(x / 2, 0, .5) * 2))
def tdl(n, bit, nodi=True):
    q = np.round(np.transpose(griglia(n), (2, 1, 0, 3)).reshape(-1, 3) * (2 ** bit - 1)).astype(int); return ((' '.join(str(round(1023 * i / (n - 1))) for i in range(n)) + '\n' if nodi else '') + '\n'.join('%d %d %d' % tuple(x) for x in q)).encode()
prova('.3dl 33, 12 bit', 'g.3dl', tdl(33, 12), 1.3)
prova('.3dl 17, 10 bit, senza riga dei nodi', 'h.3dl', tdl(17, 10, False), 2.6)
prova('HaldCLUT livello 8, 16 bit', 'i.png', hald(8, 16), .7)
prova('HaldCLUT livello 6, 8 bit', 'l.png', hald(6, 8), 1.7)
z = io.BytesIO()
with zipfile.ZipFile(z, 'w') as q: q.writestr('pack/uno.cube', cube(9)); q.writestr('pack/due.cube', cube(9, G)); q.writestr('pack/leggimi.txt', 'ciao'); q.writestr('__MACOSX/._uno.cube', b'x'); q.writestr('pack/rotto.cube', cube(9, righe=50))
n, no = lut.carica('pacco.zip', z.getvalue()); ok('.zip con due LUT buoni, uno rotto e un testo', sorted(n) == ['due', 'uno'] and no == 1, f'{n}, {no} non leggibile')

print('\nFILE SBAGLIATI')
rifiuta('.cube tagliato a meta\'', 'x.cube', cube(17, righe=2000)); rifiuta('.cube con parole al posto dei numeri', 'x.cube', cube(5) + b'0.1 ciao 0.2\n')
rifiuta('.cube vuoto', 'x.cube', b''); rifiuta('.cube con nan', 'x.cube', cube(5, righe=124) + b'0.1 nan 0.2\n'); rifiuta('.cube enorme dichiarato', 'x.cube', b'LUT_3D_SIZE 100000\n0 0 0\n')
rifiuta('.3dl rotto', 'x.3dl', b'0 1 2\n1 2 3\n4 5 6\n'); rifiuta('una foto normale .png', 'foto.png', cv2.imencode('.png', rng.integers(0, 255, (512, 512, 3)).astype(np.uint8))[1].tobytes())
rifiuta('un .png che non e\' un\'immagine', 'x.png', b'ciao'); rifiuta('un preset di Lightroom', 'Moody.xmp', b'<x/>'); rifiuta('.zip rotto', 'x.zip', b'PK1234'); rifiuta('.zip senza LUT', 'x.zip', (lambda b: (zipfile.ZipFile(b, 'w').close(), b.getvalue())[1])(io.BytesIO()))
n1 = lut.carica('../../fuori.cube', cube(5))[0][0]; ok('un nome con un percorso resta dentro l\'archivio', n1 == 'fuori' and os.path.dirname(lut.dove(n1)) == lut.cartella() and lut.dove('../fuori') is None)

print('\nCOLORI')
lut.carica('neutro.cube', cube(33, lambda x: x)); d = np.abs(lut.applica(P, 'neutro').astype(int) - P).max(); ok('un LUT che non fa niente non cambia niente', d <= 2, f'{d} su 65535')
ok('quantita\' 0: la stessa foto', lut.applica(P, 'a 33', 0) is P)
m = lut.applica(P, 'a 33', 50).astype(float); t = (lut.applica(P, 'a 33').astype(float) + P) / 2; ok('quantita\' 50: a meta\' strada', np.abs(m - t).max() <= 2)
ok('un LUT che non esiste lascia la foto com\'e\'', lut.applica(P, 'mai visto') is P)
gr = np.repeat((np.arange(65536, dtype=np.uint16)).reshape(256, 256, 1), 3, 2); E = lut.elenco(); tutti = [x for q in E for x in q['nomi'] if q['gruppo'] != 'yours']
ok('66 rullini', len(tutti) == 66, len(tutti)); male = []
for x in next(q['nomi'] for q in E if q['gruppo'] == 'black and white'):
    r = lut.applica(P, x).astype(int); s = (r.max(2) - r.min(2)).max() / 257
    if s > 1.5: male.append((x, round(float(s), 1)))
ok('i bianco e nero sono senza colore', not male, male or '')
salti = [x for x in tutti if (np.diff(lut.applica(gr, x).reshape(-1, 3).astype(int).sum(1)) < -400).any()]; ok('nessun salto nelle sfumature di grigio', not salti, salti)
c = lut.applica(P, 'neutro', 100, 'adobe').astype(int); ok('archivio Adobe RGB: andata e ritorno', np.percentile(np.abs(c - lut.applica(P, 'neutro').astype(int)), 50) < 40)
t0 = time.time(); lut.applica(np.repeat(np.repeat(P, 10, 0), 8, 1), tutti[0]); ok('9,6 megapixel', True, f'{time.time() - t0:.2f} s')

print('\nNOMI E ELENCO')
a = lut.carica('a_33.cube', cube(33))[0][0]; b = lut.carica('a_33.cube', cube(33, G))[0][0]; ok('lo stesso LUT due volte non fa doppioni, uno diverso si\'', a == 'a 33' and b == 'a 33 2', (a, b))
k = lut.carica('kodak_portra_400.cube', cube(9))[0][0]; ok('un nome gia\' usato da un rullino', k.casefold() == 'kodak portra 400 2', k)
lut.togli('uno'); ok('tolto dall\'elenco, ma le foto che lo usano lo trovano', not lut.c_e('uno') and lut.dove('uno') and lut.applica(P, 'uno') is not P)

print('\nSULLE FOTO')
sha = lambda p: hashlib.sha1(open(p, 'rb').read()).hexdigest(); PP = lambda n: os.path.join(CUT, n + '.png')
def foto(n):
    os.makedirs(CUT, exist_ok=True); g = cv2.normalize(cv2.GaussianBlur(rng.integers(30, 220, (420, 600, 3)).astype(np.uint8), (0, 0), 25), None, 60, 190, cv2.NORM_MINMAX)
    engine.save_png(PP(n), g, np.full(g.shape[:2], 255, np.uint8), 300); engine.png_set_xmp(PP(n), engine.xmp_packet('', (), n, source='print', digitized='2026-12-24T10:00:00'))
def pix(n):
    with Image.open(PP(n)) as i: return np.asarray(i.convert('RGB')).astype(int)
def fine():
    for _ in range(1200):
        if not ritocco.stato()['lavora']: return
        time.sleep(.05)
N = [f'CS_000{i}' for i in range(1, 5)]
for x in N: foto(x)
prima = {x: sha(PP(x)) for x in N}; pp = {x: pix(x) for x in N}
ritocco.dai(N, 'lut:a 33'); fine(); e = max(np.abs(pix(x)[20:-20, 20:-20] - np.round(F(pp[x][20:-20, 20:-20] / 255.0) * 255)).max() for x in N); ok('un LUT come preset su quattro foto: i colori giusti', e <= 2, f'errore massimo {e:.0f}')
ritocco.annulla(); fine(); ok('ANNULLA: i file tornano identici, byte per byte', all(sha(PP(x)) == prima[x] for x in N))
r = core.rest_provini(N[0], {}, tutti[:3] + ['a 33', 'mai visto']); ok('le miniature con ogni LUT', all(str(r.get(x, '')).startswith('data:image') for x in tutti[:3] + ['a 33']), list(r)[-2:])
p = ritocco.sopra({'solo_lut': 'a 33'}, dict(core.rest_params(N[0]), tieni=[[5, 5]])); ok('il LUT finisce nelle regolazioni della foto', p['esperto']['lut']['nome'] == 'a 33' and p['tieni'] == [[5, 5]])
q = esperto.pulisci({'lut': {'nome': 'a 33', 'quanto': 900}}); ok('valori fuori misura rimessi a posto', q['lut'] is not None and q['lut']['quanto'] == 100, q['lut'])
T2 = lambda ultimo, titolo: (f'# {titolo}\nLUT_3D_SIZE 2\n' + ''.join(f'{r} {g} {b}\n' for b in (0, 1) for g in (0, 1) for r in (0, 1))).replace('1 1 1', ultimo)
def prova(nome, b):
    try: return lut.carica(nome, b)[0][0]
    except lut.NonLut as e: return f'NO: {e}'
rr = [prova(f'accento {len(t)}.cube', T2('1 1 1', t).encode('latin-1')) for t in ('Créé', 'Créée')]; ok('.cube con un accento nel commento (Windows)', not any(r.startswith('NO') for r in rr), rr)
ok('.cube in UTF-16', not prova('u16.cube', T2('1 1 1', 'x').encode('utf-16')).startswith('NO'))
import io as io_
try: import resource
except ImportError: resource = None                             # Windows
bomba = io_.BytesIO(); Image.new('L', (12000, 12000)).save(bomba, 'PNG'); m0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if resource else 0
r = prova('grande.png', bomba.getvalue()); ok('una foto enorme si rifiuta senza aprirla', r.startswith('NO') and (not resource or resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - m0 < 60 << 10), r)
lungo = 'a' * 75 + ' ' + 'b' * 4; r1, r2 = prova(lungo + '.cube', T2('1 1 1', 'x').encode()), prova(lungo + '.cube', T2('.5 .5 .5', 'x').encode()); ok('due LUT con lo stesso nome lungo: si trovano tutti e due', r1 != r2 and lut.dove(r1) and lut.dove(r2), r2[-6:])

shutil.rmtree(TMP, ignore_errors=True)
print('\n' + ('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + '; '.join(KO))); sys.exit(bool(KO))
