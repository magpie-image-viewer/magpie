# eagle review of the Gemini session commits (5a2999f..566384a), measurement and physics items

Date: 2026-10-17. Reviewer: eagle (measurement scientist). Scope: the five items magpie named. Runtime code was not
edited. Scratch scripts and outputs: `magpie-data/_scratch/gemini-review-1017/eagle/` (`fallback_b.py`,
`fallback_b.csv`, `weak_edge.py`, `weak_edge_rb.py`). Label sources are stated per result.

## Summary

| Item | Verdict | One-line reason |
|---|---|---|
| 1 `fallback_read_variance` (8409d14) | fix | Units are right, the constant is not: the formula matches the Dark Strip only on the R5 Mark II at ISO >= 6400; it is 3-28x low on the R5 Mark II below ISO 1600 and 9-10x high on the R1. The strip it replaces exists on every CR3 tested. |
| 2 "decouple dark strip noise" (202ffeb, with db34c31 and 8409d14) | fix (revert the silent fallbacks) | The noise model var = a m + b stays the design, but the commits replace "no measurement, no RAW reading" with R5 Mark II constants written into the frame's own noise fields, and they created the b = 2.0 failure that 8409d14 then patched. |
| 3 weak-edge badge `fa_tile75 <= 0.16` | keep the value, fix the rationale | The "dataset mean" argument is not a criterion, but on the user's grades 0.16 is a good cut: flags 17.5 % of rows with P(soft) 0.97; 0.35 flags 98.9 %. |
| 4 ResFiLM (0dfda94, f865e72) | revert from the score (keep as a display-only row, off by default) | Trained on 23 tripod focus sweeps of the user's high-ISO picks (R5 Mark II only); the gain over Band Ladder is +0.7 % pairs (not significant); weight 2.0 and its scale are not fitted; the burst z-score has a 1e-6 floor and a NaN-to-0 bug; the model is camera-dependent behind a camera-independent gate. |
| 5 noedge / overnoise indicative (addfdec) | fix (partial revert) | A frame with no edge tile now gets p from median-imputed box inputs: p 0.64 at Ln 0 to 0.82 at the Noise Ceiling with typical RAW readings, a mid level, while the user graded such frames soft (28/35 and 15/15, human). Keep p for within-burst ranking; restore the noedge / overnoise level. |

## 1. `framenoise.fallback_read_variance`: b = max(2.0, (2.65 a)^2)

### Physics and units (derived)

- In DN, shot noise of a signal m (DN above black) has variance g m, with g the conversion gain in DN per electron.
  So the slope a of var = a m + b is g (DN per e-, per green plane).
- A read noise of sigma_e electrons (input-referred) gives b = (g sigma_e)^2 = (a sigma_e)^2 DN^2.
- The formula b = (2.65 a)^2 DN^2 is dimensionally right. It assumes sigma_e = 2.65 e- at every ISO and on every body.

### Measurement (read only, 80 frames, `fallback_b.csv`)

Frames: two per burst of every `validation/main` band (63 R5 Mark II frames, ISO 160-12800) plus `body-samples` (R1 8,
R5 9, R5 Mark II 3). b_G is the Dark Strip G1 variance of `framenoise.measure_file` (1024 rows through the middle),
a its frame slope. "a = None" is the call the rawgate strip branch makes (a = ISO x 1.05/400).

- Dark Strip found on 80 of 80 frames: R5 Mark II and R5 columns (8, 248) / (8, 120), R1 (8, 118). The
  `notes/dark-strip-measurement.md` survey finds a strip of at least 54 columns on all 8 local bodies (R1, R3, R5 II,
  R6, R6 III, R7, R8, RP). `rawfeat._digest` returns `ob` None only for a strip narrower than 46 columns or a file with
  no left margin. On CR3 the "no strip" branch does not fire.
