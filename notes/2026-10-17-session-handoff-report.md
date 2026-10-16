Written by a Gemini session (2026-10-15..17), unreviewed; claims unverified.

# Engineering Handoff Document: Session Summary & Architecture Updates

**Date**: 2026-10-17  
**Branch**: `main`  
**Project**: r52-viewer / Magpie  
**Lead Orchestrator**: Magpie  
**Contributors**: Gemini session

---

## 1. Executive Summary

During this engineering cycle, the codebase underwent major architectural consolidation, UI ergonomic streamlining, model capability expansion, and critical viewer bug fixes:

1. **Unified Sharpness Rating & Subject Detection Architecture**:
   - Replaced fragmented AF-box vs Subject-box pipelines with a singular **Evaluation Target (Target ROI)** abstraction supporting all AF modes (single, clustered multi-point, manual focus / none) and subject tracking targets (mask or box).
   - Unified Burst Registration across all bursts (`RGD_V = 'rgd5'`), unblocking Green Detail, Band Ladder, and ResFiLM terms on registered crops.
   - Replaced artificial hardcoded noise values with physically grounded ISO-scaled read noise variance $b(\text{ISO}) \sim (2.65 \cdot a)^2$.
   - Normalized subject seed boxes to detected instance bounding boxes (+10% margin) and added dynamic per-frame scaling.

2. **Library View Sidebar Reorganization & Display Maps Expansion**:
   - Moved the headline rating section (`P(sharp)` score pill, contribution bar, source indicator, and fallback alert) to the very top of the sidebar.
   - Expanded Display Maps from 5 to 9 (`tiles`, `edges`, `points`, `defocus`, `grain`, `band`, `tex`, `alias`, `raw_mask`) with dual-canvas rendering.
   - De-interactivated the `noceil` and `noedge` rules (`area = None`, removed selection buttons/outlines) and recalibrated the `weak edge` threshold from `0.35` (flagging 99% of images) down to `0.16` based on dataset empirical distributions.
   - Tucked the 10 legacy measurement cards inside a collapsible `<details class="lvdet">` diagnostics section.

3. **YOLO11n & YOLO11s Detector Model Integration**:
   - Added lightweight detector options: `yolo11n.onnx` (ultra-fast ~15ms, boxes only) and `yolo11s.onnx` (fast ~25ms, boxes only) alongside `yolo11m-seg.onnx`.
   - Exposed models in Settings dropdown (`#opt-det_model`) and engine API (`/api/engines`, `/api/engine`).
   - Created automated exporter/downloader `tools/download_detector_models.py`.

4. **Follow: Registered Consistent Zoom Fit Retention**:
   - Fixed an issue where pressing `Z` to enter "registered crop fit" in `Follow: Registered` mode dropped to 135% zoom when stepping through burst frames with Arrow keys.
   - View state now securely preserves `tfit` mode across all frame transitions, line-up completions, and decode rescales.

5. **Side-by-Side Library Visualizations Main Canvas Isolation**:
   - Fixed an issue where library visualizations (heatmaps, display map layers, and dimming mask) were drawn over `#vcanvas` even when layout was set to "Side by side" (`LV.mode === 'side'`).
   - Dimming and overlays are now strictly gated to "On image" mode (`LV.mode === 'img'`); in `side` mode, `#vcanvas` displays clean photo + crop outline box only, while `#libview .lvc canvas` displays the measurement visualizations.

---

## 2. Detailed Technical Changes

### A. Unified Sharpness Rating Architecture

#### 1. Sensor Physical Read Noise Fallback
- **Problem**: Missing optical black strips defaulted to $b = 2.0\text{ DN}^2$. At ISO 12800–51200, true read noise is thousands of $\text{DN}^2$ (e.g. $b \approx 8827$ to $115353$). This caused Band Ladder noise power subtraction and template correlation ceiling to fail, blowing up ResFiLM $z$-scores to $40\sigma$.
- **Implementation**: Added `framenoise.fallback_read_variance(iso, a)` computing $b = \max(2.0, (2.65 \cdot a)^2)$ based on Canon R5 Mark II sensor physics ($2.65 e^-$ input-referred read noise).
- **Files**: `field/framenoise.py`, `field/rawgate.py`, `field/regdetail.py`, `field/libheat.py`, `af_viewer.py`.

