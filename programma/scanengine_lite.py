#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 gli autori di scanengine
"""scanengine_lite: acquisizione da scanner in un solo file Python.

CHE COSA FA
===========
* **Windows**: usa gli scanner attraverso le due interfacce standard:

  - **WIA** (Windows Image Acquisition), per ogni scanner che Windows vede con un driver WIA: quello
    del produttore, USB o di rete; gli scanner di rete WSD, con il driver di classe incluso in
    Windows; i multifunzione Mopria/eSCL che Windows installa da solo;
  - **TWAIN**, lo standard pubblico del TWAIN Working Group, per gli scanner che hanno un driver TWAIN.
    Molti scanner per documenti hanno solo questo. Con Python a 64 bit si vedono i driver TWAIN a
    64 bit.

* **Ovunque**: legge immagini già su disco come se fossero pagine scandite (una cartella vale come
  alimentatore, un TIFF a più pagine dà più pagine). Serve anche per provare un programma senza
  scanner.
* Consegna le pagine come matrici ``numpy`` o le scrive in TIFF (più pagine), PDF (più pagine), PNG,
  JPEG.

Dipendenze: Python 3.10 o successivo, ``numpy``, ``Pillow``; su Windows anche ``comtypes``.
Facoltativa: ``rawpy`` (file grezzi di fotocamera). Lanciato come script, il file crea da solo un
ambiente virtuale fuori dalla cartella del progetto e installa ciò che manca. Importato come
modulo, usa le dipendenze del programma che lo importa.

RIGA DI COMANDO
===============
::

    python scanengine_lite.py                  controllo dell'ambiente ed elenco degli scanner
    python scanengine_lite.py list             elenco numerato dei dispositivi
    python scanengine_lite.py info 1           capacità del dispositivo 1
    python scanengine_lite.py scan 1 -o pagina.pdf -r 300 -m gray
    python scanengine_lite.py scan 1 -o lotto.tif -s adf --pages 10
    python scanengine_lite.py scan --file cartella_immagini -o lotto.pdf
    python scanengine_lite.py selftest         prove interne, senza scanner

Opzioni utili: ``--file PERCORSO`` (aggiunge un file o una cartella come dispositivo), ``--no-wia``,
``--no-twain``, ``--no-bootstrap`` (niente installazione automatica), ``-v`` (registro dettagliato).

USO DA PYTHON
=============
::

    import scanengine_lite as se

    with se.Engine() as engine:
        device = engine.discover()[0]
        with engine.open(device) as scanner:
            settings = se.ScanSettings(resolution=300, color_mode=se.ColorMode.GRAY)
            for page in scanner.iter_pages(settings):
                page.to_pil().save(f"pagina_{page.format.page}.png")

GUIDA PER L'INTEGRAZIONE (per chi integra, anche un assistente di programmazione)
=================================================================================
Questa guida serve per aggiungere il file a un programma di scansione che esiste già. Vale per uno
sviluppatore e per un'IA che lavora sul suo codice. I passi vanno seguiti in ordine.

Passo 1: copiare il file e le dipendenze
----------------------------------------
* Copiare ``scanengine_lite.py`` nel progetto e importarlo: ``import scanengine_lite as se``.
* Aggiungere alle dipendenze del progetto ``numpy``, ``Pillow`` e, su Windows, ``comtypes``; ``rawpy``
  solo se servono i file RAW.
* Controllo: ``python scanengine_lite.py selftest`` deve finire con ``OK``. Non serve uno scanner.

Passo 2: i sei oggetti da conoscere
-----------------------------------
``Engine``
    Trova i dispositivi (``discover``) e li apre (``open``).
``DeviceInfo``
    Un dispositivo trovato:

    - ``.id``: stabile, da salvare nelle preferenze;
    - ``.label``: nome da mostrare;
    - ``.match.family``: ``"wia"``, ``"twain"`` oppure ``"file"``. Lo stesso scanner può comparire due
      volte, con WIA e con TWAIN: si può lasciare scegliere all'utente o preferire quello che
      funziona meglio con quel modello;
    - ``.problems``: avvisi sul dispositivo, di solito nessuno (quelli della ricerca stanno in
      ``engine.problems``).
``Scanner``
    Un dispositivo aperto: ``.capabilities``, ``iter_pages()``, ``scan()``, ``scan_to_file()``,
    ``close()``. Si usa con ``with``.
``ScanSettings``
    Che cosa chiedere: ``source`` (id della sorgente, per esempio ``"flatbed"``, ``"adf"``,
    ``"adf_duplex"``), ``resolution`` (dpi), ``color_mode``, ``area`` (millimetri), ``max_pages``.
    I valori vengono adattati a quelli ammessi dal dispositivo; quelli impossibili danno
    ``InvalidSettings`` con l'elenco dei valori ammessi.
``Page``
    Una pagina:

    - ``.pixels``: matrice ``numpy`` righe × colonne × canali, ``uint8``; il bianco e nero vale
      0/1, con 1 = bianco;
    - ``.format``: larghezza, altezza, dpi, modo, numero di pagina, lato;
    - ``.to_pil()``: immagine Pillow pronta per l'interfaccia.
``ScanEngineError``
    La radice di tutti gli errori del modulo, con le sue sottoclassi. Basta intercettare questo
    tipo; i messaggi sono già in italiano e si possono mostrare all'utente.

Passo 3: thread (importante su Windows)
---------------------------------------
WIA è un'interfaccia COM: i suoi oggetti vanno usati nel thread che li ha creati. Regola pratica:
ricerca, apertura e scansione si fanno nello stesso thread di lavoro, non in quello
dell'interfaccia grafica. Le pagine si passano all'interfaccia con una coda o con i segnali del
toolkit grafico. Uno ``Scanner`` WIA usato da un altro thread solleva ``UnsupportedOperation`` con
la spiegazione, invece di un errore COM incomprensibile. Lo stesso vale per TWAIN: il gestore TWAIN usa
una finestra nascosta e i messaggi di Windows del thread che lo apre. Schema con un thread dedicato::

    import queue, threading
    import scanengine_lite as se

    class ScanWorker(threading.Thread):
        def __init__(self, to_ui: queue.Queue) -> None:
            super().__init__(daemon=True)
            self.jobs: queue.Queue = queue.Queue()
            self.to_ui = to_ui
            self.cancel = se.CancelToken()

        def run(self) -> None:
            with se.Engine(status_callback=lambda ev: self.to_ui.put(("stato", ev))) as engine:
                while (job := self.jobs.get()) is not None:
                    kind, args = job
                    try:
                        if kind == "elenco":
                            self.to_ui.put(("dispositivi", engine.discover()))
                        elif kind == "scansione":
                            device_id, settings = args
                            self.cancel = se.CancelToken()
                            with engine.open(device_id) as scanner:
                                for page in scanner.iter_pages(settings, cancel=self.cancel):
                                    self.to_ui.put(("pagina", page))
                            self.to_ui.put(("fine", None))
                    except se.ScanEngineError as exc:
                        self.to_ui.put(("errore", exc))

    # nell'interfaccia: worker.jobs.put(("scansione", (device.id, se.ScanSettings(resolution=300))))
    # annullare:        worker.cancel.cancel()

Passo 4: avanzamento e annullamento
-----------------------------------
* ``CancelToken``: lo crea il chiamante e lo passa a ``iter_pages``, ``scan`` e ``scan_to_file``;
  ``cancel()`` si può chiamare da qualunque thread. Il controllo avviene prima di ogni pagina: WIA
  non permette di interrompere una pagina già in trasferimento.
* ``Engine(status_callback=f)``: ``f`` riceve ``StatusEvent(code, message, progress)``. I codici
  sono stabili: ``"scanning"`` (pagina in corso) e ``"page_done"`` (pagina finita).
* Con l'alimentatore il numero di pagine non è noto in anticipo: per l'avanzamento si contano le
  pagine ricevute.
* Con TWAIN l'attesa della prima pagina ha un limite: 300 s, modificabile con l'opzione
  ``ScanSettings(options={"twain_timeout": secondi})``. Poi arriva ``DeviceTimeout``.

Passo 5: errori da mostrare all'utente
--------------------------------------
``MediaError``
    Il motivo è in ``.reason``:

    - ``"no_paper"``: alimentatore vuoto;
    - ``"jam"``: carta inceppata;
    - ``"cover_open"``: coperchio aperto;
    - ``"paper_problem"``: altro problema con la carta.
``DeviceBusy``
    Scanner occupato o in riscaldamento: riprovare fra poco.
``DeviceDisconnected``
    Spento, scollegato o non raggiungibile.
``DeviceTimeout``
    Nessuna pagina pronta entro il tempo massimo (TWAIN).
``DeviceAccessDenied``
    Il driver nega l'accesso (TWAIN).
``InvalidSettings``
    Impostazioni non compatibili; il messaggio dice quali valori sono ammessi.
``VendorComponentMissing``
    Manca ``comtypes`` (WIA) o ``rawpy`` (file RAW).
``Cancelled``
    Annullato dal chiamante.
``UnsupportedDevice``
    Il dispositivo non è più presente.

Passo 6: agganciarlo all'astrazione del programma
-------------------------------------------------
Se il programma ha già una sua interfaccia per i driver, basta un adattatore sottile.
``ProgramScannerBackend`` e i nomi dei metodi sono di fantasia: vanno sostituiti con quelli del
programma::

    class LiteBackend(ProgramScannerBackend):          # classe base del programma
        def __init__(self) -> None:
            self.engine = se.Engine()                  # da creare nel thread di lavoro
        def list_devices(self):
            return [(d.id, d.label) for d in self.engine.discover() if d.supported]
        def capabilities(self, device_id):
            with self.engine.open(device_id) as s:
                return s.capabilities                  # sorgenti, risoluzioni, modi, formato massimo
        def acquire(self, device_id, dpi, mode, source, on_page, cancel):
            settings = se.ScanSettings(source=source, resolution=dpi, color_mode=se.ColorMode(mode))
            with self.engine.open(device_id) as s:
                for page in s.iter_pages(settings, cancel=cancel):
                    on_page(page.to_pil(), page.format.xres)

Passo 7: verifiche sul campo
----------------------------
1. ``python scanengine_lite.py`` deve elencare gli scanner WIA del PC.
2. ``python scanengine_lite.py scan 1 -o prova.pdf`` deve produrre un PDF leggibile.
3. Se un modello si comporta male, annotare: nome del driver, sorgente, modo, risoluzione e il
   messaggio d'errore (con ``-v`` il registro è dettagliato).
4. Per le prove automatiche del programma, senza scanner, ci sono un WIA e un TWAIN finti::

       engine = se.Engine(wia_manager_factory=lambda: se.fake_manager(
           se.FakeWiaDevice(handling=se.FLATBED | se.FEEDER, sheets=3)))
       engine = se.Engine(twain_platform_factory=lambda: se.FakeTwainDsm(
           [se.FakeTwainSource(feeder=True, sheets=3)]))

   Ognuno ha piano e alimentatore con 3 fogli. Per simulare un errore si passa
   ``fail_code=se.ERROR_PAPER_JAM`` (WIA) o ``fail_cc=se.TWCC_PAPERJAM`` (TWAIN).

Passo 8: compatibilità con il pacchetto scanengine
--------------------------------------------------
Gran parte dei nomi coincide con quelli del pacchetto ``scanengine`` 0.2.1, che ha in più altre
famiglie di scanner: ``Engine``, ``Scanner``, ``ScanSettings``, ``ColorMode``, ``SourceKind``,
``Area``, ``CancelToken``, ``Page``, ``DeviceInfo``, ``Capabilities``, gli eventi (``PageStart``,
``ImageBlock``, ``PageEnd``, ``StatusEvent``) e gli errori. Con il pacchetto valgono anche
``discover``, ``open``, ``scan``, ``scan_to_file`` e ``iter_scan``. Esistono solo qui, con
l'equivalente nel pacchetto accanto:

``Scanner.iter_pages(s)``
    ``scanengine_lite.iter_pages(scanner.iter_scan(s))``: la funzione accetta gli eventi di
    entrambi. Oppure ``scanner.scan(s).pages``.
``Page.to_pil()``
    ``PIL.Image.fromarray`` su ``page.to_array()``: canale unico → ``arr[:, :, 0]``; bianco e
    nero → ``.astype(bool)``.
``Engine(file_sources=[...])`` e ``add_file_source()``
    ``engine.add_provider(FileProvider([...]))``, con ``FileProvider`` da
    ``scanengine.protocols.file.provider``.
``Engine(wia=False)``
    ``[wia] mode = "off"`` nel file di configurazione del pacchetto.
``DeviceDisconnected``
    ``scanengine.errors.DeviceDisconnected``: non è esportato al primo livello.
codice di stato ``"page_done"``
    Il pacchetto ha solo ``"scanning"`` e altri codici, e i suoi ``iter_scan`` non restituiscono
    gli ``StatusEvent``: arrivano solo al ``status_callback``.
TWAIN (famiglia ``"twain"``, ``Engine(twain=...)``)
    Esiste solo qui: il pacchetto non ha TWAIN.

Passo 9: regole da rispettare
-----------------------------
* Licenza MIT: l'avviso di copyright in testa al file va mantenuto.
* Non aggiungere a questo file tabelle di modelli, sequenze di comandi o altri dati presi da
  programmi di terzi. Il file contiene solo ciò che deriva da documentazione pubblica, ed è per
  questo che si può pubblicare.

SCELTE TECNICHE E RIFERIMENTI PUBBLICI
======================================
* WIA si usa attraverso il livello di automazione (``WIA.DeviceManager``, wiaaut.dll), con
  ``comtypes``. Riferimenti:

  - https://learn.microsoft.com/windows/win32/wia
  - https://learn.microsoft.com/previous-versions/windows/desktop/wiaaut/-wiaaut-startpage

  Gli identificativi delle proprietà e i codici d'errore vengono da ``wiadef.h`` (Windows SDK).
* Gli scanner di rete WSD arrivano attraverso il driver di classe WSD-WIA di Windows
  (https://learn.microsoft.com/windows-hardware/drivers/image/wia-with-web-services-for-devices).
  Gli scanner Mopria/eSCL arrivano attraverso il supporto Mopria di Windows
  (https://mopria.org/scan-with-windows).
* Prima della scansione le proprietà si scrivono in quest'ordine:

  1. sorgente;
  2. formato BMP e intento;
  3. pagine e compressione;
  4. tipo di dati;
  5. formato della pagina, solo con l'alimentatore;
  6. risoluzione;
  7. posizione ed estensione.

  La risoluzione cambia i limiti dell'area: posizione ed estensione vanno scritte dopo e limitate
  ai valori ammessi.
* Il trasferimento avviene in BMP, che ogni driver WIA deve offrire, attraverso un file temporaneo.
  Con l'alimentatore si trasferisce una pagina alla volta finché arriva ``WIA_ERROR_PAPER_EMPTY``.
  Se succede alla prima pagina, è un errore "alimentatore vuoto".
* TWAIN segue l'interfaccia pubblica della specifica TWAIN 2.x (https://twain.org/specification/):

  - gestore ``twaindsm.dll`` (con Python a 32 bit anche ``twain_32.dll``);
  - strutture impaccate a 2 byte e funzioni con la convenzione PASCAL;
  - la finestra del driver resta nascosta (``ShowUI`` falso). Una finestra invisibile riceve i
    messaggi di Windows, che passano al driver con ``DAT_EVENT``; con gestore e driver TWAIN 2 si
    registra anche il richiamo ``DAT_CALLBACK``;
  - ordine delle capacità: unità (pollici), trasferimento nativo, tipo di pixel, profondità,
    risoluzione, alimentatore e fronte/retro, numero di pagine; poi l'area con ``DAT_IMAGELAYOUT``;
  - le pagine arrivano una alla volta come bitmap di Windows (trasferimento nativo);
  - la memoria di contenitori e immagini si gestisce con le funzioni del gestore TWAIN 2 o, con un
    gestore 1.x, con la memoria globale di Windows.
* Grigio e bianco e nero si ricavano dal colore quando il driver non li offre. Il grigio usa i
  pesi Rec. 601 (0,299 R + 0,587 G + 0,114 B); il bianco e nero usa una soglia a metà scala.
* Scrittori secondo i documenti pubblici dei formati: TIFF 6.0 (con Deflate), PNG (ISO/IEC 15948),
  PDF (ISO 32000-1); il JPEG è scritto da Pillow. Le righe arrivano a blocchi e TIFF, PNG e PDF
  non tengono in memoria il lotto intero.

LIMITI NOTI
===========
* Non è ancora stato provato con scanner veri. Le prove interne usano un WIA finto, scritto seguendo
  la documentazione di Microsoft, e un TWAIN finto, scritto seguendo la specifica TWAIN.
* Con WIA, 8 bit per campione. Si usa il primo elemento d'immagine del dispositivo. Il lato
  (fronte/retro) delle pagine in fronte/retro è dedotto dall'ordine di arrivo.
* Il livello di automazione di WIA non dà l'avanzamento dentro una pagina.
* Gli scanner WSD e Mopria passano dai driver di classe di Windows: anche questa strada va provata sul
  campo.
* TWAIN: con Python a 64 bit si vedono solo i driver TWAIN a 64 bit; per quelli a 32 bit serve un
  Python a 32 bit. Alcuni driver mostrano comunque una loro finestra. L'alimentatore si riconosce da
  ``CAP_FEEDERLOADED``, e per piano e alimentatore si usa la stessa misura massima.

CHE COSA NON C'È
================
* Nessun driver USB proprio: gli scanner si usano attraverso il loro driver WIA o TWAIN.
* Nessun client eSCL, WSD o SANE in rete e nessuna fotocamera. Su Linux li coprono i backend SANE
  (``escl``, ``airscan``, ``net``, ``v4l``, ``gphoto2``); su Windows gli scanner eSCL e WSD passano
  già da WIA.
* Niente ISIS, che è un'interfaccia con licenza commerciale. Niente macOS ImageCaptureCore, TWAIN
  Direct e IPP Scan: sono pubblici, ma servono a pochi apparecchi o sono fuori da Windows.

LICENZA (MIT)
=============
Copyright (c) 2026 gli autori di scanengine

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES
OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""

from __future__ import annotations

import ctypes as _ct
import enum
import io
import logging
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional, Sequence, Union

__version__ = "0.3.0"

log = logging.getLogger("scanengine_lite")

# ==========================================================================================
# Avvio autonomo (solo quando il file è lanciato come script e mancano le dipendenze)
# ==========================================================================================

_MIN_PYTHON = (3, 10)
_PINNED = {"numpy": "numpy==2.5.5", "PIL": "pillow==13.0.0", "comtypes": "comtypes==1.5.0"}  # Python 3.12+
_MINIMUM = {"numpy": "numpy>=1.24", "PIL": "pillow>=10.0", "comtypes": "comtypes>=1.2"}       # versioni precedenti


def _needed_modules() -> list[str]:
    return ["numpy", "PIL"] + (["comtypes"] if sys.platform == "win32" else [])


def _missing_modules() -> list[str]:
    import importlib.util
    return [m for m in _needed_modules() if importlib.util.find_spec(m) is None]


def _home_dir() -> Path:
    env = os.environ.get("SCANENGINE_LITE_HOME")
    if env:
        return Path(env)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "scanengine-lite"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "scanengine-lite"


def _bootstrap(argv: list[str]) -> int:
    """Crea l'ambiente virtuale, installa le dipendenze e rilancia lo script al suo interno."""
    import venv
    if os.environ.get("SCANENGINE_LITE_BOOTSTRAPPED"):
        print(f"Mancano ancora: {', '.join(_missing_modules())}. Installarle a mano con pip.", file=sys.stderr)
        return 2
    env_dir = _home_dir() / "venv"
    py = env_dir / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not py.exists():
        print(f"Creo l'ambiente virtuale in {env_dir} ...", flush=True)
        env_dir.parent.mkdir(parents=True, exist_ok=True)
        venv.EnvBuilder(with_pip=True).create(env_dir)
    table = _PINNED if sys.version_info >= (3, 12) else _MINIMUM
    reqs = [table[m] for m in _needed_modules()]
    print("Installo le dipendenze: " + ", ".join(reqs), flush=True)
    rc = subprocess.call([str(py), "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--quiet",
                          *reqs])
    if rc != 0:
        print("Installazione non riuscita: controllare la connessione a Internet e riprovare.", file=sys.stderr)
        return 2
    env = dict(os.environ, SCANENGINE_LITE_BOOTSTRAPPED="1")
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    return subprocess.call([str(py), os.path.abspath(__file__), *argv], env=env)


if __name__ == "__main__":
    if sys.version_info < _MIN_PYTHON:
        sys.exit(f"Serve Python {_MIN_PYTHON[0]}.{_MIN_PYTHON[1]} o successivo (in uso {sys.version.split()[0]}).")
    if "--no-bootstrap" not in sys.argv and _missing_modules():
        sys.exit(_bootstrap(sys.argv[1:]))

try:
    import numpy as np
except ImportError as _exc:  # pragma: no cover - dipende dall'ambiente
    raise ImportError("scanengine_lite: serve numpy (pip install numpy pillow, su Windows anche comtypes). "
                      "Lanciato come script, il file installa da solo le dipendenze.") from _exc

# ==========================================================================================
# Errori
# ==========================================================================================


class ScanEngineError(Exception):
    """Radice di tutti gli errori del modulo."""


class TransportError(ScanEngineError):
    """Errore del canale verso il dispositivo."""

    def __init__(self, message: str, *, phase: str = "", os_error: Optional[int] = None) -> None:
        super().__init__(message)
        self.phase = phase
        self.os_error = os_error


class DeviceTimeout(TransportError):
    """Il dispositivo non ha risposto in tempo."""


class DeviceDisconnected(TransportError):
    """Il dispositivo è spento, scollegato o non raggiungibile."""


class DeviceAccessDenied(TransportError):
    """Il dispositivo esiste ma non si può aprire."""


class ProtocolError(ScanEngineError):
    """Risposta inattesa del dispositivo o del suo driver."""


class DeviceBusy(ProtocolError):
    """Dispositivo occupato, bloccato o in riscaldamento."""


class MediaError(ScanEngineError):
    """Problema con il supporto; il motivo è in ``reason``.

    Valori di ``reason``: ``no_paper``, ``jam``, ``cover_open``, ``paper_problem``.
    """

    def __init__(self, message: str, *, reason: str = "") -> None:
        super().__init__(message)
        self.reason = reason


class NoMoreMedia(MediaError):
    """Fine normale di un lotto dall'alimentatore."""


class UnsupportedDevice(ScanEngineError):
    """Dispositivo non trovato o non gestito."""


class UnsupportedOperation(ScanEngineError):
    """Operazione non disponibile (o non permessa in questo thread)."""


class InvalidSettings(ScanEngineError):
    """Impostazioni non compatibili con il dispositivo."""


class VendorComponentMissing(ScanEngineError):
    """Manca un componente esterno (comtypes per WIA, rawpy per i file RAW)."""


class Cancelled(ScanEngineError):
    """Operazione annullata dal chiamante."""


# ==========================================================================================
# Modello dei dati
# ==========================================================================================

MM_PER_INCH = 25.4


def mm_to_px(mm: float, dpi: int) -> int:
    return int(round(mm * dpi / MM_PER_INCH))


