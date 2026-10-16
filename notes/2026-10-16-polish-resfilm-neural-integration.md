# Architecture Polish & Sign-Off Report: ResFiLM Neural Network Integration

**Date:** 2026-10-16  
**Validator:** jay (Architecture & Coherence Validator)  
**Principal:** magpie  
**Branch:** `feature/resfilm-nn`  
**Worktree:** `/home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn`  
**Base Commit on main:** `4cc5360` (*Fetch diagnostic heat maps and display legend for off algorithm rows*)  
**Commits Under Review:**  
- `0dfda94`: field: integrate ResFiLM neural ranker for high-noise burst detail  
- `5134ae7`: af_viewer: include resfilm in libview heat registration lookup  
**Independent QA Verification:** `woodpecker-scratch/qa_resfilm_report.json` (PASS across all 4 execution phases: unit, cache, API/heat, headless Chrome CDP).  
**Static Import Isolation Check:** `python3 tools/check_imports.py` PASS (67 static modules, 64 dynamic modules; zero imports from `core/`, `analysis-scripts/`, `parked/`, `tools/`).  

---

## 1. Executive Summary & Verdict

### Final Merge Verdict: **PASS / SIGN-OFF FOR MERGE**

Following the architectural brief documented in `notes/2026-10-16-audit-resfilm-neural-integration.md`, the integration of the deep neural sharpness ranker (ResFiLM-Nano, ~0.29M parameters) for extreme high-ISO bursts ($ISO \ge 6400$ to $51200$) was reviewed against commit `5134ae7`.

A thorough re-evaluation across all logic chains confirms that:
1. **Control Chain is complete and robust**:
   - Double-checked thread-safe lazy initialization of the `ResFiLMRanker` singleton executes purely on ONNX Runtime CPU (`CPUExecutionProvider`, 4 threads).
   - Zero extra RAW decoding or disk I/O: central $270\times 270$ float32 Bayer G1 and G2 plane crops are sliced directly from the already-decoded $544\times 544$ sensor px window in `field/regdetail.py:128-135`.
   - Raw crop arrays (`rf_crops`) are immediately purged from all frames and plan dictionaries upon burst completion in `field/regdetail.py:597-604`, guaranteeing minimal RAM footprint.
   - Endpoint `/api/libview/rows` serializes `resfilm` with its noise-ramped weight, bounded delta, and logit contribution.
   - Commit `5134ae7` resolved the heat map registration lookup in `af_viewer.py:6388`. Endpoint `/api/libview/heat` delivers complete outline metadata (`score`, `delta`, 1-indexed `rank #K`), verified by Woodpecker QA.
   - UI renders cyan (`#00e5ff`) 480 px registered crop outlines on selection, distinct from Band Ladder gold (`#ffd54a`). Tooltips in the burst keeper strip show rank, score, and delta (e.g. `ResFiLM Neural: #1 (★ TOP PICK) · delta -0.06`).
2. **Gating Chain guarantees bitwise baseline invariance**:
   - Dual burst gate ($ISO \ge 6400$ or burst $\max(L_n) \ge 0.60$) activates inference only when photon and read noise dominate.
   - For all frames below the noise gate ($L_n < 0.60$), `resfilm.weight_at(ln)` evaluates to strictly `0.0`. Logit contribution `rf_shift` is identically `0.0`, ensuring bitwise invariance of Fusion Score probabilities `mg_p` and ranks `mg_rank`.
   - Complete runtime bypass via `MAGPIE_RESFILM=0` cleanly drops neural ranking to baseline Band Ladder.
3. **Algorithm Chain is mathematically coherent**:
   - Residual delta formulation $\Delta_{\text{rf}} = \text{scores} - \text{bl\_norm}$ refines the heuristic Band Ladder baseline.
   - Logit shift is bounded by `TERM_SCALE = 0.25` and clipping to $[-0.5, 0.5]$, preventing neural runaway while providing decisive ranking margin.
   - Exact sum check in `field/librows.py:639-649` reconstructs the final logit and probability: `sum_check_diff` is `0.0` across all test frames.
4. **Value & Version Chain**:
   - `RF_V = 'rf1'` and `RGD_V = 'rgd4'`. Cache entries cleanly invalidate without manual user intervention.
5. **Hard Rules & Safety**:
   - `tools/check_imports.py` passes with zero violations.
   - Pure NumPy and ONNX Runtime CPU execution. No GPU/CUDA dependencies. No hardcoded absolute local paths in tracked code.

Zero breaks or regressions were found. One documentation diagram mismatch and two minor code style debts are noted below for post-merge cleanup. The branch is coherent, high quality, and approved for immediate merge into `main`.

---

## 2. Findings Summary by Severity

