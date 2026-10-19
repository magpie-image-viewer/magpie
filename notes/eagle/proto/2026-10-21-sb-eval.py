#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-21). Sharpness bias, pass 3: the score on EDGE + TEXTURE tiles against merged14n.
"""The sharpness-biased Fusion Score (notes/eagle/2026-10-21-sharpness-bias.md) against merged14n on the 5ar / 5ax harness
(2026-10-19-m14-eval.py: terms T8+td, 1/sqrt(pairs per burst) row weights, stage A and B refit, leave one scene out on H, C, P, R;
V1 / V2 scored with the all-rows fit; the JPEG box below ISO 1600 = merged14n's sn_ref < 1.70 on every pair, 5ax).

Sharpness-biased readings (pass 2, 2026-10-21-sb-readings.py; every one is read on the EDGE + TEXTURE tiles of the target, the
FLAT, DEFOCUS, COARSE and SAT tiles are rejected). Each box term is moved by the change the class mask makes through one code path,
so the control (mask = the whole box) reproduces the shipped value exactly:
  fa_p       logit p' = logit p + logit p_foc - logit p_full      (subject-mode mask features through the box contrast model)
  fa_tile75  t' = t + t_foc - t_full                              (Box Edges tile q75 with the Diffraction Correction)
  es_n50     n' = n x n_foc / n_full                              (subject-mode es_n50)
  x_E        x' = x + x_foc - x_whole                             (RAW Edge Width with the core re-chosen inside EDGE + TEXTURE)
  tdf, tdm   the Detail SNR inside EDGE + TEXTURE (absolute; as the push-pull F arm)
On the JPEG box (below sn_ref 1.70) the box terms take the same moves measured on the JPEG grey of the region.

"Not in focus here" (state per frame, from the class counts inside the target; n = target tiles, n_ET = EDGE + TEXTURE tiles):
  k(n) = max(N_ABS, n p0 + 3.1 sqrt(n p0) + 1)   the 99.9 % quantile of the EDGE + TEXTURE count that noise alone gives (p0 =
                                                 P0_FALSE, the per-tile false-detection rate of the class map on pure noise)
  focus   n_ET >= k(n): the biased readings
  nif     n_ET < k(n) and n_DEFOCUS >= k(n): the target shows proven blur and no in-focus content: ranked on its whole-target
          readings, its level capped (S <= NIF_CAP: soft at best)
  noev    neither: no evidence either way, the whole-target readings, no cap (the Empty Target rule decides emptiness)

Labels: the owner's pair picks (HUMAN, scratch copies); the near-miss grades N and the local part of the 854 set G (HUMAN; G revived
as supplementary labels, owner 2026-10-20); the owner's level words on stack 9641-9670 (HUMAN); u_geo (a geometric through-focus fit
to the owner's picks: HUMAN-derived). The subject masks are a detector's (a model, not a label).

usage: sb-eval.py --what pairs|abs|crow|backfocus  (see main for the paths)"""

import argparse
import csv
import importlib.util
import json
import math
import os
import sys
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
os.environ.setdefault('M14_WEIGHT', 'sqrt')
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


E = _load('m14eval', os.path.join(HERE, '2026-10-19-m14-eval.py'))
L = E.L
from field import merged  # noqa: E402

BASE = list(E.TERM_SETS['T8+td'])
N_ABS = 4  # tiles: the smallest in-focus evidence (pp-lib MIN_TILES)
P0_FALSE = 0.01  # per-tile false EDGE + TEXTURE rate on pure noise (measured 0.4-0.9 %, 5az; rounded up)
NIF_CAP = 44.9  # S cap of a "not in focus here" target: at most soft
NIF_MODE = os.environ.get('SB_NIF', 'abs')
ARM = dict(
    box=False, xe=False, td=False, cut=False, nif=None, roi=False, bias=False, nf=False
)  # what the current arm replaces
_orig_inputs = L.inputs
_orig_extra = E.extra_of


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


def _logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def nif_state(sb):
    """'focus' / 'nif' / 'noev' of a frame's class counts (module docstring). NIF_MODE 'abs' (default): the in-focus count is n_et3
    (EDGE + TEXTURE tiles not proven 3 px or wider) and the blur evidence n_blur3 (detected tiles proven 3 px or wider); 'rel': the
    class counts (EDGE + TEXTURE against DEFOCUS, whose width rule is relative to the target's sharpest content)"""
    if not sb or 'error' in sb:
        return 'none'
    n = sum(_f(sb.get('n_' + c)) for c in ('flat', 'defocus', 'coarse', 'edge', 'texture', 'sat'))
    if not n > 0:
        return 'none'
    k = max(N_ABS, n * P0_FALSE + 3.1 * math.sqrt(n * P0_FALSE) + 1)
    if NIF_MODE == 'abs' and 'n_et3' in sb:
        good, bad = sb['n_et3'], sb['n_blur3']
    else:
        good, bad = sb['n_edge'] + sb['n_texture'], sb['n_defocus']
    if good >= k:
        return 'focus'
    if bad >= k:
        return 'nif'
    return 'noev'


