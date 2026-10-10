# THROWAWAY spike code (RAW Edge Width, proposed; 2026-10-10). Not runtime. numpy only.
"""D0: synthetic reproduction of eagle's numbers with the port (ew.py).

Runs eagle's own tests 0-7 (type invariance, pure-noise null in 32 zones, steps, short steps, low contrast, twigs, bokeh,
R x B) with the same RNG order, then eagle's contrast-to-noise table (cnr.py: d' of s 0.75 vs 1.2 sensor px). Writes the
output to $EW_OUT/d0_synth.txt and compares it line by line with eagle's run3.txt (s_hat to 0.02 sensor px, same states).

Usage: d0_synth.py <path to eagle's run3.txt>
"""

import math
import os
import re
import sys

import numpy as np

import ew

RUNS = []  # (label, iso, readings) of every synthetic run, for the null count


def synth_run():
    rng = np.random.default_rng(20261010)
    n = 96  # half-res samples per side (192 sensor px zone)
    ctr = (n, n)  # zone centre in sensor px
    print('ew.calibration (noise-free steps): s sensor px -> L1 = ln(E_f / E_m)')
    sg, l1 = ew.calibration()
    sf, sm, _ = ew.SCALES
    print('  table: ' + ', '.join(f'{s:.2f}:{v:.3f}' for s, v in zip(sg, l1)))
    print(
        '  continuous model 0.5 ln((s^2+SM^2)/(s^2+SF^2)): '
        + ', '.join(f'{s:.2f}:{0.5 * math.log(((s / 2) ** 2 + sm**2) / ((s / 2) ** 2 + sf**2)):.3f}' for s in sg)
    )

    def run(label, scene, iso, trials, pairs=(('G1', 'G2'),)):
        a, b0 = ew.noise_model(iso)
        b = {'R': 1.3 * b0, 'G1': b0, 'G2': b0, 'B': 1.3 * b0}
        res = [ew.reading(ew.render(n, scene(), a, b0, rng), a, b, pairs) for _ in range(trials)]
        RUNS.append((label, iso, res))
        states = [r['state'] for r in res]
        ys = np.array([r['y'] for r in res if r['state'] != 'none'])
        ses = np.array([r['se'] for r in res if r['state'] != 'none'])
        posts = np.array([r['y_post'] for r in res])
        s_med = 2 ** np.median(ys) if len(ys) else float('nan')
        print(
            f'  {label:44s} ISO {iso:6d}: states {dict((s, states.count(s)) for s in set(states))}; '
            f's_hat median {s_med:.2f} sensor px; sd(log2 s) MC {ys.std() if len(ys) > 1 else float("nan"):.3f}, '
            f'jackknife se median {np.median(ses) if len(ses) else float("nan"):.3f}; y_post mean {posts.mean():.2f} '
            f'(prior {math.log2(1.6):.2f}); core px median {np.median([r["n_core"] for r in res]):.0f}; '
            f'FDR median {np.median([r["fdr"] for r in res]):.3f}'
        )
        return res

    print('\n0. noise-free type invariance: s_hat (sensor px) and p for steps, thin lines (2 px wide) and texture')
    for s_true in (0.75, 1.2, 2.0, 3.0):
        row = []
        for label, sc in (
            ('step', ew.step_scene(s_true, 0.3, 1000.0, 600.0, ctr)),
            ('line', ew.line_scene(s_true, 2.0, 0.3, 1200.0, -600.0, ctr)),
            ('texture', ew.bokeh_scene(n, s_true, 150.0, 900.0, rng)),
        ):
            P = ew.render(n, sc, 0.0, 1e-6, rng)
            band = ew.noise_free_band(P) if label != 'texture' else np.pad(np.ones((n - 16, n - 16), bool), 8)
            est = ew.estimate_from_blocks(ew.band_sums(ew.cross_energy_maps(P, ('G1', 'G2')), band))
            row.append(f"{label} {2 ** est['y']:.2f} (p {est['p']:.2f})" if est else f'{label} n/a')
        print(f'  true s {s_true}: ' + '; '.join(row))

    T = 8
    print('\n1. pure noise (flat 800 DN): expect state none')
    for iso in (100, 1600, 12800, 25600):
        run('flat', lambda: lambda y, x: 800.0 + 0 * y, iso, T)

    print('\n2. long step C 600 on 1000 DN (whole zone), true s sensor px 0.75 / 1.2 / 2.0 / 3.0')
    for iso in (1600, 12800):
        for s in (0.75, 1.2, 2.0, 3.0):
            run(f'step s {s}', lambda s=s: ew.step_scene(s, rng.uniform(0, math.pi), 1000.0, 600.0, ctr), iso, T)

    print('\n3. short step pieces at ISO 12800 (S1 failure regime): C 600, edge length 25 / 50 / 100 half px')
    for hl in (25, 50, 100):
        for s in (0.75, 2.0):
            run(
                f'short step s {s} length {hl} half px',
                lambda s=s, hl=hl: ew.step_scene(s, rng.uniform(0, math.pi), 1000.0, 600.0, ctr, half_len=hl),
                12800,
                T,
            )

    print('\n4. low contrast step C 200 at ISO 12800 (information limit): expect none or wide se, y_post near prior')
    for s in (0.75, 2.0):
        run(f'step C 200 s {s}', lambda s=s: ew.step_scene(s, rng.uniform(0, math.pi), 1000.0, 200.0, ctr), 12800, T)

    print('\n5. thin dark line (twig) width 2 sensor px, amp -600 on 1200 DN, flat sky')
    for iso in (400, 12800):
        for s in (0.75, 2.0):
            run(f'line s {s}', lambda s=s: ew.line_scene(s, 2.0, rng.uniform(0, math.pi), 1200.0, -600.0, ctr), iso, T)

    print('\n6. bokeh (smooth texture, s 8 sensor px, rms 150 DN): expect none, or soft')
    for iso in (1600, 12800):
        run('bokeh s 8', lambda: ew.bokeh_scene(n, 8.0, 150.0, 900.0, rng), iso, T)

    print('\n7. R x B added to G1 x G2 (independent of the detection planes), step C 600 s 0.75 at ISO 12800')
    run(
        'step s 0.75, G1xG2 + RxB',
        lambda: ew.step_scene(0.75, rng.uniform(0, math.pi), 1000.0, 600.0, ctr),
        12800,
        T,
        pairs=(('G1', 'G2'), ('R', 'B')),
    )
    run(
        'step s 0.75, RxB only (no selection coupling)',
        lambda: ew.step_scene(0.75, rng.uniform(0, math.pi), 1000.0, 600.0, ctr),
        12800,
        T,
        pairs=(('R', 'B'),),
    )


