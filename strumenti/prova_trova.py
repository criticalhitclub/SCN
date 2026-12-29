"""SCN - PROVA DI griglia.trova SENZA CROCETTE: i riquadri e i disegni (5.34) (strumento di sviluppo, non serve per usare il programma).

Che cosa e' vero e che cosa e' fatto dal programma:
  VERO       i due fogli di disegni a pennarello con le crocette (150 dpi), le fotografie e il vetro di /tmp/demo/foto
  RITOCCATO  gli stessi due fogli con crocette, numeri e testata coperti col colore della carta; con riquadri tracciati sopra; girati; ingranditi e
             rimpiccioliti. I disegni e la carta restano quelli veri, le righe no: un modulo stampato e scansionato davvero qui NON c'e'
  FINTO      disegni veri sparsi a caso su carta bianca, un disegno solo, pagine di scrittura (segni, non lettere), carta a quadretti, stampe in fila sul coperchio
Niente server, niente rete.

  python strumenti/prova_trova.py [cartella per le immagini]        esce con 1 se una prova non passa"""
import sys, os, glob, time
from dove import PROG as ROOT
sys.dont_write_bytecode = True; sys.path.insert(0, ROOT); KO = []; TEMPI = []
import numpy as np, cv2
import griglia as GR
D = 150; SHOT = sys.argv[1] if len(sys.argv) > 1 else ''; NOMI = ('/tmp/griglia/foglio_3x4_vero.png', '/tmp/griglia/foglio_2di4_vero.jpg')
for f in NOMI:
    if not os.path.isfile(f): print('manca il foglio vero: ' + f); raise SystemExit(1)
VERI = [cv2.imread(f) for f in NOMI]; CARTA = (250, 250, 250)


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


def trova(im, dpi=D):
    t0 = time.time(); t = GR.trova(im, dpi); TEMPI.append((time.time() - t0, im.shape[0] * im.shape[1] / 1e6)); return t


def dice(t): return t['perche'] or f"{t['come']} {t['g']['c']} x {t['g']['r']}, {t['g']['a']:+.2f} gradi, {TEMPI[-1][0]:.2f} s"
def storto(im, a): h, w = im.shape[:2]; return cv2.warpAffine(im, cv2.getRotationMatrix2D((w / 2, h / 2), -a, 1), (w, h), flags=cv2.INTER_LANCZOS4, borderValue=CARTA) if a else im
def scala(im, d): return im if d == D else cv2.resize(im, None, fx=d / D, fy=d / D, interpolation=cv2.INTER_AREA if d < D else cv2.INTER_CUBIC)
def disegno(im): b, g, r = (im[..., i].astype(int) for i in range(3)); return (np.minimum(g, r) < 150) & (b - g > 25)              # il pennarello e' blu


def cancella(im):
    """via crocette, numeri e testata: i segni piccoli e grigi, col colore della carta li' attorno"""
    n, L, S, _ = cv2.connectedComponentsWithStats(cv2.dilate((im.min(2) < 215).astype(np.uint8), np.ones((3, 3), np.uint8)), connectivity=8); via = np.zeros(im.shape[:2], np.uint8)
    for i in range(1, n):
        x, y, w, h, _ = S[i]
        if max(w, h) > (400 if y < 90 else 45): continue
        q = L[y:y + h, x:x + w] == i; p = im[y:y + h, x:x + w][q]; p = p[p.min(1) <= p.min() + 40]
        if np.median(p.max(1).astype(int) - p.min(1)) < 34: via[y:y + h, x:x + w] |= q.astype(np.uint8)
    via = cv2.dilate(via, np.ones((5, 5), np.uint8)); w = ((im.min(2) > 225) & (via == 0)).astype(np.float32); fondo = cv2.blur(im.astype(np.float32) * w[..., None], (61, 61)) / np.maximum(cv2.blur(w, (61, 61)), 1e-3)[..., None]
    return np.where(via[..., None] > 0, np.rint(fondo), im).astype(np.uint8)


def riquadri(im, campo, g, spessa=2, tinta=(45, 45, 45)):
    """i bordi delle celle di una griglia, tracciati sull'immagine"""
    N = GR._nodi(campo, g); o = im.copy()
    for i in range(g['c']):
        for j in range(g['r']): cv2.polylines(o, [np.int32(np.rint((np.array([N[i, j, k] for k in (0, 1, 3, 2)]) / 25.4 * D - .5) * 16))], True, tinta, spessa, cv2.LINE_AA, 4)
    return o


