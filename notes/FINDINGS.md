# Canon EOS R5 Mark II: EVF frame-rate behaviour

Measured 2026-09-23 with a Pixel 11 Pro (240 fps slow motion) looking through the EVF at an
optical clock page on a 240 Hz IPS laptop screen. The camera had an RF 50mm f/1.4, electronic
shutter, Display performance: Smooth, and Exp. SIM + DOF unless stated otherwise.

## Highlights

- **120 Hz is the normal state.** The EVF shows a new sensor frame every 8.32 ms when idle and
  while holding AF-ON (Servo), with either equal or release priority.
- **Any active still capture locks the EVF to 60 Hz** (16.6 ms): H+ 30 fps bursts, H 20 fps
  bursts, and the whole time pre-continuous shooting is armed (half-press held), even if no shot
  is taken. It returns to 120 Hz within about 60–250 ms of capture stopping, including during
  pauses of only 200 ms inside a burst.
- **60 Hz is fixed, not a multiple of the shot rate.** It's 2 EVF frames per still at 30 fps and 3
  per still at 20 fps. It holds for the whole burst, not only as a start-of-burst transient.
- **The ~6.5 ms sensor readout explains the 60 Hz.** A 120 Hz live view plus 30 fps stills would
  need about 5 full readouts per 33.3 ms (about 32.5 ms), leaving no headroom. With live view at
  60 Hz it's 3 readouts (about 19.5 ms). The camera seems to use this budget for every
  capture mode, including H and pre-capture.
- **Blackout-free doesn't change the frame rate.** It only removes the blackout at the start of a
  burst, which is **38–54 ms (47 ms on average)** when blackout-free is off. There are no black or
  frozen frames later in the burst in either mode.
- **The shutter speed setting doesn't drive the preview exposure.** Going from 1/250 to 1/1250
  left the preview exposure unchanged, and the higher target brightness was met with gain.
  Estimated preview: **about 1/120 when idle and about 1/240 while capturing**. At
  1/1250 and ISO 3200 that means the preview runs at **about ISO 300 idle and about ISO 600 while
  capturing** (±⅓–½ stop).
- **With exposure simulation off, the preview's auto-brightness slows the EVF after bursts.** After
  a blackout of about 100 ms (even with blackout-free on) and a white-out, the preview recovers
  in steps: **13 Hz (75 ms frames, about 60–90 ms exposures) → 30 Hz → 60 Hz → 120 Hz** over
  about 1.5 s.
- **Suppress lower frame rate made no difference in normal light**, since there was no
  low-light slowdown for it to prevent. The 60 Hz during capture happens either way.

## Method

### Why not the original method
The earlier (Gemini) method took one 1/10 s phone exposure of a TestUFO grid through the
eyepiece. A time-integrated photo mixes up three separate things: how often the content updates,
how long each preview frame is exposed, and how long the panel holds it. A 60 Hz feed with a
1/60 preview exposure can look exactly like 120 Hz. That method is where the wrong "30 Hz" and
"120 Hz during bursts" readings came from.

### Clock page: `evf-clock.html`
- **Fine row:** 48 squares, exactly one lit per laptop refresh. It advances by elapsed refreshes,
  so a dropped frame leaves a gap and never a duplicate.
- **Coarse row:** advances once per fine cycle, for unwrapping.
- **Reference squares:** always lit at both ends. They locate the strip, follow drift and give
  the full brightness for normalising.
- **Gaps** between squares (`?gap=`, default 0.4) keep the IPS fade from merging neighbours.
- **Brightness** in ⅓ EV steps with ↑/↓, plus a test ID and a stats line in the HUD.

### Capture
The phone clamps to the eyepiece and records 240 fps slow motion, one clip per test sequence.
The camera looks at the laptop from about 45–50 cm.

### Analysis: `evf_analyze.py`
- **Geometry:** finds the strip from how often each pixel is lit. It takes the narrowest pair of
  always-lit blobs that contains the moving squares.
- **Tracking:** follows the two reference squares frame by frame, using a box-sum search limited
  by contrast, because the phone slips on the eyepiece.
- **Sampling and normalisation:** samples 48 points on the line between the references. Each
  frame is normalised on its own: background from the median square, full brightness from the
  reference. Washed-out or blacked-out frames are marked invalid.
- **Leading edge:** per phone frame, finds the leading edge of the newest lit run and unwraps it
  against the laptop clock.
  - An **EVF update** is a step in that edge. Its size in laptop refreshes gives the interval,
    independent of the phone's clock.
  - Updates split across two phone frames are merged, since the EVF can't update twice in about
    4 ms.
  - Overlays that stay lit much longer than a page square ever could (camera AF boxes) are
    masked.
