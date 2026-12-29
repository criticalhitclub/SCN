#!/bin/sh
# SCN.app per macOS (4.21): e' il file che parte col doppio clic sull'icona SCN.
# Tutto quello che serve e' gia' dentro l'app: il programma (Contents/Resources/scn) e un Python con tutte le librerie
# per ogni tipo di Mac (Contents/Resources/python-arm64 per Apple Silicon, python-x86_64 per Intel). Niente da scaricare
# o installare: SCN si apre subito nella sua finestra. (Prima la prima apertura installava per minuti e il Dock mostrava
# "non risponde": chi chiudeva interrompeva l'installazione a meta'.)
# Il programma si copia in ~/SCN (li' vanno anche scansioni e impostazioni: l'app resta com'e', anche in Applicazioni).
RES="$(cd "$(dirname "$0")/../Resources" 2>/dev/null && pwd)"
DEST="$HOME/SCN"
errore() { osascript -e "display alert \"SCN\" message \"$1\" as critical" >/dev/null 2>&1; }

mkdir -p "$DEST" || { errore "Cannot create the SCN folder in your home folder. / Non riesco a creare la cartella SCN nella tua cartella Inizio."; exit 1; }
LOG="$DEST/avvio.log"
[ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 1000000 ] && mv -f "$LOG" "$DEST/avvio_vecchio.log"
exec >> "$LOG" 2>&1
VER=$(cat "$RES/scn/.versione" 2>/dev/null)
OSV=$(sw_vers -productVersion 2>/dev/null)
echo "---- $(date '+%Y-%m-%d %H:%M:%S') · SCN $VER · macOS $OSV · $(uname -m) · app: $RES"

# (5.32) da macOS 13.4 (Ventura). Prima serviva macOS 14.
OSM=${OSV%%.*}; OSN=${OSV#*.}; OSN=${OSN%%.*}; [ "$OSN" = "$OSV" ] && OSN=0
if [ "$OSM" -lt 13 ] 2>/dev/null; then
  errore "SCN needs macOS 13 Ventura or newer. This Mac has macOS $OSV. / SCN ha bisogno di macOS 13 (Ventura) o piu' recente. Questo Mac ha macOS $OSV."; exit 1
fi
if [ "$OSM" -eq 13 ] 2>/dev/null && [ "$OSN" -lt 4 ] 2>/dev/null; then
  errore "SCN needs macOS 13.4 or newer. This Mac has macOS $OSV: update it in System Settings > General > Software Update (it is free). / SCN ha bisogno di macOS 13.4 o piu' recente. Questo Mac ha macOS $OSV: aggiornalo da Impostazioni di Sistema > Generali > Aggiornamento Software (e' gratis)."; exit 1
fi
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ]; then ARCH=arm64; else ARCH=x86_64; fi
PY="$RES/python-$ARCH/bin/python3.13"
if [ ! -x "$PY" ]; then
  echo "manca $PY"
  errore "The SCN app is incomplete: a part is missing. Download the zip again and unzip it with a double-click. / L'app SCN e' incompleta (manca una parte). Scarica di nuovo lo zip e scompattalo con un doppio clic."; exit 1
fi

# il programma in ~/SCN: copiato la prima volta e quando l'app e' di un'altra versione
# (5.32) .copia_a_meta: una copia interrotta (corrente, disco pieno) si rifa', invece di restare mezza nuova e mezza vecchia
if [ ! -f "$DEST/server.py" ] || [ -f "$DEST/.copia_a_meta" ] || [ "$VER" != "$(cat "$DEST/.versione" 2>/dev/null)" ]; then
  echo "copio SCN in $DEST"
  : > "$DEST/.copia_a_meta"
  cp -R "$RES/scn/." "$DEST/" || { errore "Cannot copy SCN into the SCN folder in your home folder: check the free disk space. / Non riesco a copiare SCN nella cartella SCN della tua cartella Inizio: controlla lo spazio libero."; exit 1; }
  sync; rm -f "$DEST/.copia_a_meta"
  rm -rf "$DEST/.python" "$DEST/.venv" "$DEST/.extra_ok" 2>/dev/null      # resti delle versioni che installavano al primo avvio
fi
cd "$DEST" || exit 1

unset PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONUTF8=1 PYTHONPYCACHEPREFIX="$DEST/.cache/pyc"
# (5.32) macOS 13: alcune librerie dell'app sono compilate per macOS 14. Qui si usano le stesse in versione per il 13
# (Contents/Resources/ventura-arm64 e ventura-x86_64): vengono prima delle altre. Da macOS 14 in su non cambia niente.
if [ "$OSM" -eq 13 ] 2>/dev/null; then
  VENT="$RES/ventura-$ARCH"
  if [ ! -d "$VENT/numpy" ]; then
    echo "manca $VENT"
    errore "The SCN app is incomplete: a part is missing. Download the zip again and unzip it with a double-click. / L'app SCN e' incompleta (manca una parte). Scarica di nuovo lo zip e scompattalo con un doppio clic."; exit 1
  fi
  export PYTHONPATH="$VENT"
  echo "macOS 13: librerie di $VENT"
fi
export SSL_CERT_FILE="$RES/python-$ARCH/lib/python3.13/site-packages/certifi/cacert.pem"
if ! "$PY" -c 'import sys' ; then
  echo "il Python di SCN non parte ($PY)"
  errore "SCN cannot start on this Mac. Send the file avvio.log, in the SCN folder in your home folder, to the person who gave you SCN. / SCN non riesce a partire su questo Mac. Manda a chi ti ha dato SCN il file avvio.log che trovi nella cartella SCN (dentro la tua cartella Inizio)."
  exit 1
fi
echo "parte: $PY window.py"
exec "$PY" window.py
