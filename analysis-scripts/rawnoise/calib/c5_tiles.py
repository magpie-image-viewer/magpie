# THROWAWAY spike code (Fusion calibration, grass-over-sky tiles, 2026-10-10). Not runtime. numpy only.
"""Round-2 tiles (296: FB 77, JW 136, other J-picked) scored by the RAW part of three Fusion fits made on the 854 set, under the
egc-fb protocol (eval_egc.tiles_part: rank in the 2010-tile reference within the ISO band, sharp >= 0.67, soft <= 0.33, else mid
= wrong; FB = J-picked, tile_rank_j >= 0.67, v1 and v2 < 0.3).
Tile readings (the Fusion v1 form, RD.v1: the RAW terms of the model, each (w + w' Ln) z, Ln from the tile's fa_sn; the
whole-frame JPEG inputs fa_p, fa_tile75 do not exist for the reference tiles):
  M8   merged8 as shipped (Ru of the egc-fb run)
  R0   the corrected refit (Frame Noise + Diffraction Correction inputs, lambda 5, ISO >= 1600): reproduces M8
  ART  the round-7 M0r: the same form fitted on the STORED (old table) inputs
  F1   R0 + x_E (RAW Edge Width, EB shrunk) with its own Ln interaction (spike D5 form)
Usage: c5_tiles.py [detail]  ('detail' = reference tiles RAW v2 calls detail only). Needs the egc-fb, edgewidth and v3n outputs."""

import os
import pickle
import sys

import numpy as np

detail = len(sys.argv) > 1 and sys.argv[1] == 'detail'
sys.argv = ['x', '2000']
import common as C  # noqa: E402
import dlib as DL  # noqa: E402
import eval_egc as EG  # noqa: E402
import t4_fusion as T4  # noqa: E402
import v3lib as L  # noqa: E402

LINES = []


def say(s=''):
    print(s, flush=True)
    LINES.append(str(s))


def proxy(f, X, sn, cols):
    """RAW proxy of a fitted Fus f on inputs X (columns as the fit) over the columns cols: sum of (w + w' Ln) z"""
    Z = f.design(X, sn)  # [Z, Z * Ln, Ln]
    k = f.k
    ln = Z[:, -1]
    out = np.zeros(len(sn))
    for j in cols:
        out += (f.w[1 + j] + f.w[1 + k + j] * ln) * Z[:, j]
    out[~np.isfinite(sn) | (sn <= 0)] = np.nan
    return out


def fd(t):
    return f'{t[0]:+.3f} [{t[1]:+.3f}, {t[2]:+.3f}]'


def cc(a):
    return f'{a[0]:.3f} [{a[1]:.3f}, {a[2]:.3f}] ({a[3]})'


