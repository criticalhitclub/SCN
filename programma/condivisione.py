"""SCN - SCANNER CONDIVISO: uno scanner attaccato a UN computer, usato da piu' SCN della stessa rete.
Dalla proposta di TheTartalex (vedi CREDITS.txt), adattato.

Lo scanner resta col suo driver sul computer dov'e' collegato (il "server"): e' lui che fa la passata, con lo stesso
codice delle passate sue, e manda all'altro SCN (la "postazione") l'immagine finita. Sulla postazione e' uno scanner come
gli altri (backend 'remoto'): anteprima, ricerca delle foto, scontorno, retri e archivio restano tutti li'.

Non e' USB/IP (il cavo USB "allungato" via rete): quello vuole un driver nel kernel su Windows, sul Mac non ha un client e
serve una postazione per volta. Cosi' invece va su Windows, Mac e Linux, senza driver, e le postazioni fanno la fila.

SICUREZZA (stessa idea di LanUSB: si abbina una volta, poi solo chi e' abbinato passa):
  - spento finche' non lo si accende in SCANNER > share this scanner; accetta solo indirizzi della rete locale;
  - il server crea un codice di 12 caratteri, valido 10 minuti e per una postazione sola. La postazione lo scrive una volta
    e riceve una chiave sua, casuale, di 256 bit: da li' in poi si presenta con quella. Ogni postazione si toglie da sola;
  - tutto passa in TLS 1.2 con chiave condivisa (ECDHE-PSK, ChaCha20-Poly1305): cifrato, e ognuno dei due sa che l'altro ha
    la chiave. Niente certificati e niente librerie in piu'. Il modulo ssl la offre da Python 3.13; il pacchetto Windows ha
    il 3.12: li' le stesse funzioni si chiamano direttamente nella OpenSSL che Python ha gia' caricato (_psk_ctypes);
  - la porta della pagina di SCN (8765) resta chiusa dentro il computer: qui c'e' un altro server, con sette richieste in tutto;
  - nessuno dei due si fida dei valori dell'altro, nemmeno se abbinato: numeri, testi, misure delle immagini, lunghezze e tempi hanno un
    limite da tutte e due le parti; codici sbagliati, connessioni e passate in fila sono contati.

Il protocollo (porta TCP 8790, corpo JSON):
  POST   /abbina                 {nome}  -> {id, chiave, server, nome}       (solo col codice)
  GET    /stato                  -> lo scanner condiviso e se e' occupato
  POST   /passata                {tipo: vetro | fogli, dpi, x, y, w, h, colore, bit16, duplex, max} -> {id}
  GET    /passata/<id>           -> {stato: attesa | corso | pronta | errore, ...}
  GET    /passata/<id>/<n>       -> l'immagine n
  DELETE /passata/<id>           -> buttata via
  DELETE /postazione             -> questa postazione si toglie da se'
La ricerca dei server: domanda UDP in broadcast sulla porta 8791 (dice solo nome e porta: le chiavi non c'entrano)."""
import os, re, ssl, sys, json, time, socket, shutil, socketserver, hashlib, secrets, threading, http.client, ctypes, unicodedata
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
CFG_F = os.environ.get('SCN_CONDIVISIONE') or os.path.join(HERE, 'condivisione.json')     # chiavi: mai nel report ne' nei pacchetti
TMP = CFG_F + '.tmp.d'
PORTA = int(os.environ.get('SCN_CONDIVISIONE_PORTA') or 8790)
PORTA_CERCA = PORTA + 1
CIFRE = 'ECDHE-PSK-CHACHA20-POLY1305'
DOMANDA = b'SCN-CERCA-1'
ALFABETO = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'              # Crockford: senza I L O U, che si confondono
CODICE_S = 600                                             # secondi di vita del codice
ABBINA = 'abbina'
NO_PSK = 'This copy of SCN cannot share a scanner: use the ready-made package.'


class Rifiutato(RuntimeError):
    """il server non riconosce questa postazione (codice sbagliato o scaduto, o postazione tolta)"""


class NonRaggiungibile(ConnectionError):
    pass


class Strana(RuntimeError):
    """l'altro computer ha risposto qualcosa che SCN non scriverebbe: non si usa"""


class NonAccettata(RuntimeError):
    """l'altro computer ha capito e ha detto di no, col motivo (troppe passate in fila, area fuori dal vetro)"""


# ---- quello che arriva dall'altro computer: testi corti di una riga, numeri veri e sensati
MAX_PX = 2 ** 30                                           # il limite di OpenCV per un'immagine (un A4 a 3200 dpi)
MB = 2 ** 20
_ID = re.compile(r'[0-9a-f]{16}'); _CHIAVE = re.compile(r'[0-9a-f]{64}')


def testo(x, n=200):
    """una riga sola, senza caratteri di controllo ne' segni invisibili che ne rigirano il verso"""
    if not isinstance(x, (str, int, float)): return ''
    x = ''.join(' ' if unicodedata.category(c)[0] in 'CZ' else c for c in str(x)[:n * 4])
    return re.sub(' +', ' ', x).strip()[:n]


def _num(v, lo, hi):
    """un numero fra lo e hi, o None (anche per NaN, infinito, vero/falso, testi)"""
    if isinstance(v, bool) or not isinstance(v, (int, float)): return None
    return v if lo <= v <= hi else None


def _oggetto(b):
    try: d = json.loads(b)
    except RecursionError: raise ValueError('bad request') from None
    if not isinstance(d, dict): raise ValueError('bad request')
    return d


def _stacca(s):
    """chiude una connessione da un altro thread: chi la sta leggendo smette subito. Non con s.shutdown: su una connessione TLS toglierebbe
    la cifratura prima di chiudere, e l'altro thread leggerebbe in chiaro"""
    try: socket.socket.shutdown(s, socket.SHUT_RDWR)
    except (OSError, ValueError, TypeError): pass


# ---- chiave condivisa con Python 3.12: le stesse funzioni di OpenSSL che ssl usa dal 3.13
_CB_SERVER = ctypes.CFUNCTYPE(ctypes.c_uint, ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint)
_CB_CLIENT = ctypes.CFUNCTYPE(ctypes.c_uint, ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_char), ctypes.c_uint,
                              ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint)
_SSL = [None]


