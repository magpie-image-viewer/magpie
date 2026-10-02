# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-takeoff depth-tracking metrics and a settings comparison for the
bird-sim2 erratic flights (code_fmt 5), from af_bird.py's *_frames.csv.

This is the cleaned, parameterised form of the batch 13 analysis
(analysis-scripts/opus13/lib.py + a13.py, report notes/AF-BATCH13-ANALYSIS.md).
With the batch 13 arguments below it prints the same numbers as
analysis-scripts/opus13/a13.txt.

Unit = takeoff. For each takeoff (flight stills: t_ms >= 0 and bird_in == 1,
camera order, stills whose screen time does not advance dropped) it computes:
box-on share, first loss, freezing, box lag, in-focus shares (|err| <= 1 DOF,
<= 15 mm), mean |err|, the signed error along the direction of travel
(sign(v_z) * (z_focus - z_head), by speed band and for accelerating /
decelerating stretches), fitted lag and gain of focus vs head and vs box
(z_focus(t) = g * z_ref(t - tau) + c on a 1 ms grid, -60..150 ms), reversal
recovery (1 DOF hysteresis), hover error, and stop events (hover-flag runs of
>= 3 stills after >= 15 mm of depth motion in the 250 ms before).

"Box on" = af_overlap >= 0.25 and not frozen. Settings arms come from a
metadata column (--by). Contrasts are differences of per-takeoff means,
stratified by flight type (scen), with an unconditional bootstrap CI and a
within-stratum permutation p. The stop settle metrics are printed for
completeness but are invalid (they measure dwell length or departure lag, see
notes/AF-BATCH13-VALIDATION.md section 5).

Usage
  python3 core/af_depth.py CSV [CSV ...] [--by AFAccelDecelTracking|AFTrackingSensitivity|COLUMN]
          [--arms -2,0,2] [--epochs HH:MM:SS,HH:MM:SS] [--fnum 1.4] [--seed 13]
          [--boot 2000] [--csv OUT.csv] [--no-stops]

  CSV       one or more af_bird.py *_frames.csv files (e.g. cr3/batch13/bird_frames.csv)
  --by      column that defines the settings arms (default AFAccelDecelTracking)
  --arms    arm values to compare, in table order (default: all values found)
  --epochs  camera time-of-day boundaries; adds a section stratified by type x epoch
  --fnum    adds a section restricted to takeoffs shot at this f-number
  --seed    random seed (13 reproduces the batch 13 report)
  --boot    bootstrap / permutation count for the contrasts (the tables use 4000)
  --csv     write the per-takeoff metrics to this file

Reproduce the batch 13 report:
  python3 core/af_depth.py cr3/batch13/bird_frames.csv --epochs 00:56:45,00:59:30 --fnum 1.4
"""

import argparse
import bisect
import collections
import csv
import sys
import warnings
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import af_stats  # noqa: E402

warnings.filterwarnings('ignore')
TYPES = {11: 'wander', 12: 'zigzag', 13: 'stop-go', 14: 'dart', 15: 'hover', 16: 'straight'}
SHORT = {'AFAccelDecelTracking': 'AD', 'AFTrackingSensitivity': 'TS'}


def fl(r, k):
    v = r.get(k)
    try:
        return float(v) if v not in (None, '') else np.nan
    except ValueError:
        return np.nan


def load(paths, fmt='5'):
    """Rows with status ok (and code_fmt == fmt unless fmt is None) from each CSV;
    '_b' = the CSV's folder name (the batch)."""
    rows = []
    for p in paths:
        p = Path(p)
        with open(p, newline='', encoding='utf-8') as fh:
            for r in csv.DictReader(fh):
                if r.get('status') != 'ok' or (fmt is not None and r.get('code_fmt') != fmt):
                    continue
                r['_b'] = p.parent.name
                rows.append(r)
    return rows


def group(rows):
    tk = collections.defaultdict(list)
    for r in rows:
        tk[(r['_b'], r['takeoff'])].append(r)
    for v in tk.values():
        v.sort(key=lambda r: int(r['t_ms']))
    return tk


def on(r):
    return (fl(r, 'af_overlap') or 0) >= 0.25 if np.isfinite(fl(r, 'af_overlap')) else False


