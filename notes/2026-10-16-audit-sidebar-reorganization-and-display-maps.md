Written by a Gemini session (2026-10-15..17), unreviewed; claims unverified.

# Architectural Checkpoint & Logic Chain Specification: Library View Sidebar Reorganization and Display Maps Expansion

**Date:** 2026-10-16  
**Author:** Gemini session
**Target Component:** Library View Sidebar (`#libview .lvs`), Display Maps Overlay Pipeline, Rule Interactivity, and Feature Calibration  
**Base Commit:** `bd0ad50` (`HEAD -> main`)  
**Status:** Validated Architectural Specification (Ready for Implementation by Sparrow)

---

## 1. Executive Summary

### 1.1 Scope and User Directives
The user identified significant UI friction and redundancy in the Library View sidebar:
1. **Redundancy of Legacy Cards:** The `LV_ROWS` card stack in `viewer/index.html` (Fine tiles, Outline edges, Blur points, Defocus, Grain, Band detail, Texture, Other, RAW Detail, Alias Map) was designed for the legacy JPEG-only rater and intermediate models. Its sliders, multi-bar readouts, and duplicate metrics do not feed the modern Bayesian Fusion score (`mg_p`), cluttering the sidebar. However, its visual layer overlays are indispensable.
2. **Score Position:** The headline score verdict (`lvVerdict(d)` with the P(sharp) pill, score distribution bar, and source subtitle) was buried underneath the Algorithms and Rules panel instead of anchoring the top of the sidebar.
3. **Display Maps Consolidation:** User directive: *"Let's add these to the display maps, and let's move the section with the score to the very top."* The 4 visual layers embedded inside the legacy card stack (`tiles`, `edges`, `points`, `raw_mask`) must be integrated directly into the `DISPLAY MAPS (NO SCORE)` section alongside `defocus`, `grain`, `band`, `tex`, and `alias` (total of 9 unified display maps).
4. **Rule Button Removal:** User directive update: *"Noise Ceiling and no-edge - remove the buttons. Requirements: Rules must NOT be clickable buttons. Remove interactive selection, no data-lr, no LR.sel toggle, no orange box drawn on canvas. Keep rules purely as informational status rows with status badges and hover tooltips."*
5. **Statistical Calibration Fix:** In `field/librows.py:589`, the `weak edge` warning threshold was erroneously coded as `tile <= 0.35`. On the calibrated 854-frame dataset, `fa_tile75` has $\mu = 0.2044$, median $= 0.2068$, and $\sigma = 0.0479$. An upper bound of $0.35$ represents $+3.04\sigma$, erroneously flagging $>99\%$ of healthy frames as `▲ weak edge`. It must be recalibrated to `0.16` (the lower 18th percentile, $\mu - 0.93\sigma$).

---

## 2. Complete Logic & Architecture Chains

### 2.1 The Control & UI Chain

#### 2.1.1 Sidebar Structure (`#libview .lvs`)
The sidebar column is reorganized into a strictly prioritized vertical flow:
```
#libview .lvs
├── .lvhead (Headline Score & Context)
│   ├── lvVerdict(d) [P(sharp) pill, score gradient bar, unsure/sharp labels, model subtitle]
│   ├── Fallback Warning Note (if d.fallback)
│   └── Region / Centre Note (if d.centre or d.points or d.subject)
├── .alr (Algorithms, Rules, Display Maps, Footer, Legend)
│   ├── <h4>Algorithms · {header}</h4>
│   │   └── Term Rows: afbox, rawdetail, edgewidth, rawnoise, greendetail, bandladder, resfilm
│   ├── <h4>Rules</h4>
│   │   └── Informational Rows: noceil, noedge (NO click selection, NO orange box)
│   ├── <h4>Display maps (no score)</h4>
│   │   └── 9 Visual Layer Rows: tiles, edges, points, defocus, grain, band, tex, alias, raw_mask
│   ├── .astat (Status Footer: detector, motion, model)
│   └── .aleg (Legend / Heat Map Status)
├── fwCard() (Fusion Weights Card - collapsible)
└── details.lvdet (Diagnostics & Deep Inspection)
    ├── lvDetails(d) (Full numeric breakdown, grid shift table, noise stats, outline blur)
    └── details.lvlegacy (Collapsed legacy feature cards, preserved for deep reference)
```

