# Architecture Checkpoint: Logic Chains, Gating, and Data Flow for Sharpness Algorithms Across Zones and Scoring Models

**Date:** 2026-10-16  
**Validator:** jay (Architecture & Coherence Validator)  
**Principal:** magpie  
**Base Commit:** `5a2999f` (HEAD -> main)  
**Tracked Version Constants:** `MODEL_V = 'merged11x'`, `CACHE_V = 'c12'`, `GATE_V = 'g12'`, `SM_V = 'm7'`, `CAL_V = 'lf2'`, `RGD_V = 'rgd3'`, `BL_V = 'bl1'`, `track.VERSION = 't18'`  
**Import Isolation Check:** `python3 tools/check_imports.py` PASS (66 static modules, 63 dynamic modules; zero imports from `core/`, `analysis-scripts/`, `parked/`, `tools/`).

---

## 1. Executive Summary

This architecture checkpoint validates the end-to-end logic chains, gating mechanisms, and data flows governing sharpness measurement, burst registration, display maps, and model scoring across all zones:
1. **Single Camera AF Box** (`af_mode == 'single'`)
2. **Multi-AF Zone** (`af_mode == 'multi'`): Clustered compact points vs scattered points
3. **Subject Fusion Zone** (Subject rating mode M / hotkey T, on single-AF or multi-AF frames)

Three user directives guided this audit:
1. *"Missing Frame Noise slope / no RAW Detail reading. - why do we check for this? Can't we run other algorithms as well? We need some readings out of it. Remove these hard requirements unless there's a very good reason for them."*
2. *"Go ahead with the fixes, untangle the mess, we want all algos working on all zones, be it subject or AF zone, when the AF points are scattered - okay to show the default error message and prompt the user to ask to run subject detect."*
3. *"JPEG fallbacks should be strictly for when RAW decode fails or when the file is not Canon CR3."*

### Key Verdict
The current architecture suffers from severe fragmentation and artificial gating. Algorithms are unnecessarily chained into brittle all-or-nothing dependencies:
- A frame that decodes RAW perfectly and computes valid RAW Box features (`fa_p`, `fa_tile75`, `rb_sn`) is kicked completely down to the JPEG-only fallback (`J5`) simply because texture or low bins caused its Frame Noise slope to fail Step 1 (`framenoise.own_ok`).
- In `field/track.py:1998`, `measure_zone` extracts `raw_a_used` from the camera AF box row (which is missing/NaN on multi-point frames or unscored boxes) and fails to pass it into the dict passed to `rawgate.merged_inputs(r)`, causing Subject Fusion zones to consistently fail RAW Detail and drop to `J5` with *"the row has no RAW Detail reading"*.
- In `field/librows.py:435` and `af_viewer.py:6363`, Green Detail, Band Ladder, and all display maps are hard-gated off for Subject zones under the documented excuse *"registration reads the AF box"*, even though sub-pixel registration can readily register crops centered on any zone coordinate.
- Multi-AF frames are never sent to `rawgate.add_to_row` during the primary folder analysis pass (`field/boxbackend.py:186`), leaving them completely without RAW noise, RAW Box, or RAW Detail readings.

Seven **Breaks**, four **Mismatches**, three **Drifts**, and three **Technical Debts** have been cataloged with exact `path:line` references and single-line actionable fixes. An architectural untangling plan for sparrow is detailed in Section 5.

---

## 2. Logic Chain Maps

### 2.1 The Control Chain
```
UI Button / Hotkey (M, T, h, D, G)
  │
  ├──> viewer/index.html (State: S.rmode, S.src, S.occ, S.noiseMax, LR, LV)
  │      │
  │      ├──> GET /api/libview/rows?p=...&mode=subject&src=...&blind=0
  │      │      └──> af_viewer.py: get_libview_rows()
  │      │             ├──> libview_basis(p, mode) -> (basis, box, fusion, why)
  │      │             └──> field/librows.py: build() -> JSON term rows
  │      │
  │      ├──> GET /api/libview/heat?p=...&row=rid&mode=subject
  │      │      └──> af_viewer.py: get_libview_heat()
  │      │             └──> field/libheat.py: build() -> Heat map pixel grid
  │      │
  │      ├──> GET /api/libview/img?p=...&l=layer&mode=subject
  │      │      └──> af_viewer.py: get_libview_img() -> Bayer/Map crop
  │      │
  │      └──> POST /api/track (Hotkey T / AutoSubject)
  │             └──> af_viewer.py: track_burst() -> field/track.py: track()
  │                    └──> field/track.py: measure_zone() -> fa_sm_row in tracked.json
```

