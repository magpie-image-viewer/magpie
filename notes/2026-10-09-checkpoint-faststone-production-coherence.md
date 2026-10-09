# Architectural Coherence & System Integrity Checkpoint: FastStone Production Integration

**Date**: 2026-10-09  
**Branch**: `feat-faststone-production`  
**Commit**: `e9cfcbf3b4af83f3b7b61cf4d6fe3ccdc161a53a`  
**Validator**: `jay` (Architecture & Coherence Validator)  
**Status**: Critical Coherence & Interaction Flaws Identified (5 Breaks, 4 Mismatches, 2 Drifts, 2 Debts)

---

## Executive Summary

Commit `e9cfcbf` merged the FastStone interaction model and UI architecture into production `magpie/viewer/index.html` and cleaned string references in `magpie/af_viewer.py`. While the visual components (Folder Stacks Mode A, Top HUD paired button groups, 3-line reduced EXIF, and Viewport DOM layering) are visually structured and the Python import closure remains strictly clean, the integration suffers from critical architectural chain breaks in runtime execution:

1. **Global Capture-Phase Event Hijacking**: `handleGlobalKeydown` attaches with `{ capture: true }` on `window` and intercepts keys before existing bubbling and document handlers. In viewer mode, pressing `Escape` unconditionally stops event propagation and calls `closeViewer()`, completely breaking the dismissal of modal overlays (`#cull`, `#settings`, `#help`, `#tmore`, `#fpanel`). Furthermore, `handleGlobalKeydown` lacks a `CU.open` guard, allowing hotkeys to mutate viewer and rating states behind the open transactional culling dialog.
2. **Double Wheel Zoom**: Mouse wheel events on `#vcanvas` trigger the stage wheel listener (line 8348), which does not call `e.stopPropagation()`, causing the event to bubble up to `#viewportWrap`'s wheel listener (line 12290). This doubles zoom velocity per wheel notch and executes redundant layout passes.
3. **Broken Analytical Library View Gating**: `toggleLibraryView()` activates the CSS flex split and HUD banner, but fails to mutate the underlying engine state `LV.on = true`. Because `lvShown()` requires `LV.on`, `lvUpdate(true)` aborts immediately without fetching `/api/libview` data, leaving `#libview` dead and empty.
4. **Blank Split Compare Canvas**: In `renderCompareFrames()`, `drawFrame(cvRight, null, compareRightFrame, V.view)` passes `null` for the image bitmap `bmp`. No bitmap fetching or caching pipeline exists for challenger frames, resulting in an empty black right canvas with floating red AF reticles.
5. **Key Mapping Collisions with Documentation**: Capture-phase hotkeys usurp documented core functions: `s` (documented as Subject display cycle) now toggles Split Compare; `r` (documented as Blur-scale panel) now toggles Rating Dock; `x` (documented as 200% center zoom) now triggers Reject; and `Shift+V` (Match view) is shadowed.

---

## Verification Matrix

| Subsystem / Focus Area | Verified Chain Status | Findings |
|---|---|---|
| **Naming Sanitation** | **PASSED** (0 FastStone matches) | Zero occurrences of `"faststone"` in `viewer/index.html` and `af_viewer.py`. |
| **Import Integrity** | **PASSED** (`check_imports.py` clean) | 55 static, 50 dynamic modules; no leaked core, analysis, or tools imports. |
| **Viewport & Mouse Engine** | **BREAK** | Viewport DOM stable, pointer capture and drag-to-pan work, but wheel zoom fires twice per tick. |
| **Top HUD Paired Buttons** | **PASSED** (with minor debt) | Correct dimming (0.5 main / 0.3 pin) and pointer lock when disabled; pin state synchronizes. |
| **Cull & Rating Dock** | **DRIFT** | Sharpness 1-4 rates tiers and triggers `rateGrade()` when `RT.on`; tiers 2/3 fail to clear prior Pick status. |
| **Folder Stacks Mode A** | **PASSED** | Responsive CSS grid via `--burst-card-min-width`; hover fanning deck; hero suppressed on 0% sharp bursts. |
| **Reduced EXIF Readout** | **PASSED** | Structured 3-line layout without line clipping or overflow. |
| **Split Analytical View** | **BREAK** | Layout flex works, but `LV.on` never set, preventing `/api/libview` fetch and render. Raw/JPEG buttons are unfunctional. |
| **Split Compare Mode** | **BREAK** | Curtain dragging works, but right frame passes `bmp=null` to `drawFrame()`, rendering a black box. |
| **Global Hotkey Gating** | **BREAK & MISMATCH** | Capture phase steals Escape from all modals; lacks `CU.open` guard; 4 hotkeys collide with `KEYS.md`. |

