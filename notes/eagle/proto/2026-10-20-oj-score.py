#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Own-encode study: score the pair crops and keep the low-ISO greys.
"""Pass 1 of the own-encode study (notes/eagle/2026-10-20-own-jpeg-encode.md).

Same as 2026-10-20-et-score.py (merged14 cache format; shrink, JPEG and Exposure Tone box inputs measured by one library call
on one region, the RAW Box decode region Rd of the judged crop), plus: for every frame below ISO 1600 it writes an npz to
--npz-dir with what pass 2 (2026-10-20-oj-arms.py) needs to build every arm without decoding again:

  y_shr   float32, the shrunk linear luma over Rd (1.0 = white level after WB)
  jpg     uint8, the embedded JPEG's grey over Rd (the camera JPEG box)
  rd      Rd in JPEG px (x0, y0, x1, y1); the JPEG's 8 x 8 luma grid starts at JPEG px (0, 0), so the first full DCT block of
          the grey starts at column (-x0) mod 8 and row (-y0) mod 8
  bx      the box inside Rd (library box argument)
  row     the frame row fields the library classification reads (json)

Labels: none read here except the frame lists of the pick copies.
usage: oj-score.py --set NAME=picks.csv ... --root [SET=]DIR ... --out scores.json --npz-dir DIR
       [--sweeps sweeps.json --sweep-root DIR]"""

import argparse
import hashlib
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

TAG = 'oj1'
CUT = 1600
NPZ_DIR = None


def feats3(img, fr):
    f = AB.box_feats(img, fr)
    return None if f is None else dict(fa_p=f[0], fa_tile75=f[1], es_n50=f[2])


def npz_name(ck, k):
    return hashlib.sha1(f'{ck}#{k}'.encode()).hexdigest()[:16] + '.npz'


def score_burst(ck, paths, crop, reg):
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
            frow = {k2: row.get(k2) for k2 in ('iso', 'fnum', 'fl', 'sensor_diag', 'img_w', 'img_h', 'exp_s')}
            fr = dict(bx=list(bx), iso=row.get('iso'), row=frow)
            y_shr, _yf, _yb = X.lumas(p, Rd, rd)
            jg = tjdec.decode_gray(jpg, Rd)
            s = feats3(rawcrop.tone_m(y_shr), fr)
            rec['raw_rt'] = {kk: rec['raw'].get(kk) for kk in ('fa_p', 'fa_tile75', 'es_n50')}
            for kk in ('fa_p', 'fa_tile75', 'es_n50'):
                rec['raw'][kk] = None if s is None else s[kk]
            rec['jpg_rt'] = rec.get('jpg')
            rec['jpg'] = feats3(jg, fr)
            rec['etone'] = feats3(ET.exposure_tone(y_shr), fr)
            rec['y_med'] = float(np.median(y_shr))
            iso = row.get('iso')
            if iso is not None and float(iso) < CUT and NPZ_DIR:
                nm = npz_name(ck, k)
                np.savez_compressed(
                    os.path.join(NPZ_DIR, nm),
                    y_shr=np.asarray(y_shr, np.float32),
                    jpg=np.asarray(jg, np.uint8),
                    rd=np.array(Rd, np.int64),
                    bx=np.array(bx, np.int64),
                    row=json.dumps(fr),
                )
                rec['npz'] = nm
        except Exception as e:
            rec['et_error'] = repr(e)
    return recs


def main():
    global NPZ_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', default=[])
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--npz-dir', required=True)
    ap.add_argument('--sweeps', default=None)
    ap.add_argument('--sweep-root', default=None)
    a = ap.parse_args()
    NPZ_DIR = a.npz_dir
    os.makedirs(NPZ_DIR, exist_ok=True)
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
        fr = score_burst(ck, paths, crop, reg)
        cache[ck] = dict(v=TAG, iso=iso, names=names, paths=[os.path.basename(p) for p in paths], frames=fr)
        print(f'scored {ck}: {len(names)} frames, {time.perf_counter() - t0:.0f} s, iso {iso}', flush=True)
        save()


if __name__ == '__main__':
    main()
