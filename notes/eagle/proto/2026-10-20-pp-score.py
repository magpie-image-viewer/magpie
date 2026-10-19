#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Edge / texture push-pull, pass 1: score the pair crops, keep the windows.
"""Pass 1 of the push-pull evaluation. Scores every frame of the owner's Pair Rating crops exactly as the 5ar / 5ax harness does
(2026-10-20-et-score.py: the merged14 inputs, the RAW Box box readings measured from the RAW grey, the embedded JPEG box readings,
the Empty Target reading td, sn_ref, x_E), in the same cache format, and also writes the mosaic window every RAW reading of the
crop was read from (rawgate._noise_read: the judged crop plus the rating margin) to one .npz per frame, with what the class map
needs: the CFA phase, the window origin on the sensor, the black levels (R, G1, G2, B), the white level, the Dark Strip read
variances (obv) and the frame's own noise estimate (a, b_g); and the RAW Box grey of the region (uint8, the Scoring Tone of the
shrunk luma, the image the box readings are measured on), its region Rd in JPEG px and the crop offset (sensor = JPEG + crop). Pass 2 (2026-10-20-pp-readings.py) reads the windows, so the class
rules can be changed without a new decode.

Labels: none read here except the frame lists of the pick copies.
usage: pp-score.py --set NAME=picks.csv ... --root [SET=]DIR ... --out scores.json --npz DIR"""

import argparse
import hashlib
import importlib
import importlib.util
import json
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


ET = _load('etscore', os.path.join(HERE, '2026-10-20-et-score.py'))
import validate as V  # noqa: E402

TAG = 'pp1'
NPZ_DIR = None
SAVED = {}  # path -> npz file name, filled by the lumas hook during one burst
_orig_lumas = ET.X.lumas


def _hook_lumas(path, Rd, rd):
    """et-score calls lumas once per frame with the noise read of the judged crop: save its analysis window"""
    out = _orig_lumas(path, Rd, rd)
    try:
        from field import rawcrop

        inf, est = rd['inf'], rd['est']
        grey = rawcrop.tone_m(np.array(out[0], copy=True))  # the shipped RAW Box grey (Scoring Tone) of the region Rd
        key = hashlib.sha1((os.path.abspath(path) + '|' + ','.join(str(v) for v in rd['window'])).encode()).hexdigest()[
            :20
        ]
        fn = os.path.join(NPZ_DIR, key + '.npz')
        np.savez_compressed(
            fn,
            win=np.ascontiguousarray(rd['win'], dtype=np.uint16),
            ph=np.asarray(inf['ph']),
            origin=np.array(rd['window'][:2], float),
            black=np.array(inf['black'], float),
            white=float(inf['white']),
            obv=np.array([float(v) for v in rd['obv']], float),
            a_own=float(est.get('a', np.nan)),
            b_own=float(est.get('b_g', np.nan)),
            grey=np.ascontiguousarray(grey, dtype=np.uint8),
            Rd=np.array([int(v) for v in Rd[:4]]),
            box=np.array(LAST_BOX.get('box') or [-1, -1, -1, -1]),
            crop=np.array([int(v) for v in inf['crop'][:2]]),
            iso=float(inf.get('iso') or np.nan) if isinstance(inf.get('iso'), (int, float)) else np.nan,
        )
        SAVED[path] = os.path.basename(fn)
    except Exception as e:  # a failed save loses this frame's class map only
        print('npz save failed', path, repr(e), flush=True)
    return out


ET.X.lumas = _hook_lumas

LAST_BOX = {}  # the box (JPEG px) of the last pairscore._read call: the box the RAW Box grey's box readings are measured on
_ps = importlib.import_module('field.pairscore')
_orig_read = _ps._read


def _stash_read(path, jpg, row, box, ro=None):
    LAST_BOX['box'] = None if box is None else [int(round(float(v))) for v in box]
    return _orig_read(path, jpg, row, box, ro)


_ps._read = _stash_read


def main():
    global NPZ_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', default=[])
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--npz', required=True)
    a = ap.parse_args()
    NPZ_DIR = a.npz
    os.makedirs(NPZ_DIR, exist_ok=True)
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
            SAVED.clear()
            fr = ET.score_burst(paths, crop, [g['reg'][n] for n in names])
            for p, rec in zip(paths, fr):
                rec['npz'] = SAVED.get(p)
            cache[ck] = dict(v=TAG, iso=iso, names=names, paths=[os.path.basename(p) for p in paths], frames=fr)
            print(f'scored {ck}: {len(names)} frames, {time.perf_counter() - t0:.0f} s, iso {iso}', flush=True)
            save()


if __name__ == '__main__':
    main()
