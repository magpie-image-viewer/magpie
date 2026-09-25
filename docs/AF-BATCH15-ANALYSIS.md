# Batch 15: interleaved TS −2 vs TS +2 twig replication (F13), first JPEG-only batch

Analysis of `cr3/batch15` (2026-09-24, 03:49:41–04:00:29 camera time), done 2026-09-24. Every number below comes from a script in `analysis-scripts/an15/` and the text file it writes next to itself (section 11 lists them). `af_bird.py`, `af_compare.py` and `af_sim2.py` were not changed, and `af_bird.py` was not re-run: the existing decode in `cr3/batch15/` was used.

## 1. Verdict

| Question | Answer |
|---|---|
| **Primary (pre-declared): TS −2 vs TS +2, first twig crossing held** | **No difference.** TS −2 27/38 (71%), TS +2 26/42 (62%). Risk difference **+7.0 points [−11.5, +25.5]**, exact stratified p = **0.60**. |
| Power | 80% power needs a true difference of about **28–29 points**. For the batch 7 effect size (+38 points) the power was **0.95**. |
| Robustness | Same answer with all crossings, af_compare's definition, run-cluster and pair permutations, time-block strata, distance strata, distance-matched pairs and six alternative outcome definitions (p 0.18–1.0). |
| Launch cost of TS −2 (clean launch before the twig) | **None detected.** The box never left the bird before twig A in any of the 80 takeoffs. Box lag −1.4 ms [−5.6, +2.6]; first box loss +3 ms [−31, +36]. |
| Secondary family (17 metrics, Holm) | **Nothing survives.** Two nominal leads (raw p ≈ 0.02) die under Holm (p ≈ 0.33). One of them vanishes if the outcome is read one still later. |
| **F13 ("higher TS drops the bird at a twig")** | **Refuted as stated.** The large batch 7 effect did not replicate. On this screen, any real TS −2 advantage at twigs is below about 25 points. The batch 7 result is best explained by its TS-ordered session, whose TS +2 block was shot in two geometries (the camera or monitor moved mid-block). |
| "Lean to low TS near branches" | **Drop it as screen-tested advice.** Replace it with "no TS preference from the screen tests" (section 8). |
| M JPEG (6000×4000 Fine) | **Fine for this analysis.** 100% decoded; strip, geometry and box numbers are at CR3 levels. Files are 6.9 MB each against 25–26 MB for ISO 1600 CR3s. |

## 2. What was shot (inventory)

Scripts: `inv15.py` → `inv15.txt`, `qc15.py` → `qc15.txt`. The settings come from exiftool on all 2,484 files (`exif_full.tsv`), not from file names.

**Constant in every file:** Case Manual, A/D 0, f/1.4, 1/1250, ISO 1600, Flexible Zone AF 1, Animals, eye Auto, whole-area tracking On, Continuous High+, electronic shutter, AI Servo, subject switching "On Subject", first/second image "Equal Priority", RF 50 mm F1.4 L VCM, JPEG Medium 6000×4000 Fine, AFImageWidth × Height 6000×4000. The CSV's TS/A/D matches exiftool in 2,484 of 2,484 files.

**Page:** every still is code_fmt 4 (old `bird-sim.html`) and mirrored (bird recedes). 297 stills have occl > 0. The page takeoff counter runs 0…31, 0…31, 0…19 with no gaps, so all 84 flights the page flew were shot. The type alternates slow/medium every flight, starting slow. Each takeoff has one rep and one type.

| TS | Files | Takeoffs | Slow | Medium | z_head, median of takeoffs [IQR] | DOF | Turn | Speed | First–last |
|---|---|---|---|---|---|---|---|---|---|
| −2 | 1,172 | 40 | 21 | 19 | 808 mm [802–822] | 21.9 mm | −36.6° | 1.01 | 03:49:41–04:00:15 |
| +2 | 1,312 | 44 | 21 | 23 | 812 mm [801–825] | 22.2 mm | −36.7° | 1.01 | 03:49:53–04:00:29 |

