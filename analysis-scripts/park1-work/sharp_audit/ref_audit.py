"""Stage-2 REF audit (FIELD-SHARPNESS-GT.md, task 3).

For each of the 87 stage-2 bursts: how the REF ("best pre-takeoff frame") was chosen, its ISO, arm (TS setting of the
burst), af_field es / es_rel / verdict, whether the REF crop held the head, and how raters judged it.

REF rule (park/an/stage2.py lines 120-129): candidates = frames max(0, t0-8) .. t0-1 of the 1-s-gap burst with a single
AF box; the stage-1 main rater's latest frame called sharp at source 1to1, else the candidate with max af_field es_rel.
The crop is 768 px around the stage-1 1:1 centre cs[k] (box centre, or the head predicted from a nearby head box).

Rater judgements of the REF frame:
  ref_*      stage-2 raters on the REF image itself (anchored: they were told it is the best pre-takeoff frame)
  s2f_*      stage-2 raters on the same frame shown as an ordinary 1:1 image (not labelled as REF; 49/87 bursts)
  s1_*       stage-1 main rater's own frame row (rating + source wide / 1to1), when that frame was rated
  miss_note  a stage-2 rater gave cant_judge not_in_crop / cut_off on the REF (head not in the REF crop)
  target_in_ref  the rater-marked head target of the same / nearest ordinary frame lies inside the REF crop
                 (park/phaseB/crops_geometry.csv, written by posthoc.py)
Keys are read in place via join.py outputs (ratings_long.csv carries B/dir/file, no blind IDs) and posthoc.geometry().
Output (this folder only, keyed by B / dir / file, no blind IDs): ref_audit.csv, stdout -> ref_audit.txt.
Usage: python3 ref_audit.py > ref_audit.txt
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys

os.environ.setdefault('PYTHONDONTWRITEBYTECODE', '1')
sys.dont_write_bytecode = True
import numpy as np, pandas as pd

W = f'{PATHS.RAWS}/park1-work/'
REPO = f'{PATHS.REPO}/'
OUT = W + 'sharp_audit/'
sys.path.insert(0, W + 'park/phaseB')
sys.path.insert(0, W + 'park/an')
sys.path.insert(0, REPO)
import common as PC  # noqa: E402
import posthoc as PH  # noqa: E402
from load import load  # noqa: E402

BANDS = [0, 1600, 3200, 6399, 1e6]
BL = ['<=1600', '1601-3200', '3201-6399', '>=6400']


def main():
    pd.set_option('display.width', 250)
    pd.set_option('display.max_columns', 40)
    G, _ = PH.geometry()
    R = G[G.kind == 'ref'][['id', 'B', 'frame', 'dir', 'file', 'ref_how', 'ref_box']].copy()
    b1, f1 = PC.stage1()
    R = R.merge(b1[['id', 't0', 'set']], on='id', how='left', validate='1:1')
    R['rel_t0'] = R.frame - R.t0
    R['arm'] = R.set.str.split().str[0]
    s1 = f1[['id', 'frame', 'rating', 'source']].copy()
    s1['rating'] = s1.rating.astype(str).str.lower()
    s1 = (
        s1.groupby(['id', 'frame'])
        .agg(
            s1_rating=('rating', lambda s: ';'.join(sorted(set(s)))),
            s1_source=('source', lambda s: ';'.join(sorted(set(map(str, s))))),
        )
        .reset_index()
    )
    R = R.merge(s1, on=['id', 'frame'], how='left', validate='1:1')
    fr = pd.read_csv(REPO + 'field/park1/frames.csv', low_memory=False)
    R = R.merge(
        fr[['dir', 'file', 'iso', 'es', 'es_rel', 'verdict', 'floor', 'box_kind', 'fl']],
        on=['dir', 'file'],
        how='left',
        validate='1:1',
    )
    R['iso_band'] = pd.cut(R.iso, BANDS, labels=BL)
    # candidate window (same code path as stage2.py): rank of the REF by es / es_rel
    f = load()
    rk = []
    for r in R.itertuples():
        g = f[f.B == r.B].sort_values('j').reset_index(drop=True)
        lo = max(0, int(r.t0) - 8)
        c = g[(g.j >= lo) & (g.j < r.t0) & (g.af_mode == 'single') & (g.af_boxes != '0,0,0,0')]
        assert g.file.iloc[int(r.frame)] == r.file
        e = c.es_rel.to_numpy(float)
        es = c.es.to_numpy(float)
        me = c.j.to_numpy() == r.frame
        rk.append(
            dict(
                B=r.B,
                n_cand=len(c),
                cand_iso_min=c.iso.min(),
                cand_iso_max=c.iso.max(),
                es_rel_rank=int((e[~me] > e[me][0]).sum()) + 1 if np.isfinite(e[me][0]) else np.nan,
                es_rank=int((es[~me] > es[me][0]).sum()) + 1 if np.isfinite(es[me][0]) else np.nan,
                cand_files=';'.join(c.file),
            )
        )
    R = R.merge(pd.DataFrame(rk), on='B', validate='1:1')
    L = pd.read_csv(OUT + 'ratings_long.csv', low_memory=False)
    L2 = L[L.src.isin(['S2r', 'S2f'])]

    def tally(sub, tag):
        a = (
            sub.groupby(['B', 'file'])
            .agg(
                **{
                    f'{tag}_n': ('rating', 'size'),
                    f'{tag}_sharp': ('sharp', 'sum'),
                    f'{tag}_judged': ('judged', 'sum'),
                    f'{tag}_cj': ('rating', lambda s: int((s == 'cant_judge').sum())),
                }
            )
            .reset_index()
        )
        return a

    ref = tally(L2[L2.src == 'S2r'], 'ref')
    mn = (
        L2[L2.src == 'S2r']
        .groupby(['B', 'file'])
        .reason.apply(lambda s: int(s.isin(['not_in_crop', 'cut_off']).any()))
        .rename('miss_note')
        .reset_index()
    )
    s2f = tally(L2[L2.src == 'S2f'], 's2f')
    s2f_i = tally(L2[(L2.src == 'S2f') & (L2.instr == 0)], 's2f_noinstr')
    R = (
        R.merge(ref, on=['B', 'file'], how='left')
        .merge(mn, on=['B', 'file'], how='left')
        .merge(s2f, on=['B', 'file'], how='left')
        .merge(s2f_i, on=['B', 'file'], how='left')
    )
    cg = pd.read_csv(W + 'park/phaseB/crops_geometry.csv')
    cg = cg[cg.kind == 'ref'][['B', 'frame', 'target_in_ref', 'dist']]
    R = R.merge(cg, on=['B', 'frame'], how='left', validate='1:1')
    # other stage-2 ordinary frames in the candidate window rated sharp (main-quality, not anchored)
    alt = []
    for r in R.itertuples():
        cf = set(r.cand_files.split(';')) - {r.file}
        x = L2[(L2.src == 'S2f') & (L2.B == r.B) & L2.file.isin(cf) & (L2.judged == 1)]
        alt.append(dict(B=r.B, alt_rated=x.file.nunique(), alt_sharp=int(x.groupby('file').sharp.mean().gt(0.5).sum())))
    R = R.merge(pd.DataFrame(alt), on='B', validate='1:1')
    # verdicts
    R['ref_share'] = R.ref_sharp / R.ref_judged
    R['ref_call'] = np.select(
        [R.ref_judged.fillna(0) == 0, R.ref_share > 0.5, R.ref_share < 0.5], ['cant_judge', 'sharp', 'soft'], 'tie'
    )
    R['s2f_share'] = R.s2f_sharp / R.s2f_judged
    R['s2f_call'] = np.select(
        [R.s2f_n.isna(), R.s2f_judged.fillna(0) == 0, R.s2f_share > 0.5, R.s2f_share < 0.5],
        ['not_shown', 'cant_judge', 'sharp', 'soft'],
        'tie',
    )
    R['head_in_ref'] = np.where(
        (R.miss_note == 1) | (R.target_in_ref == 0), 'miss', np.where(R.target_in_ref == 1, 'yes', 'unknown')
    )
    keep = [
        'B',
        'dir',
        'file',
        'frame',
        't0',
        'rel_t0',
        'set',
        'arm',
        'ref_how',
        'ref_box',
        'iso',
        'iso_band',
        'fl',
        'es',
        'es_rel',
        'verdict',
        'floor',
        'n_cand',
        'cand_iso_min',
        'cand_iso_max',
        'es_rank',
        'es_rel_rank',
        's1_rating',
        's1_source',
        'ref_n',
        'ref_sharp',
        'ref_judged',
        'ref_cj',
        'ref_call',
        'miss_note',
        'target_in_ref',
        'dist',
        'head_in_ref',
        's2f_n',
        's2f_sharp',
        's2f_judged',
        's2f_call',
        's2f_noinstr_judged',
        's2f_noinstr_sharp',
        'alt_rated',
        'alt_sharp',
    ]
    R = R.sort_values('B')[keep]
    R.to_csv(OUT + 'ref_audit.csv', index=False)

    print(
        f'REF audit: {len(R)} bursts; REF source {R.ref_how.value_counts().to_dict()}; arm {R.arm.value_counts().to_dict()}'
    )
    print('REF rel_t0 (frames before t0):', R.rel_t0.describe()[['min', '50%', 'max']].to_dict())
    print('\n## A. REF source x arm x ISO band (bursts)')
    print(pd.crosstab([R.ref_how, R.arm], R.iso_band, margins=True).to_string())
    print('\n## B. REF source x ISO band: af_field values of the REF frame (median)')
    print(
        R.groupby(['ref_how', 'iso_band'], observed=True)
        .agg(
            n=('B', 'size'),
            iso=('iso', 'median'),
            es=('es', 'median'),
            es_rel=('es_rel', 'median'),
            verdict_sharp=('verdict', lambda s: (s == 'sharp').mean()),
            n_cand=('n_cand', 'median'),
        )
        .round(3)
        .to_string()
    )
    print('\n## C. Rater calls on the REF image (anchored REF view), by source x ISO band')
    print(pd.crosstab([R.ref_how, R.iso_band], R.ref_call, margins=True).to_string())
    print('\n   ... by source x arm')
    print(pd.crosstab([R.ref_how, R.arm], R.ref_call, margins=True).to_string())
    print('\n## D. Head in the REF crop (miss = rater note not_in_crop/cut_off or marked target outside the crop)')
    print(pd.crosstab([R.ref_how, R.ref_box], R.head_in_ref, margins=True).to_string())
    print('\n   ... by source x ISO band')
    print(pd.crosstab([R.ref_how, R.iso_band], R.head_in_ref, margins=True).to_string())
    print('\n## E. Same REF frame shown as an ordinary stage-2 image (unanchored), by source')
    print(pd.crosstab([R.ref_how], R.s2f_call, margins=True).to_string())
    print(pd.crosstab([R.ref_how, R.iso_band], R.s2f_call, margins=True).to_string())
    print('\n## F. Stage-1 main rater on the REF frame')
    print(
        pd.crosstab(
            R.ref_how, R.s1_rating.fillna('not rated') + ' / ' + R.s1_source.fillna('-'), margins=True
        ).to_string()
    )
    e = R[R.ref_how == 'max es_rel']
    print('\n## G. es_rel-chosen REFs (n %d): REF "sharp" by an unanchored or anchored call' % len(e))
    ok = (e.ref_call == 'sharp') | (e.s2f_call == 'sharp')
    bad = (e.ref_call == 'soft') | (e.s2f_call == 'soft')
    print(
        f'  any sharp call {int(ok.sum())}, any soft call {int(bad.sum())}, no judged call (cant_judge only) '
        f'{int(((e.ref_call == "cant_judge") & e.s2f_call.isin(["not_shown", "cant_judge"])).sum())}'
    )
    print(
        f'  head missed by the REF crop: {int((e.head_in_ref == "miss").sum())}; REF chosen with es_rank 1 in window: '
        f'{int((e.es_rank == 1).sum())}; candidates median {e.n_cand.median():.0f}'
    )
    print(
        f'  other candidate frames of the window rated sharp in stage 2 (ordinary images): bursts with >= 1: '
        f'{int((e.alt_sharp > 0).sum())} / {len(e)}'
    )
    print(
        '\n## H. Arm balance of the anchoring problem (REF not verified sharp: es_rel source AND (miss or no sharp call))'
    )
    nv = (R.ref_how == 'max es_rel') & (
        (R.head_in_ref == 'miss') | ~((R.ref_call == 'sharp') | (R.s2f_call == 'sharp'))
    )
    R['ref_unverified'] = nv.astype(int)
    print(pd.crosstab(R.arm, R.ref_unverified, margins=True).to_string())
    print(pd.crosstab(R.iso_band, R.ref_unverified, margins=True).to_string())
    R.to_csv(OUT + 'ref_audit.csv', index=False)


if __name__ == '__main__':
    main()
