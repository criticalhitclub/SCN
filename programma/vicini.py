"""SCN - i programmi che si contendono lo stesso scanner USB: LanUSB e gli altri che usano USB/IP.
Dalla proposta di TheTartalex (vedi CREDITS.txt), adattato.

LanUSB (github.com/TheTartalex/USB_SHARE_ON_LAN) condivide in rete i dispositivi USB, e USB/IP in generale (usbipd-win,
usbip di Linux, usbip-win2) presta un dispositivo INTERO a un altro computer: mentre e' in prestito qui non c'e' piu'.
Senza parlarsi, due guai: lo scanner sparisce a meta' di una passata di SCN; oppure SCN lo trova occupato da una scansione
di LanUSB, lo crede bloccato e riavvia il servizio scanner di Windows, troncandola.

  - LanUSB su questo computer, se lo si e' detto a SCN (SCANNER > also shared with LAN USB; di serie no): prima di usare lo scanner SCN glielo chiede (la sua fila, le sue precedenze), lo
    tiene per tutto il lavoro e lo lascia appena finito. Si passa dalla sua API locale (127.0.0.1:7340), la stessa che usa
    la sua finestra: niente esce dal computer. Spento, SCN non prova nemmeno a chiamare;
  - scanner dato in prestito con USB/IP da chiunque: SCN dice chi ce l'ha, invece di "scanner non trovato";
  - scanner arrivato QUI via USB/IP: per Windows e per SANE e' uno scanner USB come gli altri, non serve niente.

Qui non si apre nessuna porta. A 127.0.0.1:7340 pero' puo' rispondere qualunque programma, e i nomi dei dispositivi e dei computer li scrive
chi e' in rete: tutto cio' che arriva ha una misura e un tempo massimi, e i testi diventano una riga corta (condivisione.testo).

Le porte non si toccano: LanUSB 7340-7346, USB/IP 3240, SCN 8765-8774 (solo dentro il computer), 8790-8791 (condivisione)."""
import os, re, sys, json, time, threading, subprocess, http.client, urllib.parse
from condivisione import testo, _stacca

HERE = os.path.dirname(os.path.abspath(__file__))
CFG_F = os.environ.get('SCN_VICINI') or os.path.join(HERE, 'vicini.json')

PORTA = int(os.environ.get('SCN_LANUSB_PORTA') or 7340)
LOCALI = ('wia', 'twain', 'twain64', 'sane', 'esclusb', 'ica')       # driver che toccano uno scanner attaccato qui
SYS_USBIP = '/sys/bus/usb/drivers/usbip-host'


class Annullata(Exception):
    pass


class Rotta(OSError):
    """la risposta non e' quella di LanUSB"""


def attivo():
    """chi usa SCN ha detto che lo scanner e' condiviso anche con LanUSB?"""
    try:
        with open(CFG_F, encoding='utf-8') as fh: c = json.load(fh)
        return isinstance(c, dict) and c.get('lanusb') is True
    except (OSError, ValueError, RecursionError): return False


def accendi(on):
    with open(CFG_F + '.nuovo', 'w', encoding='utf-8') as fh: json.dump({'lanusb': bool(on)}, fh); fh.flush(); os.fsync(fh.fileno())
    os.replace(CFG_F + '.nuovo', CFG_F)


MAX = 2 ** 20                                              # una risposta di LanUSB sono pochi kB


def _api(metodo, via, corpo=None, timeout=3):
    """una richiesta a LanUSB su questo computer -> (stato HTTP, risposta) ; OSError se non c'e', non finisce in tempo o non e' lui"""
    c = http.client.HTTPConnection('127.0.0.1', PORTA, timeout=0.4); t = None      # su Windows una porta chiusa qui dentro ci mette 2 secondi a dirlo
    try:
        c.connect(); s = c.sock; s.settimeout(timeout)
        t = threading.Timer(timeout * 2, _stacca, (s,)); t.daemon = True; t.start()             # anche se risponde un byte ogni tanto
        c.request(metodo, '/api/v1' + via, None if corpo is None else json.dumps(corpo), {'Content-Type': 'application/json'})
        r = c.getresponse(); b = r.read(MAX + 1)
        if len(b) > MAX: raise Rotta('answer too long')
        try: return r.status, json.loads(b or b'null')
        except (ValueError, RecursionError): return r.status, None
    except (http.client.HTTPException, ValueError) as e:
        raise Rotta(testo(str(e)) or type(e).__name__) from None
    finally:
        if t: t.cancel()
        c.close()


