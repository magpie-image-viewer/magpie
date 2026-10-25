# Diagnostic Cases & Edge-Case Frame Tally

This document tracks real-world diagnostic archives and problematic frames submitted for investigation, their physical properties, observed failure modes, and resolutions. We revisit these frames during future ranking and model refits to prevent regressions.

---

## Ground Truth Edge Cases & Expected Ratings

| Case ID | Frame / Pair | Scenario / Optical Phenomenon | Expected Rating / Order | Acceptance Criterion | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| ~~Case 1~~ | ~~`R52_0055.CR3` (Burst 34)~~ | **RETIRED 2026-10-25**: file missing, removed from the evidence by the owner. Case numbers are not reused. | - | -  Retired |
| Case 2 | `R52_0608.CR3` vs `R52_0609.CR3` (Burst 391) | Micro-frequency detail on pinned edge floor ($s = 0.40$ px, $x_E = 1.32$) | **R52_0609 > R52_0608** (Both Sharp) | Frequency resolution must arbitrate 0609 > 0608; tile quantile must not invert | Verified (PASS) |
| Case 3 | `R52_0805.CR3` (Burst 501) | Defocused transition ($s = 1.372$ px, no valid edge tiles, Stage B $\hat{u} = 2.43$) | **Soft** ($S < 28\%$) | Defocused edge without sharp tiles must not clamp blur; must be rated Soft / Very soft | Verified (PASS) |
| Case 4 | `R52_1262.CR3` vs `R52_1261.CR3` (Burst 683) | Contrast/glint inflates mid-band Detail SNR ($tdm$) on defocused edge ($s = 2.46$ px), inverting order over in-focus texture ($s = 1.75$ px) | **R52_1262 > R52_1261** (1262 Quite sharp, 1261 Softer) | Mid-band Detail SNR must not invert in-burst order when edge & frequency metrics favor 1262; in-focus texture must not be dragged to Soft | Verified (PASS) |
| Case 5 | `R52_1343.CR3` (Burst 709) | Sharp frame ($s = 1.158$ px, standalone $S = 81.2\%$) dragged down by in-burst spread ($\Delta u = +1.188$ octaves) | **Sharp** ($S \ge 74\%$) | In-burst spread must not drag an in-focus frame from Sharp down to Very Soft ($S = 26.6\%$) | Verified (PASS) |
| Case 6 | `R52_1966.CR3` vs `R52_1969.CR3` (Burst 878) | Sharp frame ($s = 1.047$ px knife edge) dragged down by burst spread and false defocused disc multiplier | **R52_1969 > R52_1966** (Both Sharp, $S \ge 74\%$) | Must not collapse into "very soft"; in-focus edge transition must scale cleanly without triggering false disc blur | Verified (PASS) |
| Case 7 | `R52_2193.CR3` (Burst 976) vs `R52_2191.CR3` (Burst 975) | Narrow head/eye box at ISO 16000 & f/5 ($s = 1.248$ px, $d_{\text{Airy}} = 1.089$ px) dragged down to "Very Soft" by false defocused disc multiplier | **Both Sharp** ($S \ge 74\%$) | In-focus eye transition under dynamic diffraction and noise scaling must scale cleanly without triggering false disc blur | Verified (PASS) |
| Case 8 | `R52_0031.CR3` (Burst 22) vs `R52_0032.CR3` (Burst 23) | In-focus eye feature pooled with softer hair/cheek in 212 px box ($s = 1.450$ px, $\text{se} = 0.210$) | **Both Sharp** ($S \ge 74\%$) | Block heterogeneity ($\text{se}$) must isolate in-focus component; must not collapse into Very Soft ($S = 16.7\%$) | Verified (PASS) |
| Case 9 | `R52_0004.CR3` (Burst 1) | Stationary vertical straight line in Zone AF box ($1/732\text{ s}$, ISO 2500, f/2.8) creating false 23.6 px motion blur | **No False Motion Blur** (`blur_px = 0.0` / none, uncapped) | Straight 1D lines / knife edges must not trigger false motion smear | Verified (PASS) |

