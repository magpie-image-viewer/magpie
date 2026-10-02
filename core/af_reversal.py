# SPDX-License-Identifier: GPL-3.0-or-later
"""Focus lag after the bird turns in depth (near-side turns), compared between
settings, from af_bird.py's *_frames.csv (bird-sim2, code_fmt 5).

This is the cleaned, parameterised form of analysis-scripts/review-fresh/rev.py,
fb.py / fb_edgefix.py (strip metric) and lensrev.py (lens-trace metric), which
produced finding F24 in notes/AF-FINDINGS.md (see also notes/AF-WOBBLE-OUTLIERS.md).

Turn events (per takeoff, flight stills t_ms >= 0 and bird_in == 1 sorted by
camera time, stills whose t_ms does not advance dropped, >= 12 stills): a still
i is a near-side turn when the head depth z_head is a local minimum within
+-WIN ms (default 300) with a prominence of >= PROM mm (default 40) on both
sides, and far-side for a local maximum. An event is kept when the box is on
the bird (af_overlap >= 0.25, not frozen, af_mode single) in >= 80 % of the
stills from -100 to +400 ms and >= 8 of them have a strip focus reading.

Metrics (near-side turns, averaged per takeoff; unit = takeoff):
  strip  fh_100_400  mean z_focus - z_head from 100 to 400 ms after the turn,
                     box on and strip 'ok' (negative = focus behind the bird on
                     its new course); also fb_pre (focus - box, -100..0 ms) and
                     fb_0_300 (focus - box, 0..300 ms)
  lens   fh          the same with the lens-reported distance (tag 0x4058, from
                     lens_fd.py) in place of the strip: the tag is shifted by the
                     lag L (0-4 stills) with the best correlation to the strip and
                     the median offset to the strip is removed
Difference = last arm minus first arm, with a percentile bootstrap over
takeoffs (4000 resamples).

Usage
  python3 core/af_reversal.py CSV [CSV ...] [--metric strip|lens] [--lens LENS_CSV ...]
          [--accept-edge] [--by AFAccelDecelTracking] [--prom 40] [--win 300] [--seed N]

  CSV            af_bird.py *_frames.csv, one per batch (processed in order; the
                 random stream continues across them)
  --metric       strip (default) or lens
  --lens         one lens CSV per input CSV, same order (lens_fd.py output, or
                 analysis-scripts/field/val/<batch>/frames.csv); needed for --metric lens
  --accept-edge  also accept strip readings with focus_state 'edge' (use with CSVs
                 decoded after the strip near-end fix, as fb_edgefix.py did)
  --seed         default 7 for strip, 3 for lens (the values of the original scripts)

Reproduce F24 (numbers in notes/AF-FINDINGS.md):
  strip, batch 14:  python3 core/af_reversal.py cr3/batch14/bird_frames.csv
  strip, batches 13 and 11 (edge-fixed CSVs; point estimates):
    python3 core/af_reversal.py cr3/batch13/bird_edgefix_frames.csv cr3/batch11/bird_edgefix_frames.csv --accept-edge
  lens trace, batches 14, 13, 11:
    python3 core/af_reversal.py cr3/batch14/bird_frames.csv cr3/batch13/bird_edgefix_frames.csv
        cr3/batch11/bird_edgefix_frames.csv --metric lens
        --lens LENS14.csv LENS13.csv LENS11.csv
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def load(path, by):
    df = pd.read_csv(path, low_memory=False)
    df = df[(df.status == 'ok') & (df.code_fmt == 5)].copy()
    df['ts'] = pd.to_datetime(df.time.str.slice(0, 22), format='%Y:%m:%d %H:%M:%S.%f')
    df = df.sort_values('ts')
    df['batch'] = Path(path).parent.name
    df['arm'] = df[by]
    return df


def strip_states(accept_edge):
    return ['ok', 'edge'] if accept_edge else ['ok']


def events(df, prom=40, win=300, accept_edge=False):
    """near- and far-side depth turns of the head, one row per event"""
    out = []
    fl = df[(df.t_ms >= 0) & (df.bird_in == 1)]
    for tk, g in fl.groupby('takeoff'):
        g = g[np.r_[True, np.diff(g.t_ms.values) > 0]]
        if len(g) < 12:
            continue
        t = g.t_ms.values.astype(float)
        zh = g.z_head_mm.values.astype(float)
        zf = np.where(np.isin(g.focus_state.values, strip_states(accept_edge)), g.z_focus_mm.values, np.nan).astype(
            float
        )
        on = (g.af_overlap.values >= 0.25) & (g.af_frozen.values != 1) & (g.af_mode.values == 'single')
        for i in range(2, len(g) - 2):
            for sgn in (+1, -1):  # +1: near-side turn (local min z), -1: far-side (local max)
                s = sgn * zh
                lo = (t >= t[i] - win) & (t < t[i])
                hi = (t > t[i]) & (t <= t[i] + win)
                if lo.sum() < 4 or hi.sum() < 4:
                    continue
                if not (s[i] <= s[lo].min() and s[i] <= s[hi].min()):
                    continue
                if s[lo].max() - s[i] < prom or s[hi].max() - s[i] < prom:
                    continue
                w = (t >= t[i] - 100) & (t <= t[i] + 400)
                if on[w].mean() < 0.8 or np.isfinite(zf[w]).sum() < 8:
                    continue
                pre = (t >= t[i] - 150) & (t < t[i])
                vpre = abs(np.polyfit(t[pre] / 1000, zh[pre], 1)[0]) if pre.sum() >= 3 else np.nan
                out.append(
                    dict(
                        batch=g.batch.iloc[0],
                        takeoff=tk,
                        file0=g.file.iloc[0],
                        scen=g.scen.iloc[0],
                        arm=g.arm.iloc[0],
                        t_turn=t[i],
                        kind='near' if sgn > 0 else 'far',
                        vpre=vpre,
                        zh=zh[i],
                    )
                )
    return pd.DataFrame(out)


def boot_diff(T, col, a0, a1, rng, n=4000):
    x = T[T.arm == a0][col].dropna().values
    y = T[T.arm == a1][col].dropna().values
    d = y.mean() - x.mean()
    bs = [rng.choice(y, len(y)).mean() - rng.choice(x, len(x)).mean() for _ in range(n)]
    return d, np.percentile(bs, 2.5), np.percentile(bs, 97.5)


def strip_metric(df, E, accept_edge):
    fl = df[(df.t_ms >= 0) & (df.bird_in == 1)]
    g2 = dict(tuple(fl.groupby('takeoff')))
    out = []
    for _, e in E[E.kind == 'near'].iterrows():
        g = g2[e.takeoff]
        g = g[np.r_[True, np.diff(g.t_ms.values) > 0]]
        dt = g.t_ms.values - e.t_turn
        on = ((g.af_overlap >= 0.25) & (g.af_frozen != 1) & (g.focus_state.isin(strip_states(accept_edge)))).values
        fb = (g.z_focus_mm - g.z_box_mm).values
        fh = (g.z_focus_mm - g.z_head_mm).values

        def m(a, lo, hi):
            k = on & (dt >= lo) & (dt < hi)
            return np.nanmean(a[k]) if k.any() else np.nan

        out.append(
            dict(
                takeoff=e.takeoff,
                arm=e.arm,
                scen=e.scen,
                fb_pre=m(fb, -100, 0),
                fb_0_300=m(fb, 0, 300),
                fh_100_400=m(fh, 100, 400),
                vpre=e.vpre,
                zh=e.zh,
            )
        )
    return pd.DataFrame(out)


def with_lens(df, lens_csv, label):
    fr = pd.read_csv(lens_csv, usecols=['file', 'fd_mm', 'fd_src'], low_memory=False)
    df = df.merge(fr, on='file', how='left')
    df = df.sort_values('ts').reset_index(drop=True)
    # lag L (stills) and offset: the lens value recorded with still i+L describes image i
    best = None
    for L in range(0, 5):
        sh = df.groupby('takeoff').fd_mm.shift(-L)
        ok = sh.notna() & (df.focus_state == 'ok') & df.z_focus_mm.notna() & (df.fd_src == '0x4058')
        c = np.corrcoef(sh[ok], df.z_focus_mm[ok])[0, 1]
        off = np.median(sh[ok] - df.z_focus_mm[ok])
        print(f'  {label} lag {L}: r {c:.3f} offset {off:.1f} n {ok.sum()}')
        if best is None or c > best[1]:
            best = (L, c, off)
    L, c, off = best
    df['z_lens'] = df.groupby('takeoff').fd_mm.shift(-L) - off
    return df


def lens_metric(df, E):
    fl = df[(df.t_ms >= 0) & (df.bird_in == 1)]
    g2 = dict(tuple(fl.groupby('takeoff')))
    out = []
    for _, e in E[E.kind == 'near'].iterrows():
        g = g2[e.takeoff]
        g = g[np.r_[True, np.diff(g.t_ms.values) > 0]]
        dt = g.t_ms.values - e.t_turn
        on = ((g.af_overlap >= 0.25) & (g.af_frozen != 1)).values
        fh = (g.z_lens - g.z_head_mm).values
        w = on & (dt >= 100) & (dt < 400) & np.isfinite(fh)
        if w.any():
            out.append(dict(takeoff=e.takeoff, arm=e.arm, fh=fh[w].mean()))
    M = pd.DataFrame(out)
    return M.groupby('takeoff').agg(arm=('arm', 'first'), fh=('fh', 'mean'))


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument('csv', nargs='+')
    ap.add_argument('--metric', choices=('strip', 'lens'), default='strip')
    ap.add_argument('--lens', nargs='*', default=[])
    ap.add_argument('--accept-edge', action='store_true')
    ap.add_argument('--by', default='AFAccelDecelTracking')
    ap.add_argument('--prom', type=float, default=40)
    ap.add_argument('--win', type=float, default=300)
    ap.add_argument('--seed', type=int)
    a = ap.parse_args(argv)
    if a.metric == 'lens' and len(a.lens) != len(a.csv):
        sys.exit('--metric lens needs one --lens CSV per input CSV, in the same order')
    rng = np.random.default_rng(a.seed if a.seed is not None else (7 if a.metric == 'strip' else 3))
    for i, path in enumerate(a.csv):
        df = load(path, a.by)
        b = df.batch.iloc[0] if len(df) else Path(path).parent.name
        if a.metric == 'strip':
            E = events(df, a.prom, a.win, a.accept_edge)
            M = strip_metric(df, E, a.accept_edge)
            T = M.groupby('takeoff').agg(
                arm=('arm', 'first'), **{c: (c, 'mean') for c in ['fb_pre', 'fb_0_300', 'fh_100_400', 'vpre', 'zh']}
            )
            arms = sorted(T.arm.unique())
            print(
                b,
                'near turns',
                len(M),
                'takeoffs',
                T.groupby('arm').size().to_dict(),
                'vpre',
                T.groupby('arm').vpre.median().round(0).to_dict(),
                'zh',
                T.groupby('arm').zh.median().round(0).to_dict(),
            )
            for c in ['fb_pre', 'fb_0_300', 'fh_100_400']:
                s = ' '.join(f'arm{x:+d} {T[T.arm == x][c].mean():6.1f}' for x in arms)
                if len(arms) >= 2:
                    d, lo, hi = boot_diff(T, c, arms[0], arms[-1], rng)
                    s += f'   ({arms[-1]:+d})-({arms[0]:+d}) {d:+6.1f} [{lo:+.1f},{hi:+.1f}]'
                print('  ', f'{c:11s}', s)
        else:
            df = with_lens(df, a.lens[i], b)
            E = events(df, a.prom, a.win, a.accept_edge)
            T = lens_metric(df, E)
            arms = sorted(T.arm.unique())
            s = ' '.join(f'arm{x:+d} {T[T.arm == x].fh.mean():6.1f} (n {int((T.arm == x).sum())})' for x in arms)
            if len(arms) >= 2:
                d, lo, hi = boot_diff(T, 'fh', arms[0], arms[-1], rng)
                s += f'   ({arms[-1]:+d})-({arms[0]:+d}) {d:+.1f} [{lo:+.1f},{hi:+.1f}]'
            print(b, 'LENS-trace post-near-turn lag (100-400 ms, mm, - = behind):', s)


if __name__ == '__main__':
    main()
