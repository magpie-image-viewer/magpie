# SPDX-License-Identifier: GPL-3.0-or-later
"""Find the subject near a lagging AF box (optional YOLO11 detector through onnxruntime).

Screen tests show the R5 II AF box trails a moving bird by 20-55 ms in clean flight
and by 60-150 ms after twigs (AF-THEORIES.md, AF-FINDINGS.md), so the box interior can
hold perch, grass or background while the bird itself sits beside it, ahead along the
box's motion. focus_abs.py rates only the box interior. find_subject() looks for the
subject in a search region around the box, biased along the box motion, so focus_abs
can also rate the subject itself. A subject is any detection of one of the COCO
classes in SUBJECT_CLASSES (by default the camera's subject types: people, animals and
vehicles); a detection's score is its best score over those classes. Until version s2
only birds (class 14) counted.

Search region: the box grown by SEARCH_GROW x its size on every side, shifted along
the box motion (current minus previous box centre) by up to one box size. When there
is no usable previous box or it did not move (frozen or held box) the region is wider
(FROZEN_GROW) and unbiased. The region is decoded in colour at a DCT scale, resized to
DET_LONG px on its long side and fed to the detector.

With a segmentation model (YOLO11-seg, the default) the picked bird is detected a
second time on a tight crop and its instance mask is returned, so focus_abs can
score only bird pixels: a rectangle around a bird in grass holds as much grass as
bird (R52_7040-7049: the grass behind a soft wagtail is what is sharp).

Everything here is optional. Without onnxruntime or without the model file,
find_subject() returns None and the callers behave exactly as before. The viewer
never needs onnxruntime: under the system Python the import fails once, available()
returns False, and stored subject features (backfilled with the detector venv) are
only rescored.

Environment:
  MAGPIE_DET_BACKEND     auto (default): ncnn on a Vulkan GPU when ncnn and the model's
                      .ncnn.param/.bin are there, else onnxruntime; ort: onnxruntime
                      only (field/det_backend.py)
  MAGPIE_MODELS          model folder (default DEFAULT_MODEL_DIR: $MAGPIE_DATA/_models, else <repo>/models)
  MAGPIE_SUBJECT_MODEL   model file name(s), comma-separated, first found wins
                      (default: yolo11m-seg.onnx, then the detection-only
                      yolo11m_dyn640.onnx and yolo11m.onnx)
  MAGPIE_ORT_PROVIDERS   comma-separated onnxruntime providers in order of preference;
                      default: the available ones among CUDA, ROCm, MIGraphX, DirectML,
                      OpenVINO, WebGPU, then CPU. A provider that fails to initialise falls
                      back to CPU.
  MAGPIE_ORT_THREADS     intra-op threads per session (default default_ort_threads(): one per CPU,
                      at most 8); set it to 1-2 when many worker processes each hold a session.
  MAGPIE_DET_MODE        exact (default here): fp32; fast: ncnn fp16 on the GPU, else the INT8
                      model FAST_CPU_MODEL on onnxruntime when it is in the models folder and
                      MAGPIE_SUBJECT_MODEL is not set. The viewer sets it (default fast); the
                      mode is part of version(), so fast and exact results never mix.
  MAGPIE_TRACK_DET_LONG  the detector input, long side in px, of the burst tracker's searches (track.detections:
                      the region around the prediction, the whole-frame re-acquisition, Seed Merge); empty
                      or 'auto': DET_LONG (640). A multiple of 32 from 320 to 4096 (TRACK_LONGS); any other
                      value counts as unset. Not the masks (REFINE_LONG) and not the T candidates. A value
                      other than DET_LONG tags the track keys (track.det_tag), so results never mix.
  MAGPIE_SUBJECT_CLASSES COCO class ids or names the detector looks for, comma-separated
                      (default: SUBJECT_CLASSES; 'bird' gives the bird-only detector of s1)
  MAGPIE_SUBJECT=0       disables the detector.
"""

import math
import os
import threading
from pathlib import Path

import numpy as np
from PIL import Image

from . import cpus, det_backend, paths, tjdec

