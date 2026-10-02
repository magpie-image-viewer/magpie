#!/usr/bin/env python3
"""Build a representative test selection of frames for viewer and detector tests, so that
test runs do not need the full park1 / field0925 folders (about 11,000 frames).

The selection is a folder of symlinks, one subfolder per source folder, plus a manifest CSV:

    python3 analysis-scripts/viewer/make_testsel.py [--out DIR] [--window 3] [--seed 1]

Default output: $MAGPIE_DATA/testsel
(first SSD; the raws are only linked, never copied, moved or written).

What goes in:
- rated: every frame the user rated in the viewer (focus_acc/ratings_mapped.csv, original paths),
  with a contiguous window of --window frames on each side inside its burst, so the previous-box
  and frozen geometry the detector search uses still exists around each rated frame;
- cover: whole short bursts (at most 30 frames) of unrated frames, a few per source and stratum:
  multi-point bursts, high ISO (>= 5000), bursts with a frozen AF box, and ordinary bursts.

Burst geometry comes from field.burst.analyse over the full source cache, the same grouping the
viewer uses. Inside the selection, windows cut from one burst are separated by time gaps and so
become separate bursts; tests compare runs on the selection with each other, not with full-folder
runs. The manifest (testsel_map.csv) maps each link to its original path, with the source burst,
the reason and the user's rating.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, csv, json, os, random, sys, warnings

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
import pandas as pd  # noqa: E402
from field import burst as B  # noqa: E402

SSD = PATHS.DATA
SOURCES = [
    ('park1', os.path.join(REPO, 'field', 'park1', 'cache.json')),
    ('field0925', os.path.join(REPO, 'field', 'field0925', 'cache.json')),
]
RATINGS = os.path.join(SSD, 'focus_acc', 'ratings_mapped.csv')
COVER_MAX = 30  # longest burst taken whole as cover
COVER_PER = 2  # cover bursts per source folder and stratum


def frames(cache_path):
    c = json.load(open(cache_path))
    df = pd.DataFrame([r for k, r in c.items() if k.startswith('f7:') and not r.get('error')])
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        fr = B.analyse(df)
    return fr.sort_values(['dir', 'ts', 'file']).reset_index(drop=True)


def stratum(g):
    if (g.af_mode == 'multi').mean() > 0.5:
        return 'multi'
    if g.iso.median() >= 5000:
        return 'highiso'
    if g.frozen.fillna(False).astype(bool).any():
        return 'frozen'
    return 'plain'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', default=os.path.join(SSD, 'testsel'))
    ap.add_argument('--window', type=int, default=3)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    rat = pd.read_csv(RATINGS).drop_duplicates('path', keep='last').set_index('path').rating
    picked = []  # (source, row, reason)
    for src, cp in SOURCES:
        fr = frames(cp)
        fr['rated'] = fr.path.isin(rat.index)
        keep = {}
        for b, g in fr.groupby('burst', sort=False):
            idx = list(g.index)
            for pos, i in enumerate(idx):
                if fr.at[i, 'rated']:
                    for j in idx[max(0, pos - a.window) : pos + a.window + 1]:
                        keep.setdefault(j, 'rated' if fr.at[j, 'rated'] else 'context')
        rated_bursts = set(fr.loc[list(keep), 'burst'])
        for d, gd in fr.groupby('dir'):
            cands = {}
            for b, g in gd.groupby('burst'):
                if b in rated_bursts or len(g) > COVER_MAX or len(g) < 3:
                    continue
                cands.setdefault(stratum(g), []).append(b)
            for s in sorted(cands):
                bs = sorted(cands[s])
                for b in rng.sample(bs, min(COVER_PER, len(bs))):
                    for j in gd.index[gd.burst == b]:
                        keep.setdefault(j, f'cover:{s}')
        for j in sorted(keep):
            picked.append((src, fr.loc[j], keep[j]))

    os.makedirs(a.out, exist_ok=True)
    rows = []
    for src, r, why in picked:
        sub = os.path.join(a.out, f'{src}_{r["dir"]}')
        os.makedirs(sub, exist_ok=True)
        link = os.path.join(sub, r['file'])
        if os.path.lexists(link):
            if os.path.realpath(link) != os.path.realpath(r['path']):
                sys.exit(f'{link} exists and points elsewhere')
        else:
            os.symlink(r['path'], link)
        rows.append(
            dict(
                link=link,
                path=r['path'],
                source=src,
                dir=r['dir'],
                burst=int(r['burst']),
                reason=why,
                af_mode=r['af_mode'],
                iso=r['iso'],
                rating=rat.get(r['path'], ''),
            )
        )
    mp = os.path.join(a.out, 'testsel_map.csv')
    with open(mp, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    m = pd.DataFrame(rows)
    print(f'{len(m)} frames, {m.groupby(["source", "burst"]).ngroups} source bursts -> {a.out}')
    print(m.groupby(['source', 'dir', 'reason']).size().to_string())
    print('af_mode', m.af_mode.value_counts().to_dict(), '| rated', (m.rating != '').sum())
    print(f'manifest: {mp}')


if __name__ == '__main__':
    main()