def moved_box(v, tgt, ref, pre, key, suf):
    """a shipped box term v moved by the change from the reference set (the whole box, ref[...'_full']) to the target set
    (tgt[..._suf]) through one code path (module docstring); v when either cannot be read"""
    if v is None or not math.isfinite(_f(v)):
        return v
    v = float(v)
    name = dict(fa_p='fap_', fa_tile75='t75c_', es_n50='n50_')[key]
    t, r = _f(tgt.get(pre + name + suf)), _f(ref.get(pre + name + 'full'))
    if not (math.isfinite(t) and math.isfinite(r)):
        return v
    if key == 'fa_p':
        return 1.0 / (1.0 + math.exp(-(_logit(v) + _logit(t) - _logit(r))))
    if key == 'fa_tile75':
        return v + t - r
    return v * t / r if r > 0 else v


def sb_of(fr):
    """the class-map readings that set the frame's state: the Subject ROI's in an ROI arm, else the AF box's / crop's"""
    return fr.get('sbr') if ARM['roi'] else fr.get('sb')


def targets(fr):
    """(target readings, target suffix, reference readings) of the current arm, or None when the arm leaves the frame as shipped.
    Not ROI: EDGE + TEXTURE of the box against the whole box. ROI: the ROI's EDGE + TEXTURE (bias) or the whole ROI (merged14n on the
    ROI) against the whole box"""
    sb = fr.get('sb')
    if sb is None or 'error' in sb:
        return None
    if ARM['roi']:
        t = fr.get('sbr')
        if t is None or 'error' in t:
            return None
        if ARM['bias'] and nif_state(t) != 'focus':
            t, suf = t, 'full'  # no in-focus evidence inside the mask: the whole ROI
            return t, suf, sb
        return t, ('foc' if ARM['bias'] else 'full'), sb
    if not ARM['bias'] or nif_state(sb) != 'focus':
        return None
    return sb, ('nf' if ARM['nf'] else 'foc'), sb


def inputs_sb(fr, src='raw'):
    """L.inputs with the current arm's readings (module docstring)"""
    tr = targets(fr)
    if tr is not None and ARM['box'] and src == 'jpg' and fr.get('jpg'):
        tgt, suf, ref = tr
        j = dict(fr['jpg'])
        for k in ('fa_p', 'fa_tile75', 'es_n50'):
            j[k] = moved_box(j.get(k), tgt, ref, 'j', k, suf)
        fr = dict(fr, jpg=j)
    d = _orig_inputs(fr, src)
    if d is None or tr is None:
        return d
    tgt, suf, ref = tr
    if ARM['box'] and src == 'raw':
        for k in ('fa_p', 'fa_tile75', 'es_n50'):
            d[k] = moved_box(d.get(k), tgt, ref, '', k, suf)
    if ARM['xe'] and math.isfinite(_f(d.get('x_E'))):
        xt = _f(tgt.get({'foc': 'xF', 'nf': 'xNF'}.get(suf, 'xR')))
        xw = _f(ref.get('x_E_whole'))
        if math.isfinite(xt) and math.isfinite(xw):
            d['x_E'] = d['x_E'] + xt - xw
    return d


def extra_sb(k, fr):
    out = _orig_extra(k, fr)
    sb = sb_of(fr)
    tr = targets(fr)
    if ARM['td'] and tr is not None:
        tgt, suf, _ref = tr
        for nm in ('tdf', 'tdm'):
            v, ship = _f(tgt.get(nm + {'foc': 'F', 'nf': 'NF'}.get(suf, 'R'))), out.get(nm)
            if math.isfinite(v) and ship is not None and math.isfinite(ship):
                out[nm] = v
    if ARM['cut']:
        v = _f((sb or {}).get('cutF'))
        out['cutF'] = math.log2(v) if math.isfinite(v) and v > 0 else math.nan
    return out


L.inputs = inputs_sb
E.extra_of = extra_sb

ARMS = {  # name: (terms, the ARM switches)
    'm14n': (BASE, {}),
    'SB': (BASE, dict(box=True, xe=True, td=True, nif='cap', bias=True)),
    'SB-nocap': (BASE, dict(box=True, xe=True, td=True, bias=True)),
    'SB-box': (BASE, dict(box=True, nif='cap', bias=True)),
    'SB-xe': (BASE, dict(xe=True, nif='cap', bias=True)),
    'SB-td': (BASE, dict(td=True, nif='cap', bias=True)),
    'SB+cutF': (BASE + ['cutF', 'Lx_cutF'], dict(box=True, xe=True, td=True, cut=True, nif='cap', bias=True)),
    'SB-NF': (BASE, dict(box=True, xe=True, td=True, bias=True, nf=True)),
    'SB-NFbox': (BASE, dict(box=True, xe=True, bias=True, nf=True)),
    'm14n-ROI': (BASE, dict(box=True, xe=True, td=True, roi=True)),
    'SB-ROI': (BASE, dict(box=True, xe=True, td=True, nif='cap', roi=True, bias=True)),
}


def set_arm(sw):
    for k in ARM:
        ARM[k] = False if k != 'nif' else None
    ARM.update(sw)


