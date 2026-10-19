#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Exposure Tone RAW Box on the camera AF box of the park / validation frames.
"""For every frame below ISO 1600 of the AF-box frame tables (af_field frames.csv, rows with a Fusion Score), reads the frame's
own AF box (pairscore.frame_row, as the runtime picks it) and measures the RAW Box inputs on the Exposure Tone grey of the
shipped shrunk luma (2026-10-20-et-score.py), plus the Scoring Tone and JPEG greys on the same region for reference.
Output: {dir/file: dict(etone, raw, jpg)}. No labels.

usage: et-afbox.py --table NAME=frames.csv=ROOT ... --out afbox.json"""

import argparse
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


SC = _load('etscore', os.path.join(HERE, '2026-10-20-et-score.py'))


def measure(p):
    from field import pairscore, rawcrop, rawgate, tjdec

    row, jpg, box, _crop = pairscore.frame_row(p)
    if box is None:
        return None
    SC.M14.LAST_READ.clear()
    m = pairscore._read(p, jpg, row, box, {})
    rd = dict(SC.M14.LAST_READ)
    if m is None or rd.get('inf') is None:
        return None
    reg_ = rawgate.box_region(tuple(int(round(v)) for v in box), rd['inf']['crop'][2], rd['inf']['crop'][3])
    if reg_ is None:
        return None
    Rd, _ib, bx = reg_
    fr = dict(
        bx=list(bx),
        iso=row.get('iso'),
        row={k: row.get(k) for k in ('iso', 'fnum', 'fl', 'sensor_diag', 'img_w', 'img_h', 'exp_s')},
    )
    y, _f, _b = SC.X.lumas(p, Rd, rd)
    return dict(
        etone=SC.feats3(SC.ET.exposure_tone(y), fr),
        raw=SC.feats3(rawcrop.tone_m(y), fr),
        jpg=SC.feats3(tjdec.decode_gray(jpg, Rd), fr),
    )


def main():
    import numpy as np
    import pandas as pd

    ap = argparse.ArgumentParser()
    ap.add_argument('--table', action='append', default=[])
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    res = json.load(open(a.out)) if os.path.isfile(a.out) else {}
    n = 0
    for spec in a.table:
        _name, path, root = spec.split('=', 2)
        f = pd.read_csv(path, low_memory=False)
        ok = np.isfinite(f['mg_uhat'].to_numpy(float)) & (f['iso'].to_numpy(float) < 1600)
        for d, fn in zip(f['dir'][ok], f['file'][ok]):
            key = f'{d}/{fn}'
            if key in res:
                continue
            cands = [os.path.join(root, str(d), str(fn))] + [
                os.path.join(root, b, str(d), str(fn)) for b in ('iso-lt1600', 'iso-1600-5000', 'iso-ge6400')
            ]
            p = next((c for c in cands if os.path.isfile(c)), None)
            try:
                res[key] = measure(p) if p else dict(error='missing')
            except Exception as e:
                res[key] = dict(error=repr(e))
            n += 1
            if n % 50 == 0:
                print(n, key, res[key], flush=True)
                with open(a.out + '.new', 'w') as fo:
                    json.dump(res, fo)
                os.replace(a.out + '.new', a.out)
    with open(a.out + '.new', 'w') as fo:
        json.dump(res, fo)
    os.replace(a.out + '.new', a.out)


if __name__ == '__main__':
    main()
