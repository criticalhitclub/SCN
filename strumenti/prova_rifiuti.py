"""SCN - PROVA DEGLI ERRORI CHE NON PASSANO RIPROVANDO (5.34) (strumento di sviluppo, non serve per usare il programma).

"Accesso negato" da WIA: un win32com finto, la passata gira davvero in scan_proc.py. SCN non riavvia il servizio, non chiede i permessi di
amministratore, prova l'altro driver dello stesso scanner se c'e', e dice cosa fare.
"Occupato" e "non online": il servizio si riavvia una volta sola per richiesta, anche contando il controllo prima di partire e lo STOP.
"Memoria insufficiente" da uno scanner di rete: una passata finta con le parole di un report vero. SCN non ripete la stessa richiesta, passa
all'eSCL dello stesso apparecchio (WSD) o a una risoluzione piu' bassa fra quelle dichiarate, e lo dice. Copia del programma in una cartella provvisoria.

  python strumenti/prova_rifiuti.py      esce con 1 se una prova non passa"""
import sys, os, glob, json, queue, shutil, tempfile
from dove import PROG as ROOT; BASE = tempfile.mkdtemp(prefix='scn_rifiuti_'); TMP = os.path.join(BASE, 'app'); FINTI = os.path.join(BASE, 'finti')
os.makedirs(TMP); os.makedirs(os.path.join(FINTI, 'win32com'))
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
FINTO = r'''
import os
F = os.environ['SCN_FINTO']
class com_error(Exception): pass
def no(codice, testo):
    raise com_error(-2147352567, 'Eccezione.', (0, None, testo, None, 0, codice), None)
def segna(x):
    with open(F + '.diario', 'a') as fh: fh.write(x + '\n')
def quale():
    with open(F) as fh: return fh.read()
class P:
    def __init__(s, pid, v): s.PropertyID, s.Name, s._v = pid, str(pid), v
    SubTypeValues = [100, 300, 600]
    @property
    def Value(s): return s._v
    @Value.setter
    def Value(s, v):
        if s.PropertyID == 6147 and quale() == 'proprieta': segna('passata'); no(-2147024891, 'Accesso negato.\r\n')
        s._v = v
class Col(list):
    Count = property(len)
    def Item(s, i): return s[i - 1]
class Props(list):
    def __call__(s, n): return s[0]
class Item:
    Items = Col()
    def __init__(s): s.Properties = Props([P(1, 'vetro'), P(4125, '{FB607B1F-43F3-488B-855B-FB703EC342A6}'), P(6146, 1), P(6147, 100), P(6148, 100), P(6149, 0), P(6150, 0), P(6151, 850), P(6152, 1170)])
    def Transfer(s, fmt=None):
        segna('passata')
        if quale() == 'online': no(-2145320954, 'occupato')
        no(-2147024891, 'Accesso negato.\r\n')
class Dev:
    def __init__(s): s.Items = Col([Item()]); s.Properties = [P(3074, 8500), P(3075, 11700)]
class Info:
    DeviceID = 'finto'; Type = 1; Properties = Props([P(7, 'EPSON Perfection 3170')])
    def Connect(s):
        if quale() == 'fuori': segna('passata'); no(-2145320955, 'Dispositivo WIA non online.')
        if quale() == 'connessione': segna('passata'); no(-2147024891, 'Accesso negato.\r\n')
        return Dev()
class DM: DeviceInfos = Col([Info()])
def Dispatch(n): return DM()
'''
with open(os.path.join(FINTI, 'win32com', '__init__.py'), 'w') as fh: fh.write('')
with open(os.path.join(FINTI, 'win32com', 'client.py'), 'w') as fh: fh.write(FINTO)
with open(os.path.join(FINTI, 'pythoncom.py'), 'w') as fh: fh.write('def CoInitialize(): pass\n')
CONF = os.environ['SCN_FINTO'] = os.path.join(BASE, 'caso.txt'); os.environ['PYTHONPATH'] = FINTI
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import core
KO = []; C = {'servizio': 0}


