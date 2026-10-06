# SPDX-License-Identifier: GPL-3.0-or-later
"""Point Tracker parity check (RESEARCH, THROWAWAY; not imported by the runtime; runs in the repo venv, numpy only).

Drives a running viewer's POST /api/track with one click per target (the seed is the target's first visible user label,
a plain click, never a reseed) on the 8 round 3 bursts and scores every other labelled frame the way bt_b_eval does
(hit@1 / hit@3 = error below 1 % / 3 % of the image width, median error in % width, rows with no point count as misses).
The truth is the user's own labels (src user and prop_ok), read from the round 3 run records (results3.pkl). Prints the
pooled and per-burst numbers beside the spike's best config (XLF on the PRVW preview: 63.8 / 85.1 / 0.66 pooled visible).

Usage: python bt_f_parity.py --port 8101 --raws <folder of burst folders> --root3 <point-spike3 folder> --out <folder>
[--tracker point] [--only tit-leaves-0924]. The raws folder holds one folder per burst (links to the burst's CR3 files,
named with their frame index). Writes parity_<tracker>.pkl (the per-target points) and parity_<tracker>.txt."""

import argparse
import json
import os
import pickle
import sys
import time
import urllib.parse
import urllib.request

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_eval as ev


def call(port, path, body=None):
    u = f'http://127.0.0.1:{port}{path}'
    req = urllib.request.Request(u, json.dumps(body).encode(), {'Content-Type': 'application/json'}) if body else u
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.load(r)


def wait_folder(port, d):
    while True:
        st = call(port, '/api/folder?d=' + urllib.parse.quote(d))
        if st['state'] == 'done' or st['done'] >= st['total']:
            return st['files']
        time.sleep(1)


def run_target(port, raws, r, tracker):
    """-> (P (n, 2) full px or NaN per run frame, wall s, the response) of one target's long run"""
    d = os.path.join(raws, r['burst'])
    files = wait_folder(port, d)
    seed = int(r['frames'][int(r['k0'])])
    q = dict(p=f'{d}/{files[seed]}', pt=[float(r['truth'][int(r['k0'])][0]), float(r['truth'][int(r['k0'])][1])])
    if tracker:
        q['tracker'] = tracker
    t0 = time.time()
    out = call(port, '/api/track', q)
    wall = time.time() - t0
    fr = out['frames']
    P = np.full((len(r['frames']), 2), np.nan)
    byfile = {x['file']: x for x in fr}  # the viewer's burst may be shorter than the labelled one: match by file name
    for j, f in enumerate(r['frames']):
        pt = (byfile.get(files[int(f)]) or {}).get('pt')
        if pt:
            P[j] = pt
    return P, wall, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, required=True)
    ap.add_argument('--raws', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--tracker', default='')
    ap.add_argument('--only', default='')
    a = ap.parse_args()
    runs = ev.load_runs(a.root3)
    tag = a.tracker or 'default'
    pk = os.path.join(a.out, f'parity_{tag}.pkl')
    res = pickle.load(open(pk, 'rb')) if os.path.exists(pk) else {}
    for r in runs:
        k = (r['burst'], r['target'])
        if (a.only and r['burst'] != a.only) or k in res:
            continue
        P, wall, out = run_target(a.port, a.raws, r, a.tracker)
        res[k] = dict(
            P=P,
            wall=wall,
            n=len(out['frames']),
            tracker=out.get('tracker'),
            note=out.get('note'),
            pinfo=out.get('pinfo'),
            ms=out.get('ms'),
        )
        pickle.dump(res, open(pk, 'wb'))
        print(
            k,
            'frames',
            len(out['frames']),
            'of',
            len(r['frames']) + int(r['frames'][0]),
            'wall %.1f s' % wall,
            out.get('tracker'),
            (out.get('pinfo') or {}).get('mode'),
            flush=True,
        )
    rows = ev.rows_of(runs)
    B, RI, FI, T, W, D, V = rows
    E = ev.errors(runs, rows, lambda r: res.get((r['burst'], r['target']), {}).get('P'))
    have = np.array([(runs[i]['burst'], runs[i]['target']) in res for i in RI])
    lines = [f'tracker {tag}; targets {len(res)} of {len(runs)}; truth = the user labels (src user and prop_ok)']
    s = ev.stats(E, rows, V & have)
    lines.append(
        'pooled visible (%d rows): hit@1 %.1f / hit@3 %.1f / median %.2f %% width'
        % ((V & have).sum(), s['hit1'], s['hit3'], s['med'])
    )
    est, lo, hi = ev.boot_ci(rows, E, V & have, 3.0)
    lines.append('hit@3 burst bootstrap 95 %% CI [%.1f, %.1f]' % (lo, hi))
    o = ~V & have
    if o.any():
        so = ev.stats(E, rows, o)
        lines.append(
            'pooled occluded (%d rows): hit@1 %.1f / hit@3 %.1f / median %.2f'
            % (o.sum(), so['hit1'], so['hit3'], so['med'])
        )
    lines.append('spike prvw XLF reference (pooled visible): 63.8 / 85.1 / 0.66')
    # the viewer follows within its own burst (a time gap splits one labelled burst into several); frames of the labelled
    # burst outside it get no point. Rows with a point are the in-burst rows (the carry and the runner always give one).
    inb = V & have & np.isfinite(E)
    if inb.any():
        si = ev.stats(E, rows, inb)
        lines.append(
            'pooled visible rows inside the viewer burst (%d of %d): hit@1 %.1f / hit@3 %.1f / median %.2f'
            % (inb.sum(), (V & have).sum(), si['hit1'], si['hit3'], si['med'])
        )
        lines.append('in-burst per burst: rows, hit@1 / hit@3 / median')
        for b in sorted(set(B)):
            m = inb & (B == b)
            if m.any():
                sb = ev.stats(E, rows, m)
                lines.append('  %-22s %4d  %5.1f / %5.1f / %5.2f' % (b, m.sum(), sb['hit1'], sb['hit3'], sb['med']))
    lines.append('per burst (visible): rows, hit@1 / hit@3 / median')
    for b in sorted(set(B)):
        m = V & have & (B == b)
        if m.any():
            sb = ev.stats(E, rows, m)
            lines.append('  %-22s %4d  %5.1f / %5.1f / %5.2f' % (b, m.sum(), sb['hit1'], sb['hit3'], sb['med']))
    lines.append('per target (visible): burst, target, rows, hit@1 / hit@3 / median, wall s, mode')
    for i, r in enumerate(runs):
        k = (r['burst'], r['target'])
        m = V & (RI == i)
        if k in res and m.any():
            st = ev.stats(E, rows, m)
            lines.append(
                '  %-22s t%d %3d  %5.1f / %5.1f / %5.2f  %5.1f  %s'
                % (
                    k[0],
                    k[1],
                    m.sum(),
                    st['hit1'],
                    st['hit3'],
                    st['med'],
                    res[k]['wall'],
                    (res[k]['pinfo'] or {}).get('mode'),
                )
            )
    txt = '\n'.join(lines)
    print(txt)
    open(os.path.join(a.out, f'parity_{tag}.txt'), 'w').write(txt + '\n')


if __name__ == '__main__':
    main()
