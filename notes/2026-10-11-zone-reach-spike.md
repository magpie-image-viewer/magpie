# Zone Reach spike (2026-10-11)

Spike on branch `zone-reach`. Implements eagle's Zone Reach *(proposed)* per `notes/eagle/2026-10-11-af-zone-expansion-design.md` (sections 5, 10, 11) with eagle's constants unchanged. Throwaway code in `analysis-scripts/rawnoise/zonereach/`. No runtime change, no version bump, no verdict: the kill list below is mechanical and the user decides. All grades are human grades (spot 9 round, round 7); the depth audit in section 6 is an agent label.

Bulk output (caches, sheets, eval.txt) is in the scratch folder (`ZR_OUT`). Scripts read `ZR_OUT` and `MAGPIE_SCRATCH`.

## 1. T0: Q_STOP

Synthetic straight steps (720 runs, 90 conditions x 8 repetitions) through the same reader. Log-log fit of the standard error of log2 s against Q (sum of coarse z1 z2 over the core): log se = 6.066 - 0.591 log Q. Q at se 0.30 = 219000 (`Q_STOP`). The binned-median crossing is Q 267000. Caveat: Q is not a sufficient statistic of se. Q at se 0.30 from per-condition fits runs from about 177000 to 275000 with blur and edge length. Runs with Q within -20 % / +25 % of the fit value have median se 0.306.

## 2. T1: AFTrackingArea mapping

The four values are (cx, cy, w, h), centre based, in embedded-JPEG pixels, the same frame as the AF boxes. My first derivation (x0, y0, w, h, top-left) was wrong; sheets of 57 Eye/Face frames and the offset statistics from the centre reading fit, including Rotate 270 frames. The `15 00` tracking-record validity rule is not checked (unverified). The tracking area is smaller than the AF box on most spot-9 frames (about 100-160 px against 226 px).

## 3. Implementation notes and choices the design did not fix

- Seed: tracking area when valid and Eye or Face in the parts, else the AF box. L_box is the long side of the seed.
- Detector instance: `subject._run_region` on a crop of seed centre +- 12 L (DET_CTX, my choice; `segment_box` returned nothing for small face seeds because its match is against the AF box). The mask with the smallest gap to the seed centre is taken if the gap is <= 0.25 L (GAP_MAX, my choice), else state `nomask`.
- Q_STOP 219000 from T0. Other constants as in the design.
- Rule A: AF box grown by 0.5 L per side, 32 px margin (my choice), library box measure, library level. Run on the 74 labelled rows only.
- Rule S: sharpest accepted RAW window within reach.
- Score: rescue model F1 without fa_tile75 (`spot9.fit_rescue()`); level cuts 0.78 / 0.31 / 0.14.
- The no-reading score is -1 in AUCs (below every p). "Forced" runs Zone Reach on every frame (the paired comparison). "Trigger-faithful" keeps the box rescue where it is accepted (eagle rule) and uses Zone Reach on the rest.
- Pipeline check: the box reading of this pipeline against the strata: median |dp| 0.003 (n 49), max 0.29; box x_E median |diff| 0.015 (n 54), max 1.57.

## 4. Results (raw output of `zr_eval.py`)

