# THROWAWAY (nn run 2 eval): paired net - linear on eval.py's own crops: P pacc, G AUC (pooled and ISO bands), N within-burst pair accuracy.
import os, sys, math, types, numpy as np

sys.path.insert(0, 'analysis-scripts/nn')
sys.path.insert(0, '.')
import eval as E


def main():
    data = os.environ['MAGPIE_DATA']
    scr = data + '/_scratch'
    N = scr + '/nn-design'
    base = dict(
        raws=os.environ['MAGPIE_RAWS'],
        pair_set=data + '/pair-sets/rate-2026-10.json',
        frames_u=scr + '/r1-weights/frames_u.csv',
        picks=scr + '/pair-check/picks-4.csv',
        jobs=8,
        limit=0,
    )
    A = {
        k: types.SimpleNamespace(onnx=(v if v.startswith('/home') else N + v), **base)
        for k, v in (('net', sys.argv[1]), ('lin', '/linear/linear.npz'))
    }
    B = 2000
    rows, rn = E.read_p(A['net'])
    _, rl = E.read_p(A['lin'])
    burst = np.array([int(r['item']) for r in rows])
    u = np.array([E.num(r['u_log2']) for r in rows])
    D = np.array([E.num(r['D_px']) for r in rows])
    p11 = np.array([E.num(r['p_merged11']) for r in rows])
    nn = np.array([-q.get('mean', math.nan) for q in rn])
    li = np.array([-q.get('mean', math.nan) for q in rl])
    iso = np.array([q.get('iso', math.nan) for q in rn])
    pa = lambda s, ix, lab: E.metrics(s[ix], u[ix], D[ix], lab)['pacc']
    for nm, lo, hi in (('pooled', 0, 1e9),) + tuple(E.BANDS):
        m = np.where((iso >= lo) & (iso < hi))[0]
        bm = burst[m]

        def mk(x, y):
            return lambda ix, lab: pa(x, m[ix], lab) - pa(y, m[ix], lab)

        for on, o in (('linear', li), ('merged11', p11)):
            d = pa(nn, m, bm) - pa(o, m, bm)
            c = E.ci(E.boot(mk(nn, o), bm, B))
            print(
                f'P pair crop net - {on:8s} {nm:13s} frames {len(m)} bursts {len(np.unique(bm))} net {pa(nn, m, bm):.3f} other {pa(o, m, bm):.3f} diff {d:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}]'
            )
    for name in ('G', 'N'):
        t = N + f'/tables/{name}.csv'
        r1, q1 = E.read_table(A['net'], t)
        r2, q2 = E.read_table(A['lin'], t)
        a = np.array([-q.get('mean', math.nan) for q in q1])
        b = np.array([-q.get('mean', math.nan) for q in q2])
        p = np.array([E.num(r.get('p')) for r in r1])
        y = np.array([1 if r['grade'] == 'sharp' else 0 for r in r1])
        ids = {}
        bu = np.array([ids.setdefault(r['burst'], len(ids)) for r in r1])
        io = np.array([q.get('iso', math.nan) for q in q1])
        if name == 'G':
            for nm, lo, hi in (('pooled', 0, 1e9),) + tuple(E.BANDS):
                m = (io >= lo) & (io < hi) & np.isfinite(a) & np.isfinite(b) & np.isfinite(p)
                if m.sum() < 10:
                    continue
                fn = lambda ix, lab, m=m: E.auc(a[ix[m[ix]]], y[ix[m[ix]]]) - E.auc(b[ix[m[ix]]], y[ix[m[ix]]])
                d = E.auc(a[m], y[m]) - E.auc(b[m], y[m])
                c = E.ci(E.boot(fn, bu, B))
                print(
                    f'G AUC net {E.auc(a[m], y[m]):.3f} linear {E.auc(b[m], y[m]):.3f} {nm:13s} n {m.sum()} diff {d:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}]'
                )
        else:

            def pn(s, ix, lab):
                c = n = 0.0
                for g in np.unique(lab):
                    jj = ix[lab == g]
                    for i in range(len(jj)):
                        for j in range(i + 1, len(jj)):
                            if y[jj[i]] == y[jj[j]] or not (
                                np.isfinite(a[jj[i]])
                                and np.isfinite(a[jj[j]])
                                and np.isfinite(b[jj[i]])
                                and np.isfinite(b[jj[j]])
                            ):
                                continue
                            n += 1
                            x = (s[jj[i]] - s[jj[j]]) * (y[jj[i]] - y[jj[j]])
                            c += 1.0 if x > 0 else 0.5 if x == 0 else 0.0
                return c / n if n else math.nan

            ix = np.arange(len(r1))
            d = pn(a, ix, bu) - pn(b, ix, bu)
            c = E.ci(E.boot(lambda ix, lab: pn(a, ix, lab) - pn(b, ix, lab), bu, B))
            print(
                f'N pair acc net {pn(a, ix, bu):.3f} linear {pn(b, ix, bu):.3f} diff {d:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}] frames {len(r1)} bursts {len(np.unique(bu))}'
            )


if __name__ == '__main__':
    main()
