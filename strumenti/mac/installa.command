#!/bin/bash
# SCN per Mac: "Install SCN" (5.05). Un file solo: SCN.app e' qui dentro, compressa in fondo a questo script
# (dopo la riga __SCN_APP__). Dallo zip esce solo questo file: nessuna cartella, niente da sbagliare.
# (Un'app firmata solo "ad hoc" macOS non la lascia sbloccare con "Apri comunque": uno script si'.)
# macOS blocca le app scaricate da internet che non sono notarizzate da Apple (la "quarantena" di Gatekeeper).
# La strada e' quella ufficiale di Apple: doppio clic su questo file, macOS lo ferma (Fine), poi
# Impostazioni di Sistema > Privacy e sicurezza > "Apri comunque" > password del Mac. Da li' fa tutto lui:
#   1. copia SCN.app in Applicazioni (se c'e' gia' una SCN piu' vecchia la sostituisce: scansioni e impostazioni
#      stanno in ~/SCN e non si toccano)
#   2. toglie la quarantena del download SOLO dalla SCN.app copiata
#   3. la firma sul Mac con lo strumento di Apple (codesign, firma "ad hoc": dice solo che l'app e' intera)
#   4. apre SCN
# Non chiede la password nel Terminale, non usa sudo, non cambia nessuna impostazione di sicurezza del Mac.
# Quello che fa lo scrive in ~/SCN/install.log (serve a chi aiuta se qualcosa non va).
ID="club.criticalhit.scn"
G='\033[1;38;5;208m'; N='\033[0m'
QUI="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"
printf '\033]0;SCN - install\007'
clear
echo
printf "${G}  SCN · install${N}\n"
echo

mkdir -p "$HOME/SCN" 2>/dev/null
ILOG="$HOME/SCN/install.log"
nota() { echo "$(date '+%H:%M:%S') $*" >> "$ILOG" 2>/dev/null; }
dico() { printf "  %s\n" "$1"; printf "  %s\n" "$2"; nota "$1"; }
fine_male() {
  echo
  printf "  ${G}Not done.${N} Send a screenshot of this window. / ${G}Non riuscito.${N} Manda una foto di questa finestra.\n\n"
  nota "NON RIUSCITO: $1"
  read -r -p "  ENTER to close / INVIO per chiudere " _
  exit 1
}
OSV=$(sw_vers -productVersion 2>/dev/null)
echo "---- $(date '+%Y-%m-%d %H:%M:%S') · install · macOS $OSV · $(uname -m) · da: $QUI" >> "$ILOG" 2>/dev/null

