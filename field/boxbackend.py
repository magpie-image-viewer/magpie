# SPDX-License-Identifier: GPL-3.0-or-later
"""Selectable backend for the per-frame box features (af_viewer.py, af_field.py).

The box-based sharpness measurement (AF box, edge sharpness, the focus_abs fa_* features) is the core of
every frame row. Three implementations exist:

  numpy   field/frame.analyse: the original Python/numpy path. Runs everywhere (it still uses the
          optional focuskern kernels of field/native.py when they are built, which are bit-exact).
  python  field/fastframe.analyse: fastmeta instead of exiftool, and the compiled boxkern kernels
          (field/native/boxkern.c) for the sharpness and fa_* passes. Needs libboxkern (MAGPIE_FASTBOX=0
          turns it off); the rows match numpy's within about 1e-8 relative.
  cpp     the C++ sharpness library (libsharp, repository sharplib) for the box features, through
          fastframe.analyse(box_measure=cpp_box_measure, classify=cppmodel.classify_row): the crop that
          fastframe decodes anyway (with the library's 32 px margin) goes to sharp_measure_u8, so the JPEG is
          decoded once. Its rows keep the library's features (lib_*) plus the fa_* columns mapped from its
          version-1 features, and their band comes from field/cppmodel.py (the library's contrast model,
          with focus_abs's subject stage on top when the detector ran). Works without libboxkern (the
          sharpness pass then runs in numpy).

resolve(requested) picks the backend for this process ('auto' = cpp when available and enabled, else
python when boxkern loads, else numpy) and says why. analyse(path, tile_dir, name) runs one frame and
records the backend that actually produced the row in row['box_backend'].

Cache sharing. python and numpy rows carry the same keys and the same values within the fastframe
tolerances (fa_* about 1e-15, box_lapn / ring_lapn about 1e-8 relative, the preview descriptors
within 0.3 grey levels), so they belong to one FAMILY ('fa') and a cached row of one is accepted by the
other: switching between them never re-analyses a folder. Rows without box_backend come from
frame.analyse (older caches) and count as numpy. cpp rows form their own family, so switching to
or from cpp marks every row of the other family as stale; the viewer re-analyses stale rows in the
background and af_field.py re-analyses them on its next run. MAGPIE_BOX_SHARE=0 gives every backend its
own family (used to test the re-analysis path).

The library is loaded once per process: probe_sharplib in the main process, worker_init in each pool
worker (af_field._init). A worker that cannot load it falls back to python (or numpy) and records that
backend in the row, so the row is re-analysed later rather than mislabelled.
"""
import os, sys

BACKENDS = ('auto', 'cpp', 'python', 'numpy')
FAMILY = {'numpy': 'fa', 'python': 'fa', 'cpp': 'cpp'}
LEGACY = 'numpy'                    # backend of a cached row without box_backend (frame.analyse)
_HERE = os.path.dirname(os.path.abspath(__file__))


def requested(cli=None, cfg=None):
    """the requested backend: the command line, else MAGPIE_BOX_BACKEND, else the saved setting, else auto"""
    v = cli or os.environ.get('MAGPIE_BOX_BACKEND') or cfg or 'auto'
    v = str(v).strip().lower()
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
    """library files to try: MAGPIE_SHARPLIB (a file, or a folder holding the library; '0' turns the probe off),
    else the build folder of an sharplib checkout next to this repository"""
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
    """-> dict(available, path, version, isa, reason): whether libsharp is present and loadable (version 2);
    loads it into this process (field/cppbox.py)"""
    out = dict(available=False, path=None, version=None, isa=None, reason='')
    if os.environ.get('MAGPIE_SHARPLIB', '').strip() == '0':
        out['reason'] = 'disabled (MAGPIE_SHARPLIB=0)'
        return out
    from field import cppbox
    lib = cppbox.load(sharplib_candidates())
    if lib is None:
        out['reason'] = cppbox.error
        return out
    out.update(available=True, path=cppbox.path, version=cppbox.VERSION, isa=cppbox.isa() or None)
    out['reason'] = f'found {cppbox.path} (version {cppbox.VERSION}{", " + out["isa"] if out["isa"] else ""})'
    return out


def cpp_enabled():
    """the cpp backend can produce rated rows: its focus model (field/cppmodel.py) imports"""
    try:
        from field import cppmodel  # noqa: F401
    except Exception:
        return False
    return True


def cpp_box_measure(crop, box, iso):
    """fastframe.analyse's box_measure hook for the C++ library: crop is the uint8 grey decode region, box the
    AF box (ints, crop pixels). -> row keys: lib_* (the library's features), the fa_* columns mapped from its
    version-1 features, and the box-only fa_p / fa_band of the contrast model (field/cppmodel.py)"""
    from field import cppbox, cppmodel
    rc, f = cppbox.measure_u8(crop, box, iso)
    if rc == 0:
        row = cppmodel.row_features(f.as_dict())
    else:                                           # box under 32 px after clipping: nodata, like focus_abs
        row = cppmodel.row_features({})
        row.update(fa_tiles=0, fa_obn=0)
        if rc != cppbox.E_SMALL:
            row['lib_error'] = cppbox.ERRORS.get(rc, f'error {rc}')
    row['fa_p'], row['fa_band'] = cppmodel.lib_band(row)
    return row


