# mimalloc profile (imgcore plan Task 6.4), 2026-10-05

Decision: no mimalloc. The allocator is far below the plan's 5 % gate in every module, so Step 2 is not started.

## Setup

- sharplib main `30deb74` (ABI 4), RelWithDebInfo build (`-O2 -g -fno-omit-frame-pointer`) in `$MAGPIE_DATA/build/p6-alloc`.
- Pan burst `101EOSR5` copy, frames R52_0142..0151 and R52_0340..0349, 30 repetitions = 600 frames per module.
- Inputs decoded once outside the profiled window; the profile covers library work plus the ctypes call.
- Modules: Pan Diff (`motion.track`, `sharp_pdiff_*`, 5+ threads), KLT (`sharp_klt_*` driven directly; the runtime does not call it today), subject finder (`subject_cpu.finder`, `sharp_subject_rgb`, 1 thread).
- `perf record -F 2999 -g --call-graph fp -D 6000`, user-space only (`perf_event_paranoid` 2). glibc is stripped; `malloc.c` internals were classified by address range (heuristic).
- Cross-check: an LD_PRELOAD shim that times every malloc/calloc/realloc/free with rdtsc (upper bound).

## Results

- Pan Diff: allocator 0.34 % of samples (shim: 0.30 % of user CPU). 847 mallocs and 33.9 MB requested per frame; 11.6 allocations of 128 KiB or more per frame.
- KLT: allocator 0.69 % of samples (shim: 1.14 %). 13054 mallocs and 12.5 MB per frame.
- Subject finder: allocator 0.04 % of samples (shim: 0.22 %). 202 mallocs and 6.6 MB per frame.
- Kernel side (bounded via `sys` time): page faults, mmap and munmap stay under 2.2 % of CPU time in every module. glibc's dynamic mmap threshold serves the repeated large buffers from the heap.

## Not covered

- `sharp_track_match`, `sharp_track_peaks` and the crawl tracker (used by `field/track.py`) were not profiled.
- Windows and macOS allocators were not measured; the Windows CRT heap may behave differently.
