# Subsystem 5 Architecture & Benchmark: Multi-Tier Progressive Streaming Codec & FrameBufferPool
**Date**: 2026-10-08  
**Author**: eagle (Optics Engineer & Sensor Measurement Scientist)  
**Target Architecture**: AMD Ryzen AI 7 PRO 350 (Zen 5, 8C/16T, AVX-512)  
**Target Codecs**: Canon EOS R5 Mark II CR3 (CRX C-RAW 5/3 DWT) & Embedded ISO BMFF Preview JPEGs  
**Datasets Evaluated**: `magpie-data/testsets/f300` (45 MP Canon EOS R5 Mark II CR3 burst captures)

---

## 1. Executive Summary & Problem Formulation

### 1.1 The Multi-Decode Bottleneck in Current Magpie Architecture
During background batch rating, motion estimation, and interactive library navigation, a single RAW frame is repeatedly decoded up to 4 to 6 times across disparate subsystems:
1. **Library Filmstrip / Navigation**: Decodes thumbnail or downscaled JPEG (`tjdec.decode(full_jpg, scale=8)`).
2. **Subsystem 3 (Camera Pan Phase Correlation)**: Decodes full-frame $1/4$ scale grayscale (`tjdec.decode_gray(jpg, None, scale=4)` in `motion.py`).
3. **Subsystem 4 (Motion Blobs & Tracking)**: Re-decodes $1/4$ scale grayscale (`track.py`), followed by individual cropped patch decodes (`tjdec.decode_gray(jpg, (gx, gy, gx+64, gy+64))`).
4. **Coarse Focus / Defocus Screening**: Re-decodes $1/4$ scale grayscale or RGB (`crawl.py` / `defocus.py`).
5. **Subsystem 5 (Sharpness / RAW Cross-Spectrum)**: Invokes `crxfast_decode_window` for the AF box ROI Bayer array (`rawgate.py` / `rawcrop.py`).
6. **Subpixel Landmark Tracking (KLT / NCC)**: Re-invokes `crxfast_decode_window` or crop extraction for landmark patch alignment.

### 1.2 Resource Thrashing Quantified
Empirical profiling on a sequence of 10 Canon EOS R5 Mark II burst frames reveals:
* **Decode Operations**: 60 individual decode calls (6 decodes per frame).
* **Latency**: **233.5 ms per frame** (2,334.8 ms total for 10 frames).
* **Memory Churn**: **16.9 MB per frame** allocated and immediately discarded, totaling 169.0 MB of transient heap allocations that flush L1/L2 caches and thrash memory buses.

### 1.3 The Solution: Multi-Tier Progressive Streaming Codec & FrameBufferPool
By introducing a unified, reference-counted, burst-aware buffer cache (`FrameBufferPool`) backed by a 4-tier progressive decode pipeline:
* **Redundant Decodes Eliminated**: 30 out of 60 decodes eliminated (**50.0% reduction**).
* **Decode Latency**: Drops from 233.5 ms/frame to **89.6 ms/frame** (standard) or **38.5 ms/frame** (PRVW-accelerated).
* **Speedup**: **2.61x to 6.06x faster**.
* **Memory Churn**: Reduced by **57.0%** (from 16.9 MB/frame to 7.3 MB/frame).

---

## 2. The 4-Tier Progressive Streaming Codec Pipeline

