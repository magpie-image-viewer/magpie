#!/usr/bin/env python3
"""Equivalence checks of the viewer's subject sources (Subject mode, docs/superpowers/specs/2026-09-26-subject-mode-design.md).

--offline (Task 6): on N frames of the subject test set (tools/subject/prep.py meta.jsonl)
  - frame.subject_sources' YOLO columns (fa_s_*, fa_z_*, subj_box) equal frame.subject_features bit for bit;
  - Camera and Hybrid are deterministic (two runs equal) and their Subject-mode features equal a fresh
    subject_cpu.mask_features run on the unpacked journal mask (what the library view does);
  - the sources list: all three with the detector; Camera only without it (a child process with
    R52_SUBJECT=0); af_field.subject_work(f, sources=...) returns the same row.

    R52_SUBJECT_CLASSES=bird R52_SHARPLIB=<r52-sharplib build> <detector venv>/bin/python \
        analysis-scripts/viewer/subject_equiv.py --offline [--n 20]

--journal J (Task 12): every journal row (the viewer's subject.jsonl of a scratch-state viewer) equals an
  offline frame.subject_sources run of the same frame, for every source the row carries.

    ... subject_equiv.py --journal STATE/subject.jsonl --cache STATE/cache.json [--n 40]

Exit status 1 when a check fails.
"""
import argparse, json, math, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

SSD = '$R52_DATA'
SET = f'{SSD}/subject_cpu/set'
fails = []


def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what, flush=True)
    if not ok:
        fails.append(what)


def same(a, b):
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return a == b


def diff_keys(a, b, keys):
    return [k for k in keys if not same(a.get(k), b.get(k))]


def frames(n):
    meta = [json.loads(l) for l in open(f'{SET}/meta.jsonl')]
    meta = meta[::max(1, len(meta) // n)][:n]
    return [dict(path=m['path'], dir=m['dir'], file=m['file'], box=m['box'], prev=m['prev'], frozen=m['frozen'],
                 iso=float('nan')) for m in meta]


def sources_only(n):
    """child process (R52_SUBJECT=0): the sources list of each frame, as JSON on stdout"""
    import af_field
    from field import focus_abs
    print(json.dumps([af_field.subject_work(f, sources=focus_abs.SOURCES).get('sources') for f in frames(n)]))


def offline(n):
    import af_field
    from field import cr3, focus_abs, frame, subject, subject_cpu, tjdec
    if not subject.available():
        sys.exit('no detector: run with the detector venv')
    if not subject_cpu.available():
        sys.exit('libsharp Subject mode not available: ' + subject_cpu.library_status())
    fs = frames(n)
    yk = ['subj_box'] + list(focus_abs.SUBJECT_KEYS)
    bad_y, bad_det, bad_sm, bad_src, bad_work, n_fb = [], [], [], [], [], 0
    for f in fs:
        head, jpg = cr3.read_cr3(f['path'])
        W, H, _ = tjdec.header(jpg)
        ref = frame.subject_features(jpg, f['box'], f['prev'], W, H, f['frozen'])
        a = frame.subject_sources(jpg, f['box'], f['prev'], W, H, f['frozen'], context=True)
        b = frame.subject_sources(jpg, f['box'], f['prev'], W, H, f['frozen'])
        if diff_keys(ref, a, yk):
            bad_y.append((f['file'], diff_keys(ref, a, yk)))
        if a['sources'] != list(focus_abs.SOURCES):
            bad_src.append((f['file'], a['sources']))
        keys = [k for k in a if k not in ('ms', '_ctx') and not k.endswith('sm_ms')]
        if diff_keys(a, b, keys):
            bad_det.append((f['file'], diff_keys(a, b, keys)))
        n_fb += a.get('hs_fallback', 0)
        g, o = a['_ctx']['gray'], a['_ctx']['origin']
        for s in a['sources']:
            u = subject_cpu.unpack_mask(a['masks'][s])
            if u is None:
                continue
            c = subject_cpu.sm_region(u, W, H)
            y = tjdec.decode_gray(jpg, c)           # own decode of the crop: the union decode's slice must equal it
            sm = subject_cpu.mask_features(y, c[:2], u, float('nan'))
            cols = focus_abs.sm_cols(s)
            d = [k for k in subject_cpu.SM_KEYS if k != 'sm_ms' and not same(sm[k], a[cols[k]])]
            if d:
                bad_sm.append((f['file'], s, d))
        w = af_field.subject_work(f, sources=focus_abs.SOURCES)
        dk = [k for k in keys if k in a and not same(a[k], w.get(k))]
        if w.get('error') or dk:
            bad_work.append((f['file'], w.get('error'), dk))
    print(f'     {len(fs)} frames; Hybrid fell back to the YOLO mask on {n_fb}')
    check(not bad_y, f'YOLO columns equal frame.subject_features bit for bit {bad_y[:3]}')
    check(not bad_src, f'all three sources computed with the detector {bad_src[:3]}')
    check(not bad_det, f'two runs give the same features (deterministic) {bad_det[:3]}')
    check(not bad_sm, f'Subject-mode features reproduce from the packed mask and an own crop decode {bad_sm[:3]}')
    check(not bad_work, f'af_field.subject_work(f, sources) returns the same row {bad_work[:3]}')
    env = dict(os.environ, R52_SUBJECT='0')
    p = subprocess.run([sys.executable, __file__, '--sources-only', '--n', str(n)], env=env, capture_output=True,
                       text=True, timeout=1800)
    try:
        lists = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        lists = None
        print(p.stderr[-2000:])
    check(lists is not None and all(x == ['camera'] for x in lists),
          f'without the detector (R52_SUBJECT=0) only Camera runs ({None if lists is None else lists[:3]})')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--sources-only', action='store_true', help=argparse.SUPPRESS)
    ap.add_argument('--n', type=int, default=20)
    a = ap.parse_args()
    if a.sources_only:
        return sources_only(a.n)
    if a.offline:
        offline(a.n)
    else:
        ap.error('nothing to do (--offline)')
    print('FAILED: ' + '; '.join(fails) if fails else 'all passed')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
