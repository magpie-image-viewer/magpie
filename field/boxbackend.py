"""Selectable backend for the per-frame box features (af_viewer.py, af_field.py).

The box-based sharpness measurement (AF box, edge sharpness, the focus_abs fa_* features) is the core of
every frame row. Three implementations exist or are planned:

  numpy   field/frame.analyse: the original Python/numpy path. Runs everywhere (it still uses the
          optional r52fa kernels of field/native.py when they are built, which are bit-exact).
  python  field/fastframe.analyse: fastmeta instead of exiftool, and the compiled r52fb kernels
          (field/native/r52fb.c) for the sharpness and fa_* passes. Needs libr52fb (R52_FASTBOX=0
          turns it off); the rows match numpy's within about 1e-8 relative.
  cpp     the C++ sharpness library (libsharp, repository r52-sharplib) for the box features.
          Reserved: the library is detected and reported, but its features need their own fitted
          focus model before its rows can be rated, so for now it falls back to python.

resolve(requested) picks the backend for this process ('auto' = cpp when available and enabled, else
python when r52fb loads, else numpy) and says why. analyse(path, tile_dir, name) runs one frame and
records the backend that actually produced the row in row['box_backend'].

Cache sharing. python and numpy rows carry the same keys and the same values within the fastframe
tolerances (fa_* within 6e-15, box_lapn / ring_lapn within 2.3e-8 relative, the preview descriptors
within 0.3 grey levels), so they belong to one FAMILY ('fa') and a cached row of one is accepted by the
other: switching between them never re-analyses a folder. Rows without box_backend come from
frame.analyse (older caches) and count as numpy. cpp rows will form their own family, so switching to
or from cpp marks every row of the other family as stale; the viewer re-analyses stale rows in the
background and af_field.py re-analyses them on its next run. R52_BOX_SHARE=0 gives every backend its
own family (used to test the re-analysis path).

Step 2 (the C++ library with its own model) only has to set CPP_MODEL and fill in cpp_box_measure (the
mapping of the library's Features to row keys, and the band from the fitted model).
"""
import ctypes, ctypes.util, os, sys

BACKENDS = ('auto', 'cpp', 'python', 'numpy')
FAMILY = {'numpy': 'fa', 'python': 'fa', 'cpp': 'cpp'}
LEGACY = 'numpy'                    # backend of a cached row without box_backend (frame.analyse)
CPP_MODEL = None                    # step 2: the fitted focus model for the library's features
_HERE = os.path.dirname(os.path.abspath(__file__))


def requested(cli=None, cfg=None):
    """the requested backend: the command line, else R52_BOX_BACKEND, else the saved setting, else auto"""
    v = cli or os.environ.get('R52_BOX_BACKEND') or cfg or 'auto'
    v = str(v).strip().lower()
    if v not in BACKENDS:
        raise ValueError(f'unknown box backend {v!r} (one of {", ".join(BACKENDS)})')
    return v


# ---- the C++ library (reserved) ----

def _sharplib_names():
    if sys.platform == 'win32':
        return ['sharp.dll', 'libsharp.dll']
    if sys.platform == 'darwin':
        return ['libsharp.dylib', 'libsharp.so']
    return ['libsharp.so']


def sharplib_candidates():
    """library files to try: R52_SHARPLIB (a file, or a folder holding the library; '0' turns the probe off),
    else the build folder of an r52-sharplib checkout next to this repository"""
    env = os.environ.get('R52_SHARPLIB', '').strip()
    if env == '0':
        return []
    if env:
        dirs = [env] if os.path.isdir(env) else None
        if dirs is None:
            return [env]
    else:
        repo = os.path.dirname(_HERE)
        base = os.path.join(os.path.dirname(repo), 'r52-sharplib')
        dirs = [os.path.join(base, 'build'), os.path.join(base, 'build', 'Release')]
    return [os.path.join(d, n) for d in dirs for n in _sharplib_names()]


