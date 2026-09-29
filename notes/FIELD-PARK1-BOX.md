# Park field test 1 (2026-09-24): subject detection and AF box behaviour

**Status:** written 2026-09-24 by a second af-analyst from the first analyst's scripts and outputs. Every script was re-run (the outputs are byte-identical), checked, and extended where the brief had gaps (`v2/` scripts). Nothing in the blind rating folders was written. The lens/focus side is in `FIELD-PARK1-LENS.md` and isn't repeated here.

**Paths.** Working folder `$MAGPIE_RAWS/park1-work/box/` (called `box/` below); repo copy `analysis-scripts/park1-box/` (same files, including the three 3–7 MB pickles; `old_run/` without pickles). Scripts `bx_*.py` run from `box/` (`python3 bx_x.py > x.txt`). The new scripts `bx2_*.py` run from `box/v2/` (`python3 bx2_x.py > x2.txt`). `box/rerun_all.sh` rebuilds everything except the eye sheets. **Don't re-run `bx_eye_sheets.py`:** it mints new random panel IDs and would orphan the labels.

## 0. Summary

**Data.** One session, RF100-500 ± 1.4×, whole-area tracking (WAT) on. There are 269 bursts: 129 with no takeoff, 101 takeoffs, 8 unclear, 31 short (< 10 frames), plus the 2 WAT-off jay bursts, flagged. The takeoff box analysis uses 85 takeoffs from 15 runs where the box was on the bird at t0−1. The main measure is the blind stage-1 rater's per-frame `box_on_bird`.

**Findings (descriptive; robust where a CI is given):**
1. **The camera finds perched birds.**
   - A subject box is present in 95 % [91, 99] of frames of no-takeoff bursts and 99 % [97, 100] of pre-takeoff frames.
   - 260 of 269 bursts had a subject box in the first saved frame.
   - Frames without a subject are mostly small birds deep in foliage. The in-focus points then sit on leaves next to the bird in 50 % [35, 65] of sampled frames.
2. **The square "eye/head" box is on the eye or head in only ~70 % of perched frames:** eye 45 %, head 25 %, other body parts 17 %, beside the bird 10 % (n = 40, by eye).
   - The metadata class "head" therefore overstates eye detection in the field.
   - A small square box also wanders over large birds: 91 % of perched "jumps" stay on the same bird (82-jump census).
3. **At takeoff the box is the limit, as on the screen, but it fails sooner.**
   - Box still on the bird (Kaplan–Meier) at t0+3: 0.58; t0+5: 0.46; t0+10: 0.29; t0+14: 0.25.
   - Flights: median first loss 3 frames (~100 ms); 93 % lost by t0+10.
   - Hops: 52 % never lose the box in the window.
   - Screen reference: first loss at 157–184 ms for fast takeoffs (F6) and 275–335 ms on clean speed-1.0 turned-monitor takeoffs (F1).
4. **How the box loses the bird:**
   - It stays at the perch spot: 33 % [18, 45] of takeoffs.
   - It slides onto clutter next to the perch: 20 % [9, 32].
   - It trails just behind the bird: 11 % [3, 21].
   - It goes to the background: 4 %.
   - It drops the subject: 6 %.
   - It never loses the bird: 26 % [13, 44].
   - **It almost never jumps away:** 56 of 58 first losses with a box happen without a box jump, and 42 of 45 in-flight jumps stay on the bird.
   - It rarely comes back: a later rated frame is on the bird in 12 of 63 losses, and at t0+14 in 6 of 63.
5. **"Left on the perch" is not the screen's pixel-identical freeze.** Only 30 % of those boxes are pixel-identical frame to frame; the camera keeps re-drawing the box on the perch or the foliage. af_field's `frozen` catches 24 % of rater-judged off-bird frames (precision 0.80).
6. **Head ↔ body flicker:**
   - perched 1.7 /s [1.2, 2.3];
   - just before takeoff 3.1 /s;
   - in flight with the box on the bird 4.1 /s [2.7, 5.5];
   - screen: perched 0–2.3 /s, flight 5.7–8.4 /s. The same kind of behaviour, somewhat slower in the field.
7. **Box vs lens.**
   - After takeoff, with the box on the bird, the lens is > 1 DOF from the perch distance in 13 % [7, 20] of frames; with the box off the bird, 42 % [30, 55].
   - A box that slides onto clutter takes the lens with it: median 1.4 DOF, mostly behind (70 % of frames).
   - A box left on the perch leaves the lens near the perch distance (median +0.08 DOF), so the bird goes soft.

**TS −2 vs TS +2 (A/D +2): no evidence either way.**
- **Pre-declared box endpoint** (share of t0…t0+14 frames with the box on the bird):
  - TS −2 0.60 vs TS +2 0.42, difference −0.18 [−0.37, +0.01] over takeoffs;
  - pre-declared permutation p 0.082;
  - run-level exact permutation p 0.42.
- **The whole difference is one run.** Run 4 is the only TS +2 run with the 1.4× (great tits in a chestnut, Spot, share 0.25):
  - without run 4: +0.06 [−0.21, +0.30], p 0.69;
  - bare lens only: +0.01.
- **Where the box goes when lost:** to clutter or background in 17 % (TS −2) vs 25 % (TS +2), p 0.51.
- **Perched in clutter:** no difference in jumps, no-subject share or head share.
- **Power:** MDE 28 points over takeoffs, 54 points over runs.

**Guide checks:**
- **(a) Spot vs Flexible Zone 1:** no acquisition failure on dark birds in either area (27 / 34 bursts, 0 failures; upper bounds 11 % / 8 %). The acquisition itself happens at half-press, before the first saved frame, so its speed can't be measured.
- **(b) The jay (B190, WAT off, FZ1):** the lens held 24–25 m on mossy branches in front while the body box sat on the jay at ~32 m. This fits "nearest subject with detail in the zone" in one burst. With WAT on, neither this analysis nor the lens analysis shows a near bias.
- **(c) Switching tracked subjects:** "On Subject" (the middle value) in all files. Box jumps to another bird: 3 of 82 perched jumps (crow/rook groups), 0 of 58 takeoff losses. The setting can't be contrasted, and the dominant failure (box left on perch or clutter) isn't a subject switch.

**Leads (not findings):**
- Dense clutter lowers head-box share and box retention at takeoff.
- Larger birds in frame get more head boxes (within species 5/5 positive).
- More flicker and fewer head boxes in the perched phase of takeoff bursts than in no-takeoff bursts.
- Body-box frames sit > 1 DOF off slightly more often than head-box frames.

## 1. Audit of the earlier analyst's work

**Reproduction.**
- `box/rerun_all.sh` re-ran `bx_load` → `bx_metrics` → all analysis scripts from the remapped paths.
- Every output (`inv, detect, acq, fate, drivers, ts, focus, screen_flicker .txt`; `bursts_box, phase_metrics, fate_takeoffs .csv`) is identical to the originals (`box/old_run/`). The bootstrap seeds are fixed.
- The stage-1 rating files and `blind_key*.csv` are hash-identical to the frozen checkpoint.

**Independent recomputation** (`v2/bx2_verify.py` → `v2/verify.txt`). It doesn't use the bx_ modules and maps ratings by file name through `blind_key_frames.csv`. It reproduces:
- the set sizes (238 rated bursts: 129 / 101 / 8);
- the 85-takeoff fate sample and 1,158 rated frames;
- the per-frame box-on-bird curve and the KM curve to 3 decimals;
- the TS endpoint means (0.595 / 0.416);
- the flicker rates (1.73 /s no-takeoff, 3.12 /s pre-t0).

The blind sheet frame index equals the burst frame index `j` in 6,477 of 6,477 frames.

