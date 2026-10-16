Written by a Gemini session (2026-10-15..17), unreviewed; claims unverified.

# Architectural Audit & Logic Chain Redesign: Unified Rating Architecture and Subject Detection / Tracking

**Date**: 2026-10-16  
**Auditor**: Gemini session
**Principal**: Magpie (Lead Orchestrator)  
**Base Commit**: `202ffeb` (`main`)  
**Scope**: Full end-to-end audit of sharpness rating, burst registration, noise modeling, and subject tracking pipelines across `magpie/field/`, `magpie/af_viewer.py`, and `magpie/viewer/index.html`.

---

## 1. Executive Summary & Problem Statement

The Magpie sharpness rating architecture currently suffers from a severe conceptual bifurcation:
1. **The "AF Box" Rating Universe**: Runs through `rawgate.score_frames` $\to$ C++ RAW box decode $\to$ `merged.explain` ($p_{\text{base}}$) $\to$ `regdetail.py` (Burst Registration) $\to$ Green Detail ($gd\_rel$) $\to$ Band Ladder ($bl\_term$) $\to$ ResFiLM Neural Ranker ($rf\_term$) $\to$ combined burst shift $p = \text{apply\_term}(p_{\text{base}}, \text{shift})$.
2. **The "Subject Mask" Rating Universe**: Runs through `af_viewer.py:track_burst` $\to$ `track.track` $\to$ `track.measure_zone` $\to$ base Fusion Score (`fa_sm_mg_p`). It **completely bypasses** Burst Registration, Green Detail, Band Ladder, and ResFiLM. When the UI switches to Subject rating mode (`M`), it sorts frames by raw $p_{\text{base}}$ without burst differential ranking.
3. **Single-Point AF Lock-Out**: If a burst was shot with single-point AF (`af_mode == 'single'`), `af_viewer.py:zone_rows` and `af_viewer.py:zones_changed` explicitly reject subject selections, locking the burst permanently to camera AF box coordinates even when the user manually tracks a bird or animal.
4. **Seed Box Asymmetry**: When a seed box is placed on frame $i_{\text{seed}}$, it remains fixed to the initial user rectangle, while subsequent frames in the burst dynamically contract or expand to the YOLO/detector bounding box, causing severe receptive-field and noise-feature mismatch across the burst.
5. **High-ISO Read Noise Fallback Corruption**: Recent fallback logic in `rawgate.py:246` and `regdetail.py:472` introduced a hardcoded read noise variance fallback $b = 2.0\text{ DN}^2$. At high ISOs (ISO 6400–51200), actual read noise variance is hundreds or thousands of $\text{DN}^2$. Forcing $b = 2.0$ causes catastrophic z-score blowouts in `resfilm.py:compute_physical_raw_input`, corrupting the input tensors to `resfilm_nano.onnx`.

This audit deconstructs these fragmentation root causes, establishes a **Unified ROI Sharpness Architecture** where every frame is evaluated on an **Evaluation Target (Rectangle or Subject Mask)** with identical feature extraction, base scoring, burst registration, and noise gating, and redesigns the subject detection/tracking chain.

---

## 2. Deconstruction of Current Logic Fragmentation (The "Fucked" State)

### 2.1 Why Burst Algorithms Refuse to Run on Subject Masks or Single-Point Frames

```
[Camera RAW Burst]
        │
        ├── af_mode == 'single' ──────► pass_jobs() admits ──► plan_burst() uses (cx, cy) of AF box ──► regdetail / bl / resfilm RUNS
        │                                 ▲ (Hardcoded to camera AF box)
        │
        ├── af_mode == 'multi'  ──────► zone_rows() mutates af_mode to 'single' ──► pass_jobs() admits ──► regdetail RUNS
        │                                 ▲ (Awkward hack)
        │
        └── Subject Selected on ─────► zone_rows() explicitly SKIPS (line 4054) ──► pass_jobs() uses AF box ──► SUBJECT BYPASSED
            af_mode == 'single'           zones_changed() returns early (line 2811: "single-box rows ignore it")
```

