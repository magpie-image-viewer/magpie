# Readings that can rank frames at ISO 12800-51200 (R5 Mark II, fixed zone)

eagle, 2026-10-14. Design only, no runtime change. Labels quoted are PHYSICAL blur-disc labels from the focus distance
(agent-made), not the user's ratings. Prototype: `notes/eagle/proto/2026-10-14-extreme-noise-bands.py` (run it; numbers
below are its output unless marked).

## 1. Answer

- Ranking at extreme ISO is not mainly a noise problem; it is a **band** problem. In a fixed 288 px zone, the coarse
  octaves (0.016-0.06 cycles per sensor px) still carry signal far above the noise at ISO 51200. They rank blur steps
  from 6 to 45 px with pair accuracy about 1.0 (model). The fine octave (0.125-0.25), which Green Detail (`gd_z`) uses,
  ranks 1-6 px well (0.95 at 25600, 0.76 at 51200, 288 px) and goes flat above about 9 px. Most ladder pairs are large-blur pairs, so `gd_z` scores 0.59-0.70 on all pairs while it wins
  on the pairs under 6 px. `box_std` is the mirror image: a low-band contrast reading.
- Pick 1: **Band Ladder** (proposed name; code `band_ladder`). Noise-whitened band power in 5 octaves on S = G1 + G2s,
  with a burst-pooled noise model, log-floored and summed burst-relatively. It joins the fine band (sharp end) and the
  coarse bands (large blur) in one reading, and has no JPEG and no edge detection.
- Pick 2: **Band Shape**, the contrast-free form of the same bands: the slope of the burst-relative log band powers
  across octaves. It keeps `box_std`'s contrast confound out when the subject turns or the light changes.
- Pick 3 (the only route to a trustworthy level): **dual-pixel disparity**, for DPRAW frames. In theory it resolves
  about 0.7 px of blur-disc difference at ISO 25600 in a 288 px zone, and it gives an absolute disc in px. That
  number comes from a simulation with an oracle-weighted estimator; it has no real-data check yet. Sparrow's DPRaw
  spike measures it; this note only gives the predicted floor and the kill line.
- G1 x G2 cross spectrum (candidate 1): unbiased, but sqrt(2) noisier than the auto form with a pooled noise model.
  Use it only as a guard, not as the reading. Binning (candidate 3) gives no information over band selection.

## 2. Problem and model

Quantity: the order of the blur-disc diameter D (sensor px) between frames of one burst, inside one fixed zone (288 or
576 px). Within a ladder stack, scene, exposure and zone pixels are the same. Only the focus and the noise change.

Observation model (relative contrast units, f in cycles per sensor px):
- Scene contrast c(x) with power A / f^2.
- System MTF: Gaussian base sigma 0.75 sensor px (lens, OLPF and pixel; assumption) times the disc OTF 2 J1(pi D f) / (pi D f).
- Sampling: G1 at (2i, 2j+1) and G2 at (2i+1, 2j), with G2 phase-shifted onto G1; S = G1 + G2s. Aliases with
  kx + ky even add in S; odd ones cancel.
- Noise: per green sample var = a m + b. Ladder medians (card-1014 field-out, raw_a_used and raw_bg; m = raw_mw median 1060 DN):
  - ISO 12800: a 34.8, b 8827, so sigma 214 DN, 30 e- signal, per-px SNR 4.95;
  - ISO 25600: a 68.0, b 34504, so sigma 326 DN, 15.6 e-, SNR 3.25;
  - ISO 51200: a 131.8, b 115353, so sigma 505 DN, 8.0 e-, SNR 2.10.
  - Read noise is 2.6-2.7 e- at all three ISOs. b scales as ISO^2, so in electrons the noise is ISO-invariant above
    12800 (inferred from the medians).
- Same scene in every frame, so the frame-to-frame variance of a band power P is the noise variance given the scene:
  var(|s + n|^2 | s) = 2 |s|^2 N + N^2 per complex bin. Scene ("cosmic") variance cancels within a stack. This is why
  coarse bands with few bins still rank well.

