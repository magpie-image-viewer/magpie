# Review: Gemini round-4 answers on high-ISO ranking (eagle, 2026-10-15)

Inputs:
- Brief: `notes/eagle/2026-10-14-gemini-high-iso-brief-4.md`.
- Answers: `notes/eagle/2026-10-14-gemini-high-iso-answers-4.md` (Gemini output, not the user).
- Data package: `<workspace>/scratch/gemini-data/`. Aperture record: `notes/eagle/2026-10-15-aperture-ab.md`
  (KNOWLEDGE 5y).

Label sources:
- **human**: set P, the user's Pair Rating picks as the pair scale u (D8).
- **physical (agent-made)**: the ladder stacks, the cap-on and lit-flat aperture sessions (no labels at all).

The 690 new frames are rated by another agent; anything touching them is design only here.

Check scripts (PROTOTYPE, `notes/eagle/proto/`, run from the data package folder or the repository root):
- `2026-10-15-gemini4-kernel.py`: the 3x3 kernel, analytic detrended ACF, D1 and D2 moments.
- `2026-10-15-gemini4-concordance.py`: the label-free tile-concordance strata on P.
- `2026-10-15-gemini4-dwtgain.py`: 5/3 subband analysis and synthesis variance gains, test of the propagation formula.
- `2026-10-15-gemini4-combmodel.py`: which digital-gain pipeline gives the measured histogram comb.

## 1. Bottom line

- Round 4 is shorter and more careful with its own arithmetic: the kernel's lag-1, diagonal and PSD moments reproduce
  exactly, and the error-budget table is internally consistent (its strata sum to its totals).
- Useful and new:
  - The label-free tile concordance C(k, l). It is a real, label-free difficulty indicator on P, but with our numbers,
    not Gemini's (section 3.2): consensus pairs read 0.90, split pairs 0.59, and the tile median's whole P gain lives
    in the split pairs.
  - The 3x3 kernel fit with the detrend modelled: lag-1 and PSD of the 51200 shape are matched by a kernel with true
    lag-1 +0.034 / +0.033 and diagonal +0.020.
- Wrong or unreproduced:
  - The error-budget numbers (strata counts 255 / 48 / 55 / 9 vs measured 161 / 142 / 19 / 45; tmed total 0.763 vs
    0.770).
  - The kernel's lag-2 "matches" are the observed values copied in; the kernel itself predicts -0.007, not -0.004 /
    -0.006. "Support strictly 3x3" is contradicted.
  - The read-noise anisotropy "at all ISOs" plus an isotropic 51200 filter: contradicted by D2 and by D1's own x > y.
  - The CRX synthesis gains (0.71875 / 0.4444 vs 0.27 / 0.13) and the propagation formula (gives 1.27 on white noise,
    not 1).
  - The comb prediction at ISO 6400 (U = 2): refuted by data we already had (U = 4 at 6400).
  - PRNU as the cause of the a(m) rise: our a is from frame pairs, which cancel PRNU.
  - The electronic-shutter bandwidth argument: internally inconsistent.
- Not answered: the brief asked to check the comb form against a plain gain model with rounding, in code. Gemini
  restated our formula. We ran the check (section 3.4): a plain gain on 14-bit codes is contradicted; a gain applied at
  1/U-code precision and then rounded reproduces the measured comb.
- Owed to Gemini: brief 4 (problem 6) said continuous drive explains the ladder's 1.9x EFC read variance. That is
  refuted (session 4); the cause is Dual Pixel RAW. Brief 5 carries the correction.

## 2. Verdicts

### Settled items (Gemini's section 1)
- Popowicz, K-frame bound (Var x 1.37 from the per-frame gain), salient crop: conceded. ALREADY KNOWN (5w).
- Detrend bias: -0.0066 (lag-1) and -0.0065 (diagonal (1,1)) on white noise. CORRECT (analytic, 512^2 grid: -0.0066 /
  -0.0065).
- Octave-0 attenuation 0.97-0.98 (25600), 0.88 (51200): ALREADY KNOWN (5x, our numbers).

### Problem 1: tile median vs ladders
- 1.1 "Ladder chart covers about 4 central tiles; 12 flat tiles outvote them": consistent with our measured mechanism
  (5x: floored flat tiles have r ≈ 0 and pull the median to 0). The 4 / 12 split is UNVERIFIED.