---

## Detailed Findings by Severity

### 1. Severity: BREAK

#### BRK-1: Capture-Phase `Escape` Hijacks Modal Dismissal
- **Location**: [`viewer/index.html:12332-12340`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L12332-L12340)
- **Broken Chain**: Control & Modal Dismissal Chain.
- **Mechanism**: `handleGlobalKeydown` is registered on `window` with `{ capture: true }`. When `Escape` is pressed while `S.mode === 'view'`:
  ```javascript
  if (k === 'Escape') {
    e.preventDefault(); e.stopPropagation();
    if (libraryViewActive) { toggleLibraryView(false); return; }
    if (compareMode) { toggleCompareMode(false); return; }
    const bv = baseView();
    if (bv && !bv.fit) { zoomFit(); return; }
    if (S.mode === 'view') { closeViewer(); return; }
    return;
  }
  ```
  Calling `e.stopPropagation()` immediately stops the event from propagating down to the target element or bubbling back up. Consequently, if the user has opened `#help` (`?`), `#settings` (`o`), `#tmore`, or `#fpanel`, pressing `Escape` closes the entire viewer rather than closing the active modal.
- **Impact**: Severe user friction; active modals cannot be cancelled with `Escape` while in viewer mode without dismissing the whole image viewer.

#### BRK-2: Missing Modal Guard on Global Hotkeys During Culling
- **Location**: [`viewer/index.html:12316-12324`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L12316-L12324)
- **Broken Chain**: Gating & Transactional Safety Chain.
- **Mechanism**: In `onKey()` (line 12612), the culling modal is guarded: `if (CU.open) return cullKey(e);`. However, in `handleGlobalKeydown()`, there is no check for `CU.open`. It only checks:
  ```javascript
  if (e.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
  if (!VIEWER_HOTKEYS.has(e.key)) return;
  ```
  If the culling dialog is open and the user clicks a directory in the list (or moves focus away from the input field), pressing `1`, `2`, `3`, `4`, `P`, `X`, `H`, `S`, `R`, `V`, or Arrow keys executes viewer commands and rate mutations in the background while the modal remains displayed. Furthermore, pressing `Escape` dismisses the viewer underneath the open culling dialog.
- **Impact**: High risk of accidental file ratings, culling mutations, and inconsistent modal state.

#### BRK-3: Double-Wheel Zoom Amplification Due to Unstopped Bubbling
- **Location**: [`viewer/index.html:8348-8354`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L8348-L8354) and [`viewer/index.html:12290-12297`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L12290-L12297)
- **Broken Chain**: Control & Viewport Interaction Chain.
- **Mechanism**: Canvas `#vcanvas` is a descendant of `#viewportWrap` (`#viewportWrap > #stage > #vcanvas`).
  1. The legacy listener in `setupStage()` attaches to `#vcanvas`:
     ```javascript
     cv.addEventListener('wheel', e => {
       e.preventDefault();
       const bv = baseView();
       if (!bv) return;
       const [x, y] = canvasPt(e);
       zoomAt(Math.min(8, bv.z * Math.pow(1.0015, -e.deltaY)), x, y, true, true);
     }, { passive: false });
     ```
  2. The new mouse engine in `setupMouseEngine()` attaches to `vpWrap`:
     ```javascript
     vpWrap.addEventListener('wheel', (e) => {
       e.preventDefault(); e.stopPropagation();
       const bv = baseView();
       if (!bv) return;
       const [x, y] = canvasPt({ target: cv, clientX: e.clientX, clientY: e.clientY });
       zoomAt(Math.min(8, Math.max(0.05, bv.z * Math.pow(1.0015, -e.deltaY))), x, y, true, true);
     }, { passive: false });
     ```
  Because `cv`'s listener executes during bubbling and does NOT call `e.stopPropagation()`, the event bubbles up to `vpWrap`. Every notch of the mouse wheel triggers `zoomAt()` twice in immediate succession.
