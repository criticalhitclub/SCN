"""SCN - prova (5.34): una connessione chiusa dall'altra parte non scrive un traceback in avvio.log; ogni altro errore si'.
    python strumenti/prova_connessioni.py
In fondo, gli scanner di rete (eSCL) strani: uno finto per ogni stranezza nota in pubblico, e uno normale che deve ricevere le richieste di
sempre (con --con escl.py si provano le stesse cose con un altro escl.py, per confronto).
Le connessioni si interrompono davvero (RST) contro il server di SCN, acceso su una porta libera in una copia della cartella."""
import os, sys, io, shutil, tempfile, socket, struct, threading, time, contextlib, urllib.request
from dove import PROG as ROOT; sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix='scn_connessioni_'); APP = os.path.join(TMP, 'scn')
shutil.copytree(ROOT, APP, ignore=shutil.ignore_patterns('.git', 'SCANS', 'SCANSIONI', '_*', 'python*', 'docs')); sys.path.insert(0, APP); os.chdir(APP)
ALTRO = sys.argv[sys.argv.index('--con') + 1] if '--con' in sys.argv else None
if ALTRO: shutil.copy(ALTRO, os.path.join(APP, 'escl.py'))
import server
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


class H(server.Handler):
    guasto = None
    def do_GET(self): H.guasto() if H.guasto else super().do_GET()
S = server.Servitore(('127.0.0.1', 0), H); S.daemon_threads = True; P = S.server_address[1]; threading.Thread(target=S.serve_forever, daemon=True).start()
def scritto(f):
    b = io.StringIO()
    with contextlib.redirect_stderr(b): f(); time.sleep(.6)
    return b.getvalue()
def tronca(dati, attesa=.15):
    s = socket.create_connection(('127.0.0.1', P)); s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0)); s.sendall(dati); time.sleep(attesa); s.close()
TESTA = f'Host: 127.0.0.1:{P}\r\n'.encode()
def chiedi():
    with contextlib.suppress(Exception): urllib.request.urlopen(f'http://127.0.0.1:{P}/api/ping', timeout=3).read()
def esterna():
    """una connessione verso fuori che cade dentro un comando di SCN"""
    with socket.create_server(('127.0.0.1', 0)) as l:
        def giu(): c = l.accept()[0]; c.recv(100); c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0)); c.close()
        threading.Thread(target=giu, daemon=True).start(); import http.client
        k = http.client.HTTPConnection('127.0.0.1', l.getsockname()[1], timeout=3); k.request('GET', '/'); k.getresponse()
def rotto(): raise ValueError('guasto vero')


for nome, d in (('prima di chiedere', b''), ('a meta\' della prima riga', b'GET /api/pi'), ('a meta\' dei dati di un comando', b'POST /api/settings HTTP/1.1\r\n' + TESTA + b'Content-Length: 500\r\n\r\n{"a"')):
    t = scritto(lambda: tronca(d)); ok(f'connessione interrotta {nome}: niente', t == '', t[-120:])
t = scritto(lambda: tronca(b'GET / HTTP/1.1\r\n' + TESTA + b'\r\n', 0)); ok('interrotta durante la risposta: niente', t == '', t[-120:])
H.guasto = staticmethod(rotto); t = scritto(chiedi); ok('un errore vero si scrive come prima', 'Traceback' in t and 'guasto vero' in t)
H.guasto = staticmethod(esterna); t = scritto(chiedi); ok('una connessione verso fuori caduta dentro un comando si scrive', 'Traceback' in t and ('Reset' in t or 'RemoteDisconnected' in t), t.strip().splitlines()[-2] if t else '')
H.guasto = None; ok('il server risponde ancora', urllib.request.urlopen(f'http://127.0.0.1:{P}/api/ping', timeout=5).status == 200)

