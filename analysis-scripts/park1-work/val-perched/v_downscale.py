"""Harness image-downscale notices in all subagent transcripts: are images with long side <= 2000 px (e.g. stage-2
crops up to 1420 px, > 1.15 MP) ever reported as downscaled?"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import glob, re

P = f'{PATHS.TRANSCRIPTS}/'
from collections import Counter

c = Counter()
for fn in glob.glob(P + '*/subagents/*.jsonl'):
    for w, h, w2, h2 in re.findall(r'\[Image: original (\d+)x(\d+), displayed at (\d+)x(\d+)', open(fn).read()):
        w, h = int(w), int(h)
        c[
            (
                'long side > 2000' if max(w, h) > 2000 else 'long side <= 2000',
                '> 1.15 MP' if w * h > 1.15e6 else '<= 1.15 MP',
            )
        ] += 1
print('downscale notices:', dict(c))
