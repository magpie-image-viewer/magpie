"""Preview of maths-audit fix 2 on the owner's pairs (magpie, 2026-11-11). RANK TEST ONLY, an emulation, not the built change: the
readings are those of dump.json (recomputed from the RAWs at main, merged38); only the noise-only SD of the Detail SNR and of the
Empty Target bounds is multiplied by the measured ratio r of snr_sd_spike.py (rows.json), then the shipped level (levelv3.level_of)
is re-run. Frames are joined by set, burst and the tdf / tdm values. Labels: owner pair picks (human). Pre-set reading of the result:
build the change when no set or ISO band loses with a paired burst-bootstrap CI below 0; otherwise report and stop.
Usage: snr_sd_preview.py REPO DUMP_JSON ROWS_JSON"""

import json, math, os, sys
import numpy as np

REPO = sys.argv[1]
sys.path.insert(0, os.path.join(REPO, '.claude', 'skills', 'magpie-harness', 'scripts'))
import _mh

_mh.load_env()
_mh.use_tree(REPO)
import validate as V
import mh_truth as T
from field import levelv3 as L3, emptytarget as E

D = json.load(open(sys.argv[2]))
rows = json.load(open(sys.argv[3]))
by = {}
for x in rows:
    by.setdefault((x['set'], x['burst']), []).append(x)


def state_of(td, a, b, r):
    m = td['m']
    s2 = a * max(m, 0.0) + b
    L = U = 0.0
    if m > 0:
        for S, nb in zip(td['S'], td['nb']):
            if not nb or not math.isfinite(S):
                continue
            sd = r * td['kappa'] * s2 * math.sqrt(nb) / td['N']
            L = max(L, math.sqrt(max(S - E.K_SD * sd, 0.0)) / m)
            U = max(U, math.sqrt(max(S + E.K_SD * sd, 0.0)) / m)
    return '' if L >= E.C_MIN else (E.STATE_EMPTY if U < E.C_MIN else E.STATE_NOISY)


KEYS = ('fa_tile75', 'sn_ref', 'tdm', 'tdf', 'airy', 'ew_s', 'raw_cut', 'c_zc', 'lum_z2_log10')
stat = dict(joined=0, unjoined=0, par_bad=0, st_bad=0, moved=0, lost_s=0, gained_s=0, gate_lost=0)
moved = []
for ck, e in D.items():
    if ck.startswith('_'):
        continue
    sname, key, _ = ck.split('|')
    cand = by.get((sname, key), [])
    for f in e['frames']:
        f['S_new'] = f.get('s_crop')
        if f.get('tdf') is None or f.get('sn_ref') is None:
            continue
        hit = [
            x
            for x in cand
            if x['tdf'] == x['tdf'] and abs(x['tdf'] - f['tdf']) < 1e-9 and abs(x['tdm'] - f['tdm']) < 1e-9
        ]
        if not hit:
            stat['unjoined'] += 1
            continue
        x = hit[0]
        stat['joined'] += 1
        g = {k: f.get(k) for k in KEYS}
        s0 = L3.level_of(g, bool(f.get('smear')))['S'] if not f.get('tg') else None
        if (s0 is None) != (f.get('s_crop') is None) or (s0 is not None and abs(s0 - f['s_crop']) > 0.05):
            stat['par_bad'] += 1
        if f.get('td') and state_of(f['td'], x['a'], x['b'], 1.0) != (f.get('tg') or ''):
            stat['st_bad'] += 1
        lr = math.log10(x['r'])
        g2 = dict(g, tdf=max(f['tdf'] - lr, math.log10(E.Z_FLOOR)), tdm=max(f['tdm'] - lr, math.log10(E.Z_FLOOR)))
        st = state_of(f['td'], x['a'], x['b'], x['r']) if f.get('td') else (f.get('tg') or '')
        s1 = None if st else L3.level_of(g2, bool(f.get('smear')))['S']
        f['S_new'] = s1
        if 10 ** f['tdf'] >= 3 > 10 ** g2['tdf']:
            stat['gate_lost'] += 1
        if (s1 is None) != (s0 is None) or (s1 is not None and abs(s1 - s0) > 0.05):
            stat['moved'] += 1
            stat['lost_s'] += s1 is None and s0 is not None
            stat['gained_s'] += s1 is not None and s0 is None
            moved.append(
                (
                    ck.split('|')[1][-22:],
                    f['name'],
                    e['iso'],
                    round(x['r'], 2),
                    round(10 ** f['tdf'], 1),
                    None if s0 is None else round(s0, 1),
                    None if s1 is None else round(s1, 1),
                    st,
                )
            )
print(stat)
d = _mh.data_dir()
sets = {p.split('=')[0]: V.read_picks(os.path.join(d, p.split('=')[1]), p.split('=')[0]) for p in T.PICKS}
recs = []
for sname, groups in sets.items():
    for (key, crop), g in groups.items():
        e = D.get(f'{sname}|{key}|{crop}')
        if not e:
            continue
        fr = {f['name']: f for f in e['frames']}
        for a, b, pick, kind in g['rows'].values():
            if pick != 'T':
                recs.append(dict(set=sname, iso=e['iso'], burst=key, pick=1 if pick == 'L' else -1, fa=fr[a], fb=fr[b]))


def ag(r, c):
    a, b = r['fa'].get(c), r['fb'].get(c)
    if a is None or b is None or a == b:
        return 0.5
    return float((a > b) == (r['pick'] > 0))


def grp(r):
    return (r['set'], '<1600' if r['iso'] < 1600 else '1600-5000' if r['iso'] <= 5000 else '>=6400')


G = {}
for r in recs:
    G.setdefault(grp(r), []).append(r)
    G.setdefault((r['set'], 'all'), []).append(r)
    G.setdefault(('all', 'all'), []).append(r)
rng = np.random.default_rng(1)
print('set iso n | ship | fix | diff [burst CI] | flips (+better, -worse)')
for k in sorted(G):
    rs = G[k]
    v0 = np.array([ag(r, 's_crop') for r in rs])
    v1 = np.array([ag(r, 'S_new') for r in rs])
    b = sorted({r['burst'] for r in rs})
    bi = {x: i for i, x in enumerate(b)}
    idx = np.array([bi[r['burst']] for r in rs])
    d1 = np.bincount(idx, v1 - v0, len(b))
    n = np.bincount(idx, minlength=len(b))
    ds = [d1[s].sum() / n[s].sum() * 100 for s in (rng.integers(0, len(b), len(b)) for _ in range(2000))]
    print(
        f'{k[0]:4}{k[1]:>10}{len(rs):6d} | {v0.mean() * 100:5.2f} | {v1.mean() * 100:5.2f} | {(v1.mean() - v0.mean()) * 100:+5.2f} [{np.percentile(ds, 2.5):+5.2f}, {np.percentile(ds, 97.5):+5.2f}] | {int((v1 != v0).sum())} (+{int((v1 > v0).sum())}, -{int((v1 < v0).sum())})'
    )
print('frames whose S moved (burst, frame, iso, r, z_f before, S ship, S fix, target state):')
for m in sorted(moved, key=lambda t: -abs((t[5] or 0) - (t[6] or 0)))[:25]:
    print('  ', m)