# l'inchiostro di ogni disegno, contato dentro riquadri presi a occhio (pixel a 150 dpi) sui fogli veri
RIQ = [(x0, y0, x0 + 345, y1) for y0, y1 in ((100, 446), (494, 842), (887, 1234), (1280, 1630)) for x0 in (78, 445, 811)]
ATTESI = [[int(disegno(v[y0:y1, x0:x1]).sum()) for x0, y0, x1, y1 in RIQ] for v in VERI]; PULITI = [cancella(v) for v in VERI]


def celle(im, dpi, t):
    m = GR.cella(t['campo'], t['g']); px = [int(v / 25.4 * dpi / 2) * 2 for v in m]; return [GR.taglia(im, dpi, q, m, px, CARTA)[0] for q in GR.posa(im, dpi, t['campo'], t['g'])[0]]


def giuste(cc, attesi, dpi, tol):
    """ogni cella ha tutto e solo l'inchiostro del suo disegno, e niente nei 0,3 mm del bordo: ne' disegno ne' righe"""
    n = [int(disegno(c).sum()) * (D / dpi) ** 2 / a for c, a in zip(cc, attesi)]; b = 0; z = max(1, round(dpi * .012))
    for c in cc:
        for q in (c[:z], c[-z:], c[:, :z], c[:, -z:]): b += int((q.max(2) < 190).sum() + disegno(q).sum())
    return len(cc) == 12 and all(abs(v - 1) <= tol for v in n) and b == 0, f'inchiostro {min(n):.3f}..{max(n):.3f}, ai bordi {b}'


def foglio(cosa, im, dpi, come, attesi, vero=None, tol=.03):
    t = trova(im, dpi); bene = not t['perche'] and (t['come'], t['g']['c'], t['g']['r']) == (come, 3, 4)
    if bene and vero is not None: bene = abs(t['g']['a'] - vero) < (.1 if come == 'righe' else .3)
    ok(f'{cosa}: {come}, 3 x 4' + (', con l\'angolo giusto' if vero is not None else ''), bene, dice(t) + ('' if vero is None else f' (vero {vero:+.2f})'))
    if not t['perche']: ok('  ogni cella il suo disegno intero', *giuste(celle(im, dpi, t), attesi, dpi, tol)); return t


def fogli_veri():
    print('a. i fogli veri, con le crocette'); out = []
    prima = [([12.681, 15.893, 185.948, 261.982], 0.0, 4.805, 2.13, -0.506, 48), ([12.425, 15.282, 185.825, 261.987], 0.0, 4.807, 2.13, -0.512, 48)]                  # i numeri di trova prima di questo giro
    for k, (v, p) in enumerate(zip(VERI, prima)):
        t = foglio(f'foglio {k + 1}', v, D, 'croci', ATTESI[k]); out.append(t); g = t['g']
        ok('  gli stessi numeri di prima', all(abs(a - b) < .0015 for a, b in zip(t['campo'] + [g['gx'], g['gy'], g['m'], g['a']], p[0] + list(p[1:5]))) and t['n'] == p[5] == len(t['nodi']) and g['rif'] == {'campo': t['campo'], 'gx': g['gx'], 'gy': g['gy'], 'a': g['a']}, t['campo'])
    return out


