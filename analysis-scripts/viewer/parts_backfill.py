#!/usr/bin/env python3
"""Subject parts (field/parts.py) for frames the viewer's detector pass already did, as a batch.

The viewer computes the parts in its detector pass, with YOLO or after it. This script does the same for a
state directory's detector journal (subject.jsonl) without a running viewer: every frame whose YOLO result
is current (frame.source_versions) and whose parts are missing or from an older version (src_v['parts'] !=
frame.parts_version()) gets its parts from the stored YOLO box and mask (frame.subject_sources with
sources=('parts',) and yolo_prior), and one journal entry per frame is appended (sig, sources [], src_v
{'parts'}, ms {'parts'}, the pt_* columns): the viewer merges it on its next start. It is also the benchmark
of the stage: wall time, ms per frame, the time split and the counts per class and verdict level.

Stop the viewer that uses the state directory first: the viewer and this script must not append to the
same journal at once. --dry-run computes and reports without writing.

    MAGPIE_DATA=<data root> <detector venv>/bin/python analysis-scripts/viewer/parts_backfill.py \\
        --state-dir <viewer state dir> [--under <folder>] [--jobs 16] [--limit N] [--dry-run] [--out rows.json]

Journal entries from before the parts stage hold no subject class: for those the workers run the detector once
more on the subject box (parts.subject_class), through one shared GPU session when the detector is ncnn.

Exit status 1 when no frame could be processed.
"""

import argparse
import collections
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)


def _init():
    os.environ.setdefault('MAGPIE_ORT_THREADS', '1')  # one onnxruntime thread per worker: the pool fills the cores


def _work(f):
    import af_field

    t0 = time.perf_counter()
    r = af_field.subject_work(f, False, ('parts',))
    r['_wall'] = (time.perf_counter() - t0) * 1e3
    r['_sig'] = f['sig']
    return r


def _jsonable(v):
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if hasattr(v, 'item'):
        return _jsonable(v.item())
    return v


