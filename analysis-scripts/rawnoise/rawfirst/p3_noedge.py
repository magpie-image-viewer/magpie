# THROWAWAY spike code (raw-first, 2026-10-11). Not runtime. numpy only. HUMAN labels (round 7 and spot 9 picks, scratch copies).
"""p3: do RAW-image box features find edge tiles on frames where the JPEG box reading has none (noedge)?

Items: round 7 (rater7 strata + picks, 108 items, 103 graded) and spot 9 (24 items, 24 graded; rotated frames use the stored box as unrotated JPEG
pixels, like the rest of the pipeline), plus round 6 strata rows of the ge6400 band (no human grade: coverage only). For each item the JPEG
crop and the RAW variants FDT FDM PDT PDM of p1_feat.py are measured (library box, Diffraction Correction not applied: raw widths).
Reports per set and grade: frames with a finite es_q75 (tile75) from the JPEG and from each RAW variant, median tile75, and the single feature
AUC (sharp vs not sharp, sharp vs soft; es_q75 is higher for sharper, as the stored columns) of fa_p and tile75 on the frames that have the feature. No model is refit here.
Usage: p3_noedge.py  -> $FUSCAL_OUT/p3_items.csv, p3_noedge.txt"""

import csv
import io
import os

import numpy as np
from PIL import Image

import p1_feat as P1
import v3lib as L
from field import cppbox, cr3

SC = os.environ['MAGPIE_SCRATCH']
OUT = P1.OUT
VAR4 = ['FDT', 'FDM', 'PDT', 'PDM']


def rd(p):
    return list(csv.DictReader(open(p)))


def replay(p):
    st = {}
    for r in rd(p):
        if r['undo'] == '1':
            st.pop(int(r['item']), None)
        else:
            st[int(r['item'])] = r['pick']
    return st


def items():
    out = []
    st = rd(os.path.join(SC, 'rater7', 'strata.csv'))
    pk = replay(os.path.join(SC, 'rater7', 'picks.csv'))
    for k, r in enumerate(st):
        out.append(
            (
                'r7',
                r['file'],
                os.path.join(SC, 'rater7', 'work', 'links', r['tag'], r['file']),
                r['box'],
                r['iso'],
                pk.get(int(r['idx']), 'none'),
                r['noedge'] == '1',
            )
        )
    st = rd(os.path.join(SC, 'spot9', 'round', 'strata.csv'))
    pk = replay(os.path.join(SC, 'spot9', 'round', 'picks.csv'))
    for r in st:
        out.append(('s9', r['file'], r['source'], r['box'], r['iso'], pk.get(int(r['idx']), 'none'), False))
    for r in rd(os.path.join(SC, 'rater6', 'strata.csv')):
        if r['band'] == 'ge6400':
            out.append(
                (
                    'r6',
                    r['file'],
                    os.path.join(SC, 'rater6', 'work', 'links', r['tag'], r['file']),
                    r['box'],
                    r['iso'],
                    'none',
                    False,
                )
            )
    return out


def feats(path, box, iso):
    _, jpg = cr3.read_cr3(path)
    W, H = Image.open(io.BytesIO(jpg)).size
    Rd = (
        max(0, box[0] - P1.MARGIN) & ~1,
        max(0, box[1] - P1.MARGIN) & ~1,
        min(W, box[2] + P1.MARGIN),
        min(H, box[3] + P1.MARGIN),
    )
    jc = cppbox.jpeg_luma_u8(jpg, Rd)
    bx = (box[0] - Rd[0], box[1] - Rd[1], box[2] - Rd[0], box[3] - Rd[1])
    res = {'J': P1.measure(jc, bx, iso)[1]}
    for dec, pm in (('F', 15), ('P', 15 | P1.PRUNE_HF)):
        m, cfa, meta, _ = P1.plane(path, Rd, pm)
        y = P1.luma_d(m, cfa, meta)
        for tn in 'TM':
            res[dec + 'D' + tn] = P1.measure(P1.tone(y, jc, tn), bx, iso)[1]
    return res


