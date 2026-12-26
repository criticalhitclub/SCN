"""SCN - PROVA DEI CARICATORI NIKON COOLSCAN (5.34) (strumento di sviluppo, non serve per usare il programma).

Uno scanimage finto fa la parte del driver coolscan3: striscia da sei (SA-21), rullino (SA-30), diapositive (SF-210), infrarosso a quattro canali
sotto un'intestazione a tre, "out of documents", inceppamenti. La pellicola e' finta ma col passo vero di una macchina fotografica, diverso da quello
del motore. Dimostra che ogni fotogramma esce intero, dal punto giusto, a fuoco e coi bit pieni, e che le diapositive si fanno tutte, una volta sola.

  python strumenti/prova_caricatore.py        esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, queue, time, json, subprocess
if os.name == 'nt': print('questa prova gira su Mac e Linux'); sys.exit(0)
if len(sys.argv) < 2:                                      # le parti non dipendono l'una dall'altra: insieme
    P = [subprocess.Popen([sys.executable, os.path.abspath(__file__), x], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for x in 'abcde']; O = [p.communicate()[0] for p in P]; print(''.join(O).rstrip())
    n = sum(p.returncode != 0 for p in P); print('\nTUTTO BENE' if not n else f'\n{n} PARTI CON PROVE NON PASSATE'); sys.exit(bool(n))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); TMP = tempfile.mkdtemp(prefix='scn_caricatore_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
shutil.copytree(os.path.join(ROOT, 'icc'), os.path.join(TMP, 'icc')) if os.path.isdir(os.path.join(ROOT, 'icc')) else None
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
os.environ.update(SCN_FINTO=os.path.join(TMP, 'finto.json'), PYTHONDONTWRITEBYTECODE='1')
import numpy as np, cv2
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


# ------------------------------------------------------------------ il driver finto (coolscan3)
FINTO = os.path.join(TMP, 'scanimage')
open(FINTO, 'w').write('#!' + sys.executable + r'''
import sys, os, json, struct
P = os.environ['SCN_FINTO']; F = json.load(open(P)); a = sys.argv[1:]; mx = F['max']; n = F['n']; W, H = int(25.06 / 25.4 * mx), int(37.8 / 25.4 * mx)
def esce(m): sys.stderr.write('scanimage: sane_start: ' + m + '\n'); sys.exit(7)
def salva(): json.dump(F, open(P, 'w'))
if '-A' in a and F.get('piano'): print('    --resolution 300|600dpi [300]\n    -x 0..215.9mm [215.9]\n    -y 0..297mm [297]\n    --depth 8|16 [8]\n    --load \n    --eject '); sys.exit(0)
if '-A' in a:
    ina = '[inactive]'; print('    --depth 8|%d [8]' % F['bit']); print('    --resolution ' + '|'.join(str(mx // k) for k in range(1, 41)) + 'dpi [%d]' % mx)
    print('    --infrared[=(yes|no)] [no]' if F['ir'] else '    --infrared[=(yes|no)] ' + ina); print('    --samples-per-scan 1..16 [1]')
    print('    -l 0..%dpel [0]' % W); print('    -t 0..%dpel [0]' % H); print('    -x 0..%dpel [%d]' % (W, W)); print('    -y 0..%dpel [%d]' % (H, H))
    print('    --frame 1..%d [1]' % n if n > 1 else '    --frame 1..1 ' + ina); print('    --subframe 0..37.8mm [0]'); print('    --load ' + (ina if n > 1 else '')); print('    --autoload[=(yes|no)] ' + (ina if n > 1 else '[no]'))
    print('    --eject' + (' [inactive]' if F.get('fisso') else '')); print('    --autofocus[=(yes|no)] [no]'); sys.exit(0)
F['traccia'].append(' '.join(a)); v = lambda o, d=0.0: float(a[a.index(o) + 1]) if o in a else d
if '--eject' in a:
    if F['dentro']: F['dentro'] = 0
    salva(); sys.exit(0)
if '--autoload=yes' in a and not F['dentro'] and F['coda']: F['dentro'] = F['coda'].pop(0)
salva()
if n == 1 and not F['dentro']: esce('Document feeder out of documents')
if F['dentro'] == 'inceppata': esce('Document feeder jammed')
import numpy as np, cv2
if n > 1:
    film = np.load(F['film'], mmap_mode='r'); fd = F['fdpi']; k = int(v('--frame', 1)); passo = (int(mx * 1.5) + 1) / mx
    if F.get('fine') and k > F['fine']: esce('Error during device I/O')
    y0 = (k - 1) * passo + v('--subframe') / 25.4
else: film = np.load(F['diapo'][F['dentro']], mmap_mode='r'); fd = F['fdpi']; y0 = 0.0
dpi = v('--resolution'); l, t, x, y = (v(o) / mx for o in ('-l', '-t', '-x', '-y')); w, h = int(x * dpi + .5), int(y * dpi + .5)
A = np.float32([[fd / dpi, 0, l * fd], [0, fd / dpi, (t + y0) * fd]]); riga = int((t + y0) * fd)
pezzo = np.array(film[max(0, riga - 4):riga + int(y * fd) + 8]); A[1, 2] -= max(0, riga - 4)
if dpi < fd: q = fd / dpi; pezzo = cv2.blur(pezzo, (max(1, round(q)),) * 2)
z = np.dstack([cv2.warpAffine(pezzo[..., c], A, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP) for c in range(4)]).clip(0, 65535).astype(np.uint16)
if '--depth' not in a: esce('8 bit')
if '--infrared=yes' not in a: z = z[..., :3]
tag = [(256, 4, 1, w), (257, 4, 1, h), (258, 3, 1, 16), (259, 3, 1, 1), (262, 3, 1, 2), (273, 4, 1, 200), (277, 3, 1, 3), (278, 4, 1, h), (279, 4, 1, w * h * 6)]
b = b'II*\0' + struct.pack('<IH', 8, len(tag)) + b''.join(struct.pack('<HHI', *q[:3]) + (struct.pack('<HH', q[3], 0) if q[1] == 3 else struct.pack('<I', q[3])) for q in tag) + b'\0' * 4
open(a[a.index('-o') + 1], 'wb').write(b.ljust(200, b'\0') + z.astype('<u2').tobytes())
'''); os.chmod(FINTO, 0o755)
import sane, core, film, caricatore
sane.SYS = True; sane.SYS_EXE = FINTO
# il processo della scansione e' un altro: anche li' lo scanimage finto
q = open('sane.py', encoding='utf-8').read(); open('sane.py', 'w', encoding='utf-8').write(q.replace('MIRROR = ', f'SYS, SYS_EXE = True, {FINTO!r}\nMIRROR = ', 1))

# ------------------------------------------------------------------ la pellicola finta
FD, MM = 500, 500 / 25.4; BASE = np.float32([0.62, 0.36, 0.22])


def scena(s, h, w):
    """una 'foto' lineare inventata: cielo, terra, sagome, tutta diversa dalle altre"""
    r = np.random.default_rng(s); a = cv2.resize(r.random((5, 7, 3), np.float32), (w, h), interpolation=cv2.INTER_CUBIC) * .35 + .12
    for _ in range(9):
        c = tuple(float(x) for x in r.uniform(.03, .85, 3)); p = (int(r.integers(0, w)), int(r.integers(0, h))); d = int(r.integers(h // 14, h // 4))
        cv2.circle(a, p, d, c, -1) if r.random() < .5 else cv2.rectangle(a, p, (p[0] + d, p[1] + int(d * 1.4)), c, -1)
    a[-h // 6:, -w // 5:] = r.uniform(.5, .9); a[:h // 8, :w // 6] = .02
    return np.clip(a + r.normal(0, .006, a.shape), .004, 1).astype(np.float32)


def pellicola(n_foto, passo=37.96, inizio=1.2, lunga=None, kind='colore'):
    """-> (pellicola n x larga x 4, [inizio di ogni foto in mm])"""
    H = int((lunga or 38.1 * 6) * MM); W = int(25.06 * MM); out = np.zeros((H, W, 4), np.uint16); neg = kind != 'diapo'
    out[..., :3] = (BASE * 60000 if neg else np.float32([300, 300, 300])); out[..., 3] = 56000; dove = []; x0 = int(.53 * MM); w = int(24 * MM); h = int(36 * MM)
    for k in range(n_foto):
        y = int((inizio + k * passo) * MM)
        if y + h > H: break
        s = np.rot90(scena(k + 7, w, h)).copy(); den = 0.62 * (np.log10(s) + 1.9) if neg else -np.log10(s); out[y:y + h, x0:x0 + w, :3] = (BASE if neg else 1) * 60000 * 10 ** -np.clip(den, 0, 3); dove.append((y / MM, s))
    r = np.random.default_rng(3)                           # polvere: copre sia la foto sia l'infrarosso
    for _ in range(12 * max(1, n_foto)):
        p = (int(r.integers(20, W - 20)), int(r.integers(20, H - 20))); m = np.zeros((9, 9), np.float32); cv2.circle(m, (4, 4), int(r.integers(1, 3)), 1, -1); z = out[p[1] - 4:p[1] + 5, p[0] - 4:p[0] + 5]
        z[:] = z * (1 - .8 * m[..., None])
    return out, dove


def simile(a, b):
    """quanto due foto si somigliano, a meno dei toni: correlazione tra i contorni"""
    g = lambda x: cv2.GaussianBlur(cv2.resize(x.astype(np.float32).mean(2) if x.ndim == 3 else x.astype(np.float32), (240, 160), interpolation=cv2.INTER_AREA), (0, 0), 1)
    e = lambda x: np.hypot(cv2.Sobel(x, 5, 1, 0), cv2.Sobel(x, 5, 0, 1)); p, q = (e((lambda z: np.log(z / (z.mean() + 1e-9) + .02))(g(x)))[6:-6, 6:-6].ravel() for x in (a, b)); return float(np.corrcoef(p, q)[0, 1])


def scanner(**k):
    d = dict(max=4000, n=1, bit=16, ir=True, film=None, fdpi=FD, diapo={}, dentro=0, coda=[], traccia=[]); d.update(k); json.dump(d, open('finto.json', 'w'))
    core.CFG.clear(); core.CFG.update(backend='sane', id='coolscan3:usb:libusb:001:004', name='Nikon LS-5000 ED'); core.FILM.clear(); core.FILM.update(supporto='pellicola', tipo='auto', dpi=1000, passate=1, ir=False)
    if os.path.exists(core.STATE): os.remove(core.STATE)
    w = core.Worker(queue.Queue()); w.detti = []; w.say = lambda k_, **a: w.detti.append((k_, a)); return w


def stato(): return json.load(open('finto.json'))
def testi(w): return [a.get('text') or '' for k, a in w.detti]
def caselle(w):
    p = [a for k, a in w.detti if k == 'preview'][-1]; return p, [dict(rect=b['rect'], idx=i, fi=b['fi'], pv=b['pv']) for i, b in enumerate(p['boxes']) if b['on']]


def uscite():
    v = sorted(glob.glob(os.path.join(core.DIR_PELLICOLA, '**', '*.tif'), recursive=True)); r = [cv2.imread(f, cv2.IMREAD_UNCHANGED) for f in v]; [os.remove(f) for f in v]; return r


def dentro_foto(t, s):
    """la foto giusta, intera (24x36 a 1000 dpi) e senza bordi in piu' """
    h, w = sorted(t.shape[:2]); s = np.rot90(s, 3); r = max(simile(t if t.shape[1] > t.shape[0] else np.rot90(t), x) for x in (s, np.rot90(s, 2))) ; return r, abs(w - 1417) < 40 and abs(h - 945) < 30


