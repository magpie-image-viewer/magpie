"""Pool helpers: read an af_field run, group frames into bursts, find focus-pulse runs, cap frames per burst.

  read_run(run_dir)          rows of <run_dir>/frames.csv (strings) with the raw JPEG library p from cache.json added
  single_box(row, min_box)   the AF zone (x0, y0, x1, y1) of a single-box row, or None
  group_bursts(rows, gap_s)  fills row['burst'] when it is empty: same folder and no time gap above gap_s seconds
  link_sources(pairs, dir)   symbolic links <dir>/<folder>/<file name> to the sources (never inside a raw folder)
  pulse_windows(rows)        focus-pulse runs: {burst: (first position, [file, ...], reversals, significant steps)}
  cap_per_burst(rows, cap)   at most cap rows per burst, in the order given

frames.csv of af_field holds, per frame, `fa_p` = the library p of the embedded JPEG until a scored pass overwrites it with
the merged p (`mg_p`); the raw JPEG value stays in cache.json, so read_run() adds it as `fa_p_jpeg`. Numbers come back as
strings (csv); use num(). A frame's identity for the registry is (file, time) = row['ident'].
"""

import csv
import datetime
import json
import os

import numpy as np

from . import config

FD_STEP = 0.01  # a focus distance step counts when it is at least this fraction of the distance
FD_MAX = 30000.0  # only distances below this (mm); beyond it the tag is near infinity and its steps are coarse
FD_REV = 1  # sign reversals of the significant steps a burst needs
PULSE_RUN = 5  # frames of one pulse run (consecutive, spanning the movement)
MIN_USABLE = 3  # usable frames a pulse run needs
MIN_BOX = 96  # smallest side of a usable AF zone (px)


def num(v):
    """float of a csv value; nan for blank or text"""
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def read_run(run_dir):
    """rows (dicts of strings) of an af_field run folder: frames.csv plus cache.json's raw JPEG p as 'fa_p_jpeg' and the
    identity (file, time) as 'ident'; a missing cache.json leaves 'fa_p_jpeg' = the frames.csv fa_p"""
    with open(os.path.join(run_dir, 'frames.csv'), newline='') as f:
        rows = list(csv.DictReader(f))
    cache = {}
    p = os.path.join(run_dir, 'cache.json')
    if os.path.isfile(p):
        for c in json.load(open(p)).values():
            if isinstance(c, dict) and 'file' in c:
                cache[(c.get('dir'), c.get('file'))] = c
    for r in rows:
        c = cache.get((r.get('dir'), r.get('file')), {})
        r['fa_p_jpeg'] = c.get('fa_p', r.get('fa_p'))
        r['ident'] = (r['file'], r.get('time', ''))
    return rows


def single_box(row, min_box=MIN_BOX):
    """(x0, y0, x1, y1) of a row with one AF box of at least min_box px a side (af_mode single), or None"""
    try:
        b = [int(v) for v in str(row['af_boxes']).split(';')[0].split(',')]
    except ValueError:
        return None
    if row.get('af_mode') != 'single' or len(b) != 4 or min(b[2] - b[0], b[3] - b[1]) < min_box:
        return None
    return tuple(b)


def _stamp(t):
    """seconds of an EXIF time stamp 'YYYY:MM:DD HH:MM:SS.ff+hh:mm' (nan when it does not parse)"""
    try:
        d = datetime.datetime.strptime(t.replace('+', ' +').split(' +')[0], '%Y:%m:%d %H:%M:%S.%f')
        return d.timestamp()
    except (ValueError, AttributeError):
        return float('nan')


def group_bursts(rows, gap_s=2.0):
    """set row['burst'] (when empty) to '<folder>-b<k>': frames of one folder in time order, a new burst after a gap above gap_s
    seconds (or an unparsable time); returns rows"""
    by = {}
    for r in rows:
        by.setdefault(r.get('dir', ''), []).append(r)
    for d, rs in by.items():
        rs.sort(key=lambda r: (_stamp(r.get('time', '')), r['file']))
        k, last = 0, None
        for r in rs:
            t = _stamp(r.get('time', ''))
            if last is not None and not (t - last <= gap_s):
                k += 1
            last = t
            if not r.get('burst') or r['burst'] in ('0', '1'):  # af_field's own burst column is a flag
                r['burst'] = '%s-b%d' % (d, k)
    return rows


