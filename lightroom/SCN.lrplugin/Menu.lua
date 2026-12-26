-- Library > Plug-in Extras: le foto lasciate in attesa, adesso
local LrTasks = import 'LrTasks'
local LrDialogs = import 'LrDialogs'
local Importa = require 'Importa'
LrTasks.startAsyncTask( function()
	if Importa.giro( true ) == 0 then LrDialogs.message( 'SCN', 'No photos are waiting. In SCN select them and press "to a catalog".', 'info' ) end
end, 'SCN menu' )
