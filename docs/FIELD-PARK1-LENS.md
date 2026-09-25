# Field test 1 (park, 2026-09-24): lens / focus behaviour

## STATUS: complete, not yet validated (2026-09-24)

- All analyses, the sensitivity reruns (§7.1, §8.1) and the illustrative bursts (§13) are done. No independent validation yet.
- **Working folder:** $R52_RAWS/park1-work/lens/` (`OUT` in `lens_load.py`). It replaced the session scratchpad `<scratch>/1da3a827…/scratchpad/`; older notes that name that path mean this folder. The repo copy is `analysis-scripts/park1-lens/` (§14).
- **Rebuild check.** `lens_load.py`, `lens_metrics.py` and `lens_speed.py` were rerun from the new folder, followed by every other deterministic script. The outputs are byte-identical to the frozen checkpoint $R52_RAWS/checkpoints/2026-09-24-pause/scratchpad/lens/`): `phases.csv`, `episodes.csv`, `moves.csv`, `speed.txt`, `speed.png`, `events.csv`, `start_phases.csv`, `phase_windows.csv`, `drivers.csv`, `inv_bursts.csv`, `bursts_all.csv`, `eyecheck_eval.csv` and `sweep_labels.csv`. `frames_lens.pkl` is frame-equal.
  - `start.txt`, `events.txt`, `confound.txt`, `scaling.txt`, `eyecheck_eval.txt`, `drivers.txt`, `sweep.txt` and `ts_dir.txt` are identical too.
  - `inv.txt`, `sets.txt` and `phases.txt` differ only because the checkpoint copies also hold stderr warnings.
  - Not rerun: the scripts that draw samples, images or hand labels (`lens_eyecheck.py`, `lens_eyecheck_labels.py`, `lens_sweepcheck.py`, `lens_short.py`, `lens_jay.py`). Their outputs are the checkpoint's.
  - **No number changed.**
- **Final pass.** Every number was re-checked against its output file. The corrected numbers and wordings are listed in §14.1.

## 0. Summary

**Findings** (descriptive; tested where stated):
- **On a perched bird the lens is mostly steady.** In non-takeoff bursts the median SD is 0.21 DOF.
  - 6 % of frames [3, 9] sit ≥ 1 DOF from the burst's median lens position, and 14 % [9, 19] sit ≥ 0.5 DOF from it.
  - These frames are concentrated: 33 of 124 bursts hold any, and 10 bursts hold 61 % of them.
  - Offsets are measured from each burst's own median. Where that median itself rests off the head, as in B126 (§13), the miss is not counted, so these shares are a floor.
- **About three quarters of the ≥ 1 DOF excursions are the lens leaving the bird.**
  - Blinded eye check on 1:1 crops: 0.75 [0.59, 0.90] "away", 0.08 "same", 0.04 "the median was off the bird", 0.13 can't judge.
  - Where something is sharp instead, it is clutter at another distance: in front 9, behind 9.
  - Among the 12 largest perched excursions (≥ 3 DOF), there are **0 search sweeps**. On the full frame, 11 of them land on the ground, grass or path in front of or behind the bird, and one (the robin, B0) on a leaf in front.
- **Burst starts.** 15 % [7, 23] of non-takeoff bursts start ≥ 1 DOF off, in frame 0.
  - The lens tag shows it was already off 2 frames before the first saved image.
  - 16 of the 19 converge, within a median of about 5–6 frames (0.2 s); 3 never do within the burst.
  - The share of frames ≥ 1 DOF off falls from 15 % at frame 0 to 1–7 % from frame 8 on. Frame 0 minus frames 6–12 = +0.11 [+0.05, +0.17].
- **Box class changes (head ↔ body) don't move the lens**: event minus control −0.01 [−0.14, +0.10] DOF.
- **The lens is not speed-limited on perched birds.**
  - It can move 4–11 DOF in one frame (up to 0.47 dioptre/s after a takeoff, 0.35 in perched-only bursts).
  - Yet large moves are spread over 3–4 frames at a median of 0.08–0.12 dioptre/s.
- **Just before takeoff the lens is no less steady than on perched-only birds.** This was compared at the same position and window length.
  - Share ≥ 1 DOF: 0.013 vs 0.035, difference −0.022 [−0.043, +0.006].
  - No change in step size in the last 0.1 s: difference-in-differences +0.001 [−0.059, +0.042].
  - **After takeoff** the lens leaves the perch distance: ≥ 1 DOF in 29 % of frames t0…t0+14, against 14 % in pseudo-takeoff windows (+0.15 [+0.07, +0.24]). It mostly goes where the box goes.
- **TS −2 vs +2 (A/D +2) shows no difference on excursions**, stratified by clutter (coordinator item a).
  - Excursion rate +0.06 /s [−0.47, +0.56], exact run permutation p = 0.84, MDE 0.73 /s.
  - Box-held (clutter) excursions +0.02 /s [−0.32, +0.32], p = 0.91.
  - Episode duration +0.7 frames, p = 0.31.
  - Only an effect of about a doubling could have been seen.

**Leads, not findings:**
- **Ground scenes** (lawn, gravel path) carry most of the excursions. Share of frames off: +0.08 [+0.05, +0.10]. But only 5 runs hold both ground and other scenes (within-run permutation p = 0.21), so this is a between-scene contrast.
  - Adding the takeoff bursts' pre phases gives 8 informative runs and p = 0.004 (Holm 0.04). That gain comes from pairing perched-only ground bursts with pre phases in foliage: within run × phase type, p = 0.17 (§7.1). It stays a lead.
- **Flexible Zone AF 1 vs Spot**, with WAT on:
  - more off-focus burst starts: within runs holding both, −0.14, p = 0.075; median |offset| −0.15, p = 0.007;
  - more off frames: −0.07 [−0.12, −0.03], within-run p = 0.13, and p = 0.04 within run × scene.
  - Confounded with the wagtail-on-lawn runs. With the pre phases added, p = 0.035, and 0.13 within run × phase type (§7.1).
- **Brighter frames had more excursions,** not fewer (MeasuredEV ρ +0.30). Most of that is the bright open ground scenes. Nothing points to low light.
- **Excursion size in mm grows about as distance²** (slope 2.1–2.3), so it is roughly constant in DOF units. Stopping down would shrink an excursion in DOF units only if its size in mm doesn't depend on the aperture. The aperture was wide open in all but 2 bursts, so this is untested.
- **Box jumps** are followed by larger lens moves: share ≥ 1 DOF +0.13 [+0.00, +0.34] over control, 20 bursts.

**Sensitivity:** dropping the two WAT-off jay bursts, or adding the 84 pre-takeoff phases, changes no conclusion (§7.1, §8.1).

**Not supported:**
- Dark birds do not show more excursions: −0.05 [−0.13, +0.03].
- The raters' clutter label does not predict excursions: dense vs clear +0.03 [−0.10, +0.18].
- There is no preference for foreground over background: near share 0.42 [0.26, 0.59]. Flexible Zone AF 1 (FZ1) is not biased to the near side within runs (p 0.68–0.88), so this doesn't support the guide's "nearest subject" reading of item b.

## 1. Sets and inventory

### 1.1 Definitions

`lens_load.py`, `lens_jay.py`.

- **Unit:** bursts separated by > 1 s gaps, labelled `B` (load.py), as in the phase A analysis. WAT-off bursts are excluded, except the two jay bursts.
- **Takeoff labels:** the blind stage-1 ratings of each burst's main rater (R1 orders 1–62, R2 63–124, R3 125–185, R4 186–238). They are read from `park_blind/` and mapped with `park/blind_key.csv`.
  - `blind_key_frames.csv` frame = load.py `j` in 6,477 of 6,477 frames.

| Set | Rule | Bursts |
|---|---|---|
| **NT** | takeoff = no, bird_judgeable = yes | 124 |
| **TO** | takeoff = yes, in_air_at_start = 0, t0 given. Phases: **pre** = frames j < t0, **post** = j ≥ t0 | 91 |
| TOair | takeoff = yes, bird already airborne at frame 0 | 10 |
| UNC | takeoff = unclear | 8 |
| NTnj | takeoff = no, bird not judgeable | 5 |
| **SHORT** | < 10 frames (never rated) | 31 |
| **JAY** | B190 (101EOSR5/R52_1170–1182) and B191 (R52_1183–1220): WAT off, re-admitted by the user. Not in the blind set. I labelled both by eye, unblinded: jay perched throughout, no takeoff, foliage, some clutter. They are pooled with NT as perched bursts and flagged | 2 |

