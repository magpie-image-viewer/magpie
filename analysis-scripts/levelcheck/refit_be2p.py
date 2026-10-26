# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-26 -- THROWAWAY (sparrow-box2p): refit the level v3 Box Edges forward lines (field/levelv3.py BE, BE_ONE) on the two-pass
Box Edges readings of collect_be2p.py, with eagle's protocol (magpie-data/eagle-content-correction h_eval.fit_forward V1 and V0, eagle-level-v3
e_fit ladder_drift): Tobit (censored Gaussian) maximum likelihood of x = -log2 fa_tile75 = a + b u_t + c0 max(0, Ln) [+ o_jpeg + o_jpeg1 u_t on the
JPEG box] with scatter sqrt(sg0^2 + (sg1 max(0, Ln))^2), censored at the 97th percentile ceiling hi, on the 42 clean u_geo stacks only (u_t = log2
sqrt(D_PIX^2 + (kd airy)^2 + D_def^2), kd 0.6 as the shipped constants_r2 'kd' set); the noise drift c0 is the label-free robust slope of the card
ISO ladder (near-focus frames k -1..2, difference to the scene's lowest-ISO stack >= 1600). Never fitted on eyes, diag cases, card peaks or pair
picks. Leave-one-scene-out: every scene is held out in turn; the held-out rms of x - line is reported for the refit and for the old (merged31)
line applied to the same new readings. numpy only. Use: refit_be2p.py ROWS.json OUT.json (ROWS: collect_be2p.py output; MAGPIE_DATA set)."""

import json
import math
import os
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from field import levelv3  # noqa: E402

DATA = os.environ['MAGPIE_DATA']
D_PIX, KD, S0 = 0.9, 0.6, levelv3.S0
OLD = {'be': levelv3.BE, 'be_one': levelv3.BE_ONE}  # the merged31 lines, for the held-out comparison


def lg(v):
    return -math.log2(v) if (v is not None and v == v and v > 0) else None


def ln_of(r):
    return math.log2(r['sn_ref'] / S0)


def ut(r):
    return math.log2(math.sqrt(D_PIX**2 + (KD * (r['airy'] or 0.0)) ** 2 + r['D_def'] ** 2))


def nelder_mead(f, x0, step, iters=6000, tol=1e-7):
    """Nelder-Mead simplex minimum of f from x0 with initial steps step (eagle's e_fit.nelder_mead)"""
    n = len(x0)
    pts = [np.array(x0, float)]
    for i in range(n):
        p = np.array(x0, float)
        p[i] += step[i]
        pts.append(p)
    vals = [f(p) for p in pts]
    for _ in range(iters):
        o = np.argsort(vals)
        pts = [pts[i] for i in o]
        vals = [vals[i] for i in o]
        if abs(vals[-1] - vals[0]) < tol:
            break
        c = np.mean(pts[:-1], axis=0)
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
                pts = [pts[0] + 0.5 * (p - pts[0]) for p in pts]
                vals = [f(p) for p in pts]
    return pts[int(np.argmin(vals))]


def norm_logcdf(z):
    """log of the standard normal cdf, elementwise (field.levelv3 helper)"""
    return np.array([levelv3._norm_logcdf(float(v)) for v in np.atleast_1d(z)])


def ladder_drift(card, skip_scene=None):
    """c0 of the Box Edges noise drift: robust slope through 0 of the x difference on max(0, Ln) difference, card ladder (label-free)"""
    by = defaultdict(dict)
    scene_st = defaultdict(list)
    iso = {}
    for r in card:
        by[r['stack']][int(round(r['k']))] = r
        if r['stack'] not in scene_st[r['scene']]:
            scene_st[r['scene']].append(r['stack'])
        iso[r['stack']] = r['iso']
    X, Y = [], []
    for sc, sts in scene_st.items():
        if sc == skip_scene:
            continue
        cand = sorted([s for s in sts if iso[s] >= 1600], key=lambda s: iso[s])
        if not cand:
            continue
        ref = cand[0]
        for s in sts:
            if s == ref:
                continue
            for k in range(-1, 3):
                a, b = by[s].get(k), by[ref].get(k)
                if a is None or b is None or a['src'] == 'jpeg' or b['src'] == 'jpeg':
                    continue
                if a['x'] is None or b['x'] is None:
                    continue
                X.append(max(0, ln_of(a)) - max(0, ln_of(b)))
                Y.append(a['x'] - b['x'])
    X, Y = np.array(X), np.array(Y)
    m = np.abs(X) > 0.05
    return (float(np.median(Y[m] / X[m])) if m.any() else 0.0), int(len(X))


def fit_line(old, c0, slope):
    """Tobit fit of the Box Edges line on rows old (dicts with x, ut, ln, src); c0 fixed. slope: free o_jpeg1 (BE) or not (BE_ONE)"""
    rows = [r for r in old if r['x'] is not None]
    x = np.array([r['x'] for r in rows])
    u = np.array([r['ut'] for r in rows])
    p = np.array([max(0.0, r['ln']) for r in rows])
    j = np.array([1.0 if r['src'] == 'jpeg' else 0.0 for r in rows])
    d = c0 * p
    hi = float(np.percentile(x, 97))
    cen = x >= hi - 1e-9

    def nll(a, b, oj, oj1, s0, s1):
        sd = np.sqrt(s0**2 + (s1 * p) ** 2) + 1e-3
        mu = a + b * u + d + j * (oj + oj1 * u)
        ll = np.where(cen, norm_logcdf((mu - hi) / sd), -0.5 * ((x - mu) / sd) ** 2 - np.log(sd))
        return -ll.sum()

    if slope:
        th = nelder_mead(lambda t: nll(*t), [1.0, 0.5, 0.0, 0.0, 0.3, 0.1], [0.3, 0.2, 0.2, 0.1, 0.1, 0.1])
        a, b, oj, oj1, s0, s1 = th
    else:
        th = nelder_mead(
            lambda t: nll(t[0], t[1], t[2], 0.0, t[3], t[4]), [1.0, 0.5, 0.0, 0.3, 0.1], [0.3, 0.2, 0.2, 0.1, 0.1]
        )
        a, b, oj, s0, s1 = th
        oj1 = 0.0
    out = dict(
        a=float(a), b=float(b), c=[c0, 0.0], o_jpeg=float(oj), sg=[abs(float(s0)), abs(float(s1))], hi=hi, n=len(x)
    )
    if slope:
        out['o_jpeg1'] = float(oj1)
    return out


def resid(rows, k):
    """x - line (the line k, drift included) of the readings in rows, as a float array"""
    out = []
    for r in rows:
        if r['x'] is None:
            continue
        mu = k['a'] + k['b'] * r['ut'] + k['c'][0] * max(0.0, r['ln'])
        if r['src'] == 'jpeg':
            mu += k.get('o_jpeg', 0.0) + k.get('o_jpeg1', 0.0) * r['ut']
        x = min(r['x'], k['hi'])
        out.append(x - min(mu, k['hi']))
    return np.array(out)


def main():
    rows = json.load(open(sys.argv[1]))
    lab = json.load(open(f'{DATA}/eagle-level-v3/frames.json'))
    old, card = [], []
    for r in lab:
        key = f"{r['kind']}|{r['stack']}|{r['name']}"
        if r['kind'] == 'card':
            key = f"card|{str(r['stack'])[4:]}|{r['name']}"
        m = rows.get(key)
        if m is None or 'err' in m or not m.get('sn_ref'):
            continue
        t = dict(
            stack=r['stack'],
            scene=r['scene'],
            k=r['k'],
            iso=r['iso'],
            cls=r['cls'],
            x=lg(m.get('fa_tile75')),
            src=m.get('box_src') or 'raw',
            sn_ref=m['sn_ref'],
            airy=m.get('airy') or 0.0,
            D_def=r.get('D_def'),
        )
        t['ln'] = ln_of(t)
        if r['kind'] == 'old':
            t['ut'] = ut(t)
            old.append(t)
        else:
            card.append(t)
    scenes = sorted(set(r['scene'] for r in old))
    res = dict(
        n_old=len(old),
        n_card=len(card),
        n_old_be=sum(r['x'] is not None for r in old),
        n_old_jpeg=sum(r['src'] == 'jpeg' for r in old),
        scenes=scenes,
    )
    c0, nd = ladder_drift(card)
    res['drift'] = dict(c0=c0, n=nd)
    for name, slope in (('be', True), ('be_one', False)):
        k = fit_line(old, c0, slope)
        res[name] = k
        # leave one scene out: refit without the scene (ladder drift refitted leaving out the card scenes of the same index is not defined: the
        # card scenes are different scenes, so the drift stays that of the whole ladder), score on the held-out scene
        ho_new, ho_old, folds = [], [], []
        for sc in scenes:
            tr = [r for r in old if r['scene'] != sc]
            te = [r for r in old if r['scene'] == sc]
            kk = fit_line(tr, c0, slope)
            folds.append(dict(scene=sc, a=kk['a'], b=kk['b'], o_jpeg=kk['o_jpeg'], o_jpeg1=kk.get('o_jpeg1')))
            ho_new.extend(resid(te, kk))
            ho_old.extend(resid(te, OLD[name]))
        ho_new, ho_old = np.array(ho_new), np.array(ho_old)
        res[name + '_loso'] = dict(
            rms_new=float(np.sqrt(np.mean(ho_new**2))),
            rms_old_line=float(np.sqrt(np.mean(ho_old**2))),
            med_new=float(np.median(ho_new)),
            med_old_line=float(np.median(ho_old)),
            n=int(len(ho_new)),
            b_range=[min(f['b'] for f in folds), max(f['b'] for f in folds)],
            a_range=[min(f['a'] for f in folds), max(f['a'] for f in folds)],
        )
        res[name + '_resid_all'] = dict(
            rms_new=float(np.sqrt(np.mean(resid(old, k) ** 2))),
            rms_old_line=float(np.sqrt(np.mean(resid(old, OLD[name]) ** 2))),
        )
    json.dump(res, open(sys.argv[2], 'w'), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
