# THROWAWAY spike code (RAW-only at high noise, 2026-10-11). Not runtime. numpy + pandas (scratch only).
"""Steps 1, 2, 4, 5 of the RAW-only spike. HUMAN labels only (the user's four grades on the 854 set; the user's picks in round 7,
spot 9 and round 6; no agent labels).
  1  burst 660 table: JPEG and RAW readings, the shipped level, and the RAW-only candidates (R3, R2 fitted on all 835 rows of the 854 set)
  2  readings by ISO band and by level on the card's frames4 subset (861 frames)
  4  label checks: spot 9 (24 picks), round 7 (picks soft / mid / sharp; scored vs No-Edge Rule frames), round 6 ge6400 (rank pseudo-label)
  5  RAW no-detail test candidates on round 7 noedge frames and spot 9, and on burst 660
Usage: m2_checks.py   Output: stdout, $FUSCAL_OUT/m2_checks.txt. Needs $FUSCAL_OUT/v2.csv (m3_v2.py)."""

import csv
import json
import os

import numpy as np
import pandas as pd

import m1_models as M
import v3lib as L

SC = os.environ['MAGPIE_SCRATCH']
OUT = os.environ['FUSCAL_OUT']
FLOOR_X = 1.3178  # x_E at the s = 0.4 px floor
FLOOR_Z = float(np.log10(0.3))  # lum_z2_log10 floor
OUTL = []


def say(s=''):
    print(s, flush=True)
    OUTL.append(s)


def rd(p):
    return list(csv.DictReader(open(p, newline='')))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def lev4(p):
    return 'sharp' if p >= 0.78 else 'likely' if p >= 0.31 else 'unsure' if p >= 0.14 else 'soft'


class Mods:
    def __init__(self):
        S, X, pri = M.load()
        self.S = S
        fr = S['iso'] >= 1600
        self.f = {k: M.fit(X, S, c, fr) for k, c in M.COLS.items()}

    def p(self, name, x5, sn):
        """x5: (n, 5) fa_p, tile75, r2, z2, x_E (NaN = missing); returns p"""
        x5 = np.atleast_2d(np.asarray(x5, float))
        c = M.COLS[name]
        z = self.f[name].logit(x5[:, c], np.atleast_1d(np.asarray(sn, float)))
        return M.p_of(z)


def feats_of(c):
    """5 inputs from a viewer cache entry"""
    return [
        num(c.get('fa_p')),
        num(c.get('fa_tile75')),
        num(c.get('lum_r2post')),
        num(c.get('lum_z2_log10')),
        num(c.get('raw_ew_x')),
    ]


def v2map():
    return {(r['set'], r['file']): r for r in rd(os.path.join(OUT, 'v2.csv'))}


def step1(mods, V2):
    c = json.load(open(os.path.join(SC, 'rawonly', 'state660', 'cache.json')))
    c9 = {v['file']: v for v in json.load(open(os.path.join(SC, 'rawonly', 'state9', 'cache.json'))).values()}
    pk9 = spot9_picks()
    say('## Step 1: burst 660 (card R52_1931-1941), per frame')
    say(
        'file  ISO  fa_sn  fa_tiles  tile75  level  r2post  z2  x_E(state,se)  v2state(zREF,zB2)  R3 p/level  R2 p/level  user grade (spot 9)'
    )
    lv660 = {f['file']: f for f in json.load(open(os.path.join(SC, 'rawonly', 'f660.json')))['frames']}
    rows = sorted(c.values(), key=lambda v: v['file'])
    for v in rows:
        x = feats_of(v)
        sn = v['fa_sn']
        p3 = mods.p('R3', x, sn)[0]
        p2 = mods.p('R2', x, sn)[0]
        ff = lv660[v['file']]
        lv = ff['level'] + (f' p{ff["mg_p"]:.3f}' if ff.get('mg_p') is not None else '')
        e = V2[('660', v['file'])]
        g = pk9.get(v['file'], '')
        say(
            f'{v["file"]}  {v["iso"]}  {sn:.2f}  {v["fa_tiles"]}  {x[1]:.3f}  {lv}  {x[2]:+.3f}  {x[3]:+.3f}  {x[4]:+.3f}({v["raw_ew_state"]},{v["raw_ew_se"]:.2f})  '
            f'{e["state"]}({float(e["z_REF"]):.1f},{float(e["z_B2"]):.1f})  {p3:.3f}/{lev4(p3)}  {p2:.3f}/{lev4(p2)}  {g}'
        )
    say('(p of shipped merged9 is not computed for noedge frames: no p; frame 1931 has one tile and scores)')


