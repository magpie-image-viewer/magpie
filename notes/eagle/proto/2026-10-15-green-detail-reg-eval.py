# PROTOTYPE, not runtime code. eagle, 2026-10-15. numpy only.
"""Evaluate Registered Green Detail (2026-10-15-green-detail-reg-run.py) as a burst-relative term on merged11.
Labels HUMAN only (as 2026-10-15-s1-term-eval.py, whose models, metrics and bootstrap are reused).

Term: x = ln(max(GD, 0) + 0.1) on the registered 480 px crop, minus its median over the REGISTERED frames of the burst.
Variants (same LOBO logistic, merged11 logit as a fixed offset = OFF, or refit = JOINT):
  reg-only  rows = registered frames only (bursts with >= 2 registered frames); M0 on the same rows
  fallback  all rows; an unregistered frame gets x_rel = 0 (no information; the term only moves registered frames)
Also on reg-only rows, for comparison: the same burst-relative term on the AF box (box rel) — registration vs region size.

  $MAGPIE_PY notes/eagle/proto/2026-10-15-green-detail-reg-eval.py [--boot 1000] [--sets N,G,P] [--drop-items 2]
"""

import argparse
import csv
import importlib.util
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('ev', os.path.join(HERE, '2026-10-15-s1-term-eval.py'))
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)


def load(name, drop=()):
    R = [r for r in csv.DictReader(open(os.path.join(ev.DIR, f'reg_{name}.csv'), newline='')) if not r.get('err')]
    if name == 'P':
        R = [r for r in R if r['item'] not in drop]
        burst = np.array([int(r['item']) for r in R])
        p = np.array([ev.num(r['p_merged11']) for r in R])
        D = np.array([ev.num(r['D_px']) for r in R])
        u = np.array([ev.num(r['u_log2']) for r in R])
        y = (D < ev.L1_PX).astype(float)
        extra = dict(D=D, u=u)
    else:
        ids = {}
        burst = np.array([ids.setdefault(r['burst'], len(ids)) for r in R])
        p = np.array([ev.num(r['p']) for r in R])
        y = np.array([1.0 if r['grade'] == 'sharp' else 0.0 for r in R])
        extra = {}
    iso = np.array([ev.num(r.get('iso_file')) for r in R])
    reg = np.array([r.get('reg_ok') == '1' for r in R])
    gd_reg = np.array([ev.num(r.get('r_S1')) for r in R])
    gd_box = np.array([ev.num(r.get('b_S1')) for r in R])
    return dict(R=R, burst=burst, p=p, y=y, iso=iso, reg=reg, gd_reg=gd_reg, gd_box=gd_box, **extra)


