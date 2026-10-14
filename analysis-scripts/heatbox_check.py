# THROWAWAY prototype check (Heat Box exports of sharplib, field/heatlib_box.py); not part of the runtime.
"""Acceptance check of the three Heat Box exports on real CR3 frames. For each frame: the RAW Box grey image of the AF
box (rawgate.box_features' own input) goes to edge_map and noise_map and the tiles are compared with the scored es_q75
and noise_sigma of cppbox.measure_u8; the AF window mosaic goes to detail_map and its sums and lum_r2post /
lum_z2_log10 are compared with rawfeat_cpp.lum_features and rawfeat.lum_from_sums. Prints one block per frame with the
parity numbers and the median timing per export. Usage (from the repository root, with magpie-data/agent-env.sh sourced):
    python analysis-scripts/heatbox_check.py FRAME.CR3 [FRAME.CR3 ...]"""

import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from field import cppbox, fastframe, heatlib_box as hb, rawcrop, rawfeat, rawfeat_cpp, rawgate  # noqa: E402


def med_ms(fn, n=5):
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        r = fn()
        ts.append(1e3 * (time.perf_counter() - t))
    return float(np.median(ts)), r


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-300)


def one(path):
    row = fastframe.analyse(path, blur=False)
    iso = float(row['iso'])
    box = [round(float(v)) for v in row['af_boxes'].split(';')[0].split(',')]
    print(f'\n== {os.path.basename(path)} ISO {iso:.0f} box {box}')
    rd = rawgate._noise_read(path, row)
    inf, est, obv, win = rd['inf'], rd['est'], rd['obv'], rd['win']
    sx0, sy0, sx1, sy1 = rd['window']
    a = float(est['a'])
    cw, ch = inf['crop'][2], inf['crop'][3]
    Rd, ib, bx = rawgate.box_region(box, cw, ch)
    img = rawcrop.box_grey(path, Rd, black=inf['black'], shrink=None)
    print(f'RAW Box grey {img.shape[1]}x{img.shape[0]}, box in it {tuple(bx)}; Frame Noise a={a:.5g}')

    # 1 AF box edges
    t_ref, (rc, f) = med_ms(lambda: cppbox.measure_u8(img, bx, iso))
    d = f.as_dict()
    t_e, e = med_ms(lambda: hb.edge_map(img, bx, iso))
    tl = e['tiles']
    q = tl[tl['qualified'] == 1]['value']
    v75 = float(np.quantile(q.astype(np.float64), 0.75)) if len(q) else math.nan
    print(
        f"edges: tiles {len(tl)} qualified {e['n_qualified']} | es_q75 scored {d['es_q75']!r} export-scored "
        f"{e['scored']['es_q75']!r} recomputed {e['es_q75']!r} (numpy lerp quantile {v75:.7g}); "
        f"es_q50 {d['es_q50']!r}/{e['es_q50']!r} es_max {d['es_max']!r}/{e['es_max']!r}"
    )
    print(
        f"  bit-identical recompute: q75 {np.float32(e['es_q75']) == np.float32(d['es_q75'])}, "
        f"scored copy: {np.float32(e['scored']['es_q75']) == np.float32(d['es_q75'])}; "
        f"ms scored {t_ref:.2f} export {t_e:.2f} (library {e['ms']:.2f})"
    )
    # 3 noise
    t_n, nz = med_ms(lambda: hb.noise_map(img, bx, iso))
    bl = nz['blocks']
    used = bl[bl['used'] == 1]
    sg = float(np.median(used['sigma'].astype(np.float64))) / 0.62 if len(used) else math.nan
    print(
        f"noise: blocks {len(bl)} ({nz['blocks_x']}x{nz['blocks_y']}) used {nz['n_used']} clipped {int((bl['clipped'] == 1).sum())} "
        f"| noise_sigma (rb_sn) scored {d['noise_sigma']!r} export {nz['noise_sigma']!r} scored copy {nz['scored']!r} "
        f"numpy median/0.62 {sg:.7g}; ms {t_n:.2f} (library {nz['ms']:.2f})"
    )
    # 2 RAW Detail
    black = inf['black']
    t_l, lf = med_ms(lambda: rawfeat_cpp.lum_features(win, inf['ph'], black, obv, a, origin=(sx0, sy0)))
    t_d, dm = med_ms(lambda: hb.detail_map(win, inf['ph'], (sx0, sy0), black, obv, a, tile_px=64))
    print(
        f"detail: window {win.shape[1]}x{win.shape[0]} tiles {len(dm['tiles'])} ({dm['n_tx']}x{dm['n_ty']}); "
        f"sum(tiles) S_B2 {dm['tiles']['s_b2'].sum():.9g} vs scored {lf['S_B2']:.9g} (rel {rel(dm['tiles']['s_b2'].sum(), lf['S_B2']):.2e}); "
        f"S_REF {dm['tiles']['s_ref'].sum():.9g} vs {lf['S_REF']:.9g} (rel {rel(dm['tiles']['s_ref'].sum(), lf['S_REF']):.2e})"
    )
    print(
        f"  lum_r2post export {dm['lum_r2post']:.7g} scored {lf['lum_r2post']:.7g} (abs {abs(dm['lum_r2post'] - lf['lum_r2post']):.2e}); "
        f"lum_z2_log10 export {dm['lum_z2_log10']:.7g} scored {lf['lum_z2_log10']:.7g} (abs {abs(dm['lum_z2_log10'] - lf['lum_z2_log10']):.2e}); "
        f"ms scored {t_l:.2f} export {t_d:.2f} (library {dm['ms']:.2f})"
    )
    z = rawfeat.lum_from_sums({k: lf[k] for k in rawgate.SUMS_KEYS}, a)
    print(f"  lum_from_sums: r2post {z['lum_r2post']:.7g} z2_log10 {z['lum_z2_log10']:.7g}")
    w2s = dm['tiles']['w2_share']
    print(f'  tile w2_share sum {w2s.sum():.6f} (heuristic share, not exact)')


for p in sys.argv[1:]:
    one(p)
