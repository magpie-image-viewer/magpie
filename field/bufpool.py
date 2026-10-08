# SPDX-License-Identifier: GPL-3.0-or-later
"""Subsystem 5: Multi-Tier Progressive Streaming Codec & FrameBufferPool (field/bufpool.py).

Provides a shared thread-safe, reference-counted in-memory buffer cache with burst-aware
LRU eviction and active burst pinning, eliminating redundant decodes across Magpie subsystems:
  - Tier 0: Filmstrip Thumbnail (< 2 ms) extracted from the embedded PRVW UUID box.
  - Tier 1: Analysis Grayscale Frame (< 8 ms / 35 ms) via TurboJPEG DCT downscaled 1/4 decode,
            shared by camera pan phase correlation, motion blobs, and coarse focus screening.
  - Tier 2: High-Resolution Sensor Bayer ROI Window (< 20 ms via crxfast_decode_window)
            centered on target landmark, shared by split-green edge-gated cross spectrum and
            subpixel landmark NCC / KLT tracking.
  - Tier 3: Full-Frame Master RGB (on-demand only for 100% pixel peeping/export).
"""

import os
import struct
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager

import numpy as np

from field import cr3, rawcrop, tjdec

# Progressive Streaming Tier IDs
TIER_THUMB = 0  # Tier 0: Filmstrip thumbnail (bytes / JPEG)
TIER_ANALYSIS_GRAY = 1  # Tier 1: 1/4 analysis grayscale frame (uint8 array)
TIER_SENSOR_ROI = 2  # Tier 2: 1:1 sensor Bayer CFA ROI window (uint16 array)
TIER_MASTER_RGB = 3  # Tier 3: Full-frame master RGB (uint8 array, lazy on-demand)

# Canon CR3 PRVW (Preview) UUID box signature
UUID_PRVW = bytes.fromhex('eaf42b5e1c984b88b9fbb7dc406e4d16')
DEFAULT_POOL_BYTES = 512 * 1024 * 1024  # 512 MB default memory budget


# ==============================================================================
# Standalone PRVW Box Extraction Helpers
# ==============================================================================


def extract_prvw_box(path):
    """Extracts the embedded PRVW preview JPEG bytes from a Canon CR3 file in < 0.5 ms.

    Returns the raw JPEG bytes, or None if the file is not a CR3 or lacks the PRVW box.
    """
    try:
        with open(path, 'rb') as f:
            # The PRVW UUID box is located in the CR3 header before mdat (first 128KB - 1MB)
            head = f.read(1024 * 1024)
        idx = head.find(UUID_PRVW)
        if idx == -1:
            return None
        box_start = idx - 8
        if box_start < 0:
            return None
        box_size = struct.unpack_from('>I', head, box_start)[0]
        jpg_start = head.find(b'\xff\xd8\xff', idx)
        if jpg_start == -1 or jpg_start >= box_start + box_size:
            return None
        jpg_data = head[jpg_start : box_start + box_size]
        eoi = jpg_data.rfind(b'\xff\xd9')
        if eoi == -1:
            return None
        return jpg_data[: eoi + 2]
    except (OSError, struct.error):
        return None


def extract_thumb(path):
    """Extracts a thumbnail-ready JPEG byte stream from path (< 2 ms).

    Tries the embedded PRVW JPEG box first; falls back to the full embedded JPEG.
    """
    prvw = extract_prvw_box(path)
    if prvw is not None:
        return prvw
    try:
        _, full_jpg = cr3.read_cr3(path)
        return full_jpg
    except (OSError, RuntimeError, ValueError):
        return b''


# ==============================================================================
# Buffer Entry & FrameBufferPool
# ==============================================================================


class _BufferEntry:
    """Internal cache entry wrapper with refcounting and burst pinning."""

    __slots__ = ('burst_id', 'bytes', 'data', 'key', 'last_access', 'pinned', 'refcount', 'tier')

    def __init__(self, key, data, tier, burst_id=None):
        self.key = key
        self.data = data
        self.tier = tier
        self.burst_id = burst_id
        self.bytes = data.nbytes if hasattr(data, 'nbytes') else len(data)
        self.refcount = 1
        self.last_access = time.monotonic()
        self.pinned = False


