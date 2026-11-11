#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-25 -- level check: score one candidate sharpness level against all the owner's level evidence with the
pre-registered pass rules, in one place (sparrow-levelcheck).

A candidate is a table {abs CR3 path: {"S": percent or null, "level": "sharp|likely|soft|vsoft|null", "u": log2 px or null,
"state": "measured|noise-limited|unrated"}} (an optional "rank" is the in-burst order value, read for the diagnostic order checks
when every frame of a pair has one). It reaches the tool as a JSON file (--scores) or as a function f(path, box, meta) -> dict
(--measure module:function or file.py:function) that the tool runs over every frame the sets need and writes to <out>.scores.json.
The frames and boxes the candidate must score are the manifest (<out>.manifest.json: path, box in JPEG px, set, id): eye boxes
and diag frames on the camera AF box as the viewer uses it (pairscore.frame_row), card peaks on the stack box of key.csv, N on
the box of its table. A level missing from a measured record is read from S on the fixed bands (74, 45, 28); a frame whose
state is not 'measured' has no level (counted as unrated, never as a pass).

Sets (all labels are the owner's, human; nothing here is an agent label; the grades are read where they live at run time and never
copied into tracked files):
  eye   the 2026-10-25 card eye boxes (grades: eyebox-grading/ratings.csv, tag nosubject dropped)
        PASS: >= 80 % within one level and no owner-sharp frame Very soft; KILL: >= 1/3 of owner-sharp frames read Soft or Very soft
        (registered 2026-10-25); also the AUC sharp vs slight
  card  the stack-card peaks and controls (cardpeak-grading key.csv + ratings.csv; the owner trusts the binary split only)
        PASS: no in-focus peak reads Very soft and every control reads Soft or Very soft; also the in-focus vs soft AUC
  diag  diagnostic cases 2 to 9 of diag-2026-10/CASES.txt (the verdicts of tools/check_diagnostic_cases.py: judge_case, case9_verdict;
        the order of a pair is read on S unless the candidate gives a rank for both frames)
  n     the 2026-10-12 near-miss grades (N.csv, bursts per --n-exclude): within one level and AUC sharp vs rest; no pre-registered
        rule (info), the numbers of eagle-level-v3/f_pairs.py
Pairs are not scored here: the order of a candidate is validate.py's job (the command is printed at the end).

Resolution: a frame is the explicit path of its set; a missing file is a FAIL of its set (never a skip). --alt-root FROM=TO tries a
path with the prefix FROM under TO when the listed file is missing (the offloaded copy of the park1 frames; same bytes).
Bootstrap: 2000 draws, seed 11, the unit is the burst (eye, N) or the stack (card).

usage: levelcheck.py --name NAME (--scores cand.json | --measure module:function) --out OUT.md
         [--sets eye,card,diag,n] [--procs 4] [--alt-root FROM=TO] [--grades DIR] [--manifest-only]
  roots: MAGPIE_RAWS (testsets), MAGPIE_DATA or --grades (the owner's grading folders); no absolute path is built in.
Prototype code, throwaway in the sense of the project's research-tool rule: it is not imported by the runtime."""

import argparse
import csv
import importlib
import importlib.util
import json
import multiprocessing as mp
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)

CUTS = (
    74.0,
    45.0,
    28.0,
)  # the fixed score cuts Sharp / Probably sharp / Soft (field/merged.py BANDS); below the last is Very soft
LEVELS = ('sharp', 'likely', 'soft', 'vsoft')  # best first; the index is the level distance unit
LV_MID = (87.0, 59.5, 36.5, 14.0)  # the S an AUC reads for a level-only record (middle of its band)
ALIAS = {'sharp': 0, 'likely': 1, 'slight': 1, 'probably': 1, 'soft': 2, 'vsoft': 3, 'verysoft': 3, 'very soft': 3}
EYE_WITHIN_MIN = 0.80  # pre-registered 2026-10-25: PASS at >= 80 % within one level
EYE_KILL_FRAC = (
    1.0 / 3.0
)  # pre-registered 2026-10-25: KILL when >= 1/3 of the owner-sharp frames read Soft or Very soft
DRAWS = 2000  # bootstrap draws
SEED = 11  # bootstrap seed
N_EXCLUDE = (
    'park1-b206',
)  # N bursts left out of the main set: the sensitivity burst (its only slight frame looks like motion blur)
EYE_DIR = 'groundtruth/eyebox-2026-10-25'  # under MAGPIE_RAWS
DIAG_DIR = 'groundtruth/diag-2026-10'  # under MAGPIE_RAWS
EXTRA_SHARP = (
    'R52_0348.CR3',
    'R52_0491.CR3',
    'R52_1145.CR3',
)  # CASES.txt: "should read sharp" (info row, no case number)
VALIDATE_ROOTS = ('H', 'C', 'P')  # the pair sets of the validate.py command printed at the end


