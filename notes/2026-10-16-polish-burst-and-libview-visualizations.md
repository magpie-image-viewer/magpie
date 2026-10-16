# Architecture Polish Report: Burst AF Box Parsing & Library View Visualizations

**Date:** 2026-10-16  
**Validator:** jay (Architecture & Coherence Validator)  
**Principal:** magpie  
**Branch:** `fix-burst-libview`  
**Worktree:** `/home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview`  
**Base Commit on main:** `a987ab8` (*Propagate zone AF mode through burst, viewer, and library models*)  
**Commits Under Review:**  
- `cd342c5`: Fix burst AF box parsing and enable library view algorithm visualizations  
- `4cc5360`: Fetch diagnostic heat maps and display legend for off algorithm rows  
**Independent QA Verification:** `woodpecker-scratch/final_qa_report.json` (PASS across all 5 verification phases).  
**Static Import Isolation Check:** `python3 tools/check_imports.py` PASS (66 static modules, 63 dynamic modules; zero imports from `core/`, `analysis-scripts/`, `parked/`, `tools/`).  

---

## 1. Executive Summary & Verdict

### Final Merge Verdict: **PASS / SIGN-OFF FOR MERGE**

Following the architectural audit of base commit `a987ab8` documented in `notes/2026-10-16-audit-burst-and-libview-visualizations.md` (which identified 7 Breaks, 2 Mismatches, 1 Drift, and 1 Debt spanning burst freeze detection crashes and disabled Library View algorithm visualizations), Sparrow implemented targeted fixes in commits `cd342c5` and `4cc5360`.

A comprehensive end-to-end re-evaluation confirms that:
1. All findings from `notes/2026-10-16-audit-burst-and-libview-visualizations.md` are **100% RESOLVED**.
2. **Bug 1 (Burst AF Box Handling & `_outside_change` Crash)** is resolved across generator, parser, and metric layers:
   - `field/fastframe.py:306, 327` and `af_viewer.py:4496` emit strictly the active in-focus single box (`use`), eliminating the legacy emission of 1053 sensor points.
   - `field/burst.py:121-134` (`_boxes`) is hardened against malformed, trailing, and multi-token strings.
   - `field/burst.py:179-195` (`box_geometry`) correctly disambiguates multi-box single strings by falling back to `mbox`.
   - `field/burst.py:254-272` (`_outside_change`) parses boxes safely using `_boxes`, validates descriptor dimensions (`32 * 22 = 704`), masks out descriptor cells for all constituent boxes, and avoids bare `.split(',')`.
3. **Bug 2 (Library View Visualizations for Non-Display Algorithms)** is resolved across UI, server, and algorithm pipelines:
   - `viewer/index.html:11539` defaults `LH.on` to `true`, auto-activating algorithm heat maps immediately upon row selection.
   - `viewer/index.html:11252-11272` integrates `lhDraw(ctx, z)` directly into `#libview .lvc canvas` (`lvLayers`), providing seamless visualization in the 100% crop panel where user attention is centered.
   - `af_viewer.py:6369-6389` ensures sensor ISO slope fallback via `rawgate.noise_of()` for both candidate and reference burst frames, eliminating missing-noise aborts in `greendetail`.
   - `field/libheat.py:313-318`, `field/librows.py:483-484`, and `viewer/index.html:11625-11637` provide complete Band Ladder visualization: dual-rectangle overlay rendering the 288 px active zone within the 512 px registered context crop, alongside the 5-octave ladder energy breakdown ($E_0..E_4$) in the panel legend.
   - `viewer/index.html:11554` unblocks diagnostic heat fetching for algorithm rows whose score state is `'off'`, clearly communicating row state and diagnostic context in `lhLegend()`.
4. Independent runtime headless Chrome CDP validation conducted by Woodpecker confirmed zero JavaScript console exceptions, active default heat state, clean endpoint delivery across all 6 algorithm rows, and proper clean server shutdown.
5. Zero regressions, dead code, or architectural debts were introduced. The branch is coherent, robust, and recommended for immediate merge into `main`.

---

## 2. Re-Evaluation of Audit Findings

