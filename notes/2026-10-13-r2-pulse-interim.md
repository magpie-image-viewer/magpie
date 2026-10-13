# R2 interim: focus pulses inside a burst, and what the AF settings change (eagle, 2026-10-13)

Interim on Pair Rating items 1-30 (`picks-3.csv`, the user's own judgements: **human**). Scripted and rerunnable on the
final picks file. Terms as fixed in `notes/2026-10-13-after-pair-rating-plan.md` (R2 terms).

## 1. Answer first

- Classes (24 items classified, item 27 in): pulse-large 4, pulse 1, hunting 4, drift 1, drift+pulse 2, miss-all 1,
  stable 4, and 7 items whose flags do not beat the noise null (counted as stable). Without item 27: drift+pulse 1, the
  rest unchanged.
- Not classified: item 1 (only untrusted pr2-png picks); items 3, 21 and 29 (within-burst se above 1 log2: dark or
  flat crops); items 23 and 26 (excluded by the user).
- The picks resolve only large departures. The median within-burst se of a frame is 0.33 log2 (0.15-0.82 over items),
  2.4x the discrimination step of 0.14 log2. At z 1.645 a departure must reach about 0.55 log2 (D x 1.46) to be seen.
  Pulses near the step are invisible per frame at about 10 judgements per frame.
- Metadata does not track the defocus. The focus-distance tag, the AF tracking-area move and the frame interval give
  AUC 0.43-0.54 for a departed frame, with CIs over 0.5. LensFocusDriveCount does not change inside a session.
- A cheap sharpness reading does track it: es_rel (the older af_field AF-box reading in the set file) gives AUC 0.77
  [0.69, 0.85] for a departed frame and within-burst Spearman rho 0.50 (median, 23 items). The leave-one-burst-out
  logistic detector on es_rel alone reaches 0.75 [0.67, 0.83]. Adding metadata does not help (0.73-0.74). The detector
  is es_rel, not metadata.
- AF settings: only Tracking Sensitivity (-2 / 0 / +2), Accel./decel. (0 / +2), the AF area mode and Whole Area Tracking
  vary. TS goes with the shoot, the hour (light) and the area mode; AD 0 exists only in 38 bursts of one hour of park1.
  The rated set (24 classified items: TS+2 10, TS-2 7, TS+0 4, TS-2 AD0 3) cannot separate any setting effect.
- Controlled capture draft: `notes/eagle/2026-10-13-capture-set-servo-ts.md` (Set 8: TS -2/0/+2 x AD 0/+2, static, obstacle,
  depth motion).

## 2. Data and method

- Picks: `magpie-data/_scratch/pair-check/picks-3.csv` (1760 rows). The undo pops the burst's last pick. Trusted versions
  are pr3-pr6 (`field/pairs.py TRUSTED`). Motion marks: last row per frame wins.
- Fit: the runtime fit itself (`pairs.Burst.solve`): Davidson BT, anchors at t = c0 - c1 log2 hypot(D, D0), D0 averaged
  over its grid.
  - pr5/pr6 anchors are the burst's own ladder. pr3/pr4 anchors become legacy items.
  - A burst with only pr3/pr4 rows (items 2, 3, 4) uses its old anchors as its ladder.
  - The base is the calibration frame (against anchors 4.2 / 6), else the frame registered at 0,0.
  - u = log2 D per frame (D = total blur disc, sensor px).
- Within-burst se: se_rel = sqrt(var t_i) / c1. The runtime se adds the scale uncertainty (c0, c1). That part is common
  to all frames of a burst and cancels in a within-burst departure, so the departures use se_rel and the plots show it.
- Motion: the user's motion mark in the picks, or the user's 'motion' grade in `noise_bands.json` near_miss (**human**).
  Motion frames are left out of the classification.
- Departure: d_i = u_i - trend_i.
  - Trend: the weighted median of the burst.
  - Drift test: a weighted line in time with |slope / se| > 2 (se inflated by the overdispersion, at least 1) and a
    change over the burst of at least 2 steps. If it passes, the line is the trend.
  - Point rule: d > 0.14.
  - Significance rule: d > max(0.14, 1.645 se_rel).
- Labels (first match wins):
  - miss-all: burst median D >= 6 px.
  - hunting: >= 2 flagged runs, >= 30 % of frames flagged, range of u >= 0.56 log2.
  - miss: a run of >= 4 frames, or >= 2 frames at the burst end with no return, mean d >= 0.5.
  - drift / drift+pulse: see the drift test.
  - pulse: every run <= 3 frames and back afterwards. It is 'pulse-large' when the largest d >= 1 log2.
  - excursion: anything else flagged.
  - stable: nothing flagged.
- Null calibration: per burst, 1000 draws of u ~ N(base, se_rel) with the same frames, run through the same rule.
  - p_null = P(at least as many flags as observed).
  - A label other than stable / drift / miss-all is "confirmed" only at p_null < 0.05.
  - Under the null, the significance rule calls a burst non-stable in 19-89 % of draws (median about 45 %): 12 frames,
    each with a 5 % one-sided false-flag rate. Without the null step most "pulses" would be noise.
- Thresholds: step 0.14 log2 (pooled W75, KNOWLEDGE 5m, 95 % 0.11-0.22), z 1.645, se gate 1.0 log2. These are first
  rule-based choices, not fitted.

## 3. Per-burst results (items 1-30)

Windows are 5-12 frames at 30 fps (Continuous High+, electronic shutter), so each timeline covers 0.17-0.37 s. AF sampling
rate tag: 60 (Hz) on the rated bursts, about two AF cycles per frame. Classes under the significance rule plus the null.
Base D is the burst's weighted-median blur (px).

- #2 park30sep b34 (window 0963-0974, ISO 12800, 700 mm, TS+2 AD+2, Spot): pulse-large, p 0.017.
  - 0968-0970 read D 24-35 px, then a return to 0.5-1.9 px.
  - Those three are the user's near-miss soft frames (**human**).
  - The magnitude is extrapolated far past the largest anchor (6 px, legacy pr4 anchors). Only the order holds, not the px.
- #4 cam0929-card1 b9: one flag at p 0.30, not above the null.
- #5 park1 b280, #7 park1 b247, #11 park1 b326, #14 park30sep b167: stable.
- #6 park1 b192 (TS+0): hunting, p 0.010.
- #8 park30sep b35: miss-all.
  - Base D 6.3 px; 4 of 12 frames are the user's 'motion' grades.
  - This is motion plus soft, not an AF miss proven by the picks.
- #9 park30sep b67: 2 flags (0.10-0.13 s, D 3-5 px against a base of 1.7), p 0.14, not above the null.
  - The user's near-miss grades call 1217 and 1218 slight (**human**). This is a likely real pulse that the picks
    cannot confirm alone.
- #10 park1 b243 (ISO 400, TS-2 AD0): pulse-large, p 0.004.
- #12 park1 b151 (TS+2): pulse-large, p 0.020 (3 frames in two runs at 0.20-0.30 s).
- #13 park30sep b65, #15 park1 b74, #25 park1 b86, #28 park30sep b30, #30 park30sep b95: flags not above the null.
- #16 park30sep b121 (cat, TS+0): hunting, p 0.008.
- #17 park1 b122 (horse, belly-edge picks): pulse-large, p 0.021.
- #18 cam0929-card1 b16: drift, +1.5 log2 over 0.37 s.
- #19 cam0929-card1 b25: pulse, p 0.022 (the first two frames; note the trend comes from 4 frames).
- #20 park1 b248 (TS-2 AD0): drift+pulse, p 0.008. D falls from about 5 to 2 px with a 3-frame bump of 8-10 px.
- #22 park1 b131, #24 park1 b79: hunting, p 0.005 and < 0.001.
- #27 park30sep b145 (sensitivity case, noisy): drift+pulse, p 0.018. Dropping it changes only its own count. The
  detector AUCs move by 0.01 at most.

Agreement with the user's earlier near-miss grades (**human**, frames that the pair fit covers, motion out):
- soft: 3 of 4 flagged;
- slight: 6 of 18 flagged;
- sharp: 3 of 50 flagged.

The flags are specific but miss most "slight" frames. Slight is about 0.5-1 log2 above sharp, the size of the per-frame
noise.

Plots (PNG, scratch):
- all items: `magpie-data/_scratch/r2-pulse/interim/timelines_all.png`;
- one per item: `magpie-data/_scratch/r2-pulse/interim/timeline_<NN>_<id>.png`.
- How to read them: y is D px (log2) with the within-burst se as a bar. Red marks a flagged departure. Hollow orange is
  motion. The dashed line is the trend, with the grey band 0.14 log2 above it. The green line is the focus-distance tag
  in % from the burst median.

## 4. Metadata against the defocus (question 2)

Per frame, from the CR3 (read only, `field/fastmeta`), for the window plus up to 6 context frames each side
(BurstShotNumber continuing):

- Focus distance (0x4058 float, `meta.focus_mm`).
  - fd_dev: departure from the 4 nearest frames.
  - fd_step: change from the previous frame.
  - fd_px: the thin-lens disc the departure from the burst median would give a still subject, with f, N and the pitch
    from the file.
  - fd_px_prev / fd_px_next: the same one frame earlier or later, to test for lag.
- AF tracking area (AFTrackingArea): centre move from the previous frame, in units of its size.
- Frame interval: SubSecDateTimeOriginal, 10 ms resolution.
- LensFocusDriveCount: constant inside a power-on session (723558 on every park30sep frame read), so dropped.

Results, label = flagged frame under the significance rule, burst-bootstrap 95 % CI. 230 frames, 45 positives, 24 items
(18 with a positive); item 27 in.

- fd_dev 0.47 [0.37, 0.59]; fd_step 0.54 [0.43, 0.65]; fd_px 0.51 [0.40, 0.64];
  fd_px_prev 0.53 [0.42, 0.65]; fd_px_next 0.53 [0.45, 0.63].
- af_move 0.44 [0.33, 0.54]; dt 0.43 [0.36, 0.50].
- es_dev (ln of window median es_rel / es_rel): 0.77 [0.69, 0.85].
- Leave-one-burst-out logistic (L2 1, standardised):
  - es_dev 0.75 [0.67, 0.83];
  - fd_px + es_dev 0.74 [0.66, 0.83];
  - fd_px + dt + af_move + es_dev 0.73 [0.63, 0.82];
  - metadata only (fd_px + dt + af_move) 0.47 [0.41, 0.56].
- Point-rule labels (83 positives, noisier): es_dev 0.68 [0.58, 0.78], metadata 0.45-0.53.
- Within-burst Spearman of u with each feature (median over items): fd_px -0.13 (mean -0.06 +- 0.10, 22 items), fd_dev
  0.05, af_move 0.02, es_dev 0.50.

Why the focus-distance tag fails (derived and computed):
- Inside a burst the tag varies by 0.38 % (median sd).
- On a still subject, that variation would mean a thin-lens disc of 1.2 px (median) and 5.8 px (p90) at these lenses.
- Most of those frames are sharp in the picks. So at the px level the tag is not the focus at the exposure. Either it is
  sampled at another time, or the subject moves in depth by that much.
- park30sep b34 shows both sides. 0970 (soft) reads -1.4 %. 0972 (sharp) reads -1.2 %.

Detector verdict:
- Frame-level pulse detection from metadata alone does not work on these data.
- From a cheap sharpness reading it works moderately (AUC 0.75 LOBO).
- n is enough for univariate AUC CIs of +-0.08. It is too small for anything richer:
  - only 45 positive frames;
  - 5-12 frames per sequence;
  - about 20 departure runs in all.
- So a 2-state HMM was not fitted. Its transition and emission rates would rest on about 20 runs. Revisit with the full
  set (46 items) and, better, with Set 8.

## 5. AF settings inventory and confounds (question 3)

All 9,310 CR3 under `shoots/` (read only, 4 ms per file): 581 bursts. Per-frame counts:
- ServoAFCharacteristics: Case Manual 8,930; Case Auto 380 (stack0929 only).
- AFTrackingSensitivity: -2 4,748; +2 2,820; 0 1,346; -1 16.
- AFAccelDecelTracking: +2 8,319; 0 611.
- AF area: Spot 4,477; Flexible Zone 1 4,377; Flexible Zone 2 368; Flexizone Single 88.
- Whole Area Tracking: On 8,236, Off 1,074.
- AF sampling rate tag: 60 on 8,944 frames, 30 on 360, 8 on 6.
- Never varies in the field shoots: AIServoSecondImage (Equal), InitialAFPointInServo (Auto), SubjectSwitching (On
  Subject), FocusMode (AI Servo), ActionPriority (Off).
- Varies only on 16 frames (cam0929-card1, 6 bursts at 02 h, TS-1): AIServoFirstImage (Focus priority), ShutterMode
  (EFCS), EyeDetection (Off).

Confounds, by burst (Case Manual):
- TS x shoot and hour:
  - TS+0 is park30sep 17-18 h (dusk, ISO >= 6400 mostly) plus 36 park1 bursts at 14-15 h.
  - TS+2 and TS-2 both appear in park1 on 2026-09-24 at 14 h (72 / 75 bursts) and 15 h (30 / 88), and in park30sep at
    17 h (40 / 76).
- TS x area mode: TS+2 is Spot AF in 105 of 151 bursts (70 %). TS-2 is Flexible Zone 1 in 155 of 275 (56 %).
- AD 0: 38 bursts, all TS-2, all park1 at 15 h, Flexible Zone 1 mostly (28). AD is fully confounded with that hour and TS.
- Lens: every Case Manual burst is the RF100-500 (bare, 1.4x or 2x). The extender is spread over TS (1.4x: TS+2 67, TS-2
  60, TS+0 36 bursts), so it is not a confound for TS, but it changes N and the focal length.
- Subject: the camera's detected subject is "dog or bird" in most bursts for every TS. Cats and horses are few (TS+0 13
  cat, TS-2 13 cat).

