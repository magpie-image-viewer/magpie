Written by a Gemini session (2026-10-15..17), unreviewed; claims unverified.

# Architecture & Logic Chain Audit: Burst AF Box Handling and Library View Visualizations

**Date**: 2026-10-16  
**Auditor**: Gemini session
**Base Commit**: `a987ab8` (*Propagate zone AF mode through burst, viewer, and library models*)  
**Scope**:
1. Bug 1: `burst.py:251` crash in `_outside_change` on multi-box / semicolon-separated `af_boxes` strings.
2. Bug 2: Library View visualizations for non-display algorithms failing or appearing non-functional.

---

## 1. Executive Summary

| Issue | Severity | Root Cause | Key Affected Files |
|---|---|---|---|
| **Bug 1: Burst `_outside_change` Crash** | `break` | Naive `r.af_boxes.split(',')` fails when `af_boxes` contains semicolons (`322;502`). Compounded by `fastframe.py:306` writing all 1053 camera grid boxes to `af_boxes` on single-point detections, and commit `a987ab8` enabling `zone` frames in `box_behaviour`. | `field/burst.py:251`, `field/fastframe.py:306,327`, `af_viewer.py:4496` |
| **Bug 2: Non-Display Algorithm Visualizations** | `break` / `drift` | Heat visualization (`GET /api/libview/heat`) is gated behind `LH.on`, which defaults to `false` (`viewer/index.html:11509`). Selecting an algorithm outlines the box but paints nothing inside unless Shift+W is pressed. Furthermore, `lhDraw` only renders to `#vcanvas` (never `#libview .lvc`), Band Ladder is hardcoded as `outline` only, and `greendetail` fails if `fr.get('raw_a_used')` is missing due to lack of fallback. | `viewer/index.html:11484,11506,11509,11524`, `af_viewer.py:6369`, `field/libheat.py:313,321` |

---

## 2. Bug 1: Burst `_outside_change` AF Box Handling

### 2.1 Trace of the Failure Mechanism

In `magpie/af_viewer.py:2899`:
```python
fr = zone_rows(B.analyse(df))
```
`B.analyse` invokes `box_behaviour(df)` in `magpie/field/burst.py:435`.

In commit `a987ab8`, line 216 was changed to admit `zone` mode:
```python
if r.af_mode not in ('single', 'zone'):
    anchor, run, prev = None, 0, None
    continue
```
When two consecutive frames have identical `af_boxes` strings (`r.af_boxes == p.af_boxes` at line 227), `box_behaviour` evaluates the freeze / frame change metric at line 232:
```python
oc = _outside_change(anchor, r)
```
Inside `_outside_change(a, r, thr=6.0)` at `magpie/field/burst.py:251`:
```python
x0, y0, x1, y1 = (float(v) for v in r.af_boxes.split(','))
```

If `r.af_boxes` contains multiple boxes separated by semicolons (e.g., `'100,200,300,322;502,600,700,800'`):
1. `r.af_boxes.split(',')` splits on commas only.
2. The 4th element is `'322;502'`.
3. `float('322;502')` raises `ValueError: could not convert string to float: '322;502'`.
4. If `r.af_boxes` has empty or missing boxes, or fewer than 4 values, `split(',')` raises `ValueError: not enough values to unpack` or `ValueError: too many values to unpack`.
5. If `r.af_boxes` is `None` or float `NaN`, `split(',')` raises `AttributeError: 'float' object has no attribute 'split'`.

### 2.2 Semicolon Parsing Contrast

Across the codebase, box strings formatted as `'x0,y0,x1,y1;x0,y0,x1,y1;...'` are handled using a two-tier delimiter approach (`;` first for boxes, then `,` for coordinates):

1. **`magpie/field/burst.py:121-124` (`_boxes`)**:
   ```python
   def _boxes(s):
       if not isinstance(s, str) or not s:
           return []
       return [tuple(map(float, b.split(','))) for b in s.split(';')]
   ```
2. **`magpie/field/burst.py:172` (`box_geometry`)**:
   ```python
   b = _boxes(s) or _boxes(m)
   if len(b) == 1:
       x0, y0, x1, y1 = b[0]
       ...
   ```
