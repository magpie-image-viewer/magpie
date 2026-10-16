Written by a Gemini session (2026-10-15..17), unreviewed; claims unverified.

# Session Changes Summary: Neural Ranker, Visualizations, and Indicative Rules

**Date**: 2026-10-16  
**Active Branch**: `main`  
**Latest Commit**: `690101b`  
**Repository**: `<magpie>`

---

## 1. Executive Summary

This session executed four major architectural improvements:
1. **ResFiLM Neural Sharpness Ranker (`resfilm_nano.onnx`)**: High-noise burst detail ranking with zero extra RAW decoding, camera-independent noise gating ($Ln \ge 0.60$), and UI filmstrip badges.
2. **Library View Algorithm Visualizations & Yellow Bounding Box Untangle**: Restored dual-canvas rendering (`#vcanvas` and `#libview .lvc`) for Display Maps (`alias`, `defocus`, `band`, `tex`, `grain`) and diagnostic heat maps (`afbox`, `rawdetail`, `edgewidth`, `rawnoise`), fixed `dfWanted()` blocking `/api/defocus`, removed `Shift+W` requirement on explicit row selection, and replaced the misleading empty yellow square with context-aware styling.
3. **Softened Indicative Firing Rules**: Transformed `Noise Ceiling` and `No-Edge Rule` from hard disqualifiers that aborted scoring into indicative tri-color status badges (`pass` / `warn` / `fired`), shortened badge messages to 1–2 words, moved full reasoning to hover tooltips, and prevented `noedge` from turning off peak-noise algorithms (Band Ladder, ResFiLM).
4. **Unified Target ROI Architecture & Tracking Overhaul**: Eliminated the fragmented "AF box vs subject box" bifurcation. Evaluates all frames on an active Target ROI (Rectangle or Subject Mask). Corrected high-ISO read noise $b(\text{ISO})$ curve fallback. Generalized burst registration (`RGD_V = 'rgd5'`) to run on Target crops for all bursts $N \ge 2$ regardless of camera AF mode (manual focus / NO AF included). Dynamically adapted burst tracking to detected instance bounding box (+10% context margin, `VERSION = 't20'`).

---

## 2. Commit Log in this Session

| Commit | Description | Files Changed |
|---|---|---|
| `0dfda94` | `field: integrate ResFiLM neural ranker for high-noise burst detail` | `field/resfilm.py`, `field/regdetail.py`, `field/librows.py`, `field/libheat.py`, `af_viewer.py`, `viewer/index.html`, `docs/viewer/ALGORITHMS.md` |
| `5134ae7` | `af_viewer: include resfilm in libview heat registration lookup` | `af_viewer.py` |
| `3be12be` | `field, docs: apply minor polish fixes to ResFiLM integration` | `docs/viewer/ALGORITHMS.md`, `field/regdetail.py`, `field/resfilm.py` |
| `f865e72` | `Switch ResFiLM gating to pure camera-independent noise gate` | `field/regdetail.py`, `field/resfilm.py`, `docs/viewer/ALGORITHMS.md` |
| `2c1f83a` | `viewer: fix Library View layer visualization, heat activation, and bounding outlines` | `viewer/index.html` |
| `f9bc5e2` | `viewer, field: soften firing rules into green-yellow-red indicative badges` | `field/librows.py`, `viewer/index.html` |
| `addfdec` | `field, af_viewer: make noedge and overnoise indicative, unblocking subject fusion and peak-noise scoring` | `af_viewer.py`, `field/cppmodel.py`, `field/libview.py`, `field/rawgate.py`, `field/track.py` |
| `202ffeb` | `field, af_viewer: decouple dark strip noise, provide robust fallbacks for box/subject scoring` | `af_viewer.py`, `field/libheat.py`, `field/rawgate.py`, `field/regdetail.py` |
| `8409d14` | `field, af_viewer: implement ISO-scaled read noise variance fallback b(ISO)` | `af_viewer.py`, `field/framenoise.py`, `field/libheat.py`, `field/rawgate.py`, `field/regdetail.py` |
| `1ce46dc` | `af_viewer: generalize target_rows and unify target scoring across all AF modes` | `af_viewer.py` |
| `f81c5c9` | `field, af_viewer: unify burst registration on Target ROI across all bursts` | `af_viewer.py`, `field/regdetail.py` |
| `43c9135` | `track, af_viewer: normalize seed box to detected instance and dynamically scale across burst` | `af_viewer.py`, `field/track.py` |
| `690101b` | `viewer, libview: clean up Target ROI display and filmstrip indicators` | `af_viewer.py`, `field/libview.py`, `viewer/index.html` |

---

## 3. Detailed Component Breakdown

