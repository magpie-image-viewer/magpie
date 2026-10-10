# THROWAWAY spike code (Edge Gated Cross on flat-background tiles, 2026-10-10). Not runtime. numpy only.
"""Evaluation of Edge Gated Cross against the user's HUMAN picks (round-2 tiles) and HUMAN grades (854); no agent labels.

Readings (feat_egc.py run with the kGammaFloor = 0 library; floor f is read from gamma offline):
  v1s   the stored picker reading v1_tot (a = ISO proxy of the picker; the reproduction check of the v3n numbers)
  Ru    ungated RAW Detail, Fusion v1 form (RD.v1 of fa_sn, lum_r2post, lum_z2_log10) recomputed here with the frame's a_frame
  Gf    Edge Gated Cross at floor f (0, 0.01, 0.02, 0.05) in the same form: gated value when the mask was used (>= 16 support
        px) and gamma >= f, else the ungated value Ru (the library's fallback)
  Pu, PGf   the same two families as the bare posterior lum_r2post (the v3n n0 form; the 854 univariate form)
Tiles: rank of each reading in the common reference (v3n select_ref.py, 2010 tiles) within the ISO band; verdict sharp >= 0.67,
soft <= 0.33, else mid (mid counts wrong); FB / J-picked / v1-v2-picked as eval_v3n.py. 854: AUC target a (sharp vs rest)
and b, burst bootstrap, paired difference. Usage: eval_egc.py [resamples]. Writes $EGC_OUT/eval_egc.md and .json"""

import csv
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (
    HERE,
    os.path.join(HERE, '..', 'v3n'),
    os.path.join(HERE, '..', 'v3'),
    os.path.join(HERE, '..', 'picker'),
    os.path.join(HERE, '..'),
    os.path.join(HERE, '..', '..', '..'),
):
    sys.path.insert(0, p)
import v3lib as L  # noqa: E402
import readings as RD  # noqa: E402

SC = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.environ.get('EGC_OUT', os.path.join(SC, 'egc-fb'))
V3N = os.path.join(L.RN, 'v3n')
NB = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
FLOORS = (0.0, 0.01, 0.02, 0.05)
LAM = 5.0
LINES = []
FAMILY = {'F': 'Fusion v1 form', 'P': 'posterior only'}


def say(s=''):
    LINES.append(s)
    print(s, flush=True)


def fl(x):
    return L.fnum(x)


def verdict(r):
    r = np.asarray(r, float)
    return np.where(r >= 0.67, 1, np.where(r <= 0.33, 0, -1))


def boot_mean(v, mask, RS):
    obs = float(np.mean(v[mask]))
    bs = [float(np.mean(v[i[mask[i]]])) for i in RS if mask[i].any()]
    lo, hi = L.pct(bs)
    return obs, lo, hi, int(mask.sum())


def boot_diff(v, w, mask, RS):
    obs = float(np.mean(v[mask]) - np.mean(w[mask]))
    bs = [float(np.mean(v[i[mask[i]]]) - np.mean(w[i[mask[i]]])) for i in RS if mask[i].any()]
    lo, hi = L.pct(bs)
    return obs, lo, hi


def gated_pick(g, u, gamma, gated, f):
    """gated value at floor f: g where the mask was used and gamma >= f (f = 0: any used mask), else u, the library's fallback
    (the ungated sums over the zone)"""
    use = (gated == 1) & np.isfinite(gamma) & (gamma >= f) & np.isfinite(g)
    return np.where(use, g, u)


def fusion(fa_sn, r2, z2):
    """Fusion v1 form of the rows (RD.v1: merged4 RAW proxy); nan when a feature is missing"""
    out = np.full(len(r2), np.nan)
    for i in range(len(r2)):
        if np.isfinite(fa_sn[i]) and np.isfinite(r2[i]) and np.isfinite(z2[i]):
            out[i] = RD.v1(dict(fa_sn=fa_sn[i], lum_r2post=r2[i], lum_z2_log10=z2[i]))[0]
    return out