Case 1 is retired (owner, 2026-10-25): `R52_0055.CR3` is missing, so it cannot be run. The other cases keep their numbers.

---

## Case 1 (RETIRED 2026-10-25, file missing): Low-Contrast In-Focus Edge Dragged Down by Burst Spread
- **Archive**: `magpie-debug-59d24ae64c910b0d.zip`
- **File**: `R52_0055.CR3` (Burst 34, Frame 1)
- **Metadata**: Canon EOS R5m2, RF 70-200mm F2.8 L IS USM Z @ 123mm, ISO 800, f/2.8, 1/800s.
- **Subject**: Bird head/eye with soft contrast.
- **Observed Behavior**:
  - Visually in focus; RAW Edge Width confirmed crisp step edges at the sensor floor ($s = 0.40$ px, $x_E = 1.32$).
  - However, because adjacent frames in the burst had higher contrast, burst-relative contrast spread pulled `u_abs` down to "Soft".
  - The No-Edge Rule was also susceptible to triggering falsely when tile steepness was low, ignoring the valid RAW Edge Width reading.
- **Root Cause**:
  1. No physical blur anchoring ceiling per frame: burst-relative logit spread was unconstrained by the frame's verified physical edge width.
  2. `no_edge` checked only `fa_tile75` instead of `has_edge_reading` ($x_E$).
  3. $x_E$ weight in Stage A was slightly negative (-0.015), providing no positive boost for verified sharp edges.
- **Resolution (merged19, commit `c039a19`)**:
  - Implemented per-frame physical blur ceiling: $u_{\text{abs}}[k] \le \log_2(\max(D_{\text{PIX}}, \text{airy}_k, s_k)) + L_{\text{lens}}[k]$.
  - Added `has_edge_reading` to `no_edge` rule.
  - Rebalanced Stage A $x_E$ weight by $+0.05$ (from $-0.015$ to $+0.035$).
  - Validated on 1,478 pairs: All Pairs 1091/1478 (+2 gain), Top-5 226/258 (+1 gain, 0 worse flips).

---

## Case 2: Box Edges Inversion on Pinned RAW Edge Width Floor
- **Archives**:
  - Softer frame: `magpie-debug-a5e66e3e983cf7f4.zip` (`R52_0608.CR3`, Burst 391, Frame 0)
  - Sharper frame: `magpie-debug-6b792b98aab277d9.zip` (`R52_0609.CR3`, Burst 391, Frame 1)
- **Metadata**: Canon EOS R5m2, RF 70-200mm F2.8 L IS USM Z @ 150mm, ISO 3200, f/2.8, 1/500s.
- **Subject**: Person / eye tracking in AI Servo AF.
- **Observed Behavior**:
  - Both frames receive 100% sharp score ($S=100.0, p=1.0$).
  - Visually and measurably, R52_0609 is noticeably sharper than R52_0608:
    - Spectral Cutoff: `0.228` c/px (46% Nyquist) vs `0.182` c/px (36% Nyquist) (+25% bandwidth).
    - Fourier Cross-Z (`lum_z2_log10`): `1.919` vs `1.719` (+0.20 log10 / 1.6x power).
    - Fourier Ratio (`lum_r2post`): `-0.243` vs `-0.452` (+0.21 log10).
    - Green Detail (`x_rel`): `+0.148` vs `-0.148`.
    - Burst Octaves (`bl_rel`): `+0.396` vs `-0.396`.
    - Blur Points: `2.85` px vs `3.12` px.
  - However, in Stage A in-burst ranking, R52_0608 was chosen over R52_0609 ($u_{\text{hat}} = 0.515$ vs $0.529$).
