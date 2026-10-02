import pandas as pd, numpy as np, sys
from rev_edgefix import load, events

rng = np.random.default_rng(7)


def metrics(b):
    df = load(b)
    E = events(df)
    fl = df[(df.t_ms >= 0) & (df.bird_in == 1)]
    g2 = dict(tuple(fl.groupby('takeoff')))
    out = []
    for _, e in E[E.kind == 'near'].iterrows():
        g = g2[e.takeoff]
        g = g[np.r_[True, np.diff(g.t_ms.values) > 0]]
        dt = g.t_ms.values - e.t_turn
        on = ((g.af_overlap >= 0.25) & (g.af_frozen != 1) & (g.focus_state.isin(['ok', 'edge']))).values
        fb = (g.z_focus_mm - g.z_box_mm).values
        fh = (g.z_focus_mm - g.z_head_mm).values
        m = lambda a, lo, hi: (
            np.nanmean(a[on & (dt >= lo) & (dt < hi)]) if (on & (dt >= lo) & (dt < hi)).any() else np.nan
        )
        out.append(
            dict(
                takeoff=e.takeoff,
                AD=e.AD,
                scen=e.scen,
                fb_pre=m(fb, -100, 0),
                fb_0_300=m(fb, 0, 300),
                fh_100_400=m(fh, 100, 400),
                vpre=e.vpre,
                zh=e.zh,
            )
        )
    return pd.DataFrame(out)


for b in sys.argv[1:]:
    M = metrics(b)
    T = M.groupby('takeoff').agg(
        AD=('AD', 'first'), **{c: (c, 'mean') for c in ['fb_pre', 'fb_0_300', 'fh_100_400', 'vpre', 'zh']}
    )
    ads = sorted(T.AD.unique())
    print(
        b,
        'near turns',
        len(M),
        'takeoffs',
        T.groupby('AD').size().to_dict(),
        'vpre',
        T.groupby('AD').vpre.median().round(0).to_dict(),
        'zh',
        T.groupby('AD').zh.median().round(0).to_dict(),
    )
    for c in ['fb_pre', 'fb_0_300', 'fh_100_400']:
        s = ' '.join(f'AD{a:+d} {T[T.AD == a][c].mean():6.1f}' for a in ads)
        if len(ads) >= 2:
            a0, a1 = ads[0], ads[-1]
            x = T[T.AD == a0][c].dropna().values
            y = T[T.AD == a1][c].dropna().values
            d = y.mean() - x.mean()
            bs = [rng.choice(y, len(y)).mean() - rng.choice(x, len(x)).mean() for _ in range(4000)]
            s += f'   ({a1:+d})-({a0:+d}) {d:+6.1f} [{np.percentile(bs, 2.5):+.1f},{np.percentile(bs, 97.5):+.1f}]'
        print('  ', f'{c:11s}', s)