def reading_arrays(E, fa_sn):
    """E: dict of arrays (u_r2post, u_z2log, g_r2post, g_z2log, g_gated, g_gamma) -> name -> array of the readings"""
    out = {}
    u_r2, u_z2 = E['u_r2post'], E['u_z2log']
    out['Ru'] = fusion(fa_sn, u_r2, u_z2)
    out['Pu'] = u_r2
    for f in FLOORS:
        gr = gated_pick(E['g_r2post'], E['z_r2post'], E['g_gamma'], E['g_gated'], f)
        gz = gated_pick(E['g_z2log'], E['z_z2log'], E['g_gamma'], E['g_gated'], f)
        out[f'G{f:g}'] = fusion(fa_sn, gr, gz)
        out[f'PG{f:g}'] = gr
    return out


def load_egc(mode, tag=''):
    return list(csv.DictReader(open(os.path.join(OUT, f'egc_{mode}{tag}.csv'))))


def arr(rows, k):
    return np.array([fl(r.get(k)) for r in rows])


def cols(rows):
    return {
        k: arr(rows, k)
        for k in (
            'u_r2post',
            'u_z2log',
            'z_r2post',
            'z_z2log',
            'g_r2post',
            'g_z2log',
            'g_gated',
            'g_gamma',
            'g_mask_px',
            'mask_frac',
            'zone_px',
        )
    }


def band_of(iso):
    return np.where(iso < 1600, 'lt1600', np.where(iso <= 5000, '1600-5000', 'ge6400'))


def ranks(sc, band_t, band_r):
    out = {}
    for k, (x, ref) in sc.items():
        r = np.full(len(x), np.nan)
        for b in set(band_t):
            m = band_t == b
            sample = ref[band_r == b]
            r[m] = [L.rank_in(sample, v) for v in x[m]]
        out[k] = r
    return out