def _libssl():
    """la OpenSSL gia' caricata dal modulo ssl (mai un'altra), o None"""
    if _SSL[0] is None:
        _SSL[0] = False
        for n, nc in ((('libssl-3-x64.dll', 'libcrypto-3-x64.dll'), ('libssl-3.dll', 'libcrypto-3.dll')) if os.name == 'nt'
                      else (('libssl.so.3', 'libcrypto.so.3'),)):
            try:
                if os.name == 'nt':
                    gm = ctypes.WinDLL('kernel32').GetModuleHandleW; gm.argtypes = [ctypes.c_wchar_p]; gm.restype = ctypes.c_void_p
                    if not gm(n) or not gm(nc): continue
                    l, lc = ctypes.CDLL(n), ctypes.CDLL(nc)
                else: l, lc = (ctypes.CDLL(x, mode=os.RTLD_NOLOAD | os.RTLD_NOW) for x in (n, nc))
                lc.OpenSSL_version.argtypes = [ctypes.c_int]; lc.OpenSSL_version.restype = ctypes.c_char_p
                if lc.OpenSSL_version(0).decode() != ssl.OPENSSL_VERSION: continue       # ssl ne ha un'altra dentro di se'
                l.SSL_CTX_get_options.argtypes = [ctypes.c_void_p]; l.SSL_CTX_get_options.restype = ctypes.c_uint64
                l.SSL_CTX_set_psk_server_callback.argtypes = [ctypes.c_void_p, _CB_SERVER]; l.SSL_CTX_set_psk_server_callback.restype = None
                l.SSL_CTX_set_psk_client_callback.argtypes = [ctypes.c_void_p, _CB_CLIENT]; l.SSL_CTX_set_psk_client_callback.restype = None
                _SSL[0] = l; break
            except (OSError, AttributeError): continue
    return _SSL[0] or None


def _ctx_ptr(ctx):
    """l'SSL_CTX dentro un SSLContext: e' il primo campo dopo l'intestazione dell'oggetto. Solo su CPython 3.12, e solo se le
    opzioni lette da li' sono proprio quelle del contesto (se no non si tocca niente)"""
    if sys.implementation.name != 'cpython' or sys.version_info[:2] != (3, 12) or hasattr(sys, 'gettotalrefcount'): return None
    l = _libssl()
    if not l: return None
    p = ctypes.c_void_p.from_address(id(ctx) + object.__basicsize__).value
    if not p: return None
    for o in (ssl.OP_NO_TICKET, ssl.OP_CIPHER_SERVER_PREFERENCE):      # si cambia di qui e si guarda di la', due volte
        ctx.options ^= o
        if l.SSL_CTX_get_options(p) & 0xFFFFFFFF != int(ctx.options) & 0xFFFFFFFF: return None
    ctx.options |= ssl.OP_NO_TICKET
    return p


def _psk_ctypes(ctx, server=None, client=None):
    p = _ctx_ptr(ctx)
    if not p: raise RuntimeError(NO_PSK)
    if server:
        def cb(_s, ident, psk, massimo):
            try: k = server((ident or b'').decode('utf-8', 'replace'))
            except Exception: k = b''                      # mai un'eccezione dentro OpenSSL: 0 = sconosciuto
            if not k or len(k) > massimo: return 0
            ctypes.memmove(psk, k, len(k)); return len(k)
        f = _CB_SERVER(cb); _libssl().SSL_CTX_set_psk_server_callback(p, f)
    else:
        def cb(_s, _h, ident, mi, psk, massimo):
            try: i, k = client(None); i = i.encode() + b'\0'
            except Exception: return 0
            if len(i) > mi or len(k) > massimo: return 0
            ctypes.memmove(ident, i, len(i)); ctypes.memmove(psk, k, len(k)); return len(k)
        f = _CB_CLIENT(cb); _libssl().SSL_CTX_set_psk_client_callback(p, f)
    ctx._scn_cb = f                                        # deve vivere quanto il contesto


def metti_chiave(ctx, server=None, client=None):
    if getattr(ssl, 'HAS_PSK', False):
        if server: ctx.set_psk_server_callback(server, None)
        else: ctx.set_psk_client_callback(client)
    else: _psk_ctypes(ctx, server, client)


_DISP = [None]


def _prova_chiave(k):
    """una stretta di mano in memoria, senza rete: riesce solo con la chiave giusta (b'k' * 32)?"""
    a, b, s, c = ssl.MemoryBIO(), ssl.MemoryBIO(), _contesto(True), _contesto(False)
    metti_chiave(s, server=lambda i: b'k' * 32 if i == 'prova' else b''); metti_chiave(c, client=lambda _: ('prova', k))
    capi = {'s': s.wrap_bio(a, b, server_side=True), 'c': c.wrap_bio(b, a)}; fatti = set()
    try:
        for _ in range(6):
            for n, o in capi.items():
                try: o.do_handshake(); fatti.add(n)
                except ssl.SSLWantReadError: pass
    except ssl.SSLError: return False
    return len(fatti) == 2 and capi['c'].cipher()[0] == CIFRE


def disponibile():
    if getattr(ssl, 'HAS_PSK', False): return True
    if _DISP[0] is None:
        try: _DISP[0] = _prova_chiave(b'k' * 32) and not _prova_chiave(b'x' * 32)
        except Exception: _DISP[0] = False
    return _DISP[0]


def locale(ip):
    import escl
    return escl._local(ip)


def nome_pc():
    return testo(re.sub(r'\.(local|lan|home)$', '', socket.gethostname() or 'SCN', flags=re.I), 40) or 'SCN'


# ------------------------------------------------------------------ configurazione (chiavi) su disco
_LOCK = threading.RLock()


def _carica(severo=False):
    """il file, con dentro solo voci intere. severo: se c'e' ma adesso non si lascia leggere e' un errore (riscriverlo perderebbe le chiavi)"""
    for giro in range(8):
        try:
            with open(CFG_F, encoding='utf-8') as fh: c = json.load(fh)
            break
        except (FileNotFoundError, ValueError, RecursionError): c = {}; break
        except OSError:                                    # Windows: qualcuno lo sta sostituendo, o l'antivirus lo guarda
            if giro == 7:
                if severo: raise
                c = {}
            else: time.sleep(0.05)
    if not isinstance(c, dict): c = {}
    out = {'attivo': c.get('attivo') is True, 'postazioni': {}, 'server': {}}
    if _ID.fullmatch(str(c.get('id'))): out['id'] = c['id']
    ok = lambda k, v: _ID.fullmatch(k) and isinstance(v, dict) and _CHIAVE.fullmatch(str(v.get('chiave')))
    for k, v in (c.get('postazioni') if isinstance(c.get('postazioni'), dict) else {}).items():
        if ok(k, v): out['postazioni'][k] = {'nome': testo(v.get('nome'), 40), 'chiave': v['chiave'], 'da': testo(v.get('da'), 10), 'ip': testo(v.get('ip'), 45)}
    for k, v in (c.get('server') if isinstance(c.get('server'), dict) else {}).items():
        if ok(k, v) and _ID.fullmatch(str(v.get('id'))) and _num(v.get('porta'), 1, 65535):
            out['server'][k] = {'nome': testo(v.get('nome'), 40), 'id': v['id'], 'chiave': v['chiave'], 'indirizzo': testo(v.get('indirizzo'), 253), 'porta': int(v['porta'])}
            if v.get('scanner'): out['server'][k]['scanner'] = testo(v['scanner'], 80)
    return out


def leggi(): return _carica()


