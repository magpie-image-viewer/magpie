# SPDX-License-Identifier: GPL-3.0-or-later
"""Sensor ADC depth, derived conservatively from owner-approved capture rules.

The edge marker measures a readout-mode signal, not ADC resolution. Neither its
absence nor decoded code values establish a 14-bit sensor readout.
"""

import json
import math
import os
import stat
import subprocess
from dataclasses import asdict, dataclass
from typing import Optional

from field import cr3, fastmeta, meta, rawcrop

VERSION = 'readout1'
POLICY = 'owner-2026-10-29'
STACKED = frozenset(('Canon EOS R1', 'Canon EOS R3', 'Canon EOS R5m2', 'Canon EOS R5 Mark II'))
ELECTRONIC_12 = frozenset(
    (
        'Canon EOS R',
        'Canon EOS RP',
        'Canon EOS R6',
        'Canon EOS R6 Mark II',
        'Canon EOS R6 Mark III',
        'Canon EOS R7',
        'Canon EOS R8',
        'Canon EOS R8 Mark II',
        'Canon EOS R10',
        'Canon EOS R50',
        'Canon EOS R100',
    )
)
EDGE_MODELS = frozenset(('Canon EOS R8', 'Canon EOS R8 Mark II'))
SHUTTERS = frozenset(('Electronic', 'Electronic First Curtain', 'Mechanical'))
DRIVES = frozenset(
    (
        'Single',
        'Continuous',
        'Continuous, Low',
        'Continuous, High',
        'Continuous, High+',
        'Silent Single',
        'Single, Silent',
        'Continuous, Silent',
    )
)


@dataclass(frozen=True)
class Result:
    bits: Optional[int]
    status: str
    reason: str
    source: str = POLICY
    version: str = VERSION
    shutter: Optional[str] = None
    raw_burst: bool = False
    edge_q: Optional[float] = None
    edge_backend: Optional[str] = None

    def as_dict(self):
        return asdict(self)


def resolve(tags, marker=None, marker_error=''):
    """Resolve sensor depth; no paths, pixels, cache state or scores are changed.

    tags use ExifTool's printed Model/ShutterMode/ContinuousDrive and numeric
    RawBurstImageCount. A positive burst count includes an extracted single
    burst frame (count 1); RawBurstImageNum=0 alone proves nothing.
    """
    model, shutter, drive = (tags.get(k) for k in ('Model', 'ShutterMode', 'ContinuousDrive'))
    count = tags.get('RawBurstImageCount')
    if count is not None and (type(count) is not int or count < 0):
        return Result(None, 'unknown', 'Invalid RAW Burst image count.')
    burst = count is not None and count > 0
    effective = 'Electronic' if burst else shutter
    evidence = dict(shutter=effective, raw_burst=burst)
    if marker is not None:
        if not math.isfinite(marker['q']) or marker['fires'] != (marker['q'] > rawcrop.EDGE_Q):
            return Result(None, 'unknown', 'Invalid edge measurement.')
        evidence.update(edge_q=marker['q'], edge_backend=marker['backend'])
    if model not in STACKED | ELECTRONIC_12:
        reason = (
            'R5 drive-dependent 13-bit rule needs clarification.' if model == 'Canon EOS R5' else 'Unsupported camera.'
        )
        return Result(None, 'unknown', reason, **evidence)
    if effective not in SHUTTERS or (not burst and drive not in DRIVES):
        return Result(None, 'unknown', 'Missing or unsupported shutter/drive mode.', **evidence)
    if model in EDGE_MODELS:
        if marker is None:
            return Result(None, 'unknown', marker_error or 'Edge evidence has not been checked.', **evidence)
        if marker['fires'] and effective != 'Electronic':
            return Result(None, 'conflict', 'Edge marker contradicts the recorded shutter mode.', **evidence)
        if not marker['fires'] and effective == 'Electronic':
            return Result(
                None, 'conflict', 'Expected electronic-readout marker is absent; depth is unresolved.', **evidence
            )
    bits = 14 if model in STACKED or effective != 'Electronic' else 12
    return Result(
        bits,
        'derived',
        'Owner-approved camera/mode rule; not a measurement of ADC resolution.'
        + (' RAW Burst metadata establishes electronic capture.' if burst else ''),
        **evidence,
    )


def inspect(path):
    """Read one CR3 on demand. I/O/decoder failures propagate to the caller.

    Unknown drive modes require a RAW Burst provenance check. ExifTool receives
    only the in-memory header and returns only the count, with a bounded wait.
    No filename convention is used to infer capture mode.
    """
    path = os.fspath(path)
    if not path.lower().endswith('.cr3'):
        return Result(None, 'unknown', 'Sensor-depth detection currently supports CR3 only.')
    if not stat.S_ISREG(os.stat(path).st_mode):
        raise ValueError('Sensor readout requires a regular RAW file.')
    head = cr3.read_head(path)
    tags = fastmeta.meta(head, strict=False, extra=True, path=path)
    if tags.get('Model') not in STACKED | ELECTRONIC_12:
        return resolve(tags)
    if tags.get('ContinuousDrive') not in DRIVES or (
        tags.get('Model') in ELECTRONIC_12 and tags.get('RawBurstImageNum') is not None
    ):
        proc = subprocess.run(
            meta.exiftool_cmd() + ['-j', '-RawBurstImageCount#', '-'],
            input=head,
            capture_output=True,
            timeout=10,
            check=True,
        )
        entries = json.loads(proc.stdout)
        if not isinstance(entries, list) or len(entries) != 1 or not isinstance(entries[0], dict):
            raise ValueError('Invalid RAW Burst metadata response')
        tags['RawBurstImageCount'] = entries[0].get('RawBurstImageCount')
    marker = None
    if tags.get('Model') in EDGE_MODELS:
        info = rawcrop.info(path, measure=False)
        if info['sensor'] != (6188, 4120) or info['crop'] != (168, 108, 6000, 4000):
            return resolve(tags, marker_error='Untested sensor/crop geometry for the edge marker.')
        marker = rawcrop.edge_marker(path)
    return resolve(tags, marker)
