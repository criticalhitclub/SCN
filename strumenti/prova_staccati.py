"""SCN - PROVA DEI PANNELLI STACCATI (5.34) (strumento di sviluppo, non serve per usare il programma).

EDIT, il laboratorio di taglio e gli altri riquadri in una finestra loro. Qui non c'e' pywebview: si prova il ripiego (window.open della stessa
pagina), con scansioni vere (la cartella di SCN_FOTO, se no /tmp/demo/foto; senza, la prova si salta e lo dice). La parte di window.py e' in
prova_finestre.py. L'archivio e' provvisorio (l'attrezzatura e' quella di prova_rifiniture.py).
  1. funzione non usata: nessuna richiesta in piu', niente in stato.json; un clic sulla barra non fa partire niente
  2. staccare col tastino: la finestra mostra solo EDIT, con le modifiche non applicate; un cursore, lo zoom, APPLY, e la scheda in SCN si aggiorna
  3. da SCN un'altra foto: arriva di la', e se di la' c'e' da salvare lo chiede
  4. trascinare: dentro torna al suo posto, fuori si stacca dove si lascia il mouse; Esc annulla
  5. rimettere dentro (con le modifiche), chiudere, ricordarsi dove stava; valori strani in stato.json; la finestra che non nasce
  6. foto girata e cancellata in SCN mentre e' aperta di la'
  7. il laboratorio: un attrezzo, le modifiche al sicuro, salvare
  8. la domanda quando si chiude SCN; le finestre staccate che se ne vanno con lui
  9. l'editor dello scontorno di ANIMATION: un segno, un altro fotogramma, rimetti dentro, animazione cancellata
  10. gli altri riquadri: LOG, PEOPLE, SCANNER, FOLDER, SETTINGS, READING; lingua e aspetto in tutte le finestre; troppe finestre
  11. niente testo tagliato a 1280x720 in inglese e in tedesco; tasti della stessa misura accesi e spenti

  python strumenti/prova_staccati.py        esce con 1 se una prova non passa"""
import sys, os, json, shutil, time
import prova_rifiniture as R
from prova_rifiniture import ok, aspetta, post, pronte, arriva, core, KO, BASE, URL
from playwright.sync_api import sync_playwright
import pannelli
SCATTI = os.environ.get('SCN_SCATTI')                          # una cartella dove lasciare le schermate
scatto = lambda g, n: SCATTI and g.screenshot(path=os.path.join(SCATTI, n + '.png'))
NATO = {'cmp': "()=>RP.name&&RP.last&&!RP.volo&&!RP.t&&document.querySelector('#cmpBusy').hidden", 'labm': "()=>LAB.res&&LAB.res.ok&&LAB.shown&&LAB.shown.ok&&LAB.shown.q===2", 'aned': '()=>ED.on&&ED.b&&ED.mk===AN.cur&&!ED.att'}
stato = lambda: json.load(open(core.STATE, encoding='utf-8')).get('staccati')


def chiudendo(f):
    """un tasto o un clic che chiude la finestra: Playwright si lamenta se la pagina sparisce prima della risposta"""
    def g(*a, **k):
        try: return f(*a, **k)
        except Exception as e:
            if 'been closed' not in str(e): raise
    return g


def fuori(p, fa, w=1280, h=800):
    """fa() apre una finestra staccata -> la sua pagina, pronta"""
    with p.c.expect_page(timeout=20000) as e: fa()
    q = e.value; q.err = []; q.on('pageerror', lambda x: q.err.append(str(x))); q.set_viewport_size({'width': w, 'height': h}); q.click, q.keyboard.press = chiudendo(q.click), chiudendo(q.keyboard.press); q.wait_for_function("()=>typeof PAN!=='undefined'&&PAN.su", timeout=30000); p.g.wait_for_function('()=>!PAN.va', timeout=20000); return q


def pronto(q, id='cmp'): q.wait_for_timeout(250); q.wait_for_function(NATO[id], timeout=90000); q.wait_for_timeout(150)
def vivi(p): return p.js('()=>Object.keys(panVivi())')
def via(p, q=None): ok('la finestra staccata non c\'e\' piu\'', aspetta(lambda: not vivi(p) and (q is None or q.is_closed()), 12)); p.g.wait_for_timeout(200)
def acceso(q, s): return q.evaluate("s=>document.querySelector(s).classList.contains('on')", s)
def errori(*Q): ok('nessun errore nelle pagine staccate', not any(q.err for q in Q), [q.err[:2] for q in Q])