#### 2.1.2 Hotkey & Selection Lifecycle
- **Clicking a Term Row:** Selects the row (`LR.sel = id`), outlines its measurement area on `#vcanvas`, and computes/displays its heat map via `/api/libview/heat` if heat is toggled on (`LH.on`).
- **Clicking a Rule Row (`noceil`, `noedge`):** **No-op.** Rows are styled with `cursor: default`, lack `data-lr` attributes, have `area=None`, and never set `LR.sel`. The inline `?` button (`hb(r)`) remains active to toggle the explanatory brief (`abrief`).
- **Clicking a Display Map Row:** Selects the row (`LR.sel = rid`), outlines its evaluated region on `#vcanvas`, and simultaneously activates the visual layer overlay on **both** `#vcanvas` (clipped to the crop box) and `#libview .lvc` (Library View canvas). Clicking again deselects it (`LR.sel = ''`).
- **Keyboard Navigation (`Up` / `Down` arrows, `lrKey(dir)`):** Iterates over `lrRows()`. Because `lrRows()` filters by `r.area`, and rules have `area=None`, arrow keys smoothly navigate through Algorithms and Display Maps while skipping Rules.
- **Escape (`Esc`, `lrEsc()`):** Clears `LR.sel`, dismissing the active overlay and outline.

---

### 2.2 Dual-Canvas Rendering Hooks

The display maps pipeline must correctly paint overlays across two independent canvas targets:
1. **Target 1: Library View Canvas (`#libview .lvc canvas`)**
   - Driven by `lvDraw()` -> `lvLayers(ctx, z)` in crop-local coordinates.
   - Must check both persistent toggle `LV.lay[layer]` AND active selection `selLay = lrLayer(lrSelRow())`.
2. **Target 2: Main Viewer Canvas (`#vcanvas`)**
   - Driven by `drawFrame()` -> `lrDrawOn(ctx, z, fr)` in image coordinates inside the display transform.
   - Dims the rest of the image (`rgba(0,0,0,0.5)` with `evenodd` fill), outlines `lrBox(r)`, clips to the box, and renders the layer inside the crop.

#### Layer Rendering Matrix:
| Row ID | Display Name | Internal Layer ID | Canvas 1 (`lvLayers`) Mechanism | Canvas 2 (`lrDrawOn`) Mechanism |
| :--- | :--- | :--- | :--- | :--- |
| `tiles` | Tile Steepness | `'tiles'` | Evaluates `showTiles = L.tiles \|\| selLay === 'tiles'`. Renders multi-grid heat cells from `d.steep.tiles` / `lvHeatCells(d, vi)`. | Procedural renderer: clipped to `lrBox(r)`, translates to `(g.x0, g.y0)`, renders `lvHeatCells(d, vi)` and `d.steep.tiles`. |
| `edges` | Edge Outlines | `'edges_c'` / `'edges_n'` | `selLay` resolved via `ek = (LV.gate === 'n' ? 'edges_n' : 'edges_c')`. Blits `ek` bitmap via `lvBlit(ctx, ek)`. | `lrLayer` maps `edges` to `ek`. Blits `ek` bitmap via `lvBlit(ctx, ek)`. |
| `points` | Blur Points | `'points'` | Checks `L.points \|\| selLay === 'points'`. Blits `points` bitmap via `lvBlit(ctx, 'points')`. | Blits `points` bitmap via `lvBlit(ctx, 'points')`. |
| `defocus` | Defocus Map | `'defocus'` | Checks `L.defocus \|\| selLay === 'defocus'`. Calls `dfLayer(ctx, z, ...)`. | Calls `dfLayer(ctx, z, ...)`. |
| `grain` | Noise Map | `'grain'` | Checks `L.grain \|\| selLay === 'grain'`. Blits `grain` bitmap via `lvBlit(ctx, 'grain', 2)`. | Blits `grain` bitmap via `lvBlit(ctx, 'grain', 2)`. |
| `band` | Band Detail | `'band'` | Checks `L.band \|\| selLay === 'band'`. Blits `band` bitmap via `lvBlit(ctx, 'band')`. | Blits `band` bitmap via `lvBlit(ctx, 'band')`. |
| `tex` | Texture Map | `'tex2'` / `'tex3'` | Checks `tk = (LV.tb === 'b3' ? 'tex3' : 'tex2')`. Blits `tk` bitmap via `lvBlit(ctx, tk)`. | `lrLayer` resolves to `tk`. Blits `tk` bitmap via `lvBlit(ctx, tk)`. |
| `alias` | Alias Map | `'alias'` | Checks `L.alias \|\| selLay === 'alias'`. Blits `alias` bitmap via `lvBlit(ctx, 'alias')`. | Blits `alias` bitmap via `lvBlit(ctx, 'alias')`. |
| `raw_mask`| RAW Edge Mask | `'raw_mask'` | Checks `L.raw_mask \|\| selLay === 'raw_mask'`. Blits `raw_mask` bitmap via `lvBlit(ctx, 'raw_mask')`. | Blits `raw_mask` bitmap via `lvBlit(ctx, 'raw_mask')`. |