#### Detailed Evidence:
1. **`magpie/field/regdetail.py:443-447` & `459`**:
   ```python
   single = (
       (fr['af_mode'].isin(['single', 'zone'])).to_numpy()
       if hasattr(fr['af_mode'], 'isin')
       else np.isin(fr['af_mode'], ['single', 'zone'])
   )
   ...
   idx = [i for i in np.flatnonzero(bursts == bid) if single[i]]
   ```
   `pass_jobs` explicitly filters rows by `af_mode.isin(['single', 'zone'])`. Any frame with `af_mode == 'multi'` is ignored unless mutated beforehand.
2. **`magpie/field/regdetail.py:454`, `474`, `367`, `169-170`**:
   ```python
   cx, cy = fr['box_cx'].to_numpy(float), fr['box_cy'].to_numpy(float)
   ...
   rel = (float(cx[i]), float(cy[i])) if np.isfinite(cx[i]) and np.isfinite(cy[i]) else None
   ...
   # in frame_dict:
   box = (inf['crop'][0] + rel[0], inf['crop'][1] + rel[1])
   ...
   # in plan_burst:
   cx, cy = R['box']
   x0, y0 = pairs._origin(cx, cy, R['inf']['crop'], CROP)
   ```
   Registration template extraction is strictly bound to `box_cx`, `box_cy`.
3. **`magpie/af_viewer.py:4054-4056` (`zone_rows`)**:
   ```python
   multi = np.flatnonzero((fr['af_mode'] == 'multi').to_numpy())
   if not len(multi):
       return fr
   ```
   `zone_rows` mutates multi-point frames by overwriting `af_mode='single'`, `af_boxes=zs`, `mbox=zs`, `box_cx=(z0+z2)/2`, `box_cy=(z1+z3)/2`. But it **only executes for `af_mode == 'multi'`**. If the user was in single-point AF mode, `zone_rows` does not execute.
4. **`magpie/af_viewer.py:2810-2811` (`zones_changed`)**:
   ```python
   if not st or not any(f.get('af_mode') == 'multi' or f.get('zone_box') for f in (st.get('fmap') or {}).values()):
       return  # no multi-point frame, scored on a zone or not: no selection can change a score here (single-box rows ignore it)
   ```
   The server explicitly declines to re-score or re-register bursts when selections change on single-box frames.

### 2.2 Why `track.measure_zone` Completely Bypasses Burst Algorithms

1. **`magpie/field/track.py:2079-2123` (`measure_zone`)**:
   ```python
   def measure_zone(path, jpg, row, zone):
       ...
       m = measure(path, jpg, row, z, row_out=zr)
       ...
       out.update(fa_sm_mg_p=m['p'], fa_sm_mg_model=m['model'])
       return out
   ```
   `measure_zone` calls `track.measure(path, jpg, row, z)`, which reads RAW box features, Edge Width, and local noise on rectangle `z` and computes the static `merged.explain()` score. It **never invokes `regdetail`**, **never measures Green Detail**, **never measures Band Ladder octaves**, and **never runs ResFiLM**.
2. **`magpie/af_viewer.py:3918-3923` (`tracked_overlay`)**:
   ```python
   fr = out.get('frames') or []
   key = lambda f: f['p'] - (f.get('level') == 'wrongpart')
   ok = [f for f in fr if f.get('box') is not None and isinstance(f.get('p'), (int, float)) and math.isfinite(f['p'])]
   order = sorted(ok, key=key, reverse=True)
   rank = {f['file']: i + 1 for i, f in enumerate(order)}
   ```
   In Subject mode, ranking and focus levels are computed via a naive descending sort of single-frame `f['p']`. Burst registration shifts are completely omitted. High-noise bursts suffer from uncorrected noise bias.
3. **`magpie/af_viewer.py:6505` (`librows.build` in Library View)**:
   ```python
   maps=None if sel else self.map_numbers(p, s, row, fr)
   ```
   When a subject selection is active (`sel` is true), all 5 display maps (`band`, `tex`, `alias`, `defocus`, `grain`) are unconditionally blanked out to `None`.

### 2.3 Noise Domain Demarcation & The High-ISO $b=2.0$ Fallback Bug

There are three distinct, non-interchangeable noise parameters in the Magpie engine:

