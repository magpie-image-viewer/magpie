# Focus wobble, glare/moiré and outliers in the R5 II bird tests

Analysis of 2026-09-24 over batches 7 and 10–15 (25,739 stills in 440 takeoffs). Nothing was re-decoded and no repo
script was edited. Scripts and text outputs are in `analysis-scripts/wobble/`; every number below names the script and
output file it comes from. The definitions were fixed in `prereg.txt` before any image metric, setting contrast or
exclusion check was computed.

## 1. Answer to the question

> "Do we have many outliers? It seems like sometimes if I catch a glare/moiré on my IPS panel the autofocus tends to
> wobble back and forth — anything like that noticed?"

- **Outliers: few that matter.**
  - 3 of 440 takeoffs are garbage (broken timing or a misdecode).
  - 3 stills disagree with the lens by 2 or more EXIF distance bins.
  - 379 box-on stills (151 takeoffs) have the strip reading clipped at an end.
  - 165 stills (74 takeoffs) have a one-quantum barcode timing glitch.
  - 40 takeoffs have the lens ≥ 40 mm off the AF box for 3+ stills; 29 of them are in batch 14, where they are mostly the known dart stalls.
  - Excluding the outliers leaves the batch-13 A/D equivalence unchanged. The batch-15 TS twig counts don't move at all. The batch-14 A/D stall lead gets weaker (section 8).
- **Wobble: yes, in flight, and it is mostly real lens movement. Not while perched.**
  - **Perched:** the lens holds still on the perched bird. Median SD 2.4–3.8 mm, which is the strip's noise floor. Only 2 of 312 perched sequences zig-zag, and both are strip-only (EXIF flat).
  - **In flight** (bird-sim2 erratic flights): about 0.4 short back-and-forth episodes per second of tracked flight. 53 % of takeoffs have at least one.
    - The lens-reported EXIF distance follows these zig-zag steps as closely as it follows ordinary moves (gain 0.81 [0.69, 0.92] vs 0.71 [0.68, 0.74]), so they are lens movement, not strip noise.
    - Two thirds coincide with the AF box flipping between head and body boxes, which happens 4–8 times per second. A fifth to a third start within 400 ms after a sharp depth reversal of the bird.
    - They cost sharpness: 52 % of episode stills are outside the depth of field vs 40 % of matched controls.
- **Glare/moiré: the wobble does not track them.**
  - The screen's pixel grid really is imaged, and aliases into moiré, but only where the screen plane is in focus. The grid amplitude is 15–34× higher in focus than out of focus.
  - It is strongest on the perched bird (2–6× the flight level), exactly where the lens is steadiest.
  - Wobble stills have *less* grid/moiré in the AF box than matched controls, and more defocus, including at the first still of an episode.
  - Per takeoff, moiré exposure does not predict wobble: the within-batch correlations are between −0.18 and +0.15, and none survives correction over 30 tests.
  - Glare/IPS glow (the black/white ratio of the barcode band) is flat across the screen and identical in wobble and control stills.
  - Wobble *is* 3.7× more frequent on the far side of the screen [2.5, 5.9]. That turns out to be depth-of-field scaling: in DOF units the far side is not worse (0.87 [0.80, 0.94]), and the EXIF-only reversal rate shows no far-side excess (1.16 [0.92, 1.51]).
  - **Reading:** moiré is a *symptom* of the screen plane being in focus. When the lens moves back and forth, moiré flashes on and off, which could make the two look linked in the viewfinder. The data show the lens movement comes first and is unrelated to how strong the moiré is.
- **Settings:** none of TS or A/D changes the wobble rate, jitter or EXIF reversal rate in the interleaved or alternating batches (13, 14, 15). The minimum detectable effects are listed in section 6.

## 2. Inventory

`inventory.py` → `inventory.txt`. The settings come from the exiftool values stored by af_bird.py. They were re-read independently from every raw with `exif_all.sh` and checked with `exifcheck.py` → `exifcheck.txt`: 25,781 files, 0 mismatches in TS, A/D, case or FocusDistanceLower.

