"""SCN - PROVA DEI DRIVER SU OGNI SISTEMA (5.34) (strumento di sviluppo, non serve per usare il programma).

Fuori da Windows il driver di Windows non si prova mai: ne' WIA, ne' il riavvio del servizio, ne' il ponte TWAIN a 32 bit. Un processo
per sistema, che crede di essere su Mac, su Linux o su Windows; i programmi che SCN lancerebbe si segnano e non partono.

  python strumenti/prova_sistemi.py      esce con 1 se una prova non passa (su Linux o Mac)"""
import sys, os, glob, json, shutil, subprocess, tempfile, time
from dove import PROG as ROOT   # (5.34)

if len(sys.argv) > 1:                                        # il figlio: python prova_sistemi.py <sistema> <cartella>
    chi, TMP = sys.argv[1:3]; os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
    import numpy, cv2, PIL.Image, webbrowser, urllib.request, http.server, multiprocessing.connection, asyncio, uuid, platform                 # prima di cambiare nome al sistema
    if chi != 'win': sys.platform = {'mac': 'darwin', 'linux': 'linux'}[chi]
    import core, engine
    class Nt:
        name = 'nt'
        def __getattr__(self, k): return getattr(os, k)
    if chi == 'win': core.os = Nt()
    lanciati = []; vera = subprocess.run
    def run(a, *r, **k): lanciati.append([os.path.basename(str(x)) for x in (a if isinstance(a, list) else [a])][:3]); raise FileNotFoundError(a[0])
    subprocess.run = run; subprocess.Popen = run; time.sleep = lambda s: None
    out = {'serie': core.driver_serie() if hasattr(core, 'driver_serie') else core.CFG['backend'], 'cfg': core.CFG['backend']}
    if chi != 'win':
        import server; out['hub'] = dict(server.HUB.state['scanner']); out['cfg_hub'] = core.CFG['backend']; import scanners
        import queue; w = core.Worker(queue.Queue()); h = core.Health(lambda *a: None); w.health = h
        def prova(f):
            try: return f()
            except Exception as e: return f'{type(e).__name__}: {e}'
        core.CFG.clear(); core.CFG.update(backend='wia', id=None, name='')
        h._svc_t = time.time(); out['salute'] = prova(lambda: h.check(force=True)); w.needs_reset = True
        out['passi'] = [str(prova(f)) for f in (core.restart_wia, core.restart_epson_service, core.setup_always_on, core.ensure_py32, core.wia_state, w.reset_scanner, w.reset_scanner, w.preflight, w._other_drivers)]
        out['needs_reset'] = w.needs_reset; out['py32'] = os.path.exists(os.path.join(TMP, 'py32')); out['lanciati'] = lanciati
        out['ps1'] = glob.glob(os.path.join(TMP, '*.ps1'))
        def passate(ecc, **k):                               # la passata finta fallisce sempre: quante prove, quante attese, che cosa si dice
            q = queue.Queue(); w = core.Worker(q); n = []; dorme = []; w.last_ok = 9e9; w._fallback_folder = lambda: False; core.CFG.clear(); core.CFG.update(backend=out['serie'], id='x', name='V37')
            def una(*a, **kk): n.append(1); raise ecc
            w._scan_once = una; vero = time.sleep; time.sleep = dorme.append
            try: e = prova(lambda: w.scan(100, 1, 1, 2, 2, **k))
            finally: time.sleep = vero
            return dict(passate=len(n), attese=dorme, e=e, detto=[k.get('text') for _, k in [q.get() for _ in range(q.qsize())]])
        out['giri'] = [passate(x) for x in (engine.ScannerBusy('boh'), core.ScanTimeout(), core.ScannerMissing(''), core.ScanFailed('boh'))] if hasattr(core, 'driver_serie') else []
        core.CFG.clear(); core.CFG.update(backend=out['serie'], id='x', name='V37'); q = queue.Queue(); w = core.Worker(q); subprocess.Popen = lambda *a, **k: type('P', (), dict(returncode=4, poll=lambda s: 4))()      # l'alimentatore: lo scanner non si vede
        out['alimentatore'] = prova(lambda: w._feeder_pass(300, True, False, 0, os.path.join(TMP, 'pag'))); subprocess.Popen = run
        st = ['scollegato', 'sconosciuto']; w.health = type('H', (), dict(check=lambda s, force=False: st.pop(0)))(); w._wait_warm(); out['aspetto'] = [k.get('text') for _, k in [q.get() for _ in range(q.qsize())]]
        scanners.list_sane = scanners.list_pub = lambda *a, **k: []
        out['apri'] = [prova(lambda b=b: scanners.open_scanner(b, None)) for b in ('wia', 'twain', 'wia-film', 'ica', 'sane')]
        tutti = [{'backend': 'wsd', 'id': 'r', 'name': 'rete'}, {'backend': 'ica', 'id': 'uno', 'name': 'V37'}]; scanners.list_pub = lambda *a, **k: tutti
        scanners.PubScanner = lambda b, i, log=None: (b, i); out['primo'] = prova(lambda: scanners.open_scanner('ica', None))
        subprocess.run = vera
    with open(core.LOG, encoding='utf-8') as fh: out['log'] = [x[21:].strip() for x in fh if x[:2] == '20']
    print('ESITO ' + json.dumps(out)); sys.stdout.flush(); os._exit(0)

KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def giro(chi, salvato=None):
    base = tempfile.mkdtemp(prefix='scn_sistemi_'); app = os.path.join(base, 'app'); os.makedirs(app)
    for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, app)
    if salvato:
        c = "import core; st = core.load_state(); st['scanner'] = %r; st['setup_done'] = True; core.save_state(st)" % (salvato,)
        subprocess.run([sys.executable, '-B', '-c', c], cwd=app, check=True)
    r = subprocess.run([sys.executable, os.path.abspath(__file__), chi, app], capture_output=True, text=True, timeout=120); shutil.rmtree(base, ignore_errors=True)
    e = [x for x in r.stdout.splitlines() if x.startswith('ESITO ')]
    return json.loads(e[-1][6:]) if e else sys.exit('il figlio non ha risposto: ' + r.stdout[-800:] + r.stderr[-1500:])


for chi, serie, nome in (('mac', 'ica', 'macOS'), ('linux', 'sane', 'Linux')):
    print(nome.upper()); r = giro(chi, {'backend': 'wia', 'id': None, 'name': ''})
    ok(f'di serie {serie}, non WIA', r['serie'] == r['cfg'] == serie, r['cfg'])
    ok('il WIA di serie salvato dalle versioni di prima si corregge', r['hub'] == {'backend': serie, 'id': None, 'name': ''} and r['cfg_hub'] == serie, r['hub'])
    w = [x for x in r['lanciati'] if x[0] in ('sc', 'powershell', 'python.exe', 'taskkill', 'tasklist', 'powercfg')]; ok('sc, powershell, python a 32 bit: mai lanciati', not w, w)
    ok('niente py32, niente script di Windows', not r['py32'] and not r['ps1']); ok('nessun riavvio in sospeso', r['needs_reset'] is False)
    ok('restano le righe nel registro, una volta sola', all(sum(k in x for x in r['log']) == 1 for k in ('riavvio del servizio scanner: solo su Windows', 'ponte TWAIN a 32 bit: solo su Windows', 'riavvio dei servizi Epson: solo su Windows')),
       [x for x in r['log'] if 'solo su' in x])
    ok('nel registro non c\'e\' win32com', not any('win32com' in x for x in r['log']))
    ok('un WIA chiesto lo stesso: si ferma subito e dice cosa fare', all(x.startswith('ScannerNeedsUser: WIA and TWAIN') for x in r['apri'][:3]), r['apri'][0])
    ok('nessuno scelto e nessuno trovato: lo dice', all(x.startswith('ScannerNeedsUser: No scanner is chosen') for x in r['apri'][3:]), r['apri'][3:])
    ok('nessuno scelto, uno collegato: si usa quello', r['primo'] == ['ica', 'uno'], r['primo'])
    g = r['giri']; ok('occupato, bloccato, sparito, in errore: tre passate, mai piu\' di 10 secondi di attese', [x['passate'] for x in g] == [3] * 4 and all(sum(x['attese']) <= 10 for x in g), [(x['passate'], x['attese']) for x in g])
    ok('  il messaggio finale: niente reset ne\' TWAIN, dice SCANNER e FOLDER', all(all(k in x['e'] for k in ('SCANNER', 'SEARCH AGAIN', 'FOLDER')) and not any(k in x['e'] for k in ('reset', 'TWAIN', 'Windows')) for x in g), g[0]['e'])
    ok('  neanche mentre si riprova', not any(k in str(x['detto']) for x in g for k in ('reset', 'restarting', 'TWAIN', 'Windows')), g[0]['detto'])
    ok('alimentatore e accensione: lo scanner non si vede, e non si parla di Windows', 'SCN cannot see the scanner' in r['alimentatore'] and len(r['aspetto']) == 1 and 'Windows' not in str([r['alimentatore'], r['aspetto']]), [r['alimentatore'], r['aspetto']])
    r = giro(chi, {'backend': 'escl', 'id': 'http://10.0.0.2/eSCL', 'name': 'Rete'}); ok('uno scanner scelto resta quello', r['hub']['backend'] == 'escl' and r['hub']['name'] == 'Rete')
    r = giro(chi); ok('primo avvio, senza impostazioni', r['hub'] == {'backend': serie, 'id': None, 'name': ''}, r['hub'])
print('WINDOWS'); r = giro('win'); ok('di serie resta WIA', r['serie'] == 'wia', r['serie'])
print('TUTTO BENE' if not KO else 'NON VA: ' + '; '.join(KO)); sys.exit(1 if KO else 0)