class ColorMode(str, enum.Enum):
    BW = "bw"          # bianco e nero, 1 bit (nei dati: 0 = nero, 1 = bianco)
    GRAY = "gray"
    COLOR = "color"

    @property
    def channels(self) -> int:
        return 3 if self is ColorMode.COLOR else 1


class SourceKind(str, enum.Enum):
    FLATBED = "flatbed"
    ADF = "adf"
    ADF_DUPLEX = "adf_duplex"
    FILE = "file"

    @property
    def is_feeder(self) -> bool:
        return self in (SourceKind.ADF, SourceKind.ADF_DUPLEX)


class TransportKind(str, enum.Enum):
    WIA = "wia"
    TWAIN = "twain"
    FILE = "file"


@dataclass(frozen=True)
class ResolutionRange:
    minimum: int
    maximum: int
    step: int = 1

    def nearest(self, dpi: int) -> int:
        if dpi <= self.minimum:
            return self.minimum
        if dpi >= self.maximum:
            return self.maximum
        step = max(self.step, 1)
        return min(self.maximum, self.minimum + round((dpi - self.minimum) / step) * step)


Resolutions = Union[tuple, ResolutionRange]


@dataclass(frozen=True)
class SourceCapabilities:
    id: str
    kind: SourceKind
    label: str
    max_width_mm: float
    max_height_mm: float
    optical_dpi: int
    resolutions: Resolutions
    color_modes: tuple = (ColorMode.COLOR, ColorMode.GRAY, ColorMode.BW)
    bit_depths: tuple = (8,)

    def nearest_resolution(self, dpi: int) -> int:
        if isinstance(self.resolutions, ResolutionRange):
            return self.resolutions.nearest(dpi)
        values = sorted(self.resolutions)
        return min(values, key=lambda v: (abs(v - dpi), -v)) if values else dpi

    def resolution_list(self) -> tuple:
        if isinstance(self.resolutions, ResolutionRange):
            r = self.resolutions
            if (r.maximum - r.minimum) // max(r.step, 1) <= 64:
                return tuple(range(r.minimum, r.maximum + 1, max(r.step, 1)))
            return (r.minimum, r.maximum)
        return tuple(sorted(self.resolutions))


@dataclass(frozen=True)
class Capabilities:
    vendor: str
    model: str
    sources: tuple
    extra: Mapping[str, Any] = field(default_factory=dict)

    def source(self, source_id: Optional[str]) -> SourceCapabilities:
        if not self.sources:
            raise UnsupportedOperation("il dispositivo non dichiara sorgenti")
        if source_id is None:
            return self.sources[0]
        for s in self.sources:
            if s.id == source_id or s.kind.value == source_id:
                return s
        raise InvalidSettings(f"sorgente '{source_id}' non disponibile; disponibili: "
                              f"{', '.join(s.id for s in self.sources)}")


@dataclass(frozen=True)
class Area:
    """Area da acquisire in millimetri, dall'origine della sorgente. ``None`` = fino al bordo."""

    left: float = 0.0
    top: float = 0.0
    width: Optional[float] = None
    height: Optional[float] = None

    def resolved(self, max_w: float, max_h: float) -> "Area":
        left = min(max(self.left, 0.0), max_w)
        top = min(max(self.top, 0.0), max_h)
        width = max_w - left if self.width is None else min(self.width, max_w - left)
        height = max_h - top if self.height is None else min(self.height, max_h - top)
        return Area(left, top, max(width, 0.0), max(height, 0.0))


@dataclass(frozen=True)
class ScanSettings:
    """Che cosa chiedere allo scanner. I valori vengono adattati a quelli ammessi."""

    source: Optional[str] = None          # id della sorgente; None = la prima
    resolution: int = 300
    y_resolution: Optional[int] = None
    color_mode: ColorMode = ColorMode.COLOR
    bit_depth: int = 8
    area: Area = Area()
    max_pages: Optional[int] = None       # alimentatore: None = tutte
    options: Mapping[str, Any] = field(default_factory=dict)

    @property
    def xres(self) -> int:
        return self.resolution

    @property
    def yres(self) -> int:
        return self.y_resolution or self.resolution

    def with_(self, **changes: Any) -> "ScanSettings":
        return replace(self, **changes)


@dataclass(frozen=True)
class FrameFormat:
    width: int
    height: Optional[int]
    channels: int
    bit_depth: int                         # 1, 8 o 16
    xres: int
    yres: int
    color_mode: ColorMode
    page: int = 1
    side: str = "front"                    # "front" / "back"
    encoding: Optional[str] = None
    source: str = ""
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass
class PageStart:
    format: FrameFormat


@dataclass
class ImageBlock:
    """Righe ``(righe, larghezza, canali)``; ``uint8`` per 1 e 8 bit, ``uint16`` per 16 bit."""

    lines: np.ndarray
    first_line: int


@dataclass
class EncodedData:
    data: bytes


@dataclass
class PageEnd:
    lines: int
    complete: bool = True


@dataclass
class StatusEvent:
    code: str
    message: str = ""
    progress: Optional[float] = None


ScanEvent = Union[PageStart, ImageBlock, EncodedData, PageEnd, StatusEvent]
StatusCallback = Callable[[StatusEvent], None]
SCANNING = "scanning"
PAGE_DONE = "page_done"


@dataclass
class Page:
    format: FrameFormat
    pixels: Optional[np.ndarray] = None
    encoded: Optional[bytes] = None
    complete: bool = True

    def to_array(self) -> np.ndarray:
        if self.pixels is not None:
            return self.pixels
        if self.encoded is None:
            raise ValueError("pagina vuota")
        return decode_image(self.encoded)

    def to_pil(self):
        """Immagine Pillow: ``1`` per il bianco e nero, ``L`` o ``I;16`` per il grigio, ``RGB`` per il colore."""
        from PIL import Image
        arr = self.to_array()
        if self.format.bit_depth == 1:
            return Image.fromarray(arr[:, :, 0].astype(bool))
        if arr.shape[2] == 1:
            return Image.fromarray(np.ascontiguousarray(arr[:, :, 0]))
        if arr.dtype != np.uint8:
            arr = (arr >> 8).astype(np.uint8)
        return Image.fromarray(np.ascontiguousarray(arr[:, :, :3]))


@dataclass
class ScanResult:
    pages: list = field(default_factory=list)

    def __iter__(self):
        return iter(self.pages)

    def __len__(self) -> int:
        return len(self.pages)


@dataclass(frozen=True)
class DeviceAddress:
    transport: TransportKind
    path: str
    backend: str = ""
    extra: Mapping[str, Any] = field(default_factory=dict)

    def key(self) -> str:
        return f"{self.transport.value}:{self.backend}:{self.path}"


@dataclass(frozen=True)
class DeviceIdentity:
    vendor_id: int = 0
    product_id: int = 0
    manufacturer: str = ""
    product: str = ""
    serial: str = ""

    @property
    def usb_id(self) -> str:
        return f"{self.vendor_id:04X}:{self.product_id:04X}"


@dataclass(frozen=True)
class CatalogMatch:
    family: str
    model: str
    record_id: str = ""
    params: Mapping[str, Any] = field(default_factory=dict)
    note: str = ""


@dataclass(frozen=True)
class DeviceInfo:
    address: DeviceAddress
    identity: DeviceIdentity
    match: Optional[CatalogMatch] = None
    alternatives: tuple = ()
    label: str = ""
    problems: tuple = ()

    @property
    def id(self) -> str:
        return self.address.key()

    @property
    def supported(self) -> bool:
        return self.match is not None

    def describe(self) -> str:
        fam = self.match.family if self.match else "non riconosciuto"
        return f"{self.label or self.identity.product or '?'} [{fam}] {self.address.path}"


# ==========================================================================================
# Annullamento
# ==========================================================================================


class CancelToken:
    """Segnale di annullamento condiviso fra chi chiama e chi lavora; ``cancel()`` da qualunque thread."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._callbacks: list = []
        self._lock = threading.Lock()

    def cancel(self) -> None:
        with self._lock:
            if self._event.is_set():
                return
            self._event.set()
            callbacks = list(self._callbacks)
        for cb in callbacks:
            try:
                cb()
            except Exception:  # pragma: no cover - un callback non deve bloccare l'annullamento
                pass

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise Cancelled("operazione annullata")

    def on_cancel(self, callback: Callable[[], None]) -> Callable[[], None]:
        with self._lock:
            self._callbacks.append(callback)
            already = self._event.is_set()
        if already:
            callback()

        def remove() -> None:
            with self._lock:
                if callback in self._callbacks:
                    self._callbacks.remove(callback)
        return remove

    def wait(self, seconds: float) -> bool:
        return self._event.wait(seconds)


# ==========================================================================================
# Immagini
# ==========================================================================================


def gray_from_color(arr: np.ndarray) -> np.ndarray:
    """Grigio dal colore con i pesi Rec. 601."""
    if arr.shape[2] == 1:
        return arr
    rgb = arr[:, :, :3].astype(np.float32)
    g = rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114
    return np.clip(np.rint(g), 0, np.iinfo(arr.dtype).max).astype(arr.dtype)[:, :, None]


def threshold(arr: np.ndarray, level: Optional[int] = None) -> np.ndarray:
    """Bianco e nero (0/1, 1 = bianco) con una soglia a metà scala se non indicata."""
    g = gray_from_color(arr)
    maxv = np.iinfo(g.dtype).max
    lvl = (maxv + 1) // 2 if level is None else level
    return (g >= lvl).astype(np.uint8)


def _pil_to_array(im) -> np.ndarray:
    """Immagine Pillow → ``(righe, colonne, canali)``. Le immagini a 1 bit diventano grigio 0/255:
    il bianco e nero (0/1) si ottiene solo con :func:`convert_mode`."""
    mode = im.mode
    if mode == "1":
        return (np.asarray(im, dtype=np.uint8) * 255).astype(np.uint8)[:, :, None]
    if mode in ("I;16", "I;16B", "I;16L"):
        return np.asarray(im).astype(np.uint16)[:, :, None]
    if mode == "I":
        arr = np.asarray(im)
        if arr.size and int(arr.max()) > 255:
            return np.clip(arr, 0, 65535).astype(np.uint16)[:, :, None]
        return np.clip(arr, 0, 255).astype(np.uint8)[:, :, None]
    if mode == "L":
        return np.asarray(im, dtype=np.uint8)[:, :, None]
    if mode != "RGB":
        im = im.convert("RGB")
    return np.asarray(im, dtype=np.uint8)


def decode_image(data: bytes) -> np.ndarray:
    """Decodifica un'immagine (BMP, JPEG, PNG, TIFF) nella forma ``(righe, colonne, canali)``."""
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        im.load()
        return np.ascontiguousarray(_pil_to_array(im))


def convert_mode(arr: np.ndarray, mode: ColorMode, bit_depth: int = 8) -> np.ndarray:
    """Porta una matrice di pixel (grigio o colore, 8 o 16 bit) al modo e alla profondità chiesti.

    Per il bianco e nero il risultato vale 0/1 (1 = bianco).
    """
    if mode in (ColorMode.GRAY, ColorMode.BW) and arr.shape[2] == 3:
        arr = gray_from_color(arr)
    if mode is ColorMode.BW:
        return np.ascontiguousarray(threshold(arr))
    if mode is ColorMode.COLOR and arr.shape[2] == 1:
        arr = np.repeat(arr, 3, axis=2)
    if bit_depth <= 8 and arr.dtype == np.uint16:
        arr = (arr >> 8).astype(np.uint8)
    return np.ascontiguousarray(arr)


def iter_pages(events: Iterable) -> Iterator[Page]:
    """Raccoglie gli eventi di una scansione in pagine intere.

    Riconosce gli eventi dal nome della classe: funziona anche con quelli del pacchetto
    ``scanengine`` (``PageStart``, ``ImageBlock``, ``EncodedData``, ``PageEnd``).
    """
    fmt = None
    parts: list = []
    encoded: list = []
    for ev in events:
        name = type(ev).__name__
        if name == "PageStart":
            fmt, parts, encoded = ev.format, [], []
        elif name == "ImageBlock" and fmt is not None:
            parts.append(ev.lines)
        elif name == "EncodedData" and fmt is not None:
            encoded.append(ev.data)
        elif name == "PageEnd" and fmt is not None:
            pixels = np.concatenate(parts) if parts else None
            data = b"".join(encoded) if encoded else None
            yield Page(format=fmt, pixels=pixels, encoded=data, complete=getattr(ev, "complete", True))
            fmt = None


# ==========================================================================================
# Piano di una passata (impostazioni verificate e arrotondate)
# ==========================================================================================


@dataclass(frozen=True)
class ScanPlan:
    settings: ScanSettings
    source: SourceCapabilities
    xres: int
    yres: int
    color_mode: ColorMode
    bit_depth: int
    area: Area
    left_px: int
    top_px: int
    width_px: int
    height_px: int


def make_plan(caps: Capabilities, settings: ScanSettings, accepted_options: Iterable[str] = ()) -> ScanPlan:
    src = caps.source(settings.source)
    unknown = set(settings.options) - set(accepted_options)
    if unknown:
        raise InvalidSettings(f"opzioni non riconosciute: {', '.join(sorted(unknown))}")
    mode = ColorMode(settings.color_mode)
    if mode not in src.color_modes:
        raise InvalidSettings(f"modo {mode.value} non disponibile; disponibili: "
                              f"{', '.join(m.value for m in src.color_modes)}")
    if mode is ColorMode.BW:
        depth = 1
    else:
        depths = [d for d in src.bit_depths if d > 1] or [8]
        depth = min(depths, key=lambda d: (abs(d - settings.bit_depth), -d))
    xres = src.nearest_resolution(settings.xres)
    yres = src.nearest_resolution(settings.yres) if settings.y_resolution else xres
    area = settings.area.resolved(src.max_width_mm, src.max_height_mm)
    if area.width <= 0 or area.height <= 0:
        raise InvalidSettings("area di scansione vuota")
    return ScanPlan(settings=settings, source=src, xres=xres, yres=yres, color_mode=mode, bit_depth=depth, area=area,
                    left_px=mm_to_px(area.left, xres), top_px=mm_to_px(area.top, yres),
                    width_px=max(1, mm_to_px(area.width, xres)), height_px=max(1, mm_to_px(area.height, yres)))


def _frame(plan: ScanPlan, width: int, height: int, **kw) -> FrameFormat:
    bits = 1 if plan.color_mode is ColorMode.BW else (16 if plan.bit_depth > 8 else 8)
    return FrameFormat(width=width, height=height, channels=plan.color_mode.channels, bit_depth=bits,
                       xres=plan.xres, yres=plan.yres, color_mode=plan.color_mode, source=plan.source.id, **kw)


def _blocks(arr: np.ndarray, rows: int = 256) -> Iterator[ImageBlock]:
    for i in range(0, arr.shape[0], rows):
        yield ImageBlock(arr[i:i + rows], i)


# ==========================================================================================
# WIA: livello di automazione di Windows (identificativi da wiadef.h)
# ==========================================================================================

# proprietà del dispositivo (WIA_DIP_*)
DIP_DEV_ID = 2
DIP_VEND_DESC = 3
DIP_DEV_DESC = 4
DIP_PORT_NAME = 6
DIP_DEV_NAME = 7
DIP_PNP_ID = 16
# proprietà della radice dello scanner (WIA_DPS_*)
DPS_HORIZONTAL_BED_SIZE = 3074
DPS_VERTICAL_BED_SIZE = 3075
DPS_HORIZONTAL_SHEET_FEED_SIZE = 3076
DPS_VERTICAL_SHEET_FEED_SIZE = 3077
DPS_DOCUMENT_HANDLING_CAPABILITIES = 3086
DPS_DOCUMENT_HANDLING_SELECT = 3088
DPS_OPTICAL_XRES = 3090
DPS_PAGES = 3096
DPS_PAGE_SIZE = 3097
DPS_PAGE_WIDTH = 3098
DPS_PAGE_HEIGHT = 3099
# proprietà dell'elemento d'immagine (WIA_IPA_*, WIA_IPS_*)
IPA_DATATYPE = 4103
IPA_PREFERRED_FORMAT = 4105
IPA_FORMAT = 4106
IPA_COMPRESSION = 4107
IPS_CUR_INTENT = 6146
IPS_XRES = 6147
IPS_YRES = 6148
IPS_XPOS = 6149
IPS_YPOS = 6150
IPS_XEXTENT = 6151
IPS_YEXTENT = 6152
IPS_MAX_HORIZONTAL_SIZE = 6165
IPS_MAX_VERTICAL_SIZE = 6166
# valori
FEEDER = 0x001
FLATBED = 0x002
DUPLEX = 0x004
DATA_THRESHOLD = 0
DATA_GRAYSCALE = 2
DATA_COLOR = 3
PAGE_CUSTOM = 2
COMPRESSION_NONE = 0
SUBTYPE_RANGE = 1
SUBTYPE_LIST = 2
FORMAT_BMP = "{B96B3CAB-0728-11D3-9D7B-0000F81EF32E}"
SCANNER_DEVICE_TYPE = 1
# codici d'errore (WIA_ERROR_*)
ERROR_GENERAL = 0x80210001
ERROR_PAPER_JAM = 0x80210002
ERROR_PAPER_EMPTY = 0x80210003
ERROR_PAPER_PROBLEM = 0x80210004
ERROR_OFFLINE = 0x80210005
ERROR_BUSY = 0x80210006
ERROR_WARMING_UP = 0x80210007
ERROR_DEVICE_COMMUNICATION = 0x8021000A
ERROR_DEVICE_LOCKED = 0x8021000D
ERROR_COVER_OPEN = 0x80210016
RPC_E_WRONG_THREAD = 0x8001010E

_DATATYPES = {ColorMode.BW: DATA_THRESHOLD, ColorMode.GRAY: DATA_GRAYSCALE, ColorMode.COLOR: DATA_COLOR}
_DEFAULT_RESOLUTIONS = (75, 100, 150, 200, 300, 600)


@dataclass(frozen=True)
class WiaProperty:
    pid: int
    value: Any
    subtype: int = 0
    minimum: Optional[int] = None
    maximum: Optional[int] = None
    step: Optional[int] = None
    values: tuple = ()


def hresult_of(exc: BaseException) -> Optional[int]:
    """Codice HRESULT di un'eccezione COM, senza segno."""
    for attr in ("hresult", "winerror", "errno"):
        v = getattr(exc, attr, None)
        if isinstance(v, int):
            return v & 0xFFFFFFFF
    args = getattr(exc, "args", ())
    if args and isinstance(args[0], int):
        return args[0] & 0xFFFFFFFF
    return None


def parse_pnp_usb_id(pnp: str) -> tuple:
    """``VID_1234&PID_5678`` dentro un identificativo PnP → ``(0x1234, 0x5678)``; ``(0, 0)`` se assente."""
    up = (pnp or "").upper()

    def grab(tag: str) -> int:
        k = up.find(tag)
        if k < 0:
            return 0
        try:
            return int(up[k + len(tag):k + len(tag) + 4], 16)
        except ValueError:
            return 0
    return grab("VID_"), grab("PID_")


def _com_list(coll: Any) -> list:
    """Elementi di una collezione dell'automazione WIA (indici da 1).

    ``Item`` è una proprietà con parametro: con comtypes si legge con ``coll.Item[i]``, che usa sempre
    ``DISPATCH_PROPERTYGET`` (anche senza informazioni di tipo); per gli oggetti che hanno solo il metodo
    si chiama ``coll.Item(i)``. Se nessuna delle due funziona si prova l'enumerazione COM (``_NewEnum``).
    """
    try:
        count = int(coll.Count)
        getter = coll.Item
        out = []
        for i in range(1, count + 1):
            try:
                out.append(getter[i])
            except TypeError:
                out.append(getter(i))
        return out
    except Exception as first:
        try:
            return list(coll)
        except Exception:
            raise first from None


class WiaNode:
    """Un elemento WIA (radice o elemento d'immagine) e le sue proprietà."""

    def __init__(self, com: Any) -> None:
        self.com = com

    def _find(self, pid: int):
        for p in _com_list(self.com.Properties):
            if int(p.PropertyID) == pid:
                return p
        return None

    def has(self, pid: int) -> bool:
        return self._find(pid) is not None

    def get(self, pid: int, default: Any = None) -> Any:
        p = self._find(pid)
        if p is None:
            return default
        try:
            return p.Value
        except Exception:
            return default

    def info(self, pid: int) -> Optional[WiaProperty]:
        p = self._find(pid)
        if p is None:
            return None
        subtype = int(getattr(p, "SubType", 0) or 0)
        lo = hi = step = None
        values: tuple = ()
        try:
            if subtype == SUBTYPE_RANGE:
                lo, hi, step = int(p.SubTypeMin), int(p.SubTypeMax), int(p.SubTypeStep)
            elif subtype == SUBTYPE_LIST:
                values = tuple(_com_list(p.SubTypeValues))
        except Exception:
            pass
        return WiaProperty(pid, self.get(pid), subtype, lo, hi, step, values)

    def set(self, pid: int, value: Any) -> bool:
        """Scrive una proprietà se esiste; ``False`` se l'elemento non l'ha."""
        p = self._find(pid)
        if p is None:
            return False
        p.Value = value
        return True

    def children(self) -> list:
        items = getattr(self.com, "Items", None)
        if items is None:
            return []
        return [WiaNode(x) for x in _com_list(items)]

    def transfer_bmp(self) -> bytes:
        """Trasferisce un'immagine in BMP attraverso un file temporaneo."""
        image = self.com.Transfer(FORMAT_BMP)
        fd, path = tempfile.mkstemp(prefix="scanengine-lite-", suffix=".bmp")
        os.close(fd)
        os.unlink(path)                 # SaveFile non sovrascrive un file esistente
        try:
            image.SaveFile(path)
            with open(path, "rb") as fh:
                return fh.read()
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass


class WiaApi:
    """Gestore dei dispositivi WIA (``WIA.DeviceManager``) creato nel thread corrente."""

    def __init__(self, manager: Any = None) -> None:
        if manager is None:
            if sys.platform != "win32":
                raise VendorComponentMissing("WIA esiste solo su Windows")
            try:
                import comtypes  # type: ignore[import-not-found]
                import comtypes.client  # type: ignore[import-not-found]
            except ImportError as exc:
                raise VendorComponentMissing("per WIA serve il pacchetto comtypes (pip install comtypes)") from exc
            try:
                comtypes.CoInitialize()
            except OSError:
                pass                    # COM già inizializzato in questo thread
            manager = comtypes.client.CreateObject("WIA.DeviceManager", dynamic=True)
        self.manager = manager
        self.thread = threading.get_ident()

    def device_infos(self) -> list:
        """``(identificativo, tipo, {proprietà})`` per ogni dispositivo WIA."""
        out = []
        for info in _com_list(self.manager.DeviceInfos):
            props: dict = {}
            for p in _com_list(info.Properties):
                try:
                    props[int(p.PropertyID)] = p.Value
                except Exception:
                    continue
            out.append((str(info.DeviceID), int(info.Type), props))
        return out

    def connect(self, device_id: str) -> WiaNode:
        for info in _com_list(self.manager.DeviceInfos):
            if str(info.DeviceID) == device_id:
                return WiaNode(info.Connect())
        raise UnsupportedDevice(f"dispositivo WIA non trovato: {device_id}")