def levels_burst(frames, names, src, w, b):
    """per scored frame of one burst: (index, u_hat, e, S, level, state) under the current arm, with the NIF cap"""
    B = L.Burst(frames, names, src, E.extra_of)
    if not B.n:
        return []
    uh, _ua, e, S, lv, capped = B.levels(w, b)
    out = []
    for j, k in enumerate(B.idx):
        st = nif_state(sb_of(frames[k]))
        s = float(S[j])
        if ARM['nif'] == 'cap' and st == 'nif':
            s = min(s, NIF_CAP)
        lvl = int(merged.level_index(np.array([s]), np.array([capped[j]]))[0])
        out.append((k, float(uh[j]), float(e[j]), s, lvl, st))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------------------------------------------------
def attach(cache, sbjson, key='sb'):
    n = 0
    for ck, e in cache.items():
        for fr, r in zip(e['frames'], (sbjson.get(ck) or [])):
            if r and 'error' not in r:
                fr[key] = r
                n += 1
    return n


def pair_data(a, scores, sbfile, roifile=None):
    ns = argparse.Namespace(
        scores=scores,
        prune=None,
        picks_dir=a.picks_dir,
        live=a.live,
        frames_u=a.frames_u,
        rate_set=a.rate_set,
        ugeo=a.ugeo,
    )
    D = E.Data(ns)
    n = attach(D.cache, json.load(open(sbfile)))
    nr = attach(D.cache, json.load(open(roifile)), 'sbr') if roifile else 0
    return D, n, nr


def arm_fit(D, lab):
    names, sw = ARMS[lab]
    set_arm(sw)
    arm = E.Arm(D, names, E.src_rule(1600, 'jpg'))
    U, S, fit, W = arm.loso()
    return arm, U, S, fit, W


