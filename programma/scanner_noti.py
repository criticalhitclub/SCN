# SPDX-License-Identifier: GPL-3.0-or-later
"""SCN - (5.34) i modelli noti e la strada giusta per ognuno.

scanner_noti.json (lo rifa' strumenti/crea_scanner_noti.py) raccoglie fatti pubblici: gli elenchi di SANE, quello di sane-airscan, le
stranezze di ipp-usb. Fonti e licenze sono in testa al file. Lo stato di un modello e' quello scritto dalla fonte: SCN non l'ha provato, e
qui non si dice mai il contrario. Si legge e basta: niente rete, niente installazioni, nessun comando eseguito al posto di chi scansiona.
Senza il file (cartella incompleta) tutto risponde "non lo so" e SCN funziona come prima."""
import os, re, sys, json, functools

HERE = os.path.dirname(os.path.abspath(__file__))
SISTEMA = 'win' if os.name == 'nt' else 'mac' if sys.platform == 'darwin' else 'linux'
VOTI = {'complete': 0, 'good': 1, 'basic': 2, 'minimal': 3, 'untested': 4, 'unsupported': 9}
# driver che non stanno in SANE: su Linux si installano a parte -> come si chiamano per chi li cerca
ESTERNI = {'hpaio': 'HPLIP (package hplip)', 'utsushi': 'Epson ImageScan v3 (utsushi)', 'epkowa': 'Epson Image Scan! for Linux (iscan)', 'brother': 'the Brother brscan driver', 'brother2': 'the Brother brscan2 driver',
           'brother-mfc4600': 'the Brother scanner driver', 'samsung': 'the Samsung / HP unified Linux driver', 'canon_pixma': 'Canon ScanGear MP (scangearmp2)', 'kodak-twain': 'the Kodak Linux driver',
           'viceo': 'the viceo driver for SANE', 'panamfs': 'the Panasonic Linux driver', 'primax': 'the primax driver for SANE', 'kyocera': 'the Kyocera Linux driver'}


@functools.lru_cache(maxsize=1)
def dati():
    try:
        with open(os.path.join(HERE, 'scanner_noti.json'), encoding='utf-8') as fh: return json.load(fh)
    except Exception: return {'modelli': [], 'ipp_usb': []}


def _norma(s):
    """le parole che contano di un nome: 'EPSON Perfection V600 Photo' -> parole; le sigle anche attaccate (LiDE 110 = LiDE110, MFC-L2710DW = MFCL2710DW)"""
    s = re.sub(r'[(){}\[\],;·]', ' ', (s or '').lower().replace('hewlett-packard', 'hp').replace('hewlett packard', 'hp'))
    return [w for w in re.split(r'\s+', re.sub(r'[-_/]', ' ', s)) if w and w not in ('series', 'scanner', 'usb', 'network', 'photo', 'the', 'inc.', 'corp.', 'corporation', 'seiko', 'canoscan', 'pixma', 'all', 'in', 'one', 'printer')]


@functools.lru_cache(maxsize=1)
def _indice():
    """un modello, una voce: [(marca, modello, parole, tutto attaccato, [righe])], con tutte le strade che le fonti gli danno"""
    voci = {}
    for r in dati()['modelli']:
        p = _norma(r[0] + ' ' + r[1]); k = ''.join(p); v = voci.setdefault(k, [r[0], r[1], p, k, []]); v[4].append(r)
    return list(voci.values())


def cerca(testo, quanti=8):
    """i modelli che somigliano a quello scritto, dal piu' simile -> [voce]. Servono tutte le parole scritte (l'ultima puo' essere a meta')"""
    q = _norma(str(testo)[:80]); k = ''.join(q)
    if len(k) < 2: return []
    out = []
    for v in _indice():
        if k == v[3]: voto = 0
        elif all(w in v[2] for w in q): voto = 1
        elif k in v[3]: voto = 2 if v[3].endswith(k) else 3
        elif all(any(p.startswith(w) for p in v[2]) for w in q): voto = 4
        else: continue
        out.append((voto, len(v[3]), v[3], v))
    return [x[3] for x in sorted(out, key=lambda x: x[:3])[:quanti]]