# ------------------------------------------------------------------------------------------------------------------------------
# candidate records


def level_of(rec):
    """level index (0 sharp .. 3 vsoft) of one candidate record, or None when the frame has no level: a record with a state other than
    'measured' (noise-limited, unrated), a missing record, or neither a level nor an S. A stated level wins; else it is read from S on
    the fixed bands -> int or None"""
    if not rec or rec.get('state', 'measured') != 'measured':
        return None
    lv = rec.get('level')
    if lv is not None:
        return ALIAS[str(lv).lower()]
    s = rec.get('S')
    if s is None:
        return None
    return 0 if s >= CUTS[0] else 1 if s >= CUTS[1] else 2 if s >= CUTS[2] else 3


def score_of(rec):
    """the value an AUC ranks a frame by: its S, else the middle of its level's band, else -1 (an unrated frame ranks lowest, as
    eagle-level-v3/f_pairs.py) -> float"""
    if rec and rec.get('state', 'measured') == 'measured':
        if rec.get('S') is not None:
            return float(rec['S'])
        lv = level_of(rec)
        if lv is not None:
            return LV_MID[lv]
    return -1.0


# ------------------------------------------------------------------------------------------------------------------------------
# statistics


def auc(pos, neg):
    """P(a positive outranks a negative), ties half -> float (nan when a side is empty)"""
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    if not len(pos) or not len(neg):
        return float('nan')
    return float((pos[:, None] > neg[None, :]).mean() + 0.5 * (pos[:, None] == neg[None, :]).mean())


def boot_ci(units, stat, draws=DRAWS, seed=SEED):
    """95 % percentile interval of stat(index array) over bootstrap resamples of the units (whole units, with replacement).
    units: one unit label per frame; stat: function of an index array into the frames -> (lo, hi) or (nan, nan)"""
    rng = np.random.default_rng(seed)
    labels = sorted(set(units), key=str)
    if not labels:  # a set with no frame at all (its drive is not mounted): no interval, not a crash
        return float('nan'), float('nan')
    members = {u: np.array([i for i, x in enumerate(units) if x == u]) for u in labels}
    out = []
    for _ in range(draws):
        pick = rng.integers(0, len(labels), len(labels))
        idx = np.concatenate([members[labels[k]] for k in pick])
        v = stat(idx)
        if v == v:
            out.append(v)
    if len(out) < 20:
        return float('nan'), float('nan')
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def ratio_ci(flags, units):
    """bootstrap CI of the mean of 0/1 flags over units -> (lo, hi)"""
    f = np.asarray(flags, float)
    return boot_ci(units, lambda idx: float(f[idx].mean()) if len(idx) else float('nan'))


def auc_ci(x, y, units):
    """bootstrap CI of the AUC of x (positives y == 1) against y == 0 over units -> (lo, hi)"""
    x, y = np.asarray(x, float), np.asarray(y, int)
    return boot_ci(units, lambda idx: auc(x[idx][y[idx] == 1], x[idx][y[idx] == 0]))


def pct(k, n):
    """'k/n (p %)' -> str"""
    return f'{k}/{n} ({100 * k / n:.0f} %)' if n else f'{k}/0'


def ci_txt(ci, scale=100.0, nd=0):
    """'[lo, hi]' of a (lo, hi) pair scaled, '-' when nan -> str"""
    if ci is None or ci[0] != ci[0]:
        return '-'
    return f'[{scale * ci[0]:.{nd}f}, {scale * ci[1]:.{nd}f}]'


