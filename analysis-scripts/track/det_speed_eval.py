# SPDX-License-Identifier: GPL-3.0-or-later
"""Detector speed spike (RESEARCH, THROWAWAY: not imported by the runtime; run it with the repo venv, numpy only).

Question: can the Detector Tracker run fast enough by default with an fp16 detector and/or a smaller YOLO11 model,
at the current 640 px input (field/subject.py DET_LONG)? Conditions: m / s / n (yolo11{m,s,n}-seg, exported to ncnn by
tools/det_export_ncnn.py) crossed with MAGPIE_DET_MODE exact (fp32) / fast (ncnn fp16 on the Vulkan GPU). Each
condition is one process (the detector session is opened once from the environment), so run the stages one by one:

    python det_speed_eval.py run m_exact --models DIR --out DIR      # also: m_fast s_exact s_fast n_exact n_fast
    python det_speed_eval.py report --out DIR                        # tables from the JSON of every condition

Stage `seeds` prints the m_exact detections of each burst's first frame to pick the seed boxes (SEEDS below).
Stage `run` times the whole-frame detector call (first 20 frames of every burst pooled, one warm-up call first), runs
track.track (nn=True, the Detector Tracker, the same seed boxes in every condition), counts and times the tracker's
own detector calls, measures the Subject Score (track.measure) on every tracked frame and saves everything as JSON.
Stage `report` computes, per condition: hit rate against two AGENT references (not human truth): (a) the m_exact
tracker's boxes, (b) a detector chain walked over the m_exact whole-frame detections (a re-implementation: the
original chain walk of notes/2026-10-03-nano-eval.md is not in the repository); hit = IoU >= 0.5. Paired difference
against m_exact with a bootstrap over bursts (20000 resamples, pooled hits / scored frames), lost frames, detections
per frame and detection recall against the m_exact detections, Subject Score level flips, timings, ISO split.
Reads CR3 files only (read only); the raw folders are never written."""

import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = '/home/yaro/r52-raws/park1'
BURSTS = [  # name, folder, first, last (frame numbers)
    ('crow', '101EOSR5', 3242, 3280),
    ('bldg', '100EOSR5', 6731, 6769),
    ('sparrow', '100EOSR5', 7519, 7556),
    ('pan142', '101EOSR5', 142, 184),
    ('pan329', '101EOSR5', 329, 351),
    ('pan687', '101EOSR5', 687, 711),
    ('pan730', '101EOSR5', 730, 757),
]
# seed boxes on each burst's first frame (full-resolution px x0, y0, x1, y1), filled from the `seeds` stage
SEEDS = {  # the m_exact pick in a 3000 px region around the AF box; pan730: hand-placed (the detector misses the bird)
    'crow': (3882, 2132, 4471, 3293),
    'bldg': (3204, 2203, 4126, 2785),
    'sparrow': (3734, 2359, 4787, 3176),
    'pan142': (3997, 2655, 4572, 3638),
    'pan329': (2522, 2273, 3543, 3123),
    'pan687': (3687, 2484, 4489, 2945),
    'pan730': (3830, 2650, 4190, 3250),
}
CONDS = {
    'm_exact': ('yolo11m-seg', 'exact'),
    'm_exact2': ('yolo11m-seg', 'exact'),  # a second m_exact run: the run-to-run noise floor
    'm_fast': ('yolo11m-seg', 'fast'),
    's_exact': ('yolo11s-seg', 'exact'),
    's_fast': ('yolo11s-seg', 'fast'),
    'n_exact': ('yolo11n-seg', 'exact'),
    'n_fast': ('yolo11n-seg', 'fast'),
}
BASE = 'm_exact'
MICRO_N = 20  # frames of the whole-frame detector microbench
ISO_BANDS = (('<1600', 0, 1600), ('1600-6399', 1600, 6400), ('>=6400', 6400, 1e9))


def path_of(folder, n):
    return os.path.join(ROOT, folder, f'R52_{n:04d}.CR3')


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


def setup(cond, models):
    """set the detector environment of cond before field.subject is imported"""
    stem, mode = CONDS[cond]
    os.environ['MAGPIE_MODELS'] = models
    os.environ['MAGPIE_SUBJECT_MODEL'] = os.path.join(models, stem + '.onnx')
    os.environ['MAGPIE_DET_MODE'] = mode
    os.environ.pop('MAGPIE_NCNN_FP16', None)
    os.environ.setdefault('MAGPIE_SHARPLIB', '/home/yaro/personal-repos/r52-viewer/sharplib/build')
    os.environ.setdefault('MAGPIE_CANON_CRXFAST', '/home/yaro/personal-repos/r52-viewer/crxfast/build')


