"""SCN - (5.34) CREA L'ANIMAZIONE DELLA SCHERMATA DI CARICAMENTO (strumento di sviluppo, non serve per usare il programma).

Prende un'animazione fatta con SCN e la mette dentro splash.html, fra i due commenti <!-- ANIMAZIONE --> e <!-- /ANIMAZIONE -->.
Il resto della pagina non si tocca. Si rilancia quando i disegni cambiano (per esempio scansionati di nuovo a 600 dpi):

  python strumenti/crea_splash.py "<archivio>/animations/Animation 2"            la cartella dell'animazione (quella con anim.json)
  python strumenti/crea_splash.py "<archivio>/export/SCN_ANIMATION"              oppure una sequenza PNG esportata da SCN (con --fps se non e' 12)

  --in a.html b.html   le pagine da cambiare (se no programma/splash.html). Le varianti: --in strumenti/splash_varianti/*.html
  --fps 12             fotogrammi al secondo (dalla cartella si legge da solo)
  --lato 480           lato massimo di un fotogramma, in pixel: mai ingrandito. 480 basta per 28 vmin su uno schermo a 2x
  --belli 36-4,18-30   i fotogrammi (dal numero 1) su cui l'animazione puo' lasciare il posto all'app: la palla e il logo fatto
  --fermo 29           il fotogramma fermo: per chi ha chiesto meno movimento, e quando il motore non parte
  --peso 700           quanto puo' pesare l'immagine scritta nella pagina, in migliaia di caratteri: prima scende la qualita' (92..72), poi il lato
Senza --belli e --fermo restano quelli di prima se il numero dei fotogrammi e' lo stesso; se no vanno detti.

La cartella passa dall'esportazione vera di SCN, in un archivio provvisorio: quella data si legge soltanto. Il disegno non si ritocca:
si rimpicciolisce se serve e si comprime. Un solo foglio WebP (grigio e trasparenza) coi fotogrammi in fila, senza doppioni: il tempo
lo tiene lo script della pagina, uguale in WebView2, WKWebView e WebKitGTK. Servono Pillow, numpy e, per la cartella, quello che serve a SCN."""
import argparse, base64, glob, io, json, os, re, shutil, subprocess, sys, tempfile
from dove import PROG
import numpy as np
from PIL import Image

APRE, CHIUDE = '<!-- ANIMAZIONE -->', '<!-- /ANIMAZIONE -->'
MASSIMO = 1_000_000            # caratteri di tutta la pagina: WebView2 non accetta come testo piu' di 2 MB, e un carattere puo' contare due byte
ESPORTA = """import sys, os, json
sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
import core, animazione as A
assert os.path.realpath(core.OUT).startswith(os.path.realpath(os.path.dirname(sys.argv[1])))     # l'archivio provvisorio, mai quello vero
import shutil; d = os.path.join(A.radice(), 'splash'); shutil.copytree(sys.argv[2], d, copy_function=shutil.copyfile)
for c, _, ff in os.walk(d):
    os.chmod(c, 0o700)
    for f in ff: os.chmod(os.path.join(c, f), 0o600)
p = os.path.join(d, 'anim.json'); a = json.load(open(p, encoding='utf-8')); a['sfondo'] = None; a['esp'] = dict(a.get('esp') or {}, fmts=['png'], lato=0, nome='splash')
json.dump(a, open(p, 'w', encoding='utf-8')); r = A.esporta('splash')[0]; print('FATTO', os.path.join(core.OUT, 'export', r['file']))
"""


def da_cartella(d, tmp):
    """la cartella di un'animazione -> (cartella dei PNG, fps), con l'esportazione di SCN dentro tmp"""
    prog = os.path.join(tmp, 'programma')
    shutil.copytree(PROG, prog, ignore=shutil.ignore_patterns('SCANS', 'SCANSIONI', '__pycache__', 'python', 'py32', 'cartella*', '.finestra*', '*.log', 'log.txt'))
    r = subprocess.run([sys.executable, '-B', '-c', ESPORTA, prog, os.path.abspath(d)], capture_output=True, text=True, cwd=prog)
    m = re.search(r'^FATTO (.+)$', r.stdout, re.M)
    if not m: sys.exit('SCN did not export the animation:\n' + (r.stderr or r.stdout)[-2000:])
    with open(os.path.join(d, 'anim.json'), encoding='utf-8') as f: return m.group(1), float(json.load(f).get('fps') or 12)