def per_usb(vid, pid, nome=''):
    """-> la voce del modello con quell'identificativo USB, o None. Piu' nomi con lo stesso id (V600 = GT-X820 in Giappone): vale quello che
    dice l'apparecchio"""
    u = f'{vid}:{pid}'.lower(); rr = [r for r in dati()['modelli'] if r[2] == u]
    if not rr: return None
    n = set(_norma(nome)); r = min(rr, key=lambda r: (-len(n & set(_norma(r[1]))), VOTI.get(r[4], 5), r[1].startswith('GT-'))); k = ''.join(_norma(r[0] + ' ' + r[1])); v = next((v for v in _indice() if v[3] == k), None)
    return [r[0], r[1], v[2] if v else [], k, rr + [x for x in (v[4] if v else []) if x not in rr]]


def strade(voce):
    """le strade di un modello, la migliore per prima -> {'sane': riga, 'esterno': riga, 'rete': riga, 'no': riga}"""
    out = {}
    for r in sorted(voce[4], key=lambda r: VOTI.get(r[4], 5)):
        t = 'no' if r[4] == 'unsupported' else 'rete' if r[3] in ('airscan', 'escl') else 'esterno' if r[3] in ESTERNI else 'sane'
        out.setdefault(t, r)
    return out


def consiglio(voce, sistema=None, driver_win=None):
    """la strada giusta per QUESTO modello su questo sistema, in frasi brevi -> [frase]. driver_win: i driver SANE del pacchetto di Windows"""
    s = strade(voce); si = sistema or SISTEMA; out = []; sane_, est, rete, no = (s.get(k) for k in ('sane', 'esterno', 'rete', 'no'))
    if si == 'win':
        out.append('Install the maker\'s Windows driver for this model, plug the scanner in and press SEARCH AGAIN: SCN uses the driver that Windows has (WIA or TWAIN).')
        if sane_ and sane_[2] and (driver_win is None or sane_[3] in driver_win): out.append(f'No driver for your Windows? The universal driver of SCN lists it (SANE {sane_[3]}, support: {sane_[4]}): plug the scanner in and SCN offers it in this window.')
    elif si == 'mac':
        if no and not (sane_ or rete or est): pass
        else: out.append('If macOS sees it, SCN lists it by itself: open System Settings, Printers & Scanners, and add the scanner there first.')
        if sane_: out.append(f'If macOS has no driver for it, SANE lists it (driver {sane_[3]}, support: {sane_[4]}): install sane-backends with Homebrew, then press SEARCH AGAIN.')
    else:
        if sane_: out.append(f'SANE lists it (driver {sane_[3]}, support: {sane_[4]}): install the package sane-utils (Debian, Ubuntu) or sane-backends (Fedora, Arch), then press SEARCH AGAIN.')
        if sane_ and 'n' in sane_[5]: out.append('SANE added this model recently: an older Linux may need a newer version of SANE.')
        if est and (not sane_ or VOTI.get(sane_[4], 5) > 2): out.append(f'On Linux it needs {ESTERNI[est[3]]}, listed by SANE as an external driver (support: {est[4]}). SCN never installs drivers by itself.')
    if rete:
        n = rete[5]; solo_wsd = rete[3] == 'airscan' and rete[4] == 'wsd'
        if 'u' in n or (rete[3] == 'escl' and rete[2] and not sane_ and si == 'linux'): si == 'linux' and out.append('It speaks AirScan over the USB cable: install the packages ipp-usb and sane-airscan, unplug it, plug it back in and press SEARCH AGAIN.')
        elif solo_wsd: out.append('On the network it is listed as a WSD scanner: SCN finds it by itself when it is on the same network.')
        else: out.append('On the network it needs no driver (AirScan / eSCL): keep it on the same network and press SEARCH AGAIN, or type its IP address below.')
        if 'a' in n: out.append('It must be turned on first in the web page of the scanner: network settings, AirPrint / AirScan scanning.')
        if 'w' in n and solo_wsd: out.append('It must be turned on first in the web page of the scanner: network settings, WSD scanning.')
        if 'p' in n and solo_wsd: out.append('It starts from the panel of the scanner: Send, WSD Scan, From Computer.')
    if any(re.fullmatch(re.escape(n).replace(r'\*', '.*'), f'{voce[0]} {voce[1]}', re.I) for n, _ in dati().get('ipp_usb', [])) and si == 'linux':
        out.append('ipp-usb cannot scan with this model over the USB cable: use it on the network or with the maker\'s driver.')
    if not (sane_ or est or rete): out = (out if si == 'win' else []) + (['SANE lists it as not supported: scan with the maker\'s program and save into the FOLDER, SCN crops from there.'] if no else [])
    return out