# ------------------------------------------------------------------------------------------------------------------------------
# frames and labels: the manifest


def need(path, what):
    """the folder or file `path` must exist -> path; SystemExit naming `what` otherwise"""
    if not os.path.exists(path):
        raise SystemExit(f'missing {what}: {path}')
    return path


def read_csv(path):
    """rows of a CSV file -> list of dicts"""
    with open(need(path, 'file'), newline='') as f:
        return list(csv.DictReader(f))


def last_by(rows, key):
    """the last row per value of column `key` (the owner's ratings files are append-only; the last row of a frame wins) -> dict"""
    out = {}
    for r in rows:
        out[r[key]] = r
    return out


def resolve(path, alts):
    """(path to read, whether it is the listed path): the listed file when it exists, else the first alternative root's copy, else
    (listed path, True) so that the caller reports it missing"""
    if os.path.isfile(path):
        return path, True
    for frm, to in alts:
        if path.startswith(frm):
            q = to + path[len(frm) :]
            if os.path.isfile(q):
                return q, False
    return path, True


def af_box(path):
    """the camera AF box of a CR3 as the viewer uses it (the single box, else the union of the in-focus boxes) in JPEG px, or None"""
    from field import pairscore

    _row, _jpg, box, _crop = pairscore.frame_row(path)
    return None if box is None else [round(float(v), 1) for v in box]


def build_sets(args):
    """the frames of each requested set with the owner's labels, read now from where they live. Returns (sets, manifest): sets: dict
    set name -> dict(frames: list of dict(id, path (the file read), listed (the listed path), box, unit, label fields...), problems:
    list of str); manifest: list of dict(path, box, set, id), the frames a candidate must score"""
    raws = args.raws
    grades = args.grades
    alts = [a.split('=', 1) for a in args.alt_root]
    want = [s for s in args.sets.split(',') if s]
    sets, manifest = {}, []

    def add(setname, fr):
        """register a frame of the set: resolve the file, find its box, extend the manifest"""
        p, listed_ok = resolve(fr['listed'], alts)
        fr['path'], fr['local'] = p, listed_ok
        s = sets[setname]
        if not os.path.isfile(p):
            s['problems'].append(f'missing file {fr["listed"]}')
            fr['box'] = None
            s['frames'].append(fr)
            return
        if fr.get('box') is None and fr.pop('af', False):
            fr['box'] = af_box(p)
        s['frames'].append(fr)
        manifest.append(dict(path=p, box=fr['box'], set=setname, id=fr['id']))

    if 'eye' in want:
        sets['eye'] = dict(frames=[], problems=[])
        own = last_by(read_csv(os.path.join(grades, 'eyebox-grading/ratings.csv')), 'file')
        d = need(os.path.join(raws, EYE_DIR), 'eye-box folder')
        for name in sorted(own):
            r = own[name]
            if 'nosubject' in (r['tags'] or ''):
                continue
            add(
                'eye',
                dict(
                    id=f'eye|{name}',
                    listed=os.path.join(d, name),
                    name=name,
                    owner=ALIAS[r['grade']],
                    unit=r['burst'],
                    af=True,
                ),
            )
    if 'card' in want:
        sets['card'] = dict(frames=[], problems=[])
        cp = os.path.join(grades, 'cardpeak-grading')
        own = last_by(read_csv(os.path.join(cp, 'ratings.csv')), 'file')
        for k in read_csv(os.path.join(cp, 'key.csv')):
            r = own.get(k['link'])
            if r is None or 'nosubject' in (r['tags'] or ''):
                continue
            box = [float(v) for v in k['box'].split()]
            add(
                'card',
                dict(
                    id=f'card|{k["link"]}',
                    listed=k['path'],
                    name=k['link'],
                    owner=ALIAS[r['grade']],
                    kind=k['kind'],
                    unit=f'stack{k["stack"]}',
                    box=box,
                ),
            )
    if 'diag' in want:
        sets['diag'] = dict(frames=[], problems=[])
        d = need(os.path.join(raws, DIAG_DIR), 'diag folder')
        from tools import check_diagnostic_cases as dc

        names = sorted(
            {
                f
                for n in dc.DIAG_CASES
                for f in dc.DIAG_CASES[n]
                if os.path.isfile(os.path.join(d, f)) or f != 'R52_0033.CR3'
            }
        )
        names += ['R52_0004.CR3'] + [f for f in EXTRA_SHARP]
        for name in dict.fromkeys(names):
            add('diag', dict(id=f'diag|{name}', listed=os.path.join(d, name), name=name, unit=name, af=True))
    if 'n' in want:
        sets['n'] = dict(frames=[], problems=[])
        for r in read_csv(os.path.join(grades, '_scratch/nn-design/tables/N.csv')):
            if r['burst'] in args.n_exclude:
                continue
            cx, cy, w, h = (float(r[q]) for q in ('box_cx', 'box_cy', 'box_w', 'box_h'))
            box = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
            add(
                'n',
                dict(
                    id=f'n|{r["burst"]}|{os.path.basename(r["path"])}',
                    listed=r['path'],
                    name=os.path.basename(r['path']),
                    owner=ALIAS[r['grade']],
                    unit=r['burst'],
                    box=box,
                ),
            )
    seen = {}
    for m in manifest:
        if m['path'] in seen and seen[m['path']] != m['box']:
            raise SystemExit(f'one path with two boxes in the manifest: {m["path"]}')
        seen[m['path']] = m['box']
    return sets, manifest


