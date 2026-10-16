Written by a Gemini session (2026-10-15..17), unreviewed; claims unverified.

# High-ISO Sharpness NN (run_pairs): Model Integration Handoff

**Date**: 2026-10-15  
**Model Name / Identifier**: `run_pairs` (fine-tuned Architecture A on human pair picks)  
**Status**: Ready for runtime evaluation and pipeline integration  
**Artifact Directory**: `magpie-data/_scratch/nn-design/run_pairs/`

---

## 1. Executive Summary

- **Problem Addressed**: Hand-built focus scores (`mg_p` Fusion Score, Green Detail) degrade significantly at high noise (ISO 6400–51200). Prior NN runs trained on synthetic blur (Run 1) or physical focus-ladder labels (Run 2) failed to match human perceptual preferences on shoulders of focus sweeps.
- **Solution**: Fine-tuned Architecture A (84,523 parameters) directly on 1,108 human pairwise choices using Bradley-Terry logistic loss on RAW green planes.
- **Results**:
  - **Overall Decided Pair Accuracy**: **0.8881** across 1,108 human picks (up from 0.675 in Run 2, and beating Green Detail at 0.750).
  - **Top-Round Accuracy (near peak)**: **0.9308** across 159 hard near-focus pairs (beating Band Ladder at 0.918 and Run 2 at 0.874).
  - **Held-Out Validation Accuracy**: **0.8359** across 4 unseen test series spanning ISO 6400, 12800, 25600, and 51200.
  - **Runtime**: ~12 ms on 1 CPU thread (3 ms on 8 threads) for a 480 px crop via standard ONNX Runtime.

---

## 2. Model Deliverables

All artifacts are placed in `magpie-data/_scratch/nn-design/run_pairs/`:

| File | Size | Description |
|---|---|---|
| `model.onnx` | 341 KB | ONNX export (opset 17, dynamic dimensions), CPU-compatible |
| `best.pt` | 344 KB | PyTorch state dictionary (peak validation accuracy at Epoch 119) |
| `log.csv` | 14 KB | Step-by-step training curve (loss, train_acc, val_acc, val_top_acc) |
| `summary.json` | 1 KB | Full dataset evaluation and per-series breakdown |

---

## 3. Architecture & Input Specification

### 3.1 Network Architecture (Architecture A)
- **Parameters**: 84,523 float32 weights.
- **Layers**: Seven $3 \times 3$ convolutions (three with stride 2 for an $8\times$ total downsampling factor) followed by two $1 \times 1$ convolutions.
- **Receptive Field**: 64 plane px (128 sensor px) per cell. Output cell grid is $(\lfloor H/8 \rfloor, \lfloor W/8 \rfloor)$.

### 3.2 Inputs
- **Tensor Shape**: `[1, 2, H_plane, W_plane]` float32 (named `'x'`).
- **Channel 0**: RAW Bayer plane $G_1$ (DN above black level).
- **Channel 1**: RAW Bayer plane $G_2$ resampled onto $G_1$ coordinates using an 8-tap Lanczos sinc half-shift ($+0.5$ rows, $-0.5$ cols).
- **Noise Normalisation**:
  $$\text{Input channel} = \frac{P - \bar{P}_{7\times 7}}{\sqrt{\max(a \cdot \bar{P}_{7\times 7} + b, 10^{-6})}}$$
  where $(a, b)$ is the frame's measured Poisson-Gaussian noise line, and $\bar{P}_{7\times 7}$ is the local $7 \times 7$ box mean.

### 3.3 Outputs
- **Tensor Shape**: `[1, 3, \lfloor H_plane/8 \rfloor, \lfloor W_plane/8 \rfloor]` float32 (named `'y'`).
  - `y[0]`: $\mu = \log_2(D)$ (estimated blur disc diameter in sensor px).
  - `y[1]`: $s = \log(\sigma)$ (log standard deviation / uncertainty).
  - `y[2]`: $m$ (motion logit).

---

