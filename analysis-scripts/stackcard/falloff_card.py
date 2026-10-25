#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow): stage 2 of the stack-card falloff = statistics, tables, plots, the provisional-geometry
check, the double-peak screen, the explorer data and the combined (card + old u_geo stacks) table. Reads the per-stack scores of
score_card.py (and, for the combined table, of analysis-scripts/stackfalloff/score_stacks.py rescored at the same commit). Reuses
analysis-scripts/stackfalloff/falloff.py (READS, per_stack, stat_set, double_peaks, norm_of, line facts). No model output enters.

Labels (owner): frame 0 of every stack is in focus, the focus moves far-ward, so x0 = frame 0 and the index is the only label. Index
metrics (no geometry): peak error in frames = |index of the best reading|, share peaking at frame 0 and within 1 frame, Spearman of the
signed reading with minus the frame index (one side: the stack), the cross-stack spread of the frame-0 reading (SD in the analysis unit),
by ISO band and by scene. PROVISIONAL px columns: the EXIF thin-lens defocus disc D_i = f^2 |s_i - s0| / (N s0 (s_i - f)) mm over the pixel
pitch of the file (s_i = the focus distance of the frame's maker notes, s0 = frame 0's); peak error in px and the focus - 4 px ratio use it.
geometry.md checks it on the ISO 100 stacks against RAW Edge Width: ew_s at frames 1-4 vs sqrt(floor^2 + (D/4)^2), floor = ew_s at frame 0.
Scenes: agent-inferred (a new scene when the ISO falls 4x or more, or the focus distance of frame 0 moves by over 3 % between stacks).