**Lens trace**
- Tag 0x4058 two stills later, inside a gap-free segment (integer lag 2).
- DOF = 2Nc s²/f², with c = 0.03 mm. The 1:1 pixel DOF is about 1/3 of that, so a head visibly softens at about 0.5 DOF.
- **Offset o** = (lens − reference) / DOF. The reference is the phase median; for post it is the pre-takeoff median.
- **Sign:** + means the lens is farther than the bird (behind), − means nearer (in front).

### 1.2 Inventory

`lens_inv.py` → `inv.txt`. Medians [IQR] over bursts.

| Set | Bursts | Runs | Frames | Frames/burst | Distance (m) | DOF (mm) | 1.4× bursts | ISO | MeasuredEV | Head / body / lost frames |
|---|---|---|---|---|---|---|---|---|---|---|
| NT | 124 | 19 | 3,043 | 20 [19–23] | 12.6 [9.5–20.2] | 275 [156–699] | 11 | 3,200 [2,000–5,350] | 11.3 [10.5–12.0] | 0.66 / 0.29 / 0.05 |
| JAY | 2 | 1 | 51 | 25.5 | 28.6 | 1,420 | 0 | 3,600 | 11.2 | 0.47 / 0.45 / 0.08 |
| TO pre | 91 | 15 | 868 | 8 [6–9.5] | 10.1 [8.2–16.8] | 180 [113–357] | 19 | 6,400 [3,200–8,000] | 10.8 [10.2–11.6] | 0.42 / 0.54 / 0.05 |
| TO post | 91 | 15 | 2,001 | 15 [14–19.5] | 10.2 [8.1–16.4] | 182 [113–360] | 19 | 5,700 | 10.8 | 0.22 / 0.64 / 0.14 |
| TOair | 10 | 5 | 282 | 28 | 57.6 | 5,410 | 1 | 1,620 | 12.6 | 0.27 / 0.73 / 0.00 |
| UNC | 8 | 6 | 187 | 21 | 14.3 | 352 | 1 | 3,000 | 11.4 | 0.42 / 0.37 / 0.21 |
| NTnj | 5 | 5 | 96 | 20 | 9.3 | 148 | 0 | 8,000 | 10.4 | 0.44 / 0.54 / 0.02 |
| SHORT | 31 | 11 | 182 | 6 [5–7] | 12.8 [9.0–33.3] | 278 | 3 | 1,600 | 11.4 | 0.50 / 0.42 / 0.08 |

**Composition of NT vs TO**

| | NT | TO |
|---|---|---|
| Scene | ground 77, foliage 32, branch 13, open 2 | foliage 70, ground 14, branch 7 |
| Clutter (clear / some / dense) | 27 / 79 / 18 | 13 / 59 / 19 |
| Species | white wagtail 43, hooded crow 24, great spotted woodpecker 16, blue tit 13, jay 6 (+2 JAY), rook / carrion crow 6, tree sparrow 5, dark feral pigeon 4 | blue tit 44, hooded crow 16, great tit 13, woodpecker 5, leaf warbler 5 |
| Tone (light / dark / bw / jay) | 66 / 36 / 16 / 6 | 68 / 16 / 6 / 0 |
| Settings (TS / A/D) | −2/+2 49, +2/+2 52, 0/+2 5, −2/0 16, +2/0 2 | −2/+2 41, +2/+2 24, 0/+2 21, −2/0 5 |
| AF area (FZ1 / Spot) | 73 / 51 | 30 / 61 |

**So NT (perched-only) and TO differ in composition.** NT is mostly wagtails and crows on the ground; TO is mostly tits in foliage. Every NT-vs-TO contrast below is therefore also run within run and within run × scene.

**TO detail:**
- t0 median 8 [6–10], so the pre phase is about 0.27 s. 7 bursts have t0 < 3.
- Takeoff type: fly 47, hop 42, unclear 2.
- `af_on_bird_pre` = yes in 85.

### 1.3 Short bursts (< 10 frames)

`lens_short.py` → `short.txt`, `short_sheet.jpg`.

- **What they are:** 31 bursts, 182 frames, a median of 6 frames each. Most are perched birds:
  - a crow on a mossy branch (B12–14);
  - wood pigeons in a tree (B98, B103–105);
  - tits (B111–112);
  - the woodpecker (B197–203, B214–215, B226);
  - crows on the lawn (B286–287).
- Three are birds in flight (B10, B244, B274), and one shows grass with no bird (B53).
- **Timing:** 14 start within 3 s of the previous burst (median gaps 3.2 s before, 4.9 s after). They read as quick re-presses.
- **The lens is steadier than in any other set.** In the 24 bursts with ≥ 3 lens frames:
  - median SD 0.10 DOF [0.08, 0.12], range 0.23;
  - 0 reversals;
  - the only excursions (2) are in B53, with no bird.

## 2. Lens behaviour per set

`lens_metrics.py` → `phases.csv`, `episodes.csv`; `lens_sets.py` → `sets.txt`.

**Episode definitions** (fixed in `lens_metrics.py` before any contrast):
- **Excursion (exc1):** a run of consecutive lens frames ≥ 1 DOF from the reference, with the same sign.
- **exc05:** the same with a 0.5 DOF threshold.
- **fast1:** ≥ 1 DOF about a 15-frame rolling median, which absorbs slow drift.
- **held:** the box stays single, doesn't jump, and stays within 0.5 box sizes of its pre-onset position throughout the episode. This is the "lens left while the box stayed" case.

**How to read the table:**
- CIs are bootstrap over runs.
- Rates are pooled per second of lens time. Shares and medians are over bursts.
- For post, offsets are from the pre-takeoff lens position.

| Metric | NT (124 bursts, 19 runs, 90.7 s) | TO pre (84, 15 runs, 27.7 s) | TO post (89, 15 runs, 59.5 s) |
|---|---|---|---|
| SD (DOF), median | 0.21 [0.14, 0.29] | 0.15 [0.12, 0.16] | 0.46 [0.33, 0.84] |
| Range (DOF), median | 0.73 [0.51, 0.97] | 0.43 [0.33, 0.51] | 1.55 [1.15, 2.72] |
| Drift, \|slope\| (DOF/s), median | 0.32 [0.25, 0.50] | 0.78 [0.51, 1.03] | 1.74 [0.79, 3.87] |
| Median step (DOF/frame) | 0.08 [0.05, 0.10] | 0.09 [0.05, 0.11] | 0.15 [0.12, 0.23] |
| Travel (DOF/s) | 4.4 [3.4, 5.2] | 3.8 [3.1, 4.6] | 7.7 [4.7, 11.7] |
| Reversals ≥ 0.5 DOF /s | 0.98 [0.67, 1.24] | 0.65 [0.29, 1.11] | 1.28 [0.69, 1.99] |
| Reversals ≥ 1 DOF /s | 0.31 [0.16, 0.43] | 0.14 [0.04, 0.28] | 0.34 [0.17, 0.56] |
| Frames ≥ 0.5 DOF off | 0.14 [0.09, 0.19] | 0.05 [0.02, 0.08] | 0.49 [0.39, 0.58] |
| Frames ≥ 1 DOF off | 0.06 [0.03, 0.09] | 0.01 [0.00, 0.03] | 0.31 [0.21, 0.40] |
| Frames ≥ 2 DOF off | 0.03 [0.01, 0.05] | 0.01 [0.00, 0.03] | 0.18 [0.12, 0.27] |
| Bursts with ≥ 1 exc1 | 0.27 [0.16, 0.35] | 0.06 [0.01, 0.14] | 0.57 [0.46, 0.68] |
| exc1 episodes /s | 0.52 [0.30, 0.72] | 0.18 [0.04, 0.42] | 1.06 [0.61, 1.56] |
| exc05 episodes /s | 1.33 [0.98, 1.66] | 0.97 [0.52, 1.54] | 1.97 [1.22, 2.69] |
| fast1 episodes /s | 0.40 [0.26, 0.54] | 0.18 [0.03, 0.41] | 0.97 [0.48, 1.64] |

