#!/usr/bin/env python3
"""Subject mode: features, zone selection and the rated evaluation of the six bands (2 modes x 3 sources).

Spec: notes/superpowers/specs/2026-09-26-subject-mode-design.md (Evaluation). numpy and pandas only.

  features  frame.subject_sources on every frame of the subject test set (sharplib tools/subject/prep.py,
            meta.jsonl; 836 frames) and of the extra set (R52_6464-6467 of park1), plus the AF box's library
            features and the bbox baseline (sharp_measure_u8 on each source's mask bounding box). Detector
            venv, exact mode, MAGPIE_SUBJECT_CLASSES=bird; one shared GPU session, CPU worker processes.

      MAGPIE_SUBJECT_CLASSES=bird MAGPIE_SHARPLIB=<sharplib build> <detector venv>/bin/python \\
          analysis-scripts/focus_abs/subject_mode.py features --out $S/features.csv [-j 8]

  smgrid    the Subject-mode features again from the packed masks of a features CSV, with the library's zone
            size and tile coverage set by SHARP_MASK_ZONE / SHARP_MASK_COVER (CPU only):

      ... subject_mode.py smgrid --csv $S/features.csv --zone 3 --cover 0.3 --out $S/sm_z3_c0.3.csv

  select    zone size / coverage / sharpest zone against all tiles, on the UNRATED frames only: pseudo-label =
            the source's AF-box band (cppmodel.classify_row with that source's subject columns) on frames
            where the AF box sits on the source's subject (box centre in the mask, cov >= 0.5, off <= 0.5);
            the Subject-mode logistic fitted leave-one-burst-out on those labels; agreement and AUC.

      ... subject_mode.py select --csv $S/features.csv --grid $S

  eval      the rated evaluation (249 frames, the user's own ratings; run once for the final configuration):
            per source the AF-box mode (fa4 + legacy p, contrast band, P_COEF refitted per fold, as
            cpp_model.py) and the Subject mode (logistic on es_c50 / es_n50 / ob_q25 of all qualifying tiles
            after occluder rejection, refitted per fold), the variants before rejection [raw] and of the
            sharpest zone [best], and the bbox baseline; accuracy [95 % cluster bootstrap
            CI over bursts], AUC, sharp kept, wrongpart caught, paired differences against the shipped YOLO
            AF-box row; the 8 lagged-box frames one by one; the extra frames (R52_6465) with full-data
            coefficients; the full-data coefficients as a Python snippet.

      python3 analysis-scripts/focus_abs/subject_mode.py eval --csv $S/features.csv \\
          --box $SSD/subject_cpu/box_v3.csv --report $S/eval_report.txt

            After a change of the Subject-mode features (field/subject_cpu.SM_V), recompute them from the packed
            masks first (smgrid with the library's defaults, zone 3 / cover 0.5) and pass that CSV as --sm; the
            SUBJECT_COEF snippet it prints goes into field/cppmodel.py.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, json, math, os, sys, time

for _v in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_NUM_THREADS'):
    os.environ.setdefault(_v, '1')

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from field import cppmodel, focus_abs  # noqa: E402

SSD = PATHS.DATA
SET = f'{SSD}/subject_cpu/set'
EXTRA = f'{SSD}/subject_cpu/extra'
OUTD = f'{SSD}/subject_mode'
FRAMES = f'{SSD}/sharplib_work/frames.csv'
LAGGED = (
    'park1_100EOSR5__R52_7011',
    'park1_100EOSR5__R52_7017',
    'park1_100EOSR5__R52_7033',
    'park1_100EOSR5__R52_7038',
    'park1_100EOSR5__R52_7304',
    'park1_100EOSR5__R52_7310',
    'field0925_100EOSR5__R52_7217',
    'park1_100EOSR5__R52_6582',
)
SRCS = focus_abs.SOURCES
BX = {'yolo': 'fa_bx_', 'camera': 'cs_bx_', 'hybrid': 'hs_bx_'}  # bbox baseline columns
BX_KEYS = ('es_c50', 'es_n50', 'ob_q25', 'ob_med', 'ob_n', 'tiles_c', 'p_sharp')
PASS = ('sharp', 'likely')
T_SHARP, T_LIKELY, T_UNSURE = 0.8, 0.5, 0.2
MODEL_VARIANT = 'all'  # the shipped Subject model (cppmodel.classify_subject)
LAM = 1e-2  # ridge of the library's fits (cpp_model.LAM_BOX)


def sm_col(src, k):
    """Subject-mode column of source src for SM key k ('sm_es_c50_best' ...)"""
    return focus_abs.SRC_PREFIX[src][3] + k[3:]


def s_col(src, k):
    """AF-box subject column of source src for SUBJECT_KEYS name k"""
    return focus_abs.src_cols(src)[k]


# ================================================================ features
def _frames(set_dir, extra_dir):
    fr = pd.read_csv(FRAMES)[['path', 'iso']]
    iso = dict(zip(fr.path, fr.iso))
    out = []
    for d, tag in ((set_dir, 'set'), (extra_dir, 'extra')):
        if not d:
            continue
        for l in open(f'{d}/meta.jsonl'):
            m = json.loads(l)
            out.append(dict(m, set=tag, iso=float(iso.get(m['path'], float('nan')))))
    return out


def _measure_box(jpg, b, W, H, iso):
    from field import cppbox, tjdec

    b = [int(round(v)) for v in b]
    R = (max(0, b[0] - 64), max(0, b[1] - 64), min(W, b[2] + 64), min(H, b[3] + 64))
    g = tjdec.decode_gray(jpg, R)
    return cppbox.measure_u8(g, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]), iso if iso == iso else 0.0)


def _feat_work(m):
    from field import cr3, fastmeta, frame, tjdec

    row = dict(id=m['id'], dir=m['dir'], file=m['file'], path=m['path'], set=m['set'], error='')
    try:
        head, jpg = cr3.read_cr3(m['path'])
        W, H, _ = tjdec.header(jpg)
        iso = m['iso']
        if iso != iso:
            try:
                iso = float(fastmeta.meta(head).get('ISO'))
            except Exception:
                iso = float('nan')
        row['iso'] = iso
        t0 = time.perf_counter()
        d = frame.subject_sources(jpg, m['box'], m['prev'], W, H, m['frozen'], iso=iso, context=True)
        row['wall_ms'] = (time.perf_counter() - t0) * 1e3
        ctx = d.pop('_ctx')
        for k in ('masks', 'src_v', 'ms', 'sources'):
            row[k] = json.dumps(d.pop(k))
        row.update(d)
        rc, f = _measure_box(jpg, m['box'], W, H, iso)
        if rc == 0:
            row.update(cppmodel.row_features(f.as_dict()))
        for s in json.loads(row['sources']):
            sub = ctx['subs'].get(s)
            if sub is None:
                continue
            rc, f = _measure_box(jpg, sub['box'], W, H, iso)
            if rc == 0:
                fd = f.as_dict()
                for k in BX_KEYS:
                    row[BX[s] + k] = fd[k]
                row[BX[s] + 'band'] = fd['band_name']
    except Exception as e:
        row['error'] = f'{type(e).__name__}: {e}'
    return row


def cmd_features(a):
    import af_field
    from concurrent.futures import ProcessPoolExecutor
    from field import det_backend, frame, subject

    sess = af_field.det_open('exact')
    if sess is None:
        sys.exit('no detector: run with the detector venv')
    det_backend.serve_in_thread(sess)
    avail, why = frame.available_sources()
    if tuple(avail) != SRCS:
        sys.exit(f'not every source can run here: {why}')
    print(f'detector {subject._info}; classes {os.environ.get("MAGPIE_SUBJECT_CLASSES")}', flush=True)
    frames = _frames(a.set, a.extra)
    t0 = time.time()
    rows = []
    with ProcessPoolExecutor(a.j) as ex:
        for k, r in enumerate(ex.map(_feat_work, frames, chunksize=2)):
            rows.append(r)
            if k % 100 == 99:
                print(f'{k + 1}/{len(frames)} {time.time() - t0:.0f} s', flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(a.out, index=False)
    bad = (df.error != '').sum()
    print(f'{len(df)} frames ({bad} errors) in {time.time() - t0:.0f} s -> {a.out}')


# ================================================================ smgrid
def _sm_init(zone, cover):
    os.environ['SHARP_MASK_ZONE'] = str(zone)
    os.environ['SHARP_MASK_COVER'] = str(cover)


def _sm_work(r):
    from field import cr3, subject_cpu, tjdec

    out = dict(id=r['id'])
    masks = json.loads(r['masks'])
    head, jpg = cr3.read_cr3(r['path'])
    W, H, _ = tjdec.header(jpg)
    for s, pm in masks.items():
        u = subject_cpu.unpack_mask(pm)
        if u is None:
            continue
        c = subject_cpu.sm_region(u, W, H)
        xm = subject_cpu.source_exclusion(s, u, masks.get('camera'))
        sm = subject_cpu.mask_features(tjdec.decode_gray(jpg, c), c[:2], u, r['iso'], exclude=xm)
        for k, v in sm.items():
            out[sm_col(s, k)] = v
    return out


def cmd_smgrid(a):
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor

    df = pd.read_csv(a.csv, keep_default_na=False, na_values=[''])
    df = df[df.error.isna()] if 'error' in df else df
    recs = df[['id', 'path', 'iso', 'masks']].to_dict('records')
    t0 = time.time()
    with ProcessPoolExecutor(
        a.j, mp_context=mp.get_context('spawn'), initializer=_sm_init, initargs=(a.zone, a.cover)
    ) as ex:
        rows = list(ex.map(_sm_work, recs, chunksize=4))
    pd.DataFrame(rows).to_csv(a.out, index=False)
    print(f'{len(rows)} frames, zone {a.zone} cover {a.cover}, {time.time() - t0:.0f} s -> {a.out}')


# ================================================================ models
def fit(X, y, lam=LAM, it=60):
    """ridge logistic regression by Newton steps on standardised X -> (b0, b) in raw units (cpp_model.fit)"""
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = np.c_[np.ones(len(X)), (X - mu) / sd]
    w = np.zeros(Z.shape[1])
    R = lam * np.diag(np.r_[0, np.ones(Z.shape[1] - 1)])
    for _ in range(it):
        p = 1 / (1 + np.exp(-Z @ w))
        g = Z.T @ (p - y) + R @ w
        Hs = (Z * (p * (1 - p))[:, None]).T @ Z + R + 1e-9 * np.eye(len(w))
        step = np.linalg.solve(Hs, g)
        w -= step
        if np.abs(step).max() < 1e-10:
            break
    b = w[1:] / sd
    return w[0] - (b * mu).sum(), b


def subject_coef(c, n, ob, y, tr):
    """Subject-mode logistic fitted on rows tr (finite es_c, es_n) -> dict(b0, b_c, b_n, b_ob, b_miss): ob
    missing (NaN) contributes b_miss instead of b_ob * ob"""
    ok = tr & np.isfinite(c) & np.isfinite(n)
    miss = ~np.isfinite(ob)
    med = float(np.nanmedian(ob[ok & ~miss])) if (ok & ~miss).any() else 0.0
    obf = np.where(miss, med, ob)
    X = np.c_[c, n, obf, miss.astype(float)]
    if ok.sum() < 8 or len(np.unique(y[ok])) < 2:
        return dict(b0=float('nan'), b_c=0.0, b_n=0.0, b_ob=0.0, b_miss=0.0)
    b0, b = fit(X[ok], y[ok])
    return dict(b0=float(b0), b_c=float(b[0]), b_n=float(b[1]), b_ob=float(b[2]), b_miss=float(b[2] * med + b[3]))


def subject_band(p):
    return 'sharp' if p >= T_SHARP else 'likely' if p >= T_LIKELY else 'unsure' if p >= T_UNSURE else 'soft'


def subject_classify(c, n, ob, has, tiles, coef):
    """(p, band) arrays of the Subject mode: nosubject without a subject, noedge without a measured tile or
    without the sharpest zone (es_c / es_n missing), nodata without a fitted model, else the logistic's band"""
    P = np.full(len(c), np.nan)
    B = np.empty(len(c), object)
    for i in range(len(c)):
        if not has[i]:
            B[i] = 'nosubject'
        elif not tiles[i] > 0 or not (np.isfinite(c[i]) and np.isfinite(n[i])):
            B[i] = 'noedge'  # no qualifying tile, or too few for the sharpest zone
        elif not np.isfinite(coef['b0']):
            B[i] = 'nodata'
        else:
            z = (
                coef['b0']
                + coef['b_c'] * c[i]
                + coef['b_n'] * n[i]
                + (coef['b_ob'] * ob[i] if np.isfinite(ob[i]) else coef['b_miss'])
            )
            P[i] = 1 / (1 + math.exp(-max(-60.0, min(60.0, z))))
            B[i] = subject_band(P[i])
    return P, B


