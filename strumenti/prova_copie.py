"""Prove delle copie di FOLDER (copie.py) con un archivio finto in una cartella temporanea: niente di SCN viene toccato.

    python strumenti/prova_copie.py [quante storie] [seme]          (Linux o Mac; di serie 400 storie)

Ogni storia cambia a caso nomi (scambi, catene, solo maiuscole), foto, modello del nome e cartelle; chi usa SCN modifica, cancella e aggiunge
file suoi; e il giro muore prima di una operazione a caso sul disco (come se mancasse la corrente), anche piu' volte di fila. Dopo ogni
passo si confrontano i contenuti: mai perso o cambiato un file di chi usa SCN, mai persa una copia, e a giro finito tutto al suo posto.
Meta' delle storie girano su un disco come exFAT: niente collegamenti, maiuscole e minuscole uguali."""
import os, re, sys, json, time, errno, types, random, shutil, builtins, tempfile, subprocess

PROG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROG)
import copie, layout as LY

LY.use('en')
V = types.SimpleNamespace(**{n: getattr(os, n) for n in ('rename', 'replace', 'link', 'remove', 'unlink', 'rmdir', 'makedirs', 'mkdir', 'lstat', 'stat', 'fsync')}, lexists=os.path.lexists, exists=os.path.exists, isfile=os.path.isfile, isdir=os.path.isdir, islink=os.path.islink, open=builtins.open)
OK, NO = [], []


def dice(cosa, va, extra=''):
    (OK if va else NO).append(cosa); print(('  ok   ' if va else '  NO   ') + cosa + (f'  [{extra}]' if extra else ''), flush=True)


class Finto:
    """le parti di core che servono a copie.py. Una foto e' un file con dentro {"testo", "corpo"}"""
    def __init__(self, tmp):
        self.BASE = self.HERE = os.path.join(tmp, 'app'); self.OUT = os.path.join(tmp, 'SCANS'); P = lambda k: LY.path(self.OUT, k)
        self.DIR_PRONTE, self.DIR_GREZZE, self.DIR_ARRIVO, self.DIR_EXPORT, self.DIR_PELLICOLA = P('cut'), P('uncut'), P('inbox'), P('export'), P('cut_film')
        for d in (self.HERE, self.DIR_PRONTE, os.path.join(self.OUT, '.scn', 'tmp')): os.makedirs(d, exist_ok=True)
        self.EXPORT = {'formato': 'png'}; self.QUALITY = {}; self.righe = []; self.guasto = None

    def log_line(self, x): self.righe.append(x)
    def jxl_available(self): return False
    def _png_scn(self, p, full=False):
        with open(p) as fh: return json.load(fh)
    def where_when(self, a, b): return a.get('luogo', ''), '', a.get('data', ''), 'written'
    def _year(self, d): return int(d[:4]) if d[:4].isdigit() else None
    def _scan_time(self, n): return '2026-12-20T10:00:00'
    def label_full(self, a, b): return a.get('testo', '')
    def export_film(self, *a): raise RuntimeError('niente pellicola qui')

    def export_file(self, src, dst, fmt, bit=16, dpi=0):       # come quella vera: scrive in due volte accanto, poi il nome
        with open(src) as fh: t = fh.read()
        with open(dst + '.tmp', 'w') as fh: fh.write(f'{fmt}|{bit}|{dpi}|{t}'[:9]); fh.flush(); fh.write(f'{fmt}|{bit}|{dpi}|{t}'[9:])
        os.replace(dst + '.tmp', dst)


def foto(k, n, testo=None, corpo=None):
    p = os.path.join(k.DIR_PRONTE, n + '.png'); d = {}
    if os.path.exists(p):
        with open(p) as fh: d = json.load(fh)
    d.setdefault('fdeep', {}); d.setdefault('corpo', '')
    if testo is not None: d['fdeep']['testo'] = testo
    if corpo is not None: d['corpo'] = corpo
    with open(p + '.w', 'w') as fh: json.dump(d, fh)
    os.replace(p + '.w', p); foto.t += 1; os.utime(p, (foto.t, foto.t))


foto.t = 1.7e9


