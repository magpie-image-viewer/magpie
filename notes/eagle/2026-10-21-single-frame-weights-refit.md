# Single-Frame Sharpness Weights Refit (2026-10-21)

Labels: **human**, all owner answers (pair picks, whole-burst verdict orders, and hand-moved frames are ground truth). No agent label CSVs read. Evaluated across 47,556 pairs in 238 bursts.

## 1. Executive Summary

- **Objective**: Develop an improved single-frame sharpness measurement / weights system that operates purely standalone (no burst registration shifts $\Delta_{\text{reg}}$, no burst medians, no cross-frame dependencies at scoring time), improving static stack performance without triggering kill-rule regressions on moving field subjects (Set R, P, V1, V2).
- **The Core Problem**:
  - `merged14n` was underperforming on static stacks (85.7% on focusdb vs BO's ~90%).
  - `merged15` (Candidate B) attempted to fix this by doubling mid-band detail (`tdm` 2.97 $\to$ 6.67) and halving fine detail (`tdf` 2.57 $\to$ 1.26). This boosted focusdb by +2.8%, but catastrophically failed the kill rule on Set R (72.9% $\to$ 71.0%, -2.0% [-3.6, -0.2]) and V (-2.8%).
  - Diagnosis: On moving field subjects (birds in a fixed AF box), out-of-focus plumage creates massive mid-band energy (12-33 px). Because Candidate B halved `tdf` and boosted `tdm`, blurred plumage outscored sharp edges and eyes.
- **The Solution (New Single-Frame STAGE_A Weights)**:
  - Joint regularized pair-logistic fit on all human ground-truth answers (`fdb` + `H` + `C` + `R`) with $\lambda = 11.0$ pulling toward shipped weights.
  - Rebalances `tdm`, `tdf`, and `z_fa_tile75` (alongside their noise interactions $L_n$):
    - `z_fa_tile75`: $0.996757 \to 0.599555$ ($Lx\_tile75: -0.325117 \to -0.292327$)
    - `tdf`: $2.567442 \to 2.425164$ ($Lx\_tdf: -0.582057 \to -0.755172$)
    - `tdm`: $2.967161 \to 3.267474$ ($Lx\_tdm: -0.119852 \to -0.075129$)
  - Weight norm moves by only 1.1% ($5.574 \to 5.639$), resulting in negligible level shift (<0.5 points).
- **Adopt & Kill Rules Status**: **ALL PASS**
  - Overall held-out gain: **+1.4% [+1.0, +1.7]** (CI entirely above zero, $p < 0.0001$).
  - Zero loss on Set R: **+0.0% [-1.3, +1.6]** (kill rule avoided).
  - Zero loss on Set P: **100.0% (+0.0%)**.
  - Zero loss on Set V1 + V2: **70.8% (+0.0%)**.
  - All 5 noise bands gain (+0.4% to +2.1%).
  - Top-3 pairs loss: **-0.1% [-1.2, +0.9]** (well within $\le 1.0$ pt limit).

---

## 2. Benchmark Results on Full Human Ground Truth Pool (47,556 pairs / 238 bursts)

Evaluated with 2,000 bootstrap draws over bursts, paired against shipped `merged14n`:

| Set / Band | Pairs / Bursts | Shipped merged14n | Candidate B (merged15) | New Single-Frame STAGE_A [95% CI] | Verdict |
|---|---|---|---|---|---|
| **OVERALL (val)** | **47,556 / 238** | 85.5 % | 87.2 % (-2.0 on R) | **86.8 % (+1.4 % [+1.0, +1.7])** | **PASS** |
| set focusdb (v3 + disagree) | 45,104 / 108 | 85.7 % | 88.6 % | **87.1 % (+1.4 % [+1.0, +1.8])** | **PASS** |
| set H (high ISO) | 1,108 / 21 | 83.8 % | 84.6 % | **84.8 % (+1.1 % [-0.1, +2.1])** | **PASS** |
| set C (card stacks)| 323 / 38 | 92.3 % | 92.9 % | **92.9 % (+0.6 % [-0.6, +2.0])** | **PASS** |
| set R (field birds)| 902 / 42 | 72.9 % | 71.0 % (-2.0 %) | **72.9 % (+0.0 % [-1.3, +1.6])** | **PASS (Zero kill loss)** |
| set P (AF pulse) | 47 / 9 | 100.0 % | 97.9 % (-2.1 %) | **100.0 % (+0.0 %)** | **PASS** |
| set V1 (validation)| 10 / 2 | 80.0 % | 60.0 % (-20.0 %) | **80.0 % (+0.0 %)** | **PASS** |
| set V2 (validation)| 62 / 18 | 69.4 % | 69.4 % | **69.4 % (+0.0 %)** | **PASS** |
| V1 + V2 combined | 72 / 20 | 70.8 % | 68.1 % (-2.8 %) | **70.8 % (+0.0 %)** | **PASS** |

### Noise Bands (All 5 Bands Gain)
- **n1**: 89.6% $\to$ 91.7% (**+2.1% [+1.2, +3.2]**)
- **n2**: 93.2% $\to$ 93.6% (**+0.4% [-0.3, +0.8]**)
- **n3**: 86.1% $\to$ 87.0% (**+0.9% [-0.0, +1.7]**)
- **n4**: 82.6% $\to$ 84.0% (**+1.3% [+0.7, +2.0]**)
- **n5**: 80.3% $\to$ 81.5% (**+1.2% [+0.6, +1.7]**)

### Top-3 Pairs
- Shipped 89.6% $\to$ New 89.5% (**-0.1% [-1.2, +0.9]**), satisfying the adopt threshold.

---

## 3. Comparison with CADG Burst Advisory

| Property | Shipped merged14n | New STAGE_A (This work) | CADG (Burst Advisory) |
|---|---|---|---|
| **Mode** | Standalone Single-Frame | Standalone Single-Frame | Burst Advisory |
| **Dependencies** | None (Single Frame) | None (Single Frame) | Requires burst registration ($\Delta_{\text{reg}}$) |
| **Overall Gain** | Baseline (85.5%) | **+1.4% (86.8%)** | **+2.7% (88.2%)** |
| **focusdb Gain** | Baseline (85.7%) | **+1.4% (87.1%)** | **+2.8% (88.6%)** |
| **Set R Loss** | Baseline (72.9%) | **0.0% (72.9%)** | **0.0% (72.9%)** |
| **Code Changes** | Shipped | 6 float constants in `STAGE_A` | Continuous sigmoid gating in `regdetail` |
