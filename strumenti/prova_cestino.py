"""SCN - PROVA DEL TASTO CHE CANCELLA LE FOTO (5.33) (strumento di sviluppo, non serve per usare il programma).

File finti in una cartella provvisoria: l'archivio di chi lo lancia non si tocca. Dimostra che va via solo la foto scelta, con tutto il suo,
e che UNDO rimette ogni file identico, byte per byte.

  python strumenti/prova_cestino.py [vecchio]   (vecchio: un archivio coi nomi italiani, SCANSIONI)   esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, hashlib, json
from dove import PROG as ROOT; TMP = tempfile.mkdtemp(prefix='scn_cestino_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
if 'vecchio' in sys.argv: os.makedirs(os.path.join(TMP, 'SCANSIONI', 'pronte')); open(os.path.join(TMP, 'SCANSIONI', 'stato.json'), 'w').write('{}')
import core, cestino, iptc, volti, ritocco, layout as LY
KO = []; O = core.OUT


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def fai(k, *nn):
    d = LY.path(O, k); os.makedirs(d, exist_ok=True)
    for n in nn: open(os.path.join(d, n), 'wb').write(os.urandom(300))
def tutto(): return {os.path.relpath(os.path.join(r, f), O): hashlib.sha1(open(os.path.join(r, f), 'rb').read()).hexdigest() for r, _, ff in os.walk(O) for f in ff if not r.startswith(cestino.cartella())}
FOTO = lambda t: {k: v for k, v in t.items() if not k.endswith(('.json', '.csv'))}
B, K = LY.get('back'), LY.get('back') + LY.get('check')
fai('cut', 'CS_0001.png', f'CS_0001{B}.png', 'CS_0002.png', f'CS_0002{K}.png', 'CS_0003.png', 'CS_00010.png', f'{LY.get("orphan")}101010.png', f'{LY.get("orphan")}101010_1.png', 'CS_0001' + LY.get('outline'))
fai('uncut', LY.raw_name('CS_0001'), LY.raw_name(f'CS_0001{B}'), LY.raw_name('CS_0002'), LY.raw_name(f'CS_0002{K}')); fai('master16', 'CS_0001.tif', 'CS_0002.tif')
fai('unrestored', 'CS_0001.png', 'CS_0001.json', 'CS_0001.rete.png', 'CS_0002.png', 'R0001_01.tif', 'R0001_01.jpg', 'R0001_01.pellicola.json', 'R0001_02.tif')
fai('before_recut', 'CS_0001__20261201_101010.png', 'CS_0002__20261201_101010.png'); fai('thumbs', 'CS_0001.png', 'CS_0002.png'); fai('shapes', 'CS_0001.png')
fai('cut_film', 'R0001_01.tif', 'R0001_01.jpg', 'R0001_02.tif', 'R0001_02.jpg', 'R0001_010.tif'); fai('uncut_film', 'R0001_01' + LY.get('film_raw') + '.tif', 'R0001_02' + LY.get('film_raw') + '.tif')
fai('export', 'Nonna.tif', 'altro.tif'); os.makedirs(os.path.dirname(LY.path(O, 'export_index')), exist_ok=True)
json.dump({'CS_0001': {'file': 'Nonna.tif', 'key': 'x'}, 'CS_0002': {'file': 'altro.tif', 'key': 'y'}}, open(LY.path(O, 'export_index'), 'w'))
core.nomi_set({'CS_0001': 'Nonna al mare', 'CS_0002': 'Zio'}); d = iptc.leggi(); d['foto'] = {'CS_0001': {'keywords': ['mare']}, 'CS_0002': {'title': 'x'}}; iptc._salva(d)
json.dump({'CS_0001': {'a': 1}, 'CS_0002': {'a': 2}}, open(core.TAGLI_FILE, 'w')); json.dump({'CS_0001': {'tipo': 'dritto'}}, open(core.TIPI_FILE, 'w'))
volti._save({'v': 1, 'foto': {'CS_0001': {'t': 1}, 'CS_0002': {'t': 1}}, 'facce': {'1': {'foto': 'CS_0001', 'g': 'a'}, '2': {'foto': 'CS_0001', 'g': 'b'}, '3': {'foto': 'CS_0002', 'g': 'b'}}, 'gruppi': {'a': {'nome': 'Nonna'}, 'b': {'nome': ''}}, 'next': 4})
P0 = tutto()

print('archivio:', LY.ROOT_NAME, '\nCANCELLARE UNA FOTO')
g = cestino.guarda(['CS_0001', '../../etc', 'CS_0999', 'CS_0001'])['foto']; ok('la conferma dice i file giusti', len(g) == 1 and len(g[0]['file']) == 2 and g[0]['retro'], g[0]['file']); ok('guardare non tocca niente', tutto() == P0)
f, no = cestino.cancella(['CS_0001']); t = tutto(); ok('via la foto col retro e tutto il suo', f == ['CS_0001'] and not no and not [x for x in t if 'CS_0001' in x and 'CS_00010' not in x or 'Nonna' in x], [x for x in t if 'CS_0001' in x])
altri = {k: v for k, v in FOTO(P0).items() if not ('CS_0001' in k and 'CS_00010' not in k or 'Nonna' in k)}; ok('le altre foto non si toccano', FOTO(t) == altri)
ok('via anche nome, etichette, tagli', 'CS_0001' not in core.nomi_load() and 'CS_0001' not in iptc.leggi()['foto'] and 'CS_0001' not in json.load(open(core.TAGLI_FILE)) and core.nomi_load()['CS_0002'] == 'Zio')
v = volti._load(); ok('via le sue facce, il gruppo con altre foto resta', set(v['facce']) == {'3'} and set(v['gruppi']) == {'b'})
r = cestino.rimetti(); t = tutto(); ok('UNDO: ogni file identico', r[0] == ['CS_0001'] and FOTO(t) == FOTO(P0), [k for k in P0 if t.get(k) != P0[k] and not k.endswith('.json')]); v = volti._load()
ok('UNDO: nome, etichette, tagli e facce tornano', core.nomi_load()['CS_0001'] == 'Nonna al mare' and iptc.leggi()['foto']['CS_0001'] == {'keywords': ['mare']} and json.load(open(core.TAGLI_FILE))['CS_0001'] == {'a': 1} and set(v['facce']) == {'1', '2', '3'} and v['gruppi']['a']['nome'] == 'Nonna' and 'CS_0001' in json.load(open(LY.path(O, 'export_index'))))
ok('il cestino e\' vuoto', cestino.stato()['foto'] == 0)

print('\nRETRI E PELLICOLA')
cestino.cancella(['CS_0002']); t = tutto(); ok('un retro ancora da verificare resta', os.path.join('cut', f'CS_0002{K}.png') in {k.replace(LY.DIRS['cut'] + os.sep, 'cut' + os.sep) for k in t} and not [x for x in t if x.endswith('CS_0002.png')]); cestino.rimetti()
cestino.cancella([f'CS_0001{B}']); t = tutto(); ok('solo il retro: la foto resta', len(set(P0) - set(t)) == 2 and any(x.endswith('CS_0001.png') for x in t), sorted(set(P0) - set(t))); cestino.rimetti()
n = LY.get('orphan') + '101010'; cestino.cancella([n]); t = tutto(); ok('un retro senza fronte, non quello col nome simile', len(set(P0) - set(t)) == 1); cestino.rimetti()
cestino.cancella(['R0001_01']); t = tutto(); ok('un fotogramma: TIFF, JPG, grezza, originale', len(set(P0) - set(t)) == 6 and not [x for x in t if 'R0001_01.' in x], sorted(set(P0) - set(t))); cestino.rimetti(); ok('torna tutto', FOTO(tutto()) == FOTO(P0))

print('\nQUANDO QUALCOSA VA STORTO')
vero = os.replace
def rotto(a, b):
    if os.path.basename(a) == LY.raw_name('CS_0001') and cestino.cartella() in b: raise PermissionError('aperto in un altro programma')
    return vero(a, b)
os.replace = rotto; f, no = cestino.cancella(['CS_0001', 'CS_0003']); os.replace = vero; t = tutto()
ok('un file aperto altrove: quella foto resta intera, le altre vanno', f == ['CS_0003'] and no == [('CS_0001', 'open')] and all(k in t for k in P0 if 'CS_0003' not in k)); cestino.rimetti(); ok('e poi torna tutto', FOTO(tutto()) == FOTO(P0))
# corrente via a meta': l'elenco c'e' gia', i file sono stati spostati solo in parte
f = cestino.file_di('CS_0001'); q = os.path.join(cestino.cartella(), '20990101_000000'); os.makedirs(q); cestino._scrivi(os.path.join(q, 'elenco.json'), {'nomi': ['CS_0001'], 'file': f, 'dati': {}})
for x in f[:3]: cestino._sposta(os.path.join(O, x), os.path.join(q, 'file', x))
cestino.rimetti(); ok('interrotto a meta\': UNDO rimette quello che manca', FOTO(tutto()) == FOTO(P0))

print('\nUNDO PARZIALE E NUOVO TENTATIVO')
cestino.cancella(['CS_0001', 'CS_0002'])
fai('cut', 'CS_0001.png')
occupata = os.path.join(LY.path(O, 'cut'), 'CS_0001.png')
core.nomi_set({'CS_0001': 'Altra foto'})
iptc.salva(['CS_0001'], {'title': 'Altro titolo'})
r = cestino.rimetti()
ok('solo la seconda torna, con il suo nome e le sue facce',
   r == (['CS_0002'], ['CS_0001']) and core.nomi_load()['CS_0002'] == 'Zio' and
   set(volti._load()['facce']) == {'3'} and core.nomi_load()['CS_0001'] == 'Altra foto')
ok('la prima resta nel cestino con la sua copia e i dati',
   not os.path.exists(os.path.join(LY.path(O, 'export'), 'Nonna.tif')) and not iptc.di('CS_0001').get('keywords'))
ok('un altro tentativo a numero occupato non cambia nulla', cestino.rimetti() == ([], ['CS_0001']))
os.remove(occupata)
core.nomi_set({'CS_0001': '', 'CS_0002': 'Zio al mare'})
ok('i dati di un altro scatto non vengono associati alla vecchia foto',
   cestino.rimetti() == ([], ['CS_0001']) and iptc.di('CS_0001')['title'] == 'Altro titolo')
iptc.scorda(['CS_0001'])
fai('export', 'Nonna.tif')
nuova = FOTO(tutto())
ok('anche una copia con nome personalizzato può essere occupata',
   cestino.rimetti() == ([], ['CS_0001']) and FOTO(tutto()) == nuova)
os.remove(os.path.join(LY.path(O, 'export'), 'Nonna.tif'))
ok('liberato il numero torna la prima, senza annullare i cambiamenti alla seconda',
   cestino.rimetti() == (['CS_0001'], []) and FOTO(tutto()) == FOTO(P0) and
   core.nomi_load() == {'CS_0001': 'Nonna al mare', 'CS_0002': 'Zio al mare'} and
   iptc.di('CS_0001').get('keywords') == ['mare'] and core.tagli_load().get('CS_0001') == {'a': 1} and
   core.tipi_load().get('CS_0001') == {'tipo': 'dritto'} and set(volti._load()['facce']) == {'1', '2', '3'} and
   volti._load()['gruppi']['a']['nome'] == 'Nonna' and 'CS_0001' in json.load(open(LY.path(O, 'export_index'))))
core.nomi_set({'CS_0002': 'Zio'})

cestino.cancella(['CS_0003']); fai('cut', 'CS_0003.png'); nuova = tutto(); r = cestino.rimetti(); ok('il numero ora e\' di un\'altra foto: non si sovrascrive, la vecchia resta nel cestino', r == ([], ['CS_0003']) and FOTO(tutto()) == FOTO(nuova) and cestino.stato()['foto'] == 1)
ok('nomi strani rifiutati', not any(cestino.valido(x) for x in ('../x', 'CS_0001/../x', '', None, 'log', 'CS_1', 'state', 'a' * 99)) and cestino.valido('CS_0001') and cestino.valido('R0001_01') and cestino.valido(f'CS_0001{K}'))
ritocco._CODA[:] = [('CS_0001', {}, None, True), ('CS_0002', {}, None, True)]; ritocco.scarta(['CS_0001']); ok('una foto cancellata esce dalla coda dei preset', [x[0] for x in ritocco._CODA] == ['CS_0002']); ritocco._CODA.clear()
os.makedirs(os.path.join(cestino.cartella(), 'mia')); open(os.path.join(cestino.cartella(), 'mia', 'x.txt'), 'w').write('x'); n = cestino.svuota(); ok('per sempre: via solo le cartelle fatte da SCN', n == 1 and os.listdir(cestino.cartella()) == ['mia'])

print('\nIL POSTO NELL\'ELENCO (5.34)')
import server, types
shutil.rmtree(cestino.cartella()); nn = [f'CS_00{i}' for i in range(20, 26)]; fai('cut', *[n + '.png' for n in nn], f'CS_0022{B}.png'); ordine = nn[::-1][:3] + [f'CS_0022{B}'] + nn[::-1][3:]
h = types.SimpleNamespace(results=[{'name': n} for n in ordine], state={'last_front': [{'name': n, 'w_mm': 1} for n in nn]}); lf0 = list(h.state['last_front']); core.save_state = server.save_state = lambda s: None
def via(*x): f, _ = cestino.cancella(list(x)); server.schede_via(h, set(f) | ({f'CS_0022{B}'} if 'CS_0022' in f else set())); return [r['name'] for r in h.results]
def torna(): o, _ = cestino.rimetti(); server.schede_torna(h, o); return [r['name'] for r in h.results]
for cosa, x in (('una in mezzo', ['CS_0023']), ('la prima', ['CS_0025']), ('l\'ultima', ['CS_0020']), ('tre di fila col retro', ['CS_0021', 'CS_0022', 'CS_0023']), ('tutte', nn)):
    a = via(*x); b = torna(); ok(f'{cosa}: UNDO la rimette dov\'era', len(a) < len(ordine) and b == ordine and h.state['last_front'] == lf0, b)
via('CS_0022'); via('CS_0021', 'CS_0024'); h.results.insert(0, {'name': 'CS_0030'}); torna(); r = torna(); ok('due giri, e nel frattempo una scansione nuova', r == ['CS_0030'] + ordine, r); h.results.pop(0)
via('CS_0023'); h.state['last_front'] = [{'name': 'CS_0040'}]; torna(); ok('una passata nuova: i fronti di prima non ci entrano', h.state['last_front'] == [{'name': 'CS_0040'}])
shutil.rmtree(TMP, ignore_errors=True)
print('\n' + ('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + '; '.join(KO))); sys.exit(bool(KO))