---

### 2.3 Data & API Chain

#### 2.3.1 `field/librows.py` Updates
1. **`LAYER_OF`:** Expanded to map all 9 display map IDs to their viewer layer tokens:
   ```python
   LAYER_OF = dict(
       tiles='tiles',
       edges='edges_c',
       points='points',
       defocus='defocus',
       grain='grain',
       band='band',
       tex='tex2',
       alias='alias',
       raw_mask='raw_mask',
   )
   ```
2. **`MAP_SCALE`:** Calibrated display scale tuples `(description, empty_end, full_end)` for progress bar positioning:
   ```python
   MAP_SCALE = dict(
       tiles=('fine tile steepness es_c50', 0.15, 0.32),
       edges=('outline edge steepness es_n50', 0.12, 0.30),
       points=('outline blur sigma px', 4.0, 0.6),  # 4.0 px (soft, left) to 0.6 px (sharp, right)
       defocus=('blur sigma, log scale', 16.0, 0.5),
       grain=('grain sigma', 8.0, 1.0),
       band=('Band detail hf_n', 0.0, 5.0),
       tex=('Texture tx', 0.2, 0.65),
       alias=('share of tiles with a reading', 0.0, 1.0),
       raw_mask=('edge coverage fraction γ', 0.0, 1.0),
   )
   ```
3. **`map_value(rid, v)`:** Value formatting and normalized bar position:
   ```python
   def map_value(rid, v):
       v = _num(v)
       if v is None:
           return None, '', None
       _, lo, hi = MAP_SCALE[rid]
       if rid == 'defocus':
           t = (math.log(max(v, 1e-3)) - math.log(lo)) / (math.log(hi) - math.log(lo))
       else:
           t = (v - lo) / (hi - lo)
       txt = (
           f'{100 * v:.0f} %'
           if rid in ('alias', 'raw_mask')
           else f'σ {v:.2f}'
           if rid == 'grain'
           else f'{v:.1f} px'
           if rid == 'defocus'
           else f'{v:.2f} px'
           if rid == 'points'
           else f'{v:.3f}'
           if rid in ('tiles', 'edges')
           else f'{v:.2f}'
       )
       return v, txt, min(1.0, max(0.0, t))
   ```
