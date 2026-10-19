#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Edge / texture push-pull, pass 1b: the pair frames on their camera AF box.
"""Pass 1 on the camera AF box instead of the judged crop: every frame of the owner's Pair Rating bursts is measured on its own
single camera AF box (the runtime's target when no user box is set; a frame with several AF points, or none, has no target and
is left out, as the runtime leaves it unrated). The record format is that of 2026-10-20-pp-score.py (the merged14 inputs: RAW Box
box readings from the RAW grey, the embedded JPEG box readings on the same region, sn_ref, x_E, the Empty Target reading, the noise
line) and the mosaic window of every frame is saved as an .npz for pass 2. This is the owner's case: an AF box that holds sky,
background or branches next to the subject; the judged crops of pass 1 sit on the subject.

Labels: none read here except the frame lists of the pick copies.
usage: pp-score-af.py --set NAME=picks.csv ... --root [SET=]DIR ... --out scores_af.json --npz DIR"""

import argparse
import importlib.util
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


PS = _load('ppscore', os.path.join(HERE, '2026-10-20-pp-score.py'))  # installs the window-saving lumas hook
ET = PS.ET
M14 = ET.M14
import validate as V  # noqa: E402

TAG = 'ppaf1'


def single_box(path):
    """(row, jpg, box, crop origin) with box the frame's single camera AF box in JPEG px, or None for several points / none"""
    from field import fastframe, frame, meta, pairscore

    row, jpg, _box, crop = pairscore.frame_row(path)
    e, _head, _jpg = fastframe._meta(path, os.path.basename(path), False)
    W, H = row['img_w'], row['img_h']
    mode, use, _mbox = fastframe._use_box(meta.af_boxes(e, W, H), frame._in_focus_points(e), W, H)
    box = tuple(int(round(float(v))) for v in use[0]) if mode == 'single' and use else None  # whole JPEG px
    return row, jpg, box, crop


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def score_burst_af(paths):
    """per-frame records of one burst, each on its own camera AF box"""
    from field import cppmodel, framenoise, rawcrop, rawgate, tjdec

    out = []
    for p in paths:
        rec = dict(raw=None, jpg=None, noise=None, tg_state='', npz=None, box=None)
        out.append(rec)
        try:
            r = framenoise.measure_file(p, rawcrop.info(p))
            rec['noise'] = (float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None
            row, jpg, box, _crop = single_box(p)
        except Exception as e:
            rec['error'] = repr(e)
            continue
        if box is None:
            continue
        rec['box'] = list(box)
        rec['exif'] = dict(iso=row.get('iso'), fnum=row.get('fnum'), fl=row.get('fl'), exp_s=row.get('exp_s'))
        ro = {}
        M14.LAST_READ.clear()
        PS.SAVED.clear()
        from field import pairscore

        m = pairscore._read(p, jpg, row, box, ro)
        rd = dict(M14.LAST_READ)
        if m is None or rd.get('inf') is None:
            continue
        sn_ref = _num(m.get('sn_ref'))
        if sn_ref is None and rec['noise'] is not None:
            b_g = _num(ro.get('raw_bg'))
            sn_ref = _num(
                rawgate.sn_ref_of(rec['noise'][0], rec['noise'][1] if b_g is None else b_g, ro.get('raw_full'))
            )
        tg, tl = m.get('tg_state') or '', _num(m.get('tg_l'))
        if tl is None and rec['noise'] is not None:
            tg = rawgate.target_state(ro, rec['noise'][0])[0]
        rec['tg_state'] = tg
        rec['raw'] = dict(
            fa_p=None, fa_tile75=None, es_n50=None, sn_ref=sn_ref, x_E=_num(m.get('x_E')), airy=_num(m.get('airy')) or 0.0,
            rb_sn=_num(m.get('rb_sn')), has_rb=bool(cppmodel.has_raw_box(ro)), td=ro.get('raw_td') or None,
            bg=_num(ro.get('raw_bg')),
        )  # fmt: skip
        try:
            reg_ = rawgate.box_region(box, rd['inf']['crop'][2], rd['inf']['crop'][3])
            Rd, _ib, bx = reg_
            fr = dict(
                bx=list(bx),
                iso=row.get('iso'),
                row={k2: row.get(k2) for k2 in ('iso', 'fnum', 'fl', 'sensor_diag', 'img_w', 'img_h', 'exp_s')},
            )
            y_shr, _yf, _yb = ET.X.lumas(p, Rd, rd)  # the hook saves the analysis window
            s = ET.feats3(rawcrop.tone_m(y_shr), fr)
            for kk in ('fa_p', 'fa_tile75', 'es_n50'):
                rec['raw'][kk] = None if s is None else s[kk]
            rec['jpg'] = ET.feats3(tjdec.decode_gray(jpg, Rd), fr)
        except Exception as e:
            rec['et_error'] = repr(e)
        rec['npz'] = PS.SAVED.get(p)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', default=[])
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--npz', required=True)
    a = ap.parse_args()
    PS.NPZ_DIR = a.npz
    os.makedirs(a.npz, exist_ok=True)
    from field import pairscore

    cache = json.load(open(a.out)) if os.path.isfile(a.out) else {}

    def save():
        with open(a.out + '.new', 'w', encoding='utf-8') as f:
            json.dump(cache, f)
        os.replace(a.out + '.new', a.out)

    for spec in a.set:
        sname, path = spec.split('=', 1)
        for (key, crop), g in V.read_picks(path, sname).items():
            ck = f'{sname}|{key}|{crop}'
            if ck in cache and cache[ck].get('v') == TAG:
                continue
            names = g['names']
            paths = [V.find(a.root, key, n, sname) for n in names]
            if any(p is None or not os.path.isfile(p) for p in paths):
                print('missing frames, left out:', ck, flush=True)
                continue
            try:
                iso = pairscore.frame_row(paths[0])[0].get('iso')
            except Exception:
                iso = None
            t0 = time.perf_counter()
            fr = score_burst_af(paths)
            nbox = sum(r['raw'] is not None for r in fr)
            cache[ck] = dict(v=TAG, iso=iso, names=names, paths=[os.path.basename(p) for p in paths], frames=fr)
            print(
                f'scored {ck}: {len(names)} frames, {nbox} on an AF box, {time.perf_counter() - t0:.0f} s, iso {iso}',
                flush=True,
            )
            save()


if __name__ == '__main__':
    main()
