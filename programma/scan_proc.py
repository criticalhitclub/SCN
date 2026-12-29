"""SCN - una singola passata dello scanner, in un processo separato (cosi' si puo' interrompere).
Uso: scan_proc.py dpi x y w h colore(1/0) file_uscita [backend] [id_dispositivo]
     scan_proc.py --list [--twain]      -> elenco scanner in JSON
     scan_proc.py --trovati             -> che cosa vede ogni driver, in parole, per il registro (5.34)
     scan_proc.py --feeder dpi colore prefisso backend id fronte_retro massimo  -> pagine dall'alimentatore (3.78)
w = h = 0 significa tutto il vetro. Accanto all'immagine scrive file_uscita.json con dpi reali, misure del vetro e nome."""
import sys, os, json, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scanners


def main():
    if sys.argv[1] == '--film-probe':
        res = scanners.film_probe(sys.argv[2] or None, sys.argv[3], sys.argv[4])
        print(json.dumps(res), flush=True)
        return
    if sys.argv[1] == '--feeder':
        # (3.78) scan_proc.py --feeder dpi colore(1/0) prefisso_uscita backend id fronte_retro(1/0) massimo_pagine
        dpi, color, prefix = int(sys.argv[2]), sys.argv[3] == '1', sys.argv[4]
        backend = sys.argv[5] or 'wia'; dev = sys.argv[6] or None
        duplex = sys.argv[7] == '1'; mx = int(sys.argv[8] or 0) or None
        info = scanners.fogli(backend, dev, dpi, prefix, color, duplex, mx, nome=os.environ.get('SCN_SCANNER', ''), log=lambda m: print(m, flush=True))
        with open(prefix + '.json', 'w', encoding='utf-8') as f:
            json.dump(info, f)
        return
    if sys.argv[1] == '--trovati':
        print(json.dumps(scanners.trovati()), flush=True)
        return
    if sys.argv[1] == '--list':
        print(json.dumps(scanners.list_devices(twain_too='--twain' in sys.argv)), flush=True)
        return
    dpi, x, y, w, h = int(sys.argv[1]), *map(float, sys.argv[2:6])
    color = sys.argv[6] == '1'; out = sys.argv[7]
    backend = sys.argv[8] if len(sys.argv) > 8 else 'wia'
    dev = sys.argv[9] if len(sys.argv) > 9 and sys.argv[9] else None
    sc = scanners.open_scanner(backend, dev, log=lambda m: print(m, flush=True))
    scanners.FERMA.controlla()
    try: info = sc.scan(dpi, x, y, w, h, out, color=color)
    except Exception:
        if scanners.FERMA.adesso() and hasattr(sc, 'close'): sc.close()        # (5.33) fermata: si lascia libero lo scanner
        raise
    with open(out + '.json', 'w', encoding='utf-8') as f:
        json.dump(info, f)
    if hasattr(sc, 'close'): sc.close()


def main_o_ferma():
    """(5.33) con STOP l'errore del driver e' quello che ci si aspetta: si esce col codice 6"""
    if os.environ.get('SCN_STOP'): scanners.FERMA.guarda(os.environ['SCN_STOP'])
    try: main()
    except Exception:
        if not scanners.FERMA.adesso(): raise
        sys.stderr.write('SCN-FERMATA\n'); sys.exit(6)


if __name__ == '__main__':
    try:
        main_o_ferma()
    except scanners.ScannerBusy as e:
        why, c, seen = [], e, 0                     # (4.63) il motivo vero (es. l'errore WSD dello scanner), nel registro
        while c is not None and seen < 5:
            t = str(c).strip()
            if t and t != 'SCANNER_OCCUPATO' and t not in why: why.append(t)
            c = c.__cause__ or c.__context__; seen += 1
        why = ' · '.join(reversed(why))
        sys.stderr.write('SCANNER_OCCUPATO\n' + (why.replace('\n', ' ')[:400] + '\n' if why else '')); sys.exit(3)
    except scanners.ScannerMissing as e:
        sys.stderr.write('SCANNER_NON_TROVATO\n' + str(e) + '\n'); sys.exit(4)
    except scanners.ScannerDenied as e:                      # (5.34) accesso negato: ne' riavvii ne' altre prove uguali
        sys.stderr.write(f'SCANNER_NEGATO\n{e}\n'); sys.exit(7)
    except scanners.ScannerNeedsUser as e:
        # (3.78) serve la persona (coperchio, carta, alimentatore): niente riavvii, si dice cosa fare
        sys.stderr.write(f'SCANNER_UTENTE:{e.code}:{e}\n'); sys.exit(5)
    except Exception as e:
        msg = str(e)
        if type(e).__name__ in ('ScanBusy', 'BusyError'):  # eSCL / SANE: scanner occupato
            sys.stderr.write('SCANNER_OCCUPATO\n'); sys.exit(3)
        # servizio scanner di Windows inceppato (RPC fallita / occupato) o scanner sparito durante un riavvio
        if '-2147023170' in msg or '-2145320954' in msg or 'procedura remota' in msg.lower() or 'remote procedure' in msg.lower():
            sys.stderr.write('SCANNER_OCCUPATO\n' + msg + '\n'); sys.exit(3)
        if 'non trovato' in msg or '-2145320939' in msg:     # WIA_ERROR_OFFLINE / dispositivo sparito
            sys.stderr.write('SCANNER_NON_TROVATO\n'); sys.exit(4)
        sys.stderr.write(str(e) + '\n'); traceback.print_exc()
        sys.exit(1)
