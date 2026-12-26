-- Le foto lasciate da SCN nella cartella "queue": coda_<numero>.scn, testo UTF-8, una voce per riga "nome<tab>valore".
-- Si aggiungono al catalogo dove sono (non si copiano). Di una foto che c'era gia' si riempiono solo i campi vuoti: quello che si e' scritto in
-- Lightroom non si tocca. L'esito torna a SCN nel nome del file: fatto_<numero>_<aggiunte>_<gia' presenti>_<non riuscite>.scn
local LrApplication = import 'LrApplication'
local LrDialogs = import 'LrDialogs'
local LrFileUtils = import 'LrFileUtils'
local LrPathUtils = import 'LrPathUtils'
local LrProgressScope = import 'LrProgressScope'
local LrTasks = import 'LrTasks'

local M = {}
local CAMPI = { 'title', 'caption', 'headline', 'dateCreated', 'creator', 'copyright', 'location', 'city', 'stateProvince', 'country', 'isoCountryCode',
	'instructions', 'jobIdentifier', 'provider', 'source', 'personShown', 'event', 'rightsUsageTerms', 'descriptionWriter', 'creatorJobTitle', 'creatorEmail', 'creatorUrl' }
local BUONI = {}
for _, k in ipairs( CAMPI ) do BUONI[ k ] = true end
_G.scnSaltati = _G.scnSaltati or {}

local function coda() return LrPathUtils.child( _PLUGIN.path, 'queue' ) end