Per type (flight stills, 0–300 ms): TS −2 slow 792 mm / DOF 21.1, medium 811 / 22.1; TS +2 slow 797 / 21.4, medium 804 / 21.7.

**Time order.** Runs of consecutive flights at one TS, as shot (A = TS −2, B = TS +2):

`A2 B4 A2 B2 A3 B2 A2 B1 A1 B2 A2 B2 A2 B2 A2 B3 A2 B2 A2 B2 A2 B2 A2 B2 A2 B2 A2 B2 A2 B2 A2 B2 A2 B2 A2 B4 A2 B2 A2 B2`

- 40 runs; 34 of them are the planned 2 flights.
- **Deviations:**
  - flights 3–6 are four at TS +2;
  - flights 11–13 are three at TS −2;
  - flights 18 and 19 are single flights;
  - flights 32–34 are three at TS +2;
  - flights 73–76 are four at TS +2.
- After flight 13 the pairs ran medium-then-slow instead of slow-then-medium, until flight 34.
- Only 24 of 84 flights match the literal "flip every 2nd flight from −2" schedule. That's because of the phase shift, not the balance: 2-flight runs still hold one slow and one medium.
- **Balance by session third** (flights):

  | Flights | TS −2 slow / medium | TS +2 slow / medium |
  |---|---|---|
  | 1–28 | 8 / 6 | 6 / 8 |
  | 29–56 | 7 / 7 | 7 / 7 |
  | 57–84 | 6 / 6 | 8 / 8 |

**QC.**
- t_ms against camera time: median residual 4.0 ms, p95 16 ms.
- Four flights were flagged (4, 24, 50, 53). Each has either one 4 ms non-advancing t_ms (a mid-refresh decode: −1708 → −1712, 300 → 296, 468 → 464) or gaps in the pre-takeoff stills (separate half-press bursts).
- There were no post-takeoff anomalies, so no takeoff was excluded.
- Three takeoffs have 65–69 stills: long pre-takeoff bursts starting at −1.5 to −2.2 s. They have the normal 18–21 flight stills.

**Distance drift.**
- The perched-bird distance (a pure geometry reading) drifted smoothly from 772 to 800 mm, +35 mm over the session (`geom15.txt`). No jump was larger than 19 mm.
- The flight-still z_head went from 798 to 829 mm (first vs last 10 of flights 5–84).
- The interleaving balances it: per type × TS, the median z_head agrees within 3 mm (`robust15.txt`, R5).

## 3. Primary test (pre-declared, reported first)

Script: `primary15.py` → `primary15.txt`, per-takeoff rows in `prim15.csv`.

**Definition, applied exactly as stated before shooting:**
- **Unit:** the takeoff, flights 5–84 (the first 4 flights were the declared warm-up).
- **Flight stills:** t_ms ≥ 0 and bird_in = 1.
- **Crossing:** a maximal run of flight stills with occl > 0.
- **Eligible crossing:** the flight still before it has the box on the bird, and a clear still follows it (the af_compare rule). The first eligible crossing per takeoff is used.
- **On the bird:** af_mode single, af_overlap ≥ 0.25 and af_frozen ≠ 1.
- **Held:** the box is on the bird at the first clear still.
- **Test:** exact conditional test of TS −2 vs +2, stratified by type. It is conditional on all margins, and the two-sided p sums the probabilities ≤ P(obs), as R's `mantelhaen.test(exact = TRUE)` does. The implementation reproduces Fisher's p = 0.018 for batch 7's 6/16 vs 0/16.
- **Eligibility:** every takeoff had an eligible crossing, so none was excluded. It was always twig A, the first crossing.

| Type | TS −2 held | TS +2 held | Difference (−2 minus +2), Newcombe 95% CI |
|---|---|---|---|
| Slow | 18/20 (90%) | 17/20 (85%) | +5 [−17, +27] |
| Medium | 9/18 (50%) | 9/22 (41%) | +9 [−20, +37] |
| **Both, stratified** | **27/38 (71%)** | **26/42 (62%)** | **Mantel-Haenszel +7.0 [−11.5, +25.5]** (Sato); stratified bootstrap [−11.6, +25.1] |

