# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime. Uses matplotlib/PIL only for the picture.
"""Side-by-side crops of flat-background border tiles (FB: pick 1, J tile rank >= 0.67, v1 and v2 tile ranks < 0.3; step2b).
Left: the JPEG luma of the tile box. Right: the RAW green plane mean (G1 + G2) / 2 of the same window with the edge
points of the edge-width measure (v3feat.edge_measure) overlaid, title = median 10-90 % width in sensor px. Up to 12 tiles,
spread over the FB list (every k-th). Usage: crops.py [n]. Writes $V3_OUT/crops/fb_<k>.png."""

import os
import sys

import numpy as np

import feat_tiles as FT
import v3lib as L

N = int(sys.argv[1]) if len(sys.argv) > 1 else 12


def main():
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from field import cppbox, rawcrop, rawfeat_cpp, tjdec
    import rawdetail_v2 as R
    import v3feat as V

    z = np.load(os.path.join(L.V3, 'step2b_ranks.npz'), allow_pickle=True)
    FB, rels = z['FB'], z['rel']
    T = L.loadtiles()
    idx = np.where(FB)[0]
    idx = idx[np.linspace(0, len(idx) - 1, min(N, len(idx))).round().astype(int)]
    os.makedirs(os.path.join(L.V3, 'crops'), exist_ok=True)
    M = FT.measurer()
    picks = {r['rel']: r for r in FT.load_picks()}
    for k, i in enumerate(idx):
        rel = str(rels[i])
        r = picks[rel]
        it = M.items[rel]
        p = M.prep(rel)
        b = p['bundle']
        box = M.box_around(rel, FT.fnum(r['pt_x']), FT.fnum(r['pt_y']), int(float(r['pt_size'])))
        crop = cppbox.jpeg_luma_u8(p['jpg'], box)
        if crop is None:
            crop = tjdec.decode_gray(p['jpg'], box)
        (sx0, sy0, sx1, sy1), _ = rawfeat_cpp.box_window(
            box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1]
        )
        win = np.ascontiguousarray(rawcrop.sensor(p['path'], sx0, sy0, sx1, sy1))
        offs = R.plane_offsets(b['ph'], (sx0, sy0))
        pl, _m = R.split(win, offs, b['black'])
        obv = list(b['obv'])
        a = float(T['rows'][i].get('v2_a_used') or 'nan')
        ed = V.edge_measure(pl[1], pl[2], a, obv[1], obv[2], want_edges=True)
        g = (pl[1] + pl[2]) * 0.5
        lo, hi = np.percentile(g, [1, 99])
        fig, ax = plt.subplots(1, 2, figsize=(10, 5))
        ax[0].imshow(crop, cmap='gray', vmin=0, vmax=255)
        ax[0].set_title(f'JPEG luma, box {box[2] - box[0]}x{box[3] - box[1]} px, ISO {int(it["iso"])}')
        ax[1].imshow(g, cmap='gray', vmin=lo, vmax=hi)
        pts = ed.get('edges') or []
        if pts:
            ax[1].scatter(
                [e['x'] for e in pts],
                [e['y'] for e in pts],
                s=8,
                c=[e['w'] for e in pts],
                cmap='autumn',
                vmin=2,
                vmax=14,
            )
        ax[1].set_title(
            f'RAW green plane, edge points (colour = width), median width {ed["ed_w_med"]:.1f} px, n {ed["ed_n_fit"]}'
        )
        for x in ax:
            x.axis('off')
        fig.suptitle(
            f'FB tile {k}: J rank {T["tile_rank_j"][i]:.2f}, v1 {T["tile_rank_v1"][i]:.2f}, v2 {T["tile_rank_v2"][i]:.2f}, pick {int(T["pick"][i])}',
            fontsize=9,
        )
        fig.tight_layout()
        fig.savefig(os.path.join(L.V3, 'crops', f'fb_{k:02d}.png'), dpi=80)
        plt.close(fig)
        print('wrote', k, rel, flush=True)


if __name__ == '__main__':
    main()
