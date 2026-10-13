# PROTOTYPE, not runtime code.
# R2 (eagle 2026-10-13): inventory of the Servo AF settings across the shoots, and what they are confounded with.
# Reads only the CR3 metadata (field/fastmeta, crxfast reader; files opened read only).
#
# Usage:
#   source <repo>/../magpie-data/agent-env.sh
#   $MAGPIE_PY notes/eagle/proto/2026-10-13-r2-af-inventory.py --root $MAGPIE_RAWS/shoots --out <scratch dir>
#       [--rated <r2-pulse out>/bursts.csv]
# Outputs: inventory_frames.csv (one row per file), inventory.txt (the tables below).
import argparse
import csv
import os
import sys
from collections import Counter, defaultdict

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
from field import fastmeta, meta  # noqa: E402

TAGS = (
    'SubSecDateTimeOriginal',
    'Model',
    'LensModel',
    'FocalLength',
    'FNumber',
    'ISO',
    'ExposureTime',
    'MeasuredEV',
    'ServoAFCharacteristics',
    'CaseAutoSetting',
    'AFTrackingSensitivity',
    'AFAccelDecelTracking',
    'AIServoFirstImage',
    'AIServoSecondImage',
    'InitialAFPointInServo',
    'SubjectSwitching',
    'ShutterMode',
    'AFAreaMode',
    'SubjectToDetect',
    'EyeDetection',
    'WholeAreaTracking',
    'ContinuousDrive',
    'FocusMode',
    'ActionPriority',
    'AFSamplingRate',
    'BlackoutFreeShooting',
    'ImageStabilizationMode',
    'AFDetectedSubject',
    'BurstShotNumber',
    'Quality',
)
SETTINGS = (
    'ServoAFCharacteristics',
    'AFTrackingSensitivity',
    'AFAccelDecelTracking',
    'AIServoFirstImage',
    'AIServoSecondImage',
    'InitialAFPointInServo',
    'SubjectSwitching',
    'ShutterMode',
    'AFAreaMode',
    'SubjectToDetect',
    'EyeDetection',
    'WholeAreaTracking',
    'ContinuousDrive',
    'FocusMode',
    'ActionPriority',
    'AFSamplingRate',
    'BlackoutFreeShooting',
)


def iso_band(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return '?'
    return '<1600' if v < 1600 else ('1600-5000' if v < 6400 else '>=6400')


def ts(s):
    if not s:
        return None
    d, t = s.split(' ')
    for sep in ('+', '-'):
        t = t.split(sep)[0]
    h, m, sec = t.split(':')
    return d, int(h) * 3600 + int(m) * 60 + float(sec)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--rated', default='')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rows = []
    for dp, _dn, fn in os.walk(a.root):
        for f in sorted(fn):
            if not f.upper().endswith('.CR3'):
                continue
            p = os.path.join(dp, f)
            try:
                e = fastmeta.meta(b'', extra=True, path=p)
            except Exception as ex:  # noqa: BLE001
                rows.append(dict(path=p, error=repr(ex)))
                continue
            r = {k: e.get(k) for k in TAGS}
            r['path'] = p
            r['shoot'] = os.path.relpath(p, a.root).split(os.sep)[0]
            r['servo'] = meta.servo_label(e) if e.get('ServoAFCharacteristics') else '?'
            r['iso_band'] = iso_band(e.get('ISO'))
            rows.append(r)
    ok = [r for r in rows if 'error' not in r]
    print('files', len(rows), 'errors', len(rows) - len(ok))
    # bursts: per folder in time order, a new burst when BurstShotNumber does not increase or the step > 1.5 s
    by_dir = defaultdict(list)
    for r in ok:
        by_dir[os.path.dirname(r['path'])].append(r)
    nb = 0
    for d, rs in by_dir.items():
        rs.sort(key=lambda r: (ts(r['SubSecDateTimeOriginal']) or ('', 0), r['path']))
        prev = None
        for r in rs:
            t = ts(r['SubSecDateTimeOriginal'])
            new = prev is None
            if not new:
                tp = ts(prev['SubSecDateTimeOriginal'])
                new = (
                    t is None
                    or tp is None
                    or t[0] != tp[0]
                    or t[1] - tp[1] > 1.5
                    or (r.get('BurstShotNumber') or 0) <= (prev.get('BurstShotNumber') or 0)
                )
            nb += new
            r['burst'] = nb
            r['hour'] = f'{t[0]} {int(t[1] // 3600):02d}h' if t else '?'
            prev = r
    keys = list(ok[0].keys())
    with open(os.path.join(a.out, 'inventory_frames.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=keys, extrasaction='ignore')
        w.writeheader()
        w.writerows(ok)

    L = []

    def table(title, key_fn, unit='bursts'):
        L.append(f'\n== {title}')
        c = Counter()
        seen = set()
        for r in ok:
            k = key_fn(r)
            if unit == 'bursts':
                if (k, r['burst']) in seen:
                    continue
                seen.add((k, r['burst']))
            c[k] += 1
        for k, v in sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0]))):
            L.append(f'   {v:5d}  {k}')

    L.append(f'files {len(ok)}, bursts {nb} (frames per shoot: {dict(Counter(r["shoot"] for r in ok))})')
    # which settings vary at all
    L.append('\n== settings: distinct values (frames)')
    for k in SETTINGS:
        c = Counter(str(r.get(k)) for r in ok)
        L.append(f'   {k}: {dict(c)}')
    table('shoot x servo (bursts)', lambda r: (r['shoot'], r['servo']))
    table(
        'shoot x servo x first/second image (bursts)',
        lambda r: (r['shoot'], r['servo'], r['AIServoFirstImage'], r['AIServoSecondImage']),
    )
    table('servo x lens (bursts)', lambda r: (r['servo'], r['LensModel']))
    table('servo x AF area (bursts)', lambda r: (r['servo'], r['AFAreaMode']))
    table('servo x ISO band (bursts)', lambda r: (r['servo'], r['iso_band']))
    table(
        'servo x detected subject (bursts, first frame label per burst)', lambda r: (r['servo'], r['AFDetectedSubject'])
    )
    table('servo x day hour (bursts)', lambda r: (r['servo'], r['hour']))
    table('servo x shutter x drive (bursts)', lambda r: (r['servo'], r['ShutterMode'], r['ContinuousDrive']))
    table(
        'servo x subject switching x initial point (bursts)',
        lambda r: (r['servo'], r['SubjectSwitching'], r['InitialAFPointInServo']),
    )
    if a.rated and os.path.exists(a.rated):
        rb = list(csv.DictReader(open(a.rated)))
        L.append('\n== rated items (Pair Rating set): servo x area x lens x ISO, class (sig rule, confirmed)')
        for r in rb:
            L.append(
                f"   #{r['item']:>2} {r['id']:20s} {r['servo']:10s} {r['area']:22s} {r['lens'][:30]:30s} ISO {r['iso']:>5}"
                f" {r['status'][:14]:14s} {r['cls_confirmed']}"
            )
        c = defaultdict(Counter)
        for r in rb:
            if r['status'] == 'ok' and r['cls_confirmed'] not in ('-', ''):
                c[r['servo']][r['cls_confirmed']] += 1
        L.append('\n== rated items: class counts by servo (status ok only)')
        for k, v in c.items():
            L.append(f'   {k}: {dict(v)}')
    txt = '\n'.join(L)
    print(txt)
    open(os.path.join(a.out, 'inventory.txt'), 'w').write(txt + '\n')


if __name__ == '__main__':
    main()