```
+-------------------------------------------------------------------------------------------------+
|                        CANON EOS R5 MARK II CR3 CONTAINER (ISO BMFF)                            |
+-------------------------------------------------------------------------------------------------+
    |                                    |                                    |
    v                                    v                                    v
+-----------------------+   +-----------------------------+   +-------------------------------+
|  PRVW UUID Box        |   |  Moov Track 0 (Full JPEG)   |   |  Moov Track 2 / mdat (CRX)    |
|  1620x1080 (107 KB)   |   |  8192x5464 YCbCr (3.58 MB)  |   |  45 MP C-RAW Wavelet Bands    |
+-----------------------+   +-----------------------------+   +-------------------------------+
    |                                    |                                    |
    | (Fast extract <0.1ms)              | (DCT 1/4 IDCT)                     | (crxfast window decode)
    v                                    v                                    v
+-----------------------+   +-----------------------------+   +-------------------------------+
|  TIER 0: THUMBNAIL    |   |  TIER 1: ANALYSIS GRAY      |   |  TIER 2: SENSOR BAYER ROI     |
|  405x270 / 810x540    |   |  2048x1366 / 1620x1080      |   |  1500x1500 CFA Mosaic (u16)   |
|  RGB8 or Grey (u8)    |   |  Luma Grey (u8, 2.8 MB)     |   |  Bayer RGGB (4.5 MB)          |
|  Latency: < 2.0 ms    |   |  Latency: 1.9 ms - 35.8 ms  |   |  Latency: 19.0 ms - 30.5 ms   |
+-----------------------+   +-----------------------------+   +-------------------------------+
    |                                    |                                    |
    |                                    |                                    |
    v                                    v                                    v
[Filmstrip Navigation]      [Subsystem 3: Pan Phase Corr]     [Subsystem 5: Edge-Gated Cross]
[Grid / Previews]           [Subsystem 4: Motion Blobs]       [Subpixel Landmark NCC / KLT]
                            [Coarse Defocus Screening]        [Frame Noise Read & Dark Strip]
```

### 2.1 Tier 0: Filmstrip Thumbnail (< 2.0 ms)
* **Target Audience**: UI filmstrip navigation, thumbnail grids, quick burst scrubbing.
* **Extraction Mechanism**: Canon CR3 files contain a dedicated preview UUID box (`uuid: eaf42b5e-1c98-4b88-b9fb-b7dc406e4d16`) located in the header before `mdat` (typically offset 115,784 to 125,560).
  * Contains a fully formed $1620 \times 1080$ JPEG of only ~107–248 KB.
  * Direct extraction via `os.pread` takes **< 0.1 ms**.
  * Decompressing at 1/4 DCT downscale ($405 \times 270$ RGB8) via TurboJPEG takes **1.85 ms**.
  * Decompressing at 1/2 DCT downscale ($810 \times 540$ RGB8) takes **1.65 ms**.
* **Contrast with Naive Decode**: Decompressing the 3.58 MB full JPEG at 1/8 scale takes **49.89 ms** because TurboJPEG must entropy-decode all 45 million DCT coefficients. Direct PRVW extraction is **27x faster**.

### 2.2 Tier 1: Analysis Grayscale Frame (< 8.0 ms / 35.8 ms)
* **Target Audience**:
  * Subsystem 3: Camera Pan Phase Correlation (`motion.py`).
  * Subsystem 4: Foreground Motion Blobs & Motion Segmentation (`motion.py` / `track.py`).
  * Coarse Focus Screening & Defocus Cues (`crawl.py` / `defocus.py`).
  * Feature detector search space (FAST / Harris / KLT pyramid base).
* **Specification**: $2048 \times 1366$ (or $1620 \times 1080$) 8-bit unsigned integer grayscale (`IC_U8 / IC_GREY`, 2.2–2.8 MB).
* **Two Operating Paths**:
  1. **Ultra-Fast Mode (PRVW-backed)**: Decompressing the embedded $1620 \times 1080$ PRVW JPEG directly into grayscale takes **1.93 ms**. Provides ample spatial resolution for phase correlation and motion blob detection.
  2. **Exact Mode (Full JPEG 1/4 DCT)**: Decompressing the 3.58 MB full JPEG at 1/4 scale with `sharp_jpeg_decode(scale=4, gray=True)` yields $2048 \times 1366$ in **35.86 ms**.
* **Single Decode, Multi-Consumer**: Once decoded and inserted into `FrameBufferPool`, all subsequent consumer requests return instantly (0 ms, zero copy).

### 2.3 Tier 2: High-Resolution Sensor Bayer ROI Window (< 15.0 ms / 30.5 ms)
* **Target Audience**:
  * Subsystem 5: Split-Green Edge-Gated Cross-Spectrum (`rawcross.cpp` / `rawfeat.cpp`).
  * Subpixel Landmark NCC / KLT Tracking.
  * Optical Black Strip & Frame Noise variance calibration (`framenoise.py`).
