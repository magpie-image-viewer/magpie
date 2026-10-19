# SPDX-License-Identifier: GPL-3.0-or-later
"""The CPU half of a tracked frame's measurement, as functions a pool worker process can run.

The burst tracker (af_viewer.track_burst) measures every tracked frame: the box measurement (track.measure), the
subject's mask (the detector, subject.segment_box) with the Part Stage, the Subject-mode features of the mask
(frame.subject_sources), the Subject Score and the geometry of the Subject ROI of each kind (field/roi.py); the burst's ROI is measured
afterwards (roi_job, track.measure_zone). The detector and the
Part Stage share one inference session and stay in the viewer process. Everything else is Python and numpy
code that holds the GIL for most of its time, so the viewer runs it in the analysis pool's worker processes: the
functions here take and return only plain data (bytes, dicts, numpy arrays) and are called by name, so that they
pickle on every start method (fork and spawn). The viewer calls the same functions in its own threads when no
pool can be used, so both routes give the same numbers.

A worker has the module defaults of the viewer's switches, not the viewer's settings: every job carries them
(flags) and sets them before it runs."""

import os


def job_flags():
    """the viewer's run-time switches that change a frame's measurement (set in the viewer process by
    af_viewer.set_blur_meter and set_occ_reject), as the flags every worker job carries -> dict"""
    from field import blurmeter, subject_cpu

    return dict(blur=bool(blurmeter.ENABLED), reject=bool(subject_cpu.REJECT))


def _apply(flags):
    """set the switches of flags (job_flags) in this process; a no-op in the viewer process, which has them"""
    if not flags:
        return
    from field import blurmeter, subject_cpu

    blurmeter.ENABLED = flags['blur']
    subject_cpu.REJECT = flags['reject']


def measure_box(path, jpg, row, box, flags=None):
    """track.measure on a frame's JPEG: -> (its result, the measured row's own columns: measure's row_out)"""
    _apply(flags)
    from field import track

    br = {}
    m = track.measure(path, jpg, row, box, br)
    return m, br


def subject_cpu(jpg, box, seg, W, H, iso, ins, pinfo, subj_levels, flags=None):
    """the Subject-mode half of a tracked frame's subject, after the detector's mask seg (subject.segment_box) and the Part
    Stage's result pinfo (None: no Part Stage; else dict(brief, part, eye, head): parts.brief of its result, its first zone as
    (name, [x0, y0, x1, y1]) or None, and parts.confident's eye and head boxes) -> dict(src, p, level, mask, sbox, conf, cls, zone, geom, eye,
    head, wh[, parts, part, why]), as af_viewer.track_subject describes. ins: the frame row's Diffraction Correction inputs.
    subj_levels: the Subject Score levels that replace the box's. geom: {kind: the ROI's bounding box [x0, y0, x1, y1] on this frame, or
    None where its geometry fails} (field/roi.py candidates); the frame's ROI is measured later, once the burst has chosen its kind.
    flags: job_flags, set before the job runs (a pool worker)"""
    _apply(flags)
    from field import cppmodel, frame, roi, subject_cpu as sc

    cols = frame.subject_sources(jpg, box, seg, W, H, iso)
    p, level = cppmodel.classify_subject(dict(cols, **ins), 'yolo')
    eye = pinfo['eye'] if pinfo is not None else None
    head = pinfo['head'] if pinfo is not None else None
    cand = roi.candidates(sc.unpack_mask(cols['masks']['yolo']), W, H, eye, head)
    keep = dict(
        mask=cols['masks']['yolo'],
        sbox=list(seg['box']),
        conf=seg['conf'],
        cls=seg.get('cls'),
        zone=cols.get('fa_sm_zone') or '',
        geom={k: (v['box'] if v else None) for k, v in cand.items()},
        eye=eye,
        head=head,
        wh=[int(W), int(H)],
    )
    if pinfo is not None:  # Part Stage: where the eye, the head and the body are (drawn by the page)
        keep['parts'] = pinfo['brief']
        if pinfo['part'] is not None:
            keep['part'], z = pinfo['part']
    if level not in subj_levels:
        return dict(src='box', why=level, **keep)
    return dict(src='mask', p=p, level=level, **keep)


def roi_job(path, jpg, row, r, src, flags=None):
    """a pool job: the Fusion Score of one frame's Subject ROI r (field/roi.py: kind, box, mask) -> track.measure_zone's dict of fa_sm_
    columns (the ROI's bounding box as fa_sm_zone, the kind and src 'own' / 'between <file> and <file>' / 'held from <file>' / 'fallback subject', its contour as fa_sm_roi_poly); an error becomes fa_sm_mg_why"""
    _apply(flags)
    from field import roi, track

    zone = '%d,%d,%d,%d' % tuple(r['box'])
    try:
        out = track.measure_zone(path, jpg, row, zone, mask=r['mask'], kind=r['kind'], src=src)
        out['fa_sm_roi_poly'] = roi.outline(r)  # the ROI's contour, for the page's overlay
        return out
    except Exception as e:
        return dict(
            fa_sm_zone=zone,
            fa_sm_mg_p=None,
            fa_sm_mg_model=None,
            fa_sm_mg_why=f'{type(e).__name__}: {e}',
            fa_sm_roi_kind=r['kind'],
            fa_sm_roi_src=src,
        )


def pid():
    """the worker's process id (a probe for tests)"""
    return os.getpid()