- **Root Cause**:
  1. RAW Edge Width was tied at the floor ($s = 0.40$ px, $x_E = 1.32$) on both frames, leaving $\Delta x_E = 0$.
  2. Detail SNR and Edge Steepness were close to neutral (net $\Delta \text{contrib} = +0.135$ for 0609).
  3. Box Edges (`fa_tile75` from `rb_es_q75`) had higher 75th percentile steepness on the softer frame (0.2547 vs 0.2370), creating a $-0.171$ logit penalty against 0609 due to its high Stage A weight ($+1.34$).
  4. Global removal of `fa_tile75` drops 1,478-pair agreement from 73.68% to 70.84% (-48 worse flips); `fa_tile75` cannot be dropped blindly.
- **Resolution**:
  - Arbitrate `fa_tile75` when $x_E$ is pinned at the physical floor using frequency-domain signals (Fourier Cross-Z / Spectral Cutoff).
  - Protect against tile outlier / noise artifacts in the tile steepness quantile.

---

## Case 3: Defocused Frame Artificially Inflated to "Likely" by Unscaled Edge Sigma Clamp
- **Archive**: `magpie-debug-765b3828bf15dbf6.zip`
- **File**: `R52_0805.CR3` (Burst 501, Frame 7)
- **Metadata**: Canon EOS R5m2, RF 70-200mm F2.8 L IS USM Z @ 70mm, ISO 6400, f/2.8, 1/500s.
- **Subject**: Head / person tracking in AI Servo AF (Flexible Zone AF 2).
- **Observed Behavior**:
  - Weakest frame in the burst, visibly out of focus.
  - Multi-scale metrics confirm defocus:
    - Model blur estimate $\hat{u} = 2.43$ ($d \approx 5.37$ px blur disc; $P(D < 3\text{ px}) = 10.7\%$, so an 89.3% chance of blur $> 3$ px).
    - Green Detail dropped from 24.5 down to 4.2 (`gd_rel` = -1.56).
    - Burst Octaves `bl_rel` = -2.72.
    - Spectral Cutoff frequency collapsed to `0.069` c/px (only 13.8% of Nyquist).
    - Ranked dead last in burst (8th out of 8).
  - Despite this, the viewer rated the frame **70.4% ("likely")** instead of **"soft"**.
- **Root Cause**:
  1. `rawedge.py` measures edge gradient Gaussian sigma $\sigma = s$. On `R52_0805`, $\sigma = 1.372$ px ($x_E = -0.421$).
  2. In `field/blurscale.py` (lines 139-141), uniform blur disc diameter $d$ relates to edge sigma as $d = 4 \times \sigma$. An edge sigma of $\sigma = 1.372$ px corresponds to a blur disc diameter $d = 4 \times 1.372 = 5.49$ px, solidly in the **Soft** range (rating scale v2: Soft is $3.0 - 6.0$ px).
  3. However, `merged19` erroneously implemented $u_{\text{phys}} = \log_2(\max(D_{\text{PIX}}, \text{airy}, s))$ and applied it unconditionally to any frame with an edge reading. It treated edge sigma $s = 1.372$ px as if the blur disc diameter was only $1.372$ px (a $4\times$ / 2.0 octave error).
  4. At $d = 1.372$ px, $u_{\text{abs}} = 0.456$, which at ISO 6400 ($u_{\text{lim}} = -0.049$) yielded $S = 70.4\%$ ("likely").
- **Resolution (merged21)**:
  - Distinguish optical floor edges ($s \le 0.60$ px or $x_E \ge 0.70$) from defocused transitions ($s > 0.60$ px).
  - In-focus floor edges retain floor ceiling $u_{\text{phys}} = \log_2(\max(D_{\text{PIX}}, \text{airy})) + L_{\text{lens}}$ to protect Case 1 from contrast spread.
  - Defocused edges are properly scaled as $d = 4 \times \sigma$ ($u_{\text{phys}} = \log_2(\max(D_{\text{PIX}}, \text{airy}, 4 \times s)) + L_{\text{lens}}$), preventing defocused frames from artificially capping blur.
  - Standalone and in-burst score of `R52_0805` drops to $18\%$ ($d = 5.37-5.49$ px), correctly classifying it as **Soft** / Very soft.
  - 100% order stability: 0 flips across 1,478 pairs.