def spot9_picks():
    st = M_replay(os.path.join(SC, 'spot9', 'round', 'picks.csv'))
    it = rd(os.path.join(SC, 'spot9', 'round', 'strata.csv'))
    return {it[k]['file']: v for k, v in st.items() if v != 'skip'}


def M_replay(path):
    st = {}
    for r in rd(path):
        if r['undo'] == '1':
            st.pop(int(r['item']), None)
        else:
            st[int(r['item'])] = r['pick']
    return st


def step2(mods):
    d = pd.read_pickle(os.path.join(SC, 'noedge', 'frames4.pkl'))
    c = {v['file']: v for v in json.load(open(os.path.join(SC, 'noedge', 'state4', 'cache.json'))).values()}
    d['r2'] = [num(c.get(f, {}).get('lum_r2post')) for f in d['file']]
    d['z2'] = [num(c.get(f, {}).get('lum_z2_log10')) for f in d['file']]
    d['nedge'] = ~np.isfinite(d['fa_tile75'].astype(float))
    d['xfl'] = np.abs(d['raw_ew_x'].astype(float) - FLOOR_X) < 1e-3
    d['zfl'] = d['z2'] <= FLOOR_Z + 1e-3
    say('\n## Step 2: frames4 subset (861 frames), readings by ISO band')
    say(
        'band  n  noedge%  fa_sn med  tile75 med  r2post med  z2 med  z2 at floor%  x_E edge%  x_E none%  x_E texture%  x_E lowsnr%  x_E at floor%  x_E med (state edge)'
    )
    bands = [
        ('<8000', d.iso < 8000),
        ('8000', d.iso == 8000),
        ('10000', d.iso == 10000),
        ('12800', d.iso == 12800),
        ('16000', d.iso == 16000),
        ('20000', d.iso == 20000),
        ('25600', d.iso == 25600),
        ('>=12800', d.iso >= 12800),
    ]
    for bn, mk in bands:
        g = d[mk]
        if not len(g):
            continue
        st = g.raw_ew_state
        e = g[st == 'edge']
        say(
            f'{bn}  {len(g)}  {100 * g.nedge.mean():.0f}  {g.fa_sn.median():.2f}  {g.fa_tile75.astype(float).median():.3f}  {g.r2.median():+.3f}  {g.z2.median():+.3f}  {100 * g.zfl.mean():.0f}  '
            f'{100 * (st == "edge").mean():.0f}  {100 * (st == "none").mean():.0f}  {100 * (st == "texture").mean():.0f}  {100 * (st == "lowsnr").mean():.0f}  {100 * g.xfl.mean():.0f}  {e.raw_ew_x.astype(float).median():+.2f}'
        )
    say('\nby shipped level (all ISO >= 12800 frames, and all frames)')
    say('level  n(>=12800)  n(all)  fa_sn med(>=12800)  r2post med  z2 med  z2 floor%  x_E edge%  x_E floor%')
    for lv in ('sharp', 'likely', 'unsure', 'soft', 'lost', 'noedge'):
        g = d[(d.level == lv) & (d.iso >= 12800)]
        a = d[d.level == lv]
        if not len(a):
            continue
        gg = g if len(g) else a
        st = gg.raw_ew_state
        say(
            f'{lv}  {len(g)}  {len(a)}  {gg.fa_sn.median():.2f}  {gg.r2.median():+.3f}  {gg.z2.median():+.3f}  {100 * gg.zfl.mean():.0f}  {100 * (st == "edge").mean():.0f}  {100 * gg.xfl.mean():.0f}'
        )
    say('\nnoedge share by ISO and by fa_sn (all frames4)')
    for lo, hi in ((0, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 99)):
        g = d[(d.fa_sn >= lo) & (d.fa_sn < hi)]
        if len(g):
            say(
                f'  fa_sn {lo}-{hi}: n {len(g)}, noedge {100 * g.nedge.mean():.0f}%, level sharp/likely/unsure/soft/lost/noedge = '
                + '/'.join(
                    str(int((g.level == l).sum())) for l in ('sharp', 'likely', 'unsure', 'soft', 'lost', 'noedge')
                )
            )
    return d