usage: $MAGPIE_PY analysis-scripts/stackcard/falloff_card.py --scores DIR/scores --stacks stacks.csv --out DIR [--old OLDDIR --geo ugeo.json]
(OLDDIR holds scores/ of score_stacks.py; the excluded-stack list of falloff.py is applied to it)"""

import argparse
import copy
import csv
import json
import math
import os
import shutil
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'stackfalloff'))
import falloff as F  # noqa: E402

DRAWS = F.DRAWS
BANDS = F.BANDS
READS = F.READS
SCENE_ISO_DROP = 4.0  # a new scene when the ISO falls by at least this factor from one stack to the next
SCENE_FD_JUMP = 0.03  # ... or when frame 0's focus distance moves by more than this fraction
GEO_FRAMES = (1, 2, 3, 4)  # frames of the ISO 100 geometry check
PX_VER = 'PROVISIONAL (EXIF thin lens)'


def scenes_of(rows):
    """stack number -> scene id 'S0'.. (the rule in the header) from the rows of stacks.csv (ordered by stack)"""
    out, n, prev = {}, -1, None
    for r in rows:
        iso, fd = float(r['iso']), float(r['fd_first_mm'])
        if prev is None or iso * SCENE_ISO_DROP <= prev[0] or abs(fd - prev[1]) / prev[1] > SCENE_FD_JUMP:
            n += 1
        out[int(r['stack'])] = f'S{n}'
        prev = (iso, fd)
    return out


def disc_px(fd, fd0, focal, fnum, pitch_um):
    """provisional defocus disc diameter (sensor px) of a lens focused at fd (mm) on a subject at fd0 (mm): thin lens, f^2 |s - s0| /
    (N s0 (s - f)) mm over the pixel pitch (um)"""
    return focal**2 * abs(fd - fd0) / (fnum * fd0 * (fd - focal)) / (pitch_um * 1e-3)


def load_card(sdir, stack_rows):
    """the card stacks as falloff.py stack dicts: x0 = 0, D = frame index (index version), Dpx = provisional disc, side = +1"""
    sc = scenes_of(stack_rows)
    out = []
    import glob

    for fp in sorted(glob.glob(os.path.join(sdir, '*.json'))):
        s = json.load(open(fp))
        fr = []
        f0 = s['frames'][0]
        for r in s['frames']:
            raw = {sp[0]: F.reading(r, sp) for sp in READS}
            sig = {sp[0]: sp[4] * F.au(raw[sp[0]], sp[5]) for sp in READS}
            dpx = (
                disc_px(r['fd_mm'], f0['fd_mm'], f0['fl'], f0['fnum'], f0['pitch_um'])
                if r['fd_mm'] and f0['fd_mm']
                else math.nan
            )
            fr.append(dict(name=r['name'], i=r['i'], D=float(r['i']), Dpx=dpx, side=1, raw=raw, sig=sig, fd=r['fd_mm'],
                           ew=(r['feats'] or {}).get('ew_s')))  # fmt: skip
        out.append(dict(gk=f'card|{s["stack"]}', si=s['stack'], set='card', scene=sc[s['stack']], iso=s['iso'], fnum=f0['fnum'], x0=0.0,
                        frames=fr, ver=s['v'], model=None, box=s['box'], pitch=f0['pitch_um'], focal=f0['fl']))  # fmt: skip
    return out


def with_px(s):
    """the stack with D replaced by the provisional px disc (frames with no distance are dropped from the px readings)"""
    t = dict(s)
    t['frames'] = [dict(f, D=f['Dpx']) for f in s['frames'] if f['Dpx'] == f['Dpx']]
    return t


def stat_both(pi, pp):
    """point statistics: index-version stats of pi (peak in frames, at-frame-0 share, rho vs index, frame-0 spread) and the provisional
    px stats of pp (peak px, focus - 4 px ratio, AUC, counts) -> dict"""
    a, b = F.stat_set(pi), F.stat_set(pp)
    ok = [p['peak_steps'] for p in pi if p['peak_steps'] == p['peak_steps']]
    a['at0'] = float(np.mean([v == 0 for v in ok])) if ok else math.nan
    for k in (
        'peak_px_med',
        'v4_med',
        'v4_sd',
        'n_v4',
        'v8_sd',
        'n_v8',
        'ratio_med',
        'ratio_pos',
        'n_ratio',
        'thr_auc',
    ):
        a[k] = b[k]
    return a


def boot_both(pi, pp, rng):
    """bootstrap 95 % CIs (stack resampling) of stat_both -> {stat: (lo, hi)}"""
    n = len(pi)
    rows = []
    for _ in range(DRAWS):
        ix = rng.integers(0, n, n)
        rows.append(stat_both([pi[i] for i in ix], [pp[i] for i in ix]))
    out = {}
    for k in rows[0]:
        v = np.array([r[k] for r in rows], float)
        out[k] = tuple(np.nanpercentile(v, [2.5, 97.5])) if np.isfinite(v).any() else (math.nan, math.nan)
    return out


def write_tables(out, stacks, rows, dropped):
    """algo_table.csv and algo_table.md (all stacks, per ISO band, strengths / peaks / fails facts)"""
    fmt, fci = F.fmt, F.fci
    cols = ['reading', 'code', 'unit', 'orientation', 'analysis_unit', 'iso_band', 'n_stacks', 'n_frames', 'coverage',
            'peak_err_frames_median', 'peak_err_frames_lo', 'peak_err_frames_hi', 'peak_at_frame0', 'peak_at_frame0_lo', 'peak_at_frame0_hi',
            'peak_within_1frame', 'peak_within_1frame_lo', 'peak_within_1frame_hi', 'peak_tie_share', 'rho_vs_index_median', 'rho_lo', 'rho_hi',
            'rho_gt_0.8', 'rho_gt_0.8_lo', 'rho_gt_0.8_hi', 'frame0_value_median', 'frame0_sd_au', 'frame0_sd_lo', 'frame0_sd_hi', 'n_scenes',
            'n_iso', 'PROV_peak_err_px_median', 'PROV_n_d4', 'PROV_n_d8', 'PROV_ratio_focus_4px_median', 'PROV_ratio_lo', 'PROV_ratio_hi',
            'PROV_fixed_threshold_auc']  # fmt: skip
    with open(os.path.join(out, 'algo_table.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            st, ci = r['st'], r['ci']
            w.writerow([r['name'], r['code'], r['unit'], 'up=sharper' if r['sign'] > 0 else 'down=sharper (sign flipped)', r['au'], r['band'], r['n_stacks'],
                        r['n_crops'], fmt(r['coverage'], 3), fmt(st['peak_med']), fmt(ci['peak_med'][0]), fmt(ci['peak_med'][1]), fmt(st['at0'], 3),
                        fmt(ci['at0'][0], 3), fmt(ci['at0'][1], 3), fmt(st['within1'], 3), fmt(ci['within1'][0], 3), fmt(ci['within1'][1], 3),
                        fmt(st['tie_share'], 3), fmt(st['rho_med']), fmt(ci['rho_med'][0]), fmt(ci['rho_med'][1]), fmt(st['rho_gt08'], 3),
                        fmt(ci['rho_gt08'][0], 3), fmt(ci['rho_gt08'][1], 3), fmt(st['f_med'], 4), fmt(st['f_sd'], 4), fmt(ci['f_sd'][0], 4),
                        fmt(ci['f_sd'][1], 4), r['n_scenes'], r['n_iso'], fmt(st['peak_px_med']), st['n_v4'], st['n_v8'], fmt(st['ratio_med']),
                        fmt(ci['ratio_med'][0]), fmt(ci['ratio_med'][1]), fmt(st['thr_auc'], 3)])  # fmt: skip
    ver = sorted({s['ver'] for s in stacks})
    L = [
        '# Per-algorithm falloff over the 2026-10-25 focus-bracket card (R5 Mark II, RF70-200 + 1.4x, 280 mm, f/4)',
        '',
        f'{len(stacks)} stacks ({len(dropped)} dropped), {sum(len(s["frames"]) for s in stacks)} frames, {len({s["scene"] for s in stacks})} agent-inferred scenes, '
        f'{len({s["iso"] for s in stacks})} ISO values ({", ".join(str(v) for v in sorted({s["iso"] for s in stacks}))}). Score version {", ".join(ver)} '
        '(pairscore.version: score layout | track | merged | gate | regdetail), recomputed from the RAWs at this commit. ROI: frame 0 camera AF zone box, the same box for every frame of its stack.',
        'Labels: x0 = frame 0 (owner label: frame 0 in focus, focus moves far-ward). Index metrics need no geometry. Columns marked PROV use the PROVISIONAL EXIF thin-lens disc (see geometry.md). '
        'Bootstrap unit: the stack, 400 draws, 95 % CI. Every reading is signed so that up = sharper (from the algorithm definitions); SD columns are in the analysis unit (octaves for log readings). '
        'Green Detail and Burst Octaves are read on the 480 px square at the box centre (defined on that crop); Burst Octaves is burst-relative over the stack.',
        '',
        '## All stacks',
        '',
        '| algorithm | unit | stacks / frames / coverage | peak error frames (median) [CI] | peak at frame 0 [CI] | within 1 frame [CI] | rho vs index median [CI] | rho > 0.8 [CI] | frame-0 value median (SD au [CI]); scenes / ISO | PROV peak error px (median) | PROV ratio frame0-4px median [CI]; n at 4 px | PROV fixed-threshold AUC |',
        '|---|---|---|---|---|---|---|---|---|---|---|---|',
    ]
    for r in rows:
        if r['band'] != 'all':
            continue
        st, ci = r['st'], r['ci']
        L.append(f'| {r["name"]} (`{r["code"]}`) | {r["unit"]} | {r["n_stacks"]} / {r["n_crops"]} / {fmt(r["coverage"], 2)} | {fci(st, ci, "peak_med")} | {fci(st, ci, "at0")} | {fci(st, ci, "within1")} | {fci(st, ci, "rho_med")} | {fci(st, ci, "rho_gt08")} | '
                 f'{fmt(st["f_med"], 3)} ({fci(st, ci, "f_sd", 3)}); {r["n_scenes"]} / {r["n_iso"]} | {fmt(st["peak_px_med"])} | {fci(st, ci, "ratio_med")}; {st["n_v4"]} | {fmt(st["thr_auc"], 3)} |')  # fmt: skip
    L += ['', '## Per ISO band', '',
          '| algorithm | band | stacks | coverage | peak error frames | peak at frame 0 | within 1 frame | rho vs index median | rho > 0.8 | frame-0 SD au |',
          '|---|---|---|---|---|---|---|---|---|---|']  # fmt: skip
    for r in rows:
        if r['band'] == 'all':
            continue
        st, ci = r['st'], r['ci']
        L.append(f'| {r["name"]} | {r["band"]} | {r["n_stacks"]} | {fmt(r["coverage"], 2)} | {fci(st, ci, "peak_med")} | {fci(st, ci, "at0")} | {fci(st, ci, "within1")} | {fci(st, ci, "rho_med")} | {fci(st, ci, "rho_gt08")} | {fci(st, ci, "f_sd", 3)} |')  # fmt: skip
    L += ['', '## Strengths, where it peaks, where it fails (facts from the numbers, no verdict)', '']
    for spec in READS:
        rs = [r for r in rows if r['key'] == spec[0]]
        if not rs:
            continue
        L.append(f'- **{spec[1]}** (`{spec[2]}`, {spec[3]}). ' + facts(spec[0], rs, stacks))
    L += ['', '## Not run, and why', '', *[f'- {a}: {b}' for a, b in F.SKIPPED], '']
    open(os.path.join(out, 'algo_table.md'), 'w').write('\n'.join(L))


def facts(key, rs, stacks):
    """the strengths / peaks / fails sentence group of one reading from its band rows (facts only)"""
    fmt = F.fmt
    by = {r['band']: r for r in rs}
    st = by['all']['st']
    bands = [b for b in ('<1600', '1600-5000', '>=6400') if b in by and by[b]['st']['n'] >= 4]
    w1 = {b: by[b]['st']['within1'] for b in bands}
    a0 = {b: by[b]['st']['at0'] for b in bands}
    pe = {}
    for s in stacks:
        p = F.per_stack(s, key)
        if p['peak_steps'] == p['peak_steps']:
            pe.setdefault(s['scene'], []).append(p['peak_steps'])
    worst = sorted(pe, key=lambda k: -np.mean(pe[k]))[:3]
    best = sorted(pe, key=lambda k: np.mean(pe[k]))[:3]
    pct = lambda v: fmt(100 * v, 0)  # noqa: E731
    s1 = (f'Strengths: peak at frame 0 in {pct(st["at0"])} % of stacks ({", ".join(f"{b} {pct(v)} %" for b, v in a0.items())}), within 1 frame in {pct(st["within1"])} % '
          f'({", ".join(f"{b} {pct(v)} %" for b, v in w1.items())}); falloff rho vs index median {fmt(st["rho_med"])}, {pct(st["rho_gt08"])} % of stacks above 0.8.')  # fmt: skip
    s2 = (f'Where it peaks: median peak error {fmt(st["peak_med"])} frames (PROV {fmt(st["peak_px_med"])} px); best band '
          f'{max(w1, key=lambda b: w1[b] if w1[b] == w1[b] else -1) if w1 else "n/a"}; lowest peak error in scenes {", ".join(best)}.')  # fmt: skip
    s3 = (f'Where it fails: worst band {min(w1, key=lambda b: w1[b] if w1[b] == w1[b] else 2) if w1 else "n/a"}; highest peak error in scenes {", ".join(worst)}; coverage '
          f'{", ".join(f"{b} {pct(by[b]["coverage"])} %" for b in bands)}; peak ties in {pct(st["tie_share"])} % of stacks; frame-0 value SD across stacks '
          f'{", ".join(f"{b} {fmt(by[b]["st"]["f_sd"], 2)}" for b in bands)} (all {fmt(st["f_sd"], 2)}) au; PROV fixed-threshold AUC frame 0 vs 4 px {fmt(st["thr_auc"], 3)} (n at 4 px {st["n_v4"]}).')  # fmt: skip
    return f'{s1} {s2} {s3}'


def write_scene_table(out, stacks):
    """by_scene.csv / by_scene.md: per reading and scene: stacks, median peak error (frames), share at frame 0, frame-0 value median and SD (au)
    over the scene's ISO ladder; and per reading the SD of the scene medians (between scenes)"""
    scs = sorted({s['scene'] for s in stacks}, key=lambda v: int(v[1:]))
    rows = []
    for spec in READS:
        key = spec[0]
        med = []
        for sc in scs:
            ss = [s for s in stacks if s['scene'] == sc]
            ps = [F.per_stack(s, key) for s in ss]
            pk = [p['peak_steps'] for p in ps if p['peak_steps'] == p['peak_steps']]
            fv = [p['f'][0] for p in ps if p['f']]
            rows.append([spec[1], sc, len(ss), sorted({s['iso'] for s in ss})[0], sorted({s['iso'] for s in ss})[-1], len(pk),
                         F.fmt(float(np.median(pk))) if pk else '', F.fmt(float(np.mean([v == 0 for v in pk])), 2) if pk else '',
                         F.fmt(float(np.median(fv)), 3) if fv else '', F.fmt(float(np.std(fv, ddof=1)), 3) if len(fv) > 2 else ''])  # fmt: skip
            if fv:
                med.append(float(np.median(fv)))
        rows.append([spec[1], 'between scene medians', len(med), '', '', '', '', '', F.fmt(float(np.median(med)), 3) if med else '',
                     F.fmt(float(np.std(med, ddof=1)), 3) if len(med) > 2 else ''])  # fmt: skip
    hdr = [
        'reading',
        'scene',
        'stacks',
        'iso_min',
        'iso_max',
        'stacks_with_peak',
        'peak_err_frames_median',
        'peak_at_frame0',
        'frame0_value_median_au',
        'frame0_sd_au',
    ]
    with open(os.path.join(out, 'by_scene.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(hdr)
        w.writerows(rows)
    L = ['# Per scene (agent-inferred; the ISO ladder of a scene is its stacks)', '',
         'frame-0 SD is the spread of the frame-0 reading over the ISO stacks of one scene (analysis unit); the last row of each reading is the median and SD of the scene medians.', '',
         '| ' + ' | '.join(hdr) + ' |', '|' + '---|' * len(hdr)]  # fmt: skip
    L += ['| ' + ' | '.join(str(v) for v in r) + ' |' for r in rows]
    open(os.path.join(out, 'by_scene.md'), 'w').write('\n'.join(L) + '\n')


def write_by_stack(out, stacks):
    """algo_by_stack.csv: per reading and stack the index metrics and the frame-0 value (raw)"""
    with open(os.path.join(out, 'algo_by_stack.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(
            [
                'key',
                'stack',
                'scene',
                'iso',
                'n_frames',
                'peak_err_frames',
                'peak_err_px_PROV',
                'raw_at_frame0',
                'rho_vs_index',
            ]
        )
        for spec in READS:
            for s in stacks:
                p, q = F.per_stack(s, spec[0]), F.per_stack(with_px(s), spec[0])
                w.writerow([spec[0], s['si'], s['scene'], s['iso'], len(s['frames']), F.fmt(p['peak_steps'], 3), F.fmt(q['peak_px'], 2),
                            F.fmt(p['f'][1], 5) if p['f'] else '', F.fmt(p['rho'][0], 3) if p['rho'] else ''])  # fmt: skip


def geometry_check(out, stacks, iso100=100):
    """geometry.md / .csv: the provisional EXIF defocus against RAW Edge Width on the ISO 100 stacks (ew_s at frames 1-4 vs
    sqrt(floor^2 + (D/4)^2), floor = ew_s at frame 0), plus how the focus distances behave. Returns the summary dict"""
    rows, ratios = [], []
    for s in stacks:
        if s['iso'] != iso100:
            continue
        f0 = s['frames'][0]
        if f0['ew'] is None:
            continue
        for f in s['frames']:
            if f['i'] in GEO_FRAMES and f['ew'] is not None and f['Dpx'] == f['Dpx']:
                pred = math.hypot(f0['ew'], f['Dpx'] / 4)
                rows.append(
                    [s['si'], s['scene'], f['i'], f['fd'] - f0['fd'], f['Dpx'], f0['ew'], f['ew'], pred, f['ew'] / pred]
                )
                ratios.append(f['ew'] / pred)
    r = np.array(ratios)
    allD = [(s['si'], s['iso'], [f['Dpx'] for f in s['frames']]) for s in stacks]
    mono = [
        s['si']
        for s in stacks
        if all(b['fd'] >= a['fd'] for a, b in zip(s['frames'], s['frames'][1:]) if a['fd'] and b['fd'])
    ]
    dlast = np.array([d[-1] for _s, _i, d in allD if d[-1] == d[-1]])
    dstep = np.array([abs(d[1] - d[0]) for _s, _i, d in allD if len(d) > 1 and d[1] == d[1]])
    with open(os.path.join(out, 'geometry.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(
            [
                'stack',
                'scene',
                'frame',
                'fd_minus_fd0_mm',
                'D_prov_px',
                'ew_s_frame0',
                'ew_s_frame',
                'pred_sqrt_floor2_plus_(D/4)2',
                'ratio_meas_over_pred',
            ]
        )
        w.writerows([[x if not isinstance(x, float) else round(x, 3) for x in r_] for r_ in rows])
    s_ = dict(med=float(np.median(r)) if len(r) else math.nan, lo=float(np.percentile(r, 10)) if len(r) else math.nan,
              hi=float(np.percentile(r, 90)) if len(r) else math.nan, n_mono=len(mono), n=len(r), dlast=dlast, dstep=dstep)  # fmt: skip
    per = {}
    for row in rows:
        per.setdefault(row[0], []).append(row[8])
    L = ['# Provisional EXIF defocus: sanity check against RAW Edge Width (ISO 100 stacks)', '',
         f'{PX_VER}: subject at s0 = frame 0 focus distance (maker notes 0x4058, float, mm), lens at s_i: D_i = f^2 |s_i - s0| / (N s0 (s_i - f)) mm, over the pixel pitch of the file '
         '(sensor diagonal and image size from the maker notes). A disc of diameter D has edge sigma D/4; prediction = sqrt(floor^2 + (D/4)^2), floor = ew_s (RAW Edge Width, Gaussian sd, sensor px) at frame 0. '
         'Note: frame 0 itself is not always the sharpest frame (floor is then not the optical floor).', '',
         f'ISO 100 stacks {sorted(per)}; {len(r)} frame readings (frames {GEO_FRAMES}). Ratio measured / predicted: median {s_["med"]:.2f}, 10th to 90th percentile {s_["lo"]:.2f} to {s_["hi"]:.2f}. '
         f'Per stack median ratio: ' + ', '.join(f'stack {k}: {np.median(v):.2f}' for k, v in sorted(per.items())) + '.', '',
         f'Disc at the last frame over all stacks (PROV): median {np.median(dlast):.0f} px, range {dlast.min():.0f} to {dlast.max():.0f} px; first step |D1 - D0| median {np.median(dstep):.1f} px, range {dstep.min():.1f} to {dstep.max():.1f}. '
         f'Stacks whose focus distance never decreases frame to frame: {len(mono)} of {len(stacks)}.', '',
         '| stack | scene | frame | fd - fd0 mm | D prov px | ew_s frame 0 | ew_s frame | predicted | ratio |', '|---|---|---|---|---|---|---|---|---|']  # fmt: skip
    L += ['| ' + ' | '.join(str(round(x, 2)) if isinstance(x, float) else str(x) for x in row) + ' |' for row in rows]
    open(os.path.join(out, 'geometry.md'), 'w').write('\n'.join(L) + '\n')
    return s_


def write_flags(out, stacks):
    """double_peak_flags.md / double_peak_counts.csv: stacks where at least DP_MIN_READS readings have two maxima (flag only)"""
    flags = F.double_peak_screen(stacks)
    name = {sp[0]: sp[1] for sp in READS}
    L = ['# Double-peak screen of the card stacks (flag only, nothing is excluded)', '',
         f'Rule (falloff.py): a reading, normalised 0..1 inside its stack (up = sharper), has two local maxima at least {F.DP_MIN_GAP} frames apart with a dip of at least {F.DP_MIN_DIP} between them; '
         f'stacks where at least {F.DP_MIN_READS} of the {len(READS)} readings do are listed. Frames are stack frame indices (frame 0 is the focus label).', '',
         '| stack | scene | ISO | readings | peak frames a / b (dip) per reading |', '|---|---|---|---|---|']  # fmt: skip
    cnt = []
    for s in stacks:
        fl = flags[s['gk']]
        cnt.append([s['si'], s['scene'], s['iso'], len(fl)])
        if len(fl) >= F.DP_MIN_READS:
            L.append(
                f'| {s["si"]} | {s["scene"]} | {s["iso"]} | {len(fl)} | '
                + '; '.join(f'{name[k]} {a} / {b} ({d:.2f})' for k, (a, b, d) in fl.items())
                + ' |'
            )
    L += ['', f'Readings with a double peak per stack: {sorted((c[3] for c in cnt), reverse=True)}', '']
    open(os.path.join(out, 'double_peak_flags.md'), 'w').write('\n'.join(L))
    with open(os.path.join(out, 'double_peak_counts.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['stack', 'scene', 'iso', 'readings_with_double_peak'])
        w.writerows(cnt)
    return flags


def plots(out, stacks):
    """one PNG per reading: the raw value against the frame index, one line per stack coloured by ISO band"""
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    od = os.path.join(out, 'plots')
    os.makedirs(od, exist_ok=True)
    col = {'<1600': '#1b9e77', '1600-5000': '#d95f02', '>=6400': '#7570b3'}
    for spec in READS:
        key = spec[0]
        fig, ax = plt.subplots(figsize=(7, 4.5), dpi=110)
        for s in stacks:
            bn = next((n for n, lo, hi in BANDS[1:] if lo <= s['iso'] < hi), '>=6400')
            fr = [f for f in s['frames'] if f['raw'][key] == f['raw'][key]]
            if len(fr) >= 2:
                ax.plot(
                    [f['i'] for f in fr], [f['raw'][key] for f in fr], '.-', lw=0.6, ms=3, color=col[bn], alpha=0.55
                )
        ax.axvline(0, color='k', lw=0.6, ls='--')
        ax.set_xlabel('frame index (0 = in focus, focus moves far-ward)')
        ax.set_ylabel(f'{spec[2]}  [{spec[3]}]')
        ax.set_title(f'{spec[1]}: one line per stack ({"up" if spec[4] > 0 else "down"} = sharper)')
        for n, c in col.items():
            ax.plot([], [], color=c, label=f'ISO {n}')
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(os.path.join(od, f'{key}.png'))
        plt.close(fig)


def write_explorer(out, scores_dir, stacks, flags):
    """explorer/data.js: the algorithm list and per stack the labels, frames (raw values, provisional disc, the render's file names),
    the 0..1 normalised signed readings; the page and the img folder come from render_card.py"""
    ed = os.path.join(out, 'explorer')
    os.makedirs(ed, exist_ok=True)
    shutil.copyfile(os.path.join(HERE, 'explorer_card.html'), os.path.join(ed, 'index.html'))
    mp = os.path.join(ed, 'stacks_meta.json')
    meta = json.load(open(mp)) if os.path.isfile(mp) else {}
    data = dict(
        algos=[dict(key=s[0], name=s[1], code=s[2], unit=s[3], sign=s[4], au=s[5] or 'native') for s in READS],
        stacks=[],
    )
    for s in stacks:
        m = meta.get(str(s['si']), {})
        fr = [dict(name=f['name'], i=f['i'], D=None if f['Dpx'] != f['Dpx'] else round(f['Dpx'], 2), fd=f['fd'], raw={k: (None if v != v else v) for k, v in f['raw'].items()},
                   img=f'img/{s["si"]:03d}/{f["name"].replace(".CR3", "")}.jpg') for f in s['frames']]  # fmt: skip
        data['stacks'].append(dict(label=f'stack {s["si"]}  {s["scene"]}  ISO {s["iso"]}  f/{s["fnum"]}', scene=s['scene'], iso=s['iso'], fnum=s['fnum'], si=s['si'],
                                   dp=len(flags[s['gk']]), frames=fr, norm={sp[0]: F.norm_of(s, sp[0]) for sp in READS}, thumb=f'img/{s["si"]:03d}/thumb.jpg',
                                   meta=m, box=s['box']))  # fmt: skip
    with open(os.path.join(ed, 'data.js'), 'w') as f:
        f.write('const DATA = ' + json.dumps(data) + ';\n')


def combined(out, card, old):
    """combined.csv / combined.md: the card stacks and the old u_geo stacks (sets H and C), each reading per row group and ISO band.
    Old stacks: labels from ugeo.json (geometric x0, anchored to the owner picks), peak error in steps from x0; card: frames from frame 0.
    Metrics common to both: peak error (steps / frames, median), share within 1, rho (old: per side vs minus D; card: vs index), SD of the
    frame-0 / nearest-focus reading across stacks (au)"""
    fmt = F.fmt
    rng = np.random.default_rng(0)
    groups = (('old u_geo (H + C)', old), ('card 2026-10-25', card), ('combined', old + card))
    rows = []
    for spec in READS:
        key = spec[0]
        cache = {}
        for gname, ss in groups:
            for s in ss:
                cache.setdefault(s['gk'], F.per_stack(s, key))
        for gname, ss in groups:
            for bn, lo, hi in BANDS:
                sub = [s for s in ss if lo <= s['iso'] < hi]
                if len(sub) < 4:
                    continue
                ps = [cache[s['gk']] for s in sub]
                st = F.stat_set(ps)
                ci = F.boot(ps, rng)
                rows.append([spec[1], gname, bn, len(sub), fmt(st['peak_med']), fmt(ci['peak_med'][0]), fmt(ci['peak_med'][1]), fmt(st['within1'], 3),
                             fmt(ci['within1'][0], 3), fmt(ci['within1'][1], 3), fmt(st['rho_med']), fmt(ci['rho_med'][0]), fmt(ci['rho_med'][1]),
                             fmt(st['rho_gt08'], 3), fmt(st['f_med'], 3), fmt(st['f_sd'], 3), fmt(ci['f_sd'][0], 3), fmt(ci['f_sd'][1], 3)])  # fmt: skip
    hdr = [
        'reading',
        'set',
        'iso_band',
        'stacks',
        'peak_err_median',
        'lo',
        'hi',
        'within_1',
        'lo',
        'hi',
        'rho_median',
        'lo',
        'hi',
        'rho_gt_0.8',
        'focus_value_median_au',
        'focus_sd_au',
        'lo',
        'hi',
    ]
    with open(os.path.join(out, 'combined.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(hdr)
        w.writerows(rows)
    L = ['# Combined: card 2026-10-25 and the old u_geo stacks (sets H and C, clean set of 42)', '',
         f'Old: {len(old)} stacks, labels geometric (ugeo.json, anchored to owner picks): peak error in steps from the geometric focus x0, falloff rho per side vs minus the equal-disc D, focus reading = the frame nearest x0. '
         f'Card: {len(card)} stacks, labels = frame 0 (owner): peak error in frames from frame 0, rho vs index. Old scores: {", ".join(sorted({str(s["ver"]) for s in old}))}; card: {", ".join(sorted({str(s["ver"]) for s in card}))}. '
         'The two label types differ (geometric steps vs a frame index), so peak columns are comparable in size only. ROI differs too: old = the 480 px judged crop, card = the AF zone box (about 980 x 940 px). '
         'Bootstrap unit: the stack, 400 draws. SD in the analysis unit.', '',
         '| ' + ' | '.join(hdr[:5] + ['within 1', 'rho median', 'rho > 0.8', 'focus value median', 'focus SD [CI]']) + ' |', '|' + '---|' * 10]  # fmt: skip
    for r in rows:
        if r[2] != 'all':
            continue
        L.append(
            f'| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} [{r[5]}, {r[6]}] | {r[7]} [{r[8]}, {r[9]}] | {r[10]} [{r[11]}, {r[12]}] | {r[13]} | {r[14]} | {r[15]} [{r[16]}, {r[17]}] |'
        )
    L += ['', 'Per ISO band: see combined.csv.', '']
    open(os.path.join(out, 'combined.md'), 'w').write('\n'.join(L))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--scores', required=True)
    ap.add_argument('--stacks', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument(
        '--old', default='', help='folder of the old u_geo stacks (scores/ of score_stacks.py) for the combined table'
    )
    ap.add_argument('--geo', default='')
    ap.add_argument('--excluded', default=F.EXCLUDED_DEFAULT)
    ap.add_argument('--drop', default='4')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    srows = [
        r for r in csv.DictReader(open(a.stacks)) if int(r['stack']) not in {int(v) for v in a.drop.split(',') if v}
    ]
    stacks = load_card(a.scores, srows)
    dropped = [r['stack'] for r in csv.DictReader(open(a.stacks)) if r['stack'] not in {str(s['si']) for s in stacks}]
    rng = np.random.default_rng(0)
    print(
        f'{len(stacks)} stacks, {sum(len(s["frames"]) for s in stacks)} frames, versions {sorted({s["ver"] for s in stacks})}'
    )
    rows = []
    for spec in READS:
        key = spec[0]
        pi = {s['gk']: F.per_stack(s, key) for s in stacks}
        pp = {s['gk']: F.per_stack(with_px(s), key) for s in stacks}
        for bn, lo, hi in BANDS:
            sub = [s for s in stacks if lo <= s['iso'] < hi]
            if len(sub) < 4:
                continue
            a_, b_ = [pi[s['gk']] for s in sub], [pp[s['gk']] for s in sub]
            st, ci = stat_both(a_, b_), boot_both(a_, b_, rng)
            ncrop = sum(len(s['frames']) for s in sub)
            nval = sum(1 for s in sub for f in s['frames'] if f['sig'][key] == f['sig'][key])
            rows.append(dict(key=key, name=spec[1], code=spec[2], unit=spec[3], sign=spec[4], au=spec[5] or 'native', band=bn, n_stacks=len(sub),
                             n_crops=ncrop, coverage=nval / ncrop, n_scenes=len({s['scene'] for s in sub}), n_iso=len({s['iso'] for s in sub}),
                             st=st, ci=ci))  # fmt: skip
    write_tables(a.out, stacks, rows, dropped)
    write_scene_table(a.out, stacks)
    write_by_stack(a.out, stacks)
    g = geometry_check(a.out, stacks)
    print(
        f'geometry: n {g["n"]}, ratio median {g["med"]:.2f} (p10 {g["lo"]:.2f}, p90 {g["hi"]:.2f}), monotone fd stacks {g["n_mono"]}'
    )
    flags = write_flags(a.out, stacks)
    plots(a.out, stacks)
    write_explorer(a.out, a.scores, stacks, flags)
    if a.old:
        geo = json.load(open(a.geo))
        old = F.load(a.old, geo)
        excl = {e['group'] for e in json.load(open(a.excluded))['stacks']}
        old = [s for s in old if s['gk'] not in excl]
        combined(a.out, stacks, old)
        print(f'combined: {len(old)} old stacks + {len(stacks)} card stacks')
    print('done')


if __name__ == '__main__':
    main()
