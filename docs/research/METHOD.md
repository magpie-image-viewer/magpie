# Method: rig, test pages, ground truth, metrics, statistics

This page condenses the method from the reports. The full detail is in `../../notes/AF-TESTS.md` (shooting and page guide), `../../notes/AF-THEORIES.md` (working notes) and the batch reports. Section references such as "(V13 §6)" name the report that holds the number:
- T = `../../notes/AF-TESTS.md`
- V = `../../notes/AF-VALIDATION.md`
- FR = `../../notes/AF-FABLE-REVIEW.md`
- A13–A15 = `AF-BATCH13/14/15-ANALYSIS.md`
- V13–V15 = `AF-BATCH13/14/15-VALIDATION.md`
- WO = `../../notes/AF-WOBBLE-OUTLIERS.md`
- WV = `../../notes/AF-WOBBLE-VALIDATION.md`

## 1. Rig

**Monitor**
- 27" 16:9 IPS, 597 mm visible width (the `--screen-mm` default), 336 mm high, 2560 px across.
- The page shows its measured refresh rate and dropped frames (T).

**Lens and distance**
- RF 50 mm F1.4 L VCM at f/1.4; some blocks at f/1.6 (batch 7's first 17 A/D −2 takeoffs, batch 13 block 0).
- About 0.8–1.0 m, so all four corner markers fit in the frame. Median head distances run from 808 mm (batch 15) to 1,043 mm (batch 10).

**Turn**
- The monitor is physically rotated 25–38°, one side nearer the camera: batch 7 −25° to −32°, batches 10–12 −32° to −35°, batch 13 −27.4°, batch 14 −37.5°, batch 15 −36.6° (WO §2).
- The flight direction is changed by mirroring the page (`flip=1` or key `x`), not by moving the monitor. The barcode and strip stay unmirrored, and the mirror flag is in the barcode.

**Depth**
- At about 1 m and f/1.4 the depth of field is about 22–37 mm. The turned screen spans 30–40 cm of depth, so the bird moves 80–120 mm in depth in a takeoff.
- DOF = 2·N·c·z²/f² with c = 0.03 mm.

**Camera**
- Electronic shutter, H+ (30 fps, 33 ms between stills), pre-continuous shooting on.
- M exposure: batches 14 and 15 used 1/1250 s at ISO 1600.
- Later batches keep these constant (A15 §2): Case Manual, Flexible Zone AF 1, Animals, eye Auto, whole-area tracking on, AI Servo, subject switching On Subject, Equal Priority.
- With whole-area tracking on, the AF area only matters for the first acquisition.

**Per takeoff**
- Half-press or AF-ON while the bird perches, full press at takeoff, held until the bird is gone.
- Median burst: 27 stills, takeoff at still 5 (V).

## 2. Test pages

All pages are in `test-pages/` and take URL parameters. Keys: `f` fullscreen, `h` readout, `p` pause, `r` restart, `x` mirror, `o` twigs (full lists in the page source and T).

**`bird-sim.html`: takeoffs from a perch**
- Scenarios (`seq`, digits cycled): 1 slow, 2 medium, 3 fast, 4 looks away + medium, 5 fast + turns away.
- Each takeoff: perch 2–6 s (`wmin`/`wmax`), an 80 ms crouch, then constant-acceleration straight flight at 10° (`dir`). The bird lands again `rest` s after leaving the screen.
- Useful parameters:
  - `twigs=1`: two foreground twigs across the path;
  - `bird2=0`: no second bird;
  - `bg=leaves|bokeh|plain`;
  - `speed`, `size` (body height in screen heights, default 0.10);
  - `flip=1`.

**`bird-sim2.html`: erratic flight and AF hold**
- `mode=erratic` (default), with flight types (`seq`) 1 wander, 2 zigzag, 3 stop-go, 4 dart, 5 hover, 6 straight.
  - Flights last about 1.5–3.5 s. Darts cruise at 2.2 screen heights/s.
  - Paths are seeded (`seed`), so repeats are identical.
- `mode=hold&holds=4,30`: perch for known times in ABBA order, fidgeting (`fidget=1`), then take off with type `hsc`.
- `block=N&ab=A,B`: A/B blocks.
  - Blocks alternate A B A B, and blocks 2j and 2j+1 fly identical paths.
  - The page waits at each block start with a "set X" prompt; space starts the block.
  - A and B see the same flight types only when N is a multiple of the `seq` length.
- `test=dart`: preset `seq=4&block=5&ab=A/D -2,A/D +2`. Explicit parameters override it.
- `twigs=1`: three hanging twigs. `rest` (default 8 s) lets the camera clear its buffer.
- `counter=1` shows a big "#rep [setting]" text above the barcode.

**`evf-clock.html` and `af-target.html`**
- `evf-clock.html`: the optical clock for the EVF study.
- `af-target.html`: static noise for AF checks.

## 3. Ground truth from the screen

Every refresh draws:
- **Four magenta corner squares.** They give the homography from screen to image. With the EXIF focal length and the physical screen width, the homography gives the screen's pose, so every screen point has a distance from the camera.
  - Synthetic checks: turn within 0.3°, distances within about 5 mm, focus lag within about 5 ms (T).
- **A barcode of three rows** (Gray code, so a cell caught mid-refresh only means "this refresh or the next"):
  - Row A: takeoff counter, type, and ms since takeoff in 4 ms steps.
  - Row B: bird position and size, and the eye bit.
  - Row C: on `bird-sim.html`, the second bird and twig occlusion; on `bird-sim2.html`, the facing, seconds perched, mode, occlusion, hover and turning bits.
- **A random-dot focus strip** along the top edge.
  - The sharpest part of the strip is where the lens focused. `af_bird.py` measures the Laplacian energy in 64 bins, scaled for dot size, and fits a log-parabola to the peak.
  - The measurement floor is about ±5 mm (V).
  - `focus_state` is `ok` in 95–100 % of stills.
  - On flat peaks the argmax hops 10–20 mm between fixed bins (WO §4.3).

**Checks against the camera's own data**
- **Strip against the lens bracket.** The strip sits a median 67 mm nearer than the lens's `FocusDistanceLower/Upper`, with r = 0.90 (V, F17). The likely cause is the sensor plane against the lens's projection centre. Relative measures (focus − head, focus − box) are unaffected.
- **Tag 0x4058.** Canon maker-note tag 0x4058, word 1, read as float32, is the lens focus distance in mm with about 1 mm steps.
  - It correlates 0.992–0.994 with the strip in batches 10–14.
  - It lags the image by 2.5 stills (~83 ms); the bracket lags by 2.0. This holds in every batch, CR3 and JPEG alike (WV §8).
  - For frame-to-frame zig-zags use an integer lag of 2, because interpolating to 2.5 averages away the alternation.

**Timing**
- Screen time against camera time: within-takeoff median residual 18 ms (V).
- Batch 15: median 4 ms, p95 16 ms (V15 §3).

## 4. Metrics

Definitions used by the tools (`TOOLS.md` names the tool for each):

- **Flight stills:** `t_ms ≥ 0` and `bird_in == 1`, in camera order. Stills whose `t_ms` does not advance are dropped.
- **Box on the bird:** `af_overlap ≥ 0.25` and not frozen. Batch 15 and the reversal tool also require `af_mode == 'single'`.
- **Box lag:** how many ms ago the head was where the box is now. Frozen stills are excluded.
- **First loss:** ms after takeoff of the first flight still without the box on the bird. Never lost scores 600 (`af_compare.py`) or 4000 (`af_sim2.py`).
- **Frozen:** a pixel-identical single box over at least 3 stills while the bird moves more than half a body height (`af_frozen`).
- **Focus error:** `z_focus − z_head` in mm. In focus = |error| ≤ DOF/2.
  - Along travel: `sign(v_z) · (z_focus − z_head)`. Negative means focus is behind the bird on its course.
  - Fitted lag and gain: `z_focus(t) = g · z_ref(t − τ) + c` on a 1 ms grid.
- **Stall** (A/D, batch 14 pre-registered rule "P"):
  - at least 5 consecutive box-on stills with strip `ok`, error along travel ≤ −40 mm and |v| > 50 mm/s;
  - v comes from a ±2-still central difference.
  - Variants (S_floor, S_upper, S_ahead, S_60, S_either, S_len3, S_an13) are defined in `core/af_stall.py`.
- **Near-side reversal lag** (A/D, F24):
  - A near-side turn is a local minimum of head depth within ±300 ms, with ≥ 40 mm prominence.
  - The metric is the mean `z_focus − z_head` from 100 to 400 ms after the turn, per takeoff.
  - The lens-trace version uses tag 0x4058 instead of the strip.
- **Twig crossing** (TS, batch 15 primary):
  - a crossing is a maximal run of flight stills with `occl > 0`;
  - it is eligible when the box is on the bird just before and a clear still follows;
  - it is held when the box is on the bird at the first clear still;
  - the unit is the first eligible crossing per takeoff, and the first 4 flights of a session are warm-up.
- **Stop settle metrics are invalid.** They measure dwell length or departure lag, not settling (V13 §5). `af_depth.py` still prints them for completeness.

## 5. Statistics practice

**Standard tools**
- Bootstrap over whole takeoffs.
- Type-stratified differences of per-takeoff means with a within-type permutation.
- Exact conditional tests stratified by type (batch 15), Mantel-Haenszel risk difference.
- Block permutations when settings came in blocks.
- Holm or Bonferroni over the set of contrasts.
- MDE ≈ 2.8 × SE.
- `core/af_stats.py` implements them without scipy.

**Seeds.** Each report used one seed per script: 13 for batch 13, 14 for batch 14, 15 for batch 15, and 7 and 3 for the reversal strip and lens versions. The tools consume the random stream in the original order, so they reproduce the reports exactly with those seeds.

**Lessons learned, each from a real mistake in this project:**

1. **Depth-of-field units across sessions fake effects.** "A/D −2 is 8 points more in focus" came from sessions at 1,043 / 967 / 894 mm. In mm the difference vanished (FR §1.1). Compare in mm and report distance and DOF for every series.
2. **Session noise is about ±10 points** between clean runs of the same setting. Batch 6's A/D +1 → +2 step (+11 points) was noise.
3. **Time order confounds settings.** The batch 7 TS twig result (6/16 vs 0/16) was shot in TS order. The interleaved retest gave 27/38 vs 26/42, p 0.60 (V15 §2).
4. **Reused data are not independent support.** The pooled p = 0.009 reused batch 7 crossings; the old data alone gave p = 0.20.
5. **Silent exclusions bias.** Excluding frozen stills made misses look 30–50 % smaller (V, F4).
6. **A missing session term can create an effect.** The settle lead +142 ms appeared only without it (A13 §1).
7. **Stall counts depend on the decode and the rule.** Batch 13 gives 4/26 vs 0/18 with the pre-fix CSV and 2/26 vs 0/18 with the edge-fixed CSV (V14 §3). The batch 14 edge-floor count moved from 14 vs 9 to 14 vs 8 after a gap-bridge fix (V14 §1).
8. **Pairing buys nothing when outcomes are uncorrelated within pairs.** The claim that 60 pairs would be enough was refuted: 60 pairs give 44 % power, 120 give 79 % (V14 §1).
9. **Blocks can be over-dispersed** (batch 14 block dispersion p = 0.034). Use block-level tests or switch every flight.
10. **Pooling batches after seeing them is a second look at α.** The pooled batch 13 + 14 p = 0.015 is not evidence (V14 §6).
11. **The mix of flight types drives cross-batch comparisons.** Box lag "12–14 vs 26–31 ms" became 10–12 vs 16–19 ms with matched types (V15 §6).
12. **A coincidence needs a chance baseline.** Wobble coinciding with box flips was 73 % against 63 % by chance (WV §5).
13. **Controls must not be circular.** Monitor-grid energy is itself a focus measure (×44 in focus) (WV §6.1).
14. **Fit a lag with the right model.** Lags of 1 and 0 for the lens tag came from scoring every lag with a lag-0 fit; the true lag is 2–2.5 (WV §8).
15. **An exclusion must not delete the phenomenon.** The X2 exclusion removed the stalls being measured (WV §7).
16. **Check inventory claims.** Batch 7 has 107 takeoffs, not 112 (V).
17. **Watch for distance drift within a session.** Batch 14 was about 50 mm closer after a restart (A14 §3), and batch 7 jumped +82 mm inside a block (V15 §5).

**Power guide**
- The per-takeoff SD of the in-focus share is about 0.15. A 10-point difference therefore needs about 35 takeoffs per arm, and 5 points about 138 (FR §1.2).
- A twig-hold difference of 25–30 points needs about 40 takeoffs per arm (batch 15 MDE80 ±28–29 points, A15 §3).