| Batch | Page | Series (TS / A/D, Case Manual) | Takeoffs | Stills | Perched | Median z_head | DOF | Turn | Time order |
|---|---|---|---|---|---|---|---|---|---|
| 7 | bird-sim, straight, twigs in the TS part | 0/−2, 0/0, 0/+2, −2/0, +2/0 | 24, 43, 11, 14, 15 | 2,947 | 802 | 930–964 mm | 29–35 mm | −26.5 to −31.4° | sequential blocks: 0/−2, 0/0, 0/+2, −2/0, 0/0, +2/0 |
| 10 | bird-sim2 erratic | 0/−2 | 18 | 1,689 | 107 | 1,043 | 36.6 | −34.6° | one session |
| 11 | bird-sim2 erratic | 0/0, 0/+2 | 42, 9 | 4,781 | 225 | 967, 954 | 31.4, 30.6 | −33.9° | 0 then +2 |
| 12 | bird-sim2 erratic | 0/+2 | 33 | 3,124 | 250 | 894 | 26.8 | −32.4° | one session |
| 13 | bird-sim2 erratic | 0/−2, 0/+2, 0/0 | 26, 18, 11 | 5,100 | 330 | 907–910 | 27.8–28.1 | −27.4° | 9 interleaved runs |
| 14 | bird-sim2 darts | 0/−2, 0/+2 | 47, 45 (incl. split + QC) | 5,614 | 510 | 885, 888 | 26.3, 26.5 | −37.5° | 11 runs of 5–15 |
| 15 | bird-sim, slow/medium, twigs, in-camera JPEG M 6000×4000 | −2/0, +2/0 | 40, 44 | 2,484 | 570 | 808, 806 | 21.9 | −36.6° | alternating every ~2 flights (40 runs) |

- Everything is mirrored (flying away), with no hold mode, at f/1.4. Batches 7 and 13 have an f/1.6 block.
- Flight-type mixes are balanced within series. Batch 14 is darts only; batch 15 is slow/medium only.
- The old-page takeoffs (7, 15) are short: the box stays on the bird for only 0.2–0.4 s after takeoff. All the flight-wobble statistics therefore come mostly from bird-sim2 (493 box-on seconds, against 66 on the old page).

## 3. Definitions (pre-registered, `prereg.txt`)

- **Perched wobble:** at least 2 reversals of consecutive strip steps, each ≥ 10 mm (2× the ±5 mm floor), among ≥ 5 strip-ok pre-capture stills.
- **F1, fast zig-zag:** at least 3 consecutive flight steps of z_focus with alternating sign, each ≥ 10 mm, with the box on the bird. That is two reversals within about 100 ms.
- **F2, slow hunting:**
  - On a 3-still running median, a lens reversal is an extremum with ≥ 12 mm prominence on both sides.
  - It counts as unexplained if the head has no extremum of the same sign within ±5 stills (≥ 8 mm), and the box has none within ±3 stills (≥ 12 mm).
  - An F2 episode is at least 2 unexplained reversals within 500 ms.
- **EXIF corroboration:**
  - The lens-reported FocusDistance bin (35–70 mm wide) is lag-aligned to the strip (section 9.1).
  - CONFIRMED = it reverses inside the episode ±1 still. PARTIAL = it changes one way only. FLAT = it doesn't change.
  - "Demonstrable strip artefact" = FLAT although the strip predicts that the bin should have reversed.
- **Box switch:** af_box_rel crosses 0.8 body heights (head ↔ body box) between consecutive box-on stills.
- **Outlier classes O1–O7 and the exclusion rules X1/X2:** section 7 and `prereg.txt`.

## 4. Is there wobble, and is it the lens?

### 4.1 Perched: no

`wobble.py af` → `wobble_af.txt` (perched block); `extras.py` → `extras.txt` (1).

| | Batch 7 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|
| Takeoffs with ≥ 5 perched stills | 96 | 9 | 22 | 23 | 34 | 59 | 69 |
| Median SD of z_focus (mm) | 2.7 | 3.8 | 2.7 | 2.5 | 2.5 | 2.7 | 2.4 |
| 90th percentile of SD | 6.4 | 5.3 | 4.0 | 3.5 | 4.0 | 4.9 | 3.8 |
| Perched wobble (≥ 2 reversals ≥ 10 mm) | 2 | 0 | 0 | 0 | 0 | 0 | 0 |

- **Strip noise:** estimated from second differences of perched stills, it is 2.6–3.3 mm per still (`compare_est.txt`, perch_sig, estimator af).
- **Where the noise comes from:** the head's own depth jitters by ±4 mm while perched (see figure ex5). The strip moves with it, so part of the "noise" is the per-still homography, not the lens.
- **The 2 perched zig-zags** are (batch7, R52_1225…) and (batch7, R52_1482…): SD 5–6 mm, 3 reversals each, EXIF bin constant. They are strip-only, not confirmed as lens motion.

### 4.2 In flight: short episodes, common in erratic flight

`wobble.py af` → `wobble_af.txt`; `summary_rates.py` → `summary_rates.txt` (takeoff-bootstrap and Wilson CIs).

| | F1 per box-on s | F2 per box-on s | Takeoffs with any episode | With an EXIF-confirmed one | With a demonstrable strip artefact |
|---|---|---|---|---|---|
| bird-sim2 (10–14), 247 takeoffs, 493 s | 0.25 [0.21, 0.29] | 0.16 [0.13, 0.20] | 130 (53 % [46, 59]) | 51 (21 % [16, 26]) | 9 (4 % [2, 7]) |
| Old page (7, 15), 191 takeoffs, 66 s | 0.09 [0.03, 0.17] | 0 | 6 (3 % [1, 7]) | 1 | 0 |

