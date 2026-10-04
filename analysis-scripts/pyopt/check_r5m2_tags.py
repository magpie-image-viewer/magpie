#!/usr/bin/env python3
"""Check field/r5m2tags.py (and fastmeta.get(extra=True)) against the exiftool fork branch canon-r5m2-makernotes.

usage: check_r5m2_tags.py ROOT [ROOT ...] [--per-lens 25] [--exiftool PATH] [--list files.txt] [--seed 1]

ROOT is a folder of R5 Mark II CR3s (read only), searched recursively. Frames are sampled evenly per LensModel
(--per-lens each) from the fast reader's lens text, or --list gives the paths. The fork's exiftool (a Perl script,
run through perl; stock exiftool lacks the tags) reads the same files: tier A tags with the Canon: group (CMT3),
tier B tags with the Track4: group (CTMD CameraInfo). Enum tags are compared as PrintConv text, numeric tags as
ValueConv numbers (the # suffix). A tag counts as matching when both sides agree, a tag both sides leave out counts
too (shown separately as 'absent in both'). Prints the match rate per tag and the mismatching examples.
Throwaway-grade checker: it is a record of the verification in notes/r5m2-maker-note-tags.md.
"""

import argparse, collections, json, os, random, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)
from field import cr3, fastmeta, r5m2tags  # noqa: E402

# tag -> (exiftool group, numeric?)
SPEC = {
    'Extender': ('Canon', 0),
    'ExitPupilCode': ('Canon', 1),
    'CameraTemperature2': ('Canon', 1),
    'CameraTemperature3': ('Canon', 1),
    'BlackoutFreeShooting': ('Canon', 0),
    'LensFocusDriveCount': ('Canon', 1),
    'LensDriveCount2': ('Canon', 1),
    'LensInitializationCount': ('Canon', 1),
    'PowerOnTime': ('Track4', 0),
    'PowerOnFileNumber': ('Track4', 1),
    'WakeFileNumber': ('Track4', 1),
    'FormatFileNumber': ('Track4', 1),
    'PowerOnDirectoryNumber': ('Track4', 1),
    'BurstShotNumber': ('Track4', 1),
    'ImageStabilizationMode': ('Track4', 0),
    'AFSamplingRate': ('Track4', 1),
    'AFDetectedSubject': ('Track4', 0),
    'AFTrackingTarget': ('Track4', 0),
    'AFDetectedParts': ('Track4', 0),
    'AFTrackingArea': ('Track4', 1),
    'AFEyeUsed': ('Track4', 0),
}


def find_cr3(roots):
    for r in roots:
        for d, _, fs in os.walk(r):
            for f in sorted(fs):
                if f.lower().endswith('.cr3'):
                    yield os.path.join(d, f)


def sample(roots, per_lens, seed):
    by = collections.defaultdict(list)
    for p in find_cr3(roots):
        try:
            e = fastmeta.meta(cr3.read_head(p), strict=False)
        except Exception:
            continue
        by[(e.get('Model'), e.get('LensModel'))].append(p)
    rng = random.Random(seed)
    out = []
    for k, v in sorted(by.items(), key=lambda kv: str(kv[0])):
        step = max(1, len(v) // per_lens)
        pick = v[rng.randrange(step) :: step][:per_lens]
        print(f'{len(v):6d} frames, {len(pick):3d} sampled  {k[0]} / {k[1]}', file=sys.stderr)
        out += pick
    return out


def run_exiftool(cmd, paths):
    args = ['-j', '-q', '-u']
    for k, (g, num) in SPEC.items():
        args.append(f'-{g}:{k}' + ('#' if num else ''))
    res = {}
    for i in range(0, len(paths), 100):
        out = subprocess.run(cmd + args + paths[i : i + 100], capture_output=True, check=True).stdout
        for d in json.loads(out):
            res[d['SourceFile']] = d
    return res


def same(a, b):
    if a is None or b is None:
        return a is b
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('roots', nargs='*')
    ap.add_argument('--per-lens', type=int, default=25)
    ap.add_argument('--exiftool', default='exiftool', help='path of the fork exiftool script (run with perl)')
    ap.add_argument('--list', default='')
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    paths = [l.strip() for l in open(a.list) if l.strip()] if a.list else sample(a.roots, a.per_lens, a.seed)
    cmd = ['perl', a.exiftool] if os.path.isfile(a.exiftool) else [a.exiftool]
    ref = run_exiftool(cmd, paths)
    n = collections.Counter()
    ok = collections.Counter()
    both_absent = collections.Counter()
    bad = collections.defaultdict(list)
    lens_n, lens_bad = collections.Counter(), collections.Counter()
    for p in paths:
        head = cr3.read_head(p)
        e, src = fastmeta.get(None, os.path.basename(p), head, extra=True, path=p)
        x = ref[p]
        lens = e.get('LensModel')
        lens_n[lens] += 1
        for k in SPEC:
            mine, theirs = e.get(k), x.get(k)
            if isinstance(theirs, str) and SPEC[k][1]:
                theirs = theirs.strip()
            n[k] += 1
            if same(mine, theirs):
                ok[k] += 1
                both_absent[k] += mine is None
            else:
                lens_bad[lens] += 1
                if len(bad[k]) < 5:
                    bad[k].append((os.path.basename(p), mine, theirs))
    print(f'{len(paths)} frames, {len(lens_n)} lenses')
    for k in SPEC:
        present = ok[k] - both_absent[k]
        print(
            f'{k:24s} {ok[k]:4d}/{n[k]:4d} match ({100 * ok[k] / n[k]:6.2f} %)  value present in both: {present}, '
            f'absent in both: {both_absent[k]}'
        )
        for b in bad[k]:
            print('     MISMATCH', b)
    print('mismatching tag values per lens:', {k: v for k, v in lens_bad.items()} or 'none')
    print('frames per lens:', dict(lens_n))


if __name__ == '__main__':
    main()
