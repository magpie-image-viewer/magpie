#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, branch sparrow-eye-algos): stage 2 of "which algorithms score well on the eyes" =
numbers only, no verdict. Reads the stage-1 outputs of collect.py (eye.json, diag.json, peak.json, stack.json in --data) and writes
summary.md / summary.csv (one row per algorithm), diag_table.md / diag_table.csv, eye_frames.csv (per-frame owner grades: stays in
magpie-data, never tracked) and results.json.

Labels: the eye-box grades are the owner's (human; magpie-data/eyebox-grading/ratings.csv, last row per file, 26 frames with a subject:
15 sharp, 11 slight, 5 of the slight tagged motion). The card-peak grades and in-focus / soft-control kinds are the owner's
(cardpeak-grading). The stack-card peak frames are AGENT labels (analysis-scripts/stackcard/labels.json x0_bl_rel, the Burst Octaves
peak the owner endorsed as a reference on 2026-10-25); for Band Octaves itself that reference is circular. The diag frames are the
owner's verdicts and acceptance checks only: nothing is fitted on them.

Metrics per algorithm (orientation: higher = sharper; a negated reading is marked): AUC owner-sharp v owner-slight (frame bootstrap,
2000 resamples within class, seed 20261025, percentile 95 % CI), with and without the motion-tagged frames, by ISO band and box size;
scale placement of each eye reading in the algorithm's own distribution on (i) the 12 owner in-focus card peaks v the 4 soft controls,
(ii) the stack-card peak frames v frames 4 or more after the peak (pooled, and ISO-band matched where the band holds at least MIN_REF
reference frames); native level where the algorithm has one; coverage. Percentile of v in R = 100 (mean(R < v) + 0.5 mean(R == v)).
"Reads like soft content" = value at or below the median of the soft reference ((i) the 4 controls, (ii) the frames 4 or more after the
peak); "in-focus floor" = the 10th percentile of the in-focus reference values (np.percentile, linear).

