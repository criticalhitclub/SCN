"""SCN - PROVA DEI MODELLI NOTI E DEI CONSIGLI DELLA FINESTRA SCANNER (5.34) (strumento di sviluppo, non serve per usare il programma).

L'elenco (scanner_noti.json), la ricerca, i consigli per ogni sistema, gli apparecchi USB collegati ma non pronti (Linux: un /sys finto; Mac:
una risposta finta di system_profiler), le due API e la finestra vera (Playwright, col server vero su una porta libera).
  python strumenti/prova_scanner_noti.py [CARTELLA PER LE FOTO DELLA FINESTRA]      esce con 1 se una prova non passa"""
import sys, os, re, glob, json, shutil, subprocess, tempfile, threading, urllib.request, urllib.parse
from http.server import ThreadingHTTPServer
from dove import PROG as ROOT, RADICE; TMP = tempfile.mkdtemp(prefix='scn_noti_'); sys.dont_write_bytecode = True
APP = os.path.join(TMP, 'app'); shutil.copytree(ROOT, APP, ignore=shutil.ignore_patterns('__pycache__', 'SCANS', 'SCANSIONI', 'python*', 'modelli', 'sane', 'sane_extra', '_*')); FOTO = sys.argv[1] if len(sys.argv) > 1 else None
SYSF = os.path.join(TMP, 'sys'); os.makedirs(SYSF); os.environ['SCN_SYSUSB'] = SYSF
sys.path.insert(0, APP); os.chdir(APP)
import scanner_noti as N, scanners, sane, server, core
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{str(extra)[:300]}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


print('L\'ELENCO'); d = N.dati(); R = d['modelli']
ok('fonti con indirizzo e licenza, in testa al file', len(d['fonti']) == 4 and all(f['url'].startswith('https://') and f['licenza'] for f in d['fonti']) and open(os.path.join(APP, 'scanner_noti.json'), encoding='utf-8').read().index('"fonti"') < 400)
ok('righe intere, id USB e stati validi', len(R) > 5000 and all(len(r) == 6 and r[0] and r[1] and (not r[2] or re.fullmatch('[0-9a-f]{4}:[0-9a-f]{4}', r[2])) for r in R) and {r[4] for r in R} <= set(N.VOTI) | {'escl', 'wsd', 'escl+wsd'}, len(R))
sis = {s: [f for v in N._indice() for f in N.consiglio(v, s)] for s in ('win', 'mac', 'linux')}; tutte = {f for x in sis.values() for f in x}
ok('nessun consiglio dice che l\'abbiamo provato noi', not [f for f in tutte if re.search(r'\b(we tested|tested by|tested with SCN|works with SCN|guaranteed)\b', f, re.I)])
ok('ogni modello ha almeno un consiglio, su ogni sistema', all(N.consiglio(v, s) for v in N._indice() for s in ('win', 'mac', 'linux')), [v[:2] for v in N._indice() if not all(N.consiglio(v, s) for s in ('win', 'mac', 'linux'))][:3])
ok('niente apt su Windows e Mac, niente WIA altrove', not any('sane-utils' in f for f in sis['win'] + sis['mac']) and not any('WIA' in f for f in sis['linux'] + sis['mac']))
pac = open(os.path.join(RADICE, 'strumenti', 'crea_pacchetto.py'), encoding='utf-8').read(); ok('il file va nei pacchetti', 'scanner_noti.json' in pac)

print('LA RICERCA')
def primo(q): v = N.cerca(q); return f'{v[0][0]} {v[0][1]}' if v else None
for q, a in (('canon lide 110', 'Canon CanoScan LiDE 110'), ('LiDE110', 'Canon CanoScan LiDE 110'), ('EPSON Perfection V600', 'Epson Perfection V600 Photo'), ('v600', 'Epson Perfection V600 Photo'), ('hp laserjet mfp m130fw', 'HP LaserJet MFP M130fw'),
             ('MFC-L2710DW', 'Brother MFC-L2710DW'), ('mfcl2710dw', 'Brother MFC-L2710DW'), ('nikon ls 5000', 'Nikon Super Coolscan LS-5000 ED')): ok(q, primo(q) == a, primo(q))
ok('vuoto, una lettera, inventato, ostile: niente', not any(N.cerca(q) for q in ('', 'a', 'zorgon 9999', '<script>', '(' * 500, '\\d+.*')))
f = ' '.join(N.consiglio(N.cerca('epson v600')[0], 'linux')); ok('V600 su Linux: il driver esterno, per nome', 'iscan' in f, f)
f = ' '.join(N.consiglio(N.cerca('canon lide 110')[0], 'win', {'genesys'})); ok('LiDE 110 su Windows: driver del produttore, poi quello universale', f.index('maker') < f.index('SANE genesys'), f)
ok('se il pacchetto non ha quel driver non lo promette', 'genesys' not in ' '.join(N.consiglio(N.cerca('canon lide 110')[0], 'win', {'epson2'})))
f = ' '.join(N.consiglio(N.cerca('lide 400')[0], 'linux')); ok('LiDE 400 su Linux: ipp-usb e sane-airscan', 'ipp-usb' in f, f)

