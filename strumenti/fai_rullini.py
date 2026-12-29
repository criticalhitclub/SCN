"""SCN - rifa' la cartella "rullini" (strumento di sviluppo, non serve per usare il programma).

Prende dalla RawTherapee Film Simulation Collection (HaldCLUT.zip di rawtherapee.com, CC BY-SA 4.0) i rullini scelti qui sotto, nella versione
normale (non tirata ne' sottoesposta), e li riduce da 144 a 36 passi per lato: HaldCLUT di livello 6, 216 x 216 pixel.

  python strumenti/fai_rullini.py CARTELLA_HaldCLUT"""
import os, sys
from dove import PROG as ROOT; sys.path.insert(0, ROOT); sys.dont_write_bytecode = True
import numpy as np, cv2, lut
S = {'negative': ['Kodak/Kodak Portra 160 2=Kodak Portra 160', 'Kodak/Kodak Portra 160 NC 2=Kodak Portra 160 NC', 'Kodak/Kodak Portra 160 VC 2=Kodak Portra 160 VC', 'Kodak/Kodak Portra 400 2=Kodak Portra 400',
                  'Kodak/Kodak Portra 400 NC 2=Kodak Portra 400 NC', 'Kodak/Kodak Portra 400 VC 2=Kodak Portra 400 VC', 'Kodak/Kodak Portra 800 2=Kodak Portra 800', 'Kodak/Kodak Ektar 100', 'Kodak/Kodak Elite Color 200',
                  'Kodak/Kodak Elite Color 400', 'Fuji/Fuji 160C 2=Fuji 160C', 'Fuji/Fuji 400H 2=Fuji 400H', 'Fuji/Fuji 800Z 2=Fuji 800Z', 'Fuji/Fuji Superia 100 2=Fuji Superia 100', 'Fuji/Fuji Superia 200',
                  'Fuji/Fuji Superia 400 2=Fuji Superia 400', 'Fuji/Fuji Superia 800 2=Fuji Superia 800', 'Fuji/Fuji Superia 1600 2=Fuji Superia 1600', 'Fuji/Fuji Superia Reala 100', 'Agfa/Agfa Vista 200',
                  'Agfa/Agfa Ultra Color 100', 'Lomography/Lomography Redscale 100'],
     'slide': ['Kodak/Kodak Kodachrome 25', 'Kodak/Kodak Kodachrome 64', 'Kodak/Kodak Kodachrome 200', 'Kodak/Kodak E-100 GX Ektachrome 100', 'Kodak/Kodak Ektachrome 100 VS', 'Kodak/Kodak Elite Chrome 200',
               'Kodak/Kodak Elite Chrome 400', 'Fuji/Fuji Velvia 50', 'Fuji/Fuji Velvia 100 Generic=Fuji Velvia 100', 'Fuji/Fuji Provia 100F', 'Fuji/Fuji Provia 400X', 'Fuji/Fuji Astia 100F', 'Fuji/Fuji Sensia 100',
               'Agfa/Agfa Precisa 100', 'Lomography/Lomography X-Pro Slide 200'],
     'instant': ['Polaroid/Polaroid 669 3=Polaroid 669', 'Polaroid/Polaroid 690 3=Polaroid 690', 'Polaroid/Polaroid PX-70 3=Polaroid PX-70', 'Polaroid/Polaroid PX-680 3=Polaroid PX-680',
                 'Polaroid/Polaroid Time Zero (Expired) 4=Polaroid Time Zero (Expired)', 'Polaroid/Polaroid Polachrome', 'Fuji/Fuji FP-100c 3=Fuji FP-100c'],
     'bw': ['Kodak/Kodak TRI-X 400 2=Kodak Tri-X 400', 'Kodak/Kodak T-Max 100', 'Kodak/Kodak T-Max 400', 'Kodak/Kodak TMAX 3200 2=Kodak T-Max 3200', 'Kodak/Kodak BW 400 CN', 'Kodak/Kodak HIE (HS Infra)', 'Ilford/Ilford HP5 2=Ilford HP5',
            'Ilford/Ilford FP4 Plus 125', 'Ilford/Ilford Pan F Plus 50', 'Ilford/Ilford Delta 100', 'Ilford/Ilford Delta 400', 'Ilford/Ilford Delta 3200 2=Ilford Delta 3200', 'Ilford/Ilford XP2', 'Fuji/Fuji Neopan Acros 100',
            'Fuji/Fuji Neopan 1600 2=Fuji Neopan 1600', 'Agfa/Agfa APX 25', 'Agfa/Agfa APX 100', 'Rollei/Rollei Retro 80s', 'Rollei/Rollei Ortho 25', 'Rollei/Rollei IR 400', 'Polaroid/Polaroid 665 3=Polaroid 665',
            'Fuji/Fuji FP-3000b 3=Fuji FP-3000b']}
q = np.linspace(0, 1, 36); B, V, R = np.meshgrid(q, q, q, indexing='ij'); G = np.stack([R, V, B], -1).reshape(-1, 3); tot = n_ = 0
for g, v in S.items():
    os.makedirs(os.path.join(ROOT, 'rullini', g), exist_ok=True)
    for x in v:
        da, _, a = x.partition('='); a = a or os.path.basename(da)
        with open(os.path.join(sys.argv[1], 'Black-and-White' if g == 'bw' else 'Color', *da.split('/')) + '.png', 'rb') as fh: t = lut.leggi_hald(fh.read())['tre'].astype(np.float32)
        s = np.round(lut._tetra(t, (G * (t.shape[0] - 1)).astype(np.float32)) * 255).astype(np.uint8).reshape(216, 216, 3)
        if (s[..., 0] == s[..., 1]).all() and (s[..., 1] == s[..., 2]).all(): s = s[..., 0]
        else: s = s[..., ::-1]
        b = cv2.imencode('.png', s, [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tobytes(); tot += len(b); n_ += 1
        with open(os.path.join(ROOT, 'rullini', g, a + '.png'), 'wb') as fh: fh.write(b)
print(n_, 'rullini,', round(tot / 1e6, 1), 'MB')