Per batch, F1 runs 0.19–0.39 per s and the share of takeoffs with an episode 37–75 % (`summary_rates.txt`). Median episode amplitude: F1 21–31 mm, F2 18–51 mm.

### 4.3 Lens or measurement?

**Test 1: does the EXIF lens distance follow the zig-zag steps?** `exifgain.py af|cen` → `exifgain_*.txt`.

The EXIF gain is the slope of the EXIF bin change on the strip change, over steps ≥ 10 mm, with a takeoff bootstrap.

| Steps | Steps (n) | Takeoffs | EXIF gain |
|---|---|---|---|
| All | 6,341 | 392 | 0.72 [0.70, 0.75] |
| Continuing (no reversal next to them) | 5,408 | 385 | 0.71 [0.68, 0.74] |
| Alternating, outside episodes | 530 | 163 | 0.72 [0.61, 0.82] |
| **Inside F1 zig-zags** | 403 | 101 | **0.81 [0.69, 0.92]** |

- A strip artefact would give a gain near 0. The zig-zag steps are followed by the lens as fully as ordinary moves, in batches 10–14 alike (0.69–0.99 per batch).
- On the old page (batches 7, 15) EXIF follows the strip poorly even for ordinary steps (0.28–0.41), so EXIF can't adjudicate there.

**Test 2: episode-level concordance.** `concord.py` → `concord.txt`.

| | Strip predicts an EXIF reversal | EXIF CONFIRMED | PARTIAL | FLAT |
|---|---|---|---|---|
| F1 | 49 | 26 (53 %) | 19 | 4 |
| F2 | 29 | 19 (66 %) | 5 | 5 |

- **FLAT cases:** only 9 episodes are FLAT despite a predicted reversal; these are the demonstrable artefacts.
- **The remaining episodes stay inside one bin,** so EXIF can't say either way. That is 80 F1 and 50 F2 episodes, which are 60–65 % of all episodes.

**Test 3: estimator dependence.** `refocus.py`, `compare_est.py` → `compare_est.txt`; `persist.py` → `persist.txt`.

- **Fixed preferred positions:** af_bird's argmax reading piles up on fixed strip bins in every session (figure ex3). The per-bin pattern correlates 0.94–0.99 across batches 10–14 despite distance changes of 150 mm and turn changes of 10° (`flat.txt`). It is therefore the texture of the strip's dot pattern, not moiré (which would move with geometry).
- **Plateau hopping:** when the in-focus plateau is broad, the argmax hops between these bumps by 10–20 mm while the lens stays inside one EXIF bin. Example: (batch11, R52_7181–7186): readings 1,067/1,088/1,067/1,085/1,055 mm, head 1,058–1,068 mm, EXIF bin constant.
- **Centroid estimator:** this analysis's centroid of the flat-fielded profile removes the pile-up (unevenness 27–45 → 3–10). It does not lower the perched noise or improve EXIF agreement (`compare_est.txt`).
- **Effect on the episode counts:** with the centroid estimator, F1 falls from 129 to 86 and F2 from 79 to 64.
- **The vanishing zig-zags are still mostly real.** Those that vanish still have EXIF gain 0.71 [0.49, 0.95]; those that persist, 0.85 [0.70, 0.99]. The centroid mostly shrinks near-threshold amplitudes rather than removing fake episodes.

**Verdict.**
- In flight, the large majority of zig-zags are lens movement. The artefact share is bounded by the EXIF gain CIs at roughly ≤ 1/3 in the estimator-sensitive group and ≤ 15 % overall; 9 are proven artefacts.
- Perched, nothing to explain.

### 4.4 What drives the flight wobble

`boxswitch.py af` → `boxswitch_af.txt`; `wobble_af.txt`.

**Box flicker (head ↔ body):**
- 20–30 % of consecutive box-on steps are head ↔ body switches, a median 4.3–8.2 per box-on second per takeoff.
- At a switch the box depth jumps a median 9–12 mm; otherwise it moves 2–3 mm.
- The lens follows 26–51 % of a jump within 2 stills: correlation 0.2–0.4, same sign in 55–72 % of switches.
- Episodes coincide with switches: 89 of 129 F1 and 58 of 79 F2.
- The lens doesn't always follow. In figure ex6, (batch13, R52_7232–7239), the box flips every still while the lens stays on the head.

**After sharp depth reversals:**
- 40 of 129 F1 and 15 of 79 F2 start within 400 ms after a head depth reversal (rev.py definition).
- This is the known overshoot-then-lag behaviour (analysis-scripts/review-fresh/rev.py), listed here separately.

