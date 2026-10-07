# SPDX-License-Identifier: GPL-3.0-or-later
"""Spike S2: Edge Gated Cross (masked v1) benchmark on the 854 study dataset.

Evaluates noise-unbiased spatial edge gating on the full-grid G x (R+B) cross spectrum using
sharplib.raw_mosaic_gated_cross. Edges are detected on (R+B)/2 at z >= 5.0 and dilated by 3 half-res px
(6 sensor px) for spatial Gibbs containment. Computes within-burst pair accuracy and AUC overall,
ISO 1600-5000, and ISO >= 6400 against human sharpness grades (target y_a = sharp vs rest).
Saves feature dump to feat_s2.csv and evaluation markdown to eval_s2.md under magpie-data/_scratch/rawnoise/s2_gated.
"""

import csv
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (
    os.path.join(HERE, '..', '..', '..', 'analysis-scripts', 'rawnoise', 'v3'),
    os.path.join(HERE, '..', '..', '..', 'analysis-scripts', 'rawnoise', 'es'),
    os.path.join(HERE, '..', '..', '..', 'analysis-scripts', 'rawnoise'),
    os.path.join(HERE, '..', '..', '..'),
    os.path.join(HERE, '..', '..', '..', '..', 'sharplib', 'python'),
):
    sys.path.insert(0, p)

os.environ.setdefault(
    'MAGPIE_SCRATCH',
    '/home/yaro/personal-repos/r52-viewer/magpie-data/_scratch'
    if os.path.exists('/home/yaro/personal-repos/r52-viewer/magpie-data/_scratch')
    else '/home/yaro/magpie-data/_scratch',
)
os.environ.setdefault('MAGPIE_RAWS', '/home/yaro/r52-raws')
os.environ.setdefault(
    'MAGPIE_SHARPLIB',
    '/home/yaro/personal-repos/r52-viewer/sharplib/build',
)

import es as ES
import rawdetail_v2 as R
import sharplib
import v3lib as L
from field import rawfeat as RF

SCRATCH = os.environ['MAGPIE_SCRATCH']
OUT_DIR = os.path.join(SCRATCH, 'rawnoise', 's2_gated')
os.makedirs(OUT_DIR, exist_ok=True)

Z_PIECE_ACONTRARIO = 5.0
DILATE = 3  # half-res px (6 sensor px)


def dilate(mask, r):
    out = mask.copy()
    for di in range(-r, r + 1):
        for dj in range(-r, r + 1):
            if di * di + dj * dj <= r * r:
                out |= np.roll(np.roll(mask, di, 0), dj, 1)
    return out


def piece_mask(D, a, bD, zone, shape):
    pieces, _ = ES.detect_pieces(D, a, bD, zone)
    m = np.zeros(shape, bool)
    n_qual = 0
    for p in pieces:
        if p['zmean'] >= Z_PIECE_ACONTRARIO:
            m[p['rows'], p['cols']] = True
            n_qual += 1
    return dilate(m, DILATE), n_qual


