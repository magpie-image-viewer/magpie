"""THROWAWAY research spike (branch spike-dpraw): Q1 decode check.

(a) The runtime decoder (field.rawcrop.sensor, crxfast) on a DPRaw frame against the LibRaw decode of track 2 (A+B) and of
track 4 (A): which track does the runtime read, and are the pixels identical. (b) Black level: optical-black means of
both tracks, and B = AB - A against A in flat zones (from the zone cache).

Usage: dp_check_decode.py <rawroot> <cachedir> <relpath> [relpath ...]   (run after sourcing magpie-data/agent-env.sh)
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dp_cache as C  # noqa: E402
from field import rawcrop  # noqa: E402


def main():
    root, cache = sys.argv[1:3]
    for rel in sys.argv[3:]:
        path = os.path.join(root, rel)
        ab, a = C.decode_tracks(path)
        x0, y0, x1, y1 = 3000, 2000, 3600, 2400
        win = rawcrop.sensor(path, x0, y0, x1, y1)
        print(rel, "runtime window", win.shape, "backend", rawcrop.available()[1][:60])
        print("  runtime == AB (track 2): %d / %d differ" % ((win != ab[y0:y1, x0:x1]).sum(), win.size))
        print("  runtime == A  (track 4): %d / %d differ" % ((win != a[y0:y1, x0:x1]).sum(), win.size))
        # full raw frame margins: optical black strips (top margin rows, left margin columns)
        for nm, x in (("AB", ab), ("A", a)):
            print(
                "  %s OB top rows 0:100 mean %.2f, left cols 0:100 mean %.2f, flat-centre mean %.1f"
                % (nm, x[:100].mean(), x[:, :100].mean(), x[2600:2700, 4000:4100].mean())
            )
        # B = AB - A (black 512 cancels) in the zone cache
        z = np.load(os.path.join(cache, os.path.basename(rel)[:-4] + ".npy")).astype(np.float64)
        blk = 512.0
        ABz, Az = z[:, :, 0] - blk, z[:, :, 1] - blk
        Bz = ABz - Az
        sd = ABz.std(axis=(-1, -2))  # [zone, plane]
        flat = sd[:, 0] <= np.percentile(sd[:, 0], 25)
        for p, nm in ((0, "G1"), (1, "G2")):
            ma, mb = Az[:, p].mean(axis=(-1, -2)), Bz[:, p].mean(axis=(-1, -2))
            print(
                "  %s flat zones n=%d: mean A-black %.1f, B %.1f, B/A median %.3f (range %.3f..%.3f); all zones B/A median %.3f"
                % (
                    nm,
                    flat.sum(),
                    ma[flat].mean(),
                    mb[flat].mean(),
                    np.median(mb[flat] / ma[flat]),
                    (mb[flat] / ma[flat]).min(),
                    (mb[flat] / ma[flat]).max(),
                    np.median(mb / ma),
                )
            )
        # if the black were wrong, B/A would depend on level: slope of mean B on mean A over zones
        ma, mb = Az[:, 0].mean(axis=(-1, -2)), Bz[:, 0].mean(axis=(-1, -2))
        k, c = np.polyfit(ma, mb, 1)
        print("  G1 zones: B = %.3f A %+.1f DN (an error in the black shows up as the intercept)" % (k, c))


if __name__ == "__main__":
    main()