- 1.1 "Informative-only median collapses on P because subject plumage has T <= 0.3 and only background branches stay":
  plausible, UNVERIFIED (no subject flags in D8). What D8 does show (P >= 6400, 15 bursts):
  - Four ISO 12800 bursts have 0-3 informative tiles (burst-median T > 0.3); there the informative variant falls back to
    the whole crop. Those bursts carry 72 pairs and only 1.5 net pairs of the tile median's gain.
  - The tile median's net gain is 17.5 of 367 pairs (+0.048). Bursts 18 and 39 (16 and 11 informative tiles) carry 10
    of the 17.5. The gain is spread thin and leans on two bursts; it is not a low-detail-burst effect.
- 1.2 subject-mask tile pooling: this is our own review-3 test design (3.1). ALREADY KNOWN. Gemini reports no P accuracy
  for it and no plan against tuning on P, both asked for. The breakdown claim (50 % for a median) is textbook.

### Problem 2: noise shape at 6400-51200
- 2.2 the 3x3 kernel (c_x 0.01519, c_y 0.01459, d 0.00899, c_0 0.90449, sum 1.000000):
  - Detrended moments: lag-1 x 0.0265, y 0.0252, diagonal 0.0127, PSD ratio 0.8250. REPRODUCED exactly.
  - True moments: 0.0342 / 0.0329 / 0.0204, lag-2 0.0005. REPRODUCED.
  - "Detrended lag2_x -0.0041 and lag2_diag -0.0056, matching D1": WRONG. The kernel predicts -0.0071 (lag-2 x) and
    -0.0070 ((2,2)). The quoted values are D1's observations.
  - D1 at 51200 lossless reads lag-2 [0,+2] -0.0041 and [+2,0] -0.0006, so the measured lag-2 sits 0.003-0.0065 above
    the kernel's prediction. "Support strictly 3x3" is CONTRADICTED: there is positive correlation at lag 2, stronger
    vertically. (Caveat: the analytic detrend is on an infinite grid; D1 uses 384-416 px windows. The white-noise lag-2
    bias in a finite window is the same within about 0.001 in our earlier 384^2 draw.)
- 2.1 read-noise anisotropy "rho_y 0.020, rho_x 0.000 at all ISOs" from D2:
  - Holds for the R5 Mark II C-RAW strips at 6400-12800 (G1 lag-1 y 0.013-0.021, x -0.003-+0.002) and roughly at
    20000-25600 (y 0.012-0.022, x 0.001-0.016).
  - Weak or mixed in the only lossless R5 Mark II strip at high gain (ISO 5000: G1 y 0.010, G2 0.003).
  - Absent in the R1 51200 lossless strip (G1 x -0.003, y -0.002). That is a different body; no R5 Mark II lossless
    51200 strip is in D2.
  - So "all ISOs" is UNVERIFIED, and the C-RAW coding of the strip is a confound Gemini does not discuss.
  - The +0.007 detrend correction was taken from a square window; the strip is 1024 x 121 (R1 56), so its bias differs
    (not computed).
- The sum model (read anisotropy y > x plus an isotropic filter at 51200) predicts y > x at 51200. D1 at 51200 lossless
  reads x 0.0262 > y 0.0249 (per-frame medians 0.0255 / 0.0251). CONTRADICTED by its own fitting target.
- Not done: the read-noise spectrum plus shot-noise spectrum fit the brief asked for.

### Problem 3: per-ISO octave calibration for Band Ladder
- alpha_0 = 0.99 / 0.97 / 0.88: ALREADY KNOWN (our 5x numbers).
- Offline library "30 defocused frames or flat darks per ISO": plausible. Darks carry read noise only; the octave shape
  of a read + shot mix need not equal the dark shape (the 51200 filter acts on the image noise; the strip anisotropy is
  not in the image noise at 6400-25600 C-RAW, D1 x ≈ y ≈ 0). Darks are UNVERIFIED as a substitute; defocused lit frames
  are the safer library.
