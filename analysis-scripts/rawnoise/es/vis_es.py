# research spike, throwaway (Edge Spread, 2026-10-07). Not runtime. Raw files are opened read only.
"""Side-by-side figures of the es reading on 854 graded zones: left the crop, right the crop with the accepted (valid) contours
drawn and labelled with their sigma (sensor px). Zones: 2 where es and v1 disagree most at ISO < 1600 (ranks within the ISO band),
2 at N >= 10 (largest es_dn vs v1 rank gap among detail zones), 2 thin-line zones (the sharpest contour fits the ridge model,
few valid contours) if any. Output: $ES_OUT/vis/*.png and vis.txt.  Usage: vis_es.py"""

import csv
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (
    HERE,
    os.path.join(HERE, '..'),
    os.path.join(HERE, '..', 'v3'),
    os.path.join(HERE, '..', 'v3n'),
    os.path.join(HERE, '..', '..', '..'),
):
    sys.path.insert(0, p)
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

import es as ES  # noqa: E402
import eval_es as EV  # noqa: E402
import rawdetail_v2 as R  # noqa: E402
import v3lib as L  # noqa: E402

OUT = EV.OUT


def pick_zones():
    """-> list of (tag, row index in D) and the joined data"""
    D = L.load854()
    rows = {r['path']: r for r in EV.csvrows(os.path.join(OUT, 'feat854_es.csv'))}
    keep = np.array([p in rows for p in D['path']])
    for k in list(D):
        if isinstance(D[k], np.ndarray) and len(D[k]) == len(keep):
            D[k] = D[k][keep]
    T = EV.pack([rows[p] for p in D['path']])
    s0 = EV.s0_table([T])
    Rd = EV.readings(T, s0)
    iso = D['iso']
    N = T['fnum']

    def band_rank(x, m):
        r = np.full(len(x), np.nan)
        s = x[m]
        r[m] = [L.rank_in(s, v) for v in x[m]]
        return r

    v1 = D['lum_r2post']
    out = []
    lo = iso < 1600
    es = np.where(np.isfinite(Rd['es']), Rd['es'], np.nanmin(Rd['es']) - 1.0)
    rk_e, rk_v = band_rank(es, lo), band_rank(v1, lo)
    d = np.where(lo & (T['es_state'] == 'detail'), np.abs(rk_e - rk_v), -1)
    for i in np.argsort(-d)[:2]:
        out.append(('disagree_lt1600', i))
    hi = N >= 10
    est = np.where(np.isfinite(Rd['es_dn']), Rd['es_dn'], np.nanmin(Rd['es_dn']) - 1.0)
    rk_e2, rk_v2 = band_rank(est, hi), band_rank(v1, hi)
    d2 = np.where(hi & (T['es_state'] == 'detail'), np.abs(rk_e2 - rk_v2), -1)
    for i in np.argsort(-d2)[:2]:
        out.append(('f10plus', i))
    line = (np.array([r.get('es_model') for r in T['rows']]) == 'line') & (T['es_state'] == 'detail')
    nval = col_int(T['rows'], 'es_n_valid')
    cand = np.nonzero(line & (nval <= 3))[0]
    cand = cand[np.argsort(-col_f(T['rows'], 'es_tmax')[cand])][:2]
    for i in cand:
        out.append(('thin_line', i))
    return out, D, T, Rd, rk_e, rk_v, rk_e2, rk_v2


def col_int(rows, k):
    return np.array([int(float(r.get(k) or 0)) for r in rows])


def col_f(rows, k):
    return np.array([float(r.get(k) or 0) for r in rows])


def draw(tag, i, D, T, Rd, rk_pair, ax_pair):
    path = str(D['path'][i])
    mr = {r['path']: r for r in EV.csvrows(os.path.join(EV.RN, 'merged854', 'merged_v2.csv'))}[path]
    box = tuple(int(float(mr[k])) for k in ('x0', 'y0', 'x1', 'y1'))
    b = R.prepare(path, box)
    offs = R.plane_offsets(b['ph'], b['origin'])
    pl, _ = R.split(b['win'], offs, b['black'])
    a = b.get('a_frame')
    zone = ES.window_zone(b)
    r = ES.edge_spread(pl, offs, float(a), list(b['obv']), zone, False)
    Lm = 0.5 * (pl[1] + pl[2])
    z = [2 * v for v in zone]  # sensor px in the window
    x0, y0, x1, y1 = [int(round(v / 2)) for v in z]
    crop = Lm[y0:y1, x0:x1]
    lo_, hi_ = np.percentile(crop, [1, 99.5])
    img = np.clip((Lm - lo_) / max(hi_ - lo_, 1e-6), 0, 1) ** 0.7
    ext = (0, Lm.shape[1] * 2, Lm.shape[0] * 2, 0)
    for k, ax in enumerate(ax_pair):
        ax.imshow(img, cmap='gray', extent=ext, interpolation='nearest')
        ax.set_xlim(z[0], z[2])
        ax.set_ylim(z[3], z[1])
        ax.set_xticks([])
        ax.set_yticks([])
    ok = [c for c in r['items'] if c['valid']]
    ax = ax_pair[1]
    cm = plt.get_cmap('turbo')
    for c in ok:
        col = cm(np.clip((np.log2(c['sigma']) + 0.5) / 4.0, 0, 1))
        ax.scatter(c['pos'][:, 1], c['pos'][:, 0], s=3, color=col, linewidths=0)
        ax.text(
            c['pos'][:, 1].mean(),
            c['pos'][:, 0].mean(),
            '%.2f' % c['sigma'],
            color=col,
            fontsize=6,
            ha='center',
            bbox=dict(facecolor='black', alpha=0.45, pad=0.5, linewidth=0),
        )
    if r['state'] == 'detail':
        sg = '%.2f px' % r['sigma']
    else:
        sg = r['state']
    base = os.path.basename(path)
    info = (
        f'{tag}  {base}  grade {D["grade"][i]}  ISO {int(D["iso"][i])}  N {T["fnum"][i]:.1f}\n'
        f'es sigma {sg} (sd {r["sd_log2"]:.2f} log2), {len(ok)} accepted of {r["n_items"]} contours; rank es {rk_pair[0]:.2f}  v1 {rk_pair[1]:.2f}'
    )
    return info, base


def main():
    sel, D, T, Rd, rk_e, rk_v, rk_e2, rk_v2 = pick_zones()
    os.makedirs(os.path.join(OUT, 'vis'), exist_ok=True)
    lines = []
    for n, (tag, i) in enumerate(sel):
        fig, axs = plt.subplots(1, 2, figsize=(14, 7.6))
        rp = (rk_e[i], rk_v[i]) if tag == 'disagree_lt1600' else (rk_e2[i], rk_v2[i])
        info, base = draw(tag, i, D, T, Rd, rp, axs)
        fig.suptitle(info, fontsize=10)
        fig.tight_layout()
        dst = os.path.join(OUT, 'vis', f'{n + 1}_{tag}_{base[:-4]}.png')
        fig.savefig(dst, dpi=110)
        plt.close(fig)
        lines.append(dst + '  ' + info.replace('\n', ' | '))
        print(lines[-1], flush=True)
    open(os.path.join(OUT, 'vis', 'vis.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