| Audit Issue ID | Category | Status | Verification & Evidence in `4cc5360` |
| :--- | :--- | :--- | :--- |
| **BUG1-BREAK-1** | `_outside_change` bare `split(',')` crash on semicolon strings | **RESOLVED** | [field/burst.py:264-271](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/field/burst.py#L264-L271): Uses `_boxes(r.get('af_boxes')) or _boxes(r.get('mbox'))`. Iterates over all parsed boxes to mask out cells. Validates descriptor shape (`len(A) == 32 * 22`). Tested with multi-box semicolon strings; returns finite change ratio without raising `ValueError`. |
| **BUG1-BREAK-2** | `fastframe.py:306` emitting all 1053 camera points on single-point AF | **RESOLVED** | [field/fastframe.py:306](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/field/fastframe.py#L306): Replaced `boxes` with `use`. When `mode == 'single'`, `len(use) == 1`. Emits exactly one box string. Verified by Woodpecker step `1b_fastframe_single_box`. |
| **BUG1-BREAK-3** | `fastframe.py:327` sampling top-left grid point `boxes[0]` instead of in-focus box | **RESOLVED** | [field/fastframe.py:327](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/field/fastframe.py#L327): Replaced `boxes[0]` with `use[0]`. Measures the actual in-focus box region rather than sensor coordinate (0, 0). |
| **BUG1-BREAK-4** | `af_viewer.py:4496` emitting all 1053 points in `pair_cands` | **RESOLVED** | [af_viewer.py:4496](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/af_viewer.py#L4496): Replaced `boxes` with `use`. Aligns pair candidates payload with `fastframe.py`. |
| **BUG1-DEBT-1** | `box_geometry` produces NaN when `af_boxes` has >1 box but `mbox` has 1 box | **RESOLVED** | [field/burst.py:182-183](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/field/burst.py#L182-L183): Evaluates `bs, bm = _boxes(s), _boxes(m)` and selects `bm` when `len(bs) != 1` and `len(bm) == 1`. |
| **BUG2-BREAK-1** | `LH.on` defaulting to `false`, rendering non-display algorithms invisible | **RESOLVED** | [viewer/index.html:11539](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/viewer/index.html#L11539): Changed to `const LH = { on: !!store.get('lvheat', true), c: new Map(), tok: 0 };`. Algorithms auto-visualize immediately on row selection. |
| **BUG2-BREAK-2** | Dual-canvas disconnect: `lhDraw` absent from `#libview .lvc canvas` | **RESOLVED** | [viewer/index.html:11252-11272](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/viewer/index.html#L11252-L11272): `lvLayers` renders `lhDraw` translated by `(-d.region.x0, -d.region.y0)`. Crop panel directly displays heat overlays. |
| **BUG2-BREAK-3** | `greendetail` failing due to missing `raw_a_used` fallback in `af_viewer.py` | **RESOLVED** | [af_viewer.py:6369-6388](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/af_viewer.py#L6369-L6388): Fallback to `rawgate.noise_of(row)` and `rawgate.noise_of(rr)` ensures finite positive noise slope. Verified by Woodpecker step `3c_api_libview_heat`. |
| **BUG2-BREAK-4** | `lhEnsure` aborting on `r.state === 'off'`, preventing diagnostic map display | **RESOLVED** | [viewer/index.html:11554](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/viewer/index.html#L11554): Removed `r.state === 'off'` guard. Diagnostic heat maps and Band Ladder outlines load and render even for un-scored rows. |
| **BUG2-MISMATCH-1**| Band Ladder hardcoded as "outline only, no heat" without ladder energies | **RESOLVED** | [field/libheat.py:313-318](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/field/libheat.py#L313-L318), [field/librows.py:483-484](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/field/librows.py#L483-L484): Returns octaves $E_0..E_4$ in `info` string. Front-end displays registered crop context and active zone outlines. |
| **BUG2-MISMATCH-2**| Legend footer missing for algorithm rows when Heat is disabled | **RESOLVED** | [viewer/index.html:11651-11665](file:///home/yaro/personal-repos/r52-viewer/sparrow-scratch/wt-burst-libview/viewer/index.html#L11651-L11665): Complete legend breakdown rendered whenever row is selected and heat is active. Renders note when row is off. |
| **BUG2-DRIFT-1** | User forced to discover Shift+W / toolbar button to see algorithm measurements | **RESOLVED** | Auto-activation on selection restores clean UX model: selection = visualization. Manual toggle (Shift+W) preserved for disabling overlays. |

---

## 3. Systematic Logic Chain Verification

### 3.1 Control Chain
- **Row Selection**: Clicking an algorithm row (`#libview .ar[data-lr]`) or navigating via Up / Down arrows (`lrKey`) calls `lrSelect(id)`. This updates `LR.sel`, fires `lhEnsure()`, updates the explanation panel via `lrPanelSwap()`, requests full-frame repaint via `render()`, and redraws the 100% crop canvas via `lvDraw()`.
- **Manual Heat Toggle**: Pressing Shift+W (`W: lhToggle`) or clicking the toolbar Heat button (`lvSet('heat')`) inverts `LH.on`, persists the preference to localStorage (`store.set('lvheat', LH.on)`), updates button state (`aria-pressed`), and triggers redraw. When off, the heat map unloads and reverts to boundary geometry; when re-enabled, it fetches or re-renders cached heat maps.
- **Blind Mode & Score Gating**: When scores are hidden (`h`), `scoresOn()` returns `false`, causing `lhRow()` to return `null`. Heat maps and score-bearing readouts are cleanly suppressed. Toggling scores back on immediately restores heat maps without requiring re-selection.

### 3.2 Gating Chain
- **AF Box Format Handling**: All coordinate strings formatted as `'x0,y0,x1,y1;...'` are parsed using the two-tier delimiter standard: semicolons separate boxes, commas separate coordinates. `field/burst.py:121-134` (`_boxes`) validates floating-point bounds and ignores malformed segments.
- **Single vs Zone vs Multi AF Gating**:
  - `single`: Exactly 1 bounding box emitted in `af_boxes`; `focus_pts` cleared.
  - `zone`: Bounding box of cluster emitted in `af_boxes`; individual active points preserved in `focus_pts`.
  - `multi`: Scattered points treated as non-box; `af_boxes` empty; `zone_why` set to `'scattered in-focus points'`.
- **Diagnostic Heat for Inactive Rows**: Rows with `state === 'off'` (e.g. Band Ladder below noise gate $L_n < 0.60$) are no longer blocked by `lhEnsure()`. Diagnostic heat maps are retrieved from `/api/libview/heat`, and `lhLegend()` displays the map while explicitly rendering `<div class="note">row is off: ${r.why}</div>`.

### 3.3 Algorithm Chain
- **C++ Sharplib Visualizations**:
  - `afbox` (Box Edges): `heatlib_box.edge_map` computes edge steepness per tile; qualified tiles render with blue-to-red color ramp; unqualified tiles render with grey outlines.
  - `rawdetail` (RAW Detail): `heatlib_box.detail_map` computes fine-band detail density per 32 px tile; rendered with bilinear smoothing.
  - `edgewidth` (RAW Edge Width): `heatlib_eg.heat_edge` computes edge dots colored by log2 width; unsolved blocks marked with grey rectangles.
  - `rawnoise` (RAW Noise): `heatlib_box.noise_map` computes flat blocks entering noise sigma; rendered with light-blue rectangles.
  - `greendetail` (Green Detail): `heatlib_eg.heat_green` computes delta against burst reference; rendered with green/red gain/loss tiles.
  - `bandladder` (Band Ladder): Returns octave energies $E_0..E_4$ from `reg['bl_e']`; renders active 288 px zone inside 512 px registered context crop.
- **Dual-Canvas Execution**:
  - Stage Canvas (`#vcanvas`): `lrDrawOn` renders `lhDraw(ctx, z)` in full-image pixel coordinates. For Band Ladder, clipping to the 288 px active zone is bypassed so the 512 px context crop renders fully.
  - Crop Canvas (`#libview .lvc canvas`): `lvLayers` applies `ctx.translate(-d.region.x0, -d.region.y0)` and executes `lhDraw(ctx, z)`, precisely aligning the algorithm heat maps with the 100% crop inspection view.

### 3.4 Value & Docs Chain
- **Import Isolation**: `tools/check_imports.py` ran cleanly: 66 static modules, 63 dynamic modules; zero imports from `core/`, `analysis-scripts/`, `parked/`, or `tools/`.
- **Documentation Alignment**: Verified against `docs/viewer/KEYS.md`, `docs/viewer/USER-GUIDE.md`, and `docs/viewer/ALGORITHMS.md`. Descriptions of Band Ladder ("outline only", dual crop context and octave ladder), Shift+W heat toggle, and diagnostic heat mapping match actual implementation.

---

## 4. Edge Cases, Regressions, and Code Quality

1. **Empty / Corrupted AF Box Strings**:
   Tested `_outside_change` and `box_geometry` against empty strings, single coordinates, malformed tokens (`bad;box`), and `NaN` values. All cases gracefully resolve without throwing exceptions, returning `np.nan` or empty lists.
2. **Missing Reference Frame in Green Detail**:
   When burst registration is missing a reference frame, `af_viewer.py` and `libheat.py` return `ok: false, why: 'the frame is not registered to its burst'`. `lhLegend()` displays the explanation gracefully in the panel footer.
3. **Band Ladder unclipping in `lrDrawOn`**:
   Bypassing `ctx.clip()` specifically for `lhRow().id === 'bandladder'` ensures the 512 px dashed white context crop is visible on the stage canvas without interfering with other algorithm heat maps that require clipping to the active box.
4. **Pre-existing Linter Status**:
   `git diff --check` reported zero whitespace errors or merge conflict markers. Python files compile cleanly (`py_compile`), and all embedded scripts in `viewer/index.html` pass Node.js syntax parsing.

---

## 5. Proposed Sign-Off & Merge Command

Branch `fix-burst-libview` (commit `4cc5360`) has satisfied all architectural coherence rules, logic chains, and QA tests.

Ready for fast-forward merge into `main`:
```bash
git checkout main
git merge --ff-only fix-burst-libview
```
