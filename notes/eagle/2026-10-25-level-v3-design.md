# Level v3: one-shot blur from Box Edges + Spectral Cutoff (eagle, 2026-10-25)

Design note for magpie. No runtime change; uncommitted. Labels: card stacks = Burst Octaves peak (**owner-endorsed reference, not
per-frame ratings**); 42 clean u_geo stacks (**human-derived** geometry: focus steps + owner picks); pairs H, C, P (**human**, 1478);
N near-miss grades (**human**, 134 local frames); diag frames (**human**, acceptance only, never used to choose). Scenes are agent-inferred.
Prototype: `notes/eagle/proto/2026-10-25-level-v3.py`. Scripts and outputs: `<magpie-data>/eagle-level-v3/` (a_build, b_ladder,
c_forward, e_fit, f_pairs, g_diagdbg, h_edist; tables ladder.md, forward.md, eval.md, pairs.md; constants.json).

## 1. Answer

1. **The new number works as a ranking and a sharp-vs-soft separator.** u_abs = posterior median of the blur given Box Edges (two-pass)
   and Spectral Cutoff, each through its own forward model, noise drift removed label-free from the ISO ladder. Card stacks (held out of
   every fit), sharp v soft AUC of S: **0.978 [0.96, 0.99]** vs merged27 0.851 [0.77, 0.92]; at ISO 51200 **0.861 [0.70, 1.00]** vs
   0.338. Peak within one frame 0.93 vs 0.41; falloff rho 0.95 vs 0.36. First pair check (stored Box Edges, all 1478 pairs): S agreement
   **82.2 % vs 68.2 %**, paired +14.0 [+8.2, +19.2]; no band is below merged27 (lowest: < 1600 +2.4 [-0.4, +4.9]).
2. **The absolute level does not pass the diag cases.** On the stack-calibrated scale the owner-sharp eye boxes read 0.5 to 2.7 octaves
   over the limit (median +1.72); Cases 2, 4 (level part), 5, 6, 7, 8 fail; Case 3 (0805 soft) now passes; every diag ORDER passes. No
   band set fixes it: a Sharp cut loose enough for 86 % of the eyes calls every N owner-soft frame Sharp (section 6). This is the eye-box
   content floor of 5bm/5bq, unchanged by the retirements: merged27 passed those cases only through the retired edge path (ew_s pin and
   se credit). **Pre-registered kill rule (any diag case failing) fires for the level bands; it does not fire for the number or the
   rank.** Recommendation: build u_abs and S (number, ranking, uncertainty, Level Evidence) behind a switch, keep the shown level on
   merged27 until the owner decides how the eye-box conflict is resolved (section 9, decision 1).
3. **Spectral Cutoff is not noise-de-biased.** Same scene, same focus step, near focus it reads blurrier by +0.17 / +0.33 / +0.82 /
   +1.39 log2 at ISO 6400 / 12800 / 25600 / 51200 (vs 1600-3200); it fits 0.218 x max(0, Ln)^2. It is also exposure-blind in the
   wrong direction: sn_ref is the noise at a reference exposure, so an underexposed frame (R52_2706) still reads soft. Its falloff is
   slow because it is pinned at the green Nyquist near focus at low noise (local slope 0.06 log2 per octave of blur for u_t < 1.6, 0.63
   beyond): it has no resolution near the peak below ISO ~6400 and gains some only as noise unpins it.
4. **Edge Steepness adds nothing; drop it.** Card AUC 0.978 without vs 0.977 with, within-1 identical; old stacks within-1 0.83 vs 0.81.
   Same grids as Box Edges, errors shared. **Detail Contrast (fa_p): drop.** At fixed blur on the ladder its scatter is 0.8 to 9.6 log2
   and its noise drift reaches +4 log2.
5. **Level Evidence** (option A as the owner chose: noise-limited = fine-band SNR z_f < 3 AND sn_ref > 8.94) replaces the prior-only
   fallback. On the data: card in-focus frames 43 measured / 0 blur-evidenced / 1 noise-limited (ISO 51200); all diag frames measured;
   168 of 1478 pairs touch a noise-limited frame. The per-frame sigma_u (posterior sd x 1.57) is calibrated on the stacks to rms z
   0.77 / 1.00 / 1.14 (near / mid / far).