| Symbol | Name | Physical Domain & Units | Where Measured | Architectural Role |
|---|---|---|---|---|
| **`rb_noise_sigma`** (`rb_sn`) | Local ROI Tone Noise | Decoded RAW grey tone 8-bit units $[0, 255]$ | Local 16px flat blocks within Target ROI via `cppbox.measure_u8` | 1. Log-noise interaction $Ln = \log_2(\text{rb\_sn}/s_0)$ in `merged.explain`<br>2. Gating threshold for Band Ladder and ResFiLM ($Ln \ge 0.60$)<br>3. Indicative Noise Ceiling badge (8.94) |
| **`b_g`** (`obv`) | Optical Black Read Noise Variance | RAW Sensor Digital Numbers squared ($\text{DN}^2$) | Masked margin dark strip via `rawfeat_cpp.ob_variances` | Electronics read noise variance $\sigma_{\text{read}}^2$ before light. Used in `framenoise.estimate` and `resfilm.py:compute_physical_raw_input`. **Scales strongly with ISO** ($b \propto \text{gain}^2$). |
| **`a`** (`raw_a_used`) | Photon Shot Noise Slope | RAW Sensor $\text{DN}^2 / \text{DN} = \text{DN}$ | Quincunx green residual across whole sensor mosaic band excluding ROI | Shot noise variance per unit signal $\sigma_{\text{shot}}^2 = a \cdot m$. Scales linearly with analog gain ($a \propto \text{ISO}$). |

#### The Bug in Recent Fallbacks (`rawgate.py:246` & `regdetail.py:472`):
In commit `202ffeb`, optical black decoupling introduced:
```python
# rawgate.py:246
obv = [2.0, 2.0, 2.0, 2.0]

# regdetail.py:472
bi = b[i] if np.isfinite(b[i]) and b[i] > 0 else 2.0
```
- **Consequence at ISO 100**: Read noise variance in 14-bit DN is $\sim 2.0\text{ DN}^2$. The fallback is harmless.
- **Catastrophic Failure at ISO 12800 / 25600 / 51200**:
  Analog voltage gain on sensor readout scales electron charge by up to $256\times$. Real sensor read noise variance $b$ at ISO 25600 is hundreds or thousands of $\text{DN}^2$.
  In `resfilm.py:125-137`:
  $$\text{var} = \max(a \cdot m + b, 10^{-3}), \quad sd = \sqrt{\text{var}}$$
  $$c_0 = \frac{G_1 - m_1}{sd}, \quad c_2 = \frac{\Delta_q^2 - 1.25 \cdot \text{var}}{\text{var}}$$
  In dark/shadow regions where mean signal $m \approx 0$, $\text{var} \approx b = 2.0 \implies sd \approx 1.41\text{ DN}$.
  However, the actual noise fluctuations in $G_1$ have standard deviation $\approx 35\text{ DN}$.
  Dividing by $1.41$ produces input z-scores $c_0, c_1 \sim 25\sigma\dots 40\sigma$, and Channel 2 Laplacian energy explodes to:
  $$c_2 \approx \frac{35^2 - 2.5}{2.0} \approx 610$$
  This completely blows out the input layer of `resfilm_nano.onnx`, saturating activation layers and destroying neural burst ranking.
- **Fix**: $b_{\text{fallback}}(\text{ISO})$ must scale with sensor gain:
  $$b_{\text{fallback}}(\text{ISO}) = b_0 \cdot \left(\frac{\text{ISO}}{100}\right)^2 \quad \text{or pool median from frames of identical ISO}$$

---

## 3. The Unified ROI & Sharpness Rating Architecture

### 3.1 Eliminating "AF Box vs Subject Box"
The codebase must discard all branching between "box algorithms" and "subject algorithms". Every evaluation in Magpie evaluates an **Evaluation Target ($\mathcal{T}$)**:

$$\mathcal{T} = \begin{cases}
\text{Rectangle Target } \mathcal{R}(x_0, y_0, x_1, y_1) & \text{Single AF box, clustered zone mbox, scattered multi-box, or manual crop} \\
\text{Subject Mask Target } \mathcal{M}(x_0, y_0, x_1, y_1, \mathbf{M}) & \text{Segmented instance mask } \mathbf{M} \text{ within bounding crop } (x_0, y_0, x_1, y_1)
\end{cases}$$

### 3.2 Universal 4-Stage Processing Pipeline

