# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime. numpy only.
"""Step 2 extras on the round-2 tiles.

1. Kill check: do the edge and flatness columns separate the "border on flat background" tiles (pick 1, J tile rank >=
   0.67, both RAW tile ranks < 0.3) from the J-wrong tiles (pick 2 or 3: the user took a RAW reading against J)? Medians,
   quartiles and the AUC of each column (FB vs JW) with a burst bootstrap CI. Also against the other pick-1 tiles.
2. Rank metric: v3a / v3b / v3c fitted on all 854 frames (target a, lambda 5), scored on the reference sample of the
   picker (the AF-box distribution per stratum) and on the tiles; each tile's rank is its score's percentile within its
   stratum's reference scores; verdict = rank >= 0.67 sharp, <= 0.33 soft, else mid. Verdict accuracy against the tile
   label (as the round-2 numbers: mid counts wrong), pooled and per ISO band, and the share of the flat-background tiles
   that v3 ranks sharp (v1 and v2 rank them under 0.3 by definition). The v3 fit is on the 854 frames, so the tiles are out
   of sample; the reference sample may share frames with the 854 (not checked).

Usage: step2b.py [resamples]. Writes $V3_OUT/step2b.md."""

import os
import sys

import numpy as np

import v3lib as L

NB = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
OUT = []


def say(s=''):
    OUT.append(s)
    print(s, flush=True)


def verdict(r):
    return np.where(r >= 0.67, 1, np.where(r <= 0.33, 0, -1))


def boot_mean(v, grp, mask, RS):
    """mean of v over the mask rows with the burst bootstrap CI -> (mean, lo, hi, n)"""
    obs = float(np.mean(v[mask]))
    bs = [float(np.mean(v[i[mask[i]]])) for i in RS if mask[i].any()]
    lo, hi = L.pct(bs)
    return obs, lo, hi, int(mask.sum())


