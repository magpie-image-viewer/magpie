# PROTOTYPE, not runtime code. eagle, 2026-10-15. numpy only (plus the repository's RAW readers and pairs.match_part, read only).
"""Registered Green Detail: Green Detail (formerly S1; E_S / var_hpS of S = G1 + G2s, see 2026-10-15-s1-term-run.py) on a
480 px crop that is REGISTERED across the frames of a burst, so every frame is read on the same scene content.

Why (finding of 2026-10-15): on set P, burst-relative Green Detail on the user's registered pair crop gives within-burst
pair accuracy 0.854, on the AF box only 0.749, also on bursts whose pair crop sits on the AF box (part = af: 0.718 vs
0.620). Hypothesis: what matters is the registration (same content in every frame: the burst-relative change is blur, not
content), not the part. This run builds the registered crop automatically, with no human input, so it can be tested on the
graded sets G and N (whole-frame grades, crop never judged by the user) without the P circularity.

Per burst (machine choices only, no labels):
  reference  the frame with the highest merged11 p (ties: the first)
  crop       480 sensor px centred on the reference's AF box centre (field/pairs.py CS), kept inside the image
  template   the centre 360 px of that crop, G1 plane (pairs.TMPL)
  frame k    searched in a 600 px window (pairs.SEARCH) centred on the reference centre, and on its own AF box centre when
             that is more than 60 px away; pairs.match_part; accepted when score >= 0.7, ncc >= 0.5, not at the edge
             (pairs.SCORE_MIN, NCC_MIN); its crop = reference crop + displacement (even sensor px)
Writes <scratch>/s1-term/reg_<set>.csv: the table row + reg_ok, reg_ncc, reg_score, r_* Green Detail readings of the
registered crop (r_S1 = the noise-normalised Green Detail, column name kept from the S1 runs).

  $MAGPIE_PY notes/eagle/proto/2026-10-15-green-detail-reg-run.py --sets G N P [--jobs 8]
"""

import argparse
import csv
import importlib.util
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)

_spec = importlib.util.spec_from_file_location('s1run', os.path.join(HERE, '2026-10-15-s1-term-run.py'))
s1run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s1run)

CS, SEARCH, TMPL = 480, 600, 360


def window_planes(path, inf, x0, y0, size):
    from field import rawcrop, rawedge, rawfeat_cpp

    win = rawcrop.sensor(path, x0, y0, x0 + size, y0 + size)
    pl, _off = rawedge.planes_of(win, inf['ph'], (x0, y0), inf['black'])
    g1 = rawfeat_cpp.plane_offsets(inf['ph'], (x0, y0))[1]  # sensor offset (row, col) of the first G1 sample
    return pl, g1


def origin(cx, cy, crop, size):
    cl, ct, cw, ch = crop
    x0 = min(max(int(cx - size / 2) & ~3, (cl + 3) & ~3), (cl + cw - size) & ~3)
    y0 = min(max(int(cy - size / 2) & ~3, (ct + 3) & ~3), (ct + ch - size) & ~3)
    return x0, y0


