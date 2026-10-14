# THROWAWAY spike code (Band Ladder per-ISO octave noise calibration, 2026-10-14). Not runtime. numpy and pandas only.
"""Does a per-ISO, per-octave noise factor f_k (g_k -> g_k f_k in octave_x) beat the fixed white-noise gains G_CAL?

Why: at high ISO the noise is not white (a mild low-pass from ISO 51200, upstream of the C-RAW codec), so the fixed g_0
over-subtracts octave 0 and the reading floors (notes/eagle/2026-10-14-gemini-high-iso-review-3.md, 3.3 and 5).

Estimate: on the defocused frames (|c| > CAL_C px) of a stack the signal excess is small, so E_k is mostly noise; the
factor of a stack is f_k = sum E_k / sum (g_k v) over those frames, v = 2 (a mloc + b) with the stack's pooled noise line
(as octave_x). The factor of an ISO is the mean over its calibration stacks; the CI of the factor is a stack bootstrap.
Scoring (leave-one-stack-out): the held-out stack is scored with g_k f_k(ISO) calibrated on the OTHER stacks of the same
ISO and zone; the calibration frames of a stack are never scored in that stack's own calibration. Variants: fixed (G_CAL),
cal (all five octaves), cal0 (octave 0 only), const0.88 (eagle's constant on octave 0). With only one stack left at an ISO
the calibration is a single stack (51200: two stacks, flagged). A second leave-one-scene-out column is reported because the
two stacks of a scene share the scene (the held-out scene is removed from the calibration; impossible at 51200).

Labels: PHYSICAL (agent-made) blur-disc labels of the ladders spike (variant A) or the variant-B labels; no human rating
is read. Metric and bootstrap as 03_eval.py (pairs with |dlog2 c| > 0.28; tie 0.5; pooled over stacks; 2000-draw stack
bootstrap; paired differences on the same resample). Floored = frames with P_0 <= 2 sd_0 (the octave-0 value sits on its floor).

Run: python 07_octave_noise_cal.py [A|B]   (env MAGPIE_DATA); writes octcal_<variant>.md to $MAGPIE_DATA/_scratch/bandladder
"""

import importlib.util
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bl_lib as B  # noqa: E402

spec = importlib.util.spec_from_file_location("ev", os.path.join(HERE, "03_eval.py"))
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

CAL_C = 40.0  # px; frames with |c| above this are the calibration frames
BANDS = (6400, 12800, 25600, 51200)
VARIANTS = ("fixed", "cal", "cal01", "cal0", "ratio0", "const0.88")
DRAWS = 2000


def frame_arrays(st, zone):
    """E (n, 5), mloc, m, pooled noise line (a, b) and |c| of one stack and zone"""
    g = st["g"]
    E = g[["E%d_%d" % (k, zone) for k in range(B.NOCT)]].to_numpy()
    return (
        E,
        g["mloc_%d" % zone].to_numpy(),
        g["m_%d" % zone].to_numpy(),
        float(np.median(g.raw_a_used)),
        float(np.median(g.raw_bg)),
        g["c"].to_numpy(),
    )


def stack_factor(st, zone, g0):
    """f_k of one stack: sum of E_k over the calibration frames / sum of g_k v; None when the stack has none"""
    E, mloc, m, a, b, c = frame_arrays(st, zone)
    u = (c > CAL_C) & np.isfinite(E).all(axis=1) & (m > 0)
    if not u.any():
        return None
    v = 2.0 * (a * mloc[u] + b)
    return E[u].sum(axis=0) / (g0[None, :] * v[:, None]).sum(axis=0)


def score_stack(st, zone, g, relsd):
    """per variant-g: (pair counts [all correct, all n, lt6 correct, lt6 n], floored frames and frames in the three |c| bands (< 6, 6 to CAL_C, > CAL_C))"""
    E, mloc, m, a, b, c = frame_arrays(st, zone)
    x, P, sd = B.octave_x(E, mloc, m, a, b, g, relsd)
    sc = (x - np.median(x, axis=0)).sum(axis=1)
    i, j = ev.pair_idx(c)
    pc = ev.pair_correct(sc, c, i, j)
    m6 = (c[i] < 6) & (c[j] < 6)
    fl = P[:, 0] <= 2 * sd[:, 0]
    bands = (c < 6, (c >= 6) & (c <= CAL_C), c > CAL_C)  # near focus, middle, calibration frames
    return (
        np.array([pc.sum(), len(pc), pc[m6].sum(), m6.sum()]),
        np.array([int((fl & q).sum()) for q in bands]),
        np.array([int(q.sum()) for q in bands]),
    )


def boot_idx(n, rng):
    return rng.integers(0, n, (DRAWS, n))


def ci(v):
    return np.percentile(v, [2.5, 97.5])


def acc(cnt, idx, col):
    """pooled accuracy (correct / pairs) of the resampled stacks idx (draws, n) for count columns (col, col + 1)"""
    return cnt[idx][:, :, col].sum(1) / np.maximum(cnt[idx][:, :, col + 1].sum(1), 1)


