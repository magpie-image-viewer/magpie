# SPDX-License-Identifier: GPL-3.0-or-later
"""Check of the merged14n noise switch: how many frames change box_src (JPEG box / RAW Box) when the switch keys on sn_ref < SN_JPEG_MAX
instead of EXIF ISO < JPEG_ISO_MAX, and that every other frame's inputs and score are bit-identical.

Part A runs the runtime rawgate.merged_inputs over cached af_field rows (--cache NAME=cache.json, the af_field state of a viewer or of
`field` runs: the park shoots, the V validation bursts, the stacks), once with the old ISO rule and once with the new one (the old rule is
rawgate.jpeg_box patched to read the EXIF ISO only), and compares the two feature dicts and the Fusion Score of each frame alone
(merged.explain). Part B reads the pair sets H, C, P, R, V1, V2 from a pairval scores.json (--scores, the stored crop inputs of each
frame: sn_ref, the RAW and the JPEG box inputs, the EXIF ISO of the burst), picks the box by each rule through the same rawgate.jpeg_box
and compares the same way; those are the stored crop inputs, not af_field rows. Prints counts and every frame that switches.

Usage: python analysis-scripts/pairval/noise_switch_check.py --cache park1=.../cache.json ... --scores .../scores.json

RECORD ONLY since merged33 (2026-10-27, owner: "Alright, retire the JPEG path."): the runtime has no JPEG Box Switch any
more (merged.JPEG_ISO_MAX, merged.SN_JPEG_MAX and rawgate.jpeg_box are removed), so this script cannot run on main; main() says so and exits. To rerun it, check out
ff16856 (merged32), the last commit with the switch."""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))


def _key(d):
    """a feature dict -> a string that is equal for bit-identical values (NaN included)"""
    return json.dumps(d, sort_keys=True, default=repr)


def _s(feats):
    """the Fusion Score S (0 to 100) of a frame alone, from its feature dict -> float or None"""
    from field import merged

    try:
        return float(merged.explain(dict(feats))['p']) * 100.0
    except Exception:
        return None


def part_a(caches):
    """cached af_field rows: {name: path} -> (rows scored, [(name, file, iso, sn_ref, old box_src, new box_src)], identical, differing)"""
    from field import cppmodel, rawgate

    new_rule = rawgate.jpeg_box

    def iso_rule(sn_ref, iso):
        v = rawgate._f(iso)
        from field import merged

        return math.isfinite(v) and 0 < v < merged.JPEG_ISO_MAX

    out = dict(n={}, noraw=0, nosn=0, flips=[], same=0, diff_other=0, s_diff_other=0)
    for name, path in caches.items():
        with open(path, encoding='utf-8') as f:
            rows = [v for v in json.load(f).values() if isinstance(v, dict) and v.get('file')]
        out['n'][name] = 0
        for r in rows:
            if not cppmodel.has_raw_box(r):
                out['noraw'] += 1
                continue
            if not math.isfinite(rawgate.row_sn_ref(r)):
                out['nosn'] += 1  # no sn_ref: the ISO fallback, the same under both rules
            out['n'][name] += 1
            rawgate.jpeg_box = iso_rule
            fo = rawgate.merged_inputs(r)[0]
            rawgate.jpeg_box = new_rule
            fn = rawgate.merged_inputs(r)[0]
            if fo['box_src'] != fn['box_src']:
                out['flips'].append((name, r.get('file'), r.get('iso'), fn['sn_ref'], fo['box_src'], fn['box_src']))
            elif _key(fo) == _key(fn) and _s(fo) == _s(fn):
                out['same'] += 1
            else:
                out['diff_other'] += 1
    return out


def part_b(path):
    """a pairval scores.json: the stored crop inputs of the pair-set frames -> dict of counts and the flips"""
    from field import rawgate, merged

    with open(path, encoding='utf-8') as f:
        d = json.load(f)
    out = dict(n={}, flips=[], same=0, diff_other=0, nosn=0)
    for ck, e in d.items():
        if not isinstance(e, dict) or 'frames' not in e:
            continue
        sname = ck.split('|')[0]
        for nm, fr in zip(e['paths'], e['frames']):
            raw, jpg = fr.get('raw'), fr.get('jpg')
            if not raw or not jpg or not raw.get('has_rb'):
                continue
            iso = (fr.get('exif') or {}).get('iso', e.get('iso'))
            sn = raw.get('sn_ref')
            if sn is None:
                out['nosn'] += 1
            out['n'][sname] = out['n'].get(sname, 0) + 1

            def feats(use_jpeg):
                b = jpg if use_jpeg else raw
                return dict(
                    fa_p=b.get('fa_p'), fa_tile75=b.get('fa_tile75'), sn_ref=sn, es_n50=b.get('es_n50'), x_E=raw.get('x_E'),
                    box_src='jpeg' if use_jpeg else 'raw', airy=raw.get('airy') or 0.0,
                )  # fmt: skip

            old = rawgate._f(iso) < merged.JPEG_ISO_MAX  # the old ISO rule; an unknown ISO is NaN, False
            new = rawgate.jpeg_box(sn, iso)
            if old != new:
                out['flips'].append(
                    (sname, ck.split('|')[1], nm, iso, sn, 'jpeg' if old else 'raw', 'jpeg' if new else 'raw')
                )
            elif _s(feats(old)) == _s(feats(new)):
                out['same'] += 1
            else:
                out['diff_other'] += 1
    return out


def main():
    from field import merged, rawgate

    if not hasattr(merged, 'JPEG_ISO_MAX') or not hasattr(rawgate, 'jpeg_box'):  # retired with merged33: record only
        sys.exit(
            'noise_switch_check.py: record only; the JPEG Box Switch it checks was retired in merged33 (run it at ff16856, merged32)'
        )
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--cache', action='append', default=[], help='NAME=af_field cache.json (part A)')
    ap.add_argument('--scores', help='pairval scores.json (part B)')
    a = ap.parse_args()
    if a.cache:
        r = part_a(dict(c.split('=', 1) for c in a.cache))
        print('PART A: runtime merged_inputs over cached af_field rows')
        print('  rows with a RAW Box, per cache:', r['n'], '; rows without a RAW Box (skipped):', r['noraw'])
        print('  rows with no sn_ref (ISO fallback, same under both rules):', r['nosn'])
        print('  box_src changes:', len(r['flips']))
        for f in r['flips']:
            print('   ', f)
        print(
            '  identical inputs and score (no box_src change):',
            r['same'],
            '; differing without a box_src change:',
            r['diff_other'],
        )
    if a.scores:
        r = part_b(a.scores)
        print('PART B: stored crop inputs of the pair-set frames (', a.scores, ')')
        print('  frames per set:', r['n'], '; with no sn_ref (ISO fallback):', r['nosn'])
        print('  box_src changes:', len(r['flips']))
        for f in r['flips']:
            print('   ', f)
        print(
            '  identical score (no box_src change):',
            r['same'],
            '; differing without a box_src change:',
            r['diff_other'],
        )


if __name__ == '__main__':
    main()
