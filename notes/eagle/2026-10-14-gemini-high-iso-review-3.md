# Review: Gemini round-3 answers on high-ISO ranking (eagle, 2026-10-14)

Inputs:
- Brief: `notes/eagle/2026-10-14-gemini-high-iso-brief-3.md`.
- Answers: `notes/eagle/2026-10-14-gemini-high-iso-answers-3.md` (Gemini output, not the user).
- Data package: `<workspace>/scratch/gemini-data/`.

Label sources:
- **human**: set P, the user's Pair Rating picks as the pair scale u (D8).
- **physical (agent-made)**: the ladder stacks.

The 690 new frames are rated by another agent; anything touching them is design only here.

Check scripts (PROTOTYPE, `notes/eagle/proto/`):
- `2026-10-14-gemini3-budget_ties.py`: error decomposition and tile-pooling variants on P.
- `2026-10-14-gemini3-tiles_ladder2_inf.py`: the same variants on the ladders.
- `2026-10-14-gemini3-k51.py`: the 51200 kernels, the detrend bias and octave noise ratios.
- `2026-10-14-gemini3-bl51.py`: Band Ladder octave-0 gain correction.
- `2026-10-14-gemini3-crxvar.py`: quantiser variance ratios and lattice detectors.
- `2026-10-14-gemini3-crx_comb_low.py`: the C-RAW step at ISO 100-1250.

## 1. Bottom line

- Gemini used D1, D8 and D9 and the round-2 scripts, as its "Files used" says, and its headline numbers agree with
  the package where we recomputed them. It conceded three round-2 errors cleanly: Popowicz, the K-frame loss and the
  salient crop.
- New and useful:
  - The mixed analog-gain model for the f/2 step. Our data fit it at high ISO and it explains the low-ISO pattern.
  - The diagnosis that Band Ladder over-subtracts noise in octave 0 at high ISO. Measured: octave 0 is floored on
    100 of 100 frames at 51200 and on 292-443 of about 670 at 25600.
  - The observation that the ring in the 51200 ACF comes from our sigma-6 detrend. It holds, and it also means our
    lag-1 values are biased low by about 0.007 at every ISO.
- Wrong or unreproduced:
  - The predicted moments of its own 5x5 kernel.
  - The dead-zone variance table (it does not match its own quantiser).
  - The 1-D lattice detector.
  - Half of the error budget (split-vote and consensus numbers, and again the "0.100 salient crop" term).
  - "Hybrid keeps 95 % efficiency on static targets".
- Tile pooling, settled for now:
  - No pooling rule wins on both P at ISO >= 6400 (human) and the static ladders (physical).
  - The pre-registered hybrid (3 MAD outlier drop, energy weights) loses 0.08-0.16 near focus on the ladders. The
    spike kill rule from review 2 fires before the spike starts.
  - The P gain disappears when only informative tiles vote. So the robust median gains on P through low-detail
    tiles. The open question is why (section 3.1).

## 2. Verdicts

### Settled items (Gemini's section 1)
- Popowicz correction: ALREADY KNOWN (review 2). Accepted. Gemini still cites it as "292:1211"; the DOI suffix is
  1211-3, not a page.
- K-frame bound: conceded. ALREADY KNOWN (5w).
- Salient sub-crop: conceded. ALREADY KNOWN (5w).

### Problem 1: robust tile pooling
- 1.1 "Contaminated tiles dominate the whole-crop sum on real bursts": plausible, UNVERIFIED. P has no tile-level
  contamination labels.
- 1.1(2) "The 25 % trim discards the 4 highest tiles, which hold the edge signal": WRONG as stated.
  - r_kt is burst-relative per tile, so the highest r are the tiles that changed most, not the edge tiles.
  - The real static-scene mechanism (measured): on the ladder zones most tiles are flat. ln(max(T, 0) + 0.1) puts
    them on the floor in every frame, so r ≈ 0. The median is pulled to 0 when more than half the tiles are flat.
  - Restricting the vote to informative tiles (burst-median T > 0.3) removes the ladder loss:
    - A/288 and B/288: equal to full (most stacks fall back to the whole crop).
    - A/576: -0.063 [-0.165, +0.014].
- 1.2 delta-method variance Var(r) ≈ 2(1 + 2T) / (M (T + 0.1)^2) and the weight w ∝ (T + 0.1)^2 / (1 + 2T): plausible
  in form, UNVERIFIED in scale. M must be the effective sample count of the high-passed tile, not the pixel count.
  Measured as a pooling weight ("wmean"):
  - P: +0.012 [-0.017, +0.041] all bands, +0.000 [-0.028, +0.028] at >= 6400.
  - Ladders under 6 px: 0.844 / 0.681 / 0.740 / 0.729 vs full 0.844 / 0.801 / 0.750 / 0.740 (columns A288 / A576 /
    B288 / B576).
  - Neutral to negative. Not useful.