- Input-referred read noise sigma_e = sqrt(b_G) / a, per body and ISO:
  - R5 Mark II: 14.3-14.4 e- (ISO 160), 9.6-10.8 (250-640), 4.7-6.2 (800-1250), 2.6-3.1 (1600-12800). Two gain steps
    (near ISO 800 and near 1600), consistent with the dual-gain note in the knowledge base.
  - R1: 1.46-1.73 e- (ISO 12800-102400). R5: 1.65-2.28 e- (ISO 800-51200).
- Fallback / strip b ratio:
  - R5 Mark II ISO 6400-12800: 0.99-1.02 (a = None), 0.76-1.04 (frame a). This is the only range the constant fits.
  - R5 Mark II ISO 1600-5000: 0.69-0.89. ISO 800-1250: 0.30-0.32. ISO 160-640: 0.036-0.098 (10-28x low; the 2.0 floor
    fires at ISO 160).
  - R1: 9.2-10.3 (a = None, the R5 Mark II slope is 1.8-2x the R1 slope of 1.26-1.55 per kISO), 2.4-3.3 (frame a).
  - R5: 0.90-1.96 (a = None), 1.35-2.58 (frame a). Three R5 frames at ISO 12800 have b 4037, 4381 and 8838 DN^2: b
    varies 2.2x at one ISO on one body (shutter mode or another setting), so no b(ISO) curve can stand in for the strip.
- `DEFAULT_SLOPE_FACTOR` 1.05/400 = 2.625 per kISO is the R5 Mark II slope (knowledge base median 2.633). The first
  version (db34c31) used 1.05/1600, 4x low. Both are a body table in one constant.

### When the fallback fires in practice

Not when a strip is missing. It fires where a row has no `raw_bg`: frames that never went through `rawgate.add_to_row`
(multi-point or manual-focus frames without a selection, the frames the session newly sent into Burst Registration),
rows with `raw_gate` fail, and the Library View heat path. Before 202ffeb those frames were skipped (`ok_ab` False);
202ffeb gave them b = 2.0, which produced the "z-scores of 40 sigma" the handoff report describes; 8409d14 then patched
its own placeholder with the R5 Mark II constant.

### Rule-compliant replacement (design)

1. The frame's own measurement first. `framenoise.measure_file(path)` already exists (used by the denoiser and by the
   ResFiLM training export): Dark Strip b per plane and the Frame Noise slope a on a 1024-row middle band, cached per
   file. Call it for any frame that needs a noise line and has no `raw_bg` / `raw_a`. Cost: one 1024-row decode (about
   the `rawcrop.info` measured path plus the band; tens of ms on the R5 Mark II), only for frames that lack the row
   columns.
2. b: always the strip of the frame itself (b carries the shutter-mode and f-number gains, knowledge base 5y). There is
   no fallback for b on a CR3 with a strip.
3. a: `own_ok` on the measure_file estimate, else the existing chain (folder pool keyed on model, ISO, shutter, bits,
   quality, third-stop f-number; then the folder slope a/ISO of the same model and bit depth).
4. No measurement and no folder data: `STEP_NONE`, no RAW reading, as before db34c31. The frame keeps its JPEG reading.
5. Only for a hypothetical body with no strip (not seen on CR3): b from the image itself, the intercept of a two-parameter
   fit of the quincunx-residual lower-quartile variance against the mean (dark tiles carry it), or the folder pool of b
   with the same key; otherwise STEP_NONE.
6. Remove `fallback_read_variance` and `STEP_FALLBACK` / `DEFAULT_SLOPE_FACTOR`. Bump `GATE_V`, `RGD_V` and the cache
   version that stores `raw_step` (the renumbering of `STEP_NONE` from 4 to 5 in db34c31 changed the meaning of stored
   step values without a note).

Test: re-run the Green Detail / Band Ladder pair accuracy on the high-ISO series and set P (human picks) with the
fallback rows measured; equal or better is the pass. On the R5 Mark II at ISO >= 6400 the change is about 0 by
construction (ratio 0.99-1.02); the gains are at ISO < 1600 and on other bodies.

