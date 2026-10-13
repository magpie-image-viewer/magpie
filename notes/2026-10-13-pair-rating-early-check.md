# Pair Rating: early check of the first bursts (eagle, 2026-10-13)

Data: the user's own pairwise picks (**human**), `magpie-data/_scratch/pair-check/picks.csv`, 216 rows. Earlier grades:
`analysis-scripts/testsets/noise_bands.json` near_miss `user_grade` (**human**, v2, 2026-10-12). Pipeline: `field/pairs.py`
(pr4-png; 18 rows of park30sep b23 are pr3-png, same crops and anchors, kept). Prototypes:
`notes/eagle/proto/2026-10-13-pair-early-check.py` (statistics, fits) and `notes/eagle/proto/2026-10-13-pair-rerender.py`
(re-render of the served crops without the networks; part centre and registration taken from the picks rows; the
re-render reproduced the page's crop and registration exactly on b34, b9 and 0854 and within 3-6 plane px on b23).
Scratch output: `magpie-data/_scratch/pair-check-eagle/`.

## 1. Answer first

- The difficulty has two causes, and they differ by burst:
  - Presentation (3 of 4 bursts). The crops of park30sep b23 and b34 are a near-black crow head (mean luma 31-38 of 255)
    with one catchlight or a grass stem as the only detail. The crop of the 0854/0855 pair is a smooth grey AF-box
    patch with no detail. On these crops the user cannot see the anchors at 1-2.1 px, and the fitted anchor slope
    collapses (b34: c1 0.09, so the runtime gives no px at all).
  - Real closeness (cam0929-card1 b9). The crop has contrast (luma sd 41), and there the method works:
    - The anchors are monotone, with c1 2.6 logit per log2 unit.
    - The frames split into 0.65-1.3 px and 2.0-2.6 px.
    - At the 1.5 px limit, the fit agrees with the user's earlier grades on 7 of 8 frames.
- The user's discrimination step, pooled, is W75 = 0.31 log2 (profile 95 % range 0.18-0.44), close to the 0.35 assumed.
  b9 dominates this estimate. On the dark crops, the per-burst slope is not identified.
- The pipeline has three faults:
  - The anchor base (the set's es_rel maximum) was a frame the user grades slight in b34.
  - `D_BASE = 0` ignores the base frame's own blur.
  - The anchors' noise is not white: the blur removes the high-frequency noise, and the top-up noise is white, so the
    anchor grain is blotchier and finer grain is missing.
- Continue only after the fixes in section 6. Until then the judgements are spent mostly on crops with nothing to judge.

## 2. Data accounting

- Kept: 187 judgements, 4 bursts:
  - park30sep b23 (R52_0907+5): 18, pr3-png.
  - park30sep R52_0854+2 (a folder burst, not in the set): 21.
  - park30sep b34 window (R52_0963+12): 90.
  - cam0929-card1 b9 window (R52_9576+12): 58.
- Excluded:
  - 5 pr2-png rows (broken per-crop stretch). They are on park30sep **b45** (R52_1084+3), not on b34 as the brief says.
  - 12 undo rows and the 12 picks they removed.
- Response time: median 3.7 s (IQR 2.3-6.6 s). 6 % of judgements took over 20 s (pauses). The README's 2 s per
  judgement is about half the real time: the set needs about 4.5 h, not 2.4 h.
- References (anchor base, reg 0,0): b23 R52_0908, 0854 R52_0854, b34 R52_0974, b9 R52_9576.

## 3. Q1: self-consistency and ties

- Repeated pairs: 67 second judgements out of 187 (36 %), not the 5 % of the design. MAX_PAIR 2 lets the adaptive
  picker return to a pair on its own, so most of these repeats are not the planned 5 % share.
- Outcome of the 67 repeats:
  - Same verdict: 42 (0.63), of which 9 are tie-tie.
  - Tie against a pick: 17 (0.25).
  - Flip: 8 (0.12).
- Decisive-only consistency (both judgements L/R): 33 / 41 = 0.80. That is above the 0.75 kill line. With a tie counted
  as a disagreement, it is 0.63, below the line.
- By pair type, same verdict: frame-frame 14 / 26 (0.54), frame-anchor 28 / 41 (0.68).
- Ties: 40 / 187 = 0.21 overall.
  - Frame-frame pairs: 20 / 71 = 0.28.
  - Reference against anchors 1-2.1 px: 7 / 13.
  - Frame against anchor: 0.10-0.15 at every D.
- Davidson nu fitted 1.0 (grid 0.25-1.5). The runtime uses 0.5.

## 4. Q2: psychometric curve from the anchors

Model-free, reference against its own blurred copy (the only pairs with a known answer). Each line gives picks of the
reference / ties / picks of the anchor:
- D 1.0 px: 0 / 2 / 2. The anchor was picked over its own unblurred base twice, on the featureless 0854 patch.
- D 1.5 px: 2 / 3 / 2.
- D 2.1 px: 0 / 2 / 0.
- D 3.0 px: 1 / 1 / 0.
- D 4.2 px: 1 / 0 / 0.
- D 6.0 px: 3 / 0 / 0.

Frames other than the reference against anchors (frame / tie / anchor):
- D 1.0 px: 8 / 3 / 12.
- D 1.5 px: 9 / 2 / 10.
- D 2.1 px: 10 / 2 / 7.
- D 3.0 px: 7 / 1 / 3.
- D 4.2 px: 8 / 1 / 1.
- D 6.0 px: 5 / 3 / 5. The 5 anchor wins are all on b23 and b34, against the frames the user grades soft or slight.

Model fit (prototype `pair-early-check.py`, function `profile`):
- Davidson Bradley-Terry with free frame strengths. Each anchor sits at t = -c1 log2 hypot(D_a, D0), where D0 is the
  base frame's own disc, a nuisance parameter per burst. c1 and nu are shared over the bursts. Profile likelihood on a
  grid.
- Pooled: c1 3.5 logit / log2 (profile 95 % range 2.5-6.0), nu 1.0, so W75 = ln 3 / c1 = 0.31 log2 (0.18-0.44). The
  design assumed 0.35. Fitted D0 per burst: b23 4, 0854 4, b34 4, b9 1 px. The value 4 is the top of the grid: on those
  three crops the anchors below about 3-4 px look like the base.
- Per burst, c1 alone:
  - b9: 8 (95 % range 3-8). Informative.
  - b23: 2 (0.25-6). Not identified.
  - 0854: 4 (0.25-8). Not identified.
  - b34: 0.75 (0.25-6). Not identified.
- Why the anchors fail on the dark crops (derived, then checked on the served pictures):
  - The disc OTF at 0.1 cycles per sensor px is 0.99 / 0.97 / 0.95 / 0.89 / 0.80 / 0.62 for D 1 / 1.5 / 2.1 / 3 / 4.2 / 6.
  - On the ISO 10000-12800 crops, the luma power of the served pictures is flat (noise) from about 0.12 cycles per px
    upwards on every frame.
  - The sharp and soft frames of b34 differ only in the first two bins (below 0.08 cycles per px), for example bin 1:
    soft 404-418 against sharp 467-585.
  - So a disc under about 3-4 px changes nothing the eye can see on these crops. A detection threshold of about 20 %
    contrast loss at the highest visible frequency f_v gives D of about 0.40 / f_v, which is 4 px at f_v 0.1.
- ISO leak through noise equalisation:
  - Inside these bursts the ISO and the noise lines are equal (a within 1 %), so between frames equalisation is a no-op.
  - The leak is in the anchors (`prepare`, the anchors block): the base's own noise is blurred with the scene, and the
    top-up is white with variance (1 - mean H^2)(a m + b). The anchor noise spectrum is therefore
    sigma^2 (|H|^2 + 1 - mean H^2) instead of the frames' flat sigma^2.
  - Derived and checked on the plane grid, anchor noise PSD over frame noise PSD:
    - Low frequencies: 1.10 / 1.20 / 1.35 / 1.56 / 1.74 / 1.84 for D 1 / 1.5 / 2.1 / 3 / 4.2 / 6.
    - Above 0.2 cycles per sensor px: 0.95 / 0.90 / 0.84 / 0.78 / 0.79 / 0.89.
  - Served pictures, high-pass luma noise (8-bit):
    - b23: frames 7.7-8.05, anchors 6.6-7.8.
    - b9: frames 6.2-6.4, anchors 4.6-6.1.
    - 0854: frames 5.1, anchors 3.7-4.8.
  - The anchors show coarser and fainter grain than every frame. This is a non-blur cue: it can read as "smoother,
    so softer" or as "cleaner, so sharper". The two 0854 picks of anchor 1 over its own base are consistent with the
    second reading.

## 5. Q3: per burst (runtime fit `fit_bt` + `anchor_scale`, D_BASE 0; px relative to the base; 200 judgement bootstraps)

cam0929-card1 b9, 58 judgements, c1 2.62, all 200 bootstraps valid. Frames: px [80 % band] (first half of the
judgements) user grade:
- 9576 (base): 1.00 [0.77-1.21] (1.13) sharp
- 9577: 0.65 [0.45-0.89] (0.76) sharp
- 9578: 2.06 [1.51-2.50] (2.14) slight
- 9579: 1.99 [1.48-2.69] (1.59) slight
- 9580: 1.29 [0.94-1.78] (1.27) sharp
- 9581: 2.61 [2.00-3.55] (3.09) slight
- 9582: 0.88 [0.62-1.12] (1.21) sharp
- 9583: 2.53 [1.92-3.67] (2.20) sharp
- Summary:
  - At the 1.5 px limit the fit agrees with the user's grades on 7 of 8 frames (sharp-over-slight AUC 0.87).
  - The fit converges: first half against all within 0.4 px except 9581 (0.5 px).
  - Machine reading (Registered Spectral Ratio against 9576), rank rho with the fit 0.60, AUC against the grades 1.00.
  - es_rel also has AUC 1.00.

park30sep b34 window, 90 judgements: the scale fails (c1 0.09, runtime gives no px; 70 of 200 bootstraps have a scale).
Strengths t:
- Strongest: 0971 +3.2, 0965 +2.8, 0973 +2.5, 0964 +2.1, 0963 +1.8.
- Middle: 0967 +1.1, 0966 +1.0, 0974 (base) +0.75, 0972 +0.6.
- Soft trio: 0968-0970 -3.7 to -4.5.
- Anchors flat, -0.84 to +0.07.
- Agreement with the user's grades (**human**):
  - Soft trio below every other frame: AUC 1.00.
  - Sharp over slight: 0.71. es_rel 0.14, machine 0.50.
- The base 0974 is graded slight by the user. The machine reading puts 0963-0967 at 6-8.5 px sharper than 0974. So the
  sharp frames beat every anchor and the soft trio loses to the 6 px anchor.
- The px scale cannot converge on this crop with this base.

park30sep b23, 18 judgements: c1 0.42, px absurd (0.4 to 530).
- Order: 0908 (base) > 0911 > 0907 > 0909 > 0910.
- The user's grades: 0908 and 0911 sharp, the other three slight. Sharp over slight AUC 1.00 (es_rel 1.00, machine 0.67).
- The crop is a black head plus grass: the grass stem is the only visible detail and it is at another depth.

park30sep 0854 / 0855, 21 judgements: 0855 well above 0854 (t +3.1 against -0.5).
- The machine reading says 0855 is 9.5 px softer.
- The crop has no detail, so neither the fit nor the machine reading means anything.
- The burst has no human grade.

Levels:
- The noise_bands `tag` (old af_field verdict) is "sharp" on every rated frame except 0910. It has no information here.
- merged11 levels were not re-run in this bounded check: open.

## 6. Q4 and Q5: presentation and recommendations

Served crops, inspected (re-rendered with the pipeline; 200 % sheets in the scratch folder):
- b9: a light, textured eye region. The base against anchor 3 is visible at 200 %. The frame pairs are subtle but
  visible.
- b34: a near-black crow head with one catchlight (mean luma 38). The registered frame crops can sit about 50 sensor px
  apart on the eye (0965 against 0972): the head pose differs, and the template on a dark crop matches mostly
  low-frequency shape.
- b23: a black body and grass (mean luma 31).
- 0854: a uniform grey-blue patch (the AF box on smooth plumage or background).

Denoise strength is not the cause:
- The served frames keep a high-pass luma noise of 6-8 levels. The shrink is mild (J 2, k 0.5).
- The 480 px crop is large enough on b9.
- The limit is content and exposure.

Recommendations, in order of value (each with its test):

1. **Content gate before rating.** At burst open, compute the base crop's G1 x G2 cross power. The machine reading
   already does this (`cross_radial`). Require at least 5 bins with z >= 3 above 0.06 cycles per sensor px, else mark
   the burst "no detail at this part" and try the next part in PART_ORDER (eye, zone, AF box). Then show the base
   against anchor 4.2 and anchor 6, twice each, as the first four pairs.
   - If the user picks the base in fewer than 3 of 4, mark the burst unresolvable and skip it.
   - Test: on the four bursts here, the gate must pass b9 and stop 0854. It should also stop b23 and b34 unless they
     fall back to a part with detail.
   - Kill: if the gate passes fewer than half of the set's bursts, the crops need a different part policy first.
2. **One exposure gain per burst** for dark subjects, the same for every item:
   - Scale the linear crop so that the base crop's 90th percentile of luma lands at about 0.45 before the fixed tone
     LUT.
   - This is not the per-crop stretch of pr2: one number per burst, applied identically.
   - Test: mean luma of b34 and b23 rises from 31-38 to about 90-110, and the repeat consistency on these bursts rises.
3. **Base and anchor scale.**
   - Choose the base after the first round: the frame with the highest BT strength after K_MIN judgements per frame,
     or, before any judgement, the frame with the smallest Registered Spectral Ratio D (b34: 0965 or 0967, not 0974).
     Rebuild the anchors once, as new items.
   - Replace `D_BASE = 0` with a fitted D0 per burst: profile likelihood over D0 in 0.5-6 px, as in the prototype
     `profile`.
   - Test: c1 > 0.3 on b34 after a re-rate.
4. **Anchor ladder by noise.**
   - Anchors 1.0 and 1.5 px drew 52 % ties against the base and two inverted picks. Their predicted contrast loss at
     0.1 cycles per px is 1-3 %.
   - Below ISO 3200: keep {1.0, 1.5, 2.1, 3, 4.2, 6}.
   - From ISO 3200: use {1.5, 2.1, 3, 4.2, 6, 8.5}, still about 0.5 log2 apart, which is 1.6 W75. That spacing is right
     for W75 0.31.
5. **White anchor noise.**
   - Shape the top-up noise by sqrt(max(1 - |H(f)|^2, 0)) in the Fourier domain of each plane. Scale it by the local
     sqrt(a m + b) (the variance stabiliser), so that the anchor noise spectrum equals the frames' flat one.
   - Test: on the served pictures, anchor high-pass luma noise within 3 % of the frames', and the radial power bins
     above 0.2 cycles per px within 5 %.
6. **Fewer silent repeats.**
   - Set MAX_PAIR to 1 for the adaptive picker and keep only the planned 5 % repeat draws. The 36 % repeats here cost
     about a third of the judgements for little information.
   - Skip frame pairs whose predicted |t_i - t_j| under the current fit is below 0.3 logit after both frames have
     K_MIN judgements: P(correct) is under 0.57 and a tie is likely.
7. **Stopping rule.**
   - Per frame: stop at a grade posterior >= 0.9, or se(log2 D) <= 0.25, or 10 judgements.
   - Per burst: stop when the calibration pairs fail (item 1), or when 10 consecutive judgements changed no frame's
     most likely grade and the c1 bootstrap 80 % band excludes 0.3.
   - Expected effect on b9: it would have stopped at about 40 judgements, not 58 (first-half px already within
     0.4 px).
8. **Continue?**
   - Yes for bursts like b9.
   - Not as is for dark or featureless crops.
   - Bump the pipeline to pr5 with items 1-5, then rate on. Keep the b9 and the b34 soft-trio judgements. Treat the b23
     and 0854 judgements as presentation-limited.

## 7. Derived, checked, measured, guessed

- Measured (**human** picks):
  - Repeat consistency, tie rates, response times.
  - Model-free anchor tables.
  - The per-burst fits and their agreement with the earlier grades.
- Checked numerically:
  - Anchor noise PSD ratios on the plane grid.
  - Served-picture luma statistics and radial power (re-render).
  - Disc OTF values.
- Derived: the visibility limit D of about 0.40 / f_v (20 % contrast-loss threshold, a guess for the threshold value).
- Guessed:
  - The exposure target 0.45.
  - The content-gate thresholds (5 bins, z 3, 0.06 cycles per px).
  - The 0.3-logit skip threshold.
  - All three need one check on the set's first 10 bursts.
- Not done: merged11 levels for these frames.