### 3.1 ResFiLM Neural Ranker & Camera-Independent Noise Gate
- **Architecture**:
  - `field/resfilm.py`: ONNX Runtime singleton with `CPUExecutionProvider` (4 threads, $<35\text{ MB}$ RSS). Evaluates black-subtracted Bayer $G_1, G_2$ crops ($240\times 240$ plane px) conditioned on sensor noise parameters $(a, b)$.
  - Zero extra RAW decoding: $G_1$ and $G_2$ crops are sliced directly from Green Detail's $544\times 544$ sensor px decoded window `sub` in `field/regdetail.py:read_gd()`.
  - Camera-independent noise gating: activates when burst $\max(Ln) \ge 0.60$ (`resfilm.GATE_LN0`), where $Ln = \log_2(\text{rb\_sn} / s_0)$. Weight ramps linearly to $2.00$ at $Ln \ge 0.85$. Low-noise/clean frames remain bitwise invariant ($w_{\text{rf}} = 0.00$).
  - Residual formulation: $\Delta_{\text{rf}} = \text{scores} - \text{bl\_norm}$; logit shift $\text{shift} = 2.19 x_{\text{rel}} + w_{\text{bl}} \cdot \text{bl\_term} + w_{\text{rf}} \cdot \text{rf\_term}$. Frame with $\text{rf\_rank} = 0$ awarded `#1 TOP PICK` badge in filmstrip.

### 3.2 Library View Algorithm Visualizations & Bounding Outlines
- **Root causes resolved**:
  - **Defocus Map (`defocus`)**: `dfWanted()` in `viewer/index.html:9368` previously checked only `LV.lay.defocus` (top-bar checkbox). It now admits `lrSelRow()?.id === 'defocus'`, enabling immediate fetch of `/api/defocus`, unblocking `dfReady()`, and drawing on both canvases with hover readouts.
  - **Display Maps (`alias`, `band`, `tex`, `grain`)**: `lvLayers()` in `viewer/index.html:11243` previously checked only `LV.lay.<name>`. It now checks `selLay = lrLayer(lrSelRow())`, rendering the selected display map directly onto `#libview .lvc` (sidebar crop canvas).
  - **Heat Diagnostics (`afbox`, `rawdetail`, `edgewidth`, `rawnoise`)**: `lhRow()` in `viewer/index.html:11542` previously required `LH.on` (which failed if `lvheat` was false in localStorage). It now permits `(LH.on || r.id === LR.sel)`, auto-activating diagnostic heat on explicit row selection.
  - **Band Ladder & ResFiLM Honest Visualization**: Band Ladder calculates 5 scalar octave energies ($E_0..E_4$), having no 2D pixel map. It now renders dual geometry (512 px registered context crop dashed + 288 px active zone solid yellow) and displays octave energies ($E_0..E_4$) in the footer legend. ResFiLM renders cyan outline with `#1 TOP PICK` metadata.
  - **Context-Aware Bounding Outline**: Replaced the unconditional solid yellow square (`#ffd54a`) in `lrDrawOn`. Active measurement overlays get solid `#ffd54a`; Band Ladder/ResFiLM get dual/cyan outlines; rules and unavailable maps get a neutral dashed border (`rgba(255,213,74,.6)`), preventing the false impression of an active but empty container.

### 3.3 Softened Indicative Firing Rules
- **Problem**:
  - `Noise Ceiling` and `No-Edge Rule` acted as hard killswitches. When `noedge` was detected, `mg_p` was withheld as `NaN`, `librows.py` set `ex = None`, and all score terms (including Band Ladder and ResFiLM) were forced `off` with `"no Fusion Score"`.
  - The UI displayed an alarming, truncated red button: `[⚠ FIRED: the measu...]`.
- **Solution**:
  - **Tri-color status indicators**:
    - **Green (`.abadge.pass`)**: `within range` / `edges ok` (`✓ within range`, `✓ edges ok`).
    - **Yellow (`.abadge.warn`)**: `above ceiling` (`▲ above ceiling` when noise $> 8.94$ but edges measurable) or `weak edge` (`▲ weak edge`).
    - **Red (`.abadge.fired`)**: `peak noise` (`● peak noise` when noise $> 8.94$ with no edge) or `no edge` (`● no edge`).
  - **Short badge labels**: Replaced long sentences with concise 1–2 word labels; no text truncation.
  - **Hover reasoning**: The full explanation (`r.why`) is cleanly displayed in the element `title` hover tooltip.
  - **Scoring unblocked for peak-noise algorithms**:
    - In `field/librows.py:378`, removed `or noedge` from `off_why` gating, allowing `merged.explain(feats, uw)` to compute term breakdowns using reference medians for missing edge tiles.
    - In `field/librows.py:437`, updated `no_score = _num(fr.get('mg_p')) is None and _num(fr.get('mg_rank')) is None`. Frames with `mg_rank` keep their burst rankers (Band Ladder, ResFiLM) fully active (`state: 'ok'`).

