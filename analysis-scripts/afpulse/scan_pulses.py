"""Research tool 2026-10-17 (throwaway, not runtime code): find the bursts in which the autofocus pulsed.

An AF pulse is a short excursion of the lens focus distance away from the subject distance and back, big enough to
throw a reasonable subject out of focus. The data are the focus distance of every frame (Canon maker note 0x4058,
read through crxfast, field/fastmeta.py) and the frame's own optics; no image is decoded for the detection.

Threshold (per frame, from the frame's EXIF). A subject at distance s with the lens focused at d has a blur circle
on the sensor of c = f^2 / N * |1/d - 1/s| (thin lens, d and s >> f). In pixels: c / pitch, with the pitch from
FocalPlaneXResolution and its unit. K = f^2 / (N * pitch) is the blur per unit of 1/distance (px * m). A frame is a
pulse frame when its blur equivalent K * |1/fd - 1/trend| is >= --l1-px (default 3.0 px, the model's Sharp limit).
f is the focal length the file reports (the extender is already in it), N the f-number the file reports.

Detection, per burst (field/burst.py grouping, one grouping per root, copies of a frame on several roots counted
once, the first root wins):
  1. fd_img = the focus-distance tag of the frame FD_LAG (2.5) stills later (the tags lag the image,
     field/burst.py); the last 3 frames of a burst have no value.
  2. u = 1000 / fd_img (1/m); trend = running median of u over MEDIAN_WIN frames (a subject that approaches or
     recedes steadily is followed by the trend and gives no excursion).
  3. excursion = K * (u - trend) in px. Pulse run = consecutive frames with |excursion| >= l1 and at most MAX_RUN
     frames long (a longer run is a step or a new subject, not a pulse). In-focus frame = |excursion| < l1 / 2.
     Tier A: a run with in-focus frames on both sides (pre >= 1, post >= 1, pre + post >= 3). Tier B: a run
     with >= 3 in-focus frames on one side only (a pulse at the start or end of the burst, where the lag leaves
     the last 3 frames empty and the median window is short). bursts.csv column runs_all lists every run.
  4. A burst is a candidate when it has a tier A or B run. Bursts with focus bracketing on or manual focus are excluded
     (deliberate focus changes). Bursts below --min-frames frames are not analysed.
  5. Static check for the candidates only: the PRVW preview of every frame, 96x64 grey; residual of each frame
     against the burst median (after removing its median offset); motion = 90th percentile over the frames of the
     fraction of pixels off by more than 20 grey levels (< 0.02 static, >= 0.05 moving, else some). A moving
     subject or a panned camera shows as motion.

Outputs in --out: bursts.csv, frames.csv (all analysed frames), summary.md, thresholds.csv, sheets/<id>.png (the
top --sheets candidates: the excursion curve and the thumbnails), and with --pair-set a Pair Rating set JSON
(windows of <= 12 frames; --drop removes burst ids after the sheets were looked at).
Usage: python analysis-scripts/afpulse/scan_pulses.py ROOT [ROOT ...] --out <scratch>/afpulse
                [--exclude pair-set.json] [--pair-set out.json] [--drop id,id] [--l1-px 3.0]
The roots are read only; nothing is written under them.
"""

import argparse
import csv
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from field import burst, cr3, fastmeta, frame, meta  # noqa: E402

L1_PX = 3.0  # blur equivalent that throws a subject out of focus: the model's Sharp limit (px)
MEDIAN_WIN = 7  # running-median window of the subject-distance trend (frames)
MAX_RUN = 5  # longest pulse run (frames); a longer excursion is a step, not a pulse
MIN_FRAMES = 8  # shortest burst analysed (frames)
FD_LAG = burst.FD_LAG['cr3']  # stills by which the focus-distance tag lags the image
THUMB = (96, 64)  # static-check thumbnail (w, h)
MOVE_PX_LEVEL = 20  # grey levels: a thumbnail pixel off by more than this has changed
STATIC_FRAC, MOVING_FRAC = 0.02, 0.05  # motion class limits
WINDOW = 12  # frames per pair-set item
TILE_W = 224  # contact-sheet tile width (px)
SHEET_COLS = 8
SKIP_DIRS = ('$RECYCLE.BIN', 'System Volume Information', 'CANONMSC', 'MISC', 'XFVC', 'CRM')