def scrivi(c):
    """file con le chiavi: leggibile solo da chi usa SCN, scritto accanto e poi messo al suo posto"""
    tmp = CFG_F + '.nuovo'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as fh: json.dump(c, fh, indent=1); fh.flush(); os.fsync(fh.fileno())
    for giro in range(20):
        try: os.replace(tmp, CFG_F); return
        except PermissionError:
            if os.name != 'nt' or giro == 19: raise
            time.sleep(0.1)


def modifica(f):
    with _LOCK:
        c = _carica(True); r = f(c); scrivi(c); return r


def server_id():
    c = leggi()
    if c.get('id'): return c['id']
    return modifica(lambda c: c.setdefault('id', secrets.token_hex(8)))


# ------------------------------------------------------------------ codice e TLS
def nuovo_codice():
    s = ''.join(secrets.choice(ALFABETO) for _ in range(12))
    return f'{s[:4]}-{s[4:8]}-{s[8:]}'


def pulisci_codice(t):
    s = re.sub(r'[^0-9A-Z]', '', str(t or '')[:100].upper())
    return s.replace('O', '0').replace('I', '1').replace('L', '1')


def _chiave_codice(codice):
    return hashlib.scrypt(pulisci_codice(codice).encode(), salt=b'scn-abbina-v1', n=2 ** 14, r=8, p=1, dklen=32)


def _contesto(server):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    if not server: c.check_hostname = False
    # senza certificati: chi risponde deve avere la chiave, o la connessione non si apre (l'unica cifra ammessa e' PSK)
    c.verify_mode = ssl.CERT_NONE
    c.minimum_version = c.maximum_version = ssl.TLSVersion.TLSv1_2
    c.set_ciphers(CIFRE)
    c.options |= ssl.OP_NO_TICKET | ssl.OP_NO_RENEGOTIATION | ssl.OP_NO_COMPRESSION       # ogni connessione ripassa dalla chiave, una volta sola
    return c


# ================================================================== SERVER: il computer con lo scanner
class Passata:
    def __init__(self, chi, nome, ric, srv=None):
        self.id = secrets.token_hex(8); self.chi = chi; self.nome = nome; self.ric = ric; self.srv = srv
        self.stato = 'attesa'; self.codice = ''; self.testo = ''; self.info = {}; self.file = []
        self.vista = self.nata = time.monotonic(); self.annullata = False
        self.dir = os.path.join(TMP, self.id)


def controlla(ric, bed=None):
    """la richiesta di una postazione, ripulita: solo i campi conosciuti, solo numeri sensati, mai fuori dal vetro (bed, se si sa) ne' piu' punti
    di quanti ne regge un'immagine"""
    if not isinstance(ric, dict): raise ValueError('bad request')
    tipo = ric.get('tipo')
    if tipo not in ('vetro', 'fogli'): raise ValueError('unknown kind of scan')

    def num(k, lo, hi, d=0.0):
        v = _num(ric.get(k, d), lo, hi)
        if v is None: raise ValueError(f'{k} out of range')
        return v
    out = {'tipo': tipo, 'dpi': int(num('dpi', 50, 12800)), 'colore': ric.get('colore', True) is True,
           'bit16': ric.get('bit16') is True, 'duplex': ric.get('duplex') is True, 'max': int(num('max', 0, 1000))}
    for k in ('x', 'y', 'w', 'h'): out[k] = float(num(k, 0, 60))
    if tipo == 'fogli':
        if out['dpi'] > 1200: raise ValueError('dpi out of range')
        return out
    W, H = _vetro(bed) or (60, 60)
    if out['w'] and out['h']:
        if out['x'] >= W or out['y'] >= H: raise ValueError('the area is outside the glass')
        out['w'] = min(out['w'], W - out['x']); out['h'] = min(out['h'], H - out['y'])
        if min(out['w'], out['h']) * out['dpi'] < 1: raise ValueError('the area is too small')
    else: out.update(x=0.0, y=0.0, w=0.0, h=0.0)           # tutto il vetro
    if _punti(out, bed) > MAX_PX: raise ValueError('the image would be too big: use a lower resolution or a smaller area')
    return out


def _vetro(bed):
    if isinstance(bed, (list, tuple)) and len(bed) == 2 and all(_num(v, 2, 40) for v in bed): return float(bed[0]), float(bed[1])


def _punti(ric, bed=None):
    """quanti punti ha, al massimo, l'immagine di quella passata (un foglio dell'alimentatore: fino a 12 x 40 pollici)"""
    if ric['tipo'] == 'fogli': a = 480
    elif ric['w'] and ric['h']: a = ric['w'] * ric['h']
    else: W, H = _vetro(bed) or (8.5, 11.7); a = W * H
    return a * ric['dpi'] ** 2


class _Linea:
    """una connessione aperta: entro 'fine' deve aver finito (o fatto progressi), se no si chiude"""
    def __init__(self, sock, ip, secondi): self.sock = sock; self.ip = ip; self.ancora(secondi)
    def ancora(self, secondi): self.fine = time.monotonic() + secondi


