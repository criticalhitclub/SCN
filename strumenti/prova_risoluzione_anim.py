"""SCN - PROVA DELLA RISOLUZIONE DEI FOGLI DI ANIMATION (5.34) (strumento di sviluppo, non serve per usare il programma).

VERI: tre fogli (scansioni a 150 dpi, 12 disegni l'uno, celle di circa 58 x 58 mm). FINTI: lo scanner, coi suoi passi dichiarati, e le passate sopra i 150 dpi: sono gli stessi
fogli INGRANDITI dal programma di prova, non scansioni a 600 dpi. Qui si contano pixel, dpi e fotogrammi, non il dettaglio. Archivio provvisorio.
  a. PREVIEW e poi SCAN FRAME: 12 fotogrammi alla misura migliore
  b. SCAN FRAME senza PREVIEW: piccoli, con la proposta; il tasto li rifa' al loro posto, un passo solo indietro; il foglio dopo e' gia' grande
  c. le scelte di Resolution: quelle dello scanner; quella scelta e' la passata dopo; "fogli da scansionare di nuovo" e RESCAN; la riga di EXPORT (Playwright)
  d. uno scanner che si ferma a 300, e un vetro cosi' grande che a 600 dpi passa i 40 megapixel          e. stop motion senza griglia: come prima; una misura scelta resta quella

  python strumenti/prova_risoluzione_anim.py [cartella coi fogli] [cartella per le schermate]        esce con 1 se una prova non passa"""
import sys, os, glob, json, shutil, socket, subprocess, tempfile, time, urllib.request, urllib.parse
from dove import PROG as ROOT
sys.dont_write_bytecode = True; KO = []; QUI = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else '/tmp/griglia3'; SHOT = sys.argv[2] if len(sys.argv) > 2 else ''
FILE = [os.path.join(QUI, f'foglio{i}.png') for i in (1, 2, 3)]
for f in FILE:
    if not os.path.isfile(f): print('manca ' + f); raise SystemExit(1)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def tenta(cosa, fa):
    try: return fa()
    except Exception as e:
        import traceback; traceback.print_exc(); ok(cosa, False, f'{type(e).__name__}: {str(e)[:300]}')