### 2.2 The Gating Chain
```
Input Image (CR3 vs JPEG)
  │
  ├── [File is JPEG or non-CR3] ──> J5 Fallback Model (fa_p, fa_tile75 from embedded JPEG)
  │
  └── [File is Canon CR3]
        │
        ├── RAW Decode (crxfast / rawcrop.sensor)
        │     │
        │     ├── [RAW Decode fails] ──> J5 Fallback Model
        │     │
        │     └── [RAW Decode succeeds] ──> RAW Box (rb_p, rb_es_q75, rb_sn)
        │           │
        │           ├── AF Mode Gate (field/boxbackend.py:186, field/rawgate.py:163)
        │           │     ├── af_mode == 'single' ──> Runs rawgate.add_to_row()
        │           │     └── af_mode == 'multi'  ──> SKIPPED! No RAW readings generated! [BREAK]
        │           │
        │           ├── Noise Slope Gate (field/framenoise.py:188 own_ok)
        │           │     ├── Passes Step 1 ──> Frame's own a
        │           │     └── Fails Step 1 ──> Needs folder pool / slope
        │           │           └── If unresolved ──> stored() returns None [BREAK]
        │           │
        │           └── Model Selector (field/merged.py:349 which())
        │                 ├── rb_sn missing ──> J5
        │                 ├── RAW detail missing ──> J5 [BREAK: Drops RAW Box!]
        │                 └── Both present ──> MAIN (merged11x)
```

### 2.3 The Algorithm Chain
The Magpie system incorporates seven core sharpness and noise algorithms across zones:
1. **RAW Detail** (`field/rawfeat_cpp.cpp`, `field/rawfeat.py:lum_from_sums`):
   - Computes cross-spectral power $S_{B2}$ and $S_{REF}$ between green planes $(G_1, G_2)$ and luminance $(R+B)/2$.
   - Normalizes by shot-noise variance $V_{pb} = (n_{G1} + n_{G2})(n_R + n_B)$ using slope $a$ and read variance $b$.
   - Produces `lum_r2post` (posterior high-frequency detail ratio) and `lum_z2_log10` (SNR logarithm).
2. **Green Detail** (`field/regdetail.py`, `field/rgdlib.py`):
   - Aligns $G_2$ onto $G_1$ via half-pixel Lanczos shift ($S = G_1 + G_{2s}$).
   - High-pass filter $hp(S) = S - \text{Gauss}(S)$ (1 plane pixel sigma).
   - Computes excess detail power over expected noise $(\text{mean}(hp(S)^2) - \text{noise}) / \text{noise}$.
   - Relative burst shift: $x_{rel} = \ln(\max(gd_z, 0) + 0.1) - \text{median}_{burst}$; logit shift $+2.19 x_{rel}$.
3. **Band Ladder** (`field/bandladder.py`, `field/regdetail.py:apply_bl`):
   - 5-octave difference-of-Gaussian filter bank on registered green planes.
   - Subtracts calibrated noise power per octave $g_k \cdot 2(a m + b)$.
   - Sums octave log powers into `bl_x`; relative score `bl_rel`; term `bl_term`.
   - Adds $W_{TERM} \cdot bl\_term$ to logit above noise gate ($Ln \ge 0.60$).
4. **Burst Registration** (`field/regdetail.py`, `sharp_match_part`):
   - Selects burst reference frame (highest base $mg\_p$).
   - Computes zero-mean normalized cross-correlation with noise ceiling on 360 px G1 template inside 600 px search window.
   - Aligns crops by integer sensor pixel shifts without lossy resampling.
5. **RAW Box Contrast & Tile Steepness** (`field/rawcrop.py`, `field/rawgate.py:box_features`):
   - Malvar demosaic with Scoring Tone grey conversion.
   - C++ library box measurement yields `rb_p`, `fa_tile75` (`rb_es_q75`), and RAW noise sigma `rb_sn`.
