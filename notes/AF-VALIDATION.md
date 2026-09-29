# Validation of AF-FINDINGS.md (R5 II bird-takeoff Servo AF test)

Independent re-analysis, 2026-09-23. I recomputed everything from `cr3/*/bird_frames.csv` and `bird_cache.json` with my own code. The only exceptions: `af_bird.py`'s geometry helpers (`apply`, `screen_depth`, `focus_on_ruler`), which I imported to recompute focus peaks from the cached strip profiles, and `af_compare.py`, which I ran only to compare against. Scripts and intermediate files are in `<scratch>/validation/`:
- `lib.py`, `tk.py`: loader and per-takeoff table
- `twig.py`: crossing table
- `strip.py`, `spot.py`: focus-strip re-analysis and visual sheets `sheet_MAGPIE_*.png`
- `T2.pkl`, `C7.pkl`, `strip.pkl`: intermediate tables

I did not rerun `af_bird.py` on the CR3s, so no cache files were created. I extracted three JPEGs for visual checks with `exiftool -b -JpgFromRaw` and read raw maker-note AF boxes for a few stills.

## Summary

- **Stand:** the core mechanism does.
  - The AF box trails the bird and later freezes, and the freeze is real. While a box is frozen, the lens (read independently from the dot strip) moves a median 7.5 mm while the head moves 80 mm.
  - The lens sits on the box, not the bird.
  - The focus error changes sign with direction.
  - A/D has no detectable effect.
  - None of the clean-takeoff contrasts between presets is significant.
- **Need corrections:**
  - F4's mm figures are quoted with frozen frames left out, and with every still included the misses are about 30–50% larger.
  - F5's "first soft" time depends on the definition and the scenario mix.
  - F2's "before the full press" holds for only about two thirds of freezes. The right argument is different: the freeze onset tracks time since takeoff (slope 1.01), not position in the burst.
  - F1 and F2 ranges need small widening.
- **Fall:** F17 as stated. The strip focus distance lies inside the lens-reported focus-distance bracket in only 13% of stills (a median −67 mm offset, plausibly sensor plane vs projection centre). It correlates with it at r = 0.90.
- **Weak:** F12 (twig cost at TS 0) is not significant and is confounded with turn angle and session. The "old flat-screen data agree" half of F10 is not independent: the pooled p = 0.009 reuses the batch 7 crossings, and the old data alone give p = 0.20. The old TS +2 group isn't even flat-screen: it is the turned-monitor trial at on-screen speed 0.36.
- **Unverifiable:**
  - Parts of F6 and F13: the M 0/0 and Case Auto Standard flat-screen stills (R52_4860–6525) are **not** in `cr3/batch3`, which holds only TS −1/+1 and TS +1/+2, contrary to the Data table.
  - F15's batch 2 half.
  - F16, which is a user ruling.
- **Most important problem: F10**, the only positive setting effect and the basis of recommendation 1, is a single-session result.
  - The three TS twig runs were shot back to back in the order TS −2 → 0 → +2, so TS is perfectly confounded with time.
  - The effect lives almost entirely in the slow and medium takeoffs. At fast takeoffs the twig coincides with the ordinary loss and every TS loses the bird.
  - Excluding scenario 1 (slow), it is 2/11 vs 0/12 (p = 0.22).
  - Within that session the result is statistically solid: a takeoff-level test stratified by scenario gives p = 0.010 for TS −2 vs +2, and p = 0.0016 for the trend across the three levels. It deserves an interleaved replication before it carries a recommendation.
  - TS −1 was never tested against TS 0 or +1 with twigs in one session. On the flat screen, TS −1 and TS +1 kept the bird equally often (9/12 vs 12/16).

## Verdicts