def tiles_part(detail_only=False):
    T = L.loadtiles()
    Et = {r['rel']: r for r in load_egc('tiles')}
    have = np.array([r in Et for r in T['rel']])
    rowsT = [Et.get(r, {}) for r in T['rel']]
    CT = cols(rowsT)
    Rf = list(csv.DictReader(open(os.path.join(V3N, 'ref_v3n.csv'))))
    Eg = {(r['rel'], str(r['cell'])): r for r in load_egc('ref')}
    keep = [
        i
        for i, r in enumerate(Rf)
        if (r['rel'], str(r['cell'])) in Eg and (not detail_only or r['v2_state'] == 'detail')
    ]
    Rf = [Rf[i] for i in keep]
    CR = cols([Eg[(r['rel'], str(r['cell']))] for r in Rf])
    band_t = np.array([r['isoband'] for r in T['rows']])
    band_r = np.array([r['isoband'] for r in Rf])
    RT = reading_arrays(CT, T['fa_sn'])
    RR = reading_arrays(CR, arr(Rf, 'fa_sn'))
    sc = {
        'J': (T['j5_tot'], arr(Rf, 'j5_tot')),
        'v1s': (T['v1_tot'], arr(Rf, 'v1_tot')),
        'v2': (T['r2post_v2'], arr(Rf, 'r2post_v2')),
    }
    F2 = {r['rel']: r for r in csv.DictReader(open(os.path.join(V3N, 'tiles_v3n.csv')))}
    RfF = {(r['rel'], str(r['cell'])): r for r in csv.DictReader(open(os.path.join(V3N, 'ref_v3n.csv')))}
    for v in ('n0', 'n4'):  # stored v3n spike values (reproduction check and comparison)
        sc[v] = (
            np.array([fl(F2[r][v + '_post']) if r in F2 else np.nan for r in T['rel']]),
            np.array([fl(RfF[(r['rel'], str(r['cell']))][v + '_post']) for r in Rf]),
        )
    for k in RT:
        sc[k] = (RT[k], RR[k])
    rk = ranks(sc, band_t, band_r)
    V = {k: verdict(v) for k, v in rk.items()}
    pick, grp = T['pick'], T['group']
    RS = L.resamples(grp, NB)
    FB = (pick == 1) & (T['tile_rank_j'] >= 0.67) & (T['tile_rank_v1'] < 0.3) & (T['tile_rank_v2'] < 0.3)
    say(
        (
            '## SENSITIVITY (not the protocol): reference restricted to the reference tiles RAW v2 calls detail. '
            if detail_only
            else '## '
        )
        + f'Round-2 tiles: {T["n"]} picks (J {int((pick == 1).sum())}, v1 {int((pick == 2).sum())}, v2 {int((pick == 3).sum())}), {len(np.unique(grp))} bursts, {int(have.sum())} with a reading; '
        f'common reference {len(Rf)} tiles from {len(set(r["rel"] for r in Rf))} frames, ranked within ISO band'
    )
    say(
        'Reference tiles per band: '
        + ', '.join(f'{b} {int((band_r == b).sum())}' for b in sorted(set(band_r)))
        + '; FB tiles with a reading: %d of %d' % (int((FB & have).sum()), int(FB.sum()))
    )
    say()
    mj = (pick == 1) & (V['J'] != -1)
    pv = np.where(pick == 2, V['v1s'], np.where(pick == 3, V['v2'], V['J']))
    m23 = ((pick == 2) | (pick == 3)) & (pv != -1)
    res = {}
    for fam in ('F', 'P'):
        names = ['J', 'v1s', 'v2', 'n0', 'n4'] if fam == 'F' else []
        names += (['Ru'] + [f'G{f:g}' for f in FLOORS]) if fam == 'F' else (['Pu'] + [f'PG{f:g}' for f in FLOORS])
        say(f'### {FAMILY[fam]}')
        say()
        say(
            f'| reading | J-picked: verdict = J [CI] (n) | v1/v2-picked: verdict = picked [CI] (n) | FB sharp / soft / mid of {int(FB.sum())} | FB sharp share [CI] |'
        )
        say('|---|---|---|---|---|')
        for k in names:
            aj = boot_mean((V[k] == V['J']).astype(float), mj, RS)
            a23 = boot_mean((V[k] == pv).astype(float), m23, RS)
            fb = [int((V[k][FB] == s).sum()) for s in (1, 0, -1)]
            fbs = boot_mean((V[k] == 1).astype(float), FB, RS)
            c = lambda a: f'{a[0]:.3f} [{a[1]:.3f}, {a[2]:.3f}] ({a[3]})'
            say(
                f'| {k} | {c(aj)} | {c(a23)} | {fb[0]} / {fb[1]} / {fb[2]} | {fbs[0]:.3f} [{fbs[1]:.3f}, {fbs[2]:.3f}] |'
            )
            res[k] = dict(j_acc=aj, picked_acc=a23, fb=fb, fb_share=fbs)
        say()
        base = 'Ru' if fam == 'F' else 'Pu'
        for k in names:
            if k in ('J', 'v1s', 'v2', 'n0', 'n4', base):
                continue
            dj = boot_diff((V[k] == V['J']).astype(float), (V[base] == V['J']).astype(float), mj, RS)
            dp = boot_diff((V[k] == pv).astype(float), (V[base] == pv).astype(float), m23, RS)
            df = boot_diff((V[k] == 1).astype(float), (V[base] == 1).astype(float), FB, RS)
            say(
                f'- {k} - {base} (same tiles): J-picked {dj[0]:+.3f} [{dj[1]:+.3f}, {dj[2]:+.3f}]; v1/v2-picked {dp[0]:+.3f} [{dp[1]:+.3f}, {dp[2]:+.3f}]; FB sharp share {df[0]:+.3f} [{df[1]:+.3f}, {df[2]:+.3f}]'
            )
        say()
    say(
        'Verdict counts over all tiles (sharp / soft / mid): '
        + '; '.join(f'{k} ' + ' / '.join(str(int((V[k] == s).sum())) for s in (1, 0, -1)) for k in V)
    )
    say()
    return res, dict(T=T, CT=CT, FB=FB, V=V, rk=rk, RT=RT, Rf=Rf, CR=CR, band_t=band_t)


