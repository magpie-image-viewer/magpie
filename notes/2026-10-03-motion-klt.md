# Motion overlay with a KLT point tracker (2026-10-03)

Branches: magpie `motion-klt`, sharplib `motion-klt`. View only: nothing feeds the tracker, the subject finder or a focus value. The reference boxes below are the nano detector chain, NOT human ground truth.

## Design

- sharplib `src/klt.cpp`, C ABI `sharp_klt_*` (open, push, finish, get, close; `sharp_version` stays 3, the Python side probes the symbol). `src/motion_pc.h` shares the phase-correlation helpers with `sharp_motion_mh`.
- Input: grey frames at 1/4 scale, reduced by 2 more inside the library (parameter `reduce`). Shi-Tomasi corners per 32 px bucket, re-seeded in empty buckets each frame. Pyramidal inverse-compositional LK (4 levels, 15 px window, mean-free), forward-backward check on the two finest levels.
- Big pans (1100-1200 px per frame): each step is seeded with the phase-correlation peaks of the MH code plus the zero shift; the lowest residual wins (our own design). Lazy by default (next seed only when the first fits badly); `try_all` tries all.
- RANSAC affine background per step; residual velocity per point windowed over `hwin` frames; single-link grouping of moving points; ids matched across frames by shared tracks or box overlap with `gap` tolerance. A `held` flag marks a blob that the pan holds still. Edge margin 40 px.
- Defaults were loosened after real bursts gave no blobs with the strict synthetic values; the tests use a strict set (comment in `tests/klt_test.cpp`).
- magpie: `field/motion.py` (MOTION_V=2), `GET /api/motion` (async job, polling), overlay on key N in `viewer/index.html`. OpenCV and DIS removed.
- Blob rows `[frame, id, x0, y0, x1, y1, npts, vx, vy, age, life, held]` are meant to be handed later to the subject detection as candidate boxes.

## Numbers (4 panning bursts of the 101EOSR5 card, default parameters)

Reference: nano chain box per frame (not human ground truth). hit = blob contains the reference box centre; touch = a blob overlaps the box; false = blobs not overlapping the box, per reference frame.

- pan142 (0142-0184, 43 frames, two pigeons, fast pan): hit 40.0 %, touch 82.5 %, 1.88 blobs/frame, false 0.97/frame, 6 distinct ids, 0 id changes in 6 pairs, 48.4 ms/frame.
- pan329 (23 frames, slow pan, cluttered branches): hit 52.9 %, touch 82.4 %, 7.61 blobs/frame, false 5.0/frame, 4 ids, 3 id changes in 8 pairs, 33.0 ms/frame.
- pan687 (25 frames): hit 0 %, touch 54.2 %, 0.8 blobs/frame, false 0.08/frame, 27.7 ms/frame.
- pan730 (28 frames): hit 20.0 %, touch 60.0 %, 0.71 blobs/frame, false 0.13/frame, 2 ids, 0 id changes in 1 pair, 35.5 ms/frame.

Old Pan Vectors MH per-pair clusters, same frames and boxes (`field/motion.py` of main, 'mh'; hit counted per pair on the first frame; clusters per pair; ms per pair):
- pan142: hit 25.6 %, 2.31 clusters, false 1.49, 36.9 ms.
- pan329: 0.0 %, 2.00, 0.94, 33.7 ms.
- pan687: 8.7 %, 0.38, 0.0, 34.5 ms.
- pan730: 40.0 %, 0.67, 0.0, 34.9 ms.
No ids exist in the pair clusters, so id stability has no baseline.

Variants (hit / touch / false per frame / ms per frame, pan142, 329, 687, 730):
- `reduce` 4: 17.5, 29.4, 8.3, 20.0 hit; 39.6, 24.4, 21.1, 30.1 ms.
- `try_all` 1: 37.5, 52.9, 0.0, 13.3 hit; 94.7, 60.3, 58.8, 73.6 ms.

Timing (sharplib call only, from `ms.frame` of `field.motion.track`, single thread) as above. Synthetic test at 2048x1366 with a 700 px pan, defaults: 175 ms per frame (many tracks; not the real-burst figure). End to end through `/api/motion`, cold, fresh state, includes the CR3 preview decode: 0142 12.2 s (43 frames), 0329 2.2 s (23), 0730 2.5 s (28); warm (cached) 10 ms.

## Screenshots (headless Chrome 1920x1080, scratch folder, not tracked)

`s_0142_fit.png`, `s_0142_z.png`, `s_0150_fit.png`, `s_0329_fit.png`, `s_0329_z.png`, `s_0730_fit.png`, `s_0730_z.png` in the scratch `klt` folder.

## Open and unverified

- No near-static-background burst was found among the four scratch bursts; not evaluated.
- Subject coverage is partial. The pan329 scene (branches) gives many false blobs and id changes.
- ASAN+UBSAN build passes klt_test; its track count differs from the SIMD build (compiled without the per-file AVX flags).
- Windows and MSVC builds were not run.
- The first cold call (12 s for 43 frames) includes first-use costs; not split further.
