# imgcore facade: plan and first-pass call map (2026-10-26)

Owner: "can we turn it into the final endpoint for the python runners so everything goes through it?" and "Let's not
pin anything for the development stage, and only care about that for releases." and (monolib) "One call to decode,
rate, and do everything required would be great ... or rerate the shot with updated coordinates."

## Built (imgcore `facade/`, ABI 0 unstable)
Owned ref-counted buffers, `imc_open` / info, `imc_decode` into an owned buffer, `imc_ob_variance`,
`imc_measure_tiles`; all bit-identical to direct calls (`facade_test`, `IMC_TEST_CR3`). `imc_rate` / `imc_rerate`
are declared and return `IMC_E_UNSUPPORTED`. Result = named flat doubles (`imc_result_count/name`), so a new cache
column needs no ABI change.

## GIL
Every native call goes through `ctypes.CDLL`, which drops the GIL for the call; the first pass runs in a process
pool. What is left is the Python glue between ~30 calls per frame (numpy slices and copies, marshalling) in the
viewer's threads. Coarse calls remove most of it. Not measured yet.

## First-pass call chain per frame (read from source, not run)
- JPEG side: `cr3.read_cr3`, `fastmeta.get` (crxfast meta JSON), `tjdec.header`, `precap.read`, preview gdesc
  (`sharp_jpeg_decode`, PIL resize); box-dependent: `sharp.region`, `tjdec.decode_gray`, `fastsharp.measures`
  (libr52fa), `sharp_measure_tiles` 120/240, `jpeg_tone` (numpy), `blurmeter.rate_crop`.
- RAW side (`rawgate.features` -> `_noise_read`): `rawcrop.info`, window geometry (Python), `crxfast_decode_window`
  (+ full `np.array` copy), `rawfeat.measure_rows`, `sharp_raw_ob_variance`, `sharp_raw_noise_frame`,
  `crxfast_shrink_hf` (after `ascontiguousarray`), `fk_luma_mhc_u16`, `tone_m` (numpy), `sharp_measure_tiles`,
  `sharp_raw_lum_features`, `emptytarget.measure` (numpy FFT), `sharp_raw_cutoff`, `sharp_raw_mosaic_edge_width`.
- Independent of box and mask: metadata, tj header, preview gdesc, `crxfast_open/info`, black/dark strip rows.
  The subject mask is not used in the first pass (only a later subject re-rate).
- Cache: `CACHE_V` c27, `GATE_V` g23, `MODEL_V` lib3g16g; a port that moves values bumps them, a bit-identical one not.

## Stages
A. Facade skeleton and primitives (done). B. Composites over steps that are already native (decode band + OB +
noise frame in one call). C. Bit-identical C++ ports of the Python-only steps: `measure_rows`, luma MHC + tone,
`emptytarget`, `jpeg_tone`, `blurmeter`, `fastsharp`, window geometry. D. `imc_rate` / `imc_rerate` (re-rate reuses
the retained band when the new window lies inside it). E. Python binding `field/imgapi.py` -> facade, then LTO
across crxfast + sharplib needs static builds (the earlier flag study found no gain on the shared libs).

## Done 2026-10-26 evening (native-port9)
`imc_frame_adopt` (wraps rawcrop's crxfast handle: the facade shares the process's crxfast and sharplib by soname,
checked with `imc_linked_symbol`), `imc_raw_read` (rawgate._noise_read in one call, identical values on bif and diag),
the retained read and `imc_rate` / `imc_rerate` (RAW side; JPEG and blur still `IMC_E_UNSUPPORTED`). Binding
`field/facade.py`, wired into `rawgate._noise_read`, off when the facade is not built. First pass: no measurable change
(96.3 / 97.9 against 96.6 / 97.0 ms on 50 bif frames, interleaved); re-rate inside the read 1.5-5 ms against ~50.
Left: `launch.py` does not build the facade yet; the JPEG side (`fastframe.analyse`) is still Python orchestration.

## Open
Measure the boundary cost (calls, bytes copied, Python time per frame on diag and bif) before stage C.