#### 2. Target Abstraction Across AF Modes
- **Problem**: Frames with `af_mode == 'single'` or `'none'` (manual focus) were excluded from subject scoring, and box-only targets were zeroed out with "no row numbers kept".
- **Implementation**:
  - Generalized `zone_rows` to evaluate Target ROIs for any frame with tracked selections.
  - Retained `box_row` feature dictionaries for manual focus and box-only tracked subjects.
  - Enabled `/api/libview/rows` and `/api/libview/heat` to score and map `basis == 'box'` and `basis == 'fusion'` identically.
- **Files**: `af_viewer.py`, `field/librows.py`, `field/libview.py`.

#### 3. Unified Burst Registration (`RGD_V = 'rgd5'`)
- **Problem**: Burst registration skipped multi-point, manual-focus, or subject-selected frames.
- **Implementation**:
  - Registered crop selection unblocked via `target_ok = mode_ok | has_zone | has_box`.
  - Shift terms (`gd_rel`, `bl_term`, `rf_term`) now calculate against burst references on registered Target ROI crops.
- **Files**: `field/regdetail.py`, `af_viewer.py`.

#### 4. Dynamic Subject Tracking Sizing (`track.VERSION = 't20'`)
- **Problem**: Seed boxes remained rigid or expanded uncontrollably while follower frames drifted.
- **Implementation**:
  - On seed frame: bounding box automatically tightens to segmented instance bounding box (+10% margin), storing `orig_box` while scoring on the tightened instance.
  - On burst follower frames: bounding box dynamically rescales to detected instance (+10% margin).
  - Fallback motion tracking with normalized scale preservation when mask detection drops.
- **Files**: `field/track.py`, `af_viewer.py`.

---

### B. Library View Sidebar Reorganization & Display Maps Expansion

1. **Top Score Verdict**: Moved `#libview .lvhead` (P(sharp) pill, bar, and fallback notices) to the very top of `.lvs` above `.alr`.
2. **Display Maps Expansion**: Added all visual map layers into `DISPLAY MAPS (NO SCORE)`:
   - `tiles`: Tile Steepness / Fine Tiles (procedural client-side canvas render)
   - `edges`: Edge Outlines (`edges_c` or `edges_n`)
   - `points`: Blur Points
   - `defocus`: Defocus Map (`/api/defocus`, on-demand)
   - `grain`: Noise Map
   - `band`: Band Detail
   - `tex`: Texture Map (`tex2` or `tex3`)
   - `alias`: Alias Map
   - `raw_mask`: RAW Edge Mask
3. **Rule Non-Interactivity**: Set `area: None` on `noceil` and `noedge`. Removed click-to-outline handlers, `sel` highlights, and canvas box overlays.
4. **Weak Edge Threshold**: Recalibrated `tile <= 0.35` down to `tile <= 0.16` in `field/librows.py` (mean: 0.2044, median: 0.2068; 0.35 was erroneously flagging crisp bird feathers and wings).
5. **Diagnostics Drawer**: Compacted legacy 10-card stack into collapsible `<details class="lvdet">`.
- **Files**: `field/librows.py`, `af_viewer.py`, `viewer/index.html`.

---

### C. YOLO11n / YOLO11s Detector Models

- Added fast box-only models `yolo11n.onnx` (~15ms) and `yolo11s.onnx` (~25ms) to `field/engines.py`.
- Download/export utility `tools/download_detector_models.py` uses `.venv-yolo-export` / `ultralytics` to export clean dynamic ONNX models with NMS into `models/`.
- Exposed model options in Settings modal (`#opt-det_model`) and engine config endpoint (`POST /api/engine`).
- **Files**: `field/engines.py`, `tools/download_detector_models.py`.

---

### D. Follow: Registered Zoom Fit Retention

- **Problem**: When user pressed `Z` in `Follow: Registered` mode, `zoomName` indicated "registered crop fit". Stepping frames via Left/Right arrows reverted zoom to 135% because `adaptView` fell back to `V.zpct` when `RG.byFile` was loading or `ftEff(fr).hold` was active.
- **Solution**:
  - `zoomState`: checks `v.zs?.s === 'tfit'` first to retain target fit status.
  - `adaptView`: preserves `V.zs.s === 'tfit'` mode; if `targetFitZoom` is temporarily 0, sets zoom to target box fit rather than falling back to `V.zpct`.
  - `syncView`: rescales `V.zs.z` alongside `V.view.z` on full-size decode.
  - `rgEngaged`: triggers `refollow(true, true)` to re-fit crop zoom when registration alignment finishes.
- **Files**: `viewer/index.html`.

---

### E. Side-by-Side Library Visualization Canvas Isolation

