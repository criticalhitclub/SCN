"""SCN - (5.32) i valori di Windows che SCN cambia, com'erano prima; e il ritorno indietro, a richiesta.
Dalla proposta di TheTartalex (vedi CREDITS.txt), adattato.

SCN cambia Windows in due punti soli:
  - al primo avvio: niente sospensione delle porte USB nel piano di alimentazione in uso (core.usb_no_suspend);
  - col tasto ALWAYS ON (core.SETUP_PS, con l'autorizzazione di Windows): servizio scanner sempre attivo, risparmio energia
    spento per gli scanner collegati e per gli hub USB.
Prima di cambiare, qui si scrive com'era: per il piano di alimentazione in HKCU\\Software\\SCN\\Originali, per il resto in
HKLM\\SOFTWARE\\SCN\\Originali. Un valore gia' scritto non si riscrive (sarebbe quello di SCN). Tornando indietro si rimette solo
cio' che ha ancora il valore messo da SCN: se nel frattempo l'ha cambiato qualcun altro, resta.

  python originali.py --salva                 dallo script di ALWAYS ON (amministratore): righe dev|ID e hub|NOME in ingresso
  python originali.py --ripristina            rimette tutto (amministratore: anche servizio, scanner e hub)

Solo libreria standard."""
import os, re, sys, struct, ctypes, subprocess

QUI = r'SOFTWARE\SCN\Originali'
SERV = r'SYSTEM\CurrentControlSet\Services\stisvc'
ENUM = r'SYSTEM\CurrentControlSet\Enum'
NOMI = ('EnhancedPowerManagementEnabled', 'SelectiveSuspendEnabled', 'AllowIdleIrpInD3', 'DeviceSelectiveSuspended')
SUB, SET = '2a737441-1930-4402-8d77-b2bebba308a3', '48e6b7a6-50f5-4782-a5d4-53bb8f07e226'
ID = re.compile(r'(?!.*\.\.)[A-Za-z0-9_&{}.#\-]+(\\[A-Za-z0-9_&{}.#\-]+){2}')
HUB = re.compile(r'[A-Za-z0-9_&{}.#\\\-]+')
GUID = re.compile(r'[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')
MIO_FAIL = (60, [(1, 2000), (1, 2000), (1, 5000)])   # sc failure ... di SCN
NOWIN = 0x08000000
MANCA = 'manca'

if os.name == 'nt':
    import winreg as W
    A64 = W.KEY_WOW64_64KEY


def _leggi(radice, dove, nome):
    try:
        with W.OpenKey(radice, dove, 0, W.KEY_READ | A64) as k: return W.QueryValueEx(k, nome)
    except OSError: return None


def _segna(radice, nome, valore, base=QUI):
    """solo la prima volta"""
    with W.CreateKeyEx(radice, base, 0, W.KEY_READ | W.KEY_WRITE | A64) as k:
        try: W.QueryValueEx(k, nome); return False
        except OSError: pass
        if isinstance(valore, bytes): W.SetValueEx(k, nome, 0, W.REG_BINARY, valore)
        elif isinstance(valore, int): W.SetValueEx(k, nome, 0, W.REG_DWORD, valore)
        else: W.SetValueEx(k, nome, 0, W.REG_SZ, str(valore))
        return True


def _tutti(radice, base=QUI):
    out = {}
    try:
        with W.OpenKey(radice, base, 0, W.KEY_READ | A64) as k:
            i = 0
            while True:
                n, v, _t = W.EnumValue(k, i); out[n] = v; i += 1
    except OSError: pass
    return out


def _via(radice, base):
    for b in (base, base.rsplit('\\', 1)[0]):        # Originali, poi SCN se e' rimasta vuota
        try:
            if b != base:
                with W.OpenKey(radice, b, 0, W.KEY_READ | A64) as k:
                    if any(W.QueryInfoKey(k)[:2]): return
            W.DeleteKeyEx(radice, b, A64, 0)
        except OSError: return


# ---------------------------------------------------------------- piano di alimentazione (non serve essere amministratore)
class _G(ctypes.Structure):
    _fields_ = [('a', ctypes.c_uint32), ('b', ctypes.c_uint16), ('c', ctypes.c_uint16), ('d', ctypes.c_ubyte * 8)]


