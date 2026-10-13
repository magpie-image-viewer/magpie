"""RESEARCH SCRIPT, not runtime code: build the data bundle that train.py reads.

Run from the repository root with the repository's Python, after `source <magpie-data>/agent-env.sh` (MAGPIE_RAWS must
point at the raw folders, which are only read):

  python analysis-scripts/nn/prep_sources.py --frames <af_field out>/frames.csv --out <bundle> [--limit-bursts 20]

Source pool (design note 2026-10-14-nn-sharpness-design.md, step 0): per burst of the af_field table the frame with the
highest merged11 p (column mg_p) when p >= 0.8 and ISO <= 5000, bursts that hold no frame of a human test set only. The
test sets are the Pair Rating set (pair-set json), the 854 set and the near-miss set (csv / json lists, --exclude); a
burst that holds any of their frames is out. Per source: the G1 and G2 planes of a 1024 x 1024 sensor-px window (512 x 512
plane px) centred on the AF box, as int16 DN above black, the frame's noise line (a, b) from field/framenoise.py, ISO,
f-number.

Machine-labelled crops (the user's "our Blur Scale output works well, use it for training"): per source burst up to
--aux-frames frames (the top frame plus others spread over the burst's merged p) are cut as the Pair Rating cuts them
(480 px comparison crop plus a 24 px margin, registered on the top frame by field/pairs.match_part) and read by the same
Registered Spectral Ratio (pairs.cross_radial and pairs.fit_relative_disc) against the top frame. The reading is the
viewer's machine px, relative to the burst's base crop (its smallest reading, so it is >= 0). These are MACHINE labels,
never human ratings; the manifest says so. The crop is the AF box, not the Part Stage part (eye, head) the Pair Rating
uses: a known deviation.

Bundle: manifest.json, src_NNN.npz (g1, g2, black, a, b, iso, fnum, split, burst, name), aux_NNN.npz (one burst each:
g1, g2, black, a, b, mach, split). 90 / 10 split by burst (seeded). Human labels are not in the bundle.
"""

import argparse
import csv
import json
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

SRC_SIDE = 1024  # sensor px of a source window (512 plane px)
P_MIN = 0.8  # merged11 p of a source frame
ISO_MAX = 5000
OFF_G2 = (0.5, -0.5)  # the G2 grid relative to G1 in plane px that train.py assumes


def key_of(path):
    """(parent folder name, file name): the test-set lists were made with different folder layouts, the pair is stable"""
    return os.path.basename(os.path.dirname(path)), os.path.basename(path)


def test_keys(pair_set, csvs, near_json):
    """set of (folder, file) keys of the human test sets"""
    keys = set()
    if pair_set and os.path.exists(pair_set):
        for b in json.load(open(pair_set))['bursts']:
            keys.update(key_of(f['path']) for f in b['frames'])
    for fn in csvs:
        if os.path.exists(fn):
            with open(fn, newline='') as fh:
                keys.update(key_of(r['path']) for r in csv.DictReader(fh) if r.get('path'))
    if near_json and os.path.exists(near_json):
        d = json.load(open(near_json))
        for b in d.get('near_miss', {}).get('bursts', []):
            keys.update(key_of(f['path']) for f in b['frames'])
        for band in d.get('bands', {}).values() if isinstance(d.get('bands'), dict) else d.get('bands', []):
            for p in band.get('frames', []) if isinstance(band, dict) else []:
                keys.add(key_of(p if isinstance(p, str) else p.get('path', '')))
    return keys


def frame_path(raws, d, f):
    """CR3 path of an af_field row (folder name, file name) under the raws root"""
    for sub in (('shoots', 'park1', d), ('shoots', d), (d,)):
        p = os.path.join(raws, *sub, f)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f'{d}/{f}')


def choose_frames(rows, k):
    """up to k rows of a burst, spread over the merged p (the top one first)"""
    rows = sorted(rows, key=lambda r: -(r['mg_p'] if r['mg_p'] == r['mg_p'] else -1.0))
    if len(rows) <= k:
        return rows
    pick = np.unique(np.round(np.linspace(0, len(rows) - 1, k)).astype(int))
    return [rows[i] for i in pick]


def decode_planes(path, inf, x0, y0, side):
    """G1, G2 planes (float32, DN above black) of the sensor window and the G1 plane offset (sensor px)"""
    from field import rawcrop, rawedge, rawfeat_cpp

    win = rawcrop.sensor(path, x0, y0, x0 + side, y0 + side)
    pl, off = rawedge.planes_of(win, inf['ph'], (x0, y0), inf['black'])
    g1 = rawfeat_cpp.plane_offsets(inf['ph'], (x0, y0))[1]
    return pl, off, g1


