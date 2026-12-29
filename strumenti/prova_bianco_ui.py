"""SCN - PROVA DEL BIANCO NEUTRO, NELLA PAGINA (5.34) (strumento di sviluppo, non serve per usare il programma).

I due tasti usati col mouse e con la tastiera, su una stampa VERA (la cartella di SCN_FOTO, se no /tmp/demo/foto; senza, la prova si salta e lo dice).
L'anteprima della pellicola e' finta (tre negativi fatti dalle stampe vere: non c'e' uno scanner), ma passa dalla strada vera del server e dalla pagina.
I conti: prova_esperto.py; il freno: prova_neutro.py; l'attrezzatura: prova_rifiniture.py.
  1. "pick neutral white" in EDIT: arma, mirino, Esc, un altro strumento, clic, cursori, toast
  2. lo stesso, su un fotogramma della pellicola: si muovono i "film controls"
  3. "neutral" sull'anteprima: senza anteprima, arma, Esc, clic fuori e dentro, riquadri intatti, durante un lavoro
  4. tasti della stessa misura accesi e spenti, niente testo tagliato (1280 x 720, inglese e tedesco)

  python strumenti/prova_bianco_ui.py        esce con 1 se una prova non passa · SCN_SCATTI=cartella: ci lascia le schermate"""
import sys, os, json, shutil, time
import prova_rifiniture as R
from prova_rifiniture import ok, aspetta, post, pronte, arriva, core, KO, BASE, FOTO, TMP
import numpy as np, cv2

SCATTI = os.environ.get('SCN_SCATTI')
FINTA = '''
import os, numpy as np, cv2, film
FOTO = %r
def fai(h):
    """un porta-pellicola con tre negativi a colori 6x9 -> l'anteprima viva, come la lascia do_film_preview"""
    arr = np.full((1170, 850, 3), .02, np.float32); lin = []; fr = []; arr[60:1100, 200:560] = [.62, .36, .22]
    for k, f in enumerate(('4_0653', '5_0657', '3_0641')):
        g = cv2.resize(cv2.imread(os.path.join(FOTO, f + '.png'))[150:-150, 150:-150], (340, 226), interpolation=cv2.INTER_AREA)[..., ::-1].astype(np.float32) / 255; g[90:130, 150:190] = (.60, .52, .42)
        a = np.float32([.62, .36, .22]) * 10 ** (-(np.clip(g, .02, .98) * np.float32([.95, 1.05, 1.15]))); y = 100 + 320 * k; arr[y:y + 226, 210:550] = a; lin.append(a); fr.append({'corners': [[210, y], [550, y], [550, y + 226], [210, y + 226]], 'window': 0})
    p = {'gamma': 2.2, 'dpi': 100.0, 'kind': 'colore', 'format': '6x9', 'stats': film.roll_stats(lin, 'colore', None), 'base': None, 'frames': fr, 'windows': [((380.0, 580.0), (360.0, 1040.0), 0.0)]}
    arr = (np.clip(arr, 0, 1) ** (1 / 2.2) * 65535 + .5).astype(np.uint16); h.worker.film = dict(arr=arr, mx=65535.0, plan=p, pdpi=100.0, pv=1, gamma=2.2, bits=16); h.worker._show_film_preview(arr, 65535.0, p, 100.0, live=True)
''' % FOTO
R.AVVIA = R.AVVIA.replace("import core; core.open_path", "assert s.count('\\nHUB = Hub()\\n') == 1; s = s.replace('\\nHUB = Hub()\\n', '\\nHUB = Hub()\\nimport finta_pellicola; _vera = Hub.cmd_preview; Hub.cmd_preview = lambda h, *a, **k: finta_pellicola.fai(h) if core.FILM.get(\"supporto\") == \"pellicola\" else _vera(h, *a, **k)\\n')\nimport core; core.open_path")
assert 'finta_pellicola' in R.AVVIA
MIRINO = "q=>getComputedStyle(document.querySelector(q)).cursor"; MISURA = "q=>{ const b=document.querySelector(q).getBoundingClientRect(); return [b.width,b.height] }"
COLORE, PELLICOLA = '#cmpSide [data-sec="colour"] [data-neu]', '#cmpSide [data-sec="xfilm"] [data-neu]'


