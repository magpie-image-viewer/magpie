# The G1 x G2 cross-spectrum cutoff as a single-shot sharpness reading (eagle, 2026-10-20)

Brief (magpie, owner: "go for research"): can the cutoff frequency of the noise-free G1 x G2 cross spectrum, read from one
frame, place frames on an absolute blur scale across stacks and scenes, and so replace the best-frame anchor of the
absolute stage (u_abs) or serve as a "cannot tell" gate? Questions 1-7 below follow the brief.

Labels, every table: **U** = the 26 fit stacks, u_geo **human-derived** (owner picks + anchors + sweep geometry,
KNOWLEDGE 5ai); **S** = the card sweeps, u_geo **agent-derived** (0x4058 focus tag, thin lens, c0 = the frame the
owner's window picks favour, KNOWLEDGE 5an); owner pick rows and ties are **human**. Semi-synthetic results have no labels
(the truth is the added blur).

## 1. Verdict

**Kill the cutoff as the absolute anchor; do not build a "cannot tell" gate on its uncertainty.** The cutoff is an
excellent *relative* reading (monotone within a stack: median Spearman +0.92 on U, +0.90 near focus) but it carries no
absolute information near focus, where the levels are decided. Across stacks, on frames with u <= 3 (geometric disc up to
about 7 px), the leave-one-stack-out calibrated reading leaves a residual sd equal to the spread of u itself (U 0.73 vs
0.71; S 0.77-0.79 vs 0.78-0.82) and cross-stack pair agreement is at chance (47.5 % U, 52-59 % S). After a global
calibration not one near-focus frame lands in *sharp* or *likely*. The best frame of a stack is placed no better than by
today's u_hat (best-frame Spearman +0.23 vs u_hat +0.31 in KNOWLEDGE 5ak). Two causes, both measured. (1) At ISO <= 400
the cutoff sits at the green-plane Nyquist (0.25 cycles per px) for any disc below about 3.5 px: it cannot see the
sharp/likely boundary (D 2 vs 3.3 px). (2) Real defocus has no disc zero. Within a sweep, the ratio of a defocused
frame's cross spectrum to the in-focus frame's keeps a flat 1-3 % power tail out to Nyquist even at D = 16-36 px, 2-3x
higher on one side of focus. So the cutoff is the frequency where scene contrast times that tail meets the noise: it
moves with blur inside one scene and with content and ISO between scenes. A scene-slope normalisation (a 1/f^alpha fit
with the blur) recovers an exact disc on real content in the simulation (cross-content order 0 vs 2.5 px: 91 % at
ISO 100). On real defocus it is worse than the plain cutoff (within-stack +0.55), because the disc PSF model is wrong.
The noise uncertainty is honest: the parametric bootstrap SE matches the repeatability at ISO >= 6400. But it is 5-20x
smaller than the absolute error and does not predict it (Spearman -0.29..+0.11), and the owner's ties follow the blur
gap, not the cutoff. **What survives** is a one-sided cap for ISO <= 12800: f_cut < 0.10 cycles per px means "not
sharp or likely" (2 of 60 sharp or likely frames fire, both on agent labels; it catches 52 % of very soft frames). It
duplicates part of merged14's Detail SNR, so it is a low-priority candidate with its own validation test (section 9).

## 2. Data, readings, protocol

- Frames: the judged 480 sensor-px Pair Rating crop of every frame, registered as `field/pairscore` does, decoded once with
  `rawgate._noise_read` (runtime decode, Dark Strip, Frame Noise). U: 26 stacks, 633 frames, ISO 2000-51200 (H lossless
  RAW 562, C C-RAW 71). S: 36 rated card sweeps with a pick window and a finite c0, 1076 frames, ISO 100-25600, all
  C-RAW; 19 sweeps at ISO <= 1600. (The brief's 27 low-ISO sweeps: 8 have no pick window in the current C copy or no
  decided window pick, so no c0.) Card and raws read only.
- Cross spectrum: G1 and G2 black-subtracted, plane detrend, Tukey 0.25 window, `X = F1 conj(F2) exp(+i 2 pi f.d12)` on
  the half plane fx > 0, fx = 0 and fy = 0 lines left out, 40 radial bins to 0.25 cycles per sensor px. Per bin
  `S = sum Re X`, `V = sum Im X^2`. For a fixed scene, Var Re X = E Im X^2 (both cross terms are circular), so
  `z = S / sqrt(V)` is a noise z needing no noise model. Checked: null z mean +0.015, sd 1.075 (20 white-noise draws).
  Note: the m14 code summed both Hermitian halves, so its z was sqrt(2) high (its z >= 2 is z >= 1.41 here).
- Readings (as blur in log2 sensor px on the u_geo scale): `cut_m14` (the m14 definition), `cut_run` (last bin of the
  first run with z >= 3, from bin 2), `cut_pool` (3-bin pooled z >= 3), x = log2(1.22 / f_cut); `fit_*` = a profile fit of
  `E S_k = A sum f^-alpha |H_floor|^2 |B_d|^2` (diffraction from N + Gaussian sigma0 0.6 px floor, B_d the disc), alpha
  free / fixed 2 / prior 2.2 +- 0.5, x = log2 hypot(d, hypot(0.9, airy)); `curvature` = log-domain Gaussian fall-off fit
  (log P = log A - alpha log f - 4 pi^2 sigma^2 f^2 on the significant band).
- Statistics: per-stack Spearman; pooled and best-frame Spearman; leave-one-stack-out (LOSO) affine calibration u ~ a + b x;
  cross-stack agreement on frame pairs of different stacks with |du| >= 0.5 (stack bootstrap, 2000 draws), as in 5ak.
- Cost: the full reading set (7 fits, 4 sub-windows, 4 sectors) 25 ms per frame per core; the cutoff alone is two
  240 x 240 FFTs (a few ms). The decode is the existing pass.

## 3. Question 1: absolute calibration

All frames (the LOSO calibration fitted on all frames of the other stacks):

| group | reading | within rho (stacks > 0.5) | pooled rho | best-frame rho | LOSO resid sd (between / within) | cross-stack % [95 % CI] | near focus u <= 3.5 |
|---|---|---|---|---|---|---|---|
| U (human-derived) | cut_m14 | +0.88 (26/26) | +0.64 | +0.31 | 1.07 (0.81 / 0.65) | 75.0 [62.9, 86.1] | 58.5 [47.3, 76.5] |
| U | cut_run | +0.92 (26/26) | +0.67 | +0.23 | 1.06 (0.81 / 0.60) | 77.1 [63.5, 88.1] | 57.3 [45.6, 75.8] |
| U | fit_free (slope norm.) | +0.55 (17/26) | +0.44 | -0.10 | 1.19 (0.75 / 0.89) | 65.7 [56.6, 74.4] | 53.5 [41.4, 66.9] |
| U | fit_a2 (no slope norm.) | +0.57 (16/26) | +0.45 | +0.22 | 1.14 (0.72 / 0.84) | 67.0 [61.8, 72.8] | 61.8 [51.6, 75.5] |
| S <= 1600 (agent) | cut_run | +0.92 (19/19) | +0.67 | (no spread) | 1.16 (0.67 / 0.96) | 75.8 [68.7, 82.6] | 55.9 [47.5, 65.0] |
| S > 1600 (agent) | cut_run | +0.88 (16/17) | +0.60 | +0.49 | 1.11 (0.67 / 0.92) | 73.2 [67.0, 79.7] | 61.2 [54.6, 66.6] |

For comparison (5ak, same cross-stack protocol on U): u_abs 85.8 [79.6, 91.8], p_lvl 85.6, shipped u_hat 80.6; best-frame
Spearman u_hat +0.31. The all-frame numbers come from the far-defocus frames; near focus:

| group | reading | frames, stacks | LOSO slope b | resid sd | sd of u | between-stack sd | cross-stack % (pairs) |
|---|---|---|---|---|---|---|---|
| U (human-derived), u <= 3 | cut_run | 109, 21 | +0.10 | 0.73 | 0.71 | 0.40 | 47.5 (3328) |
| U | fit_free | 109, 21 | +0.09 | 0.73 | 0.71 | 0.41 | 50.4 (3328) |
| U | curvature | 100, 21 | -0.04 | 0.75 | 0.72 | 0.42 | 28.7 (2942) |
| S <= 1600 (agent), u <= 3 | cut_run | 70, 19 | +1.22 | 0.79 | 0.82 | 0.26 | 52.2 (1533) |
| S <= 1600 | fit_free | 70, 19 | +0.14 | 0.88 | 0.82 | 0.26 | 60.8 (1533) |
| S > 1600 (agent), u <= 3 | cut_run | 64, 17 | +0.30 | 0.77 | 0.78 | 0.45 | 59.0 (1206) |

Within a stack, near focus (u <= 3, stacks with >= 5 such frames), the order holds: cut_run median +0.90 (U, 9 stacks),
+0.89 (S <= 1600, 4), +0.68 (S > 1600, 4). The reading is relative, not absolute. With the global calibration, all 176 U
near-focus frames (u <= 3.5; 41 geometric sharp or likely) are placed soft or very soft.

## 4. Question 2: content dependence and the slope normalisation

Semi-synthetic (proto `cutoff-semisynth.py`): the in-focus frame of each of the 17 card sweeps at ISO <= 800 (about 7
scenes), blurred with a known disc d (per green plane at its sensor frequencies, mirror-padded), plus the full noise of a
target ISO (R5 Mark II line of KNOWLEDGE 4, a test assumption). Mean (across-source sd) of x, ISO 1600:

| reading | d 0 | 1.5 | 2.5 | 3.5 | 5 | 8 | 12 | 20 |
|---|---|---|---|---|---|---|---|---|
| cut_run | 2.37 (0.11) | 2.38 (0.12) | 2.43 (0.16) | 2.50 (0.17) | 2.76 (0.16) | 3.22 (0.07) | 3.70 (0.23) | 4.02 (0.52) |
| fit_free (disc model, alpha free) | 1.12 (0.61) | 1.46 (1.21) | 1.82 (0.95) | 1.93 (0.14) | 2.34 (0.10) | 2.96 (0.06) | 3.60 (0.05) | 4.32 (0.06) |

Ordering accuracy, same content (relative use) / different content (absolute use), 480 px crop:

| ISO | reading | 0 vs 2.5 | 2.5 vs 5 | 5 vs 8 | 8 vs 20 |
|---|---|---|---|---|---|
| 100 | cut_run | 53 / 51 | 100 / 98 | 82 / 83 | 88 / 80 |
| 100 | fit_free | 100 / 91 | 100 / 100 | 100 / 100 | 100 / 100 |
| 1600 | cut_run | 76 / 65 | 100 / 92 | 100 / 100 | 91 / 88 |
| 1600 | fit_free | 94 / 85 | 94 / 94 | 100 / 100 | 100 / 100 |
| 12800 | cut_run | 88 / 61 | 97 / 75 | 100 / 90 | 100 / 100 |
| 25600 | cut_run | 88 / 64 | 97 / 68 | 97 / 80 | 100 / 100 |
| 25600 | fit_free | 82 / 77 | 94 / 88 | 100 / 94 | 100 / 100 |

- The plain cutoff is blind below about 3.5 px at low ISO (pinned at Nyquist: x 2.32, sd 0.02-0.04 from d 0 to 3.5 at
  ISO 100). From 2.5 vs 5 px up it is content-robust at ISO <= 1600 (92-100 % across content). At ISO >= 12800 the
  content gap opens (2.5 vs 5: 97 same vs 68-75 cross): there, the cutoff is set by contrast x noise.
- **With an exact disc, the slope-normalised fit removes most of the content effect**: across-source sd 0.05-0.14 log2
  at d >= 3.5; cross-content 0 vs 2.5 px 80-91 % at ISO <= 1600. The fit fails on real stacks (section 3: within +0.55,
  near-focus cross-stack 50 %) because real defocus is not a disc:

Real defocus MTF^2 from the low-ISO sweeps (proto `cutoff-realmtf.py`; 11 sweeps at ISO <= 400; R = S_D / S_0 in the same
crop, bins with S_0 z >= 20; D agent-derived):

| D bin (frames) | f 0.028 | 0.053 | 0.078 | 0.103 | 0.153 | 0.203 | 0.228 | best disc D |
|---|---|---|---|---|---|---|---|---|
| 2.5-4.5 (12), measured | 0.98 | 0.94 | 0.82 | 0.71 | 0.59 | 0.49 | 0.73 | 2.2 |
| disc at D 3.6 | 0.98 | 0.91 | 0.82 | 0.71 | 0.45 | 0.23 | 0.14 | |
| 7.5-11 (16), measured | 0.92 | 0.77 | 0.40 | 0.38 | 0.17 | 0.19 | 0.38 | 3.5 |
| disc at D 9.5 | 0.84 | 0.52 | 0.21 | 0.04 | 0.01 | 0.01 | 0.00 | |
| 16-24 (31), measured | 0.58 | 0.13 | 0.035 | 0.027 | 0.034 | 0.032 | 0.030 | 8.5 |
| 24-36 (52), measured | 0.28 | 0.022 | 0.015 | 0.019 | 0.011 | 0.012 | 0.013 | 8.5 |

- The main lobe follows a disc of about half the geometric D (or the agent D is high near focus); beyond it a flat
  pedestal of 1-3 % power stays to Nyquist. The pedestal is 2-3x higher on the c > c0 side (D 7.5-16: median 0.166 vs
  0.061; D 16-36: 0.028 vs 0.017). It fits a lens core-plus-halo PSF (spherical aberration) or in-focus structure at
  another depth inside the crop; not separated. The rise at 0.228 is aliasing: the in-focus reference loses Re near the
  green Nyquist (alias terms enter with sign -1, KNOWLEDGE 5p).
- Consequence: the pedestal keeps z >= 3 to Nyquist at high SNR, so the cutoff never meets a disc zero; a disc-based
  fit trades d against alpha (alpha 4.25-4.5 with d 0.5 on D 14-28 px frames). A PSF model with a pedestal fitted on these
  sweeps would be one lens (400 mm f/5.6 class) and one side-asymmetry: not a general model.
- The fitted scene exponent at focus (fit_free alpha, 32 sweep frames with D < 1 px) spans 1.0-4.0 (10-90 % 1.8-3.25,
  median 2.75); fixing alpha at 2 (fit_a2) or a prior 2.2 +- 0.5 changed nothing that matters (U near focus 54-62 %).
- The Gaussian curvature variant (log-domain, alpha + sigma^2) is anti-monotone over full sweeps (within-stack median -0.48 S, +0.21 U; cross-stack U 47.6 %):
  the significant band shrinks with blur and alpha absorbs the curvature. Killed.

## 5. Question 3: noise, ISO 100 to 25600, and per-frame uncertainty

- Where it stops: the across-content order of 2.5 vs 5 px falls from 92-100 % (ISO <= 1600) to 83 % (6400), 75 % (12800),
  68 % (25600) (semi-synthetic). Same-content order stays 97-100 %. On real U stacks at ISO >= 25600, cutoffs below 0.15
  hold 32 % sharp or likely frames (0.10-0.15 band): noise sets the cutoff there.
- Noise repeatability of x_cut (two noise seeds, same scene and blur) against the parametric bootstrap SE (S_k redrawn
  from N(S_k, V_k)), log2:

| ISO | d 0 rep / boot | d 2.5 | d 5 | d 8 | d 20 |
|---|---|---|---|---|---|
| 100 | 0.01 / 0.00 | 0.02 / 0.00 | 0.02 / 0.03 | 0.11 / 0.02 | 0.03 / 0.04 |
| 1600 | 0.04 / 0.01 | 0.04 / 0.03 | 0.05 / 0.04 | 0.05 / 0.03 | 0.23 / 0.21 |
| 6400 | 0.04 / 0.05 | 0.05 / 0.06 | 0.08 / 0.05 | 0.06 / 0.06 | 0.05 / 0.03 |
| 25600 | 0.06 / 0.08 | 0.07 / 0.08 | 0.09 / 0.08 | 0.07 / 0.07 | 0.07 / 0.06 |

  The bootstrap is honest at ISO >= 6400 and under-reads at low ISO where the first-run rule jumps between bins.
- Tile jackknife (four 240-px quadrants, leave one out; proto `cutoff-jackknife.py`) against the absolute error of the
  LOSO-calibrated cut_run on real frames:

| group | frames | Spearman(abs resid, SE) | median SE (u units) | median abs resid |
|---|---|---|---|---|
| U (human-derived), all | 633 | -0.12 | 0.12 | 0.51 |
| U, u <= 3 | 109 | -0.29 | 0.08 | 1.18 |
| S (agent), all | 1076 | +0.01 | 0.11 | 0.76 |
| S, u <= 3 | 134 | +0.11 | 0.04 | 2.02 |

  The absolute error is a scene bias shared by all tiles; resampling cannot see it. Near focus the smallest SEs belong to
  the frames pinned at Nyquist, which have the largest errors.
- Owner ties (human, 1314 pick rows on the 26 stacks): the T share follows |du_geo| (14 / 2 / 0 % for du < 0.5 / 0.5-1 /
  >= 1 at f_cut < 0.1), not the cutoff (du < 0.5: 14, 6, 23, 7 % across the four cutoff bands). The cutoff agrees with
  the owner's decided picks 69-82 % at du < 0.5 and 95-100 % at du >= 1 (relative use).

## 6. Question 4: ROI size

Semi-synthetic, same-content order (d 0 vs 2.5 / 2.5 vs 5 / 5 vs 8, %) and repeatability sd of x_cut at d 2.5:

| ISO | 480 px | 320 px | 240 px | 160 px |
|---|---|---|---|---|
| 100 | 53 / 100 / 82; 0.02 | 56 / 100 / 88; 0.01 | 44 / 100 / 88; 0.01 | 65 / 100 / 88; 0.03 |
| 1600 | 76 / 100 / 100; 0.04 | 74 / 100 / 100; 0.03 | 68 / 100 / 100; 0.04 | 62 / 100 / 97; 0.06 |
| 6400 | 85 / 100 / 100; 0.05 | 91 / 97 / 100; 0.08 | 94 / 100 / 97; 0.08 | 97 / 100 / 91; 0.10 |
| 12800 | 88 / 97 / 100; 0.09 | 79 / 94 / 100; 0.09 | 68 / 91 / 97; 0.12 | 91 / 91 / 88; 0.14 |
| 25600 | 88 / 97 / 97; 0.07 | 79 / 91 / 100; 0.08 | 82 / 88 / 94; 0.08 | 68 / 91 / 85; 0.15 |

- The relative reading holds down to 160 sensor px (80 plane px) at ISO <= 6400; at 12800-25600 it loses 6-20 points at
  160 px and the repeatability sd doubles (0.07 -> 0.15). Minimum for a stable reading: 240 px at ISO >= 12800,
  160 px below. A fixed z threshold makes small windows read blurrier (fewer samples per bin): any absolute threshold
  must be set per window size (the cap of section 9 fires on 52 % of very soft frames at 480 px and 72 % at 160 px, and
  on 3.3 % vs 8.3 % of sharp or likely frames).

## 7. Question 5: motion versus defocus

Anisotropy A = (max - min) / mean of 1.22 / f_cut over four orientation sectors (cut_pool, +-22.5 deg).

| ISO | disc A median | line 5 px: A, AUC vs disc | line 8 px | line 12 px | longest-blur sector = motion direction (L >= 8, chance 25 %) |
|---|---|---|---|---|---|
| 100 | 0.07 | 0.21, 0.59 | 0.08, 0.58 | 0.14, 0.62 | 49 % |
| 1600 | 0.17 | 0.34, 0.64 | 0.36, 0.67 | 0.48, 0.79 | 50 % |
| 6400 | 0.24 | 0.43, 0.63 | 0.65, 0.73 | 0.68, 0.77 | 54 % |
| 25600 | 0.34 | 0.53, 0.64 | 0.65, 0.69 | 0.79, 0.76 | 62 % |

Real static stacks (defocus only): near focus A median 0.07 / 0.23 / 0.57 (ISO <= 1600 / 2000-12800 / >= 25600), 90th
percentile 0.41 / 0.58 / 1.10; far from focus p90 1.00-1.41. A 12 px line at ISO 1600 (median 0.48) sits at the 90th
percentile of the static content spread; shorter lines sit inside it. **A directional cutoff does not separate motion from defocus on one frame**: the scene's own anisotropy is
as large as the motion signal, and the cutoff saturates along the motion-free axis at low ISO. The cross structure-tensor
note (5al) found the same for eigenvalues. A burst-relative form (sector ratio against the registered burst median, 5t)
remains the only candidate, untested here.

## 8. Question 6: C-RAW

No paired lossless / C-RAW frames of one scene exist on the card (C-RAW below ISO 6400; lossless only the 2026-10-14 H
brackets at 6400-51200). Test used: the noise-only spectrum. rho(f) = measured Var Im X per bin over the white-noise
expectation from the frame's own noise line (window weights included), on frames with u >= 5 (no signal above about
0.1 cycles per px):