# ------------------------------------------------------------------------------------------------------------------------------
# measure mode

_CAND = None  # the candidate function inside a worker process


def load_function(spec):
    """'module:function' (module on sys.path, the levelcheck folder included) or 'file.py:function' -> callable"""
    mod, fn = spec.rsplit(':', 1)
    if mod.endswith('.py'):
        sp = importlib.util.spec_from_file_location(os.path.basename(mod)[:-3], mod)
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
    else:
        m = importlib.import_module(mod)
    return getattr(m, fn)


def _init(spec):
    global _CAND
    _CAND = load_function(spec)


def _run(job):
    """one frame through the candidate; an exception is recorded as an unrated record with the error text"""
    path, box, meta = job
    t0 = time.time()
    try:
        rec = dict(_CAND(path, None if box is None else tuple(box), meta))
    except Exception as e:  # noqa: BLE001
        rec = dict(S=None, level=None, u=None, state='unrated', error=f'{type(e).__name__}: {e}')
    rec['secs'] = round(time.time() - t0, 2)
    return path, rec


def measure(spec, manifest, procs):
    """run the candidate over the manifest in `procs` processes -> dict path -> record"""
    jobs = [(m['path'], m['box'], dict(set=m['set'], id=m['id'], name=os.path.basename(m['path']))) for m in manifest]
    jobs = list({j[0]: j for j in jobs}.values())
    print(f'measuring {len(jobs)} frames with {spec} in {procs} processes', flush=True)
    out = {}
    with mp.Pool(procs, initializer=_init, initargs=(spec,)) as pool:
        for k, (p, rec) in enumerate(pool.imap_unordered(_run, jobs, chunksize=1)):
            out[p] = rec
            if k % 25 == 0:
                print(f'  {k + 1}/{len(jobs)}', flush=True)
    return out


# ------------------------------------------------------------------------------------------------------------------------------
# evaluation: one function per set, each -> (rows, detail)
# a row is (set, n, metric, value, ci, rule, verdict)


def rec_of(scores, fr):
    """the candidate record of a frame (the file read, else the listed path) or None"""
    return scores.get(fr['path']) or scores.get(fr['listed'])


def common_problems(setname, s, scores):
    """rows for the set's missing files and frames the candidate did not score; FAIL when any"""
    rows = []
    if s['problems']:
        rows.append(
            (setname, len(s['problems']), 'frame files missing', f'{len(s["problems"])}', '-', 'none missing', 'FAIL')
        )
    nos = [f for f in s['frames'] if f['path'] and os.path.isfile(f['path']) and rec_of(scores, f) is None]
    if nos:
        rows.append(
            (setname, len(nos), 'frames the candidate did not score', f'{len(nos)}', '-', 'none missing', 'FAIL')
        )
    return rows