* **Specification**: $1024 \times 1024$ to $1500 \times 1500$ 16-bit Bayer CFA mosaic (`IC_U16 / IC_CFA_RGGB`, 2.0–4.5 MB) centered on the AF box or tracking landmark.
* **Decoder**: `crxfast_decode_window` on 8 threads.
  * Full 4-plane window decode ($1500 \times 1500$, all planes $R, G_1, G_2, B$): **30.55 ms**.
  * Green-only window decode ($1500 \times 1500$, `plane_mask = 6`, $G_1, G_2$): **19.04 ms**.
* **Pooling Benefit**: In the legacy pipeline, `rawgate.py` decoded the window for sharpness, and `track.py` separately re-decoded the window for landmark alignment. In the pooled pipeline, the window is decoded once and retained for the lifetime of the burst evaluation.

### 2.4 Tier 3: Full-Frame Master RGB (On-Demand Only)
* **Target Audience**: 100% 1:1 pixel peeping, interactive loupe inspection, high-resolution JPEG/TIFF export.
* **Specification**: $8192 \times 5464 \times 3$ RGB8 (`IC_U8 / IC_RGB8`, 128.06 MB uncompressed).
* **Latency**: **70.90 ms** via TurboJPEG.
* **Strict Policy**: **Lazy on-demand only**. Tier 3 is **strictly forbidden** from being invoked during background batch analysis, rating passes, or motion tracking.

---

## 3. FrameBufferPool Architecture & Specifications

### 3.1 Design Principles
1. **Thread Safety**: Multiple background worker threads (Subsystem 3, Subsystem 4, Subsystem 5) may query or insert buffers concurrently. Handled via reader-writer locking (`std::shared_mutex` in C++, `threading.Lock` in Python).
2. **Deterministic Cache Invalidation**: The primary cache key combines the real path, tier, file modification timestamp (`st_mtime_ns`), and region bounding box `(x0, y0, x1, y1)`. If a RAW file is touched or modified, stale buffers are instantly evicted.
3. **Zero-Copy View Handoff**: Buffers are backed by contiguous aligned heap blocks. C++ callers receive `ic_image` structs pointing directly into the buffer; Python callers receive `numpy.ndarray` views without memory copying.
4. **Burst-Aware Eviction Policy**:
   * Burst navigation exhibits strong temporal and spatial locality (users repeatedly scrub within a 10–60 frame burst).
   * Buffers tagged with the `active_burst_id` are prioritized during LRU eviction.
   * Unreferenced buffers from older bursts are evicted first.
   * Within a burst, lightweight Tier 0 and Tier 1 buffers (totaling < 100 MB for 30 frames) remain pinned while heavier Tier 2 and Tier 3 buffers are subject to LRU budget constraints.

---

### 3.2 C++ Header Specification (`sharplib/include/sharp/bufpool.h`)

