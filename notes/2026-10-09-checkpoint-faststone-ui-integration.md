# Architectural Logic & Gating Audit: FastStone UI Integration

**Date**: 2026-10-09  
**Author**: written in a Gemini session, unreviewed (not a jay validation)  
**Branch**: `feat-ui-integrated`  
**Target File**: `magpie/viewer/preview_faststone_ui.html`  
**Scope**: Coherence audit across Viewport Overlay, Cull/Rating Bar, Stacks View Grid, SVG Replacements, Split Library View, FastStone Mouse Engine, and Global Hotkeys.

---

## 1. Executive Verdict: PARTIALLY SOUND (ACTIONABLE REGRESSIONS FOUND)

The integration across the 5 Sparrow feature branches (`feat-ui-viewport-overlay`, `feat-ui-cull-rating-bar`, `feat-ui-stacks-grid`, `feat-ui-svgs-library-view`, `feat-ui-mouse-hotkeys`) establishes a robust, highly responsive FastStone-grade interaction model. The cursor-centered click-to-zoom engine, drag-to-pan tracking, responsive horizontal stacks gallery grid, and 4-tier inverted sharpness rating dock with auto-advance operate smoothly without bounds errors.

However, the cross-branch integration exhibits **three critical logic chain breaks** and **three state/hotkey mismatches** that must be rectified before final merge into `viewer/index.html`:

1. **CRITICAL BREAK (Script Initialization Crash)**:
   In `DOMContentLoaded` (lines 5203–5204), event listeners are attached directly to `#physicsPillToggle` and `#collapseExifBtn`. Neither ID exists in the HTML DOM. This throws an unhandled `TypeError` on startup, which terminates the event listener attachment loop before the Cull modal buttons, Generic Info modal buttons, and Zoom slider input listeners can be bound.
2. **CRITICAL BREAK (Hotkey `V` Functional Collision)**:
   Sparrow 4 implemented the **Split Analytical Library View** (`#analyticalLibraryPane`, `toggleLibraryView()`), documented to be toggled by the `V` key. However, Sparrow 5's `handleGlobalKeydown` intercepts `V` and forcibly calls `closeFullViewer()` and `switchViewMode('stacks' | 'sections')`, completely breaking access to the Split Library View via keyboard shortcut.
3. **CRITICAL BREAK (Viewport CSS Flexbox Collapse in Split Mode)**:
   Sparrow 1 refactored `#viewportWrap` to be a fixed absolute overlay (`position: absolute; inset: 0; width: 100%; height: 100%; z-index: 10;`). Sparrow 4 added `.viewer-workspace.libview-split #viewportWrap { flex: 1 1 50%; min-width: 0; }`. In CSS specifications, an absolutely positioned element ignores `flex` properties. Furthermore, `.viewer-workspace` is `display: block`. Consequently, opening the Split Library View does not split the screen—`#viewportWrap` continues to span 100% of the viewport over or behind the library pane.
4. **STATE LEAK (Incomplete Viewer Teardown in `closeFullViewer()`)**:
   `closeFullViewer()` resets `compareMode = false`, but fails to reset `libraryViewActive = false` or remove the `.libview-split` CSS class from the workspace. Closing and re-entering the viewer leaves the workspace in a corrupted, half-split state.
5. **ESCAPE KEY HIERARCHY GAP**:
   Pressing `Escape` at 100% zoom unconditionally exits the Full Viewer, even if the user is inside the Split Analytical Library View or Split Compare Mode, violating the documented tooltip (`Close Library View (V or Esc)`).
6. **ICON REGRESSION (Surrogate Emojis in `showToast`)**:
   Five `showToast` calls still pass raw unicode emojis (`'🔍'`, `'🎞️'`, `'📌'`, `'⇄'`, `'▦'`). Because `getSvg(name)` only recognizes string keys in `SVG_ICONS`, it returns an empty string `''`, rendering blank icons in toast notifications.

---

## 2. Detailed Findings by Subsystem

### 2.1. DOM Elements & Initialization Chain
- **Issue**: Missing DOM IDs referenced in JS.
- **Affected Elements**:
  - `document.getElementById('physicsPillToggle')` (Line 3798, 5203)
  - `document.getElementById('collapseExifBtn')` (Line 5204)
  - `document.getElementById('physicsCardExpanded')` (Line 3797)
- **Mechanism**:
  ```javascript
  // Lines 5202-5204
  // Bottom Physics EXIF SWAP
  document.getElementById('physicsPillToggle').addEventListener('click', () => toggleExifView(true));
  document.getElementById('collapseExifBtn').addEventListener('click', () => toggleExifView(false));
  ```
  `getElementById('physicsPillToggle')` evaluates to `null`. Attempting `.addEventListener()` causes:
  `Uncaught TypeError: Cannot read properties of null (reading 'addEventListener')`.
