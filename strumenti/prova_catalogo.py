"""SCN - PROVA DEI CATALOGHI DI LIGHTROOM E LIGHTCRAFT (5.34) (strumento di sviluppo, non serve per usare il programma).

Foto finte in una cartella provvisoria. Il plug-in vero (Lua) gira qui dentro un Lightroom finto, scritto con le regole dell'SDK di Adobe: si scrive
solo dentro withWriteAccessDo, una raccolta appena fatta si usa solo dopo. Serve "pip install lupa" (Lua per Python): senza, quella parte si salta e lo
dice. LightCraft e' un programma finto che controlla la riga di comando.

  python strumenti/prova_catalogo.py        esce con 1 se una prova non passa"""
import sys, os, glob, json, time, shutil, tempfile, queue
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); TMP = os.path.realpath(tempfile.mkdtemp(prefix='scn_cat_'))
for f in glob.glob(os.path.join(ROOT, '*.py')): shutil.copy(f, TMP)
shutil.copytree(os.path.join(ROOT, 'lightroom'), os.path.join(TMP, 'lightroom')); os.chdir(TMP); sys.path.insert(0, TMP); sys.dont_write_bytecode = True
os.environ['HOME'] = os.environ['APPDATA'] = os.path.join(TMP, 'casa'); os.makedirs(os.path.join(TMP, 'casa', 'Pictures', 'Lightroom'))
import numpy as np
from PIL import Image
import core, iptc, film, colour, engine, apri_con, catalogo, layout as LY
KO = []; dette = []; catalogo.DICE[0] = lambda t, k='ok': dette.append((k, t)); W = core.Worker(queue.Queue())


def ok(cosa, bene, extra=''):
    print(('  ok  ' if bene else '  NO  ') + cosa + (f'  [{extra}]' if extra != '' else ''), flush=True); bene or KO.append(cosa)


for d in (core.DIR_PRONTE, core.DIR_PELLICOLA): os.makedirs(d, exist_ok=True)
g = np.full((60, 80, 3), 120, np.uint8); a = np.full((60, 80), 255, np.uint8); ora = time.time()
for i, (n, vecchia) in enumerate((('CS_0001', 9), ('CS_0002', 0), ('CS_0003', 0), ('CS_0003_back', 0), ('CS_0004_back_TO_CHECK', 0))): p = os.path.join(core.DIR_PRONTE, n + '.png'); W._save(p, n, g, a, 300); os.utime(p, (ora - vecchia * 86400 + i,) * 2)
t = os.path.join(core.DIR_PELLICOLA, 'R0001_01.tif'); film.write_tiff(t, np.full((60, 80, 3), 9000, np.uint16), 3200, icc=colour.icc_profile('srgb')); Image.fromarray(g).save(t[:-4] + '.jpg'); [os.utime(x, (ora - 60, ora - 60)) for x in (t, t[:-4] + '.jpg')]
iptc.salva(['CS_0002'], {'title': 'Nonna al mare', 'description': 'Rimini,\tagosto\n"1965" \\ estate', 'date': '1965-08-12', 'creator': ['Zio Aldo'], 'city': 'Rimini', 'keywords': ['mare', 'famiglia'], 'persons': ['Ada', 'Bruno']}); iptc.scrivi_ora(['CS_0002'])
print('LE FOTO'); core._scan_time = lambda n: None
ff = catalogo.foto(); ok('tutte, le nuove prima, il fotogramma dal TIFF', [f[0] for f in ff] == ['CS_0003', 'CS_0002', 'R0001_01', 'CS_0001'] and ff[2][1] == t, [f[0] for f in ff]); ok('coi retri: non quelli da verificare', {f[0] for f in catalogo.foto(True)} - {f[0] for f in ff} == {'CS_0003_back'}); ok('l\'ultima seduta', [f[0] for f in catalogo.ultime(ff)] == ['CS_0003', 'CS_0002', 'R0001_01'])
c, kk = catalogo.scheda('CS_0002', ff[1][1]); ok('quello che SCN sa', c['title'] == 'Nonna al mare' and c['dateCreated'] == '1965-08-12' and c['creator'] == 'Zio Aldo' and c['personShown'] == 'Ada; Bruno' and kk == ['mare', 'famiglia'] and c['jobIdentifier'] == 'CS_0002', c)