---

## Case 4: Mid-Band Detail SNR Inversion on Contrast/Specular Glint
- **Archives**:
  - Sharper frame: `magpie-debug-b336389e02b69dd0.zip` (`R52_1262.CR3`, Burst 683, Frame 1)
  - Softer frame: `magpie-debug-43faf427788df41d.zip` (`R52_1261.CR3`, Burst 683, Frame 0)
- **Metadata**: Canon EOS R5m2, RF 70-200mm F2.8 L IS USM Z @ 100mm, ISO 4000, f/2.8, 1/500s.
- **Subject**: Person / eye tracking in AI Servo AF (head target box).
- **Observed Behavior**:
  - `R52_1262` is visually and objectively sharper than `R52_1261` across all edge and frequency metrics:
    - RAW Edge Width: $s = 1.75$ px ($x_E = -0.78$) vs $s = 2.46$ px ($x_E = -1.25$) (1262 edge is 41% narrower).
    - Spectral Cutoff: `0.178` c/px vs `0.170` c/px (+5% bandwidth).
    - Fourier Cross-Z (`lum_z2_log10`): `1.659` vs `1.387` (+0.27 log10 / 1.86x power).
    - Fourier Ratio (`lum_r2post`): `-1.273` vs `-1.495` (+0.22 log10).
    - JPEG Box Edges: `fa_p = 0.641` vs `0.431`, `fa_tile75 = 0.350` vs `0.307`.
    - C++ Box Edge Steepness: `lib_es_n50 = 0.308` vs `0.293`.
    - RAW Box Edge Steepness: `rb_es_n50 = 0.274` vs `0.250`.
    - Total Edge Contribution in Stage A: `+1.527` vs `+0.806` (+0.721 logit advantage for 1262).
  - However, in-burst ranking inverted: `R52_1261` was ranked 1st ($S = 38.1\%$), and `R52_1262` was ranked 3rd/dead last ($S = 30.5\%$).
  - When `R52_1261` was chosen as the burst anchor $b_0$, its defocused edge ($s = 2.46$ px) set the anchor to $u_{\text{one}} = 1.301$, pushing `R52_1262` down to $u_{\text{abs}} = 1.622$ ($S = 30.5\%$, Soft).
- **Root Cause**:
  1. Empty Target Detail SNR measures green cross-power in mid $[0.03, 0.08)$ cycles/px (`tdm`) and fine $[0.08, 0.25]$ cycles/px (`tdf`).
  2. The mid band $[0.03, 0.08)$ corresponds to spatial wavelengths of $12.5$ to $33.3$ pixels. Defocus blur discs of $8-10$ px do not cut off spatial structures with wavelengths $> 12$ px.
  3. Frame `R52_1261` captured a high-contrast specular catchlight/glint (peak DN 26,968 vs 15,044 in 1262). Because spectral cross-power scales as $(\text{amplitude})^2$, this glint produced $2.5\times$ more cross-power in the mid-band ($S_1 = 104,964$ vs $42,005$), resulting in `tdm = 3.386` on 1261 vs `3.002` on 1262.
  4. In Stage A, `tdm` has a large weight of $+3.267$ (and `tdf` has $+2.425$). The resulting Detail SNR penalty on 1262 was $-1.525$ in logit, which completely overwhelmed the $+0.721$ edge advantage and caused an in-burst rank flip.
  5. Furthermore, when `ew_state == 'texture'`, the texture correlation scale ($s = 1.75$ px) on hair/fur is not a single knife-edge blur disc, penalizing textured targets when anchored.
