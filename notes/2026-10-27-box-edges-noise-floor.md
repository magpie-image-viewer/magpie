# Box Edges on dark boxes: the Noise Range Floor (merged34)

magpie, 2026-10-27. Owner: "we need to fix the dark boxes regardless". Problem and proposal: eagle,
`notes/eagle/2026-10-27-lowiso-stacks.md` section 2.5 (branch `eagle-lowiso-stacks`); the coherent-tile variant is eagle's
proposal 1 of `notes/eagle/2026-10-27-lowiso-algos.md`. Bulk outputs: `<magpie-data>/be-darkgate/`.

## 1. Mechanism and fix

- The library admits a pixel as a Box Edges candidate when its local range (11 x 11 max - min on the 2 x 2 binned grey) is at
  least 40 grey levels. On dark content the Scoring Tone's gain (up to x 260 on card3 st28) lifts noise that the demosaic and the
  Box Shrink left correlated over 1-1.5 px past that floor, so Box Edges read a constant x 1.5-1.7 (fa_tile75 0.31-0.35) on every
  frame of a focus sweep.
- Fix (`field/begate.py`, mode `nrf`): the two-pass Box Edges reads a per-sample floor max(40, NRF_K x sd), sd the noise sd that
  the frame's own noise line leaves in the binned scoring grey at the sample's grey level. sharplib `sharp_measure_tiles_nf`
  (half-grid IC_F32 map; additive, ABI 4; required export). The 160 px measurement (`fa_p`, `rb_es_q75`, `rb_tiles`) and the heat
  map are unchanged.
- The sd is measured, not modelled (`rawcrop.noise_patches`, `noise_range_floor`): 9 synthetic flat neutral patches (levels
  v / gain, v 0.002-0.8 after the tone gain) carry Gaussian noise of variance a D + read_var per plane (DN^2: the frame's noise
  line and Dark Strip), then go through the box's own steps (crxfast shrink with k, the luma demosaic, the Scoring Tone with the
  box's gain, a 2 x 2 bin). Mean grey and sd per patch, linear interpolation in grey. Fixed seed. About 6 ms a frame.
- NRF_K = 8.0 (units: multiples of the binned grey sd). Range of pure noise over its sd, through the real pipeline on 4 frames
  (ISO 100-4000, gains 4-262; `probe_lut.py`, independent seed, 384 px patches): pooled q50 4.9, q95 6.6, q99 7.5, q999 8.9;
  per-level q99 up to 8.4. K sits between the pooled q99 and the largest per-level q99. Agent derivation on synthetic noise, no
  labels, no named frame.