print('COLLEGATI, MA NON PRONTI')
def usb(n, vid, pid, nome, intf=''):
    p = os.path.join(SYSF, n); os.makedirs(p); [open(os.path.join(p, k), 'w').write(v + '\n') for k, v in (('idVendor', vid), ('idProduct', pid), ('manufacturer', nome.split()[0]), ('product', nome.partition(' ')[2]), ('busnum', '250'), ('devnum', n[-1]))]
    if intf: q = os.path.join(SYSF, n + ':1.0'); os.makedirs(q); [open(os.path.join(q, k), 'w').write(v) for k, v in zip(('bInterfaceClass', 'bInterfaceSubClass', 'bInterfaceProtocol'), (intf[:2], intf[2:4], intf[4:]))]
usb('1-2', '04a9', '1909', 'Canon CanoScan'); usb('1-3', '046d', 'c52b', 'Logitech USB Receiver'); usb('1-4', 'ffff', '0001', 'Acme Multi 900', '070104')
u = N.usb_linux(); ok('letti da /sys senza lanciare niente', len(u) == 3, u)
N.SISTEMA = 'linux'; n = N.non_pronti([], u); ok('il LiDE 110 e quello con IPP over USB; il mouse no', [x['nome'] for x in n] == ['Canon CanoScan LiDE 110', 'Acme Multi 900'], n)
ok('se e\' gia\' in elenco non si dice niente', [x['nome'] for x in N.non_pronti([{'backend': 'sane', 'name': 'Canon LiDE 110'}, {'backend': 'escl', 'name': 'Acme Multi 900'}], u)] == [])
chiuso = [dict(u[0], si_apre=False)]; f = N.non_pronti([], chiuso)[0]['frasi']; ok('non si puo\' aprire: per prima cosa il comando da dare', 'usermod -aG scanner' in f[0], f[0])
m = N._usb_mac({'SPUSBDataType': [{'_name': 'USB31Bus', '_items': [{'_name': 'Hub', 'vendor_id': '0x05e3', 'product_id': '0x0610', '_items': [{'_name': 'EPSON Perfection V600', 'vendor_id': '0x04b8  (Seiko Epson Corp.)', 'product_id': '0x013a'}]}]}]})
N.SISTEMA = 'mac'; n = N.non_pronti([], m); ok('Mac: letto dalla risposta di sistema, anche dietro un hub', [x['nome'] for x in n] == ['Epson Perfection V600 Photo'] and 'System Settings' in ' '.join(n[0]['frasi']), n)
f = N.aiuto_mac(['ica: per gli scanner di macOS serve pyobjc']); ok('Mac, manca pyobjc: lo dice per primo; poi il permesso e l\'indirizzo a mano', 'missing' in f[0] and 'Local Network' in ' '.join(f) and 'IP address' in ' '.join(f), f)
ok('Mac, tutto a posto: niente "missing"', 'missing' not in ' '.join(N.aiuto_mac()))
class Pro:                                                  # il motore dei protocolli su un Mac senza pyobjc
    problems = ['per gli scanner di macOS serve pyobjc: pip install pyobjc-framework-ImageCaptureCore']
    def __init__(s, **k): pass
    def __enter__(s): return s
    def __exit__(s, *a): pass
    def discover(s): return []
import scandrivers_pubblici as sp; vero = sp.Engine; sp.Engine = Pro; e = scanners.list_pub(); sp.Engine = vero
ok('un pezzo che manca non e\' piu\' "niente scanner": arriva fino al registro', [('pyobjc' in x.get('error', '')) for x in e] == [True], e)
N.SISTEMA = 'linux'; vuoto = N.dati; N.dati = lambda: {'modelli': [], 'ipp_usb': []}; ok('senza l\'elenco non si rompe niente', N.non_pronti([], [u[0]]) == [] and N.aiuto([]) is not None); N.dati = vuoto

print('LE API E LA FINESTRA')
for PORTA in range(8813, 8830):
    try: S = ThreadingHTTPServer(('127.0.0.1', PORTA), server.Handler); break
    except OSError: pass
