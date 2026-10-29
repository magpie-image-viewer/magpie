# Sensor readout: conservative resolution and edge evidence (2026-10-29)

## Current decision

The original measured-class display below is superseded. Owner: "Container depth is irrelevant really, we just care
about the sensor." The owner approved `12-bit (derived)` / `14-bit (derived)` and unknown/conflict abstention.
`field/readout.py` is the common resolver for the Camera row and the diagnostic CLI. No current evidence justifies
calling an ADC depth measured. The four R8 EFCS-tagged edge hits remain unresolved conflicts.

Fresh review decoded the 12 matched R8 Mark II RAW/C-RAW samples and the four anomalous R8 EFCS samples again. The
matched R8 II electronic samples have q about 0.864-1.000, EFCS at most 0.0005; all four R8 anomalies have q about
1.000, including the top masked corner. Exact copied columns are absent in most electronic samples, so that condition
cannot repair the detector. Three older control paths were missing; they are not validation passes.

RAW Burst metadata needs care: one freshly opened `CSI_0030_02.CR3` has `RawBurstImageCount=1`, `RawBurstImageNum=0`,
ShutterMode Mechanical and drive Unknown (16). Count 1 is an extracted burst frame, not proof of a multi-frame roll.
A positive count establishes RAW Burst provenance; image number 0 alone does not. No filename is used by the resolver.

The resolver uses exact camera names and the owner's camera/mode policy, labelled derived. It does not infer a sensor's
construction from its name. R5 13-bit conditions need clarification. Geometry outside the studied R8 full frame is
unknown. Edge evidence and policy provenance are versioned, immutable results. No noise rescaling, score, level, pool
key or analysis cache changes. `tools/check_readout.py` tests the interface; `tools/inspect_readout.py` reopens RAWs.

The earlier 294-file native-export comparison below is an archived report, not rerun here and not independent
sensor-depth ground truth. The current shared crxfast build has no edge-marker export, so the working numpy path
is required and exercised.

## Verification of the conservative resolver

- 12 focused interface tests pass, including the strict q > 0.5 boundary, absent/contradictory marker, unsupported
  camera/mode/geometry, invalid evidence, immutable JSON-safe results, RAW Burst provenance without filenames, and
  rejection of a non-regular file before opening it.
- 20 fresh RAW probes: 16 derived results (9 at 12 bits, 7 at 14) and 4 conflict abstentions. These test implementation
  consistency with the approved policy, not independently labelled ADC depths. The RAW Burst sample exercises rawpy.
- Python compilation, import isolation, status/version checks and JavaScript syntax/formatting pass. The status
  checker also reports its existing reminder about runtime commits since the last committed status update.
- Standard scratch-viewer smoke check passes (5/5 frames, no tracebacks); all 9 standard malformed-file cases pass.
- Eagle's independent implementation review approves: no high-confidence measurement findings.
- Woodpecker's independent scratch-viewer check passes all 5 expected sensor cases, default-EXIF isolation, denied
  paths, repeated calls and 32 concurrent requests. Readout requests leave scored rows and algorithm responses unchanged.
  UI-helper checks cover directory-switch isolation, deduplication, retries, escaping and derived/unknown labels.
- Actual browser screenshots verify the existing Camera row for 12-bit derived, 14-bit derived and conflicting
  evidence. Screenshots are limited to that row, excluding camera identifiers.

## Earlier proposal and archived study

Owner, 2026-10-29: "Let's go with A." Option A: show `Readout: 12-bit class (measured)` when the edge marker fires on a
file; nothing otherwise (no marker is not a 14-bit claim). It replaces the `RAW bit depth` row hidden in `13ade95`
(that row printed `RawBitDepth`, the CRX codec byte, which reads 14 on 12-bit readouts too).

## Rule (fixed, pre-registered on the R8 Mark II files before any control ran; not tuned since)

- Input: the last 8 sensor columns over rows 0-200 (sensor coordinates, margins included).
- q = (median - black) / (white - black). black: median of the top optical-black strip, columns left margin + 8 to
  width - 16, rows 2 to max(top margin, 8) - 2. white: the coded maximum (16383). Medians as numpy (mean of the two
  middle values for an even count). Units: DN.
- Fires when q > 0.5.

## Study numbers (bitdepth study, `<data>/bitdepth-check/`, detector B)