def walk_cr3(root):
    """CR3 paths below root (symbolic links followed, each folder once), sorted"""
    seen, out = set(), []
    for d, dirs, files in os.walk(root, followlinks=True):
        real = os.path.realpath(d)
        if real in seen:
            dirs[:] = []
            continue
        seen.add(real)
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        out += [os.path.join(d, f) for f in sorted(files) if f.lower().endswith('.cr3')]
    return out


def pitch_um(e):
    """sensor pixel pitch in micrometres from FocalPlaneXResolution (pixels per unit over the full image width) and
    FocalPlaneResolutionUnit (2 inch, 3 cm, 4 mm); None when the file lacks them"""
    try:
        x = float(e['FocalPlaneXResolution'])
        unit = {2: 25.4, 3: 10.0, 4: 1.0}[int(e['FocalPlaneResolutionUnit'])]
    except (KeyError, TypeError, ValueError):
        return None
    return unit / x * 1000.0 if x > 0 else None


def read_one(path):
    """one frame row from the crxfast metadata reader (no image decode), or a row with 'error'"""
    row = dict(path=path, dir=os.path.dirname(path), file=os.path.basename(path))
    try:
        e = fastmeta.meta(b'', extra=True, path=path)
    except Exception as x:  # unsupported or unreadable file: counted, not fatal
        row['error'] = str(x)[:80]
        return row
    fd, src = meta.focus_mm(e)
    row.update(
        time=e.get('SubSecDateTimeOriginal') or e.get('DateTimeOriginal'),
        BurstShotNumber=e.get('BurstShotNumber'),
        PowerOnTime=e.get('PowerOnTime'),
        setting=meta.settings_key(e),
        fd_mm=fd,
        fd_src=src,
        fl=e.get('FocalLength'),
        fnum=e.get('FNumber'),
        iso=e.get('ISO'),
        exp=e.get('ExposureTime'),
        pitch_um=pitch_um(e),
        ext=e.get('Extender'),
        lens=e.get('RFLensType') or e.get('LensModel'),
        model=e.get('Model'),
        focus_mode=e.get('FocusMode'),
        bracket=e.get('FocusBracketing'),
    )
    return row


def read_all(paths, jobs):
    """rows of read_one for paths, in order, with a thread pool (the reader releases the GIL)"""
    with ThreadPoolExecutor(jobs) as ex:
        return list(ex.map(read_one, paths, chunksize=64))


def running_median(u, win):
    """running median of u over win frames, centred, the window shrinking at the ends; NaN-aware"""
    n, h = len(u), win // 2
    out = np.full(n, np.nan)
    for i in range(n):
        w = u[max(0, i - h) : i + h + 1]
        w = w[np.isfinite(w)]
        if len(w):
            out[i] = np.median(w)
    return out