def eval_eye(s, scores):
    """eye boxes: within one level, owner-sharp reads, the pre-registered PASS / KILL verdict, AUC sharp vs slight"""
    fr = [f for f in s['frames'] if os.path.isfile(f['path'])]
    rows = common_problems('eye', s, scores)
    lv = [level_of(rec_of(scores, f)) for f in fr]
    unr = sum(v is None for v in lv)
    n = len(s['frames'])
    within = np.array([v is not None and abs(v - f['owner']) <= 1 for v, f in zip(lv, fr)] + [False] * (n - len(fr)))
    units = [f['unit'] for f in fr] + [f'm{i}' for i in range(n - len(fr))]
    k = int(within.sum())
    ok = n > 0 and k / n >= EYE_WITHIN_MIN
    note = f', {unr} unrated counted as misses' if unr else ''
    rows.append(
        (
            'eye',
            n,
            'within one level of the owner',
            pct(k, n) + note,
            ci_txt(ratio_ci(within, units)),
            f'>= {100 * EYE_WITHIN_MIN:.0f} %',
            'PASS' if ok else 'FAIL',
        )
    )
    sh = [i for i, f in enumerate(fr) if f['owner'] == 0]
    vs = sum(lv[i] == 3 for i in sh)
    sf = sum(lv[i] is not None and lv[i] >= 2 for i in sh)
    su = sum(lv[i] is None for i in sh)
    ns = len(sh)
    rows.append(
        ('eye', ns, 'owner-sharp frames read Very soft', pct(vs, ns), '-', 'none', 'PASS' if vs == 0 else 'FAIL')
    )
    kill = ns > 0 and sf / ns >= EYE_KILL_FRAC
    rows.append(
        (
            'eye',
            ns,
            'owner-sharp frames read Soft or Very soft' + (f' ({su} unrated)' if su else ''),
            pct(sf, ns),
            '-',
            '< 1/3 (KILL at >= 1/3)',
            'KILL' if kill else 'ok',
        )
    )
    rows.append(
        (
            'eye',
            n,
            'eye-box rule (registered 2026-10-25)',
            '-',
            '-',
            'within >= 80 %, no sharp Very soft, no KILL',
            'KILL' if kill else 'PASS' if ok and vs == 0 else 'FAIL',
        )
    )
    x = np.array([score_of(rec_of(scores, f)) for f in fr])
    y = np.array([1 if f['owner'] == 0 else 0 for f in fr])
    keep = np.array([f['owner'] in (0, 1) for f in fr])
    xs, ys = x[keep], y[keep]
    us = [f['unit'] for f, kp in zip(fr, keep) if kp]
    a = auc(xs[ys == 1], xs[ys == 0])
    rows.append(
        (
            'eye',
            f'{int(ys.sum())}/{int((1 - ys).sum())}',
            'AUC owner-sharp vs slight (S; unrated ranks lowest)',
            f'{a:.3f}',
            ci_txt(auc_ci(xs, ys, us), 1, 3),
            'info',
            'info',
        )
    )
    det = [
        dict(id=f['id'], owner=LEVELS[f['owner']], level=None if v is None else LEVELS[v], rec=rec_of(scores, f))
        for f, v in zip(fr, lv)
    ]
    return rows, det


