"""SCN - PROVA DI SETTINGS: LA CARTELLA DELL'ARCHIVIO, E LE SCELTE NEL REGISTRO (5.34) (strumento di sviluppo, non serve per usare il programma).

Il server vero su una porta libera, con l'archivio in una cartella provvisoria. La pagina e' quella vera: le funzioni della cartella
dell'archivio girano in node (se c'e') con una pagina finta, e parlano col server.

  python strumenti/prova_impostazioni.py      esce con 1 se una prova non passa"""
import sys, os, re, glob, json, shutil, subprocess, tempfile, threading, urllib.request
from http.server import ThreadingHTTPServer
from dove import PROG as ROOT; BASE = tempfile.mkdtemp(prefix='scn_impostazioni_'); TMP = os.path.join(BASE, 'app')
os.makedirs(TMP)
for f in glob.glob(os.path.join(ROOT, '*.py')) + [os.path.join(ROOT, 'ui.html')]: shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import core, server
KO = []; H = server.HUB; S = None
for PORTA in range(8793, 8800):
    try: S = ThreadingHTTPServer(('127.0.0.1', PORTA), server.Handler); break
    except OSError: pass
threading.Thread(target=S.serve_forever, daemon=True).start()


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def leggi():
    with open(core.LOG, encoding='utf-8') as fh: return fh.read()


def post(p, d):
    n = len(leggi())
    try: r = json.loads(urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORTA}{p}', json.dumps(d).encode(), {'Content-Type': 'application/json'}), timeout=20).read() or b'{}')
    except urllib.error.HTTPError as e: r = {'http': e.code}
    return r, [x[21:] for x in leggi()[n:].splitlines()]


print('SETTINGS, SAVED FILES')
UI = open(os.path.join(TMP, 'ui.html'), encoding='utf-8').read(); SET = UI[UI.index('<div class="modal" id="setm">'):UI.index('<div class="modal" id="readm">')]
salvati, modelli = SET[SET.index('>saved files<'):SET.index('>ai models<')], SET[SET.index('>ai models<'):SET.index('>updates<')]
ok('la riga "archive folder" c\'e\', prima dello spazio colore', 0 < salvati.find('>archive folder<') < salvati.find('>file colour space<'))
ok('con CHOOSE FOLDER… e STANDARD', 'CHOOSE FOLDER…</button>' in salvati and '>STANDARD</button>' in salvati)
ok('sotto i modelli: le scansioni non sono qui, e dove si cambia', 'only for the AI models' in modelli and 'not saved here' in modelli and 'archive folder' in modelli)
NODE = shutil.which('node'); nuova = os.path.join(BASE, 'le mie foto'); os.makedirs(nuova)
if NODE and 'id="setOutBtn"' in SET:
    js = UI[UI.index('const OUTV='):UI.index('function paintSnd()')]
    core.pick_folder_native = lambda *a, **k: scelta[0]; scelta = [nuova]
    def pagina(passi):
        cod = """const E={}, detti=[], T=s=>s, SCN_I18N={t:s=>s}; const $=s=>E[s]||(E[s]={style:{},textContent:'',title:'',hidden:false,disabled:false});
const click=()=>{}, toast=t=>detti.push(t), prompt=()=>null, _f=fetch; globalThis.fetch=(u,o)=>_f('http://127.0.0.1:%d'+u,o);
%s
(async()=>{ await outPaint(); %s; await new Promise(r=>setTimeout(r,300)); console.log(JSON.stringify({E,detti})); process.exit(0) })()""" % (PORTA, js, passi)
        r = subprocess.run([NODE, '-e', cod], capture_output=True, text=True, timeout=60); return json.loads(r.stdout) if r.returncode == 0 else r.stderr[-400:]
    r = pagina(''); E = r['E']; ok('si apre: il percorso di adesso, STANDARD spento', E['#setOut']['textContent'] == core.OUT and E['#setOutRst']['disabled'] and E['#setOutNew']['hidden'] and not E['#setOutNote']['hidden'])
    r = pagina("await $('#setOutBtn').onclick()"); E = r['E']
    ok('CHOOSE FOLDER…: salvata come da FOLDER', core.out_scelta() == nuova and r['detti'] == ['Archive folder saved. Close SCN and open it again: from then on the photos are saved there.'], r['detti'])
    ok('la riga mostra da dove a dove, e dice di riaprire SCN', E['#setOut']['textContent'] == f'{core.OUT}  →  ' + core.out_da_cartella(nuova) and not E['#setOutNew']['hidden'] and E['#setOutNote']['hidden'] and not E['#setOutRst']['disabled'], E['#setOut'])
    ok('FOLDER dice la stessa cosa', E['#outInfo']['textContent'] == E['#setOut']['textContent'])
    scelta[0] = ''; r = pagina("await $('#setOutBtn').onclick()"); ok('annullato: resta quella di prima', core.out_scelta() == nuova and not r['detti'])
    r = pagina("await $('#setOutRst').onclick()"); E = r['E']; ok('STANDARD: si torna indietro', core.out_scelta() is None and E['#setOut']['textContent'] == core.OUT and E['#setOutNew']['hidden'], E['#setOut'])
    ok('la cartella dei modelli non e\' stata toccata', not __import__('modelli').scelta())
