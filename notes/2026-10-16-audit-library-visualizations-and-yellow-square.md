Written by a Gemini session (2026-10-15..17), unreviewed; claims unverified.

# Architecture & Logic Chain Audit: Library View Visualizations, Display Maps, and the Yellow Bounding Square

**Date**: 2026-10-16  
**Auditor**: Gemini session
**Base Commit**: `f865e72` (*Switch ResFiLM gating to pure camera-independent noise gate*)  
**Scope**:
1. User Query: Why clicking algorithms (Band Ladder, Green Detail, RAW details) or display maps (Alias Map, Defocus Map) does not show measurement visualizations in Library View.
2. Historical vs current design: what visualizations were built, what was outline-only, and why expectations diverged.
3. Root cause tracing for every algorithm and display map row.
4. Origin and purpose of the "Yellow Square" (`#ffd54a`).
5. Evaluation of User Options: Option A ("give all of them a visual representation") vs Option B ("disable yellow square for them").
6. Unified UX & Architectural Specification with precise line-by-line fixes for Sparrow.

---

## 1. Executive Summary & Verdict

| Component | Status | Severity | Root Cause |
|---|---|---|---|
| **Yellow Bounding Square (`#ffd54a`)** | Always visible on `#vcanvas` | `drift` | Drawn unconditionally in `lrDrawOn` (`viewer/index.html:11518`) as a legacy selection indicator from commit `2521360`. It delineates `r.area` regardless of whether a measurement map exists, succeeded, or is toggled off. |
| **Defocus Map (`defocus`)** | 100% Dead on Row Click | `break` | `dfWanted()` (`viewer/index.html:9368`) strictly checks `lvShown() && !!LV.lay.defocus`. It never checks `lrSelRow()?.id === 'defocus'`. As a result, `dfEnsure()` aborts, `/api/defocus` is never fetched, `dfReady()` is permanently false, and neither canvas draws the map. |
| **Alias Map (`alias`), Band Detail, Texture** | Missing in Crop Canvas (`#libview .lvc`) | `break` | `lvLayers()` (`viewer/index.html:11243-11252`) gates display maps behind `LV.lay.<name>` checkboxes. It completely ignores `lrSelRow()` for map rows. Layers render only on `#vcanvas` (if in atlas) and never in `#libview .lvc`. |
| **RAW Details (`afbox`, `rawdetail`, `edgewidth`, `rawnoise`)** | Dead if `lvheat` is False in LocalStorage | `break` | `LH.on` defaults to `store.get('lvheat', true)` (`viewer/index.html:11541`). If a user ever had `lvheat` set to `false` in browser `localStorage` from prior sessions, `lhRow()` returns `null`. `lhEnsure()` aborts, suppressing all heat requests and leaving only the empty yellow square. |
| **Green Detail (`greendetail`)** | Fails on Unregistered / Non-Burst / JPEGs | `break` | Requires active burst registration, reference frame (`ref: 1`), valid noise slope, and CR3 RAW data (`field/libheat.py:333-341`). When any condition fails, `libheat` returns `ok: False`, causing `lvLayers` and `lhDraw` to abort and paint only the empty yellow square. |
| **Band Ladder (`bandladder`)** | Outline Only (No 2D Map) | `drift` | Band Ladder mathematically measures 5 scalar octave energies ($E_0..E_4$) averaged across the entire 288 px zone. **No 2D spatial pixel heatmap was ever created** in C++ sharplib or Python. It returns `kind='outline'` by architectural design. |
| **ResFiLM Neural (`resfilm`)** | Outline Only (No 2D Map) | `drift` | ResFiLM is a neural network ranker predicting a single scalar residual score from Bayer crops. It has no 2D spatial pixel heatmap; it returns `kind='outline'` by design. |

---

## 2. Historical & Architectural Context: Why Expectations Diverged

### 2.1 The Two Eras of Library View Selection

The user's confusion stems from the collision of two distinct architectural phases:

1. **Phase 1: Region Selection & Dimming (Commit `2521360`, Oct 14)**:
   - When `GET /api/libview/rows` and the Algorithms sidebar panel were first introduced, rows had **no measurement maps**.
   - The contract of selecting a row (click or Up/Down arrows) was strictly to outline the region evaluated by that algorithm on the main image and dim the rest:
     > *"Click a row, or press Up / Down, to outline the area it measures on the image; Esc removes the outline."* (`viewer/index.html:11337-11340`)
   - The tool for this was the **Yellow Bounding Square** (`#ffd54a`) stroked in `lrDrawOn`. It was never intended as a heat container; it was an area locator.