class FrameBufferPool:
    """Shared thread-safe reference-counted buffer cache for tiered progressive streaming.

    Features:
      - Multi-tier support: Tier 0 (thumb), Tier 1 (analysis gray), Tier 2 (Bayer ROI), Tier 3 (master RGB).
      - Burst-aware LRU eviction: keeps active burst frames pinned during navigation.
      - Zero-copy view handoff into numpy arrays.
    """

    def __init__(self, max_bytes=DEFAULT_POOL_BYTES):
        self.max_bytes = int(max_bytes)
        self.current_bytes = 0
        self.entries = OrderedDict()
        self.lock = threading.Lock()
        self.active_burst = None
        self.pinned_bursts = set()
        self.hits = 0
        self.misses = 0

    # --------------------------------------------------------------------------
    # Burst Pinning & Management
    # --------------------------------------------------------------------------

    def set_active_burst(self, burst_id):
        """Sets the active burst sequence ID for prioritized retention."""
        with self.lock:
            self.active_burst = str(burst_id) if burst_id is not None else None

    def pin_burst(self, burst_id):
        """Pins all buffers belonging to burst_id (or collection of burst IDs), preventing eviction."""
        with self.lock:
            bids = [str(b) for b in burst_id] if isinstance(burst_id, (list, tuple, set)) else [str(burst_id)]
            for bid in bids:
                self.pinned_bursts.add(bid)
                for e in self.entries.values():
                    if e.burst_id == bid:
                        e.pinned = True

    def unpin_burst(self, burst_id):
        """Unpins buffers belonging to burst_id (or collection of burst IDs), returning them to LRU rules."""
        with self.lock:
            bids = [str(b) for b in burst_id] if isinstance(burst_id, (list, tuple, set)) else [str(burst_id)]
            for bid in bids:
                self.pinned_bursts.discard(bid)
                for e in self.entries.values():
                    if e.burst_id == bid:
                        e.pinned = False
            self._evict_to_fit(0)

    # --------------------------------------------------------------------------
    # Keying & Cache Management
    # --------------------------------------------------------------------------

    def _make_key(self, path, tier, roi=None, extra=None):
        try:
            mtime_ns = os.stat(path).st_mtime_ns
        except OSError:
            mtime_ns = 0
        roi_tuple = tuple(roi) if roi is not None else None
        return (os.path.realpath(path), int(tier), mtime_ns, roi_tuple, extra)

    def _guess_burst_id(self, path, user_burst_id=None):
        if user_burst_id is not None:
            return str(user_burst_id)
        if self.active_burst is not None:
            return self.active_burst
        # Default burst ID from parent folder name
        return os.path.basename(os.path.dirname(os.path.realpath(path)))

    def _evict_to_fit(self, needed_bytes):
        """Burst-aware eviction: evicts unpinned out-of-burst buffers before active-burst buffers."""
        if self.current_bytes + needed_bytes <= self.max_bytes:
            return

        to_remove = []

        # Pass 1: Evict unreferenced, unpinned entries outside active_burst
        for k, e in self.entries.items():
            if e.refcount <= 0 and not e.pinned and (self.active_burst is None or e.burst_id != self.active_burst):
                to_remove.append(k)
                needed_bytes -= e.bytes
                if self.current_bytes - sum(self.entries[x].bytes for x in to_remove) <= self.max_bytes:
                    break

        # Pass 2: Evict unreferenced, unpinned entries inside active_burst (heavier tiers first)
        if self.current_bytes - sum(self.entries[x].bytes for x in to_remove) > self.max_bytes:
            for k, e in sorted(self.entries.items(), key=lambda item: -item[1].tier):
                if e.refcount <= 0 and not e.pinned and k not in to_remove:
                    to_remove.append(k)
                    if self.current_bytes - sum(self.entries[x].bytes for x in to_remove) <= self.max_bytes:
                        break

        for k in to_remove:
            self.current_bytes -= self.entries[k].bytes
            del self.entries[k]

    def release(self, path, tier, roi=None, extra=None):
        """Decrements the refcount of an acquired buffer."""
        key = self._make_key(path, tier, roi, extra)
        with self.lock:
            entry = self.entries.get(key)
            if entry is not None:
                entry.refcount = max(0, entry.refcount - 1)

    # --------------------------------------------------------------------------
    # Tiered Accessors
    # --------------------------------------------------------------------------

    def get_thumb(self, path, burst_id=None):
        """Tier 0: Filmstrip thumbnail JPEG bytes (< 2 ms).

        Returns cached JPEG bytes or extracts from embedded PRVW box.
        """
        key = self._make_key(path, TIER_THUMB)
        with self.lock:
            entry = self.entries.get(key)
            if entry is not None:
                entry.refcount += 1
                entry.last_access = time.monotonic()
                self.entries.move_to_end(key)
                self.hits += 1
                return entry.data
            self.misses += 1

        # Miss: extract PRVW preview JPEG
        data = extract_thumb(path)
        bid = self._guess_burst_id(path, burst_id)

        with self.lock:
            self._evict_to_fit(len(data))
            entry = _BufferEntry(key, data, TIER_THUMB, bid)
            if bid in self.pinned_bursts:
                entry.pinned = True
            self.entries[key] = entry
            self.current_bytes += entry.bytes
            return data

    def get_analysis_gray(self, path, prefer_prvw=True, burst_id=None):
        """Tier 1: Analysis Grayscale Frame (uint8 2D array, 2.2 - 2.8 MB).

        Decoded once via fast PRVW (1.9 ms) or 1/4 DCT TurboJPEG (35 ms).
        Shared by Camera Pan Phase Correlation, Motion Blobs, and Coarse Defocus Screening.
        """
        key = self._make_key(path, TIER_ANALYSIS_GRAY, extra=prefer_prvw)
        with self.lock:
            entry = self.entries.get(key)
            if entry is not None:
                entry.refcount += 1
                entry.last_access = time.monotonic()
                self.entries.move_to_end(key)
                self.hits += 1
                return entry.data
            self.misses += 1

        # Miss: decode grayscale
        gray = None
        if prefer_prvw:
            prvw_jpg = extract_prvw_box(path)
            if prvw_jpg is not None:
                try:
                    gray = np.ascontiguousarray(tjdec.decode(prvw_jpg, scale=1, gray=True))
                except (OSError, RuntimeError, ValueError):
                    gray = None

        if gray is None:
            _, full_jpg = cr3.read_cr3(path)
            gray = np.ascontiguousarray(tjdec.decode(full_jpg, scale=4, gray=True))

        bid = self._guess_burst_id(path, burst_id)
        with self.lock:
            self._evict_to_fit(gray.nbytes)
            entry = _BufferEntry(key, gray, TIER_ANALYSIS_GRAY, bid)
            if bid in self.pinned_bursts:
                entry.pinned = True
            self.entries[key] = entry
            self.current_bytes += entry.bytes
            return gray

    def get_raw_bayer_roi(self, path, roi_box, plane_mask=15, burst_id=None):
        """Tier 2: 1:1 Sensor Bayer ROI Window (uint16 2D array, ~2 - 4.5 MB).

        Decoded once via crxfast_decode_window (or rawcrop fallback).
        Shared by Split-Green Edge-Gated Cross Spectrum and Subpixel Landmark NCC tracking.
        """
        key = self._make_key(path, TIER_SENSOR_ROI, roi=roi_box, extra=plane_mask)
        with self.lock:
            entry = self.entries.get(key)
            if entry is not None:
                entry.refcount += 1
                entry.last_access = time.monotonic()
                self.entries.move_to_end(key)
                self.hits += 1
                return entry.data
            self.misses += 1

        # Miss: decode sensor window
        sx0, sy0, sx1, sy1 = (int(v) for v in roi_box)
        bayer = rawcrop.sensor(path, sx0, sy0, sx1, sy1, plane_mask=plane_mask)
        bayer = np.ascontiguousarray(bayer, dtype=np.uint16)

        bid = self._guess_burst_id(path, burst_id)
        with self.lock:
            self._evict_to_fit(bayer.nbytes)
            entry = _BufferEntry(key, bayer, TIER_SENSOR_ROI, bid)
            if bid in self.pinned_bursts:
                entry.pinned = True
            self.entries[key] = entry
            self.current_bytes += entry.bytes
            return bayer

    def get_master_rgb(self, path, burst_id=None):
        """Tier 3: 1:1 Full-Frame Master RGB (uint8 3D array, ~128 MB).

        Lazy on-demand only for 100% zoom pixel peeping. Never decoded in batch rating.
        """
        key = self._make_key(path, TIER_MASTER_RGB)
        with self.lock:
            entry = self.entries.get(key)
            if entry is not None:
                entry.refcount += 1
                entry.last_access = time.monotonic()
                self.entries.move_to_end(key)
                self.hits += 1
                return entry.data
            self.misses += 1

        # Miss: decode full master RGB
        _, full_jpg = cr3.read_cr3(path)
        rgb = np.ascontiguousarray(tjdec.decode(full_jpg, scale=1, gray=False))

        bid = self._guess_burst_id(path, burst_id)
        with self.lock:
            self._evict_to_fit(rgb.nbytes)
            entry = _BufferEntry(key, rgb, TIER_MASTER_RGB, bid)
            if bid in self.pinned_bursts:
                entry.pinned = True
            self.entries[key] = entry
            self.current_bytes += entry.bytes
            return rgb

    # --------------------------------------------------------------------------
    # Lease Context Manager
    # --------------------------------------------------------------------------

    @contextmanager
    def lease(self, path, tier, roi_box=None, **kwargs):
        """Context manager leasing a tiered buffer, releasing refcount upon exit."""
        if tier == TIER_THUMB:
            buf = self.get_thumb(path, **kwargs)
        elif tier == TIER_ANALYSIS_GRAY:
            buf = self.get_analysis_gray(path, **kwargs)
        elif tier == TIER_SENSOR_ROI:
            if roi_box is None:
                raise ValueError('Tier 2 SENSOR_ROI requires roi_box=(x0, y0, x1, y1)')
            buf = self.get_raw_bayer_roi(path, roi_box, **kwargs)
        elif tier == TIER_MASTER_RGB:
            buf = self.get_master_rgb(path, **kwargs)
        else:
            raise ValueError(f'Unknown buffer tier: {tier}')

        try:
            yield buf
        finally:
            extra = kwargs.get('prefer_prvw', True) if tier == TIER_ANALYSIS_GRAY else kwargs.get('plane_mask', 15)
            self.release(path, tier, roi_box, extra=extra)

    # --------------------------------------------------------------------------
    # Diagnostics & Stats
    # --------------------------------------------------------------------------

    def stats(self):
        """Returns buffer pool utilization and cache hit statistics."""
        with self.lock:
            total_reqs = self.hits + self.misses
            hit_rate = (self.hits / total_reqs * 100.0) if total_reqs > 0 else 0.0
            return {
                'current_bytes': self.current_bytes,
                'max_bytes': self.max_bytes,
                'entries': len(self.entries),
                'hits': self.hits,
                'misses': self.misses,
                'hit_rate_pct': hit_rate,
                'active_burst': self.active_burst,
                'pinned_bursts': list(self.pinned_bursts),
            }

    def clear(self):
        """Flushes all cached buffers from memory."""
        with self.lock:
            self.entries.clear()
            self.current_bytes = 0
            self.pinned_bursts.clear()


# ==============================================================================
# Global Shared Singleton Pool
# ==============================================================================

_GLOBAL_POOL = None
_POOL_LOCK = threading.Lock()


def get_pool(max_bytes=DEFAULT_POOL_BYTES):
    """Returns the process-wide FrameBufferPool singleton."""
    global _GLOBAL_POOL
    if _GLOBAL_POOL is None:
        with _POOL_LOCK:
            if _GLOBAL_POOL is None:
                _GLOBAL_POOL = FrameBufferPool(max_bytes=max_bytes)
    return _GLOBAL_POOL


@contextmanager
def lease(path, tier, roi_box=None, pool=None, **kwargs):
    """Context manager leasing a tiered buffer from pool (defaulting to process singleton).

    Example:
        with lease(path, TIER_ANALYSIS_GRAY) as gray:
            ...
    """
    p = pool or get_pool()
    with p.lease(path, tier=tier, roi_box=roi_box, **kwargs) as buf:
        yield buf