6. **RAW Edge Width** (`field/rawedge.py`):
   - Sub-pixel edge width $x_E$ fitted on Bayer transitions; empirical-Bayes prior.
7. **Frame Noise & Dark Strip Readout** (`field/framenoise.py`, `field/rawfeat.py:ob_variances`):
   - 4-channel read noise variances $(b_R, b_{G1}, b_{G2}, b_B)$ from optical black columns.
   - Shot-noise slope $a$ from 32x32 quincunx tiles outside AF exclusion window.

---

## 3. Deep-Dive Chain Traces

### 3.1 Sharpness Scoring on Subject Zone vs Camera AF Box
- **Camera AF Box**:
  - Scored during `af_viewer.py:Score.score` via `B.analyse(df)` $\to$ `rawgate.score_frames(fr)` $\to$ `regdetail.apply(fr)`.
  - Stored in cache (`Store.cache`) under file signature.
  - Carries full RAW Box, RAW Detail, RAW Edge Width, Frame Noise, Green Detail, and Band Ladder.
- **Subject Zone (Multi-AF Frames)**:
  - When tracked with T or AutoSubject, `field/track.py:measure_zone` computes `fa_sm_row`.
  - `af_viewer.py:4034` (`zone_rows`) copies `fa_sm_row` into the frame row and overrides `af_mode = 'single'`, `af_boxes = zone_box`.
  - Subsequent passes (`rawgate.score_frames`, `regdetail.apply`) treat the zone as the AF box.
- **Subject Zone (Single-AF Frames)**:
  - `zone_rows` skips single-AF frames (`multi = np.flatnonzero(fr['af_mode'] == 'multi')`).
  - Single-AF frames keep their camera AF box as the scored row in the store!
  - When the user views the frame in Subject mode (M), `libview_basis` flags `basis = 'fusion'`, and `af_viewer.py:6440` fabricates a temporary `fr_in` on the fly.
  - However, `af_viewer.py:6439` hardcodes `burst_why = 'registration reads the AF box'`, disabling Green Detail and Band Ladder.

### 3.2 Where Green Detail, Band Ladder, and Registration are Disabled for Subject Zone
Four explicit gating barriers shut off burst algorithms on Subject zones:
1. `af_viewer.py:6439`:
   ```python
   if basis == 'fusion':
       zone = lb['fusion']
       burst_why = 'registration reads the AF box'  # <-- Hardcoded shutdown
   ```
2. `field/librows.py:435-436`:
   ```python
   if burst_why:
       base_why = burst_why  # <-- Forces base_off = True
   ```
   Lines 453 and 479 propagate `base_off` to both `gd['state'] = 'off'` and `bl['state'] = 'off'`.
3. `af_viewer.py:6363-6364`:
   ```python
   if lb['sel'] and rid in ('greendetail', 'bandladder'):
       return self.json(dict(ok=False, why='registration reads the AF box'))
   ```
   Blocks `/api/libview/heat` from rendering Green Detail or Band Ladder heat maps when any subject is selected.
4. `field/librows.py:372-373`:
   ```python
   elif not single:
       off_why = 'the Fusion Score reads the AF box of single-box frames'
   ```
   If a multi-AF frame is evaluated before `zone_rows` mutates `af_mode` to `'single'`, all score rows are completely turned off.