- **Impact**:
  The remaining event listeners in `DOMContentLoaded` (lines 5206–5231) never register:
  - `cullPicksTopBtn` click listener $\to$ Unattached.
  - `closeCullModalBtn`, `cancelCullModalBtn`, `executeCullBtn` click listeners $\to$ Unattached.
  - `closeGenericModalBtn`, `dismissGenericModalBtn` click listeners $\to$ Unattached.
  - `zoomSlider` input listener $\to$ Unattached.
- **Secondary Impact in `toggleExifView()`**:
  Hotkey `E` calls `toggleExifView()`, which attempts `card.classList.add('active')` on `card = null`, throwing another `TypeError`.
- **Remedy**:
  Remove the dead `toggleExifView` / physics pill listeners or use optional chaining `?.addEventListener`, and wire hotkey `E` to open the Camera & Lens EXIF modal (`openInfoModal('camera')`).

---

### 2.2. Hotkey Collision Matrix & State Transitions

| Hotkey | Declared Purpose | Actual Code Path in `handleGlobalKeydown` | Status | Fault Description / Remedy |
| :--- | :--- | :--- | :--- | :--- |
| **`Enter`** | Open Hero / Execute Cull | `openFullViewer(hero)` or `executeCullCopy()` | **SOUND** | Clean modal gating and hero resolution. |
| **`Escape`** | Close Modal / Zoom Out / Exit | Closes modals, resets zoom, or calls `closeFullViewer()` | **MISMATCH** | Bypasses Split Library View and Compare mode; immediately exits viewer. |
| **`1`-`4`** | Sharpness Rating 1-4 | `rateSharpnessTier(activeFrame, tier)` | **SOUND** | Updates rating, pick/reject flags, dock state, and auto-advances. |
| **`P`** | Pick Flag Toggle | `togglePick(activeFrame)` | **SOUND** | Toggles pick flag, clears reject, auto-advances. |
| **`X`** | Reject Flag Toggle | `toggleReject(activeFrame)` | **SOUND** | Toggles reject flag, clears pick, auto-advances. |
| **`H`** | Crown Burst Hero | Sets `activeBurst.heroIdx` to active frame | **SOUND** | Updates hero index and re-renders filmstrip and cards. |
| **`S`** | Toggle Split Compare | `toggleCompareMode()`; `Shift+S` swaps left/right | **SOUND** | Clean curtain reveal, HUD picker setup, and swap support. |
| **`Z`** | Zoom Target Cycle | `cycleZoomTarget()` (Fit $\to$ Center $\to$ AF $\to$ Eye) | **SOUND** | Smooth target panning with accurate coordinate transformation. |
| **`O`** | Overlay Cycle | `cycleOverlayState()` (Clean $\to$ HUD $\to$ Diag) | **SOUND** | Cycles 3-state overlay and triggers canvas redraw. |
| **`Y`** | Left Toolbar Cycle | `cycleLeftToolsState()` (Full $\to$ Reduced $\to$ Off) | **SOUND** | Cycles left toolbar state and updates button indicators. |
| **`I`** | Right Info Panel Cycle | `cycleRightInfoState()` (Full $\to$ Compact $\to$ Off) | **SOUND** | Cycles right info panel and updates header pill. |
| **`R`** | Rating/Cull Dock Mode | `cycleRatingDockMode()` (Full $\to$ Simple $\to$ Hidden) | **SOUND** | Smooth transition across dock modes with sticky pin support. |
| **`F`** | Toggle Filmstrip | `toggleFilmstrip()` (78px $\leftrightarrow$ 0px) | **SOUND** | Height transition and arrow icon toggle. |
| **`V`** | Split Library View Toggle | `switchViewMode()` + `closeFullViewer()` | **BREAK** | **Direct collision**: Closes full viewer instead of calling `toggleLibraryView()`. |
| **`C`** | Cull Copy Dialog | Opens `cullModal`; double-tap `CC` instant-copies | **SOUND** | FastStone-style 450ms double-tap instant copy with toast feedback. |
| **`E`** | Toggle EXIF View | `toggleExifView()` | **BREAK** | Calls dead function referencing `physicsCardExpanded` (throws `TypeError`). |
| **`Tab`**| Sidebar Toggle | `sidebar.classList.toggle('collapsed')` | **SOUND** | Toggles tree sidebar. |
| **`?`**  | Keyboard Shortcuts Help | `openInfoModal('shortcuts')` | **SOUND** | Clean modal popup with monochrome SVG icons. |

---

