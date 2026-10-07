# Noise gate: label-free threshold per camera setting (Noise Anchor)

Date: 2026-09-28. Branch `noise-gate-auto`. GATE_V `g2`, af_field CACHE_V `f10`.

## Question

The RAW noise gate of the merged model (`field/rawgate.py`) decides per frame whether to decode the RAW window. Until `g1` it used static rules: the R5 Mark II needs `fa_sn` (the JPEG noise sigma in the AF box) of at least 2.3, other cameras need `iso_eq` of at least 1600, and there is a floor of ISO 1600 for every camera. `fa_sn` depends on the JPEG engine and on the JPEG settings, so the static 2.3 only fits the setting it was tuned on (R5 Mark II, HighISONoiseReduction Off, Fine Detail, sharpness 4). The task was to calibrate the threshold without labels, per camera setting, when a folder is opened, in a few seconds.

## Method (Noise Anchor, proposed)

- Key: EXIF `Model`, `HighISONoiseReduction`, `PictureStyle`, `Sharpness`, written as `Model / NR x / PictureStyle / sharpness n`.
- Stage 1: read the headers (no JPEG decode) of up to 192 files spread over the folder's sorted path list, and group the frames by key.
- Stage 2: for each key without an entry in the calibration file, measure `fa_sn` on up to 24 single-box frames at ISO 1600 or higher, spread evenly over the ISO-sorted candidates. The measurement is the runtime one (box plus a 32 px margin, even origin, `cppbox.measure_u8`, `noise_sigma`); on the 850 labelled park1 frames it matches the stored `fa_sn` exactly (largest difference 0.0).
- Ratio: exp(median over the frames of ln `fa_sn` − (0.7733 + 0.3821 ln(ISO/1600))). The reference curve is an ordinary least-squares fit of ln `fa_sn` against ln ISO over the whole park1 shoot (6,137 single-box frames, ISO 1600 or higher, Fine Detail, sharpness 4, NR Off). The intercept is shifted so the shoot's median residual is 0, so park1 gives a ratio of 1 and the threshold 2.3 by construction. The labelled set (merged_v2, 854 frames in 47 bursts, 850 of them from park1) comes from this shoot.
- Threshold: 2.3 × clamp(ratio, 0.4, 1.0).
- An entry needs at least 8 measured frames (`ok`); with fewer it is `failed`, the static rules apply with the reason in `raw_why`, and the next folder tries again. An `ok` entry is never changed, so the thresholds of cached rows stay valid. Deleting the file forces a new calibration.
- The file is `<state-dir>/gate_calib.json` for the viewer and `<out>/gate_calib.json` for `af_field.py`; `MAGPIE_GATE_CALIB` names another file, and `0` or `off` turns the calibration off.
- It runs only when the folder has frames to analyse, and only with the `cpp` box backend (the measurement uses sharplib). Without the library the static rules apply. No RAW decode is involved, so crxfast is not needed.
- The ISO floor of 1600 stays: the merged model has no soft frames below ISO 1600 in nominal ISO, which it also takes as an input. The floor is a limit of the model's support, not a noise level.

### Why the ratio is capped at 1

On merged_v2 the AUC falls when the threshold goes above 2.3 (2.6: −0.0042; 3.0: −0.0144 [−0.0289, −0.0041]), while thresholds from 1.4 to 2.3 stay within −0.0012 of the ISO 1600 rule. A lower threshold only costs RAW decodes; a higher one loses accuracy. The lab subset alone gave a ratio of about 1.2 (threshold 2.8), which the cap brings back to 2.3.

## Results

All numbers are for the R5 Mark II; no other body has labels.

### Thresholds from whole folders (reference: park1)

| Folder, setting | Threshold |
|---|---|
| park1, Fine Detail | 2.30 (by construction) |
| field0925, Fine Detail | 2.13–2.19 |
| field_gdrive0924, Fine Detail | 2.18–2.24 |
| ISO ladders and samples, Fine Detail | about 1.9 |
| field_gdrive0924, Faithful, sharpness 0 | 1.39–1.43 |

The Faithful setting on the same body has about 0.63 times the JPEG noise of Fine Detail at equal ISO, which is the case the static rule gets wrong.

### Stability over sample size

`rawgate.calibrate` on six file lists per size (the whole folder, and five random 80 % subsets); min / median / max of the threshold:

| Folder, setting | 8 frames | 16 frames | 24 frames | 48 frames |
|---|---|---|---|---|
| park1, Fine Detail | 2.07 / 2.16 / 2.30 | 2.16 / 2.30 / 2.30 | 2.18 / 2.30 / 2.30 | 2.22 / 2.30 / 2.30 |
| field0925, Fine Detail | 2.04 / 2.30 / 2.30 | 2.05 / 2.15 / 2.19 | 2.08 / 2.15 / 2.24 | 2.11 / 2.13 / 2.19 |
| field_gdrive0924, Fine Detail | 1.62 / 2.14 / 2.30 | 2.01 / 2.21 / 2.30 | 1.84 / 2.30 / 2.30 | 2.10 / 2.29 / 2.30 |
| field_gdrive0924, Faithful | 1.20 / 1.28 / 1.38 | 1.34 / 1.45 / 1.53 | 1.32 / 1.42 / 1.45 | 1.35 / 1.39 / 1.44 |
| ISO ladders and samples, Fine Detail | 1.86 / 1.94 / 2.04 (4 of 6 ok) | 1.89 / 1.93 / 1.93 | 1.89 / 1.90 / 1.93 | 1.89 / 1.92 / 1.93 |

