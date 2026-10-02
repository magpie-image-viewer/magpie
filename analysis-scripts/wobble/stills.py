"""Per-still feature table for all batches -> stills.pkl
Adds: camera-order index within takeoff, phase, strip-profile shape (from the af_bird cache), EXIF bin index,
EXIF bin predicted from the strip (per-batch fit), second-difference residuals, box state.
python3 stills.py"""

from lib import *

EDGES = [0.68, 0.70, 0.73, 0.76, 0.80, 0.83, 0.87, 0.92, 0.97, 1.02, 1.09, 1.16, 1.24, 1.33, 1.43]  # EXIF bin edges (m)


def prof_metrics(u, v):
    v = np.asarray(v, float)
    if not np.isfinite(v).all() or v.max() <= 0:
        return dict(p_prom=np.nan, p_2nd=np.nan, p_du2=np.nan, p_width=np.nan, p_level=np.nan)
    s = np.convolve(v, np.ones(3) / 3, mode='same')
    s[0], s[-1] = s[1], s[-2]
    k = int(np.argmax(s))
    med = np.median(s)
    loc = [i for i in range(1, len(s) - 1) if s[i] >= s[i - 1] and s[i] >= s[i + 1] and abs(i - k) > 6]
    j = max(loc, key=lambda i: s[i]) if loc else None
    half = med + 0.5 * (s[k] - med)
    a = k
    while a > 0 and s[a - 1] >= half:
        a -= 1
    c = k
    while c < len(s) - 1 and s[c + 1] >= half:
        c += 1
    return dict(
        p_prom=s[k] / med,
        p_2nd=(s[j] - med) / (s[k] - med) if j is not None and s[k] > med else np.nan,
        p_du2=(u[j] - u[k]) if j is not None else np.nan,
        p_width=c - a + 1,
        p_level=med,
    )


def build():
    out = []
    for b in BATCHES:
        df = load(b)
        df = df[df.takeoff.notna()].copy()
        ru = rulers(b)
        pm = pd.DataFrame([dict(file=f, **prof_metrics(*ru[f])) for f in df.file if f in ru]).drop_duplicates('file')
        df = df.merge(pm, on='file', how='left')
        df['fd_bin'] = np.searchsorted(EDGES, df.fd_lo.values + 1e-6) - 1
        ok = df[(df.focus_state == 'ok')]
        c = np.polyfit(ok.z_focus_mm, ok.fd_mid, 1)
        df['fd_pred'] = np.polyval(c, df.z_focus_mm) / 1000
        df['fd_pred_bin'] = np.searchsorted(EDGES, df.fd_pred.values) - 1
        df['fd_fit'] = str(c.round(4).tolist())
        df = df.sort_values(['tk', 'ts', 'file']).reset_index(drop=True)
        df['i'] = df.groupby('tk').cumcount()
        df['phase'] = np.where(df.t_ms < 0, 'perch', np.where(df.bird_in == 1, 'fly', 'out'))
        df['on'] = (df.af_overlap.fillna(0) >= 0.25) & (df.af_frozen != 1) & (df.af_mode == 'single')
        df['headbox'] = df.af_box_rel < 0.8
        out.append(df)
    S = pd.concat(out, ignore_index=True)
    S.to_pickle(f'{W}/stills.pkl')
    return S


if __name__ == '__main__':
    S = build()
    print(len(S), 'stills')
    print(S.groupby('batch').fd_fit.first())
    print(S.groupby(['batch', 'focus_state'], dropna=False)[['p_prom', 'p_2nd', 'p_width']].median().round(2))
    ok = S[S.focus_state == 'ok']
    print(
        'EXIF bin == strip-predicted bin (ok stills):',
        (ok.fd_bin == ok.fd_pred_bin).groupby(ok.batch).mean().round(3).to_dict(),
    )
    print(
        '|EXIF bin - predicted| <= 1:',
        ((ok.fd_bin - ok.fd_pred_bin).abs() <= 1).groupby(ok.batch).mean().round(3).to_dict(),
    )
