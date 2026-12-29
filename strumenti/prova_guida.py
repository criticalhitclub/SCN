"""SCN - PROVA DEI PASSI PER SCANSIONARE COL PROGRAMMA DELLO SCANNER E DELLE COPIE DETTE (5.33) (strumento di sviluppo, non serve per usare il programma).

Tutto in una cartella provvisoria, con scanner finti: l'archivio di chi lo lancia non si tocca. Dimostra che SCN non apre piu' da solo la
cartella di arrivo (lo dice alla finestra, col motivo e i percorsi giusti), e che le copie TIFF / JPEG scritte si dicono una volta sola,
con quante sono e dove sono andate, anche quando la cartella e' quella scelta in FOLDER.

  python strumenti/prova_guida.py        esce con 1 se una prova non passa"""
import sys, os, glob, queue, shutil, tempfile
from dove import PROG as ROOT   # (5.34)
TMP = tempfile.mkdtemp(prefix='scn_guida_')
for f in glob.glob(os.path.join(ROOT, '*.py')) + [os.path.join(ROOT, 'ui.html')]: shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np
from PIL import Image
import core, copie, sane, server
KO = []; LY = core.LY; aperte = []
core.open_path = aperte.append                             # niente finestre: si segna che cosa si voleva aprire


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


def premi(backend, fai, **film):
    """uno scanner di quel tipo, un'azione del worker -> (messaggi, la guida detta)"""
    core.CFG.clear(); core.CFG.update(backend=backend, id='x', name='Finto V600'); core.FILM.update(dict(supporto='pellicola', tipo='colore'), **film)
    q = queue.Queue(); w = core.Worker(q); aperte.clear(); w.film_twain = lambda auto=False: False; fai(w)
    m = [q.get() for _ in range(q.qsize())]; return w, m, [k for t, k in m if t == 'guida_cartella']


INBOX = os.path.abspath(core.DIR_ARRIVO); SHOW = LY.display_path('inbox')
def giusta(g, motivo): return len(g) == 1 and (g[0]['motivo'], g[0]['cartella'], g[0]['percorso']) == (motivo, SHOW, INBOX) and os.path.isdir(g[0]['percorso'])


for be in ('ica', 'escl', 'cartella'):
    w, m, g = premi(be, lambda w: w.do_preview(auto=True)); s = [k['text'] for t, k in m if t == 'status']
    ok(f'pellicola con "{be}": la guida, una volta, e nessuna cartella aperta', giusta(g, 'film') and not aperte, (g, aperte))
    ok('la riga di stato resta, corta e con la cartella', len(s) == 1 and SHOW in s[0] and len(s[0]) < 130, s)

w, m, g = premi('wia', lambda w: (setattr(w, '_film_fd', (core.film_key(), False)), w.film_direct()))
ok('WIA che non accende la luce: film_nolight, nessuna cartella aperta', giusta(g, 'film_nolight') and not aperte, (g, aperte))

w, m, g = premi('twain', lambda w: w._fallback_folder(), supporto='stampe')
ok('nessun driver: nodriver, modalita\' cartella, nessuna cartella aperta', giusta(g, 'nodriver') and core.CFG['backend'] == 'cartella' and not aperte and [t for t, _ in m].count('backend_switch') == 1, (g, aperte))
ok('il messaggio di nodriver non fa aprire anche la scelta dello scanner', not any(k in core.FOLDER_FALLBACK_MSG.lower() for k in ('no scanner', 'not found', 'not responding', 'cannot see')))
w, m, g = premi('cartella', lambda w: w.do_preview(), supporto='stampe'); ok('modalita\' cartella con le stampe: solo la riga di stato', not g and not aperte and [t for t, _ in m] == ['status'])

vero = sane.available
for c_e in (True, False):
    sane.available = lambda c_e=c_e: c_e; g = premi('ica', lambda w: w.do_preview())[2]
    ok(f'driver universale {"installato" if c_e else "assente"}: la riga in piu\' {"c" if c_e and os.name != "nt" else "non c"}\'e\'', g[0]['universale'] is (c_e and os.name != 'nt'))
