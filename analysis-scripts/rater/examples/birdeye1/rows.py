# THROWAWAY research code (raterkit round birdeye1, 2026-10-11). Not runtime code.
"""Rows of round birdeye1: bird frames (COCO class 14 subject box) for a tap-the-eye ground-truth round.

  python examples/birdeye1/rows.py scan   OUT.csv  LABEL=FOLDER [...]    head metadata of every CR3 (read only)
  python examples/birdeye1/rows.py detect IN.csv   OUT.csv  [PER_BURST]  subject finder on a few frames per burst
  python examples/birdeye1/rows.py frames FRAMES.csv OUT.csv             the same from a ready frame list (bird job)
  python examples/birdeye1/rows.py select CANDS.csv OUT.csv [N]          stratified pick, cap 3 frames per burst
  python examples/birdeye1/rows.py build  SELECTED.csv [round.toml]      build the round folder (items.build)

The frame selection is the one of analysis-scripts/partstage/ps_*.py (notes/2026-10-11-part-stage-eval.md): the first AF box of
the maker notes is the search seed, `field.subject.find_subject(jpg, box, None, W, H)` gives the subject box, and a frame counts
as a bird when its class is 14. Needs the repository's field package (set PYTHONPATH to the repository, MAGPIE_MODELS and
MAGPIE_SHARPLIB as for the viewer). The CR3 folders are read only.

Strata (hidden): source (the folder), size (subject long side over the frame width, split at the median of the candidates:
small / large), tone (mean luma inside the subject mask, split at the median: dark / light), band (ISO band). Frames of earlier
rounds are left out through the exclusion registry (cfg exclusion = drop) when the round is built.
"""

import csv
import io
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))  # the raterkit package

SEED = 20261021  # candidate sampling and tie-breaking
CAP = 3  # frames per burst in the round
GAP_S = 2.0  # a new burst after this many seconds

SCAN_COLS = ['path', 'source', 'file', 'datetime', 'iso', 'W', 'H', 'orientation', 'box', 'burst']
DET_COLS = SCAN_COLS + ['sx0', 'sy0', 'sx1', 'sy1', 'conf', 'cls', 'tone', 'rel_size']


def _seconds(t):
    """seconds of an EXIF sub-second time stamp 'YYYY:MM:DD HH:MM:SS.ff+hh:mm' (nan when it does not parse)"""
    import datetime

    try:
        return datetime.datetime.strptime(t.replace('+', ' +').split(' +')[0], '%Y:%m:%d %H:%M:%S.%f').timestamp()
    except (ValueError, AttributeError):
        return float('nan')


def scan(out, folders):
    """OUT.csv: one row per CR3 of the folders with an AF box: identity, ISO, frame size, orientation, first AF box, burst"""
    from field import cr3, fastmeta, meta

    rows = []
    for lab in folders:
        src, d = lab.split('=', 1)  # source label = folder (labels keep the paths out of the tables)
        got = []
        for f in sorted(os.listdir(d)):
            if not f.lower().endswith('.cr3'):
                continue
            p = os.path.join(d, f)
            try:
                e, _ = fastmeta.get(None, f, cr3.read_head(p), extra=True, path=p)
                bx = meta.af_boxes(e)
            except Exception as ex:
                print('skip', f, str(ex)[:60])
                continue
            if not bx:
                continue
            got.append(dict(path=p, source=src, file=f, datetime=str(e.get('SubSecDateTimeOriginal') or ''),
                            iso=int(e.get('ISO') or 0), W=int(e['AFImageWidth']), H=int(e['AFImageHeight']),
                            orientation=str(e.get('Orientation') or ''),
                            box=','.join(str(int(round(v))) for v in bx[0])))  # fmt: skip
        got.sort(key=lambda r: (_seconds(r['datetime']), r['file']))
        k, last = 0, None
        for r in got:  # bursts: one folder, no gap above GAP_S
            t = _seconds(r['datetime'])
            if last is not None and not (t - last <= GAP_S):
                k += 1
            last = t
            r['burst'] = '%s-b%d' % (src, k)
        rows += got
        print(src, len(got), 'frames,', k + 1 if got else 0, 'bursts', flush=True)
    _write(out, SCAN_COLS, rows)


