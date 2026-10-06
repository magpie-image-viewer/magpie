# Proposal: Edge Spread (proposed), a split-green edge-width reading from the RAW

Author: eagle, 2026-10-07. Status: design plus synthetic prototype; nothing measured on real frames yet.
Prototype: `notes/eagle/proto/2026-10-07-split-green-edge.py` (PROTOTYPE, not runtime code; numpy, synthetic data).
Background: `notes/eagle/KNOWLEDGE.md`, `notes/2026-10-07-raw-edge-problem-statement.md`, `notes/2026-10-07-rawedge.md`,
review of the Gemini report `notes/eagle/2026-10-07-gemini-review.md`.

## Recommendation

Build approach C, "Split-Green Edge Fit", as a spike reading `es` (two-word name: Edge Spread, proposed): detect edges
and thin lines on one green plane, fit a blurred-step or blurred-line model on the other green plane at the true sensor
positions, swap the planes, and report the width of the sharpest edge the zone is sure of, in sensor px, with its
standard error and a detail / lowsnr / nodetail state. Test it on the 839 rows paired against v1 and as a Fusion add-on,
and on the round-3 picks, where its predicted win (low-ISO soft texture zones that v1 calls sharp) lives.

No CPU budget for now (the user, 2026-10-07): the spike runs at full resolution, numpy is fine, and fitting R and B as
well is an option to test.

## 1. Problem

- Quantity: the blur sigma s (sensor px) of the in-focus plane inside the AF zone, i.e. the Gaussian-equivalent width
  of the system PSF (optics + defocus + motion + OLPF + pixel aperture) at the subject's edges.
- Decision it serves: sharp (s about 0.7-0.8 sensor px on the R5 Mark II at f/2.8-5.6, derived floor) vs slightly soft
  (1.0-1.5) vs soft (> 2). The needed resolution is about 0.3 in log2 s.
- Observation model, per Bayer plane P in {G1, G2, (R, B)}, sample at sensor position x_i:
  y_i = k_P * (I * h_s)(x_i) + n_i, n_i ~ N(0, a * m_i + b), independent across photosites
  - I: scene radiance (unknown), h_s: Gaussian PSF of sigma s (assumed locally isotropic; motion breaks this), k_P:
    channel response (unknown per plane), a: per-frame shot-noise slope (measured, v2 estimator), b: read-noise
    variance (Dark Strip), m_i: local mean signal above black.
  - G1 and G2 noise independent (true for shot and read noise; the R5 Mark II Dark Strip shows a GxRB coherence floor,
    so pattern noise is not fully independent on that body).
- Known per frame: a, b, black levels, CFA phase, zone box, f-number, pixel pitch (from the file). Unknown: I, s, which
  structures belong to the subject.
- Why width and not energy: a spectral reading measures how much high-frequency energy the zone has, which depends on
  contrast and texture density as much as on blur. Round 3 (**human** picks) shows the cost: at ISO < 1600 v1 agrees
  with the user on 1 of 14 disputed zones, calling textured soft zones sharp. A fitted width is contrast-invariant and
  rejects texture through the model fit.

## 2. Approaches considered

### A. Cross-channel structure tensor acutance (the Gemini report)
- sigma from the peak cross-gradient over contrast, P90 pooling.
- Fails: the tensor eigenvalue is a window-averaged gradient, the estimate saturates at about 1.1 half px for any sharp
  edge (proto check 8), false-alarm rate 34x the claim, line branch unreachable. Same family as e3 (0.607). Rejected.

### B. Slanted-edge ESF / MTF50 per edge (ISO 12233 style)
- Project samples of a straight edge onto its normal, bin to a super-resolved ESF, differentiate, FFT, read MTF50.
- Strengths: standard, no PSF shape assumption.
- Fails here: needs long straight edges (> 50 px) at 2-10 deg slant and high SNR; differentiation amplifies noise
  (unusable at ISO >= 6400 without heavy binning); natural scenes give short curved contours. Kept as the reference
  method for a lab chart, not for a zone reading.

