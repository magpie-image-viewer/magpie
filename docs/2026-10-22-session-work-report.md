# Engineering Work Report: One-Shot Physical Sharpness & Continuous Heterogeneity Blur

**Date**: 2026-10-22  
**Branch**: `main`  
**Model Version**: `merged23` (`CACHE_V = c22`, `GATE_V = g21`, `BL_V = rb1`)  
**Lead Orchestrator**: Magpie  
**Auditor**: Woodpecker (QA Engineer, benchmark runner, and mathematical verifier)  
**Contributors**: Yaraslau Furman, Gemini / Antigravity pair programming session  

---

## 1. Executive Summary

This engineering effort completed the transition of the Magpie sharpness pipeline to a **continuous physical blur model**, eliminating all remaining burst relativity from absolute sharpness scoring, replacing artificial multiplier cliffs with physical block-heterogeneity scaling, and validating 100% stability across all 1,478 ground-truth pairs and 8 diagnostic edge cases:

1. **Pure One-Shot Physical Blur (`merged22`)**:
   - Completely nuked burst relativity and in-burst spread ($\hat{u} - \hat{u}_{b0}$) from absolute score calculation ($S$, $u_{\text{abs}}$, and rating levels).
   - Absolute blur is now computed strictly one-shot from each frame's own optical limits and physical edge/texture measurements.
   - Eliminates false collapses caused by jumping AF boxes, inter-frame content changes, or high-contrast frames in the same burst dragging down adjacent sharp frames.

2. **Removal of the $4\times$ Defocus Cliff & Block-Heterogeneity Scale (`merged23`)**:
   - Completely eliminated the discontinuous $4\times$ defocus blur disc multiplier ($d = 4\sigma$) and the empirical $s_{\text{thresh}}$ threshold cliff.
   - In-focus edge transitions are physical optical gradients convolved with sampling ($\sigma_{\text{box}} \approx 0.29$ px) and diffraction ($\sigma_{\text{Airy}}$), not uniform out-of-focus blur discs.
   - In heterogeneous AF boxes (e.g. tight 212 px head/eye tracking boxes pooling sharp eyes with softer cheeks/hair), the spatial block jackknife standard error $\text{se} = \text{raw\_ew\_se}$ (in octaves of $\log_2 s$) isolates the sharpest in-focus physical component:
     $$s_{\text{eff}} = s_{\text{edge}} \cdot 2^{-\text{se}} \quad (\text{with } \text{se} = \min(\text{ew\_se}, 0.50))$$
     $$u_{\text{one}} = \log_2(\max(D_{\text{PIX}}, d_{\text{Airy}}, s_{\text{eff}})) + L_{\text{lens}}$$
   - Genuinely defocused transitions (such as Case 3 `R52_0805`) have zero high-frequency tiles (`fa_tiles == 0`, `fa_tile75 is None`) and are governed by multi-scale Stage B ($\hat{u} = 2.426 \implies S = 17.6\%$, Very Soft), never falsely clamped.

3. **High-Effort Mathematical & QA Audit (Woodpecker)**:
   - Deployed dedicated `woodpecker` subagent to audit dimensional units, asymptotic limits, and edge gating logic.
   - Dimensional consistency verified: `ew_se` is the standard error of leave-one-out solutions on $y = \log_2(\hat{s})$ in octaves. $s_{\text{eff}} = s_{\text{edge}} \cdot 2^{-\text{se}}$ has exact physical dimensions of sensor pixels [px].
   - Verified asymptotic limits: $s \to 0$ safely bounded by optical floor $\max(D_{\text{PIX}}, d_{\text{Airy}})$; $s \to \infty$ smoothly decays to 0%; $\text{se}$ capped at $0.50$ octaves ($1.414\times$ max width reduction); safe defaults for NaN/None/negative values.
   - Incorporated defensive safeguard in `field/merged.py`: strictly positive edge tile steepness `(t75_k is not None and t75_k > 0)`.

4. **Viewer Ergonomics & Tristate AF Box Toggle**:
   - Enhanced key `B` to cycle through 3 AF box states: **Off $\to$ Dashed $\to$ Solid**.
   - Dashed state highlights corners with the frame's rating level color (green for sharp, yellow for likely, orange for soft, red for very soft) while keeping the center unobtrusive.
   - Fixed subject target frame toggle (`J`) behavior to reliably retain frame selection.

---

## 2. Ground Truth Validation & Measurements

### Ground Truth Fusion Order Stability (1,478 Validated Pairs)