def cls_stats(name, p, lab, extra=''):
    """lab: 0 soft, 1 mid, 2 sharp. mean p per class, AUC sharp vs rest, 3-class agreement (cuts 0.31 / 0.78)"""
    p = np.asarray(p, float)
    lab = np.asarray(lab)
    ok = np.isfinite(p)
    pc = np.where(p >= 0.78, 2, np.where(p >= 0.31, 1, 0))
    mean = [f'{np.nanmean(p[ok & (lab == k)]):.2f}' if (ok & (lab == k)).any() else 'na' for k in range(3)]
    agree = [f'{(pc[ok & (lab == k)] == k).sum()}/{(ok & (lab == k)).sum()}' for k in range(3)]
    a = L.auc(p[ok], lab[ok] == 2) if (lab[ok] == 2).any() and (lab[ok] != 2).any() else float('nan')
    say(
        f'  {name:14s} n {int(ok.sum())}  mean p soft/mid/sharp {"/".join(mean)}  class agreement soft {agree[0]}, mid {agree[1]}, sharp {agree[2]}  AUC sharp-vs-rest {a:.3f}  {extra}'
    )


GR = {'soft': 0, 'mid': 1, 'sharp': 2}


def step4(mods, V2):
    say('\n## Step 4: label checks (HUMAN picks of the user)')
    # --- spot 9
    c9 = {v['file']: v for v in json.load(open(os.path.join(SC, 'rawonly', 'state9', 'cache.json'))).values()}
    it = rd(os.path.join(SC, 'spot9', 'round', 'strata.csv'))
    pk = M_replay(os.path.join(SC, 'spot9', 'round', 'picks.csv'))
    rows = []
    for k, v in pk.items():
        if v == 'skip':
            continue
        r = it[k]
        cc = c9[r['file']]
        x = feats_of(cc)
        rows.append((r['file'], int(r['iso']), cc['fa_sn'], x, GR[v], r['stratum'], num(cc.get('mg_p'))))
    say(
        f'\nspot 9: {len(rows)} graded frames (strata {sorted({r[5] for r in rows})}); grades soft/mid/sharp = {[sum(r[4] == k for r in rows) for k in range(3)]}'
    )
    tabs(mods, V2, 'spot9', rows)
    # --- round 7
    p7 = {(r['file'], r['datetime']): r for r in rd(os.path.join(SC, 'rater7', 'work', 'pool7.csv'))}
    fr = pd.read_csv(
        os.path.join(SC, 'rater6', 'work', 'af_ungated', 'frames.csv'),
        usecols=['file', 'time', 'lum_r2post', 'lum_z2_log10'],
    )
    fm = {(a, b): (c, d) for a, b, c, d in zip(fr.file, fr.time, fr.lum_r2post, fr.lum_z2_log10)}
    ew = {r['key']: r for r in rd(os.path.join(SC, 'rater7', 'work', 'ew7.csv'))}
    st = rd(os.path.join(SC, 'rater7', 'strata.csv'))
    pk7 = M_replay(os.path.join(SC, 'rater7', 'picks.csv'))
    rows = []
    for k, v in pk7.items():
        if v == 'skip':
            continue
        r = st[k]
        q = p7[(r['file'], r['datetime'])]
        r2, z2 = fm[(r['file'], r['datetime'])]
        xe = num(r['x_E'])
        x = [
            num(q['X0']) if q['scored'] == 'True' else float('nan'),
            num(q['X1']) if q['scored'] == 'True' else float('nan'),
            r2,
            z2,
            xe,
        ]
        rows.append(
            (
                r['file'],
                int(float(r['iso'])),
                num(q['fa_sn']),
                x,
                GR[v],
                'noedge' if q['noedge'] == 'True' else 'scored',
                num(q['mg_p']),
            )
        )
    say(
        f'\nround 7: {len(rows)} graded; noedge {sum(r[5] == "noedge" for r in rows)}, scored {sum(r[5] == "scored" for r in rows)}'
    )
    tabs(mods, V2, 'r7ne', rows)
    return rows


def tabs(mods, V2, key, rows):
    sn = np.array([r[2] for r in rows])
    X = np.array([r[3] for r in rows])
    lab = np.array([r[4] for r in rows])
    iso = np.array([r[1] for r in rows])
    kind = np.array([r[5] for r in rows])
    ne = ~np.isfinite(X[:, 1])
    mg = np.array([r[6] for r in rows])
    P3, P2, P9 = mods.p('R3', X, sn), mods.p('R2', X, sn), mods.p('M9', X, sn)
    for sel_name, sel in (
        ('all', np.ones(len(rows), bool)),
        ('ISO >= 12800', iso >= 12800),
        ('ISO >= 6400', iso >= 6400),
        ('No-Edge Rule frames', ne),
        ('scored frames', ~ne),
        ('scored, ISO >= 12800', ~ne & (iso >= 12800)),
        ('scored, fa_sn >= 5', ~ne & (sn >= 5)),
    ):
        sel = sel & True
        if not sel.any():
            continue
        say(
            f' {sel_name}: n {int(sel.sum())}, grades soft/mid/sharp = {[int((lab[sel] == k).sum()) for k in range(3)]}'
        )
        if (~ne & sel).any():
            cls_stats('shipped merged9', np.where(ne, np.nan, mg)[sel], lab[sel])
        cls_stats('R3 (RAW only)', P3[sel], lab[sel])
        cls_stats('R2 (no x_E)', P2[sel], lab[sel])
    return P3, P2, ne


