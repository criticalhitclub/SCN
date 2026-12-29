"""SCN - PROVA DELLA SEZIONE "STRAIGHTEN" DI EDIT (5.34) (strumento di sviluppo, non serve per usare il programma).

Stampe VERE (la cartella di SCN_FOTO, se no /tmp/demo/foto; senza, la prova si salta e lo dice), lo scanner finto (la cartella INBOX) e la pagina vera
guidata con Playwright. L'archivio e' provvisorio (l'attrezzatura e' quella di prova_rifiniture.py).
  1. sezione non toccata: le stesse richieste di sempre, nessun angolo nelle regolazioni
  2. +2 gradi: la foto applicata e' girata di 2 gradi in senso orario, il file e' quello dell'anteprima, il laboratorio mostra lo stesso numero
  3. +1 e poi -1: il file di prima, byte per byte; anche senza la sua copia, gli stessi pixel
  4. il numero scritto, i tasti, il doppio clic, i due reset, APPLY acceso e spento
  5. LEVEL: una riga su un bordo storto, e la foto esce dritta; Esc posa lo strumento
  6. luce non applicata, ritocchi salvati e punti segnati a mano quando cambia l'angolo; una scrittura sola
  7. regolazioni del laboratorio che non si toccano; foto girata di un quarto
  8. foto che non si possono ritagliare: sezione spenta con la frase
  9. tasto destro; testi che ci stanno in cinque lingue

  python strumenti/prova_dritto_edit.py        esce con 1 se una prova non passa"""
import sys, os, json, math, shutil, time
import prova_rifiniture as R
from prova_rifiniture import ok, aspetta, post, pronte, arriva, core, KO, BASE, FOTO
import numpy as np, cv2
from PIL import Image

SCATTI = os.environ.get('SCN_SCATTI')                          # una cartella dove lasciare le schermate
file = lambda n, d=None: os.path.join(d or core.DIR_PRONTE, n + '.png')
pix = lambda n, d=None: np.asarray(Image.open(file(n, d)).convert('RGBA')).copy()
byte = lambda n: open(file(n), 'rb').read()
copie = lambda n: sorted(f for f in os.listdir(core.DIR_PRIMA) if f.startswith(n + '__') and f.count('_') == 4) if os.path.isdir(core.DIR_PRIMA) else []
gradi = lambda n: core.engine.tune_clean(core.tagli_load().get(n))['ruota']


def giro(a, b):
    """di quanti gradi b e' girata rispetto ad a (+ = orario sullo schermo), dai particolari della foto"""
    f = lambda x: cv2.cvtColor(x[..., :3], cv2.COLOR_RGB2GRAY); s = cv2.SIFT_create(4000); (k0, d0), (k1, d1) = (s.detectAndCompute(f(x), (cv2.erode(x[..., 3], np.ones((61, 61))) > 250).astype(np.uint8)) for x in (a, b))
    m = [p for p, q in cv2.BFMatcher().knnMatch(d0, d1, k=2) if p.distance < .7 * q.distance]
    M, dentro = cv2.estimateAffinePartial2D(np.float32([k0[p.queryIdx].pt for p in m]), np.float32([k1[p.trainIdx].pt for p in m]), ransacReprojThreshold=2); return math.degrees(math.atan2(M[1, 0], M[0, 0])), math.hypot(M[0, 0], M[1, 0]), int(dentro.sum())


def bordo(a):
    """il lato alto della foto (dalla trasparenza) -> gradi, e due punti su di esso in parti della foto"""
    H, W = a.shape[:2]; x = np.arange(int(W * .2), int(W * .8), 5); y = np.float64([np.argmax(a[:, i, 3] > 127) for i in x]); m, q = np.polyfit(x, y, 1)
    for _ in range(3): b = np.abs(y - m * x - q) < 3 + np.median(np.abs(y - m * x - q)); m, q = np.polyfit(x[b], y[b], 1)
    return math.degrees(math.atan(m)), [(x[0] / W, (m * x[0] + q) / H), (x[-1] / W, (m * x[-1] + q) / H)]


