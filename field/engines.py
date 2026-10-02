# SPDX-License-Identifier: GPL-3.0-or-later
"""The viewer's model and backend selections, as one catalogue for the settings page (dropdowns).

Every selection has an id, a saved setting (config.json key), the environment variable that forces it, a list of
options that says which can run here, and the current value. The viewer (af_viewer.py) serves the catalogue at
GET /api/engines, applies a choice with POST /api/engine and calls apply_env() at the start and after every change.

Precedence: an environment variable that was set when the viewer started wins over the saved setting; the
selection is then reported as `forced` (the page shows the select disabled, with the reason). The command-line
options --det-mode and --box-backend are saved into config.json by the viewer, so they are settings, not forces.

apply_env() writes the settings into os.environ, where field/subject.py and field/det_backend.py
read them (also in the worker processes, which inherit or receive the environment when a pool starts). It first
restores the managed variables to their value at start, so a fast-mode default that af_field.det_open set (the
INT8 CPU model, fp16) does not stick after the mode changes.

The module reads no files and starts no session; the availability probes only look at the model folder and at
installed packages.
"""

import importlib.util
import os
from pathlib import Path

from . import paths

# variables the settings write (first entry of each spec's env), and the ones af_field.det_open sets for a mode
_MODE_ENV = ('MAGPIE_NCNN_FP16',)
ENV_MANAGED = ('MAGPIE_DET_BACKEND', 'MAGPIE_SUBJECT_MODEL', 'MAGPIE_ORT_PROVIDERS', 'MAGPIE_ORT_THREADS') + _MODE_ENV
ENV0 = {
    k: os.environ.get(k)
    for k in ENV_MANAGED
    + (
        'MAGPIE_NANO_BACKBONE',
        'MAGPIE_NANO_HEAD',
        'MAGPIE_DET_MODE',
        'MAGPIE_BOX_BACKEND',
        'MAGPIE_DETECTOR',
        'MAGPIE_SUBJECT',
    )
}

AUTO = 'auto'
# id, label, saved setting, environment variable, where it is kept, group, default, help
SPECS = (
    (
        'tracker',
        'Burst tracker',
        'K',
        None,
        'browser',
        'models',
        '',
        'Which tracker T uses to follow a subject through its burst. Automatic: the Detector Tracker with the neural '
        'networks on, else the Template Tracker (a box only, no subject mask). Each tracker can be switched off '
        'below; K cycles the ones left on. Kept in this browser',
    ),
    (
        'det_mode',
        'Detector mode',
        'det_mode',
        'MAGPIE_DET_MODE',
        'server',
        'models',
        'fast',
        'Fast: ncnn fp16 on the GPU, else the INT8 model on the CPU. Exact: fp32. '
        'The next subject selection (T) uses it; a subject already selected keeps its result. Saved in the viewer config',
    ),
    (
        'det_backend',
        'Detector backend',
        'det_backend',
        'MAGPIE_DET_BACKEND',
        'server',
        'models',
        AUTO,
        'What runs the detector: Automatic (ncnn on a Vulkan GPU when the ncnn package and the model’s ncnn files are '
        'there, else onnxruntime), ncnn, or onnxruntime. The next subject selection (T) opens it. Saved in the viewer config',
    ),
    (
        'det_model',
        'Detector model',
        'det_model',
        'MAGPIE_SUBJECT_MODEL',
        'server',
        'models',
        AUTO,
        'The YOLO model file in the models folder. Automatic: yolo11m-seg (INT8 on the CPU in Fast mode). Another model '
        'gives the subject masks their own version: a subject selected before is found again with it, never mixed '
        'with the results of the old one. Models without “seg” give boxes only. Saved in the viewer config',
    ),
    (
        'ort_provider',
        'onnxruntime provider',
        'ort_provider',
        'MAGPIE_ORT_PROVIDERS',
        'server',
        'models',
        AUTO,
        'The onnxruntime execution provider of the detector when it does not run on ncnn. Automatic: the best one '
        'installed. A speed choice: stored results stay valid. The next subject selection (T) opens it. Saved in the viewer config',
    ),
    (
        'ort_threads',
        'onnxruntime threads',
        'ort_threads',
        'MAGPIE_ORT_THREADS',
        'server',
        'models',
        AUTO,
        'Threads per onnxruntime session of the detector. Automatic: onnxruntime’s choice. A speed '
        'choice: stored results stay valid. The next subject selection (T) opens it. Saved in the viewer config',
    ),
    (
        'box_backend',
        'Box backend',
        'box_backend',
        'MAGPIE_BOX_BACKEND',
        'server',
        'models',
        AUTO,
        'How the AF-box features are computed: Automatic (C++ library when it loads, else python, else numpy), C++, '
        'python (compiled kernels) or numpy. python and numpy share their rows; switching to or from C++ analyses the '
        'stored frames of every analysed folder again in the background (folders being analysed must finish first). '
        'Saved in the viewer config',
    ),
    (
        'nano_variant',
        'NanoTrack model',
        'nano_variant',
        'MAGPIE_NANO_BACKBONE',
        'server',
        'models',
        AUTO,
        'The NanoTrack backbone and head pair of the Nano Tracker. Used when T runs with the Nano Tracker. Saved in the viewer config',
    ),
)
SPEC = {s[0]: s for s in SPECS}
ID, LABEL, CFG, ENV, WHERE, GROUP, DEFAULT, HELP = range(8)
# settings that free the detector session (the next subject selection opens it again)
DET_RESTART = ('det_mode', 'det_backend', 'det_model', 'ort_provider', 'ort_threads')
ORT_THREADS = ('1', '2', '4', '8')


