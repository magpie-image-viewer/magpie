# Review: Gemini round-5 answers on high-ISO ranking (eagle, 2026-10-15)

Inputs:
- Brief: `notes/eagle/2026-10-15-gemini-high-iso-brief-5.md` and its addendum
  `notes/eagle/2026-10-15-gemini-high-iso-brief-5-addendum.md`.
- Answers: `notes/eagle/2026-10-15-gemini-high-iso-answers-5.md` (Gemini output, not the user). Gemini left no
  scripts, so every number below was re-run here.
- Data package: `<workspace>/scratch/gemini-data/`. Aperture record: `notes/eagle/2026-10-15-aperture-ab.md`
  (KNOWLEDGE 5y).

Label sources:
- **human**: set P, the user's Pair Rating picks as the pair scale u (D8).
- **physical (agent-made)**: the ladder stacks (blur disc c from the focus distance), the cap-on and lit-flat
  aperture sessions (no labels).

Check scripts (PROTOTYPE, `notes/eagle/proto/`):
- `2026-10-15-gemini5-pooling.py`: Rule 2 (concentration-gated pooling), top8 and the ladder concordance claim, on P
  and on the ladders (cards 1014 / 1014b, labels A, ISO 12800-25600, pairs with both |c| < 10 px).
- `2026-10-15-gemini5-checks.py`: octave gains under Gemini's 51200 ACF, R10 on the ladders per ISO, the comb for
  g = 12/11 at U = 4 / 8 / 16, the 51200 / 25600 strip b ratio, the b share at 51200.

## 1. Bottom line

- Two useful results, both reproduced here:
  - **Rule 2 with per-frame top8** is the first pooling rule that gains on P and does not lose on the ladders
    (section 3.1). Promote it to a pre-registered candidate for the 690 new frames, with the caveats below.
  - **The 51200 noise shape explains the octave-1 excess.** Gemini's "true" ACF gives octave-1 gain x 1.117 of
    white, octave 0 x 0.983, so pure-noise R10 = 1.137. Strongly defocused 51200 ladder frames read R10 1.140-1.146.
    That is an independent confirmation of the ACF, which was fitted on lag moments, not on octave energies.
- Also reproduced: g = 12/11 gives the 1/3 comb for U = 4, 8 and 16. So the comb fixes g, not U. This is the same
  fixed-gain reading the addendum already gave, now with a cleaner statement.
- Contradicted by the data in Gemini's own package:
  - "Near-focus ladder pairs have C = 0.625 in 100 % of cases": 5-9 % do; the median C is 0.47-0.50.
  - "b at 51200 is 16000-20000 DN^2, about 70 % of the variance": b is about 116000 DN^2, 42 % (D4 with D1).
  - "51200 is a x2 digital push" as the source of the post-gain read share: the 51200 / 25600 strip b ratio is
    3.68 (x2 push: 4.00), and rounding or dither cannot supply 100-20000 DN^2.
  - The R10 > 1.05 rejection rule: it rejects every pure-noise 51200 frame and 18-31 % of pure-noise frames at
    6400-25600.
  - 12-bit quantisation as the low-ISO electronic-shutter driver: electronic 25600 lossless frames show no
    0.25-cycle comb, so they are not 12-bit codes stored x 4 (inferred from the comb; residues not counted).
- Physics stories without a source or a number that fits: the DPRAW conversion-gain story, the 5/3 CDS window, the
  superlinear ADC ramp, the horizontal DIGIC filter, the absorption-depth R > G > B. Each has a test; two tests are
  cheap (section 4).

## 2. Verdicts

### Settled items (Gemini's section 1)
- Restatements of our numbers, correct: concordance strata, U = 4.24 / 4.15, shutter ratio 1.663 / 1.656, DPRAW
  1.959 / 1.901 and a x 1.038. "Exactly equals 5/3" is numerology: 1.656-1.663 at 25600, 1.67-1.68 at 12800.

