"""THROWAWAY research spike (branch spike-dpraw): cache the green planes of fixed zones of Dual Pixel RAW frames.

A DPRaw CR3 has 5 tracks: 0 full-size JPEG, 1 thumbnail, 2 RAW (A+B), 3 CTMD metadata, 4 RAW (A half). rawpy's
shot_select does not pick the track (both calls return track 2), so this script swaps the two 616-byte-class trak boxes
in an in-memory copy of the file and lets LibRaw decode track 4 as the "main" image. The file is only read.

For each frame it stores, per zone (7 x 5 grid of 288 px tiles centred on the AF box, 35 zones, the centre one is the
AF box), the G1 and G2 planes of A+B and of A: array uint16 [zone, plane(G1,G2), track(AB,A), 144, 176], the window is the
288 px tile plus 32 raw px (16 plane px) of horizontal margin on each side so the shift search never loses overlap.

Usage: dp_cache.py <labels.csv> <rawroot> <outdir> [stack ...]
"""

import csv
import io
import os
import struct
import sys
from multiprocessing import Pool

import numpy as np
import rawpy

CROP_X, CROP_Y = 272, 176  # raw_image offset of the 8192 x 5464 image (LibRaw crop margins, even)
CX, CY, TILE = 4096, 2732, 288  # AF box centre and size, image px (frames.csv box_cx, box_cy, box_w)
NX, NY = 7, 5  # grid of tiles
PADX = 32  # raw px margin each side (16 plane px)


def zones():
    """list of (zone index, image x of the tile centre, image y), row-major, centre tile = AF box"""
    z = []
    for j in range(NY):
        for i in range(NX):
            z.append((CX + (i - NX // 2) * TILE, CY + (j - NY // 2) * TILE))
    return z


def trak_boxes(buf):
    """(offset, size) of every trak box in the moov box of a CR3 held in a bytes-like object"""
    out = []

    def walk(off, end):
        while off + 8 <= end:
            sz, t = struct.unpack(">I4s", bytes(buf[off : off + 8]))
            hs = 8
            if sz == 1:
                sz = struct.unpack(">Q", bytes(buf[off + 8 : off + 16]))[0]
                hs = 16
            if sz == 0:
                sz = end - off
            if t == b"moov":
                walk(off + hs, off + sz)
            elif t == b"trak":
                out.append((off, sz))
            off += sz

    walk(0, len(buf))
    return out


def decode_tracks(path):
    """(AB, A) raw_image arrays (uint16, 5650 x 8480) of a DPRaw CR3; AB = track 2, A = track 4"""
    buf = bytearray(np.fromfile(path, np.uint8).tobytes())
    tr = trak_boxes(buf)
    assert len(tr) == 5, (path, len(tr))
    r = rawpy.RawPy()
    r.open_buffer(io.BytesIO(bytes(buf)))
    r.unpack()
    ab = r.raw_image.copy()
    r.close()
    (o2, s2), (o4, s4) = tr[2], tr[4]
    assert s2 == s4
    t2, t4 = bytes(buf[o2 : o2 + s2]), bytes(buf[o4 : o4 + s4])
    buf[o2 : o2 + s2] = t4
    buf[o4 : o4 + s4] = t2
    r = rawpy.RawPy()
    r.open_buffer(io.BytesIO(bytes(buf)))
    r.unpack()
    a = r.raw_image.copy()
    r.close()
    return ab, a


def planes(raw, x0, y0, w, h):
    """G1 (raw phase row 0, col 1) and G2 (row 1, col 0) planes of the raw window at even (x0, y0), size w x h"""
    win = raw[y0 : y0 + h, x0 : x0 + w]
    return win[0::2, 1::2], win[1::2, 0::2]


def job(args):
    path, out = args
    if os.path.exists(out):
        return out
    ab, a = decode_tracks(path)
    arr = np.zeros((NX * NY, 2, 2, TILE // 2, (TILE + 2 * PADX) // 2), np.uint16)
    for k, (zx, zy) in enumerate(zones()):
        x0 = CROP_X + zx - TILE // 2 - PADX
        y0 = CROP_Y + zy - TILE // 2
        for t, raw in enumerate((ab, a)):
            g1, g2 = planes(raw, x0, y0, TILE + 2 * PADX, TILE)
            arr[k, 0, t] = g1
            arr[k, 1, t] = g2
    # optical-black means of each track per CFA phase (rows 16..150 of the top margin, active columns): the black level
    # differs between ISO and between the two tracks (about 512 at ISO 100, about 2050 at ISO 6400), so B = AB - A needs it
    ob = np.zeros((2, 4))
    for t, raw in enumerate((ab, a)):
        for k, (py, px) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
            ob[t, k] = raw[16:150, 300:8200][py::2, px::2].mean()
    np.save(out[:-4] + "_ob.npy", ob)
    np.save(out, arr)
    return out


def main():
    lab, root, outdir = sys.argv[1:4]
    stacks = set(int(s) for s in sys.argv[4:])
    os.makedirs(outdir, exist_ok=True)
    jobs = []
    for r in csv.DictReader(open(lab)):
        if int(r["stack"]) in stacks:
            jobs.append(
                (os.path.join(root, r["path"]), os.path.join(outdir, os.path.basename(r["path"])[:-4] + ".npy"))
            )
    with Pool(8) as p:
        for i, o in enumerate(p.imap_unordered(job, jobs)):
            if i % 10 == 0:
                print(i, len(jobs), flush=True)


if __name__ == "__main__":
    main()