| ID | Verdict | One-line reason |
|---|---|---|
| F1 | CONFIRMED WITH CORRECTIONS | Lag 24–50 ms median (depth), 61–64 (flat). Freezing in 30–88% of takeoffs. First loss 229–333 ms (clean depth 275–333) |
| F2 | CONFIRMED WITH CORRECTIONS | Freeze is real (lens stays put). Only ~66% of onsets fall before burst index 15, but onset follows takeoff time (slope 1.01), not the press. 3/253 recoveries (21/48 in the tilt trial) |
| F3 | CONFIRMED | Focus − box 0 to −9 mm (pooled, not frozen). Not circular. Perched baseline shows ±5 mm measurement bias |
| F4 | CONFIRMED WITH CORRECTIONS | Sign flip is robust. Quoted mm exclude frozen stills. All stills: approaching +19…+25 mm (pooled) / +24…+32 (per takeoff), receding −23…−44 |
| F5 | CONFIRMED WITH CORRECTIONS | 148–221 ms with the author's rule. With 2 consecutive soft stills, 167–287. Scenario range 136 (fast) to 357 ms (slow) |
| F6 | CONFIRMED (2 of 4 presets) / UNVERIFIABLE (other 2) | TS −1/+1 vs TS +1/+2: −14 ms [−46, +15], lag equal. M 0/0 and Case Auto stills are missing |
| F7 | CONFIRMED (as "no difference detected") | All p ≥ 0.08. CIs are wide (first soft −44 ms [−104, +14]) |
| F8 | CONFIRMED | Reproduced exactly: 26/16/30%, +4 pts [−23, +33]. Scenario-balanced: 25/15/24% |
| F9 | CONFIRMED | Batch 6 step +11 [−4, +25], p = 0.14. Consistent with session noise |
| F10 | WEAK (batch 7 part: significant but order-confounded; flat-data part: REFUTED as independent support) | See the F10 section |
| F11 | CONFIRMED (no difference detected, low power) | But TS and A/D are confounded in these presets, and one contrast was borderline (+16 pts [+0.5, +31], p = 0.06) |
| F12 | WEAK | 46% → 26%: −20 pts [−47, +10], p = 0.22. Turn −27° vs −32° and session confound |
| F13 | UNVERIFIABLE (flat) / CONFIRMED (receding, cross-session) | Flat Case Auto and M 0/0 data are absent |
| F14 | CONFIRMED | Perched jitter 0.008 (TS +1/+2) vs 0.027 (TS −1/+1). Flips 0.86 vs 0.97 per takeoff |
| F15 | CONFIRMED WITH CORRECTIONS | Batch 3: head → body at the twig and the lag jumps, in both settings. Batch 7 TS 0 mostly keeps the head box (74% → 68%). Batch 2 half unverifiable |
| F16 | Not validated (user ruling) | Out of scope by instruction |
| F17 | REFUTED as stated | Strip focus within the lens bracket in 13% of stills, offset −67 mm median, r = 0.90 |

---

## Data integrity (applies to everything)

- **Coverage:** all 12,375 decoded stills load, in 446 takeoffs.
  - Batch 7 has 107 takeoffs (14 + 24 + 43 + 11 + 15), not the 112 in AF-THEORIES.
  - `cr3/batch3` spans R52_6526–8710 with only `TS −1 AD 1` (40 takeoffs) and `TS 1 AD 2` (35). The Data table's claim that it also holds M 0/0, Case Auto Standard and R52_4860–6525 is wrong.
- **Takeoff grouping is sound:**
  - Every takeoff has one (rep, scen, setting) and spans under 3 s.
  - None of the 449 camera bursts (gap > 0.2 s) contains more than one takeoff.
  - Screen t_ms and camera timestamps agree: within-takeoff residual median 18 ms, 90th percentile 22 ms.
  - Only 16 of about 12,000 consecutive pairs have non-monotonic t_ms. The worst is batch 7 takeoff 79 (R52_3054/3055, a pre-takeoff page stall and one misdecode).
  - No takeoff-ID collisions across files or sessions: keys include the folder.
- **Burst structure:** median burst length is 27 stills, and takeoff falls at a median burst index of 5.

## Analysis audit

### Mirror sign conventions

- **Head side:** in mirrored stills the eye sits −0.65 body heights from the bird-box centre, and +0.56 in normal stills. `face()` is right. For example, R52_0585 (batch 7, mirrored) has eye_x 5242 near the left edge of the bird box 5096–5900.
- **Box lag:** positive in both directions (<3% negative). Z grows along the flight when mirrored (857 → 947 mm) and shrinks when not (1006 → 920).
- **Occlusion:** twig occlusion is computed in the page's unmirrored frame against the unmirrored twig mask, which is consistent because both are mirrored together.
- **Verdict:** no sign error.

### Focus strip

