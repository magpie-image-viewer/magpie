#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, branch sparrow-eye-algos): stage 1 of "which algorithms score well on the eyes" =
recompute, from the RAWs at this commit, every per-frame sharpness reading of the runtime on four sets of boxes, each algorithm alone.
No runtime change; not imported by the runtime. Nothing is read from a frozen score file (the stack card's old scores/*.json only
supply the frame paths and the AF zone box of each stack, which are inputs, not readings).

Sets (--set): eye = the 28 owner-graded eye boxes of testsets/card-eyebox-2026-10-25, box = the camera AF box (pairscore.frame_row);
diag = the owner's diag frames in testsets/diag-2026-10 (AF box; acceptance only); peak = the 16 card peak / control frames of
cardpeak-grading/key.csv (box column of that file, JPEG px); stack = every frame of the kept stacks of the stack card on frame 0's
AF zone box (the same box for every frame, as analysis-scripts/stackcard/score_card.py).

Per frame: track.measure on the box (Detail Contrast fa_p, Box Edges fa_tile75, Edge Steepness es_n50, RAW Edge Width x_E / ew_s,
Spectral Cutoff raw_cut, RAW Detail, Empty Target, the box model p), Detail SNR tdm / tdf on the frame's own noise line, Green
Detail gd_z and the Burst Octaves tile features on the 480 px square at the box centre (regdetail.region_gd, as score_card.py),
Subject Score on a rectangular mask equal to the box (cppmodel.classify_subject on subject_cpu.mask_features; no detector mask
exists for these boxes, so this is a proxy and is labelled so). Main process: Band Octaves absolute bl_x (bandladder.burst_scores on
the frame alone with its own noise line), bl_rel over each stack (burst pooled noise line, as the viewer), Fusion Score
merged.explain one-shot (C = 0; also Absolute Focus, focus_abs.measure on the JPEG grey; gd_z passed as the viewer does, bl_rel only for stack frames).

usage: taskset -c 0-3 $MAGPIE_PY analysis-scripts/eye_algos/collect.py --set eye|diag|peak|stack --out OUT.json [--limit N]"""

import argparse
import csv
import json
import math
import multiprocessing as mp
import os
import sys
import time

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

DATA = '/home/yaro/personal-repos/r52-viewer/magpie-data'
RAWS = os.environ.get('MAGPIE_RAWS', '/home/yaro/r52-raws')
EYE_DIR = f'{RAWS}/testsets/card-eyebox-2026-10-25'
DIAG_DIR = f'{RAWS}/testsets/diag-2026-10'
LABELS = f'{REPO}/analysis-scripts/stackcard/labels.json'  # kept stacks of the stack card
STACK_SCORES = f'{DATA}/sparrow-stackcard-falloff/scores'  # only the frame paths and the stack's box are read from here
SIDE = 480  # px, Green Detail / Burst Octaves square (regdetail.CROP)
PLAIN = (str, list, dict, tuple, type(None))


def num(v):
    """float or None (NaN and inf are None) -> JSON-safe"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def scalars(d):
    """the numeric entries of dict d as {key: float or None}"""
    return {k: num(v) for k, v in d.items() if not isinstance(v, PLAIN)}


def jobs(which, limit=0):
    """the job dicts of one set: set, name, path, box (JPEG px or None = the camera AF box), stack, i"""
    out = []
    if which in ('eye', 'diag'):
        d = EYE_DIR if which == 'eye' else DIAG_DIR
        names = sorted(n for n in os.listdir(d) if n.upper().endswith('.CR3'))
        if not names:
            raise SystemExit(f'no frames in {d}')
        out = [dict(set=which, name=n, path=os.path.join(d, n), box=None, stack=None, i=None) for n in names]
    elif which == 'peak':
        for r in csv.DictReader(open(f'{DATA}/cardpeak-grading/key.csv')):
            if not os.path.isfile(r['path']):
                raise SystemExit(f'missing {r["path"]}')
            out.append(
                dict(
                    set='peak',
                    name=r['link'],
                    path=r['path'],
                    box=[int(v) for v in r['box'].split()],
                    stack=int(r['stack']),
                    i=int(r['i']),
                    kind=r['kind'],
                )
            )
    elif which == 'stack':
        kept = {int(k) for k in json.load(open(LABELS))['x0_bl_rel']['stacks']}
        for sn in sorted(kept):
            d = json.load(open(f'{STACK_SCORES}/{sn:03d}.json'))
            for fr in d['frames']:
                if not os.path.isfile(fr['path']):
                    raise SystemExit(f'missing {fr["path"]}')
                out.append(dict(set='stack', name=fr['name'], path=fr['path'], box=list(d['box']), stack=sn, i=fr['i']))
    else:
        raise SystemExit(f'unknown set {which}')
    return out[:limit] if limit else out


