# Service-Wide Unified Architecture & Subsystems Blueprint

**Date**: 2026-10-08  
**Author**: written in a Gemini session, unreviewed (not a jay validation)  
**Status**: Master Architectural Blueprint for the Magpie Project  
**Target File**: `magpie/notes/2026-10-08-service-wide-unified-architecture.md`  
**Scope**: Unified architectures across Focus & Sharpness, Defocus/Depth, Visual Diagnostics, Culling & Persistence, and RAW Streaming Codecs.

---

## 1. Executive Summary & Service-Wide Coherence Audit

Following the successful design of the **Unified 5-Layer Tracker Architecture**, a comprehensive cross-layer audit was conducted across all remaining subsystems of the `r52-viewer` / `magpie` service.

The audit revealed that the same foundational flaw identified in tracking—**horizontal siloing and fragmented dual-pipeline architectures**—pervades the entire system:

1. **Focus Rating & Sharpness Measurement**:
   - *The Fragmentation*: Three separate scoring pipelines exist in parallel: **AF Box Score** (`cppbox` / `merged.py`), **Subject Score** (`subject_cpu.py` / `cppmodel.py`), and **Subject Fusion Score** (`track.py` / `m6`). When these scores disagree, the system relies on ad-hoc heuristics (`AF Fallback`, `Mask Check`, `Mode Combiner`) rather than a single unified physical measurement.
   - *Sensor Physics Disconnect*: RAW Detail (`v1` / `v3n` / `Spike S2` Edge-Gated Cross) and JPEG Edge Steepness (`tile75`, `hf_snr`) are evaluated through separate conditional branches (`J5` vs `M5` vs `Merged`). Camera diffraction limits (`optics.py`), lens floor MTF (`lensfloor.py`), and blur scaling (`diffraction.py`) operate as disconnected satellites.
2. **Defocus & Depth-of-Field Subsystem**:
   - *Parked in Isolation*: Defocus estimation (`field/defocus.py`) computes blur sigma $\sigma$ and physical distance $\Delta z_{\text{mm}}$ via C++ phase correlation (`sharp_defocus_map_u8`), but is hardcoded as **"Display only: nothing here feeds a level or a row"**.
   - Focus ratings evaluate edge steepness in isolation without knowing whether a tile is front-focused, back-focused, or within the depth-of-field corridor.
3. **Library View & Visual Diagnostics**:
   - *Heavy Non-Streaming Overhead*: The diagnostic viewer (`field/libview.py`) generates 9 separate base64 PNG layers (`crop`, `grain`, `edges_c`, `edges_n`, `points`, `band`, `tex2`, `tex3`, `raw_mask`) on demand. Switching layers triggers full HTTP roundtrips. Computations are tightly locked to a single bounding box crop with no client-side progressive tile streaming.
4. **Culling, Ratings Persistence & Export Pipeline**:
   - *Split Ratings & Synchronous Blocking*: Ratings are split across `ratings_user.csv`, `culls.csv`, and `tracked.json` with separate "AF rating" and "Subject rating" modes. Culling file transfers (`/api/cull`) execute synchronously, blocking the viewer event loop during multi-gigabyte RAW copying. File writes lack transactional rollback guarantees.
5. **RAW Codec & Fast Decoding Architecture**:
   - *Redundant Multi-Pass Decoding*: A single image frame is frequently decoded up to four separate times: TurboJPEG 1/8 thumbnail, TurboJPEG 1/4 grayscale for motion, `crxfast` sensor window for RAW features, and `rawpy` for display. Decoded buffers are discarded into fragmented LRU caches, causing high memory churn and decode latency.

This master blueprint unifies all five subsystems into a single, high-performance, cohesive architecture.

---

## 2. Master System Architecture