class Nt:                                                  # core crede di essere su Windows: il riavvio del servizio sarebbe possibile
    name = 'nt'
    def __getattr__(self, k): return getattr(os, k)


class Tempo:                                               # le attese fra una prova e l'altra non servono
    def __getattr__(self, k): return getattr(__import__('time'), k)
    @staticmethod
    def sleep(s): __import__('time').sleep(min(s, .2))


core.os = Nt(); core.time = Tempo(); core.free_scanner = lambda kill_orphans=True: None; core.wia_state = lambda: 'RUNNING'
VERO = core.restart_wia
def riavvia(): C['servizio'] += 1; return True
core.restart_wia = riavvia


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def leggi(p):
    try:
        with open(p, encoding='utf-8') as fh: return fh.read()
    except OSError: return ''


def giro(caso, altri=None, **scan):
    """una passata chiesta a WIA -> (errore o None, passate, riavvii, righe del registro, messaggi)"""
    with open(CONF, 'w') as fh: fh.write(caso)
    if os.path.exists(CONF + '.diario'): os.remove(CONF + '.diario')
    core.CFG.clear(); core.CFG.update(backend='wia', id=None, name='EPSON Perfection 3170'); q = queue.Queue(); w = core.Worker(q); C['servizio'] = 0; n = len(leggi(core.LOG))
    w._other_drivers = lambda: altri or []; vera = w._scan_once
    w._scan_once = lambda *a, **k: 'IMMAGINE' if 'twain' in a else vera(*a, **k)
    try: r = w.scan(100, 1, 1, 2, 2); e = None
    except Exception as ex: r = None; e = ex
    m = [q.get() for _ in range(q.qsize())]
    return dict(r=r, e=str(e) if e else None, passate=leggi(CONF + '.diario').count('passata'), servizio=C['servizio'], log=[x[21:] for x in leggi(core.LOG)[n:].splitlines() if x.startswith('20')], m=m, cfg=dict(core.CFG))


print('ACCESSO NEGATO')
MSG = getattr(core, 'DENIED_MSG', '?')
for caso, dove in (('negato', 'durante la passata'), ('proprieta', 'impostando la risoluzione'), ('connessione', 'aprendo lo scanner')):
    r = giro(caso); ok(f'{dove}: una volta sola, nessun riavvio del servizio', r['passate'] == (3 if caso == 'connessione' else 1) and r['servizio'] == 0, (r['passate'], r['servizio']))
    ok('  il messaggio dice cosa vuol dire e cosa fare', r['e'] == MSG and all(k in MSG for k in ('Another program', 'SCANNER', 'FOLDER')), (r['e'] or '')[:60])
    ok('  una riga chiara nel registro, senza errori lunghi', len([x for x in r['log'] if 'accesso negato' in x]) == 1 and len(r['log']) == 1, r['log'])
    ok('  nessuno parla di riavvii o di permessi', not any('restart' in str(k.get('text')) or 'press Yes' in str(k.get('text')) for _, k in r['m']))
r = giro('negato', [{'backend': 'twain', 'id': 't', 'name': 'EPSON Perfection 3170'}])
ok('con l\'altro driver dello stesso scanner: si usa quello', r['r'] == 'IMMAGINE' and r['cfg']['backend'] == 'twain' and r['servizio'] == 0 and 'backend_switch' in [t for t, _ in r['m']], r['cfg'])
r = giro('online'); ok('occupato: il servizio si riavvia una volta, poi si riprova senza toccarlo', r['passate'] == 4 and r['servizio'] == 1, (r['passate'], r['servizio']))

