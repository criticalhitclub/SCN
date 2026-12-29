#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 gli autori di scanengine
"""scandrivers_pubblici: driver per scanner scritti solo da fonti pubbliche, in un solo file Python.

CHE COSA FA
===========
Aggiunge a un programma di scansione gli scanner che parlano un protocollo pubblico, senza driver
del produttore e su qualunque sistema:

* **eSCL / AirScan in rete** (famiglia ``escl``): la gran parte dei multifunzione recenti. Ricerca
  automatica in rete locale (mDNS), piano, alimentatore, fronte/retro, colore, grigio, bianco e nero,
  area e risoluzione, annullamento.
* **eSCL via USB** (``escl_usb``): lo stesso protocollo sul cavo (IPP-over-USB). Serve ``pyusb``.
* **WSD-Scan** (``wsd``): il servizio di scansione dei "Web Services on Devices", senza passare da WIA.
* **IPP Scan** (``ipp_scan``): lo standard del Printer Working Group. Sperimentale: pochi apparecchi lo hanno.
* **macOS** (``ica``): gli scanner che vede il sistema, attraverso ImageCaptureCore. Serve ``pyobjc``.

In più:

* un **registro dei driver con provenienza obbligatoria**: un driver entra solo se dichiara da quale
  fonte pubblica viene (``python scandrivers_pubblici.py provenance`` stampa l'elenco);
* **scanner finti** per le prove (eSCL, WSD, IPP Scan, mDNS, USB), riusabili nei test del programma;
* un **lettore di catture USB** (pcap e pcapng) per studiare un proprio scanner guardandolo lavorare;
* **elaborazione delle pagine**: scarto delle pagine vuote, raddrizzamento, ritaglio del bordo;
* salvataggio in TIFF e PDF (più pagine), PNG e JPEG.

Gli oggetti hanno gli stessi nomi e la stessa forma di ``scanengine_lite`` (``Engine``, ``Scanner``,
``ScanSettings``, ``Page``, gli errori): i due file si usano insieme con ``CombinedEngine``.

Dipendenze: Python 3.10 o successivo, ``numpy``, ``Pillow``. Facoltative: ``pyusb`` con libusb (eSCL
via USB), ``pyobjc-framework-ImageCaptureCore`` (macOS). Per la rete basta la libreria standard.

DA DOVE VIENE OGNI COSA (e che cosa NON c'è)
============================================
Tutto il codice è scritto da zero a partire da documenti pubblici, elencati driver per driver in
fondo a questa pagina e nel registro. In questo file **non c'è niente** che venga dall'analisi di
programmi di terzi: nessuna tabella di modelli, nessuna sequenza di comandi, nessun valore ricavato
da programmi o librerie altrui. È la condizione che lo rende pubblicabile, e il registro la fa
rispettare anche a chi aggiunge driver (passo 6).

Due avvertenze sulle fonti:

* **eSCL**. Il documento ufficiale è la "Mopria Alliance eSCL Scan Technical Specification". Si
  scarica da https://mopria.org/spec-download accettando una licenza gratuita, che autorizza a
  realizzare e distribuire prodotti che la implementano, non dà diritti di brevetto e vieta di usare
  il nome e il logo "Mopria" (si può solo dichiarare, con il nome completo del documento, di averlo
  implementato). Il driver qui dentro è scritto dalla conoscenza pubblica del protocollo, non da quel
  documento. Chi distribuisce un programma che contiene questo file fa bene ad accettare quella
  licenza a proprio nome: è gratuita e mette il prodotto fra quelli espressamente autorizzati.
  Non scrivere mai "certificato Mopria" né usare il logo.
* **IPP-over-USB**. La specifica è fra i documenti di classe di USB-IF, distribuita insieme a un
  "Adopters Agreement" che riguarda i brevetti dei partecipanti: va letto da chi distribuisce.

Nessuno di questi documenti è stato copiato qui: ci sono solo nomi di elementi e di operazioni, che
servono a parlare con gli apparecchi.

STATO DELLE PROVE
=================
Tutto è provato contro gli scanner finti di questo file (``selftest``: 23 prove). **Niente è stato
provato su un apparecchio vero.** In particolare:

* ``escl``, ``escl_usb``, ``wsd``: da verificare sul campo (passo 8). I punti più probabili da
  ritoccare sono l'ordine degli elementi nei documenti XML spediti allo scanner e i codici di
  risposta di modelli particolari.
* ``ipp_scan``: sperimentale.
* ``ica``: **non provato**, nemmeno in simulazione fedele: scritto dalla documentazione Apple e
  provato solo con oggetti finti che ne imitano la forma. Va verificato su un Mac prima dell'uso.

RIGA DI COMANDO
===============
::

    python scandrivers_pubblici.py                    controllo dell'ambiente ed elenco degli scanner
    python scandrivers_pubblici.py list               elenco numerato degli scanner trovati
    python scandrivers_pubblici.py info 1             capacità dello scanner 1
    python scandrivers_pubblici.py scan 1 -o pagina.pdf -r 300 -m gray
    python scandrivers_pubblici.py scan 1 -o lotto.tif -s adf --pages 10 --drop-blank --deskew
    python scandrivers_pubblici.py --escl http://192.168.1.50/eSCL scan 1 -o prova.png
    python scandrivers_pubblici.py selftest           prove interne, senza scanner
    python scandrivers_pubblici.py provenance         da dove viene ogni driver
    python scandrivers_pubblici.py usbcap cattura.pcapng --summary

Le opzioni generali vanno prima del comando: ``-v`` (registro dettagliato), ``--escl URL``,
``--wsd URL``, ``--ipp URI`` (scanner indicati per indirizzo), ``--no-search`` (niente ricerca in
rete), ``--timeout SECONDI``.

USO DA PYTHON
=============
::

    import scandrivers_pubblici as sp

    with sp.Engine() as engine:
        device = engine.discover()[0]
        with engine.open(device) as scanner:
            settings = sp.ScanSettings(resolution=300, color_mode=sp.ColorMode.GRAY)
            for page in scanner.iter_pages(settings):
                page.to_pil().save(f"pagina_{page.format.page}.png")

GUIDA PER L'INTEGRAZIONE (per chi integra, anche un assistente di programmazione)
=================================================================================
I passi vanno seguiti in ordine. Chi ha già integrato ``scanengine_lite`` ritrova gli stessi oggetti.

Passo 1: copiare il file e le dipendenze
----------------------------------------
* Copiare ``scandrivers_pubblici.py`` nel progetto: ``import scandrivers_pubblici as sp``.
* Dipendenze: ``numpy`` e ``Pillow`` (le stesse di ``scanengine_lite``). Solo se servono: ``pyusb``
  (e libusb) per l'eSCL via USB, ``pyobjc-framework-ImageCaptureCore`` su macOS.
* Controllo: ``python scandrivers_pubblici.py selftest`` deve finire con ``OK``. Non serve uno scanner.
  Le prove aprono solo porte su 127.0.0.1.

Passo 2: usarlo insieme a scanengine_lite
-----------------------------------------
``CombinedEngine`` mette più motori dietro una sola interfaccia: ``discover`` unisce gli elenchi,
``open`` manda la richiesta al motore che conosce quel dispositivo::

    import scanengine_lite as se
    import scandrivers_pubblici as sp

    engine = sp.CombinedEngine(se.Engine(), sp.Engine())     # da creare nel thread di lavoro
    for device in engine.discover():
        print(device.id, device.label, device.match.family)  # wia, twain, file, escl, wsd, ...
    with engine.open(device) as scanner:
        for page in scanner.iter_pages(se.ScanSettings(resolution=300)):
            ...

Le impostazioni e le pagine dei due moduli sono intercambiabili: ``se.ScanSettings`` va bene per uno
scanner di questo modulo e viceversa, e ``sp.clean_pages`` accetta le pagine di entrambi. Lo stesso
apparecchio può comparire più volte (per esempio con WIA e con ``escl``): si può lasciare scegliere
all'utente oppure preferire una famiglia. Su Windows, per gli apparecchi che WIA vede già, WIA resta
la scelta più collaudata; ``escl`` e ``wsd`` servono quando il driver di Windows manca o funziona male,
e su Linux e macOS.

Passo 3: gli oggetti
--------------------
``Engine(families=None, escl_urls=(), wsd_urls=(), ipp_scan_uris=(), mdns=True, ws_discovery=True, discovery_timeout=2.0, status_callback=None)``
    Trova gli scanner (``discover``) e li apre (``open``). ``engine.problems`` contiene gli avvisi
    dell'ultima ricerca. ``engine.open_url(indirizzo, family)`` apre uno scanner di rete senza ricerca.
``DeviceInfo``
    ``.id`` (stabile: si può salvare nelle preferenze e passare a ``open`` in un altro avvio, senza
    rifare la ricerca), ``.label``, ``.match.family``, ``.address.path`` (indirizzo o chiave USB).
``Scanner``
    ``.capabilities`` (sorgenti ``flatbed``, ``adf``, ``adf_duplex`` con formato massimo, risoluzioni,
    modi), ``iter_pages()``, ``scan()``, ``scan_to_file()``, ``close()``. Si usa con ``with``.
``ScanSettings``
    ``source``, ``resolution``, ``color_mode``, ``bit_depth``, ``area`` (millimetri), ``max_pages``,
    ``options``. I valori vengono adattati a quelli ammessi; quelli impossibili danno
    ``InvalidSettings``. Opzioni: ``escl_format`` (per esempio ``"image/png"``), ``escl_intent``,
    ``escl_timeout``; ``wsd_format``, ``wsd_timeout``; ``ipp_format``, ``ipp_timeout``; ``ica_timeout``.
``Page``
    ``.pixels`` (matrice ``numpy`` righe × colonne × canali; bianco e nero 0/1 con 1 = bianco),
    ``.format`` (dimensioni, dpi, modo, numero di pagina, lato ``front``/``back``), ``.to_pil()``.
    Il bianco e nero è sempre disponibile: se lo scanner non lo dà in un formato esatto, la soglia
    si fa qui a partire dal grigio. I 16 bit ci sono solo in grigio.

Passo 4: thread, avanzamento, annullamento
------------------------------------------
* La ricerca in rete dura ``discovery_timeout`` secondi: va fatta in un thread di lavoro, non in
  quello dell'interfaccia grafica. Le famiglie di rete girano insieme, ciascuna nel suo thread.
* Gli scanner di rete e USB si possono usare da qualunque thread, uno alla volta (le operazioni su
  uno ``Scanner`` sono serializzate).
* Su macOS (``ica``) ricerca, apertura e scansione vanno fatte nello stesso thread, e i risultati
  arrivano dal ciclo di eventi: in un programma a riga di comando è il thread principale.
* ``CancelToken``: si passa a ``iter_pages``, ``scan`` e ``scan_to_file``; ``cancel()`` da qualunque
  thread. In rete l'annullamento ferma anche il lavoro sullo scanner; via USB vale fra una richiesta
  e l'altra.
* ``Engine(status_callback=f)``: ``f`` riceve ``StatusEvent`` con i codici ``"scanning"`` e ``"page_done"``.
* Su Windows, al primo avvio, il firewall può chiedere di consentire l'accesso alla rete: senza,
  le risposte alla ricerca non arrivano e conviene indicare lo scanner per indirizzo.

Passo 5: errori da mostrare all'utente
--------------------------------------
Gli stessi di ``scanengine_lite``, con i messaggi già in italiano: ``MediaError`` (``.reason``:
``no_paper``, ``jam``, ``cover_open``, ``paper_problem``), ``DeviceBusy``, ``DeviceDisconnected``,
``DeviceTimeout``, ``DeviceAccessDenied``, ``InvalidSettings``, ``UnsupportedOperation`` (per esempio
uno scanner che consegna solo PDF), ``VendorComponentMissing``, ``Cancelled``, ``UnsupportedDevice``.
Tutti derivano da ``ScanEngineError``. Con ``CombinedEngine`` arrivano anche gli errori dell'altro
modulo, che hanno gli stessi nomi ma sono classi diverse: per intercettarli tutti si usa
``except (se.ScanEngineError, sp.ScanEngineError)``.

Passo 6: aggiungere un driver (e la regola che non si aggira)
-------------------------------------------------------------
Un driver è una classe "provider" con ``family``, ``discover(timeout)`` (lista di ``DeviceInfo``) e
``open(info)`` (un oggetto con ``capabilities``, ``family``, ``accepted_options``, ``thread``,
``scan(plan, cancel, status)`` che produce gli eventi, e ``close()``). Si registra così::

    sp.register_driver("mio", "Il mio scanner", MioProvider, [
        sp.Provenance("standard_pubblico", "Titolo del documento", "https://indirizzo/del/documento"),
    ])

Il registro accetta cinque tipi di provenienza: ``standard_pubblico``, ``api_di_sistema``,
``protocollo_pubblico``, ``codice_proprio``, ``osservazione_propria``. Rifiuta, con ``ProvenanceError``,
i driver senza fonte, le fonti senza indirizzo e ogni fonte che nomini decompilazione, disassemblaggio
o librerie dei produttori. Il controllo sta nel codice ma la regola è di chi scrive: **in questo file
entra solo ciò che viene da documenti pubblici o dall'osservazione del proprio apparecchio.** Chi non
può indicare la fonte di un'informazione non deve aggiungerla.

Passo 7: pulizia delle pagine
-----------------------------
::

    for page in sp.clean_pages(scanner.iter_pages(settings), drop_blank=True, straighten=True, crop=True):
        ...

``is_blank``, ``estimate_skew``, ``deskew`` e ``auto_crop`` si possono usare anche da sole sulle matrici
di pixel. Il raddrizzamento corregge inclinazioni fino a 6 gradi; il ritaglio toglie un bordo di colore
uniforme (utile con il piano, dove il foglio è più piccolo dell'area letta).

Passo 8: verifiche sul campo (da fare prima di consegnare agli utenti)
----------------------------------------------------------------------
1. ``python scandrivers_pubblici.py`` deve elencare i multifunzione di rete accesi. Se non compaiono:
   firewall (passo 4) oppure rete che blocca il multicast; provare con ``--escl http://INDIRIZZO/eSCL``.
2. ``python scandrivers_pubblici.py info 1`` e poi ``scan 1 -o prova.pdf``: piano; poi ``-s adf`` e
   ``-s adf_duplex`` con qualche foglio; poi alimentatore vuoto (deve dire "alimentatore vuoto").
3. Se uno scanner rifiuta le impostazioni (``InvalidSettings`` o ``ProtocolError``), rilanciare con
   ``-v``: il registro mostra il documento spedito. Il rimedio più probabile è l'ordine degli elementi
   in ``build_escl_settings`` (eSCL) o in ``build_wsd_ticket`` (WSD): sono funzioni brevi e isolate.
4. Annotare per ogni modello provato: nome, famiglia, sorgenti, esito. Lo stato dei driver nel
   registro va aggiornato solo dopo una prova vera.
5. Per le prove automatiche del programma, senza scanner::

       with sp.FakeEsclScanner(sheets=3) as fake:
           engine = sp.Engine(families=["escl"], mdns=False, escl_urls=[fake.url])
       with sp.FakeWsdScanner(sheets=3) as fake:
           engine = sp.Engine(families=["wsd"], ws_discovery=False, wsd_urls=[fake.service_url])

   ``FakeEsclScanner(sheets=0)`` simula l'alimentatore vuoto, ``jam_after=1`` un inceppamento,
   ``busy=2`` lo scanner che fa aspettare, ``blank_pages=(2,)`` una pagina vuota.

Passo 9: studiare un proprio scanner con le catture USB
-------------------------------------------------------
Per uno scanner che non parla nessuno dei protocolli qui sopra, la strada pulita è osservarlo:
si avvia una cattura (USBPcap con Wireshark su Windows, usbmon su Linux), si fa una scansione con il
programma che si ha il diritto di usare, sul proprio apparecchio, e si legge la cattura::

    python scandrivers_pubblici.py usbcap cattura.pcapng --summary      quale dispositivo è lo scanner
    python scandrivers_pubblici.py usbcap cattura.pcapng --device 5     i suoi trasferimenti, in ordine

Il comando stampa anche l'impronta SHA-256 del file: è la prova da citare in
``Provenance("osservazione_propria", ..., evidence=impronta)``. Vale solo l'osservazione del
funzionamento: niente decompilazione del programma e niente copia dei suoi dati. Prima di distribuire
un driver nato così conviene il parere di un legale; questo file dà lo strumento, non il giudizio.

Passo 10: regole da rispettare
------------------------------
* Licenza MIT: l'avviso di copyright in testa al file va mantenuto.
* Non aggiungere tabelle di modelli, sequenze di comandi o altri dati presi da programmi di terzi.
* Non usare il nome o il logo "Mopria", "AirPrint", "AirScan" come marchi del prodotto; si può dire
  che il programma "parla il protocollo eSCL".
* Le connessioni HTTPS verso gli scanner non verificano il certificato (gli apparecchi usano
  certificati autofirmati): il modulo va usato solo verso apparecchi della rete locale.

RIFERIMENTI PUBBLICI
====================
* mDNS e DNS-SD: RFC 6762, RFC 6763. HTTP: RFC 9110, RFC 9112. Nomi DNS: RFC 1035.
* eSCL: https://mopria.org/spec-download (documento ufficiale, con licenza da accettare);
  descrizioni pubbliche del protocollo, per esempio https://wiki.debian.org/eSCL.
* IPP-over-USB: USB-IF, Printer Class, "IPP Protocol 1.0" (https://www.usb.org/documents).
* WS-Scan: https://learn.microsoft.com/windows-hardware/drivers/image/scan-service--ws-scan--schema
* WS-Discovery (aprile 2005): http://specs.xmlsoap.org/ws/2005/04/discovery/ws-discovery.pdf
* Devices Profile for Web Services (febbraio 2006):
  http://specs.xmlsoap.org/ws/2006/02/devprof/DevicesProfile.pdf
* SOAP 1.2, MTOM e XOP: https://www.w3.org/TR/soap12-mtom/
* IPP Scan: PWG 5100.17-2014; attributi ``input-attributes``: PWG 5100.15-2014; codifica: RFC 8010.
* ImageCaptureCore: https://developer.apple.com/documentation/imagecapturecore
* Formati di cattura: pcap e pcapng (IETF opsawg); intestazioni di USBPcap
  (https://desowin.org/usbpcap/captureformat.html) e di usbmon (documentazione del kernel Linux).
"""
from __future__ import annotations

import argparse
import enum
import hashlib
import http.client
import http.server
import io
import ipaddress
import logging
import os
import re
import select
import socket
import ssl
import struct
import sys
import tempfile
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional, Union
from urllib.parse import urlsplit

try:  # numpy e Pillow sono le stesse dipendenze di scanengine_lite
    import numpy as np
except ImportError:  # pragma: no cover - segnalato da "doctor"
    np = None  # type: ignore[assignment]

__version__ = "1.0.0"
__all__ = [
    "Engine", "CombinedEngine", "Scanner", "ScanSettings", "ColorMode", "SourceKind", "Area", "CancelToken",
    "Page", "DeviceInfo", "Capabilities", "SourceCapabilities", "ResolutionRange", "FrameFormat",
    "PageStart", "ImageBlock", "EncodedData", "PageEnd", "StatusEvent", "ScanResult",
    "ScanEngineError", "TransportError", "DeviceTimeout", "DeviceDisconnected", "DeviceAccessDenied",
    "ProtocolError", "DeviceBusy", "MediaError", "NoMoreMedia", "UnsupportedDevice", "UnsupportedOperation",
    "InvalidSettings", "VendorComponentMissing", "Cancelled", "ProvenanceError",
    "Provenance", "DriverRegistry", "REGISTRY", "register_driver",
    "FakeEsclScanner", "FakeWsdScanner", "FakeIppScanner", "FakeMdnsResponder",
    "read_usb_capture", "format_usb_capture", "UsbTransfer",
    "is_blank", "auto_crop", "estimate_skew", "deskew", "clean_pages", "save_pages", "iter_pages",
    "mdns_browse", "wsd_probe",
]

log = logging.getLogger("scandrivers_pubblici")


# ==========================================================================================
# Errori (stessi nomi e stessa gerarchia di scanengine_lite)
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
    """Il dispositivo esiste ma non si può aprire (permessi, password, driver di sistema che lo tiene)."""


class ProtocolError(ScanEngineError):
    """Risposta inattesa del dispositivo."""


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
    """Operazione non disponibile."""


class InvalidSettings(ScanEngineError):
    """Impostazioni non compatibili con il dispositivo."""


class VendorComponentMissing(ScanEngineError):
    """Manca un componente esterno (numpy, Pillow, pyusb, pyobjc)."""


class Cancelled(ScanEngineError):
    """Operazione annullata dal chiamante."""


class ProvenanceError(ScanEngineError):
    """Un driver è stato proposto al registro senza una provenienza ammessa."""


# ==========================================================================================
# Modello dei dati (stesse forme di scanengine_lite: gli oggetti sono intercambiabili "a papera")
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
    NET = "net"
    USB = "usb"
    SYSTEM = "system"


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
    """Area da acquisire in millimetri, dall'angolo in alto a sinistra. ``None`` = fino al bordo."""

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

    lines: Any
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
    pixels: Any = None
    encoded: Optional[bytes] = None
    complete: bool = True

    def to_array(self):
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
# Immagini: conversioni di base
# ==========================================================================================


def _need_numpy() -> None:
    if np is None:
        raise VendorComponentMissing("manca numpy: installare con 'pip install numpy pillow'")


def _pil():
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover
        raise VendorComponentMissing("manca Pillow: installare con 'pip install pillow'") from exc
    return Image


def gray_from_color(arr):
    """Grigio dal colore con i pesi Rec. 601."""
    if arr.shape[2] == 1:
        return arr
    rgb = arr[:, :, :3].astype(np.float32)
    g = rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114
    return np.clip(np.rint(g), 0, np.iinfo(arr.dtype).max).astype(arr.dtype)[:, :, None]


def threshold(arr, level: Optional[int] = None):
    """Bianco e nero (0/1, 1 = bianco) con una soglia a metà scala se non indicata."""
    g = gray_from_color(arr)
    maxv = np.iinfo(g.dtype).max
    lvl = (maxv + 1) // 2 if level is None else level
    return (g >= lvl).astype(np.uint8)


def _pil_to_array(im):
    """Immagine Pillow → ``(righe, colonne, canali)``. Le immagini a 1 bit diventano grigio 0/255."""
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


def _dib_to_bmp(data: bytes) -> bytes:
    """Antepone l'intestazione di file a una DIB nuda (formato ``dib`` di WS-Scan)."""
    if data[:2] == b"BM" or len(data) < 40:
        return data
    size, = struct.unpack_from("<I", data, 0)
    if size < 12 or size > 124:
        return data
    if size == 12:
        bits, = struct.unpack_from("<H", data, 10)
        colors, entry = (1 << bits if bits <= 8 else 0), 3
        masks = 0
    else:
        bits, compression = struct.unpack_from("<HI", data, 14)
        used, = struct.unpack_from("<I", data, 32)
        colors = used or (1 << bits if bits <= 8 else 0)
        entry = 4
        masks = 12 if (size == 40 and compression in (3, 6)) else 0
    offset = 14 + size + masks + colors * entry
    return b"BM" + struct.pack("<IHHI", 14 + len(data), 0, 0, offset) + data


def decode_image(data: bytes):
    """Decodifica un'immagine (JPEG, PNG, TIFF, BMP, DIB) nella forma ``(righe, colonne, canali)``."""
    _need_numpy()
    Image = _pil()
    if data[:5] == b"%PDF-":
        raise UnsupportedOperation(
            "lo scanner ha risposto con un PDF: questo modulo decodifica solo immagini. Scegliere un altro "
            "formato con le opzioni del driver (per esempio options={'escl_format': 'image/jpeg'}).")
    try:
        with Image.open(io.BytesIO(_dib_to_bmp(data))) as im:
            im.load()
            return np.ascontiguousarray(_pil_to_array(im))
    except UnsupportedOperation:
        raise
    except Exception as exc:
        raise ProtocolError(f"immagine ricevuta non decodificabile ({len(data)} byte): {exc}") from exc


def convert_mode(arr, mode: ColorMode, bit_depth: int = 8):
    """Porta una matrice di pixel al modo e alla profondità chiesti. Bianco e nero: 0/1 (1 = bianco)."""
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
    """Raccoglie gli eventi di una scansione in pagine intere (riconosce gli eventi dal nome della
    classe: funziona anche con quelli di ``scanengine_lite`` e del pacchetto ``scanengine``)."""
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


def _page_events(plan: ScanPlan, arr, page: int, side: str = "front", rows: int = 256,
                 **extra: Any) -> Iterator[ScanEvent]:
    """Eventi di una pagina già decodificata, portata al modo chiesto."""
    arr = convert_mode(arr, plan.color_mode, plan.bit_depth)
    bits = 1 if plan.color_mode is ColorMode.BW else (16 if arr.dtype == np.uint16 else 8)
    fmt = FrameFormat(width=int(arr.shape[1]), height=int(arr.shape[0]), channels=int(arr.shape[2]),
                      bit_depth=bits, xres=plan.xres, yres=plan.yres, color_mode=plan.color_mode,
                      page=page, side=side, source=plan.source.id, extra=extra)
    yield PageStart(fmt)
    for i in range(0, arr.shape[0], rows):
        yield ImageBlock(arr[i:i + rows], i)
    yield PageEnd(int(arr.shape[0]))


def _lossless_needed(plan: ScanPlan) -> bool:
    return plan.color_mode is ColorMode.BW or plan.bit_depth > 8


# ==========================================================================================
# Registro dei driver con provenienza obbligatoria
# ==========================================================================================

PROVENANCE_KINDS = {
    "standard_pubblico": "specifica o standard pubblicato dal suo titolare",
    "api_di_sistema": "interfaccia pubblica e documentata del sistema operativo",
    "protocollo_pubblico": "protocollo noto da documentazione pubblica e da implementazioni libere indipendenti",
    "codice_proprio": "codice scritto da zero, senza protocolli di terzi",
    "osservazione_propria": "protocollo osservato sul proprio apparecchio con il programma usato normalmente",
}
# Fonti che il registro rifiuta sempre: è la regola del passo 9 di scanengine_lite, resa esecutiva.
_FORBIDDEN_WORDS = ("decompil", "disassembl", "ghidra", "ida pro", "reverse engineering di un programma",
                    "vuescan", "dll del produttore", "libreria del produttore")


@dataclass(frozen=True)
class Provenance:
    """Da dove viene ciò che un driver sa dello scanner.

    ``kind`` è una delle chiavi di :data:`PROVENANCE_KINDS`; ``title`` il nome del documento;
    ``url`` dove si trova (obbligatorio, tranne che per ``codice_proprio`` e ``osservazione_propria``);
    ``note`` precisazioni. Per ``osservazione_propria`` servono in ``note`` la data, l'apparecchio e
    il nome del file di cattura, e in ``evidence`` l'impronta SHA-256 di quel file.
    """

    kind: str
    title: str
    url: str = ""
    note: str = ""
    evidence: str = ""

    def problems(self) -> list:
        out = []
        if self.kind not in PROVENANCE_KINDS:
            out.append(f"tipo di provenienza sconosciuto: '{self.kind}'")
        if not self.title.strip():
            out.append("manca il titolo della fonte")
        if self.kind in ("standard_pubblico", "api_di_sistema", "protocollo_pubblico") \
                and not re.match(r"https?://", self.url):
            out.append(f"la fonte '{self.title}' deve avere un indirizzo http(s)")
        if self.kind == "osservazione_propria" and not re.fullmatch(r"[0-9a-fA-F]{64}", self.evidence or ""):
            out.append("l'osservazione propria richiede l'impronta SHA-256 del file di cattura in 'evidence'")
        text = f"{self.title} {self.url} {self.note}".lower()
        for word in _FORBIDDEN_WORDS:
            if word in text:
                out.append(f"fonte non ammessa (contiene '{word}')")
        return out


@dataclass(frozen=True)
class DriverEntry:
    name: str                       # nome della famiglia: "escl", "wsd", ...
    title: str
    factory: Callable[..., Any]     # crea il provider (ricerca + apertura)
    provenance: tuple
    status: str = "provato in simulazione"


class DriverRegistry:
    """Elenco dei driver caricabili. Un driver senza provenienza ammessa non entra."""

    def __init__(self) -> None:
        self._entries: dict = {}

    def register(self, name: str, title: str, factory: Callable[..., Any], provenance: Iterable[Provenance],
                 status: str = "provato in simulazione") -> DriverEntry:
        prov = tuple(provenance)
        problems: list = []
        if not prov:
            problems.append("nessuna provenienza dichiarata")
        for p in prov:
            if not isinstance(p, Provenance):
                problems.append("la provenienza va dichiarata con oggetti Provenance")
            else:
                problems.extend(p.problems())
        if problems:
            raise ProvenanceError(f"driver '{name}' rifiutato: " + "; ".join(problems))
        entry = DriverEntry(name, title, factory, prov, status)
        self._entries[name] = entry
        return entry

    def get(self, name: str) -> DriverEntry:
        try:
            return self._entries[name]
        except KeyError:
            raise UnsupportedDevice(f"nessun driver registrato con il nome '{name}'") from None

    def names(self) -> list:
        return list(self._entries)

    def entries(self) -> list:
        return list(self._entries.values())

    def report(self) -> str:
        lines = []
        for e in self.entries():
            lines.append(f"{e.name}: {e.title}  [{e.status}]")
            for p in e.provenance:
                where = f" <{p.url}>" if p.url else ""
                note = f" ({p.note})" if p.note else ""
                lines.append(f"    - {p.kind}: {p.title}{where}{note}")
        return "\n".join(lines)


REGISTRY = DriverRegistry()


def register_driver(name: str, title: str, factory: Callable[..., Any], provenance: Iterable[Provenance],
                    status: str = "non provato") -> DriverEntry:
    """Aggiunge un driver al registro comune (vedi la guida, passo 6)."""
    return REGISTRY.register(name, title, factory, provenance, status)


# ==========================================================================================
# HTTP: un canale comune per la rete (TCP, TLS) e per l'USB (IPP-over-USB)
# ==========================================================================================


@dataclass
class HttpResponse:
    status: int
    reason: str
    headers: dict            # nomi in minuscolo
    body: bytes

    def header(self, name: str, default: str = "") -> str:
        return self.headers.get(name.lower(), default)


class HttpChannel:
    """Canale HTTP verso un dispositivo. ``request`` è l'unica operazione che i driver usano."""

    thread_safe = False
    description = ""

    def request(self, method: str, path: str, *, headers: Optional[Mapping[str, str]] = None,
                body: bytes = b"", timeout: Optional[float] = None) -> HttpResponse:
        raise NotImplementedError

    def close(self) -> None:
        pass


