# Batch 15 validation: TS −2 vs TS +2 twig replication (F13), first JPEG-only batch

Review of `AF-BATCH15-ANALYSIS.md`, 2026-09-24. I re-derived every number used here from
`cr3/batch15/bird_frames.csv` (and `cr3/batch7/bird_frames.csv`, `cr3/batch14/bird_frames.csv`) with my own code,
now in `analysis-scripts/val15/` (called `val15/` below; `sh analysis-scripts/val15/run_all.sh` reruns everything in
about 40 s and writes each `.txt` next to its script). I used the analyst's `analysis-scripts/an15/` only to diff
results (`prim15.csv`, the `.txt` outputs, and the definitions in `lib15.py`). I did not run `af_bird.py` and did not
edit any repo script or findings file. The SSD raws were only read (exiftool on a sample, and luminance of 16 stills).

My implementation is independent of the analyst's:
- Loader and takeoff segmentation are written from scratch (`vlib.py`). Takeoffs come from capture-time order and
  the barcode (rep, type) with a 3 s gap, ignoring the setting label, so a mis-assigned setting could not hide a merge.
- Crossings, eligibility and outcomes are re-implemented from the pre-declared text (flight stills = t_ms ≥ 0 and
  bird_in; crossing = maximal run with occl > 0; eligible = preceding still on the bird and a clear still follows;
  on = single box, af_overlap ≥ 0.25, not frozen).
- Statistics use my own exact conditional stratified test (convolution of hypergeometrics, two-sided = sum of
  P ≤ P(obs)), Mantel-Haenszel RD with the Sato variance, Newcombe CIs, permutation within type, and my own power
  simulations.

## 1. Verdict table

| # | Claim | Ruling | Evidence (script in `val15/`) |
|---|---|---|---|
| 1 | Primary 27/38 vs 26/42, MH RD +7.0 [−11.5, +25.5], exact p 0.599; MDE80 ±28–29; power 0.95 at +38 | **CONFIRMED** | `v2_primary.py`: identical counts, RD, CI and p (mid-p 0.475, P(S ≥ obs) 0.317). `v2b_diff.py`: 0 of 84 per-takeoff outcomes, clear stills or files differ from `prim15.csv`. `v10_power.py`: power 0.80 at +28, 0.95 at +38. Caveat on effect shape in section 2. |
| 2a | All robustness variants null | **CONFIRMED, and the sign is not stable** | `v3_attack.py`, `v4_outcomes.py`: every variant I tried is null (p 0.28–1.0), but the point estimate runs from −9.8 to +10.6 points depending on the outcome definition. Definitions that need the box on the bird at two clear stills, or that count a trailing box as "not dropped", favour TS +2. |
| 2b | No launch cost of TS −2 | **CONFIRMED** | `v3_attack.py` §2: the box was on the bird at every flight still before twig A in 80/80 takeoffs. `v5_leads.py`: box lag −1.4 ms [−5.6, +2.6]; `v11_misc.py`: first box-off +3.2 ms [−29, +37]. |
| 2c | 17 secondaries, nothing survives Holm; leads (a) twig B, (b) focus lag −7.9 ms | **CONFIRMED** | `v5_leads.py` reproduces both (twig B 9/16 vs 15/16 slow, 1/5 vs 4/9 medium, p 0.020; focus lag −7.95 ms, p 0.020). Holm: 17 × 0.020 = 0.34. Two extra caveats on twig B (post-hoc and selected on the twig-A outcome) and one on the focus lag (not a box-type artefact), section 4. |
| 3 | F13 refuted as stated; batch 7's effect best explained by order/session state (block-by-block decline, distance jumps, +82 mm mid TS +2) | **WEAKENED** | "Not replicated, large effect excluded here" holds. "Refuted" and "best explained by session state" go beyond the data. The +82 mm jump is real (`v6_batch7.py`), but TS +2 held the bird in 0/6 takeoffs before it and 0/9 after, so geometry does not sort the outcomes. The block-by-block decline *is* the TS contrast, so it is not independent evidence. Section 5. |
| 4 | Batch 15 tracks better at both TS (box lag 12–14 vs 26–31 ms); camera ~12% closer, bird ~16% larger; ISO 1600 vs 800 | **WEAKENED** | Closer, larger and ISO are right (`v7_cross.py`, `v8b_exposure.sh`). The 12–14 vs 26–31 ms lag comes from type mix (batch 7 includes fast types). With slow/medium only it is 10–12 vs 16–19 ms (slow) and 16–17 vs 18–22 ms (medium) (`v14_b7b15.py`). Batch 7 slow at TS −2/0 held 6/7, the same as batch 15 (35/40). The scene was not "1 EV darker": ISO was set manually, MeasuredEV is only 0.2 EV lower and the images are about 1 EV *brighter* (`v8_lum.py`). |
| 5 | M JPEG: no measurement degradation (strip ok 96.3%, peak/median 9.0, perched focus SD 2.5 mm, box scaling correct), 3.6× smaller | **CONFIRMED (cross-session levels only)** | `v9_jpeg.py`, `v9b_strip.py`: strip ok 96.3% (bird drawn), peak/median 9.0 [p10 8.5], perched z_focus SD 2.2 mm (2.5 in batches 7 and 14 with the same rule), box width 23.3 per 1000 px (23.4 in CR3), box-to-eye 0.09 body heights (same as batch 14); 6.9 vs 25.1 MB. No same-still RAW/JPEG pair exists. |