class Edit:
    """la sezione, usata col mouse e con la tastiera"""
    def __init__(s, p): s.p, s.g, s.req = p, p.g, []; s.g.on('request', lambda r: s.req.append((r.url.split('/', 3)[-1].split('?')[0], r.post_data or '')) if r.method == 'POST' else None)
    def apri(s, n): s.p.edit(n); s.req.clear()
    def pronta(s): s.g.wait_for_timeout(420); s.g.wait_for_function('()=>DR.g===DR.vera&&DR.g===DR.chiesto&&!DR.prep', timeout=90000); s.p.pronto()
    def scrivi(s, v): q = s.g.locator('#rpDr .rv'); q.click(); q.fill(str(v)); q.press('Enter'); s.pronta()
    def trascina(s, v, lascia=True):
        b = s.g.locator('#rpDr input[type=range]').bounding_box(); X = lambda v: b['x'] + 4.5 + (b['width'] - 9) * (v + 10) / 20; y = b['y'] + b['height'] / 2; s.g.mouse.move(X(s.v()), y); s.g.mouse.down(); s.g.mouse.move(X(v), y, steps=6)
        if lascia: s.g.mouse.up(); s.pronta()
    def v(s): return s.p.js('()=>DR.g')
    def applica(s): t = time.time(); s.g.click('#rpApply'); s.g.wait_for_function('()=>!RP.salva&&!RP.dirty', timeout=120000); s.p.pronto(); return time.time() - t
    def spento(s): return s.p.js("()=>document.querySelector('#rpApply').disabled")
    def testo(s): return s.p.js("()=>document.querySelector('#rpDr .rv').value")


def prova_ferma(p, n):
    print('1. SEZIONE NON TOCCATA'); e = Edit(p); e.apri(n); q = p.js("()=>{ const s=document.querySelector('#rpDr').getBoundingClientRect(), c=document.querySelector('#cmpSide .cscroll').getBoundingClientRect(); return s.top>=c.top-1&&s.bottom<=c.bottom&&!document.querySelector('#rpDr').classList.contains('na') }"); ok('si vede appena si apre EDIT, senza scorrere', q)
    p.js("()=>rpSet('espo',.3)"); p.pronto(); p.js("()=>rpSet('espo',0)"); p.pronto(); b = [json.loads(d) for u, d in e.req if u == 'api/rest_try']
    ok('solo le richieste di sempre', {u for u, _ in e.req} <= {'api/rest_try', 'api/rest_tile', 'api/lut'} and b and all(set(x) == {'name', 'params', 'w', 'esp'} and not {'ruota', 'da'} & set(x['params']) for x in b), sorted({u for u, _ in e.req}))
    ok('e il server non ha preparato nessun taglio', 'straighten ' + n not in open(core.LOG, encoding='utf-8').read()); p.js('()=>closeCmpNow()')


def prova_due(p, n):
    print('2. +2 GRADI'); e = Edit(p); a = pix(n); e.apri(n); e.trascina(2, lascia=False); t = p.js("()=>[document.querySelector('#cmpRest').style.transform, document.querySelector('#cmpView').classList.contains('dritta'), document.querySelector('#drSvg').getBoundingClientRect().width>0, document.querySelectorAll('#drSvg path').length]")
    ok('mentre si trascina la foto gira subito, con la griglia sopra', t[0].startswith('rotate(') and t[1] and t[2] and t[3] >= 2, t); ok('e non si chiede niente al server a ogni passo', len([1 for u, _ in e.req if u == 'api/rest_try']) == 0); e.g.mouse.up(); t0 = time.time(); e.pronta(); print(f'     anteprima vera {time.time() - t0:.1f} s dopo il rilascio')
    if abs(e.v() - 2) > .001: e.scrivi(2)
    r = p.js("()=>[document.querySelector('#cmpRest').style.transform, RP.data.size, document.querySelector('#cmpOrig').naturalWidth/document.querySelector('#cmpOrig').naturalHeight]"); ok('al rilascio arriva quella vera, prima e dopo insieme', r[0] == '' and abs(r[1][0] / r[1][1] - r[2]) < .01 and r[1] != [a.shape[1], a.shape[0]], r)
    e.g.wait_for_timeout(1500); ok('la griglia sparisce', not p.js("()=>document.querySelector('#cmpView').classList.contains('dritta')")); ok('il file non e\' ancora cambiato', np.array_equal(a, pix(n))); s = e.applica(); b = pix(n); G = giro(a, b)
    ok('foto applicata: girata di 2 gradi in senso orario, stessa scala', abs(G[0] - 2) <= .1 and abs(G[1] - 1) < .002, f'{G[0]:+.3f} gradi, scala {G[1]:.4f}, {G[2]} particolari'); ok('grande come l\'anteprima', [b.shape[1], b.shape[0]] == r[1]); print(f'     APPLY in {s:.1f} s, {b.shape[1]}x{b.shape[0]}')
    ok('APPLY si spegne', e.spento()); p.js('()=>closeCmpNow()'); p.js('n=>openLab(n)', n); e.g.wait_for_function('()=>LAB.tune', timeout=60000); ok('nel laboratorio "05 rotation" ha lo stesso numero', p.js("()=>document.querySelector('#labRotO').textContent") == '+2.0°' and gradi(n) == 2, p.js("()=>document.querySelector('#labRotO').textContent"))
    p.js("()=>{ LAB.tune.ruota=1.5; labSave() }"); aspetta(lambda: gradi(n) == 1.5 and not p.js('n=>LAB_SAVE[n]', n), 90); e.apri(n); ok('e quello del laboratorio si vede in EDIT', e.testo() == '+1.5°', e.testo()); e.scrivi(0); e.applica(); ok('tornata a 0: i pixel della scansione', np.array_equal(a, pix(n)) and n not in core.tagli_load()); p.js('()=>closeCmpNow()')