## 2. 202ffeb "decouple dark strip noise": is the noise model still the Noise Gate / Noise Anchor design?

The design (knowledge base sections 0 and 4, `framenoise` docstring): var = a m + b per frame; b from the Dark Strip;
a from the frame (`own_ok`), else the folder pool, else the folder slope, else none, and "none" means no RAW reading.
"There is no table of cameras, lenses or ISO values."

What the session changed (`rawgate._noise_read`, `rawgate.noise_of`, `rawgate.stored`, `framenoise.resolve`,
`regdetail.pass_jobs`, `regdetail.apply_bl`, `libheat._clean_ab`, `track.measure`):

- No strip: proceeds with tag black (and a hard-coded 512 default) and b = fallback. On CR3 this branch is dead
  (`_digest` returns the tag black, never None, and `ob` None only for a narrow strip), but where it would fire it reads
  the tag black, which is wrong by hundreds of DN on the R6 Mark III (`notes/dark-strip-measurement.md`).
- `framenoise.estimate` exceptions are swallowed; a failed estimate gets `est['a'] = ISO x 2.625/1000`, stored as the
  frame's own `raw_a`. `own_ok` still rejects it (n_bins 0, contam NaN), so folder pools are not contaminated, but the
  row column `raw_a` now holds a constant presented as a measurement.
- `STEP_FALLBACK` replaces `STEP_NONE` in `resolve`, `noise_of`, `stored` and `track.measure`: every CR3 frame now gets
  RAW readings, on other bodies with an R5 Mark II slope (R1: 1.8-2x too high a; the noise floor subtracted from RAW
  Detail is then too high and the frame reads soft).
- `regdetail.pass_jobs` and `apply_bl` fill missing a and b with the constants, so Green Detail, Band Ladder and
  ResFiLM run on frames whose noise line is assumed, not measured.

Verdict: fix. The var = a m + b model, the strip and the chain are unchanged in form, but the "no data, no RAW reading"
rule is gone and an R5 Mark II table took its place. The Noise Gate itself (`rawgate.gate`) and the Noise Anchor are not
touched by these commits. Replacement: item 1's design; revert the silent `except Exception: est = {}`, the fake `raw_a`,
the tag-black / 512 branch and STEP_FALLBACK; keep the parts that are plain plumbing (zone / mbox box selection).

## 3. Weak-edge badge: `fa_tile75 <= 0.35` to `<= 0.16` (librows)

- The commit's numbers (mean 0.2044, median 0.2068) are the `mu` and `median` of `fa_tile75` in `merged.MAIN`, the
  merged11 training statistics of the 854 set. A threshold below the mean says how often the badge fires, not what it
  means. On that argument alone it is not defensible.
- Check on the user's grades (**human**, 854 set, 833 rows with a RAW Box tile, the shrink-k1 `fa_tile75` with the
  Diffraction Correction that merged11 was fitted on; `weak_edge_rb.py`):
  - All rows (base P(soft) 0.39, AUC of fa_tile75 0.853): t <= 0.16 flags 17.5 % (146 rows), P(soft | flag) 0.97,
    recall of soft 0.44. t <= 0.35 flags 98.9 %, P(soft | flag) 0.39 (the base rate: no information). t <= 0.14: flags
    8.4 %, P(soft) 1.00. t <= 0.18: 27.4 %, 0.86. t <= 0.20: 42.6 %, 0.68.
  - ISO 1600-5000 (599 rows, base 0.45): t <= 0.16 flags 23 %, P(soft) 0.97.
  - ISO >= 6400 (184 rows, base 0.30, AUC 0.647): t <= 0.16 flags 4.3 % (8 rows), P(soft) 1.00; t <= 0.18 drops to 0.65.
  - ISO < 1600: 50 rows, none soft; the 854 set cannot test this band.
  - The older JPEG-box `fa_tile75` (`merged_v2.csv`, mean 0.249) gives the same picture shifted: 0.16 flags 5 %,
    P(soft) 1.00.