### C. Split-green parametric edge fit (pick)
- Detect on one plane, fit on the other; parametric erf step / Gaussian ridge with the known noise model; profile
  likelihood over s shared by a contour; sharpest-credible pooling; honest validity gates.
- Strengths: unbiased by selection (independent fit plane), uses every sample at its true position (no demosaic, no
  L averaging, slanted-edge super-resolution for free), precision near the Cramer-Rao bound, contrast-invariant,
  texture rejected by chi-square, a real "nodetail".
- Weaknesses: needs straight-enough edges; Gaussian PSF assumption; detection sensitivity limits low-contrast edges at
  high ISO (below).

### D. Re-blur ratio (blur the zone by a known kernel, compare gradient energy)
- Same ratio family as e3 / Defocus Map; saturates near the floor and is texture-sensitive. Not pursued.

## 3. Estimator (approach C)

Prototype parameters in brackets; units stated.

1. Planes: split the CFA window into G1, G2 (and R, B), black-subtracted DN, each sample tagged with its sensor
   position (row, col) including the 2x2 phase offset.
2. Detection on plane D (G1 in fold A, G2 in fold B):
   - Oriented filters on the half-res plane: first derivative (edge) and second derivative (ridge) of an elongated
     Gaussian, 8 orientations [N_ORIENT 8], scale across 1 half px, along 3 half px [SIG_ACROSS 1.0, SIG_ALONG 3.0].
   - Noise-normalised response z = |k * D| / (sqrt(a m + b) * ||k||_2); per pixel the max over 16 filters.
   - Non-maximum suppression across the structure, threshold [Z_PIX 3.0], connected components = contours.
   - Contours cut into pieces by 12 x 12 half px tiles (short, nearly straight) [PIECE 12, MIN_PIX 5, piece mean z
     Z_PIECE 4.0]. The piece normal comes from the structure tensor of D summed over the piece (quantised filter
     angles biased sharp edges wide: 0.7 read 1.05 before this change).