def ricorda(p):
    """EDIT staccato e richiuso: da qui si apre da solo nella sua finestra"""
    if not p.js("()=>panFuori('cmp')"): p.edit(pronte()[0]); q = fuori(p, lambda: p.g.click('#cmp .mstac')); pronto(q); q.click('#cmpX'); aspetta(lambda: not vivi(p), 12)


def prova_non_usata(p):
    print('1. FUNZIONE NON USATA'); g = p.g; R_ = []; f = lambda r: R_.append(r.url) if '/api/pannelli' in r.url or 'pannello=' in r.url else None; g.on('request', f); n = pronte()[0]
    p.edit(n); b = g.locator('#cmp .mtop').bounding_box(); x, y = b['x'] + 200, b['y'] + 20; g.mouse.click(x, y); g.mouse.move(x, y); g.mouse.down(); g.mouse.move(x + 5, y + 4); ok('un clic e un tremolio sulla barra non fanno niente', not p.js("()=>document.body.classList.contains('tira')")); g.mouse.up()
    m = p.js("()=>[...document.querySelectorAll('#cmp .mtop button')].map(b=>{ const r=b.getBoundingClientRect(); return [r.width,r.height] })"); ok('il tastino e\' grande come la x', len(m) == 2 and m[0] == m[1], m)
    g.keyboard.press('Escape'); g.wait_for_timeout(300); ok('Esc chiude EDIT come prima', not p.aperta('#cmp')); ok('nessuna richiesta, niente in stato.json', not R_ and stato() is None, R_); g.remove_listener('request', f)


def prova_edit(p):
    print('2. EDIT STACCATO'); g = p.g; n, n2 = pronte()[:2]; p.edit(n); scatto(g, 'edit_dentro'); p.js("()=>rpSet('espo',.4)"); p.pronto(); q = fuori(p, lambda: g.click('#cmp .mstac')); pronto(q)
    vede = q.evaluate("()=>[...document.querySelectorAll('.chassis,.modal,#updBar')].filter(x=>x.getClientRects().length).map(x=>x.id||x.className)"); ok('si vede solo EDIT, a tutta finestra', vede == ['cmp'] and q.evaluate("()=>{ const r=document.querySelector('#cmp .mbox').getBoundingClientRect(); return [r.x,r.y,r.width,r.height] }") == [0, 0, 1280, 800], vede)
    ok('titolo della finestra', q.title() == 'SCN · EDIT', q.title()); ok('le modifiche non applicate sono venute dietro', q.evaluate('()=>[RP.name,RP.p.reg.espo,RP.dirty]') == [n, .4, True]); ok('in SCN il riquadro e\' chiuso, e SCN lo sa', not p.aperta('#cmp') and aspetta(lambda: p.js('()=>panVivi().cmp') == {'nome': n, 'sporco': True}, 5), p.js('()=>S.pan')); scatto(q, 'edit_staccato')
    q.locator('#cmpSide .rg[data-k="contrasto"] input[type=range]').evaluate("x=>{ x.value=30; x.dispatchEvent(new Event('input')) }"); pronto(q); ok('un cursore', q.evaluate('()=>RP.last.params.reg.contrasto') == 30); q.keyboard.press('+'); ok('lo zoom da tastiera', q.evaluate('()=>RP.z') > 1.5); q.keyboard.press('0'); q.keyboard.press('1'); ok('prima / dopo', q.evaluate('()=>cmpMode') == 'before'); q.keyboard.press('3')
    q.keyboard.press('Enter'); q.wait_for_timeout(300); ok('Invio di la\' non fa partire lo scanner', not p.js('()=>S.busy'))
    src = lambda: p.js("n=>{ const i=document.querySelector(`.card[data-n=\"${n}\"] .ph img`); return i&&i.getAttribute('src') }", n); a = src(); f = os.path.join(core.DIR_PRONTE, n + '.png'); b = os.path.getmtime(f); q.click('#rpApply'); q.wait_for_function('()=>!RP.salva&&!RP.dirty', timeout=60000)
    ok('APPLY scrive la foto', os.path.getmtime(f) != b and core.rest_params(n)['reg']['espo'] == .4); ok('il toast esce di la\'', 'RESTORE SAVED' in q.evaluate("()=>document.querySelector('#toast').textContent")); ok('la scheda in SCN si aggiorna da sola', aspetta(lambda: src() != a, 10), src())
    print('3. UN\'ALTRA FOTO DA SCN'); p.js('n=>openCmp(n)', n2); pronto(q); ok('va nella finestra staccata, non qui', q.evaluate('()=>RP.name') == n2 and not p.aperta('#cmp') and len(p.c.pages) == 2); q.evaluate("()=>rpSet('espo',-.3)"); pronto(q)
    g.locator(f'.card[data-n="{n}"] .rb button.rs').click(force=True); q.wait_for_timeout(500); ok('con modifiche non applicate: la domanda di sempre', acceso(q, '#cmpAsk') and q.evaluate('()=>RP.name') == n2); q.click('#cmpAskC'); q.wait_for_timeout(400); ok('KEEP EDITING: si resta su quella', not acceso(q, '#cmpAsk') and q.evaluate('()=>[RP.name,RP.dirty]') == [n2, True])
    p.js('n=>openCmp(n)', n); q.wait_for_timeout(400); q.click('#cmpAskN'); pronto(q); ok('DISCARD: arriva l\'altra, e la prima non e\' cambiata', q.evaluate('()=>RP.name') == n and not (core.rest_params(n2) or {}).get('reg', {}).get('espo'))
    q.evaluate("()=>rpSet('sat',-20)"); pronto(q); p.js('n=>openCmp(n)', n2); q.wait_for_timeout(400); q.click('#cmpAskY'); aspetta(lambda: q.evaluate('()=>RP.name') == n2, 30); pronto(q); ok('APPLY: salva e apre l\'altra', core.rest_params(n)['reg'].get('sat') == -20)
    q.keyboard.press('Escape'); via(p, q); ok('si ricorda che era staccato, e dove', set((stato() or {}).get('cmp', {})) == {'x', 'y', 'w', 'h'}, stato()); errori(q)