- Online fallback: pick the 3 frames with the lowest JPEG `box_std`. Not circular with the fine octaves (another
  reading picks them). Risks: low `box_std` also means the subject left the box (fine for noise) or a small defocus
  (residual signal in octaves 1-2 inflates the noise estimate and increases flooring). Plausible, UNTESTED. Kill test
  in section 4.
- "EXIF focus distance discrepancy" as a selector: the R5 Mark II focus distance is coarse; UNVERIFIED.

### Problem 4: C-RAW quantiser
- 4.1 analysis gains HL / LH 1.078, HH 2.25: CORRECT (L0, measured 1.088 / 1.064 / 2.269 on one 512^2 draw).
- 4.1 synthesis gains HL / LH 0.71875, HH 0.4444: WRONG. Measured per-pixel variance from unit iid errors in one L0
  subband: HL 0.272, LH 0.270, HH 0.130; analytically (0.71875 / 2)(1.5 / 2) = 0.2695 and (0.71875 / 2)^2 = 0.1292.
  0.71875 is the 1-D low-pass analysis gain, not a synthesis gain.
- 4.1 the propagation formula Var_pixel = sum_b g_b Var(c_hat_b): WRONG. The 5/3 transform is biorthogonal, not
  orthogonal, so subband coefficients of white noise are correlated. With the measured gains the formula gives 1.269 on
  unquantised white noise instead of 1.
  - It only holds for errors that are independent of each other and of the coefficients. A dead-zone error is not:
    inside the dead zone e = -c.
  - Workable alternative: a Monte Carlo table kappa(sigma / Q_0, sigma / Q_1, sigma / Q_2; w): Gaussian noise of the
    tile's sigma through the 3-level transform, quantised with the tile's per-level steps and dead zone w, inverse,
    variance ratio. Cheap, exact for the model, and it handles the cross terms.
- 4.2 fitting w on dark flat tiles against the QP map: sound in outline (w a single encoder constant, per-block steps
  from `qpTable`). Use the Monte Carlo table above for Var_pred. No kill test given; one in section 4.

### Problem 5: label-free error budget (P, **human**, ISO >= 6400, 367 pairs, 15 bursts)
- The definition C(k, l) = max(share of tiles with r_k > r_l, share with r_l > r_k) is label-free. NEW+USEFUL.
- The table: NOT REPRODUCED. Measured with the same definition (C >= 0.75 consensus; |du| >= 0.5 clear):

| stratum | n | share | full | tmed |
|---|---|---|---|---|
| clear & consensus | 161 | 0.439 | 0.901 | 0.913 |
| clear & split | 142 | 0.387 | 0.592 | 0.669 |
| close & consensus | 19 | 0.052 | 0.789 | 0.789 |
| close & split | 45 | 0.123 | 0.467 | 0.567 |
| total | 367 | 1 | 0.722 | 0.770 |

  - Gemini: 255 / 48 / 55 / 9 pairs, tmed total 0.763. Only the |du| split (64 close pairs, full 0.562) matches.
  - With ties removed from the vote (C over tiles that differ) the picture is the same (175 / 128 / 22 / 42).
- What the real numbers say:
  - Tile concordance is a strong label-free difficulty indicator: 0.90 vs 0.59 for the whole-crop reading on clear
    pairs.
  - The tile median's gain sits in split pairs: clear & split +0.077 [+0.032, +0.125], all split +0.083 [+0.031,
    +0.134], clear & consensus +0.012 [+0.000, +0.039] (burst bootstrap, 2000).
  - "Clear pairs reach 79 % in every stratum" and "17.5 % of pairs are a human perception barrier" do not follow. Close
    pairs with tile consensus read 0.79 (n 19); close and split read 0.47-0.57.
  - "0.3 log2 D at 75 %" as the user's discrimination step: UNSOURCED. The user's step is unmeasured (KNOWLEDGE 6).

### Problem 6: the f-number gain
- 6.1 mechanism "digital gain compensating pixel vignetting (microlens angular loss)": plausible, the same as the
  DxOMark "F-stop blues" reading we cited in review 3. No source given here. UNVERIFIED.
- 6.1 U = 4 at 12800 and 5 at 51200 "from an ISO-dependent digital push": a restatement of our fit, no mechanism.
- 6.1 comb values at 12800 (0.3269 / 0.1930 / 0.1382 vs measured 0.3332 / 0.1968 / 0.1413): these use g = sqrt(b
  ratio) in our own formula, so they are a consistency check of our fit, not a prediction.
