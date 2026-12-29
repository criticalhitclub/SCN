#!/bin/sh
# SCN su macOS e Linux. La prima volta prepara TUTTO da solo (serve internet, qualche minuto): un Python suo dentro la
# cartella di SCN (.python, non tocca il sistema) e le librerie. Poi apre l'app nel browser. Le volte dopo parte subito.
# Mac: questo file lo avvia SCN.app (doppio clic sull'icona SCN); a mano: sh SCN.sh
# Scanner: quelli di rete (eSCL/AirPrint, WSD), quelli visti da Acquisizione Immagine (Mac) e la cartella ARRIVO
# funzionano subito; quelli USB su Linux passano da SANE (sudo apt install sane-utils). WIA e TWAIN sono solo di Windows.
cd "$(dirname "$0")" || exit 1
OS=${SCN_OS:-$(uname -s)}; ARCH=${SCN_ARCH:-$(uname -m)}
# (5.32, di TheTartalex) il processore vero: un terminale sotto Rosetta dice x86_64 anche su un Mac Apple Silicon
[ "$OS-$ARCH" = Darwin-x86_64 ] && [ -z "$SCN_ARCH" ] && [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ] && ARCH=arm64
if [ "$OS" = Linux ] && [ "$(getconf LONG_BIT 2>/dev/null)" = 32 ]; then
  echo "SCN needs a 64-bit system / A SCN serve un sistema a 64 bit ($ARCH)"; exit 1
fi
# (4.17) Python portatile: python-build-standalone (lo stesso che usa uv), versione e impronte fisse
PBS_TAG=20261026; PBS_VER=3.13.18
# (5.31) librerie a versione fissa: le stesse dei pacchetti Windows/Mac. Un aggiornamento fatto da altri non cambia SCN.
REQ="numpy==2.5.5 opencv-python-headless==5.0.0.93 pillow==13.0.0"
OPT_ORT="onnxruntime==1.32.0"; OPT_WEB="pywebview==6.2.1"
OPT_EXTRA="pyusb==1.3.1 rawpy==0.28.0 zeroconf==0.154.0"; OPT_MAC="pyobjc-framework-ImageCaptureCore==13.1"
if [ "$OS" = Darwin ]; then                                   # (5.32) Mac Intel e macOS 13: le ultime versioni che ci girano
  OSM=${SCN_OSV:-$(sw_vers -productVersion 2>/dev/null)}; OSM=${OSM%%.*}
  [ "$ARCH" = x86_64 ] && OPT_ORT="onnxruntime==1.23.2" && OPT_EXTRA="pyusb==1.3.1 rawpy==0.25.1 zeroconf==0.148.0"
  if [ "${OSM:-14}" -lt 14 ] 2>/dev/null; then
    OPT_ORT="onnxruntime==1.23.2"
    [ "$ARCH" = x86_64 ] && REQ="numpy==2.5.5 opencv-python-headless==4.12.0.88 pillow==13.0.0"
  fi
fi

# file scaricati col browser: macOS li segna "in quarantena" e blocca il doppio clic. Sono i file di SCN: si toglie.
[ "$OS" = Darwin ] && xattr -dr com.apple.quarantine . 2>/dev/null

solo_python() {
  case "$OS-$ARCH" in
    Darwin-arm64)   T=aarch64-apple-darwin;      H=e5af2fde6a937a0e0c795a0c595c4efb70578d57463a2657c819992b9b9acbac;;
    Darwin-x86_64)  T=x86_64-apple-darwin;       H=708be9e7df297f68bdae589ea9e62a621db5abe7708f79e851c41410347452d1;;
    Linux-x86_64)   T=x86_64-unknown-linux-gnu;  H=126343c54daff4068efc1ac269518d0cc202d57857794948103dd1454e8881be;;
    Linux-aarch64|Linux-arm64) T=aarch64-unknown-linux-gnu; H=b48451865bde9a39e2f3e71d7fdcbf1f32615f50f24d78dc50d04ede6501cf81;;
    *) echo "Unsupported system / Sistema non supportato: $OS $ARCH"; return 1;;
  esac
  U="https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG/cpython-$PBS_VER%2B$PBS_TAG-$T-install_only.tar.gz"
  echo "Downloading Python $PBS_VER for SCN (25 MB) / Scarico Python $PBS_VER per SCN (25 MB)..."
  rm -rf .python .python.tmp .python.tgz
  curl -fL --retry 3 --progress-bar -o .python.tgz "$U" || return 1
  if command -v shasum >/dev/null 2>&1; then S=$(shasum -a 256 .python.tgz | cut -d' ' -f1); else S=$(sha256sum .python.tgz | cut -d' ' -f1); fi
  [ "$S" = "$H" ] || { echo "Corrupted download / Download danneggiato"; rm -f .python.tgz; return 1; }
  mkdir .python.tmp && tar -xzf .python.tgz -C .python.tmp && mv .python.tmp/python .python && rm -rf .python.tmp .python.tgz || return 1
  [ "$OS" = Darwin ] && xattr -dr com.apple.quarantine .python 2>/dev/null
  return 0
}

