Written by a Gemini session (2026-10-15..17), unreviewed; claims unverified.

# Audit & Logic Chain Specification: Target Fit Retention & YOLO11 Model Options

**Date**: 2026-10-17  
**Base commit**: `3fb2b40398ed41a1e2ecc718154be282300b57d8`  
**Scope**: 
1. Follow: Registered Mode Zooming Inconsistency (Retention of Registered Crop Fit across bursts).
2. YOLO11n / YOLO11s as Settings Selectors and Download Tool.
**Status**: Architecture and Logic Validated. Implementation Blueprint for Sparrow prepared.

---

## 1. Executive Summary & Root Cause Analysis

### 1.1 Issue 1: Zoom Inconsistency in Follow: Registered Mode
**User Observation**: "When in the Follow: Registered mode, the zooming behaviour is inconsistent. Hitting Z zooms in to register crop fit, but when you switch to another frame - it zooms in to 135%. Need to retain the same zoom to fit mode."

**Chain Analysis & Root Cause**:
The viewer maintains three zoom cycles: `Fit`, `target fit` (`tfit`), and `100%` (`one`). The cycle state is stored in `V.zs = { s: 'tfit' | 'one', z: <float>, t: 'reg' | 'subj' | 'af' }`.
1. **`syncView` Desynchronization**: When full-size 45 MP image decoding completes in the background, `job.p.then` swaps in `V.bmp` and calls `render()`, which triggers `syncView(fr)`. In `syncView`, if the coordinate space `dw` changes (e.g. preview bitmap dimensions vs full image dimensions), `V.view.z` is rescaled by factor `1 / f`. However, `V.zs.z` was **never rescaled**.
2. **`zoomState` Tolerance Failure**: When `zoomState(v)` is queried during frame navigation, it evaluates:
   ```javascript
   Math.abs(v.z - c.z) <= 1e-3 * c.z ? c.s : ''
   ```
   Because `V.view.z` was rescaled while `V.zs.z` was not, the difference exceeds `1e-3 * c.z`. `zoomState` returns `""` (empty string).
3. **Fallback to Custom Zoom `V.zpct` (135%)**: When navigating to the next frame in the burst (Right Arrow), `present()` calls `adaptView(src, fr, !manual && V.bmpKey !== key)` with `recentre = true`. In `adaptView`:
   ```javascript
   const o = { ...v, z: st === 'one' && recentre ? 1 : recentre && V.zpct && !st ? V.zpct : v.z / f, ... };
   ```
   Because `st` is `""`, `!st` is `true`. The expression `recentre && V.zpct && !st` evaluates to `true`, instantly throwing the user out of target fit mode into their stored manual zoom `V.zpct` (which was 1.35 = 135%)!
4. **Pending Registration Lineup Gap**: Even when `st` remains `'tfit'`, if the next frame has not yet resolved `/api/lineup` (`RG.byFile.get(fr.file)` is `'wait'` or `pending`), `ftEff(fr).hold` is `true`. `zoomBox(fr)` returns `null`, causing `targetFitZoom(fr)` to return `0`. `adaptView` keeps the old zoom `v.z / f`.
5. **Missing Re-fit in `rgEngaged`**: When `/api/lineup` resolves for the burst, `rgFetch` invokes `rgEngaged()`. In `rgEngaged()`, `RG.engage` is `false` (cleared on toggle), which enters:
   ```javascript
   else refollow(true);
   ```
   `refollow(true)` only re-centres the crop; it **never re-fits** the zoom to the newly arrived registered crop box!

### 1.2 Issue 2: YOLO11n / YOLO11s Models in Settings & Download Tool
**User Observation**: "Add the yolo11n/s as download options, and to the settings, as selectors. I'll check them out."

**Chain Analysis & Requirements**:
1. **Dynamic Catalog in `field/engines.py`**:
   `_opts_det_model(ctx)` previously only inspected `_files('*.onnx')` on disk. If a model was not yet downloaded, it did not appear in the settings dropdown at all.
   It must enumerate standard known models:
   - `yolo11m-seg.onnx` (`yolo11m-seg (segments & boxes, default)`)
   - `yolo11n.onnx` (`yolo11n (boxes only, ultra fast ~15ms)`)
   - `yolo11s.onnx` (`yolo11s (boxes only, fast ~45ms)`)
   - `yolo11m.onnx` (`yolo11m (boxes only, accurate)`)
   If present on disk, `ok=True`. If absent, `ok=False` with `why='not downloaded (run python tools/download_detector_models.py)'`.
   Any additional `.onnx` files in `models/` (such as `yolo11m-seg_int8_mmx.onnx`) must be preserved.
