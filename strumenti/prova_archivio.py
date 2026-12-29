"""SCN - PROVA SU TUTTO L'ARCHIVIO (strumento di sviluppo, non serve per usare il programma).

Rifa' lo scontorno di OGNI grezza (SCANS/uncut, o SCANSIONI/grezze negli archivi vecchi) con il motore di adesso
(lo stesso di RECUT) e lo confronta con la foto che c'e' gia' in SCANS/cut o SCANSIONI/pronte (quella che hai tenuto).
(5.03) cartelle e nomi dal profilo dell'archivio (layout.py, scelto da core all'import). Non tocca niente: legge e basta, scrive solo in
_vecchi/_prova_archivio:
  risultati.csv   una riga per foto: misure prima/dopo, quanto coincidono le sagome, tempo
  riepilogo.txt   quante uguali, quante quasi uguali, quante diverse, e la lista delle diverse
  peggiori/       per le foto piu' diverse: archivio | motore di adesso, affiancati (per guardarle a occhio)
  stato.txt       a che punto e' (per seguirla mentre lavora)

  python strumenti/prova_archivio.py [quante]      (senza numero: tutte)"""
import sys, os, time, json, csv, traceback
from dove import PROG, RADICE   # (5.34)
sys.path.insert(0, PROG)
OUT = os.path.join(RADICE, '_vecchi', '_prova_archivio')


def _setup():
    import cv2
    cv2.setNumThreads(1)


def _alpha_of(path):
    import numpy as np, cv2
    im = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None: return None, None
    a = im[..., 3] if im.ndim == 3 and im.shape[2] == 4 else np.full(im.shape[:2], 255, np.uint8)
    return a, im


def _iou(a, b):
    import numpy as np
    A = a > 127; B = b > 127
    u = np.logical_or(A, B).sum()
    return float(np.logical_and(A, B).sum() / u) if u else 0.0