def prova_trascina(p):
    print('4. TRASCINARE'); g = p.g; n = pronte()[0]; ricorda(p); q = fuori(p, lambda: p.js('n=>openCmp(n)', n)); pronto(q); ok('la volta dopo si apre gia\' staccato', not p.aperta('#cmp')); q.click('#cmp .mstac'); via(p, q); p.pronto(); ok('RIMETTI DENTRO: la foto e\' qui, e il ricordo e\' spento', p.aperta('#cmp') and p.js('()=>RP.name') == n and stato() is None, stato())
    b = g.locator('#cmp .mtop').bounding_box(); x, y = b['x'] + 300, b['y'] + 24; T = "()=>[!document.querySelector('#cmp .mbox').style.transform,document.querySelector('#panF').textContent,document.querySelector('#panF').className]"
    g.mouse.move(x, y); g.mouse.down(); g.mouse.move(x + 60, y + 160, steps=4); t = p.js(T); ok('dentro: il pannello segue il mouse, e una scritta dice che fare', not t[0] and 'outside SCN' in t[1], t); g.mouse.up(); g.wait_for_timeout(300); ok('lasciato dentro: tutto com\'era', p.aperta('#cmp') and p.js(T)[0] and not vivi(p) and len(p.c.pages) == 1)
    g.mouse.move(x, y); g.mouse.down(); g.mouse.move(-120, 300, steps=5); t = p.js(T); ok('fuori: lo dice', 'own window' in t[1] and t[2] == 'fuori', t); scatto(g, 'trascina_fuori'); g.keyboard.press('Escape'); ok('Esc annulla', p.js(T)[0] and p.aperta('#cmp')); g.mouse.up(); g.mouse.move(400, 300); ok('...e non si stacca niente', not vivi(p) and p.aperta('#cmp'))
    p.js("()=>{ window.APRI=[]; const o=window.open; window.open=(...a)=>{ APRI.push(a); return o.apply(window,a) } }"); g.mouse.move(x, y); g.mouse.down(); g.mouse.move(700, 400, steps=4); scatto(g, 'trascina')
    def lascia(): g.mouse.move(p.js('()=>innerWidth') + 260, 420, steps=4); g.mouse.up()
    q = fuori(p, lascia); pronto(q); a = p.js('()=>APRI[0]'); ok('lasciato fuori: nasce la finestra con la foto', q.evaluate('()=>RP.name') == n and a[:2] == ['/?pannello=cmp', 'scn_cmp'] and 'left=' in a[2] and 'width=1280,height=' in a[2], a)
    for s in ('#cmpX', '#rpReset'): ok(f'{s} si preme ancora', q.locator(s).is_enabled())
    q.click('#cmpX'); via(p, q); errori(q)


