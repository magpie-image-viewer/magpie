"""Verify the park_blind3 re-rating material (FIELD-SHARPNESS-GT.md, task 3). Analyst-side; output stays in sharp_audit/.
Checks: folder content (only <ID>.jpg, <ID>_context.jpg, INSTRUCTIONS.md, ASSIGNMENT.csv), no key / file name / burst
text in the folder, JPEG metadata (exiftool: only File/JFIF/Composite groups), sizes (rated image 1024 x 1044 <= 1.15 MP),
constant mtimes, key integrity, pixel match of every rated image against a fresh 1:1 crop of the keyed raw (Pearson r),
sha256 of key and assignment.
Usage: python3 rerate_check.py > rerate_check.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import hashlib, json, os, re, subprocess, sys

os.environ.setdefault('PYTHONDONTWRITEBYTECODE', '1')
sys.dont_write_bytecode = True
import numpy as np, pandas as pd
from PIL import Image

sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.RAWS}/park1-work/park/an')
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402
import blind as BL  # noqa: E402

OUT = f'{PATHS.RAWS}/park1-work/park_blind3/'
KEY = f'{PATHS.RAWS}/park1-blindkey/ref_rerate_key.csv'


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def main():
    ok = True
    k = pd.read_csv(KEY, dtype={'id': str})
    A = pd.read_csv(OUT + 'ASSIGNMENT.csv', dtype={'id': str})
    names = sorted(os.listdir(OUT))
    want = {f'{i}.jpg' for i in k.id} | {f'{i}_context.jpg' for i in k.id} | {'INSTRUCTIONS.md', 'ASSIGNMENT.csv'}
    extra, miss = set(names) - want, want - set(names)
    print(f'folder: {len(names)} entries; unexpected {sorted(extra)}; missing {sorted(miss)}')
    ok &= not extra and not miss
    print('subfolders:', [n for n in names if os.path.isdir(OUT + n)])
    print('ASSIGNMENT columns:', list(A.columns), '| rows', len(A), '| per rater', A.rater.value_counts().to_dict())
    ok &= list(A.columns) == ['rater', 'order', 'id'] and set(A.id) == set(k.id)
    ords = {r: tuple(g.sort_values('order').id) for r, g in A.groupby('rater')}
    full = all(sorted(v) == sorted(k.id) and len(v) == len(k) for v in ords.values())
    distinct = len(set(ords.values())) == len(ords)
    pos = pd.DataFrame({r: pd.Series(range(len(v)), index=list(v)) for r, v in ords.items()})
    print(
        f'ASSIGNMENT: every rater has all {len(k)} items once: {full}; orders pairwise different: {distinct}; '
        f'Spearman r of positions between raters: {pos.corr(method="spearman").where(~np.eye(len(ords), dtype=bool)).stack().round(3).tolist()}'
    )
    ok &= full and distinct
    old = f'{PATHS.SCRATCH}/old_rerate_ids.csv'
    if os.path.exists(old):
        reused = set(pd.read_csv(old, dtype=str).id) & set(k.id)
        print('IDs reused from the first (discarded) build:', len(reused))
        ok &= not reused
    print(
        'INSTRUCTIONS names the rating files ratings_T1/T2/T3.csv:',
        all(f'ratings_{r}.csv' in open(OUT + 'INSTRUCTIONS.md').read() for r in ords),
    )
    txt = open(OUT + 'INSTRUCTIONS.md').read() + open(OUT + 'ASSIGNMENT.csv').read()
    leaks = [
        p
        for p in ['R52_', '100EOSR5', '101EOSR5', 'ref_esrel', 'control', 'TS-2', 'TS+2', 'AD+', 'iso_band']
        if p in txt
    ]
    leaks += [f for f in k.file if f in txt]
    print('text leaks in INSTRUCTIONS/ASSIGNMENT:', leaks)
    ok &= not leaks
    mt = {os.stat(OUT + n).st_mtime for n in names} | {os.stat(OUT).st_mtime}
    print('distinct mtimes (folder + files):', sorted(mt))
    ok &= len(mt) == 1
    js = [OUT + n for n in names if n.endswith('.jpg')]
    ex = json.loads(subprocess.run(['exiftool', '-j', '-a', '-G1', *js], capture_output=True, text=True).stdout)
    groups = set()
    for e in ex:
        groups |= {key.split(':')[0] for key in e if ':' in key}
    print('exiftool groups over all JPEGs:', sorted(groups))
    ok &= groups <= {'System', 'File', 'JFIF', 'Composite', 'ExifTool'}
    sz = {}
    for n in names:
        if n.endswith('.jpg'):
            sz.setdefault('context' if 'context' in n else 'rated', set()).add(Image.open(OUT + n).size)
    print('sizes:', {a: sorted(b) for a, b in sz.items()}, '| rated MP', 1024 * 1044 / 1e6)
    ok &= sz['rated'] == {(1024, 1044)}
    rs = []
    for r in k.itertuples():
        jpg = af_bird.read_cr3(os.path.join(BL.RAW, r.dir, r.file))[1]
        a = tjdec.decode_gray(jpg, (r.x0, r.y0, r.x1, r.y1)).astype(float)
        b = np.asarray(Image.open(OUT + f'{r.id}.jpg').convert('L'), float)[20:]
        rs.append(np.corrcoef(a.ravel(), b.ravel())[0, 1])
    rs = np.array(rs)
    print(
        f'pixel check (all {len(rs)} rated images vs fresh raw crops at the keyed rect): r min {rs.min():.4f}, '
        f'median {np.median(rs):.4f}'
    )
    ok &= rs.min() > 0.99
    # shuffled check: wrong key rows must not match
    rng = np.random.default_rng(1)
    p = rng.permutation(len(k))
    rw = []
    for i in range(10):
        r, q = k.iloc[i], k.iloc[p[i]] if p[i] != i else k.iloc[(i + 1) % len(k)]
        jpg = af_bird.read_cr3(os.path.join(BL.RAW, q.dir, q.file))[1]
        a = tjdec.decode_gray(jpg, (q.x0, q.y0, q.x1, q.y1)).astype(float)
        b = np.asarray(Image.open(OUT + f'{r.id}.jpg').convert('L'), float)[20:]
        rw.append(np.corrcoef(a.ravel(), b.ravel())[0, 1])
    print(f'negative control (10 mismatched key rows): r max {max(rw):.3f}')
    print(
        'key: rows',
        len(k),
        'unique ids',
        k.id.nunique(),
        'kinds',
        k.kind.value_counts().to_dict(),
        'unique frames',
        k.drop_duplicates(['dir', 'file']).shape[0],
    )
    ok &= len(k) == 97 and k.id.nunique() == 97
    print('sha256 key', sha(KEY))
    print('sha256 ASSIGNMENT', sha(OUT + 'ASSIGNMENT.csv'))
    print('sha256 INSTRUCTIONS', sha(OUT + 'INSTRUCTIONS.md'))
    print('ALL CHECKS PASS' if ok else 'CHECK FAILED')


if __name__ == '__main__':
    main()