class Server:
    """info(): lo scanner di questo computer, com'e' adesso · libero(): si puo' cominciare una passata ·
    esegui(passata): la fa e torna quando ha finito (riempie info e file, o solleva Errore)"""
    MAX_ATTESA = 4                                         # passate in fila per postazione
    MAX_TENUTE = 8                                         # contando anche quelle finite e non ancora buttate
    MAX_FILA = 24                                          # in fila in tutto
    MAX_CONN, MAX_IP = 48, 12                              # connessioni aperte in tutto e da un computer solo
    MAX_POSTAZIONI = 64
    MAX_SBAGLI, MAX_SBAGLI_TUTTI = 5, 20                   # codici sbagliati da un computer (non si ascolta piu'), e da tutti (il codice si butta)
    T_STRETTA, T_RICHIESTA, T_PEZZO = 10, 30, 60           # secondi per la stretta di mano, per dire cosa si vuole, per ogni MB di immagine

    def __init__(self, info, libero, esegui, log=print, cambiato=lambda: None):
        self.info, self.libero, self.esegui, self.log, self.cambiato = info, libero, esegui, log, cambiato
        self.srv = self.udp = None; self.codice = None; self.scade = 0.0; self._kc = None
        self._ind = (0.0, []); self.passate = {}; self.lock = threading.RLock(); self.errore = ''
        self._qui = threading.local(); self._linee = {}; self._ll = threading.Lock(); self._acc = threading.RLock(); self._sbagli = {}

    # ---- acceso / spento
    def avvia(self):
        with self._acc: return self._avvia()

    def _avvia(self):
        if self.srv: return True
        self.errore = ''
        if not disponibile(): self.errore = NO_PSK; return False
        ctx = _contesto(True); metti_chiave(ctx, server=self._psk)
        fuori = self

        class H(_Richiesta):
            io = fuori

        class S(ThreadingHTTPServer):
            daemon_threads = True; allow_reuse_address = os.name != 'nt'; request_queue_size = 32

            def server_bind(self):                         # senza la ricerca del nome nel DNS di HTTPServer: senza internet dura 10 secondi
                socketserver.TCPServer.server_bind(self); self.server_name, self.server_port = 'SCN', PORTA

            def verify_request(self, req, addr): return locale(addr[0])

            def process_request(self, req, addr):
                with fuori._ll:
                    pieno = len(fuori._linee) >= fuori.MAX_CONN or sum(l.ip == addr[0] for l in fuori._linee.values()) >= fuori.MAX_IP
                    if not pieno: l = _Linea(req, addr[0], fuori.T_STRETTA); fuori._linee[id(l)] = l
                if pieno: self.shutdown_request(req); return
                try: threading.Thread(target=self._servi, args=(l, addr), daemon=True).start()
                except BaseException:
                    with fuori._ll: fuori._linee.pop(id(l), None)
                    raise

            def _servi(self, l, addr):
                req = l.sock; q = fuori._qui; q.chi = q.kc = None; q.ip = addr[0]; q.linea = l
                try:                                       # la stretta di mano TLS qui, nel suo thread: chi non la finisce non blocca gli altri
                    try:
                        req.settimeout(fuori.T_STRETTA); l.sock = req = ctx.wrap_socket(req, server_side=True, do_handshake_on_connect=False)
                        req.do_handshake(); req.settimeout(fuori.T_PEZZO); l.ancora(fuori.T_RICHIESTA)
                    except (OSError, ValueError) as e:
                        if q.chi == ABBINA and isinstance(e, ssl.SSLError) and not isinstance(e, (ssl.SSLEOFError, ssl.SSLZeroReturnError)): fuori._sbagliato(addr[0])
                        try:                               # il rifiuto deve arrivare: chiudendo di colpo Windows lo butta, e la postazione
                            socket.socket.shutdown(req, socket.SHUT_WR); req.settimeout(1); socket.socket.recv(req, 1)     # direbbe "non risponde" invece di "abbinala di nuovo"
                        except (OSError, ValueError): pass
                        try: req.close()
                        except OSError: pass
                        return
                    if fuori.srv is self: self.process_request_thread(req, addr)
                    else: self.shutdown_request(req)
                finally:
                    with fuori._ll: fuori._linee.pop(id(l), None)

            def handle_error(self, req, addr): pass        # connessione caduta: la postazione riprova da se'
        try:
            srv = S(('0.0.0.0', PORTA), H)
        except OSError as e:
            self.errore = f'port {PORTA} is not available ({e.strerror or e})'; self.log('condivisione: ' + self.errore); return False
        with self.lock: vive = {p.id for p in self.passate.values()}
        for n in (os.listdir(TMP) if os.path.isdir(TMP) else []):           # immagini rimaste da una volta interrotta
            if n not in vive: shutil.rmtree(os.path.join(TMP, n), ignore_errors=True)
        self.srv = srv; threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try: u.bind(('0.0.0.0', PORTA_CERCA)); u.settimeout(0.5)
            except OSError: u.close(); raise
            self.udp = u; threading.Thread(target=self._rispondi, args=(u,), daemon=True).start()
        except OSError as e:
            self.log(f'condivisione: ricerca automatica spenta ({e}); per indirizzo funziona')
        for f in (self._giro, self._guarda): threading.Thread(target=f, args=(srv,), daemon=True).start()
        self.log(f'condivisione: scanner condiviso sulla porta {PORTA}')
        return True

    def ferma(self):
        """porte chiuse e connessioni tagliate, subito. Una passata gia' cominciata lo scanner la finisce (interromperla lo blocca), poi si butta"""
        with self._acc:
            s, self.srv = self.srv, None; u, self.udp = self.udp, None
            with self.lock:
                self.codice = self._kc = None
                for p in self.passate.values(): p.annullata = True
            if u: u.close()
            if s:
                s.shutdown(); s.server_close()
                with self._ll: ll = list(self._linee.values())
                for l in ll: _stacca(l.sock)
                with self.lock: via = [p for p in self.passate.values() if p.stato != 'corso']
                for p in via: self._via(p)
                self.log('condivisione: spenta')

    def _guarda(self, mio):
        """le connessioni che non finiscono mai, e il codice scaduto"""
        while self.srv is mio:
            time.sleep(0.5); ora = time.monotonic()
            with self._ll: ll = [l for l in self._linee.values() if l.fine < ora]
            for l in ll: _stacca(l.sock)
            with self.lock:
                if self._kc and ora > self.scade: self.codice = self._kc = None

    # ---- chi entra
    def _psk(self, ident):
        """la chiave di chi si presenta; vuota = sconosciuto, la connessione non si apre"""
        ident = ident or ''; q = self._qui
        if ident == ABBINA:
            with self.lock:
                if not self._kc or time.monotonic() > self.scade or self._sbagli.get(q.ip, 0) >= self.MAX_SBAGLI: return b''
                q.chi = ABBINA; q.kc = self._kc; return self._kc
        p = leggi()['postazioni'].get(ident)
        if not p: return b''
        q.chi = ident
        return bytes.fromhex(p['chiave'])

    def _sbagliato(self, ip):
        """codice sbagliato: dopo cinque quel computer non si ascolta piu', dopo venti in tutto il codice si butta (se ne fa un altro)"""
        with self.lock:
            if not self._kc: return
            self._sbagli[ip] = n = self._sbagli.get(ip, 0) + 1; via = sum(self._sbagli.values()) >= self.MAX_SBAGLI_TUTTI
            if via: self.codice = self._kc = None
        self.log(f'condivisione: codice sbagliato da {ip} ({n})' + (': troppi tentativi, codice annullato' if via else ''))
        if via: self.cambiato()

    def crea_codice(self):
        c = nuovo_codice(); k = _chiave_codice(c)
        with self.lock: self._kc, self.codice, self.scade = k, c, time.monotonic() + CODICE_S; self._sbagli.clear()
        return c

    def abbina(self, nome, ip):
        with self.lock:
            if not self._kc or self._qui.kc is not self._kc: raise Rifiutato('code already used')       # usato, o ne e' stato fatto un altro intanto
            self._kc = self.codice = None                  # una postazione per codice
        nome = testo(nome, 40) or ip
        pid, chiave = secrets.token_hex(8), secrets.token_hex(32)

        def f(c):
            if len(c['postazioni']) >= self.MAX_POSTAZIONI: raise ValueError('too many paired computers: remove one first')
            c['postazioni'][pid] = {'nome': nome, 'chiave': chiave, 'da': time.strftime('%Y-%m-%d'), 'ip': ip}
        try: modifica(f)
        except OSError as e: self.log(f'condivisione: {e}'); raise ValueError('the other computer could not save the pairing') from None
        self.log(f'condivisione: abbinata la postazione {nome} ({ip})'); self.cambiato()
        return {'id': pid, 'chiave': chiave, 'server': server_id(), 'nome': nome_pc()}

    def togli(self, pid):
        n = modifica(lambda c: c['postazioni'].pop(pid, None))
        with self.lock:
            for p in self.passate.values():
                if p.chi == pid: p.annullata = True
        if n: self.log(f'condivisione: tolta la postazione {n["nome"]}')
        return bool(n)

    def pubblico(self):
        """per la finestra SCANNER: senza le chiavi"""
        import vicini
        c = leggi()
        with self.lock:
            s = self.scade - time.monotonic()
            if self.codice and s <= 0: self.codice = self._kc = None
            cod = self.codice
        return {'disponibile': disponibile(), 'attivo': c['attivo'], 'acceso': bool(self.srv), 'errore': self.errore or ('' if disponibile() else NO_PSK),
                'nome': nome_pc(), 'indirizzi': self._indirizzi(), 'porta': PORTA, 'lanusb': vicini.attivo(),
                'codice': cod, 'codice_s': max(0, int(s)) if cod else 0,
                'postazioni': [{'id': k, 'nome': v['nome'], 'da': v['da'], 'ip': v['ip']} for k, v in c['postazioni'].items()],
                'server': [{'id': k, 'nome': v['nome'], 'indirizzo': v['indirizzo'], 'scanner': v.get('scanner')} for k, v in c['server'].items()]}

    def _indirizzi(self):
        """solo a scanner condiviso, e al massimo una volta al minuto (il nome del computer puo' passare da un DNS lento)"""
        if not self.srv: return []
        if time.time() - self._ind[0] > 60: self._ind = (time.time(), [i for i in indirizzi() if not i.startswith('127.')])
        return self._ind[1]

    # ---- la fila
    def accoda(self, chi, ric):
        nome = (leggi()['postazioni'].get(chi) or {}).get('nome') or chi
        with self.lock:
            fila = [p for p in self.passate.values() if p.stato in ('attesa', 'corso')]
            if sum(p.chi == chi for p in fila) >= self.MAX_ATTESA or len(fila) >= self.MAX_FILA or sum(p.chi == chi for p in self.passate.values()) >= self.MAX_TENUTE:
                raise ValueError('too many scans waiting')
            p = Passata(chi, nome, ric, self.srv); self.passate[p.id] = p
        return p

    def in_uso(self):
        with self.lock: return next((p.nome for p in self.passate.values() if p.stato == 'corso'), '')

    def davanti(self, p):
        """perche' si aspetta, detto alla postazione"""
        chi = self.in_uso()
        return f'in use by {chi}' if chi else f'in use at {nome_pc()}'

    def _scaduta(self, p, ora):
        # postazione sparita (SCN chiuso, rete caduta): la sua attesa non tiene ferma la fila; un'immagine finita si tiene 5 minuti, mai piu' di un'ora
        if p.stato == 'attesa' and ora - p.vista > 20: p.annullata = True
        return p.stato != 'corso' and (p.annullata or ora - p.vista > 300 or p.stato != 'attesa' and ora - p.nata > 3600)

    def _via(self, p):
        with self.lock: self.passate.pop(p.id, None)
        shutil.rmtree(p.dir, ignore_errors=True)

    def _giro(self, mio):
        """una passata per volta, in ordine d'arrivo, e mai durante il lavoro di chi sta a questo computer"""
        while self.srv is mio:
            time.sleep(0.2)
            ora = time.monotonic()
            with self.lock:
                via = [p for p in self.passate.values() if p.srv is mio and self._scaduta(p, ora)]
                p = next((q for q in self.passate.values() if q.srv is mio and q.stato == 'attesa' and not q.annullata), None)
            for q in via: self._via(q)
            if p is None: continue
            try:
                if not self.libero(): continue
                with self.lock:
                    if p.annullata or p.id not in self.passate or self.srv is not mio: continue
                    p.stato = 'corso'
                os.makedirs(p.dir, exist_ok=True)
                if shutil.disk_usage(p.dir).free < _punti(p.ric, self._bed()) * (6 if p.ric['bit16'] else 3) + 300 * MB:
                    raise Errore('disco', 'the computer with the scanner is running out of disk space')
                self.log(f'condivisione: passata per {p.nome}: {p.ric}')
                self.esegui(p)
                p.file = [f for f in p.file or [] if os.path.isfile(f)]
                p.stato = 'pronta'
            except Errore as e:
                p.codice, p.testo, p.stato = e.codice, str(e), 'errore'
            except Exception as e:
                p.codice, p.testo, p.stato = 'errore', str(e) or type(e).__name__, 'errore'
            if p.stato == 'errore': self.log(f'condivisione: passata per {p.nome} non riuscita: {p.codice} {p.testo}')
            p.vista = p.nata = time.monotonic()
        with self.lock: via = [p for p in self.passate.values() if p.srv is mio]
        for p in via: self._via(p)                         # spenta: non resta niente sul disco

    def _bed(self):
        try: return (self.info() or {}).get('bed')
        except Exception: return None

    def _rispondi(self, u):
        n = 0; t0 = 0.0
        while self.udp is u:
            try: d, da = u.recvfrom(2048)
            except TimeoutError: continue
            except OSError:                                # Windows: "porta chiusa" di una risposta di prima, o un pacchetto troppo lungo
                if self.udp is not u: return
                time.sleep(0.05); continue
            if len(d) > 64 or not d.startswith(DOMANDA) or not locale(da[0]): continue
            ora = time.monotonic()
            if ora - t0 > 1: t0, n = ora, 0
            n += 1
            if n > 30: continue                            # piu' di 30 domande al secondo non e' chi cerca uno scanner
            try: u.sendto(json.dumps({'scn': 1, 'id': server_id(), 'nome': nome_pc(), 'porta': PORTA}).encode(), da)
            except OSError: pass