def prova_avanti_indietro(p, n):
    print('3. +1 E POI -1'); e = Edit(p); a = byte(n); A = pix(n); e.apri(n); c = len(copie(n)); e.scrivi(1); e.applica(); ok('+1: una scrittura sola, e il file di prima tenuto da parte', len(copie(n)) == c + 1 and open(os.path.join(core.DIR_PRIMA, copie(n)[-1]), 'rb').read() == a, len(copie(n)) - c); ok('il file e\' cambiato', byte(n) != a)
    for _ in range(10): e.g.locator('#drB [data-d="-0.1"]').click()
    e.pronta(); ok('dieci volte -0.1: di nuovo 0', e.v() == 0, e.v()); e.applica(); ok('il file di prima, byte per byte', byte(n) == a); p.js('()=>closeCmpNow()')
    e.apri(n); e.scrivi(1); e.applica(); b = pix(n); os.remove(os.path.join(core.DIR_PRIMA, n + '__dritto.json')); e.scrivi(0); e.applica(); ok('anche senza la copia di allora, ritagliando di nuovo: gli stessi pixel', np.array_equal(A, pix(n))); e.scrivi(1); e.applica(); ok('e +1 rifatto e\' lo stesso +1', np.array_equal(b, pix(n))); e.scrivi(0); e.applica(); p.js('()=>closeCmpNow()')


def prova_comandi(p, n):
    print('4. NUMERO, TASTI, RESET, APPLY'); e = Edit(p); g = p.g; e.apri(n); ok('all\'inizio APPLY e\' spento', e.spento()); e.scrivi('-3,4'); ok('il numero si scrive (anche con la virgola)', e.v() == -3.4 and e.testo() == '-3.4°' and not e.spento(), e.testo())
    ok('sta anche in "changed"', 'straighten 0.0° → -3.4°' in p.js("()=>document.querySelector('#rpDiff').textContent"), p.js("()=>document.querySelector('#rpDiff').textContent")); e.scrivi(25); ok('mai oltre 10', e.v() == 10); e.scrivi(0); ok('tornato all\'angolo di prima: APPLY spento', e.spento())
    g.locator('#rpDr input[type=range]').focus(); g.keyboard.press('ArrowRight'); g.keyboard.press('ArrowRight'); e.pronta(); ok('le frecce sul cursore: un decimo alla volta', e.v() == .2, e.v()); g.locator('#drB [data-d="0.1"]').click(); e.pronta(); ok('+0.1°', e.v() == .3, e.v()); g.locator('#rpDr .rx span').dblclick(); e.pronta(); ok('doppio clic: 0', e.v() == 0 and e.spento(), e.v())
    e.scrivi(1.2); e.applica(); p.js('()=>closeCmpNow()'); e.apri(n); ok('riaperta: il numero salvato, APPLY spento', e.testo() == '+1.2°' and e.spento()); e.scrivi(4); g.click('#drR'); e.pronta(); ok('reset della sezione: l\'angolo dell\'apertura', e.v() == 1.2 and e.spento(), e.v())
    p.js("()=>rpSet('contrasto',20)"); e.scrivi(-2); g.click('#rpReset'); g.wait_for_timeout(300); e.pronta(); ok('RESET ALL: angolo dell\'apertura e ritocchi a zero', e.v() == 1.2 and not p.js('()=>+(RP.p.reg.contrasto||0)') and p.js('()=>!RP.p.ruota&&RP.data.size.join()') == ','.join(map(str, Image.open(file(n)).size)) and e.spento(), e.v()); e.scrivi(0); e.applica(); p.js('()=>closeCmpNow()')


