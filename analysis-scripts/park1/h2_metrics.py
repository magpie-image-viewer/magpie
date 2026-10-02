"""H2 (exploratory): lens focus hunting while the AF box sits on the head/eye.
Definitions fixed before any setting contrast was computed (FIELD-PARK1-ANALYSIS.md §4.1):
  fd2   lens focus distance tag 0x4058 two stills later in the same segment (integer lag 2).
  DOF   2 N c s^2 / f^2 at s = fd2, c = 0.03 mm, f = EXIF FocalLength (700 mm with the 1.4x), N = EXIF FNumber.
  eligible frame: single AF box, square (head/eye) box of size > 0, jump == 0, frozen == 0, fd2 defined.
  E-run: maximal run of consecutive eligible frames inside one segment (no capture gap > 70 ms).
  step k-1 -> k is P ('perched-looking') if the box centre moved <= 0.35 box sizes and the box size ratio is
        0.8-1.25; otherwise M ('moving').
  reversal: interior turning point of fd2 inside an E-run with swings >= REV x DOF on both sides, moves < 0.5 REV
        x DOF ignored (af_field rule, REV = 0.5; sensitivity REV = 1.0). Attributed to P if both steps adjacent to
        the turning frame are P, else M.
  zigzag (F1): two consecutive steps of opposite sign, both >= ZZ x DOF (ZZ = 0.25 and 0.5); P if both steps are P.
  exposure: P-time = number of P steps x 1/30 s; M-time likewise.
  travel: sum |d fd2| / DOF over P steps, per P-second.
Per-burst output: an/h2_bursts.csv; per-reversal: an/h2_reversals.csv; per-step: an/h2_steps.pkl.
Usage: python3 h2_metrics.py [any] [h3]   (any = head OR body single box, suffix _any; h3 = also the WAT-off jay
bursts B190/B191, suffix _h3 — used by H3 only)"""

import sys, numpy as np, pandas as pd
from load import load, P

ANY = 'any' in sys.argv[1:]
H3 = 'h3' in sys.argv[1:]  # H3: also the WAT-off jay bursts B190, B191 (user re-admitted them for H3 only)
KEEP = (190, 191) if H3 else ()
SUF = ('_any' if ANY else '') + ('_h3' if H3 else '')
DT = 1 / 30


def turning_points(x, dof, rev):
    """indices of alternating extrema (af_field burst.focus_distance rule) and which are reversals"""
    noise = 0.5 * rev
    ext, direction = [0], 0
    for k in range(1, len(x)):
        step = x[k] - x[ext[-1]]
        if direction == 0:
            if abs(step) >= noise * dof[k]:
                direction = np.sign(step)
                ext.append(k)
            continue
        if np.sign(step) == direction:
            ext[-1] = k
        elif abs(step) >= noise * dof[k]:
            direction = -direction
            ext.append(k)
    out = []
    for j in range(1, len(ext) - 1):
        a, b, c = ext[j - 1], ext[j], ext[j + 1]
        s1, s2 = abs(x[b] - x[a]), abs(x[c] - x[b])
        if s1 >= rev * dof[b] and s2 >= rev * dof[b]:
            out.append((b, s1, s2))
    return out


