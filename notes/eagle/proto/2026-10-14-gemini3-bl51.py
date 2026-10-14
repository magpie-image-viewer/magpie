# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round-3 check. Paths are placeholders: set them for your machine.
# Band Ladder at ISO 51200 (PHYSICAL ladder labels) with the octave-0 noise gain scaled by f0 (Gemini: 0.83).
import sys, importlib.util, numpy as np

sys.path.insert(0, "<repo>/analysis-scripts/bandladder")
import bl_lib as B

spec = importlib.util.spec_from_file_location("ev", "<repo>/analysis-scripts/bandladder/03_eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)
for var in ("A", "B"):
    stacks, cal = ev.load_stacks(var)
    for iso in (25600, 51200):
        sts = [s for s in stacks if s["iso"] == iso]
        for zone in (288, 576):
            out = []
            for f0 in (1.0, 0.88, 0.83):
                cor = n = c6 = n6 = ties = 0
                for st in sts:
                    g = st["g"]
                    E = g[["E%d_%d" % (k, zone) for k in range(5)]].to_numpy()
                    gk = np.array(cal[str(zone)]["g"]).copy()
                    gk[0] *= f0
                    x, P, sd = B.octave_x(
                        E,
                        g["mloc_%d" % zone].to_numpy(),
                        g["m_%d" % zone].to_numpy(),
                        float(np.median(g.raw_a_used)),
                        float(np.median(g.raw_bg)),
                        gk,
                        np.array(cal[str(zone)]["relsd"]),
                    )
                    sc = (x - np.median(x, 0)).sum(1)
                    a = g["c"].to_numpy()
                    i, j = ev.pair_idx(a)
                    pc = ev.pair_correct(sc, a, i, j)
                    m6 = (a[i] < 6) & (a[j] < 6)
                    cor += pc.sum()
                    n += len(pc)
                    c6 += pc[m6].sum()
                    n6 += m6.sum()
                    ties += (P[:, 0] <= 2 * sd[:, 0]).sum()
                out.append(
                    "f0 %.2f all %.3f lt6 %.3f (n6 %d) floored-oct0 %d" % (f0, cor / n, c6 / max(n6, 1), n6, ties)
                )
            print(var, iso, zone, " | ".join(out))
