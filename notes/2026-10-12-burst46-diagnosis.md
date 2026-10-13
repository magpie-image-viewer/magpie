# Burst 46 (park1/101EOSR5): soft frames scored "likely", and how strict the levels should be

eagle, 2026-10-12. Runtime: magpie main (merged11, `field/merged.py`), crxfast portable build with the shrink export.
Labels: the user's HUMAN grades (854 set: rating scale v1, 835 usable rows; near-miss set: rating scale v2 in blur px,
13 bursts, 199 scored frames). Labels marked "agent" are eagle's own visual reading and are not ground truth.

## 1. Answer first

- Burst 46 of the viewer rooted at `park1/101EOSR5` is R52_0961-R52_0983 (23 frames, ISO 10000-12800, 343-500 mm,
  f/5.6-7.1, 1/1600 s). The soft frames R52_0962-0964 score p 0.42 / 0.35 / 0.42 = **likely**; the sharp frames around
  them score 0.91-1.00.
- Nothing is broken: every input ranks the burst correctly. The soft frames land in "likely" because the model's p is
  P(the user grades the frame sharp) calibrated on the 854 set, where frames at p 0.34-0.67 are graded slight or sharp
  (ISO 1600-5000: very soft 1, soft 4, slight 42, sharp 53; ISO >= 6400: 0, 1, 15, 16). At ISO 10000 the noise term adds
  +0.63 logit and shrinks the box weights, so a soft frame reads "average".
- No weight set fixes it without a cost. Dropping the noise prior (`nonoise`) is neutral on the 854 ranking and moves only
  R52_0963 to unsure. The fix that works is a **stricter cut**: sharp >= 0.75 and likely >= 0.45 puts R52_0962-0964 at
  unsure (= soft grade) and R52_0968-0969 at likely. It costs 3.5 points of exact level agreement on the 854 set and
  4 points on the near-miss set.
- Do not let the AF box defer to the Subject Fusion. Full deferral loses binary pair accuracy on the 854 set:
  -0.054 [-0.168, -0.001]. A **veto** (p = min(box, zone)) is neutral within the CI (-0.008 [-0.050, +0.010]) and slightly
  stricter. Offer it as a user switch, off by default.
- Sensor-anchored levels: the user's v2 grades (blur px with the Airy disc in quadrature) put the Sharp limit at
  **p 0.84**. The v1 grades on the 854 set put it at p 0.57, so the v2 standard is clearly stricter. Under the v2
  calibration, 72 of the 471 frames at the sharp level on the 854 set have an estimated blur above the effective Sharp
  limit.
- Recommendation: express the sharp cut as a px limit through a Blur Estimate (Section 6), set the default to the 0.75 / 0.45
  cuts now, offer "strict" = 0.82 / 0.45, and collect more v2 soft grades before calibrating the Slight / Soft limits in px.

## 2. Identifying the burst

`field/burst.py group()` was run on the af_field table of the whole park1 shoot (7389 rows):
- Rooted at `park1` (both folders): R52_0961-0964 are burst 223 (R52_0961-0983). Burst 46 there is R52_7288-7291
  (100EOSR5, 4 frames).
- Rooted at `park1/101EOSR5`: burst 46 = R52_0961-R52_0983, 23 frames. This matches the user's open frames R52_0961-0964.
  The shipped levels show the alternation: sharp, likely x3, then sharp.

## 3. Per-frame AF-box breakdown (merged11 runtime)

