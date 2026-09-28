# Validation of AF-WOBBLE-OUTLIERS.md (focus wobble, glare/moiré, outliers)

Review of 2026-09-24. I re-derived every number used here with my own code, written from the definitions in
`prereg.txt` and the report text, not from the analyst's scripts. The analyst's scripts and outputs in
`analysis-scripts/wobble/` were used only to diff results.

- **My scripts and outputs:** `analysis-scripts/valwob/` (run in the scratchpad
  `<scratch>/valwob/`, then copied).
- **Pipeline code I did use:** from the repo's `af_bird.py`, only `read_cr3` (to read the embedded JPEG and the CR3
  header) and `apply` (the homography). The undocumented float tag 0x4058 was read the way `field/meta.py` reads it
  (word 1 as float32); `field/` was not edited.
- **Data:** batches 7 and 10–13 from `bird_edgefix_frames.csv`, batches 14 and 15 from `bird_frames.csv`. For the
  batch-13 V0 re-runs I used the pre-fix batch-13 `bird_frames.csv`, as the original analyses did.
- **Load:** the image steps read 1,959 JPEGs for the metric sample, 24 for its sanity check and 105 for the glare
  images, from the SSD with 4 workers under `nice`, because another agent was using the CPU.
- **Nothing edited:** no repo script or findings file was changed.

## 1. Verdict table

| # | Claim | Ruling | Key evidence (script → output) |
|---|---|---|---|
| 1 | Perched: no wobble; SD 2.4–3.8 mm; 2/312 zig-zags, both strip-only | **CONFIRMED**, narrower scope | Reproduced exactly: SD 2.45–3.76 mm, 2/312, both EXIF-constant. The perched windows are mostly 5–7 stills (≈0.2 s), so only fast zig-zag is tested. The SD is at the strip floor only in those short windows. 25/312 perched sequences show EXIF bin reversals, mostly bin-edge dithering; the report doesn't mention them (`claim1.py` → `claim1.txt`, `claim2b.txt` (a2)) |
| 2 | In flight: wobble in 53 % of takeoffs, 0.41 episodes/s, real lens motion (EXIF gain 0.81; 26/49, 19/29 confirmed) | **CONFIRMED** (stronger than claimed); rates depend on the definition | Episode detector reproduced exactly (208 episodes, 130/247, 0.41/s). New evidence: the EXIF gain flips sign at odd lag offsets, which is the signature of a real period-2 oscillation. 119/119 EXIF moves during zig-zag steps go the strip's way. Strip-artefact share ≤ 7 % from the bracket, and about 0 from the fine float tag 0x4058, whose own values alternate in 63 % of F1 windows vs 11 % elsewhere (section 8.1). Caveats: 53 % is 31–62 % over thresholds of 20–8 mm, and F1/F2 overlap, so there are 0.36 distinct events/s (`claim2.txt`, `claim2b.txt`, `artbound.txt`, `misc.txt`, `tagalt.txt`) |
| 3 | 2/3 of episodes coincide with head↔body box flips (4–8/s); lens follows 26–51 %; 19–31 % start ≤ 400 ms after a depth reversal | **WEAKENED** | The flicker is real: box sizes are bimodal, 7.0 flips/s. The lens does follow about 35–45 % of the jump (EXIF agrees). But the coincidences are near chance. F1 73 % with a flip vs 63 % for random windows of the same length (+10 pts [3, 17]). F2 73 % vs 77 % (−3 [−15, +6]). After a reversal: F1 33 % vs 25 %, F2 19 % vs 16 %. So neither flicker nor reversals are shown to drive the wobble (`claim3.py` → `claim3.txt`) |
| 4 | No glare/moiré link | **CONFIRMED on new evidence**; the report's main evidence is circular | The matched controls were not matched on defocus. Grid amplitude is a focus measure (×44 in my metric), so "wobble stills show less moiré" only restates "wobble stills are defocused". A focus-conditioned hazard test, which the report lacks, also finds no link: in-focus stills before an onset have the same grid as in-focus controls (+9 % [−7, +26]). The onset hazard is *lower* in focus (ratio 0.51 [0.40, 0.66]). Median-rectified screens show no glare in any batch. The report's glare index is flare-limited and can't see IPS glow (`imgv.py`, `imgan_v.py` → `imgan_v.txt`, `hazard.txt`, `glare.txt`, `glare_montage.png`) |
| 5 | Outliers few; no setting imbalance; batch-13 equivalence and batch-15 twig unchanged; batch-14 stall lead 14/44 vs 7/45 → 13/43 (p 0.13) / 11/43 (p 0.30) | **CONFIRMED** for the numbers; **WEAKENED** for the X2 reading | All counts reproduce (O1 is 2, not 3, at the correct lag). The batch-14 X2 drop is an artefact of the rule: X2 deletes the stall stills themselves, because a stall with a catch-up is flagged as a zig-zag and EXIF can't "confirm" a one-way move. It isn't outlier removal. X1 (p 0.13) is the honest fragility statement (`outl.txt`, `stall.txt`, `sens13_15.txt`) |
| 6 | EXIF FocusDistance lags the image by ~2 stills in CR3 (1 in batch 7, 0 in batch-15 JPEG); stall EXIF checks unaffected | 2-still lag **CONFIRMED**; batch-7/15 exceptions **REFUTED**; stall checks **CONFIRMED** | The lag is the same in *every* batch, CR3 and JPEG M alike: 2.0 stills for the FocusDistanceLower/Upper bracket and 2.5 for the float tag 0x4058, which is sampled about half a frame later. The exceptions come from `exiflag.py` scoring all lags with a lag-0 fit. With the lag applied, the stall EXIF agreement stays at a median of 100 %; with the float tag every stall run agrees in ≥ 90 % of its stills (`lag.txt`, `samebin.txt`, `stall.txt`, `taglag.txt`, `taggain.txt`) |
| – | Far-side wobble excess is DOF scaling | **CONFIRMED** | With a DOF-scaled step threshold the far/near ratio is 1.02 (`position.txt`) |
| – | Settings (TS, A/D) don't change wobble | **CONFIRMED as "no effect of about doubling or more"** | Within-session differences are near 0. The MDE is ≈ 0.3 episodes/s, about 100 % of the base rate (`settings.txt`) |
| – | Old page: "EXIF follows the strip poorly (0.28–0.41), can't adjudicate" | **REFUTED** | At the correct lag the gain is 0.63 in batch 7 and batch 15 (`misc.txt`) |
| – | Lead: EXIF timing differs between in-camera JPEG and CR3 | **REFUTED** | Same lag for both tags in CR3 and JPEG M (`lag.txt`, `samebin.txt`, `taglag.txt`) |
| – | 9 "demonstrable strip artefacts" (bracket FLAT although a reversal was predicted); ex3 "strip hopping" | **REFUTED** | The float tag moves 17–37 mm in every one of the 9 and alternates in 8. Ex3 zig-zags in the float by 10–14 mm; the strip roughly doubles it (`tagart.txt`) |

