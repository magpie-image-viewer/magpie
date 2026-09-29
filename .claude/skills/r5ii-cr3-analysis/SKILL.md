---
name: r5ii-cr3-analysis
description: Use when processing Canon R5 Mark II CR3 stills of the bird-sim / bird-sim2 test pages in this repo — decoding AF data and screen ground truth with af_bird.py, reading bird_frames.csv, and comparing Servo AF settings with af_sim2.py / af_compare.py.
---

# R5 II CR3 analysis (repo Magpie)

## Setup being measured
- Canon R5 Mark II, RF 50 mm f/1.4 L VCM, electronic shutter, pre-capture, Servo AF, whole-area tracking (WAT) on.
  The selected AF area and the drawn bird's pose are not confounds.
- Camera shoots `bird-sim2.html` (or the older `bird-sim.html`) on a 27" monitor (597 mm visible width, 75 Hz),
  turned away from the camera so the screen spans a range of depths.
- Settings under test: `AFTrackingSensitivity` (TS, -2..+2), `AFAccelDecelTracking` (A/D, -2..+2),
  Servo case / Case Auto. They are read from each CR3 by exiftool; never infer them from file names.

## Where things are
- Raw CR3s: `$MAGPIE_DATA/<batch>/` for older batches and `$MAGPIE_BATCHES/<batch>/` for new ones (environment variables
  naming the data folders; see docs/getting-started/CONFIGURATION.md). Raws are read only: never copy, move or write them,
  and never put bulk data into the repository.
- Analysis outputs: `cr3/<batch>/bird_frames.csv`, `bird_summary.txt`, `bird_timeline.png`, `bird_cache.json`, `run.log`.
- File names repeat across batches (the camera counter wraps at 9999); always key stills by (batch, file).

## Pipeline
1. `python3 core/af_bird.py $MAGPIE_DATA/<batch> --out cr3/<batch>/bird [-j N] > cr3/<batch>/run.log 2>&1`
   - Per CR3: the ISO-BMFF header is parsed in Python; one persistent `exiftool -stay_open` per worker reads the
     maker notes (AF boxes, focus distance, settings) from the header bytes, and the full-size embedded JPEG is
     read straight from its offset. Screen: corner markers → homography, barcode → takeoff rep / ms since
     takeoff / bird position / flags, random-dot focus strip → where the lens focused.
   - Cached per file in `bird_cache.json`; re-runs only decode new files. ~5000 files take about 4 min at -j16
     (see notes/AF-SPEEDUP.md; the pre-speed-up version is byte-identical in output but about 7× slower).
2. `python3 core/af_sim2.py cr3/<batch>/bird_frames.csv [--from R52_x --to R52_y]` — bird-sim2 (code_fmt 5)
   per-takeoff tables: box on bird, first loss, freeze, box lag, in focus, depth lag, reversals, hover, hold mode.
3. `python3 core/af_compare.py ...` — older bird-sim straight takeoffs, twig crossings (`--twig-occl`).
4. Read the scripts' docstrings before relying on a column.

## Key columns of bird_frames.csv
- `status`=ok only; `code_fmt` 5 = bird-sim2; `setting` = series label (TS/A-D/case …); `mirror`.
- `takeoff` id, `rep`, `scen` (11 wander, 12 zigzag, 13 stop-go, 14 dart, 15 hover, 16 straight), `t_ms` since takeoff,
  `hold_mode`/`held_s` (AF "saturation" test), `hover`, `turning`, `occl`, `face`.
- Box: `af_overlap` (≥0.25 = on bird), `af_on_bird`, `af_frozen`, `af_lag_ms`, `af_box_rel`.
- Depth: `z_head_mm`, `z_box_mm`, `z_focus_mm`, `focus_err_mm` (signed), `dof_mm`, `focus_err_dof` (DOF/2 units,
  |x|≤1 = in focus), `focus_lag_ms`, `focus_state`.

## Statistical rules learned so far (do not repeat past mistakes)
- **Unit = takeoff, not still.** Stills within a takeoff are strongly correlated. Bootstrap / permute over takeoffs.
- **Compare in mm, not DOF units, across sessions.** DOF ∝ distance²; camera distance drifted 894–1043 mm between
  sessions and produced a fake "A/D −2 is better" result. Always report per-series median z_head and DOF, and
  stratify or restrict to matched distances.
- **Order / session confounds.** Settings shot in separate blocks are confounded with time, distance and monitor
  state. Prefer within-session contrasts; use stratified permutation (stratum = session/block).
- **Takeoff type dominates everything.** Compare settings within flight type, or reweight to a common type mix.
- **Box tracking is the limit; the lens follows the box.** Separate "box lost the bird" from "box on bird but
  focus off" (use `af_overlap`, `af_frozen`, `z_box_mm` vs `z_focus_mm`).
- The coarse in-focus share (±~15 mm at f/1.4) cannot see 5–15 mm A/D-sized effects. Use continuous mm metrics:
  signed error along travel, overshoot after abrupt stops, settle time, fitted lag/gain vs z_head and vs z_box.
- Correct for multiplicity when scanning many metrics; label exploratory results as leads.

## Prior context
`notes/AF-FINDINGS.md`, `notes/AF-THEORIES.md`, `notes/AF-VALIDATION.md`, `notes/AF-FABLE-REVIEW.md`, `notes/AF-TESTS.md` hold the findings,
theories, past validation and the test plans. Read them before concluding anything new.
