# PROTOTYPE, not runtime code. eagle, 2026-10-14. numpy (+ PIL only to write PNG files).
"""Side-by-side PNGs for the Alias Meter spike: for one frame's pair crop (480 sensor px), four panels at 1:1 sensor scale:
  1 our RAW view render (crxfast_render, Malvar-He-Cutler, the View Pass on)
  2 the camera JPEG (the CR3's full-size JPEG, same sensor area)
  3 the mosaic G1 - G2 map, G2 resampled onto the G1 positions (band-limited half-px shift), in units of its noise sd
    (grey 0, white +4 sd, black -4 sd), shown at 2x (one plane px = 2 sensor px)
  4 the in-band fine detail hp(G1 + G2s) in units of its noise sd, same scale
Rows: the frames named on the command line.

  $MAGPIE_PY notes/eagle/proto/2026-10-14-alias-meter-png.py OUT.png ITEM:FRAME [ITEM:FRAME ...]
"""

import csv
import importlib.util
import os
import sys

import numpy as np
from PIL import Image

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(REPO), 'magpie-data')


def load(name, fn):
    sp = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


am = load('am', '2026-10-14-alias-meter.py')
run = load('amr', '2026-10-14-alias-meter-run.py')


def panel_of_map(x, sd):
    z = np.clip(x / sd, -4, 4)
    g = ((z + 4) / 8 * 255).astype(np.uint8)
    g = np.repeat(np.repeat(g, 2, 0), 2, 1)
    return np.stack([g] * 3, -1)


def row(item, frame):
    import json

    from field import cr3, framenoise, rawcrop, rawedge, rawrender, tjdec

    S = json.load(open(run.SET))['bursts']
    it = S[int(item) - 1]
    key = run.burst_key(it)
    path = next(f['path'] for f in it['frames'] if os.path.basename(f['path']) == frame)
    x, y, s, part = run.crops_of_picks()[(key, frame)]
    inf = rawcrop.info(path)
    nz = framenoise.measure_file(path, inf)
    a, b = float(nz['a']), float(nz['b_g'])
    cl, ct, _cw, _ch = inf['crop']
    rgb = rawrender.render(path, pruned=False, view_pass=True)
    p1 = rgb[y - ct : y - ct + s, x - cl : x - cl + s]
    jpg = cr3.read_cr3(path)[1]
    p2 = tjdec.decode(jpg, region=(x - cl, y - ct, x - cl + s, y - ct + s), gray=False)
    p2 = np.asarray(p2)
    if p2.ndim == 2:
        p2 = np.stack([p2] * 3, -1)
    # mosaic maps on exactly the crop: decode with the margin, cut back after filtering
    M0 = run.MARGIN
    win = rawcrop.sensor(path, x - M0, y - M0, x + s + M0, y + s + M0)
    pl, off = rawedge.planes_of(win, inf['ph'], (x - M0, y - M0), inf['black'])
    M = am.alias_maps(pl['G1'], pl['G2'], off['G2'], a, b, margin=M0 // 2)
    n = s // 2
    D = M['D'][:n, :n]
    H = M['hpS'][:n, :n]
    p3 = panel_of_map(D, np.sqrt(M['varD'][:n, :n]))
    p4 = panel_of_map(H, np.sqrt(M['varS_hp'][:n, :n]))
    p3 = np.pad(p3, ((0, max(0, s - p3.shape[0])), (0, max(0, s - p3.shape[1])), (0, 0)), constant_values=128)
    p4 = np.pad(p4, ((0, max(0, s - p4.shape[0])), (0, max(0, s - p4.shape[1])), (0, 0)), constant_values=128)
    gap = np.full((s, 8, 3), 255, np.uint8)
    return np.concatenate([p1, gap, p2[:s, :s], gap, p3[:s, :s], gap, p4[:s, :s]], 1), (path, inf['iso'], part)


def main():
    out = sys.argv[1]
    rows, why = [], []
    for spec in sys.argv[2:]:
        item, frame = spec.split(':')
        r, w = row(item, frame)
        rows.append(r)
        why.append((spec, w))
        rows.append(np.full((8, r.shape[1], 3), 255, np.uint8))
    Image.fromarray(np.concatenate(rows[:-1], 0)).save(out)
    for s, w in why:
        print(s, w)
    print('wrote', out)


if __name__ == '__main__':
    main()