## 2. Problem

Quantity: u = log2 of the frame's total blur as an equal-disc diameter in sensor px, u = log2 hypot(D_lim, D_def), D_lim = max(D_PIX
0.9, airy) (airy = 0.958 um x N / pitch, from EXIF; diffraction only past the DLA), D_def the defocus or other blur. S = 100 x
2^-max(0, u_abs - u_lim) keeps its meaning: 100 at the system limit, 50 at twice the limit blur. Per frame we know: Box Edges
fa_tile75 (q75 tile steepness ~ 1 / edge width; missing when no tile qualifies), Spectral Cutoff raw_cut (G1 x G2 z >= 3 crossing,
capped at 0.25 cycles per px), Detail SNR fine tdf, sn_ref (Exposure Noise), box_src, aperture and pitch. Unknown: content (edge
contrast, spectral slope), which sets every reading's in-focus floor.

## 3. Inputs per noise regime

Measured on the 42 u_geo stacks (forward.md, two-pass arm; Ln = log2(sn_ref / 2.10)):

| reading | response near focus (u_t < 1.6), dx/du | beyond (u_t >= 2.5) | noise behaviour (ladder, near focus) | role |
|---|---|---|---|---|
| Box Edges (two-pass) | 0.46 [0.26, 0.88] (27 stacks) | 0.43, ceiling ~3.5 | reads sharper with noise: -0.12 / -0.25 / -0.33 / -0.37 at 6400-51200; scatter does not grow (ladder sd 0.10-0.15); coverage of in-focus frames 97 % at 6400, 52-68 % at 25600, 20-32 % at 51200 | carries the sharp end at every noise where it reads |
| Spectral Cutoff | 0.06 (pinned at Nyquist: 28 of 32 low-noise sharp frames) | 0.63 [0.55, 0.69] | reads blurrier: +0.17 / +0.33 / +0.82 / +1.39; scatter 0.28 -> 1.04 | carries the soft side always; the whole range where Box Edges is missing |
| Edge Steepness | 0.47 | -0.05 (flat) | far frames read sharp: -0.32 at 6400 (sn 3.8) to -2.03 at 51200 | adds nothing (section 1.4) |
| Detail SNR fine (tdf) | -0.33 | -0.40 | an SNR, falls with noise by design | Level Evidence only (z_f = 10^tdf >= 3) |
| Detail Contrast (fa_p) | 1.42 | 1.86 [-0.39, 3.29] | +0.9 to +4.0, scatter 0.8-9.6 | dropped |

**How they combine (picked: approach C below).** Each reading r has a forward model fitted on the u_geo stacks,
mu_r(u, Ln) = a_r + b_r u + d_r(Ln) (+ o_jpeg for the JPEG box), scatter sigma_r(Ln) = sqrt(s0^2 + (s1 max(0, Ln))^2), censored at
its pins: x_cut at exactly 2.0 means "at or below the Nyquist pin" (likelihood P(X <= 2 | u)); Box Edges at its ceiling means "at or
above". The noise drift d_r comes from the card ISO ladder (label-free: same scene, same focus step). Posterior on a grid of u with a
flat prior; u_abs = posterior median. The share of each reading is its Fisher information b_r^2 / sigma_r^2 where it responds: Box
Edges 1.11 at every noise; the cutoff 1.18 at Ln 0 but ~0 where pinned, 0.44 at ISO 51200 once unpinned. So the cutoff's share rises
by itself as Box Edges stops reading (missing tile) and as noise unpins the cutoff; where both read at high noise Box Edges keeps ~70 %,
which the card supports (Box Edges AUC 1.00 at 51200 where it reads, 3/7 frames). No ISO table and no extra noise weight.

Approaches weighed:

