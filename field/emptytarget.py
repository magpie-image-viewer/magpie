"""Empty Target (proposed): is there anything to measure inside the target at all?

A frame whose target (the camera's AF box, the user's box, the bounding rectangle of a mask or a Subject Fusion zone) lies on
featureless content (sky, a smooth wall, a blank label) has no blur evidence: every edge reading is missing and the Fusion Score
is the stage-B prior. This module reads the structure the two green planes of the target share and decides whether any is
there; the rule is eagle's (notes/eagle/2026-10-18-no-detail-rule.md, prototype notes/eagle/proto/2026-10-18-no-detail-rule.py).

Reading (measure, in the analysis pass, from the window rawgate.features already decodes): the green planes G1 and G2 of the
black-subtracted window each lose a least-squares plane, get a Tukey window (alpha 0.25) and an FFT; G2 is phase-shifted onto the
G1 grid and the real part of the cross spectrum F1 conj(F2) summed over a band, divided by N sum w^2, is the variance of the
structure both planes share in that band (DN^2, no noise bias). Three bands in cycles per sensor px: coarse [max(0.008, 1 / short
side), 0.03), mid [0.03, 0.08), fine [0.08, 0.25]. The fx = 0 and fy = 0 lines are left out (row and column pattern noise is shared).
What is stored per frame (pack): the three band sums S, their bin counts, the plane pixel count N, the window factor kappa, the
mean level m and the two level moments m4 and s4 (below). Nothing depends on the noise line, so the reading survives a change of the
Frame Noise chain.

Decision (decide, in rawgate.score_frames, with the resolved Frame Noise line var = a l + b of the frame): under noise alone the
band sum has SD kappa sigma^2 sqrt(N_B) / N, with sigma^2 = sqrt(a^2 s4 + 2 a b m4 + b^2) (noise_var; DN^2). The noise variance
follows the local level l (LEVEL_BOX box mean of (G1 + G2) / 2 above black, not below 0), so the band sum's variance carries
sum w^4 (a l + b)^2 and not (a m + b)^2 sum w^4: m4 = sum w^4 l / sum w^4 and s4 = sum w^4 l^2 / sum w^4 are those two moments. With the
level taken at its mean (the formula until GATE_V g26) the SD was too small on a target that holds dark and bright parts: 1.07 times
at the median and up to 2.07 times on the 869 pair crops (notes/2026-11-11-maths-audit.md). Per band the modulation (RMS shared structure over the level) is bounded below by
L_B = sqrt(max(S - 3 SD, 0)) / m and above by U_B = sqrt(max(S + 3 SD, 0)) / m. L and U are the maxima over the bands. The target
has detail when L >= C_MIN (1.0 %); it is empty when U < C_MIN; otherwise it is undetermined (too noisy to tell: a small target at
a high ISO). An empty or undetermined frame is unrated, each with its own reason text, and leaves the burst statistics.

A target under MIN_PLANE green-plane px on a side is not tested (the rule abstains and the frame is rated as before). A mask ROI
(the Subject target) also needs MIN_PLANE^2 covered green-plane px; its window is the Tukey window times the ROI mask blurred by
a MASK_BLUR box, the plane and the mean level are fitted with that weight, and kappa is that of the actual window. Any
change of a constant or of the reading bumps rawgate.GATE_V and af_field.CACHE_V. numpy only."""

import math

import numpy as np

F_LO_MIN = 0.008  # cycles per sensor px: lowest band edge (period 125 px)
F_EDGES = (0.03, 0.08)  # coarse / mid / fine split, cycles per sensor px
F_HI = 0.25  # plane Nyquist, cycles per sensor px
TUKEY_ALPHA = 0.25  # taper share of the analysis window (Hann would give the outer third of the box almost no weight)
K_SD = 3.0  # noise standard deviations taken off (L) or added (U) before the modulation is read
C_MIN = 0.010  # modulation floor, RMS shared structure over the mean level: sky reads L <= 0.80 % (320 boxes, ISO 100-25600), real AF boxes L >= 1.23 % (288), real judged crops L >= 0.88 % (869; 1 below 1 %); eagle's note section 3
MIN_PLANE = 32  # green-plane px a side below which the rule abstains (too few bins)
MASK_BLUR = 4  # a mask ROI is blurred by a box of this many green-plane px before it weights the window (Target ROI)
LEVEL_BOX = 8  # green-plane px: box of the local level behind the moments m4 and s4 (the noise variance follows it)
NBANDS = 3  # coarse, mid, fine
native = True  # read with libsharp's sharp_raw_empty_target when it has one (False: always numpy; a test switch)
STATE_EMPTY, STATE_NOISY = 'empty', 'noisy'  # the unrated states (the column tg_state; '' = rated)
EMPTY_WHY = 'No detail in the target (sky or blank surface)'  # why of an empty target; no advice here: whether a subject is already selected is the page's to say
NOISY_WHY = 'Too noisy to find detail in the target'  # why of an undetermined target
WHY = {STATE_EMPTY: EMPTY_WHY, STATE_NOISY: NOISY_WHY}


