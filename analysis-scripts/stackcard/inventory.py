# THROWAWAY PROTOTYPE (sparrow, 2026-10-25): inventory, stack segmentation and contact sheets of a card of focus stacks.
# Not part of the runtime; numpy + the repo's own readers only. Paths come from the environment only:
#   STACKCARD_SRC  folder of the CR3 copy (read only)      STACKCARD_OUT  output folder (frames.csv, stacks.csv, sheets/)
# Run from the repository root with the shared env (magpie-data/agent-env.sh):
#   taskset -c 0-3 $MAGPIE_PY analysis-scripts/stackcard/inventory.py [--no-sheets]
"""Inventory a card of focus stacks.

frames.csv: per frame the capture time (subsecond), ISO, shutter, f-number, focal length, lens, focus distance
(Canon_0x4058 float, FocusDistanceLower/Upper), the AF zone (union box of the valid AF points, in AF image px, plus the
number of points and points in focus), and the maker-note drive / focus-bracketing tags.
stacks.csv: runs of consecutive frames with the same exposure settings and a capture gap below GAP_S, split further where
the camera's own focus-bracketing counter restarts (RawBurstImageNum / BurstShotNumber), with flags.
sheets/: per stack, frame 0 / middle / last as the RAW crop around frame 0's AF zone (rawcrop.box_grey display tone)
plus a small full-frame thumbnail with the zone drawn (the RAW at 1/16 size from a sensor read of the whole frame is
too slow, so the thumbnail is the embedded JPEG).
"""

import csv
import datetime
import glob
import io
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.getcwd())
from field import cr3, fastmeta, meta  # noqa: E402

GAP_S = 3.0  # a gap above this between consecutive frames always starts a new stack (chosen from the gap histogram)
MONO_EPS = 3e-3  # relative focus-distance step that counts as a real move (the 0x4058 distance jitters by about 0.2 %)
PAD = 1.0  # crop half-size around the AF zone, in zone sizes


def stamp(e):
    s = str(e.get('SubSecDateTimeOriginal') or '')
    d, _, tz = s.partition('+')
    try:
        t = datetime.datetime.strptime(d, '%Y:%m:%d %H:%M:%S.%f')
    except ValueError:
        t = datetime.datetime.strptime(d.split('.')[0], '%Y:%m:%d %H:%M:%S')
    return t.timestamp()


def zone(e):
    """-> (x0, y0, x1, y1, n_valid, n_in_focus) union box of the valid AF points in AF image px, or None"""
    bs = meta.af_boxes(e)
    W, H = e.get('AFImageWidth'), e.get('AFImageHeight')
    ok = [b for b in bs if meta.box_ok(b, W, H)]
    if not ok:
        return None
    a = np.array(ok, float)
    nf = 0
    try:
        v = str(e.get('AFPointsInFocus', ''))
        nf = 0 if v.startswith('(') else len(v.split())
    except Exception:
        pass
    return (a[:, 0].min(), a[:, 1].min(), a[:, 2].max(), a[:, 3].max(), len(ok), nf)


def inventory(src):
    rows = []
    for p in sorted(glob.glob(os.path.join(src, '*.CR3'))):
        e, how = fastmeta.get(None, os.path.basename(p), cr3.read_head(p), extra=True, path=p)
        fd, fds = meta.focus_mm(e)
        z = zone(e)
        rows.append(
            dict(
                name=os.path.basename(p),
                t=stamp(e),
                iso=e.get('ISO'),
                shutter=e.get('ExposureTime'),
                f=e.get('FNumber'),
                focal=e.get('FocalLength'),
                lens=e.get('LensModel'),
                fd_mm=fd,
                fd_src=fds,
                fd_lo_m=e.get('FocusDistanceLower'),
                fd_hi_m=e.get('FocusDistanceUpper'),
                af_mode=e.get('AFAreaMode'),
                focus_mode=e.get('FocusMode'),
                zone=z,
                af_w=e.get('AFImageWidth'),
                af_h=e.get('AFImageHeight'),
                drive=e.get('ContinuousDrive'),
                fb=e.get('FocusBracketing'),
                fb_n=e.get('FocusBracketingImageCount'),
                fb_inc=e.get('FocusBracketingFocusIncrement'),
                burst_no=e.get('BurstShotNumber'),
                raw_burst=e.get('RawBurstImageNum'),
                seq=e.get('SequenceNumber'),
                fmt_no=e.get('FormatFileNumber'),
                shutter_mode=e.get('ShutterMode'),
                path=p,
            )
        )
    return rows


