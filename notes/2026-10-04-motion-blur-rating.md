# Motion blur rating of the subject (Blur Meter spike)

Branch `blur-rate`. Request: a per-frame rating of how much motion blur the subject has, next to the AF band; example burst 23, a flying rook at 1/250.

All numbers below are algorithm output on agent-chosen crops. There is no human ground truth for motion blur. Nothing here is a human rating, and the thresholds are tuned against shutter-speed proxies only.

## Data

- 59 cached frames: bursts 22 (0088-0093, 1/200), 23 (0094-0097, 1/250), 24 (0098-0107, 1/3200), and extras from other bursts (0135-0183 1/3200, 0352-0367 and 2263-2353 at 1/2500).
- Crop: full-resolution grey crop around the subject box, mask where a subject mask exists. Raws read only.
- Code: `analysis-scripts/blur/` (throwaway; `estimators.py`, `loadframes.py`, `run_e1.py`, `table.py`, `strip.py`, `synth.py`, `e3_physical.py`). Runtime version: `field/blurmeter.py`.

## Estimators

- E1: directional edge width. L = p50 and p90 over edge pixels of the width along the best direction.
- E2: directional spectrum or autocorrelation, per tile median and a high quantile. Dropped: unstable (the slope-free version read 0.0 on frames with visible blur).
- E2b: slope crossover (kept). Along a direction the increment variance D(d) has log-log slope 2 inside the smooth range and about 1 beyond it. The crossover lag c is where the slope falls through 1.5. c(theta)^2 = w0^2 + L^2 cos^2(theta - u) over four directions gives L and u. Per tile of 192 px, edge gated, noise-floor subtracted, flat tiles skipped, frame value at the 0.9 quantile of tile L, times CAL 2.3.
- E3: physical prediction. Displacement of the subject box centre between neighbouring frames over the frame interval, times the exposure.
- bm: the runtime Blur Meter (E2b at full resolution for lags up to 8, binned beyond, at most 12 tiles).

## Numbers (L in full-resolution px, direction in degrees; ms from `time.perf_counter`, Python, one thread)

Columns: E1 p90, E2b p90 (research version), bm (calibrated; raw before CAL in the second value).

- Burst 22, 1/200: E1 p90 3.7-6.0; E2b p90 2.7-7.2; bm 5.9 / 5.8 / 8.0 / 6.4 / 6.1 / 7.6 (raw 2.5-3.5); 17-33 ms.
- Burst 23, 1/250: E1 p90 14.3 / 11.8 / 13.5 / 5.1; E2b p90 27.6 / 33.3 / 20.6 / 37.1; bm 54.6 / 75.0 / 68.9 / 87.6 (raw 23.7 / 32.6 / 30.0 / 38.1); 33-36 ms. E3: 29 / 51 / 68 / 86 px.
- Burst 24, 1/3200: sharp crow 0098 12.8, 0099 12.3 (5-6 ms); defocused foliage 0100 32.5 (false positive, 11 ms); 0101-0107 4.0-6.2.
- Extras at 1/3200 and 1/2500: mostly 10-18 px (slight), 0141 1.1, 0135 40.0 (soft frame, false positive), 2293 79.5 and 2299 146.7 (defocused, false positives).
- E3 on 1/3200 frames: 0.5-2.5 px; on 1/200 frames 7-25 px.
- Cost: E1 and E2b 15-220 ms per frame; bm 5-38 ms per frame at crops up to about 1400 px.

Full table: bm, E1 and E2b side by side over all 59 frames is reproduced by `analysis-scripts/blur/table.py`.

## Synthetic calibration

A line PSF of true length 4 / 8 / 16 / 32 / 64 px put on a sharp frame: the E2b median tile reads about 2-3 / 3-4 / 6 / 11-19 / 16-29 px. The crossover is below the true length (it marks where the image stops being smooth, not the smear length), hence CAL = 2.3 (centre of the ratio over 16-32 px). The reading saturates near 64 px.

## Levels

none < 8 px, slight 8-20, visible 20-50, heavy 50 and above (calibrated blur_px). Chosen so burst 22 (1/200, sharp subject) reads none, burst 23 reads heavy, and the 1/3200 sharp frames read none or slight. These are proxy thresholds, not fitted against human labels.

## Weaknesses

