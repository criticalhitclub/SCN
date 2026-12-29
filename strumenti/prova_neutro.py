"""SCN - PROVA DEL FRENO DEL CONTAGOCCE (5.34) (strumento di sviluppo, non serve per usare il programma).

In una stampa vecchia la carta e' ingiallita molto piu' delle ombre: togliere tutto il giallo della carta portava la foto al blu, e SCN diceva "fatto".
Qui, su scansioni VERE (la cartella di SCN_FOTO, se no /tmp/demo/foto: sei stampe a 600 dpi e un vetro con otto stampe), si clicca sul cielo, sul bordo di
carta, su un grigio e su una zona scura, col restauro e senza, e si misura dove finiscono i toni quasi neutri delle ombre, dei mezzi toni e delle luci.
"come prima" = la stessa funzione col freno spento.

Le DOMINANTI UNIFORMI non sono scansioni: sono fatte qui, aggiungendo in Lab lo stesso colore a tutti i toni (di una foto a colori vera, e di due stampe vere rese
prima neutre). Lo stesso per la stampa con la sola carta gialla e per il negativo di una stampa ingiallita. I rifiuti e i conti di prima: prova_esperto.py.

  python strumenti/prova_neutro.py        esce con 1 se una prova non passa · SCN_USCITA=cartella: ci scrive le strisce originale | come prima | adesso"""
import sys, os, glob, shutil, tempfile, json, time, socket, subprocess, urllib.request, types, base64
from dove import PROG as ROOT
FOTO = os.environ.get('SCN_FOTO') or '/tmp/demo/foto'
if not os.path.exists(os.path.join(FOTO, 'vetro.png')): print(f'SALTATA: servono le scansioni vere in {FOTO}: scegli la cartella con SCN_FOTO'); sys.exit(0)
TMP = tempfile.mkdtemp(prefix='scn_neutro_')
for f in glob.glob(os.path.join(ROOT, '*')):
    b = os.path.basename(f)
    if os.path.isfile(f) and b.endswith(('.py', '.html', '.txt', '.svg', '.ico')) and b != 'log.txt': shutil.copy(f, TMP)
    elif b in ('rullini', 'lingue', 'temi', 'modelli', 'licenze'): shutil.copytree(f, os.path.join(TMP, b))
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np, cv2
import core, engine, esperto, film
KO = []; FRENO = esperto.freno; SPENTO = lambda lab, punto: ((lambda dopo: None), (lambda fascia: False)); USCITA = os.environ.get('SCN_USCITA')
FASCE = (('ombre', 8, 35), ('mezzi', 35, 70), ('luci', 70, 97)); TOLLERANZA = 2.0; MISURA = 0.4      # la tolleranza promessa, scritta anche qui; MISURA = l'errore di questa misura (8 bit, un'altra grandezza)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


# dove si clicca, a occhio, su ogni stampa tagliata (frazioni). Il bordo di carta si cerca da se', vicino al lato di sotto
STAMPE = {'0_0481': None, '1_0650': dict(cielo=(.4, .15), grigio=(.85, .45), scuro=(.7, .8)), '2_0514': dict(cielo=(.4, .25), grigio=(.07, .52), scuro=(.5, .75)),
          '3_0641': dict(cielo=(.12, .12), grigio=(.4, .27), scuro=(.45, .1)), '4_0653': dict(cielo=(.4, .06), grigio=(.25, .4), scuro=(.34, .86)), '5_0657': dict(cielo=(.75, .6), grigio=(.4, .92), scuro=(.7, .12))}
VETRO = [dict(cielo=(.5, .85), grigio=(.4, .35), scuro=(.05, .2)), dict(cielo=(.4, .3), grigio=(.3, .75), scuro=(.4, .9)), dict(cielo=(.5, .7), grigio=(.2, .35), scuro=(.45, .25)), dict(cielo=(.5, .8), grigio=(.15, .25), scuro=(.8, .3)),
         dict(cielo=(.3, .2), grigio=(.2, .6), scuro=(.08, .7)), dict(cielo=(.12, .4), grigio=(.4, .35), scuro=(.35, .3)), dict(cielo=(.4, .25), grigio=(.6, .55), scuro=(.5, .8)), dict(cielo=(.4, .2), grigio=(.4, .75), scuro=(.9, .5))]