cpp_box_measure.margin = 32     # fastframe decodes at least the box plus this margin: the library's own region


def worker_init(name):
    """pool initializer part: load the backend's library once in this worker process"""
    if name == 'cpp':
        from field import cppbox, rawgate
        cppbox.load()
        rawgate.worker_init()


# ---- the compiled Python kernels ----

def fastbox_status():
    """-> (available, reason) of libboxkern (field/fastbox.py), importing it in this process"""
    try:
        from field import fastbox
    except Exception as e:                          # a broken install must not stop the viewer
        return False, f'field.fastbox failed to import ({type(e).__name__}: {e})'
    if fastbox.available:
        return True, f'loaded from {fastbox.reason}'
    return False, fastbox.reason or 'not built'


def resolve(req='auto'):
    """-> dict(name, requested, reason, sharplib, fastbox): the backend this process uses for request req"""
    req = requested(req)
    sl = probe_sharplib() if req in ('auto', 'cpp') else None
    fb_ok, fb_reason = fastbox_status() if req != 'numpy' else (None, 'not used')
    info = dict(requested=req, sharplib=sl, fastbox=dict(available=fb_ok, reason=fb_reason))
    py_or_numpy = ('python', f'boxkern {fb_reason}') if fb_ok else ('numpy', f'boxkern not available ({fb_reason})')
    if req == 'numpy':
        name, why = 'numpy', 'requested'
    elif req == 'python':
        name, why = ('python', 'requested') if fb_ok else ('numpy', f'python requested, but boxkern is not available '
                                                                    f'({fb_reason}); falling back to numpy')
    elif req == 'cpp':
        if sl['available'] and cpp_enabled():
            name, why = 'cpp', f"requested; {sl['reason']}"
        else:
            what = (f"the C++ library is present ({sl['reason']}) but field/cppmodel.py failed to import"
                    if sl['available'] else f"the C++ library is not available ({sl['reason']})")
            name, sub = py_or_numpy
            why = f'cpp requested, but {what}; falling back to {name} ({sub})'
    else:                                           # auto
        if sl['available'] and cpp_enabled():
            name, why = 'cpp', sl['reason']
        else:
            name, sub = py_or_numpy
            note = (f"C++ library present but field/cppmodel.py failed to import ({sl['reason']})" if sl['available']
                    else f"C++ library {sl['reason']}")
            why = f'{sub}; {note}'
    info.update(name=name, reason=why)
    return info


def describe(info):
    """one log line for resolve()'s result"""
    return f"box backend: {info['name']} (requested {info['requested']}): {info['reason']}"


# ---- per frame ----

def analyse(path, tile_dir=None, name='numpy'):
    """one frame row from backend `name` (as resolved in the main process); row['box_backend'] is the backend
    that produced it (python falls back to numpy inside fastframe when boxkern did not load in this process)"""
    lib = None
    if name == 'cpp':
        from field import cppbox
        lib = cppbox.load() if cpp_enabled() else None
    if lib is not None:
        from field import cppmodel, fastframe
        row = fastframe.analyse(path, tile_dir, box_measure=cpp_box_measure, classify=cppmodel.classify_row)
        used = 'cpp'
        if row.get('af_mode') == 'single' and 'error' not in row:
            from field import rawgate               # the merged model's RAW features, when the noise gate is on
            rawgate.add_to_row(path, row)
    elif name in ('python', 'cpp'):
        from field import fastbox, fastframe
        row = fastframe.analyse(path, tile_dir)
        used = 'python' if fastbox.available else 'numpy'
    else:
        from field import frame
        row = frame.analyse(path, tile_dir)
        used = 'numpy'
    row['box_backend'] = used
    return row


def row_backend(r):
    """backend of a cached row (rows from before box_backend existed come from frame.analyse)"""
    b = r.get('box_backend') if isinstance(r, dict) else None
    return b if isinstance(b, str) and b in FAMILY else LEGACY


def family(name):
    if os.environ.get('MAGPIE_BOX_SHARE', '1') == '0':
        return name
    return FAMILY.get(name, name)


def rescore_row(r):
    """(p, band) of a cached row from its stored features with the current model of its backend family, or
    None for rows that focus_abs rates (the caller keeps its own vectorised focus_abs path)"""
    if row_backend(r) == 'cpp':
        from field import cppmodel
        return cppmodel.classify_row(r)
    return None


def compatible(r, active):
    """a cached row r can stand for backend `active` (same family; error rows always count as current). A cpp
    row must also come from the current library model (lib_model == cppmodel.MODEL_V)."""
    if not isinstance(r, dict) or 'error' in r:
        return True
    if family(row_backend(r)) != family(active):
        return False
    if row_backend(r) == 'cpp':
        from field import cppmodel
        return r.get('lib_model') == cppmodel.MODEL_V
    return True