| Body / readout | Files | Fires |
|---|---|---|
| R8 Electronic (C-RAW) | 1,388 | all |
| R8 RAW Burst roll files (`CSI_*.CR3`, ShutterMode tag says Mechanical) | 139 | all (rawpy: crxfast cannot decode their pixels) |
| R8 Mark II Electronic (RAW and C-RAW) | 11 | all |
| R8 Electronic First Curtain | 1,724 | 4 (one card, black about 530; not the R8 II marker shape) |
| R8 Mark II Electronic First Curtain (RAW and C-RAW) | 57 | none |
| R5 Mark II (Electronic, EFCS, Mechanical) | 11,202 | none |
| R1 Electronic RAW, R6 Mark III Mechanical RAW, R5 EFCS RAW, R, RP | samples | none |

Physics, as far as known: FSI bodies read 12-bit in electronic shutter, the stacked R3, R1 and R5 Mark II stay 14-bit
(owner rule). R8 Mark II electronic lossless RAW also shows a code lattice (period about 4.7 codes in G, a 12-bit
readout times a per-plane digital gain) that EFCS RAW lacks; the lattice is invisible in C-RAW, the edge marker is not.

## Implementation

- crxfast export `crxfast_edge_marker(h, threads, &q, &edge_median, &black)` (added without an ABI change, ABI 2): one
  window decode covering the OB strip and the edge columns, the two medians, q.
- `field/rawcrop.py` `edge_marker(path)`: the export when the library has it; else (an older crxfast build, or a file
  whose pixels crxfast cannot decode, such as the `CSI_` roll files) the same two windows and medians in numpy.
- `af_viewer.py` `readout_class(path)` behind `GET /api/exif?ro=1` (in-memory LRU `READOUTS`); the page asks for the
  frame open in the AF panel and shows the Camera row `Readout bit depth: 12-bit class (measured)` only when the flag is
  set. Display only: no score, level, stored reading or cache key uses it; no version constant moved.

## Verification of the export (2026-10-29)

294 files (the 185 files of the R8 Mark II study list and a seeded sample of the 2026 card study, plus the 4 EFCS files
that fire), read only. For every file the crxfast export, the numpy path and the study's `detect_edge.py` q agree
(export vs numpy |dq| < 1e-5, export vs reference within the reference's 3-decimal rounding), and the fire bit matches
on all 294.

| Group | Files | Hits | Backend |
|---|---|---|---|
| R8 Electronic C-RAW | 27 | 27 | crxfast |
| R8 RAW Burst `CSI_` (tag Mechanical) | 25 | 25 | rawpy |
| R8 Mark II Electronic C-RAW / RAW | 7 / 4 | 7 / 4 | crxfast |
| R8 EFCS C-RAW (the 4 known anomalies) | 4 | 4 | crxfast |
| R8 EFCS C-RAW (others) | 24 | 0 | crxfast |
| R8 Mark II EFCS C-RAW / RAW | 3 / 54 | 0 | crxfast |
| R5 Mark II (E, EFCS, Mechanical; C-RAW and RAW) | 70 | 0 | crxfast |
| R1 Electronic RAW | 10 | 0 | crxfast |
| R6 Mark III Mechanical RAW, R6 C-RAW | 47 / 1 | 0 | crxfast |
| R5 EFCS RAW | 9 | 0 | crxfast |
| R, RP | 9 | 0 | rawpy (two-tile layout) |

Cost of the export on 4 cores (`taskset -c 0-3`, file already open): median 6.7 ms, max 13.7 ms (R5 Mark II C-RAW
about 11 ms). A `CSI_` file pays the rawpy unpack (about 0.4 s) once when it is opened.

## Open tests

1. R6 Mark III or another FSI body in electronic shutter RAW: untested (only Mechanical R6 Mark III files so far). A
   body that reads 12-bit without writing the marker shows no row.
2. Electronic single-shot RAW (drive Single) on the R8 / R8 Mark II: untested.
3. The 4 R8 EFCS files that fire (one card, black about 530): not explained; a firmware or mode leaves the marker on?
4. `ShutterMode` reads Mechanical on the R8 RAW Burst roll files although RAW Burst is electronic only: any later
   table keyed on ShutterMode must treat `CSI_` roll files as electronic.
