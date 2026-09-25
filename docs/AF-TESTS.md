# R5 II bird takeoff AF test

**Question:** with pre-capture, which Servo settings keep the AF on a bird as it rips off a perch?
- Old advice: TS −1 / A/D +1. It loses the bird on takeoff.
- Current advice: TS +1 / A/D +2. It behaves erratically.

**Kit:** the camera and the laptop showing `bird-sim.html`. `af_bird.py` works directly from the CR3s. There's no filming and nothing to write down.

## The simulator: `bird-sim.html`

A small bird (body 10% of screen height by default; `+`/`-` change it) perches on a branch on the left of the screen and takes off again and again, almost horizontally across the screen. It cycles through five takeoff types:

| # | Takeoff | Leaves the screen after (at 30 fps) |
|---|---|---|
| 1 | slow | ~650 ms (~20 frames) |
| 2 | medium | ~430 ms (~13 frames) |
| 3 | fast | ~300 ms (~9 frames) |
| 4 | looks away (eye hidden) ~0.6 s before a medium takeoff, and stays turned away | ~430 ms |
| 5 | fast takeoff, head turns away (eye hidden) 40 ms after launch | ~300 ms |

**Each takeoff:**
1. The bird perches for a random 2–6 s.
2. It crouches for 80 ms.
3. It accelerates right and slightly up (10°), flapping. It no longer grows on screen, because the turned monitor gives the real size and distance change.
4. It leaves the screen, then lands again 3 s later.

**Difficulty:**
- **Second bird** (on): on the same branch, just left of the main bird and facing it. It stays at the perch distance when the main bird leaves, so it tests whether the box and focus stay with the bird that takes off. `m` makes it hop and turn at random.
- **Foreground twigs** (off by default, `o`): two dark, blurred twigs hanging across the flight path.
- **Busy leafy background** (on) instead of soft bokeh.
- **Wings** (open by default, `w`): with folded wings the bird keeps its perched shape in flight. This separates "the camera stops recognising the drawn flying bird" from "the tracker can't keep up".

**Readout** (top left, clear of both birds and the flight path; `h` hides it):
- takeoff number, current type, and the countdown to takeoff;
- measured refresh rate;
- dropped frames: total, during the last flight, and the worst frame time in the last 2 s. Warnings show in red.

The page can only see frames that the browser itself drops. As in the EVF tests, the compositor can skip frames without the page knowing.

**Keys:**

| Key | Action |
|---|---|
| `f` or double-click | Fullscreen |
| space | Take off now |
| `n` | Skip to the next type |
| `p` | Pause (freezes everything) |
| `r` | Restart from takeoff #0 and the first type |
| `+` / `-` | Bird size up / down 10% |
| `.` / `,` | Takeoff speed up / down 15% |
| `d` | Second bird on / off |
| `o` | Foreground twigs on / off |
| `w` | Flying pose: open wings / perched shape |
| `m` | Second bird hops and turns / stays put |
| `x` | Mirror the scene (takeoff to the left) |
| `b` | Cycle background: leaves, bokeh, plain |

**URL parameters:**

| Parameter | Effect |
|---|---|
| `speed=1.5` | Scales all takeoffs |
| `size=0.06` | Bird size at start (`+`/`-` adjust it live, shown in the readout) |
| `seq=35` | Only the listed types, in that order |
| `dir=30` | Flatter exit |
| `bg=bokeh` / `bg=plain` | Softer backgrounds |
| `bird2=0` / `twigs=1` / `wings=0` | Second bird off / twigs on / folded wings |
| `grow=1` | The old on-screen growth in flight |

**Ground truth:** every refresh shows magenta corner squares, a random-dot focus strip along the top, and three barcode rows. The rows carry:
- the takeoff number, the type, and the ms since takeoff (4 ms steps);
- the bird's position and size, and whether its eye is visible;
- the second bird's position, size and facing;
- how much of the main bird the twigs hide.

The barcode is Gray-coded, so a frame caught mid-refresh still decodes. Its sync cells (1100) mark the current layout; the older flat layout used 1110.

