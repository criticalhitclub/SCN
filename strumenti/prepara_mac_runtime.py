# -*- coding: utf-8 -*-
r"""(4.21) Prepara il Python di SCN per Mac, da mettere DENTRO SCN.app: cosi' l'app parte subito, senza installare
niente al primo avvio (prima scaricava Python e librerie la prima volta: minuti con l'icona "non risponde").

Uno per tipo di Mac:  _build/mac_runtime/python-arm64   (Apple Silicon: M1, M2, M3, M4...)
                      _build/mac_runtime/python-x86_64  (Intel)
Python: python-build-standalone (lo stesso di uv), versione e impronta fisse. Librerie: le stesse del pacchetto Windows,
prese da pip gia' compilate per macOS 14 (le installa pip con --platform: funziona anche da Windows o da Linux).

(5.32) macOS 13 (Ventura): numpy, OpenCV (Intel) e onnxruntime (Apple Silicon) di sopra vogliono macOS 14. Per il 13 si
aggiungono SOLO quelle in versione adatta in  _build/mac_runtime/ventura-arm64  e  ventura-x86_64: strumenti/mac/avvio.sh le mette
davanti quando il Mac ha macOS 13. Da macOS 14 in su l'app usa esattamente le librerie di prima.
      python strumenti/prepara_mac_runtime.py --ventura     solo queste (il resto si riusa dallo zip di prima)

Uso:  python strumenti/prepara_mac_runtime.py      (poi: python strumenti/crea_pacchetto.py --mac)
"""
import hashlib, io, os, shutil, struct, subprocess, sys, tarfile, tempfile, urllib.request

from dove import RADICE
OUT = os.environ.get('SCN_MAC_RT') or os.path.join(RADICE, '_build', 'mac_runtime')   # non in _pacchetto: li' solo gli zip
TAG, VER = '20261026', '3.13.18'
PBS = {   # install_only_stripped: senza simboli di debug (meta' peso)
    'arm64':  ('aarch64-apple-darwin', '8392b6ea51d94391befb2c31ebe75463f045d0b69dfcf5e1bb3234e1f5fa3405', 'macosx_14_0_arm64'),
    'x86_64': ('x86_64-apple-darwin',  '7412c19d896c99431b74a18a5643e110449a7f9590fbab179c3e5ab27b9aa9e3', 'macosx_14_0_x86_64'),
}
LIBS = ['numpy==2.5.5', 'opencv-python-headless==5.0.0.93', 'Pillow==13.0.0', 'onnxruntime', 'pywebview==6.2.1',
        # pywebview su Mac (pip da un altro sistema non le vede da solo: sono legate a "sys_platform == darwin")
        'pyobjc-core', 'pyobjc-framework-Cocoa', 'pyobjc-framework-Quartz', 'pyobjc-framework-WebKit',
        'pyobjc-framework-Security', 'pyobjc-framework-UniformTypeIdentifiers',
        'pyobjc-framework-ImageCaptureCore',      # scanner visti da Acquisizione Immagine
        'rawpy', 'zeroconf', 'zstandard', 'pyusb', 'rapidocr', 'certifi']
PURE = ['proxy_tools']                            # solo sorgente (puro Python): se ne fa la ruota qui
VENTURA = {   # (5.32) provate: stessi ritagli di OpenCV 5.0 (vedi strumenti/prova_archivio.py)
    'arm64':  ('macosx_13_0_arm64',  ['numpy==2.5.5', 'onnxruntime==1.23.2']),
    'x86_64': ('macosx_13_0_x86_64', ['numpy==2.5.5', 'opencv-python-headless==4.12.0.88']),
}
MINOS = (13, 4)                                   # nessun file di ventura-* puo' chiedere un macOS piu' nuovo
VIA = ['include', 'share', 'lib/pkgconfig', 'lib/python3.13/test', 'lib/python3.13/idlelib', 'lib/python3.13/turtledemo',
       'lib/python3.13/ensurepip', 'lib/python3.13/site-packages/bin']


def scarica(url, sha):
    print('  scarico', url.rsplit('/', 1)[1], flush=True)
    data = urllib.request.urlopen(url, timeout=300).read()
    if hashlib.sha256(data).hexdigest() != sha: raise SystemExit('download danneggiato: ' + url)
    return data


