"""THROWAWAY prototype (burst 68 tracking research, notes/2026-10-10-burst68-tracking.md). Not runtime code.
python run_variant.py COND [--tracker combined|classic|crawl|landmark|pdiff] [--nomerge]
One process per detector condition (the detector session opens from the environment). COND: m_exact, m_fast,
s_exact, s_fast, n_fast, m_fast_960, m_exact_960 (ONNX fp32 on the CPU = exact; ncnn fp16 = fast; _960 sets
MAGPIE_DET_LONG). Seed box: the Auto Seed pick of frame 1232 (SEED). Writes OUT/run_COND_TRACKER.json: per frame box,
how, conf, cls, plus whole-frame and region detections for the detector-recall table, and timings."""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

SEED = [2682, 1635, 3520, 2288]  # Auto Seed pick on frame 1232 (the pigeon; checked on the contact sheet)
CONDS = {
    'm_exact': ('yolo11m-seg', 'exact', None),
    'm_fast': ('yolo11m-seg', 'fast', None),
    's_exact': ('yolo11s-seg', 'exact', None),
    's_fast': ('yolo11s-seg', 'fast', None),
    'n_exact': ('yolo11n-seg', 'exact', None),
    'n_fast': ('yolo11n-seg', 'fast', None),
    'm_fast_960': ('yolo11m-seg', 'fast', 960),
    'm_exact_960': ('yolo11m-seg', 'exact', 960),
}


def main():
    a = sys.argv[1:]
    cond = a[0]
    tracker = a[a.index('--tracker') + 1] if '--tracker' in a else 'combined'
    merge = '--nomerge' not in a
    stem, mode, dl = CONDS[cond]
    os.environ['MAGPIE_MODELS'] = c.MODELS
    os.environ['MAGPIE_SUBJECT_MODEL'] = os.path.join(c.MODELS, stem + '.onnx')
    os.environ['MAGPIE_DET_MODE'] = mode
    os.environ.pop('MAGPIE_NCNN_FP16', None)
    if dl:
        os.environ['MAGPIE_DET_LONG'] = str(dl)
    from field import cr3, subject, tjdec, track

    assert subject.session() is not None, 'no detector session'
    info = dict(subject._info)
    print(cond, tracker, info, flush=True)
    ref = json.load(open(c.OUT + '/reference.json'))
    ns = list(range(c.FIRST, c.LAST + 1))
    jp = {}
    for n in ns:
        jp[n] = cr3.read_cr3(c.path_of(n))[1]
    hdr = tjdec.header(jp[ns[0]])
    W, H = hdr[0], hdr[1]
    res = dict(cond=cond, tracker=tracker, merge=merge, info=info)
    if tracker == 'combined':  # detector recall: whole frame and a region around the reference box
        wf, rg = {}, {}
        subject._region_memo.clear()
        track.detections(jp[ns[0]], (0, 0, W, H))  # warm-up
        t = []
        for n in ns:
            subject._region_memo.clear()
            t0 = time.perf_counter()
            d = track.detections(jp[n], (0, 0, W, H))
            t.append(1e3 * (time.perf_counter() - t0))
            wf[n] = [dict(box=[float(v) for v in x['box']], cls=int(x['cls']), conf=float(x['conf'])) for x in d]
            b = ref[str(n)]
            g = 0.75 * max(b[2] - b[0], b[3] - b[1])
            R = (max(0, b[0] - g), max(0, b[1] - g), min(W, b[2] + g), min(H, b[3] + g))
            subject._region_memo.clear()
            d = track.detections(jp[n], R)
            rg[n] = [dict(box=[float(v) for v in x['box']], cls=int(x['cls']), conf=float(x['conf'])) for x in d]
        res.update(whole=wf, region=rg, whole_ms=t)
    subject._region_memo.clear()
    calls = []
    orig = track.detections

    def timed(jpg, R):
        t0 = time.perf_counter()
        r = orig(jpg, R)
        calls.append(1e3 * (time.perf_counter() - t0))
        return r

    track.detections = timed
    names = [os.path.basename(c.path_of(n)) for n in ns]
    t0 = time.perf_counter()
    try:
        out = track.track(
            lambda i: (jp[ns[i]], W, H),
            len(ns),
            0,
            SEED,
            nn=True,
            tracker=tracker,
            merge=merge and tracker == 'combined',
            names=names,
        )
    except Exception as e:  # recorded, not hidden
        res.update(error=f'{type(e).__name__}: {e}')
        out = []
    wall = 1e3 * (time.perf_counter() - t0)
    res.update(
        wall_ms=wall,
        det_calls=len(calls),
        det_call_ms=calls,
        track=[
            dict(
                frame=ns[i],
                box=None if r['box'] is None else [float(v) for v in r['box']],
                how=r['how'],
                conf=r.get('conf'),
                cls=r.get('cls'),
                ncc=r.get('ncc'),
            )
            for i, r in enumerate(out)
        ],
    )
    fn = f'{c.OUT}/run_{cond}_{tracker}{"" if merge else "_nomerge"}.json'
    json.dump(res, open(fn, 'w'))
    print('done', fn, f'{wall / len(ns):.0f} ms/frame', flush=True)


main()
