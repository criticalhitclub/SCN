"""SCN - aiutante per lo scontorno in parallelo (3.76).

Un processo separato che fa SOLO lo scontorno: riceve la grezza di una foto, chiama engine.straighten_and_cut (lo stesso
codice di sempre, quindi lo stesso risultato al pixel) e restituisce foto, sagoma, angolo e i dati del taglio.
SCN ne tiene aperti alcuni (tanti quanti la macchina regge) e ci manda le foto di una passata tutte insieme: invece di
una dopo l'altra, lavorano contemporaneamente.

Protocollo: sullo standard input e sullo standard output, messaggi pickle preceduti dalla lunghezza (8 byte). Quello che
il motore stampa va sullo standard error, mai nel canale dei messaggi."""
import os, sys, time, struct, pickle, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)


def _read_exact(f, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = f.read(n - len(buf))
        if not chunk: return None
        buf.extend(chunk)
    return bytes(buf)


def main():
    proto_in = os.fdopen(os.dup(0), 'rb', buffering=0)
    proto_out = os.fdopen(os.dup(1), 'wb', buffering=0)
    try:
        err = sys.stderr if sys.stderr is not None else open(os.devnull, 'w')
        os.dup2(err.fileno(), 1)                      # tutto quello che viene stampato va fuori dal canale
    except Exception:
        pass
    sys.stdout = sys.stderr if sys.stderr is not None else open(os.devnull, 'w')

    def send(obj):
        data = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
        proto_out.write(struct.pack('<Q', len(data))); proto_out.write(data); proto_out.flush()

    try:
        import numpy  # noqa: F401
        import cv2    # noqa: F401
        import engine
        engine.MEMO_OK = True                     # (4.86) il laboratorio riusa la parte lunga gia' fatta
        nt = int(os.environ.get('SCN_CV_THREADS') or 0)
        if nt > 0: cv2.setNumThreads(nt)          # piu' aiutanti insieme: ognuno usa la sua parte dei processori
    except Exception:
        send(('err', traceback.format_exc())); return
    send(('ready', os.getpid()))
    if os.name != 'nt':                       # (4.17) Mac/Linux: se SCN viene chiuso di colpo, l'aiutante non resta acceso
        import threading
        ppid = os.getppid()
        def _watch():
            while True:
                time.sleep(2)
                if os.getppid() != ppid: os._exit(0)
        threading.Thread(target=_watch, daemon=True).start()
    while True:
        hdr = _read_exact(proto_in, 8)
        if hdr is None: return
        data = _read_exact(proto_in, struct.unpack('<Q', hdr)[0])
        if data is None: return
        try:
            job = pickle.loads(data)
            if job == 'quit': return
            t0 = time.time()
            if job.get('fn') == 'cut_engine':         # (4.25) il laboratorio: il motore con le regolazioni di UNA foto
                nt0 = cv2.getNumThreads()
                try:
                    if job.get('threads'): cv2.setNumThreads(int(job['threads']))
                    g, a, ang, lc = engine.cut_engine(*job['args'], **job.get('kw', {}))
                finally:
                    cv2.setNumThreads(nt0)
                send(('ok', (g, a, ang, lc, time.time() - t0)))
                continue
            g, a, ang = engine.straighten_and_cut(*job['args'], **job.get('kw', {}))
            send(('ok', (g, a, ang, dict(engine.LAST_CUT), time.time() - t0)))
        except Exception:
            send(('err', traceback.format_exc()))


if __name__ == '__main__':
    main()