def mask_stats(ctx):
    """mask fill and fallback counts on FB by ISO band, and FB vs JW (the 136 tiles where the user took a RAW reading)"""
    T, CT, FB, band = ctx['T'], ctx['CT'], ctx['FB'], ctx['band_t']
    JW = (T['pick'] == 2) | (T['pick'] == 3)
    zp = CT['zone_px']
    fill_py = CT['mask_frac'] > 0.8
    fill_lib = (CT['g_gated'] == 1) & (CT['g_mask_px'] / zp > 0.8)
    say(
        '## Mask fill and fallback on FB tiles, by ISO band (floor 0 = library fallback only when the mask has < 16 support px)'
    )
    say()
    say(
        '| ISO band | FB n | mask fills zone (> 0.8, python mask) | (lib mask px) | no mask used (floor 0) | falls back at 0.01 | at 0.02 | at 0.05 | median gamma | median mask share |'
    )
    say('|---|---|---|---|---|---|---|---|---|---|')
    for b in ('lt1600', '1600-5000', 'ge6400', 'all'):
        m = FB & ((band == b) if b != 'all' else True)
        if not m.any():
            say(f'| {b} | 0 | | | | | | | | |')
            continue
        used = CT['g_gated'][m] == 1
        gm = CT['g_gamma'][m]
        fb_at = lambda f: int((~(used & np.isfinite(gm) & (gm >= f))).sum())
        say(
            f'| {b} | {int(m.sum())} | {int(fill_py[m].sum())} | {int(fill_lib[m].sum())} | {int((~used).sum())} | {fb_at(0.01)} | {fb_at(0.02)} | {fb_at(0.05)} | {np.nanmedian(np.where(used, gm, np.nan)):.3f} | {np.nanmedian(CT["mask_frac"][m]):.3f} |'
        )
    say()
    say(
        'FB versus JW (136 RAW-picked tiles) and the other J-picked tiles, floor-0 gamma and mask share of the zone (median, q25-q75):'
    )
    say()
    other = (T['pick'] == 1) & ~FB
    for nm, m in (('FB', FB), ('JW', JW), ('other J-picked', other)):
        g, mf = CT['g_gamma'][m & (CT['g_gated'] == 1)], CT['mask_frac'][m]
        q = lambda v: '%.3f (%.3f-%.3f)' % (np.nanmedian(v), np.nanpercentile(v, 25), np.nanpercentile(v, 75))
        say(
            f'- {nm} (n {int(m.sum())}): gamma {q(g)}, mask share {q(mf)}, mask > 0.8 of zone {int((mf > 0.8).sum())}, no mask used {int((CT["g_gated"][m] != 1).sum())}'
        )
    say()


