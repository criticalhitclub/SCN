"""SCN - PROVA DELLA FINESTRA EDIT (5.34) (strumento di sviluppo, non serve per usare il programma).

Con scansioni vere, mai immagini finte: la cartella delle foto (PNG) e' SCN_FOTO, se no /tmp/demo/foto; senza foto la prova si salta e lo dice.
Il programma si copia in una cartella provvisoria con un archivio suo, e il server si avvia su una porta libera: l'archivio di chi lancia la prova
non si tocca. La pagina si prova con Playwright; se manca, le prove della pagina si saltano.
  1. "noise and sharpness": il riquadro ai pixel veri si riempie aprendo la sezione, senza toccare altro
  2. "film look": i provini hanno i colori veri dei rullini, non aspettano la polvere, e riaprire l'elenco non chiede niente
  3. il tasto SHOW / HIDE CHANGES non c'e' piu'; "\\" = prima / dopo risponde anche dopo aver mosso un cursore
  4. nessun tasto in basso colora la foto; i provini seguono luce e colore; una foto chiusa non lascia niente a quella dopo

  python strumenti/prova_edit.py        esce con 1 se una prova non passa"""
import sys, os, glob, json, shutil, socket, subprocess, tempfile, threading, time, urllib.request
from dove import PROG as ROOT   # (5.34)
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


