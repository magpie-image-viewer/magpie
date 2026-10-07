#!/usr/bin/env python3
"""Research survey script (throwaway): which CR3 files exist at which aperture, lens and extender.

usage: fsurvey.py --out <folder> [--ref feat854.csv] [--workers 4] ROOT [ROOT ...]

Walks every ROOT read only (os.walk, no file is written, renamed or touched), reads the CR3 header of each *.cr3 file
(field/cr3.read_head, header bytes only) and parses it with the crxfast metadata reader (field/fastmeta.meta with
extra=True and the file path, so the R5 Mark II CTMD keys are included). Needs the crxfast library with the metadata
reader (MAGPIE_CANON_CRXFAST) and sharplib (MAGPIE_SHARPLIB). exiftool is never used; a file crxfast cannot read
strictly is read with the partial reader (source column 'partial'), and a file neither can read goes to errors.txt.

The same frame found in several places is one row: key = body + file name + DateTimeOriginal (SubSec text); all its
paths are listed in the 'locations' column. FNumber is the value Canon writes, which already includes the extender
factor. The burst id is a gap rule (frames of one body less than 2 s apart, in time order, share a burst), not a
camera tag.

--ref names a CSV whose first column 'path' lists a reference frame set (the 854 graded frames); the report counts
how many f>=10 frames belong to it, matched by file name + body (and, separately, by identical path).

Writes frames.csv, report.md and errors.txt into --out.
"""

import argparse
import collections
import csv
import multiprocessing
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

FIELDS = (
    'path,body,lens,rf_lens_type,focal_mm,fnumber,max_aperture,min_aperture,extender,iso,exposure_s,'
    'focus_dist_lo_m,focus_dist_hi_m,datetime,shoot,source,burst,n_locations,locations'
).split(',')
BURST_GAP_S = 2.0  # frames of one body closer than this share a burst
SHOOT_DEPTH = 2  # folder levels under a root that name a shoot
F_HIGH = 10.0  # the f-number the survey is about
SKIP_DIRS = {'$RECYCLE.BIN', 'System Volume Information'}  # Windows folders on the SSDs


def find_cr3(roots):
    """every *.cr3 under the roots: list of (root index, absolute path). Read only; symbolic links to files count."""
    out = []
    for i, root in enumerate(roots):
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
            out.extend((i, os.path.join(d, f)) for f in files if f.lower().endswith('.cr3'))
    return out


def read_one(job):
    """(root index, path) -> row dict, or {'path':..., 'error':...}. Header bytes only."""
    from field import cr3, fastmeta

    ri, path = job
    try:
        head = cr3.read_head(path)
        src = 'strict'
        try:
            m = fastmeta.meta(head, extra=True, path=path)
        except fastmeta.Unsupported:
            m = fastmeta.meta(head, strict=False, extra=True, path=path)
            src = 'partial'
    except Exception as e:  # unreadable file or library error: reported, not fatal
        return {'path': path, 'ri': ri, 'error': f'{type(e).__name__}: {e}'}
    return {
        'path': path,
        'ri': ri,
        'body': m.get('Model', ''),
        'lens': m.get('LensModel', ''),
        'rf_lens_type': m.get('RFLensType', ''),
        'focal_mm': m.get('FocalLength', ''),
        'fnumber': m.get('FNumber', ''),
        'max_aperture': round(m['MaxAperture'], 2) if 'MaxAperture' in m else '',
        'min_aperture': round(m['MinAperture'], 1) if 'MinAperture' in m else '',
        'extender': m.get('Extender', 'n/a (no key)'),
        'iso': m.get('ISO', ''),
        'exposure_s': m.get('ExposureTime', ''),
        'focus_dist_lo_m': m.get('FocusDistanceLower', ''),
        'focus_dist_hi_m': m.get('FocusDistanceUpper', ''),
        'datetime': m.get('SubSecDateTimeOriginal', ''),
        'source': src,
    }


def shoot_of(path, roots, ri):
    """the shoot label: the root's last folder name plus the first SHOOT_DEPTH folders under it"""
    rel = os.path.relpath(path, roots[ri]).split(os.sep)[:-1]
    base = os.path.basename(os.path.normpath(roots[ri]))
    return '/'.join([base] + rel[:SHOOT_DEPTH])


def merge(rows, roots):
    """one row per frame (body + file name + datetime); locations lists every path, in root order"""
    frames = collections.OrderedDict()
    for r in sorted(rows, key=lambda r: (r['ri'], r['path'])):
        k = (r['body'], os.path.basename(r['path']).lower(), r['datetime'])
        f = frames.get(k)
        if f is None:
            f = dict(r)
            f['shoot'] = shoot_of(r['path'], roots, r['ri'])
            f['locs'] = []
            frames[k] = f
        f['locs'].append((r['path'], shoot_of(r['path'], roots, r['ri'])))
    out = list(frames.values())
    for f in out:
        f['n_locations'] = len(f['locs'])
        f['locations'] = '|'.join(p for p, _ in f['locs'])
    return out


