"""Which strip estimator is closer to the lens? af_bird argmax (af) vs flat-fielded argmax (ff) vs centroid (cen, cen0 = no flat field).
Criteria: perched noise (bird static), EXIF focus-distance agreement (lag-adjusted, refit per estimator),
preference for fixed strip bins (entropy of reading positions), fast zig-zag counts in flight.
python3 compare_est.py > compare_est.txt"""

from lib import *

S = pd.read_pickle(f'{W}/stills.pkl').merge(pd.read_pickle(f'{W}/refocus.pkl'), on=['batch', 'file'], how='left')
S = S.sort_values(['tk', 'ts', 'file']).reset_index(drop=True)
LAG = dict(batch7=-1, batch10=-2, batch11=-2, batch12=-2, batch13=-2, batch14=-2, batch15=0)
EST = ['af', 'ff', 'cen', 'cen0']


def rsd(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    return 1.4826 * np.median(np.abs(x - np.median(x))) if len(x) else np.nan


def zz_runs(d, T=10):
    best = cur = 0
    for i in range(len(d)):
        if not np.isfinite(d[i]) or abs(d[i]) < T:
            cur = 0
            continue
        cur = cur + 1 if (cur > 0 and np.sign(d[i]) != np.sign(d[i - 1])) else 1
        best = max(best, cur)
    return best


rows = []
for b, g in S.groupby('batch', sort=False):
    for e in EST:
        z = np.where(g['st_' + e] == 'ok', g['z_' + e], np.nan)
        g = g.assign(z=z)
        # perched: within-takeoff SD and 2nd-difference noise
        P = g[g.phase == 'perch']
        sd = P.groupby('tk').z.std().median()
        r2 = []
        for tk, h in P.groupby('tk'):
            zz = h.z.values
            if len(zz) >= 3:
                r2 += list(zz[1:-1] - (zz[:-2] + zz[2:]) / 2)
        # EXIF: fit fd ~ z, then lagged mean abs residual
        okm = np.isfinite(g.z) & g.fd_mid.notna()
        c = np.polyfit(g.z[okm], g.fd_mid[okm], 1)
        L = LAG[b]
        res = []
        for tk, h in g.groupby('tk'):
            fm = h.fd_mid.values
            fp = np.polyval(c, h.z.values)
            n = len(h)
            idx = np.arange(max(0, -L), min(n, n - L))
            res += list(fm[idx] - fp[idx + L])
        res = np.array(res)
        # zig-zag in flight (box on bird)
        F = g[(g.phase == 'fly')]
        zzc = []
        for tk, h in F.groupby('tk'):
            zz = np.where(h.on, h.z, np.nan)
            zzc.append(zz_runs(np.diff(zz)))
        zzc = np.array(zzc)
        # preference for fixed positions: entropy of the reading's bin (64 bins) vs uniform over used range
        uu = g['u_' + e][np.isfinite(g.z)]
        h_ = np.histogram(uu, bins=np.linspace(0.04, 0.96, 129))[0]
        p = h_[h_ > 0] / h_.sum()
        # local unevenness: ratio of count SD between neighbouring fine bins to Poisson expectation
        sm = np.convolve(h_, np.ones(9) / 9, mode='same')
        keep = sm > 20
        chi = np.mean((h_[keep] - sm[keep]) ** 2 / sm[keep])
        rows.append(
            dict(
                batch=b,
                est=e,
                n_ok=int(np.isfinite(g.z).sum()),
                perch_sd_med=sd,
                perch_sig=rsd(r2) / np.sqrt(1.5),
                exif_mad=np.nanmean(np.abs(res)),
                exif_rsd=rsd(res),
                exif_slope=c[0],
                zz3_tk=int((zzc >= 3).sum()),
                zz4_tk=int((zzc >= 4).sum()),
                n_tk=len(zzc),
                uneven=chi,
            )
        )
R = pd.DataFrame(rows)
pd.set_option('display.width', 200)
print('perch_sd_med: median within-takeoff SD of perched z (mm); perch_sig: strip noise from 2nd differences (mm)')
print(
    'exif_mad / exif_rsd: EXIF focus distance minus prediction from the strip, lag-adjusted (mm); lower = closer to the lens'
)
print('zz3_tk / zz4_tk: takeoffs with >=3 / >=4 consecutive alternating flight steps >=10 mm (box on bird)')
print(
    'uneven: local unevenness of reading positions (1 = Poisson-smooth; >>1 = readings pile up on fixed strip positions)'
)
print(R.round(2).to_string(index=False))