def load_burst(folder, a, b):
    """-> [(path, jpeg bytes, W, H, row)] of frames a..b; row holds the EXIF keys track.measure takes"""
    from field import cr3, fastmeta, tjdec

    out = []
    for n in range(a, b + 1):
        p = path_of(folder, n)
        head, jpg = cr3.read_cr3(p)
        W, H, _ = tjdec.header(jpg)
        m = fastmeta.meta(head, path=p, extra=True)
        row = dict(
            iso=m.get('ISO'),
            Model=m.get('Model'),
            img_w=W,
            img_h=H,
            file=os.path.basename(p),
            dir=folder,
            HighISONoiseReduction=m.get('HighISONoiseReduction'),
            PictureStyle=m.get('PictureStyle'),
            Sharpness=m.get('Sharpness'),
            fnum=m.get('FNumber'),
            fl=m.get('FocalLength'),
        )
        out.append((p, jpg, W, H, row))
    return out


def seeds_stage(models):
    """print, for the first frame of each burst, the AF box and the m_exact detections inside a 3000 px region around
    the AF box centre (the whole frame is too coarse at 640 px for the small birds of the pan bursts)"""
    setup(BASE, models)
    from field import cr3, fastmeta, meta, tjdec, track

    for name, folder, a, b in BURSTS:
        p = path_of(folder, a)
        head, jpg = cr3.read_cr3(p)
        W, H, _ = tjdec.header(jpg)
        m = fastmeta.meta(head, path=p, extra=True)
        afb = meta.af_boxes(m, W, H)
        print(name, W, H, 'iso', m.get('ISO'), 'AF boxes', [[int(v) for v in x] for x in afb[:3]])
        cx, cy = (
            (np.mean([(x[0] + x[2]) / 2 for x in afb]), np.mean([(x[1] + x[3]) / 2 for x in afb]))
            if afb
            else (W / 2, H / 2)
        )
        R = (max(0, cx - 1500), max(0, cy - 1500), min(W, cx + 1500), min(H, cy + 1500))
        for d in track.detections(jpg, R):
            print('   ', [int(v) for v in d['box']], d['cls'], round(float(d['conf']), 3))


def run_stage(cond, models, out):
    setup(cond, models)
    from field import subject, track

    assert subject.session() is not None, 'no detector session'
    info = dict(subject._info)
    print(cond, info, flush=True)
    calls = []
    orig = track.detections

    def timed(jpg, R):
        t = time.perf_counter()
        r = orig(jpg, R)
        calls.append(1e3 * (time.perf_counter() - t))
        return r

    track.detections = timed
    res = dict(cond=cond, info=info, load_before=os.getloadavg(), bursts={})
    micro = []
    t_all = time.perf_counter()
    for name, folder, a, b in BURSTS:
        if name not in SEEDS:
            raise SystemExit(f'no seed for {name}')
        frames = load_burst(folder, a, b)
        n = len(frames)
        dets, dms = [], []
        for i, (p, jpg, W, H, row) in enumerate(frames):  # whole-frame detection of every frame, timed
            subject._region_memo.clear()
            if not micro and i == 0:
                orig(jpg, (0, 0, W, H))  # warm-up call (model load, first Vulkan dispatch)
                subject._region_memo.clear()
            t = time.perf_counter()
            d = orig(jpg, (0, 0, W, H))
            ms = 1e3 * (time.perf_counter() - t)
            dms.append(ms)
            if len(micro) < MICRO_N:
                micro.append(ms)
            dets.append([dict(box=[float(v) for v in x['box']], cls=int(x['cls']), conf=float(x['conf'])) for x in d])
        subject._region_memo.clear()
        calls.clear()
        read = lambda i: (frames[i][1], frames[i][2], frames[i][3])
        t = time.perf_counter()
        trk = track.track(read, n, 0, SEEDS[name], nn=True)
        wall = 1e3 * (time.perf_counter() - t)
        tcalls = list(calls)
        rows = []
        for i, r in enumerate(trk):
            e = dict(
                frame=a + i,
                iso=frames[i][4]['iso'],
                box=None if r['box'] is None else [float(v) for v in r['box']],
                how=r['how'],
            )
            if r['box'] is not None and r['how'] not in ('out', 'lost'):
                try:
                    m = track.measure(frames[i][0], frames[i][1], frames[i][4], r['box'])
                    e.update(level=m.get('level'), p=m.get('p'))
                except Exception as ex:  # a measure failure is recorded, not hidden
                    e.update(level='error', err=str(ex)[:80])
            rows.append(e)
        res['bursts'][name] = dict(
            n=n, dets=dets, det_ms=dms, track=rows, wall_ms=wall, tracker_calls=len(tcalls), tracker_call_ms=tcalls
        )
        print(
            f'{name}: n={n} track {wall / n:.0f} ms/frame, {len(tcalls)} tracker detector calls, '
            f'whole-frame call median {np.median(dms):.0f} ms',
            flush=True,
        )
        del frames
    res['micro_ms'] = micro
    res['load_after'] = os.getloadavg()
    res['total_s'] = time.perf_counter() - t_all
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, cond + '.json'), 'w') as f:
        json.dump(res, f)
    print(cond, 'done', round(res['total_s']), 's', flush=True)