def eval_card(s, scores):
    """stack-card peaks (in focus) and controls (soft): the binary rules and the AUC; the 4-level within-one as info"""
    fr = [f for f in s['frames'] if os.path.isfile(f['path'])]
    rows = common_problems('card', s, scores)
    lv = [level_of(rec_of(scores, f)) for f in fr]
    pk = [i for i, f in enumerate(fr) if f['kind'] == 'peak']
    ct = [i for i, f in enumerate(fr) if f['kind'] == 'control']
    vs = sum(lv[i] == 3 for i in pk)
    sf = sum(lv[i] is not None and lv[i] >= 2 for i in pk)
    pu = sum(lv[i] is None for i in pk)
    rows.append(
        ('card', len(pk), 'in-focus peaks read Very soft', pct(vs, len(pk)), '-', 'none', 'PASS' if vs == 0 else 'FAIL')
    )
    rows.append(
        (
            'card',
            len(pk),
            'in-focus peaks read Soft or Very soft' + (f' ({pu} unrated)' if pu else ''),
            pct(sf, len(pk)),
            '-',
            'info',
            'info',
        )
    )
    cs = sum(lv[i] is not None and lv[i] >= 2 for i in ct)
    rows.append(
        (
            'card',
            len(ct),
            'controls read Soft or Very soft',
            pct(cs, len(ct)),
            '-',
            'all',
            'PASS' if cs == len(ct) else 'FAIL',
        )
    )
    x = np.array([score_of(rec_of(scores, fr[i])) for i in pk + ct])
    y = np.array([1] * len(pk) + [0] * len(ct))
    us = [fr[i]['unit'] for i in pk + ct]
    rows.append(
        (
            'card',
            f'{len(pk)}/{len(ct)}',
            'AUC in-focus peaks vs controls (S)',
            f'{auc(x[y == 1], x[y == 0]):.3f}',
            ci_txt(auc_ci(x, y, us), 1, 3),
            'info',
            'info',
        )
    )
    w = [v is not None and abs(v - f['owner']) <= 1 for v, f in zip(lv, fr)]
    rows.append(
        (
            'card',
            len(fr),
            'within one level (owner trusts the binary split only)',
            pct(sum(w), len(fr)),
            '-',
            'info',
            'info',
        )
    )
    rows.append(
        (
            'card',
            len(fr),
            'card-peak rule',
            '-',
            '-',
            'no peak Very soft, every control Soft or Very soft',
            'PASS' if vs == 0 and cs == len(ct) else 'FAIL',
        )
    )
    det = [
        dict(
            id=f['id'],
            kind=f['kind'],
            owner=LEVELS[f['owner']],
            level=None if v is None else LEVELS[v],
            rec=rec_of(scores, f),
        )
        for f, v in zip(fr, lv)
    ]
    return rows, det


def eval_diag(s, scores):
    """diagnostic cases 2 to 9: the verdicts of tools/check_diagnostic_cases.py on the candidate's S (and rank)"""
    from tools import check_diagnostic_cases as dc

    rows = common_problems('diag', s, scores)
    by = {f['name']: f for f in s['frames'] if os.path.isfile(f['path'])}
    det = []
    for n in sorted(dc.DIAG_CASES):
        names = [f for f in dc.DIAG_CASES[n] if f in by]
        miss = [f for f in dc.DIAG_CASES[n] if f not in by and f != 'R52_0033.CR3']
        if miss:
            rows.append(('diag', len(dc.DIAG_CASES[n]), f'case {n}', f'{miss} missing', '-', 'files present', 'FAIL'))
            continue
        v = {}
        for f in names:
            r = rec_of(scores, by[f]) or {}
            ok = r.get('state', 'measured') == 'measured'
            v[f] = dict(S=r.get('S') if ok else None, rank=r.get('rank'))
        ok, msg, parts = dc.judge_case(n, v)
        det.append(dict(case=n, ok=ok, parts=parts, msg=msg.strip(), S={f: v[f]['S'] for f in names}))
        sv = ' '.join(f'{f[4:8]}={v[f]["S"]:.0f}' if v[f]['S'] is not None else f'{f[4:8]}=-' for f in names)
        for part in ('level', 'order'):
            if parts[part] is not None:
                rows.append(
                    ('diag', len(names), f'case {n} {part}', sv, '-', 'tool verdict', 'PASS' if parts[part] else 'FAIL')
                )
    p9 = by.get('R52_0004.CR3')
    if p9 is None:
        rows.append(('diag', 1, 'case 9 no false motion blur', 'R52_0004 missing', '-', 'file present', 'FAIL'))
    else:
        ok, msg = dc.case9_verdict(p9['path'])
        det.append(dict(case=9, ok=ok, msg=msg.strip()))
        rows.append(
            (
                'diag',
                1,
                'case 9 no false motion blur (Blur Meter, candidate-independent)',
                msg.split('Case 9')[1].strip()[:60],
                '-',
                'tool verdict',
                'PASS' if ok else 'FAIL',
            )
        )
    ex = [by[f] for f in EXTRA_SHARP if f in by]
    lx = [level_of(rec_of(scores, f)) for f in ex]
    rows.append(
        (
            'diag',
            len(ex),
            'CASES.txt extra "should read sharp" (0348, 0491, 1145) read sharp',
            pct(sum(v == 0 for v in lx), len(ex)),
            '-',
            'info',
            'info',
        )
    )
    return rows, det


