#!/usr/bin/env python3
"""List and stop running Magpie viewers by owner, so an agent never touches a viewer it did not start.

usage:
  python tools/viewers.py list [--owner X]
  python tools/viewers.py stop (--owner X | --port N | --pid N)

af_viewer.py writes <scratch>/magpie-viewers/<pid>.json at startup (see field/viewer_registry.py) and removes
it at a clean exit. `list` prints pid, port, owner, state folder and whether the process is alive, and deletes
the entries of dead processes. `stop` signals only registry entries that match the selector and whose process
still is an af_viewer.py (Linux: /proc/<pid>/cmdline names it): SIGINT first, up to 15 s of waiting, then
SIGTERM. It refuses to run without a selector and never matches by process name. On Windows the signals are
TerminateProcess through os.kill. Standard library only; the runtime never imports this file."""

import argparse
import json
import os
import signal
import sys
import time
from pathlib import Path

WAIT_S = 15  # seconds to wait after SIGINT before SIGTERM
WINDOWS = os.name == 'nt'


def registry_dir():
    """<scratch>/magpie-viewers, scratch = MAGPIE_SCRATCH, else the system temp folder (same rule as
    field/paths.py)"""
    import tempfile

    env = os.environ.get('MAGPIE_SCRATCH', '').strip()
    return Path(env) / 'magpie-viewers' if env else Path(tempfile.gettempdir()) / 'magpie-viewers'


def pid_alive(pid):
    """True when a process with this pid exists (Linux: /proc; Windows: OpenProcess; else signal 0)"""
    if pid <= 0:
        return False
    if WINDOWS:
        import ctypes

        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    if Path('/proc').is_dir():
        try:
            return Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[0] != 'Z'
        except (OSError, IndexError):
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def is_viewer(pid):
    """True when the process is alive and (where the command line can be read, Linux) names af_viewer.py"""
    if not pid_alive(pid):
        return False
    try:
        return b'af_viewer.py' in Path(f'/proc/{pid}/cmdline').read_bytes()
    except OSError:
        return not Path('/proc').is_dir()  # no /proc: the pid is all we can check


def entries():
    """-> list of (file, record) of the registry; unreadable files are dropped"""
    out = []
    for f in sorted(registry_dir().glob('*.json')):
        try:
            rec = json.loads(f.read_text())
            int(rec['pid'])
        except (OSError, ValueError, KeyError, TypeError):
            f.unlink(missing_ok=True)
            continue
        out.append((f, rec))
    return out


def prune():
    """delete entries whose process is gone or no longer is a viewer; -> the live (file, record) list"""
    live = []
    for f, rec in entries():
        if is_viewer(int(rec['pid'])):
            live.append((f, rec))
        else:
            f.unlink(missing_ok=True)
    return live


def cmd_list(a):
    rows = [(f, r) for f, r in prune() if a.owner is None or r.get('owner') == a.owner]
    if not rows:
        print('no viewers')
        return 0
    for _, r in rows:
        print(f'pid={r["pid"]} port={r["port"]} owner={r["owner"]} state_dir={r["state_dir"]} alive=yes')
    return 0


def stop_one(f, rec):
    """SIGINT, wait up to WAIT_S, then SIGTERM; -> True when the process is gone"""
    pid = int(rec['pid'])
    if not is_viewer(pid):  # recheck right before signalling: the pid may have been reused
        f.unlink(missing_ok=True)
        return True
    steps = [(signal.SIGTERM, 5)] if WINDOWS else [(signal.SIGINT, WAIT_S), (signal.SIGTERM, 10)]
    for sig, wait in steps:
        try:
            os.kill(pid, sig)
        except OSError:
            break
        end = time.time() + wait
        while time.time() < end and pid_alive(pid):
            time.sleep(0.2)
        if not pid_alive(pid):
            break
    gone = not pid_alive(pid)
    if gone:
        f.unlink(missing_ok=True)
    return gone


def cmd_stop(a):
    if a.owner is None and a.port is None and a.pid is None:
        print('refusing to stop without a selector: give --owner, --port or --pid', file=sys.stderr)
        return 2
    rows = []
    for f, r in prune():
        if a.owner is not None and r.get('owner') != a.owner:
            continue
        if a.port is not None and int(r.get('port', -1)) != a.port:
            continue
        if a.pid is not None and int(r['pid']) != a.pid:
            continue
        rows.append((f, r))
    if not rows:
        print('no matching viewers')
        return 1
    bad = 0
    for f, r in rows:
        ok = stop_one(f, r)
        print(f'pid={r["pid"]} port={r["port"]} owner={r["owner"]} {"stopped" if ok else "STILL RUNNING"}')
        bad += not ok
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('list', help='print the registered viewers and drop dead entries')
    p.add_argument('--owner')
    p.set_defaults(fn=cmd_list)
    p = sub.add_parser('stop', help='stop registered viewers that match a selector')
    p.add_argument('--owner')
    p.add_argument('--port', type=int)
    p.add_argument('--pid', type=int)
    p.set_defaults(fn=cmd_stop)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == '__main__':
    sys.exit(main())
