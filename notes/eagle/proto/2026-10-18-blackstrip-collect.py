#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Collect rb_sn and the black-strip noise inputs for the pair crops and
# the validation-set AF boxes.
"""usage: blackstrip-collect.py pairs SCORES_JSON PICKS_DIR OUT_JSON   (the judged 480 px crops of validate.py's cache)
       blackstrip-collect.py val AFBOX_JSON VAL_ROOT OUT_JSON         (the AF box of every validation frame)

Per frame: rb_sn (re-measured, a check of the crop mapping against the cache), sn_pred (flat-box simulation through the
runtime chain at the region's per-plane median signal), sn_cf, the noise line (a, step, b per plane), white and black,
the per-plane medians. A frame whose own a fails gets the median own a of its burst's frames at the same ISO (runtime
step 2, pool), else the burst's a/ISO times its ISO (step 3). Labels: none (the owner's picks are read only for the crop
registration of each frame). Incremental: OUT_JSON is rewritten after every burst and reused."""

import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def _mod(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


bsln = _mod('bsln', os.path.join(HERE, '2026-10-18-blackstrip-ln.py'))
V = _mod('validate', os.path.join(REPO, 'analysis-scripts', 'pairval', 'validate.py'))

# frame roots per set (read only), from MAGPIE_BLACKSTRIP_ROOTS: SET=DIR entries separated by os.pathsep (file numbers repeat
# across cards, so every set has its own scoped roots). The run of 2026-10-18 used: H=<ssd>, C=<ssd>/2026-October-16-card,
# P=<ssd>/2026-October-16-card, P=<ssd>, R=<offload>/shoots/park1, R=<offload>/shoots, R=$MAGPIE_RAWS/shoots
ROOTS = [r for r in os.environ.get('MAGPIE_BLACKSTRIP_ROOTS', '').split(os.pathsep) if r]


def burst_measure(items):
    """items: list of (path, box JPEG px). -> list of measure() dicts (or dict(err)) with the pool fill"""
    from field import pairscore, rawgate

    rows, own = [], {}
    for p, box in items:
        try:
            row = pairscore.frame_row(p)[0]
            rd = rawgate._noise_read(
                p,
                dict(af_mode='single', af_boxes=','.join(str(int(round(v))) for v in box), iso=row['iso']),
                window=box,
            )
            a, st = bsln.noise_line(p, rd)
            rows.append(row)
            if st == 'frame':
                own.setdefault(row['iso'], []).append(a)
        except Exception as e:  # noqa: BLE001 (prototype: record and go on)
            rows.append(None)
    pool = {k: float(np.median(v)) for k, v in own.items()}
    slope = [x / k for k, v in own.items() for x in v]
    out = []
    for (p, box), row in zip(items, rows):
        if row is None:
            out.append(dict(err='no row or no noise read'))
            continue
        fill = pool.get(row['iso'])
        if fill is None and slope:
            fill = float(np.median(slope)) * row['iso']
        try:
            r = bsln.measure(p, box, row['iso'], a_fill=fill)
            from field import rawcrop

            inf = rawcrop.info(p)
            r.update(white=float(inf['white']), iso=row['iso'])
            r.pop('bx', None)
            out.append(r)
        except Exception as e:  # noqa: BLE001
            out.append(dict(err=str(e)[:200]))
    return out


def run_pairs(scores_json, picks_dir, out_json):
    cache = json.load(open(scores_json))
    res = json.load(open(out_json)) if os.path.isfile(out_json) else {}
    sets = {s: V.read_picks(os.path.join(picks_dir, s, 'picks.csv'), s) for s in ('H', 'C', 'P', 'R')}
    regs = {}
    for s, groups in sets.items():
        for (key, crop), g in groups.items():
            regs[f'{s}|{key}|{crop}'] = g['reg']
    for ck, e in cache.items():
        if ck in res:
            continue
        s, key, crop = ck.split('|')
        reg = regs.get(ck)
        if reg is None:
            print('no picks for', ck)
            continue
        x0, y0, side = (int(v) for v in crop.split(','))
        items, names = [], []
        for n in e['names']:
            p = V.find(ROOTS, key, n, s)
            if p is None or n not in reg:
                continue
            from field import rawcrop

            cl, ct = rawcrop.info(p)['crop'][:2]
            dy, dx = reg[n]
            sx, sy = x0 + 2 * int(dx), y0 + 2 * int(dy)
            items.append((p, (sx - cl, sy - ct, sx - cl + side, sy - ct + side)))
            names.append(n)
        ms = burst_measure(items)
        res[ck] = {n: m for n, m in zip(names, ms)}
        cached = {n: f.get('rb_sn') for n, f in zip(e['names'], e['frames'])}
        d = [
            m['rb_sn'] / cached[n]
            for n, m in res[ck].items()
            if 'rb_sn' in m and cached.get(n) and math.isfinite(m['rb_sn'])
        ]
        print(
            f'{ck}: {len(names)} frames, rb_sn re-measured / cached median {np.median(d) if d else float("nan"):.3f}',
            flush=True,
        )
        json.dump(res, open(out_json + '.new', 'w'))
        os.replace(out_json + '.new', out_json)


def run_val(afbox_json, val_root, out_json):
    from field import pairscore

    rows = json.load(open(afbox_json))
    res = json.load(open(out_json)) if os.path.isfile(out_json) else {}
    bursts = {}
    for rel in sorted(rows):
        bursts.setdefault(os.path.dirname(rel), []).append(rel)
    for b, rels in bursts.items():
        if all(r in res for r in rels):
            continue
        items, keep = [], []
        for rel in rels:
            p = os.path.join(val_root, rel)
            try:
                box = pairscore.frame_row(p)[2]
            except Exception:
                box = None
            if box is None:
                res[rel] = dict(err='no box')
                continue
            items.append((p, box))
            keep.append(rel)
        for rel, m in zip(keep, burst_measure(items)):
            res[rel] = m
        print(f'{b}: {len(keep)} frames', flush=True)
        json.dump(res, open(out_json + '.new', 'w'))
        os.replace(out_json + '.new', out_json)


if __name__ == '__main__':
    if sys.argv[1] == 'pairs':
        run_pairs(*sys.argv[2:5])
    elif sys.argv[1] == 'val':
        run_val(*sys.argv[2:5])


def run_afbox(scores_json, out_json):
    """the AF box of every frame of the R, C and P bursts of the cache: the merged inputs track.measure gives the box (as
    pairscore does for logit_af) plus the black-strip measurement of the same box. -> OUT_JSON {ck: {name: dict}}"""
    from field import pairscore

    cache = json.load(open(scores_json))
    res = json.load(open(out_json)) if os.path.isfile(out_json) else {}
    for ck, e in cache.items():
        s, key, crop = ck.split('|')
        if s == 'H' or ck in res:
            continue
        items, names, mm = [], [], []
        for n in e['names']:
            p = V.find(ROOTS, key, n, s)
            if p is None:
                continue
            try:
                row, jpg, af, _o = pairscore.frame_row(p)
            except Exception:
                continue
            if af is None:
                continue
            ro = {}
            m = pairscore._read(p, jpg, row, af, ro)
            if m is None:
                continue
            es = pairscore._num(ro.get('rb_es_n50'))
            mm.append(
                dict(
                    fa_p=pairscore._num(m.get('lib_p')),
                    fa_tile75=pairscore._num(m.get('fa_tile75')),
                    rb_sn=pairscore._num(m.get('rb_sn')),
                    es_n50=pairscore._num(m.get('es_n50')),
                    x_E=pairscore._num(m.get('x_E')),
                    airy=pairscore._num(m.get('airy')) or 0.0,
                    logit_af=pairscore._num(m.get('logit')),
                    box=[float(v) for v in af],
                )
            )
            items.append((p, af))
            names.append(n)
        bs = burst_measure(items)
        res[ck] = {n: dict(f, bs=b) for n, f, b in zip(names, mm, bs)}
        print(f'{ck}: {len(names)} AF boxes', flush=True)
        json.dump(res, open(out_json + '.new', 'w'))
        os.replace(out_json + '.new', out_json)


if __name__ == '__main__' and sys.argv[1] == 'afbox':
    run_afbox(*sys.argv[2:4])
