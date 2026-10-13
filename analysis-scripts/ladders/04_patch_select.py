# THROWAWAY spike code (virtual AF boxes on the f/4 ladders, 2026-10-14). Not runtime. numpy and PIL only.
"""Phase 2, step A: choose virtual AF boxes (patches) on the focus stacks and give each its own subject distance.

Every frame of a stack is read from its JPEG (grey, full resolution; the JPEG is read only, no RAW reading enters this
step). A band-pass energy map (grey minus a Gaussian blur of sigma 1.2 px, squared) is averaged on a grid of cells of
CELL px; a patch is PATCH_CELLS x PATCH_CELLS cells (2 cells = 288 px, the camera's AF box size on these shots; 4 cells =
576 px, the 2x box). The energy of a patch against the frame number is its focus curve. Its score is E / floor - 1, floor =
the 10th percentile of E over the stack. A stack has a clear peak for a patch when the peak score is >= PEAK_MIN, the
median score stays below PEAK_ISO of the peak, the peak frame is not within EDGE_FR frames of either end of the sweep
(the sweep must bracket the peak) and the patch is not on the frame border. The patch distance d_f is the peak of
ladders_lib.peak_focus over the smoothed lens distance of the stack (labels.csv of 01_labels.py), median over the
stacks of the scene that have a clear peak and ISO <= LOW_ISO (else the lowest-ISO stack with a clear peak); the patch
is dropped when a clear peak of another stack differs by more than SPREAD_MM. Patches are picked per scene by peak
score with non-overlap (centre distance >= patch size), at most K_SMALL small and K_LARGE large patches per scene.
Tags (from the sharpest frame of the lowest-ISO stack): contrast = std of the JPEG grey (before the band-pass below); coherence = structure-tensor
coherence of the grey gradient (1: one straight edge, 0: isotropic texture); class edge when coherence >= COH_EDGE.
The peak uses only the JPEG band-pass energy, not any reading that is evaluated later (mg_p, level, ...).

Outputs in LADDERS_OUT: patches.csv (one row per kept patch), patch_energy.npz (cell energies), contact_patches.png.
Run: python 04_patch_select.py   (agent-env.sh sourced; LADDERS_IN, LADDERS_OUT, LADDERS_RAW set)
"""

import csv
import os
import sys
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ladders_lib as L  # noqa: E402

RAW_ROOT = os.environ["LADDERS_RAW"]  # folder that holds the <dir>/ of the labels (parent of 2026-October-14-f4)
CELL = 144  # px
PEAK_MIN, PEAK_ISO, EDGE_FR = 1.0, 0.2, 3  # clear-peak thresholds (score units, fraction of the peak, frames)
LOW_ISO = 800  # stacks up to this ISO give the patch distance
SPREAD_MM = 1.5  # another clear-peak stack may differ by this much from the patch distance
K_SMALL, K_LARGE = 12, 6
COH_EDGE = 0.5
SIZES = {"small": 2, "large": 4}  # cells per patch side


def cell_energy(path):
    """(cells y, cells x) float32 band-pass energy of a JPEG's grey, averaged over CELL px cells"""
    im = Image.open(path).convert("L")
    g = np.asarray(im, np.float32)
    hp = g - np.asarray(im.filter(ImageFilter.GaussianBlur(1.2)), np.float32)
    e = hp * hp
    ny, nx = e.shape[0] // CELL, e.shape[1] // CELL
    return e[: ny * CELL, : nx * CELL].reshape(ny, CELL, nx, CELL).mean((1, 3)).astype(np.float32)


def patch_curve(E, k):
    """(frames, py, px) mean energy of k x k cell patches at stride 1 cell, from E (frames, cy, cx)"""
    c = np.cumsum(np.cumsum(np.pad(E, ((0, 0), (1, 0), (1, 0))), 1), 2)
    return (c[:, k:, k:] - c[:, :-k, k:] - c[:, k:, :-k] + c[:, :-k, :-k]) / (k * k)


def tags(path, y0, x0, size):
    """(contrast = grey std, coherence) of a patch of the JPEG at path"""
    im = Image.open(path).convert("L").crop((x0, y0, x0 + size, y0 + size))
    g = np.asarray(im, np.float32)
    g = np.asarray(im.filter(ImageFilter.GaussianBlur(1.0)), np.float32) - np.asarray(
        im.filter(ImageFilter.GaussianBlur(4.0)), np.float32
    )
    gy, gx = np.gradient(g)
    jxx, jyy, jxy = (gx * gx).sum(), (gy * gy).sum(), (gx * gy).sum()
    lam = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2)
    return float(np.asarray(im, np.float32).std()), float(lam / max(jxx + jyy, 1e-9))


