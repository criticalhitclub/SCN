"""Prove di vicini.py (LanUSB e USB/IP) con un LanUSB finto su questo computer: niente di SCN viene toccato, nessuno scanner serve.

    python strumenti/prova_vicini.py

Un "ascoltatore" di Python segna ogni connessione tentata da vicini.py: spento non ce ne deve essere nessuna, acceso solo verso 127.0.0.1."""
import os, re, sys, json, time, shutil, tempfile, threading, http.server, socket

from dove import PROG; sys.path.insert(0, PROG)
D = tempfile.mkdtemp(prefix='scn_vicini_'); x = socket.socket(); x.bind(('127.0.0.1', 0)); PORTA = x.getsockname()[1]; x.close()
os.environ.update(SCN_VICINI=os.path.join(D, 'vicini.json'), SCN_LANUSB_PORTA=str(PORTA), SCN_CONDIVISIONE=os.path.join(D, 'c.json'))
import vicini as V
OK, NO, RETE = [], [], []
sys.addaudithook(lambda e, a: RETE.append((e, a[1])) if e in ('socket.connect', 'socket.bind', 'socket.sendto') and SPIA[0] else None); SPIA = [False]
CFG = {'backend': 'wia', 'id': 'x', 'name': 'EPSON Perfection V600'}; DEV = {'key': 'usb/1 2', 'name': 'Perfection V600', 'description': 'EPSON', 'online': True, 'kind': 'scanner'}


def dice(cosa, va, extra=''):
    (OK if va else NO).append(cosa); print(('  ok   ' if va else '  NO   ') + cosa + (f'  [{extra}]' if extra else ''), flush=True)


class H(http.server.BaseHTTPRequestHandler):
    viste = []; f = staticmethod(lambda m, v: {})
    def log_message(self, *a): pass
    def tutto(self):
        n = int(self.headers.get('Content-Length') or 0); c = self.rfile.read(n); H.viste.append((self.command, self.path, c)); r = H.f(self.command, self.path)
        if callable(r): r(self); return
        b = r if isinstance(r, bytes) else json.dumps(r).encode(); self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    do_GET = do_POST = do_DELETE = tutto


def lan(attese=1, **k):
    """un LanUSB che si comporta bene, con dentro quello che dice k"""
    n = [0]
    def f(m, v):
        v = v.removeprefix('/api/v1')
        if v == '/info': return k.get('info', {'name': 'PC', 'version': '1', 'backend': 'b'})
        if v == '/devices': return k.get('devs', [DEV])
        if v.endswith('/use'): return k.get('use', {'request_id': 'r1'})
        if v.startswith('/requests/') and m == 'GET':
            n[0] += 1
            return k.get('req') or ({'state': 'waiting', 'holder': k.get('chi', 'Anna')} if n[0] <= attese else {'state': 'granted', 'session': 's1'})
        return {}
    H.f = staticmethod(f); H.viste.clear()


def prendi(annulla=lambda: False, **k):
    detti, righe = [], []; t0 = time.time()
    try: p = V.prendi(CFG, detti.append, annulla, righe.append, **k)
    except Exception as e: p = e
    return p, detti, righe, time.time() - t0