- 6.1 prediction ISO 6400 lossless, U = 2: f/2 0.0965, f/1.4 0.1635. REFUTED by data in our record: session 3 set 2
  (lossless, ISO 6400, ring-set) reads f/1.4 0.3329-0.3330 and f/2 0.1969, the 12800 values, U = 4. EF 6400 b ratios
  also equal RF 12800 within 0.5 % (session 1).
- 6.1 prediction ISO 25600 lossless "= 12800": untested (C-RAW only). Note the C-RAW b ratio at 25600 is 0.96-0.98 of
  12800 in ln (f/1.4 1.179). If delta_N stays 0.333, that b ratio implies U ≈ 4.2, not an integer. A lossless 25600
  comb would decide.
- 6.2 colour R > G > B from absorption depth: physics roughly right (absorption length in silicon about 0.4, 1.5 and
  3.5 um at 450, 550 and 650 nm; textbook). The link to the per-channel gain is inferred: the camera applies a gain per
  channel; why its table is R > G > B is a design choice we cannot see. Alternative: optical crosstalk at steep angles
  (also wavelength-ordered). UNVERIFIED, not separable with dark frames.
- 6.3 PRNU explains the +2 % a rise per doubling of m: WRONG for our measurement. Our a comes from the difference of
  two consecutive frames (pair photon transfer), which cancels fixed-pattern PRNU. The arithmetic (sigma_PRNU about 2 %
  gives +2 %) is right for a single-frame variance, not for ours.
  - Candidates that survive frame differencing: a mild nonlinearity of the response or of a digital lookup (variance
    scales with the local slope squared); a b over-subtraction (a_est = a - Δb / m rises with m; it needs Δb about 28 %
    of b at 6400, unlikely); a signal-dependent digital step (the open 0.12 cycles-per-code comb in lit frames).
- 6.4 electronic shutter 1.66-1.68x from bandwidth: WRONG as a derivation. It says the line time falls about 3x, then
  scales the bandwidth by 1.67 to match the data. On its own premise a 3x shorter settling time needs about 3x the
  bandwidth and gives about 3x thermal variance. The line times are unsourced.
  - Relevant and sourced second-hand: Canon's spec for the original R5 lists 12-bit A/D in electronic shutter vs 14-bit
    with mechanical or EFC (forum quoting the spec sheet). Bit depth alone adds only Q^2/12 (about 1.3 DN^2 for a 4-DN
    step), far below the 2700 DN^2 difference at 12800. A different, faster ADC configuration (fewer samples per
    conversion) is a better candidate. Inferred.
  - For R5 Mark II we found no primary source on its electronic-shutter bit depth.
- Drive mode: Gemini did not address it. Our own brief was wrong there (section 1).

### Could not verify / Files used
- Its "could not verify" list (DIGIC registers, ADC schematic) is honest.
- "Files used" lists D2 and `crx.cpp`, but the synthesis gains do not match the LeGall 5/3 filters in that code.

## 3. Tests and what they say

### 3.1 Kernel moments (`2026-10-15-gemini4-kernel.py`)
- Analytic, 512^2 grid, detrend 1 - exp(-2 pi^2 36 f^2):
  - Kernel, detrended: x1 0.0265, y1 0.0252, d1 0.0127, x2 -0.0071, (2,2) -0.0070, PSD 0.8250.
  - Kernel, true: 0.0342 / 0.0329 / 0.0204 / 0.0005 / 0.0001, PSD 0.8243.
  - White noise, detrended: -0.0066 / -0.0066 / -0.0065 / -0.0063 / -0.0059.
- D1 51200 lossless mean ACF: x1 0.0262, y1 0.0249, d1 0.0123, x2 -0.0041, y2 -0.0006, (2,2) -0.0056.
- D1 per-frame medians (x1 / y1 / d1 / PSD): 6400 RAW 0.0166 / 0.0172 / 0.0160 / 0.97; 12800 RAW 0.0058 / 0.0052 /
  0.0032 / 0.97; 25600 RAW 0.0067 / 0.0046 / 0.0020 / 0.95; 51200 RAW 0.0255 / 0.0251 / 0.0120 / 0.83. C-RAW at
  6400-12800 reads about 0 (the quantiser removes it).
  - The 6400 lossless row has a diagonal as large as lag-1 (0.016): different scene, likely residual defocused signal.
    Not noise shape.