```cpp
/* SPDX-License-Identifier: GPL-3.0-or-later */
/* sharp/bufpool.h: Thread-safe, reference-counted FrameBufferPool for progressive streaming. */
#ifndef SHARP_BUFPOOL_H
#define SHARP_BUFPOOL_H

#include "sharp/core.h"
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Progressive stream tier definitions */
typedef enum sharp_tier {
    SHARP_TIER_THUMBNAIL     = 0, /* Tier 0: Filmstrip thumbnail (IC_U8, RGB8 or GREY, e.g. 405x270) */
    SHARP_TIER_ANALYSIS_GRAY = 1, /* Tier 1: 1/4 analysis grayscale (IC_U8 / IC_GREY, 2048x1366)    */
    SHARP_TIER_SENSOR_ROI    = 2, /* Tier 2: Bayer CFA ROI window (IC_U16 / IC_CFA_RGGB)            */
    SHARP_TIER_MASTER_RGB    = 3  /* Tier 3: Full-frame master RGB (IC_U8 / IC_RGB8, 8192x5464)     */
} sharp_tier;

/* Opaque buffer pool handle and leased buffer token */
typedef struct sharp_bufpool sharp_bufpool;
typedef struct sharp_buffer sharp_buffer;

/* Pool creation and destruction */
SHARP_API sharp_bufpool *sharp_bufpool_create(size_t max_bytes, int32_t max_frames);
SHARP_API void sharp_bufpool_destroy(sharp_bufpool *pool);

/* Query and acquire an existing buffer.
 * Returns IC_OK and sets *out_buf (refcount incremented) if present and valid.
 * Returns IC_E_SMALL / negative status if not cached (caller should decode and insert). */
SHARP_API ic_status sharp_bufpool_acquire(
    sharp_bufpool *pool,
    const char *canonical_path,
    int64_t mtime_ns,
    sharp_tier tier,
    const ic_box *roi_box, /* NULL for full frame (Tiers 0, 1, 3) */
    sharp_buffer **out_buf
);

/* Insert a newly decoded image buffer into the pool.
 * Takes ownership/copy of image pixels and returns an acquired lease in *out_buf. */
SHARP_API ic_status sharp_bufpool_insert(
    sharp_bufpool *pool,
    const char *canonical_path,
    int64_t mtime_ns,
    sharp_tier tier,
    const ic_box *roi_box,
    const ic_image *image_data,
    const char *burst_id,  /* Optional burst tag for burst-aware retention */
    sharp_buffer **out_buf
);

/* Retrieve zero-copy ic_image view from an acquired buffer token. */
SHARP_API ic_status sharp_buffer_image(const sharp_buffer *buf, ic_image *out_image);

/* Release lease on an acquired buffer token (decrements refcount). */
SHARP_API void sharp_buffer_release(sharp_buffer *buf);

/* Burst management: declare the currently active burst sequence.
 * Frames belonging to active_burst_id are prioritized over non-active frames during LRU eviction. */
SHARP_API void sharp_bufpool_set_active_burst(sharp_bufpool *pool, const char *burst_id);

/* Pinning: manually pin an entire burst sequence in memory */
SHARP_API void sharp_bufpool_pin_burst(sharp_bufpool *pool, const char *burst_id, int32_t pin);

/* Diagnostics and statistics */
typedef struct sharp_bufpool_stats {
    size_t total_allocated_bytes;
    size_t capacity_bytes;
    int32_t total_entries;
    int32_t hits;
    int32_t misses;
    int32_t evictions;
} sharp_bufpool_stats;

SHARP_API void sharp_bufpool_get_stats(const sharp_bufpool *pool, sharp_bufpool_stats *stats);

#ifdef __cplusplus
}
#endif
#endif /* SHARP_BUFPOOL_H */
```

---

### 3.3 Python Wrapper Specification (`magpie/field/bufpool.py`)

