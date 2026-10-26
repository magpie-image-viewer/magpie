---
name: image-debug
description: Use when a Magpie reading looks wrong on a CR3 frame (a level, a Fusion Score, a no-edge or Noise Ceiling verdict, a noise or edge value) and you need to replay the pipeline stage by stage with the No-Edge Rule and the Noise Ceiling ignored, check every stage visually and numerically, and name the first wrong stage. Input is a Debug package zip from the viewer, or a CR3 plus a target.
---

# Image debug (repo Magpie)

Replays the real `field/` functions on one frame and one target with the gates off, writes per-stage JSON and
8-bit images, and compares every replayed reading with the package's. The result is agent judgement from the
code's own measurements, never human ground truth.


Companion scripts (skill `magpie-harness`): `mh_score.py score FILE@box` gives the runtime's S, level and readings for the same target; `mh_view.py crops FILE@box --src scoring,display,jpeg` gives the three image arms side by side; `mh_frames.py tags FILE --grep <tag>` lists the raw maker-note fields.

## 1. Inputs and output folder
- Find the package zip (`magpie-debug-<h>.zip`), or the CR3 and its target: `--box x0,y0,x1,y1` in image px, or
  `--mask <png>`, or none (the camera's single AF box is used).
- Pick an output folder outside the repository (the scratch area). The CR3 stays read only.

## 2. Run
- `<repo>/.venv/bin/python tools/debug_replay.py <package.zip> --out <dir>`
- or `... tools/debug_replay.py --cr3 <file.CR3> [--box ... | --mask ...] --out <dir> [--runtime-json <file>]`
- `--runtime-json` holds live readings (keys as the KEY_TABLE of the tool) when there is no package.
- It prints sha256 and version warnings first. A version mismatch means a difference may be a code change, not a bug.
- Exit 0 even with mismatches; a crash is a tool bug.

## 3. Read `summary.md`
- List every row marked MISMATCH. With matching versions a mismatch is a bug by itself (a stage reads other
  inputs than the runtime did, or the package was cut wrongly).
- Known, expected differences from a single frame: the Frame Noise step (the runtime may have used the folder
  pool or slope, the replay only the frame's own line), and any burst term (Green Detail x_rel, Band Ladder,
  Burst Ranking), listed as not replayable.
- The folder row's `fa_p` and `fa_tile75` columns are not the RAW Box's: the library view's Box Edges row is.

## 4. Walk the stages in order (`stages/NN-*.json`, `images/*.png`; open images with Read)
- 01 raw-decode: sensor size, black, white, bit depth plausible for the camera.
- 02 dark-strip-noise: `dark-strip.png` should be flat noise with no stripes; the frame line `a` should grow with
  ISO (compare a/ISO between frames of one shoot), `a_se` small, `own_ok` true.
- 03 noise-reading: `rb_noise_sigma` against the Noise Ceiling. Noise Gate and Noise Anchor are retired.
- 04 box-features: `crop-display.png` against the box you expect; `edge-map.png` against visible edges;
  `tile-heat.png` for the tile test (green = qualified with its value, red = not, with c = candidates and
  n = top-10 percent pixels, thresholds `min_candidates` and `min_top10_pixels`); `noise-residual.png` should be noise,
  not structure. The No-Edge Rule inputs are in `outputs.no_edge_rule` and `outputs.tiles`.
- 05 detail-contrast-raw-edge: Detail Contrast p, Edge Width `x_E`.
- 06 and 07: Absolute Focus inputs; Subject Score only for a mask target.
- 08 fusion-score: the terms add up to the logit; check which inputs carry the p.
- 09 level: runtime level, level with both rules ignored, and the reason the runtime withheld it.
- For each stage give pass or suspect with numbers and an image path. A p or a level that disagrees with its
  components, or an input that disagrees with what the image shows, is suspect.

## 5. Judge the scores with the rules ignored
- First judge the scores (box p, Fusion p, level of that p) as if no rule existed.
- Then say separately whether the No-Edge Rule and the Noise Ceiling verdicts were right and which input drove
  them: the count of qualifying tiles against `min_candidates` / `min_top10_pixels`, `fa_tile75` against
  `WEAK_EDGE_TILE` (a display warning only), `rb_noise_sigma` against the ceiling.

## 6. Report
- Per-stage verdict (pass or suspect), the first wrong stage, the evidence (numbers and image paths), and a
  proposed fix target as `file:function`.
- State plainly that this is agent judgement, not a human rating, and list what could not be replayed.
