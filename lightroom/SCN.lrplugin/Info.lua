-- SCN (5.34): the photos scanned with SCN go into the open Lightroom Classic catalog, with their titles, texts, dates and labels.
-- SCN copies this folder where Lightroom looks for plug-ins; removing it removes the plug-in.
return {
	LrSdkVersion = 10.0,
	LrSdkMinimumVersion = 5.0,
	LrToolkitIdentifier = 'com.github.criticalhitclub.scn',
	LrPluginName = 'SCN',
	LrPluginInfoUrl = 'https://github.com/criticalhitclub/SCN',
	LrInitPlugin = 'Avvio.lua',
	LrForceInitPlugin = true,
	LrLibraryMenuItems = { { title = 'Add the photos waiting from SCN', file = 'Menu.lua' } },
	VERSION = { major = 5, minor = 34, revision = 0 },
}
