import os, sys, time, struct
import numpy as np
import ctypes as C

# Add magpie/field to sys.path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
from field import cr3, tjdec

# Also load crxfast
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

# Test file
test_file = os.path.join(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'),
    'magpie-data',
    'testsets',
    'f300',
    'R52_0199.CR3',
)
print(f"Testing on file: {test_file}")

# 1. Benchmark Tier 0: Thumbnail extraction and decode
# Let us test 1/8 TurboJPEG decode vs THMB box
head, full_jpg = cr3.read_cr3(test_file)
print(f"Full embedded JPEG size: {len(full_jpg) / 1024 / 1024:.2f} MB")

# Method A: TurboJPEG scale 1/8
times_t0_tj = []
for _ in range(10):
    t0 = time.perf_counter()
    thumb_tj = tjdec.decode(full_jpg, scale=8, gray=False)
    t1 = time.perf_counter()
    times_t0_tj.append((t1 - t0) * 1000.0)

print(
    f"Tier 0 (TurboJPEG 1/8 RGB): shape={thumb_tj.shape}, latency={min(times_t0_tj):.2f} ms (mean {np.mean(times_t0_tj):.2f} ms)"
)

# Method B: TurboJPEG scale 1/8 Gray
times_t0_tj_gray = []
for _ in range(10):
    t0 = time.perf_counter()
    thumb_tj_gray = tjdec.decode(full_jpg, scale=8, gray=True)
    t1 = time.perf_counter()
    times_t0_tj_gray.append((t1 - t0) * 1000.0)

print(
    f"Tier 0 (TurboJPEG 1/8 Gray): shape={thumb_tj_gray.shape}, latency={min(times_t0_tj_gray):.2f} ms (mean {np.mean(times_t0_tj_gray):.2f} ms)"
)

# 2. Benchmark Tier 1: Analysis Grayscale Frame (1/4 scale)
times_t1 = []
for _ in range(10):
    t0 = time.perf_counter()
    gray_1_4 = tjdec.decode(full_jpg, scale=4, gray=True)
    t1 = time.perf_counter()
    times_t1.append((t1 - t0) * 1000.0)

print(
    f"Tier 1 (TurboJPEG 1/4 Gray): shape={gray_1_4.shape}, bytes={gray_1_4.nbytes / 1024 / 1024:.2f} MB, latency={min(times_t1):.2f} ms (mean {np.mean(times_t1):.2f} ms)"
)

# 3. Benchmark Tier 2: High-Resolution Sensor Bayer ROI Window
h = C.c_void_p()
crx_lib.crxfast_open(test_file.encode(), C.byref(h))
# Center box 1500x1500
W_roi, H_roi = 1500, 1500
roi_buf = np.zeros((H_roi, W_roi), dtype=np.uint16)
roi_im = IcImage(roi_buf.ctypes.data, W_roi, H_roi, W_roi, 2, 3)
roi_box = IcBox(3500, 2000, 5000, 3500)

times_t2 = []
for _ in range(10):
    t0 = time.perf_counter()
    crx_lib.crxfast_decode_window(h, C.byref(roi_box), 15, 8, 32, C.byref(roi_im))
    t1 = time.perf_counter()
    times_t2.append((t1 - t0) * 1000.0)

print(
    f"Tier 2 (crxfast 1500x1500 Bayer ROI 8T): shape={roi_buf.shape}, bytes={roi_buf.nbytes / 1024 / 1024:.2f} MB, latency={min(times_t2):.2f} ms (mean {np.mean(times_t2):.2f} ms)"
)

# 3b. Tier 2 with plane_mask=6 (Green only for noise/landmark)
times_t2_g = []
for _ in range(10):
    t0 = time.perf_counter()
    crx_lib.crxfast_decode_window(h, C.byref(roi_box), 6, 8, 32, C.byref(roi_im))
    t1 = time.perf_counter()
    times_t2_g.append((t1 - t0) * 1000.0)

print(
    f"Tier 2 (crxfast 1500x1500 Green-only ROI 8T): latency={min(times_t2_g):.2f} ms (mean {np.mean(times_t2_g):.2f} ms)"
)
crx_lib.crxfast_close(h)

# 4. Benchmark Tier 3: Full-Frame Master RGB
times_t3 = []
for _ in range(3):
    t0 = time.perf_counter()
    full_rgb = tjdec.decode(full_jpg, scale=1, gray=False)
    t1 = time.perf_counter()
    times_t3.append((t1 - t0) * 1000.0)

print(
    f"Tier 3 (TurboJPEG Full RGB): shape={full_rgb.shape}, bytes={full_rgb.nbytes / 1024 / 1024:.2f} MB, latency={min(times_t3):.2f} ms (mean {np.mean(times_t3):.2f} ms)"
)
