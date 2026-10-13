# THROWAWAY spike code (physical defocus ladders, 2026-10-14). Not runtime.
"""Step 1 and 2 of the ladders spike: stacks, scenes, smoothed focus distance, best-focus distance per scene and the
signed blur-disc diameter per frame. Writes to LADDERS_OUT: stacks.csv (one row per stack), scenes.csv, labels.csv (one
row per frame: path, scene, stack, idx, iso, fnum, d_f, d_fs, z, c_px signed), contact.png (one thumbnail per scene)
and labels.txt (the checks). The labels are PHYSICAL labels; no user rating is involved.

Best focus: for each stack the peak of gd_z (Registered Green Detail z score on the AF box, a high-SNR reading) gives a
focus distance. The scene distance z is the median over the stacks of the scene that have the lowest ISO of the scene
and an isolated peak. Scenes without such a stack stay unlabelled. LADDERS_Z=box_std makes the peak come from the AF box
standard deviation instead (variant B labels, to check that the labels do not depend on the reading that is scored).
"""

import csv
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ladders_lib as L  # noqa: E402


ZREAD = os.environ.get(
    "LADDERS_Z", "gd_z"
)  # reading whose peak gives the scene distance: gd_z (default) or box_std (variant B)


def main():
    os.makedirs(L.OUT_DIR, exist_ok=True)
    rows = L.load_frames()
    stacks = L.group_stacks(rows)
    scene_of, sims = L.group_scenes(stacks)
    log = []

    def out(s=""):
        print(s)
        log.append(s)

    r0 = rows[0]
    pitch = float(r0["sensor_diag"]) / np.hypot(float(r0["img_w"]), float(r0["img_h"]))  # mm per px
    out(
        "pixel pitch from EXIF sensor diagonal %s mm and image %sx%s: %.3f um"
        % (r0["sensor_diag"], r0["img_w"], r0["img_h"], pitch * 1000)
    )
    out("body: %s" % r0["Model"])
    out(
        "%d frames, %d stacks (%d with >= %d frames)"
        % (len(rows), len(stacks), sum(len(s) >= L.MIN_STACK for s in stacks), L.MIN_STACK)
    )

    st_info = []
    for si, s in enumerate(stacks):
        n = len(s)
        fd = np.array([float(r["fd_mm"]) for r in s])
        fs, rms = L.smooth_fd(fd) if n > 4 else (fd, 0.0)
        gz = np.array([L.fnum_of(r, "gd_z") if L.fnum_of(r, "rgd_ok") == 1 else np.nan for r in s])
        if n < L.MIN_STACK:
            d, k, pk, iso = np.nan, -1, np.nan, False
        elif ZREAD == "box_std":  # variant B labels: peak of the AF box standard deviation above its 10th percentile
            sd = np.array([L.fnum_of(r, "box_std") for r in s])
            d, k, pk, iso = L.peak_focus(fs, (sd - np.nanpercentile(sd, 10)) / np.nanmedian(sd) * 10, 1.0, 0.6)
        else:
            d, k, pk, iso = L.peak_focus(fs, gz)
        st_info.append(
            dict(
                i=si,
                n=n,
                scene=scene_of[si],
                iso=int(s[0]["iso"]),
                fnum=float(s[0]["fnum"]),
                fl=float(s[0]["fl"]),
                lens=s[0]["LensModel"],
                first=s[0]["file"],
                last=s[-1]["file"],
                fd=fd,
                fs=fs,
                rms=rms,
                peak_mm=d,
                peak_k=k,
                peak_gz=pk,
                isolated=iso,
                mono=bool(np.all(np.diff(fs) > 0)),
                raw_mono=int(np.sum(np.diff(fd) < 0)),
                dups=int(np.sum(np.diff(fd) == 0)),
            )
        )

    # scene distance z
    scenes = {}
    for si in st_info:
        if si["scene"] >= 0:
            scenes.setdefault(si["scene"], []).append(si)
    scene_rows = []
    for sc, lst in sorted(scenes.items()):
        miso = min(x["iso"] for x in lst)
        base = [x for x in lst if x["iso"] == miso and x["isolated"]]
        z = float(np.median([x["peak_mm"] for x in base])) if base else np.nan
        spread = float(np.ptp([x["peak_mm"] for x in base])) if len(base) > 1 else 0.0
        scene_rows.append(dict(scene=sc, z=z, nbase=len(base), spread=spread, miso=miso, stacks=lst))
    zof = {r["scene"]: r["z"] for r in scene_rows}

    # per-frame labels
    lab = []
    for si, s in enumerate(stacks):
        inf = st_info[si]
        z = zof.get(inf["scene"], np.nan)
        for j, r in enumerate(s):
            dfs = inf["fs"][j]
            c = float(L.blur_disc_px(dfs, z, inf["fl"], inf["fnum"], pitch)) if np.isfinite(z) else np.nan
            lab.append(
                dict(
                    path="%s/%s" % (r["dir"], r["file"]),
                    scene=inf["scene"],
                    stack=si,
                    idx=j,
                    iso=inf["iso"],
                    fnum=inf["fnum"],
                    fl=inf["fl"],
                    d_f=float(r["fd_mm"]),
                    d_fs=float(dfs),
                    z=z,
                    c_px=c,
                )
            )
    with open(os.path.join(L.OUT_DIR, "labels.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            ["path", "scene", "stack", "idx", "iso", "fnum", "fl_mm", "d_f_mm", "d_f_smooth_mm", "z_mm", "c_px_signed"]
        )
        for q in lab:
            w.writerow(
                [
                    q["path"],
                    q["scene"],
                    q["stack"],
                    q["idx"],
                    q["iso"],
                    q["fnum"],
                    q["fl"],
                    "%.2f" % q["d_f"],
                    "%.2f" % q["d_fs"],
                    "%.2f" % q["z"] if np.isfinite(q["z"]) else "",
                    "%.3f" % q["c_px"] if np.isfinite(q["c_px"]) else "",
                ]
            )
    with open(os.path.join(L.OUT_DIR, "stacks.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "stack",
                "scene",
                "first",
                "last",
                "n",
                "iso",
                "fnum",
                "fl_mm",
                "fd_rms_mm",
                "peak_idx",
                "peak_gd_z",
                "isolated_peak",
                "peak_mm",
                "scene_z_mm",
                "peak_minus_z_mm",
            ]
        )
        for q in st_info:
            z = zof.get(q["scene"], np.nan)
            w.writerow(
                [
                    q["i"],
                    q["scene"],
                    q["first"],
                    q["last"],
                    q["n"],
                    q["iso"],
                    q["fnum"],
                    q["fl"],
                    "%.2f" % q["rms"],
                    q["peak_k"],
                    "%.3g" % q["peak_gz"],
                    int(q["isolated"]),
                    "%.2f" % q["peak_mm"],
                    "%.2f" % z,
                    "%.2f" % (q["peak_mm"] - z),
                ]
            )

    # report: stacks
    out("")
    out("== fd quantisation (0x4058 lens focus distance, mm) ==")
    big = [q for q in st_info if q["n"] >= L.MIN_STACK]
    out(
        "stacks with decreasing raw fd steps: %d of %d; zero steps (repeated values) per stack median %d; rms of polynomial fit median %.2f mm (max %.2f)"
        % (
            sum(q["raw_mono"] > 0 for q in big),
            len(big),
            np.median([q["dups"] for q in big]),
            np.median([q["rms"] for q in big]),
            max(q["rms"] for q in big),
        )
    )
    for lens_key in sorted({(q["lens"], q["fnum"]) for q in big}):
        qs = [q for q in big if (q["lens"], q["fnum"]) == lens_key]
        steps = np.concatenate([np.diff(q["fs"]) for q in qs])
        out(
            "  %s f/%g: %d stacks, smooth step median %.2f mm (range %.2f..%.2f), rms residual median %.2f mm"
            % (
                lens_key[0],
                lens_key[1],
                len(qs),
                np.median(steps),
                steps.min(),
                steps.max(),
                np.median([q["rms"] for q in qs]),
            )
        )
    # twin check of index -> fd for 50 mm f/2 50-frame stacks
    tw = [q for q in big if q["n"] == 50 and q["fl"] == 50 and q["fnum"] == 2.0]
    if tw:
        M = np.array([q["fs"] for q in tw])
        med = np.median(M, 0)
        out(
            "  index -> smoothed fd across %d 50 mm f/2 50-frame stacks: per-index spread (std) median %.2f mm, max %.2f mm; first %.1f last %.1f mm"
            % (len(tw), np.median(M.std(0)), M.std(0).max(), med[0], med[-1])
        )

    out("")
    out("== scenes ==")
    for sr in scene_rows:
        lst = sr["stacks"]
        out(
            "scene %d: z=%s mm from %d stack(s) at ISO %d (spread %.2f mm); stacks: %s"
            % (
                sr["scene"],
                "%.1f" % sr["z"] if np.isfinite(sr["z"]) else "none",
                sr["nbase"],
                sr["miso"],
                sr["spread"],
                ", ".join(
                    "%d[%s ISO%d f/%g n%d]" % (q["i"], q["first"][4:8], q["iso"], q["fnum"], q["n"]) for q in lst
                ),
            )
        )

    out("")
    out("== peak agreement across ISO twins (peak distance minus scene z, in mm; peak frame index) ==")
    for sr in scene_rows:
        if not np.isfinite(sr["z"]):
            continue
        parts = []
        for q in sorted(sr["stacks"], key=lambda q: (q["iso"], q["i"])):
            if q["isolated"]:
                parts.append("ISO%d f/%g: idx %d dz %+.1f" % (q["iso"], q["fnum"], q["peak_k"], q["peak_mm"] - sr["z"]))
            else:
                parts.append("ISO%d f/%g: no peak (max gd_z %.2f)" % (q["iso"], q["fnum"], q["peak_gz"]))
        out("scene %d z=%.1f: %s" % (sr["scene"], sr["z"], "; ".join(parts)))
    iso_ok = [
        q for sr in scene_rows if np.isfinite(sr["z"]) for q in sr["stacks"] if q["isolated"] and q["iso"] > sr["miso"]
    ]
    allt = [
        q
        for sr in scene_rows
        if np.isfinite(sr["z"])
        for q in sr["stacks"]
        if q["iso"] > sr["miso"] and q["fnum"] == st_info[sr["stacks"][0]["i"]]["fnum"]
    ]
    out("higher-ISO twins with an isolated gd_z peak: %d of %d twins in labelled scenes" % (len(iso_ok), len(allt)))
    if iso_ok:
        dz = np.array([q["peak_mm"] - zof[q["scene"]] for q in iso_ok])
        out(
            "  twin peak minus scene z: median %+.2f mm, MAD %.2f mm, |max| %.1f mm"
            % (np.median(dz), np.median(np.abs(dz - np.median(dz))), np.abs(dz).max())
        )
    bi = {}
    for q in iso_ok:
        bi.setdefault(q["iso"], []).append(q["peak_mm"] - zof[q["scene"]])
    for k in sorted(bi):
        v = np.array(bi[k])
        out(
            "  ISO %d: %d twins with a peak, median |dz| %.2f mm, max |dz| %.1f mm"
            % (k, len(v), np.median(np.abs(v)), np.abs(v).max())
        )

    # scene x ISO x fnum table
    out("")
    out("== scene x ISO x f-number: frames per stack ==")
    for sr in scene_rows:
        cells = ["ISO%d/f%g:%d" % (q["iso"], q["fnum"], q["n"]) for q in sorted(sr["stacks"], key=lambda q: q["i"])]
        lens = sorted({(q["lens"].split()[0], q["fl"]) for q in sr["stacks"]})
        out(
            "scene %d (%s) z=%s: %s"
            % (
                sr["scene"],
                ",".join("%s %gmm" % t for t in lens),
                "%.0f mm" % sr["z"] if np.isfinite(sr["z"]) else "n/a",
                " ".join(cells),
            )
        )

    # contact sheet
    from PIL import Image, ImageDraw

    cols = 6
    nsc = len(scene_rows)
    W, H = 220, 147
    sheet = Image.new("RGB", (cols * W, ((nsc + cols - 1) // cols) * (H + 14)), (20, 20, 20))
    dr = ImageDraw.Draw(sheet)
    for n, sr in enumerate(scene_rows):
        q = sr["stacks"][0]
        s = stacks[q["i"]]
        r = s[len(s) // 2]
        im = (
            Image.open(os.path.join(L.IN_DIR, "tiles", "%s_%s_ctx.jpg" % (r["dir"], r["file"][:-4])))
            .convert("RGB")
            .crop((0, 0, W, H))
        )
        x, y = (n % cols) * W, (n // cols) * (H + 14)
        sheet.paste(im, (x, y + 14))
        dr.text(
            (x + 3, y + 1),
            "scene %d %s f/%g n=%d" % (sr["scene"], q["first"][4:8], q["fnum"], len(sr["stacks"])),
            fill=(255, 255, 0),
        )
    sheet.save(os.path.join(L.OUT_DIR, "contact.png"))
    with open(os.path.join(L.OUT_DIR, "labels.txt"), "w") as fh:
        fh.write("\n".join(log) + "\n")


if __name__ == "__main__":
    main()
