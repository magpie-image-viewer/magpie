"""THROWAWAY prototype (detector validation spike, 2026-10-17). Not part of the runtime.

Part 1 of the detector validation: whole-frame detections of every variant on every frame, and the time per frame.

For every CR3 under DATA/<chunk>/ the 1/4-scale decode is made once (as the runtime's track_candidates does), then each
variant's session runs subject.detect(rgb, 1280) in a rotating order (the first variant changes from frame to frame,
so a slow moment of the machine does not fall on one variant). The detection (box, conf, class, mask) is stored; the
clock around the detect() call is the time (warm: the first WARM frames of every variant are not used by the analysis).
A reference variant, when the sessions are built: exact mode on onnxruntime fp32 (MAGPIE_DET_BACKEND=ort).

Variants (name: environment): ref ort fp32 yolo11m-seg | ncnn32 ncnn Vulkan fp32 | fast ncnn Vulkan fp16 (the viewer
default) | int8 yolo11m-seg INT8 on onnxruntime CPU (the fast mode without a GPU) | s, n yolo11s / yolo11n fp32 ort
(boxes only).

Output: OUT/det/<chunk>__<file>.npz per frame (per variant: box (N,4), conf, cls, mask areas, packed masks as a
list) and OUT/det_times.json (per variant: list of seconds; the load average at the start and end).

usage: python detect_all.py DATA OUT MODELS [VARIANT,...]   (MODELS: folder with the model files)
"""

import json
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

ENV = {
    'ref': dict(MAGPIE_DET_MODE='exact', MAGPIE_DET_BACKEND='ort'),
    'ncnn32': dict(MAGPIE_DET_MODE='exact'),
    'fast': dict(MAGPIE_DET_MODE='fast'),
    'int8': dict(MAGPIE_DET_MODE='fast', MAGPIE_DET_BACKEND='ort'),
    's': dict(MAGPIE_DET_MODE='exact', MAGPIE_DET_BACKEND='ort', MAGPIE_SUBJECT_MODEL='yolo11s.onnx'),
    'n': dict(MAGPIE_DET_MODE='exact', MAGPIE_DET_BACKEND='ort', MAGPIE_SUBJECT_MODEL='yolo11n.onnx'),
}
KEYS = ('MAGPIE_DET_MODE', 'MAGPIE_DET_BACKEND', 'MAGPIE_SUBJECT_MODEL', 'MAGPIE_NCNN_FP16')
DET_LONG = 1280  # the runtime's whole-frame detection input (track_candidates)


def main():
    data, out, models = sys.argv[1:4]
    names = sys.argv[4].split(',') if len(sys.argv) > 4 else list(ENV)
    os.environ['MAGPIE_MODELS'] = models
    from field import cr3, subject, tjdec

    # build one session per variant: the module keeps one session, so open, keep, reset
    sess, info = {}, {}
    for v in names:
        for k in KEYS:
            os.environ.pop(k, None)
        os.environ.update(ENV[v])
        subject._sess = subject._sess1 = None
        subject._failed = False
        subject._info.clear()
        s = subject.session()
        assert s is not None, v
        sess[v] = (s, subject._sess1, dict(subject._info), subject.version())
        print(v, sess[v][2].get('model'), sess[v][2].get('providers'), sess[v][3], flush=True)
    os.makedirs(os.path.join(out, 'det'), exist_ok=True)
    times = {v: [] for v in names}
    load0 = os.getloadavg()
    files = []
    for c in sorted(d for d in os.listdir(data) if os.path.isdir(os.path.join(data, d))):
        for f in sorted(os.listdir(os.path.join(data, c))):
            files.append((c, f))
    for i, (c, f) in enumerate(files):
        fo = os.path.join(out, 'det', f'{c}__{f}.pkl')
        if os.path.exists(fo):
            continue
        p = os.path.join(data, c, f)
        rgb = tjdec.decode(cr3.read_cr3(p)[1], None, scale=4, gray=False)
        order = names[i % len(names) :] + names[: i % len(names)]
        res = {}
        for v in order:
            subject._sess, subject._sess1 = sess[v][0], sess[v][1]
            t0 = time.perf_counter()
            dets = subject.detect(rgb, DET_LONG)
            dt = time.perf_counter() - t0
            times[v].append(dt)
            res[v] = [
                dict(
                    box=d['box'],
                    conf=d['conf'],
                    cls=d['cls'],
                    mask=None if d.get('mask') is None else np.packbits(d['mask']),
                    mshape=None if d.get('mask') is None else d['mask'].shape,
                    mask_k=d.get('mask_k'),
                    dt=dt,
                )
                for d in dets
            ]
        pickle.dump(
            dict(chunk=c, file=f, shape=rgb.shape[:2], dets=res, dt={v: times[v][-1] for v in names}), open(fo, 'wb')
        )
        if i % 25 == 0:
            print(i, len(files), flush=True)
    json.dump(
        dict(times=times, load_start=load0, load_end=os.getloadavg(), cpus=os.cpu_count()),
        open(os.path.join(out, 'det_times.json'), 'w'),
    )


if __name__ == '__main__':
    main()
