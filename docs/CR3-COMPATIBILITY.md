# CR3 compatibility across Canon bodies

The viewer (`af_viewer.py`) and the field tool (`af_field.py`) were written for the EOS R5 Mark II. This page describes how they handle CR3 files from other Canon bodies: what works, what degrades, and why. The checks ran on 2026-09-26 against ExifTool 13.59.

## Summary

- Every CR3 shows in the viewer. No body makes the viewer crash or hide a file.
- The sharpness analysis needs the full-size JPEG that the CR3's first track holds. Every body writes one, except in **HDR PQ** mode.
  - An HDR PQ CR3 stores its full image, its preview and its thumbnail as HEVC, so it holds no JPEG at all.
  - The viewer still shows such a frame with an `HDR` badge. The preview is decoded from HEVC when ffmpeg is installed, else a placeholder image is shown. The frame also shows its metadata and AF points, and a note: "Analysis not available for <body>: HDR PQ CR3 ...".
  - Such a frame is not scored and cannot be the blur reference.
- A frame without a usable AF box gets a note instead of a score: "AF data not available for <body>: manual focus", "... the camera recorded no AF area for this frame" or "... AF area mode not recognised".
- The metadata reader (the C++ reader of crxfast, `crxfast_read_meta*`, bound by `field/fastmeta.py`) reads every body tested.
  - On 63 of the 71 sample files it gives exactly the same values as exiftool.
  - On the other 8 files (all from the 4 PowerShots) it meets a value it does not model and hands over to exiftool.
  - When exiftool is not installed, it keeps going in a partial mode that prints unknown values the way exiftool does (`Unknown (3)`). On the samples, partial mode gave no value that differs from exiftool.
- The C++ library (`libsharp`) returns an error code for every layout it cannot measure, and never crashes. It returns `SHARP_E_HEVC` (-7) for HDR PQ files and `SHARP_E_FORMAT` (-6) for damaged or unknown layouts. On all 66 JPEG-bearing samples, its output is bit-identical to the Python path.

## Samples

The samples are 71 files:

- 70 CC0 files from raw.pixls.us;
- one stub from the ExifTool test set, a CR3 header without image data.

They come from 29 bodies, as RAW and C-RAW, full frame and crop, landscape and portrait. Keep them read-only in one folder per body, `<samples>/<body>/`, and point `MAGPIE_CANON_CR3_SAMPLES` at it. `SOURCES.csv` records the URL, licence, SHA-256 and size of each file. The R5 Mark II results were also checked on the 914-frame R5 II test set (see "Checks" below).

## Per body

Column meanings:

- **Image**: whether the file holds a full-size JPEG (JPEG) or is an HDR PQ file (no JPEG).
- **Metadata**: `fast` means the crxfast reader matches exiftool exactly. `exiftool` means it hands over to exiftool, for the reason given.
- **AF box**: the AF areas that the maker notes give. `single` is one box (the one the analysis measures). `multi` is AF points, where the in-focus ones are shown.
- **Focus distance**: the source of `fd_mm`, where `0x4058` is the per-frame lens distance.
  - `bracket` is the midpoint of FocusDistanceLower and FocusDistanceUpper.
  - `bracket-inf` means the upper bound was infinity, so `fd_mm` is NaN.
  - `none` means the body recorded no bracket.
- **Library**: the result of `sharp_measure_cr3`.