TMP = tempfile.mkdtemp(prefix='scn_ris_')
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b != 'log.txt': shutil.copy(f, TMP)
    elif b in ('rullini', 'lingue', 'temi', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
os.chdir(TMP); sys.path.insert(0, TMP)
import numpy as np, cv2
import animazione as AN, griglia as GR
S = [cv2.imread(f) for f in FILE]; GRANDE = np.full((2480, 1754, 3), 250, np.uint8); GRANDE[:S[0].shape[0], :S[0].shape[1]] = S[0]          # un vetro A3, col foglio in un angolo

s_ = socket.socket(); s_.bind(('127.0.0.1', 0)); PORTA = s_.getsockname()[1]; s_.close(); U = f'http://127.0.0.1:{PORTA}'; VETRO = os.path.join(TMP, 'vetro_finto.png'); PASSATE = os.path.join(TMP, 'passate.txt')
AVVIO = f"""import sys,os
os.chdir({TMP!r}); sys.path.insert(0,{TMP!r}); s=open('server.py',encoding='utf-8').read()
for a,b in (('_probe = probe_ports()','_probe = {{}}'),('def watchdog():','def watchdog():\\n    return'),('PORT = 8765','PORT = {PORTA}'),('core.CUTPOOL.start()','pass'),('flush_reports()), daemon=True).start()','None), daemon=True).start()'),
            ('check_update()), daemon=True).start()','None), daemon=True).start()'),('core.ocr.ensure(core.log_line), core.engine.ensure_orient_model(core.log_line)','None, None')):
    assert a in s,a
    s=s.replace(a,b)
import cv2, core
def finta(w, dpi, x=0., y=0., ww=0., h=0., path=None, color=True, backend=None):
    im=cv2.imread({VETRO!r}); im=im if dpi==150 else cv2.resize(im,None,fx=dpi/150,fy=dpi/150,interpolation=cv2.INTER_AREA if dpi<150 else cv2.INTER_CUBIC)
    open({PASSATE!r},'a').write(str(dpi)+chr(10)); return im[round(y*dpi):round((y+h)*dpi),round(x*dpi):round((x+ww)*dpi)].copy() if ww else im
core.Worker.scan=finta
core.save_state(dict(core.load_state(), scanner_info={{'name': 'Finto', 'resolutions': PASSI, 'ottica': PASSI[-1]}}))
sys.argv=['server.py','--no-window']; exec(compile(s,'server.py','exec'),{{'__name__':'__main__','__file__':os.path.join({TMP!r},'server.py')}})"""
P = None


def aspetta(fa, t=120):
    t0 = time.time()
    while time.time() - t0 < t:
        r = fa()
        if r: return r
        time.sleep(.1)
def su(passi):
    """se un altro SCN di prova tiene il posto si riprova dopo un po'"""
    global P
    for _ in range(8):
        P = subprocess.Popen([sys.executable, '-B', '-c', f'PASSI = {passi!r}\n' + AVVIO], stdout=open(os.path.join(TMP, 'srv.txt'), 'a'), stderr=subprocess.STDOUT)
        def va():
            try: return json.load(urllib.request.urlopen(U + '/api/ping', timeout=2))['ready']
            except OSError: return P.poll() is not None and 'morto'
        if aspetta(va, 45) is True: return
        giu(); time.sleep(20)
    print(open(os.path.join(TMP, 'srv.txt')).read()[-3000:]); raise SystemExit('il server non parte')
def giu():
    try: P.kill(); P.wait()
    except Exception: pass
def api(action, **k): return json.load(urllib.request.urlopen(urllib.request.Request(U + '/api/anim', json.dumps(dict(k, action=action)).encode(), {'Content-Type': 'application/json'}), timeout=120))
def tutto(n): return json.load(urllib.request.urlopen(U + '/api/anim?nome=' + urllib.parse.quote(n), timeout=60))['anim']
def server(): return json.load(urllib.request.urlopen(U + '/api/state', timeout=30))
def fermo(): time.sleep(.4); return aspetta(lambda: not server()['busy'])
def posa(im): cv2.imwrite(VETRO, im)
def scansiona(n, **k): r = api('scansiona', nome=n, **k); assert r['ok'], r; fermo(); return tutto(n)
def anteprima(n): r = api('anteprima', nome=n); assert r['ok'], r; fermo(); return tutto(n)
def nuova(n, **k): n = api('nuova', nome=n)['anim']['nome']; api('imposta', nome=n, taglio=False, **k); return n
def ultima(): return int(open(PASSATE).read().split()[-1])
def passate(): return len(open(PASSATE).read().split())
def K(st): return [x['k'] for x in st['frames']]
def FF(st): return [x['f'].split('_')[0] for x in st['frames']]
def misure(n, st=None): return [cv2.imread(os.path.join(TMP, 'SCANS', 'animations', n, 'frames', f + '.png')).shape[1::-1] for f in FF(st or tutto(n))]
def attesa(st, d): return [max(64, int((v / 25.4 * d + .02) / 2 + 1e-6) * 2) for v in GR.cella(st['campo'], st['griglia'])]


def a():
    print('a. PREVIEW e poi SCAN FRAME'); posa(S[0]); n = nuova('Con preview'); st = anteprima(n); ok('la griglia c\'e\' gia\', e il fotogramma e\' quello di una passata a 600 dpi', st['griglia'] and st['px'] == attesa(st, 600) and min(st['px']) > 1300 and not st['frames'], st['px'])
    st = scansiona(n); m = misure(n, st); ok('SCAN FRAME: 12 fotogrammi, a 600 dpi, grandi', len(m) == 12 and ultima() == 600 and set(m) == {tuple(st['px'])} and st['piccoli'] == 0, (ultima(), m[0])); posa(S[1]); st = scansiona(n, dopo=K(st)[-1]); m = misure(n, st); ok('il foglio dopo: uguale', len(m) == 24 and ultima() == 600 and len(set(m)) == 1, m[-1]); return n


def b():
    print('b. SCAN FRAME senza PREVIEW'); posa(S[0]); n = nuova('Senza preview'); q = passate(); st = scansiona(n); k0, f0 = K(st), FF(st); m = misure(n, st); ok('12 fotogrammi piccoli, una passata sola: la seconda non parte da sola', len(m) == 12 and max(m[0]) < 350 and passate() == q + 1 and ultima() == 150, (m[0], ultima()))
    ok('ma la misura dell\'animazione e\' gia\' quella grande', st['px'] == attesa(st, 600) and st['piccoli'] == 12 and all(0 <= p - q <= 2 for p, q in zip((st['pw'], st['ph']), m[0])), (st['px'], st['pw']))
    st = scansiona(n, al_posto=k0[0]); m = misure(n, st); ok('il tasto (RESCAN di quel foglio): gli stessi 12, al loro posto, grandi', K(st) == k0 and not set(FF(st)) & set(f0) and set(m) == {tuple(st['px'])} and st['piccoli'] == 0 and ultima() == 600, m[0])
    r = api('annulla', nome=n); ok('un UNDO solo: quelli piccoli', r['passo']['cosa'] == 'rescan' and FF(r['anim']) == f0 and max(misure(n, r['anim'])[0]) < 350); r = api('rifai', nome=n); ok('REDO', misure(n, r['anim']) == m); posa(S[1]); st = scansiona(n, dopo=k0[-1]); m = misure(n, st); ok('il foglio dopo e\' gia\' grande', len(m) == 24 and ultima() == 600 and set(m[12:]) == {tuple(st['px'])}, m[-1])
    z = nuova('Un fotogramma'); posa(S[0]); scansiona(z); api('annulla', nome=z); st = tutto(z); ok('UNDO della divisione: il foglio intero, con la misura di prima', len(st['frames']) == 1 and st['px'] is None and st['griglia'] is None and (st['w'], st['h']) == (1276, 1756), (st['w'], st['h']))


def finestra():
    print('c. la finestra')
    try: from playwright.sync_api import sync_playwright
    except ImportError: print('  SALTATE: manca Playwright'); return
    SHOT and os.makedirs(SHOT, exist_ok=True); n = nuova('Finestra'); posa(S[0]); err = []
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1600, 'height': 1000}); pg.on('pageerror', lambda e: err.append(str(e))); pg.add_init_script("localStorage.setItem('scn_lang','en');localStorage.setItem('scn_job','anim')"); T = lambda q: ' '.join(pg.inner_text(q).split()); foto = lambda f: SHOT and pg.screenshot(path=os.path.join(SHOT, f + '.png'))
        def libera(): fermo(); pg.wait_for_timeout(1200)
        def menu(): pg.click('#anFmtB'); pg.wait_for_timeout(250); return [' '.join(x.split()) for x in pg.locator('#anFmt button').all_inner_texts()]
        api('apri', nome=n); pg.goto(U + '/'); pg.wait_for_timeout(3500); pg.keyboard.press('Escape'); pg.wait_for_timeout(300); L = menu(); ok('senza griglia: le misure pronte di sempre', L[:3] == ['Whole glass {} × {}'.format(*tutto(n)['px0']), '16:9 1920 × 1080', '9:16 1080 × 1920'], L[:3]); pg.click('#anFmtB'); pg.click('#kScan'); aspetta(lambda: pg.is_visible('#anBarR'), 60); libera()
        w = '{} × {}'.format(*tutto(n)['px']); ok('la barra: undo, un fotogramma solo, e scansiona di nuovo', T('#anBarN') == 'This sheet became 12 frames' and pg.is_visible('#anBarU') and T('#anBarK') == 'keep it as one frame' and T('#anBarR') == f'scan again at 600 dpi → {w} px', T('#anBarR')); ok('  sta tutta nella sua riga', pg.evaluate("$('#anBar').scrollWidth<=$('#anBar').clientWidth+1&&$('#anBar').offsetHeight<60")); largo = []
        for w_, h_ in ((1366, 768), (1280, 720), (1100, 700)): pg.set_viewport_size({'width': w_, 'height': h_}); pg.wait_for_timeout(350); largo.append(pg.evaluate("[...$('#anBar').children].every(x=>x.hidden||x.getBoundingClientRect().right<=$('#anBar').getBoundingClientRect().right+1&&x.scrollWidth<=x.clientWidth+1)")); w_ == 1280 and foto('2b_barra_1280')
        pg.set_viewport_size({'width': 1600, 'height': 1000}); pg.wait_for_timeout(400); ok('  e in finestre piu\' piccole', all(largo), largo); ok('  un foglio solo: quali fotogrammi', T('#anSizeN') == '1 sheet to scan again · frames 1–12', T('#anSizeN')); ok('  il messaggio in alto', 'Keep the sheet there for a 600 dpi scan.' in pg.inner_text('body')); foto('2_barra'); q = passate()
        pg.click('#anExp') if pg.locator('#anExp').count() else pg.evaluate('anxApri()'); pg.wait_for_timeout(500); piccola = '{pw} × {ph}'.format(**tutto(n)); pg.fill('#anxRW', '900'); pg.press('#anxRW', 'Enter'); pg.wait_for_timeout(200); ok('EXPORT: come averne di piu\', con la misura gia\' alzata', T('#anxRP') == f'the animation is {piccola} px: a file is never larger · for more: RESCAN its sheets', T('#anxRP')); pg.click('#anxX')
        pg.click('#anBarR'); aspetta(lambda: passate() > q, 20); libera(); st = tutto(n); ok('il tasto: 12 fotogrammi grandi al loro posto', len(st['frames']) == 12 and set(misure(n)) == {tuple(st['px'])} and passate() == q + 1 and not pg.is_visible('#anBar'), misure(n)[0])
        # le scelte
        L = menu(); at = [f'{d} dpi ' + '{} × {} px'.format(*attesa(st, d)) for d in (600, 300, 150, 75)]; ok('le scelte sono i passi dello scanner, dalla migliore, poi Custom', L == at + ['Custom type the width or the height'], L); ok('  quella di adesso e\' la prima', T('#anFmt .on').startswith('600 dpi')); foto('1_scelte'); pg.click('#anFmt [data-d="150"]'); pg.wait_for_timeout(700); st = tutto(n); m = attesa(st, 150)
        ok('scelta 150: la misura, la riga e il tasto', st['px'] == m and T('#anFmtB').startswith('150 dpi') and T('#anVer') == '12 frames of 58 × 58 mm · scanned at 150 dpi → {} × {} px each'.format(*m) and '150 dpi' in T('#kScanSub'), T('#anVer'))
        # tre fogli piccoli (il primo, grande, si tiene: la misura adesso e' 150)
        for i in (1, 2): posa(S[i]); pg.keyboard.press('End'); pg.click('#kScan'); libera()
        st = tutto(n); ok('due fogli a 150', len(st['frames']) == 36 and ultima() == 150 and st['piccoli'] == 0 and not pg.is_visible('#anSheet') and T('#anSizeN') == '', len(st['frames'])); pg.evaluate('anxApri()'); pg.wait_for_timeout(400); piccola = '{pw} × {ph}'.format(**st); pg.fill('#anxRW', '900'); pg.press('#anxRW', 'Enter'); pg.wait_for_timeout(200); ok('EXPORT: come averne di piu\'', T('#anxRP') == f'the animation is {piccola} px: a file is never larger · for more: raise Resolution, then RESCAN', T('#anxRP')); foto('4_export'); pg.click('#anxX')
        menu(); pg.click('#anFmt [data-d="600"]'); pg.wait_for_timeout(700); pg.keyboard.press('Home'); pg.wait_for_timeout(300); ok('alzata: due fogli da rifare; scelto un fotogramma a posto, dice il prossimo', T('#anSizeN') == '2 sheets to scan again · next: sheet 2 of 3, frames 13–24' and pg.is_visible('#anSheet'), T('#anSizeN')); foto('3b_prossimo'); pg.click('#anSheet'); pg.wait_for_timeout(300); ok('il tasto porta li\'', pg.evaluate('anI(AN.cur)') == 12 and T('#anSizeN') == '2 sheets to scan again · sheet 2 of 3: frames 13–24' and not pg.is_visible('#anSheet'), T('#anSizeN')); foto('3_da_rifare')
        prima = tutto(n); posa(S[1]); pg.click('#kAnRe'); libera(); st = tutto(n); m = misure(n, st); ok('RESCAN: tutte le celle di quel foglio, alla misura nuova; le altre non si toccano', K(st) == K(prima) and FF(st)[:12] == FF(prima)[:12] and FF(st)[24:] == FF(prima)[24:] and set(m[:24]) == {tuple(st['px'])} and max(m[24]) < 350 and ultima() == 600, (m[12], m[24])); ok('  e il conto scende', T('#anSizeN') == '1 sheet to scan again · next: sheet 3 of 3, frames 25–36', T('#anSizeN'))
        pg.click('#anSheet'); posa(S[2]); pg.click('#kAnRe'); libera(); st = tutto(n); ok('l\'ultimo: tutti grandi, niente avviso', set(misure(n, st)) == {tuple(st['px'])} and st['piccoli'] == 0 and T('#anSizeN') == '' and not pg.is_visible('#anSheet')); pg.evaluate('anxApri()'); pg.wait_for_timeout(300); pg.fill('#anxRW', '5000'); pg.press('#anxRW', 'Enter'); pg.wait_for_timeout(200); ok('EXPORT: al meglio dello scanner, la riga di sempre', T('#anxRP').endswith('a file is never larger'), T('#anxRP')); pg.click('#anxX')
        # la misura scritta a mano: come prima
        pg.fill('#anW', '800'); pg.press('#anW', 'Enter'); pg.wait_for_timeout(700); st = tutto(n); ok('scritta a mano: Custom, 800, la passata che basta', st['px'][0] == 800 and T('#anFmtB').startswith('Custom') and 'scanned at 600 dpi → 800 ×' in T('#anVer'), T('#anVer')); menu(); pg.click('#anFmt [data-c]'); pg.wait_for_timeout(200); ok('Custom porta alla larghezza', pg.evaluate("document.activeElement.id") == 'anW')
        pg.fill('#anW', '3000'); pg.press('#anW', 'Enter'); pg.wait_for_timeout(700); ok('piu\' di quello che lo scanner da\': lo dice, e non manda a rifare niente', 'never enlarged' in T('#anVer') and T('#anSizeN') == '36 frames are smaller' and not pg.is_visible('#anSheet'), (T('#anVer'), T('#anSizeN'))); ok('nessun errore nella pagina', not err, err[:3]); b.close()


