# SPDX-License-Identifier: GPL-3.0-or-later
"""Focused AF ring binding, gating, cache and file-change tests."""

import ctypes as C
import json
import os
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import af_viewer as viewer  # noqa: E402
from field import afring  # noqa: E402


def history():
    return dict(
        af_width=6000,
        af_height=4000,
        source='ctmd',
        layout='168',
        crop=dict(
            margins=[0, 0, 0, 0], aspect_code=0, cropped_width=6000, cropped_height=4000, cropped_left=0, cropped_top=0
        ),
        records=[
            dict(age_ms=0, area=None, raw=dict(x=-288, y=576), target=None, target_code=16, focus_mm=None),
            dict(
                age_ms=16.5,
                area=dict(cx=2000, cy=1000, w=300, h=400),
                raw=None,
                target='Head',
                target_code=2,
                focus_mm=1380,
            ),
        ],
    )


class Export:
    def __init__(self, value=None, first=-3, second=0, truncated=False, terminate=True):
        self.payload = json.dumps(history() if value is None else value).encode()
        self.first, self.second, self.truncated, self.terminate = first, second, truncated, terminate
        self.calls = 0

    def __call__(self, path, buf, cap, length):
        self.calls += 1
        size = C.cast(length, C.POINTER(C.c_int32))
        size[0] = len(self.payload)
        if not cap:
            return self.first
        if self.second:
            return self.second
        if self.truncated:
            size[0] -= 1
        C.memmove(buf, self.payload, len(self.payload))
        if self.terminate:
            C.memset(C.addressof(buf) + len(self.payload), 0, 1)
        return 0