### Problem 1: pooling (P **human**; ladders **physical, agent-made**)
- Ladder failure mechanism "12 flat tiles split 6 vs 6, so C = 0.625 always": **contradicted**. Pairs with both
  |c| < 10: share C = 0.625 is 0.087 (zone 576) and 0.054 (zone 288); C median 0.469 / 0.500 (flat tiles with
  T <= 0 tie rather than split); share C < 0.75 0.83 / 0.74. The conclusion still holds: a plain C < 0.75 switch
  would fire on most near-focus ladder pairs, and the tile median loses 0.175 / 0.186 there (full 0.901 / 0.868,
  tmed 0.726 / 0.682).
- Detail concentration H on the ladders: median 0.72 / 0.68, share H > 0.65 0.65 / 0.53. So the chart is
  concentrated, as Gemini says, but H alone does not catch every near-focus ladder pair.
- top8 on P: **reproduced** with top8 = mean of the frame's 8 largest burst-relative r: 0.794 overall, 0.676 split,
  0.917 consensus. The other reading (8 tiles with the largest burst-median T) gives 0.747; Gemini's text is
  ambiguous, and only the per-frame version matches.
- Rule 2 itself (Gemini did not report it): see section 3.1. P +0.059 over full, ladders -0.002 / +0.006.
- "Pre-registered": not in the strict sense. The thresholds were stated together with P accuracies, and P is the
  discovery set. The 0.65 and 0.75 cuts must be frozen now and judged only on new human labels.
- Rule 1 (subject-mask pooling): plausible, untested; it was already our plan (review 3, 3.1). On the ladders the
  subject detector's behaviour on a flat chart is not known; that is the first thing to check.

### Problem 2: noise shape
- "True" ACF table: the numbers are self-consistent with the round-4 kernel plus a lag-2 term. The octave check
  above supports it independently (R10 1.137 predicted, 1.140-1.146 measured at 51200).
- "Strict 3x3 support contradicted": agreed (it was our finding in review 4).
- "Read noise has vertical column correlation y1 about 0.020, y2 0.006-0.010 at all ISOs (D2)": **partly**. D2 shows
  it only in C-RAW strips (6400 G1 y1 0.0212, y2 0.0056; 8000 G1 0.0193 / 0.0117). The lossless strips do not: R5
  Mark II 5000 G1 y1 0.0098, y2 -0.0064; R1 51200 G1 y1 -0.0022, y2 -0.0107. So the input of the convolution
  argument may be C-RAW coding, not the read chain.
- "b at 51200 is 16000-20000 DN^2, about 70 % of the total": **wrong**. D4 51200 RAW: b 115657 DN^2, a 132.5; D1
  frames m 1191, so b is 42 % of a m + b.
- "A horizontal DIGIC filter against line banding gives x1 > y1": unsourced, untested. No filter has been shown in
  lossless RAW; the shape could also come from the readout. Test: the lossless cap-on ACF (below).
- The data request (2D ACF before and after detrend, row and column mean variances, separable PSDs per plane, image
  and strip, lossless 6400 / 12800 / 51200) is reasonable. We have the cap-on frames for it.

### Problem 3: aperture gain pipeline
- g = 12/11 with U = 4, 8, 16 gives 0.3334 / 0.3334 / 0.3333 cycles per code: **reproduced**. So the comb pins g =
  12/11 = 4 / (4 - 1/3) and cannot tell U. Gemini's shortcut (the fractional part of U / g is 1/3 or 2/3 for every
  U that is a multiple of 4; 2/3 folds to 1/3) agrees with the simulation.
- The post-gain shares: arithmetic **reproduced** (2.41 / 4.25 / 6.51 / 21.35 %). Gemini left out the 51200
  mechanical value we gave (15 %, strip ratio 1.161).
