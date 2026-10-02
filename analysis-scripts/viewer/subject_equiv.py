#!/usr/bin/env python3
"""Equivalence checks of the viewer's subject sources (Subject mode, notes/superpowers/specs/2026-09-26-subject-mode-design.md).

--offline (Task 6): on N frames of the subject test set (tools/subject/prep.py meta.jsonl)
  - frame.subject_sources' YOLO columns (fa_s_*, fa_z_*, subj_box) equal frame.subject_features bit for bit;
  - the runs are deterministic (two runs equal) and every source's Subject-mode features equal a fresh
    subject_cpu.mask_features run on the unpacked journal mask with subject_cpu.source_exclusion against the
    journal's Camera mask (what the library view does);
  - a YOLO-only run gives the same YOLO columns, with its own Camera finder run and with the Camera mask passed
    in (cam_mask, as the viewer's detector worker gets it);
  - Hybrid (h2) equals subject_cpu.hybrid called with the Camera source's mask, and a Hybrid-only run gives the
    same Hybrid columns and mask as the run of all three (Hybrid runs the Camera finder itself);
  - the sources list: all three with the detector; Camera only without it (a child process with
    MAGPIE_SUBJECT=0); af_field.subject_work(f, sources=...) returns the same row.

    MAGPIE_SHARPLIB=<sharplib build> <detector venv>/bin/python \
        analysis-scripts/viewer/subject_equiv.py --offline [--n 20]

--journal J (Task 12): every journal row (the viewer's subject.jsonl of a scratch-state viewer) equals an
  offline frame.subject_sources run of the same frame, for every source the row carries.

    MAGPIE_NCNN_FP16=1 ... subject_equiv.py --journal STATE/subject.jsonl [--cache STATE/cache.json] [--n 12]
        [--save rows.json]          (the viewer's default fast mode is ncnn fp16)
    python3 subject_equiv.py --journal STATE/subject.jsonl --rows rows.json    (no detector: saved offline rows)

Exit status 1 when a check fails.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, json, math, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

SSD = PATHS.DATA
SET = f'{SSD}/subject_cpu/set'
fails = []


def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what, flush=True)
    if not ok:
        fails.append(what)


def same(a, b):
    """equal, NaN equal to NaN; the journal stores NaN as JSON null"""
    nan = lambda v: v is None or (isinstance(v, float) and math.isnan(v))
    if nan(a) and nan(b):
        return True
    return a == b


def diff_keys(a, b, keys):
    return [k for k in keys if not same(a.get(k), b.get(k))]


def frames(n):
    meta = [json.loads(l) for l in open(f'{SET}/meta.jsonl')]
    meta = meta[:: max(1, len(meta) // n)][:n]
    return [
        dict(
            path=m['path'],
            dir=m['dir'],
            file=m['file'],
            box=m['box'],
            prev=m['prev'],
            frozen=m['frozen'],
            iso=float('nan'),
        )
        for m in meta
    ]


def sources_only(n):
    """child process (MAGPIE_SUBJECT=0): the sources list of each frame, as JSON on stdout"""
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
    bad_hc, bad_ho, bad_yo, n_how = [], [], [], 0
    ycols = list(focus_abs.src_cols('yolo').values()) + [
        v for k, v in focus_abs.sm_cols('yolo').items() if not k.endswith('ms')
    ]
    hcols = (
        list(focus_abs.src_cols('hybrid').values())
        + [v for k, v in focus_abs.sm_cols('hybrid').items() if not k.endswith('ms')]
        + ['hs_fallback', 'hs_fconf']
    )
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
            y = tjdec.decode_gray(jpg, c)  # own decode of the crop: the union decode's slice must equal it
            xm = subject_cpu.source_exclusion(s, u, a['masks'].get('camera'))  # as the library view does
            sm = subject_cpu.mask_features(y, c[:2], u, float('nan'), exclude=xm)
            cols = focus_abs.sm_cols(s)
            d = [k for k in subject_cpu.SM_KEYS if k != 'sm_ms' and not same(sm[k], a[cols[k]])]
            if d:
                bad_sm.append((f['file'], s, d))
        # Hybrid composition: the Camera mask handed to subject_cpu.hybrid, as subject_sources does
        R, sc, Rs = subject_cpu.region_grid(f['box'], f['prev'], W, H, f['frozen'])
        rgb = tjdec.decode(jpg, Rs, scale=sc, gray=False)
        y = a['_ctx']['subs'].get('yolo')
        if y is not None:
            c = subject_cpu.camera(rgb, R, sc, f['box'])
            ym = subject_cpu.yolo_region_mask(y, R, sc, rgb.shape)
            hy = (
                subject_cpu.hybrid(rgb, R, sc, y['box'], ym, y['conf'], c['mask'] if c['conf'] > 0 else None)
                if ym.any()
                else None
            )
            n_how += hy['how'] if hy else 0
            sub = hy['sub'] if hy and hy['sub'] is not None else y
            fm = subject_cpu.full_mask(sub)
            if (subject_cpu.pack_mask(fm[4], fm[0], fm[1]) if fm is not None else '') != a['masks']['hybrid']:
                bad_hc.append(f['file'])
        ho = frame.subject_sources(jpg, f['box'], f['prev'], W, H, f['frozen'], sources=('hybrid',))
        d = (
            diff_keys(a, ho, hcols)
            + (['mask'] if ho['masks'].get('hybrid') != a['masks']['hybrid'] else [])
            + (['src_v'] if ho['src_v'].get('hybrid') != a['src_v']['hybrid'] else [])
        )
        if ho['sources'] != ['hybrid'] or d:
            bad_ho.append((f['file'], ho['sources'], d[:4]))
        # YOLO only: the Camera finder runs for the exclusion reference; with the journal's Camera mask (cam_mask,
        # as the viewer's detector worker gets it) it does not run, and the columns must be the same
        for cm in (None, a['masks'].get('camera', '')):
            yo = frame.subject_sources(jpg, f['box'], f['prev'], W, H, f['frozen'], sources=('yolo',), cam_mask=cm)
            d = (
                diff_keys(a, yo, ycols)
                + (['mask'] if yo['masks'].get('yolo') != a['masks']['yolo'] else [])
                + (['src_v'] if yo['src_v'].get('yolo') != a['src_v']['yolo'] else [])
            )
            if yo['sources'] != ['yolo'] or d:
                bad_yo.append((f['file'], 'cam_mask' if cm is not None else 'own', d[:4]))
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
    check(not bad_hc, f'Hybrid mask equals subject_cpu.hybrid with the Camera mask (used on {n_how}) {bad_hc[:3]}')
    check(not bad_ho, f'a Hybrid-only run equals the Hybrid columns of the full run {bad_ho[:3]}')
    check(
        not bad_yo,
        f'a YOLO-only run (own Camera finder, or the Camera mask passed in) equals the YOLO columns of '
        f'the full run {bad_yo[:3]}',
    )
    env = dict(os.environ, MAGPIE_SUBJECT='0')
    p = subprocess.run(
        [sys.executable, __file__, '--sources-only', '--n', str(n)],
        env=env,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    try:
        lists = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        lists = None
        print(p.stderr[-2000:])
    check(
        lists is not None and all(x == ['camera'] for x in lists),
        f'without the detector (MAGPIE_SUBJECT=0) only Camera runs ({None if lists is None else lists[:3]})',
    )


def journal(jpath, cpath, n, save=None, rows_path=None):
    """every source of up to n journal rows equals an offline af_field.subject_work run of the same frame (the
    geometry rebuilt from the viewer's cache rows as the viewer does: burst.analyse, af_field.det_geometry).
    Run it with the viewer's detector mode (fast: MAGPIE_NCNN_FP16=1). save: also write the offline rows as JSON;
    rows_path: compare with offline rows saved earlier (no detector needed)"""
    import pandas as pd
    import af_field
    from field import burst as B, focus_abs

    cache = json.load(open(cpath))
    jr = {}
    for line in open(jpath):
        e = json.loads(line)
        cur = jr.setdefault(e['sig'], {})
        for k, v in e.items():  # later values win; sources and the per-source dicts merge
            if k == 'sources':
                cur[k] = sorted(set(cur.get(k, [])) | set(v))
            elif k in ('src_v', 'masks', 'ms') and isinstance(v, dict):
                cur[k] = {**cur.get(k, {}), **v}
            else:
                cur[k] = v
    rows = [r for s, r in cache.items() if s in jr and 'error' not in r]
    df = pd.DataFrame(rows)
    for c, v in af_field.NOBOX_COLS.items():
        if c not in df.columns:
            df[c] = v
    geo = {g['path']: g for g in af_field.det_geometry(B.analyse(df, B.GAP))}
    by_path = {r['path']: s for s, r in cache.items()}
    paths = sorted(p for p in geo if by_path.get(p) in jr)
    paths = paths[:: max(1, len(paths) // n)][:n]
    saved = json.load(open(rows_path)) if rows_path else None
    if saved is not None:
        paths = [p for p in sorted(saved) if by_path.get(p) in jr]
    bad, n_cmp, out = [], dict.fromkeys(focus_abs.SOURCES, 0), {}
    SRC_COLS = {
        x: list(focus_abs.src_cols(x).values())
        + [focus_abs.sm_cols(x)[k] for k in focus_abs.sm_cols(x) if not k.endswith('ms')]
        for x in focus_abs.SOURCES
    }
    SRC_COLS['hybrid'] += ['hs_fallback', 'hs_fconf']
    for p in paths:
        e = jr[by_path[p]]
        w = saved[p] if saved is not None else af_field.subject_work(geo[p], sources=e['sources'])
        out[p] = {k: v for k, v in w.items() if k != '_ctx'}
        for x in e['sources']:
            if x not in (w.get('sources') or []):
                bad.append((os.path.basename(p), x, 'did not run offline'))
                continue
            n_cmp[x] += 1
            d = [k for k in SRC_COLS[x] if k in e and not same(e[k], w.get(k))]
            if e['masks'].get(x) != w['masks'].get(x):
                d.append('mask')
            if e['src_v'].get(x) != w['src_v'].get(x):
                d.append('src_v')
            if d:
                bad.append((os.path.basename(p), x, d[:6]))
    if save:
        json.dump(out, open(save, 'w'), default=str)
    print(f'     {len(paths)} frames; compared per source: {n_cmp}')
    check(not bad and sum(n_cmp.values()) > 0, f'journal rows equal an offline run for every source {bad[:4]}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--journal', help='the viewer\'s subject.jsonl (scratch state dir)')
    ap.add_argument('--cache', help='the viewer\'s cache.json (with --journal)')
    ap.add_argument('--save', help='with --journal: write the offline rows as JSON')
    ap.add_argument('--rows', help='with --journal: compare with offline rows written earlier by --save')
    ap.add_argument('--sources-only', action='store_true', help=argparse.SUPPRESS)
    ap.add_argument('--n', type=int, default=20)
    a = ap.parse_args()
    if a.sources_only:
        return sources_only(a.n)
    if a.offline:
        offline(a.n)
    elif a.journal:
        journal(a.journal, a.cache or os.path.join(os.path.dirname(a.journal), 'cache.json'), a.n, a.save, a.rows)
    else:
        ap.error('nothing to do (--offline or --journal)')
    print('FAILED: ' + '; '.join(fails) if fails else 'all passed')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
