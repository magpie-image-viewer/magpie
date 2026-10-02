"""Phase B POST HOC checks asked by the coordinator (not part of the pre-declared primary):
 a. REF crops that missed the head: (i) per-rater notes / REF calls; (ii) geometry - stage2.py cropped the REF 768 px
    around the stage-1 1:1-panel centre (AF box / predicted head), while ordinary crops sit on the rater-marked head
    cells; the crop rectangles are recomputed with stage2.py's own code path (read-only), checked against the stage-2
    JPEG sizes and, for a sample, against fresh crops of the raws; then REF vs ordinary crop of the same frame
    (and vs the nearest ordinary frame) are compared: how often and how far apart; the primary is re-run without
    the affected bursts.
 b. Misplaced ordinary crops: not_in_crop / cut_off rates per burst and rater, notes; primary without flagged bursts.
 c. Crop size: sharp share vs crop megapixels (a rater that is an agent may see images > ~1.15 MP downscaled); within
    (burst, rater) strata; crop size by arm; primary restricted to crops <= 1.15 MP.
Outputs: posthoc.txt (stdout), crops_geometry.csv (B, frame, kind, rect, MP; no blind IDs),
         ../phaseB_keyed/posthoc_flags_keyed.csv (flags with IDs; stays outside the repo).
Usage: python3 posthoc.py > posthoc.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, re, sys
import numpy as np, pandas as pd
from PIL import Image

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/park/an')
sys.path.insert(0, PATHS.REPO)
import stage2 as ST  # noqa: E402  (only its read_ratings / geometry helpers; main() is never called)
import blind as BL  # noqa: E402
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402
from load import load  # noqa: E402
from common import (
    A,
    Bs,
    OUT,
    KEYED,
    S2,
    KEY,
    stage1,
    stage2,
    burst_table,
    perm_test,
    boot_ci,
    exact_run_perm,
    fmt_ci,
    strat_perm,
)

pd.set_option('display.width', 250)
pd.set_option('display.max_rows', 400)
pd.set_option('display.max_colwidth', 140)
NP = 20000
MPT = 1.15


def geometry():
    """recompute every stage-2 crop rectangle exactly as stage2.py main() did (same inputs, same code), no writing."""
    Bq, Fq = ST.read_ratings()
    key = pd.read_csv(KEY + 'blind_key.csv', dtype={'id': str})
    main_b = Bq[Bq.kind == 'main'].copy().merge(key[['id', 'B', 'set']], on='id')
    sel = main_b[main_b.t0.notna() & (main_b.af_on_bird_pre.astype(str).str.lower() == 'yes')].copy()
    sel['t0'] = sel.t0.astype(int)
    f = load()
    f = f[f.B.isin(sel.B)]
    rows = []
    for _, s in sel.iterrows():
        g = f[f.B == s.B].sort_values('j').reset_index(drop=True)
        cs = BL.centres(g)
        rr = Fq[(Fq.id == s.id) & (Fq.frame >= s.t0 - 2) & (Fq.frame <= s.t0 + 14)]
        for k, fr in rr.groupby('frame'):
            k = int(k)
            if k >= len(g):
                continue
            zones = [z for z in fr.head_zone.dropna() if z in ST.ZONES]
            one = (fr.source == '1to1').any()
            if not zones and not one:
                continue
            cx, cy, sz, b, kd, (bcx, bcy) = cs[k]
            wide = min(max(3 * BL.FP, 1.3 * sz), BL.H)
            RW = BL.clampbox(bcx, bcy, wide, wide)
            cw = (RW[2] - RW[0]) / 3
            rects = [
                (
                    RW[0] + ST.ZONES[z][0] * cw,
                    RW[1] + ST.ZONES[z][1] * cw,
                    RW[0] + (ST.ZONES[z][0] + 1) * cw,
                    RW[1] + (ST.ZONES[z][1] + 1) * cw,
                )
                for z in zones
            ]
            grow = cw
            if one:
                R1 = BL.clampbox(cx, cy, BL.FP, BL.FP)
                rects.append(R1)
                if not zones:
                    grow = BL.FP
            x0, y0 = min(r[0] for r in rects) - grow, min(r[1] for r in rects) - grow
            x1, y1 = max(r[2] for r in rects) + grow, max(r[3] for r in rects) + grow
            # centre of the marked target (cells / 1:1 panel) before growing = best available head position
            tx, ty = (
                (min(r[0] for r in rects) + max(r[2] for r in rects)) / 2,
                (min(r[1] for r in rects) + max(r[3] for r in rects)) / 2,
            )
            side = min(max(512, x1 - x0, y1 - y0), 1400)
            R = BL.clampbox((x0 + x1) / 2, (y0 + y1) / 2, side, side)
            rows.append(
                dict(
                    id=s.id,
                    B=s.B,
                    frame=k,
                    kind='frame',
                    x0=R[0],
                    y0=R[1],
                    x1=R[2],
                    y1=R[3],
                    tx=tx,
                    ty=ty,
                    zones=';'.join(sorted(set(zones))),
                    one=int(one),
                    dir=g.dir.iloc[k],
                    file=g.file.iloc[k],
                    cw=cw if zones else np.nan,
                    want=max(x1 - x0, y1 - y0),
                )
            )
        lo = max(0, s.t0 - 8)
        cand = g[(g.j >= lo) & (g.j < s.t0) & (g.af_mode == 'single') & (g.af_boxes != '0,0,0,0')]
        if len(cand):
            mr = Fq[
                (Fq.id == s.id)
                & (Fq.kind == 'main')
                & (Fq.rater == s.rater)
                & (Fq.rating == 'sharp')
                & (Fq.source == '1to1')
                & (Fq.frame < s.t0)
            ]
            ks = sorted(set(mr.frame.astype(int)) & set(cand.j))
            how = 'stage-1 sharp 1to1' if ks else 'max es_rel'
            k = (
                ks[-1]
                if ks
                else int(cand.loc[cand.es_rel.idxmax(), 'j'])
                if cand.es_rel.notna().any()
                else int(cand.j.iloc[-1])
            )
            cx, cy, sz, b, kd, _ = cs[k]
            R = BL.clampbox(cx, cy, 768, 768)
            bb = b if b is not None else [np.nan] * 4
            sq = b is not None and abs((b[2] - b[0]) - (b[3] - b[1])) <= 0.02 * max(b[2] - b[0], b[3] - b[1])
            rows.append(
                dict(
                    id=s.id,
                    B=s.B,
                    frame=k,
                    kind='ref',
                    x0=R[0],
                    y0=R[1],
                    x1=R[2],
                    y1=R[3],
                    tx=cx,
                    ty=cy,
                    zones='',
                    one=1,
                    dir=g.dir.iloc[k],
                    file=g.file.iloc[k],
                    ref_how=how,
                    ref_box='head' if sq else 'body',
                    ref_boxw=bb[2] - bb[0],
                )
            )
    return pd.DataFrame(rows), sel


def pixel_check(G, n=24, seed=5):
    """fresh crop of the raw at the recomputed rect vs the stage-2 JPEG (label strip removed): Pearson r."""
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(G), n, replace=False)
    out = []
    for i in idx:
        q = G.iloc[i]
        _, jpg = af_bird.read_cr3(os.path.join(BL.RAW, q.dir, q.file))
        a = np.asarray(tjdec.decode(jpg, (int(q.x0), int(q.y0), int(q.x1), int(q.y1)), gray=True), float)
        name = f'{q.id}/{q.id}_REF_f{q.frame:02d}.jpg' if q.kind == 'ref' else f'{q.id}/{q.id}_f{q.frame:02d}.jpg'
        im = np.asarray(Image.open(S2 + name).convert('L'), float)[20:, :]
        h, w = min(a.shape[0], im.shape[0]), min(a.shape[1], im.shape[1])
        out.append((q.kind, np.corrcoef(a[:h, :w].ravel(), im[:h, :w].ravel())[0, 1], a.shape == im.shape))
    return out


def pair_check(G):
    """REF vs ordinary crop of the same frame: offset from the recomputed rects, verified on the JPEGs by correlating
    the REF image with the ordinary image's pixels at the predicted overlap."""
    ref = G[G.kind == 'ref']
    fr = G[G.kind == 'frame']
    rows = []
    for _, r in ref.iterrows():
        m = fr[(fr.id == r.id) & (fr.frame == r.frame)]
        same = len(m) > 0
        if same:
            o = m.iloc[0]
        else:
            c = fr[fr.id == r.id]
            if not len(c):
                rows.append(dict(id=r.id, B=r.B, same=False, dist_frames=np.nan))
                continue
            o = c.iloc[(c.frame - r.frame).abs().argsort().iloc[0]]
        rc = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
        oc = ((o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2)
        dx, dy = oc[0] - rc[0], oc[1] - rc[1]
        ix = max(0, min(r.x1, o.x1) - max(r.x0, o.x0)) * max(0, min(r.y1, o.y1) - max(r.y0, o.y0))
        tin = (r.x0 <= o.tx <= r.x1) and (r.y0 <= o.ty <= r.y1)  # marked head target inside the REF crop
        tin_m = (r.x0 + 64 <= o.tx <= r.x1 - 64) and (r.y0 + 64 <= o.ty <= r.y1 - 64)  # ... with a 64 px margin
        verify = np.nan
        if same and ix > 0:
            a = np.asarray(Image.open(S2 + f'{r.id}/{r.id}_REF_f{r.frame:02d}.jpg').convert('L'), float)[20:, :]
            b = np.asarray(Image.open(S2 + f'{r.id}/{r.id}_f{r.frame:02d}.jpg').convert('L'), float)[20:, :]
            X0, Y0, X1, Y1 = max(r.x0, o.x0), max(r.y0, o.y0), min(r.x1, o.x1), min(r.y1, o.y1)
            pa = a[int(Y0 - r.y0) : int(Y1 - r.y0), int(X0 - r.x0) : int(X1 - r.x0)]
            pb = b[int(Y0 - o.y0) : int(Y1 - o.y0), int(X0 - o.x0) : int(X1 - o.x0)]
            h, w = min(pa.shape[0], pb.shape[0]), min(pa.shape[1], pb.shape[1])
            if h > 16 and w > 16:
                verify = np.corrcoef(pa[:h, :w].ravel(), pb[:h, :w].ravel())[0, 1]
        rows.append(
            dict(
                id=r.id,
                B=r.B,
                same=same,
                dist_frames=abs(o.frame - r.frame),
                dx=dx,
                dy=dy,
                dist=np.hypot(dx, dy),
                overlap_ref=ix / ((r.x1 - r.x0) * (r.y1 - r.y0)),
                target_in_ref=tin,
                target_in_ref_m64=tin_m,
                tdist=np.hypot(o.tx - rc[0], o.ty - rc[1]),
                verify_r=verify,
                ref_box=r.ref_box,
                ref_how=r.ref_how,
            )
        )
    return pd.DataFrame(rows)


REFMISS = re.compile(
    r'(misplac|no bird identifiable|only leaves|only stems)', re.I
)  # placement words in a cant_judge REF note


def main():
    b, _ = stage1()
    r, asg, k2 = stage2()
    o, pr, s = burst_table()
    print('=' * 110)
    print('a. REF crops')
    print('=' * 110)
    G, sel = geometry()
    G['w'] = G.x1 - G.x0
    G['h'] = G.y1 - G.y0
    sz = []
    for _, q in G.iterrows():
        name = f'{q.id}/{q.id}_REF_f{q.frame:02d}.jpg' if q.kind == 'ref' else f'{q.id}/{q.id}_f{q.frame:02d}.jpg'
        sz.append(Image.open(S2 + name).size)
    G['jw'] = [a for a, _ in sz]
    G['jh'] = [c for _, c in sz]
    man = pd.read_csv(S2 + 'manifest_stage2.csv', dtype={'id': str})
    mm = man.merge(G[['id', 'frame', 'kind']], how='outer', indicator=True)
    print(
        f'recomputed rects: {len(G)} (manifest {len(man)}; unmatched {(mm._merge != "both").sum()}); '
        f'rect side == JPEG width in {(G.w == G.jw).sum()}/{len(G)}, JPEG height == side + 20 in {(G.jh == G.h + 20).sum()}/{len(G)}'
    )
    pc = pixel_check(G)
    print(
        'pixel check, fresh raw crop at the recomputed rect vs stage-2 JPEG: r = '
        + ', '.join(f'{k}:{v:.3f}' for k, v, _ in pc)
        + f'; min r {min(v for _, v, _ in pc):.3f}'
    )
    P = pair_check(G)
    for c in ('same', 'target_in_ref', 'target_in_ref_m64'):
        P[c] = P[c].astype(float)
    ref = G[G.kind == 'ref']
    print(
        f'\nREF selection: {ref.ref_how.value_counts().to_dict()}; REF frame box: {ref.ref_box.value_counts().to_dict()}'
    )
    sp = P[P.same == 1]
    print(f'REF frame also an ordinary stage-2 image: {len(sp)}/{len(P)} bursts')
    print(
        f'  centre offset REF vs ordinary crop (px, at 8192 wide): median {sp.dist.median():.0f}, IQR '
        f'{sp.dist.quantile(0.25):.0f}-{sp.dist.quantile(0.75):.0f}, max {sp.dist.max():.0f}; offset > 100 px in '
        f'{(sp.dist > 100).sum()}, > 384 px (half a REF side) in {(sp.dist > 384).sum()}'
    )
    print(
        f'  share of the REF area inside the ordinary crop: median {sp.overlap_ref.median():.2f}, < 0.5 in {(sp.overlap_ref < 0.5).sum()}'
    )
    print(
        f'  pixel verification of the predicted overlap (REF JPEG vs ordinary JPEG): r median {sp.verify_r.median():.3f}, '
        f'min {sp.verify_r.min():.3f} (n {sp.verify_r.notna().sum()})'
    )
    print(
        f'  rater-marked head target (cells / 1:1 panel centre) inside the REF crop: {int(sp.target_in_ref.sum())}/{len(sp)}; '
        f'inside with a 64 px margin {int(sp.target_in_ref_m64.sum())}/{len(sp)}'
    )
    op = P[(P.same == 0) & P.dist_frames.notna()]
    print(
        f'REF frame not an ordinary image: {len(op)} bursts; nearest ordinary frame {op.dist_frames.median():.0f} frames away '
        f'(max {op.dist_frames.max():.0f}); head target of that frame inside the REF crop {int(op.target_in_ref.sum())}/{len(op)}'
    )
    print(
        f'all bursts: target distance from REF centre median {P.tdist.median():.0f} px, > 384 px in {(P.tdist > 384).sum()}/{P.tdist.notna().sum()}'
    )
    print(
        'by REF-frame box kind: target inside the REF crop',
        P.groupby('ref_box').target_in_ref.agg(['sum', 'size']).to_dict('index'),
    )
    # rater notes on the REF
    R = r[r.kind == 'ref'].copy()
    # REF missed the head = the rater could not judge the REF because the head is outside / cut by the crop (reason
    # not_in_crop or cut_off), or the note says the crop shows no bird / only leaves / stems / 'misplaced'
    R['miss'] = R.rating.eq('cant_judge') & (
        R.reason.isin(['not_in_crop', 'cut_off'])
        | R.notes.fillna('').str.contains(REFMISS.pattern.replace('(', '(?:', 1), case=False)
    )
    print(
        f'\nREF calls (all rater x REF, {len(R)}): {R.rating.value_counts().to_dict()}; cant_judge reasons '
        f'{R[R.rating == "cant_judge"].reason.value_counts().to_dict()}'
    )
    rm = R.groupby('id').agg(miss_any=('miss', 'any'), miss_n=('miss', 'sum'), n_r=('miss', 'size'))
    print(
        f'bursts whose REF a rater reports as missing the head (not_in_crop / cut_off / note): {int(rm.miss_any.sum())}/{len(rm)}'
    )
    P = P.merge(rm, left_on='id', right_index=True, how='left')
    print('geometry vs notes (target inside REF crop x rater reports REF missed head):')
    print(pd.crosstab(P.target_in_ref, P.miss_any).to_string())
    cal_ids = set(asg[asg.calibration == 1].id)
    id2B = dict(zip(b.id, b.B))
    print(
        'calibration bursts (B), REF miss calls by 4 raters:',
        {int(id2B[i]): int(v) for i, v in rm.loc[sorted(cal_ids)].miss_n.items()},
    )
    print(
        R[R.miss]
        .assign(B=R[R.miss].id.map(id2B))[['rater', 'order', 'B', 'rating', 'reason', 'notes']]
        .sort_values('B')
        .to_string(index=False)
    )
    R[R.miss][['rater', 'order', 'id', 'rating', 'reason', 'notes']].assign(B=R[R.miss].id.map(id2B)).to_csv(
        KEYED + 'ref_miss_notes_keyed.csv', index=False
    )
    miss_ids = set(rm.index[rm.miss_any])
    geo_ids = set(P[P.target_in_ref == 0].id)
    print(
        f'\nprimary sample bursts with a REF miss (notes): {len(set(o.id) & miss_ids)} '
        f'(TS-2 {len(set(o[o.arm == 0].id) & miss_ids)}, TS+2 {len(set(o[o.arm == 1].id) & miss_ids)}); '
        f'geometry miss: {len(set(o.id) & geo_ids)} (TS-2 {len(set(o[o.arm == 0].id) & geo_ids)}, TS+2 {len(set(o[o.arm == 1].id) & geo_ids)})'
    )

    def rerun(oo, label):
        if oo.arm.nunique() < 2:
            print(f'{label:62s} one arm empty')
            return
        y, g = oo.share.values, oo.arm.values
        d, p, _ = perm_test(y, g, n=NP)
        ci = boot_ci(y, g)
        rl = oo.groupby('run').agg(y=('share', 'mean'), arm=('arm', 'first'))
        dr, prun, nsp = exact_run_perm(rl.y.values, rl.arm.values)
        print(
            f'{label:62s} n {int((g == 0).sum())}/{int(g.sum())}  TS-2 {y[g == 0].mean():.3f} TS+2 {y[g == 1].mean():.3f}  '
            f'diff {d:+.3f} {fmt_ci(ci)} p {p:.3f}; runs {int((rl.arm == 0).sum())}/{int(rl.arm.sum())} diff {dr:+.3f} exact p {prun:.3f}'
        )

    print('\nPOST HOC re-runs of the primary (>= 5 judged):')
    rerun(o, 'primary as declared')
    rerun(o[~o.id.isin(miss_ids)], 'a1 drop bursts whose REF missed the head (rater notes)')
    rerun(o[~o.id.isin(geo_ids)], 'a2 drop bursts whose REF crop misses the marked head target')
    rerun(o[~o.id.isin(miss_ids | geo_ids)], 'a1+a2')

    print('\n' + '=' * 110)
    print('b. misplaced ordinary crops')
    print('=' * 110)
    F = r[r.kind == 'frame'].copy()
    F['nic'] = F.reason.isin(['not_in_crop', 'cut_off']).astype(int)
    F['mis_note'] = F.notes.fillna('').str.contains(
        r'misplac|only body and tail|crop shows (?:tail|red undertail|back)', case=False
    )
    cb = (
        F.groupby(['id', 'rater']).agg(n=('frame', 'size'), nic=('nic', 'sum'), notes=('mis_note', 'sum')).reset_index()
    )
    cb['rate'] = cb.nic / cb.n
    print(
        f'not_in_crop + cut_off: {int(F.nic.sum())}/{len(F)} ordinary images ({F.nic.mean():.3f}); by rater '
        f'{F.groupby("rater").nic.mean().round(3).to_dict()}'
    )
    flag = cb[(cb.nic >= 3) | ((cb.rate >= 0.3) & (cb.nic >= 2)) | (cb.notes > 0)].sort_values('nic', ascending=False)
    print('bursts flagged (>= 3 not_in_crop/cut_off, or >= 30 % with >= 2, or a misplacement note):')
    print(flag.assign(B=flag.id.map(id2B)).drop(columns='id').to_string(index=False))
    flag.assign(B=flag.id.map(id2B)).to_csv(KEYED + 'misplaced_flags_keyed.csv', index=False)
    mis_ids = set(flag[(flag.nic >= 3) | ((flag.rate >= 0.3) & (flag.nic >= 2))].id)
    print(
        'strict flag set (count rule only), B:',
        sorted(int(id2B[i]) for i in mis_ids),
        'settings:',
        sorted(b[b.id.isin(mis_ids)].set.tolist()),
        'runs:',
        sorted(b[b.id.isin(mis_ids)].run.tolist()),
    )
    print(
        '  in the primary sample (B):',
        {int(id2B[i]): ('TS+2' if int(o[o.id == i].arm.iloc[0]) else 'TS-2') for i in mis_ids & set(o.id)},
    )
    # does the not_in_crop/cut_off share differ by arm? (TS+-2 sample before the judged rule, window frames)
    Fw = F.merge(s[['id', 't0', 'set']], on='id')
    Fw = Fw[(Fw.frame >= Fw.t0) & (Fw.frame <= Fw.t0 + 14)]
    ab = Fw.groupby('id').agg(nic=('nic', 'mean'), set=('set', 'first')).reset_index()
    ab['arm'] = (ab.set == Bs).astype(int)
    d, p, _ = perm_test(ab.nic.values, ab.arm.values, n=NP)
    print(
        f'per-burst not_in_crop/cut_off share of window images, TS+-2 sample: TS-2 {ab[ab.arm == 0].nic.mean():.3f} '
        f'(n {int((ab.arm == 0).sum())}) TS+2 {ab[ab.arm == 1].nic.mean():.3f} (n {int(ab.arm.sum())}) diff {d:+.3f} p {p:.3f}'
    )
    # mechanism: the 1400 px cap. A crop wanted 3 cells (+ margins) wide; with a large wide panel (big AF box, close
    # bird, 1.4x) the wanted side exceeds 1400 and the crop is cut to 1400 around the union's centre -> the one-cell
    # safety margin is lost and an off-by-one cell call puts the head outside.
    gg = G[G.kind == 'frame'][['id', 'frame', 'cw', 'want']]
    Fc = F.merge(gg, on=['id', 'frame'])
    Fc['capped'] = Fc.want > 1400
    print(
        'not_in_crop/cut_off by crop capping (wanted side > 1400 px):',
        Fc.groupby('capped').nic.agg(['mean', 'sum', 'size']).round(3).to_dict('index'),
    )
    Fc['cwb'] = pd.cut(Fc.cw, [0, 300, 400, 467, 600, 3000])
    print(
        '... by wide-panel cell size (px):',
        Fc.groupby('cwb', observed=True).nic.agg(['mean', 'size']).round(3).to_dict('index'),
    )
    print(
        '... flagged bursts, share of their images capped:',
        Fc[Fc.id.isin(mis_ids)].groupby('id').capped.mean().round(2).rename(index=id2B).to_dict(),
    )
    Fc2 = Fc.merge(b[['id', 'ext']], on='id')
    print(
        '... capped share by extender:',
        Fc2.groupby('ext').capped.mean().round(3).to_dict(),
        '; nic by extender:',
        Fc2.groupby('ext').nic.mean().round(3).to_dict(),
    )
    rerun(o[~o.id.isin(mis_ids)], 'b drop bursts with misplaced crops (count rule)')
    rerun(o[~o.id.isin(mis_ids | miss_ids | geo_ids)], 'a+b drop REF misses and misplaced crops')

    print('\n' + '=' * 110)
    print(f'c. crop size (JPEG pixels incl. the 20 px label; threshold {MPT} MP)')
    print('=' * 110)
    G['mp'] = G.jw * G.jh / 1e6
    F = F.merge(G[G.kind == 'frame'][['id', 'frame', 'mp', 'jw']], on=['id', 'frame'], how='left')
    assert F.mp.notna().all()
    F = F.merge(b[['id', 't0', 'set']], on='id')
    F['rel'] = F.frame - F.t0
    J = F[F.rating.isin(['sharp', 'soft'])].copy()
    J['sh'] = (J.rating == 'sharp').astype(int)
    J['big'] = (J.mp > MPT).astype(int)
    print(
        f'ordinary images: {len(F)} rater-images; > {MPT} MP: {(F.mp > MPT).mean():.3f}; side px median {F.jw.median():.0f}; '
        f'MP quartiles {F.mp.quantile([0.25, 0.5, 0.75]).round(2).tolist()}'
    )
    print('sharp share among judged images by crop size band (all stage-2 bursts, all raters, frames t0-2..t0+14):')
    J['band'] = pd.cut(J.mp, [0, 0.7, 0.9, 1.15, 1.5, 2.1])
    print(J.groupby('band', observed=True).agg(n=('sh', 'size'), sharp=('sh', 'mean')).round(3).to_string())
    print('... by frame phase (rel = frame - t0):')
    J['phase'] = pd.cut(J.rel, [-3, -1, 3, 8, 15], labels=['t0-2..t0-1', 't0..t0+3', 't0+4..t0+8', 't0+9..t0+14'])
    print(
        J.pivot_table(index='phase', columns='big', values='sh', aggfunc=['mean', 'size'], observed=True)
        .round(3)
        .to_string()
    )
    # within (burst, rater) strata: permutation of 'big' labels, statistic = stratum-weighted big - small
    J['st'] = J.id + '|' + J.rater
    mix = J.groupby('st').big.transform(lambda v: v.nunique() == 2)
    Jm = J[mix]
    d, p, nused, _ = strat_perm(Jm.sh.values, Jm.big.values, Jm.st.values, n=NP)
    print(
        f'within (burst, rater) strata holding both sizes: {Jm.st.nunique()} strata, {len(Jm)} images; '
        f'sharp(big) - sharp(small) {d:+.3f}, within-stratum permutation p {p:.3f}'
    )
    Jm2 = Jm.assign(st2=Jm.st + '|' + Jm.phase.astype(str))
    mix2 = Jm2.groupby('st2').big.transform(lambda v: v.nunique() == 2)
    d2, p2, n2, _ = strat_perm(Jm2[mix2].sh.values, Jm2[mix2].big.values, Jm2[mix2].st2.values, n=NP)
    print(
        f'... strata = (burst, rater, phase): {Jm2[mix2].st2.nunique()} strata, {int(mix2.sum())} images; diff {d2:+.3f}, p {p2:.3f}'
    )
    # continuous: within-stratum demeaned MP vs demeaned sharp
    Jd = J.assign(mpd=J.mp - J.groupby('st').mp.transform('mean'), shd=J.sh - J.groupby('st').sh.transform('mean'))
    Jd = Jd[J.groupby('st').mp.transform('std') > 0]
    slope = (Jd.mpd * Jd.shd).sum() / (Jd.mpd**2).sum()
    rng = np.random.default_rng(11)
    gi = [np.where(Jd.st.values == q)[0] for q in Jd.st.unique()]
    mpd, shd = Jd.mpd.values, Jd.shd.values
    null = []
    for _ in range(NP):
        perm = mpd.copy()
        for ix in gi:
            perm[ix] = rng.permutation(mpd[ix])
        null.append((perm * shd).sum() / (perm**2).sum())
    null = np.array(null)
    print(
        f'within-stratum slope of sharp on MP: {slope:+.3f} per MP (n {len(Jd)} images, {len(gi)} strata), '
        f'permutation p {(np.sum(np.abs(null) >= abs(slope)) + 1) / (NP + 1):.3f}'
    )
    # between bursts
    bm = J.groupby('id').agg(sh=('sh', 'mean'), mp=('mp', 'mean')).reset_index()
    print(
        f'between bursts (all 87 scope with judged images, n {len(bm)}): Spearman-like rank r(mean MP, sharp share) '
        f'{np.corrcoef(bm.mp.rank(), bm.sh.rank())[0, 1]:+.3f}'
    )
    # crop size by arm, primary sample (window frames of the 26 bursts) and the TS+-2 pre-rule sample
    for lab, ids in (('primary sample (26)', set(o.id)), ('TS+-2 sample before the judged rule (61)', set(s.id))):
        q = F[F.id.isin(ids) & (F.rel >= 0) & (F.rel <= 14)].drop_duplicates(['id', 'frame'])
        qb = (
            q.groupby('id')
            .agg(mp=('mp', 'mean'), big=('mp', lambda v: (v > MPT).mean()), set=('set', 'first'))
            .reset_index()
        )
        qb['arm'] = (qb.set == Bs).astype(int)
        d1, p1, _ = perm_test(qb.mp.values, qb.arm.values, n=NP)
        d2_, p2_, _ = perm_test(qb.big.values, qb.arm.values, n=NP)
        print(
            f'{lab}: mean crop MP TS-2 {qb[qb.arm == 0].mp.mean():.2f} TS+2 {qb[qb.arm == 1].mp.mean():.2f} diff {d1:+.2f} p {p1:.3f}; '
            f'share > {MPT} MP TS-2 {qb[qb.arm == 0].big.mean():.2f} TS+2 {qb[qb.arm == 1].big.mean():.2f} diff {d2_:+.2f} p {p2_:.3f}'
        )
    # primary restricted to small crops
    small = set(
        zip(
            G[(G.kind == 'frame') & (G.jw * G.jh / 1e6 <= MPT)].id,
            G[(G.kind == 'frame') & (G.jw * G.jh / 1e6 <= MPT)].frame,
        )
    )
    for mj in (5, 3):
        os_, _, _ = burst_table(
            min_judged=mj,
            frame_filter=lambda x: pd.Series([(i, f) in small for i, f in zip(x.id, x.frame)], index=x.index),
        )
        rerun(os_, f'c primary on crops <= {MPT} MP only, >= {mj} judged')
    ob, _, _ = burst_table(
        min_judged=3,
        frame_filter=lambda x: pd.Series([(i, f) not in small for i, f in zip(x.id, x.frame)], index=x.index),
    )
    rerun(ob, f'c primary on crops > {MPT} MP only, >= 3 judged')

    # outputs
    G2 = G.merge(P[['id', 'target_in_ref', 'dist']].assign(kind='ref'), on=['id', 'kind'], how='left')
    G2[
        [
            'B',
            'frame',
            'kind',
            'x0',
            'y0',
            'x1',
            'y1',
            'tx',
            'ty',
            'zones',
            'one',
            'jw',
            'jh',
            'mp',
            'target_in_ref',
            'dist',
        ]
    ].sort_values(['B', 'kind', 'frame']).to_csv(OUT + 'crops_geometry.csv', index=False)
    kf = pd.DataFrame(dict(id=sorted(set(G.id))))
    kf['B'] = kf.id.map(dict(zip(G.id, G.B)))
    kf['set'] = kf.id.map(dict(zip(b.id, b.set)))
    kf['ref_miss_notes'] = kf.id.isin(miss_ids)
    kf['ref_miss_geometry'] = kf.id.isin(geo_ids)
    kf['misplaced'] = kf.id.isin(mis_ids)
    kf['in_primary'] = kf.id.isin(o.id)
    kf.to_csv(KEYED + 'posthoc_flags_keyed.csv', index=False)
    print(
        '\nflag counts (87 stage-2 bursts): REF miss by notes',
        int(kf.ref_miss_notes.sum()),
        '| by geometry',
        int(kf.ref_miss_geometry.sum()),
        '| both',
        int((kf.ref_miss_notes & kf.ref_miss_geometry).sum()),
        '| misplaced',
        int(kf.misplaced.sum()),
    )


if __name__ == '__main__':
    main()