### 3.3 Dependence of `measure_zone` on `row.get('raw_a_used')` from Camera AF Box
In `field/track.py:1995-2009`:
```python
1995:    if r.get('raw_gate') == 'on':
1996:        # the frame's own noise slope (Frame Noise chain, resolved with its folder) when known
1997:        rf, _ = rawgate.stored({**r, 'raw_a_used': row.get('raw_a_used'), 'raw_step': row.get('raw_step')})
1998:        if rf:
1999:            r.update(lum_r2post=rf['lum_r2post'], lum_z2_log10=rf['lum_z2_log10'])
2000:    t3 = time.perf_counter()
2001:    if row_out is not None:
2002:        row_out.update({k: v for k, v in r.items() if k not in ROW_KEYS})
2003:    lp, lb, tile, sn = (
2004:        cppmodel.scoring_box(r) if cppmodel.has_features(r) else (float('nan'), 'nodata', float('nan'), float('nan'))
2005:    )
2006:    feats, rawf, why = rawgate.merged_inputs(
2007:        r
2008:    )
```
**Two fatal defects in this chain:**
1. `row` is the cached row of the frame. On a multi-AF frame (`af_mode == 'multi'`), `rawgate.add_to_row` never ran during `boxbackend.first_pass`. Therefore, `row.get('raw_a_used')` is `None`.
2. Even if `row.get('raw_a_used')` were present, line 1998 passes `{**r, 'raw_a_used': ...}` to `rawgate.stored()`, but **never updates `r` with `raw_a_used`**!
   Line 2000 only updates `lum_r2post` and `lum_z2_log10`.
   Then at line 2007, `rawgate.merged_inputs(r)` is called with `r`.
   In `field/rawgate.py:649`:
   ```python
   def merged_inputs(r):
       ...
       rawf, why = stored(r)  # <-- Calls stored(r) WITHOUT raw_a_used!
   ```
   `stored(r)` executes `noise_of(r)`. Because `r` lacks `raw_a_used`, `noise_of` checks `framenoise.own_ok(r['noise'])`. If the subject zone's noise estimate fails `own_ok` (common on small zones, low signal, or textured backgrounds where $n_{bins} < 3$ or $contam < 0.97$), `noise_of` returns `NaN`.
   `stored(r)` then returns `(None, 'no noise slope for this frame...')`.
   Line 658 triggers: `why = 'the row has no RAW Detail reading'`.
   `feats` does not receive `lum_r2post` or `lum_z2_log10`.
   `merged.which(feats)` sees `RAW` features are empty and falls back to `J5`!

### 3.4 How `field/merged.py` Selects Models and Why J5 is Wrongly Invoked
In `field/merged.py:349-356`:
```python
def which(features):
    """'main' or 'J5': the model score() uses for these inputs"""
    if noise_term(features) is None:
        return 'J5'
    if all(_num(features.get(k)) is None for k in RAW):
        return 'J5'
    return 'main'
```
Where `RAW = ('lum_r2post', 'lum_z2_log10')`.
- When a CR3 file decodes RAW successfully, `cppmodel.scoring_box(r)` extracts `fa_p`, `fa_tile75`, and `rb_sn` from the RAW Box.
- `noise_term(features)` evaluates $\min(hi, \max(lo, \log_2(rb\_sn / s_0)))$, which is fully finite and valid.
- However, if `lum_r2post` and `lum_z2_log10` are missing (due to Break 3.3 above), line 353 drops the model to `'J5'`.
- In `logit(features)` (`field/merged.py:362`):
  `J5` uses only `fa_p` and `fa_tile75`. It discards `rb_sn` (RAW noise sigma), discards `x_E` (RAW Edge Width), and discards all user fusion weights.
- **Required Architectural Change:**
  The `MAIN` model (`field/merged.py:144`) is a linear logistic model where each feature $k$ has a calibrated median `med`, mean `mu`, and standard deviation `sd`.
  In `_z(v, med, mu, sd)` (`field/merged.py:300`):
  `x = med if x is None else x`
  If a RAW feature is missing, `_z` already replaces it with its training median, yielding $z = 0$.
  Therefore, line 353 must be removed. `which()` should return `'J5'` **only when `noise_term(features)` is None** (i.e. no RAW Box noise sigma, meaning RAW decode failed or file is not CR3).

### 3.5 Scattered AF Points: Detection, Bounding Box, and Prompting
In `field/fastframe.py:88-105`:
```python
def _use_box(boxes, focus_pts, W, H):
    if len(boxes) == 1:
        mode, use = 'single', boxes
    elif boxes:
        mode = 'multi'
        use = [boxes[i] for i in focus_pts if i < len(boxes)]
    ...
    if use:
        mbox = (min(b[0] for b in use), min(b[1] for b in use), max(b[2] for b in use), max(b[3] for b in use))
```
- When multiple points are in focus:
  - If points are clustered (e.g. 2–5 adjacent points covering an eye, head, or perched bird), `mbox` forms a compact, coherent AF zone.
  - If points are scattered (e.g. points lit on opposite edges of the frame or across disparate branches), `mbox` spans thousands of pixels across empty background.