CLIC = {}


def salva(nome, g, a, dpi, clic):
    r, s = core.restore_now(nome, g, None, a, dpi); engine.save_png(os.path.join(core.DIR_PRONTE, nome + '.png'), r, a, dpi); CLIC[nome] = clic


def archivio():
    """le stampe vere, tagliate dal motore di SCN e passate dalla strada della scansione"""
    for d in (core.DIR_PRONTE, core.DIR_ORIG, core.DIR_MINI): os.makedirs(d, exist_ok=True)
    core.QUALITY.update(polvere=False, restauro=True)
    for k, (f, clic) in enumerate(STAMPE.items()): g, a, _ = engine.straighten_and_cut(cv2.imread(os.path.join(FOTO, f + '.png')), 600); salva(f'CS_{k + 1:04d}', g, a, 600, clic)
    v = cv2.imread(os.path.join(FOTO, 'vetro.png'))
    for k, (r, _) in enumerate(engine.find_prints(v, 100)[0]):
        x, y, w, h = cv2.boundingRect(cv2.boxPoints(r).astype(int)); g, a, _ = engine.straighten_and_cut(v[max(0, y - 12):y + h + 12, max(0, x - 12):x + w + 12].copy(), 100); salva(f'CS_{k + 101:04d}', g, a, 100, VETRO[k] if k < len(VETRO) else dict(cielo=(.5, .2)))
    core._EXTRAS.shutdown(wait=True); core._EXTRAS = core._cf.ThreadPoolExecutor(1)


def zero(restauro): return {'polvere': False, 'restauro': restauro, 'forza': 1, 'quanto': 1, 'tieni': [], 'aggiungi': [], 'reg': {k: 0 for k in ('espo', 'contrasto', 'alte', 'ombre', 'bianchi', 'neri', 'temp', 'tinta', 'sat', 'vivid')}, 'esperto': esperto.base()}


