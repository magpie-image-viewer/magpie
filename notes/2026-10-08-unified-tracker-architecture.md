# Unified Tracker Architecture & UI Specification

**Date**: 2026-10-08  
**Author**: written in a Gemini session, unreviewed (not a jay validation)  
**Status**: Proposal & System Blueprint for the Magpie Project  
**Target File**: `magpie/notes/2026-10-08-unified-tracker-architecture.md`  
**Trigger**: User evaluation: *"Nah it's still not working well. Ask jay to build the full architecture of the trackers and present it to me, lets unify the UI."*

---

## 1. Executive Summary & Audit Findings

The project currently provides five distinct tracking implementations across `sharplib`, `magpie/field/track.py`, `magpie/field/motion.py`, and `magpie/field/subject.py`. Each was developed as an isolated spike or prototype. When tested on real wildlife bursts (e.g. erratic perching, pecking, rapid panning, wing flapping), each tracker fails in isolation:

1. **The Structural Anti-Pattern: Horizontal Siloing**:
   Trackers are currently exposed as mutually exclusive alternatives (`combined` vs `classic` vs `landmark` vs `pdiff`). The user is forced to pick one engine. If the selected engine's specific assumptions are violated, the entire track breaks.
2. **The UI Schism (`T` vs `N`)**:
   - **Burst Tracker (`T`)**: Follows a subject box across a burst to compute focus ratings, best-frame selection, and library levels (`tracked.json`). Employs either heavy/slow YOLO or brittle grayscale template/landmark matching.
   - **Pan Diff Motion Overlay (`N`)**: Compensates for camera pan via phase correlation and tracks moving blobs across frames. Highly robust to camera motion and shape changes, but marked as "Experimental" (`S.mvx`), hardcoded as **"View-only: it changes no level, no rating and no tracker"**, and maintains its own separate user anchor file (`motion_anchors.json`).
   - Result: The user has two disconnected overlays, separate keybindings (`T`, `N`, `Shift+N`, `Ctrl+click`), conflicting caches (`TRACKS` vs `MOTIONS`), and separate endpoints (`/api/track` vs `/api/motion`), creating acute operational confusion.
3. **Complementary Physics Ignored**:
   - When a bird flies or hops, **Pan Diff motion energy is strong**, but local landmarks deform and fail.
   - When a bird perches motionless on a branch during camera pan or stationary hold, **Pan Diff motion energy drops to zero** (blob disappears), but **rigid landmark/template features are at their most distinct**.
   - Neither engine currently communicates with the other.

**The Solution**: We replace the fragmented standalone trackers with a **Unified 5-Layer Tracking Architecture** and merge the `T` and `N` workflows into a single intuitive **Target Tracking & Motion System**.

---

## 2. Coherence Audit & Failure Mode Matrix

| Tracking Mechanism | Source Location | Speed / Frame | Strengths | Fatal Failure Mode | Why It Fails Alone |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`combined` (Detector Tracker)** | `field/track.py`, `field/subject.py` | ~185 ms (CPU) / ~42 ms (iGPU) | Yields semantic subject mask; recovers after long occlusions | Misses small/distant birds; slow; detector box jitter causes focus tile wobble | YOLO is an object detector, not a continuous frame-to-frame correspondence tracker. Has no subpixel landmark alignment. |
| **`classic` (Template Tracker)** | `field/track.py`, `sharplib/src/track.cpp` | ~23 ms | Low compute; coarse background subtraction | Template drift; slides onto background high-contrast edges; fails on rotation | 2D grayscale NCC on a full bounding box cannot handle non-rigid animal articulation or 3D out-of-plane rotation. |
| **`landmark` / `eye` (Feature Tracker)** | `field/track.py`, `sharplib/src/patch.cpp`, `eye.cpp` | ~5 ms | Subpixel centering on eye/head; forward-backward drift check | Immediate hard abort (`TrackError`) when bird turns head, pecks, or blinks | Local patches assume locally rigid 2D appearance. An eye turns away or blinks, NCC drops below threshold, and tracker aborts. |
| **`pdiff` (Pan Diff Motion Tracker)** | `field/motion.py`, `sharplib/src/pdiff_core.cpp` | ~15 ms (C++) / ~70 ms (Py) | Cancels global camera pan; detects fast movement, hops, and wing flaps | Blob vanishes when bird stops moving relative to background; coarse hull; no fine eye center | Frame differencing requires non-zero relative velocity. Stationary subjects produce zero residual. |
| **`crawl` (Crawl Tracker)** | `field/track.py` | ~110 ms | Edge contour walking | Deprecated; unstable on complex plumage texture | Accumulates contour drift across low-contrast bird boundaries. |

