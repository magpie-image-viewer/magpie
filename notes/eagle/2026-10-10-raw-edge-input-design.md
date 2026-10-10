# RAW edge input for the Fusion Score: design

Author: eagle, 2026-10-10. Status: design, synthetic prototype, two small real-data probes (indicative, not a verdict).
Uncommitted; magpie reviews. Prototype: `notes/eagle/proto/2026-10-10-raw-edge-input.py` (PROTOTYPE, not runtime code).
Probe scripts and outputs: `<scratch>/eagle/rawedge-input/` (`probe_mask*.py`, `real_tiles.py`, `real_auc.py`,
`real_854.py`, `run3.txt`, `cnr.txt`, `biascheck.txt`, `sweep.txt`, `real_auc.csv`, `r854_*.csv`).

Labels: the 854 grades and the round-2 picks are the user's own (human). The crop look-overs below are eagle's own
visual checks (agent judgement), not labels.

## 0. Answer in brief

- The current RAW edge mask (`field/rawgate.py` `detect_edge_mask`) does not fire on noise at high ISO. It is empty.
  Its noise variance includes the black level, so at ISO 12800 the variance is 3-8 times too large and z = 5 acts as
  9-14 sigma. On round 6 the 39 204 px "mask" was the library's fallback count of the whole zone (`raw_mask_px` is the
  number of evaluated pixels, and a fallback evaluates the whole zone). Checked: 16 of 16 round-6 noedge frames give 0
  mask px. Section A has the numbers.
- New mask: detect on G1 and on G2 separately with each frame's own noise model. Confirm by direction agreement. Use
  the count of opposed-direction pairs as an empirical noise null, which gives a per-frame threshold at an estimated
  false share <= 5 %. Coverage rules decide the state: none, edge or texture. On synthetic pure noise from ISO 100 to
  25600 it gives 0 confirmed px in 32 of 32 zones.
- New reading, RAW Edge Width (proposed): cross-gradient energies G1 x G2 at three scales, summed over the edge band.
  The fine-to-mid ratio gives the blur width s and the mid-to-coarse ratio gives the structure type p (step, line or
  texture). Both are contrast-free and have no noise bias. The reading comes with a block-jackknife standard error and
  is shrunk to a prior when that error is large, so a frame with weak edges goes to the median and does not reach a
  wrong verdict.
- Indicative real numbers (prototype, no tuning, human grades):
  - 179 random AF boxes of the 854 set, ISO >= 6400 (89 frames, 12 bursts): AUC 0.869 against v1 0.881 and fa_tile75
    0.500. Within-burst pair accuracy 0.921 against v1 0.926 and fa_tile75 0.601.
  - ISO 1600-5000 (90 frames): 0.773, below v1 0.853 and fa_tile75 0.850.
  - So the reading behaves as the user asked: a RAW edge input that stays good where the JPEG edge breaks. It is weaker
    than the JPEG edge at mid ISO, which is where the Fusion noise interaction can hand weight to the JPEG.
- Fusion: add z_E with its own Ln interaction next to fa_tile75 (form F1). The No-Edge Rule becomes noise-gated: at
  Ln >= L_r a precise RAW edge finding (state edge, se <= 0.35) gives the frame a p from a rescue model without
  fa_tile75. The rescue needs new human labels; none of the 854 frames is noedge.
- Recommendation: run the spike in section D with the prototype's constants frozen. Fix the black-level bug in
  `detect_edge_mask` whether or not the new reading is adopted, because the Edge Gated Cross results so far were
  measured with an under-sensitive mask.

## 1. Problem

- Quantity: the Gaussian-equivalent blur width s (sensor px) of the in-focus structure in the AF zone, or a monotone
  proxy that ranks frames like it. It must be contrast-free and noise-unbiased, and it must report its own precision.