def d300():
    print('d. uno scanner da 75, 150, 300'); posa(S[0]); n = nuova('Trecento'); st = scansiona(n); ok('senza PREVIEW: piccoli, la misura e\' quella a 300', max(misure(n)[0]) < 350 and st['px'] == attesa(st, 300), st['px']); st = scansiona(n, al_posto=K(st)[5]); ok('di nuovo: a 300', ultima() == 300 and set(misure(n)) == {tuple(st['px'])} and st['piccoli'] == 0, misure(n)[0]); ok('un passo che questo scanner non ha: rifiutato', not api('imposta', nome=n, passo=600)['ok'] and api('imposta', nome=n, passo=75)['anim']['px'] == attesa(st, 75))


def grande():
    print('d. un vetro A3: a 600 dpi sarebbero 70 megapixel'); posa(GRANDE); n = nuova('Grande'); st = anteprima(n); ok('la griglia si prende i 300', st['griglia'] and st['px'] == attesa(st, 300), (st['px'], st['vetro'])); st = scansiona(n); ok('e la passata pure', len(st['frames']) == 12 and ultima() == 300 and set(misure(n)) == {tuple(st['px'])}, misure(n)[0]); ok('600 non si puo\' scegliere', not api('imposta', nome=n, passo=600)['ok'])