def add_bursts(frames):
    """burst id per body: a new burst starts when the time gap to the previous frame is >= BURST_GAP_S"""
    from datetime import datetime

    def ts(f):
        s = f['datetime']
        try:
            return datetime.strptime(s[:19], '%Y:%m:%d %H:%M:%S').timestamp() + float(
                '0.' + s[20:22] if s[19:20] == '.' else 0
            )
        except ValueError:
            return None

    by_body = collections.defaultdict(list)
    for f in frames:
        f['_t'] = ts(f)
        by_body[f['body']].append(f)
    for body, fs in by_body.items():
        fs.sort(key=lambda f: (f['_t'] is None, f['_t'] or 0, f['path']))
        n, last = 0, None
        for f in fs:
            if f['_t'] is None:
                f['burst'] = ''
                continue
            if last is None or f['_t'] - last >= BURST_GAP_S:
                n += 1
            f['burst'] = f'{body.replace(" ", "")}-b{n}'
            last = f['_t']


def fband(x):
    return '<=5.6' if x <= 5.6 else ('5.6-10' if x < F_HIGH else '>=10')


def iband(x):
    return '<1600' if x < 1600 else ('1600-5000' if x < 6400 else '>=6400')


def cell(x):
    """a markdown table cell: '|' in a lens name becomes '/', an empty value '(none)'"""
    return str(x).replace('|', '/') or '(none)'


def table(counter, head):
    """a markdown table from {tuple: n}; head = column names (without the count)"""
    lines = ['| ' + ' | '.join(head + ['frames']) + ' |', '|' + '---|' * (len(head) + 1)]
    lines.extend('| ' + ' | '.join(cell(x) for x in k) + f' | {n} |' for k, n in sorted(counter.items()))
    return '\n'.join(lines)


def load_ref(path):
    """the reference set (file name lower case, path) from a CSV with a 'path' column"""
    names, paths = set(), set()
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            names.add(os.path.basename(r['path']).lower())
            paths.add(os.path.normpath(r['path']))
    return names, paths