# $MAGPIE_DATA/_models when MAGPIE_DATA is set, else <repo>/models (field/paths.py); MAGPIE_MODELS overrides it
DEFAULT_MODEL_DIR = paths.models()
DEFAULT_MODELS = ('yolo11m-seg.onnx', 'yolo11m_dyn640.onnx', 'yolo11m.onnx', 'yolo11s.onnx', 'yolo11n.onnx')
PREFERRED_PROVIDERS = (
    'CUDAExecutionProvider',
    'ROCMExecutionProvider',
    'MIGraphXExecutionProvider',
    'DmlExecutionProvider',
    'OpenVINOExecutionProvider',
    'WebGpuExecutionProvider',
    'CPUExecutionProvider',
)
BIRD = 14  # COCO class id
COCO = (
    'person',
    'bicycle',
    'car',
    'motorcycle',
    'airplane',
    'bus',
    'train',
    'truck',
    'boat',
    'traffic light',
    'fire hydrant',
    'stop sign',
    'parking meter',
    'bench',
    'bird',
    'cat',
    'dog',
    'horse',
    'sheep',
    'cow',
    'elephant',
    'bear',
    'zebra',
    'giraffe',
    'backpack',
    'umbrella',
    'handbag',
    'tie',
    'suitcase',
    'frisbee',
    'skis',
    'snowboard',
    'sports ball',
    'kite',
    'baseball bat',
    'baseball glove',
    'skateboard',
    'surfboard',
    'tennis racket',
    'bottle',
    'wine glass',
    'cup',
    'fork',
    'knife',
    'spoon',
    'bowl',
    'banana',
    'apple',
    'sandwich',
    'orange',
    'broccoli',
    'carrot',
    'hot dog',
    'pizza',
    'donut',
    'cake',
    'chair',
    'couch',
    'potted plant',
    'bed',
    'dining table',
    'toilet',
    'tv',
    'laptop',
    'mouse',
    'remote',
    'keyboard',
    'cell phone',
    'microwave',
    'oven',
    'toaster',
    'sink',
    'refrigerator',
    'book',
    'clock',
    'vase',
    'scissors',
    'teddy bear',
    'hair drier',
    'toothbrush',
)
# the camera's subject types: people (0), vehicles (1-8: bicycle to boat) and animals (14-23: bird to giraffe)
SUBJECT_CLASSES = (0,) + tuple(range(1, 9)) + tuple(range(14, 24))


def _classes(env='MAGPIE_SUBJECT_CLASSES'):
    """the COCO class ids the detector looks for, from the environment (ids or names) or SUBJECT_CLASSES"""
    v = os.environ.get(env, '').strip()
    if not v:
        return SUBJECT_CLASSES
    out = []
    for t in (t.strip() for t in v.split(',')):
        if t:
            out.append(int(t) if t.isdigit() else COCO.index(t))
    return tuple(sorted(set(out)))


CLASSES = _classes()
DET_LONG = int(os.environ.get('MAGPIE_DET_LONG') or 640)  # pass-1 detector input, long side (px)
REFINE_LONG = int(os.environ.get('MAGPIE_REFINE_LONG') or 640)  # pass-2 (refine) input, long side (px)
TRACK_LONGS = (320, 4096)  # MAGPIE_TRACK_DET_LONG: least and largest tracker detector input, long side (px)


def track_long():
    """the detector input long side (px) of the burst tracker's searches: MAGPIE_TRACK_DET_LONG when it is a multiple of
    32 within TRACK_LONGS, else DET_LONG. Read on every call, so a settings change applies to the next track"""
    v = (os.environ.get('MAGPIE_TRACK_DET_LONG') or '').strip().lower()
    if v.isdigit():
        n = int(v)
        if TRACK_LONGS[0] <= n <= TRACK_LONGS[1] and n % 32 == 0:
            return n
    return DET_LONG


SEARCH_GROW = 1.5  # search region: box + SEARCH_GROW x box size on every side ...
SHIFT_MAX = 1.0  # ... shifted along the box motion by up to SHIFT_MAX box sizes
FROZEN_GROW = 2.5  # no motion (frozen / held box, no previous box): wider, unbiased
CONF_MIN = 0.20  # lowest detector confidence kept
NMS_IOU = 0.5
REFINE_GROW = 0.15  # segmentation: second pass on the picked bird grown by this share per side
MODEL_V = (
    's4' if CLASSES != (BIRD,) else 's1'
)  # bump when the search or the detector changes (s3: NMS per class, segment_box prefers the seed class; s4: the
# viewer's default detector mode is fast again (ncnn fp16 / INT8), and version() carries the mode; a bird-only model
# is unchanged)

DET_MODES = ('exact', 'fast')
FAST_CPU_MODEL = 'yolo11m-seg_int8_mmx.onnx'  # fast mode without an ncnn GPU: the INT8 QDQ model on the CPU

