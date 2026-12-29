#!/bin/sh
# SCN dai sorgenti (5.34): avvio per Linux e macOS. Il programma e' nella cartella "programma", le scansioni in SCANS qui accanto.
cd "$(dirname "$0")/programma" || exit 1
exec sh ./SCN.sh "$@"
