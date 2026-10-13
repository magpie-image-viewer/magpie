# PROTOTYPE / RESEARCH SPIKE (eagle & sparrow 2026-10-07)
"""Spike S1: Split-Green Steepness (es_steep) evaluation on the 854 study dataset.
Tests whether cross-gradient noise cancellation rescues steepness ranking at high ISO (>= 6400).
Evaluates within-burst pair accuracy and AUC against human grades (target y_a = sharp).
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

os.environ.setdefault('MAGPIE_SCRATCH', os.path.join(os.path.expanduser('~'), 'magpie-data', '_scratch'))
os.environ.setdefault('MAGPIE_RAWS', os.path.join(os.path.expanduser('~'), 'r52-raws'))

import es as ES
import rawdetail_v2 as R
import sharplib
import v3lib as L

SCRATCH = os.environ['MAGPIE_SCRATCH']
OUT_DIR = os.path.join(SCRATCH, 'rawnoise', 'es_steep')
os.makedirs(OUT_DIR, exist_ok=True)

Z_PIECE_ACONTRARIO = 5.0
DILATE = 2  # half-res px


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
    path, box, y_a, group, iso, v1, e1 = item
    try:
        t0 = time.perf_counter()
        b = R.prepare(path, box)
        offs = R.plane_offsets(b['ph'], b['origin'])
        pl, _ = R.split(b['win'], offs, b['black'])
        a = float(b.get('a_frame') or np.nan)
        if not np.isfinite(a):
            from field import rawfeat as RF

            a = float(RF.noise_a(b['iso']))
        obv = list(b['obv'])
        zone = ES.window_zone(b)

        Rp, G1, G2, Bp = [np.asarray(p, float) for p in pl]
        H = min(G1.shape[0], G2.shape[0])
        W = min(G1.shape[1], G2.shape[1])
        G1, G2 = G1[:H, :W], G2[:H, :W]

        ii, jj = np.mgrid[0:H, 0:W]
        zmask = (jj >= zone[0]) & (jj < zone[2]) & (ii >= zone[1]) & (ii < zone[3])

        # Arm A: Pieces from (R + B)/2 at z >= 5
        RB = 0.5 * (Rp[:H, :W] + Bp[:H, :W])
        mrb, nrb = piece_mask(RB, a / 2.0, (obv[0] + obv[3]) / 4.0, zone, (H, W))
        mask_a = (mrb & zmask).astype(np.uint8)

        # Call C++ sharplib kernel
        dr = (offs[1][0] - offs[2][0]) / 2.0
        dc = (offs[1][1] - offs[2][1]) / 2.0

        g1_u16 = np.clip(np.round(G1), 0, 65535).astype(np.uint16)
        g2_u16 = np.clip(np.round(G2), 0, 65535).astype(np.uint16)

        # Measure with RB edge mask (Arm A)
        m_eval = mask_a if mask_a.sum() >= 8 else None
        res_a = sharplib.raw_split_green_planes_steepness(g1_u16, g2_u16, dr=dr, dc=dc, mask=m_eval)

        # Measure with whole zone mask
        res_z = sharplib.raw_split_green_planes_steepness(g1_u16, g2_u16, dr=dr, dc=dc, mask=zmask.astype(np.uint8))

        ms = (time.perf_counter() - t0) * 1e3
        return dict(
            path=path,
            group=group,
            iso=iso,
            y_a=y_a,
            v1=v1,
            e1=e1,
            n_pieces=nrb,
            n_pts_a=res_a.n_points,
            rho2_a=res_a.rho2 if np.isfinite(res_a.rho2) else -1.0,
            sigma_a=res_a.sigma_eq,
            rho2_z=res_z.rho2 if np.isfinite(res_z.rho2) else -1.0,
            sigma_z=res_z.sigma_eq,
            naive_rho2_a=(res_a.q_naive_f / res_a.q_naive_c) if res_a.q_naive_c > 0 else -1.0,
            naive_sigma_a=res_a.sigma_naive,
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

    print(f'=== Spike S1: Split-Green Steepness (workers={workers}) ===')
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
        e1 = float(D['fa_tile75'][i])
        items.append((p, box, y_a, grp, iso, v1, e1))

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
    out_csv = os.path.join(OUT_DIR, 'feat_steep854.csv')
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

    v1 = np.array([r['v1'] for r in ok_rows])
    e1 = np.array([r['e1'] for r in ok_rows])
    rho2_a = np.array([r['rho2_a'] for r in ok_rows])
    naive_a = np.array([r['naive_rho2_a'] for r in ok_rows])
    rho2_z = np.array([r['rho2_z'] for r in ok_rows])

    bands = [
        ('All ISO', np.ones(len(y), bool)),
        ('ISO < 1600', iso < 1600),
        ('ISO 1600-5000', (iso >= 1600) & (iso <= 5000)),
        ('ISO >= 6400', iso >= 6400),
    ]

    print('\n' + '=' * 80)
    print(
        f"{'Band':<16} {'N':<5} {'Metric':<18} {'v1':<8} {'e1 (JPEG)':<10} {'es_steep (Arm A)':<16} {'naive_steep':<12}"
    )
    print('-' * 80)

    report_lines = []
    report_lines.append('# Spike S1: Split-Green Steepness (es_steep) Results\n')
    report_lines.append(f'- Frames evaluated: {len(ok_rows)} / {len(items)}')
    report_lines.append(f'- Runtime: {t_total:.1f} s ({t_total / len(items) * 1e3:.1f} ms/frame)\n')
    report_lines.append('| Band | Metric | v1 | e1 (JPEG) | es_steep (Arm A) | Naive Steep |')
    report_lines.append('|---|---|---|---|---|---|')

    for name, m in bands:
        if m.sum() == 0:
            continue
        ym = y[m]
        grpm = grp[m]
        v1_m = v1[m]
        e1_m = e1[m]
        rho_m = rho2_a[m]
        n_m = naive_a[m]

        auc_v1 = L.auc(v1_m, ym)
        auc_e1 = L.auc(e1_m, ym)
        auc_rho = L.auc(rho_m, ym)
        auc_n = L.auc(n_m, ym)

        pair_v1, npairs = pair_accuracy(v1_m, ym, grpm)
        pair_e1, _ = pair_accuracy(e1_m, ym, grpm)
        pair_rho, _ = pair_accuracy(rho_m, ym, grpm)
        pair_n, _ = pair_accuracy(n_m, ym, grpm)

        print(
            f"{name:<16} {m.sum():<5} {'AUC':<18} {auc_v1:0.3f}    {auc_e1:0.3f}      {auc_rho:0.3f}            {auc_n:0.3f}"
        )
        print(
            f"{'':<16} {npairs:<5} {'Pair Acc (Burst)':<18} {pair_v1:0.3f}    {pair_e1:0.3f}      {pair_rho:0.3f}            {pair_n:0.3f}"
        )
        report_lines.append(f'| {name} | AUC | {auc_v1:.3f} | {auc_e1:.3f} | {auc_rho:.3f} | {auc_n:.3f} |')
        report_lines.append(
            f'| {name} ({npairs} pairs) | Pair Acc | {pair_v1:.3f} | {pair_e1:.3f} | {pair_rho:.3f} | {pair_n:.3f} |'
        )

    print('=' * 80 + '\n')

    out_md = os.path.join(OUT_DIR, 'eval_es_steep.md')
    with open(out_md, 'w') as f:
        f.write('\n'.join(report_lines) + '\n')
    print(f'Wrote evaluation summary to {out_md}')


if __name__ == '__main__':
    main()