# the model that needs no version tag: the default. Any other MAGPIE_SUBJECT_MODEL file (the viewer's Detector model
# setting, also the INT8 model chosen by name) gives the subject features and the masks their own version, so rows of
# another model are found again, never mixed. Fast mode's own INT8 model is covered by the mode tag.
UNTAGGED_MODELS = ('yolo11m-seg.onnx',)


def det_mode():
    """the detector mode of this process: MAGPIE_DET_MODE ('exact' or 'fast'); 'exact' when unset or unknown"""
    m = (os.environ.get('MAGPIE_DET_MODE') or '').strip().lower()
    return m if m in DET_MODES else 'exact'


def model_tag():
    """'' for the default model in exact mode; '+<stem>' of the first MAGPIE_SUBJECT_MODEL entry for another
    model, then '+fast' when the detector runs reduced precision (fast mode, or MAGPIE_NCNN_FP16=1)"""
    n = Path((os.environ.get('MAGPIE_SUBJECT_MODEL') or '').split(',')[0].strip()).name
    tag = '' if not n or n in UNTAGGED_MODELS else '+' + Path(n).stem
    return tag + ('+fast' if det_mode() == 'fast' or det_backend.fp16_wanted() else '')


def version():
    """the version string of the mask network's results: MODEL_V plus model_tag() (model file and mode)"""
    return MODEL_V + model_tag()


_sess = None  # lazily created onnxruntime session of the main model (one per process)
_sess1 = None  # pass-1 session when MAGPIE_SUBJECT_MODEL1 names another model, else _sess
_failed = False  # onnxruntime or model missing: do not retry in this process
_info = {}
_open_lock = threading.Lock()  # session(): one opening at a time (threads of one process share the session)


class _Gate:
    """_infer()'s turn at the model: one call at a time per session (one session, or two while a burst track runs:
    slot 0 is the process's session, slot 1 the second one of _bg_session); the decode, letterbox and masks run in
    parallel. A caller inside background() waits while a foreground caller waits, so a burst's tracker (each frame's
    detection needs the frame before) is not queued behind the measurements of frames it has already placed"""

    def __init__(self):
        self._c = threading.Condition()
        self._busy = [False, False]
        self._slots = 1  # sessions open for use
        self._fore = 0  # foreground callers waiting

    def add_slot(self):
        with self._c:
            self._slots = 2
            self._c.notify_all()

    def drop_slots(self):
        with self._c:
            self._slots = 1

    def take(self, wide):
        """wait for a free session; -> its slot. wide: the caller may use the second session (it runs the process's
        model, not the pass-1 model of another file)"""
        bg = getattr(_local, 'background', 0) > 0
        with self._c:
            n = self._slots if wide else 1
            if not bg:
                self._fore += 1
            try:
                while True:
                    free = [i for i in range(min(n, self._slots)) if not self._busy[i]]
                    if free and not (bg and self._fore):
                        break
                    self._c.wait()
            finally:
                if not bg:
                    self._fore -= 1
            self._busy[free[0]] = True
            return free[0]

    def give(self, slot):
        with self._c:
            self._busy[slot] = False
            self._c.notify_all()


_local = threading.local()
_run_lock = _Gate()  # _infer(): one model call at a time, foreground callers first


class background:
    """with subject.background(): this thread's model calls give way to other threads' waiting calls"""

    def __enter__(self):
        _local.background = getattr(_local, 'background', 0) + 1

    def __exit__(self, *exc):
        _local.background -= 1


def _model_path(env='MAGPIE_SUBJECT_MODEL', default=DEFAULT_MODELS):
    d = Path(os.environ.get('MAGPIE_MODELS') or DEFAULT_MODEL_DIR)
    names = [n.strip() for n in (os.environ.get(env) or ','.join(default)).split(',') if n.strip()]
    for n in names:
        p = Path(n) if Path(n).is_absolute() else d / n
        if p.is_file():
            return p
    return None


def _providers(ort):
    avail = list(ort.get_available_providers())
    env = os.environ.get('MAGPIE_ORT_PROVIDERS')
    if env:
        want = [p.strip() for p in env.split(',') if p.strip()]
        return [p for p in want if p in avail] or ['CPUExecutionProvider']
    return [p for p in PREFERRED_PROVIDERS if p in avail] or ['CPUExecutionProvider']


