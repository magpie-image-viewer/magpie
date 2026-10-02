# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion spike). Tables from results.pkl: ms per pair, background agreement with the
reference (DIS on 1/4, affine split), foreground-box hit rates against the AF box and the classic tracker's box,
cluster counts, and the position-prediction error of the foreground vector against constant velocity and zero
velocity (AF-box centre as the subject position proxy). Usage: python summarise.py <scratch>"""

import os, sys, json, pickle
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motionlib as M

S = sys.argv[1]
res = pickle.load(open(os.path.join(S, 'results.pkl'), 'rb'))
META = json.load(open(os.path.join(S, 'burst_meta.json')))
Q = M.QS
METH = ['bpc', 'dis4', 'dis8', 'dis16', 'disf8', 'fb8', 'mh']
INFL = 16  # px at 1/4: half a grid cell, the cluster box inflation for the hold test


def ctr(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def inside(p, b, m=0):
    return b[0] - m <= p[0] <= b[2] + m and b[1] - m <= p[1] <= b[3] + m


def pick(cl, ref):
    """seeder pick: the cluster whose box holds the reference centre (largest), else the nearest centre; None if no cluster"""
    if not cl:
        return None
    c = ctr(ref)
    h = [k for k in cl if inside(c, k['box'], INFL)]
    if h:
        return max(h, key=lambda k: k['cells'])
    return min(cl, key=lambda k: np.hypot(*(np.array(ctr(k['box'])) - c)))


def table(title, rows, cols):
    print('\n' + title)
    print('| ' + ' | '.join(cols) + ' |')
    print('|' + '---|' * len(cols))
    for r in rows:
        print('| ' + ' | '.join(str(x) for x in r) + ' |')


def run(sm):
    out = {}
    for key in res:
        af = [None if r['af'] is None else tuple(v / Q for v in r['af']) for r in META[key]]
        tj = json.load(open(os.path.join(S, f'tracker_classic_{key}.json')))
        tb = [
            None if (b is None or h not in ('ncc', 'seed', 'yolo')) else tuple(v / Q for v in b)
            for b, h in zip(tj['boxes'], tj['how'])
        ]
        P = res[key]
        for m in METH:
            d = out.setdefault(
                (key, m),
                dict(
                    ms=[],
                    sms=[],
                    agree=[],
                    nc=[],
                    big_af=[],
                    any_af=[],
                    pick_af=[],
                    iou_af=[],
                    cov_af=[],
                    big_tr=[],
                    pick_tr=[],
                    iou_tr=[],
                    err_fg=[],
                    err_cv=[],
                    err_zero=[],
                    err_bg=[],
                    n_af=0,
                    n_tr=0,
                    nofg=0,
                    n=0,
                ),
            )
            for i, p in enumerate(P):
                e = p[m]
                s = e[sm]
                d['ms'].append(e['ms'])
                if s is None:
                    d['nofg'] += 1
                    continue
                d['sms'].append(s['ms'])
                ref = p['dis4']['aff']
                if m != 'dis4' and ref:
                    tol = max(3.0, 0.05 * np.hypot(*ref['bg']))
                    d['agree'].append(np.hypot(s['bg'][0] - ref['bg'][0], s['bg'][1] - ref['bg'][1]) <= tol)
                d['n'] += 1
                cl = s['clusters']
                d['nc'].append(len(cl))
                if not cl:
                    d['nofg'] += 1
                for name, ref_b, sfx in (('af', af[i], 'af'), ('tr', tb[i], 'tr')):
                    if ref_b is None:
                        continue
                    d['n_' + name] += 1
                    big = cl[0] if cl else None
                    d['big_' + sfx].append(bool(big and inside(ctr(ref_b), big['box'], INFL)))
                    pk = pick(cl, ref_b)
                    d['pick_' + sfx].append(bool(pk and inside(ctr(ref_b), pk['box'], INFL)))
                    d['iou_' + sfx].append(M.iou(pk['box'], ref_b) if pk else 0.0)
                    if name == 'af':
                        a_ = (ref_b[2] - ref_b[0]) * (ref_b[3] - ref_b[1])
                        cv_ = max(
                            [
                                max(0.0, min(k['box'][2], ref_b[2]) - max(k['box'][0], ref_b[0]))
                                * max(0.0, min(k['box'][3], ref_b[3]) - max(k['box'][1], ref_b[1]))
                                / a_
                                for k in cl
                            ]
                            or [0.0]
                        )
                        d['cov_af'].append(cv_ >= 0.5)
                        d['any_af'].append(any(inside(ctr(ref_b), k['box'], INFL) for k in cl))
                        if i + 1 < len(af) and af[i + 1] is not None and pk:
                            c0, c1 = np.array(ctr(af[i])), np.array(ctr(af[i + 1]))
                            v = np.array([pk['v'][0] + s['bg'][0], pk['v'][1] + s['bg'][1]])
                            d['err_fg'].append(np.hypot(*(c0 + v - c1)))
                            d['err_zero'].append(np.hypot(*(c0 - c1)))
                            if i >= 1 and af[i - 1] is not None:
                                cp = np.array(ctr(af[i - 1]))
                                d['err_cv'].append(np.hypot(*(c0 + (c0 - cp) - c1)))
                            d['err_bg'].append(np.hypot(*(c0 + np.array(s['bg']) - c1)))
    return out


for sm in ('med', 'aff'):
    out = run(sm)
    rows = []
    for key in res:
        for m in METH:
            d = out[(key, m)]
            f = lambda a: f'{100 * np.mean(a):.0f}' if len(a) else '-'
            rows.append(
                [
                    key,
                    m,
                    f'{np.median(d["ms"]):.1f}',
                    f'{np.median(d["sms"]):.1f}' if d['sms'] else '-',
                    f(d['agree']),
                    f'{np.mean(d["nc"]):.1f}' if d['nc'] else '-',
                    f(d['big_af']),
                    f(d['pick_af']),
                    f(d['any_af']),
                    f(d['cov_af']),
                    f'{np.median(d["iou_af"]):.2f}' if d['iou_af'] else '-',
                    f(d['pick_tr']),
                    f'{d["n_tr"]}',
                    f'{np.median(d["err_fg"]):.0f}' if d['err_fg'] else '-',
                ]
            )
    table(
        f'split = {sm}  (ms: estimator median per pair; split ms: split + clusters; agree: % bg within max(3 px, 5%) of DIS4 aff reference; '
        'hit % = AF/tracker centre inside the cluster box +-16 px)',
        rows,
        [
            'burst',
            'method',
            'ms',
            'split ms',
            'bg agree %',
            'clusters',
            'largest hit AF %',
            'pick hit AF %',
            'any hit AF %',
            'AF box >=50% covered by a cluster %',
            'pick IoU AF med',
            'pick hit tracker %',
            'n tracker frames',
            'fg pred err med px(1/4)',
        ],
    )
    rows = []
    for key in res:
        d = out[(key, 'dis8')]
        rows.append(
            [
                key,
                f'{np.median(d["err_fg"]):.1f}' if d['err_fg'] else '-',
                f'{np.median(d["err_cv"]):.1f}' if d['err_cv'] else '-',
                f'{np.median(d["err_zero"]):.1f}' if d['err_zero'] else '-',
                f'{np.median(d["err_bg"]):.1f}' if d['err_bg'] else '-',
                len(d['err_fg']),
            ]
        )
    table(
        f'prediction of next AF-box centre, dis8 / {sm}: median error px at 1/4 scale (fg = position + cluster vector; cv = constant velocity of AF boxes; zero = no motion; bg = move with background)',
        rows,
        ['burst', 'fg vector', 'const vel', 'zero', 'bg', 'pairs'],
    )
# global bg_shift vs reference
rows = []
for key in res:
    ag, er = [], []
    for p in res[key]:
        r = p['dis4']['aff']
        if not r:
            continue
        gb = p['global']['bg']
        tol = max(3.0, 0.05 * np.hypot(*r['bg']))
        e_ = np.hypot(gb[0] - r['bg'][0], gb[1] - r['bg'][1])
        ag.append(e_ <= tol)
        er.append(e_)
    rows.append(
        [
            key,
            f'{100 * np.mean(ag):.0f}',
            f'{np.median(er):.1f}',
            f'{np.median([p["global"]["ms"] for p in res[key]]):.1f}',
        ]
    )
table('track.bg_shift (global) vs DIS4 affine reference', rows, ['burst', 'agree %', 'median |err| px(1/4)', 'ms'])