- **Exact stratified test:** S = 27 held at TS −2 against 25.6 expected, **two-sided p = 0.599**. The mid-p is 0.475; the one-sided P(S ≥ obs) is 0.317.
- **Common odds ratio** (TS −2 vs +2): conditional MLE 1.47, exact 95% CI [0.46, 4.82].
- **All 84 flights (your quick check, verified exactly):**
  - TS −2: slow 19/21, medium 10/19;
  - TS +2: slow 18/21, medium 9/23;
  - difference +9.1 [−8.8, +27.0], p = 0.438.
- **Power** (simulation at these n and the pooled per-type rates of 0.88 and 0.45, exact stratified test, α = 0.05; `primary15.txt`, `mde15.txt`):
  - power is 0.75–0.77 at ±26 points, about 0.80 at ±28–29 and 0.83–0.85 at ±30;
  - the test is conservative: its size at a zero difference is 0.033;
  - power for the batch 7 effect (+38 points) is **0.95**;
  - an effect confined to the medium type would need about +50 points there for 72% power.
- **Why the slow type can't show much:** slow takeoffs hold about 88% at both TS, so any TS effect has to show in the medium type. There the CI still reaches +37 points.

## 4. Robustness of the primary result

Scripts: `robust15.py` → `robust15.txt`, `sens15.py` → `sens15.txt`, `afcompare15.txt` (af_compare.py itself).

| Variant | TS −2 | TS +2 | Difference [95% CI] | p |
|---|---|---|---|---|
| Primary | 27/38 | 26/42 | +7.0 [−11.5, +25.5] | 0.599 exact |
| af_compare definition (overlap ≥ 0.25 only) | 27/38 | 26/42 | +7.0 [−11.5, +25.5] | 0.599; 0 of 80 outcomes change |
| All eligible crossings (twigs A and B), clustered by takeoff | 37/59 (63%) | 45/67 (67%) | −7.4 [−20.8, +6.8] (cluster bootstrap) | 0.322 (takeoff labels permuted within type) |
| `af_compare.py`, all crossings, flights 5–84 | 63% | 67% | – | – |
| Any eligible crossing held, per takeoff | 28/38 | 27/42 | +7.5 [−11.0, +26.1] | 0.599 |
| All eligible crossings held, per takeoff | 17/38 | 20/42 | −5.0 [−25.4, +15.3] | 0.805 |
| Runs as clusters (TS labels permuted over the 39 runs) | | | +7.0 | 0.451 |
| 18 adjacent A/B run pairs, sign flip | 6 pairs favour −2, 3 favour +2, 9 tie | | +8.3 [−13.9, +27.8] (pair bootstrap) | 0.619 |
| Strata = type × session third | | | +6.9 [−11.1, +25.0] | 0.598 |
| Strata = type × half | | | +7.3 [−11.3, +25.9] | 0.601 |
| Flights 5–44 only | 15/20 | 12/20 | +11.6 [−15.5, +38.7] | 0.484 |
| Flights 45–84 only | 12/18 | 14/22 | +3.0 [−22.3, +28.4] | 1.000 |
| Strata = type × z_head tercile | | | +7.5 [−11.6, +26.6] | 0.601 |
| z_head-matched pairs within type (caliper 10 mm, 34 pairs, median gap 1 mm) | 23/34 | 21/34 | discordant pairs 6 vs 4 | McNemar 0.754 |
| Common z_head support only | 25/36 | 26/42 | +5.3 [−13.5, +24.1] | 0.605 |
| Outcome: on at the 1st or 2nd clear still | 29/38 | 27/42 | +10.3 [−8.2, +28.8] | 0.305 |
| Outcome: box back on the bird at any later still | 29/38 | 29/42 | +5.8 [−12.6, +24.2] | 0.603 |
| Overlap threshold 0.10 / 0.50 | 28/38 / 23/38 | 29/42 / 21/42 | +3.0 / +7.5 | 0.797 / 0.418 |
| Box centre inside the bird box | 26/38 | 22/42 | +13.3 [−4.5, +31.1] | 0.176 |
| Box frozen within 4 stills of clearing (bad outcome) | 12/38 | 14/42 | +0.3 [−18.4, +18.9] | 1.000 |