def sub_arrays(d, src, variant):
    """(es_c, es_n, ob, has subject, tiles) of source src; variant 'all' (all qualifying tiles after occluder
    rejection: the model), 'raw' (all qualifying tiles before it), 'best' (the sharpest zone, after rejection)
    or 'bbox' (the baseline: sharp_measure_u8 on the mask's bounding box)"""
    num = lambda k: pd.to_numeric(d[k], errors='coerce').to_numpy(float) if k in d else np.full(len(d), np.nan)
    has = (num(s_col(src, 'fa_s_conf')) > 0) & d[focus_abs.SRC_PREFIX[src][2]].fillna('').astype(str).ne('').to_numpy()
    if variant == 'bbox':
        p = BX[src]
        return num(p + 'es_c50'), num(p + 'es_n50'), num(p + 'ob_q25'), has, num(p + 'tiles_c')
    v = '_' + variant
    # raw: any qualifying tile before rejection counts (sm_tiles_meas, over the 16 grids; older CSVs: sm_tiles_q)
    tq = (
        num(sm_col(src, 'sm_tiles_meas'))
        if variant == 'raw' and sm_col(src, 'sm_tiles_meas') in d
        else num(sm_col(src, 'sm_tiles_q'))
    )
    return (
        num(sm_col(src, 'sm_es_c50' + v)),
        num(sm_col(src, 'sm_es_n50' + v)),
        num(sm_col(src, 'sm_ob_q25' + v)),
        has,
        tq,
    )