def analyse_burst(g, l1):
    """one burst (rows sorted by time) -> (summary dict, per-frame DataFrame). The summary has 'status' (ok, or why
    the burst was not analysed) and, for analysed bursts, the pulse figures described in the module docstring."""
    n = len(g)
    s = dict(n=n, folder=os.path.basename(g.dir.iloc[0]), first=g.file.iloc[0], last=g.file.iloc[-1])
    for k, c in (('iso', 'iso'), ('fnum', 'fnum'), ('fl', 'fl'), ('pitch_um', 'pitch_um')):
        s[k] = pd.to_numeric(g[c], errors='coerce').median()
    s['lens'] = g.lens.iloc[0]
    fd = pd.to_numeric(g.fd_mm, errors='coerce').to_numpy(float)
    ok_fd = (g.fd_src == '0x4058').to_numpy() & np.isfinite(fd)
    s['n_fd'] = int(ok_fd.sum())
    br = g.bracket.astype(str).str.lower().eq('on').any()
    mf = g.focus_mode.astype(str).str.contains('manual', case=False).any()
    if n < MIN_FRAMES:
        return dict(s, status='short'), None
    if br:
        return dict(s, status='focus-bracketing'), None
    if mf:
        return dict(s, status='manual-focus'), None
    if ok_fd.sum() < MIN_FRAMES:
        return dict(s, status='no-0x4058'), None
    k = (
        pd.to_numeric(g.fl, errors='coerce')
        * 1e-3
        * pd.to_numeric(g.fl, errors='coerce')
        * 1e-3
        / pd.to_numeric(g.fnum, errors='coerce')
        / (pd.to_numeric(g.pitch_um, errors='coerce') * 1e-6)
    ).to_numpy(float)  # K, px * m per 1/m
    if not np.isfinite(k).all():
        return dict(s, status='no-optics'), None
    fd[~ok_fd] = np.nan
    lo, f = int(np.floor(FD_LAG)), FD_LAG - np.floor(FD_LAG)
    u0 = 1000.0 / fd
    u = np.full(n, np.nan)
    for i in range(n - lo - 1):
        u[i] = (1 - f) * u0[i + lo] + f * u0[i + lo + 1]
    tr = running_median(u, MEDIAN_WIN)
    ex = k * (u - tr)  # signed excursion, px (> 0: focused nearer than the trend)
    a = np.abs(ex)
    pulse = np.isfinite(a) & (a >= l1)
    infocus = np.isfinite(a) & (a < l1 / 2)
    valid = np.isfinite(a)
    # runs of pulse frames
    runs, i = [], 0
    while i < n:
        if pulse[i]:
            j = i
            while j + 1 < n and pulse[j + 1]:
                j += 1
            runs.append((i, j))
            i = j + 1
        else:
            i += 1
    good, allr = [], []
    for i, j in runs:
        pre = 0
        while i - 1 - pre >= 0 and infocus[i - 1 - pre]:
            pre += 1
        post = 0
        while j + 1 + post < n and infocus[j + 1 + post]:
            post += 1
        allr.append(f'{i}-{j}:{a[i : j + 1].max():.1f}:{pre}+{post}')
        two = pre >= 1 and post >= 1 and pre + post >= 3  # tier A: in focus on both sides
        one = (pre >= 3 or post >= 3) and not two  # tier B: the burst starts or ends in the pulse
        if j - i + 1 <= MAX_RUN and (two or one):
            good.append(
                dict(
                    tier='A' if two else 'B',
                    i=i,
                    j=j,
                    pre=pre,
                    post=post,
                    peak=float(a[i : j + 1].max()),
                    sign=float(np.sign(ex[i : j + 1][np.argmax(a[i : j + 1])])),
                )
            )
    fr = pd.DataFrame(
        dict(
            i=np.arange(n),
            file=g.file.to_numpy(),
            path=g.path.to_numpy(),
            t_ms=g.t_ms.to_numpy(),
            fd_mm=fd,
            fd_img_mm=1000.0 / u,
            trend_mm=1000.0 / tr,
            excursion_px=ex,
            pulse=pulse,
            infocus=infocus,
            K=k,
        )
    )
    s.update(
        status='ok',
        n_valid=int(valid.sum()),
        n_runs=len(runs),
        n_good_runs=len(good),
        pulse_frames=int(sum(r['j'] - r['i'] + 1 for r in good)),
        pulse_frames_all=int(pulse.sum()),
        max_px=float(np.nanmax(a)) if valid.any() else np.nan,
        max_good_px=max((r['peak'] for r in good), default=0.0),
        infocus_frames=int(infocus.sum()),
        fd_med_m=float(np.nanmedian(fd)) / 1000.0,
        fd_min_m=float(np.nanmin(fd)) / 1000.0,
        fd_max_m=float(np.nanmax(fd)) / 1000.0,
        pre_post=';'.join(f"{r['pre']}+{r['post']}" for r in good),
        runs=';'.join(f"{r['i']}-{r['j']}:{r['peak']:.1f}" for r in good),
        candidate=bool(good),
        tier='A' if any(r['tier'] == 'A' for r in good) else ('B' if good else ''),
        runs_all=' '.join(allr),
    )
    s['_good'] = good
    return s, fr


def prvw_gray(path):
    """the PRVW preview of a CR3 as a grey PIL image (the full ~1620x1080 JPEG), or None"""
    try:
        head = cr3.read_head(path)
        jpg = frame._prvw(head)
        if jpg is None:
            return None
        import io

        return Image.open(io.BytesIO(jpg)).convert('L')
    except Exception:
        return None