def minos(b):
    """[(sistema minimo)] di un Mach-O a 64 bit, anche universale"""
    if b[:4] == b'\xca\xfe\xba\xbe':
        n = struct.unpack_from('>I', b, 4)[0]
        if n > 5: return []
        return sum((minos(b[o:o + z]) for o, z in (struct.unpack_from('>II', b, 8 + 20 * k + 8) for k in range(n))), [])
    if b[:4] != b'\xcf\xfa\xed\xfe': return []
    p = 32
    for _ in range(struct.unpack_from('<I', b, 16)[0]):
        cmd, size = struct.unpack_from('<II', b, p)
        if cmd in (0x32, 0x24):
            v = struct.unpack_from('<I', b, p + (12 if cmd == 0x32 else 8))[0]
            return [(v >> 16, (v >> 8) & 255)]
        p += size
    return []


def ventura():
    """(5.32) le librerie per macOS 13, una cartella per tipo di Mac"""
    for arch, (plat, libs) in VENTURA.items():
        dest = os.path.join(OUT, 'ventura-' + arch)
        shutil.rmtree(dest, ignore_errors=True)
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--disable-pip-version-check', '--no-compile', '--no-deps',
                               '--target', dest, '--platform', plat, '--python-version', '3.13', '--implementation', 'cp',
                               '--only-binary=:all:'] + libs)
        shutil.rmtree(os.path.join(dest, 'bin'), ignore_errors=True)
        nuovi = []
        for base, dirs, files in os.walk(dest):
            for d in [d for d in dirs if d in ('__pycache__', 'tests')]: shutil.rmtree(os.path.join(base, d)); dirs.remove(d)
            for f in files:
                with open(os.path.join(base, f), 'rb') as fh: b = fh.read()
                if any(v > MINOS for v in minos(b)): nuovi.append(f)
        if nuovi: raise SystemExit(f'{arch}: vogliono un macOS piu\' nuovo di {MINOS}: {nuovi}')
        mb = sum(os.path.getsize(os.path.join(b, f)) for b, _, fs in os.walk(dest) for f in fs) / 1e6
        print(f'== ventura-{arch}: {", ".join(libs)} · {mb:.0f} MB · tutto per macOS {MINOS[0]}.{MINOS[1]} o prima', flush=True)


def main():
    if '--ventura' in sys.argv: return ventura()
    py = sys.executable
    tmp = tempfile.mkdtemp(prefix='scn_macrt_')
    try:
        subprocess.check_call([py, '-m', 'pip', 'wheel', '-q', '--no-deps', '-w', os.path.join(tmp, 'w')] + PURE)
        solo = [a for a in sys.argv[1:] if a in PBS]           # es. "arm64": uno solo (per stare nei tempi)
        for arch, (triple, sha, plat) in PBS.items():
            if solo and arch not in solo: continue
            dest = os.path.join(OUT, 'python-' + arch)
            print('==', arch, '->', dest, flush=True)
            shutil.rmtree(dest, ignore_errors=True)
            url = f'https://github.com/astral-sh/python-build-standalone/releases/download/{TAG}/cpython-{VER}%2B{TAG}-{triple}-install_only_stripped.tar.gz'
            x = os.path.join(tmp, arch); os.makedirs(x)
            with tarfile.open(fileobj=io.BytesIO(scarica(url, sha))) as t:
                for m in t.getmembers():                  # i collegamenti simbolici non servono (e su Windows non si fanno)
                    if m.issym() or m.islnk(): continue
                    t.extract(m, x, filter='data') if hasattr(tarfile, 'data_filter') else t.extract(m, x)
            shutil.move(os.path.join(x, 'python'), dest)
            sp = os.path.join(dest, 'lib', 'python3.13', 'site-packages')
            subprocess.check_call([py, '-m', 'pip', 'install', '-q', '--disable-pip-version-check', '--no-compile', '--upgrade',
                                   '--target', sp, '--platform', plat, '--python-version', '3.13', '--implementation', 'cp',
                                   '--only-binary=:all:', '--find-links', os.path.join(tmp, 'w')] + LIBS)
            for v in VIA: shutil.rmtree(os.path.join(dest, *v.split('/')), ignore_errors=True)
            for f in os.listdir(os.path.join(dest, 'bin')):   # resta solo l'interprete
                if f != 'python3.13': os.remove(os.path.join(dest, 'bin', f))
            for base, dirs, files in os.walk(dest):
                for d in [d for d in dirs if d == '__pycache__']: shutil.rmtree(os.path.join(base, d)); dirs.remove(d)
            n = sum(len(f) for _, _, f in os.walk(dest)); mb = sum(os.path.getsize(os.path.join(b, f)) for b, _, fs in os.walk(dest) for f in fs) / 1e6
            print(f'   pronto: {n} file, {mb:.0f} MB', flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ventura()
    print('PRONTO: ora python strumenti/crea_pacchetto.py --mac')


if __name__ == '__main__':
    main()