- Defocus and smooth shading read as blur: 0100, 0135, 2293, 2299. An isotropically defocused subject should have a cos 2 theta amplitude of 0, but real defocus plus out-of-gate shading is not isotropic enough. Tile direction coherence does not separate motion from natural anisotropy.
- A 2x-binned working image hides short smears (the baseline rises), so lags up to 8 are measured at full resolution.
- Saturates near 64 px; at 1/250 the heavy values (55-88) are in the plausible range of E3 (29-86) but this agreement is a proxy, not a validation.
- Cost is above the 30 ms target on the largest crops (40-54 ms at 1400 px).

## Strips

Side-by-side 100 % crops with the estimate written on each and a drawn line of the blur length at the direction: scratch folder `strips/` of the session (`burst22.png`, `burst23.png`, `burst24.png`, `extra_rooks.png`, `extra_small_birds.png`, `extra_tit_rook1.png`). Regenerate with `analysis-scripts/blur/strip.py`.

## Brief mismatch

The brief says the rating runs in the same background pass and fills cached columns. The subject mask and zone exist only in the track pass (`track_burst`), which is display only (LRU and `tracked.json`), not in the default CSV pass. The Blur Meter therefore runs there, per track row, and is not cached: no `CACHE_V` change. The existing `smear_px` (E3) in the burst table is unchanged.

## Runtime check (scratch viewer, bursts 22-24, auto seed then track)

Agent output, not human ratings. Numbers from `POST /api/track` rows (`blur_px`, `blur_dir`, `blur_lvl`), tracked box and detector mask of the track pass.

- Burst 23 (1/250, rook): 0094 54 px heavy (152 deg), 0095 64 px heavy (12 deg), 0096 148 px heavy (136 deg, a tracked box that includes much background, so a high read), 0097 81 px heavy.
- Burst 24 (1/3200, crow): 0098 13 px slight, 0099 11 slight, 0100 24 visible (AF band soft, defocused foliage: false positive), 0101 5 none, 0102 5 none, 0103 2.4 none, 0104 5.2 none (subject band soft, isotropic defocus reads none: the defocus-versus-motion test passes here), 0105-0107 no subject, no rating.
- Cost: `rate_subject` single thread, decode included: 33-56 ms per frame at crops up to 1400 px (10-25 ms of it the JPEG region decode), measured with `time.perf_counter` over 5 runs; inside the viewer's four measure threads the per-frame wall time reads 59-84 ms for burst 23. Above the 30 ms target; the rating runs in the track pass next to the mask network (seconds per frame), so the share is small.
- `track.VERSION` t10: stored selections carry `blur` in the subject slot, so selections applied before are measured again once. No CACHE_V change.

# Round 2: every frame in the default pass, defocus split from motion

Everything above is round 1 (track pass, subject mask, L from the 0.9 quantile). Round 2 supersedes its runtime parts. Agent output on proxy labels; no number here is a human rating.

## What changed

- Region: the AF box of every frame with exactly one AF box, cut from the crop the default pass already decodes (`fastframe.analyse`, `blurmeter.rate_crop`). No extra decode. The columns `blur_px`, `blur_dir`, `blur_lvl`, `blur_la`, `blur_lc`, `blur_tiles` are cached with the frame row: `CACHE_V` f18 to f19. Display only: a before and after `af_field.py` run on 890 frames (101EOSR5 slow and fast sets) changed no band, es or p value; only the timing columns `lib_ms` and `raw_ms` differ.
- Track-pass path dropped (`rate_subject`, the `blur` slot of the track rows; `track.VERSION` t10 back to t9). Reason: on the rook, the mask path and the AF-box path both read 4 of 4 frames as positive, so the mask gave no gain and cost one more decode per frame. The region priority "tracked selection, else `subj_box`, else AF box" was therefore not built; only the AF box is rated.
- Defocus split from motion: per tile the four crossovers are fitted as c² = m + b cos 2θ + c sin 2θ. With R = hypot(b, c): La² = m + R along the blur direction, Lc² = m − R across it. Motion = La − Lc (anisotropic excess). Frame value = median over tiles (better than sqrt(La² − Lc²) and than the 0.9 quantile). Lc is reported (how soft, whatever the cause). A tile whose four crossovers misfit the ellipse by more than 0.3 (relative) is dropped.
- Working scale: the box is binned (1, 2 or 4) to at most 700 px on its long side. `CAL` is {1: 7.2, 2: 5.5, 4: 5.5}, set so a synthetic line-PSF smear of L = 32 reads about 32. Scale 4 was not measured and is copied from scale 2. Check, median score over true L: 1.15 / 1.34 at L = 16 (scale 1 / 2), 1.00 / 1.01 at L = 32, 0.79 / 0.88 at L = 64.
- Levels: none < 15, slight 15 to 30, visible 30 to 60, heavy from 60 px. Badge: grey *blur ?* with no level when fewer than 3 tiles were rated; no badge without a rating; blind mode hides it. The tooltip shows La, Lc and the tile count.

