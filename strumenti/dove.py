"""SCN - (5.34) dove stanno le cose, per gli attrezzi e le prove di questa cartella. Una regola sola, per le due disposizioni:

  il programma e' in <radice>/programma se li' c'e' server.py (il repository e i pacchetti), se no in <radice> (una cartella di lavoro
  con tutti i file in cima).

RADICE   la cartella che contiene "strumenti": docs, README.md, le licenze, _pacchetto, _build, _casi, _vecchi
PROG     il programma: *.py, ui.html, temi, lingue, licenze, rullini, modelli, python, py32, sane
MAC      i pezzi dell'app per Mac: strumenti/mac, o <radice>/mac dov'erano prima"""
import os

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROG = os.path.join(RADICE, 'programma')
if not os.path.isfile(os.path.join(PROG, 'server.py')): PROG = RADICE
MAC = os.path.join(RADICE, 'strumenti', 'mac')
if not os.path.isdir(MAC): MAC = os.path.join(RADICE, 'mac')
