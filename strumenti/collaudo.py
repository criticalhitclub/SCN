"""SCN - COLLAUDO DELLO SCONTORNO (strumento di sviluppo, non serve per usare il programma).

Rifa' lo scontorno di un gruppo fisso di scansioni vere partendo dalle loro grezze, col motore di adesso, e lo
confronta con il risultato di riferimento salvato. Serve a una cosa sola: sapere, a ogni modifica del motore, quali
foto escono IDENTICHE e quali CAMBIANO (e di quanto), tipo per tipo. Ogni foto segnalata come sbagliata e poi
corretta entra nel gruppo: da li' in poi non puo' piu' rompersi senza che si veda.

  python strumenti/collaudo.py registra [cartella_grezze] [nomi...]   salva i riferimenti (dopo aver controllato a occhio)
  python strumenti/collaudo.py [cartella_grezze] [nomi...]            rifa' e confronta; esce con 1 se qualcosa cambia

I riferimenti stanno in strumenti/collaudo_riferimenti.json (misure, tipo, impronta della sagoma, profilo dei lati).
Le grezze non stanno nel programma: sono le tue (SCANSIONI\\grezze). La stampa nella grezza si ritrova come fa RECUT."""
import sys, os, json, time, hashlib, re
HERE = os.path.dirname(os.path.abspath(__file__))
from dove import PROG as ROOT   # (5.34)
sys.path.insert(0, ROOT)
import numpy as np, cv2
import core, engine

REF = os.path.join(HERE, 'collaudo_riferimenti.json')


def dpi_of(name, folder):
    m = re.search(r'CS_(\d+)', name)
    try:
        import csv
        base = name.split('_retro')[0]; lato = 'retro' if '_retro' in name else 'fronte'; d = None
        with open(core.REGISTRO, encoding='utf-8-sig') as fh:
            for row in csv.reader(fh, delimiter=';'):
                if len(row) > 3 and row[1] == base and row[2] == lato: d = float(row[3])
        if d: return d
    except Exception: pass
    if m and int(m.group(1)) <= 302: return 1200.0 if int(m.group(1)) < 10 else 400.0
    return 600.0


def profile(a, n=48):
    """per ogni lato, n misure del vuoto tra il bordo della tela e la carta (px): dice DOVE e di quanto cambia un taglio"""
    A = a > 127; H, W = A.shape
    def samp(v): return [int(x) for x in v[np.linspace(0, len(v) - 1, n).astype(int)]]
    return {'alto': samp(A.argmax(0)), 'basso': samp(A[::-1].argmax(0)), 'sx': samp(A.argmax(1)), 'dx': samp(A[:, ::-1].argmax(1))}


def run(name, folder, tipo=None):
    p = os.path.join(folder, name + '_grezza.png')
    raw = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
    dpi = dpi_of(name, folder)
    prior, bg, con, how = core._recut_prior(raw, dpi)
    t = time.time()
    kw = {'tipo': tipo} if tipo else {}
    g, a, ang = engine.straighten_and_cut(raw, dpi, prior, bg, con, **kw)
    v = engine.LAST_CUT.get('vettore') or {}
    tp = engine.LAST_CUT.get('tipo') or {}
    small = cv2.resize(cv2.cvtColor(g, cv2.COLOR_BGR2GRAY), (32, 32), interpolation=cv2.INTER_AREA)
    return {'dpi': dpi, 'w': int(g.shape[1]), 'h': int(g.shape[0]), 'mm': [round(g.shape[1] / dpi * 25.4, 1), round(g.shape[0] / dpi * 25.4, 1)],
            'tipo': tp.get('codice') or v.get('taglio') or engine.LAST_CUT.get('mode'), 'esito': v.get('esito'),
            'sagoma': hashlib.md5(np.ascontiguousarray(a).tobytes()).hexdigest(), 'foto': hashlib.md5(small.tobytes()).hexdigest(),
            'lati': profile(a), 'secondi': round(time.time() - t, 1)}


def main(argv):
    rec = bool(argv and argv[0] == 'registra'); argv = argv[1:] if rec else argv
    folder = core.DIR_GREZZE
    if argv and os.path.isdir(argv[0]): folder, argv = argv[0], argv[1:]
    try: ref = json.load(open(REF, encoding='utf-8'))
    except Exception: ref = {}
    names = argv or (sorted(ref) if not rec else sorted(f[:-11] for f in os.listdir(folder) if f.endswith('_grezza.png')))
    same = changed = missing = 0; out = []
    for n in names:
        if not os.path.exists(os.path.join(folder, n + '_grezza.png')): missing += 1; continue
        try: r = run(n, folder)
        except Exception as e:
            print(f'{n}: ERRORE {e!r}', flush=True); changed += 1; continue
        if rec:
            ref[n] = r; print(f"{n}: registrata · {r['tipo']} · {r['mm'][0]}x{r['mm'][1]} mm · {r['secondi']} s", flush=True)
            json.dump(ref, open(REF, 'w', encoding='utf-8'), indent=0, sort_keys=True)
            continue
        o = ref.get(n)
        if o is None: print(f'{n}: senza riferimento ({r["tipo"]}, {r["mm"]})', flush=True); continue
        if o['sagoma'] == r['sagoma'] and o['foto'] == r['foto'] and (o['w'], o['h']) == (r['w'], r['h']):
            same += 1; continue
        changed += 1
        d = max(abs(a - b) for k in o['lati'] for a, b in zip(o['lati'][k], r['lati'][k])) if (o['w'], o['h']) == (r['w'], r['h']) else None
        out.append(f"{n}: CAMBIA · tipo {o['tipo']} -> {r['tipo']} · misure {o['mm']} -> {r['mm']} mm"
                   + (f' · bordo spostato al massimo di {d} px' if d is not None else ''))
        print(out[-1], flush=True)
    if not rec:
        print(f'COLLAUDO: {same} identiche, {changed} cambiate' + (f', {missing} senza grezza' if missing else ''), flush=True)
        return 1 if changed else 0
    print(f'riferimenti: {len(ref)} in {REF}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
