# Remaining R5 Mark II constants: body-independent replacements (eagle, 2026-10-07)

Status: design and probes, no runtime change. Labels: the 854 study frames carry the user's own grades (**human**);
everything else here is unlabelled. Base: main 1bb04dc.

User's direction: "Let's not base it on the ISO, but rather on the quantifiable noise, noise gates. This way we're not
bound to the R5 II." "The table - drop. Recalculate it programmatically for every body."

Rule used for the sort below:
- **label fit**: a number fitted to the user's grades on the R5 Mark II. Acceptable; it can only be refitted with
  labels from another body.
- **sensor or engine calibration**: a number that describes the R5 Mark II sensor or its JPEG engine. Must become
  measured per frame, per folder or per camera setting.

Recommended order: 2 (Noise Anchor) and 3 (B_ISO) first, small and checked; then 1 (grain cap and texture prior,
needs a sharplib export); then the NLF template (inventory); 4 (g_B) not now.

## 1. JPEG grain prior (sharplib `src/grain.cpp`, `src/tex_prior.h`)

### What it gates

- `grain_estimate` (`grain.cpp:107-128`, called at `kernels_impl.inl:733` on every box and mask measure): each
  operator's measured grain energy E_k (flattest quarter of 16 px blocks, NLF-normalised, median) is limited to
  `grain_cap` (4, `internal.h:117`) x `prior_at(k, ISO)`, for HP, DOG, GY, G05 (mask 0x17; G2 is not capped).
- The capped energies feed `noise_ref` (`kernels_impl.inl:746`), the coherence noise threshold (`:773`), the G05 edge
  noise (`:853`), `hf_n` and `hp_n` (`:1461-1462`). So the noise-robust features (`es_n50`, `tiles_n`, `hf_n`, `hp_n`)
  and through them the default contrast model's `p_sharp` (es_c50, es_n50, ob) and the Focus Map.
- `fa_sn` (`noise_sigma`, `:741`) is not capped: it is the median block sigma / 0.62. The Noise Gate and the Fusion
  noise term do not see the cap.
- Twin: the texture measure prior `TX_PRIOR` (`tex_prior.h`, R5 Mark II NR off) in `texture_finish`
  (`measure.cpp:87-127`) as `min(tx_c x measured, prior)`. It decides `p_tex`, the No-Edge texture fallback level.
- Recorded effect (sharplib `docs/RESEARCH-NOTES.md`, "Grain cap"): full set AUC 0.827 to 0.829 [-0.005, +0.013]
  (**human**), neutral; the gain is on textured low-ISO ladder boxes (cutout F p 0.45 to 0.72).

### Measured today (probe, 850 study frames + 13 sample frames, AF box as the cpp backend measures it)

- R5 Mark II NR off: median E_HP over the table prior per ISO: 400 1.37, 500 1.71, 800 1.25, 1600 1.56, 2000 1.55,
  2500 1.56, 3200 1.75, 4000 0.80, 5000 1.06, 6400 0.92, 8000 0.94, 10000 0.93, 12800 1.38. Field boxes read more
  than the flat ladder series at most ISOs (residual structure in the flattest quarter).
- The cap binds on 66 of 850 frames (any operator; HP alone 29), 53 of them at ISO 1600.
- NR-on samples (R1, R5, R5 Mark II, NR Standard): E_HP 0.07-0.82x the prior. Never capped. This confirms the
  design note in `grain.cpp`: the cap is an upper bound and only matters for NR-off settings.

### Approaches