def clic(p, q, x, y): b = p.g.locator(q).bounding_box(); p.js('()=>{ DETTI.length=0 }'); p.g.mouse.click(b['x'] + b['width'] * x, b['y'] + b['height'] * y)


def arma(p, q): p.js('()=>{ DETTI.length=0 }'); p.g.locator(q).scroll_into_view_if_needed(); p.g.click(q)


def prova_edit(p, n):
    print('1. EDIT, UNA STAMPA'); g = p.g; req = []; g.on('request', lambda r: req.append(json.loads(r.post_data or '{}')) if r.url.endswith('/api/rest_try') else None); p.edit(n); p.js("()=>rpSet('espo',.2)"); p.pronto(); p.js("()=>rpSet('espo',0)"); p.pronto()
    ok('strumento non usato: le richieste di sempre', req and all('azione' not in (r.get('esp') or {}) for r in req)); ok('niente tasto acceso, niente mirino', not p.js("()=>document.querySelector('#cmpSide [data-neu].on')||XP.pesca") and p.js(MIRINO, '#cmpView') != 'crosshair')
    g.locator(COLORE).scroll_into_view_if_needed(); m0 = p.js(MISURA, COLORE); arma(p, COLORE); ok('acceso: tasto, mirino, vista "after", e la pagina dice che fare', p.js(f"()=>document.querySelector('{COLORE}').classList.contains('on')&&cmpMode==='after'") and p.js(MIRINO, '#cmpView') == 'crosshair' and p.js('()=>DETTI') == ['CLICK ON SOMETHING WHITE OR GREY'], p.js('()=>DETTI'))
    ok('stessa misura acceso e spento', m0 == p.js(MISURA, COLORE), m0); g.wait_for_timeout(300)
    if SCATTI: g.set_viewport_size({'width': 1560, 'height': 980}); g.wait_for_timeout(500); g.locator(COLORE).scroll_into_view_if_needed(); g.screenshot(path=os.path.join(SCATTI, 'edit_acceso_1560x980.png')); g.set_viewport_size({'width': 1600, 'height': 950}); g.wait_for_timeout(300)
    g.keyboard.press('Escape'); g.wait_for_timeout(150); ok('Esc lo posa, EDIT resta aperta', p.aperta('#cmp') and not p.js('()=>XP.pesca') and p.js(MIRINO, '#cmpView') != 'crosshair'); arma(p, COLORE); g.click(COLORE); ok('un altro clic sul tasto lo spegne', not p.js('()=>XP.pesca'))
    arma(p, COLORE); g.locator('#xpPick [data-a="grigio"]').scroll_into_view_if_needed(); g.click('#xpPick [data-a="grigio"]'); a = p.js("()=>[XP.pesca,!!document.querySelector('#cmpSide [data-neu].on')]"); g.locator(COLORE).scroll_into_view_if_needed(); g.click(COLORE); b = p.js("()=>[XP.pesca,!!document.querySelector('#xpPick .on')]"); ok('un altro strumento lo spegne, e viceversa', a == ['grigio', False] and b == ['bianco_neutro', False], (a, b)); g.click('#drL'); ok('anche level', not p.js('()=>XP.pesca') and p.js('()=>DR.liv')); g.keyboard.press('Escape')
    arma(p, COLORE); clic(p, '#cmpW', .4, .3); p.pronto(); r = p.js("()=>[RP.p.reg.temp||0, RP.p.reg.tinta||0, ...['temp','tinta'].map(k=>document.querySelector('#rpRegColour [data-k='+k+'] .rv').value), XP.pesca, RP.dirty, DETTI.at(-1)]")
    ok('clic: cursori mossi, valori nel toast, strumento posato, APPLY acceso', (r[0] or r[1]) and r[4] == '' and r[5] and f'TEMPERATURE {r[2]}, TINT {r[3]}' in r[6], r); ok('il cursore sullo schermo e\' quello mandato dal server', p.js("()=>Math.abs(+document.querySelector('#rpRegColour [data-k=temp] input[type=range]').value-RP.p.reg.temp)<=.5&&RP.last.params.reg.temp===RP.p.reg.temp"))
    ok('dura circa 4 secondi, 8 per la carta', p.js("()=>['fatto','meno','carta','bn'].map(come=>neuFrase({come})[1])") == [4000, 4000, 8000, 4000]); arma(p, COLORE); clic(p, '#cmpW', .4, .3); p.pronto(); q = p.js("()=>[RP.p.reg.temp||0, RP.p.reg.tinta||0, DETTI.at(-1)]"); ok('un secondo clic nello stesso punto non sposta niente', q[:2] == r[:2], q)
    n_ = len(req); g.click('#rpReset'); p.pronto(); arma(p, COLORE); b = g.locator('#cmpView').bounding_box(); g.mouse.click(b['x'] + 3, b['y'] + b['height'] - 3); g.wait_for_timeout(300); ok('clic fuori dalla foto: niente parte, lo strumento resta', p.js('()=>XP.pesca') == 'bianco_neutro' and all('azione' not in (x.get('esp') or {}) for x in req[n_:])); g.keyboard.press('Escape'); p.js('()=>closeCmpNow()')