**Time trends.**
- Held vs flight index, per type × TS, changes by −1.8 to +3.2 points per 10 flights. Every 95% CI includes 0.
- The medium hold rate went from 50% (flights 5–44) to 40% (flights 45–84) at both TS together, which fits the slow drift in distance or fatigue. It is balanced across TS.

**Not held, what the box did at the first clear still.**
- TS −2 medium (9 misses): 6 frozen, 7 at overlap 0.
- TS +2 medium (13): 4 frozen, 9 at overlap 0.
- No multi-box stills.
- The losses look the same at both settings.

## 5. Secondary metrics (Holm-corrected as one family)

Script: `secondary15.py` → `secondary15.txt`, per-takeoff values in `sec15.csv`.

**Method:**
- Flights 5–84, one value per takeoff.
- Difference = Mantel-Haenszel-weighted mean of the per-type differences (TS −2 minus +2).
- CI: stratified bootstrap over takeoffs (5,000 resamples).
- p: permutation of TS within type (20,000).
- MDE80 = 2.8 × the bootstrap SE: the difference detectable with 80% power, before multiplicity.
- Focus metrics use strip readings with state `ok` only. A negative signed error means focus nearer than the head (the bird recedes).
- The first twig starts at a median of 276 ms (slow) and 202 ms (medium).

| Metric | −2 slow | +2 slow | −2 medium | +2 medium | Difference [95% CI] | p raw | Holm | MDE80 |
|---|---|---|---|---|---|---|---|---|
| **Launch, before twig A** | | | | | | | | |
| Any box-off still before twig A | 0% | 0% | 0% | 0% | 0 | 1 | 1 | – |
| Box froze before twig A | 0% | 0% | 0% | 0% | 0 | 1 | 1 | – |
| Head-box share (box on bird) | 94% | 90% | 92% | 92% | +1.9 [−5.0, +9.3] pts | 0.64 | 1 | 10 pts |
| Box lag, 100 ms … twig A | 11.8 | 12.6 | 18.3 | 20.3 ms | −1.4 [−5.6, +2.6] ms | 0.53 | 1 | 6 ms |
| Any soft still before twig A | 55% | 60% | 50% | 68% | −11.6 [−33.7, +10.6] pts | 0.37 | 1 | 32 pts |
| In-focus share, 100 ms … twig A | 86% | 83% | 72% | 59% | +8.3 [−2.4, +18.9] pts | 0.15 | 1 | 15 pts |
| Signed focus − head | −1.4 | −3.1 | −6.6 | −7.8 mm | +1.5 [−0.2, +3.1] mm | 0.094 | 1 | 2.4 mm |
| \|focus − head\| | 5.3 | 6.1 | 8.2 | 9.0 mm | −0.8 [−2.0, +0.5] mm | 0.24 | 1 | 1.8 mm |
| Focus lag | 1.7 | 13.7 | 19.8 | 23.6 ms | −7.9 [−14.1, −1.3] ms | 0.020 | 0.33 | 9 ms |
| **Whole flight** | | | | | | | | |
| First soft still (600 = never) | 248 | 281 | 181 | 167 ms | −9.5 [−50, +30] ms | 0.66 | 1 | 58 ms |
| First box-off still (600 = never) | 490 | 490 | 280 | 274 ms | +3.2 [−31, +36] ms | 0.87 | 1 | 48 ms |
| Box froze at any time | 15% | 20% | 67% | 55% | +3.5 [−15.1, +22.4] pts | 0.80 | 1 | 27 pts |
| **After twig A** | | | | | | | | |
| Box on bird, 300–400 ms | 90% | 82% | 15% | 19% | +1.7 [−9.6, +12.6] pts | 0.78 | 1 | 16 pts |
| In-focus share, 0–150 ms after clearing | 49% | 50% | 13% | 20% | −3.8 [−17.1, +9.8] pts | 0.60 | 1 | 19 pts |
| \|focus − head\|, 0–150 ms after clearing | 19.4 | 22.1 | 66.2 | 58.9 mm | +2.3 [−12.6, +16.8] mm | 0.76 | 1 | 21 mm |
| Head-box share after clearing | 55% | 56% | 55% | 40% | +5.2 [−9.2, +19.6] pts | 0.52 | 1 | 21 pts |
| **Twig B** (first eligible) held | 9/16 | 15/16 | 1/5 | 4/9 | −33.8 [−56.7, −9.6] pts | 0.021 | 0.34 | 34 pts |

