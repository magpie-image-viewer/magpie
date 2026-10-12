# THROWAWAY spike code (RAW edge width, 2026-10-07). Not runtime. Reads RAW files read only.
"""Visibility images: for a zone the RAW luminance (gamma 1/2.2), the e2 accepted points coloured by sigma (left) and the e3
Defocus Map cells coloured by sigma (right). Zones: R52_9726, R52_1761, 4 dense-foliage reference tiles (the 4 evenly spaced
of the 40 ISO >= 1600 reference tiles with the most e2 candidates) and 2 flat-sky reference tiles (ISO >= 6400, the 2 evenly
spaced of the 20 with the fewest e2 candidates). Usage: vis_edge.py. Writes $EDGE_OUT/vis/*.png and vis.txt"""

import csv
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, '..', 'v3n'), os.path.join(HERE, '..'), os.path.join(HERE, '..', '..', '..')):
    sys.path.insert(0, p)
import matplotlib  # noqa: E402

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import edge as E  # noqa: E402

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
OUT = os.environ.get('EDGE_OUT', os.path.join(RN, 'edge'))
V3N = os.environ.get('V3N_OUT', os.path.join(RN, 'v3n'))
RAWS = os.environ.get('MAGPIE_RAWS', '.')
VMAX = 8.0  # colour scale top, sensor px


def pick_refs():
    fm = {r['rel']: r for r in csv.DictReader(open(os.path.join(V3N, 'ref_frames.csv')))}
    ed = {(r['rel'], r['cell']): r for r in csv.DictReader(open(os.path.join(OUT, 'ref_edge.csv')))}
    rows = [t for t in csv.DictReader(open(os.path.join(V3N, 'ref_tiles.csv'))) if (t['rel'], t['cell']) in ed]
    for t in rows:
        t['nc'] = float(ed[(t['rel'], t['cell'])]['e2_ncand'])
        t['iso'] = float(t['iso'])
    fol = sorted([t for t in rows if t['iso'] >= 1600], key=lambda t: -t['nc'])[:40]
    sky = sorted([t for t in rows if t['iso'] >= 6400], key=lambda t: t['nc'])[:20]
    f = [fol[i] for i in np.linspace(0, 39, 4).round().astype(int)]
    s = [sky[i] for i in np.linspace(0, 19, 2).round().astype(int)]
    out = []
    for kind, ts in (('foliage', f), ('sky', s)):
        for t in ts:
            out.append(
                (
                    kind + '_' + t['rel'].split('/')[-1][:-4] + '_c' + t['cell'],
                    fm[t['rel']]['path'],
                    tuple(int(t[k]) for k in ('x0', 'y0', 'x1', 'y1')),
                )
            )
    return out


def draw(name, path, box, txt):
    b = E.prepare_edge(path, box)
    o = E.e2_points(b)
    P = o['pts']
    acc = P[(P[:, 6] > 0) & (P[:, 3] >= E.K_DEFAULT)] if len(P) else P
    r3 = E.e3_measure(b)
    x0, y0, x1, y1 = [int(round(v)) for v in b['zone']]
    L = b['L'][y0:y1, x0:x1]
    g = np.clip(np.maximum(L, 0) / max(np.percentile(L, 99.5), 1e-6), 0, 1) ** (1 / 2.2)
    fig, ax = plt.subplots(1, 2, figsize=(14, 7))
    for a in ax:
        a.imshow(g, cmap='gray', extent=(x0, x1, y1, y0), interpolation='nearest')
        a.set_xticks([])
        a.set_yticks([])
    if len(acc):
        sc = ax[0].scatter(
            acc[:, 1], acc[:, 0], c=np.clip(acc[:, 2] * 2, 0, VMAX), s=18, cmap='turbo', vmin=0, vmax=VMAX
        )
        plt.colorbar(sc, ax=ax[0], fraction=0.04, label='sigma, sensor px')
    ax[0].set_title(f'e2: {len(acc)} accepted points (of {o["n_kept"]} kept, {o["n_cand"]} candidates)')
    sg = r3['sigma']
    n3 = 0
    if sg is not None:
        st = 4
        ci, cj = np.nonzero(np.isfinite(sg) & (sg > 0))
        cy_, cx_ = ci * st + st / 2, cj * st + st / 2
        m = (cx_ >= x0) & (cx_ < x1) & (cy_ >= y0) & (cy_ < y1)
        n3 = int(m.sum())
        if n3:
            sc = ax[1].scatter(
                cx_[m], cy_[m], c=np.clip(sg[ci[m], cj[m]], 0, VMAX), s=18, cmap='turbo', vmin=0, vmax=VMAX
            )
            plt.colorbar(sc, ax=ax[1], fraction=0.04, label='sigma, sensor px')
    ax[1].set_title(f'e3: {n3} Defocus Map cells, median {r3["med"]:.2f} px')
    fig.suptitle(name + ' box ' + ','.join(map(str, box)) + f' ISO {b["iso"]}')
    os.makedirs(os.path.join(OUT, 'vis'), exist_ok=True)
    fig.savefig(os.path.join(OUT, 'vis', name + '.png'), dpi=70)
    plt.close(fig)
    s2 = E.e2_summary(o)[6.0]
    line = f'{name}: ISO {b["iso"]:.0f} e2 accepted {s2[2]} median sigma {s2[0]:.2f} q25 {s2[1]:.2f} (sensor px), candidates {o["n_cand"]}; e3 cells {n3} median {r3["med"]:.2f} q25 {r3["q25"]:.2f}'
    print(line, flush=True)
    txt.append(line)


def main():
    zones = [
        ('R52_9726', os.path.join(RAWS, 'shoots', 'cam0929-card1', 'R52_9726.CR3'), (2304, 3116, 2560, 3372)),
        ('R52_1761', os.path.join(RAWS, 'shoots', 'park30sep', 'R52_1761.CR3'), (256, 2092, 512, 2348)),
    ] + pick_refs()
    txt = []
    for z in zones:
        draw(*z, txt)
    open(os.path.join(OUT, 'vis', 'vis.txt'), 'w').write('\n'.join(txt) + '\n')


if __name__ == '__main__':
    main()