- The pre phase is short (0.27 s median, 0.33 s mean; `verify.txt` item 1), and range, SD and "bursts with ≥ 1" grow with window length. §10 compares NT and pre in matched windows.
- The reversal rate here counts every lens frame, not only still-head-box stretches, so it is higher than H2's 0.5–0.9 /s.
- **JAY** (2 bursts, 1.5 s): SD 0.56, range 2.2 DOF, 2.7 reversals /s, 6 % of frames ≥ 1 DOF off. B191 starts 1.9 DOF behind the lens position it later settles at (the §3 reference).

**NT exc1 episodes:** 47 in 33 bursts.

| Property | Value |
|---|---|
| Duration | median 2 frames (67 ms), 90th percentile 7 |
| Peak | median 1.55 DOF (409 mm), 90th percentile 3.9 DOF |
| Return | back within 0.5 DOF 32 %, partial 38 %, still out at the burst end 30 % |
| Box held | 45 % |
| Nearer than the bird | 36 % |
| Starts at the first frame | 30 % |
| Median box es at peak / at reference | 0.81 |

**Concentration** (NT): 162 of 2,722 lens frames are ≥ 1 DOF off (6.0 %).
- They fall in 33 of 124 bursts. The top 5 bursts hold 38 % of them and the top 10 hold 61 %.
- The top 11 bursts are wagtails on the lawn (B17, B60, B34, B25, B23, B31, B69), the jay by the bench (B233, B234) and dark pigeons on the path (B126, B125). They hold 65 % (`verify.txt` item 7).
- ≥ 0.5 DOF: 391 frames (14.4 %) in 61 bursts.

## 3. Burst start: do pre-capture frames start off focus?

`lens_start.py` → `start.txt`.

**Method**
- **Reference:** the median lens position of frames j ≥ 4 in the phase.
- **Offsets measured:** o0 at frame 0, and the raw tag at frames 0 and 1, which is the lens at images −2 and −1, before the first saved image.

**Starts off focus**

| | NT (123 bursts) | TO pre (66 bursts) |
|---|---|---|
| \|o0\| ≥ 1 DOF | 0.15 [0.07, 0.23] | 0.06 [0.00, 0.14] |
| \|o0\| ≥ 0.5 DOF | 0.28 | 0.14 |
| \|o0\| ≥ 2 DOF | 0.04 | 0.06 |
| Lens at image −2 ≥ 1 DOF off | 0.14 | 0.06 |
| Direction of the ≥ 1 DOF starts | near 7, far 12 | near 3, far 1 |

**Profile (NT):** share of frames ≥ 1 DOF off, by frame index.

| j | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11–15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ≥ 1 DOF | 0.15 | 0.16 | 0.10 | 0.09 | 0.10 | 0.10 | 0.10 | 0.06 | 0.03 | 0.04 | 0.01 | 0.04–0.07 |
| ≥ 0.5 DOF | 0.28 | 0.25 | 0.27 | 0.24 | 0.19 | 0.17 | 0.15 | 0.16 | 0.13 | 0.13 | 0.09 | 0.09–0.16 |

**Frame 0 minus frames 6–12:**
- ≥ 1 DOF: +0.106 [+0.045, +0.166];
- ≥ 0.5 DOF: +0.156 [+0.096, +0.225].

**Convergence**
- Of the 19 NT bursts starting ≥ 1 DOF off, 16 converge: 3 consecutive frames within 0.5 DOF, at a median frame of 5.5 and at most frame 16. 3 never converge (B17, B23, B126).
- Frame 0 has a head box in 16 of these 19 starts, a body box in 2 and no single box in 1 (B31) (`verify.txt` item 2). So **the box is on the bird while the lens is still off**.
  - The 84 head / 36 body / 3 lost printed in `start.txt` is frame 0 of all 123 NT bursts, not of the off starts.
- **Image evidence:** in bursts starting off, es_rel at frames 0–1 is 0.063 lower than at frames 4–12; in the rest it is 0.013 higher. Overall +0.004 [−0.016, +0.020].
- **Where it happens:** the bursts starting off are mostly wagtails on the lawn (runs 1–3), the dark pigeons (run 6) and the jays (runs 11 and 13). 20 of the 24 starts ≥ 1 DOF off (NT + JAY + TO pre) are FZ1.

**AF area** (WAT on should only matter at first acquisition):
- Burst starts ≥ 1 DOF off: FZ1 0.21 (97 phases), Spot 0.04 (94).
- Within the 6 runs holding both areas:
  - Spot − FZ1 = −0.14, permutation p 0.075;
  - median |o0| −0.15 DOF, p 0.007.
- **Lead.** It fits "area matters at acquisition", but the area is confounded with scene inside those runs.

## 4. Settling after box events

`lens_events.py` → `events.txt`. Perched phases only.

**Method**
- **Response:** the maximum |lens move| over the 7 frames after the event, relative to the frame before it.
- **Control:** frames with the same box state and no event within ±2 frames.
- **Contrast:** event minus control, per burst.

| Event | n (bursts) | Median max\|move\| (DOF) | Share ≥ 1 DOF | Event − control, per burst [CI] | Share ≥ 1 DOF, event − control |
|---|---|---|---|---|---|
| Control | 1,750 | 0.28 | 0.11 | – | – |
| Head → body | 80 (56) | 0.41 | 0.11 | −0.01 [−0.14, +0.10] | −0.05 [−0.14, +0.03] |
| Body → head | 79 (62) | 0.35 | 0.11 | +0.05 [−0.06, +0.20] | −0.00 [−0.06, +0.06] |
| Box jump | 53 (22) | 0.63 | 0.38 | +0.16 [−0.00, +0.58] | +0.13 [+0.00, +0.34] |
| Single → lost | 13 (12) | 0.35 | 0.31 | too few | |
| Lost → single | 7 (7) | 0.34 | 0.14 | too few | |

- **Head ↔ body flicker does not move the lens. Finding, n ≈ 50 bursts.**
- A box jump (centre moved > 1 box size) is followed by a larger move. **Lead, 20 bursts.**

## 5. Lens speed

`lens_speed.py` → `speed.txt`, `speed.png`, `moves.csv`.

- **Data:** 5,686 steps, 30 ms median interval, all sets.
- **Units:** speed in dioptres per second, (1/m)/s. A constant limit in dioptres is also a constant limit in DOF per second at a fixed focal length and aperture.

| Distance (m) | Steps | mm/frame: p50 / p99 / max | Dioptre/s: p99 / max | DOF/frame: p99 / max |
|---|---|---|---|---|
| < 8 | 760 | 14 / 239 / 497 | 0.15 / 0.33 | 2.4 / 5.9 |
| 8–12 | 1,272 | 20 / 362 / 1,426 | 0.14 / 0.47 | 2.5 / 10.9 |
| 12–16 | 1,287 | 32 / 984 / 2,207 | 0.15 / 0.35 | 2.6 / 5.9 |
| 16–25 | 929 | 41 / 1,358 / 2,560 | 0.09 / 0.24 | 1.9 / 5.9 |
| 25–40 | 178 | 184 / 5,795 / 6,611 | 0.13 / 0.29 | 2.4 / 5.1 |
| > 40 | 1,260 | 149 / 6,216 / 55,969 | 0.04 / 0.25 | 0.8 / 4.4 |

- **The envelope is roughly constant in dioptres.** The p99 step in mm grows as distance^1.56 and the maximum as distance^1.85; a slope of 2 would be a pure dioptre limit.
- **The lens can move 4–11 DOF in one frame** (1.4 m in 30 ms at 8 m, B176 after takeoff). The largest perched-only step is 2.2 m at 15.6 m (0.35 dioptre/s, B125).
- **Monotone moves ≥ 2 DOF** (81 moves: post 42, NT 21):
  - they take 3–4 frames (median; range 1–18);
  - their peak speed is a median 0.08–0.12 dioptre/s, well below the 0.47 seen.
  - Example: B17's pull from 15.2 m to 10.0 m took 12 frames at a mean of 0.09 dioptre/s. That is 20 DOF summed at the local DOF, or 16.6 DOF at the burst's DOF (§13).