def eval_n(s, scores):
    """N near-miss grades: within one level, AUC sharp vs rest (unrated ranks lowest), within-burst graded pairs, levels by grade"""
    fr = [f for f in s['frames'] if os.path.isfile(f['path'])]
    rows = common_problems('n', s, scores)

    def block(sub, tag):
        lv = [level_of(rec_of(scores, f)) for f in sub]
        x = np.array([score_of(rec_of(scores, f)) for f in sub])
        y = np.array([1 if f['owner'] == 0 else 0 for f in sub])
        us = [f['unit'] for f in sub]
        w = np.array([v is not None and abs(v - f['owner']) <= 1 for v, f in zip(lv, sub)])
        unr = sum(v is None for v in lv)
        rows.append(
            (
                'n',
                len(sub),
                f'within one level of the owner{tag}',
                pct(int(w.sum()), len(sub)) + (f', {unr} unrated counted as misses' if unr else ''),
                ci_txt(ratio_ci(w, us)),
                'info',
                'info',
            )
        )
        rows.append(
            (
                'n',
                f'{int(y.sum())}/{int((1 - y).sum())}',
                f'AUC owner-sharp vs rest (S){tag}',
                f'{auc(x[y == 1], x[y == 0]):.3f}',
                ci_txt(auc_ci(x, y, us), 1, 3),
                'info',
                'info',
            )
        )
        ok = n = 0.0
        by = {}
        for i, f in enumerate(sub):
            by.setdefault(f['unit'], []).append(i)
        for ix in by.values():
            for a in range(len(ix)):
                for b in range(a + 1, len(ix)):
                    ga, gb = sub[ix[a]]['owner'], sub[ix[b]]['owner']
                    if ga == gb:
                        continue
                    d = (x[ix[a]] - x[ix[b]]) * (gb - ga)
                    ok += 1.0 if d > 0 else 0.5 if d == 0 else 0.0
                    n += 1
        rows.append(
            (
                'n',
                int(n),
                f'within-burst graded pairs ordered like the owner{tag}',
                f'{100 * ok / n:.1f} %' if n else '-',
                '-',
                'info',
                'info',
            )
        )
        return lv

    lv = block(fr, '')
    if any(not f['local'] for f in fr):
        block([f for f in fr if f['local']], ' (only frames at their listed path)')
    tab = {}
    for f, v in zip(fr, lv):
        tab.setdefault(LEVELS[f['owner']] if f['owner'] < 4 else '?', {}).setdefault(
            'unrated' if v is None else LEVELS[v], 0
        )
        tab[LEVELS[f['owner']]]['unrated' if v is None else LEVELS[v]] += 1
    det = dict(levels_by_owner_grade=tab)
    return rows, det


EVAL = dict(eye=eval_eye, card=eval_card, diag=eval_diag, n=eval_n)
ORDER = ('eye', 'card', 'diag', 'n')


# ------------------------------------------------------------------------------------------------------------------------------
# output


