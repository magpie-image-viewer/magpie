"""What the AF box does at takeoff, t0 .. t0+14 (FIELD-PARK1-BOX.md §3).

usage: python3 bx_fate.py > fate.txt        -> box/fate_takeoffs.csv, box/fate_frames.csv

Sample (pre-declared in FIELD-PARK1-ANALYSIS.md §4.1 item 6 for the box endpoint): takeoff = yes, t0 >= 1,
af_on_bird_pre = yes (main stage-1 rater). Sensitivities: + takeoff = unclear with a t0; fly-only.
Main measure: the main rater's blind `box_on_bird` per frame: yes = 1; no / none = 0; unclear dropped.
Mechanism from the metadata, per frame after t0:
  disp_perch = distance of the box centre from its centre at t0-1, in units of the t0-1 box size (max side)
  stayed     single box with disp_perch <= 0.5 (box still at the perch position)
  moved      single box with disp_perch > 0.5
  multi      no subject box (orange points) or none
Fate at the first frame the rater calls not-on-bird (no/none):
  'multi'   the camera dropped the subject (no box)
  'perch'   box still within 0.5 box sizes of where it was at t0-1 (it stayed on the perch / freeze-like)
  'moved'   box moved away from the perch position but is not on the bird (jumped to something else, or trails)
  'followed' never off the bird within the rated window (censored at the burst end / t0+14)
Recovery = a later rated frame back on the bird after the first loss.
"""

import numpy as np, pandas as pd
from bx_load import OUT
from bx_stats import boot, mean_of, fmt

f = pd.read_pickle(OUT + 'frames_box2.pkl')
b = pd.read_csv(OUT + 'bursts_box.csv', index_col=0)


def prep(f, sample):
    t = f[f.B.isin(sample)].copy()
    ref = t[t.rel == -1].set_index('B')[['box_cx', 'box_cy', 'box_size', 'bs', 'af_boxes']]
    ref.columns = ['cx0', 'cy0', 's0', 'bs0', 'boxes0']
    t = t.join(ref, on='B')
    t['disp_perch'] = np.hypot(t.box_cx - t.cx0, t.box_cy - t.cy0) / t.s0
    t['bob'] = t.box_on_bird.map({'yes': 1, 'no': 0, 'none': 0})
    t['mech'] = np.where(~t.single, 'multi', np.where(t.disp_perch <= 0.5, 'stayed', 'moved'))
    return t


def fate(t):
    rows = []
    for B, g in t[(t.rel >= 0) & (t.rel <= 14)].groupby('B'):
        g = g.sort_values('rel')
        r = g[g.bob.notna()]
        off = r[r.bob == 0]
        d = dict(
            B=B, n_rated=len(r), share_on=r.bob.mean() if len(r) else np.nan, last_rel=g.rel.max(), onset_move=np.nan
        )
        if len(off):
            k = off.iloc[0]
            d['first_off'] = k.rel
            d['fate'] = (
                'multi'
                if (k.bs in ('multi', 'none') or k.box_on_bird == 'none')
                else ('perch' if k.disp_perch <= 0.5 else 'moved')
            )
            d['fate_same'] = bool(k.boxes0 == k.af_boxes)
            later = r[r.rel > k.rel]
            d['recovered'] = int((later.bob == 1).any())
            d['on_at_end'] = int(len(later) > 0 and later.bob.iloc[-1] == 1)
            d['kind_at_off'] = k.bs
        else:
            d['first_off'] = np.nan
            d['fate'] = 'followed'
            d['recovered'] = np.nan
            d['on_at_end'] = 1
            d['kind_at_off'] = None
            d['fate_same'] = False
        # onset of box motion: first rel >= -2 with disp_perch > 0.5 while still on bird (box follows)
        mv = g[(g.disp_perch > 0.5) & g.single]
        d['first_move'] = mv.rel.min() if len(mv) else np.nan
        d['frozen_any'] = int(g.frozen.sum() > 0)
        d['multi_any'] = int((~g.single).any())
        rows.append(d)
    return pd.DataFrame(rows).set_index('B')