def run(name, d, B, log):
    burst, y, iso, L = d['burst'], d['y'], d['iso'], ev.logit(d['p'])
    ok = np.isfinite(d['p']) & np.isfinite(d['gd_box'])
    reg = d['reg'] & np.isfinite(d['gd_reg']) & ok
    nreg = {b: (reg & (burst == b)).sum() for b in np.unique(burst)}
    reg &= np.array([nreg[b] >= 2 for b in burst])
    log(
        f'\n=== {name}: rows {ok.sum()}, registered (bursts with >= 2) {reg.sum()} in {len(np.unique(burst[reg]))} bursts '
        f'(coverage {reg.sum() / max(ok.sum(), 1):.2f})'
    )
    xr = np.full(len(y), np.nan)
    xr[reg] = ev.burst_rel(ev.term(d['gd_reg'][reg]), burst[reg])
    xb = np.full(len(y), np.nan)
    xb[reg] = ev.burst_rel(ev.term(d['gd_box'][reg]), burst[reg])
    variants = {
        'reg-only GDreg': (reg, xr),
        'reg-only GDbox': (reg, xb),
        'fallback GDreg': (ok, np.where(reg, xr, 0.0)),
    }
    if name == 'P':
        u, D = d['u'], d['D']

        def fn(i, j):
            return 0 if abs(u[i] - u[j]) <= ev.GAP else (1 if u[i] < u[j] else -1)

        def fns(i, j):
            if abs(u[i] - u[j]) <= ev.GAP or D[i] >= ev.L1_PX or D[j] >= ev.L1_PX:
                return 0
            return 1 if u[i] < u[j] else -1

        pls = {'pacc': fn, 'pacc_s': fns}
    else:

        def fb(i, j):
            return 0 if y[i] == y[j] else (1 if y[i] > y[j] else -1)

        pls = {'pacc': fb}
    out = {}
    for vn, (rows, x) in variants.items():
        idx = np.where(rows)[0]
        bb, yy, LL, ii, xx = burst[idx], y[idx], L[idx], iso[idx], x[idx]
        sc = {m: ev.lobo_score(m, LL, xx, yy, bb)[0] for m in ('M0', 'OFF', 'JOINT', 'S1only')}
        wo, sdx = ev.full_weights('OFF', LL, xx, yy)
        log(f'-- {vn}: {len(idx)} rows, {len(np.unique(bb))} bursts; OFF w per unit x {wo[1] / sdx:+.3f}')
        loc = dict(enumerate(idx))
        for pk, f in pls.items():
            pl = ev.pair_lists(bb, lambda a, c, f=f: f(loc[a], loc[c]))
            ub = np.unique(bb)
            base = {m: ev.pacc_of(s, pl, ub) for m, s in sc.items()}
            dd = {m: [] for m in ('OFF', 'JOINT', 'S1only')}
            for pick, _ix in ev.draws(bb, B):
                p0 = ev.pacc_of(sc['M0'], pl, pick)[0]
                for m in dd:
                    dd[m].append(ev.pacc_of(sc[m], pl, pick)[0] - p0)
            line = f'  {pk} ({base["M0"][1]} pairs): M0 {base["M0"][0]:.3f}'
            for m in dd:
                line += f' | {m} {base[m][0]:.3f} d {ev.fmt(base[m][0] - base["M0"][0], ev.ci(dd[m]))}'
            log(line)
            out[(vn, pk)] = (base['OFF'][0] - base['M0'][0], ev.ci(dd['OFF']))
            for bn, lo, hi in ev.BANDS:
                bm = np.array([lo <= ii[np.where(bb == b)[0][0]] < hi for b in ub])
                ubb = ub[bm]
                if len(ubb) < 2:
                    continue
                bs = {m: ev.pacc_of(s, pl, ubb) for m, s in sc.items()}
                if bs['M0'][1] < 10:
                    continue
                sel = np.isin(bb, ubb)
                d1 = []
                for pick, _ix in ev.draws(bb[sel], B):
                    d1.append(ev.pacc_of(sc['OFF'], pl, pick)[0] - ev.pacc_of(sc['M0'], pl, pick)[0])
                log(
                    f'     {bn:13s} {len(ubb):2d} bursts {bs["M0"][1]:4d} pairs: M0 {bs["M0"][0]:.3f} | OFF {bs["OFF"][0]:.3f} d '
                    f'{ev.fmt(bs["OFF"][0] - bs["M0"][0], ev.ci(d1))} | S1only {bs["S1only"][0]:.3f}'
                )
        for bn, lo, hi in (('pooled', 0, 1e9), *ev.BANDS):
            m = (ii >= lo) & (ii < hi)
            if m.sum() < 10 or len(np.unique(yy[m])) < 2:
                continue
            a = {k: ev.auc(s[m], yy[m]) for k, s in sc.items()}
            d1 = []
            for _pick, ix in ev.draws(bb, B):
                ix = ix[m[ix]]
                if len(np.unique(yy[ix])) < 2:
                    continue
                d1.append(ev.auc(sc['OFF'][ix], yy[ix]) - ev.auc(sc['M0'][ix], yy[ix]))
            log(
                f'  AUC {bn:13s} n {m.sum():4d} (pos {int(yy[m].sum())}): M0 {a["M0"]:.3f} | OFF {a["OFF"]:.3f} d '
                f'{ev.fmt(a["OFF"] - a["M0"], ev.ci(d1))} | JOINT {a["JOINT"]:.3f} | S1only {a["S1only"]:.3f}'
            )
            out[(vn, f'auc_{bn}')] = (a['OFF'] - a['M0'], ev.ci(d1))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--boot', type=int, default=1000)
    ap.add_argument('--sets', default='N,G,P')
    ap.add_argument('--drop-items', default='')
    ap.add_argument('--out', default='')
    a = ap.parse_args()
    lines = []

    def log(s):
        print(s, flush=True)
        lines.append(s)

    drop = tuple(x for x in a.drop_items.split(',') if x)
    log(f'Registered Green Detail eval; labels HUMAN; boot {a.boot}; P items dropped: {drop or "none"}')
    for nm in a.sets.split(','):
        if os.path.exists(os.path.join(ev.DIR, f'reg_{nm}.csv')):
            run(nm, load(nm, drop), a.boot, log)
    if a.out:
        with open(a.out, 'w') as fh:
            fh.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
