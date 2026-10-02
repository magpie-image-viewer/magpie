"""Re-read the focus position from the cached strip profiles with two alternative estimators and compare them
with af_bird's argmax reading.
  u_af  : af_bird focus_on_ruler, reproduced (3-bin box smooth, argmax, log-parabola)          -> z_af
  u_ff  : same, after dividing the profile by the strip's fixed per-bin texture gain (flat.py)  -> z_ff
  u_cen : centroid of the flat-fielded, smoothed profile over the contiguous region >= 70 % of
          (peak - median) around the peak                                                     -> z_cen
Depth via af_bird.screen_depth with the cached homography (read-only import of af_bird).
python3 refocus.py  -> refocus.pkl"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys

sys.path.insert(0, PATHS.REPO)
from core import af_bird
from lib import *

G = np.load(f'{W}/flat_gain_batch.npy', allow_pickle=True).item()


def est(u, v, gain=None, mode='argmax'):
    v = np.asarray(v, float)
    if gain is not None:
        v = v / gain
    if not np.isfinite(v).all() or v.max() <= 0:
        return np.nan, 'flat'
    s = np.convolve(v, np.ones(3) / 3, mode='same')
    s[0], s[-1] = s[1], s[-2]
    k = int(np.argmax(s))
    med = np.median(s)
    if s[k] < 1.4 * med:
        return np.nan, 'flat'
    st = 'edge' if (k == 0 or k >= len(s) - 2) else 'ok'
    if mode == 'argmax':
        if st == 'edge':
            return float(u[k]), st
        l0, l1, l2 = np.log(s[k - 1 : k + 2])
        den = l0 - 2 * l1 + l2
        off = 0.5 * (l0 - l2) / den if den < 0 else 0
        return float(u[k] + off * (u[1] - u[0])), st
    thr = med + 0.7 * (s[k] - med)
    a = k
    while a > 0 and s[a - 1] >= thr:
        a -= 1
    c = k
    while c < len(s) - 1 and s[c + 1] >= thr:
        c += 1
    w = s[a : c + 1] - thr
    uc = float((u[a : c + 1] * w).sum() / w.sum()) if w.sum() > 0 else float(u[k])
    if a == 0 or c >= len(s) - 2:
        st = 'edge'
    return uc, st


def main():
    out = []
    for b in BATCHES:
        cr = json.load(open(f'{R}cr3/{b}/{FN[b]}_cache.json'))
        for v in cr.values():
            if not v.get('_ruler') or v.get('status') != 'ok' or v.get('z_head_mm') is None:
                continue
            a = np.array(v['_ruler'], float)
            u, p = a[:, 0], a[:, 1]
            Z, _ = af_bird.screen_depth(
                np.array(v['_H']), v['img_w'], v['img_h'], float(v['fl']), v['_aspect'], af_bird.SCREEN_MM
            )
            yv = sum(af_bird.RULER) / 2
            row = dict(batch=b, file=v['file'])
            for nm, g, mode in (
                ('af', None, 'argmax'),
                ('ff', G[b], 'argmax'),
                ('cen', G[b], 'cen'),
                ('cen0', None, 'cen'),
            ):
                uu, st = est(u, p, g, mode)
                row['u_' + nm] = uu
                row['st_' + nm] = st
                row['z_' + nm] = Z(uu, yv) if np.isfinite(uu) else np.nan
            row['dzdu'] = Z(0.6, yv) - Z(0.5, yv)
            out.append(row)
    df = pd.DataFrame(out)
    df.to_pickle(f'{W}/refocus.pkl')
    return df


if __name__ == '__main__':
    df = main()
    S = pd.read_pickle(f'{W}/stills.pkl')
    m = S.merge(df, on=['batch', 'file'], how='left')
    ok = m[m.focus_state == 'ok']
    print(
        'sanity: |u_af - focus_u| max',
        np.nanmax(np.abs(ok.u_af - ok.focus_u)).round(4),
        ' |z_af - z_focus_mm| max',
        np.nanmax(np.abs(ok.z_af - ok.z_focus_mm)).round(2),
    )
    print('state agreement af vs csv:', (m.st_af.fillna('x') == m.focus_state.fillna('x')).mean().round(4))
    print(m.groupby('batch')[['st_af', 'st_ff', 'st_cen']].agg(lambda x: (x == 'ok').mean()).round(3))
