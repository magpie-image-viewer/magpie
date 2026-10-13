# THROWAWAY spike code (No-Edge Rule removal, 2026-10-14). Not runtime. numpy only.
"""Step 1: folder of symbolic links to the raws of the human sets, for one af_field.py run (the runtime's own rows).

Sets: G = the 854 graded frames (merged_v2.csv, the user's grades, HUMAN) and N = the user-graded frames of the near-miss
bursts of noise_bands.json (HUMAN). The links go to $MAGPIE_DATA/_scratch/noedge/spike-1014/links/<set folder>/; the raws are never
written. Frames are linked under their own directory (one link folder per source directory) so that the burst grouping and
the Frame Noise chain see the same neighbours as in the viewer. Output: links, and links.csv (set, relkey, source path).

Run: python 01_links.py   (MAGPIE_DATA and MAGPIE_RAWS exported)
"""

import csv
import json
import os
import sys

DATA = os.environ["MAGPIE_DATA"]
RAWS = os.environ.get("MAGPIE_RAWS", "")
OUT = os.path.join(DATA, "_scratch", "noedge", "spike-1014")
G854 = os.path.join(DATA, "_scratch", "rawnoise", "merged854", "merged_v2.csv")
HERE = os.path.dirname(os.path.abspath(__file__))
NEAR = os.path.join(HERE, "..", "testsets", "noise_bands.json")


def relkey(path):
    """'park1/100EOSR5/R52_0001.CR3' from any of the raw layouts (shoots/... or the old root)"""
    p = path.replace("\\", "/")
    for tag in ("/shoots/", "shoots/", "/r52-raws/"):
        if tag in p:
            p = p.split(tag, 1)[1]
            break
    return p.lstrip("/")


def resolve(path):
    """an existing file for a set path: the path itself, else under MAGPIE_RAWS (shoots/ layout, then the old root)"""
    if os.path.exists(path):
        return path
    k = relkey(path)
    for base in (os.path.join(RAWS, "shoots"), RAWS):
        q = os.path.join(base, k)
        if os.path.exists(q):
            return q
    return None


def main():
    items = []  # (set, key, path)
    for r in csv.DictReader(open(G854)):
        items.append(("G", r["path"], r["path"]))
    nb = json.load(open(NEAR))["near_miss"]
    for b in nb["bursts"]:
        for f in b["frames"]:
            if f.get("user_grade"):
                items.append(("N", f["path"], f["path"]))
    root = os.path.join(OUT, "links")
    os.makedirs(root, exist_ok=True)
    rows, miss, seen = [], 0, {}
    for s, k, p in items:
        q = resolve(p)
        if q is None:
            miss += 1
            continue
        d = os.path.realpath(q)
        folder = os.path.dirname(d).replace("/", "_").strip("_")
        dst = os.path.join(root, folder, os.path.basename(d))
        if dst not in seen:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if not os.path.lexists(dst):
                os.symlink(d, dst)
            seen[dst] = d
        rows.append((s, relkey(p), d, dst))
    with open(os.path.join(OUT, "links.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["set", "relkey", "source", "link"])
        w.writerows(rows)
    print("items", len(items), "missing", miss, "links", len(seen), "folders", len({os.path.dirname(x) for x in seen}))


if __name__ == "__main__":
    sys.exit(main())
