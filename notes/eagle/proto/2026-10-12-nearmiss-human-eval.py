# PROTOTYPE, not runtime code. eagle 2026-10-12.
"""Near-miss set re-scored on the user's HUMAN grades (rate-viewer session of 2026-10-12).

Labels: ratings_rate.csv of the scratch rate viewer, last row per file; rating sharp 2, slight 1, soft 0; motion,
nosubject and unrated frames are dropped. Bursts 03 (cam0929-card1 b31, motion, no grades) and 11 (park1 b348, skipped)
are excluded by the user's caveats. Burst 01 (park1 b206) is partial (9 of 21 graded) and its only slight frame looks
like motion blur to the user: it is out of the main focus pairs and shown as a sensitivity set.
The user graded the head/eye region wherever the subject breakdown was on (USER_NOTES.md), so every reading is
scored on three regions where available:
- AF box: runtime row of the rate viewer (verdict, level, es_rel, JPEG fa_p) and eagle's prototypes on the AF box of
  the rawnoise base (fl_nearmiss16.csv);
- eye zone (the runtime subject zone, fusion.fa_sm_zone of state/tracked.json) and head box (parts.head.box):
  runtime subject readings from tracked.json (subject level and p, JPEG fa_p on the zone, runtime RAW Detail on the
  zone, Fusion p on the zone) and eagle's prototypes re-run there (fl_zone_human.csv).
Readings, higher = sharper: RAW Box fa_p / tile75 on the pruned and the shrink decode, RAW Detail r2post (GRB), L0 excess
a_q75, L0/L1 ratios c_auto_tot and c_auto_q75.

Metrics: within-burst pair accuracy (ties 0.5), (i) sharp vs not sharp (slight or soft), (ii) ordinal sharp > slight >
soft; pooled over bursts; 95 % CI from a bootstrap over bursts (2000 draws, seed 20261012); paired differences use the
same draws. A missing reading ranks lowest in its burst.
Usage: py.sh 2026-10-12-nearmiss-human-eval.py <rate-viewer dir> fl_nearmiss16.csv fl_zone_human.csv"""

import csv
import json
import os
import sys

import numpy as np

EXCLUDE = {'03', '11'}
PARTIAL_MOTION = {'01'}
PARTS_ON = {'07', '08', '09', '10', '12', '14', '15'}  # subject breakdown (head/eye parts) was on: graded on head/eye
BOX_MODE_NO_SUBJECT = {'01', '13', '16'}  # graded in AF-box mode, no subject tracking
GRADE = {'sharp': 2, 'slight': 1, 'soft': 0}
LEVEL = {'sharp': 3, 'likely': 2, 'unsure': 1}
BANDS = (('ISO < 1600', 0, 1600), ('ISO 1600-8000', 1600, 9000), ('ISO >= 10000', 9000, 1e9))
PROTO = (
    ('prune box fa_p', None),
    ('shrink box fa_p', None),
    ('prune box tile75', 'prune_es_q75'),
    ('shrink box tile75', 'shrink_es_q75'),
    ('RAW Detail r2post', 'GRB_r2post'),
    ('L0 excess a_q75', 'fl_a_q75'),
    ('L0/L1 c_auto_tot', 'fl_c_auto_tot'),
    ('L0/L1 c_auto_q75', 'fl_c_auto_q75'),
)


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def proto_readings(r):
    """eagle prototype readings of one fl row (dict name -> value)"""
    from field import cppmodel

    out = {}
    for m in ('prune', 'shrink'):
        row = {
            'rb_' + k: num(r.get(f'{m}_{k}'))
            for k in ('es_c50', 'es_n50', 'ob_q25', 'ob_med', 'ob_n', 'tiles_c', 'hf_n', 'tx_ok', 'p_tex')
        }
        out[f'{m} box fa_p'] = cppmodel.classify(row, prefix='rb_')[0] if num(r.get(f'{m}_rc')) == 0 else np.nan
    for nm, col in PROTO:
        if col:
            out[nm] = num(r.get(col))
    return out


def fill(v):
    v = np.asarray(v, float)
    lo = np.nanmin(v) - 1 if np.isfinite(v).any() else -1
    return np.where(np.isfinite(v), v, lo)


def burst_counts(v, g):
    D = v[:, None] - v[None, :]
    R = np.where(D > 0, 1.0, np.where(D == 0, 0.5, 0.0))
    hi = g[:, None] > g[None, :]
    bi = (g[:, None] == 2) & (g[None, :] < 2)
    return R[bi].sum(), bi.sum(), R[hi].sum(), hi.sum()


def table(score, burst, grade, ids):
    v = fill(score)
    return {b: burst_counts(v[burst == b], grade[burst == b]) for b in ids}


def acc(t, ids, k):
    c = sum(t[b][2 * k] for b in ids)
    n = sum(t[b][2 * k + 1] for b in ids)
    return (c / n if n else float('nan')), int(n)