def step5(mods, V2, rows7, d4):
    say('\n## Step 5: RAW no-detail candidates, per frame set (HUMAN picks)')

    # build candidate flags per item for r7 noedge + spot9 + 660
    def cand(x, se, state, v2s):
        return dict(
            xstate_edge=(state == 'edge'),
            xE_not_floor=(abs(x[4] - FLOOR_X) > 1e-3) if np.isfinite(x[4]) else False,
            edge_se_le_035=(state == 'edge' and se <= 0.35) if np.isfinite(se) else False,
            z2_above_floor=(x[3] > FLOOR_Z + 1e-3),
            v2_detail=(v2s == 'detail'),
            v2_not_nodetail=(v2s != 'nodetail'),
        )

    def tabulate(name, items):
        # items: (grade, x, se, state, v2state)
        lab = np.array([i[0] for i in items])
        say(f'\n{name}: n {len(items)}, grades soft/mid/sharp = {[int((lab == k).sum()) for k in range(3)]}')
        C = [cand(i[1], i[2], i[3], i[4]) for i in items]
        for k in C[0]:
            f = np.array([c[k] for c in C])
            say(
                f'  {k:18s} passes (detail found) {int(f.sum()):3d}: soft {int(((lab == 0) & f).sum())}/{int((lab == 0).sum())}, mid {int(((lab == 1) & f).sum())}/{int((lab == 1).sum())}, sharp {int(((lab == 2) & f).sum())}/{int((lab == 2).sum())}'
            )

    # round 7 noedge
    c6 = pd.read_csv(
        os.path.join(SC, 'rater6', 'work', 'af_ungated', 'frames.csv'),
        usecols=['file', 'time', 'lum_r2post', 'lum_z2_log10'],
    )
    st = rd(os.path.join(SC, 'rater7', 'strata.csv'))
    pk7 = M_replay(os.path.join(SC, 'rater7', 'picks.csv'))
    p7 = {(r['file'], r['datetime']): r for r in rd(os.path.join(SC, 'rater7', 'work', 'pool7.csv'))}
    fm = {(a, b): (c, d) for a, b, c, d in zip(c6.file, c6.time, c6.lum_r2post, c6.lum_z2_log10)}
    items = []
    for k, v in pk7.items():
        if v == 'skip':
            continue
        r = st[k]
        q = p7[(r['file'], r['datetime'])]
        if q['noedge'] != 'True':
            continue
        r2, z2 = fm[(r['file'], r['datetime'])]
        x = [np.nan, np.nan, r2, z2, num(r['x_E'])]
        items.append((GR[v], x, num(r['se']), r['state'], V2[('r7ne', r['file'])]['state']))
    tabulate('round 7, frames the No-Edge Rule dropped', items)
    hi = [
        i
        for i, (k, v) in zip(
            items,
            [
                (k, v)
                for k, v in pk7.items()
                if v != 'skip' and p7[(st[k]['file'], st[k]['datetime'])]['noedge'] == 'True'
            ],
        )
        if float(st[k]['iso']) >= 12800
    ]
    # spot 9
    c9 = {v['file']: v for v in json.load(open(os.path.join(SC, 'rawonly', 'state9', 'cache.json'))).values()}
    s9 = rd(os.path.join(SC, 'spot9', 'round', 'strata.csv'))
    pk = M_replay(os.path.join(SC, 'spot9', 'round', 'picks.csv'))
    it9 = []
    it9hi = []
    for k, v in pk.items():
        if v == 'skip':
            continue
        r = s9[k]
        cc = c9[r['file']]
        t = (GR[v], feats_of(cc), num(cc.get('raw_ew_se')), cc.get('raw_ew_state'), V2[('spot9', r['file'])]['state'])
        it9.append(t)
        if int(r['iso']) >= 12800:
            it9hi.append(t)
    tabulate('spot 9 (all graded)', it9)
    tabulate('spot 9 (ISO >= 12800)', it9hi)
    # burst 660 (no grades, except two in spot 9): the state alone
    c = json.load(open(os.path.join(SC, 'rawonly', 'state660', 'cache.json')))
    say('\nburst 660 (no grades except 1932 and 1936 via spot 9): candidate passes')
    for v in sorted(c.values(), key=lambda v: v['file']):
        x = feats_of(v)
        e = V2[('660', v['file'])]['state']
        cc = cand(x, v['raw_ew_se'], v['raw_ew_state'], e)
        say(f'  {v["file"]} ' + ' '.join(f'{k}={int(b)}' for k, b in cc.items()))