def auc(p, y):
    ok = np.isfinite(p)
    p, y = p[ok], y[ok]
    r = pd.Series(p).rank().to_numpy()
    n1, n0 = y.sum(), (1 - y).sum()
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else float('nan')


def p_for_auc(P, B):
    """p with the rule bands mapped to the bottom (nosubject / noedge / nodata count as fails)"""
    return np.where(np.isfinite(P), P, -1.0)


def src_view(d, src):
    """copy of d whose fa_s_* / fa_z_* / subj_box columns are source src's (for the YOLO rules and cppmodel)"""
    v = d.copy()
    for k, col in focus_abs.src_cols(src).items():
        v[k] = d[col] if col in d else np.nan
    for k in focus_abs.SUBJECT_KEYS:
        v[k] = pd.to_numeric(v[k], errors='coerce')
    return v


def on_subject(d, src):
    """bool array: the AF box sits on source src's subject (box centre inside its mask, cov >= 0.5, off <= 0.5)"""
    from field import subject_cpu

    out = np.zeros(len(d), bool)
    cov = pd.to_numeric(d[s_col(src, 'fa_s_cov')], errors='coerce').to_numpy(float)
    off = pd.to_numeric(d[s_col(src, 'fa_s_off')], errors='coerce').to_numpy(float)
    for i, (mk, box) in enumerate(zip(d.masks, d.af_box)):
        pm = json.loads(mk).get(src, '') if isinstance(mk, str) else ''
        u = subject_cpu.unpack_mask(pm)
        if u is None or not (cov[i] >= 0.5 and off[i] <= 0.5):
            continue
        cx, cy = int((box[0] + box[2]) / 2), int((box[1] + box[3]) / 2)
        if u[0] <= cx < u[2] and u[1] <= cy < u[3]:
            out[i] = bool(u[4][cy - u[1], cx - u[0]])
    return out


