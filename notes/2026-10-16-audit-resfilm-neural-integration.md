# Architecture & Logical Workflow Validation: ResFiLM Neural Network Integration

**Date**: 2026-10-16  
**Auditor**: jay (Architecture and Coherence Validator)  
**Base Commit**: `a987ab8` (*Propagate zone AF mode through burst, viewer, and library models*)  
**Scope**: Prepare for ResFiLM-Nano neural network integration into the sharpness detection and burst ranking pipeline.

---

## 1. Executive Summary

| Subsystem | Status | Finding / Architecture Recommendation | Key Target Files |
|---|---|---|---|
| **Model Contract** | Verified | `resfilm_nano.onnx` (1.16 MB FP32, 288K params) verified on ONNX Runtime CPU. Takes `x (B, 4, 240, 240)`, `z_noise (B, 4)`, `bl_rel (B, 1)`; outputs `scores (B,)`. | `resfilm/inference.py`, `magpie/models/resfilm_nano.onnx` |
| **RAW Window Slicing** | Verified | Zero extra RAW decoding required. Decoded Bayer window `sub` in `field/regdetail.py` is $544\times 544$ sensor px ($272\times 272$ plane px). Central $270\times 270$ plane px for G1 and G2 are sliced directly with 1 plane px border. | `magpie/field/regdetail.py:112-126`, `magpie/field/bandladder.py:135-148` |
| **Control Chain** | Architectural Spec | Encapsulate inference engine in `magpie/field/resfilm.py` with lazy singleton `ResFiLMRanker`. Invoke at burst level during Pass 2 (`run_pass`) in `regdetail.py`. | `magpie/field/resfilm.py` (new), `magpie/field/regdetail.py:502-573` |
| **Gating Chain** | Architectural Spec | Dual-gate: High-ISO ($ISO \ge 6400$) and noise level $Ln = \log_2(\text{rb\_sn} / s_0)$ ramp ($GATE\_LN0 = 0.60, GATE\_LNW = 0.25$). Clean frames have weight $0.0$, preserving bitwise baseline. | `magpie/field/resfilm.py`, `magpie/field/bandladder.py:43-44,185-192` |
| **Algorithm & Blending** | Architectural Spec | ResFiLM outputs residual refinement: $\text{scores} = \text{bl\_rel} + \text{gate} \cdot \Delta s$. Residual delta $\Delta_{\text{rf}} = \text{scores} - \text{bl\_rel}$ blends into burst logit shift: $\text{shift} = W_{\text{GD}} x_{\text{rel}} + w_{\text{bl}} \cdot \text{bl\_term} + w_{\text{rf}} \cdot \text{rf\_term}$. Top burst frame assigned by $rf\_rank$. | `magpie/field/regdetail.py:709-728`, `magpie/field/librows.py:482-516,601-605` |
| **API & UI Chain** | Architectural Spec | Expose `resfilm` in `GET /api/libview/rows` (with exact term contribution satisfying `sum_check`) and `GET /api/libview/heat` (outline of $240\times 240$ evaluation window). Render ranking badge (`#1 Pick`) in burst bar. | `magpie/field/librows.py`, `magpie/field/libheat.py`, `magpie/viewer/index.html` |
| **Versions & Rules** | Architectural Spec | Bump `RGD_V = 'rgd3'` $\to$ `'rgd4'`. Add `RF_V = 'rf1'`. Keep `CACHE_V` unchanged (`af_field.py` unaffected). Zero imports from `core/` or `tools/`; passes `tools/check_imports.py`. | `magpie/field/regdetail.py:76`, `magpie/tools/check_imports.py` |

---

## 2. ResFiLM Model Analysis & Tensor Contracts

### 2.1 ONNX Model Interface Verification

