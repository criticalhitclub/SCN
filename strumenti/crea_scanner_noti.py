"""SCN - rifa' programma/scanner_noti.json, l'elenco dei modelli noti con la strada giusta per ognuno (5.34) (strumento di sviluppo).

  python strumenti/crea_scanner_noti.py CARTELLA     CARTELLA contiene, gia' scaricati e scompattati (solo testo, niente si esegue):
      sane/          sane-backends, ramo master                https://gitlab.com/sane-project/backends (qualsiasi copia va bene)
      sane-1.3.1/    la stessa cosa, versione 1.3.1            serve a sapere quali modelli sono arrivati dopo
      sane-airscan/  README.md di sane-airscan                 https://github.com/alexpevzner/sane-airscan
      ipp-usb/       ipp-usb-quirks/*.conf di ipp-usb          https://github.com/OpenPrinting/ipp-usb

Dai file si prendono solo fatti: marca, modello, id USB, driver, stato dichiarato. Lo stato e' la parola della FONTE: SCN non ha provato
questi apparecchi, e nessun testo deve dirlo."""
import sys, os, re, glob, json, time
from dove import PROG

FONTI = [
    {'nome': 'SANE: sane-backends, doc/descriptions', 'url': 'https://gitlab.com/sane-project/backends', 'licenza': 'GPL-2.0-or-later (SANE project)'},
    {'nome': 'SANE: sane-backends, doc/descriptions-external', 'url': 'https://gitlab.com/sane-project/backends', 'licenza': 'GPL-2.0-or-later; utsushi.desc GPL-3.0-or-later (Olaf Meeuwissen)'},
    {'nome': 'sane-airscan: README, compatibility list', 'url': 'https://github.com/alexpevzner/sane-airscan', 'licenza': 'GPL-2.0-or-later with SANE exception (Alexander Pevzner)'},
    {'nome': 'ipp-usb: ipp-usb-quirks', 'url': 'https://github.com/OpenPrinting/ipp-usb', 'licenza': 'BSD-2-Clause (Alexander Pevzner)'}]
NO = {'template', 'test', 'net', 'dll', 'pnm', 'pint', 'v4l', 'v4l2', 'gphoto2', 'dc210', 'dc240', 'dc25', 'dmc', 'qcam', 'stv680', 's9036'}       # non sono scanner, o sono esempi
MARCHE = {'hewlett-packard': 'HP', 'hewlett packard': 'HP', 'epson': 'Epson', 'canon': 'Canon', 'kyocera': 'Kyocera', 'sharp': 'Sharp', 'oki': 'OKI', 'umax': 'UMAX', 'fujitsu': 'Fujitsu', 'mustek': 'Mustek'}
# le note numerate di sane-airscan, ridotte al gesto da fare: a = accendere AirPrint / AirScan nella pagina web, w = accendere WSD, p = WSD si avvia dal pannello, u = solo USB
NOTE = {1: 'a', 2: 'w', 3: 'u', 4: 'w', 5: 'p', 7: 'w', 9: 'a', 10: 'w', 11: 'a', 12: 'w', 13: 'w'}


def marca(m): m = m.strip(); return MARCHE.get(m.lower(), m)
def pulito(ma, mo):
    mo = re.sub(r'\s+', ' ', mo).strip()
    for p in (ma, 'Hewlett-Packard', 'HP' if ma == 'HP' else ma):
        if mo.lower().startswith(p.lower() + ' '): mo = mo[len(p):].strip()
    return mo


def leggi_desc(f):
    """un .desc di SANE -> [(driver, marca, modello, usb, stato)]"""
    t = open(f, encoding='utf-8', errors='replace').read(); out = []; be = ma = None; m = None; tipo = ':scanner'
    for riga in t.splitlines():
        r = re.match(r'\s*:([\w-]+)\s+(.*)', riga)
        if not r: continue
        k, v = r.groups(); q = re.findall(r'"((?:[^"\\]|\\.)*)"', v)
        if k == 'backend' and q: be = q[0]
        elif k == 'devicetype': tipo = v.split(';')[0].strip()
        elif k == 'mfg' and q: ma = marca(q[0]); m = None
        elif k == 'model' and q:
            m = [be, ma, pulito(ma, q[0]), '', '']
            if tipo == ':scanner': out.append(m)
        elif m is not None and k == 'usbid' and len(q) == 2: m[3] = f'{int(q[0], 16):04x}:{int(q[1], 16):04x}'
        elif m is not None and k == 'status': m[4] = v.split(';')[0].strip().lstrip(':')
    return [tuple(x) for x in out if x[1] and x[2]]