- A frame with no noise slope (no shrink plan) keeps the fixed floor.
- Variant `coh` (study switch `MAGPIE_BE_GATE=coh`, eagle's proposal 1): window mean (11 x 11 plane px) of the G1 x G2 product of
  Gaussian-derivative gradients (sigma 1 plane px), against the independent-noise null (sd from a m + read_var of each plane
  times a unit constant simulated once); a sample below z 3 gets an unreachable floor. About 170 ms a frame in numpy.

## 2. Pre-registered acceptance (eagle's note 2.5 / recommendation 2), agent labels on card3

Readings recomputed from the RAWs (`mh_score.py` on `<magpie-data>/lowiso-stacks/targets.json`), base main 650a7cc, new the
worktree with the be-darkgate sharplib build. Outputs `be-darkgate/low-{base,nrf,coh,both}/`, `cmp_low.py`, `d_eval.py`.

| Test | Result | Verdict |
|---|---|---|
| st27/28 lose the constant x | Box Edges on 20/20 -> 0/20 frames each; mean S k 6-16 57 -> 21, 52 -> 20 | PASS |
| st20/21 lose the constant x | 20 -> 2 and 20 -> 0 frames; mean S k 6-16 70 -> 36, 82 -> 46 (st21 is held up by the floor-pinned Cutoff with its content term; eagle's proposal 2, not in this change) | PASS |
| also | st15 20 -> 3 frames; st17 keeps 20, x goes from a constant 1.64 to a focus curve (2.15 2.06 1.94 1.83 1.80 2.09 2.22 2.35 on k 0-7) | - |
| flat residuals (eval_flat bins) within +-0.05 | largest bin move +0.021 (mid, sn >= 1.70); per stack st10 far_res -0.449 -> -0.396 (+0.053, ISO 4000, one frame k4 x 2.46 -> 2.61); every other flat stack unchanged | bins PASS; st10 0.003 over |
| st23-26 unchanged within +-0.05 | st23 and st26 unchanged; st24 k0-2 x 2.21 2.38 2.42 -> 2.34 2.71 2.78; st25 k0-1 2.00 2.63 -> 2.32 2.73; R52_5080 (st25 k2, x 2.40) loses Box Edges and is capped at 73.9 (Sharp -> Probably sharp) | **FAIL (deviation, see 4)** |
| synthetic correlated noise (corr 1-1.5 px, sd 8-16) no longer reads | fixed floor x 1.33-1.97, floor: no reading; blurred 60 -> 180 steps under corr noise sd 8 keep x within 0.02 (sigma 0.7-4 px) and 0.08 (sigma 8) (`synth_check.py`) | PASS |

`coh` (G1 x G2) gives the same picture: 96 level changes of 620 in both modes, identical level shares (3.9 / 16.3 / 16.6 / 63.2 against
10.2 / 18.2 / 14.7 / 56.9), st24 2.62, st25 2.41 and R52_5080 lost as well. Two independent tests of "is this contrast noise" drop
the same tiles. `nrf` is kept: equal effect at 6 ms instead of 170 ms, and eagle's review found the `coh` null calibrated for
white per-plane noise only (card3 is C-RAW). `coh` stays as a study switch.

## 3. Gate (owner labels), `mh_truth.py gate`, base main 650a7cc

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| Baseline (merged33) | 1135.5/1478 (76.83%) | 0 (0.00%) | 328/447 (73.38%) | 0 (0.00%) |
| Noise Range Floor (merged34) | 1138.5/1478 (77.03%) | 5 (0.34%) (+4, -1) | 329/447 (73.60%) | 1 (0.22%) |

- No set or ISO band has a paired CI below 0 (H +0.2 [+0.0, +0.6], C +0.3 [+0.0, +0.7], P +0.0, >= 6400 +0.3 [+0.0, +0.7]; scene
  bootstrap).
- Eye boxes 21/26 within one level (PASS), owner-sharp eyes Soft or worse 0/15: unchanged. Diagnostic cases unchanged (2-7, 9
  PASS; Case 8 FAILS as before). N: 132/134 within one level on the frames present, unchanged; in-burst graded pairs 77.2 ->
  77.4 %; one owner-soft frame moved likely -> soft. **Card rule not run**: the external SSD holding the card frames (and 65 of
  the 199 N frames) was not mounted, and levelcheck crashed on the empty card set for both trees.
- Level shares, six rated shoots (agent): 46.6 / 13.1 / 18.9 / 21.5 -> 46.5 / 13.0 / 18.8 / 21.6.
- R52_2706: unchanged, 100 Sharp, fa_tile75 0.241. Its floor map is 26-43 grey (median 38.5, under the fixed 40) and its 4 tiles
  also pass the coherence gate: neither test sees its contrast as noise.
- Credit and cap pathways (eagle's R2a, `r2a.py`; pair crops and six-shoot rows): mean dx = x_new - x_base +0.003 (C), +0.016
  (H), 0.000 (P), <= +0.008 per shoot; by noise bin -0.0003 (< 1.25), -0.0005 (1.25-1.70), +0.006 (>= 1.70). 12 frames read
  steeper by more than 0.05 (10 already at S 100; S up > 5 on 2: R52_0468 73.5 -> 77.9, an H crop 65.2 -> 70.3). 16 frames lose
  Box Edges: mostly sn_ref 8-12.7 (S falls), and R52_3291 (sn 1.65) and R52_1439 (sn 3.8) go 100 -> 73.9 by the existing
  no-Box-Edges cap; R52_9735 (x 0.94, sn 8.5) goes 76 -> 3.7.
- R2b by proxy: the u_geo stacks are the H frames; mean dx on them +0.016 (q95 +0.096), and +0.006 over every frame at
  sn >= 1.70, under the +-0.05 trigger for a BE line re-check. The refit rows themselves were not re-run.
- Speed: bif (116 frames, `af_field.py`, `taskset -c 0-3`, two interleaved runs) 33.8 / 34.9 s -> 34.4 / 37.6 s; the floor
  itself is about 6 ms a frame.

## 4. Deviation: st24 and st25

The +-0.05 rule assumed st23-26 were clean. At base, st24 (ISO 250) read sharper than st23 (ISO 100) at the same frame index
(2.21 2.38 2.42 against 2.59 2.92 2.83): a noisier stack reading sharper is the noise-steepness signature. Mean |x - x(st23)| over
k 0-2 was 0.44 (st24) and 0.44 (st25) at base, 0.17 and 0.23 with the floor (0.16 and 0.34 with `coh`). Caveat: frame indices of
two stacks do not match exactly (the AF re-acquires per stack), so this supports the reading, it does not prove it. R52_5080 is a
peak-region frame (agent reading); its RAW Edge Width 0.93 and cutoff 0.034 are close to st23 k2, which stays Sharp. Its loss is
partly the C-RAW over-strictness below. eagle accepts the deviation; it is not a pass of the pre-registered rule. Owner check
proposed: st25 k0-3 vs st23 k0-3 in the dark-content pick round (denoised RAW crops).

## 5. Model error and open items (eagle's review, real-frame probe, agent analysis)

- On far-defocused boxes the real 11 x 11 range over the synthetic sd is q50 5.5-6.2 / q99 8.2-9.7 on lossless RAW (H, ISO
  6400-51200; the model reads the noise 15-25 % low) and q50 2.7-5.2 on C-RAW card3 (the model reads it up to 1.8x high on
  tone-lifted boxes, an effective K of 9-14 real sd; cause guessed: C-RAW quantisation of the fine levels). In-focus lossless
  high-ISO boxes (7 frames): x +0.00..+0.03, no reading lost.
- Frames with no shrink plan (no finite positive noise slope, or a bad Dark Strip) keep the old fixed floor and the old bug.
- Open: take the sd from the frame's own box instead of synthetic white noise (for example the library's flat-block grain
  table, rescaled per frame); a C++ port of `noise_patches`; the heat map and the Library View debug measure still show the
  fixed floor.
- Separate follow-up (eagle's proposal 2): censor the Spectral Cutoff where c_zc < 1 and at its 0.0078 floor (st21).

## 6. Commands

- `<magpie-data>/be-darkgate/run_low.sh`, `run_modes.sh nrf coh both`; `cmp_low.py low-base low-nrf`; `d_eval.py <dir> flat`.
- `mh_truth.py gate --base <main> --tree <worktree> --out <magpie-data>/be-darkgate/gate --shares`, then `mh_truth.py levels
  --sets eye,diag,n` for both trees (`gate/levels2/`); `r2a.py gate`; `probe_lut.py`, `probe_frame.py`, `synth_check.py`.