def rendi(nome, p, lato=420):
    """la foto coi parametri p -> (BGR 0..1, alpha), piccola"""
    L, q, rd, rf, _d, _f = core._rest_stadi(nome, p); k = lato / max(L['g'].shape[:2]); z = lambda i: None if i is None else cv2.resize(i, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    a = z(L['a']); r = core._rest_finish(esperto.a16(z(rd)), None if rf is None else esperto.a16(z(rf)), a, q, False, {}, {'L': L, 'sc': k}); return r.astype(np.float32) / 65535, a


def toni(nome, p): r, a = rendi(nome, p); return cv2.cvtColor(r, cv2.COLOR_BGR2LAB)[a > 250]


def clic(nome, restauro, xy, freno=True):
    esperto.freno = FRENO if freno else SPENTO
    try: return core.rest_try(nome, zero(restauro), 1000, {'azione': 'bianco_neutro', 'x': xy[0], 'y': xy[1]})
    finally: esperto.freno = FRENO


def valori(r): g = r['params']['reg']; return float(g['temp']), float(g['tinta']), r['params']['esperto']['livelli'], (r['params']['esperto'].get('film') or {}).get('temp'), (r['params']['esperto'].get('film') or {}).get('tinta')


def bordo(nome):
    for y in (.985, .975, .965, .955, .945):
        if core.rest_try(nome, zero(False), 1000, {'azione': 'bianco_neutro', 'x': .5, 'y': y})['msg'][1] != 'fuori': return .5, y
    return .5, .94


def oltre(lab, u, prima):
    """per ogni fascia: quanto il quarto piu' spostato dei suoi toni sta oltre il neutro, nel verso della correzione (negativo = non ci arriva)"""
    o = {}
    for n, lo, hi in FASCE:
        m = (prima[:, 0] >= lo) & (prima[:, 0] < hi)
        if m.mean() >= .025: o[n] = float(np.percentile(lab[m, 1:] @ u, 75))
    return o


def prova_vere():
    print('1. stampe vere ingiallite: nessuna fascia finisce oltre il neutro (adesso · prima della correzione · come prima)'); quante = male = 0; dire = {}
    for n in CLIC:
        if CLIC[n] is None: continue
        punti = dict(CLIC[n], bordo=bordo(n))
        for restauro in (True, False):
            t0 = toni(n, zero(restauro))
            for dove, xy in punti.items():
                r, v = clic(n, restauro, xy), clic(n, restauro, xy, False); m = r['msg']; dire[m[0] if len(m) < 5 else (m[0], m[4])] = dire.get(m[0] if len(m) < 5 else (m[0], m[4]), 0) + 1; cosa = f'{n} {"restaurata" if restauro else "com\'e\'   "} {dove}'
                if m[0] == 'neutro_no' or m[1] <= .6: ok(cosa, m == v['msg'] and valori(r) == valori(v), m); continue
                L, q, *_ = core._rest_stadi(n, zero(restauro)); im, _a = rendi(n, zero(restauro), 1000); H, W = im.shape[:2]; y, x = int(xy[1] * (H - 1)), int(xy[0] * (W - 1)); c = cv2.cvtColor(im[max(0, y - 3):y + 4, max(0, x - 3):x + 4].mean((0, 1), keepdims=True), cv2.COLOR_BGR2LAB)[0, 0, 1:]; u = -c / np.hypot(*c)
                a, b, c_ = oltre(t0, u, t0), oltre(toni(n, r['params']), u, t0), oltre(toni(n, v['params']), u, t0); quante += 1; peggio = max(c_[k] - max(TOLLERANZA, a[k]) for k in c_); male += peggio > MISURA
                bene = all(b[k] <= max(TOLLERANZA, a[k]) + MISURA for k in b); (T0, I0, *_), (T1, I1, *_) = valori(r), valori(v)
                debole = all(abs(p) <= abs(z) + 1e-6 and p * z >= 0 for p, z in ((T0, T1), (I0, I1))); uguale = m[0] == 'neutro_meno' or valori(r) == valori(v) or m[2] <= .6      # il freno puo' fermarsi un soffio prima, col punto gia' neutro
                ok(cosa, bene and debole and uguale, f'temp {T0:+.1f} tint {I0:+.1f} (come prima {T1:+.1f} {I1:+.1f}) · ' + ' '.join(f'{k} {b[k]:+.1f} · {a[k]:+.1f} · {c_[k]:+.1f}' for k in b) + f' · {" ".join(str(z) for z in m)}')
    print(f'     {quante} correzioni: senza il freno {male} portavano una fascia oltre il neutro · esiti {dire}'); ok('il difetto c\'era davvero su queste stampe', male >= 10, male)


def tinta(g, da, neutra=False, solo_chiari=False):
    """la foto (resa prima neutra, se chiesto) con lo stesso colore Lab aggiunto a tutti i toni, o alla sola carta"""
    f = g.astype(np.float32) / 255; lab = cv2.cvtColor(f, cv2.COLOR_BGR2LAB); lab[..., 0] = 14 + lab[..., 0] * .74
    if neutra: lab[..., 1:] = 0
    lab[..., 1:] += np.float32(da) * (np.clip((lab[..., :1] - 72) / 10, 0, 1) if solo_chiari else 1); return (np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2BGR), 0, 1) * 255 + .5).astype(np.uint8)