if [ -x .python/bin/python3 ] && [ -f .python/.ok ]; then RUN=.python/bin/python3
elif [ -x .venv/bin/python ] && [ -f .venv/.ok ]; then RUN=.venv/bin/python
else
  echo "First run: setting up SCN (a few minutes, needs internet) / Prima volta: preparo SCN (qualche minuto, serve internet)..."
  RUN=""; MARK=""
  if [ "$OS" = Linux ] && [ -z "$SCN_PROVA_PYTHON" ]; then   # Linux: se c'e' gia' un Python adatto si usa quello
    SYS=""
    # (5.31) 3.12 o 3.13: le versioni fisse delle librerie (numpy 2.5) vogliono almeno la 3.12; se no il Python portatile
    for v in 3.13 3.12; do command -v python$v >/dev/null 2>&1 && { SYS=python$v; break; }; done
    [ -z "$SYS" ] && command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; sys.exit(not ((3, 12) <= sys.version_info[:2] <= (3, 13)))' 2>/dev/null && SYS=python3
    if [ -n "$SYS" ]; then
      rm -rf .venv
      $SYS -m venv .venv >/dev/null 2>&1 && RUN=.venv/bin/python && MARK=.venv/.ok
    fi
  fi
  if [ -z "$RUN" ]; then                                      # Mac (sempre) e Linux senza Python adatto: Python portatile
    solo_python || { echo "Cannot download Python: check the internet connection and run SCN again / Non riesco a scaricare Python: controlla internet e riapri SCN."; exit 1; }
    [ -n "$SCN_PROVA_PYTHON" ] && { echo "PROVA: Python portatile pronto in .python"; exit 0; }
    RUN=.python/bin/python3; MARK=.python/.ok
  fi
  echo "Python: $($RUN --version 2>&1) · installing the libraries / installo le librerie..."
  $RUN -m pip install --disable-pip-version-check --only-binary=:all: $REQ || { echo "Install failed: check the internet connection and run SCN again / Installazione non riuscita: controlla internet e riapri SCN."; exit 1; }
  $RUN -m pip install --disable-pip-version-check --only-binary=:all: $OPT_ORT || echo "WARNING / ATTENZIONE: onnxruntime not installed: no reading of the backs and no automatic orientation, SCN still works / onnxruntime non installato: niente lettura dei retro e verso automatico, SCN funziona lo stesso."
  # (4.18) Mac: la finestra di SCN (come su Windows), non il browser
  [ "$OS" = Darwin ] && { $RUN -m pip install --disable-pip-version-check $OPT_WEB || echo "WARNING / ATTENZIONE: pywebview not installed: SCN opens in the browser / pywebview non installato: SCN si apre nel browser."; }
  touch "$MARK"
fi
# facoltativi, una volta sola: scanner del Mac (ImageCaptureCore), scanner eSCL sul cavo USB, foto RAW. Se non vanno, SCN parte lo stesso.
EXTRA="$(dirname "$RUN")/../.extra_ok"
if [ ! -f "$EXTRA" ]; then
  for P in $OPT_EXTRA; do $RUN -m pip install --disable-pip-version-check --only-binary=:all: "$P" >/dev/null 2>&1; done
  [ "$OS" = Darwin ] && $RUN -m pip install --disable-pip-version-check --only-binary=:all: $OPT_MAC >/dev/null 2>&1
  touch "$EXTRA"
fi
[ "$1" = "--prepara" ] && exit 0                             # SCN.app: prima prepara (con l'avviso), poi avvia
# (4.18) Mac: SCN nella sua finestra (window.py, come su Windows); se la finestra non si puo' aprire, nel browser
if [ "$OS" = Darwin ] && $RUN -c 'import webview' >/dev/null 2>&1; then exec $RUN window.py "$@"; fi
exec $RUN server.py "$@"