```
## Pipeline check (box reading of this pipeline against the strata)
- box x_E of this pipeline (zone = the AF box, window = the grown window) vs the strata x_E (rawedge.read): n 54, median |diff| 0.0146, max 1.5724
- the rescue p from it vs the strata p_R: n 49, median |diff| 0.0029, max 0.2856
- box state of this pipeline: edge 55, none 19, texture 0

## D1 spot 9 (human grades): 24 frames, graded soft/mid/sharp 24, bursts 23
- grades: soft 5, mid 11, sharp 8
- seed: tracking 24, box 0 (all 24 frames)
- mask (detector instance under the seed): ok 24, nomask 0
- box rescue (strata p_R) available 20; eagle rule 12

### D1 forced (Zone Reach runs on every frame, the paired comparison)
- coverage (accepted reading): 6 of 24 = 0.250
- coverage by seed: tracking 6 of 24, box 0 of 0
- ZR state: edge 6, conflict 0, none 18, nomask 0
- sharp level: n 1 (bursts 1), sharp-or-mid precision 1.000 [1.000, 1.000], sharp alone 1.000
- sharp or likely level: n 2 (bursts 2), sharp-or-mid precision 1.000 [1.000, 1.000], sharp alone 0.500
- AUC of p_ZR vs sharp, all 24 graded frames (no reading = -1): 0.426 [0.250, 0.625]
  frames with a reading only (n 6): 1.000 [1.000, 1.000]
  box rescue p_R, same 24 frames: 0.711 [0.472, 0.921]
  paired AUC difference ZR minus box rescue: -0.285 [-0.573, -0.004]
- AUC of p_ZR vs sharp-or-mid, all 24 graded frames (no reading = -1): 0.526 [0.267, 0.711]
  frames with a reading only (n 6): 0.400 [0.000, 0.800]
  box rescue p_R, same 24 frames: 0.574 [0.302, 0.843]
  paired AUC difference ZR minus box rescue: -0.047 [-0.357, 0.281]
- seed tracking (n 24): grades soft 5,mid 11,sharp 8; AUC vs sharp 0.426 [0.250, 0.625], box rescue 0.711 [0.472, 0.921]

### D1 trigger-faithful (a frame whose box rescue is accepted keeps it, Zone Reach runs on the others)
- coverage (accepted reading or an accepted box rescue): 13 of 24 = 0.542
- coverage by seed: tracking 13 of 24, box 0 of 0
- ZR state: edge 6, conflict 0, none 18, nomask 0
- sharp level: n 5 (bursts 5), sharp-or-mid precision 1.000 [1.000, 1.000], sharp alone 0.600
- sharp or likely level: n 8 (bursts 8), sharp-or-mid precision 0.875 [0.625, 1.000], sharp alone 0.500
- AUC of p_ZR vs sharp, all 24 graded frames (no reading = -1): 0.562 [0.295, 0.844]
  frames with a reading only (n 13): 0.833 [0.545, 1.000]
  box rescue p_R, same 24 frames: 0.711 [0.472, 0.921]
  paired AUC difference ZR minus box rescue: -0.148 [-0.358, 0.021]
- AUC of p_ZR vs sharp-or-mid, all 24 graded frames (no reading = -1): 0.526 [0.263, 0.783]
  frames with a reading only (n 13): 0.700 [0.400, 1.000]
  box rescue p_R, same 24 frames: 0.574 [0.302, 0.843]
  paired AUC difference ZR minus box rescue: -0.047 [-0.242, 0.184]
- seed tracking (n 24): grades soft 5,mid 11,sharp 8; AUC vs sharp 0.562 [0.295, 0.844], box rescue 0.711 [0.472, 0.921]

### D1 per frame (grade, kind, box p_R, ZR state k radius p level, S level, A level)
- R52_1428.CR3 iso 20000 ge6400 grade mid     kind tracking L 106 R 159 | box p_R - | ZR none k 6 r 159 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_2340.CR3 iso 16000 ge6400 grade soft    kind tracking L 113 R 170 | box p_R 0.66 | ZR none k 6 r 170 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_1640.CR3 iso 25600 ge6400 grade mid     kind tracking L 85 R 128 | box p_R - | ZR none k 6 r 128 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_3232.CR3 iso 10000 ge6400 grade mid     kind tracking L 99 R 148 | box p_R 0.00 | ZR edge k 6 r 148 p 0.00 lv 0 | free edge lv 0 | S lv -1 | A soft
- R52_0424.CR3 iso 3200 1600-5000 grade mid     kind tracking L 113 R 170 | box p_R 0.86 | ZR none k 6 r 170 p - lv -1 | free none lv -1 | S lv -1 | A likely
- R52_1980.CR3 iso 16000 ge6400 grade mid     kind tracking L 113 R 170 | box p_R 0.98 | ZR none k 6 r 170 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_1972.CR3 iso 20000 ge6400 grade mid     kind tracking L 106 R 159 | box p_R 0.99 | ZR none k 6 r 159 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_1936.CR3 iso 20000 ge6400 grade mid     kind tracking L 106 R 159 | box p_R 0.03 | ZR none k 6 r 159 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_2856.CR3 iso 12800 ge6400 grade soft    kind tracking L 156 R 198 | box p_R 0.20 | ZR none k 5 r 195 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_1280.CR3 iso 16000 ge6400 grade soft    kind tracking L 128 R 192 | box p_R - | ZR none k 6 r 192 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_2716.CR3 iso 8000 ge6400 grade soft    kind tracking L 99 R 148 | box p_R 0.26 | ZR edge k 6 r 148 p 0.24 lv 1 | free edge lv 1 | S lv 1 | A soft
- R52_1900.CR3 iso 20000 ge6400 grade sharp   kind tracking L 113 R 170 | box p_R 0.74 | ZR edge k 6 r 170 p 0.81 lv 3 | free edge lv 3 | S lv 2 | A soft
- R52_0524.CR3 iso 6400 ge6400 grade sharp   kind tracking L 106 R 159 | box p_R 0.92 | ZR none k 6 r 159 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_0380.CR3 iso 8000 ge6400 grade mid     kind tracking L 135 R 202 | box p_R 0.10 | ZR edge k 3 r 101 p 0.08 lv 0 | free edge lv 0 | S lv 0 | A soft
- R52_3000.CR3 iso 8000 ge6400 grade soft    kind tracking L 611 R 454 | box p_R 0.33 | ZR none k 2 r 306 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_2964.CR3 iso 12800 ge6400 grade sharp   kind tracking L 142 R 213 | box p_R 1.00 | ZR none k 6 r 213 p - lv -1 | free none lv -1 | S lv 3 | A soft
- R52_2440.CR3 iso 10000 ge6400 grade mid     kind tracking L 120 R 180 | box p_R 0.70 | ZR edge k 4 r 120 p 0.70 lv 2 | free edge lv 2 | S lv 2 | A soft
- R52_0680.CR3 iso 10000 ge6400 grade sharp   kind tracking L 71 R 106 | box p_R 0.96 | ZR none k 6 r 106 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_3012.CR3 iso 10000 ge6400 grade mid     kind tracking L 78 R 117 | box p_R - | ZR none k 6 r 117 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_0664.CR3 iso 16000 ge6400 grade sharp   kind tracking L 92 R 138 | box p_R 0.00 | ZR none k 6 r 138 p - lv -1 | free none lv -1 | S lv 0 | A soft
- R52_0832.CR3 iso 12800 ge6400 grade mid     kind tracking L 113 R 170 | box p_R 0.00 | ZR edge k 6 r 170 p 0.00 lv 0 | free edge lv 0 | S lv -1 | A soft
- R52_1432.CR3 iso 25600 ge6400 grade sharp   kind tracking L 120 R 180 | box p_R 0.91 | ZR none k 6 r 180 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_1932.CR3 iso 25600 ge6400 grade sharp   kind tracking L 106 R 159 | box p_R 0.00 | ZR none k 6 r 159 p - lv -1 | free none lv -1 | S lv -1 | A soft
- R52_2368.CR3 iso 25600 ge6400 grade sharp   kind tracking L 78 R 117 | box p_R 0.26 | ZR none k 6 r 117 p - lv -1 | free none lv -1 | S lv -1 | A soft

## D2 round 7 specificity (human grades): 50 items (rescue 35, noedge_none 15), graded 47, soft 43, mid 3, sharp 1
- Zone Reach (mask, the design; forced on every frame): soft-graded frames at sharp 0 of 43, at sharp or likely 0 of 43 (0.0 %)
- Zone Reach, trigger-faithful (box rescue kept where accepted): soft-graded frames at sharp 3 of 43, at sharp or likely 5 of 43 (11.6 %)
- Zone Reach without a region (information only): soft-graded frames at sharp 0 of 43, at sharp or likely 2 of 43 (4.7 %)
- A JPEG Grow (grown box, library level): soft-graded frames at sharp 0 of 43, at sharp or likely 0 of 43 (0.0 %)
- S sharpest RAW window in reach: soft-graded frames at sharp 0 of 43, at sharp or likely 5 of 43 (11.6 %)
- box rescue (strata p_R, reference): soft-graded frames at sharp 3 of 43, at sharp or likely 5 of 43 (11.6 %)
- accepted ZR readings on the soft frames: 1 of 43 (mask), nomask 19
- all 50 items, ZR state: edge 5, conflict 0, none 24, nomask 21
- ZR p of the soft frames with a reading: 0.00
- non-soft graded frames (mid, sharp): R52_1634.CR3 mid ZR lv -1 p_R -, R52_9608.CR3 mid ZR lv -1 p_R 0.87, R52_1633.CR3 sharp ZR lv 2 p_R 0.63, R52_9607.CR3 mid ZR lv 1 p_R 0.39

## D3 the 854 set
- rows 835 (usable of the 854 set, the 835 with a refit frame), ISO >= 1600 785, ISO >= 6400 184
- phase 1: rows with fa_tile75 missing (the trigger, merged.no_edge): 0  -> Zone Reach fires on 0 rows, no change
- box RAW Edge Width state of the set: edge 183, texture 652
- phase 2: rows where the box state is none or lowsnr (where Zone Reach would supply x_E): 0. With 0 rows changed the paired AUC difference against merged9 is exactly 0.000 [0.000, 0.000], overall and at ISO >= 6400; the test cannot see the idea (no row can be

## D4 card (no labels): 107 JPEG-noedge frames of the 861 subset, Noise Gate on 100 (the trigger needs it)
- seed: tracking 96, box 4
- state (mask): edge 15, conflict 3, none 81, nomask 1
- coverage (accepted): 18 of 100 = 0.180; without a region 18
- level distribution of the accepted readings: soft 9, unsure 1, likely 5, sharp 3, unscored 0
- stop radius k (0.25 * L_box per step): k=0 3, k=3 2, k=4 2, k=5 5, k=6 6; median radius 131 px
- conflict rate: 3 of 18 accepted
- line flag: 1 of 18 accepted
- box rescue already accepted in the AF box on these (box state edge): 95
- rule A was not run on the card rows (D2 only)
- S found a window: 27 of 100

## K5 cost (decode of the grown window against the box window; one thread, this machine, time.perf_counter)
- per frame (n 100): box window 27 ms (second read, warm file cache; first read 124 ms), grown window 34 ms, detector 263 ms, grow + step 7 9 ms (means)
- grown window decode / box window decode: 1.29 (sum ratio); extra time of Zone Reach per triggered frame (grown - box + detector + grow): 281 ms
- the trigger fires on 100 of 861 card frames (11.6 %); if the box analysis of every card frame costs the mean box window time above, the card total grows by 121.6 %
- the grown window per frame: median 400 x 400 sensor px vs the box 270 x 270

## Kill checklist (mechanical; the user decides)
- K1 specificity (design run, mask, forced): soft frames at sharp 0 (kill at >= 3), at sharp or likely 0 of 43 = 0.0 % (kill at > 15 %): not triggered
  for reference: Zone Reach, trigger-faithful (box rescue kept where accepted): sharp 3, sharp or likely 5
  for reference: Zone Reach without a region (information only): sharp 0, sharp or likely 2
  for reference: A JPEG Grow (grown box, library level): sharp 0, sharp or likely 0
  for reference: S sharpest RAW window in reach: sharp 0, sharp or likely 5
- K2 benefit (forced): coverage 0.250 (kill < 0.5); sharp-level precision (sharp or mid) 1.000 on n 1 (kill < 0.8); paired AUC diff vs box rescue: see D1 above (kill <= 0 point estimate)
- K3 depth audit (agent): see the audit file; filled in by the note
- K4 phase 2: no row changes (0 rows with box state none or lowsnr): paired AUC difference 0.000, CI [0.000, 0.000]; not triggered, and not informative
- K5 cost: see the section above (kill at > +25 % of the total analysis time)
```