def riga(e, q, j=0.0):
    b = e.g.locator('#cmpW').bounding_box(); (x0, y0), (x1, y1) = [(b['x'] + x * b['width'], b['y'] + y * b['height']) for x, y in q]; e.g.mouse.move(x0, y0); e.g.mouse.down(); e.g.mouse.move((x0 + x1) / 2, (y0 + y1) / 2 + 3, steps=3); e.g.mouse.move(x1, y1, steps=4)


def prova_livella(p, n):
    print('5. LEVEL'); e = Edit(p); g = p.g; a = pix(n); dritta = bordo(a)[0]; e.apri(n); e.scrivi(3.3); e.applica(); b = pix(n); inc, q = bordo(b); ok('la foto di prova e\' storta', abs(inc - dritta - 3.3) < .1, f'{inc:+.2f}')
    g.click('#drL'); ok('level in mano: griglia e mirino', p.js("()=>document.querySelector('#cmpView').matches('.livella.dritta')")); g.keyboard.press('Escape'); g.wait_for_timeout(150); ok('Esc posa lo strumento e EDIT resta aperta', p.aperta('#cmp') and not p.js('()=>DR.liv') and not p.aperta('#cmpAsk'))
    g.click('#drL'); g.click('#cmpSide [data-neu] >> visible=true'); ok('un altro strumento posa level, e level posa quello', not p.js('()=>DR.liv') and p.js('()=>!!XP.pesca')); g.click('#drL'); ok('...e viceversa', p.js('()=>DR.liv&&!XP.pesca')); riga(e, q); t = p.js("()=>document.querySelectorAll('#drSvg path').length"); ok('la riga si vede mentre si tira', t == 4, t); g.mouse.up(); g.wait_for_function('()=>!DR.liv', timeout=8000); e.pronta(); print('     ', p.js('()=>DETTI.slice(-1)[0]'), e.v())
    e.applica(); f = bordo(pix(n))[0]; ok('la foto esce dritta (entro 0,15 gradi)', abs(f) <= .15, f'{f:+.3f}'); p.js('()=>closeCmpNow()'); e.apri(n); ok('un angolo di LEVEL non si arrotonda toccando la casella', (lambda v: (g.locator('#rpDr .rv').click(), g.locator('#rpDr .rv').press('Enter'), g.wait_for_timeout(200), e.v() == v)[-1])(e.v()), e.v()); p.js('()=>drVai(.03)'); e.pronta(); e.scrivi(0); ok('0 scritto vuol dire 0, anche da 0,03', e.v() == 0, e.v()); p.js('()=>drVai(.03)'); e.pronta(); g.locator('#rpDr .rx span').dblclick(); e.pronta(); ok('e anche il doppio clic', e.v() == 0, e.v()); (e.spento() or e.applica()); p.js('()=>closeCmpNow()'); ok('dopo LEVEL si torna alla scansione', np.array_equal(a, pix(n)))


