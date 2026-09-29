"""Perched baseline §6.9: C1, perched baseline vs the takeoff pre-t0 phase (FIELD-PARK1-PERCHED.md §1.5 C1).
Pre-t0 = stage-2 images of kind 'frame' at t0-2 and t0-1 (REF images excluded), judged sharp/soft; each burst by its
assigned stage-2 rater, calibration bursts: image value = mean of the judging raters. Stage-1 values (t0, takeoff,
af_on_bird_pre, run) from each burst's stage-1 main rater via park/phaseB/common.py (read only).
Main: pooled share difference (pre-t0 minus perched subject-box images), cluster bootstrap over bursts (groups
independent). Declared sensitivities: all perched images; runs holding both kinds, burst labels permuted within run.
Post hoc (labelled): pre-t0 frames that are also the burst's REF frame dropped; crops <= 1.15 MP only; uncapped crops
only (side < 1400); TS -2 / +2 at A/D +2 only; takeoff = yes only; stage-2 second-session ratings dropped; bursts whose
REF missed the head (§8.8 a, notes or geometry) dropped.
Usage: python3 c1.py > c1.txt
"""
import os as _os, sys as _sys
_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd
sys.path.insert(0, f'{PATHS.RAWS}/park1-work/perched/analysis')
import common as C
import importlib.util    # noqa: E402  phase-B loaders (stage1(), stage2()) under another module name
_sp = importlib.util.spec_from_file_location('phaseB_common', f'{PATHS.RAWS}/park1-work/park/phaseB/common.py')
PB = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(PB)

pd.set_option('display.width', 250)
L, kb = C.load()
b1, _ = PB.stage1()
r, asg, k2 = PB.stage2()
geo = pd.read_csv(f'{PATHS.RAWS}/park1-work/park/phaseB/crops_geometry.csv')
flags = pd.read_csv(f'{PATHS.RAWS}/park1-work/park/phaseB_keyed/posthoc_flags_keyed.csv', dtype={'id': str})
x = r[r.kind == 'frame'].merge(b1[['id', 'B', 'set', 'run', 't0', 'takeoff', 'takeoff_type', 'af_on_bird_pre', 'fd_m']],
                               on='id', how='left', validate='m:1')
assert x.B.notna().all()
x['rel'] = x.frame - x.t0
pre = x[x.rel.isin([-2, -1])].copy()
ref = geo[geo.kind == 'ref'][['B', 'frame']].rename(columns={'frame': 'ref_frame'})
fr = geo[geo.kind == 'frame'][['B', 'frame', 'jw', 'mp']]
pre = pre.merge(ref, on='B', how='left').merge(fr, on=['B', 'frame'], how='left', validate='m:1')
pre['is_ref'] = pre.frame == pre.ref_frame
pre = pre.merge(flags[['id', 'ref_miss_notes', 'ref_miss_geometry']], on='id', how='left')
pre['judged'] = pre.rating.isin(['sharp', 'soft']); pre['sharp'] = (pre.rating == 'sharp').astype(float)
pre['img'] = pre.frame.astype(str)
print(f'stage-2 bursts {x.id.nunique()}; with a pre-t0 image {pre.id.nunique()}; pre-t0 images {pre.drop_duplicates(["id", "frame"]).shape[0]}'
      f' ({len(pre)} rater rows); ratings {pre.rating.value_counts().to_dict()}')
print(f'  takeoff yes / unclear bursts: {pre.drop_duplicates("id").takeoff.value_counts().to_dict()}; af_on_bird_pre: '
      f'{pre.drop_duplicates("id").af_on_bird_pre.value_counts().to_dict()}')
print(f'  pre-t0 images that are the REF frame: {int(pre.drop_duplicates(["id", "frame"]).is_ref.sum())}; crops > 1.15 MP: '
      f'{int((pre.drop_duplicates(["id", "frame"]).mp > 1.15).sum())}; capped (side >= 1400): '
      f'{int((pre.drop_duplicates(["id", "frame"]).jw >= 1400).sum())}')


def img_s(P):
    J = P[P.judged]
    return J.groupby(['id', 'img']).agg(s=('sharp', 'mean'), B=('B', 'first'), run=('run', 'first')).reset_index()


def c1(Sp, Sq, lab, name='pre-t0'):
    """Sp = pre-t0 (or other stage-2) image table, Sq = perched image table (columns s, B, run)."""
    d = Sp.s.mean() - Sq.s.mean()
    ci = C.boot_pooled_diff(Sp, Sq)
    print(f'{lab}: {name} {Sp.s.mean():.3f} ({len(Sp)} images, {Sp.B.nunique()} bursts, {Sp.run.nunique()} runs) vs perched '
          f'{Sq.s.mean():.3f} ({len(Sq)} images, {Sq.B.nunique()} bursts): diff {d:+.3f} {C.ci(ci)}')
    return d


