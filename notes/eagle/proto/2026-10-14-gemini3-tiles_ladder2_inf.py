# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round-3 check. Paths are placeholders: set them for your machine.
# Ladder (PHYSICAL agent-made labels) check of the tile-median / trimmed-tile Green Detail band vs the whole-zone band.
# Zone 576 sensor px (288 plane px) and 288 (144); 4 x 4 tiles. Pair rules as the Band Ladder spike.
import os, sys, importlib.util
import numpy as np

sys.path.insert(0, "<repo>/analysis-scripts/bandladder")
import bl_lib as B

spec = importlib.util.spec_from_file_location("ev", "<repo>/analysis-scripts/bandladder/03_eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)
ZD = "<MAGPIE_DATA>/_scratch/bandladder/zones"
rng0 = np.random.default_rng(0)
w = rng0.standard_normal((416, 416))
GHP = float(np.mean((w - B._levels(w)[1])[100:300, 100:300] ** 2))
cache = {}


def tile_g(card, stem, zone, a, b):
    k = (card, stem, zone)
    if k not in cache:
        z = np.load(os.path.join(ZD, card, stem + ".npz"))
        g1 = z["g1"].astype(float) - float(z["black"])
        g2 = z["g2"].astype(float) - float(z["black"])
        s = B._s_plane(g1, g2, z["delta"])
        lv = B._levels(s)
        n = s.shape[0]
        h = zone // 4
        c = slice(n // 2 - h, n // 2 + h)
        hp2 = ((s - lv[1])[c, c]) ** 2
        m = np.maximum(B._box_mean(s / 2.0, 5), 0)
        pad = (n - m.shape[0]) // 2
        mm = np.pad(m, ((pad, n - m.shape[0] - pad),) * 2, mode="edge")[c, c]
        cache[k] = (hp2, mm)
    hp2, mm = cache[k]
    v = GHP * 2.0 * (a * mm + b)
    e = hp2 - v
    full = e.sum() / v.sum()
    q = e.shape[0] // 4
    t = np.array(
        [
            e[i * q : (i + 1) * q, j * q : (j + 1) * q].sum() / v[i * q : (i + 1) * q, j * q : (j + 1) * q].sum()
            for i in range(4)
            for j in range(4)
        ]
    )
    return full, t


for var in ("A", "B"):
    stacks, cal = ev.load_stacks(var)
    for zone in (288, 576):
        sts = [s for s in stacks if s["iso"] in (12800, 25600)]
        acc = {}
        for st in sts:
            g = st["g"]
            a_ = g["c"].to_numpy()
            i, j = ev.pair_idx(a_)
            n6 = (a_[i] < 6) & (a_[j] < 6)
            ap, bp = float(np.median(g.raw_a_used)), float(np.median(g.raw_bg))
            F, T = [], []
            for s_ in g["stem"]:
                f, t = tile_g(st["card"], s_, zone, ap, bp)
                F.append(f)
                T.append(t)
            F = np.array(F)
            T = np.array(T)
            x = np.log(np.maximum(T, 0) + 0.1)
            r = x - np.median(x, 0, keepdims=True)
            Tm = np.median(T, 0)
            w = (np.maximum(Tm, 0) + 0.1) ** 2 / (1 + 2 * np.maximum(Tm, 0))
            med = np.median(r, 1, keepdims=True)
            mad = 1.4826 * np.median(np.abs(r - med), 1, keepdims=True) + 1e-9
            keep = np.abs(r - med) <= 3 * mad
            sc = {
                "full": F,
                "tmed": np.median(r, 1),
                "trim": np.sort(r, 1)[:, 4:12].mean(1),
                "wmean": (r * w).sum(1) / w.sum(),
                "tmed_inf": (np.median(r[:, Tm > 0.3], 1) if (Tm > 0.3).sum() >= 4 else F),
                "trim_inf": (
                    np.sort(r[:, Tm > 0.3], 1)[
                        :, (Tm > 0.3).sum() // 4 : (Tm > 0.3).sum() - (Tm > 0.3).sum() // 4
                    ].mean(1)
                    if (Tm > 0.3).sum() >= 4
                    else F
                ),
                "hybrid3": np.where(keep, r * (Tm + 0.1), 0).sum(1) / np.where(keep, Tm + 0.1, 0).sum(1),
            }
            for k, v in sc.items():
                pc = ev.pair_correct(v, a_, i, j)
                acc.setdefault(k, []).append((pc[n6].sum(), n6.sum(), pc.sum(), len(pc)))
        base = np.array(acc["full"])
        idx = np.random.default_rng(3).integers(0, len(sts), (2000, len(sts)))
        out = "labels %s zone %d: " % (var, zone)
        for k, r in acc.items():
            r = np.array(r)
            d6 = r[idx, 0].sum(1) / r[idx, 1].sum(1) - base[idx, 0].sum(1) / base[idx, 1].sum(1)
            dA = r[idx, 2].sum(1) / r[idx, 3].sum(1) - base[idx, 2].sum(1) / base[idx, 3].sum(1)
            out += "%s lt6 %.3f [%+.3f,%+.3f] all %.3f [%+.3f,%+.3f]; " % (
                k,
                r[:, 0].sum() / r[:, 1].sum(),
                *np.percentile(d6, [2.5, 97.5]),
                r[:, 2].sum() / r[:, 3].sum(),
                *np.percentile(dA, [2.5, 97.5]),
            )
        print(out, flush=True)