## 2. The user's question, answered

> "Do we have many outliers? … if I catch a glare/moiré on my IPS panel the autofocus tends to wobble back and forth —
> anything like that noticed?"

- **Outliers: few.**
  - 3 garbage takeoffs of 440.
  - 2 stills where the strip and the lens disagree by ≥ 2 EXIF bins.
  - About 1.5 % of box-on stills have a clipped strip reading, and 0.6 % have a timing glitch.
  - Excluding them changes nothing that was established.
- **Wobble: yes, it is real, and it is in flight, not while perched.**
  - The lens really steps back and forth on erratic flights. The lens-reported distance moves with the zig-zags
    every time it moves at all.
  - A finer, undocumented lens-distance tag (0x4058) shows the same back-and-forth, at about the size of an ordinary
    tracking step.
- **Monitor: it isn't the cause.**
  - The moiré you see is the monitor's pixel grid, and it shows wherever the screen plane is in focus.
  - The monitor is turned, so some band of it is always in focus. When the lens steps, that band slides, and the
    moiré seems to flash.
  - In the data, wobble starts more often when the AF box is out of focus, not when it is in focus with strong moiré.
  - Among in-focus moments, stronger moiré doesn't make a wobble more likely.
  - No glare or reflection is visible on the screen in any batch.

## 3. Claim 1: perched

`build.py` → `S.pkl`; `claim1.py` → `claim1.txt`; `claim2.py` / `claim2b.py` → `claim2.txt` (a), `claim2b.txt` (a2).

**What reproduces:**

| | 7 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|
| Sequences with ≥ 5 perched strip-ok stills | 96 | 9 | 22 | 23 | 34 | 59 | 69 |
| Median SD (mm) | 2.72 | 3.76 | 2.68 | 2.51 | 2.46 | 2.74 | 2.45 |
| Zig-zags (≥ 2 reversals ≥ 10 mm) | 2 | 0 | 0 | 0 | 0 | 0 | 0 |

- **The two zig-zags:** (batch7, R52_1225…) and (batch7, R52_1482…). Their EXIF bin is constant over the whole perched
  sequence at either lag, so they are strip-only, as claimed. The fine float tag agrees: at the lag its steps (−1, −2,
  +7, −5 mm) don't follow the strip's −11/+11/−12/+11 mm (`taggain.txt` (e)).
- **The float tag while perched:** SD 0.9–3.1 mm per sequence (median by batch), below the strip's 2.5–3.8 mm. The lens
  moves by 1–3 mm while perched, and part of the strip's SD is strip noise (`taglag.txt` (3)).
- **Against the flight rate:** there is no fast zig-zag in 720 perched four-still windows (bird-sim2). The flight rate
  would predict 6.7 (Poisson P(0) = 0.001), so perched is genuinely steadier than flight, not just shorter.

**What the claim leaves out:**
- **The windows are short.** 274 of the 312 perched sequences have 5–7 stills (≈ 0.17–0.23 s; median 5–6). This is
  less than the report's "last ~0.5 s". Slow perched hunting is therefore essentially untested.
- **The 38 longer sequences (8–59 stills) are less steady.**
  - Their SD is 3.9–4.2 mm, not 2.5 mm, with a median range of 16–18 mm (maximum 31 mm, batch12 R52_2809).
  - The lens-minus-head SD is 2.8–3.8 mm, vs 1.1 mm in the short windows.
  - That is a few mm of slow drift relative to the bird, far inside DOF/2 (11–18 mm). It is not wobble, but it is
    not "the noise floor" either.
- **The noise-floor argument is partly circular.** The 2.6–3.3 mm floor was estimated from the same perched stills
  whose SD it is said to explain.
- **EXIF bin reversals while perched:** 25 of 312 sequences (8 %) show one (lag-aligned). This is in `wobble_af.txt`
  but not in the report.
  - In 56 % of them the strip-predicted distance sits within 5 mm of an EXIF bin edge (20 % in the others), and the
    strip range is a median 10 mm.
  - So most are bin-edge dithering: a few mm of lens motion across an edge.
  - The share rises to 13–22 % in the longer windows, which fits the slow drift above.

**Ruling: CONFIRMED** for "no fast zig-zag perched". The SD / noise-floor wording holds only for ~0.2 s windows.