**Lens-only corrections:**
- Some EXIF-confirmed episodes have a steady box on the head and no nearby reversal.
- Example (figure ex2), (batch13, R52_5304–5314), A/D +2 dart: the lens runs 45 mm ahead, jumps 61 mm back, then settles.
- In (batch11, R52_9866–9875) (figure ex1), the lens hangs 30–90 mm behind, steps forward, falls back, then jumps 107 mm.
- These look like large-error corrections that overshoot, not steady hunting.

### 4.5 Cost

`onset.py` → `onset.txt` (c).
- Episode stills: 51.8 % outside ±DOF/2 (n 1,218), median |err| 16.0 mm.
- Matched controls: 40.1 % (n 2,227), median |err| 11.6 mm.

## 5. The glare/moiré hypothesis

Image metrics come from the full-size JPEGs of 5,991 sampled stills (`sample.py` → `sample.csv`; `imgmet.py` → img_sample.pkl, not copied):
- all 1,380 episode stills;
- 2 matched controls per episode still (same batch, box on, strip ok, nearest in z_focus, strip position and image position, from other takeoffs);
- 4 random box-on flight stills and 2 perched stills per takeoff;
- 76 outlier stills.

Metrics:
- **Monitor pixel-grid amplitude** at the expected pitch (2560 px across the screen, local pitch from the homography).
- **Chroma high-pass energy** (colour moiré and fringing).
- **Beat energy** at 6–30 px periods.
- **Contrast.**
- **Barcode-band black level:** large black areas, insensitive to focus; used as the glare/glow index.
- **Strip black level.**

These are measured in the AF box, at the eye, in the background above the bird, at 9 fixed background positions and along the band. Analysis: `imgan.py` → `imgan.txt`, `onset.py` → `onset.txt`, `position.py` / `position2.py` → `position*.txt`.

### 5.1 Moiré exists and appears only in focus (finding)

`imgan.txt` B.
- **Pitch at the AF box:** the grid pitch there is 2.0–2.6 px in the CR3 JPEGs and 2.1 px in JPEG M. On the far side it drops to 1.6–2.0 px, below the 2-px Nyquist limit, and to 1.2–1.7 px in JPEG M.
- **Grid amplitude and focus:** at fixed background positions, the grid amplitude is 15–34× higher when the patch is within ±DOF/2 than when it is > 4 DOF/2 away (CR3 batches). In JPEG M it is 5×.
- **Colour moiré and focus:** in content-free patches (contrast < 0.12), chroma energy is 6.6–13.3 ×10⁻³ in focus vs 4.3–5.1 defocused. It is largest at a pitch of 2.0–2.4 px.
- **Figure ex4:** resolved grid with colour fringes at the near side; nothing when 5 DOF/2 out of focus; a faint grid beyond resolution on the far side; diagonal colour bands in JPEG M.

### 5.2 Perched: maximum moiré, steady lens (finding)

`position.txt`, last block.
- **Grid amplitude:** in the AF box of perched stills it is 0.058–0.078 (bird-sim2) and 0.110 (batch 7). Flight controls: 0.013–0.036.
- **Why:** the screen plane is sharp at the bird, with median |err| 5–7 mm.
- **Lens:** the lens is steadiest exactly there (4.1). The per-takeoff correlation between perched grid amplitude and perched z_focus SD ranges from −0.32 to +0.30 across batches, with no consistent sign.
- **Figure ex5:** (batch13, R52_5087): 25 perched stills, pixel grid sharp on the bird, strip SD 3.8 mm, 0 EXIF bin changes.

### 5.3 Wobble stills vs matched controls

`imgan.txt` A, A2; `onset.txt` (a). The difference is episode minus controls, averaged per episode, with a takeoff-clustered bootstrap.

| Metric (AF box unless noted) | Control median | F1+F2 (184 episodes, 121 takeoffs) | EXIF-confirmed (50) | Onset still only (184) |
|---|---|---|---|---|
| Pixel-grid amplitude | 0.0267 | −0.0100 [−0.0142, −0.0059] | −0.0142 [−0.0199, −0.0088] | −0.0069 [−0.0135, −0.0005] |
| Chroma HF (colour moiré) | 0.0332 | −0.0004 [−0.0021, +0.0011] | −0.0025 [−0.0048, −0.0002] | −0.0007 [−0.0028, +0.0013] |
| Beat 6–30 px | 0.0151 | −0.0008 [−0.0018, +0.0002] | −0.0024 [−0.0037, −0.0010] | – |
| Grid at the eye | 0.0225 | −0.0082 [−0.0110, −0.0056] | −0.0107 | – |
| Band black level (glare) | 5.94 / 255 | +0.06 [−0.00, +0.13] | +0.02 | – |
| \|defocus at the box\| (DOF/2) | – | +0.43 [+0.31, +0.57] | +0.63 | +0.35 [+0.18, +0.53] |