print('LA RICHIESTA DI AMMINISTRATORE UNA VOLTA SOLA')
CAVO = 'Windows cannot see the scanner. Turn it off and on, or unplug and replug the USB cable, then try again.'
r = giro('fuori'); ok('"non online" aprendo lo scanner (il caso del report): un riavvio solo', r['servizio'] == 1 and r['passate'] == 9, (r['passate'], r['servizio']))
ok('  non e\' "occupato": si dice di spegnerlo e guardare il cavo', r['e'] == CAVO, (r['e'] or '')[:60])
ok('  il registro dice il codice', 'scanner non trovato: scanner not reachable (0x80210005)' in r['log'] and not any('occupato' in x for x in r['log']), r['log'])
r = giro('fuori', [{'backend': 'twain', 'id': 't', 'name': 'EPSON Perfection 3170'}]); ok('  con l\'altro driver: un riavvio, poi quello', r['r'] == 'IMMAGINE' and r['servizio'] == 1 and r['cfg']['backend'] == 'twain', (r['servizio'], r['cfg']['backend']))
r = giro('online', [{'backend': 'twain', 'id': 't', 'name': 'EPSON Perfection 3170'}]); ok('occupato con l\'altro driver: un riavvio, poi quello', r['r'] == 'IMMAGINE' and r['servizio'] == 1, r['servizio'])


def lavoro(caso, prima=None, stop=False, guarisce=False):
    """un lavoro intero (Worker.run: controllo prima di partire, passate, chiusura) -> (riavvii, messaggio)"""
    with open(CONF, 'w') as fh: fh.write(caso)
    core.CFG.clear(); core.CFG.update(backend='wia', id=None, name='EPSON Perfection 3170'); C['servizio'] = 0; q = queue.Queue(); w = core.Worker(q); w._other_drivers = lambda: []; w._fallback_folder = lambda: False
    stato = ['STOPPED' if prima == 'fermo' else 'RUNNING']; core.wia_state = lambda: stato[0]; w.needs_reset = prima == 'sospeso'
    class H: state = 'pronto'; check = lambda s, force=False: s.state
    w.health = H()
    def riavvia():
        C['servizio'] += 1; stato[0] = 'RUNNING'
        if stop: stato[0] = 'STOPPED'; w.cancel.set()
        return not stop
    core.restart_wia = riavvia
    if guarisce: w._scan_once = lambda *a, **k: (_ for _ in ()).throw(core.engine.ScannerBusy('')) if not C['servizio'] else 'IMMAGINE'
    fatto = []; w.do_prova = lambda: fatto.append([w.scan(100, 1, 1, 2, 2) for _ in range(3)]); w.start(); e = []
    for giro_ in range(2 if caso == 'online' and not (prima or stop or guarisce) else 1):
        w.jobs.put(('prova', {})); t = 0
        while t != 'idle': t, k = q.get(timeout=60); t == 'error' and e.append(k['text'])
    core.wia_state = lambda: 'RUNNING'; core.restart_wia = globals()['riavvia']; return C['servizio'], e, fatto


r = lavoro('online', prima='fermo'); ok('servizio gia\' riavviato prima di partire: poi basta', r[0] == 1 and r[1] == [getattr(core, 'RESET_MSG', '?')], r[:2])
r = lavoro('online', prima='sospeso'); ok('un riavvio rimasto in sospeso conta come quello', r[0] == 1, r[0])
r = lavoro('online', stop=True); ok('STOP dopo il riavvio: non se ne chiede un altro', r[0] == 1, r[0])
r = lavoro('online', guarisce=True); ok('il primo riavvio c\'e\' ancora, e se guarisce si va avanti', r[0] == 1 and r[2] == [['IMMAGINE'] * 3], r)
r = lavoro('online'); ok('una richiesta nuova ha di nuovo il suo', r[0] == 2, r[0])


def permesso(codice, sc=5):
    """il restart_wia vero, con "sc" e PowerShell finti: sc=5 = serve l'amministratore; codice = quello di Start-Process (1 = la persona ha detto No)"""
    import types; n = len(leggi(core.LOG)); vera = core._sc; import subprocess; run = subprocess.run
    core._sc = lambda a, t=20: types.SimpleNamespace(returncode=sc if a[0] == 'stop' else 0, stdout='STATE : 4 RUNNING'); subprocess.run = lambda *a, **k: types.SimpleNamespace(returncode=codice, stdout=b'', stderr=b'')
    try: r = VERO()
    finally: core._sc = vera; subprocess.run = run
    return r, [x[21:] for x in leggi(core.LOG)[n:].splitlines()]