| quality | ISO | frames | 0.025-0.05 | 0.05-0.10 | 0.10-0.15 | 0.15-0.20 | 0.20-0.25 |
|---|---|---|---|---|---|---|---|
| C-RAW | 100-400 | 162 | 167 | 6.1 | 1.43 | 1.14 | 1.04 |
| C-RAW | 2000-5000 | 165 | 10.3 | 1.62 | 1.09 | 1.03 | 1.00 |
| C-RAW | 6400-12800 | 39 | 7.6 | 1.24 | 1.07 | 1.05 | 1.04 |
| RAW | 6400-12800 | 93 | 1.83 | 1.07 | 1.01 | 1.00 | 1.00 |
| C-RAW | >= 25600 | 59 | 2.7 | 1.12 | 1.03 | 0.98 | 0.96 |
| RAW | >= 25600 | 79 | 1.63 | 1.15 | 1.04 | 0.96 | 0.94 |

Above 0.15 cycles per px the noise is white at the line's level in both codecs (0.94-1.05; the low bins carry the
signal x noise term). A dead zone strong enough to bias the cutoff would zero the smallest wavelet coefficients, which
are noise. That would show as rho < 1 at high f in C-RAW only, and it does not (C-RAW >= 25600: 0.98 / 0.96 vs RAW
0.96 / 0.94). This also checks the Frame Noise line and the Im^2 estimator against each other. A signal-only dead-zone
loss cannot be excluded without paired frames (inferred: unlikely, since signal coefficients are larger than noise ones).