Specific checks you asked for:

| Check | Result |
|---|---|
| Takeoff/crossing extraction on code_fmt 4, mirror = 1 (occl, bird_in, t_ms) | **Correct.** One t_ms mis-decode (R52_4647) merges twigs A and B in flight 24 when sorted by t_ms, but the outcome is the same in capture order. Section 3. |
| Takeoffs merged or split | **None.** My time-order segmentation gives the same 84 flights as af_bird's 84 takeoff ids, each with one TS; rep runs 0–31, 0–31, 0–19 without gaps. |
| "Always twig A" a definitional artefact? | **No.** Twig A is always the first occluded run by geometry (1.4–2.5 body heights from the t = 0 position, twig B at 4.8–6.5), and the launch never failed, so the eligibility rule excluded nothing. |
| One-still overlap dips around 0.25 deciding outcomes | **They move the estimate, not the verdict.** 11 of 80 first-clear-still overlaps lie in 0.10–0.40 (8 of them TS +2 medium). Thresholds 0.15 / 0.35 give +5.3 (p 0.61) / +10.6 (p 0.28). |
| 2-still "held" | **Flips the sign, still null.** On the bird at every clear still between twigs A and B: −9.8 [−28.2, +8.6], p 0.43. In medium takeoffs, 11 of 40 have only one clear still before twig B, so a naive "2nd still" is read behind twig B. |
| Could batch 7 vs 15 differences hide a TS effect? | **Not in slow, partly in medium.** Section 6. |
| F13: "refuted" or "not replicated"? | **"Not replicated; a large effect is excluded under batch 15 conditions; the cause of batch 7's pattern is unknown."** Section 5. |

## 2. The primary result (claim 1)

`val15/v2_primary.py` gives exactly the analyst's numbers:

- slow 18/20 vs 17/20, medium 9/18 vs 9/22;
- total 27/38 vs 26/42;
- MH RD +7.0 [−11.5, +25.5] (Sato);
- exact stratified S = 27 against E = 25.6, two-sided p = 0.599.

The implementation reproduces Fisher p = 0.018 for batch 7's 6/16 vs 0/16. All 84 flights give +9.1 [−8.8, +27.0], p = 0.438. `v2b_diff.py` finds no per-takeoff difference from `prim15.csv` (held, clear-still t_ms, clear-still file, TS, type).

**Power.** In my own simulation (`v10_power.py`), with the analyst's scenario (rates centred on the pooled per-type rate), power is 0.80 at +28 points and 0.95 at +38. With TS −2 fixed at the observed rates and TS +2 lower by δ, it is 0.66 at 25, 0.83 at 30 and 0.97 at 38. The +38 figure is batch 7's all-type, all-crossing effect. On slow and medium first crossings, batch 7 was 4/6 vs 0/6 (+67 points), so the power statement is conservative.

**Effect-shape caveat.** The pooled test is weak against an effect confined to one type:

- A batch-7-shaped collapse of TS +2 in slow takeoffs only (0.90 → 0.60) has only 25% power in the stratified test, because the medium stratum adds noise.
- That case is still excluded, by the slow stratum itself: TS +2 slow held 17/20, and P(≥ 17/20 | p = 0.6) = 0.016.
- An effect confined to medium needs about +50 points there for 72% power (my simulation: 0.51 at +40), as the analyst says.

## 3. Extraction on the old page (code_fmt 4, mirror = 1)

Everything is code_fmt 4, mirror 1; the TS in the CSV matches the analyst's exiftool TSV in 2,484 of 2,484 files (`v1_inventory.py`).

- **Occlusion field.** Row C bits 22–24, Gray-coded, divided by 7. Values seen: 0 (2,187 stills), 1/7 (78), 2/7 (188), 3/7 (31). The page's occlusion is at most 3/7 = 43%, and "occl > 0" means at least about 7% of the sample grid is covered. The page computes occlusion in unmirrored coordinates for both bird and twigs, then mirrors both, so it is consistent under flip = 1.
- **Mirror.** The page encodes x as shown (W − x), and af_bird puts the head on the left for mirrored pages. The perched AF box sits on the drawn eye: overlap median 1.00, box-to-eye 0.09 body heights, the same as batch 14 (`v9_jpeg.py`). A wrong mirror would put the box about 1.2 body heights off.
- **t_ms.** 4 ms steps, zero at the start of the 80 ms crouch. Against the camera clock, the residual is median 4 ms, p95 16 ms, max 27 ms. Three t_ms values don't advance:
  - flight 4 is pre-takeoff;
  - flight 53 is at 468 → 464 ms, after twig A;
  - flight 24 at 300 → 296 ms matters. R52_4647 decodes as t = 300 ms, but the camera clock puts it at about 266 ms, between R52_4646 (232 ms, twig A) and R52_4648 (296 ms, twig B). Sorted by t_ms, flight 24's twigs A and B merge into one run. The first clear still is R52_4647 in either order and its outcome (frozen, not held) is the same. With capture order instead of t_ms order, 0 of 80 outcomes change (`v3_attack.py` §3).
- **bird_in** is geometry only (whole bird box inside the screen above the barcode band); it is 1 throughout twig A.
- **Takeoffs.** af_bird numbers takeoffs per setting (it sorts by setting, then time), which could in principle merge two same-(rep, type) flights of one TS. My time-order segmentation ignores the setting and gives the same 84 flights, one TS each, with no af_bird id spanning two flights. The rep counter steps by +1 (mod 32) at every flight, and the type alternates every flight.
- **"Always twig A".**
  - 79 takeoffs have two occluded runs and one has one (flight 24, merged as above).
  - Run 1 starts 1.4–2.5 body heights from the t = 0 position; run 2 starts 4.8–6.5. So run 1 is twig A by geometry.
  - The box was on the bird at every flight still before twig A in 80/80 takeoffs, so the eligibility rule never removed a crossing.
  - "First eligible crossing = twig A" is a property of the flights, not of the definition. The flip side: the eligibility step did no work here.
- **Twig B follows twig A closely in medium.** In 11 of 40 medium takeoffs exactly one clear still separates twig A from twig B (slow: 2–3). Any "second clear still" rule must stop at twig B.
- **Frozen flag** (`v13_frozen.py`). All 158 frozen stills have the same single box as the still before them. By design, the first still of a frozen run is not flagged (36 runs). None of the 53 held outcomes is such a still.
- **Second bird.** The page had the second bird on. The box never moved to it in any takeoff at either TS (`v3_attack.py` §6).

## 4. Robustness and secondaries (claim 2)

**Outcome definitions.** The analyst's robustness table reproduces where I re-ran it (for example, all crossings 37/59 vs 45/67). Mine (`v3_attack.py` §3, `v4_outcomes.py`, capture order):

