import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pandas as pd, numpy as np, sys

R = f'{PATHS.REPO}/'


def load(b):
    df = pd.read_csv(R + f'cr3/{b}/bird_edgefix_frames.csv', low_memory=False)
    df = df[(df.status == 'ok') & (df.code_fmt == 5)].copy()
    df['ts'] = pd.to_datetime(df.time.str.slice(0, 22), format='%Y:%m:%d %H:%M:%S.%f')
    df = df.sort_values('ts')
    df['batch'] = b
    return df


def events(df, prom=40, win=300):
    out = []
    fl = df[(df.t_ms >= 0) & (df.bird_in == 1)]
    for tk, g in fl.groupby('takeoff'):
        g = g[np.r_[True, np.diff(g.t_ms.values) > 0]]
        if len(g) < 12:
            continue
        t = g.t_ms.values.astype(float)
        zh = g.z_head_mm.values.astype(float)
        zf = np.where(np.isin(g.focus_state.values, ['ok', 'edge']), g.z_focus_mm.values, np.nan).astype(float)
        on = (g.af_overlap.values >= 0.25) & (g.af_frozen.values != 1) & (g.af_mode.values == 'single')
        for i in range(2, len(g) - 2):
            for sgn in (+1, -1):  # +1: near-side turn (local min z), -1 far-side (local max)
                s = sgn * zh
                lo = (t >= t[i] - win) & (t < t[i])
                hi = (t > t[i]) & (t <= t[i] + win)
                if lo.sum() < 4 or hi.sum() < 4:
                    continue
                if not (s[i] <= s[lo].min() and s[i] <= s[hi].min()):
                    continue
                if s[lo].max() - s[i] < prom or s[hi].max() - s[i] < prom:
                    continue
                # window for lens metrics
                w = (t >= t[i] - 100) & (t <= t[i] + 400)
                if on[w].mean() < 0.8 or np.isfinite(zf[w]).sum() < 8:
                    continue
                # overshoot: how far the lens went past the turning point (+ = past it)
                ov = np.nanmax(sgn * (zh[i] - zf[w]))
                post = (t > t[i] + 100) & (t <= t[i] + 400) & on
                e_post = np.nanmean(sgn * (zf[post] - zh[post]))  # + = lens ahead along new travel, - = behind
                e_min = np.nanmin(sgn * (zf[post] - zh[post])) if post.any() else np.nan
                pre = (t >= t[i] - 150) & (t < t[i])
                vpre = abs(np.polyfit(t[pre] / 1000, zh[pre], 1)[0]) if pre.sum() >= 3 else np.nan
                pst = (t > t[i]) & (t <= t[i] + 150)
                vpst = abs(np.polyfit(t[pst] / 1000, zh[pst], 1)[0]) if pst.sum() >= 3 else np.nan
                e_turn = np.nanmean(
                    sgn * (zf[(t >= t[i] - 100) & (t < t[i])] - zh[(t >= t[i] - 100) & (t < t[i])])
                )  # lens vs head just before
                out.append(
                    dict(
                        batch=g.batch.iloc[0],
                        takeoff=tk,
                        file0=g.file.iloc[0],
                        scen=g.scen.iloc[0],
                        AD=g.AFAccelDecelTracking.iloc[0],
                        t_turn=t[i],
                        kind='near' if sgn > 0 else 'far',
                        ov=ov,
                        e_post=e_post,
                        e_min=e_min,
                        vpre=vpre,
                        vpst=vpst,
                        e_pre=e_turn,
                        zh=zh[i],
                        ts=g.ts.iloc[0],
                    )
                )
    return pd.DataFrame(out)


if __name__ == '__main__':
    E = pd.concat([events(load(b)) for b in sys.argv[1:]])
    E.to_pickle('rev_' + '_'.join(sys.argv[1:]) + '.pkl')
    pd.set_option('display.width', 200)
    print(
        E.groupby(['batch', 'kind', 'AD'])
        .agg(
            n=('ov', 'size'),
            tk=('takeoff', 'nunique'),
            ov=('ov', 'median'),
            e_post=('e_post', 'median'),
            e_min=('e_min', 'median'),
            vpre=('vpre', 'median'),
            vpst=('vpst', 'median'),
        )
        .round(1)
    )
