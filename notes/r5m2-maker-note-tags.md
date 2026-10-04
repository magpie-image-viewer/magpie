# R5 Mark II maker-note tags ported from the exiftool fork

Date: 2026-10-04. Branch `r5m2-tags`. Code: `field/r5m2tags.py`, hooks in `field/fastmeta.py`, `field/fastframe.py`, `field/frame.py`, `af_viewer.py`; check: `analysis-scripts/pyopt/check_r5m2_tags.py`.

## What was done

Magpie's own CR3 reader now decodes the tags of the ExifTool fork branch `canon-r5m2-makernotes` (no exiftool at runtime). New values are frame row columns (empty on other bodies), `frames.csv` columns, fields of the E readout at the settings level, and keys of `GET /api/exif` (so a row from an older cache gets them without a re-analysis). No focus value, band or detector output changed, so no `CACHE_V` bump.

## Where the values live

CMT3 maker notes (header, parsed by `fastmeta.meta(head, extra=True)`):

- ExitPupilCode: FileInfo word 16, int16s; skipped for LensType 124 (macro).
- Extender: FileInfo word 26 (-1 None, 5 RF1.4x, 6 RF2x); any model matching `EOS R(P|\d+)?(m\d)?`.
- CameraTemperature2 and 3: FileInfo words 87 and 88, value minus 128, degrees Celsius.
- BlackoutFreeShooting: CameraSettings word 69 (0 On, 1 Off).
- LensFocusDriveCount, LensDriveCount2, LensInitializationCount: LensInfo (0x4019) bytes 6, 9, 12, 24-bit big-endian. LensInitializationCount counts lens initialisations, one per power-on and one per IS switch flip; the camera reads it at power-on only.

CameraInfo block (maker-note tag 0x000d, 4608 bytes). It is not in the CR3 header. It sits in the first sample of the CTMD timed-metadata track, in mdat near the end of the file. The sample is a list of records (12-byte little-endian header: u32 size, u16 type, 6 bytes); the type 8 record holds a little-endian TIFF maker-note IFD starting 20 bytes into the record. `r5m2tags.camera_info` finds the sample from the header (moov, stsd entry CTMD, stsz, co64/stco), preads about 12 KB of the sample and then the 4608 bytes. Offsets in the block:

- PowerOnTime 0x084b (u32 LE, Unix time read as local; zero left out), shown as `YYYY:MM:DD HH:MM:SS`.
- FormatFileNumber 0x0861, PowerOnFileNumber 0x0865, WakeFileNumber 0x0869 (u16, zero left out); PowerOnDirectoryNumber 0x0867 (u16).
- BurstShotNumber 0x0f70 (u32, big-endian).
- ImageStabilizationMode 0x1122 (int8s: -1 n/a, 0 Mode 1, 1 Mode 2, 2 Mode 3).
- AF tracking record, 168 bytes at offset 2, used when it starts `15 00` and bytes 0x57 and 0x78 are 0: AFSamplingRate 0x1a, AFDetectedSubject 0x8b, AFTrackingTarget 0x8f (mask 0x0f), AFDetectedParts 0x92 (u16, mask 0x7c, bitmask Head, Body, Face, Eye, Both Eyes), AFTrackingArea 0x94 (four u16), AFEyeUsed 0x9d (mask 3).

Values follow `exiftool -j`: enum tags as PrintConv text, numeric tags as numbers, a tag the fork leaves out (undef) is left out.

## Verification against the fork

Protocol: `check_r5m2_tags.py`, 60 frames per distinct LensModel from the mounted card and the raw folders under the raws root (read only), 300 frames over 5 lens setups (RF100-500 bare, with the RF1.4x and RF2x extenders; RF50 F1.4 VCM; RF70-200 F2.8 with the RF2x). The fork (run through perl) read the same files: Canon group for the CMT3 tags, Track4 group for the CTMD tags, numeric tags with `#`. Result: 300 of 300 frames match for each of the 21 tags (100 %). A tag absent on both sides counts as a match: PowerOnTime absent on 27, PowerOnFileNumber and WakeFileNumber on 64, FormatFileNumber on 266 frames (value present in both: 273, 236, 236, 34). All other tags were present on all 300 frames. Per-lens: no mismatch.

Not covered: lenses outside the five above, other camera bodies (the fork's tables are R5m2-only and the reader skips other models), a frame with another CTMD layout (CR3 files from firmware other than the one on the test cards).

## Cost

Measured with `time.perf_counter` over 150 frames, best of 3, warm page cache, nice 10:

- `fastmeta.meta` 0.340 ms before, 0.347 ms with `extra=True` (the CMT3 tags).
- `r5m2tags.tags` (CTMD, two preads, about 17 KB) 0.044 ms warm.
- `fastmeta.get` 0.319 ms before, 0.418 ms with `extra=True` and a path: about +0.1 ms per frame.

A cold cache costs two more random reads (12 KB in the CTMD sample, 4.6 KB further on) per R5m2 frame; not measured (dropping the page cache needs root).

## Later use (not done here)

- Burst index: BurstShotNumber (the camera's own count in a burst, 1 for the first frame of each burst) could split bursts exactly or confirm the gap rule. Frames whose number does not rise by 1 start a new burst.
- Precapture marking: a frame of the pre-shoot buffer is written with the same PowerOn time and a BurstShotNumber from before the shutter press; comparing BurstShotNumber and the file numbers with the capture time may mark them. Not checked, needs a precapture shoot.
- Session splits: PowerOnTime, PowerOnFileNumber and WakeFileNumber change at power on and at wake; FormatFileNumber changes with a card format.
- AF record: AFDetectedSubject, AFTrackingTarget and AFEyeUsed say what the camera tracked, a check for the Subject Source.
- IS mode, extender and temperatures are context for per-setting calibration.