- **Automatic overlay detection** from a low-resolution pass:
  - **shots:** the EVF border flash, taken as pulses above a rolling median of frame brightness;
  - **AF-ON:** icons (IS etc.) that vanish while AF-ON is held;
  - **blackouts:** the whole frame going dark.
- **Outputs:** per-segment stats (idle / AF / burst / AF+burst), per-update and per-frame CSVs,
  a timeline plot and a kymograph.

Usage: `python3 evf_analyze.py CLIP.mp4`. Each clip must start with at least 0.5 s idle.
`--af-icon`, `--af-roi` and `--burst-roi` override the automatic detection.

## Test log

| Clip | Settings | Sequence |
|---|---|---|
| T1 | 1/250 f/3.2 ISO 800, Servo, 1-point (tracking left on by mistake) | idle, AF-ON ×3 (5 s each) |
| T2 | H+ 30 fps E-shutter, blackout-free ON, equal priority | idle, AF-ON, 2 bursts with AF, 1 without |
| T2_re | as T2, release priority | 6 bursts, some with finger pauses |
| T3 | H+ 30 fps, blackout-free OFF | 5 bursts (overwritten after analysis) |
| T3_re | H 20 fps, blackout-free OFF | 3 bursts |
| T4 | H 20 fps, exposure simulation **Disabled**, 1/250 f/4 ISO 800 | 6 bursts |
| T5 | H+ 30 fps, pre-continuous ON, Suppress lower frame rate **ON**, 1/250 f/4 ISO 800 | half-press holds, then bursts ×4 |
| T6 | as T5, Suppress **OFF** | half-press holds, then bursts ×5 |
| T6_re | as T6, **1/1250 f/2.8 ISO 3200** | 2 half-press-only holds, 3 half-press + burst |

## Results

### Idle and AF (T1, T2, T2_re)
| State | Median interval | Rate |
|---|---|---|
| Idle | 8.32 ms (2.00 laptop refreshes) | 120.2 Hz |
| AF-ON held (three 5 s holds) | 8.31–8.33 ms | 120.1–120.3 Hz |

Counting updates against the phone's clock gives 117–120 per second in clean segments. About 85%
of intervals are exactly 2 refreshes. The rest come in 1+3 pairs, which is jitter in when the
phone catches an update, not a change in rate.

### Bursts
| Clip | Mode | EVF during capture | Blackout at burst start | Back to 120 Hz |
|---|---|---|---|---|
| T2 | H+ 30, blackout-free ON | 60.2 Hz (16.61 ms) ×3 bursts | none (image never below 85% brightness) | 60–100 ms after last shot |
| T2_re | H+ 30, BF ON, release priority | 60.1–60.5 Hz ×6 | none | 60–100 ms |
| T3 | H+ 30, blackout-free OFF | 60.1–60.3 Hz ×5 | 38–54 ms (47 ms average) | similar |
| T3_re | H 20, blackout-free OFF | 60.1–60.2 Hz ×3 | 42–46 ms | similar |

- AF-ON and AF priority (equal vs release) change nothing.
- **Pauses inside a burst:** in T2_re the files show gaps of 0.19–0.29 s. These match
  the flash gaps in the clip, and the EVF went back to 120 Hz in each one before dropping
  to 60 Hz when shooting resumed.
- **Shot rate check:** the EXIF subsecond timestamps (30/30/40/30/30 ms, rounded to 1/100 s)
  confirm 30 fps at H+.

### Pre-continuous shooting (T5, T6, T6_re)
| State | EVF |
|---|---|
| Idle | 120 Hz |
| **Half-press held with pre-capture armed, no shot** | **60 Hz** (starts within about 70 ms) |
| Burst from pre-capture | 60 Hz |
| After release | 120 Hz within about 100–350 ms |

- Suppress lower frame rate ON (T5) and OFF (T6) are identical at this light level.
- 1/1250 at ISO 3200 (T6_re) is identical as well.

### Exposure simulation off (T4, H 20 fps)
- **Blackout** of 96–108 ms at every burst start, even with blackout-free on.
- **White-out:** the preview brightness jumps to maximum, so the strip is unreadable for about
  0.5–0.9 s.
- **Recovery staircase,** seen in all six bursts:
  - **75 ms holds (13.3 Hz)**, runs of 15–22 lit squares, so the preview integrates
    continuously for about 60–90 ms;
  - **33 ms (30 Hz)** for about 250–330 ms;
  - **17 ms (60 Hz)** for about 120–170 ms;
  - then **8.3 ms (120 Hz)**, with about 5–7 lit squares (the idle level).