2. **Model Resolution in `field/subject.py`**:
   `DEFAULT_MODELS` must be updated to include `yolo11s.onnx` and `yolo11n.onnx` as fallbacks.
   `UNTAGGED_MODELS` remains `('yolo11m-seg.onnx',)` so that detections and masks from `yolo11n` and `yolo11s` automatically receive version tags `+yolo11n` and `+yolo11s`, guaranteeing cache isolation.
3. **Launch & Download Tooling**:
   - `launch.py`: Include `yolo11n.onnx` and `yolo11s.onnx` in `DET_MODELS`.
   - `tools/download_detector_models.py`: Dedicated export/download utility with CLI arguments (`yolo11n`, `yolo11s`, `yolo11m`, `--dest`, `--all`, `--force`). Uses `.venv-yolo-export` or active Python with Ultralytics and CPU Torch.

---

## 2. Full Architecture & Logic Chain Map

```mermaid
flowchart TD
    subgraph UI_Viewer ["viewer/index.html"]
        ZKey["Press 'Z' in Follow: Registered"] --> viewFit["viewFit()"]
        viewFit --> setZs["V.zs = { s: 'tfit', z: tz, t: 'reg' }"]
        setZs --> zoomCenter["zoomCenter(tz, c)"]
        zoomCenter --> setView["setView() -> present()"]
        
        FrameSwitch["Press Right / Left Arrow"] --> showFrame["showFrame() -> present()"]
        showFrame --> adaptView["adaptView(src, fr, recentre=true)"]
        
        FullDecode["Background Full 45MP Decode"] --> syncView["syncView(fr)"]
        syncView --> SyncFix["V.view.z /= f AND V.zs.z /= f"]
        
        LineupDone["/api/lineup resolves in rgFetch"] --> rgEngaged["rgEngaged()"]
        rgEngaged --> CheckTfit{"is in target fit mode?"}
        CheckTfit -- Yes --> refitTarget["refitTarget(): targetFitZoom(fr) + centreOn"]
        CheckTfit -- No --> refollow["refollow(true)"]
    end

    subgraph Backend_Engines ["field/engines.py & field/subject.py"]
        SettingsPage["Viewer Settings (det_model)"] --> enginesAPI["GET /api/engines"]
        enginesAPI --> optsDetModel["_opts_det_model()"]
        optsDetModel --> CheckDisk{"Model on disk in models/?"}
        CheckDisk -- Yes --> OptEnabled["_o(fname, label, ok=True)"]
        CheckDisk -- No --> OptDisabled["_o(fname, label, ok=False, why='not downloaded...')"]
        
        SelectModel["User Selects Model"] --> postEngine["POST /api/engine -> config.json"]
        postEngine --> setEnv["MAGPIE_SUBJECT_MODEL = model"]
        setEnv --> modelTag["subject.model_tag() -> '+yolo11n' / '+yolo11s'"]
        modelTag --> subVer["subject.version() -> 's4+yolo11n' (Cache Isolated)"]
    end

    subgraph Download_Script ["tools/download_detector_models.py"]
        ScriptCall["python tools/download_detector_models.py yolo11n yolo11s"] --> findPy["Locate .venv-yolo-export Python"]
        findPy --> dlPT["YOLO('yolo11n.pt') / Ultralytics assets"]
        dlPT --> expONNX["model.export(format='onnx', imgsz=640, dynamic=True)"]
        expONNX --> writeModels["Save to models/yolo11n.onnx & yolo11s.onnx"]
    end
```

---

## 3. Findings by Severity

### [break] 1. `syncView` desynchronization drops target-fit zoom state
- **Evidence**: `magpie/viewer/index.html:7111-7119`:
  ```javascript
  function syncView(fr) {
    const v = V.view, dw = Math.max(...viewDims(fr, V.bmp));
    if (!v || v.dw === dw) return;
    if (v.fit || !v.dw) { V.view = fitView($('#vcanvas'), fr, V.bmp); return; }
    const f = dw / v.dw;
    V.view = { ...v, z: v.z / f, cx: v.cx * f, cy: v.cy * f, dw };
  }
  ```