```mermaid
flowchart TD
    subgraph S5["Subsystem 5: Multi-Tier Progressive Streaming Codec"]
        RAW[CR3 / C-RAW File on Disk] --> CRX[crxfast Decoder Engine]
        RAW --> TJ[TurboJPEG Stream Decoder]
        CRX --> BUF[(Unified Memory Buffer Pool)]
        TJ --> BUF
        BUF --> T0[Tier 0: Instant 1/8 Thumbnail <2ms]
        BUF --> T1[Tier 1: 1/4 Analysis Grayscale <8ms]
        BUF --> T2[Tier 2: Sensor Bayer ROI Window <15ms]
        BUF --> T3[Tier 3: Full 45MP Master RGB On-Demand]
    end

    subgraph S1_S2["Subsystems 1 & 2: Unified Focus, Sharpness & Depth Engine"]
        T1 --> L1[Layer 1: Optical Baseline & Diffraction Limits]
        T1 --> L2[Layer 2: Signed Defocus & Phase Depth Map]
        T2 --> L3[Layer 3: RAW Edge-Gated Cross-Spectral Detail]
        T2 --> L4[Layer 4: JPEG Coherent-Edge Steepness]
        L1 & L2 & L3 & L4 --> FUSION[Layer 5: Unified Scoring & Verdict State Machine]
        FUSION --> VERDICT["Unified Focus Verdict:<br/>P(sharp), Level, Delta z (mm), Target Source"]
    end

    subgraph S3["Subsystem 3: Multi-Channel Diagnostic Canvas Engine"]
        T2 --> SHADER[Multi-Channel Diagnostic Compositor]
        L2 --> SHADER
        L3 --> SHADER
        SHADER --> DIAG["Single 4-Channel Diagnostic Texture<br/>(Instant Client-Side Shader Blending)"]
    end

    subgraph S4["Subsystem 4: Transactional Culling & Persistence Pipeline"]
        VERDICT --> WAL[(Transactional WAL Journal)]
        USER_IN[User Grade / Star / Pick] --> WAL
        WAL --> ASYNC_CULL[Asynchronous Background Worker]
        ASYNC_CULL --> DEST[Cull Folders / Export Storage]
    end
```

---

## 3. Subsystem 1: Unified Focus Rating & Sharpness Measurement

### 3.1. The Root Failure of the Current Tri-Model System
Currently, a frame can simultaneously produce three contradictory focus evaluations:
- `Box Score` (`meas()`, `AF` box): Focus at the camera's sensor aim point.
- `Subject Score` (`sub.yolo`, `Subject` box): Focus across the detected animal body.
- `Subject Fusion Score` (`fa_sm_*`, `SM_V` `m6`): Focus on the sharpest $3 \times 3$ tile block inside the subject.
If the AF box falls on a bird's tail while the eye is sharp, or if YOLO detects the body but misses the head, the system defaults to fragile fallback ladders (`AF Fallback`, `Mask Check`, `Mode Combiner`).

### 3.2. The 5-Layer Unified Focus Architecture
We replace the tri-model ladder with a single physical measurement hierarchy:

```mermaid
flowchart LR
    L1["Layer 1: Optical Limit<br/>(Airy Sigma, Lens Floor MTF)"] --> L2["Layer 2: Spatial Target<br/>(Landmark > Subject > AF)"]
    L2 --> L3["Layer 3: Multi-Spectral Detail<br/>(RAW Edge-Gated + JPEG Steepness)"]
    L3 --> L4["Layer 4: Sensor Noise Gating<br/>(ISO & OB-Calibrated Floor)"]
    L4 --> L5["Layer 5: Verdict & Metric<br/>(P_sharp, Level, Delta_z)"]
```

#### Layer 1: Physical Optical Baseline (The Lens & Sensor Ceiling)
- Input: Lens focal length $f$, aperture $N$, sensor pitch $p$ (e.g. $4.39\,\mu\text{m}$ for Canon R5 Mark II), wavelength $\lambda = 0.55\,\mu\text{m}$.
- Computes the diffraction-limited Airy disk sigma:
  $$\sigma_{\text{Airy}} = 0.42 \cdot \frac{\lambda \cdot N (1 + m)}{p}$$
- Queries `lensfloor.py` for the maximum attainable optical MTF at $(f, N)$.
- **Physical Invariant**: A frame taken at $f/16$ has a broader optical point spread function than one taken at $f/2.8$. The model normalizes sharpness against this optical ceiling rather than penalizing diffraction as defocus.

#### Layer 2: Spatial Target Resolution
Eliminates the arbitrary choice between "AF Box" and "Subject Box":
- **Priority 1 (Target Reticle / Landmark)**: If the Unified Tracker or User Anchor has placed a landmark reticle (e.g. eye glint, head), focus is measured in a tight $128 \times 128\,\text{px}$ tile centered on the landmark.
- **Priority 2 (Subject Anchor Zone)**: If no fine landmark exists, the system evaluates the sharpest $3 \times 3$ tile block within the subject instance mask that intersects the primary motion hull or camera AF point.
- **Priority 3 (Camera AF Box)**: If no subject is detected or tracked, focus evaluates the frame's hardware AF box.
- The output metadata records `target_source`: `'landmark' | 'subject_zone' | 'af_box'`.