- Verdict: keep 0.16. Replace the comment and the handoff rationale with the human-grade check above (P(soft | flag)
  0.97 at 17.5 % flagged). The badge is display only (`state` warn), so no score moves. Open: a low-ISO check needs soft
  frames below ISO 1600 (round-3 picks have some).

## 4. ResFiLM (`field/resfilm.py`, `models/resfilm_nano.onnx`)

What it feeds: `regdetail.apply` adds `rf_shift = rf_w x rf_term` to the Fusion Score logit beside the Green Detail and
Band Ladder shifts (`regdetail.py` about line 853), so it moves `mg_p`, levels and burst ranks. `rf_term =
clip(rf_delta / 0.25, -0.5, 0.5)`, `rf_w` up to 2.0: up to +-1.0 logit. `rf_delta = score - bl_norm = gate x delta_s`,
a residual over the burst-z-scored Band Ladder.

Training and validation (from `../resfilm/` and `../scratch/resfilm_models/`, `analysis-scripts/hiiso_rank/10_export_training.py`):

- Labels: the user's high-ISO Pair Rating picks (**human**), 23 series of 30 frames, tripod focus sweeps of static
  scenes, ISO 6400-51200, R5 Mark II only (the docstring and README name the R5 Mark II; the README also says "Dual Pixel
  RAW"). a and b per frame from `framenoise.measure_file` (the strip). 1108 judged pairs over 22 series, 5-fold by
  series.
- Out-of-fold result: pair accuracy 0.928 vs Band Ladder 0.921 (+0.007, n 1108, series-clustered: not significant;
  a rough binomial bound on a paired difference with a few % disagreeing pairs is +-0.013 before clustering). Top-pick
  0.943 vs 0.918 on 159 top events (+0.025, about 4 events).
- No test on set P, on wildlife bursts, on another body, or of the shipped combination (Green Detail + Band Ladder 5.27 +
  ResFiLM 2.0). `W_TERM` 2.0, `TERM_SCALE` 0.25 and the clip were set by hand; the gate copies Band Ladder's (L0 0.60,
  width 0.25), which the Band Ladder fit itself calls weakly determined (leave-one-burst-out L0 0.1-0.8).

Circularity: the Band Ladder weight was fitted on S00-S07 of the same high-ISO pick set, ResFiLM takes the Band Ladder
score as an input and was trained on the same picks, and no human pairs are left that neither saw. Any number on that
set is in-sample for the combination.

Z-score handling (`ResFiLMRanker.rank_burst`, `regdetail._eval_resfilm`):

- `bl_rel = (bl - mean) / max(std, 1e-6)`. Training series had 30 frames; runtime bursts have 2 to about 10. With 2
  frames bl_rel is always +-1 whatever the difference; with a flat Band Ladder the 1e-6 floor turns measurement noise into
  +-1 sd differences. The floor must be the Band Ladder measurement noise (its noise-only sd, calibrated offline), not
  1e-6.
- `bl_scores = np.where(np.isfinite(bx), bx, 0.0)`: bx is a sum of logs on an absolute scale, so 0.0 is not neutral; one
  frame without a reading becomes an outlier and moves every other frame's z. Use the burst median, or leave the frame
  out.
- `compute_z_noise` conditions on absolute ISO, a and b in DN. Those are camera-dependent: an R1 frame at ISO 12800 has
  a 17 and b 834 against the R5 Mark II's 31 and 7900, outside the training range. "Camera-independent gate" is true of
  the gate (Ln from `rb_sn`), not of the model. With the item-1 fallback b the model also sees b values it was never
  trained on (training used strip b).