3. **`magpie/af_viewer.py:1226-1232` (`parse_box`)**:
   ```python
   def parse_box(s):
       try:
           v = [float(x) for x in str(s).split(';')[0].split(',')]
           return v if len(v) == 4 else None
       except ValueError:
           return None
   ```
4. **`magpie/field/libview.py:120`**:
   ```python
   b = [int(v) for v in str(row.get('af_boxes') or row.get('mbox') or '').split(';')[0].split(',')]
   ```
5. **`magpie/field/rawgate.py:164`**:
   ```python
   b = [int(round(float(v))) for v in str(src).split(';')[0].split(',')]
   ```
6. **`magpie/viewer/index.html:5769` (`parseBoxes`)**:
   ```javascript
   function parseBoxes(s) { return (s || '').split(';').filter(Boolean).map(b => b.split(',').map(Number)); }
   ```

`field/burst.py:251` was the **only** runtime site in the repository attempting a bare `.split(',')` on `r.af_boxes` without semicolon splitting.

### 2.3 Compounding Generator Bug in `fastframe.py`

Tracing how semicolon-delimited `af_boxes` entered single-mode rows reveals a critical bug introduced in commit `db34c31` in `magpie/field/fastframe.py:305-307`:
```python
if mode == 'single':
    row['af_boxes'] = ';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in boxes)
    row['focus_pts'] = ''
```
In `_use_box(boxes, focus_pts, W, H)` (`field/fastframe.py:139-152`):
- When the camera records all valid sensor AF points (e.g., Canon EOS R5 Mark II provides 1053 AF points in `boxes`), and exactly one point is in focus (`len(use) == 1`), `_use_box` assigns `mode = 'single'` and `use = [boxes[focus_pts[0]]]`.
- At line 306, `row['af_boxes']` was joined over `boxes` (all 1053 camera points!) instead of `use` (the single in-focus point).
- Furthermore, at line 327:
  ```python
  ib = tuple(int(round(v)) for v in (boxes[0] if mode == 'single' else mbox))
  ```
  `boxes[0]` took the top-left sensor coordinate instead of `use[0]`.
- Identical issue exists in `magpie/af_viewer.py:4496`:
  ```python
  af_boxes=';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in boxes) if mode == 'single' else ''
  ```

Additionally, in `magpie/field/burst.py:172` (`box_geometry`):
```python
b = _boxes(s) or _boxes(m)
```
If `s` (`af_boxes`) contains 1053 points, `_boxes(s)` is non-empty with length 1053. The Python `or` short-circuits, ignoring `m` (`mbox`, which is the single valid bounding box). `len(b) == 1` fails, causing `box_cx`, `box_cy`, `box_w`, `box_h` to become `NaN`.

### 2.4 Recommended Specification & Fix

1. **In `magpie/field/burst.py:243-256` (`_outside_change`)**:
   Safely parse boxes using `_boxes`, fallback to `r.get('mbox')`, and mask out descriptor cells for all boxes:
   ```python
   def _outside_change(a, r, thr=6.0):
       """share of the whole-frame descriptor cells outside the box (and a one-cell
       margin) whose grey level changed by > thr since frame a"""
       A, C = a.get('gdesc'), r.get('gdesc')
       if not isinstance(A, (list, np.ndarray)) or not isinstance(C, (list, np.ndarray)) or len(A) != len(C):
           return np.nan
       gw, gh = 32, 22
       A, C = np.asarray(A, float).reshape(gh, gh), np.asarray(C, float).reshape(gh, gh)
       boxes = _boxes(r.get('af_boxes')) or _boxes(r.get('mbox'))
       if not boxes or not r.get('img_w') or not r.get('img_h'):
           return np.nan
       cw, ch = r.img_w / gw, r.img_h / gh
       m = np.ones((gh, gw), bool)
       for x0, y0, x1, y1 in boxes:
           m[max(0, int(y0 // ch) - 1) : int(y1 // ch) + 2, max(0, int(x0 // cw) - 1) : int(x1 // cw) + 2] = False
       return float((np.abs(C - A)[m] > thr).mean()) if m.any() else np.nan
   ```

