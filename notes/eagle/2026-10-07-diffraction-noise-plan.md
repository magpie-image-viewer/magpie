# Diffraction and noise in every sharpness reading: plan (eagle, 2026-10-07)

The user's request: "We need all algos corrected for the diffraction, and we need all of them to know about the noise
ratios and integrate them." The user's context: "A lot of the hardest shots that I took are at like F/10 to F/14, JPEG
rated none of them sharp iirc, but RAW recovered enough."

This is a design. It changes no runtime code. The Edge Spread spike (`rawedge-es`: `es_dn`, `es_ex`, `v1_dn` on the 839
frames) is running separately and is referenced, not duplicated.

Label source for every number in this note: the user's own grades on the 854 set (**human**), unless marked otherwise.
Prototype: `notes/eagle/proto/2026-10-07-diffraction-otf.py`.

## 0. Answer first

- The user's memory is right. Among the 184 frames the user graded sharp at f/10, **none** reach J5 >= 0.9 (25 % do at
  f/7.1). At f/10 and ISO >= 6400, J5 >= 0.7 holds for only 13 % of the user's sharp frames. RAW Detail (v1) keeps
  AUC 0.909 at f/10 against 0.873 at f/7.1. The Fusion Score keeps 0.934.
- The data has no frame above f/10. Every f/10 frame is the RF100-500 with the 1.4x extender at 700 mm. N, the
  extender, the focal length and partly ISO are one variable in this set. Nothing here can tell a diffraction effect
  from an extender effect.
- Recommendation: do both, layered.
  1. A physical correction inside each reading, with no fitted parameters. N_eff and pitch come from the file. Widths
     subtract the Airy sigma in quadrature. Spectral ratios subtract the log of the exact polychromatic MTF^2 ratio.
     The reading then means the same thing at f/4 and at f/14.
  2. Noise awareness inside each reading, as a variance that carries the 1/MTF^2 noise gain. A corrected value at
     f/14 and ISO 12800 is honest about how little it knows.
  3. The Fusion Score gets at most two new weights: a diffraction covariate and its interaction with the noise level
     Ln. Both are fitted leave-one-burst-out and kept only if they pass the kill criteria in section 5.
- The physical correction will not change any AUC inside one N band, because it is a monotone map there. It changes
  the pooled ranking across N bands, the levels, and the display. The measured gap sits in one cell (f/10, ISO >= 6400).
  There, an oracle N offset lifts J5 from 0.590 to 0.813, but that cell has only 18 frames graded not sharp.
- The Defocus Map is not used and is excluded by the user. The Lens Floor (median Defocus Map sigma) and the research
  reading e3 (the Defocus Map on RAW grey) go with it. Nothing in the rating path depends on them.

## 1. Inventory of the sharpness readings

For each reading: the equation as the code computes it, its noise estimate, and whether it sees N, focal length (f)
or pitch.

### Runtime: rating path (levels and Fusion)

- **fa2 / fa_p (JPEG focus probability)**: `field/focus_abs.py:20,77-78`.
  - Equation: p = logistic(B0 + B_TILE tile75 + B_HF hf_snr + B_ISO log2(ISO/1600)), with B0 -6.2068, B_TILE
    19.9578, B_HF 0.6478, B_ISO 0.2835 (fitted on 250 frames, MODEL_V `fa4c`).
  - tile75 (= `fa_tile75` = sharplib `es_q75`) is the 75th percentile over tiles of the edge steepness
    median(|grad| / local range) over the top 10 % of gradients.
  - hf_snr = log(E_DoG per px / (sn^2 dog_norm)), from sharplib `src/kernels_impl.inl:1436-1462`.
  - Noise: fa_sn = `noise_sigma` (`focus_abs.py:479`), the noise sigma of the flattest quarter of 16 px blocks.
    It enters only through hf_snr and through the ISO term.
  - Sees N, f or pitch: none.
