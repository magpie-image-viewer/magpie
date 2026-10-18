# merged12 refit on the labelled focus stacks (eagle, 2026-10-18)

Labels:

- The owner's pair picks of sets H and C (**human**).
- The owner's level words on stack 9641-9670 (**human**, relayed by magpie): 9655 and 9656 sharp, 9654 likely, 9653,
  9657, 9658 and beyond soft or worse.
- The geometric blur u_geo of every stack frame, fitted from those picks and the sweep geometry (**human**-derived; no
  agent label).

Prototypes: `notes/eagle/proto/2026-10-18-stack-geometry.py`, `notes/eagle/proto/2026-10-18-stack-refit.py` (PROTOTYPE,
not runtime code). Scores: `ps3|t22|merged12b|g15|rgd7` on the judged 480 px crops. No runtime edit, nothing merged.

## 1. Answer

1. **Stage A stays.** Refitting stage A on the geometric target loses pairs:
   - leave one scene out, H+C: -2.2 [-3.7, -0.9];
   - set C: -6.1 [-11.7, -1.7].
2. **Stage B: change only the within-burst scale b_C, from -0.260 to -0.330** (model M6). This is the slope of the
   burst-centred term against the geometric blur near focus, inverted (calibration, then inversion; see 3.2).
   - Pairs are unchanged: H+C +0.0 LOSO; +0.1 [+0.0, +0.3] with one ISO band left out.
   - Agreement with the geometric level on the stacks rises from 75.2 % to 79.1 % (option B, no floor, LOSO).
   - The owner's stack 9641-9670 comes out right with the stack bands of point 4.
3. **The stacks cannot refit the absolute part** (b0, b_Ln, the burst-median terms):
   - Every stack with geometric labels is at ISO 2000 or above (20 H stacks at 6400 to 51200, 6 C at 2000, 2500 and
     25600). Leaving one ISO band out explodes every absolute refit (rmse 10 to 109 log2).
   - C is centred on the burst median, and the median frame of a stack is far out of focus. A stack's intercept therefore
     does not carry over to field bursts: every absolute refit (M1, M2, M5) calls 98.6 to 100 % of the validation set
     very soft.
   - Keep the field fit (R) for the absolute part.