def burst_job(job):
    """job: list of (row, path, box (cx, cy, w, h) JPEG px, p). Returns the rows with the registered readings"""
    from field import framenoise, pairs, rawcrop

    rows = [dict(r) for r, *_ in job]
    try:
        paths = [s1run.frame_path(p) for _r, p, _b, _p in job]
        infos = [rawcrop.info(p) for p in paths]
        noise = []
        for p, inf in zip(paths, infos):
            z = framenoise.measure_file(p, inf)
            noise.append((float(z['a']), float(z['b_g'])))
        ps = np.array([x if math.isfinite(x) else -1.0 for *_a, x in job])
        boxes = [b for _r, _p, b, _x in job]
        cand = [k for k in range(len(job)) if boxes[k] is not None]
        if not cand:
            raise ValueError('no AF box')
        ref = max(cand, key=lambda k: ps[k])
        cl, ct, _cw, _ch = infos[ref]['crop']
        cx, cy = cl + boxes[ref][0], ct + boxes[ref][1]
        x0, y0 = origin(cx, cy, infos[ref]['crop'], CS)
        plr, g1r = window_planes(paths[ref], infos[ref], x0, y0, CS)
        t0 = (CS - TMPL) // 4
        T = plr['G1'][t0 : t0 + TMPL // 2, t0 : t0 + TMPL // 2]
        tref = (y0 + g1r[0] + 2 * t0, x0 + g1r[1] + 2 * t0)
        for k in range(len(job)):
            r = rows[k]
            r.update(reg_ref=int(k == ref), reg_ok=0)
            if k == ref:
                fx, fy = x0, y0
                r.update(reg_ok=1, reg_ncc=1.0, reg_score=1.0)
            else:
                centres = [(cx, cy)]
                if boxes[k] is not None:
                    ck = (infos[k]['crop'][0] + boxes[k][0], infos[k]['crop'][1] + boxes[k][1])
                    if math.hypot(ck[0] - cx, ck[1] - cy) > (SEARCH - TMPL) / 4:
                        centres.append(ck)
                best = None
                for hc in centres:
                    wx, wy = origin(hc[0], hc[1], infos[k]['crop'], SEARCH)
                    pl, g1 = window_planes(paths[k], infos[k], wx, wy, SEARCH)
                    m = pairs.match_part(T, pl['G1'], noise[ref], noise[k])
                    m['pos'] = (wy + g1[0] + 2 * m['iy'], wx + g1[1] + 2 * m['ix'])
                    m['good'] = (
                        (not m['edge'])
                        and m['ceil'] > 0
                        and m['score'] >= pairs.SCORE_MIN
                        and m['ncc'] >= pairs.NCC_MIN
                    )
                    if best is None or (m['good'], m['score']) > (best['good'], best['score']):
                        best = m
                r.update(reg_ncc=best['ncc'], reg_score=best['score'])
                if not best['good']:
                    continue
                fx, fy = x0 + best['pos'][1] - tref[1], y0 + best['pos'][0] - tref[0]
                ckl, ckt, ckw, ckh = infos[k]['crop']
                if fx < ckl or fy < ckt or fx + CS > ckl + ckw or fy + CS > ckt + ckh:
                    continue
                r['reg_ok'] = 1
            rd = s1run.region_reading(paths[k], infos[k], noise[k], fx, fy, CS, CS)
            r.update({f'r_{q}': v for q, v in rd.items()})
            r.update(iso_file=infos[k]['iso'])
    except Exception as e:  # report and go on
        for r in rows:
            r['err'] = f'{type(e).__name__}: {e}'
    return rows


def jobs_table(name):
    R = [r for r in csv.DictReader(open(os.path.join(s1run.OUT, f's1_{name}.csv'), newline='')) if not r.get('err')]
    by = {}
    for r in R:
        try:
            box = tuple(float(r[k]) for k in ('box_cx', 'box_cy', 'box_w', 'box_h'))
        except (KeyError, ValueError):
            box = None
        key = r['burst'] if name != 'P' else r['item']
        p = s1run_num(r.get('p') if name != 'P' else r.get('p_merged11'))
        by.setdefault(key, []).append((r, r['path'], box, p))
    return list(by.values())


def s1run_num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return math.nan


def jobs_p():
    """P: the AF box of the r1-weights af run (as the S1 run), merged11 p of frames_u"""
    af = {
        (r['dir'], r['file']): r
        for r in csv.DictReader(open(os.path.join(s1run.SCR, 'r1-weights', 'af', 'frames.csv')))
    }
    R = [r for r in csv.DictReader(open(os.path.join(s1run.OUT, 's1_P.csv'), newline='')) if not r.get('err')]
    by = {}
    for r in R:
        a = af.get(s1run.key_of(r['path']))
        box = None
        if a and a.get('box_cx'):
            box = tuple(float(a[k]) for k in ('box_cx', 'box_cy', 'box_w', 'box_h'))
        by.setdefault(r['item'], []).append((r, r['path'], box, s1run_num(r['p_merged11'])))
    return list(by.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sets', nargs='+', default=['G', 'N', 'P'])
    ap.add_argument('--jobs', type=int, default=8)
    a = ap.parse_args()
    for name in a.sets:
        jobs = jobs_p() if name == 'P' else jobs_table(name)
        jobs.sort(key=len, reverse=True)  # long bursts first
        print(name, len(jobs), 'bursts', sum(len(j) for j in jobs), 'frames', flush=True)
        res = []
        with Pool(a.jobs) as p:
            for k, rows in enumerate(p.imap_unordered(burst_job, jobs)):
                res.extend(rows)
                print(
                    ' ',
                    name,
                    k,
                    len(rows),
                    'ok',
                    sum(int(r.get('reg_ok', 0)) for r in rows),
                    rows[0].get('err', ''),
                    flush=True,
                )
        cols = []
        for o in res:
            for q in o:
                if q not in cols:
                    cols.append(q)
        fn = os.path.join(s1run.OUT, f'reg_{name}.csv')
        with open(fn, 'w', newline='') as f:
            w = csv.DictWriter(f, cols)
            w.writeheader()
            w.writerows(res)
        print('wrote', fn, len(res), 'registered', sum(int(r.get('reg_ok', 0)) for r in res), flush=True)


if __name__ == '__main__':
    main()