- Currently:
  - `field/boxbackend.py:186` unconditionally rejects all `af_mode == 'multi'` frames, refusing to run `rawgate.add_to_row` even when points are tightly clustered.
  - In `viewer/index.html:7282`:
    `Several AF points and no single box: no focus rating.`
- **Required Architecture:**
  1. Add a cluster/scatter test in `field/fastframe.py:_use_box`.
     A set of in-focus points `use` is **clustered** if:
     - The bounding box span is compact: $W_{box} \le 3.5 \times \text{median}(w_{pt})$ and $H_{box} \le 3.5 \times \text{median}(h_{pt})$, and $W_{box} \le 0.35 \times W_{img}$.
     - Or all points belong to a single connected component where neighbor gap $\le 1.5 \times \text{box\_size}$.
  2. If clustered:
     - Set `mode = 'zone'` (or treated as valid single zone).
     - Store `mbox` as the measurement box.
     - Allow `rawgate.add_to_row` to decode and measure the RAW Box and Frame Noise on `mbox`.
  3. If scattered:
     - Set `mode = 'multi_scattered'`.
     - `mbox = None`.
     - Output standard prompt: *"Several AF points are scattered across the scene: select a subject (T or AutoSubject) to score its Subject Fusion zone."*

---

## 4. Findings by Severity

### 4.1 Breaks (Broken functionality or incorrect values)

