# SPDX-License-Identifier: GPL-3.0-or-later
"""The AF box target: the frames scored on the camera's own AF box (spec: docs/plans/2026-10-18-target-split.md). This module
builds the target's rows for the shared scoring (field/score_target.py) and owns the AF pass's data file, the Burst Registration
cache regdetail-<hash of the folder path>.json in the state folder. The Subject target (field/subject_target.py) is its parallel
twin: the two modules never import each other and never touch each other's files (tools/check_targets.py checks both).

The rows are the folder's rows after burst.analyse, unchanged: every frame with a single AF box is rated on that box; a frame with
several AF points or none has no target and stays unrated (mg_why says so). The target kind knows no selection, no tracker and no
mask."""

import hashlib
import os

from field import rawgate, regdetail

KIND = 'af'  # the target's name in the viewer's per-target stores
ZONE_COLS = (
    'zone_box',
    'zone_src',
    'roi_src',
    'roi_mask',
    'roi_poly',
    'zone_why',
    'zone_hold',
    'cam_box',
)  # the Subject target's columns: blank on every AF row


def rgd_path(state_dir, folder):
    """the AF pass's Burst Registration cache file of `folder` in `state_dir`: regdetail-<first 12 hex of sha1 of the folder's absolute
    path>.json, so that pruning by one folder's files never drops another folder's bursts. Returns the path"""
    h = hashlib.sha1(os.path.abspath(folder).encode()).hexdigest()[:12]
    return os.path.join(state_dir, regdetail.CACHE_FILE.replace('.json', f'-{h}.json'))


def rows(fr):
    """the AF target's table. fr: the folder's rows after burst.analyse (columns af_mode, af_boxes, ...); changed in place and
    returned. The camera AF box stays the target of every single-box frame; the columns zone_box, zone_src and cam_box that the
    Subject target fills are blank, and zone_why says why a multi-point or manual-focus frame has no target (rawgate.NO_TARGET_WHY).
    Returns fr"""
    fr['zone_box'] = ''
    fr['zone_src'] = ''
    fr['roi_src'] = ''
    fr['roi_mask'] = float('nan')
    fr['roi_poly'] = ''
    fr['zone_why'] = ''
    fr['zone_hold'] = ''
    fr['cam_box'] = ''
    if len(fr):
        fr.loc[fr['af_mode'].isin(['multi', 'none']), 'zone_why'] = rawgate.NO_TARGET_WHY
    return fr


def sigs(fr, file_sigs):
    """the Burst Registration signature of each row: the frame's file signature (file_sigs[i], the plain one). Returns a list"""
    return list(file_sigs)