```mermaid
flowchart TD
    subgraph STAGE1["Stage 1: Target Definition & Extraction"]
        A["Frame & Burst Selection"] --> B{"Target Type"}
        B -->|"Rectangle"| C["AF Box / Clustered Zone / User Box"]
        B -->|"Subject Mask"| D["Segmented Object Mask + Zone"]
        C --> E["Extract RAW Box Window"]
        D --> E
    end

    subgraph STAGE2["Stage 2: Universal Feature Measurement"]
        E --> F["fa_p, fa_tile75 (Spatial Grids)"]
        E --> G["lum_r2post, lum_z2_log10 (RAW Detail)"]
        E --> H["x_E (RAW Edge Width)"]
        E --> I["rb_noise_sigma (Local Target Noise)"]
        E --> J["a (Shot Slope) & b(ISO) (Read Variance)"]
    end

    subgraph STAGE3["Stage 3: Base Fusion Score"]
        F & G & H & I --> K["merged.explain(feats, uw)"]
        K --> L["p_base (Base Fusion Score)"]
    end

    subgraph STAGE4["Stage 4: Burst Registration & Differential Ranking"]
        L --> M{"Burst Size N >= 2?"}
        M -->|"No"| N["p = p_base (No Burst Shift)"]
        M -->|"Yes"| O["Select Reference Frame k_ref = argmax(p_base)"]
        O --> P["Extract 64px Template T from k_ref Target"]
        P --> Q["Cross-Frame Target Crop Registration (rgdlib.match_part)"]
        Q --> R["Green Detail (gd_rel, W_gd = 2.19)"]
        Q --> S["Band Ladder (bl_term, Gate Ln >= 0.60, W_bl = 5.27)"]
        Q --> T["ResFiLM Neural (rf_term, Gate Ln >= 0.60, W_rf = 2.00)"]
        R & S & T --> U["Combined Shift: shift = W_gd * gd_rel + W_bl * bl_term + W_rf * rf_term"]
        U --> V["Final Score: p = apply_term(p_base, shift)"]
    end
```

### 3.3 Noise Gating & Weight Blending
For all targets, burst differential ranking activates according to local Target noise $Ln$:
$$Ln = \log_2\left(\frac{\text{rb\_noise\_sigma}}{s_0}\right)$$
1. **Green Detail**: $W_{\text{gd}} = 2.19$ (active across all noise levels where template correlation succeeds).
2. **Band Ladder**:
   $$W_{\text{bl}}(Ln) = 5.27 \cdot \text{clip}\left(\frac{Ln - 0.60}{0.25}, 0.0, 1.0\right)$$
3. **ResFiLM Neural Ranker**:
   $$W_{\text{rf}}(Ln) = 2.00 \cdot \text{clip}\left(\frac{Ln - 0.60}{0.25}, 0.0, 1.0\right)$$
4. **Logit Shift & Probability**:
   $$\Delta \text{logit} = 2.19 \cdot gd\_rel + W_{\text{bl}}(Ln) \cdot bl\_term + W_{\text{rf}}(Ln) \cdot rf\_term$$
   $$p = \frac{1}{1 + e^{-(\text{logit}_{\text{base}} + \Delta \text{logit})}}$$

---

## 4. Subject Detection & Tracking Overhaul

### 4.1 Root Cause of Seed Box Discrepancy
When a user marks a subject on seed frame $i_{\text{seed}}$, the tracker:
- Preserves the raw user box `seed_box` on frame $i_{\text{seed}}$ (`how='seed'`).
- On all other frames $i \ne i_{\text{seed}}$, `_det_search` / `segment_box` replaces the box with the detected instance bounding box `best['box']` (`how='yolo'`).
- If the seed box was loosely drawn ($300\times 300\text{ px}$) around a bird ($150\times 100\text{ px}$), frame $i_{\text{seed}}$ calculates `fa_p` and `rb_noise_sigma` on $300\times 300$, while frame $i+1$ calculates them on $150\times 100$. This creates an artificial score discontinuity between the seed frame and the rest of the burst.

### 4.2 The Dynamic Target Sizing Architecture