**Problems found and how they are handled here:**

| # | Issue | Effect | Handling |
|---|---|---|---|
| 1 | `bx_fate.py` metadata fate "moved" (box centre > 0.5 × the t0−1 box size from the perch) is triggered by a small head box turning into a large box at the same spot | 8 of 35 "moved" were the box still on the perch by eye; 3 of 23 "perch" were not | The eye class of the first-loss frame (S3, all 58) is used as the fate; the metadata class is only given as a cross-tab |
| 2 | af_field `frozen` in perched phases flags a still box on a still bird while something else moves | "Frozen" 6–7 % in perched phases is not a loss | Reported as "box pixel-identical", not as lost |
| 3 | `detect.txt` phase "takeoff:post" includes the 10 bursts already airborne at frame 0 (t0 = 0) | Mixes flights with launches | The `af_on_bird_pre = yes` table (85 takeoffs, t0 ≥ 1) is the one reported |
| 4 | Burst-level permutations in `bx_ts.py` (e.g. "6–25 m, p 0.026") ignore that settings came in runs | Anti-conservative | Run-level exact permutations are reported next to them; the takeoff-level test is kept only because it is the pre-declared primary test |
| 5 | `extra.txt`: the TS × eye-class table was truncated by the pandas display width | Unreadable | `bx_extra.py` now sets the display width (one line added, commented); `extra.txt` re-run; the numbers are unchanged |
| 6 | The TS contrast is carried by one run (run 4: TS +2, 1.4×, Spot, chestnut) | The −0.18 disappears without it | New `v2/bx2_ts.py`: leave-one-run-out, extender strata, time blocks |
| 7 | Not done: in-flight jump destinations, strips, guide checks (b)/(c), re-acquisition after a loss | Gaps in the brief | `v2/bx2_jumps.py`, `bx2_strips.py`, `bx2_jay.py`, `bx2_acq.py` |
| 8 | Minor: `bx_drivers.py` codes `ts` = TS/2 over all bursts, so TS 0 / A/D +2 and TS −2 / A/D 0 enter it | The TS coefficient there mixes A/D | TS is only read from `bx_ts.py` / `bx2_ts.py` |
| 9 | Minor: short bursts get the run of the nearest same-setting ≥ 10-frame burst | Can misplace a short burst between runs | Short bursts are never used in a TS test |

**Eye labels** (`box/eye/`, S1–S4, 260 panels).
- They were made by the first analyst from sheets that carried only random panel IDs, with the sample rules written first (`eye/PLAN.md`, 20:25; sheets 20:27; labels 20:29–20:38).
- They are blind to setting, not to the hypotheses.
- I re-viewed 24 panels (S1 sheet 2, S2 sheet 3, S3 sheets 1 and 5) and agree with all 24.
- One pattern is borderline: "near_clutter" includes boxes that moved in the flight direction but no longer touch the bird, which one could also call "trail".

## 2. Sets and inventory

`bx_inv.py` → `inv.txt`. Unit = burst (> 1 s capture gap). WAT-off bursts are excluded, except the two jay bursts (user ruling). Takeoff, t0, scene and clutter come from each burst's main stage-1 rater. Medians [IQR] over bursts; box classes are pooled over frames.

| Set | Bursts | Runs | Frames | Frames/burst | Lens distance (m) | DOF (mm) | Est. bird length (px) | Head / body / no-subject frames | 1.4× | Spot |
|---|---|---|---|---|---|---|---|---|---|---|
| No takeoff | 129 | 19 | 3,139 | 20 | 12.6 [9.4–20.1] | 271 [154–689] | 1,778 [1,450–2,209] | 0.66 / 0.30 / 0.04 | 11 | 56 |
| Takeoff | 101 | 17 | 3,151 | 23 | 12.3 [8.4–21.2] | 225 [121–776] | 1,515 [1,206–1,766] | 0.28 / 0.63 / 0.09 | 20 | 63 |
| Unclear | 8 | 6 | 187 | 21 | 14.3 | 352 | 1,580 | 0.42 / 0.37 / 0.21 | 1 | 4 |
| Short (< 10) | 31 | 11 | 182 | 6 | 12.8 [9.2–36.1] | 278 | – (not labelled) | 0.51 / 0.42 / 0.08 | 3 | 8 |
| Jay, WAT off | 2 | (11) | 51 | 25.5 | 28.7 | 1,424 | 1,374 | 0.71 / 0.26 / 0.04 | 0 | 0 |

**Takeoffs (101):**
- 53 flights, 45 hops, 3 unclear;
- 10 already airborne at frame 0;
- `af_on_bird_pre`: yes 85, no 5, unclear 1, na 10;
- t0 at frame 8 [6–9.5]; 15 [14–19.5] frames exist after t0.

**Composition:**

| | No takeoff | Takeoff |
|---|---|---|
| Species | white wagtail 44, hooded crow 24, great spotted woodpecker 17, blue tit 13, jay 6, tree sparrow 6, rook/carrion crow 6, dark feral pigeon 4 | blue tit 44, hooded crow 20, great tit 13, woodpecker 5, leaf warbler 5 |
| Tone (light / dark / bw / jay) | 69 / 36 / 17 / 6 | 69 / 24 / 7 / 0 |
| Scene (ground / foliage / branch / open) | 79 / 35 / 13 / 2 | 15 / 70 / 7 / 8 |
| Clutter (clear / some / dense) | 27 / 81 / 21 | 22 / 60 / 19 |
| Setting (TS−2 A+2 / TS+2 A+2 / TS0 A+2 / TS−2 A0 / TS+2 A0) | 51 / 53 / 6 / 17 / 2 | 50 / 25 / 21 / 5 / 0 |

- **Takeoff and no-takeoff bursts are different scenes.** Takeoffs are mostly tits in foliage; non-takeoffs mostly wagtails and crows on the ground.
- Within-run contrasts are used where possible. 15 runs hold both kinds.
- The run table (19 runs, time order, setting, distance, tone) is in `inv.txt`. It matches FIELD-PARK1-ANALYSIS §2.3.

**Bird size in frame** (single-box frames of rated bursts, `inv.txt`). The bird's length in px is estimated from a field-guide body length, the focal length and the lens distance, so it is approximate: the lens distance scale is uncalibrated on this lens (AF-FIELD-TOOLS).
- Body box / bird length: 0.61 [0.49–0.75].
- Square box / bird length: 0.13 [0.10–0.20].
- Canon's square box is mostly 192 px (median 192 no-takeoff, 288 takeoff: closer tits); body boxes median 835–866 px.

## 3. Detection and box metrics per set and phase

`bx_detect.py` → `detect.txt`.
- **Unit:** burst-phase.
- **CIs:** two-stage run-cluster bootstrap.
- **Aggregation:** shares are means over bursts; rates are pooled (events / pair-seconds of consecutive 30 fps single-box frames).
- **Definitions:**
  - flip = head ↔ body class change;
  - jump = centre moved > 0.5 × (sum of the two box sizes);
  - same = coordinates identical to the previous frame;
  - loss = subject box → no subject.
- **Phases:** pre = j < t0, post = t0…t0+14, late = after t0+14. Takeoff rows use the 85 takeoffs with `af_on_bird_pre = yes`.