def prova_ricordo(p):
    print('5. RICORDO, VALORI STRANI, LA FINESTRA CHE NON NASCE'); g = p.g; n = pronte()[0]; ricorda(p); q = fuori(p, lambda: p.js('n=>openCmp(n)', n)); pronto(q); q.evaluate("()=>{ rpSet('espo',.9); drVai(1.5) }"); q.wait_for_function('()=>DR.g===DR.vera&&!DR.prep', timeout=90000); pronto(q); q.click('#cmp .mstac'); via(p, q); g.wait_for_function('()=>DR.g===DR.vera&&!DR.prep', timeout=90000); p.pronto()
    ok('rimesso dentro con le modifiche: luce e angolo', p.js('()=>[RP.p.reg.espo,DR.g,RP.dirty]') == [.9, 1.5, True] and p.js('()=>RP.p.ruota') == 1.5, p.js('()=>[RP.p.reg.espo,DR.g,RP.dirty,RP.p.ruota,RP.last.params]')); p.js('()=>closeCmpNow()')
    F = {'a': 1}; ok('valori strani: ignorati', pannelli.ricordo({'cmp': {'x': 'a', 'y': 5, 'w': float('nan'), 'h': 1e99}, 'labm': [1], 'setm99': {}, 'delm': {'x': 1, 'y': 1}}) == {'cmp': {}} and pannelli.ricordo('boh') == {} and pannelli.ricordo(None) == {})
    ok('un pannello che non e\' in elenco non si apre', all(_brutta(d) for d in ({'azione': 'apri', 'id': 'delm'}, {'azione': 'apri', 'id': 'http://x'}, {'azione': 'apri'}, {'azione': 'boh', 'id': 'cmp'}, {'azione': 'apri', 'id': ['cmp']})))
    p.js('()=>{ window.VERA=window.open; window.open=()=>null }'); p.edit(n); g.click('#cmp .mstac'); t = p.detto('INSIDE SCN'); g.wait_for_timeout(300); ok('finestra bloccata: EDIT resta qui, e si dice', p.aperta('#cmp') and p.js("()=>getComputedStyle(document.querySelector('#cmp')).visibility") == 'visible' and 'STAYS INSIDE SCN' in str(t) and stato() is None, t); p.js('()=>closeCmpNow()')
    # dentro pywebview: la finestra la fa window.py, e window.open non si usa mai
    p.js("()=>{ window.VISTO=[]; window.open=()=>{ VISTO.push('OPEN'); return null }; window.pywebview={api:{stacca:async(...a)=>{ VISTO.push(a); return {ok:false} },chiudi:async a=>{ VISTO.push(['chiudi',a]) },davanti:async()=>({ok:true})}} }"); p.edit(n); g.click('#cmp .mstac'); g.wait_for_function('()=>!PAN.va', timeout=8000); v = p.js('()=>VISTO')
    ok('con pywebview: chiede a window.py, mai window.open; un no lascia EDIT qui', v[0][0] == 'cmp' and v[0][2] is None and 'OPEN' not in v and p.aperta('#cmp'), v); p.js('()=>{ delete window.pywebview; window.open=VERA; closeCmpNow() }')


def _brutta(d):
    import urllib.error
    try: r = post('/api/pannelli', d); return not (isinstance(r, dict) and r.get('ok'))
    except urllib.error.HTTPError as e: return e.code == 400


def prova_cambia(p):
    print('6. FOTO GIRATA E CANCELLATA IN SCN'); g = p.g; n = pronte()[-1]; p.edit(n); q = fuori(p, lambda: g.click('#cmp .mstac')); pronto(q); a = q.evaluate('()=>RP.data.size'); q.evaluate("()=>rpSet('espo',.2)"); pronto(q); post('/api/rotate', {'name': n, 'k': 1}); aspetta(lambda: q.evaluate('()=>RP.data&&RP.data.size') == a[::-1], 30); pronto(q)
    ok('girata: si rilegge, e le modifiche restano', q.evaluate('()=>[RP.data.size,RP.p.reg.espo,RP.dirty]') == [a[::-1], .2, True], q.evaluate('()=>[RP.data.size,RP.p.reg.espo]')); post('/api/cancella', {'action': 'via', 'nomi': [n]}); aspetta(lambda: not acceso(q, '#cmp'), 15); t = q.evaluate("()=>document.querySelector('#panV').textContent"); ok('cancellata: pannello vuoto, e dice perche\'', n in t and 'no longer there' in t and q.is_visible('#panV'), t); scatto(q, 'edit_vuoto')
    q.keyboard.press('Escape'); q.keyboard.press('Delete'); q.wait_for_timeout(200); ok('vuoto, i tasti non fanno niente', not q.is_closed() and not p.js('()=>S.busy')); post('/api/cancella', {'action': 'rimetti'}); aspetta(lambda: n in pronte()); p.js('n=>openCmp(n)', n); pronto(q); ok('un\'altra foto si apre ancora li\'', q.evaluate('()=>RP.name') == n); q.reload(); q.wait_for_function('()=>PAN.su'); pronto(q); ok('ricaricata, riprende la foto che aveva', q.evaluate('()=>RP.name') == n)
    q.click('#cmp .mstac'); via(p, q); p.js('()=>closeCmpNow()'); errori(q)


