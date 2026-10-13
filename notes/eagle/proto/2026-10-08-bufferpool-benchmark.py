import os, sys, time, glob, struct
import numpy as np
import ctypes as C
from collections import OrderedDict

# Setup paths
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
from field import cr3, tjdec

# Load crxfast
crx_lib = C.CDLL(
    os.path.join(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'),
        '..',
        'crxfast',
        'build',
        'libcrxfast.so',
    )
)


class IcBox(C.Structure):
    _fields_ = [("x0", C.c_int), ("y0", C.c_int), ("x1", C.c_int), ("y1", C.c_int)]


class IcImage(C.Structure):
    _fields_ = [
        ("data", C.c_void_p),
        ("width", C.c_int32),
        ("height", C.c_int32),
        ("stride", C.c_ssize_t),
        ("pixel", C.c_int32),
        ("layout", C.c_int32),
    ]


crx_lib.crxfast_open.argtypes = [C.c_char_p, C.POINTER(C.c_void_p)]
crx_lib.crxfast_open.restype = C.c_int
crx_lib.crxfast_decode_window.argtypes = [C.c_void_p, C.POINTER(IcBox), C.c_int, C.c_int, C.c_int, C.POINTER(IcImage)]
crx_lib.crxfast_decode_window.restype = C.c_int
crx_lib.crxfast_close.argtypes = [C.c_void_p]

# Select 10 burst frames
f300_files = sorted(
    glob.glob(
        os.path.join(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'),
            'magpie-data',
            'testsets',
            'f300',
            '*.CR3',
        )
    )
)[:10]
print(f"Selected {len(f300_files)} burst test frames:")
for f in f300_files[:3]:
    print(f"  {os.path.basename(f)}")
print("  ...")


# ==============================================================================
# Helper functions for Tier decodes
# ==============================================================================
def extract_tier0_thumb(path):
    # Tier 0: Direct embedded PRVW JPEG decode at 1/4 scale (< 2 ms)
    with open(path, "rb") as f:
        head = f.read(1024 * 1024)
    uuid_tag = bytes.fromhex("eaf42b5e1c984b88b9fbb7dc406e4d16")
    idx = head.find(uuid_tag)
    if idx != -1:
        box_start = idx - 8
        box_size = struct.unpack_from(">I", head, box_start)[0]
        jpg_start = head.find(b"\xff\xd8\xff", idx)
        jpg_data = head[jpg_start : box_start + box_size]
        eoi = jpg_data.rfind(b"\xff\xd9")
        if eoi != -1:
            clean_jpg = jpg_data[: eoi + 2]
            return tjdec.decode(clean_jpg, scale=4, gray=False)
    # Fallback: 1/8 scale of full JPEG
    _, full_jpg = cr3.read_cr3(path)
    return tjdec.decode(full_jpg, scale=8, gray=False)


def decode_tier1_gray(path):
    # Tier 1: 1/4 scale analysis grayscale
    _, full_jpg = cr3.read_cr3(path)
    return tjdec.decode(full_jpg, scale=4, gray=True)


def decode_tier2_bayer(path, box=(3500, 2000, 5000, 3500)):
    # Tier 2: Sensor Bayer ROI Window
    h = C.c_void_p()
    if crx_lib.crxfast_open(path.encode(), C.byref(h)) != 0:
        return None
    w = box[2] - box[0]
    h_dim = box[3] - box[1]
    buf = np.zeros((h_dim, w), dtype=np.uint16)
    im = IcImage(buf.ctypes.data, w, h_dim, w, 2, 3)
    cbox = IcBox(box[0], box[1], box[2], box[3])
    crx_lib.crxfast_decode_window(h, C.byref(cbox), 15, 8, 32, C.byref(im))
    crx_lib.crxfast_close(h)
    return buf


# ==============================================================================
# Pipeline A: Unpooled Baseline (Redundant Decodes across Subsystems)
# ==============================================================================
print("\n--- Running Baseline Unpooled Pipeline ---")
t0_base = time.perf_counter()
base_alloc_bytes = 0
base_decode_count = 0

for p in f300_files:
    # 1. Filmstrip navigation renders thumbnail
    t0 = extract_tier0_thumb(p)
    base_alloc_bytes += t0.nbytes
    base_decode_count += 1

    # 2. Subsystem 3 (Camera Pan Phase Correlation) decodes 1/4 grayscale
    g_pan = decode_tier1_gray(p)
    base_alloc_bytes += g_pan.nbytes
    base_decode_count += 1

    # 3. Subsystem 4 (Motion Blobs & Track) decodes 1/4 grayscale AGAIN
    g_mot = decode_tier1_gray(p)
    base_alloc_bytes += g_mot.nbytes
    base_decode_count += 1

    # 4. Coarse Screening / Defocus check decodes 1/4 grayscale AGAIN
    g_def = decode_tier1_gray(p)
    base_alloc_bytes += g_def.nbytes
    base_decode_count += 1

    # 5. Subsystem 5 (Sharpness / RAW Cross-Spectrum) decodes RAW Bayer ROI
    roi_raw = decode_tier2_bayer(p)
    base_alloc_bytes += roi_raw.nbytes
    base_decode_count += 1

    # 6. Landmark NCC / KLT tracking re-decodes RAW Bayer ROI for subpixel alignment
    roi_raw_track = decode_tier2_bayer(p)
    base_alloc_bytes += roi_raw_track.nbytes
    base_decode_count += 1