def afbox_rows(d, src):
    """cppmodel.classify_row input rows of d with source src's subject columns"""
    v = src_view(d, src)
    keys = [cppmodel.PREFIX + k for k in cppmodel.KEYS] + ['fa_tile75', 'fa_hf', 'iso'] + list(focus_abs.SUBJECT_KEYS)
    return v[[k for k in keys if k in v]].to_dict('records')


def lobo(groups, fn):
    """out-of-fold results of fn(train mask, test idx) -> (P, B) arrays over all rows"""
    n = len(groups)
    P, B = np.full(n, np.nan), np.empty(n, object)
    for gk in np.unique(groups):
        te = np.nonzero(groups == gk)[0]
        tr = np.ones(n, bool)
        tr[te] = False
        p, b = fn(tr, te)
        P[te], B[te] = p[te], b[te]
    return P, B


# ================================================================ select
def _load_features(path):
    df = pd.read_csv(path, keep_default_na=False, na_values=['', 'nan', 'NaN'])
    if 'error' in df:
        df = df[df.error.isna()].reset_index(drop=True)
    return df


def _manifest_join(df):
    fr = pd.read_csv(FRAMES)[['path', 'burst', 'af_box']]
    d = df.merge(fr, on='path', how='left')
    d['grp'] = d.dir.astype(str) + '/' + d.burst.astype(str)
    d['af_box'] = [tuple(float(x) for x in str(b).split(',')) if isinstance(b, str) else None for b in d.af_box]
    return d


def cmd_select(a):
    df = _manifest_join(_load_features(a.csv))
    rated = {l.strip() for l in open(f'{SET}/rated.txt') if l.strip()}
    d = df[(df.set == 'set') & ~df.id.isin(rated) & df.af_box.notna()].reset_index(drop=True)
    print(f'{len(d)} unrated set frames (of {int((df.set == "set").sum())}); ratings not read')
    grids = {}
    for z in (1, 2, 3):
        for c in (0.3, 0.5, 0.7):
            f = os.path.join(a.grid, f'sm_z{z}_c{c}.csv')
            if os.path.exists(f):
                grids[(z, c)] = pd.read_csv(f, keep_default_na=False, na_values=['', 'nan', 'NaN'])
    if not grids:
        sys.exit(f'no sm_z*_c*.csv in {a.grid} (run smgrid)')
    lab = {}
    for s in SRCS:
        on = on_subject(d, s)
        pb = [cppmodel.classify_row(r) for r in afbox_rows(d, s)]
        y = np.array([b in PASS for _, b in pb], int)
        lab[s] = (on, y)
        print(f'  {s:7s}: AF box on the subject in {int(on.sum())} frames, pseudo-label pass {int(y[on].sum())}')
    res = []
    for (z, c), g in sorted(grids.items()):
        dd = d.drop(columns=[x for x in d.columns if '_sm_' in x]).merge(g, on='id', how='left')
        for variant in ('best', 'all'):
            if variant == 'all' and z != 2:
                continue  # the all-tiles features do not depend on the zone size
            for s in SRCS:
                on, y = lab[s]
                cc, nn, ob, has, tiles = sub_arrays(dd, s, variant)
                sel = on & has
                idx = np.nonzero(sel)[0]
                if len(idx) < 20:
                    continue
                gs, ys = dd.grp.to_numpy()[idx], y[idx]
                cs_, ns_, os_, hs_, ts_ = cc[idx], nn[idx], ob[idx], has[idx], tiles[idx]
                P, B = lobo(
                    gs, lambda tr, te: subject_classify(cs_, ns_, os_, hs_, ts_, subject_coef(cs_, ns_, os_, ys, tr))
                )
                pred = np.isin(B, PASS).astype(int)
                res.append(
                    dict(
                        zone=z,
                        cover=c,
                        variant=variant,
                        source=s,
                        n=len(idx),
                        agree=float((pred == ys).mean()),
                        auc=auc(p_for_auc(P, B), ys),
                        tiles_med=float(np.nanmedian(ts_)),
                    )
                )
    r = pd.DataFrame(res)
    pd.set_option('display.width', 200)
    print('\nagreement with the AF-box mode (LOBO over unrated bursts) and AUC, per configuration and source:')
    piv = r.pivot_table(index=['variant', 'zone', 'cover'], columns='source', values=['agree', 'auc'])
    piv[('agree', 'mean')] = piv['agree'].mean(1)
    piv[('auc', 'mean')] = piv['auc'].mean(1)
    print(piv.round(3).to_string())
    best = piv.loc['best'].sort_values([('auc', 'mean'), ('agree', 'mean')], ascending=False)
    z, c = best.index[0]
    print(f'\nchosen (highest mean AUC over the sources, sharpest-zone variant): zone {z}, cover {c}')
    if a.out:
        r.to_csv(a.out, index=False)
        print(f'wrote {a.out}')