def main():
    os.makedirs(L.OUT_DIR, exist_ok=True)
    labs = list(csv.DictReader(open(os.path.join(L.OUT_DIR, "labels.csv"))))
    labs = [q for q in labs if q["c_px_signed"] != ""]
    jp = [os.path.join(RAW_ROOT, q["path"][:-4] + ".JPG") for q in labs]
    npz = os.path.join(L.OUT_DIR, "patch_energy.npz")
    if os.path.exists(npz):  # cell energies of an earlier run (same labels)
        E = np.load(npz)["E"]
    else:
        with Pool(12) as p:
            E = np.stack(p.map(cell_energy, jp, chunksize=8))
    print("energy maps", E.shape)
    np.savez_compressed(os.path.join(L.OUT_DIR, "patch_energy.npz"), E=E, paths=np.array([q["path"] for q in labs]))
    stacks = {}
    for i, q in enumerate(labs):
        stacks.setdefault(int(q["stack"]), []).append(i)
    scenes = {}
    for s, ix in stacks.items():
        scenes.setdefault(int(labs[ix[0]]["scene"]), []).append(s)
    rows, kept_by_scene = [], {}
    for sc, sl in sorted(scenes.items()):
        for name, k in SIZES.items():
            per = []  # per stack: dict patch -> (d_f, score, peak frame)
            for s in sl:
                ix = stacks[s]
                fd = np.array([float(labs[i]["d_f_smooth_mm"]) for i in ix])
                C = patch_curve(E[ix], k)
                nf, py, px = C.shape
                floor = np.percentile(C, 10, axis=0)
                sco = C / np.maximum(floor, 1e-6) - 1
                res = {}
                for y in range(1, py - 1):  # border cells excluded
                    for x in range(1, px - 1):
                        d, kf, pk, iso = L.peak_focus(fd, sco[:, y, x], PEAK_MIN, PEAK_ISO)
                        if iso and EDGE_FR <= kf < nf - EDGE_FR:
                            res[(y, x)] = (d, pk, kf)
                per.append((s, int(labs[ix[0]]["iso"]), res))
            cand = {}
            for pt in set().union(*[set(r) for _, _, r in per]):
                have = [(iso, r[pt], s) for s, iso, r in per if pt in r]
                low = [h for h in have if h[0] <= LOW_ISO] or [min(have, key=lambda h: h[0])]
                d0 = float(np.median([h[1][0] for h in low]))
                if any(abs(h[1][0] - d0) > SPREAD_MM for h in have if h[0] <= LOW_ISO or len(have) == 1):
                    continue
                cand[pt] = (
                    d0,
                    max(h[1][1] for h in low),
                    len(have),
                    min(h[0] for h in have),
                    min(have, key=lambda h: h[0])[2],
                )
            order = sorted(cand, key=lambda p_: -cand[p_][1])
            chosen = []
            for pt in order:
                if all(max(abs(pt[0] - c[0]), abs(pt[1] - c[1])) >= k for c in chosen):
                    chosen.append(pt)
                if len(chosen) >= (K_SMALL if name == "small" else K_LARGE):
                    break
            for n, pt in enumerate(chosen):
                d0, pk, nst, miso, bs = cand[pt]
                ix = stacks[bs]
                C = patch_curve(E[ix], k)[:, pt[0], pt[1]]
                best = ix[int(np.argmax(C))]
                y0, x0 = pt[0] * CELL, pt[1] * CELL
                size = k * CELL
                con, coh = tags(os.path.join(RAW_ROOT, labs[best]["path"][:-4] + ".JPG"), y0, x0, size)
                rows.append(
                    dict(
                        scene=sc,
                        size=name,
                        pid="%d%s%d" % (sc, name[0], n),
                        x0=x0,
                        y0=y0,
                        x1=x0 + size,
                        y1=y0 + size,
                        d_mm=d0,
                        peak_score=pk,
                        n_stacks=nst,
                        min_iso=miso,
                        contrast=con,
                        coherence=coh,
                        cls="edge" if coh >= COH_EDGE else "texture",
                    )
                )
            print("scene %d %s: candidates %d, kept %d" % (sc, name, len(cand), len(chosen)))
    with open(os.path.join(L.OUT_DIR, "patches.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    # contact sheet: the sharp frame of the lowest-ISO stack of each scene with the kept patches (edge: red, texture: green)
    tiles = []
    for sc, sl in sorted(scenes.items()):
        s0 = min(sl, key=lambda s: int(labs[stacks[s][0]]["iso"]))
        ix = stacks[s0]
        zs = [r["d_mm"] for r in rows if r["scene"] == sc]
        fd = np.array([float(labs[i]["d_f_smooth_mm"]) for i in ix])
        j = ix[int(np.argmin(np.abs(fd - np.median(zs))))] if zs else ix[len(ix) // 2]
        im = Image.open(os.path.join(RAW_ROOT, labs[j]["path"][:-4] + ".JPG")).convert("RGB")
        sf = 640 / im.width
        im = im.resize((640, int(im.height * sf)))
        dr = ImageDraw.Draw(im)
        for r in (r for r in rows if r["scene"] == sc):
            col = (255, 40, 40) if r["cls"] == "edge" else (40, 220, 40)
            dr.rectangle(
                [r["x0"] * sf, r["y0"] * sf, r["x1"] * sf, r["y1"] * sf],
                outline=col,
                width=2 if r["size"] == "small" else 1,
            )
        dr.text((4, 4), "scene %d (%d patches)" % (sc, len([r for r in rows if r["scene"] == sc])), fill=(255, 255, 0))
        tiles.append(im)
    w_, h_ = tiles[0].size
    sheet = Image.new("RGB", (w_ * 3, h_ * ((len(tiles) + 2) // 3)))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % 3) * w_, (i // 3) * h_))
    sheet.save(os.path.join(L.OUT_DIR, "contact_patches.png"))


if __name__ == "__main__":
    main()
