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

## Round 3: small boxes and multi-box frames

Problem: eye-detect boxes are about 2 % wide, so the 192 px tile found 0 or 1 tiles on them and the grid showed "blur ?" or nothing.

What changed (`field/blurmeter.py`, `field/fastframe.py`, page badge):
- The tile follows the box: `tile_for` = a third of the short side of the region at the working scale, clamped to 48..192 px, in steps of 8. `rate` takes `tile=`; lags above a third of the tile are dropped, and the strong-edge minimum scales with the tile area (floor 24).
- `rate_crop(crop, box)`: rates the box; when it gives fewer than `MIN_TILES` (3) tiles and the crop is larger, rates the whole crop (box and ring) and keeps the one with more tiles (`blur_region` = `box` or `ring`). No extra decode: the crop is what the default pass decodes already.
- Multi-box frames: the same call on the union box of the in-focus points (`mbox`), in the same crop.
- New columns `blur_max` (longest smear the tile size reads, px) and `blur_region`. The page shows a value at `blur_max` as "at least N px".
- Cache: bumped to `f20` (not an amend of `f19`): f19 rows exist in local caches and carry neither the new columns nor the new regions, so they must be measured again.

Calibration by tile size (`analysis-scripts/blur/tilecal.py`, 40 sharp frames of the 101EOSR5 set smeared by a line PSF; proxy-labelled frames, not human ratings):
- CAL stays {1: 7.2, 2: 5.5, 4: 5.5}: the ratio CAL x excess / L at L = 32 is 1.15 to 1.32 for tiles 48 to 192, within the sample-to-sample spread (the round-2 box sample gave 1.00).
- Floor of a sharp frame (excess x 7.2): 10.8 px at tile 48, 9.4 at 64 and 96, 6.3 at 128, 4.7 at 192. All below the 15 px "none" limit but not by much at 48.
- Saturation (longest smear still read): tile 48 flat at about 57 to 60 px, tile 96 about 75 to 80, tile 192 about 75 to 86 (noisy). `MAX_PX` = 55 / 75 / 85 (interpolated), shown as "at least N px".

Bigger region options measured and not adopted:
- A 3x wide extra decode costs about 13 ms median (p90 13.7), above the 10 ms budget, and adds only 23 frames over the box + ring.
- The subject crop (`fa_s_*`) and zone crop (`fa_z_*`) are not decoded in the default pass (they belong to the later subject stage), so they cannot be used for free.

Coverage on the 890 frames of 101EOSR5 (frames with a rating of at least 3 tiles / 1 to 2 tiles / none), real `af_field.py` runs, round 2 then round 3:
- all: 328 / 350 / 212 then 848 / 30 / 12.
- single box (816): 328 / 350 / 138 then 783 / 26 / 7.
- multi box (74): 0 / 0 / 74 then 65 / 4 / 5.
- region used: 809 box, 69 ring, 12 none. Levels (3+ tiles): none 528, slight 221, visible 66, heavy 33; 25 frames sit at `blur_max`.
- Band diff round 2 vs round 3 (same folder set): 0 changes in band, es_*, p; only the blur columns and the timing columns differ.

Groups and AUCs (`evalset.py --region auto` on the ring cache, 60 frames per group, burst-level bootstrap 95 % CI; proxy labels from shutter speed and band, agent-made, not human):
- Frame values: sharp 9.1, defocus 16.1, rook 98.6 (2 frames), smear 16 / 32 / 64 px: 23.8 / 41.3 / 49.6. Sharp now includes small boxes, so its median is higher than round 2 (7.7).
- AUC rook vs sharp 0.992 (0.975 to 1.000), vs defocus 0.949 (0.893 to 0.991).
- AUC smear 16 vs sharp 0.839 (0.768 to 0.903), vs defocus 0.673 (0.566 to 0.775).
- AUC smear 32 vs sharp 0.918 (0.866 to 0.959), vs defocus 0.801 (0.707 to 0.873).
- AUC smear 64 vs sharp 0.954 (0.922 to 0.979), vs defocus 0.864 (0.790 to 0.929).
- Round 2 for comparison: rook 0.995 / 0.947; smear 16 0.804 / 0.620; 32 0.900 / 0.754; 64 0.955 / 0.854.

Defocus that reads as motion (real default-pass path, AF box): R52_0135 18.8 px slight (round 2: 0.0 none, 4 tiles), R52_2293 44.6 px visible (unchanged), R52_2299 82.5 px heavy with 7 tiles (round 2 style, box only, fixed tile: 67.9 heavy, 3 tiles), R52_0100 33.8 px visible with 11 tiles (round 2 style: no tile). Covering more frames also exposes more defocus-as-motion readings: the rating is still not a verdict, read it next to the band. A 3-tile value moves a lot with the box crop (R52_0135 reads 36 or 19 px depending on the exact crop), so "3 tiles" is the weakest rated state.

Cost (`time.perf_counter` around `rate_crop` on the 888 cached crops, the box and, when needed, the ring): median 7.3 ms, p90 14.3 ms, max 36.7 ms. No extra decode.

Remaining limits: a small box is rated on small tiles with a higher floor and a saturation near 55 px; frames with a box under 16 px or none stay unrated (12 of 890); the 3-tile state is noisy; no human labels, one flying slow-shutter burst.