def prova_ritocchi(p, n):
    print('6. LUCE, RITOCCHI SALVATI, PUNTI A MANO'); e = Edit(p); g = p.g; a = byte(n); A = pix(n); e.apri(n); p.js("()=>rpSet('espo',.5)"); p.pronto(); c = len(copie(n)); e.scrivi(2); r = p.js('()=>[RP.p.reg.espo, RP.last.params.reg.espo, RP.dirty]'); ok('la luce non applicata resta quando cambia l\'angolo', r == [.5, .5, True], r)
    e.applica(); ok('angolo e luce in una scrittura sola', len(copie(n)) == c + 1 and core.rest_params(n)['reg']['espo'] == .5 and gradi(n) == 2, len(copie(n)) - c); o, b = pix(n, core.DIR_ORIG), pix(n); L = core._rest_load(n); q = core.rest_render(n, core.rest_params(n))[0][..., ::-1]
    ok('il file = l\'originale ritagliato, con la luce sopra', np.array_equal(q, b[..., :3]) and b[..., :3].mean() > o[..., :3].mean() + 5); G = giro(A, o); ok('anche l\'originale tenuto da parte e\' girato', abs(G[0] - 2) <= .1, f'{G[0]:+.3f}')
    e.scrivi(-1); e.applica(); ok('la luce salvata resta dopo un altro ritaglio', core.rest_params(n)['reg']['espo'] == .5 and gradi(n) == -1); G = giro(A, pix(n, core.DIR_ORIG)); ok('sempre dalla grezza: -1, non 2 e poi -3', abs(G[0] + 1) <= .1, f'{G[0]:+.3f}')
    # un puntino segnato a mano segue la foto
    if not p.js('()=>RP.p.polvere'): g.locator('#rpDust').click(); p.pronto()
    W, H = p.js('()=>RP.data.size'); x, y = round(W * .3), round(H * .4); p.js("([x,y])=>{ RP.p.aggiungi=[[x,y,12]]; rpChange() }", [x, y]); p.pronto(); e.applica(); prima = pix(n, core.DIR_ORIG); e.scrivi(2.5); X, Y, _ = p.js('()=>RP.p.aggiungi[0]'); e.applica(); dopo = pix(n, core.DIR_ORIG); s = core.rest_params(n)['aggiungi']
    M = cv2.getRotationMatrix2D((X, Y), 3.5, 1); M[:, 2] += 40 - np.float64([X, Y]); u = cv2.warpAffine(dopo, M, (81, 81), flags=cv2.INTER_CUBIC)[..., 1]; z = prima[y - 40:y + 41, x - 40:x + 41, 1]; k = float(cv2.matchTemplate(cv2.copyMakeBorder(u, 6, 6, 6, 6, cv2.BORDER_REPLICATE), z, cv2.TM_CCOEFF_NORMED)[4:9, 4:9].max())
    ok('il puntino segnato a mano resta sullo stesso pezzo di foto (entro 2 pixel)', s == [[X, Y, 12]] and k > .9, f'({x},{y}) -> ({X},{Y}), somiglianza {k:.3f}'); e.scrivi(-1); ok('e tornando indietro torna al suo posto', core.math.hypot(p.js('()=>RP.p.aggiungi[0][0]') - x, p.js('()=>RP.p.aggiungi[0][1]') - y) < .2)
    g.click('#rpReset'); g.wait_for_timeout(300); e.pronta(); e.scrivi(0); p.js("()=>{ RP.p.polvere=RP.p.restauro=false; rpChange() }"); p.pronto(); e.applica(); ok('tolto tutto, a 0: la scansione byte per byte, senza resti', byte(n) == a and not os.path.exists(os.path.join(core.DIR_ORIG, n + '.json')) and n not in core.tagli_load()); p.js('()=>closeCmpNow()')
    # angolo cambiato con la prova della luce ancora in viaggio, e APPLY subito
    e.apri(n); p.js("()=>{ rpSet('sat',-100); drVai(1.7); rpApplyNow() }"); g.wait_for_function('()=>!RP.salva&&!RP.dirty', timeout=90000); ok('APPLY premuto subito: prende tutto', gradi(n) == 1.7 and core.rest_params(n)['reg']['sat'] == -100); g.click('#rpReset'); e.pronta(); e.scrivi(0); e.applica(); p.js('()=>closeCmpNow()'); ok('e si torna indietro', np.array_equal(A, pix(n)))


