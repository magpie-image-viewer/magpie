# THROWAWAY spike (Content Map, round 2, 2026-10-17). Not runtime.
"""Side-by-side images (gamma-lifted G crop | same crop with the content map: green = content tile, red = no content, white
frame = the box) of (a) the graded-sharp 854-set frames the coverage rule withholds, (b) the burst frames 0016 and 0022 on the
camera AF box and on the tracked subject box / Subject-mode zone. Usage: images_r2.py -> img_r2_*.png in the scratch folder."""

import os
import pickle
import struct
import zlib

import env
import numpy as np

import cmap

SCR = env.SCR
MARGIN = 96  # window px around the box


def png(path, a):
    h, w = a.shape[:2]
    raw = b''.join(b'\x00' + a[i].tobytes() for i in range(h))

    def ch(t, d):
        c = struct.pack('>I', len(d)) + t + d
        return c + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)

    with open(path, 'wb') as fh:
        fh.write(
            b'\x89PNG\r\n\x1a\n'
            + ch(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + ch(b'IDAT', zlib.compress(raw, 6))
            + ch(b'IEND', b'')
        )


def render(ex, a, path):
    """crop of the box (+ margin) in half-resolution G, beside the same crop with the map overlay"""
    g = cmap.planes(ex['win'], tuple(ex['ph']), ex['black'], (ex['window'][0], ex['window'][1]))
    gg = 0.5 * (g[1] + g[2])
    bx0, by0, bx1, by1 = [int(v) // 2 for v in ex['box_in_win']]
    H, W = gg.shape
    cy0, cy1, cx0, cx1 = (
        max(0, by0 - MARGIN // 2),
        min(H, by1 + MARGIN // 2),
        max(0, bx0 - MARGIN // 2),
        min(W, bx1 + MARGIN // 2),
    )
    v = np.clip(gg / max(np.percentile(gg[cy0:cy1, cx0:cx1], 99.5), 1.0), 0, 1) ** (1 / 2.2)
    left = np.stack([(255 * v).astype(np.uint8)] * 3, -1)
    right = left.copy()
    c, snr = cmap.content(ex, a)
    T = cmap.CMAP_TILE
    if c is not None:
        for i in range(ex['ny']):
            for j in range(ex['nx']):
                y, x = ex['y0'] // 2 + i * T, ex['x0'] // 2 + j * T
                ch = 1 if c[i, j] else 0
                right[y : y + T, x : x + T, ch] = np.minimum(
                    255, right[y : y + T, x : x + T, ch].astype(int) + 90
                ).astype(np.uint8)
    for im in (left, right):
        im[by0, bx0:bx1] = 255
        im[by1 - 1, bx0:bx1] = 255
        im[by0:by1, bx0] = 255
        im[by0:by1, bx1 - 1] = 255
    out = np.concatenate(
        [left[cy0:cy1, cx0:cx1], np.full((cy1 - cy0, 8, 3), 255, np.uint8), right[cy0:cy1, cx0:cx1]], 1
    )
    s = max(1, int(np.ceil(out.shape[1] / 1800)))
    png(path, np.ascontiguousarray(out[::s, ::s]))
    return path, (0 if c is None else int(c.sum()), 0 if c is None else c.size)


if __name__ == '__main__':
    out = []
    r2 = pickle.load(open(os.path.join(SCR, 'r2_set.pkl'), 'rb'))
    res = {r['key']: r for r in pickle.load(open(os.path.join(SCR, 'extract_setwin.pkl'), 'rb'))}
    idx = [i for i in range(len(r2['path'])) if r2['nota'][i] and r2['grade'][i] == 'sharp']
    for n, i in enumerate(idx):
        p = r2['path'][i]
        out.append(
            (
                os.path.basename(str(p)),
                r2['share'][i],
                render(res[p]['ex'], r2['a'][i], os.path.join(SCR, 'img_r2_set_%d.png' % n)),
            )
        )
    bt = pickle.load(open(os.path.join(SCR, 'r2_burst_table.pkl'), 'rb'))
    bres = {r['key']: r for r in pickle.load(open(os.path.join(SCR, 'extract_burst.pkl'), 'rb'))}
    sres = {r['key']: r for r in pickle.load(open(os.path.join(SCR, 'extract_subj.pkl'), 'rb'))}
    for k in (16, 22):
        a = bt['Tc']['R52_%04d' % k]['a']
        out.append(
            ('cam %d' % k, 0, render(bres['R52_%04d' % k]['ex'], a, os.path.join(SCR, 'img_r2_cam_%04d.png' % k)))
        )
        for tag in ('sbox', 'zone'):
            r = sres.get((tag, k))
            if r and r.get('ex'):
                out.append((tag + ' %d' % k, 0, render(r['ex'], a, os.path.join(SCR, 'img_r2_%s_%04d.png' % (tag, k)))))
    for o in out:
        print(o)
