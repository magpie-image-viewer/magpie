# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime. numpy only.
"""Step 2 on the round-2 tiles with a NON-circular outcome (coordinator protocol change after the jay checkpoint).

The old tile label is the verdict of the picked reading's own rank, so 22 of the 27 soft labels come from JPEG picks and
any AUC on it favours JPEG components by construction. The outcome here is the user's choice per tile:
  y = 1  the user picked a RAW reading (v1 or v2; pick 2 or 3)
  y = 0  the user picked the JPEG reading (pick 1)
on all tiles of the table (mid tiles included: the outcome does not use the verdict).

The tiles are disagreement tiles: J and the RAW readings sit on opposite sides. A candidate predicts "RAW picked" when
it moves away from J towards the other side. Score = -sign(J rank - 0.5) * (candidate rank - J rank): large when the candidate
rank lies on the opposite side of J, 0 for J itself (AUC 0.5 by construction), negative when it sides with J.
Candidate ranks are percentile ranks inside the tile's stratum in the picker's reference sample (as step2b); v1, v2 and J5 are
the picker's own tile ranks; v3a/b/c and v2m1 (v2 with the documented bands) are scored from the reference sample.
v3a/b/c are fitted on the 854 frames (target a, lambda 5), so the tiles are out of sample for them.
Caveat: pick 2 / 3 means the user took that reading itself, so v1 and v2 tile ranks are tied to the outcome by how the
tiles were built; read v1 and v2 as a ceiling, not as a fair baseline.

Usage: step2d.py [resamples]. Writes $V3_OUT/step2d.md. All labels are the user's own picks (human)."""

import os
import sys

import numpy as np

import v3lib as L

NB = int(sys.argv[1]) if len(sys.argv) > 1 else 2000


def main():
    D8, T, Rf = L.load854(), L.loadtiles(), L.loadref()
    le0 = float(np.nanmedian(D8['sig_log2_el']))
    pick = T['pick']
    ok = np.isin(pick, (1, 2, 3))
    y = np.where(pick >= 2, 1.0, 0.0)
    rj = T['tile_rank_j']
    ranks = {'J5 (picker)': rj, 'v1 (picker)': T['tile_rank_v1'], 'v2 (picker)': T['tile_rank_v2']}
    y8 = D8['y_a']

    def strat_rank(sr, st):
        rk = np.full(T['n'], np.nan)
        for i in range(T['n']):
            s = Rf['stratum'] == T['stratum'][i]
            rk[i] = L.rank_in(sr[s], st[i]) if s.any() else np.nan
        return rk

    ranks['v2m1 (documented bins)'] = strat_rank(Rf['v2m1_post'], T['v2m1_post'])
    for nm in ('v3a', 'v3b', 'v3c'):
        X8, _ = L.design_v3(D8, nm, le0)
        Xr, _ = L.design_v3(Rf, nm, le0)
        Xt, _ = L.design_v3(T, nm, le0)
        sc = L.fit_score(X8, y8, np.vstack([Xr, Xt]), 5.0)
        ranks[nm] = strat_rank(sc[: len(Xr)], sc[len(Xr) :])
    side = np.where(rj >= 0.5, 1.0, -1.0)
    scores = {k: -side * (v - rj) for k, v in ranks.items()}
    names = list(scores)
    iso, grp = T['iso'], T['group']
    RS = L.resamples(grp[ok], NB)
    out = ['# step 2d: round-2 tiles, outcome = user picked a RAW reading (v1 or v2) vs the JPEG reading', '']
    out.append(
        f'Tiles {int(ok.sum())}: RAW picked {int((y[ok] == 1).sum())}, JPEG picked {int((y[ok] == 0).sum())}, bursts {len(np.unique(grp[ok]))}. Outcome does not use the tile verdict, so it is not circular in the label sense. Score and caveats: see the script header.'
    )
    out.append('')
    masks = [('pooled', np.ones(int(ok.sum()), bool))] + [(n, f(iso[ok])) for n, f in L.BANDS]
    yl = y[ok]
    out.append(
        '| candidate | '
        + ' | '.join(f'{n} (RAW/JPEG {int((yl[m] == 1).sum())}/{int((yl[m] == 0).sum())})' for n, m in masks)
        + ' |'
    )
    out.append('|' + '---|' * (1 + len(masks)))
    Sl = {k: np.where(np.isfinite(v), v, 0.0)[ok] for k, v in scores.items()}
    allst = []
    for lbl, mk in masks:
        if (yl[mk] == 1).sum() < 5 or (yl[mk] == 0).sum() < 3:
            allst.append(None)
            continue
        pairs = [(a, 'v1 (picker)') for a in names if a != 'v1 (picker)'] + [
            ('v3a', 'v2m1 (documented bins)'),
            ('v3c', 'v3a'),
        ]
        allst.append((L.cond_stats(Sl, yl, mk, RS, names, pairs), pairs))
    for nm in names:
        cells = []
        for st in allst:
            cells.append('counts only' if st is None else L.f3(st[0][0][nm], *st[0][1][nm]))
        out.append(f'| {nm} | ' + ' | '.join(cells) + ' |')
    out += ['', 'Paired AUC differences (same tiles)', '']
    pairs = allst[0][1]
    out.append('| condition | ' + ' | '.join(f'{a} - {b}' for a, b in pairs) + ' |')
    out.append('|' + '---|' * (1 + len(pairs)))
    for (lbl, mk), st in zip(masks, allst):
        out.append(
            f'| {lbl} | ' + ' | '.join('counts only' if st is None else L.f3(*st[0][2][p]) for p in pairs) + ' |'
        )
    out.append('')
    open(os.path.join(L.V3, 'step2d.md'), 'w').write('\n'.join(out) + '\n')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
