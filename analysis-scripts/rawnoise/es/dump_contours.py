# research spike, throwaway (Edge Spread typical edge, 2026-10-07). Not runtime. Raw files are opened read only.
"""Per-contour dump of the Edge Spread on the graded 854 AF boxes. For each zone it writes one zone row and every contour of
both folds (es fit, G1/G2 only, and with ES_RGB=1 also the G+R+B fit): sigma, sd_log2, chi2r, t (significance), n samples,
npieces, floor, valid, model, fold, centre. Files in $ES_OUT: zones854.csv (key path) and contours854.csv (path, fit, ...).
Order: bursts that hold both sharp and not-sharp frames first (the within-burst test needs them), then the rest. Rows are
written as they finish (appended, flushed), so a cut run keeps its work; a rerun skips the paths already in zones854.csv.

Usage: dump_contours.py [workers] (<= 8, nice 10). Env: ES_OUT, ES_LIMIT (first N jobs), ES_RGB (default 0), ES_MODE=r4 (the
104 round-4 item zones -> zonesr4.csv / contoursr4.csv, key idx, instead of the 854 AF boxes)."""

import csv
import os
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (
    HERE,
    os.path.join(HERE, '..'),
    os.path.join(HERE, '..', 'v3'),
    os.path.join(HERE, '..', 'v3n'),
    os.path.join(HERE, '..', 'picker'),
    os.path.join(HERE, '..', '..', '..'),
):
    sys.path.insert(0, p)

import feat_es as F  # noqa: E402

RN = F.RN
OUT = F.OUT
RGB = os.environ.get('ES_RGB', '0') == '1'
ZONE_COLS = ['path', 'iso', 'a', 'fnum', 'pitch_um', 'model', 'zone_w', 'zone_h', 'capped', 'ms_prep']
for _t in ('es',) + (('rgb',) if RGB else ()):
    ZONE_COLS += [f'{_t}_{k}' for k in ('state', 'sigma', 'sd_log2', 'n_items', 'n_valid', 'n_signif', 'ms')]
CON_COLS = [
    'path',
    'fit',
    'fold',
    'model',
    'sigma',
    'sd_log2',
    'chi2r',
    't',
    'n',
    'npieces',
    'floor',
    'valid',
    'cy',
    'cx',
    'npos',
]


def job(j):
    """one AF box -> (zone row, [contour rows]) or (path, error text)"""
    import numpy as np

    import es as ES
    import rawdetail_v2 as R

    key, path, box = j
    try:
        t0 = time.perf_counter()
        b = R.prepare(path, box)
        offs = R.plane_offsets(b['ph'], b['origin'])
        pl, _ = R.split(b['win'], offs, b['black'])
        a = b.get('a_frame', float('nan'))
        if a is None or not np.isfinite(a):
            from field import rawfeat as RF

            a = RF.noise_a(b['iso'])
        obv = list(b['obv'])
        zone = ES.window_zone(b)
        zw, zh = zone[2] - zone[0], zone[3] - zone[1]
        capped = int(max(zw, zh) > F.CAP)  # same CAP square as feat_es.run_box
        if capped:
            cx, cy = 0.5 * (zone[0] + zone[2]), 0.5 * (zone[1] + zone[3])
            hw, hh = min(zw, F.CAP) / 2, min(zh, F.CAP) / 2
            zn = (cx - hw, cy - hh, cx + hw, cy + hh)
            px0, py0 = max(0, int(zn[0]) - 16), max(0, int(zn[1]) - 16)
            px1, py1 = int(zn[2]) + 17, int(zn[3]) + 17
            pl = [p[py0:py1, px0:px1] for p in pl]
            zone = (zn[0] - px0, zn[1] - py0, zn[2] - px0, zn[3] - py0)
        z = dict(
            path=key, iso=b['iso'], a=float(a), zone_w=2 * zw, zone_h=2 * zh, capped=capped,
            ms_prep=1e3 * (time.perf_counter() - t0),
        )  # fmt: skip
        z.update(F.exif(path))
        cons = []
        for tag, rgb in (('es', False),) + ((('rgb', True),) if RGB else ()):
            r = ES.edge_spread(pl, offs, float(a), obv, zone, rgb)
            for k in ('state', 'sigma', 'sd_log2', 'n_items', 'n_valid', 'n_signif', 'ms'):
                z[f'{tag}_{k}'] = r.get(k)
            for c in r['items']:
                cons.append(
                    dict(
                        path=key, fit=tag, fold=c['fold'], model=c['model'], sigma=c['sigma'], sd_log2=c['sd_log2'],
                        chi2r=c['chi2r'], t=c['t'], n=c['n'], npieces=c['npieces'], floor=int(c['floor']),
                        valid=int(c['valid']), cy=float(c['pos'][:, 0].mean()), cx=float(c['pos'][:, 1].mean()),
                        npos=len(c['pos']),
                    )
                )  # fmt: skip
        return z, cons
    except Exception as e:  # noqa
        return key, repr(e)


