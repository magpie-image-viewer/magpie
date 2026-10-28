# PROTOTYPE, not runtime code. eagle 2026-10-28, review of merged38 RD Tobit: threshold vs floor censoring, all vs raw_cut reads.
# AGENT labels (texture ladders). Reads the bulk-data ladder files read only. Run with the repo .venv python.
import json, math, os, numpy as np

D = os.environ.get('MAGPIE_DATA', '../magpie-data')  # the bulk data folder
fr = [json.loads(l) for l in open(f'{D}/merged37/rd/ladder_feats.jsonl')]
peaks = json.load(open(f'{D}/texture-ladders/peaks.json'))
F, N, PITCH = 200.0, 2.8, 36.0 / 8192
RD_Z, RD_CZC, S0 = math.log10(3 * 1.94), 1.25, 2.10038161277771
lad = {}
for l in open(f'{D}/texture-ladders/ladders.jsonl'):
    r = json.loads(l)
    lad[f"{r['group']}|{r['run']}|{r['kind']}|{r['k']}|{r['i']}"] = r
R = []
for x in fr:
    if x.get('error'):
        continue
    g, run, kind, k, i = x['id'].split('|')
    pk = peaks.get(f'{g}|{run}|{kind}|{k}')
    if not pk or not pk.get('valid'):
        continue
    L = lad[x['id']]
    t75, cz, z2 = x.get('fa_tile75'), x.get('c_zc'), x.get('lum_z2_log10')
    if not ((t75 is None or t75 != t75) and (cz is None or cz < RD_CZC)) or z2 is None or z2 != z2:
        continue
    c = F * F / N * abs(L['fd'] - pk['fd_hat']) / (L['fd'] * (pk['fd_hat'] - F))
    a = x.get('airy') or 0.6
    R.append(
        (g, run, math.log2(math.hypot(0.9, 0.6 * a, c / PITCH)), math.log2(x['sn_ref'] / S0), z2, x.get('raw_cut'))
    )
XT = -RD_Z


def logPhi(z):
    z = np.asarray(z, float)
    return np.log(np.maximum(0.5 * (1 + np.vectorize(math.erf)(z / math.sqrt(2))), 1e-300))


def nll(p, Dm, x, d):
    mu = Dm @ p[:-1]
    s = math.exp(p[-1])
    return -np.where(d, -0.5 * ((x - mu) / s) ** 2 - math.log(s * math.sqrt(2 * math.pi)), logPhi((mu - XT) / s))


def fit(Dm, x, d):
    p = np.r_[np.zeros(Dm.shape[1]), math.log(0.5)]
    p[0] = x.mean()
    f = lambda q: nll(q, Dm, x, d).sum()
    n = len(p)
    S = [p] + [p + np.eye(n)[i] * 0.3 for i in range(n)]
    V = [f(s) for s in S]
    for _ in range(4000):
        o = np.argsort(V)
        S = [S[i] for i in o]
        V = [V[i] for i in o]
        if V[-1] - V[0] < 1e-10:
            break
        c = np.mean(S[:-1], 0)
        r = c + (c - S[-1])
        fr_ = f(r)
        if fr_ < V[0]:
            e = c + 2 * (c - S[-1])
            fe = f(e)
            S[-1], V[-1] = (e, fe) if fe < fr_ else (r, fr_)
        elif fr_ < V[-2]:
            S[-1], V[-1] = r, fr_
        else:
            k = c + 0.5 * (S[-1] - c)
            fk = f(k)
            if fk < V[-1]:
                S[-1], V[-1] = k, fk
            else:
                S = [S[0]] + [S[0] + 0.5 * (s - S[0]) for s in S[1:]]
                V = [f(s) for s in S]
    return S[int(np.argmin(V))]


U = np.array([r[2] for r in R])
LN = np.maximum(0, np.array([r[3] for r in R]))
X = -np.array([r[4] for r in R])
g = np.array([r[0] for r in R])
print(
    'x distribution: floored',
    np.sum(X >= 0.5228 - 1e-6),
    'of',
    len(X),
    ' quantiles',
    np.round(np.percentile(X, [5, 25, 50, 75, 95]), 3),
)


def nllc(p, Dm, x, cens, off):
    mu = Dm @ p[:-1] + off
    s = math.exp(p[-1])
    return -np.where(~cens, -0.5 * ((x - mu) / s) ** 2 - math.log(s * math.sqrt(2 * math.pi)), logPhi((mu - XC) / s))


def fitc(Dm, x, cens, off):
    global nll
    p = np.r_[np.zeros(Dm.shape[1]), math.log(0.5)]
    p[0] = x.mean()
    f = lambda q: nllc(q, Dm, x, cens, off).sum()
    n = len(p)
    S = [p] + [p + np.eye(n)[i] * 0.3 for i in range(n)]
    V = [f(s) for s in S]
    for _ in range(6000):
        o = np.argsort(V)
        S = [S[i] for i in o]
        V = [V[i] for i in o]
        if V[-1] - V[0] < 1e-10:
            break
        c = np.mean(S[:-1], 0)
        r = c + (c - S[-1])
        fr_ = f(r)
        if fr_ < V[0]:
            e = c + 2 * (c - S[-1])
            fe = f(e)
            S[-1], V[-1] = (e, fe) if fe < fr_ else (r, fr_)
        elif fr_ < V[-2]:
            S[-1], V[-1] = r, fr_
        else:
            k = c + 0.5 * (S[-1] - c)
            fk = f(k)
            if fk < V[-1]:
                S[-1], V[-1] = k, fk
            else:
                S = [S[0]] + [S[0] + 0.5 * (s - S[0]) for s in S[1:]]
                V = [f(s) for s in S]
    return S[int(np.argmin(V))]


one = np.ones(len(U))
rng = np.random.default_rng(0)
tg = sorted(set(g))


def study(name, XC_, Dm, off, bcol=1):
    global XC
    XC = XC_
    cens = X >= XC - 1e-9
    p = fitc(Dm, X, cens, off)
    lo = []
    for t in tg:
        tr, te = g != t, g == t
        lo.extend(nllc(fitc(Dm[tr], X[tr], cens[tr], off[tr]), Dm[te], X[te], cens[te], off[te]))
    bs = []
    for _ in range(200):
        pick = rng.choice(tg, len(tg))
        idx = np.concatenate([np.where(g == t)[0] for t in pick])
        bs.append(fitc(Dm[idx], X[idx], cens[idx], off[idx])[bcol])
    print(
        f'{name:40s} p {np.round(p[:-1], 3).tolist()} sg {math.exp(p[-1]):.3f} LOTO nll {np.mean(lo):.4f} b CI {np.round(np.percentile(bs, [2.5, 97.5]), 3).tolist()}'
    )


z = np.zeros(len(U))
study('all: thr censor, u+Ln (shipped)', XT, np.c_[one, U, LN], z)
study('all: floor censor, u+Ln', 0.5229, np.c_[one, U, LN], z)
keep = np.array([r[5] is not None for r in R])
U, LN, X, g = U[keep], LN[keep], X[keep], g[keep]
one = np.ones(len(U))
tg = sorted(set(g))
z = np.zeros(len(U))
for name, xc, Dm in (
    ('rc: thr, u+Ln', XT, np.c_[one, U, LN]),
    ('rc: thr, Ln', XT, np.c_[one, LN]),
    ('rc: floor, u+Ln', 0.5229, np.c_[one, U, LN]),
    ('rc: floor, Ln', 0.5229, np.c_[one, LN]),
):
    study(name, xc, Dm, z)