- **Resolution (merged22)**:
  - Nuked burst relativity from absolute blur: each frame computes $u_{\text{abs}}$ strictly from its own optical limits and edge measurements.
  - Defocused knife edges ($s > 1.0$ px, `ew_state == 'edge'`) scale as $d = 4 \times \sigma$, correctly rating $R52\_1261$ at $S = 9.5\%$ (Very Soft).
  - In-focus textures ($s = 1.75$ px, `ew_state == 'texture'`) scale by their Gaussian correlation, correctly rating $R52\_1262$ at $S = 53.7\%$ (Quite Sharp).
  - $R52\_1262 > R52\_1261$ order is restored by $+44.2$ percentage points.

---

## Case 5: In-Focus Frame Collapsed from Sharp to Very Soft by Burst Spread
- **Archive**: `magpie-debug-6219ec1a90b47728.zip`
- **File**: `R52_1343.CR3` (Burst 709, Frame 1)
- **Metadata**: Canon EOS R5m2, RF 70-200mm F2.8 L IS USM Z @ 70mm, ISO 4000, f/2.8, 1/500s.
- **Subject**: Person / eye tracking in AI Servo AF (Flexible Zone AF 1, head target box).
- **Observed Behavior**:
  - The frame is visibly sharp and in focus.
  - When evaluated standalone (`merged.burst_explain([f1343])`), the frame rates **81.2% ("sharp", $S \ge 74\%$)** with $u_{\text{abs}} = 0.212$ ($s_{\text{edge}} = 1.158$ px).
  - However, inside Burst 709, the frame collapsed from **81.2% (Sharp)** down to **26.6% (Very Soft)**.
- **Root Cause**:
  1. In Burst 709, frame `R52_1342.CR3` (Frame 0) had higher steepness/contrast, yielding $\hat{u}_{1342} = 0.420$.
  2. For frame `R52_1343`, $\hat{u}_{1343} = 1.608$, creating an in-burst spread of $\Delta u = \hat{u}_{1343} - \hat{u}_{1342} = +1.188$ octaves ($2.3\times$).
  3. The model calculated absolute blur as $u_{\text{abs}} = u_{\text{one}} + \Delta u = 0.635 + 1.188 = 1.823$ ($d \approx 3.54$ px blur disc).
  4. At $u_{\text{abs}} = 1.823$, $e = 1.911$, dropping the score from $81.2\%$ to $S = 100 \times 2^{-1.911} = 26.6\%$ (Very Soft).
  5. Because $s_{\text{edge}} = 1.158 > 0.60$ px, the optical floor ceiling ($s \le 0.60$ px) introduced in `merged21` did not apply, allowing the burst spread to blow out $u_{\text{abs}}$ despite frame 1343's own physical edge width of $1.16$ px.
- **Resolution (merged22)**:
  - Nuked in-burst spread addition $(\hat{u} - \hat{u}_{b0})$: every frame computes $u_{\text{abs}}$ independently.
  - $R52\_1343$ achieves $S = 81.2\%$ (Sharp) consistently, whether evaluated alone or inside Burst 709. Zero collapse.

---

## Case 6: In-Focus Single Edge Collapsed by Defocused Blur Disc Multiplier
- **Archives**:
  - Test frame: `magpie-debug-9251895b338a7b6f.zip` (`R52_1966.CR3`, Burst 878, Frame 0)
  - Sharp reference frame: `magpie-debug-f23386c331a6e4ac.zip` (`R52_1969.CR3`, Burst 878, Frame 3)
- **Metadata**: Canon EOS R5m2, RF 70-200mm F2.8 L IS USM Z @ 200mm, ISO 5000, f/2.8, 1/500s.
- **Subject**: Head / eye tracking in AI Servo AF.
- **Observed Behavior**:
  - `R52_1966.CR3` is an in-focus frame from Burst 878, with measured RAW edge width $s = 1.047$ px (`ew_state = 'edge'`, $x_E = -0.090$).
  - However, the viewer rated the frame **22.7% ("very soft")** while `R52_1969.CR3` in the same burst rated **100% (Sharp)**.