# ---------------------------------------------------------------- un disco come exFAT, sopra quello che c'e'
def fat(radice):
    def c_e(p):
        try: V.lstat(p); return True
        except OSError: return False

    def vero(p):
        p = os.fspath(p) if not isinstance(p, int) else p
        if isinstance(p, int) or not isinstance(p, str) or not (p + os.sep).startswith(radice + os.sep): return p
        x = radice
        for s in [s for s in p[len(radice):].split(os.sep) if s]:
            q = os.path.join(x, s)
            if not c_e(q):
                try: q = next((os.path.join(x, n) for n in os.listdir(x) if copie._k(n) == copie._k(s)), q)
                except OSError: pass
            x = q
        return x

    def su(f): return lambda p, *a, **k: f(vero(p), *a, **k)

    def ren(a, b):
        a, c = vero(a), vero(b)
        if c_e(c) and c != a and not (c_e(a) and os.path.samestat(V.stat(a), V.stat(c))): V.remove(c)
        V.rename(a, os.path.join(os.path.dirname(c), os.path.basename(b)))

    def no(*a, **k): raise PermissionError(errno.EPERM, 'niente collegamenti')
    for n in ('remove', 'unlink', 'rmdir', 'makedirs', 'mkdir', 'lstat', 'stat'): setattr(os, n, su(getattr(V, n)))
    for n in ('lexists', 'exists', 'isfile', 'isdir', 'islink'): setattr(os.path, n, su(getattr(V, n)))
    os.rename = os.replace = ren; os.link = no; builtins.open = su(V.open)


def in_disparte(k, n, disco, modo='muore', manuale=False):
    """un giro in un processo a parte che si ferma alla n-esima operazione (0 = fino in fondo) -> (finito?, errore scritto)"""
    r, w = os.pipe(); pid = os.fork()
    if not pid:
        try:
            if disco: fat(disco)
            c = [n]

            def colpo(f):
                def g(*a, **q):
                    c[0] -= 1
                    if c[0] == 0:
                        if modo == 'muore': os._exit(77)
                        if modo == 'pieno': raise OSError(errno.ENOSPC, 'No space left on device')
                        if modo == 'aperto': raise PermissionError(errno.EACCES, 'open in another program')
                    return f(*a, **q)
                return g
            for x in ('rename', 'replace', 'link', 'remove', 'unlink', 'makedirs', 'fsync'): setattr(os, x, colpo(getattr(os, x)))
            shutil.copyfile = colpo(shutil.copyfile)
            copie.STATO['errore'] = ''; copie.giro(manuale); os.write(w, json.dumps([c[0], copie.STATO['errore'], k.righe[-3:]]).encode()); os._exit(0)
        except BaseException as e: os.write(w, repr(e).encode()); os._exit(5)
    os.close(w); b = b''
    while True:
        x = os.read(r, 65536)
        if not x: break
        b += x
    os.close(r); st = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    if st == 5: raise RuntimeError('il giro e\' uscito con un errore: ' + b.decode())
    return st == 0, (json.loads(b)[1] if st == 0 else ''), (json.loads(b) if st == 0 else [0, '', []])


def tutti(d):
    """{percorso: contenuto} della cartella delle copie"""
    out = {}
    for q, _d, ff in os.walk(d):
        for f in ff:
            with open(os.path.join(q, f), encoding='utf-8') as fh: out[os.path.relpath(os.path.join(q, f), d).replace(os.sep, '/')] = fh.read()
    return out


def giusta(k, src, come):
    with open(src) as fh: t = fh.read()
    return t if come[0] == 'png' and not come[2] else f'{come[0]}|{come[1]}|{come[2]}|{t}'


TESTI = ['Anna', 'anna', 'ANNA', 'Berlin', 'Città', 'Citta\u0300', '1937', 'x' * 300, '照' * 130, 'a/b:c*', 'CON', '', 'Paul (2)', 'fine.', 'Straße']


