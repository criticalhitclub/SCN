# SCN

**Free, open-source scanning app for photo archives, film and documents.**
Put the prints on the glass, press **SCAN ALL**: SCN finds every photo, scans it, straightens it and cuts it out along the real edge of the paper — deckled, torn, rounded or white-bordered. It converts colour and black-and-white negatives and slides with colour that stays consistent across the roll, cleans dust, restores faded prints, matches every back to its front and turns written pages into clean PDFs.

Windows 10/11 · macOS 13.4+ (Apple Silicon and Intel) · Linux — English, Italiano, Français, Español, Deutsch.
Made by Critical Hit Club · GPL-3.0-or-later · **[Download the latest release](../../releases/latest)**

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/scn-dark.png"><img src="docs/img/scn-light.png" alt="The SCN window: the glass with eight prints on the left, the controls in the middle, the finished photos on the right"></picture>

> **SCN is just getting started.** It went public in December 2026 and we are completely open to improving it and turning it into a more complete piece of software. Tell us what doesn't work, what's missing and which scanner you use: every report, issue and idea is read, and SCN is updated regularly.

---

## Contents

- [Why SCN](#why-scn)
- [Download and install](#download-and-install)
- [Quick start](#quick-start)
- [What it does](#what-it-does)
  - [Prints: detection and cutting](#prints-detection-and-cutting)
  - [Fronts and backs](#fronts-and-backs)
  - [Cut lab](#cut-lab)
  - [Film: negatives and slides](#film-negatives-and-slides)
  - [Restoration](#restoration)
  - [Animation](#animation)
  - [Documents and PDF](#documents-and-pdf)
  - [Reading (text recognition)](#reading-text-recognition)
  - [People](#people)
  - [Labels and photo data (IPTC)](#labels-and-photo-data-iptc)
  - [Names, folders and copies](#names-folders-and-copies)
  - [Shared scanner](#shared-scanner)
  - [Colour management](#colour-management)
  - [Inbox folder, other scanners and cameras](#inbox-folder-other-scanners-and-cameras)
- [Supported scanners](#supported-scanners)
- [Files and archive layout](#files-and-archive-layout)
- [Privacy and network](#privacy-and-network)
- [What SCN changes on Windows](#what-scn-changes-on-windows)
- [Architecture](#architecture)
- [Running from source](#running-from-source)
- [Repository layout](#repository-layout)
- [Building the packages](#building-the-packages)
- [Updating](#updating)
- [Problems and reports](#problems-and-reports)
- [Contributing](#contributing)
- [License and credits](#license-and-credits)

---

## Why SCN

Scanning a family archive with the software that comes with a flatbed means one crop at a time, one dialog at a time. SCN was built for the opposite: a box of old prints, a few film strips, a pile of letters — and an afternoon. The scanner does one preview, SCN does the rest:

- **many prints per pass**, each found, straightened and cut out on its own;
- **real edges**, not rectangles: deckled borders, torn corners, round and oval prints, Polaroid-style frames, card mounts;
- **film without guesswork**: frame detection on the holder, density-based inversion measured on the whole roll;
- **no lost originals**: every raw scan is kept untouched; cuts, colour and restoration are always redone from it;
- **one window, no setup**: drivers, Python and models ship inside the package.

Everything runs on your computer. Nothing is uploaded.

---

## Download and install

Go to **[Releases](../../releases/latest)** and download the zip for your system.

| File | System | Size |
|---|---|---|
| `SCN_5.34_win64.zip` | Windows 10 / 11, 64-bit | ~250 MB |
| `SCN_5.34_mac.zip` | macOS 13.4 (Ventura) or newer, Apple Silicon and Intel | ~470 MB |
| `SCN_5.34_linux.zip` | Linux | ~4 MB (downloads its runtime on first start) |
| `SCN_sorgenti_SANE_1.4.0.zip` | Source code of the SANE drivers shipped in the Windows package (GPL) | ~300 MB |

### Windows

1. Unzip the **whole** archive into a folder you can write to (for example `Desktop\SCN`). Do not run it from inside the zip.
2. Double-click **SCN** (the red icon, `SCN.exe`). If Windows shows *"Windows protected your PC"*: **More info → Run anyway** (SCN is not code-signed yet).
3. The first start puts an SCN shortcut on your desktop.

Python, OpenCV, the SANE drivers, the TWAIN helper and the models are already inside the folder — nothing to install.

### macOS

1. Double-click the zip. You get a folder with **Install SCN**, a short video showing every step, and a README.
2. Double-click **Install SCN**. macOS stops it the first time (SCN is not notarized yet): press **Done**, then **System Settings → Privacy & Security → Open Anyway**.
3. *Install SCN* copies SCN into Applications and opens it. From then on, open SCN from Applications.
4. On first start SCN asks where to keep your scans (Desktop, Documents, Pictures, Downloads or another folder) and creates the `SCANS` folder there.

The app bundles its own Python runtimes for arm64 and x86-64 and downloads nothing at start.

### Linux

```sh
unzip SCN_5.34_linux.zip && cd SCN
sh SCN.sh
```

The first start prepares a private Python runtime (python-build-standalone 3.13 if no Python 3.12 or 3.13 is installed) and the packages from PyPI, at fixed versions — it needs internet and a few minutes. USB scanners need SANE (`sudo apt install sane-utils` or your distribution's equivalent). SCN opens in your web browser.

---

## Quick start

1. **Turn on the scanner**, put the photos on the glass with some space between them, close the lid.
2. **SCAN ALL.** The line above the button says what will happen (*preview → detect → scan*, *preview → frames → 3200 dpi*, *inbox empty → detect → crop*…). SCN previews, finds each item, scans it at the chosen resolution and cuts it out. Before scanning you can drag the corners and sides of any box on the preview.
3. **Backs:** set *side* to **BACK** (or leave **AUTO**), turn the same prints over and press SCAN ALL again. Each back is matched to its front.
4. **Film:** choose the source (or AUTO), put the holder on the glass, press **PREVIEW ONLY** to see the frames, then **SCAN ALL**.
5. **Documents:** switch the top tab to **DOCUMENTS**, scan the pages (glass or feeder), then **MAKE PDF**.
6. **Not happy with a cut?** Press **CUT LAB** on the photo's card.
7. **Names:** click the name on a card and type. The copy with the new name appears in `cut/named`; the file in `cut` keeps its number, which ties front, back and raw scan together.

---

## Short tutorials

Three short videos show the main things.

**Animation: every scan is a frame** (the drawings are a simulated shoot, not real scans)

https://github.com/user-attachments/assets/dc1089c8-f4de-48f0-ba4c-f110017ba65d

**Photos: rotate, rename, right-click, delete and undo, one preset for many**

https://github.com/user-attachments/assets/38a32436-b12d-4f6c-9481-71d4d5f4bc34

**Film looks, cut lab, labels in the LOG**

https://github.com/user-attachments/assets/a7acff69-78dd-4767-8832-122b45f04897

Step by step, seven slower videos of 10 to 30 seconds, one for each part of SCN:

| | |
|---|---|
| [1. Scan a glass of photos](docs/video/01_Scan_a_glass_of_photos.mp4) | eight photos on the glass, eight files |
| [2. Fix a photo](docs/video/02_Fix_a_photo.mp4) | rotate, name, right-click, delete and undo |
| [3. Cut lab](docs/video/03_Cut_lab.mp4) | change the shape and the edge of a cut |
| [4. Retouch](docs/video/04_Retouch.mp4) | levels, compare, zoom |
| [5. Film looks and LUTs](docs/video/05_Film_looks_and_LUTs.mp4) | 66 films, or your own LUT |
| [6. Presets on many photos](docs/video/06_Presets_on_many_photos.mp4) | one look on many photos, or on every new scan |
| [7. Labels and data](docs/video/07_Labels_and_data.mp4) | write titles, people, places inside the files |

---

## What it does

### Prints: detection and cutting

The cutting engine (`engine.py`, ~8,700 lines) works on the uncut scan and is deterministic: the same raw scan always gives the same cut, pixel for pixel.

![SCAN ALL: eight prints on the glass are found, straightened and cut in one go](docs/img/scan-all.gif)

- **Detection on the preview.** One low-resolution pass of the whole glass; SCN separates each print from the scanner bed by colour, texture and edge evidence, and proposes one box per item. Boxes can be moved, resized, added or deleted by hand before the real scan.
- **One high-resolution scan per item** (or the whole glass, depending on the scanner).
- **The resolution you see is the resolution you get.** The slider offers only the real steps of the scanner in use, up to its optical resolution (film up to 6400 dpi); steps that a driver only interpolates are left out. If a scanner gives less than was asked, the file carries the real number: SCN never enlarges a scan. The dpi written in each file is checked against its pixels.
- **Straightening** from the paper edges, then **cutting along the real outline**. Shape families:
  - *straight* rectangles, *white border* prints (keeps the border), *deckled* edges (keeps every tooth), *follow edge* for any irregular outline, *polygon* for cut-down prints, *instant* (Polaroid, Instax and peel-apart frames), *card mount* (cabinet cards, CDVs), *torn pieces* (each fragment kept), *oval* (round and oval prints), *rounded* (four equal round corners), and *by hand*.
  - Round and oval prints are cut on their real shape; PNG files keep transparency outside the paper.
- **INSTANT** (in *cut*): turn it on for instant photos. SCN knows 13 formats — Polaroid 600 / SX-70 / i-Type, Round Frame, Go, Spectra, 500; Instax Mini, Square, Wide; peel-apart 100, 80 and 4×5; roll 20 / 30; Kodak Instant and Fotorama —, looks for their exact paper sizes on the glass and keeps the whole frame, even when it is as white as the lid. Other photos on the same glass are cut as usual. Leave a little space between the prints.
- **WHOLE** (in *cut*): for a sheet as big as the glass. Everything on the glass is saved as one picture, straightened, with nothing cut away. The angle is measured on the edges of the paper or on the lines printed on it; if neither is clear enough the scan is saved as it is, and SCN says so. The picture gets a little larger so that nothing is lost, and the thin triangles at its corners are filled with one flat colour measured on that scan. Tried on real prints, cards and clippings; not yet on a typed page that fills an A4 scanner.
- **Never worse than the scan.** The engine is tuned to keep paper rather than lose it: when the paper is as white as the scanner lid, SCN prefers a safe margin to eating into the border.
- **Depth and passes** for prints: 24-bit or 48-bit, and 1, 2 or 4 passes (the scanner reads the photo several times and SCN averages them: smoother shadows and skies).
- **Parallel cutting.** `cutworker.py` runs the cutter in as many separate processes as the machine allows, so the photos of one pass are cut at the same time. The protocol is length-prefixed pickle messages over stdin/stdout.
- **Recut.** Every cut can be redone from the untouched raw scan (`uncut`), with different settings, at any time.
- **Outline SVG** (optional): the outline of each cut photo saved as a vector file, for printing, laser cutting or layout.
- **Orientation.** An image classifier (PP-ResNet50, OpenCV Zoo) proposes the right way up for each photo; your rotations are remembered as corrections.

![A finished photo: rotate, name, right-click menu, delete and undo](docs/img/fix-a-photo.gif)

### Fronts and backs

- *side* = FRONT, BACK or AUTO. Each back is matched to its front by comparing the outline of the paper, mirrored, to a tenth of a millimetre; uncertain matches are flagged (`_back_TO_CHECK`) and can be picked by hand in a side-by-side chooser.
- A back is saved with the name of its front plus `_back`, so the two always travel together.
- Backs get their own processing: lighter paper, darker writing, pen and stamp colours kept.

### Cut lab

![Cut lab: the shape menu, then white border and the offset of the edge](docs/img/cut-lab.gif)

A full-screen editor for a single photo, working on its raw scan:

- **Shape**: one menu with every family above, each with its icon and a line that says what it is for; **edge** controls — *detail* (every tooth ↔ smooth), *offset* (tighter ↔ looser, in mm) and *detection* (only sharp edges ↔ faint edges too) — per-side offsets in mm with **find edge**, and per-corner choices.
- Tools: **frame** (drag sides, corners, the middle; rotate with the round handle), **side** (lock one side on a straight edge of the scan), **corner**, **add**, **erase**, **snap**, **zone** (tell SCN what is inside a box), **pick** (sample the paper or the background), **smooth**, **level** (draw a line that should be horizontal or vertical: the photo is straightened to it).
- Views: raw scan + cut, result, before/after, edge map, zoom. Undo/redo. **Next weak spot** jumps to the part of the outline the engine is least sure about. **Apply** recuts from the raw scan.

### Film: negatives and slides

Film is handled by `film.py` and scanned through the scanner's transparency unit (lid light).

- **Formats.** 35 mm: 24×36, half frame, panoramic. 120: 6×4.5, 6×6, 6×7, 6×8, 6×9, 6×12, 6×17. **Custom** frame length from 12 to 250 mm for anything else. AUTO detects the format from the holder.
- **Frame detection** on a quick preview of the holder: frames, gaps and rebates are found from density profiles; frames can be added, straightened, re-detected, snapped, deleted, with undo/redo.
- **Colour negatives — density inversion.** The orange mask is measured on the film base (the clear rebate between frames), then each channel is converted to density and normalised with **roll statistics**: black and white points per channel measured across all the good frames of the roll, so every frame of a roll shares the same colour. Frames that are under- or over-exposed, fogged or flat do not vote on the roll's light and colour; a frame much warmer than the rest (tungsten light) is corrected more. Tone can be set **per frame** or for the **whole roll**.
- **Black and white negatives and slides** are handled separately (b/w keeps its neutral tone; slides are not inverted).
- **Image controls**: exposure (−2…+2 stops), contrast, temp, tint (green ↔ magenta), sharpen. Double-click resets.
- **Neutral white eyedropper**: click something that was white or grey, and temp and tint follow for the whole roll. The same dropper is in the edit window, for prints and finished photos. It never throws the rest of the picture to the opposite colour: on an old print, where the paper is more yellowed than the image, it goes only as far as shadows and mid-tones allow, and says so.
- **Depth and passes**: 24-bit or 48-bit (16 bits per channel) scans; 1 or 2 passes (aligned and averaged: less noise in dense shadows, useful for slides and very dark negatives).
- **Dust cleaning with infrared** where the scanner has an IR channel: the IR image is aligned to the red channel, defects are rebuilt from their surroundings and grain is put back over the repair. IR is never used on silver black-and-white film (it is opaque to IR).
- **Output**: a 16-bit TIFF and a JPEG per frame, plus, optionally, the **raw negative** (linear, uninverted) for your own conversion.
- **Continue a roll**: a new holder can be added to the roll of the previous one, so its statistics keep growing.
- **Epson lid light without Epson Scan**: on scanners whose full driver exists only as 32-bit TWAIN (e.g. Perfection V600), a small 32-bit helper (`twain_bridge.py`) switches on the transparency unit and scans the film zones directly.

### Restoration

Optional, per print (`restore.py`). Always applied to a **copy**: the scanned original is never modified, and a **before/after** view (*before*, *after*, *compare* with a sliding split) shows the difference.

- **Dust and scratches**: only small specks and thin lines that stand out from their surroundings much more than the photo's grain are rebuilt; faces are detected (YuNet) and protected — eyes, teeth and highlights are never touched.
- **Faded colours**: per-channel levels (the cyan that fades first leaves prints red/magenta), a little saturation back. Black-and-white and sepia prints keep their tone.
- The restore panel exposes every parameter, with reset per group.

![Levels moved by hand while comparing before and after](docs/img/levels.gif)

- **Presets** (`ritocco.py`): adjust one photo, press **save as preset**, and use that look on others. **While you scan**: the PRESET row in the scan controls gives it to every new photo; it is off until you switch it on and goes back to off when SCN closes. **On photos you already have**: tick them in Output, then **preset ▾**; they are done one by one in the background, never while the scanner works, and the last round can be undone. Marks made by hand on a photo (specks, red eyes) stay its own, and the original is never touched.

![A look saved on one photo, then given to three others](docs/img/presets.gif)

- **Right-click** a finished photo for everything you can do with it: edit, preset or film look, labels, rename, rotate, cut again, file it as the back of another photo, delete. With several photos selected it works on all of them.
- **Delete** (`cestino.py`): the bin on a photo, or several photos selected and **Del**. SCN asks first and lists the files that leave the folder: the photo, its back, the raw scan, the original. **Undo** puts everything back; they leave the disk only with *delete for good*, in FOLDER.

- **Film looks and LUTs** (`lut.py`): the colours of 66 films (colour negative, slides, instant, black and white), each shown on the photo you have open, with an amount slider. **load a LUT** takes your own: `.cube` (1D and 3D), `.3dl`, HaldCLUT images and `.zip` packs. A look works on one photo, on many at once, or on every new scan from the PRESET row, and it can be part of a preset. The looks imitate the colours of a film, not its grain, and come from the [RawTherapee Film Simulation Collection](https://rawpedia.rawtherapee.com/Film_Simulation) (CC BY-SA 4.0). LUTs made for LOG video look too strong on a scan: lower the amount.

![One photo in the colours of 66 films](docs/img/film-looks.png)

- **Panels in their own window** (`pannelli.py`): take EDIT, the cut lab, the cut-out editor of ANIMATION, LOG, PEOPLE, SCANNER, FOLDER, SETTINGS or READING by the title bar and drag it out of SCN, or press the small button next to the ×. It becomes a real window that you can put on another screen, and SCN remembers where it was. While it is open, the photos you open in SCN go there, and what you save there shows in SCN at once. The same button puts the panel back inside. Up to three at a time. Closing SCN closes them too, and asks first if something is not saved.
- **Straighten**, in the same panel right under *preset*: move the slider (−10° to +10°), type the degrees, nudge by 0.1°, or press **level** and draw a line along something that must be straight (the horizon, a wall, an edge of the print). A grid over the photo helps the eye. With **apply**, SCN cuts the photo again from the raw scan at that angle and redoes your edits on it, so turning never costs sharpness; going back to an angle it already had, with the same edits, gives back exactly that file. Also in the right-click menu of a photo (*straighten*). It needs the raw scan of that photo: it is off for film frames, for files that arrived already cut, and for scans made with CUT off or CUT > WHOLE.
- **More tools in the same panel** (`esperto.py`), on every photo and film frame: levels with the histogram, curves per channel, black / grey / white droppers, noise, sharpness, printing dots, red eyes, paper and ink; film balance after the scan on film frames.
- **Zoom** with the wheel or a trackpad pinch, move by dragging or with two fingers, double-click for real pixels: before and after are shown at full resolution.

![Zoom to the real pixels in the before / after panel](docs/img/zoom.gif)

### Animation

The ANIMATION tab turns the scanner into an animation stand (`animazione.py`, `animout.py`, `animatte.py`): every scan is a frame.

- **Frames** come from the scanner (**PREVIEW** shows the glass, **SCAN FRAME** scans the field you placed on it, **RESCAN** replaces the frame you are on), from the inbox folder, from files dropped on the stage (a GIF, APNG or WebP brings all its frames and their timing) and from photos already in the archive (*animate…*). The scans are never touched, and every change can be undone.
- **Several frames from one sheet.** A sheet with many drawings (a 3 × 4 grid, for example) becomes as many frames in one pass, and SCN sees it by itself, as it does with photos (`griglia.py`): after PREVIEW the grid is already drawn and numbered, and a new sheet scanned with SCAN FRAME becomes its frames at once, with one click to keep it whole. The grid is found from small printed crosses (+) at the corners of the cells, from boxes drawn around them, or from the drawings themselves when they sit in regular rows and columns: plain image processing, and nothing is proposed when the layout is not clear. In the **glass** view you can zoom, draw the rectangle, and set *columns*, *rows* and, under *more*, gaps, inset and order. **split sheet** does the same on a sheet already scanned.
- **In register.** Every cell is fitted to its own four marks (`registro.py`), so the sheets of one animation come out in register with each other; the whole sheet of every pass is kept, lossless, in the animation folder. Without marks SCN uses the paper edges when it sees them clearly. A sheet of frames is scanned at the best step of the scanner up to 600 dpi (a drawing of 58 mm comes out about 1360 px wide), *Resolution* lists the real steps with the frame size they give, and frames are never enlarged: SCN says which sheets to scan again for more. A cut-out painted by hand follows its frame when it is put in register or scanned again.
- **Rotation by hand.** Under the frame bar, the **rotation** row turns the selected frames by 0.1° or 1°, or by the degrees you type (−45 to +45, + is clockwise); Alt + , and Alt + . do the same from the keyboard, Alt + arrows move a frame by one pixel. A turned frame is always drawn again from the original scan, in one pass (a cell of a sheet from the kept sheet), so turning never adds up losses. ALIGN says when it replaces changes made by hand.
- **Blank sheets.** SCN makes the paper too (`foglio.py`): **blank sheets** opens a panel where you choose A4 or Letter, columns, rows, the shape of the frame and how many sheets, and MAKE PDF writes a file to print at 100%, with the registration crosses SCN looks for and the frame numbers outside the frames. Print it, draw one frame in each space, scan the sheets: the grid is found by itself and every frame comes out the same size and in register. With one frame on a sheet, use ALIGN after scanning.
- **Cut-out.** One menu for the whole animation: *Off*, *Objects* (anything on the glass: toys, leaves, hands, cut paper; cut out of the scanner lid) or a print shape (*Straight*, *White border*, *Deckled*, *Rounded*, *Oval*, *Polygon*, *Follow edge*) applied to every print in the frame, each left where it lies. A print the chosen shape does not suit stays cut as an object, and the frame is marked. **Edit cut-out** opens one frame with the tools of the cut lab on the left and the filmstrip below: ADD (B) and ERASE (E), each *exact* or *smart edge* (it stops where the object ends), SNAP (M), SMOOTH (S), ZONE (R), the same brush, zoom and keys; hand edits survive a change of shape.
- **Colour and preset.** Colour or black and white, and one preset for the whole animation (the same presets, film looks and LUTs as the photos). It is applied when the animation plays and when it is exported: the stored frames are never changed.
- **Resolution.** Width and height are typed in pixels (with a lock for the proportions, a swap key and ready formats: 16:9, 9:16, 1:1, 4:3, 3:2, 4K). After a PREVIEW the field, the rectangle of the glass that becomes the frame, is moved and resized over the picture: every frame is the same area of the glass. SCN scans it at the first real step of the scanner that is enough and reduces it to the exact size, never enlarged; one line always says the real dpi and pixels. **Frame rate** from 1 to 30 frames per second, with minus and plus keys.
- **Stage:** play, step, loop / once / ping-pong, hold a frame longer, reorder by dragging, duplicate, reverse, onion skin over the neighbouring frames. **Align** puts the frames in register with the first one and says what it used: the printed crosses if there are any, then the paper edges, then the sheet of paper as the largest object. It can be removed again; Alt and the arrows nudge a frame by hand.
- **Animations** live in their own cards: open one again at any time and go on, rename, delete with undo.
- **Export** screen: GIF (hard-edge transparency), **MOV with transparency** (QuickTime Animation written by SCN itself, constant frame rate, every frame a key frame: made for video timelines), PNG sequence, APNG, WebP, and ProRes 4444 or MP4 through ffmpeg when it is on the computer. Several formats in one go; size (full, 1080p, 720p, 540p or typed, never larger than the animation), frame rate, loop and repeats, background, estimated sizes.
- An animation folder copied from another computer is not trusted: it cannot reach files outside itself, and oversized pictures are refused before they are opened.

### Documents and PDF

Use **Documents** to assemble a PDF from scans and existing files. SCN saves one unfinished document per archive. When you reopen Documents, choose **resume draft** or **start new**. Starting over keeps the page files in the document folder.

1. Scan on the glass or with the feeder. You can also use **add files** or drop images, multi-page TIFFs and scanned PDFs onto the preview or page list. PDF import expects one scanned image per page in file order. It does not render text or vector graphics.
2. Select a thumbnail to inspect a page. Drag thumbnails to reorder them, or use the arrow buttons below the preview. With a thumbnail focused, use the arrow keys to select and **Alt + arrow** to move. Rotate or remove the selected page as needed. Rotation leaves the original intact. Removed pages go into a subfolder of the document folder.
3. Use **PDF · A4** to check size and margins. Restore any missing files and click **check again**, or remove those entries. Select **searchable** for local text recognition, then **MAKE PDF**. Text recognition can correct orientation unless you set it manually. An interrupted or failed export keeps the draft for another attempt.

Scanning and PDF options

- from the glass or from the **feeder** (WIA and 64-bit TWAIN on Windows, SANE on Linux and macOS, network scanners over eSCL / WSD; single- or double-sided);
- **deskew** from the text lines, up to 35 degrees, **blank page** detection (the empty back of a one-sided sheet), **clean paper** (yellowed background, shadows and folds go white, ink stays — colour, grey or black and white), **punch-hole removal** along the margins, small slips (receipts, tickets) cropped to their content;
- **MAKE PDF**: A4 portrait pages (landscape only for originals that would not fit at their real size), each original at its **true size**, centred; full-page documents fill the page. The writer streams one page at a time, so even a whole archive does not fill the memory.

### Reading (text recognition)

**READING** reads the text on documents and on the photos in the archive, entirely on your computer, and writes it into `catalog.csv` so the archive becomes searchable in any spreadsheet.

- **Standard reader**: PP-OCRv6 through RapidOCR on ONNX Runtime (~30 MB of models) — stamps, printed text, photo studios, cities, paper brands, dates. 1–3 seconds per page.
- **Optional readers** for difficult handwriting, downloaded only if you choose one, run locally with [llama.cpp](https://github.com/ggml-org/llama.cpp) (Vulkan on any GPU brand, CPU fallback): **ITA-OCR** (~1.2 GB, Italian), **German HW** (LightOnOCR, ~1.5 GB, historic German handwriting), **PaddleOCR-VL** (~2 GB, multilingual), **olmOCR 2** (~6 GB), **Qwen3.5 9B** (~6.5 GB, also extracts dates, places and names).

### People

**PEOPLE** groups the faces found in your finished photos so you can sort the archive by person (`volti.py`). Two small OpenCV Zoo networks run inside OpenCV, no GPU needed: **YuNet** finds faces and landmarks, **SFace** computes a face embedding; similar embeddings are clustered into *proposals*. You give the names, merge and split groups. SCN never names anyone by itself and never searches outside your archive.

### Labels and photo data (IPTC)

**LOG** lists every scan. Select one photo or many (Ctrl, Shift, or the square next to a day for the whole day) and write their data on the right (`iptc.py`). In Output, **right-click** a photo, or several selected ones, and choose **labels and data** to open the LOG on them.

![Three photos selected in the LOG get the same labels and collection](docs/img/info.gif)

- **Labels** go on and off many photos at once, without touching the other labels each photo has. Click a label in the list to see only those photos; the search also looks in labels and titles.
- **Fields**: title, headline, description, people shown, organisations, event, date (also partial: `1958`, `1958-07`); sublocation, city, province or state, country, country code; author, role, credit line, email, website, copyright notice, terms of use; collection or source, inventory number, the physical object, job identifier, instructions, description writer.
- **Only what you change is written.** Where the selected photos have different values the field says so, and stays as it is unless you type in it. **Undo** takes back the last save.
- **A standard, inside the file**: 26 fields of **IPTC Core and Extension** as XMP (labels are its keywords), in PNG, JPEG and TIFF.
- **Nothing is lost.** What SCN reads by itself (text and date on the back, kind of original) stays unless you change it. If Lightroom, ExifTool or another program wrote the metadata, SCN keeps all of it and only adds what is missing.
- **The image is not touched**: only the text packet inside PNG, JPEG or TIFF changes, never the pixels. Your fields follow the photo in `cut/named`, in `export` and in the FOLDER copies.

### Names, folders and copies

![Click the name on a card and type](docs/img/names.gif)

- Click the name on a card to rename a photo; the copy with the new name goes to `cut/named`.
- **FOLDER ▾ → settings** (off until you switch it on): SCN keeps tidy copies of the finished photos in a folder of yours, with the names, subfolders, formats and resolutions you choose, plus a safety copy on another disk (`copie.py`). SCN only touches files it wrote itself: a copy you edited is never overwritten.

### Shared scanner

One scanner, several computers (`condivisione.py`, off until you turn it on in the **SCANNER** window): the scanner stays plugged into one computer and the other copies of SCN on the same network take turns using it. Pair them once with a code; the connection is encrypted and local only.

### Colour management

- Output colour space **sRGB** or **Adobe RGB**, with the ICC profile embedded in every file (`colour.py`).
- **IT8 calibration**: scan an IT8 target (reflective on the glass, or the slide target as SLIDE), pick the reference file that came with it; SCN finds the patches by itself, fits a 3×3 correction matrix (white stays white) and shows ΔE before and after. Calibration is stored per medium (prints, slides).
- File formats: **PNG** (default, transparency for shaped photos), **TIFF**, **JPEG**, **JPEG XL** (when available); 24-bit or 48-bit.

### Inbox folder, other scanners and cameras

- **Inbox** (`SCANS/inbox`): anything saved there — by another scanner program, a phone, a network folder — is picked up as soon as its size is stable, then detected and cut like a scan from the glass. Prints get a resolution guessed from an A4 glass; film goes through the film pipeline.
- **Camera RAW** files (DNG, CR2, CR3, NEF, ARW, ORF, RW2, RAF, PEF, SRW) are read with rawpy/LibRaw.
- **Camera scanning** (prints and documents): point your camera's tethering app (EOS Utility, NX Tether, Imaging Edge, X Acquire, Lumix Tether, digiCamControl…) at the inbox folder and each shot appears in SCN as it is taken. Film photographed with a camera is not supported yet: film goes through the scanner's transparency unit.

---

## Supported scanners

SCN talks to scanners through several back-ends and picks the best one automatically. The **SCANNER** window lists what it finds, shows status, real optical limits and lets you choose.

| Back-end | Systems | Notes |
|---|---|---|
| **WIA** | Windows | Native Windows Image Acquisition; flatbed and feeder; full error decoding and automatic recovery of the scanner service. |
| **TWAIN 64-bit** | Windows | Through `scanengine` (MIT). |
| **TWAIN 32-bit helper** | Windows | `twain_bridge.py` in a bundled 32-bit Python with pytwain, run as a separate process; used for drivers that only exist as 32-bit TWAIN (e.g. Epson Scan for the Perfection V600) — lid light, film zones, 16-bit. |
| **SANE** | Windows, macOS, Linux | About 2,200 scanner models by name in SANE's own lists: SANE rates about 1,570 of them "complete" or "good", and about 500 were never tested, not even by SANE. These are SANE's words, not our tests. On Linux and macOS SCN also understands the option names of the external drivers (sane-airscan, HPLIP, Brother brscan, Epson iscan / ImageScan, Samsung / HP unified driver): these paths are checked against simulated drivers, not on real devices. On Windows SCN ships the MSYS2 build of SANE 1.4 (~60 back-ends: epson2, coolscan2/3, genesys, gt68xx, plustek…), which revives many scanners that no longer have a Windows 10/11 driver (Nikon Coolscan, older Epson Perfection, Canon LiDE, Plustek OpticFilm…); USB scanners need Microsoft's generic WinUSB driver, and SCN explains how to assign it in Device Manager. On Linux and macOS SCN uses the system SANE (`sane-utils` / `brew install sane-backends`). |
| **eSCL / AirScan (Mopria)** | all | Driverless network scanning for most multifunction printers of the last decade (HP, Canon, Epson, Brother, Kyocera, Xerox, Ricoh…), found by Bonjour/mDNS (`_uscan._tcp`); also over USB with pyusb + libusb. Glass and document feeder; 48-bit prints when the scanner offers RGB48; also through private networks such as Tailscale. |
| **WSD, IPP Scan** | Windows | Network scanners that speak a public protocol, through `scanengine`. |
| **Image Capture (ICA)** | macOS | Through ImageCaptureCore. |
| **Inbox folder** | all | Any device or program that can save a file. |

If the scanner you chose is unplugged and another one answers, SCN says which one it is using, follows the real limits of that scanner and goes back to yours by itself when it returns. **AUTO** looks for film only on scanners that can light it.

**Is my scanner supported?** In the SCANNER window type brand and model: SCN looks it up in a built-in list of about 4,500 models taken from the public lists of SANE, sane-airscan and ipp-usb (`scanner_noti.json`), and tells you which way to use on your system. It never installs drivers by itself. A model that is not listed may still work through its Windows or macOS driver, over the network, or through the inbox folder.

Developed and tested daily on the **Epson Perfection V600**, tested on the **Epson Perfection V850** and, by the beta testers, on office multifunction printers over the network and on Linux. A *speed* profile is measured per scanner so progress estimates match the hardware.

---

## Files and archive layout

New archives use English names; archives made with earlier versions (`SCANSIONI`, `pronte`, `grezze`…) keep their names and keep working (`layout.py`).

```
SCANS/
  cut/          finished photos, fronts and backs (a back = its front's name + _back)
  uncut/        every scan exactly as it came from the scanner: no colour, no dust removal, not cut
  documents/    document pages
  animations/   one folder per animation: its frames, cut-outs and settings (appears when used)
  inbox/        files from other programs, cameras, phones
  export/       copies exported as TIFF / JPEG and PDFs (appears when used)
  log.csv       one line per scan
  catalog.csv   what is written on the photos (and catalog_backs.csv for the backs)
  .scn/         thumbnails, faces and names, cut settings, unrestored copies — keep it with the archive
```

- Windows and Linux: `SCANS` is next to the program. macOS: in the folder chosen on first start. The archive folder can be moved from **FOLDER ▾ → settings → archive → CHOOSE FOLDER**.
- `log.txt` (program folder) is the technical log.

---

## Privacy and network

Your photos, scans, faces and text are **never uploaded**. SCN works offline and sends **no statistics**. It goes online only in these cases:

- **New versions**: at start SCN asks GitHub once (`api.github.com/repos/criticalhitclub/SCN/releases/latest`) which is the latest release and shows a notice if there is a newer one. Nothing about you or your photos is sent; press **UPDATE** and SCN downloads it from GitHub, checks its SHA-256 and installs it. Nothing installs by itself unless you turn on **SETTINGS → updates → install by itself when SCN closes**. To stop the check: **SETTINGS → updates → OFF**.
- **Linux** (and Mac when SCN.sh is run by hand), first start: Python 3.13 from python-build-standalone (~25 MB) if needed, and numpy, opencv-python-headless, Pillow, onnxruntime from PyPI (optional pyusb, rawpy).
- **Photo orientation model** (~100 MB, OpenCV Zoo on GitHub): inside the Windows and Mac packages; downloaded in the background on Linux.
- **Reading** engine (rapidocr, onnxruntime) from PyPI if missing; **optional readers**: llama.cpp from GitHub and the chosen model from Hugging Face (1–7 GB), only when you choose one.
- **People**, first use: two face models (~39 MB) from Hugging Face.
- **Windows**: the 32-bit Python and pytwain for the TWAIN helper, and the SANE drivers from the MSYS2 mirror, only if their folders are missing.
- **Clean with AI** (noise): the SCUNet model (77 MB) from Hugging Face, only when you press *download the model*.
- **REPORT**: only when you press it (see below).

Programs and models are fetched at fixed versions and checked against the size and SHA-256 written in `verifica.py` (SANE packages against the MSYS2 index): an interrupted or different file is discarded, never used.
- Network scanners (eSCL, WSD) are searched on the **local** network only.
- **Shared scanner** (SCANNER window): off until you turn it on. Then SCN answers on ports 8790 (TCP, encrypted, paired computers only) and 8791 (UDP, search) of the **local** network. **FIND** asks the local network once, when you press it.

---

## What SCN changes on Windows

- **First start**: turns off *USB selective suspend* in the active power plan (`powercfg`, no admin rights), so Windows does not cut power to the scanner's USB port.
- **ALWAYS ON** (SCANNER window, only if you press it; Windows asks for admin rights once): sets the scanner service (`stisvc`) to start automatically and restart after a crash, disables USB selective suspend, turns off power saving for the scanner and its USB port and for USB hubs. What was changed is listed in `sempre_attivo.txt`; there is no automatic undo (Services, Power Options, Device Manager).
- If the scanner stops answering, SCN may restart the Windows scanner service (and the Epson service); if that needs admin rights, Windows asks first.
- While scanning, SCN keeps the computer awake (all systems), until the scan ends.

On macOS and Linux SCN changes no system setting.

---

## Architecture

```
window.py ──(pywebview: WebView2 on Windows, WKWebView on macOS)──┐
                                                                   ▼
                     ui.html  ◄── HTTP + Server-Sent Events ──►  server.py  (127.0.0.1:8765)
                     single page, no framework                   │
                                                                 ├─ core.py        archive, scan jobs, settings, inbox watcher
                                                                 ├─ scanners.py    back-end selection (WIA, TWAIN, SANE, eSCL, WSD, ICA)
                                                                 │    ├─ scan_proc.py      one scanner pass in its own process
                                                                 │    ├─ twain_bridge.py   32-bit TWAIN helper (py32)
                                                                 │    ├─ sane.py, escl.py, scanengine_lite.py, scandrivers_pubblici.py
                                                                 ├─ engine.py      detection, straightening, cutting   ◄── cutworker.py ×N
                                                                 ├─ film.py        frames, density inversion, roll statistics
                                                                 ├─ restore.py     dust, scratches, fading · esperto.py  levels, curves, noise · ritocco.py  presets · lut.py  film looks, LUTs · cestino.py  deleting
                                                                 ├─ documenti.py   pages; pdfout.py  PDF writer
                                                                 ├─ animazione.py  animations; animout.py  GIF, MOV and the other files; animatte.py  cut-out
                                                                 ├─ colour.py      ICC output, IT8 calibration
                                                                 ├─ ocr.py, deep.py  reading; volti.py  people
                                                                 └─ layout.py      archive names
```

- **Process model.** `window.py` opens the native window in about a second and shows the loading screen (the SCN logo, drawn on paper and animated with SCN's own Animation section) while `server.py` (the engine) starts as a separate process; the window switches to the app as soon as the engine answers. Scanner passes (`scan_proc.py`), the TWAIN helper and the cutters run in their own processes so they can be stopped, and a stuck driver never freezes the interface. If no native web view is available, SCN opens in the default browser.
- **Stack.** Python 3.13, NumPy, OpenCV, Pillow, ONNX Runtime; the interface is one self-contained HTML file (`ui.html`) with runtime translation (`lingue/*.json`, 5 languages) and CSS themes (`temi/`). Light or dark follows the system at every start.
- **Robustness.** Watchdog and health checks on the scanner, automatic retry and recovery of WIA errors, a crash marker that offers a report on the next start, queued reports when offline.

---

## Running from source

```sh
git clone https://github.com/criticalhitclub/SCN.git
cd SCN
python3 -m venv .venv && . .venv/bin/activate      # Python 3.12 or 3.13
pip install -r programma/requirements.txt          # numpy, opencv-python-headless, Pillow, onnxruntime
pip install rawpy==0.28.0 pywebview==6.2.1         # optional: camera RAW, native window
python programma/server.py                         # or: python programma/window.py   (native window)
```

Then open `http://127.0.0.1:8765/` if the browser does not open by itself. The launchers do all of this for you: `sh SCN.sh` on Linux and macOS, a double-click on `SCN.command` on macOS or on `SCN.bat` on Windows (which needs Python from python.org). Your scans go to `SCANS`, next to `programma`; git ignores them, and everything else SCN writes while it runs. Scanner access needs the relevant system pieces (SANE on Linux; on Windows WIA works out of the box, TWAIN 32-bit needs the `py32` helper runtime that the Windows package ships).

---

## Repository layout

The repository has the same shape as the packages: the launchers at the top, the program in `programma`.

| Where | What |
|---|---|
| `SCN.bat`, `SCN.command`, `SCN.sh` | start SCN from source on Windows, macOS and Linux |
| `programma/` | the program: `server.py` (local web server), `ui.html` (the interface), `core.py` (scanner and archive), `engine.py` (cutting), `film.py`, `restore.py`, `esperto.py`, `window.py`… |
| `programma/lingue/`, `programma/temi/` | translations and looks |
| `programma/rullini/` | the film looks |
| `programma/licenze/` | licence texts |
| `programma/DIAGNOSI.bat` | Windows check-up, for when SCN does not open |
| `docs/` | text manuals shipped in the packages; the pictures of this page (`docs/img`) |
| `strumenti/` | package builder and tests; `strumenti/mac` is what the macOS app is made of |

---

## Building the packages

`strumenti/crea_pacchetto.py` builds the three release zips from a working copy:

```sh
python3 strumenti/crea_pacchetto.py --unix                                  # Linux zip
python3 strumenti/crea_pacchetto.py --riusa <previous win zip> --tempo 140   # Windows zip (reuses unchanged, already-compressed files)
python3 strumenti/crea_pacchetto.py --mac --riusa <previous mac app zip>     # macOS zip (signed SCN.app inside "Install SCN")
```

Packages never contain the builder's archive, logs or personal corrections. `strumenti/prepara_mac_runtime.py` prepares the embedded Python runtimes for the Mac app.

---

## Updating

SCN tells you when a new release is out (see [Privacy and network](#privacy-and-network)). From 5.32 on, press **UPDATE** in the notice: SCN downloads the new version, checks it, closes and opens again; if the new version does not start, the one you had comes back. Your archive is not touched. Updating by hand:

- **Windows / Linux**: close SCN, unzip the new version **over the old one** and replace the files when asked. Your `SCANS` folder is not in the zip and is never touched.
- **macOS**: run the new **Install SCN**; it replaces the app in Applications. Your archive stays in the folder you chose.

---

## Problems and reports

- In SCN press **REPORT** (or LOG → *report a problem*). It builds a technical report — log, settings, scanner model, system information, **no photos**; your account name and computer name are removed from every file — and sends it to the SCN team, or, if no report address is configured in your copy, saves it as `SCN_report_<date>.zip` next to the archive so you can send it by hand. Reports made offline are queued and sent at the next start.
- **Windows**, if SCN does not open: run `programma\DIAGNOSI.bat` and send the `diagnosi.txt` it creates.
- **macOS**: send `install.log`, `avvio.log` and `log.txt` from the SCN folder in your home folder.
- **Linux**: send `programma/log.txt`.

Bug reports and ideas are also welcome as [GitHub issues](../../issues). We are fully open to suggestions: requests for new scanners, features and fixes are what shapes the next versions.

---

## Contributing

Ideas, reports and pull requests are welcome, in English or Italian. You do not need to write code: the **REPORT** button is enough.

- **Small, self-contained pull requests** are the easiest to accept: we read them, try them and, when they fit, merge them, so the change stays in the history under your name. We may add a fix of ours on top.
- **When a proposal has to be adapted**, we may write it again inside SCN and close the pull request without merging it. In that case you are thanked by name in the README, in `CREDITS.txt` and in the release notes, and we tell you why.
- For something big, open an issue first, so nobody works for nothing.
- What you send is published under the same license as SCN (GPL, version 3 or later). Please do not attach private photos or documents to a pull request.

## License and credits

SCN is free software: you can redistribute it and/or modify it under the terms of the **GNU General Public License, version 3 or later** — see [`LICENSE`](LICENSE). Copyright © 2026 Critical Hit Club.

SCN stands on the work of many people:

- Special thanks to **[TheTartalex](https://github.com/TheTartalex)**, whose proposal (pull request #1) is behind much of 5.32: levels and curves in the before / after panel, one-click update, shared scanner, SETTINGS and FOLDER windows, true black and white, 16-bit export, ARM support; and whose **filmscan** (MIT) gave the ideas and thresholds for roll colour classes and infrared dust cleaning.
- Thanks to **[sickn33](https://github.com/sickn33)**, who found and reported three faults in reading files with several pages (pull requests #2, #3 and #4), fixed in 5.32, and wrote the straightening of very tilted documents (pull request #5).
- **scanengine** (`scanengine_lite.py`, `scandrivers_pubblici.py`, MIT) — WIA, TWAIN, eSCL/AirScan and WSD acquisition.
- **SANE** and **MSYS2** — the scanner drivers shipped for Windows (GPL with the SANE exception). Their complete source code is published next to every release as `SCN_sorgenti_SANE_1.4.0.zip`.
- The list of known scanners (`scanner_noti.json`) is made of facts from the description files of **sane-backends** (GPL 2 or later; `utsushi.desc` GPL 3 or later), the compatibility list of **sane-airscan** (Alexander Pevzner, GPL 2 or later with the SANE exception) and the quirks list of **ipp-usb** (OpenPrinting, BSD 2-Clause). The words about support are theirs.
- **Python**, **NumPy**, **OpenCV**, **Pillow**, **ONNX Runtime**, **RapidOCR / PaddleOCR**, **rawpy / LibRaw**, **pywebview**, **zeroconf** and the other packages in [`THIRD_PARTY_LICENSES.txt`](THIRD_PARTY_LICENSES.txt).
- **OpenCV Zoo** models: YuNet (Shiqi Yu), SFace, PP-ResNet50 (PaddlePaddle).
- Optional readers, downloaded on request: llama.cpp (ggml), Qwen3.5, ITA-OCR, olmOCR 2, LightOnOCR (Historic German Handwriting), PaddleOCR-VL.
- Fonts: **Inter** (SIL OFL 1.1), **Yellowtail** by Astigmatic (Apache 2.0).
- **pytwain** (GPL-2.0), used only by the separate 32-bit TWAIN helper process.

Full list with licences and copyright lines: [`CREDITS.txt`](CREDITS.txt), [`THIRD_PARTY_LICENSES.txt`](THIRD_PARTY_LICENSES.txt) and the [`programma/licenze/`](programma/licenze) folder. The full manual and change log, in Italian, is [`docs/LEGGIMI.txt`](docs/LEGGIMI.txt).

Epson, Perfection, Nikon, Coolscan, Canon, Plustek and the other names mentioned are trademarks of their owners; SCN is an independent project, not affiliated with them.
