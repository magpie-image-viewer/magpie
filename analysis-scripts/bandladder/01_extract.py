# THROWAWAY spike code (Band Ladder / Band Shape, 2026-10-14). Not runtime. numpy and rawpy only.
"""Decode step of the Band Ladder spike. For every labelled ladder frame at ISO 6400, 12800, 25600 and 51200 of the two
cards (physical (agent-made) labels from labels.csv), decode the CR3 with rawpy (read only), cut the fixed zone of the camera
AF box (frames.csv box_cx, box_cy; the same pixels at every ISO of a scene, no adaptive picking) and store the two green
planes of a window of 832 x 832 sensor px around it as a uint16 npz (zone cache). On the f/4 card the fixed patches of
patches.csv (squares with labels from the ISO 100 JPEG peak) are measured in the same pass: their band features (bl_lib)
go to patch_features.csv.

Env: MAGPIE_DATA (scratch root), LADDERS_RAW_1014 and LADDERS_RAW_1014B (the RAW folders that contain the date folders),
BL_WORKERS (default 6). Outputs under $MAGPIE_DATA/_scratch/bandladder/: zones/<card>/<stem>.npz, patch_features.csv,
extract_log.txt. Run: python 01_extract.py [limit_frames]
"""

import csv
import os
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd
import rawpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bl_lib as B  # noqa: E402

DATA = os.environ["MAGPIE_DATA"]
SCR = os.path.join(DATA, "_scratch")
OUT = os.path.join(SCR, "bandladder")
CARDS = {"1014": "card-1014", "1014b": "card-1014b"}
ISOS = (6400, 12800, 25600, 51200)
WIN = 832  # sensor px of the cached AF window (the 576 zone plus 128 px each side)
WORKERS = int(os.environ.get("BL_WORKERS", "6"))


def raw_root(card):
    return os.environ["LADDERS_RAW_" + card.upper()]


def green_phases(r):
    """Sensor parities (row, col) of the two green samples of a 2 x 2 cell, and the offset delta (rows, cols, plane px) of
    the second from the first."""
    s = r.sizes
    desc = r.color_desc.decode()
    pat = np.asarray(r.raw_pattern)
    gs = []
    for y in range(2):
        for x in range(2):
            if desc[pat[y, x]] == "G":
                gs.append(((y + s.top_margin) % 2, (x + s.left_margin) % 2))
    gs.sort()
    (y1, x1), (y2, x2) = gs
    return gs, ((y2 - y1) / 2.0, (x2 - x1) / 2.0)


def planes(raw, gs, x0, y0, side):
    """G1 and G2 planes (uint16 copies) of the sensor window [x0, x0 + side) x [y0, y0 + side); x0, y0 even."""
    (y1, x1), (y2, x2) = gs
    w = raw[y0 : y0 + side, x0 : x0 + side]
    return w[y1::2, x1::2].copy(), w[y2::2, x2::2].copy()


def job(args):
    """Decode one frame; returns (card, path, ok, patch feature rows)."""
    card, path, cx, cy, patches = args
    stem = os.path.splitext(os.path.basename(path))[0]
    zdir = os.path.join(OUT, "zones", card)
    zfile = os.path.join(zdir, stem + ".npz")
    rows = []
    try:
        with rawpy.imread(os.path.join(raw_root(card), path)) as r:
            s = r.sizes
            raw = r.raw_image
            gs, delta = green_phases(r)
            black = float(np.mean(r.black_level_per_channel))  # the tag value, equal for the four channels
            white = float(r.white_level)
            H, W = raw.shape
            sx, sy = int(round(cx)) + s.crop_left_margin, int(round(cy)) + s.crop_top_margin
            x0, y0 = ((sx - WIN // 2) // 2) * 2, ((sy - WIN // 2) // 2) * 2
            if not os.path.exists(zfile):
                if x0 < 0 or y0 < 0 or x0 + WIN > W or y0 + WIN > H:
                    return card, path, False, rows
                g1, g2 = planes(raw, gs, x0, y0, WIN)
                os.makedirs(zdir, exist_ok=True)
                np.savez(
                    zfile, g1=g1, g2=g2, black=black, white=white, delta=np.array(delta), x0=x0, y0=y0, sx=sx, sy=sy
                )
            for pid, size, px0, py0, px1, py1 in patches:
                side = int(size)
                zx = ((int(px0) + s.crop_left_margin) // 2) * 2
                zy = ((int(py0) + s.crop_top_margin) // 2) * 2
                wx, wy = zx - 2 * B.MARGIN_PL, zy - 2 * B.MARGIN_PL
                n = side + 4 * B.MARGIN_PL
                if wx < 0 or wy < 0 or wx + n > W or wy + n > H:
                    continue
                g1, g2 = planes(raw, gs, wx, wy, n)
                f = B.zone_features(g1.astype(np.float64) - black, g2.astype(np.float64) - black, delta, side // 2)
                sat = float(np.mean(g1 >= white - 64))
                rows.append([card, path, pid, side, *f["E"], f["mloc"], f["m"], f["vs"], sat])
    except Exception as e:  # keep the pass going; the failure is logged
        sys.stderr.write("FAIL %s %s: %r\n" % (card, path, e))
        return card, path, False, rows
    return card, path, True, rows


def frame_list(limit=None):
    """(card, path, cx, cy, patch list) of every labelled frame at ISOS."""
    jobs = []
    for card, d in CARDS.items():
        fr = pd.read_csv(os.path.join(SCR, d, "field-out", "frames.csv"), low_memory=False)
        fr["path"] = fr["dir"] + "/" + fr["file"]
        lab = pd.read_csv(os.path.join(SCR, d, "ladders", "labels.csv"))
        lab = lab[lab.c_px_signed.notna() & lab.iso.isin(ISOS)].merge(fr[["path", "box_cx", "box_cy"]], on="path")
        pat = {}
        pf = os.path.join(SCR, d, "ladders", "patches.csv")
        if os.path.exists(pf):
            for q in pd.read_csv(pf).itertuples():
                pat.setdefault(int(q.scene), []).append(
                    (q.pid, q.size == "large" and 576 or 288, q.x0, q.y0, q.x1, q.y1)
                )
        for q in lab.itertuples():
            jobs.append((card, q.path, q.box_cx, q.box_cy, pat.get(int(q.scene), []) if q.iso in ISOS[:3] else []))
    return jobs[:limit] if limit else jobs


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else None
    jobs = frame_list(limit)
    os.makedirs(OUT, exist_ok=True)
    print("frames", len(jobs), "workers", WORKERS, flush=True)
    t0 = time.time()
    allrows, bad = [], []
    with Pool(WORKERS) as pool:
        for i, (card, path, ok, rows) in enumerate(pool.imap_unordered(job, jobs, chunksize=4)):
            allrows += rows
            if not ok:
                bad.append((card, path))
            if i % 100 == 0:
                print(i, "%.0f s" % (time.time() - t0), flush=True)
    pf = os.path.join(OUT, "patch_features.csv")
    cols = ["card", "path", "pid", "side"] + ["E%d" % k for k in range(B.NOCT)] + ["mloc", "m", "vs", "sat"]
    if limit is None or allrows:
        pd.DataFrame(allrows, columns=cols).to_csv(pf, index=False)
    print("done %.0f s, failed %d" % (time.time() - t0, len(bad)), bad[:5], flush=True)


if __name__ == "__main__":
    main()