| Outcome | TS −2 | TS +2 | MH RD [95% CI] | exact p |
|---|---|---|---|---|
| Primary | 27/38 | 26/42 | +7.0 [−11.5, +25.5] | 0.599 |
| On at every clear still between twigs A and B | 19/38 | 24/42 | −9.8 [−28.2, +8.6] | 0.431 |
| On at any clear still between A and B | 29/38 | 27/42 | +10.3 [−8.2, +28.8] | 0.305 |
| First clear still on the bird **or trailing** (not dropped) | 30/38 | 36/42 | −8.0 [−23.9, +7.8] | 0.364 |
| First clear still not frozen | 31/38 | 37/42 | −7.5 [−22.8, +7.7] | 0.352 |
| Box never frozen after twig A | 23/38 | 26/42 | −3.5 [−22.8, +15.8] | 0.802 |
| Box on the bird at any still after twig A | 29/38 | 29/42 | +5.8 [−12.6, +24.2] | 0.603 |
| Threshold 0.15 / 0.35 | 28 / 25 of 38 | 28 / 22 of 42 | +5.3 / +10.6 | 0.609 / 0.275 |
| Occlusion = occl ≥ 2/7 | 26/38 | 24/42 | +9.8 [−10.3, +29.9] | 0.468 |

Continuous versions are null as well:

- share of after-twig stills with the box on the bird: −1.0 points, permutation p 0.88;
- AF box to eye distance at the first clear still: −0.08 body heights, p 0.65 (`v17_dist.py`).

**Reading.** At the first clear still, 40 of 80 overlaps are ≥ 0.70 and 19 are exactly 0 (11 of those frozen). The 11 within 0.10–0.40 are all medium, and 8 are TS +2. Medium boxes flip between a head box (on) and a trailing body box 60–90 ms behind (overlap near 0) from one still to the next. So in medium, the single-still outcome carries a lot of noise.

The primary's +7 favours TS −2 only because TS +2 medium boxes more often trail (8 trailing vs 2) while TS −2 medium boxes more often freeze (6 vs 4). "Letting go" in F13's sense (the box freezes and stays behind) is, if anything, more common at TS −2 in medium. **The null is robust; the sign is not.**

**Design checks.**
- **Interleaving.** Runs as clusters: 39 runs, permutation p 0.453. 19 adjacent run pairs: sign-flip p 0.615.
- **Distance at the twig** (z_head at the first occluded still): slow 827 vs 834 mm, medium 834 vs 832 mm; DOF 22.9–23.4 mm.
- **Perched distance** moved 762–808 mm over the session, with no jump over 19 mm.
- **Type balance** is 20/20 slow and 18/22 medium.
- **Launch.** No launch cost (2b) is confirmed.

**One narrative detail is noise, not drift.** The analyst reads medium holds of 50% (flights 5–44) → 40% (45–84) as fitting "the slow drift in distance or fatigue". By thirds, the same outcomes rise: 4/13 → 6/13 → 8/14 (`v18_trend.py`).

The medium outcomes do cluster in time at both TS:
- flights 31–44 held 6/7, then flights 45–57 held 0/6;
- runs test p ≈ 0.08 (`v19_clusters.py`).

This session-state swing, affecting both TS within minutes, is relevant to batch 7 (section 5).

**Secondaries.** Holm over the 17 metrics is arithmetically right: the smallest raw p is 0.020, and 17 × 0.020 = 0.34. Two of the 17 are degenerate (0% at both TS), which doesn't change anything. Both leads reproduce in `v5_leads.py`.

- **(a) Twig B held more at TS +2.** Slow 9/16 vs 15/16, medium 1/5 vs 4/9; RD −33.8 [−57.4, −10.1], p 0.020.
  - It disappears with "on at the 1st or 2nd clear still": 18/21 vs 20/25, RD 0.0.
  - It lives in flights 5–44 (p 0.018) and is weaker in flights 45–84 (−16, p 0.65).
  - Two extra caveats:
    - it was found while examining robustness, then put into the family (`secondary15.py` docstring), so its raw p is optimistic;
    - eligibility for twig B depends on the twig-A outcome (medium: 5/18 vs 9/22 eligible), so it compares selected subsets.
  - Treat it as dead.