2. **In `magpie/field/burst.py:121-125` (`_boxes`)**:
   Harden `_boxes` against malformed or trailing delimiters:
   ```python
   def _boxes(s):
       if not isinstance(s, str) or not s:
           return []
       out = []
       for b in s.split(';'):
           if not b.strip():
               continue
           try:
               v = [float(x) for x in b.split(',')]
               if len(v) == 4:
                   out.append(tuple(v))
           except (ValueError, TypeError):
               continue
       return out
   ```

3. **In `magpie/field/burst.py:172` (`box_geometry`)**:
   If `_boxes(s)` has length > 1, check `_boxes(m)` if it has length 1:
   ```python
   bs, bm = _boxes(s), _boxes(m)
   b = bs if len(bs) == 1 else (bm if len(bm) == 1 else bs)
   ```

4. **In `magpie/field/fastframe.py:306, 327` and `af_viewer.py:4496`**:
   Replace `boxes` with `use` when `mode == 'single'`:
   - `fastframe.py:306`: `row['af_boxes'] = ';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in use)`
   - `fastframe.py:327`: `ib = tuple(int(round(v)) for v in (use[0] if mode == 'single' else mbox))`
   - `af_viewer.py:4496`: `af_boxes=';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in use) if mode == 'single' else ''`

---

## 3. Bug 2: Library View Visualizations for Non-Display Algorithms

### 3.1 Display Maps vs Non-Display Algorithms Architecture

In the Library View sidebar (`magpie/viewer/index.html`):

| Characteristic | Display Maps (Band Detail, Texture, Alias, Defocus, Noise Map) | Non-Display Algorithms (Box Edges, RAW Detail, Edge Width, RAW Noise, Green Detail, Band Ladder) |
|---|---|---|
| **Panel Group** | `r.group === 'map'` ("Display maps (no score)") | `r.group === 'term'` ("Algorithms") |
| **Layer Property** | Has `r.layer` (e.g. `'tex2'`, `'grain'`, `'alias'`, `'defocus'`) | `r.layer` is `null` / undefined |
| **Source Data** | Pre-rendered raster layers returned in main `/api/libview` JSON reply | Dynamically fetched on demand via `GET /api/libview/heat` |
| **Activation Gate** | **Ungated**: clicking the row immediately draws the layer bitmap via `lrDrawOn` (`viewer/index.html:11475-11482`) | **Strictly gated**: requires `lhRow()` -> requires `LH.on === true` (`viewer/index.html:11512`) |
| **Default State** | Visualizes immediately on row selection | **Invisible by default**: `LH.on` defaults to `false` (`viewer/index.html:11509`) |

### 3.2 Root Causes for Visualization Failure

#### Root Cause A: Gating & Default State in `viewer/index.html`
- In `magpie/viewer/index.html:11509`:
  ```javascript
  const LH = { on: !!store.get('lvheat', false), c: new Map(), tok: 0 };
  ```
- In `magpie/viewer/index.html:11510-11513`:
  ```javascript
  const lhRow = () => {
    const r = lrSelRow();
    return r && r.group === 'term' && LH_ROWS[r.id] && LH.on && scoresOn() ? r : null;
  };
  ```
- In `magpie/viewer/index.html:11521-11524`:
  ```javascript
  function lhEnsure() {
    const r = lhRow(); if (!r) return;
  ```
- In `magpie/viewer/index.html:11484-11489` (`lrDrawOn`):
  ```javascript
  if (lhRow()) {
    ctx.save();
    ctx.beginPath(); ctx.rect(x0, y0, x1 - x0, y1 - y0); ctx.clip();
    lhDraw(ctx, z);
    ctx.restore();
  }
  ```
Because `LH.on` is stored as `false` by default:
1. When a user clicks "RAW Detail", `lrSelect(id)` calls `lrRefresh()` which calls `lhEnsure()`.
2. `lhRow()` returns `null`.
3. `lhEnsure()` aborts immediately. No request to `/api/libview/heat` is dispatched.
4. `lrDrawOn` skips `lhDraw(ctx, z)`. Only the empty yellow bounding box (`ctx.strokeRect`) is drawn.
5. `lhLegend()` at line 11600 returns `''` because `!LH.on`. The panel footer displays no color ramp, no scale, and no explanation.
6. The user experiences clicking an algorithm row as completely dead/broken.

