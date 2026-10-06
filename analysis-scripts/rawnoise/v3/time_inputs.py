# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime. numpy only.
"""Step 3 timing: milliseconds per box of the JPEG inputs of J5, measured with time.perf_counter, single thread, on the
round-2 tile boxes (the same JPEG crops feat_tiles.py measures). The library computes fa_tile75, fa_hf, fa_ob and fa_sn in ONE
sharp_measure call (no per-feature switch), so those four share one cost; fa_p is a small model on those features; es is the
burst box edge strength (fastsharp.measures on the same crop, floor 40 as the nearest of the burst floors).
Parts: jpeg_luma (decode of the crop), sharp_measure (cppbox.measure_u8), row/model (cppmodel.row_features + lib_level),
es (fastsharp.measures). Median and q25-q75 over the boxes after one warm-up pass. Usage: time_inputs.py [n_boxes]."""

import os
import sys
import time

import numpy as np

import feat_tiles as FT
import v3lib as L

N = int(sys.argv[1]) if len(sys.argv) > 1 else 60


def main():
    from field import cppbox, cppmodel, fastsharp, tjdec

    rows = FT.load_picks()[:N]
    M = FT.measurer()
    ms = {k: [] for k in ('jpeg_luma', 'sharp_measure', 'row_model', 'es_fastsharp', 'es_numpy')}
    from field import sharp

    for rep in range(2):
        for r in rows:
            rel = r['rel']
            it = M.items[rel]
            p = M.prep(rel)
            box = M.box_around(rel, FT.fnum(r['pt_x']), FT.fnum(r['pt_y']), int(float(r['pt_size'])))
            W, H = p['W'], p['H']
            Rd = (max(0, box[0] - 32) & ~1, max(0, box[1] - 32) & ~1, min(W, box[2] + 32), min(H, box[3] + 32))
            t0 = time.perf_counter()
            crop = cppbox.jpeg_luma_u8(p['jpg'], Rd)
            if crop is None:
                crop = tjdec.decode_gray(p['jpg'], Rd)
            t1 = time.perf_counter()
            lb = (box[0] - Rd[0], box[1] - Rd[1], box[2] - Rd[0], box[3] - Rd[1])
            rc, f = cppbox.measure_u8(crop, lb, it['iso'])
            t2 = time.perf_counter()
            row = cppmodel.row_features(f.as_dict() if rc == 0 else {})
            cppmodel.lib_level(row)
            t3 = time.perf_counter()
            fastsharp.measures(crop, lb)
            t4 = time.perf_counter()
            sharp.measures(crop, lb)
            t5 = time.perf_counter()
            if rep:
                for k, v in zip(ms, (t1 - t0, t2 - t1, t3 - t2, t4 - t3, t5 - t4)):
                    ms[k].append(1e3 * v)
    out = [
        '# step 3 timing: JPEG inputs of J5, ms per box (time.perf_counter, one thread, after a warm-up pass)',
        '',
        f'Boxes {len(rows)} (round-2 tile boxes). Crop = box + 32 px margin.',
        '',
        '| part | feeds | median ms | q25-q75 ms | mean ms |',
        '|---|---|---|---|---|',
    ]
    feeds = dict(
        jpeg_luma='all (shared decode)',
        sharp_measure='fa_tile75, fa_hf, fa_ob (and fa_sn for Ln) in one call',
        row_model='fa_p (model on the library features)',
        es_fastsharp='es (C kernel pass)',
        es_numpy='es (numpy reference path)',
    )
    for k, v in ms.items():
        a = np.array(v)
        out.append(
            f'| {k} | {feeds[k]} | {np.median(a):.3f} | {np.percentile(a, 25):.3f}-{np.percentile(a, 75):.3f} | {a.mean():.3f} |'
        )
    out.append('')
    open(os.path.join(L.V3, 'step3_timing.md'), 'w').write('\n'.join(out) + '\n')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