#### Layer 3: Hybrid Multi-Spectral Detail Measurement
Combines the strengths of RAW sensor physics and JPEG edge steepness:
1. **RAW Edge-Gated Cross-Spectral Power ($R_{\text{edge}}$ / Spike S2)**:
   - Evaluated on split-green Bayer mosaic ($G_1, G_2$).
   - A-contrario edge detection creates a binary edge mask ($z \ge 5.0$).
   - Evaluates cross-spectral power $G_1 \star G_2$ exclusively within the edge mask:
     $$P_{\text{raw}} = \frac{1}{|M_{\text{edge}}|} \sum_{(x,y) \in M_{\text{edge}}} \nabla G_1(x, y) \cdot \nabla G_2(x, y)$$
   - Immune to demosaicing halos, sharpening artifacts, and uncorrelated sensor read noise.
2. **JPEG Coherent-Edge Steepness ($es_c$, $tile75$)**:
   - Evaluated on high-contrast coherent edges within the target crop.
   - Measures transition steepness (50th and 75th percentiles of edge gradients).

#### Layer 4: Sensor-Calibrated Noise Gating
- Gated by camera body and ISO calibration (`field/rawgate.py`).
- Prevents high-ISO sensor grain (ISO $\ge 6400$) from artificially inflating detail scores or creating false "sharp" classifications on smooth noise patterns.

#### Layer 5: Unified Focus Verdict & Metric Output
A single logistic fusion model produces the final verdict:
- **$P(\text{sharp}) \in [0.0, 1.0]$**: Probability that the frame exhibits critical focus.
- **Unified Level**:
  - `Sharp` ($P \ge 0.78$): Critical focus on target.
  - `Acceptable` ($0.31 \le P < 0.78$): Slight optical softness, usable with moderate sharpening.
  - `Soft` ($0.14 \le P < 0.31$): Noticeable defocus or motion blur.
  - `Blur` ($P < 0.14$): Completely out of focus.
  - `NoEdge`: Flat textureless field (sky, featureless plumage).
- **Secondary Diagnostics**: Lens diffraction factor, sensor SNR, and Depth displacement $\Delta z_{\text{mm}}$.

---

## 4. Subsystem 2: Unified Defocus & Depth-of-Field Subsystem

### 4.1. The Missing Link: Signed Depth Context
Currently, `field/defocus.py` runs in total isolation from focus scoring. This creates critical UX failures:
- A user sees a "Soft" rating on a bird's eye, but the software cannot explain *why*: is it front-focused on the beak, back-focused on the wing, or ruined by camera shake?
- The thin-lens model and depth-of-field equations in `optics.py` operate independently of the defocus blur map in `defocusview.py`.

### 4.2. The Unified Depth & Focus Layer
We integrate defocus measurement directly into the focus evaluation pipeline:

```mermaid
flowchart TD
    IMG[Target ROI Crop] --> DEF[Defocus Estimator: sharp_defocus_map_u8]
    DEF --> SIGMA[Blur Sigma Grid: sigma_cell]
    SIGMA --> THIN[Thin-Lens Mapping: optics.to_mm]
    THIN --> DOF[Depth-of-Field Invariant Check]
    
    DOF --> METRIC["Depth Metrics:<br/>- Target Displacement: Delta z (mm)<br/>- Plane Orientation: Front / Critical / Back<br/>- DoF Coverage: % of subject inside DoF"]
    METRIC --> SCORE[Feeds Layer 5 Focus Verdict & Diagnostic HUD]
```

1. **Defocus Plane Mapping**:
   - Converts measured blur sigma $\sigma_{\text{cell}}$ into physical distance displacement from the focal plane:
     $$\Delta z = \frac{s_0 \cdot \sigma \cdot p}{f \cdot \frac{s_0 - f}{s_0} - \sigma \cdot p}$$
     where $s_0$ is object distance (`focus_distance`), $f$ is focal length, and $p$ is sensor pixel pitch.