else: ok('la pagina, con node', False, 'node non c\'e\'' if not NODE else 'manca il tasto')

print('LE SCELTE NEL REGISTRO')
sale = lambda righe, chi: [x for x in righe if x.startswith(chi)]
post('/api/settings', dict(taglio='on', formato='png', polvere=False, restauro=False, supporto='stampe', tipo='auto', uscita='colore'))
for d, riga in (({'taglio': 'off'}, 'taglio on -> off'), ({'taglio': 'on'}, 'taglio off -> on'), ({'formato': 'tiff'}, 'FILE png -> tiff'), ({'polvere': True}, 'DUST off -> on'),
                ({'restauro': 'on'}, 'RESTORE off -> on'), ({'supporto': 'pellicola', 'tipo': 'bn'}, 'supporto stampe -> pellicola · modo auto -> bn'), ({'uscita': 'bn'}, 'colore colore -> bn')):
    r = sale(post('/api/settings', d)[1], 'impostazioni: '); ok(f'{d}: una riga', r == ['impostazioni: ' + riga], r)
    r = sale(post('/api/settings', d)[1], 'impostazioni: '); ok('  la stessa scelta di nuovo: niente', not r, r)
r = sale(post('/api/settings', {'luce': .3, 'dpi': 300})[1], 'impostazioni: '); ok('le altre impostazioni non riempiono il registro', not r, r)
r = sale(post('/api/settings', {'formato': 'boh'})[1], 'impostazioni: '); ok('un valore non valido: si scrive quello che vale davvero', r == ['impostazioni: FILE tiff -> png'], r)
H.state['scanner'] = {'backend': 'wia', 'id': None, 'name': ''}
for d, riga in ((dict(backend='wia', id='1', name='EPSON V600'), 'wia "EPSON V600" (prima wia)'), (dict(backend='wsd', id='net:wsd:http://10.0.0.9/x', name='WF-7610'), 'wsd "WF-7610" (prima wia "EPSON V600")'),
                (dict(backend='cartella', id=None, name='FOLDER · any scanner'), 'cartella (prima wsd "WF-7610")')):
    r = sale(post('/api/scanner', d)[1], 'scanner scelto'); ok(f'scanner {d["backend"]}: una riga, senza indirizzo', r == ['scanner scelto: ' + riga], r)
    r = sale(post('/api/scanner', d)[1], 'scanner scelto'); ok('  lo stesso di nuovo: niente', not r, r)
n = len(leggi()); server.scanner_log({'backend': 'cartella'}, {'backend': 'remoto', 'id': 'x', 'name': 'Studio di Qualcuno'}); r = leggi()[n:]; ok('scanner condiviso: niente nome del computer', 'remoto' in r and 'Qualcuno' not in r, r.strip()[21:])

print('TUTTO BENE' if not KO else 'NON VA: ' + '; '.join(KO)); os.chdir(ROOT); S.shutdown(); shutil.rmtree(BASE, ignore_errors=True); sys.exit(1 if KO else 0)
