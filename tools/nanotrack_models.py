#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fetch the two NanoTrack models the Nano Tracker (field/nanotrack.py) loads.

    python tools/nanotrack_models.py --out <model folder>

<model folder> is the folder field/paths.models() resolves (MAGPIE_MODELS, or $MAGPIE_DATA/_models).

  nanotrack_backbone.onnx   MobileNetV3 trunk, 1.4 MB
  nanotrack_head.onnx       depthwise cross-correlation head, 0.4 MB

Both are NanoTrackV3 from HonglinChu/SiamTrackers (NanoTrack/models/nanotrackv3), downloaded at a fixed commit
and checked against a SHA-256. The published backbone has the 255 x 255 search size fixed in its input shape,
but the tracker also feeds it the 127 x 127 template crop: this script rewrites the two spatial input dims to
symbolic ones (a byte-level edit of the ONNX protobuf; the weights and the graph are not touched) and drops the
stored intermediate shapes. Needs only the standard library.

Licence: the code of SiamTrackers is Apache-2.0 (NanoTrack/LICENSE). The weights come with no licence text of
their own. The training configuration in the repository lists GOT-10k, LaSOT, YouTube-BB, ImageNet VID / DET
and COCO, whose terms are research / non-commercial in part, so treat the weights as not cleared for
commercial use.

Existing output files are kept (delete them to fetch again).
"""

import argparse
import hashlib
import os
import sys
import urllib.request

COMMIT = '248663fde6bf7c40190cf10ee396d5662919ecd3'
BASE = f'https://raw.githubusercontent.com/HonglinChu/SiamTrackers/{COMMIT}/NanoTrack/models/nanotrackv3/'
# output name: (file in the repository, SHA-256 of the download)
FILES = {
    'nanotrack_backbone.onnx': (
        'nanotrack_backbone.onnx',
        '50be1320abf9384fd3479ea829f95e244cf3f3838190c5ab60c750fb8c1ce828',
    ),
    'nanotrack_head.onnx': ('nanotrack_head.onnx', '75357903be3f4817c965af16cb5a11fd32b1467f597a408405a98635ac63f61d'),
}


# ---- a minimal protobuf reader / writer (wire format only), enough to edit the ONNX graph's input shape ----
def rv(b, i):
    x = 0
    s = 0
    while True:
        c = b[i]
        i += 1
        x |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return x, i


def wv(x):
    o = bytearray()
    while True:
        c = x & 0x7F
        x >>= 7
        if x:
            o.append(c | 0x80)
        else:
            o.append(c)
            return bytes(o)


def parse(b):
    i = 0
    out = []
    while i < len(b):
        k, i = rv(b, i)
        f, t = k >> 3, k & 7
        if t == 0:
            v, i = rv(b, i)
        elif t == 2:
            l, i = rv(b, i)
            v = b[i : i + l]
            i += l
        elif t == 1:
            v = b[i : i + 8]
            i += 8
        elif t == 5:
            v = b[i : i + 4]
            i += 4
        else:
            raise ValueError(t)
        out.append((f, t, v))
    return out


def enc(fs):
    o = bytearray()
    for f, t, v in fs:
        o += wv(f << 3 | t)
        if t == 0:
            o += wv(v)
        elif t == 2:
            o += wv(len(v)) + v
        else:
            o += v
    return bytes(o)


def dyn_input(b):
    """the ONNX bytes b with the backbone input's H and W symbolic and value_info dropped"""
    m = parse(b)
    nm = []
    for f, t, v in m:
        if f == 7:
            g = []
            for gf, gt, gv in parse(v):
                if gf == 13:
                    continue  # drop value_info
                if gf == 11:  # input ValueInfoProto
                    vi = []
                    for a, at, av in parse(gv):
                        if a == 2:  # TypeProto
                            tp = []
                            for c, ct, cv in parse(av):
                                if c == 1:  # tensor_type
                                    tt = []
                                    for d, dt, dv in parse(cv):
                                        if d == 2:  # shape
                                            dims = []
                                            for e, et, ev in parse(dv):
                                                dims.append((e, et, ev))
                                            nd = []
                                            for j, (e, et, ev) in enumerate(dims):
                                                if j in (2, 3):
                                                    nd.append((1, 2, enc([(2, 2, b'HW'[j - 2 : j - 1])])))
                                                else:
                                                    nd.append((e, et, ev))
                                            tt.append((d, dt, enc(nd)))
                                        else:
                                            tt.append((d, dt, dv))
                                    tp.append((c, ct, enc(tt)))
                                else:
                                    tp.append((c, ct, cv))
                            vi.append((a, at, enc(tp)))
                        else:
                            vi.append((a, at, av))
                    gv = enc(vi)
                g.append((gf, gt, gv))
            v = enc(g)
        nm.append((f, t, v))
    return enc(nm)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True, help='model folder (MAGPIE_MODELS or $MAGPIE_DATA/_models)')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for name, (src, want) in FILES.items():
        dst = os.path.join(a.out, name)
        if os.path.exists(dst):
            print(f'{dst} exists, kept')
            continue
        print(f'download {BASE + src}', flush=True)
        with urllib.request.urlopen(BASE + src, timeout=60) as r:
            data = r.read()
        got = hashlib.sha256(data).hexdigest()
        if got != want:
            sys.exit(f'{BASE + src}: SHA-256 {got}, expected {want}')
        if name == 'nanotrack_backbone.onnx':
            data = dyn_input(data)
        tmp = dst + '.part'
        with open(tmp, 'wb') as fh:
            fh.write(data)
        os.replace(tmp, dst)
        print(f'wrote {dst}')


if __name__ == '__main__':
    main()