def prova_laboratorio(p):
    print('7. IL LABORATORIO'); g = p.g; n, n2 = pronte()[:2]; lab = lambda: post('/api/cutlab', {'action': 'dirty?'}); p.js('n=>openLab(n)', n); g.wait_for_function(NATO['labm'], timeout=90000); g.click('#labMarg ~ button'); g.wait_for_timeout(300); ok('(c\'e\' una modifica)', p.js('()=>labDirty()')); q = fuori(p, lambda: g.click('#labm .mstac')); pronto(q, 'labm'); scatto(q, 'lab_staccato')
    ok('mostra solo il laboratorio, con la modifica e il suo UNDO', q.title() == 'SCN · CUT LAB' and q.evaluate('()=>[LAB.name,LAB.tune.margine,LAB.undo.length,labDirty()]') == [n, .1, 1, True] and not p.aperta('#labm'), q.evaluate('()=>[LAB.name,LAB.tune.margine,LAB.undo.length]'))
    aspetta(lambda: 'labm' in p.js('()=>Object.entries(panVivi()).filter(x=>x[1].sporco).map(x=>x[0])'), 5); ok('la domanda di chiusura e\' di quella finestra, non di SCN', lab()['dirty'] is False)
    q.click('#labRail [data-tool=erase]'); b = q.locator('#labOv').bounding_box(); q.mouse.move(b['x'] + b['width'] / 2, b['y'] + b['height'] / 2); q.mouse.down(); q.mouse.move(b['x'] + b['width'] / 2 + 60, b['y'] + b['height'] / 2, steps=5); q.mouse.up(); q.wait_for_timeout(400); ok('un attrezzo: la gomma', len(q.evaluate('()=>LAB.tune.tocchi')) == 1); q.keyboard.press('Control+z'); q.wait_for_timeout(300); ok('Ctrl+Z', not q.evaluate('()=>LAB.tune.tocchi.length'))
    p.js('n=>openLab(n)', n2); q.wait_for_timeout(400); ok('un\'altra foto: prima la domanda', acceso(q, '#labAsk')); q.keyboard.press('Escape'); q.wait_for_timeout(200); ok('Esc: si resta', not acceso(q, '#labAsk') and q.evaluate('()=>LAB.name') == n); q.click('#labm .mstac'); via(p, q); g.wait_for_function(NATO['labm'], timeout=90000); ok('rimesso dentro con la modifica', p.js('()=>[LAB.tune.margine,labDirty()]') == [.1, True] and aspetta(lambda: lab()['dirty'], 5))
    q = fuori(p, lambda: g.click('#labm .mstac')); pronto(q, 'labm'); f = os.path.join(core.DIR_PRONTE, n + '.png'); a = os.path.getmtime(f); q.click('#labApply'); ok('APPLY: la foto si ritaglia', aspetta(lambda: os.path.getmtime(f) != a, 90) and core.tagli_load()[n]['margine'] == .1); ok('la finestra resta li\', vuota, per la prossima', not q.is_closed() and q.is_visible('#panV')); p.detto('IS READY WITH THE NEW CUT', 30000); ok('SCN lo sa', any('IS READY' in x for x in p.js('()=>DETTI')))
    p.js('n=>openLab(n)', n2); pronto(q, 'labm'); ok('la prossima si apre li\'', q.evaluate('()=>LAB.name') == n2); q.click('#labX'); via(p, q); errori(q)


def prova_chiusura(p):
    print('8. CHIUDERE SCN'); g = p.g; n = pronte()[0]; p.edit(n) if not p.js("()=>panFuori('cmp')") else None; q = fuori(p, lambda: g.click('#cmp .mstac')); pronto(q)
    ok('niente da salvare: si puo\' chiudere', q.evaluate('()=>staccoEsce()') == 'chiudi' and acceso(q, '#cmp')); q.evaluate("()=>rpSet('espo',.7)"); pronto(q); r = q.evaluate('()=>staccoEsce()'); ok('modifiche: la domanda, con "discard and quit"', r == 'chiede' and acceso(q, '#cmpAsk') and q.text_content('#cmpAskN') == 'discard and quit'); q.click('#cmpAskC'); ok('KEEP EDITING: resta, e il tasto torna com\'era', not acceso(q, '#cmpAsk') and q.text_content('#cmpAskN') == 'discard')
    ok('la x della finestra: la stessa domanda', q.evaluate('()=>staccoX()') == 'chiede' and acceso(q, '#cmpAsk')); q.click('#cmpAskC'); ok('SCN non si aggiorna con modifiche di la\'', aspetta(lambda: p.js('()=>panSporchi()'), 5)); p.js('()=>aggNow()'); ok('...e lo dice', 'OTHER SCN WINDOWS' in str(p.detto('OTHER SCN WINDOWS')))
    p2 = R.Pagina(q_br(p), 1500, 900); ok('un\'altra pagina di SCN sa del pannello staccato', vivi(p2) == ['cmp']); p2.c.close(); g.close(run_before_unload=False); q.wait_for_timeout(1500); ok('SCN chiuso: la finestra con modifiche chiede, non sparisce', not q.is_closed() and acceso(q, '#cmpAsk')); q.click('#cmpAskN'); ok('DISCARD AND QUIT: si chiude', aspetta(lambda: q.is_closed(), 8)); errori(q)


