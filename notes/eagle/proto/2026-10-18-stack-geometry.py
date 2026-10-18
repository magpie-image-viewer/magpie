#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). A physical blur target per frame of the labelled focus stacks.
"""usage: stack-geometry.py SCORES_JSON PICKS_DIR OUT_JSON
PICKS_DIR/{H,C}/picks.csv: copies of the owner's Pair Rating picks (HUMAN). SCORES_JSON: validate.py's cache (frame names
per burst and crop). Roots of the frames: MAGPIE_BLACKSTRIP_ROOTS (as 2026-10-18-blackstrip-collect.py).

Model (one focus stack = a monotone focus sweep; frame index i = file number - first file number of the burst):
  D_i = hypot(A_side * |i - x0|, D0)          blur disc diameter, sensor px; side = sign(i - x0), A_L and A_R px per step
  D0  = hypot(airy, F)                         the floor: the frame's own diffraction disc (EXIF N and pitch) and a lens /
                                               residual floor F >= 0 fitted per stack
  anchor:<D> items (the base crop blurred by D px): D_eff = hypot(D, D_base), D_base the model blur of the base frame (the
  frame of the burst's first anchor row of each pipeline version)
  P(owner picks a as sharper than b) = sigmoid(beta (log2 D_b - log2 D_a)); cannot-tell rows are left out
Parameters per stack: x0, log A_L, log A_R, log F (weak normal priors sd 2 on the logs); beta one per set, the maximum of the
profile likelihood on a grid. Read rules as analysis-scripts/pairval/validate.py read_picks (undo, rerate supersedes gap rows,
the last judgement of a pair wins, skip drops a frame, the owner's exclusions), except that anchor rows are KEPT here.
The target u_geo = log2 D_i is derived from the owner's picks and the sweep geometry (HUMAN-derived, not an agent label)."""

import csv
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
spec = importlib.util.spec_from_file_location(
    'validate', os.path.join(REPO, 'analysis-scripts', 'pairval', 'validate.py')
)
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)
ROOTS = [r for r in os.environ.get('MAGPIE_BLACKSTRIP_ROOTS', '').split(os.pathsep) if r]


def replay_with_anchors(path, sname):
    """{(key, crop): dict(rows: [(a, b, pick)], base: {pipeline: frame}, skip: set)}; the read rules of read_picks, anchors kept"""
    rows = list(csv.DictReader(open(path, newline='', encoding='utf-8')))
    gone = {}
    for r in rows:
        if r['pick'] in ('skip', 'unskip'):
            gone.setdefault(r['burst'], {})[r['a']] = r['pick'] == 'skip'
    last_rerate = {}
    for i, r in enumerate(rows):
        if r['pick'] == 'rerate':
            last_rerate[r['burst']] = i
    stack = {}
    base = {}
    for i, r in enumerate(rows):
        k, p = r['burst'], r['pick']
        if p == 'undo':
            if stack.get(k):
                stack[k].pop()
            continue
        if p not in ('L', 'R', 'T'):
            continue
        a, b = r['a'], r['b']
        if a.startswith('anchor:') != b.startswith('anchor:'):
            fr = b if a.startswith('anchor:') else a
            base.setdefault((k, r['crop'], r.get('pipeline') or ''), fr)
        sup = (r.get('mode') or '') == 'gapbl' and i < last_rerate.get(k, -1)
        stack.setdefault(k, []).append((r, sup))
    out = {}
    for k, st in stack.items():
        if V.excluded(sname, k):
            continue
        for r, sup in st:
            if sup:
                continue
            a, b = r['a'], r['b']
            if gone.get(k, {}).get(a) or gone.get(k, {}).get(b):
                continue
            g = out.setdefault(
                (k, r['crop']), dict(last={}, base={}, skip={n for n, v in gone.get(k, {}).items() if v})
            )
            pl = r.get('pipeline') or ''
            g['base'][pl] = base.get((k, r['crop'], pl))
            g['last'][frozenset((a, b))] = (a, b, r['pick'], pl)
    return out