## 4. Claim 2: the flight wobble is real lens motion

`episodes.py` → `ep.pkl`, `fl.pkl`; `claim2.py`, `claim2b.py`, `artbound.py`, `misc.py`.

**Reproduction.** My detector, written from the pre-registration text, finds the same 208 episodes as the analyst:
- the same per-batch F1/F2 counts;
- 130 of 247 bird-sim2 takeoffs;
- 202 episodes in 493 box-on seconds = 0.41/s.

**The quantisation question.** Could argmax hopping between fixed strip bins (10–20 mm on flat peaks) manufacture
zig-zags? It can: (batch11, R52_7181–7186) is a genuine example. The strip reads 1067/1088/1067/1085/1055 mm, the head
is at 1058–1068 mm, and the EXIF bin stays constant. But such cases are a small minority. Four tests show it.

1. **The lag-parity test** (new, and decisive).
   - An F1 zig-zag alternates every still, so a real oscillation must correlate with the EXIF distance positively at
     the true lag and negatively at ±1 still from it.
   - A strip artefact correlates with nothing.

   | EXIF lag (stills) | −5 | −4 | −3 | **−2** | −1 | 0 | +1 |
   |---|---|---|---|---|---|---|---|
   | Gain, F1 steps (384) | +0.14 | +0.16 | −0.27 | **+0.81** | −0.32 | +0.16 | +0.05 |
   | Gain, ordinary continuing steps (3,807) | +0.35 | +0.40 | +0.53 | **+0.74** | +0.40 | +0.35 | +0.31 |

   This is exactly the period-2 signature. The EXIF values come from the lens encoder in the maker notes; `af_bird.py`
   never uses them to read the strip, so the two are independent.
2. **Sign agreement.** In 119 of the 384 F1 steps the lag-aligned EXIF bin changes, and all 119 change in the strip's
   direction (ordinary steps: 1,084 of 1,085). By step size, the smallest steps (10–15 mm) have gain 0.85 [0.46, 1.31],
   the same as ordinary steps of that size (0.84).
3. **Artefact bound.** A step where the lens didn't move can't change the EXIF bin. So the share of F1 steps with an EXIF
   change, relative to ordinary steps matched on batch, step size and depth tercile (EXIF bins widen with distance),
   bounds the artefact share.
   - Ratio 1.15 [0.93, 1.41], so at most ~7 % of F1 steps are strip artefacts.
   - On the far side, where plateaus are broadest, the ratio is 1.34 [0.89, 1.85].
4. **Episode-level concordance at the true lag** (my strip-to-EXIF fit is refitted at the lag, bird-sim2 only).
   - When the strip predicts an EXIF bin reversal, EXIF confirms 27/45 F1 and 18/24 F2 episodes (60 %, 75 %). The
     analyst had 26/49 and 19/29.
   - The same episodes are confirmed only 7–21 % of the time with a deliberately misaligned EXIF (lag +3 or −7).
   - Ordinary non-episode windows with a predicted reversal are confirmed 44 % of the time.
   - So wobble episodes are confirmed at least as often as ordinary lens moves.

**On circularity.** The EXIF classification uses only the lens-reported distance, which is independent of the strip.
The predicted reversal uses the strip, but only to decide whether EXIF *could* resolve the move. Neither makes a
confirmation more likely.

**Caveats on the rates:**
- **They depend on the threshold.** Takeoffs with an episode: 62 / 53 / 44 / 38 / 31 % at 8 / 10 / 12 / 15 / 20 mm. F1
  count: 180 → 123 → 78 → 48 → 18.
- **Overlap:** 15 of the 79 F2 episodes overlap an F1 episode. Distinct events are 177, i.e. 0.36 per box-on second,
  not 0.41.