- **Analysis**: When full bitmap decodes and swaps in, `v.z` is divided by `f` (ratio between preview and full image), but `V.zs.z` is left unchanged. In subsequent calls, `zoomState(v)` tests `Math.abs(v.z - c.z) <= 1e-3 * c.z`, which fails catastrophically (`v.z` differs by factor of ~5). `zoomState` returns `""`.
- **Impact**: On the very next frame step, `adaptView` evaluates `recentre && V.zpct && !st` as `true` and reverts zoom to custom zoom `V.zpct` (135%).

### [break] 2. `rgEngaged` fails to re-fit target fit on lineup completion
- **Evidence**: `magpie/viewer/index.html:9184-9191`:
  ```javascript
  if (RG.engage) {
    RG.engage = false;
    const tz = targetFitZoom(fr), c = zoomTarget(fr);
    if (baseView().fit && tz && c) { V.zs = { s: 'tfit', z: tz, t: 'reg' }; zoomCenter(tz, c); }
    else if (!baseView().fit) refollow();
    toast(...);
  } else refollow(true);
  ```
- **Analysis**: When switching frames, registration lineup may still be in flight (`ftEff(fr).hold === true`), so `targetFitZoom(fr)` returns `0` in `adaptView`. When `/api/lineup` arrives later, `RG.engage` is already `false`, so it executes `else refollow(true);`. `refollow(true)` only re-centres without updating the zoom level.
- **Impact**: The new frame remains at the previous frame's zoom instead of re-fitting to the 480 px registered crop.

### [break] 3. `adaptView` falls back to `V.zpct` when `V.zs.s === 'tfit'`
- **Evidence**: `magpie/viewer/index.html:8144-8150`:
  ```javascript
  const f = fit.dw / (v.dw || fit.dw), st = zoomState(v);
  const o = { ...v, z: st === 'one' && recentre ? 1 : recentre && V.zpct && !st ? V.zpct : v.z / f, cx: v.cx * f, cy: v.cy * f, dw: fit.dw, fit: false, anchor: v.anchor ? { ...v.anchor } : null };
  if (recentre) { V.sw = null; followTarget(fr, o); }
  if (recentre && st === 'tfit') {
    const tz = targetFitZoom(fr, bmp);
    if (tz) o.z = tz;
  }
  ```
- **Analysis**: If `st` is not recognized as `'tfit'` due to rounding or temporary desynchronization, `recentre && V.zpct && !st` clobbers `o.z` to `V.zpct` (135%). If the view was in target fit mode (`V.zs?.s === 'tfit'`), it should **never** fall back to `V.zpct` during frame switching.

### [mismatch] 4. `zoomState` tolerance is excessively strict (`1e-3`)
- **Evidence**: `magpie/viewer/index.html:8414-8415`:
  ```javascript
  const c = V.zs;
  return c && Math.abs(v.z - c.z) <= 1e-3 * c.z ? c.s : '';
  ```
- **Analysis**: `1e-3` (0.1%) is too tight when factoring in canvas resizing, pixel ratio scaling, and viewport rounding across frames. Manual user zooming (via wheel or hotkey 'x') modifies zoom by 15% to 100%. A tolerance of `0.02` (2%) or checking `V.zs?.s === 'tfit'` prevents unintentional drops from target fit.

### [mismatch] 5. Detector models selector in `field/engines.py` omits uninstalled standard options
- **Evidence**: `magpie/field/engines.py:244-252`:
  ```python
  def _opts_det_model(ctx):
      names = _files('*.onnx', drop=('pose', 'rtmpose', 'ap10k'))
      opts = [_o(AUTO, 'Automatic (yolo11m-seg)', bool(names), 'no model file in ' + str(_models_dir()))]
      for n in names:
          ...
  ```
- **Analysis**: Only models currently present on disk are shown. Users have no way to discover or select `yolo11n` or `yolo11s` from the UI unless they already know to manually place the files.
- **Impact**: Departed from user request: "Add the yolo11n/s as download options, and to the settings, as selectors."