1. **Folder self-calibration (pick).** Per camera setting (the Noise Anchor key), fit a robust log-log line of each
   operator's uncapped grain over the Anchor's calibration frames (up to 24 frames spread across ISO; the JPEG pass of
   those frames runs anyway). Limit = K x line(ISO). ISO is only the axis along which one setting's own measured grain
   is interpolated, the way Frame Noise step 3 uses a / ISO; no number comes from another body.
   - Probe: a 24-frame sample of the 854 frames with K 2.5 caps 55 frames, 51 of them in the table's 66. Per-ISO pool
     medians with K 2.0 cap 62, 52 shared. Slopes of the fitted lines: HP 0.59, DOG 0.59, GY 0.53, G05 0.50.
   - Prototype: `notes/eagle/proto/2026-10-07-grain-cap-folder.py` (Tukey-biweight log-log fit; synthetic check: fit
     within 0.82-1.04 of the true grain with 15 % textured boxes, every textured box capped, no clean box capped).
   - Needs a library change: the caller passes the limits (`float grain_limit[5]`, NaN = none) instead of the ISO,
     plus `tex_limit[3]` for the texture prior. New export, ABI 4 stays (probe with hasattr), the ISO argument then
     only feeds the legacy model's `b_iso` (unused by Magpie). The measured, uncapped energies already exist in the
     debug struct (`grain_measured`); the calibration needs them from the plain measure too, or uses the debug call
     on its 24 frames.
   - Wins: any body or setting gets a cap at its own grain level; an NR-off body noisier than the R5 Mark II at equal
     ISO no longer has its real grain capped (the harmful direction: grain then reads as detail).
   - Losses: the first folder of a new setting has no limit until CAL_MIN frames exist (no cap, as for iso <= 0);
     a folder of only textured boxes calibrates on texture (the biweight cannot help when most boxes are textured).
2. **Drop the cap.** Recorded AUC effect is neutral on the 854 set. Loses the textured-ladder protection (cutout F p
   0.72 back to 0.45). Cheapest; a fallback if approach 1 shows no difference either.
3. **Whole-frame grain.** Measure grain on the flattest blocks of the whole JPEG (sky, bokeh), not only the box.
   Per frame, no folder state. Costs a much larger decode (full 45 MP luma, tens of ms) and NR-on engines filter
   flat areas harder than textured ones, so the flat-area grain underestimates box grain on NR-on frames. Not picked.

### Validation (approach 1)

- Data: the 854 study frames (**human** grades), the sharplib real ISO ladders (`tools/grain/grain_eval.py`), the
  R1/R5 samples.
- Protocol: (a) capped-frame overlap with the table on park1; (b) paired AUC of the default-model p and of Fusion
  (merged8) with table cap vs folder cap, burst bootstrap; (c) `grain_eval.py` rows (cutout F p, box192, ladder pass
  agreement) with limits from the ladder folder's own calibration.
- Kill: paired AUC lower CI below -0.010, or real2 cutout F p mean below 0.65 (table 0.72), or more than 20 of the
  table's 66 capped frames released with a p change above 0.1. Then keep K-tuning or fall back to approach 2.
- Cost: library export plus Python plumbing; runtime cost nil (the calibration frames are measured anyway).

## 2. Noise Anchor transfer (`field/rawgate.py:121-220`)

### What it does

The gate opens the RAW step when fa_sn >= t. t = ANCHOR_T (2.3, label fit on park1, **human**) x clamp(ratio, 0.4,
1.0). ratio = median over a setting's calibration frames of fa_sn / fa_ref(ISO), fa_ref from the park1 curve
ln fa = 0.7733 + 0.3821 ln(ISO/1600) (`REF_A, REF_B`), frames at ISO >= `CAL_ISO_MIN` 1600.

The curve is an engine-plus-sensor calibration: at equal ISO, another body has another RAW noise (pixel size, gain),
so the ratio mixes "this JPEG engine is cleaner" with "this sensor is cleaner at this ISO".

### Proposal: equal RAW noise instead of equal ISO

- Per calibration frame: srel = sqrt(a m_ref + b) / m_ref, m_ref = (white - black) / 8 (DN above black, about the
  mid-tones), a from Frame Noise, b = Dark Strip green variance, white and black from the file.
- Reference curve in srel: ln fa_ref = A2 + B2 ln(srel / S0), A2 0.7738, B2 0.7390, S0 0.04960 (R5 Mark II srel at
  ISO 1600). Derived by mapping each ISO of the shoot to its median srel (850 study frames, Frame Noise a, strip b,
  white 16383, black 2048); max deviation from the ISO curve 0.013 in ln fa over ISO 1600-12800.