local function elenco( inizio )
	local o = {}
	if LrFileUtils.exists( coda() ) ~= 'directory' then return o end
	for p in LrFileUtils.directoryEntries( coda() ) do
		local n = LrPathUtils.leafName( p )
		if n:sub( 1, #inizio ) == inizio and n:sub( -4 ) == '.scn' then o[ #o + 1 ] = p end
	end
	table.sort( o )
	return o
end

local function rinomina( p, inizio, fine )
	local id = LrPathUtils.leafName( p ):match( '^%a+_(%d+)' )
	local q = LrPathUtils.child( coda(), inizio .. '_' .. id .. ( fine or '' ) .. '.scn' )
	return LrFileUtils.move( p, q ) and q or nil
end

function M.leggi( testo )
	if testo:sub( 1, 4 ) ~= 'SCN1' then return nil end
	local r = { foto = {} }
	local ora
	for riga in ( testo .. '\n' ):gmatch( '(.-)\r?\n' ) do
		local k, v = riga:match( '^(%w+)\t(.*)$' )
		if k then
			v = v:gsub( '\\(.)', function( c ) return c == 'n' and '\n' or c == 't' and '\t' or c end )
			if k == 'photo' then
				ora = { path = v, keywords = {}, campi = {} }
				r.foto[ #r.foto + 1 ] = ora
			elseif ora and k == 'keyword' then ora.keywords[ #ora.keywords + 1 ] = v
			elseif ora and BUONI[ k ] then ora.campi[ k ] = v
			elseif not ora then r[ k ] = v end
		end
	end
	return r
end

local function uguali( a, b )
	local f = function( s ) return ( s:gsub( '\\', '/' ):gsub( '/+', '/' ):lower() ) end
	return f( a ) == f( b )
end

local function scrivi( cat, cosa, f )
	return cat:withWriteAccessDo( cosa, f, { timeout = 60 } ) ~= 'aborted'
end

local function importa( cat, r )
	local giro = LrProgressScope( { title = 'SCN: ' .. #r.foto .. ' photos' } )
	local nuove, gia, male, tutte = 0, 0, 0, {}
	for a = 1, #r.foto, 20 do                                       -- a gruppi: Lightroom resta usabile
		if giro:isCanceled() then break end
		local b = math.min( a + 19, #r.foto )
		for i = a, b do r.foto[ i ].c = cat:findPhotoByPath( r.foto[ i ].path ) end
		scrivi( cat, 'Add photos from SCN', function()
			for i = a, b do
				local f = r.foto[ i ]
				if f.c then f.vecchia = true
				elseif LrFileUtils.exists( f.path ) == 'file' then
					local bene, p = LrTasks.pcall( function() return cat:addPhoto( f.path ) end )
					if bene then f.c = p end
				end
			end
		end )
		for i = a, b do                                              -- quello che c'e' gia': si legge fuori dalla scrittura
			local f = r.foto[ i ]
			if f.c then
				f.vuoti = {}
				for k in pairs( f.campi ) do
					local bene, v = LrTasks.pcall( function() return f.c:getFormattedMetadata( k ) end )
					if not f.vecchia or not bene or v == nil or v == '' then f.vuoti[ k ] = true end
				end
			end
		end
		scrivi( cat, 'Titles, texts and labels from SCN', function()
			for i = a, b do
				local f = r.foto[ i ]
				if f.c then
					for k in pairs( f.vuoti ) do LrTasks.pcall( function() f.c:setRawMetadata( k, f.campi[ k ] ) end ) end
					for _, w in ipairs( f.keywords ) do
						LrTasks.pcall( function()
							local kw = cat:createKeyword( w, {}, true, nil, true )
							if kw then f.c:addKeyword( kw ) end
						end )
					end
				end
			end
		end )
		for i = a, b do
			local f = r.foto[ i ]
			if not f.c then male = male + 1 else
				tutte[ #tutte + 1 ] = f.c
				if f.vecchia then gia = gia + 1 else nuove = nuove + 1 end
			end
		end
		giro:setPortionComplete( b, #r.foto )
	end
	male = #r.foto - nuove - gia
	if r.album and r.album ~= '' and #tutte > 0 then
		local set, col
		scrivi( cat, 'Collection set from SCN', function() set = cat:createCollectionSet( 'SCN', nil, true ) end )
		scrivi( cat, 'Collection from SCN', function() col = cat:createCollection( r.album, set, true ) end )
		if col then scrivi( cat, 'Photos in the collection', function() col:addPhotos( tutte ) end ) end
	end
	if #tutte > 0 then LrTasks.pcall( function() cat:setSelectedPhotos( tutte[ 1 ], tutte ) end ) end
	giro:done()
	return nuove, gia, male
end

-- un import interrotto (Lightroom chiuso a meta') si rifa': le foto gia' aggiunte non si aggiungono due volte
function M.riprendi()
	for _, p in ipairs( elenco( 'lavoro_' ) ) do rinomina( p, 'coda' ) end
end

-- tutte: anche quelle a cui si e' risposto "aspetta". -> quante code c'erano
function M.giro( tutte )
	local cc = elenco( 'coda_' )
	for _, p in ipairs( cc ) do
		if tutte or not _G.scnSaltati[ p ] then
			local r = M.leggi( LrFileUtils.readFile( p ) or '' )
			local cat = LrApplication.activeCatalog()
			local risposta = 'ok'
			if not r then risposta = 'other'
			elseif r.mode == 'new' and #cat:getAllPhotos() > 0 then
				risposta = LrDialogs.confirm( 'SCN has ' .. #r.foto .. ' photos for a new catalog',
					'Make it with File > New Catalog: the photos go in by themselves when it opens.\n\nThe catalog open now is ' .. LrPathUtils.leafName( cat:getPath() ) .. '.',
					'Add to this catalog', 'I make a new catalog', 'Do not add them' )
			elseif r.mode ~= 'new' and r.catalog and not uguali( r.catalog, cat:getPath() ) then
				risposta = LrDialogs.confirm( 'SCN has ' .. #r.foto .. ' photos for another catalog',
					'They are for ' .. LrPathUtils.leafName( r.catalog ) .. ', and the catalog open now is ' .. LrPathUtils.leafName( cat:getPath() ) .. '.\n\nOpen the other one with File > Open Catalog: the photos go in by themselves.',
					'Add to this catalog', 'I open the other one', 'Do not add them' )
			end
			if risposta == 'other' then rinomina( p, 'annullato' )
			elseif risposta == 'cancel' then _G.scnSaltati[ p ] = true
			else
				local q = rinomina( p, 'lavoro' )
				if q then
					local bene, a, b, c = LrTasks.pcall( importa, cat, r )
					if bene then rinomina( q, 'fatto', '_' .. a .. '_' .. b .. '_' .. c ) else
						rinomina( q, 'errore' )
						LrDialogs.message( 'SCN: the photos were not all added', tostring( a ), 'critical' )
					end
				end
			end
		end
	end
	return #cc
end

return M