def prova_uniformi():
    print('2. una dominante vera (uguale in tutti i toni) si toglie tutta, coi valori di prima fino all\'ultima cifra'); core.QUALITY.update(polvere=False, restauro=False); k = 200
    for nome, xy, neutra in (('CS_0001', (.27, .22), False), ('CS_0005', (.4, .06), True), ('CS_0004', (.3, .85), True)):
        L = core._rest_load(nome)
        for cosa, da in (('gialla', (2, 14)), ('magenta', (13, -3)), ('verde', (-11, 5)), ('azzurra', (-2, -12))):
            k += 1; n = f'CS_{k:04d}'; g = tinta(L['g'][..., :3], da, neutra); engine.save_png(os.path.join(core.DIR_PRONTE, n + '.png'), g, L['a'], 600); r, v = clic(n, False, xy), clic(n, False, xy, False)
            ok(f'{nome} {"a colori" if not neutra else "resa neutra"}, dominante {cosa}', valori(r) == valori(v) and r['msg'] == v['msg'] and r['msg'][0] == 'neutro' and r['msg'][1] > 4 and r['msg'][2] <= 1.5, f'temp {valori(r)[0]:+.1f} tint {valori(r)[1]:+.1f} · {r["msg"]}')
    for xy, dove in (((.27, .22), 'nuvola'), ((.5, .12), 'cielo')): r, v = clic('CS_0001', True, xy), clic('CS_0001', True, xy, False); ok(f'la foto a colori vera, {dove}: come prima', valori(r) == valori(v) and r['msg'] == v['msg'] and r['msg'][0] == 'neutro', f'temp {valori(r)[0]:+.1f} tint {valori(r)[1]:+.1f} · {r["msg"]}')
    L = core._rest_load('CS_0001'); lab = cv2.cvtColor(L['g'][..., :3].astype(np.float32) / 255, cv2.COLOR_BGR2LAB); q = np.clip((lab[..., :1] - 40) / 15, 0, 1); lab[..., 1:] = lab[..., 1:] * q + np.float32((3, 26)) * q; lab[..., 0] = 8 + lab[..., 0] * .8      # ombre neutre, il resto giallo
    engine.save_png(os.path.join(core.DIR_PRONTE, 'CS_0219.png'), (np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2BGR), 0, 1) * 255 + .5).astype(np.uint8), L['a'], 600); r, v = clic('CS_0219', False, (.27, .22)), clic('CS_0219', False, (.27, .22), False)
    ok('foto a colori con le ombre neutre e il resto giallo: ridotta anche li\'', r['msg'][0] == 'neutro_meno' and r['msg'][4] == '' and 0 < valori(r)[0] / valori(v)[0] < 1, f'temp {valori(r)[0]:+.1f} (come prima {valori(v)[0]:+.1f}) · {r["msg"]}')
    L = core._rest_load('CS_0005'); engine.save_png(os.path.join(core.DIR_PRONTE, 'CS_0220.png'), tinta(L['g'][..., :3], (1, 16), True, True), L['a'], 600); r = clic('CS_0220', False, (.4, .06)); v = valori(r)
    ok('stampa neutra con la sola carta gialla: il poco che si puo\', e dice che e\' la carta', r['msg'][0] == 'neutro_meno' and r['msg'][4] == 'carta' and 0 < abs(v[0]) < 20, f'temp {v[0]:+.1f} tint {v[1]:+.1f} · {r["msg"]}')
    p = json.loads(json.dumps(r['params'])); h = core.rest_try('CS_0220', p, 1000, {'azione': 'bianco_neutro', 'x': .4, 'y': .06}); ok('un secondo clic nello stesso punto non va oltre', h['msg'][4] == 'niente' and h['params']['reg'] == p['reg'], h['msg'])
    p['reg']['sat'] = -100; im, a = rendi('CS_0220', p); ok('il consiglio e\' vero: saturazione a -100 = bianco e nero puro', float(np.ptp(im[a > 250], axis=1).max()) < .003)


