# SPDX-License-Identifier: GPL-3.0-or-later
"""Depth-stall labels per takeoff and the stall-rate test between two settings
(the batch 14 "dart stall" test), from af_bird.py's *_frames.csv (bird-sim2,
code_fmt 5).

This is the cleaned, parameterised form of analysis-scripts/val13/met.py,
opus14/lib14.py, opus14/stall14.py and opus14/primary14.py (reports
notes/AF-BATCH14-ANALYSIS.md and AF-BATCH14-VALIDATION.md). With the batch 14
arguments below it prints the same numbers as analysis-scripts/opus14/primary14.txt
(the MDE simulation at the end of that file is not included).

Stall rule (pre-registered for batch 14; "P"):
  flight stills t_ms >= 0 and bird_in == 1, camera-time order, a still is dropped
  when its t_ms does not advance; head depth interpolated over gaps; v from a
  +-2-still central difference; e = sign(v) * (z_focus - z_head) (negative =
  focus behind the bird along its travel). A takeoff stalls when its longest run
  of consecutive stills with box on (af_overlap >= 0.25, not frozen),
  focus_state == 'ok', e <= -40 mm and |v| > 50 mm/s is at least 5 stills long.
Variants: S_floor (an 'edge' still also counts when the clip direction makes its
recorded error a floor: near-end clip while receding, far-end clip while
approaching), S_upper (every box-on 'edge' still counts), S_ahead (e >= +40),
S_60 (e <= -60), S_either (|e| >= 40), S_len3 (P with a run of >= 3), S_an13
(the batch 13 analyst rule: mean error along travel at 200-400 mm/s < -15 mm or
fitted lag > 50 ms).

Block structure (bird-sim2 ?test=dart or &block=N): with --block N the page rep
sequence gives the session ('r' restarts the rep counter), the block (rep // N),
the block pair and the path repeat (pathRep; blocks 2j and 2j+1 fly the same
paths). The test then adds an exact block permutation, a session-stratified block
permutation, takeoff permutations within pathRep / block pair / time tercile, a
Mantel-Haenszel risk difference by pathRep and a sign-flip test on per-path
differences. Without --block only the takeoff-level tests are printed.

Usage
  python3 core/af_stall.py CSV [--by AFAccelDecelTracking] [--arms -2,2] [--block 5]
          [--merge 47:45] [--exclude 11] [--seed 14] [--csv OUT.csv]

  CSV        one af_bird.py *_frames.csv (one batch)
  --by       column that defines the arms (default AFAccelDecelTracking)
  --arms     the two arm values, reference first (default: the two values found)
  --block    block length of the page's A/B blocks (enables the block-level tests)
  --merge    takeoff ids to merge, FROM:TO[,FROM:TO] (one flight split by a stray still)
  --exclude  takeoff ids excluded by quality control (a sensitivity run includes them)
  --seed     random seed (14 reproduces the batch 14 report)
  --csv      write the per-takeoff labels and metrics to this file

Reproduce the batch 14 report:
  python3 core/af_stall.py cr3/batch14/bird_frames.csv --block 5 --merge 47:45 --exclude 11
Batch 13 check (the pre-fix CSV gives P -2 4/26, +2 0/18; bird_edgefix_frames.csv gives 2/26 vs 0/18):
  python3 core/af_stall.py cr3/batch13/bird_frames.csv --arms -2,2
"""

import argparse
import collections
import csv
import itertools
import sys
import warnings
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from af_stats import fisher_exact, newcombe, wilson  # noqa: E402

warnings.filterwarnings('ignore')
VARIANTS = ['P', 'S_floor', 'S_upper', 'S_len3', 'S_60', 'S_ahead', 'S_either', 'S_an13']


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return np.nan


def ct(r):
    """camera time of a row, seconds (relative use only)"""
    return datetime.strptime(r['time'][:22], '%Y:%m:%d %H:%M:%S.%f').timestamp()


def A(seq, k):
    return np.array([f(r[k]) for r in seq])