def parte_a():
    print('(a) STRISCIA DA SEI (SA-21), NEGATIVI A COLORI')
    w = scanner(n=6, film='f6.npy', coda=[]); t0 = time.time(); w.do_preview(); p, c = caselle(w); T = stato()['traccia']
    ok('sei fotogrammi letti una volta sola, senza messa a fuoco', len(T) == 6 and all('--autofocus' not in x and '--resolution 200' in x for x in T), f'{time.time() - t0:.0f} s')
    ok('sei fotogrammi trovati, negativo a colori', len(c) == 6 and p['fkind'] == 'colore' and p['film'], (len(c), p['fkind'], p['fmt']))
    core.FILM['ir'] = True; w.do_film_scan(c, 1000); T = stato()['traccia'][6:]; u = uscite()
    ok('sei passate, ognuna a fuoco, a 16 bit, coll\'infrarosso', len(T) == 6 and all('--autofocus=yes' in x and '--depth 16' in x and '--infrared=yes' in x for x in T), T[0].split(' -o ')[0] if T else '')
    r = [dentro_foto(x, s) for x, (_, s) in zip(u, D6)]; ok('ogni foto e\' la sua, intera', len(u) == 6 and all(a > .75 and b for a, b in r), [round(a, 2) for a, _ in r] + [x.shape[:2] for x in u[:1]])
    log = open(core.LOG, encoding='utf-8').read(); ok('la polvere e\' stata tolta coll\'infrarosso', log.count('pellicola, infrarosso: ') == 6 and 'Traceback' not in log, next((x[-1500:] for x in [log] if 'Traceback' in x), ''))
    w.detti.clear(); w.do_film_scan([c[3]], 1000); u = uscite(); ok('un fotogramma solo: il quarto', len(u) == 1 and dentro_foto(u[0], D6[3][1])[0] > .75)
    core.FILM['tipo'] = 'bn'; w.detti.clear(); w.do_film_reanalyze(); p, c = caselle(w); ok('cambiato il tipo: si rifa\' senza lo scanner', p['fkind'] == 'bn' and len(c) == 6 and len(stato()['traccia']) == 13)


