"""SCN - (5.33) strumenti/installer/librerie.txt: le librerie dell'installer leggero, con le impronte.

    python strumenti/librerie_windows.py C:\\...\\programma\\python

Prende le versioni dal Python del pacchetto completo e da PyPI gli indirizzi e gli SHA-256 dei file per Windows a 64 bit, per
Python 3.12, 3.13 e 3.14. Quelle che su PyPI hanno solo i sorgenti (pythonnet, proxy_tools) finiscono nella riga SENZA: le
mette nell'installer crea_installer.py, prese dal pacchetto completo."""
import os, sys, json, urllib.request, concurrent.futures as cf

QUI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'strumenti', 'installer', 'librerie.txt')
VER = ('312', '313', '314')


def va(nome, v):
    py, abi, pl = nome[:-4].split('-')[-3:]; py = py.split('.')
    if pl == 'any': return 'py3' in py
    if 'win_amd64' not in pl.split('.'): return False
    return f'cp{v}' in py and abi in (f'cp{v}', 'abi3', 'none') or 'py3' in py or abi == 'abi3' and any(p[:3] == 'cp3' and int(p[2:]) <= int(v) for p in py)


def una(nv):
    n, v = nv
    with urllib.request.urlopen(f'https://pypi.org/pypi/{n}/{v}/json', timeout=60) as r: f = json.load(r)['urls']
    f = [x for x in f if x['filename'].endswith('.whl') and any(va(x['filename'], q) for q in VER)]
    ok = all(any(va(x['filename'], q) for x in f) for q in VER)
    return n, v, sorted({x['digests']['sha256'] for x in f}) if ok else []


def main():
    sp = os.path.join(sys.argv[1], 'Lib', 'site-packages')
    L = sorted(tuple(d[:-10].rsplit('-', 1)) for d in os.listdir(sp) if d.endswith('.dist-info') and not d.startswith('pip-'))
    with cf.ThreadPoolExecutor(8) as ex: R = list(ex.map(una, L))
    with open(QUI, 'w', encoding='ascii', newline='\n') as fh:
        fh.write('# fatto da strumenti/librerie_windows.py: non si cambia a mano\n# SENZA: ' + ' '.join(n for n, v, h in R if not h) + '\n')
        for n, v, h in R:
            if h: fh.write(f'{n}=={v} ' + ' '.join('--hash=sha256:' + x for x in h) + '\n')
    print(len(R), 'librerie;', [n for n, v, h in R if not h], 'dal pacchetto')


if __name__ == '__main__': main()
