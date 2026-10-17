# SPDX-License-Identifier: GPL-3.0-or-later
"""The CPU half of a tracked frame's measurement, as functions a pool worker process can run.

The burst tracker (af_viewer.track_burst) measures every tracked frame: the box measurement (track.measure), the
subject's mask (the detector, subject.segment_box) with the Part Stage, the Subject-mode features of the mask
(frame.subject_sources), the Subject Score and the Subject Fusion zone (track.measure_zone). The detector and the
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


def subject_cpu(jpg, box, seg, W, H, iso, anchor_box, ins, pinfo, subj_levels):
    """the Subject-mode half of a tracked frame's subject, after the detector's mask seg (subject.segment_box) and the Part
    Stage's result pinfo (None: no Part Stage; else dict(brief, part): parts.brief of its result and its first zone as
    (name, [x0, y0, x1, y1]) or None) -> dict(src, p, level, mask, sbox, conf, cls, zone[, parts, part, why]), as
    af_viewer.track_subject describes. anchor_box: the Anchor Zone's box or None. ins: the frame row's Diffraction
    Correction inputs. subj_levels: the Subject Score levels that replace the box's"""
    from field import cppmodel, frame

    cols = frame.subject_sources(jpg, box, seg, W, H, iso, anchor=anchor_box)
    p, level = cppmodel.classify_subject(dict(cols, **ins), 'yolo')
    keep = dict(
        mask=cols['masks']['yolo'],
        sbox=list(seg['box']),
        conf=seg['conf'],
        cls=seg.get('cls'),
        zone=cols.get('fa_sm_zone') or '',
    )
    if pinfo is not None:  # Part Stage: the Fusion zone is the eye, else the head, else the upper body when found
        keep['parts'] = pinfo['brief']
        if pinfo['part'] is not None:
            keep['part'], z = pinfo['part']
            keep['zone'] = ','.join(str(v) for v in z)
    if level not in subj_levels:
        return dict(src='box', why=level, **keep)
    return dict(src='mask', p=p, level=level, **keep)


def subject_fusion(path, jpg, row, sj):
    """Subject Fusion: the Fusion Score on the Subject-mode zone of sj (a subject_cpu result with src 'mask') is the
    frame's P(sharp); sj gains 'fusion' (track.measure_zone, with the Part Stage's part when there is one). Where
    the zone gives no p, the Subject Score stands"""
    from field import track

    try:
        sj['fusion'] = track.measure_zone(path, jpg, row, sj.get('zone'))
        if sj.get('part'):
            sj['fusion']['part'] = sj['part']
    except Exception as e:
        sj['fusion'] = dict(
            fa_sm_zone=sj.get('zone') or '',
            fa_sm_mg_p=None,
            fa_sm_mg_model=None,
            fa_sm_mg_why=f'{type(e).__name__}: {e}',
        )
    return sj


def subject_job(path, jpg, row, box, seg, W, H, iso, anchor_box, ins, pinfo, subj_levels, flags=None):
    """a pool job: subject_cpu, then subject_fusion when the subject has a mask level -> the frame's 'subj' dict"""
    _apply(flags)
    sj = subject_cpu(jpg, box, seg, W, H, iso, anchor_box, ins, pinfo, subj_levels)
    if sj.get('src') == 'mask':
        subject_fusion(path, jpg, row, sj)
    return sj


def pid():
    """the worker's process id (a probe for tests)"""
    return os.getpid()
