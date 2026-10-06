#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""RESEARCH SCRIPT, THROWAWAY (spike, not runtime code): a local base of frames where the JPEG and the RAW
measurements of focus disagree the most.

Everything here is UNLABELLED. There are no human ratings in this data; the "sharp" and "soft" words below
mean "high" and "low" on a model score, nothing more. No agent labels are used either.

Pipeline (stages, run in order or with --stage):

  raw     for every single-AF-box CR3 of the folders (not only where the Noise Gate is on) compute the RAW Detail
          features with the runtime decode path (field/rawgate.py features(): one rawcrop.sensor read of the AF box
          window, the dark strip measured on the left margin, rawfeat_cpp.lum_features) and a RAW-measured noise level
          from the same window: the G1 - G2 difference variance per 8 x 8 plane-pixel tile, divided by 2, against the
          NOISE_A model prediction (a(ISO) x mean + dark-strip variance); median over the tiles. Output: one
          raw_<folder>.csv per folder in --out (resumable).
  select  join the JPEG side (af_field.py output of the same folder: frames.csv and cache.json, which holds the
          library's own box p) with the RAW side; score J5, merged4 (with the RAW features of every frame) and the
          RAW proxy; rank within (folder, ISO band); disagreement; pick the base; write frames.csv, selected.csv,
          links/, README.md.
  sheet   contact sheets of the top frames of the main direction (JPEG crop, Wiener-denoised RAW grey, plain RAW grey).

The af_field.py run (detector off, MAGPIE_DETECTOR=0) is made by the caller:
  python af_field.py <folder> --out <out>/af/<folder-name> -j 12 --no-sheets --no-plots --box-backend cpp

Disagreement. rank_jpeg = percentile rank of the J5 logit, rank_raw = percentile rank of the RAW proxy, both within
the frame's (folder, ISO band); d = rank_raw - rank_jpeg in [-1, 1]. d > 0: the RAW side reads sharper than the
JPEG side ("RAW sharp / JPEG soft": noise read as detail is the suspect). d < 0: "JPEG sharp / RAW soft".

RAW proxy. There is no RAW-only model. The proxy is the RAW part of the merged4 logit: the sum over lum_r2post and
lum_z2_log10 of (w + w_ln Ln) z, with Ln from fa_sn (field/merged.py MAIN). A second proxy is plain lum_r2post.

Usage: python disagree.py --out <scratch>/base [--stage raw|select|sheet|all] [-j 12] [--limit N] [--thin-park1 K]
(MAGPIE_SHARPLIB must point at the sharplib build; the raw folders are read only, links/ holds symlinks.)
"""

import os

for _v in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_NUM_THREADS'):
    os.environ.setdefault(_v, '1')
import argparse, json, math, shutil, sys, time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, REPO)

FOLDERS = ('park1', 'park30sep', 'cam0929-card1', 'stack0929')
ISO_BANDS = (('lt1600', 0, 1600), ('1600-5000', 1600, 6400), ('ge6400', 6400, 1e9))  # name, lo (incl), hi (excl)
TILE = 8  # noise tile, in plane pixels (16 sensor px)
N_MAIN, N_SECOND, N_CONTROL = 200, 100, 60  # selected frames: RAW sharp / JPEG soft, JPEG sharp / RAW soft, controls
MIN_D = 0.3  # smallest |d| a frame needs to be a candidate
PER_BURST = 3
AGREE_D = 0.1  # controls: |d| below this
SHEET_N = 40


# ---------------------------------------------------------------- RAW step (worker side)


def _noise(win, ph, black, obv, iso, origin):
    """RAW-measured noise of a window from G1 - G2: dict(noise_sigma (DN, plane sigma = sqrt of the median over
    tiles of var(G1 - G2) / 2), noise_pred (DN, sqrt of the median NOISE_A-model variance of the same tiles),
    noise_ratio (median over tiles of measured / model variance), noise_tiles)"""
    from field import rawfeat

    offs = rawfeat.plane_offsets(ph, origin)
    (r1, c1), (r2, c2) = offs[1], offs[2]
    H, W = (win.shape[0] // 2) * 2, (win.shape[1] // 2) * 2
    g1 = win[r1:H:2, c1:W:2].astype(np.float32) - np.float32(black[1])
    g2 = win[r2:H:2, c2:W:2].astype(np.float32) - np.float32(black[2])
    h, w = (g1.shape[0] // TILE) * TILE, (g1.shape[1] // TILE) * TILE
    nan = dict(noise_sigma=math.nan, noise_pred=math.nan, noise_ratio=math.nan, noise_tiles=0)
    if h < TILE or w < TILE:
        return nan
    d = (g1[:h, :w] - g2[:h, :w]).reshape(h // TILE, TILE, w // TILE, TILE)
    m = ((g1[:h, :w] + g2[:h, :w]) * 0.5).reshape(h // TILE, TILE, w // TILE, TILE).mean((1, 3))
    n = TILE * TILE
    est = d.var((1, 3), dtype=np.float64) * n / (n - 1) / 2.0  # one plane's noise variance, per tile
    a = rawfeat.noise_a(iso)
    pred = a * np.maximum(m, 0.0) + 0.5 * (obv[1] + obv[2])
    ok = pred > 0
    if not ok.any():
        return nan
    return dict(
        noise_sigma=float(np.sqrt(np.median(est[ok]))),
        noise_pred=float(np.sqrt(np.median(pred[ok]))),
        noise_ratio=float(np.median(est[ok] / pred[ok])),
        noise_tiles=int(ok.sum()),
    )


def raw_frame(job):
    """job (path, box, iso) -> dict of the RAW features, the noise measure and timings (ms); error text in 'err'"""
    from field import rawcrop, rawfeat, rawfeat_cpp

    path, box, iso = job
    out = dict(path=path)
    t0 = time.perf_counter()
    try:
        inf = rawcrop.info(path, measure=False)
        W, H = inf['sensor']
        (sx0, sy0, sx1, sy1), (oy0, oy1) = rawfeat_cpp.box_window(box, inf['crop'][0], inf['crop'][1], W, H)
        if sx1 - sx0 < 2 or sy1 - sy0 < 2:
            raise ValueError('the AF box lies outside the sensor crop')
        tm, lm = inf['ob_extra']['margins']
        by0, by1 = rawfeat.band_rows(oy0, oy1, tm, H)
        X1 = max(sx1, lm + rawfeat.OB_SCAN_PAST + 1) + 1 & ~1
        m = rawcrop.sensor(path, 0, by0, X1, by1)
        ob, blk, note, _ = rawfeat.measure_rows(m, by0, path, lm, inf['ph'], inf['ob_extra']['tag_black'])
        if ob is None:
            raise ValueError('no optical-black strip: ' + (note or 'no usable left margin'))
        o0, o1 = ob
        black = (float(blk[0]), float(blk[1]), float(blk[3]), float(blk[2]))
        m = m[oy0 - by0 : oy1 - by0]
        t1 = time.perf_counter()
        win = m[sy0 - oy0 : sy1 - oy0, sx0:sx1]
        obv = rawfeat_cpp.ob_variances(m[:, o0:o1], inf['ph'], (o0, oy0))
        f = rawfeat_cpp.lum_features(win, inf['ph'], black, obv, iso, origin=(sx0, sy0), threads=1)
        t2 = time.perf_counter()
        nz = _noise(win, inf['ph'], black, obv, iso, (sx0, sy0))
        t3 = time.perf_counter()
        out.update(
            lum_r2post=f['lum_r2post'],
            lum_z2_log10=f['lum_z2_log10'],
            z_B2=f['z_B2'],
            z_REF=f['z_REF'],
            S_B2=f['S_B2'],
            S_REF=f['S_REF'],
            r2=f['r2'],
            win_w=f['W'],
            win_h=f['H'],
            ob_var_g=0.5 * (obv[1] + obv[2]),
            raw_black=float(np.mean(black)),
            **nz,
            ms_decode=1e3 * (t1 - t0),
            ms_feat=1e3 * (t2 - t1),
            ms_noise=1e3 * (t3 - t2),
            err='',
        )
    except Exception as e:  # keep going; the row records why
        out.update(err=f'{type(e).__name__}: {e}')
    out['ms_total'] = 1e3 * (time.perf_counter() - t0)
    try:  # one frame per call: drop the open decoder handle
        with rawcrop._lock:
            rawcrop._frames.clear()
    except Exception:
        pass
    return out


def _init(threads=1):
    from field import rawcrop

    rawcrop.THREADS = threads


# ---------------------------------------------------------------- loading the af_field output


def load_af(af_dir, folder):
    """the folder's af_field frames (frames.csv) with the library's own box p of the cache rows as 'lib_p', and the
    full path of every file"""
    from field import cppmodel

    base = os.path.join(af_dir, folder)
    fr = pd.read_csv(os.path.join(base, 'frames.csv'), low_memory=False)
    cache = json.load(open(os.path.join(base, 'cache.json')))
    lp, path = {}, {}
    for r in cache.values():
        if 'error' in r:
            continue
        k = (r['dir'], r['file'])
        path[k] = r.get('path')
        try:
            lp[k] = cppmodel.lib_level(r)[0] if cppmodel.has_features(r) else math.nan
        except Exception:
            lp[k] = math.nan
    keys = list(zip(fr['dir'], fr['file']))
    fr['lib_p'] = [lp.get(k, math.nan) for k in keys]
    fr['path'] = [path.get(k) for k in keys]
    fr['folder'] = folder
    fr['rel'] = [f'{folder}/{d}/{f}' for d, f in keys]
    fr['bid'] = [f'{folder}:{b}' for b in fr['burst']]
    return fr


def single_box(r):
    """(x0, y0, x1, y1) of a single-AF-box row, or None"""
    try:
        b = [int(v) for v in str(r['af_boxes']).split(';')[0].split(',')]
    except ValueError:
        return None
    if r['af_mode'] != 'single' or len(b) != 4 or b[2] <= b[0] or b[3] <= b[1]:
        return None
    return tuple(b)


# ---------------------------------------------------------------- stage raw


def stage_raw(a, folders):
    os.makedirs(a.out, exist_ok=True)
    jobs_all = []
    for folder in folders:
        fr = load_af(os.path.join(a.out, 'af'), folder)
        fr = fr[fr['file'].str.upper().str.endswith('.CR3')]
        if folder == 'park1' and a.thin_park1 > 1:  # every burst kept, frames thinned evenly
            keep = fr.groupby('bid').cumcount() % a.thin_park1 == 0
            fr = fr[keep]
        done = {}
        cp = os.path.join(a.out, f'raw_{folder}.csv')
        if os.path.exists(cp) and not a.limit:
            old = pd.read_csv(cp, low_memory=False)
            done = set(old['path'])
        n = 0
        for _, r in fr.iterrows():
            b = single_box(r)
            if b is None or not r['path'] or r['path'] in done:
                continue
            jobs_all.append((folder, (r['path'], b, float(r['iso']))))
            n += 1
        print(f'{folder}: {len(fr)} CR3 rows, {n} to do ({len(done)} done)', file=sys.stderr)
    if a.limit:
        jobs_all = jobs_all[:: max(1, len(jobs_all) // a.limit)][: a.limit]
    t0 = time.perf_counter()
    res = {}
    with ProcessPoolExecutor(a.j, initializer=_init, initargs=(1,)) as pool:
        for k, ((folder, _), r) in enumerate(zip(jobs_all, pool.map(raw_frame, [j for _, j in jobs_all], chunksize=4))):
            res.setdefault(folder, []).append(r)
            if (k + 1) % 500 == 0:
                print(
                    f'  {k + 1}/{len(jobs_all)}  {(k + 1) / (time.perf_counter() - t0):.1f} frames/s', file=sys.stderr
                )
    wall = time.perf_counter() - t0
    print(f'raw step: {len(jobs_all)} frames, wall {wall:.1f} s with -j {a.j}', file=sys.stderr)
    for folder, rows in res.items():
        df = pd.DataFrame(rows)
        cp = os.path.join(a.out, f'raw_{folder}.csv' if not a.limit else f'raw_{folder}.limit.csv')
        if os.path.exists(cp) and not a.limit:
            df = pd.concat([pd.read_csv(cp, low_memory=False), df], ignore_index=True)
        df.to_csv(cp, index=False)
        ok = df[df['err'].fillna('') == '']
        print(
            f'  {folder}: {len(df)} rows, {len(df) - len(ok)} errors, ms/frame in the worker: total '
            f'{ok["ms_total"].mean():.1f} (decode {ok["ms_decode"].mean():.1f}, features {ok["ms_feat"].mean():.1f}, '
            f'noise {ok["ms_noise"].mean():.1f})',
            file=sys.stderr,
        )
    return wall, len(jobs_all)


# ---------------------------------------------------------------- stage select


def iso_band(iso):
    for name, lo, hi in ISO_BANDS:
        if lo <= iso < hi:
            return name
    return ''


def pct_rank(x):
    """percentile rank in [0, 1] of the finite values of x (average rank of ties), NaN for the rest"""
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    ok = np.isfinite(x)
    if ok.sum() < 2:
        return out
    v = x[ok]
    order = np.argsort(v, kind='mergesort')
    r = np.empty(len(v))
    r[order] = np.arange(len(v))
    s = np.sort(v)
    lo, hi = np.searchsorted(s, v, 'left'), np.searchsorted(s, v, 'right')
    r = (lo + hi - 1) / 2.0
    out[ok] = r / (len(v) - 1)
    return out


def spearman(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 5:
        return math.nan
    return float(np.corrcoef(pct_rank(x[ok]), pct_rank(y[ok]))[0, 1])


def pearson(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 5:
        return math.nan
    return float(np.corrcoef(x[ok], y[ok])[0, 1])


def raw_proxy(feats):
    """the RAW part of the merged4 logit (lum_r2post and lum_z2_log10 terms with their Ln interactions); NaN
    without fa_sn. Missing RAW features count as the median, as merged.logit does"""
    from field import merged

    L = merged.noise_term(feats)
    if L is None:
        return math.nan
    s = 0.0
    for k, w, wl, med, mu, sd in merged.MAIN['terms']:
        if k in merged.RAW:
            s += (w + wl * L) * merged._z(feats.get(k), med, mu, sd)
    return s


def score_all(df):
    """J5 logit / p, merged4 p with the RAW features of every frame, RAW proxy, plain r2post"""
    from field import merged

    n = len(df)
    j5, mg, rp, jl = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    recs = df[['lib_p', 'es', 'fa_tile75', 'fa_hf', 'fa_ob', 'fa_sn', 'lum_r2post', 'lum_z2_log10']].to_dict('records')
    for i, r in enumerate(recs):
        f = dict(fa_p=r['lib_p'], es=r['es'], fa_tile75=r['fa_tile75'], fa_hf=r['fa_hf'], fa_ob=r['fa_ob'])
        if merged.no_edge(f) or not math.isfinite(float(r['lib_p'])):
            continue
        jl[i] = merged.logit(f)  # no fa_sn, no RAW: J5
        j5[i] = 1 / (1 + math.exp(-jl[i]))
        full = dict(f, fa_sn=r['fa_sn'], lum_r2post=r['lum_r2post'], lum_z2_log10=r['lum_z2_log10'])
        if merged.which(full) == 'main':
            mg[i] = merged.score(full)
        rp[i] = raw_proxy(full)
    df['j5_logit'], df['j5_p'], df['mg_p_all'], df['raw_proxy'] = jl, j5, mg, rp
    return df


def pick(cands, n, per_burst, key='absd'):
    """round robin over strata (largest |d| first inside a stratum), at most per_burst per burst: indices"""
    by = {s: g.sort_values(key, ascending=False) for s, g in cands.groupby('stratum')}
    pos = {s: 0 for s in by}
    cnt, chosen = {}, []
    live = list(by)
    while len(chosen) < n and live:
        nxt = []
        for s in live:
            g = by[s]
            while pos[s] < len(g):
                i = g.index[pos[s]]
                pos[s] += 1
                b = g.at[i, 'bid']
                if cnt.get(b, 0) < per_burst:
                    cnt[b] = cnt.get(b, 0) + 1
                    chosen.append(i)
                    break
            if pos[s] < len(g):
                nxt.append(s)
            if len(chosen) >= n:
                break
        live = nxt
    return chosen


def stage_select(a, folders):
    parts = []
    for folder in folders:
        cp = os.path.join(a.out, f'raw_{folder}.csv')
        if not os.path.exists(cp):
            print(f'no {cp}: folder skipped', file=sys.stderr)
            continue
        raw = pd.read_csv(cp, low_memory=False)
        raw = raw[raw['err'].fillna('') == ''].drop(columns=['err'])
        fr = load_af(os.path.join(a.out, 'af'), folder)
        fr = fr.rename(columns={'lum_r2post': 'af_lum_r2post', 'lum_z2_log10': 'af_lum_z2_log10'})  # the gated run's
        parts.append(fr.merge(raw, on='path', how='inner'))
    df = pd.concat(parts, ignore_index=True)
    df['iso'] = df['iso'].astype(float)
    df['isoband'] = [iso_band(v) for v in df['iso']]
    df['stratum'] = df['folder'] + '/' + df['isoband']
    df = score_all(df)
    df['raw_sigma_ratio'] = np.sqrt(df['noise_ratio'])
    for col, out in (('j5_logit', 'rank_jpeg'), ('raw_proxy', 'rank_raw'), ('lum_r2post', 'rank_r2')):
        df[out] = np.nan
        for _, idx in df.groupby('stratum').groups.items():
            df.loc[idx, out] = pct_rank(df.loc[idx, col].to_numpy())
    df['d'] = df['rank_raw'] - df['rank_jpeg']
    df['d_r2'] = df['rank_r2'] - df['rank_jpeg']
    df['absd'] = df['d'].abs()
    df['direction'] = ''
    df['role'] = ''

    sel = []
    main = df[(df['d'] >= MIN_D)]
    second = df[(df['d'] <= -MIN_D)]
    for name, c, n, tag in (
        ('raw_sharp_jpeg_soft', main, N_MAIN, 'disagree'),
        ('jpeg_sharp_raw_soft', second, N_SECOND, 'disagree'),
    ):
        idx = pick(c, n, PER_BURST)
        df.loc[idx, 'direction'] = name
        df.loc[idx, 'role'] = tag
        sel += idx
    # controls: both sides agree (|d| small), half both high, half both low
    used = set(df.loc[sel, 'bid'])
    ok = df[(df['absd'] < AGREE_D) & (df['role'] == '')]
    for name, c, n in (
        ('agree_sharp', ok[(ok['rank_jpeg'] >= 0.75) & (ok['rank_raw'] >= 0.75)], N_CONTROL // 2),
        ('agree_soft', ok[(ok['rank_jpeg'] <= 0.25) & (ok['rank_raw'] <= 0.25)], N_CONTROL // 2),
    ):
        c = c.copy()
        c['absd'] = -c['absd']  # the best agreement first
        idx = pick(c, n, PER_BURST)
        df.loc[idx, 'direction'] = name
        df.loc[idx, 'role'] = 'control'
        sel += idx
    df['selected'] = df['role'] != ''
    write_outputs(a, df, folders)
    return df


COLS_FRONT = ['rel', 'folder', 'dir', 'file', 'burst', 'bid', 'iso', 'isoband', 'stratum', 'af_boxes']


def write_outputs(a, df, folders):
    out = a.out
    cols_af = [
        c
        for c in (
            'lib_p',
            'fa_p',
            'fa_band',
            'es',
            'fa_tile75',
            'fa_hf',
            'fa_ob',
            'fa_sn',
            'mg_p',
            'mg_model',
            'verdict',
            'band',
            'box_w',
            'box_h',
        )
        if c in df.columns
    ]
    cols_raw = [
        'lum_r2post',
        'lum_z2_log10',
        'z_B2',
        'z_REF',
        'r2',
        'S_B2',
        'S_REF',
        'noise_sigma',
        'noise_pred',
        'noise_ratio',
        'raw_sigma_ratio',
        'noise_tiles',
        'win_w',
        'win_h',
        'ob_var_g',
        'raw_black',
    ]
    cols_sc = [
        'j5_logit',
        'j5_p',
        'mg_p_all',
        'raw_proxy',
        'rank_jpeg',
        'rank_raw',
        'rank_r2',
        'd',
        'd_r2',
        'direction',
        'role',
        'selected',
    ]
    cols = COLS_FRONT + cols_af + cols_raw + cols_sc
    df[cols].round(5).to_csv(os.path.join(out, 'frames.csv'), index=False)
    s = df[df['selected']].copy()
    s['rank_in_direction'] = s.groupby('direction')['absd'].rank(ascending=False, method='first').astype(int)
    s[cols + ['rank_in_direction']].sort_values(['direction', 'rank_in_direction']).round(5).to_csv(
        os.path.join(out, 'selected.csv'), index=False
    )
    links = os.path.join(out, 'links')
    if os.path.isdir(links):
        shutil.rmtree(links)
    for _, r in s.iterrows():
        d = os.path.join(links, r['direction'], r['isoband'])
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, f"{r['folder']}_{r['file']}")
        os.symlink(r['path'], dst)  # symlinks only: nothing is ever written in a raw folder
    write_readme(a, df, s)


def corr_table(df):
    lines = [
        '| ISO band | n | Spearman proxy vs noise ratio | proxy vs fa_sn | r2post vs noise ratio | r2post vs fa_sn | '
        'noise ratio vs fa_sn | median noise ratio |',
        '|---|---|---|---|---|---|---|---|',
    ]
    for name, _, _ in ISO_BANDS + (('all', 0, 0),):
        g = df if name == 'all' else df[df['isoband'] == name]
        lines.append(
            f"| {name} | {len(g)} | {spearman(g['raw_proxy'], g['noise_ratio']):+.3f} | "
            f"{spearman(g['raw_proxy'], g['fa_sn']):+.3f} | {spearman(g['lum_r2post'], g['noise_ratio']):+.3f} | "
            f"{spearman(g['lum_r2post'], g['fa_sn']):+.3f} | {spearman(g['noise_ratio'], g['fa_sn']):+.3f} | "
            f"{g['noise_ratio'].median():.2f} |"
        )
    return '\n'.join(lines)


def write_readme(a, df, s):
    cnt = (
        df.groupby(['folder', 'isoband'])
        .size()
        .unstack(fill_value=0)
        .reindex(columns=[b[0] for b in ISO_BANDS], fill_value=0)
    )
    sc = (
        s.groupby(['direction', 'folder', 'isoband'])
        .size()
        .unstack(fill_value=0)
        .reindex(columns=[b[0] for b in ISO_BANDS], fill_value=0)
    )
    dis = [
        '| ISO band | frames | abs(d) > 0.5 | share | d > 0.5 (RAW sharp / JPEG soft) | d < -0.5 |',
        '|---|---|---|---|---|---|',
    ]
    for name, _, _ in ISO_BANDS:
        g = df[df['isoband'] == name].dropna(subset=['d'])
        dis.append(
            f"| {name} | {len(g)} | {(g['absd'] > 0.5).sum()} | {(g['absd'] > 0.5).mean():.3f} | "
            f"{(g['d'] > 0.5).sum()} | {(g['d'] < -0.5).sum()} |"
        )
    tm = df.groupby('folder')[['ms_total', 'ms_decode', 'ms_feat', 'ms_noise']].mean().round(1)
    tm_txt = tm.to_markdown() if _has_tabulate() else tm.to_string()
    txt = f"""# Disagreement base: frames where JPEG and RAW focus measurements disagree (research, throwaway)

Built by `analysis-scripts/rawnoise/disagree.py` (spike tool, not runtime code). **Everything here is unlabelled**:
there are no human ratings and no agent labels in this base. "RAW sharp" and "JPEG soft" mean a high or low score of a
model or a proxy, never a rating. The goal is a list of frames to look at first, not a measurement of accuracy.

## How it was built

1. JPEG side: `af_field.py <folder> --out <this folder>/af/<folder> -j 12 --no-sheets --no-plots --box-backend cpp`
   with `MAGPIE_DETECTOR=0` for each raw folder (the runtime pipeline: embedded-JPEG box features fa_*, the library's
   box p, burst id, burst focus score `es`, ISO, AF box). Raw folders are read only.
2. RAW side (`--stage raw`): for every single-AF-box CR3 (the Noise Gate is ignored: all of them), the AF box window
   is decoded (`rawcrop.sensor`), the dark strip and black level are measured on the left margin (as
   `rawgate.features`), and `rawfeat_cpp.lum_features` gives lum_r2post, lum_z2_log10, z_B2, z_REF, r2, S_B2, S_REF.
3. RAW-measured noise (same window): per 8 x 8 plane-pixel tile, var(G1 - G2) / 2 is one plane's noise variance (the
   two greens are the same signal at a half-pixel offset, so the difference is almost pure noise plus an edge alias
   term); the model prediction of the same tile is `NOISE_A(ISO) x mean + dark-strip variance` (R5 Mark II table).
   `noise_sigma` = sqrt of the median measured variance over tiles (DN); `noise_pred` = sqrt of the median predicted
   variance (DN); `noise_ratio` = median over tiles of measured / predicted variance (so `raw_sigma_ratio` =
   sqrt(noise_ratio)). The median keeps edge tiles, where the alias term inflates the difference, from dominating.
