# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime. numpy only.
"""Step 2 extra: AUC of each single column (no fit) on the 854 frames (target a, sharp vs rest) and on the labelled
round-2 tiles (sharp 1 / soft 0), pooled and per ISO band, burst bootstrap 95 % CI. The AUC is of the column as it is
(a width below 0.5 means narrow edges go with sharp). Human labels only. Usage: step2c.py [resamples]. Writes
$V3_OUT/step2c.md."""

import os
import sys

import numpy as np

import v3lib as L

NB = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
COLS = ['lum_r2post', 'lum_z2_log10', 'r2post_v2', 'raw_tr2', 'raw_sigma', 'ed_w_med', 'ed_w_q25', 'ed_cnr_med', 'ed_n_fit', 'flat_share', 'flatmid_share', 'cls_edge', 'cls_texture', 'cls_bokeh', 'cls_featureless', 'sig_log2_el', 'v2m1_post', 'v2m1_z_REF', 'v2m1_z_B2', 'v1_tot', 'j5_tot']  # fmt: skip


def main():
    D8, T = L.load854(), L.loadtiles()
    out = ['# step 2 extra: single-column AUC (no fit), human labels', '']
    for tag, E, y, lab in (
        ('854 frames, target a', D8, D8['y_a'], np.ones(D8['n'], bool)),
        ('round-2 tiles', T, T['y'], np.isfinite(T['y'])),
    ):
        grp, iso = E['group'][lab], E['iso'][lab]
        RS = L.resamples(grp, NB)
        masks = [('pooled', np.ones(int(lab.sum()), bool))] + [(n, f(iso)) for n, f in L.BANDS]
        out += [
            f'## {tag}',
            '',
            '| column | '
            + ' | '.join(
                f'{n} (n pos/neg {int((y[lab][m] == 1).sum())}/{int((y[lab][m] == 0).sum())})' for n, m in masks
            )
            + ' |',
            '|' + '---|' * 5,
        ]
        for c in COLS:
            x = E[c][lab]
            ok = np.isfinite(x)
            cells = []
            for n, m in masks:
                mm = m & ok
                if (y[lab][mm] == 1).sum() < 5 or (y[lab][mm] == 0).sum() < 3:
                    cells.append('counts only')
                    continue
                o = L.auc(x[mm], y[lab][mm])
                bs = []
                for i in RS:
                    j = i[mm[i]]
                    bs.append(L.auc(x[j], y[lab][j]))
                cells.append(L.f3(o, *L.pct(bs)))
            out.append(f'| {c} | ' + ' | '.join(cells) + ' |')
        out.append('')
    open(os.path.join(L.V3, 'step2c.md'), 'w').write('\n'.join(out) + '\n')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