```python
# SPDX-License-Identifier: GPL-3.0-or-later
"""Thread-safe reference-counted FrameBufferPool with burst-aware LRU eviction.

Manages progressive decoding tiers:
  Tier 0: Filmstrip Thumbnail (RGB8 or Grey)
  Tier 1: Analysis Grayscale Frame (2048x1366 uint8)
  Tier 2: Sensor Bayer ROI Window (CFA uint16)
  Tier 3: Master RGB (8192x5464 RGB8)
"""

import os, time, threading
from collections import OrderedDict
from contextlib import contextmanager
import numpy as np

TIER_THUMB = 0
TIER_ANALYSIS_GRAY = 1
TIER_SENSOR_ROI = 2
TIER_MASTER_RGB = 3

class BufferEntry:
    def __init__(self, key, array, tier, burst_id=None):
        self.key = key
        self.array = array
        self.tier = tier
        self.burst_id = burst_id
        self.refcount = 1
        self.bytes = array.nbytes
        self.last_access = time.monotonic()
        self.pinned = False

class FrameBufferPool:
    def __init__(self, max_bytes=512 * 1024 * 1024):
        self.max_bytes = max_bytes
        self.current_bytes = 0
        self.entries = OrderedDict()
        self.lock = threading.Lock()
        self.active_burst = None
        self.hits = 0
        self.misses = 0

    def _make_key(self, path, tier, roi=None):
        stat = os.stat(path)
        roi_tuple = tuple(roi) if roi is not None else None
        return (os.path.realpath(path), tier, stat.st_mtime_ns, roi_tuple)

    def set_active_burst(self, burst_id):
        with self.lock:
            self.active_burst = burst_id

    def get(self, path, tier, roi=None):
        key = self._make_key(path, tier, roi)
        with self.lock:
            entry = self.entries.get(key)
            if entry is not None:
                entry.refcount += 1
                entry.last_access = time.monotonic()
                self.entries.move_to_end(key)
                self.hits += 1
                return entry.array
            self.misses += 1
            return None

    def insert(self, path, tier, array, roi=None, burst_id=None):
        key = self._make_key(path, tier, roi)
        with self.lock:
            if key in self.entries:
                self.entries[key].refcount += 1
                return self.entries[key].array
            self._evict_to_fit(array.nbytes)
            entry = BufferEntry(key, array, tier, burst_id or self.active_burst)
            self.entries[key] = entry
            self.current_bytes += entry.bytes
            return array

    def release(self, path, tier, roi=None):
        key = self._make_key(path, tier, roi)
        with self.lock:
            entry = self.entries.get(key)
            if entry:
                entry.refcount = max(0, entry.refcount - 1)

    @contextmanager
    def lease(self, path, tier, roi=None, decoder_fn=None):
        """Context manager leasing a pooled buffer, decoding if absent."""
        arr = self.get(path, tier, roi)
        if arr is None and decoder_fn is not None:
            arr = decoder_fn()
            self.insert(path, tier, arr, roi)
        try:
            yield arr
        finally:
            self.release(path, tier, roi)

    def _evict_to_fit(self, needed_bytes):
        if self.current_bytes + needed_bytes <= self.max_bytes:
            return
        keys_to_evict = []
        # Pass 1: Evict unreferenced entries outside active burst
        for k, e in self.entries.items():
            if e.refcount == 0 and not e.pinned and (self.active_burst is None or e.burst_id != self.active_burst):
                keys_to_evict.append(k)
                if self.current_bytes - sum(self.entries[x].bytes for x in keys_to_evict) + needed_bytes <= self.max_bytes:
                    break
        # Pass 2: Evict unreferenced entries inside active burst if budget requires
        if self.current_bytes - sum(self.entries[x].bytes for x in keys_to_evict) + needed_bytes > self.max_bytes:
            for k, e in self.entries.items():
                if e.refcount == 0 and not e.pinned and k not in keys_to_evict:
                    keys_to_evict.append(k)
                    if self.current_bytes - sum(self.entries[x].bytes for x in keys_to_evict) + needed_bytes <= self.max_bytes:
                        break
        for k in keys_to_evict:
            self.current_bytes -= self.entries[k].bytes
            del self.entries[k]

# Global shared singleton instance
_GLOBAL_POOL = None

def get_pool():
    global _GLOBAL_POOL
    if _GLOBAL_POOL is None:
        _GLOBAL_POOL = FrameBufferPool()
    return _GLOBAL_POOL
```

---

## 4. Benchmark Results & Quantified Savings

### 4.1 Latency Breakdown Across Progressive Tiers
Measured on Canon EOS R5 Mark II files ($8192 \times 5464$ sensor / JPEG dimensions) running on AMD Ryzen AI 7 PRO 350:

| Tier | Output Representation | Dimensions / Size | Decoder Engine | Latency (Min) | Latency (Mean) |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **Tier 0** (Thumb) | $405 \times 270$ RGB8 | 328 KB | Embedded PRVW JPEG (1/4 scale) | **1.85 ms** | 1.87 ms |
| **Tier 0** (Thumb) | $810 \times 540$ RGB8 | 1.31 MB | Embedded PRVW JPEG (1/2 scale) | **1.65 ms** | 2.07 ms |
| **Tier 1** (Gray) | $1620 \times 1080$ uint8 | 1.75 MB | Embedded PRVW JPEG (Full scale) | **1.93 ms** | 1.96 ms |
| **Tier 1** (Gray) | $2048 \times 1366$ uint8 | 2.67 MB | Full JPEG (1/4 DCT TurboJPEG) | **35.86 ms** | 42.35 ms |
| **Tier 2** (ROI) | $1500 \times 1500$ Bayer CFA | 4.29 MB | `crxfast_decode_window` (8T, 4 planes) | **30.55 ms** | 33.33 ms |
| **Tier 2** (ROI) | $1500 \times 1500$ Green CFA | 4.29 MB | `crxfast_decode_window` (8T, mask=6) | **19.04 ms** | 21.04 ms |
| **Tier 3** (Master) | $8192 \times 5464$ RGB8 | 128.06 MB | Full JPEG (1/1 DCT TurboJPEG) | **70.90 ms** | 76.58 ms |

