#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb stage 5 (eagle 2026-10-22, research code): the report.

Prints and writes <out>/report.md:
  1. counts per band x class (agent classes), the band cuts (PROVISIONAL while the library is partly unreachable)
  2. reject reasons per class
  3. bursts where Green Detail and the cutoff disagree (rejected-disagree): the owner checks these first
  4. smoothness of the clean bursts (owner hint: defocus is slow): largest neighbour step over the range, arm monotone
     shares, the worst ones
  5. optional, with --owner-set (a Pair Rating set file) and --owner-picks (a SCRATCH COPY of its picks.csv): the owner's
     motion marks (HUMAN; the last row of a frame wins) against the static screen's motion flags (AGENT), and the class of
     the bursts the owner named (--owner-bursts 34,55,56: list numbers of the set)
usage: s5_report.py [--out DIR] [--owner-set SET.json --owner-picks PICKS.csv --owner-bursts 34,55,56]
"""

import argparse
import csv
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fdlib as L


def md_table(df):
    cols = [str(c) for c in df.columns]
    lines = ['| ' + ' | '.join(cols) + ' |', '|' + '---|' * len(cols)]
    for r in df.itertuples(index=False):
        lines.append(
            '| ' + ' | '.join('' if pd.isna(v) else (f'{v:.2f}' if isinstance(v, float) else str(v)) for v in r) + ' |'
        )
    return '\n'.join(lines)


def owner_section(out, a):
    meta = L.jload(os.path.join(out, 'cache', 'meta.json'), {}) or {}
    F = pd.read_csv(os.path.join(out, 'frames.csv'), low_memory=False)
    key = {(r.file, r.time): r.burst_id for r in F.itertuples()}
    S = json.load(open(a.owner_set, encoding='utf-8'))
    rows = []
    for no, b in enumerate(S['bursts'], 1):
        for x in b['frames']:
            m = meta.get(x['path'])
            rows.append(dict(no=no, first=b['first'], file=os.path.basename(x['path']),
                             burst_id=key.get((m['file'], m['time'])) if m else None))  # fmt: skip
    O = pd.DataFrame(rows)
    first_no = {b['first']: no for no, b in enumerate(S['bursts'], 1)}
    state = {}
    with open(a.owner_picks, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r.get('pick') == 'motion':
                state[(first_no.get(r['burst'].split('/')[-1].split('+')[0]), r['a'])] = r.get('note')
    O['owner_motion'] = [state.get((n, f)) == 'motion' for n, f in zip(O.no, O.file)]
    SF = pd.read_csv(os.path.join(out, 'static_frames.csv'))
    X = O.merge(SF, on=['burst_id', 'file'], how='left')
    M = pd.read_csv(os.path.join(out, 'manifest_current.csv'))
    MF = pd.read_csv(os.path.join(out, 'manifest_frames_current.csv'))
    lines = ['## 5. Against the owner (HUMAN labels; the screens are AGENT labels)', '']
    mot = X[X.owner_motion]
    meas = mot[mot.ok.notna()]
    oth = X[~X.owner_motion & X.ok.notna()]
    lines.append(f'- Owner motion marks: {len(mot)} frames in {mot.no.nunique()} set bursts; {len(meas)} measured (the rest '
                 f'are in bursts with fewer than 4 one-box frames). Screen motion flag on {int(meas.motion.fillna(False).astype(bool).sum())} '
                 f'of {len(meas)}; on {oth.motion.fillna(False).astype(bool).mean() * 100:.1f} % of the {len(oth)} unmarked set frames '
                 '(unmarked is not "no motion": the owner marks blur he notices while rating).')  # fmt: skip
    in_pool = MF[(MF.cls == 'motion-pool')]
    hit = set(zip(in_pool.sub_id.str.replace('__motion', '', regex=False), in_pool.file))
    lines.append(f'- Owner-marked frames in the motion pool (as motion or as the kept sharp frame): '
                 f'{sum((b, f) in hit for b, f in zip(meas.burst_id, meas.file))} of {len(meas)}.')  # fmt: skip
    lines.append('')
    rows = []
    for n in [int(x) for x in (a.owner_bursts or '').split(',') if x]:
        bid = O[O.no == n].burst_id.iloc[0] if (O.no == n).any() else None
        cl = M[M.burst_id == bid][['sub_id', 'cls', 'reason']].to_dict('records') if bid else []
        rows.append(dict(list_no=n, burst_id=bid, classes='; '.join(f"{c['cls']} ({c['reason']})" for c in cl)))
    if rows:
        lines += [md_table(pd.DataFrame(rows)), '']
    return lines


def split_check(out):
    """every front / back pair: both halves hold the same sharp frames (the anchors, owner rule 2026-10-22), front frames
    have fd_mm nearer than the best sharp frame, back frames farther (frames without fd follow the time rule, not checked)"""
    MF = pd.read_csv(os.path.join(out, 'manifest_frames_current.csv'))
    sp = MF[MF.sub_id.str.endswith(('__front', '__back'))].copy()
    sp['base'] = sp.sub_id.str.replace(r'__(front|back)$', '', regex=True)
    rows = []
    for base, g in sp.groupby('base'):
        f, b = g[g.sub_id.str.endswith('__front')], g[g.sub_id.str.endswith('__back')]
        sf, sb = set(f[f.role == 'sharp'].file), set(b[b.role == 'sharp'].file)
        best = g[(g.role == 'sharp') & (g.dA.abs() < 1e-9)]
        fdb = float(best.fd_mm.iloc[0]) if len(best) else float('nan')
        wrong_f = f[(f.role != 'sharp') & (f.fd_mm >= fdb)].file.tolist()
        wrong_b = b[(b.role != 'sharp') & (b.fd_mm <= fdb)].file.tolist()
        if sf != sb or not sf or wrong_f or wrong_b:
            rows.append(dict(pair=base, sharp_front=' '.join(sorted(sf)), sharp_back=' '.join(sorted(sb)),
                             front_not_nearer=' '.join(wrong_f), back_not_farther=' '.join(wrong_b)))  # fmt: skip
    n = sp.base.nunique()
    lines = ['## 7. Split check (sharp frames anchor both halves; sides by fd_mm)', '']
    lines.append(f'{n} front / back pairs; {len(rows)} break the rule.')
    lines.append('')
    if rows:
        lines += [md_table(pd.DataFrame(rows)), '']
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=L.default_out())
    ap.add_argument('--owner-set', default='')
    ap.add_argument('--owner-picks', default='')
    ap.add_argument('--owner-bursts', default='')
    a = ap.parse_args()
    out = a.out
    M = pd.read_csv(os.path.join(out, 'manifest_current.csv'))
    bands = L.jload(os.path.join(out, 'bands.json'), {})
    lines = [
        '# focusdb report',
        '',
        f'Made {pd.Timestamp.now():%Y-%m-%d %H:%M}. Every class is an AGENT label (a screen).',
        '',
    ]
    lines.append(f'Band cuts in sn_ref (Reference-Exposure Noise): {bands.get("cuts")} '
                 f'({"PROVISIONAL" if bands.get("provisional") else "final"}, rule {bands.get("v")}).')  # fmt: skip
    lines.append('')
    lines.append('## 1. Bursts (or sub-bursts) per band and class')
    lines.append('')
    ct = pd.crosstab(M.band.fillna('').replace('', '(none)'), M.cls, margins=True, margins_name='all')
    lines += [md_table(ct.reset_index()), '']
    lines.append('## 2. Reject reasons')
    lines.append('')
    R = M[M.cls.str.startswith('rejected')].copy()
    R['why'] = R.reason.str.replace(r'R52_\d+\.CR3', 'F', regex=True).str.replace(r'[-0-9.]+', '#', regex=True).str[:70]
    lines += [
        md_table(
            R.groupby(['cls', 'why']).size().reset_index(name='n').sort_values(['cls', 'n'], ascending=[True, False])
        ),
        '',
    ]
    lines.append('## 3. The two sharpness measures disagree (check first)')
    lines.append('')
    D = M[M.cls == 'rejected-disagree'][['sub_id', 'band', 'reason']]
    D = D.assign(folder=[f'tree/{b}/rejected-disagree/{s}' for s, b in zip(D.sub_id, D.band)])
    lines += [md_table(D), '']
    lines.append('## 4. Smoothness of the clean bursts (defocus is slow)')
    lines.append('')
    C = M[M.cls == 'clean']
    if len(C):
        q = C[['stepA', 'monoA_before', 'monoA_after', 'riseA', 'stepC', 'monoC_before', 'monoC_after']].describe(
            percentiles=[0.1, 0.5, 0.9]).T[['count', '10%', '50%', '90%', 'max']]  # fmt: skip
        lines += [md_table(q.reset_index().rename(columns={'index': 'reading'})), '']
        w = C.sort_values('stepA', ascending=False).head(10)[
            ['sub_id', 'band', 'stepA', 'riseA', 'monoA_before', 'monoA_after']
        ]
        lines += ['Largest neighbour steps among the clean ones:', '', md_table(w), '']
    mvp = os.path.join(out, 'subject_moves.csv')
    if os.path.isfile(mvp) and os.path.getsize(mvp) > 1:
        MV = pd.read_csv(mvp)
        lines += ['## 6. Subject-ROI rescreen (stage 6, agent)', '']
        lines.append(
            f'{len(MV)} rejected bursts screened for subject movement; proposals per band (subject moves little):'
        )
        lines.append('')
        if 'proposed' in MV:
            lines += [md_table(pd.crosstab(MV.band, MV.proposed.fillna(False).astype(bool)).reset_index()), '']
        cs = M[M.cls.isin(['clean-subject', 'owner-excluded'])][['sub_id', 'band', 'cls', 'label', 'reason']]
        if len(cs):
            lines += ['Rescreen passes and owner exclusions:', '', md_table(cs), '']
        ap_ = os.path.join(out, 'overrides_applied.csv')
        if os.path.isfile(ap_):
            lines += ['Owner overrides (HUMAN, overrides.csv):', '', md_table(pd.read_csv(ap_)), '']
    lines += split_check(out)
    if a.owner_set and a.owner_picks:
        lines += owner_section(out, a)
    txt = '\n'.join(lines) + '\n'
    with open(os.path.join(out, 'report.md'), 'w', encoding='utf-8') as f:
        f.write(txt)
    print(txt)
    L.log(out, 's5', f'SUMMARY report written: {os.path.join(out, "report.md")}')


if __name__ == '__main__':
    main()