def _pezzo(x):
    """un identificativo dato da LanUSB, messo dentro un indirizzo: mai una barra o altro che lo faccia diventare un'altra richiesta"""
    if isinstance(x, bool) or not isinstance(x, (str, int)) or not 0 < len(str(x)) <= 200 or str(x) in ('.', '..'): raise Rotta('bad id')
    return urllib.parse.quote(str(x), safe=':@,;=+~')


def lanusb():
    """{'name', 'version'} se LanUSB condivide dispositivi da questo computer, se no None"""
    try: s, r = _api('GET', '/info', timeout=1.5)
    except OSError: return None
    return r if s == 200 and isinstance(r, dict) and testo(r.get('name')) and 'backend' in r else None


def _modelli(t):
    return {w for w in re.sub(r'[^a-z0-9 ]', ' ', testo(t).lower()).split() if re.search(r'\d', w) and len(w) >= 2}


def _stesso(nome, altri):
    """fra altri [(testo, oggetto)] quello che e' lo scanner `nome`: conta il modello (V600, 9000F). Senza un modello da
    confrontare va bene solo se ce n'e' uno solo."""
    m = _modelli(nome)
    for t, o in altri:
        if m & _modelli(t): return o
    return altri[0][1] if len(altri) == 1 and not (m and _modelli(altri[0][0])) else None


def e_locale(cfg):
    """lo scanner scelto e' attaccato a questo computer? (non uno di rete, ne' uno condiviso)"""
    be, i = cfg.get('backend', 'wia'), str(cfg.get('id') or '')
    return be in LOCALI and not (be == 'sane' and re.match(r'(net|airscan|escl|epsonds:net|epson2:net|pixma:.*bjnp)', i))


class Presa:
    """lo scanner tenuto presso LanUSB finche' SCN lavora: un segno di vita ogni 5 secondi (dopo 15 LanUSB se lo riprende,
    quindi un SCN chiuso male non lo blocca)"""
    def __init__(self, sessione, log):
        self.s = _pezzo(sessione); self.log = log; self._fine = threading.Event()
        self._batti(); threading.Thread(target=self._vivo, daemon=True).start()

    def _batti(self):
        try: _api('POST', f'/sessions/{self.s}/heartbeat', {'report': {'busy': 'SCN', 'active': True}})
        except OSError: pass

    def _vivo(self):
        while not self._fine.wait(5): self._batti()

    def lascia(self):
        self._fine.set()
        try: _api('POST', f'/sessions/{self.s}/release', {})
        except OSError as e: self.log(f'LanUSB: rilascio non riuscito ({e}): se lo riprende da solo')


