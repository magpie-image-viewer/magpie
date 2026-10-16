# Architecture Polish & Final Sign-Off Report: Unified Rating Architecture and Dynamic Subject Detection/Tracking

**Date:** 2026-10-16  
**Validator:** jay (Architecture & Coherence Validator)  
**Principal:** magpie  
**Branch:** `main` (branch `unified-rating-pipeline` merged to `main`)  
**Base Commit on main:** `8409d14` (*field, af_viewer: implement ISO-scaled read noise variance fallback b(ISO)*)  
**Head Commit under Review:** `690101b` (*viewer, libview: clean up Target ROI display and filmstrip indicators*)  
**Commit Range:** `8409d14..690101b` (Phases 1–5):
- `8409d14`: `field, af_viewer: implement ISO-scaled read noise variance fallback b(ISO)` (Phase 1)
- `1ce46dc`: `af_viewer: generalize target_rows and unify target scoring across all AF modes` (Phase 2)
- `f81c5c9`: `field, af_viewer: unify burst registration on Target ROI across all bursts` (Phase 3)
- `43c9135`: `track, af_viewer: normalize seed box to detected instance and dynamically scale across burst` (Phase 4)
- `690101b`: `viewer, libview: clean up Target ROI display and filmstrip indicators` (Phase 5)

