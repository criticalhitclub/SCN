"""SCN - PROVA DELLE ANIMAZIONI, LA PARTE CATTIVA (5.33) (strumento di sviluppo, non serve per usare il programma).

anim.json scritti da un estraneo, collegamenti, nomi che sono la stessa cartella, file che dichiarano misure enormi, ffmpeg bloccato, disco
pieno. Archivio provvisorio, nessun server, poca memoria: le misure enormi stanno solo nelle intestazioni.

  python strumenti/prova_animazione_sicura.py [cartella col codice da provare]      esce con 1 se una prova non passa"""
import sys, os, glob, io, json, time, zlib, errno, shutil, struct, tempfile, threading, subprocess, tracemalloc, unicodedata, hashlib
from dove import PROG   # (5.34)
ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else PROG
TMP = tempfile.mkdtemp(prefix='scn_sicura_'); FUORI = tempfile.mkdtemp(prefix='scn_fuori_'); KO = []; sys.dont_write_bytecode = True
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP)
import numpy as np
from PIL import Image
import core, layout as LY, cestino, upath, animout, animazione as A
R = A.radice(); EXP = LY.path(core.OUT, 'export'); os.makedirs(EXP, exist_ok=True); PATH0 = os.environ['PATH']


def prova(cosa, f):
    try: r = f()
    except Exception as e: r = (False, f'{type(e).__name__}: {e}'[:160])
    bene, extra = r if isinstance(r, tuple) else (r, '')
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def png(w=60, h=40, modo='RGB', **k): b = io.BytesIO(); Image.new(modo, (w, h), 90 if modo == 'L' else (200, 30, 30)).save(b, 'PNG', **k); return b.getvalue()
def nuova(nome, n=1):
    x = A.nuova(nome)
    for _ in range(n): A.da_file(x, png(), 'a.png')
    return x
def cambia(n, fa):
    p = os.path.join(R, n, 'anim.json'); a = json.load(open(p)); fa(a); json.dump(a, open(p, 'w'))
def errore(f):
    """il messaggio di Errore; ogni altra eccezione esce"""
    try: f()
    except A.Errore as e: return str(e)
    return ''
def script(d, nome, testo):
    os.makedirs(d, exist_ok=True); p = os.path.join(d, nome); open(p, 'w').write('#!/bin/sh\n' + testo); os.chmod(p, 0o755); return p