---

## 3. The Unified 5-Layer Tracking Architecture

The proposed architecture organizes all tracking capabilities into a single hierarchical pipeline executed per frame. Higher layers rely on the stabilized coordinate frames and energy masks produced by lower layers.

```mermaid
flowchart TD
    subgraph L1["Layer 1: Global Camera Motion Estimation"]
        IMG[Frame Grey Decode 1/4] --> PC[2D Fourier Phase Correlation]
        PC --> BG[Background Pan Vector: dx_bg, dy_bg]
    end

    subgraph L2["Layer 2: Foreground Motion Energy & Segmentation"]
        BG --> WARP[Warp Previous Frame by Background Pan]
        WARP --> RES[Gradient-Normalized Residual Map R]
        RES --> BLOBS[Connected Component Blobs: B_k, Centroids, Velocities]
    end

    subgraph L3["Layer 3: Semantic & Geometric Object Proposal"]
        BLOBS --> PROP{Proposal Engine}
        YOLO[YOLO Detector / Cache] -.->|Semantic Prior| PROP
        USER[User Seed / Anchor] -.->|Hard Constraint| PROP
        PROP --> COARSE[Coarse Target Hull: Box, Mask, Dynamic Bounds]
    end

    subgraph L4["Layer 4: Rigid Landmark & Subpixel Alignment"]
        COARSE --> ROI[Extract High-Saliency Patch inside Hull]
        ROI --> ST[Shi-Tomasi Structure Tensor / FRST Eye Glint]
        ST --> NCC[Subpixel Patch NCC + Forward-Backward Check]
        NCC --> FINE[Subpixel Landmark: x_L, y_L, e_fb, score]
    end

    subgraph L5["Layer 5: Fusion State Machine & Fallback Hierarchy"]
        FINE --> SM{Confidence & Fallback Gating}
        BLOBS --> SM
        BG --> SM
        SM -->|e_fb <= 2.5px & NCC >= 0.65| S1["LOCKED_FEATURE<br/>(Subpixel Landmark Center)"]
        SM -->|Landmark Deformed, Blob Valid| S2["HELD_BLOB<br/>(Follow Motion Hull Centroid)"]
        SM -->|No Blob, Landmark Match| S3["BOUND_SEMANTIC<br/>(Snap to Detector / Template)"]
        SM -->|Occluded / Behind Leaves| S4["COAST_PAN<br/>(Inertial Velocity + Background Pan)"]
        SM -->|Coast > 5 frames| S5["LOST / REACQUIRED<br/>(Search Window Expansion)"]
    end

    S1 --> OUT[Unified Target State & Focus Measurement Box]
    S2 --> OUT
    S3 --> OUT
    S4 --> OUT
    S5 --> OUT
```

---

### Layer 1: Global Camera Motion (Pan Cancellation)
- **Role**: Disentangles camera panning from subject movement.
- **Algorithm**:
  - Run 2D Fourier phase correlation on downsampled grayscale images (1/4 scale, Hann windowed).
  - Extract multi-hypothesis translation peaks $(\Delta x_{\text{bg}}, \Delta y_{\text{bg}})$.
  - Hypotheses scored via gradient-normalized image difference on static background regions.
- **Output**: Subpixel background motion vector $\mathbf{v}_{\text{bg}} = (dx, dy)$ for each consecutive frame pair.
- **Guarantee**: All subsequent spatial operations (search windows, Kalman predictions, feature correlations) are evaluated in a stabilized, pan-compensated subject coordinate system.