def _net_error(exc: BaseException, what: str) -> TransportError:
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return DeviceTimeout(f"{what}: nessuna risposta in tempo", phase=what)
    if isinstance(exc, ssl.SSLError):
        return TransportError(f"{what}: errore TLS ({exc})", phase=what)
    err = getattr(exc, "errno", None)
    return DeviceDisconnected(f"{what}: dispositivo non raggiungibile ({exc})", phase=what, os_error=err)


class TcpHttpChannel(HttpChannel):
    """HTTP o HTTPS su TCP, una connessione per richiesta (i dispositivi chiudono spesso la connessione).

    Con HTTPS il certificato non viene verificato: scanner e multifunzione usano certificati
    autofirmati. Il canale serve solo per parlare con l'apparecchio in rete locale.
    """

    thread_safe = True

    def __init__(self, scheme: str, host: str, port: int, timeout: float = 30.0) -> None:
        self.scheme, self.host, self.port, self.timeout = scheme, host, port, timeout
        self.description = f"{scheme}://{_host_for_url(host)}:{port}"

    def request(self, method: str, path: str, *, headers: Optional[Mapping[str, str]] = None,
                body: bytes = b"", timeout: Optional[float] = None) -> HttpResponse:
        t = timeout or self.timeout
        if self.scheme == "https":
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(self.host, self.port, timeout=t, context=ctx)
        else:
            conn = http.client.HTTPConnection(self.host, self.port, timeout=t)
        hdrs = {"Connection": "close", "Accept": "*/*", "User-Agent": f"scandrivers_pubblici/{__version__}"}
        hdrs.update(headers or {})
        what = f"{method} {path}"
        try:
            conn.request(method, path, body=body if body else None, headers=hdrs)
            resp = conn.getresponse()
            data = resp.read()
            return HttpResponse(resp.status, resp.reason or "", {k.lower(): v for k, v in resp.getheaders()}, data)
        except (OSError, http.client.HTTPException) as exc:
            raise _net_error(exc, what) from exc
        finally:
            conn.close()


class ByteStream:
    """Flusso di byte a due vie (per l'USB). ``read`` restituisce ``b""`` se non arriva niente in tempo."""

    def write(self, data: bytes) -> None:
        raise NotImplementedError

    def read(self, size: int, timeout: float) -> bytes:
        raise NotImplementedError

    def close(self) -> None:
        pass


class StreamHttpChannel(HttpChannel):
    """HTTP/1.1 scritto a mano sopra un flusso di byte: serve per IPP-over-USB, dove non c'è un socket.

    Riferimenti: RFC 9112 (sintassi dei messaggi HTTP/1.1, lunghezza del corpo, codifica a blocchi).
    """

    def __init__(self, stream: ByteStream, host: str = "localhost", timeout: float = 30.0) -> None:
        self.stream, self.host, self.timeout = stream, host, timeout
        self._buf = b""
        self._lock = threading.Lock()
        self.description = "flusso"

    def _fill(self, deadline: float, what: str) -> None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise DeviceTimeout(f"{what}: nessuna risposta in tempo", phase=what)
        chunk = self.stream.read(65536, min(remaining, 1.0))
        if chunk:
            self._buf += chunk

    def _read_until(self, marker: bytes, deadline: float, what: str) -> bytes:
        while marker not in self._buf:
            self._fill(deadline, what)
        head, _, self._buf = self._buf.partition(marker)
        return head

    def _read_exact(self, n: int, deadline: float, what: str) -> bytes:
        while len(self._buf) < n:
            self._fill(deadline, what)
        data, self._buf = self._buf[:n], self._buf[n:]
        return data

    def request(self, method: str, path: str, *, headers: Optional[Mapping[str, str]] = None,
                body: bytes = b"", timeout: Optional[float] = None) -> HttpResponse:
        what = f"{method} {path}"
        hdrs = {"Host": self.host, "Accept": "*/*", "User-Agent": f"scandrivers_pubblici/{__version__}",
                "Connection": "keep-alive"}
        hdrs.update(headers or {})
        if body or method in ("POST", "PUT"):
            hdrs["Content-Length"] = str(len(body))
        head = f"{method} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in hdrs.items()) + "\r\n"
        deadline = time.monotonic() + (timeout or self.timeout)
        with self._lock:
            self._buf = b""
            try:
                self.stream.write(head.encode("latin-1") + body)
                while True:
                    raw = self._read_until(b"\r\n\r\n", deadline, what).decode("latin-1")
                    lines = raw.split("\r\n")
                    m = re.match(r"HTTP/\d\.\d\s+(\d{3})\s*(.*)", lines[0])
                    if not m:
                        raise ProtocolError(f"{what}: risposta HTTP non valida: {lines[0][:60]!r}")
                    status, reason = int(m.group(1)), m.group(2)
                    rh: dict = {}
                    for line in lines[1:]:
                        k, sep, v = line.partition(":")
                        if sep:
                            key = k.strip().lower()
                            rh[key] = f"{rh[key]}, {v.strip()}" if key in rh else v.strip()
                    if 100 <= status < 200:      # risposte interlocutorie: si aspetta quella vera
                        continue
                    break
                if method == "HEAD" or status in (204, 304):
                    data = b""
                elif "chunked" in rh.get("transfer-encoding", "").lower():
                    parts = []
                    while True:
                        size_line = self._read_until(b"\r\n", deadline, what).split(b";")[0].strip()
                        size = int(size_line or b"0", 16)
                        if size == 0:
                            while self._read_until(b"\r\n", deadline, what):   # eventuali campi in coda
                                pass
                            break
                        parts.append(self._read_exact(size, deadline, what))
                        self._read_exact(2, deadline, what)
                    data = b"".join(parts)
                elif "content-length" in rh:
                    data = self._read_exact(int(rh["content-length"]), deadline, what)
                else:                            # senza lunghezza: si legge finché il flusso tace
                    data, idle = self._buf, 0
                    self._buf = b""
                    while idle < 2 and time.monotonic() < deadline:
                        chunk = self.stream.read(65536, 0.5)
                        if chunk:
                            data, idle = data + chunk, 0
                        else:
                            idle += 1
                return HttpResponse(status, reason, rh, data)
            except ScanEngineError:
                raise
            except (OSError, ValueError) as exc:
                raise _net_error(exc, what) from exc

    def close(self) -> None:
        self.stream.close()


def _host_for_url(host: str) -> str:
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def split_url(url: str) -> tuple:
    """``(schema, host, porta, percorso)`` di un indirizzo http(s); ``ipp``/``ipps`` valgono http/https su 631."""
    u = urlsplit(url if "://" in url else "http://" + url)
    scheme = {"ipp": "http", "ipps": "https"}.get(u.scheme, u.scheme)
    if scheme not in ("http", "https"):
        raise InvalidSettings(f"indirizzo non valido: {url}")
    default = 631 if u.scheme in ("ipp", "ipps") else (443 if scheme == "https" else 80)
    path = u.path or "/"
    if u.query:
        path += "?" + u.query
    return scheme, u.hostname or "", u.port or default, path


def channel_for_url(url: str, timeout: float = 30.0) -> tuple:
    scheme, host, port, path = split_url(url)
    return TcpHttpChannel(scheme, host, port, timeout), path


# ==========================================================================================
# XML: lettura per nome locale (i dispositivi usano prefissi e spazi dei nomi in modo vario)
# ==========================================================================================


def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _children(el: Optional[ET.Element], name: str) -> list:
    return [c for c in el if _local(c.tag) == name] if el is not None else []


def _find(el: Optional[ET.Element], path: str) -> Optional[ET.Element]:
    """Primo discendente lungo ``A/B/C`` (nomi locali)."""
    cur = el
    for name in path.split("/"):
        nxt = _children(cur, name)
        if not nxt:
            return None
        cur = nxt[0]
    return cur


def _findall(el: Optional[ET.Element], path: str) -> list:
    *parents, last = path.split("/")
    cur = _find(el, "/".join(parents)) if parents else el
    return _children(cur, last)


def _text(el: Optional[ET.Element], path: str = "", default: str = "") -> str:
    target = _find(el, path) if path else el
    return (target.text or "").strip() if target is not None and target.text else default


def _int(el: Optional[ET.Element], path: str = "", default: int = 0) -> int:
    try:
        return int(float(_text(el, path, str(default))))
    except ValueError:
        return default


def _descend(el: Optional[ET.Element], name: str) -> Optional[ET.Element]:
    """Primo elemento con quel nome locale, a qualunque profondità."""
    if el is None:
        return None
    for node in el.iter():
        if _local(node.tag) == name:
            return node
    return None


def _descend_all(el: Optional[ET.Element], name: str) -> list:
    return [n for n in el.iter() if _local(n.tag) == name] if el is not None else []


def _parse_xml(data: bytes, what: str) -> ET.Element:
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise ProtocolError(f"{what}: XML non valido ({exc})") from exc


def _xml_escape(text: Any) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ==========================================================================================
# Ricerca in rete: indirizzi locali
# ==========================================================================================


def local_ipv4_addresses() -> list:
    """Indirizzi IPv4 delle interfacce di questo computer (senza moduli esterni)."""
    found: list = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    for probe in ("224.0.0.251", "239.255.255.250", "192.0.2.1"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((probe, 9))               # nessun pacchetto parte: serve solo a scegliere l'interfaccia
            found.append(s.getsockname()[0])
        except OSError:
            pass
        finally:
            s.close()
    out: list = []
    for a in found:
        if a not in out and not a.startswith("0."):
            out.append(a)
    return out


def _multicast_sockets(target: tuple) -> list:
    """Un socket UDP per interfaccia, pronto a spedire a un gruppo multicast (o a un indirizzo di prova)."""
    socks: list = []
    try:
        is_multicast = ipaddress.ip_address(target[0]).is_multicast
    except ValueError:
        is_multicast = False
    addresses = local_ipv4_addresses() if is_multicast else ["0.0.0.0"]
    for addr in addresses or ["0.0.0.0"]:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((addr if is_multicast else "", 0))
            if is_multicast:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(addr))
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255 if target[1] == 5353 else 2)
            s.setblocking(False)
            socks.append(s)
        except OSError:
            s.close()
    return socks


def _mdns_group_listener() -> Optional[socket.socket]:
    """Socket in ascolto sul gruppo mDNS (porta 5353), se il sistema lo permette: raccoglie le risposte
    degli apparecchi che ignorano la richiesta di risposta diretta. Se la porta non è condivisibile si fa senza."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        s.bind(("", 5353))
        joined = 0
        for addr in local_ipv4_addresses():
            try:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                             socket.inet_aton("224.0.0.251") + socket.inet_aton(addr))
                joined += 1
            except OSError:
                pass
        if not joined:
            s.close()
            return None
        s.setblocking(False)
        return s
    except OSError:
        s.close()
        return None


def _collect_datagrams(socks: list, deadline: float) -> Iterator[tuple]:
    while socks:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        ready, _, _ = select.select(socks, [], [], min(remaining, 0.25))
        for s in ready:
            try:
                data, addr = s.recvfrom(65535)
            except OSError:
                continue
            yield data, addr


# ==========================================================================================
# mDNS / DNS-SD (RFC 6762 e RFC 6763): ricerca dei servizi in rete locale
# ==========================================================================================

DNS_A, DNS_PTR, DNS_TXT, DNS_AAAA, DNS_SRV = 1, 12, 16, 28, 33


@dataclass
class MdnsService:
    instance: str            # nome completo dell'istanza, per esempio "Scanner X._uscan._tcp.local"
    type: str                # tipo cercato, per esempio "_uscan._tcp.local"
    host: str = ""
    port: int = 0
    addresses: tuple = ()
    txt: dict = field(default_factory=dict)

    @property
    def name(self) -> str:
        suffix = "." + self.type
        return self.instance[:-len(suffix)] if self.instance.endswith(suffix) else self.instance


def _dns_name(name: str) -> bytes:
    out = b""
    for label in name.strip(".").split("."):
        raw = label.encode("utf-8")
        out += bytes([len(raw)]) + raw
    return out + b"\x00"


def dns_query(names: Iterable[str], qtype: int = DNS_PTR, unicast: bool = True) -> bytes:
    """Domanda DNS con più nomi; ``unicast`` chiede la risposta diretta (bit QU, RFC 6762 §5.4)."""
    questions = list(names)
    msg = struct.pack("!HHHHHH", 0, 0, len(questions), 0, 0, 0)
    for n in questions:
        msg += _dns_name(n) + struct.pack("!HH", qtype, 0x8001 if unicast else 0x0001)
    return msg


def _dns_read_name(data: bytes, pos: int) -> tuple:
    labels: list = []
    end = None
    hops = 0
    while True:
        if pos >= len(data):
            raise ValueError("nome DNS troncato")
        n = data[pos]
        if n == 0:
            pos += 1
            break
        if n & 0xC0 == 0xC0:                       # puntatore di compressione (RFC 1035 §4.1.4)
            if pos + 1 >= len(data):
                raise ValueError("puntatore DNS troncato")
            if end is None:
                end = pos + 2
            pos = ((n & 0x3F) << 8) | data[pos + 1]
            hops += 1
            if hops > 64:
                raise ValueError("ciclo nei puntatori DNS")
            continue
        labels.append(data[pos + 1:pos + 1 + n].decode("utf-8", "replace"))
        pos += 1 + n
    return ".".join(labels), (end if end is not None else pos)


def dns_parse(data: bytes) -> tuple:
    """``(domande, risposte)``: le risposte sono ``(nome, tipo, valore)`` per PTR, SRV, TXT, A, AAAA."""
    if len(data) < 12:
        return [], []
    _id, _flags, qd, an, ns, ar = struct.unpack_from("!HHHHHH", data, 0)
    pos = 12
    questions: list = []
    records: list = []
    try:
        for _ in range(qd):
            name, pos = _dns_read_name(data, pos)
            qtype, qclass = struct.unpack_from("!HH", data, pos)
            pos += 4
            questions.append((name, qtype, qclass))
        for _ in range(an + ns + ar):
            name, pos = _dns_read_name(data, pos)
            rtype, _rclass, _ttl, rdlen = struct.unpack_from("!HHIH", data, pos)
            pos += 10
            rdata_at, end = pos, pos + rdlen
            pos = end
            if end > len(data):
                break
            if rtype == DNS_PTR:
                records.append((name, rtype, _dns_read_name(data, rdata_at)[0]))
            elif rtype == DNS_SRV and rdlen >= 7:
                _prio, _weight, port = struct.unpack_from("!HHH", data, rdata_at)
                records.append((name, rtype, (_dns_read_name(data, rdata_at + 6)[0], port)))
            elif rtype == DNS_TXT:
                txt: dict = {}
                p = rdata_at
                while p < end:
                    n = data[p]
                    item = data[p + 1:p + 1 + n].decode("utf-8", "replace")
                    p += 1 + n
                    if item:
                        k, _, v = item.partition("=")
                        txt.setdefault(k.lower(), v)
                records.append((name, rtype, txt))
            elif rtype == DNS_A and rdlen == 4:
                records.append((name, rtype, socket.inet_ntoa(data[rdata_at:end])))
            elif rtype == DNS_AAAA and rdlen == 16:
                records.append((name, rtype, socket.inet_ntop(socket.AF_INET6, data[rdata_at:end])))
    except (struct.error, ValueError, IndexError):
        pass
    return questions, records


def mdns_browse(service_types: Iterable[str], timeout: float = 2.0, *,
                target: tuple = ("224.0.0.251", 5353)) -> list:
    """Cerca in rete locale i servizi dei tipi indicati (per esempio ``_uscan._tcp.local``).

    Spedisce la domanda da ogni interfaccia con una porta qualunque e chiede la risposta diretta:
    così non serve occupare la porta 5353, che su Windows e macOS è già del sistema.
    ``target`` serve per le prove (un risponditore finto su 127.0.0.1).
    """
    types = [t.strip(".").lower() for t in service_types]
    if not types:
        return []
    socks = _multicast_sockets(target)
    receivers = list(socks)
    if target == ("224.0.0.251", 5353):
        listener = _mdns_group_listener()
        if listener is not None:
            receivers.append(listener)
    ptr: dict = {}        # istanza -> tipo
    srv: dict = {}        # istanza -> (host, porta)
    txt: dict = {}        # istanza -> dizionario
    addrs: dict = {}      # host -> [indirizzi]
    sources: dict = {}    # istanza -> indirizzo da cui è arrivata la risposta

    def send(packet: bytes) -> None:
        for s in socks:
            try:
                s.sendto(packet, target)
            except OSError:
                pass

    def absorb(data: bytes, sender: tuple) -> None:
        for name, rtype, value in dns_parse(data)[1]:
            lname = name.lower()
            if rtype == DNS_PTR:
                if lname in types:
                    ptr.setdefault(value, lname)
                    sources.setdefault(value, sender[0])
            elif rtype == DNS_SRV:
                srv[name] = value
            elif rtype == DNS_TXT:
                txt[name] = value
            elif rtype in (DNS_A, DNS_AAAA):
                bucket = addrs.setdefault(name.lower(), [])
                if value not in bucket:
                    (bucket.insert(0, value) if rtype == DNS_A else bucket.append(value))

    try:
        start = time.monotonic()
        first = start + timeout * 0.6
        send(dns_query(types, DNS_PTR))
        resent = False
        for data, sender in _collect_datagrams(receivers, first):
            absorb(data, sender)
            if not resent and time.monotonic() - start > timeout * 0.3:
                send(dns_query(types, DNS_PTR))            # seconda domanda: qualche apparecchio perde la prima
                resent = True
        missing = [i for i in ptr if i not in srv]
        if missing:                                        # mancano porta e host: si chiedono per nome
            send(dns_query(missing, DNS_SRV))
            send(dns_query(missing, DNS_TXT))
        hosts = [h for h, _ in srv.values() if h.lower() not in addrs]
        if hosts:
            send(dns_query(hosts, DNS_A))
        if missing or hosts:
            for data, sender in _collect_datagrams(receivers, start + timeout):
                absorb(data, sender)
                if all(i in srv for i in ptr) and all(h.lower() in addrs for h, _ in srv.values()):
                    break
    finally:
        for s in receivers:
            s.close()
    out: list = []
    for instance, stype in ptr.items():
        host, port = srv.get(instance, ("", 0))
        found = list(addrs.get(host.lower(), []))
        if not found and instance in sources:
            found = [sources[instance]]                    # ripiego: l'indirizzo da cui è arrivata la risposta
        out.append(MdnsService(instance, stype, host, port, tuple(found), dict(txt.get(instance, {}))))
    out.sort(key=lambda s: s.instance.lower())
    return out


# ==========================================================================================
# WS-Discovery (OASIS, 2005/04): ricerca dei dispositivi WSD in rete locale
# ==========================================================================================

NS_SOAP = "http://www.w3.org/2003/05/soap-envelope"
NS_WSA = "http://schemas.xmlsoap.org/ws/2004/08/addressing"
NS_WSD = "http://schemas.xmlsoap.org/ws/2005/04/discovery"
NS_WSDP = "http://schemas.xmlsoap.org/ws/2006/02/devprof"
NS_WSX = "http://schemas.xmlsoap.org/ws/2004/09/mex"
NS_WSCN = "http://schemas.microsoft.com/windows/2006/08/wdp/scan"
NS_XOP = "http://www.w3.org/2004/08/xop/include"
WSA_ANONYMOUS = NS_WSA + "/role/anonymous"
WSD_TO = "urn:schemas-xmlsoap-org:ws:2005:04:discovery"


@dataclass
class WsdEndpoint:
    address: str              # identificativo stabile del dispositivo (urn:uuid:...)
    types: str = ""
    xaddrs: tuple = ()        # indirizzi http del dispositivo


def _soap_envelope(action: str, to: str, body: str, *, extra_ns: str = "", reply: bool = True,
                   message_id: Optional[str] = None) -> bytes:
    mid = message_id or f"urn:uuid:{uuid.uuid4()}"
    reply_to = f"<wsa:ReplyTo><wsa:Address>{WSA_ANONYMOUS}</wsa:Address></wsa:ReplyTo>" if reply else ""
    return (f'<?xml version="1.0" encoding="utf-8"?>'
            f'<soap:Envelope xmlns:soap="{NS_SOAP}" xmlns:wsa="{NS_WSA}" xmlns:wscn="{NS_WSCN}"{extra_ns}>'
            f"<soap:Header><wsa:To>{_xml_escape(to)}</wsa:To><wsa:Action>{action}</wsa:Action>"
            f"<wsa:MessageID>{mid}</wsa:MessageID>{reply_to}</soap:Header>"
            f"<soap:Body>{body}</soap:Body></soap:Envelope>").encode("utf-8")


def wsd_probe(timeout: float = 2.0, *, types: str = "wscn:ScanDeviceType",
              target: tuple = ("239.255.255.250", 3702)) -> list:
    """Cerca i dispositivi WSD che dichiarano il tipo indicato (in mancanza: gli scanner)."""
    body = f'<wsd:Probe><wsd:Types>{types}</wsd:Types></wsd:Probe>' if types else "<wsd:Probe/>"
    probe = _soap_envelope(NS_WSD + "/Probe", WSD_TO, body, extra_ns=f' xmlns:wsd="{NS_WSD}"', reply=False)
    socks = _multicast_sockets(target)
    found: dict = {}

    def send(packet: bytes) -> None:
        for s in socks:
            try:
                s.sendto(packet, target)
            except OSError:
                pass

    def absorb(data: bytes) -> None:
        try:
            root = ET.fromstring(data)
        except ET.ParseError:
            return
        for match in _descend_all(root, "ProbeMatch") + _descend_all(root, "ResolveMatch"):
            address = _text(match, "EndpointReference/Address")
            if not address:
                continue
            ep = found.setdefault(address, WsdEndpoint(address))
            ep.types = ep.types or _text(match, "Types")
            xaddrs = tuple(_text(match, "XAddrs").split())
            if xaddrs:
                ep.xaddrs = xaddrs

    try:
        start = time.monotonic()
        send(probe)
        resent = False
        for data, _sender in _collect_datagrams(socks, start + timeout * 0.6):
            absorb(data)
            if not resent and time.monotonic() - start > timeout * 0.25:
                send(probe)                                 # su UDP le domande si ripetono (SOAP-over-UDP)
                resent = True
        unresolved = [ep for ep in found.values() if not ep.xaddrs]
        for ep in unresolved:                               # chi non dà l'indirizzo va interrogato per nome
            resolve = (f'<wsd:Resolve><wsa:EndpointReference><wsa:Address>{_xml_escape(ep.address)}'
                       f'</wsa:Address></wsa:EndpointReference></wsd:Resolve>')
            send(_soap_envelope(NS_WSD + "/Resolve", WSD_TO, resolve, extra_ns=f' xmlns:wsd="{NS_WSD}"',
                                reply=False))
        if unresolved:
            for data, _sender in _collect_datagrams(socks, start + timeout):
                absorb(data)
                if all(ep.xaddrs for ep in found.values()):
                    break
    finally:
        for s in socks:
            s.close()
    return [ep for ep in found.values()]


# ==========================================================================================
# eSCL ("AirScan"): scansione senza driver su HTTP e XML, in rete e via USB
# ==========================================================================================
#
# Il protocollo, come è noto pubblicamente: sotto un percorso di base (di solito /eSCL) lo scanner
# offre ScannerCapabilities e ScannerStatus (GET, XML), ScanJobs (POST delle impostazioni, risposta
# 201 con l'indirizzo del lavoro in Location), <lavoro>/NextDocument (GET dell'immagine, 404 quando
# le pagine sono finite, 503 se non è ancora pronta) e DELETE del lavoro per annullarlo. Le misure
# sono in trecentesimi di pollice.

NS_ESCL = "http://schemas.hp.com/imaging/escl/2011/05/03"
NS_PWG = "http://www.pwg.org/schemas/2010/12/sm"
ESCL_UNITS = 300.0
ESCL_COLOR_MODES = {            # nome eSCL -> (modo, bit per canale)
    "BlackAndWhite1": (ColorMode.BW, 1),
    "Grayscale8": (ColorMode.GRAY, 8),
    "Grayscale16": (ColorMode.GRAY, 16),
    "RGB24": (ColorMode.COLOR, 8),
    "RGB48": (ColorMode.COLOR, 16),
}
_DECODABLE = ("image/jpeg", "image/png", "image/tiff", "image/bmp")
_LOSSLESS = ("image/png", "image/tiff", "image/bmp")
ESCL_ADF_PROBLEMS = {           # stato dell'alimentatore -> motivo per MediaError
    "ScannerAdfEmpty": "no_paper",
    "ScannerAdfJam": "jam",
    "ScannerAdfHatchOpen": "cover_open",
    "ScannerAdfMispick": "paper_problem",
    "ScannerAdfMultipickDetected": "paper_problem",
    "ScannerAdfDuplexPageTooShort": "paper_problem",
    "ScannerAdfDuplexPageTooLong": "paper_problem",
    "ScannerAdfInputTrayFailed": "paper_problem",
    "ScannerAdfInputTrayOverloaded": "paper_problem",
}
_MEDIA_MESSAGES = {
    "no_paper": "alimentatore vuoto: inserire i fogli",
    "jam": "carta inceppata nell'alimentatore",
    "cover_open": "coperchio dell'alimentatore aperto",
    "paper_problem": "problema con la carta nell'alimentatore",
}


def _media_error(reason: str) -> MediaError:
    return MediaError(_MEDIA_MESSAGES.get(reason, "problema con la carta"), reason=reason)


@dataclass
class _EsclSource:
    input: str                      # "Platen" o "Feeder"
    duplex: bool
    formats: tuple
    raw_modes: tuple                # nomi eSCL dichiarati
    max_w: int                      # trecentesimi di pollice
    max_h: int
    min_w: int = 0
    min_h: int = 0


def _escl_profiles(root: ET.Element) -> dict:
    """Profili dichiarati una volta sola in cima e richiamati per nome o per posizione."""
    out: dict = {}
    top = _find(root, "SettingProfiles")
    for i, prof in enumerate(_children(top, "SettingProfile")):
        out[str(i)] = prof
        for key, value in prof.attrib.items():
            if _local(key) == "name":
                out[value] = prof
    return out


def _escl_input_caps(caps: ET.Element, profiles: dict) -> dict:
    modes: list = []
    formats: list = []
    discrete: list = []
    rng: Optional[ResolutionRange] = None
    found = _descend_all(caps, "SettingProfile")
    resolved = []
    for prof in found:
        ref = next((v for k, v in prof.attrib.items() if _local(k) == "ref"), None)
        resolved.append(profiles.get(ref, prof) if ref is not None and len(prof) == 0 else prof)
    for prof in resolved or [caps]:
        for el in _descend_all(prof, "ColorMode"):
            if el.text and el.text.strip() not in modes:
                modes.append(el.text.strip())
        for name in ("DocumentFormat", "DocumentFormatExt"):
            for el in _descend_all(prof, name):
                if el.text and el.text.strip().lower() not in formats:
                    formats.append(el.text.strip().lower())
        for el in _descend_all(prof, "DiscreteResolution"):
            x, y = _int(el, "XResolution"), _int(el, "YResolution")
            if x > 0 and (y == x or y == 0) and x not in discrete:
                discrete.append(x)
        rr = _descend(prof, "XResolutionRange")
        if rr is not None and rng is None:
            lo, hi = _int(rr, "Min"), _int(rr, "Max")
            if 0 < lo <= hi:
                rng = ResolutionRange(lo, hi, max(_int(rr, "Step", 1), 1))
    resolutions: Resolutions = tuple(sorted(discrete)) if discrete else (rng or (75, 100, 150, 200, 300, 600))
    highest = max(discrete) if discrete else (rng.maximum if rng else 600)
    return {"modes": modes, "formats": formats, "resolutions": resolutions,
            "optical": _int(caps, "MaxOpticalXResolution") or highest,
            "max_w": _int(caps, "MaxWidth"), "max_h": _int(caps, "MaxHeight"),
            "min_w": _int(caps, "MinWidth"), "min_h": _int(caps, "MinHeight")}


def parse_escl_capabilities(root: ET.Element) -> tuple:
    """``(Capabilities, {id sorgente: _EsclSource}, versione)`` dal documento ScannerCapabilities."""
    profiles = _escl_profiles(root)
    version = _text(root, "Version", "2.0")
    model = _text(root, "MakeAndModel")
    sources: list = []
    details: dict = {}

    def add(sid: str, kind: SourceKind, label: str, caps: Optional[ET.Element], input_name: str, duplex: bool) -> None:
        if caps is None:
            return
        c = _escl_input_caps(caps, profiles)
        if c["max_w"] <= 0 or c["max_h"] <= 0:
            c["max_w"], c["max_h"] = c["max_w"] or 2550, c["max_h"] or 3508     # ripiego: 216 x 297 mm
        delivered: list = []
        raw = c["modes"] or ["RGB24", "Grayscale8"]
        if any(m in raw for m in ("RGB24", "RGB48")):
            delivered.append(ColorMode.COLOR)
        if any(m in raw for m in ("Grayscale8", "Grayscale16", "RGB24", "RGB48")):
            delivered.append(ColorMode.GRAY)          # dal colore si ricava qui, se lo scanner non lo dà
        delivered.append(ColorMode.BW)                # idem: soglia fatta qui se serve
        lossless = any(f in _LOSSLESS for f in c["formats"])
        # 16 bit solo in grigio: Pillow riduce a 8 bit il colore a 48 bit quando lo legge
        depths = (8, 16) if lossless and "Grayscale16" in raw else (8,)
        sources.append(SourceCapabilities(
            id=sid, kind=kind, label=label,
            max_width_mm=round(c["max_w"] / ESCL_UNITS * MM_PER_INCH, 2),
            max_height_mm=round(c["max_h"] / ESCL_UNITS * MM_PER_INCH, 2),
            optical_dpi=c["optical"], resolutions=c["resolutions"], color_modes=tuple(delivered), bit_depths=depths))
        details[sid] = _EsclSource(input_name, duplex, tuple(c["formats"]), tuple(raw), c["max_w"], c["max_h"],
                                   c["min_w"], c["min_h"])

    add("flatbed", SourceKind.FLATBED, "Piano", _find(root, "Platen/PlatenInputCaps"), "Platen", False)
    simplex = _find(root, "Adf/AdfSimplexInputCaps")
    duplex = _find(root, "Adf/AdfDuplexInputCaps")
    add("adf", SourceKind.ADF, "Alimentatore", simplex if simplex is not None else duplex, "Feeder", False)
    options = [(_text(o) or "") for o in _descend_all(_find(root, "Adf"), "AdfOption")]
    if duplex is not None or "Duplex" in options:
        add("adf_duplex", SourceKind.ADF_DUPLEX, "Alimentatore fronte/retro",
            duplex if duplex is not None else simplex, "Feeder", True)
    vendor = model.split(" ")[0] if model else ""
    caps = Capabilities(vendor=vendor, model=model, sources=tuple(sources),
                        extra={"escl_version": version, "serial": _text(root, "SerialNumber"),
                               "uuid": _text(root, "UUID"), "admin_url": _text(root, "AdminURI")})
    return caps, details, version


def choose_escl_format(formats: tuple, lossless: bool, wanted: Optional[str] = None) -> str:
    if wanted:
        return wanted
    order = ("image/png", "image/tiff", "image/jpeg", "image/bmp") if lossless else \
            ("image/jpeg", "image/png", "image/tiff", "image/bmp")
    if not formats:
        return "image/jpeg"
    for f in order:
        if f in formats:
            return f
    raise UnsupportedOperation(
        f"lo scanner offre solo formati che questo modulo non decodifica ({', '.join(formats)})")


def choose_escl_color(raw_modes: tuple, plan: ScanPlan, fmt: str) -> str:
    raw = raw_modes or ("RGB24", "Grayscale8")
    lossless = fmt in _LOSSLESS

    def first(*names: str) -> Optional[str]:
        return next((n for n in names if n in raw), None)

    if plan.color_mode is ColorMode.COLOR:
        return first("RGB24", "RGB48") or raw[0]
    if plan.color_mode is ColorMode.GRAY:
        if plan.bit_depth > 8 and lossless and "Grayscale16" in raw:
            return "Grayscale16"
        return first("Grayscale8", "RGB24", "Grayscale16") or raw[0]
    if lossless and "BlackAndWhite1" in raw:
        return "BlackAndWhite1"
    return first("Grayscale8", "RGB24", "BlackAndWhite1") or raw[0]      # la soglia si fa qui


def build_escl_settings(plan: ScanPlan, src: _EsclSource, version: str, fmt: str, color: str,
                        intent: str = "") -> bytes:
    """Documento ScanSettings da spedire a ScanJobs."""
    def units(mm: float) -> int:
        return int(round(mm / MM_PER_INCH * ESCL_UNITS))

    x = min(units(plan.area.left), max(src.max_w - 1, 0))
    y = min(units(plan.area.top), max(src.max_h - 1, 0))
    w = max(min(units(plan.area.width), src.max_w - x), max(src.min_w, 1))
    h = max(min(units(plan.area.height), src.max_h - y), max(src.min_h, 1))
    intent = intent or ("Photo" if plan.color_mode is ColorMode.COLOR else "Document")
    try:
        ext = float(version) >= 2.1
    except ValueError:
        ext = False
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<scan:ScanSettings xmlns:scan="{NS_ESCL}" xmlns:pwg="{NS_PWG}">',
        f"<pwg:Version>{_xml_escape(version)}</pwg:Version>",
        f"<scan:Intent>{_xml_escape(intent)}</scan:Intent>",
        "<pwg:ScanRegions><pwg:ScanRegion>",
        f"<pwg:Height>{h}</pwg:Height>",
        "<pwg:ContentRegionUnits>escl:ThreeHundredthsOfInches</pwg:ContentRegionUnits>",
        f"<pwg:Width>{w}</pwg:Width><pwg:XOffset>{x}</pwg:XOffset><pwg:YOffset>{y}</pwg:YOffset>",
        "</pwg:ScanRegion></pwg:ScanRegions>",
        f"<pwg:DocumentFormat>{fmt}</pwg:DocumentFormat>",
    ]
    if ext:
        parts.append(f"<scan:DocumentFormatExt>{fmt}</scan:DocumentFormatExt>")
    parts += [
        f"<pwg:InputSource>{src.input}</pwg:InputSource>",
        f"<scan:XResolution>{plan.xres}</scan:XResolution>",
        f"<scan:YResolution>{plan.yres}</scan:YResolution>",
        f"<scan:ColorMode>{color}</scan:ColorMode>",
    ]
    if src.input == "Feeder":
        parts.append(f"<scan:Duplex>{'true' if src.duplex else 'false'}</scan:Duplex>")
    parts.append("</scan:ScanSettings>")
    return "".join(parts).encode("utf-8")


class EsclClient:
    """Le cinque richieste del protocollo, sopra un canale HTTP qualunque."""

    def __init__(self, channel: HttpChannel, base_path: str = "/eSCL") -> None:
        self.channel = channel
        self.base = "/" + base_path.strip("/")

    def _get_xml(self, name: str, timeout: float = 15.0) -> ET.Element:
        resp = self.channel.request("GET", f"{self.base}/{name}", timeout=timeout)
        if resp.status in (401, 403):
            raise DeviceAccessDenied(f"lo scanner nega l'accesso a {name} (HTTP {resp.status})", phase=name)
        if resp.status == 503:
            raise DeviceBusy("scanner occupato: riprovare fra poco")
        if resp.status != 200:
            raise ProtocolError(f"{name}: risposta HTTP {resp.status} {resp.reason}")
        return _parse_xml(resp.body, name)

    def capabilities(self) -> ET.Element:
        return self._get_xml("ScannerCapabilities")

    def status(self) -> dict:
        root = self._get_xml("ScannerStatus")
        jobs = []
        for j in _descend_all(root, "JobInfo"):
            jobs.append({"uri": _text(j, "JobUri"), "state": _text(j, "JobState"),
                         "reasons": [_text(r) for r in _descend_all(j, "JobStateReason")],
                         "completed": _int(j, "ImagesCompleted"), "to_transfer": _int(j, "ImagesToTransfer")})
        return {"state": _text(root, "State"), "adf": _text(root, "AdfState"), "jobs": jobs}

    def create_job(self, settings: bytes) -> str:
        resp = self.channel.request("POST", f"{self.base}/ScanJobs", headers={"Content-Type": "text/xml"},
                                    body=settings, timeout=30.0)
        if resp.status in (200, 201, 202) and resp.header("location"):
            loc = resp.header("location")
            path = urlsplit(loc).path if "://" in loc else loc
            if not path.startswith("/"):
                path = f"{self.base}/{path}"
            return path.rstrip("/")
        if resp.status in (401, 403):
            raise DeviceAccessDenied(f"lo scanner nega l'avvio della scansione (HTTP {resp.status})", phase="ScanJobs")
        if resp.status == 400:
            raise InvalidSettings("lo scanner ha rifiutato le impostazioni della scansione (HTTP 400)")
        if resp.status in (409, 503):
            raise DeviceBusy("scanner occupato o non pronto: riprovare fra poco")
        raise ProtocolError(f"ScanJobs: risposta HTTP {resp.status} {resp.reason} senza indirizzo del lavoro")

    def next_document(self, job: str, timeout: float = 120.0) -> HttpResponse:
        return self.channel.request("GET", f"{job}/NextDocument", timeout=timeout)

    def delete_job(self, job: str) -> None:
        try:
            self.channel.request("DELETE", job, timeout=10.0)
        except ScanEngineError:
            pass


class _EsclDevice:
    """Uno scanner eSCL aperto (in rete o via USB)."""

    accepted_options = ("escl_format", "escl_intent", "escl_timeout")
    thread = None

    def __init__(self, channel: HttpChannel, base_path: str, info: DeviceInfo, family: str = "escl") -> None:
        self.family = family
        self.info = info
        self.client = EsclClient(channel, base_path)
        try:
            self.capabilities, self._sources, self._version = parse_escl_capabilities(self.client.capabilities())
        except Exception:
            channel.close()
            raise
        if not self.capabilities.sources:
            channel.close()
            raise UnsupportedDevice("lo scanner non dichiara né piano né alimentatore")

    def _check_ready(self, feeder: bool) -> None:
        try:
            st = self.client.status()
        except (ProtocolError, DeviceTimeout):
            return                                   # stato non leggibile: si prova comunque
        if feeder and st["adf"] in ESCL_ADF_PROBLEMS:
            raise _media_error(ESCL_ADF_PROBLEMS[st["adf"]])
        if st["state"] in ("Stopped", "Down"):
            raise DeviceBusy(f"lo scanner dichiara lo stato '{st['state']}': controllare l'apparecchio")
        if st["state"] in ("Processing", "Testing"):
            raise DeviceBusy("scanner occupato: riprovare fra poco")

    def _why_no_page(self, feeder: bool, got: int) -> Optional[ScanEngineError]:
        try:
            st = self.client.status()
        except ScanEngineError:
            st = {"adf": "", "jobs": []}
        reason = ESCL_ADF_PROBLEMS.get(st.get("adf", "")) if feeder else None
        if reason and (reason != "no_paper" or got == 0):
            return _media_error(reason)
        if got == 0:
            if feeder:
                return _media_error("no_paper")
            return ProtocolError("lo scanner ha chiuso il lavoro senza consegnare l'immagine")
        return None

    def scan(self, plan: ScanPlan, cancel: CancelToken, status: Callable[[str, str], None]) -> Iterator[ScanEvent]:
        _need_numpy()
        src = self._sources[plan.source.id]
        opts = plan.settings.options
        feeder = src.input == "Feeder"
        fmt = choose_escl_format(src.formats, _lossless_needed(plan), opts.get("escl_format"))
        color = choose_escl_color(src.raw_modes, plan, fmt)
        timeout = float(opts.get("escl_timeout", 120.0))
        cancel.check()
        self._check_ready(feeder)
        body = build_escl_settings(plan, src, self._version, fmt, color, str(opts.get("escl_intent", "")))
        log.debug("eSCL ScanSettings: %s", body.decode("utf-8"))
        job = self.client.create_job(body)
        finished = False
        remove = cancel.on_cancel(lambda: self.client.delete_job(job)) if self.client.channel.thread_safe \
            else (lambda: None)
        limit = plan.settings.max_pages if feeder else 1
        page = 0
        try:
            while True:
                cancel.check()
                status(SCANNING, f"pagina {page + 1}")
                deadline = time.monotonic() + timeout
                while True:
                    resp = self.client.next_document(job, timeout=timeout)
                    if resp.status != 503:
                        break
                    if time.monotonic() > deadline:
                        raise DeviceTimeout("lo scanner non ha consegnato la pagina in tempo", phase="NextDocument")
                    try:
                        pause = float(resp.header("retry-after", "1"))
                    except ValueError:
                        pause = 1.0
                    if cancel.wait(min(max(pause, 0.3), 5.0)):
                        raise Cancelled("operazione annullata")
                cancel.check()                       # annullato durante l'attesa: la risposta non conta più
                if resp.status in (404, 410) or (resp.status == 200 and not resp.body):
                    finished = True
                    error = self._why_no_page(feeder, page)
                    if error is not None:
                        raise error
                    break
                if resp.status != 200:
                    cancel.check()
                    error = self._why_no_page(feeder, page)
                    if isinstance(error, MediaError):
                        raise error
                    raise ProtocolError(f"NextDocument: risposta HTTP {resp.status} {resp.reason}")
                page += 1
                arr = decode_image(resp.body)
                side = "back" if src.duplex and page % 2 == 0 else "front"
                yield from _page_events(plan, arr, page, side, encoding=fmt)
                status(PAGE_DONE, f"pagina {page}")
                if limit is not None and page >= limit:
                    break
        finally:
            remove()
            if not finished:
                self.client.delete_job(job)      # lavoro lasciato a metà: lo scanner va liberato

    def close(self) -> None:
        self.client.channel.close()


# -- ricerca in rete -----------------------------------------------------------------------

ESCL_SERVICE_TYPES = ("_uscan._tcp.local", "_uscans._tcp.local")


def _pick_address(svc: MdnsService) -> str:
    v4 = [a for a in svc.addresses if ":" not in a]
    if v4:
        return v4[0]
    if svc.addresses:
        return svc.addresses[0]
    return svc.host.rstrip(".")


class EsclProvider:
    """Scanner eSCL in rete: trovati con mDNS, oppure indicati per indirizzo."""

    family = "escl"

    def __init__(self, options: Mapping[str, Any]) -> None:
        self.urls = list(options.get("escl_urls", ()))
        self.use_mdns = bool(options.get("mdns", True))
        self.mdns_target = options.get("mdns_target", ("224.0.0.251", 5353))
        self.probe_local = options.get("probe_ipp_usb_daemon", sys.platform.startswith("linux"))
        self.problems: list = []

    def _info(self, url: str, label: str, model: str = "", serial: str = "", extra: Optional[dict] = None) -> DeviceInfo:
        addr = DeviceAddress(TransportKind.NET, url, backend="escl", extra=extra or {})
        ident = DeviceIdentity(manufacturer=model.split(" ")[0] if model else "", product=model or label, serial=serial)
        return DeviceInfo(addr, ident, CatalogMatch("escl", model or label, record_id="escl"), label=label)

    def discover(self, timeout: float = 2.0) -> list:
        self.problems = []
        found: dict = {}
        if self.use_mdns:
            try:
                services = mdns_browse(ESCL_SERVICE_TYPES, timeout, target=self.mdns_target)
            except OSError as exc:
                services = []
                self.problems.append(f"ricerca mDNS non riuscita: {exc}")
            for svc in sorted(services, key=lambda s: s.type != "_uscan._tcp.local"):   # prima http, poi https
                host = _pick_address(svc)
                if not host or not svc.port:
                    continue
                scheme = "https" if svc.type.startswith("_uscans") else "http"
                rs = svc.txt.get("rs", "eSCL").strip("/") or "eSCL"
                url = f"{scheme}://{_host_for_url(host)}:{svc.port}/{rs}"
                key = svc.txt.get("uuid") or svc.name
                if key in found:
                    continue
                model = svc.txt.get("ty", "") or svc.name
                found[key] = self._info(url, model, model, svc.txt.get("uuid", ""),
                                        {"mdns": svc.instance, "host": svc.host})
        if self.probe_local:
            for port in range(60000, 60004):         # dove il servizio ipp-usb di Linux espone gli scanner USB
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.15):
                        pass
                except OSError:
                    continue
                url = f"http://127.0.0.1:{port}/eSCL"
                try:
                    root = EsclClient(TcpHttpChannel("http", "127.0.0.1", port, 3.0)).capabilities()
                except ScanEngineError:
                    continue
                model = _text(root, "MakeAndModel") or f"Scanner USB (porta {port})"
                found.setdefault(_text(root, "UUID") or url, self._info(url, f"{model} (USB, ipp-usb)", model))
        for url in self.urls:
            full = url if "://" in url else f"http://{url}"
            if urlsplit(full).path in ("", "/"):
                full = full.rstrip("/") + "/eSCL"
            found.setdefault(full, self._info(full, f"Scanner eSCL {urlsplit(full).netloc}"))
        return list(found.values())

    def open(self, info: DeviceInfo) -> _EsclDevice:
        channel, path = channel_for_url(info.address.path)
        return _EsclDevice(channel, path, info, "escl")


# -- IPP-over-USB --------------------------------------------------------------------------
#
# Gli apparecchi "senza driver" collegati via USB espongono una o più interfacce della classe
# stampanti (classe 7, sottoclasse 1, protocollo 4): su ciascuna, due canali a blocchi portano
# HTTP tale e quale, con "Host: localhost". Sopra viaggia lo stesso eSCL della rete.

IPP_USB_CLASS = (7, 1, 4)


class _PyUsbStream(ByteStream):
    def __init__(self, usb_core: Any, usb_util: Any, dev: Any, intf: Any) -> None:
        self._core, self._util, self.dev, self.intf = usb_core, usb_util, dev, intf
        self._reattach = False
        number = intf.bInterfaceNumber
        try:
            if dev.is_kernel_driver_active(number):
                dev.detach_kernel_driver(number)
                self._reattach = True
        except (NotImplementedError, usb_core.USBError):
            pass                                   # Windows e macOS: niente driver del kernel da staccare
        try:
            usb_util.claim_interface(dev, number)
            if intf.bAlternateSetting:
                dev.set_interface_altsetting(interface=number, alternate_setting=intf.bAlternateSetting)
        except usb_core.USBError as exc:
            raise DeviceAccessDenied(
                f"interfaccia USB {number} non disponibile ({exc}). Su Linux può tenerla il servizio ipp-usb "
                "(in quel caso lo scanner compare già come eSCL di rete su localhost); su Windows la tiene "
                "il driver di sistema e lo scanner si usa con WIA.", phase="apertura USB") from exc
        direction = usb_util.endpoint_direction
        kind = usb_util.endpoint_type
        self.ep_in = next((e for e in intf if direction(e.bEndpointAddress) == usb_util.ENDPOINT_IN
                           and kind(e.bmAttributes) == usb_util.ENDPOINT_TYPE_BULK), None)
        self.ep_out = next((e for e in intf if direction(e.bEndpointAddress) == usb_util.ENDPOINT_OUT
                            and kind(e.bmAttributes) == usb_util.ENDPOINT_TYPE_BULK), None)
        if self.ep_in is None or self.ep_out is None:
            self.close()
            raise ProtocolError("l'interfaccia IPP-over-USB non ha i due canali a blocchi previsti")
        packet = self.ep_in.wMaxPacketSize or 512
        self._read_size = packet * max(1, 16384 // packet)
        for _ in range(4):                           # svuota eventuali resti di uno scambio precedente
            if not self.read(self._read_size, 0.05):
                break

    def write(self, data: bytes) -> None:
        view = memoryview(data)
        try:
            while view:
                sent = self.ep_out.write(view[:65536], timeout=15000)
                view = view[sent:]
        except self._core.USBError as exc:
            raise DeviceDisconnected(f"scrittura USB non riuscita: {exc}", phase="USB") from exc

    def read(self, size: int, timeout: float) -> bytes:
        try:
            return bytes(self.ep_in.read(self._read_size, timeout=max(1, int(timeout * 1000))))
        except self._core.USBError as exc:
            text = str(exc).lower()
            if isinstance(exc, getattr(self._core, "USBTimeoutError", ())) or "timed out" in text or "timeout" in text:
                return b""
            raise DeviceDisconnected(f"lettura USB non riuscita: {exc}", phase="USB") from exc

    def close(self) -> None:
        number = self.intf.bInterfaceNumber
        try:
            self._util.release_interface(self.dev, number)
            if self._reattach:
                self.dev.attach_kernel_driver(number)
        except Exception:
            pass
        try:
            self._util.dispose_resources(self.dev)
        except Exception:
            pass


class PyUsbBackend:
    """Accesso all'USB con ``pyusb`` (libusb). Sostituibile nelle prove con un oggetto dalla stessa forma."""

    def __init__(self) -> None:
        try:
            import usb.core as usb_core
            import usb.util as usb_util
        except ImportError as exc:
            raise VendorComponentMissing(
                "per gli scanner eSCL via USB serve pyusb (pip install pyusb) con libusb installata") from exc
        self._core, self._util = usb_core, usb_util

    def _candidates(self) -> Iterator[tuple]:
        try:
            devices = list(self._core.find(find_all=True))
        except Exception as exc:                       # libusb assente: NoBackendError
            raise VendorComponentMissing(f"libusb non disponibile: {exc}") from exc
        for dev in devices:
            interfaces = []
            try:
                for cfg in dev:
                    for intf in cfg:
                        if (intf.bInterfaceClass, intf.bInterfaceSubClass, intf.bInterfaceProtocol) == IPP_USB_CLASS:
                            interfaces.append(intf)
            except self._core.USBError:
                continue
            if interfaces:
                yield dev, interfaces

    def _text(self, dev: Any, index: int) -> str:
        try:
            return self._util.get_string(dev, index) or "" if index else ""
        except Exception:
            return ""

    def list_devices(self) -> list:
        """``[(chiave, vendor_id, product_id, produttore, prodotto, seriale)]``."""
        out = []
        for dev, _interfaces in self._candidates():
            serial = self._text(dev, dev.iSerialNumber)
            key = f"{dev.idVendor:04x}:{dev.idProduct:04x}:{serial or f'{dev.bus}-{dev.address}'}"
            out.append((key, dev.idVendor, dev.idProduct, self._text(dev, dev.iManufacturer),
                        self._text(dev, dev.iProduct), serial))
        return out

    def open(self, key: str) -> ByteStream:
        for dev, interfaces in self._candidates():
            serial = self._text(dev, dev.iSerialNumber)
            if key != f"{dev.idVendor:04x}:{dev.idProduct:04x}:{serial or f'{dev.bus}-{dev.address}'}":
                continue
            last: Optional[ScanEngineError] = None
            for intf in interfaces:                    # la prima interfaccia libera
                try:
                    return _PyUsbStream(self._core, self._util, dev, intf)
                except ScanEngineError as exc:
                    last = exc
            raise last or DeviceAccessDenied("nessuna interfaccia IPP-over-USB disponibile")
        raise DeviceDisconnected("scanner USB non più collegato", phase="apertura USB")