def storia(tmp, seme):
    """-> motivo dell'errore, o ''"""
    R = random.Random(seme); casa = os.path.join(tmp, f's{seme}'); os.makedirs(casa); k = Finto(casa); copie._core = lambda: k; copie._MEM.clear()
    d = os.path.join(casa, 'copie'); os.makedirs(d); disco = d if R.random() < 0.5 else ''
    copie.PAROLE = {x: copie.PAROLE['en'] for x in copie.PAROLE}
    cfg = {'attivo': True, 'dest': d, 'nome': R.choice(['{text}', '{number} - {text}', '{text} {year}']), 'sotto': R.choice(['', '{text}', 'fisse']), 'togli': R.random() < 0.5,
           'copie': R.choice([[], [{'id': 'c1', 'fmt': 'jpeg', 'bit': 8, 'dpi': 300, 'cart': R.choice(['', 'jpg'])}]])}
    imposta = lambda **x: (cfg.update(x), copie._scrivi_json(copie._tec('folder.json'), cfg))
    imposta(); N = R.randrange(2, 7)
    for i in range(1, N + 1): foto(k, f'CS_{i:04d}', R.choice(TESTI), f'corpo {i} 0')
    if R.random() < 0.4: foto(k, 'CS_0001_back', '', 'retro')
    suoi = {}; storia_ = []; conta = 0

    K = copie._k if disco or os.path.isdir(os.path.join(casa, 'COPIE')) else (lambda x: x)               # su quel disco 'Anna/a.png' e 'anna/A.png' sono lo stesso file

    def controlla(finito, prima):
        ora = {K(p): t for p, t in tutti(d).items()}; miei = {K(p) for p in suoi}; ix = copie._indice().get(copie._norm(d), {})
        for p, t in suoi.items():
            if ora.get(K(p)) != t: return f'file di chi usa SCN perso o cambiato: {p!r}'
        for t in prima:                                        # contenuti delle copie buone di prima: ancora da qualche parte, o sostituite dalla nuova
            if t not in ora.values(): return f'copia persa: {t[:60]!r}'
        if not finito: return ''
        pl = copie.piano(copie.leggi(), ix, d); mie = [r['file'] for r in ix.values()]
        if len({copie._k(x) for x in mie}) != len(mie): return 'due copie sullo stesso file'
        for q, (src, come, segs, nm, e) in pl.items():
            r = ix.get(q)
            if not r: return f'manca {q}'
            if K(r['file']) in miei: continue
            if ora.get(K(r['file'])) != giusta(k, src, come): return f'{q}: contenuto sbagliato in {r["file"]!r}'
            b = '/'.join(segs + [nm])
            if not re.fullmatch(re.escape(b) + r'( \(\d+\))?', r['file'][:-len(e)]): return f'{q}: nome sbagliato {r["file"]!r} invece di {b!r}'
        z = [x for x in ora if x not in miei and x not in {K(m) for m in mie}]
        if z: return f'file di nessuno rimasti: {z[:3]!r}'
        return ''
    for passo in range(R.randrange(3, 8)):
        ns = sorted(f[:-4] for f in os.listdir(k.DIR_PRONTE) if re.fullmatch(r'CS_\d{4}\.png', f)); ix = copie._indice().get(copie._norm(d), {})
        for _ in range(R.randrange(0, 4)):
            a = R.choice(['scambia', 'catena', 'testo', 'corpo', 'modello', 'nuova', 'via', 'modifica', 'cancella', 'aggiunge', 'maiuscole']); storia_.append(a)
            t = {n: json.load(open(os.path.join(k.DIR_PRONTE, n + '.png')))['fdeep'].get('testo', '') for n in ns}
            if a in ('scambia', 'catena') and len(ns) > 1:
                g = R.sample(ns, 2 if a == 'scambia' else R.randrange(2, len(ns) + 1)); v = [t[n] for n in g]
                for n, x in zip(g, v[1:] + v[:1]): foto(k, n, x)
            elif a == 'testo': foto(k, R.choice(ns), R.choice(TESTI))
            elif a == 'maiuscole': n = R.choice(ns); foto(k, n, t[n].swapcase())
            elif a == 'corpo': conta += 1; foto(k, R.choice(ns), corpo=f'corpo nuovo {conta}')
            elif a == 'modello': imposta(nome=R.choice(['{text}', '{number}', '{number} - {text}', '{text} {n}']), sotto=R.choice(['', '{text}', 'altre/{n}']))
            elif a == 'nuova': N += 1; foto(k, f'CS_{N:04d}', R.choice(TESTI), f'corpo {N} 0'); ns.append(f'CS_{N:04d}')
            elif a == 'via' and len(ns) > 2: n = ns.pop(R.randrange(len(ns))); os.remove(os.path.join(k.DIR_PRONTE, n + '.png'))
            elif a in ('modifica', 'cancella', 'aggiunge'):
                ora = tutti(d); mie = sorted(x for x in ora if x not in suoi and copie.TMP not in x)
                if a == 'aggiunge':
                    p = R.choice(TESTI[:5]) + R.choice(['.png', '.jpg', ' (2).png'])
                    if copie._k(p) in {copie._k(x) for x in ora}: continue
                elif mie: p = R.choice(mie)
                else: continue
                if a == 'cancella': os.remove(os.path.join(d, p)); continue
                conta += 1; suoi[p] = f'mio {conta}' if R.random() < 0.5 else (('M' + str(conta) + ora.get(p, ''))[:len(ora.get(p, '')) or 9])       # anche della stessa misura
                with open(os.path.join(d, p), 'w', encoding='utf-8') as fh: fh.write(suoi[p])
                os.utime(os.path.join(d, p), (1.6e9 + conta, 1.6e9 + conta))
        ix = copie._indice().get(copie._norm(d), {})
        try: pl = copie.piano(copie.leggi(), ix, d)
        except OSError: pl = {}
        ora = {K(p): t for p, t in tutti(d).items()}; miei = {K(p) for p in suoi}; att = {q: giusta(k, v[0], v[1]) for q, v in pl.items()}
        buone = {ora[K(r['file'])] for q, r in ix.items() if K(r['file']) in ora and K(r['file']) not in miei and att.get(q) == ora[K(r['file'])]}
        for _ in range(R.randrange(0, 3)):
            n = R.randrange(1, 60); m = R.choice(['muore', 'muore', 'pieno', 'aperto']); storia_.append(f'{m}@{n}'); f, _e, _x = in_disparte(k, n, disco, m); interrotte[0] += not f or m != 'muore'
            e = controlla(False, buone)
            if e: return f'{e} · {storia_} · exFAT {bool(disco)}'
        if ix and not any(K(r['file']) in {K(x) for x in tutti(d)} for r in copie._indice()[copie._norm(d)].values()): f, er, _x = in_disparte(k, 0, disco, manuale=True)
        else: f, er, _x = in_disparte(k, 0, disco)
        storia_.append('giro'); e = controlla(True, buone) if f and not er else f'giro non finito: {er}'
        if e: return f'{e} · {storia_} · {_x[2]} · exFAT {bool(disco)}'
        prima = {p: os.stat(os.path.join(d, p)).st_mtime_ns for p in tutti(d)}; in_disparte(k, 0, disco)
        if {p: os.stat(os.path.join(d, p)).st_mtime_ns for p in tutti(d)} != prima: return f'un secondo giro senza novita\' ha cambiato qualcosa · {storia_}'
    shutil.rmtree(casa); return ''