def default_ort_threads():
    """intra-op threads of a session when MAGPIE_ORT_THREADS is not set: one per usable CPU, at most 8. On 8 cores
    (16 threads) at 15 W, 8 threads without spinning ran the INT8 model in 83 ms per frame and 1.24 J; onnxruntime's
    own default (a thread per core, spinning) took 87 ms, 2.0 J and three times the CPU time, and its INT8 detections
    differed slightly from those of every fixed count from 1 to 8, which all agree"""
    return min(8, cpus.usable())


def _open(ort, mp):
    so = ort.SessionOptions()
    th = os.environ.get('MAGPIE_ORT_THREADS')
    so.intra_op_num_threads = int(th) if th and th.isdigit() and int(th) > 0 else default_ort_threads()
    so.inter_op_num_threads = 1
    # idle threads must not spin on the cores: a power-limited CPU loses the power to the cores that work, and many
    # worker processes each with a few threads would steal each other's cores
    so.add_session_config_entry('session.intra_op.allow_spinning', '0')
    so.log_severity_level = 3
    for plist in (_providers(ort), ['CPUExecutionProvider']):
        try:
            return ort.InferenceSession(str(mp), sess_options=so, providers=plist)
        except Exception:  # provider failed to initialise: try CPU only
            pass
    return None


def _fixed(sess):
    shp = sess.get_inputs()[0].shape
    return (int(shp[2]), int(shp[3])) if all(isinstance(v, int) for v in shp[2:]) else None


def session():
    """the process's onnxruntime session, or None when onnxruntime / the model is missing"""
    if _sess is not None or _failed:
        return _sess
    with _open_lock:
        return _session()


def _session():
    global _sess, _sess1, _failed
    if _sess is not None or _failed:
        return _sess
    if os.environ.get('MAGPIE_SUBJECT', '1') == '0':
        _failed = True
        return None
    mp = _model_path()
    if mp is None:
        _failed = True
        return None
    _sess = det_backend.open_gpu(mp)  # ncnn on a Vulkan GPU (MAGPIE_DET_BACKEND), else None
    if _sess is not None:
        _sess1 = _sess
        _info.update(model=mp.name, providers=_sess.get_providers(), fixed=None, mode=det_mode())
        return _sess
    if det_mode() == 'fast' and not os.environ.get('MAGPIE_SUBJECT_MODEL'):
        fast = _model_path(default=(FAST_CPU_MODEL,))  # fast mode on onnxruntime: the INT8 model when it is there
        mp = fast or mp
    try:
        import onnxruntime as ort
    except ImportError:
        _failed = True
        return None
    _sess = _open(ort, mp)
    if _sess is None:
        _failed = True
        return None
    _sess1, mp1 = _sess, mp
    if os.environ.get('MAGPIE_SUBJECT_MODEL1'):
        p1 = _model_path('MAGPIE_SUBJECT_MODEL1', ())
        s1 = _open(ort, p1) if p1 is not None and p1 != mp else None
        if s1 is not None:
            _sess1, mp1 = s1, p1
    _info.update(
        model=mp.name,
        model1=mp1.name,
        providers=_sess.get_providers(),
        fixed=_fixed(_sess),
        fixed1=_fixed(_sess1),
        det_long=DET_LONG,
        refine_long=REFINE_LONG,
        mode=det_mode(),
    )
    return _sess


def available():
    return session() is not None


def installed():
    """a model file and a backend are there (no session opened): onnxruntime or ncnn imports, the model file exists,
    and MAGPIE_SUBJECT is not 0. The cheap check the viewer makes at the start; session() may still fail."""
    if os.environ.get('MAGPIE_SUBJECT', '1') == '0' or _model_path() is None:
        return False
    if _sess is not None:
        return True
    import importlib.util as iu

    return any(iu.find_spec(m) is not None for m in ('onnxruntime', 'ncnn'))


def _motion(box, prev_box, frozen=False):
    """(dx, dy, moving): box-centre motion since the previous frame, clipped to SHIFT_MAX box sizes"""
    if prev_box is None or frozen:
        return 0.0, 0.0, False
    x0, y0, x1, y1 = (float(v) for v in box)
    px0, py0, px1, py1 = (float(v) for v in prev_box)
    if px1 - px0 <= 0 or py1 - py0 <= 0:
        return 0.0, 0.0, False
    dx, dy = (x0 + x1 - px0 - px1) / 2, (y0 + y1 - py0 - py1) / 2
    d, s = float(np.hypot(dx, dy)), max(x1 - x0, y1 - y0)
    if d <= 0.5:
        return 0.0, 0.0, False
    if d > SHIFT_MAX * s:
        dx, dy = dx * SHIFT_MAX * s / d, dy * SHIFT_MAX * s / d
    return dx, dy, True