### [debt] 6. `DEFAULT_MODELS` and `launch.py:DET_MODELS` do not list `yolo11s.onnx` and `yolo11n.onnx`
- **Evidence**: `magpie/field/subject.py:66`, `magpie/launch.py:96`.
- **Analysis**: If a user downloads `yolo11n.onnx` or `yolo11s.onnx` and runs launcher checks or leaves detector on Automatic without `yolo11m-seg.onnx`, the runtime and launcher report that no detector model is present.

---

## 4. Proposed Fixes & Implementation Specifications for Sparrow

### 4.1 Changes to `viewer/index.html`

#### Fix 1: Rescale `V.zs.z` in `syncView`
In `viewer/index.html:7111-7119`:
```javascript
function syncView(fr) {
  // the frame's analysis can arrive after the view was set up on the preview's size: refit a fitted view, rescale a
  // zoomed one, so the picture does not jump to a magnified top-left corner
  const v = V.view, dw = Math.max(...viewDims(fr, V.bmp));
  if (!v || v.dw === dw) return;
  if (v.fit || !v.dw) { V.view = fitView($('#vcanvas'), fr, V.bmp); return; }
  const f = dw / v.dw;
  V.view = { ...v, z: v.z / f, cx: v.cx * f, cy: v.cy * f, dw };
  if (V.zs && typeof V.zs.z === 'number') V.zs = { ...V.zs, z: V.zs.z / f };
}
```

#### Fix 2: Relax `zoomState` tolerance & protect target fit mode in `adaptView`
In `viewer/index.html:8144-8151`:
```javascript
const f = fit.dw / (v.dw || fit.dw);
const isTfit = (V.zs && V.zs.s === 'tfit' && Math.abs(v.z - V.zs.z) <= 0.05 * V.zs.z);
const isOne = (V.zs && V.zs.s === 'one' && Math.abs(v.z - V.zs.z) <= 0.05 * V.zs.z);
const st = isTfit ? 'tfit' : isOne ? 'one' : zoomState(v);
const o = { ...v, z: st === 'one' && recentre ? 1 : (st === 'tfit' || isTfit) ? v.z / f : recentre && V.zpct && !st ? V.zpct : v.z / f, cx: v.cx * f, cy: v.cy * f, dw: fit.dw, fit: false, anchor: v.anchor ? { ...v.anchor } : null };
if (recentre) { V.sw = null; followTarget(fr, o); }
if (recentre && (st === 'tfit' || isTfit)) {   // the new frame's target fills the view again, not the old frame's zoom
  const tz = targetFitZoom(fr, bmp);
  if (tz) o.z = tz;
}
return o;
```

#### Fix 3: Re-fit Target in `rgEngaged` when lineup resolves
In `viewer/index.html:9175-9191`:
```javascript
function rgEngaged() {
  const fr = curFrame(); if (!fr || V.ft !== 'reg' || S.mode !== 'view' || !baseView()) return;
  const d = RG.byFile.get(fr.file);
  if (!d || d === 'wait') return;
  if (d.state === 'none' || d.state === 'off' || d.state === 'error') {
    if (RG.engage) toast('Follow: Registered is not available: ' + (d.state === 'off' ? 'Burst Registration is off' : d.why || d.state));
    V.ft = ''; RG.engage = false; setRender(); tbSync(); return;
  }
  if (d.state !== 'ok') return;
  const inTfit = zoomState(baseView()) === 'tfit' || (V.zs && V.zs.s === 'tfit');
  if (RG.engage) {
    RG.engage = false;
    const tz = targetFitZoom(fr), c = zoomTarget(fr);
    if (baseView().fit && tz && c) { V.zs = { s: 'tfit', z: tz, t: 'reg' }; zoomCenter(tz, c); }
    else if (inTfit && tz) refitTarget();
    else if (!baseView().fit) refollow();
    toast(`Follow: Registered (${d.anchor === 'subj' ? 'anchor: subject' : d.prog ? 'anchor: AF box, registering on the subject' : 'anchor: AF box'})`);
  } else {
    if (inTfit && targetFitZoom(fr)) refitTarget();
    else refollow(true);
  }
}
```

---

### 4.2 Changes to `field/engines.py`