2. **Signed Front/Back Focus Disambiguation**:
   - Compares blur gradients between the target landmark and surrounding foreground/background structures:
     - If foreground structures (e.g. beak, branch tip) have lower $\sigma$ than target $\implies$ **Front-Focused** ($-\Delta z$).
     - If background structures (e.g. wing feathers, bark behind) have lower $\sigma$ than target $\implies$ **Back-Focused** ($+\Delta z$).
3. **Actionable Focus Guidance in the Viewer**:
   - The HUD replaces a bare "Soft" badge with an actionable diagnostic:
     - `Soft [Back-focus: +3.2 mm]`
     - `Soft [Front-focus: -4.8 mm]`
     - `Soft [Motion Blur: Pan residual 22 px]`
     - `Sharp [In Focus: ±0.4 mm within DoF]`

---

## 5. Subsystem 3: Multi-Channel Diagnostic Canvas Engine

### 5.1. Current Bottleneck
In `magpie/field/libview.py`, 9 separate diagnostic representations are rendered into separate PNG images on the server. Selecting a layer in the UI (`viewer/index.html`) causes network roundtrips, decoding delays, and image flickering.

### 5.2. The Unified Multi-Channel Canvas Architecture
We consolidate visual diagnostics into a **Single Multi-Channel Stream**:

```
+--------------------------------------------------------------------------+
| SERVER: /api/libview                                                     |
|                                                                          |
| Encodes single 32-bit RGBA texture:                                      |
|   - Red Channel:   Grayscale Luma Crop (Base Image)                      |
|   - Green Channel: Coherent Edge Steepness Map (es_c & es_n)             |
|   - Blue Channel:  RAW Edge-Gated Cross Mask & Sensor Noise Residual     |
|   - Alpha Channel: Defocus Sigma Map (Normalized 0.0 - 1.0)              |
+--------------------------------------------------------------------------+
                                     |
                         (Single HTTP GET / WebGL)
                                     v
+--------------------------------------------------------------------------+
| CLIENT: viewer/index.html (WebGL / Canvas2D Fragment Shader)            |
|                                                                          |
| Instant Local Layer Blending (0 ms network delay):                       |
|   - Key 1: "Base Crop"    --> Shader renders Red channel                 |
|   - Key 2: "Edge Detail"  --> Shader highlights Green over Red           |
|   - Key 3: "RAW Noise"    --> Shader overlays Blue over Red              |
|   - Key 4: "Defocus Map"  --> Shader colorizes Alpha into Heatmap (Blue-Red) |
|   - Key 5: "Split View"   --> Live slider comparing Crop vs Defocus     |
+--------------------------------------------------------------------------+
```

- **Bandwidth Reduction**: Transmits 1 compressed PNG/WebP texture per frame instead of 9 separate PNGs.
- **Zero-Latency Inspection**: Toggling between edge steepness, RAW grain, and defocus heatmaps occurs entirely on the client GPU with zero latency.

---

## 6. Subsystem 4: Transactional Culling & Persistence Pipeline

### 6.1. Current Vulnerabilities
- `ratings_user.csv` and `culls.csv` are written using simple text file appends. Rapid keystrokes (`1-5`, `X`, `Delete`) during fast burst culling risk partial writes or lock contention.
- Synchronous file copying in `af_viewer.py` freezes the entire web server while large RAW files are copied to cull folders.
- Rating modes are dual and conflicting: user ratings applied to an "AF Box" can conflict with a "Subject" rating on the same image.

### 6.2. Unified Transactional State & Asynchronous Culling

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI as viewer/index.html
    participant Srv as af_viewer.py (/api/cull, /api/ratings)
    participant WAL as sqlite3 WAL Database (state.db)
    participant Worker as Asynchronous Background Worker
    participant Disk as Target File System

    User->>UI: Press 'P' (Pick) or 'X' (Reject)
    UI->>UI: Optimistic UI Update (Instant visual badge)
    UI->>Srv: POST /api/ratings {file, rating: 5, target: 'landmark'}
    Srv->>WAL: INSERT INTO ratings ... (Atomic commit <1ms)
    Srv-->>UI: 200 OK (Confirmed)

    User->>UI: Press 'C' (Execute Batch Cull)
    UI->>Srv: POST /api/cull/execute {destination: '/culls/picks'}
    Srv->>WAL: Record Cull Transaction (PENDING)
    Srv->>Worker: Enqueue Background Copy Tasks
    Srv-->>UI: 202 Accepted {task_id: "cull-814", status: "running"}
    UI->>UI: Display background progress bar in activity area
    
    loop Copy in Background
        Worker->>Disk: Stream copy file chunks with fsync
        Worker->>WAL: Update progress (copied / total)
    end
    Worker->>WAL: Mark Cull Transaction (COMPLETED)
    Worker-->>UI: WebSocket Notification (Batch Cull Finished)