def _write(path, cols, rows):
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, cols, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def _read(path):
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def tone_of(jpg, box, mask, W):
    """mean luma (0..255) of the subject's own pixels: the JPEG at 1/8 scale, the mask resized to the subject box"""
    from PIL import Image

    im = Image.open(io.BytesIO(jpg))
    im.draft('RGB', (im.width // 8, im.height // 8))
    sc = im.width / W
    g = np.asarray(im.convert('L'), float)
    x0, y0, x1, y1 = [int(round(v * sc)) for v in box]
    sub = g[y0:y1, x0:x1]
    if sub.size == 0:
        return float('nan')
    if mask is None:
        return float(sub.mean())
    m = np.asarray(Image.fromarray(np.asarray(mask, np.uint8) * 255).resize((sub.shape[1], sub.shape[0]))) > 127
    return float(sub[m].mean()) if m.any() else float(sub.mean())


def detect(inp, out, per_burst=5):
    """OUT.csv: the frames of IN.csv (a sample of per_burst per burst) that have a subject, with the subject box (sx0..sy1), conf,
    class (any class; select keeps 14), tone and rel_size; frames of earlier rounds are skipped through the registry"""
    from field import cr3, subject

    from raterkit import exclude

    reg = exclude.Registry()
    rng = np.random.default_rng(SEED)
    rows = [r for r in _read(inp) if reg.is_new((r['file'], r['datetime']))]
    by = {}
    for r in rows:
        by.setdefault(r['burst'], []).append(r)
    cand = []
    for b in sorted(by):
        rs = by[b]
        cand += [rs[j] for j in sorted(rng.permutation(len(rs))[:per_burst])]
    print('registry-new frames', len(rows), 'bursts', len(by), 'candidates', len(cand), flush=True)
    done = []
    for n, r in enumerate(cand):
        try:
            _, jpg = cr3.read_cr3(r['path'])
            W, H = int(r['W']), int(r['H'])
            box = tuple(float(v) for v in r['box'].split(','))
            s = subject.find_subject(jpg, box, None, W, H)
        except Exception as ex:
            print('skip', r['file'], str(ex)[:60])
            continue
        if s is None or s['cls'] != 14:
            continue
        x0, y0, x1, y1 = s['box']
        done.append(dict(r, sx0=x0, sy0=y0, sx1=x1, sy1=y1, conf='%.3f' % s['conf'], cls=s['cls'],
                         tone='%.1f' % tone_of(jpg, s['box'], s['mask'], W),
                         rel_size='%.4f' % (max(x1 - x0, y1 - y0) / W)))  # fmt: skip
        if n % 50 == 0:
            print(n, '/', len(cand), 'birds', len(done), flush=True)
    _write(out, DET_COLS, done)
    print('birds', len(done), 'of', len(cand), 'candidates ->', out)


def from_frames(inp, out):
    """OUT.csv (a detect() CSV) from the frame list of the parallel bird job (columns file = CR3 path, datetime, source, sx0..sy1
    subject box, iso, long_px, W, H, orientation): bursts from the time stamps (GAP_S), tone = mean luma inside the subject box"""
    from field import cr3

    rows = _read(inp)
    for r in rows:
        r['path'], r['file'] = r['file'], os.path.basename(r['file'])
        r['box'] = ','.join(str(int(float(r[k]))) for k in ('sx0', 'sy0', 'sx1', 'sy1'))
        for k in ('sx0', 'sy0', 'sx1', 'sy1'):
            r[k] = int(float(r[k]))
        r['conf'], r['cls'] = '', 14
        r['rel_size'] = '%.4f' % (float(r['long_px']) / int(r['W']))
        r['t'] = _seconds(r['datetime'])
    rows.sort(key=lambda r: (r['source'], r['t'], r['file']))
    k, last, src = 0, None, None
    for r in rows:
        if r['source'] != src or not (r['t'] - last <= GAP_S):
            k += 1 if src is not None else 0
        src, last = r['source'], r['t']
        r['burst'] = '%s-b%d' % (src, k)
    for r in rows:
        _, jpg = cr3.read_cr3(r['path'])
        r['tone'] = '%.1f' % tone_of(jpg, (r['sx0'], r['sy0'], r['sx1'], r['sy1']), None, int(r['W']))
    _write(out, DET_COLS, rows)
    print('frames', len(rows), 'bursts', len({r['burst'] for r in rows}), '->', out)


def select(inp, out, n=150):
    """OUT.csv: n frames of IN.csv balanced over source x size x tone (size, tone: split at the candidates' median), at most CAP
    per burst, the cells filled round-robin in a seeded random order; the stratum columns are added"""
    rows = _read(inp)
    rng = np.random.default_rng(SEED)
    size = np.array([float(r['rel_size']) for r in rows])
    tone = np.array([float(r['tone']) for r in rows])
    ms, mt = float(np.median(size)), float(np.nanmedian(tone))
    print('median rel_size %.4f, median tone %.1f' % (ms, mt))
    cells = {}
    for r, s, t in zip(rows, size, tone):
        r['size'] = 'large' if s >= ms else 'small'
        r['tone'] = '%.1f' % t
        r['tone_class'] = 'dark' if t < mt else 'light'
        cells.setdefault((r['source'], r['size'], r['tone_class']), []).append(r)
    queues = {k: [v[j] for j in rng.permutation(len(v))] for k, v in cells.items()}
    keys = sorted(queues)
    used, chosen = {}, []
    while len(chosen) < n and any(queues.values()):
        for k in keys:
            while queues[k]:
                r = queues[k].pop(0)
                if used.get(r['burst'], 0) < CAP:
                    used[r['burst']] = used.get(r['burst'], 0) + 1
                    chosen.append(r)
                    break
            if len(chosen) >= n:
                break
    for r in chosen:
        r['band'] = 'lt1600' if int(r['iso']) < 1600 else '1600-5000' if int(r['iso']) < 6400 else 'ge6400'
    cols = DET_COLS + ['size', 'tone_class', 'band']
    _write(out, cols, chosen)
    print(
        'selected',
        len(chosen),
        'cells',
        {k: sum(1 for r in chosen if (r['source'], r['size'], r['tone_class']) == k) for k in keys},
    )


def load_rows(path):
    """rows (dicts for raterkit.items.build) of a select() CSV: box = the subject box, strata = source, size, tone class, ISO"""
    out = []
    for r in _read(path):
        out.append(dict(
            source=r['path'], file=r['file'], datetime=r['datetime'], burst=r['burst'], orientation=r['orientation'],
            box=(int(r['sx0']), int(r['sy0']), int(r['sx1']), int(r['sy1'])),
            strata=dict(src=r['source'], size=r['size'], tone=r['tone_class'], luma=r['tone'], iso=int(r['iso']),
                        rel_size=r['rel_size'], conf=r['conf']),
        ))  # fmt: skip
    return out


def build(sel, toml):
    """build the round of the config toml (into <scratch>/raterkit/<name>) from the select() CSV sel"""
    from raterkit import config, items

    cfg = config.load(toml)
    print(items.build(load_rows(sel), cfg, force=True))


if __name__ == '__main__':
    a = sys.argv
    if a[1] == 'scan':
        scan(a[2], a[3:])
    elif a[1] == 'detect':
        detect(a[2], a[3], int(a[4]) if len(a) > 4 else 5)
    elif a[1] == 'frames':
        from_frames(a[2], a[3])
    elif a[1] == 'select':
        select(a[2], a[3], int(a[4]) if len(a) > 4 else 150)
    elif a[1] == 'build':
        build(a[2], a[3] if len(a) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'round.toml'))
    else:
        raise SystemExit(__doc__)