def solo_disegni(C):
    print('b. solo i disegni (crocette, numeri e testata cancellati)')
    for k in (0, 1):
        ok(f'foglio {k + 1}: cancellando non si e\' toccato un disegno', abs(disegno(PULITI[k]).sum() / sum(ATTESI[k]) - 1) < .01, f'{disegno(PULITI[k]).sum()} px su {sum(ATTESI[k])}')
        for a in (0, -3, -1, 1, 3): foglio(f'foglio {k + 1}, {a:+d} gradi', storto(PULITI[k], a), D, 'disegni', ATTESI[k], C[k]['g']['a'] + a)
        for d in (100, 300): foglio(f'foglio {k + 1}, {d} dpi', scala(PULITI[k], d), d, 'disegni', ATTESI[k], C[k]['g']['a'], .05)
        t = GR._da_disegni(VERI[k], D); ok(f'foglio {k + 1} con la stampa, guardando solo i disegni', not t['perche'], t['perche']); 
        if t['perche']: continue
        bene, x = giuste(celle(VERI[k], D, t), ATTESI[k], D, .03)
        if k == 0: ok('  ogni cella il suo disegno, senza i numeri', bene, x)
        else: print('      (qui i disegni arrivano all\'altezza delle crocette: qualche punta di crocetta resta nelle celle. ' + x + ')')
    for nome, lid in (('chiaro', (232, 233, 231)), ('scuro', (150, 150, 148))):
        for a in (2.0, -4.0):
            p = PULITI[1][30:1700, 40:1210]; z = .8; h, w = p.shape[:2]; M = cv2.getRotationMatrix2D((w / 2, h / 2), -a, z); M[:, 2] += (638 - w / 2, 877 - h / 2); u = cv2.warpAffine(p, M, (1276, 1755), flags=cv2.INTER_AREA, borderValue=lid)
            t = trova(u); ok(f'foglio piu\' piccolo del vetro, coperchio {nome}, {a:+.0f} gradi: disegni, 3 x 4', not t['perche'] and (t['come'], t['g']['c'], t['g']['r']) == ('disegni', 3, 4) and abs(t['g']['a'] - a) < .8, dice(t))
            if not t['perche']: ok('  ogni cella il suo disegno intero', *giuste(celle(u, D, t), [v * z * z for v in ATTESI[1]], D, .05))
    im = PULITI[1].copy(); im[1290:1620, 470:1200] = np.median(im[1240:1290], (0, 1)); t = trova(im); ok('ultima riga a meta\' (10 disegni): 3 x 4 lo stesso', not t['perche'] and (t['g']['c'], t['g']['r'], t['n']) == (3, 4, 10), dice(t))
    im = PULITI[1].copy(); im[510:830, 470:780] = np.median(im[450:500], (0, 1)); t = trova(im); ok('un disegno manca in mezzo: niente proposta', bool(t['perche']), t['perche'])