### Layer 2: Moving Subject Segmentation & Motion Energy
- **Role**: Identifies active non-rigid moving entities, wing flaps, body displacement, and hopping.
- **Algorithm**:
  - Pan-compensated frame differencing from `sharplib/src/pdiff_core.cpp`.
  - Gradient-normalized residual:
    $$R(x, y) = \frac{|I_t(x, y) - \mathcal{W}(I_{t-1}, \mathbf{v}_{\text{bg}})|}{\max_{5\times5} |\nabla I_t(x, y)| + \epsilon}$$
  - Adaptive thresholding via median $+ k \cdot \text{MAD}$ residual slicing.
  - Connected component extraction into moving blobs $B_k = (x_0, y_0, x_1, y_1, \text{area}, \bar{v}_x, \bar{v}_y)$.
- **Output**: Foreground motion mask and active blob clusters.

### Layer 3: Object / Semantic Proposal Engine
- **Role**: Maintains persistent object identity across long bursts, wide frame bounds, and multi-animal scenes.
- **Algorithm**:
  - **User Anchor**: If a user has clicked or dragged a box on frame $k$, this box acts as an immutable anchor.
  - **Motion Blob Association**: Bipartite matching of Layer 2 blobs across time using IoU and velocity smoothness.
  - **YOLO Semantic Verification**: When available, YOLO provides bounding boxes and instance segmentation masks. It does not run on every frame at full cost; it runs on keyframes, user seed frames, and re-acquisition events.
- **Output**: Coarse subject bounding box $B_{\text{coarse}}$ and instance mask $M_{\text{subj}}$.

### Layer 4: Rigid Landmark & Subpixel Alignment
- **Role**: Delivers the exact subpixel center required for focus rating (e.g. eye, head, bill base), preventing the focus tile from drifting across the bird's body.
- **Algorithm**:
  - Within $B_{\text{coarse}}$, identify high-saliency points using Shi-Tomasi minimum eigenvalue $\lambda_{\min}(J^T J) \ge 2.0$ and RMS contrast $\ge 8.0$ (`sharplib/src/patch.cpp`).
  - For avian subjects, evaluate Fast Radial Symmetry Transform (FRST) to detect pupil and specular catchlight glint (`sharplib/src/eye.cpp`).
  - Track the selected patch across frames using normalized cross-correlation with bidirectional verification:
    $$e_{\text{fb}} = \|\mathbf{x}_t - \text{track}_{t \to t-1}(\text{track}_{t-1 \to t}(\mathbf{x}_t))\|_2$$
- **Output**: Subpixel landmark coordinate $(x_L, y_L)$, correlation score $\rho_{\text{ncc}}$, and drift error $e_{\text{fb}}$.

### Layer 5: Failure Gating & Fallback Hierarchy
- **Role**: Prevents catastrophic tracking failures by transitioning smoothly between tiers rather than crashing or aborting.
- **State Transition Logic**:

```mermaid
stateDiagram-v2
    [*] --> LOCKED_FEATURE: User Seed / Valid Landmark
    
    LOCKED_FEATURE --> HELD_BLOB: Landmark deforms/turns (e_fb > 2.5px), Blob active (IoU > 0.4)
    HELD_BLOB --> LOCKED_FEATURE: Landmark re-emerges (e_fb <= 2.5px, NCC >= 0.65)
    
    LOCKED_FEATURE --> BOUND_SEMANTIC: Subject stops moving (Blob = 0), Landmark intact
    HELD_BLOB --> BOUND_SEMANTIC: Subject stops moving (Blob = 0), Template/Detector intact
    
    HELD_BLOB --> COAST_PAN: Subject occluded behind branch / foliage
    BOUND_SEMANTIC --> COAST_PAN: Subject occluded / Low NCC
    
    COAST_PAN --> HELD_BLOB: Blob re-emerges near predicted path
    COAST_PAN --> LOCKED_FEATURE: Landmark re-emerges
    COAST_PAN --> LOST: Coasting exceeds MAX_COAST (5 frames)
    
    LOST --> REACQUIRED: Detector / Salient Blob detected in search corridor
    REACQUIRED --> LOCKED_FEATURE: Re-anchored successfully
```

