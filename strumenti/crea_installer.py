"""SCN - (5.34) gli installer per Windows, dallo zip di crea_pacchetto.py.

    python strumenti/crea_installer.py SCN_5.34_win64.zip [--uscita cartella]

Ne fa due, con NSIS (makensis, https://nsis.sourceforge.io, anche su Linux: apt install nsis):
    SCN_<versione>_win64_setup.exe         completo: tutto dentro, niente internet
    SCN_<versione>_win64_light_setup.exe   leggero: usa una copia del Python del computer (3.12-3.14 a 64 bit) o lo
                                           scarica, e scarica le librerie; la rete del verso la prende SCN dopo
Il numero di versione e' quello di server.py dentro lo zip. Se cambiano le librerie del pacchetto: strumenti/librerie_windows.py."""
import os, re, sys, shutil, hashlib, zipfile, tempfile, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SENZA = ('programma/modelli/resnet50_imagenet.onnx', 'programma/python/')        # nel leggero
MAI = ('programma/python/Scripts/',)


def makensis():
    for p in (shutil.which('makensis'), r'C:\Program Files (x86)\NSIS\makensis.exe', r'C:\Program Files\NSIS\makensis.exe'):
        if p and os.path.exists(p): return p
    raise SystemExit('manca NSIS (makensis): https://nsis.sourceforge.io')


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''): h.update(b)
    return h.hexdigest()


def scompatta(zp, dove, leggero):
    """la cartella SCN dello zip in dove, con le date (la copia di chi usa SCN si aggiorna guardando quelle)"""
    import time
    n = 0; prese = ()
    if leggero:                                      # quello che serve per farsi il Python (python_leggero.py)
        with open(os.path.join(HERE, 'installer', 'librerie.txt'), encoding='ascii') as fh: r = next(l for l in fh if l.startswith('# SENZA:'))
        prese = tuple(x.lower() for x in r[8:].split())
    with zipfile.ZipFile(zp) as z:
        for i in z.infolist():
            if i.is_dir(): continue
            if not i.filename.startswith('SCN/') or '..' in i.filename.split('/'): raise SystemExit('non e\' lo zip di SCN: ' + i.filename)
            rel = i.filename[4:]
            sp = 'programma/python/Lib/site-packages/'
            if leggero and rel.startswith(sp) and rel[len(sp):].split('/')[0].split('-')[0].lower() in prese + (('clr.py',) if 'pythonnet' in prese else ()): rel = 'python_inclusi/' + rel[len(sp):]
            elif rel.startswith(MAI) or leggero and rel.startswith(SENZA): continue
            d = os.path.join(dove, *rel.split('/')); os.makedirs(os.path.dirname(d), exist_ok=True)
            with z.open(i) as a, open(d, 'wb') as b: shutil.copyfileobj(a, b, 1 << 20)
            t = time.mktime(i.date_time + (0, 0, -1)); os.utime(d, (t, t)); n += 1
    return n


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    if not a: print(__doc__); return 2
    zp = os.path.abspath(a[0]); usc = os.path.abspath(sys.argv[sys.argv.index('--uscita') + 1]) if '--uscita' in sys.argv else os.path.dirname(zp)
    if '--uscita' in sys.argv: zp = os.path.abspath(next(x for x in a if os.path.abspath(x) != usc))
    mk = makensis(); fatti = []
    for leggero in (True, False):
        if leggero and '--solo-completo' in sys.argv or not leggero and '--solo-leggero' in sys.argv: continue
        with tempfile.TemporaryDirectory(prefix='scn_setup_', dir=usc) as tmp:
            n = scompatta(zp, tmp, leggero)
            with open(os.path.join(tmp, 'programma', 'server.py'), encoding='utf-8') as fh: ver = re.search(r"^VERSION = '([\d.]+)'", fh.read(), re.M).group(1)
            exe = os.path.join(usc, f'SCN_{ver}_win64{"_light" if leggero else ""}_setup.exe')
            v = (ver + '.0.0').split('.'); v2 = '.'.join(v[:2])
            cmd = [mk, '-V2', '-INPUTCHARSET', 'UTF8', f'-DVERSIONE={v2}', f'-DPAYLOAD={tmp}', f'-DUSCITA={exe}']
            print(f'{os.path.basename(exe)}: {n} file…', flush=True)
            r = subprocess.run(cmd + (['-DLIGHT'] if leggero else []) + (['-DVELOCE'] if '--veloce' in sys.argv else []) + [os.path.join(HERE, 'installer', 'scn.nsi')], cwd=os.path.join(HERE, 'installer'))
            if r.returncode: raise SystemExit('NSIS non riuscito')
        print(f'   {os.path.getsize(exe) / 1e6:.0f} MB'); fatti.append(exe)
    for f in fatti: print(f'{sha(f)}  {os.path.basename(f)}')
    return 0


if __name__ == '__main__': sys.exit(main())