- **Alternative normalisations:** I recomputed the peak from the cached `_ruler` profiles with no width scaling, width^0.5 and width². Focus − box moves by ≤ 1.3 mm in every case (`strip.pkl`). A centroid peak shifts approaching values by about 6 mm, because the profile is asymmetric, with a longer tail toward the near side.
- **Baseline bias:**
  - On settled perched stills (box unchanged), focus − box is −5 mm (MAD 7) for a bird left of centre and +2 mm (MAD 3) right of centre.
  - Both offsets point toward the image centre. That fits a small centre bias (lens field curvature or vignetting interacting with the peak finder), or genuine small offsets.
  - Either way, the measurement floor is about ±5 mm. Focus-minus-box differences of a few mm (the −6 vs −2 mm "lens stops short when receding" in AF-THEORIES) are at that floor.
- **Visual checks** (sheets in the scratchpad):
  - R52_1320 (batch 4, perched, TS −1/+1): the strip is visibly sharpest at u ≈ 0.4–0.5, with the bird at u ≈ 0.23. The camera really focused about 60 mm in front of a stationary perched bird for about 30 stills (R52_1309–1335, large body box).
  - R52_0692 (batch 7, TS 0/A/D −2, t = 420 ms): focus at u ≈ 0.58 (969 mm), visually confirmed, while the box sits at u 0.27 (1040 mm). The lens hadn't followed a box that jumped.
  - The strip reads correctly in both far-off cases, and the markers don't leak into it (the strip starts at 1.5 marker widths).
- **Detection rate:** focus_state 'ok' in 95–100% of stills.

### Frozen box

- **Raw metadata:**
  - The maker-note (`[Canon]`) and CTMD timed-metadata (`[Track4]`) copies of AFAreaX/Y agree.
  - Before a freeze, the box moves still to still. R52_3062–3070: x 980 → 724 → 496, then 696 fixed for 6 or more stills while the bird flies on.
- **Real, not stale:** in 158 takeoffs with frozen stills that have a focus reading, the lens moves a median 7.5 mm (within-run SD 4.8 mm) while the head moves 80 mm. Focus stays within +5 mm (IQR −7 to +20) of the frozen box. Stale reporting with live tracking would show the focus following the bird.
- **Rule check:** my own rule (3+ identical stills, eye moving more than 0.5 body heights from the run start, computed from pixel eye positions) matches `mark_frozen` in rate and timing in every series except the old tilt trial.

### F3 circularity

- z_box comes from the box centre through the inverse homography. z_focus comes from the strip peak.
- They share only the homography/Z function, so a scale error would scale both by the same few percent.
- **Not circular.**
- Note that "lens focuses on the box" is what phase-detect AF on a flat screen must do. The informative part is that the box, not the bird, sets the error, and that holds.

### Twig crossings

The definition is identical for all TS groups, and the groups are matched on:
- crossing start times (median 210 / 212 / 202 ms for TS −2 / 0 / +2);
- turn angle (−31.4 / −31.8 / −30.2°);
- speed (1.00–1.02);
- lag just before (8–30 ms);
- scenario mix, roughly: scenario 1 had 5 / 7 / 4 qualifying crossings, including second twigs.

What does differ, and matters:

1. **Crossing timing sorts by scenario.** Fast takeoffs (3, 5) meet twig A at 144–180 ms, which coincides with ordinary loss. In clean receding runs, P(box on bird | on just before) at that time is 0.42 (scenario 3) and 0.00 (scenario 5). All TS groups lose these crossings.
2. **The discriminating crossings are slow takeoffs at twig A:** TS −2 3/3 kept, TS 0 3/4, TS +2 0/3.
3. **Twig B crossings** (4–7 per group) start with the box already trailing.
4. **Time order:** the runs were shot consecutively (19:05, 19:07, 19:09), in TS order.

**Expected kept from clean runs:** conditioning on the box being on before the twig, clean receding takeoffs predict about 9.4–10.8 kept per group. Observed: 6, 4 and 0. So twigs cost tracking at every TS, beyond the ordinary loss, and most at +2. The caveat is that the clean baseline was shot at −27° rather than −31°.

### Other code observations

- **Depth scale:** depth uses the nominal 50 mm focal length. At about 0.9 m the effective focal length differs by a few percent, which scales all mm figures slightly without changing signs.
- **`af_compare.first`** uses `af_overlap` even for multi-box stills. My single-box version differs from it by < 10 ms in series means.
- **`b7_an.py`** uses plain means over takeoffs. With 11 takeoffs (A/D +2: 3 slow, 2 of each other), scenario imbalance moves in-focus 200–400 ms from 24% (balanced) to 30% (plain).