print('LIGHTROOM'); lr = os.path.join(TMP, 'casa', 'Pictures', 'Lightroom', 'Catalogo di casa.lrcat'); open(lr, 'w').close(); lanci = []; apri_con.lancia = lambda p, ff: lanci.append((p, ff)); veri = catalogo.programma; catalogo.programma = lambda k: '/x/' + k if k == 'lightroom' else ''; catalogo.guarda = lambda: None; gira = [False]; catalogo.aperto = lambda p: gira[0]
catalogo.NOMI = {'lightroom': 'Lightroom Classic', 'lightcraft': 'LightCraft'}; s = catalogo.stato(['CS_0001'], 'lightroom'); ok('la finestra sa che cosa c\'e\'', s['cataloghi'] == [dict(nome='Catalogo di casa', path=lr, scelto=True)] and s['quante'] == dict(scelte=1, ultime=3, nuove=4, tutte=4), s['quante'])
ok('un catalogo che SCN non ha offerto non si accetta', catalogo.manda('lightroom', 'tutte', cat='/etc/x.lrcat')['ok'] is False); r = catalogo.manda('lightroom', 'ultime', cat=lr, album='SCN 26 dicembre', retri=True); q = os.path.join(catalogo.moduli(), 'SCN.lrplugin', 'queue'); e = os.listdir(q)
ok('plug-in al suo posto, elenco pronto, Lightroom aperto su quel catalogo', r['ok'] and len(e) == 1 and lanci == [('/x/lightroom', [lr])] and os.path.exists(os.path.join(q, '..', 'Info.lua')), dette[-1][1])
try: from lupa import lua51 as LUA
except ImportError: LUA = None; print('  --  il plug-in non si prova: manca "pip install lupa"')
if LUA:
    FINTO = r'''
    local base, cat, py = ...
    local scrive = 0
    local F = {}                                    -- le foto: path -> foto
    local function dentro() if scrive == 0 then error('fuori da withWriteAccessDo') end end
    local function nuova(p) local f = { path = p, m = {}, k = {} }
      function f:setRawMetadata(k, v) dentro(); assert(type(v) == 'string', k); if k == 'country' and v == 'BUM' then error('rifiutato') end; self.m[k] = v end
      function f:getFormattedMetadata(k) if scrive > 0 then error('lettura dentro la scrittura') end; return self.m[k] end
      function f:addKeyword(k) dentro(); self.k[#self.k + 1] = k.nome end
      return f end
    local K, C, S = {}, {}, {}
    local catalogo = { foto = F, raccolte = C, insiemi = S, nome = cat, nuova = nuova }
    function catalogo:getPath() return self.nome end
    function catalogo:getAllPhotos() local o = {} for _, f in pairs(F) do o[#o + 1] = f end return o end
    function catalogo:findPhotoByPath(p) return F[p] end
    function catalogo:addPhoto(p) dentro(); if p:find('rotta') then error('formato') end; assert(not F[p], 'doppia'); F[p] = nuova(p); return F[p] end
    function catalogo:createKeyword(n, s, e, parent, ret) dentro(); if K[n] and not ret then return false end; K[n] = K[n] or { nome = n }; return K[n] end
    function catalogo:createCollectionSet(n, p, r) dentro(); S[n] = S[n] or { nome = n }; return S[n] end
    function catalogo:createCollection(n, p, r) dentro(); assert(p == nil or S[p.nome]); if C[n] then return r and C[n] or nil end; local c = { nome = n, foto = {}, giro = scrive }; C[n] = c
      function c:addPhotos(t) dentro(); assert(self.giro ~= scrive, 'raccolta non ancora pronta'); for _, f in ipairs(t) do self.foto[f.path] = true end end; return c end
    local giri = 0
    function catalogo:withWriteAccessDo(nome, f, t) assert(scrive == 0, 'una dentro l\'altra'); assert(t and t.timeout); giri = giri + 1; scrive = giri; local ok, e = pcall(f); scrive = 0; if not ok then error(e) end; return 'executed' end
    function catalogo:setSelectedPhotos(a, t) self.scelte = #t end
    local D = { risposte = {}, chiesto = {}, detto = {} }
    local M = {
      LrApplication = { activeCatalog = function() return catalogo end },
      LrDialogs = { confirm = function(a, b) D.chiesto[#D.chiesto + 1] = a; return table.remove(D.risposte, 1) end, message = function(a, b) D.detto[#D.detto + 1] = a .. '|' .. (b or '') end },
      LrFileUtils = { exists = function(p) return py.tipo(p) or false end, readFile = function(p) return py.leggi(p) end, move = function(a, b) return py.sposta(a, b) end,
        directoryEntries = function(d) local t, i = py.elenco(d), -1; return function() i = i + 1; if i < py.quanti(t) then return t[i] end end end },
      LrPathUtils = { child = function(a, b) return a .. '/' .. b end, leafName = function(p) return p:match('[^/\\]+$') end },
      LrProgressScope = function() return { isCanceled = function() return false end, setPortionComplete = function() end, done = function() end } end,
      LrTasks = { pcall = pcall, startAsyncTask = function(f) D.compito = f end, sleep = function() D.dorme = (D.dorme or 0) + 1; _G.scnGiro = -1 end } }
    import = function(n) return assert(M[n], n) end
    _PLUGIN = { path = base }
    local caricati = {}
    require = function(n) if not caricati[n] then caricati[n] = assert(loadstring(py.leggi(base .. '/' .. n .. '.lua'), n))() end; return caricati[n] end
    io, os, dofile = nil, nil, nil                 -- quello che non serve non deve servire
    return { catalogo = catalogo, D = D, esegui = function(f) return assert(loadstring(py.leggi(base .. '/' .. f), f))() end, gira = function(t) return require('Importa').giro(t) end, dorme = function() _G.scnSaltati = {} end }
    '''
    class Py:
        tipo = staticmethod(lambda p: b'directory' if os.path.isdir(p.decode()) else b'file' if os.path.isfile(p.decode()) else None); leggi = staticmethod(lambda p: open(p.decode(), 'rb').read()); quanti = staticmethod(len)
        elenco = staticmethod(lambda d: [os.path.join(d.decode(), x).encode() for x in os.listdir(d.decode())])
        @staticmethod
        def sposta(x, y):
            if os.path.exists(y.decode()): return False
            os.rename(x.decode(), y.decode()); return True
    base = os.path.join(catalogo.moduli(), 'SCN.lrplugin')
    def lightroom(cat): L = LUA.LuaRuntime(encoding=None, unpack_returned_tuples=True, register_eval=False); return L.execute(FINTO.encode(), base.encode(), cat.encode(), Py)
    T = lambda t: {k: T(v) if LUA.lua_type(v) == 'table' else v for k, v in t.items() if LUA.lua_type(v) != 'function'}; percorso = {n: f for n, f, _ in catalogo.foto(True)}
    X = lightroom(lr); i = X[b'esegui'](b'Info.lua'); ok('Info.lua si legge e punta a file che ci sono', all(os.path.exists(os.path.join(base, x.decode())) for x in (i[b'LrInitPlugin'], i[b'LrLibraryMenuItems'][1][b'file'])) and i[b'LrForceInitPlugin'])
    K = X[b'catalogo']; v = K[b'nuova'](percorso['CS_0003'].encode()); v[b'm'][b'source'] = b'mia'; K[b'foto'][percorso['CS_0003'].encode()] = v
    X[b'esegui'](b'Avvio.lua'); X[b'D'][b'compito'](); F = T(K[b'foto']); m = F[percorso['CS_0002'].encode()][b'm']; ok('all\'avvio di Lightroom le foto entrano da sole', set(F) == {percorso[n].encode() for n in ('CS_0002', 'CS_0003', 'R0001_01', 'CS_0003_back')} and not list(X[b'D'][b'chiesto'].values()), os.listdir(q))
    ok('con titolo, testo, data, etichette; accenti e a capo interi', m[b'title'].decode() == 'Nonna al mare' and m[b'caption'].decode() == c['caption'] and m[b'dateCreated'] == b'1965-08-12' and list(F[percorso['CS_0002'].encode()][b'k'].values()) == [b'mare', b'famiglia'], m[b'caption'])
    ok('una foto gia\' nel catalogo: solo i campi vuoti', F[percorso['CS_0003'].encode()][b'm'][b'source'] == b'mia' and F[percorso['CS_0003'].encode()][b'm'][b'jobIdentifier'] == b'CS_0003'); ok('e nella raccolta', len(T(K[b'raccolte'])[b'SCN 26 dicembre'][b'foto']) == 4)
    ok('SCN sa com\'e\' andata', catalogo.risposte() == 1 and '3 photos added to Catalogo di casa' in dette[-1][1] and '1 already there' in dette[-1][1] and os.listdir(q) == [] and catalogo.risposte() == 0, dette[-1][1]); s = catalogo.stato([], 'lightroom'); ok('e le sa contare: nuove per quel catalogo', s['quante']['nuove'] == 1 and s['attese'] == 0, s['quante'])
    catalogo.manda('lightroom', 'nuove', cat=lr); X[b'D'][b'risposte'][1] = b'cancel'; K[b'nome'] = b'/altro/Lavoro.lrcat'; X[b'gira'](False); X[b'gira'](False); ok('aperto un altro catalogo: chiede una volta e aspetta', len(list(X[b'D'][b'chiesto'].values())) == 1 and len(T(K[b'foto'])) == 4 and os.listdir(q)[0].startswith('coda_'))
    K[b'nome'] = lr.replace('/', '\\').upper().encode() if os.name == 'nt' else lr.encode(); X[b'dorme'](); X[b'gira'](False); ok('aperto quello giusto: entrano', len(T(K[b'foto'])) == 5 and catalogo.risposte() == 1 and catalogo.stato([], 'lightroom')['quante']['nuove'] == 0)
    lanci.clear(); r = catalogo.manda('lightroom', 'tutte', nuovo=True); ok('catalogo nuovo: Lightroom si apre e dice come farlo', r['ok'] and lanci[0][1] == [] and 'New Catalog' in dette[-1][1], dette[-1][1]); X[b'D'][b'risposte'][1] = b'cancel'; X[b'gira'](False); Y = lightroom('/nuovo/Nuovo.lrcat'); Y[b'gira'](False); ok('in quello vuoto entrano senza domande', len(T(Y[b'catalogo'][b'foto'])) == 4 and not list(Y[b'D'][b'chiesto'].values()) and catalogo.risposte() == 1, dette[-1][1])
    os.rename(percorso['CS_0001'], percorso['CS_0001'] + 'x'); catalogo.foto_ = None; vf = catalogo.foto; catalogo.foto = lambda retri=False: [('CS_0001', percorso['CS_0001'], ora), ('CS_0002', percorso['CS_0002'], ora)]; catalogo.manda('lightroom', 'tutte', nuovo=True); Y = lightroom('/n/N.lrcat'); Y[b'gira'](False); catalogo.risposte(); ok('un file sparito: le altre entrano, e lo dice', len(T(Y[b'catalogo'][b'foto'])) == 1 and dette[-1][0] == 'warn' and '1 not added' in dette[-1][1], dette[-1][1]); os.rename(percorso['CS_0001'] + 'x', percorso['CS_0001']); catalogo.foto = vf
    catalogo.manda('lightroom', 'tutte', nuovo=True); f = os.listdir(q)[0]; os.rename(os.path.join(q, f), os.path.join(q, f.replace('coda', 'lavoro'))); Y = lightroom('/n/N.lrcat'); Y[b'esegui'](b'Avvio.lua'); Y[b'D'][b'compito'](); ok('Lightroom chiuso a meta\': alla riapertura riprende', len(T(Y[b'catalogo'][b'foto'])) == 4 and catalogo.risposte() == 1)
    Y[b'esegui'](b'Menu.lua'); Y[b'D'][b'compito'](); ok('la voce di menu, senza niente in attesa', 'No photos are waiting' in list(Y[b'D'][b'detto'].values())[0].decode())