Scene contrast A was calibrated on the ladder's in-focus `gd_z` medians (0.826 / 0.198 / 0.063 at 6400 / 12800 /
25600). The per-ISO fits are 2.3e-3 / 1.2e-3 / 0.89e-3, and the geometric mean 1.35e-3 is used. The fits spread
2.6x, because the scene mix differs by ISO and the sharp-end labels are less certain at high ISO. The model's in-focus
`gd_z` falls 0.22 / 0.096 / 0.040 at 12800 / 25600 / 51200. Measured at 51200 (scene 2 only): in-focus -0.039 against
-0.056 far, an excess of 0.017. Every pair accuracy below scales with the scene contrast: half the contrast halves d'
in the fine band (noise-dominated) and changes little in the coarse bands (signal-dominated).

## 3. Numbers (model, checked against simulation)

Checks:
- (1) Band power mean and sd: analytic against 60 noise draws on a fixed simulated scene (ISO 25600, 288 px, D 3).
  Means agree within 4 %, sd within 12 %, in the four finest octaves, for the auto and the cross forms.
- (2) `gd_z` scale: see section 2.
- (3) Dual-pixel shift: a pure-shift A/B pair with an ML-weighted cross-correlation. The weights are an oracle (model
  spectrum). Estimate bias is +2 to +6 %. The sd is 1.3-2.4x the Cramer-Rao bound (CRB): 0.21 px at D 3 and 0.35 px at D 12 (ISO 25600),
  and 0.59 px at D 6 (ISO 51200). All values in sensor px, 288 px zone.

Pair accuracy for neighbouring blur steps, 288 px zone. Columns: octave lower edge (cycles per sensor px), then the
fine-band cross form (fx), the fine band with a 1 % per-frame noise-model error (fe), the Fisher ceiling of any
spectral-power reading, and the dual-pixel CRB.

| ISO | D1-D2 px | 0.125 | 0.0625 | 0.031 | 0.016 | 0.008 | fx | fe | Fisher | DP CRB |
|---|---|---|---|---|---|---|---|---|---|---|
| 12800 | 1-2.5 | 1.00 | 0.99 | 0.75 | 0.57 | 0.52 | 0.99 | 1.00 | 1.00 | 1.00 |
| 12800 | 6-9 | 0.77 | 1.00 | 1.00 | 0.93 | 0.67 | 0.70 | 0.74 | 1.00 | 1.00 |
| 12800 | 20-30 | 0.51 | 0.60 | 1.00 | 1.00 | 1.00 | 0.51 | 0.51 | 1.00 | 1.00 |
| 25600 | 1-2.5 | 0.95 | 0.90 | 0.67 | 0.55 | 0.51 | 0.85 | 0.93 | 0.98 | 1.00 |
| 25600 | 4-6 | 0.91 | 1.00 | 0.94 | 0.67 | 0.55 | 0.83 | 0.88 | 1.00 | 1.00 |
| 25600 | 9-13.5 | 0.51 | 1.00 | 1.00 | 0.98 | 0.73 | 0.50 | 0.51 | 1.00 | 1.00 |
| 51200 | 1-2.5 | 0.76 | 0.74 | 0.60 | 0.53 | 0.51 | 0.67 | 0.74 | 0.85 | 1.00 |
| 51200 | 2.5-4 | 0.78 | 0.86 | 0.68 | 0.55 | 0.52 | 0.70 | 0.76 | 0.93 | 1.00 |
| 51200 | 4-6 | 0.71 | 0.96 | 0.82 | 0.61 | 0.53 | 0.65 | 0.70 | 0.98 | 1.00 |
| 51200 | 9-13.5 | 0.50 | 0.90 | 1.00 | 0.90 | 0.66 | 0.50 | 0.50 | 1.00 | 1.00 |
| 51200 | 30-45 | 0.50 | 0.51 | 0.55 | 1.00 | 1.00 | 0.50 | 0.50 | 1.00 | 1.00 |