class Errore(RuntimeError):
    """una passata non riuscita, col motivo che serve alla postazione: occupato, non_trovato, utente, fermata, errore"""
    def __init__(self, codice, testo): super().__init__(testo); self.codice = codice


class _Richiesta(BaseHTTPRequestHandler):
    io = None
    server_version = 'SCN'; sys_version = ''

    def log_message(self, *a): pass

    def _json(self, code, d):
        b = json.dumps(d, default=float).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def _corpo(self):
        t = str(self.headers.get('Content-Length') or '0')
        if not re.fullmatch(r'[0-9]{1,5}', t) or int(t) > 16384: raise ValueError('bad length')
        b = self.rfile.read(int(t))
        if len(b) != int(t): raise ValueError('bad length')
        return _oggetto(b or b'{}')

    def _mia(self, pid):
        """la passata, solo se e' di chi la chiede"""
        p = self.io.passate.get(pid)
        if p is None or p.chi != self.io._qui.chi or p.annullata: return None
        p.vista = time.monotonic(); return p

    def _manda(self, p, f):
        io = self.io; l = io._qui.linea
        with open(f, 'rb') as fh:
            n = os.fstat(fh.fileno()).st_size
            self.send_response(200); self.send_header('Content-Type', 'application/octet-stream')
            self.send_header('Content-Length', str(n)); self.end_headers()
            while True:
                b = fh.read(MB)
                if not b or p.annullata: break
                l.ancora(io.T_PEZZO); self.wfile.write(b); p.vista = time.monotonic()

    def _fai(self, metodo):
        io, chi, v = self.io, self.io._qui.chi, self.path[:200].strip('/').split('/')
        try:
            if chi is None: return self._json(403, {'error': 'forbidden'})
            if chi == ABBINA:                              # col codice si puo' solo abbinarsi
                if metodo == 'POST' and v == ['abbina']:
                    return self._json(200, io.abbina(self._corpo().get('nome'), self.client_address[0]))
                return self._json(403, {'error': 'forbidden'})
            if chi not in leggi()['postazioni']: return self._json(403, {'error': 'forbidden'})       # tolta mentre era collegata
            if metodo == 'GET' and v == ['stato']:
                return self._json(200, dict(io.info(), server=server_id(), nome=nome_pc(), libero=bool(io.libero()), in_uso=io.in_uso()))
            if metodo == 'POST' and v == ['passata']:
                return self._json(200, {'id': io.accoda(chi, controlla(self._corpo(), io._bed())).id})
            if metodo == 'DELETE' and v == ['postazione']:
                io.togli(chi); io.cambiato(); return self._json(200, {'ok': True})
            if v[0] == 'passata' and len(v) in (2, 3):
                p = self._mia(v[1])
                if p is None: return self._json(404, {'error': 'the scan was stopped on the computer with the scanner'})
                if metodo == 'DELETE' and len(v) == 2:
                    p.annullata = True; return self._json(200, {'ok': True})
                if metodo == 'GET' and len(v) == 2:
                    return self._json(200, {'stato': p.stato, 'codice': p.codice, 'info': p.info, 'file': len(p.file),
                                            'testo': p.testo or (io.davanti(p) if p.stato == 'attesa' else '')})
                if metodo == 'GET' and p.stato == 'pronta' and re.fullmatch('[0-9]{1,4}', v[2]) and int(v[2]) < len(p.file):
                    return self._manda(p, p.file[int(v[2])])
            self._json(404, {'error': 'not found'})
        except (ValueError, TypeError, OverflowError, AttributeError) as e:
            self._json(400, {'error': str(e)[:200]})
        except Rifiutato as e:
            self._json(403, {'error': str(e)})

    def do_GET(self): self._fai('GET')
    def do_POST(self): self._fai('POST')
    def do_DELETE(self): self._fai('DELETE')