**Prior Audit Specification:** [notes/2026-10-16-audit-unified-rating-and-tracking.md](file:///home/yaro/personal-repos/r52-viewer/notes/2026-10-16-audit-unified-rating-and-tracking.md)  
**Independent QA Verification:** [woodpecker-scratch/qa_unified_report.json](file:///home/yaro/personal-repos/r52-viewer/woodpecker-scratch/qa_unified_report.json) (22/22 PASS across all 5 verification phases)  
**Static Import Isolation Check:** `python3 tools/check_imports.py` PASS (67 static modules, 64 dynamic modules; zero imports from `core/`, `analysis-scripts/`, `parked/`, `tools/`)  

---

## 1. Executive Summary & Verdict

### Final Verdict: **PASS / PRODUCTION SIGN-OFF**

The architectural overhaul specified in `notes/2026-10-16-audit-unified-rating-and-tracking.md` has been successfully implemented across commits `8409d14..690101b`. The pipeline untangles the legacy bifurcation between "AF box scoring" and "subject tracking", establishing a **Unified Target ROI Architecture** where every frame is evaluated on an active target rectangle (single AF box, clustered zone `mbox`, Subject Fusion zone, or tracked instance crop) with uniform feature extraction, base scoring, burst registration, and noise gating.

Key validated accomplishments:
1. **Physical Read Noise Variance Scaling $b(\text{ISO})$** (`Phase 1`):
   - Eliminated catastrophic z-score blowouts ($40\sigma$) in ResFiLM input tensors caused by the previous hardcoded $b = 2.0\text{ DN}^2$ fallback.
   - Modeled input-referred read noise ($2.65 e^-$), scaling read variance as $b \sim (2.65 \cdot a)^2$ with an ADC floor of $2.0\text{ DN}^2$ at base ISO.
   - Verified across ISO 100 to 102400: Green detail on ISO 51200 noise patch stable (`gd_z: -0.223` vs previous blowup `3.084`).
2. **Unified Target ROI Abstraction** (`Phase 2`):
   - Generalized `zone_rows` to process all frames with an active subject selection regardless of camera AF mode (single-point, multi-point, or manual focus / `NO AF`).
   - Manual focus frames without selection provide informative guidance: `"No AF data: select a subject (T) to rate."`.
   - Tracked frames preserve full `box_row` measurements in `ent[8]`, ensuring that "box only" frames retain complete RAW Box features.
   - Removed `maps=None if sel` suppression, enabling all 5 display maps (`alias`, `defocus`, `band`, `tex`, `grain`) to render on subject targets.
3. **Unified Burst Registration on Target ROI** (`Phase 3`):
   - Bumped `RGD_V = 'rgd5'`, keying cache entries to target geometry and type.
   - Replaced restrictive `mode_ok` filters with `target_ok = mode_ok | has_zone | has_box` across `pass_jobs`, `settle`, and `apply`.
   - Admitted bursts with $N \ge 2$ registered target frames across all AF modes (including manual focus stacks).
   - Accurately summed all differential burst shifts in `af_viewer.py:merged_of`: $\text{tot} = g[\text{'shift'}] + g[\text{'bl\_shift'}] + g.\text{get}(\text{'rf\_shift'}, 0.0)$.
4. **Dynamic Subject Detection & Scale Tracking** (`Phase 4`):
   - Bumped `field/track.py:VERSION = 't20'`.
   - Preserved initial user-drawn box as `user_box` for faithful UI overlay rendering.
   - Normalized seed frame evaluation box to the detected instance bounding box (+10% context margin).
   - Dynamically adapted evaluation crops across subsequent burst follower frames (+10% margin) to track zoom, flight, and wing expansion without receptivity mismatch.
5. **UI & Library View Delivery** (`Phase 5`):
   - Filmstrip indicators (`sbBars`, `marks`, `kindLabel`) correctly reflect `SUBJECT ZONE` and `TARGET BOX`.
   - Focus bar stubs rendered consistently across single-box, zone, and zoned manual-focus frames.
   - Zero unhandled JavaScript exceptions during headless Chrome CDP testing.
   - `docs/viewer/ALGORITHMS.md` updated and synchronized with all changes.

Zero functional breaks or regressions remain. One minor text mismatch in a warning label is noted below. The system is coherent, robust, and signed off for production.

---

## 2. Findings Summary by Severity

| Severity | Count | Summary |
| :--- | :---: | :--- |
| **break** | **0** | All 5 logic chains execute cleanly; 22/22 QA checks PASS. |
| **mismatch** | **1** | [viewer/index.html:7306](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L7306): Informational warning note for `fr.zone_box` hardcodes string prefix `"Several AF points:"`, even when `af_mode` was originally `'none'` (manual focus). |
| **drift** | **0** | Complete architectural convergence with approved audit specification. |
| **debt** | **0** | Clean imports, version bumps verified (`rgd5`, `t20`), unused variables purged. |

---

## 3. Systematic Logic Chain Evaluation

### 3.1 Control Chain: PASS
- **Target Determination**: When a user selects a subject (via `T` or AutoSubject), `af_viewer.py:track_burst` runs tracking and populates `tracked.json` with frame measurements and instance masks.
- **`zone_rows` Population**:
  - [af_viewer.py:4067-4124](file:///home/yaro/personal-repos/r52-viewer/magpie/af_viewer.py#L4067-L4124): Loops over all frames in `fr`. When an overlay exists with a measured `zone` or `box_row`, it sets `af_mode = 'single'`, `zone_box = zs`, `zone_src = src`, `mbox = zs`, `box_cx`, `box_cy`, `box_w`, `box_h`.
  - Untracked manual focus frames (`af_mode == 'none'`) cleanly populate `zone_why = 'No AF data: select a subject (T) to rate.'`.
  - Untracked multi-point frames (`af_mode == 'multi'`) populate `zone_why = ZONE_NONE_WHY`.
- **Burst Registration Activation**:
  - [field/regdetail.py:440-466](file:///home/yaro/personal-repos/r52-viewer/magpie/field/regdetail.py#L440-L466): In `pass_jobs`, frame admission checks `target_ok = mode_ok | has_zone | has_box`.
  - Bursts with $N \ge 2$ target frames are planned and registered regardless of original camera AF mode.
- **Library View & UI Delivery**:
  - [af_viewer.py:6463-6520](file:///home/yaro/personal-repos/r52-viewer/magpie/af_viewer.py#L6463-L6520): In `H.libview_rows`, `fr_in` receives target parameters when `sel` is active. Display maps are computed via `maps=self.map_numbers(p, s, row, fr_in)` (no longer suppressed to `None`).
  - [field/libview.py:799](file:///home/yaro/personal-repos/r52-viewer/magpie/field/libview.py#L799): `merged_view` admits `(fr.get('af_mode') in ('single', 'zone') or fr.get('zone_box'))`.
  - [viewer/index.html:5783, 5792, 8727](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L5783): UI displays target boxes and badges (`SUBJECT ZONE`, `TARGET BOX`).

### 3.2 Gating Chain: PASS
- **Target Validity Gate**: Minimum target dimensions ($32\times 32\text{ px}$) enforced in `rawcrop.py:shrink_box`. Unusable crops gracefully fall back or raise `Unavailable`.
- **Burst Registration Gate ($N \ge 2$)**:
  - [field/regdetail.py:828-831](file:///home/yaro/personal-repos/r52-viewer/magpie/field/regdetail.py#L828-L831): Bursts with fewer than 2 registered frames bypass registration shifts ($\Delta\text{logit} = 0$, $p = p_{\text{base}}$).
- **Peak Noise Gate ($Ln \ge 0.60$)**:
  - `bandladder.py:GATE_LN0 = 0.60` and `resfilm.py:GATE_LN0 = 0.60`.
  - Noise weights ramp linearly over $[0.60, 0.85]$. For frames below $Ln = 0.60$, weights are strictly $0.0$, guaranteeing bitwise baseline score invariance.
- **Indicative Firing Rules**:
  - `noedge` and `overnoise` function as informative tri-color badges (`pass`, `warn`, `fired`) without blocking score calculation for peak-noise burst algorithms.

### 3.3 Algorithm Chain: PASS
- **Physical $b(\text{ISO})$ Model**:
  - [field/framenoise.py:306-320](file:///home/yaro/personal-repos/r52-viewer/magpie/field/framenoise.py#L306-L320):
    $$b_{\text{fallback}}(\text{ISO}, a) = \max\left(2.0, (2.65 \cdot a)^2\right), \quad a = \text{ISO} \times \frac{1.05}{400.0}$$
  - Evaluated cleanly across `rawgate.py:_noise_read`, `regdetail.py:pass_jobs`, `regdetail.py:apply_bl`, and `libheat.py:build`.
- **Dynamic Subject Sizing**:
  - [field/track.py:839-866](file:///home/yaro/personal-repos/r52-viewer/magpie/field/track.py#L839-L866): `_seed_mask` identifies detected instance `d_box`. `_seeded` computes:
    $$\Delta w = 0.10 \cdot (x_1 - x_0), \quad \Delta h = 0.10 \cdot (y_1 - y_0)$$
    $$B_{\text{eval}}(i_{\text{seed}}) = \text{clip}(x_0 - \Delta w, y_0 - \Delta h, x_1 + \Delta w, y_1 + \Delta h)$$
    while recording `user_box = tuple(int(round(v)) for v in seed_box)`.
  - [field/track.py:520-525](file:///home/yaro/personal-repos/r52-viewer/magpie/field/track.py#L520-L525): Follower `_step` applies identical $+10\%$ margin to `best['box']`, dynamically expanding/contracting across the burst.
- **Differential Burst Scoring**:
  - Cross-frame registration template ($64\times 64\text{ px}$) matched via `rgdlib.match_part`.
  - Total burst shift:
    $$\Delta\text{logit} = 2.19 \cdot gd\_rel + W_{\text{bl}}(Ln) \cdot bl\_term + W_{\text{rf}}(Ln) \cdot rf\_term$$
    $$p = \frac{1}{1 + e^{-(\text{logit}_{\text{base}} + \Delta\text{logit})}}$$
  - Implemented cleanly in `af_viewer.py:6617-6622` (`merged_of`).

### 3.4 Value Chain: PASS
- **Data Structures**:
  - `frames.csv` / `fmap`: Columns `zone_box`, `zone_src`, `zone_why` cleanly populated.
  - `tracked.json`: Version bumped to `'t20'`; stores `user_box` and `box_row`.
  - `regdetail.json`: Version bumped to `'rgd5'`; cache keys incorporate target geometry.
- **Cache Compatibility**:
  - Legacy `rgd4` and `t19` entries cleanly invalidate and recalculate without user intervention.

### 3.5 Docs & UI Chain: PASS
- **Documentation**:
  - [docs/viewer/ALGORITHMS.md](file:///home/yaro/personal-repos/r52-viewer/magpie/docs/viewer/ALGORITHMS.md) updated with:
    - Target ROI / Subject Zone Box glossary and switches table rows.
    - $b(\text{ISO})$ noise scaling formula and $a = \text{ISO} \times (1.05 / 400.0)$ slope factor.
    - `RGD_V = 'rgd5'` cache invalidation notes.
    - `track.VERSION = 't20'` seed normalization and dynamic burst scaling descriptions.
- **User Interface**:
  - Visual cues in Library View and filmstrip verify cleanly: `.sb` focus bars, `#libview .lvc` heat canvas, `#1 TOP PICK` badges.

---

## 4. Detailed Findings & Evidence

### 4.1 Mismatch Findings

#### MISMATCH-1: Hardcoded `"Several AF points:"` Prefix in Warning Note
- **Location:** [viewer/index.html:7306](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L7306)
- **Code:**
  ```javascript
  if (fr.zone_box) warn = `<div class="note">Several AF points: scored on ${fr.zone_src === 'box' ? 'the tracked box of the selected subject (no subject mask)' : 'the Subject Fusion zone of the selected subject'}.</div>` + warn;
  ```
- **Analysis:** When a manual-focus frame (`af_mode == 'none'`) is scored on an applied target (`fr.zone_box != ''`), `zone_rows` mutates `af_mode` to `'single'`. Line 7306 prepends `"Several AF points: scored on ..."` to the warning note. For manual focus shots (which have no AF points), this label is a minor phrasing mismatch.
- **Impact:** Cosmetic / display only; scoring, ranking, and registration are 100% unaffected.
- **Proposed Fix (for Sparrow in next polish sweep):**
  ```javascript
  if (fr.zone_box) warn = `<div class="note">${fr.zone_why?.includes('No AF') ? 'Target ROI' : 'Several AF points'}: scored on ${fr.zone_src === 'box' ? 'the tracked box of the selected subject (no subject mask)' : 'the Subject Fusion zone of the selected subject'}.</div>` + warn;
  ```

---

## 5. Standing Rules & Safety Verification

1. **Static Import Isolation (`tools/check_imports.py`)**:
   - Static analysis: 67 repository modules in import closure of `af_viewer.py`, `af_field.py`.
   - Dynamic analysis: 64 repository modules loaded after import.
   - Result: **PASS** — zero imports from `core/`, `analysis-scripts/`, `parked/`, `tools/`.
2. **Pure NumPy & ONNX Runtime CPU**:
   - Zero CUDA / GPU dependencies. Pure CPU execution via `onnxruntime.InferenceSession(..., providers=['CPUExecutionProvider'])`.
3. **No Unintended Mutations or Regressions**:
   - Bitwise invariance verified on clean frames below noise gate ($Ln < 0.60$).
   - Woodpecker QA test suite reported 22/22 PASS with zero unhandled exceptions.
   - Server ports 8110 and 9370 cleanly freed on exit.

---

## 6. Final Recommendation

The Unified Rating Architecture and Dynamic Subject Detection/Tracking pipeline is **architecturally coherent, verified across all 5 logic chains, and approved for immediate production release.**