def arr(seq, k):
    return np.array([fl(r, k) for r in seq])


def fit_lag(t, zt, zf, m, taus=np.arange(-0.06, 0.1505, 0.001)):
    """Fit zf[m] = g * zt(t[m] - tau) + c; returns (tau ms, g, rms). zt must be finite on t."""
    best = None
    for tau in taus:
        x = np.interp(t[m] - tau, t, zt)
        A = np.c_[x, np.ones(len(x))]
        coef, *_ = np.linalg.lstsq(A, zf[m], rcond=None)
        s = np.sqrt(np.mean((A @ coef - zf[m]) ** 2))
        if best is None or s < best[2]:
            best = (tau * 1000, coef[0], s)
    return best


def fill(t, z):
    ok = np.isfinite(z)
    if ok.sum() < 3:
        return None
    return np.interp(t, t[ok], z[ok])


def reversals(t, zh, dof):
    """Depth reversals of the head path with a hysteresis of one DOF: list of (t, new direction)."""
    d = 0
    ext = 0
    out = []
    for i in range(1, len(zh)):
        if d == 0:
            if abs(zh[i] - zh[0]) >= dof:
                d = 1 if zh[i] > zh[0] else -1
                ext = i
        elif d * (zh[i] - zh[ext]) > 0:
            ext = i
        elif d * (zh[ext] - zh[i]) >= dof:
            out.append((t[ext], -d))
            d = -d
            ext = i
    return out


