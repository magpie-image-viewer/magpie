"""Registry of running viewers: one small JSON file per process in <scratch>/magpie-viewers/<pid>.json.

register() writes the file after the port is bound and removes it again at a clean exit (atexit; the
SIGINT and SIGTERM handlers of af_viewer.py end in a normal exit). tools/viewers.py reads the folder to list
viewers and to stop only the ones an owner started. Standard library only."""

import atexit
import json
import os
import sys
import time

from . import paths

OWNER_ENV = 'MAGPIE_VIEWER_OWNER'  # default owner name when --owner is not given
OWNER_DEFAULT = 'user'  # viewers a person starts; agents pass "agent" or "agent:<session>"


def registry_dir():
    """folder that holds the registry files: <scratch>/magpie-viewers (scratch = MAGPIE_SCRATCH, else the system
    temp folder). Returns a pathlib.Path; it may not exist yet."""
    return paths.scratch() / 'magpie-viewers'


def default_owner():
    """owner name when --owner is absent: env MAGPIE_VIEWER_OWNER, else 'user'"""
    return os.environ.get(OWNER_ENV, '').strip() or OWNER_DEFAULT


def register(port, host, owner, state_dir, roots):
    """write <registry_dir>/<pid>.json for this process and arrange its removal at exit. The record holds pid,
    port, host, owner, state_dir, roots, started (epoch seconds) and argv0. Returns the file path, or None when
    the folder cannot be written (the viewer then runs unregistered; a warning goes to stderr)."""
    rec = dict(
        pid=os.getpid(),
        port=port,
        host=host,
        owner=owner,
        state_dir=os.path.abspath(state_dir),
        roots=list(roots),
        started=time.time(),
        argv0=os.path.basename(sys.argv[0]),
    )
    f = registry_dir() / f'{rec["pid"]}.json'
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix('.tmp')
        tmp.write_text(json.dumps(rec))
        os.replace(tmp, f)
    except OSError as e:
        print(f'warning: viewer registry not written: {e}', file=sys.stderr)
        return None

    def drop():
        try:
            f.unlink()
        except OSError:
            pass

    atexit.register(drop)
    return f
