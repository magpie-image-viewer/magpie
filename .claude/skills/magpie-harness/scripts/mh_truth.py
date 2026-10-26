#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Ground truth (skill magpie-harness): every owner-label check of a code tree, recomputed from the RAWs, and the base-vs-new gate.

  mh_truth.py pairs  --tree T --out DIR [--base-scores OLD/scores.json --labels new,base] [--cpus 0-7] [--reuse]
  mh_truth.py flips  --base OLD/scores.json --new NEW/scores.json [--all]       the flipped pairs with both frames' readings and the pick
  mh_truth.py levels --tree T --tag TAG --out DIR [--sets eye,card,diag,n]       levelcheck (owner grades; --alt-root from MAGPIE_OFFLOAD)
  mh_truth.py diag   --tree T                                                    tools/check_diagnostic_cases.py of the tree
  mh_truth.py shares --tree T --out DIR [--shoots a,b] [--cpus 8-15] [-j 8]      level shares of the six rated shoots (af_field + rescore)
  mh_truth.py gate   --base TREE_A --tree TREE_B --out DIR [--shares]            all of the above for both trees, one summary.md

Labels: the 1478 pair picks (sets H, C, P), the eye / card / N grades and the diagnostic cases are the owner's (human). Shares are an
agent measurement. Rules this tool enforces: scores are recomputed at the tree under test (a scores.json in --out is reused only with
--reuse and only when its run manifest matches: pairscore.version() does not carry the library build); a missing frame is a FAIL; the
diagnostic cases are acceptance checks, never fit targets. Long runs: run this in the background with a timeout; only numbers come back."""

import argparse
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mh  # noqa: E402

PICKS = (
    'H=pairs-hiiso-state4/picks.csv',
    'C=pairs-card1017-state/picks.csv',
    'P=pairs-afpulse-state/picks.csv',
)  # under <data>


def sh(cmd, cwd, log, timeout, cpus=None, env=None):
    """run cmd (list) in cwd under taskset cpus, output to log; -> return code"""
    if cpus:
        cmd = ['taskset', '-c', cpus] + cmd
    with open(log, 'w') as f:
        return subprocess.run(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, timeout=timeout, env=env).returncode


def manifest_of(tree):
    """the run manifest of tree, measured in a child process (the runtime reads its switches at import)"""
    code = (
        'import sys,json; sys.path.insert(0, %r); import _mh; _mh.load_env(); t=_mh.use_tree(%r); print(json.dumps(_mh.run_manifest(t)))'
        % (os.path.dirname(os.path.abspath(__file__)), tree)
    )
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=300, cwd=tree)
    if out.returncode:
        raise SystemExit(f'manifest of {tree} failed:\n{out.stderr[-2000:]}')
    return json.loads(out.stdout.strip().splitlines()[-1])


# ---- pairs -----------------------------------------------------------------------------------------------------------


def run_pairs(tree, out, base_scores=None, labels='new,base', cpus='0-7', reuse=False):
    """validate.py of tree on H, C, P into out -> dict(rc, md, comparison text, ci_below_zero rows, manifest)"""
    tree = os.path.abspath(tree)
    os.makedirs(out, exist_ok=True)
    man = manifest_of(tree)
    mpath, spath = os.path.join(out, 'manifest.json'), os.path.join(out, 'scores.json')
    if os.path.exists(spath):
        old = json.load(open(mpath)) if os.path.exists(mpath) else {}
        same = {k: old.get(k) for k in ('rev', 'pairscore', 'lib', 'level', 'level_parts')} == {
            k: man.get(k) for k in ('rev', 'pairscore', 'lib', 'level', 'level_parts')
        }
        if not (reuse and same):
            raise SystemExit(
                f'{spath} exists ({"manifest differs" if not same else "pass --reuse to keep it"}): use a new --out; a stale cache '
                'would hide the change (pairscore.version() has no library tag)'
            )
    _mh.write_json(mpath, man)
    d = _mh.data_dir()
    cmd = [sys.executable, os.path.join(tree, 'analysis-scripts', 'pairval', 'validate.py')]
    for p in PICKS:
        k, v = p.split('=')
        cmd += ['--set', f'{k}={os.path.join(d, v)}']
    for k in ('H', 'C', 'P'):
        cmd += os.environ.get(f'MAGPIE_ROOTS_{k}', '').split()
    cmd += ['--out', out]
    if base_scores:
        cmd += ['--base-scores', base_scores, '--labels', labels]
    rc = sh(cmd, tree, os.path.join(out, 'validate.log'), 7200, cpus)
    md = os.path.join(out, 'validate.md')
    txt = open(md).read() if os.path.exists(md) else ''
    comp = ''
    m = re.search(r'^## Comparison.*?(?=^## (?!#))', txt, re.S | re.M)
    if m:
        comp = m.group(0)
    below = [
        ln for ln in comp.splitlines() if ln.startswith('|') and re.search(r'\[[-+]?\d+\.\d+, (-\d+\.\d+)\] \|', ln)
    ]
    return dict(rc=rc, md=md, comparison=comp, ci_below_zero=below, manifest=man)


def cmd_pairs(a):
    r = run_pairs(a.tree or _mh.REPO, a.out, a.base_scores, a.labels, a.cpus, a.reuse)
    print(r['comparison'] or f'(no comparison section: pass --base-scores) see {r["md"]}')
    if a.base_scores:
        print(f'\nper-set / band rows whose paired CI is entirely below 0 (kill rule): {len(r["ci_below_zero"])}')
        for ln in r['ci_below_zero']:
            print('  ' + ln)
    return r['rc']


# ---- flips -----------------------------------------------------------------------------------------------------------


def flips(base, new, top5_only=True, tree=None):
    """the pairs whose S order flipped between two validate scores.json files (validate.py definitions: top 5 = both frames in the
    BASELINE burst top 5; a flip = the sign of S(a) - S(b) changed; ties 0.5) with each frame's readings and the owner's pick -> list"""
    _mh.use_tree(tree)
    import validate as V

    d = _mh.data_dir()
    sets = {p.split('=')[0]: V.read_picks(os.path.join(d, p.split('=')[1]), p.split('=')[0]) for p in PICKS}
    cb, cn = json.load(open(base)), json.load(open(new))
    r0 = {r['pid']: r for r in V.pair_table(sets, cb)}
    r1 = {r['pid']: r for r in V.pair_table(sets, cn)}
    keys = ('s_crop', 'level_crop', 'uabs_crop', 'fa_tile75', 'box_src', 'x_E', 'tdf', 'sn_ref')
    sg = lambda x: (x > 0) - (x < 0)  # noqa: E731
    out = []
    for pid, a1 in r1.items():
        b = r0.get(pid)
        if not b or (top5_only and max(b['rk']) >= 5):
            continue
        s1, s0 = a1['s']['s_crop'], b['s']['s_crop']
        if None in s1 or None in s0 or sg(s1[0] - s1[1]) == sg(s0[0] - s0[1]):
            continue
        burst = a1['burst']
        key, crop = burst.split('|', 1)[1].rsplit('|', 1)
        g = sets[a1['set']][(key, crop)]
        names = pid.split('|')[-2:]
        row = next(r for r in g['rows'].values() if sorted(r[:2]) == sorted(names))
        fa, fb, pick = row[0], row[1], row[2]
        win = fa if pick == 'L' else fb

        def fr(cache, nm):
            e = cache[burst]
            f = e['frames'][e['names'].index(nm)]
            return {k: f.get(k) for k in keys}

        agree = lambda s: 0.5 if s[0] == s[1] else float((s[0] > s[1]) == (pick == 'L'))  # noqa: E731
        out.append(
            dict(
                set=a1['set'],
                iso=a1.get('iso'),
                burst=burst,
                pick=win,
                agree_base=agree(s0),
                agree_new=agree(s1),
                ranks_base=b['rk'],
                frames={nm: dict(base=fr(cb, nm), new=fr(cn, nm)) for nm in (fa, fb)},
            )
        )
    return out


def cmd_flips(a):
    fl = flips(a.base, a.new, not a.all, a.tree)
    for i, f in enumerate(fl, 1):
        print(
            f'\n#{i} {f["set"]} ISO {f["iso"]} {f["burst"]}  owner pick {f["pick"]}  agree {f["agree_base"]} -> {f["agree_new"]}  base ranks {f["ranks_base"]}'
        )
        for nm, v in f['frames'].items():
            b, n = v['base'], v['new']
            print(
                f'   {nm}{" *" if nm == f["pick"] else "  "} S {_mh.fmt(b["s_crop"], 1)} -> {_mh.fmt(n["s_crop"], 1)} ({n["level_crop"]})  '
                + '  '.join(
                    f'{k} {_mh.fmt(n[k])}' for k in ('uabs_crop', 'fa_tile75', 'box_src', 'x_E', 'tdf', 'sn_ref')
                )
            )
    print(
        f'\n{"top-5 " if not a.all else ""}flips: {len(fl)}  (+{sum(f["agree_new"] > f["agree_base"] for f in fl)}, -{sum(f["agree_new"] < f["agree_base"] for f in fl)})'
    )
    return 0


# ---- levels, diag ----------------------------------------------------------------------------------------------------


def run_levels(tree, tag, out, sets=None, procs=12):
    """levelcheck.py of tree with the runtime adapter -> dict(rc, md, verdict lines)"""
    tree = os.path.abspath(tree)
    os.makedirs(out, exist_ok=True)
    lc = os.path.join(tree, 'analysis-scripts', 'levelcheck')
    cmd = (
        [
            sys.executable,
            'levelcheck.py',
            '--name',
            tag,
            '--measure',
            'cand_runtime:measure',
            '--out',
            os.path.join(out, tag + '.md'),
            '--procs',
            str(procs),
        ]
        + _mh.alt_root_args()
        + (['--sets', sets] if sets else [])
    )
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    rc = sh(cmd, lc, os.path.join(out, tag + '.log'), 3000, None, env)
    md = os.path.join(out, tag + '.md')
    lines = (
        [ln for ln in open(md).read().splitlines() if re.search(r'PASS|FAIL|KILL|\| info \|', ln)]
        if os.path.exists(md)
        else []
    )
    return dict(rc=rc, md=md, verdicts=lines)


def cmd_levels(a):
    r = run_levels(a.tree or _mh.REPO, a.tag, a.out, a.sets, a.procs)
    print('\n'.join(r['verdicts']) or f'no verdict lines; see {r["md"]} and the .log')
    if not _mh.alt_root_args():
        print(
            'note: MAGPIE_OFFLOAD is not mounted/set: N-set frames offloaded from MAGPIE_RAWS count as missing (FAIL)'
        )
    return r['rc']


def run_diag(tree):
    """tools/check_diagnostic_cases.py of tree -> dict(rc, lines)"""
    tree = os.path.abspath(tree)
    p = subprocess.run(
        [sys.executable, os.path.join(tree, 'tools', 'check_diagnostic_cases.py')],
        cwd=tree,
        capture_output=True,
        text=True,
        timeout=3000,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'),
    )
    lines = [ln.strip() for ln in (p.stdout + p.stderr).splitlines() if re.search(r'PASS|FAIL|Case \d', ln)]
    return dict(rc=p.returncode, lines=lines)


def cmd_diag(a):
    r = run_diag(a.tree or _mh.REPO)
    print('\n'.join(r['lines']))
    return r['rc']


# ---- shares ----------------------------------------------------------------------------------------------------------


RESCORE = r'''
import json, math, os, sys, warnings
warnings.filterwarnings('ignore')
tree, out = sys.argv[1:3]
sys.path.insert(0, tree)
import pandas as pd
import af_field
from field import burst as B, rawgate
rows = []
for n in json.loads(sys.argv[3]):
    cache = json.load(open(os.path.join(out, n, 'cache.json')))
    df = pd.DataFrame([r for r in cache.values() if 'error' not in r])
    for c, v in af_field.NOBOX_COLS.items():
        if c not in df.columns:
            df[c] = v
    fr = B.analyse(df, B.GAP)
    rawgate.score_frames(fr)
    for r in fr.to_dict('records'):
        ex = r.get('mg_ex')
        if isinstance(ex, dict) and ex.get('model') == 'main':
            s = ex.get('score')
            rows.append(dict(shoot=n, key=r['dir'] + '/' + r['file'], S=None if s is None else float(s), level=ex.get('level'), capped=bool(ex.get('capped'))))
json.dump(rows, open(os.path.join(out, 'shares.json'), 'w'))
'''


def run_shares(tree, out, shoots=None, cpus='8-15', jobs=8):
    """af_field first pass of the rated shoots with tree (cache.json per shoot, kept per tree revision in out), then the rescore with the
    same tree -> dict(rows, table)"""
    tree = os.path.abspath(tree)
    os.makedirs(out, exist_ok=True)
    names = shoots or list(_mh.SHOOTS)
    R = os.path.join(_mh.raws(), 'shoots')
    for n in names:
        if os.path.exists(os.path.join(out, n, 'cache.json')):
            continue
        ins = [os.path.join(R, x) for x in _mh.SHOOTS[n]]
        rc = sh(
            [
                sys.executable,
                'af_field.py',
                *ins,
                '--out',
                os.path.join(out, n),
                '-j',
                str(jobs),
                '--no-rgd',
                '--no-sheets',
                '--no-plots',
            ],
            tree,
            os.path.join(out, n + '.log'),
            5400,
            cpus,
            dict(os.environ, PYTHONDONTWRITEBYTECODE='1'),
        )
        if rc:
            raise SystemExit(f'af_field failed on {n} (rc {rc}); see {out}/{n}.log')
    subprocess.run([sys.executable, '-c', RESCORE, tree, out, json.dumps(names)], check=True, timeout=3600, cwd=tree)
    rows = json.load(open(os.path.join(out, 'shares.json')))
    tab = []
    for n in names + ['ALL']:
        rs = [r for r in rows if n == 'ALL' or r['shoot'] == n]
        v = [r['S'] for r in rs if r['S'] is not None]
        c = [sum(1 for x in v if _mh.level_of(x) == k) for k in _mh.LEVELS]
        tab.append(
            dict(
                shoot=n,
                frames=len(rs),
                with_S=len(v),
                sharp=100 * c[0] / max(1, len(v)),
                likely=100 * c[1] / max(1, len(v)),
                soft=100 * c[2] / max(1, len(v)),
                vsoft=100 * c[3] / max(1, len(v)),
                at_100=sum(1 for x in v if x >= 99.995),
                capped=sum(1 for r in rs if r['capped']),
            )
        )
    return dict(rows=rows, table=tab)


def cmd_shares(a):
    r = run_shares(a.tree or _mh.REPO, a.out, a.shoots.split(',') if a.shoots else None, a.cpus, a.j)
    print(_mh.table(r['table'], list(r['table'][0].keys()), 1))
    return 0


# ---- gate ------------------------------------------------------------------------------------------------------------


def cmd_gate(a):
    base, new = os.path.abspath(a.base), os.path.abspath(a.tree or _mh.REPO)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    md = [
        f'# Gate {time.strftime("%Y-%m-%d %H:%M")}',
        '',
        f'base `{base}` vs new `{new}`. Owner labels: pairs, eye / card / N grades, diag cases. '
        'Shares: agent measurement.',
        '',
    ]
    pb = run_pairs(base, os.path.join(out, 'pairs-base'), cpus=a.cpus_a, reuse=a.reuse)
    pn = run_pairs(
        new,
        os.path.join(out, 'pairs-new'),
        os.path.join(out, 'pairs-base', 'scores.json'),
        'new,base',
        a.cpus_b,
        a.reuse,
    )
    md += ['## Manifests', '', '| | base | new |', '|---|---|---|']
    md += [
        f'| {k} | {pb["manifest"].get(k)} | {pn["manifest"].get(k)} |'
        for k in ('rev', 'MODEL_V', 'CACHE_V', 'GATE_V', 'cppmodel', 'lib', 'level_parts')
    ]
    md += [
        '',
        '## Pairs (Ground Truth Order Stability, recomputed from the RAWs)',
        '',
        pn['comparison'] or '(missing: see pairs-new/validate.log)',
        f'Rows with a paired CI entirely below 0 (kill rule): {len(pn["ci_below_zero"])}',
        *pn['ci_below_zero'],
    ]
    fl = flips(os.path.join(out, 'pairs-base', 'scores.json'), os.path.join(out, 'pairs-new', 'scores.json'), True, new)
    md += [
        '',
        f'Top-5 flips: {len(fl)} (+{sum(f["agree_new"] > f["agree_base"] for f in fl)}, -{sum(f["agree_new"] < f["agree_base"] for f in fl)}); '
        f'list: `mh_truth.py flips --base {out}/pairs-base/scores.json --new {out}/pairs-new/scores.json`',
    ]
    for tag, tree in (('base', base), ('new', new)):
        r = run_levels(tree, tag, os.path.join(out, 'levels'))
        md += ['', f'## Levels, {tag} (levelcheck: eye, card, diag, n)', '', *r['verdicts'], f'(full table: {r["md"]})']
    for tag, tree in (('base', base), ('new', new)):
        r = run_diag(tree)
        md += [
            '',
            f'## Diagnostic cases, {tag} (acceptance checks, never fit targets)',
            '',
            *[f'- {ln}' for ln in r['lines']],
        ]
    if a.shares:
        for tag, tree in (('base', base), ('new', new)):
            r = run_shares(tree, os.path.join(out, f'shares-{tag}'), cpus=a.cpus_a if tag == 'base' else a.cpus_b)
            md += [
                '',
                f'## Level shares, {tag} (six rated shoots; agent measurement)',
                '',
                _mh.table(r['table'], list(r['table'][0].keys()), 1),
            ]
    md += ['', f'Wall time {time.time() - t0:.0f} s.']
    txt = '\n'.join(md) + '\n'
    open(os.path.join(out, 'summary.md'), 'w').write(txt)
    print(txt)
    return 0


def main():
    _mh.load_env()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    s = sp.add_parser('pairs')
    s.add_argument('--tree')
    s.add_argument('--out', required=True)
    s.add_argument('--base-scores')
    s.add_argument('--labels', default='new,base')
    s.add_argument('--cpus', default='0-7')
    s.add_argument('--reuse', action='store_true')
    s = sp.add_parser('flips')
    s.add_argument('--base', required=True)
    s.add_argument('--new', required=True)
    s.add_argument('--all', action='store_true', help='every flip, not only the baseline top 5')
    s.add_argument('--tree')
    s = sp.add_parser('levels')
    s.add_argument('--tree')
    s.add_argument('--tag', required=True)
    s.add_argument('--out', required=True)
    s.add_argument('--sets')
    s.add_argument('--procs', type=int, default=12)
    s = sp.add_parser('diag')
    s.add_argument('--tree')
    s = sp.add_parser('shares')
    s.add_argument('--tree')
    s.add_argument('--out', required=True)
    s.add_argument('--shoots')
    s.add_argument('--cpus', default='8-15')
    s.add_argument('-j', type=int, default=8)
    s = sp.add_parser('gate')
    s.add_argument('--base', required=True)
    s.add_argument('--tree')
    s.add_argument('--out', required=True)
    s.add_argument('--shares', action='store_true', help='also the six-shoot level shares (an af_field pass per tree)')
    s.add_argument('--cpus-a', default='0-7')
    s.add_argument('--cpus-b', default='8-15')
    s.add_argument('--reuse', action='store_true')
    a = ap.parse_args()
    fn = dict(pairs=cmd_pairs, flips=cmd_flips, levels=cmd_levels, diag=cmd_diag, shares=cmd_shares, gate=cmd_gate)[
        a.cmd
    ]
    sys.exit(fn(a))


if __name__ == '__main__':
    main()
