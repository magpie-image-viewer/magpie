"""PROTOTYPE, not runtime code. eagle 2026-11-11, maths audit finding 4: the RAW Edge Width (EW) as a credible bound.

Shipped (field/levelv3.py level_of): u = min(u2, max(u_ew, u_floor)); at the floor (ew_s <= 0.40 px) u2 is replaced by the posterior
with the censored floor term. u_ew = (log2 ew_s - a) / b is the EW reading inverted through its own line; the line scatter in u is
sd_ew(Ln) = sigma(sg, Ln) / b (sg [0.623, 0.069], b 0.458: 1.36 log2 px at Ln <= 0). A hard minimum with one reading that noisy is
biased sharp whenever the reading errs low (E[min(A, B)] < min(E A, E B)).

Forms (pre-set by magpie, no sweep):
  'EWSD'  u = min(u2, max(u_ew + sd_ew(Ln), u_floor)): the reading plus one standard deviation of its line, i.e. an upper bound that
          the true u exceeds with probability about 16 % if the line is right. The floor branch the same way (the floor reading is
          u_ew = u_floor before the max; its bound is u_floor + sd_ew, then max with u_floor).
  'EWOFF' u = u2 (bound off), information only.
  With no posterior (u2 None) the EW reading alone sets u. A bound needs something to bound; with nothing else the best single
  estimate is the reading's own median u_ew, so that branch is left as shipped in both forms (stated, not swept).
Units: u, u_ew, u_floor, sd_ew in log2 sensor px (equal-disc diameter)."""


def install(L, form):
    """swap level_of of module L (field.levelv3) for the form; returns the original for restore. form: 'EWSD', 'EWOFF' or 'ship'"""
    orig = L.level_of
    if form == 'ship':
        return orig

    def level_of(f, smear):
        r = orig(f, smear)  # the shipped result: state, u2, ue (already max(ue, u_floor)), u_lim, ln
        g = L.gate(f)[0]
        ln = r['ln']
        u2 = r['u2']
        ue_raw = L.edge_width_u(g, ln)
        if not L.part('ew') or ue_raw is None or u2 is None:
            return r  # no EW reading, or EW alone: unchanged (see header)
        uf = L.u_floor(f.get('airy'))
        sd = L._sigma(L.EW['sg'], ln) / L.EW['b']  # scatter of the EW line in u (log2 px)
        at_floor = g['ew_s'] <= 0.40 + 1e-9
        be = L.BE if L.part('split') else L.BE_ONE
        cut = L.CUT2 if L.part('content') else L.CUT1
        base = L.posterior(g, be, cut, ln, floor=uf) if at_floor else u2
        if form == 'EWOFF':
            u = u2
        elif form == 'EWSD':
            u = min(base, max(ue_raw + sd, uf))
        else:
            raise ValueError(form)
        return _finish(L, r, f, u, smear)

    L.level_of = level_of
    return orig


def _finish(L, r, f, u, smear):
    """S from u exactly as level_of does (limit, state gate, smear cap)"""
    ul = r['u_lim']
    S, capped = None, False
    if u is not None and r['state'] in ('measured', 'blur-evidenced'):
        S = 100.0 * 2.0 ** -max(0.0, u - ul)
        capped = bool(smear)
        if capped:
            S = min(S, L.CAP_S)
        if smear and L.part('smear'):
            S = max(S, L.BANDS[2])
    return dict(r, S=S, u=u, capped=capped)


def _selftest():
    """E[min(u_true + e1, u_true + e2)] with e2 the noisy EW error: the bias the hard min carries, and the +1 sd form's, synthetic"""
    import numpy as np

    rng = np.random.default_rng(0)
    n = 200000
    for s_post in (0.3, 0.6):
        e1 = rng.normal(0, s_post, n)
        e2 = rng.normal(0, 1.36, n)
        print(
            f'posterior sd {s_post}: bias hard min {np.mean(np.minimum(e1, e2)):+.3f}, min with +1 sd {np.mean(np.minimum(e1, e2 + 1.36)):+.3f} log2 px'
        )


if __name__ == '__main__':
    _selftest()