def main():
    variant = sys.argv[1] if len(sys.argv) > 1 else "A"
    stacks, cal = ev.load_stacks(variant)
    lines = []

    def w(s=""):
        print(s)
        lines.append(s)

    w(
        "# Band Ladder per-ISO octave noise calibration, labels variant %s (PHYSICAL agent labels, not human ratings)"
        % variant
    )
    w("")
    w(
        "Calibration frames |c| > %g px; leave-one-stack-out (LOSO) and leave-one-scene-out (LOSceneO); %d-draw stack bootstrap."
        % (CAL_C, DRAWS)
    )
    for zone in (288, 576):
        g0 = np.array(cal[str(zone)]["g"])
        relsd = np.array(cal[str(zone)]["relsd"])
        w("")
        w("## Zone %d px" % zone)
        for iso in BANDS:
            sts = [s for s in stacks if s["iso"] == iso]
            n = len(sts)
            F = [stack_factor(s, zone, g0) for s in sts]
            ok = [f is not None for f in F]
            w("")
            w("### ISO %d: %d stacks, %d scenes" % (iso, n, len({s["scene"] for s in sts})))
            if n < 2:
                w("only one stack: no leave-one-out, skipped")
                continue
            Fa = np.array([f for f in F if f is not None])
            rng = np.random.default_rng(7)
            bi = rng.integers(0, len(Fa), (DRAWS, len(Fa)))
            fm = Fa.mean(0)
            fb = Fa[bi].mean(1)
            w(
                "f_k (all %d stacks with calibration frames; mean over stacks, 95%% CI): " % len(Fa)
                + "  ".join("f%d %.3f [%.3f, %.3f]" % (k, fm[k], *ci(fb[:, k])) for k in range(B.NOCT))
            )
            w(
                "per-stack f_0: "
                + " ".join("%.3f" % f[0] for f in Fa)
                + "   calibration frames per stack: "
                + " ".join(str(int((s["g"].c > CAL_C).sum())) for s in sts)
            )
            # LOSO and LOSceneO scoring
            res = {}
            for mode in ("stack", "scene"):
                cnt = {v: np.zeros((n, 4)) for v in VARIANTS}
                flo = {v: np.zeros((n, 3), int) for v in VARIANTS}
                frm = np.zeros((n, 3), int)
                fs = []
                for h, st in enumerate(sts):
                    if mode == "stack":
                        tr = [f for q, f in enumerate(F) if q != h and f is not None]
                    else:
                        tr = [f for q, f in enumerate(F) if sts[q]["scene"] != st["scene"] and f is not None]
                    if not tr:
                        cnt = None
                        break
                    f = np.mean(tr, axis=0)
                    fs.append(f)
                    f0 = np.ones(B.NOCT)
                    f0[0] = f[0]
                    c88 = np.ones(B.NOCT)
                    c88[0] = 0.88
                    f01 = np.ones(B.NOCT)
                    f01[:2] = f[:2]
                    r0 = np.ones(B.NOCT)
                    r0[0] = f[0] / f[1]  # octave 0 relative to octave 1 (absorbs a noise-line error shared by both)
                    for v, fk in (
                        ("fixed", np.ones(B.NOCT)),
                        ("cal", f),
                        ("cal01", f01),
                        ("cal0", f0),
                        ("ratio0", r0),
                        ("const0.88", c88),
                    ):
                        cnt[v][h], flo[v][h], frm[h] = score_stack(st, zone, g0 * fk, relsd)
                if cnt is None:
                    w("LOSceneO impossible (one scene)")
                    continue
                res[mode] = (cnt, flo, frm)
            for mode, (cnt, flo, frm) in res.items():
                w("")
                w(
                    "%s: pair accuracy, floored octave-0 frames (held-out stacks; %d frames; all pairs %d, lt6 pairs %d)"
                    % (
                        "LOSO" if mode == "stack" else "LOSceneO",
                        frm.sum(),
                        cnt["fixed"][:, 1].sum(),
                        cnt["fixed"][:, 3].sum(),
                    )
                )
                w(
                    "| variant | all acc [95%% CI] | all d vs fixed [CI] | lt6 acc [95%% CI] | lt6 d vs fixed [CI] | floored near / mid / far (of %s) |"
                    % " / ".join(str(x) for x in frm.sum(0))
                )
                w("|---|---|---|---|---|---|")
                rb = boot_idx(n, np.random.default_rng(11))
                for v in VARIANTS:
                    row = [v]
                    for col in (0, 2):
                        a_v, a_f = acc(cnt[v], rb, col), acc(cnt["fixed"], rb, col)
                        p = cnt[v][:, col].sum() / max(cnt[v][:, col + 1].sum(), 1)
                        row.append("%.3f [%.3f, %.3f]" % (p, *ci(a_v)))
                        if v == "fixed":
                            row.append("-")
                        else:
                            pf = cnt["fixed"][:, col].sum() / max(cnt["fixed"][:, col + 1].sum(), 1)
                            row.append("%+.3f [%+.3f, %+.3f]" % (p - pf, *ci(a_v - a_f)))
                    row.append(" / ".join(str(x) for x in flo[v].sum(0)))
                    w("| " + " | ".join(row) + " |")
    open(os.path.join(ev.OUT, "octcal_%s.md" % variant), "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