**Launch cost of TS −2: none detected.**
- Before twig A, the box was on the bird in every flight still of all 80 takeoffs at both TS, with no freezes.
- Box lag, time of first box loss, time of first soft still and freezes are the same within CIs of about ±5 ms, ±35 ms, ±40 ms and ±20 points.
- If anything, TS −2 held focus slightly closer before the twig: +8 points in focus, 1.5 mm closer. That is not significant, and it's below the strip's ±5 mm bias floor for absolute values.

**The two nominal leads (raw p ≈ 0.02) are leads, not findings:**
1. **Twig B held more often at TS +2** (15/16 vs 9/16 slow). Checked in `twigB15.py` / `twigBsens15.py`:
   - It **disappears** if the outcome is "on the bird at the first or second clear still": 15/16 vs 16/16 slow, 3/5 vs 4/9 medium, difference 0.0 [−18, +18], p = 1.0.
   - It is carried by flights 5–44 (−53 points, p = 0.018); in flights 45–84 it is −16 points, p = 0.65.
   - The traces show why. At the first still after twig B, the TS −2 box is often a body box trailing 60–78 ms behind, with overlap 0.0–0.2. One still later it is back on the bird (overlap ≥ 0.25, as a body or head box).
   - This is a one-still dip at a threshold, not a loss of the bird.
2. **Focus lag before twig A is shorter at TS −2** (−7.9 ms). It has the same sign in both halves (−13 and −4 ms; `lagsplit15.txt`), but Holm p is 0.33. The metric is only defined where the focus matches a past head position within DOF/2, so it leans towards the good stills.

## 6. Why batch 7 and batch 15 differ

Scripts: `b7cmp15.py` → `b7cmp15.txt` / `b7cmp15.csv`, `f18_15.py` → `f18_15.txt`, `sens15.py` (no-twig baseline), `geom15.py` → `geom15.txt`. Same definitions for both batches.

**Batch 7 TS twig series:** takeoffs 1–14 (TS −2), 66–81 (TS 0) and 93–107 (TS +2), A/D 0, all five types, shot in TS order. The loose definition reproduces its af_compare numbers exactly: 6/16, 4/18 and 0/16.

| | b7 TS −2 | b7 TS 0 | b7 TS +2 | b15 TS −2 | b15 TS +2 |
|---|---|---|---|---|---|
| First crossing held, slow | 3/3 | 3/4 | **0/3** | 18/20 | 17/20 |
| First crossing held, medium | 1/3 | 0/3 | 0/3 | 9/18 | 9/22 |
| First crossing held, all types | 5/13 | 3/15 | 0/15 | 27/38 | 26/42 |
| Slow: twig start / clear (ms) | 268 / 360 | 274 / 352 | 268 / 360 | 276 / 362 | 276 / 360 |
| Medium: twig start / clear (ms) | 196 / 256 | 212 / 276 | 208 / 248 | 198 / 264 | 208 / 264 |
| Maximum occlusion, stills behind the twig | 0.29–0.43, 2–3 | same | same | same | same |
| Bird size on the page (bs), page aspect, speed | 0.098, 2.00, 1.00–1.03 | same | same | same | same |
| Slow: z_head / DOF | 944 / 29.9 | 929 / 29.0 | 917 / 28.2 | 823 / 22.8 | 826 / 22.9 |
| Slow: turn | −31.4° | −31.6° | −30.5° | −36.6° | −36.8° |
| Bird body height per 1000 px of image width | 46.4 | 46.8 | 47.4 | 54.2 | 53.6 |
| Slow: box lost for good after twig A | 0% | 25% | **67%** | 10% | 15% |
| Slow: frozen at the first clear still | 0% | 25% | **67%** | 5% | 5% |
| Slow + medium: head-box share, before → during → after the first twig | 92 → 50 → 40% | 88 → 53 → 44% | 95 → 30 → 38% | 93 → 37 → 46% | 91 → 43 → 48% |
| Slow + medium: box on bird after the first twig | 57% | 31% | 18% | 53% | 52% |
| Exposure (EXIF) | ISO 800, Bv 8.3 | same | same | ISO 1600, Bv 7.3 | same |