- Brightness falls from full white back to normal over about 1.5 s.
- **Interpretation:** the preview's auto-brightness restarts from a long exposure and steps it
  down, and the EVF rate is capped by the preview exposure.
- **Caveat:** the burst end isn't marked in this clip (the border flash is lost in the white-out),
  so it's not certain how much of the 13 Hz phase falls inside the burst and how much after it.

### Preview exposure and ISO (T5, T6, T6_re)
Each EVF frame was lined up on its leading edge. Values are brightness relative to the reference,
starting at the leading-edge square and going back:

| Clip | Setting | 120 Hz (idle) | 60 Hz (capturing) |
|---|---|---|---|
| T6 | 1/250 f/4 ISO 800 | .70 .81 .71 **.30** .03 | .75 .86 .61 **.11** .01 |
| T5 | 1/250 f/4 ISO 800 | .75 .86 .71 **.30** .03 | .76 .87 .62 **.13** .01 |
| T6_re | 1/1250 f/2.8 ISO 3200 | 1 1 1 .92 **.29** .02 | 1 1 .97 **.25** .02 |

(T6_re is brighter, so its first squares clip at 1.00 and its run sits one position further back.)

- The end of the run doesn't move between 1/250 and 1/1250. A 5× shorter exposure would pull it in
  by about 0.8 refreshes, so the preview exposure doesn't follow the shutter setting.
- Capture mode shortens the run by about one refresh (about 4 ms).
- The run spans about 4 refreshes idle and about 3 while capturing. Subtracting an estimated IPS
  fade of 1.5–2 refreshes gives a preview exposure of **about 1/120 idle** (the full 120 Hz frame)
  and **about 1/240 (1/200–1/300) while capturing**.
- With Exp. SIM + DOF, preview exposure × gain = set shutter × set ISO:

| | Preview exposure | 1/1250, ISO 3200 (2.56 ISO·s) | 1/250, ISO 800 (3.2 ISO·s) |
|---|---|---|---|
| Idle, 120 Hz | about 1/120 | about ISO 310 (250–400) | about ISO 380 |
| Capturing, 60 Hz | about 1/240 | about ISO 610 (500–770) | about ISO 770 |

## Earlier (Gemini) claims, re-checked

| Claim | Verdict |
|---|---|
| Idle Smooth = 120 Hz | ✅ Confirmed |
| AF-ON Servo holds 120 Hz | ✅ Confirmed for back-button AF-ON. Half-press with pre-capture off wasn't tested. |
| 30 fps burst, blackout-free ON → 30 Hz (EVF mirrors the capture buffer) | ❌ **60 Hz**, 2 EVF frames per still |
| Blackout-free OFF / exposure sim OFF → 120 Hz through the burst | ❌ Blackout-free OFF: 60 Hz, plus a 47 ms blackout at the start. Exposure sim OFF: a slowed, auto-brightness-driven staircase (13→30→60→120 Hz); not 120 Hz |
| 1–2 frame "handshake" drop to 60 Hz at burst start | ❌ Reinterpreted: 60 Hz for the **entire** capture |
| Pre-continuous buffering keeps 120 Hz in normal light | ❌ **60 Hz** for the whole armed half-press |
| Low light + Suppress OFF → 60 Hz; Suppress ON keeps 120 Hz | ⚪ Not re-measured with a light ladder. In normal light the option changes nothing. The user reports that with Suppress ON, exposure changes never lower the frame rate. |
| Preview shutter stretches to 1/60 below a scene-EV floor | ⚪ Not re-measured in low light. Long preview exposures (about 60–90 ms) were seen only with exposure sim off after bursts. |

## Caveats

- **The laptop compositor skips page frames** (about 2–31 per second in windowed mode) that the
  page's own counter can't see. Fullscreen showed visible drops. The time scale comes from the
  measured square speed (240.6 squares/s), which already includes the skips, so rates aren't
  affected. It only adds about ±1 refresh of noise to single intervals.
- **The border flash is not a shot counter.** It's redrawn about every 67–100 ms (every 2–3 shots
  at 30 fps, every 2 at 20 fps). Use EXIF timestamps for real shot rates.
- **Preview exposure figures depend on the IPS fade estimate** (1.5–2 refreshes). Filming the
  laptop directly with the phone would measure that fade and tighten the ISO figures to about
  ±⅙ stop.
- **AF tracking frames (T1)** landed on the strip and were masked. Keep Servo tracking off and use
  1-point AF.
- **Only normal light was tested**, with no low-light ladder, and nothing was checked for thermal,
  battery or HDMI-output effects.