- **Reading:** wobble stills are more defocused and therefore show less moiré, even at the first still of an episode. A limit cycle of "in focus → moiré → PDAF confusion → lens leaves" would need the onset still to be *more* in focus, with *more* grid, and it is the opposite.
- **Adjusted regression:** adjusting for |defocus| and batch (OLS, cluster bootstrap), the episode coefficient is:
  - chroma HF +0.0025 [+0.0011, +0.0040], about 7 % of the mean;
  - grid −0.0057 [−0.0097, −0.0024];
  - beat +0.0014 [+0.0004, +0.0023].
- The signs disagree between metrics and the linear defocus adjustment is crude, so this is at most a weak lead, not support.

### 5.4 Per-takeoff moiré exposure vs wobble

`imgan.txt` C.
- Method: Spearman correlation within batch between a takeoff's mean AF-box moiré/glare metrics (random box-on flight stills, 247 takeoffs) and its wobble rates, with a within-batch permutation.
- Result: 30 tests; |ρ| ≤ 0.18. The smallest p are 0.019 (beat vs EXIF reversals, ρ −0.18, the wrong sign for the hypothesis) and 0.040 (band black level vs F1 rate, ρ +0.15).
- None survives a Bonferroni threshold of 0.0017.

### 5.5 Screen position and distance

`position.txt`, `position2.txt`.

**Mm-threshold episodes by screen third:**
- Episode starts per 1,000 box-on stills: 18.2 in the far third, 18.3 in the middle, 5.0 in the near third.
- The far/near ratio is 3.65 [2.45, 5.94], stratified by batch. It stays when stills near box switches or head reversals are removed.

**The far side differs in several ways at once:**
- farther away (~1,000–1,120 mm vs 800–975);
- larger DOF (32–42 vs 22–32 mm);
- smaller bird (305–355 vs 356–434 px);
- aliased grid (pitch 1.7–2.2 vs 2.3–2.9 px);
- a steeper viewing angle.

**Strip-independent checks by the head's screen position:**
- EXIF bin reversal rate far/near: 1.16 [0.92, 1.51].
- Fast jitter far/near: 1.21 [1.12, 1.32] in mm, but **0.87 [0.80, 0.94] in DOF/2 units**.

**Reading:**
- The far-side excess is depth-of-field scaling: DOF ∝ z². The lens, and the strip's in-focus plateau, jitter more in mm but not relative to the DOF, and a fixed 10–12 mm threshold is crossed more often.
- The aliased far side is *not* worse relative to the DOF. At the far side the grid is actually *weaker* in the JPEG (5.1).

**Across sessions** (`extras.txt` (3)): median per-takeoff jitter is 5.6–7.8 mm (bird-sim2) but a constant 0.39–0.46 DOF/2. The exception is batch 14 at 0.57, darts at −37.5°.

### 5.6 Glare and IPS glow

`imgan.txt` D, `onset.txt` (b).
- **Black level:** the barcode band's black level is 2–7 of 255 across the screen. It is lower at both screen edges, which is vignetting at f/1.4.
- **Black/white ratio:** divided by the band's white level at the same column, it is 2.1–2.9 % everywhere, with no far-side glow.
- **Wobble vs control:** the ratio is identical in episode stills and others (24.35 vs 24.23 ×10⁻³).
- No glare patch or washout shows in any of the measured regions. The IPS off-axis glow this turn could produce is not visible in the recorded images at this exposure.

### 5.7 JPEG M (batch 15) vs CR3

**Moiré is stronger in JPEG M:**
- JPEG M (6,000 px) is downsampled in camera, so the grid pitch at the bird is 2.1 px and 1.2–1.7 px on the far side.
- The AF-box grid is 0.059 (vs 0.018–0.042 in CR3 bird-sim2) and chroma 0.043 (vs 0.030–0.037).
- The in-focus/defocused grid ratio is only 5× (vs 15–34×) (`imgan.txt` B, E).

**The strip reading is no worse:**
- Perched noise is 2.9 mm (vs 2.6–3.3) (`compare_est.txt`).
- The reading piles up on fixed bins as strongly as batch 7's CR3s (unevenness 237 in both), so the pile-up is a property of the old page's strip, not of JPEG.

**The camera's AF is unaffected by the file format:** it sees the sensor, not the JPEG, so JPEG M vs CR3 matters only for the measurement.

## 6. Wobble vs settings, distance and session

`wobrates.py af` → `wobrates_af.txt`, `wobrates_af_contrasts.csv`; MDE in `extras.txt` (2).

- Method: per-takeoff metrics; difference of means with a takeoff bootstrap; permutation stratified by flight type; 79 tests (Bonferroni threshold 0.0006).
- The MDE is about 2.8 SE at 80 % power.