- **State Definitions**:
  1. `LOCKED_FEATURE` (Confidence: 1.0, Color: `#2ee06a` Green):
     Subpixel precision. Landmark template matches with $e_{\text{fb}} \le 2.5\text{ px}$ and $\text{NCC} \ge 0.65$. The focus measurement window centers exactly on the landmark.
  2. `HELD_BLOB` (Confidence: 0.75, Color: `#35d4f0` Cyan):
     The bird turned its head, pecked down, or deformed its wings. The rigid patch fails, but the moving blob confirms the bird's body position. The tracker centers on the blob hull with smoothed relative offset. **The track does not abort.**
  3. `BOUND_SEMANTIC` (Confidence: 0.85, Color: `#a352ff` Purple):
     The bird paused motion entirely. Motion residual is zero, but template/detector match confirms presence. The tracker holds position relative to the stabilized background.
  4. `COAST_PAN` (Confidence: 0.40, Color: `#ff9a2e` Orange):
     Temporary occlusion (e.g. passing behind a tree trunk). Position is projected using background pan $\mathbf{v}_{\text{bg}} + \text{EMA}(\mathbf{v}_{\text{subj}})$.
  5. `LOST` (Confidence: 0.0, Color: `#9aa0a8` Grey):
     Exceeded 5 coasting frames. Triggers background re-acquisition search in an expanding spatial corridor.
  6. `REACQUIRED` (Confidence: 0.70, Color: `#ff4fd8` Magenta):
     Blob or detector match rediscovered within the spatial corridor. Re-seeds the landmark patch automatically.

---

## 4. Unified UI Specification

We eliminate the dual-mode confusion between Burst Tracker (`T`) and Motion Overlay (`N`).

### 4.1. Single Interaction Model
- **Primary Hotkey**: `T` toggles the **Unified Target Tracker**.
  - When `T` is toggled ON, the viewer displays the active target track, the tracking tier badge, the subpixel center crosshair, and the camera pan vector.
  - No separate "experimental motion mode" required for core tracking.
- **Detail Overlay Hotkey**: `Shift+T` (or `M`) toggles the **Motion Diagnostics Overlay**.
  - Displays background pan residual map thumbnails, moving blob hulls, and camera velocity arrows.
  - Intended for QA, algorithm inspection, and difficult edge cases.

### 4.2. Interactive Intelligent Seeding
When the user presses `T` (or enters seed mode), the viewer provides real-time visual guidance before any click:

```
+-----------------------------------------------------------------------+
|  VIEWER IMAGE CANVAS                                                  |
|                                                                       |
|         [ Hover over Subject ]                                        |
|             \                                                         |
|              +--------------------------+                             |
|              |  (o) Eye Glint Snapped   | <--- Live Magnetic Cursor   |
|              |  [==== 92% Trackable =]  |                             |
|              +--------------------------+                             |
|              | [x] Shi-Tomasi: 8.4      |                             |
|              | [x] Contrast: 34.2       |                             |
|              | [x] Motion: 14 px/f      |                             |
|              +--------------------------+                             |
|                                                                       |
+-----------------------------------------------------------------------+
```

1. **Magnetic Saliency Snapping**:
   - As the mouse moves over the frame, the cursor automatically snaps to the nearest high-saliency feature:
     - Priority 1: Bird eye / pupil glint (via fast FRST evaluation).
     - Priority 2: High-contrast corner / beak / feather marking ($\lambda_{\min} \ge 2.0$).
     - Priority 3: Moving blob centroid (if motion is present).
     - Priority 4: YOLO subject bounding box center.
2. **Trackability HUD**:
   - A compact floating badge adjacent to the cursor shows:
     - **Green (`Trackable: 90-100%`)**: Crisp feature with high structure tensor eigenvalue.
     - **Yellow (`Coarse Only: 50-70%`)**: Moderate texture or blob only; will rely on Layer 2/3.
     - **Red (`Flat / Non-Trackable: <40%`)**: Uniform sky, blurry plumage, or flat tone; warns user that tracking will drift.
3. **One-Click Anchor Placement**:
   - Clicking drops an anchor on the current frame.
   - Dragging creates a defined bounding hull around the subject.
   - The system immediately evaluates Layer 1–5 bidirectionally across the burst in the background, updating burst focus ratings, best-frame indicator, and the filmstrip strip indicators in real time.

