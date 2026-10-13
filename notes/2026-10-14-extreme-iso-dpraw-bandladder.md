# Extreme ISO (12800-51200): DPRaw disparity, Band Ladder, high-ISO pair set, NN run 2 prep (2026-10-14)

All labels in this note are PHYSICAL blur-disc diameters |c| in px (agent-made), not the user's ratings. The rule the
user set: measure the same zone (fixed pixels) at every ISO of a scene; label it from the low-ISO stack.

Check of earlier work: both ladder cards already measured fixed zones. The first card's AF box sits at the same place
(centre, 288 px) at every ISO; every f/4 patch label came from the ISO 100 stack. Readings such as mg_p and
raw_ew_share still choose their own edges or sub-zones inside the box.

## DPRaw spike (scripts `analysis-scripts/dpraw/`, outputs `$MAGPIE_DATA/_scratch/dpraw/`)

- 186 DPRaw frames on the first card (5 CR3 tracks): scene 12 ladder ISO 100 / 800 / 6400 / 12800 / 25600 at 50 mm f/2
  (stacks 63-67), scene 13 ISO 100 (68-69), scene 0 ISO 1000-8000. None at 51200.
- Decode: the A half is track 4; rawpy ignores `shot_select` for CR3, so the script swaps trak boxes in memory. Black
  levels per track and CFA phase from the optical-black strip (the A track is up to 9.9 DN lower at 25600). The runtime
  reads the A+B image of a DPRaw file correctly (bit-identical to track 2 on two frames).
- Disparity = alpha x c_signed, alpha 0.434 [0.410, 0.451] in the AF box at ISO 100 (theory 0.424). The line holds to
  ISO 25600 (figure `dp_disparity_vs_c.png`). Smallest |c| separated from 0 at 25600: about 4-7 px with 7x7 smoothing.
- AF box, all pairs, scene 12 (one stack per ISO, frames not independent): smoothed disparity 0.98 / 0.95 / 0.98 at ISO
  100 / 12800 / 25600; box_std 0.96 / 0.91 / 0.86; gd_z 0.90 / 0.60 / 0.54. Near-focus subsets have 0-1 pairs.
- Circularity: the DP zero crossing lies 1.0 mm (2 px of c) from the gd_z peak, 0.6 mm from the box_std peak.
- Scene 13 fails (alpha 0.19, odd B/A ratio); cause unknown.

## Band Ladder spike (scripts `analysis-scripts/bandladder/`, outputs `$MAGPIE_DATA/_scratch/bandladder/`)

Design: eagle, `notes/eagle/2026-10-14-extreme-noise-readings.md`. Fixed AF box 288 px, 54 stacks, ISO 6400-51200,
stack bootstrap.

- All pairs, 12800+25600 pooled: band_ladder 0.988 [0.983, 0.993], box_std 0.947, gd_z 0.727; band_ladder - box_std
  +0.041 [+0.008, +0.091].
- Both under 6 px: gd_z 0.897, band_ladder 0.823; difference -0.074 [-0.146, -0.007]. Eagle's kill criterion fails.
- Per-frame gain jitter 0.8-1.25: box_std 0.70, band_ladder 0.96 on all pairs.
- Variant-B labels (z from box_std): band_ladder - box_std -0.005. The lead over box_std depends on the label source.
- Top-1 median |c| at the argmax: band_ladder 2.1 px, gd_z 1.2, box_std 2.2.
- Band Shape: wrong sign on all pairs (0.26). Killed.
- The f/4 patch evaluation was not run (features cached).

## Reading (magpie)

- For ranking above the Noise Ceiling, the two-stage ranker becomes: band_ladder for gross blur (contrast-robust, unlike
  box_std), gd_z for frames near focus. Ranking only; levels stay "unsure" above the ceiling.
- DPRaw disparity is the only scene-free route to an absolute blur size at 25600, but DPRaw bursts are limited to
  low-speed continuous; use it first as a calibration and label source.

## Human check and NN run 2

- High-ISO Pair Rating set `$MAGPIE_DATA/pair-sets/hiiso-2026-10-14.json`: 6 stacks, 54 frames (ISO 6400 control, 2 at
  12800, 3 at 25600). The page's content gate rejects both ISO 51200 stacks and the DPRaw stacks 65 and 67 ("no
  detail"). Hidden labels in `hiiso-2026-10-14-labels.csv`.
- NN run 2 kit `$MAGPIE_DATA/_scratch/nn-run2/nn-run2-kit.tar` (743 MB): real tiles from ladder AF boxes, f/4 patches
  and DPRaw tiles (D >= 2 px for regression), within-stack ranking pairs, scene split; frames of the human sets and the
  high-ISO pair set are excluded. Training command in `analysis-scripts/nn/TRAINING-WINDOWS.md` section 6.