- Observation model, per Bayer plane P in {R, G1, G2, B}, sample at true sensor position x_p:
  P(p) = k_P (I * h_s)(x_p) + n_P(p), with n_P ~ N(0, a m + b_P), independent between photosites.
  - a: the frame's shot slope (Frame Noise).
  - b_P: the Dark Strip read variance of plane P.
  - m: local signal above black.
- Known per frame: a, b_P, the black levels, the CFA phase and the box. Unknown: the scene, s, which structures belong to
  the subject, and the structure type.
- Units: half px = one Bayer-plane sample = 2 sensor px. The in-focus floor on the R5 Mark II is about 0.7-0.8 sensor
  px (0.35-0.4 half px); slightly soft is 1.0-1.5 sensor px (KNOWLEDGE.md 7).

## A. The mask: why it fails, and a noise-robust mask

### A1. Diagnosis (measured)

- `detect_edge_mask` builds D = (R + B) / 2 from `win` in raw DN, black level included (2048 on the R5 Mark II). It sets
  var = a/2 D + (b_R + b_B)/4. The shot term should use m = D - black.
  - At ISO 12800 the noedge frames have m about 300-1100 DN on R and B, so var is 3-8 times too large and z is 1.7-2.8
    times too small.
  - Real frames, 10 round-6 noedge frames (`probe_mask2.py`): p99 of z was 1.4-2.4 with the current formula and
    3.3-4.1 with black removed.
  - Synthetic (prototype test 8): a C = 400 DN step on 500 DN at ISO 12800 has max z 3.0 with the current formula
    (0 px >= 5) and 6.8 with black removed (13 px >= 5).
- Round 6 read `raw_mask_px` (median 39 204) as mask size. In `rawcross_impl.inl` (lines 201-278) `mask_px` =
  `eval_px`, and on fallback every zone pixel is evaluated, so 39 204 is the zone, not the mask.
  - Checked on `<scratch>/rater6/work/af_gated0/frames.csv` (floor 0): on the 394 noedge frames with the gate on,
    366 fall back. Floor 0 falls back only when the mask has < 16 support pixels, so the mask was empty or nearly so.
  - Re-running `detect_edge_mask` on 16 of them (ISO 1600-12800): 0 edge px and 0 mask px on all 16 (`probe_mask.py`).