4. **Display Maps Sequence & Raw Guard:**
   In `build()`:
   ```python
   is_raw = bool(geom.get('crop') or (fr.get('file') and fr['file'].lower().endswith('.cr3')))
   for rid, name in (
       ('tiles', 'Tile Steepness'),
       ('edges', 'Edge Outlines'),
       ('points', 'Blur Points'),
       ('defocus', 'Defocus Map'),
       ('grain', 'Noise Map'),
       ('band', 'Band Detail'),
       ('tex', 'Texture Map'),
       ('alias', 'Alias Map'),
       ('raw_mask', 'RAW Edge Mask'),
   ):
       mv, mtxt, mbar = map_value(rid, None if maps_why else (maps or {}).get(rid))
       raw_only = rid in ('alias', 'raw_mask')
       state = 'off' if (raw_only and not is_raw) else ('ok' if (box or zone is not None) and not maps_why else 'off')
       why = (
           'CR3 RAW only'
           if (raw_only and not is_raw)
           else maps_why
           if maps_why
           else ('' if mv is not None else MAP_WHY)
           if (box or zone is not None)
           else 'the frame has no AF box'
       )
       rows.append(
           dict(
               id=rid,
               name=name,
               group='map',
               weight=None,
               weight_why=None,
               contrib=None,
               value=mv,
               value_txt=mtxt,
               bar=mbar,
               scale=f'bar: {MAP_SCALE[rid][0]}, {MAP_SCALE[rid][1]:g} to {MAP_SCALE[rid][2]:g}',
               z=None,
               state=state,
               why=why,
               layer=LAYER_OF[rid],
               area=map_areas.get('defocus' if rid == 'defocus' else 'crop'),
           )
       )
   ```

#### 2.3.2 Rules De-Interactivity & Weak Edge Fix in `field/librows.py`
1. **Rule Rows `area=None`:**
   - In `noceil` row definition: change `area=A('raw_box') or A('box')` to `area=None`.
   - In `noedge` row definition: change `area=A('raw_box') or A('box')` to `area=None`.
2. **`weak edge` Threshold Fix:**
   ```python
   tile = _num(feats.get('fa_tile75'))
   noedge_state = (
       'fired'
       if noedge
       else 'warn'
       if (tile is not None and tile <= 0.16)
       else 'pass'
       if (single or zone is not None)
       else 'off'
   )
   noedge_badge = 'no edge' if noedge else 'weak edge' if (tile is not None and tile <= 0.16) else 'edges ok'
   rows.append(
       dict(
           id='noedge',
           name='No-Edge Rule',
           group='rule',
           weight=None,
           weight_why=None,
           contrib=None,
           value=tile,
           value_txt=f'edge steepness {tile:.3f}' if tile is not None else 'no edge tile',
           z=None,
           state=noedge_state,
           why=merged.NOEDGE_WHY
           if noedge
           else (
               f'weak edge tile steepness {tile:.3f}'
               if (tile is not None and tile <= 0.16)
               else 'a measurable edge tile'
           )
           if (single or zone is not None)
           else 'the Fusion Score reads the AF box of single-box frames, or the Subject Fusion zone',
           badge=noedge_badge if (single or zone is not None) else None,
           area=None,
           layer=None,
       )
   )
   ```

#### 2.3.3 `af_viewer.py:map_numbers` Expansion
Extract cached features for the newly added display maps with fallback to stored row attributes:
```python
@staticmethod
def map_numbers(p, s, row, fr):
    out = {}
    key = s + ('|raw' if p.lower().endswith('.cr3') else '') + ('' if subject_cpu.REJECT else '|norej')
    with LIBVIEW.lock:
        res = LIBVIEW.d.get(key)
    if res:
        feat = res.get('feat') or {}
        for rid, k in (
            ('band', 'hf_n'),
            ('tex', 'tx'),
            ('grain', 'noise_sigma'),
            ('tiles', 'es_c50'),
            ('edges', 'es_n50'),
            ('points', 'ob_med'),
        ):
            v = feat.get(k)
            if v is None and k == 'noise_sigma':
                v = (res.get('dbg') or {}).get('noise_sigma')
            if isinstance(v, (int, float)) and math.isfinite(v):
                out[rid] = v
        al = res.get('alias')
        if al:
            out['alias'] = al['share']

    # Fallbacks from stored analysis row and frame when res was evicted or pending:
    if 'tiles' not in out:
        v = _num(row.get('lib_es_c50') if row else None) or _num(fr.get('fa_tile75') if fr else None)
        if v is not None:
            out['tiles'] = v
    if 'edges' not in out:
        v = _num(row.get('lib_es_n50') if row else None)
        if v is not None:
            out['edges'] = v
    if 'points' not in out:
        v = _num(row.get('lib_ob_med') if row else None) or _num(fr.get('fa_ob') if fr else None)
        if v is not None:
            out['points'] = v
    
    # RAW Edge Mask coverage gamma:
    gamma = _num(row.get('raw_gamma') if row else None)
    if gamma is None and fr:
        gamma = _num(fr.get('raw_gamma'))
    if gamma is not None:
        out['raw_mask'] = gamma

    box = parse_box(row.get('mbox') or '') or parse_box(row.get('af_boxes') or fr.get('af_boxes') or '')
    if box:
        from field import defocusview
        lay = DEFOCUSVIEWS.peek((s, tuple(box), defocusview.MARGIN))
        if lay is None:
            k = hashlib.sha1(
                f'{DV_V}:{s}:{",".join(f"{v:.1f}" for v in box)}:{defocusview.MARGIN}'.encode()
            ).hexdigest()[:20]
            try:
                with open(os.path.join(CACHE_DIR, 'defocus_view', k + '.json'), encoding='utf-8') as f:
                    lay = json.load(f)
            except (OSError, ValueError):
                lay = None
        if lay and lay.get('box_p50') is not None:
            out['defocus'] = lay['box_p50']
    return out
```