def main():
    class T(http.server.ThreadingHTTPServer):
        def handle_error(self, *a): pass
    t = T(('127.0.0.1', PORTA), H); t.daemon_threads = True; threading.Thread(target=t.serve_forever, daemon=True).start(); lan(); t0 = time.time()
    try:
        SPIA[0] = True; dice('di serie spento: nessuna connessione, nemmeno dentro il computer', not V.attivo() and prendi()[0] is None and not RETE and not H.viste, str(RETE))
        V.in_prestito(CFG); dice('scanner non trovato: per sapere chi ce l\'ha non si usa la rete', not RETE)
        for rotto in ('{"lanusb"', '[]', '{"lanusb": 1}', '{"lanusb": "true"}', '[' * 100000):
            with open(V.CFG_F, 'w') as fh: fh.write(rotto)
            if V.attivo(): dice('impostazione rotta presa per buona: ' + rotto[:20], False)
        V.accendi(True); dice('si accende e resta scritto', V.attivo()); SPIA[0] = False
        lan(attese=4); SPIA[0] = True; p, detti, righe, q = prendi(); SPIA[0] = False
        dice('in fila, poi tocca a SCN', isinstance(p, V.Presa) and 'by Anna' in ''.join(detti), str(detti)); dice('si parla solo con 127.0.0.1, e non si apre nessuna porta', RETE and all(e == 'socket.connect' and a == ('127.0.0.1', PORTA) for e, a in RETE), f'{len(RETE)} connessioni')
        dice('l\'identificativo del dispositivo resta un pezzo solo dell\'indirizzo', any(v == '/api/v1/devices/usb%2F1%202/use' for _m, v, _c in H.viste)); p.lascia(); time.sleep(0.2); dice('finito: lo scanner si lascia', H.viste[-1][1].endswith('/sessions/s1/release')); n = len(H.viste); time.sleep(5.5); dice('... e non si manda piu\' niente', len(H.viste) == n)
        lan(attese=99); p, detti, righe, q = prendi(lambda: q0() > 1.2) if (q0 := (lambda t1=time.time(): time.time() - t1)) else None
        dice('STOP mentre si aspetta: si esce dalla fila', isinstance(p, V.Annullata) and H.viste[-1][0] == 'DELETE', f'{q:.1f} s'); lan(attese=99); p, *_ = prendi(massimo=1); dice('troppa attesa: lo dice, ed esce dalla fila', 'still in use' in str(p) and H.viste[-1][0] == 'DELETE', str(p))
        lan(devs=[dict(DEV, name='Canon 9000F', description='')]); dice('condivide un altro scanner: non lo si chiede', prendi()[0] is None and not any(m == 'POST' for m, *_ in H.viste)); lan(use={'result': 'already_holding'}); dice('gia\' in mano a questo computer: si va avanti', prendi()[0] is None)

        print('\nrisposte senza senso o cattive: SCN va avanti senza, subito')
        def goccia(h):
            h.send_response(200); h.send_header('Content-Length', '5000'); h.end_headers()
            for _ in range(200): h.wfile.write(b' '); h.wfile.flush(); time.sleep(0.1)
        def muto(h): time.sleep(8)
        def righe_(h): h.wfile.write(b'\x00\xff' * 3000)
        def infinito(h):
            h.send_response(200); h.end_headers()
            for _ in range(400): h.wfile.write(b'[' * 2 ** 20)
        casi = {'non e\' LanUSB (pagina web)': dict(info=b'<html>'), 'lista al posto dei dati': dict(info=[]), 'nome che non e\' un nome': dict(info={'name': {'a': 1}, 'backend': 1}), 'muto': dict(info=muto), 'un byte alla volta': dict(info=goccia), 'byte a caso': dict(info=righe_), 'risposta senza fine': dict(info=infinito),
                'JSON annidato': dict(devs=b'[' * 500000), 'dispositivi che non sono dispositivi': dict(devs=[1, None, [], {'online': True, 'kind': 'scanner', 'name': 5, 'functions': 7}]), 'un milione di dispositivi': dict(devs=b'[' + b'{},' * 400000 + b'{}]'), 'scanner senza chiave': dict(devs=[dict(DEV, key=None)]), 'chiave lunghissima': dict(devs=[dict(DEV, key='a' * 5000)]), 'chiave ".."': dict(devs=[dict(DEV, key='..')]),
                'richiesta senza numero': dict(use={}), 'richiesta con un elenco per numero': dict(use={'request_id': [1]}), 'stato inventato': dict(req={'state': 'boh\n\n' + 'x' * 9999}), 'stato che non e\' un oggetto': dict(req=[1]), 'concesso senza sessione': dict(req={'state': 'granted'})}
        male = {}
        for n, c in casi.items():
            lan(**c); p, detti, righe, q = prendi()
            if p is not None or q > 6 or any('\n' in r or len(r) > 400 for r in righe): male[n] = (repr(p), round(q, 1), [r[:80] for r in righe])
        dice(f'{len(casi)} casi', not male, str(male)[:600]); lan(attese=5, chi='Eva\r\nSCAN DONE\x1b[2J\u202e' + 'z' * 5000); p, detti, righe, q = prendi(); p.lascia() if isinstance(p, V.Presa) else None
        dice('nome di chi ha lo scanner con dentro altre righe: una riga corta', detti and all('\n' not in x and '\x1b' not in x and '\u202e' not in x and len(x) < 160 for x in detti), detti[0][:90] if detti else ''); t.shutdown(); t.server_close(); p, _d, _r, q = prendi(); dice('LanUSB chiuso: si va avanti subito', p is None and q < 1, f'{q:.2f} s')

        V.SYS_USBIP = os.path.join(D, 'usbip'); os.makedirs(os.path.join(V.SYS_USBIP, '1-1'))
        for n, x in (('usbip_status', '2\n'), ('manufacturer', 'EPSON\x1b[1m\n\n'), ('product', 'Perfection V600 ' + 'q' * 5000)):
            with open(os.path.join(V.SYS_USBIP, '1-1', n), 'w') as fh: fh.write(x)
        if sys.platform.startswith('linux'):
            x = V.in_prestito(CFG); dice('in prestito via USB/IP: lo dice, in una riga', x.startswith('The scanner is lent to another computer') and '\x1b' not in str(V.prestati()) and len(V.prestati()[0][0]) < 210, x[:60]); dice('un altro dispositivo in prestito non viene accusato', V.in_prestito(dict(CFG, name='Canon 9000F')) == '')
        V.accendi(False); dice('si spegne', not V.attivo())
    finally: shutil.rmtree(D, ignore_errors=True)
    print(f'\nVICINI: {len(OK)} prove riuscite, {len(NO)} no · {time.time() - t0:.0f} s'); return 1 if NO else 0


if __name__ == '__main__': sys.exit(main())