def main():
    cppbox.load()
    rows = []
    for s, f, path, box, iso, pick, ne in items():
        box = tuple(int(float(v)) for v in box.split(','))
        try:
            R = feats(path, box, float(iso))
        except Exception as e:  # noqa
            print('ERR', s, f, repr(e), flush=True)
            continue
        for v, d in R.items():
            rows.append(
                dict(
                    set=s,
                    file=f,
                    grade=pick,
                    noedge7=int(ne),
                    iso=iso,
                    variant=v,
                    **{k: d[k] for k in ('es_q75', 'ob_q25', 'tiles_c', 'noise_sigma', 'p_sharp')},
                )
            )
        print(s, f, pick, ' '.join(f"{v}:{R[v]['es_q75']:.2f}" for v in R), flush=True)
    keys = list(rows[0])
    w = csv.DictWriter(open(os.path.join(OUT, 'p3_items.csv'), 'w', newline=''), keys)
    w.writeheader()
    w.writerows(rows)
    rep(rows)


def rep(rows):
    out = []
    say = lambda s='': (print(s, flush=True), out.append(s))
    A = {}
    for r in rows:
        A.setdefault((r['set'], r['file']), {})[r['variant']] = r
    for sname in ('r7', 's9', 'r6'):
        its = {k: v for k, v in A.items() if k[0] == sname}
        say(f'\n## set {sname}: frames {len(its)}')
        for lab, sel in (
            ('noedge in the earlier run (round 7 flag)', lambda v: v['J']['noedge7'] == '1' or v['J']['noedge7'] == 1),
            ('JPEG es_q75 missing now', lambda v: not np.isfinite(float(v['J']['es_q75']))),
            ('all', lambda v: True),
        ):
            sub = {k: v for k, v in its.items() if sel(v)}
            if not sub or (sname != 'r7' and lab.startswith('noedge in')):
                continue
            for g in ('sharp', 'mid', 'soft', 'none'):
                gs = {k: v for k, v in sub.items() if v['J']['grade'] == g}
                if not gs:
                    continue
                fin = {var: sum(np.isfinite(float(v[var]['es_q75'])) for v in gs.values()) for var in ['J'] + VAR4}
                med = {
                    var: np.nanmedian([float(v[var]['es_q75']) for v in gs.values()]) if fin[var] else float('nan')
                    for var in fin
                }
                say(
                    f'  [{lab}] grade {g}: n {len(gs)}; finite es_q75 '
                    + ', '.join(f'{k} {v}' for k, v in fin.items())
                    + '; median es_q75 '
                    + ', '.join(f'{k} {v:.2f}' for k, v in med.items())
                )
    say('\n## single-feature AUC on graded frames with the feature (HUMAN grades; small n, no CI beyond the count)')
    for sname in ('r7', 's9', 'both'):
        its = [
            v
            for k, v in A.items()
            if (k[0] == sname or (sname == 'both' and k[0] in ('r7', 's9')))
            and v['J']['grade'] in ('sharp', 'mid', 'soft')
        ]
        for feat, sgn in (('es_q75', 1), ('p_sharp', 1)):
            for var in ['J'] + VAR4:
                x = np.array([float(v[var][feat]) for v in its])
                g = np.array([v['J']['grade'] for v in its])
                ok = np.isfinite(x)
                for lab, pos, neg in (
                    ('sharp vs mid+soft', ('sharp',), ('mid', 'soft')),
                    ('sharp vs soft', ('sharp',), ('soft',)),
                ):
                    mk = ok & np.isin(g, pos + neg)
                    yy = np.isin(g, pos)[mk]
                    if yy.sum() and (~yy).sum():
                        say(
                            f'  {sname} {feat} {var} {lab}: n {int(mk.sum())} ({int(yy.sum())} sharp) AUC {L.auc(sgn * x[mk], yy):.3f}'
                        )
    open(os.path.join(OUT, 'p3_noedge.txt'), 'w').write('\n'.join(out) + '\n')


if __name__ == '__main__':
    main()
