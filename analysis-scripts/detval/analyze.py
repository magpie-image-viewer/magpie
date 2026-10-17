"""THROWAWAY prototype (detector validation spike, 2026-10-17). Not part of the runtime.

Part 2 of the detector validation: compare every detector variant with the reference variant (ref: yolo11m-seg fp32 on
onnxruntime, MAGPIE_DET_MODE=exact; a REFERENCE MODEL, not human truth).

Inputs (all under WORK):
  p1/det/<chunk>__<file>.pkl      detect_all.py: whole-frame detections of every variant, time per call
  <variant>/<chunk>/<file>.json   drive.py seeds: the viewer's /api/autoseed reply of that variant (optional)
  chunks.json                     catalog of the chosen chunks (stratum, ISO)

Per variant (against ref), on the frames with a single AF box (the AF-box case of AutoSubject):
  - chosen subject: the candidates of track_candidates are rebuilt from the stored detections (box x 4, dedupe at IoU
    0.7, mask cover of the AF box) and af_viewer.autoseed_pick picks, as the Store does; agree = both pick the same
    object (box IoU >= 0.5) or both pick none
  - box IoU and mask IoU of the two picks (when both pick)
  - recall of the reference detections and precision of the variant's detections (same class, IoU >= 0.5, greedy by IoU)
    over all frames, at the runtime confidence floor (0.20) and at 0.50
  - downstream, from the seeds replies: headline Score (Fusion Score when the zone is measured, else Subject Score /
    box) level, Subject Score level, |dp|; a frame with a seed in one run and none in the other counts as changed
  - bootstrap 95 % CI over chunks (resampled with replacement, 2000 draws), pooled and per ISO band

usage: python analyze.py WORK OUT.json [VARIANT,...]
"""

import json
import math
import os
import pickle
import re
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

BANDS = ('<1600', '1600-5000', '>=6400')
BOOT = 2000
SEED = 7
ALIAS = dict(ref2='ref', erode='ref', dilate='ref', hybrid='fast')  # variants that share the detections of another
WARM = 6  # frames dropped from the time statistics


def band_of(iso):
    return '<1600' if iso < 1600 else '1600-5000' if iso <= 5000 else '>=6400'


def iou(a, b):
    iw = min(a[2], b[2]) - max(a[0], b[0])
    ih = min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    i = iw * ih
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def full_mask(d, shape):
    """bool canvas at detector-input scale (mask_k x the decoded frame) holding the detection's mask"""
    k = d['mask_k']
    H, W = int(math.ceil(shape[0] * k)) + 2, int(math.ceil(shape[1] * k)) + 2
    cv = np.zeros((H, W), bool)
    if d['mask'] is None:
        return cv
    h, w = d['mshape']
    m = np.unpackbits(d['mask'])[: h * w].reshape(h, w).astype(bool)
    ox, oy = int(max(0, math.floor(d['box'][0] * k))), int(max(0, math.floor(d['box'][1] * k)))
    cv[oy : oy + h, ox : ox + w] = m[: H - oy, : W - ox]
    return cv


def candidates(dets, af, av):
    """track_candidates of af_viewer on stored detections -> list of candidate dicts (with cover)"""
    cands = []
    for d in dets:
        box = [v * 4 for v in d['box']]
        if any(av.track_iou(c['box'], box) > 0.7 for c in cands):
            continue
        cov = None
        if af is not None and d['mask'] is not None:
            h, w = d['mshape']
            m = np.unpackbits(d['mask'])[: h * w].reshape(h, w).astype(bool)
            cov = av.mask_cover(m, d['box'], d['mask_k'], af)
        c = dict(id=len(cands) + 1, box=[int(round(v)) for v in box], conf=round(d['conf'], 3), d=d)
        if cov is not None:
            c['cover'] = round(cov, 3)
        cands.append(c)
    return cands


def match(ref, var, thr=0.5):
    """greedy by IoU, same class -> number of matched pairs"""
    pairs = sorted(
        ((iou(r['box'], v['box']), i, j) for i, r in enumerate(ref) for j, v in enumerate(var) if r['cls'] == v['cls']),
        reverse=True,
    )
    ui, uj, n = set(), set(), 0
    for s, i, j in pairs:
        if s < thr:
            break
        if i in ui or j in uj:
            continue
        ui.add(i)
        uj.add(j)
        n += 1
    return n


def boot(vals, groups, seed=SEED):
    """mean and percentile 95 % CI of per-frame values vals, resampling whole groups (chunks)"""
    vals = np.asarray(vals, float)
    if not len(vals):
        return None
    g = np.asarray(groups)
    ug = np.unique(g)
    s = np.array([vals[g == u].sum() for u in ug])
    n = np.array([(g == u).sum() for u in ug])
    rng = np.random.default_rng(seed)
    ix = rng.integers(0, len(ug), (BOOT, len(ug)))
    m = s[ix].sum(1) / n[ix].sum(1)
    return dict(
        mean=float(vals.mean()),
        lo=float(np.percentile(m, 2.5)),
        hi=float(np.percentile(m, 97.5)),
        n=int(len(vals)),
        chunks=int(len(ug)),
    )