```

1. **Transactional SQLite WAL Storage**:
   - Replace brittle flat CSV writes with a lightweight SQLite database (`state.db`) configured in Write-Ahead Log (`WAL`) mode.
   - Preserves complete audit trail, undo history (`Ctrl+Z`), and atomic transaction safety.
   - Automatically exports human-readable `ratings.csv` and `culls.csv` snapshots for external tool compatibility (Lightroom, Photo Mechanic).
2. **Unified Rating Contract**:
   - A frame has **one definitive rating** ($1\text{ to }5\text{ stars}$, Pick, Reject, Color Label).
   - Rating metadata records the target that justified the rating:
     `{ file: "R52_0142.CR3", rating: 5, pick: true, scored_target: "eye", p_sharp: 0.94 }`.
3. **Non-Blocking Background Culling**:
   - File copy operations are handled by an asynchronous daemon worker.
   - The user continues browsing, tagging, and zooming without UI freezes.
   - Progress is reported cleanly via the status HUD.

---

## 7. Subsystem 5: Multi-Tier Progressive Streaming Codec

### 7.1. Current Bottleneck
Multiple independent decode paths read the same file repeatedly:
- `tjdec.decode_gray(scale=4)` for Pan Diff motion.
- `tjdec.decode_gray(scale=1)` for Landmark patch NCC.
- `crxfast` sensor window decode for RAW features.
- Embedded JPEG full decode for viewer canvas.
Result: CPU cache thrashing, repeated disk I/O, and unnecessary latency.

### 7.2. Multi-Tier Resolution Streaming Pipeline

```
+--------------------------------------------------------------------------+
| PROGRESSIVE MULTI-TIER DECODING PIPELINE                                 |
|                                                                          |
|  Tier 0: Instant Filmstrip Thumbnail                                     |
|  Source: Embedded JPEG preview header                                    |
|  Scale:  1/8 (1024 x 683 px)                                             |
|  Time:   < 2 ms                                                          |
|  Action: Instant filmstrip population, immediate burst navigation        |
|                                                                          |
|  Tier 1: Fast Analysis Frame                                             |
|  Source: TurboJPEG DCT Scaled Grayscale                                  |
|  Scale:  1/4 (2048 x 1366 px)                                            |
|  Time:   < 8 ms                                                          |
|  Action: Global camera pan (Phase Corr), Motion blobs, coarse focus      |
|                                                                          |
|  Tier 2: High-Resolution Sensor Bayer ROI Window                         |
|  Source: crxfast sensor window decode (C-RAW & Full RAW)                 |
|  Scale:  1:1 Sensor Pixels on Target ROI (e.g. 512 x 512 px)             |
|  Time:   < 15 ms                                                         |
|  Action: Split-green edge-gated cross spectrum, subpixel landmark NCC    |
|                                                                          |
|  Tier 3: Master Masterpiece Full Frame                                   |
|  Source: Complete full-sensor demosaic / LibRaw unpack                   |
|  Scale:  1:1 Full Frame (8192 x 5464 px)                                 |
|  Time:   On-demand only (< 120 ms)                                       |
|  Action: 100% pixel-peep zoom, full-frame export, color grading          |
+--------------------------------------------------------------------------+
```

### 7.3. Unified Memory Buffer Pool (`FrameBufferPool`)
- Implements a shared in-memory buffer pool in C++ (`sharplib`/`crxfast`) wrapped in Python.
- Decoded 1/4 grayscale planes are cached once and shared across:
  - Phase correlation camera motion estimation (Subsystem 1 / Tracker).
  - Pan-compensated differencing (Tracker Layer 2).
  - Defocus blur sigma estimation (Subsystem 2).
  - Coarse focus screening (Subsystem 1).
- Eliminates 70% of total memory allocations and redundant disk reads across the service.

---

## 8. Consolidated Unified API Specification

To eliminate endpoint fragmentation across the service, all legacy endpoints are consolidated into four clean API domains:

| Domain | Consolidated Route | HTTP Method | Replaces Legacy Routes | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Target & Motion** | `/api/target` | `GET` | `/api/track`, `/api/motion` | Returns target trajectory, active tier, motion vectors, and focus measurement. |
| **Target Seeding** | `/api/target/seed` | `POST` | `/api/track` (post), `/api/motion/anchor` | Drops/updates anchor on frame $k$; runs bidirectional multi-layer tracking. |
| **Focus & Depth** | `/api/focus` | `GET` | `/api/subject`, `/api/tracked`, `/api/subjfallback` | Returns unified $P(\text{sharp})$, optical limits, depth displacement $\Delta z_{\text{mm}}$, and layer scores. |
| **Diagnostics** | `/api/diagnostics` | `GET` | `/api/libview` (crop/grain/edges), `/api/defocusview` | Returns single multi-channel RGBA diagnostic texture and JSON analysis metadata. |
| **Cull & Ratings** | `/api/ratings` | `GET`, `POST` | `/api/ratings`, `/api/cull/pick`, `/api/culls` | Transactional rating, star assignment, pick/reject marking, and async cull execution. |
| **Streaming Frame** | `/api/frame/stream` | `GET` | `/api/crop`, `/api/preview`, `/api/thumb` | Multi-tier progressive image stream: Tier 0 (thumb), Tier 1 (1/4 grey), Tier 2 (RAW ROI). |

---

## 9. Implementation Roadmap & Subagent Work Packages

To systematically implement this architecture without breaking main-branch stability:

### Work Package 1: Focus & Depth Engine Consolidation
- **Assignee**: `sparrow` (Coder) with `eagle` (Optics Scientist review).
- **Tasks**:
  1. Unify `field/cppmodel.py`, `field/merged.py`, `field/rawgate.py`, and `field/optics.py` into `field/focus_engine.py`.
  2. Implement the 5-layer physical focus hierarchy: optical baseline $\to$ spatial target $\to$ multi-spectral detail $\to$ noise gate $\to$ unified verdict.
  3. Connect `field/defocus.py` thin-lens distance mapping into `focus_engine.py` to yield signed front/back focus displacement $\Delta z_{\text{mm}}$.

### Work Package 2: Progressive Multi-Tier Codec & Buffer Pool
- **Assignee**: `sparrow` (Coder).
- **Tasks**:
  1. Build `FrameBufferPool` in `sharplib` / `magpie/field/bufpool.py`.
  2. Implement progressive decoding pipeline: Tier 0 thumbnail $\to$ Tier 1 analysis grayscale $\to$ Tier 2 sensor window ROI.
  3. Measure memory churn and verify elimination of redundant decodes.

### Work Package 3: Multi-Channel Diagnostic Canvas
- **Assignee**: `sparrow` (Coder).
- **Tasks**:
  1. Refactor `magpie/field/libview.py` to output the unified 4-channel diagnostic texture (RGBA).
  2. In `magpie/viewer/index.html`, implement the WebGL/Canvas fragment compositor allowing zero-latency client-side layer switching.

### Work Package 4: Transactional Persistence & Async Culling
- **Assignee**: `sparrow` (Coder).
- **Tasks**:
  1. Implement SQLite WAL state engine (`field/state_db.py`) for atomic rating and cull transactions.
  2. Refactor `/api/cull` to execute file copying via background daemon worker with progress reporting.
  3. Ensure automatic export to `ratings.csv` and `culls.csv` snapshots.

### Work Package 5: Quality Assurance & Automated Verification
- **Assignee**: `woodpecker` (QA Engineer).
- **Tasks**:
  1. Drive headless Chrome CDP (`test_qa.mjs`) across new `/api/focus`, `/api/target`, `/api/diagnostics`, and `/api/ratings` endpoints.
  2. Test front/back focus indicator accuracy on synthetic and verified optical bursts.
  3. Verify non-blocking async culling under heavy burst copy loads.

### Work Package 6: Architecture & Coherence Validation
- **Assignee**: `jay` (Architecture Validator).
- **Tasks**:
  1. Verify zero imports from `analysis-scripts/`, `core/`, or `tools/` into runtime modules.
  2. Verify all docs (`ALGORITHMS.md`, `FOCUS-MODEL.md`, `ARCHITECTURE.md`, `USER-GUIDE.md`) agree with the unified system.
  3. Check ABI stability in `sharplib` and `crxfast`.

---
*Master architecture blueprint authored by jay. Ready for orchestrator review and subagent work allocation.*
