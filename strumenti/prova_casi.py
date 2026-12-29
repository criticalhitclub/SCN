"""SCN - PROVA SUI CASI (strumento di sviluppo, non serve per usare il programma).

Ogni gruppo di scansioni difficili che arriva diventa un caso fisso: _casi/<gruppo>/grezze/*_<dpi>.png piu' attesi.json
con le misure giuste (taglio e rettangolo pieno del JPEG). Questa prova rifa' lo scontorno di tutti i casi col motore di
adesso e dice cosa e' cambiato: cosi' ogni modifica si controlla sull'archivio (prova_archivio.py) E sui casi.
Regola: si aggiunge e si migliora, non si peggiora niente.

  python strumenti/prova_casi.py            -> _vecchi/_prova_casi/riepilogo.txt
"""
import sys, os, json, glob, time
from dove import PROG, RADICE   # (5.34)
sys.path.insert(0, PROG)
OUT = os.path.join(RADICE, '_vecchi', '_prova_casi')
TOL_MM = 1.0


def main():
    import numpy as np, cv2, core, engine, upath
    os.makedirs(OUT, exist_ok=True)
    righe, peggio, meglio = [], 0, 0
    for att_p in sorted(glob.glob(os.path.join(RADICE, '_casi', '*', 'attesi.json'))):
        att = json.load(open(att_p, encoding='utf-8')); d = os.path.dirname(att_p)
        righe.append(f"== {att.get('gruppo')}  ({att.get('fonte', '')})")
        for n, a in att['casi'].items():
            dpi = float(n.rsplit('_', 1)[1]); t = time.time()
            raw = upath.imread(os.path.join(d, 'grezze', n + '.png'))
            try:
                prior, bg, con, how = core._recut_prior(raw, dpi)
                g, al, ang = engine.straighten_and_cut(raw, dpi, prior, bg, con)
                ys, xs = np.where(al > 127)
                cut = [(ys.max() - ys.min() + 1) / dpi * 25.4, (xs.max() - xs.min() + 1) / dpi * 25.4]
                fr = engine.full_rect(g, al, dpi, border=att.get('bordo_stampa', False))
                full = [(fr[1] - fr[0]) / dpi * 25.4, (fr[3] - fr[2]) / dpi * 25.4] if fr else None
                dc = max(abs(cut[0] - a['taglio_mm'][0]), abs(cut[1] - a['taglio_mm'][1]))
                df = max(abs(full[0] - a['pieno_mm'][0]), abs(full[1] - a['pieno_mm'][1])) if full else 99
                ok = dc <= TOL_MM and df <= TOL_MM
                if a.get('da_migliorare'):
                    esito = 'RISOLTO DAL MOTORE (aggiorna attesi: da_migliorare=false)' if ok else 'da migliorare (come prima)'
                    meglio += ok
                else:
                    esito = 'ok' if ok else 'CAMBIATO'
                    peggio += not ok
                righe.append(f"  {n:28s} {esito:12s} taglio {cut[0]:.1f}x{cut[1]:.1f} (atteso {a['taglio_mm'][0]}x{a['taglio_mm'][1]})"
                             f"  pieno {'%.1fx%.1f' % tuple(full) if full else '-'} (atteso {a['pieno_mm'][0]}x{a['pieno_mm'][1]})  {time.time() - t:.0f}s")
            except Exception as e:
                peggio += 1; righe.append(f'  {n:28s} ERRORE {e}')
    righe.insert(0, f'PROVA SUI CASI: {peggio} cambiati/errori, {meglio} casi difficili risolti dal motore\n')
    open(os.path.join(OUT, 'riepilogo.txt'), 'w', encoding='utf-8').write('\n'.join(righe) + '\n')
    print('\n'.join(righe))


if __name__ == '__main__':
    main()
