#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Noise switch: the sn_ref cut that reproduces an EXIF ISO cut on the R5 Mark II.
"""Reads the Reference-Exposure Noise sn_ref (field/rawgate.py sn_ref_of, 8-bit units of rb_sn) of the owner's R5 Mark II frames:
  - the pair-set frames (H, C, P, R, V1, V2, card sweeps S) from the 2026-10-20-et-score.py caches (raw.sn_ref per frame)
  - the park shoots (park1, park30sep) from af_field frame tables with the runtime's rb_sn_ref column
and reports, per ISO, the spread of sn_ref; per burst its median; and the cut T_X equivalent to 'EXIF ISO < X':

  T_X = sqrt(max_lo * min_hi), max_lo the largest burst median at ISO < X, min_hi the smallest at ISO >= X (single-ISO bursts),
        when max_lo < min_hi (the gap centre in log); else sqrt(med(ISO step below X) * med(ISO X)) (overlap: medians' midpoint)

Then the frames that change side under each rule (per frame: the frame's own sn_ref; per burst: the burst median), by set and ISO.
Labels: none (sn_ref and EXIF only).
usage: ns-thresholds.py --scores a.json --scores b.json --park NAME=frames.csv ... --out thr.json"""

import argparse
import collections
import csv
import json
import math

import numpy as np

CUTS = (800, 1250, 1600, 2000, 3200)
STEPS = (100, 125, 160, 200, 250, 320, 400, 500, 640, 800, 1000, 1250, 1600, 2000, 2500, 3200, 4000, 5000, 6400)