def dump_tiles(ctx):
    """per-tile ranks and gate numbers -> $EGC_OUT/tiles_ranks.csv (FB flag included) and the FB median ranks"""
    T, CT, FB, rk = ctx['T'], ctx['CT'], ctx['FB'], ctx['rk']
    ks = ['J', 'v1s', 'v2', 'n4', 'Ru', 'G0', 'G0.01', 'G0.02', 'G0.05']
    with open(os.path.join(OUT, 'tiles_ranks.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(
            ['rel', 'file', 'pick', 'fb', 'iso', 'box'] + ['rank_' + k for k in ks] + ['gamma', 'mask_frac', 'gated0']
        )
        for i in range(T['n']):
            w.writerow(
                [T['rel'][i], T['file'][i], int(T['pick'][i]), int(FB[i]), T['iso'][i], T['rows'][i]['box']]
                + ['%.4f' % rk[k][i] for k in ks]
                + ['%.4f' % CT['g_gamma'][i], '%.4f' % CT['mask_frac'][i], int(CT['g_gated'][i])]
            )
    say(
        'FB median rank in the common reference (q25-q75): '
        + '; '.join(
            '%s %.2f (%.2f-%.2f)'
            % (k, np.nanmedian(rk[k][FB]), np.nanpercentile(rk[k][FB], 25), np.nanpercentile(rk[k][FB], 75))
            for k in ks
        )
    )
    say()


def part854():
    D = L.load854()
    E = {r['path']: r for r in load_egc('854')}
    have = np.array([p in E for p in D['path']])
    for k in list(D):
        if isinstance(D[k], np.ndarray) and len(D[k]) == len(have):
            D[k] = D[k][have]
    D['n'] = int(have.sum())
    C = cols([E[p] for p in D['path']])
    R = reading_arrays(C, D['fa_sn'])
    say(f'## 854 graded frames: {D["n"]} of the kept rows have a gated reading (rows as v3n load854)')
    say()
    from field import merged

    s0, lo, hi = merged.MAIN['s0'], merged.MAIN['lo'], merged.MAIN['hi']
    Ln = np.clip(np.log2(np.maximum(D['fa_sn'], 1e-6) / s0), lo, hi)
    Ln = np.where(np.isfinite(Ln), Ln, 0.0)
    Xj = np.stack([D[k] for k in L.JPEG], 1)
    allm = np.ones(D['n'], bool)
    masks = [('pooled', allm)] + [(n, f(D['iso'])) for n, f in L.BANDS]
    S = {'v1': D['lum_r2post'], 'Pu': R['Pu']}
    X2 = {'v1': D['lum_z2_log10'], 'Pu': C['u_z2log']}
    for f in FLOORS:
        S[f'PG{f:g}'] = R[f'PG{f:g}']
        X2[f'PG{f:g}'] = gated_pick(C['g_z2log'], C['z_z2log'], C['g_gamma'], C['g_gated'], f)
    out = {}
    for tg in ('y_a', 'y_b'):
        y = D[tg]
        RS = L.resamples(D['group'], NB)
        nms = list(S)
        pairs = [(n, 'v1') for n in nms if n != 'v1'] + [(n, 'Pu') for n in nms if n.startswith('PG')]
        say(
            f'### target {tg[-1]}, posterior alone: AUC [95 % CI, burst bootstrap {NB}], paired difference vs v1 (stored) and vs Pu (recomputed ungated, the same a_frame as the gated)'
        )
        say()
        say('| score | ' + ' | '.join(f'{m} AUC | - v1 | - Pu' for m, _ in masks) + ' |')
        say('|' + '---|' * (1 + 3 * len(masks)))
        st = [L.cond_stats(S, y, mk, RS, nms, pairs) for _, mk in masks]
        for n in nms:
            cells = []
            for obs, cis, df in st:
                cells.append(L.f3(obs[n], *cis[n]))
                cells.append('(v1)' if n == 'v1' else L.f3(*df[(n, 'v1')]))
                cells.append(L.f3(*df[(n, 'Pu')]) if (n, 'Pu') in df else '')
            say(f'| {n} | ' + ' | '.join(cells) + ' |')
        say()
        say(
            'Rows: '
            + ', '.join(
                f'{m} {int(mk.sum())} (pos {int((y[mk] == 1).sum())}, neg {int((y[mk] == 0).sum())})' for m, mk in masks
            )
        )
        say()
        out[tg] = {
            n: dict(auc=st[0][0][n], diff_v1=st[0][2].get((n, 'v1')), diff_Pu=st[0][2].get((n, 'Pu'))) for n in nms
        }
    # Fusion Score form (LOBO ridge), target a
    y = D['y_a']
    RS = L.resamples(D['group'], NB)
    F4 = {}
    from eval_v3n import lobo_m4  # noqa: E402

    for nm in ['v1'] + [n for n in S if n != 'v1']:
        F4[nm] = lobo_m4(np.hstack([Xj, np.stack([S[nm], X2[nm]], 1)]), Ln, y, D['group'], allm)
    nms = list(F4)
    pairs = [(n, 'v1') for n in nms if n != 'v1'] + [(n, 'Pu') for n in nms if n.startswith('PG')]
    say(
        f'### target a, Fusion Score form (5 JPEG inputs + posterior + z2 log10, Ln interactions, LOBO ridge by burst, lambda {LAM:g}): AUC and paired differences'
    )
    say()
    say('| score | ' + ' | '.join(f'{m} AUC | - v1 | - Pu' for m, _ in masks) + ' |')
    say('|' + '---|' * (1 + 3 * len(masks)))
    st = [L.cond_stats(F4, y, mk, RS, nms, pairs) for _, mk in masks]
    for n in nms:
        cells = []
        for obs, cis, df in st:
            cells.append(L.f3(obs[n], *cis[n]))
            cells.append('(v1)' if n == 'v1' else L.f3(*df[(n, 'v1')]))
            cells.append(L.f3(*df[(n, 'Pu')]) if (n, 'Pu') in df else '')
        say(f'| {n} | ' + ' | '.join(cells) + ' |')
    say()
    out['fusion_a'] = {n: dict(auc=st[0][0][n], diff_v1=st[0][2].get((n, 'v1'))) for n in nms}
    # gating share on the 854
    used = C['g_gated'] == 1
    say(
        'Gate on the 854 AF boxes (floor 0 library): mask used on %d of %d; gamma >= 0.01 / 0.02 / 0.05 on %d / %d / %d; mask > 0.8 of the zone on %d; python-mask share median %.3f'
        % (
            int(used.sum()),
            D['n'],
            *[int((used & (C['g_gamma'] >= f)).sum()) for f in (0.01, 0.02, 0.05)],
            int((C['mask_frac'] > 0.8).sum()),
            np.nanmedian(C['mask_frac']),
        )
    )
    for m_, mk in masks[1:]:
        say(
            '  %s: n %d, mask used %d, gamma >= 0.02 %d, mask > 0.8 of zone %d'
            % (
                m_,
                int(mk.sum()),
                int((used & mk).sum()),
                int((used & mk & (C['g_gamma'] >= 0.02)).sum()),
                int(((C['mask_frac'] > 0.8) & mk).sum()),
            )
        )
    say()
    return out


def derive_check():
    """the floor-0.02 library run on the tiles against the value derived from the floor-0 run"""
    p = os.path.join(OUT, 'egc_tiles_f002.csv')
    if not os.path.isfile(p):
        say('(floor-0.02 library run not available)')
        return
    A = {r['rel']: r for r in load_egc('tiles')}
    B = {r['rel']: r for r in load_egc('tiles', '_f002')}
    ks = [k for k in A if k in B]
    a, b = [A[k] for k in ks], [B[k] for k in ks]
    ca, cb = cols(a), cols(b)
    der = gated_pick(ca['g_r2post'], ca['z_r2post'], ca['g_gamma'], ca['g_gated'], 0.02)
    act = cb['g_r2post']
    d = np.abs(der - act)
    say(
        f'## Check: floor-0.02 library vs the value derived from the floor-0 run (296 tiles): {len(ks)} tiles, max |diff| posterior {np.nanmax(d):.2e}, tiles differing by > 1e-6: {int((d > 1e-6).sum())}; library gated {int((cb["g_gated"] == 1).sum())} vs derived {int(((ca["g_gated"] == 1) & (ca["g_gamma"] >= 0.02)).sum())}'
    )
    say()


def main():
    say(f'# EGC-FB evaluation ({NB} burst resamples, seed {L.SEED}); human picks and grades only')
    say()
    derive_check()
    rt, ctx = tiles_part()
    mask_stats(ctx)
    dump_tiles(ctx)
    r854 = part854()
    rt2, _ = tiles_part(True)
    open(os.path.join(OUT, 'eval_egc.md'), 'w').write('\n'.join(LINES) + '\n')
    json.dump(
        dict(tiles=rt, tiles_detail=rt2, r854=r854),
        open(os.path.join(OUT, 'eval_egc.json'), 'w'),
        default=float,
        indent=1,
    )


if __name__ == '__main__':
    main()
