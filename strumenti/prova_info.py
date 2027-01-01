"""SCN - PROVA DI INFO, I METADATI IPTC (5.33) (strumento di sviluppo, non serve per usare il programma).

File finti fatti qui, in una cartella provvisoria: l'archivio di chi lo lancia non si tocca. Dimostra che i campi scritti a mano
arrivano dentro PNG, JPEG e TIFF con i nomi dello standard, che i pixel non cambiano di un bit, che quello che c'era resta (anche
se l'ha scritto un altro programma), che chi non usa INFO ha i file identici a prima.

  python strumenti/prova_info.py        esce con 1 se una prova non passa"""
import sys, os, glob, shutil, tempfile, hashlib, time
from dove import PROG as ROOT   # (5.34)
TMP = tempfile.mkdtemp(prefix='scn_info_')
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
import numpy as np
from PIL import Image
import core, engine, film, iptc, copie
import layout as LY
KO = []; CUT, PELL = core.DIR_PRONTE, core.DIR_PELLICOLA


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else '')); bene or KO.append(cosa)


rng = np.random.default_rng(3); sha = lambda p: hashlib.sha1(open(p, 'rb').read()).hexdigest()
def foto(n, retro=False):
    p = os.path.join(CUT, n + '.png'); os.makedirs(CUT, exist_ok=True)
    engine.save_png(p, rng.integers(0, 255, (120, 90, 3)).astype(np.uint8), np.full((120, 90), 255, np.uint8), 300)
    engine.png_set_xmp(p, engine.xmp_packet('', (), n, source='print', digitized='2026-12-23T10:00:00')); os.utime(p, (time.time() - 60,) * 2); return p
def pixel(p):
    with Image.open(p) as i: return hashlib.sha1(np.asarray(i).tobytes()).hexdigest()
def fotogramma(n):
    os.makedirs(PELL, exist_ok=True); a = rng.integers(0, 65535, (80, 120, 3)).astype(np.uint16); t = os.path.join(PELL, n)
    film.write_tiff(t + '.tif', a, 2400, icc=b'profilo di prova'); Image.fromarray((a >> 8).astype(np.uint8)).save(t + '.jpg', quality=92, dpi=(2400, 2400))
    for e in ('.tif', '.jpg'): os.utime(t + e, (time.time() - 60,) * 2)
    return t


TUTTI = {'title': 'Nonna al mare', 'headline': 'Estate 1958', 'description': 'La nonna & lo zio <Piero> — "Rimini"\nseconda riga', 'keywords': 'mare, estate; famiglia',
         'persons': 'Anna Rossi; Piero Bianchi', 'event': 'Vacanze', 'organisations': 'Bagno 26', 'date': '27/7/1958', 'sublocation': 'Spiaggia', 'city': 'Rimini',
         'state': 'Emilia-Romagna', 'country': 'Italia', 'country_code': 'ita', 'creator': 'Studio Foto Lux', 'creator_job': 'fotografo', 'credit': 'Archivio Rossi',
         'copyright': '© 2026 Archivio Rossi', 'email': 'archivio@example.org', 'website': 'https://example.org', 'usage': 'Solo per studio', 'source': 'Fondo Rossi', 'inventory': 'FR-0012', 'physical': 'gelatina ai sali, 9×12 cm',
         'job': 'Lotto 3', 'instructions': 'maneggiare con guanti', 'writer': 'S.S.'}
ATTESI = dict(TUTTI, keywords=['mare', 'estate', 'famiglia'], persons=['Anna Rossi', 'Piero Bianchi'], organisations=['Bagno 26'], creator=['Studio Foto Lux'], date='1958-07-27', country_code='ITA')