def render(name, rows, tables, args):
    """the markdown report -> str"""
    out = [f'# Level check: {name}', '']
    out.append(
        'Labels: the owner\'s (human) grades and verdicts for every set; no agent labels. Frames and boxes: see the manifest. '
        'Unrated frames (state noise-limited or unrated) have no level and count as misses where a count needs one.'
    )
    out.append('')
    out.append('| set | n | metric | value | 95 % CI (bootstrap by burst / stack) | rule | verdict |')
    out.append('|---|---|---|---|---|---|---|')
    for r in rows:
        out.append('| ' + ' | '.join(str(c) for c in r) + ' |')
    for title, lines in tables:
        out.append('')
        out.append(title)
        out.extend(lines)
    out.append('')
    roots = ' '.join(f'--set {s}=$MAGPIE_DATA/_scratch/algo-help-b/picks/{s}.csv' for s in VALIDATE_ROOTS)
    out.append(
        'Order (pairs) is not scored here. For the runtime order on the owner pairs run, with the environment of agent-env.sh:'
    )
    out.append('')
    out.append('```')
    out.append(
        f'taskset -c 0-7 $MAGPIE_PY analysis-scripts/pairval/validate.py {roots} $MAGPIE_ROOTS_H $MAGPIE_ROOTS_C $MAGPIE_ROOTS_P --out <scratch>/validate'
    )
    out.append('```')
    out.append('')
    out.append('validate.py scores the runtime functions; a candidate must be wired into it to be scored on order.')
    return '\n'.join(out) + '\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--name', required=True)
    ap.add_argument('--scores', help='candidate scores JSON')
    ap.add_argument('--measure', help='module:function or file.py:function, f(path, box, meta) -> dict')
    ap.add_argument(
        '--out',
        required=True,
        help='markdown report; <out>.manifest.json, .scores.json (measure mode) and .detail.json beside it',
    )
    ap.add_argument('--sets', default=','.join(ORDER))
    ap.add_argument('--procs', type=int, default=4)
    ap.add_argument('--alt-root', action='append', default=[], metavar='FROM=TO')
    ap.add_argument(
        '--n-exclude', action='append', default=None, help='N bursts left out (default: the sensitivity burst)'
    )
    ap.add_argument('--raws', default=os.environ.get('MAGPIE_RAWS'))
    ap.add_argument(
        '--grades',
        default=os.environ.get('MAGPIE_DATA'),
        help='the owner grading folders live here (default MAGPIE_DATA)',
    )
    ap.add_argument('--manifest-only', action='store_true')
    args = ap.parse_args()
    if not args.raws or not args.grades:
        raise SystemExit('set MAGPIE_RAWS and MAGPIE_DATA (or --raws / --grades)')
    args.n_exclude = tuple(args.n_exclude) if args.n_exclude is not None else N_EXCLUDE
    stem = os.path.splitext(args.out)[0]
    sets, manifest = build_sets(args)
    with open(stem + '.manifest.json', 'w') as f:
        json.dump(manifest, f, indent=1)
    print(f'manifest: {len(manifest)} frames -> {stem}.manifest.json', flush=True)
    for k, s in sets.items():
        print(f'  {k}: {len(s["frames"])} frames, {len(s["problems"])} problems', flush=True)
    if args.manifest_only:
        return
    if bool(args.scores) == bool(args.measure):
        raise SystemExit('give exactly one of --scores and --measure')
    if args.measure:
        scores = measure(args.measure, manifest, args.procs)
        with open(stem + '.scores.json', 'w') as f:
            json.dump(scores, f, indent=1)
    else:
        scores = json.load(open(args.scores))
    rows, detail, tables = [], {}, []
    for k in ORDER:
        if k not in sets:
            continue
        r, d = EVAL[k](sets[k], scores)
        rows += r
        detail[k] = d
        if k == 'n':
            lines = ['', '| owner grade | ' + ' | '.join(LEVELS + ('unrated',)) + ' |', '|---|---|---|---|---|---|']
            for g, c in d['levels_by_owner_grade'].items():
                lines.append(f'| {g} | ' + ' | '.join(str(c.get(x, 0)) for x in LEVELS + ('unrated',)) + ' |')
            tables.append(('N: candidate level by owner grade', lines))
    errs = [p for p, r in scores.items() if r.get('error')]
    if errs:
        rows.append(('all', len(errs), 'frames the candidate raised on (unrated)', str(len(errs)), '-', 'none', 'FAIL'))
    text = render(args.name, rows, tables, args)
    with open(args.out, 'w') as f:
        f.write(text)
    with open(stem + '.detail.json', 'w') as f:
        json.dump(detail, f, indent=1, default=str)
    print(text)


if __name__ == '__main__':
    main()