def _thousandths_to_mm(v: Any) -> Optional[float]:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return round(n * MM_PER_INCH / 1000.0, 2) if n > 0 else None


def _to_thousandths(mm: float) -> int:
    return int(round(mm * 1000.0 / MM_PER_INCH))


def _wia_error(hr: Optional[int], exc: BaseException) -> ScanEngineError:
    if hr == ERROR_PAPER_JAM:
        return MediaError("carta inceppata", reason="jam")
    if hr == ERROR_COVER_OPEN:
        return MediaError("coperchio aperto", reason="cover_open")
    if hr == ERROR_PAPER_PROBLEM:
        return MediaError("problema con la carta", reason="paper_problem")
    if hr == ERROR_PAPER_EMPTY:
        return MediaError("alimentatore vuoto", reason="no_paper")
    if hr in (ERROR_BUSY, ERROR_DEVICE_LOCKED, ERROR_WARMING_UP):
        return DeviceBusy(f"scanner occupato o in riscaldamento (0x{hr:08X})")
    if hr in (ERROR_OFFLINE, ERROR_DEVICE_COMMUNICATION):
        return DeviceDisconnected(f"scanner non raggiungibile (0x{hr:08X})", phase="data")
    if hr == RPC_E_WRONG_THREAD:
        return UnsupportedOperation("oggetto WIA usato da un thread diverso da quello che l'ha creato")
    code = f"0x{hr:08X}" if hr is not None else type(exc).__name__
    return ProtocolError(f"WIA: operazione non riuscita ({code}: {exc})")


class _WiaDevice:
    """Uno scanner WIA collegato: capacità, impostazioni, trasferimento."""

    family = "wia"
    accepted_options: frozenset = frozenset()

    def __init__(self, api: WiaApi, device_id: str, info: DeviceInfo) -> None:
        self.thread = api.thread
        self.info = info
        try:
            self.root = api.connect(device_id)
            children = self.root.children()
        except ScanEngineError:
            raise
        except Exception as exc:
            raise _wia_error(hresult_of(exc), exc) from exc
        if not children:
            raise ProtocolError("WIA: il dispositivo non ha elementi d'immagine")
        self.item = children[0]
        self.capabilities = self._read_capabilities()

    def _resolutions(self) -> Resolutions:
        info = self.item.info(IPS_XRES)
        if info is not None and info.subtype == SUBTYPE_LIST and info.values:
            return tuple(sorted({int(v) for v in info.values}))
        if info is not None and info.subtype == SUBTYPE_RANGE and info.minimum is not None:
            return ResolutionRange(int(info.minimum), int(info.maximum), max(1, int(info.step or 1)))
        return _DEFAULT_RESOLUTIONS

    def _modes(self) -> tuple:
        info = self.item.info(IPA_DATATYPE)
        if info is None or info.subtype != SUBTYPE_LIST or not info.values:
            return (ColorMode.COLOR, ColorMode.GRAY, ColorMode.BW)
        vals = {int(v) for v in info.values}
        modes = [m for m, code in _DATATYPES.items() if code in vals]
        if ColorMode.GRAY not in modes and ColorMode.COLOR in modes:
            modes.append(ColorMode.GRAY)          # grigio ricavato dal colore
        if ColorMode.BW not in modes and (ColorMode.GRAY in modes or ColorMode.COLOR in modes):
            modes.append(ColorMode.BW)            # bianco e nero con una soglia
        return tuple(m for m in (ColorMode.COLOR, ColorMode.GRAY, ColorMode.BW) if m in modes)

    def _read_capabilities(self) -> Capabilities:
        root, item = self.root, self.item
        handling = root.get(DPS_DOCUMENT_HANDLING_CAPABILITIES)
        handling = int(handling) if handling is not None else FLATBED
        res = self._resolutions()
        optical = int(root.get(DPS_OPTICAL_XRES) or 0) or (res.maximum if isinstance(res, ResolutionRange)
                                                            else max(res))
        bed = (_thousandths_to_mm(root.get(DPS_HORIZONTAL_BED_SIZE)), _thousandths_to_mm(root.get(DPS_VERTICAL_BED_SIZE)))
        if None in bed:
            bed = (_thousandths_to_mm(item.get(IPS_MAX_HORIZONTAL_SIZE)) or 215.9,
                   _thousandths_to_mm(item.get(IPS_MAX_VERTICAL_SIZE)) or 297.0)
        feed = (_thousandths_to_mm(root.get(DPS_HORIZONTAL_SHEET_FEED_SIZE)) or bed[0],
                _thousandths_to_mm(root.get(DPS_VERTICAL_SHEET_FEED_SIZE)) or 355.6)
        common = dict(optical_dpi=optical, resolutions=res, color_modes=self._modes(), bit_depths=(8,))
        sources = []
        if handling & FLATBED or not handling & FEEDER:
            sources.append(SourceCapabilities("flatbed", SourceKind.FLATBED, "Piano", bed[0], bed[1], **common))
        if handling & FEEDER:
            sources.append(SourceCapabilities("adf", SourceKind.ADF, "Alimentatore", feed[0], feed[1], **common))
            if handling & DUPLEX:
                sources.append(SourceCapabilities("adf_duplex", SourceKind.ADF_DUPLEX, "Alimentatore fronte/retro",
                                                  feed[0], feed[1], **common))
        vendor = str(root.get(DIP_VEND_DESC) or self.info.identity.manufacturer or "")
        model = str(root.get(DIP_DEV_NAME) or self.info.label or self.info.identity.product)
        return Capabilities(vendor=vendor, model=model, sources=tuple(sources),
                            extra={"wia_document_handling": handling})

    @staticmethod
    def _try_set(node: WiaNode, pid: int, value: Any, *, essential: bool = False, what: str = "") -> bool:
        """Scrive una proprietà. Se il driver la rifiuta: errore chiaro per quelle essenziali, avviso per le altre."""
        try:
            return node.set(pid, value)
        except Exception as exc:
            hr = hresult_of(exc)
            code = f" (0x{hr:08X})" if hr is not None else ""
            if essential:
                raise InvalidSettings(f"il driver WIA non accetta {what or pid} = {value!r}{code}") from exc
            log.warning("il driver WIA non accetta la proprietà %s = %r%s: si continua", what or pid, value, code)
            return False

    def _set_page_prop(self, pid: int, value: Any, what: str) -> None:
        """Le proprietà di pagina stanno sulla radice; alcuni driver le mettono sull'elemento."""
        if not self._try_set(self.root, pid, value, what=what):
            self._try_set(self.item, pid, value, what=what)

    def _clamp(self, pid: int, value: int) -> int:
        info = self.item.info(pid)
        if info is not None and info.subtype == SUBTYPE_RANGE and info.maximum is not None:
            return max(int(info.minimum or 0), min(int(value), int(info.maximum)))
        return int(value)

    def apply_settings(self, plan: ScanPlan) -> None:
        """Ordine: sorgente; formato e intento; pagine e compressione; tipo di dati; formato della pagina;
        risoluzione (cambia i limiti dell'area); posizione ed estensione."""
        root, item = self.root, self.item
        feeder = plan.source.kind.is_feeder
        select = FLATBED if not feeder else (FEEDER | DUPLEX if plan.source.kind is SourceKind.ADF_DUPLEX else FEEDER)
        if root.has(DPS_DOCUMENT_HANDLING_SELECT):
            self._try_set(root, DPS_DOCUMENT_HANDLING_SELECT, select, essential=feeder, what="la sorgente")
        item.get(IPA_PREFERRED_FORMAT)
        self._try_set(item, IPA_FORMAT, FORMAT_BMP, what="il formato BMP")
        self._try_set(item, IPS_CUR_INTENT, 0, what="l'intento")
        if feeder:
            self._set_page_prop(DPS_PAGES, 1 if plan.settings.max_pages == 1 else 0, "il numero di pagine")
        self._try_set(item, IPA_COMPRESSION, COMPRESSION_NONE, what="la compressione")
        datatype = _DATATYPES[plan.color_mode]
        dt_info = item.info(IPA_DATATYPE)
        if dt_info is not None and dt_info.subtype == SUBTYPE_LIST and dt_info.values:
            allowed = {int(v) for v in dt_info.values}
            if datatype not in allowed:
                datatype = DATA_GRAYSCALE if (DATA_GRAYSCALE in allowed and plan.color_mode is ColorMode.BW) \
                    else DATA_COLOR
        self._try_set(item, IPA_DATATYPE, datatype, essential=True, what="il tipo di dati")
        if feeder:
            self._set_page_prop(DPS_PAGE_SIZE, PAGE_CUSTOM, "il formato della pagina")
            self._set_page_prop(DPS_PAGE_WIDTH, _to_thousandths(plan.area.left + plan.area.width), "la larghezza")
            self._set_page_prop(DPS_PAGE_HEIGHT, _to_thousandths(plan.area.top + plan.area.height), "l'altezza")
        self._try_set(item, IPS_XRES, plan.xres, essential=True, what="la risoluzione orizzontale")
        self._try_set(item, IPS_YRES, plan.yres, essential=True, what="la risoluzione verticale")
        self._try_set(item, IPS_XPOS, self._clamp(IPS_XPOS, plan.left_px), what="il margine sinistro")
        self._try_set(item, IPS_YPOS, self._clamp(IPS_YPOS, plan.top_px), what="il margine superiore")
        self._try_set(item, IPS_XEXTENT, self._clamp(IPS_XEXTENT, plan.width_px), what="la larghezza dell'area")
        self._try_set(item, IPS_YEXTENT, self._clamp(IPS_YEXTENT, plan.height_px), what="l'altezza dell'area")

    def scan(self, plan: ScanPlan, cancel: CancelToken, status: Callable[[str, str], None]) -> Iterator[ScanEvent]:
        feeder = plan.source.kind.is_feeder
        duplex = plan.source.kind is SourceKind.ADF_DUPLEX
        try:
            self.apply_settings(plan)
        except ScanEngineError:
            raise
        except Exception as exc:
            raise _wia_error(hresult_of(exc), exc) from exc
        page = 0
        while True:
            cancel.check()
            status(SCANNING, f"pagina {page + 1}")
            try:
                bmp = self.item.transfer_bmp()
            except Exception as exc:
                hr = hresult_of(exc)
                if feeder and hr == ERROR_PAPER_EMPTY and page > 0:
                    break                 # fine normale del lotto
                raise _wia_error(hr, exc) from exc
            page += 1
            arr = convert_mode(decode_image(bmp), plan.color_mode)
            side = "back" if duplex and page % 2 == 0 else "front"
            yield PageStart(_frame(plan, arr.shape[1], arr.shape[0], page=page, side=side))
            yield from _blocks(arr)
            yield PageEnd(arr.shape[0])
            status(PAGE_DONE, f"pagina {page}")
            if not feeder or (plan.settings.max_pages and page >= plan.settings.max_pages):
                break

    def close(self) -> None:
        self.root = None
        self.item = None


# ==========================================================================================
# TWAIN (Windows): interfaccia pubblica del TWAIN Working Group, specifica TWAIN 2.x
# ==========================================================================================
# Costanti e strutture dell'interfaccia pubblica TWAIN (https://twain.org/specification/).
# Su Windows le strutture sono impaccate a 2 byte e le funzioni usano la convenzione PASCAL (stdcall).

_FUNCTYPE = getattr(_ct, "WINFUNCTYPE", _ct.CFUNCTYPE)

DG_CONTROL = 0x0001
DG_IMAGE = 0x0002
DF_DSM2 = 0x10000000
DF_APP2 = 0x20000000
DF_DS2 = 0x40000000
DAT_NULL = 0x0000
DAT_CAPABILITY = 0x0001
DAT_EVENT = 0x0002
DAT_IDENTITY = 0x0003
DAT_PARENT = 0x0004
DAT_PENDINGXFERS = 0x0005
DAT_STATUS = 0x0008
DAT_USERINTERFACE = 0x0009
DAT_CALLBACK = 0x0010
DAT_IMAGEINFO = 0x0101
DAT_IMAGELAYOUT = 0x0102
DAT_IMAGENATIVEXFER = 0x0104
DAT_ENTRYPOINT = 0x0403
MSG_NULL = 0x0000
MSG_GET = 0x0001
MSG_GETCURRENT = 0x0002
MSG_GETFIRST = 0x0004
MSG_GETNEXT = 0x0005
MSG_SET = 0x0006
MSG_RESET = 0x0007
MSG_QUERYSUPPORT = 0x0008
MSG_XFERREADY = 0x0101
MSG_CLOSEDSREQ = 0x0102
MSG_CLOSEDSOK = 0x0103
MSG_DEVICEEVENT = 0x0104
MSG_OPENDSM = 0x0301
MSG_CLOSEDSM = 0x0302
MSG_OPENDS = 0x0401
MSG_CLOSEDS = 0x0402
MSG_DISABLEDS = 0x0501
MSG_ENABLEDS = 0x0502
MSG_PROCESSEVENT = 0x0601
MSG_ENDXFER = 0x0701
MSG_REGISTER_CALLBACK = 0x0902
TWRC_SUCCESS = 0
TWRC_FAILURE = 1
TWRC_CHECKSTATUS = 2
TWRC_CANCEL = 3
TWRC_DSEVENT = 4
TWRC_NOTDSEVENT = 5
TWRC_XFERDONE = 6
TWRC_ENDOFLIST = 7
TWRC_BUSY = 10
TWRC_SCANNERLOCKED = 11
TWCC_SUCCESS = 0
TWCC_BUMMER = 1
TWCC_LOWMEMORY = 2
TWCC_NODS = 3
TWCC_MAXCONNECTIONS = 4
TWCC_OPERATIONERROR = 5
TWCC_BADCAP = 6
TWCC_BADPROTOCOL = 9
TWCC_BADVALUE = 10
TWCC_SEQERROR = 11
TWCC_CAPUNSUPPORTED = 13
TWCC_CAPBADOPERATION = 14
TWCC_DENIED = 16
TWCC_PAPERJAM = 20
TWCC_PAPERDOUBLEFEED = 21
TWCC_CHECKDEVICEONLINE = 23
TWCC_INTERLOCK = 24
TWCC_DAMAGEDCORNER = 25
TWCC_FOCUSERROR = 26
TWCC_DOCTOOLIGHT = 27
TWCC_DOCTOODARK = 28
TWCC_NOMEDIA = 29
TWON_ARRAY = 3
TWON_ENUMERATION = 4
TWON_ONEVALUE = 5
TWON_RANGE = 6
TWON_DONTCARE16 = 0xFFFF
TWTY_INT8 = 0
TWTY_INT16 = 1
TWTY_INT32 = 2
TWTY_UINT8 = 3
TWTY_UINT16 = 4
TWTY_UINT32 = 5
TWTY_BOOL = 6
TWTY_FIX32 = 7
TWTY_FRAME = 8
TWTY_STR32 = 9
CAP_XFERCOUNT = 0x0001
ICAP_PIXELTYPE = 0x0101
ICAP_UNITS = 0x0102
ICAP_XFERMECH = 0x0103
CAP_FEEDERENABLED = 0x1002
CAP_FEEDERLOADED = 0x1003
CAP_AUTOFEED = 0x1007
CAP_INDICATORS = 0x100B
CAP_DUPLEX = 0x1012
CAP_DUPLEXENABLED = 0x1013
ICAP_PHYSICALWIDTH = 0x1111
ICAP_PHYSICALHEIGHT = 0x1112
ICAP_XNATIVERESOLUTION = 0x1116
ICAP_XRESOLUTION = 0x1118
ICAP_YRESOLUTION = 0x1119
ICAP_BITDEPTH = 0x112B
TWQC_SET = 0x0002
TWPT_BW = 0
TWPT_GRAY = 1
TWPT_RGB = 2
TWUN_INCHES = 0
TWSX_NATIVE = 0
TWDX_NONE = 0
TWLG_ITALIAN = 8
TWCY_ITALY = 39


class TW_FIX32(_ct.Structure):
    _pack_ = 2
    _fields_ = [("Whole", _ct.c_int16), ("Frac", _ct.c_uint16)]


class TW_FRAME(_ct.Structure):
    _pack_ = 2
    _fields_ = [("Left", TW_FIX32), ("Top", TW_FIX32), ("Right", TW_FIX32), ("Bottom", TW_FIX32)]


class TW_VERSION(_ct.Structure):
    _pack_ = 2
    _fields_ = [("MajorNum", _ct.c_uint16), ("MinorNum", _ct.c_uint16), ("Language", _ct.c_uint16),
                ("Country", _ct.c_uint16), ("Info", _ct.c_char * 34)]


class TW_IDENTITY(_ct.Structure):
    _pack_ = 2
    _fields_ = [("Id", _ct.c_uint32), ("Version", TW_VERSION), ("ProtocolMajor", _ct.c_uint16),
                ("ProtocolMinor", _ct.c_uint16), ("SupportedGroups", _ct.c_uint32),
                ("Manufacturer", _ct.c_char * 34), ("ProductFamily", _ct.c_char * 34), ("ProductName", _ct.c_char * 34)]


class TW_USERINTERFACE(_ct.Structure):
    _pack_ = 2
    _fields_ = [("ShowUI", _ct.c_uint16), ("ModalUI", _ct.c_uint16), ("hParent", _ct.c_void_p)]


class TW_CAPABILITY(_ct.Structure):
    _pack_ = 2
    _fields_ = [("Cap", _ct.c_uint16), ("ConType", _ct.c_uint16), ("hContainer", _ct.c_void_p)]


class TW_ONEVALUE(_ct.Structure):
    _pack_ = 2
    _fields_ = [("ItemType", _ct.c_uint16), ("Item", _ct.c_uint32)]


class TW_IMAGEINFO(_ct.Structure):
    _pack_ = 2
    _fields_ = [("XResolution", TW_FIX32), ("YResolution", TW_FIX32), ("ImageWidth", _ct.c_int32),
                ("ImageLength", _ct.c_int32), ("SamplesPerPixel", _ct.c_int16), ("BitsPerSample", _ct.c_int16 * 8),
                ("BitsPerPixel", _ct.c_int16), ("Planar", _ct.c_uint16), ("PixelType", _ct.c_int16),
                ("Compression", _ct.c_uint16)]


class TW_IMAGELAYOUT(_ct.Structure):
    _pack_ = 2
    _fields_ = [("Frame", TW_FRAME), ("DocumentNumber", _ct.c_uint32), ("PageNumber", _ct.c_uint32),
                ("FrameNumber", _ct.c_uint32)]


class TW_PENDINGXFERS(_ct.Structure):
    _pack_ = 2
    _fields_ = [("Count", _ct.c_uint16), ("EOJ", _ct.c_uint32)]


class TW_STATUS(_ct.Structure):
    _pack_ = 2
    _fields_ = [("ConditionCode", _ct.c_uint16), ("Data", _ct.c_uint16)]


class TW_EVENT(_ct.Structure):
    _pack_ = 2
    _fields_ = [("pEvent", _ct.c_void_p), ("TWMessage", _ct.c_uint16)]


class TW_ENTRYPOINT(_ct.Structure):
    _pack_ = 2
    _fields_ = [("Size", _ct.c_uint32), ("DSM_Entry", _ct.c_void_p), ("DSM_MemAllocate", _ct.c_void_p),
                ("DSM_MemFree", _ct.c_void_p), ("DSM_MemLock", _ct.c_void_p), ("DSM_MemUnlock", _ct.c_void_p)]


class TW_CALLBACK(_ct.Structure):
    _pack_ = 2
    _fields_ = [("CallBackProc", _ct.c_void_p), ("RefCon", _ct.c_uint32), ("Message", _ct.c_int16)]


_DSM_ENTRY_PROTO = _FUNCTYPE(_ct.c_uint16, _ct.POINTER(TW_IDENTITY), _ct.POINTER(TW_IDENTITY), _ct.c_uint32,
                             _ct.c_uint16, _ct.c_uint16, _ct.c_void_p)
_MEM_ALLOC_PROTO = _FUNCTYPE(_ct.c_void_p, _ct.c_uint32)
_MEM_FREE_PROTO = _FUNCTYPE(None, _ct.c_void_p)
_MEM_LOCK_PROTO = _FUNCTYPE(_ct.c_void_p, _ct.c_void_p)
_MEM_UNLOCK_PROTO = _FUNCTYPE(None, _ct.c_void_p)
_ITEM_SIZES = {TWTY_INT8: 1, TWTY_UINT8: 1, TWTY_INT16: 2, TWTY_UINT16: 2, TWTY_BOOL: 2, TWTY_INT32: 4,
               TWTY_UINT32: 4, TWTY_FIX32: 4, TWTY_FRAME: 16, TWTY_STR32: 34}


def fix32_to_float(raw: int) -> float:
    """``TW_FIX32`` letto come intero a 32 bit (parte intera nei 16 bit bassi) → numero."""
    whole, frac = struct.unpack("<hH", struct.pack("<I", raw & 0xFFFFFFFF))
    return whole + frac / 65536.0


def float_to_fix32(value: float) -> int:
    """Numero → ``TW_FIX32`` come intero a 32 bit, pronto per il campo ``Item`` di ``TW_ONEVALUE``."""
    v = int(round(value * 65536.0))
    whole, frac = v >> 16, v & 0xFFFF
    return struct.unpack("<I", struct.pack("<hH", whole, frac))[0]


def _fix_value(f: TW_FIX32) -> float:
    return f.Whole + f.Frac / 65536.0


def _fix32(value: float) -> TW_FIX32:
    raw = float_to_fix32(value)
    return TW_FIX32(_ct.c_int16(raw & 0xFFFF).value, (raw >> 16) & 0xFFFF)


def _item(itemtype: int, raw: bytes) -> Any:
    if itemtype == TWTY_FIX32:
        return fix32_to_float(struct.unpack("<I", raw[:4])[0])
    if itemtype == TWTY_FRAME:
        return tuple(fix32_to_float(struct.unpack("<I", raw[i:i + 4])[0]) for i in range(0, 16, 4))
    if itemtype == TWTY_STR32:
        return raw.split(b"\0", 1)[0].decode("latin-1")
    fmt = {TWTY_INT8: "<b", TWTY_UINT8: "<B", TWTY_INT16: "<h", TWTY_UINT16: "<H", TWTY_BOOL: "<H",
           TWTY_INT32: "<i", TWTY_UINT32: "<I"}.get(itemtype, "<I")
    return struct.unpack(fmt, raw[:struct.calcsize(fmt)])[0]


def parse_twain_container(contype: int, data: bytes) -> tuple:
    """Contenitore TWAIN (byte grezzi) → ``("one", v)``, ``("enum", [..], corrente, predefinito)``,
    ``("array", [..])`` oppure ``("range", minimo, massimo, passo, predefinito, corrente)``."""
    itemtype = struct.unpack_from("<H", data, 0)[0]
    size = _ITEM_SIZES.get(itemtype, 4)
    if contype == TWON_ONEVALUE:
        return ("one", _item(itemtype, data[2:2 + max(size, 4)]))
    if contype in (TWON_ENUMERATION, TWON_ARRAY):
        num = struct.unpack_from("<I", data, 2)[0]
        base = 14 if contype == TWON_ENUMERATION else 6
        values = [_item(itemtype, data[base + i * size: base + (i + 1) * size]) for i in range(num)]
        if contype == TWON_ARRAY:
            return ("array", values)
        cur, dflt = struct.unpack_from("<II", data, 6)
        return ("enum", values, cur, dflt)
    if contype == TWON_RANGE:
        vals = [_item(itemtype, data[2 + 4 * i: 6 + 4 * i]) for i in range(5)]
        return ("range", *vals)
    raise ProtocolError(f"TWAIN: contenitore di tipo {contype} non gestito")


