"""THROWAWAY prototype (tracker size-change study, not runtime code; numpy only, run with the repo venv).
python size_eval.py run TAG OUTDIR      tracker (Detector Tracker, Seed Merge, m fp16 ncnn = the page default) on burst 68 and
                                        the seven bursts of det_speed_eval.py; writes OUTDIR/size_TAG.json
python size_eval.py report OUTDIR TAG_A TAG_B   per burst: hits (IoU >= 0.5), lost, jumps (IoU < 0.1 against the reference),
                                        mean IoU, ms per frame, before (TAG_A) vs after (TAG_B)
References are AGENT references, not human ratings: burst 68 = reference.json (six hand frames, the rest the earlier
tracker's own boxes, see notes/2026-10-10-burst68-tracking.md); the other bursts = chain.json, the detector chain
walk of det_speed_eval.py over m_exact detections. Reads CR3 files only (read only)."""

import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import det_speed_eval as D

MODELS = '/home/yaro/personal-repos/r52-viewer/magpie/models'
B68 = ('b68', '/home/yaro/personal-repos/r52-viewer/magpie-data/_scratch/track-size/raws', 1232, 1277)
B68_SEED = (2682, 1635, 3520, 2288)
SCR = '/home/yaro/personal-repos/r52-viewer/magpie-data/_scratch'


def run(tag, out):
    os.environ['MAGPIE_MODELS'] = MODELS
    os.environ['MAGPIE_SUBJECT_MODEL'] = os.path.join(MODELS, 'yolo11m-seg.onnx')
    os.environ['MAGPIE_DET_MODE'] = 'fast'
    os.environ.pop('MAGPIE_NCNN_FP16', None)
    os.environ.setdefault('MAGPIE_SHARPLIB', '/home/yaro/personal-repos/r52-viewer/sharplib/build')
    os.environ.setdefault('MAGPIE_CANON_CRXFAST', '/home/yaro/personal-repos/r52-viewer/crxfast/build')
    from field import cr3, subject, tjdec, track

    assert subject.session() is not None
    res = {}
    jobs = [(B68[0], B68[1], B68[2], B68[3], B68_SEED)] + [(n, f, a, b, D.SEEDS[n]) for n, f, a, b in D.BURSTS]
    for name, folder, a, b, seed in jobs:
        jp = []
        for n in range(a, b + 1):
            p = os.path.join(folder, f'R52_{n:04d}.CR3') if name == 'b68' else D.path_of(folder, n)
            jp.append(cr3.read_cr3(p)[1])
        W, H, _ = tjdec.header(jp[0])
        subject._region_memo.clear()
        t0 = time.perf_counter()
        o = track.track(lambda i: (jp[i], W, H), len(jp), 0, seed, nn=True, tracker='combined', merge=True)
        ms = 1e3 * (time.perf_counter() - t0) / len(jp)
        res[name] = dict(
            first=a,
            ms=ms,
            track=[None if r['box'] is None else [float(v) for v in r['box']] for r in o],
            how=[r['how'] for r in o],
        )
        print(name, f'{ms:.0f} ms/frame', flush=True)
    json.dump(dict(version=track.VERSION, bursts=res), open(os.path.join(out, f'size_{tag}.json'), 'w'))


def refs():
    r68 = json.load(open(SCR + '/track-size/out/reference.json'))
    ch = json.load(open(SCR + '/det-speed/out/chain.json'))
    out = {'b68': [r68[str(n)] for n in range(B68[2], B68[3] + 1)]}
    out.update(ch)
    return out


def stats(bur, ref):
    hit = lost = jump = 0
    ious = []
    for b, r in zip(bur['track'], ref):
        if b is None:
            lost += 1
            continue
        if r is None:
            continue
        i = D.iou(b, r)
        ious.append(i)
        hit += i >= 0.5
        jump += i < 0.1
    return hit, lost, jump, float(np.mean(ious)) if ious else float('nan')


def report(out, ta, tb):
    A = json.load(open(os.path.join(out, f'size_{ta}.json')))
    B = json.load(open(os.path.join(out, f'size_{tb}.json')))
    print('versions', A['version'], B['version'])
    R = refs()
    print(
        'burst frames | hits before->after | lost | jumps | meanIoU | ms/frame | frames that differ (IoU<0.9 between runs)'
    )
    for k, ba in A['bursts'].items():
        bb = B['bursts'][k]
        sa, sb = stats(ba, R[k]), stats(bb, R[k])
        diff = [
            ba['first'] + i
            for i, (x, y) in enumerate(zip(ba['track'], bb['track']))
            if (x is None) != (y is None) or (x is not None and D.iou(x, y) < 0.9)
        ]
        print(
            f'{k} {len(ba["track"])} | {sa[0]}->{sb[0]} | {sa[1]}->{sb[1]} | {sa[2]}->{sb[2]} | {sa[3]:.3f}->{sb[3]:.3f} | '
            f'{ba["ms"]:.0f}->{bb["ms"]:.0f} | {diff}'
        )


if __name__ == '__main__':
    if sys.argv[1] == 'run':
        run(sys.argv[2], sys.argv[3])
    else:
        report(*sys.argv[2:5])