def prova_laboratorio(p, n):
    print('7. REGOLAZIONI DEL LABORATORIO E QUARTI DI GIRO'); e = Edit(p); t = core.engine.tune_clean({'margine': .4, 'tipo': 'dritta', 'lati': {'t': -1.0}, 'tocchi': [{'m': 1, 'r': 1.5, 'p': [[20, 20]]}]}); r = post('/api/cutlab', {'action': 'apply', 'name': n, 'tune': t}); ok('regolazioni salvate dal laboratorio', r.get('ok') and aspetta(lambda: post('/api/cutlab', {'action': 'status'}).get('stati', {}).get(n) == 'salvata', 90)); p.g.wait_for_timeout(500); A = pix(n)
    e.apri(n); e.scrivi(1.5); e.applica(); q = core.tagli_load()[n]; ok('cambia solo l\'angolo', dict(q, ruota=0.0) == dict(t, ruota=0.0) and q['ruota'] == 1.5); G = giro(A, pix(n)); ok('la foto col suo taglio, girata di 1,5', abs(G[0] - 1.5) <= .1, f'{G[0]:+.3f}'); e.scrivi(0); e.applica(); ok('e ritorno', np.array_equal(A, pix(n)) and core.tagli_load()[n] == t); p.js('()=>closeCmpNow()')
    post('/api/rotate', {'name': n, 'k': 1}); p.g.wait_for_timeout(1500); A = pix(n); e.apri(n); e.scrivi(2); e.applica(); G = giro(A, pix(n)); ok('girata di un quarto: resta di traverso com\'era, piu\' 2 gradi', abs(G[0] - 2) <= .1, f'{G[0]:+.3f}'); e.scrivi(0); e.applica(); ok('e ritorno', np.array_equal(A, pix(n))); p.js('()=>closeCmpNow()')
    e.apri(n); e.scrivi(1); e.applica(); p.js('()=>closeCmpNow()'); post('/api/rotate', {'name': n, 'k': 3}); p.g.wait_for_timeout(1500); B = pix(n); e.apri(n); e.scrivi(0); e.applica(); ok('girata a mano tra un angolo e l\'altro: non torna il file di traverso', abs(giro(B, pix(n))[0] + 1) <= .1, giro(B, pix(n))[0]); p.js('()=>closeCmpNow()')


def prova_spenta(p, n):
    print('8. FOTO CHE NON SI POSSONO RITAGLIARE'); e = Edit(p); gz = os.path.join(core.DIR_GREZZE, core.LY.raw_name(n)); via = gz + '.via'; os.replace(gz, via)
    tipi = open(core.TIPI_FILE, encoding='utf-8').read()
    try:
        S_ = lambda: p.js("()=>[document.querySelector('#rpDr').classList.contains('na'), document.querySelector('#drT').textContent, [...document.querySelectorAll('#rpDr .cbody input,#rpDr .cbody button')].every(x=>x.disabled), getComputedStyle(document.querySelector('#drT')).opacity]")
        e.apri(n); r = S_(); ok('senza la grezza', r[0] and r[2] and 'raw scan' in r[1] and r[3] == '1', r); p.js("()=>drVai(3)"); ok('e l\'angolo non si muove', e.v() == 0 and e.spento()); p.js("()=>rpSet('espo',.2)"); p.pronto(); ok('il resto di EDIT funziona', not e.spento()); p.js('()=>closeCmpNow()')
        os.replace(via, gz)
        for det, parola in (('already cropped (dropped file)', 'already cropped'), ('whole glass, nothing cut · straightened', 'whole glass'), ('cut off: the box as drawn on the glass', 'CUT off')):
            d = json.loads(tipi); d[n] = {'tipo': 'rettangolo', 'dettaglio': det}; open(core.TIPI_FILE, 'w', encoding='utf-8').write(json.dumps(d)); e.apri(n); r = S_(); ok(det.split(' (')[0].split(' ·')[0], r[0] and r[2] and parola in r[1], r[1]); p.js('()=>closeCmpNow()')
        open(core.TIPI_FILE, 'w', encoding='utf-8').write(tipi); b = open(gz, 'rb').read(); shutil.copy(os.path.join(FOTO, '0_0481.png'), gz); a = byte(n); e.apri(n); e.g.locator('#drB [data-d="0.1"]').click(); e.g.wait_for_function("()=>!DR.puo", timeout=90000); p.pronto(); r = S_(); ok('una grezza di un\'altra foto: si spegne da sola e non tocca niente', r[0] and 'different picture' in r[1] and e.v() == 0 and e.spento() and byte(n) == a, r[1]); p.js('()=>closeCmpNow()'); open(gz, 'wb').write(b)
    finally:
        open(core.TIPI_FILE, 'w', encoding='utf-8').write(tipi)
        if os.path.exists(via): os.replace(via, gz)
    ok('un fotogramma di pellicola: la frase', not core.dritto_stato('R0001_01')['puo'] and 'Film' in core.dritto_stato('R0001_01')['perche'])