| Contrast (B − A) | n | Fast jitter hf (mm) | Any F1 (share) | F1 per s | EXIF reversals per s | Perched SD (mm) |
|---|---|---|---|---|---|---|
| Batch 13 A/D −2 → +2 (interleaved) | 26/18 | −0.27 (MDE 1.2), p 0.43 | +0.00 (MDE 0.43) | +0.07 (MDE 0.28) | +0.25 (MDE 0.53), p 0.19 | +0.59 (MDE 1.6) |
| Batch 14 A/D −2 → +2 (blocks) | 45/45 | +0.22 (MDE 1.1), p 0.59 | +0.02 (MDE 0.25) | +0.01 (MDE 0.22) | +0.34 (MDE 0.60), p 0.12 | +0.13 (MDE 1.1) |
| Batch 15 TS −2 → +2 (alternating) | 40/44 | −0.71 (MDE 1.3), p 0.14 | +0.07 (MDE 0.15) | +0.12 (MDE 0.26) | −0.22 (MDE 0.89) | −0.04 (MDE 0.64) |
| Batch 7 TS −2 → +2 (sequential, twigs) | 14/15 | +1.1 (MDE 4.0) | +0.07 | +0.40 | −0.22 | **+2.3, p 0.004** (MDE 2.0) |
| Batches 10–12 A/D −2 → +2 (across sessions) | 18/42 | **−1.2, p 0.004** | −0.11 | −0.11 | +0.25 | −1.4, p 0.023 |

- **Within-session contrasts:** none shows an effect. EXIF-confirmed wobble, per takeoff: batch 13 3/26 vs 4/18 (p 0.42), batch 14 6/47 vs 7/45 (p 0.77), batch 15 0/40 vs 1/44 (`extras.txt` (5)).
- **The two nominal results are confounded:**
  - Batch 7 TS +2 perched SD comes from a sequential block and is a mean pulled up by a few takeoffs; the median is 3.9 vs 2.7 mm (`extras.txt` (1)).
  - Batches 10–12: A/D +2 was shot 150 mm closer. In DOF units the jitter is the same (0.40–0.46, section 5.5).
  - Neither passes Bonferroni.
- **Distance:** wobble in mm grows with distance through the DOF; in DOF units it does not (section 5.5).

## 7. Outliers

`outliers.py af` → `outliers_af.txt` (per batch and per setting, with worst takeoffs); `extras.txt` (4).

**Decode status:**
- 42 of 25,781 files have no code: 3 in batch 10 and 39 in batch 14 (burst ends and the corrupt takeoff).
- 1 misdecode: (batch14, R52_3918), fmt 4 inside a dart takeoff.
- Every other file decoded.

| Class | What | Stills | Takeoffs (of 440) | Where |
|---|---|---|---|---|
| O1 | Strip vs EXIF ≥ 2 bins apart (lag-aligned) | 3 | 3 | batch14 ×2, batch7 ×1. Lag-aligned agreement is otherwise 77–91 % same bin, rest ±1 bin |
| O2 | Strip reading clipped at an end (`edge`), box on | 379 | 151 | every batch; batch14 127 stills |
| O3 | No strip reading with the box on | 1 | 1 | batch11 |
| O4 | Barcode timing glitch (repeat or step back); jumps > 120 ms | 165 | 74 | batch13 28 takeoffs (76 stills); worst (batch14, R52_0149…) 24 + 7 jumps |
| O5 | Box on, lens ≥ 40 mm from the box for ≥ 3 stills, not after a reversal | 169 | 40 | batch14 29 (mostly the dart stalls), batch10 4, batch11 4, batch12 1, batch15 2 |
| O6 | Frozen box (known camera behaviour, F2) | – | 172 | old page 97 of 191; bird-sim2 75 of 249 |
| O7 | Garbage takeoff | – | 3 | (batch13, R52_8206…), (batch14, R52_0149…), (batch14, R52_3918) |
| – | Wobble episodes, demonstrable strip artefacts | 55 | 9 | batch12 3, batch14 6 (`concord.txt`) |

- **Rates per setting** (`outliers_af.txt`, `extras.txt` (5)) show no setting imbalance. The notable cases:
  - O5 in batch 14: 17/47 vs 12/45 (p 0.37).
  - O2 in batch 14: 19/47 vs 25/45 (p 0.21), more clipping at +2, as opus14 found.
  - O4 in batch 13: 12/26 vs 11/18 (p 0.37).
- **In short:** apart from the known frozen boxes and stalls, genuine outliers are rare. Strip/EXIF disagreement is 3 stills in 25,000, and garbage is 3 takeoffs. Clipped strip readings (1.5 % of box-on stills) and timing glitches (0.6 %) are the common ones, and both are already handled in the established analyses.