def main():
    out = os.environ['FUSCAL_OUT']
    # the 854 set and its RAW Edge Width readings
    S = C.load_set()
    rows = C.read_ew('854')
    E = C.join_ew(S, rows)
    mu0, tau0 = C.eb_prior(rows)
    pk = pickle.load(open(os.path.join(C.OUT, 'eb.pkl'), 'rb'))
    say(f'EB prior: this run mu0 {mu0:.3f} tau0 {tau0:.3f}; eb.pkl {pk["mu0"]:.3f} {pk["tau0"]:.3f}')
    n, iso, sn, y = S['n'], S['iso'], S['sn'], S['y_a']
    fr = iso >= 1600
    none = np.zeros((n, 0))
    xe854 = C.xe(E['y'], E['se'], mu0, tau0)
    Dd = S['D']
    Xs = np.stack([Dd['fa_p'], Dd['fa_tile75'], Dd['lum_r2post'], Dd['lum_z2_log10']], 1)
    f_r0 = T4.fit_fus(S['Xn'], none, sn, iso, y, fr)
    f_art = T4.fit_fus(Xs, none, sn, iso, y, fr)
    f_f1 = T4.fit_fus(np.hstack([S['Xn'], xe854[:, None]]), none, sn, iso, y, fr)
    say(
        f'fit rows {int(fr.sum())} of {n}; F1 weights (bias, z x5, z x Ln x5, Ln): '
        + ' '.join(f'{w:+.3f}' for w in f_f1.w)
    )
    say('R0 weights: ' + ' '.join(f'{w:+.3f}' for w in f_r0.w))

    # tiles and reference under the egc-fb protocol
    EG.LINES.clear()
    res, ctx = EG.tiles_part(detail)
    T, FB, V, band_t, Rf, CT, CR = ctx['T'], ctx['FB'], ctx['V'], ctx['band_t'], ctx['Rf'], ctx['CT'], ctx['CR']
    band_r = np.array([r['isoband'] for r in Rf])
    mu, tau = pk['mu0'], pk['tau0']
    ET = {r['rel']: r for r in C.read_ew('tiles')}
    ER = {(r['rel'], str(r['cell'])): r for r in C.read_ew('ref')}
    gt = lambda rs, k: np.array([r[k] if r is not None else np.nan for r in rs], float)
    xt = C.xe(gt([ET.get(r) for r in T['rel']], 'y'), gt([ET.get(r) for r in T['rel']], 'se'), mu, tau)
    xr = C.xe(
        gt([ER.get((r['rel'], str(r['cell']))) for r in Rf], 'y'),
        gt([ER.get((r['rel'], str(r['cell']))) for r in Rf], 'se'),
        mu,
        tau,
    )
    snt, snr = T['fa_sn'], EG.arr(Rf, 'fa_sn')

    def X4(Cm, nrow, xe=None):
        nan = np.full(nrow, np.nan)
        cols = [nan, nan, Cm['u_r2post'], Cm['u_z2log']]
        return np.stack(cols + ([xe] if xe is not None else []), 1)

    sc = {
        'M8': (EG.reading_arrays(CT, snt)['Ru'], EG.reading_arrays(CR, snr)['Ru']),
        'R0': (proxy(f_r0, X4(CT, len(snt)), snt, [2, 3]), proxy(f_r0, X4(CR, len(snr)), snr, [2, 3])),
        'ART': (proxy(f_art, X4(CT, len(snt)), snt, [2, 3]), proxy(f_art, X4(CR, len(snr)), snr, [2, 3])),
        'F1': (
            proxy(f_f1, X4(CT, len(snt), xt), snt, [2, 3, 4]),
            proxy(f_f1, X4(CR, len(snr), xr), snr, [2, 3, 4]),
        ),
    }
    say(
        f'check: max |M8 - R0| on tiles {np.nanmax(np.abs(sc["M8"][0] - sc["R0"][0])):.2e}, on reference {np.nanmax(np.abs(sc["M8"][1] - sc["R0"][1])):.2e} (the proxies sit on a common scale only if the fits agree)'
    )
    rk = EG.ranks(sc, band_t, band_r)
    for k in sc:
        V[k] = EG.verdict(rk[k])
    pick, grp = T['pick'], T['group']
    RS = L.resamples(grp, EG.NB)
    mj = (pick == 1) & (V['J'] != -1)
    pv = np.where(pick == 2, V['v1s'], np.where(pick == 3, V['v2'], V['J']))
    m23 = ((pick == 2) | (pick == 3)) & (pv != -1)
    folder = np.array(['/'.join(r.split('/')[:2]) for r in T['rel']])
    folder = np.where(
        folder == 'park30sep/park30sep',
        'park30sep',
        np.where(folder == 'cam0929-card1/cam0929-card1', 'cam0929-card1', folder),
    )
    folder = np.where(folder == 'stack0929/stack0929', 'stack0929', folder)
    say(
        f'### {"detail-only" if detail else "common"} reference ({len(Rf)} tiles); tiles {T["n"]}, FB {int(FB.sum())}, J-picked {int(mj.sum())}, RAW-picked {int(m23.sum())}'
    )
    say(
        'verdict counts over all tiles (sharp / soft / mid): '
        + '; '.join(f'{k} ' + ' / '.join(str(int((V[k] == s).sum())) for s in (1, 0, -1)) for k in sc)
    )
    say()
    subs = [('ALL', np.ones(T['n'], bool))]
    subs += [
        ('ISO <1600', band_t == 'lt1600'),
        ('ISO 1600-5000', band_t == '1600-5000'),
        ('ISO >=6400', band_t == 'ge6400'),
    ]
    subs += [(f, folder == f) for f in ('cam0929-card1', 'park1/101EOSR5', 'park1/100EOSR5', 'park30sep', 'stack0929')]
    names = ['M8', 'R0', 'ART', 'F1']
    for nm, sm in subs:
        say(
            f'#### {nm} (tiles {int(sm.sum())}, FB {int((FB & sm).sum())}, J-picked {int((mj & sm).sum())}, RAW-picked {int((m23 & sm).sum())}, bursts {len(np.unique(grp[sm]))})'
        )
        say(
            '| model | FB sharp / soft / mid | FB sharp share [CI] | J-picked acc [CI] (n) | RAW-picked agree [CI] (n) |'
        )
        say('|---|---|---|---|---|')
        for k in names:
            fb = [int((V[k][FB & sm] == s).sum()) for s in (1, 0, -1)]
            a = EG.boot_mean((V[k] == 1).astype(float), FB & sm, RS) if (FB & sm).any() else (np.nan,) * 4
            b = EG.boot_mean((V[k] == V['J']).astype(float), mj & sm, RS) if (mj & sm).any() else (np.nan,) * 4
            c = EG.boot_mean((V[k] == pv).astype(float), m23 & sm, RS) if (m23 & sm).any() else (np.nan,) * 4
            say(f'| {k} | {fb[0]} / {fb[1]} / {fb[2]} | {a[0]:.3f} [{a[1]:.3f}, {a[2]:.3f}] | {cc(b)} | {cc(c)} |')
        for ka, kb in (('F1', 'R0'), ('R0', 'M8'), ('ART', 'M8')):
            fbd = (
                EG.boot_diff((V[ka] == 1).astype(float), (V[kb] == 1).astype(float), FB & sm, RS)
                if (FB & sm).any()
                else None
            )
            jd = (
                EG.boot_diff((V[ka] == V['J']).astype(float), (V[kb] == V['J']).astype(float), mj & sm, RS)
                if (mj & sm).any()
                else None
            )
            pd_ = (
                EG.boot_diff((V[ka] == pv).astype(float), (V[kb] == pv).astype(float), m23 & sm, RS)
                if (m23 & sm).any()
                else None
            )
            f = lambda t: 'n/a' if t is None else fd(t)
            say(f'- {ka} - {kb}: FB sharp share {f(fbd)}; J-picked {f(jd)}; RAW-picked {f(pd_)}')
        say()
    open(os.path.join(out, 'c5_tiles_%s.txt' % ('detail' if detail else 'common')), 'w').write('\n'.join(LINES) + '\n')


if __name__ == '__main__':
    main()
