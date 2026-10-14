# PROTOTYPE, not runtime code. Paths point at the local scratch copies; set them for your machine.
# Scratch check (eagle 2026-10-14): band-combination weights on the stored Band Ladder features.
# Compares equal log-floor sum (Band Ladder), linear equal sum, Fisher weights (derived), Gemini's f^2/std weights.
# Labels: physical (agent-made) ladder labels, variant A (gd_z-peak zero) and B (box_std-peak zero). No human labels.
import os, sys
import numpy as np

sys.path.insert(0, "<repo>/analysis-scripts/bandladder")
import bl_lib as B  # noqa
import importlib.util

spec = importlib.util.spec_from_file_location("ev", "<repo>/analysis-scripts/bandladder/03_eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

SIG = np.array(B.SIGMAS)
F = 1.0 / (2 * np.pi * np.sqrt(SIG[:-1] * SIG[1:]))  # octave centre frequency, cycles per plane px (approx)


def scores(st, zone, cal):
    g = st["g"]
    E = g[["E%d_%d" % (k, zone) for k in range(B.NOCT)]].to_numpy()
    mloc, m = g["mloc_%d" % zone].to_numpy(), g["m_%d" % zone].to_numpy()
    a_p, b_p = float(np.median(g.raw_a_used)), float(np.median(g.raw_bg))
    gk, rel = np.array(cal[str(zone)]["g"]), np.array(cal[str(zone)]["relsd"])
    x, P, sd = B.octave_x(E, mloc, m, a_p, b_p, gk, rel)
    out = {"band_ladder": (x - np.median(x, 0)).sum(1)}
    ref = np.median(P, 0)  # burst-median relative excess per octave
    noise = np.median(sd / rel[None, :], 0)  # relative noise power per octave (sd = noise * relsd)
    refp = np.maximum(ref, 1e-12)
    out["lin_equal"] = ((P - ref) / refp).sum(1)
    snr = np.maximum(ref, 0) / noise
    # Fisher (derived): w_b = f_b^2 * SNR^2 / (1 + SNR)^2 / relsd_b^2 on relative deviations (P - ref) / ref
    w = F**2 * snr**2 / (1 + snr) ** 2 / rel**2
    out["fisher"] = (((P - ref) / refp) * w).sum(1)
    # Fisher without the f^2 factor (pure SNR weighting)
    w0 = snr**2 / (1 + snr) ** 2 / rel**2
    out["snr_only"] = (((P - ref) / refp) * w0).sum(1)
    # Gemini: weights f^2 / std(P across frames), LOO reference, linear
    K = len(P)
    loo = (P.sum(0, keepdims=True) - P) / (K - 1)
    wg = F**2 / (P.std(0) + 1e-12)
    out["gemini"] = (wg * (P - loo)).sum(1)
    out["oct1"] = x[:, 1]
    out["gd_z"] = g.gd_z.to_numpy()
    return out


def run(variant):
    stacks, cal = ev.load_stacks(variant)
    for zone in (288, 576):
        for grp, isos in (("12800+25600", (12800, 25600)), ("6400", (6400,))):
            sts = [s for s in stacks if s["iso"] in isos]
            rows = {}
            for s in sts:
                a = s["g"]["c"].to_numpy()
                i, j = ev.pair_idx(a)
                n6 = (a[i] < 6) & (a[j] < 6)
                sc = scores(s, zone, cal)
                for k, v in sc.items():
                    pc = ev.pair_correct(v, a, i, j)
                    rows.setdefault(k, []).append((pc[n6].sum(), n6.sum(), pc.sum(), len(pc)))
            names = list(rows)
            arr = {k: np.array(v) for k, v in rows.items()}
            rng = np.random.default_rng(3)
            n = len(sts)
            idx = rng.integers(0, n, (2000, n))
            base = arr["band_ladder"]
            line = []
            for k in names:
                r = arr[k]
                acc6 = r[:, 0].sum() / r[:, 1].sum()
                accA = r[:, 2].sum() / r[:, 3].sum()
                d = r[idx, 0].sum(1) / r[idx, 1].sum(1) - base[idx, 0].sum(1) / base[idx, 1].sum(1)
                lo, hi = np.percentile(d, [2.5, 97.5])
                line.append(
                    "%s lt6 %.3f (vs BL %+.3f [%+.3f,%+.3f]) all %.3f"
                    % (k, acc6, acc6 - base[:, 0].sum() / base[:, 1].sum(), lo, hi, accA)
                )
            print("variant %s zone %d ISO %s stacks %d lt6 pairs %d" % (variant, zone, grp, n, int(base[:, 1].sum())))
            for l in line:
                print("  " + l)


if __name__ == "__main__":
    run("A")
    run("B")