def prova_rullino():
    print('3. il tasto neutral della pellicola, sull\'anteprima (negativi e diapositive finti, fatti dalle stampe vere)'); import server
    H = server.HUB; ph = []
    for f in ('4_0653', '4_0653', '3_0641'): g = cv2.imread(os.path.join(FOTO, f + '.png'))[150:-150, 150:-150]; ph.append(cv2.resize(g, (900, 600), interpolation=cv2.INTER_AREA)[..., ::-1].astype(np.float32) / 255)
    prima, F0 = (H.worker, H.film_live, H.busy), dict(core.FILM)
    try:
        core.FILM.update(luce=0.0, contrasto=1.0, temp=0.0, tinta=0.0, autoimg=True); H.busy = False; H.film_live = True
        for kind in ('colore', 'diapo'):
            lin = [np.float32([.62, .36, .22]) * 10 ** (-(np.clip(p, .02, .98) * np.float32([.95, 1.05, 1.15]))) if kind == 'colore' else p ** 2.2 * .8 + .01 for p in ph]; st = film.roll_stats(lin, kind, None); arr = np.full((700, 3000, 3), .7, np.float32); fr = []
            for k, a in enumerate(lin): x = 50 + k * 980; arr[50:650, x:x + 900] = a; fr.append({'corners': [[x, 50], [x + 900, 50], [x + 900, 650], [x, 650]]})
            H.worker = types.SimpleNamespace(film={'arr': (np.clip(arr, 0, 1) * 65535).astype(np.uint16), 'mx': 65535.0, 'plan': {'gamma': 1.0, 'stats': st, 'kind': kind, 'frames': fr}, 'pdpi': 100, 'pv': 1}, busy=False)
            au, m = film.measure_auto(film._inner(lin[0]), st), film.measure_m(lin[0], st); lab = lambda t, ti: cv2.cvtColor(np.clip(film.convert_frame(lin[0], st, True, m=m, temp=t, tint=ti, auto=au), 0, 1).astype(np.float32), cv2.COLOR_RGB2LAB); o = lab(0, 0)
            for dove, (x, y) in (('cielo', (.4, .1)), ('grigio', (.25, .45))):
                q = ((50 + x * 900) / 3000, (50 + y * 600) / 700); core.FILM.update(temp=0.0, tinta=0.0); r = H.cmd_bianco_neutro(*q); esperto.freno = SPENTO; v = H.cmd_bianco_neutro(*q); esperto.freno = FRENO
                if not r.get('ok'): ok(f'{kind} {dove}', r == v, r); continue
                c = o[int(y * 600) - 2:int(y * 600) + 3, int(x * 900) - 2:int(x * 900) + 3, 1:].mean((0, 1)); u = -c / np.hypot(*c); O = o.reshape(-1, 3); a, b, c_ = (oltre(lab(z.get('temp', 0), z.get('tinta', 0)).reshape(-1, 3), u, O) for z in ({}, r, v))
                ok(f'{kind} {dove}: nessuna fascia oltre il neutro', all(b[k] <= max(TOLLERANZA, a[k]) + MISURA for k in b) and abs(r['temp']) <= abs(v['temp']) and abs(r['tinta']) <= abs(v['tinta']) and ('meno' in r or r == v), f'temp {r["temp"]:+.2f} tint {r["tinta"]:+.2f} (come prima {v["temp"]:+.2f} {v["tinta"]:+.2f}) · ' + ' '.join(f'{k} {b[k]:+.1f} · {a[k]:+.1f} · {c_[k]:+.1f}' for k in b) + f' · {r.get("meno", "")}')
                if 'meno' in r: core.FILM.update(temp=r['temp'], tinta=r['tinta']); h = H.cmd_bianco_neutro(*q); ok(f'{kind} {dove}: un secondo clic non va oltre', abs(h['temp']) <= abs(r['temp']) + .051 and abs(h['tinta']) <= abs(r['tinta']) + .051, h)
    finally: H.worker, H.film_live, H.busy = prima; core.FILM.clear(); core.FILM.update(F0); esperto.freno = FRENO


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


