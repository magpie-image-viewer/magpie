#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Canon's JPEG quantisation: read the DQT tables of embedded JPEGs.
"""Reads the quantisation tables (DQT) and the sampling factors (SOF) of the full-size JPEG embedded in CR3 files (or of a
plain .JPG), and fits the IJG quality of each table.

IJG (libjpeg) scaling: S = 5000 / Q for Q < 50, else 200 - 2 Q; q = clamp(floor((T_std * S + 50) / 100), 1, 255), with T_std the
Annex K table (luma or chroma). The fit is the Q with the least sum |q - q_canon| over the 64 entries; 'exact' when that sum
is 0. ImageMagick's identify uses a sum/hash lookup on the same scaling; for a table that is exactly IJG at Q it returns Q.

The table is read in zigzag order from the file and returned in natural (row-major, 8 x 8) order.
usage: oj-dqt.py FILE ... [--json out.json]   (files are opened read only)"""

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)

# Annex K standard tables, natural order
STD_LUMA = np.array(
    [
        [16, 11, 10, 16, 24, 40, 51, 61],
        [12, 12, 14, 19, 26, 58, 60, 55],
        [14, 13, 16, 24, 40, 57, 69, 56],
        [14, 17, 22, 29, 51, 87, 80, 62],
        [18, 22, 37, 56, 68, 109, 103, 77],
        [24, 35, 55, 64, 81, 104, 113, 92],
        [49, 64, 78, 87, 103, 121, 120, 101],
        [72, 92, 95, 98, 112, 100, 103, 99],
    ]
)
STD_CHROMA = np.full((8, 8), 99)
STD_CHROMA[:4, :4] = [[17, 18, 24, 47], [18, 21, 26, 66], [24, 26, 56, 99], [47, 66, 99, 99]]

ZIGZAG = np.array(
    [
        0,
        1,
        8,
        16,
        9,
        2,
        3,
        10,
        17,
        24,
        32,
        25,
        18,
        11,
        4,
        5,
        12,
        19,
        26,
        33,
        40,
        48,
        41,
        34,
        27,
        20,
        13,
        6,
        7,
        14,
        21,
        28,
    ]
    + [
        35,
        42,
        49,
        56,
        57,
        50,
        43,
        36,
        29,
        22,
        15,
        23,
        30,
        37,
        44,
        51,
        58,
        59,
        52,
        45,
        38,
        31,
        39,
        46,
        53,
        60,
        61,
        54,
        47,
        55,
        62,
        63,
    ]
)


def ijg_table(std, q):
    """the IJG-scaled table at quality q (1..100), natural order"""
    s = 5000 // q if q < 50 else 200 - 2 * q
    return np.clip((std * s + 50) // 100, 1, 255)


def fit_quality(tab, std):
    """(best Q, sum |error| at Q, max |error| at Q)"""
    errs = [(int(np.abs(ijg_table(std, q) - tab).sum()), q) for q in range(1, 101)]
    e, q = min(errs)
    return q, e, int(np.abs(ijg_table(std, q) - tab).max())


def parse_jpeg(b):
    """dict(tables={id: 8x8 natural}, sof=[(comp id, h, v, tq)], w, h) from JPEG bytes; stops at SOS"""
    assert b[:2] == b'\xff\xd8', 'not a JPEG'
    i, out = 2, dict(tables={}, sof=None)
    while i < len(b):
        if b[i] != 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        L = int.from_bytes(b[i + 2 : i + 4], 'big')
        seg = b[i + 4 : i + 2 + L]
        if m == 0xDB:
            j = 0
            while j < len(seg):
                pq, tq = seg[j] >> 4, seg[j] & 15
                n = 128 if pq else 64
                vals = seg[j + 1 : j + 1 + n]
                v = np.frombuffer(vals, '>u2' if pq else 'u1').astype(int)
                nat = np.zeros(64, int)
                nat[ZIGZAG] = v
                out['tables'][tq] = nat.reshape(8, 8)
                j += 1 + n
        elif m in (0xC0, 0xC1, 0xC2):
            out['h'], out['w'] = int.from_bytes(seg[1:3], 'big'), int.from_bytes(seg[3:5], 'big')
            nc = seg[5]
            out['sof'] = [(seg[6 + 3 * k], seg[7 + 3 * k] >> 4, seg[7 + 3 * k] & 15, seg[8 + 3 * k]) for k in range(nc)]
            out['progressive'] = m == 0xC2
        elif m == 0xDA:
            break
        i += 2 + L
    return out


def embedded_jpeg(path):
    from field import fastframe

    _e, _head, jpg = fastframe._meta(path, os.path.basename(path), False)
    return bytes(jpg)


def describe(path):
    b = open(path, 'rb').read() if path.lower().endswith(('.jpg', '.jpeg')) else embedded_jpeg(path)
    p = parse_jpeg(b)
    sof = p['sof']
    hmax = max(c[1] for c in sof)
    vmax = max(c[2] for c in sof)
    samp = {(2, 1): '4:2:2', (2, 2): '4:2:0', (1, 1): '4:4:4'}.get((hmax, vmax), f'{hmax}x{vmax}')
    luma_t = p['tables'][sof[0][3]]
    chroma_t = p['tables'].get(sof[1][3]) if len(sof) > 1 else None
    rec = dict(
        file=os.path.basename(path),
        w=p['w'],
        h=p['h'],
        sampling=samp,
        sof=sof,
        luma=luma_t.tolist(),
        chroma=None if chroma_t is None else chroma_t.tolist(),
        q_luma=fit_quality(luma_t, STD_LUMA),
        q_chroma=None if chroma_t is None else fit_quality(chroma_t, STD_CHROMA),
        progressive=p.get('progressive'),
        nbytes=len(b),
    )
    return rec


def _h(t):
    import hashlib

    return hashlib.md5(str(t).encode()).hexdigest()[:6]


def main():
    args = [x for x in sys.argv[1:] if not x.startswith('--')]
    out = None
    if '--json' in sys.argv:
        out = sys.argv[sys.argv.index('--json') + 1]
        args = [x for x in args if x != out]
    recs = []
    for f in args:
        try:
            r = describe(f)
        except Exception as e:
            print(f, 'error', repr(e))
            continue
        recs.append(r)
        print(
            f"{r['file']}: {r['w']}x{r['h']} {r['sampling']} luma Q{r['q_luma']} chroma Q{r['q_chroma']} "
            f"lumaDC {r['luma'][0][0]} hash {_h(r['luma'])}/{_h(r['chroma'])}",
            flush=True,
        )
    if out:
        json.dump(recs, open(out, 'w'), indent=1)


if __name__ == '__main__':
    main()