print('stampe')
a, b, c_ = foto('CS_0001'), foto('CS_0002'), foto('CS_0003'); rt = foto(LY.front_of('CS_0001') + LY.back_suffixes()[0])
core.sync_metadata(); prima = {p: sha(p) for p in (a, b, c_, rt)}; px = pixel(a); mt = os.stat(a).st_mtime_ns
core.sync_metadata(); ok('senza campi scritti a mano nessun file cambia', all(sha(p) == h for p, h in prima.items()))
try: iptc.pulisci('date', 'ieri'); ok('una data che non si capisce si rifiuta', False)
except ValueError: ok('una data che non si capisce si rifiuta', True)
t = iptc.salva('CS_0001', TUTTI); iptc.scrivi_ora(t); v = iptc.valori(iptc.leggi_file(a))
ok('i 26 campi sono nel PNG e si rileggono uguali', v == ATTESI, {k: (v.get(k), ATTESI[k]) for k in ATTESI if v.get(k) != ATTESI[k]} or len(v))
ok('i pixel e la data del file non cambiano', pixel(a) == px and os.stat(a).st_mtime_ns == mt)
x = iptc.leggi_file(a); ok('quello che SCN scriveva gia\' resta', 'DigitalSourceType' in x and 'CreatorTool' in x)
ok('anche nella forma nuova: LocationShown, ArtworkOrObject, data di scatto', all(s in x for s in ('LocationShown', 'CountryName>Italia', 'AOSourceInvNo>FR-0012', 'AOSource>Fondo Rossi', 'CiUrlWork>https://example.org', 'DateTimeOriginal>1958-07-27T12:00:00', 'Marked>True')))
w = iptc.valori(iptc.leggi_file(rt)); ok('il retro prende autore, luogo e diritti ma non il testo del fronte', w.get('city') == 'Rimini' and w.get('copyright') and w.get('title') != 'Nonna al mare' and not w.get('description'))
ok('le altre foto non cambiano', sha(b) == prima[b] and sha(c_) == prima[c_])
core.sync_metadata(); h = sha(a); core.sync_metadata(); ok('il giro in background non lo cancella e non lo rifa\'', sha(a) == h and iptc.valori(iptc.leggi_file(a)) == ATTESI)
with Image.open(a) as i: ok('Pillow lo legge', (i.getxmp() or {}).get('xmpmeta', {}).get('RDF') is not None)

print('piu\' foto insieme, etichette')
iptc.scrivi_ora(iptc.salva('CS_0002', {'city': 'Milano', 'keywords': 'porto, notte'}, )); V = lambda p: iptc.valori(iptc.leggi_file(p))
g = iptc.info_tante(['CS_0001', 'CS_0002', 'CS_0003'])
ok('la finestra dice cosa e\' diverso', 'city' in g['misti'] and g['campi']['city'] == '' and 'headline' in g['misti'] and dict(map(tuple, g['etichette'])) == {'mare': 1, 'estate': 1, 'famiglia': 1, 'porto': 1, 'notte': 1}, g['etichette'])
com3 = sha(c_); t = iptc.salva(['CS_0001', 'CS_0002', 'CS_0003'], {'credit': 'Archivio Rossi 2'}, ['Vacanze', 'mare'], ['NOTTE']); iptc.scrivi_ora(t); v1, v2, v3 = V(a), V(b), V(c_)
ok('cambia solo il campo toccato, in tutte', len(t) == 3 and {v1['credit'], v2['credit'], v3['credit']} == {'Archivio Rossi 2'} and v2['city'] == 'Milano' and v1['city'] == 'Rimini' and 'city' not in v3 and v1['title'] == 'Nonna al mare')
ok('le etichette si aggiungono e si tolgono, le altre restano', v1['keywords'] == ['mare', 'estate', 'famiglia', 'Vacanze'] and v2['keywords'] == ['porto', 'Vacanze', 'mare'] and v3['keywords'] == ['Vacanze', 'mare'], (v1['keywords'], v2['keywords'], v3['keywords']))
ok('i suggerimenti: le piu\' usate prima', iptc.tutte_etichette()[:2] == ['mare', 'Vacanze'], iptc.tutte_etichette())
ok('niente di nuovo: nessun file', iptc.salva(['CS_0001', 'CS_0002'], {'credit': 'Archivio Rossi 2'}, ['MARE']) == [])
t = iptc.annulla(); iptc.scrivi_ora(t); ok('annulla riporta tutte com\'erano', V(a) == ATTESI and V(b)['keywords'] == ['porto', 'notte'] and not V(b).get('credit') and sha(c_) == com3 and iptc.annulla() == [])
try: iptc.salva(['CS_0001', 'CS_0002'], {'date': 'boh', 'city': 'X'}); ok('una data sbagliata non scrive niente', False)
except ValueError: ok('una data sbagliata non scrive niente', V(a)['city'] == 'Rimini' and iptc.info('CS_0002')['campi']['city'] == 'Milano')
iptc.scorda(['CS_0002']); ok('numero riusato: i campi della foto di prima non passano', iptc.impronta('CS_0002') == ''); iptc.scrivi_ora(iptc.salva('CS_0002', {'city': 'Milano'}))
i4 = dict(iptc.info('CS_0002')['campi'], city=''); iptc.scrivi_ora(iptc.salva('CS_0002', i4)); ok('un campo svuotato sparisce dal file', 'city' not in iptc.valori(iptc.leggi_file(b)))