- **Size:** 10 mm is below DOF/2 (11–18 mm), but 93 % of F1 episodes contain a step ≥ DOF/2, so most are visible.
- **Cost:** episode stills are outside the DOF 52 % of the time. Non-episode usable stills in the same batch × depth
  stratum are outside 35 % of the time (the analyst's matched controls: 40 %). Median |err| is 16.4 vs 9.7 mm. The
  report's 52 % vs 40 % is a still-level count without a CI; the sign is solid.

**The fine float tag agrees** (section 8.1):
- Its own values alternate (≥ 2 alternations of ≥ 3 mm) in 63 % [56, 72] of F1 episode windows, against 11 % in other
  box-on flight windows and 11 % perched.
- Its step size inside F1 windows is 0.57 × the strip's (median 11 vs 18 mm), the same ratio as for all 10–30 mm strip
  steps (0.62).
- It also moves 17–37 mm in each of the analyst's 9 "demonstrable strip artefacts".

**Ruling: CONFIRMED.** The in-flight zig-zags are lens motion. The strip-artefact share is ≤ 7 % from the bracket and
about 0 from the float tag. The strip does exaggerate small zig-zags on flat plateaus (ex3: about 2×). Quote the rates
with their threshold.

## 5. Claim 3: head↔body box flicker

`claim3.py` → `claim3.txt`; `swset.py` → `swset.txt`.

**The flicker is real.**
- `af_box_rel` is bimodal among box-on flight stills. 10,371 have 0.4–0.7: the fixed 192-px eye/head box, used in
  more than half of box-on stills. 23 (0.2 %) have 0.7–0.9. The rest have 0.9–2.5: body boxes of 418–640 px.
- Crossing 0.8 is therefore a discrete box change, not threshold noise.
- Switches occur in 24 % of consecutive box-on pairs, 7.0 per box-on second.

**The lens partly follows.**
- Over the switch step and the next one, the strip moves 0.44 × the box-depth jump (head-corrected). The lag-aligned
  EXIF moves about 0.35 ×.
- A 10–15 mm jump therefore moves the lens about 5 mm, well inside DOF/2. Figure ex6 (batch13, R52_7232–7239) shows the
  box flipping every still while the lens tracks the head smoothly; I checked it still by still.

**The coincidences are mostly chance.** For each episode I drew 200 random windows of the same length from box-on flight
in the same takeoff:

| | Observed | Chance | Excess [95 % CI] |
|---|---|---|---|
| F1 with a box flip in the window | 90/123 = 73 % | 63 % | +10 pts [+3, +17] |
| F2 with a box flip | 58/79 = 73 % | 77 % | −3 [−15, +6] |
| F1 starting ≤ 400 ms after a head reversal | 40/123 = 33 % | 25 % | +7 [0, +15] |
| F2 starting ≤ 400 ms after a head reversal | 15/79 = 19 % | 16 % | +3 [−4, +9] |

- With 7 flips per second, a 4–8-still window almost always contains a flip. The report's "two thirds coincide" is
  about what chance gives, and its "What drives the flight wobble" section has no baseline.
- The only excess over chance is a modest one for F1.
- **What does predict an onset is being out of focus** (section 6.2). Wobble is part of the correction dynamics when
  the lens is already off, not a reaction to the flicker.
- TS and A/D don't change the flip rate: batch 13 +0.3/s [−1.3, +1.9], batch 14 −0.4 [−1.6, +0.9], batch 15 TS
  +1.7 [−0.6, +3.7].

**Ruling: WEAKENED.** The flicker is real and the lens follows ~40 % of it. That it drives the wobble is not shown.

## 6. Claim 4: glare and moiré

### 6.1 Is the report's evidence able to test the hypothesis?

- **The matched controls weren't matched on defocus.** `sample.py` matches on z_focus/10 mm, strip u/0.03 and eye
  position/400 px. The residual imbalance of +0.43 DOF/2 in the report's own table shows this.
- **Grid amplitude is a focus measure.** My metric (below) gives 0.0131 within ±DOF/4 against 0.0003 beyond 4 DOF/2,
  a ×44 contrast. So "wobble stills have less grid" is the same fact as "wobble stills are defocused". Under a
  moiré-trigger hypothesis the episode stills would be defocused too, because the lens has left. This comparison
  cannot tell the two apart.
- **The adjusted regression is a conditioning trap.** It adjusts for |defocus| measured *during* the episode, which
  is a consequence of the wobble, and does it linearly on a strongly non-linear relation. Its mixed signs (grid −,
  chroma +, beat +) are uninterpretable. The analyst called it "at most a weak lead"; it is not even that.
- **The onset-still analysis is the right idea but incomplete.** It shows the onset still is already more defocused.
  A trigger would, however, act 1–3 stills *before* the first step (the AF loop latency is of that order; the EXIF
  lag alone is 2 stills). It also needs an in-focus comparison.
- **The per-takeoff exposure test is weak.** Each takeoff's moiré mean comes from only 4 random stills. The 30 tests
  are correctly Bonferroni-corrected, but weak power makes a null uninformative.
  - I checked whether moiré exposure (which rises with how often the box is in focus) is confounded with wobble.
  - The within-batch Spearman ρ of per-takeoff in-focus share vs episode rate is −0.58 (batch 10, n 18) and −0.10…+0.10
    elsewhere (`tkcorr.txt`).
  - So that confound is small, and the test's main limit is noise.

### 6.2 My test: focus-conditioned hazard

`imgv.py` → `img_sample.csv`, `img_metrics.pkl`; `imgan_v.py` → `imgan_v.txt`; `hazard.py` → `hazard.txt`.

**Sample** (bird-sim2, box on, strip ok, flight), 1,979 stills:
- the stills at positions a−3, a−2, a−1 and the onset a of all 202 episodes;
- 1,100 random controls at least 8 positions away from any episode;
- 80 perched stills.

**Metric** (my own): a 128-px luminance patch at the AF box centre of the full-size JPEG.
- **Grid SNR:** log10 of the 2-D power at the monitor pixel grid's reciprocal-lattice vector, predicted from the
  homography (2560 px across the canvas) and folded into the Nyquist square when aliased, over the median power of
  the same-radius ring.
- **Grid amplitude:** the same peak over mean luminance.
- **Chroma high-pass RMS.**

**Sensitivity.** Median grid SNR is 3.19 / 2.80 / 2.53 / 1.41 / 0.81 at |defocus| < 0.5, 0.5–1, 1–2, 2–4 and > 4 DOF/2.
Perched stills: 3.14. The metric sees the grid clearly whenever the box is in focus.

**Results.**
1. **Wobble starts from defocused states.**
   - Share of stills in focus at the box: 53 / 55 / 45 / 40 % at a−3 / a−2 / a−1 / onset, vs 68 % for controls.
   - Over all 13,538 non-episode usable stills, the hazard of an onset within the next 3 stills is 2.8 % at
     |defocus| < 0.5, then 3.5 %, 4.5 % and 8.6 %, and 11.1 % beyond 4 DOF/2.
   - In-focus / out-of-focus hazard ratio: 0.51 [0.40, 0.66], takeoff bootstrap.
   - A moiré trigger, which needs the screen at the box in focus, predicts the opposite.
2. **Among in-focus stills, moiré strength doesn't matter.** Cases are pre-onset stills a−3…a−1 (304 stills,
   93 takeoffs) against 749 in-focus controls, stratified by batch × position tercile × |defocus| bin:

   | Metric | Difference [95 % CI] |
   |---|---|
   | Grid SNR | +0.05 [−0.06, +0.17] log10 |
   | Grid amplitude | +0.0011 [−0.0008, +0.0031] = +9 % [−7, +26] of the control median |
   | Chroma | −0.0027 [−0.0056, +0.0006] |

   - The onset share is flat across in-focus grid terciles: 27 / 29 / 30 %.
   - The aliased zone (grid pitch < 2 px, true moiré beats; 51 % of the far tercile) is not worse: 24 % vs 30 %.
