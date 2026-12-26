-- all'avvio di Lightroom: una guardia che ogni tre secondi vede se SCN ha lasciato delle foto
local LrTasks = import 'LrTasks'
local Importa = require 'Importa'
_G.scnGiro = ( _G.scnGiro or 0 ) + 1                             -- ricaricato il plug-in, la guardia di prima smette
local mio = _G.scnGiro
LrTasks.startAsyncTask( function()
	Importa.riprendi()
	while _G.scnGiro == mio do
		LrTasks.pcall( Importa.giro, false )
		LrTasks.sleep( 3 )
	end
end, 'SCN' )