def report(frames, rows, errors, roots, ref):
    """markdown report text (no absolute paths of the roots beyond what the shoot labels show)"""
    L = []
    pr = L.append
    ok = [f for f in frames if f['fnumber'] != '']
    pr(
        f'# CR3 aperture / lens / extender survey\n\n{len(rows)} files read, {len(frames)} unique frames, '
        f'{len(errors)} unreadable, {len(frames) - len(ok)} without FNumber. Roots: {len(roots)}.\n'
    )
    src = collections.Counter(f['source'] for f in frames)
    pr('Reader: crxfast metadata (' + ', '.join(f'{k} {v}' for k, v in src.items()) + '); exiftool not used.\n')
    pr('## Frames by body\n\n' + table(collections.Counter((f['body'],) for f in frames), ['body']) + '\n')
    pr(
        '## FNumber x lens x extender (FNumber includes the extender factor)\n\n'
        + table(
            collections.Counter((f['fnumber'], f['lens'], f['extender']) for f in ok), ['FNumber', 'lens', 'extender']
        )
        + '\n'
    )
    pr(
        '## Lens x extender combinations\n\n'
        + table(
            collections.Counter((f['body'], f['lens'], f['extender']) for f in frames), ['body', 'lens', 'extender']
        )
        + '\n'
    )
    pr(
        '## FNumber band x ISO band\n\n'
        + table(
            collections.Counter((fband(float(f['fnumber'])), iband(float(f['iso']))) for f in ok if f['iso'] != ''),
            ['FNumber band', 'ISO band'],
        )
        + '\n'
    )
    hi = [f for f in ok if float(f['fnumber']) >= F_HIGH]
    f11 = [f for f in hi if float(f['fnumber']) >= 11]
    bare = [f for f in hi if f['extender'] in ('None', 'n/a (no key)')]
    bare11 = [f for f in bare if float(f['fnumber']) >= 11]
    pr('## f>=10 headline\n')
    pr(
        f'- f>=10 frames: {len(hi)}\n- f>=11 frames: {len(f11)}\n- f>=10 without extender (Extender None or no key): '
        f'{len(bare)}\n- f>=11 without extender: {len(bare11)}\n'
    )
    pr(
        'f>=10 by body:\n\n'
        + table(collections.Counter((f['body'],) for f in hi), ['body'])
        + '\n\nf>=10 without extender, by body x lens x FNumber:\n\n'
        + table(collections.Counter((f['body'], f['lens'], f['fnumber']) for f in bare), ['body', 'lens', 'FNumber'])
        + '\n'
    )
    if hi:
        pr(
            'f>=10 by FNumber x lens x extender x ISO band:\n\n'
            + table(
                collections.Counter(
                    (f['fnumber'], f['lens'], f['extender'], iband(float(f['iso'])) if f['iso'] != '' else '?')
                    for f in hi
                ),
                ['FNumber', 'lens', 'extender', 'ISO band'],
            )
            + '\n'
        )
    pr('## Per shoot: f>=10 frames (a frame in several shoots counts in each; dates are DateTimeOriginal day)\n')
    per = collections.defaultdict(list)
    for f in hi:
        for _, sh in f['locs']:
            per[sh].append(f)
    if per:
        pr('| shoot | f>=10 | f>=11 | bare f>=10 | dates | FNumbers | lens + extender |\n|---|---|---|---|---|---|---|')
        for sh, fs in sorted(per.items()):
            dates = sorted({f['datetime'][:10].replace(':', '-') for f in fs})
            pr(
                f'| {sh} | {len(fs)} | {sum(float(f["fnumber"]) >= 11 for f in fs)} | '
                f'{sum(f["extender"] in ("None", "n/a (no key)") for f in fs)} | {", ".join(dates)} | '
                f'{", ".join(sorted({str(f["fnumber"]) for f in fs}))} | '
                f'{cell("; ".join(sorted({f["lens"] + " + " + str(f["extender"]) for f in fs})))} |'
            )
        pr('')
    else:
        pr('No frame at f>=10.\n')
    pr('## All shoots: frame counts (unique frames per shoot label)\n')
    allsh = collections.Counter()
    for f in frames:
        for _, sh in f['locs']:
            allsh[(sh,)] += 1
    pr(table(allsh, ['shoot']) + '\n')
    if ref:
        names, paths = ref
        in_name = [f for f in hi if f['body'] == 'Canon EOS R5m2' and os.path.basename(f['path']).lower() in names]
        in_path = [f for f in hi if any(os.path.normpath(p) in paths for p, _ in f['locs'])]
        pr('## Overlap with the reference graded set\n')
        pr(
            f'- reference size: {len(names)} file names, {len(paths)} paths\n'
            f'- f>=10 frames matched by file name + body (R5m2): {len(in_name)} of {len(hi)}\n'
            f'- f>=10 frames matched by identical path: {len(in_path)} of {len(hi)}\n'
        )
    dup = [f for f in frames if f['n_locations'] > 1]
    pr(
        f'## Duplicates\n\n{len(dup)} frames have more than one location ({sum(f["n_locations"] for f in dup)} files).\n'
    )
    if errors:
        kinds = collections.Counter((os.path.dirname(e['path']), e['error'].split(':')[0]) for e in errors)
        pr(
            '## Unreadable files (folder, error type; the full list is in errors.txt)\n\n'
            + table(kinds, ['folder', 'error'])
            + '\n'
        )
    return '\n'.join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('roots', nargs='+')
    ap.add_argument('--out', required=True)
    ap.add_argument('--ref', default=None)
    ap.add_argument('--workers', type=int, default=4)
    a = ap.parse_args()
    roots = a.roots
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    jobs = find_cr3(roots)
    print(f'{len(jobs)} CR3 files found in {time.time() - t0:.1f} s', flush=True)
    for i, r in enumerate(roots):
        print(f'  root {i}: {sum(1 for j in jobs if j[0] == i)} files', flush=True)
    with multiprocessing.Pool(a.workers) as pool:
        res = list(pool.imap_unordered(read_one, jobs, chunksize=32))
    errors = [r for r in res if 'error' in r]
    rows = [r for r in res if 'error' not in r]
    frames = merge(rows, roots)
    add_bursts(frames)
    frames.sort(key=lambda f: (f['body'], f['datetime'], f['path']))
    with open(os.path.join(a.out, 'frames.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, FIELDS, extrasaction='ignore')
        w.writeheader()
        w.writerows(frames)
    with open(os.path.join(a.out, 'errors.txt'), 'w') as fh:
        fh.writelines(f'{e["path"]}\t{e["error"]}\n' for e in errors)
    ref = load_ref(a.ref) if a.ref else None
    text = report(frames, rows, errors, roots, ref)
    with open(os.path.join(a.out, 'report.md'), 'w') as fh:
        fh.write(text)
    print(f'{len(rows)} read, {len(frames)} unique, {len(errors)} errors, {time.time() - t0:.1f} s total')


if __name__ == '__main__':
    main()