Sq_main = C.image_s(L[L.e1])
Sq_all = C.image_s(L[L['all']])
Sp = img_s(pre)
print('\n=== C1 main (declared) ===')
d0 = c1(Sp, Sq_main, 'pre-t0 - perched subject-box')
# burst-label permutation (unstratified, descriptive addition)
ax = pd.concat([Sp.assign(g=1), Sq_main.assign(g=0)])
# B numbers of perched and takeoff bursts never coincide (perched = takeoff 'no'); check
assert not set(Sp.B) & set(Sq_main.B)
agg = ax.groupby('B').agg(sum=('s', 'sum'), n=('s', 'size'), g=('g', 'first'), run=('run', 'first')).reset_index()


def pooled_diff(sm, n, g):
    return sm[g == 1].sum() / n[g == 1].sum() - sm[g == 0].sum() / n[g == 0].sum()


def perm_bursts(A, strata=None, nperm=C.NP, seed=81):
    sm, n, g = A['sum'].values, A.n.values.astype(float), A.g.values
    st = np.zeros(len(A), int) if strata is None else A[strata].values
    obs = pooled_diff(sm, n, g)
    rng = np.random.default_rng(seed)
    idx = [np.where(st == s)[0] for s in np.unique(st)]
    null = np.empty(nperm)
    for k in range(nperm):
        gg = g.copy()
        for ix in idx:
            gg[ix] = rng.permutation(g[ix])
        null[k] = pooled_diff(sm, n, gg)
    return obs, (np.sum(np.abs(null) >= abs(obs) - 1e-12) + 1) / (nperm + 1)


o, p = perm_bursts(agg)
print(f'  burst-label permutation (not declared, descriptive): p {p:.4f}')
pb = Sp.groupby('B').s.mean(); qb = Sq_main.groupby('B').s.mean()
print(f'  per-burst means (descriptive): pre-t0 {pb.mean():.3f} (n {len(pb)}) vs perched {qb.mean():.3f} (n {len(qb)})')

print('\n=== declared sensitivities ===')
c1(Sp, Sq_all, 'all perched images (pass A + rescues)')
both = sorted(set(Sp.run) & set(Sq_main.run))
A2 = agg[agg.run.isin(both)]
o, p = perm_bursts(A2, strata='run', seed=82)
Spr, Sqr = Sp[Sp.run.isin(both)], Sq_main[Sq_main.run.isin(both)]
c1(Spr, Sqr, f'runs holding both kinds ({len(both)} runs: {both})')
print(f'  burst labels permuted within run: pooled diff {o:+.3f}, p {p:.4f}')
# run-weighted (descriptive)
w = []
for rn in both:
    a, q = Spr[Spr.run == rn], Sqr[Sqr.run == rn]
    w.append((len(a) + len(q), a.s.mean() - q.s.mean(), rn, a.B.nunique(), q.B.nunique()))
ww = np.array([t[0] for t in w], float); dd = np.array([t[1] for t in w])
print(f'  run-weighted mean of within-run differences (weights = images): {np.sum(ww * dd) / ww.sum():+.3f}; per run: ' +
      '; '.join(f'run {t[2]} {t[1]:+.2f} ({t[3]} vs {t[4]} bursts)' for t in w))

print('\n=== post hoc (not declared) ===')
variants = {
    'drop pre-t0 frames that are the REF frame': ~pre.is_ref,
    'crops <= 1.15 MP only': pre.mp <= 1.15,
    'uncapped crops only (side < 1400)': pre.jw < 1400,
    'TS -2 / TS +2 at A/D +2 only': pre.set.isin([C.TSm, C.TSp]),
    'takeoff = yes only': pre.takeoff == 'yes',
    'stage-2 second-session ratings dropped': ~pre.second,
    'bursts whose REF missed the head dropped (§8.8 a1+a2)': ~(pre.ref_miss_notes.fillna(False).astype(bool) |
                                                              pre.ref_miss_geometry.fillna(False).astype(bool)),
    'only t0-1': pre.rel == -1, 'only t0-2': pre.rel == -2,
    'only t0-1, REF frames dropped': (pre.rel == -1) & ~pre.is_ref, 'only t0-2, REF frames dropped': (pre.rel == -2) & ~pre.is_ref,
}
print('pre-t0 images that are the REF frame, by position: ' +
      str(pre.drop_duplicates(['id', 'frame']).groupby('rel').is_ref.agg(['sum', 'size']).to_dict('index')))
for lab, m in variants.items():
    c1(img_s(pre[m]), Sq_main, lab)
Sq_ts = C.image_s(L[L.e1 & L.set.isin([C.TSm, C.TSp])])
c1(img_s(pre[pre.set.isin([C.TSm, C.TSp])]), Sq_ts, 'TS +-2 at A/D +2 on both sides')
for s in [C.TSm, C.TSp]:
    c1(img_s(pre[pre.set == s]), C.image_s(L[L.e1 & (L.set == s)]), f'within {s}')