def prova_pagina():
    print('4. la finestra: quello che dice, e il tasto apply')
    try: from playwright.sync_api import sync_playwright
    except ImportError: print('  SALTATE: manca Playwright'); return
    for porta in range(8781, 8799):
        with socket.socket() as s:
            if s.connect_ex(('127.0.0.1', porta)): break
    sv = subprocess.Popen([sys.executable, '-c', AVVIA, TMP, str(porta)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); base = f'http://127.0.0.1:{porta}'
    post = lambda u, d: urllib.request.urlopen(urllib.request.Request(base + u, json.dumps(d).encode(), {'Content-Type': 'application/json'}), timeout=20).read()
    try:
        for _ in range(60):
            try: urllib.request.urlopen(base + '/', timeout=2).read(); break
            except OSError: time.sleep(.5)
        time.sleep(1); post('/api/scanner', {'backend': 'cartella', 'name': 'FOLDER'}); post('/api/setup_done', {})
        with sync_playwright() as p:
            try: br = p.chromium.launch()
            except Exception as e: print('  SALTATE: Playwright non ha il suo browser: ' + str(e).split('\n')[0][:80]); return
            g = br.new_page(viewport={'width': 1600, 'height': 950}); err = []; g.on('pageerror', lambda e: err.append(str(e))); g.add_init_script("localStorage.setItem('scn_lang','en')"); g.goto(base + '/'); g.wait_for_timeout(2500); g.keyboard.press('Escape'); g.evaluate("()=>document.querySelectorAll('.modal.on').forEach(x=>x.classList.remove('on'))")
            pronto = lambda: (g.wait_for_timeout(250), g.wait_for_function("()=>RP.name&&RP.last&&document.querySelector('#cmpBusy').hidden", timeout=60000)); spento = lambda: g.evaluate("()=>document.querySelector('#rpApply').disabled")
            def apri(n): g.evaluate("n=>{ closeCmpNow(); RP.last=null; openCmp(n) }", n); pronto()
            g.evaluate("()=>{ window.DETTI=[]; window.RISPOSTA=/NEUTRAL|COLOUR CAST|WOULD TINT|TOO DARK|TOO BRIGHT|CLICK INSIDE/; const t=toast; window.toast=(a,b)=>{ DETTI.push(a); return t(a,b) } }")
            def tocca(x, y):
                """un clic col contagocce -> la sua risposta. Si aspetta il toast che risponde a QUESTO clic: gli altri (salvato, preset, l'invito a cliccare) possono arrivare in mezzo"""
                g.evaluate("()=>{ DETTI.length=0 }"); g.locator('#cmpSide [data-sec="colour"] [data-neu]').scroll_into_view_if_needed(); g.click('#cmpSide [data-sec="colour"] [data-neu]'); b = g.locator('#cmpW').bounding_box(); g.mouse.click(b['x'] + b['width'] * x, b['y'] + b['height'] * y); g.wait_for_function("()=>DETTI.some(t=>RISPOSTA.test(t))", timeout=60000); pronto()
                return g.evaluate("()=>[DETTI.filter(t=>RISPOSTA.test(t)).pop(), RP.p.reg.temp||0, RP.p.reg.tinta||0, document.querySelector('#rpRegColour [data-k=temp] .rv').value]")
            F0 = os.path.getmtime(os.path.join(core.DIR_PRONTE, 'CS_0005.png')); apri('CS_0005'); ok('appena aperta: apply spento', spento()); T = tocca(.4, .06)
            ok('4_0653, cielo: lo dice, coi valori dei cursori', T[0].startswith('LESS COLOUR CAST · THE PAPER HAS YELLOWED MORE THAN THE SHADOWS · TEMPERATURE ' + T[3] + ', TINT ') and T[0].endswith('SATURATION TO -100') and -60 < T[1] < -10, T)
            ok('apply acceso, e niente scritto', not spento() and os.path.getmtime(os.path.join(core.DIR_PRONTE, 'CS_0005.png')) == F0); T = tocca(.4, .06); ok('di nuovo li\': niente di piu\'', T[0] == 'NOTHING CHANGED · IT WOULD TINT THE SHADOWS', T)
            if USCITA: g.evaluate("()=>{ RP.p.reg.temp=0; RP.p.reg.tinta=0; rpChange() }"); pronto(); tocca(.4, .06); g.screenshot(path=os.path.join(USCITA, 'finestra.png'))
            g.evaluate("()=>{ RP.p.reg.temp=0; RP.p.reg.tinta=0; rpChange() }"); pronto(); ok('valori riportati dov\'erano: apply spento, "nothing"', spento() and 'nothing: as SCN did it' in g.inner_text('#rpDiff'))
            g.evaluate("()=>{ RP.p.reg.espo=.5; rpChange() }"); pronto(); a_ = spento(); g.click('#rpApply'); g.wait_for_function("()=>!RP.salva&&!RP.dirty", timeout=60000); b_ = spento(); g.evaluate("()=>{ RP.p.reg.espo=0; rpChange() }"); pronto(); ok('salvata una modifica, tornare a come l\'ha fatta SCN e\' una modifica: apply acceso', [a_, b_, spento()] == [False, True, False], [a_, b_, spento()])
            g.evaluate("()=>{ RP.p.reg.espo=.5; rpChange() }"); pronto(); ok('... e tornare a quella salvata no', spento()); apri('CS_0201'); T = tocca(.27, .22); ok('dominante vera: il messaggio di sempre', T[0].startswith('NO COLOUR CAST LEFT · TEMPERATURE ' + T[3] + ', TINT ') and not spento(), T)
            t = g.evaluate("()=>neuFrase({come:'meno',f:'mezzi',v:[slVal('temp',-.15),slVal('tinta',.15)]})[0]"); ok('pellicola ridotta: il messaggio', t == 'LESS COLOUR CAST · ANY MORE WOULD TINT THE MID-TONES · TEMPERATURE \u22120.15, TINT +0.15', t)
            t = g.evaluate("()=>[['rettangolo','whole glass, nothing cut · straightened'],['rettangolo','messo a mano'],['dritta','']].map(([tipo,tipo_det])=>tipoLabel({tipo,tipo_det}))"); ok('scheda di CUT > whole: WHOLE, non BY HAND', t[:2] == ['WHOLE', 'BY HAND'] and t[2], t); ok('nessun errore nella pagina', not err, err[:2]); br.close()
    finally: sv.kill(); sv.wait()


def strisce():
    """originale | come prima | adesso, per chi guarda"""
    for n, nome in (('CS_0005', '4_0653'), ('CS_0107', 'vetro 7'), ('CS_0108', 'vetro 8')):
        R = []
        for dove, xy in (('sky', CLIC[n]['cielo']), ('paper border', bordo(n))):
            for restauro in (True, False):
                r, v = clic(n, restauro, xy), clic(n, restauro, xy, False); Q = []
                for t, p in (('original' + (' (as SCN restored it)' if restauro else ' (auto restore off)'), zero(restauro)), ('before: temp {:+.0f} tint {:+.0f}'.format(*valori(v)[:2]), v['params']), ('now: temp {:+.0f} tint {:+.0f}'.format(*valori(r)[:2]), r['params'])):
                    im, a = rendi(n, p, 620); a = a[..., None] / 255.; im = (im * a + .13 * (1 - a)) * 255; h, w = im.shape[:2]; c = np.full((h + 34, w + 14, 3), 33, np.uint8); c[28:28 + h, 7:7 + w] = im
                    if t[0] == 'o': cv2.drawMarker(c, (7 + int(xy[0] * w), 28 + int(xy[1] * h)), (40, 40, 230), cv2.MARKER_CROSS, 18, 2)
                    cv2.putText(c, f'{t} - click: {dove}' if t[0] == 'o' else t, (8, 19), cv2.FONT_HERSHEY_SIMPLEX, .48, (235, 235, 235), 1, cv2.LINE_AA); Q.append(c)
                R.append(np.hstack(Q))
        cv2.imwrite(os.path.join(USCITA, f'{nome.replace(" ", "_")}.jpg'), np.vstack(R), [cv2.IMWRITE_JPEG_QUALITY, 92])


if __name__ == '__main__':
    try:
        archivio(); prova_vere(); prova_uniformi(); prova_rullino(); USCITA and (os.makedirs(USCITA, exist_ok=True), strisce()); prova_pagina()
        log = os.path.join(TMP, 'log.txt'); t = open(log, encoding='utf-8').read() if os.path.exists(log) else ''; ok('nessun errore nel registro', 'Traceback' not in t, t[t.find('Traceback'):][:600] if 'Traceback' in t else '')
    finally: os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
    print('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(bool(KO))
