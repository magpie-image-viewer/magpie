# THROWAWAY spike code (per-frame noise model validation, 2026-10-07). Not runtime. numpy only. CR3 files read only.
"""Step 3: the estimator on every sample file of $MAGPIE_DATA/raw-samples/<body>/ (read only), one 1024-row band through the
frame centre (as the prototype), no AF window. Per frame: a, se, a / kISO, b_G, g_R, g_B, b_R / b_G, b_B / b_G, the
fallback-chain step it lands on (chain.apply over the folder's frames; the window mean is the median tile mean here, a
stand-in, since a sample has no AF window), and the times measured with time.perf_counter, serially (one process, no
other worker of this job): decode of the band, the full estimate (two quincunx directions + axial passes), and the
runtime form (one direction). Output: $NOISE_OUT/bodies.csv, bodies.md. Usage: bodies.py"""

import csv
import glob
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..', '..')))
import chain as CH  # noqa: E402
import frames854 as F  # noqa: E402

SAMPLES = os.environ.get('MAGPIE_SAMPLES', os.path.expanduser('~/magpie-data/raw-samples'))
OUT = F.OUT


def main():
    from field import rawfeat

    rows = []
    for d in sorted(glob.glob(os.path.join(SAMPLES, '*'))):
        if not os.path.isdir(d):
            continue
        for p in sorted(glob.glob(os.path.join(d, '*.cr3')) + glob.glob(os.path.join(d, '*.CR3'))):
            try:
                r = F.estimate_file(p, None)
            except Exception as e:  # noqa
                print('FAIL', p, repr(e), flush=True)
                continue
            r['dir'] = os.path.basename(d)
            r['file'] = os.path.basename(p)
            rows.append(r)
            print(r['dir'], r['file'], r['iso'], round(r['a'], 3), flush=True)
    for r in rows:
        r['bG'] = 0.5 * (r['bG1'] + r['bG2'])
        r['m_w'] = r['m_med']
    # the chain runs per body folder (the folder is the unit, as a viewer folder is)
    for d in sorted({r['dir'] for r in rows}):
        sub = [r for r in rows if r['dir'] == d]
        a_used, step = CH.apply(sub, legacy=rawfeat.noise_a)
        for r, a, s in zip(sub, a_used, step):
            r['a_used'], r['step'] = a, int(s)
    cols = ['dir', 'file', 'model', 'shutter', 'nbits', 'iso', 'a', 'a_se', 'a_per_kiso', 'bG', 'bR_over_bG', 'bB_over_bG',
            'g_R', 'g_B', 'n_bins', 'contam', 'rel_se', 'step', 'a_used', 'a_one', 'noise_a_table', 'ms_decode', 'ms_full', 'ms_rt']  # fmt: skip
    for r in rows:
        r['a_per_kiso'] = r['a'] / (r['iso'] / 1000.0)
        r['bR_over_bG'] = r['bR'] / r['bG']
        r['bB_over_bG'] = r['bB'] / r['bG']
        r['rel_se'] = CH.rel_se(r)
        r['noise_a_table'] = rawfeat.noise_a(r['iso'])
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, 'bodies.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in cols})
    L = []
    say = L.append
    say('# Cross-body run of the noise estimator (sample folders, read only)')
    say('')
    say('One 1024-row band through the frame centre, no AF window; times: time.perf_counter, one process.')
    say('')
    say(
        '| dir | model | ISO | bits | a [se] | a/kISO | b_G | b_R/b_G | b_B/b_G | g_R | g_B | bins | contam | rel se | chain step | a used | NOISE_A | decode ms | est ms (full) | est ms (runtime form) |'
    )
    say('|' + '---|' * 20)
    for r in sorted(rows, key=lambda r: (r['dir'], r['iso'])):
        say(
            f"| {r['dir']} | {r['model']} | {r['iso']:.0f} | {r['nbits']} | {r['a']:.2f} [{r['a_se']:.2f}] | {r['a_per_kiso']:.3f} | {r['bG']:.0f} | {r['bR_over_bG']:.2f} | {r['bB_over_bG']:.2f} | {r['g_R']:.2f} | {r['g_B']:.2f} | {r['n_bins']} | {r['contam']:.2f} | {r['rel_se'] * 100:.1f} % | {r['step']} | {r['a_used']:.2f} | {r['noise_a_table']:.2f} | {r['ms_decode']:.0f} | {r['ms_full']:.0f} | {r['ms_rt']:.0f} |"
        )
    say('')
    say(
        'Per body (frames at ISO >= 1600; a/kISO median, relative sd, g_B median and sd, one-direction a / full a median):'
    )
    for d in sorted({r['dir'] for r in rows}):
        sub = [r for r in rows if r['dir'] == d and r['iso'] >= 1600]
        if not sub:
            continue
        k = np.array([r['a_per_kiso'] for r in sub])
        gb = np.array([r['g_B'] for r in sub])
        gr = np.array([r['g_R'] for r in sub])
        ro = np.array([r['a_one'] / r['a'] for r in sub])
        say(
            f'- {d} ({len(sub)} frames): a/kISO median {np.median(k):.3f}, rel sd {k.std() / k.mean() * 100:.1f} %; '
            f'g_B {np.median(gb):.3f} sd {gb.std():.3f}; g_R {np.median(gr):.3f} sd {gr.std():.3f}; one-dir / full {np.median(ro):.3f}'
        )
    st = {}
    for r in rows:
        st.setdefault(r['step'], 0)
        st[r['step']] += 1
    say('')
    say('Chain step counts: ' + ', '.join(f'step {k}: {v}' for k, v in sorted(st.items())))
    t_dec = np.array([r['ms_decode'] for r in rows])
    t_full = np.array([r['ms_full'] for r in rows])
    t_rt = np.array([r['ms_rt'] for r in rows])
    say(
        f'Timing over {len(rows)} frames: decode median {np.median(t_dec):.0f} ms; full estimate median {np.median(t_full):.0f} ms, p95 {np.percentile(t_full, 95):.0f}; runtime form median {np.median(t_rt):.0f} ms, p95 {np.percentile(t_rt, 95):.0f}'
    )
    with open(os.path.join(OUT, 'bodies.md'), 'w') as f:
        f.write('\n'.join(L) + '\n')
    print('\n'.join(L))


if __name__ == '__main__':
    main()
