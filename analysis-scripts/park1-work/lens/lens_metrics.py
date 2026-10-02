"""Park1 lens behaviour per burst / phase, in DOF units. Definitions fixed here BEFORE any contrast was computed.

Lens trace: fd2 (tag 0x4058 two stills later, same gap-free segment = the lens position at that image), DOF = conventional
  2 N c s^2 / f^2 with c = 0.03 mm (the 1:1 pixel DOF at 45 MP is ~1/3 of it; a head visibly softens at ~0.5 DOF).
Phase unit: NT / JAY burst = one 'perch' phase (all frames); TO burst = 'pre' (frames j < t0) and 'post' (j >= t0);
  TOair / UNC / NTnj / SHORT bursts = one phase named after the set.
Reference: ref = median fd2 of the phase (perch, pre, and the other one-phase sets); for 'post' ref = the pre ref (the
  perched-bird lens position; NaN if pre has < 3 lens frames). DOF_ref = DOF at ref (median f, N of the phase).
  o = (fd2 - ref) / DOF_ref (signed; + = lens farther than ref = behind, - = nearer = in front).
Per phase (needs >= 3 lens frames): n_fd, dur_s = n_fd / 30; sd = SD(o); mad = median|o - median o|; rng = max o - min o;
  drift = |OLS slope of o on time| (DOF/s); step = diff of fd2 between consecutive lens frames of one segment / DOF_ref:
  med_step, p90_step, sh_step05 (share of steps >= 0.5), max_step, travel = sum|step| / dur_s (DOF/s);
  rev05 / rev10 = reversals (h2_metrics.turning_points on each segment's trace with a constant DOF_ref, swings >= 0.5 /
  1.0 DOF both sides, moves < half that ignored) per second; off05 / off1 = share of lens frames with |o| >= 0.5 / 1.
  Box state: head / body / lost shares; box_still share (single box, no jump, centre moved <= 0.35 box sizes, size
  ratio 0.8-1.25 vs the previous frame; the H2 'P' rule).
Excursion episode (primary, 'exc1'): a maximal run of consecutive lens frames of one segment with |o| >= 1 and the same
  sign of o. peak = signed o of largest |o|; dur_fr = frames; ret = 'return' if the next lens frame of the segment has
  |o| < half the threshold (0.5 DOF for exc1), 'partial' if it stays between half and the full threshold,
  'censored' if the run reaches the end of the phase/segment; 'at_start' if it begins at the phase's first lens frame.
  held = the box is single (head/body) and not jumping in the frame before onset and in every episode frame, and its
  centre stays within 0.5 box sizes of the pre-onset centre (the lens left while the box stayed = the clutter case).
  Image evidence (af_field, fooled by texture in the box): es_ratio = es(peak) / median es of the phase's single-box
  frames with |o| < 0.5; ring_ratio likewise for ring_es; bg_ratio(peak) / its median there = bg_rel.
  Secondary: 'exc05' (threshold 0.5 DOF, same rules), and 'fast1' (threshold 1 DOF about a centred rolling median of
  fd2 over 15 lens frames of the phase and segment (min 5) instead of the phase median: absorbs slow drift / real depth change).
Burst-start convergence (perch and pre phases starting at j = 0): ref_late = median fd2 over the phase's lens frames
  with j >= 4 (needs >= 3); o0 = offset of frame 0; otag0 / otag1 = the raw tag at frames 0 / 1 (= the lens at images
  -2 / -1, before the first saved image); conv_j = first j with |o| < 0.5 at j, j+1, j+2; start_off = |o0| >= 1.
Outputs: lens/phases.csv (one row per phase), lens/episodes.csv, lens/frames_lens.pkl (per frame o, step, flags).
Usage: python3 lens_metrics.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/park1')
from h2_metrics import turning_points  # noqa: E402  (af_field / H2 reversal rule)
from lens_load import frames, OUT  # noqa: E402

COC = 0.03


def dof_at(s, N, fl):
    return 2 * N * COC * s**2 / fl**2


def episodes(o, seg, thr):
    """runs of |o| >= thr with the same sign inside one segment; returns list of (i0, i1) inclusive index pairs"""
    out, i, n = [], 0, len(o)
    while i < n:
        if np.isfinite(o[i]) and abs(o[i]) >= thr:
            k = i
            while (
                k + 1 < n
                and seg[k + 1] == seg[i]
                and np.isfinite(o[k + 1])
                and abs(o[k + 1]) >= thr
                and np.sign(o[k + 1]) == np.sign(o[i])
            ):
                k += 1
            out.append((i, k))
            i = k + 1
        else:
            i += 1
    return out


def main():
    f, bt = frames()
    f = f.sort_values(['B', 'j']).reset_index(drop=True)
    # box stillness (H2 'P' rule) and box-held helpers
    g = f.groupby('seg')
    pcx, pcy, psz = g.box_cx.shift(), g.box_cy.shift(), g.box_size.shift()
    single = f.kind.isin(['head', 'body'])
    shift = np.hypot(f.box_cx - pcx, f.box_cy - pcy) / f.box_size
    ratio = f.box_size / psz
    f['box_still'] = (
        single
        & g.kind.shift().isin(['head', 'body']).values
        & (shift <= 0.35)
        & ratio.between(0.8, 1.25)
        & (f.jump == 0)
    )
    f['single'] = single
    f['o'] = np.nan
    f['o_roll'] = np.nan
    f['ref'] = np.nan
    f['dofref'] = np.nan
    f['step'] = np.nan
    ph_rows, ep_rows = [], []
    pre_ref = {}
    order = f.phase.map({'pre': 0, 'perch': 1, 'post': 2}).fillna(1)
    f['_po'] = order
    for (B, phase), d in f.sort_values(['B', '_po', 'j']).groupby(['B', 'phase'], sort=False):
        d = d.sort_values('j')
        L = d[d.fd2.notna()]
        row = dict(
            B=B,
            phase=phase,
            cls=d.cls.iloc[0],
            run=d.run.iloc[0],
            set=d.set.iloc[0],
            n=len(d),
            n_fd=len(L),
            ext=d.ext.iloc[0],
            area=d.AFAreaMode.iloc[0],
            fl=d.fl.median(),
            fnum=d.fnum.median(),
            iso=d.iso.median(),
            mev=d.mev.median(),
            tone=d.tone.iloc[0],
            species=d.species.iloc[0],
            scene=d.scene.iloc[0],
            clutter=d.clutter.iloc[0],
            t0=d.t0.iloc[0],
            takeoff_type=d.takeoff_type.iloc[0],
            af_on_bird_pre=d.af_on_bird_pre.iloc[0],
            judgeable=d.bird_judgeable.iloc[0],
            watoff=bool(d.watoff.iloc[0]),
            head=(d.kind == 'head').mean(),
            body=(d.kind == 'body').mean(),
            lost=(d.kind == 'lost').mean(),
            box_still=d.box_still.mean(),
            box_px=d[d.single].box_size.median(),
            head_px=d[d.kind == 'head'].box_size.median(),
            body_px=d[d.kind == 'body'].box_size.median(),
            frame_mean=d.frame_mean.median(),
            box_mean=d[d.single].box_mean.median(),
            box_std=d[d.single].box_std.median(),
            jumps=int(d.jump.sum()),
            frozen=d.frozen.mean(),
            bob=(d.box_on_bird == 'yes').sum() / max(1, d.box_on_bird.isin(['yes', 'no', 'none']).sum())
            if d.box_on_bird.notna().any()
            else np.nan,
        )
        if phase == 'post':
            ref = pre_ref.get(B, np.nan)
        else:
            ref = L.fd2.median() if len(L) >= 3 else np.nan
            if phase == 'pre':
                pre_ref[B] = ref
        row['ref_m'] = ref / 1000 if np.isfinite(ref) else np.nan
        row['fd_m'] = L.fd2.median() / 1000 if len(L) else np.nan
        N, fl = d.fnum.median(), d.fl.median()
        dref = dof_at(ref, N, fl) if np.isfinite(ref) else (dof_at(L.fd2.median(), N, fl) if len(L) else np.nan)
        row['dof_mm'] = dref
        if len(L) < 3:
            ph_rows.append(row)
            continue
        idx = L.index
        o = ((L.fd2 - ref) / dref).values if np.isfinite(ref) else np.full(len(L), np.nan)
        f.loc[idx, 'o'] = o
        f.loc[idx, 'ref'] = ref
        f.loc[idx, 'dofref'] = dref
        seg = L.seg.values
        jj = L.j.values
        consec = np.r_[False, (seg[1:] == seg[:-1]) & (np.diff(jj) == 1)]
        st = np.r_[np.nan, np.diff(L.fd2.values)] / dref
        st[~consec] = np.nan
        f.loc[idx, 'step'] = st
        # rolling-median reference
        roll = L.groupby('seg').fd2.transform(
            lambda v: v.rolling(15, center=True, min_periods=5).median()
        )  # within segment
        orl = ((L.fd2 - roll) / dref).values
        f.loc[idx, 'o_roll'] = orl
        dur = len(L) / 30.0
        row['dur_s'] = dur
        s_ok = st[np.isfinite(st)]
        row.update(
            med_step=np.median(np.abs(s_ok)) if len(s_ok) else np.nan,
            p90_step=np.quantile(np.abs(s_ok), 0.9) if len(s_ok) else np.nan,
            max_step=np.max(np.abs(s_ok)) if len(s_ok) else np.nan,
            sh_step05=np.mean(np.abs(s_ok) >= 0.5) if len(s_ok) else np.nan,
            travel=np.sum(np.abs(s_ok)) / dur,
            n_steps=len(s_ok),
            max_step_mm=np.max(np.abs(np.diff(L.fd2.values)[consec[1:]])) if consec.any() else np.nan,
        )
        # reversals per segment, constant DOF
        nrev = {0.5: 0, 1.0: 0}
        amps = []
        for sgid, sd in L.groupby('seg'):
            x = sd.fd2.values
            if len(x) < 3:
                continue
            for REV in (0.5, 1.0):
                tp = turning_points(x, np.full(len(x), dref), REV)
                nrev[REV] += len(tp)
                if REV == 0.5:
                    amps += [min(a, b) / dref for (_, a, b) in tp]
        row['rev05'] = nrev[0.5] / dur
        row['rev10'] = nrev[1.0] / dur
        row['n_rev05'] = nrev[0.5]
        row['n_rev10'] = nrev[1.0]
        row['rev_amp'] = np.median(amps) if amps else np.nan
        if np.isfinite(ref):
            tt = L.tB.values / 1000
            row.update(
                sd=np.std(o, ddof=1),
                mad=np.median(np.abs(o - np.median(o))),
                rng=o.max() - o.min(),
                drift=abs(np.polyfit(tt, o, 1)[0]) if np.ptp(tt) > 0 else np.nan,
                off05=np.mean(np.abs(o) >= 0.5),
                off1=np.mean(np.abs(o) >= 1),
                off2=np.mean(np.abs(o) >= 2),
                omax=o[np.argmax(np.abs(o))],
            )
            # image evidence reference frames
            near = L[(np.abs(o) < 0.5) & L.single.values]
            es_ref = near.es.median()
            ring_ref = near.ring_es.median()
            bg_ref = near.bg_ratio.median()
            for name, oo, thr in (('exc1', o, 1.0), ('exc05', o, 0.5), ('fast1', orl, 1.0)):
                eps = episodes(oo, seg, thr)
                row[f'n_{name}'] = len(eps)
                row[f'{name}_rate'] = len(eps) / dur
                for i0, i1 in eps:
                    pk = i0 + int(np.nanargmax(np.abs(oo[i0 : i1 + 1])))
                    nxt = i1 + 1
                    if nxt < len(L) and seg[nxt] == seg[i1]:
                        ret = 'return' if abs(oo[nxt]) < 0.5 * thr else 'partial'  # back within half the threshold
                    else:
                        ret = 'censored'
                    fr_e = L.iloc[i0 : i1 + 1]
                    # box held: frame before onset (any frame, not only lens frames) and all episode frames
                    jb = L.j.values[i0] - 1
                    prev = d[d.j == jb]
                    held = False
                    if (
                        len(prev)
                        and prev.single.iloc[0]
                        and prev.jump.iloc[0] == 0
                        and fr_e.single.all()
                        and (fr_e.jump == 0).all()
                    ):
                        c0 = prev.iloc[0]
                        dd = np.hypot(fr_e.box_cx - c0.box_cx, fr_e.box_cy - c0.box_cy) / c0.box_size
                        held = bool((dd <= 0.5).all())
                    P = L.iloc[pk]
                    ep_rows.append(
                        dict(
                            kind=name,
                            B=B,
                            phase=phase,
                            cls=row['cls'],
                            run=row['run'],
                            set=row['set'],
                            j0=int(L.j.values[i0]),
                            j1=int(L.j.values[i1]),
                            jpk=int(P.j),
                            file_pk=P.file,
                            dir_pk=P.dir,
                            file0=L.file.values[i0],
                            dur_fr=i1 - i0 + 1,
                            peak=float(oo[pk]),
                            peak_mm=float(oo[pk] * dref),
                            ret=ret,
                            at_start=bool(i0 == 0),
                            held=held,
                            box_pk=P.kind,
                            t_ms=float(P.tB),
                            t_from_t0=float(P.j - row['t0']) if np.isfinite(row['t0']) else np.nan,
                            es_ratio=P.es / es_ref if es_ref > 0 else np.nan,
                            ring_ratio=P.ring_es / ring_ref if ring_ref > 0 else np.nan,
                            bg_rel=P.bg_ratio / bg_ref if bg_ref > 0 else np.nan,
                            n_ref_frames=len(near),
                            dof_mm=dref,
                            ref_m=ref / 1000,
                            tone=row['tone'],
                            clutter=row['clutter'],
                            scene=row['scene'],
                            area=row['area'],
                            watoff=row['watoff'],
                        )
                    )
            # convergence at burst start
            if phase in ('perch', 'pre') and L.j.values[0] == 0:
                late = L[L.j >= 4]
                if len(late) >= 3:
                    rl = late.fd2.median()
                    ol = (L.fd2.values - rl) / dref
                    row['o0'] = ol[0]
                    tag = d.sort_values('j').fd_mm.values
                    row['otag0'] = (tag[0] - rl) / dref
                    row['otag1'] = (tag[1] - rl) / dref if len(tag) > 1 else np.nan
                    cj = np.nan
                    for k in range(len(ol) - 2):
                        if np.all(np.abs(ol[k : k + 3]) < 0.5) and np.all(consec[k + 1 : k + 3]):
                            cj = L.j.values[k]
                            break
                    row['conv_j'] = cj
                    row['start_off'] = abs(ol[0]) >= 1
                    row['box0'] = d.kind.iloc[0]
                    f.loc[idx, 'o_late'] = ol
        ph_rows.append(row)
    ph = pd.DataFrame(ph_rows)
    ep = pd.DataFrame(ep_rows)
    ph.to_csv(OUT + 'phases.csv', index=False)
    ep.to_csv(OUT + 'episodes.csv', index=False)
    f.drop(columns=['_po']).to_pickle(OUT + 'frames_lens.pkl')
    print('phases', ph.groupby(['cls', 'phase']).size().to_dict())
    print('phases with >= 3 lens frames', ph[ph.n_fd >= 3].groupby(['cls', 'phase']).size().to_dict())
    print('episodes', ep.groupby(['kind', 'cls', 'phase']).size().to_dict())


if __name__ == '__main__':
    main()