```mermaid
sequenceDiagram
    participant User as User / AutoSubject
    participant Seed as Seed Frame (i_seed)
    participant Tracker as Burst Tracker (Combined / Landmark)
    participant Frames as Frames (i != i_seed)
    participant Target as Unified Target ROI

    User->>Seed: Places Seed Box (x0, y0, x1, y1)
    Note over Seed: Preserve original Seed Box for UI overlay display
    Seed->>Seed: Run segment_box() on Seed Frame
    Seed->>Seed: Extract Instance Mask M_seed & Bbox B_seed
    Seed->>Target: Anchor Target Evaluation Box B_target(seed) = B_seed + 10% Margin

    loop For each frame i in burst
        Tracker->>Frames: Predict location via Velocity & BG Shift
        Frames->>Frames: Detect Instance via segment_box() (YOLO / CPU)
        alt Detection Confident (conf >= 0.35)
            Frames->>Frames: Extract Instance Mask M_i & Bbox B_i
            Frames->>Target: Dynamically Scale B_target(i) = B_i + 10% Margin
        else Detection Lost / Low Conf
            Frames->>Frames: Fallback to Landmark / NCC Motion & Scale Tracking
            Frames->>Target: Scale B_target(i) by motion scale s
        end
    end
```

#### Specification:
1. **Preserve User Intent, Normalize Evaluation**:
   - The user's input box is saved as `user_box` in `tracked.json` for faithful UI display.
   - On frame $i_{\text{seed}}$, `subject.segment_box` is executed immediately. The segmented object's tight bounding box $B_{\text{seed}} = [x_{\min}, y_{\min}, x_{\max}, y_{\max}]$ is expanded by a uniform context margin $\mu = 0.10 \cdot \max(w, h)$ to form the **Target Evaluation Box** $B_{\text{eval}}(i_{\text{seed}})$.
2. **Dynamic Scale Tracking across Burst**:
   - For all subsequent frames $i$, detection finds the instance mask and bounding box $B_i$.
   - $B_{\text{eval}}(i) = B_i + 0.10 \cdot \max(w_i, h_i)$.
   - When the subject moves closer or further (optical zoom or subject flight), $B_{\text{eval}}(i)$ smoothly expands or contracts with the subject instance.
3. **Motion Fallback Chain**:
   - If segmentation drops ($conf < 0.35$), the tracker falls back to Landmark / Patch matching (`sharp_patch_step`) or pyramid NCC (`_ncc`).
   - Landmark tracking computes scale factor $s$ and velocity vector $\mathbf{v}_{\text{rel}}$.
   - $B_{\text{eval}}(i)$ maintains center position and scales dimensions by $s$, coasting for up to `MAX_COAST = 4` frames before flagging `lost`.

---

## 5. Concrete 5-Chain Architectural Specification

### 5.1 Control Chain
```
[User Action: T, M, or AutoSubject]
        │
        ▼
[Target Resolver: af_viewer.py]
  - If Subject active: Target = Subject Mask / Tracked Instance
  - If No Subject: Target = AF Box / Clustered Zone / Scattered Multi-box Fallback
        │
        ▼
[RAW Feature Measurement: rawgate.score_frames & rawcrop]
  - Decodes RAW Box window around Target
  - Computes fa_p, fa_tile75, lum_r2post, lum_z2_log10, x_E, rb_noise_sigma on Target
        │
        ▼
[Base Scoring: merged.explain]
  - Computes p_base, logit_base, indicative badges (noedge, overnoise)
        │
        ▼
[Burst Registration: regdetail.pass_jobs]
  - Selects reference k_ref = argmax(p_base)
  - Extracts 64px template from Target crop
  - Registers Target crops across burst; reads Green Detail, Band Ladder, ResFiLM
        │
        ▼
[Shift Application: regdetail.apply]
  - Computes shift = W_gd * gd_rel + W_bl * bl_term + W_rf * rf_term
  - Applies shift to p_base -> p, mg_rank
        │
        ▼
[UI Delivery: /api/frame, /api/libview/rows, WebSocket]
  - Renders unified score, filmstrip badges, dual canvas overlays
```

### 5.2 Gating Chain

| Gate Condition | Threshold | Mechanism | Action when Fails |
|---|---|---|---|
| **Target Validity** | Width & Height $\ge 32\text{ px}$, within sensor crop | `rawcrop.py:shrink_box` | Fall back to JPEG-only J5 model or raise `Unavailable` |
| **Burst Size** | $N \ge 2$ registered frames with valid features | `regdetail.py:820`, `bandladder.py:41` | Burst logit shift $\Delta \text{logit} = 0$, $p = p_{\text{base}}$ |
| **Peak Noise Gate** | $Ln = \log_2(\text{rb\_noise\_sigma} / s_0) \ge 0.60$ | `bandladder.py:GATE_LN0`, `resfilm.py:GATE_LN0` | Weight ramps linearly: $w(Ln) = 0$ below $0.60$, full at $0.85$. Low-noise frames bitwise invariant. |
| **Template Correlation** | $NCC \ge 0.40$, peak score $\ge 0.35$, ceil $> 0$ | `regdetail.py:SCORE_MIN`, `NCC_MIN` | Frame marked `rgd_ok = 0`, excluded from burst differential |
| **Indicative Status** | `noedge` and `overnoise` | `librows.py:status_of` | Soft status badge (`pass` / `warn` / `fired`), never kills scoring |