def step6_round6(mods):
    say('\n## Round 6 (ge6400 stratum): which readings agree with the rank pseudo-label (HUMAN picks, indirect)')
    import analyse6 as A6

    items = rd(os.path.join(SC, 'rater6', 'strata.csv'))
    pool = rd(os.path.join(SC, 'rater6', 'work', 'pool.csv'))
    picks = A6.replay(os.path.join(SC, 'rater6', 'picks.csv'))
    fr = pd.read_csv(
        os.path.join(SC, 'rater6', 'work', 'af_ungated', 'frames.csv'),
        usecols=['file', 'time', 'lum_r2post', 'lum_z2_log10', 'fa_sn'],
    )
    fm = {(a, b): (c, d, e) for a, b, c, d, e in zip(fr.file, fr.time, fr.lum_r2post, fr.lum_z2_log10, fr.fa_sn)}
    # R2 per pool row
    for o in pool + items:
        t = fm.get((o['file'], o['datetime']))
        if t is None or not np.isfinite(t[2]):
            o['R2'] = float('nan')
            continue
        o['R2'] = float(mods.f['R2'].logit(np.array([[t[0], t[1]]]), np.array([t[2]]))[0])
    from items5 import pct_rank

    tab = {}
    for o in pool:
        if np.isfinite(o['R2']):
            tab.setdefault(o['band'], []).append(o['R2'])
    sc = A6.score(items, pool, picks)
    by = {int(o['idx']): o for o in items}
    res = {k: [] for k in ('ungated', 'jpeg', 'gated0.02', 'R2')}
    n = 0
    for r in sc:
        o = by[r['idx']]
        if o['band'] != 'ge6400':
            continue
        rk = pct_rank(o['R2'], tab[o['band']]) if np.isfinite(o['R2']) else np.nan
        shown = {'ungated': 'ungated', 'jpeg': 'jpeg', 'gated': 'gated0.02'}[r['pick']]
        # label: side of the shown reading; recompute from agree of the shown reading
        lab_sharp = r['agree'][shown] and True
        # sharp label = shown reading rank >= 0.5 ; recover from agreement of the shown reading with itself is always True, so recompute
        n += 1
        res.setdefault('rows', []).append((r, rk))
    say(f'  ge6400 picked items: {n}')
    # recompute the label exactly as analyse6.score (the shown reading's own rank >= 0.5)
    tabr = A6.rank_tables(pool)
    agree = {k: [] for k in ('ungated', 'jpeg', 'gated0.02', 'R2')}
    for r, rk in res.get('rows', []):
        o = by[r['idx']]
        rv = A6.readings(o)
        rkv = {
            k: pct_rank(v, tabr[(o['band'], k)]) if np.isfinite(v) and len(tabr.get((o['band'], k), [])) > 2 else np.nan
            for k, v in rv.items()
        }
        shown = {'ungated': 'ungated', 'jpeg': 'jpeg', 'gated': 'gated0.02'}[r['pick']]
        sharp = rkv[shown] >= 0.5
        for k in ('ungated', 'jpeg', 'gated0.02'):
            agree[k].append(np.isfinite(rkv[k]) and (rkv[k] >= 0.5) == sharp)
        agree['R2'].append(np.isfinite(rk) and (rk >= 0.5) == sharp)
    for k, v in agree.items():
        say(f'  {k:10s} agrees with the label side: {int(np.sum(v))}/{len(v)} = {np.mean(v):.2f}')


def main():
    mods = Mods()
    V2 = v2map()
    step1(mods, V2)
    d4 = step2(mods)
    rows7 = step4(mods, V2)
    step5(mods, V2, rows7, d4)
    step6_round6(mods)
    open(os.path.join(OUT, 'm2_checks.txt'), 'w').write('\n'.join(OUTL) + '\n')


if __name__ == '__main__':
    main()
