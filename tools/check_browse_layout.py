# SPDX-License-Identifier: GPL-3.0-or-later
"""Check of the browse page: the Sections grid, the Stacks cards, the explorer's recent list (never imported at runtime).

    python tools/check_browse_layout.py --work <folder inside the workspace> [--port 8103] [--chrome-port 9391]

Makes two folders of synthetic JPEGs in a work folder it creates and removes (mixed bursts of 1, 1, 2, 3, 3, 8 and 12 frames, one
portrait frame among them; and 560 small frames for the windowed grid, GV_MIN = 500), starts a scratch viewer (--host 127.0.0.1,
--owner agent, a scratch --state-dir with a seeded recent list and --ratings) and headless Chrome with a profile of its own, and runs
tools/check_browse_layout.mjs (Node 22 or later) against them: one column geometry at five window widths and five thumbnail sizes
(small bursts on the columns of the long ones, no horizontal overflow, headers of at least 12 px, portrait in the same slot, the
sticky header inside its own section, a large burst kept as a section by a filter), the windowed grid (alignment, keyboard,
resize, selection kept over Stacks and back), the Stacks cards (pressed state, one tab stop, an Open button of at least 24 px, the
cover line, scrubbing with [ and ], Enter / double-click / Open, blind), and the explorer (roles, keyboard, the recent list: remove,
undo, nothing opened, announced). Screenshots go to <work>/shots, kept when --keep is given. Both processes are stopped by PID.
Exit code 0 when every check passed, else 1. It does not claim full WCAG conformance: it checks the named semantics only."""

import argparse
import datetime
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESERVED = (8052, 8053, 8054, 8060, 8061)


def jpeg(path, t, size, tint, orient=1):
    """one synthetic JPEG with the capture time (and the orientation: 6 = a portrait frame) in its EXIF"""
    im = Image.new('RGB', size, (40 + tint % 180, 90, 150))
    ex = Image.Exif()
    ifd = ex.get_ifd(0x8769)
    ifd[0x9003] = t.strftime('%Y:%m:%d %H:%M:%S')
    ifd[0x9291] = '%03d' % (t.microsecond // 1000)
    ex[0x010F] = 'Canon'
    ex[0x0110] = 'Synthetic'
    ex[0x0112] = orient
    im.save(path, exif=ex)


def make(folder, sizes, dims=(600, 400), portrait_at=None):
    """bursts of the given sizes, 50 ms between the frames of a burst, 20 s between bursts; -> frame count"""
    os.makedirs(folder)
    t0 = datetime.datetime(2026, 10, 1, 12, 0, 0)
    n = 0
    for bi, sz in enumerate(sizes):
        for j in range(sz):
            t = t0 + datetime.timedelta(seconds=bi * 20, milliseconds=j * 50)
            jpeg(os.path.join(folder, f'IMG_{n:04d}.JPG'), t, dims, n * 5, 6 if portrait_at == (bi, j) else 1)
            n += 1
    return n


def get(url, timeout=60):
    """JSON of a GET"""
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def stop(pr):
    """stop a process by its PID: SIGINT, then SIGTERM, then SIGKILL, each wait bounded"""
    for sg in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
        if pr.poll() is not None:
            return
        pr.send_signal(sg)
        try:
            pr.wait(15)
        except subprocess.TimeoutExpired:
            pass


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument(
        '--work', required=True, help='scratch folder inside the workspace (a sub-folder is made and removed)'
    )
    ap.add_argument('--port', type=int, default=8103)
    ap.add_argument('--chrome-port', type=int, default=9391)
    ap.add_argument('--chrome', default='google-chrome')
    ap.add_argument('--keep', action='store_true', help='keep the screenshots (<work>/browse-a11y-shots)')
    a = ap.parse_args()
    if a.port in RESERVED:
        sys.exit('refused: reserved port')
    work = os.path.join(os.path.abspath(a.work), f'layout_{os.getpid()}')
    os.makedirs(work)
    shots = os.path.join(os.path.abspath(a.work), 'browse-a11y-shots')
    os.makedirs(shots, exist_ok=True)
    mixed, big = os.path.join(work, 'mixed'), os.path.join(work, 'big')
    make(mixed, [1, 2, 3, 8, 12, 1, 3], portrait_at=(3, 2))
    make(big, ([1, 2, 3, 12, 40, 3, 1, 25] * 8)[:20] + [20] * 20 + [1] * 5, dims=(240, 160))
    nbig = len(os.listdir(big))
    recent = [
        os.path.join(work, 'other', 'Shoot'),
        mixed,
        os.path.join(work, 'unmounted', 'Drive'),
        os.path.join(work, 'more', 'Shoot'),
    ]
    for d in (recent[0], recent[3]):
        os.makedirs(d)
    state = os.path.join(work, 'state')
    os.makedirs(state)
    with open(os.path.join(state, 'config.json'), 'w') as f:
        json.dump({'roots_recent': recent}, f)
    log = open(os.path.join(work, 'viewer.log'), 'w')
    vp = cp = None
    rc = 1
    try:
        vp = subprocess.Popen(
            [
                sys.executable,
                os.path.join(ROOT, 'af_viewer.py'),
                mixed,
                big,
                '--host',
                '127.0.0.1',
                '--port',
                str(a.port),
                '--owner',
                'agent',
                '--state-dir',
                state,
                '--ratings',
                os.path.join(work, 'ratings.csv'),
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            cwd=ROOT,
        )
        base = f'http://127.0.0.1:{a.port}'
        t0 = time.time()
        while True:
            try:
                get(base + '/api/engines', 5)
                break
            except Exception:
                if vp.poll() is not None or time.time() - t0 > 90:
                    sys.exit('FAIL: the viewer did not start')
                time.sleep(0.5)
        cp = subprocess.Popen(
            [
                a.chrome,
                '--headless=new',
                '--no-first-run',
                '--no-default-browser-check',
                '--disable-gpu',
                f'--user-data-dir={os.path.join(work, "chrome")}',
                f'--remote-debugging-port={a.chrome_port}',
                '--window-size=1400,800',
                'about:blank',
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        t0 = time.time()
        while True:
            try:
                get(f'http://127.0.0.1:{a.chrome_port}/json', 3)
                break
            except Exception:
                if cp.poll() is not None or time.time() - t0 > 30:
                    sys.exit('FAIL: Chrome did not start')
                time.sleep(0.3)
        print(f'folders: mixed {len(os.listdir(mixed))} frames, big {nbig} frames')
        r = subprocess.run(
            [
                'node',
                os.path.join(ROOT, 'tools', 'check_browse_layout.mjs'),
                base,
                mixed,
                big,
                shots,
                str(a.chrome_port),
            ],
            timeout=900,
        )
        rc = r.returncode
        if 'Traceback' in open(os.path.join(work, 'viewer.log')).read():
            print('FAIL: Traceback in the viewer log')
            rc = 1
    finally:
        for p in (cp, vp):
            if p is not None:
                stop(p)
        log.close()
        shutil.rmtree(work, ignore_errors=True)
        if not a.keep:
            shutil.rmtree(shots, ignore_errors=True)
    print(f'screenshots: {shots}' if a.keep else '')
    sys.exit(rc)


if __name__ == '__main__':
    main()