def chain_stage(models, out):
    """the reference chain walk: m_exact detections in a 3000 px region around the last chain box centre (the whole
    frame is too coarse at 640 px for the small birds), per frame the detection with the best IoU against the last
    chain box (>= 0.3), else the nearest centre within one box diagonal, else no chain box (the last box stays).
    Walks forward from frame 0 (the seed). Writes chain.json: {burst: [box or None per frame]}"""
    setup(BASE, models)
    from field import subject, track

    assert subject.session() is not None
    res = {}
    for name, folder, a, b in BURSTS:
        frames = load_burst(folder, a, b)
        last = list(SEEDS[name])
        ch = []
        for i, (p, jpg, W, H, row) in enumerate(frames):
            cx, cy = (last[0] + last[2]) / 2, (last[1] + last[3]) / 2
            R = (max(0, cx - 1500), max(0, cy - 1500), min(W, cx + 1500), min(H, cy + 1500))
            ds = track.detections(jpg, R)
            best, bs = None, 0.0
            for d in ds:
                v = iou(last, d['box'])
                if v > bs:
                    best, bs = d['box'], v
            if best is None or bs < 0.3:
                diag = ((last[2] - last[0]) ** 2 + (last[3] - last[1]) ** 2) ** 0.5
                best, bd = None, diag
                for d in ds:
                    bx = d['box']
                    dd = (((bx[0] + bx[2]) / 2 - cx) ** 2 + ((bx[1] + bx[3]) / 2 - cy) ** 2) ** 0.5
                    if dd < bd:
                        best, bd = bx, dd
            ch.append(None if best is None else [float(v) for v in best])
            if best is not None:
                last = [float(v) for v in best]
        res[name] = ch
        print(name, sum(c is not None for c in ch), 'of', len(ch), flush=True)
        del frames
    with open(os.path.join(out, 'chain.json'), 'w') as f:
        json.dump(res, f)


def micro_stage(cond, models, out, tag):
    """pure detector call (subject.detect on a decoded 1024 x 683 frame, 640 px input): 20 frames (the first three of
    every burst), 3 warm-up calls, one timed call per frame. Writes micro_<cond>_<tag>.json"""
    setup(cond, models)
    from field import subject, tjdec

    assert subject.session() is not None
    rgbs = []
    for name, folder, a, b in BURSTS:
        for n in range(a, a + 3):
            from field import cr3

            _, jpg = cr3.read_cr3(path_of(folder, n))
            W, H, _ = tjdec.header(jpg)
            rgbs.append(tjdec.decode(jpg, (0, 0, W, H), scale=8, gray=False))
    rgbs = rgbs[:MICRO_N]
    for r in rgbs[:3]:
        subject.detect(r, 640)
    ms = []
    for r in rgbs:
        t = time.perf_counter()
        subject.detect(r, 640)
        ms.append(1e3 * (time.perf_counter() - t))
    with open(os.path.join(out, f'micro_{cond}_{tag}.json'), 'w') as f:
        json.dump(dict(cond=cond, ms=ms, load=os.getloadavg(), shape=list(rgbs[0].shape)), f)
    print(cond, tag, 'median', round(float(np.median(ms)), 1), 'ms', 'load', os.getloadavg()[0])


# ---- report ------------------------------------------------------------------------------------------------


def boot(h_c, h_b, n_c, n_b, B=20000, seed=7):
    """paired hit-rate difference (cond - base) pooled over bursts, burst-level bootstrap 95 % CI.
    h_*: hits per burst, n_*: scored frames per burst (the same frames; n_c == n_b)"""
    h_c, h_b, n = np.array(h_c, float), np.array(h_b, float), np.array(n_c, float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(n), (B, len(n)))
    d = (h_c[idx].sum(1) - h_b[idx].sum(1)) / np.maximum(1, n[idx].sum(1))
    pt = (h_c.sum() - h_b.sum()) / n.sum()
    return pt, np.percentile(d, 2.5), np.percentile(d, 97.5)


