# SPDX-License-Identifier: GPL-3.0-or-later
"""The per-frame box features (af_viewer.py, af_field.py): the C++ sharpness library, required.

The box-based sharpness measurement (AF box, edge sharpness, the focus_abs fa_* features) is the core of
every frame row. It runs in the C++ sharpness library (libsharp, repository sharplib, ABI 4) through
fastframe.analyse(box_measure=cpp_box_measure, classify=cppmodel.classify_row): the crop that fastframe
decodes anyway (with the library's 32 px margin) goes to sharp_measure, so the JPEG is decoded once. Its
rows keep the library's features (lib_*) plus the fa_* columns mapped from its version-1 features, and their
level comes from field/cppmodel.py (the library's contrast model, with focus_abs's subject stage on top when
the detector ran). The sharpness pass of the preview still uses the optional libboxkern kernels
(field/native/boxkern.c) and runs in numpy without them.

There is no Python or numpy fallback any more: the python and numpy box backends of earlier versions are
gone. resolve() raises SharplibMissing, with the build instructions, when the library is missing, is not
ABI 4, or field/cppmodel.py does not import; require() turns that into a process exit with the same
text (af_viewer.py and af_field.py call it at startup). MAGPIE_SHARPLIB=0 no longer turns the library off: it
is an error. requested() still accepts 'auto' and 'cpp'; 'python' and 'numpy' (an old setting, environment
variable or command line) print a warning and mean cpp, so an old configuration does not crash.

Cache. Every row records the backend in row['box_backend']. Rows without it, or with 'python' or 'numpy',
come from the removed backends (or from frame.analyse in older caches); compatible() rejects them, so the
viewer re-analyses them in the background and af_field.py on its next run. A cpp row of a single-box frame
must also come from the current library model (lib_model == cppmodel.MODEL_V); a frame without a measured
single AF box has no library features and no lib_model, so its cpp row is always current.

The library is loaded once per process: probe_sharplib in the main process, worker_init in each pool worker
(af_field._init).
"""

import math, os, sys

BACKENDS = ('auto', 'cpp')  # accepted values; 'python' and 'numpy' are removed and map to cpp (requested)
REMOVED = ('python', 'numpy')  # backends of earlier versions
LEGACY = 'numpy'  # backend of a cached row without box_backend (frame.analyse)
_HERE = os.path.dirname(os.path.abspath(__file__))

BUILD_HELP = (
    'libsharp (repository sharplib, ABI 4, sharp_abi_version() 4) is required. Build it next to this repository:\n'
    '  cmake -S ../sharplib -B ../sharplib/build -DCMAKE_BUILD_TYPE=Release\n'
    '  cmake --build ../sharplib/build --config Release\n'
    'or run launch.py, which builds it. To keep the library elsewhere, set MAGPIE_SHARPLIB to its build folder '
    'or the library file (MAGPIE_SHARPLIB=0 is not supported). See docs/getting-started/INSTALL.md.'
)


class SharplibMissing(RuntimeError):
    """libsharp is missing, has the wrong version or its model does not import; str() says why and how to build it"""


def requested(cli=None, cfg=None):
    """the requested backend: the command line, else MAGPIE_BOX_BACKEND, else the saved setting, else auto. The
    removed values 'python' and 'numpy' print a warning and give 'cpp'; an unknown value raises ValueError"""
    v = cli or os.environ.get('MAGPIE_BOX_BACKEND') or cfg or 'auto'
    v = str(v).strip().lower()
    if v in REMOVED:
        print(f'warning: the {v} box backend is removed; using cpp (the C++ sharpness library)', file=sys.stderr)
        return 'cpp'
    if v not in BACKENDS:
        raise ValueError(f'unknown box backend {v!r} (one of {", ".join(BACKENDS)})')
    return v


# ---- the C++ library ----


def _sharplib_names():
    if sys.platform == 'win32':
        return ['sharp.dll', 'libsharp.dll']
    if sys.platform == 'darwin':
        return ['libsharp.dylib', 'libsharp.so']
    return ['libsharp.so']


