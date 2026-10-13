# THROWAWAY spike code (Noise Ceiling / overnoise spike, 2026-10-14). Not runtime. numpy, pandas and PIL only.
"""Step 3 of the overnoise spike: side-by-side crops of one focus stack. For the stack the peak frame (smallest |c|) and the
frames whose |c| is nearest to 3, 6 and 12 px are shown as the 1:1 pixel crop of the AF box (tiles/<dir>_<stem>_px.jpg of the
af_field output), upscaled 2x with nearest neighbour, with |c| (PHYSICAL label, not a rating), noise sigma and the level and
P(sharp) of V0 / V1 / V2 (01_table.py). Output: crops_<stack>.png in $MAGPIE_DATA/_scratch/overnoise/.

Run: MAGPIE_DATA=... python 03_crops.py <name> <card dir> <stack id> [<stack id> ...]
"""

import os
import sys

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw

DATA = os.environ["MAGPIE_DATA"]
OUT = os.path.join(DATA, "_scratch", "overnoise")
TARGETS = (None, 3.0, 6.0, 12.0)  # None: the peak frame


def fmt(lv, p):
    return "%s %s" % (lv, "-" if not np.isfinite(p) else "%.2f" % p)


def main():
    name, card = sys.argv[1], sys.argv[2]
    T = pd.read_csv(os.path.join(OUT, "table_%s.csv" % name))
    for st in sys.argv[3:]:
        g = T[T["stack"] == st].reset_index(drop=True)
        picks = []
        for t in TARGETS:
            ix = int(g["c"].idxmin()) if t is None else int((g["c"] - t).abs().idxmin())
            if ix not in picks:
                picks.append(ix)
        tiles = []
        for ix in picks:
            r = g.loc[ix]
            d, f = os.path.split(r["path"])
            p = os.path.join(card, "field-out", "tiles", "%s_%s_px.jpg" % (d, f[:-4]))
            im = Image.open(p).convert("RGB").resize((440, 440), Image.NEAREST)
            canvas = Image.new("RGB", (440, 440 + 92), (20, 20, 20))
            canvas.paste(im, (0, 0))
            dr = ImageDraw.Draw(canvas)
            lines = [
                "%s  |c| %.1f px" % (f, r["c"]),
                "ISO %d f/%g  sigma %.1f (%.2f x ceiling)" % (r["iso"], r["fnum"], r["sigma"], r["sigma"] / 8.94),
                "V0 " + fmt(r["level0"], r["p0"]),
                "V1 " + fmt(r["level1"], r["p1"]) + "   V2 " + fmt(r["level2"], r["p2"]),
            ]
            for k, s in enumerate(lines):
                dr.text((6, 446 + 21 * k), s, fill=(235, 235, 235))
            tiles.append(canvas)
        sheet = Image.new("RGB", (440 * len(tiles) + 4 * (len(tiles) - 1), tiles[0].height), (60, 60, 60))
        for k, t in enumerate(tiles):
            sheet.paste(t, (k * 444, 0))
        sheet.save(os.path.join(OUT, "crops_%s.png" % st))
        print(st, "frames", [g.loc[i, "path"] for i in picks])


if __name__ == "__main__":
    main()