def prova_fotogramma(p):
    print('2. EDIT, UN FOTOGRAMMA DELLA PELLICOLA'); import film; g = p.g; n = 'R0007_01'; v = dict(luce=0.0, contrasto=1.0, temp=.3, tinta=-.2, nitid=0.0); im = cv2.resize(cv2.imread(os.path.join(FOTO, '4_0653.png'))[150:-150, 150:-150], (1200, 800), interpolation=cv2.INTER_AREA); os.makedirs(core.DIR_PELLICOLA, exist_ok=True)
    film.write_tiff(os.path.join(core.DIR_PELLICOLA, n + '.tif'), np.ascontiguousarray(im[..., ::-1]).astype(np.uint16) * 257, 2400); cv2.imwrite(os.path.join(core.DIR_PELLICOLA, n + '.jpg'), im); core.film_reg_save(n, 'colore', v, 2400)
    p.edit(n); ok('il tasto c\'e\' in tutti e due i blocchi', p.js("()=>[...document.querySelectorAll('#cmpSide [data-neu]')].filter(b=>b.offsetWidth).length") == 2); arma(p, PELLICOLA); ok('si accendono insieme', p.js("()=>document.querySelectorAll('#cmpSide [data-neu].on').length") == 2); clic(p, '#cmpW', .25, .4); p.pronto()
    r = p.js("()=>[RP.p.esperto.film.temp, RP.p.esperto.film.tinta, ...['temp','tinta'].map(k=>document.querySelector('#cmpSide [data-x=xf_'+k+'] .rv').value), RP.p.reg.temp||0, DETTI.at(-1)]"); ok('si muovono i "film controls", COLOUR resta a zero, il toast ha i loro valori', r[:2] != [.3, -.2] and r[4] == 0 and f'TEMPERATURE {r[2]}, TINT {r[3]}' in r[5], r); p.js('()=>closeCmpNow()')


