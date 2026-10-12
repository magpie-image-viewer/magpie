# RAW view performance: state and next ideas (2026-10-12)

The experimental RAW view (Shift+S: JPEG / RAW full / RAW pruned) serves a full-size 8192 x 5464 render of the CR3 from
`GET /api/full?r=raw|rawp` (`field/rawrender.py full_jpeg`). This note records where its time goes after today's work and
the ideas not yet done, with their expected gain. Measurements: Zen 5, 16 logical CPUs, 8 decode threads, 16 JPEG
threads, one frame per noise band (testsets f100 ISO 400, 2000, 3200, 6400, 8000; f300 ISO 12800), full and pruned.

## Where it stands

- Endpoint, cold request, median per frame:
  - before today's encode work: full 220-262 ms, pruned 174-195 ms;
  - now (crxfast `da8ae06`, magpie `804ef3f`): full 99-120 ms (median 105.6), pruned 69-77 ms (median 72.8).
- Stages, in process, quiet machine: full about 103 ms = decode about 54-63 + render about 18 + open and dark-strip
  measure about 13 + JPEG encode about 15. Pruned about 70 ms (decode about 25).
- Accuracy: rendered RGB bit-identical to the first C++ render; the JPEG decodes to the same pixels as PIL q92 4:2:0
  (12/12 frame x mode), files +0.003 to +0.044 % from the restart markers.
- Off-the-shelf CR3 to JPEG on the same frames (full 45 MP; the machine was loaded, about +-20 %): RawTherapee CLI
  (default profile, q92) 4.0-5.0 s; rawpy / LibRaw 0.22 AHD or bilinear + PIL q92 0.80-0.95 s; dcraw_emu AHD without
  JPEG 0.95-1.48 s. Not quality matched: they demosaic better (AHD, AMaZE) and RawTherapee sharpens.

Work log and validator: `magpie-data/_scratch/hawk-rawview/LEDGER.md` and `validate.py` there (frozen baseline,
interleaved timing, noise floor).

## Done today

- C++ render `crxfast_render` (Malvar-He-Cutler, highlight clip, matrix, tone LUT), then the two-pass row that lets the
  colour step vectorise: render call 104-111 ms to 71-75 ms (full), byte-identical.
- Threaded JPEG encode `crxfast_encode_jpeg` (libjpeg-turbo, one MCU row per task, restart markers spliced into one
  baseline JPEG): encode 132 ms to about 15 ms.

## Tried and rejected

- simplejpeg instead of PIL: 21 % faster encode, but decoded pixels differ by up to 20 levels (mean 1.9).
- PIL strips on a thread pool: PIL holds the GIL, slower than one thread. On a process pool: 1.51x, but 16 spawned
  Python processes (start-up and memory, Windows untested); superseded by the native encoder.
- Sub-row JPEG segments (128 down to 4 MCUs): no faster than one MCU row per task, files +0.11 % to +3.7 %. Whole
  strips per thread lose to load imbalance. 2D tiles are impossible inside one baseline JPEG (raster scan order).
- Fused render + encode per 16-row band: identical bytes, but 5-13 % slower; each band recomputes 4 pad rows of the
  mosaic (about 25 % extra mosaic work), more than the cache gain.
- Window buffer reuse across calls and other render band sizes (8, 16, 32 rows): no gain beyond noise.

## Next ideas, by expected gain

1. Overlap decode with render and encode: start rendering and encoding bands as soon as the decoded rows they need are
   ready, instead of after the whole decode. Expected -15 to -25 ms on full. Needs a row-progress signal from the
   crxfast decode.
2. Overlap the file open and the dark-strip measure (`rawcrop.info`, about 13 ms) with the decode: black levels are only
   needed at render time, so split the crxfast API (decode first, black levels passed to the render step). Expected up
   to -9 ms.
3. Persistent caller-owned output buffer for the RGB image and the JPEG bytes (fresh-page faults and one copy).
   Expected -2 to -5 ms.
4. The CRX entropy decoder (`decodeLineNoRefPrevLine`, 35 % of samples; it scales only 2.15x from 1 to 8 threads because
   work is split by the 4 colour planes). Any gain needs parallelism inside a plane, which the CRX bitstream may not
   allow. Unknown gain; a separate code-hawk run with a bit-identical contract on the decoded mosaic.
5. Fit-size RAW preview for the fit view: pruned decode, 2x2 binning instead of demosaic, encode at 1620 px.
   Estimated about 35 ms per preview (not measured). Makes RAW at fit cheap instead of sending the full image.
6. Server prefetch of the neighbouring frames' RAW renders, so most latency hides while browsing. Saves up to the whole
   request time on sequential browsing; costs CPU and memory (about 10-25 MB per cached JPEG).

## Open quality and size items (not speed)

- File size: q92 RAW renders are 6.7-25 MB (ISO 8000 full 20.4 MB against 6.5 MB for the camera JPEG), because there is
  no noise reduction. Options: light chroma noise reduction, or a lower JPEG quality for the RAW view. Matters on phones
  and Wi-Fi.
- Tone: one global exposure constant (k = 1.74, knee 0.8). ISO 400 frames render about 16 % darker than the camera JPEG;
  colours are less saturated (no picture style).
- No lens corrections, no denoise, no sharpening.
- Not tested: Windows / MSVC and macOS builds of the JPEG export (libjpeg-turbo from vcpkg on Windows); a libjpeg-turbo
  other than the system 3.2.0; decoding of the new JPEGs in the browser beyond the user's Shift+S check.