---

## 3. Detailed Instructions for Sparrow (The Coder)

### File 1: `field/librows.py`
1. Update `LAYER_OF` dictionary at line 24 to include `'tiles': 'tiles'`, `'edges': 'edges_c'`, `'points': 'points'`, and `'raw_mask': 'raw_mask'`.
2. Update `MAP_SCALE` dictionary at line 32 to include scales for `tiles`, `edges`, `points`, and `raw_mask`.
3. Update `map_value` at line 213: add specific formatting branches for `raw_mask`, `points`, `tiles`, and `edges`.
4. In `build()` around line 580:
   - In `noceil` row dictionary: set `area=None`.
   - In `noedge` condition and row dictionary (lines 585-618):
     * Change `tile <= 0.35` to `tile <= 0.16` in `noedge_state`, `noedge_badge`, and `why`.
     * Set `area=None`.
5. In `build()` loop at line 621:
   - Loop over all 9 maps: `tiles`, `edges`, `points`, `defocus`, `grain`, `band`, `tex`, `alias`, `raw_mask`.
   - Determine `is_raw` and assign `state='off'` and `why='CR3 RAW only'` for `alias` and `raw_mask` on non-CR3 frames.

### File 2: `af_viewer.py`
1. In `map_numbers(p, s, row, fr)` at line 6544:
   - Extract `es_c50`, `es_n50`, and `ob_med` from `feat`.
   - Add fallbacks for `tiles`, `edges`, and `points` from `row` and `fr`.
   - Extract `raw_gamma` from `row` or `fr` for `raw_mask`.

### File 3: `viewer/index.html`
1. **Reorganize `#libview .lvs` in `lvSide(d)` and `lvRender()`:**
   - In `lvSide(d)` (line 11034):
     * Render `.lvtop` at the very beginning containing `lvVerdict(d)` and the fallback/centre notes.
     * Render `lrPanel()` directly below the verdict section.
     * Render `fwCard()`.
     * Inside `details.lvdet`, render `lvDetails(d)`. If desired, place the legacy card stack (`LV_ROWS.map(...)`) inside an inner collapsible `<details class="lvlegacy"><summary>Legacy feature cards</summary>...` block.
     * Remove the standalone `LV_ROWS.map(...)` cards and `.lgb2` from the main flow.
   - In `lvRender()` (line 10484):
     * Change `$('#libview .lvs').innerHTML = lrPanel() + lvSide(d);` to `$('#libview .lvs').innerHTML = lvSide(d);`.
2. **De-Interactivate Rules in `lrPanel()` (line 11438):**
   - For rule rows, do NOT attach `att(r)` (no `data-lr`).
   - Add CSS class `noarea` and `rule` to rule rows.
   - Ensure rule hover tooltip does NOT include `"click: outline on image"`.
   - Keep the `?` help button (`hb(r)`) attached to rule rows so briefs can still be inspected.
3. **Expand `LR_BRIEF` (line 11357):**
   - Add briefs for `tiles`, `edges`, `points`, and `raw_mask`.