def boot(tabs, ids, k, seed=20261012, n=2000):
    rng = np.random.default_rng(seed)
    ids = [b for b in ids if tabs[0][b][2 * k + 1] > 0]
    out = np.full((n, len(tabs)), np.nan)
    for i in range(n):
        pick = [ids[q] for q in rng.choice(len(ids), len(ids))]
        for j, t in enumerate(tabs):
            m = sum(t[b][2 * k + 1] for b in pick)
            out[i, j] = sum(t[b][2 * k] for b in pick) / m if m else np.nan
    return out, len(ids)


def load(rv, fl_af, fl_zone):
    last = {}
    for r in csv.DictReader(open(os.path.join(rv, 'ratings_rate.csv'))):
        last[r['path']] = r
    tr = json.load(open(os.path.join(rv, 'state', 'tracked.json')))
    sub = {}
    for folder, bursts in tr.items():
        for bv in bursts.values():
            for fn, x in bv['frames'].items():
                if len(x) > 8 and isinstance(x[8], dict):
                    sub[os.path.join(folder, fn)] = x
    af = {os.path.realpath(r['path']): r for r in csv.DictReader(open(fl_af))}
    zn = {}
    for r in csv.DictReader(open(fl_zone)):
        zn[(r['path'], r['tag'].split('|')[1])] = r
    frames = []
    for p, u in last.items():
        f = dict(path=p, user=u, sc={})
        f['sc']['AF: runtime verdict'] = 1.0 if u['verdict'] == 'sharp' else 0.0
        f['sc']['AF: runtime level'] = float(LEVEL.get(u['band'], 0))
        f['sc']['AF: runtime es_rel'] = num(u['es_rel'])
        f['sc']['AF: JPEG fa_p'] = num(u['fa_p'])
        a = af.get(os.path.realpath(p))
        for k, v in (proto_readings(a) if a else {}).items():
            f['sc']['AF: ' + k] = v
        x = sub.get(p)
        if x is not None:
            e, fu = x[8], x[8].get('fusion') or {}
            f['sc']['zone: runtime subject level'] = float(LEVEL.get(e.get('slevel'), 0))
            f['sc']['zone: runtime subject p'] = num(e.get('sp'))
            f['sc']['zone: runtime Fusion p'] = num(fu.get('fa_sm_mg_p'))
            f['sc']['zone: runtime JPEG fa_p'] = num(fu.get('fa_sm_fa_p'))
            f['sc']['zone: runtime RAW Detail'] = num(fu.get('fa_sm_lum_r2post'))
            f['part'] = fu.get('part') or e.get('part')
        for reg in ('eye', 'head'):
            z = zn.get((p, reg))
            if z:
                for k, v in proto_readings(z).items():
                    f['sc'][f'{"zone" if reg == "eye" else reg}: ' + k] = v
        frames.append(f)
    return frames