- **(b) Focus lag before twig A, −7.9 ms at TS −2.** Reproduced (p 0.020).
  - The analyst's selection worry doesn't apply here: the lag is defined in 100% of pre-twig stills.
  - It is not a head/body box mix artefact. Head-box stills only: −7.4 ms, p 0.043. Head-box share before twig A: −1.4 points, p 0.77 (`v12_flag.py`).
  - It is −13 ms in flights 5–44 and −3.8 ms in 45–84.
  - It is the same thing as the +1.5 mm signed-error difference. In slow launches the depth changes slowly, so a 1.5 mm focus offset reads as a large lag.
  - A lead only.

## 5. Batch 7 and the ruling on F13 (claim 3)

`val15/v6_batch7.py` reproduces the batch 7 TS twig series:
- all eligible crossings (af_compare rule): 6/16, 4/18, 0/16;
- first crossing per takeoff: 5/13, 3/15, 0/15;
- slow: 3/3, 3/4, 0/3;
- medium: 1/3, 0/3, 0/3;
- slow + medium TS −2 vs +2: 4/6 vs 0/6, exact p 0.050.

**What the analyst got right.**
- TS order and time are perfectly confounded in batch 7.
- The setup moved at every block boundary: −31 mm before TS 0, and −17 then −18 mm over the first two TS +2 flights.
- It moved again inside the TS +2 block: +82 mm between 19:10:35 and 19:10:42 (flights 98 → 99), turn −28.5° → −30.2°.

**What the data don't support.**
1. **Geometry doesn't sort the outcomes.** TS +2 held 0/6 in the near geometry (870–890 mm) and 0/9 in the far one (950–961 mm). The near geometry was *closer* than the TS −2 block (904–932 mm). The analyst argues elsewhere that closer is easier, yet the near geometry lost everything too.
2. **The TS −2 block also had two geometries.** The analyst writes "the TS −2 block drifted from 904 to 932 mm". But its first flight (R52_2339–2344, slow, held) was at 786 mm with the bird 437 px tall, against 384 px one flight later (`v15_b7first.py`). The TS −2 block started at almost batch 15's distance.
3. **"Holds fell block by block in time order (5/13 → 3/15 → 0/15)"** is the TS trend itself, restated. It can't count as evidence for drift over TS. Within blocks the decline is mild: TS −2 3/6 → 2/7, TS 0 2/7 → 1/8, TS +2 0/7 → 0/8.

**What does lend some support to session state.**
- **The slow change point comes one flight before the TS switch.** Slow flights in time order: H H H (TS −2), H H H **L** (TS 0, the last at 19:09:45), L L L (TS +2 from 19:09:57). This is one observation (TS 0 slow was 3/4 overall), so it is weak.
- **Batch 15 shows the tracker's hold rate can swing within minutes at both TS** (medium 6/7 then 0/6; runs test p ≈ 0.08). A blocked design would have attributed such a swing to the setting.

But batch 15 slow lost at most two in a row (flights 35 and 37), while batch 7 slow lost four in a row. Session-state swings of batch 15's size don't easily produce batch 7's slow run.

**Ruling.** What the data support:

- **F13 did not replicate.** Under batch 15 conditions a TS −2 advantage of more than about 25 points is excluded (primary CI upper bound +25.5). The batch 7 collapse of TS +2 in slow takeoffs (0/3) is absent: 17/20 in batch 15, cross-batch Fisher p = 0.011.
- **"TS +2 lets go at every twig" is false for this rig in batch 15 conditions.** In that sense the strong wording is refuted.
- **The batch 7 observation itself is unexplained.** Three explanations are open:
  - a session-state change that happened to coincide with the TS +2 block;
  - chance plus selection (it was the one survivor of about 25 contrasts; slow alone is 3/3 vs 0/3, Fisher p 0.10);
  - a TS effect that needs batch-7-like conditions (farther camera, smaller bird, five-type session).

  The data can't separate these. Nothing in them makes session state the "best" explanation.

Suggested status for `AF-FINDINGS.md`:

> F13 **✘ not replicated.** In batch 15 (interleaved, 80 takeoffs, pre-declared), TS −2 vs +2 at the first twig: +7 [−12, +26] points, p = 0.60; the sign flips with reasonable outcome definitions (−10 to +11). TS +2 slow held 17/20, against 0/3 in batch 7. The batch 7 pattern (TS in time order) remains unexplained: a setup change, chance, or a condition-specific effect.