def usb_linux():
    """gli apparecchi USB collegati, letti da /sys (nessun programma, nessun permesso) -> [{'vid','pid','name','si_apre'}]"""
    out = []; base = os.environ.get('SCN_SYSUSB') or '/sys/bus/usb/devices'
    def leggi(d, n):
        try:
            with open(os.path.join(base, d, n), encoding='utf-8', errors='replace') as fh: return fh.read().strip()[:80]
        except OSError: return ''
    try: dd = sorted(os.listdir(base))
    except OSError: return []
    for d in dd:
        if ':' in d or d.startswith('usb'): continue
        v, p = leggi(d, 'idVendor').lower(), leggi(d, 'idProduct').lower()
        if not (re.fullmatch('[0-9a-f]{4}', v) and re.fullmatch('[0-9a-f]{4}', p)): continue
        try: nodo = '/dev/bus/usb/%03d/%03d' % (int(leggi(d, 'busnum')), int(leggi(d, 'devnum')))
        except ValueError: nodo = ''
        cl = {leggi(x, 'bInterfaceClass').lower() + leggi(x, 'bInterfaceSubClass').lower() + leggi(x, 'bInterfaceProtocol').lower() for x in dd if x.startswith(d + ':')}
        out.append({'vid': v, 'pid': p, 'name': f'{leggi(d, "manufacturer")} {leggi(d, "product")}'.strip(), 'si_apre': not nodo or not os.path.exists(nodo) or os.access(nodo, os.R_OK | os.W_OK), 'ipp': '070104' in cl})
    return out


def usb_mac():
    """gli apparecchi USB collegati, come li dice macOS (system_profiler) -> [{'vid','pid','name'}]"""
    import subprocess
    try: d = json.loads(subprocess.run(['/usr/sbin/system_profiler', '-json', 'SPUSBDataType'], capture_output=True, timeout=20).stdout or b'{}')
    except Exception: return []
    return _usb_mac(d)


def _usb_mac(d):
    out = []
    def giro(x):
        if isinstance(x, dict):
            v, p = (re.search(r'0x([0-9a-fA-F]{4})', str(x.get(k) or '')) for k in ('vendor_id', 'product_id'))
            if p and (v or 'apple' in str(x.get('vendor_id')).lower()): out.append({'vid': v.group(1).lower() if v else '05ac', 'pid': p.group(1).lower(), 'name': str(x.get('_name') or '')[:80]})
            for y in x.values(): giro(y)
        elif isinstance(x, list):
            for y in x: giro(y)
    giro(d); return out


def _in_elenco(voce, nome, devs):
    from scanners import _modelli
    a = _modelli(nome).union(*(_modelli(f'{r[0]} {r[1]}') for r in voce[4]), _modelli(f'{voce[0]} {voce[1]}'))
    return any(a & _modelli(d.get('name')) or (len(voce[2]) > 1 and set(voce[2]) <= set(_norma(d.get('name')))) for d in devs if d.get('backend') not in ('cartella', None))