- What those frames contain (eagle's visual check of 6 G-plane crops, agent judgement): defocused backgrounds and soft
  foliage. For them the JPEG's noedge and the empty mask are both right, the mask for the wrong reason.
- Consequences:
  - The mask is under-sensitive at every ISO, worst where the signal is small next to the black level (dark,
    high-ISO frames).
  - The FB tiles still got masks (median share 0.27) because their edges are strong.
  - The Edge Gated Cross results (rater6, egc-fb) were measured with this mask. Its failure on FB is the reading, as the
    egc-fb spike says (fb_03: a clean mask and a MID reading), but its 854 cost is partly a mask question as well.
- Other weaknesses of the current mask:
  - A single-plane test with a model-only threshold has no check on its own false alarms.
  - Detection runs on R+B, the lowest-SNR planes.
  - The dilation (3 half px) is fixed and not tied to the scale of the reading.

### A2. Design

Computed on the half-res planes, all evaluated at the G1 grid points by kernels sampled at each plane's true position
(no resampling of the data).

1. Planes black-subtracted: P - black_P, with black_P from the Dark Strip, as `rawfeat` does.
2. Per-plane gradient at the detection scale SD = 1.5 half px (Gaussian derivative) on G1 and on G2 separately.
3. Per-pixel z_k = |grad G_k| / (sqrt(a m + b_k) ||K||):
   - m is the local mean (Gaussian, 2 half px) of the OTHER green plane, so the z of a plane does not depend on that
     plane's own noise;
   - a is the frame's Frame Noise slope;
   - b_k is the plane's Dark Strip variance;
   - ||K|| is the white-noise gain of the sampled kernel.
   No table, no ISO.
4. Confirmation: a pixel is a candidate when z_1 >= t and z_2 >= t.
   - It is aligned when the two gradient directions agree (cos >= 0.87, within 30 deg).
   - It is opposed when cos <= -0.87.
   - G1 and G2 see the same scene, so an opposed pair can only come from noise (or aliasing near the plane Nyquist,
     which SD = 1.5 suppresses). The noise null is symmetric in direction, so n_opposed estimates the number of false
     aligned confirmations. FDR_hat = n_opposed / n_aligned.
5. Threshold per frame: the lowest t in {3.0, 3.25, 3.5, 4.0, 4.5, 5.0} with FDR_hat <= 0.05.
   - If no t qualifies, the state is none. Nothing beyond noise is confirmed, or the noise model is wrong in a way the
     mirror test sees.
   - Under the null, P(z >= 3) per plane is exp(-4.5) = 0.011 (Rayleigh) and the aligned share is 1/6. So t = 3 gives
     about 2e-5 false aligned pixels per pixel, about 0.3 per 128 x 128 zone, before the FDR check.
6. Band: confirmed core dilated by BAND = 5 half px, about 1.7 x the coarse measurement scale. This covers the coarse
   response of an edge.
7. States:
   - none: fewer than 20 core px, fewer than 4 blocks of 16 x 16 half px with band pixels, or no t meets the FDR.
   - texture: core share of the zone > 0.5. The zone is all structure. The reading is valid, but it is not an edge
     finding and cannot rescue a noedge frame.
   - edge: otherwise.
   - "A mask that fills the zone" is therefore never read as an edge finding. With the FDR control a noise-only zone
     cannot fill the mask, so a full mask means real texture (state texture) or a broken noise model (opposed count
     high, state none).
8. Saturation (not in the prototype, required in the spike): exclude every pixel within 3 SC of a sample at or above
   white - black - 3 sqrt(a m + b). Clipped highlights make false steep edges.

Synthetic checks (prototype test 1, 8 zones per ISO): flat 800 DN at ISO 100, 1600, 12800 and 25600 gives state none
and 0 core px in 32 of 32 zones. Real: on the 28 round-2 tiles printed by `real_tiles.py` the chosen t was 3.0 on all
28 (the larger runs did not record t). These zones are full of structure, and the state was texture on 55 of 120 tiles
and 121 of 179 AF boxes.

Known risk: row or column pattern noise shared by the rows of G1 and G2. On the R5 Mark II the Dark Strip shows a GxRB
coherence floor (KNOWLEDGE.md 4). If the readout couples the two rows of a 2 x 2 cell, banding gives aligned false
gradients that the mirror test cannot see. Check in the spike: the orientation histogram of confirmed px on flat
zones and on the Dark Strip. A peak at the row or column direction means banding; then subtract the row offsets first
(the v3n n2 row fix).

## B. The reading: RAW Edge Width (proposed)

### B1. Model (derived; checked noise-free, prototype test 0)

For a structure whose profile across its orientation is a Gaussian-blurred step, a thin line or 2-D white texture, the
cross-gradient energy integrated over the structure at Gaussian-derivative scale sigma is

  E(sigma) = A (s^2 + sigma^2)^(-p),  p = 1/2 (step), 3/2 (thin line), 2 (white texture),

where A = contrast^2 x length is unknown.
- Step: the filtered profile is C G_tau with tau^2 = s^2 + sigma^2, and the integral of (C G_tau)^2 = C^2 / (2 sqrt(pi) tau).
- Gaussian ridge: the integral goes as tau^-3.
- 2-D white texture: the integral goes as tau^-4.

With three scales SF = 0.6, SM = 1.5, SC = 3.0 half px:

  L1 = ln(E_f / E_m) = p ln((s^2 + SM^2) / (s^2 + SF^2))   (width: the fine scale sees s)
  L2 = ln(E_m / E_c) = p ln((s^2 + SC^2) / (s^2 + SM^2))   (type: s is small next to SM and SC)

E_k = sum over the band of grad_k G1 . grad_k G2, between planes with independent noise, so E[E_k] has no noise term.

### B2. Estimator

1. Compute E_f, E_m, E_c per 16 x 16 block of the band and sum them.
   - If E_f > E_m > E_c > 0 does not hold, the state is lowsnr: noise dominates the fine scale.
2. Solve for s and p. Start with p = 1/2 and read s from L1 in the step table. Then set p_hat = L2 / ln((s^2 + SC^2) /
   (s^2 + SM^2)), clipped to [0.5, 2], and read s from L1 / (2 p_hat) in the step table. Iterate 3 times.
   - The step table maps L1 to s for noise-free steps run through this same discrete pipeline (sampled kernels, plane
     offsets, band truncation). It differs from the continuous formula by at most 0.03 in L1 at the sharp end.
   - The p guard is needed. Without it a blurred thin line reads as a sharp step: in the first two-scale run a line at
     s 2.0 sensor px read 0.5, the table floor. That would be a false sharp on soft twigs.
3. y = log2 s (sensor px). se(y) from the block jackknife: leave one block out, re-solve, se^2 = (n-1)/n sum (y_k -
   mean)^2, floored at 0.03.
4. Shrinkage: y_post = (y / se^2 + mu0 / tau0^2) / (1 / se^2 + 1 / tau0^2).
   - The prototype uses mu0 = log2 1.6, tau0 = 1.
   - The spike sets mu0 and tau0 by empirical Bayes on the 854 rows: mu0 = median y, tau0^2 = var(y) - mean(se^2).
   - The Fusion input is x_E = -y_post (larger = sharper).
5. Optional: add the R x B pair. It is independent of the detection planes; its block sums add to the G1 x G2 sums.
   On synthetic data it did not help (test 7: sd 0.63 with it, 0.44 without, at ISO 12800, s 0.75). R and B have
   lower SNR, and the gains differ per colour. Off by default; the spike can test it.

### B3. Why it avoids the S1 failure (sparse-pixel variance at ISO 12800)

- S1 averaged a per-pixel product over 50-200 edge pixels. Its noise x noise term, of variance about sigma^4 ||k||^4
  per pixel, swamped the mean. This reading differs in four ways:
  1. It integrates the energy over the whole band (hundreds to thousands of pixels: core 300-500 px plus the dilation
     on a 96 x 96 synthetic zone), not over the edge points.
  2. The width comes from ratios, so the contrast cancels, and the strong edges carry the sums by their energy.
  3. Each frame gets its own measured precision.
  4. When that precision is poor, the value goes to the prior, so the Fusion input sits at its median and neither
     helps nor hurts.
- What it cannot do: create information that is not there. The width information of an edge scales as (C/sigma_n)^2 x
  length (Cramer-Rao argument, KNOWLEDGE.md 5a). Measured with the prototype (`cnr.txt`, one straight step across a
  96-half-px zone, 12 trials per cell, s 0.75 vs 1.2 sensor px):
  - ISO 12800, C/sigma_n 2.3: sd(y) 0.75-0.95, d' 0.7. No reading; shrinks to the prior.
  - ISO 12800, C/sigma_n 4.3: sd 0.18-0.51, d' 2.8, pair accuracy 0.98.
  - ISO 12800, C/sigma_n 7.7: sd 0.11-0.14, d' 5.1.
  - ISO 6400, C/sigma_n 3.3 / 6.2 / 11.0: d' 1.4 / 3.9 / 7.6.
  - ISO 3200, C/sigma_n 4.8: d' 3.6.
- Rule of thumb (fitted to these cells, not derived): sd(y) is about 1.2 / (C/sigma_n) for a 96-half-px edge at the
  sharp end, times sqrt(96 / length). For the S1 case (50-200 edge px at ISO 12800, C/sigma_n about 3) that is 0.3-0.7.
  The frame keeps part of its value and is shrunk part of the way.
- Short pieces (test 3, ISO 12800, C 600, length 25-100 half px): sd 0.23-0.69. The jackknife se (0.49-0.71) is about
  the Monte Carlo sd or above it (conservative).
- Low contrast (test 4, C 200 at ISO 12800): state none on 9 of 16 zones; the rest shrink near the prior (y_post mean
  0.45-0.75, prior 0.68).
- Selection coupling (detection on G1 and G2, measurement on G1 x G2): the AND of per-plane tests keeps the planes
  conditionally independent, so the bias is a product of two first-order terms. `biascheck.txt`, C 600: detected-mask
  L1 equals the oracle-mask L1 within 1 se at ISO 1600 and 12800 (e.g. 0.717 +- 0.032 vs 0.722 +- 0.033). The spike
  can repeat this with the R x B pair as an independent control.

### B4. Synthetic results (prototype `run3.txt`, 8 zones per cell, 96 x 96 half px, R5 Mark II-like noise)

- Noise-free type invariance, recovered s for true 0.75 / 1.2 / 2.0 / 3.0 sensor px:
  - step: 0.75 / 1.19 / 2.00 / 3.00 (p 0.50);
  - thin line 2 px wide: 0.97 / 1.32 / 2.01 / 2.86 (p 1.37-1.49);
  - white texture: 0.73 / 1.09 / 2.00 / 2.61 (p 1.68-2.05).
  A 2-px line has a wider profile than its blur, which is why the line reads 0.97 at s 0.75.
- Long step C 600, ISO 1600: s_hat 0.77 / 1.22 / 2.05 / 3.02, sd(y) 0.09-0.21.
- Long step C 600, ISO 12800: s_hat 0.67 / 1.09 / 2.20 / 2.56, sd 0.44-0.83. This step is C/sigma_n about 3: the
  information limit.
- Thin dark line, amplitude -600 on 1200 DN:
  - ISO 400: 0.94 and 1.97 for s 0.75 and 2.0, sd 0.03-0.07;
  - ISO 12800: 1.27 for s 0.75 (sd 0.29); for s 2.0, state none on 5 of 8.
- Bokeh (smooth texture, s 8, rms 150 DN): ISO 1600 state texture, s_hat 6.5; ISO 12800 state edge, s_hat 3.0 with se
  0.72. It reads soft either way. This is why the rescue rule below needs a precise and sharp finding, not just
  state edge.

### B5. Real-data probes (indicative; small samples; constants untuned)

- Round-2 tiles, 120 random of 296 (`real_auc.csv`; label = the verdict of the reading the user picked, rank >= 0.5;
  human picks): 110 sharp, 10 soft.
  - AUC of -y_post: 0.995. rank_Ru 0.358, rank_n4 0.515, rank_J 0.970.
  - The J and v1/v2 ranks partly define the label, so only the RAW Edge Width and Ru numbers are fair.
  - Medians: FB tiles (32 in the sample) s_hat 1.31 sensor px, other user-sharp tiles 1.22, user-soft tiles 7.7.
  - The reading puts FB tiles with the sharp tiles, where v1 and Ru put them mid or soft. With only 10 negatives this
    is weak evidence. The spike's common-reference verdicts are the real test.
- 854 AF boxes, 179 random frames (90 ISO 1600-5000, 89 ISO >= 6400, 35 bursts; human grades, target a; `r854_*.csv`;
  one frame on an unmounted disk failed):

| band | n (sharp) | RAW Edge Width | v1 lum_r2post | fa_tile75 | fa_p |
|---|---|---|---|---|---|
| all | 179 (109) | 0.817 | 0.866 | 0.700 | 0.719 |
| 1600-5000 | 90 (53) | 0.773 | 0.853 | 0.850 | 0.784 |
| >= 6400 | 89 (56) | 0.869 | 0.881 | 0.500 | 0.690 |

  - Difference from v1, burst bootstrap 1000: all -0.049 [-0.113, +0.016]; ISO >= 6400 -0.012 [-0.099, +0.062].
  - Within-burst pair accuracy: ISO >= 6400 (203 pairs) 0.921 against v1 0.926 and fa_tile75 0.601; ISO 1600-5000
    (129 pairs) 0.760 against v1 0.791 and fa_tile75 0.884.
  - Correlation with v1: 0.63; with fa_tile75: 0.46.
  - Reading: at high ISO the RAW edge holds where the JPEG edge is at chance. At mid ISO the JPEG edge is better. That
    is the pattern the noise interaction is meant to use. Whether the Fusion gains depends on the part not shared with
    v1 (r 0.63). Only the LOBO fit can show it.

## C. Fusion form and the noise-gated No-Edge Rule

### C1. Form F1 (primary)

logit = w0 + w_N Ln + sum over i in {fa_p, fa_tile75, lum_r2post, lum_z2_log10, E} of (w_i + w'_i Ln) z_i

- z_E = clip((x_E - mu_E) / sd_E, -6, 6), x_E = -y_post.
- Missing E (state none or lowsnr): x_E = mu0, the prior, which is near the median. No flag term in F1.
- Ln, s0, lo and hi as merged8.
- Expected signs (a check, not a constraint): w_E + w'_E hi > w_E + w'_E lo (the RAW edge weight rises with noise), and
  the fa_tile75 slope stays negative (merged8: +1.29 at lo, +0.62 at hi).
- Report the two effective weights at lo and hi for E and fa_tile75 and their LOBO spread over folds.

### C2. Form F2 (robustness check, fewer parameters)

One edge slot:
- z_edge = (1 - alpha(Ln)) z_fa_tile75 + alpha(Ln) z_E, alpha = 1 / (1 + exp(-(Ln - L0) / D));
- one weight w_edge + w'_edge Ln in place of the two inputs;
- L0 and D on a grid (L0 over the Ln range of the fitted rows, D in {0.1, 0.25, 0.5}), chosen inside each LOBO fold.
This writes the user's idea ("outweigh the RAW edge over the JPEG edge as noise rises") into the form. Use it if F1's
w'_E is unstable across folds.

### C3. Form F3 (optional)

F1 plus a missing flag 1[state E in {none, lowsnr}] x (w_M + w'_M Ln). A missing RAW edge is not missing at random
(bokeh, missed focus). Only if F1 passes.

### C4. No-Edge Rule, noise-gated (merged4 rule now: fa_tile75 missing gives no p)

Rescue when all of these hold:
- fa_tile75 is missing;
- the main model applies (RAW on, fa_sn known);
- Ln >= L_r;
- RAW Edge Width state = edge (not texture, not none, not lowsnr);
- se(y) <= SE_R;
- the saturation rule did not remove the core.

The rescued frame gets p from a rescue model: form F1 without fa_tile75 (fa_p, lum_r2post, lum_z2_log10, E, Ln
terms), fitted LOBO on the same 854 rows with fa_tile75 left out. Otherwise the frame stays noedge.
- Starting values, to be tested, not tuned on outcomes:
  - L_r = Ln at the labelled set's ISO 6400 median fa_sn (from the Noise Anchor reference curve, fa_sn about 3.7, Ln
    about 0.47);
  - SE_R = 0.35 (about 1.2 x the 0.3 log2 discrimination step).
- Variant "sharp-only rescue": also require y_post + 1.64 se <= log2(1.2) (the frame is sure to be no wider than
  slightly soft). It keeps confidently soft noedge frames as noedge instead of soft. The user decides which.
- Expected rate: random noedge frames are mostly bokeh (A1), so the rescue should fire rarely. Prediction: < 10 % of
  the 394 gate-on noedge frames of the round-6 pool.

## D. Evaluation protocol (for sparrow)

Constants frozen as in the prototype (SD 1.5; SF/SM/SC 0.6/1.5/3.0; BAND 5; COS_MIN 0.87; T grid; FDR 0.05; MIN_CORE
20; MIN_BLOCKS 4; MAX_CORE_SHARE 0.5), plus the saturation rule (A2 step 8). Numpy prototype speed is fine.
- Data: the 854 study table (835 decodable rows), the round-2 296 tiles with the 2010 common-reference tiles, the
  round-6 picks (159 items) and the round-6 noedge pool (537 frames, 394 with the gate on).
- Seeds: burst bootstrap 2000, seed 20261006, as egc-fb.

D0. Reproduce the prototype's synthetic output (`run3.txt`) from the spike code: the same s_hat to 0.02 and the same
    states.

D1. Features per AF box, tile and reference tile: state, t, FDR_hat, n_core, share, y, se, p, y_post, n_blocks.

D2. Mask census:
    - share of states per ISO band on the 854 set and on the round-6 noedge pool;
    - on the noedge pool, the number of rescue candidates and a contact sheet of them for magpie (agent look-over,
      labelled as such);
    - the orientation histogram of confirmed px on flat zones (the banding check, A2).

D3. Univariate on the 854 set (target a; target b as a secondary):
    - AUC of x_E pooled and per band, paired against v1 and against fa_tile75;
    - within-burst pair accuracy per band;
    - coverage (state edge or texture) per band.

D4. Round-2 tiles (the egc-fb protocol):
    - FB sharp / soft / mid of 77, FB sharp share with CI, paired against Ru;
    - J-picked and v1/v2-picked agreement, on the common reference and on the detail-only reference;
    - plus a direct check that does not depend on the reference saturation: the AUC of x_E on the 296 tiles against
      the picked-reading label (as B5), and the FB median s_hat against user-sharp and user-soft tiles.

D5. Fusion (target a), on the merged7 rows (785 main-model rows, ISO >= 1600) and on all 835:
    - LOBO ridge by burst, lambda 5, forms M0 (merged8 refit on the same rows), F1, F2;
    - pooled AUC and per band, paired against M0 with burst bootstrap CIs;
    - within-burst pair accuracy per band;
    - the effective weights of E and fa_tile75 at lo and hi of Ln, with their fold spread;
    - balanced accuracy over the four grades at the current level cuts.

D6. Check that the 854 test can see the FB benefit:
    - Define the FB-like subset of the 854 set before scoring: AF boxes with fa_tile75 rank >= 0.67 and lum_r2post
      rank < 0.30 within the ISO band.
    - Report its size, its grade mix, and the AUC and pair accuracy of M0 and F1 on it.
    - If it has fewer than 15 non-sharp frames, the 854 test cannot see the FB effect. Say so, and let D4 and the
      round-6 / round-7 picks carry the FB question.

D7. Round-6 picks: agreement of F1 against M0 and against ungated RAW (the analyse6.py rule), pooled, ISO >= 6400 and
    the featureless stratum.

D8. Rescue labels (round 7, human):
    - all rescue candidates from the noedge pool, plus an equal random sample of non-rescued noedge frames at the same
      ISO, shown blind;
    - the user grades sharp / slight / soft / very soft;
    - metrics: the sharp share of rescued frames that reach the sharp level, and the AUC of the rescue p on all graded
      noedge frames.

Adoption rule (as briefed, made exact):
- On the 785 rows, F1 against M0: ISO >= 6400 paired AUC point >= -0.005 with CI lower >= -0.02, and pooled point
  >= -0.005;
- and an FB gain: FB sharp share paired against Ru with CI lower > 0 on the common reference, and the D4 tile AUC
  >= 0.85.

Kill criteria (stop the reading):
- univariate pooled AUC < 0.80 on the 854 set and univariate ISO >= 6400 AUC < 0.75;
- or F1 against M0 at ISO >= 6400 < -0.01 with the CI excluding 0;
- or FB sharp share not above Ru (CI includes 0) on both references and the D4 tile AUC < 0.80.

Rescue kill:
- rescued frames at the sharp level graded sharp by the user < 0.8;
- or the rescue fires on > 30 % of the noedge pool (it would be reading bokeh as edges).

## E. Prototype

`notes/eagle/proto/2026-10-10-raw-edge-input.py` (numpy, synthetic). Run it with
`.venv/bin/python -I notes/eagle/proto/2026-10-10-raw-edge-input.py`; it takes about 10 minutes.

- `edge_mask`: section A2 (per-plane z from the frame's noise model with m from the other plane, direction
  confirmation, opposed-count FDR, adaptive t, states).
- `cross_energy_maps`, `band_sums`, `calibration`, `solve`, `estimate_from_blocks`, `reading`: section B2.
- `old_mask_z`: the current mask's z, for the black-level demonstration (test 8).
- Tests 0-8 as quoted in B4 and A1.
- Real-data probes in `<scratch>/eagle/rawedge-input/` (`real_tiles.py`, `real_auc.py`, `real_854.py`) set the plane
  offsets from `rawfeat_cpp.plane_offsets` and take a and the Dark Strip variances from `rawdetail_v2.prepare`. No
  camera table is used.

## F. Predicted wins and losses

Wins:
- Thin sharp structure on a flat or blurred background at any ISO where C/sigma_n >= 4 (twigs on sky at ISO 12800 are
  often there). Flat areas are out of the band, and the type guard keeps lines from reading sharp when they are
  blurred.
- High-ISO frames generally: the probe AUC at ISO >= 6400 is 0.869 against fa_tile75 0.500.
- JPEG noedge frames with a real edge (the rescue).

Losses or risks:
- Mid ISO, where the JPEG edge is better (probe 0.773 against 0.850). The interaction must keep the JPEG weight there.
- Textured soft zones read sharper than steps of the same blur when p_hat is underestimated. Test 0 shows white
  texture at 0.73-2.61 for true 0.75-3.0, close to right, but real foliage is not white texture.
- Low-ISO soft zones: round 3 says v1 calls them sharp. This reading should not, but the probe has no low-ISO negatives.
- Mixed zones (sharp subject plus contrasty bokeh): the energy-weighted pooling includes the bokeh. Pooling stays
  linear (the record says nonlinear poolings lose).
- Pattern noise shared by the G1 and G2 rows (A2 risk). Clipped highlights (saturation rule). C-RAW at ISO >= 25600
  (wavelet quantisation may break plane independence; untested). Other bodies: a and b come from the frame, but the
  calibration table assumes the R5 Mark II OLPF only through the data. The table is optics-free; s is measured, so
  bodies differ only in their floor.

## G. What is derived, checked, cited or guessed

- Derived: the energy law E(sigma) = A (s^2 + sigma^2)^(-p) for step, line and texture; the p-free ratio; the
  mirror-null FDR argument; the conditional-independence argument for the selection coupling.
- Checked numerically (synthetic, prototype): type invariance (test 0); null behaviour ISO 100-25600 (test 1);
  recovery and precision (tests 2-5, `cnr.txt`); bokeh (test 6); selection coupling (`biascheck.txt`); the black-level
  error (test 8).
- Checked on real data: the empty mask on 16 noedge frames; z with and without black on 10; the fallback semantics in
  the sharplib source; the tile and AF-box probes (small samples, indicative).
- Cited: `rawcross_impl.inl` lines 194-278 (fallback and `eval_px`); `field/rawgate.py` lines 610-662
  (`detect_edge_mask`); round-6 and egc-fb numbers from their notes.
- Guessed or untuned: every constant in A2 and B2 (chosen before the real probes and not changed after them); L_r and
  SE_R; the rule-of-thumb sd; the rescue rate prediction.
