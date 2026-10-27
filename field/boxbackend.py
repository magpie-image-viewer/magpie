# SPDX-License-Identifier: GPL-3.0-or-later
"""The per-frame box features (af_viewer.py, af_field.py): the C++ sharpness library, required.

The box-based sharpness measurement (AF box, edge sharpness, the focus_abs fa_* features) is the core of
every frame row. It runs in the C++ sharpness library (libsharp, repository sharplib, ABI 4) through
fastframe.analyse(box_measure=cpp_box_measure, classify=cppmodel.classify_row): the crop that fastframe
decodes anyway (with the library's 32 px margin) goes to sharp_measure, so the JPEG is decoded once. Its
rows keep the library's features (lib_*) plus the fa_* columns mapped from its version-1 features, and their
level comes from field/cppmodel.py (the library's contrast model, with focus_abs's subject stage on top when
the detector ran). Since merged33 (owner, 2026-10-27: "Alright, retire the JPEG path.") analyse() keeps that crop
and measures it only when the RAW step gave the frame no RAW Box (the J5 fallback); a frame with a RAW Box has
lib_* NaN with lib_skip 1, and its fa_* columns come from the RAW Box (cppmodel.raw_fa). The sharpness pass of the preview still uses the optional libboxkern kernels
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
    from field import cppbox, cppmodel

    rc, f, be2p = cppbox.measure_u8_2p(crop, box, iso)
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
    lazy = LazyBox()  # the JPEG box measure waits for the RAW step: only a frame with no RAW Box needs it (J5)
    row = fastframe.analyse(path, tile_dir, box_measure=lazy, classify=cppmodel.classify_row, blur=blur)
    if raw and row.get('af_mode') == 'single' and 'error' not in row:
        from field import rawgate  # the merged model's RAW readings (every CR3 frame, no noise gate)

        rawgate.add_to_row(path, row)
    if lazy.args is not None:
        finish_box(row, lazy.args)
    row['box_backend'] = 'cpp'
    return row


class LazyBox:
    """fastframe.analyse's box_measure hook that keeps the JPEG crop instead of measuring it (merged33, owner 2026-10-27: "Alright,
    retire the JPEG path."): the score of a frame with a RAW Box never reads the JPEG box, so analyse measures it afterwards only for
    a frame without one (finish_box). Used by analyse (the AF box) and track.measure (a Subject zone, a Pair Rating crop). Returns the stub row of an unmeasured JPEG box (lib_* NaN, lib_model set, lib_skip 1)"""

    margin = cpp_box_measure.margin

    def __init__(self):
        self.args = None

    def __call__(self, crop, box, iso):
        from field import cppmodel

        self.args = (crop, box, iso)
        nan = math.nan
        row = {cppmodel.PREFIX + k: (0 if k in cppmodel.LIB_INT else nan) for k in cppmodel.LIB_COLS}
        row.update(lib_model=cppmodel.MODEL_V, lib_skip=1)
        row.update(fa_tile75=nan, fa_tiles=0, fa_hf=nan, fa_sn=nan, fa_ob=nan, fa_obn=0)
        return row


def finish_box(row, args):
    """the box columns of a first-pass row once the RAW step has run (analyse, track.measure). With a measured RAW Box (cppmodel.has_raw_box) the
    JPEG box stays unmeasured (lib_* NaN, lib_skip 1) and the fa_* box columns are the RAW Box's (raw_fa: the box the score reads);
    else (a file that is not a CR3, a failed RAW decode, a box under 32 px, the RAW step left out) the JPEG box is measured now
    (cpp_box_measure on the kept crop, lib_skip 0): the J5 fallback reads it. fa_p, fa_level and the Diffraction Correction columns
    are then made again, as fastframe.analyse made them. args: (crop, box, iso) as LazyBox kept them"""
    from field import cppmodel, diffraction

    if cppmodel.has_raw_box(row):
        row.update(cppmodel.raw_fa(row))
    else:
        row.update(cpp_box_measure(*args))
        row['lib_skip'] = 0
    row['fa_p'], row['fa_level'] = cppmodel.classify_row(row)
    row.update(diffraction.row_cols(row))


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