def non_pronti(devs, usb=None, driver_win=None):
    """gli apparecchi collegati alla presa USB che le fonti danno per scanner, ma che nessun driver ha messo in elenco -> [{'nome','vid','pid','frasi'}]"""
    if usb is None:
        import sane
        usb = usb_linux() if SISTEMA == 'linux' else usb_mac() if SISTEMA == 'mac' else sane.usb_devices()
    out = []
    for u in usb:
        v = per_usb(u['vid'], u['pid'], u.get('name') or '')
        if v is None and u.get('ipp') and SISTEMA == 'linux': v = (cerca(u['name'], 1) or [['', u['name'], _norma(u['name']), '', [['', u['name'], '', 'airscan', 'escl', 'u']]]])[0]      # non e' negli elenchi, ma dice di parlare IPP over USB
        if v is None or _in_elenco(v, u.get('name') or '', devs): continue
        nome = f'{v[0]} {v[1]}'.strip(); ff = consiglio(v, driver_win=driver_win)
        if u.get('si_apre') is False:                    # Linux: c'e', ma questo utente non lo puo' aprire
            import sane
            ff = [sane.permessi_linux()] + ff
        out.append({'nome': nome, 'vid': u['vid'], 'pid': u['pid'], 'si_apre': u.get('si_apre'), 'frasi': ff})
    return out[:6]


def aiuto_mac(errori=()):
    """(5.34) sul Mac non si vede nessuno scanner: che cosa provare, dal piu' probabile. errori = quelli della ricerca, per dire quale pezzo manca"""
    t = ' '.join(str(e) for e in errori).lower(); out = []
    if 'pyobjc' in t or 'imagecapturecore' in t or 'no module named' in t: out.append('The part of SCN that talks to the Mac scanner driver is missing: download SCN again from its page and install it.')
    try: v = tuple(int(x) for x in __import__('platform').mac_ver()[0].split('.')[:1])
    except ValueError: v = ()
    if not v or v[0] >= 15: out.append('Network scanner: open System Settings, Privacy & Security, Local Network, and turn SCN on. Then close and open SCN and press SEARCH AGAIN.')
    out.append('Still not listed? Type the IP address of the scanner below: you find it in the network menu of the scanner.')
    out.append('USB scanner: open System Settings, Printers & Scanners. If it is not there either, macOS has no driver for it: install the one of the maker.')
    return out


def aiuto(devs, errori=()):
    """quello che la finestra SCANNER mostra quando non trova niente, o quando un apparecchio collegato non e' pronto"""
    veri = [d for d in devs if d.get('backend') not in ('cartella', None)]
    import sane
    win = sane._devices_db()[1] if SISTEMA == 'win' else None
    return {'collegati': non_pronti(veri, driver_win=win), 'frasi': aiuto_mac(errori) if SISTEMA == 'mac' and not veri else []}


def risposta(testo):
    """la ricerca "is my scanner supported?" -> [{'nome', 'frasi'}]"""
    win = None
    if SISTEMA == 'win':
        import sane
        win = sane._devices_db()[1]
    vv = cerca(testo, 5); esatto = vv and vv[0][3] == ''.join(_norma(testo))
    return [{'nome': f'{v[0]} {v[1]}', 'frasi': consiglio(v, driver_win=win)} for v in (vv[:1] if esatto else vv)]


def per_registro():
    """una riga per il registro e la diagnosi: gli apparecchi USB collegati che gli elenchi pubblici conoscono come scanner"""
    try:
        n = non_pronti([]); return 'USB collegati che gli elenchi pubblici danno per scanner: ' + (', '.join(f'{x["nome"]} ({x["vid"]}:{x["pid"]}' + (', questo utente non lo puo\' aprire' if x['si_apre'] is False else '') + ')' for x in n) or 'nessuno')
    except Exception as e: return f'USB collegati: non letti ({type(e).__name__})'


if __name__ == '__main__':                               # prova a mano: python scanner_noti.py canon lide 110
    for x in (risposta(' '.join(sys.argv[1:])) if sys.argv[1:] else non_pronti([])): print(x['nome']); [print('   ' + f) for f in x['frasi']]
