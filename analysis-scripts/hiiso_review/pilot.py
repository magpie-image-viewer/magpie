"""Pilot analysis for the 2026-11-11 high-ISO review (magpie). Reads dump.json (recomputed from the RAWs at main, dump.py) and the
owner's pair picks (human). RANK TEST ONLY (in-burst order); no level test, no fit: every candidate is a parameter-free statistic of
the frame's own stored 40-bin G1 x G2 cross spectrum, written down before the first run:
  tail   : tail-pooled cutoff = centre of the highest bin j with z_tail(j) = sum_{i>=j} S_i / sqrt(sum_{i>=j} V_i) >= 3 (0 when none)
  ratio  : log2(P_mid / P_coarse), P = sum S over [0.03, 0.08) and (< 0.03) c/px; P_mid floored at 1 sd; needs coarse z >= 3
  ratio2 : the same with P_mid over [0.03, 0.25]
  lad    : sum over 5 octave bands (0.0125-0.025-0.05-0.1-0.2-0.25 c/px) of ln max(z_band, 1)   (an SNR ladder, not exposure-free)
Kill rule (pre-set): a candidate is dropped when it is below the shipped S on H (all stops pooled, paired burst-bootstrap CI below 0)
or loses more than 2 points on C or P. Columns from the level: u (shipped), u2 (posterior without the edge-width bound), u1."""

import json, os, sys, math
import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the checkout this script lives in
HS = os.path.join(REPO, '.claude', 'skills', 'magpie-harness', 'scripts')
sys.path.insert(0, HS)
import _mh

_mh.load_env()
_mh.use_tree(REPO)
import validate as V
import mh_truth as T

here = sys.argv[1]  # the folder holding dump.json (dump.py's OUT_DIR)
D = json.load(open(os.path.join(here, 'dump.json')))
d = _mh.data_dir()
sets = {p.split('=')[0]: V.read_picks(os.path.join(d, p.split('=')[1]), p.split('=')[0]) for p in T.PICKS}
BINS, FMAX = 40, 0.25
fc = (np.arange(BINS) + 0.5) * FMAX / BINS


def cand(f):
    out = {}
    if 'cx_S' not in f:
        return out
    S, Vv = np.asarray(f['cx_S'], float), np.maximum(np.asarray(f['cx_V'], float), 1e-30)
    ts, tv = np.cumsum(S[::-1])[::-1], np.cumsum(Vv[::-1])[::-1]
    zt = ts / np.sqrt(tv)
    ok = np.nonzero(zt[2:] >= 3)[0]
    out['tail'] = float(fc[2 + ok.max()]) if len(ok) else 0.0
    co, mi, fi = fc < 0.03, (fc >= 0.03) & (fc < 0.08), fc >= 0.03
    zc = S[co].sum() / math.sqrt(Vv[co].sum())
    if zc >= 3:
        out['ratio'] = math.log2(max(S[mi].sum(), math.sqrt(Vv[mi].sum())) / S[co].sum())
        out['ratio2'] = math.log2(max(S[fi].sum(), math.sqrt(Vv[fi].sum())) / S[co].sum())
    e = [0.0125, 0.025, 0.05, 0.1, 0.2, 0.2501]
    out['lad'] = float(
        sum(
            math.log(max(S[(fc >= a) & (fc < b)].sum() / math.sqrt(Vv[(fc >= a) & (fc < b)].sum()), 1.0))
            for a, b in zip(e[:-1], e[1:])
        )
    )
    return out


recs = []
par = [0, 0]
for sname, groups in sets.items():
    for (key, crop), g in groups.items():
        e = D.get(f'{sname}|{key}|{crop}')
        if not e:
            continue
        fr = {f['name']: f for f in e['frames']}
        for f in e['frames']:
            if '_c' not in f:
                f['_c'] = cand(f)
                for k in ('v3_u', 'v3_u2', 'v3_u1', 'ew_s'):
                    f['_c']['n' + k] = -f[k] if f.get(k) is not None else None
                if f.get('s_crop') is not None and f.get('v3_S') is not None:
                    par[0] += 1
                    par[1] += abs(f['s_crop'] - f['v3_S']) > 0.05
        for a, b, pick, kind in g['rows'].values():
            if pick == 'T':
                continue
            recs.append(
                dict(set=sname, iso=e['iso'], burst=f'{sname}|{key}', pick=1 if pick == 'L' else -1, fa=fr[a], fb=fr[b])
            )
print(
    f'pairs {len(recs)}; manifest {D["_manifest"].get("rev")} {D["_manifest"].get("MODEL_V")}; S parity: {par[1]} of {par[0]} frames differ from level_of'
)


def val(f, c):
    v = f['_c'].get(c) if c in f['_c'] or c.startswith('n') or c in ('tail', 'ratio', 'ratio2', 'lad') else f.get(c)
    return None if v is None or v != v else v