def dp(a, b):
    """|a - b| of two scores; 0 when both are None (no score), inf when only one is"""
    if a is None and b is None:
        return 0.0
    return float('inf') if a is None or b is None else abs(a - b)


def load_seed(work, v, c, f):
    p = os.path.join(work, v, c, f + '.json')
    return json.load(open(p)) if os.path.exists(p) else None


def main():
    work, out = sys.argv[1], sys.argv[2]
    import af_viewer as av  # runtime pick code, run as the Store runs it

    chunks = {c['id']: c for c in json.load(open(os.path.join(work, 'chunks.json')))}
    frames = []
    for f in sorted(os.listdir(os.path.join(work, 'p1', 'det'))):
        r = pickle.load(open(os.path.join(work, 'p1', 'det', f), 'rb'))
        c = chunks[r['chunk']]
        if c['id'] == 'nb':
            iso = int(re.search(r'iso(\d+)', r['file']).group(1))
        else:
            iso = c['iso']
        r['iso'], r['band'], r['stratum'] = iso, band_of(iso), c['stratum']
        r['key'] = r['chunk']
        frames.append(r)
    names = [v for v in frames[0]['dets'] if v != 'ref']
    if len(sys.argv) > 3:
        names = sys.argv[3].split(',')
    seeds = {}
    for r in frames:
        s = load_seed(work, 'ref', r['chunk'], r['file'])
        r['af'] = s['af_box'] if s and s.get('af_box') else None
        r['multi'] = s is not None and not s.get('af_box')
    res = dict(
        n_frames=len(frames),
        n_single_af=sum(1 for r in frames if r['af']),
        n_multi_af=sum(1 for r in frames if r['multi']),
    )
    res['bands'] = {b: sum(1 for r in frames if r['band'] == b) for b in BANDS}
    res['variants'] = {}
    for v in names:
        rows = []
        for r in frames:
            ref, var = (
                r['dets']['ref'],
                r['dets'].get(ALIAS.get(v, v)),
            )  # ref2: second reference run of the viewer (noise floor); hybrid: the same full-frame detect as fast
            if var is None:
                continue
            row = dict(chunk=r['chunk'], file=r['file'], band=r['band'], af=r['af'] is not None)
            for t, key in ((0.2, 'a'), (0.5, 'b')):
                rr = [d for d in ref if d['conf'] >= t]
                vv = [d for d in var if d['conf'] >= t]
                m = match(rr, vv)
                row['n_ref_' + key], row['n_var_' + key], row['m_' + key] = len(rr), len(vv), m
            if r['af']:
                cr, cv = candidates(ref, r['af'], av), candidates(var, r['af'], av)
                pr, pv = av.autoseed_pick(cr, r['af']), av.autoseed_pick(cv, r['af'])
                row['pick_ref'], row['pick_var'] = pr is not None, pv is not None
                row['box_ref'], row['box_var'] = (pr or {}).get('box'), (pv or {}).get('box')
                row['cls_ref'], row['cls_var'] = (pr or {}).get('d', {}).get('cls'), (pv or {}).get('d', {}).get('cls')
                row['af_box'] = r['af']
                row['agree'] = (pr is None and pv is None) or (
                    pr is not None and pv is not None and iou(pr['box'], pv['box']) >= 0.5
                )
                if pr is not None and pv is not None:
                    row['box_iou'] = iou(pr['box'], pv['box'])
                    if pr['d']['mask'] is not None and pv['d']['mask'] is not None:
                        a, b = full_mask(pr['d'], r['shape']), full_mask(pv['d'], r['shape'])
                        u = (a | b).sum()
                        row['mask_iou'] = float((a & b).sum() / u) if u else 1.0
                    row['same_cls'] = pr['d']['cls'] == pv['d']['cls']
                    row['conf_ref'], row['conf_var'] = pr['conf'], pv['conf']
            # downstream
            sr, sv = load_seed(work, 'ref', r['chunk'], r['file']), load_seed(work, v, r['chunk'], r['file'])
            if r['af'] and sr is not None and sv is not None:
                a, b = sr.get('seed'), sv.get('seed')
                row['seed_ref'], row['seed_var'] = a is not None, b is not None
                if a is not None and b is not None:
                    row['lvl_ref'], row['lvl_var'] = a.get('level'), b.get('level')
                    row['p_ref'], row['p_var'] = a.get('p'), b.get('p')
                    row['sub_lvl_ref'], row['sub_lvl_var'] = a.get('sub_level'), b.get('sub_level')
                    row['sub_p_ref'], row['sub_p_var'] = a.get('sub_p'), b.get('sub_p')
                    row['src_ref'], row['src_var'] = a.get('src'), b.get('src')
            rows.append(row)
        res['variants'][v] = summarize(rows)
        res['variants'][v]['rows'] = rows
    # times
    res['time'] = {}
    for v in ['ref'] + names:
        t = [r['dt'][v] for r in frames[WARM:] if v in r['dt']]
        if t:
            res['time'][v] = dict(median=float(np.median(t)), p90=float(np.percentile(t, 90)), n=len(t))
    json.dump(res, open(out, 'w'), indent=1)
    for v, s in res['variants'].items():
        print(v)
        for k, x in s.items():
            if k != 'rows':
                print('  ', k, fmt(x))