def search_region(box, prev_box, W, H, frozen=False):
    """(x0, y0, x1, y1) full-res px to search for the subject, clipped to the image"""
    x0, y0, x1, y1 = (float(v) for v in box)
    w, h = x1 - x0, y1 - y0
    dx, dy, moving = _motion(box, prev_box, frozen)
    g = SEARCH_GROW if moving else FROZEN_GROW
    R = (x0 - g * w + dx, y0 - g * h + dy, x1 + g * w + dx, y1 + g * h + dy)
    return (int(max(0, R[0])), int(max(0, R[1])), int(min(W, np.ceil(R[2]))), int(min(H, np.ceil(R[3]))))


def _nms(b, s, thr):
    o = np.argsort(-s)
    keep = []
    while o.size:
        i = o[0]
        keep.append(i)
        xx0 = np.maximum(b[i, 0], b[o[1:], 0])
        yy0 = np.maximum(b[i, 1], b[o[1:], 1])
        xx1 = np.minimum(b[i, 2], b[o[1:], 2])
        yy1 = np.minimum(b[i, 3], b[o[1:], 3])
        inter = np.clip(xx1 - xx0, 0, None) * np.clip(yy1 - yy0, 0, None)
        a = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
        o = o[1:][inter / (a[i] + a[o[1:]] - inter + 1e-9) < thr]
    return keep


