"""THROWAWAY prototype (detector validation spike 2, 2026-10-17). Not part of the runtime.

Start the viewer (af_viewer.main) with the detector patched in this process only, for the questions "is the fast
variant's level change a detector-numerics problem or a fragility of the level?". The runtime files are not changed:
this launcher builds the sessions, wraps subject.segment_box (the crop re-segmentation of the seed measurement) and
calls af_viewer.main().

Modes:
  hybrid  full-frame detect on the fast session (ncnn Vulkan fp16), segment_box on an exact fp32 session (ncnn Vulkan
          fp32, equal to onnxruntime fp32 within 4.5e-06 in conf and 0.0043 px in box, see the note)
  erode   exact session (onnxruntime fp32) everywhere, the mask segment_box returns eroded by 1 mask pixel
          (4-neighbour) before the downstream measure
  dilate  as erode, dilated by 1 mask pixel
  plain   no patch (fast session), for a timing or sanity run

usage: python viewer_variant.py MODE DATA PORT STATE RATINGS    (environment as for a scratch viewer, see the note)
"""

import os
import sys
import threading

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

KEYS = ('MAGPIE_DET_MODE', 'MAGPIE_DET_BACKEND', 'MAGPIE_SUBJECT_MODEL', 'MAGPIE_NCNN_FP16')
ENV = {
    'fast': dict(MAGPIE_DET_MODE='fast'),
    'exact32': dict(MAGPIE_DET_MODE='exact'),  # ncnn fp32
    'ref': dict(MAGPIE_DET_MODE='exact', MAGPIE_DET_BACKEND='ort'),  # onnxruntime fp32
}


def build(subject, name):
    """open the session of ENV[name] in the module (it keeps one session) and return it; the environment stays set"""
    for k in KEYS:
        os.environ.pop(k, None)
    os.environ.update(ENV[name])
    subject._sess = subject._sess1 = None
    subject._failed = False
    subject._info.clear()
    s = subject.session()
    assert s is not None, name
    return s


def erode(m):
    """4-neighbour binary erosion by one pixel (the outside counts as the edge pixel's own value)"""
    e = m.copy()
    e[1:] &= m[:-1]
    e[:-1] &= m[1:]
    e[:, 1:] &= m[:, :-1]
    e[:, :-1] &= m[:, 1:]
    return e


def dilate(m):
    """4-neighbour binary dilation by one pixel"""
    e = m.copy()
    e[1:] |= m[:-1]
    e[:-1] |= m[1:]
    e[:, 1:] |= m[:, :-1]
    e[:, :-1] |= m[:, 1:]
    return e


def main():
    mode, data, port, state, ratings = sys.argv[1:6]
    from field import subject

    orig = subject.segment_box
    lock = threading.Lock()
    if mode == 'hybrid':
        crop = build(subject, 'exact32')
        main_sess, main_sess1 = build(subject, 'fast'), subject._sess1

        def seg(*a, **k):
            with lock:  # the crop pass runs on the exact session, then the main session is back
                subject._sess = crop
                try:
                    return orig(*a, **k)
                finally:
                    subject._sess, subject._sess1 = main_sess, main_sess1

        subject.segment_box = seg
    elif mode in ('erode', 'dilate'):
        build(subject, 'ref')
        f = erode if mode == 'erode' else dilate

        def seg(*a, **k):
            r = orig(*a, **k)
            if r is not None and r.get('mask') is not None:
                r = dict(r, mask=f(np.asarray(r['mask'], bool)))
            return r

        subject.segment_box = seg
    elif mode == 'plain':
        build(subject, 'fast')
    else:
        sys.exit('mode must be hybrid, erode, dilate or plain')
    import af_viewer

    sys.argv = [
        'af_viewer.py',
        data,
        '--host',
        '127.0.0.1',
        '--port',
        port,
        '--owner',
        'agent',
        '--state-dir',
        state,
        '--ratings',
        ratings,
    ]
    af_viewer.main()


if __name__ == '__main__':
    main()