The analyst's replacement for recommendation 1 ("no TS preference from the screen tests"; low TS still reasonable to try if branches at other distances pull focus) is fine as written.

## 6. Batch 7 vs 15: could the differences hide a TS effect? (claim 4)

**Geometry and exposure** (`v7_cross.py`, `v8b_exposure.sh`, `v8_lum.py`).
- **Distance.** Perched z is 790 mm in batch 15 vs 903–958 mm in the batch 7 twig blocks, 12–18% closer.
- **Bird size.** The bird is 53.8 body px per 1000 px of image width, vs 44.1–46.8 (15–22% larger).
- **Exposure.** ISO 1600 vs 800 at 1/1250 s. ISO is manual in both (AutoISO 100, BaseISO = ISO). Canon MeasuredEV is 7.34 vs 7.54, so the scene was only about 0.2 EV darker. Perched-still luminance is 112 vs 78.5 (centre median, 8 stills each), about 1 EV brighter images.

So the analyst's "the scene was 1 EV darker" is wrong. The screen was about as bright; the camera applied twice the gain.

**Tracking quality with the type mix matched** (`v14_b7b15.py`; box lag from 100 ms to twig A, per-takeoff medians):

| | Slow lag | Slow first-crossing held | Medium lag | Medium held |
|---|---|---|---|---|
| b7 twigs TS −2/0 | 19 ms | 6/7 | 18 ms | 1/6 |
| b7 twigs TS +2 | 16 ms | 0/3 | 22 ms | 0/3 |
| b15 TS −2 | 12 ms | 18/20 | 16 ms | 9/18 |
| b15 TS +2 | 10 ms | 17/20 | 17 ms | 9/22 |

The headline "box lag 12–14 vs 26–31 ms" compares af_compare's type-balanced means, and batch 7's include fast types. Matched, batch 15 is about 6 ms better in slow and 1–5 ms better in medium. Slow twig holds at TS −2/0 were the same in both batches (86% vs 88%).

"Batch 15 tracks better at both TS" is therefore mostly two things:
- batch 15 medium (45% vs 1/6);
- batch 7's TS +2 block, which is the F13 effect itself.

It is not a general tracking advantage that would explain the non-replication.

**The no-twig baseline claim** (`v6_batch7.py`, last block). It reproduces exactly: batch 7's clean runs keep the box at the first still at or after the typical clear time (slow 360 ms, medium 264 ms) in slow 13/14 and medium 8/13. The caveats:
- these runs are all TS 0 but A/D −2/0/+2;
- they were shot before the twig series, at turn −24° to −29° and about 950 mm.

**Does batch 15 hide a TS effect because tracking is too easy?**
- **Slow: no.** Slow is near ceiling in batch 15 (88%), but it was equally near ceiling in batch 7 at TS −2 and 0 (86%). F13's signal in batch 7 was a collapse at TS +2 (0/3), and a ceiling can't hide a collapse. Batch 15's TS +2 slow 17/20 excludes a TS +2 rate of 0.6 or lower (p = 0.016).
- **Medium: partly.**
  - Without twigs, batch 7 medium launches first lose the box at a median 288 ms, 62% before 330 ms.
  - In batch 15, twig A clears at about 264 ms, and the first box-off is at a median 266 ms (92% before 330 ms).
  - So the medium outcome mixes the ordinary loss of a medium launch with any twig effect. That dilutes a TS effect, and batch 15 has no no-twig control to separate the two.
- **Bird size and gain.** They may make batch 15 easier than batch 7, which leaves the "only in batch-7-like conditions" loophole open. Closing it would need an interleaved rerun at about 950 mm.
- **JPEG vs CR3.** This cannot hide or create an AF effect: the camera tracks before it encodes the file. Drop "JPEG-only capture" from the list of candidate reasons.

## 7. JPEG sanity (claim 5)

`v9_jpeg.py` and `v9b_strip.py` reproduce the table's levels:

- **Decoding:** 100%.
- **Strip state with the bird drawn:** ok 96.3%, edge 3.7%. Edge readings: 68% with the bird partly off screen; split 32 TS −2 vs 44 TS +2.
- **Strip ok:** 100% perched, 98.2% in flight.
- **Peak/median:** perched median 9.0 [p10 8.5]; flight 7.9.
- **Perched geometry and box:** perched z_head SD 2.0 mm within takeoff; box width 23.3 per 1000 px, against 23.4 for both CR3 batches.
- **Focus − box, 150–300 ms:** −1.0 mm.
- **Multi-box stills:** 9.1%.
- **Files:** median 6.9 MB (17.0 GB) against 25.1 MB for the batch 14 CR3s. That's 3.6×.

My perched z_focus SD is 2.2 mm (median over takeoffs with ≥ 3 ok stills), and the same rule gives 2.5 mm for batches 7 and 14. The analyst's 2.5 / 2.7 mm uses a slightly different rule; both say "CR3 level".

The limit is the one the analyst states: these are levels from different sessions, not the same stills as RAW and JPEG. `HANDOFF.md`'s RAW + JPEG check is still the proper validation. Nothing here argues against using M JPEGs.

## 8. The most informative next test

Batch 15 answers the on-screen question well enough. Same-plane twigs don't make TS matter by more than about 25 points, and shrinking that to ±10 points would take about 260 takeoffs in total, over 3× batch 15 (`v16_nexttest.py`), to answer a question that isn't the field one. What Canon describes TS for, and what the screen can't draw, is an obstacle at a *different distance* that could pull focus. So the most informative next test adds one real obstacle and keeps everything else.

**Near-obstacle TS test.**

- **Setup.**
  - Same camera position, RF 50 mm f/1.4, electronic shutter, turned monitor, `bird-sim.html?seq=1&flip=1&twigs=0`: slow takeoffs only, and on-screen twigs off.
  - Slow takeoffs hold 88% on this rig, so a loss at the obstacle stands out. In medium, the ordinary loss at about 260–290 ms swamps it.
- **Obstacle.** One real leafy twig or a dark 1–2 cm dowel with a few leaves on a clamp or light stand, about 20–30 cm in front of the bird's part of the screen (about 10–15 DOF nearer).
  - It should cross the slow flight path where on-screen twig A was: about 0.3 screen heights from the perch, reached at about 270–360 ms.
  - It must enter from the side, so it doesn't cover the corner markers, the focus strip at the top, or the barcode at the bottom.
  - Leave it and the camera untouched for the whole session.
- **Settings.** TS −2 and TS +2 in C1/C2, identical otherwise (A/D 0, Case Manual, WAT on), alternated **every flight** with the mode dial. If that's too fiddly, alternate every 2 flights as in batch 15.
- **N.** 60 slow flights per TS, in two sessions on different days (30 + 30 per TS per session, 4 warm-up flights each, starting setting counterbalanced).
  - My simulation (exact test stratified by session): power 0.96 for 90% vs 60% and 0.72 for 90% vs 70%. 80 per TS gives 0.86 for a 20-point difference.
  - The same numbers hold for a "focus pulled" rate of 10% vs 40% or 10% vs 30%.
- **Time and storage.** Batch 15 ran at 7.7 s per flight, so 64 flights take about 8–9 minutes of shooting per session. In M JPEG that's about 13 GB per session (about 0.2 GB per flight).
- **Analysis.** Almost no new code.
  - The obstacle is static, so its image mask is taken once from a still, and "behind the obstacle" is the bird box overlapping that mask. Because the slow path is deterministic, that's effectively a fixed t_ms window.
  - Focus pull shows in columns that already exist: the lens-reported FocusDistanceLower/Upper (`fd_lo`/`fd_hi`) drops toward the obstacle's distance, and the strip goes `flat`/`edge` when the screen is all out of focus.
- **Pre-declare.**
  - Primary: *focus pulled to the obstacle*, meaning any still from crossing start to 150 ms after clearing with the lens-reported focus nearer than the bird by more than 3 DOF. Test TS −2 vs +2 with an exact test stratified by session, two-sided α 0.05, fixed N, no interim look.
  - Secondary: batch 15's box-on-bird at the first clear still.
- **Pilot first.** Shoot 10 flights (5 per TS). Check two things:
  - the obstacle is acted on at least sometimes (box moves to it or focus is pulled);
  - the markers, strip and barcode still decode.

  If neither TS ever reacts to a blurred near twig, move it closer to the screen or make it leafier before spending the full session.