def probe_sharplib():
    """-> dict(available, path, version, isa, reason): whether libsharp is present and loadable. Only the
    main process calls this; nothing else in the library is used yet."""
    out = dict(available=False, path=None, version=None, isa=None, reason='')
    if os.environ.get('R52_SHARPLIB', '').strip() == '0':
        out['reason'] = 'disabled (R52_SHARPLIB=0)'
        return out
    tried = []
    for p in sharplib_candidates():
        if not os.path.isfile(p):
            tried.append(p)
            continue
        try:
            lib = ctypes.CDLL(p)
            lib.sharp_version.restype = ctypes.c_int
            lib.sharp_measure_u8                    # the entry point step 2 will use
            out.update(available=True, path=p, version=int(lib.sharp_version()))
            try:
                lib.sharp_get_isa.restype = ctypes.c_int
                lib.sharp_isa_name.restype = ctypes.c_char_p
                lib.sharp_isa_name.argtypes = [ctypes.c_int]
                out['isa'] = lib.sharp_isa_name(lib.sharp_get_isa()).decode()
            except (AttributeError, OSError, UnicodeDecodeError):
                pass
            out['reason'] = f'found {p} (version {out["version"]}{", " + out["isa"] if out["isa"] else ""})'
            return out
        except (OSError, AttributeError) as e:
            out['reason'] = f'{p}: {e}'
            return out
    out['reason'] = 'not found (' + (', '.join(tried) if tried else 'no candidate path') + '; set R52_SHARPLIB)'
    return out


def cpp_enabled():
    """the cpp backend can produce rated rows: needs the fitted model (step 2)"""
    return CPP_MODEL is not None


def cpp_box_measure(crop, box, iso):
    """step 2: fastframe.analyse's box_measure hook for the C++ library (crop: uint8 grey crop, box: the AF
    box in crop coordinates) -> dict of row keys. Not implemented until the library's model is fitted."""
    raise NotImplementedError('the cpp box backend has no fitted model yet')


# ---- the compiled Python kernels ----

def fastbox_status():
    """-> (available, reason) of libr52fb (field/fastbox.py), importing it in this process"""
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
    py_or_numpy = ('python', f'r52fb {fb_reason}') if fb_ok else ('numpy', f'r52fb not available ({fb_reason})')
    if req == 'numpy':
        name, why = 'numpy', 'requested'
    elif req == 'python':
        name, why = ('python', 'requested') if fb_ok else ('numpy', f'python requested, but r52fb is not available '
                                                                    f'({fb_reason}); falling back to numpy')
    elif req == 'cpp':
        if sl['available'] and cpp_enabled():
            name, why = 'cpp', 'requested'
        else:
            what = (f"the C++ library is present ({sl['reason']}) but its box model is not fitted yet"
                    if sl['available'] else f"the C++ library is not available ({sl['reason']})")
            name, sub = py_or_numpy
            why = f'cpp requested, but {what}; falling back to {name} ({sub})'
    else:                                           # auto
        if sl['available'] and cpp_enabled():
            name, why = 'cpp', sl['reason']
        else:
            name, sub = py_or_numpy
            note = (f"C++ library present but not enabled yet (no fitted model; {sl['reason']})" if sl['available']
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
    that produced it (python falls back to numpy inside fastframe when r52fb did not load in this process)"""
    if name == 'cpp' and cpp_enabled():
        from field import fastframe
        row = fastframe.analyse(path, tile_dir, box_measure=cpp_box_measure)
        used = 'cpp'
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
    if os.environ.get('R52_BOX_SHARE', '1') == '0':
        return name
    return FAMILY.get(name, name)


def compatible(r, active):
    """a cached row r can stand for backend `active` (same family; error rows always count as current)"""
    if not isinstance(r, dict) or 'error' in r:
        return True
    return family(row_backend(r)) == family(active)