def _g(s):
    import uuid
    return _G.from_buffer_copy(uuid.UUID(s).bytes_le)


def _energia(piano, quale, valore=None):
    """legge (o scrive) la sospensione USB di quel piano: quale = AC | DC. None se non si riesce"""
    try:
        P = ctypes.windll.powrprof; g, s, v = _g(piano), _g(SUB), _g(SET)
        if valore is None:
            x = ctypes.c_uint32()
            return x.value if P[f'PowerRead{quale}ValueIndex'](None, ctypes.byref(g), ctypes.byref(s), ctypes.byref(v), ctypes.byref(x)) == 0 else None
        return P[f'PowerWrite{quale}ValueIndex'](None, ctypes.byref(g), ctypes.byref(s), ctypes.byref(v), ctypes.c_uint32(valore)) == 0
    except (OSError, AttributeError): return None


def _piano():
    import uuid
    try:
        p = ctypes.c_void_p()
        if ctypes.windll.powrprof.PowerGetActiveScheme(None, ctypes.byref(p)) or not p.value: return ''
        s = str(uuid.UUID(bytes_le=ctypes.string_at(p.value, 16)))
        ctypes.windll.kernel32.LocalFree(p); return s
    except (OSError, AttributeError): return ''


def salva_energia():
    """prima di core.usb_no_suspend e di ALWAYS ON"""
    if os.name != 'nt': return
    g = _piano()
    if not g: return
    for q in ('AC', 'DC'):
        v = _energia(g, q)
        if v is not None: _segna(W.HKEY_CURRENT_USER, f'energia|{g}|{q}', int(v))


def _rimetti_energia(radice, base):
    fatti = 0
    for n, v in _tutti(radice, base).items():
        p = n.split('|')
        if len(p) != 3 or p[0] != 'energia' or not GUID.fullmatch(p[1]) or p[2] not in ('AC', 'DC') or v not in (0, 1): continue
        if v and _energia(p[1], p[2]) == 0 and _energia(p[1], p[2], v): fatti += 1
    g = _piano()
    if fatti and g:                                  # il piano in uso si riapplica, se no il valore vale dal prossimo avvio
        x = _g(g)
        try: ctypes.windll.powrprof.PowerSetActiveScheme(None, ctypes.byref(x))
        except (OSError, AttributeError): pass
    return fatti


# ---------------------------------------------------------------- ALWAYS ON (amministratore)
def _fail(b):
    """FailureActions del registro -> (secondi, [(tipo, ms)])"""
    if not isinstance(b, bytes) or len(b) < 20: return None
    reset, _r, _c, n, off = struct.unpack_from('<5I', b)
    if n > 16 or off + n * 8 > len(b): return None
    return reset, [struct.unpack_from('<2I', b, off + i * 8) for i in range(n)]


def salva(righe):
    H = W.HKEY_LOCAL_MACHINE
    v = _leggi(H, SERV, 'Start')
    if v: _segna(H, 'servizio|avvio', int(v[0])); _segna(H, 'servizio|ritardo', int((_leggi(H, SERV, 'DelayedAutostart') or (0,))[0]))
    f = _leggi(H, SERV, 'FailureActions')
    _segna(H, 'servizio|errori', bytes(f[0]) if f and isinstance(f[0], bytes) else MANCA)
    n = 0
    for r in righe:
        t, _, x = r.strip().lstrip('\ufeff').partition('|')
        if t == 'dev' and ID.fullmatch(x):
            dp = f'{ENUM}\\{x}\\Device Parameters'
            for q in NOMI:
                o = _leggi(H, dp, q); n += _segna(H, f'dev|{x}|{q}', int(o[0]) if o and isinstance(o[0], int) else MANCA)
        elif t == 'hub' and HUB.fullmatch(x): n += _segna(H, f'hub|{x}', 1)
    return n


def _sc(*a):
    return subprocess.run(['sc.exe', *a], capture_output=True, creationflags=NOWIN, timeout=30).returncode


