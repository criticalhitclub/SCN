"""SCN - PROVA DEL TIPO SCELTO NELLA FINESTRA RECUT (5.33) (strumento di sviluppo, non serve per usare il programma).

Una stampa finta fatta qui, nessuna foto vera; il programma si copia in una cartella provvisoria e si prova li'.
Controlla che il tipo scelto ADESSO nella finestra RECUT vinca su quello rimasto nelle regolazioni del laboratorio
(prima restava quello vecchio, senza dirlo), che le altre regolazioni restino, che un taglio messo a mano non si tocchi
e che la nota sulla scheda dica quello che il motore ha fatto davvero.

  python strumenti/prova_recut_tipo.py        esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile
from dove import PROG as ROOT   # (5.34)
TMP = tempfile.mkdtemp(prefix='scn_recut_tipo_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np, cv2
import core, engine, layout as LY
KO = []


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def stampa(name, dpi=300):
    """una stampa finita con la sua grezza: un rettangolo con dentro un disegno, sul coperchio bianco"""
    for d in (core.DIR_PRONTE, core.DIR_GREZZE): os.makedirs(d, exist_ok=True)
    r = np.random.default_rng(7); s = cv2.GaussianBlur(r.random((45, 60, 3)).astype(np.float32), (0, 0), 1.2)
    s = cv2.resize(s, (1200, 900), interpolation=cv2.INTER_CUBIC); s = (s - s.min()) / (s.max() - s.min())
    g = (np.clip(s * .75 + .05, 0, 1) * 255).astype(np.uint8); a = np.full(g.shape[:2], 255, np.uint8)
    raw = np.full((1200, 1500, 3), 250, np.uint8); raw[150:1050, 150:1350] = g
    raw = np.clip(raw + np.random.default_rng(1).normal(0, 1.2, raw.shape), 0, 255).astype(np.uint8)
    engine.save_png(os.path.join(core.DIR_GREZZE, LY.raw_name(name)), raw, np.full(raw.shape[:2], 255, np.uint8), dpi)
    engine.save_png(os.path.join(core.DIR_PRONTE, name + '.png'), g, a, dpi)


def prova():
    n = 'CS_0001'; stampa(n); tipo = lambda: core.tipi_load().get(n) or {}; lab = lambda: core.tagli_load().get(n) or {}
    print('1. una foto con un tipo e un margine messi nel laboratorio')
    core.tagli_set(n, {'tipo': 'dritta', 'margine': 1.0})
    r = core.recut_apply(n)
    ok('RECUT senza scegliere niente: resta il tipo del laboratorio', r.get('ok') and tipo().get('chiesto') == 'dritta' and lab().get('tipo') == 'dritta', r.get('note') or r.get('error'))
    r = core.recut_apply(n, 'poligono', ora=True)
    ok('tipo scelto adesso: vince, e resta scritto nelle regolazioni della foto', r.get('ok') and tipo().get('chiesto') == 'poligono' and lab().get('tipo') == 'poligono', f"{tipo().get('chiesto')} / {lab().get('tipo')}")
    ok('le altre regolazioni restano (margine)', lab().get('margine') == 1.0, lab().get('margine'))
    r = core.recut_apply(n)
    ok('RECUT dopo, senza scegliere: resta quello scelto, non torna quello vecchio', r.get('ok') and tipo().get('chiesto') == 'poligono', tipo().get('chiesto'))
    r = core.recut_apply(n, 'auto', ora=True)
    ok('AUTO scelto adesso: decide SCN, il margine resta', r.get('ok') and 'chiesto' not in tipo() and lab().get('tipo') == 'auto' and lab().get('margine') == 1.0, f"{tipo()} / {lab().get('tipo')}")
    r = core.recut_apply(n)
    ok('RECUT dopo: resta AUTO', r.get('ok') and 'chiesto' not in tipo(), tipo())
    print('2. un taglio messo a mano non si tocca')
    core.tagli_set(n, {'tipo': 'manuale', 'rett': [750, 600, 1180, 880, 0]})
    r = core.recut_apply(n, 'auto')                       # cosi' lo chiama il laboratorio quando salva un rettangolo a mano
    ok('salvato dal laboratorio: tagliata a mano', r.get('ok') and tipo().get('tipo') == 'rettangolo' and abs(r['mm'][0] - 1180 / 300 * 25.4) < 1, f"{tipo().get('tipo')} {r.get('mm')} {r.get('error', '')}")
    r = core.recut_apply(n, 'dritta', ora=True)
    ok('finestra RECUT con un tipo: il taglio a mano resta', r.get('ok') and tipo().get('tipo') == 'rettangolo' and lab().get('tipo') == 'manuale' and abs(r['mm'][0] - 1180 / 300 * 25.4) < 1, f"{tipo().get('tipo')} {r.get('mm')}")
    ok('...e la nota lo dice', 'cut placed by hand in the cut lab: kept' in (r.get('note') or ''), r.get('note'))
    print('3. un tipo che su questa foto non riesce')
    core.tagli_set(n, None)
    r = core.recut_apply(n, 'ovale', ora=True); t = tipo()
    ok('ovale su una stampa rettangolare: non riuscito, tagliata lo stesso', r.get('ok') and t.get('chiesto') == 'ovale' and t.get('riuscito') is False, t)
    ok('la nota porta le parole del motore, non un codice', r.get('warn') and t.get('dettaglio') and t['dettaglio'] in r['note'] and 'oval edge not found' in r['note'], r.get('note'))


if __name__ == '__main__':
    try: prova()
    finally:
        os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
    print('\n' + ('TUTTO A POSTO' if not KO else 'NON PASSANO: ' + ' | '.join(KO)))
    sys.exit(1 if KO else 0)