def one(name):
    """-> dict con il confronto per una grezza"""
    import numpy as np, cv2
    import core, engine, layout as LY                     # (5.03) core sceglie il profilo, LY da' i nomi
    from collaudo import dpi_of                            # (5.34) accanto a questo file, in tutte e due le disposizioni
    t = time.time()
    r = {'nome': name}
    try:
        raw = cv2.imdecode(np.fromfile(os.path.join(core.DIR_GREZZE, LY.raw_name(name)), np.uint8), cv2.IMREAD_COLOR)
        dpi = dpi_of(name, core.DIR_GREZZE); r['dpi'] = dpi
        prior, bg, con, how = core._recut_prior(raw, dpi)
        g, a, ang = engine.straighten_and_cut(raw, dpi, prior, bg, con)
        r['tipo'] = (engine.LAST_CUT.get('tipo') or {}).get('codice') or engine.LAST_CUT.get('mode')
        v_ = engine.LAST_CUT.get('vettore') or {}
        r['nota'] = ' | '.join(x for x in (
            ('carta rimessa %d' % sum(1 for g_ in v_['carta_persa'] if str(g_[0]).startswith('carta'))) if isinstance(v_.get('carta_persa'), list) else '',
            ('coperchio tolto %s' % v_['coperchio_dentro']) if v_.get('coperchio_dentro') else '') if x)
        r['dopo_mm'] = f'{a.shape[1] / dpi * 25.4:.1f}x{a.shape[0] / dpi * 25.4:.1f}'
        pp = os.path.join(core.DIR_PRONTE, name + '.png')
        pa, pim = _alpha_of(pp) if os.path.exists(pp) else (None, None)
        if pa is None:
            r['esito'] = 'senza foto in ' + LY.DIRS['cut']; r['secondi'] = round(time.time() - t, 1); return r
        r['prima_mm'] = f'{pa.shape[1] / dpi * 25.4:.1f}x{pa.shape[0] / dpi * 25.4:.1f}'
        best, bk = -1.0, 0
        for k in range(4):                                     # la foto in archivio puo' essere stata girata
            b = np.rot90(a, k)
            if abs(b.shape[0] - pa.shape[0]) > 0.03 * pa.shape[0] or abs(b.shape[1] - pa.shape[1]) > 0.03 * pa.shape[1]: continue
            b2 = cv2.resize(b, (pa.shape[1], pa.shape[0]), interpolation=cv2.INTER_NEAREST) if b.shape != pa.shape else b
            v = _iou(b2, pa)
            if v > best: best, bk = v, k
        dmm = max(abs(np.rot90(a, bk).shape[0] - pa.shape[0]), abs(np.rot90(a, bk).shape[1] - pa.shape[1])) / dpi * 25.4
        r['coincide'] = round(best, 4) if best >= 0 else ''
        r['diff_mm'] = round(dmm, 1)
        r['esito'] = ('uguale' if best >= 0.995 and dmm <= 0.5 else 'quasi uguale' if best >= 0.98 and dmm <= 1.5
                      else 'diversa' if best >= 0 else 'misure diverse')
        if r['esito'] in ('diversa', 'misure diverse'):          # affiancate, piccole, per guardarle
            os.makedirs(os.path.join(OUT, 'peggiori'), exist_ok=True)
            def thumb(img, al):
                c = img[..., :3] if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
                if c.dtype != np.uint8: c = (c / 257).astype(np.uint8)
                bgc = np.full_like(c, 60); m = (al > 127)[..., None]
                c = np.where(m, c, bgc); s = 500 / max(c.shape[:2])
                return cv2.resize(c, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            A = thumb(pim, pa); B = thumb(np.rot90(g, bk), np.rot90(a, bk))
            H = max(A.shape[0], B.shape[0]); pad = lambda x: cv2.copyMakeBorder(x, 0, H - x.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(30, 30, 30))
            sheet = np.hstack([pad(A), np.full((H, 12, 3), 230, np.uint8), pad(B)])
            ok, buf = cv2.imencode('.jpg', sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if ok: buf.tofile(os.path.join(OUT, 'peggiori', f'{name}.jpg'))
    except Exception as e:
        r['esito'] = 'errore'; r['errore'] = repr(e)[:200]
    r['secondi'] = round(time.time() - t, 1)
    return r


def main(argv):
    import core, layout as LY                              # (5.03)
    from concurrent.futures import ProcessPoolExecutor, as_completed
    os.makedirs(OUT, exist_ok=True)
    suf = LY.raw_name('')                                  # (5.03) '_grezza.png' / '_raw.png'
    names = sorted(f[:-len(suf)] for f in os.listdir(core.DIR_GREZZE) if f.endswith(suf))
    if argv and argv[0].isdigit(): names = names[:int(argv[0])]
    workers = max(1, min(8, (os.cpu_count() or 2) - 1))
    t0 = time.time(); rows = []
    with ProcessPoolExecutor(max_workers=workers, initializer=_setup) as ex:
        futs = {ex.submit(one, n): n for n in names}
        for i, f in enumerate(as_completed(futs), 1):
            try: rows.append(f.result())
            except Exception: rows.append({'nome': futs[f], 'esito': 'errore', 'errore': traceback.format_exc()[-200:]})
            with open(os.path.join(OUT, 'stato.txt'), 'w', encoding='utf-8') as fh:
                fh.write(f'{i}/{len(names)} in {time.time() - t0:.0f} s ({workers} in parallelo)\n')
    rows.sort(key=lambda r: r['nome'])
    keys = ['nome', 'esito', 'coincide', 'diff_mm', 'prima_mm', 'dopo_mm', 'tipo', 'dpi', 'secondi', 'nota', 'errore']
    with open(os.path.join(OUT, 'risultati.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, keys, delimiter=';', extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    from collections import Counter
    c = Counter(r.get('esito') for r in rows)
    lines = [f'PROVA SU TUTTO L\'ARCHIVIO: {len(rows)} grezze in {time.time() - t0:.0f} s', ''] + \
            [f'  {k}: {v}' for k, v in c.most_common()] + ['', 'DIVERSE (archivio | motore di adesso in peggiori/):'] + \
            [f"  {r['nome']}: coincide {r.get('coincide')} · {r.get('prima_mm')} -> {r.get('dopo_mm')} mm · {r.get('tipo')}"
             for r in rows if r.get('esito') in ('diversa', 'misure diverse')] + ['', 'ERRORI:'] + \
            [f"  {r['nome']}: {r.get('errore')}" for r in rows if r.get('esito') == 'errore']
    with open(os.path.join(OUT, 'riepilogo.txt'), 'w', encoding='utf-8') as fh: fh.write('\n'.join(lines) + '\n')
    with open(os.path.join(OUT, 'stato.txt'), 'a', encoding='utf-8') as fh: fh.write('FINITO\n')
    print('\n'.join(lines[:12]))


if __name__ == '__main__':
    main(sys.argv[1:])
