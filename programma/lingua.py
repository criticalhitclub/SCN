"""SCN - (5.32) la lingua scelta con la bandierina (lingua.txt accanto al programma): serve alla schermata di avvio e ai nomi di
FOLDER. Finche' non la si sceglie SCN e' in inglese (non si guarda la lingua del sistema).
Dalla proposta di TheTartalex (vedi CREDITS.txt), adattato."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, 'lingua.txt')
LINGUE = ('en', 'it', 'fr', 'es', 'de')


def _nota(x):
    x = str(x or '')[:2].lower()
    return x if x in LINGUE else ''


def scelta():
    try:
        with open(FILE, encoding='ascii') as fh: return _nota(fh.read().strip())
    except (OSError, ValueError): return ''


def scegli(x):
    if not _nota(x): return
    with open(FILE + '.nuovo', 'w', encoding='ascii') as fh: fh.write(_nota(x))
    os.replace(FILE + '.nuovo', FILE)


def attuale(): return scelta() or 'en'