class EsclUsbProvider:
    """Scanner eSCL collegati via USB (IPP-over-USB)."""

    family = "escl_usb"

    def __init__(self, options: Mapping[str, Any]) -> None:
        self._backend = options.get("usb_backend")
        self.problems: list = []

    def _usb(self) -> Any:
        if self._backend is None:
            self._backend = PyUsbBackend()
        return self._backend

    def discover(self, timeout: float = 2.0) -> list:
        self.problems = []
        try:
            devices = self._usb().list_devices()
        except VendorComponentMissing as exc:
            self.problems.append(str(exc))
            return []
        out = []
        for key, vid, pid, maker, product, serial in devices:
            label = f"{product or 'Scanner USB'} (USB)"
            addr = DeviceAddress(TransportKind.USB, key, backend="escl_usb")
            ident = DeviceIdentity(vid, pid, maker, product, serial)
            out.append(DeviceInfo(addr, ident, CatalogMatch("escl_usb", product or key, record_id="escl_usb"),
                                  label=label))
        return out

    def open(self, info: DeviceInfo) -> _EsclDevice:
        stream = self._usb().open(info.address.path)
        return _EsclDevice(StreamHttpChannel(stream, "localhost"), "/eSCL", info, "escl_usb")


REGISTRY.register(
    "escl", "eSCL / AirScan in rete", EsclProvider,
    [Provenance("protocollo_pubblico", "eSCL: protocollo di scansione su HTTP e XML",
                "https://wiki.debian.org/eSCL",
                "scritto dalla conoscenza pubblica del protocollo; il documento ufficiale è la Mopria Alliance "
                "eSCL Scan Technical Specification, che si scarica accettando la sua licenza gratuita"),
     Provenance("standard_pubblico", "RFC 6762 e RFC 6763: mDNS e DNS-SD", "https://www.rfc-editor.org/rfc/rfc6762"),
     Provenance("standard_pubblico", "RFC 9110 e RFC 9112: HTTP", "https://www.rfc-editor.org/rfc/rfc9112")],
    status="provato in simulazione, non su apparecchi veri")
REGISTRY.register(
    "escl_usb", "eSCL via USB (IPP-over-USB)", EsclUsbProvider,
    [Provenance("standard_pubblico", "USB-IF, Printer Class: IPP Protocol 1.0 (IPP over USB)",
                "https://www.usb.org/documents",
                "interfacce di classe 7, sottoclasse 1, protocollo 4; HTTP sui canali a blocchi"),
     Provenance("protocollo_pubblico", "eSCL: protocollo di scansione su HTTP e XML", "https://wiki.debian.org/eSCL")],
    status="provato in simulazione, non su apparecchi veri")


# ==========================================================================================
# WSD-Scan (WS-Scan): il servizio di scansione dei "Web Services on Devices"
# ==========================================================================================
#
# Dalla documentazione Microsoft dello schema WS-Scan: il client manda messaggi SOAP 1.2 al
# servizio di scansione dell'apparecchio. GetScannerElements dà descrizione, configurazione e
# stato; CreateScanJob riceve uno ScanTicket e restituisce JobId e JobToken; RetrieveImage
# restituisce l'immagine come allegato MTOM (multipart/related) e va ripetuto finché arriva
# l'errore ClientErrorNoImagesAvailable; CancelJob annulla. Le misure sono in millesimi di pollice.

WSCN_ACTION = NS_WSCN + "/"
WSD_COLOR_MODES = {
    "BlackAndWhite1": (ColorMode.BW, 1),
    "Grayscale8": (ColorMode.GRAY, 8),
    "Grayscale16": (ColorMode.GRAY, 16),
    "RGB24": (ColorMode.COLOR, 8),
    "RGB48": (ColorMode.COLOR, 16),
}
_WSD_FORMAT_ORDER = ("jfif", "png", "dib", "tiff-single-uncompressed", "exif")
_WSD_LOSSLESS_ORDER = ("png", "dib", "tiff-single-uncompressed", "tiff-single-g4", "jfif", "exif")
_WSD_LOSSLESS = ("png", "dib", "tiff-single-uncompressed", "tiff-single-g4")
WSD_STATE_REASONS = {           # motivo dichiarato dallo scanner -> motivo per MediaError
    "MediaJam": "jam",
    "CoverOpen": "cover_open",
    "InterlockOpen": "cover_open",
    "MultipleFeedError": "paper_problem",
}


class WsdFault(ProtocolError):
    """Errore SOAP restituito dal servizio; ``subcode`` è il nome WS-Scan (per esempio ClientErrorJobIdNotFound)."""

    def __init__(self, subcode: str, reason: str) -> None:
        super().__init__(f"lo scanner ha risposto con l'errore {subcode or 'SOAP'}: {reason}".rstrip(": "))
        self.subcode = subcode
        self.reason = reason


def split_multipart(body: bytes, content_type: str) -> list:
    """Parti di una risposta ``multipart/related``: ``[(intestazioni, dati)]``."""
    m = re.search(r'boundary="?([^";]+)"?', content_type, re.I)
    if not m:
        return [({}, body)]
    boundary = b"--" + m.group(1).encode("latin-1")
    parts = []
    for chunk in body.split(boundary)[1:]:
        if chunk[:2] == b"--":
            break
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        elif chunk.startswith(b"\n"):
            chunk = chunk[1:]
        head, sep, data = chunk.partition(b"\r\n\r\n")
        if not sep:
            head, sep, data = chunk.partition(b"\n\n")
        if data.endswith(b"\r\n"):
            data = data[:-2]
        headers = {}
        for line in head.decode("latin-1").splitlines():
            k, s, v = line.partition(":")
            if s:
                headers[k.strip().lower()] = v.strip()
        parts.append((headers, data))
    return parts


class WsdScanClient:
    """Messaggi SOAP verso il servizio di scansione WSD."""

    def __init__(self, channel: HttpChannel, path: str, service_url: str) -> None:
        self.channel, self.path, self.service_url = channel, path, service_url

    def call(self, action: str, body: str, timeout: float = 30.0) -> tuple:
        """Spedisce un'operazione; restituisce ``(corpo SOAP, allegati)``."""
        envelope = _soap_envelope(WSCN_ACTION + action, self.service_url, body)
        resp = self.channel.request("POST", self.path, body=envelope, timeout=timeout,
                                    headers={"Content-Type": "application/soap+xml; charset=utf-8"})
        ctype = resp.header("content-type")
        attachments: list = []
        xml_bytes = resp.body
        if "multipart/" in ctype.lower():
            parts = split_multipart(resp.body, ctype)
            if not parts:
                raise ProtocolError(f"{action}: risposta in più parti vuota")
            xml_bytes = parts[0][1]
            attachments = parts[1:]
        if not xml_bytes.strip():
            if resp.status in (401, 403):
                raise DeviceAccessDenied(f"lo scanner nega l'operazione {action} (HTTP {resp.status})", phase=action)
            raise ProtocolError(f"{action}: risposta HTTP {resp.status} senza contenuto")
        root = _parse_xml(xml_bytes, action)
        body_el = _find(root, "Body")
        fault = _find(body_el, "Fault")
        if fault is not None:
            sub = _text(fault, "Code/Subcode/Value") or _text(fault, "Code/Value")
            raise WsdFault(sub.split(":")[-1], _text(fault, "Reason/Text"))
        if resp.status >= 400:
            raise ProtocolError(f"{action}: risposta HTTP {resp.status} {resp.reason}")
        return body_el, attachments

    def elements(self, *names: str) -> dict:
        wanted = "".join(f"<wscn:Name>wscn:{n}</wscn:Name>" for n in names)
        body, _ = self.call("GetScannerElements", "<wscn:GetScannerElementsRequest><wscn:RequestedElements>"
                            f"{wanted}</wscn:RequestedElements></wscn:GetScannerElementsRequest>")
        out = {}
        for name in names:
            out[name] = _descend(body, name)
        return out


def wsd_get_metadata(xaddr: str, endpoint_address: str, timeout: float = 10.0) -> dict:
    """Interroga l'apparecchio (WS-Transfer Get) e restituisce modello, nome e indirizzo del servizio di scansione."""
    channel, path = channel_for_url(xaddr, timeout)
    envelope = _soap_envelope("http://schemas.xmlsoap.org/ws/2004/09/transfer/Get", endpoint_address or xaddr, "")
    resp = channel.request("POST", path, body=envelope, timeout=timeout,
                           headers={"Content-Type": "application/soap+xml; charset=utf-8"})
    if resp.status != 200:
        raise ProtocolError(f"descrizione del dispositivo WSD: risposta HTTP {resp.status}")
    root = _parse_xml(resp.body, "descrizione WSD")
    service = ""
    for hosted in _descend_all(root, "Hosted"):
        if "ScannerServiceType" in _text(hosted, "Types"):
            service = _text(hosted, "EndpointReference/Address")
            break
    return {"manufacturer": _text(_descend(root, "Manufacturer")), "model": _text(_descend(root, "ModelName")),
            "name": _text(_descend(root, "FriendlyName")), "serial": _text(_descend(root, "SerialNumber")),
            "service": service}


@dataclass
class _WsdSource:
    input: str                  # "Platen", "ADF", "ADFDuplex"
    raw_modes: tuple
    max_w: int                  # millesimi di pollice
    max_h: int


def _wsd_side(el: Optional[ET.Element], prefix: str) -> Optional[dict]:
    if el is None:
        return None
    widths = sorted({_int(w) for w in _findall(el, f"{prefix}Resolutions/Widths/Width") if _int(w) > 0})
    heights = {_int(h) for h in _findall(el, f"{prefix}Resolutions/Heights/Height") if _int(h) > 0}
    both = [w for w in widths if not heights or w in heights] or widths
    modes = [_text(c) for c in _findall(el, f"{prefix}Color/ColorEntry") if _text(c)]
    return {"resolutions": tuple(both) or (75, 100, 150, 200, 300, 600),
            "optical": _int(el, f"{prefix}OpticalResolution/Width") or (max(both) if both else 600),
            "modes": modes or ["RGB24", "Grayscale8", "BlackAndWhite1"],
            "max_w": _int(el, f"{prefix}MaximumSize/Width") or 8500,
            "max_h": _int(el, f"{prefix}MaximumSize/Height") or 11690}