r = permesso(1); ok('permesso rifiutato: il registro non dice "riavviato"', r[0] is None and len(r[1]) == 1 and 'NON riavviato' in r[1][0], r)
r = permesso(0); ok('permesso dato: riavviato, con autorizzazione', r == (True, ['servizio scanner riavviato (con autorizzazione)']), r)
core.restart_wia = lambda: None; fb = core.Worker._fallback_folder; core.Worker._fallback_folder = lambda s: False; r = giro('online'); core.restart_wia = riavvia; core.Worker._fallback_folder = fb; t = [str(k.get('text')) for _, k in r['m']]
ok('  chi ha detto No lo legge, e il messaggio finale non parla di un riavvio mai fatto', any('did not get your permission' in x for x in t) and 'Scanner restored.' not in t and r['e'] == core.NOANSWER_MSG, (t, (r['e'] or '')[:60]))


def lungo():
    """un lavoro lungo: il riavvio serve, poi lo scanner si blocca di nuovo subito (niente seconda richiesta) e di nuovo dopo dieci minuti buoni (una si')"""
    core.CFG.clear(); core.CFG.update(backend='wia', id=None, name='EPSON Perfection 3170'); C['servizio'] = 0; q = queue.Queue(); w = core.Worker(q); w._other_drivers = lambda: []; w._fallback_folder = lambda: False
    serve = [1]; w._scan_once = lambda *a, **k: (_ for _ in ()).throw(core.engine.ScannerBusy('')) if C['servizio'] < serve[0] else 'IMMAGINE'
    def passa():
        try: return w.scan(100, 1, 1, 2, 2)
        except Exception as e: return str(e)
    o = [passa(), C['servizio']]; serve[0] = 2; o += [passa() == core.RESET_MSG, C['servizio']]
    serve[0] = 1; w._riavviato_t -= 660; o += [passa()]; serve[0] = 2; o += [passa(), C['servizio']]
    return o


r = lungo(); ok('stesso lavoro: un blocco subito dopo non richiede un altro riavvio, uno dopo dieci minuti che andava si\'', r == ['IMMAGINE', 1, True, 1, 'IMMAGINE', 'IMMAGINE', 2], r)

print('LO SCANNER SENZA MEMORIA')
with open(os.path.join(TMP, 'scan_proc.py'), 'w') as fh: fh.write(r"""
import sys, os, json
import numpy as np, cv2
dpi, x, y, w, h = int(sys.argv[1]), *map(float, sys.argv[2:6]); out, be = sys.argv[7], sys.argv[8]; C = json.load(open(os.environ['SCN_FINTO']))
open(os.environ['SCN_FINTO'] + '.diario', 'a').write(f'{be} {dpi}\\n')
if be != 'escl' and dpi > C['fino_a']:
    sys.stderr.write('Traceback (most recent call last):\\n  File "scan_proc.py", line 44, in <module>\\nscandrivers_pubblici.ProtocolError: ' + C['errore'] + '\\n'); sys.exit(1)
cv2.imencode('.png', np.full((int((h or 11.7) * dpi), int((w or 8.5) * dpi), 3), 200, np.uint8))[1].tofile(out)
json.dump({'dpi': dpi, 'bed': [8.5, 11.7], 'name': 'WF-7610', 'id': sys.argv[9], 'backend': be, 'area': [x, y, w or 8.5, h or 11.7], 'resolutions': C['elenco']}, open(out + '.json', 'w'))
""".replace('\\\\', '\\'))
REPORT = 'scansione non riuscita: The scanner has insufficient memory to complete the operation.'