def ag(r, c, miss=None):
    a, b = val(r['fa'], c), val(r['fb'], c)
    if a is None or b is None:
        return miss
    return 0.5 if a == b else float((a > b) == (r['pick'] > 0))


cols = [
    's_crop',
    'nv3_u',
    'nv3_u2',
    'nv3_u1',
    'raw_cut',
    'fa_tile75',
    'new_s',
    'tdf',
    'tdm',
    'c_zc',
    'tail',
    'ratio',
    'ratio2',
    'lad',
    'bl_rel',
]


def grp(r):
    if r['set'] == 'H':
        return ('H', str(r['iso']))
    return (r['set'], '<1600' if r['iso'] < 1600 else '1600-5000' if r['iso'] <= 5000 else '>=6400')


G = {}
for r in recs:
    G.setdefault(grp(r), []).append(r)
    G.setdefault((r['set'], 'all'), []).append(r)
    G.setdefault(('all', 'all'), []).append(r)
print(
    '\nagreement % with the owner pick; every column: a pair with a missing reading counts 0.5 (as the shipped rule counts a no-S pair); (cov) = pairs with both readings'
)
print(f"{'set':4}{'iso':>10}{'n':>6} " + ' '.join(f'{c[-9:]:>11}' for c in cols))
for k in sorted(G, key=lambda x: (x[0], x[1].zfill(9))):
    rs = G[k]
    row = []
    for c in cols:
        v = np.array([ag(r, c, miss=np.nan) for r in rs], float)
        cov = int(np.isfinite(v).sum())
        row.append(f'{np.nanmean(np.where(np.isfinite(v), v, 0.5)) * 100:5.1f}({cov:4d})')
    print(f'{k[0]:4}{k[1]:>10}{len(rs):6d} ' + ' '.join(row))


def paired(rs, c1, c0, draws=2000, seed=1):
    rng = np.random.default_rng(seed)
    b = sorted({r['burst'] for r in rs})
    bi = {x: i for i, x in enumerate(b)}
    idx = np.array([bi[r['burst']] for r in rs])
    v1 = np.array([ag(r, c1, miss=0.5) for r in rs])
    v0 = np.array([ag(r, c0, miss=0.5) for r in rs])
    per1 = np.bincount(idx, v1, len(b))
    per0 = np.bincount(idx, v0, len(b))
    n = np.bincount(idx, minlength=len(b))
    ds = []
    for _ in range(draws):
        s = rng.integers(0, len(b), len(b))
        ds.append((per1[s].sum() - per0[s].sum()) / n[s].sum() * 100)
    return (v1.mean() - v0.mean()) * 100, np.percentile(ds, 2.5), np.percentile(ds, 97.5)


print('\npaired difference against the shipped S, points [burst bootstrap 95 % CI]')
for c in ('nv3_u2', 'nv3_u1', 'raw_cut', 'tail', 'ratio', 'ratio2', 'lad', 'tdm', 'bl_rel'):
    out = []
    for k in (
        ('H', 'all'),
        ('H', '6400'),
        ('H', '12800'),
        ('H', '25600'),
        ('H', '51200'),
        ('C', 'all'),
        ('C', '>=6400'),
        ('P', 'all'),
    ):
        if k in G:
            m, lo, hi = paired(G[k], c, 's_crop')
            out.append(f'{k[0]} {k[1]}: {m:+5.1f} [{lo:+5.1f}, {hi:+5.1f}]')
    print(f'{c:8} ' + '  '.join(out))
# the edge-width bound: how often it sets u, and what happens on those pairs
Hs = [r for r in recs if r['set'] == 'H']


def binds(f):
    return f.get('v3_u') is not None and f.get('v3_u2') is not None and f['v3_u'] < f['v3_u2'] - 1e-6


fr_all = {id(f): f for r in recs for f in (r['fa'], r['fb'])}
for sname in ('H', 'C', 'P'):
    fs = {id(f): f for r in recs if r['set'] == sname for f in (r['fa'], r['fb'])}.values()
    nb = sum(1 for f in fs if binds(f))
    ns = sum(1 for f in fs if f.get('v3_u') is not None)
    st = {}
    for f in fs:
        st[f.get('v3_state')] = st.get(f.get('v3_state'), 0) + 1
    print(f'\n{sname}: frames {len(fs)}, with u {ns}, RAW Edge Width bound sets u on {nb}; states {st}')
    rs = [r for r in recs if r['set'] == sname]
    for name, sel in (
        ('a frame with the bound binding', lambda r: binds(r['fa']) or binds(r['fb'])),
        (
            'no bound binding, both rated',
            lambda r: (
                not (binds(r['fa']) or binds(r['fb']))
                and r['fa'].get('s_crop') is not None
                and r['fb'].get('s_crop') is not None
            ),
        ),
    ):
        q = [r for r in rs if sel(r)]
        if q:
            print(
                f'   {name:32} n {len(q):4d}  S {np.mean([ag(r, "s_crop", 0.5) for r in q]) * 100:5.1f}  u2 {np.mean([ag(r, "nv3_u2", 0.5) for r in q]) * 100:5.1f}  cut {np.mean([ag(r, "raw_cut", 0.5) for r in q]) * 100:5.1f}  tail {np.mean([ag(r, "tail", 0.5) for r in q]) * 100:5.1f}  ratio2 {np.mean([ag(r, "ratio2", 0.5) for r in q]) * 100:5.1f}  tdm {np.mean([ag(r, "tdm", 0.5) for r in q]) * 100:5.1f}'
            )