def load(path):
    out = []
    b = Path(path).parent.name
    with open(path, newline='', encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            if r['status'] != 'ok' or r['code_fmt'] != '5':
                continue
            r['_b'] = b
            out.append(r)
    return out


def takeoffs(rows):
    d = collections.defaultdict(list)
    for r in rows:
        d[(r['_b'], r['takeoff'])].append(r)
    for k in d:
        d[k].sort(key=lambda r: (r['time'], r['file']))  # camera order
    return d


def prep(s):
    """flight stills, dropping any still whose t_ms is <= the previous kept one"""
    fly = [r for r in s if int(r['t_ms']) >= 0 and r['bird_in'] == '1']
    k = []
    last = -1
    for r in fly:
        if int(r['t_ms']) > last:
            k.append(r)
            last = int(r['t_ms'])
    return k, A(k, 't_ms') / 1000


def vel(t, z, h=2):
    n = len(z)
    v = np.full(n, np.nan)
    for i in range(n):
        a = max(0, i - h)
        b = min(n - 1, i + h)
        if t[b] > t[a]:
            v[i] = (z[b] - z[a]) / (t[b] - t[a])
    return v


def lagfit(t, zr, zf, m):
    best = None
    for tau in np.arange(-0.06, 0.1505, 0.002):
        x = np.interp(t[m] - tau, t, zr)
        X = np.c_[x, np.ones_like(x)]
        c, *_ = np.linalg.lstsq(X, zf[m], rcond=None)
        s = np.mean((X @ c - zf[m]) ** 2)
        if best is None or s < best[2]:
            best = (tau * 1000, c[0], s)
    return best


def metrics(s, by):
    """validator per-takeoff metrics (strip 'ok' stills only)"""
    r0 = s[0]
    fly, t = prep(s)
    x = dict(
        b=r0['_b'],
        tk=r0['takeoff'],
        arm=int(r0[by]),
        sc=int(r0['scen']),
        fnum=float(r0['fnum']),
        case=r0['ServoAFCharacteristics'],
        file0=r0['file'],
        time0=r0['time'],
        n=len(fly),
    )
    if len(fly) < 8:
        return x
    zh = A(fly, 'z_head_mm')
    zf = A(fly, 'z_focus_mm')
    err = A(fly, 'focus_err_mm')
    ed = A(fly, 'focus_err_dof')
    dof = A(fly, 'dof_mm')
    fs = np.array([r['focus_state'] for r in fly])
    ov = A(fly, 'af_overlap')
    frz = np.array([r['af_frozen'] == '1' for r in fly])
    fok = fs == 'ok'
    zf = np.where(fok, zf, np.nan)
    err = np.where(fok, err, np.nan)
    ed = np.where(fok, ed, np.nan)
    on = (np.nan_to_num(ov) >= 0.25) & ~frz
    x['zh'] = np.nanmedian(zh)
    x['dof'] = np.nanmedian(dof)
    x['on'] = np.mean(np.nan_to_num(ov) >= 0.25)
    x['edge'] = np.mean(fs == 'edge')
    x['frozen'] = float(frz.any())
    g = on & np.isfinite(err)
    x['if_on'] = np.mean(np.abs(ed[g]) <= 1) if g.sum() else np.nan
    x['abserr'] = np.mean(np.abs(err[g])) if g.sum() else np.nan
    ok = np.isfinite(zh)
    if ok.sum() < 5:
        return x
    zhi = np.interp(t, t[ok], zh[ok])
    v = vel(t, zhi)
    ea = np.sign(v) * (zf - zhi)
    m = g & (np.abs(v) >= 200) & (np.abs(v) < 400)
    x['al2'] = np.mean(ea[m]) if m.sum() >= 2 else np.nan
    m = g & (np.abs(v) >= 50)
    x['al_all'] = np.mean(ea[m]) if m.sum() >= 3 else np.nan
    m = g & np.isfinite(zf)
    if m.sum() >= 15 and np.ptp(zhi[m]) > 20:
        x['tau'], x['gain'], _ = lagfit(t, zhi, zf, m)
    return x


def structure(T, block, by):
    """time-ordered takeoff table with session / page rep / block / pathRep / pair (bird-sim2 block mode)"""
    info = []
    for k, s in T.items():
        info.append(dict(key=k, tk=k[1], rep=int(s[0]['rep']), arm=int(s[0][by]), t0=ct(s[0])))
    info.sort(key=lambda x: x['t0'])
    sess, prev, pr = 0, None, -1
    for i, x in enumerate(info):
        if prev is not None and x['rep'] != (prev + 1) & 31:
            sess += 1
            pr = -1
        pr += 1
        x.update(
            order=i,
            sess=sess,
            prep=pr,
            block=pr // block,
            pathrep=(pr // block // 2) * block + pr % block,
            pair=(pr // block) // 2,
            tmin=(x['t0'] - info[0]['t0']) / 60,
        )
        if pr & 31 != x['rep']:
            sys.exit(f'page rep sequence broken at takeoff {x["tk"]}: expected rep {pr & 31}, got {x["rep"]}')
        prev = x['rep']
    gb = {}
    for x in info:
        gb.setdefault((x['sess'], x['block']), len(gb))
        x['gblock'] = gb[(x['sess'], x['block'])]
    return info


def longest(cond):
    bi = []
    cur = []
    for i, cnd in enumerate(cond):
        if cnd:
            cur.append(i)
        else:
            if len(cur) > len(bi):
                bi = cur
            cur = []
    if len(cur) > len(bi):
        bi = cur
    return bi


def label(s, x, fd_fit, by):
    """stall labels and per-takeoff extras for one takeoff (x = its structure row)"""
    m = metrics(s, by)
    d = dict(x)
    d.update({k: v for k, v in m.items() if k not in ('b', 'tk')})
    fly, t = prep(s)
    d['nfly'] = len(fly)
    if len(fly) < 8:
        return d
    zh = A(fly, 'z_head_mm')
    zf = A(fly, 'z_focus_mm')
    ov = np.nan_to_num(A(fly, 'af_overlap'))
    fz = np.array([r['af_frozen'] == '1' for r in fly])
    fs = np.array([r['focus_state'] for r in fly])
    u = A(fly, 'focus_u')
    ok_ = np.isfinite(zh)
    if ok_.sum() < 5:
        return d
    zhi = np.interp(t, t[ok_], zh[ok_])
    v = vel(t, zhi)
    e = np.sign(v) * (zf - zhi)
    on = (ov >= 0.25) & ~fz
    mv = np.abs(v) > 50
    edge = fs == 'edge'
    near = edge & (u > 0.5)
    far = edge & (u <= 0.5)
    floor_ok = (near & (v > 0)) | (far & (v < 0))  # clip direction makes the recorded 'behind' error a floor
    C = {
        'P': on & (fs == 'ok') & (e <= -40) & mv,
        'S_floor': on & (((fs == 'ok') & (e <= -40)) | (floor_ok & (e <= -40))) & mv,
        'S_upper': on & (((fs == 'ok') & (e <= -40)) | (edge & ((e <= -40) | ~floor_ok))) & mv,
        'S_ahead': on & (fs == 'ok') & (e >= 40) & mv,
        'S_60': on & (fs == 'ok') & (e <= -60) & mv,
    }
    C['S_either'] = on & (fs == 'ok') & (np.abs(e) >= 40) & mv
    for nm, cond in C.items():
        bi = longest(cond)
        d[nm + '_len'] = len(bi)
        d[nm] = len(bi) >= 5
        if nm == 'P':
            d['S_len3'] = len(bi) >= 3
        if bi:
            d[nm + '_mean'] = float(np.nanmean(e[bi]))
            d[nm + '_min'] = float(np.nanmin(e[bi]) if 'ahead' not in nm else np.nanmax(e[bi]))
            d[nm + '_dur'] = (t[bi[-1]] - t[bi[0]]) * 1000 + 33
            d[nm + '_t0'] = t[bi[0]] * 1000
            d[nm + '_edge'] = int(edge[bi].sum())
            if nm == 'P' and len(bi) >= 5:
                fdo = np.array([(f(fly[i]['fd_lo']) + f(fly[i]['fd_hi'])) / 2 * 1000 for i in bi])
                d['P_exif_agree'] = float(
                    np.mean(np.abs(fdo - np.polyval(fd_fit, zf[bi])) < np.abs(fdo - np.polyval(fd_fit, zhi[bi])))
                )
                d['P_files'] = f"{fly[bi[0]]['file']}-{fly[bi[-1]]['file']}"
    d['S_an13'] = (np.nan_to_num(m.get('al2', np.nan), nan=0) < -15) or (
        np.nan_to_num(m.get('tau', np.nan), nan=0) > 50
    )
    g = on & (fs == 'ok') & mv
    d['frac_behind40'] = float(np.mean(e[g] <= -40)) if g.sum() else np.nan
    d['n_near_clip'] = int(near.sum())
    d['n_edge'] = int(edge.sum())
    offs = [tt for tt, o in zip(t, ov) if o < 0.25]
    d['first_loss'] = offs[0] * 1000 if offs else 4000.0
    d['on_share'] = float(np.mean(ov >= 0.25))
    frz_t = [tt for tt, z in zip(t, fz) if z]
    d['freeze_t'] = frz_t[0] * 1000 if frz_t else np.nan
    d['vmax'] = float(np.nanmax(np.abs(v)))
    d['zh_range'] = float(np.ptp(zhi))
    return d


def analyse(var, D, a1, a2, rng, blocks_on):
    """rate of var in arm a1 vs a2 with Wilson / Newcombe / bootstrap / Fisher, plus block-level tests"""
    y = np.array([bool(o.get(var, False)) for o in D])
    arm = np.array([o['arm'] for o in D])
    a, b = y[arm == a1], y[arm == a2]
    k1, n1, k2, n2 = a.sum(), len(a), b.sum(), len(b)
    p = fisher_exact([[k1, n1 - k1], [k2, n2 - k2]])[1]
    rd = k2 / n2 - k1 / n1
    nl, nu = newcombe(k1, n1, k2, n2)
    bs = [rng.choice(b, n2).mean() - rng.choice(a, n1).mean() for _ in range(5000)]
    L1, L2 = f'{a1:+d}', f'{a2:+d}'
    w1 = wilson(k1, n1)
    w2 = wilson(k2, n2)

    def strat_perm(keyf, nperm=20000):
        strata = collections.defaultdict(list)
        for i, o in enumerate(D):
            strata[keyf(o)].append(i)
        idx = [np.array(v) for v in strata.values()]

        def st(lab):
            return y[lab == a2].mean() - y[lab == a1].mean()

        o_ = st(arm)
        cnt = 0
        for _ in range(nperm):
            lab = arm.copy()
            for ii in idx:
                lab[ii] = rng.permutation(lab[ii])
            cnt += abs(st(lab)) >= abs(o_) - 1e-12
        return cnt / nperm

    print(
        f"{var:9s} {L1}: {k1}/{n1} = {k1 / n1:5.1%} [{w1[0]:.1%}, {w1[1]:.1%}]   {L2}: {k2}/{n2} = {k2 / n2:5.1%} [{w2[0]:.1%}, {w2[1]:.1%}]"
    )
    if not blocks_on:
        ter = np.quantile([o['tmin'] for o in D], [1 / 3, 2 / 3])
        p_time = strat_perm(lambda o: int(np.searchsorted(ter, o['tmin'])))
        print(
            f"          RD({L2} - {L1}) = {rd * 100:+.1f} pts, Newcombe [{nl * 100:+.1f}, {nu * 100:+.1f}], bootstrap [{np.percentile(bs, 2.5) * 100:+.1f}, {np.percentile(bs, 97.5) * 100:+.1f}]"
        )
        print(f"          Fisher p = {p:.3f}; takeoff perm within time tercile p = {p_time:.3f}")
        return
    # exact block permutation: blocks labelled by arm; statistic = rate(a2) - rate(a1) over takeoffs
    gb = collections.defaultdict(list)
    for o, yy in zip(D, y):
        gb[o['gblock']].append((o['arm'], yy))
    blocks = sorted(gb)
    bad = {g: gb[g][0][0] for g in blocks}
    bs_y = {g: [v for _, v in gb[g]] for g in blocks}
    plus = [g for g in blocks if bad[g] == a2]

    def stat(P):
        yp = sum(sum(bs_y[g]) for g in P)
        np_ = sum(len(bs_y[g]) for g in P)
        ym = sum(sum(bs_y[g]) for g in blocks if g not in P)
        nm = sum(len(bs_y[g]) for g in blocks if g not in P)
        return yp / np_ - ym / nm

    obs = stat(set(plus))
    allp = [stat(set(c)) for c in itertools.combinations(blocks, len(plus))]
    p_blk = np.mean([abs(s) >= abs(obs) - 1e-12 for s in allp])
    sess = collections.defaultdict(list)
    for g in blocks:
        sess[[o['sess'] for o in D if o['gblock'] == g][0]].append(g)
    combs = [list(itertools.combinations(sess[s], sum(bad[g] == a2 for g in sess[s]))) for s in sorted(sess)]
    allp2 = [stat(set(sum(map(list, cc), []))) for cc in itertools.product(*combs)]
    p_blk_s = np.mean([abs(s) >= abs(obs) - 1e-12 for s in allp2])
    p_path = strat_perm(lambda o: o['pathrep'])
    p_pair = strat_perm(lambda o: (o['sess'], o['pair']))
    ter = np.quantile([o['tmin'] for o in D], [1 / 3, 2 / 3])
    p_time = strat_perm(lambda o: int(np.searchsorted(ter, o['tmin'])))
    num = den = 0
    for pr in set(o['pathrep'] for o in D):
        S = [(o['arm'], bool(o.get(var, False))) for o in D if o['pathrep'] == pr]
        m1 = [v for a_, v in S if a_ == a1]
        m2 = [v for a_, v in S if a_ == a2]
        if m1 and m2:
            w = len(m1) * len(m2) / (len(m1) + len(m2))
            num += w * (np.mean(m2) - np.mean(m1))
            den += w
    rd_mh = num / den
    dif = []
    for pr in sorted(set(o['pathrep'] for o in D)):
        m1 = [bool(o.get(var, False)) for o in D if o['pathrep'] == pr and o['arm'] == a1]
        m2 = [bool(o.get(var, False)) for o in D if o['pathrep'] == pr and o['arm'] == a2]
        if m1 and m2:
            dif.append(np.mean(m2) - np.mean(m1))
    dif = np.array(dif)
    flips = [np.mean(dif * rng.choice([-1, 1], len(dif))) for _ in range(20000)]
    p_sf = np.mean(np.abs(flips) >= abs(dif.mean()) - 1e-12)
    bsp = [rng.choice(dif, len(dif)).mean() for _ in range(5000)]
    print(
        f"          RD({L2} - {L1}) = {rd * 100:+.1f} pts, Newcombe [{nl * 100:+.1f}, {nu * 100:+.1f}], bootstrap [{np.percentile(bs, 2.5) * 100:+.1f}, {np.percentile(bs, 97.5) * 100:+.1f}]; MH-by-path RD {rd_mh * 100:+.1f}"
    )
    print(
        f"          Fisher p = {p:.3f}; block perm (exact, {len(allp)}) p = {p_blk:.3f}; session-strat block perm ({len(allp2)}) p = {p_blk_s:.3f}"
    )
    print(
        f"          takeoff perm within pathRep p = {p_path:.3f}; within path pair p = {p_pair:.3f}; within time tercile p = {p_time:.3f}"
    )
    print(
        f"          paired by path ({len(dif)} paths): mean diff {dif.mean() * 100:+.1f} pts [{np.percentile(bsp, 2.5) * 100:+.1f}, {np.percentile(bsp, 97.5) * 100:+.1f}], sign-flip p = {p_sf:.3f}"
    )


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument('csv', help='one af_bird.py *_frames.csv (one batch)')
    ap.add_argument('--by', default='AFAccelDecelTracking')
    ap.add_argument('--arms', help='two arm values, reference first (default: the two found)')
    ap.add_argument('--block', type=int, help='A/B block length (enables block-level tests)')
    ap.add_argument('--merge', default='', help='FROM:TO[,FROM:TO] takeoff ids to merge')
    ap.add_argument('--exclude', default='', help='comma-separated takeoff ids excluded by QC')
    ap.add_argument('--seed', type=int, default=14)
    ap.add_argument('--csv', dest='out_csv', help='write per-takeoff labels to this CSV')
    a = ap.parse_args(argv)

    merge = dict(p.split(':') for p in a.merge.split(',') if p)
    qc_bad = {v for v in a.exclude.split(',') if v}
    rows = load(a.csv)
    if not rows:
        sys.exit('no bird-sim2 (code_fmt 5) rows with status ok in the input')
    for r in rows:
        if r['takeoff'] in merge:
            r['takeoff'] = merge[r['takeoff']]
    T = takeoffs(rows)
    if a.block:
        info = structure(T, a.block, a.by)
    else:
        info = [dict(key=k, tk=k[1], arm=int(s[0][a.by]), t0=ct(s[0])) for k, s in T.items()]
        t00 = min(x['t0'] for x in info)
        for x in info:
            x['tmin'] = (x['t0'] - t00) / 60
    for x in info:
        x['qc_bad'] = x['tk'] in qc_bad

    allrows = [r for s in T.values() for r in s]
    ok = [r for r in allrows if r['focus_state'] == 'ok' and r['fd_lo'] and r['z_focus_mm']]
    c = np.polyfit([f(r['z_focus_mm']) for r in ok], [(f(r['fd_lo']) + f(r['fd_hi'])) / 2 * 1000 for r in ok], 1)
    res = np.array([(f(r['fd_lo']) + f(r['fd_hi'])) / 2 * 1000 for r in ok]) - np.polyval(
        c, [f(r['z_focus_mm']) for r in ok]
    )
    batch = Path(a.csv).parent.name
    print(batch, 'EXIF fd ~ z_focus fit', c.round(3), 'resid SD', res.std().round(1))

    O = [label(T[x['key']], x, c, a.by) for x in info]
    D = [o for o in O if not o['qc_bad'] and o['nfly'] >= 8]
    arms = [int(v) for v in a.arms.split(',')] if a.arms else sorted({o['arm'] for o in D})
    if len(arms) != 2:
        sys.exit(f'need exactly two arms of {a.by}, found {arms}; use --arms')
    a1, a2 = arms
    D = [o for o in D if o['arm'] in arms]
    rng = np.random.default_rng(a.seed)
    print('takeoffs analysed', len(D), collections.Counter(o['arm'] for o in D))
    for v in VARIANTS:
        analyse(v, D, a1, a2, rng, bool(a.block))
    if qc_bad:
        print(f"\n-- S_qc: include takeoff{'s' if len(qc_bad) > 1 else ''} {', '.join(sorted(qc_bad))} --")
        analyse('P', [o for o in O if o['nfly'] >= 8 and o['arm'] in arms], a1, a2, rng, bool(a.block))

    def split(nm, sub):
        y = collections.Counter((o['arm'], bool(o['P'])) for o in sub)
        k1, n1 = y[(a1, True)], y[(a1, True)] + y[(a1, False)]
        k2, n2 = y[(a2, True)], y[(a2, True)] + y[(a2, False)]
        p = fisher_exact([[k1, n1 - k1], [k2, n2 - k2]])[1] if n1 and n2 else np.nan
        print(f"  {nm:24s} {a1:+d} {k1}/{n1}  {a2:+d} {k2}/{n2}  Fisher p = {p:.3f}")

    half = max(o['tmin'] for o in D) / 2
    print('\n-- by session / time half (P) --' if a.block else '\n-- by time half (P) --')
    if a.block:
        for s in sorted({o['sess'] for o in D}):
            split(f'session {s + 1}', [o for o in D if o['sess'] == s])
    split(f'first half (t<{half:.1f} min)', [o for o in D if o['tmin'] < half])
    split('second half', [o for o in D if o['tmin'] >= half])
    if a.block:
        print('\n-- per block (time order) P stalls / takeoffs --')
        for g in sorted(set(o['gblock'] for o in D)):
            L = [o for o in D if o['gblock'] == g]
            print(
                f"  block {g:2d} sess {L[0]['sess']} pair {L[0]['pair']} arm {L[0]['arm']:+d}  {sum(o['P'] for o in L)}/{len(L)}"
                f"  S_floor {sum(o['S_floor'] for o in L)}  S_upper {sum(o['S_upper'] for o in L)}"
            )
    print('\n-- stall takeoffs (P) --')
    for o in D:
        if o.get('P'):
            print(
                f"  takeoff {o['tk']:>4} arm {o['arm']:+d} run {o['P_len']} stills, mean e {o['P_mean']:.0f} mm, "
                f"{o.get('P_files', '')}, EXIF agrees {o.get('P_exif_agree', np.nan):.2f}"
            )
    if a.out_csv:
        cols = sorted({k for d in O for k in d if k != 'key'})
        with open(a.out_csv, 'w', newline='', encoding='utf-8') as fh:
            w = csv.DictWriter(fh, cols, extrasaction='ignore')
            w.writeheader()
            w.writerows(O)


if __name__ == '__main__':
    main()