t1_base = time.perf_counter()
base_elapsed_ms = (t1_base - t0_base) * 1000.0

print(f"Baseline Unpooled Total Time: {base_elapsed_ms:.1f} ms ({base_elapsed_ms / len(f300_files):.1f} ms/frame)")
print(f"Total Decodes: {base_decode_count} ({base_decode_count // len(f300_files)} decodes/frame)")
print(
    f"Total Allocated Buffer Memory: {base_alloc_bytes / (1024 * 1024):.1f} MB ({base_alloc_bytes / len(f300_files) / (1024 * 1024):.1f} MB/frame)"
)

# ==============================================================================
# Pipeline B: Multi-Tier Progressive Streaming Codec with FrameBufferPool
# ==============================================================================
print("\n--- Running Multi-Tier Progressive Pipeline with FrameBufferPool ---")


class FrameBufferPool:
    def __init__(self, max_bytes=256 * 1024 * 1024):
        self.max_bytes = max_bytes
        self.pool = OrderedDict()
        self.hits = 0
        self.misses = 0
        self.total_alloc_bytes = 0

    def get_or_decode(self, path, tier, decoder_fn, roi=None):
        mtime = os.path.getmtime(path)
        key = (path, tier, mtime, roi)
        if key in self.pool:
            self.hits += 1
            self.pool.move_to_end(key)
            return self.pool[key]
        self.misses += 1
        arr = decoder_fn()
        self.total_alloc_bytes += arr.nbytes
        self.pool[key] = arr
        return arr


buffer_pool = FrameBufferPool()
t0_pool = time.perf_counter()

for p in f300_files:
    roi_box = (3500, 2000, 5000, 3500)

    # 1. Filmstrip navigation renders thumbnail (Tier 0)
    t0 = buffer_pool.get_or_decode(p, 0, lambda: extract_tier0_thumb(p))

    # 2. Subsystem 3 (Camera Pan Phase Correlation) requests Tier 1 Analysis Gray
    g_pan = buffer_pool.get_or_decode(p, 1, lambda: decode_tier1_gray(p))

    # 3. Subsystem 4 (Motion Blobs & Track) requests Tier 1 Analysis Gray -> POOL HIT!
    g_mot = buffer_pool.get_or_decode(p, 1, lambda: decode_tier1_gray(p))

    # 4. Coarse Screening / Defocus check requests Tier 1 Analysis Gray -> POOL HIT!
    g_def = buffer_pool.get_or_decode(p, 1, lambda: decode_tier1_gray(p))

    # 5. Subsystem 5 (Sharpness / RAW Cross-Spectrum) requests Tier 2 Bayer ROI
    roi_raw = buffer_pool.get_or_decode(p, 2, lambda: decode_tier2_bayer(p, roi_box), roi=roi_box)

    # 6. Landmark NCC / KLT tracking requests Tier 2 Bayer ROI -> POOL HIT!
    roi_raw_track = buffer_pool.get_or_decode(p, 2, lambda: decode_tier2_bayer(p, roi_box), roi=roi_box)

t1_pool = time.perf_counter()
pool_elapsed_ms = (t1_pool - t0_pool) * 1000.0

print(f"Pooled Pipeline Total Time: {pool_elapsed_ms:.1f} ms ({pool_elapsed_ms / len(f300_files):.1f} ms/frame)")
print(f"Total Decodes: {buffer_pool.misses} ({buffer_pool.misses / len(f300_files):.1f} decodes/frame)")
print(
    f"Pool Hits: {buffer_pool.hits} (Hit Rate: {buffer_pool.hits / (buffer_pool.hits + buffer_pool.misses) * 100:.1f}%)"
)
print(
    f"Total Allocated Buffer Memory: {buffer_pool.total_alloc_bytes / (1024 * 1024):.1f} MB ({buffer_pool.total_alloc_bytes / len(f300_files) / (1024 * 1024):.1f} MB/frame)"
)

# Compute Speedup & Savings
speedup = base_elapsed_ms / pool_elapsed_ms
mem_savings = (1.0 - buffer_pool.total_alloc_bytes / base_alloc_bytes) * 100.0
print(f"\n=======================================================")
print(f"SPEEDUP: {speedup:.2f}x FASTER ({base_elapsed_ms:.1f} ms -> {pool_elapsed_ms:.1f} ms)")
print(
    f"MEMORY CHURN REDUCTION: {mem_savings:.1f}% SAVED ({base_alloc_bytes / (1024 * 1024):.1f} MB -> {buffer_pool.total_alloc_bytes / (1024 * 1024):.1f} MB)"
)
print(
    f"DECODE OPERATIONS ELIMINATED: {base_decode_count - buffer_pool.misses} out of {base_decode_count} ({(base_decode_count - buffer_pool.misses) / base_decode_count * 100:.1f}% eliminated)"
)
print(f"=======================================================")