4. **Levels:**
   - **No airy floor.** It doubles the stack frames called sharp against the geometry (M0 13.4 % vs 6.9 %; exact
     agreement 66.7 % against 75.2 % without it) and fails the owner's stack.
   - **Relative bands 0.5 / 1.25 / 2.0 log2** (from the owner's stack, physical scale) instead of 0.25 / 0.75 / 1.5.
   - **The caps need a physical scale.** On the geometric scale the owner's likely frame (9654) is 4.1 px, above the
     3 px likely cap.
5. **p:**
   - Tie p to the level rule: p_lvl = sigmoid(k min(d1 - du, log2 hypot(L1, airy) - u_hat)), the probability of the
     sharp level, so the headline % and the level agree.
   - Today's p = sigmoid(k (log2 3 - u_hat)) gives 9654 and 9657 p 0.68 to 0.71 under M6 while their levels are likely
     and soft. p_lvl gives 0.08 to 0.09, and 0.58 to 0.65 on the two sharp frames.
6. **Burst terms swing the logit by a median of 2.15** (p90 6.4, max 14.7) on the stack crops with and without Green
   Detail + Band Ladder (merged12b). This is the QA observation (9653 mg_p 0.012 before registration, 0.930 after).
   Stage A's xrel (w 2.90) and bl (w 3.94, unclipped) dominate C. Show the score only once the burst terms are in, or
   show the burst-free score (logit_base) until then; a clip of bl and xrel is the model-side fix (untested here).
7. **Noise input:** on these stacks Ln_ref (Frame Noise, rawnoise-blackstrip note) and rb_sn give the same result (M2 vs
   M1, pairs -0.1 [-0.5, +0.4]). The stacks cannot tell them apart: the noise level is nearly constant within a set.

## 2. Stacks used

| set | stacks | frames | owner pairs | used for the geometric fit (>= 20 pairs) |
|---|---|---|---|---|
| H (`2026-October-14-highiso`, 30-frame in-camera focus brackets) | 21 | 562 fit frames | 1108 decided | 20 (R52_6598+30 has 7 pairs) |
| C (card 2026-10-16, 12-frame windows of focus pulls) | 38 | 71 fit frames | 323 decided | 6: b118-b122 (crow on antenna, ISO 2000 / 25600, rated in full) and b223 (ISO 2500) |

- The other 32 C bursts have 5 to 7 gap-mode pairs and no fitted geometry: their fitted slopes sit at the prior. They
  enter pair agreement only.
- **B0187-B0193** (card stacks R52_0174..0354, ISO 4000 to 12800) have **no owner pairs** in any picks file (copies of
  every `pairs-*-state/picks.csv` searched). They are not on the SSD (the card inventory says not copied), so they are not
  used. Band Ladder was not used as a label anywhere.
- stack0929 has no owner pairs in any picks file: not used.
- P (AF pulses) and R (field bursts) are not focus sweeps: not used for geometry. R stays the absolute-level fit set.

## 3. Method

### 3.1 Geometric blur per frame

Model per stack, with frame index i = file number - first number:

    D_i = hypot(A_side |i - x0|, D0),   D0 = hypot(airy, F)

- A_L and A_R are px per step on each side of the peak x0.
- airy is the equal-disc diameter of `merged.AIRY_UM`, 0.958 um x N / pitch. That is about 4.15 times the Gaussian
  sigma 0.42 lambda N (lambda 0.55 um) of `field/diffraction.py` and `lensfloor.py`; 1.22 px at f/5.6 on 4.39 um. This
  note uses the equal-disc diameter throughout.
- F is the rest of the floor: pixel aperture, low-pass filter, lens, focus-step quantisation.

Fit:

- The owner's anchor rows (the base crop blurred by 1 to 6 px, `field/pairs.py`) fix the px scale, with
  D_anchor_eff = hypot(D_anchor, D_base).
- P(a picked sharper) = sigmoid(beta (log2 D_b - log2 D_a)). Cannot-tell rows are dropped.
- Weak normal priors (sd 2) on log A and log F; a numpy Nelder-Mead per stack.
- beta is the profile-likelihood maximum: 12 for H (nll 179.5; 16: 182.8), 24 for C (grid edge: C's picks are
  near-deterministic).
- In-sample agreement of u_geo with the owner's frame-frame picks: H 1057 of 1108 decided pairs (95.4 %), C 99.4 %.

Results:

- Slopes: median A 2.9 px per step (H), 2.8 (C full stacks).
- Floor D0: 12 of 20 H stacks fit D0 = 1.40 to 1.55 px. The predicted floor is hypot(airy 1.22, pixel box 1.20 px
  equal-disc) = 1.71; the low-pass filter and lens are not included (no source).
  - So the fitted floor sits below the pixel-plus-diffraction prediction on the anchor's disc scale. The anchor scale and
    the equal-disc convention differ by a factor this note has not calibrated (open).
- 8 H stacks fit D0 = 4 to 12 px (6178, 6238, 6418, 6478, 6508, 6538, 6568, 6778): their sharpest frame is still
  visibly soft to the owner (the sweep missed the plane of the crop, or the crop holds two depths).
- C full stacks: 1.44 to 1.66 px at f/5.6, 3.6 to 3.9 px at the airy 3.48 stacks (b120-b122), one at 8.3 (b121).

### 3.2 Models (leave one scene out: H 6 scenes, C 2 scene groups among the fit stacks; and leave one ISO band out)

| model | what is fitted on the stacks |
|---|---|
| M0 | merged12b as shipped |
| M1 / M2 | stage B least squares on min(u_geo, 3), rb_sn Ln / Ln_ref |
| M3 / M4 | stage A + B ridge (lambda 3) on min(u_geo, 3), Ln_ref / rb_sn |
| M5 | calibration, then inversion: C = alpha_burst + g u_geo on frames near focus (u_geo <= 3.5), burst fixed effects; u_hat = (C - alpha) / g; b_Ln fixed at 0.457 (field) |
| M6 | merged12b with b_C = 1 / g of M5 (-0.330); everything else shipped |

- Why the inverse calibration: u_geo is the accurate variable and C the noisy reading. Regressing u on C attenuates the
  slope; regressing C on u and inverting does not.
- The direct least-squares refits (M1 to M4) collapse to b_C about -0.04 and b0 about 2.7: most stack frames are far
  defocused and saturate every reading.

## 3.3 Results

u_hat against u_geo on the decision range (u_geo <= 3, 109 frames, LOSO):

| model | rmse | bias | within-stack Spearman |
|---|---|---|---|
| M0 | 1.84 | -1.43 (H -1.67: u_hat 3x below the geometry at the sharp end) | 0.90 |
| M6 | 2.41 | -1.94 | 0.90 |
| M2 | 0.90 | +0.54 | 0.90 |

M6 keeps merged12b's absolute offset. A physical absolute scale needs the best frame's own blur from absolute readings
(section 5), which the median-centred stage B cannot give.

Pair agreement, owner picks, paired vs M0 on the same pairs (LOSO):

| group | M0 % | M1 | M2 | M3 | M4 | M5 | M6 |
|---|---|---|---|---|---|---|---|
| H (1108) | 93.2 | +0.0 | -0.1 | -1.6 [-3.2, -0.3] | -2.2 | -0.2 | +0.0 |
| C (163 scored) | 93.9 | +0.0 | +0.6 | -6.1 [-11.7, -1.7] | -2.5 | +0.6 | +0.0 |
| ISO < 1600 (24) | 91.7 | +0.0 | +0.0 | -4.2 | -8.3 | +0.0 | +0.0 |
| ISO 1600-5000 (88) | 96.6 | +0.0 | +0.0 | -1.1 | +0.0 | +0.0 | +0.0 |
| ISO >= 6400 (1159) | 93.1 | +0.0 | +0.0 | -2.2 [-4.0, -0.9] | -2.2 | -0.1 | +0.0 |
| H+C (1271) | 93.3 | +0.0 | +0.0 | -2.2 [-3.7, -0.9] | -2.2 | -0.1 | +0.0 |
| H+C, leave one ISO band out | 93.2 | -1.5 [-2.8, -0.3] | -5.3 | -7.8 | -40.7 | -0.1 | +0.1 [+0.0, +0.3] |

The u_geo target itself agrees 96.3 % (in-sample).

Levels on the stacks (LOSO u_hat; the geometric level is the same rule applied to u_geo, on the 26 fit stacks):

| rule | model | sharp / likely / soft / very soft % | exact with geometric % | within one % |
|---|---|---|---|---|
| option B, no floor | M0 | 6.8 / 8.3 / 15.3 / 69.6 | 75.2 | 91.2 |
| option B, no floor | M6 | 6.2 / 7.7 / 11.4 / 74.6 | 79.1 | 91.9 |
| option B, no floor | u_geo | 6.9 / 8.4 / 9.6 / 75.1 | | |
| option B + airy floor (merged12c) | M0 | 13.4 / 9.1 / 15.9 / 61.7 | 66.7 | 82.8 |
| bands 0.5 / 1.25 / 2.0, no floor | M0 | 9.2 / 12.3 / 17.1 / 61.4 | 67.6 | 86.1 |
| bands 0.5 / 1.25 / 2.0, no floor | M6 | 9.6 / 9.9 / 12.6 / 67.8 | 73.3 | 88.0 |

M1 to M5 reach 85 to 87 % exact only by calling 87 to 93 % of the frames very soft (the geometry has 75 %): degenerate,
not better.

The owner's stack 9641-9670 (LOSO u_hat; levels without the floor):

| frame | owner | M0 du / option B / stack bands | M6 du / option B / stack bands | u_geo du (px) | M6 p_ship / p_lvl |
|---|---|---|---|---|---|
| 9655 | sharp | 0.00 / sharp / sharp | 0.00 / sharp / sharp | 0.00 (1.81) | 0.98 / 0.65 |
| 9656 | sharp | 0.09 / sharp / sharp | 0.12 / sharp / sharp | 0.25 (2.16) | 0.97 / 0.58 |
| 9654 | likely | 0.93 / soft / likely | 1.21 / soft / likely | 1.20 (4.14) | 0.71 / 0.09 |
| 9657 | soft- | 0.97 / soft / **likely** | 1.26 / soft / soft | 1.31 (4.47) | 0.68 / 0.08 |
| 9653 | soft- | 1.53 / very soft / soft | 1.99 / very soft / soft | 1.92 (6.83) | 0.26 / 0.01 |
| 9658 | soft- | 1.43 / soft / soft | 1.86 / very soft / soft | 1.95 (7.01) | 0.33 / 0.02 |

- M6 with the stack bands matches all six of the owner's words. M0 with the same bands calls 9657 likely.
- The likely / soft edge sits between du 1.21 and 1.26 (geometry 1.20 and 1.31): one stack, a knife edge. More owner
  level words on other stacks are needed before the band is trusted.
- The geometric u_geo of 9654 is 4.14 px, which the 3 px likely cap would call soft. The caps must be refitted on the
  physical scale together with the absolute stage (section 5).

Validation set (40 bursts, 697 AF-box frames with the runtime's burst terms; no labels; merged12b reproduced exactly,
median |d u_hat| 0.000):

| model, rule | sharp / likely / soft / very soft % | ISO >= 6400 |
|---|---|---|
| M0, option B | 14.5 / 37.7 / 29.1 / 18.7 | 9.5 / 43.3 / 34.8 / 12.5 |
| M0, option B + floor | 20.1 / 42.2 / 28.1 / 9.6 | 15.1 / 41.0 / 33.1 / 10.8 |
| M0, stack bands | 17.6 / 42.2 / 29.8 / 10.3 | 13.8 / 43.9 / 31.5 / 10.8 |
| M6, option B | 12.8 / 30.4 / 34.0 / 22.8 | 9.8 / 27.2 / 46.6 / 16.4 |
| M6, stack bands | 18.4 / 36.7 / 27.1 / 17.8 | 15.4 / 37.4 / 35.7 / 11.5 |

- None reaches the 5 / 15 / 35 / 45 target. The owner's stack puts the sharp band at du up to about 0.5, wider than
  option B's 0.25, so it moves shares toward sharp, not away.
- The target shares and the owner's stack words disagree under the relative rule alone. The absolute caps on a physical
  scale are where the shares must come from (a field burst whose best frame is 3 px should have no sharp frame).

Burst-terms swing (stack crops, |logit with GD + BL - without|):

| model | median | p90 | max | frame 9653 with / without |
|---|---|---|---|---|
| M0 | 2.15 | 6.37 | 14.71 | -1.41 / -2.42 |
| M6 | 2.72 | 8.08 | 18.67 | -1.09 / -2.38 |
| M3 | 0.26 | 0.68 | 1.49 | -2.54 / -2.51 |

M3, the stage-A refit, shrinks the swing because it nearly drops bl (w -0.09). It loses 2.2 pair points.

## 4. Recommendation (for the owner's decision; no merge)

1. Keep stage A. Set b_C = -0.330 (M6); keep b0, the burst-median terms and the noise prior from the field fit. Switch
   Ln's input to Ln_ref only with the field stage-B refit of the rawnoise-blackstrip note (the stacks are neutral on it).
2. Drop the airy floor (merged12c). Use the relative bands 0.5 / 1.25 / 2.0 log2 as a candidate, marked as resting on
   one stack of owner level words.
3. Make p the probability of the sharp level (p_lvl), with the same d1 and caps as the level.
4. Hold the score, or show the burst-free score, until Burst Registration is done. Test a clip of bl and xrel.
5. Kill rule on the owner's validation pairs and any new stack level words: a paired 95 % CI entirely below 0 against
   merged12b in any set or ISO band, or the owner's level words matched on fewer stacks than with option B.

## 5. Open (needed for physical caps and shares)

- Owner level words on more stacks, at least one per ISO band, including ISO < 1600 stacks. Today the only geometric
  labels below 6400 are 2 stacks at 2000 and 2500.
- An absolute stage that reads the burst's best frame from its own readings, not from burst medians, fitted on the
  stacks' D0 and the R frames. Then u_hat, the floor, the bands and the caps share one physical scale.
- Calibrate the anchor disc scale against the equal-disc airy convention (fitted D0 1.40 to 1.55 against a predicted
  1.71).
- B0187-B0193 need owner pairs before they can enter.

Derived: the geometric model, the inverse calibration. Checked numerically: the M0 reproduction (validation u_hat exact;
crop logits exact in the rawnoise note), the geometric fit's in-sample agreement. Guess: the reason for the 8 high-D0 H
stacks (a missed plane, not verified by eye).