def _detrend(P):
    """P minus its least-squares plane (mean, a sky gradient, vignetting) and the mean of P -> (residual, mean). The plane is
    fitted in closed form (centred coordinates are orthogonal on a grid), the same residual as a general least squares"""
    h, w = P.shape
    yc = np.arange(h, dtype=float) - (h - 1) / 2.0
    xc = np.arange(w, dtype=float) - (w - 1) / 2.0
    mean = float(P.mean())
    cy = float((P.sum(1) * yc).sum() / (w * (yc * yc).sum())) if h > 1 else 0.0
    cx = float((P.sum(0) * xc).sum() / (h * (xc * xc).sum())) if w > 1 else 0.0
    return P - (mean + cy * yc[:, None] + cx * xc[None, :]), mean


def _detrend_w(P, w):
    """_detrend with the weight w (same shape): P minus its weighted least-squares plane -> (residual, weighted mean of P). The
    weighted normal equations of a + b y + c x are solved for the window's weights, so the plane follows the pixels the
    window keeps (a bird against a sky gradient does not tilt the plane)"""
    h, w_ = P.shape
    yc = (np.arange(h, dtype=float) - (h - 1) / 2.0)[:, None] * np.ones((1, w_))
    xc = (np.arange(w_, dtype=float) - (w_ - 1) / 2.0)[None, :] * np.ones((h, 1))
    s = float(w.sum())
    A = np.array(
        [
            [s, (w * yc).sum(), (w * xc).sum()],
            [0, (w * yc * yc).sum(), (w * yc * xc).sum()],
            [0, 0, (w * xc * xc).sum()],
        ]
    )
    A = np.triu(A) + np.triu(A, 1).T
    r = np.array([(w * P).sum(), (w * P * yc).sum(), (w * P * xc).sum()])
    try:
        c = np.linalg.solve(A, r)
    except np.linalg.LinAlgError:
        c = np.array([r[0] / max(s, 1e-12), 0.0, 0.0])
    return P - (c[0] + c[1] * yc + c[2] * xc), float((w * P).sum() / max(s, 1e-12))


def _box_blur(m, k):
    """the mean of the bool or float image m over a k x k box (edges clamped to the image), same shape: the soft edge of a mask ROI"""
    f = np.asarray(m, float)
    a, b = k // 2, k - k // 2 - 1
    P = np.pad(f, ((a, b), (a, b)), mode='edge')
    c = np.cumsum(np.cumsum(np.pad(P, ((1, 0), (1, 0))), axis=0), axis=1)
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def _tukey(n, alpha):
    """1-D Tukey (tapered cosine) window: flat in the middle, a cosine taper over alpha / 2 of the length at each end"""
    x = np.arange(n) / max(n - 1, 1)
    w = np.ones(n)
    t = alpha / 2.0
    lo, hi = x < t, x > 1 - t
    w[lo] = 0.5 * (1 - np.cos(math.pi * x[lo] / t))
    w[hi] = 0.5 * (1 - np.cos(math.pi * (1 - x[hi]) / t))
    return w


def _kappa(win):
    """SD inflation of a cross spectrum summed over a band, from the window's neighbour-bin correlation:
    sqrt(N sum w^4 / (sum w^2)^2) (1.944 for a 2-D Hann window, 1.16 for the Tukey 0.25 used here)"""
    return math.sqrt(win.size * float(np.sum(win**4)) / float(np.sum(win**2)) ** 2)


