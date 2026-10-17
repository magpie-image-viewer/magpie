# C3 fit from pair data only (eagle, 2026-10-17)

Design for magpie. Not run on real data yet; the synthetic check is
`notes/eagle/proto/2026-10-17-c3-pairfit.py` (PROTOTYPE, not runtime code).

## 0. Decision and scope

- User decision, 2026-10-17 (verbatim): "Go with C3, skip the old 854 image set, drop its ratings entirely. Rely on the
  sharpness data that we got from the pair ratings as those are gonna be A LOT more reliable as they were taken in a very
  controlled env."
- C3 (spike `analysis-scripts/underrate/`, main 9f66e8b): in the merged Fusion form, `fa_p` is replaced by `es_n50` (RAW
  Box, diffraction-corrected) and `lum_r2post` by the scene-normalised RAW Detail C2. `fa_tile75`, `lum_z2_log10`, `x_E`,
  the noise term and the Ln interactions stay.
- Consequence: no number fitted on the 854 grades may enter the C3 constants. That covers the merged11 weights, the
  C3 spike coefficients, the C2 prior (-0.593 / 0.727 is the 854-set distribution) and the L1 limit of R1 (30 of its 96
  graded frames are 854 frames). merged11 stays only as the comparison arm V0 ("current main").

## 1. What the pair data can and cannot tell

### 1.1 Data (all labels are the user's own picks, **human**)

- H, high-ISO stacks: `magpie-data/pairs-hiiso-state4/picks.csv`. 1855 rows (940 L, 806 R, 72 T, 37 undo, 159 top-round),
  23 tripod focus sweeps of 30 frames, ISO 6400 / 12800 / 25600 / 51200, crop part `scene`. The spike scored 1108 decided
  frame-frame pairs on 575 frames of 21 stacks. The ISO repeats in a 4-cycle over the series (0: 12800, 1: 25600, 2: 51200,
  3: 6400, ...), so the 23 series are probably about 6 scenes, each at four ISOs (inferred from the file order; confirm by
  looking at the crops). Scenes, not series, are the independent units.
- P, field Pair Rating set: `pair-sets/rate-2026-10.json` (46 items) with `magpie-data/_scratch/pair-check/picks-5.csv`
  (2810 rows, 47 keys; pr3-pr6; item 2 re-rated under pr6). R1 fitted 38 bursts, 347 frames, about 1300 within-burst
  pairs. Exclusions from the set README: item 23 (skipped), 26 (unreliable), 1 (pr2 only); item 2 semi-unreliable (with /
  without, never in the limit fit); item 27 a sensitivity case; items 15 and 40 are AF-point / static-object picks (valid
  here). Merged inputs of these frames are cached in `magpie-data/_scratch/r1-weights/af`; the C3 inputs are not.