## 8. Do the established results survive the exclusions?

`sens.py` → `sens.txt`; `sens_detail.py` → `sens_detail.txt`.

**Exclusion sets:**
- **X1** (pre-registered) drops 5 takeoffs: batch13:14 (R52_4495, ≥ 20 % clipped), batch13:55, batch14:5 (R52_8559, ≥ 20 % clipped), batch14:11 and batch14:46.
- **X2** (pre-registered) also drops the 3 O1 stills and the 876 stills of episodes that are not EXIF-CONFIRMED.
- **X2b** (post hoc) drops only the stills of demonstrable-artefact episodes.
- **X3** (not pre-registered) drops every takeoff with any O4 glitch.

| Result | As established (V0) | X1 | X2 | Comment |
|---|---|---|---|---|
| Batch 13 A/D +2 − −2, in focus with the box on | −0.04 pts, 95 % [−4.55, +5.30], 90 % [−3.85, +4.29], equivalent | −1.15, 90 % [−4.63, +2.72], equivalent | −1.28, 90 % [−4.64, +2.59], equivalent | V0 reproduces AF-BATCH13-VALIDATION exactly. With the edge-fixed CSV: −0.70, 90 % [−4.17, +3.22] |
| Batch 13 mean \|err\| | −1.94 mm, 90 % [−3.89, −0.18], equivalent | −1.32, 90 % [−3.35, +0.23] | −1.26, 90 % [−3.29, +0.27] | still equivalent within ±5 mm. X3 keeps only 13/7 takeoffs and loses in-focus equivalence (power) |
| Batch 14 stall rate (opus14 rule P) | −2 14/44 vs +2 7/45, RD −16.3, p 0.085 | 13/43 vs 7/45, RD −14.7, p 0.13 | 11/43 vs 7/45, RD −10.0, p 0.30 | X2b: 13/43 vs 7/45. X3: 13/37 vs 6/38, p 0.067 |
| Batch 15 twig, first eligible crossing held | TS −2 29/40 vs +2 27/44, RD −11.1, p 0.36 | same | same | X3: 29/40 vs 26/42 |

**The batch-14 lead is threshold-fragile:**
- All 3 stalls lost under X2 are A/D −2 runs of exactly 5 stills.
- Takeoff 5 is X1's clipped takeoff, the first block of the day.
- In takeoffs 22 (R52_1274–1278) and 35 (R52_2658–2662), X2 removes 3 and 5 stills of the run, which belonged to PARTIAL/FLAT episodes without a predicted reversal. Those are not shown artefacts: EXIF simply can't resolve them.
- So X2 over-removes here. The demonstrable-artefact rule (X2b) keeps them.

**Conclusion:**
- Batch 13 equivalence: unchanged.
- Batch 15 twig counts: unchanged.
- Batch 14: the stall lead weakens from RD −16 to −10…−15 points. It was already only a lead (p 0.085) and remains one.

## 9. Method notes found on the way

1. **The EXIF focus distance lags the image by about 2 stills in CR3 bursts.** The best agreement is between EXIF of still i and the strip of still i−2 in batches 10–14, i−1 in batch 7 (−2 is nearly as good), and i in batch 15 (JPEG) (`exiflag.py` → `exiflag.txt`; all EXIF comparisons here use these lags). Any still-by-still EXIF check should shift by the lag. The batch-13/14 stall EXIF checks are unaffected (stalls last ≥ 5 stills).
2. **af_bird's strip argmax snaps to fixed bins.** The strip's dot texture gives some bins systematically higher sharpness (`flat.txt`). On flat-topped peaks the reading hops by 10–20 mm between those bins. The centroid of the flat-fielded profile (`refocus.py`) removes the pile-up. It is not more accurate on noise or EXIF agreement, but it is a better choice for mm-level step metrics. This is a lead for a pipeline option; af_bird.py was not changed.
3. **Per-still homography jitter moves z_head and z_focus together by a few mm.** Wobble metrics on focus_err (focus minus head) or on focus_u are cleaner than on z_focus alone.

## 10. Findings vs leads

**Findings** (tested, with CIs):
- **Perched:** no lens wobble. SD 2.4–3.8 mm, at the strip floor; 0 of 216 bird-sim2/batch-15 perched sequences zig-zag.
- **Flight:**
  - Frequent short zig-zags on erratic flights: 0.41 per box-on s; 53 % of bird-sim2 takeoffs.
  - They are lens movement: EXIF gain 0.81 [0.69, 0.92], equal to ordinary moves.
  - They are tied to head ↔ body box flicker (4–8 per s) and depth reversals.
  - They cost about 12 points of in-focus share on the affected stills.