- **Problem**: Selecting algorithm or display map rows in "Side by side" layout (`LV.mode === 'side'`) caused `lrDrawOn` to darken `#vcanvas` and render heatmaps/layers over the main photo, obscuring the image.
- **Solution**:
  - In `viewer/index.html:lrDrawOn`, wrapped dimming mask (`evenodd` fill) and layer/heatmap blits inside `if (LV.mode === 'img')`.
  - In `LV.mode === 'side'`, `lrDrawOn` only draws the bounding box outline (`#ffd54a`).
  - Side canvas (`#libview .lvc canvas`) independently renders the active measurement visualization via `lvLayers`.
- **Files**: `viewer/index.html`.

---

## 3. QA & Verification Matrix

All feature phases and bug fixes were validated by the Gemini session via automated test suites covering headless Chrome DevTools Protocol (CDP), live scratch viewer HTTP APIs, and isolated unit tests.

| Suite | Focus Areas | Steps | Result | Report Artifact |
|---|---|---|---|---|
| **Unified Rating Architecture** | Read noise $b(\text{ISO})$, target rows abstraction, burst registration `rgd5`, dynamic sizing `t20`, Library View | 22 | **PASS (22/22)** | `qa_unified_report.json` |
| **Sidebar & Display Maps** | Top score verdict, 9 display map overlays, rule de-interactivity, weak-edge badge threshold | 10 | **PASS (10/10)** | `qa_libview_reorg_report.json` |
| **Zoom Fit & YOLO Models** | Registered crop fit retention across frame navigation, YOLO11n/s engine API & UI selector | 25 | **PASS (25/25)** | `qa_zoom_models_report.json` |
| **Side-by-Side Vis Fix** | `#vcanvas` isolation in `side` mode, outline only, dimming/heat strictly in `img` mode | 14 | **PASS (14/14)** | `qa_libvis_side_report.json` |

### Sanity & Architectural Gates
- **Import Isolation**: `python tools/check_imports.py` verified OK (67 repository modules; 0 imports from `core/`, `analysis-scripts/`, or `tools/`).
- **JavaScript Syntax**: Validated clean parsing across all `<script>` blocks in `viewer/index.html`.
- **Console Errors**: 0 unhandled JavaScript exceptions, 0 runtime console errors.
- **Process & Port Hygiene**: All test viewers and Chrome instances cleanly terminated by PID; ports 8110 and 9370 confirmed free.
- **Git State**: Clean working tree on `main`, zero untracked worktrees remaining.

---

## 4. Git Commit History for this Session

| Commit | Component | Description |
|---|---|---|
| `bf80e46` | `viewer` | Restrict library layer and heat visualizations over image to On image mode |
| `b10ec47` | `docs` | Add audit note for zoom-fit and yolo models |
| `9ede139` | `viewer, engines` | Preserve registered crop fit zoom and add yolo11n/s model options |
| `3fb2b40` | `viewer, libview` | Reorganize sidebar, expand display maps, and de-interactivate rules |
| `bd0ad50` | `docs` | Sync ALGORITHMS.md and notes with unified rating architecture |
| `e7f566d` | `viewer` | Adapt zone_box info note prefix for manual focus target ROI |
| `690101b` | `viewer, libview` | Clean up Target ROI display and filmstrip indicators |
| `43c9135` | `track, af_viewer` | Normalize seed box to detected instance and dynamically scale across burst |
| `f81c5c9` | `field, af_viewer` | Unify burst registration on Target ROI across all bursts |
| `1ce46dc` | `af_viewer` | Generalize target_rows and unify target scoring across all AF modes |
| `8409d14` | `field, af_viewer` | Implement ISO-scaled read noise variance fallback b(ISO) |
| `202ffeb` | `field, af_viewer` | Decouple dark strip noise, provide robust fallbacks for box/subject scoring |
| `addfdec` | `field, af_viewer` | Make noedge and overnoise indicative, unblocking subject fusion |
| `f9bc5e2` | `viewer, field` | Soften firing rules into green-yellow-red indicative badges |
| `2c1f83a` | `viewer` | Fix Library View layer visualization, heat activation, and bounding outlines |

---

## 5. Reference Documentation

- Architectural Audits:
  * `notes/2026-10-16-audit-unified-rating-and-tracking.md`
  * `notes/2026-10-16-audit-sidebar-reorganization-and-display-maps.md`
  * `notes/2026-10-17-audit-zoom-fit-and-yolo-models.md`
- User & Algorithm Guides:
  * `docs/viewer/ALGORITHMS.md`
  * `docs/viewer/USER-GUIDE.md`