- N, new stacks the user is about to rate (today's card: stacks, pulls, wiggles around static subjects).
- Checks only (never fitted): burst R52_0012..0024 ordinal labels (`notes/2026-10-17-burst-r52-0012-user-labels.md`),
  and the near-miss user grades (`analysis-scripts/testsets/noise_bands.json`, `user_grade`, 2026-10-12 session, 215
  frames; separate from the 854 set; magpie should confirm with the user that these stay allowed).

### 1.2 What each pair quantity is

- A pick says which of two crops of the same burst looks sharper. A Bradley-Terry fit with Davidson ties (field/pairs.py
  `fit_bt`, NU 1, PRIOR_SD 5) gives strengths t.
- The anchors are the base crop blurred by known discs (1.0-6.0 px below ISO 3200, 1.5-8.5 px from it), with the lost
  noise put back. Their line t = c0 - c1 log2 hypot(D_anchor, D0) puts frames on a px scale:
  u = log2 D = (c0 - t) / c1, with se from the delta method (`anchor_scale_d0`, `log2d_of`).
- The calibration pairs (base against 4.2 and 6 px, base must win 3 of 4) are a quality gate on the burst. They do not
  give an absolute level.
- D0 is the base crop's own blur on that scale. It is weakly identified (posterior sd 0.55-1.13 log2, R1), sits near
  1.43 px at every aperture (Airy disc 1.51 px at f/7.1, 2.37 px at f/10), so it is mostly the user's perceptual / display
  floor, not optics. The pair scale is therefore "perceived blur, disc-equivalent px", and so is every limit fitted on it.
- `grade_probs(u, se, limits, airy=0)`: the grade probabilities of a frame; airy stays 0 (R1: the scale is relative to the
  base, and D0 does not track the Airy disc).

### 1.3 Identification (derived; points 2 and 3 checked on synthetic data)

1. Within-burst pairs identify the weights of features that vary inside a burst, up to one common scale. They do not
   identify anything constant inside a burst: the bias, the noise main effect w_N Ln (Ln is nearly constant inside a
   burst), and any scene-dependent offset of a feature.
2. That last point is the core issue for C3. The C2 scene normalisation removes a burst-constant offset (the scene's
   spectral slope beta). Inside a static stack beta is fixed, so C2 and lum_r2post differ only by a constant there, and
   the pair likelihood cannot tell them apart. Synthetic check: a raw detail feature (scene offset sd 0.9 z) and its
   scene-normalised twin (sd 0.25 z) got within-burst weights +1.01 and +0.89. Only the between-burst calibration sees
   the difference: the burst-offset sd omega was 0.40 log2 with the raw feature alone and 0.00 with the normalised one.
   So the C2 benefit must be tested on absolute (between-burst) calibration, not on pair accuracy.
3. The absolute level (intercept) needs bursts whose base frame is at a known blur. A through-focus stack crosses focus,
   so its sharpest frame is at the lens and sensor floor for that aperture: that is the sensor anchor the standing rule
   asks for. A field burst's base may itself be soft. Synthetic check: stage-0 u was lenient by -0.36 log2 (median) on
   field bursts with soft bases, and the intercept fitted on field bursts read -0.20 log2 (13 % in px) too sharp; on
   stacks it read +0.09 log2 (slightly strict).

### 1.4 Absolute anchors available

- Known disc anchors: give the px scale (c1) per burst, and D0 only weakly.
- The sharpest frame of a through-focus stack: the floor anchor (H, and N where the sweep crosses focus).
- Diffraction (Airy diameter 2.44 lambda N / pitch): not used for the intercept, because D0 does not track it (R1). The
  inputs keep the Diffraction Correction. A floor-anchored stack carries its aperture's floor by construction. If N
  includes the same scene at two f-numbers, stage B can test a log2 Airy covariate (R1 predicts no effect).
- Human absolute grades without the 854 set: near-miss grades only. My refit of R1's limit model on them (probit, s 0,
  `frames_u.csv`, burst bootstrap 300): L1 = 3.23 px [2.79, 3.69], 60 frames, 7 bursts, 43 sharp. All 90 frames (R1
  rows): 3.03 [2.72, 3.63] (reproduces R1's 3.02). The 30 854-set frames alone: 2.81 [2.38, 5.03]. L2 cannot be refit
  without the 854 frames (3 soft grades left).

## 2. Approaches considered

### A. Pairwise logistic on feature differences, then a calibration stage (recommended)

- Stage A: P(i sharper than j) from the score difference eta_i - eta_j (Davidson ties), eta = sum_k (w_k + w'_k Ln) z_k,
  no bias, no w_N. Fitted on all decided frame-frame picks of H, P and N.
- Stage B: on floor-anchored stacks only, regress the stage-0 u on eta with a burst random offset; this gives the intercept,
  the noise main effect, the scale from logit to px, and the predictive sd.
- Wins: uses every human pair directly; needs no px scale for the weights (bursts without c1 >= 2 still count); the
  intercept comes from the only data that is sensor-anchored.
- Failure modes: per-burst differences in the user's discrimination (dark crops, c1 0.09-0.42 W75 in R1) make one common
  scale mis-specified (attenuation, not bias, of the direction); stage B rests on few independent scenes (H is about 6).

### B. Regression of the per-frame px estimates on the features

- u_i = mu + delta_burst + beta x_i + eps, eps ~ N(0, se_i^2 + tau^2), on all bursts with c1 >= 2.
- Wins: one model gives the Blur Estimate directly.
- Failure modes: the se of frames at or below the base is 0.8-6 log2 (they drop out, and they are the sharp end); c1
  errors stretch u inside a burst (attenuate beta); frames beyond the 8.5 px anchor are extrapolations (R1 item 2: 44-69
  px); and with all bursts in, the intercept inherits the soft-base bias of 1.3.
- Use: as the cross-check of A's direction (cosine of the two weight vectors, and the same LOSO tables).

### C. One-stage joint likelihood

- Picks of frames and anchors in one likelihood: frame strengths -c1_g (mu + delta_g + beta x_i + e_i) with per-burst c1,
  D0, and frame residuals e_i.
- The most efficient in principle. It is a mixed model with nuisance per burst, so it needs a Laplace approximation or
  sampling. That is too heavy for numpy in a spike.
- Use: only if A and B disagree.

Pick: A, with B as the cross-check.

## 3. Procedure (steps for the spike)

### Step 1. Data tables (sparrow)

1. Replay the picks as the runtime does (`Manager._replay`: TRUSTED versions, undo rows, motion marks, rerate rows). For
   each burst, run the runtime stage-0 fit, and write a frame table: group (P burst, H/N scene), burst, frame, u, se,
   c1, D0 posterior, motion mark, crop part and crop origin.
2. Write a pair table: every frame-frame judgement (repeats kept), the outcome L / R / T, and the top-round flag. Frame
   vs anchor rows stay in stage 0 only, because the anchors have no features.
3. Write a feature table per frame, measured on the runtime region:
   - P: the AF box (or the Subject Fusion zone of a multi-point frame), as `rawgate.features` computes it.
   - H and N: the judged crop square as a user box (the target ROI rule: the runtime rates the user's box).
   - Columns: `rb_es_n50` with `diffraction.es_fix`, `fa_tile75`, `lum_z2_log10`, `x_E`, `rb_sn`, the ten radial cross-power
     bin sums x_i and cell counts n_i (`ulib.bins10`), the noise slope a, n_eff, pitch, the RGD term 2.19 x_rel and the
     Band Ladder term (both as runtime).
   - Sensitivity run: the features on the judged crop window for P.
   - Drop and count: frames with no fa_tile75 (No-Edge Rule, no p) and motion-marked frames.
4. Unlabelled pool for the standardisation constants: every CR3 of park1, park30sep and cam0929-card1 in the runtime
   caches, minus the 854-set files (so that set is skipped completely).

### Step 2. Constants that need no labels

1. s0 = median rb_sn of the ISO 1600 frames of the pool (it only centres Ln; merged11 used the labelled ISO 1600 frames).
2. lo, hi = p2, p98 of Ln over the fit frames of H, P and N. H reaches ISO 51200, so hi rises and the Noise Ceiling
   s0 * 2^hi moves. Report the new value.
3. median, mu, sd of each input over the pool (medians impute missing inputs at runtime).
4. C2 slope bins, chosen without picks, on the floor-anchored stacks (beta is constant in a static scene):
   - candidates: bins (0, 1); bins (1, 2); a weighted least-squares slope over bins 1-3;
   - for each, measure the share of frames pinned at the clip (0.5, 5) and the within-stack sd of beta over frames
     with u <= log2 4. Also measure the within-stack slope of beta on u (blur leaking into the slope bins).
   - Rule: take the smallest within-stack sd among the candidates with pinned share < 5 %. Pick-based LOSO accuracy is
     reported for all three only as a confirmation.
   - Expected: bins (1, 2). Bin 0 pinned beta at 5.0 on 9 of 13 burst frames (window leakage). Derived: at D 4 px the disc
     OTF lowers bin 2 against bin 1 by 0.04 log10 in power, so beta reads about +0.2 high at that blur and close to
     nothing at the sharp end.
5. C2 variance: multiply the spike's v by KAPPA^2 = 1.94^2 = 3.76. This is the Hann cell correlation of a band sum,
   derived and checked in KNOWLEDGE 5ac; the spike's z values are 1.94x too large, as RAW Detail's are.
6. C2 prior, empirical Bayes on the pool: m = median r2c; tau_C2^2 = max((1.4826 MAD r2c)^2 - median(3.76 v), 0.05)
   (the spread of the true r2c, with the measurement noise taken out). No labels are used.

### Step 3. Stage A, the weights (pairwise)

- Columns of a frame: X = [z_1..z_5, z_1 Ln .. z_5 Ln], with z = clip((x - mu) / sd, -6, 6) and the runtime's input
  order es_n50, fa_tile75, C2, lum_z2_log10, x_E. That is 10 parameters.
- Offset of a frame: o = RGD term + Band Ladder term, as the runtime adds them. They are fixed, not refitted.
- Likelihood per judgement (i, j): Davidson with nu 1 on s = o + X w:
  P(i) = e^{s_i} / (e^{s_i} + e^{s_j} + nu e^{(s_i + s_j)/2}), and the same for j and for a tie.
- Ridge: lambda |w|^2 / 2, centred at 0. Do not centre it on the merged11 or C3-spike weights, because both are 854 fits.
  Choose lambda in {1, 3, 10, 30, 100} by the leave-one-group-out log-likelihood, nested inside each outer fold.
- Folds: leave one group out. A group is a P burst, an H scene or an N scene.
- Rows: all ISO. The ISO >= 1600 rule of the 854 fits existed because the ISO < 1600 frames were all graded sharp; pairs do
  not have that problem.
- Exclusions and sensitivity cases as in 1.1. Also run with each pair weighted by its burst's c1, to show what the
  per-burst discrimination does.
- Report the weights with group-bootstrap CIs (2000 draws, stratified by source P / H / N).

### Step 4. Stage B, the calibration (floor-anchored stacks only)

- Stacks: H, and N stacks that cross focus (the minimum of u lies inside the stack, with at least 2 frames on each side).
- Frames: se <= 1.0 log2. A u above log2 8.5 is treated as censored ("at least 8.5 px", Tobit term) or, in the simple
  version, dropped.
- Model: u = mu + b eta + g Ln + delta_group + eps, with eps ~ N(0, se^2 + tau^2) and delta ~ N(0, omega^2). Profile
  maximum likelihood over (tau, omega), and GLS for (mu, b, g). The prototype has `fit_calibration`.
- The Fusion p is P(D < L1 | x) = sigmoid(k (log2 L1 - u_hat)), with k = pi / (sqrt(3) sigma_pred) and
  sigma_pred^2 = tau^2 + omega^2. In the runtime's merged form this is:
  - bias = k (log2 L1 - mu);
  - w_N = -k g;
  - w_k = -k b w_A,k, and w'_k = -k b w'_A,k.
  - The Blur Estimate shown in the viewer is u_hat = log2 L1 - logit / k, in px.
- A strictness change is then an L1 change in px, which moves the bias only. Suggested presets: strict 2.5 px, default
  3.0 px, lenient 3.5 px.

### Step 5. Levels

- Keep the shipped cuts 0.82 (Sharp) and 0.45 (Probably sharp); below them is Not sure. On a calibrated p they mean
  "82 % sure that D < L1" and "about even".
- Show each cut in px: D_hat <= L1 2^(-logit(0.82) / k) for Sharp and D_hat <= L1 2^(-logit(0.45) / k) for Probably
  sharp. In the synthetic run that is 2.44 px and 3.08 px for L1 3.0 px.
- The default L1 is 3.0 px on the pair scale. It lies inside the near-miss refit's CI (3.23 [2.79, 3.69]), below its
  point estimate (the user leans strict), and matches the 3.1 px boundary of the pr5 check. An extra disc of
  sqrt(3.0^2 - 1.43^2) = 2.6 px beyond the base corresponds to it.
- L2 for checks is 2 L1 = 6 px, the Blur Scale ratio (an assumption: no soft grades remain to fit it).

### Step 6. Prototype pseudocode (numpy; the full version is the prototype file)

```python
# stage A: weights from decided frame-frame picks (ties: Davidson in the real fit; the prototype drops them)
X = np.hstack([Z, Z * Ln[:, None]])                 # per frame, standardised inputs and their Ln interactions
dX = X[i_idx] - X[j_idx]                            # one row per judgement, i the left crop
y = (pick == 'L').astype(float)                     # ties handled by the Davidson term in the real fit
w = np.zeros(dX.shape[1])
for _ in range(50):                                 # ridge logistic, no intercept, Newton steps
    p = 1 / (1 + np.exp(-(off[i_idx] - off[j_idx] + dX @ w)))
    g = dX.T @ (y - p) - lam * w
    H = -(dX.T * (p * (1 - p))) @ dX - lam * np.eye(len(w))
    w -= np.linalg.solve(H, g)

# stage B: calibration on floor-anchored stacks; u, se from the runtime pair fit
eta = X_stack @ w
cal = fit_calibration(u, se, eta, Ln, group)        # mu, b, g, tau, omega (profile ML + GLS)
k = np.pi / (np.sqrt(3) * np.hypot(cal['tau'], cal['omega']))
MAIN_bias = k * (np.log2(L1) - cal['mu'])
MAIN_w_noise = -k * cal['g']
MAIN_w = -k * cal['b'] * w                          # first 5: w_k, last 5: w'_k (Ln interactions)
```

## 4. Acceptance and kill rules (pair data only)

Arms on the same pairs:
- V0 is the shipped runtime score: the merged11y main logit plus the RGD and Band Ladder terms, frozen.
- C3 is refitted inside every outer fold: stage A, stage B, the bins rule and lambda.
- C1a (es_n50 swap only, lum_r2post kept) is refitted the same way. It is the fallback when C2 fails K3b.
- Also report the main logit alone (the spike's number: V0 0.500 on H), but rule on the full score.

CIs come from a group bootstrap (2000 draws, stratified by source, seed fixed) of the paired difference. Accuracy is on
decided pairs, with ties and the top round reported separately.

- K1 (ranking, pooled): kill when the CI upper bound of C3 - V0 pair accuracy is below 0.
- K2 (bands): kill when the point difference is below -0.01 on P ISO >= 6400 (this protects the high-ISO RAW
  advantage). Kill when it is below -0.02 on any other band with 5 or more groups: P ISO < 1600, P 1600-5000, H, N.
- K3 (absolute, the reason for C2), on the floor-anchored stacks, out of fold:
  - a. Pooled AUC of p for [u < log2 L1] over frames with se <= 0.7. Kill when the CI upper bound of C3 - V0 is below 0.
  - b. Stage-B omega of C3 must be below omega of C1a. If not, the scene normalisation buys nothing absolute: drop C2
    and take C1a.
- K4 (levels, out of fold on the stacks): Sharp-level purity (share with u < log2 L1) of at least 0.90 at cut 0.82, and
  no Sharp frame with u > log2 (2 L1). A fail means the calibration is wrong: kill, do not retune.
- K5 (burst R52_0012..0024, the user's ordinal labels, never fitted): kill when pair order on the 47 ordered pairs is
  below 0.80, when any of 12-14 is not below all of 15-24, or when R52_0016 is below Probably sharp. Target: order
  >= 0.90, and 16 and 17 above 15 and 18-24. Do not require 16 to be Sharp, because the sensor-anchored rule may say
  Probably sharp (5ac: 16-17 sit between sharp and slight on an absolute scale, RF 2x extender inferred).
- Ship when K1-K5 all pass and the pooled point difference is at least 0.
- Sanity checks:
  - Shuffling the frame order inside each burst gives 0.50 within its CI.
  - V0's main logit reproduces the spike (H 0.500).
  - Approaches A and B agree in direction (cosine >= 0.9).
- Report item 2, item 27 and the c1-weighted run as sensitivity cases. Report the top round separately (159 pairs on H;
  the Band Ladder cap ties 153 of them).

## 5. How many new stacks

- Ranking (K1/K2): per-group sd of the paired accuracy difference is about 0.10 (H spike: C3 - V0 +0.060 [+0.021,
  +0.107] over 21 stacks) to 0.14 (R1 on P: half-width 0.044 at 38 bursts).
  - H plus P is already about 44-59 groups, enough for a "no loss" rule (CI half-width about 0.03).
  - Proving a +0.02 gain would take about 140 groups. So do not wait for that; the rules above are no-loss rules.
- Absolute calibration (K3, K4, the intercept and the noise main effect): this is the binding constraint.
  - The SE of the intercept is about omega / sqrt(number of scenes). With omega about 0.35-0.45 log2 (the synthetic
    value is 0.35, R1's tau is 0.47), staying under the user's discrimination step of about 0.14 log2 needs about 10
    or more independent scenes per noise region.
  - H gives about 6 scenes, all at ISO >= 6400. Below ISO 6400 nothing is floor-anchored now.
- Recommendation to the user:
  - Minimum: 12 new stacks.
  - Target: 20 new stacks, each a different scene (a new scene is worth more than a repeat at another ISO).
  - About 8-10 at ISO <= 1250 and 8-10 at ISO 1600-5000.
  - At least a third outline-dominated (a smooth subject edge on a plain background, the case that broke C3: beta 3-4), at
    least a third textured (feathers, fur, foliage).
- Each stack:
  - 12-15 frames that pass through focus, with at least 3 frames on each side of the best, fine steps near focus and the
    far end at about 6-8 px of blur.
  - About 10 judgements per frame at about 3 s per pick: about 6 min per stack, so 20 stacks take about 2 h.
- Cheap extra: one absolute grade (sharp / slight / soft) for the best, a middle and the worst frame of each stack, about
  10 s per stack. These are human absolute grades that replace the 854 grades for the L1 / L2 limits.
- Interim look after 12 stacks: run Steps 1-5 and report K1-K5. The rules stay as written; no retuning between looks.

## 6. Version bumps for the runtime change

- `field/merged.py` `MODEL_V` merged11y -> merged12. The change covers:
  - new inputs and weights, bias, s0 / lo / hi, and so the Noise Ceiling;
  - the L1 parameter, and the Blur Estimate px display, which is new: R1's mapping was research only, and no runtime
    code shows a Blur Estimate today;
  - the LEVELS comment.
  - `GROUP` and `field/fusion_user.py` key the user overlay by input name (`fa_p`, `lum_r2post`), so the new names need
    entries, and a stored WSet with per-input multipliers needs a migration rule.
- `af_field.py` `CACHE_V` c15 -> c16 and `field/rawgate.py` `GATE_V` g15 -> g16. C2 needs the low radial bin sums (bins
  0-2: x and n). The row stores only `raw_sums` (13 numbers: S_B2, S_REF, n_B2, n_REF, w2, 4 means, 4 strip variances),
  so a new stored column is needed and old rows must be measured again. `rb_es_n50` is already stored, so it needs no
  bump.
- No change: `regdetail.RGD_V`, `bandladder.BL_V` (both terms are kept as offsets), and `pairs.VERSION` (no crop, anchor
  or fit change).
- Docs: `docs/viewer/ALGORITHMS.md` (rows for the RAW Detail change, the Blur Estimate as *(proposed)* until approved, and
  the Fusion Score inputs) and `docs/viewer/FOCUS-MODEL.md`.

## 7. Synthetic check (prototype output, seed 20261017)

60 bursts (30 through-focus stacks, 30 field bursts, some with a soft base), 12 frames each, user c1 5 per log2,
perceptual floor 1.3 px, 4 features (edge, raw detail with large scene offsets, scene-normalised detail, weak):

- Stage 0, u - true (log2):
  - stacks +0.10, and -0.25 within 0.5 log2 of the base;
  - field bursts -0.36: the soft bases are not resolved.
- Stage A, on 2335 decided pairs:
  - cosine with the oracle within-burst direction 0.976;
  - LOBO pair accuracy 0.820, against 0.770 for raw detail alone and 0.884 for the true u (ceiling).
- Stage B:
  - on stacks: mean(u_hat - u) +0.090 log2, omega 0.35;
  - on field bursts: -0.197 log2.
- Scene offsets: omega 0.40 with the raw detail feature alone, 0.00 with the normalised one; the within-burst weights
  were +1.01 and +0.89.
- Levels on 400 fresh bursts, L1 3.0 px:
  - Sharp purity 0.907, reach 0.224 (the reach depends on the assumed feature noise and is not a prediction);
  - Probably-sharp purity 0.740;
  - 0 Sharp frames at D >= 6 px.

The cut px shown are 2.44 and 3.08 px.

## 8. Status of the claims

- Derived: the identification points (1.3); the merged-form mapping (Step 4); the bin-2 OTF loss; the stack counts
  (assumed omega).
- Checked numerically (synthetic data): 1.3 points 2 and 3, and section 7.
- Measured (**human** grades): the near-miss L1 refit.
- Cited:
  - the Hann factor 1.94 (KNOWLEDGE 5ac);
  - D0 behaviour (R1, `notes/2026-10-14-r1-weights-final.md`);
  - the spike numbers (`sparrow-scratch/underrate/results.md`).
- Inferred: H is about 6 scenes (from the ISO cycle in the file order).
- Guessed: omega for real data.