## Findings in detail

### F1

- **Box lag, 100–300 ms (median of per-takeoff medians):** 24–50 ms in the depth series, 61–64 ms on the flat twig scene.
- **Frozen at some point:**
  - 54–82% in the clean depth series;
  - 30% at 38° (n = 10);
  - 71–88% in the twig series;
  - 68–77% on the flat screen.
- **First loss (mean, never lost = 600):**
  - clean depth: 275 (TS −1/+1 approaching) to 333 ms (TS −1/+2 receding);
  - TS +2 with twigs: 229;
  - flat: 215–229.
- **Correction:** "260–320 ms" becomes about 275–335 ms for clean depth takeoffs, and 215–230 on the flat twig scene.

### F2

- **Timing:** first frozen still median 244–336 ms (depth), 240–276 (flat). This matches.
- **Pre-capture claim:**
  - Freeze onset (the last still where the box moved) sits at a median burst index of 13, and 66% of onsets fall at index ≤ 14. If pre-capture is 15 stills (0.5 s, which I could not confirm from metadata: no pre-capture tag exists), a third of freezes start at or after the full press.
  - The better evidence that the press doesn't cause it: regressing onset index on takeoff index gives slope 1.01 (r = 0.81). The freeze follows the bird's clock, not the burst's.
- **"Never finds it again":** true for 250/253 freezes in batches 3–7. The 3 exceptions are early (92–132 ms, batch 4 takeoffs 11, 47, 123) and probably one-frame-late artefacts. It is not true in the old tilt trial: 21/48 recovered.

### F3

- **Tracking, 150–300 ms, not frozen (pooled):** focus − box is 0 to −9 mm. Per takeoff it is −1 to −7 mm, and +1 in the twig runs.
- **Error decomposition:** box − head (+26 to +33 approaching, −23 to −48 receding) accounts for nearly all of focus − head.
- **Perched baseline:** −4.4 mm (approaching layout), +2.1 mm (receding). So "0 to −8" is within about 5 mm of the measurement floor.
- **Frozen stills:** the lens stays near the box (see above).

### F4

The author's figures match exactly the pooled median over 150–300 ms **with frozen stills excluded**: approaching +14…+17, receding −21…−28, 38° −30.5. With all stills:

| Series | Pooled median 150–300 | Per-takeoff mean of medians | Head dz/dt |
|---|---|---|---|
| Approaching (batch4, 3 series) | +19 / +25 / +19 | +23.5 / +31.5 / +26.2 | −514…−555 mm/s |
| Receding clean (batch4–7) | −23 … −32 | −30.5 … −36.1 | +524…+613 |
| Receding 38° (n = 10) | −35.5 | −44.6 [−68, −28] | +787 |
| Receding twig block (−30…−32°) | −34 … −44 | −44 … −50 | +639…+685 |

- **Sign flip:** robust, with CIs far from 0.
- **38° vs 25°:** the ratio of misses (1.34–1.42) tracks the ratio of dz/dt (1.46), and focus lag stays 47–51 ms. The fixed-lag mechanism is supported.
- **Correction:** say whether frozen stills are excluded. For "how soft is the picture", all stills is the right choice.

### F5

- **Author's rule** (first still with |err| > 1 DOF): 148–221 ms (38°: 148; Case Auto approaching, including folded wings: 174).
- **Why it's fragile when approaching:** 4–12% of perched stills are already outside the DOF in the approaching layout (for example the R52_1309–1335 misfocus). One noisy still sets "first soft" early.
- **Two consecutive soft stills:** approaching 233–287 ms, receding 190–240 ms (38°: 167).
- **By scenario:** fast 136–149 ms, medium 164–177, slow 296–357.
- **Correction:** "about 150–290 ms depending on definition and direction, 140 ms (fast) to 350 ms (slow)". It holds in every setting.

### F6

- Batch 3 has only 2 of the 4 presets.
- **Balanced first loss:** 224 (TS −1/+1) vs 212 (TS +1/+2); difference −14 ms [−46, +15], p = 0.42.
- **Lag:** 67 vs 68 ms.
- **Second bird:** 85% vs 89%.
- M 0/0 and Case Auto Standard can't be checked.

### F7 (batch4, approaching)

Case Auto Standard vs TS −1/+1:

| Measure | Difference | p |
|---|---|---|
| First loss | +13 ms [−58, +84] | 0.71 |
| First soft | −44 ms [−104, +14] | 0.15 |
| In focus 0–300 | +3 pts [−7, +12] | 0.54 |
| Focus lag | −7 ms [−16, +1] | 0.08 |

- TS +1/+2 (n = 14) vs TS −1/+1: all differences have p > 0.37.
- Case Auto includes 11 folded-wing takeoffs and mixes f/1.4 and f/1.6.
- **Verdict:** "no difference detected", with differences up to about 50 ms or 20 points not excluded.

### F8

- Reproduced: in focus 200–400 ms is 25.7 / 16.0 / 30.0%.
- **A/D +2 − A/D −2:**

| Measure | Difference | Permutation p |
|---|---|---|
| In focus 200–400 | +4 pts [−23, +33] | 0.76 |
| Focus lag | −2 ms [−10, +7] | – |
| Focus − box | −0.8 mm [−4.3, +3.0] | – |
| Focus − head | +3.5 mm [−6.6, +13.6] | – |

- **Scenario-balanced:** 25 / 15 / 24%.
- **Within-series spread:** inside A/D −2, the 17 f/1.6 takeoffs scored 32% against 10% for the 7 f/1.4 ones.
- **Verdict:** confirmed as a null with low power.

### F9

- **Batch 6 step:** TS −1/+2 − TS −1/+1 = +11 pts [−4, +25], p = 0.14.
- **Batch 5 contrast:** TS +1/+2 − TS −1/+1 = +16 [+0.5, +31], p = 0.063, the only near-significant preset contrast. It is 1 of about 25 tests and vanishes under any multiplicity correction.
- **Between-session spread:** clean TS 0/A/D 0 (16%) vs Case Auto receding (27%) is a +11 pts cross-session gap, consistent with the "±10 points between sessions" noise.

### F10

**Batch 7, reproduced:**
- Kept (box on the bird at the first clear still): TS −2 6/16, TS 0 4/18, TS +2 0/16.
- Fisher tests: TS −2 vs +2 p = 0.018; TS −2 vs 0 p = 0.46; TS 0 vs +2 p = 0.11.

**Independence:** crossings within a takeoff aren't independent, so I also tested at takeoff level.
- First qualifying crossing per takeoff: 5/13 vs 0/15, Fisher p = 0.013.
- Permutation within scenario strata, "any crossing kept": TS −2 vs +2 one-sided p = 0.010; trend over −2/0/+2 p = 0.0016 (unstratified 0.007).

**Where the effect sits:**
- The kept crossings are 4 slow, 1 medium and 1 looks-away at TS −2, and 4 slow at TS 0.
- Excluding scenario 1: 2/11 vs 0/12, p = 0.22.
- So TS matters where the bird is still trackable at the twig (slow and medium takeoffs, twig A at 190–300 ms).

**Confounds:** the order confound (−2, then 0, then +2, 2 minutes apart) can't be removed from these data.

**Old flat-screen data:**
- **TS −1/+1:** 9/12 (batch 3).
- **TS +1/+2:** 12/16 in batch 3, plus 0/2 from the tilt trial (af_compare merges them by case name).
- **TS +2/+2 (the "44%"):** 4/9, entirely from `batch_tmp_displaytilt`. That is a turned monitor with an approaching bird, a different session, and on-screen speed 0.36 at those takeoffs.
- **Old data alone:** TS −1 vs +2 = 9/12 vs 4/9, p = 0.20. On the same flat scene TS −1 and TS +1 are equal (75% vs 75%).
- **The quoted p = 0.009** is reproduced only by pooling old TS −1 with batch 7 TS −2 against old TS +2 with batch 7 TS +2. It isn't independent support.

**Verdict:** within-session evidence that TS +2 drops the bird at twigs more than TS −2 in slow and medium takeoffs, but unreplicated and order-confounded. The flat-screen "agreement" should be removed or reworded as "not inconsistent".

### F11

- **Approaching (batch4, TS +1/+2 − TS −1/+1):**
  - first loss +40 ms [−59, +150];
  - in focus 200–400 +2 pts [−20, +27];
  - first soft +3 ms.
- **Receding (batch5):**
  - first loss +17 ms [−63, +95];
  - in focus 200–400 +16 [+0.5, +31], p = 0.06;
  - box on bird 300–400 +5 [−23, +34].