def _container_bytes(contype: int, addr: int) -> bytes:
    """Byte di un contenitore TWAIN in memoria, letti solo per la lunghezza che gli spetta."""
    itemtype = struct.unpack("<H", _ct.string_at(addr, 2))[0]
    size = _ITEM_SIZES.get(itemtype, 4)
    if contype == TWON_ONEVALUE:
        return _ct.string_at(addr, 2 + max(size, 4))
    if contype == TWON_RANGE:
        return _ct.string_at(addr, 22)
    base = 14 if contype == TWON_ENUMERATION else 6
    num = struct.unpack("<I", _ct.string_at(addr + 2, 4))[0]
    return _ct.string_at(addr, base + num * size)


def _dib_size(addr: int) -> int:
    """Dimensione di una bitmap Windows senza intestazione di file (DIB) a partire dal suo indirizzo."""
    head = _ct.string_at(addr, 40)
    bi_size, width, height, _planes, bits, compression, size_image, _x, _y, clr_used, _imp = \
        struct.unpack("<IiiHHIIiiII", head)
    palette = clr_used or ((1 << bits) if bits <= 8 else 0)
    masks = 12 if (compression == 3 and bi_size == 40) else 0
    stride = ((width * bits + 31) // 32) * 4
    return bi_size + masks + palette * 4 + (size_image or stride * abs(height))


def decode_dib(dib: bytes) -> np.ndarray:
    """Bitmap Windows senza intestazione di file (come la consegna TWAIN) → ``(righe, colonne, canali)``."""
    from PIL import BmpImagePlugin, Image
    try:
        im = BmpImagePlugin.DibImageFile(io.BytesIO(dib))
        im.load()
    except Exception:
        bi_size, bits = struct.unpack_from("<I", dib, 0)[0], struct.unpack_from("<H", dib, 14)[0]
        compression, clr_used = struct.unpack_from("<I", dib, 16)[0], struct.unpack_from("<I", dib, 32)[0]
        palette = clr_used or ((1 << bits) if bits <= 8 else 0)
        offset = 14 + bi_size + (12 if (compression == 3 and bi_size == 40) else 0) + palette * 4
        im = Image.open(io.BytesIO(b"BM" + struct.pack("<IHHI", 14 + len(dib), 0, 0, offset) + dib))
        im.load()
    return np.ascontiguousarray(_pil_to_array(im))


def _twain_error(rc: int, cc: Optional[int], what: str) -> ScanEngineError:
    where = f"TWAIN, {what}"
    if rc in (TWRC_BUSY, TWRC_SCANNERLOCKED) or cc == TWCC_MAXCONNECTIONS:
        return DeviceBusy(f"{where}: scanner occupato o usato da un altro programma")
    if cc == TWCC_PAPERJAM:
        return MediaError(f"{where}: carta inceppata", reason="jam")
    if cc == TWCC_PAPERDOUBLEFEED:
        return MediaError(f"{where}: due fogli insieme", reason="paper_problem")
    if cc == TWCC_NOMEDIA:
        return MediaError(f"{where}: alimentatore vuoto", reason="no_paper")
    if cc == TWCC_INTERLOCK:
        return MediaError(f"{where}: coperchio aperto", reason="cover_open")
    if cc == TWCC_DAMAGEDCORNER:
        return MediaError(f"{where}: angolo del foglio danneggiato", reason="paper_problem")
    if cc == TWCC_CHECKDEVICEONLINE:
        return DeviceDisconnected(f"{where}: scanner spento o scollegato", phase=what)
    if cc == TWCC_DENIED:
        return DeviceAccessDenied(f"{where}: accesso negato", phase=what)
    if cc == TWCC_NODS:
        return UnsupportedDevice(f"{where}: sorgente TWAIN non trovata")
    if cc in (TWCC_BADVALUE, TWCC_BADCAP, TWCC_CAPUNSUPPORTED, TWCC_CAPBADOPERATION):
        return InvalidSettings(f"{where}: valore non accettato dal driver (condizione {cc})")
    if cc in (TWCC_DOCTOOLIGHT, TWCC_DOCTOODARK):
        return MediaError(f"{where}: documento troppo {'chiaro' if cc == TWCC_DOCTOOLIGHT else 'scuro'}",
                          reason="paper_problem")
    detail = f"codice {rc}" + (f", condizione {cc}" if cc is not None else "")
    return ProtocolError(f"{where}: operazione non riuscita ({detail})")


class _WinTwainPlatform:
    """Parti di Windows usate da TWAIN: gestore (twaindsm.dll), finestra nascosta, messaggi, memoria globale."""

    WS_POPUP = 0x80000000
    PM_REMOVE = 0x0001
    GHND = 0x0042

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise VendorComponentMissing("TWAIN è disponibile solo su Windows")
        import ctypes.wintypes as wt
        self._wt = wt
        u = _ct.WinDLL("user32", use_last_error=True)
        k = _ct.WinDLL("kernel32", use_last_error=True)
        u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, _ct.c_int, _ct.c_int, _ct.c_int,
                                      _ct.c_int, wt.HWND, _ct.c_void_p, _ct.c_void_p, _ct.c_void_p]
        u.CreateWindowExW.restype = wt.HWND
        u.DestroyWindow.argtypes = [wt.HWND]
        u.PeekMessageW.argtypes = [_ct.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT]
        u.TranslateMessage.argtypes = [_ct.POINTER(wt.MSG)]
        u.DispatchMessageW.argtypes = [_ct.POINTER(wt.MSG)]
        u.DispatchMessageW.restype = _ct.c_ssize_t
        k.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        k.GetModuleHandleW.restype = _ct.c_void_p
        k.GlobalAlloc.argtypes = [wt.UINT, _ct.c_size_t]
        k.GlobalAlloc.restype = _ct.c_void_p
        k.GlobalLock.argtypes = [_ct.c_void_p]
        k.GlobalLock.restype = _ct.c_void_p
        k.GlobalUnlock.argtypes = [_ct.c_void_p]
        k.GlobalFree.argtypes = [_ct.c_void_p]
        k.GlobalFree.restype = _ct.c_void_p
        k.GlobalSize.argtypes = [_ct.c_void_p]
        k.GlobalSize.restype = _ct.c_size_t
        self.user32, self.kernel32 = u, k
        self._entry = self._load_dsm()

    @staticmethod
    def _load_dsm():
        names = ["twaindsm.dll"] + (["twain_32.dll"] if _ct.sizeof(_ct.c_void_p) == 4 else [])
        for name in names:
            try:
                lib = _ct.WinDLL(name)
            except OSError:
                continue
            fn = lib.DSM_Entry
            fn.argtypes = [_ct.POINTER(TW_IDENTITY), _ct.POINTER(TW_IDENTITY), _ct.c_uint32, _ct.c_uint16,
                           _ct.c_uint16, _ct.c_void_p]
            fn.restype = _ct.c_uint16
            return fn
        bits = 64 if _ct.sizeof(_ct.c_void_p) == 8 else 32
        raise VendorComponentMissing(f"gestore TWAIN non trovato (twaindsm.dll a {bits} bit): si installa con il "
                                     "driver TWAIN dello scanner o da https://twain.org")

    def entry(self, origin: TW_IDENTITY, dest: Optional[TW_IDENTITY], dg: int, dat: int, msg: int,
              addr: Optional[int]) -> int:
        return int(self._entry(_ct.byref(origin), _ct.byref(dest) if dest is not None else None, dg, dat, msg,
                               addr))

    def create_window(self) -> int:
        hwnd = self.user32.CreateWindowExW(0, "STATIC", "scanengine_lite TWAIN", self.WS_POPUP, 0, 0, 0, 0, None,
                                           None, self.kernel32.GetModuleHandleW(None), None)
        if not hwnd:
            raise ProtocolError(f"TWAIN: finestra non creata (errore {_ct.get_last_error()})")
        return int(hwnd)

    def destroy_window(self, hwnd: int) -> None:
        self.user32.DestroyWindow(hwnd)

    def messages(self) -> Iterator:
        msg = self._wt.MSG()
        while self.user32.PeekMessageW(_ct.byref(msg), None, 0, 0, self.PM_REMOVE):
            yield msg

    def dispatch(self, msg: Any) -> None:
        self.user32.TranslateMessage(_ct.byref(msg))
        self.user32.DispatchMessageW(_ct.byref(msg))

    def alloc(self, size: int) -> int:
        return int(self.kernel32.GlobalAlloc(self.GHND, size) or 0)

    def lock(self, handle: int) -> int:
        return int(self.kernel32.GlobalLock(handle) or 0)

    def unlock(self, handle: int) -> None:
        self.kernel32.GlobalUnlock(handle)

    def free(self, handle: int) -> None:
        self.kernel32.GlobalFree(handle)

    def size(self, handle: int) -> int:
        return int(self.kernel32.GlobalSize(handle) or 0)


class _DsmMemory:
    """Funzioni di memoria del gestore TWAIN 2 (``DAT_ENTRYPOINT``)."""

    def __init__(self, ep: TW_ENTRYPOINT, platform: Any) -> None:
        self._alloc = _MEM_ALLOC_PROTO(ep.DSM_MemAllocate)
        self._free = _MEM_FREE_PROTO(ep.DSM_MemFree)
        self._lock = _MEM_LOCK_PROTO(ep.DSM_MemLock)
        self._unlock = _MEM_UNLOCK_PROTO(ep.DSM_MemUnlock)
        self._platform = platform

    def alloc(self, size: int) -> int:
        return int(self._alloc(size) or 0)

    def lock(self, handle: int) -> int:
        return int(self._lock(handle) or 0)

    def unlock(self, handle: int) -> None:
        self._unlock(handle)

    def free(self, handle: int) -> None:
        self._free(handle)

    def size(self, handle: int) -> int:
        return self._platform.size(handle)


class _TwainSession:
    """Gestore TWAIN aperto (stato 3) con la sua finestra nascosta; va usato nel thread che lo apre."""

    def __init__(self, platform: Any) -> None:
        self.p = platform
        self.thread = threading.get_ident()
        self.refs = 0
        app = TW_IDENTITY()
        app.Id = 0
        app.Version.MajorNum, app.Version.MinorNum = 0, 2
        app.Version.Language, app.Version.Country = TWLG_ITALIAN, TWCY_ITALY
        app.Version.Info = f"scanengine_lite {__version__}".encode("ascii")[:33]
        app.ProtocolMajor, app.ProtocolMinor = 2, 4
        app.SupportedGroups = DG_CONTROL | DG_IMAGE | DF_APP2
        app.Manufacturer = b"scanengine"
        app.ProductFamily = b"scanengine_lite"
        app.ProductName = b"scanengine_lite"
        self.app = app
        self.hwnd = _ct.c_void_p(self.p.create_window())
        rc = self.call(DG_CONTROL, DAT_PARENT, MSG_OPENDSM, self.hwnd)
        if rc != TWRC_SUCCESS:
            self.p.destroy_window(self.hwnd.value)
            raise ProtocolError(f"TWAIN: gestore non aperto (codice {rc}, condizione {self.condition()})")
        self.mem: Any = self.p
        if self.app.SupportedGroups & DF_DSM2:
            ep = TW_ENTRYPOINT()
            ep.Size = _ct.sizeof(TW_ENTRYPOINT)
            if self.call(DG_CONTROL, DAT_ENTRYPOINT, MSG_GET, ep) == TWRC_SUCCESS and ep.DSM_MemLock:
                self.mem = _DsmMemory(ep, self.p)

    def call(self, dg: int, dat: int, msg: int, data: Any = None, dest: Optional[TW_IDENTITY] = None) -> int:
        addr = _ct.addressof(data) if data is not None else None
        return int(self.p.entry(self.app, dest, dg, dat, msg, addr))

    def condition(self, dest: Optional[TW_IDENTITY] = None) -> Optional[int]:
        st = TW_STATUS()
        if self.call(DG_CONTROL, DAT_STATUS, MSG_GET, st, dest) == TWRC_SUCCESS:
            return int(st.ConditionCode)
        return None

    def sources(self) -> list:
        out = []
        ident = TW_IDENTITY()
        rc = self.call(DG_CONTROL, DAT_IDENTITY, MSG_GETFIRST, ident)
        while rc == TWRC_SUCCESS:
            out.append((ident.ProductName.decode("latin-1"), ident.Manufacturer.decode("latin-1"),
                        ident.ProductFamily.decode("latin-1"), int(ident.SupportedGroups)))
            ident = TW_IDENTITY()
            rc = self.call(DG_CONTROL, DAT_IDENTITY, MSG_GETNEXT, ident)
        return out

    def close(self) -> None:
        try:
            self.call(DG_CONTROL, DAT_PARENT, MSG_CLOSEDSM, self.hwnd)
        finally:
            self.p.destroy_window(self.hwnd.value)


class _TwainDevice:
    """Una sorgente TWAIN aperta (stato 4): capacità, impostazioni, trasferimento nativo una pagina alla volta."""

    family = "twain"
    accepted_options: frozenset = frozenset({"twain_timeout"})
    DEFAULT_TIMEOUT = 300.0

    def __init__(self, session: _TwainSession, product_name: str, info: DeviceInfo,
                 release: Callable[[], None]) -> None:
        self.s = session
        self.thread = session.thread
        self.info = info
        self._release = release
        self._enabled = False
        self._state6 = False
        self._callback_msg: Optional[int] = None
        self._callback_ref: Any = None
        src = TW_IDENTITY()
        src.ProductName = product_name.encode("latin-1", "replace")[:33]
        rc = session.call(DG_CONTROL, DAT_IDENTITY, MSG_OPENDS, src)
        if rc != TWRC_SUCCESS:
            cc = session.condition()
            release()
            raise _twain_error(rc, cc, "apertura")
        self.src = src
        self._open = True
        try:
            self._register_callback()
            self.capabilities = self._read_capabilities()
        except Exception:
            self.close()
            raise

    # -- capacità -------------------------------------------------------------------------

    def _register_callback(self) -> None:
        if not (self.s.app.SupportedGroups & DF_DSM2 and self.src.SupportedGroups & DF_DS2):
            return

        def on_event(origin: Any, dest: Any, dg: int, dat: int, msg: int, data: Any) -> int:
            self._callback_msg = int(msg)
            return TWRC_SUCCESS
        self._callback_ref = _DSM_ENTRY_PROTO(on_event)
        cb = TW_CALLBACK()
        cb.CallBackProc = _ct.cast(self._callback_ref, _ct.c_void_p).value
        if self.s.call(DG_CONTROL, DAT_CALLBACK, MSG_REGISTER_CALLBACK, cb, self.src) != TWRC_SUCCESS:
            self.s.condition(self.src)
            self._callback_ref = None

    def _get(self, cap: int, msg: int = MSG_GET) -> Optional[tuple]:
        c = TW_CAPABILITY(cap, TWON_DONTCARE16, None)
        rc = self.s.call(DG_CONTROL, DAT_CAPABILITY, msg, c, self.src)
        if rc != TWRC_SUCCESS:
            self.s.condition(self.src)
            return None
        if not c.hContainer:
            return None
        mem = self.s.mem
        try:
            addr = mem.lock(c.hContainer)
            if not addr:
                return None
            data = _container_bytes(c.ConType, addr)
            mem.unlock(c.hContainer)
            return parse_twain_container(c.ConType, data)
        finally:
            mem.free(c.hContainer)

    def _get_one(self, cap: int) -> Any:
        got = self._get(cap, MSG_GETCURRENT) or self._get(cap)
        if got is None:
            return None
        if got[0] == "one":
            return got[1]
        if got[0] == "enum":
            values, cur = got[1], got[2]
            return values[cur] if 0 <= cur < len(values) else (values[0] if values else None)
        if got[0] == "range":
            return got[5]
        return got[1][0] if got[1] else None

    def _can_set(self, cap: int) -> bool:
        got = self._get(cap, MSG_QUERYSUPPORT)
        if got is not None and got[0] == "one":
            return bool(int(got[1]) & TWQC_SET)
        return self._get(cap) is not None           # sorgenti TWAIN 1.x senza MSG_QUERYSUPPORT

    def _set(self, cap: int, itemtype: int, value: int, *, essential: bool = False, what: str = "") -> bool:
        mem = self.s.mem
        handle = mem.alloc(_ct.sizeof(TW_ONEVALUE))
        if not handle:
            raise ProtocolError("TWAIN: memoria non disponibile")
        try:
            ov = TW_ONEVALUE.from_address(mem.lock(handle))
            ov.ItemType = itemtype
            ov.Item = int(value) & 0xFFFFFFFF
            mem.unlock(handle)
            rc = self.s.call(DG_CONTROL, DAT_CAPABILITY, MSG_SET, TW_CAPABILITY(cap, TWON_ONEVALUE, handle), self.src)
        finally:
            mem.free(handle)
        if rc in (TWRC_SUCCESS, TWRC_CHECKSTATUS):
            return True
        cc = self.s.condition(self.src)
        if essential:
            raise InvalidSettings(f"il driver TWAIN non accetta {what or hex(cap)} = {value} (condizione {cc})")
        log.warning("il driver TWAIN non accetta %s = %s (condizione %s): si continua", what or hex(cap), value, cc)
        return False

    def _read_capabilities(self) -> Capabilities:
        self._set(ICAP_UNITS, TWTY_UINT16, TWUN_INCHES, what="i pollici come unità")
        got = self._get(ICAP_XRESOLUTION)
        if got and got[0] in ("enum", "array"):
            res: Resolutions = tuple(sorted({int(round(v)) for v in got[1] if v > 0})) or _DEFAULT_RESOLUTIONS
        elif got and got[0] == "range":
            res = ResolutionRange(int(round(got[1])), int(round(got[2])), max(1, int(round(got[3]))))
        elif got and got[0] == "one" and got[1] > 0:
            res = (int(round(got[1])),)
        else:
            res = _DEFAULT_RESOLUTIONS
        native = self._get_one(ICAP_XNATIVERESOLUTION)
        optical = int(round(native)) if native else (res.maximum if isinstance(res, ResolutionRange) else max(res))
        types = self._get(ICAP_PIXELTYPE)
        offered = {int(v) for v in types[1]} if types and types[0] in ("enum", "array") else \
            ({int(types[1])} if types and types[0] == "one" else {TWPT_BW, TWPT_GRAY, TWPT_RGB})
        self.pixel_types = offered
        modes = []
        if TWPT_RGB in offered:
            modes.append(ColorMode.COLOR)
        if offered & {TWPT_GRAY, TWPT_RGB}:
            modes.append(ColorMode.GRAY)              # ricavato dal colore se manca
        if offered:
            modes.append(ColorMode.BW)                # ricavato con una soglia se manca
        width = self._get_one(ICAP_PHYSICALWIDTH) or 8.5
        height = self._get_one(ICAP_PHYSICALHEIGHT) or 11.69
        common = dict(optical_dpi=optical, resolutions=res, color_modes=tuple(modes), bit_depths=(8,))
        self.has_feeder = self._can_set(CAP_FEEDERENABLED) and self._get(CAP_FEEDERLOADED) is not None
        duplex = self._get_one(CAP_DUPLEX)
        self.has_duplex = self.has_feeder and duplex not in (None, TWDX_NONE) and self._can_set(CAP_DUPLEXENABLED)
        w_mm, h_mm = float(width) * MM_PER_INCH, float(height) * MM_PER_INCH
        sources = [SourceCapabilities("flatbed", SourceKind.FLATBED, "Piano", w_mm, h_mm, **common)]
        if self.has_feeder:
            sources.append(SourceCapabilities("adf", SourceKind.ADF, "Alimentatore", w_mm, h_mm, **common))
            if self.has_duplex:
                sources.append(SourceCapabilities("adf_duplex", SourceKind.ADF_DUPLEX, "Alimentatore fronte/retro",
                                                  w_mm, h_mm, **common))
        return Capabilities(vendor=self.info.identity.manufacturer, model=self.info.identity.product,
                            sources=tuple(sources), extra={"twain_pixel_types": sorted(offered)})

    # -- passata --------------------------------------------------------------------------

    def _apply(self, plan: ScanPlan) -> None:
        feeder = plan.source.kind.is_feeder
        wanted = {ColorMode.BW: TWPT_BW, ColorMode.GRAY: TWPT_GRAY, ColorMode.COLOR: TWPT_RGB}[plan.color_mode]
        if wanted not in self.pixel_types:
            wanted = TWPT_GRAY if (plan.color_mode is ColorMode.BW and TWPT_GRAY in self.pixel_types) else TWPT_RGB
        self._set(ICAP_UNITS, TWTY_UINT16, TWUN_INCHES, what="i pollici come unità")
        self._set(ICAP_XFERMECH, TWTY_UINT16, TWSX_NATIVE, what="il trasferimento nativo")
        self._set(ICAP_PIXELTYPE, TWTY_UINT16, wanted, essential=True, what="il tipo di pixel")
        self._set(ICAP_BITDEPTH, TWTY_UINT16, {TWPT_BW: 1, TWPT_GRAY: 8, TWPT_RGB: 24}[wanted], what="la profondità")
        self._set(ICAP_XRESOLUTION, TWTY_FIX32, float_to_fix32(plan.xres), essential=True,
                  what="la risoluzione orizzontale")
        self._set(ICAP_YRESOLUTION, TWTY_FIX32, float_to_fix32(plan.yres), essential=True,
                  what="la risoluzione verticale")
        if self.has_feeder:
            self._set(CAP_FEEDERENABLED, TWTY_BOOL, int(feeder), essential=feeder, what="l'alimentatore")
            if feeder:
                self._set(CAP_AUTOFEED, TWTY_BOOL, 1, what="l'alimentazione automatica")
        if self.has_duplex:
            duplex = plan.source.kind is SourceKind.ADF_DUPLEX
            self._set(CAP_DUPLEXENABLED, TWTY_BOOL, int(duplex), essential=duplex, what="il fronte/retro")
        count = 1 if not feeder else (plan.settings.max_pages or -1)
        self._set(CAP_XFERCOUNT, TWTY_INT16, count, what="il numero di pagine")
        self._set(CAP_INDICATORS, TWTY_BOOL, 0, what="la finestra di avanzamento")
        layout = TW_IMAGELAYOUT()
        self.s.call(DG_IMAGE, DAT_IMAGELAYOUT, MSG_GET, layout, self.src)
        a = plan.area
        layout.Frame.Left, layout.Frame.Top = _fix32(a.left / MM_PER_INCH), _fix32(a.top / MM_PER_INCH)
        layout.Frame.Right = _fix32((a.left + a.width) / MM_PER_INCH)
        layout.Frame.Bottom = _fix32((a.top + a.height) / MM_PER_INCH)
        rc = self.s.call(DG_IMAGE, DAT_IMAGELAYOUT, MSG_SET, layout, self.src)
        if rc not in (TWRC_SUCCESS, TWRC_CHECKSTATUS):
            log.warning("il driver TWAIN non accetta l'area (condizione %s): si acquisisce l'area intera",
                        self.s.condition(self.src))
        if feeder and self._get_one(CAP_FEEDERLOADED) == 0:
            raise MediaError("alimentatore vuoto", reason="no_paper")

    def _wait_ready(self, cancel: CancelToken, timeout: float) -> None:
        deadline = time.monotonic() + timeout
        while True:
            message = self._callback_msg
            self._callback_msg = None
            if message is None:
                for msg in self.s.p.messages():
                    ev = TW_EVENT(_ct.addressof(msg), MSG_NULL)
                    if self.s.call(DG_CONTROL, DAT_EVENT, MSG_PROCESSEVENT, ev, self.src) == TWRC_DSEVENT:
                        if ev.TWMessage != MSG_NULL:
                            message = int(ev.TWMessage)
                            break
                    else:
                        self.s.p.dispatch(msg)
            if message == MSG_XFERREADY:
                return
            if message in (MSG_CLOSEDSREQ, MSG_CLOSEDSOK):
                raise Cancelled("TWAIN: il driver ha chiuso la scansione")
            cancel.check()
            if time.monotonic() > deadline:
                raise DeviceTimeout(f"TWAIN: nessuna pagina pronta entro {timeout:.0f} s", phase="attesa")
            cancel.wait(0.01)

    def _reset_pending(self) -> None:
        if self._state6:
            self.s.call(DG_CONTROL, DAT_PENDINGXFERS, MSG_RESET, TW_PENDINGXFERS(), self.src)
            self._state6 = False

    def _take(self, handle: int) -> bytes:
        mem = self.s.mem
        try:
            addr = mem.lock(handle)
            if not addr:
                raise ProtocolError("TWAIN: immagine consegnata senza dati")
            size = _dib_size(addr)
            total = mem.size(handle)
            data = _ct.string_at(addr, min(size, total) if total else size)
            mem.unlock(handle)
            return data
        finally:
            mem.free(handle)

    def scan(self, plan: ScanPlan, cancel: CancelToken, status: Callable[[str, str], None]) -> Iterator[ScanEvent]:
        feeder = plan.source.kind.is_feeder
        duplex = plan.source.kind is SourceKind.ADF_DUPLEX
        timeout = float(plan.settings.options.get("twain_timeout", self.DEFAULT_TIMEOUT))
        self._apply(plan)
        ui = TW_USERINTERFACE(0, 0, self.s.hwnd.value)
        rc = self.s.call(DG_CONTROL, DAT_USERINTERFACE, MSG_ENABLEDS, ui, self.src)
        if rc not in (TWRC_SUCCESS, TWRC_CHECKSTATUS):
            raise _twain_error(rc, self.s.condition(self.src), "avvio della scansione")
        self._enabled = True
        try:
            status(SCANNING, "in attesa dello scanner")
            self._wait_ready(cancel, timeout)
            self._state6 = True
            page = 0
            while True:
                cancel.check()
                status(SCANNING, f"pagina {page + 1}")
                info = TW_IMAGEINFO()
                if self.s.call(DG_IMAGE, DAT_IMAGEINFO, MSG_GET, info, self.src) != TWRC_SUCCESS:
                    info = None
                handle = _ct.c_void_p()
                rc = self.s.call(DG_IMAGE, DAT_IMAGENATIVEXFER, MSG_GET, handle, self.src)
                if rc == TWRC_XFERDONE:
                    try:
                        data = self._take(handle.value or 0)
                    finally:
                        pend = TW_PENDINGXFERS()
                        self.s.call(DG_CONTROL, DAT_PENDINGXFERS, MSG_ENDXFER, pend, self.src)
                        self._state6 = pend.Count != 0
                elif rc == TWRC_CANCEL:
                    if handle.value:
                        self.s.mem.free(handle.value)
                    pend = TW_PENDINGXFERS()
                    self.s.call(DG_CONTROL, DAT_PENDINGXFERS, MSG_ENDXFER, pend, self.src)
                    self._state6 = pend.Count != 0
                    if page == 0:
                        raise Cancelled("TWAIN: scansione annullata dal driver")
                    break
                else:
                    raise _twain_error(rc, self.s.condition(self.src), "trasferimento")
                page += 1
                arr = convert_mode(decode_dib(data), plan.color_mode)
                fmt = _frame(plan, arr.shape[1], arr.shape[0], page=page,
                             side="back" if duplex and page % 2 == 0 else "front")
                if info is not None:
                    xres, yres = _fix_value(info.XResolution), _fix_value(info.YResolution)
                    if xres > 0 and yres > 0:
                        fmt = replace(fmt, xres=int(round(xres)), yres=int(round(yres)))
                yield PageStart(fmt)
                yield from _blocks(arr)
                yield PageEnd(arr.shape[0])
                status(PAGE_DONE, f"pagina {page}")
                if not self._state6 or not feeder:
                    break
                if plan.settings.max_pages and page >= plan.settings.max_pages:
                    break
        finally:
            try:
                self._reset_pending()
            finally:
                self.s.call(DG_CONTROL, DAT_USERINTERFACE, MSG_DISABLEDS, ui, self.src)
                self._enabled = False

    def close(self) -> None:
        if not getattr(self, "_open", False):
            return
        self._open = False
        if threading.get_ident() != self.thread:
            log.warning("sorgente TWAIN chiusa da un altro thread: la chiusura vera avverrà all'uscita del programma")
            return
        try:
            if self._enabled:
                self._reset_pending()
                self.s.call(DG_CONTROL, DAT_USERINTERFACE, MSG_DISABLEDS,
                            TW_USERINTERFACE(0, 0, self.s.hwnd.value), self.src)
            self.s.call(DG_CONTROL, DAT_IDENTITY, MSG_CLOSEDS, self.src)
        finally:
            self._release()


