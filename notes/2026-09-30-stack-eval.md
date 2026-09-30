# Stack evaluation of the Fusion Score against agent labels (2026-09-30)

Spike, branch `stack-eval`, from main at bb3fcc4. Question: does the Fusion Score (`mg_p`, J5 fallback) rank the frames of a focus stack from a non-Canon body (Olympus E-M5 II, ORF) as well as the Canon stacks, and do the new low-ISO and high-ISO Canon stacks show a failure. No verdict here; the numbers are raw.

## Labels are agent labels, not ratings

Focus stacks cannot be rated by eye, and no human rating exists for these frames. Every label below is an **agent label derived from a RAW band-pass sharpness curve** along each stack (a measurement, not a person and not a rating). Nothing in this note is a human rating.

Label recipe (`analysis-scripts/stacks/rawcurve.py`):

- Green half-resolution plane of the RAW mosaic (the two greens of each 2 x 2 block averaged), black level subtracted.
- Difference of Gaussians, sigma 1.0 and 2.0 half-resolution pixels, over the frame's own AF box (read with a 12 px margin so the box has no border effect).
- Energy `mean(d^2)` over the box, noise-corrected: the noise variance is taken from the lowest-energy 10 % of 16 px cells (`(1.4826 * MAD)^2`), subtracted, floor 0. Contrast-normalised by the squared mean green level. Result `e`.
- Per stack `c = (e - min) / (max - min)`. **Agent-sharp = c >= 0.7**; sensitivity at 0.5 and 0.85. Agent-soft is everything below the threshold.

## Data

Read only; symbolic-link folders in scratch. A stack is a run of frames with no time gap above 10 s and no change of ISO, f-number or focal length (`score_stacks.py --gap-stack`). The JPG frames in the source folders are stack separators and are not scored.

- Olympus: `<rawsamples>/OlympusRaW/coffee_stack`, 30 ORF, ISO 200, f/5.6, 60 mm (one stack). Manual focus, so the file has no AF box.
- Olympus single frames `P1013260.ORF` (ISO 800, f/5.6) and `P1013267.ORF` (ISO 4000, f/2.8): scored only, no labels.
- Canon new (the SSD folder `2026-September-30-stacks`): 4 stacks of 50 CR3: ISO 100 f/1.4, ISO 1600 f/1.4, ISO 8000 f/1.4, ISO 100 f/4.0; 50 mm.
- Canon old (`stack0929`): 8 stacks, 400 mm. Stack 1 (30 frames) is scored and listed but **excluded from every pooled number** (handoff note 2026-09-30). Stacks 2 to 8: 50 frames each, ISO 12800 except stack 8 at ISO 1600; f/5.6, 16, 11.

Pooled sets: 12 stacks, 580 frames in total (30 + 200 + 350).

## Scores

All from the runtime code of main, unmodified (`af_field.rescore_merged`, `field/merged.py`, `field/cppmodel.py`, `field/focus_abs.py`):

- `mg_p` Fusion Score; `mg_model` says whether the main or the J5 fallback model scored the row. ORF frames are always J5 (`rawgate` turns the RAW features off for a file that is not a CR3).
- `j5_p` the J5 fallback on every row (JPEG features only).
- `dc_p` Detail Contrast, the library p. Note: the brief called `fa_p` "Absolute Focus"; in the code the pre-merge `fa_p` is Detail Contrast, and `af_field` overwrites `fa_p` with `mg_p` after the merged rescore. Absolute Focus is `fa2_p`, so both are reported.
- `fa2_p` Absolute Focus.
- `es` the burst-normalised edge strength (bursts by the runtime default gap of 0.3 s, so a stack is cut into sub-bursts).
- Weak controls: `idx` (frame index), `fa_sn` (a raw sharpness number, not a probability), `rnd` (seeded random).