# exposure-free check of 'ratio2' and 'tail' across bursts of the SAME scene at different ISO is not possible without labels; print the burst medians of the top-3 frames as a look
print(
    '\nper H burst: median over the 3 frames with the highest bl_rel (the owner-endorsed reference on static stacks) of ratio2, tail, raw_cut, S'
)
for ck, e in D.items():
    if not ck.startswith('H|'):
        continue
    fs = [f for f in e['frames'] if f.get('bl_rel') is not None]
    top = sorted(fs, key=lambda f: -f['bl_rel'])[:3]
    far = sorted(fs, key=lambda f: f['bl_rel'])[:3]
    md = lambda q, c: np.median(
        [x for x in [(f['_c'].get(c) if c in ('ratio2', 'tail') else f.get(c)) for f in q] if x is not None] or [np.nan]
    )
    print(
        f"  {ck.split('/')[1][:12]} iso {e['iso']:6d}  top3: ratio2 {md(top, 'ratio2'):6.2f} tail {md(top, 'tail'):.3f} cut {md(top, 'raw_cut'):.3f} S {md(top, 's_crop'):5.1f} | far3: ratio2 {md(far, 'ratio2'):6.2f} tail {md(far, 'tail'):.3f} cut {md(far, 'raw_cut'):.3f} S {md(far, 's_crop'):5.1f}"
    )

# ---- added after the first H run (2026-11-11): summary table over all sets, and a near-focus stratum. The near-focus stratum is
# defined by a reference that is none of the candidates: both frames in the top third of their burst by bl_rel (Burst Octaves, the
# owner-endorsed reference on static stacks). Still a rank test only.
print('\n== all sets: agreement (missing = 0.5), n pairs, and flips against the shipped S ==')


def flips(rs, c):
    n = b = w = 0
    for r in rs:
        a0, a1 = ag(r, 's_crop', 0.5), ag(r, c, 0.5)
        if a0 != a1:
            n += 1
            b += a1 > a0
            w += a1 < a0
    return n, b, w


allr = recs
for c in ('s_crop', 'nv3_u', 'nv3_u2', 'nv3_u1', 'raw_cut', 'lad', 'tdm', 'ratio', 'bl_rel'):
    v = np.array([ag(r, c, 0.5) for r in allr])
    n, b, w = flips(allr, c)
    per = '  '.join(
        f"{s} {np.mean([ag(r, c, 0.5) for r in allr if r['set'] == s]) * 100:5.1f}" for s in ('H', 'C', 'P')
    )
    print(f'{c:8} {v.sum():7.1f}/{len(allr)} ({v.mean() * 100:5.2f} %)  changed pairs {n:4d} (+{b}, -{w})  {per}')
print('\n== near-focus stratum: both frames in the top third of the burst by bl_rel ==')
rank = {}
for ck, e in D.items():
    if ck.startswith('_'):
        continue
    fs = [f for f in e['frames'] if f.get('bl_rel') is not None]
    o = sorted(fs, key=lambda f: -f['bl_rel'])
    for i, f in enumerate(o):
        f['_top'] = i < max(2, len(o) // 3)
for name, sel in (
    ('H >= 6400', lambda r: r['set'] == 'H'),
    ('H 6400-25600', lambda r: r['set'] == 'H' and r['iso'] <= 25600),
    ('C+P < 6400', lambda r: r['set'] != 'H' and r['iso'] < 6400),
    ('C+P >= 6400', lambda r: r['set'] != 'H' and r['iso'] >= 6400),
):
    rs = [r for r in recs if sel(r) and r['fa'].get('_top') and r['fb'].get('_top')]
    if not rs:
        continue
    print(
        f'{name:14} n {len(rs):4d}  '
        + '  '.join(
            f"{c[-7:]} {np.mean([ag(r, c, 0.5) for r in rs]) * 100:5.1f}"
            for c in (
                's_crop',
                'nv3_u',
                'nv3_u2',
                'nv3_u1',
                'raw_cut',
                'fa_tile75',
                'new_s',
                'lad',
                'tdm',
                'ratio',
                'bl_rel',
            )
        )
    )
    ties = sum(1 for r in rs if r['fa'].get('s_crop') is not None and r['fa'].get('s_crop') == r['fb'].get('s_crop'))
    nos = sum(1 for r in rs if r['fa'].get('s_crop') is None or r['fb'].get('s_crop') is None)
    print(f'{"":14} exact S ties {ties}, pairs with a no-S frame {nos}')