# ==========================================================================================
# File su disco
# ==========================================================================================

IMAGE_SUFFIXES = frozenset({".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"})
RAW_SUFFIXES = frozenset({".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf", ".pef", ".srw"})
_FILE_DEFAULT_DPI = 300


def _image_files(path: Path) -> list:
    if path.is_dir():
        return sorted(p for p in path.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES | RAW_SUFFIXES)
    return [path]


def _load_pages(path: Path) -> Iterator[tuple]:
    """Pagine di un file come ``(matrice, dpi)``."""
    if path.suffix.lower() in RAW_SUFFIXES:
        try:
            import rawpy  # type: ignore[import-not-found]
        except ImportError as exc:
            raise VendorComponentMissing("per i file grezzi di fotocamera serve il pacchetto rawpy") from exc
        with rawpy.imread(str(path)) as raw:
            yield raw.postprocess(output_bps=16), _FILE_DEFAULT_DPI
        return
    from PIL import Image, ImageSequence
    try:
        im = Image.open(path)
    except Exception as exc:
        raise ProtocolError(f"immagine non leggibile: {path.name} ({exc})") from exc
    with im:
        for frame in ImageSequence.Iterator(im):
            dpi = frame.info.get("dpi", (_FILE_DEFAULT_DPI, _FILE_DEFAULT_DPI))[0] or _FILE_DEFAULT_DPI
            yield _pil_to_array(frame), int(round(float(dpi)))


class _FileDevice:
    family = "file"
    accepted_options: frozenset = frozenset()

    def __init__(self, path: Path, info: DeviceInfo) -> None:
        self.thread = None
        self.info = info
        self.path = path
        files = _image_files(path) if path.exists() else []
        if not files:
            raise MediaError(f"nessuna immagine in {path}", reason="no_paper")
        arr, dpi = next(_load_pages(files[0]))
        h, w = arr.shape[:2]
        kind = SourceKind.ADF if path.is_dir() else SourceKind.FILE
        src = SourceCapabilities("file", kind, "File", w * MM_PER_INCH / dpi, h * MM_PER_INCH / dpi, dpi, (dpi,),
                                 bit_depths=(8, 16))
        self.capabilities = Capabilities(vendor="", model=path.name, sources=(src,))

    def scan(self, plan: ScanPlan, cancel: CancelToken, status: Callable[[str, str], None]) -> Iterator[ScanEvent]:
        number = 0
        for f in _image_files(self.path):
            for arr, dpi in _load_pages(f):
                cancel.check()
                status(SCANNING, f"pagina {number + 1}")
                number += 1
                left, top = mm_to_px(plan.area.left, dpi), mm_to_px(plan.area.top, dpi)
                w, h = mm_to_px(plan.area.width, dpi), mm_to_px(plan.area.height, dpi)
                arr = arr[top:top + max(h, 1), left:left + max(w, 1)]
                if arr.size == 0:
                    raise InvalidSettings(f"l'area chiesta è fuori dall'immagine {f.name}")
                arr = convert_mode(arr, plan.color_mode, plan.bit_depth)
                bits = 1 if plan.color_mode is ColorMode.BW else (16 if arr.dtype == np.uint16 else 8)
                fmt = replace(_frame(plan, arr.shape[1], arr.shape[0], page=number), xres=dpi, yres=dpi,
                              bit_depth=bits)
                yield PageStart(fmt)
                yield from _blocks(arr)
                yield PageEnd(arr.shape[0])
                status(PAGE_DONE, f"pagina {number}")
                if plan.settings.max_pages and number >= plan.settings.max_pages:
                    return

    def close(self) -> None:
        pass


# ==========================================================================================
# Engine e Scanner
# ==========================================================================================


class Scanner:
    """Uno scanner aperto. Le operazioni sono serializzate; per WIA vanno fatte nel thread che l'ha aperto."""

    def __init__(self, engine: "Engine", info: DeviceInfo, device: Any,
                 status_callback: Optional[StatusCallback] = None) -> None:
        self.engine = engine
        self.info = info
        self.device = device
        self._status_callback = status_callback
        self._lock = threading.RLock()
        self._closed = False

    @property
    def capabilities(self) -> Capabilities:
        return self.device.capabilities

    @property
    def family(self) -> str:
        return self.device.family

    def plan(self, settings: Optional[ScanSettings] = None) -> ScanPlan:
        return make_plan(self.capabilities, settings or ScanSettings(), self.device.accepted_options)

    def _check_thread(self) -> None:
        owner = self.device.thread
        if owner is not None and owner != threading.get_ident():
            raise UnsupportedOperation(
                "questo scanner WIA è stato aperto in un altro thread: WIA (COM) va usato nel thread che "
                "l'ha aperto. Fare ricerca, apertura e scansione nello stesso thread di lavoro.")

    def _status(self, code: str, message: str = "") -> StatusEvent:
        event = StatusEvent(code, message)
        cb = self._status_callback
        if cb is not None:
            try:
                cb(event)
            except Exception:  # pragma: no cover - il callback del chiamante non deve rompere la scansione
                log.exception("errore nel callback di stato")
        return event

    def iter_scan(self, settings: Optional[ScanSettings] = None, *,
                  cancel: Optional[CancelToken] = None) -> Iterator[ScanEvent]:
        """Eventi della scansione: ``StatusEvent``, ``PageStart``, ``ImageBlock`` (a blocchi di righe), ``PageEnd``."""
        if self._closed:
            raise UnsupportedOperation("scanner già chiuso")
        self._check_thread()
        token = cancel or CancelToken()
        with self._lock:
            plan = self.plan(settings)
            pending: list = []

            def status(code: str, message: str = "") -> None:
                pending.append(self._status(code, message))
            try:
                for ev in self.device.scan(plan, token, status):
                    while pending:
                        yield pending.pop(0)
                    yield ev
                while pending:
                    yield pending.pop(0)
            except NoMoreMedia:
                return

    def iter_pages(self, settings: Optional[ScanSettings] = None, *,
                   cancel: Optional[CancelToken] = None) -> Iterator[Page]:
        """Una pagina intera alla volta, appena è pronta (comodo per un'interfaccia grafica)."""
        return iter_pages(self.iter_scan(settings, cancel=cancel))

    def scan(self, settings: Optional[ScanSettings] = None, *, cancel: Optional[CancelToken] = None,
             on_event: Optional[Callable[[ScanEvent], None]] = None) -> ScanResult:
        """Esegue la scansione e restituisce tutte le pagine in memoria."""
        def events() -> Iterator[ScanEvent]:
            for ev in self.iter_scan(settings, cancel=cancel):
                if on_event is not None:
                    on_event(ev)
                yield ev
        return ScanResult(pages=list(iter_pages(events())))

    def scan_to_file(self, path: Union[str, Path], settings: Optional[ScanSettings] = None, *,
                     format: Optional[str] = None, cancel: Optional[CancelToken] = None,
                     on_event: Optional[Callable[[ScanEvent], None]] = None, **writer_options: Any) -> list:
        """Scansione direttamente su file. TIFF e PDF: un file con tutte le pagine; PNG e JPEG: un file per
        pagina (``nome.png``, ``nome_002.png``, ...). Restituisce i percorsi scritti."""
        writer = writer_for(path, format, **writer_options)
        written: list = []
        try:
            in_page = False
            for ev in self.iter_scan(settings, cancel=cancel):
                if on_event is not None:
                    on_event(ev)
                if isinstance(ev, PageStart):
                    writer.begin_page(ev.format)
                    in_page = True
                elif isinstance(ev, ImageBlock) and in_page:
                    writer.write_lines(ev.lines)
                elif isinstance(ev, PageEnd) and in_page:
                    written.append(writer.end_page())
                    in_page = False
        finally:
            writer.close()
        return list(dict.fromkeys(written))

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self.device.close()
            finally:
                self.engine._forget(self)

    def __enter__(self) -> "Scanner":
        return self

    def __exit__(self, *exc: Any) -> bool:
        self.close()
        return False


class Engine:
    """Trova i dispositivi e li apre.

    ``wia``, ``twain``: ``None`` = automatico (solo su Windows), ``True``/``False`` per forzarli.
    ``file_sources``: file o cartelle da presentare come dispositivi.
    ``wia_manager_factory``, ``twain_platform_factory``: per le prove, funzioni che restituiscono un gestore
    WIA finto (:class:`FakeDeviceManager`) o un gestore TWAIN finto (:class:`FakeTwainDsm`). Se si passa
    il finto di un canale, l'altro canale resta spento, salvo indicazione esplicita.
    """

    def __init__(self, *, wia: Optional[bool] = None, twain: Optional[bool] = None, file_sources: Iterable = (),
                 status_callback: Optional[StatusCallback] = None,
                 wia_manager_factory: Optional[Callable[[], Any]] = None,
                 twain_platform_factory: Optional[Callable[[], Any]] = None) -> None:
        if wia is None:
            wia = (sys.platform == "win32" and twain_platform_factory is None) or wia_manager_factory is not None
        if twain is None:
            twain = (sys.platform == "win32" and wia_manager_factory is None) or twain_platform_factory is not None
        self.use_wia = bool(wia)
        self.use_twain = bool(twain)
        self._twain_factory = twain_platform_factory
        self.file_sources = [Path(p) for p in file_sources]
        self.status_callback = status_callback
        self.problems: list = []              # avvisi dell'ultima ricerca (per esempio comtypes mancante)
        self._wia_factory = wia_manager_factory
        self._local = threading.local()
        self._lock = threading.Lock()
        self._open: list = []

    # -- ricerca --------------------------------------------------------------------------

    def _wia(self) -> WiaApi:
        api = getattr(self._local, "wia", None)
        if api is None:
            manager = self._wia_factory() if self._wia_factory is not None else None
            api = WiaApi(manager)
            self._local.wia = api
        return api

    def _twain_acquire(self) -> _TwainSession:
        """Gestore TWAIN del thread corrente (aperto alla prima richiesta, con un contatore d'uso)."""
        session = getattr(self._local, "twain", None)
        if session is None:
            platform = self._twain_factory() if self._twain_factory is not None else _WinTwainPlatform()
            session = _TwainSession(platform)
            self._local.twain = session
        session.refs += 1
        return session

    def _twain_release(self, session: _TwainSession) -> None:
        session.refs -= 1
        if session.refs > 0 or threading.get_ident() != session.thread:
            return
        try:
            session.close()
        finally:
            if getattr(self._local, "twain", None) is session:
                self._local.twain = None

    def add_file_source(self, path: Union[str, Path]) -> None:
        self.file_sources.append(Path(path))

    def discover(self) -> list:
        """Dispositivi disponibili: scanner WIA (Windows) e sorgenti su file."""
        found: list = []
        self.problems = []
        if self.use_wia:
            try:
                infos = self._wia().device_infos()
            except Exception as exc:
                msg = f"WIA non disponibile: {exc}"
                log.warning(msg)
                self.problems.append(msg)
                infos = []
            for device_id, dev_type, props in infos:
                if dev_type != SCANNER_DEVICE_TYPE:
                    continue
                vid, pid = parse_pnp_usb_id(str(props.get(DIP_PNP_ID, "")))
                name = str(props.get(DIP_DEV_NAME) or props.get(DIP_DEV_DESC) or device_id)
                ident = DeviceIdentity(vendor_id=vid, product_id=pid,
                                       manufacturer=str(props.get(DIP_VEND_DESC, "") or ""), product=name)
                addr = DeviceAddress(TransportKind.WIA, device_id, backend="wia",
                                     extra={"port": str(props.get(DIP_PORT_NAME, "") or "")})
                found.append(DeviceInfo(addr, ident, CatalogMatch("wia", name, record_id="wia"), label=name))
        if self.use_twain:
            session = None
            try:
                session = self._twain_acquire()
                for name, manufacturer, family, _groups in session.sources():
                    addr = DeviceAddress(TransportKind.TWAIN, name, backend="twain", extra={"family": family})
                    ident = DeviceIdentity(manufacturer=manufacturer, product=name)
                    found.append(DeviceInfo(addr, ident, CatalogMatch("twain", name, record_id="twain"),
                                            label=f"{name} (TWAIN)"))
            except Exception as exc:
                msg = f"TWAIN non disponibile: {exc}"
                log.log(logging.INFO if isinstance(exc, VendorComponentMissing) else logging.WARNING, msg)
                self.problems.append(msg)
            finally:
                if session is not None:
                    self._twain_release(session)
        for p in self.file_sources:
            if not p.exists():
                self.problems.append(f"percorso inesistente: {p}")
                continue
            addr = DeviceAddress(TransportKind.FILE, str(p.resolve()), backend="file")
            found.append(DeviceInfo(addr, DeviceIdentity(product=p.name), CatalogMatch("file", p.name, record_id="file"),
                                    label=f"File: {p.name}"))
        return found

    def _resolve(self, device: Union[DeviceInfo, str]) -> DeviceInfo:
        if isinstance(device, DeviceInfo):
            return device
        devices = self.discover()
        keys = {device}
        if os.path.exists(device):
            keys.add(str(Path(device).resolve()))
        for d in devices:
            if d.id in keys or d.address.path in keys:
                return d
        text = str(device).lower()
        for d in devices:
            if text and text in d.describe().lower():
                return d
        raise UnsupportedDevice(f"dispositivo '{device}' non trovato")

    # -- apertura -------------------------------------------------------------------------

    def open(self, device: Union[DeviceInfo, str], *, cancel: Optional[CancelToken] = None,
             status_callback: Optional[StatusCallback] = None) -> Scanner:
        """Apre un dispositivo (``DeviceInfo``, ``.id``, percorso o parte del nome)."""
        info = self._resolve(device)
        if cancel is not None:
            cancel.check()
        if info.address.transport is TransportKind.WIA:
            dev: Any = _WiaDevice(self._wia(), info.address.path, info)
        elif info.address.transport is TransportKind.TWAIN:
            session = self._twain_acquire()
            dev = _TwainDevice(session, info.address.path, info, release=lambda: self._twain_release(session))
        elif info.address.transport is TransportKind.FILE:
            dev = _FileDevice(Path(info.address.path), info)
        else:  # pragma: no cover
            raise UnsupportedDevice(f"canale non gestito: {info.address.transport}")
        scanner = Scanner(self, info, dev, status_callback or self.status_callback)
        with self._lock:
            self._open.append(scanner)
        return scanner

    def _forget(self, scanner: Scanner) -> None:
        with self._lock:
            if scanner in self._open:
                self._open.remove(scanner)

    def close(self) -> None:
        with self._lock:
            scanners = list(self._open)
        for s in scanners:
            try:
                s.close()
            except Exception:  # pragma: no cover
                log.exception("chiusura non riuscita")

    def __enter__(self) -> "Engine":
        return self

    def __exit__(self, *exc: Any) -> bool:
        self.close()
        return False

    @staticmethod
    def implemented_families() -> list:
        return ["wia", "twain", "file"]


# ==========================================================================================
# Scrittori di file (in streaming)
# ==========================================================================================


class ImageWriter:
    """``begin_page(fmt)``, più volte ``write_lines(righe)``, ``end_page()``; alla fine ``close()``."""

    multipage = False

    def __init__(self, path: Union[str, Path], **options: Any) -> None:
        self.path = Path(path)
        self.options = options
        self.pages_written: list = []
        self._fmt: Optional[FrameFormat] = None
        self._page_index = 0

    def page_path(self) -> Path:
        if self.multipage or self._page_index <= 1:
            return self.path
        return self.path.with_name(f"{self.path.stem}_{self._page_index:03d}{self.path.suffix}")

    def begin_page(self, fmt: FrameFormat) -> None:
        self._page_index += 1
        self._fmt = fmt
        self._begin(fmt)

    def write_lines(self, lines: np.ndarray) -> None:
        if self._fmt is None:
            raise RuntimeError("write_lines prima di begin_page")
        self._write(lines if lines.ndim == 3 else lines[:, :, None])

    def end_page(self) -> Path:
        p = self._end()
        self.pages_written.append(p)
        self._fmt = None
        return p

    def close(self) -> None:
        self._close()

    def _begin(self, fmt: FrameFormat) -> None:
        raise NotImplementedError

    def _write(self, lines: np.ndarray) -> None:
        raise NotImplementedError

    def _end(self) -> Path:
        raise NotImplementedError

    def _close(self) -> None:
        pass

    def __enter__(self) -> "ImageWriter":
        return self

    def __exit__(self, *exc: Any) -> bool:
        self.close()
        return False


def _raw_rows(lines: np.ndarray, bit_depth: int, big_endian: bool) -> bytes:
    if bit_depth == 1:
        return np.packbits(lines.reshape(lines.shape[0], -1).astype(np.uint8), axis=1).tobytes()
    if bit_depth == 16:
        return lines.astype(">u2" if big_endian else "<u2").tobytes()
    if lines.dtype != np.uint8:
        lines = (lines >> 8).astype(np.uint8)
    return lines.tobytes()


_T_SHORT, _T_LONG, _T_RATIONAL, _T_ASCII = 3, 4, 5, 2