3. **The unconditional comparison reproduces the report's direction.** Pre-onset stills have −0.17 log10 grid and
   +0.40 DOF/2 defocus. This confirms that the report's result is the focus effect.

### 6.3 Glare and IPS glow

`glare.py` → `glare.txt`, `glare_montage.png`.

**What I did.** For every batch I rectified 15 stills spread over the session to screen coordinates and took the
per-pixel median, which removes the moving bird. Static glare (a lamp or window reflection) or IPS glow would survive
the median.

**What the images show:**
- No reflection or bright patch in any batch.
- The page background falls smoothly towards the far edge to about half its brightness, from IPS viewing-angle
  fall-off plus vignetting at f/1.4.
- The barcode black level is 1–8/255, lowest at both edges (vignetting).

**The report's glare index is not sensitive to IPS glow.** It is the barcode band's black/white ratio, 2.1–2.9 %.
That floor comes from lens veiling flare and the JPEG black level, well above an IPS panel's native black (~0.1–0.3 %
of white). IPS glow would disappear in it, though a lamp reflection (tens of levels) would show. IPS glow only affects
black content anyway (the band and the strip). The bird flies over a mid-tone green background, so glow can't reach
the AF box.

**Ruling: CONFIRMED** (no moiré or glare link), on the focus-conditioned test and the glare images. The report's own
evidence (matched stills, adjusted regression) should be retired as circular.

## 7. Claim 5: outliers and sensitivity

`outl.py` → `outl.txt`; `stall.py` → `stall.txt`; `sens13_15.py` → `sens13_15.txt`.

**Outlier classes.** My independent counts:

| Class | What | Count |
|---|---|---|
| O1 | Strip vs EXIF ≥ 2 bins | 2 stills (batch14 R52_0305, R52_2069) |
| O2 | Strip reading clipped at an end | 380 stills in 152 takeoffs |
| O3 | No strip reading with the box on | 1 |
| O4 | Timing glitch | 165 stills in 74 takeoffs |
| O5 | Lens ≥ 40 mm from the box for ≥ 3 stills | 169 stills in 40 takeoffs, 29 in batch 14 |
| O7 | Garbage takeoff | 3 (batch13:55, batch14:11, batch14:46) |

- X1 selects the same 5 takeoffs as the analyst.
- The analyst's third O1 still (batch 7) disappears at the correct 2-still lag (section 8).
- **No setting imbalance:** the smallest p is 0.30 (batch 14 O2: −2 20/47 vs +2 25/45).
- **O5 is circular:** "lens far from the box for ≥ 3 stills" *is* the stall phenomenon. That is why batch 14 dominates.
  It is reported but not excluded, which is correct.
- **The report's "demonstrable strip artefacts" row (9 episodes, 55 stills) is not an outlier class.** The float tag
  shows real lens moves in all 9 (section 8.1).

**Sensitivity (all reproduced):**

| | V0 | X1 | X2 |
|---|---|---|---|
| Batch 13 in-focus, +2 − −2 (90 % CI) | −0.04 [−3.88, +4.32] | −1.15 [−4.52, +2.66] (edge-fixed CSV) | −1.13 [−4.63, +2.67] |
| Batch 13 mean \|err\| (90 % CI) | −1.94 [−3.96, −0.22] mm | −1.32 [−3.24, +0.16] mm | (not re-run) |
| Batch 14 stall rule P | 14/44 vs 7/45, p 0.085 | 13/43, p 0.13 | 11/43, p 0.30 |
| Batch 15 twig first crossing held | 29/40 vs 27/44 | 29/40 vs 27/44 | 29/40 vs 27/44 |

- Batch 13: equivalent within ±5 in every variant.
- Batch 15: unchanged in every variant. Only 5 batch-15 episode stills fall inside a twig occlusion.

**How to read the batch-14 drop.**
- **X1 → 13/43** removes takeoff 5 because ≥ 20 % of its box-on stills are clipped. The clipping happens where the bird
  itself sits at the strip's near end (z_head 739–771 mm). Its stall run (R52_8623–8627) is all `ok`, lies 56–73 mm
  behind, and is EXIF-confirmed.
  - This is a fair robustness check: the lead depends on single takeoffs.
  - It is not evidence that the stall was an outlier.
- **X2 → 11/43 is an artefact of the rule.** It removes "stills of episodes that are not EXIF-CONFIRMED".
  - In takeoff 35 the stall run R52_2658–2662 is *itself* the flagged F1 zig-zag. The strip reads 792, 779, 834, 824,
    848 mm (head 839–905): lens behind, then catching up with small back-steps. The lag-aligned EXIF moves one way,
    850 → 895, so it can only be PARTIAL.
  - In takeoff 22 the run lies inside an F2 window.
  - X2 therefore deletes the phenomenon being measured. The analyst says as much ("X2 over-removes"), but the
    summary still lists 11/43 (p 0.30) as a weakening. It should be dropped.
- **Not reported:** batch 13's own stall count depends on the CSV. It is 4/26 vs 0/18 with the pre-fix CSV and 2/26 vs
  0/18 with the edge-fixed CSV, because near-end clipped stills now break runs.

