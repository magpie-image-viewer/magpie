import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pandas as pd, numpy as np, sys
from rev_edgefix import load as load_ef
from rev import load as load_orig, events

V = f'{PATHS.REPO}/analysis-scripts/field/val/'
rng = np.random.default_rng(3)


def withlens(b):
    df = load_ef(b) if b in ('batch10', 'batch11', 'batch12', 'batch13') else load_orig(b)
    fr = pd.read_csv(V + b + '/frames.csv', usecols=['file', 'fd_mm', 'fd_src'], low_memory=False)
    df = df.merge(fr, on='file', how='left')
    df = df.sort_values('ts').reset_index(drop=True)
    # lag (stills) and offset: lens reported at still i+L corresponds to image i ; fit within takeoff runs
    best = None
    for L in range(0, 5):
        sh = df.groupby('takeoff').fd_mm.shift(-L)
        ok = sh.notna() & (df.focus_state == 'ok') & df.z_focus_mm.notna() & (df.fd_src == '0x4058')
        c = np.corrcoef(sh[ok], df.z_focus_mm[ok])[0, 1]
        off = np.median(sh[ok] - df.z_focus_mm[ok])
        print(f'  {b} lag {L}: r {c:.3f} offset {off:.1f} n {ok.sum()}')
        if best is None or c > best[1]:
            best = (L, c, off)
    L, c, off = best
    df['z_lens'] = df.groupby('takeoff').fd_mm.shift(-L) - off
    return df, best


def metric(df, E):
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
            out.append(dict(takeoff=e.takeoff, AD=e.AD, fh=fh[w].mean()))
    M = pd.DataFrame(out)
    return M.groupby('takeoff').agg(AD=('AD', 'first'), fh=('fh', 'mean'))


for b in sys.argv[1:]:
    df, best = withlens(b)
    E = events(df)  # events use z_head + strip-based box filter as before
    T = metric(df, E)
    ads = sorted(T.AD.unique())
    s = ' '.join(f'AD{a:+d} {T[T.AD == a].fh.mean():6.1f} (n {int((T.AD == a).sum())})' for a in ads)
    if len(ads) >= 2:
        x = T[T.AD == ads[0]].fh.values
        y = T[T.AD == ads[-1]].fh.values
        d = y.mean() - x.mean()
        bs = [rng.choice(y, len(y)).mean() - rng.choice(x, len(x)).mean() for _ in range(4000)]
        s += f'   ({ads[-1]:+d})-({ads[0]:+d}) {d:+.1f} [{np.percentile(bs, 2.5):+.1f},{np.percentile(bs, 97.5):+.1f}]'
    print(b, 'LENS-trace post-near-turn lag (100-400 ms, mm, - = behind):', s)