- "51200 is a x2 digital push; rounding, the conditioning filter and dither add the post-gain variance":
  **contradicted**.
  - Strip b f/4 mechanical lossless: 25600 18491 / 18627, 51200 68016 / 68523 (G1 / G2), ratio 3.68. A pure x2
    push of the 25600 signal gives 4.00 for b. The a ratio, with the a values measured at different m (68.7 at
    m 1660, 126.5 at m 1140), is about 1.84-1.89, also short of 2. Both point to a total gain step of about 1.9,
    not 2 (inference; a non-binary digital scale is not excluded).
  - Size: the post-gain variance is s b = about 100 DN^2 (12800 mech.), 700 (25600 mech.), 1800 (25600 el.), 9000
    (51200 mech., b from strip x 0.894), 20000 (51200 el.). Rounding at the output adds 1/12 DN^2; a filter removes
    variance. None of the three mechanisms reaches these sizes.
  - New observation from these sizes: the post-gain variance grows x 7 from 12800 to 25600 and x 13 from 25600 to
    51200, faster than b (x 4 per stop). Whatever it is, it is not a fixed floor and not a plain later gain stage.
- Base comb 0.245 / 0.312 / 0.490 from "2 fractional bits in column FPN correction": **contradicted**. Two bits give
  exactly 0.2500 and 0.5000; we measure 0.245 (period 4.08 codes) and 0.312 is not explained. The same peaks appear in
  electronic and mechanical frames.
- R > G > B from absorption depth: plausible, unsourced. The proposed collimated-LED test needs a lab rig. A cheaper
  separating test is not available yet.

### Problem 4: Dual Pixel RAW
- "Sourced: Canon patents and IEDM papers": no citation given. Treat as unsourced.
- The stated architecture (A read, then B transferred onto the shared FD and A + B read once) predicts b x 1.0 for
  the main image: one CDS read of the summed charge. We measure x 1.96. So the model contradicts its own target; x 1.96
  needs two independent reads summed (A and B, or A and A + B with the image formed digitally).
- rho = -0.0205 from 2 (1 + rho) = 1.959: arithmetic right, but it ignores Gemini's own conversion-gain change. If
  conversion gain rises 3.8 % and the read noise sits at or before the source follower, b would rise by up to
  1.038^2 as well, and rho would be about -0.09.
- "Lower FD capacitance in DPRAW because one gate overlap is absent at sampling": both gates are off at the sampling
  instant in both modes, so the overlap argument does not obviously hold. Unsourced.
- Gemini's kill test is the useful part: measure a and b on the A sub-image alone. With A and A + B decoded from the
  same cap-on and lit frames, b_A, b_B = b(A+B - A) and Cov(A, B) give rho directly, and a_A against a_(A+B) tests
  the conversion-gain story. Needs the second image of the DPRAW file decoded (not done here; decoder support to
  check).

### Problem 5: electronic shutter
- The 3/5 CDS window: numerology fitted to the ratio, unsourced. Consistent with 1.656-1.68 at 12800-25600.
  Cross-session at 51200 (session 1 electronic image b 96218 vs session 6 mechanical strip b x 0.894, about 61000) the
  ratio is about 1.6, with the factor and temperature differing; not a clean test.
- Low-ISO prediction 1.85-2.10 from 12-bit quantisation: built on two weak premises.
  - It assumes mechanical b of 3-4 DN^2 at ISO 100. D4 ISO 100 RAW b is 21.6 DN^2 (ladders). With b near 12-22,
    Q^2 / 12 = 1.33 DN^2 moves the ratio by less than 0.1.
  - Electronic 25600 lossless frames show the same 0.245 / 0.312 comb as mechanical and no 0.25-cycle peak
    (peak0 SNR 2602 electronic vs 2296 mechanical, f/4). 12-bit codes stored x 4 would leave three of every four
    codes empty, a huge 0.25 peak. So the R5 Mark II electronic shutter at 25600 is not 12-bit-in-14 storage
    (inferred; a residue-mod-4 count would confirm it).
- The measurement offered (electronic vs EFC at ISO 100-800 lossless) is still worth taking: it tests the
  bandwidth idea (ratio constant) against anything ISO-dependent.

### Problem 6: why a rises with m
- The superlinearity algebra is right: y proportional to x^gamma gives a(m) proportional to m^(1 - 1/gamma), and
  +2.8 % per doubling needs gamma = 1.042. Note our +2.8 % is from m 1277 to 2413 (x 1.89), so about +3.1 % per
  doubling.