gira[0] = True; open(os.path.join(catalogo.moduli(), 'SCN.lrplugin', 'Info.lua'), 'a').write('-- vecchio'); r = catalogo.manda('lightroom', 'tutte', cat=lr); ok('plug-in nuovo con Lightroom gia\' aperto: dice di riaprirlo', 'open it again' in dette[-1][1], dette[-1][1]); catalogo.togli_plugin(); ok('il plug-in si toglie', os.listdir(catalogo.moduli()) == [])

print('LIGHTCRAFT'); bin_ = os.path.join(TMP, 'lc prova'); os.makedirs(bin_); app = os.path.join(bin_, 'lightcraft'); catalogo.programma = lambda k: app if k == 'lightcraft' else ''
if os.name != 'nt':
    open(app, 'w').write(f'#!{sys.executable}\nimport sys,json;json.dump(sys.argv[1:],open({os.path.join(TMP, "app.json")!r},"w"))\n')
    open(app + '-cli', 'w').write(f'''#!{sys.executable}
import sys, os, json
a = sys.argv[1:]; assert a[0] == 'run' and a[1] == '--library' and a[3] == '--script' and len(a) == 5, a; d = a[2]
if os.path.exists(os.path.join(d, 'occupata')): print('lightcraft-cli: This library is already open in LightCraft (process 7). Close it there first.', file=sys.stderr); sys.exit(1)
os.makedirs(d, exist_ok=True); f = os.path.join(d, 'catalog.snap'); c = json.load(open(f)) if os.path.exists(f) else []
for ln in open(a[4]):
    r = json.loads(ln); assert set(r) == {{'command', 'params'}} and r['command'] == 'library.import' and set(r['params']) <= {{'paths', 'mode', 'albumName'}} and r['params']['mode'] == 'add'; p = r['params']['paths']; n = [x for x in p if x not in c and os.path.exists(x)]
    json.dump(c + n, open(f, 'w')); print(json.dumps(dict(command='library.import', ok=True, result=dict(imported=n, duplicates=[dict(path=x) for x in p if x in c], failed=[]), ms=1)))
'''); [os.chmod(x, 0o755) for x in (app, app + '-cli')]
    def vai(**k):
        n = len(dette); r = catalogo.manda('lightcraft', **k)
        for _ in range(100):
            if len(dette) > n + 1 or not r['ok']: break
            time.sleep(.05)
        time.sleep(.3); return r
    s = catalogo.stato([], None); ok('c\'e\' solo LightCraft: si propone lui', s['prog'] == 'lightcraft' and s['c'] and s['cataloghi'] == []); r = vai(quali='ultime', nuovo=True, nome='Foto/di: casa', album='Dicembre'); lib = os.path.join(TMP, 'casa', 'Pictures', 'Fotodi casa')
    ok('libreria nuova nella cartella Immagini, col nome pulito', r['ok'] and len(json.load(open(os.path.join(lib, 'catalog.snap')))) == 3, dette[-1][1]); ok('e LightCraft si apre su quella', json.load(open('app.json')) == ['--library', lib]); s = catalogo.stato(['CS_0001'], 'lightcraft'); ok('la prossima volta e\' gia\' scelta', s['cataloghi'][0]['path'] == lib and s['quante']['nuove'] == 1)
    vai(quali='tutte', cat=lib); ok('aggiunte a quella che c\'e\', senza doppioni', '1 photo added' in dette[-1][1] and '3 already there' in dette[-1][1], dette[-1][1]); vai(quali='tutte', nuovo=True, nome='Foto/di: casa'); ok('un nome gia\' usato non si sovrascrive', os.path.exists(lib + ' 2/catalog.snap'))
    catalogo.stato([], 'lightcraft'); open(os.path.join(lib, 'occupata'), 'w').close(); vai(quali='tutte', cat=lib); ok('libreria aperta in LightCraft: lo dice', dette[-1][0] == 'err' and 'close LightCraft' in dette[-1][1], dette[-1][1]); os.remove(app + '-cli'); ok('senza riga di comando: lo dice', 'COMMAND LINE' in vai(quali='tutte', nuovo=True)['msg'])
catalogo.programma = lambda k: ''; s = catalogo.stato(); ok('nessuno dei due: la finestra lo sa', not s['c'] and catalogo.manda(s['prog'], 'tutte')['ok'] is False)
os.chdir(ROOT); shutil.rmtree(TMP, ignore_errors=True); print('TUTTO BENE' if not KO else 'NON PASSANO: ' + '; '.join(KO)); os._exit(1 if KO else 0)