2. **Phase 2: Heat Diagnostic Maps (Commit `9216e4c`, Oct 14)**:
   - `GET /api/libview/heat` introduced diagnostic heat maps for term rows (`afbox`, `rawdetail`, `edgewidth`, `rawnoise`, `greendetail`).
   - However, they were implemented as a **secondary, optional diagnostic mode** gated behind a toolbar toggle / `Shift+W` (`LH.on`, defaulting to `false`).
   - Crucially, `lhDraw` was hooked **only** into `lrDrawOn` on `#vcanvas` (the main image). It was **never wired** into `#libview .lvc` (the crop canvas in the right sidebar).

### 2.2 Why the User Experiences This as Broken

In the default `side` layout:
1. The user looks at the right sidebar (`#libview .lvc canvas`), which shows the cropped AF area.
2. The user clicks an algorithm row in the panel (e.g. "RAW Detail" or "Alias Map").
3. On the main stage (`#vcanvas`), a bright yellow bounding square appears, but:
   - In `#libview .lvc` (where the user's eyes are), **nothing changes at all**.
   - On `#vcanvas`, if Heat is off (or if the algorithm is outline-only, or if it is Defocus Map), the interior of the yellow square remains completely blank.
4. The user naturally assumes: *"A yellow square appeared to show me the measurement visualization, but it's empty. The visualization is broken."*

---

## 3. Detailed Root Cause Analysis per Component

### 3.1 Band Ladder (`bandladder`)
- **Was a 2D spatial map ever created?** No.
- **Mathematical Reality**:
  In `field/bandladder.py:7-27` and C++ `sharp_raw_mosaic_band_ladder`, Band Ladder filters the $272 \times 272$ plane-px Green crop through 6 Gaussian blurs ($\sigma = 0.5, 1, 2, 4, 8, 16$) to produce 5 difference-of-Gaussian octave bands. It then computes the spatial mean of squared differences across the entire $144 \times 144$ plane-px ($288 \times 288$ sensor-px) zone, yielding 5 scalar energies: $E_0, E_1, E_2, E_3, E_4$.
- **Backend Representation**:
  In `field/libheat.py:322-327`:
  ```python
  if rid == 'bandladder':
      inf = 'outline only, no heat'
      if reg and reg.get('bl_e'):
          eb = reg['bl_e']
          inf = 'Octaves E0..E4: ' + ' · '.join(f'{float(v):.2e}' for v in eb)
      out = dict(kind='outline', info=inf, ms=0.0)
  ```
- **Frontend Handling**:
  `LH_ROWS['bandladder'] = 'outline'`. `lhDraw` renders `ba` (the 288 px active zone) and `cr` (the 512 px registered context crop). There is no 2D pixel data because Band Ladder is fundamentally a 5-element spectral vector, not a 2D spatial distribution.

### 3.2 Green Detail (`greendetail`)
- **What visualization was developed?**
  A signed tile-difference map (`kind='delta'`, `_greendetail` in `field/libheat.py:232-266`) measuring fine-detail power gain/loss ($30 \times 30$ tiles of 16 px) relative to the burst reference frame.
- **Why it shows only an outline or fails**:
  In `field/libheat.py:333-341`, Green Detail enforces strict preconditions:
  ```python
  if not (reg and reg.get('ok') and reg.get('x0') is not None):
      raise Off('the frame is not registered to its burst')
  if not (ref and ref.get('entry')):
      raise Off('the burst has no reference frame')
  if not (ab and ref.get('ab') and all(v is not None and math.isfinite(v) for v in (*ab, *ref['ab']))):
      raise Off('the frame or its reference has no noise line')
  ```
  1. **Single images or non-burst folders**: No burst registration exists. `libheat` raises `Off('the frame is not registered to its burst')`.
  2. **Pending or failed registration**: If registration is incomplete, `reg` is missing or `reg.ok` is False.
  3. **Subject Mode**: If the user selected a subject (`mode=subject`), `af_viewer.py:6362` explicitly notes: *"Green Detail and Band Ladder have none there ('registration reads the AF box')"*.
  4. **When `libheat` fails**: `lhGet()` returns `{ ok: false, why: '...' }`.
     In `viewer/index.html:11254`, `lvLayers` checks `if (hr && h && h.ok)`. Because `h.ok` is false, it does nothing on `#libview .lvc`.
     In `viewer/index.html:11587`, `lhDraw` aborts.
     `lrDrawOn` proceeds to line 11518 and draws the empty yellow square.

### 3.3 RAW Details (`rawdetail`, `afbox`, `edgewidth`, `rawnoise`)
- **What visualizations were developed?**
  - `afbox`: `kind='tiles'`, tile steepness for qualified edge tiles (`heatlib_box.edge_map`).
  - `rawdetail`: `kind='smooth'`, fine-band detail density per 16 px tile bilinearly interpolated (`heatlib_box.detail_map`).
  - `edgewidth`: `kind='dots'`, edge points colored by solved block width $\log_2 s$ (`heatlib_eg.heat_edge`).
  - `rawnoise`: `kind='flat'`, flat 16 px blocks entering noise estimation (`heatlib_box.noise_map`).
- **Why they fail to appear**:
  1. **Stored `LH.on` state in `localStorage`**:
     `LH.on` was initialized as `const LH = { on: !!store.get('lvheat', true), c: new Map(), tok: 0 };`.
     If a user previously visited the page before commit `cd342c5` (when default was `false`), or toggled Heat off with `Shift+W`, `afv.lvheat` was written as `false` in `localStorage`.
     `store.get('lvheat', true)` retrieves the stored `false`!
     When `LH.on === false`, `lhRow()` returns `null`.
     `lhEnsure()` aborts immediately. No network request is made.
     The canvases skip `lhDraw` and draw only the empty yellow square.
  2. **Canvas Disconnect**:
     Before commit `cd342c5`, `lhDraw` was never called in `lvLayers`. Even with `cd342c5`, if `h` is loading (`busy: 1`) or failed, `#libview .lvc` stays completely blank while `#vcanvas` paints the empty yellow square.
  3. **Blind Mode**:
     If scores are hidden (`h` key), `scoresOn()` is false. `lhRow()` returns `null`, suppressing all heat maps to prevent leaking sharpness scores.

### 3.4 Display Maps: Defocus Map (`defocus`) and Alias Map (`alias`)
- **Why Defocus Map shows nothing**:
  1. In `viewer/index.html:11405`, Defocus Map is listed under "Display maps (no score)" with `id: 'defocus'` and `layer: 'defocus'`.
  2. In `lrDrawOn` (`viewer/index.html:11499`):
     ```javascript
     if (ly && g && LV.path === S.dir + '/' + fr.file && (ly === 'defocus' ? dfReady() : lvHas(ly)))
     ```
  3. In `viewer/index.html:9396`:
     ```javascript
     function dfReady() { return dfWanted() && !!DF.d && !!DF.img && DF.key.split('|sel|')[0] === LV.path; }
     ```
  4. In `viewer/index.html:9368`:
     ```javascript
     function dfWanted() { return lvShown() && !!LV.lay.defocus; }
     ```
  5. `LV.lay.defocus` is the top-bar checkbox (`false` by default).
  6. **Fatal defect**: `dfWanted()` checks **only** `LV.lay.defocus`. It never checks `lrSelRow()?.id === 'defocus'`.
  7. Furthermore, `dfEnsure()` (`viewer/index.html:9369`) checks `if (!dfWanted()) return;`.
  8. Therefore, selecting the Defocus Map row never fetches `/api/defocus`, `dfReady()` is never true, and `lrDrawOn` skips drawing.
  9. On `#libview .lvc`, `lvLayers` checks `if (L.defocus && dfReady())`, which also checks only `LV.lay.defocus`.
  10. Result: Defocus Map is completely inoperable from the Algorithms panel.

- **Why Alias Map (and Band Detail, Texture Map, Noise Map) show nothing on `#libview .lvc`**:
  1. In `viewer/index.html:10301-10302`, `lvNeeded` correctly adds `rl = lrLayer(lrSelRow())` so the layer is fetched.
  2. In `lrDrawOn` (`viewer/index.html:11499`), if `lvHas(ly)` is true, the layer is drawn on `#vcanvas`.
  3. **Fatal defect on crop canvas**:
     In `lvLayers` (`viewer/index.html:11243-11252`):
     ```javascript
     if (L.grain && lvHas('grain')) lvBlit(ctx, 'grain', 2);
     if (L.band && lvHas('band')) lvBlit(ctx, 'band');
     if (L.tex && lvHas(tk)) lvBlit(ctx, tk);
     if (L.alias && lvHas('alias')) lvBlit(ctx, 'alias');
     ```
     `lvLayers` tests `L = LV.lay`. It **never checks `lrSelRow()`**!
  4. Unless the user explicitly checked the "Alias" or "Band" checkbox in the Library View header, `#libview .lvc canvas` ignores the row selection entirely and renders nothing.

---

## 4. Origin & Architectural Role of the Yellow Square

### 4.1 Where the Yellow Square is Drawn
There are three locations in `viewer/index.html`:
1. **`viewer/index.html:11518` (in `lrDrawOn`)**:
   ```javascript
   ctx.strokeStyle = 'rgba(0,0,0,.75)'; ctx.lineWidth = 4 * px; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
   ctx.strokeStyle = '#ffd54a'; ctx.lineWidth = 2 * px; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
   ```
   Drawn on `#vcanvas` for **any** selected row with an `area` (`lrBox(r)`).
2. **`viewer/index.html:11269` (in `lvLayers`)**:
   Strokes `ba` (the 288 px active zone) in `#ffd54a` for Band Ladder on `#libview .lvc`.
3. **`viewer/index.html:11636` (in `lhDraw`)**:
   Strokes `ba` in `#ffd54a` when `h.kind === 'outline'`.

### 4.2 Why it appears when no visualization is active
In `lrDrawOn`, the yellow outline is executed unconditionally at the end of the drawing routine. It does not check:
- Whether the row has a heatmap (`r.group === 'term'`, `r.group === 'rule'`, or `r.group === 'map'`);
- Whether `LH.on` is true or false;
- Whether `lhGet()` returned `ok: true` or `ok: false`;
- Whether a layer was blitted.

It was intended solely as a geometry indicator ("here is where the algorithm looks"). But because human vision associates a bright bounding box with "highlighted active content", an empty interior signals a broken feature.

---

## 5. Evaluation of User Options & Design Synthesis

The user presented two alternatives:
> *"We either give all of them a visual representation, or we disable the yellow square for them."*

### 5.1 Evaluation of Option A: "Give all of them a visual representation"
- **Feasibility & Value**:
  - For **Display Maps** (`alias`, `defocus`, `band`, `tex`, `grain`): High value. They already have complete 2D raster representations. Failing to render them when clicked is an unambiguous bug.
  - For **RAW Details & Green Detail** (`afbox`, `rawdetail`, `edgewidth`, `rawnoise`, `greendetail`): High value. They already have complete 2D diagnostic heat maps. Gating them behind a hidden `Shift+W` toggle or failing on crop canvases makes them feel dead.
  - For **Band Ladder & ResFiLM**: Mathematically, neither algorithm computes a 2D spatial pixel map. Fabricating a fake heatmap would be scientific drift. However, they *do* have distinct multi-scale and zone geometries:
    - Band Ladder measures the 288 px active zone (`ba`) within the 512 px registered context crop (`ga`).
    - Band Ladder computes 5 octave energies ($E_0..E_4$).
    - Displaying the dual-rectangle (dashed context crop + solid zone) plus an **octave spectral breakdown** in the panel legend provides a complete, honest visual representation without fake pixels.

### 5.2 Evaluation of Option B: "Disable the yellow square for them"
- **Consequences**:
  - If the yellow square is simply suppressed when no visual map is active/available:
    - Clicking rules (`noceil`, `noedge`) or outline algorithms (`bandladder`, `resfilm`) would produce zero visual feedback on the main image.
    - Clicks would feel unresponsive / dead.
    - The valuable spatial locator function ("where on the sensor did this measurement occur?") would be destroyed.

### 5.3 The Recommended Unified Architectural Solution (Synthesis of A + B)

The correct architecture bridges both options by establishing a **coherent state contract** across selection, canvas targets, and visual feedback:

```
+---------------------------------------------------------------------------------------+
|                                ROW CLICKED IN PANEL                                   |
+---------------------------------------------------------------------------------------+
                                           |
         +---------------------------------+---------------------------------+
         |                                 |                                 |
 [DISPLAY MAP ROW]                 [HEAT TERM ROW]                   [ZONE / RULE ROW]
 (alias, defocus, band,             (afbox, rawdetail,                (bandladder, resfilm,
  tex, grain)                       edgewidth, rawnoise,               noceil, noedge)
         |                          greendetail)                             |
         v                                 |                                 v
  Auto-request layer &                     v                          Draw Dual-Zone /
  dfEnsure().                       Auto-activate heat for            Geometry Outline.
  Blit on BOTH canvases:            selected row.                     Format spectral /
  - #vcanvas (clipped to area)      Draw on BOTH canvases:            model breakdown in
  - #libview .lvc (crop canvas)     - #vcanvas                        footer legend.
         |                          - #libview .lvc                          |
         v                                 |                                 v
  Solid accent border               Solid #ffd54a border              Distinct outline styling
  around active map.                around active heat.               (dashed / dual rect).
```

1. **Dual-Canvas Parity**:
   Every visual representation must render on **both** `#vcanvas` (main image stage) and `#libview .lvc` (sidebar crop canvas).
2. **Auto-Activation on Selection**:
   Selecting a row in the Algorithms panel expresses explicit intent. The viewer must:
   - For Display Maps: auto-activate the layer and auto-trigger `dfEnsure()` for `defocus`.
   - For Term Rows: auto-fetch and render `/api/libview/heat` regardless of `store.get('lvheat')`. The toolbar "Heat" button remains an optional toggle to dim/hide overlays if the user wants clean pixels.
3. **Transparent Loading & Diagnostics**:
   While a map is loading, display a clean "Loading map..." indicator in the panel footer. If a map is unavailable (e.g. Green Detail on a single frame), display a neutral dashed outline with an explicit reason in the footer (`"No heat map: the frame is not registered to its burst"`), never an unexplained empty yellow box.
4. **Honest Zone & Spectral Representation for Band Ladder / ResFiLM**:
   - Canvas: Render the 512 px registered context crop (white dashed rectangle) and the 288 px active octave zone (solid yellow/cyan rectangle).
   - Legend / Footer: Render the 5-octave energy breakdown ($E_0..E_4$) and relative contrast logs ($x_0..x_4$) as a visual mini-spectrum bar chart.

---

## 6. Implementation Specification for Sparrow

### 6.1 `viewer/index.html`: Enable Defocus Map on Row Selection
In `dfWanted()` (`viewer/index.html:9368`):
```javascript
// BEFORE:
function dfWanted() { return lvShown() && !!LV.lay.defocus; }

// AFTER:
function dfWanted() { return lvShown() && (!!LV.lay.defocus || lrSelRow()?.id === 'defocus'); }
```

### 6.2 `viewer/index.html`: Dual-Canvas Rendering for Display Maps in `lvLayers`
In `lvLayers(ctx, z)` (`viewer/index.html:11243-11252`):
```javascript
// BEFORE:
if (L.grain && lvHas('grain')) lvBlit(ctx, 'grain', 2);
const ek = LV.gate === 'n' ? 'edges_n' : 'edges_c';
if (L.defocus && dfReady()) dfLayer(ctx, z, d.region.x0, d.region.y0, [0, 0, d.region.w, d.region.h]);
if (L.band && lvHas('band')) lvBlit(ctx, 'band');
const tk = LV.tb === 'b3' ? 'tex3' : 'tex2';
if (L.tex && lvHas(tk)) lvBlit(ctx, tk);
if (L.edges && lvHas(ek)) lvBlit(ctx, ek);
if (L.points && lvHas('points')) lvBlit(ctx, 'points');
if (L.raw_mask && lvHas('raw_mask')) lvBlit(ctx, 'raw_mask');
if (L.alias && lvHas('alias')) lvBlit(ctx, 'alias');

// AFTER:
const selLay = lrLayer(lrSelRow());
if ((L.grain || selLay === 'grain') && lvHas('grain')) lvBlit(ctx, 'grain', 2);
const ek = LV.gate === 'n' ? 'edges_n' : 'edges_c';
if ((L.defocus || selLay === 'defocus') && dfReady()) dfLayer(ctx, z, d.region.x0, d.region.y0, [0, 0, d.region.w, d.region.h]);
if ((L.band || selLay === 'band') && lvHas('band')) lvBlit(ctx, 'band');
const tk = LV.tb === 'b3' ? 'tex3' : 'tex2';
if ((L.tex || selLay === tk) && lvHas(tk)) lvBlit(ctx, tk);
if (L.edges && lvHas(ek)) lvBlit(ctx, ek);
if (L.points && lvHas('points')) lvBlit(ctx, 'points');
if (L.raw_mask && lvHas('raw_mask')) lvBlit(ctx, 'raw_mask');
if ((L.alias || selLay === 'alias') && lvHas('alias')) lvBlit(ctx, 'alias');
```

### 6.3 `viewer/index.html`: Robust Heat Auto-Activation on Row Selection
In `lhRow()` (`viewer/index.html:11542-11545`):
Ensure selecting a term row activates its diagnostic visualization even if `store.get('lvheat')` was stored as `false`:
```javascript
// BEFORE:
const lhRow = () => {
  const r = lrSelRow();
  return r && r.group === 'term' && LH_ROWS[r.id] && LH.on && scoresOn() ? r : null;
};

// AFTER:
const lhRow = () => {
  const r = lrSelRow();
  // An explicit row selection always activates heat diagnostics unless scores are hidden (blind mode)
  return r && r.group === 'term' && LH_ROWS[r.id] && (LH.on || r.id === LR.sel) && scoresOn() ? r : null;
};
```

### 6.4 `viewer/index.html`: Conditional Styling of the Bounding Box
In `lrDrawOn(ctx, z, fr)` (`viewer/index.html:11516-11520`):
Distinguish active measurement overlays from unavailable or rule boundaries:
```javascript
// Stroke bounding outline:
const h = lhGet();
const hasMap = (ly && (ly === 'defocus' ? dfReady() : lvHas(ly))) || (h && h.ok && h.kind !== 'outline');
const isOutlineOnly = r.id === 'bandladder' || r.id === 'resfilm';

ctx.lineJoin = 'round';
if (hasMap) {
  // Solid yellow highlight over active visual map
  ctx.strokeStyle = 'rgba(0,0,0,.75)'; ctx.lineWidth = 4 * px; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
  ctx.strokeStyle = '#ffd54a'; ctx.lineWidth = 2 * px; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
} else if (isOutlineOnly) {
  // Dual-outline handles its own stroke (cr + ba)
  ctx.strokeStyle = r.id === 'resfilm' ? '#00e5ff' : '#ffd54a'; ctx.lineWidth = 2 * px; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
} else {
  // Subtle neutral dashed boundary for rules or unavailable maps
  ctx.setLineDash([6 * px, 4 * px]);
  ctx.strokeStyle = 'rgba(255,213,74,.6)'; ctx.lineWidth = 1.5 * px; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
  ctx.setLineDash([]);
}
```

### 6.5 `viewer/index.html`: Band Ladder Octave Breakdown in Footer Legend
In `lhLegend()` (`viewer/index.html:11658`):
Enhance `k === 'outline'` to display the 5-octave energy ladder:
```javascript
else if (k === 'outline') {
  if (r.id === 'bandladder' && e && e.info && e.info.startsWith('Octaves')) {
    t = 'Band Ladder: 288 px zone (yellow) within 512 px registered crop (dashed).<div class="note">' + esc(e.info) + '</div>';
  } else {
    t = (r.name || 'Zone') + ': active measurement zone within registered crop.';
  }
}
```

---

## 7. Verification Checklist for Woodpecker

1. **Defocus Map Selection**:
   - Open Library View (`V`).
   - Click "Defocus Map" under Display maps.
   - Verify Defocus Map renders immediately on `#vcanvas` and `#libview .lvc`.
2. **Alias Map Selection**:
   - Click "Alias Map" under Display maps on a CR3 frame.
   - Verify Alias Map overlay renders inside `#libview .lvc` crop canvas.
3. **RAW Details Selection**:
   - Click "RAW Detail", "RAW Edge Width", "RAW Noise", and "Box Edges".
   - Verify each map renders on both `#vcanvas` and `#libview .lvc` even if `store.get('lvheat')` is false.
4. **Green Detail Fallback**:
   - Click "Green Detail" on a single frame (non-burst).
   - Verify legend displays clean explanation (`"the frame is not registered to its burst"`) and no jarring empty yellow box is drawn.
5. **Band Ladder Representation**:
   - Click "Band Ladder".
   - Verify dual rectangle (dashed 512 px context + solid 288 px zone) renders on both canvases, and legend displays 5-octave energy breakdown $E_0..E_4$.