def subject_proxy(jpg, row, box, iso):
    """Subject Score on a rectangular mask equal to the box: (p, level, tiles_q) from cppmodel.classify_subject on the
    Subject-mode features of subject_cpu.mask_features (the detector's mask is not available for these boxes)"""
    from field import cppmodel, focus_abs, subject_cpu, tjdec

    W, H = int(row['img_w']), int(row['img_h'])
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    full = (x0, y0, x1, y1, np.ones((y1 - y0, x1 - x0), np.uint8))
    c = subject_cpu.sm_region(full, W, H)
    gray = tjdec.decode_gray(jpg, c)
    sm = subject_cpu.mask_features(gray, c[:2], full, iso, False)
    r = dict(row)
    r.update(fa_s_conf=1.0, subj_box=f'{x0},{y0},{x1},{y1}')
    for k, col in focus_abs.sm_cols('yolo').items():
        r[col] = sm[k]
    p, lv = cppmodel.classify_subject(r, 'yolo')
    return num(p), lv, int(sm.get('sm_tiles_q') or 0)


def abs_focus(jpg, row, box):
    """Absolute Focus (field/focus_abs.py, fa4h box model on the JPEG grey) of the box: dict(fa_p, fa_tile75, fa_hf, fa_sn, fa_ob,
    fa_level) from focus_abs.measure on the grey decode of the box plus a 48 px margin"""
    from field import focus_abs, tjdec

    W, H = int(row['img_w']), int(row['img_h'])
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    reg = (max(0, x0 - 48), max(0, y0 - 48), min(W, x1 + 48), min(H, y1 + 48))
    gray = tjdec.decode_gray(jpg, reg)
    d = focus_abs.measure(gray, (x0 - reg[0], y0 - reg[1], x1 - reg[0], y1 - reg[1]), row.get('iso'))
    return {k: (v if isinstance(v, str) else num(v)) for k, v in d.items()}