def nelder_mead(f, x0, step=0.5, iters=600, tol=1e-7):
    """minimise f from x0 (numpy only): the standard simplex method"""
    n = len(x0)
    pts = [np.array(x0, float)] + [np.array(x0, float) + step * np.eye(n)[i] for i in range(n)]
    vals = [f(p) for p in pts]
    for _ in range(iters):
        o = np.argsort(vals)
        pts, vals = [pts[i] for i in o], [vals[i] for i in o]
        if abs(vals[-1] - vals[0]) < tol:
            break
        c = np.mean(pts[:-1], 0)
        xr = c + (c - pts[-1])
        fr = f(xr)
        if fr < vals[0]:
            xe = c + 2 * (c - pts[-1])
            fe = f(xe)
            pts[-1], vals[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < vals[-2]:
            pts[-1], vals[-1] = xr, fr
        else:
            xc = c + 0.5 * (pts[-1] - c)
            fc = f(xc)
            if fc < vals[-1]:
                pts[-1], vals[-1] = xc, fc
            else:
                pts = [pts[0]] + [pts[0] + 0.5 * (p - pts[0]) for p in pts[1:]]
                vals = [vals[0]] + [f(p) for p in pts[1:]]
    i = int(np.argmin(vals))
    return pts[i], vals[i]


class Stack:
    def __init__(self, key, names, airy, pairs, base):
        first = int(key.split('/')[1].split('+')[0][4:8])
        self.key, self.names = key, names
        self.idx = {n: int(n[4:8]) - first for n in names}
        self.airy = airy  # name -> px
        self.pairs = pairs  # [(a, b, y)], y 1: a sharper
        self.base = base  # pipeline -> base frame
        self.pl = [p for (_a, _b, _y, p) in pairs]

    def D(self, th, name, pl=''):
        x0, la, lb, lf = th
        if name.startswith('anchor:'):
            b = self.base.get(pl)
            if b in self.idx:
                Db = self.D(th, b)
            else:  # the base crop is not among the scored frames: the best frame of the stack, at the model floor
                Db = math.hypot(max(self.airy.values() or [0.0]), math.exp(th[3]))
            return math.hypot(float(name.split(':')[1]), Db)
        i = self.idx[name]
        A = math.exp(la) if i < x0 else math.exp(lb)
        D0 = math.hypot(self.airy.get(name, 0.0), math.exp(lf))
        return math.hypot(A * abs(i - x0), D0)

    def nll(self, th, beta):
        s = 0.0
        for a, b, y, pl in self.pairs:
            d = beta * (math.log2(self.D(th, b, pl)) - math.log2(self.D(th, a, pl)))
            s += float(np.logaddexp(0.0, -d if y else d))
        return s + sum((v / 2.0) ** 2 / 2 for v in th[1:])

    def fit(self, beta):
        frames = [n for n in self.names if any(n in (a, b) for a, b, _y, _p in self.pairs)]
        if not frames:
            return None, math.inf
        ix = [self.idx[n] for n in frames]
        best = (None, math.inf)
        for x0 in np.linspace(min(ix), max(ix), 7):
            th, v = nelder_mead(lambda t: self.nll(t, beta), [x0, 0.0, 0.0, 0.0])
            if v < best[1]:
                best = (th, v)
        return best


def main():
    scores_json, picks_dir, out_json = sys.argv[1:4]
    from field import merged, pairscore

    cache = json.load(open(scores_json))
    res = {}
    for sname in ('H', 'C'):
        groups = replay_with_anchors(os.path.join(picks_dir, sname, 'picks.csv'), sname)
        stacks = []
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            e = cache.get(ck)
            if not e:
                continue
            names = [n for n in e['names'] if n not in g['skip']]
            airy, fd = {}, {}
            for n in names:
                p = V.find(ROOTS, key, n, sname)
                if p is None:
                    continue
                row = pairscore.frame_row(p)[0]
                airy[n] = merged.airy_px(row.get('fnum'), row.get('sensor_diag'), row.get('img_w'), row.get('img_h'))
                fd[n] = row.get('fd_mm')
            pairs = []
            for a, b, pick, pl in g['last'].values():
                if pick == 'T':
                    continue
                ok = all(x.startswith('anchor:') or x in airy for x in (a, b))
                if ok:
                    pairs.append((a, b, 1 if pick == 'L' else 0, pl))
            st = Stack(key, [n for n in names if n in airy], airy, pairs, g['base'])
            st.ck, st.fd = ck, fd
            stacks.append(st)
        # beta: profile likelihood on a grid, one per set
        prof = {}
        for beta in (3.0, 4.0, 6.0, 8.0, 12.0, 16.0, 24.0):
            prof[beta] = sum(s.fit(beta)[1] for s in stacks)
            print(sname, 'beta', beta, 'nll', round(prof[beta], 1), flush=True)
        beta = min(prof, key=prof.get)
        for s in stacks:
            th, v = s.fit(beta)
            if th is None:
                continue
            fr = {n: math.log2(s.D(th, n)) for n in s.names}
            # in-sample agreement of the geometric target with the owner's frame-frame picks
            ff = [(a, b, y) for a, b, y, _p in s.pairs if not a.startswith('anchor:') and not b.startswith('anchor:')]
            agree = sum((fr[a] < fr[b]) == bool(y) for a, b, y in ff)
            res[s.ck] = dict(
                set=sname,
                beta=beta,
                x0=float(th[0]),
                A_L=math.exp(th[1]),
                A_R=math.exp(th[2]),
                F=math.exp(th[3]),
                n_pairs=len(s.pairs),
                n_anchor=sum(a.startswith('anchor:') or b.startswith('anchor:') for a, b, _y, _p in s.pairs),
                ff_agree=f'{agree}/{len(ff)}',
                u=fr,
                airy=s.airy,
                fd=s.fd,
                idx=s.idx,
            )
            print(
                f"{s.ck} x0 {th[0]:.2f} A_L {math.exp(th[1]):.2f} A_R {math.exp(th[2]):.2f} F {math.exp(th[3]):.2f} "
                f"pairs {len(s.pairs)} anchors {res[s.ck]['n_anchor']} ff {agree}/{len(ff)}",
                flush=True,
            )
    json.dump(res, open(out_json, 'w'), indent=1)


if __name__ == '__main__':
    main()
