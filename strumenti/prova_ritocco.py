"""SCN - PROVA DEI PRESET DI RITOCCO (5.33) (strumento di sviluppo, non serve per usare il programma).

Foto finte fatte qui, in una cartella provvisoria: l'archivio di chi lo lancia non si tocca. Dimostra che un preset da' alla foto lo
stesso risultato della finestra EDIT, che le cose segnate a mano restano di quella foto, che l'originale non si tocca e che ANNULLA
riporta tutto com'era.

  python strumenti/prova_ritocco.py        esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, hashlib, time, threading
from dove import PROG as ROOT   # (5.34)
TMP = tempfile.mkdtemp(prefix='scn_ritocco_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np, cv2
from PIL import Image
import core, engine, film, ritocco
KO = []; CUT, PELL = core.DIR_PRONTE, core.DIR_PELLICOLA


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


rng = np.random.default_rng(5); sha = lambda p: hashlib.sha1(open(p, 'rb').read()).hexdigest(); P = lambda n: os.path.join(CUT, n + '.png')
def scena(h=420, w=600):
    g = cv2.GaussianBlur(rng.integers(30, 220, (h, w, 3)).astype(np.uint8), (0, 0), 25); g = cv2.normalize(g, None, 60, 190, cv2.NORM_MINMAX); return g
def foto(n):
    os.makedirs(CUT, exist_ok=True); g = scena(); engine.save_png(P(n), g, np.full(g.shape[:2], 255, np.uint8), 300)
    engine.png_set_xmp(P(n), engine.xmp_packet('', (), n, source='print', digitized='2026-12-23T10:00:00')); return P(n)
def pix(p):
    with Image.open(p) as i: return np.asarray(i.convert('RGB')).astype(int)
def attesa(t=90):
    t0 = time.time(); time.sleep(.05)
    while ritocco.stato()['lavora'] and time.time() - t0 < t: time.sleep(.05)


for n in ('CS_0001', 'CS_0002', 'CS_0003', 'CS_0004', 'CS_0005'): foto(n)
com_era = {n: sha(P(n)) for n in ('CS_0001', 'CS_0002', 'CS_0003', 'CS_0004', 'CS_0005')}
import esperto
liv = dict(esperto.base(), livelli={'m': [20, 1.3, 235, 0, 255], 'r': [0, 1, 255, 0, 255], 'g': [0, 1, 255, 0, 255], 'b': [0, 1, 240, 0, 255]}, occhi=[[10, 10, 4]], ai=50, film={'luce': 1})
mano = {'polvere': False, 'restauro': False, 'forza': 1.4, 'quanto': .7, 'tieni': [[5, 5]], 'aggiungi': [[9, 9, 3]], 'reg': {'espo': .4, 'temp': 20, 'sat': 999}, 'esperto': liv}
print('il preset')
n1 = ritocco.salva('  Album   anni 70 ', mano); p = ritocco.leggi()['preset'][n1]
ok('nome in ordine, valori dentro i limiti', n1 == 'Album anni 70' and p['reg']['sat'] == 100 and p['forza'] == 1.4 and p['quanto'] == .7)
ok('le cose di una foto sola non entrano', 'tieni' not in p and 'aggiungi' not in p and p['esperto']['occhi'] == [] and p['esperto']['ai'] == 0 and p['esperto']['film'] is None)
ok('stesso nome con altre maiuscole: si aggiorna', ritocco.salva('ALBUM anni 70', mano) == n1 and len(ritocco.leggi()['preset']) == 1)
for x in ('', '   '):
    try: ritocco.salva(x, mano); ok('senza nome si rifiuta', False)
    except ValueError: ok('senza nome si rifiuta', True)
ok('una regolazione rotta non fa danni', ritocco.niente(ritocco.pulisci({'reg': 'boh', 'forza': 'x'})) and ritocco.niente(ritocco.pulisci(None)))

print('su piu\' foto')
core.rest_apply('CS_0003', dict(core.rest_params('CS_0003', {}), aggiungi=[[30, 30, 2]], polvere=True, reg={'espo': -1})); prima3 = pix(P('CS_0003')); p3 = ritocco.mie('CS_0003')
fatte = []; ritocco.FATTA[0] = lambda n, r: fatte.append(n)
ok('partono tutte', ritocco.dai(['CS_0001', 'CS_0002', 'CS_0003', 'CS_0001', '../x'], n1) == 3); attesa(); st = ritocco.stato()
ok('fatte tutte, nell\'ordine', fatte == ['CS_0001', 'CS_0002', 'CS_0003'] and st['fatti'] == 3 and not st['errori'], st)
ok('cambiano quelle scelte e basta', all(sha(P(n)) != com_era[n] for n in ('CS_0001', 'CS_0002')) and sha(P('CS_0004')) == com_era['CS_0004'])
shutil.copy2(os.path.join(core.DIR_ORIG, 'CS_0001.png'), P('CS_0008')); core.rest_apply('CS_0008', dict(p, tieni=[], aggiungi=[]))
ok('lo stesso risultato della finestra EDIT', np.array_equal(pix(P('CS_0001')), pix(P('CS_0008'))))
ok('i puntini segnati a mano restano di quella foto', ritocco.mie('CS_0003')['aggiungi'] == p3['aggiungi'] and ritocco.mie('CS_0003')['reg']['temp'] == 20)
ok('l\'originale non si tocca', sha(os.path.join(core.DIR_ORIG, 'CS_0002.png')) == com_era['CS_0002'])
print('annulla')
ok('si puo\' annullare', ritocco.stato()['annulla'] == 3 and ritocco.annulla() == 3); attesa()
ok('tornano com\'erano, byte per byte', all(sha(P(n)) == com_era[n] for n in ('CS_0001', 'CS_0002')))
ok('una foto gia\' ritoccata torna al suo ritocco', np.abs(pix(P('CS_0003')) - prima3).max() <= 1 and ritocco.mie('CS_0003')['reg'].get('espo') == -1)
ok('una volta sola', ritocco.annulla() == 0)

print('nuove scansioni')
ok('spento: la foto nuova resta com\'e\'', not ritocco.nuova('CS_0005'))
try: ritocco.modello(True); ok('senza preset scelto non si accende', False)
except ValueError: ok('senza preset scelto non si accende', True)
ritocco.modello(True, n1); ok('acceso: la foto nuova lo riceve, un retro no', ritocco.nuova('CS_0005') and not ritocco.nuova('CS_0005_retro') and not ritocco.nuova('CS_0005_back')); attesa()
ok('ed e\' ritoccata', sha(P('CS_0005')) != com_era['CS_0005'] and ritocco.mie('CS_0005')['reg']['temp'] == 20)
occ = [True]; ritocco.OCCUPATO = lambda: occ[0]; foto('CS_0006'); h = sha(P('CS_0006')); ritocco.nuova('CS_0006'); time.sleep(1); ferma = sha(P('CS_0006')) == h
occ[0] = False; attesa(); ok('mentre lo scanner lavora aspetta, poi la fa', ferma and sha(P('CS_0006')) != h)
occ[0] = True; foto('CS_0007'); h = sha(P('CS_0007')); ritocco.nuova('CS_0007'); ritocco.chiudi(5); time.sleep(.8); ok('SCN si chiude prima di averla fatta: resta in coda', sha(P('CS_0007')) == h and len(ritocco.leggi()['coda']) == 1)
ritocco._CHIUSO[0] = False; ritocco._CODA.clear(); occ[0] = False; ok('e riprende al prossimo avvio', ritocco.riprendi() == 1); attesa(); ok('fatta', sha(P('CS_0007')) != h and not ritocco.leggi()['coda'])
ritocco.spegni(); m = ritocco.leggi()['modello']; ok('SCN riparte: spento, ma il preset resta pronto', not m['attivo'] and m['nome'] == n1)

print('pellicola')
os.makedirs(PELL, exist_ok=True); g = scena(160, 240); t = os.path.join(PELL, 'R0001_01'); film.write_tiff(t + '.tif', (g[..., ::-1].astype(np.uint16) * 257), 2400)
Image.fromarray(g[..., ::-1]).save(t + '.jpg', quality=95, dpi=(2400, 2400)); h = sha(t + '.tif'), sha(t + '.jpg')
ritocco.dai(['R0001_01'], n1); attesa(); ok('un fotogramma lo riceve, TIFF e JPG', sha(t + '.tif') != h[0] and sha(t + '.jpg') != h[1], ritocco.stato()['errori'])
ritocco.annulla(); attesa(); ok('e torna com\'era', (sha(t + '.tif'), sha(t + '.jpg')) == h)
ritocco.dai(['CS_0099'], n1); attesa(); ok('una foto che non c\'e\' non ferma niente', ritocco.stato()['errori'] == 1)
ritocco.modello(True, n1); ritocco.togli(n1); ok('tolto il preset in uso, le nuove scansioni tornano libere', ritocco.leggi()['modello'] == {'attivo': False, 'nome': ''} and not ritocco.leggi()['preset'])

# SCN si chiude quando la foto e' gia' uscita dalla coda ma non e' cominciata; e quando invece e' gia' cominciata
foto('CS_0051'); n3 = ritocco.salva('fine', {'reg': {'espo': 20}}); h = sha(P('CS_0051')); presa, libera = threading.Event(), threading.Event(); prima = ritocco.PRIMA[0]
ritocco.PRIMA[0] = lambda n: (presa.set(), libera.wait(20)); ritocco.dai(['CS_0051'], n3); presa.wait(20); ritocco.chiudi(5); libera.set(); time.sleep(1)
ok('presa e non cominciata: resta in coda', sha(P('CS_0051')) == h and [x[0] for x in ritocco.leggi()['coda']] == ['CS_0051'], ritocco.leggi()['coda'])
ritocco.PRIMA[0] = prima; ritocco._CHIUSO[0] = False; ritocco._PRESA[0] = None; ok('riprende una volta sola', ritocco.riprendi() == 1); attesa(); ok('fatta al prossimo avvio', sha(P('CS_0051')) != h and not ritocco.leggi()['coda'])
foto('CS_0052'); h = sha(P('CS_0052')); presa.clear(); vera = core.rest_apply
def lenta(n, p): presa.set(); time.sleep(1); return vera(n, p)
core.rest_apply = lenta; ritocco.dai(['CS_0052'], n3); presa.wait(20); ritocco.chiudi(20); core.rest_apply = vera
ok('gia\' cominciata: si finisce e non si rifa\'', sha(P('CS_0052')) != h and not ritocco.leggi()['coda']); ritocco._CHIUSO[0] = False; time.sleep(.5)

# girata da chi usa SCN mentre il preset aspettava il suo turno: la rotazione resta, anche nell'originale
foto('CS_0050'); n2 = ritocco.salva('giro', {'reg': {'espo': 20}}); ritocco.dai(['CS_0050'], n2); attesa()
via = threading.Event(); vera, prima = core.rotate_extras, ritocco.PRIMA[0]
def lenta(n, k): time.sleep(1); return vera(n, k)
def aspetta(n): core.extras_wait(n); via.set()
core.rotate_extras, ritocco.PRIMA[0] = lenta, aspetta
with ritocco.LAVORO:                                           # come /api/rotate nel server
    ritocco.dai(['CS_0050'], n2); via.wait(20); time.sleep(.2)
    with core.FILE_LOCK: core.png_rotate_fast(P('CS_0050'), 1)
    core.rotate_extras_later('CS_0050', 1)
attesa(); core.extras_wait('CS_0050'); core.rotate_extras, ritocco.PRIMA[0] = vera, prima
mis = [pix(q).shape[:2] for q in (P('CS_0050'), os.path.join(core.DIR_ORIG, 'CS_0050.png'))]; ok('girata mentre il preset aspettava: resta girata', mis == [(600, 420)] * 2, mis)

os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
print('\nPRESET DI RITOCCO: ' + ('TUTTO BENE' if not KO else f'{len(KO)} NO: ' + '; '.join(KO))); sys.exit(bool(KO))