def measure(job):
    """every per-frame reading of one job (stage-1 worker): dict(job fields, pair, feats, noise, bl (E, mloc, m lists), subj,
    meta) or dict(job, err=...)"""
    from field import framenoise, pairscore, rawcrop, rawgate, regdetail

    try:
        p = job['path']
        row, jpg, af, (cl, ct) = pairscore.frame_row(p)
        box = tuple(job['box']) if job['box'] else af
        if box is None:
            return dict(job, err='no box')
        out = dict(job, box_used=[float(v) for v in box], af_box=None if af is None else [float(v) for v in af])
        out['crop_origin'] = [cl, ct]
        for k in ('iso', 'fnum', 'fl', 'fd_mm', 'sensor_diag', 'img_w', 'img_h', 'exp_s'):
            out[k] = num(row.get(k))
        try:
            r = framenoise.measure_file(p, rawcrop.info(p))
            nz = (float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None
        except Exception:
            nz = None
        out['noise'] = nz
        ro = {}
        m = pairscore._read(p, jpg, row, box, ro)
        pair, feats, extra = {}, None, {}
        if m is not None:
            sn_ref = pairscore._num(m.get('sn_ref'))
            if sn_ref is None and nz is not None:
                b_g = pairscore._num(ro.get('raw_bg'))
                sn_ref = pairscore._num(rawgate.sn_ref_of(nz[0], nz[1] if b_g is None else b_g, ro.get('raw_full')))
            tg_l, tg_u, tg = pairscore._num(m.get('tg_l')), pairscore._num(m.get('tg_u')), m.get('tg_state') or ''
            if tg_l is None and nz is not None:
                tg, tg_l, tg_u = rawgate.target_state(ro, nz[0])
                tg_l, tg_u = pairscore._num(tg_l), pairscore._num(tg_u)
            n2 = nz if nz is not None else (None, None)
            tdm, tdf = (pairscore._num(v) for v in rawgate.detail_snr_of(ro, n2[0], n2[1]))
            jpeg = m.get('box_src') == 'jpeg'
            es_in = pairscore._num(ro.get('lib_es_n50')) if jpeg else pairscore._num(m.get('es_n50'))
            feats = dict(
                fa_p=pairscore._num(m.get('in_fa_p')),
                fa_tile75=pairscore._num(m.get('in_fa_tile75')),
                sn_ref=sn_ref,
                es_n50=es_in,
                x_E=pairscore._num(m.get('x_E')),
                tdm=tdm,
                tdf=tdf,
                box_src=m.get('box_src') or 'raw',
                airy=pairscore._num(m.get('airy')) or 0.0,
                box_mb=pairscore._num(ro.get('box_mb')),
                box_mb_dir=pairscore._num(ro.get('box_mb_dir')),
                box_es_dirs=ro.get('box_es_dirs'),
            )
            feats.update(rawgate.parity_inputs(ro))
            feats = {k: (v if isinstance(v, PLAIN) else pairscore._num(v)) for k, v in feats.items()}
            pair = dict(tg_state=tg, tg_l=tg_l, tg_u=tg_u, rb_sn=pairscore._num(m.get('rb_sn')))
            extra = scalars(m)
            out['m_keys'] = sorted(m.keys())
        out.update(pair=pair, feats=feats, extra=extra)
        gd = None
        try:  # Green Detail and the Burst Octaves features, the 480 px square at the box centre
            if nz is not None:
                cx, cy = int((box[0] + box[2]) // 2) + cl, int((box[1] + box[3]) // 2) + ct
                g = regdetail.region_gd(p, rawcrop.info(p), nz, cx - SIDE // 2, cy - SIDE // 2, side=SIDE)
                if g:
                    out['gd_z'] = pairscore._num(g.get('gd_z'))
                    gd = g
                    if g.get('bl'):
                        b = g['bl']
                        out['bl'] = {k: np.asarray(b[k], float).tolist() for k in ('E', 'mloc', 'm')}
        except Exception as e:  # noqa: BLE001
            out['gd_err'] = f'{type(e).__name__}: {e}'
        out['gd_all'] = scalars({k: v for k, v in (gd or {}).items() if k != 'bl'})
        try:
            out['absf'] = abs_focus(jpg, row, box)
        except Exception as e:  # noqa: BLE001
            out['absf_err'] = f'{type(e).__name__}: {e}'
        try:
            out['subj'] = subject_proxy(jpg, row, box, row.get('iso'))
        except Exception as e:  # noqa: BLE001
            out['subj_err'] = f'{type(e).__name__}: {e}'
        return out
    except Exception as e:  # noqa: BLE001
        return dict(job, err=f'{type(e).__name__}: {e}')


def finish(res):
    """main-process readings: Band Octaves bl_x (absolute, the frame's own noise line) and bl_rel (per stack, pooled noise line),
    Fusion Score merged.explain one-shot -> res changed in place"""
    from field import bandladder, merged

    for r in res:
        bl, nz = r.get('bl'), r.get('noise')
        if bl and nz:
            x, _ = bandladder.burst_scores(
                np.array([bl['E']]), np.array([bl['mloc']]), np.array([bl['m']]), nz[0], nz[1]
            )
            r['bl_x'] = num(x[0])
    by = {}
    for r in res:
        if r['set'] == 'stack' and r.get('bl') and r.get('noise'):
            by.setdefault(r['stack'], []).append(r)
    for rs in by.values():
        rs.sort(key=lambda r: r['i'])
        ab = bandladder.pool_noise(
            np.array([r['noise'][0] for r in rs], float), np.array([r['noise'][1] for r in rs], float)
        )
        if ab is not None and len(rs) >= bandladder.MIN_BURST:
            _x, rel = bandladder.burst_scores(
                np.array([r['bl']['E'] for r in rs]),
                np.array([r['bl']['mloc'] for r in rs]),
                np.array([r['bl']['m'] for r in rs]),
                ab[0],
                ab[1],
            )
            for r, v in zip(rs, rel):
                r['bl_rel'] = num(v)
    for r in res:
        f = r.get('feats')
        if not f:
            continue
        d = dict(f, gd_z=r.get('gd_z'), bl_rel=r.get('bl_rel') if bandladder.enabled() else None)
        try:
            r['fusion'] = {k: (v if isinstance(v, PLAIN) else num(v)) for k, v in merged.explain(d).items()}
        except Exception as ex:  # noqa: BLE001
            r['fusion_err'] = f'{type(ex).__name__}: {ex}'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--set', required=True, choices=('eye', 'diag', 'peak', 'stack'))
    ap.add_argument('--out', required=True)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    from field import pairscore

    js = jobs(a.set, a.limit)
    print('set', a.set, 'jobs', len(js), 'score version', pairscore.version(), flush=True)
    t0 = time.time()
    with mp.Pool(4) as pool:
        res = list(pool.imap(measure, js, chunksize=1))
    finish(res)
    json.dump(dict(version=pairscore.version(), set=a.set, rows=res), open(a.out, 'w'))
    print('wrote', a.out, len(res), 'errors', sum('err' in r for r in res), f'{time.time() - t0:.0f} s', flush=True)


if __name__ == '__main__':
    main()