def _masks(h, w):
    """the three band masks (h, w) of the FFT bins, by radial frequency in cycles per SENSOR px (plane frequency / 2), with the
    fx = 0 and fy = 0 lines left out; the lowest edge is max(F_LO_MIN, 2 cycles over the short side)"""
    fy = np.fft.fftfreq(h)[:, None] / 2.0
    fx = np.fft.fftfreq(w)[None, :] / 2.0
    fr = np.hypot(fy, fx)
    off = (np.abs(fy) > 0) & (np.abs(fx) > 0)
    e = (max(F_LO_MIN, 2.0 / (2.0 * min(h, w))),) + F_EDGES + (F_HI + 1e-9,)
    return [off & (fr >= e[k]) & (fr < e[k + 1]) for k in range(NBANDS)]


def measure(win, ph, origin, black, mask=None):
    """the Empty Target reading of one target window: dict(S (band sums, DN^2, coarse mid fine), nb (bins per band), N (plane px),
    kappa, m (mean level above black, DN)), or None when the window is under MIN_PLANE green-plane px a side or the Bayer phase
    is not RGGB-like. win: the mosaic window (rows, cols; sensor px); ph: the 2 x 2 colour phase of the sensor
    (rawcrop.info()['ph']); origin: the window's (x, y) on the sensor; black: the black levels in plane order R, G1, G2, B.
    mask: bool image on the green-plane grid (rows // 2, cols // 2) of a mask ROI (rawgate.plane_mask), or None. With a mask
    the window is the Tukey window times the mask blurred by a MASK_BLUR box, the plane and the level are fitted with that
    weight, kappa is that of the actual window, and the target needs MIN_PLANE^2 covered plane px (else None)"""
    from field import rawfeat, rawfeat_cpp

    try:
        offs = rawfeat.plane_offsets(ph, origin)
    except ValueError:
        return None
    if native:
        td = rawfeat_cpp.empty_target(win, ph, origin, black, mask)
        if td is not False:
            return td
    H2, W2 = win.shape[0] // 2, win.shape[1] // 2
    if min(H2, W2) < MIN_PLANE:
        return None
    (r1, c1), (r2, c2) = offs[1], offs[2]  # G1 is the green on the red row
    G1 = np.asarray(win[r1 : 2 * H2 : 2, c1 : 2 * W2 : 2], float) - float(black[1])
    G2 = np.asarray(win[r2 : 2 * H2 : 2, c2 : 2 * W2 : 2], float) - float(black[2])
    lvl = np.maximum(_box_blur(0.5 * (G1 + G2), LEVEL_BOX), 0.0)  # the local level, DN above black
    dy, dx = (r2 - r1) / 2.0, (c2 - c1) / 2.0  # G2 against G1 in plane px
    win2 = np.outer(_tukey(H2, TUKEY_ALPHA), _tukey(W2, TUKEY_ALPHA))
    if mask is None:
        d1, m1 = _detrend(G1)
        d2, m2 = _detrend(G2)
    else:
        mk = np.asarray(mask, bool)[:H2, :W2]
        if mk.shape != (H2, W2) or int(mk.sum()) < MIN_PLANE**2:
            return None
        win2 = win2 * _box_blur(mk, MASK_BLUR)
        d1, m1 = _detrend_w(G1, win2)
        d2, m2 = _detrend_w(G2, win2)
    F1 = np.fft.fft2(d1 * win2)
    F2 = np.fft.fft2(d2 * win2)
    # G2[i] samples the scene at G1 position i + (dy, dx), so F2 = S exp(+2 pi i f.off): multiply by exp(-2 pi i f.off) to put G2
    # on the G1 grid (the green-pair rule 3)
    F2 *= np.exp(-2j * math.pi * (np.fft.fftfreq(H2)[:, None] * dy + np.fft.fftfreq(W2)[None, :] * dx))
    C = np.real(F1 * np.conj(F2))
    N, W2s = H2 * W2, float(np.sum(win2**2))
    mk = _masks(H2, W2)
    w4 = win2**4
    w4s = float(w4.sum())
    return dict(
        S=[float(C[k].sum()) / (N * W2s) if k.any() else math.nan for k in mk],
        nb=[int(k.sum()) for k in mk],
        N=N,
        kappa=_kappa(win2),
        m=0.5 * (m1 + m2),
        m4=float((w4 * lvl).sum()) / w4s,
        s4=float((w4 * lvl * lvl).sum()) / w4s,
    )