**Ruling: CONFIRMED** for the numbers; **WEAKENED** for the X2 part of the batch-14 reading.

## 8. Claim 6: the EXIF lag

`lag.py` → `lag.txt`; `samebin.py` → `samebin.txt`; `misc.py` (i); `stall.py`.

**Method.** For each lag L, I paired the EXIF of still k with the strip of still k+L. I then refitted the
fd ~ z_focus line *at that lag* and scored it three ways: the residual SD, a fit-free correlation of 3-still changes,
and the share of stills in the same EXIF bin.

| Batch | Best lag, residual SD (parabolic) | 3-still-change correlation at −2 / −1 / 0 | Same bin at −2 / −1 / 0 |
|---|---|---|---|
| 7 (CR3, old page) | −2 (−2.09) | 0.78 / 0.67 / 0.51 | 0.911 / 0.887 / 0.849 |
| 10–14 (CR3) | −2 (−1.97 … −2.04) | 0.65–0.84 / 0.56–0.74 / 0.43–0.61 | 0.879–0.904 / 0.763–0.847 / 0.639–0.784 |
| 15 (JPEG M) | −2 (−1.88) | 0.83 / 0.74 / 0.61 | 0.858 / 0.805 / 0.769 |

**The lag.**
- It is 2 stills (≈ 67 ms at 30 fps) in every batch. The frame interval is 33 ms in all of them, including batch 15.
- A cross-check against ground truth agrees: in bird-sim2 the strip lags the head by about 1.5 stills and the EXIF by
  about 3.5, a 2-still difference.

**Why the analyst got 1 and 0.** `exiflag.py` scores every lag against `fd_pred` from `stills.py`, which is a single
fit made at lag 0. That fit is attenuated toward lag 0, and on the old page's slow, smooth flights this bias wins.

**Consequences:**
- The lead "EXIF timing differs between JPEG and CR3" is refuted.
- On the old page EXIF follows the strip with gain 0.63, not 0.28–0.41, so it can adjudicate there.
- Batch 15's same-bin agreement is 86 %, not 77 %.
- The batch-7 O1 still disappears.
- None of the bird-sim2 conclusions change.

**Earlier "stalls confirmed by EXIF" claims.** Share of stall stills whose EXIF bin is closer to the strip than to the
head, lag 0 → lag-aligned:
- **Batch 13 (4 runs):** 83–100 % → 100 %.
- **Batch 14 (21 runs):** median 1.00 → 1.00; minimum 0.67 → 0.50 (one run, batch14:42).
- **Where it moves:** at lag 0 the first two stills of each run were the weak ones (75–81 %); with the lag they agree
  100 %. A few run *ends* drop slightly, because the lagged EXIF already shows the catch-up.
- AF-BATCH13-VALIDATION §6 and AF-BATCH14-ANALYSIS §5 stand.

### 8.1 The undocumented float tag 0x4058 (coordinator's check)

`tag4058.py` → `tag4058_<batch>.json`; `taglag.py` → `taglag.txt`; `taggain.py` → `taggain.txt`; `tagalt.py` →
`tagalt.txt`; `tagart.py` → `tagart.txt`; `showtag.py`.

**Reading the tag.**
- I read word 1 of `Canon_0x4058` as a float32 (as `field/meta.py` does) for all 25,781 raws, with exiftool on the CR3
  header bytes and on the JPEG M files.
- It is present in every file.
- It lies inside the same still's FocusDistanceLower/Upper bracket in 81–93 % of stills.
- It moves in ~1 mm steps (14–31 % of still-to-still steps are exactly 0).

**Lag.** Tag at still i+k against the strip at still i. The score is the within-takeoff correlation, as the field agent
measured; residual SD and 3-still-change correlation agree.

| Tag | Batches | k = 1 | 1.5 | 2 | 2.5 | 3 | 3.5 |
|---|---|---|---|---|---|---|---|
| Float 0x4058 | 10–14 (CR3) | 0.960–0.969 | 0.979–0.983 | 0.987–0.989 | **0.992–0.994** | 0.986–0.990 | 0.978–0.986 |
| Float 0x4058 | 7 (CR3) | 0.933 | 0.970 | 0.978 | **0.985** | 0.970 | 0.956 |
| Float 0x4058 | 15 (JPEG M) | 0.971 | 0.987 | 0.992 | **0.995** | 0.989 | 0.983 |
| Bracket midpoint | 10–14 (CR3) | 0.938–0.958 | 0.962–0.980 | **0.953–0.977** | 0.961–0.980 | 0.941–0.958 | 0.943–0.958 |
| Bracket midpoint | 7 (CR3) | 0.869 | 0.933 | **0.922** | 0.944 | 0.904 | 0.908 |
| Bracket midpoint | 15 (JPEG M) | 0.947 | 0.973 | **0.967** | 0.978 | 0.961 | 0.962 |

- **Why the columns must be compared like with like.** A half-integer lag is the average of two neighbouring stills.
  That smooths the coarse bracket and raises its score for a reason unrelated to timing. So compare integers with
  integers and half-integers with half-integers.
- **Float: 2.5 stills.** Integers 2 and 3 score almost the same, and 2.5 beats both 1.5 and 3.5. This holds in every
  batch, CR3 and JPEG alike, and matches the field agent.
- **Bracket: 2.0 stills.** Integer 2 beats 1 and 3 by the same margin, and 1.5 ties with 2.5.
  - The field agent's "bracket 2.5 too" comes from testing only one half-integer lag (2.5), which gains from the
    smoothing.
  - At integers their own table also peaks at 2: r2 0.955–0.978 > r3 0.938–0.961.