## 5. Kill checklist (mechanical)

- K1 (soft frames, design run, forced): 0 of 43 at sharp, 0 of 43 at sharp or likely: not triggered. Faithful variant (box rescue kept): 3 at sharp, 5 at sharp or likely (11.6 %); the 3 and 5 are the box rescue's own soft frames, so that variant sits at the K1 edge (3 sharp) from the box rescue alone. Rule A: 0 and 0. Rule S: 0 and 5 (11.6 %). Zone Reach had only 1 accepted reading on the 43 soft frames, 19 had no mask.
- K2: coverage 0.250 forced (kill below 0.5; 0.542 faithful); sharp-level precision 1.000 on n 1 (forced), 1.000 on n 5 (faithful); paired AUC difference against the box rescue vs sharp -0.285 [-0.573, -0.004] forced, -0.148 [-0.358, 0.021] faithful. K2 triggered on coverage and on the AUC point estimate (forced, and faithful). n is 24 frames (23 bursts); the CIs are wide.
- K3: agent audit (section 6): 2 of 20 accepted readings doubtful, 10 %, below 20 %: not triggered.
- K4: the trigger fires on 0 rows of the 835 rows (fa_tile75 missing 0); phase 2 changes 0 rows; difference 0.000 [0.000, 0.000], overall and at ISO >= 6400. Not triggered, and the test cannot see the idea.
- K5: decode of the grown window over the box window 1.29 (+29 %; median window 400 x 400 against 270 x 270 sensor px), over the 25 % line. The detector call adds about 263 ms per triggered frame against a box decode of 27 ms (warm). The trigger fires on 100 of 861 card frames. The denominator "total analysis time" depends on how the viewer batches the detector, which this spike did not measure, so K5 on the full pipeline is unverified.