def prova_scontorno(p):
    print('9. LO SCONTORNO DI ANIMATION'); g = p.g; N = pronte()[:2]; p.js('N=>anDaFoto(N)', N); g.wait_for_function('n=>AN.st&&anF().length===n&&!AN.st.mancano', arg=len(N), timeout=90000);
    aspetta(lambda: p.js('()=>AN.st.taglio&&!AN.st.mancano'), 60); p.js('()=>anEdita()'); g.wait_for_function(NATO['aned'], timeout=60000); scatto(g, 'scontorno_dentro'); k = p.js('()=>AN.cur'); q = fuori(p, lambda: g.click('#anStac')); pronto(q, 'aned'); scatto(q, 'scontorno_staccato')
    vede = q.evaluate("()=>[...document.querySelectorAll('header,main>*,.modal')].filter(x=>x.getClientRects().length).map(x=>x.id)"); ok('si vede solo l\'editor', vede == ['anStage'] and q.title() == 'SCN · CUT-OUT' and q.evaluate('()=>AN.cur') == k and not p.js('()=>ED.on'), vede)
    r = p.js('()=>AN.st.rev'); q.keyboard.press('e'); b = q.locator('#anEdV').bounding_box(); q.mouse.move(b['x'] + b['width'] / 2, b['y'] + b['height'] / 2); q.mouse.down(); q.mouse.move(b['x'] + b['width'] / 2 + 80, b['y'] + b['height'] / 2 + 10, steps=6); q.mouse.up(); ok('un colpo di gomma: SCN lo vede subito', aspetta(lambda: p.js('()=>AN.st.rev') > r and p.js('k=>anMosso!==0&&!!AN.st.file[AN.st.frames[anI(k)].f].mano', k), 20)); pronto(q, 'aned')
    q.keyboard.press('Enter'); q.keyboard.press('Delete'); q.wait_for_timeout(300); ok('Invio e Canc di la\' non toccano niente', not p.js('()=>S.busy') and p.js('()=>anF().length') == len(N)); q.keyboard.press('ArrowRight'); pronto(q, 'aned'); k2 = q.evaluate('()=>AN.cur'); ok('fotogramma dopo', k2 != k)
    p.js('k=>{ anScegli(k); anEdita() }', k); ok('edit cut-out in SCN: va di la\'', aspetta(lambda: q.evaluate('()=>ED.on&&AN.cur') == k, 8) and not p.js('()=>ED.on')); pronto(q, 'aned'); q.click('#anStac'); via(p, q); ok('rimesso dentro, sullo stesso fotogramma', aspetta(lambda: p.js('()=>ED.on&&AN.cur') == k, 10)); g.wait_for_function(NATO['aned'], timeout=30000)
    q = fuori(p, lambda: g.click('#anStac')); pronto(q, 'aned'); n = p.js('()=>AN.st.nome'); p.js("n=>anApi({action:'via',nome:n})", n); aspetta(lambda: not q.evaluate('()=>ED.on'), 10); q.wait_for_timeout(300); ok('animazione cancellata: vuota, e lo dice', 'no longer there' in q.text_content('#panV') and q.is_visible('#panV'), q.text_content('#panV')); ok('la x: niente da salvare', q.evaluate('()=>staccoX()') == 'chiudi'); q.close(); via(p); p.js("()=>setJob('photo')"); post('/api/pannelli', {'azione': 'dentro', 'id': 'aned'}); errori(q)


TAGLI = """id=>[...document.querySelectorAll('#'+id+' button,#'+id+' .csh b,#'+id+' .ttl,#panV *')].filter(b=>b.getClientRects().length&&b.scrollWidth>b.clientWidth+1&&getComputedStyle(b).display!=='inline').map(b=>(b.id||b.className)+': '+b.textContent.trim().slice(0,40))"""
ALTRI = (('logm', 'openLog()'), ('ppl', 'openPpl()'), ('devm', 'openDevs()'), ('foldm2', 'openFold()'), ('setm', 'openSet()'), ('readm', 'openRead()'))


