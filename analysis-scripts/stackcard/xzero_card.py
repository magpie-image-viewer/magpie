#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow): "x-zero" tables of the stack-card falloff with the owner's corrected focus label
(analysis-scripts/stackcard/labels.json: the in-focus group is frames 1 and 2, x0 = 1.5, frame 0 is near focus on the front side; stacks
with ISO < 800 are excluded, motion smear). Reads the per-frame scores of score_card.py for two ROIs (AF zone of frame 0, and the 480 px
square at its centre, --roi c480) and writes the two tables side by side plus the combined table with the clean old u_geo stacks. No
rescoring here, no model output, no per-stack peak finding (the label is the owner's). Reuses falloff.py (READS, spearman, auc, stat_set,
boot) and falloff_card.py (load_card, scenes_of).

Per stack and reading (the signed analysis-unit value, up = sharper, NaN frames skipped; G = frames 1 and 2, V = mean of their values):
  peak in G      the maximum (ties: any tied frame) lies in G; within 1 frame of G = frames 0..3
  rho            Spearman of the value vs minus the frame index over frames >= 2 (the defocus side), >= 4 frames needed
  spread         cross-stack SD of V (per ISO band, per scene)
  separation     (V - value at frame 2 + k) / cross-stack SD of V, k = 2, 4, 8 frames; median over stacks and share > 0
  range          first frame > 2 whose value is within 10 % of the stack's min-max range above its minimum (the floor); median over the
                 stacks that reach it, share that reach it, and the median with never-reached counted as the stack length
  AUC            P(value in G > value at frames >= 6), pooled over the stacks of the band (a fixed threshold, no per-stack normalising)
Bootstrap unit: the stack, DRAWS draws, 95 % CI. ISO bands of falloff.py; a band with fewer than MIN_N stacks is not shown.

Two labels (both on the kept stacks, ISO >= 800):
  ref   PRIMARY. Per stack x0 = the peak frame of Burst Octaves (bl_rel, the owner-endorsed reference reading; ties: the tied frames, x0 = their
        mean). A stack whose Burst Octaves peak is outside frames 0..3 is flagged and left out of the primary tables. Burst Octaves is the
        label source, so it has no statistics in the primary tables (shown as "reference"). "G" below is then the peak frame(s) of the stack.
        The per-stack x0 and the flags are written to labels.json (x0_bl_rel).
  g12   SECONDARY. The fixed owner label: G = frames 1 and 2 on every kept stack (same columns).