- **Detail Contrast (library model, `lib_p`)**: `field/cppmodel.py:44-60`, MODEL_V `lib3g16c`.
  - Equation: z = b0 + b_es es_c50 + b_es2 es_n50 + (b_ob ob_q25 | ob_missing), with b0 -0.76648, b_es 122.118,
    b_es2 -127.620, b_ob -0.81939, ob_missing -0.96942.
  - es_c50 / es_n50 (sharplib `src/kernels_impl.inl:1390-1401`): the mean over 4 grid offsets of the median over
    tiles of sqrt(mean((|grad G_0.5|^2 - grain) / range^2)) over the top 10 % gradients.
  - ob_q25 (`kernels_impl.inl:~1575-1592`): the weighted 25th percentile of a two-scale Gaussian edge width,
    sb = sqrt((sc^2 - r^2 sf^2) / (r^2 - 1)), with r the fine/coarse gradient peak ratio after noise-bias
    subtraction, on half-res JPEG grey.
  - Noise: the grain energy, the flat-block median of each operator divided by the JPEG noise level function. It is
    capped at 4.0 x an R5 Mark II NR-off ISO prior table (sharplib `src/grain.cpp:35-52,115-127`). There is no ISO
    term (b_iso = 0, `model.cpp:95`).
  - Sees N, f or pitch: none. The only optical constant in sharplib is the pixel aperture 1/12 in `defocus.cpp:15`.
  - The subject variant (`SUBJECT_COEF`, `cppmodel.py:254-261`) has the same form.
- **J5 (JPEG-only Fusion)**: `field/merged.py`. logit = 0.63737 + 0.50009 z(fa_p) + 1.12210 z(fa_tile75). No noise
  term. Sees no N.
- **RAW Detail v1 (`lum_r2post`, `lum_z2_log10`)**: `field/rawfeat.py:236-262`.
  - Cross spectrum Re(F_G conj(F_RB)) on the full-res zero-filled grid, in cycles per sensor px, diamond-limited.
  - r2 = log10(S_B2 / S_REF), with REF bins 0.05-0.10 and B2 bins 0.15-0.25 cycles per px (`rawfeat.py:66-70`).
  - Noise: per-bin n_k = (a mean + ob_var) w24 and vpb = (nG1 + nG2)(nR + nB). Here a comes from the NOISE_A table
    (R5 Mark II only, `rawfeat.py:75-91`) and ob_var from the Dark Strip. z2 and zr are the band SNRs. The variance
    is v = (1/max(z2,0.3)^2 + 1/max(zr,0.3)^2) / ln10^2.
  - Bayesian shrinkage: post = (r2/v + PRIOR_R/PRIOR_VAR) / (1/v + 1/PRIOR_VAR), with PRIOR_R -1.5 and PRIOR_VAR
    0.25. lum_z2_log10 = log10(max(z2, 0.3)).
  - It is the only rating reading with a full noise model and a variance.
  - Sees N, f or pitch: none.