def main():
    D8, T, Rf = L.load854(), L.loadtiles(), L.loadref()
    le0 = float(np.nanmedian(D8['sig_log2_el']))
    pick, rj, r1, r2 = T['pick'], T['tile_rank_j'], T['tile_rank_v1'], T['tile_rank_v2']
    FB = (pick == 1) & (rj >= 0.67) & (r1 < 0.3) & (r2 < 0.3)
    JW = (pick == 2) | (pick == 3)
    P1 = (pick == 1) & ~FB
    say(f'# step 2 extras: kill check and rank metric on the {T["n"]} round-2 tiles (human picks)')
    say()
    say(
        f'Groups: flat-background border FB (pick 1, J rank >= 0.67, v1 and v2 ranks < 0.3): {int(FB.sum())} tiles, {len(np.unique(T["group"][FB]))} bursts; J-wrong JW (pick 2 or 3): {int(JW.sum())} tiles, {len(np.unique(T["group"][JW]))} bursts; other pick-1 tiles P1: {int(P1.sum())}.'
    )
    say()
    say('## Kill check: edge, flatness and content columns, FB against JW and against P1')
    say()
    cols = ['ed_w_med', 'ed_w_q25', 'ed_cnr_med', 'ed_n_fit', 'ed_n_cand', 'flat_share', 'flatmid_share', 'cls_edge', 'cls_texture', 'cls_bokeh', 'cls_featureless', 'sig_log2_el', 'rel_p90', 'tile_d', 'yolo_cov']  # fmt: skip
    say(
        '| column | FB median [q25, q75] (n finite) | JW median [q25, q75] | P1 median [q25, q75] | AUC FB vs JW [95 % CI] | AUC FB vs P1 [95 % CI] |'
    )
    say('|---|---|---|---|---|---|')
    sub = FB | JW
    RS_j = L.resamples(T['group'][sub], NB)
    sub2 = FB | P1
    RS_p = L.resamples(T['group'][sub2], NB)

    def q(x, m):
        v = x[m]
        v = v[np.isfinite(v)]
        return (
            f'{np.median(v):.3g} [{np.percentile(v, 25):.3g}, {np.percentile(v, 75):.3g}] (n {len(v)})'
            if len(v)
            else 'n/a'
        )

    def au(x, ma, RS):
        """AUC of x for the group ma (True) against the rest of the rows given, burst bootstrap CI -> text"""
        y = ma.astype(float)
        ok = np.isfinite(x)
        o = L.auc(x[ok], y[ok])
        bs = []
        for i in RS:
            j = i[ok[i]]
            bs.append(L.auc(x[j], y[j]))
        return L.f3(o, *L.pct(bs))

    for c in cols:
        x = T[c]
        say(
            f'| {c} | {q(x, FB)} | {q(x, JW)} | {q(x, P1)} | {au(x[sub], FB[sub], RS_j)} | {au(x[sub2], FB[sub2], RS_p)} |'
        )
    say()
    say(
        'AUC above 0.5: the column is larger on FB tiles. A CI containing 0.5 means the column does not separate the groups.'
    )
    say()
    # ---- rank metric
    say('## Rank metric: v3 ranked against the per-stratum AF-box distribution (reference sample)')
    say()
    y8 = D8['y_a']
    ysel = np.isfinite(T['y'])
    res = {}
    for nm in ('v3a', 'v3b', 'v3c'):
        X8, _ = L.design_v3(D8, nm, le0)
        Xr, _ = L.design_v3(Rf, nm, le0)
        Xt, _ = L.design_v3(T, nm, le0)
        sc = L.fit_score(X8, y8, np.vstack([Xr, Xt]), 5.0)
        sr, st = sc[: len(Xr)], sc[len(Xr) :]
        rk = np.full(T['n'], np.nan)
        for i in range(T['n']):
            s = Rf['stratum'] == T['stratum'][i]
            rk[i] = L.rank_in(sr[s], st[i]) if s.any() else np.nan
        res[nm] = rk
    res['J5'], res['v1'], res['v2'] = rj, r1, r2
    say(
        f'Strata of the tiles missing from the reference sample: {int(np.sum(~np.isin(T["stratum"], Rf["stratum"])))} tiles. Reference rows {Rf["n"]} in {len(set(Rf["stratum"]))} strata.'
    )
    say()
    y = T['y']
    iso = T['iso']
    RS = L.resamples(T['group'][ysel], NB)
    ysub = ysel
    names = ['J5', 'v1', 'v2', 'v3a', 'v3b', 'v3c']
    say(
        'Verdict accuracy (rank >= 0.67 on a sharp tile, <= 0.33 on a soft tile; mid counts wrong), burst bootstrap 95 % CI; J5, v1, v2 are the picker\'s own tile ranks'
    )
    say()
    say('| condition | rows | sharp | soft | ' + ' | '.join(names) + ' |')
    say('|' + '---|' * (4 + len(names)))
    conds = [('pooled', np.ones(T['n'], bool))] + [(n, f(iso)) for n, f in L.BANDS]
    acc = {}
    for nm in names:
        v = verdict(res[nm])
        acc[nm] = np.where(ysel, (v == y).astype(float), np.nan)
    for lbl, mk in conds:
        m = mk & ysel
        Ym = y[ysel & mk]
        row = [f'{lbl}', str(int(m.sum())), str(int((Ym == 1).sum())), str(int((Ym == 0).sum()))]
        for nm in names:
            a = acc[nm][ysel]
            mm = mk[ysel]
            o, lo, hi, _ = boot_mean(a, T['group'][ysel], mm, RS)
            row.append(L.f3(o, lo, hi))
        say('| ' + ' | '.join(row) + ' |')
    say()
    say('Paired accuracy differences (v3x - best of v1, v2; same tiles)')
    say()
    say(
        '| condition | '
        + ' | '.join(f'{x} - max(v1,v2)' for x in ('v3a', 'v3b', 'v3c'))
        + ' | '
        + ' | '.join(f'{x} - J5' for x in ('v3a', 'v3b', 'v3c'))
        + ' |'
    )
    say('|' + '---|' * 7)
    a1, a2 = acc['v1'][ysel], acc['v2'][ysel]
    for lbl, mk in conds:
        mm = mk[ysel]
        row = [lbl]
        for ref in ('best', 'J5'):
            for nm in ('v3a', 'v3b', 'v3c'):
                an = acc[nm][ysel]
                best = a1 if a1[mm].mean() >= a2[mm].mean() else a2
                d = an - best if ref == 'best' else an - acc['J5'][ysel]
                o, lo, hi, _ = boot_mean(d, T['group'][ysel], mm, RS)
                row.append(L.f3(o, lo, hi))
        say('| ' + ' | '.join(row) + ' |')
    say()
    say('"best" is the better of v1 and v2 on the rows of that condition (picked on the same rows).')
    say()
    say(
        'Share of the flat-background border (FB) tiles that each reading ranks sharp (rank >= 0.67) / soft (<= 0.33) / mid:'
    )
    say()
    say('| reading | FB tiles | sharp | soft | mid |')
    say('|---|---|---|---|---|')
    for nm in names:
        v = verdict(res[nm][FB])
        say(f'| {nm} | {int(FB.sum())} | {int((v == 1).sum())} | {int((v == 0).sum())} | {int((v == -1).sum())} |')
    say()
    say('Same on the JW tiles (pick 2 or 3, the user took a RAW reading against J):')
    say()
    say('| reading | JW tiles | sharp | soft | mid |')
    say('|---|---|---|---|---|')
    for nm in names:
        v = verdict(res[nm][JW])
        say(f'| {nm} | {int(JW.sum())} | {int((v == 1).sum())} | {int((v == 0).sum())} | {int((v == -1).sum())} |')
    say()
    np.savez(os.path.join(L.V3, 'step2b_ranks.npz'), FB=FB, JW=JW, rel=T['rel'], **{k: v for k, v in res.items()})
    open(os.path.join(L.V3, 'step2b.md'), 'w').write('\n'.join(OUT) + '\n')


if __name__ == '__main__':
    main()