- These presets change TS and A/D together, so this isn't a clean TS test.
- **Verdict:** no difference detected, and CIs of ±25 points or ±100 ms don't exclude moderate effects.

### F12

- **Box on bird 300–400 ms, TS 0/A/D 0:** clean 46% (n = 27) vs twigs 26% (n = 16).
- **Difference:** −20 pts [−47, +10], p = 0.22. Balanced by scenario: 29% vs 17%.
- **200–300 ms:** −8 [−32, +17].
- **Confounds:** the twig block was shot after the monitor moved to −31.8° (clean block −27.3°, head dz/dt 662 vs 589 mm/s), in a different part of the session.
- The crossing-level comparison against clean baselines (see audit) does point the same way.
- **Verdict:** WEAK.

### F13

- The flat-screen half is unverifiable (data absent).
- **Receding, balanced in focus 200–400:**
  - Case Auto Standard (batch4): 23%;
  - TS −1/+2 (batch6): 25%;
  - TS +1/+2 (batch5): 30%.
- These are all different sessions.
- **Verdict:** consistent.

### F14

- **Batch 3 perched jitter** (body heights per still, mean): TS +1/+2 0.008, TS −1/+1 0.027.
- **Head/body flips per takeoff** (−500 to 400 ms): 0.86 vs 0.97.
- **Depth batches:** TS +1/+2 is no worse than the others (jitter 0.001–0.005).
- The highest jitter anywhere is TS +2/A/D 0 with twigs (0.042), which fits F10.

### F15

- **Batch 3 (occlusion ≥ 0.4), head-box share on the bird, before → during → after the twig:**
  - TS −1/+1: 52% → 19% → 8%, with lag 28 → 118 → 130 ms;
  - TS +1/+2: 94% → 21% → 0%, with lag 16 → 54 → 123 ms.
- **Batch 7 (occlusion > 0):** TS 0 keeps mostly head boxes (74% → 68% → 67%) while the lag doubles (22 → 44 ms). TS −2 goes 78% → 53% → 29%, and TS +2 93% → 38% → 0%.
- **Verdict:** the lag jump is universal, but the head-to-body switch is not "in every setting".

### F17

- Over 6,499 depth stills, z_focus lies inside [FocusDistanceLower, Upper] in 13%.
- **z_focus − bracket middle:** median −67 mm (IQR −82 to −48), consistent across folders (−63 to −77).
- **Agreement in shape:** r = 0.90, fitted slope 0.76 (attenuated by bracket quantisation and noise).
- **Likely cause:** Canon reports distance from the sensor plane, while the homography gives distance from the projection centre, about 60–70 mm apart at this focus.
- **Correction:** "consistent after a constant offset of about −67 mm". This doesn't affect the relative (focus − head, focus − box) results.

## Statistics

- **Unit of analysis:** per-takeoff inference is used throughout. My bootstrap intervals (10,000 resamples of whole takeoffs) match the author's to within a few points, for example +4 [−23, +33] vs [−22, +32].
- **Multiplicity:** about 25 setting contrasts are reported or implied (F6–F13 plus the notes). At a Bonferroni level of 0.002:
  - only the direction effect (F4) and the batch 7 TS trend at twigs (p = 0.0016) survive;
  - every other nominally interesting contrast is noise-level: batch 5 +16 pts (p = 0.06), batch 6 +11 (p = 0.14), Case Auto approaching first soft (p = 0.15).
- **Power:** the "Limits" section understates the noise.
  - Differences in in-focus share have 95% CIs of ±15–30 points with 11–33 takeoffs.
  - First-loss differences have ±30 ms (flat) to ±60–100 ms (depth, where some takeoffs never lose the bird).
- **Session and order confounds:**
  - Every contrast within batch 7 is between consecutive blocks.
  - The monitor turn changed between the A/D block (−26.5 to −28.6°) and the twig block (−30 to −32°).
  - f/1.6 appears only in the first 17 A/D −2 takeoffs, and in parts of batch4 and the tilt trial.
- **No monotonic drift within runs:** first vs second half, in focus 200–400 changes +3 to +7 points, all CIs spanning 0.
- **Scenario composition dominates any in-focus measure:**
  - Slow takeoffs are 62–84% in focus at 200–400 ms, fast ones 0–5%.
  - Small series with 2–3 per type (A/D +2, TS +1/+2 approaching) should be compared balanced by scenario.