- Against it (inference): gamma 1.042 means a 12 % non-linearity of the mean over 4 stops, which would show in every
  exposure series; and the rise differs by readout mode at 25600 (DPRAW Off +3.7 %, On +1.3 % per doubling), while
  an ADC ramp non-linearity should not depend on DPRAW. The On value spans only m 1110-1660, so this is weak.
- Flicker is ruled out as the cause: the pair method normalises each row (k_r), and row flicker is removed.
- A competing cause Gemini did not consider: scene residue from a sub-pixel shift between the two frames of a pair.
  It adds variance proportional to (local texture x m)^2, so a rises with m on textured tiles only. Test: regress
  tile a on m and on the tile's texture power (high-pass power of the frame sum); superlinearity predicts no texture
  term.
- Gemini's test (ln m against ln t over 16x, mechanical) is right and cheap; it is our shot-list item 3 already.
  Kill as Gemini states: gamma = 1.000 +- 0.003 kills superlinearity.

### Problem 7: C-RAW variance
- Cross terms -0.2693 restoring 1.0000: true, but only the perfect-reconstruction identity restated.
- "w = 0.375 to 0.500 swings kappa 15-30 %" and "15-20 tiles pin w to +-0.015": no script; not checked. The sample
  variance error sqrt(2 / N) assumes independent pixels; the 51200 noise is correlated (section 3.2), so it is a
  lower bound.

### Problem 8: Band Ladder octave calibration
- R10 = (E1 / E0) / (g1 / g0) as a residual-signal detector: useful idea, wrong threshold.
  - Pure noise is not white at 51200: |c| > 40 frames read R10 1.140 / 1.146 (zones 576 / 288), and the 1.05 cut
    rejects all of them.
  - At 6400-25600 pure-noise R10 is 1.024-1.037 (p90 1.07-1.20); the 1.05 cut rejects 18-31 % of them.
  - Mild defocus (|c| 10-20) reads 2.1-2.4 (6400), 1.39-1.50 (12800), 1.19-1.25 (25600), 1.165-1.191 (51200). It
    separates well up to 25600 and barely at 51200.
  - Fix: the reference must be the noise-shaped ratio per ISO (R10 noise of 1.03 at 6400-25600, 1.14 at 51200), and
    the cut a quantile of the pure-noise distribution, not 1.05.
- "MTF 0.62 in octave 1 at |c| 10-20": not checked (no script); the measured R10 above shows the leak is real.
- The octave-1 understatement: **supported**. Gemini's ACF gives octave-1 gain x 1.117 of white, octave 0 x 0.983
  (Gemini wrote 0.88 for octave 0; it is 0.983). Our internal flag was about 8 %. Octaves 2-4 read x 1.20-1.24 under
  the same ACF; lags beyond 2 are unknown, so those are less certain.

## 3. Tests and what they say

### 3.1 Pooling on P (**human**, ISO >= 6400, 367 pairs, 15 bursts) and ladders (**physical, agent-made**)
- P pair accuracy, all / split (n 187) / consensus (n 180):
  - full 0.722 / 0.561 / 0.889
  - tmed 0.770 / 0.644 / 0.900
  - top8 (per-frame 8 largest r) 0.794 / 0.676 / 0.917
  - top8 (8 tiles of largest burst-median T) 0.747 / 0.599 / 0.900
  - Rule 2 with per-frame top8 0.781 / 0.676 / 0.889
- Burst bootstrap, minus full: tmed +0.048 [+0.019, +0.081]; top8 +0.072 [+0.014, +0.166]; Rule 2 +0.059
  [+0.004, +0.158]. The wide upper tails come from the two bursts that carry most of the gain (review 4).
- Share of P pairs with H > 0.65: 0.196.
- Ladders, labels A, both |c| < 10, n 446 pairs, zone 576 / 288:
  - full 0.901 / 0.868; tmed 0.726 / 0.682; top8 0.854 / 0.857; Rule 2 0.899 / 0.874.
- So Rule 2 keeps the whole-crop result on the ladders and keeps most of top8's P gain. Pure top8 loses 0.047 on
  the zone-576 ladders.

