@echo off
chcp 65001 >nul
title SCN - diagnostics / diagnosi
cd /d "%~dp0"
echo  Checking the components and the scanner, one moment... / Controllo i componenti e lo scanner, un momento...
if exist "python\python.exe" (
  "python\python.exe" diagnosi.py
) else (
  venv64\Scripts\python.exe diagnosi.py
)
echo.
echo  Done: the result is in diagnosi.txt. Send it to the person who gave you SCN. You can close this window.
echo  Fatto: il risultato e' in diagnosi.txt. Mandalo a chi ti ha dato SCN. Puoi chiudere questa finestra.
pause >nul