# ---------------------------------------------------------------------------------------------------------------------
# pairs (task 3)
# ---------------------------------------------------------------------------------------------------------------------
GROUPS = (
    ('all fit sets', lambda r: r['set'] in E.FIT_SETS),
    ('H', lambda r: r['set'] == 'H'),
    ('C', lambda r: r['set'] == 'C'),
    ('P', lambda r: r['set'] == 'P'),
    ('R', lambda r: r['set'] == 'R'),
    ('V (held out)', lambda r: r['set'] in ('V1', 'V2')),
    ('fit ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] in E.FIT_SETS),
    ('fit ISO 1600-5000', lambda r: 1600 <= r['iso'] < 6400 and r['set'] in E.FIT_SETS),
    ('fit ISO >= 6400', lambda r: r['iso'] >= 6400 and r['set'] in E.FIT_SETS),
    ('V ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] in ('V1', 'V2')),
    ('V ISO 1600-5000', lambda r: 1600 <= r['iso'] < 6400 and r['set'] in ('V1', 'V2')),
    ('V ISO >= 6400', lambda r: r['iso'] >= 6400 and r['set'] in ('V1', 'V2')),
)


def pairs_study(a, say):
    blocks = [
        ('judged crops', a.scores_cr, a.sb_cr, None, a.arms.split(','), 'm14n'),
        ('camera AF box', a.scores_af, a.sb_af, None, a.arms.split(','), 'm14n'),
    ]
    if a.roi_arms:
        blocks.append(
            (
                'Subject ROI inside the AF-box window',
                a.scores_af,
                a.sb_af,
                a.sb_af_roi,
                a.roi_arms.split(','),
                'm14n-ROI',
            )
        )
    if a.only_block:
        blocks = [b for b in blocks if b[0].startswith(a.only_block)]
    for tag, scores, sbf, roif, arms, ref in blocks:
        D, n, nr = pair_data(a, scores, sbf, roif)
        st = Counter(
            nif_state(fr.get('sbr' if roif else 'sb')) for e in D.cache.values() for fr in e['frames'] if fr.get('raw')
        )
        say(f'\n## Pairs, {tag}: {len(D.recs)} pairs; frames with readings {n} (ROI {nr}); states {dict(st)}')
        U = {}
        for lab in arms:
            _arm, U[lab], _S, fit, _W = arm_fit(D, lab)
            say(f'- {lab} all-rows stage A: ' + ', '.join(f'{nm} {v:+.2f}' for nm, v in zip(ARMS[lab][0], fit[0])))
            say(f'  stage B: ' + ', '.join(f'{v:+.4f}' for v in fit[1]))
        vv = {k: E.verdicts(D.recs, u) for k, u in U.items()}
        say(f'\n### In-burst agreement %, held out; burst bootstrap; paired against {ref}')
        E.table(D, vv, ref, say, groups=GROUPS)
        say(f'\n### Scene bootstrap, paired differences against {ref} (95 % CI)')
        sc = np.array([r['scene'] for r in D.recs])
        for g, f in GROUPS:
            m = np.array([f(r) for r in D.recs])
            if not m.any():
                continue
            cells = []
            for k in arms:
                if k == ref:
                    continue
                c = L.boot(sc[m], vv[k][m], vv[ref][m])
                cells.append(f'{k} {L.fmt(c, True)}')
            say(f'- {g}: ' + '; '.join(cells))
    set_arm({})


# ---------------------------------------------------------------------------------------------------------------------
# absolute level (tasks 1, 2, 5)
# ---------------------------------------------------------------------------------------------------------------------
GRADE = dict(sharp=0, slight=1, soft=2, verysoft=3)
FAMILY = {'100EOSR5': 'park1', '101EOSR5': 'park1', 'park30sep': 'park30sep', 'cam0929-card1': 'cam0929-card1'}


def r_scene_index(D):
    """(shoot family, frame name) -> scenes of the fit-set windows that hold the frame (R keys name park1's camera folder)"""
    idx = defaultdict(set)
    for ck, e in D.cache.items():
        sname, key, _ = ck.split('|')
        if sname not in E.FIT_SETS:
            continue
        folder = key.split('/')[0]
        fam = FAMILY.get(folder, folder) if sname == 'R' else ('card-' + folder if sname == 'C' else sname + folder)
        for n in e['names']:
            idx[(fam, n)].add(D.scene_ck[ck])
    return idx


def burst_family(dirname):
    return {'crow': 'card-101EOSR5', 'stack9641': 'card-100EOSR5'}.get(dirname, FAMILY.get(dirname, dirname))


class Fits:
    """held-out fits of one arm for frames outside the pair sets: a burst that shares frames with fit-set windows is scored with a
    fit that leaves all their scenes out; any other burst with the all-rows fit"""

    def __init__(self, D, lab):
        self.D, self.lab = D, lab
        self.arm, _U, _S, self.fit, self.W = arm_fit(D, lab)
        self.memo = {}
        self.fit_recs = [r for r in D.recs if r['set'] in E.FIT_SETS]
        self.fit_cks = [ck for ck in D.cache if ck.split('|')[0] in E.FIT_SETS]

    def wb(self, scenes):
        if not scenes:
            return self.fit[0], self.fit[1], 'all'
        key = frozenset(scenes)
        if len(key) == 1 and next(iter(key)) in self.W:
            w, b = self.W[next(iter(key))]
            return w, b, 'loso'
        if key not in self.memo:
            set_arm(ARMS[self.lab][1])
            tr = [r for r in self.fit_recs if r['scene'] not in key]
            w, b, _ = self.arm.fit(tr, [ck for ck in self.fit_cks if self.D.scene_ck[ck] not in key])
            self.memo[key] = (w, b)
        return self.memo[key] + ('loso',)


def score_new(cache, lab, fits, idx, weights='fit'):
    """{(dir, name): (S, level, e, state, fit kind, iso)} of every scored frame of the new bursts, under arm lab; weights 'ship' uses
    the shipped merged14n weights (the arm's readings, no refit)"""
    names, sw = ARMS[lab]
    out = {}
    for ck, e in cache.items():
        d = ck.split('|')[1]
        fam = burst_family(d)
        scenes = set()
        for n in e['names']:
            scenes |= idx.get((fam, n), set())
        if weights == 'ship':
            w, b, kind = L.SHIP_W, L.SHIP_B, 'ship'
            nm = L.SHIP_NAMES
        else:
            w, b, kind = fits.wb(scenes)
            nm = names
        set_arm(sw)
        src = 'jpg' if (e['iso'] is not None and 0 <= e['iso'] < 1600) else 'raw'
        for k, uh, ee, s, lv, st in levels_burst(e['frames'], nm, src, w, b):
            out[(d, e['names'][k])] = (s, lv, ee, st, kind, e['iso'], uh)
    set_arm({})
    return out


def auc(pos, neg):
    return E.auc(np.asarray(pos, float), np.asarray(neg, float))


def graded_rows(a):
    """the owner's grades (HUMAN) of local frames: G (854 set, local part), N (near-miss), W (stack words) -> list of dict(src, dir,
    name, burst, grade)"""
    rows = []
    for src, fn in (('N', a.n_csv), ('G', a.g_csv)):
        for r in csv.DictReader(open(fn)):
            p = r['path']
            if '/run/media/' in p:
                continue
            d = os.path.basename(os.path.dirname(p))
            if not os.path.isfile(
                p
            ):  # local frames only, by the full path (names repeat across shoots); a park1 frame may sit in
                q = os.path.join(a.val_b033, os.path.basename(p))  # the validation copy of its burst (same shoot)
                if '/park1/' in p and os.path.isfile(q):
                    d = 'park1-b033'
                else:
                    continue
            rows.append(dict(src=src, dir=d, name=os.path.basename(p), burst=src + ':' + r['burst'], grade=r['grade']))
    words = dict(
        R52_9655='sharp', R52_9656='sharp', R52_9654='slight', R52_9657='soft', R52_9653='verysoft', R52_9658='verysoft'
    )
    for n, g in words.items():
        rows.append(dict(src='W', dir='stack9641', name=n + '.CR3', burst='W:stack9641', grade=g))
    return rows


def abs_metrics(rows, sc, say, label):
    """AUC sharp vs rest of S, level accuracy (grade -> level index), owner-sharp at soft / very soft, per label source"""
    res = {}
    for src in ('N', 'G', 'N+G', 'W'):
        rs = [r for r in rows if (r['src'] in src.split('+')) and (r['dir'], r['name']) in sc]
        if not rs:
            continue
        S = np.array([sc[(r['dir'], r['name'])][0] for r in rs])
        lv = np.array([sc[(r['dir'], r['name'])][1] for r in rs])
        g = np.array([GRADE[r['grade']] for r in rs])
        sharp = g == 0
        res[src] = dict(
            n=len(rs),
            n_sharp=int(sharp.sum()),
            auc=auc(S[sharp], S[~sharp]),
            acc=float(np.mean(lv == g)),
            within1=float(np.mean(np.abs(lv - g) <= 1)),
            sharp_soft=int(np.sum(sharp & (lv >= 2))),
            sharp_vsoft=int(np.sum(sharp & (lv == 3))),
            rest_sharp=int(np.sum(~sharp & (lv == 0))),
            bursts=[r['burst'] for r in rs],
            S=S,
            lv=lv,
            g=g,
        )
    return res


def boot_abs(m0, m1, draws=2000, seed=3):
    """burst bootstrap of the paired differences (arm 1 - arm 0) of AUC, accuracy, and the owner-sharp share at soft or below"""
    b = np.array(m0['bursts'])
    ub = np.unique(b)
    rng = np.random.default_rng(seed)
    out = defaultdict(list)
    for _ in range(draws):
        pick = rng.choice(ub, len(ub))
        ix = np.concatenate([np.flatnonzero(b == u) for u in pick])
        g = m0['g'][ix]
        sh = g == 0
        if sh.sum() == 0 or (~sh).sum() == 0:
            continue
        for k, m in (('0', m0), ('1', m1)):
            out['auc' + k].append(auc(m['S'][ix][sh], m['S'][ix][~sh]))
            out['acc' + k].append(np.mean(m['lv'][ix] == g))
            out['soft' + k].append(np.mean(m['lv'][ix][sh] >= 2))
    r = {}
    for k in ('auc', 'acc', 'soft'):
        d = np.array(out[k + '1']) - np.array(out[k + '0'])
        r[k] = (float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5)))
    return r