def memoria(be, fino_a, elenco=(75, 100, 150, 200, 300, 400, 600, 1200), errore=REPORT, escl=None, giri=1, passate=1, dpi=1200):
    with open(CONF, 'w') as fh: json.dump({'fino_a': fino_a, 'elenco': elenco, 'errore': errore}, fh)
    ID = 'net:wsd:http://10.0.0.9:80/WDP/SCAN'; core.CFG.clear(); core.CFG.update(backend=be, id=ID, name='WF-7610 (WSD)'); q = queue.Queue(); w = core.Worker(q); w.last_ok = __import__('time').time()
    import escl as E; E.find_on_host = lambda h, **k: escl
    w._fallback_folder = lambda: False; w.scan(100); os.remove(CONF + '.diario'); n = len(leggi(core.LOG)); core.QUALITY.update(bit16=False, passate=passate); e = None; img = None
    while not q.empty(): q.get()
    try:
        for _ in range(giri): w._dpi_img = None; img, _ = w._grab(dpi, 1, 1, 2, 1, 'fronte')
    except Exception as ex: e = str(ex)
    return dict(e=e, passate=leggi(CONF + '.diario').split('\n')[:-1], dpi=w._dpi_img, img=None if img is None else img.shape[:2], log=[x[21:] for x in leggi(core.LOG)[n:].splitlines()], m=[k.get('text') for t, k in [q.get() for _ in range(q.qsize())] if t in ('status', 'backend_switch')], cfg=core.CFG['backend'])


r = memoria('ica', 600); ok('macOS (il caso del report): 1200 una volta sola, poi 600', r['passate'] == ['ica 1200', 'ica 600'] and r['e'] is None, (r['passate'], r['e']))
ok('  l\'immagine porta i dpi veri', r['dpi'] == 600 and r['img'] == (600, 1200), (r['dpi'], r['img']))
ok('  si dice che risoluzione si e\' usata, anche nel registro', 'this scan was made at 600 dpi' in ' '.join(map(str, r['m'])) and 'memoria dello scanner: fatta a 600 dpi al posto di 1200' in r['log'], r['m'][-1:])
r = memoria('ica', 300); ok('neanche a 600: a 400 e poi a 300', r['passate'] == ['ica 1200', 'ica 600', 'ica 400', 'ica 300'] and r['dpi'] == 300, r['passate'])
r = memoria('ica', 600, passate=2, giri=2); ok('piu\' passate e piu\' foto uguali: la richiesta fallita non si ripete', r['passate'] == ['ica 1200'] + ['ica 600'] * 4 and r['dpi'] == 600, r['passate'])
r = memoria('ica', 100); ok('niente da fare: quattro passate diverse e un messaggio che dice cosa fare', len(r['passate']) == len(set(r['passate'])) == 4 and r['e'] == getattr(core, 'MEMORY_MSG', '?'), (r['passate'], (r['e'] or '')[:70]))
r = memoria('wsd', 600, escl='http://10.0.0.9/eSCL'); ok('WSD con l\'eSCL sullo stesso apparecchio: 1200 dpi con quello', r['passate'] == ['wsd 1200', 'escl 1200'] and r['cfg'] == 'escl' and r['dpi'] == 1200, r['passate'])
r = memoria('wsd', 600); ok('WSD senza eSCL: 600', r['passate'] == ['wsd 1200', 'wsd 600'] and r['cfg'] == 'wsd', r['passate'])
r = memoria('ica', 600, errore='scansione non riuscita: Lo scanner non dispone di memoria sufficiente.'); ok('detto in italiano dal Mac', r['passate'] == ['ica 1200', 'ica 600'], r['passate'])
r = memoria('ica', 600, errore='scansione non riuscita: boh'); ok('un altro errore si recupera come prima', r['passate'] == ['ica 1200'] * 5, r['passate'])
w = core.piu_basse if hasattr(core, 'piu_basse') else lambda *a: None
ok('le risoluzioni piu\' basse: mai una inventata, mai sotto 150', w(1200, [75, 100, 150, 200, 300, 600]) == [300, 200, 150] and w(600, [600, 590, 580, 300]) == [300] and w(300, []) == [] and w(100, [75, 100]) == [], w(1200, [75, 100, 150, 200, 300, 600]))

print('TUTTO BENE' if not KO else 'NON VA: ' + '; '.join(KO)); os.chdir(ROOT); shutil.rmtree(BASE, ignore_errors=True); sys.exit(1 if KO else 0)