## Round 4: the exposure cap

A smear cannot be longer than the image moves while the shutter is open. R52_0098 and R52_0099 (sharp, 1/3200 s) read 15.6 and 38.1 px "visible", which would need an image speed of about 120,000 px/s. The meter now limits its value to `exp_s x V_MAX`.

V_MAX from data: AF-box speed (`box_speed`, px/s, full resolution) over steady single-box steps (no `jump`, no `kind_flip`, a step of at most 100 ms) of four shoots (101EOSR5 card, park30sep, park1, cam0929-card1; 9,613 steps; read-only raws):
- p50 425, p90 3,800, p95 6,188, p99 15,661, p99.5 19,714, p99.9 29,165, max 39,341 px/s.
- p99 would cut the rook (R52_0095 to 63 px, R52_0096 to 63 px; the AF-box speed of the rook is 15,000 to 24,000 px/s and the AF box lags the bird). The rook is the only real fast-moving subject at a slow shutter, so it sets a floor. V_MAX = 30,000 px/s (about p99.9) cuts only R52_0096 (137.5 to 120 px, still heavy).
- Cap per shutter at 30,000 px/s: 1/250 120 px, 1/500 60, 1/1000 30, 1/2000 15, 1/3200 9.4.

Column changes: `blur_meas` (raw), `blur_cap` (the limit, NaN without an exposure), `blur_px` and `blur_lvl` capped. `CACHE_V` f21 (f20 rows lack the two columns; f20 was not merged but scratch viewer state holds f20 rows). Band, es_* and p diff: see the run below.

Groups, real default-pass rows (proxy labels from shutter and band, agent-made, not human; single-box frames with 3 or more tiles; the four shoots):
- sharp, 1/2000 or faster: n 906, 166 bursts. Raw median 8.7 px, 19.2 % at 15 px or more, 1.8 % at 30 or more. Capped median 7.7, 9.4 %, 0 %.
- sharp, 1/500 to 1/1600: n 2134, 268 bursts. Raw median 6.8, 10.8 % at 15 or more, 0.4 % at 30 or more. Capped the same (the cap is 19 to 60 px there): the cap is not doing the work here.
- defocus (band soft or unsure), 1/2000 or faster: n 1245, 186 bursts. Raw median 12.1, 39.4 % at 15 or more, 11.6 % at 30 or more. Capped median 9.4, 6.5 %, 0 %. This group becomes trivial with the cap: a cap of 9 to 15 px can never reach "visible". With the cap off the raw result is the one above (rook vs defocus AUC 0.974 raw, 1.000 capped).
- defocus, 1/500 to 1/1600: n 2573, raw 36.8 % at 15 or more, 3.0 % at 30 or more; capped 36.8 %, 2.1 %.
- AUC rook (4 frames, R52_0094 to 0097, one burst) vs sharp 1/2000+: 0.999 raw, 1.000 capped; vs sharp 1/500-1/1600: 1.000 and 1.000; vs defocus 1/2000+: 0.974 (0.961 to 0.984) raw, 1.000 capped; vs defocus 1/500-1/1600: 0.998 raw, 1.000 capped. Burst-level bootstrap CI.
- Synthetic smears (16 / 32 / 64 px, drawn on frames of 1/2000 s or faster): the cap makes them unreadable by construction, since the exposure cannot make such a smear; the cap-off numbers of round 3 stay the honest test (AUC vs sharp 0.837 / 0.911 / 0.959, vs defocus 0.688 / 0.797 / 0.873, ring cache, 118 sharp and 233 defocus frames). The evalset cap-on run leaves the synthetic smears uncapped, so its smear AUCs (0.948 / 0.980 / 0.998 vs sharp) are inflated and not to be quoted.
- The real false-positive tail that remains is 1/500 to 1/1600 sharp frames at 15 px and more (10.8 %), and slow shutters (1/250 and longer, any band) read 15 px or more in 39.9 % of frames, 30 or more in 13.7 %; the slow group is unlabelled for blur, so these are not errors per se.

Burst evidence (E3 = `box_speed` x exposure, the AF-box smear of `burst.py`) as a per-frame cap `max(2 x E3, exp_s x V_MIN)`: not used. Over 10,831 steps of the four shoots:
- the AF box is unchanged between neighbours in 23.1 % of steps, so E3 reads 0 although the subject can move (R52_0099: `box_speed` 0, same box as R52_0098);
- 3.3 % of steps are flagged as a jump and 7.8 % as a head/body kind flip;
- lag-1 correlation of the step speed inside steady runs 0.41 (8,550 pairs): the speed is not smooth from frame to frame;
- 170 of 2,312 zero-speed steps are followed by a step above 3,000 px/s (the box froze, then caught up);
- E3 itself: p99 10.1 px at 1/2000 or faster, 15.7 px at 1/500 to 1/1600, 82 px at 1/250 or slower. 2 x E3 + 5 px is below the measured blur_px in 66.7 % of frames with E3 above 0 (25.6 % when the measure is 15 px or more).
The cap would cut true motion on the frozen boxes and hold noise on the others, so only the exposure cap ships. A small shake floor was therefore not needed either (the nonzero step speed has p5 80, p10 176, p25 333 px/s, far below any plausible shake bound).