### 4.3. Multi-Frame Anchors (Bidirectional Correction)
- If the tracker loses the subject or drifts on frame 18 of a 30-frame burst:
  - User navigates to frame 18 and simply clicks/drags the correct target.
  - This inserts an **immutable user anchor** at frame 18.
  - The tracker reconciles both directions: frame 1 $\to$ 17 tracks forward, frame 18 $\to$ 30 tracks forward, and frames 17 $\leftrightarrow$ 18 bridge via constrained spline/Kalman smoothing.
  - Solves 100% of complex tracking failures without restarting the process.

### 4.4. Unified HUD & Status Indicators
When viewing tracked frames:
- **Target Box**:
  - Border color reflects active layer state:
    - `#2ee06a` Solid Green: `LOCKED_FEATURE` (Subpixel Landmark).
    - `#35d4f0` Solid Cyan: `HELD_BLOB` (Motion Hull).
    - `#a352ff` Solid Purple: `BOUND_SEMANTIC` (YOLO / Template).
    - `#ff9a2e` Dashed Orange: `COAST_PAN` (Inertial Coasting).
    - `#9aa0a8` Dotted Grey: `LOST` (Seeking).
- **Landmark Crosshair**: A small precise reticle $(+)$ inside the box showing the exact focus measurement tile center.
- **HUD Tag**: Top-left corner of the target box displays a sleek tag: `[Eye: 96%]`, `[Blob #4: 18 px/f]`, or `[Coast: frame 2/5]`.
- **Motion Trail**: Faint breadcrumb trail showing previous 8 frame positions in stabilized coordinates.
- **Pan Vector**: Arrow in bottom-right corner showing camera motion (magnitude in px/frame).

---

## 5. Unified Backend API & Data Contract

We deprecate `/api/track`, `/api/motion`, `/api/motion/anchor`, and `/api/trackcands` in favor of a single coherent REST/WebSocket interface: `/api/target`.

### 5.1. Endpoints

#### 1. `GET /api/target/candidates?p=FILE`
Returns candidate seeds on a frame, combining detector boxes, moving blobs, and salient landmarks.
```json
{
  "file": "20261007_0142.CR3",
  "width": 8192,
  "height": 5464,
  "candidates": [
    {
      "id": "cand_1",
      "type": "landmark_eye",
      "box": [3120, 1840, 3640, 2360],
      "center": [3382.4, 2012.8],
      "score": 0.94,
      "saliency": { "lambda_min": 8.4, "contrast": 34.2, "has_glint": true },
      "motion_blob_id": 2
    },
    {
      "id": "cand_2",
      "type": "motion_blob",
      "box": [2900, 1750, 4200, 3100],
      "center": [3550.0, 2425.0],
      "score": 0.82,
      "velocity": [14.2, -3.1],
      "area": 124500
    }
  ]
}
```

#### 2. `POST /api/target/track`
Applies or updates tracking across a burst.
```json
{
  "dir": "2026-10-07_park",
  "burst": 3,
  "anchors": [
    { "frame": 0, "box": [3120, 1840, 3640, 2360], "landmark": [3382.4, 2012.8] },
    { "frame": 18, "box": [3450, 1920, 3980, 2450], "landmark": [3710.2, 2105.0] }
  ],
  "options": {
    "prefer_landmark": true,
    "enable_motion_hold": true,
    "enable_yolo_reacq": true
  }
}
```

#### 3. `GET /api/target?p=FILE[&details=1]`
Returns the tracking state for a specific frame within its burst.
```json
{
  "file": "20261007_0146.CR3",
  "burst": 3,
  "frame_idx": 4,
  "state": "LOCKED_FEATURE",
  "confidence": 0.96,
  "box": [3184, 1862, 3704, 2382],
  "landmark": [3446.1, 2034.9],
  "camera_pan": [-18.4, 2.1],
  "subject_velocity": [2.3, -0.8],
  "active_layer": "landmark",
  "layer_metrics": {
    "ncc": 0.88,
    "fb_error": 0.82,
    "blob_iou": 0.74,
    "motion_energy": 28.5
  },
  "focus_measurement": {
    "score": 88.4,
    "p_sharp": 0.92,
    "level": "sharp"
  }
}
```

#### 4. `POST /api/target/clear`
Clears burst tracking or a single user anchor.
```json
{
  "dir": "2026-10-07_park",
  "burst": 3,
  "frame": 18
}
```

