"""THROWAWAY research spike (branch spike-dpraw): figure of A/B disparity against the signed blur disc c.

Panels: the AF box (zone 17) and two tiles chosen on the ISO 100 stack (zones 29 and 26), stacks 63-67 of scene 12
(ISO 100 to 25600), one point per frame, colour by ISO (ordered ramp, also named in the legend). c is the physical
(agent-made) label for the AF box; for a tile it is the blur-disc formula with the tile's own sharpness-peak distance.
The grey line is the ISO 100 fit (disparity = alpha * c + offset).

Usage: dp_figure.py <scratch> <out.png>
"""

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import dp_lib as L

STACKS = (63, 64, 65, 66, 67)
COLORS = ["#1b3a5c", "#2f6f9f", "#4fa3a5", "#d9a441", "#c4472d"]  # ordered ramp, dark = low ISO
TILES = (29, 26)


def main():
    scratch, out = sys.argv[1:3]
    D = L.load(scratch)
    st, disp, pitch = D["stacks"], D["disp"], D["pitch"]
    d = disp["d"][0, :, :, 2]
    sh = disp["sh"]
    s63 = st[63]
    zlab = {}
    for z in (L.AF_ZONE,) + TILES:
        sc = sh[s63["rows"], z]
        zlab[z] = L.peak_focus(s63["dfs"], (sc - np.percentile(sc, 10)) / np.median(sc) * 10)
    zlab[L.AF_ZONE] = s63["z"]

    def zc(s, z):
        if z == L.AF_ZONE:
            return s["c"]
        return np.asarray(L.blur_disc_px(s["dfs"], zlab[z], s["fl"], s["fnum"], pitch))

    fig, ax = plt.subplots(1, 3, figsize=(15, 4.8), sharey=True)
    for a, z in zip(ax, (L.AF_ZONE,) + TILES):
        for sid, col in zip(STACKS, COLORS):
            s = st[sid]
            a.scatter(
                zc(s, z),
                d[s["rows"], z],
                s=22,
                color=col,
                edgecolor="white",
                linewidth=0.6,
                label="ISO %d (n=%d)" % (s["iso"], len(s["rows"])),
            )
        c = zc(s63, z)
        al, b, *_ = L.ols(c, d[s63["rows"], z])
        xs = np.array([-30, 30.0])
        a.plot(xs, al * xs + b, color="#888888", lw=1.5, zorder=0, label="ISO 100 fit, alpha %.2f" % al)
        a.axhline(0, color="#cccccc", lw=0.8, zorder=0)
        a.axvline(0, color="#cccccc", lw=0.8, zorder=0)
        a.set_xlim(-30, 30)
        a.set_title("AF box (zone 17)" if z == L.AF_ZONE else "tile zone %d" % z, fontsize=11)
        a.set_xlabel("c_signed (px), physical label" if z == L.AF_ZONE else "c_signed (px), tile blur disc")
        a.grid(color="#eeeeee", lw=0.6)
        for sp in ("top", "right"):
            a.spines[sp].set_visible(False)
    ax[0].set_ylabel("disparity A to B (raw px)")
    ax[0].legend(fontsize=8, frameon=False, loc="upper left")
    fig.suptitle(
        "DPRaw disparity against signed blur disc, scene 12, one stack per ISO (frames are not independent)",
        fontsize=11,
    )
    fig.tight_layout()
    fig.savefig(out, dpi=130)


if __name__ == "__main__":
    main()