def parte_b():
    print('(b) RULLINO INTERO (SA-30): 40 POSTI, 36 FOTO')
    F36, D36 = pellicola(36, passo=37.84, inizio=9.0, lunga=38.1 * 40); passo = 6001 / 4000; pezzi = []; q = 200 / FD
    for k in range(40):
        y = int(round(k * passo * FD)); z = F36[y:y + int(37.8 * MM), :, :3]; pezzi.append(cv2.resize(z, None, fx=q, fy=q, interpolation=cv2.INTER_AREA))
    st = caricatore.ricuci(pezzi, passo * 200); f_, pl, ce = caricatore.foglio(film, st, 65535.0, 200, passo * 200, 40); buoni = [f for f in pl['frames'] if not f['partial']]
    ok('trentasei foto, tutte e solo quelle', len(buoni) == 36, (len(buoni), len(pl['frames'])))
    C = dict(passo=passo, n=40, alto=37.8 / 25.4, largo=25.06 / 25.4, celle=ce); sc = []; tagl = 0
    for f in buoni:
        cc = np.array(f['corners']); m = 1.2 / 25.4; ar = (cc[:, 0].min() / 200 - m, cc[:, 1].min() / 200 - m, cc[:, 0].max() / 200 + m, cc[:, 1].max() / 200 + m); num, sub, d, letta = caricatore.dove(C, ar, 200)
        a = ((num - 1) * passo + sub + d[1]) * 25.4; b = a + d[3] * 25.4; y = min((y for y, _ in D36), key=lambda y: abs(y - (a + b) / 2 + 18)); sc.append(abs((a + b) / 2 - y - 18)); tagl += a > y + .25 or b < y + 35.75
    ok('ogni lettura copre la sua foto, da cima a fondo', not tagl, f'scarto medio {np.mean(sc):.2f} mm, massimo {np.max(sc):.2f} mm')
    diff = max(abs(y - (k * 38.1 + min(D36, key=lambda d: abs(d[0] - k * 38.1))[0] - k * 38.1)) for k, (y, _) in enumerate(D36[:1])) ; u = [abs(y - round(y / 38.1) * 38.1) for y, _ in D36]
    ok('(col solo passo del motore le stesse foto uscirebbero tagliate)', max(u) > 5, f'fino a {max(u):.1f} mm')