def env_forced(sid):
    """the environment variable that forces selection sid (as 'NAME=value'), or ''. Set at the start of the viewer."""
    s = SPEC[sid]
    names = {'nano_variant': ('MAGPIE_NANO_BACKBONE', 'MAGPIE_NANO_HEAD'), 'det_model': ('MAGPIE_SUBJECT_MODEL',)}.get(
        sid, (s[ENV],)
    )
    for n in names:
        if n and ENV0.get(n):
            return f'{n}={ENV0[n]}'
    return ''


def apply_env(cfg):
    """write the saved settings into os.environ (the variables that were set at the start win)"""
    for k in ENV_MANAGED:
        if ENV0.get(k) is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = ENV0[k]
    for sid in ('det_backend', 'det_model', 'ort_provider', 'ort_threads'):
        s = SPEC[sid]
        v = cfg.get(s[CFG])
        if ENV0.get(s[ENV]) is None and isinstance(v, str) and v and v != AUTO:
            os.environ[s[ENV]] = v


def nano_apply(cfg):
    """select the NanoTrack pair saved in cfg (unless MAGPIE_NANO_BACKBONE / MAGPIE_NANO_HEAD are set)"""
    if env_forced('nano_variant'):
        return
    from . import nanotrack

    v = cfg.get('nano_variant')
    nanotrack.use(v if isinstance(v, str) and v != AUTO and v in nanotrack.variants() else '')


# ---- options ----


def _o(v, label, ok=True, why='', tip=''):
    return dict(v=v, label=label, ok=bool(ok), why='' if ok else why, tip=tip)


def _models_dir():
    d = paths.models()
    return Path(d) if d is not None else None


def _files(pat, drop=()):
    d = _models_dir()
    if d is None or not d.is_dir():
        return []
    return sorted(p.name for p in d.glob(pat) if not any(x in p.name for x in drop))


def _has(mod):
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


_ort_cache = []


def ort_providers():
    """the onnxruntime execution providers of this Python ([] without onnxruntime); asked once"""
    if not _ort_cache:
        try:
            import onnxruntime as ort

            _ort_cache.append(list(ort.get_available_providers()))
        except Exception:
            _ort_cache.append([])
    return _ort_cache[0]


def _model_opts(names, default, kind):
    opts = [_o(AUTO, f'Automatic ({default})', default in names, f'{default} is not in the models folder')]
    opts += [_o(n, n) for n in names if n != default]
    return opts


def _live_provider():
    """the first provider of the detector session this process has open ('' when none is open yet)"""
    try:
        from . import subject

        p = subject._info.get('providers') or ['']
        return str(p[0])
    except Exception:
        return ''


def _auto(name):
    """the label of the Automatic option: 'Automatic (<what it picks now>)', '…' while that is not known"""
    return f'Automatic ({name or "…"})'