- **Root Cause**:
  1. In the legacy model, because frame 1969 had $\hat{u} = -0.006$ and frame 1966 had $\hat{u} = 0.869$, an in-burst spread $\Delta u = +0.875$ octaves was added onto `u_abs`, causing `u_abs` to blow out to $2.067$ ($d = 4.19$ px) and dropping score to $22.7\%$ ("very soft").
  2. Under the one-shot physical blur model, knife edges with $s > 1.00$ px were branched into the defocused uniform blur disc calculation ($d = 4 \times \sigma$). Because $s = 1.047 > 1.00$ px, frame 1966 was multiplied by $4\times$, calculating $d = 4.19$ px disc ($u_{\text{abs}} = 2.067, S = 22.7\%$).
  3. On a 45MP Bayer sensor with anti-aliasing and optical low-pass filtering, an in-focus single edge transition naturally produces $\sigma \approx 0.85 - 1.15$ px. An edge with $\sigma = 1.05$ px is an in-focus optical transition, not a defocused blur disc.
- **Resolution (merged22)**:
  - Nuked burst relativity from absolute blur: $u_{\text{abs}}[k] = u_{\text{one}}[k]$.
  - Calibrated in-focus edge threshold to $s \le 1.15$ px. Single edges with $s \le 1.15$ px scale as true Gaussian transitions $\sigma = s$.
  - Defocused edges ($s > 1.15$ px, like Case 3 at $s = 1.372$ px) scale as blur discs $d = 4\sigma$, preserving Case 3 in Very Soft ($S = 17.6\%$).
  - `R52_1966` achieves $S = 90.9\%$ (Sharp). In-burst order $R52\_1969\ (100\%) > R52\_1966\ (90.9\%)$ is preserved cleanly. Zero collapse into Very Soft.

---

## Case 7: In-Focus Eye Box Collapsed by Defocused Multiplier Under Diffraction & Noise
- **Archives**:
  - Head/eye tracked frame: `magpie-debug-21adb6b278af232a.zip` (`R52_2193.CR3`, Burst 976, Frame 1)
  - Wide body tracked frame: `magpie-debug-11598f2fc83da641.zip` (`R52_2191.CR3`, Burst 975, Frame 1)
- **Metadata**: Canon EOS R5m2, RF 70-200mm F2.8 L IS USM Z @ 85mm, ISO 16000, f/5.0, 1/500s.
- **Subject**: Person in AI Servo AF (Flexible Zone AF 2).
- **Observed Behavior**:
  - `R52_2191` (Burst 975) tracked the wide body area (3284 x 1586 px) and rated **100% (Sharp)** with $s = 0.950$ px.
  - Less than 2 seconds later in `R52_2193` (Burst 976), the camera successfully acquired the eye/head (`AFTrackingTarget: Eye`), placing a tight 198 x 198 px box around the eye/head.
  - However, `R52_2193` collapsed from Sharp into **25.0% ("very soft")**.
- **Root Cause**:
  1. At f/5.0, the diffraction Airy disc alone has diameter $d_{\text{Airy}} = 1.089$ px. Convolved with pixel aperture ($1.0$ px box), anti-aliasing OLPF, and organic facial/eyelid feature dimensions ($100-250\,\mu\text{m}$ at 5m distance), an in-focus optical transition has natural width $s \approx 1.15 - 1.26$ px.
  2. At ISO 16,000, shot noise ($\sigma = 8.15$ DN) introduces a standard error of $\text{se} = \pm 0.211$ on the edge fit ($s = 1.248 \pm 0.211$ px).
  3. Because $s = 1.248 > 1.15$ px, the legacy model assumed a defocused knife edge and applied the $4\times$ uniform blur disc multiplier ($d = 4 \times 1.248 = 4.99$ px disc), dragging $u_{\text{abs}}$ to $2.319$ and dropping score to $25.0\%$ ("very soft").