def es_proxy(im):
    """central 60 % crop of the preview, 2x2 box average, top-2 % mean of the squared Laplacian (the cheap sharpness
    proxy of the card-2026-10-17 set; it only picks a reference frame, it is not a label)"""
    w, h = im.size
    a = np.asarray(im.crop((int(w * 0.2), int(h * 0.2), int(w * 0.8), int(h * 0.8))), np.float32)
    a = a[: a.shape[0] // 2 * 2, : a.shape[1] // 2 * 2]
    a = a.reshape(a.shape[0] // 2, 2, a.shape[1] // 2, 2).mean((1, 3))
    lap = a[1:-1, 1:-1] * 4 - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
    v = (lap**2).ravel()
    k = max(1, int(len(v) * 0.02))
    return float(np.partition(v, len(v) - k)[len(v) - k :].mean())


def thumb_and_es(path):
    """(96x64 grey thumbnail float32, es proxy) of a frame's preview; (None, nan) when it has none"""
    im = prvw_gray(path)
    if im is None:
        return None, np.nan
    return np.asarray(im.resize(THUMB, Image.BOX), np.float32), es_proxy(im)


def motion_score(th):
    """static-check score of a list of thumbnails: 90th percentile over the frames of the fraction of pixels whose
    grey differs from the burst median by more than MOVE_PX_LEVEL, after removing the frame's median offset"""
    t = np.stack([x for x in th if x is not None])
    med = np.median(t, 0)
    d = t - med
    d = d - np.median(d.reshape(len(t), -1), 1)[:, None, None]
    return float(np.percentile((np.abs(d) > MOVE_PX_LEVEL).mean((1, 2)), 90))


def motion_class(m):
    return 'static' if m < STATIC_FRAC else ('moving' if m >= MOVING_FRAC else 'some')


def thresholds_table(bs):
    """distance steps that equal l1 px of blur, one row per (focal length, f-number, pitch) of the analysed bursts"""
    rows = []
    for key, grp in bs.groupby(['fl', 'fnum', 'pitch_um'], dropna=True):
        fl, nn, p = key
        rows.append((fl, nn, p, int(grp.n.sum()), len(grp)))
    return rows


def delta_d(fl, nn, p, l1, d):
    """distance step (m) at focus distance d (m) whose blur change is l1 px: d2 - d with 1/d - 1/d2 = l1 N pitch / f^2"""
    du = l1 * nn * p * 1e-6 / (fl * 1e-3) ** 2
    u = 1 / d - du
    return (1 / u - d) if u > 0 else float('inf')


def font(sz):
    for p in ('DejaVuSans.ttf', 'LiberationSans-Regular.ttf'):
        try:
            return ImageFont.truetype(p, sz)
        except OSError:
            pass
    return ImageFont.load_default()


def pick_window(fr, good):
    """start index of the 12-frame window (or the whole burst when shorter) with the most pulse-run frames, then the
    most in-focus frames, then the strongest peak; only runs that are valid candidates count"""
    n = len(fr)
    if n <= WINDOW:
        return 0
    w = np.zeros(n)
    for r in good:
        w[r['i'] : r['j'] + 1] = 1 + min(r['peak'], 30) / 30
    inf = fr.infocus.to_numpy(float)
    best, arg = -1, 0
    for s in range(n - WINDOW + 1):
        sc = w[s : s + WINDOW].sum() + 0.3 * min(inf[s : s + WINDOW].sum(), 6)
        if sc > best:
            best, arg = sc, s
    return arg


def contact_sheet(path, b, fr, good, l1):
    """PNG: excursion curve over the frames (top) and the frame thumbnails with index and excursion (below)"""
    n = len(fr)
    lo, hi = 0, n
    if n > 3 * SHEET_COLS * 1.5:  # long burst: show the frames around the runs
        a = min(r['i'] for r in good) - 12
        lo, hi = max(0, a), min(n, a + 36)
    idx = list(range(lo, hi))
    ths = dict(zip(idx, tile_images(fr.path.iloc[lo:hi].tolist(), TILE_W)))
    cols = SHEET_COLS
    th_h = int(TILE_W * 2 / 3)
    rows = (len(idx) + cols - 1) // cols
    W, curve_h = cols * TILE_W, 220
    img = Image.new('RGB', (W, curve_h + rows * (th_h + 18) + 24), (24, 24, 24))
    d = ImageDraw.Draw(img)
    ft, fs = font(14), font(11)
    d.text(
        (6, 4),
        f"{b['id']}  n={b['n']} iso={b['iso']:.0f} f={b['fl']:.0f}mm N={b['fnum']:.1f} fd~{b['fd_med_m']:.1f}m "
        f"max_good={b['max_good_px']:.1f}px motion={b['motion']:.3f} {b['motion_class']}",
        fill=(255, 255, 255),
        font=ft,
    )
    ex = fr.excursion_px.to_numpy()
    top = 30
    ymax = max(2 * l1, min(float(np.nanmax(np.abs(ex[lo:hi]))) * 1.1, 40))
    yb = lambda v: curve_h - 12 - (np.clip(v, -ymax, ymax) + ymax) / (2 * ymax) * (curve_h - top - 14)
    xb = lambda i: 20 + (i - lo + 0.5) / (hi - lo) * (W - 40)
    for v, c in ((0, (90, 90, 90)), (l1, (140, 60, 60)), (-l1, (140, 60, 60))):
        d.line([(20, yb(v)), (W - 20, yb(v))], fill=c)
        d.text((2, yb(v) - 6), f"{v:+.0f}", fill=c, font=fs)
    pts = [(xb(i), yb(ex[i])) for i in idx if np.isfinite(ex[i])]
    if len(pts) > 1:
        d.line(pts, fill=(120, 200, 255), width=1)
    for i in idx:
        if np.isfinite(ex[i]):
            c = (255, 90, 90) if fr.pulse.iloc[i] else ((90, 220, 120) if fr.infocus.iloc[i] else (200, 200, 200))
            d.ellipse([xb(i) - 3, yb(ex[i]) - 3, xb(i) + 3, yb(ex[i]) + 3], fill=c)
    d.text((W - 330, 4), 'excursion px (focus nearer +): red pulse, green in focus', fill=(180, 180, 180), font=fs)
    for k, i in enumerate(idx):
        im = ths[i]
        x, y = (k % cols) * TILE_W, curve_h + (k // cols) * (th_h + 18)
        if im is not None:
            img.paste(im.resize((TILE_W - 2, th_h)), (x + 1, y + 16))
        e = ex[i]
        c = (255, 90, 90) if fr.pulse.iloc[i] else (200, 200, 200)
        d.text(
            (x + 3, y + 1),
            f"{i} {fr.file.iloc[i][4:8]} {e:+.1f}px" if np.isfinite(e) else f"{i} {fr.file.iloc[i][4:8]} n/a",
            fill=c,
            font=fs,
        )
    img.save(path)


def tile_images(paths, w):
    """PRVW previews of paths resized to width w (PIL RGB, None where missing)"""
    import io

    def one(p):
        try:
            jpg = frame._prvw(cr3.read_head(p))
            im = Image.open(io.BytesIO(jpg))
            im.draft('RGB', (w * 2, w * 2))
            im = im.convert('RGB')
            return im.resize((w, int(im.height * w / im.width)), Image.BILINEAR)
        except Exception:
            return None

    with ThreadPoolExecutor(8) as ex:
        return list(ex.map(one, paths))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('roots', nargs='+', help='folders with CR3 files, read only; each one is a source')
    ap.add_argument('--out', required=True, help='output folder (scratch, not a raw folder)')
    ap.add_argument('--l1-px', type=float, default=L1_PX, help='blur change that counts as out of focus (px)')
    ap.add_argument('--exclude', action='append', default=[], help='pair-set JSON whose bursts are left out')
    ap.add_argument('--sheets', type=int, default=30, help='contact sheets for the top N candidates')
    ap.add_argument('--pair-set', help='write a Pair Rating set JSON here')
    ap.add_argument('--drop', default='', help='comma list of burst ids left out of the pair set')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--limit', type=int, default=0, help='read only the first N files of each root (a sample)')
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out, 'sheets'), exist_ok=True)
    excl = set()
    for p in a.exclude:
        for b in json.load(open(p))['bursts']:
            excl |= {os.path.realpath(f['path']) for f in b['frames']}
    t0 = time.time()
    seen, per_src, all_b, all_f = set(), [], [], []
    n_files = 0
    for ri, root in enumerate(a.roots):
        paths = walk_cr3(root)
        if a.limit:
            paths = paths[: a.limit]
        tr = time.time()
        rows = read_all(paths, a.jobs)
        n_files += len(paths)
        src = dict(
            root=os.path.basename(root.rstrip('/')) or root, files=len(paths), read_s=time.time() - tr, errors=0, dups=0
        )
        good = []
        for r in rows:
            if 'error' in r:
                src['errors'] += 1
                continue
            key = (r['time'], r['BurstShotNumber'], r['file'])
            if key in seen:
                src['dups'] += 1
                continue
            seen.add(key)
            good.append(r)
        src['frames'] = len(good)
        if not good:
            per_src.append(dict(src, bursts=0, analysed=0, candidates=0, overlap=0, status={}))
            continue
        df = burst.group(pd.DataFrame(good))
        status, cands, overlap = {}, 0, 0
        nb = 0
        for bn, g in df.groupby('burst'):
            nb += 1
            s, fr = analyse_burst(g, a.l1_px)
            s['id'] = f'r{ri}-b{bn}'
            s['source'] = src['root']
            s['burst'] = int(bn)
            status[s['status']] = status.get(s['status'], 0) + 1
            if s['status'] == 'ok':
                s['overlap_card'] = bool(excl) and any(os.path.realpath(p) in excl for p in g.path)
                overlap += int(s['overlap_card'] and s['candidate'])
                fr.insert(0, 'burst_id', s['id'])
                all_f.append(fr)
                if s['candidate'] and not s['overlap_card']:
                    cands += 1
            all_b.append((s, g))
        per_src.append(
            dict(src, bursts=nb, analysed=status.get('ok', 0), candidates=cands, overlap=overlap, status=status)
        )
    t_meta = time.time() - t0
    # candidate pass: previews
    cand = [(s, g) for s, g in all_b if s['status'] == 'ok' and s['candidate'] and not s['overlap_card']]
    t1 = time.time()
    fr_by = {f.burst_id.iloc[0]: f for f in all_f}
    for s, g in cand:
        with ThreadPoolExecutor(a.jobs) as ex:
            res = list(ex.map(thumb_and_es, g.path.tolist()))
        th = [r[0] for r in res]
        s['motion'] = motion_score(th) if sum(x is not None for x in th) >= 4 else np.nan
        s['motion_class'] = motion_class(s['motion']) if np.isfinite(s['motion']) else 'n/a'
        fr = fr_by[s['id']]
        es = np.array([r[1] for r in res])
        fr['es_rel'] = es / np.nanmax(es) if np.isfinite(es).any() and np.nanmax(es) > 0 else np.nan
    t_prev = time.time() - t1
    # rank: static first, then valid runs, then pulse frames, then the peak
    order = {'static': 0, 'some': 1, 'n/a': 2, 'moving': 3}
    cand.sort(
        key=lambda sg: (
            sg[0]['tier'],
            order[sg[0]['motion_class']],
            -sg[0]['n_good_runs'],
            -sg[0]['pulse_frames'],
            -sg[0]['max_good_px'],
        )
    )
    for r, (s, g) in enumerate(cand):
        s['rank'] = r + 1
        if r < a.sheets:
            fr = fr_by[s['id']]
            contact_sheet(os.path.join(a.out, 'sheets', f"{r + 1:02d}_{s['id']}.png"), s, fr, s['_good'], a.l1_px)
    # outputs
    cols = [
        'id',
        'rank',
        'source',
        'folder',
        'burst',
        'first',
        'last',
        'n',
        'n_fd',
        'status',
        'iso',
        'fnum',
        'fl',
        'pitch_um',
        'lens',
        'fd_med_m',
        'fd_min_m',
        'fd_max_m',
        'n_runs',
        'n_good_runs',
        'pulse_frames',
        'pulse_frames_all',
        'max_px',
        'max_good_px',
        'infocus_frames',
        'pre_post',
        'runs',
        'runs_all',
        'candidate',
        'tier',
        'overlap_card',
        'motion',
        'motion_class',
    ]
    bs = pd.DataFrame([s for s, _ in all_b]).reindex(columns=cols)
    bs.to_csv(os.path.join(a.out, 'bursts.csv'), index=False, float_format='%.4g')
    if all_f:
        pd.concat(all_f).drop(columns=['path']).to_csv(
            os.path.join(a.out, 'frames.csv'), index=False, float_format='%.5g'
        )
    ok = bs[bs.status == 'ok']
    with open(os.path.join(a.out, 'thresholds.csv'), 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(
            ['focal_mm', 'f_number', 'pitch_um', 'frames', 'bursts', 'delta_inv_d_per_m']
            + [f'delta_d_cm_at_{d}m' for d in (3, 5, 10, 15, 20, 30)]
        )
        for fl, nn, p, nf, nbb in thresholds_table(ok):
            du = a.l1_px * nn * p * 1e-6 / (fl * 1e-3) ** 2
            w.writerow(
                [fl, nn, f'{p:.3f}', nf, nbb, f'{du:.2e}']
                + [f'{delta_d(fl, nn, p, a.l1_px, d) * 100:.1f}' for d in (3, 5, 10, 15, 20, 30)]
            )
    n_s = len(all_f)
    with open(os.path.join(a.out, 'summary.md'), 'w') as fh:
        fh.write(
            f'# AF pulse scan 2026-10-17\n\nl1 = {a.l1_px} px, median window {MEDIAN_WIN}, max run {MAX_RUN}, min burst {MIN_FRAMES}, fd lag {FD_LAG}\n\n'
        )
        fh.write(
            f'files {n_files}, meta read+group+analyse {t_meta:.1f} s ({n_files / max(t_meta, 1e-9):.0f} files/s); preview pass {t_prev:.1f} s for {sum(len(g) for _, g in cand)} frames\n\n## Per source\n'
        )
        for s in per_src:
            fh.write(
                f"- {s['root']}: files {s['files']}, errors {s['errors']}, duplicates {s['dups']}, frames {s['frames']}, bursts {s['bursts']}, analysed {s['analysed']}, candidates (not overlapping) {s['candidates']}, overlapping the excluded set {s['overlap']}, other {s['status']}; meta read {s['read_s']:.1f} s ({s['files'] / max(s['read_s'], 1e-9):.0f} files/s)\n"
            )
        fh.write('\n## Thresholds (blur change of l1 px)\n\nsee thresholds.csv\n\n## Candidates\n\n')
        fh.write(
            '| rank | id | tier | n | iso | f | N | fd m | max px | pulse frames | motion | runs |\n|---|---|---|---|---|---|---|---|---|---|---|---|\n'
        )
        for s, _ in cand:
            fh.write(
                f"| {s['rank']} | {s['id']} | {s['tier']} | {s['n']} | {s['iso']:.0f} | {s['fl']:.0f} | {s['fnum']:.1f} | {s['fd_med_m']:.1f} | {s['max_good_px']:.1f} | {s['pulse_frames']} | {s['motion_class']} {s['motion']:.3f} | {s['runs']} |\n"
            )
    if a.pair_set:
        drop = {x for x in a.drop.split(',') if x}
        items = []
        for s, g in cand:
            if s['id'] in drop:
                continue
            fr = fr_by[s['id']]
            w0 = pick_window(fr, s['_good'])
            w1 = min(len(fr), w0 + WINDOW)
            items.append(
                dict(
                    id=f"afp-{s['id']}",
                    iso=int(s['iso']),
                    fl=int(s['fl']),
                    folder=s['folder'],
                    burst=s['burst'],
                    kind='af-pulse',
                    why=f"autofocus pulse: {s['pulse_frames']} frames off by >= {a.l1_px:g} px (max {s['max_good_px']:.1f} px) with in-focus frames on {'both sides' if s['tier'] == 'A' else 'one side'}; fd ~{s['fd_med_m']:.1f} m; window of {w1 - w0} frames",
                    n_burst=int(s['n']),
                    first=fr.file.iloc[w0],
                    last=fr.file.iloc[w1 - 1],
                    window=[int(w0), int(w1 - 1)],
                    frames=[
                        dict(
                            path=fr.path.iloc[i],
                            es_rel=round(float(fr.es_rel.iloc[i]), 3) if np.isfinite(fr.es_rel.iloc[i]) else None,
                        )
                        for i in range(w0, w1)
                    ],
                )
            )
        about = (
            f'Pair Rating set afpulse-2026-10-17: bursts in which the autofocus pulsed (focus distance off the subject trend by >= {a.l1_px:g} px of blur and back), '
            'found from maker-note metadata (scan_pulses.py), at most 12 frames per item. es_rel = central-crop top-2% Laplacian energy of the PRVW preview over its burst maximum '
            '(a cheap proxy, no label). Agent selection, not a user label.'
        )
        json.dump(dict(about=about, bursts=items), open(a.pair_set, 'w'), indent=1)
    print(
        f'files {n_files} in {t_meta:.1f} s ({n_files / max(t_meta, 1e-9):.0f} files/s); candidates {len(cand)}; preview pass {t_prev:.1f} s'
    )


if __name__ == '__main__':
    main()
