# THROWAWAY spike code (virtual AF boxes on the f/4 ladders, 2026-10-14). Not runtime. numpy and pandas only.
"""Phase 2, step B: run the runtime's RAW Box measurement on every kept patch of every frame of its scene.

For each (patch, frame) the frame's row of frames.csv is copied with af_boxes set to the patch and rawgate.add_to_row
(the runtime's own RAW step: RAW Box, noise, RAW Detail, RAW Edge Width) is called on the CR3 (read only). The whole
table of patch rows then goes through rawgate.score_frames (the Frame Noise chain and the merged model, as af_field.py
does; the Registered Green Detail term needs the burst registration and is off, so mg_p is the base merged11u p, the
same as mg_p_base of frames.csv) and cppmodel.box_level (the level of the patch). Frames whose level is noedge also get the
No-Edge fill variants of noedge_lib.py (levels A_min, A_p1, B_med, B_fap, B_fapq, C_drop) with the constants of 03_f4_variants.py.
The physical blur disc c of every (patch, frame) is ladders_lib.blur_disc_px of the smoothed lens distance of the frame
(labels.csv) against the patch distance of patches.csv, the focal length and f-number of the frame.

Output: LADDERS_OUT/patch_rows.csv. Run: python 05_patch_measure.py (env as 04_patch_select.py; the CR3 root LADDERS_RAW).
"""

import csv
import importlib.util
import os
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "analysis-scripts", "noedge"))
import ladders_lib as L  # noqa: E402

RAW_ROOT = os.environ["LADDERS_RAW"]
KEEP = (  # columns of a patch row that the rest of the spike reads
    "raw_gate", "raw_why", "raw_a", "raw_a_se", "raw_bins", "raw_mw", "raw_bg", "raw_contam", "raw_nbits", "raw_sums",
    "raw_ew_x", "raw_ew_s", "raw_ew_se", "raw_ew_state", "raw_ew_core", "raw_ew_share", "raw_ms",
    "lum_r2post", "lum_z2_log10", "rb_rc",
    "rb_es_c50", "rb_es_n50", "rb_ob_q25", "rb_ob_med", "rb_ob_n", "rb_tiles_c", "rb_hf_n", "rb_tx_ok", "rb_p_tex",
    "rb_es_q75", "rb_noise_sigma", "rb_tiles",
)  # fmt: skip
_T = None


def init():
    global _T
    from field import cppbox, rawgate

    cppbox.load()
    rawgate.worker_init()
    _T = pd.read_csv(os.path.join(L.IN_DIR, "frames.csv"), low_memory=False)
    _T["key"] = _T["dir"].astype(str) + "/" + _T["file"].astype(str)
    _T = _T.set_index("key")


def one(job):
    """(pid, path, row columns KEEP) of one patch on one frame"""
    from field import rawgate

    pid, path, box = job
    r = _T.loc[path].to_dict()
    r["af_boxes"] = "%d,%d,%d,%d" % box
    r["af_mode"] = "single"
    rawgate.add_to_row(os.path.join(RAW_ROOT, path), r)
    return pid, path, {k: r.get(k) for k in KEEP}


def load_variants():
    spec = importlib.util.spec_from_file_location(
        "f4v", os.path.join(REPO, "analysis-scripts", "noedge", "03_f4_variants.py")
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    labs = [q for q in csv.DictReader(open(os.path.join(L.OUT_DIR, "labels.csv"))) if q["c_px_signed"] != ""]
    pat = pd.read_csv(os.path.join(L.OUT_DIR, "patches.csv"))
    r0 = pd.read_csv(os.path.join(L.IN_DIR, "frames.csv"), nrows=1).iloc[0]
    pitch = float(r0["sensor_diag"]) / np.hypot(float(r0["img_w"]), float(r0["img_h"]))
    by_scene = {}
    for q in labs:
        by_scene.setdefault(int(q["scene"]), []).append(q)
    jobs, meta = [], {}
    for _, p in pat.iterrows():
        for q in by_scene.get(int(p["scene"]), []):
            jobs.append((p["pid"], q["path"], (int(p["x0"]), int(p["y0"]), int(p["x1"]), int(p["y1"]))))
            c = float(
                L.blur_disc_px(float(q["d_f_smooth_mm"]), float(p["d_mm"]), float(q["fl_mm"]), float(q["fnum"]), pitch)
            )
            meta[(p["pid"], q["path"])] = dict(
                pid=p["pid"], scene=int(p["scene"]), size=p["size"], cls=p["cls"], contrast=p["contrast"], coherence=p["coherence"],
                stack=int(q["stack"]), idx=int(q["idx"]), iso=float(q["iso"]), fnum=float(q["fnum"]), path=q["path"], c=abs(c),
            )  # fmt: skip
    print("jobs", len(jobs), flush=True)
    with Pool(12, initializer=init) as pool:
        res = pool.map(one, jobs, chunksize=16)
    rows = []
    for pid, path, vals in res:
        d = dict(meta[(pid, path)])
        d.update(vals)
        rows.append(d)
    df = pd.DataFrame(rows)
    # score: the table needs the columns the runtime scorer reads from frames.csv (Model, iso, fnum, af_mode, ...)
    t = pd.read_csv(os.path.join(L.IN_DIR, "frames.csv"), low_memory=False)
    t["path"] = t["dir"].astype(str) + "/" + t["file"].astype(str)
    t = t.set_index("path")
    for col in t.columns:
        if col not in df.columns:
            df[col] = df["path"].map(t[col])
    df["box_backend"] = "cpp"
    df["af_mode"] = "single"
    from field import cppmodel, rawgate

    rawgate.score_frames(df)
    recs = df.to_dict("records")
    lv = [cppmodel.box_level(r) for r in recs]
    df["mg_p"] = [a for a, _ in lv]
    df["level"] = [b for _, b in lv]
    recs = df.to_dict("records")
    # No-Edge fill variants
    N = importlib.import_module("noedge_lib")
    f4 = load_variants()
    fs, M4 = f4.fit_constants()
    for v in N.VARIANTS:
        df[v] = ""
    for i, r in enumerate(recs):
        if r.get("level") == "noedge":
            kind, f, rgd = N.inputs_of(r)
            if kind == "noedge" and f is not None:
                for v in N.VARIANTS:
                    df.at[i, v] = N.level_of(N.variant_p(v, f, 0.0, fs, M4))
    keep = [
        c
        for c in df.columns
        if c in KEEP
        or c
        in (
            "pid",
            "scene",
            "size",
            "cls",
            "contrast",
            "coherence",
            "stack",
            "idx",
            "iso",
            "fnum",
            "path",
            "c",
            "mg_p",
            "level",
            "mg_why",
            "raw_a_used",
        )
        or c in N.VARIANTS
    ]
    df[keep].to_csv(os.path.join(L.OUT_DIR, "patch_rows.csv"), index=False)
    print(df["level"].value_counts().to_dict())


if __name__ == "__main__":
    main()