## 4. Runtime Scoring Recipe

To produce a single scalar sharpness score for a frame crop:

1. **Extract Plane Window with Margin**:
   - For a target crop of side $S$ sensor px (e.g. 480 px), decode $S + 2 \times 32$ sensor px (margin = 32 sensor px = 16 plane px).
   - Input plane size: $H_p \times W_p = (S/2 + 32) \times (S/2 + 32)$.
2. **Execute ONNX Model**:
   ```python
   ort_inputs = {'x': network_input_array}
   y = session.run(None, ort_inputs)[0][0]  # shape: [3, H_cell, W_cell]
   ```
3. **Filter Margin Cells**:
   ```python
   c0 = math.ceil(16 / 8)          # 2
   c1 = (H_plane - 16) // 8        # e.g., 31 for 271x271 plane input
   d1 = (W_plane - 16) // 8        # 31
   mu = y[0, c0:c1, c0:d1]
   s = np.clip(y[1, c0:c1, c0:d1], -4.0, 3.0)
   ```
4. **Compute Inverse-Variance Weighted Score**:
   ```python
   w = np.exp(-2.0 * s)
   blur_diameter = (mu * w).sum() / w.sum()
   sharpness_score = -blur_diameter   # Higher score = sharper frame
   ```

*Note: In within-burst ranking, frame $A$ is sharper than frame $B$ if $\text{sharpness\_score}_A > \text{sharpness\_score}_B$ (i.e. $\text{blur\_diameter}_A < \text{blur\_diameter}_B$).*

---

## 5. Benchmark Performance

Evaluated on 20 focus stack series (Canon EOS R5 Mark II, ISO 6400 to 51200):

| Scorer | All Decided Pairs (1,108 pairs) | Top-Round Pairs (159 pairs) | Notes |
|---|---|---|---|
| **NN `run_pairs` (New)** | **0.8881** | **0.9308** | Trained on human pair picks |
| Band Ladder (`bl_rel`) | **0.9240** | 0.9180 | Hand-built band energy ranker |
| NN Run 2 (Shipped) | 0.6750 | 0.8740 | Trained on physical/synthetic blur |
| Green Detail (`gd_rel`) | 0.7500 | 0.8990 | Drops in heavy noise floor |
| NN Run 1 (Killed) | 0.4000 | 0.6290 | Anti-correlated; read noise as detail |

### Per-Series Performance Breakdown
- Series 00 (ISO 12800): **0.941**
- Series 01 (ISO 25600): **0.920**
- Series 02 (ISO 51200): **0.917**
- Series 03 (ISO 6400): **0.922**
- Series 05 (ISO 25600): **0.895**
- Series 06 (ISO 51200): **0.855**
- Series 07 (ISO 6400): **0.861**
- Series 08 (ISO 12800, Val): **0.814**
- Series 09 (ISO 25600, Val): **0.827**
- Series 10 (ISO 51200, Val): **0.830**
- Series 11 (ISO 6400, Val): **0.879**
- Series 13 (ISO 25600): **0.965**
- Series 15 (ISO 6400): **0.957**
- Series 16 (ISO 12800): **0.944**
- Series 19 (ISO 6400): **0.971**

---

## 6. Integration Checklist & Guardrails

1. **Strictly CPU Runtime**: `model.onnx` requires only `onnxruntime` CPUExecutionProvider with standard opset 17. No CUDA or GPU runtime dependency.
2. **Within-Burst Use Only**: The score is scale-invariant and relative. Rank frames within a burst; do not use absolute scores to compare across different cameras or dates without normalization.
3. **Multi-AF Compatibility**: Works directly on subject/crop RAW planes, removing the dependency on single AF box coordinates that causes `mg_p` to be absent on multi-point AF shots.
4. **Regression Guard**: Validate on normal ISO human benchmark sets (Pair Rating P set and Graded 854 set G) before making `run_pairs` the sole global scorer below ISO 6400. Blending with Band Ladder / `mg_p` at lower ISOs is recommended.