### 3.2 Octave gains and R10 (`2026-10-15-gemini5-checks.py`, parts 1-2)
- Gemini ACF (lags <= 2, missing lags (1, 2) and (2, 1) set to 0): octave gain / white 0.9825, 1.1166, 1.2010,
  1.2304, 1.2384 (octaves 0-4). Predicted pure-noise R10 1.137.
- Ladders, |c| > 40, R10 median [p10, p90], zone 576: 6400 1.024 [1.004, 1.197], 12800 1.024 [1.007, 1.092], 25600
  1.036 [1.022, 1.070], 51200 1.140 [1.122, 1.157] (n 878 / 923 / 725 / 104).

### 3.3 Comb and gain steps (parts 3-4)
- g = 12/11: comb 0.3334 (U 4), 0.3334 (U 8), 0.3333 (U 16).
- Strip b f/4 mechanical lossless, 51200 / 25600: 3.678 (G1), 3.679 (G2); n 4 / 15.

## 4. Kill tests for what survives

1. Rule 2 (H 0.65, C 0.75, per-frame top8; frozen now). On the 690 new frames once they have **human** labels,
   ISO >= 6400, burst bootstrap: kill if the gain over the whole crop has a 95 % CI lower bound <= 0, or if it loses
   more than 0.01 on the ladders (zones 288 and 576, |c| < 10). Agent labels on the 690 frames may screen it but do
   not decide.
2. Octave-1 noise with shape: re-calibrate g_k per ISO from strongly defocused frames (or cap-on lossless frames) and
   re-run the Band Ladder 51200 rows. Kill the shape explanation if the 51200 octave-1 understatement stays above
   3 % after it.
3. R10 detector: per-ISO reference and a cut at the pure-noise p95. Kill if mild-defocus (|c| 10-20) frames pass at
   more than 20 % at ISO <= 25600.
4. Superlinearity: mechanical exposure series, ISO 6400, f/4, 1/4000-1/250 on a DC lamp, 4 frames each. Kill if
   the ln m vs ln t slope is 1.000 +- 0.003. Add the texture regression of tile a (Problem 6) on the same frames.
   - Done as series 1 (R52_8350..8400, aperture note "Series 1"): gamma 1.042 refuted (rms 0.79 % vs 0.38 %, chi2
     2227 vs 52); best gamma 1.010-1.015 with a 55-59 us shutter offset, not separable from shutter timing. a rises
     +1.4 % per doubling over m 237-2857 at a fixed tile; the texture term has the wrong sign (scene residue out). A
     long-exposure series 2 (1/60-1/4 s) is needed to pin gamma.
   - Series 2 (R52_8401..8433, 1/40-1/4 s): gamma 1.009 [1.006, 1.013]; 1.042 refuted, 1.000 not reached (lamp drift
     not excluded). a rises +1.6 % per doubling; gamma 1.009 accounts for +0.6 %. Gemini's model is out as the main
     cause of the a rise.
   - Series 3-4 (up and down sweeps, cap-on frames): with lamp drift and dark offset removed, gamma 1.0135 +-
     0.0011. A mild superlinearity is real (or a 3 % slow-shutter timing error); it explains about half of the a
     rise (+0.9 of +1.7-1.9 % per doubling). Gemini's direction was right, its size (1.042) was not.
5. DPRAW: dropped (user, 2026-10-15). The project only needs DPRAW in the noise pool key (b x 1.9-2.0, a x
   1.03-1.04).

## 5. Plan changes

- Pooling: Rule 2 joins tmed as a candidate for the new-label test; tmed alone is out for any rule that can fire on
  ladders.
- Band Ladder: noise calibration per ISO with the noise shape, not white-noise g_k, at least at 51200.
- Post-gain read share: Gemini's mechanism is out; the sizes (100-20000 DN^2, growing faster than b) are the new
  constraint for any model.
- ISO 51200 vs 25600 on the R5 Mark II: total gain step about 1.9 (b x 3.68), not 2; check with a at matched m.
- Requests for Gemini, round 6 (if any): the lossless cap-on ACF and PSD set it asked for; a model of the post-gain
  variance that fits the five sizes. No DPRAW questions (dropped).