FOTO = os.environ.get('SCN_FOTO') or '/tmp/demo/foto'
veri = sorted((f for f in glob.glob(os.path.join(FOTO, '*.png'))), key=os.path.getsize)
if len(veri) < 2: print(f'SALTATA: servono almeno due scansioni vere (PNG) in {FOTO}: scegli la cartella con SCN_FOTO'); sys.exit(0)
TMP = tempfile.mkdtemp(prefix='scn_edit_')
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b != 'log.txt': shutil.copy(f, TMP)      # non il registro di prima: qui si guarda solo quello di questa prova
    elif b in ('rullini', 'lingue', 'temi', 'modelli', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np, cv2
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
import core, engine, esperto, lut

A, B = 'CS_0001', 'CS_0002'


def archivio():
    """due foto vere passate dalla strada della scansione (polvere e restauro)"""
    for d in (core.DIR_PRONTE, core.DIR_ORIG, core.DIR_MINI): os.makedirs(d, exist_ok=True)
    core.QUALITY.update(polvere=True, restauro=True); grandi = [f for f in veri if min(Image.open(f).size) >= 1500] or veri
    for n, f in ((A, grandi[0]), (B, grandi[-1])):
        g, a = cv2.imread(f), None; a = np.full(g.shape[:2], 255, np.uint8); a[:40, :40] = 0
        r, s = core.restore_now(n, g, None, a, 600); engine.save_png(os.path.join(core.DIR_PRONTE, n + '.png'), r, a, 600); print(f'     {n}: {os.path.basename(f)} {g.shape[1]}x{g.shape[0]} · {s}')
    core._EXTRAS.shutdown(wait=True)


def prova_provini():
    print('1. i provini dei rullini, nel programma')
    nomi = [x for g in lut.elenco() for x in g['nomi']]; e = {'esperto': esperto.base()}; core.rest_try(B, e, 1200, {}); L = core._RC['L']
    f = core.rest_provini(B, e, nomi); ok('un provino per ogni rullino', set(f) == set(nomi) and all(v.startswith('data:image/jpeg') for v in f.values()), len(f))
    import base64
    leggi = lambda s: cv2.imdecode(np.frombuffer(base64.b64decode(s.split(',')[1]), np.uint8), 1).astype(float)
    H, W = L['g'].shape[:2]; k = 170 / max(H, W); rf = cv2.resize(core._RC['rf'], (round(W * k), round(H * k)), interpolation=cv2.INTER_AREA); m = cv2.resize(L['a'], (rf.shape[1], rf.shape[0]), interpolation=cv2.INTER_AREA) > 254
    d = {n: float(np.abs(leggi(f[n]) - esperto.a8(lut.applica(esperto.a16(rf), n, 100, lut.spazio())))[m].mean()) for n in nomi}; p = max(d, key=d.get)
    ok('i colori sono quelli del rullino (anche del JPEG: meno di 6 su 255 di media)', d[p] < 6, f'peggiore {p}: {d[p]:.2f}')
    pr = threading.Event(); via = threading.Event()
    def occupa():                                               # l'anteprima al lavoro: tiene _RC_LOCK, e la foto di partenza e' gia' letta
        with core._RC_LOCK: pr.set(); via.wait(20)
    threading.Thread(target=occupa, daemon=True).start(); pr.wait(); r = []
    q = {'esperto': esperto.base(), 'reg': {'espo': .5}}; t = threading.Thread(target=lambda: r.append(core.rest_provini(B, q, nomi)), daemon=True); t0 = time.time(); t.start(); t.join(8); fatto = bool(r); s = time.time() - t0; via.set(); t.join(20); core._RC.clear()
    ok('i provini non aspettano che l\'anteprima abbia finito', fatto, f'{s:.2f} s' if fatto else 'fermi')


AVVIA = '''
import sys, os
d, porta = sys.argv[1], sys.argv[2]; os.chdir(d); sys.path.insert(0, d); sys.dont_write_bytecode = True
s = open(d + '/server.py', encoding='utf-8').read()
for a, b in (('_probe = probe_ports()', '_probe = {}'), ('def watchdog():', 'def watchdog():\\n    return'), ('PORT = 8765', 'PORT = ' + porta), ('flush_reports()), daemon=True).start()', 'None), daemon=True).start()'),
             ('check_update()), daemon=True).start()', 'None), daemon=True).start()'), ('core.ocr.ensure(core.log_line), core.engine.ensure_orient_model(core.log_line)', 'None, None')):
    assert a in s, a
    s = s.replace(a, b)
sys.argv = [d + '/server.py', '--no-window']; exec(compile(s, d + '/server.py', 'exec'), {'__name__': '__main__', '__file__': d + '/server.py'})
'''


def libera():
    for p in range(8781, 8799):
        with socket.socket() as s:
            if s.connect_ex(('127.0.0.1', p)): return p
    raise RuntimeError('nessuna porta libera')


COLORE = '''async i=>{ const c=document.createElement('canvas'), g=c.getContext('2d',{willReadFrequently:true}); await i.decode().catch(()=>0); c.width=60; c.height=60; g.drawImage(i,0,0,60,60); const d=g.getImageData(0,0,60,60).data; let r=0,v=0,b=0;
 for(let k=0;k<d.length;k+=4){ r+=d[k]; v+=d[k+1]; b+=d[k+2] } return [r,v,b].map(x=>Math.round(x/3600)) }'''


def prova_pagina():
    print('2. la finestra')
    try: from playwright.sync_api import sync_playwright
    except ImportError: print('  SALTATE: manca Playwright (pip install playwright), le prove della pagina non si fanno'); return
    porta = libera(); sv = subprocess.Popen([sys.executable, '-c', AVVIA, TMP, str(porta)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); base = f'http://127.0.0.1:{porta}'
    post = lambda u, d: urllib.request.urlopen(urllib.request.Request(base + u, json.dumps(d).encode(), {'Content-Type': 'application/json'}), timeout=20).read()
    try:
        for _ in range(60):
            try: urllib.request.urlopen(base + '/', timeout=2).read(); break
            except OSError: time.sleep(.5)
        time.sleep(1); post('/api/scanner', {'backend': 'cartella', 'name': 'FOLDER'}); post('/api/setup_done', {})
        with sync_playwright() as p:
            try: br = p.chromium.launch()
            except Exception as e: print('  SALTATE: Playwright non ha il suo browser (playwright install chromium): ' + str(e).split('\n')[0][:80]); return
            for dsf, tema in ((1, 'light'), (1.5, 'dark'), (2, 'dark')): giro(br, base, dsf, tema)
            br.close()
    finally: sv.kill(); sv.wait()


def giro(br, base, dsf, tema):
    c = br.new_context(viewport={'width': 1600, 'height': 950}, device_scale_factor=dsf, color_scheme=tema); g = c.new_page(); err = []; req = []; T = f' (schermo {dsf}, {tema})'
    g.on('pageerror', lambda e: err.append(str(e))); g.on('request', lambda r: req.append((r.url.split('/', 3)[-1], r.post_data or '')) if r.method == 'POST' else None)
    g.add_init_script("localStorage.setItem('scn_lang','en')"); g.goto(base + '/'); g.wait_for_timeout(2500); g.keyboard.press('Escape'); g.evaluate("()=>document.querySelectorAll('.modal.on').forEach(x=>x.classList.remove('on'))")
    pronto = lambda: (g.wait_for_timeout(250), g.wait_for_function("()=>RP.name&&RP.last&&document.querySelector('#cmpBusy').hidden", timeout=60000))
    apri = lambda n: (g.evaluate("n=>{ RP.last=null; openCmp(n) }", n), pronto()); foto = lambda: g.locator('#cmpRest').evaluate(COLORE)
    BOX = "()=>{ const i=document.querySelector('#xpDetI'), b=i.getBoundingClientRect(), d=document.querySelector('#xpDet').getBoundingClientRect(); return !!i.getAttribute('src')&&i.complete&&i.naturalWidth>0&&b.width>=d.width-2&&b.height>=d.height-2 }"
    def arriva(js, ms=8000):
        try: g.wait_for_function(js, timeout=ms); return True
        except Exception: return False
    apri(A); g.click('#cmpSide [data-sec="xdetail"] .csh b'); ok('riquadro: aprendo la sezione si vede subito la foto' + T, arriva(BOX))
    v = g.evaluate("()=>document.querySelector('#xpDetI').src"); req.clear(); g.click('#xpDetP button'); b = g.locator('#cmpW').bounding_box(); g.mouse.click(b['x'] + b['width'] * .3, b['y'] + b['height'] * .3)
    ok('riquadro: VIEW HERE porta li\'' + T, arriva(f"()=>document.querySelector('#xpDetI').src.length>99&&document.querySelector('#xpDetI').src!=={json.dumps(v)}")); ok('riquadro: ... senza rifare l\'anteprima' + T, all('"solo"' in d for u, d in req if u == 'api/rest_try') and any(u == 'api/rest_try' for u, d in req))
    v = g.evaluate("()=>document.querySelector('#xpDetI').src"); g.evaluate("()=>{ const r=document.querySelector('#cmpSide [data-x=\"xnit\"] input[type=range]'); r.value=150; r.dispatchEvent(new Event('input',{bubbles:true})) }"); ok('riquadro: segue i cursori' + T, arriva(f"()=>document.querySelector('#xpDetI').src!=={json.dumps(v)}"))
    g.evaluate("()=>closeCmpNow()"); apri(B); ok('riquadro: sulla foto dopo, con la sezione gia\' aperta' + T, arriva(BOX))
    # tasti
    ok('il tasto SHOW / HIDE CHANGES non c\'e\'' + T, not g.evaluate("()=>[...document.querySelectorAll('#cmp button')].some(b=>/(show|hide) changes/i.test(b.textContent))"))
    g.evaluate("()=>cmpModeSet('after')"); g.locator('#cmpSide .rg[data-k="espo"] input[type=range]').scroll_into_view_if_needed(); g.click('#cmpSide .rg[data-k="espo"] input[type=range]'); pronto(); M = []
    for _ in range(2): g.keyboard.press('\\'); M.append(g.evaluate("()=>cmpMode"))
    ok('"\\" = prima / dopo, appena mosso un cursore' + T, M == ['before', 'after'], M); g.keyboard.press('3'); ok('1 2 3 rispondono' + T, g.evaluate("()=>cmpMode") == 'compare')
    # colori: carta che diventa bianca, poi ogni tasto in basso
    g.evaluate("()=>{ RP.p.esperto.livelli.m=[0,1,150,0,255]; rpChange() }"); pronto(); c0 = foto(); peggio = 0
    for i in range(g.locator('#cmp .mfoot .right button').count()):
        q = g.locator('#cmp .mfoot .right button').nth(i)
        if q.is_visible(): q.click(); g.wait_for_timeout(300); peggio = max(peggio, max(abs(x - y) for x, y in zip(foto(), c0))); q.click()
    ok('nessun tasto in basso cambia i colori della foto' + T, peggio <= 2, f'{c0} scarto {peggio}')
    # rullini
    PRONTI = "()=>{ const I=[...document.querySelectorAll('#xpLutG img[data-i]')]; return I.length>60&&I.every(i=>i.getAttribute('src')&&i.complete&&i.naturalWidth) }"
    t = time.time(); g.click('#xpLutB'); r = arriva(PRONTI, 20000); ok('rullini: tutti i provini, in meno di 2 secondi' + T, r and time.time() - t < 2, f'{time.time() - t:.2f} s'); g.click('#xpLutB'); g.wait_for_timeout(400); req.clear(); g.click('#xpLutB'); g.wait_for_timeout(500)
    ok('rullini: riaprire l\'elenco non chiede niente' + T, arriva(PRONTI, 1000) and not [u for u, d in req if u == 'api/lut'])
    v = g.evaluate("()=>document.querySelector('#xpLutG img').src"); g.evaluate("()=>{ RP.p.reg=Object.assign({},RP.p.reg,{espo:-1}); rpChange() }"); ok('rullini: elenco aperto, i provini seguono la luce' + T, arriva(f"()=>document.querySelector('#xpLutG img').src!=={json.dumps(v)}"))
    # la foto di prima non resta: una prova in viaggio, chiudi e apri un'altra
    g.evaluate("n=>{ RP.p.reg=Object.assign({},RP.p.reg,{espo:-2}); rpChange(); setTimeout(()=>{ closeCmpNow(); RP.last=null; openCmp(n) },40) }", A); pronto(); g.wait_for_timeout(800)
    s = g.evaluate("()=>[RP.name,RP.data.size.join(),RP.dirty,!!RP.p.esperto.lut,(RP.p.reg||{}).espo||0,JSON.stringify(RP.p.esperto.livelli.m)]"); W, H = Image.open(os.path.join(core.DIR_PRONTE, A + '.png')).size
    ok('chiusa a meta\' di una prova, la foto dopo e\' pulita' + T, s == [A, f'{W},{H}', False, False, 0, '[0,1,255,0,255]'], s); ok('nessun errore nella pagina' + T, not err, err[:2]); c.close()


if __name__ == '__main__':
    try:
        archivio(); prova_provini(); prova_pagina(); log = os.path.join(TMP, 'log.txt'); t = open(log, encoding='utf-8').read() if os.path.exists(log) else ''; ok('nessun errore nel registro', 'Traceback' not in t, t[t.find('Traceback'):][:600] if 'Traceback' in t else '')
    finally: os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
    print('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(bool(KO))