# ================================================================ eval
def _load_rated(a, df):
    """the rated frames as cpp_model.load joins them (ratings, manifest, box features from --box, YOLO features
    from --det under fa_s_*), plus this run's columns: Camera / Hybrid under their prefixes, this run's YOLO
    AF-box columns under my_fa_s_* / my_fa_z_* / my_subj_box, every Subject-mode and bbox column, masks"""
    mp = pd.read_csv(a.map)[['link', 'path']].rename(columns={'link': 'path', 'path': 'orig'})
    if a.dry:  # code-path test with random labels on the frames of rated.txt; the ratings file is not read
        ids = {l.strip() for l in open(f'{SET}/rated.txt') if l.strip()}
        meta = [json.loads(l) for l in open(f'{SET}/meta.jsonl')]
        links = [m['path'] for m in meta if m['id'] in ids]
        rr = np.random.default_rng(1)
        rt = mp[mp.path.isin(links)][['orig']].copy()
        rt['rating'] = rr.choice(
            ['sharp', 'slight', 'soft', 'wrongpart', 'nobird'], len(rt), p=[0.45, 0.2, 0.2, 0.1, 0.05]
        )
    else:
        rt = pd.read_csv(a.ratings, dtype={'rating': str}).fillna({'rating': ''})
        rt = rt.groupby('path').tail(1)
        rt = rt[rt.rating != ''][['path', 'rating']].rename(columns={'path': 'orig'})
    f = pd.read_csv(FRAMES).drop(columns=['rating'])
    b = pd.read_csv(a.box)
    if 'rc' in b:
        b = b[b.rc == 0]
    det = pd.read_csv(a.det)
    det = det[det.error.isna() | (det.error == '')] if 'error' in det else det
    d = f.merge(mp, on='path', how='left').merge(rt, on='orig', how='left')
    d = d.merge(b[['path'] + [c for c in b.columns if c in cppmodel.LIB_COLS]], on='path', how='left')
    d = d.drop(columns=[c for c in list(focus_abs.SUBJECT_KEYS) + ['subj_box'] if c in d]).merge(
        det[['dir', 'file'] + [k for k in focus_abs.SUBJECT_KEYS if k in det]], on=['dir', 'file'], how='left'
    )
    for k in focus_abs.SUBJECT_KEYS:
        d[k] = pd.to_numeric(d.get(k), errors='coerce')
    d['grp'] = d.dir.astype(str) + '/' + d.burst.astype(str)
    mine = df.rename(columns={c: 'my_' + c for c in focus_abs.src_cols('yolo').values() if c in df})
    drop = [c for c in mine.columns if c.startswith(cppmodel.PREFIX)] + [
        c
        for c in ('fa_tile75', 'fa_tiles', 'fa_hf', 'fa_sn', 'fa_ob', 'fa_obn', 'iso', 'dir', 'file', 'error', 'set')
        if c in mine
    ]
    d = d.merge(mine.drop(columns=drop), on='path', how='left')
    return d[d.rating.notna()].reset_index(drop=True)


def rated_view(r, src):
    """copy of the rated table whose fa_s_* / fa_z_* / subj_box and fa_sm_* / fa_bx_* columns are source src's
    of this run (YOLO: my_*; the Subject-mode and bbox columns are read by sub_arrays under the source's own
    prefix, which for YOLO is fa_sm_ / fa_bx_ already)"""
    v = r.copy()
    for k, col in focus_abs.src_cols(src).items():
        c = ('my_' + col) if src == 'yolo' else col
        v[k] = v[c] if k == 'subj_box' else pd.to_numeric(v[c], errors='coerce')
        if src == 'yolo':
            v[col] = v[k]
    return v