def leggi_airscan(f):
    out = []
    for riga in open(f, encoding='utf-8'):
        c = [x.strip() for x in riga.split('|')]
        if len(c) < 4 or c[0] or not c[1] or c[1] in ('Device', 'TODO') or set(c[1]) <= set('-: '): continue
        e, w = c[2].lower().startswith('yes'), c[3].lower().startswith('yes')
        if not (e or w): continue
        no = {int(x) for x in re.findall(r'\[(\d+)\]', c[2] + c[3])}; no |= {9} if 'SHARP MX-3060N' in c[1] else set()
        ma, _, mo = c[1].replace('OKI-', 'OKI ').partition(' '); out.append(('airscan', marca(ma), mo.strip(), '', '+'.join(['escl'] * e + ['wsd'] * w), ''.join(sorted({NOTE[n] for n in no if n in NOTE}))))
    return out


def main(cart):
    righe = {}; cont = {}
    vecchi = {(be, ma, mo) for d in ('descriptions', 'descriptions-external') for f in glob.glob(os.path.join(cart, 'sane-1.3.1', 'doc', d, '*.desc')) for be, ma, mo, _, _ in leggi_desc(f)}
    for d in ('descriptions', 'descriptions-external'):
        for f in sorted(glob.glob(os.path.join(cart, 'sane', 'doc', d, '*.desc'))):
            if os.path.basename(f)[:-5] in NO: continue
            for be, ma, mo, usb, st in leggi_desc(f):
                if be in NO: continue
                righe[(be.lower(), ma, mo, usb)] = [ma, mo, usb, be.lower(), st or 'untested', '' if not vecchi or (be, ma, mo) in vecchi else 'n']
    for be, ma, mo, usb, st, no in leggi_airscan(os.path.join(cart, 'sane-airscan', 'README.md')): righe[(be, ma, mo, usb)] = [ma, mo, usb, be, st, no]
    # ipp-usb: apparecchi che dichiarano IPP over USB ma non lo reggono, o non ci fanno passare la scansione
    guai = []
    for f in sorted(glob.glob(os.path.join(cart, 'ipp-usb', 'ipp-usb-quirks', '*.conf'))):
        nome = None
        for r in open(f, encoding='utf-8'):
            r = r.split('#')[0].strip(); m = re.match(r'\[(.+)\]$', r)
            if m: nome = re.sub(r'^HP Inc\. ', '', m.group(1))
            elif nome and re.match(r'(blacklist|disable-scan)\s*=\s*true', r): guai.append([nome, r.split('=')[0].strip()])
    tutte = sorted(righe.values(), key=lambda r: (r[0].lower(), r[1].lower(), r[3], r[2]))
    testa = {'che_cosa': 'Known scanners and the way to use each one. Facts taken from the public sources below; "stato" is the word of the source, not a test made by SCN.',
             'fonti': FONTI, 'licenza': 'GPL-3.0-or-later', 'fatto_il': time.strftime('%Y-%m-%d'), 'campi': ['marca', 'modello', 'usb', 'driver', 'stato', 'note'],
             'note': 'n = added to SANE after 1.3.1 · a = AirPrint/eSCL to be turned on in the web page · w = WSD to be turned on · p = WSD started from the panel · u = USB only', 'ipp_usb': guai}
    out = os.path.join(PROG, 'scanner_noti.json')
    with open(out + '.tmp', 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(json.dumps(testa, ensure_ascii=False, indent=1)[:-2] + ',\n "modelli": [\n' + ',\n'.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in tutte) + '\n]}\n')
    json.load(open(out + '.tmp', encoding='utf-8')); os.replace(out + '.tmp', out)
    for r in tutte: cont[r[3]] = cont.get(r[3], 0) + 1
    print(f'{out}: {len(tutte)} righe, {len({(r[0].lower(), r[1].lower()) for r in tutte})} modelli per nome, {os.path.getsize(out) // 1024} KB'); print(', '.join(f'{k} {v}' for k, v in sorted(cont.items(), key=lambda x: -x[1])))


if __name__ == '__main__':
    if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]): sys.exit(__doc__)
    main(sys.argv[1])