# ================================================================== POSTAZIONE: chi usa lo scanner di un altro
def indirizzi():
    """gli indirizzi IPv4 di questo computer nella rete"""
    out = []

    def nome():                                            # su Mac e Linux puo' chiedere a un DNS che non risponde: al massimo 1 secondo
        try: out.extend(socket.gethostbyname_ex(socket.gethostname())[2])
        except OSError: pass
    t = threading.Thread(target=nome, daemon=True); t.start(); t.join(1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 9)); out.insert(0, s.getsockname()[0])     # non manda niente: chiede solo da che parte si esce
    except OSError: pass
    finally: s.close()
    return [i for i in dict.fromkeys(list(out)) if locale(i)] or ['127.0.0.1']


def cerca(secondi=1.5):
    """gli SCN della rete che condividono lo scanner -> [{'id', 'nome', 'indirizzo', 'porta'}]"""
    import select
    socks, trovati = [], {}
    for ip in dict.fromkeys(indirizzi() + ['127.0.0.1']):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.bind((ip, 0)); s.setblocking(False); socks.append(s)
        except OSError: continue
        for a in (['127.0.0.1'] if ip.startswith('127.') else ['255.255.255.255', ip.rsplit('.', 1)[0] + '.255']):
            try: s.sendto(DOMANDA, (a, PORTA_CERCA))
            except OSError: pass
    fine = time.time() + secondi
    while socks and time.time() < fine and len(trovati) < 64:
        for s in select.select(socks, [], [], max(0, fine - time.time()))[0]:
            try:
                d, da = s.recvfrom(2048); r = _oggetto(d[:1024])
                if r.get('scn') == 1 and locale(da[0]) and _ID.fullmatch(str(r.get('id'))) and _num(r.get('porta'), 1, 65535):
                    v = {'id': r['id'], 'nome': testo(r.get('nome'), 40) or da[0], 'indirizzo': da[0], 'porta': int(r['porta'])}
                    if v['id'] not in trovati or trovati[v['id']]['indirizzo'].startswith('127.'): trovati[v['id']] = v
            except (OSError, ValueError): pass             # chiunque puo' rispondere: chi ha davvero la chiave si vede dopo, in TLS
    for s in socks: s.close()
    return list(trovati.values())


class _Scadenza:
    """una connessione che gocciola (un byte ogni tanto) non fa mai scattare il timeout del socket: questa la chiude lo stesso"""
    def __init__(self, sock, secondi): self.sock = sock; self.passata = False; self.fine = time.monotonic() + secondi; self._parti(secondi)

    def _parti(self, s): self.t = threading.Timer(max(0.1, s), self._scatta); self.t.daemon = True; self.t.start()

    def _scatta(self):
        s = self.fine - time.monotonic()
        if s > 0.05: self._parti(s); return                # intanto e' stata spostata piu' in la'
        self.passata = True; _stacca(self.sock)

    def basta(self): self.t.cancel()


def _tutta(r, massimo):
    n = str(r.headers.get('Content-Length') or ''); b = r.read(massimo + 1)
    if len(b) > massimo: raise Strana('the answer is too long')
    if n.isdecimal() and len(n) < 10 and len(b) < int(n): raise NonRaggiungibile('answer interrupted')
    return b


def _scarica(r, su, massimo, sc):
    """l'immagine nel file 'su', che compare solo se e' arrivata intera"""
    t = str(r.headers.get('Content-Length') or '')
    if not re.fullmatch(r'[0-9]{1,12}', t) or not 0 < int(t) <= massimo: raise Strana(f'an image of {testo(t, 20) or "?"} bytes was not expected')
    attesi, n, tmp = int(t), 0, su + '.arriva'
    if shutil.disk_usage(os.path.dirname(os.path.abspath(su))).free < attesi + 200 * MB: raise Strana('not enough free disk space for the image')
    try:
        with open(tmp, 'wb') as fh:
            while n < attesi:
                b = r.read1(min(MB, attesi - n))
                if not b: break
                fh.write(b); n += len(b)
                sc.fine = max(sc.fine, sc.nata + 60 + n / 20000)       # almeno 20 kB al secondo, di media
        if n != attesi or sc.passata: raise NonRaggiungibile(f'image interrupted: {n} of {attesi} bytes')
        os.replace(tmp, su)
    finally:
        try: os.remove(tmp)
        except OSError: pass
    return su