- **So the large moves are ramps, not speed-limited jumps. The lens motor is not what limits focus on perched birds.**
- **With the 1.4×** the p99 is 0.047 dioptre/s against 0.100 bare (700 mm vs 500 mm). But the extender bursts are a different scene (mostly run 4, tits in a tree; also runs 5 and 19), so this is not an extender effect.
- **Zooming inside a burst** happened in only 4 bursts (B181, B228, B243, B253; `verify.txt` item 3) and is ignored.

## 6. Does the lens follow the bird or leave it?

### 6.1 Tool evidence (af_field, fooled by texture in the box)

- At the peak of NT excursions, box sharpness es is 0.81× its value at the reference frames (median).
- After takeoff it is 0.96×, consistent with the lens following the box there.
- Against the eye check (§6.2), "es ratio < 0.9 = lens left the bird" has a sensitivity of 18/30 = 0.60 and a specificity of 8/10 = 0.80.
- **So es is a weak per-episode indicator.**

### 6.2 Pre-declared, blinded eye check

Scripts: `lens_eyecheck.py`, then `lens_eyecheck_labels.py`, then `lens_eyecheck_eval.py`. Outputs: `eyecheck_rule.txt`, `eyecheck/sheet_1..13.jpg`, `eyecheck_eval.txt`.

**Sample rule.** It was written to `eyecheck_rule.txt` at 20:25:07, before any crop was viewed:
- **S0:** every perched ≥ 1 DOF episode with |peak| ≥ 3 DOF, as a census (12).
- **S1:** a random 20 of the other perched ≥ 1 DOF episodes (41).
- **S2:** a random 12 perched episodes peaking at 0.5–1 DOF.
- **S3:** a random 8 post-takeoff ≥ 1 DOF episodes.
- The draws use seed 24092026.

**Display and blinding**
- Each episode is shown as a pair: the PEAK frame and a REFERENCE frame (lens within 0.25 DOF of the median).
- Both are 1:1 crops at 400 px plus a 1/3 context of 1,200 px.
- The A/B order is random, the display order is shuffled, and no lens value or file name is printed.
- I labelled all 52 before opening the key.
- **Limits:** one rater, the analyst. Scenes are recognisable, so I was blind to peak vs reference but not to the burst.

**Verdicts**
- **AWAY:** the bird is sharper at the reference.
- **SAME:** equally sharp.
- **REFOFF:** sharper at the peak, meaning the median was off the bird.
- **UNJ:** can't judge.

| Stratum | AWAY | SAME | REFOFF | UNJ |
|---|---|---|---|---|
| S0 (≥ 3 DOF, perched, census) | 11 | 0 | 0 | 1 |
| S1 (1–3 DOF, perched, random) | 14 | 2 | 1 | 3 |
| S2 (0.5–1 DOF, perched, random) | 4 | 4 | 3 | 1 |
| S3 (post-takeoff, random) | 4 | 0 | 0 | 4 |

**Perched ≥ 1 DOF population estimate** (53 episodes; S0 census plus S1 weighted to 41):

| Verdict | Share [95 % CI] |
|---|---|
| AWAY | 0.75 [0.59, 0.90] |
| SAME | 0.08 [0.00, 0.19] |
| REFOFF | 0.04 [0.00, 0.12] |
| UNJ | 0.13 [0.02, 0.29] |

- **0.5–1 DOF moves are mixed:** about a third leave the bird, a third stay within tolerance, and a quarter are the lens getting back onto the bird from an off-median position.
- **The sign agrees with what is sharp.** The tool's sign of the peak (near/far) agreed with the eye's in-front/behind call in 17 of 19 cases. This also supports the lag-2 alignment.

### 6.3 What the lens goes to

S0 + S1 AWAY/REFOFF, n = 26, after the full-frame follow-up of §6.4:
- **in front 9:** grass blades, a leaf, twigs, the path in front, foreground lawn;
- **behind 9:** gravel path, grass behind the bird;
- nothing sharp 2;
- can't tell 6.

This matches §7.4 of FIELD-PARK1-ANALYSIS.md (8 in front, 7 behind).

### 6.4 Search sweeps (coordinator item c)

`lens_sweepcheck.py`, then `lens_sweep_labels.py` → `sweep.txt`, `sweep_B*_E*.jpg`.

- **Rule, fixed before viewing:** every ≥ 3 DOF perched episode whose 1,200 px context showed nothing sharp was re-checked on the full frame (4 episodes).
- **All 4 had a sharp foreground outside the crop:**

  | Burst | File | Peak (DOF) | Lens | What is sharp |
  |---|---|---|---|---|
  | B17 | R52_6837 | −11.5 | 9.98 m | the lawn band in the lower half; the burst median is 13.6 m, and the head is sharpest at 13.2 m (j9, §13) |
  | B50 | R52_7527 | −5.8 | 7.38 m | grass in front |
  | B126 | R52_9589 | −3.8 | 11.79 m | the path in front |
  | B34 | R52_7207 | −3.1 | 9.34 m | the lawn in front |

- **Across all 210 perched phases, the lens never left 0.72–1.19× the phase's median lens distance** (the stand-in for the bird's distance). No lens frame was below 3 m or above 150 m. Only 11 phases reached ≥ 3 DOF, and all 11 were inspected.
- **So: 0 search sweeps among 12 of 12 perched excursions ≥ 3 DOF.** Something in front is sharp at 6 peaks and something behind at 6 (`verify.txt` item 6).
  - 11 are the ground, grass or path. One (B0, the robin) is a leaf in front.
  - E32 (B34) is counted here although its eye-check verdict is "can't judge": the wagtail had walked, but the grass in front is sharp on the full frame.
- "Continue focus search" (LensDriveWhenAFImpossible, set in all 7,389 files; `verify.txt` item 5) is not what produces the pulsing.

## 7. What drives it (NT + JAY, 126 bursts, 19 runs)

Scripts: `lens_drivers.py` → `drivers.txt`, `drivers.csv`; `lens_confound.py` → `confound.txt`.

**Method**
- **Primary outcome, fixed before the run:** off1, the share of frames ≥ 1 DOF from the burst median. Its mean is 0.062.
- **Binary covariates:** difference in means. The CI is a run bootstrap. The p-value comes from a permutation within runs, so only runs holding both levels inform it.
- **TS:** exact run-level permutation (3,003 splits).
- **Multiplicity:** Holm over the 13 covariates with a p-value (A/D 0 vs +2 has none: one run).

| Covariate | Effect on off1 [CI] | p (informative) | Holm | Other outcomes |
|---|---|---|---|---|
| Clutter dense vs clear | +0.027 [−0.098, +0.185] | 0.42 (5 runs) | 1 | exc1 −0.09 /s |
| Clutter some vs clear | −0.024 [−0.076, +0.040] | 0.29 (12 runs) | 1 | |
| Scene ground vs other | **+0.082 [+0.052, +0.100]** | 0.21 (5 runs) | 1 | exc1 +0.70 /s [+0.47, +0.87], p 0.021, Holm 0.19 |
| Head-box share ≥ 0.5 | +0.026 [−0.035, +0.080] | 0.71 | 1 | |
| Dark vs light bird | −0.049 [−0.126, +0.027] | 0.21 (5 runs) | 1 | reversals −0.67 /s |
| 1.4× extender | −0.013 [−0.078, +0.024] | 0.61 (2 runs) | 1 | |
| Focal length < 500 mm | +0.035 [−0.079, +0.191] | 0.026 (3 runs) | 0.29 | travel +3.2 DOF/s, Holm 0.012 |
| Spot vs FZ1 | **−0.072 [−0.119, −0.026]** | 0.13 (5 runs); 0.042 within run × scene | 1 | exc1 −0.57 /s [−1.0, −0.16] |
| TS +2 vs −2 (A/D +2) | +0.017 [−0.043, +0.088] | 0.65 (6 vs 8 runs) | 1 | MDE 0.10 |
| A/D 0 vs +2 (TS −2) | −0.062 [−0.109, −0.007] | n/a: one run (woodpecker) | – | |
| Log distance (Spearman) | −0.18 [−0.35, +0.02] | 0.051 | 0.51 | travel −0.49 [−0.73, −0.25], Holm 0.006 |
| Log box px | −0.21 [−0.35, −0.05] | 0.058 | 0.52 | SD −0.28, Holm 0.033 |
| Log ISO | −0.25 [−0.43, −0.02] | 0.001 | 0.012 | |
| MeasuredEV | +0.30 [+0.06, +0.50] | < 0.001 | 0.006 | |