class TiffWriter(ImageWriter):
    """TIFF 6.0 "baseline" con Deflate; più pagine; la directory di ogni pagina va dopo i suoi dati."""

    multipage = True

    def __init__(self, path: Union[str, Path], *, compression: str = "deflate", rows_per_strip: int = 64,
                 software: str = "scanengine_lite", **options: Any) -> None:
        super().__init__(path, **options)
        self.compression = compression
        self.rows_per_strip = rows_per_strip
        self.software = software
        self._fh: Any = None
        self._last_ifd_link = 4
        self._pending: Optional[np.ndarray] = None
        self._strip_offsets: list = []
        self._strip_counts: list = []
        self._rows = 0

    def _begin(self, fmt: FrameFormat) -> None:
        if self._fh is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = open(self.path, "wb")
            self._fh.write(b"II*\x00\x00\x00\x00\x00")
            self._last_ifd_link = 4
        self._strip_offsets, self._strip_counts, self._rows, self._pending = [], [], 0, None

    def _flush_strip(self, rows: np.ndarray) -> None:
        assert self._fmt is not None
        data = _raw_rows(rows, self._fmt.bit_depth, big_endian=False)
        if self.compression == "deflate":
            data = zlib.compress(data, 6)
        fh = self._fh
        fh.seek(0, 2)
        if fh.tell() % 2:
            fh.write(b"\0")
        self._strip_offsets.append(fh.tell())
        self._strip_counts.append(len(data))
        fh.write(data)
        self._rows += rows.shape[0]

    def _write(self, lines: np.ndarray) -> None:
        buf = lines if self._pending is None else np.concatenate([self._pending, lines])
        n = buf.shape[0] // self.rows_per_strip * self.rows_per_strip
        for i in range(0, n, self.rows_per_strip):
            self._flush_strip(buf[i:i + self.rows_per_strip])
        self._pending = buf[n:] if n < buf.shape[0] else None

    def _end(self) -> Path:
        fmt = self._fmt
        assert fmt is not None and self._fh is not None
        if self._pending is not None and self._pending.shape[0]:
            self._flush_strip(self._pending)
        self._pending = None
        fh = self._fh
        spp, bps = fmt.channels, fmt.bit_depth
        sw = self.software.encode("ascii", "replace") + b"\0"
        entries = [
            (254, _T_LONG, 1, 0 if self._page_index <= 1 else 2),
            (256, _T_LONG, 1, fmt.width),
            (257, _T_LONG, 1, self._rows),
            (258, _T_SHORT, spp, [bps] * spp),
            (259, _T_SHORT, 1, 8 if self.compression == "deflate" else 1),
            (262, _T_SHORT, 1, 2 if spp >= 3 else 1),
            (273, _T_LONG, len(self._strip_offsets), self._strip_offsets),
            (277, _T_SHORT, 1, spp),
            (278, _T_LONG, 1, self.rows_per_strip),
            (279, _T_LONG, len(self._strip_counts), self._strip_counts),
            (282, _T_RATIONAL, 1, (fmt.xres, 1)),
            (283, _T_RATIONAL, 1, (fmt.yres, 1)),
            (284, _T_SHORT, 1, 1),
            (296, _T_SHORT, 1, 2),
            (297, _T_SHORT, 2, [self._page_index - 1, 0]),
            (305, _T_ASCII, len(sw), sw),
        ]
        entries.sort(key=lambda e: e[0])

        def pack(typ: int, value: Any) -> bytes:
            if typ == _T_SHORT:
                vals = value if isinstance(value, list) else [value]
                return struct.pack(f"<{len(vals)}H", *vals)
            if typ == _T_LONG:
                vals = value if isinstance(value, list) else [value]
                return struct.pack(f"<{len(vals)}I", *vals)
            if typ == _T_RATIONAL:
                return struct.pack("<II", *value)
            return bytes(value)

        fh.seek(0, 2)
        ifd = []
        for tag, typ, count, value in entries:
            raw = pack(typ, value)
            if len(raw) <= 4:
                ifd.append((tag, typ, count, raw.ljust(4, b"\0")))
            else:
                if fh.tell() % 2:
                    fh.write(b"\0")
                off = fh.tell()
                fh.write(raw)
                ifd.append((tag, typ, count, struct.pack("<I", off)))
        if fh.tell() % 2:
            fh.write(b"\0")
        ifd_pos = fh.tell()
        fh.write(struct.pack("<H", len(ifd)))
        for tag, typ, count, raw in ifd:
            fh.write(struct.pack("<HHI", tag, typ, count) + raw)
        next_link = fh.tell()
        fh.write(b"\0\0\0\0")
        fh.seek(self._last_ifd_link)
        fh.write(struct.pack("<I", ifd_pos))
        fh.seek(0, 2)
        self._last_ifd_link = next_link
        return self.path

    def _close(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


class PngWriter(ImageWriter):
    """PNG (ISO/IEC 15948): un file per pagina; 1, 8 o 16 bit, grigio o RGB."""

    def _begin(self, fmt: FrameFormat) -> None:
        self._tmp = tempfile.TemporaryFile()
        self._z = zlib.compressobj(6)
        self._rows = 0

    def _write(self, lines: np.ndarray) -> None:
        assert self._fmt is not None
        for row in lines:
            self._tmp.write(self._z.compress(b"\x00" + _raw_rows(row[None], self._fmt.bit_depth, big_endian=True)))
            self._rows += 1

    def _end(self) -> Path:
        fmt = self._fmt
        assert fmt is not None
        self._tmp.write(self._z.flush())
        self._tmp.seek(0)
        path = self.page_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        color_type = 2 if fmt.channels == 3 else 0
        with open(path, "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n")
            fh.write(_png_chunk(b"IHDR", struct.pack(">IIBBBBB", fmt.width, self._rows, fmt.bit_depth, color_type,
                                                     0, 0, 0)))
            ppm_x, ppm_y = int(round(fmt.xres * 10000 / 254)), int(round(fmt.yres * 10000 / 254))
            fh.write(_png_chunk(b"pHYs", struct.pack(">IIB", ppm_x, ppm_y, 1)))
            while True:
                block = self._tmp.read(1 << 20)
                if not block:
                    break
                fh.write(_png_chunk(b"IDAT", block))
            fh.write(_png_chunk(b"IEND", b""))
        self._tmp.close()
        return path


def _to_pil_8bit(arr: np.ndarray, bit_depth: int):
    from PIL import Image
    if bit_depth == 1:
        arr = (arr * 255).astype(np.uint8)
    elif arr.dtype != np.uint8:
        arr = (arr >> 8).astype(np.uint8)
    return Image.fromarray(np.ascontiguousarray(arr[:, :, 0] if arr.shape[2] == 1 else arr))


class JpegWriter(ImageWriter):
    """JPEG (attraverso Pillow): un file per pagina, 8 bit."""

    def __init__(self, path: Union[str, Path], *, quality: int = 90, **options: Any) -> None:
        super().__init__(path, **options)
        self.quality = quality

    def _begin(self, fmt: FrameFormat) -> None:
        self._parts: list = []

    def _write(self, lines: np.ndarray) -> None:
        self._parts.append(lines)

    def _end(self) -> Path:
        fmt = self._fmt
        assert fmt is not None
        path = self.page_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        arr = np.concatenate(self._parts) if self._parts else np.zeros((0, fmt.width, fmt.channels), np.uint8)
        _to_pil_8bit(arr, fmt.bit_depth).save(path, "JPEG", quality=self.quality, dpi=(fmt.xres, fmt.yres))
        self._parts = []
        return path


class PdfWriter(ImageWriter):
    """PDF (ISO 32000-1) con più pagine, una immagine per pagina.

    Pixel compressi senza perdita (Flate). Con ``jpeg_quality`` le pagine a colori e in grigio sono
    salvate in JPEG (file molto più piccoli). Ogni pagina misura quanto l'immagine alla sua risoluzione.
    I dati compressi delle pagine si accumulano in un solo file temporaneo, non in memoria.
    """

    multipage = True

    def __init__(self, path: Union[str, Path], *, jpeg_quality: Optional[int] = None, **options: Any) -> None:
        super().__init__(path, **options)
        self.jpeg_quality = jpeg_quality
        self._pages: list = []
        self._spool: Any = None

    def _begin(self, fmt: FrameFormat) -> None:
        if self._spool is None:
            self._spool = tempfile.TemporaryFile()
        self._spool.seek(0, 2)
        self._start = self._spool.tell()
        self._z = zlib.compressobj(6)
        self._rows = 0
        self._parts: list = []

    def _use_jpeg(self) -> bool:
        return self.jpeg_quality is not None and self._fmt is not None and self._fmt.bit_depth != 1

    def _write(self, lines: np.ndarray) -> None:
        assert self._fmt is not None
        if self._use_jpeg():
            self._parts.append(lines)
        else:
            self._spool.write(self._z.compress(_raw_rows(lines, self._fmt.bit_depth, big_endian=True)))
        self._rows += lines.shape[0]

    def _end(self) -> Path:
        fmt = self._fmt
        assert fmt is not None
        cs = "/DeviceRGB" if fmt.channels == 3 else "/DeviceGray"
        if self._use_jpeg():
            buf = io.BytesIO()
            arr = np.concatenate(self._parts) if self._parts else np.zeros((0, fmt.width, fmt.channels), np.uint8)
            _to_pil_8bit(arr, fmt.bit_depth).save(buf, "JPEG", quality=int(self.jpeg_quality or 85))
            self._spool.write(buf.getvalue())
            filt, bpc = "/DCTDecode", 8
        else:
            self._spool.write(self._z.flush())
            filt, bpc = "/FlateDecode", fmt.bit_depth
        length = self._spool.tell() - self._start
        self._pages.append(dict(start=self._start, length=length, filter=filt, w=fmt.width, h=self._rows, bpc=bpc,
                                cs=cs, xres=fmt.xres, yres=fmt.yres))
        self._parts = []
        return self.path

    def _close(self) -> None:
        if not self._pages:
            if self._spool is not None:
                self._spool.close()
                self._spool = None
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        n = len(self._pages)
        spool = self._spool
        # oggetti: 1 catalogo, 2 albero delle pagine, poi per ogni pagina: immagine, contenuto, pagina
        with open(self.path, "wb") as fh:
            fh.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
            offsets: dict = {}

            def obj(num: int, body: bytes, data: Optional[bytes] = None, segment: Optional[tuple] = None) -> None:
                offsets[num] = fh.tell()
                fh.write(b"%d 0 obj\n" % num + body)
                if data is not None or segment is not None:
                    fh.write(b"\nstream\n")
                    if data is not None:
                        fh.write(data)
                    else:
                        start, left = segment
                        spool.seek(start)
                        while left > 0:
                            chunk = spool.read(min(left, 1 << 20))
                            if not chunk:
                                break
                            fh.write(chunk)
                            left -= len(chunk)
                    fh.write(b"\nendstream")
                fh.write(b"\nendobj\n")

            kids = [5 + 3 * i for i in range(n)]
            obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
            obj(2, b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % n)
            for i, p in enumerate(self._pages):
                img, cnt, page = 3 + 3 * i, 4 + 3 * i, 5 + 3 * i
                obj(img, b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace %s /BitsPerComponent %d "
                         b"/Filter %s /Length %d >>" % (p["w"], p["h"], p["cs"].encode(), p["bpc"],
                                                        p["filter"].encode(), p["length"]),
                    segment=(p["start"], p["length"]))
                wpt = p["w"] * 72.0 / max(p["xres"], 1)
                hpt = p["h"] * 72.0 / max(p["yres"], 1)
                content = b"q %.3f 0 0 %.3f 0 0 cm /Im0 Do Q" % (wpt, hpt)
                obj(cnt, b"<< /Length %d >>" % len(content), data=content)
                obj(page, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Resources << /XObject << /Im0 %d 0 R "
                          b">> >> /Contents %d 0 R >>" % (wpt, hpt, img, cnt))
            total = 2 + 3 * n
            xref = fh.tell()
            fh.write(b"xref\n0 %d\n0000000000 65535 f \n" % (total + 1))
            for num in range(1, total + 1):
                fh.write(b"%010d 00000 n \n" % offsets[num])
            fh.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (total + 1, xref))
        spool.close()
        self._spool = None
        self._pages = []


WRITERS = {"tiff": TiffWriter, "tif": TiffWriter, "png": PngWriter, "jpeg": JpegWriter, "jpg": JpegWriter,
           "pdf": PdfWriter}


def writer_for(path: Union[str, Path], fmt: Optional[str] = None, **options: Any) -> ImageWriter:
    """Scrittore adatto al formato indicato o, in mancanza, all'estensione del file."""
    name = (fmt or Path(path).suffix.lstrip(".") or "tiff").lower()
    cls = WRITERS.get(name)
    if cls is None:
        raise InvalidSettings(f"formato di file sconosciuto: {name} (disponibili: tiff, pdf, png, jpeg)")
    return cls(path, **options)


# ==========================================================================================
# Riga di comando
# ==========================================================================================

_MODE_ALIASES = {"colore": "color", "grigio": "gray", "bn": "bw", "biancoenero": "bw"}
_SOURCE_ALIASES = {"piano": "flatbed", "alimentatore": "adf", "fronteretro": "adf_duplex"}


def _pick(engine: Engine, text: Optional[str], prefer_files: bool = False) -> DeviceInfo:
    devices = engine.discover()
    if not devices:
        raise UnsupportedDevice("nessun dispositivo trovato" + (f" ({'; '.join(engine.problems)})"
                                                                 if engine.problems else ""))
    if text is None:
        files = [d for d in devices if d.address.transport is TransportKind.FILE]
        return files[0] if (prefer_files and files) else devices[0]
    if text.isdigit() and 1 <= int(text) <= len(devices):
        return devices[int(text) - 1]
    return engine._resolve(text)


def _describe_caps(caps: Capabilities) -> str:
    lines = [f"{caps.vendor} {caps.model}".strip()]
    for s in caps.sources:
        res = s.resolution_list()
        res_text = ", ".join(map(str, res)) if len(res) <= 12 else f"{res[0]}…{res[-1]}"
        lines.append(f"  {s.id:11s} {s.label}: {s.max_width_mm:.1f} × {s.max_height_mm:.1f} mm, "
                     f"ottica {s.optical_dpi} dpi, risoluzioni {res_text}, modi {', '.join(m.value for m in s.color_modes)}")
    return "\n".join(lines)


def _cmd_doctor(engine: Engine) -> int:
    print(f"scanengine_lite {__version__} - Python {sys.version.split()[0]} su {sys.platform}")
    for mod in _needed_modules() + ["rawpy"]:
        try:
            m = __import__(mod)
            print(f"  [ok]    {mod} {getattr(m, '__version__', '')}")
        except ImportError:
            print(f"  [manca] {mod}" + (" (facoltativo, solo per i file RAW)" if mod == "rawpy" else ""))
    if sys.platform == "win32":
        try:
            _WinTwainPlatform()
            bits = 64 if _ct.sizeof(_ct.c_void_p) == 8 else 32
            print(f"  [ok]    gestore TWAIN (twaindsm.dll a {bits} bit)")
        except ScanEngineError as exc:
            print(f"  [manca] gestore TWAIN: {exc}")
    return _cmd_list(engine)


def _split_global_options(argv: Sequence[str]) -> tuple:
    """Le opzioni generali valgono in qualunque posizione, anche dopo il comando."""
    rest: list = []
    files: list = []
    flags = {"no_wia": False, "no_twain": False, "verbose": 0}
    it = iter(argv)
    for a in it:
        if a == "--file":
            files.append(next(it, ""))
        elif a.startswith("--file="):
            files.append(a.split("=", 1)[1])
        elif a == "--no-wia":
            flags["no_wia"] = True
        elif a == "--no-twain":
            flags["no_twain"] = True
        elif a == "--no-bootstrap":
            pass
        elif a in ("-v", "--verbose"):
            flags["verbose"] += 1
        elif a == "-vv":
            flags["verbose"] += 2
        else:
            rest.append(a)
    return rest, files, flags


def _cmd_list(engine: Engine) -> int:
    devices = engine.discover()
    for p in engine.problems:
        print(f"  ! {p}")
    if not devices:
        print("Nessun dispositivo trovato.")
        return 1
    for i, d in enumerate(devices, 1):
        print(f"{i:2d}. {d.label}  [{d.match.family if d.match else '?'}]  {d.id}")
    return 0


