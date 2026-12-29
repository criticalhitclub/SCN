"""SCN - PROVA DELLE ANIMAZIONI (5.33) (strumento di sviluppo, non serve per usare il programma).

Un archivio provvisorio e un server vero su una porta libera: l'archivio di chi lo lancia non si tocca. Dimostra che le scansioni non
cambiano mai, che ordine, tenute, copie, cancellazioni e UNDO fanno quello che dicono, che un riavvio o una scrittura interrotta non
perdono niente, che nomi e percorsi strani sono rifiutati, che l'esportazione riceve i fotogrammi giusti.

  python strumenti/prova_animazione.py [cartella con foto vere]      esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, hashlib, json, subprocess, time, socket, io, urllib.request, urllib.parse
from dove import PROG as ROOT; sys.dont_write_bytecode = True
FOTO = sys.argv[1] if len(sys.argv) > 1 else '/tmp/demo/foto'
TMP = tempfile.mkdtemp(prefix='scn_anim_'); KO = []
for f in glob.glob(os.path.join(ROOT, '*.py')) + [os.path.join(ROOT, 'ui.html')]: shutil.copy(f, TMP)
import numpy as np
from PIL import Image
Image.MAX_IMAGE_PIXELS = None


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


# animout e animatte finti: qui si prova chi li chiama. Quello dell'uscita segna che cosa ha ricevuto
open(os.path.join(TMP, 'animout.py'), 'w').write('''
import os, json, hashlib, time
class Fermato(Exception): pass
def formati(): return [dict(id='gif',nome='GIF',ext='.gif',alpha='1bit',ok=True,perche=''),dict(id='webp',nome='WebP',ext='.webp',alpha='full',ok=True,perche=''),dict(id='mp4',nome='MP4',ext='.mp4',alpha='no',ok=False,perche='no video component')]
def esporta(fmt, fotogrammi, dest, fps, *, loop=0, sfondo=None, colori=256, dither=True, avanzamento=None, fermo=None):
    r=[]; q=[]; tot=sum(t for _,t in fotogrammi); n=0
    for leggi,t in fotogrammi:
        if fermo(): raise Fermato()
        a=leggi(); assert a.dtype=='uint8' and a.ndim==3 and a.shape[2]==4; r.append([hashlib.sha1(a.tobytes()).hexdigest(),t,list(a.shape),int(a[...,3].min()),int(a[...,3].max())]); a[:]=0; n+=t; avanzamento(n,tot)
        if os.path.exists(os.path.join(os.path.dirname(dest),'lento')): time.sleep(.4)
    e='.'+fmt; p=dest+e; i=1
    while os.path.exists(p): i+=1; p=f'{dest}_{i}{e}'
    json.dump(dict(f=r,fps=fps,loop=loop,sfondo=sfondo,colori=colori,dither=dither),open(p,'w')); a=r[0][2]
    return dict(file=p,bytes=os.path.getsize(p),w=a[1],h=a[0],fotogrammi=tot,secondi=tot/fps,nota='')
''')
open(os.path.join(TMP, 'animatte.py'), 'w').write('''
import cv2, numpy as np
def sagoma(bgr, dpi, *, forza=50, vuoto=None):
    a=np.zeros(bgr.shape[:2],np.uint8); m=int(min(a.shape)*(.4-forza/500)); a[m:-m,m:-m]=255
    return a, dict(oggetti=1,coperto=.5,sicuro=forza!=77,nota='')
''')
s = socket.socket(); s.bind(('127.0.0.1', 0)); PORTA = s.getsockname()[1]; s.close(); U = f'http://127.0.0.1:{PORTA}'
AVVIO = f"""import sys,os
os.chdir({TMP!r}); sys.path.insert(0,{TMP!r}); s=open('server.py',encoding='utf-8').read()
s=s.replace('_probe = probe_ports()','_probe = {{}}').replace('def watchdog():','def watchdog():\\n    return').replace('PORT = 8765','PORT = {PORTA}').replace('core.CUTPOOL.start()','pass')
sys.argv=['server.py','--no-window']; exec(compile(s,'server.py','exec'),{{'__name__':'__main__','__file__':os.path.join({TMP!r},'server.py')}})"""
P = None


def su():
    global P
    P = subprocess.Popen([sys.executable, '-B', '-c', AVVIO], stdout=open(os.path.join(TMP, 'srv.txt'), 'a'), stderr=subprocess.STDOUT)
    for _ in range(120):
        time.sleep(.25)
        try:
            if json.load(urllib.request.urlopen(U + '/api/ping', timeout=2))['ready']: return
        except OSError: pass
    print(open(os.path.join(TMP, 'srv.txt')).read()[-3000:]); raise SystemExit('il server non parte')
def giu(forte=False): (P.kill if forte else P.terminate)(); P.wait()
def api(action, **k): return json.load(urllib.request.urlopen(urllib.request.Request(U + '/api/anim', json.dumps(dict(k, action=action)).encode(), {'Content-Type': 'application/json'}), timeout=60))
def tutto(nome=None): return json.load(urllib.request.urlopen(U + '/api/anim' + (f'?nome={urllib.parse.quote(nome)}' if nome is not None else ''), timeout=60))
def drop(nome, file, b, **k): return json.load(urllib.request.urlopen(urllib.request.Request(U + '/api/anim_drop?' + urllib.parse.urlencode(dict(k, nome=nome, name=file)), b), timeout=120))
def img(nome, f, w):
    try: return Image.open(io.BytesIO(urllib.request.urlopen(U + f'/anim/{urllib.parse.quote(nome, safe="")}/{f}.webp?w={w}', timeout=60).read()))
    except urllib.error.HTTPError as e: return e.code
def aspetta(fa, t=60):
    t0 = time.time()
    while time.time() - t0 < t:
        r = fa()
        if r: return r
        time.sleep(.15)
    return None
def finito(): return aspetta(lambda: (lambda e: e if not e['fase'] else None)(tutto()['esporta']))
uguale = lambda a, b: dict(a, rev=0) == dict(b, rev=0)
sha = lambda b: hashlib.sha1(b).hexdigest(); K = lambda st: [x['k'] for x in st['frames']]; FF = lambda st: [x['f'] for x in st['frames']]

try:
    su(); A = os.path.join(TMP, 'SCANS', 'animations'); EXP = os.path.join(TMP, 'SCANS', 'export')
    api('scheda', on=False); urllib.request.urlopen(urllib.request.Request(U + '/api/scanner', b'{"backend":"cartella","name":"FOLDER"}', {'Content-Type': 'application/json'}))
    files = sorted(glob.glob(os.path.join(FOTO, '[0-9]_*.png')))[:4]; B = []
    for f in files:                                                      # foto vere, a 200 dpi: la prova resta svelta
        i = Image.open(f).convert('RGB'); d = i.info.get('dpi', (600, 600))[0]; i = i.resize((round(i.width * 200 / d), round(i.height * 200 / d)), Image.LANCZOS); b = io.BytesIO(); i.save(b, 'PNG', dpi=(200, 200)); B.append((os.path.basename(f), b.getvalue(), i.size))
    ok('quattro foto vere per la prova', len(B) == 4, [x[2] for x in B])

    print('FOTOGRAMMI'); t = tutto(); ok('archivio nuovo: nessuna animazione', t['anim'] is None and t['elenco'] == [])
    n = api('nuova', nome='Paper bird')['anim']['nome']
    for f, b, _ in B: r = drop(n, f, b, lotto='uno'); assert r['ok'], r
    st = tutto(n)['anim']; ok('quattro fotogrammi, in ordine', [st['file'][f]['da'] for f in FF(st)] == [x[0] for x in B])
    ok('la tela e\' il piu\' largo e il piu\' alto; nessuno ha scelto la misura: ogni file tiene i suoi pixel', abs(st['w'] - max(x[2][0] for x in B)) <= 2 and abs(st['h'] - max(x[2][1] for x in B)) <= 2 and st['w'] % 2 == st['h'] % 2 == 0, (st['w'], st['h']))
    ok('le scansioni sono i file dati, byte per byte', [sha(open(os.path.join(A, n, 'frames', f + '.png'), 'rb').read()) for f in FF(st)] == [sha(x[1]) for x in B])
    st = api('imposta', nome=n, dpi=150)['anim']; ok('misura 150: tre quarti', abs(st['w'] - max(x[2][0] for x in B) * .75) <= 2 and not st['piccoli'], (st['w'], st['h']))
    ok('i contorni arrivano da soli', bool(aspetta(lambda: tutto(n)['anim']['mancano'] == 0)) and len(os.listdir(os.path.join(A, n, 'matte'))) == 4)
    im = img(n, FF(st)[0], 400); ok('immagine a misura, trasparente fuori', im.mode == 'RGBA' and im.width == 420 and im.getpixel((2, 2))[3] == 0 and im.getpixel((im.width // 2, im.height // 2))[3] == 255, (im.size, im.mode))
    r0 = tutto(n)['anim']['file']; api('imposta', nome=n, taglio=False); st = tutto(n)['anim']; im = img(n, FF(st)[0], 400); ok('scontorno spento: la foto intera, senza rifare niente', im.convert('RGBA').getpixel((im.width // 2, im.height // 2 - 150 if im.height > 320 else 4))[3] == 255 and st['file'][FF(st)[0]]['r'] != r0[FF(st)[0]]['r'])
    st = api('imposta', nome=n, taglio=True)['anim']; ok('riacceso: quella di prima', st['file'] == r0)
    api('imposta', nome=n, forza=77); ok('forza diversa: contorni nuovi, e dice quali non sono sicuri', bool(aspetta(lambda: (lambda s: s['mancano'] == 0 and not any(v['sicuro'] for v in s['file'].values()))(tutto(n)['anim']))))
    st = tutto(n)['anim']; api('imposta', nome=n, dpi=300); s3 = tutto(n)['anim']; ok('misura 300: la tela raddoppia', abs(s3['w'] - 2 * st['w']) <= 2, (s3['w'], s3['h'])); st = api('imposta', nome=n, dpi=150)['anim']

    print('PELLICOLA'); k = K(st); st = api('ordina', nome=n, k=[k[2], k[0], k[1], k[3]])['anim']; ok('ordine nuovo', K(st) == [k[2], k[0], k[1], k[3]])
    r = api('ordina', nome=n, k=k[:3]); ok('un ordine incompleto e\' rifiutato', not r['ok'] and K(tutto(n)['anim']) == K(st), r['msg'])
    st = api('tieni', nome=n, k=[k[0]], d=1)['anim']; st = api('tieni', nome=n, k=[k[0]], d=1)['anim']; ok('tenuta x3', [x['t'] for x in st['frames']] == [1, 3, 1, 1]); st = api('tieni', nome=n, k=[k[2]], d=-1)['anim']; ok('mai meno di 1', st['frames'][0]['t'] == 1)
    r = api('copia', nome=n, k=[k[0]]); st = r['anim']; ok('copia: subito dopo, stesso file, stessa tenuta', FF(st)[1] == FF(st)[2] and st['frames'][2]['t'] == 3 and K(st)[2] == r['nuovi'][0] and len(os.listdir(os.path.join(A, n, 'frames'))) == 4)
    c = K(st); st = api('inverti', nome=n, k=c[:3])['anim']; ok('al contrario solo i scelti', K(st) == c[:3][::-1] + c[3:]); st = api('annulla', nome=n)['anim']; ok('UNDO', K(st) == c); st = api('rifai', nome=n)['anim']; ok('REDO', K(st) == c[:3][::-1] + c[3:]); st = api('annulla', nome=n)['anim']
    f1 = FF(st)[1]; st = api('togli', nome=n, k=[K(st)[2]])['anim']; ok('tolta la copia: il file resta, serve all\'altra', os.path.exists(os.path.join(A, n, 'frames', f1 + '.png')))
    P0 = {x: sha(open(os.path.join(A, n, 'frames', x), 'rb').read()) for x in os.listdir(os.path.join(A, n, 'frames'))}; prima = tutto(n)['anim']['frames']
    st = api('togli', nome=n, k=[K(st)[0], K(st)[1]])['anim']; via = set(os.listdir(os.path.join(A, n, 'removed'))); ok('cancellati due: escono da frames, stanno in removed', len(st['frames']) == 2 and len(os.listdir(os.path.join(A, n, 'frames'))) == 2 and f1 + '.png' in via, sorted(via))
    st = api('annulla', nome=n)['anim']; ok('UNDO della cancellazione: identico, byte per byte', st['frames'] == prima and P0 == {x: sha(open(os.path.join(A, n, 'frames', x), 'rb').read()) for x in os.listdir(os.path.join(A, n, 'frames'))} and st['mancano'] == 0 and not os.listdir(os.path.join(A, n, 'removed')))
    ok('voci che non ci sono: rifiutate', not api('togli', nome=n, k=[9999])['ok'] and not api('tieni', nome=n, k=['../x'], d=1)['ok'])

    print('DUE ANIMAZIONI, NOMI'); m = api('nuova', nome='Paper bird')['anim']['nome']; ok('stesso nome: prende un numero', m == 'Paper bird 2', m)
    g = [Image.new('RGBA', (120, 80), (0, 0, 0, 0)) for _ in range(5)]; [i.paste((200, 40 * j, 0, 255), (10 + 10 * j, 20, 50 + 10 * j, 60)) for j, i in enumerate(g)]; b = io.BytesIO(); g[0].save(b, 'GIF', save_all=True, append_images=g[1:], duration=[100, 100, 300, 100, 100], disposal=2, loop=0)
    r = drop(m, 'ball.gif', b.getvalue()); s2 = tutto(m)['anim']; ok('GIF: cinque fotogrammi, le durate diventano tenute e velocita\'', len(r.get('k', [])) == 5 and [x['t'] for x in s2['frames']] == [1, 1, 3, 1, 1] and s2['fps'] == 10, (s2['fps'], s2['w'], s2['h']))
    i = img(m, FF(s2)[0], 120); ok('la GIF tiene la sua trasparenza', i.convert('RGBA').getpixel((2, 2))[3] == 0 and i.convert('RGBA').getpixel((30, 40))[3] == 255 and s2['mancano'] == 0)
    for fmt, nf in (('PNG', 'a.png'), ('WEBP', 'a.webp')):
        b = io.BytesIO(); g[0].save(b, fmt, save_all=True, append_images=g[1:], duration=100, **({'lossless': True} if fmt == 'WEBP' else {})); r = drop(m, nf, b.getvalue()); ok(f'{"APNG" if fmt == "PNG" else fmt}: tutti i fotogrammi', len(r.get('k', [])) == 5, r.get('msg', ''))
    ok('la prima non e\' cambiata', tutto(n)['anim']['frames'] == prima); b = io.BytesIO(); Image.new('RGB', (40, 60), 'red').save(b, 'JPEG'); r = drop(m, 'x.jpg', b.getvalue(), dopo=0); ok('dopo=0: in testa', r['ok'] and K(tutto(m)['anim'])[0] == r['k'][0])
    ok('un file che non e\' un\'immagine', drop(m, 'x.png', b'ciao')['msg'].startswith('x.png')); ok('un\'immagine tronca', not drop(m, 't.png', B[0][1][:5000])['ok'] and len(tutto(m)['anim']['frames']) == 16)
    r = api('rinomina', nome=m, nuovo='Ball & "co": 1/2?'); m = r['anim']['nome']; ok('rinominata, coi segni vietati tolti', r['ok'] and m == 'Ball & co 1 2' and os.path.isdir(os.path.join(A, m)) and not os.path.exists(os.path.join(A, 'Paper bird 2')), m)
    r = api('rinomina', nome=m, nuovo='BALL & co 1 2'); ok('solo le maiuscole', r['anim']['nome'] == 'BALL & co 1 2'); m = r['anim']['nome']; ok('immagini col nome nuovo', img(m, FF(s2)[0], 120).width == 120)
    for _ in range(300):                                   # i contorni in sottofondo finiscono di scrivere: da qui in poi l'archivio deve stare fermo
        if all(tutto(x)['anim']['mancano'] == 0 for x in (n, m)): break
        time.sleep(.1)
    time.sleep(.5)
    fuori = os.path.join(TMP, 'SCANS', 'fuori'); os.makedirs(fuori); shutil.copy(os.path.join(A, n, 'anim.json'), fuori); albero = lambda: {r: sorted(x for x in f if not x.endswith('.tmp')) for r, _, f in os.walk(os.path.join(TMP, 'SCANS'))}; P1 = albero(); cattivi = ['../fuori', '..', '.', '', '/etc', 'a/b', 'a\\b', 'C:x', 'con', 'x' * 61, ' x', 'x.', '\x00', None, 5]
    ok('nomi e percorsi strani: tutti rifiutati, niente toccato', all(not api(a, nome=x, k=[1], nuovo='q', fps=3)['ok'] for x in cattivi for a in ('apri', 'togli', 'via', 'imposta', 'anteprima', 'rinomina', 'esporta')) and not any(drop(x, 'a.png', B[0][1])['ok'] for x in cattivi if isinstance(x, str)) and albero() == P1)
    ok('immagini fuori dalla cartella: 404', all(img(a, f, 100) == 404 for a, f in ((n, '../anim'), (n, '..%2f..%2fx'), ('../fuori', '0001'), (n, '9999'), ('..', '0001')))); ok('rinominare in un percorso', not api('rinomina', nome=n, nuovo='../..')['ok'] and not api('rinomina', nome=n, nuovo='///')['ok'])
    ok('valori strani rifiutati', all(not api('imposta', nome=n, **x)['ok'] for x in ({'fps': 'x'}, {'fps': None}, {'sfondo': [1]}, {'forza': 'a'}, {'dpi': 'x'})) and api('imposta', nome=n, fps=999)['anim']['fps'] == 30 and api('imposta', nome=n, dpi=99999)['anim']['dpi'] == 1200 and api('imposta', nome=n, dpi=150)['anim']['dpi'] == 150)

    print('MISURA'); a0 = tutto(n)['anim']; x = api('imposta', nome=n, px=[1001, 800])['anim']; ok('larghezza e altezza scritte: il fotogramma e\' quello (pari), le foto restano alla misura vera', (x['w'], x['h'], x['px']) == (1002, 800, [1002, 800]) and abs(x['dpi'] - min(1002 / x['tw'], 800 / x['th'])) < 1e-6, (x['w'], x['h'], round(x['dpi'], 2)))
    x = api('imposta', nome=n, dpi=300)['anim']; ok('misura piu\' grande dei file: segnati, e l\'export si ferma ai loro pixel', x['piccoli'] == len(x['frames']) and all(v['piccolo'] for v in x['file'].values()) and abs(x['pw'] - x['w'] * 2 / 3) <= 2, (x['w'], x['pw']))
    x = api('imposta', nome=n, dpi=200)['anim']; ok('alla misura dei file: nessuno segnato', not x['piccoli'] and (x['pw'], x['ph']) == (x['w'], x['h'])); x = api('imposta', nome=n, dpi=150)['anim']; ok('torna com\'era', x['file'] == a0['file'] and (x['w'], x['h']) == (a0['w'], a0['h']))
    x = next(y for y in tutto()['elenco'] if y['nome'] == n); ok('la scheda: fotogrammi, durata, misura, giro', x['n'] == len(a0['frames']) and x['w'] == a0['w'] and abs(x['secondi'] - sum(y['t'] for y in a0['frames']) / a0['fps']) < .01 and [y[0] for y in x['giro']] == FF(a0), (x['n'], x['secondi']))

    print('ESPORTARE'); api('imposta', nome=n, fps=8, sfondo=[255, 0, 0], ciclo='loop', esp={'fmts': ['gif'], 'lato': 0, 'colori': 64, 'dither': False}); st = tutto(n)['anim']; T = [x['t'] for x in st['frames']]
    leggi = lambda f: json.load(open(os.path.join(EXP, f)))
    r = api('esporta', nome=n); e = finito(); j = leggi(e['file']); base = [x[0] for x in j['f']]; ok('loop: i fotogrammi giusti, le tenute giuste', e['ok'] and [x[1] for x in j['f']] == T and len(set(base)) == 4 and j['f'][0][2] == [st['h'], st['w'], 4], (T, j['f'][0][2]))
    ok('velocita\', giro, sfondo, colori', (j['fps'], j['loop'], j['sfondo'], j['colori'], j['dither']) == (8, 0, [255, 0, 0], 64, False)); ok('trasparenza vera nei fotogrammi', all(x[3] == 0 and x[4] == 255 for x in j['f']))
    api('imposta', nome=n, ciclo='pingpong', sfondo=None); api('esporta', nome=n); e = finito(); j = leggi(e['file']); ok('ping-pong: avanti e poi indietro, le punte una volta', [x[0] for x in j['f']] == base + base[2:0:-1] and [x[1] for x in j['f']] == T + T[2:0:-1] and j['sfondo'] is None and e['file'] == 'Paper bird_2.gif', e['file'])
    api('imposta', nome=n, ciclo='once', esp={'lato': 200}); api('esporta', nome=n); e = finito(); j = leggi(e['file']); ok('una volta, lato lungo 200', j['loop'] == 1 and max(j['f'][0][2]) == 200 and all(x % 2 == 0 for x in j['f'][0][2]), j['f'][0][2]); api('imposta', nome=n, esp={'lato': 5000}); api('esporta', nome=n); e = finito(); ok('mai ingrandita', leggi(e['file'])['f'][0][2] == [st['h'], st['w'], 4])
    x = tutto(n)['anim']['export']; ok('i file fatti, l\'ultimo per primo', len(x) == 4 and x[0]['file'] == e['file'] and x[0]['bytes'] > 0); r = api('imposta', nome=n, esp={'fmts': ['mp4']}); r = api('esporta', nome=n); ok('formato che qui non c\'e\': il motivo', not r['ok'] and r['msg'] == 'no video component'); api('imposta', nome=n, esp={'fmts': ['gif']})
    open(os.path.join(EXP, 'lento'), 'w').close(); api('esporta', nome=n); r = api('esporta', nome=n); ok('uno alla volta', not r['ok'], r['msg']); r = api('rinomina', nome=n, nuovo='zz'); ok('mentre esporta non si rinomina', not r['ok']); api('ferma'); e = finito(); os.remove(os.path.join(EXP, 'lento')); ok('STOP: niente file in piu\'', e['ok'] is None and len(tutto(n)['anim']['export']) == 4, e['msg'])
    api('imposta', nome=n, ciclo='loop', esp={'fmts': ['gif', 'webp'], 'lato': 0, 'nome': 'Due/insieme'}); z = api('stima', nome=n)['stima']; ok('stima: un peso per formato', set(z) == {'gif', 'webp'} and all(v > 0 for v in z.values()), z); api('esporta', nome=n); e = finito(); ok('due formati in un colpo, col nome scritto (ripulito)', e['ok'] and [v['file'] for v in e['fatti']] == ['Due insieme.gif', 'Due insieme.webp'] and len(tutto(n)['anim']['export']) == 6, [v['file'] for v in e['fatti']])
    r = api('imposta', nome=n, esp={'fmts': []}); ok('nessun formato: lo dice', not api('esporta', nome=n)['ok']); api('imposta', nome=n, esp={'fmts': ['gif'], 'nome': ''})
    ok('apri un file non suo: rifiutato', not api('apri_file', nome=n, file='../log.csv')['ok'] and not api('mostra_file', nome=n, file='x.gif')['ok'])

    print('RIAVVIO E SCRITTURE INTERROTTE'); S1, S2, E1 = tutto(n)['anim'], tutto(m)['anim'], tutto()['elenco']; api('apri', nome=n); giu(True); su(); t = tutto()
    ok('dopo un riavvio a forza c\'e\' tutto', uguale(tutto(n)['anim'], S1) and uguale(tutto(m)['anim'], S2) and t['elenco'] == E1 and t['anim']['nome'] == n); r = api('annulla', nome=n); ok('e UNDO anche dopo il riavvio', r['ok'], r['passo']); api('rifai', nome=n); giu()
    os.chdir(TMP); sys.path.insert(0, TMP); import core, animazione as AN, upath; vero = os.replace; j0 = open(os.path.join(A, n, 'anim.json'), 'rb').read()
    def rotto(a, b):
        if str(b).endswith('anim.json'): raise OSError(28, 'disco pieno')
        return vero(a, b)
    os.replace = rotto
    try: AN.togli(n, [K(S1)[0]]); no = False
    except OSError: no = True
    os.replace = vero; ok('scrittura interrotta: resta l\'anim.json di prima', no and open(os.path.join(A, n, 'anim.json'), 'rb').read() == j0 and not glob.glob(os.path.join(A, n, '*.tmp')) and AN.stato(n)['frames'] == S1['frames'] and all(os.path.exists(os.path.join(A, n, 'frames', f + '.png')) for f in FF(S1)))
    p = AN.annulla(n); ok('UNDO salta il passo mai fatto', AN.stato(n)['frames'] != S1['frames'], p); AN.annulla(n, True)
    open(os.path.join(A, n, 'anim.json.1_2_3.tmp'), 'w').write('{"v'); vero(os.path.join(A, n, 'frames', FF(S1)[0] + '.png'), os.path.join(A, n, 'removed', FF(S1)[0] + '.png')); AN.pulisci(); ok('all\'avvio: via i provvisori, i file fuori posto tornano', not glob.glob(os.path.join(A, n, '*.tmp')) and os.path.exists(os.path.join(A, n, 'frames', FF(S1)[0] + '.png')))
    os.makedirs(os.path.join(A, 'rotta')); open(os.path.join(A, 'rotta', 'anim.json'), 'w').write('{"frames": [{'); ok('una rovinata non ferma le altre', [x['nome'] for x in AN.elenco()] and 'rotta' not in [x['nome'] for x in AN.elenco()]); shutil.rmtree(os.path.join(A, 'rotta'))

    print('UN ANIM.JSON DI PRIMA'); j = json.load(open(os.path.join(A, n, 'anim.json'))); [j.pop(k, None) for k in ('lato', 'scelta')]; j['dpi'] = 200; j['esp'] = {'fmt': 'mov', 'lato': 720, 'colori': 128, 'dither': False}; json.dump(j, open(os.path.join(A, n, 'anim.json'), 'w')); x = AN.stato(n)
    ok('si apre: stessa misura, lo stesso formato', x['dpi'] == 200 and x['px'] is None and (x['w'], x['h']) == tuple(AN._pari_su(v * 200) for v in (S1['tw'], S1['th'])) and x['esp']['fmts'] == ['mov'] and x['esp']['lato'] == 720 and x['esp']['ripeti'] == 1 and x['frames'] == S1['frames'], x['esp'])
    ok('i dpi della passata: il primo passo che basta', [AN.passo_scanner(*y) for y in ((150, [75, 150, 300], 1200), (171, [75, 150, 300], 1200), (900, [75, 150, 300], 300), (128.2, None, 1200), (500, None, 480), (100, None, 0))] == [150, 300, 300, 150, 480, 100])
    ok('ping-pong e ripeti nei video', len(AN.sequenza(dict(AN._leggi(n), ciclo='pingpong'))) == 2 * len(x['frames']) - 2)

    print('DALLO SCANNER (senza scanner: la passata e\' finta)'); q = AN.nuova('Scan'); bgr = np.random.default_rng(1).integers(0, 255, (1755, 1275, 3)).astype(np.uint8); a1 = AN.da_scansione(q, bgr, 150); a2 = AN.da_scansione(q, bgr, 150); a3 = AN.da_scansione(q, bgr[:, ::-1].copy(), 150, dopo=a1[0]); s = AN.stato(q)
    ok('ogni passata dopo il fotogramma scelto', K(s) == [a1[0], a3[0], a2[0]] and (s['w'], s['h']) == (1276, 1756)); AN.imposta(q, taglio=False); a = AN._leggi(q); z = AN.componi(q, a, FF(s)[0], *AN.tela(a)); ok('al 100% i pixel sono quelli della scansione', (z[:1755, :1275, 2::-1] == bgr).all() if z.shape == (1756, 1276, 4) else False, z.shape)
    AN.tieni(q, [a3[0]], 2); AN.da_scansione(q, bgr, 150, al_posto=a3[0]); s2 = AN.stato(q); ok('RESCAN: stesso posto, stessa tenuta, file nuovo', K(s2) == K(s) and s2['frames'][1]['t'] == 3 and FF(s2)[1] != FF(s)[1]); AN.annulla(q); ok('e si torna indietro', FF(AN.stato(q)) == FF(s)); AN.annulla(q); AN.annulla(q); ok('ogni passata e\' un passo di UNDO', len(AN.stato(q)['frames']) == 2)

    AN.imposta(q, dpi=200); s3 = AN.stato(q); ok('misura alzata dopo le scansioni: segnate', s3['piccoli'] == len(s3['frames']) and (s3['pw'], s3['ph']) == (1276, 1756)); g2 = np.zeros((2340, 1700, 3), np.uint8); AN.da_scansione(q, g2, 200, al_posto=K(s3)[0]); s3 = AN.stato(q); ok('RESCAN a 200: quella non lo e\' piu\'', s3['piccoli'] == len(s3['frames']) - 1 and not s3['file'][FF(s3)[0]]['piccolo'] and (s3['w'], s3['h']) == (1700, 2340)); AN.imposta(q, px=[1454, 2000]); s3 = AN.stato(q); ok('2000 pixel da una passata a 200: ridotta, esatta', s3['h'] == 2000 and AN.componi(q, AN._leggi(q), FF(s3)[0], s3['w'], s3['h']).shape[0] == 2000)

    def svelta(nome, a, f, W, H, vera=AN.componi): AN.rinomina(nome, 'Spostata'); return vera('Spostata', dict(a, taglio=False), f, W, H)
    AN.imposta(q, taglio=True); vera, AN.componi = AN.componi, svelta
    try: AN.immagine(q, FF(AN.stato(q))[0], 120); no = False
    except AN.Errore: no = True
    AN.componi = vera; ok('rinominata mentre si compone una miniatura: quella sbagliata non si tiene', no and not AN._PEZZI); AN.rinomina('Spostata', q)

    print('IL CAMPO: quale pezzo del vetro, quanti pixel'); G = [215.9, 297.18]; P6 = [75, 100, 150, 200, 300, 600, 1200]; vero_ = AN.vetro; AN.vetro = lambda: list(G)
    c = AN.campo_su(None, [1920, 1080], G); ok('16:9 senza campo: largo quanto il vetro, al centro', abs(c[2] - 215.9) < .01 and abs(c[3] - 121.44) < .01 and c[0] == 0 and abs(c[1] + c[3] / 2 - 148.59) < .01, [round(v, 2) for v in c])
    p = AN.passata([1920, 1080], c, P6, 1200); ok('servono 226 dpi: si scansiona al primo passo vero che basta', (p['dpi'], p['w'], p['h'], p['perche']) == (300, 1920, 1080, ''), p)
    ok('un passo che basta giusto giusto non sale al prossimo', AN.passata([1274, 1754], AN.campo_su(None, [1274, 1754], G), P6, 1200)['dpi'] == 150 and AN.passata([600, 600], [0, 0, 50.8, 50.8], P6, 1200)['dpi'] == 300)
    p = AN.passata([1920, 1080], c, [75, 150, 200], 200); ok('lo scanner non ci arriva: la misura che da\' davvero, mai ingrandita', (p['dpi'], p['w'], p['h'], p['perche']) == (200, 1700, 956, 'scanner'), p)
    p = AN.passata([8192, 4608], c, P6, 1200); ok('una passata sola non passa i 15 milioni di pixel', p['perche'] == 'grande' and p['dpi'] == 600 and p['w'] * p['h'] <= AN.MAX_PASSATA, p); ok('il 4K su tutta la larghezza ci sta', AN.passata([3840, 2160], c, P6, 1200) == {'dpi': 600, 'w': 3840, 'h': 2160, 'perche': ''})
    c = AN.campo_su([190, 280, 100, 56.25], [1920, 1080], G); ok('un campo che esce torna dentro il vetro, grande uguale', abs(c[2] - 100) < .01 and abs(c[0] + c[2] - 215.9) < .01 and abs(c[1] + c[3] - 297.18) < .01, c)
    q = AN.nuova('Field'); st = AN.stato(q); ok('animazione nuova: il vetro intero', st['px'] is None and st['campo'] == [0, 0, *G]); AN.imposta(q, px=[1920, 1080], campo=[20, 30, 100, 56.25]); st = AN.stato(q); ok('campo scritto e riletto', [round(v, 2) for v in st['campo']] == [20, 30, 100, 56.25] and st['px'] == [1920, 1080], st['campo'])
    AN.imposta(q, px=[1080, 1920]); c = AN.stato(q)['campo']; ok('cambiano le proporzioni: stesso centro, stesso lato lungo', abs(c[3] - 100) < .01 and abs(c[2] - 56.25) < .01 and abs(c[0] + c[2] / 2 - 70) < .01 and abs(c[1] + c[3] / 2 - 58.125) < .01, c); AN.imposta(q, px=[1920, 1080]); AN.imposta(q, campo=[20, 30, 100, 56.25])
    def no_(**k):
        try: AN.imposta(q, **k); return False
        except AN.Errore: return True
    a0 = AN.stato(q); ok('misure e campi senza senso: rifiutati', all(no_(px=x) for x in ([0, 10], [1e9, 5], 'x', [1920], [float('nan'), 100], [True, 100], {})) and all(no_(campo=x) for x in ([1, 2, 3], [-5, 0, 50, 50], [0, 0, 0, 0], ['a', 0, 50, 50], [0, 0, float('inf'), 9], 7, None)) and uguale(AN.stato(q), a0))
    pj = os.path.join(A, q, 'anim.json'); j = open(pj).read(); cat = []
    for x in ({'px': [5, 5]}, {'px': 'x'}, {'px': [1920, None]}, {'campo': [0, 0, -1, 5]}, {'campo': {'a': 1}}, {'campo': [0, 0, 1e300, 9]}, {'vetro': [0, 0]}, {'vetro': 'v'}):
        json.dump(dict(json.loads(j), **x), open(pj, 'w')); k = list(x)[0]; cat.append(AN._leggi(q)[k] is None and AN.stato(q)['campo'][2] > 0 and q in [y['nome'] for y in AN.elenco()])
    open(pj, 'w').write(j); ok('nel file: quello che senso non ha vale come non scritto, e l\'elenco c\'e\' tutto', all(cat), cat)
    V8 = np.random.default_rng(3).integers(0, 255, (3510 // 10, 2550 // 10, 3)).astype(np.uint8); V8 = np.kron(V8, np.ones((10, 10, 1), np.uint8)); mm = AN.stato(q)['campo']; d = AN.passata([1920, 1080], mm, P6, 1200); x, y, w, h = AN.zona(mm, G); import cv2
    ok('la zona chiesta: il campo e un millimetro attorno', all(abs(a - b) < 1e-6 for a, b in zip((x * 25.4, y * 25.4, w * 25.4, h * 25.4), (19, 29, 102, 58.25))) and AN.zona([0, 1, 215.9, 294.5], G) == (0, 0, 0, 0))
    gf = lambda f: np.asarray(Image.open(os.path.join(A, q, 'frames', f + '.png')).convert('RGB'))[..., ::-1]; Z = cv2.resize(V8, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST); pz = Z[round(y * 600):round((y + h) * 600), round(x * 600):round((x + w) * 600)]          # il vetro finto a 600 dpi, e la passata
    im, di = AN.ritaglia(pz, 600, mm[0] / 25.4 - x, mm[1] / 25.4 - y, mm[2] / 25.4, mm[3] / 25.4, [1920, 1080]); atteso = cv2.resize(Z[round(30 / 25.4 * 600):round(86.25 / 25.4 * 600), round(20 / 25.4 * 600):round(120 / 25.4 * 600)], (1920, 1080), interpolation=cv2.INTER_AREA)
    ok('servono 488 dpi: passata a 600, ridotta a 1920 × 1080 esatti, ed e\' proprio quel pezzo di vetro', d['dpi'] == 600 and im.shape == (1080, 1920, 3) and abs(di - 1920 / (100 / 25.4)) < 1 and float(np.abs(im.astype(int) - atteso).mean()) < 6, (im.shape, round(di, 1), round(float(np.abs(im.astype(int) - atteso).mean()), 2)))
    k1 = AN.da_scansione(q, im, di, campo=True)[0]; s1 = AN.stato(q); ok('il fotogramma e\' 1920 × 1080, pieno', (s1['w'], s1['h'], s1['pw'], s1['ph'], s1['piccoli']) == (1920, 1080, 1920, 1080, 0) and gf(FF(s1)[0]).shape == (1080, 1920, 3)); a = dict(AN._leggi(q), taglio=False); ok('composto al 100%: gli stessi pixel', (AN.componi(q, a, FF(s1)[0], 1920, 1080)[..., 2::-1] == im).all())
    im2, d2 = AN.ritaglia(cv2.resize(pz, None, fx=1 / 3, fy=1 / 3, interpolation=cv2.INTER_AREA), 200, mm[0] / 25.4 - x, mm[1] / 25.4 - y, mm[2] / 25.4, mm[3] / 25.4, [1920, 1080]); AN.da_scansione(q, im2, d2, campo=True); s1 = AN.stato(q); ok('una passata piu\' povera: 786 × 442, coi suoi 200 dpi, segnata, e l\'export si ferma li\'', im2.shape[:2] == (442, 786) and d2 == 200 and s1['piccoli'] == 1 and (s1['w'], s1['pw']) == (1920, 786), (im2.shape, s1['pw'], s1['ph']))
    AN.imposta(q, px=[1080, 1080]); s1 = AN.stato(q); z = AN.componi(q, dict(AN._leggi(q), taglio=False), FF(s1)[0], 1080, 1080); ok('altra misura dopo: il fotogramma di prima sta dentro intero, al centro', (s1['w'], s1['h']) == (1080, 1080) and z[540, 0, 3] == z[540, -1, 3] == 255 and z[230, 540, 3] == 0 and z[240, 540, 3] == 255); AN.imposta(q, px=None); s1 = AN.stato(q); ok('Whole glass: di nuovo tutto il vetro, alla misura di serie', s1['px'] is None and (s1['w'], s1['h']) == (1276, 1756) == tuple(s1['px0']) and s1['campo'] == [0, 0, *G], (s1['w'], s1['h']))
    AN._leggi(q); j = json.load(open(pj)); [j.pop(k, None) for k in ('px', 'campo', 'vetro')]; [v.pop('c', None) for v in j['file'].values()]; json.dump(j, open(pj, 'w')); s2 = AN.stato(q); ok('un anim.json senza i campi nuovi si apre com\'era', (s2['w'], s2['h'], s2['px'], s2['frames'], s2['dpi']) == (1276, 1756, None, s1['frames'], 150))

    print('IL CAMPO COI FILE DI FOLDER'); q = AN.nuova('Folder'); AN.imposta(q, px=[640, 480], campo=[20, 30, 100, 75]); F_ = []; V8 = cv2.GaussianBlur(V8, (0, 0), 12)
    for d in (200, 300, 0):
        e = d or 250; im = Image.fromarray(cv2.resize(V8, (round(8.5 * e), round(11.7 * e)), interpolation=cv2.INTER_AREA)[..., ::-1]); b = io.BytesIO(); im.save(b, 'PNG', **({'dpi': (d, d)} if d else {})); AN.da_file(q, b.getvalue(), f'f{d}.png', None, None, 'scan', campo=True)
        z = np.asarray(im)[round(30 / 25.4 * e):round(105 / 25.4 * e), round(20 / 25.4 * e):round(120 / 25.4 * e), ::-1]; F_.append(cv2.resize(z, (640, 480), interpolation=cv2.INTER_AREA).astype(int))
    s1 = AN.stato(q); gd = [float(np.abs(gf(f).astype(int) - F_[i]).mean()) if gf(f).shape == (480, 640, 3) else 999 for i, f in enumerate(FF(s1))] if len(FF(s1)) == 3 else [999]
    ok('200 dpi, 300 dpi, senza dpi: lo stesso pezzo del vetro, 640 × 480', max(gd) < 1 and s1['piccoli'] == 0 and s1['file'][FF(s1)[0]]['da'] == 'f200.png', [round(v, 2) for v in gd]); b = io.BytesIO(); Image.new('RGB', (300, 200), 'red').save(b, 'PNG', dpi=(150, 150)); AN.da_file(q, b.getvalue(), 'g.png'); s1 = AN.stato(q); m = AN._leggi(q)['file'][FF(s1)[-1]]; ok('un file trascinato resta intero, alla misura vera', (m['w'], m['h']) == (300, 200) and 'c' not in m)
    p = os.path.join(TMP, 'g.png'); Image.new('RGB', (1700, 2340), 'red').save(p, dpi=(200, 200)); v1 = AN.guarda_file(p)[1]; Image.new('RGB', (1700, 2340), 'red').save(p); v2 = AN.guarda_file(p)[1]; ok('PREVIEW di un file: il vetro e\' il file', abs(v1[0] - 215.9) < .1 and abs(v1[1] - 297.2) < .1 and abs(v2[1] - 297.2) < .1, (v1, v2)); AN.vetro = vero_

    print('I TIPI DI SCONTORNO (animatte vero)'); import importlib.util as iu, math; sp = iu.spec_from_file_location('animatte', os.path.join(ROOT, 'animatte.py')); AM = iu.module_from_spec(sp); sp.loader.exec_module(AM); sys.modules['animatte'] = AM
    D_ = 200; mmp = D_ / 25.4
    def foglio(g=0., dx=0., dy=0., che='foto', W=1400, H=1000):              # un coperchio vero di grana, e una stampa di 100 x 70 mm girata e spostata
        r = np.random.default_rng(int(abs(g * 10 + dx + dy)) + 3); v = np.full((H, W, 3), 238, np.float32); w, h = 100 * mmp, 70 * mmp; M = cv2.getRotationMatrix2D((w / 2, h / 2), -g, 1); M[:, 2] += [W / 2 - w / 2 + dx, H / 2 - h / 2 + dy]
        f = cv2.GaussianBlur(np.random.default_rng(7).normal(0, 1, (round(h), round(w))).astype(np.float32), (0, 0), 25); f = (f - f.min()) / (f.max() - f.min()); f = np.dstack([40 + 120 * f, 50 + 110 * f, 70 + 120 * f]); a = np.ones(f.shape[:2], np.float32)
        if che == 'ovale': a[:] = 0; cv2.ellipse(a, (round(w / 2), round(h / 2)), (round(w / 2) - 2, round(h / 2) - 2), 0, 0, 360, 1, -1, cv2.LINE_AA)
        a = cv2.warpAffine(a, M, (W, H), flags=cv2.INTER_LINEAR)[..., None]; v = v * (1 - a) + cv2.warpAffine(f, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) * a
        return (cv2.GaussianBlur(v, (0, 0), .7) + r.normal(0, 1.2, v.shape)).clip(0, 255).astype(np.uint8), a[..., 0] > .5
    q = AN.nuova('Tipi'); AN.imposta(q, dpi=D_); V1, vera = foglio(4, 60, -20); k0 = AN.da_scansione(q, V1, D_)[0]; f0 = FF(AN.stato(q))[0]; scan = sha(open(os.path.join(A, q, 'frames', f0 + '.png'), 'rb').read()); al = {}
    def maschera(): return cv2.imread(os.path.join(A, q, 'matte', f0 + '.png'), 0)
    def calcola(t): AN.VISTA[0] = q; AN.imposta(q, tipo=t); x = AN._prossimo(); x and AN.contorno(*x); return maschera()
    for t in AN.TIPI: al[t] = calcola(t); s1 = AN.stato(q)['file'][f0]; al[t + '?'] = s1['rp']; assert s1['m'] == 'ok', s1
    ogg = al['oggetti'] > 127; persa = {t: round(float((ogg & (al[t] < 128)).sum() / ogg.sum()), 4) for t in AN.TIPI}; ok('ogni tipo da\' una maschera grande come la scansione, e mai meno carta di Objects oltre il 3%', all(al[t].shape == V1.shape[:2] and al[t].max() == 255 for t in AN.TIPI) and max(persa.values()) <= .03, persa)
    di = lambda m: cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 5); lon = lambda a, b: max(float(np.percentile(di(cv2.morphologyEx(b.astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3))) > 0)[cv2.morphologyEx(a.astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3))) > 0], 98)), 0) / mmp
    m = al['dritta'] > 127; ok('Straight: il rettangolo vero, dove stava, entro mezzo millimetro', not al['dritta?'] and max(lon(m, vera), lon(vera, m)) < .5, (round(lon(m, vera), 3), round(lon(vera, m), 3))); ok('un tipo che non c\'e\' (Oval su una stampa dritta): resta Objects, e lo dice', al['ovale?'] and (al['ovale'] == al['oggetti']).all())
    t0 = time.time(); calcola('dritta'); ok('tornare a un tipo gia\' fatto non rifa\' niente', (maschera() == al['dritta']).all() and time.time() - t0 < .6, round(time.time() - t0, 2)); ok('la scansione non e\' cambiata', sha(open(os.path.join(A, q, 'frames', f0 + '.png'), 'rb').read()) == scan)
    q2 = AN.nuova('Ovale'); AN.imposta(q2, tipo='ovale', dpi=D_); O1, ov = foglio(0, 0, 0, 'ovale'); AN.VISTA[0] = q2; AN.da_scansione(q2, O1, D_); AN.contorno(*AN._prossimo()); AN.VISTA[0] = q; m = cv2.imread(os.path.join(A, q2, 'matte', FF(AN.stato(q2))[0] + '.png'), 0) > 127; ok('Oval su un ovale: trovato, entro mezzo millimetro', not AN.stato(q2)['file'][FF(AN.stato(q2))[0]]['rp'] and lon(m, ov) < .5, round(lon(m, ov), 3))
    ok('un tipo che non esiste: rifiutato; Off: tutto il campo', no_(tipo='pezzi') and no_(tipo=3) and (AN.imposta(q, taglio=False) or AN.componi(q, AN._leggi(q), f0, 1400, 1000)[..., 3].min() == 255)); AN.imposta(q, tipo='dritta')

    print('A MANO'); W, H = AN.tela(AN._leggi(q)); comp = lambda i=0: AN.componi(q, AN._leggi(q), FF(AN.stato(q))[i], W, H); c0 = comp(); r0 = AN.stato(q)['file'][f0]['r']; X, Y = W / 2 + 60, H / 2 - 20
    AN.pennello(q, k0, [[(X - 100) / W, Y / W], [(X + 100) / W, Y / W]], 20 / W, False); s1 = AN.stato(q); f1 = FF(s1)[0]; c1 = comp(); ok('gomma: il segno e\' proprio li\', largo quanto il pennello', c1[int(Y), int(X), 3] == 0 and c1[int(Y) - 17, int(X), 3] == 0 and c1[int(Y) - 24, int(X), 3] == 255 and abs(int((c1[..., 3] < 128).sum() - (c0[..., 3] < 128).sum()) - (200 * 40 + math.pi * 400)) < 526 and s1['file'][f1]['mano'] and s1['file'][f1]['r'] != r0, (f1, [int(c1[int(Y) + i, int(X), 3]) for i in (-24, -21, -17, 0, 17, 24)], int((c1[..., 3] < 128).sum() - (c0[..., 3] < 128).sum()), s1['file'][f1]['r'] != r0))
    AN.pennello(q, k0, [[20 / W, 20 / W]], 10 / W, True); c2 = comp(); ok('e si aggiunge', c2[20, 20, 3] == 255 and c2[20, 34, 3] == 0 and c2[int(Y), int(X), 3] == 0); AN.imposta(q, tipo='bordo'); ok('cambiare tipo non butta via i ritocchi', (comp() == c2).all() and AN.stato(q)['mancano'] == 0); AN.imposta(q, tipo='dritta')
    ok('la scansione no, non cambia', sha(open(os.path.join(A, q, 'frames', f0 + '.png'), 'rb').read()) == scan); AN.annulla(q); ok('UNDO: una pennellata', (comp() == c1).all() and AN.stato(q)['avanti'] == 'mask'); AN.annulla(q, True); ok('REDO', (comp() == c2).all()); AN.automatico(q, [k0]); ok('reset: quello automatico', (comp() == c0).all() and FF(AN.stato(q))[0] == f0); AN.annulla(q); ok('e UNDO del reset', (comp() == c2).all())
    V2, _ = foglio(0, -40, 30); k1 = AN.da_scansione(q, V2, D_, dopo=k0)[0]; k2 = AN.copia(q, [k0])[0]; [AN.contorno(*x) for x in iter(AN._prossimo, None)]; AN.pennello(q, k1, [[.5, .3]], .05, False); AN.a_tutti(q, k0); a3 = [comp(i)[..., 3] for i in range(3)]; ok('copia su tutti: la stessa sagoma nello stesso posto', all(np.abs(x.astype(int) - a3[0]).mean() < .2 for x in a3)); AN.annulla(q); ok('ed e\' un passo solo', np.abs(comp(2)[..., 3].astype(int) - a3[0]).mean() > 1)
    AN.rileva(q, k1, 20); s1 = AN.stato(q); x = next(x for x in s1['frames'] if x['k'] == k1); ok('detection di un fotogramma solo', x.get('s') == 20 and s1['file'][x['f']]['mano'] and s1['forza'] == 50)
    def no2(fa):
        try: fa(); return False
        except AN.Errore: return True
    ok('pennellate senza senso: rifiutate', all(no2(lambda x=x: AN.pennello(q, *x)) for x in ((k0, [], .1, True), (k0, 'x', .1, True), (k0, [[float('nan'), 0]], .1, True), (k0, [[0, 0]], 'a', True), (k0, [[0, 0]], 99, True), (999, [[0, 0]], .1, True), (None, [[0, 0]], .1, True))) and no2(lambda: AN.rileva(q, k0, 'x')))
    vivi = {f'{x["f"]}_h{x["m"]}.png' for x in AN._leggi(q)['frames'] if 'm' in x}; ff = {x for x in os.listdir(os.path.join(A, q, 'matte')) if '_h' in x}; ok('sul disco restano solo i contorni che servono (o che UNDO puo\' rimettere)', vivi <= ff and len(ff) <= 12, len(ff))

    print('UN PRESET PER TUTTA L\'ANIMAZIONE'); import ritocco, lut; ritocco.salva('Più luce <b>', {'reg': {'espo': 1.0}}); z0 = comp(); r0 = AN.stato(q)['file'][FF(AN.stato(q))[0]]['r']; AN.imposta(q, preset='Più luce <b>'); z1 = comp(); d_ = z0[..., 3] == 255; ok('il preset si vede, la trasparenza e\' la stessa', z1[d_][:, :3].mean() > z0[d_][:, :3].mean() + 15 and (z1[..., 3] == z0[..., 3]).all() and AN.stato(q)['file'][FF(AN.stato(q))[0]]['r'] != r0, (round(float(z0[d_][:, :3].mean())), round(float(z1[d_][:, :3].mean()))))
    import core; att_ = core.rest_su(z0[..., 2::-1].copy(), z0[..., 3], D_, ritocco.leggi()['preset']['Più luce <b>']); ok('ed e\' la stessa strada di PHOTOS', np.abs(att_[..., ::-1][d_].astype(int) - z1[d_][:, :3]).mean() < 1.5, round(float(np.abs(att_[..., ::-1][d_].astype(int) - z1[d_][:, :3]).mean()), 2))
    AN.imposta(q, esp={'fmts': ['gif']}); AN.esporta(q); j_ = json.load(open(os.path.join(EXP, AN.stato(q)['export'][0]['file']))); ok('nell\'export ci sono gli stessi pixel che si vedono', j_['f'][0][0] == hashlib.sha1(z1.tobytes()).hexdigest()); ok('i file delle scansioni no, non cambiano', sha(open(os.path.join(A, q, 'frames', f0 + '.png'), 'rb').read()) == scan)
    AN.imposta(q, bn=True); z2 = comp(); ok('b/w dopo il preset: grigio vero', (z2[..., 0] == z2[..., 1]).all() and (z2[..., 1] == z2[..., 2]).all()); AN.imposta(q, bn=False)
    ok('un preset che non c\'e\': rifiutato', all(no_(preset=x) for x in ('nessuno', '../../x', 'lut:../../x', 'lut:/etc/passwd', 7, ['a']))); ritocco.togli('Più luce <b>'); AN._PRE.clear(); ok('preset cancellato: l\'animazione torna com\'era, senza errori', AN.stato(q)['preset'] == '' and (comp() == z0).all())

    print('SPOSTARE E ALLINEARE'); q = AN.VISTA[0] = AN.nuova('Align'); AN.imposta(q, dpi=D_); pose = [(0, 0, 0), (5, 40, -30), (-7, -60, 25), (0, 12, 0), (178, 20, 10)]; kk = [AN.da_scansione(q, foglio(*x)[0], D_)[0] for x in pose]; T1 = np.full((1000, 1400, 3), 238, np.uint8); cv2.circle(T1, (500, 500), 200, (40, 60, 90), -1); kk.append(AN.da_scansione(q, T1, D_)[0]); [AN.contorno(*x) for x in iter(AN._prossimo, None)]
    W, H = AN.tela(AN._leggi(q)); a0 = [comp(i) for i in range(6)]; r = AN.allinea(q, []); a1 = [comp(i) for i in range(6)]; ok('si allineano tutti tranne quello che e\' un\'altra cosa, e dice quale', r == {'mossi': 4, 'no': [6]} and (a1[5] == a0[5]).all() and (a1[0] == a0[0]).all(), r)
    iou = lambda x, y: float(((x[..., 3] > 127) & (y[..., 3] > 127)).sum() / ((x[..., 3] > 127) | (y[..., 3] > 127)).sum()); m_ = [round(iou(a1[i], a1[0]), 4) for i in range(5)]; ok('il foglio sta sopra il primo', min(m_) > .99 and iou(a0[1], a0[0]) < .9, m_); w_ = AN._leggi(q)['frames'][1]; ok('e la foto anche, non solo il bordo (mai la scala)', float(np.abs(a1[1][..., :3].astype(int) - a1[0][..., :3])[300:700, 400:1000].mean()) < 3 and abs(w_['a'] + 5) < .1, (round(float(np.abs(a1[1][..., :3].astype(int) - a1[0][..., :3])[300:700, 400:1000].mean()), 2), w_))
    AN.annulla(q); ok('UNDO: un passo solo', all((comp(i) == a0[i]).all() for i in range(6))); AN.annulla(q, True); AN.dritti(q, kk); ok('via l\'allineamento: come prima, pixel per pixel', all((comp(i) == a0[i]).all() for i in range(6)) and not any('x' in x for x in AN._leggi(q)['frames']))
    AN.sposta(q, [kk[0]], 3, -10, 'a'); AN.sposta(q, [kk[0]], 1, 0, 'a'); b1 = comp(); ok('Alt e frecce: spostato di pixel interi, niente ricampionato', (b1[:-10, 4:] == a0[0][10:, :-4]).all()); AN.annulla(q); ok('di seguito: un passo solo', (comp() == a0[0]).all())
    AN.sposta(q, [kk[0]], 50, 0); s1 = AN.stato(q); ok('l\'immagine per la finestra col nome del pezzo', '_' in FF(s1)[0] and len(AN.immagine(q, FF(s1)[0], 300)) > 100 and len(AN.immagine(q, FF(s1)[0], 300, True)) > 100 and s1['file'][FF(s1)[0]]['mosso']); ok('nomi di pezzi strani: rifiutati', all(no2(lambda x=x: AN.immagine(q, x, 100)) for x in ('0001_1', '0001_1_2_3', '../1', '0001_a_0_0_0', '0001_1_0_0_0/..', '9999_1_0_0_0')))
    pj = os.path.join(A, q, 'anim.json'); j = open(pj).read(); cat = []
    for x in ({'x': 'a'}, {'x': float('inf')}, {'y': 1e99}, {'a': None}, {'a': 1e9}, {'m': '../../x'}, {'m': -1}, {'m': 1e300}, {'m': 77}, {'s': 'z', 'm': 1}, {'x': [1]}): z = json.loads(j); z['frames'][0].update(x); json.dump(z, open(pj, 'w')); s1 = AN.stato(q); y = AN._leggi(q)['frames'][0]; cat.append(all(abs(y.get(k, 0)) <= 2000 for k in 'xya') and q in [e['nome'] for e in AN.elenco()] and comp().shape == (H, W, 4))
    for x in ({'tipo': '<b>'}, {'tipo': 5}, {'preset': '../../etc/passwd'}, {'preset': {'a': 1}}, {'preset': 'lut:../x'}, {'mano': -5}, {'fps': 60}): json.dump(dict(json.loads(j), **x), open(pj, 'w')); s1 = AN.stato(q); cat.append(s1['tipo'] in AN.TIPI and s1['preset'] == '' and 1 <= s1['fps'] <= 30 and AN._leggi(q)['mano'] >= 1 and comp().shape == (H, W, 4))
    open(pj, 'w').write(j); ok('nel file: spostamenti, contorni, tipi e preset senza senso valgono come non scritti; 60 fps di prima si apre a 30', all(cat), cat)

    print('CANCELLARE UN\'ANIMAZIONE'); T0 = {os.path.relpath(os.path.join(r, f), A): sha(open(os.path.join(r, f), 'rb').read()) for r, _, ff in os.walk(os.path.join(A, n)) for f in ff}; AN.cancella(n); ok('via', n not in AN._nomi()); r = AN.rimetti(); ok('UNDO: identica', r == n and T0 == {os.path.relpath(os.path.join(r, f), A): sha(open(os.path.join(r, f), 'rb').read()) for r, _, ff in os.walk(os.path.join(A, n)) for f in ff})
    AN.cancella(n); AN.nuova(n); ok('nome intanto preso: torna con un numero', AN.rimetti() == n + ' 2'); d = n + ' 2'
    import cestino; AN.togli(d, [K(AN.stato(d))[0]]); AN.cancella(n); n0, b0 = AN.peso_tolte(); ok('il conto delle cose cancellate', n0 == 1 and b0 > 0); cestino.svuota(); ok('"delete for good": via per sempre, il resto intatto', AN.peso_tolte() == (0, 0) and len(AN.stato(d)['frames']) == 3 and all(os.path.exists(os.path.join(A, d, 'frames', f + '.png')) for f in FF(AN.stato(d))))
finally:
    try: P.kill(); P.wait()
    except Exception: pass
    if KO: print(open(os.path.join(TMP, 'srv.txt')).read()[-1500:])
    os.chdir('/'); shutil.rmtree(TMP, ignore_errors=True)
print('\nTUTTO BENE' if not KO else f'\n{len(KO)} NON VANNO: ' + ' · '.join(KO)); sys.exit(1 if KO else 0)