def km(tk, col='first_off', end='last_rel'):
    """Kaplan-Meier of 'box still on the bird' vs rel frame; loss at first_off, censored at the last rated frame."""
    out = []
    S = 1.0
    for k in range(0, 15):
        at_risk = ((tk[col].isna() & (tk[end] >= k)) | (tk[col] >= k)).sum()
        ev = (tk[col] == k).sum()
        if at_risk:
            S *= 1 - ev / at_risk
        out.append((k, at_risk, ev, S))
    return pd.DataFrame(out, columns=['rel', 'at_risk', 'lost', 'S'])


def main():
    B_all = b[(b.bset == 'takeoff') & (b.t0 >= 1) & (b.pre_on == 'yes')].index
    t = prep(f, B_all)
    tk = fate(t).join(
        b[
            [
                'run',
                'set',
                'TS',
                'AD',
                'tone',
                'species',
                'clutter',
                'scene',
                'ttype',
                'fd_m',
                'dof_mm',
                'bird_px',
                'area',
                'ext',
                'iso',
                'ev',
                't0',
                'n',
                'block',
                'head_px',
                'body_px',
            ]
        ]
    )
    tk.to_csv(OUT + 'fate_takeoffs.csv')
    t.to_pickle(OUT + 'fate_frames.pkl')
    print('sample: takeoff = yes, t0 >= 1, af_on_bird_pre = yes: %d takeoffs, %d runs' % (len(tk), tk.run.nunique()))
    print(
        'rated frames t0..t0+14 with a yes/no/none call: %d (per takeoff median %d)'
        % (tk.n_rated.sum(), tk.n_rated.median())
    )
    print(
        '\n== per-frame box_on_bird (main rater) by rel frame, pooled over takeoffs; af_field mechanism of the not-on-bird frames'
    )
    r = t[(t.rel >= -2) & (t.rel <= 14)]
    tab = r.groupby('rel').agg(
        frames=('bob', 'count'),
        on=('bob', 'mean'),
        unclear=('box_on_bird', lambda v: (v == 'unclear').sum()),
        multi=('single', lambda v: (~v).mean()),
        head=('bs', lambda v: (v == 'head').mean()),
        frozen=('frozen', 'mean'),
    )
    off = r[r.bob == 0]
    tab = tab.join(pd.crosstab(off.rel, off.mech).add_prefix('off_'))
    print(tab.round(2).to_string())
    print('\n== Kaplan-Meier: box still on the bird (never lost since t0), by frame after t0 (33 ms per frame)')
    k = km(tk)
    print(k.round(3).to_string(index=False))
    med = k[k.S <= 0.5].rel.min()
    print('median first loss: frame %s after t0 (~%s ms)' % (med, None if pd.isna(med) else int(round(med * 33.3))))
    print('\n== fate at first loss')
    print(tk.fate.value_counts().to_string())
    print('share: ' + ', '.join('%s %.0f%%' % (kk, 100 * v) for kk, v in tk.fate.value_counts(normalize=True).items()))
    lost = tk[tk.fate != 'followed']
    print(
        'first loss frame (rel) median %.1f IQR %.1f-%.1f; at rel 0: %d, <= 2: %d of %d lost'
        % (
            lost.first_off.median(),
            lost.first_off.quantile(0.25),
            lost.first_off.quantile(0.75),
            (lost.first_off == 0).sum(),
            (lost.first_off <= 2).sum(),
            len(lost),
        )
    )
    print(
        'perch fate with box pixel-identical to t0-1: %d of %d'
        % (lost[lost.fate == 'perch'].fate_same.sum(), (lost.fate == 'perch').sum())
    )
    print(
        'recovered after first loss (a later rated frame on the bird): %d of %d (%.0f%%); on the bird at the last rated frame: %d'
        % (lost.recovered.sum(), len(lost), 100 * lost.recovered.mean(), lost.on_at_end.sum())
    )
    for fa in ['perch', 'moved', 'multi']:
        g = lost[lost.fate == fa]
        if len(g):
            print('   recovered | fate %-6s %d / %d' % (fa, g.recovered.sum(), len(g)))
    print('box class at the first-loss frame:', lost.kind_at_off.value_counts().to_dict())
    print('\n== per-takeoff share of rated frames t0..t0+14 with the box on the bird')
    print(
        'all: mean %s ; median %.2f'
        % (fmt(boot(tk.dropna(subset=['share_on']), mean_of('share_on')), pct=True), tk.share_on.median())
    )
    for c in ['ttype', 'tone', 'clutter', 'scene', 'set', 'area', 'ext']:
        print('  by %s:' % c, '; '.join('%s %.2f (n=%d)' % (kk, g.share_on.mean(), len(g)) for kk, g in tk.groupby(c)))
    print('\n== box starts to move with the bird: first frame with the box > 0.5 box sizes from its t0-1 position')
    fm = tk.first_move
    print(
        'takeoffs where the box moved within t0..t0+14: %d of %d; rel of first move: %s'
        % (fm.notna().sum(), len(tk), fm.value_counts().sort_index().to_dict())
    )
    fol = tk[(tk.fate == 'followed') | (tk.first_off >= 3)]
    print(
        'among takeoffs still on the bird at t0+2 (n=%d): first move at rel %s'
        % (len(fol), fol.first_move.value_counts().sort_index().to_dict())
    )
    # af_field frozen as a detector of 'box left behind'
    rr = t[(t.rel >= 0) & (t.rel <= 14) & t.bob.notna() & t.single]
    tp = ((rr.frozen == 1) & (rr.bob == 0)).sum()
    fp = ((rr.frozen == 1) & (rr.bob == 1)).sum()
    fn = ((rr.frozen == 0) & (rr.bob == 0)).sum()
    print(
        '\n== af_field frozen vs rater not-on-bird (single-box frames t0..t0+14): TP %d FP %d FN %d  precision %.2f recall %.2f'
        % (tp, fp, fn, tp / max(1, tp + fp), tp / max(1, tp + fn))
    )
    st = rr[rr.mech == 'stayed']
    print(
        'box within 0.5 sizes of the perch position (stayed) and rater on-bird share: %.2f (n=%d); moved: %.2f (n=%d)'
        % (st.bob.mean(), len(st), rr[rr.mech == 'moved'].bob.mean(), (rr.mech == 'moved').sum())
    )
    for kk in ['head', 'body']:
        g = rr[rr.bs == kk]
        print('  %s box frames: on bird %.2f (n=%d)' % (kk, g.bob.mean(), len(g)))
    # rater 'none' vs af_field multi agreement
    q = t[(t.rel >= -2) & (t.rel <= 14) & t.box_on_bird.notna()]
    print('\n== rater "none" vs metadata multi/none:')
    print(pd.crosstab(q.box_on_bird, q.bs))
    # sensitivity samples
    print('\n== sensitivities')
    for name, sel in [
        ('fly only', b[(b.bset == 'takeoff') & (b.t0 >= 1) & (b.pre_on == 'yes') & (b.ttype == 'fly')].index),
        ('hop only', b[(b.bset == 'takeoff') & (b.t0 >= 1) & (b.pre_on == 'yes') & (b.ttype == 'hop')].index),
        ('+ unclear with t0', b[(b.bset.isin(['takeoff', 'unclear'])) & (b.t0 >= 1) & (b.pre_on == 'yes')].index),
        ('all t0>=1 any pre', b[(b.bset == 'takeoff') & (b.t0 >= 1)].index),
    ]:
        tt = fate(prep(f, sel))
        kk = km(tt)
        print(
            '  %-18s n=%3d share_on %.2f  fate %s  S(5)=%.2f S(10)=%.2f S(14)=%.2f recovered %d/%d'
            % (
                name,
                len(tt),
                tt.share_on.mean(),
                tt.fate.value_counts().to_dict(),
                kk.S[5],
                kk.S[10],
                kk.S[14],
                tt[tt.fate != 'followed'].recovered.sum(),
                (tt.fate != 'followed').sum(),
            )
        )


if __name__ == '__main__':
    main()