def takeoff_metrics(seq, by='AFAccelDecelTracking'):
    """Per-takeoff metrics (erratic mode). Returns (dict, list of stop events)."""
    r0 = seq[0]
    x = dict(
        ad=int(r0['AFAccelDecelTracking']),
        ts=int(r0['AFTrackingSensitivity']),
        sc=int(r0['scen']),
        fnum=r0['fnum'],
        hold=r0.get('hold_mode') == '1',
        mirror=r0.get('mirror'),
        file0=r0['file'],
        time0=min(r['time'] for r in seq),
        b=r0['_b'],
        tk=r0['takeoff'],
    )
    try:
        x['arm'] = int(r0[by])
    except (ValueError, TypeError):
        x['arm'] = r0.get(by)
    fly = [r for r in seq if int(r['t_ms']) >= 0 and r.get('bird_in') == '1']
    # capture order by camera time; drop stills whose screen time does not advance (a frame caught
    # mid-refresh repeats t_ms), which would give infinite speeds in np.gradient
    fly.sort(key=lambda r: (r['time'], r['file']))
    keep, last = [], -1
    for r in fly:
        if int(r['t_ms']) > last:
            keep.append(r)
            last = int(r['t_ms'])
    x['ndrop'] = len(fly) - len(keep)
    fly = keep
    x['n'] = len(fly)
    if len(fly) < 8:
        return x, []
    t = arr(fly, 't_ms') / 1000
    zh = arr(fly, 'z_head_mm')
    zb = arr(fly, 'z_box_mm')
    zf = arr(fly, 'z_focus_mm')
    dofa = arr(fly, 'dof_mm')
    err = arr(fly, 'focus_err_mm')
    errd = arr(fly, 'focus_err_dof')
    onb = np.array([on(r) for r in fly])
    frz = np.array([r.get('af_frozen') == '1' for r in fly])
    good = onb & ~frz
    hv = np.array([r.get('hover') == '1' for r in fly])
    x['zhead'] = np.nanmedian(zh)
    x['dof'] = np.nanmedian(dofa)
    x['on'] = onb.mean()
    x['first'] = next((1000 * tt for tt, o in zip(t, onb) if not o), 4000.0)
    x['froze'] = float(frz.any())
    lg = arr(fly, 'af_lag_ms')
    lg = lg[(t >= 0.1) & np.isfinite(lg) & ~frz]
    x['boxlag'] = np.median(lg) if len(lg) else np.nan
    fe = np.isfinite(errd)
    x['if_all'] = np.mean(np.abs(errd[fe]) <= 1) if fe.sum() else np.nan
    g = good & np.isfinite(err)
    x['if_on'] = np.mean(np.abs(errd[g]) <= 1) if g.sum() else np.nan
    x['if15'] = np.mean(np.abs(err[g]) <= 15) if g.sum() else np.nan
    x['abserr'] = np.mean(np.abs(err[g])) if g.sum() else np.nan
    fb = (zf - zb)[g & np.isfinite(zb)]
    x['exc30'] = np.mean(np.abs(fb) > 30) if len(fb) else np.nan  # box on bird, lens > 30 mm off the box
    x['exc30_any'] = float((np.abs(fb) > 30).sum() >= 3) if len(fb) else np.nan
    x['foc_box'] = np.nanmedian((zf - zb)[g]) if g.sum() else np.nan
    zhf = fill(t, zh)
    if zhf is None:
        return x, []
    vz = np.gradient(zhf, t)
    az = np.gradient(vz, t)
    # signed depth lag along travel, mm (focus - head, + = ahead of the bird)
    mv = g & (np.abs(vz) > 50)
    e_al = np.sign(vz) * (zf - zhf)
    x['dlag_mm'] = np.nanmedian(e_al[mv]) if mv.sum() >= 3 else np.nan
    for lo, hi, nm in ((50, 200, 'dlag_v1'), (200, 400, 'dlag_v2'), (400, 1e9, 'dlag_v3')):
        mm = g & (np.abs(vz) >= lo) & (np.abs(vz) < hi) & np.isfinite(e_al)
        x[nm] = np.mean(e_al[mm]) if mm.sum() >= 2 else np.nan
        x[nm + '_n'] = int(mm.sum())
    mm = g & (np.abs(vz) > 100) & (np.abs(az) > 1500) & np.isfinite(e_al)
    x['e_acc'] = np.mean(e_al[mm & (vz * az > 0)]) if (mm & (vz * az > 0)).sum() else np.nan
    x['e_dec'] = np.mean(e_al[mm & (vz * az < 0)]) if (mm & (vz * az < 0)).sum() else np.nan
    x['vz_p90'] = np.percentile(np.abs(vz), 90)
    # lag / gain fits vs head and vs box
    m = good & np.isfinite(zf)
    if m.sum() >= 15 and np.ptp(zhf[m]) > 20:
        x['tau_h'], x['g_h'], x['rms_h'] = fit_lag(t, zhf, zf, m)
        zbf = fill(t, np.where(good, zb, np.nan))
        if zbf is not None:
            x['tau_b'], x['g_b'], x['rms_b'] = fit_lag(t, zbf, zf, m)
            mb = good & np.isfinite(zb)
            x['tau_bh'], x['g_bh'], _ = fit_lag(t, zhf, zb, mb)
        x['fitn'] = int(m.sum())
    # reversal recovery (mm along the new direction)
    dof = x['dof']
    revs = reversals(t, zhf, dof)
    x['nrev'] = len(revs)
    for lo, hi, nm in ((-100, 0, 'rv_m'), (0, 100, 'rv0'), (100, 200, 'rv1'), (200, 300, 'rv2'), (300, 500, 'rv3')):
        vals = []
        for tr, nd in revs:
            tt = (t - tr) * 1000
            mm = (tt >= lo) & (tt < hi) & good & np.isfinite(zf)
            vals += list(nd * (zf - zhf)[mm])
        x[nm] = np.mean(vals) if vals else np.nan
    sett = []
    for j, (tr, nd) in enumerate(revs):
        end = min(tr + 0.6, revs[j + 1][0] if j + 1 < len(revs) else tr + 0.6)
        mm = (t >= tr) & (t < end) & good & np.isfinite(err)
        if mm.sum() >= 3:
            outs = (t[mm] - tr)[np.abs(err[mm]) > 15]
            sett.append(1000 * outs.max() + 33 if len(outs) else 0)
    x['rv_settle'] = np.mean(sett) if sett else np.nan
    mh = hv & good & np.isfinite(err)
    x['hov_abserr'] = np.mean(np.abs(err[mh])) if mh.sum() else np.nan
    x['hov_if'] = np.mean(np.abs(errd[mh]) <= 1) if mh.sum() else np.nan
    # stop events
    stops = []
    if hv.any():
        idx = np.where(hv)[0]
        segs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
        for s in segs:
            if len(s) < 3:
                continue
            t0 = t[s[0]]
            pre = (t > t0 - 0.25) & (t < t0)
            if pre.sum() < 3:
                continue
            dz = zhf[s[0]] - zhf[pre][0]
            if abs(dz) < 15:
                continue
            d = np.sign(dz)
            vin = np.nanmax(np.abs(vz[pre]))
            dwell = 1000 * (t[s[-1]] - t0 + 0.033)
            e = d * (zf - zhf)
            tt = (t - t0) * 1000
            ev = dict(
                ad=x['ad'],
                arm=x['arm'],
                sc=x['sc'],
                b=x['b'],
                tk=x['tk'],
                vin=vin,
                dwell=dwell,
                zhead=x['zhead'],
                dof=dof,
                time0=x['time0'],
                fnum=x['fnum'],
            )
            for lo, hi, nm in ((-100, 0, 'pre'), (0, 200, 's0'), (200, 400, 's1')):
                mm = (tt >= lo) & (tt < hi) & good & np.isfinite(e)
                ev[nm] = e[mm].mean() if mm.sum() else np.nan
                if nm == 's0':
                    ev['peak'] = e[mm].max() if mm.sum() else np.nan
                    ev['s0n'] = int(mm.sum())
            # settle within the dwell only: last still with |err| > 7.5 / 15 mm (invalid metric, kept for comparison)
            tend = min(dwell, 600)
            mm = (tt >= 0) & (tt < tend) & good & np.isfinite(err)
            if mm.sum() >= 3:
                for thr, nm in ((15, 'settle15'), (7.5, 'settle7')):
                    outs = tt[mm][np.abs(err[mm]) > thr]
                    ev[nm] = outs.max() + 33 if len(outs) else 0.0
                ev['settle_frac'] = np.mean(np.abs(err[mm]) > 7.5)
            # Fable-review settle definition: last still outside +-DOF/2 in 0-600 ms, +33 ms
            mm = (tt >= 0) & (tt < 600) & good & np.isfinite(err)
            if mm.sum() >= 3:
                outs = tt[mm][np.abs(err[mm]) > dof / 2]
                ev['settle_fab'] = outs.max() + 33 if len(outs) else 0.0
            ev['onfrac'] = good[(tt >= 0) & (tt < 400)].mean() if ((tt >= 0) & (tt < 400)).sum() else np.nan
            stops.append(ev)
    return x, stops