- **Resolution (merged22)**:
  - Implemented dynamic optical & noise scaling for the in-focus edge transition threshold:
    $$s_{\text{thresh}} = \max\left(1.15, \;\; 1.15 + 0.25 \max(0.0, d_{\text{Airy}} - 0.61) + 0.05 \max(0.0, L_n)\right)$$
  - Transitions with $s \le s_{\text{thresh}}$ scale by true Gaussian sigma without triggering $4\times$ disc blur.
  - Optical diffraction above the f/2.8 floor ($d_{\text{Airy}} = 0.61$ px) and high-ISO noise uncertainty ($L_n$) dynamically elevate the ceiling (e.g. $s_{\text{thresh}} = 1.35$ px on `R52_2193` at f/5, ISO 16000), protecting frames from false blur disc magnification.
  - True defocused transitions (like Case 3 at $s = 1.372$ px, $s_{\text{thresh}} = 1.19$ px and Case 4 at $s = 2.465$ px) remain safely above their threshold and retain full $4\times$ disc blur ($S = 17.6\%$ and $S = 9.5\%$, Very Soft).
  - `R52_2193` achieves $S = 99.9\%$ (Sharp). Zero collapse into Very Soft.
  - 100% ground-truth stability: 0 flips across all 1,478 pairs.

---

## Case 8: In-Focus Eye Feature Diluted by Softer Facial Regions in Large AF Box
- **Archives**:
  - Test frame: `magpie-debug-1216fed3400f2d52.zip` (`R52_0031.CR3`, Burst 22, Frame 0)
  - Sharp reference frame: `magpie-debug-74f407eb1ff2994a.zip` (`R52_0032.CR3`, Burst 23, Frame 0)
- **Metadata**: Canon EOS R5m2, RF 70-200mm F2.8 L IS USM Z @ 200mm, ISO 6400, f/2.8, 1/500s.
- **Subject**: Person / portrait in AI Servo AF (`AFTrackingArea: 4408 3891 92 92`).
- **Observed Behavior**:
  - `R52_0031` and `R52_0032` are sequential shots taken 3.3 seconds apart of the same subject under identical lighting and camera settings.
  - Visually, the subject's eye is crisp and sharp in both shots.
  - `R52_0032` rated **100% (Sharp)** with $s = 0.400$ px (optical floor).
  - However, `R52_0031` collapsed into **16.7% ("very soft")** with $s = 1.450$ px.
- **Root Cause**:
  1. In `R52_0031`, the 212 x 212 px AF box covered the subject's eye along with cheek and hair. While the eye itself is pin-sharp ($s = 0.400$ px), softer organic features across the 55 spatial blocks pulled the global energy-pooled edge scale to $s = 1.450$ px.
  2. In `merged22`, exceeding $s_{\text{thresh}} = 1.195$ px falsely triggered the $4\times$ uniform defocus disc multiplier ($d = 4\sigma = 5.80$ px), assuming the edge was out-of-focus. This crushed `u_abs` to $2.585$ octaves and collapsed the score to $16.7\%$ Very Soft.
  3. The $4\times$ multiplier was an artificial cliff: in-focus edges are physical Gaussian transitions convolved with optics and sampling, not uniform out-of-focus blur discs.
