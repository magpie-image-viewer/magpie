#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image score validator (skill magpie-harness): score frames with the runtime of a code tree and show why, or compare two trees frame by
frame and list the frames that moved.

  mh_score.py score TARGET... [--tree T] [--json OUT] [--procs N] [--cols ...]
  mh_score.py compare TARGET... --base TREE_A [--tree TREE_B] [--out DIR] [--procs N]

TARGET: FILE.CR3[@x0,y0,x1,y1] (box in JPEG px; default the camera AF box), FOLDER, preset:NAME (diag, eye, card, n with the owner's
boxes; diag-all, bif, card2, card2-70200, card3, nplain, eyebursts, eyes-all, f100, f300 as whole folders), list:FILE.json.

Each frame goes through the runtime exactly as the level check reads it: analysis-scripts/levelcheck/readings.read_frame (the frame's
own readings on the box) and field.merged.explain (S, level, u, u_lim, the level v3 parts). Nothing is reimplemented. One shot: a frame's
S never reads another frame, so the per-frame table is the whole truth for the level (the burst rank is the competition rank of S).
compare runs each tree in its own process (the runtime reads its switches at import) and prints the run manifests, the frames whose S,
level or state changed sorted by |dS|, and the level shares of both. Agent measurement, no owner labels."""

import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mh  # noqa: E402

COLS = (
    'id',
    'S',
    'level',
    'state',
    'u',
    'u_lim',
    'u2',
    'ue',
    'fa_tile75',
    'box_src',
    'raw_cut',
    'ew_s',
    'z_f',
    'sn_ref',
    'capped',
    'why',
)


def score_one(t):
    """the record of one target dict(path, box, set, id): S (percent), level, state, u / u_lim / u1 / u2 / ue (log2 sensor px), the
    readings the level reads, the box used (JPEG px) and the seconds; dict(error=...) instead of raising"""
    from field import merged
    from readings import read_frame

    t0 = time.perf_counter()
    rec = dict(id=t['id'], path=t['path'], set=t.get('set'))
    try:
        f = read_frame(t['path'], t.get('box'))
        if 'err' in f:
            return dict(rec, error=f['err'], state='unrated')
        e = merged.explain(f)
        v3 = e.get('v3') or {}
        rated = v3.get('rated', True) if v3 else True
        S = e.get('score') if rated else None
        tdf = f.get('tdf')
        rec.update(
            S=None if S is None else float(S),
            level=e.get('level') if rated else None,
            state=v3.get('state', 'measured') if v3 else e.get('model'),
            u=e.get('u_abs'),
            u_lim=e.get('u_lim'),
            u1=v3.get('u1'),
            u2=v3.get('u2'),
            ue=v3.get('ue'),
            capped=e.get('capped') or None,
            why=v3.get('why') or None,
            model=e.get('model'),
            fa_tile75=f.get('fa_tile75'),
            box_src=f.get('box_src'),
            raw_cut=f.get('raw_cut'),
            ew_s=f.get('ew_s'),
            ew_state=f.get('ew_state'),
            tdf=tdf,
            z_f=None if tdf is None else 10.0**tdf,
            sn_ref=f.get('sn_ref'),
            airy=f.get('airy'),
            x_E=f.get('x_E'),
            box=f.get('box'),
        )
    except Exception as ex:  # noqa: BLE001 - one bad frame is an error row, never a crash
        rec.update(error=f'{type(ex).__name__}: {ex}', state='error')
    rec['secs'] = round(time.perf_counter() - t0, 3)
    return rec


def shares(recs):
    """(n with S, 'sharp/likely/soft/vsoft' percent, count at S 100, count without S)"""
    v = [r['S'] for r in recs if r.get('S') is not None]
    n = len(v)
    c = [sum(1 for x in v if _mh.level_of(x) == k) for k in _mh.LEVELS]
    pc = '/'.join(f'{100 * k / n:.1f}' for k in c) if n else '-'
    return n, pc, sum(1 for x in v if x >= 99.995), len(recs) - n


def cmd_score(a):
    tree = _mh.use_tree(a.tree)
    ts = _mh.targets(a.targets, tree)
    man = _mh.run_manifest(tree)
    print(json.dumps(man), file=sys.stderr)
    recs = _mh.pmap(score_one, ts, a.procs, tree)
    if a.json:
        _mh.write_json(a.json, dict(manifest=man, frames=recs))
    print(_mh.table(recs, a.cols or COLS))
    n, pc, at100, nos = shares(recs)
    err = [r for r in recs if r.get('error')]
    print(
        f'\nframes {len(recs)}  with S {n}  shares sharp/likely/soft/vsoft {pc}  at S 100: {at100}  no S: {nos}  errors: {len(err)}'
    )
    for r in err:
        print(f'  ERROR {r["id"]}: {r["error"]}')
    return 1 if err and a.strict else 0


def run_side(tree, specs, out, procs):
    """score the targets with tree in a fresh process (switches read at import) -> its JSON"""
    cmd = [sys.executable, os.path.abspath(__file__), 'score', *specs, '--tree', tree, '--json', out] + (
        ['--procs', str(procs)] if procs else []
    )
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, timeout=7200)
    return json.load(open(out))


def cmd_compare(a):
    out = a.out or os.path.join(_mh.data_dir(), 'harness-runs', time.strftime('score-%m%d-%H%M%S'))
    os.makedirs(out, exist_ok=True)
    new_tree = os.path.abspath(a.tree or _mh.REPO)
    A = run_side(os.path.abspath(a.base), a.targets, os.path.join(out, 'base.json'), a.procs)
    B = run_side(new_tree, a.targets, os.path.join(out, 'new.json'), a.procs)
    ma, mb = A['manifest'], B['manifest']
    lines = [f'# Score compare {time.strftime("%Y-%m-%d %H:%M")}', '', '| | base | new |', '|---|---|---|']
    lines += [
        f'| {k} | {ma.get(k)} | {mb.get(k)} |'
        for k in ('tree', 'rev', 'MODEL_V', 'CACHE_V', 'GATE_V', 'cppmodel', 'lib', 'level', 'level_parts')
    ]
    if ma.get('lib') != mb.get('lib'):
        lines.append('\nNOTE: the two runs loaded different libraries.')
    ia = {r['id'] + '|' + r['path']: r for r in A['frames']}
    moved = []
    for r in B['frames']:
        b0 = ia.get(r['id'] + '|' + r['path'], {})
        s0, s1 = b0.get('S'), r.get('S')
        d = None if s0 is None or s1 is None else s1 - s0
        if (
            (d is not None and abs(d) > a.tol)
            or b0.get('level') != r.get('level')
            or b0.get('state') != r.get('state')
            or (s0 is None) != (s1 is None)
        ):
            moved.append(
                dict(
                    id=r['id'],
                    S_base=s0,
                    S_new=s1,
                    dS=d,
                    level_base=b0.get('level'),
                    level_new=r.get('level'),
                    state_base=b0.get('state'),
                    state_new=r.get('state'),
                    u_base=b0.get('u'),
                    u_new=r.get('u'),
                    u_lim_base=b0.get('u_lim'),
                    u_lim_new=r.get('u_lim'),
                    fa_tile75_base=b0.get('fa_tile75'),
                    fa_tile75_new=r.get('fa_tile75'),
                    ew_s_base=b0.get('ew_s'),
                    ew_s_new=r.get('ew_s'),
                )
            )
    moved.sort(key=lambda m: -(abs(m['dS']) if m['dS'] is not None else 1e9))
    lines += ['', f'## Moved frames: {len(moved)} of {len(B["frames"])} (|dS| > {a.tol}, or level / state changed)', '']
    if moved:
        lines.append(_mh.table(moved, list(moved[0].keys()), 3))
    else:
        lines.append(
            'No frame moved. If the change should move S, this target set may be blind to it: say so, and pick frames that exercise it.'
        )
    for tag, R in (('base', A), ('new', B)):
        n, pc, at100, nos = shares(R['frames'])
        lines.append(
            f'\n{tag}: frames with S {n}, shares sharp/likely/soft/vsoft {pc}, at S 100 {at100}, no S {nos}, '
            f'errors {sum(1 for r in R["frames"] if r.get("error"))}'
        )
    txt = '\n'.join(lines) + '\n'
    open(os.path.join(out, 'compare.md'), 'w').write(txt)
    print(txt)
    print(f'-> {out}/compare.md')
    return 0


def main():
    _mh.load_env()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    s = sp.add_parser('score', help='score frames with one tree')
    s.add_argument('targets', nargs='+')
    s.add_argument('--tree')
    s.add_argument('--json')
    s.add_argument('--procs', type=int)
    s.add_argument('--cols', nargs='+')
    s.add_argument('--strict', action='store_true', help='exit 1 when any frame errored')
    c = sp.add_parser('compare', help='score with two trees and list the frames that moved')
    c.add_argument('targets', nargs='+')
    c.add_argument('--base', required=True, help='the baseline tree (main checkout or a worktree)')
    c.add_argument('--tree', help='the tree under test (default: this checkout)')
    c.add_argument('--out')
    c.add_argument('--procs', type=int)
    c.add_argument('--tol', type=float, default=0.05, help='|dS| in S points that counts as moved')
    a = ap.parse_args()
    sys.exit(cmd_score(a) if a.cmd == 'score' else cmd_compare(a))


if __name__ == '__main__':
    main()