# ------------------------------------------------------------------ gli scanner eSCL strani
import http.server, re, cv2, numpy as np, escl, scanners
NSX = 'xmlns:scan="%s" xmlns:pwg="%s"' % (escl.NS['scan'], escl.NS['pwg'])
def capacita(ns=NSX, minimo=16, alim='Simplex', s='scan:', p='pwg:'):
    ic = lambda n, src: (f'<{s}{n}><{s}MinWidth>{minimo}</{s}MinWidth><{s}MaxWidth>2550</{s}MaxWidth><{s}MinHeight>{minimo}</{s}MinHeight><{s}MaxHeight>3510</{s}MaxHeight><{s}SettingProfiles><{s}SettingProfile>'
                         f'<{s}ColorModes><{s}ColorMode>RGB24</{s}ColorMode><{s}ColorMode>Grayscale8</{s}ColorMode></{s}ColorModes><{s}DocumentFormats><{p}DocumentFormat>image/jpeg</{p}DocumentFormat></{s}DocumentFormats>'
                         f'<{s}SupportedResolutions><{s}DiscreteResolutions>' + ''.join(f'<{s}DiscreteResolution><{s}XResolution>{r}</{s}XResolution><{s}YResolution>{r}</{s}YResolution></{s}DiscreteResolution>' for r in (75, 150, 300))
                         + f'</{s}DiscreteResolutions></{s}SupportedResolutions></{s}SettingProfile></{s}SettingProfiles></{s}{n}>')
    return f'<{s}ScannerCapabilities {ns}><{p}Version>2.6</{p}Version><{p}MakeAndModel>Finto</{p}MakeAndModel><{s}Platen>{ic("PlatenInputCaps", 0)}</{s}Platen><{s}Adf>{ic(f"Adf{alim}InputCaps", 1)}</{s}Adf></{s}ScannerCapabilities>'.encode()