def abs_study(a, say):
    roi = a.target == 'roi'
    D, n, _ = pair_data(a, a.scores_af, a.sb_af, a.sb_af_roi if roi else None)
    idx = r_scene_index(D)
    cache = json.load(open(a.scores_new))
    sbn = json.load(open(a.sb_new))
    n2 = attach(cache, sbn)
    if roi:
        say(f'Subject ROI target: new frames with an ROI reading {attach(cache, json.load(open(a.sb_new_roi)), "sbr")}')
    st = Counter(nif_state(fr.get('sb')) for e in cache.values() for fr in e['frames'] if fr.get('raw'))
    say(f'new bursts {len(cache)}, frames with readings {n2}; states {dict(st)}')
    # runtime parity: the harness on shipped weights and shipped readings vs the af_field table (merged14n)
    import pandas as pd

    tab = pd.read_csv(a.frames_csv, low_memory=False)
    rt = {(r.dir, r.file): (r.mg_p, r.mg_level) for r in tab.itertuples() if isinstance(r.mg_level, str)}
    rows = graded_rows(a)
    arms = a.arms.split(',')
    SC = {}
    fits = {}
    for lab in arms:
        fits[lab] = Fits(D, lab)
        SC[(lab, 'fit')] = score_new(cache, lab, fits[lab], idx, 'fit')
        SC[(lab, 'ship')] = score_new(cache, lab, fits[lab], idx, 'ship')
    shipped = SC[('m14n', 'ship')]
    both = [k for k in shipped if k in rt and math.isfinite(rt[k][0])]
    dS = np.array([abs(shipped[k][0] - 100 * rt[k][0]) for k in both])
    lvn = {'sharp': 0, 'likely': 1, 'soft': 2, 'verysoft': 3}
    mis = sum(lvn.get(rt[k][1], -1) != shipped[k][1] for k in both)
    say(
        f'runtime parity (harness, shipped weights and readings, vs af_field merged14n): {len(both)} frames, max |dS| {dS.max():.3g}, '
        f'median {np.median(dS):.3g}, level mismatches {mis}'
    )
    # the crow
    say('\n## R52_0501 and its burst (card 2026-10-16, 101EOSR5 R52_0491-0517, ISO 2500), camera AF box')
    crow = sorted(k for k in shipped if k[0] == 'crow')
    hdr = ' | '.join(f'{lab} {w}' for lab in arms for w in ('ship', 'fit'))
    say(f'| frame | {hdr} |')
    say('|---' * (1 + 2 * len(arms)) + '|')
    LV = 'S L s v'.split()
    for k in crow:
        cells = []
        for lab in arms:
            for w in ('ship', 'fit'):
                v = SC[(lab, w)].get(k)
                cells.append('-' if v is None else f'{v[0]:.1f} {LV[v[1]]}' + ('' if v[3] == 'focus' else f' ({v[3]})'))
        say(f'| {k[1]} | ' + ' | '.join(cells) + ' |')
    say(f'fit kinds for the crow burst: ' + ', '.join(f'{lab} {SC[(lab, "fit")][crow[0]][4]}' for lab in arms))
    # the graded frames
    say('\n## Absolute level against the owner (HUMAN grades: N near-miss, G 854 local part, W stack words)')
    say('Level accuracy: grade sharp / slight / soft / very soft against the level sharp / likely / soft / very soft.')
    say(
        '| arm | weights | set | frames (sharp) | AUC sharp vs rest | level acc | within 1 | owner-sharp at soft or below | at very soft | owner-not-sharp at sharp |'
    )
    say('|---|---|---|---|---|---|---|---|---|---|')
    M = {}
    for lab in arms:
        for w in ('ship', 'fit'):
            M[(lab, w)] = abs_metrics(rows, SC[(lab, w)], say, lab)
            for src, m in M[(lab, w)].items():
                say(
                    f'| {lab} | {w} | {src} | {m["n"]} ({m["n_sharp"]}) | {m["auc"]:.3f} | {100 * m["acc"]:.1f} | {100 * m["within1"]:.1f} | '
                    f'{m["sharp_soft"]} | {m["sharp_vsoft"]} | {m["rest_sharp"]} |'
                )
    say('\nPaired differences (same weights kind), burst bootstrap 95 % CI, N+G:')
    pairs_ = [(lab, 'm14n') for lab in arms if lab != 'm14n'] + (
        [('SB-ROI', 'm14n-ROI')] if 'SB-ROI' in arms and 'm14n-ROI' in arms else []
    )
    for lab, ref in pairs_:
        for w in ('ship', 'fit'):
            m0, m1 = M[(ref, w)].get('N+G'), M[(lab, w)].get('N+G')
            if not m0 or not m1 or m0['n'] != m1['n']:
                continue
            ci = boot_abs(m0, m1)
            say(
                f'- {lab} - {ref}, {w}: AUC {m1["auc"] - m0["auc"]:+.3f} [{ci["auc"][0]:+.3f}, {ci["auc"][1]:+.3f}]; accuracy '
                f'{100 * (m1["acc"] - m0["acc"]):+.1f} [{100 * ci["acc"][0]:+.1f}, {100 * ci["acc"][1]:+.1f}]; owner-sharp at soft or below '
                f'{100 * (np.mean(m1["lv"][m1["g"] == 0] >= 2) - np.mean(m0["lv"][m0["g"] == 0] >= 2)):+.1f} pts '
                f'[{100 * ci["soft"][0]:+.1f}, {100 * ci["soft"][1]:+.1f}]'
            )
    # W detail
    say('\nStack words W (HUMAN), per frame: grade, then S / level per arm (fit weights)')
    for n in ('R52_9653', 'R52_9654', 'R52_9655', 'R52_9656', 'R52_9657', 'R52_9658'):
        k = ('stack9641', n + '.CR3')
        g = [r['grade'] for r in rows if r['src'] == 'W' and r['name'] == n + '.CR3'][0]
        cells = [
            f'{lab} '
            + ('-' if k not in SC[(lab, "fit")] else f'{SC[(lab, "fit")][k][0]:.1f} {LV[SC[(lab, "fit")][k][1]]}')
            for lab in arms
        ]
        say(f'- {n} ({g}): ' + '; '.join(cells))
    # the owner-sharp frames that move
    A0, A1 = ('m14n-ROI', 'SB-ROI') if 'SB-ROI' in arms else ('m14n', 'SB')
    say(f'\nOwner-sharp frames (N + G) whose level changes, {A0} fit -> {A1} fit:')
    ch = Counter()
    for r in rows:
        if r['grade'] != 'sharp' or r['src'] == 'W':
            continue
        k = (r['dir'], r['name'])
        if k in SC[(A0, 'fit')] and k in SC[(A1, 'fit')]:
            ch[(SC[(A0, 'fit')][k][1], SC[(A1, 'fit')][k][1])] += 1
    say('- ' + ', '.join(f'{LV[x]}->{LV[y]}: {c}' for (x, y), c in sorted(ch.items())))
    # level shares on the local park frames
    say('\n## Level shares on the local park frames (sharp / likely / soft / very soft %)')
    park = {'100EOSR5', '101EOSR5', 'park30sep'}
    for lab in arms:
        for w in ('ship', 'fit'):
            lv = np.array([v[1] for k, v in SC[(lab, w)].items() if k[0] in park])
            iso = np.array([v[5] for k, v in SC[(lab, w)].items() if k[0] in park], float)
            for band, m in (
                ('all', np.ones(len(lv), bool)),
                ('<1600', iso < 1600),
                ('1600-5000', (iso >= 1600) & (iso < 6400)),
                ('>=6400', iso >= 6400),
            ):
                c = np.bincount(lv[m], minlength=4)
                say(f'- {lab} {w} {band}: n {m.sum()}: ' + ' / '.join(f'{100 * x / max(m.sum(), 1):.1f}' for x in c))
    json.dump(
        {f'{k[0]}|{k[1]}': {f'{d}|{n}': v for (d, n), v in s.items()} for k, s in SC.items()},
        open(a.out + '.scores.json', 'w'),
    )