| Set / phase | Bursts (runs) | Frames | Subject box | No subject | Square of single | Flips /s | Jumps /s | Losses /s | Pixel-identical | af_field frozen |
|---|---|---|---|---|---|---|---|---|---|---|
| No takeoff | 129 (19) | 3,139 | 95 % [91, 99] | 5 % [1, 10] | 68 % [55, 80] | 1.7 [1.2, 2.3] | 0.70 [0.22, 1.29] | 0.15 [0.04, 0.26] | 24 % [19, 29] | 6 % [4, 9] |
| Takeoff, pre-t0 | 85 (15) | 830 | 99 % [97, 100] | 1 % [0, 3] | 43 % [32, 54] | 3.1 [2.1, 4.2] | 0.67 [0.11, 1.73] | 0.00 | 18 % [11, 25] | 7 % [2, 11] |
| Takeoff, t0…t0+14 | 85 (15) | 1,178 | 91 % [84, 97] | 9 % [3, 16] | 27 % [16, 37] | 3.1 [2.2, 4.1] | 1.53 [0.84, 2.44] | 0.48 [0.22, 0.76] | 23 % [15, 29] | 15 % [9, 22] |
| Takeoff, after t0+14 | 39 (15) | 704 | 76 % [60, 90] | 22 % [9, 39] | 32 % [16, 49] | 3.3 [1.1, 5.8] | 0.47 [0, 1.62] | 0.38 [0.09, 1.16] | 21 % [5, 36] | 15 % [2, 30] |
| Unclear (no t0) | 6 (5) | 156 | 72 % [43, 95] | 28 % [6, 57] | 52 % [21, 90] | 2.2 [0.7, 3.8] | 1.38 [0, 3.29] | 0.58 [0.15, 1.29] | 34 % | 14 % |
| Short (< 10) | 31 (11) | 182 | 92 % [75, 100] | 8 % [0, 25] | 53 % [35, 79] | 1.5 [0.2, 2.8] | 1.31 [0, 4.47] | 0.16 [0, 0.78] | 43 % [27, 58] | 7 % [1, 14] |
| Jay, WAT off | 2 (1) | 51 | 92 % | 8 % | 47 % | 0.7 | 1.96 | 0.59 | 46 % | 29 % |

**Paired contrasts** (same source):
- **Within takeoff bursts, post − pre** (91 bursts, 15 runs):
  - subject box −8.6 points [−15.9, −2.7];
  - square-box share −17.5 [−28.6, −6.4];
  - af_field frozen +9.7 [+4.1, +15.4];
  - jumps +0.96 /s [+0.03, +1.84];
  - flicker +0.10 /s [−1.20, +1.37].
- **Pre-t0 of takeoff bursts − no-takeoff bursts, within the 15 runs holding both:**
  - square-box share −21.6 points [−36.4, −4.7];
  - flicker +1.3 /s [+0.2, +2.5];
  - subject box +4.6 [−1.6, +14.0];
  - jumps +0.21 /s [−0.25, +0.76].
  - The head share doesn't fall towards t0: t0−3…t0−1 minus t0−12…t0−6 = +2.9 points [−12, +18] (`extra.txt`). So this is about which birds took off, not a pre-launch trend. **Lead.**

**Short bursts** (< 10 frames, 31, unrated) behave like perched bursts: 92 % subject box, 53 % square. **The WAT-off jay bursts** are dominated by B190's pixel-identical body box (§8b).

### 3.1 Head ↔ body flicker vs the screen

Sources: `bx_drivers.py` → `drivers.txt` (last block); `bx_screen_flicker.py` → `screen_flicker.txt` (batches 10–15, af_bird ground truth).

| Condition | Field (park) | Screen |
|---|---|---|
| Perched | 1.7 /s [1.2, 2.3] (no takeoff); 3.3 /s [2.0, 4.6] (t0−8…t0−1, 81 takeoffs) | 0–2.3 /s (pooled per batch) |
| Flight, box on the bird in both frames | 4.1 /s [2.7, 5.5] (69 takeoffs, 501 pairs) | 5.7–8.4 /s (F26: ~7 /s) |
| Square (head) share, perched / flight | 68 % / 27 % | 87–96 % / 65–77 % |

- The same behaviour as on the screen: more flicker in flight than perched, somewhat slower in the field.
- The field has far fewer head boxes. After takeoff a real bird shows its head less, is smaller in frame, and the box is often a body box.

### 3.2 Where the box sits on a perched bird (S1, by eye)

Pre-declared random draw of 40 square and 40 non-square single-box perched frames, one per burst per class (`eye/PLAN.md`). Wide + box crops; labels in `eye/labels_S1.csv`. Summary: `bx_extra.py` → `extra.txt`, Wilson 95 % CIs.

| Square ("head/eye") box, n = 40 | | Non-square (body) box, n = 40 | |
|---|---|---|---|
| on the eye | 18 (45 % [31, 60]) | whole bird (≥ ~80 %) | 29 (72 % [57, 84]) |
| head, eye not inside or not visible | 10 (25 % [14, 40]) | part of the body | 5 (12 %) |
| other body parts (wings, back, belly, tail) | 7 (17 %) | mainly the head | 3 (8 %) |
| beside the bird (sky, leaf, grass) | 4 (10 % [4, 23]) | beside the bird / body only / two birds | 1 / 1 / 1 |
| whole bird | 1 | | |