usage: $MAGPIE_PY analysis-scripts/stackcard/xzero_card.py --af DIR/scores --c480 DIR/c480/scores --stacks stacks.csv --out DIR/x0
           [--old OLDDIR --geo ugeo.json]"""

import argparse
import csv
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'stackfalloff'))
sys.path.insert(0, HERE)
import falloff as F  # noqa: E402
import falloff_card as C  # noqa: E402

READS = F.READS
BANDS = F.BANDS
DRAWS = F.DRAWS
MIN_N = 3  # a band with fewer stacks is not shown (the ISO 800 band has 3 once the slow-shutter stacks are out)
FLOOR_FRAC = 0.10  # "range": within this fraction of the stack's min-max range above the minimum
KS = (2, 4, 8)  # separation steps (frames after frame 2)
AUC_FAR = 6  # AUC negatives: frames at or beyond this index
LABELS = os.path.join(HERE, 'labels.json')
REF_KEY = 'bl_rel'  # the reference reading (Burst Octaves) whose peak frame is the primary label
REF_MAX = 3  # a reference peak beyond this frame flags the stack


def load_labels():
    """labels.json -> (in-focus group indices, set of excluded stack numbers, the whole dict)"""
    lb = json.load(open(LABELS))
    return tuple(lb['in_focus_frames']), {e['stack'] for e in lb['excluded']}, lb


def ref_x0(s):
    """primary label of one stack -> (G frames, x0, peak frames): the frame(s) where the Burst Octaves reading is maximal (ties: all tied
    frames, x0 = their mean). G is None when any peak frame is beyond REF_MAX (the stack is flagged) or the reading is unreadable"""
    idx = np.array([f['i'] for f in s['frames']])
    v = np.array([f['sig'][REF_KEY] for f in s['frames']], float)
    ok = ~np.isnan(v)
    if ok.sum() < 5:
        return None, math.nan, []
    tie = ok & np.isclose(v, np.nanmax(v), rtol=0, atol=1e-9)
    fr = [int(i) for i in idx[tie]]
    return (fr if max(fr) <= REF_MAX else None), float(np.mean(fr)), fr


def per_stack_x0(s, key, grp):
    """per-stack facts of one reading under the group label -> dict(n, tie_in, tie_near, rho, V, raw_V, sep{k}, rng, n_frames, pos, neg).
    NaN / None when a quantity is not readable"""
    idx = np.array([f['i'] for f in s['frames']])
    v = np.array([f['sig'][key] for f in s['frames']], float)
    rw = np.array([f['raw'][key] for f in s['frames']], float)
    ok = ~np.isnan(v)
    g = np.isin(idx, grp)
    out = dict(n=int(ok.sum()), tie_in=None, tie_dist=math.nan, rho=math.nan, V=math.nan, raw_V=math.nan, sep={}, rng=math.nan,
               n_frames=len(idx), pos=[], neg=[])  # fmt: skip
    if ok.sum() >= 5:
        tie = ok & np.isclose(v, np.nanmax(v), rtol=0, atol=1e-9)
        out['tie_in'] = bool(tie[g].any())
        out['tie_dist'] = float(min(abs(i - j) for i in idx[tie] for j in grp))  # frames from the group (0 inside)
    m = ok & (idx >= max(grp))
    if m.sum() >= 4:
        out['rho'] = F.spearman(v[m], -idx[m])
    if (ok & g).any():
        out['V'] = float(np.mean(v[ok & g]))
        out['raw_V'] = float(np.mean(rw[ok & g]))
        out['pos'] = [float(x) for x in v[ok & g]]
        for k in KS:
            j = np.where(idx == max(grp) + k)[0]
            if len(j) and ok[j[0]]:
                out['sep'][k] = out['V'] - float(v[j[0]])
    out['neg'] = [float(x) for x in v[ok & (idx >= AUC_FAR)]]
    if ok.sum() >= 5:
        lo, hi = np.nanmin(v), np.nanmax(v)
        after = ok & (idx > max(grp))
        hit = after & (v <= lo + FLOOR_FRAC * (hi - lo))
        out['rng'] = float(idx[hit][0]) if hit.any() else math.nan
        out['rng_len'] = float(idx.max())
    return out


def stat_x0(ps):
    """point statistics of a list of per_stack_x0 dicts -> dict"""
    pk = [p for p in ps if p['tie_in'] is not None]
    rho = np.array([p['rho'] for p in ps if p['rho'] == p['rho']])
    V = np.array([p['V'] for p in ps if p['V'] == p['V']])
    sd = float(np.std(V, ddof=1)) if len(V) > 2 else math.nan
    out = dict(n=len(pk), peak_in=float(np.mean([p['tie_in'] for p in pk])) if pk else math.nan,
               within1=float(np.mean([p['tie_dist'] <= 1 for p in pk])) if pk else math.nan,
               rho_med=float(np.median(rho)) if len(rho) else math.nan, rho_gt08=float(np.mean(rho > 0.8)) if len(rho) else math.nan,
               V_med=float(np.median(V)) if len(V) else math.nan, V_sd=sd)  # fmt: skip
    for k in KS:
        r = np.array([p['sep'][k] / sd for p in ps if k in p['sep']]) if sd == sd and sd > 0 else np.array([])
        out[f'sep{k}_med'] = float(np.median(r)) if len(r) else math.nan
        out[f'sep{k}_pos'] = float(np.mean(r > 0)) if len(r) else math.nan
    rr = [p for p in ps if 'rng_len' in p]  # stacks with a readable range
    reached = np.array([p['rng'] for p in rr if p['rng'] == p['rng']])
    cens = np.array([p['rng'] if p['rng'] == p['rng'] else p['rng_len'] + 1 for p in rr])
    out['rng_med'] = float(np.median(reached)) if len(reached) else math.nan
    out['rng_reach'] = len(reached) / len(rr) if rr else math.nan
    out['rng_cens_med'] = float(np.median(cens)) if len(cens) else math.nan
    out['auc'] = F.auc([x for p in ps for x in p['pos']], [x for p in ps for x in p['neg']])
    return out


def boot_x0(ps, rng):
    """bootstrap 95 % CIs (stack resampling) of stat_x0 -> {stat: (lo, hi)}"""
    n = len(ps)
    rows = [stat_x0([ps[i] for i in rng.integers(0, n, n)]) for _ in range(DRAWS)]
    out = {}
    for k in rows[0]:
        a = np.array([r[k] for r in rows], float)
        out[k] = tuple(np.nanpercentile(a, [2.5, 97.5])) if np.isfinite(a).any() else (math.nan, math.nan)
    return out


def load_kept(sdir, srows, excl):
    """card stacks of one ROI (load_card) without the excluded stack numbers"""
    return [s for s in C.load_card(sdir, srows) if s['si'] not in excl]


def table_rows(stacks, gmap, seed):
    """per reading and band: dict(key, band, n, frames, st, ci) over the kept stacks"""
    rng = np.random.default_rng(seed)
    rows = []
    for spec in READS:
        key = spec[0]
        pst = {s['si']: per_stack_x0(s, key, gmap[s['si']]) for s in stacks}
        for bn, lo, hi in BANDS:
            sub = [s for s in stacks if lo <= s['iso'] < hi]
            if len(sub) < MIN_N:
                continue
            ps = [pst[s['si']] for s in sub]
            rows.append(dict(key=key, spec=spec, band=bn, n_stacks=len(sub), frames=sum(p['n'] for p in ps), st=stat_x0(ps),
                             ci=boot_x0(ps, rng), ps=ps))  # fmt: skip
    return rows


def fc(r, k, d=2):
    return F.fci(r['st'], r['ci'], k, d)


def f2(v, d=2):
    return F.fmt(v, d)


def write_tables(out, ra, rc, stacks, lb, tag, title, label_text, skip=()):
    """x0_table_<tag>.csv (every statistic, both ROIs) and x0_table_<tag>.md (all stacks side by side, per band, range, AUC); the readings in
    skip (the label source) get no rows"""
    ra = [r for r in ra if r['key'] not in skip]
    rc = [r for r in rc if r['key'] not in skip]
    cols = ['peak_in', 'within1', 'rho_med', 'rho_gt08', 'V_med', 'V_sd', 'sep2_med', 'sep2_pos', 'sep4_med', 'sep4_pos', 'sep8_med', 'sep8_pos',
            'rng_med', 'rng_reach', 'rng_cens_med', 'auc']  # fmt: skip
    with open(os.path.join(out, f'x0_table_{tag}.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(
            ['roi', 'reading', 'code', 'unit', 'iso_band', 'n_stacks', 'n_frames_valid', 'n_peak_stacks']
            + [c + s for c in cols for s in ('', '_lo', '_hi')]
        )
        for roi, rows in (('af_zone', ra), ('centre480', rc)):
            for r in rows:
                w.writerow([roi, r['spec'][1], r['spec'][2], r['spec'][3], r['band'], r['n_stacks'], r['frames'], r['st']['n']]
                           + [f2(v, 4) for c in cols for v in (r['st'][c], r['ci'][c][0], r['ci'][c][1])])  # fmt: skip
    kept = [s for s in stacks]
    band_n = {bn: sum(1 for s in kept if lo <= s['iso'] < hi) for bn, lo, hi in BANDS}
    sc = {}
    for s in kept:
        sc[s['scene']] = sc.get(s['scene'], 0) + 1
    L = [
        f'# {title}',
        '',
        f'Label: {label_text} Excluded: {len(lb["excluded"])} stacks with ISO < 800 '
        f'({lb["excluded_reason"]}); {len(kept)} stacks in this table, {sum(len(s["frames"]) for s in kept)} frames (ISO values {sorted({s["iso"] for s in kept})}). '
        f'Stacks per ISO band: {", ".join(f"{k} {v}" for k, v in band_n.items())}; per scene (agent-inferred): {", ".join(f"{k} {v}" for k, v in sorted(sc.items(), key=lambda kv: int(kv[0][1:])))}. '
        f'Score version {", ".join(sorted({s["ver"] for s in kept}))} (AF zone) / ... |c480 (centre 480). Bootstrap unit: the stack, {DRAWS} draws, 95 % CI. '
        f'Bands with fewer than {MIN_N} stacks are not shown (the "<1600" band is ISO 800 only, 3 stacks: its CIs are wide). Green Detail and Burst Octaves are read on the 480 px square at the box centre in both ROIs.',
        '',
        'Definitions: G = the label frames of the stack; peak in G = the maximum of the reading (any tied frame) is in G; within 1 = within 1 frame of G. rho = Spearman of the reading vs minus the frame index over the frames from max(G) on. '
        'Spread = cross-stack SD of V (mean over G, analysis unit). Separation k = (V - value at frame max(G)+k) / spread. Range = first frame after max(G) within 10 % of the stack min-max range above its minimum (median over stacks that reach it; reach share in brackets). '
        'AUC = P(G value > frame >= 6 value), pooled over stacks, fixed threshold.',
        '',
    ]
    if skip:
        L += [f'Reference (label source, no statistics): {", ".join(q[1] for q in READS if q[0] in skip)}.', '']
    for sub_title, sel in (('All stacks of the table', 'all'),):
        L += [f'## {sub_title}: AF zone | centre 480', '',
              '| reading | n stacks | peak in G AF [CI] | peak in G c480 [CI] | within 1 AF [CI] | within 1 c480 [CI] | rho median AF [CI] | rho median c480 [CI] | rho > 0.8 AF [CI] | rho > 0.8 c480 [CI] |',
              '|---|---|---|---|---|---|---|---|---|---|']  # fmt: skip
        for a, c in zip([r for r in ra if r['band'] == sel], [r for r in rc if r['band'] == sel]):
            L.append(
                f'| {a["spec"][1]} | {a["n_stacks"]} | {fc(a, "peak_in")} | {fc(c, "peak_in")} | {fc(a, "within1")} | {fc(c, "within1")} | {fc(a, "rho_med")} | {fc(c, "rho_med")} | {fc(a, "rho_gt08")} | {fc(c, "rho_gt08")} |'
            )
        L += ['', '## Spread, separation, range, AUC (all stacks of the table): AF zone | centre 480', '',
              '| reading | spread SD au AF [CI] | spread c480 [CI] | sep k=2 AF | sep k=2 c480 | sep k=4 AF | sep k=4 c480 | sep k=8 AF | sep k=8 c480 | range AF median (reach) | range c480 median (reach) | AUC AF [CI] | AUC c480 [CI] |',
              '|---|---|---|---|---|---|---|---|---|---|---|---|---|']  # fmt: skip
        for a, c in zip([r for r in ra if r['band'] == sel], [r for r in rc if r['band'] == sel]):
            sep = lambda r, k: f'{f2(r["st"][f"sep{k}_med"])} ({f2(100 * r["st"][f"sep{k}_pos"], 0)} %>0)'  # noqa: E731
            rg = lambda r: f'{f2(r["st"]["rng_med"], 1)} ({f2(100 * r["st"]["rng_reach"], 0)} %)'  # noqa: E731
            L.append(
                f'| {a["spec"][1]} | {fc(a, "V_sd", 3)} | {fc(c, "V_sd", 3)} | {sep(a, 2)} | {sep(c, 2)} | {sep(a, 4)} | {sep(c, 4)} | {sep(a, 8)} | {sep(c, 8)} | {rg(a)} | {rg(c)} | {fc(a, "auc", 3)} | {fc(c, "auc", 3)} |'
            )
    L += ['', '## Per ISO band (peak in G, within 1, rho median, rho > 0.8, spread, range median (reach), range with never = length + 1, AUC): AF zone / centre 480', '',
          '| reading | band | n | peak in G | within 1 | rho median | rho > 0.8 | spread | range | range, never counted | AUC |', '|---|---|---|---|---|---|---|---|---|---|---|']  # fmt: skip
    for a, c in zip(ra, rc):
        if a['band'] == 'all':
            continue
        cell = lambda k, d=2: f'{f2(a["st"][k], d)} / {f2(c["st"][k], d)}'  # noqa: E731
        L.append(
            f'| {a["spec"][1]} | {a["band"]} | {a["n_stacks"]} | {cell("peak_in")} | {cell("within1")} | {cell("rho_med")} | {cell("rho_gt08")} | {cell("V_sd", 3)} | '
            f'{f2(a["st"]["rng_med"], 1)} ({f2(100 * a["st"]["rng_reach"], 0)} %) / {f2(c["st"]["rng_med"], 1)} ({f2(100 * c["st"]["rng_reach"], 0)} %) | {cell("rng_cens_med", 1)} | {cell("auc", 3)} |'
        )
    L += ['', f'Per-band separation ratios and every CI: x0_table_{tag}.csv.', '']
    open(os.path.join(out, f'x0_table_{tag}.md'), 'w').write('\n'.join(L))


def write_scene(out, stacks, gmap):
    """x0_by_scene.md / csv: per reading and scene: stacks, V median and SD (cross-stack spread of the in-focus value, analysis unit) for
    both ROIs is in the ROI-specific files; here for one ROI (the stacks given)"""
    scs = sorted({s['scene'] for s in stacks}, key=lambda v: int(v[1:]))
    rows = []
    for spec in READS:
        key = spec[0]
        med = []
        for sc in scs:
            ss = [s for s in stacks if s['scene'] == sc]
            V = [p['V'] for p in (per_stack_x0(s, key, gmap[s['si']]) for s in ss) if p['V'] == p['V']]
            rows.append(
                [
                    spec[1],
                    sc,
                    len(ss),
                    f2(float(np.median(V)), 3) if V else '',
                    f2(float(np.std(V, ddof=1)), 3) if len(V) > 2 else '',
                ]
            )
            if V:
                med.append(float(np.median(V)))
        rows.append(
            [
                spec[1],
                'between scene medians',
                len(med),
                f2(float(np.median(med)), 3) if med else '',
                f2(float(np.std(med, ddof=1)), 3) if len(med) > 2 else '',
            ]
        )
    return rows


def card_dict(s, key, grp):
    """a per_stack-style dict (falloff.stat_set input) under the group label: peak error = frames from the group, rho from frame 2 on, the
    focus value = mean of frames 1-2"""
    p = per_stack_x0(s, key, grp)
    return dict(peak_steps=p['tie_dist'], peak_px=math.nan, ties=1, rho=[p['rho']] if p['rho'] == p['rho'] else [],
                f=(p['V'], p['raw_V'], '') if p['V'] == p['V'] else None, v4=None, v8=None, n=p['n'])  # fmt: skip


def write_combined(out, card_af, card_c, old, gmap, lb, tag, title, label_text, skip=()):
    """combined_x0.csv / .md: the old clean u_geo stacks (geometric labels) and the kept card stacks under the group label, for the AF-zone
    and centre-480 ROI, and old + card; metrics of falloff.stat_set (peak error in steps / frames from x0 or from the group, within 1,
    rho, spread of the focus value)"""
    rng = np.random.default_rng(0)
    fmt = F.fmt
    groups = (('old u_geo (H + C)', old, 'old'), ('card x0, AF zone', card_af, 'card'), ('card x0, centre 480', card_c, 'card'),
              ('old + card AF zone', old + card_af, 'mix'), ('old + card centre 480', old + card_c, 'mix'))  # fmt: skip
    rows = []
    for spec in READS:
        key = spec[0]
        for gname, ss, kind in groups:
            if key in skip and kind != 'old':
                continue
            ps_all = []
            for s in ss:
                ps_all.append((s, F.per_stack(s, key) if s['set'] != 'card' else card_dict(s, key, gmap[s['si']])))
            for bn, lo, hi in BANDS:
                sub = [p for s, p in ps_all if lo <= s['iso'] < hi]
                if len(sub) < MIN_N:
                    continue
                st, ci = F.stat_set(sub), F.boot(sub, rng)
                rows.append([spec[1], gname, bn, len(sub), fmt(st['peak_med']), fmt(ci['peak_med'][0]), fmt(ci['peak_med'][1]), fmt(st['within1'], 3), fmt(ci['within1'][0], 3),
                             fmt(ci['within1'][1], 3), fmt(st['rho_med']), fmt(ci['rho_med'][0]), fmt(ci['rho_med'][1]), fmt(st['rho_gt08'], 3), fmt(st['f_med'], 3),
                             fmt(st['f_sd'], 3), fmt(ci['f_sd'][0], 3), fmt(ci['f_sd'][1], 3)])  # fmt: skip
    hdr = ['reading', 'set', 'iso_band', 'stacks', 'peak_err_median', 'lo', 'hi', 'within_1', 'lo', 'hi', 'rho_median', 'lo', 'hi', 'rho_gt_0.8', 'focus_value_median_au',
           'focus_sd_au', 'lo', 'hi']  # fmt: skip
    with open(os.path.join(out, f'combined_x0_{tag}.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(hdr)
        w.writerows(rows)
    L = [f'# {title}', '',
         f'Old: {len(old)} stacks, geometric labels (ugeo.json, anchored to owner picks), peak error in steps from x0, rho per side vs minus the equal-disc D, focus reading = frame nearest x0, ROI = 480 px judged crop. '
         f'Card: {len(card_af)} stacks (ISO >= 800), labels = {label_text} peak error = frames from G (0 = peak inside), within 1 = within 1 frame of G, rho over the frames from max(G) on vs minus index, focus reading = mean over G; '
         'ROI AF zone or centre 480 (separate rows). The label types differ (geometric steps vs frame index): peak columns are comparable in size only. Bootstrap unit: the stack, 400 draws. '
         f'Bands with fewer than {MIN_N} stacks omitted.', '',
         '| reading | set | band | stacks | peak error median [CI] | within 1 [CI] | rho median [CI] | rho > 0.8 | focus value median | focus SD [CI] |', '|---|---|---|---|---|---|---|---|---|---|']  # fmt: skip
    for r in rows:
        if r[2] == 'all':
            L.append(
                f'| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} [{r[5]}, {r[6]}] | {r[7]} [{r[8]}, {r[9]}] | {r[10]} [{r[11]}, {r[12]}] | {r[13]} | {r[14]} | {r[15]} [{r[16]}, {r[17]}] |'
            )
    L += ['', f'Per ISO band: combined_x0_{tag}.csv.', '']
    open(os.path.join(out, f'combined_x0_{tag}.md'), 'w').write('\n'.join(L))


def write_explorer_data(out, ed_src, af, c4, stacks_all, lb, grp, refs):
    """explorer/data.js for the x0 explorer: algorithms, groups, per stack both ROIs' raw values and 0..1 normalised signed readings, the
    kept stacks first and the excluded ones in an 'excluded' group at the bottom (thumbnails and frames from the existing explorer folder)"""
    meta = json.load(open(os.path.join(ed_src, 'stacks_meta.json')))
    import shutil

    shutil.copyfile(os.path.join(HERE, 'explorer_x0.html'), os.path.join(out, 'explorer', 'index.html'))
    link = os.path.join(
        out, 'explorer', 'img'
    )  # the frames and thumbnails of the existing explorer (same AF-zone crops)
    if not os.path.lexists(link):
        os.symlink(os.path.join(os.path.abspath(ed_src), 'img'), link)
    ex = {e['stack']: e for e in lb['excluded']}
    c4m = {s['si']: s for s in c4}
    data = dict(algos=[dict(key=s[0], name=s[1], code=s[2], unit=s[3], sign=s[4], au=s[5] or 'native') for s in READS], group=list(grp), x0=lb['x0'],
                stacks=[])  # fmt: skip
    for s in af:
        m = meta.get(str(s['si']), {})
        fr = [dict(name=f['name'], i=f['i'], fd=f['fd'], raw={k: (None if v != v else v) for k, v in f['raw'].items()},
                   img=f'img/{s["si"]:03d}/{f["name"].replace(".CR3", "")}.jpg') for f in s['frames']]  # fmt: skip
        d = dict(label=f'stack {s["si"]}  {s["scene"]}  ISO {s["iso"]}  f/{s["fnum"]}', scene=s['scene'], iso=s['iso'], fnum=s['fnum'], si=s['si'], frames=fr,
                 norm={sp[0]: F.norm_of(s, sp[0]) for sp in READS}, thumb=f'img/{s["si"]:03d}/thumb.jpg', meta=m, box=s['box'],
                 excluded=s['si'] in ex, reason=lb['excluded_reason'] if s['si'] in ex else '',
                 x0frames=refs[s['si']][0], x0=refs[s['si']][1], peakframes=refs[s['si']][2])  # fmt: skip
        if s['si'] in c4m:  # centre-480 readings (same frames)
            c = c4m[s['si']]
            d['norm_c480'] = {sp[0]: F.norm_of(c, sp[0]) for sp in READS}
            for f, g in zip(fr, c['frames']):
                f['raw_c480'] = {k: (None if v != v else v) for k, v in g['raw'].items()}
            d['box_c480'] = c['box']
        stacks_all.append(d)
    stacks_all.sort(key=lambda d: (d['excluded'], d['si']))
    data['stacks'] = stacks_all
    with open(os.path.join(out, 'explorer', 'data.js'), 'w') as f:
        f.write('const DATA = ' + json.dumps(data) + ';\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--af', required=True, help='scores/ of score_card.py, AF zone ROI')
    ap.add_argument('--c480', required=True, help='scores/ of score_card.py --roi c480')
    ap.add_argument('--stacks', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--old', default='')
    ap.add_argument('--geo', default='')
    ap.add_argument('--excluded', default=F.EXCLUDED_DEFAULT)
    ap.add_argument(
        '--explorer-src',
        default='',
        help='existing explorer folder (img/, stacks_meta.json) to take thumbnails and frames from',
    )
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    grp, excl, lb = load_labels()
    srows = [r for r in csv.DictReader(open(a.stacks)) if int(r['stack']) != 4]
    af_all = C.load_card(a.af, srows)
    af = [s for s in af_all if s['si'] not in excl]
    c4 = load_kept(a.c480, srows, excl)
    assert {s['si'] for s in af} == {s['si'] for s in c4}, 'the two ROIs cover different stacks'
    print(
        f'{len(af)} kept stacks, excluded {len(af_all) - len(af)} scored, versions {sorted({s["ver"] for s in af})} / {sorted({s["ver"] for s in c4})}'
    )
    # primary label: the Burst Octaves peak frame per stack (identical in both ROIs: the reading is read on the centre square)
    refs = {s['si']: ref_x0(s) for s in af_all}
    keep = [s for s in af if refs[s['si']][0] is not None]
    keep_c = [s for s in c4 if refs[s['si']][0] is not None]
    flagged = [s for s in af if refs[s['si']][0] is None]
    gref = {si: r[0] for si, r in refs.items() if r[0] is not None}
    gfix = {s['si']: list(grp) for s in af_all}
    print(
        f'primary label: {len(keep)} stacks, flagged {len(flagged)}: {[(s["si"], refs[s["si"]][2]) for s in flagged]}'
    )
    hist = {}
    for s in keep:
        x = refs[s['si']][1]
        hist[x] = hist.get(x, 0) + 1
    print('x0 histogram', dict(sorted(hist.items())))
    lb['x0_bl_rel'] = dict(
        source='per stack: peak frame(s) of Burst Octaves (bl_rel), the reading the owner endorsed as the reference on 2026-10-25: "I agree with Band Octaves in all if not most of these stacks so you can use that as a frame of reference. I see that some of the sharpest frames land on frames 0 to 3."',
        rule='G = the frame(s) where bl_rel is maximal (ties: all tied frames, x0 = their mean); a peak beyond frame 3 flags the stack, which stays out of the primary tables. Kept stacks only (ISO >= 800).',
        stacks={str(s['si']): dict(x0=refs[s['si']][1], frames=refs[s['si']][2], iso=s['iso']) for s in keep},
        flagged={str(s['si']): dict(peak_frames=refs[s['si']][2], iso=s['iso']) for s in flagged},
    )
    with open(LABELS, 'w') as f:
        json.dump(lb, f, indent=2)
        f.write('\n')
    tref = 'Per-algorithm falloff on the 2026-10-25 card, primary label = Burst Octaves peak frame per stack'
    tfix = 'Per-algorithm falloff on the 2026-10-25 card, secondary label = frames 1-2 (owner fixed label)'
    flag_txt = ', '.join(f'stack {s["si"]} (peak {refs[s["si"]][2]})' for s in flagged) or 'none'
    lref = (
        'per stack, x0 = the peak frame(s) of Burst Octaves (labels.json x0_bl_rel; owner-endorsed reference, 2026-10-25). '
        f'{len(flagged)} stacks flagged (peak beyond frame 3) and left out: {flag_txt}. '
    )
    lfix = 'G = frames 1 and 2 on every stack (owner label 2026-10-25, x0 = 1.5, frame 0 near focus). '
    for tag, ttl, lt, ss_a, ss_c, gm, skip in (
        ('ref', tref, lref, keep, keep_c, gref, (REF_KEY,)),
        ('g12', tfix, lfix, af, c4, gfix, ()),
    ):
        write_tables(a.out, table_rows(ss_a, gm, 1), table_rows(ss_c, gm, 1), ss_a, lb, tag, ttl, lt, skip)
        for roi, ss in (('af', ss_a), ('c480', ss_c)):
            rows = write_scene(a.out, ss, gm)
            with open(os.path.join(a.out, f'x0_by_scene_{tag}_{roi}.csv'), 'w', newline='') as f:
                w = csv.writer(f)
                w.writerow(['reading', 'scene', 'stacks', 'V_median_au', 'V_sd_au'])
                w.writerows(rows)
    # the two readings fixed to the 480 px centre square must agree between ROIs
    for key in ('gd_z', 'bl_rel'):
        d = [
            abs(x['raw'][key] - y['raw'][key])
            for s, t in zip(af, c4)
            for x, y in zip(s['frames'], t['frames'])
            if x['raw'][key] == x['raw'][key] and y['raw'][key] == y['raw'][key]
        ]
        print(f'{key}: max |AF - c480| over frames = {max(d) if d else math.nan:.3g}')
    if a.old:
        geo = json.load(open(a.geo))
        old = F.load(a.old, geo)
        exc = {e['group'] for e in json.load(open(a.excluded))['stacks']}
        old = [s for s in old if s['gk'] not in exc]
        write_combined(
            a.out,
            keep,
            keep_c,
            old,
            gref,
            lb,
            'ref',
            'Combined: old clean u_geo stacks and the card stacks, primary label (Burst Octaves peak)',
            lref,
            (REF_KEY,),
        )
        write_combined(
            a.out,
            af,
            c4,
            old,
            gfix,
            lb,
            'g12',
            'Combined: old clean u_geo stacks and the card stacks, secondary label (frames 1-2)',
            lfix,
        )
        print(f'combined: {len(old)} old + {len(keep)} card (primary) / {len(af)} (secondary)')
    if a.explorer_src:
        os.makedirs(os.path.join(a.out, 'explorer'), exist_ok=True)
        write_explorer_data(a.out, a.explorer_src, af_all, c4, [], lb, grp, refs)
    print('done')


if __name__ == '__main__':
    main()
