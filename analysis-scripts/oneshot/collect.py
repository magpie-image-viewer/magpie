#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot refit spike) -- score the judged pair crops of a set and keep the feature dicts.

Same scoring as analysis-scripts/pairval/validate.py score_all (field/pairscore.score_burst on the registered pair crop, the
runtime's own functions), but the per-frame merged inputs (`feats`) are kept next to the scores, so the arms of arms.py are
pure functions of the stored inputs, all evaluated identically. Recomputed from the RAWs at the commit under test; a cache
entry is reused only when pairscore.version() matches.

usage: collect.py --set H=picks.csv [--set C=...] --root SET=DIR ... --out DIR [--sample N]
  --out: scratch folder (collect.json: {set|key|crop: dict(v, iso, dt, dtf, names, frames, feats)})
Never reads the live ratings file: the picks.csv named are copies or the owner's state folders read only."""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pairval'))
import validate  # noqa: E402


def collect(sets, roots, cache_path):
    """score every burst of every set, keep frames and feats -> cache dict (also written to cache_path)"""
    from field import fastframe, pairscore

    cache = {}
    if os.path.isfile(cache_path):
        with open(cache_path, encoding='utf-8') as f:
            cache = json.load(f)
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            if ck in cache and cache[ck].get('v') == pairscore.version():
                continue
            names = g['names']
            paths = [validate.find(roots, key, n, sname) for n in names]
            if any(p is None for p in paths):
                print('MISSING frames, burst left out:', ck, [n for n, p in zip(names, paths) if p is None][:3])
                continue
            reg = [g['reg'][n] for n in names]
            res = pairscore.score_burst(paths, crop, reg, [True] * len(names))
            iso = dtf = None
            try:
                iso = pairscore.frame_row(paths[0])[0].get('iso')
                dtf = str(fastframe._meta(paths[0], names[0], False)[0].get('SubSecDateTimeOriginal') or '') or None
            except Exception:
                pass
            cache[ck] = dict(
                v=pairscore.version(),
                iso=iso,
                dt=dtf[:10] if dtf else None,
                dtf=dtf,
                names=names,
                frames=res['frames'],
                feats=res['feats'],
                ms=res['ms'],
            )
            print(f'scored {ck}: {len(names)} frames, {res["ms"]} ms, iso {iso}', flush=True)
            with open(cache_path + '.new', 'w', encoding='utf-8') as f:
                json.dump(cache, f)
            os.replace(cache_path + '.new', cache_path)
    return cache


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--set', action='append', required=True, help='NAME=picks.csv')
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--sample', type=int, default=1, help='keep every Nth burst of each set')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sets = {}
    for s in a.set:
        name, path = s.split('=', 1)
        sets[name] = validate.read_picks(path, name)
        if a.sample > 1:
            sets[name] = dict(list(sets[name].items())[:: a.sample])
        print(f'{name}: {len(sets[name])} bursts')
    collect(sets, a.root, os.path.join(a.out, 'collect.json'))


if __name__ == '__main__':
    main()