| Severity | Count | Summary |
| :--- | :---: | :--- |
| **break** | **0** | No functional breaks; all logic chains execute and verify cleanly. |
| **mismatch** | **1** | Flowchart in `docs/viewer/ALGORITHMS.md:178` omits `RF` node while glossary and switches tables include it. |
| **drift** | **0** | Implementation adheres strictly to approved architecture brief. |
| **debt** | **2** | Docstring line length in `field/resfilm.py:3-4` exceeds 120 chars; unused unpacked variable `br` in `field/regdetail.py:565`. |

---

## 3. Systematic Logic Chain Evaluation

### 3.1 Control Chain
- **ResFiLM Singleton & Session Config** ([field/resfilm.py:27-77](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/field/resfilm.py#L27-L77)):
  - Lazy double-checked singleton `get_ranker()` instantiated under `threading.Lock()`.
  - ONNX Runtime session configured with:
    - `intra_op_num_threads = 4`
    - `inter_op_num_threads = 1`
    - `execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL`
    - `graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL`
    - `providers = ['CPUExecutionProvider']` (strictly CPU).
  - Model path resolution checks `paths.models() / 'resfilm_nano.onnx'` before falling back to repository `models/`.
- **RAW Bayer Slicing** ([field/regdetail.py:128-135](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/field/regdetail.py#L128-L135)):
  - In `read_gd()`, when `side == CROP` (480 sensor px) and `resfilm.enabled()`:
    - Extracts `g1_270` and `g2_270` from decoded 544x544 Bayer mosaic `sub` using plane offsets `(r1, c1)` and `(r2, c2)`.
    - Black level subtracted directly from sensor Dark Strip tags: `inf['black'][1]` and `inf['black'][2]`.
    - Zero additional disk reads or decoding overhead.
- **Burst Job Aggregation & Execution** ([field/regdetail.py:476-494, 534-604](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/field/regdetail.py#L476-L494)):
  - `pass_jobs()` calculates `iso_burst = int(np.nanmedian(iso_arr[idx]))` and `max_ln = max([l for l in lns if math.isfinite(l)])`.
  - In `finish_job()`, `_eval_resfilm(job, burst_entry)` evaluates candidate frames where `frames_dict[s].get('ok')` and `rf_crops` are present.
  - If gate passes and $\ge 2$ registered frames:
    - Extracts `g1_crops`, `g2_crops`, `noise_params = [(a, b)]`.
    - Pools noise across burst to compute heuristic Band Ladder anchor scores `bl_scores`.
    - Invokes `ranker.rank_burst(g1_crops, g2_crops, noise_params, iso, bl_scores)`.
    - Calculates `bl_norm = (bl_arr - mu) / max(sig, 1e-6)` and `delta_rf = scores - bl_norm`.
    - Stores `rf_score`, `rf_delta`, `rf_rank` in frame cache dictionary.
  - If gate fails or inference throws:
    - Gracefully sets `rf_score = None`, `rf_delta = None`, `rf_rank = None`.
  - **Memory Safeguard**: Pop operations (`e.pop('rf_crops', None)`) unconditionally release large Bayer arrays across `frames_dict`, `job['done']`, and `plan['entry']`.
- **Table Application & Descriptions** ([field/regdetail.py:818-843, 887-940](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/field/regdetail.py#L818-L843)):
  - `apply()` populates dataframe columns: `rf_score`, `rf_delta`, `rf_term`, `rf_w`, `rf_shift`, `rf_rank`.
  - `describe(f)` populates metadata dictionary for Library View, ensuring 0-indexed integer `rf_rank` and valid `rfw = resfilm.weight_at(ln)`.
- **API Row & Heat Delivery** ([af_viewer.py:5176-5183, 6388](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/af_viewer.py#L5176-L5183), [field/libheat.py:328-333](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/field/libheat.py#L328-L333)):
  - `/api/libview/rows` delivers `resfilm` row metadata.
  - Commit `5134ae7` fixed `get_libview_heat()` to include `'resfilm'` in registration cache retrieval (`STORE.rgd`).
  - `libheat.build()` returns `kind='outline'` and formats `info`: `"ResFiLM-Nano: score {rf_score:.3f} · delta {rf_delta:+.3f} · rank #{rf_rank + 1}"`.
- **UI Presentation** ([viewer/index.html:9291, 11259-11270, 11524, 11538, 11636](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/viewer/index.html#L9291)):
  - Registered crop outline renders in distinct cyan (`#00e5ff`, linewidth 2 px) on selection.
  - Burst keeper tooltip shows `ResFiLM Neural: #1 (★ TOP PICK) · delta ...` for rank 0, and `#K (score ...) · delta ...` for others.

### 3.2 Gating Chain
- **Gating Parameters**:
  - `GATE_LN0 = 0.60` (Ln threshold where weight ramp begins, RAW noise sigma $\approx 3.2$).
  - `GATE_LNW = 0.25` (Ln ramp width; full weight $W_{\text{term}} = 2.00$ at $L_n \ge 0.85$, RAW noise sigma $\approx 3.8$).
  - Burst gate: $ISO \ge 6400$ or burst $\max(L_n) \ge 0.60$.
- **Bitwise Baseline Invariance Below Gate**:
  - For clean or moderate-noise bursts ($L_n < 0.60$ and $ISO < 6400$):
    - `_eval_resfilm` skips inference and writes `rf_score = None`, `rf_delta = None`, `rf_rank = None`.
    - In `apply()`, `delta_rf` is `NaN`, so `resfilm.burst_term(delta_rf)` yields `0.0`.
    - Furthermore, `resfilm.weight_at(ln)` evaluates to `0.0`.
    - Therefore `rf_shift = rfw * rft == 0.0`.
    - Total logit shift `shift = W_TERM * rel + blw * blt + 0.0` is bitwise identical to pre-branch output.
    - Probabilities `p` and ranks `r` are bitwise invariant.
- **Environment Gating Switch**:
  - `MAGPIE_RESFILM=0` causes `resfilm.enabled()` to return `False`.
  - `apply()` sets `rfw = 0.0` and `rft = 0.0`, ensuring immediate fallback to heuristic Band Ladder.

### 3.3 Algorithm Chain
- **Tensor Preprocessing** ([field/resfilm.py:93-155](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/field/resfilm.py#L93-L155)):
  - Sinc sub-pixel alignment of Green2 onto Green1 using 4-tap Kaiser-windowed sinc interpolation (`HALF_TAPS = 4`).
  - 4-channel physical normalization:
    - $c_0, c_1$: Green1 and Green2 Bayer residuals standardized by local noise standard deviation $\sigma = \sqrt{\max(a \cdot m + b, 10^{-3})}$.
    - $c_2$: Unbiased Quincunx Laplacian Energy $((\Delta_q)^2 - 1.25 \cdot \text{var}) / \text{var}$.
    - $c_3$: Weber-Anscombe log-SNR plane $\ln(1 + m / \sigma)$.
  - Cropped to central $240\times 240$ plane px (`[15:255, 15:255]`), eliminating boundary artifacts.
  - 4D noise vector $z_{\text{noise}}$ conditions on ISO, $a$, $b$, and signal-to-noise ratio.
- **Residual Delta & Bounded Term** ([field/resfilm.py:87-91](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/field/resfilm.py#L87-L91)):
  - Heuristic Band Ladder normalized: $\text{bl\_norm} = (\text{bl\_arr} - \mu) / \max(\sigma, 10^{-6})$.
  - Residual prediction: $\Delta_{\text{rf}} = \text{scores} - \text{bl\_norm}$.
  - Normalization and bounding:
    $$\text{rf\_term} = \text{clip}\left(\frac{\Delta_{\text{rf}}}{0.25}, -0.5, 0.5\right)$$
  - Logit shift: $\text{rf\_shift} = w_{\text{rf}} \cdot \text{rf\_term}$ where $w_{\text{rf}} \in [0.0, 2.0]$.
  - Maximum shift is bounded to $\pm 1.0$ logit.
- **Sum Check Coherence** ([field/librows.py:639-649](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/field/librows.py#L639-L649)):
  - Effective contributions of `greendetail`, `bandladder`, and `resfilm` sum to $sh = \sum r[\text{'contrib'}]$.
  - Logit $lg = ex[\text{'logit'}] + sh$ and probability $p = 1 / (1 + \exp(-z))$.
  - Woodpecker QA verification step 2b recorded `sum_check_diff: 0.0` across all burst frames.

### 3.4 Value Chain
- `field/resfilm.py:13`: `RF_V = 'rf1'`.
- `field/regdetail.py:76-78`: `RGD_V = 'rgd4'`.
- Cache invalidation: `regdetail.json` and `regdetail-<hash>.json` invalidate cleanly when version tag differs from `'rgd4'`. Verified by `Cache.load()` test in `field/regdetail.py:738` and Woodpecker step 2a.

### 3.5 Documentation Chain
- `docs/viewer/ALGORITHMS.md:83`: ResFiLM Neural documented in Glossary under Bursts.
- `docs/viewer/ALGORITHMS.md:384`: ResFiLM Neural documented in Switches and Fallbacks table.
- `viewer/index.html:11351`: Plain-language explanation added to `LR_BRIEF`.

---

## 4. Findings & Evidence

### 4.1 Mismatch Findings

#### `MISMATCH-1`: Mermaid Flowchart in `docs/viewer/ALGORITHMS.md` Omits ResFiLM Node
- **Severity**: mismatch
- **Location**: [`docs/viewer/ALGORITHMS.md:177-179`](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/docs/viewer/ALGORITHMS.md#L177-L179)
- **Evidence**:
  The flowchart under `## What feeds into what` contains:
  ```mermaid
  BR["Burst Registration"] -- "x_rel: after the user weights, before the levels" --> FS
  BR -- "bl_term, W 5.27 above Ln 0.60" --> BLD["Band Ladder"]
  BLD -.-> FS
  ```
  While `docs/viewer/ALGORITHMS.md:83` (Glossary) and `384` (Switches) document ResFiLM Neural, the flowchart omits the node representing ResFiLM's connection from Burst Registration and Band Ladder into Fusion Score.
- **Proposed Fix (1 line)**:
  In `docs/viewer/ALGORITHMS.md`, add `BR -- "rf_delta, W 2.00 above Ln 0.60" --> RF["ResFiLM Neural<br/>(proposed)"]` and `RF -.-> FS`.

---

### 4.2 Debt Findings

#### `DEBT-1`: Docstring Line Length Exceeds 120 Characters in `field/resfilm.py`
- **Severity**: debt
- **Location**: [`field/resfilm.py:3-4`](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/field/resfilm.py#L3-L4)
- **Evidence**:
  Ruff check (`--select E501`) flags lines 3 (124 characters) and 4 (126 characters):
  ```python
  3: Pure NumPy and ONNX Runtime CPU inference for extreme high-ISO bursts (ISO 6400 to 51200) with heteroscedastic noise gating.
  4: Conditions on sensor noise parameters (a, b) via FiLM layers and pools spatial features via heteroscedastic precision pooling,
  ```
- **Proposed Fix (1 line)**:
  Wrap docstring lines 3-4 to $\le 120$ characters.

#### `DEBT-2`: Unused Unpacked Variable `br` in `field/regdetail.py`
- **Severity**: debt
- **Location**: [`field/regdetail.py:565`](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-resfilm-nn/field/regdetail.py#L565)
- **Evidence**:
  In `_eval_resfilm()`:
  ```python
  bx, br = bandladder.burst_scores(E, mloc, m, ab_pool[0], ab_pool[1])
  bl_scores = np.where(np.isfinite(bx), bx, 0.0)
  ```
  `br` is unpacked but never referenced (only `bx` is used for `bl_scores`).
- **Proposed Fix (1 line)**:
  Replace `bx, br` with `bx, _` (or `bx, _br`).

---

## 5. Independent QA Results Summary (Woodpecker)

Woodpecker conducted exhaustive verification against commit `5134ae7` (`woodpecker-scratch/qa_resfilm_report.json`):
1. **Compilation & Imports**:
   - `python -m py_compile` passed across all modified files.
   - `tools/check_imports.py` passed with 67 static and 64 dynamic modules; zero imports from forbidden folders.
2. **Unit Tests (`test_resfilm_unit.py`)**:
   - `test_available_and_enabled`: PASS
   - `test_weight_at` (scalar & vectorized ramp): PASS
   - `test_burst_term` (scaling & clipping): PASS
   - `test_compute_shapes` (4x240x240 and 4D z-vector): PASS
   - `test_inference_synthetic` (ranking permutation & empty batch edge case): PASS
3. **Cache Generation & API Tests**:
   - Cache file generated with version `rgd4` holding valid ResFiLM entries for high-noise frames.
   - `/api/libview/rows` delivered valid `resfilm` row entries; `sum_check_diff` was `0.0`.
   - `/api/libview/heat` returned `ok=True`, `kind='outline'`, and expected score/delta/rank strings for all frames.
4. **Headless Chrome CDP & Visual Testing**:
   - ResFiLM algorithm row displayed with selector and toggle functioning cleanly.
   - Tooltips in burst keeper strip verified for all burst frames (`#1 (★ TOP PICK)`, `#2`, `#3`).
   - Zero console errors or unhandled exceptions.
   - Clean server process shutdown; port 8110 released.

---

## 6. Final Recommendation

Branch `feature/resfilm-nn` (commit `5134ae75127975b4bd6974fd006d0023fffd57ab`) is verified to be robust, performant, and architecturally coherent. All control, gating, algorithm, value, and documentation chains are sound.

**Recommendation:** **MERGE INTO MAIN**. The minor findings (`MISMATCH-1`, `DEBT-1`, `DEBT-2`) are non-blocking and can be addressed in a routine docs/style sweep.