# (5.32) da macOS 13.4 (Ventura). Prima serviva macOS 14.
OSM=${OSV%%.*}; OSN=${OSV#*.}; OSN=${OSN%%.*}; [ "$OSN" = "$OSV" ] && OSN=0
if [ "$OSM" -lt 13 ] 2>/dev/null; then
  dico "SCN needs macOS 13 (Ventura) or newer. This Mac has macOS $OSV." \
       "SCN ha bisogno di macOS 13 (Ventura) o piu' recente. Questo Mac ha macOS $OSV."
  fine_male "macOS $OSV"
fi
if [ "$OSM" -eq 13 ] 2>/dev/null && [ "$OSN" -lt 4 ] 2>/dev/null; then
  dico "SCN needs macOS 13.4 or newer. This Mac has macOS $OSV: update it in System Settings > General > Software Update." \
       "SCN ha bisogno di macOS 13.4 o piu' recente. Questo Mac ha macOS $OSV: aggiornalo da Impostazioni di Sistema > Generali > Aggiornamento Software."
  fine_male "macOS $OSV"
fi

# ---- la SCN.app da installare: quella dentro questo file (o, per i pacchetti di prima, accanto)
SRC=""
for c in "$QUI/.scn/SCN.app" "$QUI/Manual install/SCN.app" "$QUI/SCN.app"; do
  if [ -d "$c" ]; then SRC="$c"; break; fi
done
NONLEGGO=""
TMPD=""
if [ -z "$SRC" ] && grep -aq '^__SCN_APP__$' "$0" 2>/dev/null; then
  dico "Unpacking SCN (a few seconds)..." "Preparo SCN (qualche secondo)..."
  TMPD="$HOME/SCN/.installer.$$"
  rm -rf "$HOME"/SCN/.installer.* 2>/dev/null
  mkdir -p "$TMPD" || fine_male "non riesco a creare $TMPD"
  RIGA=$(awk '/^__SCN_APP__$/ { print NR + 1; exit }' "$0")
  if tail -n +"$RIGA" "$0" | /usr/bin/tar -xzf - -C "$TMPD" 2>>"$ILOG" && [ -d "$TMPD/SCN.app" ]; then
    SRC="$TMPD/SCN.app"
  else
    rm -rf "$TMPD"; NONLEGGO=1
  fi
elif [ -z "$SRC" ] && [ ! -r "$0" ]; then
  NONLEGGO=1
fi
if [ -z "$QUI" ] || [ -n "$NONLEGGO" ] || { [ -n "$SRC" ] && [ ! -r "$SRC/Contents/Info.plist" ]; }; then
  # macOS non lascia leggere la cartella al Terminale (Scaricati, Scrivania, Documenti: serve il permesso)
  dico "macOS did not let Terminal read this folder. When it asks \"Terminal would like to access files...\": Allow." \
       "macOS non ha lasciato leggere questa cartella al Terminale. Quando chiede \"Terminale vorrebbe accedere ai file...\": Consenti."
  dico "Then open \"Install SCN\" again." "Poi riapri \"Install SCN\"."
  fine_male "cartella non leggibile"
fi

# ---- dove va: Applicazioni (quella del Mac; se questo utente non puo' scriverci, la sua)
scegli_dest() {
  for d in "/Applications" "$HOME/Applications"; do
    [ "$d" = "$HOME/Applications" ] && mkdir -p "$d" 2>/dev/null
    [ -d "$d" ] && [ -w "$d" ] || continue
    if [ -e "$d/SCN.app" ]; then                       # c'e' gia' qualcosa: si sostituisce solo se e' SCN
      altro=$(/usr/bin/defaults read "$d/SCN.app/Contents/Info" CFBundleIdentifier 2>/dev/null)
      [ "$altro" = "$ID" ] || continue
    fi
    echo "$d/SCN.app"; return 0
  done
  return 1
}

if [ -z "$SRC" ]; then
  # questo file da solo, senza l'app accanto: se SCN e' gia' in Applicazioni si sistema quella
  for c in "/Applications/SCN.app" "$HOME/Applications/SCN.app"; do
    if [ -d "$c" ] && [ "$(/usr/bin/defaults read "$c/Contents/Info" CFBundleIdentifier 2>/dev/null)" = "$ID" ]; then DEST="$c"; break; fi
  done
  if [ -z "$DEST" ]; then
    dico "This \"Install SCN\" is incomplete. Download SCN.zip again and open \"Install SCN\" from there." \
         "Questo \"Install SCN\" e' incompleto. Scarica di nuovo SCN.zip e apri \"Install SCN\" da li'."
    fine_male "SCN.app non trovata"
  fi
  dico "SCN is already in Applications: fixing it." "SCN e' gia' in Applicazioni: la sistemo."
else
  DEST=$(scegli_dest) || {
    dico "I can't write in Applications on this Mac." "Non riesco a scrivere in Applicazioni su questo Mac."
    fine_male "Applicazioni non scrivibile"
  }
fi
if [ -n "$SRC" ] && [ "$SRC" = "$DEST" ]; then
  SRC=""                                                # questo file e' gia' in Applicazioni accanto all'app: niente copia
  dico "SCN is already in Applications: fixing it." "SCN e' gia' in Applicazioni: la sistemo."
fi
if [ -n "$SRC" ]; then
  # SCN aperto: va chiuso prima di sostituirlo
  while pgrep -f "SCN.app/Contents/Resources/python-" >/dev/null 2>&1; do
    dico "SCN is open: close its window, then press ENTER here." "SCN e' aperto: chiudi la sua finestra, poi premi INVIO qui."
    read -r _
  done
  VER=$(cat "$SRC/Contents/Resources/scn/.versione" 2>/dev/null | cut -d' ' -f1)
  dico "Copying SCN $VER to ${DEST%/SCN.app} (about 800 MB, up to a minute)..." \
       "Copio SCN $VER in ${DEST%/SCN.app} (circa 800 MB, fino a un minuto)..."
  OLD=""
  if [ -e "$DEST" ]; then
    OLD="$DEST.old.$$"
    mv "$DEST" "$OLD" || fine_male "non riesco a spostare la SCN di prima"
  fi
  /usr/bin/ditto "$SRC" "$DEST" 2>>"$ILOG" &
  DPID=$!
  TOT=$(du -sk "$SRC" 2>/dev/null | cut -f1)
  while kill -0 $DPID 2>/dev/null; do
    FATTO=$(du -sk "$DEST" 2>/dev/null | cut -f1)
    if [ -n "$TOT" ] && [ "$TOT" -gt 0 ] && [ -n "$FATTO" ]; then
      PC=$(( FATTO * 100 / TOT )); [ $PC -gt 99 ] && PC=99
      NB=$(( PC / 4 )); BAR=$(printf '%*s' $NB '' | tr ' ' '#'); VUOTO=$(printf '%*s' $(( 25 - NB )) '' | tr ' ' '.')
      printf "\r  [%s%s] %3d%%" "$BAR" "$VUOTO" $PC
    fi
    sleep 1
  done
  wait $DPID; DOK=$?
  [ $DOK -eq 0 ] && printf "\r  [#########################] 100%%\n"
  if [ $DOK -ne 0 ]; then
    rm -rf "$DEST" 2>/dev/null
    [ -n "$OLD" ] && mv "$OLD" "$DEST"
    dico "The copy failed: check the free space on the disk." "La copia non e' riuscita: controlla lo spazio libero sul disco."
    fine_male "ditto"
  fi
  [ -n "$OLD" ] && rm -rf "$OLD" 2>/dev/null
fi
[ -n "$TMPD" ] && rm -rf "$TMPD" 2>/dev/null
nota "app: $DEST"

# ---- via la quarantena del download, solo da questa app
/usr/bin/xattr -dr com.apple.quarantine "$DEST" 2>/dev/null
chmod +x "$DEST/Contents/MacOS/SCN" 2>/dev/null
if /usr/bin/xattr "$DEST" 2>/dev/null | grep -q com.apple.quarantine; then
  fine_male "quarantena ancora presente"
fi

# ---- la firma: prima si annota com'era quella del pacchetto (serve a capire i Mac dove non partiva), poi la rifa'
#      lo strumento di Apple su questo Mac
if [ -x /usr/bin/codesign ]; then
  V=$(/usr/bin/codesign --verify --strict "$DEST" 2>&1); E=$?
  nota "firma del pacchetto: esito $E $(echo "$V" | tr '\n' ' ' | cut -c1-300)"
  if /usr/bin/codesign --force --sign - "$DEST" >>"$ILOG" 2>&1; then nota "firmata qui con codesign"; else nota "codesign non riuscito: resta la firma del pacchetto"; fi
fi

# ---- si apre. SCN e' partito quando il suo avvio scrive in ~/SCN/avvio.log
LOG="$HOME/SCN/avvio.log"
peso() { if [ -f "$LOG" ]; then echo $(( $(wc -c < "$LOG") )); else echo 0; fi; }
parte() {
  local n0 n1 i
  n0=$(peso)
  "$@" >/dev/null 2>&1 &
  for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
    sleep 1; n1=$(peso)
    [ "$n1" -gt "$n0" ] && return 0
  done
  return 1
}
dico "Opening SCN..." "Apro SCN..."
COME=""
if parte /usr/bin/open "$DEST"; then COME="app"; fi
if [ -z "$COME" ]; then
  # il programma di avvio dell'app non e' partito su questo Mac: al suo posto il vecchio avvio a script (stessa app)
  nota "l'app non e' partita: avvio a script"
  printf '#!/bin/sh\nexec /bin/sh "$(dirname "$0")/../Resources/avvio.sh" "$@"\n' > "$DEST/Contents/MacOS/SCN" && chmod +x "$DEST/Contents/MacOS/SCN"
  [ -x /usr/bin/codesign ] && /usr/bin/codesign --force --sign - "$DEST" >>"$ILOG" 2>&1
  if parte /usr/bin/open "$DEST"; then COME="script"; fi
fi
if [ -z "$COME" ]; then
  nota "nemmeno cosi': avvio diretto dal Terminale"
  if parte /bin/sh "$DEST/Contents/Resources/avvio.sh"; then COME="terminale"; fi
fi
nota "partito: ${COME:-no}"

if [ -z "$COME" ]; then
  echo; echo "  ---- ~/SCN/avvio.log ----"; tail -n 20 "$LOG" 2>/dev/null || echo "  (no log / nessun log)"
  echo "  ---- ~/SCN/install.log ----"; tail -n 12 "$ILOG" 2>/dev/null
  fine_male "SCN non parte"
fi
echo
if [ "$COME" = "terminale" ]; then
  printf "  ${G}SCN is open, but only from this window.${N} Send a screenshot of this window so it can be fixed.\n"
  printf "  ${G}SCN e' aperto, ma solo da questa finestra.${N} Manda una foto di questa finestra, cosi' si sistema.\n\n"
  read -r -p "  Leave this window open while you use SCN. / Lascia aperta questa finestra mentre usi SCN. " _
  exit 0
fi
printf "  ${G}Done.${N} SCN is installed and open. From now on: Applications > SCN (or Launchpad, or Spotlight).\n"
printf "  ${G}Fatto.${N} SCN e' installato e aperto. D'ora in poi: Applicazioni > SCN (o Launchpad, o Spotlight).\n"
echo "  You can delete SCN.zip and \"Install SCN\". / Puoi buttare SCN.zip e \"Install SCN\"."
echo "  This window closes by itself. / Questa finestra si chiude da sola."
echo
sleep 4
osascript -e 'tell application "Terminal"
  close (every window whose name contains "SCN - install")
  if (count of windows) is 0 then quit
end tell' >/dev/null 2>&1 &
exit 0
