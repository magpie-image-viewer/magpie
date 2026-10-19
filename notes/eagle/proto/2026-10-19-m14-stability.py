#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-19). merged14 advisory question: do Green Detail / Burst Octaves earn their
# keep on field bursts only where the content is static (a perched bird)?
"""Content Stability of a pair-crop burst, label free: the registered 480 px crops of the embedded JPEG (the crop the owner
judged), reduced to an 8x8-px block mean (60 x 60) so that a focus change barely moves them (a disc of a few px is a low
pass far above the block scale), high-passed against a 5-block box mean (the shape, not the exposure), then the
normalised cross-correlation of every frame with the burst's median crop. A perched or still subject keeps NCC near 1; a
wing beat, a head turn or a subject that moves in depth drops it. Also writes a contact sheet per burst (PNG) for an
agent look; the look is an AGENT label, never the owner's.

usage: m14-stability.py --scores shrink.json --set NAME --root [SET=]DIR ... --out stability.json [--sheets DIR]"""

import argparse
import json
import os
import sys

import numpy as np

REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
import validate as V  # noqa: E402


def crop_grey(path, x0, y0, side, dy, dx):
    """the registered pair crop of one frame from its embedded JPEG, uint8 (side x side), or None"""
    from field import pairscore, tjdec

    _row, jpg, _af, (cl, ct) = pairscore.frame_row(path)
    sx, sy = x0 + 2 * int(dx) - cl, y0 + 2 * int(dy) - ct
    W, H, _ = tjdec.header(jpg)
    if sx < 0 or sy < 0 or sx + side > W or sy + side > H:
        return None
    return tjdec.decode_gray(jpg, (sx, sy, sx + side, sy + side))


def write_png(path, g):
    """8-bit grey PNG from a uint8 array (stdlib zlib, no dependency)"""
    import struct
    import zlib

    g = np.ascontiguousarray(g, np.uint8)
    raw = b''.join(b'\x00' + g[i].tobytes() for i in range(g.shape[0]))

    def chunk(t, d):
        c = struct.pack('>I', len(d)) + t + d
        return c + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)

    hdr = struct.pack('>IIBBBBB', g.shape[1], g.shape[0], 8, 0, 0, 0, 0)
    with open(path, 'wb') as f:
        f.write(
            b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', hdr) + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b'')
        )


def shape(g, b=8, k=5):
    h, w = (g.shape[0] // b) * b, (g.shape[1] // b) * b
    m = g[:h, :w].astype(float).reshape(h // b, b, w // b, b).mean(axis=(1, 3))
    pad = np.pad(m, k // 2, mode='edge')
    box = np.zeros_like(m)
    for i in range(k):
        for j in range(k):
            box += pad[i : i + m.shape[0], j : j + m.shape[1]]
    hp = m - box / (k * k)
    return (hp - hp.mean()) / (hp.std() + 1e-9)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--set', action='append', required=True)
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--sheets')
    a = ap.parse_args()
    cache = json.load(open(a.scores))
    res = json.load(open(a.out)) if os.path.isfile(a.out) else {}
    for ck, e in cache.items():
        sname, key, crop = ck.split('|')
        if sname not in a.set or ck in res:
            continue
        x0, y0, side = (int(v) for v in crop.split(','))
        crops = []
        for n, fr in zip(e['names'], e['frames']):
            p = V.find(a.root, key, n, sname)
            g = None
            if p is not None:
                try:
                    g = crop_grey(p, x0, y0, side, *fr['reg'])
                except Exception:
                    g = None
            crops.append(g)
        ok = [k for k, g in enumerate(crops) if g is not None]
        if len(ok) < 2:
            continue
        S = np.array([shape(crops[k]) for k in ok])
        ref = np.median(S, axis=0)
        ref = (ref - ref.mean()) / (ref.std() + 1e-9)
        ncc = [float((s * ref).mean()) for s in S]
        res[ck] = dict(ncc={e['names'][k]: v for k, v in zip(ok, ncc)}, median=float(np.median(ncc)))
        print(f'{ck}: median NCC {res[ck]["median"]:.3f}, min {min(ncc):.3f}', flush=True)
        if a.sheets:  # one row of 160 px thumbnails per burst, in frame order
            th = [crops[k][::3, ::3][:160, :160] for k in ok]
            sheet = np.concatenate([np.pad(t, ((0, 160 - t.shape[0]), (0, 164 - t.shape[1]))) for t in th], axis=1)
            os.makedirs(a.sheets, exist_ok=True)
            write_png(os.path.join(a.sheets, ck.replace('|', '_').replace('/', '_').replace(',', '-') + '.png'), sheet)
    with open(a.out, 'w') as f:
        json.dump(res, f, indent=1)


if __name__ == '__main__':
    main()