24 frames (the default) keeps the spread within about ±0.1 except for one gd draw at 1.84.

### Accuracy on merged_v2

Out-of-fold logits `oof_5`, leave-one-burst-out; differences by paired burst bootstrap, 1000 draws, 95 % CI. The static rule is `fa_sn` ≥ 2.3.

| Threshold | RAW share | Pooled AUC | vs static 2.3 | 1600–5000 | ≥ 6400 |
|---|---|---|---|---|---|
| 2.07 | 0.918 | 0.908 [0.874, 0.936] | −0.0012 [−0.0038, +0.0006] | 0.909 | 0.874 |
| 2.14 | 0.915 | 0.909 | −0.0008 [−0.0035, +0.0009] | | |
| 2.18 | 0.910 | 0.909 | −0.0003 [−0.0025, +0.0011] | | |
| 2.22 | 0.906 | 0.909 | −0.0002 [−0.0024, +0.0011] | | |
| 2.29 | 0.900 | 0.910 | +0.0001 [+0.0000, +0.0003] | 0.909 | 0.882 |
| 2.30 (static) | 0.898 | 0.910 [0.875, 0.936] | | | |

At 2.07, against the ISO 1600 rule: −0.0015 [−0.0047, −0.0001]; within-burst AUC 0.933. The static 2.3 against the ISO 1600 rule: −0.0003 [−0.0040, +0.0029]. The band below ISO 1600 has no soft frames and is identical under every rule. The thresholds the calibration produces on park1 therefore score the same as the static rule within the CI; the calibration adds no accuracy on the setting the rule was tuned on. Its purpose is the other settings, where no labels exist.

### Cost

- Warm page cache, key not yet calibrated: 0.14–0.52 s for `calibrate()` (192 headers plus 24–96 measured frames), on a 16-thread machine with the process pool.
- Cold page cache (evicted with `posix_fadvise(DONTNEED)` on read-only file handles): park1 0.35 s, field0925 0.46 s, field_gdrive0924 0.61 s.
- Already calibrated: 0.014–0.04 s (headers only); 0.14 s on a folder with about 30 camera models whose keys all fail.
- One measured frame costs 25–70 ms, one header read 3–10 ms.
- Viewer, 80-file folder: 0.7 s for the calibration including the pool start, 3.9 s for the whole pass.

### Headless viewer check

Port 8083, detector off, 80 symbolic links (40 Faithful, 40 Fine Detail frames of field_gdrive0924). The log reported Faithful `fa_sn` ≥ 1.44 (0.63×, 24 frames, ISO 2000–12800) and Fine Detail 2.30 (1.01×). Gate on/off: Faithful 34/6, Fine Detail 22/18. `raw_why` named the calibration, and `/api/folder` and `/api/status` carried `gate` and `phase`.

## Rejected metrics

- JPEG noise transfer κ: `fa_sn` over the RAW G1−G2 noise times the JPEG-to-RAW tone slope of the box. It would cancel a different sensor's noise, which the ISO ratio cannot, but on the same body and setting its full-folder thresholds ranged from 1.25 (field0925) to 2.37 (lab subset), against 1.9–2.3 for the ratio, its subsample spread was wider, and it needs a RAW decode per sampled frame.
- `sg_mad` over the mean G level: depends on scene brightness.
- Detail loss between RAW and JPEG spectra: too noisy per frame to anchor.

## What stays R5 Mark II-specific

- The anchor (2.3) and the reference curve (0.7733, 0.3821), both from park1.
- The ratio's premise that equal ISO means equal RAW noise. That holds for one body across JPEG settings; on another body the ratio mixes the sensor's noise with its JPEG engine.
- The RAW features' noise model (was `NOISE_A` in `field/rawfeat.py`; since `merged7` the per-frame Frame Noise estimate, `field/framenoise.py`), the optical-black columns (now derived per file by `rawfeat.ob_cols`) and the merged model's coefficients.
- The ISO 1600 floor, from the model's training support.

## Untested

- No labelled frames of another body or another setting exist. The Faithful and other-folder thresholds are stable and move in the expected direction, but their accuracy is not measured.
- The sample of about 30 other Canon bodies had no single-box frames at ISO 1600 or higher, so every key failed and the static rules applied. This checks only the fallback path.
- The Python box backends (`python`, `numpy`) do not calibrate; the static rules apply there.
- Windows was not run; the code uses `os.path`, `os.replace` and the standard process pool only.

## Next steps

- Rate a few hundred frames of another setting (Faithful or Standard) or another body, and check the auto threshold against a sweep.
- For other bodies, a transfer that also uses the RAW noise (κ with a better tone model, or a per-body a(ISO)).
- Run the calibration with the numpy backend too, so it does not need sharplib.

## Update 2026-10-07: ratio at equal RAW noise

The reference curve above (ISO) was replaced by `CAL_V` `na2` and `GATE_V` `g6`: the ratio is taken at equal relative RAW noise `srel`, ln fa_ref = 0.7738 + 0.7390 ln(srel / 0.04960), with `srel` from one RAW read per calibration frame (Frame Noise slope, Dark Strip variance, mid-tone (white - black) / 8). See `docs/viewer/FOCUS-MODEL.md` and `notes/eagle/2026-10-07-r5m2-constants.md`. The "equal ISO means equal RAW noise" premise listed above no longer applies; the anchor 2.3 and the park1 curve stay R5 Mark II-specific. Frames enter the ratio from `srel` 0.0496 upward, with no upper bound (the curve is extrapolated, as the ISO curve was).