- **Moiré:** it exists and is a function of focus on the screen plane (grid ×15–34 in focus). It is maximal when perched, where the lens is steadiest.
- **Moiré vs wobble:** wobble stills show less moiré and more defocus than matched controls, including at onset. Per-takeoff moiré exposure does not predict wobble.
- **Glare/IPS glow:** no measurable glare or glow difference between wobble and control stills.
- **Far side of the screen:** its apparent excess of wobble is DOF scaling (0.87 [0.80, 0.94] in DOF units; EXIF-only 1.16 [0.92, 1.51]).
- **Settings:** no TS or A/D effect on wobble within sessions (MDEs in section 6).
- **Outliers:** few. The batch-13 equivalence and the batch-15 twig counts are robust to excluding them.

**Leads** (not established):
- Chroma moiré slightly higher in episodes after adjusting for defocus (+7 %, CI excludes 0), contradicted by the grid and beat metrics.
- Batch 7 TS +2 perched jitter (p 0.004, sequential, fails Bonferroni).
- EXIF timing differs between in-camera JPEG and CR3 (lag 0 vs 2 stills).
- The batch-14 stall lead is fragile to exclusions at the 5-still threshold.

**Not testable here:**
- What the camera's dual-pixel AF sees: the JPEG is only a proxy for sensor aliasing.
- Glare from room lights at other camera positions.
- Wobble while perched but outside the pre-capture window (only the last ~0.5 s is recorded).

## 11. Example files and figures

All PNGs are in `analysis-scripts/wobble/`, made by `examples.py`. Files are keyed by (batch, file).

| Figure | What it shows |
|---|---|
| `ex1_real_zigzag_b11_R52_9869.png` | (batch11, R52_9866–9875), A/D +2 zigzag: the lens zig-zags 879 → 903 → 878 → 985 mm with the box on the head. The EXIF bin makes the same back-and-forth; the rectified strip shows the sharp band jumping |
| `ex2_real_overshoot_b13_R52_5307.png` | (batch13, R52_5304–5314), A/D +2 dart: the lens runs 45 mm ahead, jumps 61 mm back, then settles. EXIF confirms |
| `ex3_strip_hopping_b11_R52_7181.png` | (batch11, R52_7181–7186): a flat-topped strip peak whose argmax hops between fixed bumps while EXIF stays in one bin, plus the pile-up of readings on fixed bins in every session |
| `ex4_moire_in_focus.png` | Plain background at 3×: resolved grid with colour fringes in focus (batch11, R52_9182); nothing 5 DOF/2 out of focus (batch11, R52_9272); faint aliased grid on the far side (batch11, R52_6823); colour moiré in JPEG M (batch15, R52_5455) |
| `ex5_perched_moire_steady_b13_R52_5087.png` | (batch13, R52_5087): perched, pixel grid sharp on the bird, lens steady (SD 3.8 mm, 0 EXIF changes) |
| `ex6_box_flicker_b13_R52_7232.png` | (batch13, R52_7232–7239): the AF box flips head/body every still (box depth ±10–20 mm) while the lens stays on the head |

To look at a wobble yourself, also open (batch14, R52_2635–2638), which is EXIF-confirmed with no box switch. Demonstrable strip artefacts: (batch12, R52_2120–2123), (batch14, R52_2828–2831).

## 12. Reproduce

Run in `analysis-scripts/wobble/` (the intermediate pickles are rebuilt there; the image step reads about 6,000 JPEGs from the SSD and takes several minutes at 12 workers):

```
./exif_all.sh; python3 exifcheck.py > exifcheck.txt        # settings re-read from every raw (edit OUT in the .sh)
python3 inventory.py > inventory.txt
python3 stills.py; python3 flat.py > flat.txt; python3 refocus.py; python3 compare_est.py > compare_est.txt
python3 wobble.py af > wobble_af.txt; python3 wobble.py cen > wobble_cen.txt
python3 boxswitch.py af > boxswitch_af.txt; python3 exifgain.py af > exifgain_af.txt; python3 exifgain.py cen > exifgain_cen.txt
python3 exiflag.py > exiflag.txt; python3 concord.py > concord.txt
python3 persist.py > persist.txt; python3 wobrates.py af > wobrates_af.txt; python3 outliers.py af > outliers_af.txt
python3 summary_rates.py > summary_rates.txt; python3 twig15.py; python3 sens.py > sens.txt; python3 sens_detail.py > sens_detail_full.txt
python3 sample.py; python3 imgmet.py sample.csv img_sample.pkl -j 12
python3 imgan.py > imgan.txt; python3 onset.py > onset.txt; python3 position.py > position.txt; python3 position2.py > position2.txt
python3 extras.py > extras.txt; python3 examples.py .
```

`show.py BATCH FILE [n_before n_after]` prints the still-by-still record (head, box, strip, centroid, lag-aligned EXIF) around any file.
