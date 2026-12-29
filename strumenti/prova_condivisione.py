"""Prove dello scanner condiviso (condivisione.py), su questo computer solo e con uno scanner finto: niente di SCN viene toccato.

    python strumenti/prova_condivisione.py          (Linux, Mac, Windows; due porte libere a caso, solo per la prova)

Due processi: uno ha lo scanner (questo file con --server), l'altro e' la postazione. Si abbinano, scansionano, si scollegano; poi si
prova tutto quello che non deve funzionare: codici sbagliati, richieste rotte, enormi, ripetute, connessioni che cadono o non finiscono
mai, e un "server" abbinato ma cattivo che risponde cose senza senso."""
import os, re, ssl, sys, json, time, zlib, socket, struct, shutil, tempfile, threading, subprocess

from dove import PROG   # (5.34)
sys.path.insert(0, PROG)
OK, NO = [], []


def dice(cosa, va, extra=''):
    (OK if va else NO).append(cosa); print(('  ok   ' if va else '  NO   ') + cosa + (f'  [{extra}]' if extra else ''), flush=True)


def png(w, h, col=b'\x40\x80\xc0'):
    k = lambda t, b: struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t + b))
    return b'\x89PNG\r\n\x1a\n' + k(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + k(b'IDAT', zlib.compress((b'\0' + col * w) * h, 1)) + k(b'IEND', b'')


# ================================================================== il computer con lo scanner: un processo a parte, comandato da stdin
def server():
    import condivisione as C
    st = {'libero': True, 'dura': 0.3, 'insieme': 0, 'max': 0, 'fatte': 0, 'errore': None}; L = threading.Lock()

    def esegui(p):
        with L: st['insieme'] += 1; st['max'] = max(st['max'], st['insieme'])
        try:
            time.sleep(st['dura'])
            if st['errore']: raise C.Errore(*st['errore'])
            r = p.ric; f = os.path.join(p.dir, 'vetro.png'); w, h = (r['w'], r['h']) if r['w'] else (8.5, 11.7)
            n = 1 if r['tipo'] == 'vetro' else 3
            for i in range(n):
                f = os.path.join(p.dir, f'pag_{i}.png'); p.file.append(f)
                with open(f, 'wb') as fh: fh.write(png(round(w * r['dpi']), round(h * r['dpi']), bytes([i, st['fatte'] % 256, 9])))
            p.info = {'dpi': r['dpi'], 'bed': [8.5, 11.7], 'name': 'Finto V600'}; st['fatte'] += 1
        finally:
            with L: st['insieme'] -= 1
    s = C.Server(lambda: {'ok': True, 'name': 'Finto V600', 'scn': '5.32', 'bed': [8.5, 11.7], 'fogli': True, 'resolutions': [75, 150, 300]}, lambda: st['libero'], esegui, lambda t: print('LOG ' + t, file=sys.stderr, flush=True))
    s.T_STRETTA, s.T_RICHIESTA, s.T_PEZZO = 2, 3, 3        # tempi corti, per non aspettare
    print(json.dumps({'pronto': 1}), flush=True)
    for l in sys.stdin:
        c = json.loads(l); a = c['a']; r = {}
        if a == 'avvia': r['r'] = s.avvia(); r['errore'] = s.errore
        elif a == 'ferma': s.ferma()
        elif a == 'codice': r['r'] = s.crea_codice()
        elif a == 'scade': s.scade = time.monotonic() - 1
        elif a == 'st': st.update(c['v'])
        elif a == 'togli': r['r'] = s.togli(c['id'])
        elif a == 'dico': r = {'pubblico': s.pubblico(), 'st': st, 'linee': len(s._linee), 'passate': {k: p.stato for k, p in s.passate.items()}, 'tmp': os.listdir(C.TMP) if os.path.isdir(C.TMP) else [], 'thread': threading.active_count()}
        elif a == 'esci': print('{}', flush=True); break
        print(json.dumps(r), flush=True)
    s.ferma(); time.sleep(0.5)


class Processo:
    def __init__(self, d, porta, py):
        env = dict(os.environ, SCN_CONDIVISIONE=os.path.join(d, 'server.json'), SCN_CONDIVISIONE_PORTA=str(porta), PYTHONDONTWRITEBYTECODE='1')
        self.log = open(os.path.join(d, 'server.log'), 'a+', encoding='utf-8')
        self.p = subprocess.Popen([py, os.path.abspath(__file__), '--server'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True, env=env); self.p.stdout.readline()

    def __call__(self, a, **k):
        self.p.stdin.write(json.dumps(dict(k, a=a)) + '\n'); self.p.stdin.flush(); return json.loads(self.p.stdout.readline())

    def righe(self): self.log.seek(0); return self.log.read()


def porta_libera():
    while True:
        a = socket.socket(); a.bind(('127.0.0.1', 0)); n = a.getsockname()[1]; a.close()
        b = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); c = socket.socket()
        try: b.bind(('', n + 1)); c.bind(('', n)); return n
        except OSError: pass
        finally: b.close(); c.close()


def aspetta(f, s=10):
    t0 = time.time()
    while time.time() - t0 < s:
        if f(): return True
        time.sleep(0.1)
    return False


def errore(f, *a, **k):
    try: return f'nessun errore: {f(*a, **k)!r}'
    except Exception as e: return f'{type(e).__name__}: {e}'


def main():
    d = tempfile.mkdtemp(prefix='scn_cond_'); porta = porta_libera(); py = os.environ.get('SCN_PROVA_PY') or sys.executable
    os.environ.update(SCN_CONDIVISIONE=os.path.join(d, 'postazione.json'), SCN_CONDIVISIONE_PORTA=str(porta))
    import condivisione as C
    if not C.disponibile(): print('qui la cifratura con chiave condivisa non c\'e\' (serve Python 3.13, o il 3.12 con la OpenSSL di sistema)'); return 1
    S = Processo(d, porta, py); t0 = time.time()

    def aperta():
        x = socket.socket(); x.settimeout(1)
        try: x.connect(('127.0.0.1', porta)); return True
        except OSError: return False
        finally: x.close()

    def cerca(): return [v for v in C.cerca(1) if v['porta'] == porta]

    def grezza(ident, chiave, dati, attesa=5, meta=None):
        """una connessione TLS a mano: manda quello che si vuole -> la risposta"""
        ctx = C._contesto(False); C.metti_chiave(ctx, client=lambda _: (ident, chiave))
        with socket.create_connection(('127.0.0.1', porta), 3) as x:
            with ctx.wrap_socket(x) as s:
                s.settimeout(attesa)
                try: s.sendall(dati)
                except OSError: pass
                if meta: return meta(s)
                b = b''
                while True:
                    try: q = s.recv(65536)
                    except (OSError, ValueError): break
                    if not q: break
                    b += q
                return b
    try:
        print('1. spenta, accesa, abbinata')
        dice('spenta: nessuna porta aperta, nessuna risposta a chi cerca', not aperta() and not cerca())
        r = S('avvia'); dice('accesa', r['r'] is True and aperta(), r['errore']); v = cerca(); dice('chi cerca la trova', len(v) == 1 and v[0]['nome'] == C.nome_pc(), str(v))
        dice('senza codice non ci si abbina', 'Rifiutato' in errore(C.abbina, f'127.0.0.1:{porta}', 'AAAA-BBBB-CCCC'))
        cod = S('codice')['r']; dice('codice sbagliato: rifiutato', 'Rifiutato' in errore(C.abbina, f'127.0.0.1:{porta}', 'AAAA-BBBB-CCCC'))
        dice('indirizzo fuori dalla rete locale: nemmeno provato', 'your own network' in errore(C.abbina, '8.8.8.8', cod)); dice('indirizzo con dentro altro', 'your own network' in errore(C.abbina, '127.0.0.1\r\nX: y', cod))
        sid = C.abbina(f'127.0.0.1:{porta}', cod.lower().replace('-', ' ')); dice('codice giusto (minuscolo, con gli spazi): abbinata', bool(C._ID.fullmatch(sid)))
        dice('lo stesso codice una seconda volta: rifiutato', 'Rifiutato' in errore(C.abbina, f'127.0.0.1:{porta}', cod))
        S('codice'); S('scade'); dice('codice scaduto: rifiutato', S('dico')['pubblico']['codice'] is None)
        cod = S('codice')['r']; sb = [errore(C.abbina, f'127.0.0.1:{porta}', 'ZZZZ-ZZZZ-ZZZ' + str(i)) for i in range(5)]
        dice('dopo 5 codici sbagliati quel computer non si ascolta piu\', nemmeno col codice giusto', all('Rifiutato' in x for x in sb) and 'Rifiutato' in errore(C.abbina, f'127.0.0.1:{porta}', cod))
        dice('le chiavi non escono dalla finestra', not re.search('[0-9a-f]{64}', json.dumps(S('dico')['pubblico'])))
        if os.name != 'nt': dice('file delle chiavi leggibile solo da chi usa SCN', all(os.stat(os.path.join(d, f)).st_mode & 0o77 == 0 for f in ('server.json', 'postazione.json')))

        print('\n2. scansioni')
        R = C.Remoto(sid, ricorda=True); s = R.stato(); dice('si vede lo scanner', s['ok'] and s['name'] == 'Finto V600' and s['bed'] == [8.5, 11.7], str(s)); dice('nell\'elenco degli scanner', C.elenco()[0]['name'].startswith('Finto V600'), str(C.elenco()))
        sc = C.ScannerRemoto(sid, log=lambda t: None); f = os.path.join(d, 'a.png')
        i = sc.scan(150, 1, 1, 4, 6, f); dice('passata sul vetro', C.misure(f) == (600, 900) and i['backend'] == 'remoto' and i['dpi'] == 150, str(i))
        with open(f, 'rb') as fh: b = fh.read()
        dice('immagine identica a quella dello scanner', b == png(600, 900, bytes([0, 0, 9])))
        i = sc.scan(75, 0, 0, 0, 0, f); dice('tutto il vetro (anteprima)', C.misure(f) == (638, 878), str(C.misure(f)))
        i = sc.scan(75, 6, 6, 20, 20, f); dice('area piu\' grande del vetro: ridotta al vetro', abs(C.misure(f)[0] - 2.5 * 75) <= 1 and abs(C.misure(f)[1] - 5.7 * 75) <= 1, str(C.misure(f)))
        i = sc.scan_feeder(100, os.path.join(d, 'fogli')); dice('alimentatore: tre pagine', len(i['pages']) == 3 and all(os.path.getsize(x) > 100 for x in i['pages']))
        dice('finite: buttate sul computer con lo scanner', aspetta(lambda: not S('dico')['passate'] and not S('dico')['tmp']))
        S('st', v={'errore': ['occupato', 'the scanner was just taken']}); x = errore(sc.scan, 75, 0, 0, 1, 1, f); S('st', v={'errore': None}); dice('errore dello scanner: arriva col suo motivo', 'ScannerBusy' in x, x)
        S('st', v={'dura': 0.4}); ris = []
        def una(n):
            g = os.path.join(d, f'm{n}.png'); ris.append((errore(sc.scan, 75, 0, 0, 1, 1, g), os.path.exists(g)))
        tt = [threading.Thread(target=una, args=(n,)) for n in range(4)]; [t.start() for t in tt]; [t.join() for t in tt]
        dice('quattro insieme: una alla volta, tutte arrivate', all(x[1] for x in ris) and S('dico')['st']['max'] == 1, f'insieme al massimo: {S("dico")["st"]["max"]}')
        S('st', v={'libero': False}); ids = [errore(R.chiedi, 'POST', '/passata', {'tipo': 'vetro', 'dpi': 75}) for _ in range(6)]
        dice('mentre lo scanner e\' occupato si fa la fila, al massimo 4 per postazione', sum('nessun errore' in x for x in ids) == 4 and 'too many' in ids[5], ids[5]); fatte = S('dico')['st']['fatte']
        S('ferma'); S('st', v={'libero': True, 'dura': 0.3}); S('avvia'); time.sleep(1); dice('spenta e riaccesa: la fila di prima e\' sparita e non parte niente', not S('dico')['passate'] and S('dico')['st']['fatte'] == fatte)

        print('\n3. una postazione abbinata che manda cose sbagliate')
        ch = bytes.fromhex(R.s['chiave']); io = R.s['id']; cattive = [{'tipo': 'x'}, {'tipo': 'vetro'}, {'tipo': 'vetro', 'dpi': 1e9}, {'tipo': 'vetro', 'dpi': -300}, {'tipo': 'vetro', 'dpi': '300'}, {'tipo': 'vetro', 'dpi': True},
            {'tipo': 'vetro', 'dpi': 300, 'w': -1, 'h': 5}, {'tipo': 'vetro', 'dpi': 300, 'x': 50, 'w': 5, 'h': 5}, {'tipo': 'vetro', 'dpi': 12800}, {'tipo': 'vetro', 'dpi': 300, 'w': [1], 'h': {}},
            {'tipo': 'fogli', 'dpi': 300, 'max': 1e6}, {'tipo': 'fogli', 'dpi': 9600}, {'tipo': 'vetro', 'dpi': 50, 'w': 1e-9, 'h': 1e-9}]
        x = [errore(R.chiedi, 'POST', '/passata', c) for c in cattive]; dice(f'{len(cattive)} richieste con valori assurdi: tutte rifiutate con un motivo', all('NonAccettata' in q for q in x), x[2] + ' · ' + x[8])
        def posta(corpo, lung=None, via='/passata', testa=b''): return f'POST {via} HTTP/1.1\r\nHost: x\r\nContent-Length: {len(corpo) if lung is None else lung}\r\n'.encode() + testa + b'\r\n' + corpo
        x = {k: grezza(io, ch, v)[:12] for k, v in {'json rotto': posta(b'{"tipo":'), 'non un oggetto': posta(b'[1,2]'), 'NaN': posta(b'{"tipo":"vetro","dpi":NaN}'), 'infinito': posta(b'{"tipo":"vetro","dpi":1e999}'), 'annidato': posta(b'[' * 16000),
             'numero lunghissimo': posta(b'{"tipo":"vetro","dpi":' + b'9' * 9000 + b'}'), 'lunghezza negativa': posta(b'{}', -5), 'lunghezza enorme': posta(b'{}', 10 ** 12), 'lunghezza a parole': posta(b'{}', 'tanta')}.items()}
        dice('corpi rotti, annidati, troppo lunghi: errore 400, subito', all(b' 400' in q for q in x.values()), str({k: q for k, q in x.items() if b' 400' not in q}))
        x = grezza(io, ch, b'GET /' + b'a' * 200000 + b' HTTP/1.1\r\n\r\n')[:12]; y = grezza(io, ch, b'GET /stato HTTP/1.1\r\n' + b''.join(b'X%d: 1\r\n' % i for i in range(500)) + b'\r\n')[:12]
        dice('riga e intestazioni enormi: rifiutate', b' 414' in x and b' 431' in y, f'{x} {y}')
        x = [grezza(io, ch, f'GET {v} HTTP/1.1\r\n\r\n'.encode('latin-1'))[:12] for v in ('/passata/../../etc/passwd', '/passata/%2e%2e/0', '/', '//', '/passata/' + '0' * 16 + '/\xb2', '/abbina')]; dice('percorsi inventati: 404', all(b' 404' in q for q in x), str(x))
        dice('una chiave vecchia o inventata non entra', 'Rifiutato' in errore(C._chiedi, '127.0.0.1', porta, io, b'x' * 32, 'GET', '/stato') and 'Rifiutato' in errore(C._chiedi, '127.0.0.1', porta, 'f' * 16, ch, 'GET', '/stato'))
        cod = S('codice')['r']; k = C._chiave_codice(cod); x = grezza(C.ABBINA, k, b'GET /stato HTTP/1.1\r\n\r\n')[:12]; y = grezza(C.ABBINA, k, posta(b'{}'))[:12]; dice('col codice ci si puo\' solo abbinare: niente stato, niente passate', b' 403' in x and b' 403' in y)
        S('st', v={'dura': 1.5}); pid = R.chiedi('POST', '/passata', {'tipo': 'vetro', 'dpi': 75})['id']; s2 = C.abbina(f'127.0.0.1:{porta}', cod); R2 = C.Remoto(s2)
        dice('la passata di una postazione non si vede dall\'altra', 'was stopped' in errore(R2.chiedi, 'GET', '/passata/' + pid)); S('st', v={'dura': 0.3})
        dice('abbinata di nuovo: sul computer con lo scanner resta una volta sola', aspetta(lambda: len(S('dico')['pubblico']['postazioni']) == 1)); R, io, ch = R2, R2.s['id'], bytes.fromhex(R2.s['chiave']); sc = C.ScannerRemoto(sid, log=lambda t: None)

        print('\n4. connessioni che cadono, non finiscono o sono troppe')
        pid = R.chiedi('POST', '/passata', {'tipo': 'vetro', 'dpi': 600})['id']; aspetta(lambda: R.chiedi('GET', '/passata/' + pid)['stato'] == 'pronta')
        def meta(s): return len(s.recv(3000))
        n = grezza(io, ch, f'GET /passata/{pid}/0 HTTP/1.1\r\n\r\n'.encode(), meta=meta); g = os.path.join(d, 'dopo.png'); R.chiedi('GET', f'/passata/{pid}/0', su=g, massimo=10 ** 8)
        dice('immagine interrotta a meta\' dalla postazione: si richiede e arriva intera', n > 0 and C.misure(g) == (5100, 7020), str(C.misure(g))); R.chiedi('DELETE', '/passata/' + pid)
        fermi = []
        for i in range(30):
            x = socket.socket(); x.settimeout(2)
            try: x.connect(('127.0.0.1', porta)); fermi.append(x)
            except OSError: pass
        time.sleep(0.5); a = S('dico')['linee']; via = aspetta(lambda: S('dico')['linee'] == 0, 8)
        dice('30 connessioni mute da un computer: ne tiene 12, e le chiude da sola', a == 12 and via, f'tenute {a}'); [x.close() for x in fermi]; dice('subito dopo risponde come prima', R.stato()['ok'])
        t1 = time.time()
        def goccia(s):
            try:
                for _ in range(100): s.sendall(b'X-a: 1\r\n'); time.sleep(0.2)
            except OSError: pass
            return time.time() - t1
        q = grezza(io, ch, b'GET /stato HTTP/1.1\r\n', meta=goccia); dice('chi manda una riga ogni tanto senza finire mai: chiuso', q < 8, f'{q:.1f} s')
        x = socket.create_connection(('127.0.0.1', porta), 3); x.sendall(b'GET /stato HTTP/1.1\r\n\r\n'); x.settimeout(5); q = b''
        try: q = x.recv(500)
        except OSError: pass
        dice('senza cifratura non si ottiene niente', b'HTTP' not in q and b'nome' not in q, repr(q[:20])); x.close()
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.settimeout(0.3)
        for b in (b'', b'x' * 1500, b'SCN-CERCA-1' + b'y' * 500, b'\xff' * 60): u.sendto(b, ('127.0.0.1', porta + 1))
        for _ in range(300): u.sendto(C.DOMANDA, ('127.0.0.1', porta + 1))
        n = 0
        try:
            while True: u.recvfrom(2048); n += 1
        except OSError: pass
        dice('300 domande di fila: risponde a poche, e continua a rispondere dopo', 0 < n <= 60, f'{n} risposte'); time.sleep(1.1); dice('la ricerca va ancora', len(cerca()) == 1)
        S('st', v={'dura': 2}); pid = R.chiedi('POST', '/passata', {'tipo': 'vetro', 'dpi': 75})['id']; aspetta(lambda: R.chiedi('GET', '/passata/' + pid)['stato'] == 'corso'); t1 = time.time(); S('ferma'); q = time.time() - t1
        dice('spenta durante una passata: porte chiuse subito', q < 1.5 and not aperta() and not cerca(), f'{q:.1f} s'); dice('... e quando la passata finisce non resta niente', aspetta(lambda: not S('dico')['passate'] and not S('dico')['tmp'], 6))
        x = errore(R.chiedi, 'GET', '/stato'); dice('a scanner spento la postazione lo dice', 'NonRaggiungibile' in x, x[:80]); n0 = S('dico')['thread']
        for _ in range(5): S('avvia'); S('ferma')
        dice('accesa e spenta cinque volte: niente resta indietro', aspetta(lambda: S('dico')['thread'] <= n0), f'{n0} -> {S("dico")["thread"]}'); S('st', v={'dura': 0.3}); S('avvia')

        print('\n5. il computer con lo scanner muore e torna')
        S('st', v={'dura': 3}); ris = []; t = threading.Thread(target=lambda: ris.append(errore(sc.scan, 75, 0, 0, 1, 1, os.path.join(d, 'm.png')))); t.start(); time.sleep(1.5); S.p.kill(); S.p.wait(); S2 = Processo(d, porta, py); S2('avvia'); t.join(60)
        dice('riavviato a meta\' passata: la postazione lo dice e non resta appesa', bool(ris) and 'ScannerNeedsUser' in ris[0] and not os.path.exists(os.path.join(d, 'm.png')), ris[0] if ris else 'appesa'); S = S2
        i = sc.scan(75, 0, 0, 1, 1, f); dice('dopo il riavvio e\' ancora abbinata e scansiona', C.misure(f) == (75, 75))
        with open(os.path.join(d, 'postazione.json')) as fh: sano = fh.read()
        for rotto in ('{"server": {"a": 1}, "postazioni": []}', '{"attivo"', '[]', '{"server":{"%s":{"chiave":"../..","id":1}}}' % sid):
            with open(os.path.join(d, 'postazione.json'), 'w') as fh: fh.write(rotto)
            if C.elenco() != [] or C.leggi()['attivo']: dice('file delle chiavi rotto: ' + rotto, False)
        with open(os.path.join(d, 'postazione.json'), 'w') as fh: fh.write(sano)
        dice('file delle chiavi rotto in quattro modi: si riparte senza errori', C.elenco() != [])

        print('\n6. dimenticare un PC')
        pid = S('dico')['pubblico']['postazioni'][0]['id']; S('togli', id=pid); x = errore(sc.scan, 75, 0, 0, 1, 1, f); dice('tolta dal computer con lo scanner: non entra piu\', e la postazione lo dice', 'pair it again' in x, x)
        sid = C.abbina(f'127.0.0.1:{porta}', S('codice')['r']); C.dimentica(sid); dice('dimenticata dalla postazione: sparisce da tutti e due', C.elenco() == [] and aspetta(lambda: S('dico')['pubblico']['postazioni'] == []))

        print('\n7. un computer abbinato ma cattivo, che risponde quello che vuole')
        cattivo(C, d, sc.__class__)
        x = S.righe(); dice('nessun errore imprevisto nel registro del computer con lo scanner', 'Traceback' not in x, x[-400:] if 'Traceback' in x else ''); S('esci'); S.p.wait(10)
    finally:
        try: S.p.kill()
        except OSError: pass
        shutil.rmtree(d, ignore_errors=True)
    print(f'\nSCANNER CONDIVISO: {len(OK)} prove riuscite, {len(NO)} no · {time.time() - t0:.0f} s · {ssl.OPENSSL_VERSION}, Python {sys.version.split()[0]}'); return 1 if NO else 0


def cattivo(C, d, Scanner):
    """un server vero solo a meta': ha la chiave giusta, ma le risposte le decide la prova"""
    import http.server
    chi = {}; k = b'\x07' * 32; sid, io = 'ab' * 8, 'cd' * 8

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def tutto(self):
            n = int(self.headers.get('Content-Length') or 0); self.rfile.read(n); r = chi['f'](self.command, self.path)
            if callable(r): r(self); return
            b = r if isinstance(r, bytes) else json.dumps(r).encode(); self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
        do_GET = do_POST = do_DELETE = tutto

    class T(http.server.ThreadingHTTPServer):
        daemon_threads = True
        def finish_request(self, req, a):
            ctx = C._contesto(True); C.metti_chiave(ctx, server=lambda i: k)
            with ctx.wrap_socket(req, server_side=True) as s: H(s, a, self)
        def handle_error(self, *a): pass
    t = T(('127.0.0.1', 0), H); threading.Thread(target=t.serve_forever, daemon=True).start()
    C.modifica(lambda c: c['server'].update({sid: {'nome': 'Cattivo', 'id': io, 'chiave': k.hex(), 'indirizzo': '127.0.0.1', 'porta': t.server_port}})); f = os.path.join(d, 'c.png')
    import condivisione; condivisione.cerca = lambda s=0: []       # qui non serve cercare

    def con(passata=None, img=None, stato=None, inizio=None):
        def r(m, v):
            if m == 'POST': return {'id': 'ef' * 8} if inizio is None else inizio
            if v == '/stato': return stato
            if v.count('/') == 3: return img
            return passata if passata is not None else {'stato': 'pronta', 'file': 1, 'info': {'dpi': 75}}
        chi['f'] = r
    def scansiona():
        righe = []
        if os.path.exists(f): os.remove(f)
        x = errore(Scanner(sid, log=righe.append).scan, 75, 0, 0, 1, 1, f); return x, righe, os.path.exists(f)
    def testa(n):
        def g(h): h.send_response(200); h.send_header('Content-Length', str(n)); h.end_headers(); h.wfile.write(png(75, 75))
        return g
    def senza(h): h.send_response(200); h.end_headers(); h.wfile.write(png(75, 75))
    con(img=png(75, 75)); x = scansiona(); dice('la finta risponde giusto: va', x[2] and 'nessun errore' in x[0], x[0][:90])
    casi = {'numero di passata con dentro un percorso': dict(inizio={'id': '../../x'}), 'passata senza numero': dict(inizio=[]), 'stato inventato': dict(passata={'stato': 'boh'}), 'risposta non JSON': dict(passata=b'<html>'), 'risposta di 3 MB': dict(passata=b'{"a":"' + b'x' * 3 * 2 ** 20 + b'"}'),
            'JSON annidato': dict(passata=b'[' * 200000), 'non un\'immagine': dict(img=b'MZ' + b'\0' * 5000), 'immagine di 60000 x 60000 punti': dict(img=png(4, 4)[:16] + struct.pack('>II', 60000, 60000) + png(4, 4)[24:]), 'lunghezza dichiarata enorme': dict(img=testa(10 ** 11)), 'immagine senza lunghezza': dict(img=senza),
            'immagine vuota': dict(img=b''), 'zero immagini': dict(passata={'stato': 'pronta', 'file': 0}, img=b'')}
    male = {}
    for n, c in casi.items():
        con(**c); x = scansiona()
        if 'ScannerNeedsUser' not in x[0] or x[2]: male[n] = x
    dice(f'{len(casi)} risposte sbagliate: nessuna usata, nessun file, sempre un messaggio', not male, str(male)[:600]); y = scansiona(); print('         esempio: ' + y[0][:170])
    con(passata={'stato': 'errore', 'codice': 'x\nSCANNER_NON_TROVATO', 'testo': 'riga uno\r\nSCANNER_OCCUPATO\x1b[31m \u202egnp.exe' + 'z' * 9000}); x = scansiona()[0]; dice('un messaggio d\'errore con dentro altre righe: una riga sola, corta, senza trucchi', '\n' not in x and '\x1b' not in x and '\u202e' not in x and len(x) < 340, x[:90])
    con(passata={'stato': 'pronta', 'file': 1, 'info': {'dpi': 'mille', 'bed': [1e9, -4], 'resolutions': ['a'] * 9 + [300], 'pages': ['/etc/passwd'], 'name': ['x'], 'bits': 1e99}}, img=png(75, 75)); i = Scanner(sid, log=lambda t: None).scan(75, 0, 0, 1, 1, f); dice('dati dello scanner senza senso: scartati', i == {'resolutions': [300], 'id': sid, 'backend': 'remoto'}, str(i))
    con(stato={'ok': 'si', 'name': '<b>x</b>\n' + 'n' * 500, 'bed': 'x', 'libero': 1}); s = C.Remoto(sid, ricorda=True).stato(); dice('stato senza senso: ripulito', s['ok'] is False and '\n' not in s['name'] and len(s['name']) <= 80, str(s)[:120])
    def goccia(h):
        h.send_response(200); h.send_header('Content-Length', '1000'); h.end_headers()
        for _ in range(100): h.wfile.write(b'x'); h.wfile.flush(); time.sleep(0.2)
    con(stato=goccia); t1 = time.time(); x = errore(C.Remoto(sid).stato, timeout=1); dice('risposta un byte alla volta: si smette di aspettare', 'NonRaggiungibile' in x and time.time() - t1 < 4, f'{time.time() - t1:.1f} s · {x[:70]}')
    con(img=testa(30000)); vero = time.sleep; C.time.sleep = lambda s: vero(min(s, 0.05)); x = scansiona(); C.time.sleep = vero; dice('immagine che si interrompe sempre: tre tentativi, poi lo dice, e nessun file a meta\'', 'does not answer' in x[0] and not x[2] and not os.path.exists(f + '.arriva'), x[0][:90]); t.shutdown(); t.server_close()


if __name__ == '__main__':
    if sys.argv[1:] == ['--server']: server(); sys.exit(0)
    sys.exit(main())