**What does not explain the difference:**
- **Twig timing, occlusion depth and page geometry.** They are identical: the same page and twigs, with the same bird size, aspect and speed.
- **The turn angle.** The twig and the bird are drawn in the same screen plane, so the occlusion is identical at any turn. A turn of −37° instead of −31° only shortens the image horizontally by about 7% (cos 37° / cos 31°).
- **F18's head → body switch.** It happens at both TS in both batches: head-box share drops from about 90% to 30–53% at the twig while the lag jumps from 12–20 to 30–44 ms. Batch 15 does **not** reproduce the batch 7 TS +2 collapse to body boxes ("93% → 0%"); its TS −2 and +2 are alike (37–43% during, 46–48% after).

**What differs:**
1. **Session state in batch 7's TS series** (`geom15.txt`, perched-bird distance per takeoff):
   - The TS −2 block drifted from 904 to 932 mm.
   - The camera or monitor had moved by −31 mm before TS 0 (steady at about 903 mm, turn −31.6°).
   - TS +2 then started at 870–890 mm with the turn at −28.5° to −30.7°.
   - Between 19:10:35 and 19:10:42 (takeoffs 98 → 99) the setup jumped by **+82 mm** to 958–961 mm, turn −30.2°.
   - So the TS +2 block was shot in two geometries, neither matching the TS −2 block.
   - Holds fell block by block in time order (5/13 → 3/15 → 0/15), which a drifting session state produces as readily as TS does.
   - Batch 15's perched distance drifted smoothly (+35 mm, no jumps over 19 mm) and was balanced across TS by the interleaving.
2. **The camera tracked better overall in batch 15, at both TS:**
   - Box lag: 12–14 ms at 100–200 ms and 35–39 ms at 200–300 ms, against 26–31 and 48–62 ms in the batch 7 twig series (af_compare; batch 7 includes fast types).
   - Slow + medium, before the twig: 10–17 ms against 16–22 ms.
   - Losses at twig A were mostly real in batch 7 at TS 0 and +2 (the box froze and never came back), and mostly absent in batch 15 slow.
   - Candidate reasons, none of which these data can separate:
     - the bird is about 16% larger in the frame (camera about 12% closer);
     - the scene was 1 EV darker (ISO 1600 at the same shutter speed);
     - the flight mix was slow/medium only instead of five types;
     - JPEG-only capture;
     - a fresh session.
3. **The no-twig baseline is high.** Batch 7's clean runs (TS 0, no twigs, −24° to −29°) keep the box through the same flight phase in slow 13/14 (93%) and medium 8/13 (62%). Batch 15 with twigs gives 85–90% (slow) and 41–50% (medium, primary definition). Batch 15's twigs cost the tracker little in slow takeoffs, whatever the TS, while batch 7's twig session was poor at every TS. This is a cross-session comparison, so it only indicates a direction.

**Descriptive pooling** (not planned in advance, and not a test): batch 7 slow/medium TS −2 vs +2 (4/6 vs 0/6) together with batch 15, strata batch × type, gives +14.8 points [−3.0, +32.7], p = 0.147. The batch 7 slow contrast alone (3/3 vs 0/3, +100 points [+21, +100]) barely overlaps batch 15's slow CI (+5 [−17, +27]).

