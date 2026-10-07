# Grain cap dropped (branch grain-folder)

Decision (the user): the library's grain cap goes, with no ISO axis and no folder calibration. sharplib commit a73d8dd
(branch `grain-folder`) removes the R5 Mark II grain table, the cap, `SHARP_GRAIN_CAP` and the texture measure's grain
prior; the ABI stays 4. This note records why and what it changed in Magpie (`CACHE_V` c6, `cppmodel.MODEL_V` `lib3g16f`).

## Why not a folder calibration

- The cap limited the high-pass, band-pass and gradient grain energies (never G2) to 4 x the table's grain at the frame's ISO.
- JPEG quantities that could place the folder's grain (`fa_sn` and the other box values) are circular: they are the
  quantities the cap changes or that the labels measure. Only ISO separated the capped frames: the capped frames' median
  residual in ln E_HP was +0.748 on the ISO axis against -0.020 for the rest. A cap factor of 2.5 on the ISO axis released
  29.2 of the table's 66 caps on average, so a per-folder ISO calibration would still have capped real texture.
- The table fits one body, so a number carried to another camera is a guess. The user chose to drop it.

## What changed on the 854 study frames

Protocol: the current runtime path (`fastframe.analyse` with the cpp box backend, AF box, Diffraction Correction in `fa_p`)
on each of the 854 frames of the study table, once with the table-capped library (`../sharplib/build`) and once with the
no-cap library (scratch build of commit a73d8dd). Grades: the user's own human grades (`grade`; sharp against the rest).
Burst unit = `group`, 2000 resamples, seed 20261006, paired differences. Scripts: scratch only (`fa854.py`,
`merged_cmp.py`, `auc854.py`).

- Frames whose `fa_p` changed: 67 of 854 (ISO 1600: 53, 2500: 4, 3200: 10; none at ISO 6400 or above; grades sharp 49,
  slight 15, soft 3). Up on 36, down on 31, mean change of the changed frames -0.026.
- Changed by more than 0.05: 16 (13 down, 3 up; 15 graded sharp). Changed by more than 0.1: 7. Level changes: 10 frames.
- Paired AUC of the box p `fa_p`, sharp against the rest, 854 rows (511 sharp):
  - table cap 0.7870 [0.7139, 0.8509]
  - no cap 0.7849 [0.7132, 0.8488]
  - difference -0.0020 [-0.0043, -0.0002]
- By ISO band (835 rows with RAW data): ISO 1600-5000: 0.8131 against 0.8101, difference -0.0031 [-0.0062, -0.0002];
  ISO 6400 and above: identical (no frame changed). The ISO < 1600 band holds only sharp frames: no AUC.
- Fusion Score (`merged8`, fa_p and fa_tile75 as inputs; RAW inputs from each frame's own noise slope, so both arms see
  the same RAW pair): 835 rows with a RAW decode.
  - Leave-one-burst-out refit (as `analysis-scripts/rawnoise/noise/refit_fusion.py`): table cap 0.9000 [0.8646, 0.9318],
    no cap 0.9001 [0.8647, 0.9317], difference +0.0001 [-0.0010, +0.0010]. The CI spans 0: no loss, so no refit.
  - The shipped weights, frozen: table cap 0.9157, no cap 0.9164, difference +0.0007 [+0.0000, +0.0018].
  - Merged p of the LOBO refit changed by at most 0.030 (none above 0.05); 5 frames change level.
- The ladder cutout (sharp-frame F mean p, 0.72 today): not run. Its data (`$MAGPIE_DATA/sharplib_work/hiso/real2`,
  `hiso/A/ladder`) is not on this machine (only `hiso/B` of that work folder exists), and `tools/grain/grain_eval.py`
  in sharplib is marked stale. Not substituted.

## Cautions

- The stored columns of the study table (`fa_p`, `fa_sn`) differ from a fresh measurement with the current table-cap
  library on 120 rows (`fa_sn` by more than 1e-3; 81 by more than 0.05): the table was made by an older build or box
  choice. The comparison above is between two fresh runs on the same boxes, so it is paired; the absolute AUCs are not
  those of the stored table.
- The old `refit_frames.pkl` has no `contam` column, so the Frame Noise chain ran with contam = infinity (step 1 for 830
  frames, pool for 5). Both arms use the same RAW pair, so the difference is unaffected; the absolute Fusion AUCs are
  not the shipped ones.
- Texture parity: the texture measure with no cap equals the old `iso <= 0` behaviour, not the old with-ISO result.
- `docs/viewer/NOISE-GATE-AUTO.md` does not exist in this branch; nothing to update there. `fa_sn` and the Noise Gate
  never used the cap, so `GATE_V`, `CAL_V` and `merged.MODEL_V` are unchanged.
