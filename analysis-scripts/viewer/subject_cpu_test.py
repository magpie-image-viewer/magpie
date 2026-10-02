#!/usr/bin/env python3
"""Checks of field/subject_cpu.py (the ctypes binding of the library's subject finder and mask features).

    MAGPIE_SHARPLIB=<sharplib build> python3 analysis-scripts/viewer/subject_cpu_test.py [--n 40]

1. pack_mask / unpack_mask: round trip on random blobs (shape, box, at most MASK_CELLS cells, idempotent:
   packing an unpacked mask gives the same string), and the empty mask.
2. region_grid equals tools/subject/prep.py's region and scale on the test set (meta.jsonl R, sc).
3. camera() on the set's region crops equals tools/subject/run.py's masks (subject_cpu/main_m2) bit for bit,
   hybrid() without a Camera mask equals the seeded run (subject_mode/hybrid_set_v1, rerun with the library of
   this branch) where that run's finder found a subject; hybrid() with the Camera mask (HYBRID_V h2) only removes
   pixels from that mask, and equals it bit for bit when the library did not use the Camera mask (how 0).
4. mask_features() with a mask equal to the AF box: es_c50_all / es_n50_all close to the box features of
   sharp_measure_u8 (the band adds 8 px, so small differences are expected); zone inside the crop.
Exit status 1 when a check fails. Reads the raws of the set (read only).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, json, os, sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cppbox, cr3, subject_cpu, tjdec  # noqa: E402

SSD = PATHS.DATA
SET = f'{SSD}/subject_cpu/set'
fails = []


def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what)
    if not ok:
        fails.append(what)


def blob(rng, h, w):
    yy, xx = np.mgrid[:h, :w]
    m = np.zeros((h, w), bool)
    for _ in range(rng.integers(1, 5)):
        cy, cx = rng.uniform(0, h), rng.uniform(0, w)
        r0 = max(3.0, 0.05 * min(h, w))  # subject-like blobs, no hair-thin ellipses
        ry, rx = rng.uniform(r0, h / 2 + r0), rng.uniform(r0, w / 2 + r0)
        m |= ((yy - cy) / ry) ** 2 + ((xx - cx) / rx) ** 2 <= 1
    return m


def test_pack():
    rng = np.random.default_rng(1)
    ok_shape = ok_idem = ok_cells = True
    worst = 0.0
    for k in range(200):
        big = k % 2 == 0
        h, w = int(rng.integers(3, 3000 if big else 400)), int(rng.integers(3, 3000 if big else 400))
        m = blob(rng, h, w)
        x0, y0 = int(rng.integers(0, 5000)), int(rng.integers(0, 5000))
        s = subject_cpu.pack_mask(m, x0, y0)
        if not m.any():
            ok_shape &= s == ''
            continue
        p = s.split(',')
        gw, gh = int(p[4]), int(p[5])
        ok_cells &= max(gw, gh) <= subject_cpu.MASK_CELLS and (w / gw >= 1 and h / gh >= 1)
        u = subject_cpu.unpack_mask(s)
        ok_shape &= u[:4] == (x0, y0, x0 + w, y0 + h) and u[4].shape == (h, w)
        ok_idem &= subject_cpu.pack_mask(u[4], x0, y0) == s
        if h * w <= 400 * 400:  # brute-force reference: majority per cell, cell of x = x * gw // w
            ix, iy = (np.arange(w) * gw) // w, (np.arange(h) * gh) // h
            ref = np.zeros((gh, gw), bool)
            for cy in range(gh):
                for cx in range(gw):
                    blk = m[np.ix_(iy == cy, ix == cx)]
                    ref[cy, cx] = 2 * blk.sum() >= blk.size
            worst = max(worst, float((u[4] != ref[iy][:, ix]).mean()))
    check(ok_shape, 'pack/unpack: box and shape survive, empty mask packs to ""')
    check(ok_cells, f'pack: at most {subject_cpu.MASK_CELLS} cells on the long side')
    check(ok_idem, 'pack(unpack(s)) == s')
    check(worst == 0, 'unpacked mask equals the brute-force cell majority')
    check(subject_cpu.unpack_mask('') is None, 'unpack("") is None')
    # mask_outline: the segments trace exactly the unpacked mask's boundary (total length = pixel perimeter),
    # every segment axis-parallel; a rectangle gives its 4 sides
    ok_len = True
    for k in range(40):
        h, w = int(rng.integers(3, 900)), int(rng.integers(3, 900))
        s = subject_cpu.pack_mask(blob(rng, h, w), 100, 200)
        if not s:
            continue
        u = np.pad(subject_cpu.unpack_mask(s)[4], 1)
        per = int((u[1:, :] != u[:-1, :]).sum() + (u[:, 1:] != u[:, :-1]).sum())
        seg = subject_cpu.mask_outline(s)
        ok_len &= (
            all(a == c or b == d for a, b, c, d in seg) and sum(abs(c - a) + abs(d - b) for a, b, c, d in seg) == per
        )
    r = subject_cpu.mask_outline(subject_cpu.pack_mask(np.ones((50, 80), bool), 10, 20))
    check(
        ok_len
        and sorted(r) == sorted([[10, 20, 90, 20], [10, 70, 90, 70], [10, 20, 10, 70], [90, 20, 90, 70]])
        and subject_cpu.mask_outline('') == [],
        'mask_outline traces the unpacked mask (length = perimeter)',
    )
    check(subject_cpu.SM_V == 'm3', "SM_V is 'm3' (all tiles after occluder rejection)")
    check(subject_cpu.HYBRID_V == 'h2', "HYBRID_V is 'h2' (Hybrid checked against the Camera mask)")


def load_rgb(i):
    return np.ascontiguousarray(np.asarray(Image.open(f'{SET}/{i}.png').convert('RGB')))


def test_sources(meta):
    bad_r = bad_c = bad_h = n_c = n_h = 0
    bad_h2 = n_how = n_chg = 0
    sizes, iou = [], []
    for m in meta:
        head, jpg = cr3.read_cr3(m['path'])
        R, sc, Rs = subject_cpu.region_grid(m['box'], m['prev'], m['W'], m['H'], m['frozen'])
        if sc != m['sc'] or tuple(R[:2]) != tuple(m['R'][:2]):
            bad_r += 1
        rgb = load_rgb(m['id'])
        dec = tjdec.decode(jpg, Rs, scale=sc, gray=False)
        if dec.shape != rgb.shape or not np.array_equal(dec, rgb):
            bad_r += 1
        c = subject_cpu.camera(rgb, R, sc, m['box'])
        ref = f"{SSD}/subject_cpu/main_m2/{m['id']}.png"
        want = (np.asarray(Image.open(ref).convert('L')) > 127) if os.path.exists(ref) else None
        got = c['mask'] if c['conf'] > 0 else None
        n_c += 1
        if c['sub'] is not None:
            fm = subject_cpu.full_mask(c['sub'])
            ps = subject_cpu.pack_mask(fm[4], fm[0], fm[1])
            u = subject_cpu.unpack_mask(ps)
            sizes.append(len(ps))
            iou.append((u[4] & fm[4]).sum() / max(1, (u[4] | fm[4]).sum()))
        if (want is None) != (got is None) or (want is not None and not np.array_equal(want, got)):
            bad_c += 1
        hj = f"{SSD}/subject_mode/hybrid_set_v1/{m['id']}.json"
        yp = f"{SET}/{m['id']}.yolo.png"
        if m.get('yolo') and os.path.exists(hj) and os.path.exists(yp) and json.load(open(hj))['conf'] > 0:
            ym = np.asarray(Image.open(yp).convert('L')) > 127
            hy = subject_cpu.hybrid(rgb, R, sc, m['yolo']['box'], ym, m['yolo']['conf'])
            want = np.asarray(Image.open(f"{SSD}/subject_mode/hybrid_set_v1/{m['id']}.png").convert('L')) > 127
            n_h += 1
            if hy['fallback'] or hy['how'] != 0 or not np.array_equal(hy['mask'], want):
                bad_h += 1
            h2 = subject_cpu.hybrid(rgb, R, sc, m['yolo']['box'], ym, m['yolo']['conf'], got)
            n_how += h2['how']
            if (
                h2['fallback']
                or h2['fconf'] != hy['fconf']
                or (h2['mask'] & ~want).any()
                or (h2['how'] == 0 and not np.array_equal(h2['mask'], want))
                or (got is None and h2['how'])
            ):
                bad_h2 += 1
            n_chg += not np.array_equal(h2['mask'], want)
    if sizes:
        print(
            f'     packed Camera masks: {np.median(sizes):.0f} chars median, max {max(sizes)}; IoU with the '
            f'full-res mask median {np.median(iou):.4f}, min {min(iou):.4f}'
        )
        check(min(iou) > 0.95, 'packed real masks keep IoU > 0.95')
    check(bad_r == 0, f'region_grid and the region decode equal prep.py ({len(meta)} frames, {bad_r} differ)')
    check(bad_c == 0, f'camera() equals run.py masks ({n_c} frames, {bad_c} differ)')
    check(
        n_h > 0 and bad_h == 0,
        f'hybrid() without a Camera mask equals run.py --seed yolo masks ({n_h} frames, {bad_h} differ)',
    )
    check(
        n_how > 0 and bad_h2 == 0,
        f'hybrid() with the Camera mask: Camera mask used on {n_how} of {n_h}, mask '
        f'changed on {n_chg}; only removes pixels, how 0 equals the seeded mask '
        f'({bad_h2} violate)',
    )


def test_features(meta):
    rel_c, rel_n, zone_ok, n = [], [], True, 0
    rej_ok, n_rej = True, 0
    for m in meta:
        head, jpg = cr3.read_cr3(m['path'])
        b = [int(round(v)) for v in m['box']]
        Rg = (max(0, b[0] - 64), max(0, b[1] - 64), min(m['W'], b[2] + 64), min(m['H'], b[3] + 64))
        g = tjdec.decode_gray(jpg, Rg)
        rc, f = cppbox.measure_u8(g, (b[0] - Rg[0], b[1] - Rg[1], b[2] - Rg[0], b[3] - Rg[1]), 0.0)
        if rc != 0 or not np.isfinite(f.es_c50):
            continue
        M = np.ones((b[3] - b[1], b[2] - b[0]), bool)
        d = subject_cpu.mask_features(g, Rg[:2], (b[0], b[1], b[2], b[3], M), 0.0, reject=True)
        n += 1
        # before occluder rejection the all-tiles features are the box features' counterpart
        rel_c.append(abs(d['sm_es_c50_raw'] - f.es_c50) / max(f.es_c50, 1e-3))
        if np.isfinite(f.es_n50) and np.isfinite(d['sm_es_n50_raw']):
            rel_n.append(abs(d['sm_es_n50_raw'] - f.es_n50) / max(f.es_n50, 1e-3))
        d0 = subject_cpu.mask_features(g, Rg[:2], (b[0], b[1], b[2], b[3], M), 0.0, reject=False)
        same = lambda a, b: a == b or (a != a and b != b)
        rej_ok &= all(
            same(d0['sm_' + k + '_all'], d['sm_' + k + '_raw']) and same(d0['sm_' + k + '_raw'], d0['sm_' + k + '_all'])
            for k in ('es_c50', 'es_n50', 'ob_q25')
        )
        rej_ok &= d0['sm_tiles_rej'] == 0 and d0['sm_rej'] == '' and 0 <= d['sm_tiles_rej'] <= d['sm_tiles_meas']
        rej_ok &= (d['sm_tiles_rej'] == 0) == (d['sm_rej'] == '') or d['sm_tiles_rej'] > 0
        n_rej += d['sm_tiles_rej'] > 0
        if d['sm_zone']:
            z = [int(v) for v in d['sm_zone'].split(',')]
            zone_ok &= Rg[0] <= z[0] < z[2] <= Rg[2] and Rg[1] <= z[1] < z[3] <= Rg[3]
        d2, dbg = subject_cpu.mask_features(g, Rg[:2], (b[0], b[1], b[2], b[3], M), 0.0, debug=True, reject=True)
        zone_ok &= all(d2[k] == d[k] or (d2[k] != d2[k] and d[k] != d[k]) for k in subject_cpu.SM_KEYS if k != 'sm_ms')
        zone_ok &= dbg is not None and dbg['n_tiles'] > 0
    mc, mn = float(np.median(rel_c)), float(np.median(rel_n)) if rel_n else float('nan')
    print(
        f'     box mask vs box features on {n} frames: |rel diff| es_c50 median {mc:.3f} p90 '
        f'{np.percentile(rel_c, 90):.3f}; es_n50 median {mn:.3f}'
    )
    check(n > 0 and mc < 0.05, 'mask_features on the AF box close to sharp_measure_u8 (median |rel diff| < 0.05)')
    check(zone_ok, 'zone inside the crop, debug call equals the plain call, debug has tiles')
    check(
        rej_ok,
        f'reject=False equals the raw features, no rejection then; rejected <= measured '
        f'({n_rej} of {n} AF-box masks had rejected tiles)',
    )
    e = subject_cpu.mask_features(np.zeros((100, 100), np.uint8), (0, 0), None, 0.0)
    check(
        e['sm_tiles_q'] == 0 and e['sm_zone'] == '' and e['sm_es_c50_best'] != e['sm_es_c50_best'],
        'empty mask gives NaN features',
    )


def test_reject_helpers():
    # rejected_cells: two grids of 160 px tiles offset by 80 px; the tile at (0, 0) of grid 0 and the one at
    # (80, 80) of grid 1 rejected: the cell (80..160, 80..160) is covered by 2 qualifying tiles, both rejected
    tiles = [((x, y, x + 160, y + 160), True, (x, y) == (0, 0)) for x in (0, 160) for y in (0, 160)]
    tiles += [((x, y, x + 160, y + 160), True, (x, y) == (80, 80)) for x in (80,) for y in (80,)]
    cells = subject_cpu.rejected_cells(tiles)
    inside = lambda px, py: any(c[0] <= px < c[2] and c[1] <= py < c[3] for c in cells)
    check(
        inside(100, 100) and inside(20, 20) and not inside(250, 250) and not inside(20, 250),
        f'rejected_cells marks cells where >= half the covering tiles were rejected ({cells})',
    )
    check(
        subject_cpu.rejected_cells([t[:2] + (False,) for t in tiles]) == [], 'rejected_cells: none rejected, no cells'
    )
    # source_exclusion: YOLO mask = a square, Camera mask = its left half: the right half next to it is excluded
    # (within EXCLUDE_NEAR px), the far part not; the Camera source gets none
    M = np.ones((100, 200), bool)
    pc = subject_cpu.pack_mask(np.ones((100, 100), bool), 1000, 500)
    u = (1000, 500, 1200, 600, M)
    cu = subject_cpu.unpack_mask(pc)
    x = subject_cpu.source_exclusion('yolo', u, pc)
    check(
        subject_cpu.source_exclusion('camera', u, pc) is None and subject_cpu.source_exclusion('yolo', u, '') is None,
        'source_exclusion: none for the Camera source or without a Camera mask',
    )
    if x is not None:
        E = x[4]
        cx1 = cu[0] + int(np.nonzero(cu[4].any(0))[0].max()) + 1 - 1000  # Camera mask's right edge in u's px
        check(
            E[:, : cx1 - 2].sum() == 0
            and E[:, cx1 + 2 : cx1 + subject_cpu.EXCLUDE_NEAR - 2].all()
            and not E[:, cx1 + subject_cpu.EXCLUDE_NEAR + 2 :].any(),
            'source_exclusion: the YOLO pixels outside the Camera mask within EXCLUDE_NEAR px, nothing else',
        )
    else:
        check(False, 'source_exclusion returned None for a mask that sticks out of the Camera mask')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--n', type=int, default=40)
    a = ap.parse_args()
    if not subject_cpu.available():
        sys.exit('libsharp Subject mode not available: ' + subject_cpu.library_status())
    print('library', cppbox.path, cppbox.isa())
    test_pack()
    test_reject_helpers()
    if not os.path.exists(f'{SET}/meta.jsonl'):
        print(f'SKIP checks 2-4: the test set is not available ({SET})')
        print('FAILED: ' + '; '.join(fails) if fails else 'all passed (checks 2-4 skipped)')
        sys.exit(1 if fails else 0)
    meta = [json.loads(l) for l in open(f'{SET}/meta.jsonl')]
    meta = meta[:: max(1, len(meta) // a.n)][: a.n]
    test_sources(meta)
    test_features(meta)
    print('FAILED: ' + '; '.join(fails) if fails else 'all passed')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