576 px zone (4x the bins, sd halves in the noise-dominated bands): the 1-2.5 px step reads 0.92 (fine) and 0.98
(Fisher) at 51200, and 1.00 / 1.00 at 25600. The full tables are in the prototype output.

Minimum resolvable step (84 % pair accuracy, d' = 1). The noise-dominated fine band has d' proportional to
A x sqrt(zone area) / (relative noise variance):
- 288 px, best single octave: about 1 px at 12800, about 1.5 px at 25600 and about 3 px at 51200, near D 1-4.
- Fisher combination: about 1 / 1 / 1.7 px. A 576 px zone halves these.
- Dual-pixel (simulated estimator, alpha 0.42): delta D about 0.7 px at 25600 and 2 px at 51200 (D 3-6, 288 px). The
  CRB alone gives 0.3 and 0.8 px.

What the table explains about the ladder results (`results_old_new.md` section D, physical labels):
- `gd_z` is the 0.125 octave. It is flat above 9 px (model; measured medians at 25600 are -0.009 / -0.019 / -0.015 for
  12-24 / 24-48 / over 48 px). Pairs where both frames are blurred more than about 9 px tie. These are most of the
  14006 pairs at 25600, hence 0.70 all pairs and 0.92 under 6 px.
- `box_std` acts as a low-band contrast reading on a fixed scene: 0.96-0.97 all pairs, but only 0.76 under 6 px. In
  the model, no low octave resolves 1-4 px.
- `mg_p` needs a crisp edge tile, which noise removes: a detection failure, not a missing signal.

## 4. Candidates

### 4.1 G1 x G2 cross spectrum (candidate 1)

- Physics: E[Re X1 conj(X2s)] carries the signal only (independent noise). It measures in-band detail power, so it
  reads defocus and contrast together. It needs no noise model.
- Cost: per bin, var = S N + N^2 / 2 against S. The auto form with a known noise has var = (S N + N^2/4) relative to
  its signal. So the cross form has about sqrt(2) more sd. Model at 25600, 288 px, 1-2.5 px: 0.85 against 0.95.
  KNOWLEDGE 5t found the same (-0.004 to -0.021 against `gd_z`, killed), and it also removes the one-axis alias.
- Its one advantage is immunity to the noise-model error. That error is common within a burst (same ISO), so it
  cancels if the noise is POOLED over the burst. The 1 % per-frame error column (fe) shows the cost of a per-frame
  `a`: 0.95 to 0.93 at 25600, 0.76 to 0.74 at 51200.
- Use: a guard only. If the auto band's excess is greater than 3 sd and the cross form of the same band is under 1 sd,
  flag shared noise (pattern) and drop that band. Shared pattern noise is invisible to it (green-pair rule 5).
- Kill: already killed as the main reading (5t). Do not respike.

### 4.2 Noise-whitened band ratio (candidate 2)

- This is what `gd_z` already is: (hp power - model noise) / model noise, at one band. The candidate adds only "more
  bands". That is section 4.3.
- Trap found in the data: `gd_z` at large blur sits at -0.02 to -0.06, so the noise model is 2-6 % high at ISO
  12800-51200. This is harmless for ranking only if it is the same for every frame of the burst. Pool `a` and `b` over
  the burst; use the per-frame m.

### 4.3 Band Ladder (candidates 2 + 3 joined; pick 1)

- Physics: defocus multiplies the scene spectrum by |OTF_D(f)|^2. It removes the fine octaves first (D about 1-6 px),
  then the coarser ones (an octave starting at f0 loses power once D is about 0.5 / f0 or more). The noise per bin is
  white and known, so each octave's excess power over noise is a blur reading with its own working range.
- The scene variance cancels within a stack, and the coarse octaves have S much larger than N even at 51200. So few
  bins suffice there: for 288 px the coarse octaves have 90-380 independent bins.
- It reads defocus and contrast. Section 4.5 removes the contrast part.
- Binning (candidate 3) equals choosing a coarse octave: it adds no information. Its only use is to make the existing
  edge-tile readings run on 2x2 or 4x4 binned planes. That is a coverage fix for `mg_p`, not a better ranking.
- Estimator: a difference-of-Gaussians pyramid in the space domain. It has no FFT window leakage, and the borders are
  cut by the filter reach. Per octave k: P_k = mean(band_k(S)^2) - g_k * mean(v), where g_k is the white-noise gain of
  the band filter and v = 2 (a m_local + b) is the variance of S. Use a and b pooled over the burst. Then
  x_k = ln(max(P_k, 2 sd_k)), with sd_k the noise-only sd of P_k (known from g_k, v and the bin count). The frame score
  is the sum over k of (x_k - burst median of x_k). An octave at its floor for the whole burst gives 0 for every
  frame. A blurrier frame drops the fine octaves first.
- Predicted wins: all pairs at 25600 / 51200, where `gd_z` scores 0.70 / 0.59, Band Ladder should reach the
  `box_std` level (0.95 or more). Pairs under 6 px should keep `gd_z`'s 0.92. Thin sharp structure on a flat zone
  works (no edge detection is needed).
- Predicted losses:
  - Textures off the 1/f^2 family (feathers: KNOWLEDGE 5k) change the weights but not the order on a fixed scene.
  - Large-blur ranking on a zone with no coarse content (flat sky) fails.
  - Sum weighting: the coarse octaves have larger log swings and can outvote the fine ones near focus. If they do,
    weight each octave by 1 / its burst-median sd of x_k.

Pseudocode (numpy; plane px; S = G1 + G2s already black-subtracted and shifted, as in `field/regdetail.py`):

```python
def gauss_blur(img, sigma):
    """separable Gaussian by FFT-free direct convolution, kernel radius 4 sigma (numpy only)"""
    r = int(math.ceil(4 * sigma)); x = np.arange(-r, r + 1); k = np.exp(-x**2 / (2 * sigma**2)); k /= k.sum()
    tmp = np.apply_along_axis(lambda v: np.convolve(v, k, mode="same"), 1, img)
    return np.apply_along_axis(lambda v: np.convolve(v, k, mode="same"), 0, tmp)

SIGMAS = [0.5, 1, 2, 4, 8, 16]   # plane px; octave k = G(s_k) - G(s_{k+1}), k = 0..4

def band_powers(S, m_local, a, b, cut):
    """S: G1 + G2s (DN), m_local: 5x5 mean of S/2, (a, b): noise line POOLED over the burst.
    Returns per-octave excess power P_k and its noise-only sd (DN^2)."""
    v = 2.0 * (a * np.maximum(m_local, 0) + b)            # variance of S per sample
    levels = [gauss_blur(S, s) for s in SIGMAS]
    out = []
    for k in range(5):
        band = (levels[k] - levels[k + 1])[cut:-cut, cut:-cut]
        g_k = white_noise_gain(SIGMAS[k], SIGMAS[k + 1])  # sum of the squared DoG kernel taps
        n_eff = band.size / effective_area(SIGMAS[k])      # independent samples ~ area / (4 pi s_k^2)
        noise = g_k * v[cut:-cut, cut:-cut].mean()
        P = (band**2).mean() - noise
        sd = noise * math.sqrt(2.0 / n_eff)                # noise-only sd of the mean square
        out.append((P / m_local.mean()**2, sd / m_local.mean()**2))   # relative contrast: exposure-free
    return out

def band_ladder_scores(frames):
    """frames: list of per-frame band_powers outputs of the SAME zone. Burst-relative score per frame."""
    x = np.array([[math.log(max(P, 2 * sd)) for P, sd in f] for f in frames])   # frames x octaves
    return (x - np.median(x, axis=0)).sum(axis=1)
```

`white_noise_gain` and `effective_area` are two lines each. Calibrate them once on pure synthetic noise (mean of
band^2 over var, and the sd of P across noise draws), never per body.

### 4.4 Dual-pixel A/B disparity (candidate 4)

- Physics: the A and B photodiodes see opposite pupil halves. Defocus shifts the two half images by d = alpha c (c the
  blur-disc diameter; alpha = 4 / (3 pi) = 0.42 for a full circular pupil, derived). The shift is horizontal, and its
  sign gives front or back focus. Motion blur gives no disparity, so it reads defocus only. It is absolute in px once
  alpha is measured on a ladder. Contrast does not move it.
- Noise floor (CRB for a relative shift of two noisy images): var(delta) = (vA + vB) / sum_u (2 pi u_x)^2 S(u), per
  green plane, with two planes combined.
  - Each half image carries m/2. B = (A+B) - A carries two read noises (assumption).
  - Ladder-scene contrast, 288 px zone, D 1 / 3 / 12 / 48 px. CRB sd (sensor px): 0.044 / 0.056 / 0.16 / 0.63 at
    12800; 0.073 / 0.093 / 0.27 / 1.04 at 25600; 0.12 / 0.15 / 0.46 / 1.74 at 51200. A 576 px zone halves these.
  - Simulated estimator: 1.3-2.4x the CRB.
  - The sharp end needs alpha x 1.5 px = 0.64 px of disparity resolution. At 25600 the simulation gives 0.21 px at
    D 3, so a 1.5 px step at the sharp end is resolvable (pair accuracy about 0.98, model).
- Traps:
  - The half-disc PSFs are mirror images, not shifts: a correlation estimator is biased near focus, where d < 0.5 px.
    Calibrate on the ladder.
  - A/B shading differs toward the frame edges: match on band-passed data.
  - Column pattern noise is shared by A and B and pulls the shift toward 0. Remove per-plane column means first
    (Dark Strip practice).
  - C-RAW quantises both tracks.
  - alpha falls with f-number, extenders and field height. Read FNumber from EXIF; alpha comes from the ladder, not
    from a table.
  - Availability: DPRAW in Low-speed continuous at best, mechanical or EFCS shutter only. Most of the user's
    extreme-ISO bursts will NOT have it. It is a calibration and label source first, and a runtime reading only for
    DPRAW bursts.
  - Decode: rawpy `shot_select=1` decodes the full frame, which is slow. Production needs crxfast support for the
    second track.
- Pseudocode: the `sim_dp_shift` function in the prototype. It forms the A and B green planes (B = AB - A + black),
  band-passes them, sums the cross power over rows, maximises Re sum_u w(u) X_B(u) conj(X_A(u)) exp(2 pi i u_x delta)
  over delta, and refines the peak with a parabola. w = S / (vA vB + S (vA + vB)), with S from the burst-median
  spectrum.
- Test: sparrow's DPRaw spike (do not duplicate). Predicted:
  - |d| linear in |c|, slope about 0.42 at f/2-f/5.6, falling with N;
  - static-repeat sd of d at ISO 25600 in 288 px of 0.1-0.3 px for D 1-12 on a textured target (scale with 1 / contrast).
  - Kill as a ranking reading: repeat sd over 0.5 px at D under 3 px and ISO 25600, or a slope of d against c that
    varies more than 30 % between scenes at the same N.

### 4.5 Keeping the contrast confound out (candidate 5)

- `box_std` (JPEG luminance sd in the box) ranks a fixed scene well, because blur lowers contrast. In a real burst, a
  subject turn, a light change or the AF box moving onto other content moves `box_std` with no change in focus.
- Exposure and light level: use relative contrast (P_k / m^2). This removes the gain part. The JPEG `box_std` cannot
  do this cleanly (tone curve and NR).
- Content change: use the same scene pixels, that is the Burst Registration crop (480 px, `field/regdetail.py`). It is
  already in production for `gd_z`. Registration is the lever (KNOWLEDGE 5s).
- Residual contrast change (light direction, the subject turns in place): use **Band Shape**. A contrast gain g
  multiplies every octave: x_k shifts by ln g for all k. Defocus lowers the fine octaves more than the coarse ones.
  - Score: Shape_i = sum over k of w_k (x_ik - x_i,ref(i)), where ref(i) is the coarsest octave with signal in frame
    i and w_k grows with frequency.
  - Simplest form: the fine-minus-coarse difference, (x_0 + x_1) / 2 - (x_3 + x_4) / 2, burst-relative.
  - It is contrast-free and keeps the sharp end. It loses the large-blur pairs where the reference octave is itself
    blurred: D over about 0.5 / f_ref, which is 30-60 px for the 0.008-0.016 octave.
- Two-stage ranker:
  - Stage 1 (Band Ladder level): use it when the registration NCC between the two frames is 0.8 or more (same
    content) or the frames are 12 px or more apart.
  - Stage 2 (Band Shape): use it otherwise.
  - Do not normalise `box_std` by a low JPEG band: on a 288 px zone the lowest band that survives D 45 px has periods
    over 120 px, so only 2-4 cycles in the zone (scene-dominated).

## 5. Traps common to the spectral readings

- Pattern noise: row and column banding lies on the u_x = 0 and u_y = 0 axes and is shared by G1 and G2. The low
  octaves have few bins, so the axis bins weigh more there. Mask |u_x| or |u_y| < 2 bins (FFT form), or subtract the
  per-plane row and column means of the crop (DoG form). Check the R5 Mark II Dark Strip b_row at 25600-51200
  (unmeasured; R5 reaches 1844 DN^2 at 51200, about 1.6 % of b).
- CRX quantisation (C-RAW): steps of about 40-80 DN on L0 at ISO 12800 or below (measured), against a noise sd of
  200-500 DN. The noise dithers the quantiser: no bias, and about +q^2/12 = 130-530 DN^2 of white variance (0.1-0.5 % of
  v). The high-ISO step size is unmeasured; check the L0 comb at 25600 and 51200 (KNOWLEDGE 5g method).
- The OLPF and the lens base blur cap the fine octave equally in every frame. They set how fast the fine octave dies
  (S0 = 0.75 assumed; the 50 mm at f/2 wide open may be softer, which fits the low measured in-focus `gd_z`).
- No demosaic anywhere (green planes only).
- Motion (real bursts): it lowers the octaves anisotropically, and Band Ladder counts it as blur (right for "which
  frame is sharpest"). DP does not see it. The difference between Band Ladder and DP rank is a motion indicator.
- Clipping: drop clipped tiles (the `gd_z` rule).
- Per-frame noise fit: pool `a` and `b` over the burst. The 1 % per-frame error costs 0.02-0.06 of pair accuracy in
  the fine band (model).

## 6. Test on the existing ladders (sparrow, under 1 h)

- Data:
  - card-1014 (`old`) and card-1014b (`new`) ladders, physical labels `labels.csv`;
  - ISO 12800 (916 frames, 19 stacks), 25600 (666, 14), 51200 (100, 2 stacks, one scene: weak), plus 6400 as the
    control;
  - fixed zone: the stack's AF box (the same pixels in every frame; tripod), 288 px, and 576 px on the same centre.
- Decode: `rawcrop.sensor(..., plane_mask=6)` green only, about 0.1 s per frame. About 1700 frames x 2 zones, roughly
  6 min on 1 core, under 2 min on 4 workers.
- Readings per frame: P_k and sd_k for 5 octaves; Band Ladder; Band Shape; fine-only (should equal `gd_z` in order);
  coarse-only. Baselines `gd_z`, `box_std`, `raw_ew_share`, `mg_p` come from the existing tables.
- Noise: the stack medians of raw_a_used and raw_bg (pooled), with m per frame. Variant: per-frame values, to measure
  the fe column effect on real data.
- Metric: within-stack pair accuracy, stack bootstrap 95 % CI; all pairs and pairs with both frames under 6 px; by ISO.
  Paired differences on the same pairs: Band Ladder against `box_std` (all pairs) and against `gd_z` (both under 6 px).
- Contrast-confound test: multiply each frame's relative contrast by a random gain g in [0.8, 1.25] (seeded), so
  x_k shifts by ln g for every k, then rerun. Expected:
  - `box_std`-like level readings drop toward the fine-band level;
  - Band Shape keeps its pair accuracy;
  - Band Ladder drops on near-blur pairs.
- Circularity: the labels' z comes from the `gd_z` peak of each scene's lowest-ISO stack. The high-ISO stacks get
  their labels from the focus distance, so they are not circular in the same frames. Still, rerun with the variant-B
  labels (`LADDERS_Z=box_std`) for the fine-only reading.
- Kill criteria:
  - Band Ladder: kill if it is under `box_std` - 0.02 on all pairs at 25600, or under `gd_z` - 0.03 on pairs under
    6 px at 12800 + 25600 pooled.
  - Band Shape: kill if, with the +-25 % contrast jitter, it does not beat jittered `box_std` by 0.05 or more on all
    pairs.
  - 51200 cannot decide alone (2 stacks); report it, do not gate on it.
- The model predicts for this test:
  - fine octave ordering matches `gd_z`;
  - coarse octaves at 0.95 or more on all pairs at every ISO;
  - Band Ladder at least `box_std` on all pairs, and at least `gd_z` under 6 px.
  - If the coarse octaves come out under 0.9 at 51200, the model is wrong about the coarse octaves (pattern noise or
    leakage); look at the axis bins first.

## 7. Levels (bonus)

- Spectral readings give a burst-relative order, not a disc in px: the reference spectrum of the scene is unknown
  (KNOWLEDGE 5k, the feathers are off the profile family).
- A "best of burst" mark is not a sharp level: the best frame of a burst that is all missed would read sharp.
- A trustworthy level at ISO 25600 or above needs an absolute reading:
  - DP disparity, with alpha from the ladder: c = |d| / alpha, scene-free;
  - or a burst DFD fit (Registered Spectral Ratio), only when the burst spans the focus (5k: biased low at low SNR).
- Until then, keep frames above the Noise Ceiling at "unsure", and let Band Ladder supply the order inside the burst.

## 8. Ranked shortlist

1. Band Ladder: Green Detail extended to 5 octaves, burst-pooled noise, log floor, burst-relative sum. Cheapest, and it
   covers both failure modes seen on the ladders. Test above.
2. Band Shape with the contrast-jitter test: the contrast-free form for real bursts. Same run, about 10 extra lines.
3. Dual-pixel disparity: after sparrow's DPRaw spike gives alpha and the repeat sd. It is the only route to absolute
   levels at extreme ISO, and it separates motion from defocus.

## 9. What is derived, checked, cited, guessed

- Derived: the band-power variance given the scene; the alias signs in the sum and the cross; the cross-form noise
  penalty; the DP CRB; alpha = 4 / (3 pi).
- Checked numerically (prototype):
  - band mean and sd against simulation (within 4 % and 12 %);
  - DP estimator against the CRB (1.3-2.4x; the weights are an oracle);
  - `gd_z` scale against the ladder (A spread 2.6x across ISO).
- Measured (from existing tables): the noise lines per ISO, and `gd_z` and `box_std` by blur bin.
- Assumed: 1/f^2 scene; S0 0.75 px; B carries two read noises; the full-disc OTF stands in for the half-disc in the DP
  gradient energy; dithered CRX at 25600-51200.
- Cited: DPRAW facts from `notes/2026-10-15-dr-dual-pixel-raw-review.md` (partly unverified there).