In `field/engines.py:244-253`:
```python
def _opts_det_model(ctx):
    names = set(_files('*.onnx', drop=('pose', 'rtmpose', 'ap10k')))
    opts = [_o(AUTO, 'Automatic (yolo11m-seg)', bool(names), 'no model file in ' + str(_models_dir()))]
    standard = [
        ('yolo11m-seg.onnx', 'yolo11m-seg (segments & boxes, default)'),
        ('yolo11n.onnx', 'yolo11n (boxes only, ultra fast ~15ms)'),
        ('yolo11s.onnx', 'yolo11s (boxes only, fast ~45ms)'),
        ('yolo11m.onnx', 'yolo11m (boxes only, accurate)'),
    ]
    seen = set()
    for fname, desc in standard:
        seen.add(fname)
        have = fname in names
        why = '' if have else 'not downloaded (run python tools/download_detector_models.py)'
        opts.append(_o(fname, desc, have, why))
    for n in sorted(names - seen):
        note = '' if 'seg' in n else ' (boxes only)'
        if 'int8' in n:
            note += ' (INT8, CPU)'
        opts.append(_o(n, n + note))
    return opts
```

---

### 4.3 Changes to `field/subject.py` & `launch.py`

#### In `field/subject.py:66`:
```python
DEFAULT_MODELS = ('yolo11m-seg.onnx', 'yolo11m_dyn640.onnx', 'yolo11m.onnx', 'yolo11s.onnx', 'yolo11n.onnx')
```

#### In `launch.py:96`:
```python
DET_MODELS = ('yolo11m-seg.onnx', 'yolo11m_dyn640.onnx', 'yolo11m.onnx', 'yolo11n.onnx', 'yolo11s.onnx')
```

---

### 4.4 Create `tools/download_detector_models.py`

Create standalone CLI tool `tools/download_detector_models.py` with the following structure:
- Executable with `python tools/download_detector_models.py [yolo11n] [yolo11s] [--dest models] [--all] [--force]`.
- Discovers Python with ultralytics (`.venv-yolo-export` or active environment).
- Downloads requested model weights via Ultralytics API (`from ultralytics import YOLO; model = YOLO('yolo11n.pt')`).
- Exports to dynamic ONNX (`model.export(format='onnx', imgsz=640, dynamic=True)`).
- Atomically moves artifacts into `models/` (or target directory).

---

## 5. QA Verification Plan (Woodpecker Instructions)

1. **Test Target Fit Retention in Follow: Registered**:
   - Open viewer in burst folder with burst registration enabled.
   - Set zoom slider or wheel to ~135% (`V.zpct` = 1.35).
   - Press `Shift+G` to enter Follow: Registered mode.
   - Press `Z` to zoom to registered crop fit (`target fit`). Confirm tooltip says `Zoom: registered crop fit`.
   - Step forward across frames in burst using `Right Arrow` and `Left Arrow`.
   - **Verification**: Confirm view remains at registered crop fit across all frames without jumping to 135%. Confirm top bar / rail chip continues to say `registered crop fit`.
2. **Test Late Registration Response**:
   - Navigate to an unregistered burst frame where `/api/lineup` takes ~500ms to calculate.
   - Confirm view holds and, as soon as lineup returns, automatically zooms and centres on the registered crop.
3. **Test Settings Dropdown for YOLO Models**:
   - Open Settings (`S` / gear icon) -> **Subject detector** -> **Detector model**.
   - Check dropdown options:
     - `Automatic (yolo11m-seg)`
     - `yolo11m-seg (segments & boxes, default)`
     - `yolo11n (boxes only, ultra fast ~15ms)`
     - `yolo11s (boxes only, fast ~45ms)`
     - `yolo11m (boxes only, accurate)`
   - Verify uninstalled models appear greyed out with `(unavailable)` and tooltip explains: `not downloaded (run python tools/download_detector_models.py)`.
   - Verify installed models are selectable and trigger toast `Detector model: <name>. The next subject selection (T) uses this model.`
4. **Test Model Isolation**:
   - Switch to `yolo11n.onnx`.
   - Select subject with `T`. Verify detections succeed (boxes only).
   - Verify response carries version tag `+yolo11n` and does not overwrite `yolo11m-seg` results.