### 3.2 Concordance strata: section 2, problem 5.

### 3.3 DWT gains (`2026-10-15-gemini4-dwtgain.py`, linear 5/3 lifting, periodic borders, 512^2 white noise)
- Analysis Var(c) / Var0, L0 / L1 / L2: HL 1.088 / 0.576 / 0.210; LH 1.064 / 0.595 / 0.209; HH 2.269 / 1.796 / 0.778;
  LL3 0.058.
- Synthesis gain (pixel variance from unit iid error in that band): L0 HL 0.272, LH 0.270, HH 0.130; L1 0.157 / 0.159
  / 0.053; L2 0.135 / 0.134 / 0.040; LL3 0.430.
- sum_b g_b Var(c_b) = 1.269 on white noise: the formula needs cross terms.

### 3.4 Comb model (`2026-10-15-gemini4-combmodel.py`, synthetic dark frames, sd 63 DN, our comb statistic)

| pipeline | 12800 f/1.4, g 1.0888 | 51200 f/1.4, g 1.0721 |
|---|---|---|
| M1: y = round(g x), x a 14-bit code | 0.082 | 0.067 |
| M2, U = 4: x at 1/4-code precision, w = round(g x), y = round(w / 4) | 0.326 | 0.269 |
| M2, U = 5 | 0.408 | 0.336 |
| measured | 0.3332 (U = 4) | 0.3330 (U = 5) |

- A plain gain on the output codes (M1) is contradicted. The gain is applied to an intermediate with U sub-steps per
  output code, then rounded once (M2), with U = 4 at 6400-12800 and U = 5 at 51200 (inferred form; two pipelines
  tested, others could match).
- U = 5 is not a power of two. A 1/5-code lattice could come from a later non-binary digital scale at 51200. Open.
- Note: numpy's round-half-to-even adds a false 0.5 cycles-per-code peak with exactly rational gains; the script uses
  round half up.

## 4. Kill tests for what survives

- Tile concordance as a reading weight or gate: on the new human labels (when rated), the tile median's gain over the
  whole crop must stay in split pairs (C < 0.75) with CI above 0, and be about 0 in consensus pairs. Kill if the split
  gain's CI spans 0. Do not tune the 0.75 cut on P.
- Subject-mask tile split (review 3, 3.1): on P and on the new labels, median over subject tiles vs whole crop. Kill if
  the subject-tile median does not beat the whole crop at >= 6400 with CI above 0, or loses more than 0.03 on the
  ladders under 6 px.
- Band Ladder online noise calibration from the 3 lowest-`box_std` frames: on the ladders, their octave noise estimate
  must lie within 2 % of the estimate from physical |c| > 60 px frames at 12800-51200. Kill otherwise.
- QP-based C-RAW variance correction: on dark flat C-RAW tiles at ISO 100-1250 the Monte Carlo kappa with one fitted w
  must predict the observed tile variance within 5 % (median abs) across tiles with different steps. Kill if a single
  w does not fit.
- Comb at 25600 lossless (needs a capture): cap-on, f/1.4 and f/4, 5 each. If the comb reads 0.333 the inferred
  form needs U ≈ 4.2 (non-integer); if it reads a different delta, delta_N is not fixed. Either answers the U question.
- a(m) rise: lit flat with 5 cap-on frames per cell (the session-5 reshoot plan) to measure image b directly. If the
  rise survives with measured b, test linearity (mean vs mechanical shutter time, 1 % level).

## 5. Plan changes

- None to runtime work. The concordance result strengthens the review-3 plan: test the tile median and the subject
  split on the new human labels, stratified by C.
- Brief 5 written: `notes/eagle/2026-10-15-gemini-high-iso-brief-5.md`.

Sources found while checking:
- [DPReview forum: Canon R7 bit depth on electronic shutter (quotes the R5 spec: 12-bit A/D in electronic shutter)](https://www.dpreview.com/forums/thread/4662859)
