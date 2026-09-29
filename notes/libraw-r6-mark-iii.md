# LibRaw and the Canon EOS R6 Mark III: notes for an upstream PR

Status: open. Found on 2026-09-29 while measuring noise on sample CR3 files. Magpie works around both problems by measuring from the file's own optical-black strip (branch `ob-black`). A pull request to LibRaw is planned later.

Versions seen: rawpy 0.27.1 with LibRaw 0.22.1. ExifTool also reports `ColorDataVersion : Unknown (66)` for this body. Check LibRaw master before writing the PR, in case support has landed since.

## 1. Per-channel black level is misread (ColorData version 66)

- LibRaw picks the layout of the Canon ColorData block from its version number. The R6 Mark III writes version 66, which LibRaw 0.22.1 does not know. It then reads the black-level fields from the wrong offsets.
- Result: `black_level_per_channel` (rawpy) and `ChannelBlackLevel` (the value crxfast copies as `canon_black`) come out as `[0, 50, 141, 106]`.
- The true black level is 512 on all four CFA planes. Two independent sources agree:
  - the mean of the left optical-black strip, per plane;
  - the camera's own `PerChannelBlackLevel` in the CR3 timed-metadata track (track 4), which reads `512 512 512 512`.
- Effect in Magpie: the RAW features subtract the wrong black level on this body, so noise and focus values are wrong.
- For the PR: find the ColorData offsets for version 66 (compare with version 33, which the R5 and R6 use), or fall back to the timed-metadata black level when the ColorData version is unknown.

## 2. Left margin is not corrected for this body

- The camera's `SensorLeftBorder` tag is 172 (`SensorTopBorder` 108, `SensorWidth` 7144, `SensorHeight` 4760).
- LibRaw reports `left_margin` 172, but light reaches the sensor from column 158. The 14-column offset is the same on all 16 frames checked, at different ISO and scene brightness, so it is a fixed layout offset, not a light leak or an IBIS shift.
- On bodies LibRaw knows, its `left_margin` sits below the border tag (for example R6: border 84, `left_margin` 72, first lit column 72). For the R6 Mark III this correction seems to be missing.
- Effect in Magpie: an optical-black strip derived from `left_margin` (columns 8 to 162) takes in lit columns, which biases the read-noise estimate.
- For the PR: add the R6 Mark III's active-area offsets, and check the top margin and the image size at the same time.

## Evidence to attach

- One R6 Mark III CR3 with its per-column mean profile over the left margin area, showing the edge at column 158.
- Per-plane mean of the optical-black strip against LibRaw's `black_level_per_channel`.
- ExifTool output of `ColorDataVersion`, `SensorLeftBorder`, `SensorTopBorder`, `SensorWidth` and `SensorHeight`.