- ratio = median of fa_sn / fa_ref(srel); t = ANCHOR_T x clamp(ratio, 0.4, 1.0) as before. CAL_ISO_MIN becomes a
  range on srel: keep frames with srel in [S0, srel at ISO 12800 = 0.137] (the curve's fitted range), selected after
  the RAW read; frames are still pre-selected from headers spread across the setting's ISO range, upper half first.
- The per-frame gate is unchanged (fa_sn >= t, no RAW read before it).
- Prototype: `notes/eagle/proto/2026-10-07-anchor-rawnoise.py`.

### Checks run

- park1 reproduction (850 study frames, R5 Mark II NR off, ISO >= 1600, n 800): median ratio 1.195 (ISO curve) and
  1.187 (srel curve); residuals correlate 0.9986. 2,000 random 24-frame calibration samples: t = 2.30 in every draw
  for both rules (clamped at 1). Same gate decisions on park1, by construction and by measurement.
- fa_sn prediction on the 854 frames (ISO >= 1600, n 800): residual sd of ln fa_sn 0.229 against ln ISO, 0.227
  against ln srel_ref; the box's own srel (at the window mean m_w) is worse, 0.260. So m_ref, not the box signal.
- Synthetic transfer (prototype, 200 draws of 24 frames, scene scatter sd 0.23): the right threshold follows the
  JPEG engine only.
  - R1-like body (0.55x gain), NR off: ISO rule t 1.83, srel rule 2.30, true 2.30.
  - R1-like, NR on (engine 0.6): ISO 1.10, srel 1.39, true 1.38.
  - APS-C 3.2 um (1.9x gain), NR on: ISO 1.78, srel 1.39, true 1.38 (the harmful direction: a too-high threshold
    gates off frames where the RAW helps).
  - Sampling spread of t from 24 frames: 2.11-2.30 (90 %) on the reference, same as today.
- Real cross-body samples (13 NR Standard frames, 1-5 per body; no labels): median ratio R1 0.48 (ISO) / 0.62
  (srel), R5 0.60 / 0.61, R5 Mark II 0.49 / 0.48. Scene scatter within a body is 0.3-0.8x; too few frames to tell
  which rule transfers better. Recorded, not evidence.
- The existing calibration file of the `r5m2` sample folder (NR Off key, 13 frames) holds ratio 0.834, t 1.92: the
  24-frame calibration already moves the park1 setting off 2.3 on another folder of the same body and setting.

### Approaches compared

1. **Equal-RAW-noise transfer (pick).** Above. Cost: one RAW read of the AF window on each calibration frame (the RAW
   step's own read and Frame Noise fit, about 80 ms per frame on one core); 24 frames, about 2 s per new camera
   setting, once, cached in the calibration file. The RAW results of those frames can be kept for their rows.
2. **Gate on RAW noise directly**: open the RAW step when srel >= S* (srel where fa_ref = 2.3). Needs a and b per
   frame before the gate: b from a Dark Strip read (a band of the left tile, a few ms: inferred, not measured), a
   from the Frame Noise folder pool. Body-free, no JPEG engine term at all. Loses what fa_sn sees per frame (dark
   subjects, the box's own brightness) and treats NR-on and NR-off the same; and the labelled gain curve of the
   merged model is in fa_sn, not srel. Not picked.
3. **Keep ISO, refit REF per body from the folder**: circular; a per-body curve absorbs exactly the ratio it should
   measure. Rejected.

### Validation

- Data: park1 854 frames (**human**), the calibration file entries, R1/R5 samples; a new NR-off folder of another
  body when one exists.
- Protocol: (a) gate decisions on the 854 frames and on a full park1 folder pass: identical (allowed: frames whose
  t moves by the 24-frame sampling only); (b) per-setting t on the sample folders, both rules, logged; (c) once
  another body is labelled: the merged-over-J5 gain as a function of fa_sn / ratio, to check the transferred t.
- Kill: any gate decision change on the 854 frames beyond 24-frame sampling, or calibration wall time above 5 s per
  setting.
- Rule 9: GATE_V and CAL_V bump (calibration entries change meaning); park1 gate decisions unchanged.

### Edge cases

- Highlight Tone Priority: RAW one stop under; use m_ref / 2 (maker-note tag). Inferred, untested.
- 12-bit RAW (R6 Mark III electronic shutter): white - black from the file handles it.
- Frame Noise step 1 fails (contam < 0.97): use the folder pool a, as the RAW step does; a frame without strip b is
  left out.

## 3. B_ISO in `field/focus_abs.py:77`

### Live callers

- `p_sharp` (`focus_abs.py:376-379`): logistic(B0 + B_TILE t75 + B_HF hf + B_ISO log2(ISO/1600)).
- Live: `cppmodel.classify_row` (`cppmodel.py:302`): `p_leg`, the input of `p_bird`, the subject stage that vetoes a
  passing level (wrongpart) on rows with subject boundary points (`fa_s_bbn >= OB_MIN_N`). Its t75 and hf come from
  the library's version-1 features (`legacy_fa`, `cppmodel.py:152-175`).
- Dead in practice: `focusmap._measure_numpy` (with its `iso or 1600.0` default, `focusmap.py:129`), `fastbox.py:436`,
  `af_viewer.rescore` for python/numpy rows: sharplib is required, so the numpy box path never runs on new rows.
- sharplib's own `b_iso` (`model.cpp:47`, legacy model): Magpie never calls `sharp_model_legacy`. The default
  contrast model has `b_iso` 0.

### Proposal: the Fusion Score's noise term

Replace B_ISO log2(ISO/1600) by B_N log2(fa_sn / s0), s0 2.6589 (the Fusion `MAIN['s0']`, median fa_sn of the 247
ISO 1600 study frames), mapped so that p_leg keeps its scale on the R5 Mark II (p_bird was fitted on p_leg):

    log2(ISO/1600) ~ 0.2277 + 2.3062 log2(fa_sn / 2.6589)    (sd-ratio map, 839 study frames; corr 0.71)
    B0' = -6.1422, B_N = 0.6538, B_TILE, B_HF unchanged

Checks (839 frames, **human** grades, sharp vs not):
- In-sample AUC of p_sharp with the shipped coefficients: ISO form 0.8425, fa_sn form 0.8439. Median |dp| 0.013, q95
  0.091; 36 of 839 frames cross p = 0.5.
- Refits with burst-LOBO (47 bursts): no noise term 0.8005; ISO 0.8147; log2(fa_sn/s0) 0.8241; clipped like Fusion
  0.8246. Paired Ln - ISO +0.009 [-0.017, +0.038]. ISO 1600-5000: 0.886 vs 0.881; ISO >= 6400: 0.522 vs 0.573.
- A full refit is possible on these 839 rows for p_sharp, but p_bird's coefficients need the subject features
  (`fa_s_*`), which this table does not hold. So the mapped substitution, not a refit.

Validation: on rows with subject features (the subject-stage study set, if kept, or a park1 viewer pass with the
detector on): count the veto decisions (wrongpart) that change. Kill: more than 2 % of veto rows flip, or the veto
accuracy on the user's grades falls. Alternative: drop the subject veto's ISO term (B_ISO = 0 with B0 refit), AUC
0.8228 in-sample (shipped coefficients without the term), worse. Delete the numpy paths' ISO handling with the dead
code.

## 4. Blue-plane gain g_B

- Where it enters: v1 `lum_features` noise variance per cell (n_G1 + n_G2)(n_R + n_B), n_k = a m_k + b_k
  (`field/rawfeat.py`, C++ twin `sharp_raw_lum_features`): the blue shot term would become g_B a m_B. Bayer Denoiser
  (`field/denoise.py`, `sharp_raw_denoise_grey`): the per-plane noise N from gain^2 (a mean + ob_var); blue the same.
- Effect (derived, shot-dominated, m_R about m_B): v1 noise variance low by (1 + g_B)/2 - 1 = 10 % (R5 Mark II, g 1.2)
  and 16 % (R1, g 1.32); z high by 4.9 % and 7.7 %; lum_z2_log10 high by 0.021 and 0.032. Between bodies the
  difference is 3 % in z. The Fusion weights already absorb the R5 Mark II's 5 % (fitted with it). The Denoiser is
  display only.
- Recommendation: not now. Record g_B (folder median of frames with rel se < 3 %, else sqrt(b_B / b_G)) as a
  diagnostic column when the RAW step runs; apply it only with the next Fusion refit, together, so the 5 % shift on
  the R5 Mark II is refitted, not added. Open: the true g on the R1 (1.32 or sqrt(b ratio) 1.14).

## 5. Inventory (runtime and sharplib, 2026-10-07)

Sensor or engine calibrations (must become measured):
- sharplib `src/grain.cpp:39-49` PRIOR_ISO / PRIOR_E, `prior_at` `:81-88`, cap `:123-124`, `internal.h:115-118`:
  item 1.
- sharplib `src/tex_prior.h` TX_PRIOR, `measure.cpp:55-127` (`tex_prior_row`, `texture_finish`): item 1, same fix.
- sharplib `src/internal.h:107-109,154-163` `nlf2` from `nlf_sigma[16]` (0.567 ... 0.231): the R5 Mark II JPEG noise
  level function (relative grain variance per grey level), measured on ISO 6400-12800 frames. Not ISO-keyed, but the
  shape belongs to one engine's tone curve. Every grain energy is normalised by it. Next after item 1: measure the
  shape per camera setting from the calibration frames' flat blocks (variance per grey bin, pooled). Effect unknown.
- `field/rawgate.py:133-137` REF_A, REF_B, CAL_ISO_MIN: item 2.
- `field/focusmap.py:129` `iso or 1600.0`: dead numpy path.
- `field/framenoise.py:205-220` step 3 a = median(a / ISO) x ISO: measured per (model, bits) in the folder. Acceptable
  (within-body interpolation of a measured slope; ISO 100-320 run 10-35 % high on the R5 Mark II).
- sharplib `src/rawnoise.cpp:20` kMMin 20 DN: a DN floor; at 12 bits it is 80 DN in 14-bit terms. Check on an R6
  Mark III 12-bit file.

Label fits (acceptable; refit only with labels from another body):
- `field/rawgate.py:133` ANCHOR_T 2.3.
- `field/merged.py:77-110` MAIN (bias, w_noise, s0 2.6589, lo, hi, terms) and J5. s0 is the park1 ISO 1600 median of
  fa_sn: the Fusion noise term inherits the same transfer question as the Anchor. Option (untested): Ln =
  log2(fa_sn / (s0 x ratio_setting)), the Anchor ratio as the setting's JPEG-engine factor.
- `field/focus_abs.py:77` B0, B_TILE, B_HF (B_ISO: item 3); `:107-116` P_COEF; `:74,82-83` TILE, FLOOR, OB_AMIN.
- `field/cppmodel.py:51-61` DEFAULT, `:259-266` SUBJECT_COEF; sharplib `model.cpp:44-95` model coefficients and
  thresholds.
- `field/rawfeat.py:70-71` PRIOR_R -1.5, PRIOR_VAR 0.25 (r2post shrinkage prior).

Geometry and generic constants (no change):
- `field/rawfeat.py:40-66` OB_INSET and the strip settle constants: derived from the decoder's left margin, measured
  strip primary.
- `field/stackmap.py:29` REF_W 8192, `field/focusmap.py:31` CHUNK 512: scale with frame width.
- `field/rawcrop.py:232-233` WB fallback (2.0, 1.0, 1.5, 1.0): only when the tag WB is invalid.
- Optics (`lensfloor.py`, `diffraction.py`, `blurscale.py`, `optics.py`): physics plus tags; pitch always from tags.
- Not found: pitch, black, white or sensor-size defaults; ISO thresholds in code paths.

## Open questions for the user

1. Grain cap: replace with the folder calibration (needs a sharplib export), or drop it (AUC-neutral on the 854 set,
   loses the textured-ladder protection)?
2. Fusion noise term s0: scale it by the Anchor's per-setting ratio, or leave it until another body is labelled?
3. A labelled folder from another body (any, NR off or on) is the only way to validate items 2 and 3 beyond park1.
