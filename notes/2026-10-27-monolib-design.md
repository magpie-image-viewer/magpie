# Monolib: one call to decode and rate a frame (design, 2026-10-27)

Owner: "One call to decode, rate, and do everything required would be great. We could provide an API that would either do
both, or rerate the shot with updated coordinates (like for AF box -> Subject recognition mask switch)." and "Let's port
everything, I want as little done in python as possible, it should be a UI controller."

## Where the time is (measured)

py-spy `--native` on main 1432c6f (bif, 116 frames, 2 reps): 94.3 % of the first pass runs inside the native libraries.
The Python side is 5.7 %, about 7 ms a frame:
- JPEG side, about 2-2.5 ms: `fastsharp.measures` 1.3 % (the float32 copy of the crop, the numpy box mean and std),
  `fastframe.analyse` glue 0.2 %, metadata JSON (`fastmeta`) 0.3 %, Diffraction Correction and classification 0.2 %.
- RAW side, about 1.5 ms: `plane_means` in the noise route 0.6 %, ctypes views and glue.
- File reads and the interpreter: the rest.

Native, by caller: the RAW read (the facade's `imc_raw_read`, decode included) 32 %, Box Edges `sharp_measure_tiles`
23 %, the JPEG decode 13 %, RAW Edge Width 7 %, Empty Target 5 %.

So moving the JPEG-side orchestration to C can save at most about 2 ms a frame (under 2 %) on the first pass. The real win
of a single library is the re-rate: today a box change or a Subject mask switch decodes the JPEG region and the RAW band
again (about 60 ms of a 110 ms measurement).

## What "decode + rate everything" covers

The facade (imgcore `facade/`, `libimgcore_facade`, loaded by `field/facade.py`) owns the per-frame state:
- `imc_raw_read`: geometry, one RAW decode from column 0, Dark Strip, read-noise variance, Frame Noise. The decoded band
  stays with the frame. Done in native-port9.
- `imc_jpeg_read`: the grey decode of the box region (`sharp_jpeg_decode`), Box Edges (`sharp_measure_tiles`, the two
  tile sizes) and the box's tone percentiles (`sharp_u8_percentiles`). The decoded grey stays with the frame. New.
- `imc_rate` / `imc_rerate`: the RAW side as named values. A re-rate reuses the kept band and grey when the new
  coordinates lie inside them.

Stays in Python, as the UI controller:
- metadata and the row assembly (names, the merged inputs);
- the model (`cppmodel.classify`, `merged`, `levelv3`): small, and it changes with every refit;
- caches, scheduling, the pool, the HTTP API, the page.

The readings on the kept buffers stay as they are, each already one native call: Empty Target, Spectral Cutoff, RAW
Edge Width, RAW Detail, RAW Box grey, Blur Meter. `fastsharp` stays in the in-repo boxkern library.

## Rules

- Bit-identical to the separate calls (refactor rule): the composite calls the same library functions on the same
  pixels. A sub-view of a kept grey keeps an even offset (the library rounds its box region down to an even pixel).
- Every export is probed (`hasattr`, `imc_result_name('planes')`, `jpeg_ok`); a build without it runs the old path.
- The facade must share the process's crxfast and sharplib (`imc_linked_symbol`); else it stays off.

## Re-rate state and its limit

`rawgate.add_to_row(keep=True)` (used by `track.measure`) leaves the frame open with its kept reads (`rawcrop.KEEP`, 4
frames). A re-rate of the same frame in the same process then decodes nothing new when its read lies inside the kept one.

Limit: the viewer runs re-rates as pool jobs (`trackjob.measure_box`, `roi_job`), and a process pool cannot send a frame's
jobs to the worker that holds its state. The win shows only where one process re-rates a frame (the thread fallback, the
seed frame, the CLI). Owner's decision: route a frame's re-rate jobs to one worker (keyed by file), or run the selected
frame's re-rates in the viewer process (the native calls drop the GIL).

## Not done here

The Blur Meter and `fastsharp` inside the composite: the box mean and std are numpy float32 reductions, which would need
numpy's pairwise order reproduced in C to stay bit-identical, for about 1.5 ms a frame.
