# SPDX-License-Identifier: GPL-3.0-or-later
"""Focused RAW-folder discovery and preparation checks, using only new scratch files.

Run with the repository Python: tools/check_folder_view.py --work <scratch>.
"""

import argparse
import inspect
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import af_viewer as av
from field import filetypes


def store(roots):
    """A Store without detector, cache seeding or worker processes, for filesystem and job orchestration checks."""
    s = av.Store.__new__(av.Store)
    s.roots = [str(p) for p in roots]
    s.lock = threading.RLock()
    s.closing = False
    s.tree_index = None
    s.preparation = {'state': 'idle'}
    s.prepare_cancel = threading.Event()
    return s


def wait_job(s):
    """Wait for a bounded scratch job and return its final status."""
    end = time.monotonic() + 10
    while time.monotonic() < end:
        j = s.prepare_state()
        if j['state'] not in ('scanning', 'running'):
            return j
        time.sleep(0.01)
    raise AssertionError('preparation timed out')


def check(work):
    assert 'background' in inspect.signature(av.Store.folder).parameters
    root = work / 'root'
    for sub in ('empty/deep', 'jpeg-only', 'shoot', 'nested/raws', 'future', '.hidden'):
        (root / sub).mkdir(parents=True)
    for name in ('one.CR3', 'two.OrF', 'one.JPG'):
        (root / 'shoot' / name).write_bytes(b'test')
    (root / 'jpeg-only' / 'image.jpg').write_bytes(b'jpeg')
    (root / 'nested/raws' / 'image.NEF').write_bytes(b'raw')
    (root / 'future' / 'image.ARW').write_bytes(b'raw')
    (root / '.hidden' / 'image.DNG').write_bytes(b'raw')
    os.symlink(root / 'nested', root / 'directory-link', target_is_directory=True)
    os.symlink(root / 'shoot/one.CR3', root / 'shoot/linked.cr3')
    s = store([root])
    ix = s.scan_tree()
    ix['thread'].join(10)
    rows = s.tree()
    by = {Path(r['path']).relative_to(root).as_posix(): r for r in rows}
    assert set(by) == {'.', 'shoot', 'nested', 'nested/raws', 'future'}, by
    assert by['shoot']['n'] == 3 and by['shoot']['raw'] == 3, by
    assert by['nested/raws']['n'] == 0 and by['nested/raws']['raw'] == 1, by
    assert by['.']['raw_sub'] == 5 and by['.']['sub'] == 3, by
    assert not any(n in filetypes.SUPPORTED_RAW for n in ('.nef', '.arw', '.dng'))
    assert all(n in filetypes.RAW for n in ('.cr3', '.orf', '.nef', '.arw', '.dng'))
    assert av.frame_files(str(root / 'shoot'), ['one.CR3', 'one.JPG', 'two.OrF']) == ['one.CR3', 'two.OrF']
    assert s.first_frames(str(root / 'jpeg-only')) is None
    assert s.first_frames(str(root)) == str(root / 'shoot')
    print('PASS RAW discovery, empty/JPEG-only pruning, ancestors, symlinks, case, supported/unsupported separation')

    (root / 'future' / 'another.dng').write_bytes(b'raw')
    assert s.scan_tree() is ix
    ix2 = s.scan_tree(refresh=True)
    ix2['thread'].join(10)
    assert sum(r['raw'] for r in ix2['rows'].values()) == 6
    print('PASS explicit rescan finds newly added RAWs')

    errors = store([work / 'missing'])
    errors.scan_tree()['thread'].join(10)
    assert errors.tree_index['errors'] and not errors.tree()
    print('PASS unreadable/missing scan reports errors instead of claiming an empty success')

    s.open_dir = 'selected folder'
    s.folders = {}
    s.meas_dir = s.open_dir
    s.meas = Mock(st='running')
    s._run = lambda d, st: None
    background = s.folder(str(root / 'shoot'), background=True)
    background['thread'].join(5)
    assert s.open_dir == 'selected folder'
    s.meas.stop.assert_not_called()
    print('PASS background folder analysis preserves the active folder and measurement')

    calls = []

    def folder(d, background=False):
        assert background
        calls.append(d)
        return {'state': 'done', 'paths': [str(root / 'shoot/one.CR3')], 'err': None}

    s.folder = folder
    images = []
    with patch.object(
        av, 'prepared_image', side_effect=lambda p, kind, save=False, cancel=None: images.append((p, kind, save))
    ):
        s.prepare_roots()
        j = wait_job(s)
    assert j['state'] == 'done' and j['folders'] == 1 and j['done'] == 1 and j['skipped'] == 3, j
    assert calls == [str(root / 'shoot')] and [x[1] for x in images] == ['thumb', 'prvw']
    assert all(x[2] for x in images)
    print('PASS preparation uses normal background folder analysis, saves both images and reports unsupported RAWs')

    with patch.object(av, 'prepared_image', side_effect=ValueError('bad preview')):
        s.prepare_roots()
        j = wait_job(s)
    assert j['state'] == 'error' and 'bad preview' in j['errors'][0], j
    print('PASS preparation errors are retained and fail the job')

    entered, release = threading.Event(), threading.Event()

    def slow_folder(d, background=False):
        entered.set()
        assert release.wait(5)
        return {'state': 'done', 'paths': [], 'err': None}

    s.folder = slow_folder
    s.prepare_roots()
    assert entered.wait(5)
    assert s.prepare_roots()['state'] == 'running'
    s.prepare_roots(cancel=True)
    release.set()
    assert wait_job(s)['state'] == 'cancelled'
    print('PASS repeated starts are idempotent and cancellation stops queued preparation')

    original = av.CACHE_DIR
    try:
        av.CACHE_DIR = str(work / 'state')
        source = root / 'shoot/one.CR3'
        with patch.object(av, 'thumb_bytes', return_value=b'first') as decode:
            assert av.prepared_image(str(source), 'thumb', save=True) == b'first'
            assert av.prepared_image(str(source), 'thumb') == b'first'
            assert decode.call_count == 1
        source.write_bytes(b'changed-size')
        with patch.object(av, 'thumb_bytes', return_value=b'changed') as decode:
            assert av.prepared_image(str(source), 'thumb') == b'changed'
            assert decode.call_count == 1
        assert len(list((work / 'state/previews').glob('*.jpg'))) == 1
        assert not list(root.rglob('*.tmp'))
        print('PASS persistent preview reuse, signature invalidation, no ordinary-browse disk writes')

        entered.clear()
        release.clear()

        def decoding(_path):
            entered.set()
            assert release.wait(5)
            return b'in flight'

        with patch.object(av, 'preview_bytes', side_effect=decoding):
            thread = threading.Thread(target=av.prepared_image, args=(str(source), 'prvw'), kwargs={'save': True})
            thread.start()
            assert entered.wait(5)
            with patch.object(av, 'STORE', s):
                assert av.caches_reset('previews') == 'previews dropped'
            release.set()
            thread.join(5)
        assert not thread.is_alive() and not list((work / 'state/previews').glob('*.jpg'))
        print('PASS a cache reset invalidates disk writes already being decoded')
    finally:
        av.CACHE_DIR = original


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work', required=True)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix='folder-check-', dir=args.work) as scratch:
        check(Path(scratch))
    print('OK')


if __name__ == '__main__':
    main()