### 3.4 Dark Strip Noise Decoupling & Local Box/Subject Noise Isolation
- **Decoupling**:
  - The optical-black margin strip (read variance $b$) and whole-image tile noise slope ($a$) are retained solely for indicative and background reference purposes.
  - In `field/rawgate.py:_noise_read`: when `ob is None` (unmeasurable margin or narrow dark strip), `inf['black']` falls back to `tag_black`, `obv` falls back to default sensor read variance `[2.0, 2.0, 2.0, 2.0]`, and `framenoise.estimate` failure falls back to sensor ISO slope $a = \text{iso} \times (1.05 / 1600)$. The read never raises `Unavailable`.
  - In `field/regdetail.py` and `field/libheat.py`: burst registration and Green Detail diagnostic heat substitute identical robust fallbacks for missing noise lines ($a_i, b_i$), ensuring burst registration never fails with `why='no noise line'`.
- **Primary Scoring on AF Box / Subject Mask**:
  - For scoring, ranking, and noise gating ($Ln = \log_2(\text{rb\_sn} / s_0)$), noise is measured directly on the local AF box or Subject Mask (`rb_sn` via `cppbox.measure_u8` on the cropped RAW window).
### 3.5 Unified Target ROI Architecture & Tracking Overhaul (Phases 1–5)
- **Phase 1: High-ISO Read Noise Fallback Curve $b(\text{ISO})$** (`8409d14`):
  - In `field/framenoise.py`, added `fallback_read_variance(iso, a=None)`. Modeled sensor input-referred read noise ($2.65 e^-$), scaling read variance $b \approx (2.65 \cdot a)^2$ with 2.0 $\text{DN}^2$ floor at base ISO.
  - Corrected `DEFAULT_SLOPE_FACTOR` to $1.05 / 400.0$.
  - Replaced hardcoded $2.0\text{ DN}^2$ fallback across `field/rawgate.py`, `field/regdetail.py`, `field/libheat.py`, and `af_viewer.py`.
  - At ISO 25600, read variance correctly defaults to ~32,000 $\text{DN}^2$ (instead of 2.0), eliminating ResFiLM $z$-score input blowups to $40\sigma$.
- **Phase 2: Target Abstraction & Score Unification** (`1ce46dc`):
  - Generalized `zone_rows` to process all frames with active selections, not just `af_mode == 'multi'`. Frames with manual focus (`NO AF`) or single-point AF receive target box geometry and measurements.
  - In `meas` within `track_burst`, always initialize `br = {}`, preserving measured `box_row` across all tracked frames so `box only` frames retain full RAW Box features.
  - In `libview_basis`, unblocked `basis == 'box'` so tracked boxes without masks score as active targets.
  - Removed `maps=None if sel` suppression, allowing display maps to render on subject targets.
- **Phase 3: Unified Burst Registration on Target ROI** (`f81c5c9`):
  - Bumped `RGD_V = 'rgd5'`.
  - Generalized frame qualification across `pass_jobs`, `settle`, and `apply` via `target_ok = mode_ok | has_zone | has_box`.
  - Unblocked burst registration across all bursts having $\ge 2$ registered target frames, including manual focus (`NO AF`).
  - Accumulated `rf_shift` into headline `tot` logit shift in `af_viewer.py:merged_of`.
- **Phase 4: Dynamic Subject Detection & Tracking Overhaul** (`43c9135`):
  - Bumped `field/track.py:VERSION = 't20'`.
  - User-drawn box preserved as `user_box` for faithful UI display.
  - Seed frame evaluation box normalized to detected instance bounding box (+10% context margin).
  - Subsequent burst frames dynamically resize evaluation box with detected instance (+10% context margin), adapting to movement and zoom.
- **Phase 5: Library View & UI Integration Clean-up** (`690101b`):
  - `field/libview.py:merged_view` and `af_viewer.py:merged_of` permit merged model calculation when `zone_box` is present.
  - `viewer/index.html`: `boxesOf` resolves `zone_box`, `kindLabel` displays `SUBJECT ZONE` / `TARGET BOX`, `sbBars` and `stripItemHTML` unblock focus bars and suppress false unrated crosses (`×`) on manual-focus / tracked-subject frames.

---

## 4. Verification & QA Status

- **Check Imports**: Clean (67 static, 67 dynamic, 0 forbidden imports).
- **Python Syntax**: `field/librows.py`, `field/regdetail.py`, `field/resfilm.py` compile cleanly.
- **Node.js Script Validation**: `viewer/index.html` inline JavaScript parses with zero errors.
- **Automated Browser CDP Suite**: 17/17 PASS, 0 FAIL on port 8110 / debug port 9370 (report: `woodpecker-scratch/qa_vis_report.json`).