def load_journal(path):
    cur = {}
    with open(path, 'rb') as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or not isinstance(e.get('sig'), str):
                continue
            o = cur.setdefault(e['sig'], {})
            for k, v in e.items():
                if k in ('src_v', 'masks', 'ms') and isinstance(v, dict):
                    o[k] = {**(o.get(k) or {}), **v}
                else:
                    o[k] = v
    return cur


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--state-dir', required=True, help='viewer state directory (subject.jsonl, cache.json)')
    ap.add_argument('--under', default='', help='only frames whose path lies under this folder')
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 4)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--all', action='store_true', help='also frames whose parts are current')
    ap.add_argument(
        '--redo-class',
        action='store_true',
        help='ignore the stored class (pt_coco) and run the detector for it again (benchmark)',
    )
    ap.add_argument('--dry-run', action='store_true', help='compute and report, do not append to the journal')
    ap.add_argument('--out', default='', help='also write the computed rows (pt_* columns, timings) as JSON')
    a = ap.parse_args()

    from field import frame, parts

    if not parts.can_run():
        sys.exit(f'parts stage cannot run: onnxruntime or the pose models missing ({parts.status()})')
    jpath = os.path.join(a.state_dir, 'subject.jsonl')
    cur = load_journal(jpath)
    yv, pv, cv = frame.source_versions()['yolo'], frame.parts_version(), frame.source_versions()['camera']
    cache = {}
    cpath = os.path.join(a.state_dir, 'cache.json')
    if os.path.exists(cpath):
        with open(cpath) as fh:
            cache = json.load(fh)
    under = os.path.abspath(a.under) + os.sep if a.under else ''
    todo = []
    for s, e in sorted(cur.items()):
        sv = e.get('src_v') or {}
        if sv.get('yolo') != yv or (sv.get('parts') == pv and not a.all):
            continue
        path = s.split(':', 1)[1].rsplit(':', 2)[0]
        if under and not path.startswith(under):
            continue
        box = e.get('subj_box')
        try:
            box = [float(v) for v in box.split(',')] if isinstance(box, str) and box else None
        except ValueError:
            box = None
        sm = {
            k: e.get('fa_' + k)
            for k in ('sm_es_c50_all', 'sm_es_n50_all', 'sm_ob_q25_all', 'sm_tiles_q', 'sm_tiles_meas', 'sm_tiles_rej')
        }
        sm = {k: (math.nan if v is None else v) for k, v in sm.items()}
        c = None if a.redo_class else e.get('pt_coco')
        iso = (cache.get(s) or {}).get('iso')
        todo.append(
            dict(
                sig=s,
                path=path,
                dir=os.path.basename(os.path.dirname(path)),
                file=os.path.basename(path),
                box=box,
                prev=None,
                frozen=False,
                iso=float(iso) if isinstance(iso, (int, float)) else math.nan,
                cam_mask=(e.get('masks') or {}).get('camera') if sv.get('camera') == cv else None,
                yolo_prior=dict(
                    box=box,
                    mask=(e.get('masks') or {}).get('yolo', ''),
                    cls=int(c) if isinstance(c, (int, float)) else None,
                    sm=sm if math.isfinite(sm['sm_tiles_q']) else None,
                ),
            )
        )
    if a.limit:
        todo = todo[: a.limit]
    print(f'{len(todo)} frames to do ({len(cur)} journal entries; parts version {pv})', flush=True)
    if not todo:
        return
    if any(j['yolo_prior']['cls'] is None for j in todo):
        # journal entries from before the parts stage hold no class: the workers run the detector once more on
        # the subject box (parts.subject_class); share one GPU session between them, as the viewer does
        import af_field
        from field import det_backend, subject

        if af_field.det_open('fast') is not None and str(subject._info.get('providers', [''])[0]).startswith('ncnn'):
            subject._sess = subject._sess1 = None
            det_backend.serve_in_process()
    t0 = time.time()
    rows = []
    fh = None if a.dry_run else open(jpath, 'a')
    with ProcessPoolExecutor(a.jobs, initializer=_init) as pool:
        for k, r in enumerate(pool.map(_work, todo, chunksize=4)):
            rows.append(r)
            if fh is not None and 'parts' in (r.get('src_v') or {}):
                e = dict(
                    sig=r['_sig'],
                    t=time.strftime('%Y-%m-%d %H:%M:%S'),
                    sources=[],
                    src_v={'parts': r['src_v']['parts']},
                    ms={'parts': r['ms'].get('parts')},
                )
                e.update({c: r.get(c) for c in list(parts.COLS) + ['pt_coco']})
                fh.write(json.dumps({kk: _jsonable(v) for kk, v in e.items()}, allow_nan=False) + '\n')
            if k % 500 == 0:
                print(k, round(time.time() - t0, 1), flush=True)
    if fh is not None:
        fh.close()
    wall = time.time() - t0
    ok = [r for r in rows if 'parts' in (r.get('src_v') or {})]
    print(
        f'wall {wall:.1f} s for {len(rows)} frames, {1e3 * wall / len(rows):.1f} ms/frame wall with {a.jobs} jobs; '
        f'{len(rows) - len(ok)} without a result',
        flush=True,
    )

    def med(xs):
        xs = sorted(x for x in xs if isinstance(x, (int, float)) and math.isfinite(x))
        return (xs[len(xs) // 2], xs[int(0.9 * (len(xs) - 1))], len(xs)) if xs else (math.nan, math.nan, 0)

    for name, key in (
        ('worker total', '_wall'),
        ('parts stage (ms[parts])', None),
        ('class recovery (detector)', '_t_cls'),
        ('pose model', '_t_pose'),
        ('part measurement', '_t_meas'),
    ):
        vals = [r['ms'].get('parts') for r in ok] if key is None else [r.get(key) for r in ok]
        m, p90, n = med(vals)
        print(f'  {name:26s} median {m:7.1f} ms  p90 {p90:7.1f} ms  (n {n})')
    import field.subject as S

    cnt = collections.Counter(
        (
            r.get('pt_cls') or '-',
            S.COCO[r['pt_coco']] if isinstance(r.get('pt_coco'), int) and 0 <= r['pt_coco'] < len(S.COCO) else 'none',
        )
        for r in ok
    )
    print('class (parts kind, detector class):', dict(cnt.most_common()))
    lv = collections.Counter(parts.part_verdict(r)[0] or parts.part_verdict(r)[2] for r in ok)
    print('verdict level:', dict(lv.most_common()))
    have = collections.Counter(l for r in ok for l in parts.LEVELS if r.get(f'pt_{l}_box'))
    print('levels with a box:', dict(have))
    if a.out:
        keep = list(parts.COLS) + ['pt_coco', '_t_cls', '_t_pose', '_t_meas', '_wall', '_sig', 'error']
        with open(a.out, 'w') as fo:
            json.dump([{k: _jsonable(r.get(k)) for k in keep} for r in rows], fo)
    if not ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