def parse_wsd_configuration(config: Optional[ET.Element], description: Optional[ET.Element],
                            fallback_model: str = "") -> tuple:
    """``(Capabilities, {id: _WsdSource}, formati)`` dall'elemento ScannerConfiguration."""
    formats = tuple(_text(f) for f in _descend_all(_find(config, "DeviceSettings"), "FormatValue") if _text(f))
    lossless = any(f in _WSD_LOSSLESS for f in formats)
    sources: list = []
    details: dict = {}

    def add(sid: str, kind: SourceKind, label: str, side: Optional[dict], input_name: str) -> None:
        if side is None:
            return
        raw = side["modes"]
        delivered = []
        if any(m in raw for m in ("RGB24", "RGB48")):
            delivered.append(ColorMode.COLOR)
        if any(m in raw for m in ("Grayscale8", "Grayscale16", "RGB24", "RGB48")):
            delivered.append(ColorMode.GRAY)
        delivered.append(ColorMode.BW)
        depths = (8, 16) if lossless and "Grayscale16" in raw else (8,)      # 16 bit solo in grigio
        sources.append(SourceCapabilities(
            id=sid, kind=kind, label=label,
            max_width_mm=round(side["max_w"] / 1000.0 * MM_PER_INCH, 2),
            max_height_mm=round(side["max_h"] / 1000.0 * MM_PER_INCH, 2),
            optical_dpi=side["optical"], resolutions=side["resolutions"],
            color_modes=tuple(delivered), bit_depths=depths))
        details[sid] = _WsdSource(input_name, tuple(raw), side["max_w"], side["max_h"])

    add("flatbed", SourceKind.FLATBED, "Piano", _wsd_side(_find(config, "Platen"), "Platen"), "Platen")
    adf = _find(config, "ADF")
    front = _wsd_side(_find(adf, "ADFFront"), "ADF")
    add("adf", SourceKind.ADF, "Alimentatore", front, "ADF")
    if front is not None and _text(adf, "ADFSupportsDuplex").lower() in ("true", "1"):
        add("adf_duplex", SourceKind.ADF_DUPLEX, "Alimentatore fronte/retro", front, "ADFDuplex")
    model = _text(description, "ScannerName") or fallback_model
    return Capabilities(vendor=model.split(" ")[0] if model else "", model=model, sources=tuple(sources),
                        extra={"wsd_formats": formats}), details, formats


def build_wsd_ticket(plan: ScanPlan, src: _WsdSource, fmt: str, color: str, images: int) -> str:
    """Elemento CreateScanJobRequest con lo ScanTicket."""
    def units(mm: float) -> int:
        return int(round(mm / MM_PER_INCH * 1000.0))

    x = min(units(plan.area.left), max(src.max_w - 1, 0))
    y = min(units(plan.area.top), max(src.max_h - 1, 0))
    w = max(min(units(plan.area.width), src.max_w - x), 1)
    h = max(min(units(plan.area.height), src.max_h - y), 1)
    side = (f"<wscn:ScanRegion><wscn:ScanRegionXOffset>{x}</wscn:ScanRegionXOffset>"
            f"<wscn:ScanRegionYOffset>{y}</wscn:ScanRegionYOffset>"
            f"<wscn:ScanRegionWidth>{w}</wscn:ScanRegionWidth>"
            f"<wscn:ScanRegionHeight>{h}</wscn:ScanRegionHeight></wscn:ScanRegion>"
            f"<wscn:ColorProcessing>{color}</wscn:ColorProcessing>"
            f"<wscn:Resolution><wscn:Width>{plan.xres}</wscn:Width><wscn:Height>{plan.yres}</wscn:Height>"
            f"</wscn:Resolution>")
    back = f"<wscn:MediaBack>{side}</wscn:MediaBack>" if src.input == "ADFDuplex" else ""
    quality = "<wscn:CompressionQualityFactor>15</wscn:CompressionQualityFactor>" if fmt in ("jfif", "exif") else ""
    return ("<wscn:CreateScanJobRequest><wscn:ScanTicket>"
            "<wscn:JobDescription><wscn:JobName>Scansione</wscn:JobName>"
            "<wscn:JobOriginatingUserName>scandrivers_pubblici</wscn:JobOriginatingUserName>"
            "</wscn:JobDescription>"
            f"<wscn:DocumentParameters><wscn:Format>{fmt}</wscn:Format>{quality}"
            f"<wscn:ImagesToTransfer>{images}</wscn:ImagesToTransfer>"
            f"<wscn:InputSource>{src.input}</wscn:InputSource>"
            "<wscn:ContentType>Auto</wscn:ContentType>"
            f"<wscn:InputSize><wscn:InputMediaSize><wscn:Width>{x + w}</wscn:Width>"
            f"<wscn:Height>{y + h}</wscn:Height></wscn:InputMediaSize></wscn:InputSize>"
            "<wscn:Scaling><wscn:ScalingWidth>100</wscn:ScalingWidth>"
            "<wscn:ScalingHeight>100</wscn:ScalingHeight></wscn:Scaling>"
            "<wscn:Rotation>0</wscn:Rotation>"
            f"<wscn:MediaSides><wscn:MediaFront>{side}</wscn:MediaFront>{back}</wscn:MediaSides>"
            "</wscn:DocumentParameters></wscn:ScanTicket></wscn:CreateScanJobRequest>")


class _WsdDevice:
    """Uno scanner WSD aperto."""

    family = "wsd"
    accepted_options = ("wsd_format", "wsd_timeout")
    thread = None

    def __init__(self, service_url: str, info: DeviceInfo, model: str = "") -> None:
        self.info = info
        channel, path = channel_for_url(service_url)
        self.client = WsdScanClient(channel, path, service_url)
        el = self.client.elements("ScannerDescription", "ScannerConfiguration")
        self.capabilities, self._sources, self._formats = parse_wsd_configuration(
            el["ScannerConfiguration"], el["ScannerDescription"], model)
        if not self.capabilities.sources:
            raise UnsupportedDevice("lo scanner WSD non dichiara né piano né alimentatore")

    def _format(self, plan: ScanPlan, wanted: Optional[str]) -> str:
        if wanted:
            return wanted
        order = _WSD_LOSSLESS_ORDER if _lossless_needed(plan) else _WSD_FORMAT_ORDER
        if not self._formats:
            return "jfif"
        for f in order:
            if f in self._formats:
                return f
        raise UnsupportedOperation("lo scanner WSD offre solo formati che questo modulo non decodifica "
                                   f"({', '.join(self._formats)})")

    @staticmethod
    def _color(raw: tuple, plan: ScanPlan, fmt: str) -> str:
        lossless = fmt in _WSD_LOSSLESS

        def first(*names: str) -> Optional[str]:
            return next((n for n in names if n in raw), None)

        if plan.color_mode is ColorMode.COLOR:
            return first("RGB24", "RGB48") or raw[0]
        if plan.color_mode is ColorMode.GRAY:
            if plan.bit_depth > 8 and lossless and "Grayscale16" in raw:
                return "Grayscale16"
            return first("Grayscale8", "RGB24", "Grayscale16") or raw[0]
        if lossless and "BlackAndWhite1" in raw:
            return "BlackAndWhite1"
        return first("Grayscale8", "RGB24", "BlackAndWhite1") or raw[0]

    def _check_ready(self) -> None:
        try:
            status = self.client.elements("ScannerStatus")["ScannerStatus"]
        except ScanEngineError:
            return
        reasons = [_text(r) for r in _descend_all(status, "ScannerStateReason")]
        for r in reasons:
            if r in WSD_STATE_REASONS:
                raise _media_error(WSD_STATE_REASONS[r])
        if _text(status, "ScannerState") == "Stopped":
            raise DeviceBusy("lo scanner è fermo e chiede attenzione"
                             + (f" ({', '.join(r for r in reasons if r and r != 'None')})" if reasons else ""))

    def scan(self, plan: ScanPlan, cancel: CancelToken, status: Callable[[str, str], None]) -> Iterator[ScanEvent]:
        _need_numpy()
        src = self._sources[plan.source.id]
        opts = plan.settings.options
        feeder = src.input != "Platen"
        fmt = self._format(plan, opts.get("wsd_format"))
        color = self._color(src.raw_modes, plan, fmt)
        timeout = float(opts.get("wsd_timeout", 120.0))
        limit = plan.settings.max_pages if feeder else 1
        cancel.check()
        self._check_ready()
        ticket = build_wsd_ticket(plan, src, fmt, color, images=(limit or 0))
        log.debug("WSD ScanTicket: %s", ticket)
        try:
            body, _ = self.client.call("CreateScanJob", ticket)
        except WsdFault as exc:
            raise self._fault(exc, feeder, 0) from exc
        job_id, token = _text(_descend(body, "JobId")), _text(_descend(body, "JobToken"))
        if not job_id:
            raise ProtocolError("CreateScanJob: la risposta non contiene il numero del lavoro")
        finished = False

        def cancel_job() -> None:
            try:
                self.client.call("CancelJob", f"<wscn:CancelJobRequest><wscn:JobId>{_xml_escape(job_id)}"
                                              "</wscn:JobId></wscn:CancelJobRequest>", timeout=10.0)
            except ScanEngineError:
                pass

        remove = cancel.on_cancel(cancel_job)
        page = 0
        try:
            while True:
                cancel.check()
                status(SCANNING, f"pagina {page + 1}")
                request = (f"<wscn:RetrieveImageRequest><wscn:JobId>{_xml_escape(job_id)}</wscn:JobId>"
                           f"<wscn:JobToken>{_xml_escape(token)}</wscn:JobToken>"
                           f"<wscn:DocumentDescription><wscn:DocumentName>pagina{page + 1:03d}"
                           "</wscn:DocumentName></wscn:DocumentDescription></wscn:RetrieveImageRequest>")
                try:
                    _body, attachments = self.client.call("RetrieveImage", request, timeout=timeout)
                except WsdFault as exc:
                    finished = True
                    if exc.subcode == "ClientErrorNoImagesAvailable" and page > 0:
                        break
                    cancel.check()
                    raise self._fault(exc, feeder, page) from exc
                data = next((d for h, d in attachments if d), b"")
                if not data:
                    raise ProtocolError("RetrieveImage: la risposta non contiene l'immagine")
                page += 1
                arr = decode_image(data)
                side = "back" if src.input == "ADFDuplex" and page % 2 == 0 else "front"
                yield from _page_events(plan, arr, page, side, encoding=fmt)
                status(PAGE_DONE, f"pagina {page}")
                if limit is not None and page >= limit:
                    finished = True                      # il lavoro chiedeva proprio queste pagine
                    break
        finally:
            remove()
            if not finished:
                cancel_job()

    @staticmethod
    def _fault(exc: WsdFault, feeder: bool, got: int) -> ScanEngineError:
        code = exc.subcode
        if code == "ClientErrorNoImagesAvailable":
            return _media_error("no_paper") if feeder else ProtocolError("lo scanner non ha consegnato l'immagine")
        if code == "ClientErrorJobCancelled":
            return Cancelled("scansione annullata dallo scanner")
        if code in ("ServerErrorNotAcceptingJobs", "ServerErrorTemporaryError"):
            return DeviceBusy("scanner occupato: riprovare fra poco")
        if code in ("ClientErrorFormatNotSupported", "ClientErrorInvalidArgs", "InvalidArgs"):
            return InvalidSettings(f"lo scanner ha rifiutato le impostazioni ({code})")
        return exc

    def close(self) -> None:
        self.client.channel.close()


class WsdProvider:
    """Scanner WSD in rete: trovati con WS-Discovery, oppure indicati con l'indirizzo del servizio."""

    family = "wsd"

    def __init__(self, options: Mapping[str, Any]) -> None:
        self.urls = list(options.get("wsd_urls", ()))
        self.use_discovery = bool(options.get("ws_discovery", True))
        self.target = options.get("wsd_target", ("239.255.255.250", 3702))
        self.problems: list = []

    @staticmethod
    def _info(service: str, label: str, maker: str = "", model: str = "", serial: str = "",
              extra: Optional[dict] = None) -> DeviceInfo:
        addr = DeviceAddress(TransportKind.NET, service, backend="wsd", extra=extra or {})
        ident = DeviceIdentity(manufacturer=maker, product=model or label, serial=serial)
        return DeviceInfo(addr, ident, CatalogMatch("wsd", model or label, record_id="wsd"), label=label)

    def discover(self, timeout: float = 2.0) -> list:
        self.problems = []
        out: dict = {}
        if self.use_discovery:
            try:
                endpoints = wsd_probe(timeout, target=self.target)
            except OSError as exc:
                endpoints = []
                self.problems.append(f"ricerca WS-Discovery non riuscita: {exc}")
            for ep in endpoints:
                meta = None
                for xaddr in ep.xaddrs:
                    if urlsplit(xaddr).hostname and ":" in (urlsplit(xaddr).hostname or "") and len(ep.xaddrs) > 1:
                        continue                         # si preferisce l'indirizzo IPv4, se c'è
                    try:
                        meta = wsd_get_metadata(xaddr, ep.address, timeout=max(timeout, 3.0))
                        break
                    except ScanEngineError as exc:
                        self.problems.append(f"dispositivo WSD {xaddr}: {exc}")
                if not meta or not meta["service"]:
                    continue
                label = meta["name"] or meta["model"] or "Scanner WSD"
                out[meta["service"]] = self._info(meta["service"], f"{label} (WSD)", meta["manufacturer"],
                                                  meta["model"], meta["serial"], {"endpoint": ep.address})
        for url in self.urls:
            out.setdefault(url, self._info(url, f"Scanner WSD {urlsplit(url).netloc}"))
        return list(out.values())

    def open(self, info: DeviceInfo) -> _WsdDevice:
        return _WsdDevice(info.address.path, info, info.identity.product)


REGISTRY.register(
    "wsd", "WSD-Scan (WS-Scan)", WsdProvider,
    [Provenance("standard_pubblico", "Microsoft: Scan Service (WS-Scan) Schema",
                "https://learn.microsoft.com/windows-hardware/drivers/image/scan-service--ws-scan--schema"),
     Provenance("standard_pubblico", "Web Services Dynamic Discovery (WS-Discovery), aprile 2005",
                "http://specs.xmlsoap.org/ws/2005/04/discovery/ws-discovery.pdf",
                "ricerca con Probe e Resolve su UDP 3702"),
     Provenance("standard_pubblico", "Devices Profile for Web Services, febbraio 2006",
                "http://specs.xmlsoap.org/ws/2006/02/devprof/DevicesProfile.pdf",
                "descrizione del dispositivo con WS-Transfer Get"),
     Provenance("standard_pubblico", "W3C: SOAP 1.2, MTOM e XOP", "https://www.w3.org/TR/soap12-mtom/")],
    status="provato in simulazione, non su apparecchi veri")


# ==========================================================================================
# IPP: codifica binaria (RFC 8010) e servizio di scansione IPP Scan (PWG 5100.17)
# ==========================================================================================

IPP_OP_CREATE_JOB = 0x0005
IPP_OP_CANCEL_JOB = 0x0008
IPP_OP_GET_PRINTER_ATTRIBUTES = 0x000B
IPP_OP_GET_NEXT_DOCUMENT_DATA = 0x004A        # PWG 5100.17, tabella delle operazioni

IPP_TAG_OPERATION, IPP_TAG_JOB, IPP_TAG_END, IPP_TAG_PRINTER = 0x01, 0x02, 0x03, 0x04
IPP_INTEGER, IPP_BOOLEAN, IPP_ENUM = 0x21, 0x22, 0x23
IPP_OCTETS, IPP_DATETIME, IPP_RESOLUTION, IPP_RANGE = 0x30, 0x31, 0x32, 0x33
IPP_BEGIN_COLLECTION, IPP_TEXT_LANG, IPP_NAME_LANG, IPP_END_COLLECTION = 0x34, 0x35, 0x36, 0x37
IPP_TEXT, IPP_NAME, IPP_KEYWORD, IPP_URI, IPP_URI_SCHEME = 0x41, 0x42, 0x44, 0x45, 0x46
IPP_CHARSET, IPP_LANGUAGE, IPP_MIME, IPP_MEMBER_NAME = 0x47, 0x48, 0x49, 0x4A

IPP_OK_MAX = 0x00FF
IPP_STATUS_BUSY = 0x0507
IPP_STATUS_NAMES = {
    0x0400: "client-error-bad-request", 0x0401: "client-error-forbidden",
    0x0402: "client-error-not-authenticated", 0x0403: "client-error-not-authorized",
    0x0404: "client-error-not-possible", 0x0406: "client-error-not-found",
    0x040A: "client-error-document-format-not-supported",
    0x040B: "client-error-attributes-or-values-not-supported",
    0x0500: "server-error-internal-error", 0x0501: "server-error-operation-not-supported",
    0x0502: "server-error-service-unavailable", 0x0504: "server-error-device-error",
    0x0506: "server-error-not-accepting-jobs", 0x0507: "server-error-busy",
}


@dataclass(frozen=True)
class IppValue:
    """Un valore con il suo tipo IPP. Per le raccolte ``value`` è un dizionario nome -> IppValue o lista."""

    tag: int
    value: Any


def ipp_kw(v: str) -> IppValue:
    return IppValue(IPP_KEYWORD, v)


def ipp_int(v: int) -> IppValue:
    return IppValue(IPP_INTEGER, v)


def ipp_bool(v: bool) -> IppValue:
    return IppValue(IPP_BOOLEAN, v)


def ipp_res(x: int, y: int) -> IppValue:
    return IppValue(IPP_RESOLUTION, (x, y, 3))          # 3 = punti per pollice


def ipp_collection(members: Mapping[str, Any]) -> IppValue:
    return IppValue(IPP_BEGIN_COLLECTION, dict(members))


def _ipp_value_bytes(v: IppValue) -> bytes:
    tag, value = v.tag, v.value
    if tag in (IPP_INTEGER, IPP_ENUM):
        return struct.pack("!i", int(value))
    if tag == IPP_BOOLEAN:
        return b"\x01" if value else b"\x00"
    if tag == IPP_RESOLUTION:
        return struct.pack("!iib", int(value[0]), int(value[1]), int(value[2]))
    if tag == IPP_RANGE:
        return struct.pack("!ii", int(value[0]), int(value[1]))
    if isinstance(value, bytes):
        return value
    return str(value).encode("utf-8")


def _ipp_encode_attr(name: str, values: Any) -> bytes:
    items = values if isinstance(values, (list, tuple)) else [values]
    out = b""
    for i, v in enumerate(items):
        raw_name = name.encode("utf-8") if i == 0 else b""
        if v.tag == IPP_BEGIN_COLLECTION:
            out += struct.pack("!BH", IPP_BEGIN_COLLECTION, len(raw_name)) + raw_name + b"\x00\x00"
            for member, mv in v.value.items():
                mname = member.encode("utf-8")
                out += struct.pack("!BHH", IPP_MEMBER_NAME, 0, len(mname)) + mname
                out += _ipp_encode_attr("", mv)
            out += struct.pack("!BHH", IPP_END_COLLECTION, 0, 0)
        else:
            data = _ipp_value_bytes(v)
            out += struct.pack("!BH", v.tag, len(raw_name)) + raw_name + struct.pack("!H", len(data)) + data
    return out


def ipp_encode(operation: int, request_id: int, groups: Iterable[tuple], data: bytes = b"",
               version: tuple = (2, 0)) -> bytes:
    """Messaggio IPP: ``groups`` è una lista di ``(etichetta del gruppo, [(nome, valore o lista di valori)])``."""
    out = struct.pack("!BBHI", version[0], version[1], operation, request_id)
    for tag, attrs in groups:
        out += bytes([tag])
        for name, values in attrs:
            out += _ipp_encode_attr(name, values)
    return out + bytes([IPP_TAG_END]) + data


def _ipp_decode_value(tag: int, raw: bytes) -> Any:
    try:
        if tag in (IPP_INTEGER, IPP_ENUM) and len(raw) == 4:
            return struct.unpack("!i", raw)[0]
        if tag == IPP_BOOLEAN and len(raw) == 1:
            return raw != b"\x00"
        if tag == IPP_RESOLUTION and len(raw) == 9:
            return struct.unpack("!iib", raw)
        if tag == IPP_RANGE and len(raw) == 8:
            return struct.unpack("!ii", raw)
        if tag in (IPP_TEXT_LANG, IPP_NAME_LANG) and len(raw) >= 4:
            n = struct.unpack_from("!H", raw, 0)[0]
            m = struct.unpack_from("!H", raw, 2 + n)[0]
            return raw[4 + n:4 + n + m].decode("utf-8", "replace")
        if tag in (IPP_OCTETS, IPP_DATETIME):
            return raw
        if tag < 0x20:
            return None                                  # valori "fuori banda": non supportato, sconosciuto, assente
        return raw.decode("utf-8", "replace")
    except struct.error:
        return raw


def _ipp_collection(tokens: list, i: int) -> tuple:
    coll: dict = {}
    member = ""
    while i < len(tokens):
        tag, _name, raw = tokens[i]
        if tag == IPP_END_COLLECTION:
            return coll, i + 1
        if tag == IPP_MEMBER_NAME:
            member = raw.decode("utf-8", "replace")
            coll.setdefault(member, [])
            i += 1
        elif tag == IPP_BEGIN_COLLECTION:
            sub, i = _ipp_collection(tokens, i + 1)
            coll.setdefault(member, []).append(sub)
        else:
            coll.setdefault(member, []).append(_ipp_decode_value(tag, raw))
            i += 1
    return coll, i


def ipp_decode(message: bytes) -> tuple:
    """``(versione, codice, id, gruppi, dati)``; i gruppi sono ``[(etichetta, {nome: [valori]})]``."""
    if len(message) < 9:
        raise ProtocolError("risposta IPP troppo corta")
    major, minor, code, request_id = struct.unpack_from("!BBHI", message, 0)
    pos = 8
    groups: list = []
    current: Optional[dict] = None
    while pos < len(message):
        tag = message[pos]
        pos += 1
        if tag == IPP_TAG_END:
            return (major, minor), code, request_id, groups, message[pos:]
        if tag < 0x10:                                   # etichetta di gruppo
            current = {}
            groups.append((tag, current))
            continue
        tokens: list = []
        pos -= 1
        while pos < len(message) and message[pos] >= 0x10:     # tutti i valori fino al prossimo gruppo
            t = message[pos]
            if pos + 3 > len(message):
                raise ProtocolError("risposta IPP troncata")
            nlen = struct.unpack_from("!H", message, pos + 1)[0]
            name = message[pos + 3:pos + 3 + nlen].decode("utf-8", "replace")
            p = pos + 3 + nlen
            if p + 2 > len(message):
                raise ProtocolError("risposta IPP troncata")
            vlen = struct.unpack_from("!H", message, p)[0]
            tokens.append((t, name, message[p + 2:p + 2 + vlen]))
            pos = p + 2 + vlen
        if current is None:
            current = {}
            groups.append((0, current))
        i = 0
        attr = ""
        while i < len(tokens):
            t, name, raw = tokens[i]
            if name:
                attr = name
            if t == IPP_BEGIN_COLLECTION:
                coll, i = _ipp_collection(tokens, i + 1)
                current.setdefault(attr, []).append(coll)
            else:
                current.setdefault(attr, []).append(_ipp_decode_value(t, raw))
                i += 1
    raise ProtocolError("risposta IPP senza la fine degli attributi")


def _ipp_group(groups: list, tag: int) -> dict:
    out: dict = {}
    for t, attrs in groups:
        if t == tag:
            out.update(attrs)
    return out


class IppClient:
    def __init__(self, channel: HttpChannel, path: str, printer_uri: str) -> None:
        self.channel, self.path, self.printer_uri = channel, path, printer_uri
        self._next_id = 0

    def request(self, operation: int, op_attrs: Iterable[tuple] = (), job_attrs: Iterable[tuple] = (),
                timeout: float = 30.0) -> tuple:
        self._next_id += 1
        operation_group = [("attributes-charset", IppValue(IPP_CHARSET, "utf-8")),
                           ("attributes-natural-language", IppValue(IPP_LANGUAGE, "en")),
                           ("printer-uri", IppValue(IPP_URI, self.printer_uri))] + list(op_attrs)
        groups = [(IPP_TAG_OPERATION, operation_group)]
        job = list(job_attrs)
        if job:
            groups.append((IPP_TAG_JOB, job))
        resp = self.channel.request("POST", self.path, body=ipp_encode(operation, self._next_id, groups),
                                    headers={"Content-Type": "application/ipp"}, timeout=timeout)
        if resp.status in (401, 403):
            raise DeviceAccessDenied(f"il servizio IPP nega l'accesso (HTTP {resp.status})", phase="IPP")
        if resp.status != 200:
            raise ProtocolError(f"IPP: risposta HTTP {resp.status} {resp.reason}")
        _version, code, _rid, groups_in, data = ipp_decode(resp.body)
        return code, groups_in, data


def _ipp_error(code: int, what: str) -> ScanEngineError:
    name = IPP_STATUS_NAMES.get(code, f"0x{code:04X}")
    if code in (0x0401, 0x0402, 0x0403):
        return DeviceAccessDenied(f"{what}: accesso negato ({name})", phase=what)
    if code in (0x0502, 0x0506, 0x0507):
        return DeviceBusy(f"{what}: scanner occupato ({name})")
    if code in (0x040A, 0x040B, 0x0400):
        return InvalidSettings(f"{what}: lo scanner ha rifiutato le impostazioni ({name})")
    return ProtocolError(f"{what}: lo scanner ha risposto {name}")


_IPP_REASONS = (("media-empty", "no_paper"), ("media-needed", "no_paper"), ("media-jam", "jam"),
                ("cover-open", "cover_open"), ("door-open", "cover_open"), ("interlock-open", "cover_open"))


@dataclass
class _IppSource:
    input: str                 # "platen" o "adf"
    sides: str                 # "one-sided" o "two-sided-long-edge"
    max_w: int                 # centesimi di millimetro
    max_h: int


class _IppScanDevice:
    """Uno scanner che offre il servizio IPP Scan."""

    family = "ipp_scan"
    accepted_options = ("ipp_format", "ipp_timeout")
    thread = None

    def __init__(self, uri: str, info: DeviceInfo) -> None:
        self.info = info
        scheme, host, port, path = split_url(uri)
        self.client = IppClient(TcpHttpChannel(scheme, host, port), path, uri)
        code, groups, _ = self.client.request(IPP_OP_GET_PRINTER_ATTRIBUTES)
        if code > IPP_OK_MAX:
            raise _ipp_error(code, "Get-Printer-Attributes")
        a = _ipp_group(groups, IPP_TAG_PRINTER)
        self._formats = tuple(str(f).lower() for f in a.get("document-format-supported", []))
        self._color_kw = tuple(a.get("input-color-mode-supported", []) or ("color", "monochrome"))
        res = sorted({r[0] for r in a.get("input-resolution-supported", []) if isinstance(r, tuple) and r[0] == r[1]})
        resolutions = tuple(res) or (75, 100, 150, 200, 300, 600)
        regions = (a.get("input-scan-regions-supported") or [{}])[0]

        def upper(name: str, default: int) -> int:
            v = (regions.get(name) or [None])[0] if isinstance(regions, dict) else None
            return int(v[1]) if isinstance(v, tuple) else default

        max_w, max_h = upper("x-dimension", 21590), upper("y-dimension", 29700)
        inputs = a.get("input-source-supported", []) or ["platen"]
        sides = a.get("input-sides-supported", [])
        modes = []
        if any(k.startswith("color") or k == "auto" for k in self._color_kw):
            modes.append(ColorMode.COLOR)
        if any(k.startswith("monochrome") or k.startswith("color") or k == "auto" for k in self._color_kw):
            modes.append(ColorMode.GRAY)
        modes.append(ColorMode.BW)
        sources: list = []
        self._sources: dict = {}

        def add(sid: str, kind: SourceKind, label: str, input_kw: str, sides_kw: str) -> None:
            sources.append(SourceCapabilities(sid, kind, label, round(max_w / 100.0, 2), round(max_h / 100.0, 2),
                                              max(resolutions), resolutions, tuple(modes)))
            self._sources[sid] = _IppSource(input_kw, sides_kw, max_w, max_h)

        if "platen" in inputs:
            add("flatbed", SourceKind.FLATBED, "Piano", "platen", "one-sided")
        if "adf" in inputs:
            add("adf", SourceKind.ADF, "Alimentatore", "adf", "one-sided")
            if any(str(s).startswith("two-sided") for s in sides):
                add("adf_duplex", SourceKind.ADF_DUPLEX, "Alimentatore fronte/retro", "adf", "two-sided-long-edge")
        model = str((a.get("printer-make-and-model") or [""])[0])
        self.capabilities = Capabilities(model.split(" ")[0] if model else "", model, tuple(sources),
                                         extra={"ipp_formats": self._formats})
        if not sources:
            raise UnsupportedDevice("il servizio IPP Scan non dichiara né piano né alimentatore")

    def _color(self, plan: ScanPlan) -> str:
        kws = self._color_kw

        def first(*names: str) -> Optional[str]:
            return next((n for n in names if n in kws), None)

        if plan.color_mode is ColorMode.COLOR:
            return first("color", "color_8", "auto") or kws[0]
        if plan.color_mode is ColorMode.GRAY:
            return first("monochrome", "monochrome_8", "color", "auto") or kws[0]
        return first("monochrome", "monochrome_8", "bi-level", "color", "auto") or kws[0]

    def _media_problem(self) -> Optional[MediaError]:
        try:
            _code, groups, _ = self.client.request(IPP_OP_GET_PRINTER_ATTRIBUTES)
        except ScanEngineError:
            return None
        reasons = " ".join(str(r) for r in _ipp_group(groups, IPP_TAG_PRINTER).get("printer-state-reasons", []))
        for word, reason in _IPP_REASONS:
            if word in reasons:
                return _media_error(reason)
        return None

    def scan(self, plan: ScanPlan, cancel: CancelToken, status: Callable[[str, str], None]) -> Iterator[ScanEvent]:
        _need_numpy()
        src = self._sources[plan.source.id]
        opts = plan.settings.options
        feeder = src.input == "adf"
        timeout = float(opts.get("ipp_timeout", 120.0))
        wanted = opts.get("ipp_format")
        fmt = wanted or next((f for f in ("image/jpeg", "image/png", "image/tiff") if f in self._formats), "image/jpeg")

        def hundredths(mm: float) -> int:
            return int(round(mm * 100.0))

        w = max(min(hundredths(plan.area.width), src.max_w), 1)
        h = max(min(hundredths(plan.area.height), src.max_h), 1)
        x = min(hundredths(plan.area.left), max(src.max_w - w, 0))
        top = min(hundredths(plan.area.top), max(src.max_h - h, 0))
        region = ipp_collection({"x-dimension": ipp_int(w), "x-origin": ipp_int(x),
                                 "y-dimension": ipp_int(h),
                                 # lo standard misura l'origine dall'angolo in basso a sinistra
                                 "y-origin": ipp_int(max(src.max_h - top - h, 0))})
        members = {"input-color-mode": ipp_kw(self._color(plan)),
                   "input-resolution": ipp_res(plan.xres, plan.yres),
                   "input-scan-regions": [region],
                   "input-sides": ipp_kw(src.sides),
                   "input-source": ipp_kw(src.input)}
        user = ("requesting-user-name", IppValue(IPP_NAME, "scandrivers_pubblici"))
        cancel.check()
        code, groups, _ = self.client.request(
            IPP_OP_CREATE_JOB,
            [user, ("job-name", IppValue(IPP_NAME, "Scansione")),
             ("document-format-accepted", [IppValue(IPP_MIME, fmt)])],
            [("input-attributes", ipp_collection(members))])
        if code > IPP_OK_MAX:
            problem = self._media_problem() if feeder else None
            raise problem or _ipp_error(code, "Create-Job")
        job_id = (_ipp_group(groups, IPP_TAG_JOB).get("job-id") or [None])[0]
        if not isinstance(job_id, int):
            raise ProtocolError("Create-Job: la risposta non contiene il numero del lavoro")
        job = ("job-id", ipp_int(job_id))
        finished = False

        def cancel_job() -> None:
            try:
                self.client.request(IPP_OP_CANCEL_JOB, [job, user], timeout=10.0)
            except ScanEngineError:
                pass

        remove = cancel.on_cancel(cancel_job)
        limit = plan.settings.max_pages if feeder else 1
        page = 0
        try:
            while True:
                cancel.check()
                status(SCANNING, f"pagina {page + 1}")
                deadline = time.monotonic() + timeout
                while True:
                    code, groups, data = self.client.request(
                        IPP_OP_GET_NEXT_DOCUMENT_DATA, [job, user, ("document-data-wait", ipp_bool(True))],
                        timeout=timeout)
                    op = _ipp_group(groups, IPP_TAG_OPERATION)
                    last = bool((op.get("last-document") or [False])[0])
                    if data or last or (code > IPP_OK_MAX and code != IPP_STATUS_BUSY):
                        break
                    if time.monotonic() > deadline:
                        raise DeviceTimeout("lo scanner non ha consegnato la pagina in tempo", phase="IPP Scan")
                    pause = (op.get("document-data-get-interval") or [1])[0]
                    if cancel.wait(min(max(float(pause), 0.3), 5.0)):
                        raise Cancelled("operazione annullata")
                cancel.check()
                if code > IPP_OK_MAX and not data:
                    finished = True
                    if page > 0 and code in (0x0404, 0x0406):
                        break                            # lavoro già chiuso: le pagine erano finite
                    problem = self._media_problem() if feeder else None
                    if problem is None and feeder and page == 0 and code in (0x0404, 0x0406):
                        problem = _media_error("no_paper")
                    raise problem or _ipp_error(code, "Get-Next-Document-Data")
                if data:
                    page += 1
                    arr = decode_image(data)
                    side = "back" if src.sides != "one-sided" and page % 2 == 0 else "front"
                    yield from _page_events(plan, arr, page, side, encoding=fmt)
                    status(PAGE_DONE, f"pagina {page}")
                if last:
                    finished = True
                    if page == 0:
                        raise (self._media_problem() or _media_error("no_paper")) if feeder else \
                            ProtocolError("lo scanner ha chiuso il lavoro senza consegnare l'immagine")
                    break
                if limit is not None and page >= limit:
                    break
        finally:
            remove()
            if not finished:
                cancel_job()

    def close(self) -> None:
        self.client.channel.close()