# ---------------------------------------------------------------------------------------------------------------------
# reading shifts of one frame (task 1)
# ---------------------------------------------------------------------------------------------------------------------
def crow_detail(a, say):
    cache = json.load(open(a.scores_new))
    attach(cache, json.load(open(a.sb_new)))
    ck = [k for k in cache if k.split('|')[1] == 'crow'][0]
    e = cache[ck]
    k = e['names'].index('R52_0501.CR3')
    fr = e['frames'][k]
    sb = fr['sb']
    say(
        f'class counts: '
        + ', '.join(f'{c} {sb["n_" + c]}' for c in ('flat', 'defocus', 'coarse', 'edge', 'texture', 'sat', 'outside'))
    )
    say(
        f'state {nif_state(sb)}; push-pull yPP {sb["yPP"]:.3f} (edge share {sb["aE"]:.2f}); yE {sb["yE"]:.3f}, yT {sb["yT"]:.3f}, yD {sb["yD"]:.3f}'
    )
    for lab in ('m14n', 'SB'):
        set_arm(ARMS[lab][1])
        d = L.inputs(fr, 'raw')
        x = E.extra_of(k, fr)
        z = [merged._z(d.get(kk), med, mu, sd) for kk, med, mu, sd in merged.MAIN['z']]
        Ln = merged.noise_term(d)
        b = L.SHIP_B
        u_one = b[0] + b[1] * Ln + b[3] * z[1] + b[4] * z[2]  # the frame scored alone (C = 0), shipped stage B
        e1 = u_one - float(merged.u_limit(d.get('airy') or 0.0, Ln))
        say(
            f'  {lab}: R52_0501 alone (shipped stage B, C 0): u_one {u_one:.4f}, e {e1:.4f}, S {float(merged.score_of(e1)):.1f}; Ln {Ln:.4f}'
        )
        say(
            f'- {lab}: fa_p {d["fa_p"]:.4f}, fa_tile75 {d["fa_tile75"]:.4f}, es_n50 {d["es_n50"]:.4f}, x_E {d["x_E"]:+.4f}, tdf {x["tdf"]:.3f}, '
            f'tdm {x["tdm"]:.3f}; z fa_p {z[0]:+.3f}, z tile75 {z[1]:+.3f}, z x_E {z[2]:+.3f}'
        )
    set_arm({})
    say(
        'raw class-path values: '
        + ', '.join(
            f'{kk} {sb.get(kk):.4f}'
            for kk in (
                'fap_box',
                'fap_full',
                'fap_foc',
                't75c_box',
                't75c_full',
                't75c_foc',
                'n50_box',
                'n50_full',
                'n50_foc',
                'x_E_whole',
                'xF',
                'xEe',
                'xPP',
                'tdfF',
                'tdmF',
                'tdfT',
                'tdmT',
            )
            if isinstance(sb.get(kk), float)
        )
    )


