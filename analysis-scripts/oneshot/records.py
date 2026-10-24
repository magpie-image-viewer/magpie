"""THROWAWAY research tool 2026-10-25 (one-shot refit spike; a copy of analysis-scripts/fallback/collect.py with the burst logit and mg_rank added to every record).

Rebuild the viewer's scored table of a folder from the af_field first-pass cache (cache.json of an af_field.py --out folder: the
RAW readings recomputed from the RAWs at this commit) exactly as af_field.py main does it (burst.analyse, rawgate.score_frames, no
Burst Registration: it carries no weight in the score), then dump one record per frame with the model inputs (rawgate.merged_inputs),
the burst-median stage-B u_hat (u_sb), the edge-path u_one and the level the runtime gave. The copy of the level chain in fbcommon is
checked against the runtime frame by frame (mismatches are counted and printed).

usage: python collect.py OUTDIR [OUTDIR ...]   (each writes OUTDIR/records.json; scene = the folder the frame is in)"""

import json
import math
import os
import sys
import warnings

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "fallback"))
import fbcommon as FB  # noqa: E402

import af_field  # noqa: E402
from field import burst as B  # noqa: E402
from field import merged, rawgate  # noqa: E402

EXTRA = (
    'iso',
    'raw_cut',
    'fa_hf',
    'fa_sn',
    'fa_ob',
    'fa_obn',
    'lib_hf_snr',
    'lib_tiles',
    'lib_tiles_total',
    'rb_noise_sigma',
    'rb_sn_ref',
    'box_w',
    'box_h',
    'box_size',
    'box_size_img',
    'box_kind',
    'af_boxes',
    'img_w',
    'img_h',
    'fnum',
    'fl',
    'exp_s',
    'blur_px',
    'box_mb',
    'burst',
    'raw_td',
    'raw_ew_share',
    'raw_ew_core',
    'raw_gate',
    'lum_r2post',
    'lum_z2_log10',
)


def js(v):
    """json-safe scalar"""
    if isinstance(v, (np.floating, float)):
        return float(v) if math.isfinite(v) else None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def collect(out):
    """records of the af_field folder `out` (its cache.json), a list of dicts"""
    cache = json.load(open(os.path.join(out, 'cache.json')))
    rows = [r for r in cache.values() if 'error' not in r]
    df = pd.DataFrame(rows)
    for c, v in af_field.NOBOX_COLS.items():
        if c not in df.columns:
            df[c] = v
    fr = B.analyse(df, B.GAP)
    rawgate.score_frames(fr)
    recs = fr.to_dict('records')
    res = []
    bad = 0
    for i, r in enumerate(recs):
        ex = r.get('mg_ex')
        if not isinstance(ex, dict) or ex.get('model') != 'main':
            res.append(
                dict(
                    key=f'{r["dir"]}/{r["file"]}',
                    scene=out,
                    rated=False,
                    why=str(r.get('mg_why') or r.get('tg_state') or ''),
                )
            )
            continue
        f, _raw, _why = rawgate.merged_inputs(r)
        airy, ll = float(ex['airy']), float(f.get('l_lens') or 0.0)
        ok, s_eff = FB.edge_path(f)
        u_sb = float(ex['uhat'])
        u_one = float(ex['u_one'])
        # the copy of the chain reproduces the runtime
        want = (
            merged.own_uhat(f) if not ok else (math.log2(max(merged.D_PIX, airy, s_eff)) + ll)
        )  # merged27: the fallback blur is the frame own u_hat
        L = merged.noise_term(f)
        sc, lv, e = FB.levels_of([u_one], [f], [L], [airy], [ll])
        if (
            abs(want - ex['u_abs']) > 1e-9
            or merged.LEVELS[int(lv[0])] != ex['level']
            or abs(sc[0] - ex['score']) > 1e-6
        ):
            bad += 1
        rec = dict(
            key=f'{r["dir"]}/{r["file"]}',
            scene=out,
            rated=True,
            feats={k: js(v) if not isinstance(v, str) else v for k, v in f.items()},
            L=L,
            airy=airy,
            l_lens=ll,
            u_sb=u_sb,
            u_abs=float(ex['u_abs']),
            has_edge=bool(ok),
            s_eff=s_eff,
            score=float(ex['score']),
            logit=float(ex['logit']),
            rank=float(r['mg_rank']) if r.get('mg_rank') is not None else None,
            level=ex['level'],
            capped=ex['capped'],
            motion=bool(merged.motion_smear(f)),
            extra={k: js(r.get(k)) for k in EXTRA if k in r},
        )
        res.append(rec)
    print(out, len(res), 'records;', sum(1 for x in res if x['rated']), 'rated;', bad, 'runtime mismatches')
    json.dump(res, open(os.path.join(out, 'records.json'), 'w'))
    return res


if __name__ == '__main__':
    warnings.filterwarnings('ignore')
    for o in sys.argv[1:]:
        collect(o)
