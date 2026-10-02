#!/usr/bin/env python3
# THROWAWAY spike (stack-eval): prototype code, not part of the runtime.
"""Per-frame scores of focus-stack folders, split into stacks, as one CSV for eval_stacks.py.

Input: af_field.py cache.json files (first-pass rows, each set = one folder), or the cache.json of
analyse_forced_box.py. Per set the script does what af_field.py does after the first pass (burst.analyse,
the Fusion Score through rawgate.score_frames, the rescore through cppmodel.classify_row) on the current
code, so rerunning it after a model change (for example a new merged model) rescores the stored first-pass
rows without decoding. Note: a model change that alters the first-pass features needs the cache made again.

Columns: set, stack, idx (frame number in the stack), file, time, iso, fnum, fl, box (af_boxes), mg_p, mg_model
(main / J5), raw_gate, raw_why, j5_p (the J5 fallback computed for every frame), dc_p (Detail Contrast p, the
library p, the Fusion Score's fa_p feature), fa2_p (Absolute Focus box model fa2, focus_abs.p_sharp of the legacy
tile75 and hf columns), es (burst edge steepness), es_rel, fa_sn (JPEG noise sigma).

Stack split: frames of a set in capture-time order (field 'ts'); a new stack starts where the gap to the
previous frame exceeds --gap-stack seconds (default 10), or ISO, f-number or focal length changes.

usage: score_stacks.py --set NAME=cache.json [--set ...] --out frames_scored.csv [--gap 0.3] [--gap-stack 10]
"""

import argparse, json, math, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import burst as B, cppmodel, focus_abs, merged, rawgate  # noqa: E402
import af_field  # noqa: E402


def j5_p(r):
    """P(sharp) of the J5 JPEG-only model of merged.py for a scored row (fa_p feature = the library p)"""
    feats = {k: r.get(k) for k in merged.JPEG}
    feats['fa_p'] = cppmodel.lib_band(r)[0]
    s = merged.J5['bias'] + sum(w * merged._z(feats.get(k), med, mu, sd) for k, w, med, mu, sd in merged.J5['terms'])
    return 1.0 / (1.0 + math.exp(-s))


def split_stacks(df, gap_s):
    """stack number per row of df (sorted by ts): new stack on a time gap > gap_s or an ISO / f-number / focal length change"""
    ts = df['ts'].to_numpy(float)
    new = np.zeros(len(df), bool)
    new[1:] = np.diff(ts) > gap_s
    for c in ('iso', 'fnum', 'fl'):
        v = df[c].to_numpy(float)
        new[1:] |= v[1:] != v[:-1]
    return np.cumsum(new) + 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', required=True, help='NAME=cache.json')
    ap.add_argument('--out', required=True)
    ap.add_argument('--gap', type=float, default=B.GAP, help='burst gap of burst.analyse, s (runtime default)')
    ap.add_argument('--gap-stack', type=float, default=10.0)
    a = ap.parse_args()
    out = []
    for spec in a.set:
        name, path = spec.split('=', 1)
        rows = [r for r in json.load(open(path)).values() if 'error' not in r]
        df = pd.DataFrame(rows)
        for c, v in af_field.NOBOX_COLS.items():
            if c not in df.columns:
                df[c] = v
        fr = B.analyse(df, a.gap)
        af_field.rescore_merged(fr)
        fr = fr.sort_values('ts', kind='stable').reset_index(drop=True)
        fr['stack'] = split_stacks(fr, a.gap_stack)
        recs = fr.to_dict('records')
        o = pd.DataFrame(
            dict(
                set=name,
                stack=fr['stack'],
                file=fr['file'],
                time=fr['time'],
                iso=fr['iso'],
                fnum=fr['fnum'],
                fl=fr['fl'],
                box=fr['af_boxes'],
                img_w=fr['img_w'],
                img_h=fr['img_h'],
                mg_p=fr['mg_p'],
                mg_model=fr['mg_model'],
                raw_gate=fr.get('raw_gate'),
                raw_why=fr.get('raw_why'),
                j5_p=[j5_p(r) if math.isfinite(cppmodel.lib_band(r)[0]) else math.nan for r in recs],
                dc_p=[cppmodel.lib_band(r)[0] for r in recs],
                fa2_p=[
                    focus_abs.p_sharp(r.get('fa_tile75', math.nan), r.get('fa_hf', math.nan), r.get('iso'))
                    for r in recs
                ],
                es=fr['es'],
                es_rel=fr['es_rel'],
                fa_sn=fr.get('fa_sn'),
            )
        )
        o['idx'] = o.groupby('stack').cumcount()
        out.append(o)
    res = pd.concat(out, ignore_index=True)
    res.to_csv(a.out, index=False)
    print(len(res), 'frames,', res.groupby(['set', 'stack']).ngroups, 'stacks ->', a.out)


if __name__ == '__main__':
    main()