def prova_altri(p):
    print('10. GLI ALTRI RIQUADRI'); g = p.g; ok('sono tutti nell\'elenco, e le domande no', set(p.js('()=>Object.keys(PANNELLI)')) == set(pannelli.ELENCO) and not {'delm', 'guim', 'pick', 'tool', 'repm', 'anx', 'anfo'} & set(pannelli.ELENCO))
    for id, apre in ALTRI:
        p.js('()=>{ ' + apre + ' }'); g.wait_for_timeout(700); m = p.js("id=>[...document.querySelectorAll('#'+id+' .mtop button')].map(b=>{ const r=b.getBoundingClientRect(); return [r.width,r.height] })", id); W, H = pannelli.ELENCO[id][1:]; q = fuori(p, lambda: g.click(f'#{id} .mstac'), W, H); aspetta(lambda: acceso(q, '#' + id), 10); q.wait_for_timeout(900); scatto(q, 'altri_' + id)
        t = q.evaluate(TAGLI, id); ok(f'{id}: solo lui, a tutta finestra, niente tagliato', q.evaluate("()=>[...document.querySelectorAll('.chassis,.modal')].filter(x=>x.getClientRects().length).map(x=>x.id)") == [id] and q.title() == pannelli.titolo(id) and not t and m[0] == m[1] and not p.aperta('#' + id), (t, m, q.title()))
        if id == 'logm': n = pronte()[0]; q.evaluate('n=>logScegli([n])', n); q.wait_for_function('()=>IP'); q.fill('#ip_title', 'Una prova'); p.js('n=>openLog([n])', pronte()[1]); ok('LOG: aprirlo su un\'altra foto salva quello che si stava scrivendo', aspetta(lambda: q.evaluate('()=>IP&&IP.nomi[0]') == pronte()[1], 10) and post('/api/iptc', {'action': 'leggi', 'nomi': [n]})['campi']['title'] == 'Una prova'); z = pronte()[-1]; riga = lambda: q.evaluate('z=>JSON.stringify(LOG.rows.find(r=>r.n===z)||0)', z); a = riga(); post('/api/cancella', {'action': 'via', 'nomi': [z]}); ok('LOG: di una foto cancellata in SCN lo sa subito', aspetta(lambda: riga() != a, 10), (a[:90], riga()[:90])); post('/api/cancella', {'action': 'rimetti'}); q.wait_for_timeout(900)
        if id == 'setm':
            q.evaluate("()=>SCN_I18N.set('de')"); ok('SETTINGS: la lingua cambia anche in SCN', aspetta(lambda: p.js('()=>SCN_I18N.lang') == 'de', 8)); q.evaluate("()=>SCN_I18N.set('en')"); aspetta(lambda: p.js('()=>SCN_I18N.lang') == 'en', 8); f = lambda x: x.evaluate("()=>document.querySelector('#temaCss').getAttribute('href')"); q.click('#setTema'); q.wait_for_timeout(200); q.click('#setTema'); q.wait_for_timeout(200); ok('...e l\'aspetto', aspetta(lambda: f(q) == f(g), 5), (f(q), f(g))); [q.evaluate("()=>{ if(document.querySelector('#temaL').textContent!=='SYSTEM') document.querySelector('#bTema').click() }") for _ in range(8)]
            q.evaluate("()=>openRead()"); ok('READING da SETTINGS si apre in SCN', aspetta(lambda: p.aperta('#readm'), 5)); p.js("()=>document.querySelector('#readm').classList.remove('on')")
        p.js('()=>{ ' + apre + ' }'); g.wait_for_timeout(300); ok(f'{id}: una volta sola', not p.aperta('#' + id) and len(p.c.pages) == 2)
        if id in ('ppl', 'devm'): q.click(f'#{id} .mstac'); via(p, q); ok(f'{id}: rimesso dentro', p.aperta('#' + id)); p.js("id=>PANNELLI[id].via()", id)
        else:
            q.evaluate('()=>document.activeElement.blur()'); q.keyboard.press('Escape'); via(p, q); post('/api/pannelli', {'azione': 'dentro', 'id': id}); g.wait_for_timeout(300); p.js("id=>PANNELLI[id].via()", id)
        errori(q)
    Q = []
    for id, apre in ALTRI[2:5]: p.js('()=>{ ' + apre + ' }'); g.wait_for_timeout(400); Q.append(fuori(p, lambda: g.click(f'#{id} .mstac')))
    p.js('()=>openRead()'); g.wait_for_timeout(300); g.click('#readm .mstac'); t = p.detto('TOO MANY'); g.wait_for_timeout(300); ok('la quarta resta in SCN, e lo dice', 'TOO MANY' in str(t) and p.aperta('#readm') and len(p.c.pages) == 4, t); g.keyboard.press('Escape'); p.js("()=>openCmp(cardData(pronte0)?.name)".replace('pronte0', json.dumps(pronte()[0]))); p.pronto(); ok('e SCN risponde bene con tre finestre aperte', p.aperta('#cmp')); p.js('()=>closeCmpNow()')
    for x, (id, _) in zip(Q, ALTRI[2:5]): x.keyboard.press('Escape'); aspetta(x.is_closed, 8); post('/api/pannelli', {'azione': 'dentro', 'id': id}); g.wait_for_timeout(200); p.js("id=>PANNELLI[id].via()", id)
    aspetta(lambda: not vivi(p), 12)