KEYS = [
    ('on', '%.3f', 'box on bird (share)'),
    ('first', '%.0f', 'first loss ms'),
    ('froze', '%.2f', 'froze'),
    ('boxlag', '%.1f', 'box lag ms'),
    ('if_all', '%.3f', 'in focus all (DOF)'),
    ('if_on', '%.3f', 'in focus box-on (DOF)'),
    ('if15', '%.3f', '|err|<=15mm box-on'),
    ('abserr', '%.1f', 'mean |err| mm box-on'),
    ('dlag_mm', '%.1f', 'signed lag along travel mm (median)'),
    ('dlag_v1', '%.1f', '  along travel |vz| 50-200'),
    ('dlag_v2', '%.1f', '  along travel |vz| 200-400'),
    ('dlag_v3', '%.1f', '  along travel |vz| >400'),
    ('e_acc', '%.1f', 'err along travel accelerating'),
    ('e_dec', '%.1f', 'err along travel decelerating'),
    ('tau_h', '%.1f', 'lag tau focus vs head ms'),
    ('g_h', '%.3f', 'gain focus vs head'),
    ('rms_h', '%.1f', 'rms resid vs head mm'),
    ('tau_b', '%.1f', 'lag tau focus vs box ms'),
    ('g_b', '%.3f', 'gain focus vs box'),
    ('tau_bh', '%.1f', 'lag tau box vs head ms'),
    ('g_bh', '%.3f', 'gain box vs head'),
    ('foc_box', '%.1f', 'focus - box mm'),
    ('exc30', '%.3f', 'share box-on stills |focus-box|>30mm'),
    ('rv_m', '%.1f', 'reversal -100..0 mm'),
    ('rv0', '%.1f', 'reversal 0-100 mm'),
    ('rv1', '%.1f', 'reversal 100-200 mm'),
    ('rv2', '%.1f', 'reversal 200-300 mm'),
    ('rv3', '%.1f', 'reversal 300-500 mm'),
    ('rv_settle', '%.0f', 'reversal settle ms (|err|<=15)'),
    ('hov_abserr', '%.1f', 'hover |err| mm'),
    ('hov_if', '%.3f', 'hover in focus'),
    ('zhead', '%.0f', 'median z_head mm'),
    ('dof', '%.1f', 'median DOF mm'),
    ('vz_p90', '%.0f', '|vz| p90 mm/s'),
]
EKEYS = [
    ('pre', '%.1f', 'stop: -100..0 ms err along arrival'),
    ('s0', '%.1f', 'stop: 0-200 ms overshoot'),
    ('peak', '%.1f', 'stop: peak 0-200'),
    ('s1', '%.1f', 'stop: 200-400'),
    ('settle15', '%.0f', 'stop: settle ms |err|<=15 (within dwell)'),
    ('settle7', '%.0f', 'stop: settle ms |err|<=7.5 (within dwell)'),
    ('settle_frac', '%.2f', 'stop: frac stills |err|>7.5 in dwell'),
    ('vin', '%.0f', 'stop: approach depth speed'),
    ('dwell', '%.0f', 'stop: dwell ms'),
    ('onfrac', '%.2f', 'stop: box on 0-400'),
]
SUB_EPOCH = ('if_on', 'if15', 'abserr', 'dlag_mm', 'tau_h', 'g_h', 'tau_b', 'rv1', 'rv_settle', 'on', 'first')
SUB_FNUM = ('if_on', 'if15', 'abserr', 'dlag_mm', 'tau_h', 'g_h', 'tau_b', 'rv1', 'on')