What the data can and cannot separate:
- Can (in principle): TS -2 against +2 at AD +2, inside park1 on 2026-09-24 14-15 h and inside Spot AF only (over all
  shoots TS+2 has 105 Spot AF bursts and TS-2 102; the park1 14-15 h share is not counted yet). Same lens, light and
  day; subject mix similar.
  - What is missing is a per-frame defocus label on those bursts. The picks cover 30 bursts.
  - es_rel as a proxy (AUC 0.77) could give a departure rate per burst over the ~200 bursts. That result would
    generate hypotheses only: es_rel also moves with subject motion, pose and the AF-box content.
- Cannot: AD (one hour, one TS), 1st/2nd image priority, initial AF point, subject switching (constant), Case Auto (one
  focus-bracketing night session). TS 0 against the others is confounded with park30sep dusk and high ISO.
- The rated set: 24 classified items; by TS: TS+2 10 (2 pulse-large, 1 hunting, 1 miss-all, 6 stable or not above
  null), TS-2 AD+2 7, TS+0 4, TS-2 AD0 3. Two counts of 4 events cannot show a difference.

## 6. Controlled capture (question 4)

Draft Set 8 in `notes/eagle/2026-10-13-capture-set-servo-ts.md`:
- TS -2 / +2 x AD 0 / +2, plus TS 0 at AD +2, 5 cells in a balanced order.
- Spot AF on the Set 1 board, subject detection off, 500 mm f/7.1 at 6 m, ISO 800-1600, C-RAW, High+.
- 8a: static target (the pulse baseline, the b34 case). 8b: an obstacle sweep (TS's own job). 8c: depth walk with a stop
  (AD's own job).
- About 1,900 frames and 45 min. Setup labels come from the slanted-edge width with a slide calibration.
- Kill rule: a setting effect counts only if its burst-bootstrap 95 % CI excludes 0 at both levels of the other factor.

## 7. Rerun for the final picks

```sh
cd <repo>
source ../magpie-data/agent-env.sh
$MAGPIE_PY notes/eagle/proto/2026-10-13-r2-pulse.py --picks <picks.csv> \
    --set ../magpie-data/pair-sets/rate-2026-10.json --out ../magpie-data/_scratch/r2-pulse/final
$MAGPIE_PY notes/eagle/proto/2026-10-13-r2-af-inventory.py --root $MAGPIE_RAWS/shoots \
    --out ../magpie-data/_scratch/r2-pulse/inventory --rated ../magpie-data/_scratch/r2-pulse/final/bursts.csv
```

- Options: `--items 1-46` (default all), `--step 0.14`, `--z 1.645`.
- Outputs: `frames.csv`, `bursts.csv`, `detector.txt`, PNGs, `meta_cache.json` (reused).
- The pulse script takes a minute or two on 30 items, mostly the null draws. The inventory takes about 25 s.
- Items 23 and 26 are excluded in the script (EXCLUDE). Item 27 is reported with and without.

## 8. Derived, checked, guessed

- Checked on the data: every number in sections 3-5. The run log is `magpie-data/_scratch/r2-pulse/interim.log`.
- Derived:
  - se_rel as the within-burst se;
  - the thin-lens fd_px;
  - the false-flag rate of a per-frame z rule without the null (checked by the null draws).
- Guessed, not fitted: the label thresholds (run lengths 3 / 4, 0.5 and 1 log2, 30 % for hunting, 6 px for miss-all, se
  gate 1.0). They are first choices for the user to judge on the plots.
- Not separated: motion against defocus in the pair scale (KNOWLEDGE 5m). An unmarked motion frame reads as a departure.