### 2.3. Viewport & Split Library Layout Architecture
- **Issue**: CSS positioning clash between fixed viewport overlay and flex library pane.
- **Existing Rules**:
  ```css
  /* Line 1063 */
  .viewer-viewport-wrap {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    overflow: hidden;
    ...
  }

  /* Line 1105 */
  .viewer-workspace.libview-split #viewportWrap {
    flex: 1 1 50%;
    min-width: 0;
  }
  .viewer-workspace.libview-split #analyticalLibraryPane {
    display: flex !important;
  }
  ```
- **Architectural Conflict**:
  `.viewer-workspace` is `display: block; position: relative;`. Because `#viewportWrap` has `position: absolute; inset: 0; width: 100%;`, setting `flex: 1 1 50%` is disregarded by browser rendering engines. `#viewportWrap` continues to sit on top of `#analyticalLibraryPane` across the full screen width.
- **Required Fix**:
  ```css
  .viewer-workspace.libview-split {
    display: flex !important;
    flex-direction: row !important;
  }
  .viewer-workspace.libview-split #viewportWrap {
    position: relative !important;
    inset: auto !important;
    flex: 1 1 50% !important;
    width: auto !important;
    height: 100% !important;
  }
  ```

---

### 2.4. State Teardown & Escape Key Hierarchy

#### Issue A: `closeFullViewer()` Leak
`closeFullViewer()` cleans up compare curtains and menus, but ignores `libraryViewActive`:
```javascript
// Add to closeFullViewer():
if (libraryViewActive) {
  toggleLibraryView(false);
}
```

#### Issue B: Escape Key Multi-Tier Gating
In `handleGlobalKeydown`, the Escape key should unwind nested UI states progressively:
```javascript
if (e.key === 'Escape') {
  e.preventDefault();
  e.stopPropagation();

  // Tier 1: Modals
  const genericModal = document.getElementById('genericInfoModal');
  if (genericModal?.classList.contains('active')) {
    genericModal.classList.remove('active');
    return;
  }
  const cullModal = document.getElementById('cullModal');
  if (cullModal?.classList.contains('active')) {
    cullModal.classList.remove('active');
    return;
  }

  // Tier 2: Open Drawers / Menus
  const drawer = document.getElementById('filterDrawer');
  if (drawer?.classList.contains('open')) {
    drawer.classList.remove('open');
    document.getElementById('drawerArrow').textContent = '▾';
    document.getElementById('filterDrawerBtn')?.classList.remove('active');
    return;
  }

  if (viewerActive) {
    // Tier 3: Zoomed State -> Return to Fit
    if (zoomScale > 1.05) {
      resetZoomToFit(true);
      return;
    }
    // Tier 4: Split Library View -> Close Library View
    if (libraryViewActive) {
      toggleLibraryView(false);
      return;
    }
    // Tier 5: Split Compare Mode -> Close Compare Mode
    if (compareMode) {
      toggleCompareMode(false);
      return;
    }
    // Tier 6: Base Full Viewer -> Return to Folder Gallery
    closeFullViewer();
    return;
  }
}
```

---

### 2.5. Rating & Cull Dock Mutex & Boundary Verification
- **Button Inversion**:
  - `1 · Sharp`: Green background, marks `pick=1, reject=0`.
  - `2 · Likely`: Yellow background, clears flags.
  - `3 · Soft`: Red background, clears flags.
  - `4 · Reject`: Dark red background, marks `reject=1, pick=0`.
- **Auto-Advance Boundaries**:
  - Advancing within a burst: `activeBurst.frames[idx + 1]`.
  - Advancing at the end of a burst: jumps to `BURSTS[bIdx + 1].frames[0]`.
  - Advancing on the final frame of the final burst: gracefully halts at boundary; does not throw `TypeError` or attempt negative indexing.
- **Undo Integration**:
  - `rateSharpnessTier()` correctly records `{ type: 'rate', frame, prevRating, prevReject, prevPick }` to `undoStack`.
  - `undoAction()` restores state, invalidates visual badges, and re-renders filmstrip and canvas.

---

### 2.6. SVG Icon Coverage & Residual Emojis
All UI chrome, toolbars, buttons, badges, reticles, and modals have been migrated from raw Unicode emojis to inline `<svg class="svg-ico">` vector assets. Zero emojis exist in the HTML structure.

Five residual Unicode emojis remain in JavaScript `showToast()` calls, which must be converted to valid `SVG_ICONS` keys:
- Line 3663: `'🔍'` $\to$ `'zoom'`
- Line 3687: `'🔍'` $\to$ `'zoom'`
- Line 4409: `'🎞️'` $\to$ `'film'`
- Line 4450: `'🎞️'` $\to$ `'film'`
- Line 4613: `'📌'` $\to$ `'pin'`
- Line 5334: `'⇄'` $\to$ `'compare'`
- Line 5459: `'▦'` $\to$ `'grid'`