def sharplib_candidates():
    """library files to try: MAGPIE_SHARPLIB (a file, or a folder holding the library), else the build folder
    of an sharplib checkout next to this repository. MAGPIE_SHARPLIB=0 gives none (probe_sharplib reports it)"""
    env = os.environ.get('MAGPIE_SHARPLIB', '').strip()
    if env == '0':
        return []
    if env:
        dirs = [env] if os.path.isdir(env) else None
        if dirs is None:
            return [env]
    else:
        repo = os.path.dirname(_HERE)
        base = os.path.join(os.path.dirname(repo), 'sharplib')
        dirs = [os.path.join(base, 'build'), os.path.join(base, 'build', 'Release')]
    return [os.path.join(d, n) for d in dirs for n in _sharplib_names()]


def probe_sharplib():
    """-> dict(available, path, version, isa, reason): whether libsharp is present and loadable (ABI 4);
    loads it into this process (field/cppbox.py)"""
    out = dict(available=False, path=None, version=None, isa=None, reason='')
    if os.environ.get('MAGPIE_SHARPLIB', '').strip() == '0':
        out['reason'] = 'MAGPIE_SHARPLIB=0 is not supported any more: libsharp is required'
        return out
    from field import cppbox

    lib = cppbox.load(sharplib_candidates())
    if lib is None:
        out['reason'] = cppbox.error
        return out
    miss = cppbox.missing_exports(lib)
    if miss:  # an older ABI-4 build: the scores need these exports (cppbox.REQUIRED_EXPORTS)
        out['reason'] = (
            f'{cppbox.path} (ABI {cppbox.VERSION}) lacks {", ".join(miss)}, which the scores need: rebuild sharplib'
        )
        return out
    out.update(available=True, path=cppbox.path, version=cppbox.VERSION, isa=cppbox.isa() or None)
    out['reason'] = f'found {cppbox.path} (ABI {cppbox.VERSION}{", " + out["isa"] if out["isa"] else ""})'
    return out


def cpp_enabled():
    """the box features can produce rated rows: their focus model (field/cppmodel.py) imports"""
    try:
        from field import cppmodel  # noqa: F401
    except Exception:
        return False
    return True


def cpp_box_measure(crop, box, iso):
    """fastframe.analyse's box_measure hook for the C++ library: crop is the uint8 grey decode region, box the
    AF box (ints, crop pixels). -> row keys: lib_* (the library's features), the fa_* columns mapped from its
    version-1 features, and the box-only fa_p / fa_level of the contrast model (field/cppmodel.py)"""
    from field import cppbox

    rc, f, be2p = cppbox.measure_u8_2p(crop, box, iso)
    row = cpp_box_row(rc, f, be2p)
    row.update(jpeg_tone(crop, box))
    return row


cpp_box_measure.facade = True  # fastframe.analyse may run its decode and measurement through the imgcore facade


def cpp_box_row(rc, f, be2p):
    """the row keys of one library box measurement (rc, the cppbox.Features f, the two-pass Box Edges be2p): lib_*, the fa_*
    columns of its version-1 features and the box-only fa_p / fa_level (cpp_box_measure without the tone range)"""
    from field import cppbox, cppmodel

    if rc == 0:
        d = f.as_dict()
        d['es_q75_2p'] = be2p  # two-pass Box Edges (merged32)
        row = cppmodel.row_features(d)
    else:  # box under 32 px after clipping: nodata, like focus_abs
        row = cppmodel.row_features({})
        row.update(fa_tiles=0, fa_obn=0)
        if rc != cppbox.E_SMALL:
            row['lib_error'] = cppbox.ERRORS.get(rc, f'error {rc}')
    row['fa_p'], row['fa_level'] = cppmodel.lib_level(row)
    return row


TONE_Q = (1, 50, 99)  # percent: the tone range of the JPEG box (jpeg_tone)


def tone_cols(q):
    """jpeg_tone's row keys from its three percentiles"""
    return dict(lib_jp_p1=float(q[0]), lib_jp_med=float(q[1]), lib_jp_p99=float(q[2]))