def cmd_eval(a):
    import cpp_model as CM

    CM.rng = np.random.default_rng(20260926)
    df = _load_features(a.csv)
    if a.sm:
        gsm = pd.read_csv(a.sm, keep_default_na=False, na_values=['', 'nan', 'NaN'])
        df = df.drop(columns=[c for c in gsm.columns if c != 'id' and c in df]).merge(gsm, on='id', how='left')
    r = _load_rated(a, df[df.set == 'set'])
    y = (r.rating == 'sharp').to_numpy(int)
    g = r.grp.to_numpy()
    n = len(r)
    wp = (r.rating == 'wrongpart').to_numpy()
    out = []

    def say(s=''):
        print(s, flush=True)
        out.append(s)

    say(
        f'{n} rated frames ({y.sum()} sharp, {wp.sum()} wrongpart) in {len(np.unique(g))} bursts; features {a.csv}'
        + (f' + {a.sm}' if a.sm else '')
        + f'; box {a.box}; det {a.det}'
    )
    say(f"rated frames without this run's features: {int(r['sources'].isna().sum())}")
    # box stage of every AF-box row (cpp_model.py 'fa4 + legacy p, contrast band'): contrast band refitted per
    # fold, p_bird from the legacy-lib box p
    _, lg = CM.views(r)
    p_lg, _ = CM.fa2_stage(lg)
    lp = np.where(np.isfinite(p_lg), CM.logit(p_lg), np.nan)
    res = {}

    def afbox_oof(v):
        has = (v.fa_s_bbn >= focus_abs.OB_MIN_N).to_numpy()
        ob, bf, bb = (v[k].to_numpy(float) for k in ('fa_s_ob25', 'fa_s_bf25', 'fa_s_bb'))

        def fn(tr, te):
            pc, bc = CM.contrast_stage(r, CM.contrast_coef(r, y, tr))
            P = CM.p_sets(CM.fit_sets(lp, ob, bf, bb, y, tr & has), lp, ob, bf, bb)
            return CM.det_bands(v, pc, bc, P)

        return lobo(g, fn)

    ship, ref = 'YOLO AF box (shipped, det_ncnn32)', 'YOLO AF box LOBO (det_ncnn32)'
    leg = cppmodel.legacy_fa(r)
    rows = []
    for i, x in enumerate(r.to_dict('records')):
        row = {cppmodel.PREFIX + k: x.get(k) for k in cppmodel.KEYS}
        row.update({k: v[i] for k, v in leg.items()}, iso=x['iso'], **{k: x[k] for k in focus_abs.SUBJECT_KEYS})
        rows.append(row)
    pb = [cppmodel.classify_row(x) for x in rows]
    res[ship] = (np.array([p for p, _ in pb], float), np.array([b for _, b in pb], object))
    res[ref] = afbox_oof(r)
    views = {s: rated_view(r, s) for s in SRCS}
    for s in SRCS:
        res[f'{s} AF box LOBO'] = afbox_oof(views[s])

    def shipped_on(v):
        """the shipped YOLO AF-box rule (focus_abs.P_COEF, no refit) on view v's subject columns, in sample"""
        rr = []
        for i, x in enumerate(v.to_dict('records')):
            row = {cppmodel.PREFIX + k: x.get(k) for k in cppmodel.KEYS}
            row.update({k: vv[i] for k, vv in leg.items()}, iso=x['iso'], **{k: x[k] for k in focus_abs.SUBJECT_KEYS})
            rr.append(row)
        q = [cppmodel.classify_row(x) for x in rr]
        return np.array([p for p, _ in q], float), np.array([b for _, b in q], object)

    ship_run = f'yolo AF box shipped coef [{a.tag}]'
    res[ship_run] = shipped_on(views['yolo'])
    s1_rows = []
    if a.s1:
        # the YOLO AF-box columns of a second features run (the bird-only detector, subject model s1)
        s1 = _load_features(a.s1)
        yc = [c for c in focus_abs.src_cols('yolo').values() if c in s1]
        r1 = r[['path']].merge(
            s1[['path'] + yc].rename(columns={c: 's1_' + c for c in yc}), on='path', how='left', indicator=True
        )
        v1 = r.copy()
        for k, col in focus_abs.src_cols('yolo').items():
            v1[k] = (
                r1['s1_' + col].to_numpy()
                if k == 'subj_box'
                else pd.to_numeric(r1['s1_' + col], errors='coerce').to_numpy()
            )
        say(f'second YOLO run {a.s1}: rated frames without it {int((r1["_merge"] != "both").sum())}')
        s1_rows = [f'yolo AF box LOBO [{a.s1_tag}]', f'yolo AF box shipped coef [{a.s1_tag}]']
        res[s1_rows[0]] = afbox_oof(v1)
        res[s1_rows[1]] = shipped_on(v1)
    coefs_full = {}
    for s in SRCS:
        for variant in (MODEL_VARIANT, 'raw', 'best', 'bbox'):
            cc, nn, ob, has, tiles = sub_arrays(views[s], s, variant)
            res[f'{s} Subject' + ('' if variant == MODEL_VARIANT else f' [{variant}]')] = lobo(
                g, lambda tr, te: subject_classify(cc, nn, ob, has, tiles, subject_coef(cc, nn, ob, y, tr))
            )
            if variant == MODEL_VARIANT:
                coefs_full[s] = subject_coef(cc, nn, ob, y, np.ones(n, bool))

    def metrics(name):
        P, B = res[name]
        pred = np.isin(B, PASS).astype(int)
        acc = float((pred == y).mean())
        ci = CM.boot(lambda i: (pred[i] == y[i]).mean(), g, a.boot)
        kept = float(pred[y == 1].mean())
        caught = float((pred[wp] == 0).mean()) if wp.any() else float('nan')
        s = (
            f'{name:32s} {acc:.3f} [{ci[0]:.3f}, {ci[1]:.3f}]  AUC {auc(p_for_auc(P, B), y):.3f}  kept {kept:.3f}  '
            f'wrongpart caught {caught:.3f}  pass {pred.mean():.3f}'
        )
        for rn in (ship, ref):
            if name == rn:
                continue
            pr = np.isin(res[rn][1], PASS).astype(int)
            dd = acc - float((pr == y).mean())
            dci = CM.boot(lambda i: (pred[i] == y[i]).mean() - (pr[i] == y[i]).mean(), g, a.boot)
            s += f'  vs {"shipped" if rn == ship else "ref"} {dd:+.3f} [{dci[0]:+.3f}, {dci[1]:+.3f}]'
        return s

    say(
        f'\nall-fail classifier {1 - y.mean():.3f}. Columns: accuracy [95 % CI, {a.boot} cluster-bootstrap '
        f'resamples over bursts], AUC of the final p (rule bands at the bottom), kept = sharp-rated frames passed, '
        f'wrongpart caught = wrongpart-rated frames failed, pass rate; paired accuracy differences [CI] against the '
        f'shipped YOLO AF-box row (in sample) and its LOBO twin (ref).'
    )
    say('\n== AF-box mode (fa4 + legacy p, contrast band; P_COEF refitted per fold on each source\'s masks)')
    for k in [ship, ref] + [f'{s} AF box LOBO' for s in SRCS] + [ship_run] + s1_rows:
        say(metrics(k))

    def paired(na, nb):
        pa, pb = (np.isin(res[x][1], PASS).astype(int) for x in (na, nb))
        dd = float((pa == y).mean() - (pb == y).mean())
        dci = CM.boot(lambda i: (pa[i] == y[i]).mean() - (pb[i] == y[i]).mean(), g, a.boot)
        nd = int((pa != pb).sum())
        return f'  {na} vs {nb}: {dd:+.3f} [{dci[0]:+.3f}, {dci[1]:+.3f}], {nd} frames change band pass/fail'

    if s1_rows:
        say(f'\n== YOLO subject model {a.tag} against {a.s1_tag} (paired, same frames)')
        say(paired('yolo AF box LOBO', s1_rows[0]))
        say(paired(ship_run, s1_rows[1]))
        say(paired(ship_run, ship))
    say(
        '\n== Subject mode: all qualifying tiles after occluder rejection (the model), [raw] all tiles before it, '
        '[best] the sharpest zone, [bbox] baseline (sharp_measure_u8 on the mask\'s bounding box); logistic '
        'refitted per fold'
    )
    for s in SRCS:
        for k in (f'{s} Subject', f'{s} Subject [raw]', f'{s} Subject [best]', f'{s} Subject [bbox]'):
            say(metrics(k))
    say('\n== the 8 lagged-box frames (out-of-fold bands; "recovered" = sharp-rated, AF box fails, Subject passes)')
    idx = {i: k for k, i in enumerate(r['id'])}
    for lid in LAGGED:
        k = idx.get(lid)
        if k is None:
            say(f'  {lid}: not among the rated frames')
            continue
        parts = [f'rating {r.rating[k]}', f'shipped {res[ship][1][k]}']
        for s in SRCS:
            ab, sb = res[f'{s} AF box LOBO'][1][k], res[f'{s} Subject'][1][k]
            ap_, sp_ = res[f'{s} AF box LOBO'][0][k], res[f'{s} Subject'][0][k]
            rec = ' recovered' if y[k] == 1 and sb in PASS and ab not in PASS else ''
            parts.append(f'{s} box {ab} {ap_:.3f} / subject {sb} {sp_:.3f}{rec}')
        say(f'  {lid}: ' + '; '.join(parts))
    say('\n== full-data coefficients (all rated frames)')
    pc_full = {}
    for s in SRCS:
        v = views[s]
        has = (v.fa_s_bbn >= focus_abs.OB_MIN_N).to_numpy()
        ob, bf, bb = (v[k].to_numpy(float) for k in ('fa_s_ob25', 'fa_s_bf25', 'fa_s_bb'))
        pc_full[s] = CM.fit_sets(lp, ob, bf, bb, y, has)
    snip = [
        '# fitted by analysis-scripts/focus_abs/subject_mode.py eval on the rated frames (full data)',
        'P_COEF_FIT = {',
    ]
    for s in SRCS:
        snip.append(f"    '{s}': {{")
        snip += [f"        {k!r}: ({', '.join(f'{x:.4f}' for x in c)})," for k, c in pc_full[s].items()]
        snip.append('    },')
    snip += ['}', 'SUBJECT_COEF = {']
    snip += [f"    '{s}': dict(" + ', '.join(f'{k}={v:.5f}' for k, v in coefs_full[s].items()) + '),' for s in SRCS]
    snip.append('}')
    for l in snip:
        say(l)
    if a.snippet:
        open(a.snippet, 'w').write('\n'.join(snip) + '\n')
    say(
        '\n== extra frames (park1 R52_6464-6467; R52_6465 must not rate sharp with Camera or Hybrid), full-data '
        'coefficients'
    )
    ex = df[df.set == 'extra'].reset_index(drop=True)
    for i in range(len(ex)):
        e1 = ex.iloc[[i]].reset_index(drop=True)
        parts = []
        for s in SRCS:
            v = src_view(e1, s)
            P0 = focus_abs.P_COEF
            focus_abs.P_COEF = pc_full[s]
            try:
                abp, ab = cppmodel.classify_row(afbox_rows(v, 'yolo')[0])
            finally:
                focus_abs.P_COEF = P0
            cc, nn, ob, has, tiles = sub_arrays(e1, s, MODEL_VARIANT)
            P, B = subject_classify(cc, nn, ob, has, tiles, coefs_full[s])
            parts.append(f'{s} box {ab} (p {abp:.3f}) / subject {B[0]} (p {P[0]:.3f})')
            if s == 'yolo':
                pp, sb = cppmodel.classify_row(afbox_rows(v, 'yolo')[0])
                parts.append(f'yolo box with the shipped coef {sb} (p {pp:.3f})')
        say(f'  {ex.id[i]}: ' + '; '.join(parts))
    if a.report:
        open(a.report, 'w').write('\n'.join(out) + '\n')
        print(f'\nwrote {a.report}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('features')
    p.add_argument('--set', default=SET)
    p.add_argument('--extra', default=EXTRA)
    p.add_argument('--out', default=f'{OUTD}/features.csv')
    p.add_argument('-j', type=int, default=8)
    p = sp.add_parser('smgrid')
    p.add_argument('--csv', default=f'{OUTD}/features.csv')
    p.add_argument('--zone', type=int, required=True)
    p.add_argument('--cover', type=float, required=True)
    p.add_argument('--out', required=True)
    p.add_argument('-j', type=int, default=8)
    p = sp.add_parser('select')
    p.add_argument('--csv', default=f'{OUTD}/features.csv')
    p.add_argument('--grid', default=OUTD)
    p.add_argument('--out')
    p = sp.add_parser('eval')
    p.add_argument('--csv', default=f'{OUTD}/features.csv')
    p.add_argument('--sm', help='Subject-mode columns of the chosen configuration (smgrid CSV), when not the default')
    p.add_argument('--ratings', default=f'{SSD}/focus_acc/ratings_mapped.csv')
    p.add_argument('--map', default=f'{SSD}/testsel/testsel_map.csv')
    p.add_argument('--box', default=f'{SSD}/subject_cpu/box_v3.csv')
    p.add_argument('--det', default=f'{SSD}/testsel_work/det_ncnn32.csv')
    p.add_argument('--boot', type=int, default=2000)
    p.add_argument('--report', default=f'{OUTD}/eval_report.txt')
    p.add_argument('--snippet', default=f'{OUTD}/coef_snippet.py')
    p.add_argument('--tag', default='this run', help='name of the features run in the report (e.g. s2)')
    p.add_argument(
        '--s1', help='a second features CSV whose YOLO AF-box columns are compared (e.g. the bird-only s1 run)'
    )
    p.add_argument('--s1-tag', default='s1')
    p.add_argument(
        '--dry',
        action='store_true',
        help='random labels instead of the ratings (tests the code paths '
        'without looking at the ratings); writes nothing unless --report / --snippet are given',
    )
    a = ap.parse_args()
    if a.cmd == 'eval' and a.dry:
        a.report = a.report if a.report != f'{OUTD}/eval_report.txt' else None
        a.snippet = a.snippet if a.snippet != f'{OUTD}/coef_snippet.py' else None
    {'features': cmd_features, 'smgrid': cmd_smgrid, 'select': cmd_select, 'eval': cmd_eval}[a.cmd](a)


if __name__ == '__main__':
    main()