def write_frames(rows, out):
    cols = [
        'name', 'time', 'iso', 'shutter', 'f', 'focal', 'lens', 'fd_mm', 'fd_src', 'fd_lower_m', 'fd_upper_m',
        'af_mode', 'focus_mode', 'af_x0', 'af_y0', 'af_x1', 'af_y1', 'af_pts', 'af_in_focus', 'af_img_w', 'af_img_h',
        'drive', 'focus_bracketing', 'fb_count', 'fb_increment', 'burst_shot_no', 'raw_burst_no', 'seq_no',
        'file_no', 'shutter_mode',
    ]  # fmt: skip
    with open(os.path.join(out, 'frames.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            z = r['zone'] or (None,) * 6
            w.writerow(
                [r['name'], datetime.datetime.fromtimestamp(r['t']).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3], r['iso'],
                 r['shutter'], r['f'], r['focal'], r['lens'], '%.0f' % r['fd_mm'] if r['fd_mm'] == r['fd_mm'] else '',
                 r['fd_src'], r['fd_lo_m'], r['fd_hi_m'], r['af_mode'], r['focus_mode'],
                 *['%.0f' % v if v is not None else '' for v in z[:4]], z[4] or 0, z[5] or 0, r['af_w'], r['af_h'],
                 r['drive'], r['fb'], r['fb_n'], r['fb_inc'], r['burst_no'], r['raw_burst'], r['seq'], r['fmt_no'],
                 r['shutter_mode']]
            )  # fmt: skip


def same_exp(a, b):
    return all(a[k] == b[k] for k in ('iso', 'shutter', 'f', 'focal', 'lens'))


def segment(rows):
    """-> list of lists of row indices. A new stack starts at a gap above GAP_S, an exposure change, or a restart of the
    camera's frame counter within a burst (BurstShotNumber not above the previous one; RawBurstImageNum is 0 on this card)"""
    stacks, cur = [], [0]
    for i in range(1, len(rows)):
        a, b = rows[i - 1], rows[i]
        brk = b['t'] - a['t'] > GAP_S or not same_exp(a, b)
        if not brk:
            try:
                brk = int(b['burst_no']) <= int(a['burst_no'])
            except (TypeError, ValueError):
                pass
        if brk:
            stacks.append(cur)
            cur = []
        cur.append(i)
    stacks.append(cur)
    return stacks


def flags_of(rows, idx):
    fl = []
    R = [rows[i] for i in idx]
    if len(R) == 1:
        fl.append('single')
    fd = np.array([r['fd_mm'] for r in R], float)
    if np.isnan(fd).any():
        fl.append('fd_missing(%d)' % int(np.isnan(fd).sum()))
    ok = fd[~np.isnan(fd)]
    if len(ok) >= 3:
        d = np.diff(ok)
        sc = MONO_EPS * np.median(ok)
        up, dn = int((d > sc).sum()), int((d < -sc).sum())
        if min(up, dn) > 0.2 * (len(ok) - 1):
            fl.append('fd_not_monotone(up%d/down%d)' % (up, dn))
        if (ok[-1] - ok[0]) * 1.0 < 0:
            fl.append('fd_ends_nearer')
    elif len(ok) == 2 and len(R) == 2:
        pass
    zs = [r['zone'] for r in R if r['zone']]
    if len(zs) < len(R):
        fl.append('no_af_zone(%d)' % (len(R) - len(zs)))
    if zs:
        c = np.array([[(z[0] + z[2]) / 2, (z[1] + z[3]) / 2, z[2] - z[0]] for z in zs])
        mv = np.abs(c[:, :2] - c[0, :2]).max()
        if mv > 0.25 * c[:, 2].mean():
            fl.append('af_zone_moves(%.0fpx)' % mv)
    if any(r['fb'] != 'On' for r in R):
        fl.append('not_focus_bracketing')
    else:
        n = R[0]['fb_n']
        if n is not None and str(n).isdigit() and int(n) != len(R):
            fl.append('count_%s_vs_fb%s' % (len(R), n))
    ts = np.array([r['t'] for r in R])
    if len(ts) > 2:
        g = np.diff(ts)
        if g.max() > 3 * max(np.median(g), 0.05):
            fl.append('gap_irregular(max%.2fs)' % g.max())
    return fl


def fmt_s(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return str(x)
    return '1/%d' % round(1 / x) if 0 < x < 0.4 else '%g' % x


def write_stacks(rows, stacks, out):
    cols = ['stack', 'first', 'last', 'n', 'iso', 'f', 'shutter', 'focal', 'fd_first_mm', 'fd_last_mm', 'fd_dir',
            'start_time', 'span_s', 'mean_gap_s', 'fb_count', 'fb_increment', 'af_mode', 'flags']  # fmt: skip
    table = []
    for si, idx in enumerate(stacks):
        R = [rows[i] for i in idx]
        f0, fl = R[0], R[-1]
        d = fl['fd_mm'] - f0['fd_mm']
        fl_ = flags_of(rows, idx)
        span = fl['t'] - f0['t']
        table.append(
            [si + 1, f0['name'], fl['name'], len(R), f0['iso'], f0['f'], fmt_s(f0['shutter']), f0['focal'],
             '%.0f' % f0['fd_mm'], '%.0f' % fl['fd_mm'], 'far' if d > 0 else 'near' if d < 0 else 'flat',
             datetime.datetime.fromtimestamp(f0['t']).strftime('%H:%M:%S'), '%.2f' % span,
             '%.3f' % (span / (len(R) - 1)) if len(R) > 1 else '', f0['fb_n'], f0['fb_inc'], f0['af_mode'],
             ';'.join(fl_)]
        )  # fmt: skip
    with open(os.path.join(out, 'stacks.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(table)
    return table


def jpeg_thumb(path, box, W, H, width=420):
    from PIL import Image, ImageDraw

    jb = cr3.read_cr3(path)
    jp = jb[1]
    im = Image.open(io.BytesIO(jp)).convert('RGB')
    s = width / im.width
    im = im.resize((width, int(im.height * s)))
    if box:
        k = im.width / W
        ImageDraw.Draw(im).rectangle([box[0] * k, box[1] * k, box[2] * k, box[3] * k], outline=(255, 40, 40), width=2)
    return im


def sheet(rows, idx, si, out, rawcrop):
    from PIL import Image, ImageDraw

    R = [rows[i] for i in idx]
    f0 = R[0]
    z = f0['zone']
    if not z:
        return None
    W, H = f0['af_w'], f0['af_h']
    cx, cy = (z[0] + z[2]) / 2, (z[1] + z[3]) / 2
    hs = max(z[2] - z[0], z[3] - z[1]) * (0.5 + PAD / 2)
    hs = max(hs, 160)
    box = [int(max(0, cx - hs)), int(max(0, cy - hs)), int(min(W, cx + hs)), int(min(H, cy + hs))]
    picks = sorted({0, len(R) // 2, len(R) - 1})
    tiles = []
    for k in picks:
        g = rawcrop.box_grey(R[k]['path'], tuple(box), display=True)
        im = Image.fromarray(g).convert('RGB')
        s = 420 / im.width
        im = im.resize((420, int(im.height * s)), Image.LANCZOS)
        ImageDraw.Draw(im).text(
            (6, 4), '%s  #%d/%d  fd %.0f mm' % (R[k]['name'], k, len(R), R[k]['fd_mm']), fill=(255, 255, 0)
        )
        tiles.append(im)
    th = jpeg_thumb(f0['path'], z[:4], W, H)
    ImageDraw.Draw(th).text((6, 4), 'frame 0 zone', fill=(255, 255, 0))
    hgt = max(t.height for t in tiles + [th])
    sh = Image.new('RGB', (420 * (len(tiles) + 1), hgt), (20, 20, 20))
    for j, t in enumerate(tiles + [th]):
        sh.paste(t, (420 * j, 0))
    pth = os.path.join(out, 'sheets', 'stack%03d_%s_n%d.jpg' % (si + 1, f0['name'][4:8], len(R)))
    sh.save(pth, quality=88)
    return pth


def main():
    src, out = os.environ['STACKCARD_SRC'], os.environ['STACKCARD_OUT']
    os.makedirs(os.path.join(out, 'sheets'), exist_ok=True)
    rows = inventory(src)
    write_frames(rows, out)
    t = np.array([r['t'] for r in rows])
    gaps = np.diff(t)
    print(
        'frames',
        len(rows),
        'gap quantiles (s) 0/10/50/90/99/100:',
        np.round(np.percentile(gaps, [0, 10, 50, 90, 99, 100]), 3),
    )
    h, ed = np.histogram(gaps, bins=[0, 0.1, 0.2, 0.3, 0.5, 1, 2, 3, 5, 10, 30, 1e9])
    print('gap histogram', list(zip(ed[:-1].tolist(), h.tolist())))
    stacks = segment(rows)
    table = write_stacks(rows, stacks, out)
    print('stacks', len(stacks))
    for r in table:
        print(*r, sep=' | ')
    if '--no-sheets' not in sys.argv:
        from field import rawcrop

        for si, idx in enumerate(stacks):
            print(sheet(rows, idx, si, out, rawcrop))


if __name__ == '__main__':
    main()