def main(rv, fl_af, fl_zone):
    frames = load(rv, fl_af, fl_zone)
    names = []
    for f in frames:
        for k in f['sc']:
            if k not in names:
                names.append(k)
    S = {k: np.array([f['sc'].get(k, np.nan) for f in frames]) for k in names}
    user = [f['user'] for f in frames]
    dirn0 = np.array([u['dir'][:2] for u in user])
    for k in [k for k in names if k.startswith('AF: ')]:
        z = 'zone: ' + k[4:]
        if z in S:
            S['match: ' + k[4:]] = np.where(np.isin(dirn0, list(BOX_MODE_NO_SUBJECT)), S[k], S[z])
    for k in ('runtime verdict', 'runtime es_rel', 'JPEG fa_p'):
        z = {
            'runtime verdict': 'zone: runtime subject level',
            'runtime es_rel': 'zone: runtime subject p',
            'JPEG fa_p': 'zone: runtime JPEG fa_p',
        }[k]
        S['match: runtime ' + k.replace('runtime ', '') + ' (zone: ' + z[6:] + ')'] = np.where(
            np.isin(dirn0, list(BOX_MODE_NO_SUBJECT)), S['AF: ' + k], S[z]
        )
    names = list(S)
    dirn = np.array([u['dir'][:2] for u in user])
    burst = np.array([u['dir'] for u in user])
    iso = np.array([num(u['iso']) for u in user])
    grade = np.array([GRADE.get(u['rating'], -1) for u in user])
    has_eye = np.isfinite(S['zone: prune box fa_p'])
    parts_on = np.isin(dirn, list(PARTS_ON))
    has_head = np.isfinite(S['head: prune box fa_p'])
    keep = (grade >= 0) & ~np.isin(dirn, list(EXCLUDE))
    print(f'graded rows {len(frames)}; usable focus grades {keep.sum()} (bursts 03, 11 and motion/nosubject out)')
    for b in sorted(set(burst[keep])):
        m = keep & (burst == b)
        kinds = sorted({u['box_kind'] + '/' + u['mode'] for u, k in zip(user, m) if k})
        parts = sorted({str(f.get('part')) for f, k in zip(frames, m) if k})
        print(
            f'  {b}: sharp {np.sum(grade[m] == 2)}, slight {np.sum(grade[m] == 1)}, soft {np.sum(grade[m] == 0)};'
            f' rating mode {kinds}; eye zone {int(np.sum(has_eye[m]))}, head box {int(np.sum(has_head[m]))},'
            f' runtime part {parts}'
        )
    main_ = keep & ~np.isin(dirn, list(PARTIAL_MOTION))
    sets = {
        'A all bursts, AF box (01 out)': (main_, [k for k in names if k.startswith('AF:')]),
        'A+01 all bursts, AF box (01 in)': (keep, [k for k in names if k.startswith('AF:')]),
        'E eye-zone frames (01 out)': (main_ & has_eye, [k for k in names if not k.startswith('head:')]),
        'H head-box frames (01 out)': (main_ & has_head, names),
        'P parts-on bursts (head/eye graded), zone frames': (
            keep & parts_on & has_eye,
            [k for k in names if not k.startswith('head:')],
        ),
        'M matched region: zone where subject/parts, AF box in box-only bursts (01 out)': (
            main_,
            [k for k in names if k.startswith('match:')],
        ),
    }
    for sname, (mk, nm) in sets.items():
        for bname, lo, hi in (('all ISO', 0, 1e9),) + BANDS:
            m = mk & (iso >= lo) & (iso < hi)
            ids = sorted(set(burst[m]))
            if not ids:
                continue
            tabs = [table(S[k][m], burst[m], grade[m], ids) for k in nm]
            for k, kname in ((0, 'sharp vs slight/soft'), (1, 'ordinal')):
                B, nb = boot(tabs, ids, k)
                npairs = acc(tabs[0], ids, k)[1]
                if npairs == 0:
                    continue
                print(f'\n[{sname}] {bname}, {kname}: {npairs} pairs, {nb} bursts with pairs, {int(m.sum())} frames')
                refs = [
                    r
                    for r in (
                        'AF: prune box fa_p',
                        'zone: prune box fa_p',
                        'head: prune box fa_p',
                        'match: prune box fa_p',
                    )
                    if r in nm
                ]
                for j, k2 in enumerate(nm):
                    a, _ = acc(tabs[j], ids, k)
                    lo_, hi_ = np.nanpercentile(B[:, j], [2.5, 97.5])
                    txt = f'  {k2:30s} {a:.3f} [{lo_:.3f}, {hi_:.3f}]'
                    for ref in refs:
                        if ref.split(':')[0] == k2.split(':')[0]:
                            i = nm.index(ref)
                            d = B[:, j] - B[:, i]
                            txt += (
                                f'  vs pruned {a - acc(tabs[i], ids, k)[0]:+.3f} '
                                f'[{np.nanpercentile(d, 2.5):+.3f}, {np.nanpercentile(d, 97.5):+.3f}]'
                            )
                    print(txt)
    print('\nper burst, sharp vs slight/soft accuracy (pairs), 01 included:')
    sel = [
        'AF: runtime verdict',
        'AF: runtime es_rel',
        'AF: JPEG fa_p',
        'AF: prune box fa_p',
        'AF: shrink box fa_p',
        'AF: RAW Detail r2post',
        'zone: runtime subject p',
        'zone: runtime JPEG fa_p',
        'zone: prune box fa_p',
        'zone: shrink box fa_p',
        'zone: RAW Detail r2post',
        'zone: L0 excess a_q75',
        'zone: L0/L1 c_auto_tot',
    ]
    for b in sorted(set(burst[keep])):
        m = keep & (burst == b)
        out = []
        n = 0
        for k in sel:
            if np.isfinite(S[k][m]).sum() < 2:
                out.append(f'{k} -')
                continue
            t = table(S[k][m], burst[m], grade[m], [b])[b]
            n = int(t[1])
            out.append(f'{k} {t[0] / t[1]:.2f}' if t[1] else f'{k} -')
        print(f'  {b} ({n}): ' + '; '.join(out))
    print('\nburst 15 (park30sep b34), per frame:')
    m = burst == '15-park30sep-b34-iso12800'
    cols = [
        'AF: runtime es_rel',
        'AF: JPEG fa_p',
        'AF: prune box fa_p',
        'AF: RAW Detail r2post',
        'zone: runtime subject p',
        'zone: runtime JPEG fa_p',
        'zone: runtime RAW Detail',
        'zone: prune box fa_p',
        'zone: shrink box fa_p',
        'zone: RAW Detail r2post',
        'zone: L0 excess a_q75',
        'head: RAW Detail r2post',
    ]
    print('  file user verdict level subj-level | ' + ' | '.join(cols))
    for i in np.where(m)[0]:
        u = user[i]
        print(
            f'  {u["file"][4:8]} {u["rating"]:6s} {u["verdict"]:5s} {u["band"]:6s} {S["zone: runtime subject level"][i]:.0f} | '
            + ' | '.join(f'{S[k][i]:.3f}' for k in cols)
        )


if __name__ == '__main__':
    main(*sys.argv[1:4])