def run_one(item):
    path, box, y_a, group, iso, v1 = item
    try:
        t0 = time.perf_counter()
        b = R.prepare(path, box)
        offs = R.plane_offsets(b['ph'], b['origin'])
        cfa = (offs[0][0] << 1) | offs[0][1]

        pl, _ = R.split(b['win'], offs, b['black'])
        a = float(b.get('a_frame') or np.nan)
        if not np.isfinite(a):
            a = float(RF.noise_a(b['iso']))
        obv = list(b['obv'])
        zone = ES.window_zone(b)

        Rp, G1, G2, Bp = [np.asarray(p, float) for p in pl]
        H = min(G1.shape[0], G2.shape[0])
        W = min(G1.shape[1], G2.shape[1])

        # Edge detection on (R + B)/2 at z >= 5.0 dilated by 3 half-res px
        RB = 0.5 * (Rp[:H, :W] + Bp[:H, :W])
        mrb, nrb = piece_mask(RB, a / 2.0, (obv[0] + obv[3]) / 4.0, zone, (H, W))

        zone_sensor = (
            int(round(2 * zone[0])),
            int(round(2 * zone[1])),
            int(round(2 * zone[2])),
            int(round(2 * zone[3])),
        )

        table = ([float(b['iso'])], [float(a)])

        # 1. Edge-Gated Cross (S2)
        rc_gated, res_gated = sharplib.raw_mosaic_gated_cross(
            b['win'],
            cfa=cfa,
            black=b['black'],
            ob_var=obv,
            iso=b['iso'],
            table=table,
            zone=zone_sensor,
            mask=mrb.astype(np.uint8),
        )

        # 2. Whole-zone ungated baseline
        rc_zone, res_zone = sharplib.raw_mosaic_gated_cross(
            b['win'],
            cfa=cfa,
            black=b['black'],
            ob_var=obv,
            iso=b['iso'],
            table=table,
            zone=zone_sensor,
            mask=None,
        )

        ms = (time.perf_counter() - t0) * 1e3
        return dict(
            path=path,
            group=group,
            iso=iso,
            y_a=y_a,
            v1_r2post=v1,
            s2_r2post=res_gated.lum_r2post,
            s2_r2=res_gated.r2,
            s2_z2=res_gated.z_b2,
            s2_zr=res_gated.z_ref,
            s2_gamma=res_gated.gamma,
            s2_mask_px=res_gated.mask_px,
            s2_fallback=res_gated.fallback,
            s2_n_pieces=nrb,
            zone_r2post=res_zone.lum_r2post,
            zone_r2=res_zone.r2,
            zone_z2=res_zone.z_b2,
            zone_zr=res_zone.z_ref,
            ms=ms,
            ok=1,
        )
    except Exception as e:
        return dict(path=path, group=group, iso=iso, y_a=y_a, ok=0, err=str(e))