- 1.2 efficiencies:
  - Median 2/pi and Huber (c = 1.345) at 95 % are textbook. The 25 % trimmed mean at about 84 % is textbook order.
  - "Huber breakdown 1/(N+1)": WRONG. A Huber location M-estimate with a MAD scale has a 50 % breakdown point.
  - "Median efficiency < 20 % on heterogeneous tiles": UNVERIFIED.
- 1.3 P numbers for full, tmed and trim: reproduced exactly (they are ours).
  - "hybrid_3.0": the definition differs from ours. Our energy-weighted 3 MAD hybrid gives all +0.023
    [-0.003, +0.052], 1600-5000 +0.032 [-0.011, +0.072], >= 6400 +0.014 [-0.029, +0.062]. Gemini's numbers (+0.012,
    +0.033, +0.019) are in the same range. The claim "preserves 95 % efficiency on static targets" is WRONG: on the
    ladders our hybrid loses under 6 px by -0.08 to -0.16 (A288 0.688, A576 0.638, B288 0.656, B576 0.661).

### Problem 2: the f/2 noise-line step
- 2.1 DxOMark "F-stop blues" (2010) on a hidden raw gain at wide apertures: the article exists; the gain claim is
  reported second-hand in forums and a diglloyd post we found. The attribution to "Marianne Oelund, DxOMark /
  DPReview" is UNVERIFIED.
- 2.2 mixed gain model a = g a0, b = b0 (alpha g^2 + 1 - alpha): NEW+USEFUL. With two numbers and two parameters the
  "exact" fit at one ISO proves nothing. The ISO pattern tests it (same 50 mm lens, electronic shutter, f/2 vs f/4,
  D9):

| ISO | a ratio | b ratio | alpha | b / a^2 (e-^2) f/2 vs f/4 |
|---|---|---|---|---|
| 6400 | 1.075 | 1.118 | 0.75 | 6.60 vs 6.82 |
| 12800 | 1.078 | 1.133 | 0.82 | 7.10 vs 7.27 |
| 25600 | 1.082 | 1.117 | 0.69 | 7.42 vs 7.77 |
| 800 | 1.20 | 1.041 | (0.09) | 19.6 vs 27.1 |
| 100 | 1.18 | 1.080 | (0.21) | 135 vs 173 |

  - At high ISO, g ≈ 1.08 (+0.11 EV) is constant.
  - Input-referred read noise is slightly lower at f/2 (b/a^2 falls), as an analog gain before part of the read
    chain predicts. The fraction of read variance before the gain is 0.7-0.8.
  - At low ISO the b ratio falls toward 1, as expected when post-gain (ADC) noise dominates.
  - The low-ISO a ratio (1.18-1.20) is not trusted: low-ISO a carries texture contamination (KNOWLEDGE 4).
  - Correction to our 5w and the handoff: a is +8 % and b is +12-13 % at high ISO, not "both +13 %".
