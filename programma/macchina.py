"""SCN - (5.32) che processore ha DAVVERO questo computer: ARM o x86.
Dalla proposta di TheTartalex (vedi CREDITS.txt), adattato.

platform.machine() da solo inganna: un Python x64 emulato su un PC ARM dice AMD64 o ARM64 secondo la versione, uno Intel
sotto Rosetta dice x86_64, e un Linux ARM a 32 bit su un nucleo a 64 dice aarch64. Qui si chiede al sistema.
Le librerie Python seguono invece il PYTHON in uso (python()): in un Python x64 vanno quelle x64, anche se il PC e' ARM."""
import os, sys, platform, sysconfig


def _vero():
    m = platform.machine().lower()
    if os.name == 'nt':
        try:
            import ctypes; from ctypes import wintypes as w
            k = ctypes.WinDLL('kernel32'); k.GetCurrentProcess.restype = w.HANDLE
            k.IsWow64Process2.argtypes = (w.HANDLE, ctypes.POINTER(w.USHORT), ctypes.POINTER(w.USHORT))
            p, n = w.USHORT(), w.USHORT()
            if k.IsWow64Process2(k.GetCurrentProcess(), ctypes.byref(p), ctypes.byref(n)): return {0xAA64: 'arm64', 0x8664: 'x64', 0x14C: 'x86'}.get(n.value, m)
        except (OSError, AttributeError): pass
    elif sys.platform == 'darwin' and m == 'x86_64':
        try:
            import subprocess
            if subprocess.run(['/usr/sbin/sysctl', '-n', 'hw.optional.arm64'], capture_output=True, text=True, timeout=5).stdout.strip() == '1': return 'arm64'
        except (OSError, subprocess.SubprocessError): pass
    return {'aarch64': 'arm64', 'amd64': 'x64', 'x86_64': 'x64'}.get(m, m)


VERO = _vero()
ARM = VERO == 'arm64' and sys.maxsize > 2 ** 32


def python():
    """per quale processore e' fatto QUESTO Python"""
    p = sysconfig.get_platform().lower()
    if p.endswith('universal2'): p = platform.machine().lower()
    return 'arm64' if p.endswith(('arm64', 'aarch64')) else 'x64' if p.endswith(('amd64', 'x86_64')) else p


def descrivi():
    a = python(); return VERO + ('' if a == VERO else f' (Python {a} emulato)')
