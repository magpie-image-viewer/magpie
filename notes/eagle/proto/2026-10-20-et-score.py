#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Exposure Tone acceptance test: score the pair crops with three box inputs.
"""Scores every frame of the Pair Rating crops (and the card sweeps) once, in the cache format of 2026-10-19-m14-score.py (lite),
with the three box inputs measured the same way on the same region (the RAW Box decode region of the judged crop):

  raw    the shipped RAW Box: shrunk full decode, MHC, camera-matrix luma, Scoring Tone (rawcrop.tone_m). fa_p, fa_tile75 and
         es_n50 are measured here from the grey (track.measure returns the JPEG's es_n50 below ISO 1600 since merged14, so its
         own value is not used). sn_ref, x_E, td, airy and the noise line are the shipped ones.
  jpg    the embedded JPEG's grey on the same region, same library call
  etone  the shrunk luma through the Exposure Tone (2026-10-20-jl-exposure-tone.py: N_EXP 1.10, C_EXP 0.1058, TOP 275)

The library call is cppbox.measure_u8 -> cppmodel.classify with the Diffraction Correction (fa_p), diffraction.tile75 of
es_q75 (fa_tile75) and es_n50, prefix rb_ (2026-10-20-jl-ablate.py box_feats).

Labels: none read here except the frame lists of the pick copies.
usage: et-score.py --set NAME=picks.csv ... --root [SET=]DIR ... --out scores.json [--sweeps sweeps.json --sweep-root DIR]"""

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
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


X = _load('jlextract', os.path.join(HERE, '2026-10-20-jl-extract.py'))  # lumas(); loads m14-score (LAST_READ patch)
AB = _load('jlablate', os.path.join(HERE, '2026-10-20-jl-ablate.py'))  # box_feats()
ET = _load('jlexptone', os.path.join(HERE, '2026-10-20-jl-exposure-tone.py'))  # exposure_tone()
M14 = X.M14
import validate as V  # noqa: E402

TAG = 'et1'


def feats3(img, fr):
    f = AB.box_feats(img, fr)
    return None if f is None else dict(fa_p=f[0], fa_tile75=f[1], es_n50=f[2])


def score_burst(paths, crop, reg):
    from field import pairscore, rawcrop, rawgate, tjdec

    recs = M14.score_burst(paths, crop, reg, True)
    x0, y0, side = (int(v) for v in crop.split(','))
    for k, p in enumerate(paths):
        rec = recs[k]
        rec['etone'] = None
        if rec.get('raw') is None:
            continue
        try:
            row, jpg, _af, (cl, ct) = pairscore.frame_row(p)
            dy, dx = reg[k]
            sx, sy = x0 + 2 * int(dx), y0 + 2 * int(dy)
            box = (sx - cl, sy - ct, sx - cl + side, sy - ct + side)
            M14.LAST_READ.clear()
            m = pairscore._read(p, jpg, row, box, {})
            rd = dict(M14.LAST_READ)
            if m is None or rd.get('inf') is None:
                continue
            reg_ = rawgate.box_region(box, rd['inf']['crop'][2], rd['inf']['crop'][3])
            if reg_ is None:
                continue
            Rd, _ib, bx = reg_
            fr = dict(
                bx=list(bx),
                iso=row.get('iso'),
                row={k2: row.get(k2) for k2 in ('iso', 'fnum', 'fl', 'sensor_diag', 'img_w', 'img_h', 'exp_s')},
            )
            y_shr, _yf, _yb = X.lumas(p, Rd, rd)
            s = feats3(rawcrop.tone_m(y_shr), fr)
            rec['raw_rt'] = {kk: rec['raw'].get(kk) for kk in ('fa_p', 'fa_tile75', 'es_n50')}
            for kk in ('fa_p', 'fa_tile75', 'es_n50'):
                rec['raw'][kk] = None if s is None else s[kk]
            rec['jpg_rt'] = rec.get('jpg')
            rec['jpg'] = feats3(tjdec.decode_gray(jpg, Rd), fr)
            rec['etone'] = feats3(ET.exposure_tone(y_shr), fr)
            rec['y_med'] = float(np.median(y_shr))
        except Exception as e:
            rec['et_error'] = repr(e)
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', default=[])
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--sweeps', default=None)
    ap.add_argument('--sweep-root', default=None)
    a = ap.parse_args()
    from field import pairscore

    cache = json.load(open(a.out)) if os.path.isfile(a.out) else {}

    def save():
        with open(a.out + '.new', 'w', encoding='utf-8') as f:
            json.dump(cache, f)
        os.replace(a.out + '.new', a.out)

    jobs = []
    if a.sweeps:
        for sw in json.load(open(a.sweeps))['sweeps']:
            if sw['c0'] is None or not math.isfinite(sw['c0']):
                continue
            folder = sw['key'].split('/')[0]
            paths = [os.path.join(a.sweep_root, folder, n) for n in sw['names']]
            jobs.append((f'S|{sw["key"]}|{sw["crop"]}', sw['names'], paths, sw['crop'], sw['reg'], sw['iso']))
    for spec in a.set:
        sname, path = spec.split('=', 1)
        for (key, crop), g in V.read_picks(path, sname).items():
            names = g['names']
            paths = [V.find(a.root, key, n, sname) for n in names]
            jobs.append((f'{sname}|{key}|{crop}', names, paths, crop, [g['reg'][n] for n in names], None))
    for ck, names, paths, crop, reg, iso in jobs:
        if ck in cache and cache[ck].get('v') == TAG:
            continue
        if any(p is None or not os.path.isfile(p) for p in paths):
            print('missing frames, left out:', ck, flush=True)
            continue
        if iso is None:
            try:
                iso = pairscore.frame_row(paths[0])[0].get('iso')
            except Exception:
                iso = None
        t0 = time.perf_counter()
        fr = score_burst(paths, crop, reg)
        cache[ck] = dict(v=TAG, iso=iso, names=names, paths=[os.path.basename(p) for p in paths], frames=fr)
        print(f'scored {ck}: {len(names)} frames, {time.perf_counter() - t0:.0f} s, iso {iso}', flush=True)
        save()


if __name__ == '__main__':
    main()