def prova_anteprima(p):
    print('3. L\'ANTEPRIMA DELLA PELLICOLA'); g = p.g; post('/api/settings', {'supporto': 'pellicola', 'tipo': 'colore', 'autoimg': False}); g.reload(); g.wait_for_function("()=>typeof S!=='undefined'&&S.device&&isFilm()", timeout=30000); g.wait_for_timeout(1200)
    p.js("()=>{ document.querySelectorAll('.modal.on').forEach(x=>x.classList.remove('on')); window.DETTI=[]; const t=toast; window.toast=(a,b)=>{ DETTI.push(a); return t(a,b) } }"); arma(p, '#fNeu'); ok('senza anteprima: lo dice e non si accende', p.js('()=>[FNEU.on,DETTI.at(-1)]') == [False, 'MAKE A FILM PREVIEW FIRST · PRESS PREVIEW ONLY'], p.js('()=>DETTI'))
    g.click('#kPrev'); g.wait_for_function("()=>S.film&&S.boxes.length===3&&prevVer", timeout=30000); g.wait_for_timeout(900); B = p.js('()=>JSON.stringify(S.boxes)'); m0 = p.js(MISURA, '#fNeu'); arma(p, '#fNeu'); ok('acceso: tasto, mirino sull\'anteprima e sui riquadri', p.js("()=>FNEU.on&&document.querySelector('#fNeu').classList.contains('on')&&[document.querySelector('#ov'),...document.querySelectorAll('#ov *')].every(x=>getComputedStyle(x).cursor==='crosshair')") and p.js('()=>DETTI.at(-1)') == 'CLICK ON SOMETHING WHITE OR GREY')
    ok('stessa misura acceso e spento, alto come reset', m0 == p.js(MISURA, '#fNeu') and m0[1] == p.js(MISURA, '#fSlRst')[1], m0); g.keyboard.press('Escape'); ok('Esc lo spegne', not p.js("()=>FNEU.on||document.querySelector('#ov').classList.contains('neu')")); req = []; g.on('request', lambda r: req.append(r.url.split('/', 3)[-1]) if r.method == 'POST' else None)
    arma(p, '#fNeu'); clic(p, '#ov', .8, .5); g.wait_for_timeout(500); ok('clic fuori dai fotogrammi: lo dice, lo strumento resta', p.js('()=>[FNEU.on,DETTI.at(-1)]') == [True, 'CLICK INSIDE A FRAME'], p.js('()=>DETTI')); g.mouse.click(*[(lambda b: (b['x'] + b['width'] * .45, b['y'] + b['height'] * .18))(g.locator('#ov').bounding_box())][0], button='right'); ok('il tasto destro non toglie il riquadro', p.js('()=>JSON.stringify(S.boxes)') == B)
    clic(p, '#ov', (210 + 170) / 850, (100 + 110) / 1170); g.wait_for_function('()=>!FNEU.on', timeout=10000); g.wait_for_timeout(700); r = p.js("()=>[S.settings.temp,S.settings.tinta,...['temp','tinta'].map(k=>document.querySelector('#fSliders [data-k='+k+'] output').textContent),DETTI.at(-1)]"); ok('clic su un grigio: cursori mossi, toast coi valori, strumento posato', (r[0] or r[1]) and f'TEMPERATURE {r[2]}, TINT {r[3]}' in r[4], r)
    ok('i riquadri sono rimasti com\'erano, e sono partite solo le due richieste', p.js('()=>JSON.stringify(S.boxes)') == B and req == ['api/film_neutral', 'api/film_neutral', 'api/settings'], req)
    arma(p, '#fNeu'); clic(p, '#ov', (210 + 170) / 850, (100 + 110) / 1170); g.wait_for_function('()=>!FNEU.on', timeout=10000); g.wait_for_timeout(500); q = p.js('()=>[S.settings.temp,S.settings.tinta,DETTI.at(-1)]'); ok('un secondo clic non sposta niente', q[:2] == r[:2], q)
    p.js("()=>{ S.busy=true }"); arma(p, '#fNeu'); ok('durante un lavoro: lo dice e non si accende', p.js('()=>[FNEU.on,DETTI.at(-1)]') == [False, 'wait for the current job to finish']); p.js("()=>{ S.busy=false; fNeu(true); S.busy=true; paintPick() }"); ok('un lavoro che comincia lo spegne', not p.js('()=>FNEU.on')); p.js('()=>{ S.busy=false }')
    b = g.locator('#ov').bounding_box(); g.mouse.click(b['x'] + b['width'] * .45, b['y'] + b['height'] * .2); g.wait_for_timeout(300); ok('spento, un clic sul riquadro fa quello di sempre', p.js('()=>S.boxes[0].on') is False); g.mouse.click(b['x'] + b['width'] * .45, b['y'] + b['height'] * .2); g.wait_for_timeout(300)


TAGLIATI = "()=>[...document.querySelectorAll('#cmpSide [data-neu],#fNeu,#fSlRst,#filmRows .fimg>.fl,#toast.on')].filter(e=>e.offsetWidth&&(e.scrollWidth>e.clientWidth+1||e.getBoundingClientRect().right>innerWidth+1)).map(e=>e.id+':'+e.textContent)"