def parte_c():
    print('(c) STRISCIA PIU\' CORTA DEL PREVISTO')
    w = scanner(n=6, film='f6.npy', fine=4); t0 = time.time(); w.do_preview(); p, c = caselle(w); ok('il driver si ferma al quarto: restano i primi', 3 <= len(c) <= 4 and time.time() - t0 < 40, (len(c), f'{time.time() - t0:.0f} s'))


def parte_d():
    print('(d) DIAPOSITIVE (SF-210)')
    DS = {}; SC = {}
    for i in range(1, 6):
        s = scena(100 + i, int(23.4 * MM), int(35 * MM)); s = np.rot90(s).copy() if i != 3 else s; z = np.zeros((int(37.8 * MM), int(25.06 * MM), 4), np.uint16); z[..., 3] = 300
        if i == 3: s = cv2.resize(np.rot90(s).copy(), (int(23.4 * MM), int(35 * MM)))
        y, x = int(1.4 * MM), int(.8 * MM); z[y:y + s.shape[0], x:x + s.shape[1], :3] = s * 58000; z[y:y + s.shape[0], x:x + s.shape[1], 3] = 56000; np.save(f'd{i}.npy', z); DS[str(i)] = f'd{i}.npy'; SC[i] = s
    def giro(coda, **k):
        w = scanner(diapo=DS, coda=coda, **k); core.FILM.update(ir=True); w.do_preview(); p, c = caselle(w); return w, p, c
    w, p, c = giro(['1', '2', '3', '4', '5']); s_ = stato(); ok('PREVIEW carica la prima e la mostra', p['fkind'] == 'diapo' and len(c) == 1 and s_['dentro'] == '1' and len(s_['coda']) == 4, (p['fkind'], len(c), s_['dentro']))
    w.do_film_scan(c, 1000); u = uscite(); s_ = stato(); T = [x for x in s_['traccia']]
    ok('SCAN le fa tutte e cinque, una volta sola', len(u) == 5 and not s_['coda'] and not s_['dentro'], len(u)); r = [max(simile(x, np.rot90(SC[i], k)) for k in range(4) if (np.rot90(SC[i], k).shape[0] > np.rot90(SC[i], k).shape[1]) == (x.shape[0] > x.shape[1])) for i, x in enumerate(u, 1)]
    [cv2.imwrite(f'%s/dd{i}.png' % os.environ['DBG'], np.hstack([cv2.resize((x/257).astype('u1'),(600,400)), cv2.resize((np.sqrt(np.rot90(SC[i]) if SC[i].shape[0]>SC[i].shape[1] else SC[i])*255).astype('u1')[...,::-1],(600,400))])) for i,x in enumerate(u,1) if os.environ.get('DBG')]
    ok('nell\'ordine giusto', len(r) == 5 and min(r) > .75, [round(x, 2) for x in r]); ok('ognuna espulsa dopo la lettura', sum('--eject' in x for x in T) == 5); ok('e lo dice', any('5 frames ready' in x for x in testi(w)), testi(w)[-1])
    w, p, c = giro(['1', '2', 'inceppata', '4']); w.do_film_scan(c, 1000); u = uscite(); ok('inceppata alla terza: le prime due restano, e lo dice', len(u) == 2 and any('2 slides done' in x and 'jammed' in x for x in testi(w)), testi(w)[-1])
    try: w, p, c = giro([]); e = ''
    except core.ScanNeedsUser as x: e = str(x)
    ok('caricatore vuoto: dice di caricarlo', 'no slides' in e, e)
    w, p, c = giro(['1', '2', '3']); g = w._film_frame
    def ferma(*a, **k): g(*a, **k); w.cancel.set()
    w._film_frame = ferma
    try: w.do_film_scan(c, 1000)
    except core.Cancelled: pass
    u = uscite(); ok('STOP dopo la prima: si ferma li\', la foto resta', len(u) == 1 and len(stato()['coda']) == 2, (len(u), stato()['coda']))


