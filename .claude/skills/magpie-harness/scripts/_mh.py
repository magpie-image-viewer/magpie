# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared layer of the Magpie harness (skill magpie-harness): the code tree under test, the agent environment, the run manifest,
frame targets and presets, name resolution, the process pool, atomic JSON and process-tree cleanup.

Every harness script imports the runtime (field/) from the TREE it is given (--tree, default: the checkout that holds this skill), so the
same script measures main, a worktree or an old commit. Nothing here writes to the raws; outputs go to $MAGPIE_DATA (never /tmp: it is RAM).
Research tooling: the runtime never imports it."""

import hashlib
import json
import multiprocessing as mp
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(
    os.path.join(HERE, '..', '..', '..', '..')
)  # the magpie checkout holding .claude/skills/magpie-harness/scripts
RESERVED_PORTS = frozenset(
    (8052, 8053, 8054, 8060, 8061)
)  # the owner's viewer and pair viewers: never start, connect or signal
AGENT_PORTS = range(8101, 8120)  # magpie 8101-8109, woodpecker 8110-8119
OWNER_PORTS = (8120, 8121)  # grading viewers prepared for the owner, on request only
LEVELS = ('sharp', 'likely', 'soft', 'vsoft')
BANDS = (74.0, 45.0, 28.0)  # S cuts of sharp / likely / soft (field/merged.py BANDS)
TESTSETS = {  # preset name -> folder or .list file under $MAGPIE_RAWS (layout: $MAGPIE_RAWS/ARCHITECTURE.md; owner-graded sets come from levelcheck manifests)
    'diag-all': 'groundtruth/diag-2026-10',
    'bif': 'testsets/bif-bursts-2026-10-24',
    'card2': 'testsets/card2-bursts-2026-10-24.list',
    'card2-70200': 'testsets/card2-70200-2026-10-24',
    'card3': 'testsets/card3-lines-2026-10-24',
    'nplain': 'testsets/n-plain-2026-10-25.list',
    'eyebursts': 'testsets/card-eyebox-bursts-2026-10-21.list',
    'eyes-all': 'groundtruth/eyebox-2026-10-25',
    'f100': 'testsets/f100',
    'f300': 'testsets/f300',
}
MANIFEST_SETS = ('eye', 'card', 'diag', 'n')  # presets with the owner's boxes, built by levelcheck.py --manifest-only
SHOOTS = {  # the six rated shoots of the level-share check: name -> folders or .list files under $MAGPIE_RAWS
    'card-101EOSR5': ('testsets/shares-card-101EOSR5.list',),
    'park1': ('groundtruth/shoots-RN/park1/100EOSR5', 'groundtruth/shoots-RN/park1/101EOSR5'),
    'park30sep': ('groundtruth/shoots-RN/park30sep',),
    'card-100EOSR5': ('testsets/shares-card-100EOSR5.list',),
    'card-102EOSR5': ('testsets/shares-cards/card-102EOSR5',),
    'cam0929-card1': ('groundtruth/shoots-RN/cam0929-card1',),
}


def read_list(path):
    """a .list file (one path per line, relative to $MAGPIE_RAWS, file order kept) -> absolute paths; a missing frame is an error"""
    out = [os.path.join(raws(), l.strip()) for l in open(path) if l.strip()]
    miss = [p for p in out if not os.path.isfile(p)]
    if miss:
        raise SystemExit(f'missing frame in {path}: {miss[0]} (+{len(miss) - 1} more)')
    return out


def expand(path):
    """a .list file -> its frames, anything else -> [path]"""
    return read_list(path) if path.endswith('.list') else [path]


# ---- environment and tree --------------------------------------------------------------------------------------------


def data_dir():
    """the bulk data folder: $MAGPIE_DATA, else the magpie-data folder beside the checkout"""
    if os.environ.get('MAGPIE_DATA'):
        return os.environ['MAGPIE_DATA']
    d = REPO
    while d != os.path.dirname(
        d
    ):  # a worktree lives inside the checkout: walk up to the folder beside the main checkout
        if os.path.isdir(os.path.join(os.path.dirname(d), 'magpie-data')):
            return os.path.join(os.path.dirname(d), 'magpie-data')
        d = os.path.dirname(d)
    raise SystemExit('cannot find magpie-data: set MAGPIE_DATA')


def load_env():
    """fill os.environ from <data>/agent-env.sh (export lines only, existing values win), so a worktree finds the models, the libraries
    and the pair-set roots. MAGPIE_SHARPLIB_OVERRIDE, when set, replaces MAGPIE_SHARPLIB. Raises SystemExit when MAGPIE_MODELS stays unset"""
    p = os.path.join(data_dir(), 'agent-env.sh')
    if os.path.isfile(p):
        for line in open(p):
            line = line.strip()
            if line.startswith('export ') and '=' in line:
                k, v = line[7:].split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))
    os.environ.setdefault('MAGPIE_DATA', data_dir())
    if os.environ.get('MAGPIE_SHARPLIB_OVERRIDE'):
        os.environ['MAGPIE_SHARPLIB'] = os.environ['MAGPIE_SHARPLIB_OVERRIDE']
    if not os.environ.get('MAGPIE_MODELS'):
        raise SystemExit(
            'MAGPIE_MODELS is not set (source <data>/agent-env.sh): a worktree viewer would lose the subject models'
        )


def use_tree(tree=None):
    """put the code tree under test first on sys.path (its field/, analysis-scripts/levelcheck and pairval) and return its absolute path.
    tree: a magpie checkout or worktree; None = the checkout holding this skill"""
    t = os.path.abspath(tree or os.environ.get('MH_TREE') or REPO)
    if not os.path.isfile(os.path.join(t, 'af_viewer.py')):
        raise SystemExit(f'not a magpie tree: {t}')
    for sub in ('analysis-scripts/pairval', 'analysis-scripts/levelcheck', ''):
        p = os.path.join(t, sub) if sub else t
        if p in sys.path:
            sys.path.remove(p)
        sys.path.insert(0, p)
    os.environ['MH_TREE'] = t
    return t


def git_rev(tree):
    """'<short hash>' or '<short hash>+dirty' of the tree; '?' outside git"""
    try:
        h = subprocess.run(
            ['git', '-C', tree, 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True, timeout=20
        ).stdout.strip()
        d = subprocess.run(
            ['git', '-C', tree, 'status', '--porcelain', '--untracked-files=no'],
            capture_output=True,
            text=True,
            timeout=20,
        )
        return (h or '?') + ('+dirty' if d.stdout.strip() else '')
    except (OSError, subprocess.SubprocessError):
        return '?'


def run_manifest(tree):
    """what a number was measured with: tree, git revision, version constants, the library actually loaded, the level switches. Print it
    with every result; refuse to compare results whose manifests differ in a way the comparison did not intend"""
    import af_field
    from field import boxbackend, cppmodel, merged, pairscore, rawgate

    try:
        lib = boxbackend.describe(boxbackend.resolve('auto'))
    except Exception as e:  # noqa: BLE001
        lib = f'unavailable: {e}'
    return dict(
        tree=tree,
        rev=git_rev(tree),
        CACHE_V=af_field.CACHE_V,
        GATE_V=rawgate.GATE_V,
        MODEL_V=merged.MODEL_V,
        cppmodel=cppmodel.MODEL_V,
        pairscore=pairscore.version(),
        lib=lib,
        sharplib=os.environ.get('MAGPIE_SHARPLIB'),
        level=os.environ.get('MAGPIE_LEVEL', ''),
        level_parts=os.environ.get('MAGPIE_LEVEL_PARTS', ''),
        time=time.strftime('%Y-%m-%d %H:%M:%S'),
    )


# ---- targets, presets, resolution ------------------------------------------------------------------------------------


def raws():
    r = os.environ.get('MAGPIE_RAWS')
    if not r:
        raise SystemExit('MAGPIE_RAWS is not set')
    return r


def manifest_preset(name, tree):
    """the frames and owner boxes of a levelcheck set (eye, card, diag, n) as [dict(path, box (JPEG px) or None, set, id)], built once per
    tree revision with levelcheck.py --manifest-only and cached under <data>/harness-cache"""
    out = os.path.join(data_dir(), 'harness-cache', f'manifest-{name}')
    mf = out + '.manifest.json'
    if not os.path.isfile(mf):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        cmd = [
            sys.executable,
            os.path.join(tree, 'analysis-scripts', 'levelcheck', 'levelcheck.py'),
            '--name',
            name,
            '--sets',
            name,
            '--manifest-only',
            '--out',
            out + '.md',
        ] + alt_root_args()
        subprocess.run(cmd, check=True, cwd=os.path.join(tree, 'analysis-scripts', 'levelcheck'), timeout=600)
    m = json.load(open(mf))
    rows = m if isinstance(m, list) else m.get('frames') or m.get('jobs') or []
    return [
        dict(path=r['path'], box=r.get('box'), set=r.get('set', name), id=r.get('id', os.path.basename(r['path'])))
        for r in rows
    ]


def alt_root_args():
    """levelcheck --alt-root for frames offloaded from $MAGPIE_RAWS to $MAGPIE_OFFLOAD (same bytes), when the offload drive is mounted"""
    off = os.environ.get('MAGPIE_OFFLOAD')
    if not (off and os.path.isdir(off)):
        return []
    # the offload copy keeps the pre-2026-11-03 layout (shoots/<name>); groundtruth/shoots-RN/<name> was shoots/<name>
    return ['--alt-root', f'{raws()}/groundtruth/shoots-RN={off}/shoots', '--alt-root', f'{raws()}={off}']


def parse_box(s):
    v = [int(round(float(x))) for x in s.split(',')]
    if len(v) != 4 or v[2] <= v[0] or v[3] <= v[1]:
        raise SystemExit(f'bad box {s!r}: x0,y0,x1,y1 in JPEG px')
    return v


def targets(specs, tree):
    """frame targets from command-line specs -> [dict(path, box, set, id)]. A spec is
      FILE.CR3[@x0,y0,x1,y1]   one frame, optional box in JPEG px (default: the camera AF box)
      FOLDER                   every CR3 in it (sorted, not recursive)
      FILE.list                every frame it lists (paths relative to $MAGPIE_RAWS)
      preset:NAME              a TESTSETS folder, or a levelcheck set (eye, card, diag, n) with the owner's boxes
      list:FILE.json           a saved target list (this function's output)
    A missing file is an error, never a skip."""
    out = []
    for s in specs:
        if s.startswith('preset:'):
            n = s[7:]
            if n in MANIFEST_SETS:
                out += manifest_preset(n, tree)
            elif n in TESTSETS:
                out += targets([os.path.join(raws(), TESTSETS[n])], tree)
            else:
                raise SystemExit(f'unknown preset {n!r}: {", ".join(sorted(TESTSETS) + list(MANIFEST_SETS))}')
            continue
        if s.startswith('list:'):
            out += json.load(open(s[5:]))
            continue
        if s.endswith('.list'):
            out += [dict(path=p, box=None, set='list', id=os.path.basename(p)) for p in read_list(s)]
            continue
        path, _, box = s.partition('@')
        if os.path.isdir(path):
            fs = sorted(f for f in os.listdir(path) if f.upper().endswith('.CR3'))
            out += [dict(path=os.path.join(os.path.abspath(path), f), box=None, set='folder', id=f) for f in fs]
            continue
        if not os.path.isfile(path):
            raise SystemExit(f'missing frame: {path}')
        out.append(
            dict(path=os.path.abspath(path), box=parse_box(box) if box else None, set='file', id=os.path.basename(path))
        )
    return out


def resolve(name, roots):
    """the one file `name` (R52_xxxx.CR3) under the scoped roots (folders searched one level deep, never a walk of the whole raws tree:
    names repeat across cards). Raises SystemExit when it is missing or ambiguous; returns the absolute path"""
    hits = []
    for r in roots:
        for d in (r, *[os.path.join(r, x) for x in sorted(os.listdir(r)) if os.path.isdir(os.path.join(r, x))]):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                hits.append(os.path.abspath(p))
    hits = sorted(set(hits))
    if not hits:
        raise SystemExit(f'missing: {name} under {roots}')
    if len(hits) > 1:
        raise SystemExit(f'ambiguous: {name} matches {hits}; name the folder')
    return hits[0]


def sha256(path, limit=None):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        n = 0
        while chunk := f.read(1 << 20):
            h.update(chunk)
            n += len(chunk)
            if limit and n >= limit:
                break
    return h.hexdigest()


# ---- pool, files, processes ------------------------------------------------------------------------------------------


def _pool_init(tree):
    use_tree(tree)


def pmap(fn, items, procs=None, tree=None):
    """[fn(item)] over a fork pool whose workers import the runtime from tree; procs defaults to the CPUs this process may use (taskset).
    fn must be a module-level function that turns its own errors into a result (an error row), never raises. Order follows items."""
    from field import cpus

    procs = procs or max(1, min(cpus.usable(), len(items)))
    if procs <= 1 or len(items) <= 1:
        return [fn(x) for x in items]
    with mp.get_context('fork').Pool(procs, initializer=_pool_init, initargs=(tree,)) as pool:
        out = [None] * len(items)
        for k, (i, r) in enumerate(
            pool.imap_unordered(_indexed, [(fn, i, x) for i, x in enumerate(items)], chunksize=1), 1
        ):
            out[i] = r
            if k % 20 == 0 or k == len(items):
                print(f'  {k}/{len(items)}', file=sys.stderr, flush=True)
        return out


def _indexed(job):
    fn, i, x = job
    return i, fn(x)


def write_json(path, obj):
    """atomic JSON write (tmp + replace), so a killed run never leaves half a file"""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f, indent=1, default=str)
    os.replace(tmp, path)


def descendants(pid):
    """every process below pid, now (Linux /proc)"""
    kids = {}
    for d in os.listdir('/proc'):
        if d.isdigit():
            try:
                with open(f'/proc/{d}/stat') as f:
                    kids.setdefault(int(f.read().rsplit(')', 1)[1].split()[1]), []).append(int(d))
            except (OSError, ValueError, IndexError):
                pass
    out, todo = [], [pid]
    while todo:
        for c in kids.get(todo.pop(), []):
            out.append(c)
            todo.append(c)
    return out


def alive(pid):
    try:
        with open(f'/proc/{pid}/stat') as f:
            return f.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except OSError:
        return False


def stop_tree(pid, waits=(15, 10)):
    """stop a process and everything it started, by PID only: snapshot the descendants, SIGINT, then SIGTERM; then SIGTERM to the
    descendants still alive (forkserver workers). Returns the number still alive. Refuses nothing by name; never pkill"""
    kids = descendants(pid)
    for sig, w in ((signal.SIGINT, waits[0]), (signal.SIGTERM, waits[1])):
        if not alive(pid):
            break
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            break
        end = time.monotonic() + w
        while alive(pid) and time.monotonic() < end:
            time.sleep(0.2)
    left = [p for p in kids if alive(p)]
    for p in left:
        try:
            os.kill(p, signal.SIGTERM)
        except ProcessLookupError:
            pass
    end = time.monotonic() + waits[1]
    while any(alive(p) for p in left) and time.monotonic() < end:
        time.sleep(0.2)
    return sum(alive(p) for p in left)


def check_port(port, owner=False):
    """refuse the owner's ports always, and any port outside the agent range unless owner=True (8120/8121, on the owner's request)"""
    if port in RESERVED_PORTS:
        raise SystemExit(f'port {port} is reserved for the owner')
    if port not in AGENT_PORTS and not (owner and port in OWNER_PORTS):
        raise SystemExit(f'port {port}: use 8101-8119 (agents) or 8120/8121 with --owner-facing')


def level_of(S):
    if S is None:
        return None
    return LEVELS[0] if S >= BANDS[0] else LEVELS[1] if S >= BANDS[1] else LEVELS[2] if S >= BANDS[2] else LEVELS[3]


def fmt(v, nd=3):
    if v is None:
        return '-'
    if isinstance(v, float):
        return f'{v:.{nd}f}'
    if isinstance(v, (list, tuple)):
        return ','.join(fmt(x, nd) for x in v)
    return str(v)


def table(rows, cols, nd=3):
    """a markdown table of dict rows"""
    out = ['| ' + ' | '.join(cols) + ' |', '|' + '---|' * len(cols)]
    for r in rows:
        out.append('| ' + ' | '.join(fmt(r.get(c), nd) for c in cols) + ' |')
    return '\n'.join(out)