## Broad look: what the findings miss

1. **Scenario is the biggest factor by far.**
   - First loss: slow 540–557 ms, fast 157–184.
   - Freezing: slow 26–27%, fast 85–94%.
   - The whole-series differences between settings are tiny by comparison.
2. **Head vs body box matters for focus.** Tracking stills 100–300 ms, on the bird, not frozen:

   | Direction | Box | In focus | Box − head |
   |---|---|---|---|
   | Receding | Head | 57% | −6 mm |
   | Receding | Body | 31% | −20 mm |
   | Approaching | Head | 82% | +6 mm |
   | Approaching | Body | 69% | +14 mm |

   Body boxes lag more. Whatever keeps the head box (TS 0 at twigs in batch 7) should help.
3. **The perched bird in the approaching layout mostly got a body box** (head-box share 12–39%, against 86–100% receding). The camera sometimes held focus about 50–60 mm in front of the stationary bird (R52_1309–1335, R52_0358–0361, visually confirmed). The far, left-side perch is a harder detection case, and that may partly explain approaching vs receding differences.
4. **Eye visibility** (scenarios 4 and 5 hide the eye) lowers the head-box share only modestly: 66% vs 74% of on-bird stills.
5. **The second bird never matters in depth batches:** 0–2% of takeoffs, against 85–89% on the flat pinned scene. The flat-screen loss numbers (F1, F6) are partly second-bird captures (42–51% of takeoffs while the main bird was still in frame).
6. **Frozen boxes and soft stills:** during a freeze, focus − head has a median of −81 mm (receding and approaching pooled), always far outside the DOF. So freezing, not trailing, is what makes the late stills soft.
7. **Twigs cost tracking at every TS** relative to clean baselines (expected about 10 kept per 16–18 crossings, observed 0–6). That is a stronger statement about obstacles than F12.

## Recommendations review

1. **TS −1 or −2 with twigs.**
   - **Direction:** supported for −2 vs +2 in one order-confounded session. −1 is extrapolated: TS −1 was never compared with TS 0 or +1 at twigs in one session, and on the flat screen it equalled TS +1.
   - **Wording:** "Lean to low TS (−2 did best, +2 worst in one 45-takeoff twig session). The effect showed in slow and medium takeoffs; in fast ones every TS lost the bird at the twig. Unreplicated."
   - **Drop:** "+2 lost the bird at every twig crossing" is literally true (0/16), but most of those crossings were lost at every TS.
2. **A/D: whatever you prefer.** Follows. Add that the test could only exclude effects larger than about ±25 points.
3. **Case Auto Standard as a clean default.** Follows as "no worse than the presets tested". It wasn't shown better.
4. **Focus lost about 200 ms after takeoff.**
   - Follows as an order of magnitude, but depends on launch speed: about 140 ms fast, about 300+ ms slow.
   - More DOF helps directly, since the miss is a fixed time lag of about 50 ms times the rate of distance change.
   - "A slower-launching subject" isn't a setting, so drop it.
5. **"Erratic" is off-screen behaviour.** Reasonable as a hypothesis: nothing erratic was measured. The second sentence leans on recommendation 1 and should inherit its caveat.

## Suggested further tests (monitor, camera, simulator only)

1. **Interleaved TS twig replication.** TS −2 / +2 / 0 in ABCCBA blocks of 5 takeoffs, `twigs=1&seq=12` (slow and medium, where TS mattered), about 15–20 takeoffs per TS, without moving the monitor.
   - *Decides:* whether F10 is TS or session drift.
   - Add TS −1 vs +1 in the same session to decide whether "−1" belongs in recommendation 1.
2. **Twig vs clean at the same turn.** Toggle `o` every 5 takeoffs at TS 0, same angle.
   - *Decides:* F12, the size of the obstacle cost.
3. **Strip calibration from stills you already take.** With the page paused (`p`) or `freeze=T&sc=N`, shoot the perched bird at a few screen positions with AF, then compare focus − box on those stills.
   - *Decides:* whether the ±5 mm centre-ward offsets are measurement bias. That sets how much of "lens stops short of the box" is real.
4. **A/D with more power, if it's still of interest.** 38° turn (dz/dt about 790 mm/s), `seq=12`, A/D −2 vs +2 interleaved, about 40 takeoffs each.
   - *Decides:* A/D effects down to about 15 points. Smaller effects would need impractical sample sizes on a screen.
