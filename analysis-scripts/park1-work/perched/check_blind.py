"""Verification of the perched blind material (FIELD-PARK1-PERCHED.md §2). Analyst-side: prints settings-level
balance tables, so its output (perched/check_blind.txt) must never go into park_blind2/.
Checks: folder content, metadata (exiftool), image sizes, text leaks, key integrity, pixel match of random images
against fresh crops of the keyed raws, list balance, randomness of order, sha256 of key and rater files.
Usage: python3 check_blind.py > check_blind.txt"""
import os as _os, sys as _sys
_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import glob, hashlib, json, os, re, subprocess, sys
import numpy as np, pandas as pd
from PIL import Image
sys.path.insert(0, f'{PATHS.RAWS}/park1-work/perched')
import build as Bd                                  # noqa: E402
from field import tjdec                             # noqa: E402
from core import af_bird                                      # noqa: E402

OUT, HERE = Bd.OUT, Bd.HERE


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def main():
    ok = True
    kb = pd.read_csv(HERE + 'key_bursts.csv')
    ki = pd.read_csv(HERE + 'key_images.csv')
    A = pd.read_csv(OUT + 'ASSIGNMENT.csv')
    # 1. folder content
    top = sorted(os.listdir(OUT))
    dirs = [d for d in top if os.path.isdir(OUT + d)]
    files = [d for d in top if not os.path.isdir(OUT + d)]
    print('top-level files:', files)
    extra = set(files) - {'ASSIGNMENT.csv', 'RATING-INSTRUCTIONS.md'}
    print('unexpected top-level files:', sorted(extra) or 'none')
    ok &= not extra
    print('burst folders:', len(dirs), ' == key ids:', set(dirs) == set(kb.id))
    ok &= set(dirs) == set(kb.id)
    bad = []
    for d in dirs:
        fs = sorted(os.listdir(OUT + d))
        want = sorted([f'{d}_wide.jpg'] + [f'{d}_i{k}.jpg' for k in range(1, 6)])
        if fs != want:
            bad.append((d, fs))
    print('folders with wrong content:', bad or 'none')
    ok &= not bad
    jpgs = sorted(glob.glob(OUT + '*/*.jpg'))
    print('images:', len(jpgs))
    # 2. metadata
    r = subprocess.run(['exiftool', '-json', '-G1', '-a', '-s', '-q'] + jpgs, capture_output=True, text=True)
    meta = json.loads(r.stdout)
    groups = {}
    for m in meta:
        for k in m:
            if ':' in k:
                g = k.split(':')[0]
                groups[g] = groups.get(g, 0) + 1
    print('exiftool groups over all images (tag count):', groups)
    allowed = {'System', 'File', 'JFIF', 'Composite', 'ExifTool'}
    print('groups outside', sorted(allowed), ':', sorted(set(groups) - allowed) or 'none')
    ok &= not (set(groups) - allowed)
    tags = sorted({k for m in meta for k in m if k.split(':')[0] in ('JFIF', 'File', 'Composite')})
    print('tags present:', tags)
    # 3. sizes
    sz = pd.Series({os.path.basename(p): Image.open(p).size for p in jpgs})
    crops = sz[~sz.index.str.endswith('_wide.jpg')]
    wides = sz[sz.index.str.endswith('_wide.jpg')]
    print('crop sizes:', crops.value_counts().to_dict(), ' wide sizes:', wides.value_counts().to_dict())
    mp = max(w * h for w, h in sz) / 1e6
    print(f'max megapixels {mp:.3f} (limit 1.15)')
    ok &= mp <= 1.15
    # 4. text leaks in rater files
    txt = open(OUT + 'ASSIGNMENT.csv').read() + open(OUT + 'RATING-INSTRUCTIONS.md').read()
    pats = {'setting': r'TS ?[-+]?\d|A/?D ?[-+]\d|AD[-+]\d', 'file name': r'R52_|EOSR5|\.CR3', 'time': r'\b1[3-6]:\d\d',
            'lens/iso': r'100-500|RF1\.4|ISO ?\d|f/\d', 'stage-1 ids': '|'.join(pd.read_csv(Bd.P + 'blind_key.csv').id)}
    for k, p in pats.items():
        hits = re.findall(p, txt)
        print(f'leak scan {k}: {hits[:5] or "none"}')
        ok &= not hits
    # 5. key integrity
    g = ki.groupby('id')
    print('key images:', len(ki), ' per id 5 and images 1-5:', all(sorted(v.image) == [1, 2, 3, 4, 5] for _, v in g))
    print('sampled frames per burst match the rule:',
          all(sorted(v.frame) == Bd.sample_idx(int(kb.set_index('id').n[i])) for i, v in g))
    print('box states:', ki.box_state.value_counts().to_dict(), ' crop rules:', ki.crop_rule.value_counts().to_dict())
    print('crop side:', ki.side.value_counts().to_dict())
    # image number vs time order: should be unrelated
    rho = ki.groupby('id').apply(lambda v: np.corrcoef(v.frame.rank(), v.image)[0, 1]).mean()
    print(f'mean within-burst corr(frame rank, image number) = {rho:+.3f} (random ~ 0)')
    # 6. pixel match
    rng = np.random.default_rng(1)
    rows = ki.iloc[rng.choice(len(ki), 8, replace=False)]
    for _, q in rows.iterrows():
        jpg = af_bird.read_cr3(os.path.join(Bd.BL.RAW, q.dir, q.file))[1]
        a = tjdec.decode(jpg, (q.x0, q.y0, q.x1, q.y1), scale=1, gray=True).astype(float)
        b = np.asarray(Image.open(OUT + f'{q.id}/{q.id}_i{q.image}.jpg').convert('L'), float)[Bd.LAB:]
        c = np.corrcoef(a.ravel(), b.ravel())[0, 1]
        # and against a wrong frame of the same burst (another sampled frame), to show the test discriminates
        o = ki[(ki.id == q.id) & (ki.frame != q.frame)].iloc[0]
        jpg2 = af_bird.read_cr3(os.path.join(Bd.BL.RAW, o.dir, o.file))[1]
        a2 = tjdec.decode(jpg2, (q.x0, q.y0, q.x1, q.y1), scale=1, gray=True).astype(float)
        c2 = np.corrcoef(a2.ravel(), b.ravel())[0, 1]
        print(f'pixel match {q.id} image {q.image} <- {q.dir}/{q.file}: r = {c:.4f}, mean |diff| = '
              f'{np.abs(a - b).mean():.2f} grey levels; same crop of frame {o.frame}: r = {c2:.4f}')
        ok &= c > 0.99
    # 7. lists
    kb2 = kb.set_index('id')
    A['set'] = A.id.map(kb2.set); A['run'] = A.id.map(kb2.run); A['block'] = A.id.map(kb2.block)
    A['tone'] = A.id.map(kb2.tone); A['B'] = A.id.map(kb2.B)
    A['band'] = pd.cut(A.id.map(kb2.fd_m), [0, 8, 16, 40, 1e4], labels=['<8', '8-16', '16-40', '>40'])
    print('\nper rater:'); print(A.groupby('rater').agg(bursts=('id', 'size'), images=('n_images', 'sum'),
                                                        calibration=('calibration', 'sum')).to_string())
    ok &= A.groupby('rater').n_images.sum().max() <= 220
    own = A[A.calibration == 0]
    print('non-calibration bursts in exactly one list:', own.id.value_counts().max() == 1 and own.id.nunique() == 118)
    print('calibration bursts in all 4 lists:', (A[A.calibration == 1].id.value_counts() == 4).all() and
          A[A.calibration == 1].id.nunique() == 6)
    print('calibration set:'); print(kb[kb.calibration == 1][['id', 'B', 'set', 'run', 'tone', 'species', 'fd_m', 'clutter']]
                                     .to_string(index=False))
    for c in ('set', 'run', 'block', 'tone', 'band'):
        print(f'\nnon-calibration bursts per rater x {c}:'); print(pd.crosstab(own.rater, own[c]).to_string())
    clash = (own.id.map(kb2.stage1_rater).str[1] == own.rater.str[1]).sum()
    print('\nbursts in Qk whose stage-1 rater was Rk:', int(clash))
    print('order vs time (Spearman of order with B) per list:',
          {r: round(float(v[['order', 'B']].corr('spearman').iloc[0, 1]), 3) for r, v in A.groupby('rater')})
    # 8. hashes
    print()
    for p in (HERE + 'key_bursts.csv', HERE + 'key_images.csv', OUT + 'ASSIGNMENT.csv', OUT + 'RATING-INSTRUCTIONS.md'):
        print('sha256', sha(p), p)
    print('secret seed stored only in key_bursts.csv:', kb.secret_seed.nunique() == 1)
    print('\nALL CHECKS PASSED' if ok else '\nSOME CHECK FAILED')


if __name__ == '__main__':
    main()