def prova_menu(p, n):
    print('9. TASTO DESTRO E TESTI'); g = p.g; p.js("()=>{ closeCmpNow(); document.querySelector('#rpDr').classList.add('closed') }"); g.locator(f'.card[data-n="{n}"]').click(button='right'); b = g.locator('#ctxM [data-a="dritta"]'); ok('la voce c\'e\'', b.count() == 1 and b.inner_text().lower().startswith('straighten'), b.inner_text()); b.click(); p.pronto()
    ok('EDIT si apre con la sezione pronta', p.js("()=>{ const s=document.querySelector('#rpDr'), r=s.getBoundingClientRect(); return RP.name&&!s.classList.contains('closed')&&r.height>60&&document.activeElement===s.querySelector('input[type=range]') }") and p.js('()=>RP.name') == n); p.js('()=>closeCmpNow()')


TAGLIATI = """()=>[...document.querySelectorAll('#rpDr button,#rpDr .cnum,#rpDr span,#rpDr b,#rpDr .rv,#rpDiff li,.cact button')].filter(e=>e.offsetWidth&&(e.scrollWidth>e.clientWidth+1&&getComputedStyle(e).display!=='inline'||e.getBoundingClientRect().right>innerWidth+1)).map(e=>e.id+':'+(e.textContent||e.value))"""


def prova_testi(br, n):
    for w, h in ((1280, 720), (1560, 980)):
        for l in ('en', 'it', 'fr', 'es', 'de'):
            p = R.Pagina(br, w, h, l); e = Edit(p); e.apri(n); T = p.js(TAGLIATI); e.trascina(1.5, lascia=False); e.g.wait_for_timeout(500); T += p.js(TAGLIATI)
            if SCATTI and (w, l) in ((1560, 'en'), (1280, 'de')): p.g.screenshot(path=os.path.join(SCATTI, f'edit_straighten_{w}x{h}_{l}.png'))
            e.g.mouse.up(); e.pronta(); p.g.click('#drL'); T += p.js(TAGLIATI); p.js("()=>{ drNiente('This picture is the whole glass, not cut (CUT > WHOLE): there is no cut to turn.') }"); T += p.js(TAGLIATI)
            m = p.js("()=>{ const B=[...document.querySelectorAll('#drB button')].map(b=>b.getBoundingClientRect()); return Math.max(...B.map(b=>b.width))-Math.min(...B.map(b=>b.width))<1.5&&Math.max(...B.map(b=>b.height))===Math.min(...B.map(b=>b.height)) }"); ok(f'{l}, {w} x {h}: niente testo tagliato, tasti della stessa misura', not T and m and not p.err, (T[:3], m, p.err[:1])); p.c.close()


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    solo = sys.argv[1:]; vuole = lambda k: not solo or k in solo; sv = R.avvia()
    try:
        post('/api/scanner', {'backend': 'cartella', 'name': 'FOLDER'}); post('/api/setup_done', {})
        with sync_playwright() as pw:
            br = pw.chromium.launch(); p = R.Pagina(br); N = []
            for f in ('5_0657.png', '4_0653.png'): g = set(pronte()); arriva(f); post('/api/auto', {}); aspetta(lambda: set(pronte()) - g, 150); p.fermo(); N += list(set(pronte()) - g); time.sleep(2)
            print('     foto:', N)
            for k, f, n in (('ferma', prova_ferma, N[0]), ('due', prova_due, N[0]), ('avanti', prova_avanti_indietro, N[1]), ('comandi', prova_comandi, N[0]), ('livella', prova_livella, N[0]), ('ritocchi', prova_ritocchi, N[0]), ('laboratorio', prova_laboratorio, N[1]), ('spenta', prova_spenta, N[0]), ('menu', prova_menu, N[0])):
                if vuole(k): f(p, n)
            p.chiudi()
            if vuole('testi'): prova_testi(br, N[0])
            br.close()
        with open(core.LOG, encoding='utf-8') as fh: t = [b for b in fh.read().split('Traceback')[1:] if 'different picture' not in b]
        ok('nessun errore nel registro', not t, '\n'.join(t)[:900])
    finally: sv.kill(); sv.wait(); os.chdir(R.ROOT); os.environ.get('SCN_TIENI') or shutil.rmtree(BASE, ignore_errors=True)
    print('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(bool(KO))
