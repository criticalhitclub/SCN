SCN - automatic scanning of prints, negatives and slides
========================================================

SCN is a free photo-scanner app by Critical Hit Club (Windows, macOS, Linux). You put the photos on the
glass of your scanner and press SCAN ALL: SCN finds every photo, scans it, straightens it and cuts it out
along the real edge of the paper. Made for family archives: prints (front and back), 35 mm and 120
negatives, slides, and written documents (into a PDF).


FIRST START

  Windows 10 / 11 (64 bit), with the installer
    Double-click SCN_<version>_win64_setup.exe and follow it. No administrator rights needed. The program goes to
    %LOCALAPPDATA%\Programs\SCN and your photos to the SCN folder in your home folder (or where you choose). The "light" one is
    ten times smaller and downloads the rest while installing. If you already use SCN from the zip, choose that folder:
    photos and settings stay. To remove it: Windows Settings > Apps. Your photos are never deleted.

  Windows 10 / 11 (64 bit), with the zip
    1. Unzip the WHOLE archive into a folder you can write to (for example Desktop\SCN). Do not run it from
       inside the zip.
    2. Double-click SCN (the red icon, SCN.exe), next to the folder "programma". If Windows shows
       "Windows protected your PC": More info > Run anyway.
    3. The first start puts a shortcut called SCN on your desktop.
    Python and the components are already inside the folder: nothing to install.

  macOS 13.4 or newer (Apple Silicon and Intel)
    1. Double-click the zip: you get a folder with "Install SCN", a short video that shows every step and a
       README. Double-click "Install SCN".
    2. macOS stops it (SCN is not notarized by Apple yet): press Done, then System Settings > Privacy and
       Security > "Open Anyway".
    3. "Install SCN" copies SCN into Applications and opens it. After that, open SCN from Applications.
    4. The first time, SCN asks where you want your scans (Desktop, Documents, Pictures, Downloads or another
       folder) and creates the SCANS folder there.

  Linux
    Unzip, open a terminal in the SCN folder and run:  sh SCN.sh
    The first start prepares everything (it needs internet, a few minutes). USB scanners need SANE:
    sudo apt install sane-utils (or the equivalent of your distribution). SCN opens in your web browser.


BASIC USE

  1. Turn on the scanner. Put the photos on the glass, well apart, and close the lid.
  2. Press SCAN ALL. The small line under the button says what it will do (photos, film frames, backs,
     pages, files from the inbox folder). SCN previews, finds each photo, scans it and cuts it out.
     Round and oval items are cut along their real shape. On the glass you can drag the corners and the
     sides of a box to resize it before scanning.
  3. Backs: set "side" to BACK (or leave it on AUTO), turn the same prints over and press SCAN ALL again.
     Each back is matched to its front.
  4. Film: choose the source (or AUTO) and put the film holder on the glass. PREVIEW ONLY shows the frames,
     SCAN ALL scans each frame. DUST cleans dust and scratches where the scanner allows it.
  5. Documents: switch the top tab to DOCUMENTS, scan the pages (glass or feeder), then MAKE PDF.
     Animation: switch the top tab to ANIMATION. PREVIEW shows the glass: place the field, then every
     SCAN FRAME is one frame. Move things, scan again. EXPORT makes a GIF, a MOV with transparency and more.
  6. Not happy with a cut? Press CUT LAB on the photo's card and adjust it by hand. The LEVEL tool
     straightens a photo: draw a line along something that should be horizontal or vertical.
  7. To name a photo, click the name on its card and type. The copy with the new name is in cut\named.
  8. Polaroid, Instax, peel-apart and other instant photos: turn on INSTANT in CUT and leave a little space
     between them.
  Other scanner programs: save their scans into the inbox folder (SCANS\inbox; in an archive made with an
  earlier version: SCANSIONI\arrivo) and SCN cuts them.
  PEOPLE (top bar) groups the faces found in your finished photos so you can sort by person: it runs on
  your computer and you give the names. READING reads the text written on backs and documents, also on
  your computer.


