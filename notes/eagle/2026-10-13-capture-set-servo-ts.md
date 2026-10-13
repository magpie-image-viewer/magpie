# Draft capture set: Servo AF Tracking Sensitivity and Accel./decel. tracking (eagle, 2026-10-13)

Draft for `notes/2026-10-12-capture-protocol.md`, to be appended as a new set (proposed number: Set 8). Written in that
protocol's style; the common setup of its section 3 applies unless this set says otherwise. Background and the numbers
behind the choices: `notes/2026-10-13-r2-pulse-interim.md`.

### Set 8. Servo AF Tracking Sensitivity and Accel./decel. tracking (priority 2, about 45 min, about 1900 frames)

Tests: the R2 focus timelines (pulse, hunting, drift, miss) per Servo setting, and the frame-level pulse detector.

Why: in the field shoots (9,310 frames, 581 bursts) Tracking Sensitivity (TS) changes with the shoot, the hour, the AF
area mode and the light, and Accel./decel. tracking (AD) is 0 only in 38 bursts of one hour of one shoot. AI Servo
1st / 2nd image priority, the initial AF point and subject switching never change. No field comparison of TS or AD is
free of those confounds. Here only TS and AD change; the target, its motion, the lens, the light and the AF area stay
fixed.

What the settings do (Canon's Servo AF guide, Case Manual; https://cam.start.canon/en/C018/guide/html/AF-02_AFcharacteristics_0030.html;
the page does not name the body, so the R5 Mark II menu is assumed to match):
- TS: "Locked on" (-2, -1) holds the subject when an obstacle crosses the AF point or the subject leaves it briefly;
  "Responsive" (+1, +2) follows the framing and switches faster, and jumps more easily to an unintended subject.
- AD: higher values follow sudden speed changes (start, stop); the guide says even 0 helps when focus is unstable from
  slight subject movement or an obstacle. Hypothesis to test (guess): AD +2, the field default, reacts to small apparent
  speed changes of a still subject and adds pulses.

Setup:
- Outdoor or bright indoor light, so ISO stays at 800-1600 at 1/2000 s (low noise: the per-frame readings and any later
  pair picks need it; the interim found per-frame se 0.15-0.8 log2 on field bursts, mostly from noise and dark crops).
- 500 mm, f/7.1, tripod, IS off, electronic shutter, Continuous High+ (as the field), C-RAW + JPEG L (the field codec;
  card space). Write the frame rate the camera reaches in the log.
- AF: AI Servo, Case Manual, Spot AF on the target star, subject detection None (so the detector does not change the
  AF point between cells). One repeat block of 8a with Animals detection on a plush bird checks that the result holds
  with detection on.
- AI Servo 1st image Equal priority, 2nd image Equal priority, Initial Servo AF point Auto, Subject switching On subject
  (all as in the field; do not change them in this set).
- Back-button AF (AF-ON) held for the whole burst. Burst length 1 s (about 30 frames) unless the block says otherwise.
- Target: the Set 1 board (star, slanted edges, textile patch) at 6 m, distance taped and written in the log.
- Cells: TS -2 / +2 crossed with AD 0 / +2 (4 cells), plus TS 0 at AD +2 (the third field value): 5 cells. Run the cells
  in the order of a balanced sequence, for example A B C D E E D C B A, so that slow drifts (light, temperature, the
  holder's fatigue) cancel. Change only TS and AD between cells; check both on the camera screen before each block.

Calibration (once, before 8a, 5 min, 21 frames): Set 1 slide ladder at ISO 1600 with focus locked by One-Shot: slide
positions 0, -3, +3, -6, +6, -12, +12 mm, 3 frames each. This converts the edge reading of this session into blur px
(0.243 px per mm at 500 mm f/7.1 6 m, derived in section 3.2).

8a. Static target, the pulse baseline (the park30sep b34 case; 5 cells x 4 bursts x 30 frames = 600 frames):
- Target still on the slide at position 0. Hold AF-ON, wait 1 s, then shoot a 1 s burst. Release AF-ON between bursts.
- Ground truth (setup labels, neither human nor agent): the target does not move, so any change of blur inside a burst is
  the AF. Per frame, the slanted-edge width on the star edge, converted with the calibration.

8b. Obstacle crossing (TS's own job; 5 cells x 4 bursts x 30 frames = 600 frames):
- A helper sweeps a thin stick (or a leafy twig) through the AF point at about 1.5 m from the camera, in about 0.3 s, in
  the middle of a 1 s burst. Same direction and speed each time; a metronome helps.
- Expected: TS -2 keeps focus on the board (no miss); TS +2 may jump to the stick (a miss of several frames, then
  recovery). The log notes the sweep time; the frames with the stick in the AF point are found by measurement.

8c. Depth motion at constant speed and with a stop (AD's own job; 5 cells x 3 passes x about 45 frames = 675 frames):
- A helper carries the board toward the camera from 9 m to 5 m at walking pace (about 1 m/s), stops for 0.5 s at 6 m,
  then walks on. A taped line on the floor and a metronome keep the pace. Keep the board facing the camera.
- Expected: AD +2 recovers faster after the stop and the restart; AD 0 lags more (drift, then a catch-up).
- Ground truth: the board's position over time is not known per frame; the edge width gives the blur, and the focus-distance
  tag gives where the lens was. The stop gives a known speed change.

Folders: one folder per block (8a, 8b, 8c); slate frame before each cell with the cell letter, TS and AD written on it.
Shot log per burst: block, cell, TS, AD, burst number, sweep or pass note, anything seen in the viewfinder (AF jumped,
pulsed).

Card space: about 1900 frames x 25-35 MB C-RAW + JPEG = 50-65 GB. If space is short, 8a and 8b first (8c is the
hardest to repeat well).

Analysis and kill criteria:
- Per burst: the blur timeline from the edge width (setup labels), the departure rate (frames above the burst trend by
  more than 0.14 log2, the user's discrimination step, and above the measurement noise of the static calibration
  frames), the run lengths and the recovery time; for 8b the miss length; for 8c the lag after the stop.
- Compare cells with a burst-level bootstrap (resample bursts within a cell). A TS (or AD) effect counts when the
  difference of the departure rate (or miss length, or lag) between the two levels has a 95 % CI that excludes 0 in both
  levels of the other factor. Otherwise the setting does not change the focus behaviour at this sample size; say so.
- The same frames test the frame-level detector of R2 (metadata and cheap readings, no picks): its AUC against the setup
  labels, leave-one-burst-out.
- Check against the field: if 8a shows no pulses in any cell, the field pulses (park30sep b34) come from the subject or
  the light, not from the Servo settings.
