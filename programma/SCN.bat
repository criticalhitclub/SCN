@echo off
chcp 65001 >nul
title SCN
cd /d "%~dp0"

rem (5.32) aggiornamento interrotto a meta' (corrente): c'e' il giornale ma non c'e' ancora il Python. Si rimette la versione di prima
if not exist "python\pythonw.exe" if exist "..\.aggiorna\scambio.json" if exist "..\.aggiorna\py\pythonw.exe" (
  start "" "..\.aggiorna\py\pythonw.exe" -I -B "..\.aggiorna\esegui.py" --annulla "the update was interrupted"
  exit /b 0
)

rem ---- pacchetto autonomo: Python e tutti i componenti sono nella cartella "python" (niente da installare)
rem (4.16) la finestra con la schermata di caricamento parte SUBITO. Prima qui c'era un controllo dei componenti
rem (numpy, OpenCV, ONNX...) che da solo teneva qualche secondo di schermo vuoto: ora, se il motore non parte,
rem lo dice la schermata di caricamento (e DIAGNOSI.bat da' i dettagli).
if exist "python\pythonw.exe" (
  start "" "python\pythonw.exe" window.py
  exit /b 0
)

rem ---- installazione vecchio stile (venv64 con il Python del PC)
if exist venv64\Scripts\python.exe goto deps
set "PYEXE="
where py >nul 2>nul && set "PYEXE=py -3"
if not defined PYEXE python -c "import sys" >nul 2>nul && set "PYEXE=python"
if not defined PYEXE (
  echo  The "python" folder of the package is missing and Python is not installed on this PC.
  echo  Unzip the whole SCN zip again, or install Python from python.org.
  echo  Manca la cartella "python" del pacchetto e Python non e' installato sul PC.
  echo  Scompatta di nuovo lo zip di SCN per intero, oppure installa Python da python.org.
  start https://www.python.org/downloads/windows/
  pause
  exit /b 1
)
echo  Preparing SCN, first time only... / Preparo SCN, solo la prima volta...
%PYEXE% -m venv venv64
:deps
venv64\Scripts\python -c "import cv2, numpy, PIL, win32com, onnxruntime, rapidocr" >nul 2>nul
if errorlevel 1 (
  echo  Installing the app components, first time only: a few minutes... / Installo i componenti dell'app, solo la prima volta: qualche minuto...
  venv64\Scripts\python -m pip install -q --upgrade pip
  venv64\Scripts\python -m pip install -q numpy opencv-python-headless pillow pywin32 onnxruntime rapidocr
)
start "" venv64\Scripts\pythonw.exe server.py
exit /b 0
