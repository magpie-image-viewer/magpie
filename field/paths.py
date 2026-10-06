# SPDX-License-Identifier: GPL-3.0-or-later
"""Locations outside the code: the repository root, data folders and the sibling sharplib and crxfast
checkouts.

Nothing here is tied to one machine. Every folder comes from an environment variable, with a default that
is relative to the repository (or the system temp folder) where a sensible one exists:

  MAGPIE_REPO       the repository root (default: the folder above field/, found from this file)
  MAGPIE_RAWS       root folder of the CR3 raws (read only; no default)
  MAGPIE_DATA       bulk working data: caches, model files, virtual environments (no default)
  MAGPIE_BATCHES    folder of new CR3 batches (read only; no default)
  MAGPIE_SHARPLIB   the sharplib checkout (default: <repo>/../sharplib). field/boxbackend.py also
                 accepts a library file or build folder here. libsharp is required; '0' is an error.
  MAGPIE_CANON_CRXFAST    the crxfast library (CR3 metadata reader, field/fastmeta.py, and fast CR3 decoder,
                 field/rawcrop.py): the library file, a folder holding it, or the checkout; crxfast is required, '0'
                 is an error (default: the build folder of <repo>/../crxfast)
  MAGPIE_SCRATCH    scratch folder for temporary output (default: the system temp folder)
  MAGPIE_MODELS     detector model folder (default: $MAGPIE_DATA/_models when MAGPIE_DATA is set, else <repo>/models)

Folders without a default raise MissingPathError, which names the variable to set, when a caller asks for
them with required=True. The functions only resolve paths; they never create or write anything.
"""

import os
import sys
import tempfile
from pathlib import Path


class MissingPathError(RuntimeError):
    """a required folder is not configured or does not exist"""


def _env(name):
    v = os.environ.get(name, '').strip()
    return Path(v).expanduser() if v else None


def repo_root():
    """the repository root: MAGPIE_REPO, else the parent of the field/ package"""
    return _env('MAGPIE_REPO') or Path(__file__).resolve().parents[1]


def _folder(name, what, default=None, required=False):
    p = _env(name) or default
    if p is not None and p.is_dir():
        return p
    if required:
        if p is None:
            raise MissingPathError(f'{what}: set the environment variable {name} to the folder')
        raise MissingPathError(f'{what}: {p} is not a folder (set {name})')
    return p


def raws(required=False):
    """root folder of the CR3 raws (MAGPIE_RAWS), or None when unset"""
    return _folder('MAGPIE_RAWS', 'CR3 raw folder', required=required)


def data(required=False):
    """bulk working data folder (MAGPIE_DATA), or None when unset"""
    return _folder('MAGPIE_DATA', 'bulk data folder', required=required)


def batches(required=False):
    """folder of new CR3 batches (MAGPIE_BATCHES), or None when unset"""
    return _folder('MAGPIE_BATCHES', 'CR3 batch folder', required=required)


def sharplib(required=False):
    """the sharplib checkout: MAGPIE_SHARPLIB when it names a folder, else <repo>/../sharplib"""
    env = _env('MAGPIE_SHARPLIB')
    default = env if env is not None and env.is_dir() else repo_root().parent / 'sharplib'
    if default.is_dir() or not required:
        return default
    raise MissingPathError(
        f'sharplib checkout: {default} is not a folder (clone it next to this repository or set MAGPIE_SHARPLIB)'
    )


def _crxfast_names():
    if sys.platform == 'win32':
        return ['crxfast.dll', 'libcrxfast.dll']
    if sys.platform == 'darwin':
        return ['libcrxfast.dylib', 'libcrxfast.so']
    return ['libcrxfast.so']


def crxfast_candidates():
    """library files of the fast CR3 decoder to try, in order: MAGPIE_CANON_CRXFAST (a library file; or a folder, which
    is searched itself and in its build and build/Release subfolders), else the build folder of the crxfast checkout
    next to this repository. The files need not exist. Raises ValueError for MAGPIE_CANON_CRXFAST=0: crxfast reads the
    CR3 metadata, so it cannot be turned off."""
    v = os.environ.get('MAGPIE_CANON_CRXFAST', '').strip()
    if v == '0':
        raise ValueError('MAGPIE_CANON_CRXFAST=0 is not supported: crxfast reads the CR3 metadata and is required')
    if v:
        p = Path(v).expanduser()
        if not p.is_dir():
            return [p]
        dirs = [p, p / 'build', p / 'build' / 'Release']
    else:
        base = repo_root().parent / 'crxfast'
        dirs = [base / 'build', base / 'build' / 'Release']
    return [d / n for d in dirs for n in _crxfast_names()]


def scratch():
    """scratch folder for temporary output: MAGPIE_SCRATCH, else the system temp folder"""
    return _env('MAGPIE_SCRATCH') or Path(tempfile.gettempdir())


def models():
    """detector model folder: MAGPIE_MODELS, else $MAGPIE_DATA/_models, else <repo>/models (may not exist)"""
    env = _env('MAGPIE_MODELS')
    if env is not None:
        return env
    d = _env('MAGPIE_DATA')
    return d / '_models' if d is not None else repo_root() / 'models'


CAMERA_MOUNT_MSG = 'Camera mounts (PTP/MTP) are too slow to browse. Copy the files to a local folder or use a card reader.'  # shown when a folder lies on a camera mount


def camera_mount(path):
    """True when path lies on a camera mount that is too slow to browse (Linux only; other systems: False).
    The path is resolved with os.path.realpath, so a symbolic link into a mount counts. A mount is a path under
    <runtime>/gvfs (the runtime folder is $XDG_RUNTIME_DIR, else /run/user/<uid>) or ~/.gvfs, or a path with a
    component that starts with mtp:host= or gphoto2:host= (a GVFS mount name). A plain text test would also
    match a folder that only has "mtp:" in its name, so only whole components and folder prefixes are compared."""
    if not sys.platform.startswith('linux') or not path or not isinstance(path, (str, os.PathLike)):
        return False
    try:
        raw = os.path.abspath(os.fspath(path))
        resolved = os.path.realpath(raw)
    except (OSError, ValueError):
        return False
    run = os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}'
    for base in (os.path.join(run, 'gvfs'), os.path.expanduser('~/.gvfs')):
        for b in {os.path.abspath(base), os.path.realpath(base)}:
            if resolved == b or resolved.startswith(b.rstrip(os.sep) + os.sep):
                return True
    return any(part.startswith(('mtp:host=', 'gphoto2:host=')) for p in (raw, resolved) for part in Path(p).parts)