- 2.3 the 4-frame ABAB protocol: ALREADY KNOWN (the handoff's alternating protocol). Its explicit linear-drift
  cancellation is a useful addition.
- 2.4 per-burst pooling solves it: plausible, and matches handoff option (b). The step-3 slope (a / ISO) still
  inherits the f/2 factor.

### Problem 3: the 51200 filter
- 3.1 "The 51200 step is ISO-driven, so not crosstalk": ALREADY KNOWN (5w, scene-matched).
- The slow 2-5 % roll-off at 6400-25600 is also ISO-dependent, so it is not crosstalk either. A hypothesis Gemini
  did not raise: read noise has a slightly non-white spectrum, and its share of the total grows with ISO. Testable
  on Dark Strip PSDs vs flat-field PSDs.
- 3.2 "The negative ring at radius 2 is the sigma-6 detrend": CORRECT. White noise through the same detrend gives
  lag-2 -0.003 and (2,2) -0.0065; D1 at 51200 reads -0.004 and -0.0056.
  - Same check, new to the record: the detrend also biases lag-1 by about -0.007 (white noise reads -0.009 ± 0.003
    in one 384^2 draw; -0.0066 expected from the kernel).
  - So the true lag-1 is about +0.033 at 51200 and +0.007-0.010 at 12800-25600, and the diagonal about +0.018 at
    51200. That fits the slow roll-off.
- 3.2 the 5x5 kernel: WRONG numbers.
  - The kernel as printed sums to 1.012.
  - Normalised, it gives lag-1 0.029, diagonal 0.014, lag-2 0.007 and PSD ratio 0.849, not the stated 0.0264 /
    0.0121 / 0.828.
  - It was also fitted to the detrend-biased moments.
- 3.3 Band Ladder octave-0 over-subtraction at 51200 (fix: g0 x 0.83): mechanism CORRECT, magnitude wrong. Measured
  on scene-2 frames with |c| > 60 px:

| ISO | octave 0 / octave 1 noise power per white gain | octave 0 / octave 2 |
|---|---|---|
| 12800 | 0.99 | 0.945 |
| 25600 | 0.97-0.98 | 0.93-0.94 |
| 51200 | 0.87-0.89 | 0.82-0.83 |

  - Floored octave-0 values with g0 x 1 / 0.88 / 0.83: 100 / 0 / 0 of 100 frames at 51200; 443 / 95 / 91 (288 px)
    and 292 / 17 / 0 (576 px) at 25600.
  - Ranking effect (physical labels, all pairs unchanged):
    - 25600, under 6 px, labels A: 0.778 to 0.815 (288 px) and 0.907 to 0.926 (576 px); 54 pairs.
    - 25600, labels B: unchanged.
    - 51200: 5-9 near pairs, no information.
  - Better fix than a constant: calibrate the octave noise gains per ISO from each burst's own most-defocused
    frames, or from defocused ladder frames, so that the a m + b line and the octave gains are consistent.

### Problem 4: C-RAW quantiser and the Alias Map
- 4.1 the dead-zone table: WRONG numbers. For Gaussian input with reconstruction kQ and dead zone w = 1.4 (Gemini's
  stated quantiser), the variance ratio is 0.50 / 0.72 / 0.75 / 0.79 / 0.84 / 0.89 at sigma/Q 0.4 / 0.6 / 0.75 / 1 /
  1.5 / 2.5, not 0.44 / 0.62 / 0.68 / 0.73 / 0.80 / 0.94.
  - The useful point stands: plain rounding (w = 1) raises the variance (1.33 at 0.4, 1.08 at 1.0). The measured
    0.66-0.69 compression at ISO 640 needs a dead zone or a coarser step.
  - In the pixel domain, quantising only L0 (HH step 2Q) with w = 1.4 gives 0.70 at pixel sd/Q 0.5 and 0.85 at 1.0.
  - The encoder's dead zone is not in LibRaw (decoder only), so w is a fit parameter.
- The step at ISO 640 is not one number. Park frames at ISO 100-1250, 64 x 64-coefficient blocks: the HL lattice
  varies inside one frame among about 5, 12-13, 20, 25 and 36 DN, with many blocks undetectable. A single
  sigma_subband / Q per ISO cannot reproduce 0.66-0.69 without the per-block map.
- 4.1 xi = sqrt(a m + b) sqrt(1.5) / Q: WRONG gain. The L0 HL/LH white-noise variance gain is 1.5 x 0.71875 = 1.078
  (KNOWLEDGE 5g), so the factor is sqrt(1.078), not sqrt(1.5).
- 4.2 the 1-D row lattice detector: WRONG. Only the 2-D subband coefficients sit on the lattice.
  - On two ISO 12800 C-RAW ladder zones (step 40), the 2-D HL comb strength at 40 is 0.97, but the 1-D row
    high-pass reads 0.02-0.03 at 40 (0.47 at 20, an artefact).
  - A 2-D detector on 8 x 8 HL coefficients with exact modulo picks 40 on only 33-36 % of tiles. The float lifting
    differs from CRX's integer path by ±1 at places, so a tolerance or a larger block is needed.
  - Better source: the QP map itself, which crxfast already decodes (LibRaw `qpTable` per tile).

### Problem 5: error budget at ISO >= 6400 (P, human; 367 pairs, 15 bursts, full 0.722)
- |du| < 0.5: share 0.174, n 64, accuracy 0.562. Reproduced exactly. Error contribution 0.076. CORRECT.
- "Split tile votes 15.5 %, n 57, full 0.706, tmed 0.781": NOT REPRODUCED.
  - Tile votes computed against the true order (25-75 % of tiles agree): share 0.471, n 173, full 0.532,
    tmed 0.633.
  - Defined against the truth, it is a label-leaking split anyway.
- "Clear and consensus pairs 0.792": NOT REPRODUCED; we get 0.907 (n 172).
- "Salient crop placement 0.100": WRONG as an error term (killed in 5w; the pair crop is the judged crop).
- The budget forces its four terms to sum to 0.278. Only the first term is measured.

### Problem 6: design for the 690 frames (design only)
- Strata (30 % random, 70 % split across the three reading pairs), sharp-end priority and the sizing
  h ≈ 1.96 x 0.24 sqrt(0.15 / 35) = 0.031: arithmetic CORRECT. The design is sound.
- Comments for the owner of the ratings:
  - The sharp-end filter ("one frame with D < 6 px") needs a D estimate. Take it from a reading not under test, or
    log the inclusion probability, because it is a selection on readings.
  - The 0.24 constant came from about 32 random pairs per burst. With mostly disagreement pairs the SE is
    q x SE(mean d | disagree). With 4-5 pairs per reading pair per burst (about 160 over 35 bursts) and design
    effect 1.8, the half-width is about 1.96 x 0.15 x sqrt(1.8 / 160) = 0.031: the same answer.

### Could not verify / Files used
- Its "could not verify" list (CRX header transition by firmware, the DIGIC filter schematic) is honest.
- Its "Files used" matches what the numbers show (D1, D8, D9 and the round-2 scripts). It did not use D2 or D3,
  which the dead-zone and lattice questions needed.

## 3. Tests and what they say

### 3.1 Tile pooling (P human; ladders physical)

| variant | P all | P >= 6400 | ladders under 6 px (A288 / A576 / B288 / B576) |
|---|---|---|---|
| full (baseline) | 0.803 | 0.722 | 0.844 / 0.801 / 0.750 / 0.740 |
| tile median | -0.001 [-0.038, +0.034] | +0.048 [+0.021, +0.082] | 0.684 / 0.723 / 0.651 / 0.688 |
| 25 % trim | +0.011 [-0.018, +0.039] | +0.034 [+0.015, +0.057] | 0.734 / 0.777 / 0.729 / 0.719 |
| inverse-variance weights | +0.012 [-0.017, +0.041] | +0.000 [-0.028, +0.028] | 0.844 / 0.681 / 0.740 / 0.729 |
| hybrid 3 MAD (energy weights) | +0.023 [-0.003, +0.052] | +0.014 [-0.029, +0.062] | 0.688 / 0.638 / 0.656 / 0.661 |
| median, informative tiles only | +0.003 [-0.031, +0.037] | +0.018 [-0.017, +0.064] | 0.844 / 0.738 / 0.750 / 0.740 |

- The tile median's ties are 1.9 % at >= 6400; its accuracy on non-tied pairs is 0.775. The gain is not a tie
  artefact.
- Reading: on P at high ISO, equal votes from low-detail tiles carry the gain. Energy weighting removes it, and so
  does dropping low-detail tiles.
- Hypothesis: in real bursts the high-energy tiles are often not the focused subject (background structure,
  branches, specular glints), while the many low-texture tiles on the subject follow focus. On the ladders the
  high-energy tiles are the focused target.
- Test (design): split tiles by the subject mask (runtime subject zone) and compare the median of r over subject
  tiles vs background tiles on P and on the new human labels.

### 3.2 f/2 gain model: section 2, Problem 2.

### 3.3 Band Ladder octave 0: section 2, Problem 3.3.

### 3.4 CRX quantiser: section 2, Problem 4.

## 4. Plan changes

1. Tile-pooling spike as outlined in review 2: do NOT run it. Its primary variant is already killed by the ladder
   rule. Replace it with a subject-mask tile split (3.1 design) once the new human labels exist.
2. Band Ladder: calibrate octave noise gains per ISO from defocused frames; at minimum, stop the octave-0 floor at
   25600-51200. Small, display-only reading (`W_TERM` 0).
3. Handoff bug 2: refine the evidence numbers (a +8 %, b +12-13 % at high ISO; analog-gain model). Per-burst pooling
   is the robust fix. Appended to the handoff note.
4. Handoff bug 1: unchanged. The QP-based Alias Map correction is a separate enhancement, not part of the bug fix.
5. Record the detrend bias of our lag-1 measurements (about -0.007 with sigma 6, 384-416 px windows) wherever
   lag-1 values are quoted.

## 5. Sparrow spike worth briefing

"Band Ladder octave noise calibration" (small):
- Per ISO, from the most-defocused frames of each burst (|c| > 40 px on the ladders), estimate per-octave noise
  power over g_k 2(a m + b). Use it as a correction factor in `octave_x`.
- Report floored-frame counts and pair accuracy (physical labels) at 12800 / 25600 / 51200 vs now.
- Kill: no pair-accuracy gain under 6 px with CI above 0 at 25600, and no floored-count drop.
- On P (human) the term stays at weight 0 unless a refit gains.

## 6. Round 4

Worthwhile but narrow: `notes/eagle/2026-10-14-gemini-high-iso-brief-4.md`.

Sources found while checking:
- [DPReview forum thread on DxOMark's F-stop blues](https://www.dpreview.com/forums/thread/3126345)
- [diglloyd: Canon fast lens and brightness](https://www.diglloyd.com/blog/2012/20121212_3-Canon-fast-lens-and-brightness.html)