WHERE THE PHOTOS ARE (folder SCANS)

  Windows   SCANS is next to SCN.exe (outside "programma").
  macOS     in the folder you chose the first time SCN opened (Desktop, Documents...), then SCANS. If you chose
            none: the SCN folder inside your home folder (Finder > Go > Home), then SCANS.
  Linux     SCANS is next to SCN.sh (outside "programma").
  Inside SCANS:
    cut        the finished photos, fronts and backs (a back is named like its front, plus _back)
    uncut      each scan exactly as it came from the scanner: no colour correction, no dust removal,
               not cut out (SCN cuts it again from here when you use RECUT or CUT LAB)
    documents  the pages of your documents
    animations one folder for each animation: its frames and its settings
    inbox      where other scanner programs save their scans for SCN
    export     appears only when you export copies (TIFF / JPEG), PDFs or animations
    log.csv    the list of every scan; catalog.csv (and catalog_backs.csv): what is written on the
               photos and their backs, for Excel or other programs
    .scn       a hidden folder with what SCN needs to work: thumbnails, the faces and names of PEOPLE,
               the cut settings, the unrestored copy used by the before / after view. Do not delete it,
               and when you copy or move the archive copy SCANS whole, .scn included.
  The Folder button at the top opens it. log.txt stays in the program folder (on macOS the same SCN
  folder in your home folder).
  Archives made with earlier versions of SCN (folder SCANSIONI, with pronte, grezze, originali,
  documenti, esportate, arrivo, registro.csv...) are not renamed: they keep their old names and keep
  working as before. SCN shows the names of the archive you have open.


LANGUAGES

  The whole app can be switched between English, Italian, French, Spanish and German with the flag button
  at the top. On the first start SCN is in English; the language you choose is kept. Folder and
  file names in the archive (SCANS, cut, uncut...) are in English and do not change with the language.


CHOOSING THE ARCHIVE FOLDER

  FOLDER (the small triangle) > settings > archive > CHOOSE FOLDER. SCN makes its SCANS folder inside the folder you choose
  (unless it is already called SCANS, or it already holds an archive SCANSIONI made with an earlier
  version: then SCN uses that one, with its old names). It applies from the next start: close SCN and
  open it again. STANDARD goes back to the default place. Photos already scanned stay in the old folder:
  to keep one archive, move the old SCANS (or SCANSIONI) folder yourself, whole, while SCN is closed.
  If the chosen folder cannot be used at start (for example a disconnected disk) SCN uses the default
  one and writes it in log.txt.


INTERNET

  Your photos, scans, faces and text are never uploaded: everything is processed on your computer. SCN
  works offline. It goes online only in these cases (it sends no statistics):
  - New versions: when SCN starts it asks GitHub (api.github.com) once which is the latest release of SCN
    and shows a notice if there is a newer one. Nothing about you or your photos is sent; press UPDATE and
    SCN downloads it from GitHub, checks it (SHA-256) and installs it. Nothing installs by itself unless you
    turn on SETTINGS > updates > install by itself when SCN closes. To stop the check: SETTINGS > updates > OFF.
  - Linux, and Mac if you run SCN.sh by hand, first start: Python 3.13 from github.com/astral-sh
    (python-build-standalone, about 25 MB) when no suitable Python is installed, and the packages numpy,
    opencv-python-headless, Pillow and onnxruntime from PyPI (plus optional pyusb and rawpy; on Mac also
    pywebview and pyobjc-framework-ImageCaptureCore). The Mac app has all of this inside and downloads
    nothing at start.
  - Photo orientation model (about 100 MB, from OpenCV Zoo on github.com): it is inside the Windows and Mac
    packages; the Linux package downloads it in the background at start.
  - Text engine of READING (rapidocr, onnxruntime, from PyPI): installed at start only if it is missing
    (on Linux it always is).
  - Windows, TWAIN scanners and 16-bit film scans: a 32-bit Python (python.org) and the pytwain module
    (PyPI), only if the folder "py32" does not already have them. The TWAIN support button in the SCANNER
    window installs pytwain from PyPI.
  - Windows, SANE drivers: they are inside the package; if the folder "sane" is missing, SCN downloads
    them from the MSYS2 mirror (mirror.msys2.org) in the background at start.
  - PEOPLE, first use: two face models (about 39 MB) from huggingface.co.
  - READING, only if you choose an optional reader (ITA-OCR, olmOCR, Qwen3.5 9B, German HW, PaddleOCR-VL):
    llama.cpp from github.com (ggml-org) and the reader's model from huggingface.co, from about 1 GB to
    7 GB, the first time you choose it.
  - Clean with AI (noise): the SCUNet model (77 MB, huggingface.co), only when you press DOWNLOAD THE MODEL.
  - Shared scanner (SCANNER window): off until you turn it on. Then SCN answers on ports 8790 and 8791 of your
    local network, encrypted, and only to the computers you paired with a code. FIND asks the local network
    once, when you press it.
  - REPORT: see PROBLEMS below.
  Programs and models are downloaded at fixed versions and checked (size and SHA-256): an interrupted or
  different file is discarded, never used.
  Scanners on your home network (AirScan / eSCL, WSD) are looked for on the local network only.