Shipped form: logit = bias + w_noise Ln + sum (w + w' Ln) z. Ln = clip(log2(rb_sn / 2.100), -0.211, 2.089). Each line
below lists the term contributions. Model main on every frame. No J5, no No-Edge, no Noise Ceiling: rb_sn 5.6-8.2,
below the ceiling of 8.94. RAW Edge Width state edge. Frame Noise step 1 (the frame's own slope).

| frame | p / level | bias+noise | fa_p | tile75 | r2post | z2 | x_E | rb_sn |
|---|---|---|---|---|---|---|---|---|
| 0961 | 0.997 sharp | +0.90 | +0.59 | +1.24 | +2.54 | +0.34 | +0.32 | 5.64 |
| 0962 | 0.420 likely | +0.90 | -0.46 | -0.14 | -0.20 | -0.46 | +0.04 | 5.72 |
| 0963 | 0.353 likely | +0.92 | -0.57 | -0.21 | -0.15 | -0.61 | +0.01 | 5.89 |
| 0964 | 0.420 likely | +0.94 | -0.59 | -0.14 | -0.01 | -0.60 | +0.09 | 6.05 |
| 0965 | 0.955 sharp | +0.95 | -0.17 | +0.09 | +1.96 | -0.10 | +0.33 | 6.16 |
| 0968 | 0.675 sharp | +0.93 | -0.70 | -0.09 | +0.66 | -0.38 | +0.32 | 5.94 |
| 0969 | 0.733 sharp | +0.94 | -0.72 | -0.03 | +0.88 | -0.38 | +0.32 | 6.05 |
| 0976 | 0.997 sharp | +1.11 | +0.16 | +0.18 | +3.46 | +0.57 | +0.36 | 7.99 |

All 23 frames are in `<scratch>/eagle-b46/af/frames.csv`; the script that prints the breakdown is
`notes/eagle/proto/2026-10-12-b46-explain.py`. Effective weights at R52_0963 (Ln 1.49) against Ln 0:
- fa_tile75: 0.33 against 1.33 (the w' term takes 75 % of it);
- fa_p: 0.65;
- r2post: 1.29;
- z2: 0.56;
- x_E: 0.11.

Agent reading of the 100 % crops (eagle's eye; not ground truth):
- 0961 and 0973-0983 are sharp (feather barbs resolved).
- 0962-0964 are soft, about 3-5 px.
- 0965-0972 are slight; 0968-0969 are the softest of them, with the head turning.

### Which terms hold the soft frames at "likely"

1. **The noise prior (w_noise Ln = +0.62 to +0.66).** This is the largest single term on the soft frames. The bias plus
   the noise term is +0.90 to +0.94, against a final logit of -0.32 to -0.61. On the fit set the noise effect is a base
   rate: noisy frames of the 854 set were more often graded sharp. It is not evidence about this frame.
2. **The evidence weights shrink with the noise.** The box steepness separates the soft frames well (fa_tile75 0.17-0.19
   against 0.28-0.37 on the sharp frames), but it enters at a quarter of its weight at Ln 1.5.
3. **Standardisation on the 854 population.** The RAW Detail of the soft frames (-0.75 to -0.81) sits at the 854 mean
   (mu -0.749), so it contributes about 0. An "average" frame of the 854 set is sharp 61 % of the time.
4. **The AF box covers the background and the branch.** The 568 x 568 px AF box of 0961-0966 holds about 40 % defocused
   background and 15 % branch and claws (see the crops). This area dilutes the RAW Detail of every frame alike: it
   compresses the scale and does not change the ranking. Tile coverage is fine (rb_tiles 8-11 of 11-13 edge tiles).
5. **RAW Edge Width saturates.** x_E is 1.318 (s = 0.40 px, the prior floor) on every frame from 0965 on, sharp or slight.
   On 0962-0964 it reads s 0.78-1.12 px (disc 3.1-5.0 px), which is the right answer, but its weight is 0.065-0.11.
6. **The cut lines.** R52_0963 is 0.013 above the likely cut 0.34. R52_0968 is 0.005 above the sharp cut 0.67.
7. Not involved: the J5 fallback, No-Edge, the Noise Ceiling, Frame Noise fallbacks.

## 4. Subject mode (Subject Fusion) on the same frames

Method: in process, `af_viewer.track_subject` followed by `track.measure_zone`, merged11 runtime. The tracked box is
approximated by the AF box grown 2.5x. No class prior, Part Stage off. The viewer's own tracked box may differ.

| frame | zone p (level) | zone rb_sn | Ln | bias+noise | r2post (value: term) | tile75 term |
|---|---|---|---|---|---|---|
| 0961 | 0.991 (sharp) | 6.68 | 1.67 | +1.00 | -0.30: +1.47 | +0.34 |
| 0962 | 0.328 (unsure) | 4.63 | 1.14 | +0.77 | -0.92: -0.54 | -0.16 |
| 0963 | 0.180 (unsure) | 4.89 | 1.22 | +0.81 | -0.95: -0.64 | -0.30 |
| 0964 | 0.803 (sharp) | 4.86 | 1.21 | +0.80 | -0.28: +1.51 | +0.06 |
| 0965-0972 | 0.56-0.997 | 4.8-6.1 | | | | |

Why the zone helps on 0962-0963:
- The zone lies on the bird (body and wing), with no dark background. Its noise sigma is lower (4.6-4.9 against 5.7-6.0),
  so the noise prior is 0.13 lower and the box weights are larger.
- Without the background and branch, the zone's RAW Detail sits below the 854 mean (z -0.43 / -0.50).

It is not reliably right:
- 0964 scores 0.80 (the zone lands on a wing edge).
- 0965-0972 score 0.94-0.98, against 0.68-0.95 on the AF box.
- 0973-0983 found no mask with the grown box.

The Subject Score (the older `classify_subject`) calls even the sharp frames 0966-0972 soft or unsure, so it does not
discriminate here.

Crops (embedded JPEG at 100 %; red = AF box, green = subject zone, blue = detection box), in
`$MAGPIE_DATA/_scratch/eagle-b46/crops/`:
- `R52_0961_afbox.png`, `R52_0961_subjzone.png`, `R52_0961_context.jpg`: sharp.
- `R52_0963_afbox.png`, `R52_0963_subjzone.png`, `R52_0963_context.jpg`: soft.
- The same three files for 0962, 0964, 0965 and 0968; `R52_0976_afbox.png` and `R52_0976_context.jpg`.
- `b46_montage_100pct.jpg`: a 300 px tile at 100 % of every frame, with p and level.

## 5. Weight candidates (854 LOBO, the near-miss set with the final fit)

Protocol of the merged11 refit: L2 lambda 5, ISO >= 1600 fit rows, burst bootstrap. The base model reproduces z854 'new'
to 3e-15. Script: `notes/eagle/proto/2026-10-12-b46-strictness.py`.

- **base** (merged11):
  - 854 set: pooled 0.919, binary 0.927, ordinal 0.901, level BA 0.544, exact 0.628.
  - Near-miss set: binary 0.846 (747 pairs), AUC 0.857, BA 0.575, exact 0.724.
- **nonoise** (w_noise 0, refit; bias 0.531):
  - 854 set: pooled -0.001 [-0.005, +0.003], binary -0.001 [-0.004, +0.005], ISO >= 6400 binary +0.009
    [+0.000, +0.035], BA 0.554.
  - Near-miss set: binary -0.003 [-0.011, +0.006], BA 0.558.
  - Burst 46: 0962 0.36, 0963 0.30 (unsure), 0964 0.37, 0968 0.65 (likely).
  - Neutral. It removes a base-rate term the physics does not justify, but it is not the fix.
- **detail** (shipped weights, user balance +1 in the two noisiest bands):
  - 854 set: neutral (binary +0.002 [-0.004, +0.007]).
  - Near-miss set: BA 0.450; 11 more frames at the sharp level, purity 0.794. Rejected.

Conclusion: the within-burst ranking is already right (every input orders burst 46 correctly). No weight change moves
0962-0964 out of "likely" without moving the cut.

## 6. Sensor-limited levels (the user's direction: absolute, physical, stricter)

### 6.1 How far the current levels are from a sensor-limited definition

The sensor-limited definition is the Blur Scale: Sharp means a blur disc of at most sqrt(1.5^2 + airy^2) px. The Airy disc
is airy = 4 x 0.42 x 0.55 um x N(1 + m) / pitch: 1.2-1.6 px on burst 46, so the effective Sharp limit is 1.94-2.19 px.

- **Near-miss set** (v2 grades, which are the user's sensor-limited judgement): 26 of the 149 frames at the sharp level
  are graded slight or worse, so their blur is above the effective Sharp limit (purity 0.826).
  - ISO >= 10000: 15 of 87; ISO 1600-8000: 10 of 54; ISO < 1600: 1 of 8.
  - No frame at the likely level is graded soft.
- **854 set** (v1 grades): 48 of the 471 frames at the sharp level are graded not sharp (ISO 1600-5000: 39 of 302,
  ISO >= 6400: 9 of 119).
  - Under the v2 calibration (the Blur Estimate below), 72 of the 471 have an estimated blur above the effective Sharp
    limit; 58 of these 72 were graded sharp on v1. By ISO: 62 at 1600-5000, 10 at >= 6400.
  - Of the 132 frames at the likely level, 85 are above the effective Sharp limit, as the level intends.
- **Burst 46** (Blur Estimate, v2 calibration):
  - 0968 and 0969 (sharp level) read 2.39 and 2.32 px against a limit of 2.06, so they are above the Sharp limit.
  - 0962-0964 (likely) read 2.69-2.78 px, below the Slight limit of 3.3 px. The user and the agent eye both call them soft.
  - RAW Edge Width reads 3.1-5.0 px on 0962-0964.

### 6.2 The Blur Estimate

An ordered logit of the grade on the Fusion logit, with the grade limits fixed in px:
- P(blur <= t) = sigmoid((t - mu) / s), with mu = a - b x logit and t_k = log2 sqrt(L_k^2 + airy^2), L = 1.5 / 3 / 6 px.
- The Airy disc comes from each frame's own N, focal length, focus distance and pitch (the file's tags).
- The fitted px scale is 2^mu: the median blur estimate.

Fits:
- Near-miss set (v2): a 1.377, b 0.161, s 0.186. The Sharp limit at the median Airy disc (2.16 px) falls at
  **p 0.84**; the Slight limit (3.38 px) at p 0.087.
- 854 set (v1): a 1.176, b 0.234, s 0.280. The Sharp limit falls at p 0.57; the Slight limit at p 0.078.

What the fits mean:
- The Sharp limit is well supported on the v2 data (137 sharp against 59 slight).
- The Slight / Soft limit is not: the v2 data hold 4 soft frames and no very soft frame.
- A single slope does not match the shipped likely cut (0.34). That cut was fitted for balanced accuracy over the four v1
  grades, not for the px limits.

Applied across sets, the levels lose balanced accuracy:
- Fitted on the near-miss set and applied to the 854 set: BA 0.474-0.487 (q 0.5-0.7), against 0.544.
- Fitted on the 854 set and applied to the near-miss set: BA 0.50-0.61, against 0.575.
- The cause: the two grading standards differ, and the Airy term barely varies (854 set: airy disc 1.52-2.22 px, p10-p90).

In practice the Blur Estimate is a monotone re-labelling of p, plus an aperture shift. Its value is that the slider reads
in px, not that it adds accuracy.

### 6.3 Stricter cuts (p-cut grid; shipped 0.67 / 0.34)

Two cut columns, then the 854 set (LOBO p) and the near-miss set (shipped p), and the burst 46 result.

| sharp / likely | 854 exact / BA | 854 purity / reach | 854 frames down (graded sharp) | NM exact / BA | NM purity / reach | NM down (graded sharp) | burst 46 |
|---|---|---|---|---|---|---|---|
| 0.67 / 0.34 | 0.628 / 0.544 | 0.898 / 0.828 | 0 | 0.724 / 0.575 | 0.826 / 0.898 | 0 | as reported |
| 0.75 / 0.34 | 0.606 / 0.549 | 0.924 / 0.763 | 49 (33) | 0.709 / 0.581 | 0.841 / 0.847 | 11 (7) | 0968-69 likely; 0962-64 likely |
| **0.75 / 0.45** | 0.593 / 0.536 | 0.924 / 0.763 | 78 (43) | 0.683 / 0.552 | 0.841 / 0.847 | 18 (9) | **0962-64 unsure, 0968-69 likely** |
| 0.82 / 0.45 | 0.521 / 0.517 | 0.947 / 0.624 | 163 (114) | 0.683 / 0.589 | 0.905 / 0.766 | 40 (20) | same as above |
| 0.90 / 0.50 | 0.407 / 0.469 | 0.954 / 0.442 | 280 (214) | 0.543 / 0.531 | 0.937 / 0.540 | 86 (57) | also 0970-72 likely |

Frames moved down, by ISO:
- 0.75 / 0.45: 854 set 58 (1600-5000), 20 (>= 6400); near-miss set 1 (< 1600), 3 (1600-8000), 14 (>= 10000).
- 0.82 / 0.45: 854 set 126, 37; near-miss set 1, 9, 30.

Sharp purity by ISO at 0.82 / 0.45:
- 854 set: 0.929 (1600-5000), 0.955 (>= 6400).
- Near-miss set: 0.889 (1600-8000), 0.922 (>= 10000).

Reading:
- The sharp cut is where the v2 and v1 standards differ. The v2 grades want about 0.82-0.84, the BA optimum of the v1
  grades is about 0.67.
- Raising the likely cut to 0.45 is what burst 46 needs. On both human sets it costs agreement, because frames at
  p 0.34-0.45 are mostly graded slight there.
- So the user's burst-46 judgement is stricter than his own earlier grades. That supports a user-set strictness, not a
  single refit.

Proposal:
- Default **0.75 / 0.45 / 0.10**.
- Preset "strict" **0.82 / 0.45 / 0.10** (measured above; the v2 Sharp limit calibrates to 0.84).
- Preset "lenient" 0.67 / 0.34 / 0.10 (merged11 as shipped).
- Show each sharp cut in px through the Blur Estimate, at the frame's own Airy disc.
- Refit the px mapping once 30 or more v2 soft or very soft grades exist.

Kill criteria:
- A preset whose near-miss sharp purity is not above 0.826, or whose 854 exact level agreement falls below 0.55, is not
  offered as the default.
- The Blur Estimate px readout is dropped if a LOBO refit on v2 grades moves the p of the Sharp limit by more than 0.05
  between bursts.

### 6.4 A hard cap from a direct px reading: rejected

RAW Edge Width as a blur disc (4 s) does not sit on the user's px scale:
- On the 854 set, frames graded sharp have a median disc of 4.4 px (slight 5.7, soft 7.6).
- 401 of the 471 frames at the sharp level would exceed the effective Sharp limit.
- On the near-miss set the median disc is 4.0 px for sharp and 4.9 px for slight. Binary pair accuracy is 0.714;
  21 % of frames sit at the 0.40 px floor.

Real edges are not steps, and the pooled widths take in bokeh. It is a ranking cue inside a burst (it is right on burst 46),
not an absolute cap.

## 7. Defer to the subject?

Subject Fusion (zone p) on the human sets. Script: `notes/eagle/proto/2026-10-12-b46-defer.py`; subject runs
`subj854.jsonl` and `subjNM.jsonl`. A zone p was found on 510 of 835 frames of the 854 set and 69 of 199 frames of the
near-miss set. Levels differ between the box and the zone on 196 and 19 of these frames.

Rows where both p exist, pooled AUC: 854 set, box 0.930 against zone 0.901; near-miss set, box 0.867 against zone 0.807.

- **D1 defer** (p = zone p whenever a zone p exists):
  - 854 set: binary 0.873 (-0.054 [-0.168, -0.001]), AUC 0.892, sharp purity 0.860; 161 frames up, 35 down.
  - Near-miss set: +0.011 [-0.013, +0.047], purity 0.799.
  - Rejected.
- **D2 defer only on level disagreement**:
  - 854 set: -0.058 [-0.139, -0.014].
  - Near-miss set: -0.005.
  - Rejected.
- **D3 veto** (p = min(box, zone)):
  - 854 set: -0.008 [-0.050, +0.010]; purity 0.904 against 0.898; reach 0.791 against 0.828. 35 frames move down (13 at
    ISO 1600-5000, 22 at >= 6400), 20 of them graded sharp.
  - Near-miss set: -0.004 [-0.011, +0.000]; purity 0.842 against 0.826; 5 frames down, none graded sharp.
  - Burst 46: 0962 0.33 and 0963 0.18 become unsure; 0964 stays 0.42.
  - Acceptable as a user switch ("Subject veto"), default off. The zone p is noisier than the AF box p (smaller region,
    fewer tiles), which matches the eye-zone finding of 2026-10-12 section 9.2.

## 8. Sliders for the manual weight page

| control | what it changes | range | default |
|---|---|---|---|
| Sharp limit | sharp cut on p, shown as a px limit through the Blur Estimate (the Airy disc added in quadrature) | p 0.60-0.95 (about 1.0-2.5 px) | 0.75 (strict 0.82) |
| Slight / soft cut | likely cut on p | 0.25-0.60 | 0.45 |
| Soft / very soft cut | unsure cut on p | 0.05-0.25 | 0.10 |
| Noise prior | scales w_noise (0 = the no-noise-prior fit; the intercept of the nonoise fit is 0.531) | 0-1 | 1 (shipped) |
| Edges / Detail balance per RAW-noise band | the existing four balances b | -1 to +1 | 0 |
| Box weight at high noise | scales the w' Ln of fa_tile75 (1 = shipped -0.672; 0 = no shrink with noise) | 0-1 | 1 |
| RAW Edge Width weight | multiplier on the x_E weight | 0-4 | 1 |
| Subject veto | p = min(AF box p, Subject Fusion p) when a subject zone exists | on / off | off |
| Noise Ceiling | rb_sn above which a no-edge frame is overnoise | 6-12 | 8.94 |

The p cuts are exact. The px labels are the v2 calibration and approximate, valid for the Sharp limit only until more
soft v2 grades exist.

## 9. Checks and caveats

- Checked numerically:
  - The base LOBO reproduces z854 'new' (max |diff| 3e-15).
  - The af_field output on the burst reproduces the whole-shoot p_new values (for example R52_0962 0.41999 both).
  - The Blur Estimate fit was run on both sets.
- The subject runs approximate the viewer's tracked box. The viewer's own zone on burst 46 may differ, which may explain
  why the user saw the subject score as correct.
- The near-miss Blur Estimate is fitted in sample (199 frames, 13 bursts). Its Sharp-limit p (0.84) is an estimate; a
  LOBO refit is the next check.
- The 854 grades are scale v1 and were not given against px; the near-miss grades are v2.

Scratch: `<scratch>/eagle-b46/` (af, af_nm, subj*.jsonl, strict.json, defer.json, crops).