def parte_e():
    print('(e) MODELLI DIVERSI')
    w = scanner(n=6, film='f6.npy', max=2900, bit=12, ir=False); w.do_preview(); p, c = caselle(w); core.FILM.update(ir=True); w.do_film_scan(c[:1], 967); u = uscite(); T = stato()['traccia'][-1]
    ok('LS-40 senza infrarosso: 12 bit pieni, pulizia software', len(u) == 1 and '--depth 12' in T and 'infrared' not in T, T.split(' -o ')[0])
    w = scanner(n=6, film='f6.npy', bit=14); core.FILM['passate'] = 2; w.do_preview(); p, c = caselle(w); w.do_film_scan(c[:1], 1000); u = uscite(); T = stato()['traccia'][-1]; ok('LS-50: 14 bit, due letture nella stessa passata', '--depth 14' in T and '--samples-per-scan=2' in T and len(u) == 1, T.split(' -o ')[0])
    w = scanner(piano=True); core.CFG['id'] = 'epson2:libusb:1:2'; ok('uno scanner piano non ha caricatore', caricatore.apri(w, core) is None)
    import server; h = server.Hub.__new__(server.Hub); h.worker = w; h.film_live = True; w.film = {'car': None}; ok('scanner piano: niente tasto EJECT', h.feeder() is None)
    w = scanner(n=6, film='f6.npy'); w.film = {'car': caricatore.apri(w, core)}; h.worker = w; ok('caricatore vero: EJECT c\'e\'', h.feeder() == 'striscia')
    w = scanner(n=6, film='f6.npy', fisso=True); w.film = {'car': caricatore.apri(w, core)}; h.worker = w; ok('il driver non sa espellere: niente EJECT', h.feeder() is None)


F6, D6 = pellicola(6); np.save('f6.npy', F6); globals()['parte_' + sys.argv[1]]()
os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
if KO: print(f'{len(KO)} PROVE NON PASSATE: ' + ' · '.join(KO))
sys.exit(1 if KO else 0)