| approach | predicted failure | verdict |
|---|---|---|
| A. switch by noise band (Box Edges below sn X, cutoff above) | a cliff at X; throws away Box Edges where it still reads at 51200 | rejected |
| B. ridge / stacked regression of u on readings x Ln (weights) | readings saturate in opposite ranges; a linear blend averages a pinned cutoff into in-focus frames | rejected (5bs A4 lost the same way) |
| C. censored-likelihood posterior per reading (picked) | errors shared across readings (content) make the posterior sd too small: corrected by K_SIG 1.57 measured LOSO | recommended |

Constants (constants.json, two-pass arm, all 42 stacks; LOSO versions used for every number in this note):

| reading | a | b | o_jpeg | s0 | s1 | drift d(Ln) | ceiling | rows | source |
|---|---|---|---|---|---|---|---|---|---|
| Box Edges x_be = -log2 fa_tile75 | 1.768 | 0.389 | -0.063 | 0.369 | 0.000 | -0.199 max(0, Ln) | 3.49 (p97) | 271 | Tobit on u_geo; drift from 89 ladder pairs |
| Spectral Cutoff x_cut = -log2 raw_cut | 1.448 | 0.489 | 0 (RAW on every frame) | 0.425 | 0.207 | +0.218 max(0, Ln)^2 | pin 2.0 below | 447 | Tobit on u_geo; drift from 117 ladder pairs |
| K_SIG (posterior sd factor) | 1.57 | | | | | | | 447 | LOSO rms of the standardised error |

Synthetic check of the estimator (proto, 200 draws per row, readings drawn from known forward models with pin and ceiling): bias of
u_abs within +-0.10 log2 at sn_ref 2 / 6 / 12 and u 0.3-4.5; the posterior sd equals the empirical sd to 0.02-0.05 (checked
numerically). The forward models themselves are fitted, not derived; the drift forms (linear for Box Edges, quadratic for the cutoff)
were chosen from the ladder shape (derivation: the cutoff moves by 2 / beta per Ln with beta the local spectral slope at the
crossing, which falls as the crossing moves to lower frequencies where the system MTF flattens; that predicts the convex drift).

## 4. Spectral Cutoff at high noise (ask 2)