#### [BREAK-1] `measure_zone` strips RAW Detail features before `merged_inputs`
- **Location:** [track.py:1998-2007](file:///home/yaro/personal-repos/r52-viewer/magpie/field/track.py#L1998-L2007) and [rawgate.py:649](file:///home/yaro/personal-repos/r52-viewer/magpie/field/rawgate.py#L649)
- **Evidence:** `track.py:1998` calls `rawgate.stored({**r, 'raw_a_used': ...})` and updates `r` with `lum_*`, but does not save `raw_a_used` into `r`. Line 2007 calls `rawgate.merged_inputs(r)`, which calls `stored(r)` without `raw_a_used`. If `own_ok` fails, `stored(r)` returns `rawf = None`, stripping `lum_*` from `feats`.
- **Proposed Fix:** Add `r.update(raw_a_used=a, raw_step=step)` to `r` in `track.py:1998` and pass `rawf` directly to `merged_inputs`.

#### [BREAK-2] `measure_zone` noise slope fails on multi-AF and unscored frames
- **Location:** [track.py:1998](file:///home/yaro/personal-repos/r52-viewer/magpie/field/track.py#L1998)
- **Evidence:** `row.get('raw_a_used')` is read from the frame's stored row. Multi-point AF frames have `raw_a_used = NaN`. If the zone's own noise estimate fails `framenoise.own_ok`, `noise_of` returns `NaN`, killing RAW Detail.
- **Proposed Fix:** If `row.get('raw_a_used')` is missing/NaN, resolve $a$ from the frame's own estimate or folder settings pool or camera ISO default slope before evaluating `stored()`.

#### [BREAK-3] `field/merged.py:which` forces J5 fallback when RAW Detail is missing
- **Location:** [merged.py:353-354](file:///home/yaro/personal-repos/r52-viewer/magpie/field/merged.py#L353-L354)
- **Evidence:** `if all(_num(features.get(k)) is None for k in RAW): return 'J5'`. When RAW Box was successfully decoded and `rb_sn` is valid, missing `lum_r2post` or `lum_z2_log10` throws away the RAW Box, RAW noise, and user weights, dropping to JPEG J5.
- **Proposed Fix:** Delete lines 353–354 so `which()` returns `'J5'` strictly when `noise_term(features) is None`.

#### [BREAK-4] Multi-AF frames disabled in `librows.py` even with Subject Zone
- **Location:** [librows.py:372-373](file:///home/yaro/personal-repos/r52-viewer/magpie/field/librows.py#L372-L373)
- **Evidence:** `elif not single: off_why = 'the Fusion Score reads the AF box of single-box frames'`. Even if `zone` inputs are provided, if `single` is false, `ex` is set to `None` and all term rows are marked `state = 'off'`.
- **Proposed Fix:** Change condition to `elif not single and zone is None:`.

#### [BREAK-5] Green Detail and Band Ladder hard-disabled for Subject Zone in Library View
- **Location:** [af_viewer.py:6439](file:///home/yaro/personal-repos/r52-viewer/magpie/af_viewer.py#L6439) and [librows.py:435](file:///home/yaro/personal-repos/r52-viewer/magpie/field/librows.py#L435)
- **Evidence:** `burst_why = 'registration reads the AF box'` unconditionally forces `base_why = burst_why`, turning off Green Detail and Band Ladder.
- **Proposed Fix:** Remove the hardcoded `burst_why` assignment and wire zone registration lookups.

#### [BREAK-6] `/api/libview/heat` hard-blocks Green Detail and Band Ladder for Subject
- **Location:** [af_viewer.py:6363-6364](file:///home/yaro/personal-repos/r52-viewer/magpie/af_viewer.py#L6363-L6364)
- **Evidence:** `if lb['sel'] and rid in ('greendetail', 'bandladder'): return self.json(dict(ok=False, why='registration reads the AF box'))`.
- **Proposed Fix:** Remove the block; pass the registered zone coordinates to `libheat.build()`.

#### [BREAK-7] Multi-AF frames excluded from `rawgate.add_to_row` in initial analysis
- **Location:** [boxbackend.py:186](file:///home/yaro/personal-repos/r52-viewer/magpie/field/boxbackend.py#L186) and [rawgate.py:163](file:///home/yaro/personal-repos/r52-viewer/magpie/field/rawgate.py#L163)
- **Evidence:** `if raw and row.get('af_mode') == 'single' and 'error' not in row: rawgate.add_to_row(...)`. Multi-AF frames never have their Frame Noise band read, resulting in missing noise slope and missing dark strip data.
- **Proposed Fix:** Allow `add_to_row` to run whenever `row.get('mbox')` is present and non-scattered.

---

### 4.2 Mismatches (Two parts disagree)

#### [MISMATCH-1] Clustered AF points treated as unrateable scattered points
- **Location:** [af_viewer.py:4029](file:///home/yaro/personal-repos/r52-viewer/magpie/af_viewer.py#L4029) vs [viewer/index.html:7282](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L7282)
- **Evidence:** All multi-point AF frames receive `af_mode = 'multi'` and `ZONE_NONE_WHY` (*"several AF points and no single box: select a subject..."*), even when points form a compact cluster covering an eye or small bird.
- **Proposed Fix:** Distinguish clustered points (`af_mode = 'zone'`, rateable as AF zone) from scattered points.

#### [MISMATCH-2] ALGORITHMS.md claims registration cannot evaluate Subject Zone
- **Location:** [ALGORITHMS.md:103](file:///home/yaro/personal-repos/r52-viewer/magpie/docs/viewer/ALGORITHMS.md#L103) vs [regdetail.py:421](file:///home/yaro/personal-repos/r52-viewer/magpie/field/regdetail.py#L421)
- **Evidence:** Docs state *"Green Detail, Band Ladder and the display maps stay off (they read the AF box)"*. In reality, `sharp_match_part` operates on arbitrary pixel coordinates and `af_viewer.py:2674` already supports zone signature tags (`#x0,y0,x1,y1`).
- **Proposed Fix:** Update documentation and remove artificial restriction.

#### [MISMATCH-3] Display maps disabled for Subject in Library View
- **Location:** [af_viewer.py:6436](file:///home/yaro/personal-repos/r52-viewer/magpie/af_viewer.py#L6436) and [librows.py:582](file:///home/yaro/personal-repos/r52-viewer/magpie/field/librows.py#L582)
- **Evidence:** `maps_why = 'display map reads the AF box: no number for the subject...'` forces Band Detail, Texture Map, Alias Map, Defocus Map, and Noise Map to `state = 'off'`.
- **Proposed Fix:** Compute display maps on the Subject zone crop instead of disabling them.

#### [MISMATCH-4] Tooltip documents forced fallback to JPEG on missing noise model
- **Location:** [viewer/index.html:11324](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L11324)
- **Evidence:** *"A frame with no noise model has no RAW Detail, and the Fusion Score then falls back to the JPEG-only model."*
- **Proposed Fix:** Update tooltip text to reflect that missing noise uses the ISO slope fallback and feature medians.

---

### 4.3 Drifts (Departures from user directives or statistical design)

#### [DRIFT-1] Hard failure on noise slope in `field/rawgate.py:600-604`
- **Location:** [rawgate.py:600-604](file:///home/yaro/personal-repos/r52-viewer/magpie/field/rawgate.py#L600-L604)
- **Evidence:** `if not math.isfinite(a): return None, 'no noise slope for this frame...'`. Drops all RAW features when $a$ cannot be resolved, directly conflicting with User Directive 1.
- **Proposed Fix:** Implement camera ISO slope fallback ($a = k \times \text{ISO}$) in Step 4 so $a$ is always finite.

#### [DRIFT-2] Discarding calibrated medians in favor of J5 fallback
- **Location:** [merged.py:353](file:///home/yaro/personal-repos/r52-viewer/magpie/field/merged.py#L353)
- **Evidence:** The logistic model was explicitly fitted with feature medians so partial features could be scored. Abandoning the model for J5 degrades score accuracy.
- **Proposed Fix:** Allow `MAIN` model to score with available features and medians when `rb_sn` is present.

#### [DRIFT-3] Multi-AF handled as post-hoc dataframe mutation instead of native zone
- **Location:** [af_viewer.py:4034-4113](file:///home/yaro/personal-repos/r52-viewer/magpie/af_viewer.py#L4034-L4113)
- **Evidence:** `zone_rows` mutates the dataframe after `B.analyse`, leaving single-AF frames with subjects on an entirely different code path.
- **Proposed Fix:** Unify zone evaluation in `Store.score` so any zone (AF box, clustered AF zone, or Subject zone) follows identical processing.

---

### 4.4 Technical Debt

#### [DEBT-1] `libview.af_box` raises `Unavailable` on multi-point frames
- **Location:** [libview.py:107-128](file:///home/yaro/personal-repos/r52-viewer/magpie/field/libview.py#L107-L128)
- **Evidence:** Does not support returning the zone box for non-scattered multi-point frames.
- **Proposed Fix:** Support returning `points_box(row)` when clustered.

#### [DEBT-2] Duplicated input extraction functions
- **Location:** `inputs()` and `zone_inputs()` in `librows.py:109-135` vs `merged_inputs()` in `rawgate.py:637`.
- **Evidence:** Redundant and slightly divergent extraction logic across files.
- **Proposed Fix:** Consolidate into a single canonical `extract_fusion_inputs(row)` function in `field/merged.py`.

#### [DEBT-3] Absence of explicit scattered point detection logic
- **Location:** [fastframe.py:88-105](file:///home/yaro/personal-repos/r52-viewer/magpie/field/fastframe.py#L88-L105)
- **Evidence:** No metric exists to compute AF point dispersion or density.
- **Proposed Fix:** Add `classify_af_points(boxes, focus_pts, W, H)` in `field/fastframe.py`.

---

## 5. Architectural Roadmap for Sparrow

To untangle these chains cleanly without breaking runtime isolation (`tools/check_imports.py` OK, no scipy/scikit-learn):

```
                       ┌───────────────────────────────────────────────┐
                       │              fastframe._use_box               │
                       │    Classify AF points: Single / Clustered     │
                       │           vs Scattered Points                 │
                       └───────────────────────┬───────────────────────┘
                                               │
                         ┌─────────────────────┴─────────────────────┐
                         ▼                                           ▼
             [Clustered AF Zone / Single]                    [Scattered Points]
                         │                                           │
                         ▼                                           ▼
             ┌───────────────────────┐                  ┌─────────────────────────┐
             │   boxbackend.analyse  │                  │ Show Default Prompt:    │
             │  (Decodes RAW Box &   │                  │ "Points scattered;      │
             │   Frame Noise Band)   │                  │  run Subject Detect (T)"│
             └───────────┬───────────┘                  └────────────┬────────────┘
                         │                                           │
                         ▼                                           ▼ (User selects T)
             ┌───────────────────────┐                  ┌─────────────────────────┐
             │   track.measure_zone  │◄─────────────────┤   Subject Fusion Zone   │
             │ (Resolves a via pool  │                  │   (Single or Multi-AF)  │
             │   or ISO fallback)    │                  └─────────────────────────┘
             └───────────┬───────────┘
                         │
                         ▼
             ┌────────────────────────────────────────────────────────┐
             │                   field/merged.py                      │
             │ J5 Fallback ONLY if no RAW Box / decode failed         │
             │ Otherwise: MAIN model (missing features take median)   │
             │ Burst Registration & Band Ladder active on all zones   │
             └────────────────────────────────────────────────────────┘
```

### Phase 1: Point Dispersion & First-Pass RAW Analysis
1. In `field/fastframe.py`, implement `is_scattered_af(boxes, focus_pts, W, H)`.
   - Compute bounding box and pairwise point distances.
   - If points are compact (e.g. span $\le 3.5\times$ point size), mark `af_mode = 'zone'`, set `mbox`.
   - If points are scattered, mark `af_mode = 'multi'`, `mbox = None`, `zone_why = 'several AF points are scattered...'`.
2. In `field/boxbackend.py:186`, allow `rawgate.add_to_row` to run when `row.get('mbox')` is present (single or clustered zone).
3. In `field/rawgate.py:_box`, support `row.get('mbox')` as a valid window.

### Phase 2: Frame Noise Fallback & Strict J5 Gating
1. In `field/framenoise.py:resolve`, add Step 4 default ISO slope fallback:
   If folder has no Step 1 frames, use $a = \text{ISO} \times \text{DEFAULT\_SLOPE\_FACTOR}$ (e.g. $1.05 \times \text{ISO} / 1600$). $a$ is always finite for CR3.
2. In `field/rawgate.py:stored`, remove hard error return when $a$ is estimated; compute `lum_from_sums` with fallback $a$.
3. In `field/merged.py:which`, **delete lines 353–354**:
   `which()` returns `'J5'` **strictly when `noise_term(features)` is None** (non-CR3 or decode failure). Missing `lum_*` features automatically take training medians via `_z()`.

### Phase 3: Fix `measure_zone` Data Flow
1. In `field/track.py:measure_zone` / `measure`:
   - Resolve $a$ from the frame row, or zone estimate, or folder pool, or ISO fallback slope.
   - Set `r['raw_a_used'] = a` and `r['raw_step'] = step`.
   - Pass `rawf` directly from line 1998 to line 2007 so `merged_inputs` never re-evaluates `stored()` with incomplete keys.

### Phase 4: Enable Burst Algorithms & Display Maps on All Zones
1. In `field/regdetail.py`:
   - Enable `pass_jobs` and `register_frame` to center crops on Subject zone centers `(box_cx, box_cy)`.
2. In `af_viewer.py:6439` and `field/librows.py:435`:
   - Remove `burst_why = 'registration reads the AF box'`.
   - Retrieve registration entry for the active zone (`#x0,y0,x1,y1`) and compute Green Detail and Band Ladder.
3. In `af_viewer.py:6363-6364`:
   - Remove hard rejection of `greendetail` and `bandladder` in `get_libview_heat`.
4. In `af_viewer.py:6436` and `field/librows.py:582`:
   - Remove `maps_why = 'display map reads the AF box...'`; compute display maps on the active Subject zone.

---

## 6. Verification Plan

1. **Static Import Isolation**:
   Run `python3 tools/check_imports.py` after all changes. Must report 0 banned modules.
2. **Single-AF Bit-Identity**:
   Verify that for CR3 frames with single AF boxes and good noise slopes, `mg_p`, `mg_rank`, `gd_z`, and `bl_x` remain bit-identical.
3. **Scattered vs Clustered AF Test**:
   - Verify that scattered multi-AF frames display the standard error prompt asking user to run Subject Detect.
   - Verify that clustered multi-AF frames are automatically measured as AF zones with full RAW Box and RAW Detail.
4. **Subject Zone Scoring Test**:
   - Verify that selecting a subject (T) on multi-AF and single-AF frames computes valid `lum_r2post`, `lum_z2_log10`, `gd_z`, and `bl_x` without falling back to J5.
5. **Strict J5 Fallback Test**:
   - Verify that JPEG files or intentionally corrupted RAW files fall back to J5.
   - Verify that valid CR3 frames with low bins or high texture remain on `MAIN` model with `rb_sn` and feature medians.
