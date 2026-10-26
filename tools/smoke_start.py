# SPDX-License-Identifier: GPL-3.0-or-later
"""Smoke start of the viewer from the current tree (never imported at runtime).

    python tools/smoke_start.py --port 8101 <folder> [<folder> ...] [--timeout 600] [--keep-log]

Starts af_viewer.py from this tree on 127.0.0.1:<port> with a throwaway --state-dir and --ratings in a temp folder it creates and
removes (the environment is inherited), opens each folder (GET /api/folder?d=...), waits up to --timeout seconds for it to reach
state done (GET /api/status?d=...) and prints PASS or FAIL per folder: state, done/total, err and the count of Tracebacks in the
viewer log. A viewer that exits at start (a bad MAGPIE_* value, an import error) is a FAIL with the log tail. The viewer is stopped
by its PID (SIGINT, then SIGTERM, each wait with a timeout). Refuses the user's ports 8052-8054 and the pair viewers' 8060-8061.
--keep-log copies the viewer log to ./smoke_start.log. Exit code 0 when every folder passed, else 1."""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESERVED = (8052, 8053, 8054, 8060, 8061)  # the user's live viewer and the pair viewers: never touched
READY_WAIT = 90  # s for the viewer to answer after the start
STOP_WAIT = 20  # s after SIGINT, then SIGTERM and the same again


def get(url, timeout=60):
    """JSON of a GET"""
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def stop(pr):
    """stop the viewer by its PID: SIGINT, then SIGTERM, each with a timeout"""
    for sg in (signal.SIGINT, signal.SIGTERM):
        if pr.poll() is not None:
            return
        pr.send_signal(sg)
        try:
            pr.wait(STOP_WAIT)
        except subprocess.TimeoutExpired:
            pass


def log_text(path):
    """the viewer log as text ('' when missing)"""
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            return fh.read()
    except OSError:
        return ''


def check_folder(base, pr, logp, d, timeout):
    """open folder d and wait for it; -> (passed, one report line)"""
    q = urllib.parse.quote(os.path.abspath(d))
    st = {}
    why = ''
    try:
        get(f'{base}/api/folder?d={q}')
        t1 = time.time()
        while True:
            st = get(f'{base}/api/status?d={q}')
            if st['state'] in ('done', 'error', 'cancelled'):
                break
            if pr.poll() is not None:
                why = f'viewer exited with code {pr.poll()}'
                break
            if time.time() - t1 > timeout:
                why = f'not done in {timeout:g} s'
                break
            time.sleep(0.5)
    except Exception as e:
        why = f'request failed: {e}'
    tb = log_text(logp).count('Traceback')
    good = not why and st.get('state') == 'done' and not st.get('err') and tb == 0
    line = (
        f'{"PASS" if good else "FAIL"} {d}: state={st.get("state")} done={st.get("done")}/{st.get("total")} '
        f'err={st.get("err")} tracebacks={tb}' + (f' ({why})' if why else '')
    )
    return good, line


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('folders', nargs='+', help='folders of frames to open (read only)')
    ap.add_argument('--port', type=int, required=True, help='viewer port (8101-8119 for agents)')
    ap.add_argument('--timeout', type=float, default=600, help='s to wait for each folder to reach done (default 600)')
    ap.add_argument('--keep-log', action='store_true', help='copy the viewer log to ./smoke_start.log')
    a = ap.parse_args()
    if a.port in RESERVED:
        sys.exit(f'refused: port {a.port} is reserved (8052-8054 user viewer, 8060-8061 pair viewers)')
    for d in a.folders:
        if not os.path.isdir(d):
            sys.exit(f'not a folder: {d}')
    tmp = tempfile.mkdtemp(prefix='smoke_start_')
    logp = os.path.join(tmp, 'viewer.log')
    ok = True
    pr = None
    try:
        cmd = [
            sys.executable,
            os.path.join(ROOT, 'af_viewer.py'),
            *[os.path.abspath(d) for d in a.folders],  # the browsed roots: a folder must be under one to open
            '--host',
            '127.0.0.1',
            '--port',
            str(a.port),
            '--owner',
            'agent',
            '--state-dir',
            os.path.join(tmp, 'state'),
            '--ratings',
            os.path.join(tmp, 'ratings.csv'),
        ]
        with open(logp, 'w') as lg:
            pr = subprocess.Popen(cmd, stdout=lg, stderr=subprocess.STDOUT, cwd=ROOT)
        base = f'http://127.0.0.1:{a.port}'
        t0 = time.time()
        up = False
        while not up:
            try:
                get(f'{base}/api/engines', 5)
                up = True
            except Exception:
                if pr.poll() is not None or time.time() - t0 > READY_WAIT:
                    break
                time.sleep(0.5)
        if not up:
            rc = pr.poll()
            why = f'exited at start with code {rc}' if rc is not None else f'no answer in {READY_WAIT} s'
            tail = '\n'.join(log_text(logp).rstrip().split('\n')[-12:])
            print(f'FAIL start: {why}\n{tail}')
            ok = False
        else:
            for d in a.folders:
                good, line = check_folder(base, pr, logp, d, a.timeout)
                ok = ok and good
                print(line)
    finally:
        if pr is not None:
            stop(pr)
        if a.keep_log and os.path.exists(logp):
            shutil.copy(logp, os.path.join(os.getcwd(), 'smoke_start.log'))
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