class Binding(unittest.TestCase):
    def read(self, export):
        with patch.object(afring.rawcrop, '_crxfast', return_value=SimpleNamespace(crxfast_af_history_path=export)):
            return afring.read('sample.CR3')

    def test_ctypes_and_independent_fields(self):
        e = Export()
        self.assertEqual(self.read(e), history())
        self.assertEqual(e.restype, C.c_int32)
        self.assertEqual(len(e.argtypes), 4)

    def test_missing_and_statuses(self):
        for lib, expected in ((None, 'library_unavailable'), (SimpleNamespace(), 'library_unavailable')):
            with patch.object(afring.rawcrop, '_crxfast', return_value=lib), self.assertRaises(afring.RingError) as cm:
                afring.read('sample.CR3')
            self.assertEqual(cm.exception.kind, expected)
        for status, expected in ((1, 'no_history'), (3, 'invalid'), (-4, 'error'), (-5, 'error'), (0, 'error')):
            with self.subTest(status=status), self.assertRaises(afring.RingError) as cm:
                self.read(Export(first=status))
            self.assertEqual(cm.exception.kind, expected)
        with self.assertRaises(afring.RingError):
            self.read(Export(second=-3))
        with self.assertRaises(afring.RingError):
            self.read(Export(truncated=True))
        with self.assertRaises(afring.RingError):
            self.read(Export(terminate=False))

    def test_geometry_unavailable_on_either_call(self):
        for export in (Export(first=4), Export(second=4)):
            with self.subTest(first=export.first, second=export.second), self.assertRaises(afring.RingError) as cm:
                self.read(export)
            self.assertEqual(cm.exception.kind, 'geometry_unavailable')
            self.assertEqual(str(cm.exception), 'AF image dimensions unavailable or conflicting; cannot draw ring.')

    def test_invalid_json_and_schema(self):
        variants = []
        d = history()
        d['af_width'] = 0
        variants.append(d)
        d = history()
        d['records'][0]['age_ms'] = -1
        variants.append(d)
        d = history()
        d['records'][0]['age_ms'] = 10**400
        variants.append(d)
        d = history()
        d['records'][1]['age_ms'] = -1
        variants.append(d)
        d = history()
        d['records'][0]['extra'] = 'must not escape'
        variants.append(d)
        d = history()
        d['records'][0]['target'] = 'unsupported text'
        variants.append(d)
        d = history()
        d['records'][1]['area']['w'] = 0
        variants.append(d)
        d = history()
        del d['layout']
        variants.append(d)
        d = history()
        del d['crop']
        variants.append(d)
        d = history()
        del d['crop']['cropped_left']
        variants.append(d)
        d = history()
        d['crop']['margins'] = [0, 0, 0]
        variants.append(d)
        d = history()
        d['crop']['cropped_left'] = -1
        variants.append(d)
        d = history()
        d['crop']['aspect_code'] = True
        variants.append(d)
        d = history()
        d['layout'] = '64'
        variants.append(d)
        for d in variants:
            with self.subTest(data=d), self.assertRaises(afring.RingError) as cm:
                self.read(Export(d))
            self.assertEqual(cm.exception.kind, 'invalid')
        bad = Export()
        bad.payload = b'{"records":'
        with self.assertRaises(afring.RingError):
            self.read(bad)
        huge = Export()
        huge.payload = b'x' * afring.MAX_JSON
        with self.assertRaises(afring.RingError):
            self.read(huge)

    def test_crop_nulls_and_layouts(self):
        for crop in (
            dict(
                margins=None,
                aspect_code=None,
                cropped_width=None,
                cropped_height=None,
                cropped_left=None,
                cropped_top=None,
            ),
            dict(margins=[0, 0, 0, 0], aspect_code=0, cropped_width=0, cropped_height=0, cropped_left=0, cropped_top=0),
            dict(
                margins=[1, 0, 0, 0],
                aspect_code=2,
                cropped_width=4000,
                cropped_height=3000,
                cropped_left=1,
                cropped_top=2,
            ),
        ):
            for layout in ('168', '128r3', '128r56', '64'):
                data = history()
                data.update(crop=crop, layout=layout)
                if layout in ('128r56', '64'):
                    for record in data['records']:
                        record.update(target=None, target_code=None)
                if layout != '168':
                    for record in data['records']:
                        record['focus_mm'] = None
                if layout == '128r56':
                    for record in data['records']:
                        record['raw'] = None
                        if record['area'] is None:
                            record['area'] = dict(cx=1000, cy=500, w=100, h=100)
                if layout == '64':
                    for record in data['records']:
                        record['area'] = None
                        if record['raw'] is None:
                            record['raw'] = dict(x=0, y=0)
                with self.subTest(layout=layout, crop=crop):
                    self.assertEqual(self.read(Export(data)), data)

    def r7_history(self, geometry=True):
        d = history()
        d['layout'] = 'r7'
        d['records'] = [
            dict(
                age_ms=0,
                area=dict(cx=3175, cy=2352, w=783, h=1045),
                raw=dict(x=-305, y=32),
                target=None,
                target_code=None,
                focus_mm='inf',
            ),
            dict(age_ms=16.683, area=None, raw=dict(x=-300, y=30), target=None, target_code=None, focus_mm=2510),
        ]
        if not geometry:
            for record in d['records']:
                record.update(area=None, raw=None)
        return d

    def test_r7_area_and_raw(self):
        d = self.r7_history()
        self.assertEqual(self.read(Export(d)), d)
        for field, value in (('target', 'Eye'), ('target_code', 0)):
            d = self.r7_history()
            d['records'][1][field] = value
            with self.subTest(field=field), self.assertRaises(afring.RingError) as cm:
                self.read(Export(d))
            self.assertEqual(cm.exception.kind, 'invalid')

    def test_112_area_only(self):
        d = history()
        d['layout'] = '112'
        d['records'] = [
            dict(
                age_ms=0,
                area=dict(cx=4977, cy=3016, w=1678, h=1679),
                raw=None,
                target=None,
                target_code=None,
                focus_mm=None,
            ),
            dict(
                age_ms=33.367,
                area=dict(cx=4977, cy=3016, w=1678, h=1679),
                raw=None,
                target=None,
                target_code=None,
                focus_mm=None,
            ),
        ]
        self.assertEqual(self.read(Export(d)), d)
        for field, value in (
            ('raw', dict(x=881, y=284)),
            ('target', 'Head'),
            ('target_code', 2),
            ('focus_mm', 870),
            ('area', None),
        ):
            bad = json.loads(json.dumps(d))
            bad['records'][1][field] = value
            if field == 'target':
                bad['records'][1]['target_code'] = 2
            with self.subTest(field=field), self.assertRaises(afring.RingError) as cm:
                self.read(Export(bad))
            self.assertEqual(cm.exception.kind, 'invalid')

    def test_focus_distance(self):
        d = history()
        for record in d['records']:
            del record['focus_mm']
        expected = history()
        expected['records'][1]['focus_mm'] = None
        self.assertEqual(self.read(Export(d)), expected)  # an older crxfast build without the key
        for value in ('inf', 1, 65535, None):
            d = history()
            d['records'][0]['focus_mm'] = value
            with self.subTest(value=value):
                self.assertEqual(self.read(Export(d))['records'][0]['focus_mm'], value)
        for value in (0, -1, 65536, 1.5, 'INF', True, '1380'):
            d = history()
            d['records'][0]['focus_mm'] = value
            with self.subTest(value=value), self.assertRaises(afring.RingError) as cm:
                self.read(Export(d))
            self.assertEqual(cm.exception.kind, 'invalid')
        d = history()
        d['layout'] = '128r3'
        with self.assertRaises(afring.RingError) as cm:
            self.read(Export(d))
        self.assertEqual(cm.exception.kind, 'invalid')

    def test_manual_focus_draws_nothing(self):
        def meta(mode, status=0):
            def fn(path, flags, buf, cap, length):
                payload = json.dumps({} if mode is None else dict(FocusMode=mode)).encode()
                C.memmove(buf, payload + b'\0', len(payload) + 1)
                return status

            return fn

        for mode, status, drawn in (
            ('Manual Focus (3)', 0, False),
            ('Manual Focus (6)', 0, False),
            ('AI Servo AF', 0, True),
            ('One-shot AF', 0, True),
            (None, 0, True),
            ('Manual Focus (3)', 2, True),  # metadata unreadable: the ring is read as before
        ):
            export = Export()
            lib = SimpleNamespace(crxfast_af_history_path=export, crxfast_read_meta_path=meta(mode, status))
            with self.subTest(mode=mode, status=status), patch.object(afring.rawcrop, '_crxfast', return_value=lib):
                if drawn:
                    self.assertEqual(afring.read('sample.CR3'), history())
                else:
                    with self.assertRaises(afring.RingError) as cm:
                        afring.read('sample.CR3')
                    self.assertEqual(cm.exception.kind, 'no_history')
                    self.assertEqual(str(cm.exception), 'Manual focus: no AF position to draw.')
                    self.assertEqual(export.calls, 0)

    def test_r7_timing_only_from_older_crxfast(self):
        d = self.r7_history(geometry=False)
        self.assertEqual(afring._validate(d), d)
        with self.assertRaises(afring.RingError) as cm:
            self.read(Export(d))
        self.assertEqual(cm.exception.kind, 'no_history')
        d = self.r7_history()
        d['records'][1]['raw'] = None
        with self.assertRaises(afring.RingError) as cm:
            self.read(Export(d))
        self.assertEqual(cm.exception.kind, 'invalid')

    def test_inconsistent_record_geometry_and_targets(self):
        examples = []
        d = history()
        d['records'][0].update(area=None, raw=None)
        examples.append(d)
        d = history()
        d['layout'] = '128r56'
        d['records'] = [
            dict(
                age_ms=0,
                area=dict(cx=1, cy=2, w=3, h=4),
                raw=dict(x=1, y=2),
                target=None,
                target_code=None,
                focus_mm=None,
            )
        ]
        examples.append(d)
        for target, code in (('Eye', None), ('Eye', 0), ('Eye', 16), ('Head', 5), (None, 5)):
            d = history()
            d['records'][0].update(target=target, target_code=code)
            examples.append(d)
        for d in examples:
            with self.subTest(data=d):
                with self.assertRaises(afring.RingError) as cm:
                    self.read(Export(d))
                self.assertEqual(cm.exception.kind, 'invalid')

    def test_valid_independent_geometry_and_targets(self):
        for target, code in (
            (None, None),
            (None, 0),
            (None, 16),
            ('None', 1),
            ('Head', 2),
            ('Body', 3),
            ('Face', 4),
            ('Eye', 5),
        ):
            d = history()
            d['records'][0].update(target=target, target_code=code)
            with self.subTest(target=target, code=code):
                result = self.read(Export(d))
                self.assertIsNone(result['records'][0]['area'])
                self.assertIsNotNone(result['records'][0]['raw'])
                self.assertIsNotNone(result['records'][1]['area'])
                self.assertIsNone(result['records'][1]['raw'])