# distance: pre-t0 bursts vs perched bursts
print('\nlens distance, median [IQR]: pre-t0 bursts ' +
      f'{pre.drop_duplicates("id").fd_m.median():.1f} [{pre.drop_duplicates("id").fd_m.quantile(.25):.1f}-'
      f'{pre.drop_duplicates("id").fd_m.quantile(.75):.1f}] m; perched E1 bursts {kb[kb.B.isin(Sq_main.B)].fd_m.median():.1f} '
      f'[{kb[kb.B.isin(Sq_main.B)].fd_m.quantile(.25):.1f}-{kb[kb.B.isin(Sq_main.B)].fd_m.quantile(.75):.1f}] m')
# distance-band stratified (post hoc)
bands = C.BANDS4
pb2 = pre.drop_duplicates('id')[['B', 'fd_m']]
Sp2 = Sp.merge(pb2, on='B'); Sq2 = Sq_main.merge(kb[['B', 'fd_m']], on='B')
Sp2['band'] = pd.cut(Sp2.fd_m, bands, right=False, labels=C.BAND4_LAB).astype(str)
Sq2['band'] = pd.cut(Sq2.fd_m, bands, right=False, labels=C.BAND4_LAB).astype(str)
num = den = 0
for bd in C.BAND4_LAB:
    a, q = Sp2[Sp2.band == bd], Sq2[Sq2.band == bd]
    print(f'  band {bd}: pre-t0 {a.s.mean():.3f} ({len(a)} img, {a.B.nunique()} bursts) perched {q.s.mean():.3f} ({len(q)} img, '
          f'{q.B.nunique()} bursts)')
    if len(a) and len(q):
        num += (len(a) + len(q)) * (a.s.mean() - q.s.mean()); den += len(a) + len(q)
print(f'  band-weighted pre-t0 - perched (post hoc): {num / den:+.3f}')

# ---------------------------------------------------------------- post hoc: stage-2 share by time from t0 (same raters)
print('\n=== post hoc: stage-2 sharp share by frame position (all 86 stage-2 bursts with frames; same S raters) ===')
x['judged'] = x.rating.isin(['sharp', 'soft']); x['sharp'] = (x.rating == 'sharp').astype(float)
x['img'] = x.frame.astype(str)
x['seg'] = pd.cut(x.rel, [-3, -1, 4, 9, 14], labels=['t0-2..t0-1', 't0..t0+4', 't0+5..t0+9', 't0+10..t0+14']).astype(str)
Sx = x[x.judged & (x.seg != 'nan')].groupby(['id', 'img']).agg(s=('sharp', 'mean'), B=('B', 'first'), run=('run', 'first'),
                                                                 seg=('seg', 'first'), set=('set', 'first')).reset_index()
for sg in ['t0-2..t0-1', 't0..t0+4', 't0+5..t0+9', 't0+10..t0+14']:
    q = Sx[Sx.seg == sg]
    num, den, _ = C.pooled_by_burst(q)
    print(f'  {sg:14s}: pooled sharp {q.s.mean():.3f} {C.ci0(C.boot_ratio(num, den))} ({len(q)} images, {q.B.nunique()} bursts)')
w = Sx[Sx.seg != 't0-2..t0-1']
print(f'  window t0..t0+14 pooled: {w.s.mean():.3f} ({len(w)} images, {w.B.nunique()} bursts); minus pre-t0: '
      f'{w.s.mean() - Sp.s.mean():+.3f} {C.ci(C.boot_pooled_diff(w, Sp, paired=True))} (bursts resampled jointly)')
for s in [C.TSm, C.TSp]:
    q = w[w.set == s]
    print(f'  window pooled, {s}: {q.s.mean():.3f} ({len(q)} images, {q.B.nunique()} bursts)')
c1(w, Sq_main, '  window t0..t0+14 (all stage-2 bursts) vs perched subject-box', name='window')
for s_ in [C.TSm, C.TSp]:
    c1(w[w.set == s_], C.image_s(L[L.e1 & (L.set == s_)]), f'  window vs perched, within {s_}', name='window')
print('  (phase-B primary, FIELD-PARK1-ANALYSIS §8.3: mean of per-takeoff shares with >= 5 judged frames, 0.662 TS-2 / '
      '0.688 TS+2)')

# within stage 2, same bursts: t0-1 vs t0-2 (post hoc)
print('\n=== post hoc: t0-1 minus t0-2 within burst (stage 2, same raters) ===')
rng = np.random.default_rng(83)
for lab, m in (('all pre-t0 images', pre.judged), ('REF frames dropped', pre.judged & ~pre.is_ref)):
    q = pre[m].groupby(['B', 'rel']).sharp.mean().unstack()
    q = q.dropna()
    d = (q[-1.0] - q[-2.0]).values
    null = np.array([np.mean(d * rng.choice([-1, 1], len(d))) for _ in range(C.NP)])
    p = (np.sum(np.abs(null) >= abs(d.mean()) - 1e-12) + 1) / (C.NP + 1)
    print(f'  {lab}: bursts with both {len(d)}, t0-1 {q[-1.0].mean():.3f} vs t0-2 {q[-2.0].mean():.3f}: {d.mean():+.3f} '
          f'{C.ci(C.boot_mean(d))}, sign-flip p {p:.4f}')
