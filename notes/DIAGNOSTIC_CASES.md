# Diagnostic Cases & Edge-Case Frame Tally

This document tracks real-world diagnostic archives and problematic frames submitted for investigation, their physical properties, observed failure modes, and resolutions. We revisit these frames during future ranking and model refits to prevent regressions.

---

## Case 1: Low-Contrast In-Focus Edge Dragged Down by Burst Spread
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