## 7. Ruling on F13

**F13 is refuted as stated. A small effect remains open.**

- **The claim:** "TS +2 lets go at every twig; TS −2 holds best", batch 7: 6/16 vs 0/16 on all crossings; 3/3 vs 0/3 on slow first crossings.
- **The replication:** a pre-declared, interleaved test with 80 takeoffs, 95% powered for an effect that size, gives +7 [−12, +26] points. The batch 7 effect of +38 points overall (+100 in slow) lies outside that interval.
- **The best explanation for batch 7** is its design: TS in time order, a setup moved twice around and inside the TS +2 block, and holds declining with time at every TS.
- **Still open:**
  - a real TS −2 advantage of up to about 25 points (medium type: up to +37);
  - an effect that only appears in batch-7-like conditions (farther camera, brighter scene, five-type mix), where the tracker is marginal;
  - obstacles at a different distance from the bird, which the screen cannot produce, and which is what Canon says low TS is for.

Suggested status in `AF-FINDINGS.md`: F13 **✘** (not replicated in batch 15, interleaved; TS −2 vs +2 at the first twig +7 [−12, +26] points, p = 0.60).

## 8. What recommendation 1 ("lean to low TS near branches") should become

> **Tracking sensitivity near branches: no preference from the screen tests.** In an interleaved test with twigs crossing the flight path (batch 15, 80 takeoffs), TS −2 and TS +2 kept the bird through the twig about equally often: 71% vs 62%, a difference of +7 points [−12, +26]. Launches before the twig were the same at both settings. The earlier "TS −2 holds, TS +2 lets go" came from one session shot in TS order and did not replicate. On the screen, the twigs sit at the bird's distance, so this says nothing about branches at other distances pulling focus, which is what Canon describes TS − for. If that happens in the field, lowering TS is still reasonable to try, but it isn't supported by these tests.

## 9. JPEG sanity (first in-camera JPEG-only batch)

Scripts: `jpg15.py` → `jpg15.txt`, `jpg15_sizes.txt`.

**Caveat:** this compares levels across sessions (different distance, turn and page), not the same stills as RAW and JPEG.

| Metric | batch 7 CR3 (old page) | batch 14 CR3 (bird-sim2, −38°) | **batch 15 M JPEG** |
|---|---|---|---|
| Decoded | 2,947 (100%) | 5,614 of 5,653 (99.3%) | **2,484 (100%)** |
| Image width analysed | 8192 | 8192 | 6000 (= AFImageWidth, no box rescaling) |
| Strip state, bird drawn: ok / edge / flat | 98.5 / 1.5 / 0% | 92.1 / 7.9 / 0% | **96.3 / 3.7 / 0%** |
| Strip ok, perched / flight | 100 / 99.1% | 100 / 96.6% | **100 / 98.2%** |
| Strip peak/median, perched: median [p10] | 12.4 [10.6] | 10.0 [9.3] | **9.0 [8.5]** |
| Strip peak/median, flight | 10.1 [4.3] | 7.1 [6.0] | **7.9 [5.7]** |
| Perched z_focus SD within takeoff | 2.7 mm (0.09 DOF) | 2.7 mm (0.14 DOF) | **2.5 mm (0.12 DOF)** |
| Perched z_head SD within takeoff (geometry noise) | 2.1 mm | 2.3 mm | **2.2 mm** |
| Turn SD within takeoff | 0.15° | 0.24° | **0.20°** |
| Box / body height, perched | 0.52 | 0.44 | **0.44** |
| AF box width per 1000 px of image | 23.4 | 23.4 | **23.3** |
| Focus − box, 150–300 ms (F3: 0 to −9 mm) | −8.0 mm | −1.0 mm | **−2.0 mm** |
| Strip focus − lens bracket (F19: about −67 mm) | −70 mm | −51 mm | **−53 mm** |
| Multi-box stills | 10.9% | 4.6% | 9.1% |
| \|t_ms − camera time\| median / p95 | 4.0 / 16 ms | 5.0 / 18 ms | 4.0 / 16 ms |
| Raw file size, median (total) | 19.8 MB (58 GB, ISO 800) | 25.1 MB (142 GB, ISO 1600) | **6.9 MB (17 GB)** |

