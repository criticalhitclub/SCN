"""SCN - (5.33) l'installer leggero: prepara il Python di SCN, senza scaricarlo se nel computer ce n'e' gia' uno buono.

    python -I -B python_leggero.py va                       questo Python va bene? (3.12-3.14, 64 bit, intero) -> codice 0
    python -I -B python_leggero.py prepara <cartella>       ne fa una copia in <cartella> (se non e' gia' li') e ci mette le
                                                            librerie di SCN da PyPI, con versione e impronta fisse

SCN lavora su una COPIA: il Python del computer non si tocca, e se domani lo si aggiorna o si toglie SCN va lo stesso."""
import os, sys, shutil, hashlib, subprocess

QUI = os.path.dirname(os.path.abspath(__file__))
LISTA = os.path.join(QUI, 'librerie.txt')
SEGNO = '.scn_librerie'


def va():
    import sysconfig                    # non platform.machine(): su un PC ARM un Python x64 puo' dire ARM64
    b = sys.base_prefix
    return (sys.implementation.name == 'cpython' and (3, 12) <= sys.version_info[:2] <= (3, 14) and sys.version_info.releaselevel == 'final'
            and sys.maxsize > 2 ** 32 and sysconfig.get_platform() == 'win-amd64' and sys.prefix == b and not getattr(sys, 'abiflags', '')
            and 'WindowsApps' not in sys.executable                       # quello del Microsoft Store non si puo' copiare
            and all(os.path.exists(os.path.join(b, *x)) for x in (('python.exe',), ('pythonw.exe',), ('Lib', 'os.py'), ('Lib', 'ensurepip'), ('DLLs',))))


def _file(a, b):
    b = os.path.join(b, os.path.basename(a)) if os.path.isdir(b) else b
    shutil.copyfile(a, b); shutil.copystat(a, b); return b


def copia(dove):
    b = sys.base_prefix
    if os.path.normcase(os.path.realpath(b)) == os.path.normcase(os.path.realpath(dove)): return
    print(f'Python {sys.version.split()[0]}: {b}', flush=True)
    os.makedirs(dove, exist_ok=True)
    for f in os.listdir(b):                                               # python.exe, pythonw.exe, le DLL, la licenza
        if f.lower().endswith(('.exe', '.dll', '.txt')) and os.path.isfile(os.path.join(b, f)) and not f.lower().startswith('unins'): _file(os.path.join(b, f), dove)
    shutil.copytree(os.path.join(b, 'DLLs'), os.path.join(dove, 'DLLs'), dirs_exist_ok=True, copy_function=_file)
    if os.path.isdir(os.path.join(b, 'tcl')): shutil.copytree(os.path.join(b, 'tcl'), os.path.join(dove, 'tcl'), dirs_exist_ok=True, copy_function=_file)
    shutil.copytree(os.path.join(b, 'Lib'), os.path.join(dove, 'Lib'), dirs_exist_ok=True, copy_function=_file,
                    ignore=lambda d, ff: [f for f in ff if f in ('__pycache__', 'site-packages', 'test', 'tests', 'idlelib', 'turtledemo')])
    os.makedirs(os.path.join(dove, 'Lib', 'site-packages'), exist_ok=True)


def impronta():
    with open(LISTA, 'rb') as fh: return hashlib.sha256(fh.read()).hexdigest()


def librerie(dove):
    py = os.path.join(dove, 'python.exe'); env = {k: v for k, v in os.environ.items() if not k.startswith('PYTHON')}
    env['PIP_DISABLE_PIP_VERSION_CHECK'] = '1'; env['PIP_NO_INPUT'] = '1'
    def dai(*a):
        q = subprocess.Popen([py, '-I', '-B', '-m', *a], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=dove, text=True, encoding='utf-8', errors='replace')
        ult = []
        for l in q.stdout:
            l = l.strip(); ult = (ult + [l])[-6:]
            if l.startswith('Downloading '): print(l[12:].split('-')[0].replace('_', ' ') + ' ' + (l[l.rindex('('):] if '(' in l else ''), flush=True)
            elif l.startswith('Installing collected'): print('…', flush=True)
        if q.wait(): print('\n'.join(ult), file=sys.stderr, flush=True); raise SystemExit(1)
    if not os.path.isdir(os.path.join(dove, 'Lib', 'site-packages', 'pip')): dai('ensurepip', '--default-pip')
    dai('pip', 'install', '--no-deps', '--require-hashes', '--only-binary=:all:', '--no-compile', '--no-cache-dir', '--no-warn-script-location', '--upgrade', '-r', LISTA)
    inclusi = os.path.join(QUI, 'python_inclusi')                         # pythonnet e proxy_tools: su PyPI ci sono solo i sorgenti
    if os.path.isdir(inclusi): shutil.copytree(inclusi, os.path.join(dove, 'Lib', 'site-packages'), dirs_exist_ok=True, copy_function=_file)
    r = subprocess.run([py, '-I', '-B', '-c', 'import numpy, cv2, PIL, onnxruntime, rapidocr, webview, clr_loader, win32api'], capture_output=True, text=True, env=env, cwd=dove)
    if r.returncode: print(r.stderr[-600:], file=sys.stderr); raise SystemExit(2)
    with open(os.path.join(dove, SEGNO), 'w', encoding='ascii') as fh: fh.write(impronta())


if __name__ == '__main__':
    if sys.argv[1:] == ['va']: sys.exit(0 if va() else 1)
    if len(sys.argv) == 3 and sys.argv[1] == 'prepara':
        d = os.path.abspath(sys.argv[2])
        try: copia(d); librerie(d)
        except OSError as e: print(e, file=sys.stderr); sys.exit(3)
        sys.exit(0)
    if len(sys.argv) == 3 and sys.argv[1] == 'pronto':                    # quello della versione di prima ha gia' tutto?
        try:
            with open(os.path.join(sys.argv[2], SEGNO), encoding='ascii') as fh: sys.exit(0 if fh.read().strip() == impronta() else 1)
        except OSError: sys.exit(1)
    print(__doc__); sys.exit(2)