print('scritti da un altro programma')
LR = ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core 7.0"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
      '<rdf:Description rdf:about="" xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/" photoshop:City="Torino" crs:Exposure2012="+0.35">'
      '<Iptc4xmpCore:CreatorContactInfo xmlns:Iptc4xmpCore="http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/" Iptc4xmpCore:CiTelWork="011 123" Iptc4xmpCore:CiEmailWork="vecchia@example.org"/>'
      '<Iptc4xmpExt:ArtworkOrObject xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/"><rdf:Bag><rdf:li rdf:parseType="Resource"><Iptc4xmpExt:AOCircaDateCreated>circa 1900</Iptc4xmpExt:AOCircaDateCreated></rdf:li></rdf:Bag></Iptc4xmpExt:ArtworkOrObject>'
      '<dc:description><rdf:Alt><rdf:li xml:lang="x-default">scritto in Lightroom</rdf:li></rdf:Alt></dc:description></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>')
e_ = foto('CS_0005'); engine.png_set_xmp(e_, LR); os.utime(e_, (time.time() - 30,) * 2); core.sync_metadata(); y = iptc.leggi_file(e_); vy = iptc.valori(y)
ok('SCN non lo cancella: resta tutto e si aggiunge solo quello che manca', vy.get('city') == 'Torino' and vy.get('description') == 'scritto in Lightroom' and 'crs:Exposure2012="+0.35"' in y and 'DigitalSourceType' in y, vy)
ok('la finestra lo fa vedere', iptc.info('CS_0005')['campi']['city'] == 'Torino' and 'city' in iptc.info('CS_0005')['auto'])
iptc.scrivi_ora(iptc.salva('CS_0005', dict(iptc.info('CS_0005')['campi'], country='Italia'))); y = iptc.leggi_file(e_); vy = iptc.valori(y)
ok('ci si aggiunge un campo e il resto e\' ancora li\'', vy['city'] == 'Torino' and vy['country'] == 'Italia' and vy['description'] == 'scritto in Lightroom' and 'Exposure2012' in y and 'Adobe XMP Core' in y)
iptc.scrivi_ora(iptc.salva('CS_0005', dict(iptc.info('CS_0005')['campi'], email='nuova@example.org', inventory='X-1'))); y = iptc.leggi_file(e_); vy = iptc.valori(y)
ok('nei gruppi (contatti, oggetto) cambiano solo le voci scritte: telefono e "circa 1900" restano', vy['email'] == 'nuova@example.org' and vy['inventory'] == 'X-1' and '011 123' in y and 'circa 1900' in y and 'vecchia@' not in y)
iptc.scrivi_ora(iptc.salva(['CS_0005'], {'city': 'Asti', 'credit': 'io'})); ok('sopra i dati di un altro programma', V(e_)['city'] == 'Asti'); iptc.scrivi_ora(iptc.annulla()); vy = V(e_)
ok('e annulla rimette i suoi', vy['city'] == 'Torino' and not vy.get('credit') and vy['description'] == 'scritto in Lightroom' and vy['inventory'] == 'X-1', vy)
ok('un pacchetto rotto o con entita\' non fa danni', iptc.valori('<x:xmpmeta') == {} and iptc.valori('<!DOCTYPE a [<!ENTITY b "c">]>' + LR) == {} and iptc.applica('boh', {'city': 'X'}) == 'boh')

print('copie ed esportazioni')
for fmt, e in (('jpeg', '.jpg'), ('tiff', '.tif')):
    q = os.path.join(TMP, 'copia' + e); core.export_file(a, q, fmt)
    with Image.open(q) as i:
        i.load(); ex = i.getexif(); xx = iptc.leggi_file(q); vv = iptc.valori(xx)
    ok(f'{fmt}: tutti i campi e l\'EXIF', vv.get('persons') == ATTESI['persons'] and vv.get('inventory') == 'FR-0012' and str(ex.get(0x013B)) == 'Studio Foto Lux' and ex.get_ifd(0x8769).get(0x9003) == '1958:07:27 12:00:00', (len(vv), str(ex.get(0x013B))))
