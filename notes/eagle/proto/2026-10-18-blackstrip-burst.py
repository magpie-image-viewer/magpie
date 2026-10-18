#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). rb_sn vs the black-strip prediction on one burst's AF boxes.
"""usage: blackstrip-burst.py OUT_DIR CR3 [CR3 ...]
Per frame: ISO, the AF box, rb_sn (measured as the runtime), sn_pred (flat-box simulation through the runtime chain),
sn_cf (closed form), the per-plane medians, a and b, and the RAW Noise blocks the library used (their grey, range and
sigma). Writes OUT_DIR/burst.json and, per frame, OUT_DIR/<name>-blocks.png (the box grey with the used blocks marked)."""

import importlib.util
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('bsln', os.path.join(HERE, '2026-10-18-blackstrip-ln.py'))
bsln = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bsln)


def png(path, grey, blocks, origin):
    """the grey with used blocks outlined in white, other unclipped blocks dimmed"""
    from PIL import Image

    rgb = np.stack([grey] * 3, -1).astype(np.float32)
    ox, oy = origin
    for b in blocks:
        x0, y0 = int(b['x0']), int(b['y0'])
        sl = (slice(y0, y0 + 16), slice(x0, x0 + 16))
        if b['used']:
            rgb[sl[0], sl[1], 0] = 0.5 * rgb[sl[0], sl[1], 0] + 127
            rgb[y0, x0 : x0 + 16] = (255, 0, 0)
            rgb[y0 : y0 + 16, x0] = (255, 0, 0)
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(path)


def main():
    from field import pairscore

    out_dir = sys.argv[1]
    os.makedirs(out_dir, exist_ok=True)
    res = []
    # pass 1: the frames' own a (step 1), for the pool fill of the frames without one (runtime step 2, same ISO)
    own = {}
    for p in sys.argv[2:]:
        row, _jpg, box, _o = pairscore.frame_row(p)
        from field import rawgate

        rd = rawgate._noise_read(
            p, dict(af_mode='single', af_boxes=','.join(str(int(round(v))) for v in box), iso=row['iso']), window=box
        )
        a, st = bsln.noise_line(p, rd)
        if st == 'frame':
            own.setdefault(row['iso'], []).append(a)
    pool = {k: float(np.median(v)) for k, v in own.items()}
    allv = [x for v in own.values() for x in v]
    for p in sys.argv[2:]:
        row, _jpg, box, _o = pairscore.frame_row(p)
        fill = pool.get(row['iso'])
        if fill is None and allv:  # runtime step 3: slope a / ISO times ISO
            fill = float(np.median([x / k for k, v in own.items() for x in v])) * row['iso']
        r = bsln.measure(p, box, row['iso'], want_map=True, a_fill=fill)
        nm = r.pop('nmap')
        grey = r.pop('grey')
        bl = nm['blocks']
        used = bl[bl['used'] == 1]
        allb = bl[bl['clipped'] == 0]
        r.update(
            file=os.path.basename(p),
            iso=row['iso'],
            box=[float(v) for v in box],
            n_blocks=int(len(bl)),
            n_used=int(len(used)),
            used_grey_med=float(np.median(used['grey'])),
            used_grey_q=[float(v) for v in np.percentile(used['grey'], [10, 90])],
            all_grey_med=float(np.median(allb['grey'])),
            used_range_med=float(np.median(used['range'])),
            all_range_med=float(np.median(allb['range'])),
            used_sigma_med=float(np.median(used['sigma'])),
            dark_share=float(np.mean(used['grey'] < 60)),
            nm_sigma=float(nm['scored']),
        )

        # the noise each used block would show if it were flat at its own grey: tone slope at its grey over the slope
        # at the median grey (118.4 = sRGB of 0.18), times sn_pred; the used blocks' predicted median
        def slope(gv):
            v = np.clip(((np.asarray(gv, float) / 255 + 0.055) / 1.055) ** 2.4, 1e-6, 1)
            return v ** (1 / 2.4 - 1)

        k = slope(used['grey']) / slope(118.4)
        r['tone_factor_med'] = float(np.median(k))
        png(os.path.join(out_dir, r['file'].replace('.CR3', '-blocks.png')), grey, bl, nm['origin'])
        res.append(r)
        print(
            f"{r['file']} iso {r['iso']} rb_sn {r['rb_sn']:.2f} sn_pred {r['sn_pred']:.2f} sn_cf {r['sn_cf']:.2f} "
            f"a {r['a']:.3f} ({r['step']}) m_G {r['m'][1]:.0f} used {r['n_used']}/{r['n_blocks']} grey used {r['used_grey_med']:.0f} "
            f"all {r['all_grey_med']:.0f} range used {r['used_range_med']:.1f} tonef {r['tone_factor_med']:.2f}",
            flush=True,
        )
    with open(os.path.join(out_dir, 'burst.json'), 'w') as f:
        json.dump(res, f, indent=1)


if __name__ == '__main__':
    main()