def _opts_det_backend(ctx):
    have_ort, have_ncnn = _has('onnxruntime'), _has('ncnn')
    try:
        from . import det_backend, subject

        mp = subject._model_path()
        ncnn_files = mp is not None and det_backend.ncnn_model(mp) is not None
    except Exception:
        ncnn_files = False
    ncnn_ok = have_ncnn and ncnn_files
    ncnn_why = (
        ''
        if ncnn_ok
        else (
            'the ncnn package is not installed in this Python'
            if not have_ncnn
            else 'the ncnn files (.ncnn.param / .ncnn.bin) of the chosen model are missing'
        )
    )
    live = _live_provider()  # the session in use says what Automatic chose; before the first one, what it will pick
    now = (
        ('ncnn' if live.startswith('ncnn') else 'onnxruntime')
        if live
        else 'ncnn'
        if ncnn_ok
        else 'onnxruntime'
        if have_ort
        else ''
    )
    return [
        _o(AUTO, _auto(now), have_ort or ncnn_ok, 'neither ncnn nor onnxruntime is installed'),
        _o('ncnn', 'ncnn (Vulkan GPU)', ncnn_ok, ncnn_why),
        _o('ort', 'onnxruntime', have_ort, 'onnxruntime is not installed in this Python'),
    ]


def _opts_det_model(ctx):
    names = _files('*.onnx', drop=('pose', 'rtmpose', 'nanotrack', 'ap10k'))
    opts = [_o(AUTO, 'Automatic (yolo11m-seg)', bool(names), 'no model file in ' + str(_models_dir()))]
    for n in names:
        note = '' if 'seg' in n else ' (boxes only)'
        if 'int8' in n:
            note += ' (INT8, CPU)'
        opts.append(_o(n, n + note))
    return opts


def _opts_ort_provider(ctx):
    prov = ort_providers()
    live = _live_provider()
    pick = live if live.endswith('ExecutionProvider') else ''
    try:
        from . import subject

        pick = pick or next((p for p in subject.PREFERRED_PROVIDERS if p in prov), '')
    except Exception:
        pass
    opts = [
        _o(
            AUTO,
            _auto(pick.replace('ExecutionProvider', '')),
            bool(prov),
            'onnxruntime is not installed in this Python',
        )
    ]
    known = [
        'CUDAExecutionProvider',
        'ROCMExecutionProvider',
        'MIGraphXExecutionProvider',
        'DmlExecutionProvider',
        'OpenVINOExecutionProvider',
        'WebGpuExecutionProvider',
        'CPUExecutionProvider',
    ]
    for p in known + [p for p in prov if p not in known]:
        if p in prov or p in known:
            opts.append(_o(p, p.replace('ExecutionProvider', ''), p in prov, f'{p} is not in this onnxruntime build'))
    return opts


def _opts_ort_threads(ctx):
    return [_o(AUTO, 'Automatic')] + [_o(t, t) for t in ORT_THREADS]


def _opts_box_backend(ctx):
    info = ctx.get('box') or {}
    sl = info.get('sharplib') or {}
    fb = info.get('fastbox') or {}
    try:
        from . import boxbackend

        if not sl:
            sl = boxbackend.probe_sharplib()
        if not fb or fb.get('available') is None:
            ok, why = boxbackend.fastbox_status()
            fb = dict(available=ok, reason=why)
        cpp_ok = bool(sl.get('available')) and boxbackend.cpp_enabled()
    except Exception as e:
        cpp_ok, fb = False, dict(available=False, reason=str(e))
    now = info.get('name') if info.get('requested') == 'auto' else ''
    try:
        from . import boxbackend

        now = now or boxbackend.resolve('auto')['name']
    except Exception:
        pass
    return [
        _o(AUTO, _auto({'cpp': 'C++', 'python': 'python', 'numpy': 'numpy'}.get(now, now))),
        _o(
            'cpp', 'C++ (sharplib)', cpp_ok, 'the C++ library is not available: ' + str(sl.get('reason') or 'not found')
        ),
        _o(
            'python',
            'python (boxkern kernels)',
            fb.get('available'),
            'boxkern is not available: ' + str(fb.get('reason') or 'not built'),
        ),
        _o('numpy', 'numpy'),
    ]


def _opts_nano(ctx):
    from . import nanotrack

    v = nanotrack.variants()
    opts = [
        _o(
            AUTO,
            'Automatic (nanotrack_backbone / head)',
            '' in v,
            'the default NanoTrack models are not in the models folder',
        )
    ]
    opts += [_o(s, f'{b} + {h}') for s, (b, h) in v.items() if s]
    return opts