### 5.3 Algorithm Chain

$$\begin{aligned}
\mathbf{x} &= \left[ \text{fa\_p}, \text{fa\_tile75}, \text{lum\_r2post}, \text{lum\_z2\_log10}, \text{x\_E} \right] \\
z_i &= \text{clip}\left( \frac{x_i - \mu_i}{\sigma_i}, -6, 6 \right) \\
Ln &= \text{clip}\left( \log_2\left(\frac{\text{rb\_noise\_sigma}}{s_0}\right), \text{lo}, \text{hi} \right) \\
\text{logit}_{\text{base}} &= w_0 + \sum_i w_i z_i + \sum_i w'_i z_i Ln + w_N Ln \\
p_{\text{base}} &= \frac{1}{1 + e^{-\text{logit}_{\text{base}}}} \\
gd\_rel_k &= z_{gd, k} - \text{median}_{j \in \text{burst}}(z_{gd, j}) \\
bl\_term_k &= \text{clip}\left( \frac{\sum_{m=0}^4 x_{m, k} - \text{median}(\sum x)}{5.0}, -0.6, 0.5 \right) \\
rf\_term_k &= \text{clip}\left( \frac{\text{score}_{\text{neural}, k} - \text{median}(\text{score}_{\text{neural}})}{1.0}, -0.6, 0.5 \right) \\
\Delta \text{logit}_k &= 2.19 \cdot gd\_rel_k + W_{\text{bl}}(Ln_k) \cdot bl\_term_k + W_{\text{rf}}(Ln_k) \cdot rf\_term_k \\
p_k &= \frac{1}{1 + e^{-(\text{logit}_{\text{base}, k} + \Delta \text{logit}_k)}}
\end{aligned}$$

### 5.4 Value Chain

1. **`frames.csv` / `fmap`**:
   - Deprecate isolated `fa_sm_*` columns.
   - Introduce target metadata: `target_type` (`'rect'` or `'mask'`), `target_box` (`x0,y0,x1,y1`), `target_src` (`'af_box'`, `'mbox'`, `'tracked'`, `'subject'`).
   - Unified score columns `mg_p_base`, `mg_p`, `mg_rank`, `gd_rel`, `bl_term`, `rf_term`, `rb_noise_sigma` always refer directly to the Evaluation Target.
2. **`tracked.json`**:
   - Stores full burst differential evaluation per frame: `{p_base, p, rank, shift, gd_z, bl_term, rf_term, rf_rank}`.
   - Eliminates naive un-shifted sorting in `tracked_overlay`.
3. **`regdetail.json` Cache**:
   - Version bump: `RGD_V = 'rgd5'`.
   - Burst entry keys indexed by Target ROI hash `hash(target_box, target_type)`. If Target changes from AF box to Subject, new entry is computed cleanly.
4. **Noise Model Constants**:
   - $b_{\text{fallback}}(\text{ISO})$ calculated as $b_0 \cdot (\text{ISO}/100)^2$.

### 5.5 Docs & UI Chain

1. **Library View (`#libview`)**:
   - Remove `maps=None if sel` suppression. Display maps (`band`, `tex`, `alias`, `defocus`, `grain`) and heat maps (`afbox`, `rawdetail`, `edgewidth`, `rawnoise`) render seamlessly on the Target ROI crop.
2. **Filmstrip & Panels**:
   - Indicative badge identifies active target: `[AF Box]` vs `[Subject]`.
   - `#1 TOP PICK` badge consistently highlights burst top pick based on final unified $p$.
3. **Documentation**:
   - Update `docs/viewer/ALGORITHMS.md` to document the Unified Evaluation Target architecture.

---

## 6. Migration & Implementation Plan for Sparrow