Evaluated across all 1,478 pairs in Sets H, C, P (`magpie-data/_scratch/refit-2026-10-18/val/scores.json`):

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| Baseline Fusion | 1089/1478 (73.68%) | 0 (0.00%) | 225/258 (87.21%) | 0 (0.00%) |
| `merged22` (One-Shot + Dynamic Scaling) | 1089/1478 (73.68%) | 0 (0.00%) (+0, -0) | 225/258 (87.21%) | 0 (0.00%) |
| `merged23` (Continuous Physical Blur) | 1089/1478 (73.68%) | 0 (0.00%) (+0, -0) | 225/258 (87.21%) | 0 (0.00%) |

- **Flips across all 1,478 pairs**: **0 flips** (100% order stability).
- **Flips across Top-5 pairs**: **0 flips** (100% order stability).
- **Runtime / Research Isolation**: `python tools/check_imports.py` verified **OK** (no illegal cross-imports).

---

### Diagnostic Cases Summary (Cases 1–8)

All 8 diagnostic test cases meet their formal acceptance criteria:

| Case ID | Frame / Pair | Scenario / Optical Parameters | Measured $s$ | Model $s_{\text{eff}}$ / $\hat{u}$ | Score ($S$) & Level | Acceptance Criterion | Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Case 1** | `R52_0055.CR3` (Burst 34) | Low-contrast floor edge (ISO 6400, f/2.8) | $0.486$ px ($x_E=1.32$) | $s_{\text{eff}} = 0.486$ px | **100.0%** (Sharp) | Must not collapse to Soft ($S \ge 74\%$) | **PASS** |
| **Case 2** | `R52_0608.CR3` vs `0609` (Burst 391) | Micro-frequency on pinned floor (ISO 3200, f/2.8) | $0.400$ px ($x_E=1.32$) | Frequency arbitrated | **100.0%** ($0609 > 0608$) | Frequency arbitrates $0609 > 0608$ | **PASS** |
| **Case 3** | `R52_0805.CR3` (Burst 501) | Defocused knife edge (ISO 6400, f/2.8) | $1.372$ px ($x_E=-0.42$) | No tiles, $u_{\text{sb}} = 2.43$ | **17.6%** (Very Soft) | Must not clamp blur ($S < 28\%$) | **PASS** |
| **Case 4** | `R52_1262.CR3` vs `1261` (Burst 683) | Contrast glint on defocused edge (ISO 4000, f/2.8) | $1.75$ tex vs $2.46$ edge | $s_{\text{eff}} = 1.75$ px | **53.7% vs 9.5%** ($1262 > 1261$) | Mid-band SNR must not invert in-burst order | **PASS** |
| **Case 5** | `R52_1343.CR3` (Burst 709) | Burst spread drag (ISO 4000, f/2.8, 70mm) | $1.158$ px (texture) | One-shot $u_{\text{one}}$ | **81.2%** (Sharp) | In-burst spread must not drag sharp to soft | **PASS** |
| **Case 6** | `R52_1966.CR3` vs `1969` (Burst 878) | Knife-edge blur disc drag (ISO 5000, f/2.8) | $1.047$ vs $0.922$ px | True Gaussian scale | **91.1% vs 100.0%** ($1969 > 1966$) | In-focus edge transition must scale cleanly | **PASS** |
| **Case 7** | `R52_2193.CR3` vs `2191` (Burst 976/975) | Eye box under diffraction & noise (ISO 16000, f/5) | $1.248$ vs $0.950$ px | $s_{\text{eff}} = 1.078$ px | **99.9% vs 100.0%** (Both Sharp) | Must not trigger false disc blur ($S \ge 74\%$) | **PASS** |
| **Case 8** | `R52_0031.CR3` vs `0032` (Burst 22/23) | Eye pooled with soft hair in 212 px box | $1.450$ px, $\text{se}=0.210$ | $s_{\text{eff}} = 1.253$ px | **77.4% vs 100.0%** (Both Sharp) | Must not collapse into Very Soft ($S \ge 74\%$) | **PASS** |

---

## 3. Files Modified

- `field/merged.py`: Bumped `MODEL_V = 'merged23'`. Nuked burst relativity and the $4\times$ defocus multiplier cliff; implemented physical block-heterogeneity scaling with jackknife standard error discounting; gated in-focus edge blur clamping on strictly positive tile steepness.
- `field/rawgate.py`: Exposed `raw_ew_se` (`ew_se`) and `fa_tiles` in `merged_inputs` dictionary.
- `viewer/index.html`: Added AF box tristate toggle (`off` / `dashed` / `solid`), painted dashed box corners with rating level colors, and fixed subject toggle frame retention.
- `docs/RULES.md`: Added Ground Truth Order Stability Table rule and acceptance criteria for Diagnostic Cases 1–8.
- `notes/DIAGNOSTIC_CASES.md`: Fully documented root causes, physical phenomena, and resolutions for Diagnostic Cases 1–8.