- For square boxes ≤ 350 px (n = 33): eye 52 %, head 27 %.
- Square boxes > 350 px (n = 7, close birds) are mostly on body parts.
- **Feet:** no S1 frame. One S2 jump went to a foot (a blue tit on a twig).
- **So "square = eye/head" (af_field's rule, 97.7 % right on the screen) holds for about 70 % of perched field frames.** The rest are the square box on a body part or just beside the bird.

### 3.3 Perched box jumps: where to (S2, census)

All 82 perched jumps in 36 bursts, previous and jump frames side by side (`extra.txt`):

| Destination | Count | Share |
|---|---|---|
| **same bird** (crown → face, back → throat, body → eye box) | 75 | **91 % [83, 96]** |
| another bird | 3 | 4 % [1, 10] (crow/rook groups B6, B249 ×2) |
| background (grass in front of a rook's bill) | 2 | 2 % |
| object (dry leaf beside a sparrow) | 1 | 1 % |
| unclear (pigeon group) | 1 | 1 % |

- In 15 of the jumps the box was off the bird before; 13 of them landed on the bird. So a perched "jump" is mostly re-framing or re-acquisition.
- 67 of 82 are square → square (63 of them on the same bird): the small box relocating over the bird.

### 3.4 Frames without a subject box (S4)

Random 40 no-subject frames, at most 2 per burst (`extra.txt`). What the orange in-focus points sit on:

| Location | Count | Share |
|---|---|---|
| clutter next to the bird | 20 | 50 % [35, 65] |
| bird not visible | 8 | 20 % |
| on the bird | 7 | 18 % |
| background | 5 | 12 % |

- Late frames (after t0+14) are mostly background or bird absent.
- The rater's "none" matches metadata "multi" in 111 of 111 frames (`fate.txt`).

### 3.5 Time to the first box

`bx_acq.py` → `acq.txt`.
- A subject box in frame 0 in 260 of 269 WAT-on bursts (96.7 %).
- The other 9: 4 got one at frames 8–20, 5 never did. They are 5 blue tits in foliage, 1 burst with no visible bird, 1 wagtail, and 2 short bursts.
- After an in-burst release and re-press: a subject box in the first frame of 74 of 75 segments.
- Frame 0 is pre-capture (~0.5 s before the full press), and the half-press came earlier. **The acquisition time itself is not in the files.**

## 4. Takeoffs: what the box does from t0 to t0+14

**Sample:** takeoff = yes, t0 ≥ 1, `af_on_bird_pre` = yes: 85 takeoffs, 15 runs, 1,158 rated frames. **Main measure:** the rater's `box_on_bird` (yes = 1; no or none = 0; unclear dropped).

Scripts:
- `bx_fate.py` → `fate.txt`, `fate_takeoffs.csv`;
- `v2/bx2_fate.py` → `v2/fate2.txt`;
- `v2/bx2_jumps.py` → `v2/jumps2.txt`;
- eye class of the first-loss frame: S3 census, all 58 takeoffs whose first-loss frame has a single box (`eye/labels_S3.csv`).

**Box on the bird, by frame after t0** (pooled frames, `fate.txt`) and **Kaplan–Meier "never lost since t0"** (`fate2.txt`):

| Frame after t0 (×33 ms) | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 8 | 10 | 12 | 14 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| On bird, all frames | 0.94 | 0.85 | 0.75 | 0.58 | 0.55 | 0.50 | 0.44 | 0.41 | 0.34 | 0.34 | 0.42 |
| KM, all (85) | 0.94 | 0.86 | 0.72 | 0.58 | 0.51 | 0.46 | 0.41 | 0.35 | 0.29 | 0.27 | 0.25 |
| KM, flights (43) | | 0.84 | 0.70 | 0.47 | | 0.33 | | | 0.07 | | 0.02 |
| KM, hops (40) | | 0.87 | 0.75 | 0.70 | | 0.62 | | | 0.55 | | 0.52 |

- **Median first loss:** frame 5 (~166 ms) overall; frame 3 (~100 ms) for flights. Hops don't reach 0.5.
- **Per takeoff:** mean share on the bird 51 % [38, 67] (run bootstrap), median 0.40. 22 takeoffs are at 1.0; 27 are at ≤ 0.2.

**Class at first loss** (S3 eye label where a single box was off the bird; `fate2.txt`):

| Class | All 85 | Flights 43 | Hops 40 | First-loss frame, median [IQR] | Later back on the bird (rater) |
|---|---|---|---|---|---|
| never lost in the window | 22 (26 % [13, 44]) | 1 | 21 | – | – |
| **box stays at the perch spot** | 28 (33 % [18, 45]) | 14 | 13 | 2.5 [2–3.2] | 5 / 28 |
| **box slides onto clutter next to the perch** | 17 (20 % [9, 32]) | 14 | 2 | 4 [2–8] | 2 / 17 |
| box trails just behind the bird | 9 (11 % [3, 21]) | 8 | 1 | 5 [3–7] | 3 / 9 |
| no subject box | 5 (6 %) | 2 | 3 | 1 | 1 / 5 |
| background | 3 (4 %) | 3 | 0 | 10 | 1 / 3 |
| unclear | 1 | 1 | 0 | 13 | 0 |

- **Three frames after the first loss** (S3): clutter 24, perch 16, background 5, no box 5, back on the bird 2, other 4.
- **On the bird at the last rated frame:** 6 of 63 lost takeoffs.

**Mechanism:**
- **Loss isn't a jump.** In t0−1…t0+14, 55 of 1,138 single-box pairs are jumps.
  - Rater before → after: on → on 42, off → on 6, off → off 4, on → off 2.
  - Only 2 of the 58 first-loss frames were reached by a jump; the box size ratio at the loss frame is 1.00 [0.98–1.00].
  - The bird leaves a box that doesn't follow; the box doesn't leap away (`jumps2.txt`).
- **"Left behind" is mostly not pixel-identical.** After a first loss at the perch, 30 % of single-box frames are pixel-identical to the previous one (clutter 48 %, trail 44 %, background 67 %), and af_field flags 20 % as frozen (`fate2.txt`).
  - The camera keeps re-positioning the box on the perch or foliage texture.
  - On the screen the frozen box was pixel-identical (F2). The difference is plausibly the screen's static background vs real texture that the tracker can hold; that is inference, not tested.
- **af_field `frozen` vs the rater** (single-box frames t0…t0+14): TP 110, FP 27, FN 340, i.e. precision 0.80, recall 0.24 (`fate.txt`). On the screen: 0.64 / 0.78. **In the field, `frozen` is a specific but insensitive loss flag.**
- **The box moves with the bird early:** it is > 0.5 box sizes from its t0−1 spot within t0…t0+14 in 69 of 85 takeoffs; at t0 itself in 29 (`fate.txt`).
- **Sensitivities** (`fate.txt`): with the 2 unclear takeoffs with a t0 added: share 0.51, S(14) 0.25. With all t0 ≥ 1 regardless of `af_on_bird_pre`: 0.48 / 0.24.

**Against the screen findings:**

| Screen (AF-FINDINGS) | Park |
|---|---|
| Box trails the bird by 24–50 ms (F1) | Lag can't be measured without ground truth. "Trail" is the loss mode in 11 % of takeoffs, and the box moves with the bird from t0 in a third of them |
| Box leaves the bird at 157–184 ms on fast takeoffs (F6), 275–335 ms on clean speed-1.0 takeoffs (F1) | Flights ~100 ms median, 93 % lost by 333 ms; hops keep it in half the takeoffs. Field flights lose the box sooner than the screen's fast takeoffs. t0 here is "visibly off the perch", which if anything starts later in the launch |
| Box freezes in 30–88 % of takeoffs, pixel-identical (F2) | The box stays at the perch in 33 %, and clutter takes it in 20 %. Mostly not pixel-identical |
| A frozen box almost never recovers (3/253) | 5 of 28 "perch" losses and 12 of 63 losses in all show a later on-bird frame, mostly single frames; 6 of 63 are on the bird at t0+14 |
| A head box keeps focus better (F7) | Perched body-box frames are > 1 DOF off slightly more often (§7). A lead |

## 5. Drivers of detection and box retention

`bx_drivers.py` → `drivers.txt`.
- **Perched units:** no-takeoff bursts plus pre-t0 phases (220 bursts, 19 runs).
- **Takeoff units:** the 85-takeoff fate sample.
- **Multivariable:** OLS with run-cluster bootstrap CIs; continuous covariates per 1 SD.
- **Every covariate is confounded with run and scene** (tone ≡ time block ≡ distance, FIELD-PARK1-ANALYSIS §7.1), so these are associations.
- About 70 covariate tests in this script (Bonferroni 0.0007).

**Perched: square-box share by estimated bird size and distance** (`drivers.txt`):

| Est. bird length (px) | ≤ 800 | 800–1,200 | 1,200–1,600 | 1,600–2,000 | 2,000–3,000 | > 3,000 |
|---|---|---|---|---|---|---|
| Bursts (runs) | 8 (5) | 23 (6) | 62 (12) | 66 (13) | 48 (8) | 7 (4) |
| Square share | 0.12 | 0.36 | 0.45 | 0.65 | 0.79 | 0.86 |

| Distance (m) | ≤ 8 | 8–12 | 12–16 | 16–25 | 25–40 | > 40 |
|---|---|---|---|---|---|---|
| Square share | 0.63 | 0.60 | 0.69 | 0.56 | 0.58 | 0.31 |

- **Within species the square share rises with bird size in all 5 species tested** (`extra.txt`): hooded crow r +0.56, wagtail +0.36, woodpecker +0.23, great tit +0.25, blue tit +0.08. The sign pattern is 5/5, two-sided p 0.06.
- Pooled OLS, log bird px: +0.11 [−0.05, +0.25] per SD.
- **Lead:** a bigger bird in frame gets more head/eye boxes.

**Perched, multivariable** (n = 214–218 bursts, 19 runs):

| Covariate | Square share | No-subject share | Flicker (/s) | Jumps (/s) |
|---|---|---|---|---|
| dense clutter (vs clear) | **−0.25 [−0.51, −0.00]** p 0.047 | +0.03 [−0.05, +0.13] | −0.58 [−2.0, +1.0] | −0.02 [−1.1, +1.2] |
| some clutter | −0.11 [−0.31, +0.10] | +0.02 | +0.59 | +0.66 |
| dark bird | −0.19 [−0.61, +0.17] | +0.04 | −1.40 [−4.2, +1.8] | −0.40 |
| pre-t0 (vs no takeoff) | −0.14 [−0.30, +0.01] | −0.05 | **+1.39 [+0.06, +2.71]** p 0.04 | +0.23 |
| log bird px | +0.11 [−0.05, +0.25] | −0.04 [−0.12, +0.01] | +0.07 | +0.64 [−0.29, +1.44] |
| log distance | +0.00 [−0.21, +0.22] | −0.06 [−0.20, +0.02] | +0.33 | +0.38 |
| log ISO | −0.04 [−0.12, +0.05] | +0.01 | −0.06 | −0.02 |
| 1.4× | +0.02 [−0.24, +0.43] | +0.05 [−0.05, +0.24] | −0.76 | −0.81 |
| Spot (vs FZ1) | −0.12 [−0.29, +0.09] | −0.00 [−0.10, +0.10] | +0.66 | −0.34 |
| TS (per 2 steps) | +0.01 [−0.09, +0.12] | −0.00 | −0.19 | +0.14 |

- **Univariate** (perched): no-subject share is 6.6 % on light birds vs 0.4 % on dark, and 7.8 % in foliage vs 2.3 % on the ground. This is the small-tits-in-leaves scene, not tone as such.
- **No perched covariate survives multiplicity.**

**Takeoffs: share of t0…t0+14 frames on the bird** (univariate, run bootstrap; `drivers.txt`):

| Group | Share on bird |
|---|---|
| fly (43) / hop (40) | **0.35 [0.26, 0.46] / 0.68 [0.49, 0.91]** |
| clutter clear (13) / some (54) / dense (18) | 0.75 [0.51, 0.93] / 0.51 [0.37, 0.70] / 0.30 [0.16, 0.52] |
| scene ground (13) / foliage (65) / branch (7) | 0.86 [0.68, 0.97] / 0.43 [0.30, 0.58] / 0.54 [0.33, 0.80] |
| tone dark (15) / light (64) / bw (6) | 0.92 [0.80, 0.99] / 0.42 [0.29, 0.57] / 0.44 [0.37, 0.52] |
| distance ≤ 8 / 8–12 / 12–20 / > 20 m | 0.38 / 0.55 / 0.38 / 0.72 |
| 1.4× (18) / bare (67) | 0.38 [0.23, 1.00] / 0.54 [0.40, 0.69] |
| Spot (60) / FZ1 (25) | 0.47 [0.32, 0.63] / 0.60 [0.40, 0.78] |

**Multivariable** (OLS, 85 takeoffs, 15 runs), full model:

| Covariate | Coefficient [95 % CI] | p |
|---|---|---|
| **fly** | **−0.29 [−0.50, −0.11]** | < 0.001 (the only one surviving Bonferroni) |
| dense clutter | −0.27 [−0.51, −0.01] | 0.04 |
| dark | +0.24 [−0.60, +0.62] | |
| log distance | +0.10 [−0.07, +0.54] | |
| 1.4× | −0.16 [−0.55, +0.14] | |
| Spot | +0.01 [−0.19, +0.22] | |
| log ISO | −0.04 [−0.16, +0.09] | |
| TS | −0.06 [−0.19, +0.13] | |

- "Lost within the window" gives the same picture: fly +0.45 [+0.20, +0.78].
- **Dark birds keep the box (0.92)**, but they are mostly hooded crows hopping on lawns at 16–64 m, where the bird moves few pixels per frame. With takeoff type and distance in the model, nothing is left (+0.24, CI −0.60 to +0.62).
- **Reading:**
  - **Takeoff type is the one robust driver** (flight vs hop), as on the screen (F6).
  - **Dense clutter is a lead.** It lowers the square share on perched birds and the retention at takeoff, at p ≈ 0.04 in both, among ~70 tests.

## 6. TS −2 vs TS +2 at A/D +2

**Part A: the pre-declared secondary box endpoint** (FIELD-PARK1-ANALYSIS §4.1 item 6).
- **Sample:** takeoff = yes, `af_on_bird_pre` = yes, the session's first two takeoffs dropped (B1; B2 has t0 = 0 and was out anyway), ≥ 5 rated frames. 35 TS −2 takeoffs (7 runs) vs 24 TS +2 takeoffs (4 runs).
- **Outcome:** share of t0…t0+14 frames with the box on the bird.
- **Test:** unpaired two-sided permutation over takeoffs.
- **Sources:** `bx_ts.py` → `ts.txt`; `v2/bx2_ts.py` → `v2/ts2.txt`.

| Variant | n (TS −2 / +2) | TS −2 | TS +2 | +2 − (−2) [95 % CI, takeoffs] | Takeoff perm. p | Run-level exact p |
|---|---|---|---|---|---|---|
| **Pre-declared** | 35 / 24 | 0.60 | 0.42 | **−0.18 [−0.37, +0.01]** | **0.082** | 0.42 (run means: 0.53) |
| stratified by time block | | | | | 0.10 | |
| stratified by extender | | | | | 0.14 | |
| fly only | 14 / 11 | 0.41 | 0.31 | −0.09 [−0.31, +0.14] | 0.45 | 0.56 |
| hop only | 19 / 13 | 0.76 | 0.50 | −0.26 [−0.55, +0.03] | 0.08 | 0.46 |
| distance 6–25 m | 27 / 20 | 0.54 | 0.30 | −0.24 [−0.43, −0.05] | 0.026 | 0.20 |
| clutter some/dense | 29 / 23 | 0.52 | 0.39 | −0.13 [−0.33, +0.08] | 0.20 | 0.52 |
| bare lens only | 30 / 11 | 0.58 | 0.59 | **+0.01 [−0.26, +0.27]** | 0.94 | 0.94 |
| **without run 4** | 35 / 10 | 0.60 | 0.66 | **+0.06 [−0.21, +0.30]** | 0.69 | 0.78 |
| 6–25 m without run 4 | 27 / 6 | | | −0.11 | 0.50 | 0.57 |
| clutter some/dense without run 4 | 29 / 9 | | | +0.09 | 0.55 | 0.60 |
| type-balanced (mean of fly and hop) | | 0.59 | 0.41 | −0.18 | | |

**Confounds** (`ts2.txt`):
- **Run 4** (TS +2, 14:13–14:20, mostly 1.4× at 700 mm f/10, Spot, great tits in a chestnut tree, 14 takeoffs at share 0.25) is the only TS +2 run with the extender.
  - Leave-one-run-out: dropping any other run leaves −0.14 to −0.29; dropping run 4 gives +0.06.
  - Within the 1.4× stratum −0.41 (13 vs 5); within bare lens +0.01 (11 vs 30).
- **By time block:**

  | Block | TS −2 | TS +2 |
  |---|---|---|
  | 1 | 0.48 | 0.25 (run 4) |
  | 2 | 0.53 | 0.41 |
  | 3 | 0.54 | 0.53 (n = 1) |
  | 4 | 0.94 | 0.98 |

  TS −2 is ahead only in blocks 1–2, and block 1 is run 4.
- **Arms differ** (`ts.txt`):

  | Arm | 1.4× | Spot | Median distance | Clear clutter |
  |---|---|---|---|---|
  | TS +2 | 54 % | 96 % | 15.3 m | 4 % |
  | TS −2 | 14 % | 60 % | 10.2 m | 17 % |

- **Power:** takeoff-level MDE 0.28 (2.8 × SE). Run-level: TS −2 run means 0.67 (SD 0.30, 7 runs), TS +2 0.54 (SD 0.32, 4 runs), MDE 0.54.

**Where the box goes when it loses the bird, by TS** (`ts2.txt`; S3 classes):

| Class | TS −2 (35) | TS +2 (24) | Difference, takeoff perm. p | Run-level p |
|---|---|---|---|---|
| never lost | 37 % | 21 % | −0.16, p 0.25 | 0.42 |
| stays at the perch | 31 % | 29 % | −0.02, p 1.0 | 0.90 |
| clutter next to the perch | 11 % | 21 % | +0.09, p 0.46 | 0.31 |
| clutter + background | 17 % | 25 % | +0.08, p 0.51 | |
| trails | 9 % | 8 % | 0.00 | |
| no subject box | 3 % | 17 % | | |

**Perched birds in clutter** (`bx_ts.py` Part C; burst-phases, run-level exact permutation):

| Clutter | Metric | TS −2 | TS +2 | TS +2 − (−2) | Run-level p |
|---|---|---|---|---|---|
| Some or dense | jumps (/s) | 0.70 | 1.03 | +0.33 [−1.06, +1.96] | 0.70 |
| | no-subject share | 0.066 | 0.039 | −0.026 [−0.127, +0.053] | |
| | head share | 0.56 | 0.61 | +0.05 [−0.29, +0.37] | |
| Dense only | flicker (/s) | 2.38 | 0.15 | −2.2 | 0.029 (burst perm. within clutter × tone p 0.001) |

- **The dense-clutter flicker difference is one test of ~20 in Part C.** 17 of the 23 TS −2 flips are run 11, and the TS +2 dense bursts are mostly body boxes (square share 0.11–0.33), so there is little to flip (`ts2.txt`). **Not a TS effect.**

**TS verdict:**
- **Not established.** The pre-declared test is p 0.082. The size is carried by one run, which differs in lens, area and scene. Excluding that run, or restricting to the bare lens, gives zero.
- **The data exclude neither no effect nor a TS −2 advantage of up to ~30 points.**
- **Does TS −2 keep the box off real clutter better?** No sign at takeoff (clutter destination 17 % vs 25 %, p 0.51), and none on perched birds. It's untested at a useful power, because settings came in runs.
- **For comparison,** the lens report finds TS −2 = +2 on clutter excursions (FIELD-PARK1-LENS §8).

**A/D 0 vs +2 at TS −2** (`v2/bx2_ad.py` → `v2/ad2.txt`, descriptive only). A/D 0 is one run (run 12, woodpeckers on pines), so A/D ≡ species ≡ scene.

| | A/D 0 | A/D +2 |
|---|---|---|
| Perched: subject box | 99 % | 95 % |
| Perched: square share | 0.67 | 0.58 |
| Perched: flicker (/s) | 1.9 | 2.1 |
| Takeoffs: share on bird | 0.44 (5 takeoffs) | 0.58 (38) |

No test is possible.

## 7. Box state vs lens

This section complements FIELD-PARK1-LENS.md (lens hunting, excursions, what the lens goes to). Lens = tag 0x4058 at integer lag 2; DOF = 2Nc s²/f², c = 0.03 mm. Sources: `bx_focus.py` → `focus.txt`; `v2/bx2_focus.py` → `v2/focus2.txt`.

**Perched** (125 bursts; the reference is the burst's median lens distance over small square boxes ≤ 350 px, so the square-box row is a floor):

| Box state | Frames (bursts) | Median \|lens − ref\| (DOF) | > 0.5 DOF | > 1 DOF |
|---|---|---|---|---|
| square ≤ 350 px | 1,830 (125) | 0.12 [0.10, 0.15] | 15 % [10, 20] | 6 % [4, 9] |
| square > 350 px | 125 (33) | 0.13 | 14 % | 2 % [0, 8] |
| body | 559 (72) | 0.17 [0.14, 0.22] | 19 % [12, 28] | 7 % [3, 13] |
| no subject | 22 (6) | 0.17 | 23 % | 9 % [0, 38] |

- **Paired within the 72 bursts with both, share > 1 DOF:** body 11.7 % vs square 4.8 %, difference +6.9 points [+0.1, +15.7] (run bootstrap, `focus2.txt`). **Lead:** a body box goes with the lens being off the bird distance a little more often (cf. F7 on the screen).
- Lens steps at head ↔ body flips (0.18 DOF mean) and at jumps (0.19) are close to steady frames (0.15) (`focus.txt`). This agrees with the lens report's "box class changes don't move the lens".

**Takeoffs** (lens relative to the perch distance, the median at t0−3…t0−1; `focus.txt`, `focus2.txt`):

| Box state, t0…t0+14 | Frames (takeoffs) | Median \|Δ\| (DOF) | > 1 DOF | Median signed (+ = behind) | Share nearer |
|---|---|---|---|---|---|
| box on the bird (rater) | 562 (79) | 0.32 | 13 % [7, 20] | +0.02 | 47 % |
| box off the bird, single box | 386 (56) | 0.75 | 42 % [30, 55] | | |
| … after loss, box at the perch | 229 (26) | 0.63 | 33 % | +0.08 | 41 % |
| … box on clutter next to the perch | 107 (15) | 1.94 | 63 % | **+1.39** | 30 % |
| … box trailing the bird | 66 (9) | 2.52 | 64 % | −0.02 | 49 % |
| no subject box | 88 (15) | 0.20 | 27 % [9, 51] | | |

**Reading:**
- The lens follows the box.
- With the box at the perch, the lens stays near the perch distance (the bird flies out of focus).
- With the box on clutter, the lens goes to the clutter, mostly behind the perch here.
- With the box trailing, it swings widely both ways.
- Box off the bird therefore means focus off the bird. How far depends on what the box landed on, not on a lens search.

**S1 perched eye-labelled frames with a lens value** (`focus.txt`): eye 14 frames, median |dev| 0.07 DOF; head 8, 0.40; whole-body box 14, 0.18. Too few for more.

## 8. Guide-derived checks (CANON-AF-GUIDE-NOTES.md)

### (a) Spot vs Flexible Zone 1: first acquisition on dark or low-texture birds (WAT on)

Sources: `bx_acq.py` → `acq.txt`; `v2/bx2_acq.py` → `v2/acq2.txt`.

| Area | Tone | Bursts (runs) | No subject box at frame 0 | 95 % upper bound | Median distance |
|---|---|---|---|---|---|
| Spot | dark | 27 (5) | 0 | 11 % | 53 m |
| FZ1 | dark | 34 (10) | 0 | 8 % | 27 m |
| Spot | light | 87 (7) | 4 | 10 % | 9 m |
| FZ1 | light | 56 (7) | 2 | 11 % | 10 m |
| Spot | all | 131 | 4 | 7 % | |
| FZ1 | all | 138 | 5 | 7 % | |

- **Any no-subject frame in frames 0–4:** Spot 6.1 % vs FZ1 5.8 %.
  - Within the 7 runs holding both areas: +6.2 points [−3.6, +18.3], within-run permutation p 1.0.
  - Dark birds 0 % in both areas.
- **Perched no-subject share:** dark 1.8 % [0, 6.5] vs light 6.8 % [2.3, 12.8]. Dark birds kept a subject box more often, not less.
- **Re-acquisition after a no-subject stretch:**
  - only 17 of 63 no-subject stretches end in a subject box within the segment (median 1–3 frames);
  - 11 of the 17 are Spot on light birds;
  - no run holds enough of both areas for a contrast.

**Reading:**
- **No sign that Spot acquires dark birds worse:** 0 failures in 27 Spot and 34 FZ1 dark bursts.
- **But this test is weak by design.** Acquisition happened at the half-press before the first saved frame, so only "had a subject by frame 0" is observable, not how long it took.
- Dark Spot bursts were far crows (53 m) and FZ1 dark bursts were at 27 m, so area ≡ distance here.
- **A real test** needs bursts that start before the half-press (e.g. a short burst taken on first framing) or a record of the half-press moment.
- **Lens side:** FIELD-PARK1-LENS §0 has a lead that FZ1 bursts start off focus more often (within runs p 0.075).

### (b) The "nearest subject" reading of the jay burst

Sources: `v2/bx2_jay.py` → `v2/jay2.txt`, `v2/img/jay_B190_zone.jpg`, `v2/img/jay_R52_1176_1to1.jpg`; strip F (§9).

B190 = 101EOSR5/R52_1170–1182: WAT off, Flexible Zone AF 1, TS −2 / A/D +2, ISO 3,200.

**Metadata:**
- R52_1170–1180 carry a single non-square (body) box on the jay, at x 3800–4468, y 2238–2848.
  - It settles and is pixel-identical from R52_1175 to R52_1180; af_field flags R52_1177–1180 frozen.
- R52_1181–1182 have no subject box. They list the zone's 35 points (zone x 3502–4882, y 2358–3298), with one in-focus point each:
  - R52_1181: x 3702–3882, y 2934–3106, below the jay on out-of-focus background;
  - R52_1182: x 3502–3682, y 2358–2530, at the zone's top-left corner beside the thin mossy branch.
- **Lens (lag 2)** over R52_1170–1180: 24.0–25.6 m, steady (DOF about 1.0–1.1 m). After the user reframed (B191, eye box), the lens settled at 32–33 m with the head sharp (FIELD-PARK1-ANALYSIS §7.5).

**Image:**
- At 1:1 (R52_1176) the jay is heavily blurred. A thin mossy branch in front is sharp; it crosses the zone and touches only the top-left corner of the body box.
- A second, thicker mossy branch crosses the lower right of the zone, also sharp.
- So the zone held the whole jay and two textured branches about 7–8 m nearer (≈ 4 DOF at the jay's distance). The lens sat on the branches for the whole burst while the detection box stayed on the jay.

**Reading:**
- **Consistent with the guide's rule** (Flexible Zone focuses on the nearest subject with detail in the zone): one burst.
- **Two readings can't be told apart:**
  - "nearest detail in the zone";
  - "nearest detail in the box" (the branch touches the box corner).
  - The maker notes don't record which zone points drove focus in frames with a subject box.
- **The in-focus points of the two no-subject frames don't sit on the sharp branch**, so they don't help.
- **With WAT on there is no near bias:**
  - at takeoff, when the box goes to clutter, the lens goes mostly behind (30 % nearer, §7);
  - perched lens excursions are 42 % [26, 59] nearer, with no FZ1 bias within runs (FIELD-PARK1-LENS §9).
- **So "Zone takes the nearest subject" is a WAT-off, one-case observation.** It isn't a pattern in this data.

### (c) Switching tracked subjects

- `SubjectSwitching` = "On Subject" in all 7,389 files (`v2/bx2_verify.py` → `v2/verify.txt`, from `field/park1/frames.csv`).
  - exiftool's values are 0 Initial Priority, 1 On Subject, 2 Switch Subject, so this is the middle setting.
  - Also constant: Initial AF point in Servo = Auto, Case Manual, Animals, eye Auto, Action Priority Off.
- **What the box data can say:** under this one setting, switching to another bird was rare.
  - 3 of 82 perched jumps went to another bird (4 % [1, 10]), all in crow/rook groups.
  - 0 of 58 takeoff first losses went to another bird.
  - 42 of 45 in-flight jumps stayed on the bird.
- **What it can't say:**
  - whether "Initial Priority" would have prevented those 3, or "Switch Subject" would have moved the box to a nearer or larger bird: no contrast exists;
  - whether scenes with several birds were common enough to test it (only a few crow/rook/pigeon groups).
- **The setting governs switching between detected subjects.** The failures seen here are losing the subject to non-subject texture (perch, clutter) and dropping it (no box). A subject-switching setting isn't documented to control either, so it is **not expected to be the lever for the takeoff losses.** That is inference, untested.

## 9. Illustrative crop strips

**Rule:** `v2/strips/RULE.md`, written before generation: a seeded random draw per class. Script: `v2/bx2_strips.py -j 8` → `v2/strips/strip_*.jpg`, list in `v2/strips/strips.txt`.

**Layout:** each panel shows a fixed wide crop on top and a 1:1 crop of the frame's box below. The label gives the file, the frame relative to t0, and the rater's box-on-bird call. Red = subject box, orange = in-focus points without a subject, yellow dashed = reference box.

| Strip | Burst, files | Setting, scene | What it shows |
|---|---|---|---|
| A | B212, 101EOSR5/R52_1522–1533 | TS −2 / A/D 0, FZ1, woodpecker on a pine, 12.8 m | Perched: the box alternates between the tall body box and the eye box (1:1: eye inside) and drops for one frame (R52_1531). Flicker on a still bird |
| B | B224, 101EOSR5/R52_1744–1755 | TS −2 / A/D 0, Spot, woodpecker on a trunk, 18 m | Flight: the box follows through t0+2 (1:1 on the bird). At t0+3 a large box stays on the trunk as the bird exits right ("perch" class). At t0+4 it moves to the right edge where the bird left (rater: on the bird at t0+4, off from t0+5); from t0+5 it sits on out-of-focus background |
| C | B213, 101EOSR5/R52_1539–1550 | TS −2 / A/D 0, FZ1, woodpecker in pines, 12.7 m | Flight: the body box follows the wing-flapping bird to t0+7. From t0+8 it stays on pine needles where the bird was ("clutter next to the perch") |
| D | B277, 101EOSR5/R52_3331–3342 | TS +2 / A/D +2, Spot, hooded crow, 63.5 m | A far crow rising (rater: hop): the box follows through t0+9 (the bird moves few pixels per frame). This is why far dark birds keep the box |
| E | B144, 100EOSR5/R52_9998 → 101EOSR5/R52_0010 | TS 0 / A/D +2, Spot, blue tit in dense foliage, 7.4 m | The eye box for 3 frames, then no subject: the orange in-focus points spread over the leaves while the tit is still there |
| F | B190, 101EOSR5/R52_1170–1182 | TS −2 / A/D +2, **WAT off**, FZ1, jay, ~32 m | Body box fixed on the blurred jay; the branch in front is sharp; the last two frames show only zone in-focus points (§8b). The zone overlay is `v2/img/jay_B190_zone.jpg` |

Three of the random draws fell in the woodpecker run (run 12, A/D 0). These are illustrations; no number rests on them.

## 10. Practical reading

1. **Detection of perched birds is not the problem.**
   - The camera had a subject box in 95–99 % of perched frames and at the first saved frame of 97 % of bursts, dark birds included.
   - Where it fails, it is a small bird inside foliage, and the camera then focuses on leaves next to it.
2. **Don't read the small square box as "eye found".** In the field it is on the eye in about half the frames and on the head in another quarter; the rest are body parts or just beside the bird. A body box is the whole bird in about 3 of 4 frames.
3. **At takeoff the box, not the lens, loses the bird, and fast.**
   - For a flight from a perch, count on the box being gone within about 100 ms (median) and almost surely by 330 ms.
   - Usually it stays at the perch or slides onto the leaves next to it, and the lens goes with it.
   - It rarely comes back within the 0.5 s window.
   - Hops, and far birds that move few pixels per frame, keep the box.
   - This is the screen's failure mode (box lags, then stops following), only sooner.
4. **Pre-capture is what saves these shots.** The launch frames t0…t0+2 still have the box on the bird in 75–94 % of takeoffs.
5. **Settings:**
   - This session can't say whether TS −2 or +2 keeps the box better.
   - The raw difference favoured TS −2, but it comes from one TS +2 run shot with the 1.4× in a chestnut tree.
   - Subject switching and A/D were constant or in a single run.
6. **What might help** (leads, untested as interventions):
   - a larger bird in frame (more eye boxes);
   - clearer surroundings (dense clutter lowers head boxes and retention);
   - WAT on rather than off with Flexible Zone near branches (the jay).
7. **For the next field session:**
   - switch TS per takeoff with C1/C2 on the bare lens in the same scene;
   - optionally Case Special vs Case Manual in bushes (CANON-AF-GUIDE-NOTES);
   - for check (a), start some bursts before the half-press;
   - rater `box_on_bird` stays the cheapest robust endpoint.

## 11. Findings vs leads

**Findings** (descriptive; CIs are run-cluster bootstrap):
- **F-B1:** a subject box in 95 % [91, 99] of no-takeoff frames and 99 % [97, 100] of pre-takeoff frames; at frame 0 in 260/269 bursts.
- **F-B2:** the square box is on the eye or head in 70 % (28/40) of perched frames. Perched "jumps" stay on the same bird in 91 % [83, 96].
- **F-B3:** after takeoff the box leaves the bird fast. KM S(3) 0.58, S(5) 0.46, S(14) 0.25; flights median ~100 ms, S(10) 0.07.
- **F-B4:** first loss is the box staying at the perch (33 %) or sliding to adjacent clutter (20 %), rarely a jump (2/58). It is mostly not pixel-identical. Recovery is rare (6/63 on the bird at t0+14).
- **F-B5:** takeoff type dominates retention: flights 0.35 vs hops 0.68; OLS −0.29 [−0.50, −0.11].
- **F-B6:** the lens follows the box. With the box off the bird, the lens is > 1 DOF from the perch distance in 42 % [30, 55] of frames, against 13 % [7, 20] with it on the bird.
- **F-B7:** head ↔ body flicker is 1.7 /s perched and 4.1 /s in flight, the same behaviour as on the screen (0–2.3 / 5.7–8.4 /s).

**Leads (exploratory, confounded, or p ≈ 0.03–0.08 among many tests):**
- **L-B1:** TS −2 keeps the box on the bird better (−0.18, p 0.082). Carried by one run; zero without it. **Not supported as it stands.**
- **L-B2:** dense clutter lowers the perched square share (−0.25) and takeoff retention (−0.27), p ≈ 0.04 each.
- **L-B3:** a larger bird in frame gives more head/eye boxes (within species 5/5 positive).
- **L-B4:** perched phases of takeoff bursts have more flicker (+1.3 /s) and fewer square boxes (−22 points) than no-takeoff bursts in the same runs.
- **L-B5:** body-box frames are > 1 DOF off slightly more often than head-box frames (+6.9 points [+0.1, +15.7]).
- **L-B6:** the jay: Flexible Zone with WAT off focused the nearest textured branch in the zone (one burst).

**Not supported / no evidence:**
- Spot acquiring dark birds worse than FZ1 (0 failures in either).
- Dark birds losing the box more (they kept it more, via distance and hops).
- A TS effect on perched box behaviour in clutter.
- Box jumps to other birds or objects being a common loss mode.

## 12. Open issues for the validator

1. **Eye labels S1–S4** were made by one analyst, blind to setting but not to hypotheses. 24 of 260 panels were re-checked. Two gaps:
   - a blind second rater on S3 (the takeoff loss classes);
   - the near_clutter / trail boundary.
2. **`box_on_bird` reliability** rests on κ 0.96 over 25 frames in 3 bursts (FIELD-PARK1-ANALYSIS §4.1). A larger inter-rater check on post-t0 frames would firm up every takeoff number.
3. **t0 is the rater's first visibly-off-perch frame** (±1 frame in calibration). The ms conversions assume 33.3 ms per frame.
4. **The fate sample is conditioned on `af_on_bird_pre` = yes** (85 of 101). The sensitivities with all t0 ≥ 1 are in `fate.txt`.
5. **The estimated bird size in px** uses field-guide lengths and the uncalibrated RF100-500 distance tag.
6. **The TS run structure** (7 vs 4 runs, one of them with the extender) limits any TS verdict. Check `ts2.txt` leave-one-run-out before quoting any TS number.
7. **`bx_extra.py` was edited by one display line**; the other scripts are unchanged. `bx_eye_sheets.py` must not be re-run.
8. **The lens distance at B190's two no-subject frames is unknown** (lag 2 runs past the burst end).

## 13. Files and commands

Working folder `$MAGPIE_RAWS/park1-work/box/`; repo copy `<repo>/analysis-scripts/park1-box/` (same files; 46 MB).

| Script (run from `box/` or `box/v2/`) | Output | Section |
|---|---|---|
| `bx_load.py`, `bx_metrics.py` (shared: `bx_stats.py`) | `frames_box.pkl`, `frames_box2.pkl`, `bursts_box.csv`, `phase_metrics.csv` | all |
| `bx_inv.py > inv.txt` | `inv.txt` | §2 |
| `bx_detect.py > detect.txt` | `detect.txt` | §3 |
| `bx_acq.py > acq.txt`; `v2/bx2_acq.py > acq2.txt` | `acq.txt`, `v2/acq2.txt` | §3.5, §8a |
| `bx_fate.py > fate.txt`; `v2/bx2_fate.py > fate2.txt`; `v2/bx2_jumps.py > jumps2.txt` | `fate.txt`, `fate_takeoffs.csv`, `fate_frames.pkl`, `v2/fate2.txt`, `v2/jumps2.txt` | §4 |
| `bx_drivers.py > drivers.txt` | `drivers.txt` | §3.1, §5 |
| `bx_ts.py > ts.txt`; `v2/bx2_ts.py > ts2.txt`; `v2/bx2_ad.py > ad2.txt` | `ts.txt`, `v2/ts2.txt`, `v2/ad2.txt` | §6 |
| `bx_focus.py > focus.txt`; `v2/bx2_focus.py > focus2.txt` | `focus.txt`, `v2/focus2.txt` | §7 |
| `bx_extra.py > extra.txt` | `extra.txt` (eye-label summaries, pre-t0 profile, within-species size) | §3.2–3.4, §4, §5 |
| `bx_screen_flicker.py > screen_flicker.txt` | `screen_flicker.txt` | §3.1 |
| `bx_eye_sheets.py` (**do not re-run**) | `eye/S1..S4_*.jpg`, `eye/key_S*.csv`; labels `eye/labels_S*.csv`; rule `eye/PLAN.md` | §3.2–3.4, §4 |
| `v2/bx2_jay.py > jay2.txt` | `v2/jay2.txt`, `v2/img/jay_B190_zone.jpg`, `v2/img/jay_R52_1176_1to1.jpg` | §8b |
| `v2/bx2_strips.py -j 8 > strips/strips.txt` | `v2/strips/strip_{A..F}_B*.jpg`, rule `v2/strips/RULE.md` | §9 |
| `v2/bx2_verify.py > verify.txt` | `v2/verify.txt` | §1 |
| `rerun_all.sh` | re-runs the bx_ chain; `old_run/` holds the first analyst's outputs for the diff | §1 |

**Inputs, read only:**
- `field/park1/frames.csv` and `cache.json`;
- `analysis-scripts/park1/load.py`, `phaseA/bursts_ge10.csv`, `phaseA2/species.csv`;
- `park1-work/park/blind_key*.csv`;
- `park1-work/park_blind/ratings_{bursts,frames}_R{1..4}.csv`;
- raws in `$MAGPIE_RAWS/park1/`.