**Verdict: no sign that M JPEGs degrade the measurements used here.**
- Decoding, geometry noise, box scaling (box width per image width is identical), the strip's repeatability while perched, and the offsets of focus from the box and from the lens are all at CR3 levels.
- The strip peak contrast is 10% below batch 14 and 28% below batch 7. That is consistent with the resolution loss and ISO 1600, but it stays about 6× above the 1.4 "flat" threshold, and repeatability didn't suffer.
- The "edge" readings (3.7%) sit late in the flight (median t_ms 648; 68% with the bird partly off screen) and split evenly by TS (3.4% vs 4.1%). That comes from geometry, not the JPEG.
- A per-file check (RAW + M in one session) would still be the proper validation, as `HANDOFF.md` proposes.
- M JPEGs are 3.6× smaller than ISO 1600 CR3s.

## 10. Limits

- **Power:** about ±28 points for 80% power on the primary; smaller effects can't be ruled out. Only slow and medium takeoffs were shot, and only TS −2 vs +2 (no TS 0 or −1).
- **The screen:** twigs are at the bird's distance, so they can take the box but can't pull focus. That is the case Canon's TS − description is about.
- **Fewer flights than planned:** 84 instead of 120, so the CI is about 20% wider than planned.
- **The batch 7 comparison is between sessions:** distance, turn, exposure, type mix and file format all changed at once.
- **The outcome is read on a single still:** a box that flips between head and body each still can land on either side of the 0.25 overlap threshold. The primary result doesn't depend on it (section 4, outcome variants), but the twig-B lead did.

## 11. Scripts and outputs (`analysis-scripts/an15/`)

All scripts read `cr3/batch15`, `cr3/batch7` and `cr3/batch14` (`bird_frames.csv`, `bird_cache.json`) and write their outputs next to themselves. `sh analysis-scripts/an15/run_all.sh` reruns everything in dependency order in about 70 s. exiftool on the SSD JPEGs runs only if `exif_full.tsv` is missing. The raws are only read.

| Script | Output | Content |
|---|---|---|
| `lib15.py` | – | Loader, takeoff table, crossings, exact stratified test and odds-ratio CI, Mantel-Haenszel RD (Sato), stratified bootstrap, permutation, Holm |
| `run_all.sh` | all | exiftool extraction, every script, `af_compare.py` runs, file sizes |
| `inv15.py` | `inv15.txt`, `takeoffs15.csv` | Section 2 |
| `qc15.py` | `qc15.txt` | Timing QC |
| `primary15.py` | `primary15.txt`, `prim15.csv` | Section 3 |
| `mde15.py`, `pertype15.py` | `mde15.txt`, `pertype15.txt` | MDE grid, per-type Newcombe CIs |
| `robust15.py`, `sens15.py` | `robust15.txt`, `sens15.txt` | Section 4, no-twig baseline, descriptive pooling |
| (`af_compare.py`) | `afcompare15.txt` | af_compare on batch 15 (all flights and `--from R52_4107`) and on batch 7 `--from R52_2339` |
| `secondary15.py`, `lagsplit15.py` | `secondary15.txt`, `sec15.csv`, `lagsplit15.txt` | Section 5 |
| `twigB15.py`, `twigBsens15.py` | `twigB15.txt`, `twigBsens15.txt` | Twig-B traces and sensitivity |
| `b7cmp15.py`, `f18_15.py`, `geom15.py` | `b7cmp15.txt` / `.csv`, `f18_15.txt`, `geom15.txt` | Section 6 |
| `jpg15.py` | `jpg15.txt`, `jpg15_sizes.txt` | Section 9 |