- ISO ladder (b_ladder.py; 8 scenes, reference = the scene's ISO 1600-3200 stack, same k): near focus +0.17 [32 pairs] / +0.33 [36] /
  +0.82 [31] / +1.39 [25] log2 at 6400 / 12800 / 25600 / 51200, robust sd 0.28 / 0.35 / 0.42 / 1.04; far frames +0.27 / +0.46 / +0.80 /
  +1.02. In-focus raw_cut medians 0.176 / 0.174 / 0.138 / 0.096 cycles per px. **It drifts; it is not noise-de-biased.** The quadratic
  drift term removes the mean; the 51200 scatter stays.
- Exposure: not testable on the card (fixed scene light per scene). Derived: the crossing depends on the content SNR at the frame's own
  exposure, which sn_ref does not see. R52_2706 (6.5 stops under) reads soft by the cutoff (5bw). The exposure-clean form is stage 2
  below.
- Falloff and resolution: "slow falloff" (14 frames) = wide range, but near focus at low noise it is flat (pinned). Its u resolution
  near the peak is sigma / slope = 0.42 / 0.06, i.e. none; at ISO 25600+ the pin lifts and it resolves about 1 octave. The
  censored likelihood says exactly that: a pinned cutoff only bounds u from above.
- Stage 2 (recommended, needs one stored field): cutoff deficit = log2(f_exp / f_cut), f_exp = the cutoff an in-focus system would
  reach given the frame's coarse-band G1 x G2 power and its noise line (the Resolvable Blur logic of 5bl). Noise- and exposure-de-biased
  by construction; replaces the ladder drift. The coarse bins are in the RAW step's raw_cx (since g20) but not carried into the score
  rows. Untested on real frames.

## 5. Level Evidence (ask 3)

| state | rule (frame's own measurements) | shown |
|---|---|---|
| measured | z_f = 10^tdf >= 3 (fine-band G1 x G2 detection SNR, null N(0, 1), 5bx) | S, level, range |
| blur-evidenced | z_f < 3 and sn_ref <= 8.94 | S and level (soft side), range |
| noise-limited | z_f < 3 and sn_ref > 8.94 (owner option A) | no S, no level: "not measurable at this noise"; still ranked |

- The prior-only S = b0 + b_Ln Ln (a direct noise penalty) and the median fill (a hidden credit) are gone: a frame's S comes only from
  its own readings through the forward models; a noise-limited frame gets no S at all.
- Option A and the owner's "sunny 25600" point: sn_ref is the noise at a reference exposure (flat inside a burst, set by body and ISO),
  so it cannot see a sunny scene. The sunny 25600 frame is rescued by the first condition: if its fine band is detected it is
  measured, whatever its sn_ref. The 8.94 boundary only decides between blur-evidenced and noise-limited for frames with no detected
  fine band.
- Per-frame uncertainty: sigma_u = posterior sd x 1.57. Calibration on the stacks (LOSO): near focus rms error 0.75, median sigma_u
  0.95 (rms z 0.77); mid 1.18 / 1.03 (1.00); far 1.04 / 1.30 (1.14). Typical sigma_u is 0.8-1.4 octave: the content floor dominates
  it. Level range: u_abs +- 1.645 sigma_u through S. "About the same" for two frames: |log2 S_a / S_b| < 1.645 sqrt(sigma_a^2 +
  sigma_b^2) is far too wide with these sigmas (content error is shared within a burst and cancels in a pair); for side-by-side use the
  quadrant sigma_d of the noise-confidence note, not sigma_u.
- Kill checks of the noise-confidence note on this design: owner-sharp diag frames noise-limited 0 (pass); card in-focus below 51200
  noise-limited 0 (pass); deep-soft at ISO <= 3200 noise-limited 0 (by construction).

## 6. Prototype results (ask 5)

Card stacks (44, two-pass arm, no Edge Steepness; forward fit on the old stacks only, ladder drift leave-one-scene-out):

| ISO | stacks | sharp/soft | AUC S v3 [stack CI] | AUC S m27 [CI] | within-1 v3 / m27 | rho v3 / m27 | in-focus Sharp / >= likely v3 | m27 | soft at >= likely v3 / m27 |
|---|---|---|---|---|---|---|---|---|---|
| 800 | 3 | 3/43 | 1.000 | 0.915 [0.86, 1.00] | 1.00 / 0.33 | 0.96 / 0.36 | 67 / 100 % | 0 / 67 | 0 / 9 |
| 1600 | 5 | 5/72 | 0.997 [0.99, 1.00] | 0.944 [0.85, 1.00] | 1.00 / 0.60 | 0.98 / 0.69 | 0 / 20 | 0 / 80 | 0 / 3 |
| 3200 | 4 | 4/57 | 1.000 | 0.982 [0.95, 1.00] | 1.00 / 0.50 | 0.96 / 0.33 | 0 / 25 | 0 / 75 | 0 / 2 |
| 6400 | 8 | 8/113 | 0.996 [0.99, 1.00] | 0.960 [0.93, 0.99] | 0.88 / 0.50 | 0.93 / 0.48 | 0 / 25 | 25 / 88 | 0 / 4 |
| 12800 | 9 | 9/132 | 0.987 [0.96, 1.00] | 0.901 [0.79, 0.99] | 0.89 / 0.44 | 0.95 / 0.43 | 0 / 56 | 33 / 67 | 0 / 5 |
| 25600 | 8 | 8/113 | 0.962 [0.90, 1.00] | 0.884 [0.73, 0.98] | 1.00 / 0.38 | 0.96 / 0.23 | 0 / 50 | 25 / 75 | 0 / 4 |
| 51200 | 7 | 7/103 | 0.861 [0.70, 1.00] | 0.338 [0.03, 0.73] | 0.86 / 0.14 | 0.95 / -0.42 | 29 / 43 | 14 / 29 | 0 / 2 |
| all | 44 | 44/633 | 0.978 [0.96, 0.99] | 0.851 [0.77, 0.92] | 0.93 / 0.41 | 0.95 / 0.36 | 9 / 43 | 18 / 68 | 0 / 4 |

Old u_geo stacks (42, leave one scene out): AUC S 0.977 [0.95, 0.99] vs 0.882 [0.79, 0.96]; >= 25600 0.909 [0.75, 0.97] vs 0.637
[0.30, 0.96]; within-1 0.83 vs 0.74; rho 0.94 vs 0.90; in-focus Sharp 75 % (m27 91 %), soft at >= likely 6 % (m27 28 %); u_abs - u_t
in focus median -0.08, rms 0.55 (53 frames); all frames rms 1.01 (447). Stored vs two-pass Box Edges: the same to within 0.01 AUC and
one stack of within-1 everywhere (eval.md); the two-pass gain is in coverage, not in this level.
Without the no-Box-Edges cap: one more Sharp in-focus frame at 51200 (29 -> 43 %), nothing else moves.

**Level on the stack scale (e = u_abs - u_lim, octaves; h_edist.py):** card peak q10/q50/q90 +0.42 / +1.34 / +2.65; card k >= 4 +3.82 /
+6.13 / +6.74; old in-focus -0.31 / +0.03 / +0.91; N owner-sharp -1.13 / -0.37 / +0.27, slight -0.54 / +0.20 / +1.39, soft (4) +0.76 /
+1.04 / +1.16; diag owner-sharp eyes +0.53 / +1.72 / +2.67; 0805 +3.75. Share called Sharp at a cut e <= t:

| t (S cut) | diag eyes | N sharp / slight / soft | card peak / k=2 / soft | old in-focus / soft |
|---|---|---|---|---|
| 0.43 (74, today) | 7 % | 94 / 65 / 0 | 11 / 0 / 0 | 75 / 2 |
| 1.0 (50) | 21 | 100 / 85 / 50 | 34 / 9 / 0 | 91 / 6 |
| 1.5 (35) | 36 | 100 / 91 / 100 | 52 / 25 / 0 | 98 / 11 |
| 2.0 (25) | 64 | 100 / 100 / 100 | 61 / 36 / 1 | 100 / 18 |
| 2.7 (15) | 86 | 100 / 100 / 100 | 91 / 55 / 4 | 100 / 32 |

The N grades and the old stacks agree with the stack scale (N AUC sharp v rest 0.735 vs m27 0.516; within-burst graded pairs 72.3 %
vs 52.3 %, 460 pairs); the diag eye boxes sit 1.5-2 octaves higher. The card peak frames sit between (no owner level grades exist for
them; the card was shot at f/4, 280 mm wide open).

**First pair-set check (stored Box Edges, not two-pass; f_pairs.py; constants LOSO by scene where the scene is in the u_geo stacks):**

| set | band | v3 S (noise-limited = tie) | m27 S | v3 - m27 [scene CI] | m27 rank logit |
|---|---|---|---|---|---|
| H | 6400-12800 | 84.3 [78.2, 89.9] (575) | 67.8 | +16.5 [+8.4, +25.9] | 85.6 |
| H | >= 25600 | 74.7 [70.5, 82.4] (533) | 58.5 | +16.1 [+8.6, +23.4] | 83.3 |
| C | < 1600 | 87.6 [83.5, 92.7] (113) | 85.8 | +1.8 [-0.7, +4.0] | 92.9 |
| C | 1600-5000 | 91.5 [85.0, 95.2] (136) | 89.0 | +2.6 [-1.6, +10.4] | 93.4 |
| C | 6400-12800 | 79.2 (12) | 70.8 | +8.3 | 83.3 |
| C | >= 25600 | 84.7 [50.0, 91.7] (62) | 67.7 | +16.9 [+0.0, +18.6] | 93.5 |
| P | all | 97.9 [95.9, 100.0] (47) | 79.8 | +18.1 [+4.8, +26.2] | 97.9 |
| all | < 1600 | 88.8 [84.9, 94.2] (125) | 86.4 | +2.4 [-0.4, +4.9] | 92.8 |
| all | 1600-5000 | 93.0 [88.7, 96.8] (165) | 87.0 | +6.1 [+1.3, +15.8] | 94.5 |
| all | 6400-12800 | 84.2 [78.1, 89.6] (593) | 67.9 | +16.4 [+8.5, +24.9] | 85.7 |
| all | >= 25600 | 75.7 [71.0, 83.3] (595) | 59.5 | +16.2 [+9.7, +23.0] | 84.4 |
| all | all | 82.2 [78.4, 88.4] (1478) | 68.2 | +14.0 [+8.2, +19.2] | 86.7 |

Noise-limited pairs counted as cannot-tell instead: all 86.3 % (1310), >= 25600 85.8 % (427). u_abs as a ranking (no caps, no states):
87.5 % [84.0, 90.8], equal to the rank logit (86.7 %).

Ground Truth Fusion Order Stability (S ranking, ties 0.5; baseline merged27 S recomputed at main; FIRST CHECK on stored readings):

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| Baseline Fusion (merged27 S) | 1008/1478 (68.20%) | 0 (0.00%) | 276/348 (79.31%) | 0 (0.00%) |
| v3 S, noise-limited = tie | 1214.5/1478 (82.17%) | 278 (18.81%) (+231, -47) | 295.5/348 (84.91%) | 26 (7.47%) (+21, -5) |
| v3 u_abs (no caps, no states) | 1293/1478 (87.48%) | 370 (25.03%) (+316, -54) | 311/348 (89.37%) | 32 (9.20%) (+26, -6) |

Top-5 = both frames in merged27's rank-logit top 5 of the burst (348 pairs, as the noise-confidence note). The p_blur3 row is unchanged
on stored readings (the rank logit is not touched); with the two-pass default it moves and must be re-measured.

Diag (AF box, two-pass Box Edges; S v3 / m27): 0608 25.6 / 100, 0609 32.9 / 100, 0805 6.2 / 98.6, 1261 31.0 / 42.2, 1262 37.9 / 59.2,
1343 15.1 / 100, 1966 67.9 / 100, 1969 83.6 / 100, 2191 65.2 / 100, 2193 40.3 / 100, 0031 12.3 / 77.4, 0032 17.5 / 100. Orders
0609 > 0608, 1262 > 1261, 1969 > 1966 pass; Case 3 passes; Cases 2, 4 (1262 not soft), 5, 6, 7, 8 fail on the level. Per reading
(g_diagdbg.py): Box Edges alone already reads the eyes at u 0.55-2.3 (x_be 1.8-2.55 vs 1.64 for in-focus stack crops); the cutoff
reads them blurrier still (skin has little fine spectral power). The conflict is content, not noise (sn_ref 2.4-6.5).

## 7. Fit plan and kill rules (ask 4)

- Fit: forward models on the 42 u_geo stacks (Tobit, LOSO by scene for every reported number); noise drift on the card ISO ladder
  (label-free, LOSO by card scene); K_SIG LOSO. The card stacks are never fitted (only the label-free ladder). Constants in px scale with
  the body through D_lim (pitch from EXIF); the forward models live in sensor px of the R5 Mark II and must be re-checked on another
  body (the u_geo stacks are one body).
- Held-out test: validate.py on H, C, P with the two-pass build, per set and band < 1600 / 1600-5000 / 6400-12800 / >= 25600 (focus below
  25600), the Order Stability table for S and p_blur3 against merged27, N grades, diag cases.
- Pre-registered kill rules (unchanged from the brief): (1) any band below 25600 with a paired CI entirely below 0 vs merged27 S; (2)
  more top-5 flips without a matching gain; (3) any diag case failing. Status on the first check: (1) passes (lowest < 1600 +2.4 [-0.4,
  +4.9]); (2) 26 top-5 flips (+21 / -5), a net gain; (3) **fails** (six cases on the level).
- The pair-set numbers above are NOT the held-out test: stored Box Edges, frames2 readings from d5594b9, and the u_geo calibration rows
  derive from H and C picks (LOSO by scene softens, does not remove, the overlap).

## 8. Hand-off spec for sparrow (after the owner decides section 9)

- sharplib: make the two-pass tiles the default (`MAGPIE_ES_SCALES=120,240`, `MAGPIE_ES_SCALE_AGG=median`, `MAGPIE_ES_NOFF=1`; patch
  `analysis-scripts/boxedges_ab/sharplib-es-tile-spike.patch`), env switches stay for A/B. Bit-identity of the other features to check.
- field/merged.py: a `level_v3(features)` path = the prototype's `posterior`, `evidence`, `u_limit`, `level_v3` (numpy grid of 750
  points, two readings: cost negligible), constants as module constants with their source in the comment (the table of section 3).
  Inputs: fa_tile75, raw_cut, sn_ref, box_src, airy, tdf (all already in the row since ps12). Retired from the level: ew_s, x_E, se
  credit, has_in_focus_edge path, lum_z2_log10, Band Ratio, own_uhat fallback, the median fill. Keep: motion smear cap (S <= 73.9),
  the no-Box-Edges cap (S <= 73.9; one frame moved in the test), Noise Ceiling marking above SN_MAX, J5 for non-RAW. The rank (mg_rank,
  p_blur3) unchanged unless decision 3 says otherwise.
- Output fields per frame: v3_u_abs, v3_sigma_u, v3_state, S (None when noise-limited), S_lo, S_hi.
- Versions: MODEL_V merged29 (merged28 was the unshipped Signal Gate), CACHE_V c26 (Box Edges values change), pairscore SCORE_V ps13
  (new columns), sharplib's own version note; GATE_V unchanged (RAW readings unchanged). ALGORITHMS.md and STATUS.md in the same change.
- UI (concept views with the owner first): "not measurable at this noise" instead of a level and number; a range mark when the 90 %
  range spans more than one level; the number S unchanged in form.
- validate.py: add columns v3_S, v3_u_abs, v3_state and raw_cut to the pair crop output; run with the two-pass build.

## 9. Open owner decisions

1. **The eye-box conflict, again, now without the lenient edge path.** On the physical scale the stacks and N agree and the diag eyes read
   1.5-2 octaves softer. Options: (a) accept the stack scale and re-judge the diag eye verdicts as "sharp for a face" (a content
   statement); (b) research a content floor (expected in-focus Box Edges given blur-invariant content, e.g. coarse modulation m_c, eyes
   1.29-1.62 vs stacks 1.90; or a best-feature reading such as the tile maximum instead of q75) and test it against diag + N before
   any level ships; (c) keep the merged27 level shown and ship v3 as the number and ranking only. My pick: (c) now, (b) next.
2. Edge Steepness and Detail Contrast leave the level (data: no information added / noise-dominated). Confirm.
3. Rank: keep the own Stage-A logit (86.7 %), or rank by u_abs (87.5 %, one number for rank and level, no x_E in the rank)?
4. Noise-limited pairs: shown as "about the same" (tie) or left out?
5. The card peak frames (f/4, 280 mm) read 9 % Sharp, 43 % at least Probably sharp on the stack scale: an owner level grade of a dozen
   card peak frames would tell whether the scale or the card is off.

## 10. What is derived, checked, cited, guessed

- Checked numerically: the estimator on synthetic draws (bias <= 0.10, posterior sd = empirical sd); every table above from the stored
  and two-pass readings (row counts in the tables); merged27 S recomputed with field.merged.burst_explain on the same readings.
- Derived: the censored likelihood at the pins; Fisher-information shares; the convex cutoff drift (2 / beta per Ln); the "sunny 25600"
  point (sn_ref is exposure-referenced).
- Fitted (stacks, LOSO): a, b, o_jpeg, s0, s1, K_SIG. Label-free (ladder): the drifts. Stated: z_f >= 3 (5bx), SN_CLIP 8.94 (owner option
  A), the Edge Steepness gate at sn_ref 4 (only if kept).
- Unverified: two-pass readings on the pair sets (only stored); the stage-2 exposure-clean cutoff; another body; the D_PIX / u_geo px
  scale question of 5bm (D_spec / D_geo 1.66-2.19) which would move every u_abs by a constant.