class IppScanProvider:
    """Scanner con il servizio IPP Scan: trovati con mDNS (sottotipo ``_scan``) o indicati per indirizzo."""

    family = "ipp_scan"
    SERVICE_TYPES = ("_scan._sub._ipp._tcp.local", "_scan._sub._ipps._tcp.local")

    def __init__(self, options: Mapping[str, Any]) -> None:
        self.uris = list(options.get("ipp_scan_uris", ()))
        self.use_mdns = bool(options.get("mdns", True))
        self.mdns_target = options.get("mdns_target", ("224.0.0.251", 5353))
        self.problems: list = []

    @staticmethod
    def _info(uri: str, label: str, model: str = "") -> DeviceInfo:
        addr = DeviceAddress(TransportKind.NET, uri, backend="ipp_scan")
        return DeviceInfo(addr, DeviceIdentity(product=model or label),
                          CatalogMatch("ipp_scan", model or label, record_id="ipp_scan"), label=label)

    def discover(self, timeout: float = 2.0) -> list:
        self.problems = []
        out: dict = {}
        if self.use_mdns:
            try:
                services = mdns_browse(self.SERVICE_TYPES, timeout, target=self.mdns_target)
            except OSError as exc:
                services = []
                self.problems.append(f"ricerca mDNS non riuscita: {exc}")
            for svc in services:
                host = _pick_address(svc)
                if not host or not svc.port:
                    continue
                scheme = "ipps" if "_ipps." in svc.type else "ipp"
                rs = svc.txt.get("rs", "ipp/scan").strip("/") or "ipp/scan"
                uri = f"{scheme}://{_host_for_url(host)}:{svc.port}/{rs}"
                model = svc.txt.get("ty", "") or svc.instance.split("._")[0]
                out.setdefault(svc.txt.get("uuid") or uri, self._info(uri, f"{model} (IPP Scan)", model))
        for uri in self.uris:
            out.setdefault(uri, self._info(uri, f"Scanner IPP {urlsplit(uri).netloc}"))
        return list(out.values())

    def open(self, info: DeviceInfo) -> _IppScanDevice:
        return _IppScanDevice(info.address.path, info)


REGISTRY.register(
    "ipp_scan", "IPP Scan", IppScanProvider,
    [Provenance("standard_pubblico", "PWG 5100.17-2014: IPP Scan Service",
                "https://ftp.pwg.org/pub/pwg/candidates/cs-ippscan10-20140918-5100.17.pdf"),
     Provenance("standard_pubblico", "PWG 5100.15-2014: IPP FaxOut Service (attributi input-attributes)",
                "https://ftp.pwg.org/pub/pwg/candidates/cs-ippfaxout10-20140618-5100.15.pdf"),
     Provenance("standard_pubblico", "RFC 8010 e RFC 8011: IPP/1.1, codifica e modello",
                "https://www.rfc-editor.org/rfc/rfc8010")],
    status="sperimentale: provato solo in simulazione; lo standard è poco diffuso sugli apparecchi")


# ==========================================================================================
# macOS: ImageCaptureCore (l'interfaccia di sistema, l'equivalente Mac di WIA)
# ==========================================================================================
#
# Dalla documentazione Apple: ICDeviceBrowser trova gli scanner; ICScannerDevice si apre con
# requestOpenSession, si sceglie l'unità (piano, alimentatore) con requestSelectFunctionalUnit:,
# si impostano risoluzione, tipo di pixel e area sull'unità scelta e si avvia con requestScan; le
# pagine arrivano al delegato come file. Serve il pacchetto pyobjc-framework-ImageCaptureCore.
# NON PROVATO: questo ambiente non è un Mac. Va verificato su macOS prima dell'uso (guida, passo 8).

_ICA_CACHE: dict = {}


def _ica() -> dict:
    """Carica pyobjc e definisce i delegati (una volta sola)."""
    if _ICA_CACHE:
        return _ICA_CACHE
    if sys.platform != "darwin":
        raise UnsupportedOperation("ImageCaptureCore esiste solo su macOS")
    try:
        import Foundation
        import ImageCaptureCore as ICC
        import objc
    except ImportError as exc:
        raise VendorComponentMissing(
            "per gli scanner di macOS serve pyobjc: pip install pyobjc-framework-ImageCaptureCore") from exc

    def protocols(*names: str) -> list:
        # Con il protocollo dichiarato pyobjc usa le firme esatte dei metodi (per esempio i parametri BOOL).
        found = []
        for n in names:
            try:
                found.append(objc.protocolNamed(n))
            except Exception:
                pass
        return found

    class _BrowserDelegate(Foundation.NSObject, protocols=protocols("ICDeviceBrowserDelegate")):
        def init(self):
            self = objc.super(_BrowserDelegate, self).init()
            if self is not None:
                self.devices = []
            return self

        def deviceBrowser_didAddDevice_moreComing_(self, browser, device, more):
            self.devices.append(device)

        def deviceBrowser_didRemoveDevice_moreGoing_(self, browser, device, more):
            if device in self.devices:
                self.devices.remove(device)

    class _DeviceDelegate(Foundation.NSObject, protocols=protocols("ICScannerDeviceDelegate")):
        def init(self):
            self = objc.super(_DeviceDelegate, self).init()
            if self is not None:
                self.opened = False
                self.ready = False
                self.selected = False
                self.done = False
                self.error = None
                self.urls = []
            return self

        def didRemoveDevice_(self, device):
            self.error = "scanner scollegato"
            self.done = True

        def device_didOpenSessionWithError_(self, device, error):
            self.opened = True
            if error is not None:
                self.error = str(error.localizedDescription())

        def deviceDidBecomeReady_(self, device):
            self.ready = True

        def device_didCloseSessionWithError_(self, device, error):
            self.opened = False

        def device_didEncounterError_(self, device, error):
            if error is not None:
                self.error = str(error.localizedDescription())

        def device_didReceiveStatusInformation_(self, device, status):
            pass

        def deviceDidChangeName_(self, device):
            pass

        def scannerDeviceDidBecomeAvailable_(self, device):
            pass

        def scannerDevice_didSelectFunctionalUnit_error_(self, device, unit, error):
            self.selected = True
            if error is not None:
                self.error = str(error.localizedDescription())

        def scannerDevice_didScanToURL_(self, device, url):
            self.urls.append(str(url.path()))

        def scannerDevice_didCompleteOverviewScanWithError_(self, device, error):
            pass

        def scannerDevice_didCompleteScanWithError_(self, device, error):
            if error is not None:
                self.error = str(error.localizedDescription())
            self.done = True

    _ICA_CACHE.update(Foundation=Foundation, ICC=ICC, objc=objc,
                      BrowserDelegate=_BrowserDelegate, DeviceDelegate=_DeviceDelegate)
    return _ICA_CACHE


def _ica_pump(condition: Callable[[], bool], timeout: float, cancel: Optional[CancelToken] = None) -> bool:
    """Fa girare il ciclo di eventi del thread finché la condizione è vera o scade il tempo.

    I delegati di ImageCaptureCore sono chiamati dal ciclo di eventi: in un programma a riga di comando
    è questo; in un programma con interfaccia grafica Cocoa è quello principale, che gira già.
    """
    F = _ica()["Foundation"]
    deadline = time.monotonic() + timeout
    loop = F.NSRunLoop.currentRunLoop()
    while not condition():
        if cancel is not None:
            cancel.check()
        if time.monotonic() > deadline:
            return False
        loop.runMode_beforeDate_(F.NSDefaultRunLoopMode, F.NSDate.dateWithTimeIntervalSinceNow_(0.1))
    return True


def _index_set(index_set: Any, limit: int = 4096) -> list:
    F = _ica()["Foundation"]
    out = []
    i = index_set.firstIndex()
    while i != F.NSNotFound and len(out) < limit:
        out.append(int(i))
        i = index_set.indexGreaterThanIndex_(i)
    return out


class _IcaDevice:
    """Uno scanner di macOS aperto."""

    family = "ica"
    accepted_options = ("ica_timeout",)

    def __init__(self, device: Any, info: DeviceInfo) -> None:
        ica = _ica()
        self.ICC, self.F = ica["ICC"], ica["Foundation"]
        self.info = info
        self.thread = threading.get_ident()
        self.device = device
        self.delegate = ica["DeviceDelegate"].alloc().init()
        device.setDelegate_(self.delegate)
        device.requestOpenSession()
        if not _ica_pump(lambda: self.delegate.ready or self.delegate.error is not None, 30.0):
            raise DeviceTimeout("lo scanner non ha aperto la sessione in tempo", phase="apertura")
        if self.delegate.error:
            raise DeviceAccessDenied(f"apertura dello scanner non riuscita: {self.delegate.error}", phase="apertura")
        self._units: dict = {}
        sources: list = []
        ICC = self.ICC
        names = ((ICC.ICScannerFunctionalUnitTypeFlatbed, "flatbed", SourceKind.FLATBED, "Piano"),
                 (ICC.ICScannerFunctionalUnitTypeDocumentFeeder, "adf", SourceKind.ADF, "Alimentatore"))
        available = [int(t) for t in (device.availableFunctionalUnitTypes() or [])]
        for unit_type, sid, kind, label in names:
            if int(unit_type) not in available:
                continue
            unit = self._select(unit_type)
            unit.setMeasurementUnit_(ICC.ICScannerMeasurementUnitInches)
            size = unit.physicalSize()
            res = _index_set(unit.supportedResolutions())
            if len(res) > 64:
                res = _index_set(unit.preferredResolutions()) or res
            depths = _index_set(unit.supportedBitDepths())
            modes = (ColorMode.COLOR, ColorMode.GRAY, ColorMode.BW)
            src = SourceCapabilities(sid, kind, label, round(float(size.width) * MM_PER_INCH, 2),
                                     round(float(size.height) * MM_PER_INCH, 2), max(res or [300]),
                                     tuple(res) or (75, 150, 300, 600), modes,
                                     (8, 16) if 16 in depths else (8,))
            sources.append(src)
            self._units[sid] = (unit_type, False)
            if kind is SourceKind.ADF and bool(unit.supportsDuplexScanning()):
                sources.append(replace(src, id="adf_duplex", kind=SourceKind.ADF_DUPLEX,
                                       label="Alimentatore fronte/retro"))
                self._units["adf_duplex"] = (unit_type, True)
        name = str(device.name() or info.label)
        self.capabilities = Capabilities(name.split(" ")[0], name, tuple(sources))
        if not sources:
            raise UnsupportedDevice("lo scanner non dichiara né piano né alimentatore")

    def _select(self, unit_type: Any) -> Any:
        current = self.device.selectedFunctionalUnit()
        if current is not None and int(current.type()) == int(unit_type):
            return current
        self.delegate.selected = False
        self.delegate.error = None
        self.device.requestSelectFunctionalUnit_(unit_type)
        if not _ica_pump(lambda: self.delegate.selected, 30.0):
            raise DeviceTimeout("lo scanner non ha risposto alla scelta della sorgente", phase="sorgente")
        if self.delegate.error:
            raise ProtocolError(f"scelta della sorgente non riuscita: {self.delegate.error}")
        return self.device.selectedFunctionalUnit()

    def scan(self, plan: ScanPlan, cancel: CancelToken, status: Callable[[str, str], None]) -> Iterator[ScanEvent]:
        _need_numpy()
        ICC, F = self.ICC, self.F
        unit_type, duplex = self._units[plan.source.id]
        unit = self._select(unit_type)
        feeder = plan.source.kind.is_feeder
        unit.setMeasurementUnit_(ICC.ICScannerMeasurementUnitInches)
        unit.setResolution_(plan.xres)
        unit.setBitDepth_(ICC.ICScannerBitDepth16Bits if plan.bit_depth > 8 else
                          (ICC.ICScannerBitDepth1Bit if plan.color_mode is ColorMode.BW
                           and 1 in _index_set(unit.supportedBitDepths()) else ICC.ICScannerBitDepth8Bits))
        unit.setPixelDataType_({ColorMode.COLOR: ICC.ICScannerPixelDataTypeRGB,
                                ColorMode.GRAY: ICC.ICScannerPixelDataTypeGray,
                                ColorMode.BW: ICC.ICScannerPixelDataTypeBW}[plan.color_mode])
        a = plan.area
        unit.setScanArea_(F.NSMakeRect(a.left / MM_PER_INCH, a.top / MM_PER_INCH,
                                       a.width / MM_PER_INCH, a.height / MM_PER_INCH))
        if feeder:
            unit.setDuplexScanningEnabled_(bool(duplex))
        folder = tempfile.mkdtemp(prefix="scandrivers_ica_")
        dev, d = self.device, self.delegate
        dev.setTransferMode_(ICC.ICScannerTransferModeFileBased)
        dev.setDownloadsDirectory_(F.NSURL.fileURLWithPath_(folder))
        dev.setDocumentName_("pagina")
        dev.setDocumentUTI_("public.tiff")
        d.urls, d.done, d.error = [], False, None
        timeout = float(plan.settings.options.get("ica_timeout", 300.0))
        limit = plan.settings.max_pages if feeder else 1
        remove = cancel.on_cancel(lambda: dev.cancelScan())
        page = 0
        try:
            status(SCANNING, "pagina 1")
            dev.requestScan()
            taken = 0
            while True:
                if not _ica_pump(lambda: d.done or len(d.urls) > taken, timeout, cancel):
                    raise DeviceTimeout("lo scanner non ha consegnato la pagina in tempo", phase="scansione")
                while taken < len(d.urls):
                    path = d.urls[taken]
                    taken += 1
                    with open(path, "rb") as fh:
                        arr = decode_image(fh.read())
                    page += 1
                    side = "back" if duplex and page % 2 == 0 else "front"
                    yield from _page_events(plan, arr, page, side, encoding="image/tiff")
                    status(PAGE_DONE, f"pagina {page}")
                    if limit is not None and page >= limit:
                        if not d.done:
                            dev.cancelScan()
                        return
                if d.done:
                    break
            if d.error and page == 0:
                if feeder:
                    raise MediaError(f"alimentatore: {d.error}", reason="no_paper")
                raise ProtocolError(f"scansione non riuscita: {d.error}")
            if page == 0:
                raise _media_error("no_paper") if feeder else ProtocolError("lo scanner non ha consegnato l'immagine")
        finally:
            remove()
            for name in os.listdir(folder):
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass
            try:
                os.rmdir(folder)
            except OSError:
                pass

    def close(self) -> None:
        try:
            self.device.requestCloseSession()
            _ica_pump(lambda: not self.delegate.opened, 3.0)
        except Exception:
            pass


class IcaProvider:
    """Scanner visti da macOS (USB, rete, condivisi), con i driver di Apple o del produttore."""

    family = "ica"

    def __init__(self, options: Mapping[str, Any]) -> None:
        self._devices: dict = {}
        self._browser = None
        self._delegate = None
        self.problems: list = []

    def discover(self, timeout: float = 2.0) -> list:
        self.problems = []
        try:
            ica = _ica()
        except (UnsupportedOperation, VendorComponentMissing) as exc:
            if sys.platform == "darwin":
                self.problems.append(str(exc))
            return []
        ICC = ica["ICC"]
        if self._browser is None:
            self._delegate = ica["BrowserDelegate"].alloc().init()
            self._browser = ICC.ICDeviceBrowser.alloc().init()
            self._browser.setDelegate_(self._delegate)
            mask = (ICC.ICDeviceTypeMaskScanner | ICC.ICDeviceLocationTypeMaskLocal
                    | ICC.ICDeviceLocationTypeMaskShared | ICC.ICDeviceLocationTypeMaskBonjour
                    | ICC.ICDeviceLocationTypeMaskBluetooth)
            self._browser.setBrowsedDeviceTypeMask_(mask)
            self._browser.start()
        _ica_pump(lambda: False, timeout)
        out = []
        self._devices = {}
        for dev in list(self._delegate.devices):
            name = str(dev.name() or "Scanner")
            key = str(dev.UUIDString() or name)
            self._devices[key] = dev
            addr = DeviceAddress(TransportKind.SYSTEM, key, backend="ica")
            out.append(DeviceInfo(addr, DeviceIdentity(product=name), CatalogMatch("ica", name, record_id="ica"),
                                  label=f"{name} (macOS)"))
        return out

    def open(self, info: DeviceInfo) -> _IcaDevice:
        dev = self._devices.get(info.address.path)
        if dev is None:
            self.discover(2.0)
            dev = self._devices.get(info.address.path)
        if dev is None:
            raise UnsupportedDevice("scanner non più presente")
        return _IcaDevice(dev, info)


REGISTRY.register(
    "ica", "macOS ImageCaptureCore", IcaProvider,
    [Provenance("api_di_sistema", "Apple: ImageCaptureCore (ICDeviceBrowser, ICScannerDevice)",
                "https://developer.apple.com/documentation/imagecapturecore")],
    status="NON PROVATO: scritto dalla documentazione Apple, da verificare su un Mac")


# ==========================================================================================
# Engine e Scanner (stessa forma di scanengine_lite)
# ==========================================================================================


class Scanner:
    """Uno scanner aperto. Le operazioni sono serializzate."""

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
        owner = getattr(self.device, "thread", None)
        if owner is not None and owner != threading.get_ident():
            raise UnsupportedOperation(
                "questo scanner è stato aperto in un altro thread: gli scanner di sistema vanno usati nel "
                "thread che li ha aperti. Fare ricerca, apertura e scansione nello stesso thread di lavoro.")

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
        """Scansione su file. TIFF e PDF: un file con tutte le pagine; PNG e JPEG: un file per pagina
        (``nome.png``, ``nome_002.png``, ...). Restituisce i percorsi scritti."""
        result = self.scan(settings, cancel=cancel, on_event=on_event)
        return save_pages(result.pages, path, format=format, **writer_options)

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