interrotte = [0]


def fisse(tmp):
    """i casi del brief, uno per uno"""
    def nuovo(n, **x):
        casa = os.path.join(tmp, n); os.makedirs(casa); k = Finto(casa); copie._core = lambda: k; copie._MEM.clear(); d = os.path.join(casa, 'copie'); os.makedirs(d)
        copie._scrivi_json(copie._tec('folder.json'), dict({'attivo': True, 'dest': d, 'nome': '{text}', 'togli': True}, **x)); return k, d
    k, d = nuovo('scambio')
    for i, t in enumerate(['uno', 'due', 'tre'], 1): foto(k, f'CS_{i:04d}', t, f'corpo {i}')
    copie.giro(); a = tutti(d)
    for i, t in enumerate(['due', 'tre', 'uno'], 1): foto(k, f'CS_{i:04d}', t)
    copie.giro(); b = tutti(d); c = {p: json.loads(t)['corpo'] for p, t in b.items()}
    dice('tre foto si scambiano il nome in cerchio', set(a) == set(b) and c == {'due.png': 'corpo 1', 'tre.png': 'corpo 2', 'uno.png': 'corpo 3'}, str(c))
    k, d = nuovo('staccato')
    for i in range(1, 6): foto(k, f'CS_{i:04d}', f'f{i}', f'c{i}')
    copie.giro(); a = tutti(d); via = d + '_disco'; os.rename(d, via); copie.giro(); e1 = copie.STATO['errore']; dopo = os.path.exists(d)
    os.makedirs(d); foto(k, 'CS_0001', 'altro nome'); copie.giro(); e2 = copie.STATO['errore']; vuota = not os.listdir(d)
    os.rmdir(d); os.rename(via, d); foto(k, 'CS_0001', 'f1'); copie.giro()
    dice('disco staccato (cartella sparita): fermo, non la ricrea', 'not connected' in e1 and not dopo, e1[:70]); dice('disco staccato (cartella vuota al suo posto): fermo, non ci scrive', 'empty' in e2 and vuota, e2[:70])
    dice('disco riattaccato: tutto come prima, nessun doppione', set(tutti(d)) == set(a))
    os.rename(k.DIR_PRONTE, k.DIR_PRONTE + '_'); copie.giro(); x = tutti(d); os.makedirs(k.DIR_PRONTE); copie.giro(); y = tutti(d); os.rmdir(k.DIR_PRONTE); os.rename(k.DIR_PRONTE + '_', k.DIR_PRONTE)
    dice('archivio sparito o vuoto, con "togli" acceso: le copie restano', set(x) == set(y) == set(a))
    os.remove(copie._tec('folder_index.json')); os.remove(copie._tec('folder_index.json.prima')); copie.giro()
    dice('indice perso: riconosce le sue copie, nessun doppione', set(tutti(d)) == set(a), str(sorted(tutti(d))))
    copie.giro()
    with open(copie._tec('folder_index.json'), 'w') as fh: fh.write('{"a meta')
    copie.giro(); dice('indice rovinato a meta\': usa la copia di prima', set(tutti(d)) == set(a))
    k, d = nuovo('modificata'); foto(k, 'CS_0001', 'a', 'uno'); foto(k, 'CS_0002', 'b', 'due'); copie.giro(); p = os.path.join(d, 'a.png'); st = os.stat(p)
    with open(p, 'r+') as fh: t = fh.read(); fh.seek(0); fh.write(t.upper())
    os.utime(p, (st.st_atime, st.st_mtime)); mia = tutti(d)['a.png']; foto(k, 'CS_0001', corpo='uno bis'); os.remove(os.path.join(k.DIR_PRONTE, 'CS_0002.png')); copie.giro(); x = tutti(d)
    dice('copia ritoccata da chi usa SCN (stessa misura e stessa data): resta, la nuova accanto', x.get('a.png') == mia and 'uno bis' in x.get('a (2).png', ''), str(sorted(x)))
    k, d = nuovo('lunghi', sotto='{text}'); foto(k, 'CS_0001', '照片' * 100, 'x'); foto(k, 'CS_0002', 'é' * 300, 'y'); copie.giro()
    dice('nomi lunghissimi: accorciati, mai un errore', len(tutti(d)) == 2 and not copie.STATO['errore'], copie.STATO['errore'] or f'{max(len(os.path.basename(p).encode()) for p in tutti(d))} byte')
    foto(k, 'CS_0003', 'futuro', 'z'); os.utime(os.path.join(k.DIR_PRONTE, 'CS_0003.png'), (time.time() + 9e5,) * 2); copie.giro(); dice('foto con la data nel futuro: copiata lo stesso', len(tutti(d)) == 3)
    k, d = nuovo('pieno')
    for i in range(1, 9): foto(k, f'CS_{i:04d}', f'p{i}', 'x' * 200000)
    if subprocess.run(['mount', '-t', 'tmpfs', '-o', 'size=900k', 'tmpfs', d], capture_output=True).returncode == 0:
        try:
            copie.giro(); x = tutti(d); e = copie.STATO['errore']
            dice('disco pieno davvero (900 kB): si ferma, solo copie intere, niente resti', 0 < len(x) < 8 and 'space' in e and all(json.loads(t)['corpo'] == 'x' * 200000 for t in x.values()), f'{len(x)} copie · {e}')
            a = dict(x); foto(k, 'CS_0001', 'p2'); foto(k, 'CS_0002', 'p1'); copie.giro(); dice('disco pieno: si scambiano il nome lo stesso', len(tutti(d)) >= len(a))
        finally: subprocess.run(['umount', d])
    else: print('  --   disco pieno davvero: serve root per montare un tmpfs, saltata')


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 400; s0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1; t0 = time.time(); tmp = tempfile.mkdtemp(prefix='scn_copie_')
    try:
        fisse(tmp); male = []; print(f'\n{n} storie a caso...', flush=True)
        for s in range(s0, s0 + n):
            try: e = storia(tmp, s)
            except Exception as x: import traceback; e = traceback.format_exc()[-700:] + repr(x)
            if e: male.append((s, e)); print(f'  NO   storia {s}: {e}', flush=True)
            if len(male) > 5: break
        dice(f'{n} storie a caso, {interrotte[0]} giri interrotti o con errori di disco', not male)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f'\nCOPIE: {len(OK)} prove riuscite, {len(NO)} no · {time.time() - t0:.0f} s'); return 1 if NO else 0


if __name__ == '__main__':
    if os.name == 'nt': sys.exit('Queste prove girano su Linux o Mac.')
    sys.exit(main())
