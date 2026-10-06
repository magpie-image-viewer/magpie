# Task: RAW bit depth as a displayed value and as a guard (2026-10-06)

Status: open, for an agent to pick up. Written by magpie (lead).

## The request (user's words)

"Add it as a displayed value, use it as a guard."

"It" is the bit depth of the coded RAW samples of each CR3 frame.

## Why

The RAW noise model assumes 14-bit counts: `NOISE_A` in `field/rawfeat.py` (fitted on R5 Mark II frames, 14-bit),
the Bayer Denoiser noise term in `field/denoise.py`, and the Noise Anchor calibration in `field/rawgate.py`. A 12-bit
file from the same sensor has its shot-noise variance about 4 times smaller in counts (gain in DN per electron is 4
times smaller), so RAW Detail z-scores and the Wiener weights would be wrong without any visible error. Bodies or modes
that may write 12-bit files (reported, not verified here): the original EOS R5 in electronic H+ drive.

Measured on 2026-10-06 (magpie, all local files, no labels involved): 9,401 files (R5 Mark II all drive modes and
RAW/C-RAW, R5, R1, EOS R, R8, RP samples) are all 14-bit by the header field, and the low-bit test below confirms it
(every value modulo 8 is used evenly, 0.125 each, in the image area; white level 16383). No 12-bit sample exists
locally, so the guard cannot be tested on a real 12-bit file yet.

## How to get the value

1. Primary source, header field (concrete, no pixel read):
   - The CR3 `CMP1` box (CRX codec header, inside the track's `CRAW` sample entry) holds the bits per sample in byte 24
     of its payload (after the 4-byte size and the 4-byte `CMP1` type; the version at payload offset 4 is 0x100 or
     0x200; valid values 1..15).
   - crxfast already reads it in two places:
     - `crxfast_read_meta*` returns the key `RawBitDepth` when the `MORE` flag (2) is set (`../crxfast/src/meta.cpp`,
       `cmp1_bits`). In Python: `field.fastmeta.meta(head, strict, extra=True, path=...)` and the key `RawBitDepth`.
       ExifTool has no tag for it; it is a Magpie key.
     - The decoder info struct has `nbits` and `maximum = (1 << nbits) - 1` (`../crxfast/include/crxfast/crxfast.h`;
       Python mirror in `field/rawcrop.py`, the `nbits` field of the ctypes struct). `rawcrop.info()` does not yet
       return `nbits` in its dict; add it there (and the rawpy fallback: derive it from `white_level` as
       `int(white_level).bit_length()`, or leave None).
2. Cross-check (diagnostic only, not for the runtime path): on the decoded mosaic, take the image area (not the masked
   strips), compute the share of each residue `value % 8` (or `% 4`). Genuine 14-bit data gives about 0.125 for each
   of the 8 residues; 12-bit data stored in a 14-bit container shows only residues 0 and 4 (or 0 with % 4). Use the
   lowest-ISO frame with real texture; ignore pixels at the white level. A throwaway script for this belongs in
   scratch, not in the runtime.

## What to build

1. Displayed value
   - Add `RawBitDepth` to the frame metadata the viewer gets (see `fastmeta.KEYS` and the extra columns in
     `af_viewer.py` near `FRAME_COLS`, about line 250) and show it in the EXIF panel (`exifLines` in
     `viewer/index.html`, about line 4744), for example "RAW 14-bit" beside the existing camera-settings lines.
   - A row from an older cache carries null: show nothing then. Display-only: no version bump for the display part.
2. Guard
   - Where the RAW noise terms are built (`field/rawfeat.py` `lum_features` / `NOISE_A` lookup, the C++ twin call in
     `field/rawfeat_cpp.py`, `field/denoise.py`, `field/rawgate.py` features), read `nbits` from the decode info.
   - If `nbits == 14`: no change at all (results must stay bit-identical; check on a few frames).
   - If `nbits` is another value in 10..16: scale the shot-noise coefficient by `2 ** (nbits - 14)` (variance in DN
     scales with the gain). The read-noise term `ob_var` is measured on the Dark Strip of the same frame, so it needs
     no scaling. Log once per folder: "RAW bit depth N (model fitted on 14-bit); noise terms scaled". Mark this as
     unvalidated in the code comment and in `docs/viewer/ALGORITHMS.md` (no 12-bit labelled data exists).
   - If `nbits` is missing or outside 10..16: skip the RAW path for that frame (Fusion Score falls back to J5, the
     JPEG-only model) and log the reason once.
   - The Noise Gate threshold itself uses the JPEG noise sigma `fa_sn`, so it needs no change.
   - The guard changes values only for non-14-bit files; still bump `CACHE_V` (and name it in the commit message) only
     if any value on a 14-bit file changes, which it must not. State in the commit message that 14-bit values are
     unchanged and how that was checked.
3. Docs: `docs/viewer/ALGORITHMS.md` (a line under the RAW Detail / Bayer Denoiser entries about the bit-depth scale,
   *(proposed)* until approved), `docs/viewer/USER-GUIDE.md` (the new EXIF line).

## Checks

- `python -m py_compile` on changed files, `python tools/check_imports.py`, `node --check` on the extracted page script.
- Scratch viewer on a spare port with `--host 127.0.0.1 --owner agent`, scratch `--state-dir` and `--ratings`, on a
  small folder of symlinked CR3s; confirm the EXIF panel shows "RAW 14-bit" and the RAW features are unchanged
  against main on the same frames.
- Simulate the guard: call the feature function with a forced `nbits=12` on a 14-bit frame whose mosaic was divided
  by 4 (in memory, never on disk) and check the z-scores land close to the 14-bit ones.
- Raw folders are read only. Never read or write `field/_viewer/` or `ratings_user.csv`.