def arm_label(a):
    if isinstance(a, int):
        return '0' if a == 0 else f'{a:+d}'
    return str(a)


def table(keys, groups, title, rng):
    print(f'\n### {title}')
    print('metric'.ljust(42) + ''.join(f'{g[0]:>26}' for g in groups))
    for k, f, lab in keys:
        line = lab.ljust(42)
        for name, sub in groups:
            m, lo, hi = af_stats.bootm([d.get(k, np.nan) for d in sub], rng)
            n = sum(np.isfinite(d.get(k, np.nan)) for d in sub)
            line += f'{(f % m) + " [" + (f % lo) + "," + (f % hi) + "]"}'.rjust(22) + f' n{n:<3d}'
        print(line)


def contrasts(keys, pairs, strata, title, rng, n, perm=True):
    print(f'\n### {title}')
    for k, f, lab in keys:
        line = lab.ljust(42)
        for (na, A), (nb, B) in pairs:
            e, lo, hi, n1, n2 = af_stats.strat_diff(A, B, k, strata, rng, n=n)
            p = af_stats.strat_perm(A, B, k, strata, rng, n=n) if perm else np.nan
            line += f'  {nb}-{na}: {f % e} [{f % lo},{f % hi}] p={p:.3f}'
        print(line)


def arm_pairs(arms, subsets):
    """(lowest, highest) first, then the remaining pairs in order."""
    pairs = [(arms[0], arms[-1])] + [
        (a, b) for i, a in enumerate(arms) for b in arms[i + 1 :] if (a, b) != (arms[0], arms[-1])
    ]
    return [((arm_label(a), subsets[a]), (arm_label(b), subsets[b])) for a, b in pairs]


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument('csv', nargs='+', help='af_bird.py *_frames.csv file(s)')
    ap.add_argument('--by', default='AFAccelDecelTracking', help='column that defines the settings arms')
    ap.add_argument('--arms', help='comma-separated arm values in table order (default: all found)')
    ap.add_argument('--epochs', help='camera time-of-day boundaries HH:MM:SS,... for a type x epoch section')
    ap.add_argument('--fnum', help='adds a section restricted to this f-number (e.g. 1.4)')
    ap.add_argument('--seed', type=int, default=13)
    ap.add_argument('--boot', type=int, default=2000, help='bootstrap / permutation count for contrasts')
    ap.add_argument('--csv', dest='out_csv', help='write per-takeoff metrics to this CSV')
    ap.add_argument('--no-stops', action='store_true', help='skip the stop-event sections')
    a = ap.parse_args(argv)

    rows = load(a.csv)
    if not rows:
        sys.exit('no bird-sim2 (code_fmt 5) rows with status ok in the input')
    X, S = [], []
    for seq in group(rows).values():
        x, s = takeoff_metrics(seq, a.by)
        if x.get('n', 0) >= 8:
            X.append(x)
            S += s
    bounds = a.epochs.split(',') if a.epochs else []
    for d in X:
        d['ep'] = (d['b'], bisect.bisect_right(bounds, d['time0'][11:19])) if bounds else d['b']
    tkd = {(d['b'], d['tk']): d for d in X}
    for e in S:
        e['ep'] = tkd[(e['b'], e['tk'])]['ep']
        e['vin_bin'] = 0 if e['vin'] < 350 else (1 if e['vin'] < 550 else 2)
    if a.arms:
        arms = [int(v) if v.lstrip('+-').isdigit() else v for v in a.arms.split(',')]
    else:
        arms = sorted({d['arm'] for d in X}, key=lambda v: (not isinstance(v, int), v))
    if len(arms) < 2:
        sys.exit(f'need at least two arms of {a.by}, found {arms}')
    pre = SHORT.get(a.by, a.by)
    src = ', '.join(sorted({d['b'] for d in X}))
    rng = np.random.default_rng(a.seed)

    sub = {v: [d for d in X if d['arm'] == v] for v in arms}
    print(f'# af_depth: {src}; arms {pre} ' + ' / '.join(f'{arm_label(v)} (n {len(sub[v])})' for v in arms))
    table(KEYS, [(pre + arm_label(v), sub[v]) for v in arms], 'per-takeoff means (bootstrap over takeoffs)', rng)
    pairs = arm_pairs(arms, sub)
    st = lambda d: d['sc']
    ste = lambda d: (d['sc'], d['ep'])
    contrasts(KEYS[:-3], pairs, st, 'contrasts, stratified by flight type', rng, a.boot)
    lo_, hi_ = arm_label(arms[0]), arm_label(arms[-1])
    if bounds:
        contrasts(
            [k for k in KEYS if k[0] in SUB_EPOCH],
            pairs[:1],
            ste,
            f'{hi_} vs {lo_}, stratified by type x epoch',
            rng,
            a.boot,
        )
    if a.fnum:
        A = [d for d in sub[arms[0]] if d['fnum'] == a.fnum]
        B = [d for d in sub[arms[-1]] if d['fnum'] == a.fnum]
        contrasts(
            [k for k in KEYS if k[0] in SUB_FNUM],
            [((lo_ + 'f' + a.fnum, A), (hi_, B))],
            st,
            f'{hi_} vs {lo_}, f/{a.fnum} only, by type',
            rng,
            a.boot,
        )
    if not a.no_stops:
        ssub = {v: [e for e in S if e['arm'] == v] for v in arms}
        table(EKEYS, [(pre + arm_label(v), ssub[v]) for v in arms], 'stop events (bootstrap over events)', rng)
        epairs = arm_pairs(arms, ssub)
        contrasts(EKEYS[:-3], epairs, lambda e: e['sc'], 'stop contrasts, strat by type (event unit)', rng, a.boot)
        contrasts(
            EKEYS[:-3],
            epairs[:1],
            lambda e: (e['sc'], e['vin_bin']),
            'stop contrasts, strat by type x approach-speed bin',
            rng,
            a.boot,
        )
        contrasts(EKEYS[:-3], epairs[:1], lambda e: e['ep'], 'stop contrasts, strat by epoch', rng, a.boot)
    if a.out_csv:
        cols = sorted({k for d in X for k in d})
        with open(a.out_csv, 'w', newline='', encoding='utf-8') as fh:
            w = csv.DictWriter(fh, cols)
            w.writeheader()
            w.writerows(X)


if __name__ == '__main__':
    main()