def prova_testi(br, n, diz):
    print('4. MISURE E TESTI, 1280 x 720')
    for l in ('en', 'de'):
        p = R.Pagina(br, 1280, 720, l); g = p.g; g.wait_for_timeout(800); T = p.js(TAGLIATI); s = p.js("()=>{ const r=q=>document.querySelector(q).getBoundingClientRect(), a=r('#fSlRst'), b=r('#fNeu'), f=document.querySelector('#fSliders .srow'), c=[...document.querySelectorAll('#fSliders .srow,#filmRows .chips')].map(x=>x.getBoundingClientRect()); return b.width>0&&b.left>=a.right&&Math.abs(b.top-a.top)<1&&c.every(x=>x.right<=b.left||x.left>=b.right||x.top>=b.bottom-1||x.bottom<=b.top+1) }"); m = p.js(MISURA, '#fNeu'); p.js('()=>fNeu(true)'); ok(f'{l}: neutral accanto a reset, senza coprire niente, stessa misura', s and not T and m == p.js(MISURA, '#fNeu'), (s, T, m))
        if SCATTI: p.js('()=>fNeu(false)'); g.mouse.move(1140, 600); g.wait_for_timeout(300); g.screenshot(path=os.path.join(SCATTI, f'film_1280x720_{l}.png'))
        p.js('()=>fNeu(false)'); p.edit(n); g.locator(COLORE).scroll_into_view_if_needed(); m = p.js(MISURA, COLORE); arma(p, COLORE); g.wait_for_timeout(200); T = p.js(TAGLIATI); D = []
        for come in ('carta', 'forte', 'bruciato', 'anteprima'): p.js("come=>toast(...neuFrase({come,f:'mezzi',v:['-100','+100']}))", come); g.wait_for_timeout(80); T += p.js(TAGLIATI); D.append(p.js("()=>document.querySelector('#toast').textContent"))
        ok(f'{l}: EDIT, niente testo tagliato e stessa misura', not T and m == p.js(MISURA, COLORE), (T, m)); l == 'de' and 'LESS COLOUR CAST' in diz and ok('de: i toast sono tradotti, i nomi dei comandi no', 'WENIGER FARBSTICH' in D[0] and 'MITTELTÖNE' in D[0] and 'TEMPERATURE -100, TINT +100' in D[0] and 'CAST' not in ''.join(D), D[0]); p.chiudi()


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    SCATTI and os.makedirs(SCATTI, exist_ok=True)
    with open(os.path.join(TMP, 'finta_pellicola.py'), 'w', encoding='utf-8') as fh: fh.write(FINTA)
    DE = os.path.join(TMP, 'lingue', 'de.json'); nuove = os.path.join(os.path.dirname(R.ROOT), 'nuove.tsv'); diz = json.load(open(DE, encoding='utf-8'))
    if os.path.exists(nuove): diz.update((r[0], r[4]) for r in (x.rstrip('\n').split('\t') for x in open(nuove, encoding='utf-8')) if len(r) == 5); json.dump(diz, open(DE, 'w', encoding='utf-8'), ensure_ascii=False)      # le frasi non ancora nel dizionario
    sv = R.avvia()
    try:
        post('/api/scanner', {'backend': 'cartella', 'name': 'FOLDER'}); post('/api/setup_done', {})
        with sync_playwright() as pw:
            br = pw.chromium.launch(); p = R.Pagina(br); arriva('4_0653.png'); post('/api/auto', {}); aspetta(pronte, 150); p.fermo(); time.sleep(2); n = pronte()[0]
            prova_edit(p, n); prova_fotogramma(p); prova_anteprima(p); p.chiudi(); prova_testi(br, n, diz); br.close()
        with open(core.LOG, encoding='utf-8') as fh: t = fh.read()
        ok('nessun errore nel registro', 'Traceback' not in t, t[t.find('Traceback'):][:900] if 'Traceback' in t else '')
    finally: sv.kill(); sv.wait(); os.chdir(R.ROOT); os.environ.get('SCN_TIENI') or shutil.rmtree(BASE, ignore_errors=True)
    print('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(bool(KO))