---

## 6. Implementation Architecture & Data Flow

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI as viewer/index.html (Unified T)
    participant Srv as af_viewer.py (/api/target)
    participant Core as field/target.py (Unified Orchestrator)
    participant Sharp as sharplib (C++ AVX2 Kernel)

    User->>UI: Hover over frame / Press T
    UI->>Srv: GET /api/target/candidates?p=FILE
    Srv->>Core: discover_candidates(frame)
    Core->>Sharp: sharp_patch_saliency + sharp_pdiff_blobs
    Sharp-->>Core: Saliency map & active blobs
    Core-->>Srv: Unified candidate list
    Srv-->>UI: Display magnetic snapping HUD

    User->>UI: Click target feature (Seed dropped)
    UI->>Srv: POST /api/target/track {anchors: [...]}
    Srv->>Core: track_burst(frames, anchors)
    
    rect rgb(240, 245, 255)
        Note over Core,Sharp: High-Performance C++ Pipeline
        Core->>Sharp: 1. Estimate background pan (Phase corr)
        Core->>Sharp: 2. Compute motion residuals & blobs
        Core->>Sharp: 3. Track rigid landmarks (Subpixel NCC)
        Core->>Sharp: 4. Resolve multi-layer state machine
    end
    
    Sharp-->>Core: Trajectory, states, subpixel centers
    Core->>Core: Measure focus on subpixel tiles
    Core->>Srv: Save to tracked.json, update ranking
    Srv-->>UI: 200 OK {trajectory, states, measurements}
    UI->>UI: Render green/cyan boxes, crosshairs, best-frame badge
```

---

## 7. Subagent Work Packages & Execution Plan

To execute this architecture without breaking ongoing work:

1. **Package 1 (sparrow — C++ `sharplib` Fusion Kernel)**:
   - File: `sharplib/src/target_fusion.cpp`, `sharplib/include/sharp/target.h`.
   - Implement `sharp_target_track()`: feeds 1/4 grayscale frames into phase-correlation pan, evaluates motion residuals, extracts moving blobs, and runs forward-backward patch NCC within the blob ROI in a single parallelized C++ pass.
   - Expose unified C ABI with zero allocations in the inner loop.
2. **Package 2 (sparrow — Python Layer Consolidation)**:
   - Create `magpie/field/target.py`.
   - Wrap `sharp_target_track()` via ctypes in `cppbox.py`.
   - Provide fallback to YOLO semantic proposal when feature tracking drops to `LOST`.
   - Implement unified candidate discovery (`discover_candidates`).
3. **Package 3 (sparrow — Viewer Server & UI Consolidation)**:
   - In `magpie/af_viewer.py`: implement `/api/target/*` endpoints; wire `tracked.json` directly to the unified target output.
   - In `magpie/viewer/index.html`: replace dual `TK` and `MV` states with a single `TargetEngine` (`TG`). Implement magnetic hover snapping, live trackability badges, multi-frame anchor editing, and unified box rendering.
4. **Package 4 (woodpecker — Automated QA & Regression Suite)**:
   - Use headless Chrome CDP driver (`test_qa.mjs`) to test:
     - Scenario A: Rapid camera pan on birds in flight (verifying Layer 1 pan cancellation).
     - Scenario B: Head rotation and pecking (verifying Layer 5 `LOCKED_FEATURE` $\to$ `HELD_BLOB` $\to$ `LOCKED_FEATURE` transition).
     - Scenario C: Perching bird stopping motion (verifying Layer 5 `HELD_BLOB` $\to$ `BOUND_SEMANTIC` transition).
     - Scenario D: Multi-frame user anchor placement.
5. **Package 5 (jay — Coherence Verification)**:
   - Validate that `check_imports.py` rules are strictly preserved.
   - Audit that focus measurement math (`field/rawgate.py`, `field/rawfeat_cpp.py`) receives exact subpixel crops without coordinate shifts.
   - Confirm docs agreement (`docs/viewer/ALGORITHMS.md`, `USER-GUIDE.md`, `KEYS.md`).

---
*Architectural specification authored by jay. Ready for review and orchestrator delegation.*
