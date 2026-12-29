"""SCN - PROVA DELLE RIFINITURE (5.34) (strumento di sviluppo, non serve per usare il programma).

L'app usata come la usa una persona, con scansioni VERE (la cartella di SCN_FOTO, se no /tmp/demo/foto; senza, la prova si salta e lo dice): il
programma si copia in una cartella provvisoria (con spazi e accenti nel nome) con un archivio suo, le scansioni entrano dalla cartella INBOX, e la
pagina vera si guida con Playwright. Un controllo per ogni difetto corretto nel giro di pulizia della 5.34, e alla fine il registro: nessun errore.

  python strumenti/prova_rifiniture.py        esce con 1 se una prova non passa"""
import sys, os, glob, json, shutil, socket, subprocess, tempfile, time, urllib.request
from dove import PROG as ROOT
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


FOTO = os.environ.get('SCN_FOTO') or '/tmp/demo/foto'
if not os.path.exists(os.path.join(FOTO, '5_0657.png')): print(f'SALTATA: servono le scansioni vere in {FOTO}: scegli la cartella con SCN_FOTO'); sys.exit(0)
try: from playwright.sync_api import sync_playwright
except ImportError: print('SALTATA: manca Playwright (pip install playwright)'); sys.exit(0)
BASE = tempfile.mkdtemp(prefix='scn_rifiniture_'); TMP = os.path.join(BASE, 'Le mie foto è'); os.makedirs(TMP)
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b not in ('log.txt', 'cartella_archivio.txt'): shutil.copy(f, TMP)
    elif b in ('rullini', 'lingue', 'temi', 'modelli', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import core

AVVIA = '''
import sys, os
d, porta = sys.argv[1], sys.argv[2]; os.chdir(d); sys.path.insert(0, d); sys.dont_write_bytecode = True
s = open(d + '/server.py', encoding='utf-8').read()
for a, b in (('_probe = probe_ports()', '_probe = {}'), ('def watchdog():', 'def watchdog():\\n    return'), ('PORT = 8765', 'PORT = ' + porta), ('flush_reports()), daemon=True).start()', 'None), daemon=True).start()'),
             ('check_update()), daemon=True).start()', 'None), daemon=True).start()'), ('core.ocr.ensure(core.log_line), core.engine.ensure_orient_model(core.log_line)', 'None, None')):
    assert a in s, a
    s = s.replace(a, b)
import core; core.open_path = lambda *a, **k: None                      # nessuna finestra del sistema
sys.argv = [d + '/server.py', '--no-window']; exec(compile(s, d + '/server.py', 'exec'), {'__name__': '__main__', '__file__': d + '/server.py'})
'''
for PORTA in range(8781, 8799):
    with socket.socket() as s:
        if s.connect_ex(('127.0.0.1', PORTA)): break
URL = f'http://127.0.0.1:{PORTA}'


def post(u, d):
    b = urllib.request.urlopen(urllib.request.Request(URL + u, json.dumps(d).encode(), {'Content-Type': 'application/json'}), timeout=60).read()
    try: return json.loads(b or b'{}')
    except ValueError: return b


def aspetta(f, s=90):
    t = time.time()
    while time.time() - t < s:
        r = f()
        if r: return r
        time.sleep(.15)
    return f()


class Pagina:
    """la finestra di SCN, e quello che dice (toast e riga di stato)"""
    def __init__(s, br, w=1600, h=950, lingua='en', **k):
        s.c = br.new_context(viewport={'width': w, 'height': h}, **k); g = s.g = s.c.new_page(); s.err = []; g.on('pageerror', lambda e: s.err.append(str(e))); g.add_init_script(f"localStorage.setItem('scn_lang','{lingua}'); localStorage.setItem('scn_guida_film','0')")
        g.goto(URL + '/'); g.wait_for_function("()=>typeof S!=='undefined'&&S.device", timeout=30000); g.wait_for_timeout(1200); s.js("()=>{ document.querySelectorAll('.modal.on').forEach(x=>x.classList.remove('on')); window.DETTI=[]; const t=toast; window.toast=(a,b)=>{ DETTI.push(a); return t(a,b) }; window.STATI=[]; const m=setMsg; window.setMsg=(a,b)=>{ STATI.push(a||''); return m(a,b) } }")
    def js(s, c, a=None): return s.g.evaluate(c, a)
    def stati(s): return s.js('()=>STATI')
    def fermo(s): aspetta(lambda: not s.js('()=>S.busy'))
    def detto(s, k, ms=8000):
        """aspetta il toast che contiene k (non il primo che passa) -> il toast, o tutti quelli visti"""
        try: s.g.wait_for_function('k=>DETTI.some(t=>t.includes(k))', arg=k, timeout=ms)
        except Exception: pass
        return s.js('k=>DETTI.find(t=>t.includes(k))||DETTI', k)
    def edit(s, n): s.js('n=>{ closeCmpNow(); RP.last=null; openCmp(n) }', n); s.pronto()
    def pronto(s): s.g.wait_for_timeout(250); s.g.wait_for_function("()=>RP.name&&RP.last&&!RP.volo&&!RP.t&&document.querySelector('#cmpBusy').hidden", timeout=90000)
    def aperta(s, q): return s.js("q=>document.querySelector(q).classList.contains('on')", q)
    def chiudi(s): ok('nessun errore nella pagina', not s.err, s.err[:2]); s.c.close()


def arriva(*nomi, da=None):
    os.makedirs(core.DIR_ARRIVO, exist_ok=True)
    for n in nomi: shutil.copy(os.path.join(FOTO, da or n), os.path.join(core.DIR_ARRIVO, n + '.tmp')); os.replace(os.path.join(core.DIR_ARRIVO, n + '.tmp'), os.path.join(core.DIR_ARRIVO, n))


pronte = lambda: sorted(f[:-4] for f in os.listdir(core.DIR_PRONTE) if f.startswith('CS_') and f.endswith('.png')) if os.path.isdir(core.DIR_PRONTE) else []


def prova_uno(p):
    print('UNA FOTO: "1 photo", non "1 photos"'); arriva('5_0657.png'); post('/api/auto', {}); aspetta(lambda: pronte()); p.fermo(); p.g.wait_for_timeout(800)
    t = [x for x in p.stati() if '1 photo' in x]; ok('le righe di stato', any(x.startswith('Done: 1 photo in') for x in t) and not any('1 photos' in x for x in t), t)
    ok('il contatore sotto OUTPUT', '1 photo in archive' in p.js("()=>document.querySelector('#trayN').textContent"), p.js("()=>document.querySelector('#trayN').textContent"))
    p.js('()=>openLog()'); p.g.wait_for_function('()=>LOG&&LOG.rows.length'); ok('LOG', p.js("()=>[document.querySelector('#logSub').textContent,document.querySelector('#logInfo').textContent]") == ['1 front · 0 backs · 0 film frames', '1 scan'], p.js("()=>[document.querySelector('#logSub').textContent,document.querySelector('#logInfo').textContent]")); p.g.keyboard.press('Escape'); p.g.wait_for_timeout(200)
    n = pronte()[0]; p.js('n=>{ SEL.clear(); SEL.add(n); selPaint() }', n); p.g.click('#selPre'); p.g.wait_for_selector('#preM [data-g]'); p.g.locator('#preM [data-g]').nth(0).click(); p.g.locator('#preM [data-p^="lut:"]').first.click(); t = p.detto('PRESET ON'); ok('il preset su una foto sola', t == 'PRESET ON 1 PHOTO', t)
    aspetta(lambda: any('ready.' in x for x in p.stati()), 60); ok('e la riga di stato del preset', not any('1 photos' in x for x in p.stati()), p.stati()[-2:]); p.js('()=>selVia()')



def prova_esc(p):
    print('ESC in EDIT: prima lo strumento, poi la finestra'); p.edit(pronte()[0]); g = p.g
    for cosa, tasto in (('contagocce del bianco', '[data-sec="colour"] [data-neu]'), ('livelli, punto nero', '#xpPick button'), ('dettaglio, VIEW HERE', '#xpDetP button'), ('occhi rossi a mano', '#xpEye'), ('puntino da togliere', '#rpTool [data-t="add"]')):
        if 'rpTool' in tasto and not p.js('()=>RP.p.polvere'): p.js("()=>document.querySelector('#rpDust').click()"); p.pronto()
        p.js("q=>{ const b=document.querySelector('#cmpSide '+q); const s=b.closest('.csec'); if(s) s.classList.remove('closed'); b.click() }", tasto); a = p.js('()=>!!(XP.pesca||RP.tool)'); g.keyboard.press('Escape'); g.wait_for_timeout(120)
        ok(cosa, a and p.aperta('#cmp') and not p.js('()=>!!(XP.pesca||RP.tool)||document.querySelector("#cmpView").matches(".pesca,.tool")'), a)
        if not p.aperta('#cmp'): p.edit(pronte()[0])
    p.edit(pronte()[0]); g.keyboard.press('Escape'); g.wait_for_timeout(150); ok('senza strumento Esc chiude, come prima', not p.aperta('#cmp'))
    p.edit(pronte()[0]); p.js("()=>{ rpSet('espo',.5) }"); p.pronto(); p.js("()=>document.querySelector('#xpEye').click()"); S_ = []
    for _ in range(3): g.keyboard.press('Escape'); g.wait_for_timeout(120); S_.append([p.aperta('#cmp'), p.aperta('#cmpAsk')])
    ok('con una modifica: strumento, domanda, annulla la domanda', S_ == [[True, False], [True, True], [True, False]], S_); p.js('()=>closeCmpNow()')



def prova_denti(p):
    print('STAMPA DENTELLATA SENZA BORDO: il contorno non entra nella foto'); import numpy as np, cv2; from PIL import Image; gia = set(pronte()); arriva('3_0641.png'); post('/api/auto', {}); aspetta(lambda: set(pronte()) - gia, 120); p.fermo()
    a = np.asarray(Image.open(os.path.join(core.DIR_PRONTE, max(set(pronte()) - gia) + '.png')).convert('RGBA'))[..., 3]; c = max(cv2.findContours((a > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=cv2.contourArea); h = cv2.convexHull(c)
    d = max(cv2.pointPolygonTest(h, (float(x), float(y)), True) for x, y in c[::3, 0]) / 600 * 25.4; ok('i denti restano entro 2 mm dalla linea che li unisce', d < 2 and .94 < (a > 127).mean() < .985, f'{d:.1f} mm, {(a > 127).mean():.3f} del rettangolo')



def prova_reset(p):
    print('RESET ALL su una foto gia\' ritoccata: tornano i pixel di SCN'); import numpy as np; from PIL import Image; n = pronte()[0]; f = os.path.join(core.DIR_PRONTE, n + '.png'); pix = lambda: np.asarray(Image.open(f).convert('RGBA')).copy()
    p.edit(n); p.js("()=>document.querySelector('#rpReset').click()"); p.pronto()
    if not p.js("()=>document.querySelector('#rpApply').disabled"): p.g.click('#rpApply'); p.g.wait_for_function('()=>!RP.salva&&!RP.dirty', timeout=60000)
    a = pix(); p.edit(n); p.js("()=>rpSet('sat',-100)"); p.pronto(); p.g.click('#rpApply'); p.g.wait_for_function('()=>!RP.salva&&!RP.dirty', timeout=60000); b = pix(); p.edit(n); p.g.click('#rpReset'); p.pronto()
    ok('l\'anteprima lavora coi valori azzerati', not any(p.js('()=>Object.values(RP.last.params.reg)')), p.js('()=>RP.last.params.reg')); p.g.click('#rpApply'); p.g.wait_for_function('()=>!RP.salva&&!RP.dirty', timeout=60000); c = pix()
    ok('e il file torna com\'era', not np.array_equal(a, b) and np.array_equal(a, c), int(np.abs(a.astype(int) - c).max())); p.js('()=>closeCmpNow()')


def prova_apply(p):
    print('APPLY acceso solo se cambia qualcosa'); p.edit(pronte()[0])
    if p.js('()=>RP.p.polvere'): p.js("()=>document.querySelector('#rpDust').click()"); p.pronto(); p.g.click('#rpApply'); p.g.wait_for_function('()=>!RP.salva&&!RP.dirty', timeout=60000)
    for cosa, js, atteso in (('raggio con la nitidezza a zero', "rpXSet('xrag',3)", False), ('forza della polvere con DUST spento', "rpXSet('forza',200)", False), ('nitidezza', "rpXSet('xnit',50)", True)):
        p.js('()=>{ ' + js + ' }'); p.pronto(); d = not p.js("()=>document.querySelector('#rpApply').disabled"); ok(cosa, d == atteso, p.js("()=>document.querySelector('#rpDiff').textContent"))
    p.js('()=>closeCmpNow()')


def prova_fuori(p):
    print('UNA FINESTRA SI CHIUDE CLICCANDO FUORI, non trascinando fuori una selezione'); g = p.g
    for apre, q, campo in (('openRep(false)', '#repm', '#repTxt'), ('openLog()', '#logm', '#logQ')):
        p.js('()=>{ ' + apre + ' }'); g.wait_for_timeout(700); g.fill(campo, 'una frase da scegliere'); b = g.locator(campo).bounding_box(); y = b['y'] + 10; g.mouse.move(b['x'] + 90, y); g.mouse.down(); g.mouse.move(4, y, steps=6); g.mouse.up(); g.wait_for_timeout(200)
        a = p.aperta(q); g.fill(campo, '') if a else None; p.aperta(q) and g.mouse.click(4, y); g.wait_for_timeout(300); ok(q, a and not p.aperta(q), (a, p.aperta(q)))


def prova_file(p):
    print('FILE STRANI TRASCINATI: un messaggio che si capisce'); import io; from urllib.parse import quote; import numpy as np; from PIL import Image
    def png(w, h): b = io.BytesIO(); Image.fromarray(np.random.default_rng(1).integers(0, 255, (h, w, 3)).astype(np.uint8)).save(b, 'PNG'); return b.getvalue()
    def lascia(nome, b): return json.loads(urllib.request.urlopen(urllib.request.Request(URL + '/api/drop?name=' + quote(nome), b), timeout=60).read())
    for nome, b, atteso in (('rotta.png', b'x', 'rotta.png: this file cannot be opened as a picture.'), ('punto.png', png(1, 1), 'punto.png: this picture is too small to work on (1 x 1 pixels).')):
        lascia(nome, b); aspetta(lambda: any(atteso in x for x in p.stati()), 40); ok(nome, any(atteso in x for x in p.stati()), p.stati()[-1]); p.fermo()
    n = set(pronte()); r = lascia('n' * 300 + '.png', png(300, 200)); aspetta(lambda: set(pronte()) - n, 40); ok('una foto col nome lunghissimo entra', r.get('ok') and len(set(pronte()) - n) == 1, r); p.fermo()
    try: post('/api/rotate', {'name': 'CS_9999', 'k': 1}); r = 200
    except urllib.error.HTTPError as e: r = e.code
    ok('girare una foto che non c\'e\' piu\'', r == 404, r)


def prova_stretta(br):
    print('FINESTRA PICCOLA (1280 x 720)'); p = Pagina(br, 1280, 720); g = p.g; t = 'I could not tell the photos apart from the lid. ' * 4; p.js('t=>setMsg(t)', t)
    r = p.js("()=>{ const e=document.querySelector('#vMsg'), s=getComputedStyle(e); return [+s.webkitLineClamp, Math.floor(e.clientHeight/parseFloat(s.lineHeight))] }"); ok('il messaggio finisce coi puntini dove finisce il riquadro', r[0] >= r[1], r)
    g.hover('#vMsg'); g.wait_for_timeout(700); ok('col mouse sopra si legge tutto', t.strip()[-40:] in g.inner_text('#tip').replace('\n', ' '), g.inner_text('#tip')[-60:]); p.js("()=>setMsg('Ready.')"); g.mouse.move(5, 700); g.hover('#vMsg'); g.wait_for_timeout(600); ok('se ci sta tutto, niente cartellino', not p.js("()=>document.querySelector('#tip').classList.contains('on')"))
    p.js("n=>{ SEL.add(n); selPaint() }", pronte()[0]); r = p.js("()=>{ const e=document.querySelector('#selN'); return [e.textContent, e.scrollWidth<=e.clientWidth] }"); ok('quante foto scelte si legge', r[0].startswith('1') and r[1], r); p.chiudi()
    for l in ('en', 'it', 'fr', 'es', 'de'):
        p = Pagina(br, 1280, 720, l); r = p.js("()=>[...document.querySelectorAll('.tog small')].filter(e=>e.offsetWidth&&e.scrollWidth>e.clientWidth).map(e=>e.textContent)"); p.g.click('#jobSw button[data-j=docs]'); p.g.wait_for_timeout(300)
        d = p.js("()=>{ const r=e=>{ const q=document.createRange(); q.selectNodeContents(e); return q.getBoundingClientRect() }, n=document.querySelector('#docN'), a=r(n.closest('.fr').querySelector('.fl')), b=r(n); return b.left>=a.right+2||b.top>=a.bottom }"); p.g.click('#jobSw button[data-j=photo]'); ok(f'{l}: niente testo tagliato in CLEAN, niente sovrapposto in DOCUMENT', not r and d, (r, d)); p.c.close()


PROVE = [prova_uno, prova_esc, prova_denti, prova_reset, prova_apply, prova_fuori, prova_file]


def avvia():
    sv = subprocess.Popen([sys.executable, '-c', AVVIA, TMP, str(PORTA)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def su():
        try: return urllib.request.urlopen(URL + '/', timeout=2).read()
        except OSError: return None
    aspetta(su, 60); time.sleep(1); return sv


if __name__ == '__main__':
    sv = avvia()
    try:
        post('/api/scanner', {'backend': 'cartella', 'name': 'FOLDER'}); post('/api/setup_done', {})
        with sync_playwright() as pw:
            try: br = pw.chromium.launch()
            except Exception as e: print('SALTATA: Playwright non ha il suo browser: ' + str(e).split('\n')[0][:80]); sys.exit(0)
            p = Pagina(br)
            for f in PROVE:
                if len(sys.argv) < 2 or f.__name__[6:] in sys.argv[1:] or f is prova_uno: f(p)
            p.chiudi(); prova_stretta(br); br.close()
        with open(core.LOG, encoding='utf-8') as fh: t = fh.read()
        t = '\n'.join(b for b in t.split('Traceback')[1:] if 'this file cannot be opened' not in b and 'too small to work on' not in b); ok('nessun errore nel registro', not t, t[:900])
    finally: sv.kill(); sv.wait(); os.chdir(ROOT); os.environ.get('SCN_TIENI') or shutil.rmtree(BASE, ignore_errors=True)
    print('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(bool(KO))