**Multivariable model**
- Quasi-binomial logistic regression of the off-frames: 166 of 2,767 frames.
- Odds ratios [run-bootstrap CI]:

  | Covariate | Odds ratio |
  |---|---|
  | ground | 7.6 [1.3, 157] |
  | Spot | 0.36 [0.00, 0.84] |
  | dense clutter | 3.4 [0.0, 9.9] |
  | log distance | 0.70 [0.28, 1.15] |
  | head box | 0.53 [0.15, 4.4] |
  | log ISO | 0.68 [0.45, 1.31] |

- The CIs are very wide: the events sit in few runs.

**Confound checks** (`confound.txt`)
- **Light is a proxy for scene.** MeasuredEV is higher on the ground scenes: median 11.75, against 9.75 (branch) and 10.56 (foliage); the 2 open-sky bursts are at 12.93.
  - Within ground scenes only: ρ +0.21, p 0.022. Within other scenes: +0.13, p 0.46.
  - With run × scene × distance-band strata, every light, distance and area effect vanishes (p 0.3–1.0).
  - Those strata are fine, so this is weak evidence either way.
- **Excursions by scene:**

  | Scene | Share off | Excursions /s |
  |---|---|---|
  | ground | 0.094 | 0.78 |
  | foliage | 0.008 | 0.11 |
  | branch | 0.024 | 0.27 |

- **Excursions by distance:** highest at 8–16 m (share off 0.09–0.10), falling to 0.01–0.04 beyond 16 m.

**Reading**
- The one robust pattern is that **ground scenes carry the excursions**: the lens toggles between a bird on the lawn or path and the grass or gravel continuing in front of and behind it.
- It is a between-scene contrast with 5 informative runs, so it is a lead.
- The raters' "clutter" label (twigs or leaves between the camera and the bird) does not capture this: a clear lawn is "clear" but full of depth texture.
- **Settings, box class, bird tone and light show nothing** once the scene is accounted for.

### 7.1 Sensitivity reruns

Commands (from `lens/`): `python3 lens_drivers.py nojay > drivers_nojay.txt`, `python3 lens_drivers.py withpre > drivers_withpre.txt`. They also write `drivers_nojay.csv` and `drivers_withpre.csv`.
- `python3 lens_sens.py > sens.txt` puts the three versions side by side and flags every change of CI-excludes-0, p < 0.05, Holm < 0.05 or sign.
- `python3 lens_sens_strata.py > sens_strata.txt` re-tests scene and AF area in the withpre sample, holding the phase type fixed.

**nojay** (NT only: 124 bursts, 19 runs, 90.7 s)
- The primary outcome barely moves:
  - ground +0.084 [+0.053, +0.100], p 0.20;
  - Spot − FZ1 −0.073 [−0.124, −0.021], p 0.14;
  - TS +2 − −2 +0.017 [−0.052, +0.089], p 0.66;
  - MeasuredEV ρ +0.31 and log ISO ρ −0.25 (Holm 0.01 each).
- Log distance goes from p 0.051 to 0.016 (Holm 0.18).
- Three secondary outcomes cross Holm 0.05: held1 × log ISO (0.10 → 0.03), SD × log distance (0.06 → 0.02) and reversals × focal < 500 mm (0.05 → 0.04). All three are borderline.
- **No conclusion changes. The two jay bursts drive nothing.**

**withpre** (NT + JAY + the 84 TO pre phases: 210 phases, 19 runs, 119.9 s)

| Covariate (off1) | Main | withpre | withpre, within run × phase type |
|---|---|---|---|
| Ground vs other | +0.082 [+0.052, +0.100], p 0.21 (5 runs) | +0.079 [+0.056, +0.094], p 0.004, Holm 0.04 (8 runs) | p 0.17 (10 strata) |
| Ground vs other, exc1 /s | +0.70 [+0.47, +0.87], p 0.021 | +0.71 [+0.50, +0.87], p < 0.001, Holm 0.01 | p 0.018 |
| Spot vs FZ1 | −0.072 [−0.119, −0.026], p 0.13 | −0.061 [−0.097, −0.021], p 0.035, Holm 0.35 | p 0.13 |
| Focal < 500 mm | +0.035, p 0.026 | +0.019, p 0.76 | |
| Log distance (ρ) | −0.18, p 0.051 | −0.04, p 0.46 | |
| TS +2 vs −2 | +0.017 [−0.043, +0.088], p 0.65 | +0.009 [−0.045, +0.075], p 0.78 | |
| MeasuredEV / log ISO (ρ) | +0.30 / −0.25, Holm 0.01 | +0.27 / −0.25, Holm 0.01 | |

- **The drop in p for ground and Spot is not new evidence about scene.** Inside a run, the added pre phases are mostly tits in foliage (63 of 84) and short (median 8 lens frames, against 18 for NT). So the new within-run pairs are mostly NT-on-ground against pre-in-foliage, which confounds scene with phase type and window length.
  - With the permutation inside run × phase type, off1 is back at p 0.17 and Spot at 0.13. exc1 for ground stays at p 0.018, unadjusted.
  - Within the pre phases alone, ground − other is +0.046 [−0.008, +0.101] for off1 and +0.63 /s for exc1. Both have the same sign as NT, but p is 0.81 and 0.80 (5 runs, 14 ground phases).
- The focal-length and distance hints of the main table fade.
- **No conclusion changes.** Ground stays a lead, now with the same sign in the pre-takeoff phases. Spot vs FZ1 stays a confounded lead. Light and ISO stay scene proxies. TS still shows nothing.

## 8. TS −2 vs +2 on clutter excursions (coordinator item a)

`lens_ts_dir.py` → `ts_dir.txt`.

- **Sample:** NT + JAY at A/D +2. TS −2: 51 bursts in 8 runs; TS +2: 52 bursts in 6 runs.
- **Test:** exact run-level permutation (3,003 splits). The CI is a bootstrap of runs within each TS arm.
- **Clutter strata (clear / some / dense):** TS −2 9 / 34 / 8, TS +2 13 / 31 / 8.

| Outcome | TS −2 | TS +2 | Difference [CI], p | Clutter-stratified difference [CI], p | MDE |
|---|---|---|---|---|---|
| Excursions (≥ 1 DOF) /s | 0.62 | 0.68 | +0.06 [−0.40, +0.57], 0.82 | +0.06 [−0.47, +0.56], 0.84 | 0.73 |
| Box-held excursions /s (the clutter case) | 0.25 | 0.27 | +0.03 [−0.27, +0.37], 0.88 | +0.02 [−0.32, +0.32], 0.91 | 0.46 |
| Share of frames ≥ 1 DOF off | 0.065 | 0.082 | +0.017 [−0.044, +0.081], 0.65 | +0.017 [−0.057, +0.085], 0.68 | 0.10 |
| Episode duration (frames) | 3.14 (21) | 3.84 (25) | +0.70, 0.31 | | |
| Episodes returning within the burst | 0.33 | 0.32 | −0.01, 0.94 | | |

- **By stratum the signs flip:**

  | Clutter | TS +2 | TS −2 |
  |---|---|---|
  | clear | 1.13 /s | 0.17 /s |
  | dense | 0.25 /s | 1.14 /s |
  | some | 0.60 /s | 0.62 /s |

  Each cell rests on 3–6 runs.
- **Per-run excursion rates range from 0 to 1.13 /s (TS −2) and 0 to 0.97 /s (TS +2).** The run-to-run spread swamps any TS difference.
- **Verdict: no TS effect on excursions detectable. Only a ≥ 2× difference could have been seen.**
- The guide's mechanism (TS governs how long AF stays locked when an obstacle intervenes) is not contradicted, only untestable at this n with run-confounded scenes.

### 8.1 Sensitivity: with the pre-takeoff phases