def _letterbox(rgb, long_=None, fixed=None):
    """resize to the detector input (long side long_, default DET_LONG, or the fixed input size) and pad;
    -> (NCHW float32 tensor, scale k from rgb px to input px, valid input size (nw, nh))"""
    h0, w0 = rgb.shape[:2]
    long_ = long_ or DET_LONG
    long_ = min(long_, max(fixed)) if fixed else long_
    k = long_ / max(h0, w0)
    nw, nh = max(1, round(w0 * k)), max(1, round(h0 * k))
    im = np.asarray(Image.fromarray(rgb).resize((nw, nh), Image.BILINEAR))
    ch, cw = fixed if fixed else (-(-nh // 32) * 32, -(-nw // 32) * 32)
    canvas = np.full((ch, cw, 3), 114, np.uint8)
    canvas[:nh, :nw] = im
    return np.ascontiguousarray(canvas.transpose(2, 0, 1)[None], np.float32) / 255.0, k, (nw, nh)


_bg_sess = None  # the second detector session (slot 1 of _run_lock), or None
_bg_state = 0  # 0 not tried, 1 opening in a thread, 2 open, -1 not available (CPU backend, one session wanted, failed)
_bg_lock = threading.Lock()  # guards _bg_state


def _bg_open(main):
    global _bg_sess, _bg_state
    s = None
    try:
        s = det_backend.open_extra_gpu()
    except Exception:
        pass
    with _bg_lock:
        if main is _sess and s is not None:
            _bg_sess, _bg_state = s, 2
            _run_lock.add_slot()
        else:
            _bg_state = -1


def prepare_parallel():
    """a burst track is starting: open the second detector session, so the measuring threads' model calls run next to
    the tracker's and to each other (_infer takes whichever session is free). Only a GPU session served by a child
    process (RemoteSession) gets one: its child runs the network without the viewer's GIL, so a second child runs in
    parallel on the GPU, while a second CPU session would only share the same cores. It opens in a thread and
    callers use the first session until it is there; MAGPIE_DET_SESSIONS=1 keeps one session. The model, mode and
    precision are those of the first, so the outputs are the same"""
    global _bg_state
    with _bg_lock:
        if _bg_state != 0 or _sess is None:
            return
        if not isinstance(_sess, det_backend.RemoteSession) or det_backend.extra_sessions() < 2:
            _bg_state = -1
            return
        _bg_state = 1
    threading.Thread(target=_bg_open, args=(_sess,), daemon=True, name='det-session-2').start()


def warm():
    """open the process's detector session and run one throwaway inference on a blank frame, so that the first real
    call does not pay the start (the child process of a GPU session, the model load, the Vulkan pipeline build).
    The input goes to the session directly, not through detect() or _run_region(), so the output is dropped and
    nothing enters _region_memo. -> True when a session is open afterwards"""
    if session() is None:
        return False
    for sess in (_sess,) if _sess1 is _sess else (_sess, _sess1):
        x, _, _ = _letterbox(
            np.zeros((1024, 1536, 3), np.uint8), DET_LONG, _fixed(sess)
        )  # a 3:2 frame, as the camera's
        _infer(sess, x)
    return True


def drop_parallel():
    """forget the second session (the sessions were freed: det_backend.stop_serving ended its child)"""
    global _bg_sess, _bg_state
    with _bg_lock:
        _bg_sess, _bg_state = None, 0
        _run_lock.drop_slots()


def _infer(sess, x):
    """the model call: NCHW float32 input -> list of output arrays (output0 [, output1 protos]). One call at a
    time per session (_run_lock): the GPU, or onnxruntime's thread pool on the CPU, is busy with one input, and
    callers on other threads do their decode and postprocessing meanwhile; callers in background() go last.
    While a burst track has a second session open (prepare_parallel), a caller takes whichever one is free"""
    slot = _run_lock.take(sess is _sess)
    try:
        s = _bg_sess if slot == 1 else sess
        return s.run(None, {s.get_inputs()[0].name: x})
    finally:
        _run_lock.give(slot)


def detect(rgb, long_=None, first=False):
    """subjects (CLASSES) in an RGB uint8 image (any size) -> list of dicts: box (x0, y0, x1, y1) in rgb px,
    conf (best score over CLASSES), cls (its COCO class id), mask (bool array covering box at detector-input resolution, mask_k its scale from rgb px; None for a
    detection-only model). long_: detector input long side (default DET_LONG);
    first: use the pass-1 session (MAGPIE_SUBJECT_MODEL1, when set)"""
    if session() is None:
        return []
    sess = _sess1 if first else _sess
    h0, w0 = rgb.shape[:2]
    x, k, (nw, nh) = _letterbox(rgb, long_, _fixed(sess))
    outs = _infer(sess, x)
    out = outs[0][0]  # (4 + 80 [+ 32 mask coefficients], N): cx, cy, w, h, class scores
    proto = outs[1][0] if len(outs) > 1 and out.shape[0] >= 84 + 32 else None
    cs = out[[4 + c for c in CLASSES]]
    sc, ci = cs.max(0), cs.argmax(0)
    m = sc >= CONF_MIN
    if not m.any():
        return []
    cx, cy, bw, bh = out[0, m], out[1, m], out[2, m], out[3, m]
    bi = np.c_[cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2]  # input px
    s, cls = sc[m], np.asarray(CLASSES)[ci[m]]
    coef = out[84 : 84 + 32, m].T if proto is not None else None
    res = []
    # suppress only within a class (standard YOLO): boxes of different classes are moved apart by a class offset
    off = (cls.astype(np.float64) * (float(bi.max() - bi.min()) + 1.0))[:, None]
    for i in _nms(bi + off, s, NMS_IOU):
        b = bi[i]
        d = dict(
            box=(float(max(0, b[0] / k)), float(max(0, b[1] / k)), float(min(w0, b[2] / k)), float(min(h0, b[3] / k))),
            conf=float(s[i]),
            cls=int(cls[i]),
            mask=None,
        )
        if proto is not None:
            d['mask'] = _mask(proto, coef[i], b, x.shape[2:], (nw, nh))
            d['mask_k'] = k  # rgb px -> mask (input) px
        res.append(d)
    return res


def _mask(proto, coef, b, inp, valid):
    """instance mask of one detection: sigmoid(coef . proto) upsampled to the input size,
    cropped to its box (input px), thresholded at 0.5 -> bool array (None if empty)"""
    c, ph, pw = proto.shape
    m = 1 / (1 + np.exp(-(coef @ proto.reshape(c, -1)))).reshape(ph, pw).astype(np.float32)
    m = np.asarray(Image.fromarray(m, 'F').resize((inp[1], inp[0]), Image.BILINEAR))
    x0, y0 = int(max(0, np.floor(b[0]))), int(max(0, np.floor(b[1])))
    x1, y1 = int(min(valid[0], np.ceil(b[2]))), int(min(valid[1], np.ceil(b[3])))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    return m[y0:y1, x0:x1] > 0.5


def pick(dets, box, prev_box, R, frozen=False):
    """the detection most likely to be the tracked subject: confident and close to the box
    shifted along its motion (distance in units of the search-region diagonal), with a
    bonus when it overlaps the box"""
    if not dets:
        return None
    x0, y0, x1, y1 = box
    dx, dy, _ = _motion(box, prev_box, frozen)
    cx, cy = (x0 + x1) / 2 + dx, (y0 + y1) / 2 + dy
    diag = float(np.hypot(R[2] - R[0], R[3] - R[1])) or 1.0
    best, bs = None, -1e9
    for d in dets:
        b = d['box']
        ix = max(0.0, min(x1, b[2]) - max(x0, b[0])) * max(0.0, min(y1, b[3]) - max(y0, b[1]))
        dist = float(np.hypot((b[0] + b[2]) / 2 - cx, (b[1] + b[3]) / 2 - cy)) / diag
        score = d['conf'] - dist + (0.2 if ix > 0 else 0.0)
        if score > bs:
            best, bs = d, score
    return best


REGION_MEMO_N = 8  # _run_region: the detections of the last calls kept
_region_memo = {}  # (len, hash of the JPEG, decoded region, scale, input size, session) -> detections, oldest first
_region_memo_lock = threading.Lock()


def _dets_copy(dets):
    return [dict(d, mask=None if d.get('mask') is None else d['mask'].copy()) for d in dets]


def _run_region(jpg, R, det_long=None, first=False):
    """detect in full-res region R: decoded at the largest DCT scale that keeps >= det_long px
    (default DET_LONG); boxes returned in full-res px (masks stay at their own resolution,
    covering the box). first: pass 1 (MAGPIE_SUBJECT_MODEL1 when set). The detections of the last
    REGION_MEMO_N calls are kept, keyed by what they depend on (the JPEG bytes by length and hash, the decoded
    region and scale, the input size and the session), and the same call again returns a copy of them: the model
    call is deterministic, so the result is the same (a selection's seed frame is detected on the same crop by
    AutoSubject's measurement and by the tracker)"""
    det_long = det_long or DET_LONG
    long_ = max(R[2] - R[0], R[3] - R[1])
    sc = 1
    for s in (8, 4, 2):
        if long_ / s >= det_long:
            sc = s
            break
    Rs = (R[0] // sc, R[1] // sc, -(-R[2] // sc), -(-R[3] // sc))
    key = None
    if isinstance(jpg, bytes) and session() is not None:
        key = (len(jpg), hash(jpg), Rs, sc, det_long, id(_sess1 if first else _sess))
        with _region_memo_lock:
            hit = _region_memo.get(key)
        if hit is not None:
            return _dets_copy(hit)
    rgb = tjdec.decode(jpg, Rs, scale=sc, gray=False)
    if rgb.size == 0:
        return []
    ox, oy = Rs[0] * sc, Rs[1] * sc
    for d in (dets := detect(rgb, det_long, first)):
        b = d['box']
        d['box'] = (ox + b[0] * sc, oy + b[1] * sc, ox + b[2] * sc, oy + b[3] * sc)
    if key is not None:
        with _region_memo_lock:
            _region_memo.pop(key, None)
            _region_memo[key] = _dets_copy(dets)
            while len(_region_memo) > REGION_MEMO_N:
                del _region_memo[next(iter(_region_memo))]
    return dets


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


SEG_GROW = 0.25  # segment_box: crop the tracked box grown by this share per side (a tracker box is loose)
SEG_IOU = 0.30  # segment_box: least overlap of the picked detection with the tracked box


def _mask_gap(d, c):
    """distance in full-res px from the point c = (x, y) to the nearest pixel of detection d's mask (d['mask'] is read
    at its own resolution, mapped over d['box']; a pixel is the cell it covers, so a centre inside a mask pixel is 0 away); inf when there is no mask or it is
    empty"""
    m = d.get('mask')
    x0, y0, x1, y1 = d['box']
    if m is None or x1 - x0 < 1 or y1 - y0 < 1:
        return math.inf
    ys, xs = np.nonzero(m)
    if xs.size == 0:
        return math.inf
    h, w = m.shape
    cw, ch = (x1 - x0) / w, (y1 - y0) / h
    lx, ly = x0 + xs * cw, y0 + ys * ch  # a mask pixel is the cell [lx, lx + cw] x [ly, ly + ch]
    dx = np.maximum(np.maximum(lx - c[0], c[0] - (lx + cw)), 0.0)
    dy = np.maximum(np.maximum(ly - c[1], c[1] - (ly + ch)), 0.0)
    return float(np.sqrt(np.min(dx * dx + dy * dy)))


def _overlap(a, b):
    """area of the intersection of two boxes (x0, y0, x1, y1)"""
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def segment_box(jpg, box, W, H, cls=None, anchor=None):
    """the subject inside a tracked box: the model's detections on a tight crop around the box (as the refine pass
    of find_subject) -> dict(box, conf, cls, mask) or None (no session, no overlapping detection). The candidates
    are the detections that overlap the box by at least SEG_IOU; mask is None with a detection-only model. cls: the
    tracked subject's COCO class id; the detections of that class win over the other classes (a cat on a car hood
    keeps the cat), any class when none of them overlaps the box. Nearest Subject: anchor is the box (x0, y0, x1, y1,
    full-res px) the camera aimed at (af_viewer.anchor_of); among several candidates with a mask the pick is the one
    whose nearest mask pixel is closest to the anchor's centre, a tie (within 1 px) going to the larger overlap of
    the detection's box with the anchor. With one candidate, or no anchor, the pick is the detection with the most
    overlap with the box (the more confident one on a tie)."""
    if session() is None or box is None:
        return None
    x0, y0, x1, y1 = box
    g = SEG_GROW * max(x1 - x0, y1 - y0)
    R = (int(max(0, x0 - g)), int(max(0, y0 - g)), int(min(W, x1 + g)), int(min(H, y1 + g)))
    if R[2] - R[0] < 32 or R[3] - R[1] < 32:
        return None
    dets = [d for d in _run_region(jpg, R, REFINE_LONG) if _iou(d['box'], box) >= SEG_IOU]
    if not dets:
        return None
    if cls is not None:
        same = [d for d in dets if d.get('cls') == int(cls)]
        dets = same or dets
    r = max(dets, key=lambda d: (round(_iou(d['box'], box), 2), d['conf']))
    if anchor is not None and len(dets) > 1:
        c = ((anchor[0] + anchor[2]) / 2, (anchor[1] + anchor[3]) / 2)
        gap = [_mask_gap(d, c) for d in dets]
        if min(gap) < math.inf:
            r = min(
                zip(dets, gap),
                key=lambda t: (round(t[1]), -_overlap(t[0]['box'], anchor), -t[0]['conf']),
            )[0]
    return dict(box=tuple(int(round(v)) for v in r['box']), conf=float(r['conf']), cls=r.get('cls'), mask=r['mask'])


def find_subject(jpg, box, prev_box, W, H, frozen=False, return_all=False):
    """subject near the AF box -> dict(box=(x0, y0, x1, y1) full-res px, conf, cls, mask) or None

    mask: bool array covering box (any resolution; resize it to the box) with the bird's
    pixels, or None for a detection-only model. With a segmentation model the picked bird
    is detected again on a tight crop (REFINE_GROW around it) for a finer mask.
    jpg: the full-size embedded JPEG bytes; box / prev_box: this and the previous frame's
    AF box in full-res px (prev_box None when unknown or not the same burst); W, H: image
    size. frozen: the box is known to be frozen (wider, unbiased search).
    return_all: also return the search region and all first-pass detections (diagnostics)."""
    if session() is None or box is None:
        return None
    R = search_region(box, prev_box, W, H, frozen)
    if R[2] - R[0] < 32 or R[3] - R[1] < 32:
        return None
    dets = _run_region(jpg, R, DET_LONG, True)
    best = pick(dets, box, prev_box, R, frozen)
    if best is not None and best['mask'] is not None:
        b = best['box']
        g = REFINE_GROW * max(b[2] - b[0], b[3] - b[1])
        R2 = (int(max(0, b[0] - g)), int(max(0, b[1] - g)), int(min(W, b[2] + g)), int(min(H, b[3] + g)))
        d2 = [d for d in _run_region(jpg, R2, REFINE_LONG) if d['mask'] is not None]
        if d2:
            r = max(d2, key=lambda d: _iou(d['box'], b))
            if _iou(r['box'], b) >= 0.5:
                best = dict(r, conf=max(r['conf'], best['conf']))
    res = None
    if best is not None:
        res = dict(
            box=tuple(int(round(v)) for v in best['box']),
            conf=float(best['conf']),
            cls=best.get('cls'),
            mask=best['mask'],
        )
    if return_all:
        return res, R, dets
    return res
