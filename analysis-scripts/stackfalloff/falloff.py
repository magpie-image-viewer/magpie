#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow): per-algorithm falloff over the u_geo focus stacks, stage 2 = statistics, tables,
plots and the explorer data. Reads the per-stack scores of score_stacks.py (recomputed from the RAWs at the commit it ran from) and the
stack meta of render_frames.py; no model output enters (no Fusion Score, u_hat, S, A5, p_blur3, mg_rank): only each algorithm's own
reading in its own unit.

Geometry: D_def = A_side * |i - x0| px (equal-disc diameter; ugeo.json, geometric labels anchored to the owner's pair picks). Every
reading is given a sign so that up = sharper (an orientation fixed from the algorithm's definition in docs/viewer/ALGORITHMS.md,
not from these data) and, for the spread and ratio columns, an analysis unit: log2 of the value for positive px / cycle readings,
log10 z x log2(10) = octaves for the Detail SNR, else the native unit.

Per reading and ISO band (all, <1600, 1600-5000, >=6400), stack-level bootstrap 95 % CI (400 draws, seed 0):
  peak    |frame of the best value - x0| in steps and in px (ties: mean over the tied frames), share within 1 step;
  falloff Spearman of the signed reading with -D_def per stack and side (frames on one side of x0, at least 4), median, share > 0.8;
  focus   reading at the frame nearest x0 (D <= 1 px), at D = 4 px (|D - 4| <= 1) and at D = 8 px (|D - 8| <= 2): value, SD across stacks;
  ratio   per stack (focus - 4 px reading, signed analysis unit) / cross-stack SD at focus; median, share above 0, and the AUC of
          the fixed-threshold test focus values against 4 px values pooled across stacks (an extra column).
Scenes are the agent-inferred scenes of the stacks (H by crop centre, C by file-number chains), not owner labels.

Clean set (owner, 2026-10-25): excluded_stacks.json lists the stacks with a double focus peak; they are dropped from every table, CSV and
plot (the scores are reused, not recomputed) and listed at the bottom of the explorer selector. double_peak_flags.md screens the kept stacks
(flag only): readings with two local maxima at least 2 frames apart and a dip of at least 0.2 between them on the 0..1 stack scale.

usage: $MAGPIE_PY analysis-scripts/stackfalloff/falloff.py --geo ugeo.json --dir DIR [--out OUT] [--excluded FILE] [--stacks N]
(DIR holds scores/ and explorer/; OUT, default DIR, receives the tables, plots/ and explorer/ with data.js, index.html and img -> DIR/explorer/img)"""

import argparse
import csv
import glob
import json
import math
import os
import shutil

import numpy as np

BANDS = (
    ('all', 0, 10**9),
    ('<1600', 0, 1600),
    ('1600-5000', 1600, 6400),
    ('>=6400', 6400, 10**9),
)  # name, lo, hi (ISO, hi exclusive)
DRAWS = 400  # bootstrap draws (unit: the stack)
DP_MIN_GAP = 2  # double-peak screen: minimum frame-index distance between the two maxima
DP_MIN_DIP = 0.2  # double-peak screen: minimum dip between them, on the 0..1 normalised scale
DP_MIN_READS = 3  # double-peak screen: a stack is listed when at least this many readings show it
EXCLUDED_DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'excluded_stacks.json')
L2_10 = math.log2(10)

# key, name (ALGORITHMS.md), code name, unit, sign (+1: larger is sharper), analysis unit ('log2', 'oct10', None), where it comes from
READS = (
    ('fa_p', 'Detail Contrast', 'fa_p', 'p, 0 to 1', 1, None, 'pair'),
    ('fa_tile75', 'Box Edges (tile 75)', 'fa_tile75', 'steepness of the sharpest tiles, 1/px', 1, 'log2', 'pair'),
    ('es_n50', 'Edge Steepness', 'es_n50', 'gradient over range at the median tile, 1/px', 1, 'log2', 'pair'),
    ('ew_s', 'RAW Edge Width', 'ew_s', 'edge sigma, sensor px', -1, 'log2', 'feats'),
    ('x_E', 'RAW Edge Width (posterior)', 'x_E', 'minus posterior log2 s, octaves', 1, None, 'pair'),
    ('raw_cut', 'Spectral Cutoff', 'raw_cut', 'cycles per sensor px', 1, 'log2', 'feats'),
    ('tdf', 'Detail SNR fine', 'tdf', 'log10 detection z, fine band', 1, 'oct10', 'pair'),
    ('tdm', 'Detail SNR mid', 'tdm', 'log10 detection z, mid band', 1, 'oct10', 'pair'),
    ('bandratio', 'Band Ratio', 'tdm - tdf', 'log10 mid/fine shared power', -1, 'oct10', 'derived'),
    ('lum_z2_log10', 'RAW Detail', 'lum_z2_log10', 'log10 detail power', 1, 'oct10', 'feats'),
    ('gd_z', 'Green Detail', 'gd_z', 'noise-subtracted power ratio, dimensionless', 1, None, 'pair'),
    ('bl_rel', 'Burst Octaves (burst-relative)', 'bl_rel', 'relative blur reading, burst pooled', 1, None, 'pair'),
    ('tg_l', 'Empty Target L', 'tg_l', 'modulation, lower 3-sd bound', 1, 'log2', 'pair'),
    ('tg_u', 'Empty Target U', 'tg_u', 'modulation, upper 3-sd bound', 1, 'log2', 'pair'),
)
SKIPPED = (
    (
        'Fusion Score, Sharpness Score, u_hat, A5, mg_rank, p_blur3',
        'models (owner scope change 2026-10-25): no combined output',
    ),
    (
        'Absolute Focus, Texture Fallback, Outline Blur, Subject Veto',
        'JPEG / subject models, not per-crop RAW readings of the pair crop',
    ),
    (
        'Focus Map, Defocus Map, Alias Map, Band Detail, Texture Map',
        'display layers over a whole frame, no per-crop number',
    ),
    ('Blur Meter, Pan Diff, trackers', 'off by default or motion, not a focus-falloff reading'),
    ('RAW noise rb_sn, Exposure Noise sn_ref', 'noise controls, flat inside a stack by design'),
    ('lum_r2post (RAW Detail second column)', 'retired reading, no documented orientation'),
    ('ew_se, ew_state, ew_core', 'uncertainty / state of RAW Edge Width, not a sharpness level'),
)


def num(v):
    """float, NaN for missing or non-finite"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


def reading(rec, spec):
    """the raw value of reading spec of one frame record (NaN when missing)"""
    key, src = spec[0], spec[6]
    if src == 'pair':
        return num((rec['pair'] or {}).get(key))
    if src == 'feats':
        return num((rec['feats'] or {}).get(key))
    f = rec['pair'] or {}  # Band Ratio: only when the fine band is detected (z above 0.3, the log10 floor)
    tdf, tdm = num(f.get('tdf')), num(f.get('tdm'))
    return tdm - tdf if (tdf == tdf and tdm == tdm and tdf > math.log10(0.3) + 1e-6) else math.nan


def au(v, mode):
    """analysis unit of a raw value (log2 for px / cycle readings, octaves for log10, else native)"""
    if v != v:
        return math.nan
    if mode == 'log2':
        return math.log2(v) if v > 0 else math.nan
    if mode == 'oct10':
        return v * L2_10
    return v


def scene_of_stack(stacks):
    """agent-inferred scenes of the u_geo stacks (the level-study pilot's rule): H by crop centre (< 400 px), C by file-number chains"""
    sc = {}
    cent = []
    for k in sorted(k for k in stacks if k.startswith('H')):
        x, y, _s = (int(v) for v in k.split('|')[2].split(','))
        for i, (cx, cy) in enumerate(cent):
            if math.hypot(x - cx, y - cy) < 400:
                sc[k] = f'H{i}'
                break
        else:
            cent.append((x, y))
            sc[k] = f'H{len(cent) - 1}'
    c = sorted(
        (k for k in stacks if k.startswith('C')),
        key=lambda k: (k.split('|')[1].split('/')[0], int(k.split('R52_')[1][:4])),
    )
    n, last = -1, None
    for k in c:
        fol, number = k.split('|')[1].split('/')[0], int(k.split('R52_')[1][:4])
        if last is None or last[0] != fol or number - last[1] >= 60:
            n += 1
        sc[k] = f'C{n}'
        last = (fol, number)
    return sc


def ranks(a):
    """average ranks (ties share the mean rank) of a 1-D array"""
    o = np.argsort(a, kind='stable')
    r = np.empty(len(a))
    r[o] = np.arange(len(a))
    for v in np.unique(a):
        m = a == v
        if m.sum() > 1:
            r[m] = r[m].mean()
    return r


def spearman(x, y):
    """Spearman rho with average ranks, NaN when either side is constant"""
    rx, ry = ranks(np.asarray(x, float)), ranks(np.asarray(y, float))
    if rx.std() == 0 or ry.std() == 0:
        return math.nan
    return float(np.corrcoef(rx, ry)[0, 1])


def load(d, geo):
    """the stacks: list of dict(gk, si, set, scene, iso, fnum, x0, frames: [dict(name, i, D, raw: {key: value}, sig: {key: signed au})])"""
    meta = {}
    mp = os.path.join(d, 'explorer', 'stacks_meta.json')
    if os.path.isfile(mp):
        meta = json.load(open(mp))
    stacks = []
    for fp in sorted(glob.glob(os.path.join(d, 'scores', '*.json'))):
        sc = json.load(open(fp))
        gk = sc['group']
        g = geo[gk]
        fr = []
        for r in sc['frames']:
            if r['i'] is None:
                continue
            A = g['A_L'] if r['i'] < g['x0'] else g['A_R']
            D = A * abs(r['i'] - g['x0'])
            raw = {s[0]: reading(r, s) for s in READS}
            sig = {s[0]: s[4] * au(raw[s[0]], s[5]) for s in READS}
            fr.append(dict(name=r['name'], i=r['i'], D=D, side=-1 if r['i'] < g['x0'] else 1, raw=raw, sig=sig))
        fr.sort(key=lambda f: f['i'])
        m = meta.get(gk, {})
        stacks.append(dict(gk=gk, si=int(os.path.basename(fp)[:3]), set=g['set'], iso=sc.get('iso') or m.get('iso'), fnum=m.get('fnum'),
                           x0=g['x0'], AL=g['A_L'], AR=g['A_R'], frames=fr, model=sc.get('model'), ver=sc.get('v')))  # fmt: skip
    sc = scene_of_stack([s['gk'] for s in stacks])
    for s in stacks:
        s['scene'] = sc[s['gk']]
    return stacks


def per_stack(s, key):
    """per-stack metrics of one reading -> dict(peak_steps, peak_px, ties, rho: [per side], f: (value, D), v4, v8) (NaN / [] when not readable)"""
    fr = [f for f in s['frames'] if f['sig'][key] == f['sig'][key]]
    out = dict(peak_steps=math.nan, peak_px=math.nan, ties=math.nan, rho=[], f=None, v4=None, v8=None, n=len(fr))
    if len(fr) >= 5:
        v = np.array([f['sig'][key] for f in fr])
        tie = np.isclose(v, v.max(), rtol=0, atol=1e-9)
        out['peak_steps'] = float(np.mean([abs(f['i'] - s['x0']) for f, t in zip(fr, tie) if t]))
        out['peak_px'] = float(np.mean([f['D'] for f, t in zip(fr, tie) if t]))
        out['ties'] = int(tie.sum())
    for side in (-1, 1):
        q = [f for f in fr if f['side'] == side]
        if len(q) >= 4:
            out['rho'].append(spearman([f['sig'][key] for f in q], [-f['D'] for f in q]))
    if fr:
        f0 = min(fr, key=lambda f: f['D'])
        if f0['D'] <= 1.0:
            out['f'] = (f0['sig'][key], f0['raw'][key], f0['name'])
        for tag, c, tol in (('v4', 4.0, 1.0), ('v8', 8.0, 2.0)):
            f1 = min(fr, key=lambda f: abs(f['D'] - c))
            if abs(f1['D'] - c) <= tol:
                out[tag] = (f1['sig'][key], f1['raw'][key], f1['name'])
    return out


def auc(pos, neg):
    """P(pos value > neg value), ties half; NaN when either set is empty"""
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    if not len(pos) or not len(neg):
        return math.nan
    return float((pos[:, None] > neg[None, :]).mean() + 0.5 * (pos[:, None] == neg[None, :]).mean())


def stat_set(ps):
    """the point statistics of a list of per-stack dicts -> dict"""
    pk = np.array([p['peak_steps'] for p in ps])
    pxs = np.array([p['peak_px'] for p in ps])
    ok = ~np.isnan(pk)
    rho = np.array([r for p in ps for r in p['rho'] if r == r])
    fv = np.array([p['f'][0] for p in ps if p['f']])
    v4 = np.array([p['v4'][0] for p in ps if p['v4']])
    both = [(p['f'][0], p['v4'][0]) for p in ps if p['f'] and p['v4']]
    sd = float(np.std(fv, ddof=1)) if len(fv) > 2 else math.nan
    ratio = np.array([(a - b) / sd for a, b in both]) if sd == sd and sd > 0 else np.array([])
    return dict(
        n=int(ok.sum()),
        peak_med=float(np.median(pk[ok])) if ok.any() else math.nan,
        peak_px_med=float(np.median(pxs[ok])) if ok.any() else math.nan,
        within1=float(np.mean(pk[ok] <= 1.0)) if ok.any() else math.nan,
        tie_share=float(np.mean([p['ties'] > 1 for p in ps if p['ties'] == p['ties']])) if ok.any() else math.nan,
        rho_med=float(np.median(rho)) if len(rho) else math.nan,
        rho_gt08=float(np.mean(rho > 0.8)) if len(rho) else math.nan,
        n_sides=len(rho),
        f_med=float(np.median(fv)) if len(fv) else math.nan,
        f_sd=sd,
        n_focus=len(fv),
        v4_med=float(np.median(v4)) if len(v4) else math.nan,
        v4_sd=float(np.std(v4, ddof=1)) if len(v4) > 2 else math.nan,
        n_v4=len(v4),
        v8_sd=float(np.std([p['v8'][0] for p in ps if p['v8']], ddof=1))
        if sum(1 for p in ps if p['v8']) > 2
        else math.nan,
        n_v8=sum(1 for p in ps if p['v8']),
        ratio_med=float(np.median(ratio)) if len(ratio) else math.nan,
        ratio_pos=float(np.mean(ratio > 0)) if len(ratio) else math.nan,
        n_ratio=len(ratio),
        thr_auc=auc(fv, v4),
    )


def boot(ps, rng):
    """bootstrap 95 % CIs (stack resampling) of the statistics of stat_set -> {stat: (lo, hi)}"""
    n = len(ps)
    rows = []
    for _ in range(DRAWS):
        ix = rng.integers(0, n, n)
        rows.append(stat_set([ps[i] for i in ix]))
    out = {}
    for k in rows[0]:
        a = np.array([r[k] for r in rows], float)
        out[k] = tuple(np.nanpercentile(a, [2.5, 97.5])) if np.isfinite(a).any() else (math.nan, math.nan)
    return out


def fmt(v, d=2):
    return '' if v is None or v != v else f'{v:.{d}f}'


def fci(st, ci, k, d=2):
    return f'{fmt(st[k], d)} [{fmt(ci[k][0], d)}, {fmt(ci[k][1], d)}]'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--geo', required=True)
    ap.add_argument('--dir', required=True)
    ap.add_argument('--out', default=None, help='output folder (default: --dir)')
    ap.add_argument('--excluded', default=EXCLUDED_DEFAULT, help='excluded_stacks.json ("none": no exclusion)')
    ap.add_argument('--stacks', type=int, default=0, help='use only the first N stacks (a pilot)')
    a = ap.parse_args()
    src = a.dir
    a.dir = a.out or a.dir
    os.makedirs(a.dir, exist_ok=True)
    geo = json.load(open(a.geo))
    stacks = load(src, geo)
    excl = {}
    if a.excluded != 'none':
        excl = {e['group'] for e in json.load(open(a.excluded))['stacks']}
        miss = excl - {s['gk'] for s in stacks}
        if miss:
            raise SystemExit(f'excluded stacks not in the scores: {sorted(miss)}')
    dropped = [s for s in stacks if s['gk'] in excl]
    stacks = [s for s in stacks if s['gk'] not in excl]
    if a.stacks:
        stacks = stacks[: a.stacks]
    rng = np.random.default_rng(0)
    print(
        f'{len(stacks)} stacks, {sum(len(s["frames"]) for s in stacks)} crops, model {stacks[0]["model"]}, score version {stacks[0]["ver"]}'
    )
    rows, scene_rows = [], []
    for spec in READS:
        key = spec[0]
        allps = {s['gk']: per_stack(s, key) for s in stacks}
        for bn, lo, hi in BANDS:
            sub = [s for s in stacks if s['iso'] is not None and lo <= s['iso'] < hi]
            if len(sub) < 4:
                continue
            ps = [allps[s['gk']] for s in sub]
            st, ci = stat_set(ps), boot(ps, rng)
            ncrop = sum(len(s['frames']) for s in sub)
            nval = sum(1 for s in sub for f in s['frames'] if f['sig'][key] == f['sig'][key])
            fsc = {s['scene'] for s, p in zip(sub, ps) if p['f']}
            fiso = {s['iso'] for s, p in zip(sub, ps) if p['f']}
            rows.append(dict(key=key, name=spec[1], code=spec[2], unit=spec[3], sign=spec[4], au=spec[5] or 'native', band=bn, n_stacks=len(sub),
                             n_crops=ncrop, coverage=nval / ncrop, n_scenes=len(fsc), n_iso=len(fiso), st=st, ci=ci))  # fmt: skip
            if bn == 'all':
                for s, p in zip(sub, ps):
                    scene_rows.append((key, s['gk'], s['scene'], s['iso'], s['fnum'], p['peak_steps'], p['peak_px'], p['f'][1] if p['f'] else '',
                                       p['v4'][1] if p['v4'] else '', p['v8'][1] if p['v8'] else '', *(p['rho'] + [math.nan, math.nan])[:2]))  # fmt: skip
    cols = ['reading', 'code', 'unit', 'orientation', 'analysis_unit', 'iso_band', 'n_stacks', 'n_crops', 'coverage', 'peak_err_steps_median', 'peak_err_steps_lo', 'peak_err_steps_hi',
            'peak_err_px_median', 'peak_within_1step', 'peak_within_1step_lo', 'peak_within_1step_hi', 'peak_tie_share', 'rho_median', 'rho_lo', 'rho_hi', 'rho_gt_0.8',
            'rho_gt_0.8_lo', 'rho_gt_0.8_hi', 'n_sides', 'n_focus_stacks', 'n_scenes_focus', 'n_iso_focus', 'focus_value_median', 'focus_sd_au', 'focus_sd_lo', 'focus_sd_hi',
            'd4_value_median_au', 'd4_sd_au', 'd8_sd_au', 'n_d4', 'n_d8', 'ratio_median', 'ratio_lo', 'ratio_hi', 'ratio_share_pos', 'fixed_threshold_auc_focus_vs_4px']  # fmt: skip
    with open(os.path.join(a.dir, 'algo_table.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            st, ci = r['st'], r['ci']
            w.writerow([r['name'], r['code'], r['unit'], 'up=sharper' if r['sign'] > 0 else 'down=sharper (sign flipped)', r['au'], r['band'], r['n_stacks'], r['n_crops'],
                        fmt(r['coverage'], 3), fmt(st['peak_med']), fmt(ci['peak_med'][0]), fmt(ci['peak_med'][1]), fmt(st['peak_px_med']), fmt(st['within1'], 3),
                        fmt(ci['within1'][0], 3), fmt(ci['within1'][1], 3), fmt(st['tie_share'], 3), fmt(st['rho_med']), fmt(ci['rho_med'][0]), fmt(ci['rho_med'][1]),
                        fmt(st['rho_gt08'], 3), fmt(ci['rho_gt08'][0], 3), fmt(ci['rho_gt08'][1], 3), st['n_sides'], st['n_focus'], r['n_scenes'], r['n_iso'],
                        fmt(st['f_med'], 4), fmt(st['f_sd'], 4), fmt(ci['f_sd'][0], 4), fmt(ci['f_sd'][1], 4), fmt(st['v4_med'], 4), fmt(st['v4_sd'], 4), fmt(st['v8_sd'], 4),
                        st['n_v4'], st['n_v8'], fmt(st['ratio_med']), fmt(ci['ratio_med'][0]), fmt(ci['ratio_med'][1]), fmt(st['ratio_pos'], 3), fmt(st['thr_auc'], 3)])  # fmt: skip
    with open(os.path.join(a.dir, 'algo_by_stack.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(
            [
                'key',
                'stack',
                'scene',
                'iso',
                'fnum',
                'peak_err_steps',
                'peak_err_px',
                'raw_at_focus',
                'raw_at_4px',
                'raw_at_8px',
                'rho_side_lo',
                'rho_side_hi',
            ]
        )
        for r in scene_rows:
            w.writerow([fmt(x, 4) if isinstance(x, float) else x for x in r])
    write_md(a.dir, rows, stacks, len(dropped))
    flags = double_peak_screen(stacks)
    write_flags(a.dir, flags, stacks)
    write_explorer_data(a.dir, src, stacks, dropped, flags)
    plots(a.dir, stacks)
    print('done')


def line_for(key, rs, stacks):
    """facts-only strengths / peaks / fails line of one reading from its band rows (no verdict)"""
    by = {r['band']: r for r in rs}
    al = by['all']
    st = al['st']
    bands = [b for b in ('<1600', '1600-5000', '>=6400') if b in by and by[b]['st']['n'] >= 4]
    w1 = {b: by[b]['st']['within1'] for b in bands}
    cov = {b: by[b]['coverage'] for b in bands}
    ratio = {b: by[b]['st']['ratio_med'] for b in bands}
    # content: worst scenes by the per-stack peak error
    pe = {}
    for s in stacks:
        p = per_stack(s, key)
        if p['peak_steps'] == p['peak_steps']:
            pe.setdefault(s['scene'], []).append(p['peak_steps'])
    worst = sorted(pe, key=lambda k: -np.mean(pe[k]))[:3]
    best = sorted(pe, key=lambda k: np.mean(pe[k]))[:3]
    strengths = (
        f'peak within 1 step in {fmt(100 * st["within1"], 0)} % of stacks ('
        + ', '.join(f'{b} {fmt(100 * v, 0)} %' for b, v in w1.items())
        + f'); falloff rho median {fmt(st["rho_med"])}, {fmt(100 * st["rho_gt08"], 0)} % of stack sides above 0.8'
    )
    peaks = (
        f'median peak error {fmt(st["peak_med"])} steps ({fmt(st["peak_px_med"])} px)'
        + ('; best band ' + max(w1, key=lambda b: w1[b] if w1[b] == w1[b] else -1) if w1 else '')
        + f'; lowest peak error in scenes {", ".join(best)}'
    )
    fails = (
        f'worst band for the peak {min(w1, key=lambda b: w1[b] if w1[b] == w1[b] else 2) if w1 else "n/a"}; highest peak error in scenes {", ".join(worst)}; coverage '
        + ', '.join(f'{b} {fmt(100 * v, 0)} %' for b, v in cov.items())
        + f'; peak ties in {fmt(100 * st["tie_share"], 0)} % of stacks; focus-4px ratio '
        + ', '.join(f'{b} {fmt(v)}' for b, v in ratio.items())
        + f' (all {fmt(st["ratio_med"])}); fixed-threshold AUC focus vs 4 px {fmt(st["thr_auc"], 3)}'
    )
    return strengths, peaks, fails


def write_md(d, rows, stacks, n_dropped=0):
    """algo_table.md: the main table (all stacks) with CIs, the per-band rows and the facts lines"""
    n_sc = len({s['scene'] for s in stacks})
    n_iso = len({s['iso'] for s in stacks})
    L = [
        '# Per-algorithm falloff over the u_geo focus stacks (sets H + C)'
        + (f', clean set ({n_dropped} double-peak stacks excluded, owner 2026-10-25)' if n_dropped else ''),
        '',
        f'{len(stacks)} stacks, {sum(len(s["frames"]) for s in stacks)} judged crops, {n_sc} agent-inferred scenes, {n_iso} ISO values ({", ".join(str(v) for v in sorted({s["iso"] for s in stacks}))}); '
        f'recomputed from the RAWs at MODEL_V {stacks[0]["model"]}, score version {stacks[0]["ver"]}. Labels: geometric D_def (px, equal disc) from ugeo.json, anchored to the owner picks (human-anchored); scenes are agent-inferred.',
        'Bootstrap unit: the stack, 400 draws, 95 % CI. Orientation: every reading is signed so that up = sharper (from the algorithm definitions, not from these data); spread (SD) and ratio columns are in the analysis unit (octaves for log readings).',
        'The stacks are static scenes at one f-number with fixed exposure inside a stack: the focus-value spread across stacks (columns focus SD) is the only cross-scene test here.',
        '',
        '## All stacks',
        '',
        '| algorithm | unit | stacks / crops / coverage | peak error steps (median) [CI] | within 1 step [CI] | rho median [CI] | rho > 0.8 [CI] | focus value median (SD au [CI]); scenes / ISO | 4 px SD au | ratio focus-4px median [CI] | fixed-threshold AUC |',
        '|---|---|---|---|---|---|---|---|---|---|---|',
    ]
    for r in rows:
        if r['band'] != 'all':
            continue
        st, ci = r['st'], r['ci']
        L.append(f'| {r["name"]} (`{r["code"]}`) | {r["unit"]} | {r["n_stacks"]} / {r["n_crops"]} / {fmt(r["coverage"], 2)} | {fci(st, ci, "peak_med")} | {fci(st, ci, "within1", 2)} | {fci(st, ci, "rho_med")} | {fci(st, ci, "rho_gt08")} | '
                 f'{fmt(st["f_med"], 3)} ({fci(st, ci, "f_sd", 3)}); {r["n_scenes"]} / {r["n_iso"]} | {fmt(st["v4_sd"], 3)} | {fci(st, ci, "ratio_med")} | {fmt(st["thr_auc"], 3)} |')  # fmt: skip
    L += [
        '',
        '## Per ISO band',
        '',
        '| algorithm | band | stacks | coverage | peak error steps | within 1 step | rho median | rho > 0.8 | focus SD au | ratio median [CI] |',
        '|---|---|---|---|---|---|---|---|---|---|',
    ]
    for r in rows:
        if r['band'] == 'all':
            continue
        st, ci = r['st'], r['ci']
        L.append(f'| {r["name"]} | {r["band"]} | {r["n_stacks"]} | {fmt(r["coverage"], 2)} | {fci(st, ci, "peak_med")} | {fci(st, ci, "within1")} | {fci(st, ci, "rho_med")} | {fci(st, ci, "rho_gt08")} | {fci(st, ci, "f_sd", 3)} | {fci(st, ci, "ratio_med")} |')  # fmt: skip
    L += ['', '## Strengths, where it peaks, where it fails (facts from the numbers, no verdict)', '']
    for spec in READS:
        rs = [r for r in rows if r['key'] == spec[0]]
        if not rs:
            continue
        s1, s2, s3 = line_for(spec[0], rs, stacks)
        L += [f'- **{spec[1]}** (`{spec[2]}`, {spec[3]}). Strengths: {s1}. Where it peaks: {s2}. Where it fails: {s3}.']
    L += ['', '## Not run, and why', '', *[f'- {a}: {b}' for a, b in SKIPPED], '']
    open(os.path.join(d, 'algo_table.md'), 'w').write('\n'.join(L))


def double_peaks(v, idx):
    """the most prominent double peak of one normalised reading (list, None = missing) over the frame indices idx: (index of peak a, index
    of peak b, dip) of the pair of local maxima (a plateau counts once, an end frame counts when above its neighbour) at least DP_MIN_GAP
    index steps apart with the lowest value between them at least DP_MIN_DIP below the lower peak; the deepest-dip pair, else None"""
    q = [(x, k) for x, k in zip(v, idx) if x is not None]
    if len(q) < 5:
        return None
    y = [x for x, _ in q]
    n = len(y)
    pk = []  # first and last position of each plateau that is a local maximum
    a = 0
    while a < n:
        b = a
        while b + 1 < n and y[b + 1] == y[a]:
            b += 1
        if (a == 0 or y[a - 1] < y[a]) and (b == n - 1 or y[b + 1] < y[a]) and not (a == 0 and b == n - 1):
            pk.append((a, b))
        a = b + 1
    best = None
    for m in range(len(pk)):
        for k in range(m + 1, len(pk)):
            (a0, a1), (b0, _b1) = pk[m], pk[k]
            if q[b0][1] - q[a1][1] < DP_MIN_GAP:
                continue
            dip = min(y[a0], y[b0]) - min(y[a1 : b0 + 1])
            if dip >= DP_MIN_DIP and (best is None or dip > best[2]):
                best = (q[a0][1], q[b0][1], dip)
    return best


def norm_of(s, key):
    """the within-stack 0..1 normalised signed reading of one stack (list, None where missing)"""
    v = np.array([f['sig'][key] for f in s['frames']])
    ok = ~np.isnan(v)
    if not ok.any():
        return [None] * len(v)
    lo, hi = v[ok].min(), v[ok].max()
    return [None if not o else (0.5 if hi == lo else float((x - lo) / (hi - lo))) for x, o in zip(v, ok)]


def double_peak_screen(stacks):
    """gk -> {reading key: (index of peak a, index of peak b, dip)} of the readings with a double peak"""
    out = {}
    for s in stacks:
        idx = [f['i'] for f in s['frames']]
        out[s['gk']] = {sp[0]: r for sp in READS if (r := double_peaks(norm_of(s, sp[0]), idx))}
    return out


def stack_label(s):
    """the explorer's stack label"""
    return f'{s["scene"]}  ISO {s["iso"]}  f/{s["fnum"] if s["fnum"] is not None else "?"}  {s["set"]}'


def write_flags(d, flags, stacks):
    """double_peak_flags.md / .csv: kept stacks with at least DP_MIN_READS readings showing a double peak (a flag for the owner, no exclusion)"""
    name = {sp[0]: sp[1] for sp in READS}
    L = [
        '# Double-peak screen of the kept stacks (flag only, nothing is excluded)',
        '',
        f'Rule: a reading (normalised 0..1 inside its stack, up = sharper) has two local maxima at least {DP_MIN_GAP} frame indices apart with a dip of at least '
        f'{DP_MIN_DIP} between them; stacks where at least {DP_MIN_READS} of the {len(READS)} readings do are listed (explorer label, stack number in the clean selector). '
        'Frames are the stack frame indices of the two peaks (the deepest-dip pair of each reading); x0 is the geometric focus index.',
        '',
        '| # | stack | x0 | readings | peak frames a / b (dip) per reading |',
        '|---|---|---|---|---|',
    ]
    csvrows = []
    for k, s in enumerate(stacks):
        fl = flags[s['gk']]
        csvrows.append([k + 1, stack_label(s), s['x0'], len(fl)])
        if len(fl) < DP_MIN_READS:
            continue
        det = '; '.join(f'{name[key]} {a} / {b} ({dip:.2f})' for key, (a, b, dip) in fl.items())
        L.append(f'| {k + 1} | {stack_label(s)} | {s["x0"]:.2f} | {len(fl)} | {det} |')
    L += ['', f'Readings with a double peak per kept stack: {sorted((r[3] for r in csvrows), reverse=True)}', '']
    open(os.path.join(d, 'double_peak_flags.md'), 'w').write('\n'.join(L))
    with open(os.path.join(d, 'double_peak_counts.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['n', 'stack', 'x0', 'readings_with_double_peak'])
        w.writerows(csvrows)


def write_explorer_data(d, src, stacks, dropped, flags):
    """explorer/data.js (kept stacks first, then the excluded ones with excluded=true): the algorithm list and per stack the labels,
    frames, raw values and the within-stack 0..1 normalised signed readings (up = sharper); also index.html and the img link"""
    meta = {}
    mp = os.path.join(src, 'explorer', 'stacks_meta.json')
    if os.path.isfile(mp):
        meta = json.load(open(mp))
    ed = os.path.join(d, 'explorer')
    os.makedirs(ed, exist_ok=True)
    shutil.copyfile(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), 'explorer_index.html'), os.path.join(ed, 'index.html')
    )
    if os.path.abspath(ed) != os.path.abspath(os.path.join(src, 'explorer')):
        link = os.path.join(ed, 'img')
        if not os.path.lexists(link):
            os.symlink(os.path.join(os.path.abspath(src), 'explorer', 'img'), link)
    out = dict(
        algos=[dict(key=s[0], name=s[1], code=s[2], unit=s[3], sign=s[4], au=s[5] or 'native') for s in READS],
        stacks=[],
    )
    for s in stacks + dropped:
        m = meta.get(s['gk'], {})
        fr = []
        for f in s['frames']:
            fr.append(
                dict(
                    name=f['name'],
                    i=f['i'],
                    D=round(f['D'], 3),
                    raw={k: (None if v != v else v) for k, v in f['raw'].items()},
                    img=f'img/{s["si"]:03d}/{f["name"].replace(".CR3", "")}.jpg',
                )
            )
        norm = {spec[0]: norm_of(s, spec[0]) for spec in READS}
        gone = s in dropped
        out['stacks'].append(dict(label=stack_label(s), scene=s['scene'], set=s['set'], iso=s['iso'], fnum=m.get('fnum'), excluded=gone,
                                  dp=None if gone else len(flags[s['gk']]), x0=s['x0'], AL=s['AL'], AR=s['AR'], gk=s['gk'], frames=fr, norm=norm,
                                  thumb=f'img/{s["si"]:03d}/thumb.jpg', meta=m))  # fmt: skip
    with open(os.path.join(ed, 'data.js'), 'w') as f:
        f.write('const DATA = ' + json.dumps(out) + ';\n')


def plots(d, stacks):
    """one PNG per reading: signed-unit... the raw value against D_def px (log x), one line per stack, coloured by ISO band"""
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    od = os.path.join(d, 'plots')
    os.makedirs(od, exist_ok=True)
    col = {'<1600': '#1b9e77', '1600-5000': '#d95f02', '>=6400': '#7570b3'}
    for spec in READS:
        key = spec[0]
        fig, ax = plt.subplots(figsize=(7, 4.5), dpi=110)
        for s in stacks:
            bn = next((n for n, lo, hi in BANDS[1:] if s['iso'] is not None and lo <= s['iso'] < hi), '>=6400')
            fr = [f for f in s['frames'] if f['raw'][key] == f['raw'][key]]
            if len(fr) < 2:
                continue
            fr.sort(key=lambda f: f['D'])
            ax.plot(
                [max(f['D'], 0.25) for f in fr],
                [f['raw'][key] for f in fr],
                '.-',
                lw=0.6,
                ms=3,
                color=col[bn],
                alpha=0.55,
            )
        ax.set_xscale('log')
        ax.set_xlabel('D_def, px (equal disc; log, floor 0.25)')
        ax.set_ylabel(f'{spec[2]}  [{spec[3]}]')
        ax.set_title(f'{spec[1]}: one line per stack ({"up" if spec[4] > 0 else "down"} = sharper)')
        for n, c in col.items():
            ax.plot([], [], color=c, label=f'ISO {n}')
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(os.path.join(od, f'{key}.png'))
        plt.close(fig)


if __name__ == '__main__':
    main()