- **Fusion Score (`merged5`)**: `field/merged.py:10-20,66-110`.
  - logit = w0 + sum_i w_i z_i + sum_i w'_i z_i Ln + w_N Ln, with Ln = clip(log2(fa_sn / s0), lo, hi).
  - Constants: s0 2.65893, lo -0.39491, hi 1.31925, bias 0.12998, w_N 0.38838.
  - Terms (w, w'):
    - fa_p (0.0980, -0.7099);
    - fa_tile75 (1.0991, -0.3824);
    - lum_r2post (1.2595, 0.5148);
    - lum_z2_log10 (0.2661, 0.6612).
  - Fitted on 804 rows at ISO >= 1600.
  - Noise: through Ln, which moves weight from JPEG to RAW as noise rises. Sees N, f or pitch: none.
- **Noise Gate and Noise Anchor**: `field/rawgate.py`, GATE_V `g5`, CAL_V `na1`. They decide whether to trust RAW
  over JPEG from fa_sn: ANCHOR_T 2.3, reference ln fa_sn = 0.7733 + 0.3821 ln(ISO/1600). They are keyed by Model,
  HighISONoiseReduction, PictureStyle and Sharpness. Not a sharpness reading, but they decide which reading is shown.
  Sees no N.
- **Edge sharpness (`field/sharp.py:105-118`)**: es = median(|grad| / local range) over the top 10 % of gradients.
  FLOORS 25/40/60, K_RANGE 21. No noise term. Sees no N.

### Runtime: display only

- **Blur Meter (`field/blurmeter.py`)**: motion La - Lc, where Lc is softness from any cause. NOISE_K 3.0 sets a
  noise floor. Sees no N.
- **Blur grades (`field/blurscale.py:136-142,157-189`)**: `airy_px` = 2.44 x 0.55 x N / pitch, the Airy **disc
  diameter**. With N_eff = N(1 + m), the grade says "diffraction limit" when the diameter exceeds the Sharp limit
  (LIMITS_PX 1.5/3.0/6.0 diameters, line 39). This is the only place outside the Lens Floor that sees N, f and pitch.
- **Library View cards: Band Detail, Texture Map and Grain Budget (`field/libview.py`)**. They use the sharplib grain
  energies and GRAIN_K. Sees no N. The JPEG edge measure comes from sharplib `sharp_measure_debug_u8`.
- **Defocus Map, Defocus Cue, Defocus View, Lens Floor**: not used, excluded by the user.
  - The Lens Floor (`field/lensfloor.py`, CAL_V `lf2`) derives from the Defocus Map. It uses a second Airy
    convention, the sigma 0.42 x 0.55 x N_eff / pitch (`lensfloor.py:23-24,62-68`).

### Research (`analysis-scripts/rawnoise/`)

- **v2 (`rawdetail_v2.py`)**: the G1 x G2 cross spectrum, with FINE 0.0125, REF_BINS 4-7, HI_BINS 12-18 and Z_DET 3.
  Its states are detail, lowsnr and nodetail. Noise: a per-frame a from the quincunx residual, the best noise model
  in the record. Sees no N.
- **n4 (`v3n/v3n.py`)**: v-type readings on 128 px subtiles (hop 64), keeping the SUB_Q 0.75 quantile of the
  subtiles with z >= 3. Sees no N.
- **Edge readings (`edge/edge.py:403-419`)**:
  - e0 / e1: fa_tile75 on RAW grey or denoised grey;
  - e2: minus the median erf sigma (a width in sensor px);
  - e3: the Defocus Map on RAW, excluded by the user.
  - Noise: e1 uses the Bayer Denoiser; e2 has a noise-bias guard. Sees no N.
- **es_dn, es_ex, v1_dn**: in the running `rawedge-es` spike. Not inventoried here.

Summary: no reading in the rating path sees N, focal length or pitch. Noise-aware readings, best first:
- v1: a full per-bin model and a variance;
- the Fusion Score: an Ln interaction;
- Detail Contrast: grain subtraction, capped by an R5 Mark II table;
- fa_p: hf_snr and an ISO term;
- J5 and sharp.py: none.

## 2. The correct correction per reading

### Model

Observed image = scene * PSF_defocus * PSF_motion * PSF_lens * PSF_diffraction * PSF_OLPF * pixel box, then
noise, then (JPEG only) demosaic, NR and sharpening. In frequency terms, at frequency f in cycles per sensor px:

    S_obs(f) = S_scene(f) * |H_focus(f)|^2 * |D(f; N_eff, pitch)|^2 * |H_sys(f)|^2 + N_noise(f)

The diffraction MTF D of a circular pupil, at nu = f lambda N_eff / pitch_um (f converted to cycles per um, times
lambda N_eff), is:

    D(nu) = (2/pi)(acos nu - nu sqrt(1 - nu^2))

It is averaged over 450-650 nm. The Gaussian-equivalent Airy sigma is s_airy = 0.42 lambda N_eff / pitch, with
lambda 0.55 um.

What sharpness readings should report is H_focus, the user's question "is the subject in focus", with the
diffraction term removed. Two facts set the form of the correction:

- The exact D falls about linearly near zero frequency; the Gaussian falls quadratically. Spectral readings must use
  the exact polychromatic D. The Gaussian under-predicts the v1 shift by 2x at f/5.6 (section 4 numbers).
- Dividing a spectrum by D^2 multiplies its noise by 1/D^2. A corrected reading gets noisier with N, so its variance
  must carry that gain.

Numbers for the R5 Mark II (pitch 4.39 um, from FocalPlaneXResolution 5773.08 per inch), from the prototype:

| N | s_airy (px) | disc diameter (px) | D(0.2 cyc/px) | delta_r2 exact | delta_r2 Gaussian |
|---|---|---|---|---|---|
| 5.6 | 0.295 | 1.71 | 0.822 | -0.111 | -0.054 |
| 7.1 | 0.374 | 2.17 | 0.775 | -0.146 | -0.086 |
| 10 | 0.526 | 3.06 | 0.684 | -0.221 | -0.169 |
| 14 | 0.737 | 4.28 | 0.563 | -0.342 | -0.325 |

The in-focus floor, sqrt(OLPF 0.5^2 + pixel 0.29^2 + s_airy^2), is 0.69 px at f/7.1, 0.78 px at f/10 and 0.94 px at
f/14. The OLPF value is inferred, not published by Canon.

Checks against the data (sharp-frame medians, user's grades, R5 Mark II):
- f/7.1 to f/10, v1 r2: predicted -0.075 (exact), observed -0.062.
- f/7.1 to f/10, ob_q25 width ratio: predicted 1.137 (floor ratio), observed 1.16.

Both observed shifts include the 1.4x extender's own MTF loss and a higher median ISO (3200 against 1600), so the
agreement is suggestive, not proof.

### Per reading

- **v1 (RAW Detail)**.
  - Correction: r2_c = r2 - delta_r2(N_eff, pitch), where delta_r2 = log10(<D^2>_B2 / <D^2>_REF), with
    ring-weighted band means over the code's own bins.
  - Noise: the noise floor n_k is unchanged, because noise is added after the optics. The band SNRs z2 and zr already
    measure the post-diffraction signal, so v already contains the diffraction noise penalty. No extra variance term
    is needed: the correction is a deterministic shift of the mean only.
  - The prior PRIOR_R -1.5 is a prior on the in-focus r2 and should move with the correction. Either apply the
    correction to rhat before the posterior with the prior unchanged (preferred: the prior then means "corrected r2"),
    or shift the prior by delta_r2.
  - Cost: one table lookup per frame.
- **lum_z2_log10 (v1 band SNR)**: this is a detection SNR, not a sharpness. It should **not** be corrected. A frame at
  f/14 and ISO 12800 truly has less detectable detail; the Fusion should know that, through its weight, not have it
  hidden. Its expected in-focus value does fall with N, by log10 <D^2>_B2 / 2, so the Fusion covariate (below) absorbs
  it.
- **Width readings (ob_q25, e2, the rawedge widths)**: s_c = sqrt(max(s^2 - s_airy^2, s_min^2)), with s in sensor px.
  - ob_q25 is in half-res JPEG px: convert s_airy by the factor 0.5.
  - Variance: var(s_c) = (s / s_c)^2 var(s). This grows without bound as s approaches s_airy, so floor s_min at the
    pixel-plus-OLPF sigma (about 0.58 px) and report the propagated variance.
  - JPEG caveat: in-camera sharpening (Fine Detail, Sharpness 4 on the user's files) narrows the edge by an amount
    that depends on the edge's own width. The JPEG width is not a linear system output. The quadrature subtraction is
    a first-order model there and must be checked per PictureStyle and Sharpness (section 5, test T3).
- **Steepness readings (fa_tile75, es_c50, es_n50, sharp.py es)**: for a Gaussian edge of sigma s px, the steepness is
  max|grad| / range = 1 / (sqrt(2 pi) s). The library computes it after a Gaussian 0.5 prefilter, so
  s_tot^2 = s^2 + 0.25.
  - Correct in the width domain: s = sqrt(1/(2 pi es^2) - 0.25), then s_c as above, then map back.
  - Steepness readings are medians and percentiles over noisy tiles. The mapping is exact only per tile, so apply it
    per tile in sharplib, or accept it as a monotone approximation on the pooled value.
  - Noise: es_c50 already subtracts grain from |grad|^2. The diffraction correction amplifies the residual grain
    error by d s_c / d s = s / s_c. Carry that factor into the tile weight.
- **hf_snr / fa_p**: hf_snr is a band energy over noise, like z2. As with lum_z2_log10, keep the measured value. The
  physical part is the DoG band mean of D^2, which the fa_p logistic should see as an offset:
  hf_snr_c = hf_snr - ln <D^2>_DoG.
  - fa_p is a fitted model on 250 frames with an ISO term. Its retrain (with the offset as a fixed term, not a free
    weight) belongs to the Fusion step, not to a separate fit.
- **Detail Contrast (lib_p)**: a linear model of es_c50, es_n50 and ob_q25. Feed it corrected inputs (above) with
  its coefficients frozen, then check calibration. A refit happens only if the frozen-coefficient version fails T2.
- **J5**: a linear model of fa_p and fa_tile75. Same rule: corrected inputs, frozen coefficients.
- **Fusion Score**: see section 3.
- **Noise Gate and Noise Anchor**: these choose RAW against JPEG by noise. Diffraction lowers the JPEG detail SNR the
  same way noise does. Add a second trigger: show RAW when the JPEG's expected band SNR, scaled by <D^2>_DoG, falls
  below the anchor. In practice, f/10 at ISO >= 3200 should prefer RAW. This is the cell where the user saw JPEG fail.
- **Blur grades (display)**: unify the Airy convention to the sigma 0.42 lambda N_eff / pitch, and compare widths in
  quadrature, not with max().
- **v2 / n4 (research)**: the same band correction as v1, with their own bin edges. v2's per-frame noise slope a is
  the model the runtime should adopt (section 6, step 5).

## 3. Architecture: correct inside each reading, Fusion covariates, or both

### Data budget (854 set, user's grades)

All frames are from the EOS R5 Mark II. N values: 5.6 (20 frames), 7.1 (529), 10 (305).

The f/10 frames:
- All 305 are RF100-500 with the 1.4x extender at 700 mm (EXIF FNumber already includes the extender factor).
- They come from 11 bursts.

Counts:
- N >= 10: 305 frames (184 sharp, 121 not sharp).
- ISO >= 6400: 201 frames.
- Both: 110 frames (92 sharp, 18 not sharp), in 4 bursts.
- No labelled frame is above f/10, so f/11-f/14 has no data.

Cells by N and ISO band:

| Cell | Frames | Sharp | Bursts | J5 >= 0.9 among sharp | J5 >= 0.7 among sharp | Fusion >= 0.9 among sharp | median fa_sn |
|---|---|---|---|---|---|---|---|
| f/7.1, < 1600 | 50 | 50 | 4 | 0.98 | 1.00 | 1.00 | 1.86 |
| f/7.1, 1600-5000 | 392 | 236 | 24 | 0.13 | 0.71 | 0.47 | 2.75 |
| f/7.1, >= 6400 | 87 | 39 | 8 | 0.08 | 0.64 | 0.31 | 4.08 |
| f/10, 1600-5000 | 195 | 92 | 7 | 0.00 | 0.50 | 0.32 | 3.48 |
| f/10, >= 6400 | 110 | 92 | 4 | 0.00 | 0.13 | 0.38 | 4.84 |

### AUC per N band (sharp vs not sharp, burst bootstrap)

| Reading | f/7.1 | f/10 | f/10, ISO >= 6400 |
|---|---|---|---|
| J5 | 0.904 [0.846, 0.935] | 0.729 [0.596, 0.907] | 0.630 |
| fa_p | 0.845 | 0.722 | not run |
| fa_tile75 | 0.875 | 0.724 | not run |
| es_c50 | 0.886 | 0.673 | not run |
| ob_q25 | 0.805 | 0.576 | not run |
| lib_p | 0.859 | 0.665 | not run |
| v1 | 0.873 | 0.909 | 0.873 |
| Fusion | 0.918 | 0.934 | 0.849 |

At f/10 and ISO 1600-5000, the JPEG readings hold up: J5 0.896, fa_p 0.896. The JPEG loss is in the f/10, ISO >= 6400
cell, where diffraction, noise and in-camera NR compound.

### Oracle N offset

The oracle adds c x sd x [N = 10] to each reading and picks the best c. It is the upper bound for any correction that
depends on N alone.

Pooled over ISO:
- J5: 0.834 to 0.848;
- lib_p: 0.787 to 0.806;
- Fusion: 0.921, unchanged;
- v1: 0.884, unchanged.

ISO 1600-5000: no gain for any reading.

ISO >= 6400:
- J5: 0.590 to 0.813 (c = +1.85 sd);
- fa_tile75: 0.576 to 0.792;
- es_c50: 0.651 to 0.827;
- ob_q25: 0.661 to 0.799;
- lib_p: 0.652 to 0.848;
- Fusion and v1: unchanged.

The oracle needed the large offset only at high ISO. A pure-diffraction offset would be the same at every ISO. The
JPEG failure is therefore an N x noise interaction (diffraction lowers the signal, then in-camera NR at high ISO
removes the weakened fine detail), not diffraction alone. That is the physical reason for the coupled SNR treatment
below.

### Argument

- **Inside each reading (physical, zero fitted parameters)**:
  - For: the reading means the same thing at f/4 and f/14, which is the user's request. It needs no labels, so it
    works at f/11-f/14, where there are no labels. It cannot overfit.
  - Against: it will not fix the noise interaction above, because that comes from in-camera NR, which has no closed
    form. It moves no AUC inside an N band.
- **Fusion covariates (fitted)**:
  - For: they can learn the N x noise interaction.
  - Against: 305 f/10 rows in 11 bursts, 18 not-sharp frames in the critical cell, one N value above 7.1, and that
    value fully confounded with the extender. A free N weight fitted here learns "extender at 700 mm", not diffraction.
    It would extrapolate unknown to f/14 or to a bare lens at f/10. Each extra weight costs about one burst's worth of
    information.
- **Pick: both, layered, with the fitted part tiny and physically shaped.**
  1. Correct inside each reading (section 2). These are the inputs the Fusion sees.
  2. Give the Fusion one covariate with a physical shape instead of a raw N, for example
     G = log10 <D^2>_B2(N_eff, pitch), the expected loss of fine-band signal. Optionally add one interaction G x Ln.
     G exists for any N, pitch or body, so f/14 extrapolates along a physical axis, not along "extender yes or no".
  3. Prefer replacing the interaction with an SNR feature: the predicted fine-band SNR after diffraction,
     ln(z2_expected) = ln z2 + G ln 10. This uses no new weight beyond what Ln already has.
  4. Fit leave-one-burst-out only. Keep a term only if it passes T4 (section 5). Report the weight with a burst
     bootstrap CI. If the CI crosses 0, drop the term.

## 4. Sources of pitch, s0 and N from the file

- **N**: EXIF FNumber (`field/meta.py`).
  - Verified on a user file: an RF100-500 at f/7.1 with the 1.4x extender reports FNumber 10, MaxAperture 7.1 and
    TargetAperture 7.1. Canon EXIF FNumber therefore already includes the extender factor. Do not multiply by the
    Extender tag (`field/fastmeta.py:47`).
  - Use Extender only as a label for the confound check.
- **Magnification m**: thin lens, m = f / (s - f), where s is the focus distance (`fd_mm`). `field/optics.py:129-146`
  returns it only when s >= 4f, and `n_eff` (`optics.py:149-152`) returns None when m is unknown.
  - Proposed change: when m is unknown, use m = 0 (N_eff = N), and flag it. At bird distances (700 mm at 20 m), m is
    0.036 and the correction changes by under 4 %. Returning None needlessly drops the whole correction.
  - For macro (m > 0.1), N_eff = N(1 + m) matters: at 1:1 it doubles N. Canon reports the focus distance coarsely, so
    flag m > 0.25 as uncertain.
- **Pitch**: `field/optics.py:110-114`, pitch = 1000 x diagonal / hypot(w, h).
  - The diagonal comes from FocalPlaneDiagonal, or from EXIF FocalPlaneXResolution / FocalPlaneYResolution and the
    resolution unit.
  - On the user's R5 Mark II, FocalPlaneXResolution is 5773.08 per inch, so the pitch is 25400 / 5773.08 = 4.40 um.
    Canon's specification gives 4.39 um.
  - crxfast `meta(extra=True)` returns the focal-plane resolution (`fastmeta.py` docstring), so no exiftool is
    needed.
- **s0 (the in-focus floor without diffraction: OLPF plus pixel aperture)**: not in any file.
  - Measure it per body: the median corrected width of the sharpest decile of frames the user graded sharp at the
    lowest N available.
  - Until then, use 0.58 px (OLPF 0.5, inferred, plus the pixel box 0.29), stated as a temporary assumption.
  - The correction itself does not need s0. Only the floor s_min and the display floor do.
- **lambda**: fixed at 0.45-0.65 um, uniform. This is physics, not a camera table.
- **Unknown values**:
  - Unknown pitch or N (a manual lens, a lens adapter with no electronic contacts): no correction. The reading is
    flagged `diff=none`, so the Fusion uses G = 0, which means "assume no diffraction loss".
  - Never fill these from a table of lenses.

## 5. Test plan (for sparrow spikes)

Common protocol:
- Data: the 854 set, target a (sharp vs not sharp), human grades.
- AUC: burst bootstrap with 2000 resamples, and paired differences on the same bootstrap draws.
- Bands:
  - ISO: < 1600, 1600-5000, >= 6400;
  - N: <= 5.6, 5.6-10 (exclusive), >= 10. The middle band is nearly empty in the 854 set, so report counts.
- Every table reports row counts and burst counts per cell.

Tests:

- **T0, metadata column.** Add `n_eff`, `pitch_um`, `extender` and `diff_G` to the spike's frame table from EXIF.
  Check that every f/10 row carries the extender.
- **T1, physical correction of v1 (Python, research).**
  - Recompute `lum_r2post` with r2_c = r2 - delta_r2 before the posterior.
  - Expected: no AUC change inside an N band (identity check, |delta AUC| < 0.002). The pooled paired difference may
    rise slightly.
  - The sharp-frame medians at f/7.1 and f/10 should agree within their CI: the shift falls from -0.062 to about
    +0.013.
  - Kill: pooled paired AUC change below -0.005, or the median shift reverses sign by more than its CI (over-correction).
- **T2, width correction of the JPEG readings (Python on the returned features first, no sharplib change).**
  - Correct ob_q25 and es_c50 / fa_tile75 through the width mapping, freeze the coefficients of J5 and lib_p, and
    recompute.
  - Report the pooled AUC, the level reach per cell (the cell table above), and level purity (the fraction graded
    not sharp among frames at level >= 0.9) per cell.
  - Win case: f/10 sharp frames reach J5 >= 0.9 at a rate close to f/7.1 at the same ISO, without purity loss.
  - Kill: purity at f/10 drops by more than 5 points, or the pooled AUC falls.
- **T3, sharpening check.**
  - Predict the f/10 ob_q25 and es medians from the f/7.1 medians through the quadrature model, per PictureStyle and
    Sharpness.
  - If prediction and observation differ by more than 2x the observed shift, the JPEG width model is wrong for that
    style. In that case use an empirical per-setting shift, keyed like the Noise Anchor.
- **T4, Fusion add-on.**
  - Refit merged5 leave-one-burst-out with (a) G, (b) G and G x Ln, (c) the predicted-SNR feature, each on the
    corrected inputs.
  - Report the paired AUC against merged5:
    - pooled;
    - in the f/10, ISO >= 6400 cell (18 not sharp, so wide CI);
    - in the f/7.1 cells (must not drop).
  - Keep a variant only if:
    - the pooled CI lower bound is >= -0.003;
    - the f/10 high-ISO paired difference is > 0;
    - the f/7.1 AUC drops by no more than 0.005;
    - the weight CI excludes 0.
- **T5, extender confound check.** Without frames at f/10 on a bare lens, the only tool is the shape of the effect.
  - Diffraction predicts a band shift that grows with frequency in the exact D shape (section 2). An extender adds
    aberration that typically harms high frequencies more steeply.
  - Measure the shift of the sharp-frame spectrum ratio per bin (0.05-0.25 cyc/px) between f/7.1 and f/10, and fit
    D_10^2 / D_7.1^2 against a free curve. A large misfit at the top bins points to the extender.
  - Ask the user for bare-lens f/10-f/14 frames (open questions).
- **T6, round-3 picks under the user's agreement rule.**
  - 119 rows: 10 at f/10 (4 at ISO >= 6400), 65 at f/7.1, the rest from f/5.6 to f/9. Recount after the path fix.
  - Report the agreement of each corrected reading against the uncorrected one, with all readings that agree with the
    pick counted as right.
  - The f/10 rows are too few for a verdict. Report them, do not decide on them.
- **T7, Noise Gate trigger.** With the diffraction-scaled SNR trigger, count how many f/10, ISO >= 3200 frames switch
  to RAW, and report the AUC of the shown reading in that cell before and after.
- **Edge Spread spike (`rawedge-es`)**: when it reports, run its widths through the same quadrature correction (T2
  rules). Do not re-run its features.

Version constants each runtime change bumps (rules in `docs/viewer/DEVELOPMENT.md:23-46`):
- v1 band correction in `field/rawfeat.py` and its C++ twin: CACHE_V (per-frame features change), and MODEL_V
  `merged5` to `merged6` if the Fusion is refit.
- Fusion covariate: MODEL_V `merged5` to `merged6`.
- JPEG width correction:
  - in sharplib: sharplib's own model version, and the Python MODEL_V `lib3g16c` (Detail Contrast) and `fa4c`
    (fa_p);
  - in Python on the returned features: only the Python MODEL_V values.
- Noise Gate trigger: GATE_V `g5` to `g6`.
- Blur grade Airy unification: display only, no version, but update `docs/viewer/ALGORITHMS.md`.
- A new metadata column (`n_eff`, `pitch_um`): CACHE_V, if rows are cached with it.
- New algorithm names go into `docs/viewer/ALGORITHMS.md`, marked *(proposed)*. Suggested names: "Diffraction
  Correction" (the in-reading correction) and "Aperture Covariate" (the Fusion term).

## 6. Order of work, and the split between sharplib and Python

1. **T0 and T1 (Python, research only).** Metadata columns and the v1 band correction in the analysis scripts. Cheap,
   no runtime change, and it tests the exact-MTF model on the data.
2. **T2 and T3 (Python, research only).** JPEG width correction on the returned sharplib features. This decides
   whether the JPEG side can be corrected at all, given in-camera sharpening.
3. **T4 (Python).** The Fusion add-on, leave-one-burst-out. If it passes, it is the first runtime change:
   `field/merged.py`, MODEL_V `merged6`.
4. **Runtime v1 correction.** `field/rawfeat.py` and its C++ twin, kept bit-identical, with CACHE_V. The noise model
   is unchanged.
5. **JPEG correction in sharplib (C ABI)**, only if T2 shows that per-tile correction beats the pooled
   approximation.
   - Pass n_eff and pitch_um into the measure call through a new struct field. This means an ABI bump, or a new
     export probed with `hasattr`.
   - Apply the width mapping per tile before the medians.
   - Otherwise, keep the correction in Python on the returned features, with no ABI change.
6. **Noise Gate trigger (T7)** and the Airy unification in `field/blurscale.py` (display).
7. **Noise model per frame.** Replace the R5 Mark II-only NOISE_A table in `rawfeat.py` and the R5 Mark II grain prior
   in sharplib `grain.cpp:41-49` with per-frame measurements: the quincunx a of v2 and the Dark Strip b.
   - This is the "all algorithms know the noise" half of the request.
   - It matters for every other body, and it lets the diffraction-scaled SNR be computed for any camera.

Split:
- Python: everything that is a per-frame scalar from metadata (G, delta_r2, s_airy), the Fusion, the Gate, and the
  display.
- sharplib: only per-tile corrections inside its medians, and a per-frame grain prior. No lens or body tables go into
  sharplib. It receives numbers.

## 7. Open questions for the user

- Where are the f/11-f/14 shots? None are in the graded set. Grading about 100 of them, with some at f/10-f/14 on a
  bare lens, is the only way to separate diffraction from the extender and to test anything above f/10.
- Which lens and extender combinations are used at f/10-f/14: 100-500 with the 1.4x or 2x, 70-200 with the 2x, a bare
  lens stopped down?
- Is Canon's Digital Lens Optimizer or Diffraction Correction ever on? On the file checked, the Digital Lens Optimizer
  was off. If it is on, the JPEG is already partly deconvolved and the JPEG correction must be skipped for those
  frames.
- Should the JPEG levels be calibrated per N, so that a sharp frame at f/10 is called sharp even though its JPEG is
  softer, or should the level stay a statement about the JPEG as it looks?

## 8. Decisions (2026-10-07)

- The user defines a level, JPEG and RAW alike, as "the frame physically can not be any sharper than this".
- After the T0-T3 spike (`analysis-scripts/rawnoise/diffr/`), the user chose the full ("abs") correction: the whole
  diffraction term is removed, not only the part above f/7.1. Its purity loss at N >= 10 (6 % of frames at level
  >= 0.9 graded not sharp, against 0 % stored) is to be corrected elsewhere, first in the Fusion refit (T4).
- Canon Digital Lens Optimizer and Diffraction Correction are never on (user).