4. **Dynamic Layer Resolution & Fetching:**
   - Update `lrLayer(r)` (line 11507):
     ```javascript
     const lrLayer = r => {
       if (!r?.layer) return null;
       if (r.layer === 'tex2' && LV.tb === 'b3') return 'tex3';
       if (r.layer === 'edges' || r.layer === 'edges_c') return LV.gate === 'n' ? 'edges_n' : 'edges_c';
       return r.layer;
     };
     ```
   - In `lvNeeded(d, want)` (line 10314):
     * Avoid fetching nonexistent tile URL by checking `rl !== 'tiles'`:
       `if (rl && rl !== 'defocus' && rl !== 'tiles' && !n.includes(rl)) n.push(rl);`
5. **Dual-Canvas Overlay Rendering:**
   - In `lvLayers(ctx, z)` (line 11252):
     * `tiles`: define `const showTiles = L.tiles || selLay === 'tiles';` and gate tile rendering on `showTiles`.
     * `edges`: gate on `(L.edges || selLay === ek || selLay === 'edges') && lvHas(ek)`.
     * `points`: gate on `(L.points || selLay === 'points') && lvHas('points')`.
     * `raw_mask`: gate on `(L.raw_mask || selLay === 'raw_mask') && lvHas('raw_mask')`.
   - In `lrDrawOn(ctx, z, fr)` (line 11510):
     * Add procedural rendering branch for `ly === 'tiles'` using `lvHeatCells(d, vi)` and `d.steep.tiles` clipped to `lrBox(r)`.
     * For bitmap layers (`edges_c`/`edges_n`, `points`, `raw_mask`), `lvBlit(ctx, ly)` handles them automatically.

---

## 4. Verification & Validation Protocol for Woodpecker (QA)

1. **Sidebar Layout & Visual Hierarchy:**
   - Open Library View (`V`).
   - Verify that the top of `#libview .lvs` shows the P(sharp) verdict pill, score bar, and source subtitle.
   - Verify that Algorithms appears immediately underneath the verdict.
   - Verify that Rules appears under Algorithms.
   - Verify that Display maps appears under Rules with 9 rows.
   - Verify that Details is collapsed at the bottom, and the main sidebar flow is clean with no redundant card stack.
2. **Rule De-Interactivity Check:**
   - Hover over `Noise Ceiling` and `No-Edge Rule`. Verify cursor is default pointer.
   - Click directly on `Noise Ceiling` or `No-Edge Rule`. Verify **NO orange box** is drawn on `#vcanvas` or `#libview .lvc`.
   - Click the `?` button on `Noise Ceiling` and `No-Edge Rule`. Verify the inline brief opens smoothly.
3. **Dual-Canvas Overlay Matrix:**
   - Click each of the 9 Display Maps in turn:
     1. `Tile Steepness` (`tiles`): Verify heat tiles render on both canvases.
     2. `Edge Outlines` (`edges`): Verify cyan/orange outlines render on both canvases.
     3. `Blur Points` (`points`): Verify blur points render on both canvases.
     4. `Defocus Map` (`defocus`): Verify defocus map renders on both canvases.
     5. `Noise Map` (`grain`): Verify noise map renders on both canvases.
     6. `Band Detail` (`band`): Verify band detail renders on both canvases.
     7. `Texture Map` (`tex`): Verify texture map renders on both canvases.
     8. `Alias Map` (`alias`): Verify magenta alias grid renders on both canvases (CR3 only).
     9. `RAW Edge Mask` (`raw_mask`): Verify green edge mask renders on both canvases (CR3 only).
   - Press `Esc`. Verify the overlay and selection outline dismiss cleanly.
4. **Weak-Edge Rule Calibration Verification:**
   - Inspect a folder of normal, sharp CR3 frames.
   - Verify that normal frames with `tile ~ 0.20` show `✓ edges ok` (pass state), NOT `▲ weak edge`.
   - Verify that only heavily blurred frames with `tile <= 0.16` show `▲ weak edge`.

---

## 5. Architectural Verdict
- **Logic Integrity:** All control, data, and visual display chains are fully unified and coherent.
- **Rule Coherence:** Rules are restored to non-interactive status monitors; visual layers are consolidated into display maps.
- **Ready for Implementation:** Sparrow may proceed with code implementation according to the specifications in Section 3.