def prendi(cfg, dico, annulla, log=print, massimo=1800):
    """chiede lo scanner a LanUSB, aspettando il proprio turno. -> Presa, o None se non c'e' niente da chiedere.
    dico(testo): perche' si aspetta · annulla(): True se chi scansiona ha premuto STOP"""
    if not attivo() or not e_locale(cfg): return None
    io = lanusb()
    if not io: return None
    rid = None
    try:
        s, devs = _api('GET', '/devices')
        if s != 200 or not isinstance(devs, list): return None
        fa = lambda d, k: isinstance(d.get(k), list) and 'scan' in d[k]
        sc = [(testo(d.get('name'), 80) + ' ' + testo(d.get('description'), 80), d) for d in devs[:300] if isinstance(d, dict) and d.get('online') and d.get('mode') != 'disabled'
              and (d.get('kind') == 'scanner' or fa(d, 'functions') or fa(d, 'services'))]
        d = _stesso(cfg.get('name'), sc)
        if d is None: return None
        nome = testo(d.get('name'), 80)
        s, r = _api('POST', f'/devices/{_pezzo(d.get("key"))}/use', {'client': testo(io['name'], 80)})
        if s != 200 or not isinstance(r, dict):
            log(f'LanUSB: {nome} non si puo\' prenotare ({s} {testo(str(r))}): vado avanti senza'); return None
        if r.get('result') == 'already_holding':           # lo tiene gia' questo computer (dalla finestra di LanUSB): non e' mio da lasciare
            return None
        rid = _pezzo(r.get('request_id')); t0 = time.monotonic(); detto = ''; cade = 0
        while True:
            if annulla(): raise Annullata()
            try: s, p = _api('GET', f'/requests/{rid}'); cade = 0
            except OSError:                                # un attimo di silenzio: non si perde il posto in fila
                cade += 1
                if cade > 5: raise
                time.sleep(0.5); continue
            p = p if isinstance(p, dict) else {}; st = p.get('state'); chi = testo(p.get('holder'), 60)
            if st == 'granted':
                x = Presa(p.get('session'), log); rid = None; log(f'LanUSB: {nome} tenuto per SCN'); return x
            if st != 'waiting':
                log(f'LanUSB: richiesta persa ({s} {testo(str(st), 40)}): vado avanti senza'); rid = None; return None
            if time.monotonic() - t0 > massimo: raise RuntimeError(f'The scanner is still in use through LAN USB by {chi or "another computer"}.')
            if time.monotonic() - t0 > 1.5:
                t = (f'The scanner is in use through LAN USB by {chi}: waiting for it…' if chi
                     else 'LAN USB is finishing a job on the scanner: waiting for it…')
                if t != detto: detto = t; dico(t); log('LanUSB: aspetto lo scanner, ' + (chi or 'lavoro in corso'))
            time.sleep(0.5)
    except (OSError, KeyError, TypeError, ValueError) as e:
        log(f'LanUSB: non risponde come previsto ({type(e).__name__} {testo(str(e))}): vado avanti senza'); return None
    finally:
        if rid:                                            # non serve piu' (STOP, troppa attesa, errore): il posto in fila si lascia
            try: _api('DELETE', f'/requests/{rid}', timeout=1)
            except OSError: pass


def prestati():
    """i dispositivi di questo computer in mano ad altri via USB/IP, chiunque li abbia prestati -> [(nome, a chi)]"""
    out = []
    if os.name == 'nt':
        exe = os.path.join(os.environ.get('ProgramFiles') or r'C:\Program Files', 'usbipd-win', 'usbipd.exe')
        if not os.path.exists(exe): return out
        try:
            r = subprocess.run([exe, 'state'], capture_output=True, timeout=10, creationflags=0x08000000)
            for d in json.loads(r.stdout[:4 * MAX].decode('utf-8', 'replace')).get('Devices') or []:
                if d.get('BusId') and d.get('ClientIPAddress'): out.append((testo(d.get('Description'), 100), testo(d['ClientIPAddress'], 45)))
        except (OSError, ValueError, TypeError, AttributeError, RecursionError, subprocess.SubprocessError): pass
    elif sys.platform.startswith('linux'):
        def leggi(*p):
            try:
                with open(os.path.join(*p), encoding='utf-8', errors='replace') as fh: return testo(fh.read(300), 100)
            except OSError: return ''
        try: nomi = os.listdir(SYS_USBIP)
        except OSError: nomi = []
        for n in nomi:                                     # 2 = collegato da un altro computer
            if leggi(SYS_USBIP, n, 'usbip_status') == '2':
                out.append((f'{leggi(SYS_USBIP, n, "manufacturer")} {leggi(SYS_USBIP, n, "product")}'.strip(), ''))
    return out


def in_prestito(cfg):
    """perche' lo scanner non si trova, se e' in mano ad altri via USB/IP; '' se non e' questo il motivo"""
    if not e_locale(cfg): return ''
    p = prestati(); m = _modelli(cfg.get('name'))
    # qui si accusa qualcuno: solo con il modello giusto (un disco in prestito non c'entra con lo scanner spento)
    v = next(((t, chi) for t, chi in p if m & _modelli(t)), None)
    if not v: return ''
    return (f'The scanner is lent to {v[1] or "another computer"} through USB/IP: SCN can use it again when it is given back '
            f'(LAN USB, usbipd or the program that shares it).')
