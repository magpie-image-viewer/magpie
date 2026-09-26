# SPDX-License-Identifier: GPL-3.0-or-later
"""Path roots for the analysis scripts, resolved from environment variables.

The research scripts under analysis-scripts/ were written against fixed local
directories. They now read those roots from the environment instead:

    REPO         the r52 checkout: env R52_REPO, else the parent of this directory
    SHARPLIB     the r52-sharplib checkout: env R52_SHARPLIB, else <repo>/../r52-sharplib
    RAWS         CR3 root (park1/, park1-work/, park1-blindkey/, checkpoints/): env R52_RAWS
    DATA         bulk work data (batches, caches, models, venvs): env R52_DATA
    BATCHES      CR3 batches on the second disk: env R52_BATCHES
    SCRATCH      scratch directory for intermediate outputs: env R52_SCRATCH,
                 else the system temporary directory
    TRANSCRIPTS  agent session transcripts (JSONL) read by the provenance
                 checks: env R52_TRANSCRIPTS

Values are strings without a trailing separator, looked up on each access, so
a script only fails when it actually uses a root that is not configured.

Use from a script (adjust the number of ".." to the script's depth below
analysis-scripts/):

    import os as _os, sys as _sys
    _sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
    import _r52paths as R52P
    frames = f"{R52P.RAWS}/park1/100EOSR5"
"""
import os
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))


class R52PathError(RuntimeError):
    """A required path root is not configured or does not exist."""


def _clean(value):
    stripped = value.rstrip("/\\")
    return stripped or value


def _required(var, what):
    value = os.environ.get(var)
    if not value:
        raise R52PathError(
            f"environment variable {var} is not set; set it to {what}")
    return _clean(value)


def _repo():
    value = os.environ.get("R52_REPO")
    if value:
        return _clean(value)
    return os.path.dirname(_HERE)


def _sharplib():
    value = os.environ.get("R52_SHARPLIB")
    if value:
        return _clean(value)
    default = os.path.join(os.path.dirname(_repo()), "r52-sharplib")
    if not os.path.isdir(default):
        raise R52PathError(
            "environment variable R52_SHARPLIB is not set and the default "
            f"{default} does not exist; set R52_SHARPLIB to the r52-sharplib checkout")
    return default


_ROOTS = {
    "REPO": _repo,
    "SHARPLIB": _sharplib,
    "RAWS": lambda: _required(
        "R52_RAWS", "the CR3 root (the directory holding park1/, park1-work/, ...)"),
    "DATA": lambda: _required(
        "R52_DATA", "the bulk work-data directory (batches, caches, models)"),
    "BATCHES": lambda: _required(
        "R52_BATCHES", "the directory holding the newer CR3 batches"),
    "SCRATCH": lambda: _clean(os.environ.get("R52_SCRATCH") or tempfile.gettempdir()),
    "TRANSCRIPTS": lambda: _required(
        "R52_TRANSCRIPTS", "the directory of agent session transcripts (JSONL)"),
}


def __getattr__(name):
    try:
        resolve = _ROOTS[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    return resolve()


def __dir__():
    return sorted(list(globals()) + list(_ROOTS))