- **Impact**: Wheel zoom sensitivity is doubled exponentially, causing jumpy zoom scaling and duplicate render passes.

#### BRK-4: Split Analytical Library View Fails to Fetch or Render
- **Location**: [`viewer/index.html:12084-12097`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L12084-L12097)
- **Broken Chain**: Control -> Library View Engine -> API Chain.
- **Mechanism**: `toggleLibraryView()` controls `libraryViewActive`, toggling class `libview-split` on `#viewerWorkspace` and calling `lvUpdate(true)`. However, it never sets `LV.on = true`.
  In `lvUpdate()` (line 9668):
  ```javascript
  if (!lvShown()) { clearTimeout(LV.t); LV.tok++; LV.sw = false; LV.nx = null; return lvRender(); }
  ```
  Where `lvShown()` is defined at line 9662:
  ```javascript
  function lvShown() { return LV.on && S.mode === 'view'; }
  ```
  Since `LV.on` remains `false`, `lvShown()` evaluates to `false`. `lvUpdate()` immediately aborts without requesting `/api/libview`. Then `lvRender()` is called, where line 9857 states: `if (!show) return;`. It aborts before initializing or populating `#libview`.
- **Impact**: Toggling Analytical Library View (`V` key or button) opens a blank split column; no debug data, layers, or tiles are ever rendered.

#### BRK-5: Split Compare Right Frame Lacks Bitmap Rendering Pipeline
- **Location**: [`viewer/index.html:12028-12029`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L12028-L12029) and [`viewer/index.html:6853`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L6853)
- **Broken Chain**: Render & Frame Comparison Chain.
- **Mechanism**: In `renderCompareFrames()`:
  ```javascript
  const cur = compareLeftFrame || vFrame();
  drawFrame(cvRight, null, compareRightFrame, V.view);
  ```
  `drawFrame` requires a decoded `ImageBitmap` parameter `bmp` to render pixels:
  ```javascript
  if (bmp) {
    ctx.save();
    ...
    ctx.drawImage(bmp, 0, 0, bmp.width, bmp.height, 0, 0, W, H);
    ctx.restore();
  }
  ```
  Because `null` is hardcoded as `bmp`, `drawFrame()` only executes `ctx.fillRect(0, 0, cw, ch)` and draws AF point outlines. No asynchronous fetch or image decode exists for `compareRightFrame`.
- **Impact**: Split Compare mode shows only a black rectangle on the right side of the curtain.

---

### 2. Severity: MISMATCH

