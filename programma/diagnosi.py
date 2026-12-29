# SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-or-later
"""SCN - diagnosi dello scanner. Scrive tutto in diagnosi.txt (nella stessa cartella)."""
import os, sys, subprocess, traceback, time, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'diagnosi.txt')
lines = []


def w(s=''):
    lines.append(str(s)); print(s, flush=True)


def ps(cmd, t=60):
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-Command', cmd], capture_output=True, text=True, timeout=t)
        return (r.stdout or '') + (r.stderr or '')
    except Exception as e:
        return f'ERRORE: {e}'


w(f'DIAGNOSI SCN  {datetime.datetime.now():%Y-%m-%d %H:%M:%S}')
w(f'python {sys.version}')
w(f'eseguibile {sys.executable}')
w('\n== componenti del pacchetto')
import platform, macchina
w(f'windows {platform.platform()}  cpu {macchina.descrivi()}  core {os.cpu_count()}')
for mod, what in (('numpy', 'calcolo'), ('cv2', 'immagini (OpenCV)'), ('PIL', 'file PNG/TIFF'), ('onnxruntime', 'reti neurali'),
                  ('win32com.client', 'driver WIA'), ('rapidocr', 'lettura retro (PP-OCRv6)'), ('rapidocr_onnxruntime', 'lettura retro (vecchio motore)'),
                  ('tkinter', 'finestre di scelta file')):
    try:
        m = __import__(mod)
        v = getattr(m, '__version__', '') or getattr(getattr(m, 'version', None), '__version__', '') if mod != 'win32com.client' else ''
        w(f'  OK   {mod:22s} {what}  {v}')
    except Exception as e:
        w(f'  --   {mod:22s} {what}: {type(e).__name__}: {str(e)[:120]}')
try:
    import onnxruntime as ort
    w(f'  onnxruntime providers: {ort.get_available_providers()}')
except Exception:
    pass
for f in ('modelli/yunet.onnx', 'modelli/resnet50_imagenet.onnx', 'modelli/verso.npz', 'modelli/verso_base.npz', 'py32/python.exe', 'py32/twain/__init__.py',
          'modelli/llama/vulkan/llama-server.exe', 'modelli/llama/cpu/llama-server.exe'):
    p = os.path.join(HERE, f)
    w(f'  {"OK" if os.path.exists(p) else "--":4s} {f}' + (f'  {os.path.getsize(p) // 1024} KB' if os.path.exists(p) else ''))
try:
    import json
    d = os.path.join(HERE, 'modelli', 'gguf')
    if os.path.isdir(d):
        w('  modelli lettura profonda: ' + ', '.join(f'{x} ({os.path.getsize(os.path.join(d, x)) // 2**20} MB)' for x in os.listdir(d) if x.endswith('.gguf')))
except Exception:
    pass
w('\n== scheda video (per la lettura profonda)')
w(ps("Get-CimInstance Win32_VideoController | Format-List Name,AdapterRAM,DriverVersion"))
w(ps("Get-CimInstance Win32_ComputerSystem | Format-List TotalPhysicalMemory"))
w('\n== servizio scanner di Windows (stisvc)')
w(ps('sc.exe query stisvc; sc.exe qc stisvc'))
w('\n== dispositivi immagine (scanner) visti da Windows')
w(ps("Get-PnpDevice -Class Image -ErrorAction SilentlyContinue | Format-List FriendlyName,Status,Problem,ConfigManagerErrorCode,Present,InstanceId"))
w('\n== tutto cio che si chiama EPSON o ha VID_04B8 (anche scollegato)')
w(ps("Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -like '*EPSON*' -or $_.InstanceId -like '*VID_04B8*' } | Format-List FriendlyName,Class,Status,Problem,Present,InstanceId"))
w('\n== apparecchi USB che gli elenchi pubblici danno per scanner (5.34)')
try:
    import scanner_noti
    for x in scanner_noti.non_pronti([]):
        w(f'  {x["nome"]} ({x["vid"]}:{x["pid"]})')
        for f in x['frasi']: w(f'     {f}')
except Exception as e:
    w(f'  non letti: {e}')