def noise_of(path, inf):
    from field import framenoise

    r = framenoise.measure_file(path, inf)
    if r['status'] != 0 or not math.isfinite(r['a']):
        return None
    return float(r['a']), float(r['b_g'])


def to_i16(x):
    return np.clip(np.round(x), -32768, 32767).astype(np.int16)


def burst_job(job):
    """one pool burst: the source crop of its top frame and the registered, machine-read crops. Returns a dict or None"""
    from field import pairs, rawcrop

    out = {'name': job['name'], 'burst': job['burst'], 'split': job['split']}
    try:
        top = job['rows'][0]
        path = top['path']
        inf = rawcrop.info(path)
        ab = noise_of(path, inf)
        if ab is None:
            return {'name': job['name'], 'err': 'no noise estimate'}
        cl, ct, _cw, _ch = inf['crop']
        cx, cy = cl + top['box_cx'], ct + top['box_cy']
        x0, y0 = pairs._origin(cx, cy, inf['crop'], SRC_SIDE)
        pl, off, _g1 = decode_planes(path, inf, x0, y0, SRC_SIDE)
        if abs(off['G2'][0] - OFF_G2[0]) > 1e-6 or abs(off['G2'][1] - OFF_G2[1]) > 1e-6:
            return {'name': job['name'], 'err': f'G2 offset {off["G2"]}'}
        s = min(pl['G1'].shape[0], 512)
        out['src'] = {
            'g1': to_i16(pl['G1'][:s, :s]),
            'g2': to_i16(pl['G2'][:s, :s]),
            'a': ab[0],
            'b': ab[1],
            'iso': float(inf['iso']),
            'fnum': float(top.get('fnum', float('nan'))),
            'name': f'{job["name"]}/{os.path.basename(path)}',
        }
        # machine-labelled crops, registered on the top frame as pairs.prepare does
        FW = pairs.CS + 2 * pairs.PAD_R
        ax0, ay0 = pairs._origin(cx, cy, inf['crop'], FW)
        plr, offr, g1r = decode_planes(path, inf, ax0, ay0, FW)
        G1r = plr['G1']
        t0 = (FW - pairs.TMPL) // 4
        T = G1r[t0 : t0 + pairs.TMPL // 2, t0 : t0 + pairs.TMPL // 2]
        tref = (ay0 + g1r[0] + 2 * t0, ax0 + g1r[1] + 2 * t0)
        off2 = (offr['G2'][0], offr['G2'][1])
        n_pl = 256
        crops = [(plr, ab, 0.0, os.path.basename(path))]
        for r in job['rows'][1:]:
            p = r['path']
            infk = rawcrop.info(p)
            abk = noise_of(p, infk)
            if abk is None:
                continue
            clk, ctk, cwk, chk = infk['crop']
            wx, wy = pairs._origin(cx, cy, infk['crop'], pairs.SEARCH)  # the part has not moved
            plk, _offk, gk = decode_planes(p, infk, wx, wy, pairs.SEARCH)
            m = pairs.match_part(T, plk['G1'], ab, abk)
            good = not m['edge'] and m['ceil'] > 0 and m['score'] >= pairs.SCORE_MIN and m['ncc'] >= pairs.NCC_MIN
            if not good:
                continue
            pos = (wy + gk[0] + 2 * m['iy'], wx + gk[1] + 2 * m['ix'])
            dy, dx = pos[0] - tref[0], pos[1] - tref[1]
            fx, fy = ax0 + dx, ay0 + dy
            if fx < clk or fy < ctk or fx + FW > clk + cwk or fy + FW > ctk + chk:
                continue
            plf, offf, _g = decode_planes(p, infk, fx, fy, FW)
            if abs(offf['G2'][0] - OFF_G2[0]) > 1e-6 or abs(offf['G2'][1] - OFF_G2[1]) > 1e-6:
                continue
            h = min(G1r.shape[0], plf['G1'].shape[0])
            w = min(G1r.shape[1], plf['G1'].shape[1])
            c0, c1 = (h - n_pl) // 2, (w - n_pl) // 2
            cut = lambda P, c0=c0, c1=c1: P[c0 : c0 + n_pl, c1 : c1 + n_pl]
            cY = pairs.cross_radial(cut(G1r), cut(plr['G2']), off2)
            cX = pairs.cross_radial(cut(plf['G1']), cut(plf['G2']), off2)
            r1 = pairs.fit_relative_disc(cY[0], cX[1], cX[2], cY[1], cY[2])
            r2 = pairs.fit_relative_disc(cY[0], cY[1], cY[2], cX[1], cX[2])
            if not (r1 or r2):
                continue
            mach = float((r1['D'] if r1 else 0.0) - (r2['D'] if r2 else 0.0))
            crops.append((plf, abk, mach, os.path.basename(p)))
        if len(crops) >= 3:
            ms = np.array([c[2] for c in crops])
            ms = ms - ms.min()  # rebased to the burst's sharpest reading, as pairs.prepare rebases to its base
            side = min(min(c[0]['G1'].shape) for c in crops)
            out['aux'] = {
                'g1': np.stack([to_i16(c[0]['G1'][:side, :side]) for c in crops]),
                'g2': np.stack([to_i16(c[0]['G2'][:side, :side]) for c in crops]),
                'a': np.array([c[1][0] for c in crops], np.float32),
                'b': np.array([c[1][1] for c in crops], np.float32),
                'mach': ms.astype(np.float32),
                'names': [c[3] for c in crops],
            }
    except Exception as e:  # report and go on
        return {'name': job['name'], 'err': f'{type(e).__name__}: {e}'}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument(
        '--frames',
        required=True,
        help='af_field frames.csv of the shoots (columns dir, file, burst, iso, mg_p, box_cx, box_cy)',
    )
    ap.add_argument('--out', required=True, help='bundle folder to write')
    ap.add_argument('--raws', default=os.environ.get('MAGPIE_RAWS', ''), help='raws root (default $MAGPIE_RAWS)')
    ap.add_argument(
        '--pair-set',
        default=None,
        help='Pair Rating set json (test set P); default <magpie-data>/pair-sets/rate-2026-10.json',
    )
    ap.add_argument(
        '--exclude',
        action='append',
        default=[],
        help='csv with a path column of more test frames (the 854 set, the near-miss set); repeatable',
    )
    ap.add_argument('--near-miss', default=os.path.join(REPO, 'analysis-scripts', 'testsets', 'noise_bands.json'))
    ap.add_argument('--limit-bursts', type=int, default=0, help='sample run: only this many bursts')
    ap.add_argument(
        '--aux-frames', type=int, default=8, help='machine-labelled crops per burst (0 turns the machine labels off)'
    )
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--shard', type=int, default=64, help='sources per npz shard')
    ap.add_argument('--seed', type=int, default=0)
    a = ap.parse_args()
    if not a.raws:
        raise SystemExit('set MAGPIE_RAWS (source <magpie-data>/agent-env.sh) or pass --raws')
    data = os.environ.get('MAGPIE_DATA', os.path.join(os.path.dirname(REPO), 'magpie-data'))
    pair_set = a.pair_set or os.path.join(data, 'pair-sets', 'rate-2026-10.json')
    tk = test_keys(pair_set, a.exclude, a.near_miss)
    with open(a.frames, newline='') as fh:
        rows = list(csv.DictReader(fh))

    def num(r, k):
        try:
            return float(r[k])
        except (KeyError, ValueError, TypeError):
            return float('nan')

    bursts = {}
    for r in rows:
        r['mg_p'], r['iso_f'] = num(r, 'mg_p'), num(r, 'iso')
        r['box_cx'], r['box_cy'] = num(r, 'box_cx'), num(r, 'box_cy')
        bursts.setdefault((r['dir'], int(r['burst'])), []).append(r)
    test_bursts = {b for b, rs in bursts.items() if any((r['dir'], r['file']) in tk for r in rs)}
    jobs, n_test, n_low = [], 0, 0
    for (d, bn), rs in sorted(bursts.items()):
        rs = [r for r in rs if r['box_cx'] == r['box_cx'] and r['box_cy'] == r['box_cy']]
        if not rs:
            continue
        top = max(rs, key=lambda r: -1 if r['mg_p'] != r['mg_p'] else r['mg_p'])
        if top['mg_p'] != top['mg_p'] or top['mg_p'] < P_MIN or top['iso_f'] > ISO_MAX:
            n_low += 1
            continue
        if (d, bn) in test_bursts:
            n_test += 1
            continue
        chosen = choose_frames(rs, a.aux_frames) if a.aux_frames else [top]
        chosen = [top] + [r for r in chosen if r is not top]
        for r in chosen:
            r['path'] = frame_path(a.raws, r['dir'], r['file'])
        jobs.append({'name': f'{d}/b{bn}', 'burst': f'{d}/{bn}', 'rows': chosen})
    print(
        f'{len(bursts)} bursts: {n_low} without a p >= {P_MIN} frame at ISO <= {ISO_MAX}, {n_test} test-set bursts out, {len(jobs)} in the pool',
        flush=True,
    )
    if a.limit_bursts:
        rng0 = np.random.default_rng(a.seed + 1)
        jobs = [jobs[i] for i in sorted(rng0.choice(len(jobs), min(a.limit_bursts, len(jobs)), replace=False))]
    rng = np.random.default_rng(a.seed)
    nval = max(1, round(0.1 * len(jobs)))
    val = set(rng.permutation(len(jobs))[:nval].tolist())
    for i, j in enumerate(jobs):
        j['split'] = 1 if i in val else 0
    os.makedirs(a.out, exist_ok=True)
    src, aux, errs = [], [], []
    with Pool(a.jobs) as pool:
        for k, o in enumerate(pool.imap(burst_job, jobs, chunksize=1)):
            if 'err' in o:
                errs.append((o['name'], o['err']))
            else:
                if 'src' in o:
                    src.append((o['src'], o['split'], o['burst']))
                if 'aux' in o:
                    aux.append((o['aux'], o['split'], o['burst']))
            if k % 10 == 0:
                print(
                    f'{k + 1}/{len(jobs)} bursts, {len(src)} sources, {len(aux)} machine-labelled, {len(errs)} errors',
                    flush=True,
                )
    man = {
        'about': 'training bundle of analysis-scripts/nn/prep_sources.py; no human labels inside',
        'pool': f'top merged11 p >= {P_MIN} frame per burst, ISO <= {ISO_MAX}, bursts outside the Pair Rating, 854 and near-miss sets',
        'plane_px': 512,
        'units': 'int16 DN above black, G1 and G2 planes; noise var = a * m + b (m DN above black)',
        'g2_offset_plane_px': list(OFF_G2),
        'src_shards': [],
        'aux_shards': [],
        'aux_label_kind': 'MACHINE labels, not human ratings: field/pairs.py machine reading (Registered Spectral Ratio against the burst top crop, disc diameter in sensor px, relative to the burst base, >= 0); AF box crop, not the Part Stage part',
        'aux': [],
        'errors': errs,
        'excluded_test_bursts': n_test,
    }
    for s0 in range(0, len(src), a.shard):
        chunk = src[s0 : s0 + a.shard]
        fn = f'src_{s0 // a.shard:03d}.npz'
        np.savez(
            os.path.join(a.out, fn),
            g1=np.stack([c[0]['g1'] for c in chunk]),
            g2=np.stack([c[0]['g2'] for c in chunk]),
            black=np.zeros(len(chunk), np.float32),
            a=np.array([c[0]['a'] for c in chunk], np.float32),
            b=np.array([c[0]['b'] for c in chunk], np.float32),
            iso=np.array([c[0]['iso'] for c in chunk], np.float32),
            fnum=np.array([c[0]['fnum'] for c in chunk], np.float32),
            split=np.array([c[1] for c in chunk], np.uint8),
            burst=np.array([c[2] for c in chunk]),
            name=np.array([c[0]['name'] for c in chunk]),
        )
        man['src_shards'].append(fn)
    for k, (d, split, burst) in enumerate(aux):
        fn = f'aux_{k:03d}.npz'
        np.savez(
            os.path.join(a.out, fn),
            g1=d['g1'],
            g2=d['g2'],
            black=np.zeros(len(d['mach']), np.float32),
            a=d['a'],
            b=d['b'],
            mach=d['mach'],
            split=np.uint8(split),
        )
        man['aux_shards'].append(fn)
        man['aux'].append(
            {
                'shard': fn,
                'burst': burst,
                'split': split,
                'frames': d['names'],
                'machine_px': [round(float(x), 3) for x in d['mach']],
            }
        )
    man['n_sources'] = len(src)
    man['n_train_sources'] = sum(1 for c in src if c[1] == 0)
    man['n_val_sources'] = sum(1 for c in src if c[1] == 1)
    with open(os.path.join(a.out, 'manifest.json'), 'w') as fh:
        json.dump(man, fh, indent=1)
    size = sum(os.path.getsize(os.path.join(a.out, f)) for f in os.listdir(a.out))
    print(
        f'wrote {a.out}: {len(src)} sources ({man["n_val_sources"]} val), {len(aux)} machine-labelled bursts, {len(errs)} errors, {size / 1e6:.0f} MB',
        flush=True,
    )


if __name__ == '__main__':
    main()
