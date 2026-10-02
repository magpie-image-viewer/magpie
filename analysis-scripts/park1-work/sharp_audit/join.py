"""Join the blind park1 head-sharpness ratings to frames (FIELD-SHARPNESS-GT.md, task 1).

Reads the keys IN PLACE (never copies them): $MAGPIE_RAWS/park1-blindkey/{blind_key_frames,stage2_key}.csv,
park1-blindkey/perched/{key_images,key_passB}.csv, the frozen rating copies in park1-blindkey/*_final/, the validator's
perched re-rating (park1-work/val-perched/rerate/{my_ratings,map}.csv), stage-1 main-rater frame rows (park_blind/, read
only, via park/phaseB/common.py) and the stage-2 crop geometry recomputed by park/phaseB/posthoc.py geometry() (read only;
same code path as stage2.py). af_field values come from the repo's field/park1/frames.csv.

Writes (this folder only; NO blind IDs in any output, frames keyed by dir/file and burst B):
  ratings_long.csv   one row per (rating source x rater x image): src, rater, instr, B, dir, file, rating, reason,
                     head_at_box, ref flags, crop rect, stage-2 phase
  frames_rated.csv   one row per rated frame: labels (main / all), af_field values, ISO, optics, arm
  join.txt           join counts and checks (stdout)

Rating sources (src):
  S2f   stage-2 ordinary 1:1 crop (S1-S4), placed at the stage-1 marked head cells
  S2r   stage-2 REF image (the rater was told it is the best pre-takeoff frame: anchored, never in the main label)
  PA    perched pass A (Q1-Q4), 1024 px crop at the AF box
  PBc   perched pass B control (same frame as a pass-A image, crop offset <= 0.3 side)
  PBr   perched pass B rescue (crop moved off the AF box toward the head)
  V     perched validator's blind re-rating (38 images; strata S, N = pass A, P = pass-B rescues)
instr = 1: the rater computed a gradient / Laplacian sharpness measure on these images (session transcripts,
rater_tools2.py and FIELD-PARK1-PERCHED-VALIDATION.md 1.3): all Q3 rows (sh.py on 22/36 pass-A bursts and 6 pass-B
bursts; all of Q3 is excluded to be conservative), S4 orders 11, 12, 13, 14, 15, 18, 20, S2 order 26 (second session).
head_at_box = 1: the rated crop's head lies at the AF box that af_field measured:
  PA / PBc / V-S with a subject box (head/body) -> 1 (crop centred on the box; a judged head is at the box);
  PBr / V-P -> 0 (the head was away from the box); none frames -> 0 (no box, es undefined);
  S2f -> 1 if the stage-1 main rater said box_on_bird = yes for that frame AND the marked head target (centre of
         the marked cells / 1:1 panel) lies inside the AF box grown by sharp.region's ring margin
         (min(0.5 x larger side, 400) px);
  S2r -> 1 if the REF frame has a subject box (the REF crop is centred on the box / predicted head).
Frame label (per set): share = sharp / (sharp + soft) over the set's ratings; label sharp if share > 0.5, soft if < 0.5,
tie if = 0.5 (ties are dropped from binary tests). Main set: src in {S2f, PA, PBc, V}, instr = 0, head_at_box = 1.
All set: src != S2r, any instr, any head_at_box.
Usage: python3 join.py > join.txt
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys

os.environ.setdefault('PYTHONDONTWRITEBYTECODE', '1')
sys.dont_write_bytecode = True
import numpy as np, pandas as pd

W = f'{PATHS.RAWS}/park1-work/'
BK = f'{PATHS.RAWS}/park1-blindkey/'
REPO = f'{PATHS.REPO}/'
OUT = W + 'sharp_audit/'
sys.path.insert(0, W + 'park/phaseB')
sys.path.insert(0, W + 'park/an')
sys.path.insert(0, REPO)
import common as PC  # noqa: E402  phase-B loaders (read only)
import posthoc as PH  # noqa: E402  geometry() only; main() is never called

INSTR_S = {('S4', o) for o in (11, 12, 13, 14, 15, 18, 20)} | {('S2', 26)}
FCOLS = [
    'dir',
    'file',
    'iso',
    'fnum',
    'fl',
    'exp_s',
    'RFLensType',
    'LensModel',
    'PictureStyle',
    'Sharpness',
    'HighISONoiseReduction',
    'af_mode',
    'af_boxes',
    'mbox',
    'box_kind',
    'box_size',
    'burst',
    'floor',
    'es',
    'es_ref',
    'ref_scope',
    'es_rel',
    'verdict',
    'box_es25',
    'box_es40',
    'box_es60',
    'box_lapn',
    'box_std',
    'box_mean',
    'mb_ex',
    'fd_img',
    'fd_mm',
    'dof_mm',
    'AFTrackingSensitivity',
    'AFAccelDecelTracking',
]


def box4(s):
    try:
        v = [float(x) for x in str(s).split(',')]
        return v if len(v) == 4 and v[2] > v[0] else None
    except ValueError:
        return None


def main():
    pd.set_option('display.width', 220)
    fr = pd.read_csv(REPO + 'field/park1/frames.csv', low_memory=False)[FCOLS]
    assert not fr.duplicated(['dir', 'file']).any()
    print('frames.csv rows', len(fr), '| file names unique across dirs:', not fr.file.duplicated().any())

    # ---------------- stage 2 ----------------
    kf = pd.read_csv(BK + 'blind_key_frames.csv', dtype={'id': str})
    k2 = pd.read_csv(BK + 'stage2_key.csv', dtype={'id': str})
    s2 = pd.concat(
        [pd.read_csv(BK + f'stage2_ratings_final/stage2_ratings_S{s}.csv', dtype={'id': str}) for s in range(1, 5)],
        ignore_index=True,
    )
    n0 = len(s2)
    s2 = s2.merge(kf[['id', 'frame', 'B', 'dir', 'file']], on=['id', 'frame'], how='left', validate='m:1')
    assert s2.file.notna().all(), 'stage-2 rows without a keyed frame'
    b1, f1 = PC.stage1()
    s2 = s2.merge(b1[['id', 't0']], on='id', how='left', validate='m:1')
    f1m = f1[['id', 'frame', 'box_on_bird', 'head_zone', 'source']].rename(columns={'box_on_bird': 's1_box_on_bird'})
    s2 = s2.merge(f1m, on=['id', 'frame'], how='left', validate='m:1')
    G, _sel = PH.geometry()
    g = G[['id', 'frame', 'kind', 'x0', 'y0', 'x1', 'y1', 'tx', 'ty']].copy()
    s2 = s2.merge(g, on=['id', 'frame', 'kind'], how='left', validate='m:1')
    assert s2.x0.notna().all(), 'stage-2 rows without geometry'
    s2 = s2.merge(fr[['dir', 'file', 'af_mode', 'af_boxes']], on=['dir', 'file'], how='left', validate='m:1')
    hb = []
    for r in s2.itertuples():
        b = box4(r.af_boxes) if r.af_mode == 'single' else None
        if b is None:
            hb.append(0)
            continue
        if r.kind == 'ref':
            hb.append(1)
            continue
        m = min(0.5 * max(b[2] - b[0], b[3] - b[1]), 400)
        inside = (b[0] - m <= r.tx <= b[2] + m) and (b[1] - m <= r.ty <= b[3] + m)
        hb.append(int(inside and str(r.s1_box_on_bird).lower() == 'yes'))
    s2['head_at_box'] = hb
    s2['src'] = np.where(s2.kind == 'ref', 'S2r', 'S2f')
    s2['instr'] = [int((a, o) in INSTR_S) for a, o in zip(s2.rater, s2.order)]
    s2['rel_t0'] = s2.frame - s2.t0
    s2['phase'] = np.where(s2.rel_t0 < 0, 'pre', 'post')
    s2 = s2.merge(k2[['id', 'set', 'calibration']], on='id', how='left', validate='m:1')
    print(
        f'\nstage 2: {n0} rating rows (S1-S4 frozen copies) -> {s2.file.notna().sum()} keyed; '
        f'{s2.groupby(["dir", "file"]).ngroups} distinct frames, {s2.B.nunique()} bursts'
    )
    print(' by src:', s2.src.value_counts().to_dict(), '| instr rows:', int(s2.instr.sum()))
    print(
        ' S2f head_at_box:',
        s2[s2.src == 'S2f'].head_at_box.value_counts().to_dict(),
        '| stage-1 box_on_bird for S2f rows:',
        s2[s2.src == 'S2f'].s1_box_on_bird.fillna('missing').value_counts().to_dict(),
    )

    # ---------------- perched ----------------
    ki = pd.read_csv(BK + 'perched/key_images.csv', dtype={'id': str})
    kb = pd.read_csv(BK + 'perched/key_bursts.csv', dtype={'id': str})
    pa = pd.concat(
        [pd.read_csv(BK + f'perched_passA_final/perched_ratings_Q{q}.csv', dtype={'id': str}) for q in range(1, 5)],
        ignore_index=True,
    )
    na = len(pa)
    pa['image'] = pa.image.astype(int)
    pa = pa.merge(
        ki[['id', 'image', 'B', 'frame', 'dir', 'file', 'box_state', 'x0', 'y0', 'x1', 'y1']],
        on=['id', 'image'],
        how='left',
        validate='m:1',
    )
    assert pa.file.notna().all()
    pa['src'] = 'PA'
    pa['head_at_box'] = pa.box_state.isin(['head', 'body']).astype(int)
    kp = pd.read_csv(BK + 'perched/key_passB.csv', dtype={'id': str})
    pb = pd.concat(
        [pd.read_csv(BK + f'perched_passB_final/passB_ratings_Q{q}.csv', dtype={'id': str}) for q in range(1, 5)],
        ignore_index=True,
    )
    nb = len(pb)
    pb = pb.merge(
        kp[['id', 'image', 'kind', 'frame', 'dir', 'file', 'box_state', 'x0', 'y0', 'x1', 'y1']],
        on=['id', 'image'],
        how='left',
        validate='m:1',
    )
    assert pb.file.notna().all()
    pb = pb.merge(kb[['id', 'B']], on='id', how='left', validate='m:1')
    pb['src'] = np.where(pb.kind == 'rescue', 'PBr', 'PBc')
    pb['head_at_box'] = ((pb.kind == 'control') & pb.box_state.isin(['head', 'body'])).astype(int)
    vm = pd.read_csv(W + 'val-perched/rerate/map.csv', dtype={'id': str, 'image': str})
    vr = pd.read_csv(W + 'val-perched/rerate/my_ratings.csv')
    v = vr.merge(vm, on='r', validate='1:1')
    va = v[v.stratum != 'P'].copy()
    va['image'] = va.image.astype(int)
    va = va.merge(
        ki[['id', 'image', 'B', 'frame', 'dir', 'file', 'box_state', 'x0', 'y0', 'x1', 'y1']],
        on=['id', 'image'],
        how='left',
        validate='1:1',
    )
    vb = v[v.stratum == 'P'].copy()
    vb = vb.merge(
        kp[['id', 'image', 'frame', 'dir', 'file', 'box_state', 'x0', 'y0', 'x1', 'y1']],
        on=['id', 'image'],
        how='left',
        validate='1:1',
    ).merge(kb[['id', 'B']], on='id', how='left')
    v = pd.concat([va, vb], ignore_index=True)
    assert v.file.notna().all()
    v['src'] = 'V'
    v['rater'] = 'V'
    v['head_at_box'] = ((v.stratum != 'P') & v.box_state.isin(['head', 'body'])).astype(int)
    p = pd.concat([pa, pb, v], ignore_index=True)
    p['instr'] = (p.rater == 'Q3').astype(int)
    p = p.merge(kb[['id', 'set']], on='id', how='left', validate='m:1')
    p['phase'] = 'perched'
    print(
        f'\nperched: pass A {na} rows, pass B {nb} rows, validator {len(v)} rows -> '
        f'{p.groupby(["dir", "file"]).ngroups} distinct frames, {p.B.nunique()} bursts'
    )
    print(' by src:', p.src.value_counts().to_dict(), '| instr (Q3) rows:', int(p.instr.sum()))

    # ---------------- long table ----------------
    keep = [
        'src',
        'rater',
        'instr',
        'B',
        'dir',
        'file',
        'set',
        'phase',
        'rating',
        'reason',
        'head_at_box',
        'x0',
        'y0',
        'x1',
        'y1',
    ]
    s2['box_state'] = ''
    L = pd.concat([s2[keep + ['rel_t0', 's1_box_on_bird', 'calibration']], p[keep + ['box_state']]], ignore_index=True)
    L['rating'] = L.rating.astype(str).str.strip().str.lower()
    assert L.rating.isin(['sharp', 'soft', 'cant_judge']).all(), L.rating.value_counts()
    L['judged'] = L.rating.isin(['sharp', 'soft']).astype(int)
    L['sharp'] = (L.rating == 'sharp').astype(int)
    assert B_consistent(L)
    L.to_csv(OUT + 'ratings_long.csv', index=False)
    print(
        f'\nratings_long.csv: {len(L)} rows, judged {int(L.judged.sum())}, '
        f'distinct frames {L.groupby(["dir", "file"]).ngroups}, bursts {L.B.nunique()}'
    )
    print(pd.crosstab(L.src, L.rating, margins=True).to_string())

    # ---------------- frame table ----------------
    def agg(sub, tag):
        a = (
            sub[sub.judged == 1]
            .groupby(['dir', 'file'])
            .agg(**{f'n_{tag}': ('judged', 'sum'), f'k_{tag}': ('sharp', 'sum')})
        )
        a[f'share_{tag}'] = a[f'k_{tag}'] / a[f'n_{tag}']
        a[f'label_{tag}'] = np.select([a[f'share_{tag}'] > 0.5, a[f'share_{tag}'] < 0.5], ['sharp', 'soft'], 'tie')
        return a

    main_m = L.src.isin(['S2f', 'PA', 'PBc', 'V']) & (L.instr == 0) & (L.head_at_box == 1)
    all_m = L.src != 'S2r'
    A1 = agg(L[main_m], 'main')
    A2 = agg(L[all_m], 'all')
    A3 = agg(L[L.src.isin(['S2f', 'PA', 'PBc', 'V']) & (L.head_at_box == 1)], 'withinstr')
    A4 = agg(L[L.src == 'S2r'], 'ref')
    base = L.groupby(['dir', 'file']).agg(
        B=('B', 'first'),
        set=('set', 'first'),
        phase=('phase', 'first'),
        rel_t0=('rel_t0', 'min'),
        srcs=('src', lambda s: ';'.join(sorted(set(s)))),
        raters=('rater', lambda s: ';'.join(sorted(set(s)))),
    )
    F = base.join([A1, A2, A3, A4], how='left').reset_index()
    F = F.merge(fr, on=['dir', 'file'], how='left', validate='1:1')
    F['iso_band'] = pd.cut(F.iso, [0, 1600, 3200, 6399, 1e6], labels=['<=1600', '1601-3200', '3201-6399', '>=6400'])
    F['ext'] = np.where(
        F.RFLensType.astype(str).str.contains('1.4') | F.LensModel.astype(str).str.contains('1.4x'), '1.4x', 'bare'
    )
    F.to_csv(OUT + 'frames_rated.csv', index=False)
    print(f'\nframes_rated.csv: {len(F)} frames')
    for tag in ('main', 'all', 'withinstr'):
        x = F[F[f'n_{tag}'].notna()]
        xe = x[np.isfinite(x.es)]
        print(
            f' set {tag}: judged frames {len(x)} (bursts {x.B.nunique()}), with finite es {len(xe)} (bursts {xe.B.nunique()}); '
            f'labels {xe[f"label_{tag}"].value_counts().to_dict()}; phase {xe.phase.value_counts().to_dict()}'
        )
    x = F[F.n_main.notna() & np.isfinite(F.es)]
    print('\nmain set by ISO band (frames / bursts / sharp share of labelled):')
    for bnd, q in x.groupby('iso_band', observed=True):
        lab = q[q.label_main != 'tie']
        print(f'  {bnd:>10}: {len(q)} / {q.B.nunique()} / {(lab.label_main == "sharp").mean():.3f}')
    print(' floors used (main):', x.floor.value_counts().to_dict(), '| verdicts:', x.verdict.value_counts().to_dict())
    print(' ref_scope:', x.ref_scope.value_counts().to_dict())


def B_consistent(L):
    """each (dir, file) belongs to one burst B in every source"""
    n = L.groupby(['dir', 'file']).B.nunique()
    bad = n[n > 1]
    if len(bad):
        print('B conflict for', len(bad), 'frames')
    return len(bad) == 0


if __name__ == '__main__':
    main()