def _module_available(name: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


class Engine:
    """Trova gli scanner con i driver del registro e li apre.

    ``families``: nomi dei driver da usare; ``None`` = tutti quelli adatti a questo sistema (eSCL, WSD,
    IPP Scan sempre; eSCL via USB se c'è ``pyusb``; ImageCaptureCore su macOS; più quelli aggiunti con
    :func:`register_driver`).
    ``escl_urls``, ``wsd_urls``, ``ipp_scan_uris``: scanner indicati per indirizzo, oltre a quelli trovati.
    ``mdns``, ``ws_discovery``: ``False`` per non cercare in rete.
    ``discovery_timeout``: secondi di attesa delle risposte in rete.
    Altre opzioni (per le prove): ``mdns_target``, ``wsd_target``, ``usb_backend``, ``probe_ipp_usb_daemon``.
    """

    def __init__(self, *, families: Optional[Iterable[str]] = None, escl_urls: Iterable[str] = (),
                 wsd_urls: Iterable[str] = (), ipp_scan_uris: Iterable[str] = (), mdns: bool = True,
                 ws_discovery: bool = True, discovery_timeout: float = 2.0,
                 status_callback: Optional[StatusCallback] = None,
                 registry: Optional[DriverRegistry] = None, **options: Any) -> None:
        self.registry = registry or REGISTRY
        self.options = dict(options, escl_urls=list(escl_urls), wsd_urls=list(wsd_urls),
                            ipp_scan_uris=list(ipp_scan_uris), mdns=mdns, ws_discovery=ws_discovery)
        if families is None:
            chosen = []
            for name in self.registry.names():
                if name == "ica" and sys.platform != "darwin":
                    continue
                if name == "escl_usb" and "usb_backend" not in options and not _module_available("usb"):
                    continue
                chosen.append(name)
        else:
            chosen = list(families)
        self.families = chosen
        self.discovery_timeout = discovery_timeout
        self.status_callback = status_callback
        self.problems: list = []                  # avvisi dell'ultima ricerca
        self._providers: dict = {}
        self._known: dict = {}
        self._lock = threading.Lock()
        self._open: list = []

    def _provider(self, family: str) -> Any:
        prov = self._providers.get(family)
        if prov is None:
            prov = self.registry.get(family).factory(self.options)
            self._providers[family] = prov
        return prov

    def discover(self) -> list:
        """Scanner disponibili, di tutte le famiglie attive. Le ricerche in rete girano insieme."""
        self.problems = []
        results: dict = {}
        errors: dict = {}

        def run(family: str) -> None:
            try:
                prov = self._provider(family)
                results[family] = prov.discover(self.discovery_timeout)
                errors[family] = list(getattr(prov, "problems", []))
            except ScanEngineError as exc:
                results[family], errors[family] = [], [f"{family}: {exc}"]
            except Exception as exc:  # pragma: no cover - un driver difettoso non deve fermare gli altri
                log.exception("ricerca %s non riuscita", family)
                results[family], errors[family] = [], [f"{family}: {exc}"]

        threads = []
        for family in self.families:
            if family == "ica":                     # il ciclo di eventi di macOS va fatto girare qui
                continue
            t = threading.Thread(target=run, args=(family,), daemon=True, name=f"ricerca-{family}")
            t.start()
            threads.append(t)
        if "ica" in self.families:
            run("ica")
        for t in threads:
            t.join(self.discovery_timeout + 20.0)
        found: list = []
        for family in self.families:
            found.extend(results.get(family, []))
            self.problems.extend(errors.get(family, []))
        with self._lock:
            self._known = {d.id: d for d in found}
        return found

    def _resolve(self, device: Union[DeviceInfo, str]) -> DeviceInfo:
        if not isinstance(device, str):
            return device
        with self._lock:
            known = dict(self._known)
        if device in known:
            return known[device]
        m = re.match(r"(net|usb|system):([a-z_0-9]+):(.+)$", device)
        if m and m.group(2) in self.registry.names():
            addr = DeviceAddress(TransportKind(m.group(1)), m.group(3), backend=m.group(2))   # id salvato: niente ricerca
            return DeviceInfo(addr, DeviceIdentity(), CatalogMatch(m.group(2), "", record_id=m.group(2)),
                              label=m.group(3))
        devices = self.discover()
        for d in devices:
            if d.id == device or d.address.path == device:
                return d
        text = device.lower()
        for d in devices:
            if text and text in d.describe().lower():
                return d
        raise UnsupportedDevice(f"dispositivo '{device}' non trovato")

    def open(self, device: Union[DeviceInfo, str], *, cancel: Optional[CancelToken] = None,
             status_callback: Optional[StatusCallback] = None) -> Scanner:
        """Apre un dispositivo (``DeviceInfo``, ``.id`` salvato, indirizzo o parte del nome)."""
        info = self._resolve(device)
        if cancel is not None:
            cancel.check()
        family = info.address.backend or (info.match.family if info.match else "")
        dev = self._provider(family).open(info)
        scanner = Scanner(self, info, dev, status_callback or self.status_callback)
        with self._lock:
            self._open.append(scanner)
        return scanner

    def open_url(self, url: str, family: str = "escl") -> Scanner:
        """Apre uno scanner di rete dal suo indirizzo, senza ricerca (``family``: escl, wsd, ipp_scan)."""
        return self.open(f"net:{family}:{url}")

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

    def implemented_families(self) -> list:
        return list(self.families)


class CombinedEngine:
    """Più motori dietro una sola interfaccia: per esempio quello di ``scanengine_lite`` (WIA, TWAIN,
    file) e quello di questo modulo. ``discover`` unisce gli elenchi, ``open`` manda al motore giusto."""

    def __init__(self, *engines: Any) -> None:
        self.engines = list(engines)
        self.problems: list = []
        self._owner: dict = {}

    def discover(self) -> list:
        found: list = []
        self.problems = []
        self._owner = {}
        for engine in self.engines:
            for dev in engine.discover():
                self._owner[dev.id] = engine
                found.append(dev)
            self.problems.extend(getattr(engine, "problems", []))
        return found

    def open(self, device: Any, **kwargs: Any) -> Any:
        key = device if isinstance(device, str) else getattr(device, "id", None)
        if key not in self._owner and isinstance(device, str):
            self.discover()
        owner = self._owner.get(key)
        if owner is not None:
            return owner.open(device, **kwargs)
        last: Optional[Exception] = None
        for engine in self.engines:
            try:
                return engine.open(device, **kwargs)
            except Exception as exc:            # ogni motore ha i suoi tipi di errore
                last = exc
        raise last or UnsupportedDevice(f"dispositivo '{device}' non trovato")

    def close(self) -> None:
        for engine in self.engines:
            engine.close()

    def __enter__(self) -> "CombinedEngine":
        return self

    def __exit__(self, *exc: Any) -> bool:
        self.close()
        return False


# ==========================================================================================
# Salvataggio su file
# ==========================================================================================

_FORMAT_BY_SUFFIX = {".tif": "tiff", ".tiff": "tiff", ".pdf": "pdf", ".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}


def save_pages(pages: Iterable[Any], path: Union[str, Path], *, format: Optional[str] = None,
               jpeg_quality: int = 85) -> list:
    """Scrive le pagine: TIFF e PDF in un file solo, PNG e JPEG uno per pagina. Restituisce i percorsi."""
    _pil()
    path = Path(path)
    fmt = (format or _FORMAT_BY_SUFFIX.get(path.suffix.lower(), "")).lower()
    if fmt not in ("tiff", "pdf", "png", "jpeg"):
        raise InvalidSettings(f"formato di file non riconosciuto: '{path.suffix or format}' (tiff, pdf, png, jpeg)")
    images = []
    for page in pages:
        im = page.to_pil()
        f = page.format
        images.append((im, (float(f.xres), float(f.yres))))
    if not images:
        return []
    if fmt in ("tiff", "pdf"):
        first, dpi = images[0]
        rest = [im for im, _ in images[1:]]
        if fmt == "pdf":
            first = first if first.mode in ("1", "L", "RGB") else first.convert("RGB")
            rest = [im if im.mode in ("1", "L", "RGB") else im.convert("RGB") for im in rest]
            first.save(path, "PDF", save_all=True, append_images=rest, resolution=dpi[0])
        else:
            compression = "group4" if all(im.mode == "1" for im, _ in images) else "tiff_lzw"
            first.save(path, "TIFF", save_all=True, append_images=rest, dpi=dpi, compression=compression)
        return [str(path)]
    written = []
    for i, (im, dpi) in enumerate(images, 1):
        target = path if i == 1 else path.with_name(f"{path.stem}_{i:03d}{path.suffix}")
        if fmt == "jpeg":
            if im.mode not in ("L", "RGB"):
                im = im.convert("L" if im.mode in ("1", "I;16") else "RGB")
            im.save(target, "JPEG", quality=jpeg_quality, dpi=dpi)
        else:
            im.save(target, "PNG", dpi=dpi)
        written.append(str(target))
    return written


# ==========================================================================================
# Elaborazione dell'immagine dopo la lettura (codice proprio: nessun protocollo di terzi)
# ==========================================================================================


def _gray8(arr):
    """Grigio a 8 bit in due dimensioni, da qualunque pagina (anche bianco e nero 0/1 e 16 bit)."""
    _need_numpy()
    a = np.asarray(arr)
    if a.ndim == 2:
        a = a[:, :, None]
    g = gray_from_color(a)[:, :, 0]
    if g.dtype == np.uint16:
        return (g >> 8).astype(np.uint8)
    if g.size and int(g.max()) <= 1:
        return (g * 255).astype(np.uint8)
    return g.astype(np.uint8)


def _background_level(g) -> int:
    """Livello dello sfondo (la carta): la moda dei valori chiari, stimata sul bordo e sull'insieme."""
    hist = np.bincount(g.ravel(), minlength=256)
    upper = hist[128:]
    return int(128 + int(np.argmax(upper))) if upper.sum() > hist.sum() * 0.2 else int(np.argmax(hist))


def _ink_mask(g, contrast: int = 48):
    bg = _background_level(g)
    return g < max(bg - contrast, 0) if bg >= 128 else g > min(bg + contrast, 255)


def is_blank(arr, *, ink_fraction: float = 0.002, margin: float = 0.04, contrast: int = 48) -> bool:
    """Vero se la pagina è vuota: meno di ``ink_fraction`` dei pixel si stacca dallo sfondo.

    ``margin`` esclude una cornice (in frazione del lato), dove cadono ombre e bordi del foglio.
    """
    g = _gray8(arr)
    h, w = g.shape
    my, mx = int(h * margin), int(w * margin)
    core = g[my:h - my or None, mx:w - mx or None]
    if core.size == 0:
        return True
    return float(_ink_mask(core, contrast).mean()) < ink_fraction


def auto_crop(arr, *, contrast: int = 40, min_fraction: float = 0.004, pad_px: int = 0):
    """Ritaglia il bordo uniforme intorno al contenuto. Una riga o una colonna conta come contenuto
    se più di ``min_fraction`` dei suoi pixel si stacca dal colore del bordo. Restituisce una vista."""
    _need_numpy()
    a = np.asarray(arr)
    g = _gray8(a)
    h, w = g.shape
    if h < 8 or w < 8:
        return a
    edge = np.concatenate([g[0], g[-1], g[:, 0], g[:, -1]])
    bg = int(np.median(edge))
    mask = np.abs(g.astype(np.int16) - bg) > contrast
    rows = np.flatnonzero(mask.mean(axis=1) > min_fraction)
    cols = np.flatnonzero(mask.mean(axis=0) > min_fraction)
    if rows.size == 0 or cols.size == 0:
        return a
    top, bottom = max(int(rows[0]) - pad_px, 0), min(int(rows[-1]) + 1 + pad_px, h)
    left, right = max(int(cols[0]) - pad_px, 0), min(int(cols[-1]) + 1 + pad_px, w)
    return a[top:bottom, left:right]


def _profile_score(mask_img, angle: float) -> float:
    """Quanto sono nette le righe di testo dopo una rotazione: varianza dei conteggi per riga."""
    Image = _pil()
    rotated = mask_img.rotate(angle, resample=Image.NEAREST, expand=False, fillcolor=0)
    sums = np.asarray(rotated, dtype=np.uint8).sum(axis=1, dtype=np.int64).astype(np.float64)
    diff = np.diff(sums)
    return float((diff * diff).sum())


def estimate_skew(arr, *, max_angle: float = 6.0, step: float = 0.1) -> float:
    """Angolo (in gradi, antiorario) di cui ruotare la pagina per raddrizzare le righe.

    Metodo dei profili: si cerca la rotazione che rende più netti i conteggi di inchiostro per riga,
    prima a passi larghi e poi fini, su una copia rimpicciolita. Restituisce 0.0 se non c'è testo.
    """
    Image = _pil()
    g = _gray8(arr)
    mask = _ink_mask(g)
    if float(mask.mean()) < 0.001:
        return 0.0
    img = Image.fromarray(mask.astype(np.uint8) * 255)
    scale = 800.0 / max(img.size)
    if scale < 1.0:
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.BILINEAR)
        img = img.point(lambda v: 1 if v > 48 else 0)
    else:
        img = img.point(lambda v: 1 if v else 0)
    coarse = 0.5
    angles = np.arange(-max_angle, max_angle + 1e-9, coarse)
    best = max(angles, key=lambda a: _profile_score(img, float(a)))
    fine = np.arange(best - coarse, best + coarse + 1e-9, step)
    best = max(fine, key=lambda a: _profile_score(img, float(a)))
    flat = _profile_score(img, 0.0)
    if _profile_score(img, float(best)) < flat * 1.02:      # nessun guadagno apprezzabile: si lascia com'è
        return 0.0
    return round(float(best), 2)


def deskew(arr, angle: Optional[float] = None, *, max_angle: float = 6.0):
    """Raddrizza la pagina (stima l'angolo se non è dato). Stessa forma e stesso tipo dell'ingresso."""
    Image = _pil()
    a = np.asarray(arr)
    if a.ndim == 2:
        a = a[:, :, None]
    if angle is None:
        angle = estimate_skew(a, max_angle=max_angle)
    if abs(angle) < 0.05:
        return a
    binary = a.dtype == np.uint8 and a.size and int(a.max()) <= 1
    g = _gray8(a)
    fill = _background_level(g)
    out = []
    for c in range(a.shape[2]):
        plane = a[:, :, c]
        if a.dtype == np.uint16:
            im = Image.fromarray(plane.astype(np.int32), "I")
            fill_c = fill * 257
        else:
            im = Image.fromarray((plane * 255).astype(np.uint8) if binary else plane)
            fill_c = fill
        im = im.rotate(angle, resample=Image.BICUBIC if not binary else Image.NEAREST, expand=False,
                       fillcolor=fill_c)
        r = np.asarray(im)
        if a.dtype == np.uint16:
            r = np.clip(r, 0, 65535).astype(np.uint16)
        elif binary:
            r = (r >= 128).astype(np.uint8)
        out.append(r)
    return np.ascontiguousarray(np.stack(out, axis=2))


def clean_pages(pages: Iterable[Any], *, drop_blank: bool = True, straighten: bool = False,
                crop: bool = False) -> Iterator[Page]:
    """Filtro sulle pagine di una scansione: toglie le vuote, raddrizza, ritaglia (in quest'ordine).

    Si usa così: ``for page in clean_pages(scanner.iter_pages(settings), straighten=True): ...``
    Funziona anche con le pagine di ``scanengine_lite``.
    """
    number = 0
    for page in pages:
        arr = page.to_array()
        if drop_blank and is_blank(arr):
            continue
        if straighten:
            arr = deskew(arr)
        if crop:
            arr = np.ascontiguousarray(auto_crop(arr))
        number += 1
        fmt = replace(page.format, width=int(arr.shape[1]), height=int(arr.shape[0]), page=number) \
            if hasattr(page.format, "__dataclass_fields__") else page.format
        yield Page(format=fmt, pixels=arr, complete=getattr(page, "complete", True))


# ==========================================================================================
# Lettore di catture USB (file pcap e pcapng di Wireshark / USBPcap / usbmon)
# ==========================================================================================
#
# Serve a studiare il protocollo di un PROPRIO scanner guardandolo lavorare: si avvia la cattura
# (USBPcap su Windows, usbmon su Linux), si fa una scansione con il programma che si ha il diritto
# di usare, e questo lettore trasforma la cattura in un elenco leggibile di trasferimenti.
# Qui dentro c'è solo la lettura dei formati di file, che sono pubblici.

LINKTYPE_USB_LINUX = 189
LINKTYPE_USB_LINUX_MMAPPED = 220
LINKTYPE_USBPCAP = 249
USB_TRANSFER_NAMES = {0: "isocrono", 1: "interrupt", 2: "controllo", 3: "blocchi"}


@dataclass
class UsbTransfer:
    """Un evento della cattura. ``direction``: ``">"`` verso il dispositivo, ``"<"`` dal dispositivo."""

    index: int
    time: float
    bus: int
    device: int
    endpoint: int                  # numero senza il bit di direzione
    direction: str
    transfer: str                  # controllo, blocchi, interrupt, isocrono
    event: str                     # "richiesta" o "risposta"
    status: int
    data: bytes
    setup: Optional[bytes] = None  # gli 8 byte della richiesta di controllo, se presenti

    def setup_fields(self) -> Optional[dict]:
        if not self.setup or len(self.setup) < 8:
            return None
        rt, req, value, index, length = struct.unpack("<BBHHH", self.setup[:8])
        return {"bmRequestType": rt, "bRequest": req, "wValue": value, "wIndex": index, "wLength": length}


def _pcap_packets(data: bytes) -> Iterator[tuple]:
    """``(tipo di collegamento, tempo, dati)`` per ogni pacchetto di un file pcap o pcapng."""
    if len(data) < 24:
        raise InvalidSettings("file di cattura troppo corto")
    magic = data[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4", b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d"):
        end = "<" if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
        nanos = magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")
        linktype = struct.unpack_from(end + "I", data, 20)[0] & 0x0FFFFFFF
        pos = 24
        while pos + 16 <= len(data):
            sec, frac, caplen, _orig = struct.unpack_from(end + "IIII", data, pos)
            pos += 16
            yield linktype, sec + frac / (1e9 if nanos else 1e6), data[pos:pos + caplen]
            pos += caplen
        return
    if magic != b"\x0a\x0d\x0d\x0a":
        raise InvalidSettings("file di cattura non riconosciuto: servono file pcap o pcapng")
    end = "<"
    interfaces: list = []
    pos = 0
    while pos + 12 <= len(data):
        btype = struct.unpack_from(end + "I", data, pos)[0]
        if btype == 0x0A0D0D0A:                                   # intestazione di sezione
            end = "<" if data[pos + 8:pos + 12] == b"\x4d\x3c\x2b\x1a" else ">"
            interfaces = []
        blen = struct.unpack_from(end + "I", data, pos + 4)[0]
        if blen < 12 or pos + blen > len(data):
            break
        body = data[pos + 8:pos + blen - 4]
        if btype == 1 and len(body) >= 8:                         # descrizione di un'interfaccia
            linktype = struct.unpack_from(end + "H", body, 0)[0]
            resolution = 1e-6
            p = 8
            while p + 4 <= len(body):                             # opzioni: 9 = risoluzione del tempo
                code, olen = struct.unpack_from(end + "HH", body, p)
                if code == 0:
                    break
                if code == 9 and olen >= 1:
                    v = body[p + 4]
                    resolution = 2.0 ** -(v & 0x7F) if v & 0x80 else 10.0 ** -v
                p += 4 + ((olen + 3) & ~3)
            interfaces.append((linktype, resolution))
        elif btype == 6 and len(body) >= 20:                      # pacchetto esteso
            iface, hi, lo, caplen, _orig = struct.unpack_from(end + "IIIII", body, 0)
            linktype, resolution = interfaces[iface] if iface < len(interfaces) else (0, 1e-6)
            yield linktype, ((hi << 32) | lo) * resolution, body[20:20 + caplen]
        elif btype == 3 and len(body) >= 4 and interfaces:        # pacchetto semplice
            yield interfaces[0][0], 0.0, body[4:]
        pos += blen


def _parse_usbpcap(pkt: bytes) -> Optional[dict]:
    # Intestazione di USBPcap, tutta con il byte basso per primo: lunghezza (2), id della richiesta (8),
    # stato (4), funzione (2), informazioni (1), bus (2), dispositivo (2), endpoint (1), tipo (1),
    # lunghezza dei dati (4); per i trasferimenti di controllo segue la fase (1).
    if len(pkt) < 27:
        return None
    hlen, _irp, status, _function, info, bus, device, endpoint, transfer, dlen = \
        struct.unpack_from("<HQIHBHHBBI", pkt, 0)
    if hlen < 27 or hlen > len(pkt):
        return None
    payload = pkt[hlen:hlen + dlen]
    setup = None
    stage = pkt[27] if transfer == 2 and hlen >= 28 else None
    if transfer == 2 and stage == 0 and len(payload) >= 8:        # fase di preparazione: 8 byte di richiesta
        setup, payload = payload[:8], payload[8:]
    return {"bus": bus, "device": device, "endpoint": endpoint & 0x7F,
            "direction": "<" if endpoint & 0x80 else ">", "transfer": transfer,
            "event": "risposta" if info & 1 else "richiesta", "status": status, "data": payload, "setup": setup}


def _parse_usbmon(pkt: bytes, header: int) -> Optional[dict]:
    # Intestazione di usbmon (Linux), nell'ordine dei byte della macchina che ha catturato (di norma
    # byte basso per primo): id (8), tipo di evento 'S'/'C'/'E' (1), tipo di trasferimento (1),
    # endpoint (1), dispositivo (1), bus (2), indicatore della richiesta (1), indicatore dei dati (1),
    # secondi (8), microsecondi (4), stato (4), lunghezza (4), lunghezza catturata (4), richiesta (8).
    if len(pkt) < header:
        return None
    _id, event, transfer, endpoint, device, bus, flag_setup, _flag_data = struct.unpack_from("<QBBBBHBB", pkt, 0)
    _sec, _usec, status, _length, caplen = struct.unpack_from("<qiiII", pkt, 16)
    setup = pkt[40:48] if flag_setup == 0 and transfer == 2 else None
    return {"bus": bus, "device": device, "endpoint": endpoint & 0x7F,
            "direction": "<" if endpoint & 0x80 else ">", "transfer": transfer,
            "event": "richiesta" if event == 0x53 else "risposta", "status": status,
            "data": pkt[header:header + caplen], "setup": setup}


def read_usb_capture(source: Union[str, Path, bytes], *, device: Optional[int] = None,
                     with_empty: bool = False) -> list:
    """Legge una cattura USB e restituisce i trasferimenti in ordine.

    ``device``: tiene solo quel numero di dispositivo. ``with_empty``: tiene anche gli eventi senza dati
    e senza richiesta di controllo (conferme, richieste di lettura).
    """
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    out: list = []
    start: Optional[float] = None
    for linktype, when, pkt in _pcap_packets(data):
        if linktype == LINKTYPE_USBPCAP:
            rec = _parse_usbpcap(pkt)
        elif linktype == LINKTYPE_USB_LINUX:
            rec = _parse_usbmon(pkt, 48)
        elif linktype == LINKTYPE_USB_LINUX_MMAPPED:
            rec = _parse_usbmon(pkt, 64)
        else:
            raise InvalidSettings(f"la cattura non è USB (tipo di collegamento {linktype})")
        if rec is None:
            continue
        if device is not None and rec["device"] != device:
            continue
        if not with_empty and not rec["data"] and rec["setup"] is None:
            continue
        if start is None:
            start = when
        out.append(UsbTransfer(index=len(out) + 1, time=round(when - start, 6), bus=rec["bus"], device=rec["device"],
                               endpoint=rec["endpoint"], direction=rec["direction"],
                               transfer=USB_TRANSFER_NAMES.get(rec["transfer"], str(rec["transfer"])),
                               event=rec["event"], status=rec["status"], data=rec["data"], setup=rec["setup"]))
    return out


def _hex(data: bytes, limit: int) -> str:
    text = " ".join(f"{b:02X}" for b in data[:limit])
    return text + (f" … (+{len(data) - limit} byte)" if len(data) > limit else "")


def format_usb_capture(transfers: Iterable[UsbTransfer], *, max_bytes: int = 32) -> str:
    """Elenco leggibile: una riga per trasferimento, con la richiesta di controllo spiegata e i dati in esadecimale."""
    lines = []
    for t in transfers:
        head = f"{t.index:6d} {t.time:10.4f}s  disp {t.bus}.{t.device} ep {t.endpoint} {t.transfer:9s} {t.direction} "
        f = t.setup_fields()
        if f is not None:
            head += (f"richiesta tipo={f['bmRequestType']:02X} n={f['bRequest']:02X} valore={f['wValue']:04X} "
                     f"indice={f['wIndex']:04X} lunghezza={f['wLength']}")
            if t.data:
                head += "  dati: " + _hex(t.data, max_bytes)
        else:
            head += f"{len(t.data):6d} byte  " + _hex(t.data, max_bytes)
        lines.append(head)
    return "\n".join(lines)


def usb_capture_summary(transfers: Iterable[UsbTransfer]) -> str:
    """Conteggio per dispositivo, endpoint e direzione: aiuta a capire quale dispositivo è lo scanner."""
    counts: dict = {}
    for t in transfers:
        key = (t.bus, t.device, t.endpoint, t.direction, t.transfer)
        n, size = counts.get(key, (0, 0))
        counts[key] = (n + 1, size + len(t.data))
    lines = ["dispositivo  endpoint  direzione  tipo        eventi       byte"]
    for (bus, dev, ep, direction, kind), (n, size) in sorted(counts.items()):
        lines.append(f"{bus:>4}.{dev:<6} {ep:>8}  {direction:^9}  {kind:10s} {n:7d} {size:10d}")
    return "\n".join(lines)


def capture_fingerprint(path: Union[str, Path]) -> str:
    """Impronta SHA-256 di un file di cattura: è la prova da citare in ``Provenance.evidence``."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ==========================================================================================
# Scanner finti, per provare senza apparecchi (anche nei test del programma che integra)
# ==========================================================================================


def make_test_page(width: int, height: int, mode: ColorMode = ColorMode.COLOR, number: int = 1, *,
                   blank: bool = False, skew: float = 0.0):
    """Pagina di prova: fondo chiaro, righe scure come un testo, un riquadro che cambia con il numero di pagina."""
    _need_numpy()
    width, height = max(int(width), 8), max(int(height), 8)
    g = np.full((height, width), 245, dtype=np.uint8)
    if not blank:
        line = max(height // 40, 2)
        left, right = int(width * 0.12), int(width * 0.88)
        for i, y in enumerate(range(int(height * 0.15), int(height * 0.85), line * 3)):
            end = right - (i % 4) * int(width * 0.08)
            g[y:y + line, left:end] = 30
        box = max(min(width, height) // 10, 2)
        x0 = int(width * 0.12) + ((number - 1) % 5) * box
        g[int(height * 0.04):int(height * 0.04) + box, x0:x0 + box] = 0
    if skew:
        Image = _pil()
        g = np.asarray(Image.fromarray(g).rotate(skew, resample=Image.BICUBIC, fillcolor=245))
    if mode is ColorMode.COLOR:
        arr = np.stack([g, g, g], axis=2).copy()
        if not blank:
            arr[int(height * 0.9):int(height * 0.94), int(width * 0.12):int(width * 0.4)] = (200, 40, 40)
        return arr
    if mode is ColorMode.BW:
        return (g >= 128).astype(np.uint8)[:, :, None]
    return g[:, :, None].copy()


def encode_test_image(arr, mime: str) -> bytes:
    Image = _pil()
    a = np.asarray(arr)
    if a.shape[2] == 1:
        plane = a[:, :, 0]
        im = Image.fromarray(plane.astype(bool)) if int(plane.max()) <= 1 else Image.fromarray(plane)
    else:
        im = Image.fromarray(a)
    buf = io.BytesIO()
    fmt = {"image/jpeg": "JPEG", "image/png": "PNG", "image/tiff": "TIFF", "image/bmp": "BMP"}.get(mime, "JPEG")
    if fmt == "JPEG" and im.mode == "1":
        im = im.convert("L")
    im.save(buf, fmt, **({"quality": 90} if fmt == "JPEG" else {}))
    return buf.getvalue()


class _QuietHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    fake: Any = None

    def log_message(self, *args: Any) -> None:
        pass

    def _body(self) -> bytes:
        return self.rfile.read(int(self.headers.get("Content-Length", "0") or 0))

    def _send(self, status: int, body: bytes = b"", ctype: str = "text/xml", headers: Optional[dict] = None,
              chunked: bool = False) -> None:
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if body or status == 200:
            self.send_header("Content-Type", ctype)
        if chunked:
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for i in range(0, len(body), 4096):
                piece = body[i:i + 4096]
                self.wfile.write(f"{len(piece):x}\r\n".encode() + piece + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
        else:
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        self.wfile.flush()


class _FakeServer:
    """Base degli scanner finti di rete: un server HTTP su 127.0.0.1 con una porta libera."""

    handler_class: Any = None

    def __init__(self) -> None:
        handler = type("Handler", (self.handler_class,), {"fake": self})
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True, name=type(self).__name__)
        self.requests: list = []
        self._lock = threading.Lock()

    def start(self) -> "_FakeServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def __enter__(self) -> "_FakeServer":
        return self.start()

    def __exit__(self, *exc: Any) -> bool:
        self.stop()
        return False


# -- eSCL finto ----------------------------------------------------------------------------


class _EsclHandler(_QuietHandler):
    def do_GET(self) -> None:
        f = self.fake
        f.requests.append(("GET", self.path))
        if self.path == "/eSCL/ScannerCapabilities":
            return self._send(200, f.capabilities_xml())
        if self.path == "/eSCL/ScannerStatus":
            return self._send(200, f.status_xml())
        m = re.match(r"/eSCL/ScanJobs/(\d+)/NextDocument$", self.path)
        if m:
            status, body, ctype = f.next_document(int(m.group(1)))
            headers = {"Retry-After": "0"} if status == 503 else None
            return self._send(status, body, ctype, headers, chunked=f.chunked and status == 200)
        self._send(404)

    def do_POST(self) -> None:
        f = self.fake
        body = self._body()
        f.requests.append(("POST", self.path))
        if self.path != "/eSCL/ScanJobs":
            return self._send(404)
        status, location = f.create_job(body)
        self._send(status, headers={"Location": location} if location else None)

    def do_DELETE(self) -> None:
        f = self.fake
        f.requests.append(("DELETE", self.path))
        m = re.match(r"/eSCL/ScanJobs/(\d+)$", self.path)
        if m and f.delete_job(int(m.group(1))):
            return self._send(200)
        self._send(404)


class FakeEsclScanner(_FakeServer):
    """Scanner eSCL finto.

    ``sheets``: fogli nell'alimentatore. ``busy``: quante volte rispondere 503 prima di ogni pagina.
    ``jam_after``: dopo quante pagine simulare un inceppamento. ``formats``, ``color_modes``: ciò che
    dichiara. ``chunked``: consegna le immagini a blocchi (come fanno molti apparecchi).
    ``blank_pages``: numeri delle pagine da consegnare vuote. Dopo l'uso: ``requests`` (richieste
    ricevute) e ``last_settings`` (ultimo ScanSettings, già letto).
    """

    handler_class = _EsclHandler

    def __init__(self, *, flatbed: bool = True, feeder: bool = True, duplex: bool = True, sheets: int = 3,
                 busy: int = 0, jam_after: Optional[int] = None, chunked: bool = False,
                 formats: Iterable[str] = ("image/jpeg", "image/png", "application/pdf"),
                 color_modes: Iterable[str] = ("BlackAndWhite1", "Grayscale8", "RGB24"),
                 resolutions: Iterable[int] = (75, 100, 150, 200, 300, 600), version: str = "2.63",
                 model: str = "Finto eSCL 3000", blank_pages: Iterable[int] = (), state: str = "Idle") -> None:
        super().__init__()
        self.flatbed, self.feeder, self.duplex, self.sheets = flatbed, feeder, duplex, sheets
        self.busy, self.jam_after, self.chunked = busy, jam_after, chunked
        self.formats, self.color_modes, self.resolutions = tuple(formats), tuple(color_modes), tuple(resolutions)
        self.version, self.model, self.state = version, model, state
        self.blank_pages = set(blank_pages)
        self.jammed = False
        self.jobs: dict = {}
        self.last_settings: dict = {}
        self.uuid = str(uuid.uuid4())

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/eSCL"

    def _input_caps(self, tag: str, max_h: int) -> str:
        modes = "".join(f"<scan:ColorMode>{m}</scan:ColorMode>" for m in self.color_modes)
        fmts = "".join(f"<pwg:DocumentFormat>{f}</pwg:DocumentFormat>" for f in self.formats)
        res = "".join(f"<scan:DiscreteResolution><scan:XResolution>{r}</scan:XResolution>"
                      f"<scan:YResolution>{r}</scan:YResolution></scan:DiscreteResolution>" for r in self.resolutions)
        return (f"<scan:{tag}><scan:MinWidth>16</scan:MinWidth><scan:MaxWidth>2550</scan:MaxWidth>"
                f"<scan:MinHeight>16</scan:MinHeight><scan:MaxHeight>{max_h}</scan:MaxHeight>"
                "<scan:SettingProfiles><scan:SettingProfile>"
                f"<scan:ColorModes>{modes}</scan:ColorModes><scan:DocumentFormats>{fmts}</scan:DocumentFormats>"
                f"<scan:SupportedResolutions><scan:DiscreteResolutions>{res}</scan:DiscreteResolutions>"
                "</scan:SupportedResolutions></scan:SettingProfile></scan:SettingProfiles>"
                f"<scan:MaxOpticalXResolution>{max(self.resolutions)}</scan:MaxOpticalXResolution>"
                f"</scan:{tag}>")

    def capabilities_xml(self) -> bytes:
        parts = [f'<?xml version="1.0" encoding="UTF-8"?><scan:ScannerCapabilities xmlns:scan="{NS_ESCL}" '
                 f'xmlns:pwg="{NS_PWG}"><pwg:Version>{self.version}</pwg:Version>'
                 f"<pwg:MakeAndModel>{self.model}</pwg:MakeAndModel><pwg:SerialNumber>FINTO0001</pwg:SerialNumber>"
                 f"<scan:UUID>{self.uuid}</scan:UUID>"]
        if self.flatbed:
            parts.append(f"<scan:Platen>{self._input_caps('PlatenInputCaps', 3508)}</scan:Platen>")
        if self.feeder:
            adf = self._input_caps("AdfSimplexInputCaps", 4200)
            if self.duplex:
                adf += self._input_caps("AdfDuplexInputCaps", 4200)
            parts.append(f"<scan:Adf>{adf}<scan:FeederCapacity>50</scan:FeederCapacity><scan:AdfOptions>"
                         "<scan:AdfOption>DetectPaperLoaded</scan:AdfOption>"
                         + ("<scan:AdfOption>Duplex</scan:AdfOption>" if self.duplex else "")
                         + "</scan:AdfOptions></scan:Adf>")
        parts.append("</scan:ScannerCapabilities>")
        return "".join(parts).encode("utf-8")

    def status_xml(self) -> bytes:
        if self.jammed:
            adf = "ScannerAdfJam"
        else:
            adf = "ScannerAdfLoaded" if self.sheets > 0 else "ScannerAdfEmpty"
        adf_xml = f"<scan:AdfState>{adf}</scan:AdfState>" if self.feeder else ""
        return (f'<?xml version="1.0" encoding="UTF-8"?><scan:ScannerStatus xmlns:scan="{NS_ESCL}" '
                f'xmlns:pwg="{NS_PWG}"><pwg:Version>{self.version}</pwg:Version>'
                f"<pwg:State>{self.state}</pwg:State>{adf_xml}</scan:ScannerStatus>").encode("utf-8")

    def create_job(self, body: bytes) -> tuple:
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            return 400, ""
        s = {"width": _int(_descend(root, "Width")), "height": _int(_descend(root, "Height")),
             "x": _int(_descend(root, "XOffset")), "y": _int(_descend(root, "YOffset")),
             "xres": _int(_descend(root, "XResolution"), default=300),
             "yres": _int(_descend(root, "YResolution"), default=300),
             "color": _text(_descend(root, "ColorMode")) or "RGB24",
             "format": _text(_descend(root, "DocumentFormatExt")) or _text(_descend(root, "DocumentFormat")),
             "source": _text(_descend(root, "InputSource")) or "Platen",
             "duplex": _text(_descend(root, "Duplex")).lower() == "true",
             "intent": _text(_descend(root, "Intent")), "version": _text(_descend(root, "Version"))}
        if s["xres"] not in self.resolutions or s["color"] not in self.color_modes or s["width"] <= 0:
            return 400, ""
        if s["source"] == "Feeder" and self.sheets <= 0:
            return 409, ""
        with self._lock:
            job = len(self.jobs) + 1
            self.jobs[job] = {"settings": s, "delivered": 0, "busy": self.busy, "deleted": False}
            self.last_settings = s
        return 201, f"http://127.0.0.1:{self.port}/eSCL/ScanJobs/{job}"

    def next_document(self, job_id: int) -> tuple:
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None or job["deleted"]:
                return 404, b"", ""
            s = job["settings"]
            feeder = s["source"] == "Feeder"
            if job["busy"] > 0:
                job["busy"] -= 1
                return 503, b"", ""
            if self.jam_after is not None and job["delivered"] >= self.jam_after:
                self.jammed = True
                return 500, b"", ""
            if feeder:
                sides = 2 if s["duplex"] else 1
                if self.sheets <= 0 and job["delivered"] % sides == 0:
                    return 404, b"", ""
                if job["delivered"] % sides == sides - 1:
                    self.sheets -= 1
            elif job["delivered"] >= 1:
                return 404, b"", ""
            job["delivered"] += 1
            job["busy"] = self.busy
            number = job["delivered"]
        mode = ESCL_COLOR_MODES.get(s["color"], (ColorMode.COLOR, 8))[0]
        w = int(round(s["width"] / ESCL_UNITS * s["xres"]))
        h = int(round(s["height"] / ESCL_UNITS * s["yres"]))
        arr = make_test_page(w, h, mode, number, blank=number in self.blank_pages)
        mime = s["format"] if s["format"] in ("image/jpeg", "image/png", "image/tiff") else "image/jpeg"
        return 200, encode_test_image(arr, mime), mime

    def delete_job(self, job_id: int) -> bool:
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None:
                return False
            job["deleted"] = True
            return True


class _SocketStream(ByteStream):
    """Flusso di byte su un socket TCP: nelle prove fa le veci dei due canali USB."""

    def __init__(self, host: str, port: int) -> None:
        self.sock = socket.create_connection((host, port), timeout=5.0)

    def write(self, data: bytes) -> None:
        self.sock.sendall(data)

    def read(self, size: int, timeout: float) -> bytes:
        self.sock.settimeout(max(timeout, 0.01))
        try:
            return self.sock.recv(size)
        except (socket.timeout, TimeoutError):
            return b""

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class FakeUsbBackend:
    """USB finto: presenta uno :class:`FakeEsclScanner` come se fosse collegato via IPP-over-USB."""

    def __init__(self, scanner: FakeEsclScanner) -> None:
        self.scanner = scanner
        self.opened = 0

    def list_devices(self) -> list:
        return [("f1f1:0001:FINTO0001", 0xF1F1, 0x0001, "Finto", self.scanner.model, "FINTO0001")]

    def open(self, key: str) -> ByteStream:
        self.opened += 1
        return _SocketStream("127.0.0.1", self.scanner.port)


# -- WSD finto -----------------------------------------------------------------------------


def _wsd_reply(action: str, body: str, relates_to: str = "") -> bytes:
    relates = f"<wsa:RelatesTo>{relates_to}</wsa:RelatesTo>" if relates_to else ""
    return (f'<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:soap="{NS_SOAP}" xmlns:wsa="{NS_WSA}" '
            f'xmlns:wscn="{NS_WSCN}" xmlns:wsd="{NS_WSD}" xmlns:wsdp="{NS_WSDP}" xmlns:wsx="{NS_WSX}">'
            f"<soap:Header><wsa:To>{WSA_ANONYMOUS}</wsa:To><wsa:Action>{action}</wsa:Action>"
            f"<wsa:MessageID>urn:uuid:{uuid.uuid4()}</wsa:MessageID>{relates}</soap:Header>"
            f"<soap:Body>{body}</soap:Body></soap:Envelope>").encode("utf-8")


def _wsd_fault(subcode: str, reason: str) -> bytes:
    return _wsd_reply(NS_WSA + "/fault",
                      "<soap:Fault><soap:Code><soap:Value>soap:Sender</soap:Value><soap:Subcode>"
                      f"<soap:Value>wscn:{subcode}</soap:Value></soap:Subcode></soap:Code>"
                      f'<soap:Reason><soap:Text xml:lang="en">{reason}</soap:Text></soap:Reason></soap:Fault>')


class _WsdHandler(_QuietHandler):
    def do_POST(self) -> None:
        f = self.fake
        raw = self._body()
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            return self._send(400)
        action = _text(_find(root, "Header/Action"))
        mid = _text(_find(root, "Header/MessageID"))
        f.requests.append((self.path, action.rsplit("/", 1)[-1]))
        body = _find(root, "Body")
        soap = "application/soap+xml; charset=utf-8"
        if action.endswith("/transfer/Get"):
            return self._send(200, f.metadata(mid), soap)
        if self.path != "/wsd/scan":
            return self._send(404)
        name = action.rsplit("/", 1)[-1]
        if name == "GetScannerElements":
            return self._send(200, f.scanner_elements(mid), soap)
        if name == "CreateScanJob":
            ok, payload = f.create_job(body, mid)
            return self._send(200 if ok else 500, payload, soap)
        if name == "RetrieveImage":
            ok, payload, ctype = f.retrieve_image(body, mid)
            return self._send(200 if ok else 500, payload, ctype)
        if name == "CancelJob":
            f.cancelled.append(_text(_descend(body, "JobId")))
            return self._send(200, _wsd_reply(WSCN_ACTION + "CancelJobResponse", "<wscn:CancelJobResponse/>", mid), soap)
        self._send(500, _wsd_fault("OperationFailed", "operazione non prevista"), soap)


class FakeWsdScanner(_FakeServer):
    """Scanner WSD finto (servizio WS-Scan), con un risponditore WS-Discovery su una porta UDP locale.

    ``discovery_target`` è l'indirizzo da passare a ``Engine(wsd_target=...)``. ``xaddrs_in_probe=False``
    obbliga il client a chiedere l'indirizzo con Resolve.
    """

    handler_class = _WsdHandler

    def __init__(self, *, flatbed: bool = True, feeder: bool = True, duplex: bool = True, sheets: int = 3,
                 formats: Iterable[str] = ("jfif", "png", "dib"), model: str = "Finto WSD 500",
                 color_modes: Iterable[str] = ("BlackAndWhite1", "Grayscale8", "RGB24"),
                 resolutions: Iterable[int] = (75, 100, 150, 200, 300, 600), xaddrs_in_probe: bool = True) -> None:
        super().__init__()
        self.flatbed, self.feeder, self.duplex, self.sheets = flatbed, feeder, duplex, sheets
        self.formats, self.model = tuple(formats), model
        self.color_modes, self.resolutions = tuple(color_modes), tuple(resolutions)
        self.xaddrs_in_probe = xaddrs_in_probe
        self.endpoint = f"urn:uuid:{uuid.uuid4()}"
        self.jobs: dict = {}
        self.cancelled: list = []
        self.last_ticket: dict = {}
        self._udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._udp.bind(("127.0.0.1", 0))
        self._udp.settimeout(0.2)
        self.discovery_target = self._udp.getsockname()
        self._stop = threading.Event()
        self._udp_thread = threading.Thread(target=self._discovery_loop, daemon=True, name="FakeWsdDiscovery")

    @property
    def device_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/wsd"

    @property
    def service_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/wsd/scan"

    def start(self) -> "FakeWsdScanner":
        super().start()
        self._udp_thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        super().stop()
        self._udp.close()

    def _discovery_loop(self) -> None:
        while not self._stop.is_set():
            try:
                data, sender = self._udp.recvfrom(65535)
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                return
            try:
                root = ET.fromstring(data)
            except ET.ParseError:
                continue
            mid = _text(_find(root, "Header/MessageID"))
            epr = f"<wsa:EndpointReference><wsa:Address>{self.endpoint}</wsa:Address></wsa:EndpointReference>"
            types = "<wsd:Types>wsdp:Device wscn:ScanDeviceType</wsd:Types>"
            xaddrs = f"<wsd:XAddrs>{self.device_url}</wsd:XAddrs>"
            if _descend(root, "Probe") is not None:
                inner = epr + types + (xaddrs if self.xaddrs_in_probe else "") + \
                    "<wsd:MetadataVersion>1</wsd:MetadataVersion>"
                reply = _wsd_reply(NS_WSD + "/ProbeMatches",
                                   f"<wsd:ProbeMatches><wsd:ProbeMatch>{inner}</wsd:ProbeMatch></wsd:ProbeMatches>", mid)
            elif _descend(root, "Resolve") is not None:
                if _text(_descend(root, "Address")) != self.endpoint:
                    continue
                inner = epr + types + xaddrs + "<wsd:MetadataVersion>1</wsd:MetadataVersion>"
                reply = _wsd_reply(NS_WSD + "/ResolveMatches",
                                   f"<wsd:ResolveMatches><wsd:ResolveMatch>{inner}</wsd:ResolveMatch>"
                                   "</wsd:ResolveMatches>", mid)
            else:
                continue
            try:
                self._udp.sendto(reply, sender)
            except OSError:
                pass

    def metadata(self, mid: str) -> bytes:
        dialect = "http://schemas.xmlsoap.org/ws/2006/02/devprof/"
        body = ("<wsx:Metadata>"
                f'<wsx:MetadataSection Dialect="{dialect}ThisDevice"><wsdp:ThisDevice>'
                f"<wsdp:FriendlyName>{self.model}</wsdp:FriendlyName><wsdp:SerialNumber>WSDFINTO1</wsdp:SerialNumber>"
                "</wsdp:ThisDevice></wsx:MetadataSection>"
                f'<wsx:MetadataSection Dialect="{dialect}ThisModel"><wsdp:ThisModel>'
                f"<wsdp:Manufacturer>Finto</wsdp:Manufacturer><wsdp:ModelName>{self.model}</wsdp:ModelName>"
                "</wsdp:ThisModel></wsx:MetadataSection>"
                f'<wsx:MetadataSection Dialect="{dialect}Relationship"><wsdp:Relationship '
                f'Type="{dialect}host"><wsdp:Hosted><wsa:EndpointReference><wsa:Address>{self.service_url}'
                "</wsa:Address></wsa:EndpointReference><wsdp:Types>wscn:ScannerServiceType</wsdp:Types>"
                "<wsdp:ServiceId>uri:scan</wsdp:ServiceId></wsdp:Hosted></wsdp:Relationship></wsx:MetadataSection>"
                "</wsx:Metadata>")
        return _wsd_reply("http://schemas.xmlsoap.org/ws/2004/09/transfer/GetResponse", body, mid)

    def _side(self, prefix: str, max_h: int) -> str:
        widths = "".join(f"<wscn:Width>{r}</wscn:Width>" for r in self.resolutions)
        heights = "".join(f"<wscn:Height>{r}</wscn:Height>" for r in self.resolutions)
        colors = "".join(f"<wscn:ColorEntry>{c}</wscn:ColorEntry>" for c in self.color_modes)
        top = max(self.resolutions)
        return (f"<wscn:{prefix}OpticalResolution><wscn:Width>{top}</wscn:Width><wscn:Height>{top}</wscn:Height>"
                f"</wscn:{prefix}OpticalResolution><wscn:{prefix}Resolutions><wscn:Widths>{widths}</wscn:Widths>"
                f"<wscn:Heights>{heights}</wscn:Heights></wscn:{prefix}Resolutions>"
                f"<wscn:{prefix}Color>{colors}</wscn:{prefix}Color>"
                f"<wscn:{prefix}MinimumSize><wscn:Width>100</wscn:Width><wscn:Height>100</wscn:Height>"
                f"</wscn:{prefix}MinimumSize><wscn:{prefix}MaximumSize><wscn:Width>8500</wscn:Width>"
                f"<wscn:Height>{max_h}</wscn:Height></wscn:{prefix}MaximumSize>")

    def scanner_elements(self, mid: str) -> bytes:
        fmts = "".join(f"<wscn:FormatValue>{f}</wscn:FormatValue>" for f in self.formats)
        config = f"<wscn:DeviceSettings><wscn:FormatsSupported>{fmts}</wscn:FormatsSupported></wscn:DeviceSettings>"
        if self.flatbed:
            config += f"<wscn:Platen>{self._side('Platen', 11690)}</wscn:Platen>"
        if self.feeder:
            config += (f"<wscn:ADF><wscn:ADFSupportsDuplex>{'true' if self.duplex else 'false'}"
                       f"</wscn:ADFSupportsDuplex><wscn:ADFFront>{self._side('ADF', 14000)}</wscn:ADFFront>"
                       + (f"<wscn:ADFBack>{self._side('ADF', 14000)}</wscn:ADFBack>" if self.duplex else "")
                       + "</wscn:ADF>")
        body = ("<wscn:GetScannerElementsResponse><wscn:ScannerElements>"
                '<wscn:ElementData Name="wscn:ScannerDescription" Valid="true"><wscn:ScannerDescription>'
                f"<wscn:ScannerName>{self.model}</wscn:ScannerName></wscn:ScannerDescription></wscn:ElementData>"
                '<wscn:ElementData Name="wscn:ScannerConfiguration" Valid="true"><wscn:ScannerConfiguration>'
                f"{config}</wscn:ScannerConfiguration></wscn:ElementData>"
                '<wscn:ElementData Name="wscn:ScannerStatus" Valid="true"><wscn:ScannerStatus>'
                "<wscn:ScannerState>Idle</wscn:ScannerState><wscn:ScannerStateReasons>"
                "<wscn:ScannerStateReason>None</wscn:ScannerStateReason></wscn:ScannerStateReasons>"
                "</wscn:ScannerStatus></wscn:ElementData>"
                "</wscn:ScannerElements></wscn:GetScannerElementsResponse>")
        return _wsd_reply(WSCN_ACTION + "GetScannerElementsResponse", body, mid)

    def create_job(self, body: Optional[ET.Element], mid: str) -> tuple:
        front = _descend(body, "MediaFront")
        t = {"format": _text(_descend(body, "Format")), "source": _text(_descend(body, "InputSource")),
             "images": _int(_descend(body, "ImagesToTransfer")),
             "width": _int(_descend(front, "ScanRegionWidth")), "height": _int(_descend(front, "ScanRegionHeight")),
             "color": _text(_descend(front, "ColorProcessing")),
             "xres": _int(_find(front, "Resolution/Width"), default=300),
             "yres": _int(_find(front, "Resolution/Height"), default=300),
             "back": _descend(body, "MediaBack") is not None}
        if t["format"] not in self.formats:
            return False, _wsd_fault("ClientErrorFormatNotSupported", "formato non supportato")
        if t["source"] != "Platen" and self.sheets <= 0:
            return False, _wsd_fault("ClientErrorNoImagesAvailable", "alimentatore vuoto")
        with self._lock:
            job = len(self.jobs) + 1
            self.jobs[job] = {"ticket": t, "delivered": 0}
            self.last_ticket = t
        reply = (f"<wscn:CreateScanJobResponse><wscn:JobId>{job}</wscn:JobId><wscn:JobToken>gettone{job}"
                 "</wscn:JobToken><wscn:ImageInformation/><wscn:DocumentFinalParameters/>"
                 "</wscn:CreateScanJobResponse>")
        return True, _wsd_reply(WSCN_ACTION + "CreateScanJobResponse", reply, mid)

    def retrieve_image(self, body: Optional[ET.Element], mid: str) -> tuple:
        soap = "application/soap+xml; charset=utf-8"
        try:
            job_id = int(_text(_descend(body, "JobId")) or 0)
        except ValueError:
            job_id = 0
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None:
                return False, _wsd_fault("ClientErrorJobIdNotFound", "lavoro sconosciuto"), soap
            if _text(_descend(body, "JobToken")) != f"gettone{job_id}":
                return False, _wsd_fault("ClientErrorInvalidJobToken", "gettone non valido"), soap
            t = job["ticket"]
            sides = 2 if t["source"] == "ADFDuplex" else 1
            if t["source"] == "Platen":
                if job["delivered"] >= 1:
                    return False, _wsd_fault("ClientErrorNoImagesAvailable", "nessun'altra immagine"), soap
            else:
                if (self.sheets <= 0 and job["delivered"] % sides == 0) or \
                        (t["images"] and job["delivered"] >= t["images"]):
                    return False, _wsd_fault("ClientErrorNoImagesAvailable", "nessun'altra immagine"), soap
                if job["delivered"] % sides == sides - 1:
                    self.sheets -= 1
            job["delivered"] += 1
            number = job["delivered"]
        mode = WSD_COLOR_MODES.get(t["color"], (ColorMode.COLOR, 8))[0]
        arr = make_test_page(round(t["width"] / 1000.0 * t["xres"]), round(t["height"] / 1000.0 * t["yres"]),
                             mode, number)
        if t["format"] == "dib":
            image, mime = encode_test_image(arr, "image/bmp")[14:], "image/bmp"      # DIB nuda, senza intestazione di file
        elif t["format"] == "png":
            image, mime = encode_test_image(arr, "image/png"), "image/png"
        else:
            image, mime = encode_test_image(arr, "image/jpeg"), "image/jpeg"
        boundary = f"confine-{uuid.uuid4().hex}"
        cid_xml, cid_img = f"{uuid.uuid4()}@finto", f"{uuid.uuid4()}@finto"
        envelope = _wsd_reply(WSCN_ACTION + "RetrieveImageResponse",
                              f'<wscn:RetrieveImageResponse><wscn:ScanData><xop:Include xmlns:xop="{NS_XOP}" '
                              f'href="cid:{cid_img}"/></wscn:ScanData></wscn:RetrieveImageResponse>', mid)
        payload = (f"--{boundary}\r\nContent-Type: application/xop+xml; type=\"application/soap+xml\"\r\n"
                   f"Content-Transfer-Encoding: binary\r\nContent-ID: <{cid_xml}>\r\n\r\n").encode() + envelope + \
            (f"\r\n--{boundary}\r\nContent-Type: {mime}\r\nContent-Transfer-Encoding: binary\r\n"
             f"Content-ID: <{cid_img}>\r\n\r\n").encode() + image + f"\r\n--{boundary}--\r\n".encode()
        ctype = (f'multipart/related; type="application/xop+xml"; boundary="{boundary}"; start="<{cid_xml}>"; '
                 'start-info="application/soap+xml"')
        return True, payload, ctype


# -- IPP Scan finto ------------------------------------------------------------------------


class _IppHandler(_QuietHandler):
    def do_POST(self) -> None:
        f = self.fake
        raw = self._body()
        try:
            _v, operation, request_id, groups, _data = ipp_decode(raw)
        except ProtocolError:
            return self._send(400)
        f.requests.append(operation)
        code, out_groups, data = f.handle(operation, groups)
        base = [(IPP_TAG_OPERATION, [("attributes-charset", IppValue(IPP_CHARSET, "utf-8")),
                                     ("attributes-natural-language", IppValue(IPP_LANGUAGE, "en"))]
                 + out_groups.get(IPP_TAG_OPERATION, []))]
        for tag in (IPP_TAG_JOB, IPP_TAG_PRINTER):
            if out_groups.get(tag):
                base.append((tag, out_groups[tag]))
        self._send(200, ipp_encode(code, request_id, base, data), "application/ipp")


class FakeIppScanner(_FakeServer):
    """Servizio IPP Scan finto. ``busy``: quante volte rispondere "occupato" prima di ogni pagina."""

    handler_class = _IppHandler

    def __init__(self, *, feeder: bool = True, duplex: bool = True, sheets: int = 3, busy: int = 0,
                 model: str = "Finto IPP Scan") -> None:
        super().__init__()
        self.feeder, self.duplex, self.sheets, self.busy, self.model = feeder, duplex, sheets, busy, model
        self.jobs: dict = {}
        self.last_input: dict = {}
        self.cancelled: list = []

    @property
    def uri(self) -> str:
        return f"ipp://127.0.0.1:{self.port}/ipp/scan"

    def handle(self, operation: int, groups: list) -> tuple:
        op = _ipp_group(groups, IPP_TAG_OPERATION)
        if operation == IPP_OP_GET_PRINTER_ATTRIBUTES:
            reasons = "none" if (self.sheets > 0 or not self.feeder) else "media-empty-warning"
            printer = [
                ("printer-make-and-model", IppValue(IPP_TEXT, self.model)),
                ("ipp-features-supported", [ipp_kw("scan")]),
                ("printer-state-reasons", [ipp_kw(reasons)]),
                ("document-format-supported", [IppValue(IPP_MIME, "application/pdf"), IppValue(IPP_MIME, "image/jpeg")]),
                ("input-source-supported", [ipp_kw("platen")] + ([ipp_kw("adf")] if self.feeder else [])),
                ("input-sides-supported", [ipp_kw("one-sided")]
                 + ([ipp_kw("two-sided-long-edge")] if self.duplex else [])),
                ("input-color-mode-supported", [ipp_kw("bi-level"), ipp_kw("monochrome"), ipp_kw("color")]),
                ("input-resolution-supported", [ipp_res(r, r) for r in (75, 100, 150, 300, 600)]),
                ("input-scan-regions-supported", ipp_collection({
                    "x-dimension": IppValue(IPP_RANGE, (100, 21590)), "x-origin": IppValue(IPP_RANGE, (0, 21590)),
                    "y-dimension": IppValue(IPP_RANGE, (100, 29700)), "y-origin": IppValue(IPP_RANGE, (0, 29700))})),
            ]
            return 0, {IPP_TAG_PRINTER: printer}, b""
        if operation == IPP_OP_CREATE_JOB:
            job_group = _ipp_group(groups, IPP_TAG_JOB)
            inp = (job_group.get("input-attributes") or [{}])[0]
            flat = {k: (v[0] if v else None) for k, v in inp.items()}
            if flat.get("input-source") == "adf" and self.sheets <= 0:
                return 0x0504, {}, b""
            with self._lock:
                job = len(self.jobs) + 1
                self.jobs[job] = {"input": flat, "delivered": 0, "busy": self.busy,
                                  "format": (op.get("document-format-accepted") or ["image/jpeg"])[0]}
                self.last_input = flat
            return 0, {IPP_TAG_JOB: [("job-id", ipp_int(job)), ("job-state", IppValue(IPP_ENUM, 5))]}, b""
        if operation == IPP_OP_CANCEL_JOB:
            self.cancelled.append((op.get("job-id") or [0])[0])
            return 0, {}, b""
        if operation == IPP_OP_GET_NEXT_DOCUMENT_DATA:
            with self._lock:
                job = self.jobs.get((op.get("job-id") or [0])[0])
                if job is None:
                    return 0x0406, {}, b""
                inp = job["input"]
                if job["busy"] > 0:
                    job["busy"] -= 1
                    return IPP_STATUS_BUSY, {IPP_TAG_OPERATION: [("document-data-get-interval", ipp_int(0))]}, b""
                adf = inp.get("input-source") == "adf"
                sides = 2 if str(inp.get("input-sides", "")).startswith("two-sided") else 1
                if adf:
                    if self.sheets <= 0 and job["delivered"] % sides == 0:
                        return 0, {IPP_TAG_OPERATION: [("last-document", ipp_bool(True))]}, b""
                    if job["delivered"] % sides == sides - 1:
                        self.sheets -= 1
                    last = self.sheets <= 0 and (job["delivered"] + 1) % sides == 0
                else:
                    if job["delivered"] >= 1:
                        return 0, {IPP_TAG_OPERATION: [("last-document", ipp_bool(True))]}, b""
                    last = True
                job["delivered"] += 1
                job["busy"] = self.busy
                number = job["delivered"]
            region = (inp.get("input-scan-regions") or {})
            res = inp.get("input-resolution") or (300, 300, 3)
            w = (region.get("x-dimension") or [21000])[0] / 2540.0 * res[0]
            h = (region.get("y-dimension") or [29700])[0] / 2540.0 * res[1]
            mode = {"color": ColorMode.COLOR, "bi-level": ColorMode.BW}.get(str(inp.get("input-color-mode")),
                                                                            ColorMode.GRAY)
            image = encode_test_image(make_test_page(round(w), round(h), mode, number), "image/jpeg")
            attrs = [("compression", ipp_kw("none")), ("document-format", IppValue(IPP_MIME, "image/jpeg")),
                     ("last-document", ipp_bool(last))]
            return 0, {IPP_TAG_OPERATION: attrs}, image
        return 0x0501, {}, b""


# -- mDNS finto ----------------------------------------------------------------------------


def _dns_record(name: str, rtype: int, rdata: bytes) -> bytes:
    return _dns_name(name) + struct.pack("!HHIH", rtype, 0x8001, 120, len(rdata)) + rdata


class FakeMdnsResponder:
    """Risponditore mDNS finto su 127.0.0.1 (porta libera): annuncia i servizi dati.

    ``services``: lista di ``(tipo, nome, host, porta, indirizzo, {testo})``. ``lazy=True`` risponde alle
    domande PTR solo con il nome dell'istanza, così il client deve chiedere il resto (come certi apparecchi).
    Si usa con ``Engine(mdns_target=risponditore.target)``.
    """

    def __init__(self, services: Iterable[tuple], *, lazy: bool = False) -> None:
        self.services = list(services)
        self.lazy = lazy
        self.queries = 0
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.settimeout(0.2)
        self.target = self._sock.getsockname()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="FakeMdns")

    def start(self) -> "FakeMdnsResponder":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(1.0)
        self._sock.close()

    def __enter__(self) -> "FakeMdnsResponder":
        return self.start()

    def __exit__(self, *exc: Any) -> bool:
        self.stop()
        return False

    def _records(self, name: str, qtype: int) -> list:
        out = []
        lname = name.lower()
        for stype, inst, host, port, address, txt in self.services:
            full = f"{inst}.{stype}"
            srv = _dns_record(full, DNS_SRV, struct.pack("!HHH", 0, 0, port) + _dns_name(host))
            raw_txt = b"".join(bytes([len(f"{k}={v}".encode())]) + f"{k}={v}".encode() for k, v in txt.items())
            txt_rec = _dns_record(full, DNS_TXT, raw_txt or b"\x00")
            a_rec = _dns_record(host, DNS_A, socket.inet_aton(address))
            if qtype == DNS_PTR and lname == stype.lower():
                out.append(_dns_record(stype, DNS_PTR, _dns_name(full)))
                if not self.lazy:
                    out += [srv, txt_rec, a_rec]
            elif lname == full.lower() and qtype == DNS_SRV:
                out.append(srv)
            elif lname == full.lower() and qtype == DNS_TXT:
                out.append(txt_rec)
            elif lname == host.lower().rstrip(".") and qtype == DNS_A:
                out.append(a_rec)
        return out

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                data, sender = self._sock.recvfrom(65535)
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                return
            questions, _ = dns_parse(data)
            self.queries += 1
            records: list = []
            for name, qtype, _qclass in questions:
                records += self._records(name, qtype)
            if records:
                packet = struct.pack("!HHHHHH", 0, 0x8400, 0, len(records), 0, 0) + b"".join(records)
                try:
                    self._sock.sendto(packet, sender)
                except OSError:
                    pass


# ==========================================================================================
# Prove interne (senza scanner)
# ==========================================================================================


def _synthetic_usbpcap() -> bytes:
    """Piccola cattura pcap nel formato di USBPcap: una richiesta di controllo, un blocco in uscita, uno in entrata."""
    def packet(endpoint: int, transfer: int, info: int, payload: bytes, stage: Optional[int] = None) -> bytes:
        hlen = 28 if stage is not None else 27
        head = struct.pack("<HQIHBHHBBI", hlen, 0x1234, 0, 9, info, 1, 5, endpoint, transfer, len(payload))
        if stage is not None:
            head += bytes([stage])
        return head + payload

    setup = struct.pack("<BBHHH", 0xC0, 0x0C, 0x0083, 0, 1)
    packets = [packet(0x80, 2, 0, setup, 0), packet(0x80, 2, 1, b"\x55", 2),
               packet(0x02, 3, 0, b"\x1b\x53\x00\x08" + bytes(60)), packet(0x81, 3, 1, bytes(range(40)))]
    out = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, LINKTYPE_USBPCAP)
    for i, p in enumerate(packets):
        out += struct.pack("<IIII", 100, i * 1000, len(p), len(p)) + p
    return out


def _synthetic_usbmon_pcapng() -> bytes:
    """Piccola cattura pcapng nel formato di usbmon (intestazione da 64 byte)."""
    def block(btype: int, body: bytes) -> bytes:
        body += b"\x00" * (-len(body) % 4)
        total = len(body) + 12
        return struct.pack("<II", btype, total) + body + struct.pack("<I", total)

    def event(kind: bytes, endpoint: int, transfer: int, payload: bytes, setup: Optional[bytes] = None) -> bytes:
        head = struct.pack("<QBBBBHBB", 7, kind[0], transfer, endpoint, 9, 3, 0 if setup else 0x2D, 0)
        head += struct.pack("<qiiII", 1700000000, 0, 0, len(payload), len(payload))
        head += (setup or bytes(8)) + bytes(16)
        return head + payload

    shb = block(0x0A0D0D0A, struct.pack("<IHHq", 0x1A2B3C4D, 1, 0, -1))
    idb = block(1, struct.pack("<HHI", LINKTYPE_USB_LINUX_MMAPPED, 0, 65535))
    setup = struct.pack("<BBHHH", 0x40, 0x04, 0x0082, 0, 2)
    events = [event(b"S", 0x00, 2, b"\x01\x02", setup), event(b"C", 0x81, 3, b"abcdef")]
    out = shb + idb
    for i, e in enumerate(events):
        out += block(6, struct.pack("<IIIII", 0, 0, i * 500, len(e), len(e)) + e)
    return out


def selftest(verbose: bool = False) -> int:
    """Prove interne contro gli scanner finti. Restituisce il numero di prove fallite."""
    _need_numpy()
    _pil()
    results: list = []

    def check(name: str) -> Callable:
        def wrap(fn: Callable[[], None]) -> Callable[[], None]:
            started = time.monotonic()
            try:
                fn()
                results.append((name, None, time.monotonic() - started))
            except Exception as exc:   # ogni prova è indipendente
                import traceback
                results.append((name, f"{type(exc).__name__}: {exc}", time.monotonic() - started))
                if verbose:
                    traceback.print_exc()
            return fn
        return wrap

    def expect(cond: Any, message: str = "condizione non verificata") -> None:
        if not cond:
            raise AssertionError(message)

    def raises(kind: type, fn: Callable[[], Any]) -> Any:
        try:
            fn()
        except kind as exc:
            return exc
        raise AssertionError(f"atteso {kind.__name__}")

    small = Area(0, 0, 60, 40)          # area piccola: prove veloci

    # -- registro --------------------------------------------------------------------------
    @check("registro: rifiuta un driver senza provenienza")
    def _() -> None:
        reg = DriverRegistry()
        raises(ProvenanceError, lambda: reg.register("x", "X", lambda o: None, []))
        raises(ProvenanceError, lambda: reg.register("x", "X", lambda o: None,
                                                     [Provenance("standard_pubblico", "Senza indirizzo")]))

    @check("registro: rifiuta le fonti non ammesse e accetta quelle pubbliche")
    def _() -> None:
        reg = DriverRegistry()
        bad = Provenance("protocollo_pubblico", "Tabelle ricavate dalla decompilazione di un programma",
                         "https://example.org/x")
        raises(ProvenanceError, lambda: reg.register("x", "X", lambda o: None, [bad]))
        raises(ProvenanceError, lambda: reg.register("x", "X", lambda o: None,
                                                     [Provenance("osservazione_propria", "Cattura del mio scanner")]))
        ok = Provenance("osservazione_propria", "Cattura del mio scanner", note="2026-11-21, file prova.pcapng",
                        evidence="0" * 64)
        reg.register("mio", "Mio", lambda o: None, [ok])
        expect(reg.names() == ["mio"] and "osservazione_propria" in reg.report())
        expect(set(REGISTRY.names()) >= {"escl", "escl_usb", "wsd", "ipp_scan", "ica"})

    # -- mDNS ------------------------------------------------------------------------------
    @check("mDNS: nomi compressi, domande e risposte")
    def _() -> None:
        q, _r = dns_parse(dns_query(["_uscan._tcp.local"]))
        expect(q == [("_uscan._tcp.local", DNS_PTR, 0x8001)])
        name = _dns_name("a.local")
        packet = struct.pack("!HHHHHH", 0, 0x8400, 0, 1, 0, 0) + name + \
            struct.pack("!HHIH", DNS_PTR, 1, 60, 5) + b"\x02xy\xc0\x0c"
        expect(dns_parse(packet)[1] == [("a.local", DNS_PTR, "xy.a.local")])
        expect(dns_parse(b"\x00" * 5) == ([], []))
        loop = struct.pack("!HHHHHH", 0, 0, 0, 1, 0, 0) + b"\xc0\x0c" + bytes(10)
        expect(dns_parse(loop)[1] == [])

    services = lambda fake: [("_uscan._tcp.local", "Finto eSCL", "finto.local", fake.port, "127.0.0.1",
                              {"ty": "Finto eSCL 3000", "rs": "eSCL", "uuid": fake.uuid, "vers": "2.63"})]

    @check("mDNS: ricerca con risposte complete e con risposte da completare")
    def _() -> None:
        with FakeEsclScanner() as fake:
            for lazy in (False, True):
                with FakeMdnsResponder(services(fake), lazy=lazy) as responder:
                    found = mdns_browse(ESCL_SERVICE_TYPES, 1.0, target=responder.target)
                    expect(len(found) == 1, f"trovati {len(found)} servizi (lazy={lazy})")
                    s = found[0]
                    expect(s.port == fake.port and s.addresses == ("127.0.0.1",) and s.txt["ty"] == "Finto eSCL 3000")
                    expect(s.name == "Finto eSCL")

    # -- HTTP sul flusso -------------------------------------------------------------------
    @check("HTTP su flusso: lunghezza dichiarata, blocchi, risposta interlocutoria")
    def _() -> None:
        class Canned(ByteStream):
            def __init__(self, reply: bytes) -> None:
                self.reply, self.sent = reply, b""

            def write(self, data: bytes) -> None:
                self.sent += data

            def read(self, size: int, timeout: float) -> bytes:
                piece, self.reply = self.reply[:7], self.reply[7:]
                return piece

        r = StreamHttpChannel(Canned(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nX-A: 1\r\n\r\nhelloEXTRA")).request("GET", "/x")
        expect(r.status == 200 and r.body == b"hello" and r.header("x-a") == "1")
        chunked = b"HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 201 Created\r\nTransfer-Encoding: chunked\r\n" \
                  b"Location: /j/1\r\n\r\n4\r\nabcd\r\n3;x=y\r\nefg\r\n0\r\n\r\n"
        stream = Canned(chunked)
        r = StreamHttpChannel(stream).request("POST", "/y", body=b"<a/>")
        expect(r.status == 201 and r.body == b"abcdefg" and r.header("location") == "/j/1")
        expect(b"Host: localhost\r\n" in stream.sent and b"Content-Length: 4\r\n" in stream.sent)
        raises(DeviceTimeout, lambda: StreamHttpChannel(Canned(b""), timeout=0.2).request("GET", "/z"))

    # -- eSCL ------------------------------------------------------------------------------
    @check("eSCL: capacità e documento delle impostazioni")
    def _() -> None:
        with FakeEsclScanner() as fake, Engine(families=["escl"], mdns=False, escl_urls=[fake.url]) as engine:
            dev = engine.discover()[0]
            with engine.open(dev) as scanner:
                caps = scanner.capabilities
                expect([s.id for s in caps.sources] == ["flatbed", "adf", "adf_duplex"])
                flat = caps.source("flatbed")
                expect(abs(flat.max_width_mm - 215.9) < 0.1 and abs(flat.max_height_mm - 297.0) < 0.2)
                expect(flat.resolutions == (75, 100, 150, 200, 300, 600) and caps.model == "Finto eSCL 3000")
                plan = scanner.plan(ScanSettings(resolution=140, area=Area(10, 20, 50, 30)))
                expect(plan.xres == 150)
                xml = build_escl_settings(plan, scanner.device._sources["flatbed"], "2.63", "image/jpeg", "RGB24")
                root = ET.fromstring(xml)
                expect(_int(_descend(root, "XOffset")) == 118 and _int(_descend(root, "YOffset")) == 236)
                expect(_int(_descend(root, "Width")) == 591 and _text(_descend(root, "InputSource")) == "Platen")
                expect(_descend(root, "Duplex") is None and _text(_descend(root, "DocumentFormatExt")) == "image/jpeg")
                raises(InvalidSettings, lambda: scanner.plan(ScanSettings(options={"sconosciuta": 1})))
                raises(InvalidSettings, lambda: scanner.plan(ScanSettings(source="pellicola")))

    @check("eSCL: una pagina dal piano, a colori")
    def _() -> None:
        with FakeEsclScanner(busy=2) as fake, Engine(families=["escl"], mdns=False, escl_urls=[fake.url]) as engine:
            events: list = []
            with engine.open(engine.discover()[0], status_callback=events.append) as scanner:
                pages = scanner.scan(ScanSettings(resolution=100, area=small)).pages
            expect(len(pages) == 1)
            p = pages[0]
            expect(p.pixels.shape == (157, 236, 3) and p.pixels.dtype == np.uint8, f"forma {p.pixels.shape}")
            expect(p.format.xres == 100 and p.format.color_mode is ColorMode.COLOR and p.format.source == "flatbed")
            expect([e.code for e in events] == [SCANNING, PAGE_DONE])
            expect(fake.last_settings["color"] == "RGB24" and fake.last_settings["format"] == "image/jpeg")
            expect(("DELETE", "/eSCL/ScanJobs/1") in fake.requests, "il lavoro del piano va chiuso")
            expect(p.to_pil().size == (236, 157))

    @check("eSCL: alimentatore, fronte/retro, limite di pagine")
    def _() -> None:
        with FakeEsclScanner(sheets=3) as fake, Engine(families=["escl"], mdns=False, escl_urls=[fake.url]) as engine:
            with engine.open(engine.discover()[0]) as scanner:
                pages = scanner.scan(ScanSettings(source="adf", resolution=75, area=small,
                                                  color_mode=ColorMode.GRAY)).pages
                expect(len(pages) == 3 and all(p.pixels.shape[2] == 1 for p in pages))
                expect([p.format.page for p in pages] == [1, 2, 3])
                expect(fake.last_settings["source"] == "Feeder" and not fake.last_settings["duplex"])
                expect(not any(m == "DELETE" for m, _ in fake.requests), "lavoro finito: niente annullamento")
                fake.sheets = 2
                pages = scanner.scan(ScanSettings(source="adf_duplex", resolution=75, area=small)).pages
                expect([p.format.side for p in pages] == ["front", "back", "front", "back"])
                expect(fake.last_settings["duplex"])
                fake.sheets = 5
                pages = scanner.scan(ScanSettings(source="adf", resolution=75, area=small, max_pages=2)).pages
                expect(len(pages) == 2 and fake.requests[-1][0] == "DELETE")

    @check("eSCL: alimentatore vuoto, inceppamento, scanner occupato")
    def _() -> None:
        with FakeEsclScanner(sheets=0) as fake, Engine(families=["escl"], mdns=False, escl_urls=[fake.url]) as engine:
            with engine.open(engine.discover()[0]) as scanner:
                adf = ScanSettings(source="adf", resolution=75, area=small)
                exc = raises(MediaError, lambda: scanner.scan(adf))
                expect(exc.reason == "no_paper")
                fake.sheets, fake.jam_after = 3, 1
                got: list = []
                exc = raises(MediaError, lambda: got.extend(scanner.iter_pages(adf)))
                expect(exc.reason == "jam" and len(got) == 1, f"motivo {exc.reason}, pagine {len(got)}")
                fake.jammed, fake.jam_after, fake.state = False, None, "Processing"
                raises(DeviceBusy, lambda: scanner.scan(ScanSettings(resolution=75, area=small)))

    @check("eSCL: bianco e nero e 16 bit")
    def _() -> None:
        with FakeEsclScanner(color_modes=("BlackAndWhite1", "Grayscale8", "Grayscale16", "RGB24")) as fake, \
                Engine(families=["escl"], mdns=False, escl_urls=[fake.url]) as engine:
            with engine.open(engine.discover()[0]) as scanner:
                p = scanner.scan(ScanSettings(resolution=75, area=small, color_mode=ColorMode.BW)).pages[0]
                expect(p.format.bit_depth == 1 and set(np.unique(p.pixels)) <= {0, 1} and p.pixels.mean() > 0.5)
                expect(fake.last_settings["color"] == "BlackAndWhite1" and fake.last_settings["format"] == "image/png")
                expect(p.to_pil().mode == "1")
                expect(16 in scanner.capabilities.source("flatbed").bit_depths)
        with FakeEsclScanner(formats=("image/jpeg",), color_modes=("Grayscale8", "RGB24")) as fake, \
                Engine(families=["escl"], mdns=False, escl_urls=[fake.url]) as engine:
            with engine.open(engine.discover()[0]) as scanner:
                p = scanner.scan(ScanSettings(resolution=75, area=small, color_mode=ColorMode.BW)).pages[0]
                expect(fake.last_settings["color"] == "Grayscale8", "senza formato esatto la soglia si fa qui")
                expect(p.format.bit_depth == 1 and set(np.unique(p.pixels)) <= {0, 1})
        with FakeEsclScanner(formats=("application/pdf",)) as fake, \
                Engine(families=["escl"], mdns=False, escl_urls=[fake.url]) as engine:
            with engine.open(engine.discover()[0]) as scanner:
                raises(UnsupportedOperation, lambda: scanner.scan(ScanSettings(resolution=75, area=small)))

    @check("eSCL: annullamento a metà lotto")
    def _() -> None:
        with FakeEsclScanner(sheets=10) as fake, Engine(families=["escl"], mdns=False, escl_urls=[fake.url]) as engine:
            with engine.open(engine.discover()[0]) as scanner:
                token = CancelToken()
                got: list = []

                def run() -> None:
                    for page in scanner.iter_pages(ScanSettings(source="adf", resolution=75, area=small), cancel=token):
                        got.append(page)
                        if len(got) == 2:
                            token.cancel()
                raises(Cancelled, run)
                expect(len(got) == 2 and ("DELETE", "/eSCL/ScanJobs/1") in fake.requests)

    @check("eSCL via USB: stesso protocollo sul flusso, immagini a blocchi")
    def _() -> None:
        with FakeEsclScanner(sheets=2, chunked=True) as fake:
            backend = FakeUsbBackend(fake)
            with Engine(families=["escl_usb"], usb_backend=backend) as engine:
                devices = engine.discover()
                expect(len(devices) == 1 and devices[0].identity.usb_id == "F1F1:0001")
                expect(devices[0].match.family == "escl_usb")
                with engine.open(devices[0]) as scanner:
                    expect(scanner.family == "escl_usb")
                    pages = scanner.scan(ScanSettings(source="adf", resolution=75, area=small)).pages
                    expect(len(pages) == 2 and pages[0].pixels.shape == (118, 177, 3))
                    one = scanner.scan(ScanSettings(resolution=75, area=small)).pages
                    expect(len(one) == 1)
            expect(backend.opened == 1)

    @check("motore: ricerca in rete, apertura da id salvato, scrittura su file")
    def _() -> None:
        with FakeEsclScanner(sheets=3) as fake, FakeMdnsResponder(services(fake)) as responder, \
                tempfile.TemporaryDirectory() as tmp:
            with Engine(families=["escl"], mdns_target=responder.target, discovery_timeout=1.0,
                        probe_ipp_usb_daemon=False) as engine:
                devices = engine.discover()
                expect(len(devices) == 1 and devices[0].label == "Finto eSCL 3000", f"trovati: {devices}")
                expect(devices[0].id == f"net:escl:http://127.0.0.1:{fake.port}/eSCL")
                adf = ScanSettings(source="adf", resolution=75, area=small)
                with engine.open(devices[0]) as scanner:
                    written = scanner.scan_to_file(os.path.join(tmp, "lotto.pdf"), adf)
                    expect(len(written) == 1 and Path(written[0]).read_bytes()[:5] == b"%PDF-")
                saved = devices[0].id
            fake.sheets = 2
            with Engine(families=["escl"], mdns=False) as engine:          # un altro avvio: solo l'id salvato
                with engine.open(saved) as scanner:
                    written = scanner.scan_to_file(os.path.join(tmp, "lotto.tif"), adf)
                    Image = _pil()
                    with Image.open(written[0]) as im:
                        expect(getattr(im, "n_frames", 1) == 2 and im.info.get("dpi", (0, 0))[0] == 75)
                with engine.open_url(fake.url) as scanner:
                    written = scanner.scan_to_file(os.path.join(tmp, "p.png"), ScanSettings(resolution=75, area=small))
                    expect([Path(w).name for w in written] == ["p.png"])
                raises(DeviceDisconnected, lambda: engine.open_url("http://127.0.0.1:9/eSCL"))

    # -- WSD -------------------------------------------------------------------------------
    @check("WSD: ricerca (anche con Resolve), descrizione, capacità")
    def _() -> None:
        for direct in (True, False):
            with FakeWsdScanner(xaddrs_in_probe=direct) as fake:
                eps = wsd_probe(1.0, target=fake.discovery_target)
                expect(len(eps) == 1 and eps[0].xaddrs == (fake.device_url,), f"indirizzi: {eps}")
                meta = wsd_get_metadata(fake.device_url, eps[0].address)
                expect(meta["service"] == fake.service_url and meta["model"] == "Finto WSD 500")
                with Engine(families=["wsd"], wsd_target=fake.discovery_target, discovery_timeout=1.0) as engine:
                    devices = engine.discover()
                    expect(len(devices) == 1 and devices[0].label == "Finto WSD 500 (WSD)")
                    with engine.open(devices[0]) as scanner:
                        expect([s.id for s in scanner.capabilities.sources] == ["flatbed", "adf", "adf_duplex"])
                        flat = scanner.capabilities.source("flatbed")
                        expect(abs(flat.max_width_mm - 215.9) < 0.1 and flat.optical_dpi == 600)

    @check("WSD: piano, alimentatore, fronte/retro, allegato MTOM")
    def _() -> None:
        with FakeWsdScanner(sheets=3) as fake, Engine(families=["wsd"], ws_discovery=False,
                                                      wsd_urls=[fake.service_url]) as engine:
            with engine.open(engine.discover()[0]) as scanner:
                p = scanner.scan(ScanSettings(resolution=100, area=small)).pages
                expect(len(p) == 1 and p[0].pixels.shape in ((157, 236, 3), (158, 236, 3)), f"forma {p[0].pixels.shape}")
                t = fake.last_ticket
                expect(t["format"] == "jfif" and t["source"] == "Platen" and t["color"] == "RGB24")
                expect(t["width"] == 2362 and t["images"] == 1)
                pages = scanner.scan(ScanSettings(source="adf", resolution=75, area=small,
                                                  color_mode=ColorMode.GRAY)).pages
                expect(len(pages) == 3 and fake.last_ticket["images"] == 0 and fake.last_ticket["color"] == "Grayscale8")
                fake.sheets = 2
                pages = scanner.scan(ScanSettings(source="adf_duplex", resolution=75, area=small)).pages
                expect([pg.format.side for pg in pages] == ["front", "back", "front", "back"])
                expect(fake.last_ticket["back"] and fake.last_ticket["source"] == "ADFDuplex")
                p = scanner.scan(ScanSettings(resolution=75, area=small, color_mode=ColorMode.BW)).pages[0]
                expect(fake.last_ticket["format"] == "png" and set(np.unique(p.pixels)) <= {0, 1})
                p = scanner.scan(ScanSettings(resolution=75, area=small, options={"wsd_format": "dib"})).pages[0]
                expect(p.pixels.shape == (118, 177, 3), "la DIB nuda va decodificata")

    @check("WSD: alimentatore vuoto, limite di pagine, annullamento")
    def _() -> None:
        with FakeWsdScanner(sheets=0) as fake, Engine(families=["wsd"], ws_discovery=False,
                                                      wsd_urls=[fake.service_url]) as engine:
            with engine.open(engine.discover()[0]) as scanner:
                adf = ScanSettings(source="adf", resolution=75, area=small)
                expect(raises(MediaError, lambda: scanner.scan(adf)).reason == "no_paper")
                fake.sheets = 5
                expect(len(scanner.scan(adf.with_(max_pages=2)).pages) == 2 and fake.last_ticket["images"] == 2)
                expect(fake.cancelled == [])
                token = CancelToken()

                def run() -> None:
                    for _page in scanner.iter_pages(adf, cancel=token):
                        token.cancel()
                raises(Cancelled, run)
                expect(len(fake.cancelled) >= 1)
                raises(InvalidSettings, lambda: scanner.scan(ScanSettings(area=small, options={"wsd_format": "xps"})))

    @check("WSD: lettura di una risposta in più parti")
    def _() -> None:
        body = b"preambolo\r\n--B1\r\nContent-Type: application/xop+xml\r\n\r\n<a/>\r\n--B1\r\n" \
               b"Content-ID: <i>\r\n\r\n\x00\x01\r\n\x02\r\n--B1--\r\n"
        parts = split_multipart(body, 'multipart/related; boundary="B1"; type="application/xop+xml"')
        expect([d for _h, d in parts] == [b"<a/>", b"\x00\x01\r\n\x02"] and parts[1][0]["content-id"] == "<i>")

    # -- IPP -------------------------------------------------------------------------------
    @check("IPP: codifica e decodifica, raccolte e valori multipli")
    def _() -> None:
        region = ipp_collection({"x-origin": ipp_int(0), "x-dimension": ipp_int(21000)})
        msg = ipp_encode(IPP_OP_CREATE_JOB, 7, [
            (IPP_TAG_OPERATION, [("attributes-charset", IppValue(IPP_CHARSET, "utf-8")),
                                 ("formats", [IppValue(IPP_MIME, "image/jpeg"), IppValue(IPP_MIME, "application/pdf")])]),
            (IPP_TAG_JOB, [("input-attributes", ipp_collection({
                "input-source": ipp_kw("adf"), "input-resolution": ipp_res(300, 300),
                "input-scan-regions": [region, region], "flag": ipp_bool(True)}))])], b"DATI")
        version, code, rid, groups, data = ipp_decode(msg)
        expect(version == (2, 0) and code == IPP_OP_CREATE_JOB and rid == 7 and data == b"DATI")
        expect(_ipp_group(groups, IPP_TAG_OPERATION)["formats"] == ["image/jpeg", "application/pdf"])
        inp = _ipp_group(groups, IPP_TAG_JOB)["input-attributes"][0]
        expect(inp["input-source"] == ["adf"] and inp["input-resolution"] == [(300, 300, 3)] and inp["flag"] == [True])
        expect(len(inp["input-scan-regions"]) == 2 and inp["input-scan-regions"][1]["x-dimension"] == [21000])
        raises(ProtocolError, lambda: ipp_decode(msg[:20]))

    @check("IPP Scan: piano, alimentatore, attese, alimentatore vuoto")
    def _() -> None:
        with FakeIppScanner(sheets=2, busy=1) as fake, Engine(families=["ipp_scan"], mdns=False,
                                                              ipp_scan_uris=[fake.uri]) as engine:
            with engine.open(engine.discover()[0]) as scanner:
                expect([s.id for s in scanner.capabilities.sources] == ["flatbed", "adf", "adf_duplex"])
                p = scanner.scan(ScanSettings(resolution=100, area=Area(10, 20, 60, 40))).pages
                expect(len(p) == 1 and p[0].pixels.shape == (157, 236, 3), f"forma {p[0].pixels.shape}")
                region = fake.last_input["input-scan-regions"]
                expect(region["x-origin"] == [1000] and region["x-dimension"] == [6000])
                expect(region["y-origin"] == [29700 - 2000 - 4000], "origine misurata dal basso")
                expect(fake.last_input["input-source"] == "platen" and fake.last_input["input-color-mode"] == "color")
                pages = scanner.scan(ScanSettings(source="adf", resolution=75, area=small,
                                                  color_mode=ColorMode.GRAY)).pages
                expect(len(pages) == 2 and pages[0].pixels.shape[2] == 1)
                expect(raises(MediaError, lambda: scanner.scan(ScanSettings(source="adf", area=small))).reason
                       == "no_paper")
                fake.sheets = 4
                expect(len(scanner.scan(ScanSettings(source="adf", resolution=75, area=small, max_pages=1)).pages) == 1)
                expect(fake.cancelled == [3], f"annullati: {fake.cancelled}")

    # -- catture USB -----------------------------------------------------------------------
    @check("catture USB: pcap di USBPcap e pcapng di usbmon")
    def _() -> None:
        t = read_usb_capture(_synthetic_usbpcap())
        expect(len(t) == 4 and t[0].transfer == "controllo" and t[0].direction == "<")
        expect(t[0].setup_fields() == {"bmRequestType": 0xC0, "bRequest": 0x0C, "wValue": 0x83, "wIndex": 0,
                                       "wLength": 1})
        expect(t[1].data == b"\x55" and t[2].direction == ">" and t[2].endpoint == 2 and len(t[2].data) == 64)
        expect(t[3].event == "risposta" and t[3].data == bytes(range(40)) and t[3].time == 0.003)
        text = format_usb_capture(t, max_bytes=8)
        expect("valore=0083" in text and "1B 53 00 08" in text and "(+56 byte)" in text)
        expect("blocchi" in usb_capture_summary(t))
        u = read_usb_capture(_synthetic_usbmon_pcapng())
        expect(len(u) == 2 and u[0].setup_fields()["bRequest"] == 4 and u[0].data == b"\x01\x02")
        expect(u[1].data == b"abcdef" and u[1].device == 9 and u[1].bus == 3 and u[1].direction == "<")
        expect(len(read_usb_capture(_synthetic_usbpcap(), device=99)) == 0)
        raises(InvalidSettings, lambda: read_usb_capture(b"non una cattura" * 4))

    # -- immagini --------------------------------------------------------------------------
    @check("immagini: pagina vuota, ritaglio, raddrizzamento")
    def _() -> None:
        page = make_test_page(600, 800, ColorMode.GRAY)
        expect(not is_blank(page) and is_blank(make_test_page(600, 800, ColorMode.GRAY, blank=True)))
        expect(is_blank(make_test_page(600, 800, ColorMode.BW, blank=True)) and not is_blank(
            make_test_page(600, 800, ColorMode.COLOR)))
        canvas = np.full((500, 400, 3), 250, dtype=np.uint8)
        canvas[100:300, 50:350] = 40
        expect(auto_crop(canvas).shape == (200, 300, 3) and auto_crop(canvas, pad_px=5).shape == (210, 310, 3))
        expect(auto_crop(np.full((50, 50, 1), 255, dtype=np.uint8)).shape == (50, 50, 1))
        for angle in (2.0, -3.5):
            tilted = make_test_page(700, 900, ColorMode.GRAY, skew=angle)
            found = estimate_skew(tilted)
            expect(abs(found + angle) <= 0.35, f"inclinazione {angle}: stimata una correzione di {found}")
            fixed = deskew(tilted)
            expect(fixed.shape == tilted.shape and abs(estimate_skew(fixed)) <= 0.35)
        expect(estimate_skew(make_test_page(700, 900, ColorMode.GRAY)) == 0.0)
        expect(estimate_skew(make_test_page(300, 300, ColorMode.GRAY, blank=True)) == 0.0)
        bw = deskew(make_test_page(400, 500, ColorMode.BW, skew=3.0))
        expect(set(np.unique(bw)) <= {0, 1})

    @check("immagini: filtro sulle pagine di una scansione, DIB nuda")
    def _() -> None:
        with FakeEsclScanner(sheets=4, blank_pages=(2, 4)) as fake, \
                Engine(families=["escl"], mdns=False, escl_urls=[fake.url]) as engine:
            with engine.open(engine.discover()[0]) as scanner:
                settings = ScanSettings(source="adf", resolution=75, area=Area(0, 0, 100, 140),
                                        color_mode=ColorMode.GRAY)
                kept = list(clean_pages(scanner.iter_pages(settings), straighten=True, crop=True))
                expect([p.format.page for p in kept] == [1, 2], f"pagine tenute: {len(kept)}")
                expect(kept[0].pixels.shape[1] < 295 and kept[0].format.width == kept[0].pixels.shape[1])
        bmp = encode_test_image(make_test_page(40, 30, ColorMode.COLOR), "image/bmp")
        expect(decode_image(bmp[14:]).shape == (30, 40, 3) and decode_image(bmp).shape == (30, 40, 3))
        gray_bmp = encode_test_image(make_test_page(40, 30, ColorMode.GRAY), "image/bmp")
        expect(decode_image(gray_bmp[14:]).shape[:2] == (30, 40), "DIB con tavolozza")
        raises(UnsupportedOperation, lambda: decode_image(b"%PDF-1.7 ..."))
        raises(ProtocolError, lambda: decode_image(b"spazzatura"))

    # -- insieme ---------------------------------------------------------------------------
    @check("più motori insieme e famiglie assenti")
    def _() -> None:
        with FakeEsclScanner() as a, FakeWsdScanner() as b:
            combined = CombinedEngine(Engine(families=["escl"], mdns=False, escl_urls=[a.url]),
                                      Engine(families=["wsd"], ws_discovery=False, wsd_urls=[b.service_url]))
            with combined:
                devices = combined.discover()
                expect(sorted(d.match.family for d in devices) == ["escl", "wsd"])
                for d in devices:
                    with combined.open(d) as scanner:
                        expect(len(scanner.scan(ScanSettings(resolution=75, area=small)).pages) == 1)
                with combined.open(devices[1].id) as scanner:
                    expect(scanner.family == devices[1].match.family)
        if sys.platform != "darwin":
            engine = Engine(families=["ica"])
            expect(engine.discover() == [] and engine.problems == [])
            expect("ica" not in Engine().families)
        raises(UnsupportedDevice, lambda: Engine(families=["inesistente"]).open("net:inesistente:x"))
        expect(any("inesistente" in p for p in (lambda e: (e.discover(), e.problems)[1])(Engine(families=["inesistente"]))))

    failed = [r for r in results if r[1] is not None]
    for name, error, seconds in results:
        if error is not None or verbose:
            print(f"  {'ERRORE' if error else 'ok':6s} {name}" + (f"\n         {error}" if error else f"  ({seconds:.2f} s)"))
    print(f"{len(results) - len(failed)} prove riuscite su {len(results)}" + ("" if failed else ": OK"))
    return len(failed)


# ==========================================================================================
# Riga di comando
# ==========================================================================================


def doctor() -> int:
    """Controllo dell'ambiente: dipendenze, driver registrati, scanner trovati."""
    print(f"scandrivers_pubblici {__version__} · Python {sys.version.split()[0]} · {sys.platform}")
    missing = 0
    for module, package, needed in (("numpy", "numpy", True), ("PIL", "pillow", True), ("usb", "pyusb", False),
                                    ("ImageCaptureCore", "pyobjc-framework-ImageCaptureCore", False)):
        if module == "ImageCaptureCore" and sys.platform != "darwin":
            continue
        present = _module_available(module)
        kind = "necessario" if needed else "facoltativo"
        print(f"  {'ok     ' if present else 'MANCA  '} {package} ({kind})")
        missing += 1 if needed and not present else 0
    print("Driver registrati:")
    for entry in REGISTRY.entries():
        print(f"  {entry.name:9s} {entry.title}  [{entry.status}]")
    if missing:
        print("Installare ciò che manca con: pip install numpy pillow")
        return 1
    return 0