def _chiedi(indirizzo, porta, ident, chiave, metodo, via, corpo=None, timeout=15, su=None, massimo=0):
    """una richiesta -> dict (o, con su=percorso e massimo=byte, il file scritto li')"""
    if not disponibile(): raise RuntimeError(NO_PSK)
    ctx = _contesto(False); metti_chiave(ctx, client=lambda _: (ident, chiave))
    c = http.client.HTTPSConnection(indirizzo, porta, timeout=min(timeout, 5), context=ctx)      # 5 s per rispondere al primo contatto
    sc = None
    try:
        try:
            c.connect(); c.sock.settimeout(timeout)
        except ssl.SSLError as e:
            raise Rifiutato(str(e))
        except (OSError, UnicodeError) as e:
            raise NonRaggiungibile(f'{indirizzo}:{porta} ({e})')
        sc = _Scadenza(c.sock, timeout * 2); sc.nata = time.monotonic()
        try:
            c.request(metodo, via, None if corpo is None else json.dumps(corpo).encode(), {'Content-Type': 'application/json'})
            r = c.getresponse()
            if r.status == 200 and su: return _scarica(r, su, massimo, sc)
            try: d = _oggetto(_tutta(r, MB) or b'{}')
            except ValueError:
                if sc.passata: raise NonRaggiungibile(f'{indirizzo}:{porta} (no answer in time)') from None
                raise Strana('the answer is not valid') from None
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise e if isinstance(e, NonRaggiungibile) else NonRaggiungibile(f'{indirizzo}:{porta} ({e or type(e).__name__})')
        if r.status == 403: raise Rifiutato(testo(d.get('error')) or 'forbidden')
        if r.status != 200: raise NonAccettata(testo(d.get('error')) or f'HTTP {r.status}')
        return d
    finally:
        if sc: sc.basta()
        c.close()


def _saluta(s):
    """detto in sottofondo all'altro computer: questa postazione non serve piu'. Se e' spento la si toglie da li' a mano"""
    def via():
        try: _chiedi(s['indirizzo'], s['porta'], s['id'], bytes.fromhex(s['chiave']), 'DELETE', '/postazione', timeout=4)
        except Exception: pass
    threading.Thread(target=via, daemon=True).start()


def abbina(indirizzo, codice):
    """il codice letto sull'altro computer, una volta sola -> id del server"""
    if len(pulisci_codice(codice)) != 12: raise ValueError('the code has 12 letters and numbers')
    t = re.sub(r'^\w+://', '', str(indirizzo or '').strip()[:300]).split('/')[0]
    host, _, porta = t.partition(':')
    if not re.fullmatch(r'[A-Za-z0-9._-]{1,253}', host) or not locale(host): raise ValueError('type the address of a computer in your own network')
    porta = int(porta) if re.fullmatch(r'[0-9]{1,5}', porta) and 0 < int(porta) < 65536 else PORTA
    r = _chiedi(host, porta, ABBINA, _chiave_codice(codice), 'POST', '/abbina', {'nome': nome_pc()})
    sid = r.get('server')
    if not (_ID.fullmatch(str(sid)) and _ID.fullmatch(str(r.get('id'))) and _CHIAVE.fullmatch(str(r.get('chiave')))): raise Strana('the other computer gave an answer that is not valid')
    nuovo = {'nome': testo(r.get('nome'), 40) or host, 'id': r['id'], 'chiave': r['chiave'], 'indirizzo': host, 'porta': porta}
    if sid == server_id(): _saluta(nuovo); raise ValueError('this is the address of this same computer')
    vecchio = leggi()['server'].get(sid)
    modifica(lambda c: c['server'].update({sid: nuovo}))
    if vecchio: _saluta(dict(vecchio, indirizzo=host, porta=porta))         # abbinata di nuovo: la' non resta due volte
    return sid


def dimentica(sid):
    s = modifica(lambda c: c['server'].pop(sid, None))
    if s: _saluta(s)
    return bool(s)


class Remoto:
    """il server abbinato, ritrovato in rete anche se ha cambiato indirizzo"""
    def __init__(self, sid, ricorda=False):
        self.sid = sid; self.ricorda = ricorda
        self.s = leggi()['server'].get(sid)
        if not self.s: raise Rifiutato('this shared scanner was removed')

    def chiedi(self, metodo, via, corpo=None, timeout=15, su=None, cercalo=True, massimo=0):
        s = self.s
        try:
            return _chiedi(s['indirizzo'], s['porta'], s['id'], bytes.fromhex(s['chiave']), metodo, via, corpo, timeout, su, massimo)
        except (NonRaggiungibile, Rifiutato):              # Rifiutato: a quell'indirizzo ora puo' esserci un altro SCN
            v = next((v for v in cerca() if v['id'] == self.sid), None) if cercalo else None
            if not v or (v['indirizzo'], v['porta']) == (s['indirizzo'], s['porta']): raise
            r = _chiedi(v['indirizzo'], v['porta'], s['id'], bytes.fromhex(s['chiave']), metodo, via, corpo, timeout, su, massimo)
            s.update(indirizzo=v['indirizzo'], porta=v['porta'])
            if self.ricorda: modifica(lambda c: c['server'].get(self.sid, {}).update(indirizzo=v['indirizzo'], porta=v['porta']))
            return r

    def stato(self, timeout=4, cercalo=True):
        r = self.chiedi('GET', '/stato', timeout=timeout, cercalo=cercalo)
        r = dict(_info(r), ok=r.get('ok') is True, libero=r.get('libero') is True, fogli=r.get('fogli') is True, in_uso=testo(r.get('in_uso'), 40), scn=testo(r.get('scn'), 20))
        if self.ricorda and r.get('name') and r['name'] != self.s.get('scanner'):
            self.s['scanner'] = r['name']
            modifica(lambda c: c['server'].get(self.sid, {}).update(scanner=r['name']))
        return r


def nome_remoto(sid):
    s = leggi()['server'].get(sid) or {}
    return f'{s.get("scanner") or "scanner"} · on {s.get("nome") or "?"}'


def elenco():
    """gli scanner condivisi gia' abbinati, per la finestra SCANNER (anche spenti: si vedono lo stesso)"""
    return [{'backend': 'remoto', 'id': sid, 'name': nome_remoto(sid)} for sid in leggi()['server']]


def _info(d):
    """i dati dello scanner che SCN usa (misure, risoluzioni, nome), solo se hanno senso"""
    d = d if isinstance(d, dict) else {}; out = {}
    for k, lo, hi in (('dpi', 25, 12800), ('bits', 8, 16), ('res_max', 50, 25600), ('ottica', 50, 25600)):
        if _num(d.get(k), lo, hi): out[k] = d[k]
    if _vetro(d.get('bed')): out['bed'] = list(_vetro(d['bed']))
    if isinstance(d.get('resolutions'), list):
        rr = [x for x in d['resolutions'][:60] if _num(x, 25, 25600)]
        if rr: out['resolutions'] = rr
    if testo(d.get('name'), 80): out['name'] = testo(d['name'], 80)
    if isinstance(d.get('duplex'), bool): out['duplex'] = d['duplex']
    for k in ('interrotto', 'dubbio'):                          # (5.33) l'alimentatore dell'altro computer si e' fermato: si deve sapere anche qui
        if testo(d.get(k), 300): out[k] = testo(d[k], 300)
    return out