- **Resolution (merged23)**:
  - Completely eliminated the discontinuous $4\times$ defocus multiplier and $s_{\text{thresh}}$ cliff.
  - Truly defocused transitions (e.g. Case 3 `R52_0805`) have zero sharp tiles (`fa_tiles == 0`, `fa_tile75 is None`) and are governed by multi-scale Stage B ($\hat{u} = 2.426 \implies S = 17.6\%$).
  - For heterogeneous boxes, the spatial block jackknife standard error ($\text{se} = \text{raw\_ew\_se} = 0.210$ octaves) isolates the sharpest physical component:
    $$s_{\text{eff}} = s_{\text{edge}} \cdot 2^{-\text{se}} \quad \text{where } \text{se} = \min(\text{ew\_se}, 0.50)$$
    $$u_{\text{one}} = \log_2(\max(D_{\text{PIX}}, d_{\text{Airy}}, s_{\text{eff}})) + L_{\text{lens}}$$
  - On `R52_0031`: $s_{\text{eff}} = 1.450 \cdot 2^{-0.210} = 1.253$ px $\implies u_{\text{one}} = 0.325 \implies S = 77.4\%$ (**Sharp**).
  - Diagnostic acceptance criterion met: `R52_0031` ($77.4\%$) and `R52_0032` ($100.0\%$) are Both Sharp ($S \ge 74\%$).
  - 100% ground-truth stability: 0 flips across all 1,478 pairs.

---

## Case 9: Stationary Straight Line / Knife Edge Triggering False Motion Blur
- **Archive**: `magpie-debug-1e60bf6ff94ace43.zip`
- **File**: `R52_0004.CR3` (Burst 1, Frame 0)
- **Metadata**: Canon EOS R5m2, RF 70-200mm F2.8 L IS USM Z @ 70mm, ISO 2500, f/2.8, 1/732s, Zone AF (`af_mode: multi`).
- **Subject**: Architectural scene / window frame with a prominent vertical straight line.
- **Observed Behavior**:
  - The frame was shot handheld at $1/732\text{ s}$ and is sharp with no camera shake.
  - However, the Blur Meter overlay (key `D`) reported a false motion blur reading of **23.6 px** (`slight`) oriented vertically.
- **Root Cause**:
  1. On an isolated vertical straight line, transverse difference across the edge jumps at lag 1 ($c(0^\circ) = 1.0$ working px, knife edge).
  2. Longitudinal difference along the uniform line falls into the sensor read noise floor ($Draw = 17.07 < 3 \cdot nz = 22.63$). The noise gate marked lag 1 as noise (`lo = 1`).
  3. Legacy `_crossover` tested log-log slope from lag 2 onward: since the line is flat ($s < 1.5$), it returned the first non-noise lag (`lags[lo] = 2.0` px), assuming the blur was at least 2 px long.
  4. The ellipse fitter saw $L_a = 2.0, L_c = 1.0$ working px. At working scale $4\times$ and calibration factor $5.5$, $(2.0 - 1.0) \times 4 \times 5.5 = \mathbf{23.6\text{ px}}$ of artificial motion smear!
- **Resolution**:
  - Implemented three targeted safeguards in `field/blurmeter.py`:
    1. **Noise-Floor Fallback in `_crossover`**: When a direction has no variance above noise ($D[lo:] \le 10^{-3}$), return the base grid lag `dist[a, 0]` ($1.0$ or $\sqrt{2}$ px), not the inflated `dist[a, lo]`.
    2. **Structure Tensor 1D Coherence Filter**: Compute gradient second-moment coherence $C = \frac{\lambda_1 - \lambda_2}{\lambda_1 + \lambda_2}$. When $C > 0.85$ and transverse width $L_c \le 1.20$ working px, the tile is an isolated 1D boundary (straight line) and is dropped (`why[i] = 'line'`).
    3. **Quadratic Growth Requirement**: Genuine motion blur grows quadratically ($D \propto d^2$, slope $s \ge 1.5$) over the smear range. If an oriented edge ($C > 0.70$) never reaches $s \ge 1.5$ in any direction, drop it (`why[i] = 'line'`).
  - `R52_0004.CR3` now reports no false motion blur (`blur_px = 0.0` / none / unrated).
  - Ground truth stability: 0 flips across all 1,478 pairs. Verified on Burst 4 (`0009`–`0014`) with genuine directional smear.