#### MIS-1: Key `S` Collision with Documented Subject Mode
- **Docs**: [`docs/viewer/KEYS.md:29`](file:///home/yaro/personal-repos/r52-viewer/magpie/docs/viewer/KEYS.md#L29) states: `s`: "Subject display: each press goes to the next state, off, box... outline... then off again."
- **Code**: [`viewer/index.html:12375-12381`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L12375-L12381) intercepts `s` / `S` in capture phase to toggle Split Compare mode (`toggleCompareMode()`).
- **Discrepancy**: Users cannot toggle Subject display in viewer mode via keyboard; pressing `S` unexpectedly launches Split Compare.

#### MIS-2: Key `R` Collision with Documented Blur-Scale Panel
- **Docs**: [`docs/viewer/KEYS.md:49-50`](file:///home/yaro/personal-repos/r52-viewer/magpie/docs/viewer/KEYS.md#L49-L50) states: `r`: "Blur-scale panel on or off... `R`: Use the current frame as the blur reference of its burst".
- **Code**: [`viewer/index.html:12404-12410`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L12404-L12410) intercepts `r` / `R` in capture phase to cycle Rating Dock mode (`cycleRatingDockMode()`).
- **Discrepancy**: Blur-scale panel cannot be accessed via keyboard in viewer mode; `Shift+R` blur reference assignment is completely blocked.

#### MIS-3: Key `X` Collision with Documented 200% Center Zoom
- **Docs**: [`docs/viewer/KEYS.md:85`](file:///home/yaro/personal-repos/r52-viewer/magpie/docs/viewer/KEYS.md#L85) states: `x`: "200 % at the image centre."
- **Code**: [`viewer/index.html:12365-12369`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L12365-L12369) intercepts `x` / `X` in capture phase to trigger Cull Reject (`toggleReject()`).
- **Discrepancy**: Pressing `X` marks a frame for rejection and auto-advances instead of performing 200% zoom.

#### MIS-4: Key `V` / `Shift+V` Inconsistency Between Modes
- **Docs**: [`docs/viewer/KEYS.md:55-56`](file:///home/yaro/personal-repos/r52-viewer/magpie/docs/viewer/KEYS.md#L55-L56) states `v`: "Library view on or off... In browse mode it opens the viewer with the view on. `Shift+V`: Match view".
- **Code**: In browse mode, `V` now switches between Stacks grid and Sections grid (`switchViewMode`). In view mode, `V` calls `toggleLibraryView()`, and `Shift+V` is shadowed.

---

### 3. Severity: DRIFT

#### DRI-1: Sharpness Tiers 2 & 3 Do Not Clear Prior Pick Status
- **Location**: [`viewer/index.html:11921-11927`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L11921-L11927)
- **Mechanism**: In `rateSharpnessTier()`:
  ```javascript
  if (tier === 4) {
    fr.reject = 1; fr.pick = 0;
  } else if (tier === 1) {
    fr.pick = 1; fr.reject = 0;
  } else {
    fr.reject = 0;
  }
  ```
  If a frame previously had `fr.pick = 1` and is subsequently rated `2` (Likely) or `3` (Soft), `fr.reject` is cleared to `0`, but `fr.pick` remains `1`.
- **Drift**: A soft frame downgraded during review still retains its keeper status unless explicitly unpicked.

#### DRI-2: PiP Mini-Map Viewport Box Desynchronized During Zoom/Pan
- **Location**: [`viewer/index.html:12116-12165`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L12116-L12165)
- **Mechanism**: `updatePipNavigator()` is only invoked inside `updateHudPanel()`, which fires on frame changes (`afPanel` and `vtitleUpdate`). Neither `zoomAt()` nor `window.pointermove` (drag-to-pan) calls `updatePipNavigator()`.
- **Drift**: When zooming into an image or panning across it, the mini-map red viewport rectangle does not track cursor position in real time.

---

### 4. Severity: DEBT

#### DEB-1: Analytical Library Header RAW/JPEG Buttons Are Disconnected
- **Location**: [`viewer/index.html:12508-12509`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L12508-L12509)
- **Mechanism**:
  ```javascript
  if (rawBtn) rawBtn.onclick = () => { rawBtn.classList.add('active'); jpgBtn?.classList.remove('active'); };
  if (jpgBtn) jpgBtn.onclick = () => { jpgBtn.classList.add('active'); rawBtn?.classList.remove('active'); };
  ```
  Clicking these buttons toggles DOM classes, but fails to set `LV.dec = 'raw'` or `LV.dec = 'jpeg'` and fails to invoke `lvUpdate(true)`.

#### DEB-2: Bifurcated Panel State Variables
- **Location**: [`viewer/index.html:11686-11698`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L11686-L11698) vs [`viewer/index.html:10788-10870`](file:///home/yaro/personal-repos/r52-viewer/magpie/viewer/index.html#L10788-L10870)
- **Mechanism**: The legacy codebase manages panels through persistent settings `store.get('ltools')` and `store.get('info')`. The FastStone addition introduces parallel runtime variables `leftToolsStateIdx` and `rightInfoStateIdx`. Top bar controls mutate the new indexes while legacy settings modals read the old stores, leading to desynchronization between settings panels and active HUD displays.

---

## Unverified Items
1. Hardware multi-touch trackpad pinch-zoom gesture events (cannot be emulated in non-graphical Linux CLI shell).
2. Live GPU video texture decoding performance under continuous curtain dragging in Split Compare mode across 45-megapixel CR3 files.

---
*Report compiled by Jay (Architecture & Coherence Validator). End of report.*