- **The two tags are sampled about half a frame apart.** The float of still j is inside the bracket of still j−1 about
  as often as that of still j (0.78–0.92 vs 0.81–0.93), and less often inside that of still j+1 (0.69–0.86).
- **Which lag is right:** each tag has its own, 2.0 for the bracket and 2.5 for the float, 67–83 ms at 30 fps.
  - Both agents agree there is no CR3/JPEG difference.
  - The wobble analyst's 1 (batch 7) and 0 (batch 15) are wrong for both tags.

**Is the float a better lens trace?**
- **For slow or sustained lens behaviour, yes, clearly.** It correlates 0.99 with the strip (bracket 0.96), resolves
  ~1 mm, and is quieter than the strip while perched.
- **Stalls.** Share of stall stills at lag 2.5 where the float is closer to the strip-predicted than to the
  head-predicted value:
  - Batch 13 (4 runs): median 1.00, minimum 1.00.
  - Batch 14 (21 runs): median 1.00, minimum 0.90. With the bracket the minimum was 0.50–0.67.
  - The float puts the lens 51–86 mm (batch 13) and 37–73 mm (batch 14) behind the head's value in the runs.
  - The stall conclusions of AF-BATCH13-VALIDATION §6 and AF-BATCH14-ANALYSIS §5 are strengthened.
- **For frame-rate zig-zag, handle it with care.**
  - At its best lag of 2.5, the float's gain on F1 steps is +0.24 (+0.33 at lag 2), against +0.60 on ordinary steps.
  - Only 53 % of F1 steps are followed by ≥ 3 mm in the strip's direction, against 96 % of ordinary steps.
  - This is a sampling effect, not a missing oscillation. An F1 zig-zag alternates every still. Averaging two
    neighbouring samples, which is what the 2.5 interpolation does, cancels a period-2 signal. A sample taken half a
    frame away from the image catches the lens between positions.
  - The phase-free tests in section 4 show the oscillation is there, and at ordinary size: 63 % vs 11 % alternation,
    step ratio 0.57 vs 0.62.
  - For per-step direction the bracket, which is in step with the image (lag 2.0), is the better check: 119/119.
