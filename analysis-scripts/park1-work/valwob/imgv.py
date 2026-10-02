"""Claim 4 image test (validator's own metric). Sample (bird-sim2 batches 10-14, box on, strip ok, flight):
  pre3/pre2/pre1/onset : flight-sequence positions a-3..a of every F1/F2 episode (the stills in which a moire trigger would
                         have to be, given ~1-2 stills of AF latency)
  ctl                  : random box-on strip-ok flight stills >= 8 positions away from any episode (same batches)
  perch                : random perched stills (sanity: in focus, strong grid)
Metric at the AF box centre (128 px patch of the full-size JPEG): monitor pixel-grid peak in the 2-D power spectrum at the
aliased reciprocal-lattice vectors predicted by the homography (2560 monitor px across the canvas), as log10(peak / median
power of the same-radius ring) = grid_snr; also grid amplitude over mean luminance; chroma high-pass RMS over mean luminance.
python3 imgv.py sample   -> img_sample.csv ;  python3 imgv.py run -j 4 -> img_metrics.pkl"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, io, json

sys.path.insert(0, '.')
sys.path.insert(0, PATHS.REPO)
from vlib import *

MON = 2560
P = 128


def sample():
    S = pd.read_pickle('S.pkl')
    E = pd.read_pickle('ep.pkl')
    FL = pd.read_pickle('fl.pkl')
    rng = np.random.default_rng(2026)
    F = FL[FL.batch.isin(SIM2)]
    rows = []
    near = set()
    by = {tk: h.reset_index(drop=True) for tk, h in F.groupby('tk')}
    for r in E[E.batch.isin(SIM2)].itertuples():
        h = by[r.tk]
        for j in range(max(0, r.a - 8), min(len(h), r.c + 9)):
            near.add((r.batch, h.file[j]))
        for off, lab in ((-3, 'pre3'), (-2, 'pre2'), (-1, 'pre1'), (0, 'onset')):
            j = r.a + off
            if 0 <= j < len(h) and h.use[j]:
                rows.append(dict(batch=r.batch, file=h.file[j], why=lab, kind=r.kind, tk=r.tk))
    cases = pd.DataFrame(rows)
    pool = F[F.use & ~pd.Series([(b, f) in near for b, f in zip(F.batch, F.file)], index=F.index)]
    n_ctl = 1100
    w = cases.groupby('batch').size() / len(cases)
    ctl = pd.concat(
        [pool[pool.batch == b].sample(int(round(n_ctl * w[b])), random_state=int(rng.integers(1e9))) for b in w.index]
    )
    ctl = pd.DataFrame(dict(batch=ctl.batch, file=ctl.file, why='ctl', kind='', tk=ctl.tk))
    pe = S[S.perch & S.on & S.zf.notna() & S.batch.isin(SIM2)].sample(80, random_state=5)
    pe = pd.DataFrame(dict(batch=pe.batch, file=pe.file, why='perch', kind='', tk=pe.tk))
    D = pd.concat([cases, ctl, pe], ignore_index=True)
    D.to_csv('img_sample.csv', index=False)
    print(D.why.value_counts().to_dict(), 'unique', len(D.drop_duplicates(['batch', 'file'])))


def geometry(pairs):
    out = {}
    need = {}
    for b, f in pairs:
        need.setdefault(b, set()).add(f)
    for b, fs in need.items():
        cr = json.load(open(R + 'cr3/' + b + '/' + CSV[b].replace('_frames.csv', '_cache.json')))
        for v in cr.values():
            if v.get('file') in fs:
                out[(b, v['file'])] = dict(H=v['_H'], aspect=v['_aspect'], boxes=v.get('_boxes'))
    return out


def hann2(n):
    w = np.hanning(n)
    return np.outer(w, w)


WIN = hann2(P)
fr = np.fft.fftshift(np.fft.fftfreq(P))
FX, FY = np.meshgrid(fr, fr)
FR = np.hypot(FX, FY)


def gblur_fft(a, s):
    ky = np.fft.fftfreq(a.shape[0])[:, None]
    kx = np.fft.fftfreq(a.shape[1])[None, :]
    g = np.exp(-2 * (np.pi * s) ** 2 * (kx**2 + ky**2))
    return np.real(np.fft.ifft2(np.fft.fft2(a) * g))


def metrics_at(full, Hm, aspect, cx, cy):
    from core import af_bird

    x0, y0 = int(round(cx - P / 2)), int(round(cy - P / 2))
    if x0 < 0 or y0 < 0 or x0 + P > full.shape[1] or y0 + P > full.shape[0]:
        return {}
    a = full[y0 : y0 + P, x0 : x0 + P].astype(float)
    Y = a @ np.array([0.299, 0.587, 0.114])
    m = Y.mean()
    Hinv = np.linalg.inv(Hm)
    u, v = af_bird.apply(Hinv, [(cx, cy)])[0]
    p0 = af_bird.apply(Hm, [(u, v)])[0]
    a1 = af_bird.apply(Hm, [(u + 1 / MON, v)])[0] - p0
    a2 = af_bird.apply(Hm, [(u, v + aspect / MON)])[0] - p0
    A = np.c_[a1, a2]
    B = np.linalg.inv(A).T  # columns = reciprocal vectors (cycles / image px)
    Fs = np.fft.fftshift(np.fft.fft2((Y - m) * WIN))
    Pw = np.abs(Fs) ** 2
    res = dict(u=u, v=v, pitch1=np.hypot(*a1), pitch2=np.hypot(*a2), meanY=m)
    peaks = []
    for i in range(2):
        f = B[:, i]
        fa = f - np.round(f)
        peaks.append(fa)
    for i, fa in enumerate(peaks):
        r = np.hypot(*fa)
        if r < 0.04:
            res[f'snr{i + 1}'] = np.nan
            res[f'amp{i + 1}'] = np.nan
            continue
        ix, iy = int(round(fa[0] * P)) + P // 2, int(round(fa[1] * P)) + P // 2
        ix, iy = np.clip(ix, 1, P - 2), np.clip(iy, 1, P - 2)
        pk = max(Pw[iy - 1 : iy + 2, ix - 1 : ix + 2].max(), Pw[P - iy - 1 : P - iy + 2, P - ix - 1 : P - ix + 2].max())
        ring = np.abs(FR - r) <= 0.03
        for q in peaks:
            for s in (1, -1):
                ring &= np.hypot(FX - s * q[0], FY - s * q[1]) > 0.03
        bg = np.median(Pw[ring]) if ring.sum() > 10 else np.nan
        res[f'snr{i + 1}'] = np.log10(pk / bg) if bg > 0 else np.nan
        res[f'amp{i + 1}'] = np.sqrt(pk) / (WIN.sum() * max(m, 1))
        res[f'fal{i + 1}'] = r
    cb = a[..., 2] - Y
    cr_ = a[..., 0] - Y
    hp = lambda c: c - gblur_fft(c, 3.0)
    res['chroma'] = np.sqrt((hp(cb) ** 2 + hp(cr_) ** 2).mean()) / max(m, 1)
    lap = 4 * Y[1:-1, 1:-1] - Y[:-2, 1:-1] - Y[2:, 1:-1] - Y[1:-1, :-2] - Y[1:-1, 2:]
    res['lap'] = np.sqrt((lap**2).mean()) / max(m, 1)
    return res


def one(job):
    b, f, g = job
    from core import af_bird
    from PIL import Image

    try:
        _, jpg = af_bird.read_cr3(SSD + b + '/' + f)
        full = np.asarray(Image.open(io.BytesIO(jpg)).convert('RGB'))
        Hm = np.array(g['H'])
        boxes = g['boxes'] or []
        out = dict(batch=b, file=f)
        if len(boxes) == 1:
            x0, y0, x1, y1 = boxes[0]
            for k, v in metrics_at(full, Hm, g['aspect'], (x0 + x1) / 2, (y0 + y1) / 2).items():
                out['box_' + k] = v
        return out
    except Exception as ex:
        return dict(batch=b, file=f, error=repr(ex))


if __name__ == '__main__':
    if sys.argv[1] == 'sample':
        sample()
    else:
        from concurrent.futures import ProcessPoolExecutor

        nj = int(sys.argv[sys.argv.index('-j') + 1]) if '-j' in sys.argv else 4
        D = pd.read_csv(sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].endswith('.csv') else 'img_sample.csv')
        pairs = list(dict.fromkeys(zip(D.batch, D.file)))
        G = geometry(pairs)
        jobs = [(b, f, G[(b, f)]) for b, f in pairs if (b, f) in G]
        print('jobs', len(jobs), flush=True)
        res = []
        with ProcessPoolExecutor(nj) as ex:
            for k, r in enumerate(ex.map(one, jobs, chunksize=8)):
                res.append(r)
                if k % 250 == 0:
                    print(k, flush=True)
        out = sys.argv[sys.argv.index('-o') + 1] if '-o' in sys.argv else 'img_metrics.pkl'
        pd.DataFrame(res).to_pickle(out)
        print('done', len(res))