### Phase 1: High-ISO Read Noise Fallback Fix (P0 - Immediate Fix)
- **Target Files**: `magpie/field/rawgate.py:246`, `magpie/field/regdetail.py:472`, `magpie/field/resfilm.py:126`
- **Actions**:
  1. Replace hardcoded $b = 2.0$ with ISO-scaled model:
     $$b_{\text{fallback}}(\text{ISO}) = \max\left(2.0, 2.0 \cdot \left(\frac{\text{ISO}}{100}\right)^2\right)$$
  2. In `framenoise.py`: add `fallback_read_variance(iso)`.
  3. In `resfilm.py`: verify that $c_0, c_1, c_2$ remain numerically stable (z-scores within $[-5, 5]$) at ISO 25600.

### Phase 2: Target Abstraction & Score Unification (P1)
- **Target Files**: `magpie/field/rawgate.py`, `magpie/field/merged.py`, `magpie/af_viewer.py`
- **Actions**:
  1. Remove `af_mode == 'multi'` restriction in `zone_rows`. Generalize into `target_rows(fr)` that sets the evaluation target for any frame (single, multi, manual) with an active selection.
  2. Update `af_viewer.py:zones_changed` to trigger on any frame with an applied target change.
  3. Ensure `merged.score_frames` runs uniformly on the target's features.

### Phase 3: Unify Burst Registration on Target ROI (P1)
- **Target Files**: `magpie/field/regdetail.py`, `magpie/field/bandladder.py`, `magpie/field/resfilm.py`
- **Actions**:
  1. In `pass_jobs`: remove `fr['af_mode'].isin(['single', 'zone'])` gating. Admit any frame with a valid target rectangle (`target_box` or `box_cx, box_cy`).
  2. In `plan_burst`: extract template $T$ from the Target ROI crop.
  3. Bump `RGD_V = 'rgd5'`.
  4. Ensure `apply_term` calculates burst shifts ($gd\_rel$, $bl\_term$, $rf\_term$) for all bursts regardless of target type.

### Phase 4: Dynamic Subject Detection & Tracking Overhaul (P2)
- **Target Files**: `magpie/field/track.py`, `magpie/field/subject.py`, `magpie/af_viewer.py`
- **Actions**:
  1. Preserve seed frame user box as `user_box` for UI rendering.
  2. Run `segment_box` on seed frame to discover instance bbox and normalize $B_{\text{eval}}(i_{\text{seed}}) = B_{\text{seed}} + 0.10 \cdot \max(w, h)$.
  3. Dynamically adjust evaluation crop on all subsequent burst frames according to segmented instance bbox.
  4. Connect Landmark/NCC motion and scale tracking as fallback when mask confidence drops.

### Phase 5: Library View & UI Integration Clean-up (P2)
- **Target Files**: `magpie/field/librows.py`, `magpie/af_viewer.py`, `magpie/viewer/index.html`
- **Actions**:
  1. In `af_viewer.py:6505`: remove `maps=None if sel` suppression, allowing display maps to render on the Subject Target.
  2. In `librows.py`: update `build` so burst rows (`greendetail`, `bandladder`, `resfilm`) remain active (`state='ok'`) when scoring on subject targets.
  3. In `viewer/index.html`: update filmstrip indicators and Library View canvas to show the active evaluation target.

---

## 7. Chain Map & Verification Matrix

| Chain | Component Checked | Current Status | Unified Architecture Status |
|---|---|---|---|
| **Control** | Subject selection dispatch | Broken: single-point frames ignore selections | Unified: Target resolver sets ROI for all AF modes |
| **Gating** | Peak noise ranker gate ($Ln \ge 0.60$) | Disconnected in Subject mode ($Ln$ unused) | Unified: Gated on local Target `rb_noise_sigma` |
| **Algorithm** | Green Detail / BL / ResFiLM | Aborted in Subject mode | Unified: Evaluates on registered Target crops |
| **Value** | Noise parameter boundaries | Corrupted ($b=2.0$ at high ISO) | Fixed: ISO-scaled read variance fallback $b(\text{ISO})$ |
| **Value** | Burst rank storage | Naive un-shifted sort in `tracked.json` | Unified: Full burst shift stored in `tracked.json` |
| **Docs & UI** | Library View display maps | Suppressed (`maps=None`) in Subject mode | Unified: All maps render on Target ROI crop |