#### Root Cause B: Canvas Target Disconnect
- `lhDraw(ctx, z)` is called **only** in `lrDrawOn` at `viewer/index.html:11487`.
- `lrDrawOn` is passed to `drawFrame($('#vcanvas'), ...)` (`viewer/index.html:8302-8306`), which is the main stage canvas.
- In `side` mode (the default Library View layout), the user's focus is on the right-hand panel `#libview .lvc canvas` (the cropped inspection canvas).
- `#libview .lvc canvas` is painted by `lvDraw()` (`viewer/index.html:11202-11237`) calling `lvLayers(ctx, z)` (`viewer/index.html:11239-11285`).
- `lvLayers` **never** calls `lhDraw`. Even when Heat is on, `#libview .lvc` canvas shows only base crop layers, while the heat map renders exclusively on `#vcanvas` on the left.

#### Root Cause C: Backend Noise Line Fallback Defect for Green Detail
- In `magpie/af_viewer.py:6369`:
  ```python
  ab = (fr.get('raw_a_used'), row.get('raw_bg'))
  ```
- For `rawdetail` and `edgewidth`: `field/libheat.py:152,191` calls `rawgate.noise_of(row)`. When `raw_a_used` is missing or NaN, `rawgate.noise_of` safely uses the sensor ISO slope fallback (`a_fall = iso * DEFAULT_SLOPE_FACTOR`).
- For `greendetail`: `field/libheat.py:321` enforces:
  ```python
  if not (ab and ref.get('ab') and all(v is not None and math.isfinite(v) for v in (*ab, *ref['ab']))):
      raise Off('the frame or its reference has no noise line')
  ```
  `af_viewer.py:6369` fails to invoke `rawgate.noise_of(row)` when `fr.get('raw_a_used')` is None or NaN. If the frame is not yet scored, or if scoring crashed on Bug 1, `fr` is `{}` and `ab` contains `None`. `greendetail` immediately aborts with `Off('the frame or its reference has no noise line')`.

#### Root Cause D: Band Ladder Hardcoded as "Outline Only"
- In `magpie/field/libheat.py:313-314`:
  ```python
  if rid == 'bandladder':
      out = dict(kind='outline', info='outline only, no heat', ms=0.0)
  ```
- In `magpie/viewer/index.html:11506`:
  ```javascript
  const LH_ROWS = { afbox: 'tiles', rawdetail: 'smooth', edgewidth: 'dots', rawnoise: 'flat', greendetail: 'delta', bandladder: 'outline' };
  ```
- In `magpie/viewer/index.html:11524`:
  ```javascript
  if (LH.c.has(k) || r.state === 'off' || LH_ROWS[r.id] === 'outline') return;
  ```
- In `magpie/viewer/index.html:11554-11596` (`lhDraw`):
  There is no branch for `kind === 'outline'`.
- In `magpie/viewer/index.html:11612` (`lhLegend`):
  `if (k === 'outline') t = 'Outline only: this row has no map.';`
Band Ladder has no 2D spatial heatmap in C++ sharplib (`sharp_raw_mosaic_band_ladder` computes 5 scalar band energies $E_0..E_4$ for the 288 px zone). Because `LH_ROWS['bandladder'] === 'outline'`, `lhEnsure` does not even fetch, and the user receives only an unadorned rectangle with "Outline only: this row has no map."

#### Root Cause E: AF Mode & Subject Mode Dynamics
- **Single-box mode**: Works cleanly for `afbox`, `rawdetail`, `edgewidth`, `rawnoise`. `greendetail` works if burst registration succeeded.
- **Zone mode (`af_mode == 'zone'`)**: `rawgate._box(row)` at line 169 supports `zone` via `mbox`. The RAW algorithms operate on the zone box.
- **Subject mode (`mode=subject`)**: `libview_basis` provides the Subject Fusion zone as `af_boxes`. `afbox`, `rawdetail`, `edgewidth`, `rawnoise` visualize the Subject Fusion zone. However, `greendetail` and `bandladder` have no registration for arbitrary subject boxes ("registration reads the AF box"), returning `Off`.