## 9. Question 7: recommendation, kill criterion, validation plan

- **u_abs: killed.** Kill criterion (stated here, applied to the measured numbers): near-focus cross-stack agreement on U below 70 % or a LOSO
  residual sd not below 0.5 x sd(u). Measured 47.5 % and 0.73 vs 0.71. Today's best-frame anchor stays.
- **"Cannot tell" from the cutoff's uncertainty: not recommended.** The noise SE is honest but irrelevant to the absolute
  error (section 5). A "cannot tell" state must come from content-aware disagreement (for example the burst's own readings),
  not from G1 / G2 or tile resampling.
- **Candidate, low priority: the Not-Sharp Cap *(proposed)*.** At EXIF ISO <= 12800, on the scored target crop, if the
  first-run cutoff f_cut (z >= 3, 40 bins, from 0.0125 cycles per px) is below 0.10 cycles per px, cap the level at
  *soft*. Evidence (480 px crops, U + S pooled): 2 of 60 geometric sharp or likely frames fire (both on agent labels,
  sweeps 9671 and 4469 whose agent c0 is doubtful); 601 of 1152 very soft frames fire. At 0.15 it fires on 7 of 60,
  including 4 human-derived sharp or likely frames of low-contrast H crops (stack 6748 at ISO 6400, 6298 at 12800): too
  strict. Not at ISO >=
  25600 (5 % of f_cut < 0.10 frames are sharp or likely there).
  - It overlaps merged14's Detail SNR (`tdf`, the fine band z). But tdf is burst-centred in stage A, so it never acts
    on its own as an absolute floor; the cap would.
  - Validation: (1) owner's N grades (200 frames, human) and level words: the cap must fire on no human-sharp N frame
    (kill if it fires on more than 2 of 129). (2) Validation pair set V and the H / C / P / R pairs: merged14 with the
    cap vs without, paired, scene bootstrap, per ISO band; kill if any band's CI lies entirely below 0. (3) Report how
    often merged14 calls a capped frame sharp or likely on the park shoots (7958 AF-box frames). If under 1 %, drop
    the cap as not worth a rule.
- **What the cutoff is good for:** a relative in-burst reading (within-stack +0.92, near focus +0.90 on human-derived
  stacks). As a stage-A term it added nothing over Detail SNR (5ao); no change proposed.
  Follow-up with the half-plane z fix (`2026-10-20-cutoff-vs-gdbo.md`): as a held-out add-on to merged14 it gives +1.2
  [+0.0, +2.3], and it matches Green Detail / Burst Octaves on moving field bursts without beating them.
- **What would make an absolute single-shot reading possible:** a defocus PSF family measured per lens (main lobe plus
  the pedestal, both sides of focus) together with a scene-spectrum prior, tested on stacks from more than one lens. The
  simulation shows the slope-normalised fit works when the PSF family is right (sd 0.05-0.14 log2 at d >= 3.5). Near
  focus (d < 3.5 px) it still needs the scene exponent to better than about 0.3 (derived: the sharp / likely MTF^2
  ratio at 0.2 cycles per px, ln 0.75, equals an alpha change of 0.33 over the band from 0.02), and the scenes at focus
  span alpha 1.0-4.0 (10-90 % 1.8-3.25). In the simulation the fit's sd at d 0-2.5 is 0.2-1.2 log2 for this reason.

## 10. What is checked, derived, cited, guessed

- Checked numerically: every table (protos below, on the extracted crops); the null z sd; Var Re = E Im^2 (null z and
  rho ~ 1 at high f on 400+ real frames); J1 by the periodic trapezoid against its series; the disc fit recovering d 4-16
  on synthetic Poisson-Gaussian frames (ISO 100 and 1600 exact, ISO 12800 d 16 -> 14.7).
- Derived: the alias sign (-1 for the axis aliases in the phase-corrected cross spectrum); why noise SE cannot carry a
  scene bias; disc zero 1.22 / d enters the green band at d > 4.9 px.
- Cited: KNOWLEDGE 5ai (u_geo), 5ak (u_abs 85.8, u_hat best-frame 0.31), 5an (sweep geometry), 5ao (cutoff +0.88).
- Guessed / open: the cause of the pedestal (lens spherical aberration vs other depths in the crop); whether the agent D is
  about 2x high near focus (the main lobe fits half of it); the m14-sweeps proto computes its repository root one level
  short (run it with `MAGPIE_REPO` set).

## 11. Prototypes (PROTOTYPE, not runtime code; `notes/eagle/proto/`)

- `2026-10-20-cutoff-lib.py`: cross spectrum, radial bins, z, cutoffs, the disc / diffraction / floor MTFs, the profile fit,
  the curvature fit, synthetic frames; `python cutoff-lib.py` runs the self-test.
- `2026-10-20-cutoff-extract.py`: decodes the green planes of every stack frame once (runtime decode and noise line).
- `2026-10-20-cutoff-measure.py`: all readings per frame (full crop, sub-windows, quadrants, sectors, noise ratio).
- `2026-10-20-cutoff-stats.py`: questions 1, 3 (jackknife), 6, the owner ties, near focus; `CUTOFF_GATE=1` adds the cap
  tables.
- `2026-10-20-cutoff-semisynth.py`, `2026-10-20-cutoff-semistats.py`: the known-blur experiment (questions 2-5).
- `2026-10-20-cutoff-realmtf.py`: the real defocus MTF from the sweeps.
- `2026-10-20-cutoff-jackknife.py`: the tile jackknife SE.

Rerun: `m14-sweeps.py --iso-max 1000000` (with `MAGPIE_REPO`), `cutoff-extract.py` (about 6 min on two cores),
`cutoff-measure.py` (40 s), `cutoff-jackknife.py`, `cutoff-semisynth.py` (about 20 min), then the stats scripts. The
scratch data was deleted after this run.