def con_riquadri(C):
    print('c. i disegni dentro riquadri tracciati dal programma')
    for k in (0, 1):
        q = C[k]['campo']; g = dict(C[k]['g'], m=0.0); g.pop('rif'); p = GR.passo(q, g)[1] + g['gy']
        for nome, campo, gg in (('attaccati', [q[0], q[1] - g['gy'] / 2, q[2], 4 * p], dict(g, gy=0.0)), ('con lo spazio', [q[0] + 1.5, q[1], q[2] - 3, q[3]], dict(g, gx=3.0)), ('spazio solo fra le righe', q, g)):
            im = riquadri(PULITI[k], campo, gg)
            for a in ((0, -3, -1, 1, 3) if nome != 'spazio solo fra le righe' else (0,)): u = storto(im, a); t = foglio(f'foglio {k + 1}, {nome}, {a:+d} gradi', u, D, 'righe', ATTESI[k], gg['a'] + a)
            for d in (100, 300): foglio(f'foglio {k + 1}, {nome}, {d} dpi', scala(im, d), d, 'righe', ATTESI[k], gg['a'], .05)
            t = trova(im); w = [abs(a - b) for a, b in zip(t['campo'] + [t['g']['gx'], t['g']['gy']], campo + [gg['gx'], gg['gy']])] if not t['perche'] else [9]; ok('  le righe misurate dove sono state tracciate', max(w) < .15, f'{max(w):.2f} mm')
            if t['perche']: continue
            u = cv2.warpAffine(im, np.float64([[1, 0, 9], [0, 1, 14]]), im.shape[1::-1], borderValue=CARTA); u = storto(u, 1.5); P = GR.posa(u, D, t['campo'], t['g'])
            ok('  lo stesso foglio appoggiato diverso: la griglia lo segue', P[3] == 'righe' and giuste(celle(u, D, t), ATTESI[k], D, .03)[0], P[3])
            if SHOT and k: os.makedirs(SHOT, exist_ok=True); cv2.imwrite(os.path.join(SHOT, f'righe_{nome.replace(" ", "_")}.png'), im)
    Z = pezzi(); im = np.full((1200, 1276, 3), 250, np.uint8)
    for i in range(4): z = Z[18 + i]; y, x = 120 + 520 * (i // 2), 200 + 520 * (i % 2); im[y:y + z.shape[0], x:x + z.shape[1]] = z
    t = trova(im); ok('quattro disegni 2 x 2 senza riquadri', not t['perche'] and (t['come'], t['g']['c'], t['g']['r']) == ('disegni', 2, 2), dice(t))
    im = riquadri(np.full((900, 1276, 3), 250, np.uint8), [20, 30, 170, 80], {'c': 2, 'r': 1, 'gx': 6, 'gy': 0, 'm': 0, 'v': 'righe', 'a': 0}); t = trova(im); ok('due riquadri vuoti', not t['perche'] and (t['come'], t['g']['c'], t['g']['r']) == ('righe', 2, 1), dice(t))
    im = riquadri(np.full((900, 1276, 3), 250, np.uint8), [20, 30, 170, 80], {'c': 1, 'r': 1, 'gx': 0, 'gy': 0, 'm': 0, 'v': 'righe', 'a': 0}); t = trova(im); ok('un riquadro solo: niente', bool(t['perche']), t['perche'])


def pezzi():
    """i 24 disegni veri, ritagliati"""
    out = []
    for p in PULITI:
        for x0, y0, x1, y1 in RIQ: q = p[y0:y1, x0:x1]; y, x = np.nonzero(disegno(q)); out.append(q[max(0, y.min() - 4):y.max() + 5, max(0, x.min() - 4):x.max() + 5])
    return out


def sparsi(Z, rng, n, h=1755, w=1276):
    """n disegni a caso, di grandezze diverse, senza toccarsi"""
    im = np.full((h, w, 3), 250, np.uint8); R = []
    for _ in range(400):
        if len(R) == n: break
        z = Z[rng.integers(len(Z))]; f = rng.uniform(.4, 1); z = cv2.resize(z, None, fx=f, fy=f, interpolation=cv2.INTER_AREA); b, a = z.shape[:2]; x, y = rng.integers(20, w - a - 20), rng.integers(20, h - b - 20)
        if all(x > r[2] + 12 or x + a < r[0] - 12 or y > r[3] + 12 or y + b < r[1] - 12 for r in R): R.append((x, y, x + a, y + b)); im[y:y + b, x:x + a] = z
    return im


def scrittura(rng, alto, riga, unita=False, colonne=1):
    """righe di segni piccoli e scuri: parole a caso, attaccate se unita (corsivo)"""
    im = np.full((1755, 1276, 3), 250, np.uint8); L = (1276 - 200 - 60 * (colonne - 1)) // colonne
    for y in range(140, 1600, riga):
        for c in range(colonne):
            x = 100 + c * (L + 60); fine = x + L - (rng.integers(0, L // 2) if rng.random() < .2 else 0)
            while x < fine - alto * 3:
                n = int(rng.integers(2, 9)); p = [(x + int(i * alto * .7), y + int(rng.integers(0, alto))) for i in range(n + 1)]
                if unita: cv2.polylines(im, [np.int32(p)], False, (60, 40, 30), max(1, alto // 9), cv2.LINE_AA)
                else:
                    for q in p[:-1]: cv2.ellipse(im, (q[0] + alto // 4, y + alto // 2), (alto // 4, alto // 2 - 1), 0, int(rng.integers(0, 90)), int(rng.integers(200, 360)), (50, 50, 50), max(1, alto // 9), cv2.LINE_AA)
                x = p[-1][0] + int(alto * .7)
    return im


def negativi():
    print('e. quello che non e\' una griglia'); F = sorted(glob.glob('/tmp/demo/foto/*.png')); ok('le scansioni vere ci sono', len(F) >= 7, len(F)); foto = []
    for f in F: im = cv2.imread(f); t = trova(im, 100 if 'vetro' in f else 600); ok(f'{os.path.basename(f)}: niente', bool(t['perche']), t['perche']); 'vetro' in f or foto.append(im)
    v = cv2.imread(F[-1]); n = 0
    for x in (0, 380): n += sum(not GR.trova(np.ascontiguousarray(q), 100)['perche'] for q in (v[:, x:x + 470], v[:560, :], v[300:860], v[280:, :], np.rot90(v), v[:, :820]))
    ok('pezzi del vetro con le stampe in due file: niente', n == 0, f'{n} griglie su 12')
    for nome, cornice in (('a filo', 0), ('col bordo bianco', 16)):
        im = np.full((1755, 1276, 3), (236, 238, 235), np.uint8)
        for i, f in enumerate(foto): z = cv2.copyMakeBorder(cv2.resize(f[250:-350, 300:-400], (480, 340), interpolation=cv2.INTER_AREA), *[cornice] * 4, cv2.BORDER_CONSTANT, value=(215, 235, 243)); x, y = 80 + (i % 2) * 580, 90 + (i // 2) * 480; im[y:y + z.shape[0], x:x + z.shape[1]] = z
        t = trova(im); ok(f'sei stampe {nome}, in fila perfetta sul coperchio: niente', bool(t['perche']), t['perche'])
    Z = pezzi(); im = np.full((1755, 1276, 3), 250, np.uint8); z = Z[21]; im[500:500 + z.shape[0], 400:400 + z.shape[1]] = z; t = trova(im); ok('un disegno solo: niente', bool(t['perche']), t['perche'])
    t = trova(np.full((1755, 1276, 3), 250, np.uint8)); ok('foglio bianco: niente', bool(t['perche']), t['perche'])
    for n in (2, 3, 4, 5, 6, 8, 9, 12, 16):
        rng = np.random.default_rng(n); si = []
        for _ in range(60): t = GR.trova(cv2.resize(sparsi(Z, rng, n), None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), 75); t['perche'] or si.append(f"{t['come']} {t['g']['c']} x {t['g']['r']}")
        ok(f'60 fogli con {n} disegni sparsi a caso: niente', not si, ', '.join(si) or '0 griglie')
    rng = np.random.default_rng(7)
    for nome, a in (('a macchina', (14, 30)), ('su due colonne', (14, 30, False, 2)), ('su quattro colonne', (14, 30, False, 4)), ('grande, poche righe', (34, 130)), ('a mano', (30, 60, True)), ('a mano, righe larghe', (44, 110, True)), ('a mano, tre colonne', (40, 100, True, 3))):
        si = [t for t in (trova(scrittura(rng, *a)) for _ in range(6)) if not t['perche']]; t = trova(scrittura(rng, *a)); ok(f'scrittura {nome}: niente', not si and bool(t['perche']), t['perche'] or len(si))
    im = np.full((1755, 1276, 3), 250, np.uint8); im[::30] = im[:, ::30] = (205, 190, 180); t = trova(im); ok('carta a quadretti: niente', bool(t['perche']), t['perche'])
    q = riquadri(np.full((1755, 1276, 3), 250, np.uint8), [20, 20, 60, 90], {'c': 1, 'r': 1, 'gx': 0, 'gy': 0, 'm': 0, 'v': 'righe', 'a': 0}); q = riquadri(q, [95, 35, 100, 50], {'c': 1, 'r': 1, 'gx': 0, 'gy': 0, 'm': 0, 'v': 'righe', 'a': 0}); q = riquadri(q, [40, 150, 130, 80], {'c': 1, 'r': 1, 'gx': 0, 'gy': 0, 'm': 0, 'v': 'righe', 'a': 0}); t = trova(q); ok('tre riquadri diversi, sparsi: niente', bool(t['perche']), t['perche'])


def tempi(C):
    print('i tempi (da soli sul computer; se intanto gira altro, crescono)'); q = [t for t, mp in TEMPI if mp < 2.5]; g = dict(C[1]['g'], m=0.0); g.pop('rif'); print(f'      fino a 1276 x 1755, {len(q)} volte: meta\' sotto {np.median(q):.2f} s, la piu\' lenta {max(q):.2f} s')
    for nome, im in (('disegni', PULITI[1]), ('righe', riquadri(PULITI[1], C[1]['campo'], g)), ('niente', sparsi(pezzi(), np.random.default_rng(1), 12))): [trova(im) for _ in range(5)]; z = min(t for t, _ in TEMPI[-5:]); ok(f'1276 x 1755, {nome}: la migliore di 5', z < .4, f'{z:.2f} s')       # la migliore: le altre dipendono da che altro fa il computer
    for nome, im in (('disegni', PULITI[1]), ('righe', riquadri(PULITI[1], C[1]['campo'], g))): b = cv2.resize(im, None, fx=4.2, fy=4.2, interpolation=cv2.INTER_CUBIC); t = trova(b, D * 4.2); ok(f'{b.shape[0] * b.shape[1] / 1e6:.0f} megapixel: {nome}', not t['perche'] and t['come'] == nome, dice(t))


C = fogli_veri(); solo_disegni(C); con_riquadri(C); negativi(); tempi(C)
print(f'\n{len(KO)} prove non passate' + ''.join('\n  - ' + k for k in KO) if KO else '\ntutto a posto'); raise SystemExit(1 if KO else 0)