---

## 4. Intended & Cleanest UX Architecture

### 4.1 Auto-Activation of Visualizations on Selection
- **Flawed current model**: User selects algorithm -> must also know to press Shift+W or toggle toolbar "Heat" button. If toggle is off, clicking algorithm rows appears broken.
- **Clean intended model**:
  1. Default `LH.on` to `true`: `const LH = { on: !!store.get('lvheat', true), c: new Map(), tok: 0 };` (in `viewer/index.html:11509`).
  2. When any algorithm row under "Algorithms" is clicked, its measurement map is automatically requested via `lhEnsure()` and rendered inside the bounding box.
  3. The toolbar "Heat" button and Shift+W shortcut remain available as an override toggle to turn heat maps off if the user explicitly wants only geometry outlines.
  4. The panel footer (`lhLegend()`) is always rendered for selected algorithm rows, displaying loading state, color ramps, units, and diagnostics.

### 4.2 Dual-Canvas Rendering
To make visualizations visible where the user is looking:
1. `#vcanvas` (main image stage): continues to render `lhDraw(ctx, z)` within the image space.
2. `#libview .lvc canvas` (crop view canvas): `lvLayers(ctx, z)` should integrate `lhDraw(ctx, z)` (or blit the heat overlay transformed to crop coordinates) so that in `side` and `panel` modes, the zoomed crop directly displays the algorithm heat map.

### 4.3 Band Ladder Visualization
Since Band Ladder measures energy across five octave bands in the 288 px zone (`ba`) centered within the 512 px registered crop (`ga`):
1. **Canvas overlay**: Draw both the registered crop boundary (`ga`, dashed outline) and the Band Ladder active zone (`ba`, solid yellow outline), clearly distinguishing the context window from the measurement zone.
2. **Footer / Legend breakdown**: Present the 5-octave ladder values ($E_0..E_4$ and relative contrast logs $x_0..x_4$) in `lhLegend()`, showing the energy distribution across octaves rather than a blank "Outline only".

### 4.4 Robust Fallbacks for Noise Slope and Registration
1. In `af_viewer.py:6369`, resolve missing `raw_a_used` via `rawgate.noise_of(row)`:
   ```python
   a_used = fr.get('raw_a_used')
   if a_used is None or not (isinstance(a_used, (int, float)) and math.isfinite(a_used)):
       a_used, _ = rawgate.noise_of(row)
   bg_used = row.get('raw_bg') or fr.get('raw_bg')
   ab = (a_used, bg_used)
   ```
2. When a frame is not yet scored or scoring failed, `af_viewer.py` and `libheat.py` return a clean, descriptive diagnostic: `dict(ok=False, why='scoring pending or failed on this folder')` rather than obscure internal errors.

---

## 5. Summary of Recommended Code Fixes for Sparrow

1. `magpie/field/burst.py:251`:
   Replace naive `r.af_boxes.split(',')` in `_outside_change` with `_boxes(r.get('af_boxes')) or _boxes(r.get('mbox'))` and iterate over all boxes.
2. `magpie/field/burst.py:121-125`:
   Harden `_boxes(s)` with try/except and strip empty entries.
3. `magpie/field/burst.py:172`:
   In `box_geometry`, allow `_boxes(m)` when `_boxes(s)` has length > 1 and `_boxes(m)` has length 1.
4. `magpie/field/fastframe.py:306, 327`:
   Replace `boxes` with `use` when `mode == 'single'` so `af_boxes` contains only the active single box.
5. `magpie/af_viewer.py:4496`:
   Replace `boxes` with `use` when `mode == 'single'`.
6. `magpie/af_viewer.py:6369`:
   Use `rawgate.noise_of(row)` fallback for `a_used` when `fr.get('raw_a_used')` is missing or non-finite.
7. `magpie/viewer/index.html:11509`:
   Change `LH.on` default to `true` (`store.get('lvheat', true)`).
8. `magpie/viewer/index.html:11524, 11612`:
   Remove hard suppression of `bandladder` and render dual-rect outline (crop + zone) and octave ladder summary.
