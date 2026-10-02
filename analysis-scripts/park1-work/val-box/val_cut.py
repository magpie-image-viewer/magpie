"""Cut the sampled panels out of the analyst's sheets (same stimulus), enlarge 2x -> panels/."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pandas as pd
from PIL import Image

EYE = f'{PATHS.RAWS}/park1-work/box/eye/'
OUT = f'{PATHS.RAWS}/park1-work/val-box/'
for S, (pw, ph, cols) in {'S3': (1208, 404, 1), 'S1': (724, 364, 2)}.items():
    s = pd.read_csv(OUT + 'sample_%s.csv' % S)
    for _, r in s.iterrows():
        sh = Image.open(EYE + '%s_%02d.jpg' % (S, r.sheet))
        x, y = (r.slot % cols) * pw, (r.slot // cols) * ph
        p = sh.crop((x, y, x + pw, y + ph))
        p = p.resize((pw * 2 if S == 'S1' else int(pw * 1.6), ph * 2 if S == 'S1' else int(ph * 1.6)), Image.LANCZOS)
        p.save(OUT + 'panels/%s_%s.jpg' % (S, r.pid), quality=92)
print('ok')