WHAT SCN CHANGES ON WINDOWS

  First start: SCN turns off "USB selective suspend" in the Windows power plan in use (powercfg), so Windows
  does not switch off the scanner's USB port. It does not ask for administrator rights and tries again at
  each start until it works. To undo: Control Panel > Power Options > Change plan settings > Change
  advanced power settings > USB settings > USB selective suspend setting.
  ALWAYS ON (SCANNER window, only if you press it): Windows asks for administrator rights once. SCN then
  (1) sets the Windows scanner service (stisvc, "Windows Image Acquisition") to start automatically and to
  restart itself after a crash, (2) turns off USB selective suspend in the power plan, (3) turns off power
  saving for the connected scanner and its USB port, (4) turns off "allow the computer to turn off this
  device" on USB hubs. SCN has no undo button for this: change it back in Services (services.msc), Power
  Options and Device Manager. What it did is listed in sempre_attivo.txt in the program folder. It may then
  open EPSON Scan Settings so that you can set the scanner's own sleep timers.
  If the scanner stops answering, SCN may restart the Windows scanner service (and the Epson scanner
  service, if there is one); when this needs administrator rights, Windows asks you first.
  While it scans, SCN keeps the computer from going to sleep (all systems); this ends when the scan ends.
  On macOS and Linux SCN changes no system setting.


PROBLEMS

  - In SCN press REPORT (or LOG > "report a problem"). It builds a technical report: the log, the settings,
    the scanner model and system information. No photos. If your copy of SCN has a report address
    configured, the report is sent over the internet to it; if not, it is saved as SCN_report_<date>.zip
    next to the archive folder (SCANS, or SCANSIONI) and you send it by hand to the person who gave you SCN.
  - Windows, if SCN does not open: open the folder "programma", double-click DIAGNOSI.bat and send the file
    diagnosi.txt it creates.
  - macOS: send install.log, avvio.log and log.txt from the SCN folder in your home folder.
  - Linux: send log.txt (in "programma").


LICENCE

  SCN is free software, GNU General Public License version 3 or later (GPL-3.0-or-later): see LICENSE.
  CREDITS.txt thanks the people and projects SCN stands on; THIRD_PARTY_LICENSES.txt lists every component
  with its licence; the licence texts are in the folder "licenze". Copyright (C) 2026 Critical Hit Club.
  The source code of the SANE scanner drivers that ship ready-made in the Windows package (folders "sane" and
  "sane_extra") is published next to each release, in the file SCN_sorgenti_SANE_1.4.0.zip.
  LEGGIMI.txt is the full manual and the list of changes, in Italian.