A missing score happens when a score cannot be computed (no library p on a frame with no usable edges, no Absolute Focus cover). Two policies: **lowest** (the frame ranks below every scored frame; the primary table) and **dropped** (the frame leaves the stack's AUC). `mg_p` is missing on 36 to 78 % of the Canon stack frames, so the policy changes the pooled AUC a lot.

Olympus focus: the stack has no AF box, so one fixed box was injected in-process (`analyse_forced_box.py`, `--box 0.50,0.30,0.14,0.12` as fractions of the frame; chosen by eye on the in-focus frames; nothing is written to the raw folder). The box then feeds both the scores and the labels.

## Metrics

Mean within-stack AUC (Mann-Whitney, ties 0.5, agent-sharp against agent-soft, stacks with both classes), Spearman rho against `e`, peak-frame error `|argmax score - argmax curve|` in frames, band counts, pooled mean AUC with a stack-level bootstrap (2000 resamples, seed 1) and paired differences of per-stack AUC on the same stacks.

## Results (threshold 0.7, missing score = lowest)

Pooled mean AUC, 95 % CI from the stack bootstrap. "k" is stacks with both classes.

- All (12 stacks, 580 frames): `mg_p` 0.912 [0.865, 0.953]; `j5_p` 0.819 [0.749, 0.891]; `dc_p` 0.956 [0.928, 0.978]; `fa2_p` 0.915 [0.833, 0.972]; `es` 0.495 [0.307, 0.701]; `idx` 0.129; `fa_sn` 0.438; `rnd` 0.496.
- Olympus (1 stack, 30 frames, no CI): `mg_p` 0.893; `j5_p` 0.893; `dc_p` 0.946; `fa2_p` 0.911; `es` 0.893; `fa_sn` 0.107.
- Canon new (4 stacks, 200 frames): `mg_p` 0.941 [0.850, 1.000]; `j5_p` 0.954; `dc_p` 0.956; `fa2_p` 0.812 [0.594, 0.968]; `fa_sn` 0.977.
- stack0929 2 to 8 (7 stacks, 350 frames): `mg_p` 0.898 [0.840, 0.956]; `j5_p` 0.732; `dc_p` 0.957; `fa2_p` 0.974.
- ISO below 1600 (3 stacks, 130 frames): `mg_p` 0.964 [0.893, 1.000]. ISO 1600 to 5000 (2 stacks, 100 frames): 0.929 [0.896, 0.962]. ISO 6400 and above (7 stacks, 350 frames): 0.884 [0.822, 0.949].
- Stacks whose frames are all J5 (5 stacks, 230 frames): `mg_p` 0.912 [0.842, 0.979]. All main (6 stacks, 300 frames): 0.903 [0.840, 0.967]. Mixed (1 stack): 0.962.

Paired differences of per-stack AUC, all 12 stacks:

- `mg_p` minus `fa2_p`: -0.003 [-0.076, 0.071]
- `mg_p` minus `j5_p`: +0.092 [0.026, 0.168]
- `mg_p` minus `dc_p`: -0.044 [-0.092, 0.002]
- `mg_p` minus `es`: +0.417 [0.230, 0.607]

Threshold sensitivity (missing = lowest): at 0.5, `mg_p` 0.842 [0.792, 0.890], Olympus 0.840; at 0.85, `mg_p` 0.945 [0.911, 0.973], Olympus 0.893. Missing = dropped at 0.7: `mg_p` 0.803 [0.681, 0.900] over 12 stacks; `dc_p` 0.912 [0.858, 0.955]. The full blocks, including the dropped policy, are in `eval.md` in the scratch folder and are regenerated by the commands below.

Per stack (0.7, lowest): AUC of `mg_p` / `fa2_p` / `dc_p`, peak error of `mg_p` in frames, number of agent-sharp frames of n.

- stack0929 1 (excluded): 0.375 / 0.911 / 0.982, peak error 1, 2 of 30
- stack0929 2: 0.917 / 0.938 / 0.979, 15, 2 of 50
- stack0929 3: 0.823 / 0.979 / 0.993, 16, 3 of 50
- stack0929 4: 0.879 / 0.943 / 0.993, 20, 3 of 50
- stack0929 5: 1.000 / 0.959 / 0.939, 0, 1 of 50
- stack0929 6 (all J5): 0.772 / 1.000 / 0.984, 22, 4 of 50
- stack0929 7: 1.000 / 1.000 / 0.948, 0, 2 of 50
- stack0929 8 (ISO 1600, all J5): 0.896 / 1.000 / 0.865, 14, 2 of 50
- canon new 1 (ISO 100 f/1.4, J5): 1.000 / 0.875 / 0.984, 0, 4 of 50
- canon new 2 (ISO 1600, mixed): 0.962 / 0.872 / 0.989, 0, 4 of 50
- canon new 3 (ISO 8000): 0.801 / 0.500 / 0.860, 5, 8 of 50
- canon new 4 (ISO 100 f/4.0, J5): 1.000 / 1.000 / 0.989, 0, 4 of 50
- olympus 1 (ISO 200, J5): 0.893 / 0.911 / 0.946, 10, 2 of 30

Olympus single frames (no labels; `mg_p`, all J5, band "unsure"): `P1013260.ORF` ISO 800 `mg_p` 0.493; `P1013267.ORF` ISO 4000 `mg_p` 0.461. The camera AF box is 416 x 270 px in both. The box crops are `olysingle_P1013260_crop.jpg` and `olysingle_P1013267_crop.jpg` in `<scratch>/stack-eval/out_olysingle/tiles/` (the `_px` and `_ctx` variants sit beside them). The ISO 4000 crop is dark and low in contrast.

## Circularity split

The labels come from a RAW band-pass measurement; the main model uses RAW Detail features (`lum_r2post`, `lum_z2_log10`) that measure nearly the same thing, so its AUC on the labels is partly circular. The J5 rows use JPEG features only. The ISO 200 Olympus stack, all J5, is the least circular case (`mg_p` 0.893, one stack, no CI). Pooled all-J5 stacks reach 0.912 and all-main stacks 0.903, close to each other. AUC of `mg_p` restricted to rows of one model (mean over stacks with both classes): main rows 0.771 [0.602, 0.906] (k=7); J5 rows 0.851 [0.717, 0.979] (k=5). The drop policy and the per-model split rest on few rows per stack.

## Problems specific to the ORF files

- No AF box for manual focus: a box had to be injected; it was picked by eye, so it is a choice of the experimenter, not a camera value.
- RAW features are off for ORF, so the main model never runs; the score is the JPEG-only fallback.
- Olympus stack curve has a second bump: frames 24 to 26 score high (`mg_p` up to about 0.95) while the band-pass label curve there is only c about 0.35 (see `plots/olympus_1.png`); the label peak is frame 15, the `mg_p` peak frame 25. This is the source of the peak error of 10. Which of the two is right was not judged.
- The ISO 800 single frame is reported unsure by `mg_why`: the labelled set holds no soft frames below ISO 1600.

## Caveats

- One Olympus stack only; no CI is possible for Olympus and any statement about Olympus rests on 30 frames and 2 agent-sharp frames.
- Only 1 to 8 frames per stack are agent-sharp at 0.7, so a per-stack AUC moves in large steps.
- The Canon new stacks use a near full-frame AF box, so the curve has a small dynamic range at ISO 1600 and 8000, and `fa_sn` tracks the labels there (AUC 0.977): confounded, not a measure of a good score.
- Frame index is a poor weak control: AUC about 0.13, because the sharp frames sit early in every stack. `rnd` sits near 0.5 as expected. `es` is low on stack0929 (0.271), where the burst normalisation cuts a stack into pieces.
- `mg_p` is missing on many Canon frames (coverage 0.16 to 0.62 on stacks 2 to 8 of stack0929 and on the new stacks, `eval.md` section "Per stack"); the primary policy (missing = lowest) decides the AUC. `fa2_p` cover is tiny on the Canon new stacks (0 to 0.12).
- Agent labels from the RAW band-pass curve are not a human opinion of focus; two measurements of the same image detail agree with each other more than with a person.
- Stack splitting uses time, ISO, f-number and focal length; the runtime burst grouping is left at its default.
- Not tried: the merged3 model (another agent builds it); rerun the evaluation on its per-frame CSV with the commands below.

## Files and rerun commands

Scripts (`analysis-scripts/stacks/`, all marked THROWAWAY): `analyse_forced_box.py` (Olympus box injection), `score_stacks.py` (per-frame scores to CSV), `rawcurve.py` (labels), `eval_stacks.py` (reads the two CSVs; no runtime imports, so it reruns on any per-frame CSV with the same columns).

Run from the repository root with the venv python, `MAGPIE_SHARPLIB=<sharplib build>` and `MAGPIE_ORF_CACHE=<scratch>/orfcache`; `<links>` holds symbolic-link folders to the raw folders.

```sh
python af_field.py <links>/canonnew --out <scratch>/out_canonnew --no-sheets --no-plots   # also c0929, olysingle
python analysis-scripts/stacks/analyse_forced_box.py <links>/oly --box 0.50,0.30,0.14,0.12 --cache-out <scratch>/out_olyforced/cache.json
python analysis-scripts/stacks/score_stacks.py --set olympus=<scratch>/out_olyforced/cache.json --set canon_new=<scratch>/out_canonnew/cache.json --set canon_0929=<scratch>/out_c0929/cache.json --set olympus_single=<scratch>/out_olysingle/cache.json --out <scratch>/frames_scored.csv
python analysis-scripts/stacks/rawcurve.py --scored <scratch>/frames_scored.csv --root olympus=<links>/oly --root canon_new=<links>/canonnew --root canon_0929=<links>/c0929 --out <scratch>/curves.csv
python analysis-scripts/stacks/eval_stacks.py --scored <scratch>/frames_scored.csv --curves <scratch>/curves.csv --out <scratch>/eval
```

Outputs in `<scratch>/eval`: `eval.md` (all tables), `stacks_thr{0.5,0.7,0.85}_{low,drop}.csv`, `plots/{set}_{stack}.png` (label curve with `mg_p`, `fa2_p`, `dc_p`).