def pair_accuracy(score, y, group):
    """Within-burst pair accuracy between sharp (y=1) and soft (y=0) frames."""
    correct = 0
    total = 0
    for g in np.unique(group):
        idx = np.where(group == g)[0]
        pos = idx[y[idx] == 1]
        neg = idx[y[idx] == 0]
        for p in pos:
            for n in neg:
                sp, sn = score[p], score[n]
                if np.isnan(sp) or np.isnan(sn):
                    continue
                if sp > sn:
                    correct += 1
                elif sp == sn:
                    correct += 0.5
                total += 1
    return correct / total if total > 0 else float('nan'), total


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 0

    print(f'=== Spike S2: Edge Gated Cross Benchmark (workers={workers}) ===')
    D = L.load854()
    src_path = os.path.join(L.RN, 'merged854', 'merged_v2.csv')
    src = {r['path']: r for r in csv.DictReader(open(src_path))}

    items = []
    for i, p in enumerate(D['path']):
        r = src[p]
        box = tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
        y_a = int(D['y_a'][i])
        grp = D['group'][i]
        iso = float(D['iso'][i])
        v1 = float(D['lum_r2post'][i])
        items.append((p, box, y_a, grp, iso, v1))

    if limit > 0:
        items = items[:limit]
        print(f'Limited to {limit} frames.')

    print(f'Loaded {len(items)} items. Processing with {workers} workers...')
    t_start = time.perf_counter()

    with Pool(workers) as pool:
        results = pool.map(run_one, items)

    t_total = time.perf_counter() - t_start
    print(f'Processing finished in {t_total:.1f} s ({t_total / len(items) * 1e3:.1f} ms/frame).')

    ok_rows = [r for r in results if r.get('ok') == 1]
    err_rows = [r for r in results if r.get('ok') == 0]
    print(f'Successful: {len(ok_rows)}, Errors: {len(err_rows)}')

    # Save CSV dump
    out_csv = os.path.join(OUT_DIR, 'feat_s2.csv')
    fieldnames = list(ok_rows[0].keys())
    with open(out_csv, 'w', newline='') as f:
        wr = csv.DictWriter(f, fieldnames=fieldnames)
        wr.writeheader()
        wr.writerows(ok_rows)
    print(f'Saved features to {out_csv}')

    # Metrics evaluation
    y = np.array([r['y_a'] for r in ok_rows])
    grp = np.array([r['group'] for r in ok_rows])
    iso = np.array([r['iso'] for r in ok_rows])

    v1 = np.array([r['v1_r2post'] for r in ok_rows])
    s2 = np.array([r['s2_r2post'] for r in ok_rows])
    zone = np.array([r['zone_r2post'] for r in ok_rows])

    bands = [
        ('Overall (All ISO)', np.ones(len(y), bool)),
        ('ISO < 1600', iso < 1600),
        ('ISO 1600-5000', (iso >= 1600) & (iso <= 5000)),
        ('ISO >= 6400', iso >= 6400),
    ]

    print('\n' + '=' * 80)
    print(f"{'Band':<20} {'N':<5} {'Metric':<18} {'v1':<10} {'Zone v1':<10} {'Spike S2 (Gated)':<16}")
    print('-' * 80)

    report_lines = []
    report_lines.append('# Spike S2: Edge Gated Cross (masked v1) Results\n')
    report_lines.append(f'- Frames evaluated: {len(ok_rows)} / {len(items)}')
    report_lines.append(f'- Runtime: {t_total:.1f} s ({t_total / len(items) * 1e3:.1f} ms/frame)\n')
    report_lines.append(
        '| Band | Frames | Pairs | Metric | v1 (Ungated) | Zone v1 | Spike S2 (Edge Gated) | Delta (S2 - v1) |'
    )
    report_lines.append('|---|---|---|---|---|---|---|---|')

    for name, m in bands:
        if m.sum() == 0:
            continue
        ym = y[m]
        grpm = grp[m]
        v1_m = v1[m]
        s2_m = s2[m]
        zone_m = zone[m]

        auc_v1 = L.auc(v1_m, ym)
        auc_zone = L.auc(zone_m, ym)
        auc_s2 = L.auc(s2_m, ym)

        pair_v1, npairs = pair_accuracy(v1_m, ym, grpm)
        pair_zone, _ = pair_accuracy(zone_m, ym, grpm)
        pair_s2, _ = pair_accuracy(s2_m, ym, grpm)

        delta_auc = auc_s2 - auc_v1
        delta_pair = pair_s2 - pair_v1

        print(f"{name:<20} {m.sum():<5} {'AUC':<18} {auc_v1:0.4f}     {auc_zone:0.4f}     {auc_s2:0.4f}")
        print(f"{'':<20} {npairs:<5} {'Pair Acc':<18} {pair_v1:0.4f}     {pair_zone:0.4f}     {pair_s2:0.4f}")

        report_lines.append(
            f'| {name} | {m.sum()} | {npairs} | AUC | {auc_v1:.4f} | {auc_zone:.4f} | {auc_s2:.4f} | {delta_auc:+.4f} |'
        )
        report_lines.append(
            f'| {name} | {m.sum()} | {npairs} | Pair Acc | {pair_v1:.4f} | {pair_zone:.4f} | {pair_s2:.4f} | {delta_pair:+.4f} |'
        )

    print('=' * 80 + '\n')

    # Also log fallback statistics
    fallback_arr = np.array([r['s2_fallback'] for r in ok_rows])
    mask_px_arr = np.array([r['s2_mask_px'] for r in ok_rows])
    gamma_arr = np.array([r['s2_gamma'] for r in ok_rows])

    report_lines.append('\n## Edge Gating Execution Diagnostics')
    report_lines.append(
        f'- Total frames with active edge mask: {int((fallback_arr == 0).sum())} ({100.0 * (fallback_arr == 0).mean():.1f} %)'
    )
    report_lines.append(
        f'- Fallback triggered (mask < 2% of zone): {int((fallback_arr == 1).sum())} ({100.0 * fallback_arr.mean():.1f} %)'
    )
    report_lines.append(f'- Median gated mask pixels (sensor px): {np.median(mask_px_arr):.0f}')
    report_lines.append(f'- Median gamma noise factor: {np.median(gamma_arr):.4f}\n')

    out_md = os.path.join(OUT_DIR, 'eval_s2.md')
    with open(out_md, 'w') as f:
        f.write('\n'.join(report_lines) + '\n')
    print(f'Wrote evaluation summary to {out_md}')


if __name__ == '__main__':
    main()