## The analysis: `af_bird.py`

```
python3 af_bird.py <media>/EOS_DIGITAL1/DCIM/100EOSR5 --from R52_2000 --out bird
```

**Experiment freely.** A series is any set of shots with the same settings as recorded in the file:
- Servo case, TS and A/D, or the Case Auto setting;
- AF area;
- subject;
- eye detection;
- whole-area tracking;
- drive mode.

Change settings whenever you like. Takeoffs are grouped by type from the barcode.

**Per still:**
- `single` (one box, subject tracked) or `multi` (many small boxes);
- whether the box is on the bird (at least 25% of the box overlaps it), on the second bird, or elsewhere (twig, background);
- whether it's a head/eye-sized box or a body box;
- how much of the bird the twigs hide;
- frozen: after takeoff the box stays pixel-identical for at least two stills while the bird gets at least half a body length away from where the box last moved. The camera has lost the bird and left the box behind;
- trailing lag (frozen boxes excluded): how many ms ago the bird's head was where the box is now;
- on a turned screen: the distance of the bird's head and of the AF box from the camera, and on the current layout where the lens focused and the focus error in mm and in depth-of-field units;
- the on-screen speed setting, fitted from the flight path;
- screen sharpness;
- focus distance.

**Outputs:**
- `bird_summary.txt`: per series and takeoff type, in windows before takeoff, 0–100, 100–200, 200–300 and 300–500 ms:
  - % of stills with the box on the bird;
  - % of those with a head/eye box;
  - % with the box on the second bird.

  Per takeoff type it also gives how many takeoffs held, how many first lost the bird to the second bird or to something else (with median time), the trailing lag, and what the box did while the bird was behind the twigs.
- `bird_timeline.png`: one row per takeoff, colour-coded by AF state (purple = on the second bird; × = behind twigs).
- `bird_frames.csv`: every still.

Results are cached in `bird_cache.json`, so re-running after a new batch only processes the new files.

## Depth: turn the monitor

A screen square to the camera is flat, so the bird never changes distance and A/D has nothing to do. Turn the monitor 30–45° away from the camera and shoot it with a fast lens. The bird then really moves towards or away from the camera as it crosses the screen. To switch between approaching and receding without moving the monitor, mirror the scene with `x` (or `flip=1`): the birds move to the right and take off to the left. The barcode and focus strip stay unmirrored, and the analyser reads the mirroring from the barcode.