def report(out):
    R = {
        c: json.load(open(os.path.join(out, c + '.json')))
        for c in CONDS
        if os.path.exists(os.path.join(out, c + '.json'))
    }
    base = R[BASE]
    names = [b[0] for b in BURSTS]
    ref = json.load(open(os.path.join(out, 'chain.json')))  # reference chain per burst (chain_stage)
    lines = []
    P = lambda s: lines.append(s) or print(s)
    P(f'bursts {len(names)}: {", ".join(names)}; frames {sum(base["bursts"][n]["n"] for n in names)}')
    for c, r in R.items():
        hb = {nm: [] for nm in names}
        # reference A: m_exact tracker boxes; reference B: detector chain over m_exact detections
        for tag in ('A', 'B'):
            pass
        hits = {'A': [], 'B': []}
        scored = {'A': [], 'B': []}
        for nm in names:
            tr, trb = r['bursts'][nm]['track'], base['bursts'][nm]['track']
            for tag in 'AB':
                h = s = 0
                for i, e in enumerate(tr):
                    rb = trb[i]['box'] if tag == 'A' else ref[nm][i]
                    if tag == 'A' and trb[i]['how'] in ('out', 'lost'):
                        rb = None
                    if rb is None:
                        continue
                    s += 1
                    if e['box'] is not None and e['how'] not in ('out', 'lost') and iou(e['box'], rb) >= 0.5:
                        h += 1
                hits[tag].append(h)
                scored[tag].append(s)
        R[c]['_hits'], R[c]['_scored'] = hits, scored
    for tag, label in (
        ('A', 'm_exact tracker boxes'),
        ('B', 'detector chain over m_exact region detections (chain_stage)'),
    ):
        P(f'\nHit rate (IoU >= 0.5) against reference {tag}: {label} (agent reference, not human truth)')
        for c, r in R.items():
            h, s = r['_hits'][tag], r['_scored'][tag]
            line = f'  {c}: {sum(h)}/{sum(s)} = {sum(h) / max(1, sum(s)):.3f}'
            if c != BASE:
                pt, lo, hi = boot(h, base['_hits'][tag], s, base['_scored'][tag])
                line += f'  diff vs {BASE} {pt:+.3f} [{lo:+.3f}, {hi:+.3f}]'
            P(line)
            P('     per burst: ' + ', '.join(f'{nm} {a}/{b}' for nm, a, b in zip(names, h, s)))
            if c != BASE and 'crow' in names:  # sensitivity: the crow burst decides most of the differences
                k = [i for i, nm in enumerate(names) if nm != 'crow']
                g = lambda v: [v[i] for i in k]
                pt, lo, hi = boot(g(h), g(base['_hits'][tag]), g(s), g(base['_scored'][tag]))
                P(
                    f'     without crow: {sum(g(h))}/{sum(g(s))} = {sum(g(h)) / max(1, sum(g(s))):.3f}, diff {pt:+.3f} [{lo:+.3f}, {hi:+.3f}]'
                )
    P('\nLost / out / coast frames (tracker rows over all bursts), detections per frame, recall vs m_exact detections')
    for c, r in R.items():
        how = {}
        nf = nd = 0
        rec_all = [0, 0]
        rec_hi = [0, 0]
        for nm in names:
            for e in r['bursts'][nm]['track']:
                k = e['how'] if e['how'] in ('out', 'lost', 'coast', 'ncc', 'yolo', 'seed', 'reacquired') else 'other'
                how[k] = how.get(k, 0) + 1
            for i, ds in enumerate(r['bursts'][nm]['dets']):
                nf += 1
                nd += len(ds)
                for d in base['bursts'][nm]['dets'][i]:
                    m = any(x['cls'] == d['cls'] and iou(x['box'], d['box']) >= 0.5 for x in ds)
                    rec_all[0] += m
                    rec_all[1] += 1
                    if d['conf'] >= 0.5:
                        rec_hi[0] += m
                        rec_hi[1] += 1
        P(
            f'  {c}: lost {how.get("lost", 0)}, out {how.get("out", 0)}, coast {how.get("coast", 0)}; dets/frame {nd / nf:.2f} '
            f'(frames {nf}); recall all {rec_all[0]}/{rec_all[1]} = {rec_all[0] / max(1, rec_all[1]):.3f}, '
            f'conf>=0.5 {rec_hi[0]}/{rec_hi[1]} = {rec_hi[0] / max(1, rec_hi[1]):.3f}'
        )
    P(
        '\nSubject Score level vs m_exact on frames tracked in both (flips = level differs), and with box IoU >= 0.5 only'
    )
    for c, r in R.items():
        if c == BASE:
            continue
        t = f = t5 = f5 = 0
        for nm in names:
            for e, b in zip(r['bursts'][nm]['track'], base['bursts'][nm]['track']):
                if 'level' in e and 'level' in b:
                    t += 1
                    f += e['level'] != b['level']
                    if iou(e['box'], b['box']) >= 0.5:
                        t5 += 1
                        f5 += e['level'] != b['level']
        P(f'  {c}: flips {f}/{t} = {f / max(1, t):.3f}; IoU>=0.5 subset {f5}/{t5} = {f5 / max(1, t5):.3f}')
    P('\nTimings (perf_counter, warm; GPU AMD Radeon 860M via ncnn Vulkan; load average before/after the run)')
    for c, r in R.items():
        dm = [x for nm in names for x in r['bursts'][nm]['det_ms']]
        tc = [x for nm in names for x in r['bursts'][nm]['tracker_call_ms']]
        nc = sum(r['bursts'][nm]['tracker_calls'] for nm in names)
        wall = sum(r['bursts'][nm]['wall_ms'] for nm in names)
        nfr = sum(r['bursts'][nm]['n'] for nm in names)
        P(
            f'  {c}: whole-frame call microbench (first {MICRO_N} frames) median {np.median(r["micro_ms"]):.0f} ms; all {len(dm)} frames '
            f'median {np.median(dm):.0f} ms; tracker detector calls {nc} (median {np.median(tc):.0f} ms); '
            f'track {wall / nfr:.0f} ms/frame ({wall / 1e3:.1f} s, {nfr} frames); '
            f'load {r["load_before"][0]:.1f}->{r["load_after"][0]:.1f}; providers {r["info"].get("providers")}'
        )
    P(
        '\nPure detector call (subject.detect, 1024 x 683 input at 640 px, 20 frames, 4 interleaved rounds; median of round medians [min, max])'
    )
    import glob

    for c in CONDS:
        fs = sorted(glob.glob(os.path.join(out, f'micro_{c}_r*.json')))
        if not fs:
            continue
        md = [float(np.median(json.load(open(f))['ms'])) for f in fs]
        ld = [json.load(open(f))['load'][0] for f in fs]
        P(
            f'  {c}: {np.median(md):.0f} ms [{min(md):.0f}, {max(md):.0f}] over {len(md)} rounds; load {min(ld):.1f}-{max(ld):.1f}'
        )
    P('\nISO split (per frame, reference B hits, reference A hits; scored frames)')
    for c, r in R.items():
        row = []
        for lab, lo, hi in ISO_BANDS:
            h = {'A': 0, 'B': 0}
            s = {'A': 0, 'B': 0}
            for nm in names:
                tr, trb = r['bursts'][nm]['track'], base['bursts'][nm]['track']
                for i, e in enumerate(tr):
                    iso = e.get('iso')
                    if iso is None or not (lo <= iso < hi):
                        continue
                    for tag in 'AB':
                        rb = (
                            trb[i]['box']
                            if tag == 'A' and trb[i]['how'] not in ('out', 'lost')
                            else (ref[nm][i] if tag == 'B' else None)
                        )
                        if rb is None:
                            continue
                        s[tag] += 1
                        h[tag] += e['box'] is not None and e['how'] not in ('out', 'lost') and iou(e['box'], rb) >= 0.5
            row.append(f'{lab}: B {h["B"]}/{s["B"]}, A {h["A"]}/{s["A"]}')
        P(f'  {c}: ' + '; '.join(row))
    with open(os.path.join(out, 'report.txt'), 'w') as f:
        f.write('\n'.join(lines) + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=('seeds', 'run', 'chain', 'micro', 'report'))
    ap.add_argument('cond', nargs='?')
    ap.add_argument('--models', default='')
    ap.add_argument('--out', default='')
    ap.add_argument('--tag', default='')
    a = ap.parse_args()
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    if a.stage == 'seeds':
        seeds_stage(a.models)
    elif a.stage == 'run':
        run_stage(a.cond, a.models, a.out)
    elif a.stage == 'chain':
        chain_stage(a.models, a.out)
    elif a.stage == 'micro':
        micro_stage(a.cond, a.models, a.out, a.tag)
    else:
        report(a.out)


if __name__ == '__main__':
    main()