def order():
    """(path, box) of the 854 zones, bursts with both sharp and not-sharp frames first; also counts of those bursts"""
    import v3lib as L

    D = L.load854()
    src = {r['path']: r for r in csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv')))}
    mixed = set()
    for g in set(D['group']):
        m = D['group'] == g
        if 0 < D['y_a'][m].sum() < m.sum():
            mixed.add(g)
    idx = sorted(range(len(D['path'])), key=lambda i: (D['group'][i] not in mixed, D['group'][i], D['path'][i]))
    jobs = []
    for i in idx:
        r = src[D['path'][i]]
        jobs.append((r['path'], r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))))
    return jobs, len(mixed), int(sum(D['group'][i] in mixed for i in range(len(D['path']))))


def order_r4():
    """(key, path, box) of the round-4 item zones (rater4 items.json; key = item idx as text; the raw is reached through the read-only symlink farm rater4/work/links)"""
    import json

    its = json.load(open(os.path.join(RN, 'rater4', 'items.json')))['items']
    return [
        (
            str(it['idx']),
            os.path.join(RN, 'rater4', 'work', 'links', it['rel'].split('/')[1], it['file']),
            tuple(it['box']),
        )
        for it in its
    ]


def main():
    nw = min(int(sys.argv[1]) if len(sys.argv) > 1 else 8, 8)
    os.nice(10)
    os.makedirs(OUT, exist_ok=True)
    if os.environ.get('ES_MODE') == 'r4':
        jobs, tag = order_r4(), 'r4'
    else:
        jobs, nmix, nrows = order()
        tag = '854'
        print('mixed bursts', nmix, 'rows in them', nrows, 'total', len(jobs), flush=True)
    zp, cp = os.path.join(OUT, f'zones{tag}.csv'), os.path.join(OUT, f'contours{tag}.csv')
    done = set()
    if os.path.isfile(zp):
        done = {r['path'] for r in csv.DictReader(open(zp))}
    jobs = [j for j in jobs if j[0] not in done]  # j[0] = key
    lim = int(os.environ.get('ES_LIMIT', '0'))
    jobs = jobs[:lim] if lim else jobs
    new = not done
    t0 = time.time()
    with open(zp, 'a', newline='') as fz, open(cp, 'a', newline='') as fc, Pool(nw) as pool:
        wz, wc = csv.DictWriter(fz, ZONE_COLS, extrasaction='ignore'), csv.DictWriter(fc, CON_COLS)
        if new:
            wz.writeheader()
            wc.writeheader()
        for i, (z, cons) in enumerate(pool.imap(job, jobs, chunksize=1)):
            if isinstance(cons, str):
                print('FAIL', z, cons, flush=True)
                continue
            wz.writerow(z)
            wc.writerows(cons)
            fz.flush()
            fc.flush()
            if i % 10 == 0:
                print(i, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    print('done', '%.0f s' % (time.time() - t0), flush=True)


if __name__ == '__main__':
    main()