- **Distance of every screen point:** from the corner squares (the screen's perspective), the lens focal length and the screen width (`--screen-mm`, default 597 = 27" 16:9).
- **Where the lens focused:** the sharpest part of the focus strip. That's compared with the bird's head distance, giving the focus error in mm and in depth-of-field units (±1 = inside the depth of field). There's also a **focus lag**: how many ms ago the bird was at the distance the lens is focused at.
- The lens-reported focus distance (RF lenses) is also recorded, but in 5 cm steps.
- Checked on synthetic shots (turned −30° to +35°, f/1.4–2.8, 0.9–1 m): turn within 0.3°, focus position within 1% of the screen width, distances within about 5 mm, focus lag within about 5 ms.

**Setup for the 50 mm f/1.4:**
- About **0.9–1 m** from the screen. Closer, the whole screen, including the four corner squares, won't fit in the frame.
- f/1.4–2.8. At 1 m the depth of field is about 3 cm at f/1.4, against 30–40 cm of depth across a turned 27" screen.
- Browser fullscreen (`f`) gives a bigger scene. Windowed works too: the markers sit on the page, not the screen.

## Setup and shooting

- **Camera:** on a table or books. The whole page, including the corner squares, must be in frame. See the depth section for the turned-monitor setup.
- **Constant through all shots:**
  - E-shutter, H+, pre-continuous shooting on;
  - M exposure, fixed shutter and ISO, around 1/2000.
- **Per takeoff:**
  - Half-press (or hold AF-ON) while the bird perches.
  - Full-press on takeoff, and hold until it's gone.
  - Release.
- **Per setting:** 10 takeoffs, which is two full cycles of the five types, or about 1.5 minutes.

**Suggested settings:**
1. TS −1 / A/D +1 (old advice)
2. TS +1 / A/D +2 (current advice)
3. 0 / 0 (neutral)
4. TS −1 / A/D +2
5. TS +1 / A/D +1
6. Case Auto 0
7. Case Auto +1
8. Case Auto −1

4 and 5 each change one setting relative to 1.

## Second page: `bird-sim2.html` (erratic flights and AF saturation)

Same scene, focus strip, markers and barcode geometry as `bird-sim.html`, but no second bird. Stills from it decode with the same `af_bird.py` run (sync 1010, or 1000 when mirrored; `code_fmt` 5, `scen` 11–16 in the CSV). Compare settings with `af_sim2.py DIR/bird_frames.csv` (tag direction or twigs into the setting name as before if a folder mixes them).

### Mode `erratic` (default)

The bird takes off from the perch and flies a random curvy path over the whole screen for about 1.5–3.5 s, then leaves to the right. On a turned monitor, every left/right reversal is a reversal in depth.

| `seq` | Type | What it exercises |
|---|---|---|
| 1 | wander | gentle curves, about 2–3 depth reversals |
| 2 | zigzag | alternates near and far side, about 4 reversals |
| 3 | stop-go | stops dead in the air twice (0.15–0.4 s), then bursts off: accel/decel |
| 4 | dart | fast (2.2 H/s), short loop |
| 5 | hover | hovers at 2 spots for 0.35–0.6 s |
| 6 | straight | the first page's medium takeoff, for comparison |

- Paths are fixed by `seed`, takeoff number and type, so a repeat run from `r` shows the same flights.
- **Between flights** the bird stays off screen for `rest=8` s by default (the first page uses 3 s), so the camera can clear its buffer after a burst of about 100 stills. Then it perches for 2–5 s (`wmin`/`wmax`).
- **Takeoff number:** shown large at the bottom right, just above the barcode (`#12`), so stills can be matched to takeoffs by eye. `c` or `counter=0` hides it. The barcode still carries the number mod 32.
- `trace=1` draws the whole path (dots every 100 ms, red = stopped). Use it for checking only.
- `af_sim2.py` reports, per setting:
  - box on bird and time to first loss;
  - freezes;
  - in focus: overall, with the box on the bird, and while hovering;
  - **depth lag**: focus error along the direction of travel in depth; negative = focus trails the bird, positive = focus runs ahead (overshoot);
  - **in focus after each depth reversal** (0–150 / 150–300 / 300–500 ms), and **how long focus takes to settle on the bird after a reversal**.

  That is where accel/decel tracking should show, if it does anything.

### Mode `hold` (AF saturation)

`mode=hold&holds=4,30`. The bird lands and stays perched for each hold time in turn (ABBA: 4, 30, 30, 4, …). With `fidget=1` it keeps fidgeting: looking away and back, shuffling, turning round, bobbing. In the last 1.5 s it sits still, facing right. Then it takes off with `hsc` (default 6, the straight medium takeoff).

- The barcode carries the seconds it had been perched, so `af_sim2.py` groups the takeoffs by hold time.
- For each group it reports: box on bird and in focus in the last 500 ms before takeoff (pre-capture stills), and after takeoff: first loss, box lag, in focus 0–300 ms and first soft still.
- **Keep AF running on the bird for the whole hold,** by half-pressing with pre-capture armed, as in the field. Press fully at takeoff.
- Hide the readout with `h`: it shows the countdown.

### Lens: RF 70-200 f/2.8 at f/2.8

**Why the 70-200 at f/2.8.** When the screen fills the frame the same way (camera distance ≈ 20 × focal length for the turned 27"), the depth of field depends only on the f-number, not the focal length: DOF = 2·N·c·(D/f)².

| Lens | Aperture | Distance for the same framing | DOF | DOF in bird lengths (size 0.10) |
|---|---|---|---|---|
| RF 50 f/1.4 (so far) | f/1.4 | about 1.0 m | about 34 mm | 0.45 |
| **RF 70-200 at 135 mm** | **f/2.8** | **about 2.7 m** | **about 67 mm** | **0.9** |
| RF 70-200 at 200 mm | f/2.8 | about 4.0 m | about 67 mm | 0.9 |
| RF 100-500 at 100 mm | f/4.5 | about 2.0 m | about 108 mm | 1.4 |
| RF 100-500 at 500 mm | f/7.1 | about 10 m | about 170 mm | 2.3 |
| + 1.4× / 2× teleconverter | f-number × 1.4 / × 2 | – | × 1.4 / × 2 | – |

The drawn bird is about 75 mm long, beak to tail.

- **f/2.8 matches the field.** For comparison, a 15 cm bird at 10 m with the 100-500 at 500 mm f/7.1 has a DOF of about 170 mm, which is about 1.1 bird lengths. On the screen, f/2.8 gives about 0.9 bird lengths, so hit rates are closer to real ones than at f/1.4 (0.45).
- **The depth signal is still strong.** The erratic flights cross the whole turned screen, about 300 mm in depth at 30°. That's about 4.5 depths of field at f/2.8, so focus errors still show clearly.
- **It's a telephoto AF drive,** closer to a birding lens than the 50 mm VCM.
- **Pick the focal length that fits the room**: 135 mm at about 2.7 m, or 200 mm at about 4 m. Each gives the same DOF.
- **The 100-500 and teleconverters give 1.5–2.5 bird lengths of DOF.** Most frames land in focus whatever the camera does, so setting differences disappear.
  - They're worth one run at the end, at the focal length and aperture you shoot birds with, as a check that the field lens behaves like the 70-200.
  - Teleconverters also slow AF and add nothing else here.
- **Screen width:** `af_bird.py` takes the focal length from EXIF, so zoom positions are handled. Keep `--screen-mm 597`.

### Test plans

**Before either test:**
- Turn the monitor about 30° and set the lens at f/2.8.
- Use the focal length and distance that fit the room.
- Shoot H+ 30 fps with pre-capture on, electronic shutter, whole-area tracking on, animals, eye detection auto.

**Test E: erratic flights (A/D, then TS).**
1. **Setup:** `bird-sim2.html` (erratic mode, `seq=12345`, twigs off), TS 0. A/D −2, 0 and +2.
2. **Interleave the settings** in blocks of one `seq` cycle (5 flights) in the order A B C C B A, and so on, to 20 flights per setting (4 blocks each), without moving the monitor.
3. **Each flight:** half-press on the perched bird, press fully at takeoff, and hold until the bird has left the screen.
   - That's about 90 stills per flight (about 1,800 per setting).
   - If that's too many, drop `seq` to `123` (wander, zigzag, stop-go: the reversal and stop types).
4. **Optional:** repeat with TS −2 / 0 / +2 at A/D 0 and `twigs=1`. That tests whether TS changes how the camera holds a bird that weaves behind twigs.
5. **Case Auto Standard** can be the fourth series in either run.

**Test H: hold / saturation.**
1. **Setup:** `bird-sim2.html?mode=hold&holds=4,30&flip=1`, with the page mirrored so the takeoff recedes, as in batches 5–7.
2. **First, TS 0 / A/D 0 and Case Auto Standard,** 16 takeoffs each (8 short, 8 long holds), about 6 minutes per setting and about 30 stills per takeoff.
3. **If long holds are worse** (later first loss, softer takeoff frames, or focus drifting off the perched bird), repeat with A/D −2 vs +2 and TS −2 vs +2. That shows which setting controls the saturation.
4. **For a stronger effect,** try `holds=4,60`, or `fidget=0` (a completely still bird).

## Where the raw files are

The CR3s live on the external SSD at `$R52_DATA/<batch>/`. The analysis outputs (`bird_frames.csv`, `bird_summary.txt`, `bird_timeline.png`, `bird_cache.json`) stay in `cr3/<batch>/` in the repo.

To re-run a batch, point the analyser at the SSD and write into the repo folder:

```
python3 af_bird.py $R52_DATA/batch7 --out cr3/batch7/bird
```

The files kept their names and timestamps, so the existing cache still matches and nothing is decoded again.

## Dart stall test (A/D −2 vs +2)

Batch 13 showed one open difference: in 4 of 26 A/D −2 takeoffs, and 0 of 18 at +2, the box stayed on the bird but the lens stalled 50–140 mm behind it for 200–400 ms. Most of them were darts (see AF-BATCH13-VALIDATION.md). 4/26 vs 0/18 is not significant (p = 0.13), so this test repeats darts only, in alternating blocks.

Open the page with:

```
bird-sim2.html?test=dart
```

- Every flight is a dart (`seq=4`).
- The takeoffs come in blocks of 5 (`block=5`). Before each block the bird waits on the perch under a big yellow prompt, "block N: set A/D −2" or "set A/D +2".
- Change the setting on the camera, then press space. The prompt disappears and the bird takes off after the usual 2–5 s wait.
- The blocks alternate: −2, +2, −2, +2, …
- Each −2 block and the +2 block after it fly the same five paths, so both settings see identical flights.
- The counter at the bottom right shows the takeoff number and the setting the page expects. Check it against the camera before each block.
- Other parameters still override the preset. For example, `&block=4` makes blocks of 4, and `&wmin=4&wmax=6` gives more time to get back to the camera after pressing space.

The target is about 60 darts per setting, about 120 takeoffs or 24 blocks, in one session of 30–35 minutes. Don't move the camera or the monitor during the session.

For analysis, the setting comes from each file's metadata, not from the page, so a block shot with the wrong setting is still counted correctly.

## Shooting protocol from batch 15 on (2026-09-24)

- **Image quality: M JPEG (6000×4000, Fine), no RAW.**
  - The JPEGs carry every AF maker note `af_bird.py` needs, including the ~1 mm focus-distance tag (AF-FINDINGS F27, F28).
  - Files are ~7 MB instead of ~25 MB.
  - `af_bird.py` reads a folder of JPGs directly (`--jpg` only for RAW+JPEG folders).
- **Switching settings:** register the two settings in custom modes C1 and C2, identical otherwise, with Auto update set disabled, and flip the mode dial.
  - With one flight type (e.g. `seq=4`, `seq=1`): flip after **every** flight.
  - With a page that alternates two types every flight (e.g. `seq=12`): flip after **every second** flight, or the setting gets tied to the type.
  - A missed flip doesn't matter, because the setting is read from EXIF.
  - Don't use long single-setting blocks: batch 14's 5-flight blocks turned out to be over-dispersed.
- **Session:**
  - Don't move the camera or the monitor, and don't press `r` mid-session.
  - The first 4 flights are warm-up and don't count.
  - Counterbalance which setting starts across sessions.
- **Before shooting:** fix one primary test (metric, test, α, N) and write it down. Every other metric is secondary.
- **After shooting:** copy the card to the SSD (`r52/batchN/`), verify the copy by checksum, then `python3 af_bird.py <ssd>/batchN --out cr3/batchN/bird -j 16`.
- **Lens trace:** prefer the lens focus distance from tag 0x4058 (via `field/meta.py`, shifted by 2.5 stills, or by 2 stills for frame-to-frame zig-zags) over the dot strip wherever the strip clips or hops.

## Real-life shots: `af_field.py`

For CR3s or JPGs from the field (no markers):

```
python3 af_field.py <folder> --out field/<set> -j 16
```

- **Output:** per-frame CSV, per-burst summary, timelines and contact sheets with the AF box drawn.
- **Use for:** box behaviour (lost, frozen, head/body, jumps), lens focus-distance trend and hunting, and a sharpness score that is meaningful **within a burst only** (AF-FIELD-TOOLS.md).
- **Shoot for it:** keep whole bursts, pre-capture through loss, unculled. Culled keepers can't compare settings.