usage: python analysis-scripts/eye_algos/analyze.py --data DIR"""

import argparse
import csv
import json
import math
import os
import re

import numpy as np

D = '/home/yaro/personal-repos/r52-viewer/magpie-data/'
RATINGS = D + 'eyebox-grading/ratings.csv'
EAGLE_FRAMES = D + 'eagle-es-role/eye_frames.md'
LABELS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'analysis-scripts/stackcard/labels.json',
)
SEED, NBOOT, MIN_REF = 20261025, 2000, 8
BANDS = (('<1600', 0, 1600), ('1600-5000', 1600, 5001), ('6400-12800', 5001, 16000), ('>=16000', 16000, 1e9))
LV = {'sharp': 0, 'likely': 1, 'unsure': 2, 'soft': 2, 'vsoft': 3, 'verysoft': 3}
DIAG = (  # (case, frame, expectation text)
    ('Case 2', 'R52_0608.CR3', 'both Sharp, 0609 > 0608'),
    ('Case 2', 'R52_0609.CR3', 'both Sharp, 0609 > 0608'),
    ('Case 3', 'R52_0805.CR3', 'Soft (S < 28)'),
    ('Case 4', 'R52_1261.CR3', '1262 > 1261, 1262 not Soft'),
    ('Case 4', 'R52_1262.CR3', '1262 > 1261, 1262 not Soft'),
    ('Case 5', 'R52_1343.CR3', 'Sharp'),
    ('Case 6', 'R52_1966.CR3', 'both Sharp, 1969 > 1966'),
    ('Case 6', 'R52_1969.CR3', 'both Sharp, 1969 > 1966'),
    ('Case 7', 'R52_2191.CR3', 'both Sharp'),
    ('Case 7', 'R52_2193.CR3', 'both Sharp'),
    ('Case 8', 'R52_0031.CR3', 'both Sharp'),
    ('Case 8', 'R52_0032.CR3', 'both Sharp'),
)


# ---------------------------------------------------------------- readings
def feat(r, k):
    f = r.get('feats')
    return None if not f else f.get(k)


def sub(r, key):
    d = r.get(key)
    return None if not d else d.get(key if False else 'x')


def level_dc(r):
    p = feat(r, 'fa_p')
    return (
        None if p is None else 0 if p >= 0.80 else 1 if p >= 0.50 else 2
    )  # cppmodel.T_SHARP / T_LIKELY; unsure in the soft slot


def level_abs(r):
    d = r.get('absf')
    return None if not d or d.get('fa_level') in (None, 'nodata') else LV.get(d['fa_level'])


def level_subj(r):
    s = r.get('subj')
    return None if not s or s[1] not in ('sharp', 'likely', 'unsure') else LV[s[1]]


def level_fusion(r):
    f = r.get('fusion')
    return None if not f or f.get('level') not in LV else LV[f['level']]


def neg(v):
    return None if v is None else -v


def algos():
    """the algorithm table: key, name, file, status, orientation text, getter, level getter"""
    g = lambda k: lambda r: feat(r, k)  # noqa: E731
    return [
        ('dc', 'Detail Contrast p (fa_p)', 'field/cppmodel.py, library box model', '', 'p', g('fa_p'), level_dc),
        (
            'be',
            'Box Edges (fa_tile75), stored arm',
            'field/track.py, library tile75',
            '',
            'steepness',
            g('fa_tile75'),
            None,
        ),
        (
            'es',
            'Edge Steepness (es_n50), stored arm',
            'field/track.py, library es_n50',
            '',
            'steepness',
            g('es_n50'),
            None,
        ),
        (
            'cut',
            'Spectral Cutoff (raw_cut)',
            'field/rawgate.py parity_inputs, field/cutofflib.py',
            '',
            'cutoff',
            g('raw_cut'),
            None,
        ),
        (
            'xe',
            'RAW Edge Width x_E',
            'field/rawedge.py',
            'retired reference row (still a Fusion input)',
            '-log2 s',
            g('x_E'),
            None,
        ),
        (
            'ews',
            'RAW Edge Width ew_s (px)',
            'field/rawedge.py',
            'retired reference row',
            'negated (px width)',
            lambda r: neg(feat(r, 'ew_s')),
            None,
        ),
        (
            'z2',
            'RAW Detail lum_z2_log10',
            'field/rawfeat.py, rawfeat_cpp.py',
            'retired reference row',
            'z2',
            g('lum_z2_log10'),
            None,
        ),
        (
            'r2',
            'RAW Detail lum_r2post',
            'field/rawfeat.py, rawfeat_cpp.py',
            'retired reference row',
            'r2',
            g('lum_r2post'),
            None,
        ),
        ('tdm', 'Detail SNR tdm (mid band)', 'field/emptytarget.py, field/rawgate.py', '', 'SNR', g('tdm'), None),
        ('tdf', 'Detail SNR tdf (fine band)', 'field/emptytarget.py, field/rawgate.py', '', 'SNR', g('tdf'), None),
        ('gd', 'Green Detail gd_z', 'field/regdetail.py', '480 px square', 'z', lambda r: r.get('gd_z'), None),
        (
            'bl',
            'Band Octaves bl_x (absolute, own noise line)',
            'field/bandladder.py',
            '480 px square; bl_rel is burst-only',
            'ln P sum',
            lambda r: r.get('bl_x'),
            None,
        ),
        (
            'abs',
            'Absolute Focus p (fa4h, JPEG grey)',
            'field/focus_abs.py',
            '',
            'p',
            lambda r: (r.get('absf') or {}).get('fa_p'),
            level_abs,
        ),
        (
            'abshf',
            'Absolute Focus hf_snr (fa_hf)',
            'field/focus_abs.py',
            '',
            'SNR',
            lambda r: (r.get('absf') or {}).get('fa_hf'),
            None,
        ),
        (
            'subj',
            'Subject Score p (box-rectangle mask proxy)',
            'field/cppmodel.py classify_subject, field/subject_cpu.py',
            'proxy: no detector mask',
            'p',
            lambda r: (r.get('subj') or [None])[0],
            level_subj,
        ),
        (
            'fs',
            'Fusion Score S (merged27, one-shot)',
            'field/merged.py explain',
            '',
            'S',
            lambda r: (r.get('fusion') or {}).get('score'),
            level_fusion,
        ),
        (
            'flg',
            'Fusion rank logit (one-shot)',
            'field/merged.py explain',
            '',
            'logit of P(sharp), as is',
            lambda r: (r.get('fusion') or {}).get('logit'),
            None,
        ),
        (
            'fu',
            'Fusion u_abs (blur octaves, one-shot)',
            'field/merged.py explain',
            '',
            'negated (blur octaves)',
            lambda r: neg((r.get('fusion') or {}).get('u_abs')),
            None,
        ),
    ]


# ---------------------------------------------------------------- statistics
def auc(pos, neg_):
    """Mann-Whitney AUC of pos above neg_ (ties half); NaN when a side is empty"""
    pos, neg_ = np.asarray(pos, float), np.asarray(neg_, float)
    if not len(pos) or not len(neg_):
        return math.nan
    d = pos[:, None] - neg_[None, :]
    return float(((d > 0).sum() + 0.5 * (d == 0).sum()) / d.size)


def boot_auc(pos, neg_, rng, n=NBOOT):
    """percentile 95 % CI of auc(pos, neg_) with the frames resampled within class"""
    pos, neg_ = np.asarray(pos, float), np.asarray(neg_, float)
    if len(pos) < 2 or len(neg_) < 2:
        return math.nan, math.nan
    v = [auc(rng.choice(pos, len(pos)), rng.choice(neg_, len(neg_))) for _ in range(n)]
    return float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))


def pct(v, R):
    R = np.asarray(R, float)
    return 100.0 * (np.mean(R < v) + 0.5 * np.mean(R == v))


def fmt(v, d=2):
    return '-' if v is None or (isinstance(v, float) and not math.isfinite(v)) else f'{v:.{d}f}'


def ci(a, lo, hi):
    return f'{fmt(a, 2)} [{fmt(lo, 2)}, {fmt(hi, 2)}]'


def band_of(iso):
    for name, lo, hi in BANDS:
        if lo <= iso < hi:
            return name
    return '?'


# ---------------------------------------------------------------- data
def load_eye():
    own = {}
    for r in csv.DictReader(open(RATINGS)):  # last row per file wins
        own[r['file']] = (r['grade'] or r['rating'], r['tags'])
    rows = json.load(open(D + 'sparrow-eye-algos/eye.json'))['rows']
    out = []
    for r in rows:
        g, t = own.get(r['name'], ('', ''))
        if g in ('sharp', 'slight') and 'nosubject' not in t:
            r = dict(r, grade=g, tags=t, motion='motion' in t, iso_band=band_of(r['iso']))
            x0, y0, x1, y1 = r['box_used']
            r['box_px'] = max(x1 - x0, y1 - y0)
            out.append(r)
    return out


def load_ref():
    peak = json.load(open(D + 'sparrow-eye-algos/peak.json'))['rows']
    st = json.load(open(D + 'sparrow-eye-algos/stack.json'))['rows']
    lab = json.load(open(LABELS))['x0_bl_rel']['stacks']
    pk = {int(k): v['frames'] for k, v in lab.items()}
    for r in st:
        r['iso_band'] = band_of(r['iso'])
        P = pk.get(r['stack'])
        r['role'] = None if not P else 'peak' if r['i'] in P else 'after' if r['i'] >= max(P) + 4 else None
    for r in peak:
        r['iso_band'] = band_of(r['iso'])
    return peak, st


def load_eagle():
    """eagle's per-frame u (blur octaves, larger = blurrier) and level of the eye frames (two-pass Box Edges arm), parsed from
    eye_frames.md: {frame: dict(be, cut, es, a0 (u or None), lv (be, cut, es, a0 level index or None), iso, box)}"""
    out = {}
    for ln in open(EAGLE_FRAMES):
        if '(eye)' not in ln:
            continue
        c = [x.strip() for x in ln.strip().strip('|').split('|')]
        name = c[0].split()[0]

        def u(s):
            try:
                return float(s)
            except ValueError:
                return None

        lv = [LV.get(x.strip()) for x in c[15].split('/')[:4]]
        out[name] = dict(be=u(c[9]), cut=u(c[10]), es=u(c[11]), a0=u(c[12]), lv=lv, iso=float(c[1]), box=float(c[2]))
    return out


# ---------------------------------------------------------------- per-algorithm summary
def eye_stats(vals, eye, rng):
    """AUC (all / no motion) with CI, split AUCs, coverage; vals: per eye frame value or None"""
    res = {}
    ok = [i for i, v in enumerate(vals) if v is not None]
    res['cov'] = len(ok)

    def a(idx):
        p = [vals[i] for i in idx if eye[i]['grade'] == 'sharp']
        n = [vals[i] for i in idx if eye[i]['grade'] == 'slight']
        return p, n

    p, n = a(ok)
    res['auc'], (res['lo'], res['hi']) = auc(p, n), boot_auc(p, n, rng)
    res['n_sharp'], res['n_slight'] = len(p), len(n)
    idx = [i for i in ok if not eye[i]['motion']]
    p, n = a(idx)
    res['auc_nm'], (res['lo_nm'], res['hi_nm']) = auc(p, n), boot_auc(p, n, rng)
    res['n_sharp_nm'], res['n_slight_nm'] = len(p), len(n)
    for name, _, _ in BANDS:
        p, n = a([i for i in ok if eye[i]['iso_band'] == name])
        res['auc_' + name] = (auc(p, n), len(p), len(n)) if p and n else None
    for name, f in (('<=256', lambda b: b <= 256), ('>256', lambda b: b > 256)):
        p, n = a([i for i in ok if f(eye[i]['box_px'])])
        res['auc_box' + name] = (auc(p, n), len(p), len(n)) if p and n else None
    return res


def place(vals, eye, ref_in, ref_soft, ref_in_b=None):
    """scale placement of the owner-sharp (and slight) eye values against a reference: median percentile in the in-focus values,
    share of owner-sharp eyes at or above the in-focus floor (10th percentile), share at or below the soft median; ref_*: lists of
    values; ref_in_b: optional dict band -> in-focus values (matched floor)"""
    out = {}
    ri = np.asarray([v for v in ref_in if v is not None], float)
    rs = np.asarray([v for v in ref_soft if v is not None], float)
    out['n_in'], out['n_soft'] = len(ri), len(rs)
    if len(ri) < 3:
        return out
    floor = float(np.percentile(ri, 10))
    smed = float(np.median(rs)) if len(rs) else math.nan
    out['floor'], out['soft_med'] = floor, smed
    for gname in ('sharp', 'slight'):
        v = [(i, vals[i]) for i in range(len(eye)) if eye[i]['grade'] == gname and vals[i] is not None]
        if not v:
            continue
        out[gname] = dict(
            n=len(v),
            med_pct=float(np.median([pct(x, ri) for _, x in v])),
            above=sum(x >= floor for _, x in v),
            soft=sum(x <= smed for _, x in v) if math.isfinite(smed) else None,
        )
    if ref_in_b is not None:
        n_ok = n_tot = 0
        for i in range(len(eye)):
            if eye[i]['grade'] != 'sharp' or vals[i] is None:
                continue
            R = [x for x in ref_in_b.get(eye[i]['iso_band'], []) if x is not None]
            if len(R) >= MIN_REF:
                n_tot += 1
                n_ok += vals[i] >= np.percentile(R, 10)
        out['matched'] = (n_ok, n_tot)
    return out


def stack_auc(peak_by_stack, after_by_stack, rng, n=1000):
    """AUC of the peak frames v the frames 4 or more after the peak, pooled over the stacks, stack bootstrap CI"""
    st = [s for s in peak_by_stack if peak_by_stack[s] and after_by_stack.get(s)]
    if len(st) < 3:
        return math.nan, math.nan, math.nan, len(st)
    allp = np.concatenate([peak_by_stack[s] for s in st])
    alla = np.concatenate([after_by_stack[s] for s in st])
    a = auc(allp, alla)
    bs = []
    for _ in range(n):
        pick = rng.choice(len(st), len(st))
        bs.append(
            auc(
                np.concatenate([peak_by_stack[st[j]] for j in pick]),
                np.concatenate([after_by_stack[st[j]] for j in pick]),
            )
        )
    return a, float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5)), len(st)


def level_stats(vals_lv, eye):
    """native level vs owner level (sharp 0, slight 1): coverage, within one level, owner-sharp read Soft/Very soft (index >= 2)"""
    ok = [i for i, v in enumerate(vals_lv) if v is not None]
    own = lambda i: 0 if eye[i]['grade'] == 'sharp' else 1  # noqa: E731
    sharp = [i for i in ok if eye[i]['grade'] == 'sharp']
    return dict(
        read=len(ok),
        exact=sum(vals_lv[i] == own(i) for i in ok),
        within1=sum(abs(vals_lv[i] - own(i)) <= 1 for i in ok),
        sharp_soft=sum(vals_lv[i] >= 2 for i in sharp),
        sharp_vsoft=sum(vals_lv[i] >= 3 for i in sharp),
        n_sharp=len(sharp),
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--data', default=D + 'sparrow-eye-algos')
    a = ap.parse_args()
    rng = np.random.default_rng(SEED)
    eye = load_eye()
    peak, st = load_ref()
    eg = load_eagle()
    diag = {r['name']: r for r in json.load(open(a.data + '/diag.json'))['rows']}
    print(
        'eye frames',
        len(eye),
        'sharp',
        sum(r['grade'] == 'sharp' for r in eye),
        'slight',
        sum(r['grade'] == 'slight' for r in eye),
        'motion',
        sum(r['motion'] for r in eye),
    )
    print('card peaks', sum(r['kind'] == 'peak' for r in peak), 'controls', sum(r['kind'] == 'control' for r in peak))
    print(
        'stack frames',
        len(st),
        'peak',
        sum(r['role'] == 'peak' for r in st),
        'after',
        sum(r['role'] == 'after' for r in st),
    )
    results, rows_csv = [], []
    for key, name, file, status, orient, get, lvl in algos():
        vals = [get(r) for r in eye]
        es = eye_stats(vals, eye, rng)
        pk_in = [get(r) for r in peak if r['kind'] == 'peak']
        pk_soft = [get(r) for r in peak if r['kind'] == 'control']
        pl1 = place(vals, eye, pk_in, pk_soft)
        s_in = [get(r) for r in st if r['role'] == 'peak']
        s_soft = [get(r) for r in st if r['role'] == 'after']
        by_b = {b: [get(r) for r in st if r['role'] == 'peak' and r['iso_band'] == b] for b, _, _ in BANDS}
        pl2 = place(vals, eye, s_in, s_soft, by_b)
        pbs, abs_ = {}, {}
        for r in st:
            v = get(r)
            if v is None or r['role'] is None:
                continue
            (pbs if r['role'] == 'peak' else abs_).setdefault(r['stack'], []).append(v)
        sa = stack_auc(pbs, abs_, rng)
        cp = [(get(r), r['kind']) for r in peak if get(r) is not None]
        ca = auc([v for v, k in cp if k == 'peak'], [v for v, k in cp if k == 'control'])
        ls = level_stats([lvl(r) for r in eye], eye) if lvl else None
        results.append(
            dict(
                key=key,
                name=name,
                file=file,
                status=status,
                orient=orient,
                eye=es,
                card=pl1,
                stack=pl2,
                card_auc=ca,
                card_n=len(cp),
                stack_auc=sa,
                level=ls,
            )
        )
    # eagle's quoted rows (u: larger = blurrier, so the reading is -u; levels from eye_frames.md, two-pass Box Edges arm)
    names = {r['name']: i for i, r in enumerate(eye)}
    for k, (key, name) in enumerate(
        (
            ('be', 'Box Edges, two-pass (eagle u)'),
            ('cut', 'Spectral Cutoff (eagle u)'),
            ('es', 'Edge Steepness (eagle u)'),
            ('a0', 'v3 level posterior, arm A0 (eagle u)'),
        )
    ):
        vals = [neg(eg[r['name']][key]) if r['name'] in eg else None for r in eye]
        es = eye_stats(vals, eye, rng)
        ls = level_stats([eg[r['name']]['lv'][k] if r['name'] in eg else None for r in eye], eye)
        results.append(
            dict(
                key='eagle_' + key,
                name=name,
                file='magpie-data/eagle-es-role/eye_frames.md (quoted)',
                status='existing row',
                orient='negated (u, octaves)',
                eye=es,
                card={},
                stack={},
                card_auc=math.nan,
                card_n=0,
                stack_auc=(math.nan,) * 4,
                level=ls,
            )
        )
    json.dump(results, open(a.data + '/results.json', 'w'), indent=1, default=float)

    # ---- summary tables
    L = [
        '# Eye-box algorithm table (sparrow, branch sparrow-eye-algos; numbers only, no verdict)',
        '',
        f'Eye set: {len(eye)} frames with a subject (owner grades: {sum(r["grade"] == "sharp" for r in eye)} sharp, {sum(r["grade"] == "slight" for r in eye)} slight, {sum(r["motion"] for r in eye)} slight tagged motion). Score version of the recompute: see eye.json.',
        '',
    ]
    L += [
        '## A. Separation, owner-sharp v owner-slight (AUC, higher = sharper; frame bootstrap 95 % CI)',
        '',
        '| algorithm | file | status | cov /26 | AUC all [CI] | n sharp/slight | AUC no motion [CI] | n | ISO 1600-5000 | ISO 6400-12800 | box <=256 px | box >256 px |',
        '|---|---|---|---|---|---|---|---|---|---|---|---|',
    ]

    def sp(x):
        return '-' if not x else f'{x[0]:.2f} ({x[1]}/{x[2]})'

    for r in results:
        e = r['eye']
        L.append(
            f'| {r["name"]} | {r["file"]} | {r["status"] or "runtime"} | {e["cov"]} | {ci(e["auc"], e["lo"], e["hi"])} | {e["n_sharp"]}/{e["n_slight"]} | {ci(e["auc_nm"], e["lo_nm"], e["hi_nm"])} | {e["n_sharp_nm"]}/{e["n_slight_nm"]} | {sp(e["auc_1600-5000"])} | {sp(e["auc_6400-12800"])} | {sp(e["auc_box<=256"])} | {sp(e["auc_box>256"])} |'
        )
    L += [
        '',
        'Orientation (reading used, higher = sharper): ' + '; '.join(f'{r["name"]}: {r["orient"]}' for r in results),
        '',
    ]
    L += [
        '## B. Scale placement of the eye readings',
        '',
        'Owner-sharp eyes only unless stated. (i) 12 owner in-focus card peaks (soft reference: 4 owner soft controls); (ii) stack-card Burst Octaves peak frames (agent labels; soft reference: frames >= 4 after the peak). floor = 10th percentile of the in-focus values; soft = value at or below the soft-reference median.',
        '',
        '| algorithm | card peak v control AUC (n) | (i) median pct of sharp eyes | (i) sharp eyes >= floor | (i) sharp eyes read soft | (ii) stack AUC peak v after [CI] (stacks) | (ii) median pct | (ii) >= floor | (ii) >= floor, ISO-matched | (ii) read soft | slight eyes median pct (i)/(ii) |',
        '|---|---|---|---|---|---|---|---|---|---|---|',
    ]
    for r in results:
        if not r['card']:
            L.append(f'| {r["name"]} | not run (eagle table has no card readings) | | | | | | | | | |')
            continue
        c, s = r['card'], r['stack']
        cs, ss = c.get('sharp'), s.get('sharp')

        def f(x, k, tot=True):
            return '-' if not x else (f'{x[k]}/{x["n"]}' if k in ('above', 'soft') else fmt(x[k], 0))

        m = s.get('matched')
        sl = (c.get('slight') or {}).get('med_pct'), (s.get('slight') or {}).get('med_pct')
        sa = r['stack_auc']
        L.append(
            f'| {r["name"]} | {fmt(r["card_auc"])} ({r["card_n"]}) | {f(cs, "med_pct")} | {f(cs, "above")} | {f(cs, "soft")} | {ci(sa[0], sa[1], sa[2])} ({sa[3]}) | {f(ss, "med_pct")} | {f(ss, "above")} | {"-" if not m else f"{m[0]}/{m[1]}"} | {f(ss, "soft")} | {fmt(sl[0], 0)} / {fmt(sl[1], 0)} |'
        )
    L += [
        '',
        '## C. Native level, where the algorithm has one (owner: sharp = 0, slight = 1; unsure counts in the Soft slot)',
        '',
        '| algorithm | read | exact | within one level | owner-sharp read Soft / Unsure or lower | owner-sharp read Very soft |',
        '|---|---|---|---|---|---|',
    ]
    for r in results:
        if r['level']:
            v = r['level']
            L.append(
                f'| {r["name"]} | {v["read"]}/26 | {v["exact"]} | {v["within1"]} | {v["sharp_soft"]}/{v["n_sharp"]} | {v["sharp_vsoft"]} |'
            )
    open(a.data + '/summary.md', 'w').write('\n'.join(L) + '\n')

    # ---- csv, one row per algorithm
    with open(a.data + '/summary.csv', 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                'algorithm',
                'file',
                'status',
                'orientation',
                'cov26',
                'auc',
                'lo',
                'hi',
                'n_sharp',
                'n_slight',
                'auc_nomotion',
                'lo_nm',
                'hi_nm',
                'n_sharp_nm',
                'n_slight_nm',
                'auc_iso1600_5000',
                'auc_iso6400_12800',
                'auc_box_le256',
                'auc_box_gt256',
                'card_auc',
                'card_n',
                'card_floor',
                'card_sharp_med_pct',
                'card_sharp_above',
                'card_sharp_soft',
                'stack_auc',
                'stack_lo',
                'stack_hi',
                'stack_n',
                'stack_sharp_med_pct',
                'stack_sharp_above',
                'stack_sharp_matched_above',
                'stack_sharp_matched_n',
                'stack_sharp_soft',
                'level_read',
                'level_exact',
                'level_within1',
                'level_sharp_soft',
                'level_sharp_vsoft',
            ]
        )
        for r in results:
            e, c, s, lv = r['eye'], r['card'], r['stack'], r['level'] or {}
            sp_ = lambda x: '' if not x else f'{x[0]:.3f}'  # noqa: E731
            m = s.get('matched') or ('', '')
            g = lambda d, k: (d.get('sharp') or {}).get(k, '')  # noqa: E731
            w.writerow(
                [
                    r['name'],
                    r['file'],
                    r['status'],
                    r['orient'],
                    e['cov'],
                    e['auc'],
                    e['lo'],
                    e['hi'],
                    e['n_sharp'],
                    e['n_slight'],
                    e['auc_nm'],
                    e['lo_nm'],
                    e['hi_nm'],
                    e['n_sharp_nm'],
                    e['n_slight_nm'],
                    sp_(e['auc_1600-5000']),
                    sp_(e['auc_6400-12800']),
                    sp_(e['auc_box<=256']),
                    sp_(e['auc_box>256']),
                    r['card_auc'],
                    r['card_n'],
                    c.get('floor', ''),
                    g(c, 'med_pct'),
                    g(c, 'above'),
                    g(c, 'soft'),
                    r['stack_auc'][0],
                    r['stack_auc'][1],
                    r['stack_auc'][2],
                    r['stack_auc'][3],
                    g(s, 'med_pct'),
                    g(s, 'above'),
                    m[0],
                    m[1],
                    g(s, 'soft'),
                    lv.get('read', ''),
                    lv.get('exact', ''),
                    lv.get('within1', ''),
                    lv.get('sharp_soft', ''),
                    lv.get('sharp_vsoft', ''),
                ]
            )

    # ---- per-frame eye table (owner grades: magpie-data only)
    A = algos()
    with open(a.data + '/eye_frames.csv', 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['frame', 'iso', 'box_px', 'grade', 'tags'] + [x[0] for x in A])
        for r in eye:
            w.writerow(
                [r['name'], r['iso'], r['box_px'], r['grade'], r['tags']] + [get_(r) for get_ in (x[5] for x in A)]
            )

    # ---- diag table (owner verdicts, acceptance only): value and percentile among the 12 card in-focus peaks
    ref = {
        x[0]: np.asarray([v for v in (x[5](r) for r in peak if r['kind'] == 'peak') if v is not None], float) for x in A
    }
    D2 = [
        '# Diag frames (owner verdicts; acceptance only, nothing fitted): value (percentile among the 12 owner in-focus card peaks)',
        '',
        '| case | frame | expected | ' + ' | '.join(x[0] for x in A) + ' | fusion level |',
        '|---|---|---|' + '---|' * (len(A) + 1),
    ]
    dcsv = [['case', 'frame', 'algo', 'value', 'pct_card_peaks']]
    for case, fr, exp in DIAG:
        r = diag.get(fr)
        if r is None:
            D2.append(f'| {case} | {fr} | MISSING (FAIL) |')
            continue
        cells = []
        for x in A:
            v = x[5](r)
            p = None if v is None or len(ref[x[0]]) < 3 else pct(v, ref[x[0]])
            cells.append('-' if v is None else f'{v:.3g} ({fmt(p, 0)})')
            dcsv.append([case, fr, x[0], '' if v is None else v, '' if p is None else p])
        D2.append(
            f'| {case} | {fr[4:8]} | {exp} | ' + ' | '.join(cells) + f' | {(r.get("fusion") or {}).get("level", "-")} |'
        )
    open(a.data + '/diag_table.md', 'w').write('\n'.join(D2) + '\n')
    csv.writer(open(a.data + '/diag_table.csv', 'w', newline='')).writerows(dcsv)

    # ---- sanity: one frame's raw value per algorithm
    fr0 = next(r for r in eye if r['name'] == 'R52_0044.CR3')
    S = ['sanity check, R52_0044.CR3 (eye box), raw value per algorithm:'] + [
        f'  {x[0]:6s} {x[1]}: {x[5](fr0)}' for x in A
    ]
    open(a.data + '/sanity.txt', 'w').write('\n'.join(S) + '\n')
    print('\n'.join(S))
    print('names', len(names))


if __name__ == '__main__':
    main()
