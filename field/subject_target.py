# SPDX-License-Identifier: GPL-3.0-or-later
"""The Subject target: the frames scored on the selected subject's zone (spec: docs/plans/2026-10-18-target-split.md). This
module builds the target's rows for the shared scoring (field/score_target.py) from the applied selections (tracked.json: the
Subject Fusion zone or the tracked box of each frame of a selected burst) and owns the subject pass's data file, the Burst
Registration cache regdetail-sj-<hash of the folder path>.json in the state folder. The AF box target (field/af_target.py) is its
parallel twin: the two modules never import each other and never touch each other's files (tools/check_targets.py checks both).

The rows are the frames that have a selection with the subject in them, each measured on its zone; every other frame has no
Subject target and is not in the table (unrated: it takes no part in the subject's burst, its median, its reference or its rank)."""

import hashlib
import os

import numpy as np

from field import rawgate, regdetail

KIND = 'sj'  # the target's name in the viewer's per-target stores
FILE_TAG = 'sj'  # the target's tag in its data file names
NO_TARGET_WHY = rawgate.NO_TARGET_WHY  # a frame with no target: no selection
BLUR_COLS = (
    'blur_px',
    'blur_dir',
    'blur_lvl',
    'blur_la',
    'blur_lc',
    'blur_tiles',
    'blur_max',
    'blur_region',
    'blur_meas',
    'blur_cap',
)  # the Blur Meter columns of a row (blurmeter.row_cols): the Subject target's come from the zone's reading, blank without one
BLUR_STR = ('blur_lvl', 'blur_region')  # the text columns among them


def rgd_path(state_dir, folder):
    """the subject pass's Burst Registration cache file of `folder` in `state_dir`: regdetail-sj-<first 12 hex of sha1 of the folder's
    absolute path>.json. Returns the path"""
    h = hashlib.sha1(os.path.abspath(folder).encode()).hexdigest()[:12]
    return os.path.join(state_dir, regdetail.CACHE_FILE.replace('.json', f'-{FILE_TAG}-{h}.json'))


def _box(s):
    """first box of an af_boxes string 'x0,y0,x1,y1;...' as floats, or None"""
    try:
        v = [float(x) for x in str(s).split(';')[0].split(',')]
        return v if len(v) == 4 else None
    except ValueError:
        return None