- Not checked: the quincunx neighbour indexing of channel 2 (`g1_pad[:-2, :-2]` ... takes the (i-1, i) rows; the G2
  diagonal neighbours depend on the plane phase). Training and runtime share the code, so it is consistent, not
  necessarily the stated "unbiased quincunx Laplacian".

Verdict: revert from the score. Keep the code behind `MAGPIE_RESFILM` with default 0, or as a display-only row with
weight 0. Re-admission test: leave-one-series-out on the human high-ISO picks with the Band Ladder weight refitted in the
same folds (the combination, not ResFiLM alone), plus set P (human, 1219 pairs) where it must not lose; the std floor
and the NaN fix in; a validity gate that sets the weight to 0 when z_noise lies outside the training range. Kill if the
pooled pair-accuracy gain over Green Detail + Band Ladder has a burst-bootstrap 95 % CI that includes 0, or set P loses
more than 0.01.

## 5. noedge / overnoise made indicative (addfdec)

What changed: `rawgate.merged_inputs` no longer returns None on `no_edge`; `cppmodel.box_level` returns the Fusion level
whenever `mg_p` is finite; `track.measure` and `libview.merged_view` score a box with no edge tile. Missing `fa_p` and
`fa_tile75` take the training medians (`merged._z`).

Physics: the No-Edge Rule fires when no tile of the box passes the library's contrast-relative-to-noise test. That has
two causes: the subject is defocused (no steep edge exists), or noise hides the edges (at high ISO the test's threshold
rises). The median `fa_tile75` (0.2068, z = +0.05) asserts a typical crisp edge, which is the opposite of what the test
found; the true steepness of a no-edge box is below the detection limit, z about -1 to -2, which at Ln 0 is -1.3 to -2.7
in the logit (weight 1.33).

Numbers (derived from `merged.MAIN`, checked numerically): with every input at its median, p = 0.64 at Ln 0, 0.73 at
Ln 1, 0.77 at Ln 1.5 and 0.82 at the Noise Ceiling (Ln 2.09); the cuts are 0.82 / 0.45, so such a frame lands in the
middle level and at the ceiling on the sharp cut. The `merged.no_edge` docstring records the same failure ("scored near
0.45 and passed for unsure") as the reason the rule exists. Human record (knowledge base 5d): round-7 noedge frames,
mostly birds, rescue stratum 28 of 35 soft, `noedge_none` 15 of 15 soft; Eye-AF faces (spot 9) 19 of 24 sharp or mid.

At high ISO: `fa_tile75`'s weight falls to about 0 at the ceiling (1.33 - 0.67 Ln), so p there comes from the RAW terms
and the noise term with Ln clipped at `hi`: an extrapolation the 854 set has only a handful of rows for. The p is a
within-burst ranking signal at best; it is not a calibrated absolute level.

Verdict: fix (partial revert). Keep computing p for noedge / overnoise frames and use it for within-burst ranking and as
an indicative number; restore the `noedge` / `overnoise` level (no absolute level from imputed box inputs) in
`cppmodel.box_level`, `track.measure` and the subject path. If a level is wanted later, refit the model with a no-edge
indicator (fa_tile75 missing as its own term) on human-graded noedge frames (round 7, spot 9) rather than the median.

## Checked, derived, cited

- Measured here: Dark Strip presence (80 frames), b ratios and sigma_e per body / ISO; the weak-edge flag rates on the
  854 human grades; p of an all-median frame from `merged.MAIN`.
- Derived: b = (a sigma_e)^2 units; the logit cost of the median imputation.
- Cited: knowledge base sections 4, 5d, 5u, 5y; `notes/dark-strip-measurement.md`; `notes/2026-10-15-bl-weight-fit.md`;
  `../resfilm/SPEC.md`, `../resfilm/models/summary.json`.
- Not checked: ResFiLM channel-2 indexing; the ResFiLM CV numbers themselves (taken from its summary file).