## 6. Agent depth audit (agent label, not human)

I looked at the contact sheets of the 20 D4 frames with an accepted or conflict reading (`sheet_d4a/b/c.png` in the scratch folder). Colours: AF box red, tracking area blue, grown disc green. Doubtful: 0640 (backlit silhouette, reading may be silhouette against the bright background) and 1420 (the disc reaches the microphone). The rest sit on the same face, hair line or cheek. This is a visual judgement of depth, not a measurement. Sheets of the spot-9 frames (`sheet_s9a/b/c.png`) and round 7 (`sheet_r7_*.png`, the last one also shows rows 74-77 of D4) were looked at: the tracking area sits on the eye, the disc stays on the face, and most spot-9 frames end with state none (low SNR on a small seed).

## 7. Unverified and limits

- Spot 9 has 24 frames (all tracking seeds), 23 bursts: the D1 CIs are wide and the box seed path is untested there (D4 has 4 box seeds).
- The Zone Reach readings on spot 9 are few (6 of 24), so the AUC on "frames with a reading" is on n 6.
- A looser variant on the 652 texture rows of the 854 set was not run (outside the design trigger).
- `15 00` tracking-record validity is not checked.
- Q is not a sufficient statistic of se (T0 caveat).
- Rule A was not run on the card rows.
- Timings are single-thread on one machine.