def pezzo(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
def testa(w, h, quanti=0): return b'\x89PNG\r\n\x1a\n' + pezzo(b'IHDR', struct.pack('>2I5B', w, h, 8, 0, 0, 0, 0)) + (pezzo(b'acTL', struct.pack('>2I', quanti, 0)) + pezzo(b'fcTL', struct.pack('>5I2H2B', 0, w, h, 0, 0, 1, 10, 0, 0)) if quanti else b'') + pezzo(b'IDAT', zlib.compress(b'\0' * 100)) + pezzo(b'IEND', b'')


try:
    print('ANIM.JSON DI UN ESTRANEO')
    buona = nuova('Buona', 2)
    def percorsi():
        v = os.path.join(FUORI, 'vacanze.png'); foto = os.path.join(core.DIR_PRONTE, 'CS_0001.png'); [open(p, 'wb').write(png()) for p in (v, foto)]
        m = dict(w=60, h=40, dpi=150, mr=0, mf='own'); n = nuova('Estraneo'); cambia(n, lambda a: a['file'].update({v[:-4]: m, '../../../cut/CS_0001': m})); A.pulisci()
        try: A.svuota()
        finally: shutil.rmtree(os.path.join(R, n))
        return os.path.exists(v) and os.path.exists(foto)
    prova('chiavi che sono percorsi: i file di altri restano dove sono', percorsi)
    K = '"><img src=x onerror=alert(1)>'
    casi = {'dpi 0': lambda a: a.update(dpi=0), 'dpi del file 0': lambda a: a['file']['0001'].update(dpi=0), 'misura negativa': lambda a: a['file']['0001'].update(w=-5), 'tela testo': lambda a: a.update(tw='x'), 'voce senza chiave': lambda a: a.update(frames=[{'f': '0001'}]),
            'f elenco': lambda a: a.update(frames=[{'f': ['x'], 'k': 1, 't': 1}]), 'file nullo': lambda a: a['file'].update({'0001': None}), 'export numero': lambda a: a.update(export=5), 'export strani': lambda a: a.update(export=[{'file': 5}, {'file': '../x'}, 3]),
            'tenuta enorme': lambda a: a['frames'][0].update(t=10**12), 'fps enorme': lambda a: a.update(fps=1e9), 'fps NaN': lambda a: a.update(fps=float('nan')), 'sfondo testo': lambda a: a.update(sfondo='red'), 'chiave con HTML': lambda a: (a['file'].update({K: a['file']['0001']}), a['frames'].append({'k': 9, 'f': K, 't': 1})),
            'un milione di voci': lambda a: a.update(frames=a['frames'] * 10**6), 'due voci con la stessa chiave': lambda a: a.update(frames=a['frames'] * 2), 'esp elenco': lambda a: a.update(esp=[1])}
    def assurdi():
        male = []
        for k, f in casi.items():
            n = nuova('Rotta'); cambia(n, f)
            try:
                for che, fa in (('elenco', A.elenco), ('stato', lambda: A.stato(n)), ('pulisci', A.pulisci), ('prossimo', A._prossimo), ('immagine', lambda: A.immagine(n, '0001', 60))):
                    try: r = fa()
                    except A.Errore: continue
                    except Exception as e: male.append(f'{k}/{che}: {type(e).__name__}'); continue
                    if che == 'elenco' and buona not in [x['nome'] for x in r]: male.append(f'{k}: elenco')
                    if che == 'stato' and not (1 <= r['fps'] <= 30 and all(1 <= x['t'] <= 999 and x['f'].isdigit() for x in r['frames'])): male.append(f'{k}: valori')
            finally: shutil.rmtree(os.path.join(R, n))
        return not male, '; '.join(male)[:300] or f'{len(casi)} casi'
    prova('valori assurdi: corretti o rifiutati, mai un errore di programma', assurdi)
    def html():
        n = nuova('Html'); open(os.path.join(EXP, 'q.gif'), 'w').close(); cambia(n, lambda a: a.update(export=[{'file': 'q.gif', 'w': K, 'h': 1, 'bytes': K, 'fotogrammi': 1}])); s = json.dumps(A.stato(n)['export']); A.cancella(n); return 'onerror' not in s
    prova('i numeri dell\'elenco dei file fatti sono numeri', html)
    def profondo():
        n = nuova('Profonda'); open(os.path.join(R, n, 'anim.json'), 'w').write('[' * 200000)
        try: return [x['nome'] for x in A.elenco()] == [buona] and A.pulisci() is None
        finally: shutil.rmtree(os.path.join(R, n))
    prova('un anim.json annidato all\'infinito si salta', profondo)
    def filo():
        n = nuova('Ferma'); v = A._contorno; viste = []; A.imposta(n, forza=11); A.imposta(buona, forza=12); A.VISTA[0] = n; dorme = time.sleep
        def finto(nome, f, forza, tipo='oggetti'):
            viste.append(nome)
            if nome == n: raise RuntimeError('rotta')
            raise SystemExit                                   # la buona e' arrivata: il filo di prova finisce qui
        A._contorno = finto; A.OCCUPATO[0] = lambda: False; A._TAGLIA.set(); time.sleep = lambda s: dorme(min(s, .01)); t = threading.Thread(target=A.ciclo_contorni, daemon=True)
        old = threading.excepthook; threading.excepthook = lambda a: None; t.start(); t.join(2); time.sleep = dorme; A._contorno = v; threading.excepthook = old; A.VISTA[0] = ''; r = buona in viste; A.cancella(n); return r, len(viste)
    prova('i contorni: un\'animazione che da\' errore non ferma le altre', filo)
    def collegamento():
        n = nuova('Legata'); q = os.path.join(FUORI, 'documenti'); os.makedirs(q); [open(os.path.join(q, x), 'w').write('x') for x in ('tesi.doc', '0007.png')]; r = os.path.join(R, n, 'removed'); os.rmdir(r); os.symlink(q, r); A.svuota(); A.pulisci(); os.unlink(r); shutil.rmtree(os.path.join(R, n)); return sorted(os.listdir(q)) == ['0007.png', 'tesi.doc'], os.listdir(q)
    prova('"delete for good" non passa da un collegamento', collegamento)
    def estranei():
        n = nuova('Miei'); p = os.path.join(R, n, 'removed'); [open(os.path.join(p, x), 'w').write('x') for x in ('appunti.txt', '0099.png')]; A.svuota(); r = os.listdir(p); A.cancella(n); return r == ['appunti.txt'], r
    prova('e toglie solo i file che ha scritto SCN', estranei)

    print('MENTRE ARRIVA UN FOTOGRAMMA')
    class W:                                                    # il lavoro dello scanner, senza scanner
        def __init__(s, durante): s.d, s.dette = durante, []
        def say(s, che, **q): s.dette.append((che, q))
        def scan(s, dpi, color=True): s.d(); return np.full((40, 60, 3), 77, np.uint8)
    def scansione():
        n = nuova('Scatto'); m = []; w = W(lambda: m.extend([errore(lambda: A.rinomina(n, 'Altro')), errore(lambda: A.cancella(n))])); core.Worker.do_anim(w, n); r = len(A.stato(n)['frames']) == 2 and all(m) and A.rinomina(n, 'Dopo') == 'Dopo'; return r, m[0] if m else ''
    prova('scansione: non si rinomina e non si cancella, il fotogramma arriva, dopo si puo\'', scansione)
    def sparita():
        n = nuova('Sparita'); w = W(lambda: shutil.rmtree(os.path.join(R, n))); core.Worker.do_anim(w, n); k = next(q for c, q in w.dette if c == 'anim_nuovi'); return len(A.stato(k['nome'])['frames']) == 1 and any(c == 'status' for c, _ in w.dette), k['nome']
    prova('la sua animazione non c\'e\' piu\': il fotogramma e\' in una nuova', sparita)
    def importa():
        n = nuova('Importa'); v = upath.scrivi; m = []
        def s(p, d):
            if 'frames' in p and not m: m.append(errore(lambda: A.rinomina(n, 'Via')))
            return v(p, d)
        upath.scrivi = s
        try: A.da_file(n, png(), 'b.png')
        finally: upath.scrivi = v
        return len(A.stato(n)['frames']) == 2 and bool(m[0])
    prova('lo stesso mentre si importa un file', importa)

    print('NOMI E CARTELLE')
    def stessa():
        n = nuova('Caff\u00e8', 3); v = A._libero; g = [n]; A._libero = lambda b: g.pop() if g else v(b)      # come se il disco dicesse "libero" e la cartella ci fosse
        try: r = A.nuova('x')
        finally: A._libero = v
        return r != n and len(A.stato(n)['frames']) == 3, r
    prova('nuova: mai sopra una cartella che c\'e\'', stessa)
    prova('accenti in due pezzi e sigma finale: lo stesso nome', lambda: (A.nuova('\u03b1\u03c3'), A.nuova('Citt\u00e0')) and all(A._libero(x)[-1] == '2' for x in ('\u03b1\u03c2', unicodedata.normalize('NFD', 'Citt\u00e0'))))
    prova('nomi riservati e segni che girano il testo', lambda: not any(A.nome_valido(x) for x in ('COM\u00b9', 'CONIN$', 'con .txt', 'a\u202egpj', '\ud800')) and all(A.nome_valido(x) for x in ('Conte', 'Com\u00f2', 'Natale \U0001f468\u200d\U0001f469\u200d\U0001f467')) and A.nuova('\ud800Surrogato') == 'Surrogato')
    def torna():
        a, b = nuova('Prima'), nuova('Seconda'); A.cancella(a); A.cancella(b); q = os.path.join(A.tolte(), A._giri()[-1]); os.rename(os.path.join(q, b), os.path.join(q, 'CON')); v = os.rename
        def r(x, y):
            if x.endswith('CON'): raise OSError(13, 'occupata')
            return v(x, y)
        os.rename = r
        try: return A.rimetti() == a
        finally: os.rename = v; A.svuota()
    prova('UNDO: una che non torna non ferma le altre', torna)

    print('MISURE, PRIMA DI DECODIFICARE')
    def grande(b, nome='x.png'):
        n = A.nuova('Misure'); v = Image.Image.load; Image.Image.load = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('si decodifica'))
        import PIL.ImageFile as F; vf = F.ImageFile.load; F.ImageFile.load = Image.Image.load; reg = []; log = A._log; A._log = lambda t: reg.append(t)
        try: m = errore(lambda: A.da_file(n, b, nome))
        finally: Image.Image.load = v; F.ImageFile.load = vf; A._log = log; A.cancella(n)
        return bool(m) and 'decodifica' not in ' '.join(reg) and ('too big' in m or 'too many' in m), m
    prova('un PNG che dichiara 60000 x 60000', lambda: grande(testa(60000, 60000))); prova('un APNG che dichiara 1900 fotogrammi da 100 megapixel', lambda: grande(testa(10000, 10000, 1900)))
    def gif():
        fr = [Image.new('P', (1000, 1000), i % 7) for i in range(60)]; [(x.putpalette([i, i, i] * 256), x.putpixel((i, i), 3)) for i, x in enumerate(fr)]; b = io.BytesIO(); fr[0].save(b, 'GIF', save_all=True, append_images=fr[1:], duration=50, optimize=False); del fr
        n = A.nuova('Lunga'); tracemalloc.start(); k = A.da_file(n, b.getvalue(), 'x.gif'); picco = tracemalloc.get_traced_memory()[1] >> 20; tracemalloc.stop(); p = A.stato(n)['indietro']; A.annulla(n); return len(k) == 60 and picco < 30 and p == 'add' and not A.stato(n)['frames'], f'60 fotogrammi, picco {picco} MB'
    prova('una GIF lunga: un fotogramma alla volta in memoria, un passo solo di UNDO', gif)
    def eps():
        d = os.path.join(FUORI, 'gs'); script(d, 'gs', f'echo x >> "{d}/log"\nexit 1\n'); os.environ['PATH'] = d + os.pathsep + PATH0
        from PIL import EpsImagePlugin as E; E.gs_binary = None
        try: m = errore(lambda: A.da_file(buona, b'%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 50 50\n%%EndComments\nshowpage\n%%EOF\n', 'x.png'))
        finally: os.environ['PATH'] = PATH0
        return bool(m) and not os.path.exists(os.path.join(d, 'log')), m
    prova('un EPS travestito: rifiutato, Ghostscript non parte', eps)
    def novantasei():
        n = A.nuova('Schermo'); A.da_file(n, png(3000, 2000, 'L', dpi=(96, 96)), 'x.png'); w = A._leggi(n)['tw']; A.cancella(n); return w <= 11.71, f'{w:.1f} pollici'
    prova('96 dpi vuol dire "non lo so", come 72', novantasei)
    def tela():
        n = nuova('Tela'); A.imposta(n, dpi=150); m = errore(lambda: A.da_file(n, png(9000, 6000, 'L', dpi=(91, 91)), 'x.png', lotto='x')); a = A._leggi(n); f = len(os.listdir(os.path.join(R, n, 'frames'))); return 'too big' in m and len(a['frames']) == 1 and f == 1, m
    prova('una tela impossibile: detto subito, niente resta', tela)

    print('ESPORTARE')
    def finto(corpo): d = os.path.join(FUORI, 'ff'); script(d, 'ffmpeg', 'case "$*" in *-encoders*) echo " V libx264 x"; echo " V prores_ks x"; exit 0;; esac\n' + corpo); os.environ['PATH'] = d + os.pathsep + PATH0; animout._codif.clear()
    def bloccato(come):
        finto('exec sleep 14\n'); n = A.nuova('Bloccato'); A.da_file(n, png(900, 600), 'a.png'); A.imposta(n, esp={'fmt': 'mp4'}, taglio=False); r = []; animout.MUTO = 180 if come == 'stop' else 1.5; A._FERMA.clear()
        def va():
            try: A.esporta(n); r.append('finito')
            except BaseException as e: r.append(f'{type(e).__name__}: {e}')
        t = threading.Thread(target=va, daemon=True); t0 = time.time(); t.start(); time.sleep(1)
        if come == 'stop': A._FERMA.set()
        t.join(6); vivo = t.is_alive(); s = time.time() - t0; t.join(20); A._FERMA.clear(); A.ESPORTA['fase'] = ''; os.environ['PATH'] = PATH0; animout.MUTO = 180; A.cancella(n)
        return not vivo and ('Fermato' in r[0] if come == 'stop' else 'stopped answering' in r[0]) and not glob.glob(os.path.join(EXP, '.scn_*')), f'{s:.1f} s, {r[0]}'
    prova('ffmpeg bloccato: STOP lo chiude', lambda: bloccato('stop')); prova('ffmpeg bloccato e nessuno preme STOP: si chiude da solo', lambda: bloccato('muto'))
    def qui():
        p = script(TMP, 'ffmpeg', 'exit 0\n'); os.environ['PATH'] = '.' + os.pathsep + TMP + os.pathsep + PATH0
        try: r = animout._ffmpeg()
        finally: os.environ['PATH'] = PATH0; os.remove(p)
        return r != p, r
    prova('l\'ffmpeg della cartella corrente non si usa', qui)
    def resti():
        p = os.path.join(EXP, '.scn_0123456789ab.tmp'); q = os.path.join(EXP, '.scn_ba9876543210.tmp'); mio = os.path.join(EXP, '.scn_mio.tmp'); [open(x, 'w').write('x') for x in (p, mio)]; os.makedirs(q); A.pulisci(); r = (os.path.exists(p), os.path.exists(q), os.path.exists(mio)); return r == (False, False, True), r
    prova('esportazioni interrotte: tolte all\'avvio, il resto no', resti)
    def buono():
        n = nuova('Mentre', 2); s = A.stato(n); o = animout.esporta; A.imposta(n, esp={'fmt': 'mov'}, taglio=False); A.ESPORTA['nome'] = n            # come fa server.py
        def e(*a, **k): A.togli(n, [s['frames'][0]['k']]); A.svuota(); return o(*a, **k)
        animout.esporta = e
        try: v = A.esporta(n)
        finally: animout.esporta = o; A.ESPORTA['fase'] = ''
        A.svuota(); return v[0]['fotogrammi'] == 2 and not os.listdir(os.path.join(R, n, 'removed'))
    prova('"delete for good" mentre si esporta: l\'esportazione finisce', buono)

    print('SCRITTURA DELLE SCANSIONI E FOTOGRAMMI PREPARATI IN ANTICIPO')
    def scritta():
        im = np.random.default_rng(1).integers(0, 256, (301, 203, 3), np.uint8); im[:80] = 30; b = A._png_scan(im, 300); q = Image.open(io.BytesIO(b)); q.load()
        return (np.asarray(q)[..., ::-1] == im).all() and abs(q.info['dpi'][0] - 300) < .02, q.info
    prova('una scansione riletta e\' identica, coi suoi dpi', scritta)
    def anticipo():
        o = A.componi; fatti = []
        def c(nome, a, f, W, H): fatti.append(f); time.sleep(.002); return np.full((H, W, 4), int(f), np.uint8)
        A.componi = c
        try:
            G = [f'{i:04d}' for i in range(40)]; p = A._Pronti({}, 'x', 8, 8); p.quanti = 10; male = 0
            for giro in (G, G + G, G + G[-2:0:-1]):
                p.nuovo(giro); male += sum(int(p.leggi(i, f)[0, 0, 0]) != int(f) for i, f in enumerate(giro)); male += len(p.fatti) > 13
            p.chiudi(); return not male and len(fatti) < 175, f'{len(fatti)} composti per 158 chiesti, {male} sbagliati'
        finally: A.componi = o
    prova('ognuno al suo posto, e la memoria ha un limite', anticipo)
    def errore_dentro():
        o = A.componi; n0 = threading.active_count()
        def c(nome, a, f, W, H):
            if f == '0003': raise OSError('rotto')
            return np.zeros((H, W, 4), np.uint8)
        A.componi = c
        try:
            p = A._Pronti({}, 'x', 8, 8); p.nuovo([f'{i:04d}' for i in range(6)])
            try: [p.leggi(i, f'{i:04d}') for i in range(6)]; return False
            except OSError as e: m = str(e)
            p.chiudi(); time.sleep(.3); return m == 'rotto' and threading.active_count() <= n0, m
        finally: A.componi = o
    prova('un fotogramma che non si legge: l\'errore arriva, nessun filo resta', errore_dentro)

    def grande():
        def giro(w, h, sf): l = 2 * (w + h); t = (np.arange(600) + sf) * l / 600; return np.array([(x, 0) if x < w else (w, x - w) if x < w + h else (2 * w + h - x, h) if x < 2 * w + h else (0, l - x) for x in t]) - [w / 2, h / 2]
        o = []
        for w, h in ((148, 210), (210, 297)):
            Q = giro(w, h, 0); g = np.radians(1.5); P = (giro(w, h, .5) - [3, -2]) @ np.array([[np.cos(g), -np.sin(g)], [np.sin(g), np.cos(g)]]); m = A._combacia(P, Q); o.append((round(m[0], 2), round(m[3], 3)))
        return all(abs(abs(x[0]) - 1.5) < .05 and x[1] < .1 for x in o), o
    prova('align: un foglio A5 e uno A4 combaciano con se stessi', grande)

    print('DISCO PIENO')
    def pieno():
        n = nuova('Piena'); v = upath.scrivi; male = []; m = ''
        for i in range(1, 6):
            c = [0]
            def s(p, d):
                c[0] += 1
                if c[0] == i: raise OSError(errno.ENOSPC, 'No space left on device')
                return v(p, d)
            upath.scrivi = s; prima = A._leggi(n)['frames']
            try: m = errore(lambda: A.da_file(n, png(), 'c.png')) or m
            finally: upath.scrivi = v
            a = A._leggi(n); ff = {x[:-4] for x in os.listdir(os.path.join(R, n, 'frames'))}
            if a['frames'][:len(prima)] != prima or ff != {x['f'] for x in a['frames']}: male.append(i)
        return not male and 'disk is full' in m, m if not male else f'scritture {male}: file orfani'
    prova('detto chiaro, e nessun file orfano', pieno)
finally:
    os.environ['PATH'] = PATH0; os.chdir('/'); shutil.rmtree(TMP, ignore_errors=True); shutil.rmtree(FUORI, ignore_errors=True)
print('\nTUTTO BENE' if not KO else f'\n{len(KO)} NON VANNO: ' + ' · '.join(KO)); sys.exit(1 if KO else 0)
