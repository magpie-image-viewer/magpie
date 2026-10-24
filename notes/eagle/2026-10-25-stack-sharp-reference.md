# Stack sharp reference: single-shot sharp vs soft agreement with through-focus stacks

eagle, 2026-10-25. Owner: "absolutely nail the single shot SHARPNESS agreement with those stacks, ... nail sharp v soft
determination". The pre-registration below was written before any AUC of this note was computed.

## Pre-registration

**Reference (labels from geometry, no owner grade).**
- Patches: every 160 px (3 x 3) and 240 px (2 x 2) window of every frame of the 59 through-focus stacks with a geometry fit
  (u_geo, sets H and C).
- Per patch location, the in-focus peak is the frame where that window's own fine-band shared power (G1 x G2, 0.08-0.25 cy/px,
  noise-unbiased) is largest, refined by a parabola through the three frames around the maximum. This is Green Detail's measure
  and is burst-relative, which is fine here: stacks are static.
- The patch's defocus in frame i is D_def = A_side |i - x0_patch|, with A_L / A_R the stack's fitted px per focus step (u_geo
  model `proto/2026-10-18-stack-geometry.py`) and x0_patch the patch's own peak.
- **sharp:** D_def <= 1.0 px (inside the depth of focus: the defocus disc is not larger than the pixel + OLPF floor D_PIX 0.9 px).
- **soft:** D_def >= 4.0 px (clearly past the owner's 3 px line).
- **gap:** 1 < D_def < 4, left out.
- Patches whose peak fine-band detection z is below 5 (no reliable peak) are left out.

**Readings** (single-shot, as stored by the runtime code on each window): ew_s, x_E, es_n50 (and les = ln es_n50), fa_p,
fa_tile75, tdf, tdm, Band Ratio (tdm - tdf), raw_cut, lum_z2_log10, u_fb, A5, main one-frame S. Verified Line Width is measured
on crops only, so it is reported at crop level.

**Metrics.**
- Sharp-vs-soft AUC on patches, pooled, with a stack-bootstrap 95 % CI; per ISO band.
- The f-number regime cannot be split: every stack is f/5.6.
- Floor / saturation share on the sharp class.
- Patch-to-patch spread at the peak (content).
- Slope against Ln at equal focus (noise, scene fixed effects).

**Decision rule.**
1. The winner is the single-shot reading with the highest pooled patch AUC, among readings that:
   - need no burst or stack context;
   - have a floor / saturation share on the sharp class <= 20 %;
   - have an AUC >= 0.85 in every ISO band present.
2. A second reading joins the minimal set only if a two-reading logistic (leave-one-stack-out) raises the pooled AUC with its
   lower CI above the winner's point AUC.
3. The threshold is the winner's value that maximises balanced accuracy on the stack patches. It is a single number in the
   reading's units, derived from the stacks only.
4. Owner grades (cards, BIF, N) are a later check, not used here.

**Amendment after the owner's correction (written before the crop-level AUCs were computed).**
- Owner: "no need for that, there is a ground truths dataset saved". So the main reference uses the existing u_geo labels at crop
  level. Each stack's own fitted geometric focus x0 replaces the per-patch peak finding.
- D_def = A_side |i - x0|, classes as above.
- The patch-level variant (Green Detail patch peaks) was already computed and is reported only as a supplement.

## Datasets and label sources

| dataset | what it is | label source | used here |
|---|---|---|---|
| **u_geo stacks, sets H + C** (59 stacks, 823 Pair Rating crops; 2026-October-14-highiso and 2026-October-16-card) | through-focus stacks, R5 Mark II, f/5.6 (a few f/6.3 / 11 / 16), ISO 100-51200, 18 scenes (agent-inferred) | **geometric, human-anchored**: thin-lens stack model D_i = hypot(A_side \|i - x0\|, D0), fitted per stack to the focus-distance steps and the owner's pair picks (`_scratch/eagle-plevel/ugeo.json`, proto `2026-10-18-stack-geometry.py`) | **yes, the truth** |
| diag (`testsets/diag-2026-10`, CASES.txt) | owner-labelled frames | owner verdicts (human) | acceptance only |
| stack0929 (`shoots/stack0929`, 388 CR3) | 8 in-camera focus brackets of a plush owl, 400 mm f/5.6 / 11 / 16, ISO 12800 (one stack 1600), about 10 px of blur per step (KB 5i) | physical setup (bracket step); no fitted u_geo or label file exists | not used: no labels; it would need a geometry fit, and each stack has only 1-2 frames inside the depth of focus |
| testsets f100 / f300 | 100 / 300-frame noise-band burst samples (`analysis-scripts/testsets/noise_bands.json`) | none for focus | no |
| focusdb (magpie-data) | static-subject bursts per noise band, agent screens (2026-10-20) | **agent** labels | no |
| stacks-card (magpie-data) | through-focus stacks the agent found on the owner's cards (`find_stacks.py`) | agent detection, no defocus labels | no |
| validation (`r52-raws/validation`) | 40 whole bursts (park1, park30sep) ranked by three scorers | agent rankings; the owner's validation pair ratings live in the pair sets (V1 / V2) | no |
| park1-blindkey | the blind-rating archive of the park1 servo study: blind keys (burst ids, AF settings, distances) and the owner's blind ratings (anchor, perched passes, stage-2 ratings) | **human** (owner blind ratings), park1 era: the lineage of the retired 854-frame set | no (owner rule: retired set) |

## Results (`<magpie-data>/eagle-stackref/b_crop.out`, `c_second.out`, `c_second_alt.out`)

**Reference.** 823 crops: 68 sharp (D_def <= 1 px), 605 soft (>= 4 px), 150 gap; 59 stacks.

| ISO band | sharp | soft |
|---|---|---|
| < 1600 | 32 | 22 |
| 1600-5000 | 12 | 44 |
| >= 6400 | 24 | 539 |

The f/11-16 frames are 3 sharp and 30 soft (diffraction regime, thin).

**Sharp-vs-soft AUC** (larger = blurrier; stack-bootstrap CI):

| reading | AUC [CI] | < 1600 | 1600-5000 | >= 6400 | f >= 11 | cover | sharp at floor / saturation | noise slope at equal focus (sharp-soft gap per Ln) | needs burst? |
|---|---|---|---|---|---|---|---|---|---|
| ew_s | 0.864 [0.81, 0.91] | 0.970 | 0.948 | 0.808 | 0.989 | 0.89 | 0.12 | -0.09 | no |
| x_E | 0.838 | 0.970 | 0.950 | 0.746 | 0.989 | 0.89 | 0.12 | -0.47 | no |
| es_n50 | 0.787 | 1.000 | 0.972 | 0.672 | 0.956 | 0.95 | 0.01 | +0.08 | no |
| fa_p | 0.866 | 1.000 | 0.966 | 0.681 | 0.800 | 0.88 | 0.01 | +0.06 | no |
| fa_tile75 | 0.938 [0.90, 0.97] | 1.000 | 0.977 | 0.871 | 0.944 | **0.52** | 0.02 | +0.02 | no |
| tdf | 0.929 [0.90, 0.96] | 0.953 | 0.884 | 0.870 | 0.967 | 1.00 | 0.01 | **+0.32** | no |
| tdm | 0.916 | 0.889 | 0.818 | 0.851 | 0.933 | 1.00 | 0.01 | +0.37 | no |
| Band Ratio | 0.546 | 0.963 | 0.870 | **0.454** | 0.905 | 0.79 | 0.00 | -0.31 | no |
| raw_cut | 0.942 [0.91, 0.97] | 0.872 | 0.889 | 0.901 | 0.956 | 1.00 | **0.51** | +0.09 | no |
| lum_z2 (RAW Detail) | 0.911 | 0.959 | 0.843 | 0.826 | 1.000 | 1.00 | 0.01 | +0.46 | no |
| u_fb | 0.908 | 0.999 | 0.951 | 0.772 | 0.967 | 1.00 | 0.01 | +0.07 | no |
| **A5 (own Stage A)** | **0.957 [0.93, 0.98]** | 1.000 | 0.938 | 0.916 | 0.967 | 1.00 | 0.01 | **+0.29** | no (one-shot form) |
| main S (one frame) | 0.844 | 0.957 | 0.955 | 0.786 | 0.750 | 1.00 | **0.24** | -0.11 | merged26 is burst-anchored; one-frame form here |
| VLW q10 | 0.691 | 0.949 | 0.915 | 0.548 | 0.978 | 0.74 | 0.01 | -0.05 | no |

Patch-level supplement (Green Detail patch peaks, 7912 patches, 848 sharp / 5666 soft): the same ranking. A5 0.971, tdf 0.963,
raw_cut 0.954, fa_tile75 0.949, u_fb 0.930, ew_s 0.906, Band Ratio 0.610.

**Pre-registered decision.**
- Eligible (sharp floor <= 20 %, every band >= 0.85): fa_tile75, tdf, A5. raw_cut is excluded by its 51 % saturation on the sharp
  class. **Winner: A5.**
- No second reading joins: A5 + ew_s / fa_tile75 / tdf / raw_cut / Band Ratio / u_fb / es_n50, leave-one-stack-out, AUC
  0.931-0.955; none has a lower CI above 0.957.
- Threshold: **A5 >= 3.03 = soft** (balanced accuracy 0.886; sharp kept 97 %, soft caught 80 %).
- Diag acceptance: owner-sharp 0031, 0032, 1145 read soft (3 of 13); 0805 soft (right); 1261 sharp (owner: softer).

**Assumption checks (item 3).**
- **Exposure / digital gain.** Derived, plus the bit-exact Scoring Tone check of 2026-10-25 (R52_2706):
  - Exposure-invariant: RAW Box readings (rb_*), es_n50, ew_s / x_E, raw_cut.
  - Exposure-dependent: tdf / tdm and every arm built on them (A5, u_fb through Stage A in the burst, lum_z2). They are SNR
    magnitudes.
  - JPEG-box readings (fa_p, fa_tile75, es_n50 below the noise switch, i.e. the C stacks at low ISO) are exposure-dependent through
    the camera's 8-bit tone.
  - The stacks cannot show this: exposure is constant inside a stack.
- **Noise at equal focus** (sharp crops, scene fixed effects): tdf / tdm / lum_z2 / A5 move by +0.29 to +0.46 of the sharp-soft
  gap per Ln unit; ew_s, raw_cut, fa_tile75, es_n50, u_fb by <= 0.09; x_E by -0.47.
- **Content:** the stacks hold 18 scenes, none with faces or skin. Their cross-stack AUC mixes content, but soft is mostly far
  past focus (median D_def far above 4 px), so content offsets rarely matter here. They mattered on the owner sets: A5's
  owner-sharp median u spans N -1.17 to card 1 3.05 (numeric-score note).

**Exposure-clean alternatives** (same pre-registered metrics):
- **raw_cut (Spectral Cutoff, cy / px, physical units):** AUC 0.942, >= 0.87 in every band, noise slope +0.09.
  - Threshold: cutoff <= 0.118 cy/px = soft (balanced accuracy 0.866).
  - Diag: 11 of 13 owner-sharp sharp (0031 / 0032 soft), 0805 soft, 1261 sharp; missing on 2193.
  - Its 51 % saturation on sharp crops means it cannot grade within sharp, but for sharp vs soft saturation at the top is harmless.
- **ew_s (sd, px):** AUC 0.864, threshold 1.95 px, balanced accuracy 0.713.
  - Diag: 13 of 13 owner-sharp sharp, but 0805 sharp.
  - ew_s + raw_cut LOSO 0.940.

## Recommendation (item 4)

1. By the pre-registered rule the stack winner is A5 (0.957, threshold 3.03). **I do not recommend it as the single-shot sharp /
   soft reading.**
   - Its strength on the stacks comes from tdf / tdm, SNR magnitudes that are exposure- and noise-dependent: +0.29 gap per Ln, the
     R52_2706 failure, and a 4-octave owner-set offset.
   - The stacks cannot see that, because their exposure and content are fixed inside each stack.
2. **Minimal exposure-clean set: raw_cut (cy / px).**
   - Sharp vs soft: cutoff > 0.118 cy / px = sharp.
   - Physical units, no burst, AUC 0.942, flat across ISO bands.
   - Optionally add ew_s (sd px) where a cutoff is missing (raw_cut coverage was 1.00 on stack crops, missing on some small eye
     boxes such as 2193).
3. **Readings that add nothing for sharp vs soft:**
   - Band Ratio: fails at ISO >= 6400 (0.45; the fine band sinks into noise and the ratio inverts).
   - VLW (0.69).
   - es_n50 and fa_p at high ISO (0.67-0.68).
   - main S (0.84, 24 % saturated).
   - x_E is dominated by ew_s.
4. **Before shipping:** check raw_cut's threshold on the owner sets (cards, BIF, N; check only), and the exposure test on
   R52_2706-like frames. A physical-unit cutoff threshold also has to scale with the body: a cutoff in cy / px against the system
   MTF50 of the frame (KB 5bh) is the body-independent form.

## Step-4 checks of raw_cut (stack threshold 0.118 cy/px, ew_s >= 1.945 px fallback) (`<magpie-data>/eagle-stackref/d_check.py`, `d_check.out`, `e_s0929peak.out`)

### 1. Owner sets (check only; no refit)

Sharp vs not; motion, nosubject and wrongpart frames are left out.

| set (view) | n | AUC | owner-sharp read soft | owner-not-sharp read sharp |
|---|---|---|---|---|
| N (Band Octave) | 134 | 0.735 | 1 / 96 (0952) | 30 / 38 |
| N 30 plain regrades | 30 | 0.656 | 0 / 16 | 10 / 14 |
| card 1 eye-box picks (plain) | 21 | **0.511** | **6 / 15** (0044 0529 0698 0759 0964 1018) | 3 / 6 |
| card 2 picks (plain) | 28 | 0.750 | 0 / 24 | 4 / 4 |
| card 1 real bursts (Band Octave) | 119 | 0.593 | **29 / 87** | 15 / 32 |
| card 2 real bursts (Band Octave; untagged softs may be motion) | 234 | 0.544 | 0 / 108 | **122 / 126** |
| BIF bursts (normal) | 70 | 0.655 | 6 / 60 (2696 2715 2729-2732) | 10 / 10 |
| blind sheet | 16 | 0.730 | 0 / 9 | 4 / 7 |

**raw_cut does not carry sharp vs soft on the owner sets.** It is too strict on the low-contrast eye boxes of card 1 (owner-sharp
read soft 29 of 87) and too lenient on card 2 and N (most owner-not-sharp read sharp). The stack threshold does not transfer.

### 2. R52_2706 digital gain

`sharp_raw_cutoff` on the camera AF box window gives cut 0.0738 cy/px at gain x1, x2, x8 and x32: **exactly gain-invariant**
(z = sum Re X / sqrt(sum Im X^2) scales out). But 0.074 < 0.118 reads soft, and the owner says sharp.
- The z per bin falls under 3 at bin 12 (0.075 cy/px): the cutoff is **SNR-limited**.
- A sharp but 6.5-stop underexposed target has less resolvable detail, and raw_cut reports that as blur.
- No reading is missing here (side 198 >= the 160 px minimum at ISO 200).
- At ISO >= 12800 the minimum side is 240 px, so small AF boxes have no cutoff: stack0929's AF boxes, 2193.

### 3. stack0929

**Geometry attempted** (thin lens from the per-frame focus distance `meta.focus_mm`: FocusDistanceUpper / Lower with the Canon
focus info, 'not lag-corrected'; f 400 mm; pitch from the Airy width; object distance assumed = frame 0's focus).
- The readings do not peak at frame 0. Fine-band G1 x G2 power peaks at frame 4-9 of each bracket (thin-lens D 27-84 px under the
  frame-0 assumption) and at frame 1 in one stack.
- So frame 0 is not in focus, and the thin-lens labels with that assumption are wrong: AUCs 0.40-0.69 alone. Adding stack0929
  lowers the pooled AUCs to raw_cut 0.914, ew_s 0.789, A5 0.902.
- raw_cut is missing on 6 of the 8 brackets (ISO 12800 AF boxes under the 240 px minimum side).
- The steps are 17-40 px of disc each, so each bracket holds at most one frame inside the depth of focus.

**To join the truth set**, stack0929 needs an object distance that does not come from the readings: either owner pair picks on it
(as H / C, then the same geometry fit) or a measured subject distance. A peak found by Green Detail would make the label depend
on a sharpness reading. **Not added.**

### 4. Body-invariant threshold (cut / f50_sys; f50_sys from pixel box x OLPF x diffraction at the frame's N and pitch)

| regime | n (sharp) | f50_sys | absolute cut: AUC, best threshold | ratio cut / f50: AUC, best threshold |
|---|---|---|---|---|
| f <= 6.3 | 867 (72) | 0.241-0.248 | 0.916, 0.118 | 0.915, 0.476 |
| f >= 11 | 182 (8) | 0.161-0.198 | 0.956, 0.118 | 0.967, 0.735 |

- The ratio does not collapse the two regimes (0.48 vs 0.74). The absolute threshold happens to agree (0.118 both).
- The f >= 11 sharp class is 8 frames, most of them from stack0929 with the doubtful labels, so this is inconclusive.
- In body-invariant form the pooled ratio threshold is cut / f50_sys <= 0.477, which is 0.118 cy/px at f/5.6 on the R5 Mark II.
- A body with another pitch needs this form, but its value is not yet tested beyond one body.

### Verdict (revises the recommendation above)

**raw_cut alone is not the single-shot sharp / soft reading.** It wins the stacks because their exposure and content are fixed
per stack, but its cutoff is a noise-detection limit. On the owner sets it reads low-contrast or underexposed sharp targets soft
(card 1, R52_2706) and smeared or soft high-SNR targets sharp (card 2).

The physical fix (proposal): compare the measured cutoff with the cutoff a perfectly focused image of the same content and SNR
would reach:
- content level from the frame's own low band;
- extrapolated through the system MTF (pitch, OLPF, diffraction);
- against the frame's own noise line.

The deficit (expected minus measured, in octaves) is the blur evidence. Noise and contrast then set the expected cutoff (the
limit) instead of lowering the reading. This is the Resolvable Blur construction of KB 5bl applied to the cutoff. Pre-register and
test it on H + C (truth) with the owner sets as check.