def normale():
    print('e. senza griglia, e con una misura scelta'); im = cv2.GaussianBlur(np.random.default_rng(5).integers(200, 256, (1755, 1276, 3), np.uint8), (0, 0), 3); cv2.circle(im, (600, 800), 200, (40, 60, 90), -1); posa(im); n = nuova('Normale'); st = scansiona(n); st = scansiona(n); f = [cv2.imread(os.path.join(TMP, 'SCANS', 'animations', n, 'frames', x + '.png')) for x in FF(st)]
    ok('stop motion: il vetro intero a 150 dpi, i pixel della passata', len(f) == 2 and all(np.array_equal(x, im) for x in f) and ultima() == 150 and st['px'] is None and (st['w'], st['h']) == (1276, 1756) and not any({'g', 'gd'} & set(x) for x in st['file'].values())); ok('  "passo" senza griglia: rifiutato', not api('imposta', nome=n, passo=600)['ok'])
    posa(S[0]); n = nuova('Scelta', dpi=150); st = anteprima(n); ok('150 dpi scelti prima: la griglia resta a 150', st['griglia'] and st['px'] == attesa(st, 150), st['px']); n = nuova('Scelta px'); api('imposta', nome=n, px=[800, 800]); t = api('trova', nome=n) if tutto(n)['gv'] else None; st = api('imposta', nome=n, griglia={'c': 3, 'r': 4, 'gx': 4, 'gy': 4, 'm': 0, 'v': 'righe'}, campo=[12, 15, 186, 262])['anim']; ok('una misura scritta prima: il lato lungo resta quello', max(st['px']) == 800, st['px'])


try:
    su([75, 150, 300, 600]); [tenta(f.__name__, f) for f in (a, b, finestra, normale)]; giu()
    su([75, 150, 300]); tenta('300', d300); giu(); su([75, 150, 300, 600]); tenta('grande', grande)
finally:
    giu(); os.chdir('/'); shutil.rmtree(TMP, ignore_errors=True)
print('\nTUTTO BENE' if not KO else f'\n{len(KO)} NON VANNO: ' + ' · '.join(KO)); sys.exit(1 if KO else 0)