def cnr_table():
    """eagle's cnr.py: discrimination of s 0.75 vs 1.2 sensor px against contrast-to-noise, full-length step"""
    rng = np.random.default_rng(11)
    n = 96
    ctr = (n, n)
    for iso in (3200, 6400, 12800):
        a, b0 = ew.noise_model(iso)
        b = {k: b0 for k in ('R', 'G1', 'G2', 'B')}
        for C in (600.0, 1200.0, 2400.0):
            base = 1500.0
            sn = math.sqrt(a * (base + C / 2) + b0)
            ys = {}
            for s in (0.75, 1.2):
                v = []
                for _ in range(12):
                    sc = ew.step_scene(s, rng.uniform(0, math.pi), base, C, ctr)
                    r = ew.reading(ew.render(n, sc, a, b0, rng), a, b)
                    v.append(r['y'] if math.isfinite(r['y']) else np.nan)
                ys[s] = np.array(v)
            d = (np.nanmean(ys[1.2]) - np.nanmean(ys[0.75])) / math.sqrt(
                0.5 * (np.nanvar(ys[0.75]) + np.nanvar(ys[1.2]))
            )
            print(
                f"ISO {iso} C/sigma_n {C / sn:.1f}: s_hat {2 ** np.nanmedian(ys[0.75]):.2f} / {2 ** np.nanmedian(ys[1.2]):.2f}, "
                f"sd {np.nanstd(ys[0.75]):.2f} / {np.nanstd(ys[1.2]):.2f}, d' {d:.2f}, pair accuracy {0.5 * (1 + math.erf(d / 2)):.2f}",
                flush=True,
            )


def parse(lines):
    """label+ISO key -> (states string, s_hat median) of the synthetic result lines"""
    out = {}
    for ln in lines:
        m = re.match(r"\s+(.+?)\s+ISO\s+(\d+): states (\{.*?\}); s_hat median (\S+) sensor px", ln)
        if m:
            out[(m.group(1).strip(), m.group(2))] = (eval(m.group(3)), float(m.group(4)))  # noqa: S307 (own output)
    return out


def main():
    import contextlib
    import io

    dst = os.path.join(os.environ.get('EW_OUT', '.'), 'd0_synth.txt')
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        synth_run()
        print('\n9. contrast-to-noise d table (eagle cnr.py)')
        cnr_table()
    txt = buf.getvalue()
    open(dst, 'w').write(txt)
    print(txt)
    ref = parse(open(sys.argv[1]).read().split('\n'))
    new = parse(txt.split('\n'))
    bad = 0
    for k, (st, sh) in ref.items():
        if k not in new:
            print('MISSING', k)
            bad += 1
            continue
        st2, sh2 = new[k]
        ok_state = st == st2
        ok_s = (math.isnan(sh) and math.isnan(sh2)) or abs(sh - sh2) <= 0.02
        if not (ok_state and ok_s):
            bad += 1
            print('DIFF', k, 'eagle', st, sh, 'port', st2, sh2)
    print(
        f'compared {len(ref)} result lines against eagle run3: {len(ref) - bad} identical states and s_hat within 0.02 sensor px, {bad} differ'
    )
    zones = [r for lb, _, res in RUNS if lb == 'flat' for r in res]
    zero = sum(r['n_core'] == 0 for r in zones)
    none = sum(r['state'] == 'none' for r in zones)
    print(f'pure-noise null: {none} of {len(zones)} flat zones state none, {zero} of {len(zones)} with 0 core px')
    print('  core px per flat zone: ' + ' '.join(str(r['n_core']) for r in zones))


if __name__ == '__main__':
    main()