def misure(path):
    """larghezza e altezza scritte all'inizio di un'immagine (PNG, BMP, JPEG: quello che danno gli scanner), senza aprirla. (0, 0): altro"""
    with open(path, 'rb') as fh:
        b = fh.read(32); n = int.from_bytes
        if b[:8] == b'\x89PNG\r\n\x1a\n' and b[12:16] == b'IHDR': return n(b[16:20], 'big'), n(b[20:24], 'big')
        if b[:2] == b'BM' and n(b[14:18], 'little') >= 40: return n(b[18:22], 'little', signed=True), abs(n(b[22:26], 'little', signed=True))
        if b[:3] == b'\xff\xd8\xff':
            fh.seek(2)
            for _ in range(500):
                m = fh.read(4)
                if len(m) < 4 or m[0] != 0xff: break
                if 0xc0 <= m[1] <= 0xcf and m[1] not in (0xc4, 0xc8, 0xcc): x = fh.read(5); return n(x[3:5], 'big'), n(x[1:3], 'big')
                fh.seek(max(2, n(m[2:4], 'big')) - 2, 1)
    return 0, 0


class ScannerRemoto:
    """Stessa interfaccia degli altri scanner (scan, scan_feeder): gira in scan_proc.py, come tutti."""
    backend = 'remoto'
    ATTESA, CORSO = 1800, 7200                             # quanto si resta in fila, e quanto puo' durare una passata, prima di arrendersi

    def __init__(self, sid, log=print):
        self.id = sid; self.log = log; self.r = Remoto(sid, ricorda=True)

    def _con(self, f):
        """f(), con gli errori detti a chi scansiona: qui riavviare servizi o cambiare driver non serve"""
        from scanners import ScannerNeedsUser
        n = self.r.s['nome']
        try: return f()
        except Rifiutato: raise ScannerNeedsUser('abbina', f'{n} does not accept this computer any more: pair it again in SCANNER, shared scanner.')
        except Strana as e:
            self.log(str(e)); raise ScannerNeedsUser('risposta', f'The shared scanner on {n} sent something SCN cannot use ({e}): the same version of SCN on both computers may solve it.')
        except NonAccettata as e: raise ScannerNeedsUser('rifiutata', f'{n}: {e}')
        except NonRaggiungibile as e:
            self.log(str(e))
            raise ScannerNeedsUser('spento', f'The shared scanner on {n} does not answer: check that the computer is on, SCN is open there and sharing is on.')

    def _segui(self, ric):
        from scanners import ScannerBusy, ScannerMissing, ScannerNeedsUser
        pid = self.r.chiedi('POST', '/passata', ric).get('id'); t0 = time.monotonic(); detto = ''; cade = 0
        if not _ID.fullmatch(str(pid)): raise Strana('no scan number')
        while True:
            try:
                s = self.r.chiedi('GET', f'/passata/{pid}', timeout=10); cade = 0
            except NonRaggiungibile:                       # un attimo di Wi-Fi: la passata intanto va avanti
                cade += 1
                if cade > 8: raise
                time.sleep(2); continue
            stato, dice = s.get('stato'), testo(s.get('testo'), 300)
            if stato == 'pronta': return pid, dict(info=_info(s.get('info')), file=int(_num(s.get('file'), 0, 1000) or 0))
            if stato == 'errore':
                cod = s.get('codice') if re.fullmatch('[a-z_]{1,20}', str(s.get('codice'))) else 'errore'
                if cod == 'occupato': raise ScannerBusy(dice)
                if cod == 'non_trovato': raise ScannerMissing(dice)
                raise ScannerNeedsUser(cod, dice or 'the scan did not work on the other computer')
            if stato not in ('attesa', 'corso'): raise Strana('unknown state')
            dico = f'Shared scanner on {self.r.s["nome"]}: ' + (dice + ', waiting for your turn…' if stato == 'attesa' else 'scanning…')
            if dico != detto: detto = dico; self.log('SCN-STATO ' + dico)
            passati = time.monotonic() - t0
            if passati > (self.ATTESA if stato == 'attesa' else self.CORSO): self._butta(pid); raise ScannerBusy(dice or 'it is taking too long')
            time.sleep(0.4 if passati < 20 else 1.0)

    def _prendi(self, pid, n, path, ric, info):
        """l'immagine n, solo se e' un'immagine e non e' piu' grande di quello che si e' chiesto (uno scanner puo' passare piu' fine del richiesto)"""
        px = _punti(dict(ric, dpi=min(info.get('dpi') or ric['dpi'], max(1200, ric['dpi'] * 2))), info.get('bed') or (12.5, 18))
        px = int(min(MAX_PX, max(px * 1.2, 4e6)))
        for giro in range(3):
            try: self.r.chiedi('GET', f'/passata/{pid}/{n}', timeout=60, su=path, massimo=px * 6 + MB); break
            except NonRaggiungibile:
                if giro == 2: raise
                time.sleep(2)
        w, h = misure(path)
        if not (0 < w <= 2 ** 20 and 0 < h <= 2 ** 20 and w * h <= px):
            os.remove(path); raise Strana(f'an image of {w} x {h} pixels was not expected' if w or h else 'not an image')
        return path

    def _butta(self, pid):
        try: self.r.chiedi('DELETE', f'/passata/{pid}', timeout=5, cercalo=False)
        except Exception: pass                             # la toglie da solo dopo 5 minuti

    def scan(self, dpi, x_in, y_in, w_in, h_in, path, color=True):
        ric = {'tipo': 'vetro', 'dpi': dpi, 'x': max(0, x_in), 'y': max(0, y_in), 'w': max(0, w_in), 'h': max(0, h_in),
               'colore': bool(color), 'bit16': os.environ.get('SCN_BITS16') == '1'}

        def f():
            pid, s = self._segui(ric)
            try: self._prendi(pid, 0, path, ric, s['info'])
            finally: self._butta(pid)
            return dict(s['info'], id=self.id, backend='remoto')
        return self._con(f)

    def scan_feeder(self, dpi, out_prefix, color=True, duplex=False, max_pages=None):
        ric = {'tipo': 'fogli', 'dpi': dpi, 'colore': bool(color), 'duplex': bool(duplex), 'max': max_pages or 0}

        def f():
            pid, s = self._segui(ric)
            try: pages = [self._prendi(pid, n, f'{out_prefix}_{n + 1:03d}.png', ric, s['info']) for n in range(s['file'])]
            finally: self._butta(pid)
            return dict(s['info'], pages=pages, id=self.id, backend='remoto')
        return self._con(f)
