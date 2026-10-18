# SPDX-License-Identifier: GPL-3.0-or-later
"""Baseline dump and diff of the per-frame rows the viewer scores, for the AF box / Subject target split (never imported at runtime).

    python tools/check_target_rows.py run --dir <folder of CR3 links> --state-dir <scratch folder> --out <dump.json>
                                          [--tracked <tracked.json>] [--port 8101] [-j N]
    python tools/check_target_rows.py compare <dump A.json> <dump B.json>

run starts one scratch viewer (127.0.0.1, owner agent, the given port) per condition on a cold state folder <state-dir>/<condition>
(created; refused when it exists and is not empty), opens the folder, waits for the first pass, the box passes and the Burst
Registration pass to finish, and records the frame table the page receives (GET /api/folder) and, with a selection, the applied
selections the page receives (GET /api/tracked). Conditions: "nosel" (no tracked.json: every frame is scored on its camera AF box,
the AF target) and, when --tracked is given, "sel" (tracked.json copied in, its folder key rewritten to --dir: the selected burst's
frames are scored on their Subject Fusion zone, the Subject target). Per frame the dump keeps level, fa_p, mg_p, rank, n, n_ranked,
the burst id and the scoring group (rawgate.burst_keys), the zone columns, the nine level keys (levels) and the Burst Registration
columns (rgd_ok, rgd_ref, rgd_why, gd_z, gd_rel, bl_x, bl_rel, bl_term); per applied selection frame the tracked entry (p, level,
rank, n, how, box, af_level, af_p). The viewer is stopped by its PID (SIGINT, then SIGTERM, each wait with a timeout). The dump also
holds the wall seconds of the first pass per condition (from the folder request to the end of Burst Registration).

compare compares two dumps condition by condition and frame by frame, bit for bit (floats by their repr, NaN equal to NaN): prints the
count of identical and changed rows per condition, each changed field of the first --show rows, and exits 1 when anything changed or a
condition or frame is missing."""

import argparse
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDS = (  # per frame columns of the dump (GET /api/folder frames)
    'file',
    'burst',
    'n',
    'n_ranked',
    'af_mode',
    'level',
    'fa_p',
    'mg_p',
    'rank',
    'rank_raw',
    'mg_model',
    'mg_why',
    'zone_box',
    'zone_src',
    'zone_why',
    'cam_box',
    'rgd_ok',
    'rgd_ref',
    'rgd_why',
    'gd_z',
    'gd_rel',
    'bl_x',
    'bl_rel',
    'bl_term',
    'levels',
)
TENTRY = ('p', 'level', 'rank', 'n', 'how', 'box', 'af_level', 'af_p')  # leading items of a tracked.json frame entry
READY_WAIT = 60  # s for the viewer to answer
PASS_WAIT = 900  # s for one condition's passes
STOP_WAIT = 20  # s after SIGINT, then SIGTERM and the same again


def get(url, timeout=120):
    """JSON of a GET"""
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def stop(pr):
    """stop the viewer by its PID: SIGINT, then SIGTERM, each with a timeout"""
    for sg in (signal.SIGINT, signal.SIGTERM):
        if pr.poll() is not None:
            return
        pr.send_signal(sg)
        try:
            pr.wait(STOP_WAIT)
        except subprocess.TimeoutExpired:
            pass


def burst_keys(frames):
    """rawgate.burst_keys of the frame table: the scoring group of each frame (burst id, +0.5 for a frame left out of a zone burst)"""
    sys.path.insert(0, ROOT)
    import pandas as pd
    from field import rawgate

    df = pd.DataFrame(dict(burst=[f.get('burst') for f in frames], zone_box=[f.get('zone_box') or '' for f in frames]))
    return [float(k) for k in rawgate.burst_keys(df)]


def condition(a, name, tracked):
    """run one condition -> dict(secs, frames {file: row}, tracked {file: entry}, state of the passes)"""
    state = os.path.join(a.state_dir, name)
    if os.path.isdir(state) and os.listdir(state):
        sys.exit(
            f'{state} is not empty: a cold state folder is needed (remove it yourself or pick another --state-dir)'
        )
    os.makedirs(state, exist_ok=True)
    if tracked:
        with open(tracked, encoding='utf-8') as fh:
            t = json.load(fh)
        if len(t) != 1:
            sys.exit('--tracked must hold exactly one folder')
        with open(os.path.join(state, 'tracked.json'), 'w', encoding='utf-8') as fh:
            json.dump({os.path.abspath(a.dir): next(iter(t.values()))}, fh)
    base = f'http://127.0.0.1:{a.port}'
    q = urllib.parse.quote(os.path.abspath(a.dir))
    pr = start(a, state)
    try:
        t0 = time.time()
        while True:
            try:
                get(f'{base}/api/status?d={q}', 10)
                break
            except Exception:
                if pr.poll() is not None or time.time() - t0 > READY_WAIT:
                    sys.exit('the viewer did not come up, see ' + os.path.join(state, 'viewer.log'))
                time.sleep(0.5)
        t0 = time.time()  # the folder request: the first pass starts here
        st = get(f'{base}/api/folder?d={q}')
        while True:
            st = get(f'{base}/api/status?d={q}')
            done = (
                st['state'] == 'done'
                and st['box']['state'] == 'done'
                and st['rgd']['state'] in ('done', 'off', 'error', 'cancelled')
            )
            if st['state'] in ('error', 'cancelled') or done:
                break
            if time.time() - t0 > PASS_WAIT:
                sys.exit('the passes did not finish in time, see ' + os.path.join(state, 'viewer.log'))
            time.sleep(0.5)
        secs = time.time() - t0
        tr = {}
        if tracked:
            while True:
                r = get(f'{base}/api/tracked?d={q}')
                if not r.get('pending') or time.time() - t0 > PASS_WAIT:
                    break
                time.sleep(0.5)
            for ov in r['bursts'].values():
                for f, e in (ov.get('frames') or {}).items():
                    tr[f] = dict(
                        zip(TENTRY, e[: len(TENTRY)]),
                        burst=ov['burst'],
                        auto=bool(ov.get('auto')),
                        stale=bool(ov.get('stale')),
                    )
        st = get(f'{base}/api/status?d={q}')
        fol = get(f'{base}/api/folder?d={q}')
        frames = fol['frames']
        keys = burst_keys(frames)
        rows = {}
        for f, k in zip(frames, keys):
            row = {c: f.get(c) for c in FIELDS}
            row['group'] = k
            rows[f['file']] = row
        return dict(secs=round(secs, 2), rgd=st['rgd'], box=st['box'], rev=fol['rev'], frames=rows, tracked=tr)
    finally:
        stop(pr)