def pack(td):
    """measure()'s dict as one string of 11 numbers for a row column ('' for None)"""
    if not td:
        return ''
    v = [*td['S'], *td['nb'], td['N'], td['kappa'], td['m'], td['m4'], td['s4']]
    return ','.join(repr(float(x)) for x in v)


def unpack(text):
    """pack() back to a dict; None when the text is missing or malformed. A 9-number text (a row from before the level moments,
    GATE_V g26 and older) has no m4 and s4: noise_var then reads the level at its mean, as the old formula did"""
    try:
        v = [float(x) for x in str(text).split(',')]
    except ValueError:
        return None
    if len(v) not in (3 * NBANDS, 3 * NBANDS + 2) or not all(math.isfinite(x) for x in v):
        return None
    td = dict(S=v[0:3], nb=[int(x) for x in v[3:6]], N=v[6], kappa=v[7], m=v[8])
    if len(v) == 3 * NBANDS + 2:
        td.update(m4=v[9], s4=v[10])
    return td


def noise_var(td, a, b):
    """the noise variance (DN^2 per green plane) behind the noise-only SD of a band sum, for the noise line var = a l + b:
    sqrt(a^2 s4 + 2 a b m4 + b^2), the root of the w^4-weighted mean of (a l + b)^2 over the window (l the local level). It equals
    a m + b on a flat target and is larger on one that holds dark and bright parts. A reading without the moments (unpack of an old
    row) takes the level at its mean, max(m, 0). td: measure()'s dict; a, b: the frame's noise line"""
    m4, s4 = td.get('m4'), td.get('s4')
    if m4 is None or s4 is None:
        m4 = max(td['m'], 0.0)
        s4 = m4 * m4
    return math.sqrt(max(a * a * s4 + 2.0 * a * b * m4 + b * b, 0.0))


def decide(td, a, b):
    """(state, L, U) of a measured target for the frame's noise line var = a m + b (a: the resolved Frame Noise slope, b: the
    green read-noise variance raw_bg; DN^2 per green plane). state: '' (detail: L >= C_MIN), STATE_EMPTY (U < C_MIN) or STATE_NOISY
    (undetermined). L and U are the lower and upper bounds of the largest band modulation (fractions of the level). ('', NaN, NaN)
    when there is no reading or no usable noise line: the rule does not decide"""
    if not td or not (math.isfinite(a) and math.isfinite(b)):
        return '', math.nan, math.nan
    m = td['m']
    sigma2 = noise_var(td, a, b)
    L = U = 0.0
    if m > 0:
        for S, nb in zip(td['S'], td['nb']):
            if not nb or not math.isfinite(S):
                continue
            sd = td['kappa'] * sigma2 * math.sqrt(nb) / td['N']
            L = max(L, math.sqrt(max(S - K_SD * sd, 0.0)) / m)
            U = max(U, math.sqrt(max(S + K_SD * sd, 0.0)) / m)
    state = '' if L >= C_MIN else (STATE_EMPTY if U < C_MIN else STATE_NOISY)
    return state, L, U


Z_FLOOR = 0.3  # the floor of a band's detection SNR before the logarithm (tdm, tdf: log10 of at least 0.3)


def detail_snr(td, a, b):
    """(tdm, tdf) the Detail SNR of a measured target (merged14 terms): log10 of the detection SNR of the structure the two green planes
    share in the mid [0.03, 0.08) and fine [0.08, 0.25] bands, z_k = S_k / SD_k with the noise-only SD of decide
    (kappa sigma^2 sqrt(nb_k) / N, sigma^2 = noise_var: the noise variance where the level is), floored at Z_FLOOR. td: unpack()'s dict or None; a, b: the frame's
    noise line (Frame Noise slope, green read-noise variance raw_bg). NaN for each band without a reading or with no usable noise line"""
    if not td or a is None or b is None or not (math.isfinite(a) and math.isfinite(b)):
        return math.nan, math.nan
    sigma2 = noise_var(td, a, b)
    out = []
    for S, nb in list(zip(td['S'], td['nb']))[1:]:
        sd = td['kappa'] * sigma2 * math.sqrt(max(nb, 1)) / td['N']
        out.append(math.log10(max(S / sd, Z_FLOOR)) if sd > 0 and math.isfinite(S) else math.nan)
    return out[0], out[1]