class Strano(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def di(self, code, corpo=b'', tipo='text/xml', **h):
        self.send_response(code); self.send_header('Content-Type', tipo); self.send_header('Content-Length', str(len(corpo)))
        for k, v in h.items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(corpo)
    def do_GET(self):
        T, q = self.server, self.path; T.visto.append(('GET', q))
        if T.chi == 'manda altrove' and not q.startswith('/nuovo'): return self.di(302, Location=f'http://127.0.0.1:{T.server_address[1]}/nuovo{q[5:]}')
        if q.endswith('ScannerCapabilities'):
            if T.chi == 'si sveglia' and len(T.visto) < 3: return self.di(503)
            c = capacita(minimo=600) if T.chi == 'zona minima' else capacita('xmlns="http://altri/spazi"', s='', p='') if T.chi == 'altri spazi dei nomi' else capacita(alim='Duplex') if T.chi == 'solo fronte/retro' else capacita()
            return self.di(200, b'\r\n \x00' + c if T.chi == 'XML sporco' else c)
        if q.endswith('ScannerStatus'):
            st = 'Processing' if T.chi == '404 non ancora' else 'Idle'
            return self.di(200, (f'<ScannerStatus><State>{st}</State></ScannerStatus>' if T.chi == 'altri spazi dei nomi' else f'<scan:ScannerStatus {NSX}><pwg:State>{st}</pwg:State><scan:AdfState>ScannerAdfLoaded</scan:AdfState></scan:ScannerStatus>').encode())
        if not q.endswith('NextDocument') or T.lavoro is None: return self.di(404)
        T.volte += 1
        if T.foglio >= T.fogli: return self.di(410 if T.chi == '410 a fine fogli' else 404)
        if T.chi == '404 non ancora' and T.volte < 3: return self.di(404)
        self.pagina()
    def pagina(self):
        T = self.server; T.foglio += 1; x, y, w, h, dpi = T.lavoro
        if T.chi == 'zona minima': w, h = max(w, 600), max(h, 600)
        W, H = round(w * dpi / 300), round(h * dpi / 300); im = np.zeros((H, W, 3), np.uint8)
        im[..., 2] = ((x / 300 + np.arange(W) / dpi) * 20).clip(0, 255); im[..., 1] = ((y / 300 + np.arange(H) / dpi) * 20).clip(0, 255)[:, None]
        j = cv2.imencode('.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 98])[1].tobytes()
        if T.chi == 'PDF con una foto': return self.di(200, b'%PDF-1.4\n1 0 obj <</Type/XObject/Subtype/Image/Filter/DCTDecode/Length ' + str(len(j)).encode() + b'>>\nstream\n' + j + b'\nendstream endobj', 'application/pdf')
        self.di(200, j, 'image/jpeg')
    def do_DELETE(self): self.server.visto.append(('DELETE', self.path)); self.server.lavoro = None; self.di(200)
    def do_POST(self):
        T = self.server; q = self.path; b = self.rfile.read(int(self.headers['Content-Length'])); T.visto.append(('POST', q, b.decode()))
        if T.chi == 'manda altrove' and not q.startswith('/nuovo'): return self.di(302, Location=f'http://127.0.0.1:{T.server_address[1]}/nuovo{q[5:]}')
        if T.chi == 'occupato due volte' and len([1 for v in T.visto if v[0] == 'POST']) < 3: return self.di(503)
        if T.chi == 'rifiuta la scansione': return self.di(403)
        if T.chi == 'solo l\'indispensabile' and b'DocumentFormatExt' in b: return self.di(400)
        if T.chi == 'non lascia andare' and T.lavoro: return self.di(503)
        n = lambda k: int(re.search(rf'{k}>(\d+)<', b.decode()).group(1)); T.lavoro = (n('XOffset'), n('YOffset'), n('Width'), n('Height'), n('XResolution'))
        if T.chi == 'solo vetro intero' and T.lavoro[2] < 2550: T.lavoro = None; return self.di(409)
        T.foglio = T.volte = 0; T.fogli = 2 if b'Feeder' in b else 1; via = q + '/7'; P_ = T.server_address[1]
        self.di(201, Location={'localhost': f'http://localhost:9{via}', 'nome che non esiste': f'http://stampante-finta.invalid{via}', 'relativo': via}.get(T.chi, f'http://127.0.0.1:{P_}{via}'))


def scanner(chi):
    T = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Strano); T.chi, T.visto, T.lavoro, T.foglio, T.volte, T.fogli = chi, [], None, 0, 0, 1; threading.Thread(target=T.serve_forever, daemon=True).start(); return T
def va(T, z=(1, 2, 3, 2), dpi=150):
    f = os.path.join(TMP, 'e.png'); s = scanners.open_scanner('escl', f'http://127.0.0.1:{T.server_address[1]}/eSCL', log=lambda m: None); i = s.scan(dpi, *z, f); im = cv2.imread(f); H, W = im.shape[:2]; x, y, w, h = z
    bene = abs(W - w * dpi) < 3 and abs(H - h * dpi) < 3 and abs(int(im[0, 0, 2]) - x * 20) < 6 and abs(int(im[-1, -1, 2]) - (x + w) * 20) < 6 and abs(int(im[0, 0, 1]) - y * 20) < 6 and abs(int(im[-1, -1, 1]) - (y + h) * 20) < 6
    return bene, f'{W}x{H} {im[0, 0].tolist()} {im[-1, -1].tolist()}', s


vero = time.sleep; time.sleep = lambda s: vero(min(s, .05)); print('SCANNER DI RETE (eSCL)')
T = scanner('normale'); b, e, s = va(T); ok('normale: la foto giusta', b, e); ora = [(v[0], v[1]) for v in T.visto]
ok('normale: le richieste di sempre, una volta sola', ora == [('GET', '/eSCL/ScannerCapabilities'), ('POST', '/eSCL/ScanJobs'), ('GET', '/eSCL/ScanJobs/7/NextDocument'), ('DELETE', '/eSCL/ScanJobs/7')], ora)
import hashlib; corpo = T.visto[1][2]; ok('normale: la richiesta e\' identica, byte per byte, a quella della 5.33', hashlib.sha256(corpo.encode()).hexdigest() == '77cb69e45ee9af90b12953f27ecd1be2659dda07dfc8223cb6d34405123d64f7', hashlib.sha256(corpo.encode()).hexdigest())
for chi in ('occupato due volte', 'si sveglia', 'localhost', 'nome che non esiste', 'relativo', 'manda altrove', 'altri spazi dei nomi', 'XML sporco', '404 non ancora', 'solo vetro intero', 'solo l\'indispensabile', 'PDF con una foto', 'non lascia andare'):
    T = scanner(chi)
    try:
        b, e, s = va(T)
        if chi == 'non lascia andare': b = va(T)[0] and b                  # la seconda passata riesce solo se la prima si e' chiusa
    except Exception as x: b, e = False, f'{type(x).__name__}: {x}'
    ok(chi, b and ('DELETE' in [v[0] for v in T.visto]), e)
T = scanner('zona minima'); b, e, s = va(T, (1, 1, .5, .5)); ok('zona sotto la minima: esce quella chiesta', b, e)
T = scanner('rifiuta la scansione')
try: va(T); e = None
except Exception as x: e = x
ok('403: dice dove si accende, e non insiste', getattr(e, 'code', '') == 'refused' and len([1 for v in T.visto if v[0] == 'POST']) == 1, repr(e)[:160])
for chi, dup in (('normale', False), ('410 a fine fogli', False), ('solo fronte/retro', True), ('404 non ancora', False)):
    T = scanner(chi)
    try: s = scanners.open_scanner('escl', f'http://127.0.0.1:{T.server_address[1]}/eSCL', log=lambda m: None); i = s.scan_feeder(150, os.path.join(TMP, 'f' + str(dup)), duplex=dup); e = (len(i['pages']), i['duplex'])
    except Exception as x: e = f'{type(x).__name__}: {x}'
    ok(f'alimentatore, {chi}: due pagine e il lavoro si chiude', e == (2, dup) and T.visto[-1][0] == 'DELETE', e)
time.sleep = vero
os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
print('TUTTO BENE' if not KO else f'{len(KO)} NON VANNO: ' + ' · '.join(KO)); sys.stdout.flush(); os._exit(1 if KO else 0)