def q_br(p): return p.c.browser


def prova_misure(br):
    print('11. TESTI E TASTI A 1280x720')
    for lingua in ('en', 'de'):
        p = R.Pagina(br, 1280, 720, lingua); n = pronte()[0]; aspetta(lambda: not vivi(p), 40)      # la finestra chiusa col browser intero: il motore se ne accorge al battito dopo
        for id, apre in (('cmp', 'n=>openCmp(n)'), ('labm', 'n=>openLab(n)')):
            if p.js('i=>panFuori(i)', id): post('/api/pannelli', {'azione': 'dentro', 'id': id}); p.g.wait_for_timeout(400)
            p.js(apre, n); p.g.wait_for_function(NATO[id], timeout=90000); t0 = p.js(TAGLI, id); q = fuori(p, lambda: p.g.click(f'#{id} .mstac'), 1280, 720); pronto(q, id); t1 = q.evaluate(TAGLI, id); ok(f'{lingua} {id}: nessun testo tagliato, dentro e fuori', not t0 and not t1, (t0, t1))
            m = q.evaluate("id=>[...document.querySelectorAll('#'+id+' .oseg,#'+id+' .cmode,#'+id+' .lseg')].filter(x=>x.getClientRects().length&&!x.closest('[hidden]')).filter(s=>{ const h=[...s.querySelectorAll('button')].filter(b=>b.getClientRects().length).map(b=>Math.round(b.getBoundingClientRect().height)); return new Set(h).size>1 }).map(x=>x.id)", id); ok(f'{lingua} {id}: tasti alti uguali', not m, m); scatto(q, f'{id}_1280x720_{lingua}'); q.click(f'#{id} .mstac'); via(p, q); p.js('()=>{ RP.name&&closeCmpNow(); LAB.name&&labClose() }')
            t = p.js("id=>{ const b=document.querySelector('#'+id+' .mstac'); return b.title||b.dataset.tip||'' }", id); ok(f'{lingua} {id}: suggerimento', 'own window' in t or lingua != 'en', t)
        p.chiudi()


PROVE = (prova_non_usata, prova_edit, prova_trascina, prova_ricordo, prova_cambia, prova_laboratorio, prova_scontorno, prova_altri, prova_chiusura)
if __name__ == '__main__':
    sv = R.avvia(); solo = sys.argv[1:]
    try:
        post('/api/scanner', {'backend': 'cartella', 'name': 'FOLDER'}); post('/api/setup_done', {})
        with sync_playwright() as pw:
            try: br = pw.chromium.launch()
            except Exception as e: print('SALTATA: Playwright non ha il suo browser: ' + str(e).split('\n')[0][:80]); sys.exit(0)
            p = R.Pagina(br, 1560, 980); arriva('5_0657.png', '3_0641.png', '0_0481.png'); post('/api/auto', {}); aspetta(lambda: len(pronte()) >= 3, 180); p.fermo(); p.g.wait_for_timeout(600)
            for f in PROVE:
                if not solo or f.__name__[6:] in solo: f(p)
            ok('nessun errore nella pagina di SCN', not p.err, p.err[:3]); p.c.close()
            if not solo or 'misure' in solo: prova_misure(br)
            br.close()
        with open(core.LOG, encoding='utf-8') as fh: t = fh.read()
        ok('nessun errore nel registro', 'Traceback' not in t, t[t.find('Traceback'):][:900] if 'Traceback' in t else '')
    finally: sv.kill(); sv.wait(); os.chdir(R.ROOT); os.environ.get('SCN_TIENI') or shutil.rmtree(BASE, ignore_errors=True)
    print('TUTTO BENE' if not KO else f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO)); sys.exit(bool(KO))