threading.Thread(target=S.serve_forever, daemon=True).start(); URL = f'http://127.0.0.1:{PORTA}'
def get(p): return json.loads(urllib.request.urlopen(URL + p, timeout=30).read())
r = get('/api/scanner_noti?q=' + urllib.parse.quote('canon lide 110')); ok('/api/scanner_noti', [x['nome'] for x in r['righe']] == ['Canon CanoScan LiDE 110'], r)
PIU = {'backend': 'escl', 'id': 'http://10.0.0.9/eSCL', 'name': 'HP LaserJet MFP M130fw · network', 'doppioni': [{'backend': 'sane', 'id': 'airscan:e0:HP LaserJet MFP M130fw', 'name': 'HP LaserJet MFP M130fw (eSCL)'}, {'backend': 'sane', 'id': 'hpaio:/net/x?ip=10.0.0.9', 'name': 'HP LaserJet MFP M130fw'}]}
VISTI = []; vera_run = subprocess.run
def finta_run(a, *r, **k):
    if isinstance(a, list) and '--list' in a: return subprocess.CompletedProcess(a, 0, json.dumps(VISTI), 'SCN-NOTE ica: prova\n')
    return vera_run(a, *r, **k)
server.subprocess.run = finta_run
r = get('/api/devices'); r = get('/api/scanner_aiuto'); ok('/api/scanner_aiuto, niente trovato: i due collegati', [x['nome'] for x in r['collegati']] == ['Canon CanoScan LiDE 110', 'Acme Multi 900'], r)
VISTI[:] = [json.loads(json.dumps(PIU))]; core_sc = dict(server.HUB.state['scanner']); server.HUB.state['scanner'] = {'backend': 'sane', 'id': 'hpaio:/net/x?ip=10.0.0.9', 'name': 'x'}; r = get('/api/devices')['devices'][0]; server.HUB.state['scanner'] = core_sc
ok('lo scanner scelto resta la riga che si vede, gli altri sotto', r['id'].startswith('hpaio') and {k['id'] for k in r['doppioni']} == {PIU['id'], PIU['doppioni'][0]['id']}, r)
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); g = b.new_page(viewport={'width': 1360, 'height': 900}); err = []; g.on('pageerror', lambda e: err.append(str(e))); g.goto(URL); g.wait_for_function("typeof openDevs==='function'"); g.wait_for_timeout(800)
    def apri(): g.evaluate("()=>{ closeDevs(); openDevs() }"); g.wait_for_selector('#devs .dev.info'); g.wait_for_timeout(700)
    VISTI[:] = []; apri(); t = g.inner_text('#devs'); ok('niente scanner: il LiDE collegato, con la strada', 'LiDE 110' in t and 'sane-utils' in t and 'NOT READY' in t.upper(), t[-300:])
    if FOTO: g.locator('#devm .mbox').screenshot(path=os.path.join(FOTO, 'non_pronto.png'))
    VISTI[:] = [json.loads(json.dumps(PIU))]; apri(); ok('una riga per lo scanner, e la riga degli altri modi', g.locator('#devs .dev.escl').count() == 1 and g.locator('#devs .dev.aiuto', has_text='OTHER DRIVERS').count() == 1)
    if FOTO: g.locator('#devm .mbox').screenshot(path=os.path.join(FOTO, 'altri_driver.png'))
    g.locator('#devs .dev.aiuto', has_text='OTHER DRIVERS').click(); ok('un clic li mostra', g.locator('#devs .dev.aiuto', has_text='driver hpaio').count() == 1 and g.locator('#devs .dev.aiuto', has_text='OTHER DRIVERS').count() == 0)
    g.fill('#supQ', 'epson perfection v600'); g.press('#supQ', 'Enter'); g.wait_for_function("document.querySelector('#supOut b')"); t = g.inner_text('#supOut'); ok('la ricerca nella finestra', 'V600' in t and 'iscan' in t, t)
    g.locator('#supOut').scroll_into_view_if_needed(); FOTO and g.locator('#devm .mbox').screenshot(path=os.path.join(FOTO, 'ricerca.png'))
    g.fill('#supQ', 'zorgon 9999'); g.click('#supGo'); g.wait_for_function("document.querySelector('#supOut').innerText.includes('Not in the lists')"); ok('un modello che non c\'e\': lo dice, senza dire che non va', True)
    o = g.evaluate("()=>{ const m=document.querySelector('#devm .mbox').getBoundingClientRect(); return [...document.querySelectorAll('#devs .dev,#supQ,#supGo,#supOut')].every(e=>{ const r=e.getBoundingClientRect(); return r.left>=m.left-1 && r.right<=m.right+1 && getComputedStyle(e).borderTopLeftRadius==='0px' }) }"); ok('niente esce dalla finestra, niente angoli tondi', o)
    ok('nessun errore nella pagina', not err, err); b.close()
os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
print('TUTTO BENE' if not KO else f'{len(KO)} NON VANNO: ' + ' · '.join(KO)); sys.stdout.flush(); os._exit(1 if KO else 0)