def f_(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return math.nan
    return v


def load(a):
    """frames: list of dict(set, burst, iso, sn); one entry per frame and burst membership"""
    frames = []
    seen = set()
    for p in a.scores:
        for ck, e in json.load(open(p)).items():
            sname = ck.split('|')[0]
            for n, fr in zip(e['names'], e['frames']):
                iso = f_(((fr.get('exif') or {}).get('iso')) or e.get('iso'))
                sn = f_((fr.get('raw') or {}).get('sn_ref'))
                frames.append(dict(set=sname, burst=ck, iso=iso, sn=sn, name=n))
                seen.add((sname, ck))
    for spec in a.park:
        name, path = spec.split('=', 1)
        for r in csv.DictReader(open(path)):
            frames.append(
                dict(
                    set=name,
                    burst=f'{name}|{r.get("burst")}',
                    iso=f_(r.get('iso')),
                    sn=f_(r.get('rb_sn_ref')),
                    name=r.get('file'),
                )
            )
    return frames


def bursts_of(frames):
    g = collections.defaultdict(list)
    for fr in frames:
        g[(fr['set'], fr['burst'])].append(fr)
    out = []
    for (s, b), fs in g.items():
        isos = {fr['iso'] for fr in fs if math.isfinite(fr['iso'])}
        sn = [fr['sn'] for fr in fs if math.isfinite(fr['sn'])]
        out.append(
            dict(
                set=s,
                burst=b,
                isos=sorted(isos),
                iso=min(isos) if isos else math.nan,
                sn=float(np.median(sn)) if sn else math.nan,
                n=len(fs),
                frames=fs,
            )
        )
    return out


def threshold_frames(frames, cut, grid=None):
    """the cut T on single frames that changes the fewest frames against 'ISO < cut' (pair sets and parks, sweeps excluded):
    the log-centre of the T interval with the minimum flip count. -> (T, flips, lo end, hi end)"""
    x = [(fr['sn'], fr['iso'] < cut) for fr in frames if math.isfinite(fr['sn']) and math.isfinite(fr['iso'])]
    x = [v for v in x if True]
    sn = np.array([v[0] for v in x])
    lo = np.array([v[1] for v in x])
    grid = np.exp(np.linspace(math.log(0.3), math.log(14), 40001)) if grid is None else grid
    o = np.argsort(sn)
    s_sorted, lo_sorted = sn[o], lo[o]
    # flips(T) = #(ISO < cut and sn >= T) + #(ISO >= cut and sn < T)
    k = np.searchsorted(s_sorted, grid, side='left')
    c_lo_below = np.concatenate([[0], np.cumsum(lo_sorted)])[k]
    c_hi_below = k - c_lo_below
    flips = (lo.sum() - c_lo_below) + c_hi_below
    best = flips.min()
    idx = np.where(flips == best)[0]
    # the longest run of consecutive grid points at the minimum
    runs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
    r = max(runs, key=len)
    t0, t1 = grid[r[0]], grid[r[-1]]
    return float(math.sqrt(t0 * t1)), int(best), float(t0), float(t1)


def threshold(bursts, cut):
    single = [b for b in bursts if len(b['isos']) == 1 and math.isfinite(b['sn']) and not b['set'].startswith('S')]
    lo = [b['sn'] for b in single if b['iso'] < cut]
    hi = [b['sn'] for b in single if b['iso'] >= cut]
    mx, mn = max(lo), min(hi)
    if mx < mn:
        return math.sqrt(mx * mn), 'gap', mx, mn
    below = max(s for s in STEPS if s < cut)
    m1 = np.median([b['sn'] for b in single if b['iso'] == below])
    m2 = np.median([b['sn'] for b in single if b['iso'] == cut])
    return float(math.sqrt(m1 * m2)), 'medians', mx, mn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', action='append', default=[])
    ap.add_argument('--park', action='append', default=[])
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    frames = load(a)
    bursts = bursts_of(frames)
    rep = []

    def say(t):
        print(t, flush=True)
        rep.append(t)

    # spread per ISO, frames, all sources pooled and per source
    say('### sn_ref per EXIF ISO (frames; R5 Mark II; pooled pair sets + parks)')
    say('| ISO | n | missing | min | p1 | median | p99 | max | CV % |')
    say('|---|---|---|---|---|---|---|---|---|')
    by = collections.defaultdict(list)
    miss = collections.Counter()
    for fr in frames:
        if fr['set'].startswith('S'):
            continue
        if math.isfinite(fr['sn']):
            by[fr['iso']].append(fr['sn'])
        else:
            miss[fr['iso']] += 1
    for iso in sorted(set(by) | set(miss)):
        x = np.array(by.get(iso, []))
        if len(x) == 0:
            say(f'| {iso:g} | 0 | {miss[iso]} | | | | | | |')
            continue
        q = np.percentile(x, [0, 1, 50, 99, 100])
        say(
            f'| {iso:g} | {len(x)} | {miss[iso]} | {q[0]:.3f} | {q[1]:.3f} | {q[2]:.3f} | {q[3]:.3f} | {q[4]:.3f} | {100 * x.std() / x.mean():.1f} |'
        )

    eq, eq_b = {}, {}
    fr_ok = [fr for fr in frames if not fr['set'].startswith('S')]
    say('\n### Cuts equivalent to EXIF ISO < X')
    say(
        'Per frame (used): the log-centre of the T range with the fewest frames changing side. Per burst (for reference): the'
    )
    say('gap centre of the burst medians of single-ISO bursts. Sweeps excluded.')
    for c in CUTS:
        t, nf, t0, t1 = threshold_frames(fr_ok, c)
        eq[str(c)] = t
        tb, how, mx, mn = threshold(bursts, c)
        eq_b[str(c)] = tb
        say(
            f'- ISO {c}: T = {t:.4f} (fewest flips {nf} for T in [{t0:.4f}, {t1:.4f}]); burst-median T {tb:.4f} ({how}; max '
            f'burst median below {mx:.4f}, min at or above {mn:.4f})'
        )

    say('\n### Frames that change side against the ISO rule, per set and ISO (per-frame rule / per-burst rule)')
    for c in CUTS:
        t = eq[str(c)]
        cnt = collections.Counter()
        tot = collections.Counter()
        for b in bursts:
            for fr in b['frames']:
                if not math.isfinite(fr['iso']):
                    continue
                iso_side = fr['iso'] < c
                tot[b['set']] += 1
                own = fr['sn'] if math.isfinite(fr['sn']) else math.nan
                pf = (own < t) if math.isfinite(own) else iso_side  # fallback: ISO
                pb = (b['sn'] < t) if math.isfinite(b['sn']) else iso_side
                if pf != iso_side:
                    cnt[('frame', b['set'], fr['iso'])] += 1
                if pb != iso_side:
                    cnt[('burst', b['set'], fr['iso'])] += 1
                if math.isfinite(b['sn']) and len(b['isos']) > 1 and pb != iso_side:
                    cnt[('mixed', b['set'], fr['iso'])] += 1
        parts = []
        for s in sorted(tot):
            f1 = {k[2]: v for k, v in cnt.items() if k[0] == 'frame' and k[1] == s}
            f2 = {k[2]: v for k, v in cnt.items() if k[0] == 'burst' and k[1] == s}
            mx = sum(v for k, v in cnt.items() if k[0] == 'mixed' and k[1] == s)
            parts.append(
                f'{s} (n {tot[s]}): per frame {sum(f1.values())} {dict(sorted((int(k), v) for k, v in f1.items()))}; '
                f'per burst {sum(f2.values())} {dict(sorted((int(k), v) for k, v in f2.items()))}'
                + (f' (of which in mixed-ISO bursts {mx})' if mx else '')
            )
        say(f'- cut {c} (T {t:.4f}):')
        for p in parts:
            say(f'  - {p}')
    json.dump(dict(equiv=eq, equiv_burst=eq_b), open(a.out, 'w'), indent=1)
    with open(a.out.replace('.json', '.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(rep) + '\n')


if __name__ == '__main__':
    main()