`python3 lens_ts_dir.py withpre > ts_dir_withpre.txt`. It adds the TO pre phases at A/D +2: TS −2 has 89 phases in 8 runs, TS +2 has 75 in 6 runs (same runs, 3,003 splits).

| Outcome | TS −2 | TS +2 | Difference [CI], p | Clutter-stratified [CI], p | MDE |
|---|---|---|---|---|---|
| Excursions /s | 0.50 | 0.47 | −0.03 [−0.47, +0.43], 0.89 | −0.04 [−0.51, +0.42], 0.90 | 0.66 |
| Box-held excursions /s | 0.22 | 0.19 | −0.03 [−0.31, +0.28], 0.87 | −0.03 [−0.37, +0.23], 0.87 | 0.43 |
| Share ≥ 1 DOF off | 0.048 | 0.057 | +0.009 [−0.043, +0.064], 0.78 | +0.009 [−0.050, +0.067], 0.79 | 0.084 |
| Episode duration (frames) | 3.00 (25) | 3.84 (25) | +0.84, 0.12 | | |
| Episodes returning within the burst | 0.32 | 0.32 | +0.00, 1.00 | | |

- The point estimates move from +0.06 to −0.03 /s. Both are about zero against an MDE of 0.66 /s.
- **Verdict unchanged: no TS effect on excursions detectable.**
- Part (b) of the same script (direction, §9) always uses NT + JAY + TO pre, so it is identical in both runs.

## 9. Direction of excursions (coordinator item b)

`lens_ts_dir.py` → `ts_dir.txt`. Tool sign, validated in 17 of 19 cases (§6.2).

| Episodes (perched) | n (bursts, runs) | Share nearer than the bird [CI] | FZ1 | Spot | Spot − FZ1 within runs |
|---|---|---|---|---|---|
| ≥ 1 DOF | 53 (39, 11) | 0.42 [0.26, 0.59] | 0.48 (40) | 0.23 (13) | +0.17, p 0.88 (3 runs) |
| ≥ 0.5 DOF | 153 (80, 16) | 0.44 [0.37, 0.53] | 0.47 (94) | 0.41 (59) | −0.05, p 0.68 (6 runs) |

- **WAT off:** only the two jay bursts. 1 episode ≥ 1 DOF, behind; 5 episodes ≥ 0.5 DOF, 60 % nearer. B190's steady lock on the branch in front (FIELD-PARK1-ANALYSIS §7.5) stays within 1 DOF of its own median, so it does not count as an excursion here.
- **Box held:** 30 % nearer (23 episodes), against 50 % when the box moved.
- **Burst starts ≥ 1 DOF off:** 10 nearer, 14 behind (FZ1 7/13, Spot 3/1).
- **Reading:** there is no front bias overall, and none for FZ1. The guide's "Flexible Zone takes the nearest detail" shows only in the one WAT-off case (B190), not in WAT-on excursions.

## 10. Perched-only vs just before and just after takeoff

`lens_phases.py` → `phases.txt`, `phase_windows.csv`.

**Matching:** each NT burst gets 200 pseudo-takeoffs drawn from the TO t0 distribution. The same windows are then computed:
- pre = frames 0…t0−1;
- late = t0−3…t0−1 against early;
- post = t0…t0+14, measured from the pre reference.

**Sample:** TO 84 bursts, NT 125, 15 runs holding both.

**Tests:** CIs by run bootstrap; permutation within run, and within run × scene.

| Metric | TO | NT (pseudo) | TO − NT [CI] | p within run | p within run × scene |
|---|---|---|---|---|---|
| Pre SD (DOF) | 0.210 | 0.247 | −0.037 [−0.121, +0.067] | 0.68 | 0.96 |
| Pre share ≥ 0.5 DOF | 0.050 | 0.090 | −0.040 [−0.079, +0.010] | 0.14 | 0.45 |
| Pre share ≥ 1 DOF | 0.013 | 0.035 | −0.022 [−0.043, +0.006] | 0.19 | 0.39 |
| Pre reversals ≥ 0.5 /s | 0.57 | 0.63 | −0.06 [−0.47, +0.38] | 0.81 | 0.98 |
| Pre travel (DOF/s) | 3.70 | 3.93 | −0.23 [−1.42, +0.94] | 0.90 | 0.76 |
| Last 3 steps before t0, mean \|step\| | 0.150 | 0.165 | −0.015 [−0.061, +0.025] | 0.64 | 0.76 |
| Late − early, within burst | +0.024 [−0.036, +0.062] | +0.023 [+0.007, +0.036] | +0.001 [−0.059, +0.042] | 0.97 | |
| Post share ≥ 1 DOF from perch | 0.289 | 0.135 | **+0.154 [+0.065, +0.241]** | < 0.001 | < 0.001 |
| Post share ≥ 2 DOF | 0.163 | 0.058 | +0.105 [+0.038, +0.180] | < 0.001 | 0.001 |
| Post max \|offset\| (DOF) | 2.43 | 0.90 | +1.53 [+0.92, +2.30] | < 0.001 | < 0.001 |
| Post reversals ≥ 0.5 /s | 1.44 | 0.59 | +0.85 [+0.32, +1.33] | 0.002 | 0.002 |

**Within one scene type:**
- ground: pre share ≥ 1 DOF 0.052 (TO) vs 0.041 (NT), +0.011 [−0.055, +0.073];
- foliage: 0.006 vs 0.018, −0.012 [−0.028, +0.005].

**Post-takeoff profile:** share of frames ≥ 1 DOF from the perched position, by frame after t0.

| k | 0 | 2 | 4 | 6 | 8 | 10 | 12 | 14 |
|---|---|---|---|---|---|---|---|---|
| TO | 0.04 | 0.08 | 0.26 | 0.32 | 0.33 | 0.35 | 0.21 | 0.11 |
| NT (pseudo) | 0.09 | 0.12 | 0.14 | 0.14 | 0.14 | 0.14 | 0.13 | 0.10 |

**Post-takeoff lens vs the box.** Frames t0…t0+14, with the main rater's `box_on_bird`:

| Box on the bird | Frames | Share with the lens ≥ 1 DOF from perch |
|---|---|---|
| yes | 554 | 17 % |
| no | 362 | 43 % |
| none | 124 | 24 % |

- The box is on the bird in 81 % of frames at t0…t0+2, falling to 36–43 % at t0+6…t0+14.
- The lens is ≥ 1 DOF off perch in 7 % of frames at first, rising to 34–40 %.

**Reading**
- **The lens is no more restless in the 0.1–0.3 s before takeoff** than on perched-only birds at the same burst position. The crouch or lean does not show in the lens.
- TO pre is, if anything, steadier. That is mostly scene (tits in foliage), and the within-scene differences are about 0.
- **After takeoff the lens mostly stays at the perch distance while the box is on the bird.** A likely reason, not measured here: in these takeoffs the bird mostly leaves sideways, within the DOF.
- **When the box leaves the bird, the lens goes with it** to whatever the box holds: 43 % ≥ 1 DOF off.

## 11. Scaling with distance

`lens_scaling.py` → `scaling.txt`.

- **Sample:** 500 mm f/7.1 bare only, 135 perched bursts in 18 runs, 6.4–80 m.
- **Slopes of log(mm) on log(distance)** (2 = constant in DOF units):

  | Quantity | Slope [CI] |
  |---|---|
  | Frame-to-frame step | 1.50 [1.17, 1.72] |
  | Lens SD | 1.85 [1.45, 2.15] |
  | Excursion peak, ≥ 1 DOF (41 episodes) | 2.28 [2.15, 2.64] |
  | Excursion peak, ≥ 0.5 DOF (109 episodes) | 2.10 [1.98, 2.42] |

- **So excursions are about constant, or slightly growing, in DOF units with distance.** This fits ground clutter, whose depth offset from the bird grows as distance² for a given image offset, the same way the DOF does.
- **The aperture was wide open in all but 2 bursts** (f/5–7.1 by focal length, f/9–10 with the 1.4×; B196 at f/8 and the short B244 at f/9; `verify.txt` item 4), so stopping down is not testable here.
  - If an excursion's size in mm is set by the scene (the distance to the grass), f/7.1 → f/10 would cut it by 1.4× in DOF units.
  - That is arithmetic only.