# ---------------------------------------------------------------------------------------------------------------------
# backfocus guard (task 4)
# ---------------------------------------------------------------------------------------------------------------------
def backfocus_study(a, say):
    """on the u_geo stacks of set C (camera AF box): frames whose subject is well out of focus (u_geo, HUMAN-derived); how often an
    arm calls them sharper than its reference does, and than u_geo says. Comparisons: SB and SB-NF against m14n on the AF box;
    m14n-ROI against m14n (the Subject ROI alone); SB-ROI against m14n-ROI (the bias inside the mask)"""
    D, n, nr = pair_data(a, a.scores_af, a.sb_af, a.sb_af_roi)
    say(f'AF-box frames with readings {n}, with a Subject ROI reading {nr}')
    res = {}
    arms = ['m14n', 'SB', 'SB-NF', 'm14n-ROI', 'SB-ROI']
    for lab in arms:
        names, sw = ARMS[lab]
        set_arm(sw)
        arm = E.Arm(D, names, E.src_rule(1600, 'jpg'))
        _U, _S, fit, W = arm.loso()
        lv = {}
        for ck, e in D.cache.items():
            if ck not in D.ugeo:
                continue
            sc = D.scene_ck[ck]
            w, b = W[sc] if sc in W else fit[:2]
            src = 'jpg' if (e['iso'] is not None and 0 <= e['iso'] < 1600) else 'raw'
            set_arm(sw)
            lv[ck] = {
                e['names'][k]: (s, l, ee, st)
                for k, _uh, ee, s, l, st in levels_burst(D.frames(ck, 'shrink'), names, src, w, b)
            }
        res[lab] = lv
    set_arm({})
    rows = []
    for ck, g in D.ugeo.items():
        if ck not in res['m14n']:
            continue
        e = D.cache[ck]
        u = g['u']
        umin = min(u.values())
        for k, n in enumerate(e['names']):
            if n not in u:
                continue
            fr = e['frames'][k]
            vals = {key: res[key][ck].get(n) for key in res}
            if any(v is None for v in vals.values()):
                continue
            d = L.inputs(fr, 'raw') or {}
            Ln = merged.noise_term(d) if d else None
            lim = float(merged.u_limit(d.get('airy') or 0.0, Ln or 0.0)) if d else math.nan
            rows.append(
                dict(
                    ck=ck,
                    n=n,
                    k=k,
                    du=u[n] - umin,
                    u=u[n],
                    Sgeo=float(merged.score_of(u[n] - lim)),
                    vals=vals,
                    sb=fr.get('sb'),
                )
            )
    say(f'u_geo stacks on the AF box: {len({r["ck"] for r in rows})} stacks, {len(rows)} frames')
    comps = [('SB', 'm14n'), ('SB-NF', 'm14n'), ('m14n-ROI', 'm14n'), ('SB-ROI', 'm14n-ROI')]
    for thr in (1.0, 1.5, 2.0):
        sub = [r for r in rows if r['du'] >= thr]
        say(
            f'\n### Frames at least {thr} log2 blurrier than the stack best by u_geo ({len(sub)} frames, {len({r["ck"] for r in sub})} stacks)'
        )
        sg = np.array([r['Sgeo'] for r in sub])
        lg = merged.level_index(sg, np.zeros(len(sg), bool))
        say(
            '| arm vs ref | S up >= 10 (frames, stacks) | S up >= 5 | median S ref / arm | level above u_geo level: ref / arm | at sharp or likely: ref / arm | level up / down vs ref |'
        )
        say('|---|---|---|---|---|---|---|')
        for lab, ref in comps:
            s0 = np.array([r['vals'][ref][0] for r in sub])
            s1 = np.array([r['vals'][lab][0] for r in sub])
            l0 = np.array([r['vals'][ref][1] for r in sub])
            l1 = np.array([r['vals'][lab][1] for r in sub])
            up = s1 - s0 >= 10
            nst = len({r['ck'] for r, u_ in zip(sub, up) if u_})
            say(
                f'| {lab} vs {ref} | {int(up.sum())} ({100 * up.mean():.1f} %), {nst} | {int(np.sum(s1 - s0 >= 5))} | {np.median(s0):.1f} / {np.median(s1):.1f} | '
                f'{int(np.sum(l0 < lg))} / {int(np.sum(l1 < lg))} | {int(np.sum(l0 <= 1))} / {int(np.sum(l1 <= 1))} | {int(np.sum(l1 < l0))} / {int(np.sum(l1 > l0))} |'
            )
        worst = sorted(sub, key=lambda r: -(r['vals']['SB'][0] - r['vals']['m14n'][0]))[:6]
        for r in worst:
            sb = r['sb'] or {}
            v = r['vals']
            say(
                f'  - {r["ck"].split("|")[1]} {r["n"]}: du {r["du"]:.2f}; S m14n {v["m14n"][0]:.1f}, SB {v["SB"][0]:.1f}, SB-NF {v["SB-NF"][0]:.1f}, '
                f'm14n-ROI {v["m14n-ROI"][0]:.1f}, SB-ROI {v["SB-ROI"][0]:.1f}; tiles E {sb.get("n_edge")} T {sb.get("n_texture")} D {sb.get("n_defocus")} F {sb.get("n_flat")}'
            )
    json.dump([dict(r, sb=None) for r in rows], open(a.out + '.bf.json', 'w'))