def _parse_area(text: Optional[str]) -> Area:
    if not text:
        return Area()
    vals = [float(v) for v in text.replace(";", ",").split(",")]
    if len(vals) != 4:
        raise InvalidSettings("--area vuole quattro numeri: sinistra,alto,larghezza,altezza (mm)")
    return Area(*vals)


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")      # console o file con una codifica limitata
        except (AttributeError, ValueError):  # pragma: no cover
            pass
    rest, files, flags = _split_global_options(sys.argv[1:] if argv is None else argv)
    p = argparse.ArgumentParser(prog="scanengine_lite", description="Scanner WIA e immagini da disco.",
                                epilog="Opzioni valide in qualunque posizione: --file PERCORSO (ripetibile), "
                                       "--no-wia, --no-twain, --no-bootstrap, -v.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("doctor", help="controllo dell'ambiente ed elenco (predefinito)")
    sub.add_parser("list", help="elenca i dispositivi")
    sp = sub.add_parser("info", help="capacità di un dispositivo")
    sp.add_argument("device", nargs="?", help="numero (da 'list'), identificativo o parte del nome")
    sp = sub.add_parser("scan", help="scansione su file")
    sp.add_argument("device", nargs="?", help="numero (da 'list'), identificativo o parte del nome")
    sp.add_argument("-o", "--output", required=True)
    sp.add_argument("-f", "--format", choices=["tiff", "pdf", "png", "jpeg"])
    sp.add_argument("-s", "--source", help="flatbed/piano, adf/alimentatore, adf_duplex/fronteretro")
    sp.add_argument("-r", "--resolution", type=int, default=300)
    sp.add_argument("-m", "--mode", default="color", help="color/colore, gray/grigio, bw/bn")
    sp.add_argument("-d", "--depth", type=int, default=8)
    sp.add_argument("--area", help="sinistra,alto,larghezza,altezza in mm")
    sp.add_argument("--pages", type=int, help="massimo di pagine dall'alimentatore")
    sp.add_argument("--jpeg-quality", type=int, help="JPEG: qualità; PDF: pagine in JPEG con questa qualità")
    sub.add_parser("selftest", help="prove interne con WIA e TWAIN finti (senza scanner)")
    args = p.parse_args(rest)
    verbose = flags["verbose"]
    logging.basicConfig(level=logging.DEBUG if verbose > 1 else logging.INFO if verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    if args.cmd == "selftest":
        return _selftest(verbosity=1 + verbose)
    engine = Engine(wia=False if flags["no_wia"] else None, twain=False if flags["no_twain"] else None,
                    file_sources=files)
    try:
        if args.cmd in (None, "doctor"):
            return _cmd_doctor(engine)
        if args.cmd == "list":
            return _cmd_list(engine)
        device = _pick(engine, getattr(args, "device", None), prefer_files=bool(files))
        with engine.open(device) as scanner:
            if args.cmd == "info":
                print(_describe_caps(scanner.capabilities))
                return 0
            mode = _MODE_ALIASES.get(args.mode.lower(), args.mode.lower())
            source = _SOURCE_ALIASES.get((args.source or "").lower(), args.source)
            try:
                color_mode = ColorMode(mode)
            except ValueError:
                raise InvalidSettings(f"modo sconosciuto: {args.mode}") from None
            settings = ScanSettings(source=source, resolution=args.resolution, color_mode=color_mode,
                                    bit_depth=args.depth, area=_parse_area(args.area), max_pages=args.pages)
            opts: dict = {}
            if args.jpeg_quality is not None:
                fmt_name = (args.format or Path(args.output).suffix.lstrip(".")).lower()
                opts["jpeg_quality" if fmt_name == "pdf" else "quality"] = args.jpeg_quality
            plan = scanner.plan(settings)
            print(f"{device.label}: {plan.source.label}, {plan.xres} dpi, {plan.color_mode.value}, "
                  f"{plan.area.width:.1f} × {plan.area.height:.1f} mm")
            cancel = CancelToken()
            try:
                files = scanner.scan_to_file(args.output, settings, format=args.format, cancel=cancel, **opts)
            except KeyboardInterrupt:
                cancel.cancel()
                print("Annullato.", file=sys.stderr)
                return 130
            for f in files:
                print(f"scritto {f}")
            return 0 if files else 1
    except ScanEngineError as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.close()


# ==========================================================================================
# Prove interne (python scanengine_lite.py selftest): WIA finto con gli stessi nomi dell'automazione
# ==========================================================================================


class FakeComError(Exception):
    """Errore COM finto con il suo HRESULT."""

    def __init__(self, hresult: int, text: str = "") -> None:
        super().__init__(hresult, text)
        self.hresult = hresult - (1 << 32) if hresult & 0x80000000 else hresult


class _FakeColl:
    def __init__(self, items: list) -> None:
        self._items = items

    @property
    def Count(self) -> int:
        return len(self._items)

    def Item(self, i: int) -> Any:
        return self._items[i - 1]


class _FakeProp:
    def __init__(self, owner: "_FakeNode", pid: int, value: Any, *, subtype: int = 0, lo: Any = None, hi: Any = None,
                 step: Any = None, values: Sequence = ()) -> None:
        self._owner = owner
        self.PropertyID = pid
        self.Name = str(pid)
        self._value = value
        self.SubType = subtype
        self.SubTypeMin, self.SubTypeMax, self.SubTypeStep = lo, hi, step
        self.SubTypeValues = _FakeColl(list(values))
        self.IsReadOnly = False
        self.reject = False                 # True: il driver finto rifiuta la scrittura

    @property
    def Value(self) -> Any:
        return self._value

    @Value.setter
    def Value(self, v: Any) -> None:
        if self.reject:
            raise FakeComError(0x80070057, "valore non accettato")
        self._owner.writes.append((self.PropertyID, v))
        self._value = v


class _FakeNode:
    def __init__(self) -> None:
        self.writes: list = []
        self._props: list = []
        self._children: list = []

    def prop(self, pid: int, value: Any, **kw: Any) -> "_FakeNode":
        self._props.append(_FakeProp(self, pid, value, **kw))
        return self

    @property
    def Properties(self) -> _FakeColl:
        return _FakeColl(self._props)

    @property
    def Items(self) -> _FakeColl:
        return _FakeColl(self._children)

    def value(self, pid: int) -> Any:
        return next((p.Value for p in self._props if p.PropertyID == pid), None)


class _FakeImageFile:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def SaveFile(self, path: str) -> None:
        with open(path, "xb") as fh:
            fh.write(self._data)


class _FakeItem(_FakeNode):
    def __init__(self, device: "FakeWiaDevice") -> None:
        super().__init__()
        self.device = device
        self.transfers = 0

    def Transfer(self, fmt: str) -> _FakeImageFile:
        from PIL import Image
        dev = self.device
        if fmt != FORMAT_BMP:
            raise FakeComError(ERROR_GENERAL)
        if dev.fail_code is not None:
            raise FakeComError(dev.fail_code)
        feeder = bool((dev.root.value(DPS_DOCUMENT_HANDLING_SELECT) or FLATBED) & FEEDER)
        if feeder:
            if dev.sheets_left <= 0:
                raise FakeComError(ERROR_PAPER_EMPTY)
            dev.sheets_left -= 1
        self.transfers += 1
        w, h = int(self.value(IPS_XEXTENT)), int(self.value(IPS_YEXTENT))
        y = np.arange(h)[:, None]
        x = np.arange(w)[None, :]
        base = ((y * 3 + x * 5 + self.transfers * 11) % 256).astype(np.uint8)
        dt = int(self.value(IPA_DATATYPE))
        if dt == DATA_COLOR:
            img = Image.fromarray(np.stack([base, base // 2, 255 - base], axis=-1))
        elif dt == DATA_GRAYSCALE:
            img = Image.fromarray(base)
        else:
            img = Image.fromarray(base >= 128)
        buf = io.BytesIO()
        img.save(buf, "BMP")
        return _FakeImageFile(buf.getvalue())


class FakeWiaDevice:
    """Scanner WIA finto: piano, alimentatore, fronte/retro, tipi di dati e risoluzioni configurabili."""

    def __init__(self, *, handling: int = FLATBED, sheets: int = 0, datatypes: Sequence = (0, 2, 3),
                 resolutions: Sequence = (75, 150, 300, 600), fail_code: Optional[int] = None,
                 name: str = "Scanner di prova") -> None:
        self.sheets_left = sheets
        self.fail_code = fail_code
        root = _FakeNode()
        root.prop(DIP_DEV_NAME, name).prop(DIP_VEND_DESC, "Prove S.r.l.")
        root.prop(DPS_DOCUMENT_HANDLING_CAPABILITIES, handling).prop(DPS_DOCUMENT_HANDLING_SELECT, FLATBED)
        root.prop(DPS_HORIZONTAL_BED_SIZE, 8500).prop(DPS_VERTICAL_BED_SIZE, 11690)
        root.prop(DPS_OPTICAL_XRES, max(resolutions))
        if handling & FEEDER:
            root.prop(DPS_HORIZONTAL_SHEET_FEED_SIZE, 8500).prop(DPS_VERTICAL_SHEET_FEED_SIZE, 14000)
            root.prop(DPS_PAGES, 1).prop(DPS_PAGE_SIZE, 0).prop(DPS_PAGE_WIDTH, 8500).prop(DPS_PAGE_HEIGHT, 11000)
        item = _FakeItem(self)
        item.prop(IPA_PREFERRED_FORMAT, FORMAT_BMP).prop(IPA_FORMAT, FORMAT_BMP)
        item.prop(IPS_CUR_INTENT, 0).prop(IPA_COMPRESSION, 0)
        item.prop(IPA_DATATYPE, 3, subtype=SUBTYPE_LIST, values=datatypes)
        item.prop(IPS_XRES, 150, subtype=SUBTYPE_LIST, values=resolutions)
        item.prop(IPS_YRES, 150, subtype=SUBTYPE_LIST, values=resolutions)
        for pid in (IPS_XPOS, IPS_YPOS):
            item.prop(pid, 0, subtype=SUBTYPE_RANGE, lo=0, hi=5000, step=1)
        item.prop(IPS_XEXTENT, 100, subtype=SUBTYPE_RANGE, lo=1, hi=5100, step=1)
        item.prop(IPS_YEXTENT, 100, subtype=SUBTYPE_RANGE, lo=1, hi=7014, step=1)
        root._children.append(item)
        self.root, self.item = root, item

    def reject(self, pid: int) -> None:
        """Il driver finto rifiuterà la scrittura della proprietà ``pid`` dell'elemento d'immagine."""
        for p in self.item._props:
            if p.PropertyID == pid:
                p.reject = True


class _FakeDeviceInfo:
    def __init__(self, device_id: str, device: Optional[FakeWiaDevice], pnp: str = "", dev_type: int = 1,
                 name: str = "") -> None:
        self.DeviceID = device_id
        self.Type = dev_type
        self._device = device
        node = _FakeNode()
        node.prop(DIP_DEV_NAME, name or (device.root.value(DIP_DEV_NAME) if device else "Fotocamera"))
        node.prop(DIP_VEND_DESC, "Prove S.r.l.").prop(DIP_PNP_ID, pnp).prop(DIP_PORT_NAME, "\\\\.\\Usbscan0")
        self.Properties = node.Properties

    def Connect(self) -> Any:
        if self._device is None:
            raise FakeComError(ERROR_OFFLINE)
        return self._device.root


class FakeDeviceManager:
    """Gestore WIA finto: ``Engine(wia_manager_factory=lambda: FakeDeviceManager([...]))``."""

    def __init__(self, infos: list) -> None:
        self.DeviceInfos = _FakeColl(infos)


def fake_manager(*devices: FakeWiaDevice) -> FakeDeviceManager:
    infos = [_FakeDeviceInfo(f"{{FAKE}}\\{i:04d}", d, pnp=f"USB\\VID_1234&PID_{0x5678 + i:04X}\\1")
             for i, d in enumerate(devices)]
    return FakeDeviceManager(infos)


class FakeTwainSource:
    """Sorgente TWAIN finta: piano, alimentatore, fronte/retro, tipi di pixel e risoluzioni configurabili."""

    def __init__(self, name: str = "Scanner TWAIN di prova", *, manufacturer: str = "Prove S.r.l.",
                 feeder: bool = False, duplex: bool = False, sheets: int = 0, pixel_types: Sequence = (0, 1, 2),
                 resolutions: Sequence = (100, 150, 200, 300, 600), resolution_range: Optional[tuple] = None,
                 width_in: float = 8.5, height_in: float = 11.69, fail_cc: Optional[int] = None, ds2: bool = True,
                 querysupport: bool = True, never_ready: bool = False, reject: Sequence = ()) -> None:
        self.name, self.manufacturer = name, manufacturer
        self.feeder, self.duplex, self.sheets = feeder, duplex, sheets
        self.pixel_types, self.resolutions, self.resolution_range = tuple(pixel_types), tuple(resolutions), \
            resolution_range
        self.width_in, self.height_in = width_in, height_in
        self.fail_cc, self.ds2, self.querysupport, self.never_ready = fail_cc, ds2, querysupport, never_ready
        self.reject = set(reject)
        self.values: dict = {ICAP_PIXELTYPE: 2, ICAP_XRESOLUTION: 100.0, ICAP_YRESOLUTION: 100.0, ICAP_UNITS: 0,
                             CAP_FEEDERENABLED: 0, CAP_DUPLEXENABLED: 0, CAP_XFERCOUNT: -1, ICAP_BITDEPTH: 8}
        self.frame = (0.0, 0.0, width_in, height_in)
        self.sets: list = []
        self.transferred = 0


class FakeTwainDsm:
    """Gestore TWAIN finto con la sua "piattaforma" (finestra, messaggi, memoria).

    Uso: ``Engine(twain_platform_factory=lambda: FakeTwainDsm([FakeTwainSource(feeder=True, sheets=3)]))``.
    ``dsm2=False`` imita un gestore TWAIN 1.x (niente funzioni di memoria del gestore, niente richiami).
    """

    def __init__(self, sources: Sequence, *, dsm2: bool = True) -> None:
        self.sources = list(sources)
        self.dsm2 = dsm2
        self.mem: dict = {}
        self._next_handle = 1
        self.log: list = []
        self.cc = 0
        self.ds: Optional[FakeTwainSource] = None
        self.enabled = False
        self.queue: list = []
        self.callback: Any = None
        self._iter = 0
        self._msg = (_ct.c_char * 48)()
        if dsm2:
            self._funcs = (_MEM_ALLOC_PROTO(self.alloc), _MEM_FREE_PROTO(self.free), _MEM_LOCK_PROTO(self.lock),
                           _MEM_UNLOCK_PROTO(self.unlock))

    # -- piattaforma -----------------------------------------------------------------------

    def create_window(self) -> int:
        return 0x1234

    def destroy_window(self, hwnd: int) -> None:
        pass

    def messages(self) -> Iterator:
        yield self._msg

    def dispatch(self, msg: Any) -> None:
        pass

    def alloc(self, size: int) -> int:
        handle = self._next_handle
        self._next_handle += 1
        self.mem[handle] = (_ct.c_char * max(int(size), 1))()
        return handle

    def lock(self, handle: Any) -> int:
        buf = self.mem.get(int(handle or 0))
        return _ct.addressof(buf) if buf is not None else 0

    def unlock(self, handle: Any) -> None:
        pass

    def free(self, handle: Any) -> None:
        self.mem.pop(int(handle or 0), None)

    def size(self, handle: Any) -> int:
        buf = self.mem.get(int(handle or 0))
        return len(buf) if buf is not None else 0

    # -- DSM_Entry -------------------------------------------------------------------------

    def _fail(self, cc: int) -> int:
        self.cc = cc
        return TWRC_FAILURE

    def _container(self, contype: int, itemtype: int, payload: bytes) -> int:
        handle = self.alloc(len(payload) + 2)
        _ct.memmove(self.lock(handle), struct.pack("<H", itemtype) + payload, len(payload) + 2)
        return handle

    def _cap_get(self, src: FakeTwainSource, cap: int, current: bool) -> Optional[tuple]:
        fix = float_to_fix32
        if cap == ICAP_XRESOLUTION or cap == ICAP_YRESOLUTION:
            cur = src.values[cap]
            if current:
                return TWON_ONEVALUE, TWTY_FIX32, struct.pack("<I", fix(cur))
            if src.resolution_range:
                lo, hi, step = src.resolution_range
                return TWON_RANGE, TWTY_FIX32, struct.pack("<5I", fix(lo), fix(hi), fix(step), fix(lo), fix(cur))
            items = b"".join(struct.pack("<I", fix(v)) for v in src.resolutions)
            return TWON_ENUMERATION, TWTY_FIX32, struct.pack("<III", len(src.resolutions), 0, 0) + items
        if cap == ICAP_PIXELTYPE:
            if current:
                return TWON_ONEVALUE, TWTY_UINT16, struct.pack("<I", src.values[cap])
            items = b"".join(struct.pack("<H", v) for v in src.pixel_types)
            idx = src.pixel_types.index(src.values[cap]) if src.values[cap] in src.pixel_types else 0
            return TWON_ENUMERATION, TWTY_UINT16, struct.pack("<III", len(src.pixel_types), idx, 0) + items
        if cap == ICAP_PHYSICALWIDTH:
            return TWON_ONEVALUE, TWTY_FIX32, struct.pack("<I", fix(src.width_in))
        if cap == ICAP_PHYSICALHEIGHT:
            return TWON_ONEVALUE, TWTY_FIX32, struct.pack("<I", fix(src.height_in))
        if cap == ICAP_XNATIVERESOLUTION:
            return TWON_ONEVALUE, TWTY_FIX32, struct.pack("<I", fix(max(src.resolutions)))
        if cap in (CAP_FEEDERENABLED, CAP_FEEDERLOADED, CAP_AUTOFEED) and src.feeder:
            value = int(src.sheets > 0) if cap == CAP_FEEDERLOADED else src.values.get(cap, 0)
            return TWON_ONEVALUE, TWTY_BOOL, struct.pack("<I", value)
        if cap == CAP_DUPLEX:
            return TWON_ONEVALUE, TWTY_UINT16, struct.pack("<I", 1 if src.duplex else 0)
        if cap == CAP_DUPLEXENABLED and src.duplex:
            return TWON_ONEVALUE, TWTY_BOOL, struct.pack("<I", src.values.get(cap, 0))
        return None

    def _cap_set(self, src: FakeTwainSource, cap: int, itemtype: int, item: int) -> int:
        if cap in src.reject:
            return self._fail(TWCC_BADVALUE)
        if itemtype == TWTY_FIX32:
            value: Any = fix32_to_float(item)
        elif itemtype == TWTY_INT16:
            value = struct.unpack("<h", struct.pack("<H", item & 0xFFFF))[0]
        else:
            value = item & 0xFFFF if itemtype in (TWTY_UINT16, TWTY_BOOL) else item
        if cap in (ICAP_XRESOLUTION, ICAP_YRESOLUTION):
            ok = (src.resolution_range and src.resolution_range[0] <= value <= src.resolution_range[1]) or \
                value in src.resolutions
            if not ok:
                return self._fail(TWCC_BADVALUE)
        if cap == ICAP_PIXELTYPE and value not in src.pixel_types:
            return self._fail(TWCC_BADVALUE)
        if cap in (CAP_FEEDERENABLED, CAP_AUTOFEED, CAP_FEEDERLOADED) and not src.feeder:
            return self._fail(TWCC_CAPUNSUPPORTED)
        if cap == CAP_DUPLEXENABLED and not src.duplex:
            return self._fail(TWCC_CAPUNSUPPORTED)
        src.values[cap] = value
        src.sets.append((cap, value))
        return TWRC_SUCCESS

    def _dib(self, src: FakeTwainSource) -> bytes:
        from PIL import Image
        xres, yres = src.values[ICAP_XRESOLUTION], src.values[ICAP_YRESOLUTION]
        left, top, right, bottom = src.frame
        w, h = max(1, int(round((right - left) * xres))), max(1, int(round((bottom - top) * yres)))
        y = np.arange(h)[:, None]
        x = np.arange(w)[None, :]
        base = ((y * 7 + x * 3 + src.transferred * 13) % 256).astype(np.uint8)
        pt = src.values[ICAP_PIXELTYPE]
        img = Image.fromarray(np.stack([base, base // 2, 255 - base], -1)) if pt == TWPT_RGB else \
            Image.fromarray(base) if pt == TWPT_GRAY else Image.fromarray(base >= 128)
        buf = io.BytesIO()
        img.save(buf, "BMP", dpi=(xres, yres))
        return buf.getvalue()[14:]                   # senza intestazione di file: è un DIB

    def entry(self, origin: TW_IDENTITY, dest: Optional[TW_IDENTITY], dg: int, dat: int, msg: int,
              addr: Optional[int]) -> int:
        self.log.append((dg, dat, msg))
        src = self.ds
        if (dg, dat, msg) == (DG_CONTROL, DAT_PARENT, MSG_OPENDSM):
            origin.Id = 1
            if self.dsm2:
                origin.SupportedGroups |= DF_DSM2
            return TWRC_SUCCESS
        if (dg, dat, msg) == (DG_CONTROL, DAT_PARENT, MSG_CLOSEDSM):
            return TWRC_SUCCESS
        if (dg, dat, msg) == (DG_CONTROL, DAT_ENTRYPOINT, MSG_GET):
            if not self.dsm2:
                return self._fail(TWCC_BADPROTOCOL)
            ep = TW_ENTRYPOINT.from_address(addr)
            ep.DSM_MemAllocate, ep.DSM_MemFree, ep.DSM_MemLock, ep.DSM_MemUnlock = \
                (_ct.cast(f, _ct.c_void_p).value for f in self._funcs)
            return TWRC_SUCCESS
        if (dg, dat, msg) == (DG_CONTROL, DAT_STATUS, MSG_GET):
            TW_STATUS.from_address(addr).ConditionCode = self.cc
            self.cc = 0
            return TWRC_SUCCESS
        if dat == DAT_IDENTITY and msg in (MSG_GETFIRST, MSG_GETNEXT):
            self._iter = 0 if msg == MSG_GETFIRST else self._iter + 1
            if self._iter >= len(self.sources):
                return TWRC_ENDOFLIST
            s = self.sources[self._iter]
            ident = TW_IDENTITY.from_address(addr)
            ident.ProductName, ident.Manufacturer = s.name.encode("latin-1"), s.manufacturer.encode("latin-1")
            ident.ProductFamily = b"Prove"
            ident.SupportedGroups = DG_CONTROL | DG_IMAGE | (DF_DS2 if s.ds2 else 0)
            return TWRC_SUCCESS
        if (dat, msg) == (DAT_IDENTITY, MSG_OPENDS):
            ident = TW_IDENTITY.from_address(addr)
            name = ident.ProductName.decode("latin-1")
            match = next((s for s in self.sources if s.name == name), None)
            if match is None:
                return self._fail(TWCC_NODS)
            ident.Id = 10 + self.sources.index(match)
            ident.SupportedGroups = DG_CONTROL | DG_IMAGE | (DF_DS2 if match.ds2 else 0)
            self.ds = match
            return TWRC_SUCCESS
        if (dat, msg) == (DAT_IDENTITY, MSG_CLOSEDS):
            self.ds = None
            return TWRC_SUCCESS
        if src is None:
            return self._fail(TWCC_SEQERROR)
        if (dat, msg) == (DAT_CALLBACK, MSG_REGISTER_CALLBACK):
            cb = TW_CALLBACK.from_address(addr)
            self.callback = _ct.cast(cb.CallBackProc, _DSM_ENTRY_PROTO)
            return TWRC_SUCCESS
        if dat == DAT_CAPABILITY:
            c = TW_CAPABILITY.from_address(addr)
            if msg == MSG_QUERYSUPPORT:
                if not src.querysupport:
                    return self._fail(TWCC_BADPROTOCOL)
                supported = self._cap_get(src, c.Cap, False) is not None
                c.ConType = TWON_ONEVALUE
                c.hContainer = self._container(TWON_ONEVALUE, TWTY_INT32, struct.pack("<I", 7 if supported else 0))
                return TWRC_SUCCESS
            if msg in (MSG_GET, MSG_GETCURRENT):
                got = self._cap_get(src, c.Cap, msg == MSG_GETCURRENT)
                if got is None:
                    return self._fail(TWCC_CAPUNSUPPORTED)
                c.ConType = got[0]
                c.hContainer = self._container(got[0], got[1], got[2])
                return TWRC_SUCCESS
            if msg == MSG_SET:
                raw = _ct.string_at(self.lock(c.hContainer), 6)
                itemtype, item = struct.unpack("<HI", raw)
                return self._cap_set(src, c.Cap, itemtype, item)
        if dat == DAT_IMAGELAYOUT:
            lay = TW_IMAGELAYOUT.from_address(addr)
            if msg == MSG_GET:
                lay.Frame.Left, lay.Frame.Top = _fix32(src.frame[0]), _fix32(src.frame[1])
                lay.Frame.Right, lay.Frame.Bottom = _fix32(src.frame[2]), _fix32(src.frame[3])
                return TWRC_SUCCESS
            f = lay.Frame
            src.frame = (_fix_value(f.Left), _fix_value(f.Top), _fix_value(f.Right), _fix_value(f.Bottom))
            return TWRC_SUCCESS
        if (dat, msg) == (DAT_USERINTERFACE, MSG_ENABLEDS):
            if src.values.get(CAP_FEEDERENABLED) and src.sheets <= 0:
                return self._fail(TWCC_NOMEDIA)
            self.enabled = True
            if not src.never_ready:
                if self.callback is not None:
                    self.callback(None, None, DG_CONTROL, DAT_NULL, MSG_XFERREADY, None)
                else:
                    self.queue.append(MSG_XFERREADY)
            return TWRC_SUCCESS
        if (dat, msg) == (DAT_USERINTERFACE, MSG_DISABLEDS):
            self.enabled = False
            return TWRC_SUCCESS
        if (dat, msg) == (DAT_EVENT, MSG_PROCESSEVENT):
            ev = TW_EVENT.from_address(addr)
            if self.queue:
                ev.TWMessage = self.queue.pop(0)
                return TWRC_DSEVENT
            ev.TWMessage = MSG_NULL
            return TWRC_NOTDSEVENT
        if (dat, msg) == (DAT_IMAGEINFO, MSG_GET):
            info = TW_IMAGEINFO.from_address(addr)
            info.XResolution, info.YResolution = _fix32(src.values[ICAP_XRESOLUTION]), \
                _fix32(src.values[ICAP_YRESOLUTION])
            return TWRC_SUCCESS
        if (dat, msg) == (DAT_IMAGENATIVEXFER, MSG_GET):
            if src.fail_cc is not None:
                return self._fail(src.fail_cc)
            data = self._dib(src)
            handle = self.alloc(len(data))
            _ct.memmove(self.lock(handle), data, len(data))
            _ct.c_void_p.from_address(addr).value = handle
            src.transferred += 1
            if src.values.get(CAP_FEEDERENABLED):
                src.sheets -= 1
            return TWRC_XFERDONE
        if (dat, msg) == (DAT_PENDINGXFERS, MSG_ENDXFER):
            pend = TW_PENDINGXFERS.from_address(addr)
            if src.values.get(CAP_FEEDERENABLED):
                limit = src.values.get(CAP_XFERCOUNT, -1)
                left = src.sheets if limit in (-1, 0) else min(src.sheets, limit - src.transferred)
                pend.Count = max(left, 0)
            else:
                pend.Count = 0
            return TWRC_SUCCESS
        if (dat, msg) == (DAT_PENDINGXFERS, MSG_RESET):
            TW_PENDINGXFERS.from_address(addr).Count = 0
            return TWRC_SUCCESS
        return self._fail(TWCC_BADPROTOCOL)


def _selftest(verbosity: int = 1) -> int:
    import unittest

    def engine_with(*devices: FakeWiaDevice, **kw: Any) -> Engine:
        manager = fake_manager(*devices)
        return Engine(wia_manager_factory=lambda: manager, **kw)

    class WiaTests(unittest.TestCase):
        def test_discovery_and_identity(self) -> None:
            mgr = fake_manager(FakeWiaDevice(name="Primo"), FakeWiaDevice(name="Secondo"))
            mgr.DeviceInfos._items.append(_FakeDeviceInfo("{CAM}", None, dev_type=2, name="Fotocamera"))
            eng = Engine(wia_manager_factory=lambda: mgr)
            devs = eng.discover()
            self.assertEqual([d.label for d in devs], ["Primo", "Secondo"])      # la fotocamera è esclusa
            self.assertEqual(devs[0].identity.usb_id, "1234:5678")
            self.assertEqual(devs[1].match.family, "wia")
            self.assertTrue(devs[0].supported)
            self.assertEqual(parse_pnp_usb_id(""), (0, 0))

        def test_capabilities(self) -> None:
            dev = FakeWiaDevice(handling=FLATBED | FEEDER | DUPLEX, sheets=2, datatypes=(3,))
            with engine_with(dev) as eng, eng.open(eng.discover()[0]) as s:
                caps = s.capabilities
                self.assertEqual([x.id for x in caps.sources], ["flatbed", "adf", "adf_duplex"])
                self.assertEqual(caps.sources[0].color_modes, (ColorMode.COLOR, ColorMode.GRAY, ColorMode.BW))
                self.assertEqual(caps.sources[0].resolution_list(), (75, 150, 300, 600))
                self.assertAlmostEqual(caps.sources[0].max_width_mm, 215.9, places=1)
                self.assertEqual(caps.model, "Scanner di prova")

        def test_flatbed_color_and_property_order(self) -> None:
            dev = FakeWiaDevice()
            with engine_with(dev) as eng, eng.open(eng.discover()[0]) as s:
                st = ScanSettings(resolution=300, area=Area(10, 20, 50.8, 25.4))
                pages = s.scan(st).pages
            self.assertEqual(len(pages), 1)
            self.assertEqual(pages[0].pixels.shape, (300, 600, 3))
            self.assertEqual(pages[0].format.xres, 300)
            order = [pid for pid, _ in dev.item.writes]
            self.assertLess(order.index(IPA_FORMAT), order.index(IPA_DATATYPE))
            self.assertLess(order.index(IPS_XRES), order.index(IPS_XPOS))
            self.assertLess(order.index(IPS_XRES), order.index(IPS_XEXTENT))
            self.assertEqual(dev.item.value(IPS_XPOS), 118)                       # 10 mm a 300 dpi
            self.assertEqual(dev.root.value(DPS_DOCUMENT_HANDLING_SELECT), FLATBED)

        def test_gray_and_bw_derived(self) -> None:
            dev = FakeWiaDevice(datatypes=(3,))
            with engine_with(dev) as eng, eng.open(eng.discover()[0]) as s:
                gray = s.scan(ScanSettings(resolution=150, color_mode=ColorMode.GRAY,
                                           area=Area(0, 0, 25.4, 25.4))).pages[0]
                bw = s.scan(ScanSettings(resolution=150, color_mode=ColorMode.BW, area=Area(0, 0, 25.4, 25.4))).pages[0]
            self.assertEqual(gray.pixels.shape, (150, 150, 1))
            self.assertEqual(gray.format.color_mode, ColorMode.GRAY)
            self.assertEqual(set(np.unique(bw.pixels)) <= {0, 1}, True)
            self.assertEqual(bw.format.bit_depth, 1)
            self.assertEqual(bw.to_pil().mode, "1")

        def test_feeder_batch_and_limits(self) -> None:
            dev = FakeWiaDevice(handling=FLATBED | FEEDER, sheets=3)
            seen: list = []
            with engine_with(dev, status_callback=seen.append) as eng, eng.open(eng.discover()[0]) as s:
                pages = list(s.iter_pages(ScanSettings(source="adf", resolution=75, area=Area(0, 0, 50, 50))))
                self.assertEqual([p.format.page for p in pages], [1, 2, 3])
                self.assertEqual(dev.root.value(DPS_PAGES), 0)
                self.assertIn(PAGE_DONE, [e.code for e in seen])
                dev.sheets_left = 5
                two = s.scan(ScanSettings(source="adf", resolution=75, max_pages=2, area=Area(0, 0, 50, 50)))
                self.assertEqual(len(two), 2)

        def test_duplex_sides(self) -> None:
            dev = FakeWiaDevice(handling=FLATBED | FEEDER | DUPLEX, sheets=4)
            with engine_with(dev) as eng, eng.open(eng.discover()[0]) as s:
                pages = s.scan(ScanSettings(source="adf_duplex", resolution=75, area=Area(0, 0, 30, 30))).pages
            self.assertEqual([p.format.side for p in pages], ["front", "back", "front", "back"])
            self.assertEqual(dev.root.value(DPS_DOCUMENT_HANDLING_SELECT), FEEDER | DUPLEX)

        def test_empty_feeder(self) -> None:
            dev = FakeWiaDevice(handling=FLATBED | FEEDER, sheets=0)
            with engine_with(dev) as eng, eng.open(eng.discover()[0]) as s:
                with self.assertRaises(MediaError) as ctx:
                    s.scan(ScanSettings(source="adf"))
            self.assertEqual(ctx.exception.reason, "no_paper")

        def test_error_mapping(self) -> None:
            cases = [(ERROR_PAPER_JAM, MediaError), (ERROR_BUSY, DeviceBusy), (ERROR_OFFLINE, DeviceDisconnected),
                     (ERROR_COVER_OPEN, MediaError), (ERROR_GENERAL, ProtocolError)]
            for code, cls in cases:
                dev = FakeWiaDevice(fail_code=code)
                with engine_with(dev) as eng, eng.open(eng.discover()[0]) as s:
                    with self.assertRaises(cls):
                        s.scan(ScanSettings(resolution=75))
            self.assertEqual(hresult_of(FakeComError(ERROR_PAPER_JAM)), ERROR_PAPER_JAM)

        def test_cancel_and_settings_errors(self) -> None:
            with engine_with(FakeWiaDevice()) as eng, eng.open(eng.discover()[0]) as s:
                tok = CancelToken()
                tok.cancel()
                with self.assertRaises(Cancelled):
                    s.scan(ScanSettings(), cancel=tok)
                with self.assertRaises(InvalidSettings):
                    s.plan(ScanSettings(source="adf"))
                with self.assertRaises(InvalidSettings):
                    s.plan(ScanSettings(area=Area(500, 0)))
                with self.assertRaises(InvalidSettings):
                    s.plan(ScanSettings(options={"sconosciuta": 1}))
                self.assertEqual(s.plan(ScanSettings(resolution=280)).xres, 300)

        def test_com_collection_access(self) -> None:
            class PropertyGetOnly:          # come comtypes senza informazioni di tipo: Item[i] sì, Item(i) no
                def __init__(self, items: list) -> None:
                    self._items = items

                def __getitem__(self, i: int) -> Any:
                    return self._items[i - 1]

                def __call__(self, i: int) -> Any:
                    raise FakeComError(0x80020003)      # DISP_E_MEMBERNOTFOUND

            class Coll:
                def __init__(self, items: list) -> None:
                    self.Count = len(items)
                    self.Item = PropertyGetOnly(items)

            class EnumOnly:                 # solo enumerazione COM
                @property
                def Count(self) -> int:
                    raise FakeComError(0x80020003)

                def __iter__(self) -> Iterator:
                    return iter(["x", "y"])
            self.assertEqual(_com_list(Coll(["a", "b"])), ["a", "b"])
            self.assertEqual(_com_list(EnumOnly()), ["x", "y"])
            self.assertEqual(_com_list(_FakeColl([1, 2, 3])), [1, 2, 3])

        def test_rejected_properties(self) -> None:
            dev = FakeWiaDevice()
            dev.reject(IPS_CUR_INTENT)                  # facoltativa: si continua con un avviso
            with engine_with(dev) as eng, eng.open(eng.discover()[0]) as s:
                with self.assertLogs("scanengine_lite", level="WARNING"):
                    pages = s.scan(ScanSettings(resolution=75, area=Area(0, 0, 20, 20))).pages
                self.assertEqual(len(pages), 1)
            dev = FakeWiaDevice()
            dev.reject(IPS_XRES)                        # essenziale: errore chiaro
            with engine_with(dev) as eng, eng.open(eng.discover()[0]) as s:
                with self.assertRaises(InvalidSettings):
                    s.scan(ScanSettings(resolution=75))

        def test_wrong_thread(self) -> None:
            with engine_with(FakeWiaDevice()) as eng, eng.open(eng.discover()[0]) as s:
                errors: list = []

                def worker() -> None:
                    try:
                        s.scan(ScanSettings(resolution=75))
                    except Exception as exc:
                        errors.append(exc)
                t = threading.Thread(target=worker)
                t.start()
                t.join()
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(errors[0], UnsupportedOperation)

        def test_open_by_text_and_missing(self) -> None:
            with engine_with(FakeWiaDevice(name="Piano A4")) as eng:
                with eng.open("piano a4") as s:
                    self.assertEqual(s.family, "wia")
                with self.assertRaises(UnsupportedDevice):
                    eng.open("inesistente")

        def test_wia_unavailable_is_reported(self) -> None:
            def broken() -> Any:
                raise OSError("nessun servizio")
            eng = Engine(wia_manager_factory=broken)
            with self.assertLogs("scanengine_lite", level="WARNING"):
                self.assertEqual(eng.discover(), [])
            self.assertTrue(eng.problems)

    class FileAndWriterTests(unittest.TestCase):
        def setUp(self) -> None:
            self._tmp = tempfile.TemporaryDirectory()
            self.dir = Path(self._tmp.name)

        def tearDown(self) -> None:
            self._tmp.cleanup()

        def _images(self) -> Path:
            from PIL import Image
            folder = self.dir / "lotto"
            folder.mkdir()
            Image.fromarray(np.full((60, 80, 3), 200, np.uint8)).save(folder / "a.png", dpi=(200, 200))
            Image.fromarray(np.full((40, 50), 30, np.uint8)).save(folder / "b.jpg", dpi=(100, 100))
            frames = [Image.fromarray(np.full((30, 20), v, np.uint8)) for v in (10, 250)]
            frames[0].save(folder / "c.tif", save_all=True, append_images=frames[1:], dpi=(300, 300))
            (folder / "note.txt").write_text("non è un'immagine")
            return folder

        def test_folder_as_feeder(self) -> None:
            folder = self._images()
            with Engine(wia=False, file_sources=[folder]) as eng:
                devs = eng.discover()
                self.assertEqual(devs[0].match.family, "file")
                with eng.open(devs[0]) as s:
                    self.assertEqual(s.capabilities.sources[0].kind, SourceKind.ADF)
                    pages = s.scan(ScanSettings(color_mode=ColorMode.GRAY)).pages
            self.assertEqual(len(pages), 4)                                     # a, b, c (2 pagine)
            self.assertEqual([p.format.xres for p in pages], [200, 100, 300, 300])
            self.assertEqual(pages[0].pixels.shape[2], 1)

        def test_area_crop_and_color(self) -> None:
            from PIL import Image
            path = self.dir / "uno.png"
            Image.fromarray(np.zeros((100, 100), np.uint8)).save(path, dpi=(254, 254))
            with Engine(wia=False, file_sources=[path]) as eng, eng.open(str(path)) as s:
                page = s.scan(ScanSettings(area=Area(1, 2, 3, 4), color_mode=ColorMode.COLOR)).pages[0]
            self.assertEqual(page.pixels.shape, (40, 30, 3))

        def test_writers_roundtrip(self) -> None:
            from PIL import Image
            dev = FakeWiaDevice(handling=FLATBED | FEEDER, sheets=3)
            with engine_with(dev) as eng, eng.open(eng.discover()[0]) as s:
                st = ScanSettings(source="adf", resolution=150, area=Area(0, 0, 40, 30))
                tif = s.scan_to_file(self.dir / "lotto.tif", st)
                dev.sheets_left = 3
                pdf = s.scan_to_file(self.dir / "lotto.pdf", st.with_(color_mode=ColorMode.BW))
                dev.sheets_left = 2
                pngs = s.scan_to_file(self.dir / "pagina.png", st.with_(color_mode=ColorMode.GRAY))
                dev.sheets_left = 1
                jpgs = s.scan_to_file(self.dir / "foto.jpg", st, quality=80)
                dev.sheets_left = 1
                pdfj = s.scan_to_file(self.dir / "piccolo.pdf", st.with_(max_pages=1), jpeg_quality=70)
            with Image.open(tif[0]) as im:
                self.assertEqual(im.n_frames, 3)
                self.assertEqual(im.size, (236, 177))
                self.assertEqual(round(float(im.info["dpi"][0])), 150)
            self.assertEqual([p.name for p in pngs], ["pagina.png", "pagina_002.png"])
            with Image.open(pngs[1]) as im:
                self.assertEqual(im.mode, "L")
                self.assertEqual(round(im.info["dpi"][0]), 150)
            with Image.open(jpgs[0]) as im:
                self.assertEqual(im.size, (236, 177))
            for pdf_path, pages in ((pdf[0], 3), (pdfj[0], 1)):
                data = pdf_path.read_bytes()
                self.assertTrue(data.startswith(b"%PDF-1.4"))
                self.assertEqual(data.count(b"/Type /Page "), pages)
                xref = int(data.rsplit(b"startxref\n", 1)[1].split(b"\n")[0])
                self.assertEqual(data[xref:xref + 4], b"xref")
                rows = data[xref:].split(b"\n")[3:3 + 2 + 3 * pages]
                for num, row in enumerate(rows, 1):
                    off = int(row[:10])
                    self.assertEqual(data[off:off + len(b"%d 0 obj" % num)], b"%d 0 obj" % num)
            self.assertIn(b"/DCTDecode", pdfj[0].read_bytes())

        def test_iter_pages_accepts_foreign_events(self) -> None:
            class PageStart:  # stesso nome degli eventi del pacchetto completo
                def __init__(self, fmt: FrameFormat) -> None:
                    self.format = fmt

            class ImageBlock:
                def __init__(self, lines: np.ndarray) -> None:
                    self.lines = lines

            class PageEnd:
                complete = True
            fmt = FrameFormat(4, 2, 1, 8, 100, 100, ColorMode.GRAY)
            pages = list(iter_pages([PageStart(fmt), ImageBlock(np.zeros((2, 4, 1), np.uint8)), PageEnd()]))
            self.assertEqual(pages[0].pixels.shape, (2, 4, 1))

        def test_public_names(self) -> None:
            for name in ("Engine", "Scanner", "ScanSettings", "ColorMode", "SourceKind", "Area", "CancelToken",
                         "Page", "PageStart", "ImageBlock", "PageEnd", "StatusEvent", "ScanEngineError",
                         "MediaError", "InvalidSettings", "iter_pages", "writer_for"):
                self.assertIn(name, globals())


    class TwainTests(unittest.TestCase):
        def engine(self, *sources: FakeTwainSource, dsm2: bool = True, **kw: Any) -> tuple:
            dsm = FakeTwainDsm(list(sources), dsm2=dsm2)
            return Engine(twain_platform_factory=lambda: dsm, **kw), dsm

        def test_fix32_and_containers(self) -> None:
            for v in (0.0, 0.5, 1.0, 8.5, 300.0, 1200.0):
                self.assertAlmostEqual(fix32_to_float(float_to_fix32(v)), v, places=4)
            enum = struct.pack("<HIII", TWTY_UINT16, 3, 1, 0) + struct.pack("<3H", 0, 1, 2)
            self.assertEqual(parse_twain_container(TWON_ENUMERATION, enum), ("enum", [0, 1, 2], 1, 0))
            rng = struct.pack("<H5I", TWTY_FIX32, *(float_to_fix32(v) for v in (50, 1200, 1, 300, 300)))
            self.assertEqual(parse_twain_container(TWON_RANGE, rng)[:4], ("range", 50.0, 1200.0, 1.0))
            one = struct.pack("<HI", TWTY_BOOL, 1)
            self.assertEqual(parse_twain_container(TWON_ONEVALUE, one), ("one", 1))
            self.assertEqual(_ct.sizeof(TW_IDENTITY), 156)
            self.assertEqual(_ct.sizeof(TW_ONEVALUE), 6)
            self.assertEqual(_ct.sizeof(TW_CAPABILITY), 4 + _ct.sizeof(_ct.c_void_p))

        def test_decode_dib(self) -> None:
            from PIL import Image
            for mode, arr in (("1", np.eye(9, 13, dtype=bool)), ("L", np.arange(117, dtype=np.uint8).reshape(9, 13)),
                              ("RGB", np.dstack([np.full((9, 13), v, np.uint8) for v in (10, 20, 30)]))):
                buf = io.BytesIO()
                Image.fromarray(arr).save(buf, "BMP")
                out = decode_dib(buf.getvalue()[14:])
                self.assertEqual(out.shape[:2], (9, 13), mode)
            self.assertEqual(tuple(out[0, 0]), (10, 20, 30))

        def test_discovery_and_capabilities(self) -> None:
            eng, _ = self.engine(FakeTwainSource("Piano TWAIN"), FakeTwainSource("Documenti TWAIN", feeder=True,
                                                                                  duplex=True, sheets=2,
                                                                                  resolution_range=(50, 600, 1)))
            devs = eng.discover()
            self.assertEqual([d.label for d in devs], ["Piano TWAIN (TWAIN)", "Documenti TWAIN (TWAIN)"])
            self.assertEqual(devs[0].match.family, "twain")
            with eng.open(devs[0]) as s:
                caps = s.capabilities
                self.assertEqual([x.id for x in caps.sources], ["flatbed"])
                self.assertEqual(caps.sources[0].resolution_list(), (100, 150, 200, 300, 600))
                self.assertAlmostEqual(caps.sources[0].max_width_mm, 215.9, places=1)
                self.assertEqual(caps.sources[0].color_modes, (ColorMode.COLOR, ColorMode.GRAY, ColorMode.BW))
            with eng.open(devs[1]) as s:
                caps = s.capabilities
                self.assertEqual([x.id for x in caps.sources], ["flatbed", "adf", "adf_duplex"])
                self.assertIsInstance(caps.sources[0].resolutions, ResolutionRange)
            eng.close()

        def test_flatbed_settings_and_page(self) -> None:
            src = FakeTwainSource()
            eng, dsm = self.engine(src)
            with eng.open(eng.discover()[0]) as s:
                page = s.scan(ScanSettings(resolution=150, color_mode=ColorMode.GRAY,
                                           area=Area(25.4, 50.8, 50.8, 25.4))).pages[0]
            self.assertEqual(page.pixels.shape, (150, 300, 1))
            self.assertEqual((page.format.xres, page.format.color_mode), (150, ColorMode.GRAY))
            self.assertIn((ICAP_PIXELTYPE, TWPT_GRAY), src.sets)
            self.assertIn((ICAP_XRESOLUTION, 150.0), src.sets)
            self.assertEqual(tuple(round(v, 3) for v in src.frame), (1.0, 2.0, 3.0, 3.0))
            self.assertIn((DG_CONTROL, DAT_USERINTERFACE, MSG_DISABLEDS), dsm.log)
            self.assertIn((DG_CONTROL, DAT_IDENTITY, MSG_CLOSEDS), dsm.log)
            self.assertIn((DG_CONTROL, DAT_PARENT, MSG_CLOSEDSM), dsm.log)

        def test_feeder_batch_both_paths(self) -> None:
            for dsm2, ds2 in ((True, True), (False, False)):          # richiamo TWAIN 2, ciclo dei messaggi TWAIN 1
                src = FakeTwainSource(feeder=True, sheets=3, ds2=ds2, querysupport=dsm2)
                eng, dsm = self.engine(src, dsm2=dsm2)
                with eng.open(eng.discover()[0]) as s:
                    pages = list(s.iter_pages(ScanSettings(source="adf", resolution=100, area=Area(0, 0, 30, 30))))
                self.assertEqual([p.format.page for p in pages], [1, 2, 3], (dsm2, ds2))
                self.assertEqual(src.values[CAP_FEEDERENABLED], 1)
                self.assertEqual(dsm.mem, {}, "contenitori e immagini liberati")

        def test_limits_and_duplex(self) -> None:
            src = FakeTwainSource(feeder=True, duplex=True, sheets=6)
            eng, _ = self.engine(src)
            with eng.open(eng.discover()[0]) as s:
                pages = s.scan(ScanSettings(source="adf_duplex", resolution=100, max_pages=4,
                                            area=Area(0, 0, 20, 20))).pages
            self.assertEqual([p.format.side for p in pages], ["front", "back", "front", "back"])
            self.assertEqual(src.values[CAP_DUPLEXENABLED], 1)
            self.assertEqual(src.values[CAP_XFERCOUNT], 4)

        def test_errors(self) -> None:
            eng, _ = self.engine(FakeTwainSource(feeder=True, sheets=0))
            with eng.open(eng.discover()[0]) as s:
                with self.assertRaises(MediaError) as ctx:
                    s.scan(ScanSettings(source="adf"))
                self.assertEqual(ctx.exception.reason, "no_paper")
            src = FakeTwainSource(fail_cc=TWCC_PAPERJAM)
            eng, dsm = self.engine(src)
            with eng.open(eng.discover()[0]) as s:
                with self.assertRaises(MediaError) as ctx:
                    s.scan(ScanSettings(resolution=100))
                self.assertEqual(ctx.exception.reason, "jam")
            self.assertIn((DG_CONTROL, DAT_PENDINGXFERS, MSG_RESET), dsm.log)
            self.assertEqual(_twain_error(TWRC_FAILURE, TWCC_CHECKDEVICEONLINE, "x").__class__, DeviceDisconnected)
            self.assertEqual(_twain_error(TWRC_BUSY, None, "x").__class__, DeviceBusy)

        def test_cancel_timeout_and_rejections(self) -> None:
            eng, dsm = self.engine(FakeTwainSource(never_ready=True))
            with eng.open(eng.discover()[0]) as s:
                with self.assertRaises(DeviceTimeout):
                    s.scan(ScanSettings(resolution=100, options={"twain_timeout": 0.05}))
                tok = CancelToken()
                tok.cancel()
                with self.assertRaises(Cancelled):
                    s.scan(ScanSettings(resolution=100), cancel=tok)
            self.assertEqual(dsm.log.count((DG_CONTROL, DAT_USERINTERFACE, MSG_DISABLEDS)), 2)
            eng, _ = self.engine(FakeTwainSource(reject={CAP_INDICATORS, ICAP_YRESOLUTION}))
            with eng.open(eng.discover()[0]) as s:
                with self.assertRaises(InvalidSettings):
                    s.scan(ScanSettings(resolution=100))
            eng, _ = self.engine(FakeTwainSource(reject={CAP_INDICATORS}))
            with eng.open(eng.discover()[0]) as s:
                with self.assertLogs("scanengine_lite", level="WARNING"):
                    self.assertEqual(len(s.scan(ScanSettings(resolution=100, area=Area(0, 0, 10, 10)))), 1)

        def test_wrong_thread_and_missing_source(self) -> None:
            eng, _ = self.engine(FakeTwainSource())
            with eng.open(eng.discover()[0]) as s:
                errors: list = []
                t = threading.Thread(target=lambda: errors.append(
                    self._catch(lambda: s.scan(ScanSettings(resolution=100)))))
                t.start()
                t.join()
            self.assertIsInstance(errors[0], UnsupportedOperation)
            info = DeviceInfo(DeviceAddress(TransportKind.TWAIN, "Non esiste", backend="twain"), DeviceIdentity(),
                              CatalogMatch("twain", "Non esiste"))
            with self.assertRaises(UnsupportedDevice):
                eng.open(info)

        @staticmethod
        def _catch(fn: Callable[[], Any]) -> Any:
            try:
                fn()
            except Exception as exc:
                return exc
            return None

        def test_both_channels_together(self) -> None:
            dsm = FakeTwainDsm([FakeTwainSource("Stesso scanner")])
            mgr = fake_manager(FakeWiaDevice(name="Stesso scanner"))
            eng = Engine(wia_manager_factory=lambda: mgr, twain_platform_factory=lambda: dsm)
            self.assertEqual([d.match.family for d in eng.discover()], ["wia", "twain"])

    loader = unittest.TestLoader()
    suite = unittest.TestSuite([loader.loadTestsFromTestCase(WiaTests),
                                loader.loadTestsFromTestCase(TwainTests),
                                loader.loadTestsFromTestCase(FileAndWriterTests)])
    result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
    return 0 if result.wasSuccessful() else 1


__all__ = [
    "__version__", "Engine", "Scanner", "ScanSettings", "ScanPlan", "ScanResult", "Area", "ColorMode", "SourceKind",
    "TransportKind", "Capabilities", "SourceCapabilities", "ResolutionRange", "DeviceInfo", "DeviceAddress",
    "DeviceIdentity", "CatalogMatch", "FrameFormat", "Page", "PageStart", "ImageBlock", "EncodedData", "PageEnd",
    "StatusEvent", "ScanEvent", "CancelToken", "iter_pages", "writer_for", "ImageWriter", "TiffWriter", "PdfWriter",
    "PngWriter", "JpegWriter", "ScanEngineError", "TransportError", "DeviceTimeout", "DeviceDisconnected",
    "DeviceAccessDenied", "ProtocolError", "DeviceBusy", "MediaError", "NoMoreMedia", "UnsupportedDevice",
    "UnsupportedOperation", "InvalidSettings", "VendorComponentMissing", "Cancelled", "SCANNING", "PAGE_DONE",
    "FakeWiaDevice", "FakeDeviceManager", "fake_manager", "FakeTwainDsm", "FakeTwainSource", "decode_dib",
    "fix32_to_float", "float_to_fix32", "parse_twain_container", "main",
]

if __name__ == "__main__":
    sys.exit(main())