class Endpoint(unittest.TestCase):
    def setUp(self):
        self.root = os.path.abspath('sample-root')
        self.file = os.path.join(self.root, 'frame.CR3')
        self.store = viewer.Store.__new__(viewer.Store)
        self.store.roots = [self.root]
        self.store.cache = {}
        self.handler = viewer.H.__new__(viewer.H)
        self.handler.json = lambda obj, code=200: (code, obj)

        def send(code, body, *args):
            self.sent = (code, body)
            return self.sent

        self.handler.send = send
        self.cache = viewer.LRUOnce(2)

    def request(self, path):
        self.handler.path = '/api/afring?' + urlencode(dict(p=path))
        self.sent = None
        return self.handler._do_GET() or self.sent

    def test_root_and_pipe_gate(self):
        with (
            patch.object(viewer, 'STORE', self.store),
            patch.object(viewer.mounts, 'camera_mount', return_value=False),
            patch.object(viewer.os.path, 'isfile', return_value=True),
            patch.object(afring, 'read') as read,
        ):
            self.assertEqual(self.request(os.path.abspath('outside.CR3'))[0], 403)
            read.assert_not_called()
        with (
            patch.object(viewer, 'STORE', self.store),
            patch.object(viewer.os.path, 'isfile', return_value=False),
            patch.object(viewer.os.path, 'islink', return_value=False),
            patch.object(viewer.os.path, 'lexists', return_value=True),
            patch.object(afring, 'read') as read,
        ):
            self.assertEqual(self.request(self.file)[0], 422)
            read.assert_not_called()

    def test_signature_cache_and_change_during_read(self):
        with (
            patch.object(viewer, 'STORE', self.store),
            patch.object(viewer, 'AFRINGS', self.cache),
            patch.object(viewer.mounts, 'camera_mount', return_value=False),
            patch.object(viewer.os.path, 'isfile', return_value=True),
            patch.object(viewer, 'afring_sig', return_value=('first',)) as sig,
            patch.object(afring, 'read', return_value=history()) as read,
        ):
            self.assertEqual(self.request(self.file)[1]['history'], history())
            self.assertEqual(self.request(self.file)[0], 200)
            self.assertEqual(read.call_count, 1)
            sig.return_value = ('second',)
            self.assertEqual(self.request(self.file)[0], 200)
            self.assertEqual(read.call_count, 2)
            self.cache.clear()
            sig.side_effect = [('third',), ('changed',)]
            self.assertEqual(self.request(self.file)[0], 409)
            self.assertEqual(len(self.cache.d), 0)

    def test_geometry_unavailable_is_not_cached(self):
        for failure in ('probe', 'read'):
            self.cache = viewer.LRUOnce(2)
            export = Export(first=4) if failure == 'probe' else Export(second=4)
            with (
                self.subTest(failure=failure),
                patch.object(viewer, 'STORE', self.store),
                patch.object(viewer, 'AFRINGS', self.cache),
                patch.object(viewer.mounts, 'camera_mount', return_value=False),
                patch.object(viewer.os.path, 'isfile', return_value=True),
                patch.object(viewer, 'afring_sig', return_value=('unchanged',)),
                patch.object(afring.rawcrop, '_crxfast', return_value=SimpleNamespace(crxfast_af_history_path=export)),
            ):
                code, result = self.request(self.file)
                self.assertEqual(code, 200)
                self.assertEqual(result['kind'], 'geometry_unavailable')
                self.assertEqual(result['error'], 'AF image dimensions unavailable or conflicting; cannot draw ring.')
                self.assertNotIn('history', result)
                self.assertEqual(len(self.cache.d), 0)
                failed_calls = export.calls
                export.first, export.second = -3, 0
                self.assertEqual(self.request(self.file)[1]['history'], history())
                self.assertEqual(self.request(self.file)[1]['history'], history())
                self.assertEqual(export.calls, failed_calls + 2)

    def test_concurrent_reads_share_one_result(self):
        entered, release = threading.Event(), threading.Event()
        calls = []

        def load():
            calls.append(1)
            entered.set()
            if not release.wait(5):
                raise TimeoutError('cache test')
            return history()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.cache.get, 'frame', load)
            self.assertTrue(entered.wait(5))
            second = pool.submit(self.cache.get, 'frame', load)
            release.set()
            self.assertEqual(first.result(timeout=5), second.result(timeout=5))
        self.assertEqual(len(calls), 1)


if __name__ == '__main__':
    unittest.main()