def leggi(d):
    """i PNG in ordine di nome, tutti grandi uguali (centrati) -> immagini e il loro lato"""
    pp = sorted(glob.glob(os.path.join(glob.escape(d), '*.png')))
    if not pp: sys.exit(f'No PNG files in {d}')
    ff = [Image.open(p).convert('RGBA') for p in pp]; L = max(max(f.size) for f in ff); o = []
    for f in ff:
        q = Image.new('RGBA', (L, L)); q.paste(f, ((L - f.width) // 2, (L - f.height) // 2)); o.append(q)
    return o, L


def grandi(ff, lato):
    """gli stessi, grandi lato -> grigio e trasparenza"""
    o = []
    for q in ff:
        if q.width != lato: q = q.convert('RGBa').resize((lato, lato), Image.LANCZOS).convert('RGBA')
        a = q.getchannel('A'); g = q.convert('L'); g.paste(0, mask=a.point(lambda v: 255 * (v == 0))); o.append(np.dstack([g, a]))
    return o


def foglio(ff):
    """i fotogrammi diversi in un foglio quasi quadrato, ognuno con un pixel vuoto intorno -> (immagine, colonne, giro)"""
    diversi, giro = [], []
    for f in ff:
        k = next((i for i, g in enumerate(diversi) if np.array_equal(f, g)), None)
        if k is None: k = len(diversi); diversi.append(f)
        giro.append(k)
    col = int(np.ceil(len(diversi) ** .5)); p = ff[0].shape[0] + 2; o = np.zeros((-(-len(diversi) // col) * p, col * p, 2), np.uint8)
    for i, f in enumerate(diversi): y, x = i // col * p + 1, i % col * p + 1; o[y:y + p - 2, x:x + p - 2] = f
    return Image.fromarray(o, 'LA').convert('RGBA'), col, giro


def comprimi(im, peso):
    for q in range(92, 71, -4):
        b = io.BytesIO(); im.save(b, 'WEBP', quality=q, alpha_quality=90, method=6); t = base64.b64encode(b.getvalue()).decode()
        if len(t) <= peso * 1000: return t, q
    return None, 0


def numeri(t, n):
    """'36-4,18-30' -> [[35, 3], [17, 29]] (da zero; un tratto puo' passare dalla fine all'inizio)"""
    o = []
    for x in t.split(','):
        m = re.fullmatch(r'\s*(\d+)(?:-(\d+))?\s*', x)
        a, b = (int(m.group(1)), int(m.group(2) or m.group(1))) if m else (0, 0)
        if not (1 <= a <= n and 1 <= b <= n): sys.exit(f'Frames go from 1 to {n}: {t}')
        o.append([a - 1, b - 1])
    return o


def dentro(testo):
    """dove sta il pezzo, e che cosa diceva quello di prima"""
    a, b = testo.find(APRE), testo.find(CHIUDE)
    if a < 0 or b < a: return None
    m = re.search(r'window\.ANIM=(\{.*?\});', testo[a:b], re.S)
    return a + len(APRE), b, (json.loads(m.group(1)) if m else {})


def main():
    p = argparse.ArgumentParser(description='Puts an SCN animation into the loading screen'); p.add_argument('sorgente'); p.add_argument('--in', dest='pagine', nargs='+', default=[os.path.join(PROG, 'splash.html')])
    p.add_argument('--fps', type=float); p.add_argument('--lato', type=int, default=480); p.add_argument('--belli'); p.add_argument('--fermo', type=int); p.add_argument('--peso', type=int, default=700); o = p.parse_args()
    testi = {}
    for f in o.pagine:
        with open(f, encoding='utf-8', newline='') as h: testi[f] = h.read()
        if not dentro(testi[f]): sys.exit(f'{f}: the comments {APRE} and {CHIUDE} are missing')
    tmp = tempfile.mkdtemp(prefix='scn_splash_')
    try:
        d, fps = da_cartella(o.sorgente, tmp) if os.path.isfile(os.path.join(o.sorgente, 'anim.json')) else (o.sorgente, 12.0)
        ff, L = leggi(d)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    fps = o.fps or fps; n = len(ff); lato = min(L, o.lato); t = None
    while not t:
        if lato < 200: sys.exit(f'It does not fit in {o.peso} thousand characters')
        im, col, giro = foglio(grandi(ff, lato)); t, q = comprimi(im, o.peso); piu = lato; lato = int(lato * .92)
    lato = piu
    fuori = {}
    for f, s in testi.items():
        a, b, era = dentro(s); era = era if len(era.get('giro') or []) == n else {}
        belli = numeri(o.belli, n) if o.belli else era.get('belli'); fermo = numeri(str(o.fermo), n)[0][0] if o.fermo else era.get('fermo')
        if belli is None or fermo is None: sys.exit(f'{f}: {n} frames, not as many as before: --belli and --fermo are needed')
        v = json.dumps(dict(fps=round(fps, 3), lato=lato, col=col, giro=giro, belli=belli, fermo=fermo), separators=(',', ':'))
        s = s[:a] + f'\n<script>window.ANIM={v};\nwindow.ANIM.src="data:image/webp;base64,{t}";</script>\n' + s[b:]
        if len(s) > MASSIMO: sys.exit(f'{f}: {len(s)} characters, more than {MASSIMO}: the Windows window may refuse it. Use a smaller --peso')
        fuori[f] = s
    for f, s in fuori.items():
        with open(f + '.tmp', 'w', encoding='utf-8', newline='') as h: h.write(s)
        os.replace(f + '.tmp', f); print(f'{f}: {len(s.encode("utf-8")) / 1000:.0f} kB')
    print(f'{n} frames ({len(set(giro))} different) at {fps:g} fps, {L} px -> {lato} px, WebP quality {q}, {len(t) / 1000:.0f} kB in the page')


if __name__ == '__main__': main()