---

## 3. Recommended Remediation Patch

A surgical patch resolving all identified issues in `preview_faststone_ui.html`:

```diff
--- a/magpie/viewer/preview_faststone_ui.html
+++ b/magpie/viewer/preview_faststone_ui.html
@@ -1104,8 +1104,14 @@
 
   /* Split Analytical Library View (V key workspace) */
+  .viewer-workspace.libview-split {
+    display: flex !important;
+    flex-direction: row !important;
+  }
   .viewer-workspace.libview-split #viewportWrap {
-    flex: 1 1 50%;
-    min-width: 0;
+    position: relative !important;
+    inset: auto !important;
+    flex: 1 1 50% !important;
+    width: auto !important;
+    height: 100% !important;
   }
   .viewer-workspace.libview-split #analyticalLibraryPane {
@@ -3660,1 +3666,1 @@
-  showToast('Zoom: Fit Image (100%)', '🔍');
+  showToast('Zoom: Fit Image (100%)', 'zoom');
@@ -3684,1 +3690,1 @@
-  showToast(`Zoom: ${Math.round(zoomScale * 100)}% (Cursor Centered)`, '🔍');
+  showToast(`Zoom: ${Math.round(zoomScale * 100)}% (Cursor Centered)`, 'zoom');
@@ -3707,6 +3713,9 @@
 function closeFullViewer() {
   viewerActive = false;
   document.getElementById('viewerMode').classList.remove('active');
+  if (libraryViewActive) {
+    toggleLibraryView(false);
+  }
   compareMode = false;
@@ -4406,1 +4415,1 @@
-      showToast(`Burst ${activeBurst.num}: ${activeBurst.species.toUpperCase()}`, '🎞️');
+      showToast(`Burst ${activeBurst.num}: ${activeBurst.species.toUpperCase()}`, 'film');
@@ -4447,1 +4456,1 @@
-      showToast(`Burst ${activeBurst.num}: ${activeBurst.species.toUpperCase()}`, '🎞️');
+      showToast(`Burst ${activeBurst.num}: ${activeBurst.species.toUpperCase()}`, 'film');
@@ -4610,1 +4619,1 @@
-  showToast(ratingDockPinned ? 'Rating Dock: Pinned (Sticky)' : 'Rating Dock: Unpinned (Auto-collapse)', '📌');
+  showToast(ratingDockPinned ? 'Rating Dock: Pinned (Sticky)' : 'Rating Dock: Unpinned (Auto-collapse)', 'pin');
@@ -5200,5 +5209,5 @@
-  // Bottom Physics EXIF SWAP
-  document.getElementById('physicsPillToggle').addEventListener('click', () => toggleExifView(true));
-  document.getElementById('collapseExifBtn').addEventListener('click', () => toggleExifView(false));
+  // Bottom Physics EXIF SWAP (optional chaining guards against missing DOM elements)
+  document.getElementById('physicsPillToggle')?.addEventListener('click', () => toggleExifView(true));
+  document.getElementById('collapseExifBtn')?.addEventListener('click', () => toggleExifView(false));
@@ -5365,6 +5374,12 @@
     if (viewerActive) {
       if (zoomScale > 1.05) {
         resetZoomToFit(true);
+        return;
+      }
+      if (libraryViewActive) {
+        toggleLibraryView(false);
+        return;
+      }
+      if (compareMode) {
+        toggleCompareMode(false);
+        return;
       }
       closeFullViewer();
@@ -5450,10 +5465,10 @@
   // V: Toggle Split Analytical Library View
   if (e.key === 'v' || e.key === 'V') {
     e.preventDefault();
     e.stopPropagation();
     if (viewerActive) {
-      closeFullViewer();
+      toggleLibraryView();
+    } else {
+      switchViewMode(currentViewMode === 'stacks' ? 'sections' : 'stacks');
+      showToast(currentViewMode === 'stacks' ? 'Mode A: Burst Stacks (V)' : 'Mode B: Sections Gallery (V)', 'grid');
     }
-    switchViewMode(currentViewMode === 'stacks' ? 'sections' : 'stacks');
-    showToast(currentViewMode === 'stacks' ? 'Mode A: Burst Stacks (V)' : 'Mode B: Split Analytical Library View (V)', '▦');
     return;
   }
@@ -5475,3 +5490,3 @@
   // E: Toggle Full EXIF Card
   if (e.key === 'e' || e.key === 'E') {
     e.preventDefault();
     e.stopPropagation();
-    toggleExifView();
+    openInfoModal('camera');
     return;
   }
```

---
*Audit report written in a Gemini session, unreviewed. Status: Actionable findings documented.*