3. Fit on plane F (the other green, plus R and B when enabled), never on D:
   - Samples within +-12 sensor px of the piece centre along the normal and within the piece length along it [BAND 12].
   - Distance along the normal d_i from the true sensor position of each sample.
   - Models: edge y = base + C * Phi((d - u0) / s); line y = base + A * exp(-(d - u0)^2 / (2 s^2)).
   - Weights 1 / (a m_D + b), with m_D the local mean of the detection plane (independent of F's noise).
   - Variable projection: base and C solved in closed form at every (u0, s) of a grid [u0 coarse 0.25 then fine 0.05
     sensor px; s on a 46-point log grid 0.35-8 sensor px]; profile chi2(s) = min over u0.
   - A contour shares one s: its profile chi2(s) is the sum over its pieces (each piece keeps its own base, C, u0).
   - Model per contour: edge or line, whichever has the lower minimum chi2.
   - s_hat: parabola vertex of chi2 in log2 s; sd(log2 s) from the curvature, inflated by sqrt(max(chi2r, 1)).
   - R and B option: own base and amplitude per plane, shared u0 and s (assumes no lateral chromatic aberration and the
     same PSF; at the zone scale lateral CA is usually < 1 px but not zero; test with and without).
4. Validity per contour: t = sqrt(sum over pieces of (C / se(C))^2) >= 6 [T_CONTRAST], chi2r <= 1.6 [CHI2_MAX],
   sd(log2 s) <= 0.40 [SD_LOG2_MAX], and the minimum not at the lower grid end (0.35 sensor px is below the physical
   floor; a minimum there means noise sharpened the profile).
5. Zone pooling, "sharpest credible": in each fold take the valid contour with the smallest log2 s + 1.0 * sd [Z_UCB];
   the zone value is the average of the two folds, sd the combined sd. A zone holds one focus plane, so the sharpest
   edge the zone is sure of is the focus; bokeh and soft parts cannot pull it up, and a noisy contour must be precise
   to win.
6. State: detail if a fold pick exists and the pooled sd <= 0.25 [SD_ZONE_MAX]; else lowsnr if any contour has t >= 6;
   else nodetail.
7. Also reported: information-weighted q25 and median of log2 s over valid contours (diagnostics), number of contours,
   number valid, the model of the pick (edge / line).

## 4. Output

- `es_log2s`: log2 of s in sensor px (lower = sharper), with `es_sd`, `es_state`, `es_n`, `es_nvalid`, `es_model`.
- For the AUC test use -es_log2s with nodetail rows imputed at the median and flagged (the same protocol as v2 states).
- Later, relative to the Lens Floor: es_log2s - log2(floor s for the frame's lens, f-number and pitch), so bodies and
  apertures share one scale. Not in the spike.
- Motion (not in the prototype yet): run the sharpest-credible pick per orientation bin of the contour normal (4 bins
  over 180 deg) and report the worst bin and the spread (anisotropy). Motion blur widens edges whose normal is along
  the motion and leaves edges parallel to it sharp; the plain pick reads those sharp.

## 5. C ABI sketch (for a later sharplib port; not part of the spike)

```c
/* modelled on sharp_raw_lum_features */
typedef struct {
    double band_sensor_px;      /* 12.0 */
    double t_contrast;          /* 6.0 */
    double chi2_max;            /* 1.6 */
    double sd_log2_max;         /* 0.40 */
    double sd_zone_max;         /* 0.25 */
    double z_ucb;               /* 1.0 */
    double z_pix, z_piece;      /* 3.0, 4.0 */
    int    n_orient;            /* 8 */
    int    fit_rb;              /* 0 or 1 */
} sharp_edge_spread_params;

typedef struct {
    int    version;             /* 1 */
    int    state;               /* 0 nodetail, 1 lowsnr, 2 detail */
    double log2_sigma;          /* sensor px; NaN unless detail */
    double sd_log2;
    double log2_sigma_q25, log2_sigma_med;
    int    n_contours, n_valid, model;   /* model: 0 edge, 1 line */
    double reserved[8];
} sharp_edge_spread_out;

void sharp_edge_spread_defaults(sharp_edge_spread_params *p);
int  sharp_edge_spread(const ic_image *cfa_window, int cfa_pattern, const double black[4],
                       const double ob_var[4], double a, ic_box zone,
                       const sharp_edge_spread_params *p, sharp_edge_spread_out *out);
```

## 6. Synthetic results (prototype, 4 trials per cell, 256 x 256 sensor px zone, R5 Mark II-like noise a = 2.633 ISO/1000,
b = (2.5 a)^2 + 19; random edge angle and sub-pixel offset)

- Pure noise (12 zones per ISO, 100-25600): nodetail 12/12 at every ISO; 0 valid contours; max contour t 2.8-3.7
  (gate 6).
- Edge C = 800 (600 -> 1400 DN), median s_hat for true 0.7 / 1.0 / 1.5 / 2.5 / 4.0, detail share 100 % unless stated:
  - ISO 100: 0.70 / 1.00 / 1.50 / 2.49 / 4.00
  - ISO 6400: 0.67 / 1.00 / 1.47 / 2.47 / 3.85
  - ISO 12800: 0.67 / 0.98 / 1.43 / 2.46 / 3.90
  - ISO 25600: 0.70 (75 %) / 1.05 / 1.50 / 2.42 / 3.53
- Edge C = 200 (900 -> 1100): ISO 100 0.69 / 0.99 / 1.49 / 2.47 / 4.00; ISO 1600 0.66 (75 %) / 0.99 / 1.48 / 2.47 /
  3.61; **ISO >= 6400: 0 % detail** (lowsnr: width not measurable, section 11).
- Thin line, width 1 sensor px, A = -600 on 1400 (fitted ridge truth 0.76 / 1.04 / 1.53 / 2.52 / 4.01): ISO 100
  0.76 / 1.03 / 1.43 / 2.53 / 3.38; ISO 1600 0.65 / 0.91 / 1.23 / 2.20 (25 %) / 0 %; **ISO >= 6400: 0 % detail** (section 11).
- Mixed zone, sharp edge s 0.8 on the left half, texture + edge at s 4 on the right: reading (sharpest credible) vs
  info-weighted median:
  - ISO 100 0.79 vs 0.79; ISO 1600 0.78 vs 0.93; ISO 6400 0.67 vs 4.08; ISO 12800 0.98 vs 3.37; ISO 25600 3.54 vs 4.44.
  - The pooling fixes the bokeh-median failure of e2 up to ISO 12800; at 25600 it fails (the sharp contour is no longer
    valid, the soft one is).
- Blurred background only (texture + edge at s 4): reads 2.8-3.4 (soft) at ISO 1600-25600, lowsnr at ISO 100 (texture
  rejected by chi2r); a soft zone never reads sharp.
- Texture only (rms 150 DN): s 0.8 texture -> lowsnr at ISO 100 and 6400 (chi2r 74 and 2.2), nodetail at 25600;
  s 2.5 texture at ISO 6400 -> detail 2.2 (reads its own scale: soft, acceptable).
- Precision vs Cramer-Rao bound, one fold, sd(log2 s): ISO 100 0.005-0.008 (CRLB 0.007-0.012); ISO 6400 0.04-0.09
  (0.06-0.09); ISO 25600 0.11-0.23 (0.14-0.22). Bias |log2| <= 0.13. 4 trials per cell: indicative only.
- G only vs G + R + B (edge C = 800, true 0.7): ISO 6400 0.68 (sd 0.10) vs 0.72 (0.07); 12800 0.65 (0.16) vs 0.69
  (0.11); 25600 nodetail 0 % vs 0.68 (sd 0.20) 100 %. R+B cuts the sd by about 30 % and rescues ISO 25600. The C = 200
  rows stay undetected (detection runs on green only). The line case of this check did not run (the job hit its
  time limit).
- e2-style L averaging vs split planes, noise-free, true 0.8: L reads 0.95 / 0.80 / 0.95 / 1.08 at normals 0 / 45 / 90 /
  135 deg; split 0.79-0.80 at all four.
- Speed: 100-220 ms per zone in numpy (not a C++ estimate; no budget now).

## 7. Why it should beat e2 (0.62-0.67)

- Independent fit plane: no selection bias toward noise-steepened edges.
- True sample positions: no orientation bias from L averaging (0.8 -> 0.95-1.08 in e2).
- Sharpest-credible pooling instead of the median: bokeh cannot dominate (mixed zone 0.67-0.98 vs median 3.4-4.1 at
  ISO 6400-12800).
- Validity from the fit plane's own statistics (t, chi2r, sd, floor) instead of a MODEL_FLOOR clamp.
- Lines fitted as lines (thin twigs, wires), not as two opposing steps.

## 8. Predicted wins and losses on real frames

Wins:
- Low-ISO soft zones with texture that v1 calls sharp (round 3, ISO < 1600: v1 0.07 agreement, n 14, **human** picks).
  A soft texture reads its own width (soft) or lowsnr; it cannot read sharp.
- Mixed zones: sharp subject edge plus bokeh (v1 and e2 dilute it).
- Thin line on flat sky at ISO <= 1600 (energy readings dilute it over the zone).
- High-ISO frames with at least one strong edge (C >= 4x the noise sd): precision near the CRLB, with R+B to ISO 25600.

Losses or risks:
- Low-contrast edges and thin lines at ISO >= 6400 give no width (C = 200 on 1000 DN at ISO 6400 is 1.5 noise sd per
  sample). The edges are detected and pass the contrast gate (t 13-28), but their width is not measurable: sd(log2 s)
  0.7-1.5 per contour. This is an information limit, not a detector bug (section 11). Such zones read lowsnr, which is
  honest, but the reading has no value on them; Fusion must fall back to v1 / JPEG there. (Diagnosed on the edge; the
  thin line at ISO >= 6400 is assumed to fail the same way, peak about 2 sigma_n, not checked.)
- Motion blur reads sharp (edges parallel to the motion) until the per-orientation output exists.
- Sharp clutter in the zone in front of or behind the subject (twigs, grass in focus) reads sharp: a zone-vs-subject
  problem shared by every zone reading; the subject mask (detector) is the fix, not the estimator.
- Featureless subjects (smooth plumage, sky) give nodetail: correct, but it lowers coverage; the Fusion fit must
  handle the missing value.
- Gaussian PSF assumption: real defocus PSFs are discs (with spherical aberration rings); a disc edge fitted by an erf
  gives a sigma about radius / 2 with chi2r above 1 at high SNR. The chi2 gate may reject strongly defocused
  high-contrast edges at low ISO (they then read lowsnr, not sharp: safe direction).
- In-RAW processing: none known on these bodies at the tested ISOs (14-bit lossless); C-RAW at ISO >= 25600 changes the
  noise spectrum (wavelet quantisation) and may break the independence and the a, b model.

## 9. Evaluation

1. Univariate AUC on the 839 usable rows of the 854 set (target a, **human** grades), burst-bootstrap CI; paired
   difference vs v1 (lum_r2post 0.879) on the same rows; the three ISO bands. Report coverage (detail share) per band
   and the AUC on detail rows only.
2. Fusion add-on (merged5, cross-validated): AUC with and without es; the reference is 0.909 (with v1) and the JPEG-only
   floor 0.869, where every edge reading so far sits.
3. Round-3 picks (**human**, n 119, disputed zones; expected baseline about 0.5): agreement and strict rules overall and
   per band, with special attention to:
   - ISO < 1600 (n 14): v1 0.07, jpeg 0.93. Prediction: es >= 0.6.
   - ISO >= 6400 (n 53): v1 0.62, fixed n4 0.66. Prediction: es >= v1.
   - Picks made after the n4 fix (65 rows), free of the n4 presentation bias.
   - To map es onto the pick protocol, use its rank within the item's frame set, as for the other readings.
4. Round-2 picks (FB tiles; e1 0.881 J-picked accuracy): es should not fall below e1.
5. Visual check: 20 zones where es and v1 disagree most, with the fitted contours drawn (agent visual check, labelled
   as agent judgement).

## 10. Kill criterion

Stop the reading if any of these holds after the spike:
- Univariate AUC < 0.80 on the 839 rows (e1 is 0.826), or
- Fusion add-on <= +0.005 with the CI including 0 and no ISO >= 6400 gain, and
- round-3 agreement not above v1 overall and not above 0.5 in the ISO < 1600 band.
(The first condition alone kills it as a stand-alone reading; it survives as a Fusion term only if the second and third
show a gain.)

## 11. Low-contrast limit at high ISO (synthetic sweep, 4 trials per cell)

- Detector sensitivity sweep (Z_PIX / Z_PIECE / SIG_ALONG = 3.0/4.0/3 vs 2.5/3.5/6 vs 2.2/3.0/8):
  - Pure noise contours per zone at ISO 6400: 1.8 / 9.0 / 44.0 (all zones still nodetail).
  - Edge C = 200 at ISO 6400 and 12800: 0 % detail in all three variants.
  - Thin line A = -600 at ISO 6400, true 0.7: 0 % / 25 % (reads 1.13) / 25 % (1.08).
  - Lowering the threshold buys nothing and costs false contours. Keep 3.0/4.0/3.
- Diagnosis (C = 200, ISO 6400): the edge is detected (1-3 contours, 40-130 px), contour t = 13-28, chi2r 0.9-1.1, but
  sd(log2 s) = 0.7-1.5, so the 0.40 gate rejects it. The width information of an edge scales as (C / sigma_n)^2 times
  the number of samples in the transition; the Cramer-Rao bound for one 256 px straight edge at ISO 6400 with C = 800 is
  0.094 (check 6) and scales as 1 / C, so C = 200 gives about 0.38 at best, and a contour split into pieces with their own
  position and level costs more. Derived rule: a width to +-20 % (sd 0.25) at s about 0.7 needs C of about 2 sigma_n
  over the full 256 px, or about 3 sigma_n over a 100 px contour (sd scales as 1 / sqrt(length)).
- Options, untested: (1) one straight-line model per contour (u0 linear along the contour instead of free per piece),
  removing nuisance parameters; (2) R + B in the fit (check 10: sd -30 %); (3) accept lowsnr and let Fusion use v1 there.
  Option 1 is the cheapest to try in the spike.
