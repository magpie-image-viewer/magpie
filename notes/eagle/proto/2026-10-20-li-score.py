#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Low-ISO interim: score pair crops and graded-burst crops with every arm.
"""Pass 1 of the low-ISO interim (notes/eagle/2026-10-20-lowiso-interim.md).

One cache in the oj-score format (2026-10-20-oj-score.py: merged14 records; shrink, JPEG and Exposure Tone box inputs measured
by one library call on the RAW Box decode region Rd of the judged crop), plus per frame below ISO 1600 the pre-registered arms
of the low-ISO set (build_lowiso_set.score_job): rec['arms'] = {J, S, E, E_jx2, E_pj50: [fa_p, fa_tile75, es_n50]}.

Jobs:
  --set NAME=picks.csv   the owner's pair-pick copies (H, C, P, R, V1, V2), crops and registration from the picks rows
  --graded F             graded bursts of 2026-10-20-li-pairs.py (register step): crop pinned on the reference frame's AF box
                         by the pair page's own preparation (pairs.prepare, part 'af'), as the low-ISO builder does

Labels: none read here (the frame lists and crops only).
usage: li-score.py [--set NAME=picks.csv ...] [--root [SET=]DIR ...] [--graded registered.json] --out scores.json
       --npz-dir DIR --tmp DIR [--iso-max N] [--arm-iso-max N]"""

import argparse
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


BL = _load('buildlowiso', os.path.join(REPO, 'analysis-scripts', 'pairval', 'build_lowiso_set.py'))
import validate as V  # noqa: E402

TAG = 'li2'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', default=[])
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--graded', default=None)
    ap.add_argument('--out', required=True)
    ap.add_argument('--npz-dir', required=True)
    ap.add_argument('--tmp', required=True)
    ap.add_argument('--iso-max', type=float, default=1e9)
    ap.add_argument(
        '--arm-iso-max',
        type=float,
        default=3201,
        help='frames below this EXIF ISO get the npz and every arm (default 3201: the band below the switch '
        'plus 1600-3200 for the switch-point check)',
    )
    a = ap.parse_args()
    oj, _co, _lib = BL.protos()
    oj.CUT = a.arm_iso_max  # oj-score keeps the npz (and so score_job the arms) for frames below this ISO
    os.makedirs(a.npz_dir, exist_ok=True)
    os.makedirs(a.tmp, exist_ok=True)
    from field import pairscore

    cache = json.load(open(a.out)) if os.path.isfile(a.out) else {}

    def save():
        with open(a.out + '.new', 'w', encoding='utf-8') as f:
            json.dump(cache, f)
        os.replace(a.out + '.new', a.out)

    jobs = []  # (ck, names, paths, crop, reg)
    for spec in a.set:
        sname, path = spec.split('=', 1)
        for (key, crop), g in V.read_picks(path, sname).items():
            names = g['names']
            paths = [V.find(a.root, key, n, sname) for n in names]
            jobs.append((f'{sname}|{key}|{crop}', names, paths, crop, [list(g['reg'][n]) for n in names]))
    if a.graded:
        for gid, r in json.load(open(a.graded)).items():
            if 'error' in r or sum(r['ok']) < 2:
                continue
            ks = [k for k, ok in enumerate(r['ok']) if ok]
            paths = [r['paths'][k] for k in ks]
            jobs.append(
                (
                    f'{r["set"]}|{gid}|{r["crop"]}',
                    [os.path.basename(p) for p in paths],
                    paths,
                    r['crop'],
                    [r['reg'][k] for k in ks],
                )
            )
    for ck, names, paths, crop, reg in jobs:
        if ck in cache and cache[ck].get('v') == TAG:
            continue
        if any(p is None or not os.path.isfile(p) for p in paths):
            print('missing frames, left out:', ck, flush=True)
            continue
        try:
            iso = pairscore.frame_row(paths[0])[0].get('iso')
        except Exception:
            iso = None
        if iso is not None and float(iso) >= a.iso_max:
            continue
        t0 = time.perf_counter()
        try:
            fr = BL.score_job(ck, paths, crop, reg, a.npz_dir, a.tmp)
        except Exception as ex:
            print('failed', ck, repr(ex), flush=True)
            continue
        cache[ck] = dict(v=TAG, iso=iso, names=names, paths=[os.path.basename(p) for p in paths], frames=fr)
        print(f'scored {ck}: {len(names)} frames, {time.perf_counter() - t0:.0f} s, iso {iso}', flush=True)
        save()


if __name__ == '__main__':
    main()