# tracker id -> (label, one-line tip with the cost per frame); the cost is the measured time on the reference machine
TRACKER_INFO = {
    'combined': (
        'Detector Tracker',
        'Runs the subject detector on every frame and keeps the detection that matches the chain. Gives a subject mask. '
        'The slowest, about 185 ms per frame; the most reliable through occlusion and crossing subjects.',
    ),
    'classic': (
        'Template Tracker',
        'Follows the subject box by template matching on a small grey image. A box only, no mask. '
        'The fastest, about 23 ms per frame; drifts when the subject changes shape.',
    ),
    'crawl': (
        'Crawl Tracker (WIP)',
        'Grows a mask outward from the last one frame to frame, so it follows the outline. Work in progress. '
        'About 62 ms per frame; needs a first mask from the detector.',
    ),
    'nano': (
        'Nano Tracker',
        'A small neural tracker (NanoTrack) that follows the box. A box only, no mask. About 63 ms per frame; '
        'needs the neural networks on.',
    ),
}


def _opts_tracker(ctx):
    ok = ctx.get('trackers') or []
    nn = ctx.get('nn_on', True)
    why = ctx.get('tracker_why') or {}
    opts = [
        _o(
            '',
            _auto('Detector Tracker' if 'combined' in ok else 'Template Tracker' if 'classic' in ok else ''),
            True,
            '',
            'Picks the Detector Tracker with the neural networks on, else the Template Tracker.',
        )
    ]
    for k in ('combined', 'classic', 'nano', 'crawl'):
        name, tip = TRACKER_INFO[k]
        w = (
            ''
            if k in ok
            else why.get(k)
            or (
                'the neural networks are off'
                if not nn and k in ('combined', 'nano')
                else 'not available in this viewer'
            )
        )
        opts.append(_o(k, name, k in ok, w, tip))
    return opts


_OPTS = dict(
    tracker=_opts_tracker,
    det_backend=_opts_det_backend,
    det_model=_opts_det_model,
    ort_provider=_opts_ort_provider,
    ort_threads=_opts_ort_threads,
    box_backend=_opts_box_backend,
    nano_variant=_opts_nano,
    det_mode=lambda c: [
        _o(
            'fast',
            'Fast (GPU fp16 / INT8)',
            True,
            '',
            'About 42 ms per call with ncnn fp16, 71 ms with the INT8 model on the CPU. Masks nearly equal to Exact.',
        ),
        _o(
            'exact',
            'Exact (fp32)',
            True,
            '',
            'About 209 ms per call on the CPU. The reference result; use it to check Fast.',
        ),
    ],
)


def options(sid, ctx):
    return _OPTS[sid](ctx)


def catalog(cfg, ctx):
    """-> list of dict(id, label, help, where, group, options, value, default, forced, inert). cfg: config.json;
    ctx: dict(forced={id: reason} for the mode and the box backend, values={id: value} for the ones the viewer holds
    (det_mode, box_backend), inert={id: reason} selections that do nothing now, box, trackers, tracker_why, nn_on)"""
    out = []
    forced_x, values, inert = ctx.get('forced') or {}, ctx.get('values') or {}, ctx.get('inert') or {}
    for s in SPECS:
        sid = s[ID]
        opts = options(sid, ctx)
        forced = forced_x.get(sid) or (env_forced(sid) if s[WHERE] == 'server' else '')
        val = values.get(sid)
        if val is None:
            v = cfg.get(s[CFG])
            val = v if isinstance(v, str) and v else s[DEFAULT]
        if forced and sid not in values:
            fv = forced.split('=', 1)[-1]
            val = fv if sid != 'nano_variant' else forced
            if val not in [o['v'] for o in opts]:
                opts = opts + [_o(val, val)]
        elif val not in [o['v'] for o in opts] and s[WHERE] == 'server':
            opts = opts + [_o(val, val, False, 'not found here')]
        out.append(
            dict(
                id=sid,
                label=s[LABEL],
                help=s[HELP],
                where=s[WHERE],
                group=s[GROUP],
                options=opts,
                value=val,
                default=s[DEFAULT],
                forced=forced,
                inert=inert.get(sid, ''),
            )
        )
    return out


def check(sid, value, ctx):
    """-> error text or '': value is an option of sid that can run here"""
    if sid not in SPEC or SPEC[sid][WHERE] != 'server':
        return 'unknown selection'
    for o in options(sid, ctx):
        if o['v'] == value:
            return '' if o['ok'] else f"{o['label']} cannot run here: {o['why']}"
    return 'unknown option'
