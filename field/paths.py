# SPDX-License-Identifier: GPL-3.0-or-later
"""Locations outside the code: the repository root, data folders and the sibling r52-sharplib and r52-crxfast
checkouts.

Nothing here is tied to one machine. Every folder comes from an environment variable, with a default that
is relative to the repository (or the system temp folder) where a sensible one exists:

  R52_REPO       the repository root (default: the folder above field/, found from this file)
  R52_RAWS       root folder of the CR3 raws (read only; no default)
  R52_DATA       bulk working data: caches, model files, virtual environments (no default)
  R52_BATCHES    folder of new CR3 batches (read only; no default)
  R52_SHARPLIB   the r52-sharplib checkout (default: <repo>/../r52-sharplib). field/boxbackend.py also
                 accepts a library file or build folder here, and '0' to turn the library off.
  R52_CRXFAST    the fast CR3 decoder library of the r52-crxfast checkout, used by field/rawcrop.py: the library
                 file, a folder holding it, or the checkout; '0' turns it off (default: the build folder of
                 <repo>/../r52-crxfast)
  R52_SCRATCH    scratch folder for temporary output (default: the system temp folder)
  R52_MODELS     detector model folder (default: $R52_DATA/_models when R52_DATA is set, else <repo>/models)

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
    """the repository root: R52_REPO, else the parent of the field/ package"""
    return _env('R52_REPO') or Path(__file__).resolve().parents[1]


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
    """root folder of the CR3 raws (R52_RAWS), or None when unset"""
    return _folder('R52_RAWS', 'CR3 raw folder', required=required)


def data(required=False):
    """bulk working data folder (R52_DATA), or None when unset"""
    return _folder('R52_DATA', 'bulk data folder', required=required)


def batches(required=False):
    """folder of new CR3 batches (R52_BATCHES), or None when unset"""
    return _folder('R52_BATCHES', 'CR3 batch folder', required=required)


def sharplib(required=False):
    """the r52-sharplib checkout: R52_SHARPLIB when it names a folder, else <repo>/../r52-sharplib"""
    env = _env('R52_SHARPLIB')
    default = env if env is not None and env.is_dir() else repo_root().parent / 'r52-sharplib'
    if default.is_dir() or not required:
        return default
    raise MissingPathError(f'r52-sharplib checkout: {default} is not a folder '
                           '(clone it next to this repository or set R52_SHARPLIB)')


def _crxfast_names():
    if sys.platform == 'win32':
        return ['crxfast.dll', 'libcrxfast.dll']
    if sys.platform == 'darwin':
        return ['libcrxfast.dylib', 'libcrxfast.so']
    return ['libcrxfast.so']


def crxfast_candidates():
    """library files of the fast CR3 decoder to try, in order: R52_CRXFAST (a library file; or a folder, which
    is searched itself and in its build and build/Release subfolders; '0' gives no candidates), else the build
    folder of the r52-crxfast checkout next to this repository. The files need not exist."""
    v = os.environ.get('R52_CRXFAST', '').strip()
    if v == '0':
        return []
    if v:
        p = Path(v).expanduser()
        if not p.is_dir():
            return [p]
        dirs = [p, p / 'build', p / 'build' / 'Release']
    else:
        base = repo_root().parent / 'r52-crxfast'
        dirs = [base / 'build', base / 'build' / 'Release']
    return [d / n for d in dirs for n in _crxfast_names()]


def scratch():
    """scratch folder for temporary output: R52_SCRATCH, else the system temp folder"""
    return _env('R52_SCRATCH') or Path(tempfile.gettempdir())


def models():
    """detector model folder: R52_MODELS, else $R52_DATA/_models, else <repo>/models (may not exist)"""
    env = _env('R52_MODELS')
    if env is not None:
        return env
    d = _env('R52_DATA')
    return d / '_models' if d is not None else repo_root() / 'models'