- **The analyst's "demonstrable strip artefacts" are real lens moves.**
  - In all 9 (bracket FLAT although the strip predicted a bin reversal), the float spans 17–37 mm, and it alternates
    in 8 of them.
  - Example (batch12, R52_2120–2123): strip 869/893/854/868 mm, float (lag 2) 933/960/924/938 mm.
  - Ex3 (batch11, R52_7181–7186), shown as "strip hopping": the float alternates three times by 10–14 mm (range 15 mm,
    against the strip's 33 mm).
  - These were real zig-zags inside one 70-mm bracket, roughly doubled by the strip.
  - So "EXIF FLAT" is not proof of an artefact. The artefact category (9 episodes, 55 stills, the X2b exclusion) is
    empty as far as the float can tell.
- **Recommendation:**
  - Use the float at lag 2.5 for trends, drift, stalls and perched steadiness.
  - For wobble, use it at integer lag 2 or with phase-free alternation counts, and keep the bracket for per-step
    direction.
  - The field tools' `fd_img` (the tag interpolated 2.5 frames later) will under-report frame-rate zig-zag for the
    same reason.

## 9. Confounds and code checks

**Confounds:**
- **Distance and DOF drift.** Wobble in mm scales with DOF. With a DOF-scaled threshold (0.36 DOF), far/near F1 onsets
  are 1.02; with 10 mm they are 1.88. So the report's far-side reading is right. The report's 3.65 comes from a
  different split (screen third), so quote the magnitude with its split.
- **Time order.** The setting contrasts are within batch 13 (interleaved), 14 (blocks) and 15 (alternating). The report
  labels the two nominal cross-block results as confounded, and my re-run agrees there is nothing within sessions.
- **Flight-type mix.** Each batch is balanced within series. The box-switch and hazard analyses are within takeoff, so
  they are unaffected.
- **Stills as independent.** All my CIs are takeoff-clustered. The report's cost figure (52 % vs 40 %) is still-level
  with no CI.
- **Multiplicity.** The report corrected its 79 and 30 tests. Mine are few and planned; the lag-parity and sign tests
  are not borderline.
- **Metric too coarse.** EXIF bins are 35–70 mm, so 60–65 % of episodes can't be judged episode by episode. The
  step-level tests in section 4 avoid this.

**Code checks:**
- **No bugs in the wobble definitions:** my implementation reproduces the analyst's episodes exactly.
- **Handled correctly:** sign conventions, mirrored pages, frozen boxes, the t_ms drop rule and the camera-time ordering
  (the file counter wraps at 9999).
- **Problems found:**
  1. The lag-0 fit in `exiflag.py` (section 8).
  2. Episode–flicker and episode–reversal coincidences reported without a chance baseline (section 5).
  3. Controls not matched on defocus, and an adjustment for a post-onset variable (section 6.1).
  4. The X2 rule deletes stall stills (section 7).
  5. F1 and F2 double-count 15 events.
  6. Wrong perched-window length in the report's "Not testable" list.
  7. "EXIF FLAT although a reversal was predicted" is taken as proof of a strip artefact. The fine float tag shows real
     17–37 mm lens moves in all 9 such episodes (section 8.1).
  8. Outside this report: the field tools' `fd_img` interpolates the float tag at 2.5 frames. That averages two stills
     and hides frame-rate zig-zag (section 8.1).

## 10. Does anything change the practical advice?

- **TS and A/D: no change.** They don't change the wobble or the box-flip rate within sessions. The data can only rule
  out effects of about doubling or more (episode MDE ≈ 0.3/s).
  - Batch 15 has a weak, non-significant lead: TS +2 has 0.22 episodes/s against 0.06 at TS −2, a difference of
    +0.17 [−0.06, +0.44].
- **The monitor's moiré or glare is not what makes the lens wobble.** Nothing about the rig needs to change for that
  reason.
  - The EVF impression is expected on a turned screen: the in-focus band, and its moiré, slides whenever the lens
    steps.
  - Real birds have no pixel grid, but the wobble itself is camera behaviour during erratic tracking. It should be
    expected in the field on erratic flight too.
- **The head↔body box flicker is subject detection, not tracking tuning.** TS and A/D don't touch it.
  - At these distances it costs little: about 5 mm of lens dithering per flip, against DOF/2 of 11–18 mm.
  - The only settings that could plausibly change it are Eye detection (Auto in every batch so far) and Subject to
    detect (Animals in every batch). Both are untested; this is a lead, not advice.

## 11. Next tests

**Single cheap test to settle the moiré question: the perched hold burst.**

The moiré is strongest on a perched, in-focus bird, so a perched bird is the best test of whether moiré alone makes the
lens hunt.

- **Setup:** same camera position, lens, monitor and settings (TS 0, A/D 0, Case Manual, electronic shutter,
  pre-capture). The page already supports it:
  `bird-sim2.html?mode=hold&holds=5&fidget=0` (the bird perches perfectly still for 5 s).
- **Positions:** alternate `flip=0` / `flip=1` every two holds. This puts the perch on the far side, where the grid
  pitch is under 2 px and aliases into true moiré, and on the near side, where the grid is resolved.
- **Shooting:** in each hold, press and hold the shutter for about 4 s while the bird sits (≈ 120 stills). Look
  through the EVF at the same time to see the moiré while the lens holds.
- **Amount:** 10 holds per side = 20 bursts, ≈ 2,400 CR3s. That is about 15–20 minutes of shooting and one `af_bird.py`
  run (~2 min).
- **Analysis** (existing pipeline, perched stills):
  - F1 and F2 per second;
  - strip SD over 1-s windows;
  - lens reversals in the float tag 0x4058 (lag 2.5 for drift, integer lag 2 or phase-free alternation counts for
    zig-zag), with the EXIF bracket at lag 2 as a cross-check. While perched the float's SD is 0.9–3.1 mm, so it can
    see a few-mm hunt that the bracket can't;
  - the grid amplitude at the head, to prove the moiré was there.
- **Decision rule** (pre-register it):
  - **Moiré triggers wobble** if the perched reversal rate is ≥ 0.1/s on either side (≥ 40 % of the flight rate).
  - **No link** if it is ≤ 0.03/s with EXIF flat.
  - With 40 s per side, zero events excludes > 0.075/s at 95 %. The flight rate (0.25/s) would give about 10.

**The most informative follow-up for the wobble mechanism: Eye detection Auto vs Off.**

Only worth doing if you want to act on the box flicker.
- **Design:** bird-sim2 erratic, interleaved blocks of 5 (`block=5`, with `ab` labels), 40 takeoffs per arm. That is
  ≈ 80 takeoffs, about 45–60 minutes.
- **Primary endpoint: flip rate.** Per-takeoff SD is ≈ 2.5–3/s, so 40 per arm detects a change of ≈ 1.7/s (25 %).
- **Secondary endpoint:** in-focus share with the box on, ±5 pts at 40 per arm.
- **Wobble rate:** only exploratory. A halving would need about 130 takeoffs per arm.

## 12. Reproduce

The scripts live in `analysis-scripts/valwob/`. Large regenerable pickles (`S.pkl`, `fl.pkl`, `img_joined.pkl`) were
not copied. Run from that folder, in this order:

```
python3 build.py > build.txt                     # own loader -> S.pkl (inventory matches the report's)
python3 episodes.py                              # F1/F2 from the prereg text -> ep.pkl, fl.pkl
python3 lag.py > lag.txt; python3 samebin.py > samebin.txt           # claim 6
python3 claim1.py > claim1.txt                   # claim 1
python3 claim2.py > claim2.txt; python3 claim2b.py > claim2b.txt; python3 artbound.py > artbound.txt   # claim 2
python3 claim3.py > claim3.txt; python3 swset.py > swset.txt          # claim 3
python3 imgv.py sample; python3 imgv.py run img_sample.csv -j 4 -o img_metrics.pkl   # reads 1,959 JPEGs, ~2 min
python3 -W ignore imgan_v.py > imgan_v.txt; python3 hazard.py > hazard.txt; python3 tkcorr.py > tkcorr.txt
python3 glare.py > glare.txt; python3 position.py > position.txt                     # claim 4
python3 outl.py > outl.txt; python3 stall.py > stall.txt; python3 sens13_15.py > sens13_15.txt   # claim 5, stalls
python3 settings.py > settings.txt; python3 misc.py > misc.txt       # settings, old-page gain, cost, thresholds
python3 tag4058.py -j 4                          # float tag 0x4058 + bracket for every raw (CR3 header bytes), ~2.5 min
python3 -W ignore taglag.py > taglag.txt; python3 -W ignore taggain.py 2.5 > taggain.txt   # section 8.1
python3 -W ignore tagalt.py > tagalt.txt; python3 tagart.py > tagart.txt; python3 showtag.py BATCH FILE [before after]
python3 show.py BATCH FILE [before after]                            # still-by-still record with lag-aligned EXIF
```

`imgv.py run img_test.csv -o img_test.pkl` is the 24-still sanity check of the grid metric (in focus vs > 4 DOF/2).