4. Scores (`--stage select`): `j5_logit` / `j5_p` = merged J5 (the five JPEG features, fa_p = the library's box p);
   `mg_p_all` = merged4 main with the RAW features of every frame (the runtime `mg_p` column is the gated run's, NaN
   or J5 where the gate was off); `raw_proxy` = the RAW part of the merged4 logit (the lum_r2post and lum_z2_log10
   terms with their Ln interactions, Ln from fa_sn); `lum_r2post` alone is the second proxy (`rank_r2`, `d_r2`).
   There is no RAW-only model: this proxy is a transparent stand-in whose scale depends on fa_sn.
5. Disagreement: percentile ranks within (folder, ISO band) (<1600, 1600-5000, >=6400) of the J5 logit
   (`rank_jpeg`) and of the proxy (`rank_raw`); `d = rank_raw - rank_jpeg`. d > 0: RAW sharp / JPEG soft (main target,
   noise read as detail); d < 0: JPEG sharp / RAW soft. Frames without an edge tile (No-Edge Rule) or without a
   library p have no J5 and are not ranked.
6. Selection: candidates need |d| >= {MIN_D}; round robin over the strata (folder x ISO band) taking the largest |d| of
   each in turn, at most {PER_BURST} frames per burst (burst id is per folder), {N_MAIN} frames RAW sharp / JPEG soft and
   {N_SECOND} JPEG sharp / RAW soft. {N_CONTROL} controls where both agree (|d| < {AGREE_D}; {N_CONTROL // 2} with both ranks >= 0.75,
   {N_CONTROL // 2} with both <= 0.25), also round robin over strata, same per-burst cap.

## Files

- `frames.csv`: every analysed single-box CR3 ({len(df)} rows). Columns: `rel` (folder/dir/file, relative to the raw root),
  `folder`, `dir`, `file`, `burst`, `bid` (folder:burst), `iso`, `isoband`, `stratum`, `af_boxes` (x0,y0,x1,y1 in
  embedded-JPEG px), JPEG features (`lib_p` library box p, `es`, `fa_tile75`, `fa_hf`, `fa_ob`, `fa_sn`; `fa_p` / `fa_band` /
  `mg_p` / `mg_model` / `verdict` / `band` are the af_field run's own columns), RAW features (`lum_r2post`, `lum_z2_log10`,
  `z_B2`, `z_REF`, `r2`, `S_B2`, `S_REF`), noise (`noise_sigma`, `noise_pred`, `noise_ratio`, `raw_sigma_ratio`,
  `noise_tiles`, `ob_var_g`, `raw_black`), scores and ranks (`j5_logit`, `j5_p`, `mg_p_all`, `raw_proxy`, `rank_jpeg`,
  `rank_raw`, `rank_r2`, `d`, `d_r2`), and `direction`, `role`, `selected`.
- `selected.csv`: the base (same columns, `rank_in_direction`).
- `links/<direction>/<isoband>/<folder>_<file>`: symlinks to the selected CR3s.
- `sheets/`: contact sheets of the top {SHEET_N} RAW sharp / JPEG soft frames.
- `af/<folder>/`: the af_field output; `raw_<folder>.csv`: the RAW step's rows (with timings and errors).

## Counts

Frames analysed per folder and ISO band:

{cnt.to_markdown() if hasattr(cnt, 'to_markdown') and _has_tabulate() else cnt.to_string()}

Selected frames per direction, folder and ISO band:

{sc.to_markdown() if hasattr(sc, 'to_markdown') and _has_tabulate() else sc.to_string()}

Disagreement distribution (rank difference d; ranks are within folder and ISO band):

{chr(10).join(dis)}

Noise against edges (Spearman, unlabelled; "proxy" = RAW proxy):

{corr_table(df)}

Worker time per frame of the RAW step (ms, mean of `time.perf_counter` inside the worker, 12 workers reading at once;
the decode includes the file read, nothing was cached beforehand except by the operating system):

{tm_txt}

## Command line

`{a.cmdline}`
"""
    open(os.path.join(a.out, 'README.md'), 'w').write(txt)


def _has_tabulate():
    try:
        import tabulate  # noqa: F401

        return True
    except ImportError:
        return False


# ---------------------------------------------------------------- stage sheet


def stage_sheet(a, folders):
    from PIL import Image, ImageDraw
    from field import cr3, denoise, rawcrop, tjdec

    s = pd.read_csv(os.path.join(a.out, 'selected.csv'), low_memory=False)
    s = s[s['direction'] == 'raw_sharp_jpeg_soft'].sort_values('rank_in_direction')
    sd = os.path.join(a.out, 'sheets')
    os.makedirs(sd, exist_ok=True)
    full = pd.concat([load_af(os.path.join(a.out, 'af'), f)[['rel', 'path']] for f in folders])
    paths = dict(zip(full['rel'], full['path']))
    CAP, PAD = 360, 6
    tiles = []
    for _, r in s.iterrows():
        if len(tiles) >= SHEET_N:
            break
        path = paths[r['rel']]
        try:
            x0, y0, x1, y1 = (int(v) for v in str(r['af_boxes']).split(';')[0].split(','))
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            w, h = min(x1 - x0, CAP), min(y1 - y0, CAP)
            R = (cx - w // 2, cy - h // 2, cx - w // 2 + w, cy - h // 2 + h)
            head, jpg = cr3.read_cr3(path)
            ref = tjdec.decode_gray(jpg, R)
            R = (R[0], R[1], R[0] + ref.shape[1], R[1] + ref.shape[0])
            plain = rawcrop.grey(path, R, ref)
            den, _ = denoise.panel(path, R, plain)
        except Exception as e:
            print(f'sheet: skip {r["rel"]}: {type(e).__name__}: {e}', file=sys.stderr)
            continue
        cap = [
            f"{r['rel']}",
            f"ISO {r['iso']:.0f}  fa_sn {r['fa_sn']:.2f}  J5 p {r['j5_p']:.2f}",
            f"proxy {r['raw_proxy']:+.2f}  noise ratio {r['noise_ratio']:.2f}  d {r['d']:+.2f}  mg_p_all {r['mg_p_all']:.2f}",
        ]
        tiles.append((ref, den, plain, cap))
    per = 10
    for si in range(0, len(tiles), per):
        chunk = tiles[si : si + per]
        pw = max(t[0].shape[1] for t in chunk)
        ph_ = max(t[0].shape[0] for t in chunk)
        pw, ph_ = max(pw, 220), max(ph_, 160)
        capH = 44
        rowH = ph_ + capH + PAD
        W = 3 * (pw + PAD) + PAD
        img = Image.new('L', (W, len(chunk) * rowH + PAD), 40)
        dr = ImageDraw.Draw(img)
        for k, (ref, den, plain, cap) in enumerate(chunk):
            y = PAD + k * rowH
            for j, a_ in enumerate((ref, den, plain)):
                img.paste(Image.fromarray(a_, 'L'), (PAD + j * (pw + PAD), y + capH))
            for li, line in enumerate(cap):
                dr.text((PAD, y + 1 + li * 13), line, fill=235)
            dr.text((PAD + 2 * (pw + PAD), y + 1), 'cols: JPEG | Wiener RAW | plain RAW', fill=160)
        name = os.path.join(sd, f'raw_sharp_jpeg_soft_{si // per + 1:02d}.png')
        img.save(name)
        print('wrote', name, file=sys.stderr)


# ---------------------------------------------------------------- main


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument(
        '--out',
        default=None,
        help='output folder (default <MAGPIE_SCRATCH>/rawnoise/base); holds af/<folder> '
        'of af_field.py, which knows the raw folder paths (cache.json)',
    )
    ap.add_argument('--folders', nargs='+', default=list(FOLDERS))
    ap.add_argument('--stage', choices=('raw', 'select', 'sheet', 'all'), default='all')
    ap.add_argument('-j', type=int, default=12)
    ap.add_argument(
        '--limit', type=int, default=0, help='raw stage: time only about this many frames, write *.limit.csv'
    )
    ap.add_argument('--thin-park1', type=int, default=1, help='park1: keep every K-th frame of each burst')
    a = ap.parse_args()
    a.j = min(a.j, 12)
    if a.out is None:
        a.out = os.path.join(os.environ.get('MAGPIE_SCRATCH', ''), 'rawnoise', 'base')
    a.cmdline = 'python analysis-scripts/rawnoise/disagree.py ' + ' '.join(sys.argv[1:])
    if a.stage in ('raw', 'all'):
        stage_raw(a, a.folders)
    if a.stage in ('select', 'all'):
        stage_select(a, a.folders)
    if a.stage in ('sheet', 'all'):
        stage_sheet(a, a.folders)


if __name__ == '__main__':
    main()
