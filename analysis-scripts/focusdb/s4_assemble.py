#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb stage 4 (eagle 2026-10-22, research code): manifest and the folder tree of symlinks (ASM_V).

Reads the outputs of stages 1-3 (no decode). Every class and role is an AGENT label.

Classes (one per burst or sub-burst):
  clean                  1-2 sharp frames and >= 2 soft ones, static, measures agree, smooth; split front / back by fd_mm
  motion-pool            a motion burst, or the motion frames of a mixed burst: its sharpest frame (role sharp) and the
                         motion / unregistered frames (role motion)
  rejected-pulsing       separated sharp peaks
  rejected-low-contrast  no visible focus change (fewer than 2 visibly soft frames)
  rejected-jumpy         sharpness jumps in focus order (owner hint: defocus is slow)
  rejected-disagree      Green Detail and the cutoff disagree (the owner checks these first)
  rejected-other         too few static frames, no focus move
  not-screened           fewer than 4 frames with one camera AF box (no target: never rated); manifest only
  missing-source         a frame is unreachable and the burst has no cached measurement; manifest only, never a reject
  owner-excluded         HUMAN: the owner excluded it in <out>/overrides.csv (was clean or clean-subject); label 'human'
  subject-roi-candidates stage 6 proposal: a rejected burst whose subject moves little (all its frames, roles from the
                         subject rescreen)
  clean-subject          stage 6 rescreen inside the subject mask passed (agent, pending the owner's confirmation)
  subject-roi-rejected-* stage 6 rescreen failed; manifest only
  owner-included         HUMAN: the owner forced it in (include) and the unchanged profile rules still fail; reason starts
                         'owner-forced, profile fails' (a forced burst that passes keeps its clean class)
  af-box-replaced        the AF-box rows of a burst whose owner read method (subject-roi, roi-shift, roi-point-auto) passed;
                         manifest only
  reread-*               stage 7 rereads that failed, and the shifts not chosen (reread-alternative); manifest only
Overrides (<out>/overrides.csv, columns burst_or_frame, action, note, params; hand-edited, read at every run, never
written by a script except its header; actions in fdlib.OVERRIDE_ACTIONS and <out>/overrides.README.md). The read method of
a burst is the first of roi-point-auto, roi-shift, subject-roi it has; include and force-split act in the profile stages.
<out>/overrides_applied.csv lists what each line hit.

Tree: <out>/tree/<band>/<class>/<sub_id>/<NN>_<role>[-<side>]_<file>, NN the frame's position in its burst (shot order),
rebuilt at every run (a burst whose band or class changed moves; symlinks only, no CR3 is copied). Mid frames (between
the sharp and the soft limit) and frames left out by the screens are not linked into clean folders.
Manifest: <out>/manifest.jsonl, append only: a row is appended for a sub-burst when its content (band, class, reason, frame
roles, method versions) differs from its last row; <out>/manifest_current.csv and manifest_frames_current.csv hold the
current state.
usage: s4_assemble.py [--out DIR]
"""

import argparse
import json
import math
import os
import shutil
import sys
import time

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fdlib as L

STAGE = 's4'


def versions():
    return dict(inv=L.INV_V, noise=L.NOISE_V, band=L.BAND_V, meas=L.MEAS_V, static=L.STATIC_V, profile=L.PROFILE_V,
                asm=L.ASM_V, sroi=L.SROI_V, reread=L.REREAD_V)  # fmt: skip


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return round(x, 4) if math.isfinite(x) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=L.default_out())
    a = ap.parse_args()
    out = a.out
    B = pd.read_csv(os.path.join(out, 'bursts.csv'), low_memory=False)
    F = pd.read_csv(os.path.join(out, 'frames.csv'), low_memory=False)
    S = pd.read_csv(os.path.join(out, 'static.csv')).set_index('burst_id')
    SF = pd.read_csv(os.path.join(out, 'static_frames.csv'))
    P = pd.read_csv(os.path.join(out, 'profile.csv')) if os.path.isfile(os.path.join(out, 'profile.csv')) else None
    PF = pd.read_csv(os.path.join(out, 'profile_frames.csv')) if P is not None else None
    path_of = {(r.burst_id, r.file): (r.path, int(r.i)) for r in F.itertuples()}
    subs = []  # dict(sub_id, burst_id, band, cls, reason, split, frames=[dict(file, role, side, ...)], scores)

    def frame(bid, file, role, side='', **kw):
        p, i = path_of.get((bid, file), (None, -1))
        return dict(file=file, path=p, i=i, role=role, side=side, **{k: _num(v) for k, v in kw.items()})

    for b in B.itertuples():
        base = dict(burst_id=b.burst_id, band=b.band if isinstance(b.band, str) else '', sn_ref=_num(b.sn_ref),
                    iso=_num(b.iso), lens=b.lens, n=int(b.n))  # fmt: skip
        if not b.screenable:
            subs.append(dict(base, sub_id=b.burst_id, cls='not-screened', reason=f'{b.n_single} frames with one AF box',
                             frames=[]))  # fmt: skip
            continue
        st = S.loc[b.burst_id] if b.burst_id in S.index else None
        if st is None or st['static'] in ('missing-source', 'not-measured', 'error'):
            subs.append(dict(base, sub_id=b.burst_id, cls='missing-source',
                             reason=str(st['static']) if st is not None else 'not measured', frames=[]))  # fmt: skip
            continue
        sf = SF[SF.burst_id == b.burst_id]
        m = L.jload(os.path.join(out, 'cache', 'meas', b.burst_id + '.json')) or {}
        mf = {f['file']: f for f in m.get('frames') or []}
        # motion pool: a motion burst, or the motion frames of a mixed burst, with the burst's sharpest frame
        mot = [
            r for r in sf.itertuples() if r.motion in (True, 1) or (st['static'] == 'motion' and r.unreg in (True, 1))
        ]
        if st['static'] in ('motion', 'mixed') and mot:
            cand = [f for f in mf.values() if f.get('ok') and math.isfinite(L.fnum(f.get('gd_z')))]
            best = max(cand, key=lambda f: L.fnum(f['gd_z'])) if cand else max(
                mf.values(), key=lambda f: L.fnum(f.get('jbox'), -1e9))  # fmt: skip
            fr = [frame(b.burst_id, best['file'], 'sharp', gd_z=best.get('gd_z'), cut=best.get('cut'))]
            for r in mot:
                if r.file != best['file']:
                    fr.append(frame(b.burst_id, r.file, 'motion', smear_amp=r.smear_amp, smear_z=r.smear_z,
                                    content_ncc=r.content_ncc, unreg=int(r.unreg in (True, 1))))  # fmt: skip
            subs.append(dict(base, sub_id=b.burst_id + ('__motion' if st['static'] == 'mixed' else ''),
                             cls='motion-pool', reason=st['why'], static=st['static'], frames=fr))  # fmt: skip
        if st['static'] == 'motion':
            continue
        pr = P[P.burst_id == b.burst_id] if P is not None else []
        if not len(pr):
            subs.append(dict(base, sub_id=b.burst_id, cls='rejected-other', reason='no profile', frames=[]))
            continue
        for r in pr.to_dict('records'):
            pf = PF[PF.sub_id == r['sub_id']]
            fr = [frame(b.burst_id, x.file, x.role, x.side if isinstance(x.side, str) else '', dA=x.dA, dC=x.dC,
                        cut=x.cut, fd_mm=x.fd_mm, c_px=x.c_px) for x in pf.itertuples()]  # fmt: skip
            if r['cls'] != 'clean':  # a rejected folder shows the motion frames too, so the owner sees the whole burst
                for x in sf.itertuples():
                    if x.motion in (True, 1):
                        fr.append(frame(b.burst_id, x.file, 'motion'))
            scores = {k: _num(r.get(k)) for k in ('rho_AC', 'spread_A', 'cut_best', 'fd_c_range', 'fd_rev', 'stepA',
                                                    'monoA_before', 'monoA_after', 'riseA', 'stepC', 'monoC_before',
                                                    'monoC_after', 'riseC', 'pairs_decided', 'pairs_concordant')}  # fmt: skip
            subs.append(dict(base, sub_id=r['sub_id'], cls=r['cls'], reason=r['reason'], split=r['split'],
                             side_rule='fd_mm' if str(r['split']).startswith('fd_mm') else 'none',
                             static=st['static'], order=r['order'], scores=scores, frames=fr))  # fmt: skip
    # ---- subject-ROI rescreen (stage 6, agent): proposals and rescreened sub-bursts; the AF-box rows above stay as they are
    band_of = dict(zip(B.burst_id, B.band))
    sm_p = os.path.join(out, 'subject_moves.csv')
    if os.path.isfile(sm_p) and os.path.getsize(sm_p) > 1:
        MV = pd.read_csv(sm_p)
        SP = (
            pd.read_csv(os.path.join(out, 'subject_profile.csv'))
            if os.path.getsize(os.path.join(out, 'subject_profile.csv')) > 1
            else None
        )
        SPF = pd.read_csv(os.path.join(out, 'subject_profile_frames.csv')) if SP is not None else None
        for r in MV.to_dict('records'):
            if not (r.get('proposed') in (True, 1, 'True') or r.get('listed') in (True, 1, 'True')):
                continue
            bid = r['burst_id']
            g = F[F.burst_id == bid].sort_values('i')
            roles = {}
            if SPF is not None:
                for x in SPF[(SPF.burst_id == bid) & ~SPF.sub_id.str.endswith('__back')].itertuples():
                    roles[x.file] = x.role
            fr = [frame(bid, f, roles.get(f, 'frame')) for f in g.file]
            mv = {k: _num(r.get(k)) for k in ('det_share', 'iou_med', 'iou_min', 'size_ratio', 'move_raw', 'move_res')}
            subs.append(dict(burst_id=bid, band=band_of.get(bid) if isinstance(band_of.get(bid), str) else '',
                             sub_id=bid + '__sroi-candidate', cls='subject-roi-candidates',
                             reason=('listed by the owner; ' if r.get('listed') in (True, 1, 'True') else '')
                             + f"proposed: subject moves little (af class {r.get('af_class')})", method=L.SROI_V,
                             det_v=r.get('det_v'), scores=mv, frames=fr))  # fmt: skip
        if SP is not None:
            for r in SP.to_dict('records'):
                bid = r['burst_id']
                pf = SPF[SPF.sub_id == r['sub_id']]
                fr = [frame(bid, x.file, x.role, x.side if isinstance(x.side, str) else '', dA=x.dA, dC=x.dC, cut=x.cut,
                            fd_mm=x.fd_mm) for x in pf.itertuples()]  # fmt: skip
                scores = {k: _num(r.get(k)) for k in ('spread_A', 'cut_best', 'stepA', 'monoA_before', 'monoA_after', 'riseA',
                                                        'pairs_decided', 'pairs_concordant')}  # fmt: skip
                subs.append(dict(burst_id=bid, band=band_of.get(bid) if isinstance(band_of.get(bid), str) else '',
                                 sub_id=r['sub_id'], cls=r['sroi_class'], reason=r['reason'], split=r['split'],
                                 side_rule='fd_mm' if str(r['split']).startswith('fd_mm') else 'none', method=L.SROI_V,
                                 det_v=r.get('det_v'), af_class=r.get('af_class'), scores=scores, frames=fr))  # fmt: skip
    # ---- stage 7 rereads (agent): the sharpness read at a shifted or automatic point, for the owner's bursts only
    rp = os.path.join(out, 'reread_profile.csv')
    if os.path.isfile(rp) and os.path.getsize(rp) > 1:
        RP = pd.read_csv(rp)
        RPF = pd.read_csv(os.path.join(out, 'reread_profile_frames.csv'))
        for r in RP.to_dict('records'):
            bid = r['burst_id']
            pf = RPF[RPF.sub_id == r['sub_id']]
            fr = [frame(bid, x.file, x.role, x.side if isinstance(x.side, str) else '', dA=x.dA, dC=x.dC, cut=x.cut,
                        fd_mm=x.fd_mm) for x in pf.itertuples()]  # fmt: skip
            scores = {k: _num(r.get(k)) for k in ('spread_A', 'cut_best', 'stepA', 'monoA_before', 'monoA_after', 'riseA',
                                                    'pairs_decided', 'pairs_concordant')}  # fmt: skip
            cls = r['cls'] if r['cls'] in ('clean', 'owner-included') else 'reread-' + r['cls']
            subs.append(dict(burst_id=bid, band=band_of.get(bid) if isinstance(band_of.get(bid), str) else '',
                             sub_id=r['sub_id'], cls=cls, reason=r['reason'], split=r['split'],
                             side_rule='fd_mm' if str(r['split']).startswith('fd_mm') else 'none', method=r['method'],
                             scores=scores, frames=fr))  # fmt: skip
    # ---- owner overrides (HUMAN decisions, <out>/overrides.csv): they beat the screens at every run
    plan = L.owner_plan(out, F)
    PASS = ('clean', 'clean-subject', 'owner-included')
    for bid, pl in plan.items():
        mine = [r for r in subs if r['burst_id'] == bid]
        for r in mine:
            r['owner'] = ';'.join(sorted(pl))
        meth = next((m for m in L.READ_ORDER if m in pl), None)
        if meth is not None:
            tag = {'roi-point-auto': '__auto', 'roi-shift': '__shift', 'subject-roi': '__sroi__'}[meth]
            rows = [
                r for r in mine if (tag in r['sub_id'] or (meth == 'subject-roi' and r['sub_id'].endswith('__sroi')))
            ]
            if meth == 'roi-shift':  # several shifts: the first (in the owner's order) that passes, else the first
                names = []
                for r in rows:
                    v = r['sub_id'].split('__shift-')[1].split('__')[0]
                    if v not in names:
                        names.append(v)
                order = names  # stage 7 writes the shifts in the owner's params order
                good = [v for v in order if any(r['cls'] in PASS for r in rows if f'__shift-{v}' in r['sub_id'])]
                pick = (good or order or [None])[0]
                for r in rows:
                    if pick is None or f'__shift-{pick}' not in r['sub_id']:
                        r.update(cls='reread-alternative', reason=f'not the chosen shift ({r["cls"]}: {r["reason"]})')
                rows = [r for r in rows if r['cls'] != 'reread-alternative']
            if any(r['cls'] in PASS for r in rows):
                for r in mine:
                    if r in rows or r['cls'] in ('motion-pool', 'subject-roi-candidates') or '__auto' in r['sub_id'] \
                            or '__shift' in r['sub_id'] or '__sroi' in r['sub_id']:  # fmt: skip
                        continue
                    r.update(cls='af-box-replaced', reason=f'owner read method {meth} (was {r["cls"]}: {r["reason"]})')
        if 'include' in pl:  # the forced rows that fail the unchanged rules carry the human label
            for r in mine:
                if r['cls'] == 'owner-included':
                    r['label'] = 'human'
        for o in pl.get('exclude', []):
            for r in mine:
                if r['cls'] not in PASS:
                    continue
                if o['frames'] is not None and not any((bid, f['file']) in o['frames'] for f in r['frames']):
                    continue
                r.update(cls='owner-excluded', label='human',
                         reason=f'owner: {o["note"]} (was {r["cls"]}; overrides.csv line {o["line"]})')  # fmt: skip
        if 'confirm' in pl:
            for r in mine:
                if r['cls'] in ('clean', 'clean-subject'):
                    r.update(label='human', reason='owner-confirmed; ' + r['reason'])
    applied = []
    for o in L.read_overrides(out):
        ids, _f = L.resolve_token(o['burst_or_frame'], F)
        hit = sorted(f"{r['sub_id']} ({r['cls']})" for r in subs if r['burst_id'] in ids and r.get('owner')
                     and r['cls'] not in ('motion-pool', 'subject-roi-candidates'))  # fmt: skip
        st = (
            'no burst matches'
            if not ids
            else ('unknown action' if o['action'] not in L.OVERRIDE_ACTIONS else 'applied')
        )
        applied.append(dict(o, bursts=';'.join(sorted(ids)), sub_bursts=';'.join(hit), status=st))
    if applied:
        pd.DataFrame(applied).to_csv(os.path.join(out, 'overrides_applied.csv'), index=False)
        for x in applied:
            L.log(out, STAGE, f'override line {x["line"]} {x["burst_or_frame"]} {x["action"]}: {x["status"]}')
    for r in subs:
        r.setdefault('label', 'agent')
    # ---- manifest (append only) and current tables
    ver = versions()
    mp = os.path.join(out, 'manifest.jsonl')
    last = {}
    if os.path.isfile(mp):
        with open(mp, encoding='utf-8') as f:
            for line in f:
                try:
                    r = json.loads(line)
                    last[r['sub_id']] = r
                except ValueError:
                    pass

    def content(r):
        return json.dumps([r.get('band'), r['cls'], r.get('reason'), [(f['file'], f['role'], f['side']) for f in r['frames']],
                           r.get('versions')], sort_keys=True)  # fmt: skip

    stamp = time.strftime('%Y-%m-%dT%H:%M:%S')
    n_new = 0
    with open(mp, 'a', encoding='utf-8') as f:
        for r in subs:
            r['versions'] = ver
            if r['sub_id'] in last and content(last[r['sub_id']]) == content(r):
                continue
            f.write(json.dumps(dict(r, run=stamp), default=L._np_default) + '\n')
            n_new += 1
    cur = [{k: v for k, v in r.items() if k not in ('frames', 'scores', 'versions')} | (r.get('scores') or {})
           | dict(n_frames=len(r['frames']), n_sharp=sum(f['role'] == 'sharp' for f in r['frames']),
                  n_soft=sum(f['role'] == 'soft' for f in r['frames'])) for r in subs]  # fmt: skip
    pd.DataFrame(cur).to_csv(os.path.join(out, 'manifest_current.csv'), index=False)
    pd.DataFrame(
        [dict(sub_id=r['sub_id'], band=r.get('band'), cls=r['cls'], **f) for r in subs for f in r['frames']]
    ).to_csv(os.path.join(out, 'manifest_frames_current.csv'), index=False)
    # ---- folder tree, rebuilt
    tree, tmp = os.path.join(out, 'tree'), os.path.join(out, 'tree.new')
    shutil.rmtree(tmp, ignore_errors=True)
    n_links = 0
    for r in subs:
        if (
            r['cls'] in ('not-screened', 'missing-source')
            or r['cls'].startswith('subject-roi-rejected')
            or not r['frames']
        ):
            continue
        d = os.path.join(tmp, r['band'] or 'noband', r['cls'], r['sub_id'])
        os.makedirs(d, exist_ok=True)
        for f in r['frames']:
            if f['role'] == 'mid' and r['cls'] in ('clean', 'clean-subject', 'owner-included'):
                continue
            if not f['path']:
                continue
            tag = f['role'] + (f'-{f["side"]}' if f['side'] and f['side'] not in ('unknown', '') else '')
            os.symlink(f['path'], os.path.join(d, f'{int(f["i"]):02d}_{tag}_{f["file"]}'))
            n_links += 1
    shutil.rmtree(tree, ignore_errors=True)
    if os.path.isdir(tmp):
        os.replace(tmp, tree)
    C = pd.DataFrame(cur)
    L.log(out, STAGE, f'SUMMARY {len(subs)} manifest rows ({n_new} appended), {n_links} symlinks under {tree}; '
          + ', '.join(f'{k} {v}' for k, v in C.cls.value_counts().items()))  # fmt: skip


if __name__ == '__main__':
    main()