If you don't want a physical obstacle, the honest alternative is to stop testing TS on the screen. The remaining loophole (an effect only at batch 7's distance) could be closed by a batch 15 rerun at about 950 mm with the same N. But that tests a same-plane twig again, and it's less useful for the field question.

## 9. What changed relative to the analyst

- **F13 wording:** from "refuted as stated / best explained by order or session state" to "not replicated; a large effect is excluded under batch 15 conditions; batch 7's cause is unknown". The geometry story fails:
  - TS +2 held 0/6 before the +82 mm jump and 0/9 after;
  - the TS −2 block also started in another geometry (786 mm);
  - the block-by-block decline is the TS contrast restated.
- **Sign instability of the primary:** reasonable outcome definitions give −9.8 to +10.6 points. Counting a trailing box as "kept", TS +2 does better (−8.0). In medium, TS −2 boxes froze more often (6/18 vs 4/22).
- **Session-state swings exist within batch 15** at both TS (medium 6/7 then 0/6, runs test p ≈ 0.08). The analyst's "medium 50% → 40%, fits drift or fatigue" is noise: by thirds it is 31% → 46% → 57%.
- **Cross-session tracking:** the box-lag headline (12–14 vs 26–31 ms) is a type-mix artefact; matched, it is 10–12 vs 16–19 ms (slow). Batch 7 slow at TS −2/0 held as well as batch 15. The scene was not 1 EV darker (MeasuredEV −0.2 EV; images about 1 EV brighter at ISO 1600). JPEG capture cannot change AF.
- **Extraction:** confirmed, and a t_ms mis-decode is documented (R52_4647, flight 24; no effect on any outcome). In 11 of 40 medium takeoffs only one clear still separates twigs A and B.
- **Twig B lead:** besides the 2-still collapse, it was found post hoc and compares subsets selected by the twig-A outcome.
- **Focus-lag lead:** survives restriction to head-box stills (−7.4 ms), so it is not a box-mix artefact. It is still only a lead.

## 10. Scripts and outputs (`analysis-scripts/val15/`)

Run everything with `sh analysis-scripts/val15/run_all.sh`. Each script writes `<name>.txt` next to itself; run a single one with `cd analysis-scripts/val15 && python3 <name>.py`.

| Script | Content |
|---|---|
| `vlib.py` | Loader, time-order takeoff segmentation, crossings, exact stratified test, MH RD (Sato), Newcombe, Holm, stratified permutation and bootstrap |
| `v1_inventory.py` | Segmentation vs af_bird ids, TS vs exif TSV, rep/type sequence, runs, t_ms QC (`flights15.csv`) |
| `v2_primary.py`, `v2b_diff.py` | Primary test; per-takeoff diff against `an15/prim15.csv` (`prim_val15.csv`) |
| `v3_attack.py` | Crossing geometry, launch check, outcome variants, threshold proximity, loss states, second bird, run clusters, distance, thirds |
| `v4_outcomes.py` | Twig-B-aware 2-still definitions, "not dropped", frozen variants, continuous on-share |
| `v5_leads.py`, `v12_flag.py` | Twig B lead; launch-window metrics; focus lag by box type and half |
| `v6_batch7.py`, `v15_b7first.py`, `v14_b7b15.py` | Batch 7 timeline, TS twig contrast, geometry jumps, outcomes by geometry, no-twig baseline; b7 vs b15 with type mix matched |
| `v7_cross.py` | Distance, bird size, lag windows, first box-off timing, cross-batch slow TS +2, descriptive pooling |
| `v8_lum.py`, `v8b_exposure.sh` | Perched-still luminance and exposure EXIF (read-only on the SSD) |
| `v9_jpeg.py`, `v9b_strip.py` | JPEG sanity levels vs batches 7 and 14; file sizes |
| `v10_power.py`, `v16_nexttest.py` | Power of the primary under four effect shapes; sizing of the next test |
| `v11_misc.py`, `v13_frozen.py`, `v17_dist.py`, `v18_trend.py`, `v19_clusters.py` | All crossings, first loss, freeze; frozen-flag sanity; box-eye distance; halves vs thirds; temporal clustering |