sane.available = vero

# ---------------------------------------------------------------- le copie: la riga di stato vera, quella del server
H = server.HUB; detti = []; vera = H.push; H.push = lambda kind, **k: detti.append(k['text']) if kind == 'status' else kind == 'guida_cartella' and detti.append(k) or None
H.on_worker('guida_cartella', g[0]); ok('il server passa la guida alla finestra', detti == [g[0]]); detti.clear()
copie.SCRITTE = H.copie_scritte; H.status, H.status_kind = 'Ready.', 'ok'
def foto(n):
    p = os.path.join(core.DIR_PRONTE, f'CS_{n:04d}.png'); Image.fromarray(np.full((60, 80, 3), n * 20, np.uint8)).save(p, dpi=(300, 300)); os.utime(p, (1.7e9 + n,) * 2)


foto(1); foto(2); foto(3); core.EXPORT['formato'] = 'tiff'; core.sync_exports([])
ex = LY.display_path('export'); ok('tre TIFF: detti una volta, con quanti e dove', detti == [f'3 TIFF copies saved in {ex}'] and len(glob.glob(core.DIR_EXPORT + '/*.tif')) == 3, detti)
core.sync_exports([]); core.sync_exports([]); ok('giri a vuoto: silenzio', len(detti) == 1, detti)
foto(4); H.busy = True; core.sync_exports([]); ok('durante un lavoro aspetta', len(detti) == 1 and H.status.startswith('3 TIFF'))
H.status = 'Done: 1 photo'; H.set_busy(False); ok('e lo aggiunge alla fine del lavoro', detti[1:] == [f'Done: 1 photo · 1 TIFF copy saved in {ex}'], detti[1:])
H.set_status('Error: x', 'err'); detti.clear(); foto(5); core.sync_exports([]); foto(6); core.sync_exports([]); ok('un errore non si copre, e la frase non si allunga', detti[-1] == f'Error: x · 1 TIFF copy saved in {ex}' and H.status_kind == 'err', detti)

H.set_status('Ready.'); detti.clear(); MIA = tempfile.mkdtemp(prefix='scn_guida_mia_'); mia = os.path.join(MIA, 'le mie & foto'); os.makedirs(mia); copie.salva({'dest': mia, 'attivo': True})
core.sync_exports([]); ok('FOLDER accesa: export non fa e non dice niente', not detti)
copie.giro(); fatte = sum(f.endswith('.tif') for _, _, F in os.walk(mia) for f in F)
ok('FOLDER accesa: si dice quella cartella', fatte == 6 and detti == [f'6 TIFF copies saved in {mia}'], (fatte, detti)); copie.giro(); ok('e il giro dopo, a vuoto, tace', len(detti) == 1, detti)
core.EXPORT['formato'] = 'jpeg'; copie.giro(); ok('formato cambiato: quelle gia\' consegnate restano, e non si dice niente', len(detti) == 1)
foto(7); foto(2); os.utime(os.path.join(core.DIR_PRONTE, 'CS_0002.png'), (1.7e9 + 99,) * 2); copie.giro(); ok('ognuna col suo formato vero: una TIFF rifatta, una JPEG nuova', len(detti) == 2 and sorted(detti[1].split(' · ')) == [f'1 {x} copy saved in {mia}' for x in ('JPEG', 'TIFF')], detti[1:])
ok('i PNG di SCN ci sono ancora tutti', len(glob.glob(core.DIR_PRONTE + '/CS_*.png')) == 7); ok('nessuna cartella aperta', not aperte, aperte)

os.chdir(ROOT); [shutil.rmtree(d, ignore_errors=True) for d in (TMP, MIA)]
print('\nTUTTO BENE' if not KO else f'\n{len(KO)} NON PASSATE: ' + ' | '.join(KO)); sys.stdout.flush(); os._exit(1 if KO else 0)