def main():
    P = os.environ.get('SB_SCRATCH', '.')
    ap = argparse.ArgumentParser()
    ap.add_argument('--what', default='pairs')
    ap.add_argument('--picks-dir', default=os.path.join(P, 'picks'))
    ap.add_argument('--live', default=os.path.join(P, 'live'))
    ap.add_argument('--frames-u', default=os.path.join(P, 'frames_u.csv'))
    ap.add_argument('--rate-set', default=os.path.join(P, 'rate-2026-10.json'))
    ap.add_argument('--ugeo', default=os.path.join(P, 'ugeo.json'))
    ap.add_argument('--scores-cr', default=os.path.join(P, 'scores.json'))
    ap.add_argument('--scores-af', default=os.path.join(P, 'scores_af.json'))
    ap.add_argument('--scores-new', default=os.path.join(P, 'sb', 'scores_sb.json'))
    ap.add_argument('--sb-cr', default=os.path.join(P, 'sb', 'sb_cr.json'))
    ap.add_argument('--sb-af', default=os.path.join(P, 'sb', 'sb_af.json'))
    ap.add_argument('--sb-af-roi', default=os.path.join(P, 'sb', 'sb_af_roi.json'))
    ap.add_argument('--sb-new', default=os.path.join(P, 'sb', 'sb_new.json'))
    ap.add_argument('--frames-csv', default=os.path.join(P, 'sb', 'af', 'frames.csv'))
    ap.add_argument('--n-csv', default=os.path.join(P, 'sb', 'N.csv'))
    ap.add_argument('--g-csv', default=os.path.join(P, 'sb', 'G.csv'))
    ap.add_argument(
        '--val-b033',
        default=os.path.join(os.environ.get('MAGPIE_RAWS', ''), 'validation', 'main', 'iso-1600-5000', 'park1-b033'),
    )
    ap.add_argument('--arms', default='m14n,SB')
    ap.add_argument('--roi-arms', default='')
    ap.add_argument('--only-block', default='')
    ap.add_argument('--target', default='box')
    ap.add_argument('--sb-new-roi', default=os.path.join(P, 'sb', 'sb_new_roi.json'))
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    {'pairs': pairs_study, 'abs': abs_study, 'crow': crow_detail, 'backfocus': backfocus_study}[a.what](a, say)
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