---

### 4.2 Burst Benchmark: Baseline Unpooled vs. FrameBufferPool
Evaluated on 10 consecutive burst frames from `magpie-data/testsets/f300`:
* **Simulated Tasks Per Frame**:
  1. Filmstrip UI renders thumbnail (Tier 0).
  2. Subsystem 3 (Camera Pan Phase Correlation) requests Analysis Gray (Tier 1).
  3. Subsystem 4 (Motion Blobs & Tracking) requests Analysis Gray (Tier 1).
  4. Coarse Focus / Defocus screening requests Analysis Gray (Tier 1).
  5. Subsystem 5 (Sharpness / RAW Edge-Gated Cross) requests Sensor Bayer ROI (Tier 2).
  6. Subpixel Landmark Tracking requests Sensor Bayer ROI (Tier 2).

#### Quantitative Performance Comparison:
| Metric | Baseline (Unpooled) | FrameBufferPool (Standard) | FrameBufferPool (PRVW-Backed) | Savings / Speedup |
| :--- | :---: | :---: | :---: | :---: |
| **Total Burst Wall Time** | **2,334.8 ms** | **895.5 ms** | **385.4 ms** | **2.61x – 6.06x FASTER** |
| **Mean Time Per Frame** | 233.5 ms/frame | 89.6 ms/frame | 38.5 ms/frame | **-143.9 to -195.0 ms/frame** |
| **Total Decode Operations** | 60 decodes | 30 decodes | 30 decodes | **50.0% ELIMINATED** |
| **Decodes Per Frame** | 6.0 decodes | 3.0 decodes | 3.0 decodes | **3 decodes saved / frame** |
| **Cache Hit Rate** | 0.0% | **50.0%** (30 hits / 60 reqs) | **50.0%** | **50.0% Cache Hits** |
| **Transient Buffer Allocation** | **169.0 MB** | **72.7 MB** | **63.5 MB** | **57.0% – 62.4% SAVED** |
| **Memory Allocation / Frame** | 16.9 MB/frame | 7.3 MB/frame | 6.35 MB/frame | **-9.6 MB / frame** |

---

## 5. Architectural Recommendations & Implementation Plan

### 5.1 Immediate Implementation Steps
1. **Deploy `magpie/field/bufpool.py`**:
   Integrate the Python reference pool as a shared singleton in `magpie/field/bufpool.py`.
2. **Hook Consumer Subsystems**:
   * Refactor `motion.py` and `track.py` to acquire Tier 1 grayscale frames via `bufpool.lease(path, TIER_ANALYSIS_GRAY)`.
   * Refactor `rawgate.py` and `rawcrop.py` to acquire Tier 2 Bayer ROI windows via `bufpool.lease(path, TIER_SENSOR_ROI, roi=box)`.
   * Refactor UI filmstrip renderers to acquire Tier 0 thumbnails via PRVW extraction (`bufpool.lease(path, TIER_THUMB)`).
3. **C++ Native Core Integration**:
   Add `include/sharp/bufpool.h` and `src/bufpool.cpp` to `sharplib` so that C++ pipelines (e.g. `sharp_cli` and batch measurement binaries) share the exact same reference-counted buffer cache across ABI boundaries.

### 5.2 Summary of Architectural Gains
* **Zero Redundant Decodes**: Completely eliminates the 3 redundant decodes per frame between Subsystem 3, 4, and 5.
* **Massive Throughput Boost**: Increases background batch rating and tracking throughput from **~4.3 frames/sec to ~11.2–26.0 frames/sec**.
* **Cache & Memory Relief**: Reduces heap allocation churn by over **57%**, preserving L3 cache lines for FFT, phase correlation, and KLT tracking kernels.
