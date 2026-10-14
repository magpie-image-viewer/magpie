# PROTOTYPE, not runtime code. Paths point at the local scratch copies; set them for your machine.
# Scratch check (eagle 2026-10-14): Vollath F4 vs model-subtracted fine energy on the ladder zones (288 / 576 px).
# Labels: physical (agent-made) ladder labels, variants A and B. Same pair rules as the Band Ladder spike (03_eval).
import os, sys, importlib.util
import numpy as np

sys.path.insert(0, "<repo>/analysis-scripts/bandladder")
import bl_lib as B  # noqa

spec = importlib.util.spec_from_file_location("ev", "<repo>/analysis-scripts/bandladder/03_eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)
ZD = "<MAGPIE_DATA>/_scratch/bandladder/zones"
cache = {}


def feats(card, stem, zone):
    key = (card, stem, zone)
    if key in cache:
        return cache[key]
    z = np.load(os.path.join(ZD, card, stem + ".npz"))
    g1 = z["g1"].astype(float) - float(z["black"])
    g2 = z["g2"].astype(float) - float(z["black"])
    s = B._s_plane(g1, g2, z["delta"])
    n = s.shape[0]
    h = zone // 4  # half side in plane px
    c = slice(n // 2 - h, n // 2 + h)
    sz = s[c, c] - s[c, c].mean()
    m = s[c, c].mean() / 2.0
    g1x = np.mean(sz[:, :-1] * sz[:, 1:])
    g2x = np.mean(sz[:, :-2] * sz[:, 2:])
    g1y = np.mean(sz[:-1, :] * sz[1:, :])
    g2y = np.mean(sz[:-2, :] * sz[2:, :])
    f4 = 0.5 * ((g1x - g2x) + (g1y - g2y))
    lv = B._levels(s)
    hp = (s - lv[1])[c, c]  # S - Gauss(1 plane px): the gd_z band
    out = (f4, float(np.mean(hp**2)), m)
    cache[key] = out
    return out


def run(variant):
    stacks, cal = ev.load_stacks(variant)
    # white-noise gain of S - G(1): unit-variance S
    rng = np.random.default_rng(0)
    w = rng.standard_normal((416, 416))
    ghp = float(np.mean((w - B._levels(w)[1])[100:300, 100:300] ** 2))
    for zone in (288, 576):
        for grp, isos in (("12800+25600", (12800, 25600)), ("6400", (6400,)), ("51200", (51200,))):
            sts = [s for s in stacks if s["iso"] in isos]
            acc = {}
            for st in sts:
                g = st["g"]
                a = g["c"].to_numpy()
                i, j = ev.pair_idx(a)
                n6 = (a[i] < 6) & (a[j] < 6)
                F = np.array([feats(st["card"], s_, zone) for s_ in g["stem"]])
                ap, bp = float(np.median(g.raw_a_used)), float(np.median(g.raw_bg))
                m = F[:, 2]
                v = 2.0 * (ap * np.maximum(m, 0) + bp)
                sc = {"f4_rel": F[:, 0] / m**2, "hp_rel": (F[:, 1] - ghp * v) / m**2, "gd_z_rt": g.gd_z.to_numpy()}
                for k, x in sc.items():
                    pc = ev.pair_correct(x, a, i, j)
                    acc.setdefault(k, []).append((pc[n6].sum(), n6.sum(), pc.sum(), len(pc)))
            base = np.array(acc["hp_rel"])
            idx = np.random.default_rng(3).integers(0, len(sts), (2000, len(sts)))
            print(
                "variant %s zone %d ISO %s stacks %d lt6 pairs %d"
                % (variant, zone, grp, len(sts), int(base[:, 1].sum()))
            )
            for k, r in acc.items():
                r = np.array(r)
                d = r[idx, 0].sum(1) / np.maximum(r[idx, 1].sum(1), 1) - base[idx, 0].sum(1) / np.maximum(
                    base[idx, 1].sum(1), 1
                )
                lo, hi = np.percentile(d, [2.5, 97.5])
                print(
                    "  %-8s lt6 %.3f (vs hp_rel [%+.3f,%+.3f]) all %.3f"
                    % (k, r[:, 0].sum() / max(r[:, 1].sum(), 1), lo, hi, r[:, 2].sum() / r[:, 3].sum())
                )


run("A")
run("B")