w('\n== processi che possono tenere occupato lo scanner')
w(ps("Get-Process | Where-Object { $_.Name -match 'escndv|escfg|EEventManager|EPSON|python|pythonw' } | Format-Table Id,Name,StartTime -AutoSize"))
w('\n== WIA: elenco dispositivi')
try:
    import pythoncom, win32com.client
    pythoncom.CoInitialize()
    dm = win32com.client.Dispatch('WIA.DeviceManager')
    w(f'dispositivi WIA: {dm.DeviceInfos.Count}')
    for i in range(1, dm.DeviceInfos.Count + 1):
        di = dm.DeviceInfos.Item(i)
        w(f'  {i}: tipo={di.Type} nome={di.Properties("Name").Value} id={di.DeviceID}')
    def dump_props(obj, ind):
        for p in obj.Properties:
            try: v = p.Value
            except Exception as e: v = f'<{e}>'
            extra = ''
            try:
                if p.SubType == 2:   # elenco di valori
                    vals = list(p.SubTypeValues); extra = f'  valori={vals[:30]}{"…" if len(vals) > 30 else ""}'
                elif p.SubType == 1:
                    extra = f'  intervallo={p.SubTypeMin}..{p.SubTypeMax} passo {p.SubTypeStep}'
                elif p.SubType == 3:
                    extra = f'  flag={p.SubTypeValues and list(p.SubTypeValues)}'
            except Exception:
                pass
            w(f'{ind}{p.PropertyID:>5} {p.Name} = {v}{extra}')

    def dump_items(items, ind):
        for i in range(1, items.Count + 1):
            it = items.Item(i)
            w(f'{ind}-- ITEM {i}')
            dump_props(it, ind + '   ')
            try:
                if it.Items.Count: dump_items(it.Items, ind + '      ')
            except Exception:
                pass

    if dm.DeviceInfos.Count:
        w('\n== WIA: tutte le proprieta dello scanner e delle sue parti (piano, pellicola...)')
        try:
            dv = dm.DeviceInfos.Item(1).Connect()
            dump_props(dv, '   ')
            dump_items(dv.Items, '   ')
            del dv
        except Exception as e:
            w(f'  non riesco a leggere le proprieta: {e}')
        w('\n== WIA: provo a collegarmi e a fare una passata piccolissima (1x1 pollice, 50 dpi)')
        di = dm.DeviceInfos.Item(1)
        t = time.time()
        try:
            dev = di.Connect(); w(f'  collegato in {time.time() - t:.1f}s')
            it = dev.Items.Item(1)
            for pid, val in ((6146, 1), (6147, 50), (6148, 50), (6149, 0), (6150, 0), (6151, 50), (6152, 50)):
                for p in it.Properties:
                    if p.PropertyID == pid:
                        try: p.Value = val
                        except Exception as e: w(f'  proprieta {pid} rifiutata: {e}')
            t = time.time()
            img = it.Transfer('{B96B3CAF-0728-11D3-9D7B-0000F81EF32E}')
            p = os.path.join(HERE, '_diagnosi.png')
            if os.path.exists(p): os.remove(p)
            img.SaveFile(p)
            w(f'  PASSATA RIUSCITA in {time.time() - t:.1f}s -> lo scanner funziona')
        except Exception as e:
            w(f'  PASSATA FALLITA: {e}')
            w(traceback.format_exc())
except Exception as e:
    w(f'WIA non disponibile: {e}')
    w(traceback.format_exc())
w('\n== sorgenti TWAIN')
# (5.0) pytwain (GPL-2.0-only) in un processo a parte: questo ha gia' caricato OpenCV (Apache-2.0) qui sopra. Stesse righe di prima.
TWAIN_PROBE = '''
try:
    import twain
    try:
        import tkinter; root = tkinter.Tk(); root.withdraw()
    except Exception:
        root = 0
    sm = twain.SourceManager(root); print(f'  {sm.source_list}'); sm.close()
except ImportError:
    print('  modulo TWAIN non installato')
except Exception as e:
    print(f'  errore TWAIN: {e}')
'''
try:
    r = subprocess.run([sys.executable, '-c', TWAIN_PROBE], capture_output=True, text=True, timeout=120, encoding='utf-8',
                       errors='replace', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    for ln in (r.stdout or '').rstrip('\n').splitlines() or ['  errore TWAIN: nessuna risposta ' + (r.stderr or '').strip()[-300:]]: w(ln)
except Exception as e:
    w(f'  errore TWAIN: {e}')
w('\n== fine')
open(OUT, 'w', encoding='utf-8').write('\n'.join(lines))