def _print_devices(engine: Engine) -> list:
    devices = engine.discover()
    if not devices:
        print("Nessuno scanner trovato.")
    for i, d in enumerate(devices, 1):
        print(f"{i:3d}. {d.label}  [{d.match.family if d.match else '?'}]  {d.address.path}")
    for p in engine.problems:
        print(f"  avviso: {p}")
    return devices


def _pick(engine: Engine, which: str) -> Any:
    if which.isdigit():
        devices = engine.discover()
        if not 1 <= int(which) <= len(devices):
            raise UnsupportedDevice(f"dispositivo n. {which} inesistente: ne sono stati trovati {len(devices)}")
        return devices[int(which) - 1]
    return which


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scandrivers_pubblici.py",
        description="Driver per scanner scritti solo da fonti pubbliche: eSCL, WSD-Scan, IPP Scan, macOS.")
    parser.add_argument("-v", "--verbose", action="store_true", help="registro dettagliato")
    parser.add_argument("--escl", action="append", default=[], metavar="URL", help="scanner eSCL per indirizzo")
    parser.add_argument("--wsd", action="append", default=[], metavar="URL", help="servizio di scansione WSD per indirizzo")
    parser.add_argument("--ipp", action="append", default=[], metavar="URI", help="servizio IPP Scan per indirizzo")
    parser.add_argument("--no-search", action="store_true", help="non cercare in rete")
    parser.add_argument("--timeout", type=float, default=2.5, help="secondi di attesa della ricerca in rete")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("doctor", help="controllo dell'ambiente")
    sub.add_parser("list", help="elenco degli scanner")
    p_info = sub.add_parser("info", help="capacità di uno scanner")
    p_info.add_argument("device", help="numero dell'elenco, id o parte del nome")
    p_scan = sub.add_parser("scan", help="scansione su file")
    p_scan.add_argument("device", help="numero dell'elenco, id o parte del nome")
    p_scan.add_argument("-o", "--output", required=True, help="file di uscita (.pdf, .tif, .png, .jpg)")
    p_scan.add_argument("-r", "--resolution", type=int, default=300)
    p_scan.add_argument("-m", "--mode", choices=[m.value for m in ColorMode], default="color")
    p_scan.add_argument("-s", "--source", default=None, help="flatbed, adf, adf_duplex")
    p_scan.add_argument("--pages", type=int, default=None, help="numero massimo di pagine dall'alimentatore")
    p_scan.add_argument("--drop-blank", action="store_true", help="scarta le pagine vuote")
    p_scan.add_argument("--deskew", action="store_true", help="raddrizza le pagine")
    p_scan.add_argument("--crop", action="store_true", help="ritaglia il bordo uniforme")
    sub.add_parser("selftest", help="prove interne, senza scanner")
    sub.add_parser("provenance", help="da dove viene ogni driver")
    p_cap = sub.add_parser("usbcap", help="legge una cattura USB (pcap o pcapng)")
    p_cap.add_argument("file")
    p_cap.add_argument("--device", type=int, default=None, help="tiene solo questo numero di dispositivo")
    p_cap.add_argument("--bytes", type=int, default=32, help="byte mostrati per trasferimento")
    p_cap.add_argument("--summary", action="store_true", help="solo il conteggio per dispositivo ed endpoint")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    command = args.command or "doctor"
    try:
        if command == "selftest":
            return 1 if selftest(args.verbose) else 0
        if command == "provenance":
            print(REGISTRY.report())
            return 0
        if command == "usbcap":
            transfers = read_usb_capture(args.file, device=args.device)
            print(usb_capture_summary(transfers) if args.summary else format_usb_capture(transfers, max_bytes=args.bytes))
            print(f"\nImpronta SHA-256 del file: {capture_fingerprint(args.file)}")
            return 0
        if command == "doctor":
            code = doctor()
            if code:
                return code
        search = not args.no_search
        with Engine(escl_urls=args.escl, wsd_urls=args.wsd, ipp_scan_uris=args.ipp, mdns=search,
                    ws_discovery=search, discovery_timeout=args.timeout) as engine:
            if command in ("doctor", "list"):
                if command == "doctor":
                    print("Scanner trovati:")
                _print_devices(engine)
                return 0
            with engine.open(_pick(engine, args.device)) as scanner:
                if command == "info":
                    caps = scanner.capabilities
                    print(f"{caps.model or scanner.info.label}  [{scanner.family}]")
                    for s in caps.sources:
                        print(f"  {s.id}: {s.label}, {s.max_width_mm:.0f} x {s.max_height_mm:.0f} mm, "
                              f"risoluzioni {', '.join(map(str, s.resolution_list()))}, "
                              f"modi {', '.join(m.value for m in s.color_modes)}, bit {', '.join(map(str, s.bit_depths))}")
                    return 0
                settings = ScanSettings(source=args.source, resolution=args.resolution, color_mode=ColorMode(args.mode),
                                        max_pages=args.pages)
                pages: Iterable = scanner.iter_pages(settings)
                if args.drop_blank or args.deskew or args.crop:
                    pages = clean_pages(pages, drop_blank=args.drop_blank, straighten=args.deskew, crop=args.crop)
                written = save_pages(pages, args.output)
                print("Scritto: " + ", ".join(written) if written else "Nessuna pagina.")
                return 0 if written else 2
    except ScanEngineError as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"Errore: file non trovato: {exc.filename}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
