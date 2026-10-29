# SPDX-License-Identifier: GPL-3.0-or-later
"""Focused sensor-readout checks: python tools/check_readout.py."""

import json
import sys
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from field import rawcrop, readout  # noqa: E402


def tags(**changes):
    result = dict(
        Model='Canon EOS R8',
        ShutterMode='Electronic',
        ContinuousDrive='Continuous, High+',
    )
    result.update(changes)
    return result


def marker(q):
    return dict(q=q, fires=q > rawcrop.EDGE_Q, backend='test')


class SensorDepth(unittest.TestCase):
    def test_r8_families_modes_and_drive(self):
        for model in readout.EDGE_MODELS:
            for drive in readout.DRIVES:
                for shutter, q, bits in (
                    ('Electronic', 0.9, 12),
                    ('Electronic First Curtain', 0.0, 14),
                    ('Mechanical', 0.0, 14),
                ):
                    with self.subTest(model=model, drive=drive, shutter=shutter):
                        data = tags()
                        data.update(Model=model, ShutterMode=shutter, ContinuousDrive=drive)
                        result = readout.resolve(data, marker(q))
                        self.assertEqual((result.bits, result.status), (bits, 'derived'))
                        self.assertNotIn('measured', result.status)

    def test_conflicts_abstain(self):
        for shutter, q in (('Electronic First Curtain', 1.0), ('Mechanical', 0.9), ('Electronic', 0.0)):
            data = tags()
            data['ShutterMode'] = shutter
            result = readout.resolve(data, marker(q))
            self.assertEqual((result.bits, result.status), (None, 'conflict'))

    def test_no_marker_is_not_a_14_bit_measurement(self):
        self.assertIsNone(readout.resolve(tags()).bits)
        self.assertEqual(readout.resolve(tags(), marker(0.5)).status, 'conflict')
        self.assertEqual(readout.resolve(tags(), marker(0.50001)).bits, 12)

    def test_unknown_inputs_abstain(self):
        for key, value in (
            ('Model', 'Canon EOS future'),
            ('Model', 'Canon EOS R5'),
            ('Model', None),
            ('ShutterMode', None),
            ('ShutterMode', 'Unknown (3)'),
            ('ContinuousDrive', 'Unknown (16)'),
        ):
            data = tags()
            data[key] = value
            with self.subTest(key=key, value=value):
                result = readout.resolve(data, marker(0.9))
                self.assertEqual((result.bits, result.status), (None, 'unknown'))

    def test_stacked_owner_rule_not_marker_absence(self):
        for model in readout.STACKED:
            data = tags()
            data['Model'] = model
            result = readout.resolve(data)
            self.assertEqual((result.bits, result.status), (14, 'derived'))
            self.assertIsNone(result.edge_q)

    def test_burst_provenance_not_image_number(self):
        data = tags()
        data.update(ShutterMode='Mechanical', ContinuousDrive='Unknown (16)', RawBurstImageNum=0)
        self.assertIsNone(readout.resolve(data, marker(0.9)).bits)
        for count in (1, 200):
            data['RawBurstImageCount'] = count
            result = readout.resolve(data, marker(0.9))
            self.assertEqual((result.bits, result.shutter, result.raw_burst), (12, 'Electronic', True))
        for count in (-1, True, 1.5, '1'):
            data['RawBurstImageCount'] = count
            self.assertEqual(readout.resolve(data, marker(0.9)).status, 'unknown')

    def test_encoding_tags_have_no_effect(self):
        for bits in (None, 12, 14, 16):
            data = tags(RawBitDepth=bits, nbits=bits)
            self.assertEqual(readout.resolve(data, marker(0.9)).bits, 12)

    def test_result_immutable_and_json_safe(self):
        result = readout.resolve(tags(), marker(0.9))
        with self.assertRaises(FrozenInstanceError):
            result.bits = 14
        json.dumps(result.as_dict(), allow_nan=False)
        self.assertEqual(readout.resolve(tags(), marker(float('nan'))).status, 'unknown')

    def test_geometry_not_extrapolated(self):
        with (
            patch.object(readout.os, 'stat', return_value=SimpleNamespace(st_mode=0o100644)),
            patch.object(readout.cr3, 'read_head', return_value=b'header'),
            patch.object(readout.fastmeta, 'meta', return_value=tags()),
            patch.object(rawcrop, 'info', return_value=dict(sensor=(100, 100), crop=(0, 0, 100, 100))),
            patch.object(rawcrop, 'edge_marker') as edge,
        ):
            result = readout.inspect('sample.CR3')
            self.assertEqual(result.status, 'unknown')
            edge.assert_not_called()

    def test_extracted_burst_count_without_filename_convention(self):
        data = tags()
        data.update(ContinuousDrive='Unknown (16)', ShutterMode='Mechanical')
        with (
            patch.object(readout.os, 'stat', return_value=SimpleNamespace(st_mode=0o100644)),
            patch.object(readout.cr3, 'read_head', return_value=b'header'),
            patch.object(readout.fastmeta, 'meta', return_value=data),
            patch.object(
                readout.subprocess, 'run', return_value=SimpleNamespace(stdout=b'[{"RawBurstImageCount":1}]')
            ) as run,
            patch.object(rawcrop, 'info', return_value=dict(sensor=(6188, 4120), crop=(168, 108, 6000, 4000))),
            patch.object(rawcrop, 'edge_marker', return_value=marker(0.9)),
        ):
            self.assertEqual(readout.inspect('renamed.CR3').bits, 12)
            self.assertEqual(run.call_args.kwargs['input'], b'header')
            self.assertEqual(run.call_args.kwargs['timeout'], 10)

    def test_non_regular_input_never_opened(self):
        with (
            patch.object(readout.os, 'stat', return_value=SimpleNamespace(st_mode=0o010644)),
            patch.object(readout.cr3, 'read_head') as head,
        ):
            with self.assertRaisesRegex(ValueError, 'regular RAW file'):
                readout.inspect('pipe.CR3')
            head.assert_not_called()

    def test_numpy_marker_and_small_margins(self):
        fake = SimpleNamespace(meta=dict(size=(100, 300), white=16383, backend='test'), tm=12, lm=12)
        fake.window = lambda x0, y0, x1, y1: np.full((y1 - y0, x1 - x0), 15000 if x0 == 92 else 512, dtype=np.uint16)
        with patch.object(rawcrop, '_frame', return_value=fake):
            result = rawcrop.edge_marker(Path('sample.CR3'))
            self.assertTrue(result['fires'])
            self.assertAlmostEqual(result['q'], (15000 - 512) / (16383 - 512))
            fake.tm = 0
            with self.assertRaises(rawcrop.Unavailable):
                rawcrop.edge_marker('sample.CR3')


if __name__ == '__main__':
    unittest.main()
