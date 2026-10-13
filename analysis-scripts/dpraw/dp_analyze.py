"""THROWAWAY research spike (branch spike-dpraw): questions 1 (black level part), 3, 4, 5 and 6 of the DPRaw brief.

Reads <scratch>/dpraw/out/disp.npz (dp_disp.py) and the ladder tables; prints the numbers and writes
<scratch>/dpraw/out/results.txt. Labels are physical (agent-made) labels, never human ratings.
Variant 0 = high-pass only (primary), variant 1 = 7 x 7 plane-px smoothing then the same high-pass.

Usage: dp_analyze.py <scratch>
"""

import sys

import numpy as np

import dp_lib as L

NTILE = 8  # tiles kept next to the AF box
CNEAR = 15.0  # |c| (px) window for the zero-crossing fit
CSIG = 30.0  # |c| (px) window for the noise estimate (the line fit is not exact beyond it)
NBOOT = 400
OUT = []


def p(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    OUT.append(s)


def boot_ci(vals):
    return np.percentile(vals, [2.5, 97.5])


def pair_stats(score, absc, idx, thr):
    """(correct, n) over all pairs of frames idx with |c| differing and both |c| < thr; score high = sharper"""
    i, j = np.triu_indices(len(idx), 1)
    a, b = idx[i], idx[j]
    ok = (absc[a] != absc[b]) & (absc[a] < thr) & (absc[b] < thr) & np.isfinite(score[a]) & np.isfinite(score[b])
    a, b = a[ok], b[ok]
    sharper_a = absc[a] < absc[b]
    ds = score[a] - score[b]
    corr = np.where(ds == 0, 0.5, ((ds > 0) == sharper_a).astype(float))
    return corr.sum(), len(corr)


def pair_acc(S, absc, thr, rng, zones_boot):
    """S [F, Z] scores (higher = sharper), absc [F, Z] |c| labels per zone. Accuracy over all pairs pooled over the zone columns with a bootstrap over
    frames (and over zones when zones_boot and Z > 1). Returns (acc, lo, hi, n_pairs, n_frames, n_zones)."""
    F, Z = S.shape
    allidx = np.arange(F)
    c0 = n0 = 0
    for z in range(Z):
        c, n = pair_stats(S[:, z], absc[:, z], allidx, thr)
        c0, n0 = c0 + c, n0 + n
    acc = c0 / n0 if n0 else np.nan
    bs = []
    for _ in range(NBOOT):
        idx = rng.integers(0, F, F)
        zs = rng.integers(0, Z, Z) if (zones_boot and Z > 1) else np.arange(Z)
        c = n = 0
        for z in zs:
            cc, nn = pair_stats(S[:, z], absc[:, z], idx, thr)
            c, n = c + cc, n + nn
        if n:
            bs.append(c / n)
    lo, hi = boot_ci(bs) if bs else (np.nan, np.nan)
    return acc, lo, hi, n0, F, Z


def main():
    scratch = sys.argv[1]
    rng = np.random.default_rng(1)
    D = L.load(scratch)
    st, disp, fr, pitch = D["stacks"], D["disp"], D["frames"], D["pitch"]
    d_all, pk_all, ed_all = disp["d"], disp["pk"], disp["edge"]  # [variant, frame, zone, ...]
    p("stacks (id: scene, iso, n frames):", {k: (v["scene"], v["iso"], len(v["rows"])) for k, v in sorted(st.items())})

    # ---- Q1 black level: optical-black means per track and ISO, B/A in flat zones
    p("\n== Q1 black level and B = AB - A")
    blk, flat = disp["blk"], disp["flat"]
    for k, s in sorted(st.items()):
        b = blk[s["rows"]]
        p(
            "stack %d ISO %d: OB mean AB %.1f, A %.1f (diff %.2f DN; G1 and G2 differ by %.2f); B/A mean in the 25%% flattest tiles, black from OB: median %.3f (range %.3f..%.3f, n=%d frames)"
            % (
                k,
                s["iso"],
                b[:, 0].mean(),
                b[:, 1].mean(),
                (b[:, 0] - b[:, 1]).mean(),
                np.abs(b[:, :, 0] - b[:, :, 1]).mean(),
                np.median(flat[s["rows"]]),
                flat[s["rows"]].min(),
                flat[s["rows"]].max(),
                len(s["rows"]),
            )
        )

    # ---- tile choice on the ISO 100 stack 63 (variant 0): median peak correlation of the combined G1+G2 estimate
    s63 = st[63]
    medpk = np.median(pk_all[0][s63["rows"], :, 2], axis=0)
    order = [z for z in np.argsort(-medpk) if z != L.AF_ZONE]
    tiles = [int(z) for z in order[:NTILE]]
    zones = [L.AF_ZONE] + tiles
    p(
        "\ntile choice on stack 63 (ISO 100, 16 frames), median peak NCC per tile (row-major 5 rows x 7 cols, tile 17 = AF box):"
    )
    for j in range(5):
        p("  " + " ".join("%.2f" % medpk[j * 7 + i] for i in range(7)))
    p(
        "chosen zones (AF box 17 + top %d tiles): %s; their median peak NCC %s"
        % (NTILE, zones, [round(float(medpk[z]), 2) for z in zones])
    )

    # depth of each zone: the AF box uses the label z (gd_z peak); a tile uses the peak of its own A+B sharpness over the
    # ISO 100 stack (mean squared second difference, same peak rule as box_std), independent of any disparity
    sh = disp["sh"]
    zlab = {}
    for z in range(35):
        sc = sh[s63["rows"], z]
        zlab[z] = L.peak_focus(s63["dfs"], (sc - np.percentile(sc, 10)) / np.median(sc) * 10)
    p("AF box: sharpness-peak z %.2f mm vs label z (gd_z peak) %.2f mm" % (zlab[L.AF_ZONE], s63["z"]))
    zlab[L.AF_ZONE] = s63["z"]
    p("tile sharpness-peak z (mm): %s" % {z: round(zlab[z], 1) for z in tiles})

    def zc(sid, z):
        """c_signed (px) of zone z in stack sid: the label c for the AF box, else the blur-disc formula with the tile's z"""
        s = st[sid]
        if z == L.AF_ZONE:
            return s["c"]
        return np.asarray(L.blur_disc_px(s["dfs"], zlab[z], s["fl"], s["fnum"], pitch))

    # ---- Q3 alpha
    p(
        "\n== Q3 disparity = alpha * c_signed + offset (raw px; c in px, physical agent-made labels), stacks ISO 100 (63) and ISO 800 (64)"
    )
    fits = {}
    for v in (0, 1):
        for sid in (63, 64):
            s = st[sid]
            for z in zones:
                c = zc(sid, z)
                d = d_all[v][s["rows"], z, 2]
                a, b, rms, se, n = L.ols(c, d)
                ab = []
                for _ in range(NBOOT):
                    ii = rng.integers(0, n, n)
                    ab.append(L.ols(c[ii], d[ii])[0] if len(np.unique(c[ii])) > 2 else np.nan)
                lo, hi = boot_ci(np.array(ab)[np.isfinite(ab)])
                m = np.abs(c) <= 30
                a30, b30, *_ = L.ols(c[m], d[m])
                fits[(v, sid, z)] = (a, b, rms, a30, b30)
                if v == 0 or z == L.AF_ZONE:
                    p(
                        "variant %d stack %d zone %2d: alpha %.3f [%.3f, %.3f] offset %+.2f px rms resid %.2f px n=%d | |c|<=30: alpha %.3f offset %+.2f"
                        % (v, sid, z, a, lo, hi, b, rms, n, a30, b30)
                    )
    for v in (0, 1):
        for sid in (63, 64):
            al = np.array([fits[(v, sid, z)][0] for z in tiles])
            p(
                "variant %d stack %d tiles alpha: median %.3f range %.3f..%.3f (n=%d tiles)"
                % (v, sid, np.median(al), al.min(), al.max(), len(al))
            )
    # G1 vs G2 alpha at the box
    for sid in (63, 64):
        s = st[sid]
        for g in (0, 1):
            a, b, rms, se, n = L.ols(s["c"], d_all[0][s["rows"], L.AF_ZONE, g])
            p("stack %d AF box %s only: alpha %.3f offset %+.2f" % (sid, ("G1", "G2")[g], a, b))
    for sid in (68, 69, 2, 4):
        s = st[sid]
        a, b, rms, se, n = L.ols(s["c"], d_all[0][s["rows"], L.AF_ZONE, 2])
        p(
            "extra stack %d (scene %d, ISO %d, f/%.1f) AF box only: alpha %.3f offset %+.2f rms %.2f n=%d"
            % (sid, s["scene"], s["iso"], s["fnum"], a, b, rms, n)
        )

    # ---- Q4 zero crossing vs gd_z peak and box_std peak (ISO 100, stack 63)
    p(
        "\n== Q4 z at the disparity zero crossing (stack 63, ISO 100, frames with |c| <= %g px) vs gd_z peak (labels z) and box_std peak"
        % CNEAR
    )
    z_lab = s63["z"]
    sd = L.reading(fr, s63["files"], "box_std")
    z_std = L.peak_focus(s63["dfs"], (sd - np.nanpercentile(sd, 10)) / np.nanmedian(sd) * 10)
    cz = lambda zz: float(L.blur_disc_px(zz, z_lab, s63["fl"], s63["fnum"], pitch))  # c (px) of a lens set at zz
    p(
        "z from gd_z peak (labels z_mm) %.2f mm; z from box_std peak %.2f mm (difference %+.2f mm = %+.2f px of c); pitch %.3f um"
        % (z_lab, z_std, z_std - z_lab, cz(z_std), pitch * 1000)
    )
    zdp = {}
    for v in (0, 1):
        for z in zones:
            d = d_all[v][s63["rows"], z, 2]
            m = np.abs(zc(63, z)) <= CNEAR
            x0, sx, n = L.root_fit(s63["dfs"][m], d[m])
            zdp[(v, z)] = (x0, sx)
            czz = float(L.blur_disc_px(x0, zlab[z], s63["fl"], s63["fnum"], pitch))
            if v == 0 or z == L.AF_ZONE:
                p(
                    "variant %d zone %2d: z_disparity %.2f +- %.2f mm (n=%d frames, |c|<=%g); minus %s %+.2f mm (%+.2f px c)%s"
                    % (
                        v,
                        z,
                        x0,
                        sx,
                        n,
                        CNEAR,
                        "gd_z peak" if z == L.AF_ZONE else "tile sharpness peak",
                        x0 - zlab[z],
                        czz,
                        ("; minus box_std peak %+.2f mm" % (x0 - z_std)) if z == L.AF_ZONE else "",
                    )
                )
    dz = np.array([zdp[(0, z)][0] - zlab[z] for z in zones])
    dc = np.array([float(L.blur_disc_px(zdp[(0, z)][0], zlab[z], s63["fl"], s63["fnum"], pitch)) for z in zones])
    p(
        "variant 0 over the %d zones: z_disparity - z_sharpness: mean %+.2f mm, sd %.2f mm, range %+.2f..%+.2f mm; in c px: mean %+.2f, sd %.2f, range %+.2f..%+.2f"
        % (len(zones), dz.mean(), dz.std(ddof=1), dz.min(), dz.max(), dc.mean(), dc.std(ddof=1), dc.min(), dc.max())
    )
    zt = np.array([zlab[z] for z in tiles])
    p(
        "tile depths from the sharpness peak span %.1f..%.1f mm (the AF box is at %.1f): the tiles are not on the AF-box plane"
        % (zt.min(), zt.max(), z_lab)
    )

    # ---- Q5 per ISO
    p(
        "\n== Q5 per ISO (scene 12, stacks 63..67, one stack per ISO): noise vs the ISO 100 line fit, zero-crossing z per stack, smallest |c| beyond 2 sigma"
    )
    for v in (0, 1):
        p("-- variant %d (%s)" % (v, "high-pass only" if v == 0 else "7x7 smoothing + high-pass"))
        for z in zones if v == 0 else [L.AF_ZONE] + tiles[:2]:
            for sid in (63, 64, 65, 66, 67):
                s = st[sid]
                c, d = zc(sid, z), d_all[v][s["rows"], z, 2]
                a100, b100 = fits[(v, 63, z)][0], fits[(v, 63, z)][1]
                res = d - (a100 * c + b100)
                m30 = np.abs(c) <= CSIG
                rms = float(np.sqrt(np.mean(res[m30] ** 2)))
                mad = float(1.4826 * np.median(np.abs(res[m30] - np.median(res[m30]))))
                mm = np.abs(c) <= CNEAR
                x0, sx, n = L.root_fit(s["dfs"][mm], d[mm])
                a, b, *_ = L.ols(c[m30], d[m30])
                big = np.abs(c) >= 10
                sgn = np.mean(np.sign(d[big]) == np.sign(c[big])) if big.any() else np.nan
                pkm = np.median(pk_all[v][s["rows"], z, 2])
                if z in (L.AF_ZONE,) + tuple(tiles[:2]) or True:
                    p(
                        "v%d zone %2d ISO %5d: sigma rms %.2f MAD %.2f px (n=%d, |c|<=%g); alpha(|c|<=30) %.3f (ISO100 %.3f); z_cross %.1f +- %.1f mm (minus zone z %+.1f mm = %+.1f px c, n=%d); c_min(2 sigma, MAD)=%.1f px, c_min(2 sigma, rms)=%.1f px; sign(d)=sign(c) at |c|>=10: %.2f (n=%d); median peak NCC %.2f"
                        % (
                            v,
                            z,
                            s["iso"],
                            rms,
                            mad,
                            m30.sum(),
                            CSIG,
                            a,
                            fits[(v, 63, z)][3],
                            x0,
                            sx,
                            x0 - zlab[z],
                            float(L.blur_disc_px(x0, zlab[z], s["fl"], s["fnum"], pitch)),
                            n,
                            2 * mad / max(abs(a100), 1e-9),
                            2 * rms / max(abs(a100), 1e-9),
                            sgn,
                            big.sum(),
                            pkm,
                        )
                    )
        # tile summary per ISO
    p("-- tile summary per ISO, variant 0 (median over the %d tiles of: sigma MAD, c_min) and variant 1" % NTILE)
    for v in (0, 1):
        for sid in (63, 64, 65, 66, 67):
            s = st[sid]
            sg, cm, zs = [], [], []
            for z in tiles:
                c = zc(sid, z)
                m30 = np.abs(c) <= CSIG
                d = d_all[v][s["rows"], z, 2]
                res = d - (fits[(v, 63, z)][0] * c + fits[(v, 63, z)][1])
                mad = 1.4826 * np.median(np.abs(res[m30] - np.median(res[m30])))
                sg.append(mad)
                cm.append(2 * mad / abs(fits[(v, 63, z)][0]))
                mm = np.abs(c) <= CNEAR
                zs.append(L.root_fit(s["dfs"][mm], d[mm])[0] - zlab[z])
            p(
                "v%d ISO %5d tiles: sigma MAD median %.2f px (range %.2f..%.2f); c_min median %.1f px (range %.1f..%.1f); z_cross - zone z median %+.1f mm (range %+.1f..%+.1f)"
                % (
                    v,
                    s["iso"],
                    np.median(sg),
                    min(sg),
                    max(sg),
                    np.median(cm),
                    min(cm),
                    max(cm),
                    np.median(zs),
                    min(zs),
                    max(zs),
                )
            )

    # ---- Q6 pair accuracy
    p(
        "\n== Q6 within-stack pair accuracy against the physical (agent-made) |c| labels; one stack per ISO, bootstrap over frames (%d reps) and over zones for the tile set"
        % NBOOT
    )
    p("pairs = all frame pairs of one stack with different |c|; 'both<T' = both frames have |c| < T px; ties count 0.5")
    read_cols = ["gd_z", "box_std", "raw_ew_share", "mg_p"]
    for sid in (63, 64, 65, 66, 67, 68, 69, 2, 4):
        s = st[sid]
        absc = np.abs(s["c"])[:, None]
        p("stack %d (scene %d, ISO %d, n=%d frames)" % (sid, s["scene"], s["iso"], len(absc)))
        for thr, nm in ((1e9, "all"), (6.0, "both<6"), (3.0, "both<3")):
            line = []
            for v in (0, 1):
                S = -np.abs(d_all[v][s["rows"], L.AF_ZONE : L.AF_ZONE + 1, 2])
                r = pair_acc(S, absc, thr, rng, False)
                line.append("DP v%d box %.3f [%.3f,%.3f] n=%d" % (v, r[0], r[1], r[2], r[3]))
            for col in read_cols:
                sc = L.reading(fr, s["files"], col)
                r = pair_acc(sc[:, None], absc, thr, rng, False)
                line.append("%s %.3f [%.3f,%.3f] n=%d" % (col, r[0], r[1], r[2], r[3]))
            if sid in (63, 64, 65, 66, 67):
                for v in (0, 1):
                    S = -np.abs(d_all[v][s["rows"]][:, tiles, 2])
                    r = pair_acc(S, np.abs(np.stack([zc(sid, z) for z in tiles], 1)), thr, rng, True)
                    line.append("DP v%d tiles(%d) %.3f [%.3f,%.3f] n=%d" % (v, len(tiles), r[0], r[1], r[2], r[3]))
            p("  %s: %s" % (nm, "; ".join(line)))
    open(sys.argv[1] + "/dpraw/out/results.txt", "w").write("\n".join(OUT) + "\n")


if __name__ == "__main__":
    main()