## 12. Practical reading

### 12.1 What the data show (findings, descriptive)

**Cost on a perched bird**
- About 6 % of lens frames sit ≥ 1 DOF from where the lens usually sits in that burst (§2). About 75 % of those are really off the bird (§6.2). So roughly 4–5 % of perched frames are lost to lens excursions (0.06 × 0.75).
- About another 8 % sit 0.5–1 DOF off. About a third of those are visibly soft at 1:1 (4 of 12 in S2, §6.2).
- The loss is concentrated: 10 bursts hold 61 % of the ≥ 1 DOF frames, and they are almost all ground scenes (wagtails on the lawn, pigeons on the path, the jay on the grass; §2).
- **This is a floor.** It counts only frames that are ≥ 1 DOF from the burst's own median. A burst whose median itself rests off the head is not counted: in B126 the lens rests on the gravel just behind the pigeon's head, and the head is sharp only as the lens sweeps through it (§13).

**When it happens**
1. **At the start of the burst.**
   - 15 % [7, 23] of perched-only bursts start ≥ 1 DOF off, with a single box on the bird in 18 of 19 of them (§3).
   - 16 of 19 converge, at a median of 5.5 frames (0.18 s) and at most 16 frames (0.53 s). 3 never converge within the burst.
   - These are pre-capture frames: the lens tag was already off 2 frames before the first saved image.
2. **Mid-burst pulls onto clutter at another distance:** the ground, grass or path in front of or behind the bird, and once a leaf (§6.3, §6.4).
   - A median of 2 frames, 90th percentile 7.
   - 32 % return within 0.5 DOF, 38 % partly, and 30 % are still out at the burst end (§2).
   - The box stays on the bird in 45 % of them ("held").
   - 30 % of the ≥ 1 DOF episodes are the start-of-burst case of item 1.
3. **After takeoff** (§10):
   - the lens is ≥ 1 DOF from the perch distance in 43 % of frames where the rater saw the box off the bird;
   - in 17 % where the box was on the bird;
   - 14 % is the matched perched baseline.

**What does not happen**
- No search sweeps: 0 of the 12 perched excursions ≥ 3 DOF (§6.4).
- No speed limit: large moves are ramps at 0.08–0.12 dioptre/s, with 0.35–0.47 available (§5).
- Head ↔ body box changes don't move the lens: −0.01 [−0.14, +0.10] DOF (§4).
- The lens is no more restless in the 0.1–0.3 s before takeoff (§10).
- TS −2 vs +2 at A/D +2: no difference in excursions, with an MDE of about 2× the mean rate (§8, §8.1).

### 12.2 What the photographer could change (leads, untested here)

- **Half-press on the bird at least 0.3–0.5 s before the full press**, so that the pre-capture buffer starts after convergence. This rests on item 1 above. It is not a tested intervention.
- **In ground scenes, a lower or more oblique angle**, so that less ground texture sits within a few DOF of the bird. This follows from the geometry of §11, not from a test. Ground vs other scenes is itself a lead (§7, §7.1).
- **Spot rather than Flexible Zone AF 1** had fewer off starts and excursions. This is confounded with scene within the runs holding both (§3, §7).
- **Stopping down** might reduce excursions measured in DOF units (§11). This is arithmetic only: the aperture was wide open in all but 2 bursts.

### 12.3 What not to expect

- **Not from TS.** No TS effect is visible (MDE about 2×; §8).
- **A/D is untested here.** A/D 0 vs +2 has a nominal difference (−0.062 [−0.109, −0.007] in off1), but A/D 0 was shot in one run (the woodpecker). So it cannot be separated from that run.
- **Not from "Stop focus search".** There are no search sweeps, so switching LensDriveWhenAFImpossible to Stop is predicted to make no difference. It was constant (Continue) in every file, so this is a prediction, cheap to test (FIELD-PARK1-ANALYSIS §7.8).
- **Not from a faster lens.** The motor is not the limit (§5).

## 13. Illustrative bursts

`lens_examples.py` → `lens/examples/` (and `analysis-scripts/park1-lens/examples/`); key-frame table in `examples/examples.txt`.

**Files per burst**
- `ex_B<B>_timeline.png`: the lens offset o per frame, with ±0.5 / ±1 DOF bands, exc1 episodes shaded, the box class per frame, and t0 plus the rater's `box_on_bird` for B145. The key frames are lettered A, B, C ….
- `ex_B<B>_crops.jpg`: per key frame, the 1:1 crop (400 px) at the AF box and, under it, the 1/3-scale context (1,200 px) with the AF box in red.
- `ex_B<B>_all.jpg`, for bursts of ≤ 25 frames: the central 200 px of the 1:1 box crop of every frame.

**How the key frames were chosen**
- The rule was fixed before any crop was viewed: frame 0, each exc1 peak and the frame before its onset, the convergence frame, t0 − 1 and t0, the smallest-|o| frame and the last lens frame. Evenly spaced frames fill up to 6, capped at 8.
- The all-frame sheet was added after the first strips had been viewed, because the B126 key frames missed the two frames where the lens passes through the head.

The descriptions below are the analyst's by-eye reading of these crops (unblinded).

| Burst | Files | Set, scene | Figures | What they show |
|---|---|---|---|---|
| B17 | 100EOSR5/R52_6823–6841, 19 frames | NT, TS −2 / A/D +2, FZ1, 500 mm f/7.1; white wagtail in dense grass; lens median 13.62 m, DOF 316 mm | `ex_B17_timeline.png`, `ex_B17_crops.jpg`, `ex_B17_all.jpg` | Starts 4.1–5.1 DOF behind the burst median (14.9–15.2 m, j0–5): the bird is soft and the grass behind it is sharper. The lens then ramps without stopping through the bird to 11.5 DOF in front (9.98 m, j14): everything in the crop is soft, and the lawn in the lower half of the frame is sharp (§6.4). The head is sharp only at j9 (o −1.5), as the lens passes through it. A head box sits on the head for j0–13, then a body box on the bird for j14–18, so the box never leaves the bird. This is a 5.25 m move over 12 frames, 16.6 DOF at the burst's DOF (20.3 DOF summed at the local DOF, §5). The "8 DOF behind" of §3 is measured from the late reference (frames j ≥ 4), which the pull itself drags forward |
| B126 | 100EOSR5/R52_9577–9596, 20 frames | NT, TS +2 / A/D +2, FZ1, 324 mm f/5.6; dark feral pigeon on the gravel path; median 14.23 m, DOF 648 mm | `ex_B126_timeline.png`, `ex_B126_crops.jpg`, `ex_B126_all.jpg` | For j0–7 the lens sits near the burst median (o −0.1…+0.9): the gravel just behind the head is crisp and the head is slightly soft. It then swings up to 3.8 DOF in front (j9–14, 11.8–12.3 m): the whole crop is soft, and the path in front is sharp on the full frame. It comes back past the median to +1.8 DOF (j17, 15.4 m), where the gravel behind is crisp. **The head is sharp only at j8 (o −2.0) and j15 (o −1.0)**, the two frames where the lens sweeps through it, and again at j19, which has no lens value. So here the median itself rests about 1–2 DOF behind the head, and offsets from the median understate the miss. There is a head box on the head throughout |
| B0 | 100EOSR5/R52_6464–6484, 21 frames | NT, TS −2 / A/D +2, FZ1, 500 mm f/7.1; robin on a branch among leaves (rater scene: branch); median 14.15 m, DOF 341 mm | `ex_B0_timeline.png`, `ex_B0_crops.jpg`, `ex_B0_all.jpg` | Pre-capture start off focus. j0–1 are 3.4–3.9 DOF in front (12.8–13.0 m): a leaf in front of the robin is sharp and the robin is soft. The lens converges onto the robin by j7–8 (conv_j 8, 0.27 s), and the robin stays sharp to the end (j18, +0.9 DOF). There is a head box throughout |
| B60 | 100EOSR5/R52_7699–7790, 92 frames (88 with a lens tag) | NT, TS +2 / A/D +2, Spot, 500 mm f/7.1; white wagtail feeding on the lawn; median 12.37 m, DOF 261 mm | `ex_B60_timeline.png`, `ex_B60_crops.jpg` | Mostly within ±0.5 DOF, with the head sharp in the key frames at j0, j31, j56 and j89. There are three pulls to the grass behind: +1.8 DOF at j37, where the wagtail has turned away, the bird is soft and the grass behind is sharp; +2.6 DOF at j57–67, head down in the grass, bird soft, grass behind crisp; and +1.7 DOF at j69. Each episode lasts 2–11 frames before the lens is back below 1 DOF. The box is a head box on the bird apart from short body-box spells (j38–41, j54, j70–71, j74–75). SD 0.78 DOF |
| B93 | 100EOSR5/R52_8727–8845, 119 frames (111 with a lens tag) | NT, TS −2 / A/D +2, FZ1, 700 mm f/10 (1.4×); blue tit among leaves; median 13.39 m, DOF 220 mm | `ex_B93_timeline.png`, `ex_B93_crops.jpg` | The counter-example: the lens is steady for 3.7 s. SD 0.12 DOF, range 0.51 DOF, 0 reversals ≥ 0.5 DOF, 0 frames ≥ 1 DOF off. The tit is sharp in every key frame. The box starts as a body box (j0–15) and settles on the head from j39 |
| B145 | 101EOSR5/R52_0015–0036, 22 frames | TO, TS 0 / A/D +2, Spot, 500 mm f/7.1; blue tit in foliage at 7.43 m, DOF 94 mm; t0 = 8 | `ex_B145_timeline.png`, `ex_B145_crops.jpg`, `ex_B145_all.jpg` | Steady before takeoff (pre SD 0.14 DOF, j0–7; feathers sharp at 1:1). After t0 the tit leaves the box. The large body box stays where the bird was (the rater says "on the bird" to j12, "no" from j13). The lens follows the box: +1 to +2 DOF at j11–14, then +5.8 to +6.4 DOF (7.98–8.03 m, 0.6 m behind the perch) at j16–19. There the box holds stems and a lichen-covered trunk behind the perch, which are sharp at 1:1 (j18–21). This is the §10 pattern: when the box leaves the bird, the lens goes with it |