The production ONNX model [`magpie/models/resfilm_nano.onnx`](file:///home/yaro/personal-repos/r52-viewer/magpie/models/resfilm_nano.onnx) was directly inspected and benchmarked using ONNX Runtime with `CPUExecutionProvider`:

| Input Name | Shape | Dtype | Contract & Physical Source |
|---|---|---|---|
| `x` | `['batch', 4, 240, 240]` | float32 | 4-channel physically stabilized RAW tensor cropped from $270\times 270$ G1/G2 crops. |
| `z_noise` | `['batch', 4]` | float32 | 4D log physical noise conditioning vector ($z_0$: ISO, $z_1$: $a$ photon slope, $z_2$: $b$ read noise variance, $z_3$: SNR). |
| `bl_rel` | `['batch', 1]` | float32 | Within-burst $z$-scored Band Ladder heuristic anchor: $(bl\_scores - \mu) / \max(\sigma, 10^{-6})$. |
| **Output Name** | **Shape** | **Dtype** | **Description** |
| `scores` | `['batch']` | float32 | Final refined sharpness score: $\text{scores} = \text{bl\_rel} + \text{gate} \cdot \Delta s$. |

### 2.2 Physical 4-Channel Spatial Representation (`x`)

From [`resfilm/inference.py:44-67`](file:///home/yaro/personal-repos/r52-viewer/resfilm/inference.py#L44-L67):
1. **Fractional Sinc Alignment**: Green2 plane is shifted by $(-0.5, -0.5)$ plane pixels via 4-tap Kaiser-windowed sinc interpolation (`HALF_TAPS = 4`), placing $G_2$ samples onto the $G_1$ sampling grid.
2. **Noise Model Normalization**: Local mean $m = \frac{1}{2}(\mu_1 + \mu_2)$ and noise standard deviation $\sigma = \sqrt{\max(a \cdot m + b, 10^{-3})}$.
3. **Planes**:
   - $c_0 = (G_1 - \mu_1) / \sigma$ (Bayer residual of Green1)
   - $c_1 = (G_{2s} - \mu_2) / \sigma$ (Bayer residual of shifted Green2)
   - $c_2 = ((\Delta_q)^2 - 1.25 \cdot \text{var}) / \text{var}$ (Unbiased Quincunx Laplacian Energy, $\Delta_q = G_2 - \text{mean}_4(G_1)$)
   - $c_3 = \ln(1 + m / \sigma)$ (Weber-Anscombe log-SNR luminance)
4. **Boundary Margin**: Central slice `[15:255, 15:255]` yields exactly $240\times 240$ plane pixels, cleanly discarding sinc tap and box-filter boundary artifacts ($15 + 240 + 15 = 270$).

### 2.3 Direct Bayer Slicing from `regdetail.py` (Zero Extra RAW Decoding)

In [`magpie/field/regdetail.py:112-113`](file:///home/yaro/personal-repos/r52-viewer/magpie/field/regdetail.py#L112-L113), the decoding window for Registered Green Detail is:
- `CROP = 480` sensor px.
- `MARGIN = 32` sensor px on all sides.
- Window size $n = \text{CROP} + 2 \cdot \text{MARGIN} = 480 + 64 = 544$ sensor px.
- Decoded Bayer array `sub = win[ky : ky + n, kx : kx + n]` has shape $(544, 544)$ sensor px.

In plane pixels ($1\text{ plane px} = 2\text{ sensor px}$):
$$\frac{544}{2} = 272\text{ plane px}$$

Given the sensor mosaic phase `inf['ph']` and window sensor origin `org`, plane offsets are returned by `offs = rawfeat_cpp.plane_offsets(inf['ph'], org)`:
- `(r1, c1) = offs[1]` (G1 offset in sensor pixels: 0 or 1).
- `(r2, c2) = offs[2]` (G2 offset in sensor pixels: 0 or 1).

In [`magpie/field/bandladder.py:143-144`](file:///home/yaro/personal-repos/r52-viewer/magpie/field/bandladder.py#L143-L144), full $272\times 272$ plane arrays are cut via:
```python
g1 = sub[r1 : r1 + 544 : 2, c1 : c1 + 544 : 2].astype(np.float64) - float(black[1])
g2 = sub[r2 : r2 + 544 : 2, c2 : c2 + 544 : 2].astype(np.float64) - float(black[2])
```

To extract the exact $270\times 270$ plane pixel crops required by ResFiLM:
- Margin is $(272 - 270) / 2 = 1\text{ plane px} = 2\text{ sensor px}$.
- Direct crop slicing:
```python
# Direct 270x270 slice from sub (float32, black-subtracted)
g1_270 = sub[r1 + 2 : r1 + 2 + 540 : 2, c1 + 2 : c1 + 2 + 540 : 2].astype(np.float32) - float(inf['black'][1])
g2_270 = sub[r2 + 2 : r2 + 2 + 540 : 2, c2 + 2 : c2 + 2 + 540 : 2].astype(np.float32) - float(inf['black'][2])
```
Shape of `g1_270` and `g2_270` is identically $(270, 270)$.
**Verification**: Zero additional RAW decoding calls or disk I/O are performed. The required Bayer pixels are already decoded and residing in worker memory during the registration pass.

---

## 3. Hardware Benchmark & Performance Profile

Benchmarked on the target deployment workstation (AMD Ryzen AI 7 PRO 350, 16 logical threads, 8 Zen 5 physical cores):

| Component / Stage | Batch Size ($B$) | Threads | Latency | Throughput |
|---|---|---|---|---|
| `compute_physical_raw_input` (NumPy) | 1 crop ($270\times 270 \to 240\times 240$) | 1 | 4.53 ms | 221 crops/sec |
| ONNX Runtime CPU Inference | 1 crop ($B=1$) | 4 | 5.31 ms | 188 crops/sec |
| ONNX Runtime CPU Inference | Full burst ($B=18$) | 4 | 151.21 ms | 119 crops/sec |
| ONNX Runtime CPU Inference | Full burst ($B=18$) | 8 | 113.85 ms | 158 crops/sec |
| End-to-End `rank_burst` | Full burst ($B=18$) | 8 | 195.40 ms | 92 crops/sec |

### Resource Footprint
- **ONNX Session Memory**: 32.4 MB RSS.
- **Peak Burst Tensor Memory ($B=18$)**: $18 \times 4 \times 240 \times 240 \times 4\text{ bytes} \approx 16.6\text{ MB}$.
- **CPU Scheduling**: Sequential intra-op thread pool (4 threads recommended in background worker, up to 8 threads on bursts $>12$ frames).

---

## 4. End-to-End System Architecture

```mermaid
flowchart TD
    subgraph Pass2["Pass 2: Burst Registration (regdetail.py)"]
        RawWin["Decoded 544x544 Bayer Window (sub)"] --> S1["Green Detail (480px sensor crop)"]
        RawWin --> S2["Band Ladder (288px sensor zone)"]
        RawWin --> S3["ResFiLM G1/G2 Slice (270x270 plane px)"]
        
        S1 --> GD_Calc["rgdlib.green_detail -> gd_z"]
        S2 --> BL_Calc["rgdlib.band_ladder -> E0..E4, mloc, m"]
        S3 --> CropBuf["Buffer in Frame Task (High Noise only)"]
    end

    subgraph BurstCompletion["Burst Job Completion (finish_job / run_pass)"]
        BL_Calc --> PoolBL["Pool Noise (a, b) -> bl_scores (bx, br)"]
        PoolBL --> GateCheck{"Gate Check: ISO >= 6400 or Ln >= 0.60?"}
        
        GateCheck -- No --> PureBL["Skip ResFiLM: rf_score = None"]
        GateCheck -- Yes --> RF_Ranker["ResFiLMRanker.rank_burst(G1, G2, ab, iso, bl_scores)"]
        CropBuf --> RF_Ranker
        
        RF_Ranker --> Scores["ResFiLM Outputs: rf_score, rf_delta, rf_rank"]
        PureBL --> CacheWrite["Cache.put -> regdetail.json"]
        Scores --> CacheWrite
    end

    subgraph Scoring["Table Scoring (regdetail.apply)"]
        CacheWrite --> ReadCache["Load Cache Registrations"]
        ReadCache --> ApplyTerms["Calculate Shifts:\nshift = W_GD * gd_rel + bl_w * bl_term + rf_w * rf_term"]
        ApplyTerms --> UpdateP["Apply to mg_p, mg_rank, and classify levels"]
    end

    subgraph API_UI["API & Frontend (librows.py, libheat.py, index.html)"]
        UpdateP --> APIRows["GET /api/libview/rows -> ResFiLM term row"]
        UpdateP --> APIHeat["GET /api/libview/heat -> 240x240 eval outline"]
        UpdateP --> ViewUI["Viewer UI: Burst Tooltips, #1 Pick Badges, Inspector"]
    end
```

---

## 5. Control Chain & Module Architecture

### 5.1 New Module: `magpie/field/resfilm.py`

Create `magpie/field/resfilm.py` as an isolated pure-Python inference wrapper.

```python
# magpie/field/resfilm.py
"""ResFiLM: Deep Neural Sharpness Ranker for Canon EOS R5 Mark II RAW Bursts.
Production ONNX Runtime CPU inference wrapper with heteroscedastic noise gating.
"""

import math
import os
import threading
import numpy as np

RF_V = 'rf1'               # Version of ResFiLM architecture and weights
MODEL_NAME = 'resfilm_nano.onnx'
NUM_THREADS = 4

# Gating matching Band Ladder regime
GATE_LN0 = 0.60            # Ln at which neural refinement starts
GATE_LNW = 0.25            # Ln ramp width (full weight at Ln >= 0.85)
W_TERM = 2.00              # Logit shift scaling factor at full gate
TERM_SCALE = 0.25          # Normalizing scale for neural delta
TERM_MIN, TERM_MAX = -0.5, 0.5

_ranker = None
_lock = threading.Lock()

def available():
    """Returns (True, '') if onnxruntime is installed and model file exists."""
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return False, 'onnxruntime not installed'
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'models', MODEL_NAME)
    if not os.path.isfile(path):
        return False, f'model file {MODEL_NAME} missing'
    return True, ''

def enabled():
    """True unless MAGPIE_RESFILM is 0 or environment lacks onnxruntime."""
    return os.environ.get('MAGPIE_RESFILM', '1') != '0' and available()[0]

def why_off():
    if os.environ.get('MAGPIE_RESFILM', '1') == '0':
        return 'MAGPIE_RESFILM=0'
    return available()[1]

def get_ranker():
    global _ranker
    if _ranker is None:
        with _lock:
            if _ranker is None:
                from resfilm.inference import ResFiLMRanker
                model_path = os.path.join(
                    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'models', MODEL_NAME
                )
                _ranker = ResFiLMRanker(model_path=model_path, num_threads=NUM_THREADS)
    return _ranker

def weight_at(ln):
    """ResFiLM weight ramp matching Band Ladder: 0 below GATE_LN0, W_TERM at GATE_LN0 + GATE_LNW."""
    ln = np.asarray(ln, float)
    w = W_TERM * np.clip((np.where(np.isfinite(ln), ln, -np.inf) - GATE_LN0) / GATE_LNW, 0.0, 1.0)
    return float(w) if w.ndim == 0 else w

def burst_term(rf_delta):
    """Normalizes neural delta into bounded logit shift term."""
    r = np.asarray(rf_delta, float) / TERM_SCALE
    return np.where(np.isfinite(r), np.clip(r, TERM_MIN, TERM_MAX), 0.0)
```

### 5.2 Invocation Strategy in `magpie/field/regdetail.py`

#### A. Slicing in `frame_task`:
Inside [`magpie/field/regdetail.py:106-126`](file:///home/yaro/personal-repos/r52-viewer/magpie/field/regdetail.py#L106-L126) (`read_gd`):
When the burst is in the high-noise candidate set (or `side == CROP and resfilm.enabled()`):
1. Slice `g1_270` and `g2_270` from `sub` directly.
2. Return crops in `res['rf_crops'] = (g1_270, g2_270)` during `frame_task`.

#### B. Burst Evaluation in `finish_job` / `run_pass`:
In [`magpie/field/regdetail.py:502-520`](file:///home/yaro/personal-repos/r52-viewer/magpie/field/regdetail.py#L502-L520) (`finish_job`):
When all frames of a burst have completed registration:
1. Check if the burst satisfies the noise gate:
   $$\text{Burst ISO} \ge 6400 \quad \text{or} \quad \max(Ln) \ge \text{GATE\_LN0}$$
2. If satisfied and `resfilm.enabled()`:
   - Extract `g1_crops`, `g2_crops`, `noise_params`, and `bl_scores`.
   - Execute:
     ```python
     ranker = resfilm.get_ranker()
     scores, ranks = ranker.rank_burst(g1_crops, g2_crops, noise_params, iso, bl_scores)
     ```
   - Calculate residual deltas:
     ```python
     bl_arr = np.array(bl_scores, dtype=np.float32)
     mu, sig = float(np.mean(bl_arr)), float(np.std(bl_arr))
     bl_norm = (bl_arr - mu) / max(sig, 1e-6)
     delta_rf = scores - bl_norm
     ```
   - Populate `rf_score`, `rf_delta`, `rf_rank` in the cache entry of each frame.
   - Delete raw crop arrays immediately to ensure minimal RAM footprint.
3. If not satisfied, record `rf_score = None`, `rf_delta = None`, `rf_rank = None`.

---

## 6. Gating Chain & Blending Formulation

### 6.1 Gating Specification

ResFiLM is explicitly engineered for high-noise RAW data where photon shot noise and sensor read noise submerge fine spatial edges.
- Noise Metric: $Ln = \log_2(\text{rb\_sn} / s_0)$ (normalized log-RAW noise sigma from `merged.py`).
- Gate Start: $\text{GATE\_LN0} = 0.60$ (corresponding to $ISO \approx 6400$ on Canon EOS R5 Mark II).
- Gate Saturation: $\text{GATE\_LN0} + \text{GATE\_LNW} = 0.85$ (full neural authority at $ISO \ge 12800$).
- When $Ln < 0.60$: $w_{\text{rf}} = 0.00$, $w_{\text{bl}} = 0.00$. All scores bitwise identical to clean-image baseline.

### 6.2 Blending Formulas

#### 1. Internal Neural Refinement:
The ONNX model internal equation is:
$$\text{scores}_i = \text{bl\_norm}_i + \text{gate}_i \cdot \Delta s_i$$
Where $\text{gate}_i \in [0.02, 0.27]$ is dynamically modulated by the FiLM noise context.

#### 2. Burst Residual Term ($\text{rf\_term}$):
$$\Delta_{\text{rf}, i} = \text{scores}_i - \text{bl\_norm}_i$$
$$\text{rf\_term}_i = \text{clip}\left(\frac{\Delta_{\text{rf}, i}}{\text{TERM\_SCALE}}, -0.5, +0.5\right)$$
With $\text{TERM\_SCALE} = 0.25$.

#### 3. Total Logit Shift in `regdetail.apply`:
In [`magpie/field/regdetail.py:715-719`](file:///home/yaro/personal-repos/r52-viewer/magpie/field/regdetail.py#L715-L719):
$$\text{shift}_i = W_{\text{GD}} \cdot x_{\text{rel}, i} + w_{\text{bl}, i} \cdot \text{bl\_term}_i + w_{\text{rf}, i} \cdot \text{rf\_term}_i$$
Where:
- $W_{\text{GD}} = 2.19$ (Green Detail weight).
- $w_{\text{bl}, i} = \text{bandladder.weight\_at}(Ln_i)$ (max 5.27).
- $w_{\text{rf}, i} = \text{resfilm.weight\_at}(Ln_i)$ (max 2.00).

$$\text{logit}(p) = \text{logit}(p_{\text{base}}) + \text{shift}$$
$$p = \frac{1}{1 + e^{-\text{logit}(p)}}$$
$$\text{logit}(\text{rank}) = \text{logit}(\text{rank}_{\text{base}}) + \text{shift}$$

#### 4. DataFrame Columns
The scored table `fr` receives the following columns:
- `rf_score`: Float, raw model score $\text{scores}_i$.
- `rf_delta`: Float, residual improvement $\Delta_{\text{rf}, i}$.
- `rf_term`: Float, bounded term in $[-0.5, 0.5]$.
- `rf_w`: Float, active weight $w_{\text{rf}, i}$.
- `rf_shift`: Float, logit shift $w_{\text{rf}, i} \cdot \text{rf\_term}_i$.
- `rf_rank`: Int, within-burst ordinal rank ($0 = \text{\#1 Top Pick}$).

---

## 7. API & UI Chain Integration

### 7.1 Algorithm Rows (`GET /api/libview/rows`)

In [`magpie/field/librows.py:482-516`](file:///home/yaro/personal-repos/r52-viewer/magpie/field/librows.py#L482-L516):
Add the `resfilm` row to the `term` group:
```python
rf = dict(
    id='resfilm',
    name='ResFiLM Neural',
    group='term',
    area=rfa,  # 240x240 sensor crop converted to image pixels
    layer=None,
    weight=g['rf_w'],
    weight_why=f"{g['rf_w']:.2f} at Ln {g['bl_ln']:+.2f} (residual refinement over Band Ladder)",
    contrib=g['rf_shift'] + 0.0,
    value=g['rf_delta'],
    value_txt=f"delta {g['rf_delta']:+.3f} · rank #{g['rf_rank'] + 1} of {burst_len}",
    z=None,
    state='ok' if g['rf_w'] > 0 else 'off',
    why='' if g['rf_w'] > 0 else 'below noise gate (Ln < 0.60) or not high-ISO',
)
rows.append(rf)
```

In [`magpie/field/librows.py:601-605`](file:///home/yaro/personal-repos/r52-viewer/magpie/field/librows.py#L601-L605):
Update the logit summation check:
```python
sh = sum(
    r['contrib']
    for r in rows
    if r['group'] == 'term' and r['id'] in ('greendetail', 'bandladder', 'resfilm') and r['contrib'] is not None
)
```
**Coherence Contract**: `sum_check(out)` strictly holds:
$$\sum r[\text{'contrib'}] + \text{bias} = \text{logit}$$

### 7.2 Library Heat / Map View (`GET /api/libview/heat`)

In [`magpie/field/libheat.py:29`](file:///home/yaro/personal-repos/r52-viewer/magpie/field/libheat.py#L29):
Add `'resfilm'` to `ROWS`:
```python
ROWS = ('afbox', 'rawdetail', 'edgewidth', 'rawnoise', 'greendetail', 'bandladder', 'resfilm')
```
In `build`:
```python
elif rid == 'resfilm':
    inf = 'outline only, no heat'
    if reg and reg.get('rf_score') is not None:
        inf = f"ResFiLM-Nano: score {reg['rf_score']:.3f} · delta {reg['rf_delta']:+.3f} · rank #{reg['rf_rank'] + 1}"
    out = dict(kind='outline', info=inf, ms=0.0)
```

### 7.3 Frontend UI Integration (`viewer/index.html`)

1. **Algorithm Documentation Brief**:
   In `LR_BRIEF`:
   ```javascript
   resfilm: 'A deep neural sharpness ranker (ResFiLM-Nano, ~0.29M params) for extreme high-ISO bursts (ISO 6400 to 51200). Operating directly on black-subtracted Bayer Green1 and Green2 crops, it conditions on sensor noise parameters (a, b) via FiLM layers and pools spatial features via heteroscedastic precision pooling (InvVarPool2d). It predicts a residual refinement over Band Ladder, decisively ranking the sharpest frame under heavy photon and read noise.'
   ```
2. **Layer Mapping**:
   In `LH_ROWS`:
   `const LH_ROWS = { ..., resfilm: 'outline' };`
3. **Canvas Drawing (`lhDraw`)**:
   When `hr && hr.id === 'resfilm'`:
   Draw cyan outline (`#00e5ff`, $2\text{ px}$) representing the $240\times 240$ evaluated neural window, alongside the $480\text{ px}$ registration context crop.
4. **Burst Inspector Tooltip (`rgTip`)**:
   Add neural rank badge:
   ```javascript
   if (f.rf_rank != null) {
       tip += `\nResFiLM Neural: #${f.rf_rank + 1} (${f.rf_rank === 0 ? '★ TOP PICK' : 'score ' + n(f.rf_score, 2)}) · delta ${n(f.rf_delta, 2)}`;
   }
   ```

---

## 8. Versioning & Cache Invalidation

1. **`magpie/field/resfilm.py`**:
   `RF_V = 'rf1'`: Bumps on any network weight update or architectural parameter change.
2. **`magpie/field/regdetail.py`**:
   `RGD_V = 'rgd3'` $\to$ **`'rgd4'`**:
   Bumping `RGD_V` to `'rgd4'` ensures that `regdetail-<hash>.json` burst cache entries are cleanly refreshed to incorporate the new `rf_score`, `rf_delta`, and `rf_rank` attributes without contaminating legacy cache entries.
3. **`magpie/af_field.py` (`CACHE_V`)**:
   `CACHE_V = 'c13'` remains **unchanged**. The analysis pass does not run ResFiLM; ResFiLM resides entirely in Pass 2 (Burst Registration).
4. **`magpie/field/merged.py` (`MODEL_V`)**:
   `MODEL_V = 'merged11t'` remains **unchanged**. The frame-level logistic model features and intercept are untouched; ResFiLM applies purely as a burst-relative logit adjustment.

---

## 9. Dependency & Architecture Validation Rules

1. **Static and Dynamic Import Check**:
   Running `magpie-data/_venv_viewer/bin/python tools/check_imports.py` verified that `af_viewer.py` and `af_field.py` do not load modules from `core/`, `analysis-scripts/`, `parked/`, or `tools/`.
   `field/resfilm.py` must import only `numpy`, `os`, `math`, `threading`, and optionally `onnxruntime`. Zero references to PyTorch or external training harnesses.
2. **Graceful Fallback**:
   If `onnxruntime` is missing, `available()` returns `(False, 'onnxruntime not installed')`, `enabled()` evaluates to `False`, and the entire pipeline seamlessly operates in Band Ladder fallback mode.
3. **Zero Absolute Local Paths**:
   Model path is resolved dynamically via:
   `os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'models', 'resfilm_nano.onnx')`.

---

## 10. Step-by-Step Implementation Instructions for Sparrow

1. **Create `magpie/field/resfilm.py`**:
   - Implement `available()`, `enabled()`, `why_off()`, `get_ranker()`, `weight_at()`, `burst_term()`.
   - Copy or import clean preprocessing functions from `resfilm/inference.py` (`compute_physical_raw_input`, `compute_z_noise`).
2. **Update `magpie/field/regdetail.py`**:
   - Bump `RGD_V = 'rgd4'`.
   - In `read_gd`: slice $270\times 270$ G1/G2 crops from `sub` and attach to result if `resfilm.enabled()`.
   - In `finish_job` / `run_pass`: execute `ranker.rank_burst(...)` on bursts meeting noise gate criteria. Record `rf_score`, `rf_delta`, `rf_rank` in frame cache entry.
   - In `Cache.registrations`: forward `rf_score`, `rf_delta`, `rf_rank`.
   - In `apply`: calculate `rf_shift = rf_w * rf_term`, add to `shift`, and set dataframe columns.
   - In `describe`: populate `rf_score`, `rf_delta`, `rf_term`, `rf_w`, `rf_shift`, `rf_rank`.
3. **Update `magpie/field/librows.py`**:
   - Append `resfilm` algorithm term row with `weight`, `contrib`, `value_txt`, and evaluation window area.
   - Include `'resfilm'` in the logit term sum verification.
4. **Update `magpie/field/libheat.py`**:
   - Add `'resfilm'` to `ROWS`.
   - Implement `outline` heat handler displaying score and rank info.
5. **Update `magpie/viewer/index.html`**:
   - Add `resfilm` to `LR_BRIEF` and `LH_ROWS`.
   - Implement cyan rectangle outline in `lhDraw`.
   - Add ResFiLM ranking badge to burst inspector tooltips.
6. **Verify with Woodpecker**:
   - Verify `tools/check_imports.py` exits 0.
   - Run live burst tests on high-ISO CR3 files ($\ge 6400$) to verify neural ranking, logit shifts, and UI responsiveness.
