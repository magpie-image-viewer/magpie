"""Per-frame pair columns and per-burst / per-phase detection + box metrics (FIELD-PARK1-BOX.md §2-§3).

usage: python3 bx_metrics.py            -> box/frames_box2.pkl, box/phase_metrics.csv, box/bursts_box.csv

Pairs: frame j-1 -> j inside the same B and segment (capture gap <= 70 ms), i.e. 30 fps neighbours.
  flip   both frames single subject box and head<->body class differs
  jump   both single and the centre moved > 0.5 * (size_prev + size_cur) (af_field's rule, recomputed inside B/seg)
  same   both single and the box coordinates are identical
  loss   single -> multi/none ; acq  multi/none -> single
Rates are per second of pair time (pairs x 1/30 s; SubSecTime has 10 ms steps, so the nominal 33.3 ms is used).
Phases: no-takeoff bursts 'all'; takeoff bursts 'pre' (j < t0), 'post' (t0 <= j <= t0+14), 'late' (j > t0+14);
a pair belongs to the phase of its later frame. Unclear bursts without t0 are 'all'.
"""

import numpy as np, pandas as pd
from bx_load import OUT

DT = 1 / 30.0


def pair_cols(f):
    f = f.sort_values(['B', 'j']).reset_index(drop=True)
    p = f.shift(1)
    ok = (p.B == f.B) & (p.seg == f.seg)
    both = ok & f.single & p.single.astype(bool)
    f['pair'] = ok
    f['pair_ss'] = both
    f['flip'] = both & (f.bs != p.bs)
    d = np.hypot(f.box_cx - p.box_cx, f.box_cy - p.box_cy)
    f['dmove'] = np.where(both, d, np.nan)
    f['dmove_rel'] = f.dmove / (0.5 * (f.box_size + p.box_size))
    f['jump_b'] = both & (d > 0.5 * (f.box_size + p.box_size))
    f['same'] = both & (f.af_boxes == p.af_boxes)
    f['loss'] = ok & p.single.astype(bool) & ~f.single
    f['acq'] = ok & ~p.single.astype(bool) & f.single
    f['prev_bs'] = np.where(ok, p.bs, None)
    # phase
    ph = np.where(f.t0.isna(), 'all', np.where(f.j < f.t0, 'pre', np.where(f.j <= f.t0 + 14, 'post', 'late')))
    f['phase'] = ph
    return f


def metrics(g):
    n = len(g)
    s = g[g.single]
    pr = g[g.pair_ss]
    pa = g[g.pair]
    r = dict(
        n=n,
        p_single=g.single.mean(),
        p_multi=(g.bs == 'multi').mean(),
        p_none=(g.bs == 'none').mean(),
        p_head=(s.bs == 'head').mean() if len(s) else np.nan,
        n_single=len(s),
        pairs_ss=len(pr),
        t_ss=len(pr) * DT,
        flips=int(pr.flip.sum()),
        jumps=int(pr.jump_b.sum()),
        flip_rate=pr.flip.sum() / (len(pr) * DT) if len(pr) else np.nan,
        jump_rate=pr.jump_b.sum() / (len(pr) * DT) if len(pr) else np.nan,
        p_same=pr.same.mean() if len(pr) else np.nan,
        losses=int(pa.loss.sum()),
        loss_rate=pa.loss.sum() / (len(pa) * DT) if len(pa) else np.nan,
        p_frozen=s.frozen.mean() if len(s) else np.nan,
        head_px=s[s.bs == 'head'].box_size.median(),
        body_px=s[s.bs == 'body'].box_size.median(),
        move_med=pr.dmove_rel.median() if len(pr) else np.nan,
    )
    return pd.Series(r)


def burst_table(f):
    g = f.groupby('B')
    b = g.agg(
        bset=('bset', 'first'),
        n=('file', 'size'),
        first=('file', 'first'),
        last=('file', 'last'),
        dir=('dir', 'first'),
        time=('time', 'first'),
        ts=('ts', 'min'),
        run=('run', 'first'),
        set=('set', 'first'),
        TS=('AFTrackingSensitivity', 'first'),
        AD=('AFAccelDecelTracking', 'first'),
        area=('AFAreaMode', 'first'),
        ext=('ext', 'first'),
        fl=('fl', 'median'),
        fnum=('fnum', 'median'),
        iso=('iso', 'median'),
        ev=('ev', 'median'),
        exp_s=('exp_s', 'median'),
        fd_m=('fd_mm', 'median'),
        dof_mm=('dof2', 'median'),
        species=('species', 'first'),
        tone=('tone', 'first'),
        flight_sky=('flight_sky', 'first'),
        bird_px=('bird_px', 'median'),
        len_mm=('len_mm', 'first'),
        takeoff=('takeoff', 'first'),
        ttype=('takeoff_type', 'first'),
        t0=('t0', 'first'),
        in_air=('in_air_at_start', 'first'),
        pre_on=('af_on_bird_pre', 'first'),
        judge=('bird_judgeable', 'first'),
        scene=('scene', 'first'),
        clutter=('clutter', 'first'),
        order=('order', 'first'),
        rater=('rater', 'first'),
        nseg=('seg', 'nunique'),
        jay_watoff=('jay_watoff', 'first'),
    )
    b['fd_m'] /= 1000
    b['block'] = pd.cut(b.run, [0, 4, 10, 14, 19], labels=[1, 2, 3, 4]).astype(float)
    # short bursts have no run in bursts_ge10: take the run of the nearest >=10 burst with the same setting
    for B in b.index[b.run.isna()]:
        c = b[b.run.notna() & (b.set == b.at[B, 'set'])]
        if len(c):
            k = (c.ts - b.at[B, 'ts']).abs().idxmin()
            b.at[B, 'run'] = c.at[k, 'run']
            b.at[B, 'block'] = c.at[k, 'block']
    b['run_src'] = np.where(b.index.isin(f[f.bset == 'short'].B.unique()), 'nearest', 'table')
    # time to first single box (frames from burst start), first head box
    fs = f[f.single].groupby('B').j.min()
    fh = f[f.bs == 'head'].groupby('B').j.min()
    b['first_box_j'] = fs.reindex(b.index)
    b['first_head_j'] = fh.reindex(b.index)
    b['bs0'] = g.bs.first()
    return b


def main():
    f = pd.read_pickle(OUT + 'frames_box.pkl')
    f = pair_cols(f)
    f.to_pickle(OUT + 'frames_box2.pkl')
    b = burst_table(f)
    whole = f.groupby('B').apply(metrics)
    b = b.join(whole.drop(columns=['n']))
    b.to_csv(OUT + 'bursts_box.csv')
    ph = f.groupby(['B', 'phase']).apply(metrics).reset_index()
    ph = ph.merge(
        b[
            [
                'bset',
                'run',
                'block',
                'set',
                'TS',
                'AD',
                'tone',
                'species',
                'clutter',
                'scene',
                'fd_m',
                'dof_mm',
                'bird_px',
                'area',
                'ext',
                'iso',
                'ev',
                'ttype',
                'pre_on',
                't0',
                'jay_watoff',
            ]
        ],
        left_on='B',
        right_index=True,
    )
    ph.to_csv(OUT + 'phase_metrics.csv', index=False)
    print(b.bset.value_counts())
    print(ph.groupby(['bset', 'phase']).size())


if __name__ == '__main__':
    main()