def rows(fr, overlays_of):
    """the Subject target's table. fr: the folder's rows after burst.analyse (columns path, burst, af_mode, af_boxes); a copy is
    changed and returned, fr itself is not. overlays_of(folder) -> dict burst id (str) -> the applied selection overlay of that burst
    (tracked_folder: the frames' entries [p, level, rank, n, how, box, af_level, af_p, subject]); the caller holds the lock of
    tracked.json while it reads it. A frame the Anchor Tracker coasted (overlay tracker 'anchor', how 'coast') is a Subject frame
    held unsure: zone_hold carries rawgate.ANCHOR_COAST_WHY and rawgate gives it no score and no rank (owner option C, 2026-10-28);
    with no measured zone its zone is the tracked box. A frame whose entry has a box is a Subject frame: its row takes the measured columns of the zone
    (the Subject ROI the tracker measured, fa_sm_row of the subject's fusion dict; no tracked-box stand-in), and af_mode 'single', af_boxes and mbox the zone, box_cx, box_cy, box_w and box_h its
    geometry, zone_box the zone 'x0,y0,x1,y1', zone_src the Subject ROI's kind ('eye', 'head' or 'subject'), roi_src its source ('own', 'between <file> and <file>', 'held from <file>', 'fallback subject') and roi_mask 1 / 0 (the reading used the ROI's mask, or only its bounding box; field/roi.py) and cam_box
    the frame's own camera AF box when it had one ('' otherwise). A selected frame the subject is not in, or whose selection has no
    measured row, has no Subject target and is left out. Returns the table of the Subject frames only (index reset), empty when
    there is no selection"""
    fr = fr.copy()
    fr['zone_box'] = ''
    fr['zone_src'] = ''
    fr['roi_src'] = ''
    fr['roi_mask'] = float('nan')
    fr['roi_poly'] = ''
    fr['zone_why'] = ''
    fr['zone_hold'] = ''
    fr['cam_box'] = ''
    if not len(fr):
        return fr
    ovs, cols = {}, {}  # folder -> its overlays on the current bursts; column -> {row index: value}
    for i in range(len(fr)):
        p = str(fr['path'].iat[i])
        d = os.path.dirname(p)
        if d not in ovs:
            ovs[d] = overlays_of(d)
        ov = ovs[d].get(str(fr['burst'].iat[i]))
        row, zone, blur, roi, hold = None, None, None, ('', '', None, ''), ''
        if ov:
            ent = (ov.get('frames') or {}).get(os.path.basename(p))
            if ent and ent[5] is not None:
                hold = rawgate.ANCHOR_COAST_WHY if ov.get('tracker') == 'anchor' and ent[4] == 'coast' else ''
                sj = (ent[8] if len(ent) > 8 else None) or {}
                fu = sj.get('fusion') or {}
                zone = _box(fu.get('fa_sm_zone') or '')
                if zone:
                    row = fu.get('fa_sm_row')
                    blur = fu.get('fa_sm_blur')
                    roi = (
                        fu.get('fa_sm_roi_kind') or '',
                        fu.get('fa_sm_roi_src') or '',
                        fu.get('fa_sm_roi_mask'),
                        fu.get('fa_sm_roi_poly') or '',
                    )
        if (
            row is None and hold
        ):  # an Anchor Tracker coast frame has no measured zone: it still gets a Subject row, held
            # unsure with its reason (rawgate reads zone_hold before any reading), so the page shows why instead of waiting
            row, zone, roi = {}, [float(v) for v in ent[5]], ('', 'anchor coast', None, '')
        if row is None:
            continue
        z = [int(round(v)) for v in zone]
        zs = '%d,%d,%d,%d' % tuple(z)
        vals = {k: (np.nan if v is None else v) for k, v in row.items()}
        bl = blur if isinstance(blur, dict) else {}  # the zone's own Blur Meter reading, never the camera AF box's
        for k in BLUR_COLS:
            v = bl.get(k)
            vals[k] = ('' if k in BLUR_STR else np.nan) if v is None else v
        vals.update(
            cam_box=str(fr['af_boxes'].iat[i])
            if fr['af_mode'].iat[i] == 'single'
            else '',  # the camera's own AF box, drawn thin beside the target
            af_mode='single',
            af_boxes=zs,
            mbox=zs,
            zone_box=zs,
            zone_hold=hold,
            zone_src=roi[0],
            roi_src=roi[1],
            roi_mask=np.nan if roi[2] is None else roi[2],
            roi_poly=roi[3],
            box_cx=(z[0] + z[2]) / 2,
            box_cy=(z[1] + z[3]) / 2,
            box_w=z[2] - z[0],
            box_h=z[3] - z[1],
        )
        for k, v in vals.items():
            cols.setdefault(k, {})[i] = v
    for k, m in cols.items():
        if k not in fr.columns:
            fr[k] = np.nan
        if fr[k].dtype != object and any(isinstance(v, str) for v in m.values()):
            fr[k] = fr[k].astype(object)
        ix = fr.columns.get_loc(k)
        for i, v in m.items():
            fr.iat[i, ix] = v
    return fr[(fr['zone_box'] != '').to_numpy()].reset_index(drop=True)


def sigs(fr, file_sigs):
    """the Burst Registration signature of each row: the file signature plus '#' and the zone, so that a frame registered on another
    zone has another entry. Returns a list"""
    return [g + '#' + z for g, z in zip(file_sigs, fr['zone_box'])]