def _rimetti_admin():
    H = W.HKEY_LOCAL_MACHINE; d = _tutti(H); fatti = []; hub = []
    avvio = d.get('servizio|avvio')
    if avvio in (2, 3, 4) and (_leggi(H, SERV, 'Start') or (None,))[0] == 2:
        modo = 'delayed-auto' if avvio == 2 and d.get('servizio|ritardo') == 1 else {2: '', 3: 'demand', 4: 'disabled'}[avvio]
        if modo and _sc('config', 'stisvc', 'start=', modo) == 0: fatti.append('servizio scanner: avvio')
    ora = _fail((_leggi(H, SERV, 'FailureActions') or (None,))[0])
    if 'servizio|errori' in d and ora and (ora[0], ora[1]) == MIO_FAIL:
        p = _fail(d['servizio|errori']) or (0, [])
        az = '/'.join(f'{({1: "restart", 2: "reboot", 3: "run"}).get(t, "")}/{ms}' for t, ms in p[1])
        if (p[0], p[1]) != MIO_FAIL and _sc('failure', 'stisvc', 'reset=', str(p[0]), 'actions=', az) == 0: fatti.append('servizio scanner: ripartenza')
    for n, v in d.items():
        p = n.split('|')
        if p[0] == 'dev' and len(p) == 3 and ID.fullmatch(p[1]) and p[2] in NOMI:
            dp = f'{ENUM}\\{p[1]}\\Device Parameters'
            o = _leggi(H, dp, p[2])
            if not o or o[0] != 0 or v == 0: continue
            try:
                with W.OpenKey(H, dp, 0, W.KEY_SET_VALUE | A64) as k:
                    if v == MANCA: W.DeleteValue(k, p[2])
                    elif isinstance(v, int): W.SetValueEx(k, p[2], 0, W.REG_DWORD, v)
                    fatti.append(f'{p[1]} {p[2]}')
            except OSError as e: print('NON rimesso', n, e)
        elif p[0] == 'hub' and len(p) == 2 and HUB.fullmatch(p[1]): hub.append(p[1])
    if hub:
        ps = ('$n=@(' + ','.join(f"'{x}'" for x in hub) + '); Get-CimInstance -Namespace root\\wmi -ClassName MSPower_DeviceEnable -ErrorAction SilentlyContinue | '
              'Where-Object { $n -contains $_.InstanceName -and -not $_.Enable } | ForEach-Object { Set-CimInstance -InputObject $_ -Property @{Enable=$true} -ErrorAction SilentlyContinue }')
        try: subprocess.run([_sistema(r'WindowsPowerShell\v1.0\powershell.exe'), '-NoProfile', '-Command', ps], capture_output=True, creationflags=NOWIN, timeout=60); fatti.append(f'{len(hub)} hub USB')
        except (OSError, subprocess.TimeoutExpired) as e: print('hub:', e)
    if d: _via(H, QUI)
    return fatti


def _sistema(x): return os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', x)


def ripristina():
    fatti = []
    fatti += ['piano di alimentazione'] * _rimetti_energia(W.HKEY_CURRENT_USER, r'Software\SCN\Originali'); _via(W.HKEY_CURRENT_USER, r'Software\SCN\Originali')
    i = 0
    while True:                                      # gli altri che hanno usato SCN e sono collegati adesso
        try: sid = W.EnumKey(W.HKEY_USERS, i); i += 1
        except OSError: break
        if not re.fullmatch(r'S-1-5-21-[\d-]+', sid): continue
        b = sid + r'\Software\SCN\Originali'
        try: fatti += ['piano di alimentazione'] * _rimetti_energia(W.HKEY_USERS, b); _via(W.HKEY_USERS, b)
        except OSError: pass
    try: fatti += _rimetti_admin()
    except PermissionError: print('servono i permessi di amministratore per il resto')
    return fatti


if __name__ == '__main__' and os.name == 'nt' and len(sys.argv) > 1:
    c = sys.argv[1]
    if c == '--salva': print('valori di prima salvati:', salva(sys.stdin.read().splitlines()))
    elif c == '--ripristina': print('rimessi:', ', '.join(ripristina()) or 'niente da rimettere')