core.nomi_set({'CS_0003': 'Il molo'}); core.rebuild_catalog(); n = [f for f in os.listdir(core.DIR_NOMI) if 'Il molo' in f]
ok('il nome della scheda e\' anche il titolo', iptc.valori(iptc.leggi_file(c_)).get('title') == 'Il molo')
iptc.scrivi_ora(iptc.salva('CS_0003', dict(iptc.info('CS_0003')['campi'], headline='Porto'))); ok('la copia col nome si aggiorna', bool(n) and iptc.valori(iptc.leggi_file(os.path.join(core.DIR_NOMI, n[0]))).get('headline') == 'Porto', n)

print('date di INFO anche fuori dagli anni delle foto di archivio')
for data, giorno in [('2020-07-27', '2020:07:27'), ('2020-07', '2020:07:01'), ('2020', '2020:01:01')]:
    iptc.scrivi_ora(iptc.salva('CS_0002', {'date': data}))
    for fmt, est in (('jpeg', '.jpg'), ('tiff', '.tif')):
        q = os.path.join(TMP, 'data' + est)
        core.export_file(b, q, fmt)
        with Image.open(q) as im:
            scatto = im.getexif().get_ifd(0x8769).get(0x9003)
        ok(f'{fmt}: INFO {data}, data parziale in XMP e completa in EXIF',
           V(q).get('date') == data and scatto == giorno + ' 12:00:00', scatto)

print('pellicola')
r1, r2 = fotogramma('R0001_01'), fotogramma('R0001_02'); h2 = sha(r2 + '.tif'), sha(r2 + '.jpg'); pt = film.load_raw(r1 + '.tif')[0].tobytes(); pj = pixel(r1 + '.jpg'); mt = os.stat(r1 + '.tif').st_mtime_ns
iptc.scrivi_ora(iptc.salva('R0001_01', TUTTI)); iptc.controlla()
for e in ('.tif', '.jpg'): vv = iptc.valori(iptc.leggi_file(r1 + e)); ok(f'fotogramma {e}: tutti i campi', vv == ATTESI, {k: vv.get(k) for k in ATTESI if vv.get(k) != ATTESI[k]} or '')
import colour
ok('pixel a 16 bit, dpi, profilo colore e data restano', film.load_raw(r1 + '.tif')[0].tobytes() == pt and pixel(r1 + '.jpg') == pj and film.tiff_dpi(r1 + '.tif') == 2400 and colour.read_icc(r1 + '.tif') == b'profilo di prova' and os.stat(r1 + '.tif').st_mtime_ns == mt)
with Image.open(r1 + '.jpg') as i: ok('i dpi del JPEG restano', tuple(round(float(q)) for q in i.info['dpi']) == (2400, 2400))
ok('l\'altro fotogramma non si tocca', (sha(r2 + '.tif'), sha(r2 + '.jpg')) == h2)
s = os.path.getsize(r1 + '.tif'); iptc.controlla(); ok('non si riscrive senza motivo', os.path.getsize(r1 + '.tif') == s)
fotogramma('R0001_01'); iptc.controlla(); ok('fotogramma rifatto: i campi tornano', iptc.valori(iptc.leggi_file(r1 + '.tif')).get('city') == 'Rimini' and iptc.valori(iptc.leggi_file(r1 + '.jpg')).get('city') == 'Rimini')
q = os.path.join(TMP, 'f.png'); core.export_film(r1 + '.jpg', q, 'png'); ok('anche nella copia PNG del fotogramma', iptc.valori(iptc.leggi_file(q)).get('city') == 'Rimini')
q = os.path.join(TMP, 'f8.tif'); core.export_film(r1 + '.jpg', q, 'tiff', 8); ok('e nel TIFF a 8 bit', iptc.valori(iptc.leggi_file(q)).get('city') == 'Rimini')

os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True)
print('\nINFO: ' + ('TUTTO BENE' if not KO else f'{len(KO)} NO: ' + '; '.join(KO))); sys.exit(bool(KO))