def link_sources(pairs, link_dir, raws=None):
    """create <link_dir>/<folder>/<file name> as a symbolic link to each source for pairs [(folder, source path)]; the folder
    of the links must not lie inside the raw root ($MAGPIE_RAWS). -> [link path]; an existing link is kept"""
    raws = (
        os.path.abspath(raws or os.environ.get('MAGPIE_RAWS', '')) if (raws or os.environ.get('MAGPIE_RAWS')) else None
    )
    root = os.path.abspath(link_dir)
    if raws and (root == raws or root.startswith(raws + os.sep)):
        raise ValueError('link folder %s is inside the raw root: the raws are read only' % root)
    out = []
    for folder, src in pairs:
        d = os.path.join(root, folder)
        os.makedirs(d, exist_ok=True)
        link = os.path.join(d, os.path.basename(src))
        if not os.path.lexists(link):
            os.symlink(os.path.abspath(src), link)
        out.append(link)
    return out


def pulse_windows(rows, usable=None):
    """focus-pulse runs. For every burst whose focus distance track (fd_mm, in frame order) has at least FD_REV sign reversals
    among its significant steps (|step| >= FD_STEP of the distance, distances under FD_MAX), the PULSE_RUN consecutive frames
    with the most significant steps plus twice the reversals: one window per burst, at least one reversal inside and at least
    MIN_USABLE usable frames (usable = a function of a row, default all). A step with a missing, zero or far distance at either
    end is not counted. rows need burst, file and fd_mm, in time order within a burst.
    -> {burst: (first position, [file, ...] of the window, reversals of the burst, significant steps of the window)}"""
    by = {}
    for r in rows:
        by.setdefault(r['burst'], []).append(r)
    out = {}
    for tag, rs in by.items():
        if len(rs) < PULSE_RUN:
            continue
        fd = np.array([num(r.get('fd_mm')) for r in rs])
        near = np.isfinite(fd) & (fd > 0) & (fd <= FD_MAX)
        d = np.diff(np.where(near, fd, np.nan))
        sig = np.nan_to_num(np.abs(d), nan=0.0) >= FD_STEP * 0.5 * np.nan_to_num(fd[1:] + fd[:-1], nan=1e12)
        sig &= near[1:] & near[:-1]
        sg = np.sign(np.nan_to_num(d)) * sig
        idx = np.nonzero(sg)[0]
        rev = int(sum(sg[idx[k]] != sg[idx[k + 1]] for k in range(len(idx) - 1)))
        if rev < FD_REV:
            continue
        best = None
        for p0 in range(len(rs) - PULSE_RUN + 1):
            sgw = sg[p0 : p0 + PULSE_RUN - 1]
            iw = np.nonzero(sgw)[0]
            rw = int(sum(sgw[iw[k]] != sgw[iw[k + 1]] for k in range(len(iw) - 1)))
            if rw < 1:
                continue
            nv = sum(1 for r in rs[p0 : p0 + PULSE_RUN] if usable is None or usable(r))
            if nv < MIN_USABLE:
                continue
            sc = (len(iw) + 2 * rw, nv)
            if best is None or sc > best[0]:
                best = (sc, p0, len(iw))
        if best:
            out[tag] = (best[1], [r['file'] for r in rs[best[1] : best[1] + PULSE_RUN]], rev, best[2])
    return out


def cap_per_burst(rows, cap):
    """the rows with at most cap per burst, keeping the order given (the caller sorts by preference first)"""
    n, out = {}, []
    for r in rows:
        b = r.get('burst', '')
        if n.get(b, 0) < cap:
            n[b] = n.get(b, 0) + 1
            out.append(r)
    return out


def scratch_dir(*parts):
    """a folder under the kit's scratch area ($MAGPIE_SCRATCH/raterkit/...)"""
    return os.path.join(config.scratch(), 'raterkit', *parts)
