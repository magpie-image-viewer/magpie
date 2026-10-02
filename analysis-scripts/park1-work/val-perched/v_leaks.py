"""Leak paths in park_blind2/ (read-only): unexpected files, mtimes, inode order vs capture order, file size vs
box state / sharpness-relevant groups, pass-B b-number / inode / size / ASSIGNMENT_B order vs rescue-control."""

import os, subprocess
from vcommon import *

P2 = f'{W}/park_blind2'
allf = []
for root, ds, fs in os.walk(P2):
    for f in fs:
        allf.append(os.path.join(root, f))
ext = Counter(os.path.splitext(f)[1] for f in allf)
print('files', len(allf), dict(ext))
odd = [
    os.path.relpath(f, P2)
    for f in allf
    if not (
        f.endswith('.jpg')
        or os.path.basename(f) in ('ASSIGNMENT.csv', 'RATING-INSTRUCTIONS.md', 'ASSIGNMENT_B.csv')
        or 'ratings_Q' in f
    )
]
print(
    'unexpected files',
    odd,
    ' dirs',
    sorted({os.path.relpath(r, P2) for r, d, f in os.walk(P2)} - set(KB) - {'.', 'passB'}),
)
jp = [f for f in allf if f.endswith('.jpg')]
mt = Counter(int(os.stat(f).st_mtime) for f in jp)
print('distinct jpg mtimes', len(mt))
# pass-A images: inode vs capture order (B, frame)
rows = []
for (i, im), k in KI.items():
    f = f'{P2}/{i}/{i}_i{im}.jpg'
    st = os.stat(f)
    rows.append((int(KB[i]['B']), int(k['frame']), st.st_ino, st.st_size, k['box_state'], i))
Bv = np.array([r[0] for r in rows])
ino = np.array([r[2] for r in rows])
sz = np.array([r[3] for r in rows])
bs = np.array([r[4] for r in rows])
print(f'inode vs B Spearman {spearman(ino, Bv):+.3f}; size vs B {spearman(sz, Bv):+.3f}')
# within-burst: inode rank vs frame rank
wb = []
for i in KB:
    rr = sorted([r for r in rows if r[5] == i], key=lambda r: r[1])
    wb.append(spearman([r[1] for r in rr], [r[2] for r in rr]))
print(f'within-burst inode vs frame Spearman mean {np.nanmean(wb):+.3f}')
# image number vs frame rank
imn = [
    spearman(
        [int(k['frame']) for (i2, im), k in KI.items() if i2 == i], [int(im) for (i2, im), k in KI.items() if i2 == i]
    )
    for i in KB
]
print(f'within-burst image number vs frame Spearman mean {np.nanmean(imn):+.3f}')
for s in ('head', 'body', 'none'):
    print(f'  size {s}: median {np.median(sz[bs == s]) / 1e3:.0f} kB n {(bs == s).sum()}')
# size vs sharpness (does JPEG size carry the outcome? relevant only if raters looked at sizes)
im_sharp = image_share([r for r in A])
x = []
yv = []
for (i, im), v in im_sharp.items():
    x.append(os.stat(f'{P2}/{i}/{i}_i{im}.jpg').st_size)
    yv.append(v)
print(f'size vs sharp (image-level) Spearman {spearman(x, yv):+.3f} n {len(x)}')
# pass B
pb = []
for (i, im), k in KP.items():
    f = f'{P2}/passB/{i}_{im}.jpg'
    st = os.stat(f)
    pb.append((k['kind'] == 'rescue', int(im[1:]), st.st_ino, st.st_size))
kind = np.array([p[0] for p in pb], int)
print(
    f'pass B: kind vs b-number Spearman {spearman(kind, [p[1] for p in pb]):+.3f}; vs inode {spearman(kind, [p[2] for p in pb]):+.3f}; '
    f'vs size {spearman(kind, [p[3] for p in pb]):+.3f}; size median rescue/control {np.median([p[3] for p in pb if p[0]]) / 1e3:.0f}/{np.median([p[3] for p in pb if not p[0]]) / 1e3:.0f} kB'
)
ab = rd(f'{P2}/passB/ASSIGNMENT_B.csv')
ordk = [(int(r['order']), KP[(r['id'], r['image'])]['kind'] == 'rescue') for r in ab]
print(f'ASSIGNMENT_B order vs kind Spearman {spearman([o for o, _ in ordk], [k for _, k in ordk]):+.3f}')
# per burst in ASSIGNMENT_B: does b1 tend to be rescue?
print(
    'b1 is rescue share',
    np.mean([KP[(r["id"], r["image"])]["kind"] == "rescue" for r in ab if r['image'] == 'b1']),
    'n',
    sum(r['image'] == 'b1' for r in ab),
)
# exiftool metadata groups
out = subprocess.run(['exiftool', '-G1', '-a', '-s', '-r', '-ext', 'jpg', P2], capture_output=True, text=True).stdout
grp = Counter(l.split(']')[0].strip('[') for l in out.splitlines() if l.startswith('['))
print('exiftool groups:', dict(grp))
