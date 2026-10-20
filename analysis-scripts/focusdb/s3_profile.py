#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb stage 3 (eagle 2026-10-22, research code): the focus profile of every static or mixed burst (PROFILE_V).
Reads the stage-2 measurement cache and static_frames.csv; no decode. Every class and role here is an AGENT label.

Per burst, on its registered frames without a motion flag (stage 2):
  A  Green Detail (shipped, rgd7): xA = ln(max(gd_z, 0) + 0.1), the burst term of the Fusion Score history. Its scale comes
     from the owner's pair picks of 2026-10-15 (W_TERM 2.19 logit per unit, regdetail): dA <= SAME_A = 0.28 is a pair the
     owner calls with P <= 0.65 (as sharp), dA >= VIS_A = 0.63 one he calls with P >= 0.8 (visibly softer).
  C  cross-spectrum cutoff (5ay, independent of A's band sums and of any noise model): xC = log2 f_cut. Its relative scale
     follows the blur (f_cut ~ 1 / D): SAME_C 0.25, VIS_C 0.5 log2 (owner agreement 69-82 % below du 0.5, 95-100 % from
     du 1; 5ap). Pinned at the green Nyquist 0.25 for discs under ~3.5 px at low noise: then it cannot rank near-sharp
     frames, only confirm the soft ones.
  fd the maker-note focus distance fd_mm (0x4058) per frame, as blur coordinate c = f^2 / (N pitch d) in sensor px.

Rules, in order (the first that fires decides):
  too-few     fewer than MIN_USE usable frames                                            -> rejected-other
  disagree    A and C disagree on the best frame or on sharp against soft (C's best not A-sharp, A's best not C-sharp
              unless C is pinned there; fewer than CONC_MIN of the sharp-soft pairs the cutoff decides (|dxC| >= SAME_C)
              ordered as A orders them; or C reads an A-soft frame sharper than the best)
                                                                                           -> rejected-disagree
  pulsing     two A-sharp frames with an A-soft frame between them, in focus order          -> rejected-pulsing
  low-contrast fewer than MIN_SOFT soft frames (A-soft and, as a group, C median drop >= SAME_C)
                                                                                           -> rejected-low-contrast
  many-sharp  more than 2 contiguous A-sharp frames and no monotone fd trace (AF held)        -> rejected-other
  plateau     the same in a stack (fd monotone, fine steps): the best 2 stay sharp, the rest become 'mid' (left out)
  no-focus-move the fd trace moves less than NO_MOVE_PX px over the burst while the image changes -> rejected-other
  jumpy       (owner hint 2026-10-22: defocus is slow) in focus order, a farther frame reads visibly sharper than a
              nearer one in an arm (A rise >= VIS_A away from the peak; steps between two frames both more than DEEP_A
              below the peak are not counted), or the largest neighbour step of A is more than
              JUMP_FRAC of the burst's A range with at least JUMP_N frames                  -> rejected-jumpy
  clean       otherwise. Split (owner rule 2026-10-22): when the fd trace is monotone (a stack, hysteresis as
              analysis-scripts/stacks/find_stacks.py), frames whose fd_mm is nearer than the sharp frame's are the front
              side, farther the back side; with >= MIN_SOFT_ARM soft frames on each side the burst becomes two
              sub-bursts (front, back) that share the sharp frames. Not monotone: no split ('unsplit'), side 'unknown'.
              The manifest records which rule decided the side: fd_mm or none.
Smoothness (reported for every burst that reaches the profile): focus order = c order when every usable frame has fd and
the trace is monotone, else frame (time) order; per measure the largest neighbour step over the range, and per arm the share of steps away from the
peak that do not rise by more than SAME.

Outputs: <out>/profile.csv (one row per burst or sub-burst), <out>/profile_frames.csv (one row per frame and sub-burst).
usage: s3_profile.py [--out DIR]
"""

import argparse
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fdlib as L

STAGE = 's3'
GD_FLOOR = 0.1
SAME_A, VIS_A = 0.28, 0.63
SAME_C, VIS_C = 0.25, 0.5
DEEP_A, DEEP_C = 2.0, 1.5  # smoothness ignores steps between two frames this far below the peak (noise floor)
PINNED = 0.245  # cycles per sensor px: cutoff at the green Nyquist (bin 40)
CONC_MIN = 0.75  # share of the cutoff-decided sharp-soft pairs the cutoff must order as Green Detail does
MIN_USE = 3
MIN_SOFT = 2
MIN_SOFT_ARM = 2
NO_MOVE_PX = 1.0
JUMP_FRAC, JUMP_N = 0.8, 6
TOL_PX, TOL_REL = 0.6, 0.35  # fd monotone-run hysteresis (find_stacks.py)
MONO_RHO, JITTER_STEPS = 0.9, 1.0  # near-monotone fd trace (a stack)
SETTLE = 2  # first frames of a burst left out of the fall-back test (PROFILE_V p7)


def spearman(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 3:
        return math.nan
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    if ra.std() == 0 or rb.std() == 0:
        return math.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def blur_coord(fd_mm, fl, fnum, pitch):
    """c = f^2 / (N pitch d) sensor px (thin lens, d >> f): two frames focused at d1 and d2 give a point at either
    distance a blur-disc diameter |c1 - c2| px. NaN when a value is missing."""
    try:
        f_m, d_m, p_m = float(fl) / 1000, float(fd_mm) / 1000, float(pitch) * 1e-6
        return f_m * f_m / (float(fnum) * p_m * d_m) if d_m > 0 and p_m > 0 and float(fnum) > 0 else math.nan
    except (TypeError, ValueError):
        return math.nan


def fd_monotone(c):
    """(near-monotone, reversals, range px, median step px) of a c trace in frame order (NaN-free). Near-monotone (owner
    rule 2026-10-22: a known focus stack): |Spearman(frame, c)| >= MONO_RHO, a range of at least 3 px, and no fall-back
    from the running extreme by more than max(TOL_PX, JITTER_STEPS x the median moving step) (the tag repeats a value on
    two frames and jitters by about one step on in-camera brackets). reversals counts the fall-backs beyond
    max(TOL_PX, TOL_REL x the median step), as analysis-scripts/stacks/find_stacks.py does."""
    c = np.asarray(c, float)
    if len(c) < 3:
        return False, 0, 0.0, math.nan
    st = np.abs(np.diff(c))
    mv = st[st > 0.05]
    med = float(np.median(mv)) if len(mv) else 0.0
    tol = max(TOL_PX, TOL_REL * med)
    rev, d, ext, worst = 0, 0, c[0], 0.0
    for x in c[1:]:
        if d == 0:
            if abs(x - c[0]) > tol:
                d, ext = (1 if x > c[0] else -1), x
            continue
        if (x - ext) * d > 0:
            ext = x
        else:
            back = (ext - x) * d
            worst = max(worst, back)
            if back > tol:
                rev += 1
                d, ext = -d, x
    rng = float(c.max() - c.min())
    rho = spearman(np.arange(len(c)), c)
    # largest fall-back against the trace's overall direction (no flipping: one jitter must not turn the direction)
    # the first SETTLE frames are left out of the fall-back test: at the start of a burst the tag can sit about two steps off
    # while the lens starts to move (card sweeps 101EOSR5 R52_1293 / 1353 / 1517: 531 -> 543 -> 533 px, then monotone)
    dd = 1.0 if c[-1] >= c[0] else -1.0
    ct = c[SETTLE:] if len(c) > SETTLE + 3 else c
    worst = float(np.max(np.maximum.accumulate(dd * ct) - dd * ct))
    ok = bool(math.isfinite(rho) and abs(rho) >= MONO_RHO and rng >= 3.0 and worst <= max(TOL_PX, JITTER_STEPS * med))
    return ok, rev, rng, med


def smooth_of(x, order, peak_pos, same, deep=math.inf):
    """(largest neighbour step / range, monotone share of the arm before the peak, of the arm after it, largest rise away
    from the peak) of x in the given order. A step away from the peak is monotone when x does not rise by more than same.
    Steps between two frames both more than deep below the peak are not counted: far from focus both readings sit on the
    noise floor (ln(z + 0.1) of a z near 0 swings by 1-3 units with no blur change), and two very soft frames are both
    'soft' for the dataset whatever their order."""
    xs = np.asarray(x, float)[order]
    rng = float(xs.max() - xs.min())
    steps = np.abs(np.diff(xs))
    ratio = float(steps.max() / rng) if rng > 0 and len(steps) else math.nan
    top = xs[peak_pos]
    rise = 0.0
    arms = []
    for ks, back in ((range(peak_pos - 1, -1, -1), 1), (range(peak_pos + 1, len(xs)), -1)):
        good = tot = 0
        for k in ks:
            if top - xs[k] > deep and top - xs[k + back] > deep:
                continue
            d = xs[k] - xs[k + back]
            tot += 1
            good += d <= same
            rise = max(rise, d)
        arms.append(good / tot if tot else math.nan)
    return ratio, arms[0], arms[1], rise


def profile(bid, meas, sfr, fr, force=False, force_split=False):
    """-> (list of sub-burst dicts, list of frame dicts). meas: cache dict; sfr: static_frames rows of the burst (by file);
    fr: frames.csv rows of the burst (by file).
    force (owner action include): every rule is still evaluated, but a failing rule is recorded instead of rejecting; the
    burst ends as class 'owner-included' with reason 'owner-forced, profile fails: ...' (or 'clean' when nothing fails),
    roles by A, a plateau trimmed to 2. force_split (owner action force-split): the fd_mm front / back split is made even
    when the fd trace is not near-monotone."""
    frames = meas.get('frames') or []
    use = []
    for k, f in enumerate(frames):
        s = sfr.get(f['file'], {})
        if (
            not f.get('ok')
            or s.get('motion') in (True, 1)
            or 'cut' not in f
            or not math.isfinite(L.fnum(f.get('gd_z')))
        ):
            continue
        m = fr.get(f['file'], {})
        use.append(
            dict(
                k=k,
                file=f['file'],
                xA=math.log(max(L.fnum(f['gd_z']), 0.0) + GD_FLOOR),
                xC=math.log2(max(f['cut'], 1e-4)),
                cut=f['cut'],
                jd=L.fnum(f.get('jd')),
                fd=L.fnum(m.get('fd_mm')),
                c=blur_coord(m.get('fd_mm'), m.get('fl'), m.get('fnum'), m.get('pitch_um')),
            )
        )
    base = dict(burst_id=bid, version=L.PROFILE_V, n_use=len(use))
    if len(use) < MIN_USE:
        return [dict(base, sub_id=bid, cls='rejected-other', reason='too-few-static-frames', split='none')], []
    xA = np.array([u['xA'] for u in use])
    xC = np.array([u['xC'] for u in use])
    cut = np.array([u['cut'] for u in use])
    c = np.array([u['c'] for u in use])
    b = int(np.argmax(xA))
    dA = xA[b] - xA
    dC = xC.max() - xC
    sharpA, softA = dA <= SAME_A, dA >= VIS_A
    sharpC = dC <= SAME_C
    pinned_best = cut[b] >= PINNED
    # fd trace over all frames of the burst with fd (frame order) and focus order of the usable frames
    all_c = [blur_coord(fr[f['file']].get('fd_mm'), fr[f['file']].get('fl'), fr[f['file']].get('fnum'),
                        fr[f['file']].get('pitch_um')) for f in frames if f['file'] in fr]  # fmt: skip
    all_c = [x for x in all_c if math.isfinite(x)]
    mono, rev, c_rng, c_step = fd_monotone(all_c) if len(all_c) >= 3 else (False, 0, math.nan, math.nan)
    fd_all = bool(np.isfinite(c).all())
    # focus order: the fd order when the trace is monotone (a stack: the same as the time order, ties by time); time order
    # otherwise (with AF moving back and forth the tag, which lags the image by about 2.5 stills, cannot order the frames)
    order = np.arange(len(use))  # stacks: time order = fd order (monotone); else time order
    pos = {int(o): p for p, o in enumerate(order)}
    rho = spearman(xA, xC)
    sA = smooth_of(xA, order, pos[b], SAME_A, DEEP_A)
    sC = smooth_of(xC, order, pos[int(np.argmax(xC))], SAME_C, DEEP_C)
    info = dict(
        base,
        best=use[b]['file'],
        rho_AC=rho,
        spread_A=float(np.median(dA[softA])) if softA.any() else 0.0,
        n_sharpA=int(sharpA.sum()),
        n_softA=int(softA.sum()),
        cut_best=float(cut[b]),
        pinned=bool(pinned_best),
        fd_mono=bool(mono),
        fd_rev=int(rev),
        fd_c_range=c_rng,
        fd_c_step=c_step,
        order='fd' if mono else 'frame',
        stepA=sA[0],
        monoA_before=sA[1],
        monoA_after=sA[2],
        riseA=sA[3],
        stepC=sC[0],
        monoC_before=sC[1],
        monoC_after=sC[2],
        riseC=sC[3],
    )
    roles = ['mid'] * len(use)
    for i in range(len(use)):
        if sharpA[i]:
            roles[i] = 'sharp'
        elif softA[i]:
            roles[i] = 'soft'

    def out(cls, reason, split='none', subs=None):
        rows, frows = [], []
        for name, idx in subs or [(bid, list(range(len(use))))]:
            r = dict(info, sub_id=name, cls=cls, reason=reason, split=split)
            r['n_sharp'] = sum(roles[i] == 'sharp' for i in idx)
            r['n_soft'] = sum(roles[i] == 'soft' for i in idx)
            rows.append(r)
            for i in idx:
                u = use[i]
                frows.append(dict(burst_id=bid, sub_id=name, file=u['file'], role=roles[i], side=sides[i], dA=float(dA[i]),
                                  dC=float(dC[i]), cut=u['cut'], xA=u['xA'], jd=u['jd'], fd_mm=u['fd'], c_px=u['c']))  # fmt: skip
        return rows, frows

    sides = ['unknown'] * len(use)
    fails = []
    info.update(forced=bool(force), force_split=bool(force_split))

    def rej(cls, msg):
        if force:
            fails.append(f'{cls}: {msg}')
            return None
        return out(cls, msg)

    # --- disagreement between A and C
    cbest = int(np.argmax(xC))
    why = []
    if not sharpC[b]:
        why.append(f'A best {use[b]["file"]} is {dC[b]:.2f} log2 below the best cutoff')
    if not sharpA[cbest] and not (pinned_best and cut[cbest] >= PINNED):
        why.append(f'C best {use[cbest]["file"]} is {dA[cbest]:.2f} below A best')
    # sharp-vs-soft pair concordance: the dataset's roles are sharp against soft, so only those pairs must agree (the
    # order among soft frames near the noise floor is noise for both measures, and a pinned cutoff ties near-sharp ones)
    dec = [
        (s, t)
        for s in range(len(use))
        for t in range(len(use))
        if sharpA[s] and softA[t] and abs(xC[s] - xC[t]) >= SAME_C
    ]
    conc = sum(xC[s] > xC[t] for s, t in dec)
    info['pairs_decided'], info['pairs_concordant'] = len(dec), conc
    if dec and conc / len(dec) < CONC_MIN:
        why.append(f'cutoff orders {len(dec) - conc} of {len(dec)} sharp-soft pairs against Green Detail')
    if (softA & (xC > xC[b] + SAME_C)).any():
        why.append('C reads an A-soft frame sharper than the best')
    if why and (r := rej('rejected-disagree', '; '.join(why))):
        return r
    # --- pulsing: separated sharp peaks
    sp = sorted(pos[i] for i in range(len(use)) if sharpA[i])
    inv = {p: i for i, p in pos.items()}
    for p0, p1 in zip(sp, sp[1:]):
        if any(softA[inv[p]] for p in range(p0 + 1, p1)):
            msg = (f'sharp frames {use[inv[p0]]["file"]} and {use[inv[p1]]["file"]} with a soft frame between them '
                   f'({info["order"]} order; fd reversals {rev})')  # fmt: skip
            if r := rej('rejected-pulsing', msg):
                return r
            break
    # --- contrast (a visible focus change: at least MIN_SOFT visibly soft frames, confirmed by the cutoff as a group)
    reason = []
    soft = [i for i in range(len(use)) if roles[i] == 'soft']
    if len(soft) < MIN_SOFT or float(np.median(dC[soft])) < SAME_C:
        msg = f'{len(soft)} soft frames (A drop >= {VIS_A})'
        if soft:
            msg += f', cutoff median drop {float(np.median(dC[soft])):.2f} log2'
        if r := rej('rejected-low-contrast', msg):
            return r
    # --- many sharp frames: AF held (not a stack) is rejected; a fine-stepped stack keeps its 2 best as sharp
    if sharpA.sum() > 2 and not mono:
        if r := rej(
            'rejected-other', f'many-sharp: {int(sharpA.sum())} frames as sharp as the best (AF held; not a stack)'
        ):
            return r
    if sharpA.sum() > 2:
        keep = set(np.argsort(-xA)[:2].tolist())
        for i in range(len(use)):
            if sharpA[i] and i not in keep:
                roles[i] = 'mid'
        reason.append(f'plateau of {int(sharpA.sum())} sharp frames trimmed to 2')
    if fd_all and math.isfinite(c_rng) and c_rng < NO_MOVE_PX:
        if r := rej('rejected-other', f'no-focus-move: fd trace range {c_rng:.2f} px while the image changes'):
            return r
    # --- jumpy (defocus is slow)
    if sA[3] >= VIS_A and (
        r := rej('rejected-jumpy', f'an arm rises by {sA[3]:.2f} (A) away from the peak ({info["order"]} order)')
    ):
        return r
    if len(use) >= JUMP_N and math.isfinite(sA[0]) and sA[0] > JUMP_FRAC:
        if r := rej('rejected-jumpy', f'largest neighbour step {sA[0]:.2f} of the A range ({info["order"]} order)'):
            return r
    soft = [i for i in range(len(use)) if roles[i] == 'soft']
    cls = 'clean' if not fails else 'owner-included'
    if fails:
        reason = ['owner-forced, profile fails: ' + ' | '.join(fails)] + reason
    elif force:
        reason = ['owner-included, profile passes'] + reason
    # --- clean: sides and split
    if (mono or force_split) and math.isfinite(use[b]['fd']) and len(all_c) >= 2:
        if not mono:
            reason.append('owner force-split (fd trace not near-monotone)')
        fdb = use[b]['fd']
        # frames are 'front' when their fd_mm is nearer than the sharp frame's; a frame without fd (the tag stops a few
        # frames before the end of a burst) takes the side its time position gives along the stack's direction
        far_later = all_c[-1] < all_c[0]  # c falls = fd grows over the stack
        for i in range(len(use)):
            fi = use[i]['fd']
            if math.isfinite(fi) and math.isfinite(fdb):
                sides[i] = 'front' if fi < fdb else ('back' if fi > fdb else 'tie')
            else:
                later = use[i]['k'] > use[b]['k']
                sides[i] = 'back' if later == far_later else 'front'
        sharp = [i for i in range(len(use)) if roles[i] == 'sharp']
        for i in sharp:
            sides[i] = ''  # the sharp frames are shared by both sides
        fs = [i for i in soft if sides[i] == 'front']
        bs = [i for i in soft if sides[i] == 'back']
        mids = [i for i in range(len(use)) if roles[i] == 'mid']
        if len(fs) >= MIN_SOFT_ARM and len(bs) >= MIN_SOFT_ARM:
            subs = [
                (bid + '__front', sharp + fs + [i for i in mids if sides[i] == 'front']),
                (bid + '__back', sharp + bs + [i for i in mids if sides[i] == 'back']),
            ]
            return out(cls, '; '.join(reason + ['split by fd_mm']), split='fd_mm', subs=subs)
        return out(cls, '; '.join(reason + [f'one side by fd_mm (front {len(fs)}, back {len(bs)} soft)']),
                   split='fd_mm-unsplit')  # fmt: skip
    return out(cls, '; '.join(reason + ['fd not monotone or missing: unsplit']), split='unsplit')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=L.default_out())
    a = ap.parse_args()
    S = pd.read_csv(os.path.join(a.out, 'static.csv'))
    SF = pd.read_csv(os.path.join(a.out, 'static_frames.csv'))
    F = pd.read_csv(os.path.join(a.out, 'frames.csv'), low_memory=False)
    plan = L.owner_plan(a.out, F)  # owner overrides (HUMAN): include, force-split
    rows, frows = [], []
    for s in S[S.static.isin(['static', 'mixed'])].itertuples():
        m = L.jload(os.path.join(a.out, 'cache', 'meas', s.burst_id + '.json'))
        if m is None:
            continue
        sfr = {r['file']: r for r in SF[SF.burst_id == s.burst_id].to_dict('records')}
        fr = {r['file']: r for r in F[F.burst_id == s.burst_id].to_dict('records')}
        pl = plan.get(s.burst_id, {})
        r, f = profile(s.burst_id, m, sfr, fr, force='include' in pl, force_split='force-split' in pl)
        rows += r
        frows += f
    P = pd.DataFrame(rows)
    P.to_csv(os.path.join(a.out, 'profile.csv'), index=False)
    pd.DataFrame(frows).to_csv(os.path.join(a.out, 'profile_frames.csv'), index=False)
    L.log(a.out, STAGE, 'SUMMARY profile (agent): ' + ', '.join(f'{k} {v}' for k, v in P.cls.value_counts().items())
          + f'; split {int((P.split == "fd_mm").sum())} sub-bursts')  # fmt: skip


if __name__ == '__main__':
    main()