def fmt(x):
    if isinstance(x, dict) and 'lo' in x:
        return '%.4f [%.4f, %.4f] n=%d chunks=%d' % (x['mean'], x['lo'], x['hi'], x['n'], x['chunks'])
    if isinstance(x, dict):
        return {k: fmt(y) for k, y in x.items()}
    return x


def summarize(rows):
    """pooled and per-band statistics of one variant"""
    out = {}

    def stat(name, sel, val):
        for b in (None,) + BANDS:
            rs = [r for r in rows if sel(r) and (b is None or r['band'] == b)]
            if not rs:
                continue
            x = boot([val(r) for r in rs], [r['chunk'] for r in rs])
            out.setdefault(name, {})['all' if b is None else b] = x

    has = lambda k: lambda r: k in r
    stat('pick_agree', lambda r: r['af'] and 'agree' in r, lambda r: float(r['agree']))
    stat('pick_agree_both', lambda r: r['af'] and r.get('pick_ref') and r.get('pick_var'), lambda r: float(r['agree']))
    stat('ref_pick_lost', lambda r: r['af'] and r.get('pick_ref'), lambda r: float(not r['pick_var']))
    stat('extra_pick', lambda r: r['af'] and not r.get('pick_ref') and 'pick_ref' in r, lambda r: float(r['pick_var']))
    stat('box_iou_ge_0.5', has('box_iou'), lambda r: float(r['box_iou'] >= 0.5))
    stat('box_iou_mean', has('box_iou'), lambda r: r['box_iou'])
    stat('mask_iou_mean', has('mask_iou'), lambda r: r['mask_iou'])
    for key in 'ab':
        t = '0.20' if key == 'a' else '0.50'
        for b in (None,) + BANDS:
            rs = [r for r in rows if b is None or r['band'] == b]
            nr, nv, m = (sum(r[k + key] for r in rs) for k in ('n_ref_', 'n_var_', 'm_'))
            out.setdefault('recall_conf' + t, {})['all' if b is None else b] = dict(
                match=int(m), ref=int(nr), mean=m / nr if nr else None
            )
            out.setdefault('precision_conf' + t, {})['all' if b is None else b] = dict(
                match=int(m), var=int(nv), mean=m / nv if nv else None
            )
    # chunk-level bootstrap of the pooled recall / precision
    for key in 'ab':
        t = '0.20' if key == 'a' else '0.50'
        for nm, num, den in (('recall_boot', 'm_', 'n_ref_'), ('precision_boot', 'm_', 'n_var_')):
            g = {}
            for r in rows:
                a = g.setdefault(r['chunk'], [0, 0])
                a[0] += r[num + key]
                a[1] += r[den + key]
            ks = list(g)
            mm = np.array([g[k][0] for k in ks], float)
            dd = np.array([g[k][1] for k in ks], float)
            rng = np.random.default_rng(SEED)
            ix = rng.integers(0, len(ks), (BOOT, len(ks)))
            v = mm[ix].sum(1) / np.maximum(dd[ix].sum(1), 1)
            out[nm + '_conf' + t] = dict(
                mean=float(mm.sum() / max(dd.sum(), 1)),
                lo=float(np.percentile(v, 2.5)),
                hi=float(np.percentile(v, 97.5)),
                n=int(dd.sum()),
                chunks=len(ks),
            )
    # downstream: frames with a ref seed
    stat('seed_lost', lambda r: r.get('seed_ref'), lambda r: float(not r['seed_var']))
    stat('seed_extra', lambda r: 'seed_ref' in r and not r['seed_ref'], lambda r: float(r['seed_var']))
    chg = lambda r: float((not r['seed_var']) or r['lvl_ref'] != r['lvl_var'])
    stat('level_changed', lambda r: r.get('seed_ref'), chg)
    sub = lambda r: float((not r['seed_var']) or r['sub_lvl_ref'] != r['sub_lvl_var'])
    stat('subject_level_changed', lambda r: r.get('seed_ref'), sub)
    for thr in (0.01, 0.05, 0.10):
        stat(
            'p_changed_%.2f' % thr,
            lambda r: r.get('seed_ref'),
            lambda r, thr=thr: float((not r['seed_var']) or dp(r['p_ref'], r['p_var']) > thr),
        )
    stat(
        'dp_mean_both',
        lambda r: 'p_var' in r and r['p_ref'] is not None and r['p_var'] is not None,
        lambda r: abs(r['p_ref'] - r['p_var']),
    )
    stat(
        'subject_p_changed_0.05',
        lambda r: r.get('seed_ref'),
        lambda r: float((not r['seed_var']) or dp(r['sub_p_ref'], r['sub_p_var']) > 0.05),
    )
    return out


if __name__ == '__main__':
    main()
