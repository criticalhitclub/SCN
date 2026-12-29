"""SCN - PROVA DEI FILE DI DATI (5.33): nomi, etichette e preset non si perdono se il file e' occupato o rovinato (strumento di sviluppo).

Foto finte in una cartella provvisoria. "Occupato" = quello che fa Windows quando un antivirus o un backup tiene aperto il file.

  python strumenti/prova_dati.py      esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, builtins
from dove import PROG as ROOT; TMP = tempfile.mkdtemp(prefix='scn_dati_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import core, iptc, ritocco
from PIL import Image
KO = []; VERA = builtins.open


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


class occupato:
    """le prime n letture di questo file falliscono"""
    def __init__(self, p, n): self.p, self.n = p, n
    def __enter__(self):
        def finta(p, *a, **k):
            if str(p) == self.p and self.n and (a[0] if a else k.get('mode', 'r'))[0] == 'r': self.n -= 1; raise PermissionError(13, 'in uso', p)
            return VERA(p, *a, **k)
        iptc._MEM['mt'] = None; builtins.open = finta
    def __exit__(self, *_): builtins.open = VERA; iptc._MEM['mt'] = None


os.makedirs(core.DIR_PRONTE, exist_ok=True)
for i in (1, 2, 3): Image.new('RGBA', (60, 40), (200, 30 * i, 9, 255)).save(os.path.join(core.DIR_PRONTE, f'CS_000{i}.png'), dpi=(300, 300))
CASI = {
    'etichette': (iptc._file(), lambda n: iptc.salva([f'CS_000{n}'], {}, ['mare']), lambda: len(iptc.leggi()['foto'])),
    'nomi': (core.NOMI_FILE, lambda n: core.nomi_set({f'CS_000{n}': f'foto {n}'}), lambda: len(core.nomi_load())),
    'preset': (ritocco._file(), lambda n: ritocco.salva(f'preset {n}', {'reg': {'espo': n}}), lambda: len(ritocco.leggi()['preset']))}
for cosa, (p, metti, quanti) in CASI.items():
    print(cosa.upper()); metti(1); metti(2)
    with occupato(p, 2): metti(3)
    ok('occupato un attimo: si aggiunge, non si riparte da zero', quanti() == 3, quanti())
    with VERA(p, 'rb') as fh: b = fh.read()
    with occupato(p, 10 ** 6):
        try: metti(1 if cosa == 'preset' else 3); da = 'nessun errore'
        except OSError: da = 'errore'
        except Exception as e: da = repr(e)
    with VERA(p, 'rb') as fh: ok('occupato a lungo: il file resta com\'era', fh.read() == b, da)
    with VERA(p, 'wb') as fh: fh.write(b[:-9])
    iptc._MEM['mt'] = None
    if cosa == 'etichette': iptc.salva(['CS_0001'], {}, ['zio'])
    else: metti(1)
    ok('rovinato: se ne tiene una copia', [VERA(x, 'rb').read() for x in glob.glob(p + '.*.damaged')] == [b[:-9]])

print('CESTINO')
import cestino
core.nomi_set({'CS_0001': 'uno', 'CS_0002': 'due'}); iptc.salva(['CS_0001'], {}, ['mare']); VR = os.replace
for cosa, p in (('etichette', iptc._file()), ('nomi', core.NOMI_FILE)):
    for volte in (1, 10 ** 6):
        n = [volte]
        def rr(a, b):
            if b == p and n[0]: n[0] -= 1; raise PermissionError(13, 'in uso', b)
            return VR(a, b)
        os.replace = rr
        try: r = cestino.cancella(['CS_0001'])
        except Exception as e: r = repr(e)
        os.replace = VR; cestino.rimetti(); iptc._MEM['mt'] = None
        ok(f'{cosa} occupate {"un attimo" if volte == 1 else "a lungo"}: la foto va e torna col suo nome e le sue etichette',
           r == (['CS_0001'], []) and core.nomi_load() == {'CS_0001': 'uno', 'CS_0002': 'due'} and 'mare' in iptc.leggi()['foto']['CS_0001']['keywords'], r)
print('UNA FOTO CHE E\' IL RETRO DI UN\'ALTRA')
import server, upath
D = core.DIR_PRONTE; colore = lambda: {f[:-4]: Image.open(os.path.join(D, f)).getpixel((1, 1))[0] for f in sorted(os.listdir(D)) if f.endswith('.png')}
VS, VRM = upath.scrivi, os.remove
def rotto_s(p, fa):
    if '_back' in p: raise PermissionError(13, 'in uso', p)
    return VS(p, fa)
def rotto_r(p, *a, **k):
    if 'no_front' in str(p) and os.path.dirname(p) == D: raise PermissionError(13, 'in uso', p)
    return VRM(p, *a, **k)
for cosa in ('scrittura', 'rimozione'):
    shutil.rmtree(D); os.makedirs(D)
    for i, n in enumerate(('CS_0001', 'CS_0001_back', 'CS_0002')): Image.new('RGBA', (60, 40), (50 * i, 30, 9, 255)).save(os.path.join(D, n + '.png'), dpi=(300, 300))
    c0 = colore(); upath.scrivi, os.remove = (rotto_s, VRM) if cosa == 'scrittura' else (VS, rotto_r)
    try: r = server.front_to_back('CS_0002', 'CS_0001', 0)
    except Exception as e: r = (repr(e), '')
    upath.scrivi, os.remove = VS, VRM
    ok(f'{cosa} non riuscita: tutto come prima, anche il retro che c\'era', colore() == c0 and r[0] is None, sorted(colore()))
r = server.front_to_back('CS_0002', 'CS_0001', 0); c = colore(); ok('riuscita: il retro nuovo e\' lei, quello di prima resta da abbinare', r[0] == 'CS_0001_back' and c['CS_0001_back'] == 100 and sorted(c.values()) == [0, 50, 100] and 'CS_0002' not in c, sorted(c))

os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True); print('\nTUTTO BENE' if not KO else f'\nNON VA: {KO}'); sys.exit(bool(KO))