def jpeg_tone(crop, box):
    """the tone range of the JPEG box, as row keys lib_jp_p1, lib_jp_med, lib_jp_p99 (grey levels, 0 to 255, of the box clipped to the
    crop; NaN for an empty box). rawgate.jpeg_reject reads them: a box with no tone range cannot carry the box inputs"""
    import numpy as np

    from field import cppbox

    h, w = crop.shape[:2]
    x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3])
    if x1 <= x0 or y1 <= y0:
        return dict(lib_jp_p1=math.nan, lib_jp_med=math.nan, lib_jp_p99=math.nan)
    q = cppbox.u8_percentiles(crop, (x0, y0, x1, y1), TONE_Q) if crop.dtype == np.uint8 and crop.ndim == 2 else None
    if q is None:  # a library without the export, or another array type
        q = np.percentile(crop[y0:y1, x0:x1], TONE_Q)
    return tone_cols(q)


cpp_box_measure.margin = 32  # fastframe decodes at least the box plus this margin: the library's own region


def worker_init(name='cpp'):
    """pool initializer part: load the library once in this worker process"""
    from field import cppbox, rawgate

    cppbox.load()
    rawgate.worker_init()


def resolve(req='auto'):
    """-> dict(name, requested, reason, sharplib): the backend this process uses for request req, always 'cpp'.
    Raises SharplibMissing (the reason and the build instructions) when libsharp cannot be used"""
    req = requested(req)
    sl = probe_sharplib()
    if not sl['available']:
        raise SharplibMissing(f"the C++ library is not available ({sl['reason']})\n{BUILD_HELP}")
    if not cpp_enabled():
        raise SharplibMissing(f"the C++ library is present ({sl['reason']}) but field/cppmodel.py failed to import")
    return dict(name='cpp', requested=req, sharplib=sl, reason=sl['reason'])


def require(cli=None, cfg=None):
    """resolve() for a program's start: -> its dict, or exit the process with the SharplibMissing text. A bad
    request (an unknown backend name) exits too. cli, cfg as in requested()"""
    try:
        return resolve(requested(cli, cfg))
    except (SharplibMissing, ValueError) as e:
        sys.exit(f'error: {e}')


def describe(info):
    """one log line for resolve()'s result"""
    return f"box backend: {info['name']} (requested {info['requested']}): {info['reason']}"


# ---- per frame ----


def analyse(path, tile_dir=None, name='cpp', raw=True, blur=True):
    """one frame row from the C++ library (name is kept for the callers: always 'cpp'); row['box_backend'] is
    'cpp'. Raises SharplibMissing when the library does not load in this process. raw False leaves out the RAW
    step (the RAW Box and the RAW readings): the caller may run rawgate.add_to_row on the returned row later.
    blur False leaves the Blur Meter out (fastframe.analyse)"""
    from field import cppbox, cppmodel, fastframe

    if cppbox.load() is None or not cpp_enabled():
        raise SharplibMissing(f'the C++ library does not load in this process ({cppbox.error})\n{BUILD_HELP}')
    row = fastframe.analyse(path, tile_dir, box_measure=cpp_box_measure, classify=cppmodel.classify_row, blur=blur)
    if raw and row.get('af_mode') == 'single' and 'error' not in row:
        from field import rawgate  # the merged model's RAW readings (every CR3 frame, no noise gate)

        rawgate.add_to_row(path, row)
    row['box_backend'] = 'cpp'
    return row


def row_backend(r):
    """backend of a cached row (rows from before box_backend existed come from frame.analyse: 'numpy')"""
    b = r.get('box_backend') if isinstance(r, dict) else None
    return b if isinstance(b, str) and b in REMOVED + ('cpp',) else LEGACY


def rescore_row(r):
    """(p, level) of a cached cpp row from its stored features with the current model, or None for older rows
    that focus_abs rates (the caller keeps its own vectorised focus_abs path)"""
    if row_backend(r) == 'cpp':
        from field import cppmodel

        return cppmodel.classify_row(r)
    return None


def compatible(r):
    """a cached row r is current: a cpp row from the current library model (lib_model == cppmodel.MODEL_V);
    error rows always count as current, and so do the cpp rows of frames without a measured single AF box
    (multi-box, box-less, or a box under 16 px: the library measured nothing, the row carries no lib_model).
    Rows of the removed python / numpy backends are not"""
    if not isinstance(r, dict) or 'error' in r:
        return True
    if row_backend(r) != 'cpp':
        return False
    if r.get('af_mode') != 'single' or not r.get('mbox'):
        return True
    from field import cppmodel

    return r.get('lib_model') == cppmodel.MODEL_V