## 14. Files

**Working folder:** $R52_RAWS/park1-work/lens/`, where the scripts run (`OUT`). **Repo copy:** `<repo>/analysis-scripts/park1-lens/`, holding the scripts and all outputs below, including `examples/`, `eyecheck/` and the two pickles (7 MB each). Run each script from the working folder as `python3 <script> [flags] > <output>`.

| Script | Does | Output |
|---|---|---|
| `lens_load.py` | sets, ratings, covariates (shared loader) | – |
| `lens_jay.py` | the jay labels | `jay_labels.csv` |
| `lens_inv.py` | inventory | `inv.txt`, `inv_bursts.csv`, `bursts_all.csv` |
| `lens_metrics.py` | per-phase metrics and episodes | `phases.csv`, `episodes.csv`, `frames_lens.pkl` |
| `lens_stats.py` | bootstrap and permutation helpers | – |
| `lens_sets.py` | metrics per set | `sets.txt` |
| `lens_start.py` | burst-start convergence | `start.txt`, `start_phases.csv` |
| `lens_events.py` | settling after box events | `events.txt`, `events.csv` |
| `lens_speed.py` | lens speed | `speed.txt`, `speed.png`, `moves.csv`, `steps.pkl` |
| `lens_eyecheck.py`, `lens_eyecheck_labels.py`, `lens_eyecheck_eval.py` | the eye check (do not rerun `lens_eyecheck.py`: it redraws the sample sheets) | `eyecheck_rule.txt`, `eyecheck/sheet_1..13.jpg`, `eyecheck_key.csv`, `eyecheck_labels.csv`, `eyecheck_eval.txt`, `eyecheck_eval.csv` |
| `lens_sweepcheck.py`, `lens_sweep_labels.py` | the search-sweep check | `sweep_B*_E*.jpg`, `sweep.txt`, `sweep_labels.csv` |
| `lens_drivers.py [nojay] [withpre]` | drivers (§7, §7.1) | `drivers[_nojay/_withpre].txt/.csv` |
| `lens_confound.py` | confound checks | `confound.txt` |
| `lens_sens.py` | the three driver versions side by side (§7.1) | `sens.txt` |
| `lens_sens_strata.py` | withpre scene / area within run × phase type (§7.1) | `sens_strata.txt` |
| `lens_ts_dir.py [withpre]` | TS contrast and direction (§8, §8.1, §9) | `ts_dir.txt`, `ts_dir_withpre.txt` |
| `lens_phases.py` | NT vs pre/post takeoff | `phases.txt`, `phase_windows.csv` |
| `lens_scaling.py` | scaling with distance | `scaling.txt` |
| `lens_short.py` | short bursts | `short.txt`, `short_sheet.jpg` |
| `lens_examples.py [-j 6]` | illustrative bursts (§13) | `examples/ex_B*_{timeline.png,crops.jpg,all.jpg}`, `examples/examples.txt` |
| `lens_verify.py` | final-pass numbers that no other output prints | `verify.txt` |

**Changed in the final pass:**
- `lens_speed.py` now writes the interval-categorical distance band of `steps.pkl` as a string. pandas 2.3.3 could not unpickle the old file, although no script reads it.
- `speed.txt`, `moves.csv` and `speed.png` are byte-identical before and after the change.

**Constraints kept:**
- Nothing was written into `park_blind/`, `park_blind/stage2/` or `park_blind2/`. The stage-1 ratings were only read, and they are byte-identical to the checkpoint.
- af_bird.py, af_compare.py, af_sim2.py, af_field.py and field/*.py are unchanged.
- The raws were only read.
- At most 8 worker processes were used.

### 14.1 Corrections made in the final pass

| Where | Was | Now | Source |
|---|---|---|---|
| §2 | pre phase "0.33 s median" | 0.27 s median (0.33 s mean) | `verify.txt` 1 |
| §3 | "head box in 84 of these starts, body box in 36" | 16 head, 2 body, 1 none of the 19 off starts. 84 / 36 / 3 is frame 0 of all 123 NT bursts | `verify.txt` 2, `start.txt` |
| §0 | "1–6 % from frame 8 on" | 1–7 % | `start.txt` profile |
| §0, §6.4 | all 12 ≥ 3 DOF excursions go to "the ground or grass" | 11 of 12. B0's goes to a leaf in front | `verify.txt` 6 |
| §6.4 | "0.72–1.19× the bird's distance" | × the phase's median lens distance (a stand-in for the bird) | `sweep.txt` |
| §0 | clutter dense vs clear CI upper +0.19 | +0.18 (0.1846) | `drivers.txt` |
| §7 | Holm over "14 covariates" | 13 with a p-value | `lens_drivers.py` |
| §7 | MeasuredEV "9.75–10.6 elsewhere" | branch 9.75, foliage 10.56; open sky (2 bursts) 12.93 | `confound.txt` |
| §8 | per-run exc1 "0 to 1.13 /s within each arm" | TS −2 0–1.13, TS +2 0–0.97 | `ts_dir.txt`, `verify.txt` 8 |
| §10 | box on bird "36–43 % by t0+8…t0+14" | at t0+6…t0+14 | `phases.txt` |
| §0, §11 | aperture "always wide open", "f/10 with the 1.4×" | wide open in all but B196 (f/8) and B244 (f/9); f/9–10 with the 1.4× | `verify.txt` 4 |
| §5 | extender scene "run 4" | mostly run 4, also runs 5 and 19 | `phases.csv` |
| §2 | "the top bursts" (11 listed as if the top 10) | the top 11, holding 65 % | `verify.txt` 7 |
| §12 | "no TS or A/D effect is visible" | TS: none visible. A/D 0 was shot in one run, so it is untested | `drivers.txt` |
| §13 | B17 "starts 8 DOF behind … head box stays on the bird"; B0 "in foliage"; B60 "88 frames"; B93 "111 frames"; B145 "box moves to the trunk" | 4.1–5.1 DOF from the median (8.1 from the late reference); head box then body box, both on the bird; B0 on a branch; B60 92 frames (88 with a lens tag); B93 119 (111); B145 stems and trunk | `examples.txt`, crops |
| §14 | pickles "not copied" | copied (7 MB each, under the 50 MB limit) | – |