| Body | Files | Image | Metadata | AF box | Focus distance | Library |
|---|---|---|---|---|---|---|
| EOS R5 Mark II | 3 | JPEG (APS-C crops), HDR PQ (1) | fast | single | bracket (these samples carry no 0x4058 distance; the user's R5 II files do) | identical; HDR: SHARP_E_HEVC |
| EOS R8 | 3 + 1 | HDR PQ (the 3 downloaded samples); JPEG (the user's own CRAW file, ISO 6400, RF50mm F1.8 STM) | fast, identical | multi; single | bracket; 0x4058 (user's file: 869 mm, inside the 0.84–0.91 m bracket) | SHARP_E_HEVC; analysed |
| EOS R | 3 | JPEG | fast | single | bracket | identical |
| EOS RP | 3 | JPEG | fast | single | bracket | identical |
| EOS R3 | 1 | JPEG | fast | single | bracket-inf | identical |
| EOS R5 | 4 | JPEG | fast | single | bracket | identical |
| EOS R6 | 4 | JPEG | fast | none (manual focus) | bracket | identical |
| EOS R6 Mark II | 4 | JPEG | fast | multi | none | identical |
| EOS R6 Mark III | 4 | JPEG | fast | single | 0x4058 | identical |
| EOS R7 | 4 | JPEG | fast | single, multi | 0x4058 | identical |
| EOS R10 | 2 | JPEG (portrait frame included) | fast | single | bracket, bracket-inf | identical |
| EOS R50 | 2 | JPEG | fast | multi | bracket-inf | identical |
| EOS R50 V | 1 | JPEG | fast | multi | 0x4058 | identical |
| EOS R100 | 2 | JPEG | fast | multi | bracket | identical |
| EOS M50 / Kiss M | 3 + 1 | JPEG | fast | single, multi | bracket | identical |
| EOS M50 Mark II | 1 | JPEG | fast | multi | bracket | identical |
| EOS M6 Mark II | 3 | JPEG | fast | multi | bracket | identical |
| EOS M200 | 2 | JPEG | fast | multi | bracket-inf | identical |
| EOS 250D / 200D II / Rebel SL3 | 4 + 1 + 1 | JPEG | fast | multi | bracket (SL3: none) | identical |
| EOS 850D | 2 | JPEG | fast | multi | bracket, bracket-inf | identical |
| EOS 90D | 2 | JPEG | fast | multi | bracket-inf | identical |
| EOS-1D X Mark III | 2 | JPEG | fast | multi (one frame without an in-focus point) | bracket | identical |
| PowerShot G5 X Mark II | 3 | JPEG | exiftool (ShutterMode 3) | none (no AF area recorded) | bracket, bracket-inf | identical |
| PowerShot G7 X Mark III | 2 | JPEG | exiftool (ShutterMode 3) | none (no AF area recorded) | bracket | identical |
| PowerShot SX70 HS | 2 | JPEG | exiftool (AFAreaMode 18) | none (AF area mode not recognised) | bracket, bracket-inf | identical |
| PowerShot V1 | 1 | JPEG | exiftool (ShutterMode 3) | none (no AF area recorded) | bracket | identical |
| ExifTool test stub (M50) | 1 | no image data | fast | single | bracket | SHARP_E_FORMAT |

Every AF box and point set was drawn over its image and checked by eye. This covered single boxes, AF-point grids, crop-mode files (R5, RP, R6 Mark II, R6 Mark III, R5 Mark II APS-C) and the portrait R10 frame. All of them sit where the scene shows the camera focused.

## Maker-note tags

This table lists the tags the viewer reads, the bodies where they differ from the R5 Mark II, and how the viewer handles the difference.

| Tag | What Magpie assumed | What other bodies do | Outcome |
|---|---|---|---|
| AFInfo2 (0x26): AFAreaMode, ValidAFPoints, AFImageWidth/Height, AF area geometry, AFPointsInFocus | one box in Servo with subject detection | Present on every body. Many bodies give AF-point grids (multi). R6 sample: `Off (Manual Focus)`. PowerShots record no AF area. SX70 HS uses AFAreaMode 18, which ExifTool does not name. | Boxes are placed in AFImageWidth x AFImageHeight pixels, which equals the full image size on every body, crop modes included. Frames without a box get an AF note. |
| 0x4058 (lens focus distance, word 1 float32) | always present | Only the R6 Mark III, R7 and R50 V samples, and the user's own R8 file, carry a non-zero distance. The R10, R50, R6 Mark II and V1 samples and the downloaded R8 samples write 0, and the other bodies have no tag. | Falls back to the FileInfo bracket. An open bracket (upper = 655.35 m = infinity) gives NaN (`bracket-inf`), not a midpoint of ~330 m. |
| FocusDistanceLower/Upper (FileInfo) | fallback only | Missing on the R6 Mark II and Rebel SL3 samples | `fd_mm` NaN, `fd_src` `none` |
| AFConfig (0x4028): ServoAFCharacteristics, CaseAutoSetting | present | Only on the R5 Mark II, R6 Mark III, R50 V and PowerShot V1 samples | The settings label shows `?` for missing parts |
| AFConfig: AFTrackingSensitivity, SubjectToDetect, EyeDetection, WholeAreaTracking, AIServo priorities | present | Missing on the DSLRs except the 1D X Mark III, on the M-series, the RP, the R100 and the PowerShots except the V1. The EOS R has no SubjectToDetect or EyeDetection | Missing keys are empty |
| AFConfig[19] InitialAFPointInServo | present | ExifTool shows it only for models matching `EOS-1D X` or `EOS R` | the reader applies the same model condition |
| LevelInfo RollAngle / PitchAngle | present | Only on the R5 Mark II, R6 Mark III and R50 V samples | NaN, shown as empty |
| Exif FocalPlaneXResolution (pixel pitch for the blur-scale optics) | present | Present on every sample except the PowerShot SX70 HS. The G5 X Mark II value gives 1.6 um where the sensor implies about 2.4 um | SX70 HS falls back to a 36 mm sensor width (6.9 um instead of about 1.2 um), so its diffraction floor in the blur-scale panel is wrong; display only, not fixed |
| CameraSettings ShutterMode | 0 to 2 | Every PowerShot writes 3, which ExifTool prints as `Unknown (3)` | the reader hands over to exiftool; in partial mode the value is `Unknown (3)` |
| CameraSettings ImageStabilization | a named value | -1 means undefined | Treated as absent, as ExifTool does |
| Sharpness | CameraSettings[15] | ExifTool's precedence is CameraSettings[15] (0x7fff undefined), then Processing[2], then LogInfo[6] (0x7fffffff undefined) | the reader follows the same order |
| Binary directories (CameraSettings, ShotInfo, AFInfo2, AFConfig, ...) | always valid | ExifTool skips a directory whose first int16u is not its byte size (Canon::Validate) | the reader applies the same check |
| RFLensType | 13.55 table | ExifTool 13.59 adds 329 "Canon RF 20-50mm F4 L IS USM PZ" | Table regenerated from 13.59 |

## HDR PQ files

With HDR PQ on, the camera writes a different set of images:

- The first track's sample entry (`CRAW`) carries an `hvcC` box instead of a `JPEG` box.
- The `PRVW` preview, 1620x1080, is HEVC. Its coded size is 1664x1088 (CISZ 1664x1080). The data is 10-bit 4:2:2 with BT.2020 primaries and the PQ transfer function (`colr` nclx 9/16/9, full range).
- The `THMB` thumbnail is also HEVC.

Nothing in the file is a JPEG. Here is what each part of the code does with such a file:

- `field/cr3.read_cr3` raises `cr3.Unsupported` (a ValueError) with the reason. It checks the sample entry first, so it never reads HEVC bytes as a JPEG.
- The viewer's preview comes from `field/cr3compat.hevc_image`:
  - It converts the PRVW data to an Annex-B stream and decodes it with ffmpeg.
  - It tone-maps the result from PQ to sRGB: PQ EOTF, BT.2020 to BT.709, 100-nit reference white, extended Reinhard up to 4x, sRGB encoding.
  - It is for display only. The colours are close, not exact.
  - ffmpeg is optional. Without it the viewer shows a grey placeholder with the reason.
- The metadata, AF area, focus distance and exposure of an HDR PQ frame are read as usual, because they sit in the maker notes, not in the images.

## What each part does with an unknown layout

| Situation | `field/cr3.py` | viewer | libsharp |
|---|---|---|---|
| HDR PQ (HEVC) | `Unsupported` (HEVC message) | frame shown, `HDR` badge, preview decoded or placeholder, metadata and AF shown, not scored | `SHARP_E_HEVC` |
| missing trak/stbl/stsz/stco box | `Unsupported` (which box) | frame shown with the reason | `SHARP_E_FORMAT` |
| truncated track header | `Unsupported` | same | `SHARP_E_FORMAT` |
| box of size 0 or corrupt size | box walk ends, no loop | same | walk ends; past 64 MB before `mdat`: `SHARP_E_FORMAT` |
| sample is not a JPEG | `ValueError('bad embedded JPEG')` | "the full-size JPEG embedded in the CR3 is missing or damaged" | `SHARP_E_FORMAT` |
| maker-note value the reader does not model | falls back to exiftool; partial mode without exiftool | as usual | n/a |

## Settings

- `MAGPIE_EXIFTOOL`: the path of the exiftool to run, for example a newer one than the system's. On Windows a Perl script is run through `perl`.
- `MAGPIE_FFMPEG`: the path of ffmpeg for HDR PQ previews. When unset, the viewer looks for `ffmpeg` on `PATH`. `MAGPIE_FFMPEG=0` turns the decode off.

## Checks

- `analysis-scripts/cr3compat/check_samples.py [SAMPLES_DIR]` runs the sample checks: reader, the metadata reader against exiftool (strict and partial), the viewer's pool worker and the preview. It prints the per-body table. Without samples it exits 0 with a message.
- `tools/check_imports.py` checks that the viewer's import closure contains nothing from `core/` or `analysis-scripts/`.
- The R5 Mark II test set (914 frames) was also checked:
  - `analysis-scripts/pyopt/check_fastmeta.py` with ExifTool 13.59: 914 identical, 0 fallbacks.
  - `read_cr3` output and the numpy, python and cpp box backends: identical rows before and after these changes.
- `analysis-scripts/pyopt/check_crxmeta.py --lib <libcrxfast> [--exiftool]` compares the C++ reader with the Python parser it replaced (run it on a checkout from before the removal, `--py-root`) and, with `--exiftool`, the new keys with `exiftool -j -n`. On 9,381 frames of the field sets it gives strict 9,381 equal, partial 9,381 equal, extra 9,381 equal (every key of the Python result equal, floats exact), 0 mismatches; the reader takes 0.15 ms per frame and mode against 0.35 ms for the Python parser (`time.perf_counter`, in-process, same files). On the sample bodies the new keys equal exiftool's (R1, R5 Mark II: all; R5: `FocusBracketing` only in exiftool, whose tag of that name is another one on R5 and RP). The reader is clean under ASan and UBSan and survives a fuzz run of 450 truncated or corrupted headers (three flag sets) per sample file.
- The library's `sharp_test` builds synthetic CR3 containers for the error codes.

## Readout bit depth

The Camera row *Sensor readout* reports sensor ADC depth, never codec depth. Values are explicitly **derived**, not measured: the present signals cannot establish ADC resolution independently of camera processing. The owner approved camera/mode rules with abstention on conflicting evidence on 2026-10-29.

- `field/readout.py` is the single resolver. Its versioned result carries nullable `bits`, `status` (`derived`, `unknown`, `conflict`; `error` for an I/O failure), a reason, policy source, effective shutter, RAW Burst provenance and edge evidence. Unknown cameras or shutter/drive modes do not default to 14.
- The exact-model owner policy assigns R1, R3 and R5 Mark II 14 bits; the explicitly listed other models use 12 in electronic capture and 14 otherwise. These are owner-policy predictions, not independently measured depths or sensor-technology classifications. The R5's drive-dependent 13-bit rule remains unknown pending clarification.
- On the R8 and R8 Mark II, the resolver also requires the edge check at the studied full-frame geometry. A marker inconsistent with the recorded mode produces **Unknown - conflicting evidence**. Other sensor/crop geometries remain unknown.
- Edge evidence: q = (median of the last 8 sensor columns over rows [0, 200) - black) / (white - black), black from the top optical-black strip; q > 0.5 indicates a marker. A native export is optional; the numpy window path works with the current decoder and falls back to rawpy for unsupported layouts. This measures a mode-associated signal, not 12 bits. Marker absence alone never means 14 bits.
- The archived study found 1,388/1,388 hits on R8 electronic C-RAW, 139/139 on RAW Burst samples, 0/11,202 on R5 Mark II, and 4/1,724 on EFCS-tagged R8 files. Fresh rechecks reproduced the four conflicts. Those are mode comparisons, not sensor-depth ground truth.
- RAW Burst provenance comes from a positive `RawBurstImageCount`, including count 1 on an extracted burst frame; `RawBurstImageNum=0` alone is insufficient. The resolver never uses a `CSI_` filename to override the shutter. For unsupported drive modes or a RAW Burst metadata block, a bounded ExifTool query reads only that count from the in-memory header.
- Read on demand (`GET /api/exif?ro=1`, `SensorReadout` object), cached in memory by file signature and resolver version. Neither scores, noise coefficients, noise-pool keys nor stored analysis rows use it. No score/cache version constant changes.

Run `python tools/check_readout.py` for focused checks and `python tools/inspect_readout.py <frame.CR3> ...` (or `--list <paths.txt>`) for JSONL evidence from the actual RAWs. Unknown/conflict results are explicit; read errors make the CLI exit nonzero. No serials, owner names or GPS are included.

## Not covered

- `af_field.py` (the command-line field tool) writes the plain error row for a CR3 it cannot analyse. Only the viewer adds the note and metadata.
- The CLI's `burst.analyse` call also fails on a folder where no frame has an AF box. The viewer adds the missing columns itself.
- The research tools in `core/` were not changed. Their own copy of the reader, `core/af_bird.read_cr3`, still has three gaps:
  - It reads an HDR PQ file's HEVC sample and then fails on "bad embedded JPEG".
  - It can loop forever on a box of size 0.
  - `core/lens_fd.focus_mm` still takes the midpoint of an open bracket.
  - Porting the checks from `field/cr3.py` and `field/meta.py` would fix these.
- Only two bodies with HDR PQ files were available (R5 Mark II and R8). One JPEG-mode (CRAW) R8 sample, from the user (2026-09-26, checked in place through a scratch symlink), passes every check: full-size JPEG, fastmeta identical to exiftool, single AF box on the subject's eye, 0x4058 focus distance, library analysis.

## R5 Mark II maker-note tags

The metadata reader of crxfast (`src/meta.cpp`, with the CTMD part of `ctmd.h`) decodes tags that stock ExifTool does not know, following the ExifTool fork branch `canon-r5m2-makernotes`. They are new row columns, shown in the EXIF readout (settings level) and written to `frames.csv`; they change no focus value or band. The CMT3 tags come from the header; the CameraInfo ones from the CTMD track (maker-note tag 0x000d, 4608 bytes), read only for a Model ending in `R5m2`.

| Tag | Where |
|---|---|
| ExitPupilCode, Extender, CameraTemperature2 and 3 | FileInfo words 16, 26, 87, 88 (temperature is the word minus 128; Extender on every RF-mount body) |
| BlackoutFreeShooting | CameraSettings word 69 |
| LensFocusDriveCount, LensDriveCount2, LensInitializationCount | LensInfo (0x4019) bytes 6, 9, 12, 24-bit big-endian. LensInitializationCount counts lens initialisations, one per power-on and one per IS switch flip; the camera reads it at power-on only |
| PowerOnTime, PowerOnFileNumber, WakeFileNumber, FormatFileNumber, PowerOnDirectoryNumber, BurstShotNumber, ImageStabilizationMode | CameraInfo offsets 0x084b, 0x0865, 0x0869, 0x0861, 0x0867, 0x0f70, 0x1122 (zero time and file numbers are left out, as ExifTool does) |
| AFSamplingRate, AFDetectedSubject, AFTrackingTarget, AFDetectedParts, AFTrackingArea, AFEyeUsed | the 168-byte AF tracking record at CameraInfo offset 2 |

Second-tier keys of the C++ reader (`crxfast_read_meta*` with `CRXFAST_META_MORE`; `fastmeta.meta(extra=True)`), not yet shown in the viewer: `LensType` (as stored), `MaxAperture` and `MinAperture` (f-numbers), `MinFocalLength` and `MaxFocalLength` (mm) from CameraSettings; `FocusBracketing`, `FocusBracketingImageCount` and `FocusBracketingFocusIncrement` from the Canon FocusBracketingInfo directory (emitted only when that directory is valid; the image count is the per-burst total, there is no per-shot index in the file); `RawBitDepth` (bits per sample of the CRX codec header, no ExifTool name); `FocalPlaneXResolution`, `FocalPlaneYResolution`, `FocalPlaneResolutionUnit`, `ExifImageWidth` and `ExifImageHeight` from the Exif IFD; `Canon_0x0099_010c` (the Custom Functions 2 record). `SerialNumber` and `LensSerialNumber` (Exif IFD) and `CanonFirmwareVersion` (maker notes 0x0007), as text, are `fastmeta.KEYS` frame columns shown in the AF panel's Camera and Lens sections (any body; a Debug package leaves the serials out). Names and conversions follow ExifTool 13.59.