def start(a, state):
    """start the viewer with `state` as its state folder (made here when missing)"""
    os.makedirs(state, exist_ok=True)
    log = open(os.path.join(state, 'viewer.log'), 'w')
    cmd = [
        sys.executable,
        os.path.join(ROOT, 'af_viewer.py'),
        os.path.abspath(a.dir),
        '--host',
        '127.0.0.1',
        '--port',
        str(a.port),
        '--owner',
        'agent',
        '--state-dir',
        state,
        '--ratings',
        os.path.join(state, 'ratings.csv'),
    ]
    if a.j:
        cmd += ['-j', str(a.j)]
    return subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)


def run(a):
    """both conditions into the dump file"""
    out = dict(dir_name=os.path.basename(os.path.abspath(a.dir)), conditions={})
    for name, tracked in (('nosel', None), ('sel', a.tracked)):
        if name == 'sel' and not a.tracked:
            continue
        c = condition(a, name, tracked)
        out['conditions'][name] = c
        print(
            f"{name}: {len(c['frames'])} frames, first pass {c['secs']} s, Burst Registration {c['rgd']}, tracked frames {len(c['tracked'])}"
        )
    with open(a.out, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    print('wrote', a.out)
    return 0


def same(x, y):
    """bit-identical: floats by repr (NaN equal to NaN), containers element by element"""
    if isinstance(x, float) or isinstance(y, float):
        if isinstance(x, float) and isinstance(y, float) and math.isnan(x) and math.isnan(y):
            return True
        return type(x) is type(y) and repr(x) == repr(y)
    if isinstance(x, dict) and isinstance(y, dict):
        return x.keys() == y.keys() and all(same(x[k], y[k]) for k in x)
    if isinstance(x, (list, tuple)) and isinstance(y, (list, tuple)):
        return len(x) == len(y) and all(same(u, v) for u, v in zip(x, y))
    return x == y


def compare(a):
    """diff of two dumps, per condition and frame -> exit code"""
    with open(a.a, encoding='utf-8') as fh:
        A = json.load(fh)['conditions']
    with open(a.b, encoding='utf-8') as fh:
        B = json.load(fh)['conditions']
    bad = 0
    for name in sorted(set(A) | set(B)):
        if name not in A or name not in B:
            print(f'{name}: only in {"A" if name in A else "B"}')
            bad += 1
            continue
        for part in ('frames', 'tracked'):
            x, y = A[name][part], B[name][part]
            ident = changed = 0
            shown = 0
            for f in sorted(set(x) | set(y)):
                if f not in x or f not in y:
                    changed += 1
                    print(f'{name} {part} {f}: only in {"A" if f in x else "B"}')
                    continue
                diff = [k for k in sorted(set(x[f]) | set(y[f])) if not same(x[f].get(k), y[f].get(k))]
                if not diff:
                    ident += 1
                    continue
                changed += 1
                if shown < a.show:
                    shown += 1
                    print(f'{name} {part} {f}: ' + '; '.join(f'{k} {x[f].get(k)!r} -> {y[f].get(k)!r}' for k in diff))
            print(
                f'{name} {part}: {ident} bit-identical, {changed} changed'
                + (' (times differ: ' + f"{A[name]['secs']} s vs {B[name]['secs']} s)" if part == 'frames' else '')
            )
            bad += changed
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run')
    r.add_argument('--dir', required=True, help='folder of links to the CR3s (a scratch folder)')
    r.add_argument(
        '--state-dir', required=True, help='scratch folder; one cold state folder per condition goes under it'
    )
    r.add_argument('--out', required=True, help='the dump (JSON), outside the repository')
    r.add_argument(
        '--tracked', help='tracked.json of one folder, from the tracker (POST /api/track) on a scratch viewer'
    )
    r.add_argument('--port', type=int, default=8101, help='scratch viewer port (8101-8109)')
    r.add_argument('-j', type=int, default=0, help='analysis workers of the viewer (default: its own)')
    c = sub.add_parser('compare')
    c.add_argument('a')
    c.add_argument('b')
    c.add_argument('--show', type=int, default=20, help='changed rows to print per condition')
    a = ap.parse_args()
    if a.cmd == 'run':
        if not 8101 <= a.port <= 8109:
            sys.exit('--port must be in 8101-8109')
        sys.exit(run(a))
    sys.exit(compare(a))


if __name__ == '__main__':
    main()