def main():
    f = load(keep=KEEP)
    f = f[f.nB >= 10].copy()
    deg = f.af_boxes.astype(str) == '0,0,0,0'
    f['elig'] = (
        (f.af_mode == 'single')
        & ~deg
        & (f.box_kind.isin(['head', 'body']) if ANY else (f.box_kind == 'head'))
        & (f.box_size > 0)
        & (f.jump == 0)
        & (f.frozen == 0)
        & f.fd2.notna()
    )
    g = f.groupby('seg')
    pcx, pcy, psz = g.box_cx.shift(), g.box_cy.shift(), g.box_size.shift()
    shift = np.hypot(f.box_cx - pcx, f.box_cy - pcy) / f.box_size
    ratio = f.box_size / psz
    f['stepP'] = (shift <= 0.35) & ratio.between(0.8, 1.25)
    f['prev_elig'] = g.elig.shift().fillna(False).astype(bool)
    f['step_ok'] = f.elig & f.prev_elig  # a step k-1 -> k inside an E-run
    f['dfd'] = g.fd2.diff()
    f['ddof'] = f.dfd / f.dof2
    f['erun'] = (~f.step_ok).cumsum()  # E-run id (a new id at each non-step frame)
    f.loc[~f.elig, 'erun'] = -1
    revs, zz = [], []
    for rid, r in f[f.elig].groupby('erun'):
        if len(r) < 3:
            continue
        x, dof = r.fd2.values, r.dof2.values
        sp = r.stepP.values & r.step_ok.values
        sp[0] = False
        for REV in (0.5, 1.0):
            for b, s1, s2 in turning_points(x, dof, REV):
                state = 'P' if (sp[b] and b + 1 < len(r) and sp[b + 1]) else 'M'
                revs.append(
                    dict(
                        B=r.B.iloc[0],
                        erun=rid,
                        file=r.file.iloc[b],
                        j=r.j.iloc[b],
                        REV=REV,
                        state=state,
                        sw1_mm=s1,
                        sw2_mm=s2,
                        amp_dof=min(s1, s2) / dof[b],
                        amp_mm=min(s1, s2),
                        dof=dof[b],
                    )
                )
        d = np.diff(x) / dof[1:]
        for k in range(1, len(d)):
            for ZZ in (0.25, 0.5):
                if abs(d[k - 1]) >= ZZ and abs(d[k]) >= ZZ and np.sign(d[k - 1]) != np.sign(d[k]):
                    state = 'P' if (sp[k] and sp[k + 1]) else 'M'
                    zz.append(dict(B=r.B.iloc[0], j=r.j.iloc[k], ZZ=ZZ, state=state))
    rv = pd.DataFrame(revs)
    zd = pd.DataFrame(zz)
    rv.to_csv(P + f'an/h2_reversals{SUF}.csv', index=False)
    steps = f[f.step_ok].copy()
    steps['state'] = np.where(steps.stepP, 'P', 'M')
    steps[
        ['B', 'j', 'file', 'state', 'fd2', 'dfd', 'ddof', 'dof2', 'es', 'es_rel', 'box_size', 'seg', 'erun']
    ].to_pickle(P + f'an/h2_steps{SUF}.pkl')
    f[
        [
            'B',
            'j',
            'file',
            'dir',
            'seg',
            'erun',
            'elig',
            'stepP',
            'step_ok',
            'fd_mm',
            'fd2',
            'dof2',
            'es',
            'es_rel',
            'box_kind',
            'box_size',
            'box_cx',
            'box_cy',
            'af_mode',
            'jump',
            'frozen',
            'set',
            'ts',
        ]
    ].to_pickle(P + f'an/h2_frames{SUF}.pkl')
    rows = []
    for B, gb in f.groupby('B'):
        st = steps[steps.B == B]
        row = dict(
            B=B,
            set=gb.set.iloc[0],
            n=len(gb),
            elig=int(gb.elig.sum()),
            fd_m=gb.fd2.median() / 1000,
            dof_mm=gb.dof2.median(),
            fl=gb.fl.median(),
            ext=gb.ext.iloc[0],
        )
        for s in ('P', 'M'):
            ss = st[st.state == s]
            row[f'{s}_steps'] = len(ss)
            row[f'{s}_time'] = len(ss) * DT
            row[f'{s}_travel'] = ss.ddof.abs().sum()
            row[f'{s}_dof_med'] = ss.dof2.median()
            for REV in (0.5, 1.0):
                rr = rv[(rv.B == B) & (rv.REV == REV) & (rv.state == s)] if len(rv) else rv
                row[f'{s}_rev{REV}'] = len(rr)
                row[f'{s}_amp{REV}'] = rr.amp_dof.median() if len(rr) else np.nan
                row[f'{s}_ampmm{REV}'] = rr.amp_mm.median() if len(rr) else np.nan
            for ZZ in (0.25, 0.5):
                zz_ = zd[(zd.B == B) & (zd.ZZ == ZZ) & (zd.state == s)] if len(zd) else zd
                row[f'{s}_zz{ZZ}'] = len(zz_)
        rows.append(row)
    bt = pd.DataFrame(rows)
    b0 = pd.read_csv(P + 'an/bursts_ge10.csv')[['B', 'run', 'start', 'first', 'head_px', 'area', 'ts0']]
    if H3:  # the two WAT-off jay bursts are not in bursts_ge10 (WAT-off): run = 11 (they sit inside run 11's time span)
        g = f[f.B.isin(KEEP)]
        x = pd.DataFrame(
            [
                dict(
                    B=B,
                    run=11,
                    start=str(v.time.iloc[0])[11:19],
                    first=f'{v.dir.iloc[0]}/{v.file.iloc[0]}',
                    head_px=v[(v.box_kind == 'head') & (v.af_mode == 'single')].box_size.median(),
                    area=v.AFAreaMode.iloc[0],
                    ts0=v.ts.iloc[0],
                )
                for B, v in g.groupby('B')
            ]
        )
        b0 = pd.concat([b0, x], ignore_index=True)
    bt = bt.merge(b0, on='B')
    bt.to_csv(P + f'an/h2_bursts{SUF}.csv', index=False)
    print(
        f'bursts {len(bt)}, eligible frames {int(f.elig.sum())} of {len(f)}; steps P {int((steps.state == "P").sum())}, '
        f'M {int((steps.state == "M").sum())}'
    )
    print(
        f'bursts with P-time >= 0.2 s: {int((bt.P_time >= 0.2).sum())}; with M-time >= 0.2 s: {int((bt.M_time >= 0.2).sum())}'
    )
    print('reversals by REV x state:', rv.groupby(['REV', 'state']).size().to_dict())
    print('zigzags by ZZ x state:', zd.groupby(['ZZ', 'state']).size().to_dict())
    print(
        'P step |d fd2|/DOF quantiles:',
        steps[steps.state == 'P'].ddof.abs().quantile([0.5, 0.75, 0.9, 0.95, 0.99]).round(3).to_dict(),
    )
    print(
        'M step |d fd2|/DOF quantiles:',
        steps[steps.state == 'M'].ddof.abs().quantile([0.5, 0.75, 0.9, 0.95, 0.99]).round(3).to_dict(),
    )


if __name__ == '__main__':
    main()