## Coverage

- 890 frames of the 101EOSR5 set: 816 single-box, 74 multi-box, 0 no-box. Multi-box frames (their crop is the union box) get no blur columns and no badge for now: rating them would need another crop, and the brief allowed at most about 10 ms extra. Frames with no box would get none either.
- Of the 816 single-box frames, 678 had at least one rated tile (137 had none at TILE 192; TILE 128 would cut that to 88, not adopted). About 17 % of single-box frames therefore show no badge.

## Cost

Median 4.6 ms, p90 about 11 ms, max 24 ms per frame (`time.perf_counter` inside `rate`, Python, one thread), under the 30 ms target and with no decode of its own.

## Test set (proxy labels, not human)

`analysis-scripts/blur/evalset.py` reproduces the table from cached box crops (`boxcache.py` builds them; `r2_probe.py` is a probe tool). Groups, by shutter speed and AF band, labelled by an agent:

- sharp: 1/2000 s or faster, AF band sharp.
- defocus: 1/2000 s or faster, band soft or unsure. The bird itself is not verified.
- rook: R52_0094 to 0097, 1/250, the only real flying slow-shutter burst found. Only 2 of the 4 frames are single-box.
- synthetic smear 16 / 32 / 64 px put on the sharp crops.
- The external SSD folder 100EOSR5 holds 107 frames at 1/30 that are monitor screen-test footage; the other slow frames of 101EOSR5 are perched or feeding birds. The planned "20 frames from 5 flying slow bursts" group cannot be built, so synthetic smears stand in.

Per group (rated frames out of frames, at most 150 per group; px of the median-score tile):

- sharp: 94 / 118, median 7.7 (p10 1.5, p90 19.4)
- defocus: 123 / 150, median 14.4 (p10 2.6, p90 35.5)
- rook: 2 / 2, about 98
- smear 16: 93 / 118, median 20.4; smear 32: 82 / 118, 32.2; smear 64: 83 / 118, 53.1
- Lc medians: sharp 2.1, defocus 3.5, rook 8.2.

AUC of the median-tile score, burst-level bootstrap 95 % CI:

- rook vs sharp 0.995 (0.982 to 1.000); rook vs defocus 0.947 (0.910 to 0.978). Only 2 rook frames, so a weak test.
- smear 16 vs sharp 0.804 (0.757 to 0.851); vs defocus 0.620 (0.539 to 0.701).
- smear 32 vs sharp 0.900 (0.859 to 0.938); vs defocus 0.754 (0.674 to 0.829).
- smear 64 vs sharp 0.955 (0.927 to 0.977); vs defocus 0.854 (0.805 to 0.901).

The synthetic AUCs are optimistic: the smear is exact and linear, and it is put on the same crops that form the sharp group. They say nothing about real subject motion. The estimator is noisy below about 20 px: the sharp group p90 is 19 px.

## Defocus still reads as motion

The four round-1 false positives, before (round 1: mask, 0.9 quantile, CAL 2.3) and after (round 2: AF box, median excess):

- R52_0100: 24 px, now about 8.5 (none). Fixed.
- R52_0135: 40 px, now about 20 (slight). On the mask path with the new score it still reads 96 px. Not fixed.
- R52_2293: 79.5 px, now 43 to 47 (visible). Not fixed.
- R52_2299: 146.7 px, now about 22 (slight). Partly.

Defocus still reads as motion on 0135, 2293 and 2299: large, heavily defocused subjects and straight sharp background edges give an anisotropic crossover that looks like a smear. Tile direction coherence and a crossover-spread filter did not separate them from the rook. The before and after numbers come from the cached-crop probe (`r2_probe.py`), not from a viewer run.

## Limits to remember

- The labels are proxies (shutter speed and AF band) made by an agent. They are not human ratings. There is no human ground truth for motion blur.
- Only one real flying slow-shutter burst exists (the rook, 0094 to 0097). The thresholds rest on it and on synthetic smears.
- `CAL` at scale 4 is unmeasured.

## Next work

- E3 (physical prediction from the box displacement between frames) was skipped this round. It is the independent check that the rook reads right, and the next thing to run.
- Rate multi-box frames (one crop per box) if it fits in about 10 ms.
- A better split of large defocus from motion (0135, 2293), and more real slow-shutter flying bursts as data.
