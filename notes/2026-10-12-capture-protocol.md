# Capture protocol: controlled validation shoot on the R5 Mark II (eagle, 2026-10-12)

A shot plan for one indoor session of about 2 hours (sets 1 to 6) and one outdoor bird session (set 7). Each set says
which algorithm or question it tests, why the present data cannot answer it, and which ground truth it gives without
anyone grading. The sets are in priority order: if time runs out, stop after any set; the earlier sets are the valuable
ones.

Notation: "px" is one sensor pixel of the R5 Mark II (4.39 um). "Blur disc" is the diameter of the defocus circle on the
sensor, the quantity the Blur Scale grades use (Sharp up to 1.5 px, Slight to 3 px, Soft to 6 px; `field/blurscale.py`
`LIMITS_PX`). "Miss" is how far the subject sits in front of (-) or behind (+) the plane of focus, in mm.

## 1. What the existing data lacks

### 1.1 stack0929 (8 stacks, 388 CR3, 2026-09-29; read from the files' EXIF and maker notes)

- Scene: a white plush owl and small figures on a shelf in front of a plain wall, indoors at night. White plush is a
  low-contrast, nearly edge-free surface; the wall is flat. This is why the readings found few edges ("mostly noedge";
  the Fusion calibration spike found 2 usable tiles in the whole folder).
- Step size far too coarse. Focus bracketing with increment 4 and 50 shots, 400 mm (RF70-200 F2.8 + RF2x) at about
  3 m. The focus-distance tags show each stack sweeping from about 2.9-3.2 m out to 4.2-8.4 m. From the tag bins, one
  step moved the focus by roughly 16 mm at f/5.6 and 44 mm at f/16; the thin-lens model turns both into about 10 px of
  extra blur disc per step (inferred from coarse tags, not measured). The Sharp grade ends at 1.5 px, so a stack had one
  or two sharp frames and then jumped straight into heavy defocus. The stack-eval note confirms: 1 to 4 agent-sharp
  frames of 50, and the Smear Ellipse check found the stack "heavily defocused" with readings pinned at the table ends.
- One-sided. Canon focus bracketing starts at the AF point and only moves away from the camera. Every stack started on
  the subject, so there are no front-focused frames, and the sharp frames always sit first (frame index AUC 0.13).
- Noise-dominated and narrow in ISO: 7 of 8 stacks at ISO 12800, one at ISO 1600, nothing below 1600.
- C-RAW only; IS on; AI Servo; Flexible Zone AF; exposure smoothing and in-camera depth composite on (the composite
  JPEGs sit between the stacks); shutter 1/40 s at 400 mm in two stacks.
- No physical ground truth: focus distance was never measured, so the labels are agent labels from a RAW band-pass
  curve, partly circular with RAW Detail.
- The 50 mm stacks of 2026-09-30 (ISO 100, 1600, 8000) had a near full-frame AF box, so the curve had little dynamic
  range there.

### 1.2 Gaps in the validation sets today

- The 854 set (human grades) is one shoot (park1), one lens (RF100-500, 500 and 700 mm), all C-RAW, all electronic
  shutter. Lossless RAW is untested for every reading.
- ISO below 1600: 50 rows in the 854 set, all graded sharp. A low-ISO false-sharp failure cannot show there; round 3
  saw it on only 14 zones. The near-miss set has 9 pairs below ISO 1600.
- Motion and defocus are confounded: the human Motion tags sit on real birds whose focus is also uncertain, and the
  Blur Meter could not separate motion from defocus (median 14.2 px tagged against 14.4 px graded-soft).
- The region the user grades (head or eye) is not the AF box; on the near-miss set the readings agree better on the AF
  box, but there is no frame where the true focus of each region is known.
- The verdict cut (es_rel >= 0.75) fails at ISO 12800 (burst 34: every frame called sharp). There is no ISO-graded
  blur series to set an ISO-dependent cut.
- Above the Noise Ceiling (`rb_noise_sigma` 6.77) about 2 % of the graded frames: no data at ISO 25600 and above.
- Aperture is confounded with the 1.4x extender (every f/10 frame of the 854 set is 700 mm). No RF2x, no 70-200, no
  other focal length in a graded set.
- No dark frames and no flat frames: Frame Noise and the Dark Strip were checked only against each other.

## 2. Equipment

- Tripod and a head that locks firmly. A remote release (wired RS-80N3, BR-E1, or the phone app) or the 2 s self-timer.
- Lenses: RF100-500 (500 mm), RF1.4x, RF2x, RF70-200 F2.8 Z. Optional: the 50 mm.
- A slide for the target (the key piece, see 3.2): a straight batten or long steel ruler clamped to a table, and a flat
  board that slides along it, with a millimetre scale taped beside it. The target moves; the camera and its focus stay
  fixed. A focusing rail under the target board works too.
- Target board (A3 or larger, rigid, matte; details in 3.1).
- A 45-degree ruler for focus truth: a ruler fixed beside the target, its face tilted 45 degrees to the camera axis,
  its zero mark in the target plane. The sharpest mark on it shows where the focus plane lies in every frame.
- A grey card (white-balance card) and a plain mid-grey sheet larger than the AF box.
- A bird proxy: a taxidermy bird or a plush bird with a glossy eye, plus real feathers (craft shop), or a life-size
  matte photo print of a bird head with the eye at least 5 mm across.
- Light: daylight through a large window, or a flicker-free (battery or DC) LED panel. Mains LED lamps can flicker and
  band at short shutter times with the electronic shutter. Aim for at least about 2000 lux on the target (ISO 100,
  f/7.1, 1/15 s gives a normal exposure).
- Tape measure (sensor-plane mark on the camera body to the target face).
- Optional, for motion: a turntable with a known speed (record player at 33 1/3 rpm, or a motorised display stand;
  time ten turns to get the real rpm) and a printed texture disc.
- Cards: about 25 GB for the indoor session, 20-45 GB for the outdoor one (section 6).

## 3. Common setup

### 3.1 Target board

All prints matte, laser or inkjet photo mode at the highest resolution. Glue everything flat in one plane.

- Siemens star (sinusoidal if possible), 60 mm across, in the centre. Put the AF point on it. It holds every spatial
  frequency in every direction.
- Slanted-edge squares, 25 mm, tilted 5 degrees, at four contrasts: black on white, and three grey pairs of about 30 %,
  10 % and 3 % contrast (for example grey cards or coloured card stock rather than printed greys: printed greys are
  dot patterns and add false fine texture). The edge width of the ISO 100 frames is the reference width.
- Thin lines: black lines 0.1, 0.2 and 0.4 mm wide on white and on mid grey, each 40 mm long. "A thin line on flat sky"
  is the case where RAW Detail loses to area dilution.
- A newspaper patch (text and halftone).
- Real feathers and the bird-eye print or proxy.
- A fine textile (linen) or a piece of bark: the "textured but soft" case. Round 3 found that the RAW readings call
  low-ISO soft textured zones sharp.
- A plain mid-grey patch, 60 x 60 mm: no edges at all.

At 6 m and 500 mm, one px covers about 48 um of the board and the frame covers about 400 x 265 mm. An A3 board fills
the frame; an A4 board fills two thirds.

### 3.2 Why the target moves instead of the focus

The camera focuses once, then focus stays locked. The target slides along the scale toward or away from the camera.
The miss in mm is then read off the scale, exactly, in both directions. In-camera focus bracketing cannot do this: its
step has no published unit, it moves only away from the camera, and on stack0929 even increment 4 was about 10 px of
blur per step, so the sharp zone was skipped.

Blur disc per mm of miss (thin lens, c = f^2 |d| / (N (s - f)(s + d)), pixel 4.39 um; derived and computed):

- 500 mm f/7.1 at 6 m: 0.243 px per mm. Grade limits 1.5 / 3 / 6 / 12 px at a miss of 6 / 12 / 25 / 50 mm.
- 500 mm f/7.1 at 5 m: 0.356 px per mm (4 / 8 / 17 / 34 mm).
- 700 mm f/10 at 6 m: 0.351 px per mm (4 / 9 / 17 / 34 mm).
- 1000 mm f/14 at 6 m: 0.542 px per mm (3 / 6 / 11 / 22 mm).
- 200 mm f/2.8 at 4 m: 0.214 px per mm (7 / 14 / 28 / 56 mm).
- For comparison, a real bird at 15 m with 500 mm f/7.1: 1.5 px at a miss of 41 mm, 6 px at 162 mm.
- Diffraction (Airy Gaussian sigma): 0.41 px at f/7.1, 0.6 px at f/10, 0.85 px at f/14.

### 3.3 Camera settings (all indoor sets unless the set says otherwise)

- Mode M. Auto ISO off. Fixed white balance: a custom white balance from the grey card (not AWB, so the embedded JPEG
  stays comparable across a ladder).
- Image quality: RAW + JPEG L (highest quality) for every controlled set, unless the set says otherwise. Put Image quality on My Menu for fast switching.
- Pairs: the R5 Mark II cannot record RAW and C-RAW from one exposure. "Record separately" gives only RAW + JPEG or C-RAW + JPEG (user, 2026-10-12). For a C-RAW against lossless RAW comparison, shoot two back-to-back exposures at the same slide position and settings: first RAW + JPEG L (highest quality), then C-RAW + JPEG L (highest quality).
- Noise in the pair: the two frames have independent noise. On a static tripod target the comparison is statistical at matched blur: compare means over several frames, not per pixel. Shoot at least 3 exposures per format per position where the pair matters.
- JPEG reference: the camera JPEG (highest quality) taken with each RAW is the reference for the JPEG-based algorithms (Blur Meter, Focus/Defocus maps, Motion) and for the View Pass comparison. Use RAW + JPEG L for all controlled sets, so every RAW has its JPEG.
- Shutter mode: electronic (as in the field), except where set 2 tests the others.
- IS off on the tripod.
- AF: One-Shot, Spot AF, AF on the back button (AF-ON) only, so the release never refocuses. Keep the lens switch on
  AF: focus bracketing does not work with the lens set to MF, and the file then still records the AF point.
- Drive: single shot with the remote or the 2 s timer, except bursts.
- Keep your usual picture style and High ISO NR for the JPEG (the embedded JPEG is a comparison input). Long exposure
  NR off, Digital Lens Optimizer off, distortion and CA correction off, peripheral illumination as usual (park1 had it
  on). Any in-camera neural noise reduction or upscaling off.
- Auto power off: disable. If the camera turns off during a slide set, refocus and restart that block.
- Sync the camera clock to the phone (to the second).
- Exposure: put the white of the board about one stop under the JPEG clip on the histogram. Do not change aperture or
  light inside a ladder.
- New card folder per set (Record func. and card/folder sel., Folder, Create folder). This separates the sets without
  renaming any file.
- Slate: before every block, shoot one frame of a paper card with the set, block and ISO written on it. Log the slate
  file number.
- Tape-measure the distance from the sensor-plane mark on the top plate to the target face, and write it in the log.
  The focus-distance tag in the file comes in coarse bins (stack0929: 2.85-3.22 m, 3.22-3.66 m); the Blur Scale miss mm
  depends on that distance squared.

## 4. The sets, in priority order

### Set 1. Slide stack with an ISO ladder (priority 1, about 32 min, 210 frames)

Tests: RAW Box shrink against the pruned box, RAW Detail, RAW Edge Width, the Blur Scale grades and miss mm, the verdict
cut by ISO, C-RAW against lossless RAW, and the View Pass (RAW view denoise and sharpen).

Why: it is the one set where blur is known and fixed while only the noise changes. Every frame has a physical label
(miss in mm, blur disc in px). It fills ISO 100-800 and ISO 25600, has both front and back focus, and has lossless RAW.

Setup: 500 mm, f/7.1, target at 6 m (5 m if the room is short; then use the 5 m column). Spot AF on the star. Focus
with AF-ON at slide position 0, check at 100 % magnified view, then do not touch focus again.

Positions (mm, at 6 m): 0, -3, +3, -6, +6, -9, +9, -12, +12, -18, +18, -25, +25, -40, +40 (15 positions; blur 0, 0.7,
1.5, 2.2, 2.9, 4.4, 6.1, 9.7 px). At 5 m multiply every position by 0.7.

ISO ladder at matched exposure (each step one stop: double the ISO, halve the time). Example for daylight:
ISO 100 1/15 s, 400 1/60, 800 1/125, 1600 1/250, 3200 1/500, 6400 1/1000, 12800 1/2000, 25600 1/4000. Any starting
time works if the steps stay one stop each. If 1/15 s is not possible, start at ISO 200 and add ISO 51200 at the top.

Order:
1. Block 1a, C-RAW + JPEG L: at each position, shoot the eight ISO steps, then move the slide. 15 x 8 = 120 frames.
2. Block 1b, lossless pairs: at each position, at ISO 100, 800, 12800, shoot RAW + JPEG L, then at once C-RAW + JPEG L at the same settings (back-to-back, section 3.3). 15 x 3 x 2 = 90 frames (45 RAW, 45 C-RAW).
3. At the end of each block, return to position 0 and shoot ISO 100 once more (focus drift check).

Ground truth (automatic): miss mm, blur disc px, ISO, codec. The sharpest frame is also found by measurement (slanted
edge at ISO 100 lossless), which checks that position 0 was really in focus.

Tests and kill criteria:
- Ranking: per ISO, Spearman rank correlation of each reading with |blur disc|, and pair accuracy of position 0 against
  each neighbour (3, 6, 9 mm). A reading that cannot order 0 against 6 mm (Sharp limit) at ISO 100-3200 in at least
  90 % of pairs fails at its own job.
- Shrink box against pruned box: paired accuracy difference per ISO. Kill the shrink claim if it loses at any ISO band
  by more than 0.05.
- Low-ISO false sharp: at ISO 100-800, frames at +-25 and +-40 mm on the textile patch must read soft (forced box on the
  patch). If RAW Detail calls them sharp, the round-3 finding is reproduced under control.
- RAW Edge Width: s should follow sqrt(s0^2 + (d/4)^2), with d the blur disc and s0 the in-focus width of the ISO 100
  frames (derived; a disc of diameter d has a Gaussian-equivalent sigma near d/4). Report the error in log2 s per ISO.
- Verdict cut by ISO: per ISO, the es_rel (and level) threshold that best splits blur <= 1.5 px from blur >= 3 px.
  A single cut that works across ISO 100-25600 (binary accuracy >= 0.9) is the goal; if the best cut drifts with ISO,
  the drift is the ISO rule for the verdict.
- Blur Scale: the grade and the miss mm the viewer shows, against the slide position.
- C-RAW against RAW: the same readings at ISO 100, 800 and 12800, same positions, from the back-to-back pairs of block 1b (section 3.3); compare means over at least 3 exposures per format per position. The C-RAW quantiser thresholds the
  finest detail at about one noise sd at low ISO (side finding of 2026-10-12), so the largest difference is expected at
  ISO 100-800.
- View Pass: 10-90 edge width and noise on the slanted edges, camera JPEG against RAW view against RAW view with the pass,
  per ISO. Then a blind pair test: the user picks the sharper of position 0 and +6 mm (and 0 and +9 mm) at ISO 6400 and
  12800, shown as camera JPEG, RAW view, and RAW view with the pass. The right answer is known, so the score is the
  user's accuracy per display.

### Set 2. Dark and flat frames (priority 1, about 10 min, about 80 frames)

Tests: Frame Noise (a, the shot-noise slope), the Dark Strip (b, read noise), the Noise Ceiling scale, row and column
pattern noise, C-RAW against RAW noise, shutter mode effects, and bit depth.

Why: today the noise model is checked only from inside the image (the quincunx residual) and the masked strip. Dark
frames give b over the whole sensor; flat pairs give a by the textbook photon-transfer method. Neither exists locally.

Do it at the end of the session (sensor warm, like a field shoot), plus one ISO 12800 dark pair at the start.

- Dark frames: lens cap on, room dimmed. ISO 100, 200, 400, 800, 1600, 3200, 6400, 12800, 25600, 51200, two frames
  each, C-RAW, shutter as in the Set 1 ladder (1/250 s for ISO 200 and 51200). 20 frames. Lossless RAW at ISO 100, 800,
  12800, 25600, two each: 8 frames, each as RAW + JPEG L with a back-to-back C-RAW + JPEG L partner (8 more frames).
- Flat pairs: the grey card evenly lit, lens fully defocused (focus at the closest distance), the card filling the
  frame; a gentle light gradient across the card is fine (it gives several signal levels in one frame). Mid-grey
  exposure. Two frames at each of the same ten ISO values, C-RAW: 20 frames. Lossless at ISO 100, 800, 12800: 6 frames, each with a back-to-back C-RAW + JPEG L partner (6 more frames).
- Shutter modes at ISO 1600 and 12800: one dark and one flat frame each in mechanical, electronic first curtain and
  electronic single shot, plus a 5-frame electronic burst at the fastest drive (H+). About 26 frames.
- Two long dark frames, ISO 1600, 1 s and 4 s.

Ground truth (automatic): dark frames have zero signal; a flat pair differs only by noise (the difference removes the
fixed pattern). b and a follow directly. Tests: strip b against whole-frame dark b per plane; Frame Noise a against the
flat-pair a; C-RAW against RAW variance; mechanical against electronic (only electronic and electronic first curtain were
compared so far: a equal, b +10 % at ISO 12800); bit depth of the H+ frames.

### Set 3. Low contrast and no edge (priority 2, about 10 min, about 50 frames)

Tests: the No-Edge Rule, the Noise Ceiling (overnoise), the RAW Edge Width texture state, low-ISO false sharp.

Why: the No-Edge Rule was fitted on frames where "no edge" is a guess. Here it is known by construction: a flat patch
has no edge at any ISO; a 3 % edge in focus has a real edge that noise hides above some ISO; a defocused textile has
texture energy but no sharp edge.

Keep the Set 1 focus (position 0). Move the Spot AF point without pressing AF-ON (moving the point does not refocus).

- AF point on: the flat grey patch; the 3 % slanted edge; the textile; the plain wall beside the board.
- Each at slide position 0 and +25 mm (Soft), at ISO 100, 1600, 12800, 25600, one frame. 4 x 2 x 4 = 32 frames.
- Noise Ceiling: AF point on the star, position 0, ISO 25600, 51200, 102400, two frames each: 6 frames.
- Flat card filling the frame, in focus (place it in the target plane), ISO 100, 1600, 12800, 25600, 51200: 5 frames.
- A few frames of the plain wall at ISO 12800 (empty scene): 3 frames.

Ground truth (automatic): edge present or absent by construction; blur by slide position. Expected: flat patch and
wall noedge at every ISO; the 3 % edge in focus scored (not noedge) at low ISO, noedge or overnoise at high ISO; star in
focus scored up to the ceiling, overnoise above it. The ISO where each case changes state is the result.

### Set 4. AF box against the subject's eye (priority 2, about 10 min, about 50 frames)

Tests: AF box against subject or eye region, the Subject Tiles and Subject Fusion zones, Anchor Zone and zone expansion.

Why: on the near-miss set the user graded the head or eye while the readings used the AF box, and nobody knows the true
focus of either region. Here the depth of each part is measured, so the blur of each region follows from geometry.

Setup: the bird proxy on the slide at 6 m, turned about 45 degrees so the eye, the chest and the tail lie at different
depths. A twig or thin stick 50 mm in front of the bird, partly across the body (not over the eye). Measure with the
ruler the depth of the eye, the chest and the twig relative to each other.

- Focus on the eye (Animal detection with Eye AF, Flexible Zone 1, the field mode; if the camera does not find the
  eye, Spot AF on it): a 5-frame burst at ISO 1600 and at ISO 12800.
- Focus on the chest (Spot AF): the same two bursts.
- Focus on the twig (Spot AF): the same two bursts.
- Focus on the wall behind the bird (Spot AF): one burst at ISO 1600.
- Graded eye blur: focus on the eye, then slide positions 0, +6, +12, +25, -6, -12, -25 mm (as in Set 1), ISO 3200,
  AF point left on the eye. 7 frames.

About 42 + 7 = 49 frames. Ground truth (automatic): which part is in the focus plane; the blur disc of every other part
from its measured depth (0.243 px per mm at 6 m). The AF box position and the zone the viewer picks are in the file and
the viewer state, so every reading on every region can be scored against known blur. Twig focus is the "wrong part
sharp" case.

### Set 5. Motion with focus held (priority 3, about 15 min, 65 frames, plus 28 with a turntable)

Tests: the Motion reading (Smear Ellipse, Blur Meter), and that defocus is not read as motion.

Why: the existing Motion tags mix motion and focus. Here focus is locked and known, and motion is the only change.

5a. Hand-held shake ladder (target static, slide position 0, focus locked by AF-ON):
- Leave the camera on the tripod, unlock pan and tilt, and hold it by hand as in the field. Do not lift it off: a
  camera held free moves 10-50 mm toward or away from the target, which at 0.243 px per mm is 2-12 px of defocus. The
  tripod keeps the distance; the loose head lets the shake through. IS off. Auto ISO on in mode M (so exposure stays
  matched; the ISO is in the file).
- Shutter 1/2000, 1/1000, 1/500, 1/250, 1/125, 1/60, 1/30 s: a 5-frame burst at each. 35 frames.
- IS on (mode 1), at 1/250, 1/60, 1/30: 5 frames each. 15 frames.
- Slide at +12 mm (blur about 3 px, Slight), IS off, at 1/2000, 1/250, 1/60: 5 frames each. 15 frames.
- Ground truth: the order of exposure times (longer means more shake, on average), focus known (distance fixed by
  the tripod; check on the 1/2000 s frames that they match the Set 1 frames at position 0). The frame-to-frame
  smear itself is random and not known; the 1/2000 s frames and the tripod frames of Set 1 are the static reference.

5b. Turntable (optional, tripod, IS off): a printed texture disc on the turntable, its surface in the target plane,
focus on it. Shutter 1/4000 to 1/60 s in one-stop steps (7 steps), two frames each, ISO free. Then the turntable 12 mm
farther back (defocus plus motion), the same ladder. 28 frames.
- Ground truth (exact): smear length L = 2 pi (rpm / 60) r t m / pitch, with r the radius on the disc, t the exposure
  time, m = f / (s - f). The direction is tangential at each point. Example: 33 1/3 rpm, r = 100 mm, 500 mm at 6 m:
  about 7200 px/s, so 7 px at 1/1000 s and 29 px at 1/250 s.
- Test: share of static stack frames (Set 1) read as motion (the static null; the Smear Ellipse kill rule asks for a
  false rate of 5 % or less) and the reading against the known L and direction.

### Set 6. Other focal lengths, apertures and Canon bracketing (priority 3, about 25 min, about 140 frames)

Tests: everything in Set 1 across lenses; Diffraction Correction; the Blur Scale at other focal lengths; Canon's
focus-bracketing step.

Why: the 854 set has one lens, and f/10 only with the 1.4x.

- 700 mm (1.4x), f/10, 6 m: slide positions 0, +-2, +-4, +-6, +-9, +-13, +-25 mm at ISO 1600 and 12800. 26 frames.
- 1000 mm (2x), f/14, 6 m: positions 0, +-1.5, +-3, +-5, +-8, +-12, +-20 mm at ISO 1600 and 12800. 26 frames.
- 200 mm (RF70-200), f/2.8, 4 m: positions 0, +-3, +-7, +-10, +-14, +-20, +-35 mm at ISO 1600 and 12800. 26 frames.
- Aperture ladder, 500 mm at 6 m, positions 0 and +12 mm, f/7.1, 10, 14, 20, 32, ISO 1600 (shutter adjusts): 10 frames.
  This separates aperture from the extender.
- Canon focus bracketing (500 mm, f/7.1, ISO 1600): stand a pencil on the slide 40 mm in front of the target and focus
  on it; bracketing on, increment 1, 25 shots, exposure smoothing off, depth composite off. Repeat with increment 2.
  50 frames. The 45-degree ruler shows where each frame focused, which calibrates Canon's increment in mm and px. Check
  on playback that the sharp band on the ruler crosses the target; if it stops short, add shots.

Ground truth (automatic): slide position or ruler reading, as in Set 1.

### Set 7. Outdoor real birds (separate session, 45-90 min, 500-1200 frames)

Tests: everything on real subjects: the verdict cut at high ISO, AF pulsing, near misses, perched against flight, the
graded region, lossless on real birds, ISO below 1600 with soft frames.

Why: the controlled sets give physics; only real birds give the user's real failure cases. The labels here need the
user's grades.

What to shoot:
- Perched birds at dusk, ISO 6400-25600, AI Servo, 20-40 frame bursts (AF pulsing on a still bird). This is the burst 34
  case.
- Perched birds in good light, ISO 100-800, including deliberate near misses: the nudge bracket below. This fills the
  low-ISO band with soft frames.
- Nudge bracket on a perched bird (gives ordinal ground truth without grading): One-Shot on the eye, 3 frames; turn the
  focus ring one small step closer, 3 frames; one more step, 3 frames; back to the eye with AF-ON, then the same
  farther. Note the direction and the number of steps in the log. Lens switch on AF with full-time manual focus.
- Birds in flight, AI Servo, 1/2000 s and faster, and some slower pans (1/250-1/500 s) for motion.
- Lenses: 500, 700, 1000 mm, about equal shares if the birds allow.
- Codec: lossless RAW for the perched and nudge bursts, C-RAW for flight (card space).

Ground truth: the nudge brackets give the order of focus automatically; everything else needs the user's grades in the
rate viewer. When grading, write which region you judged (AF box, head, eye) per burst, and tag motion separately from
focus. In the log, note what you saw in the viewfinder: AF jumped to a branch, AF pulsed, bird moved.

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

#### Set 8 add-on: RAW against C-RAW (user, 2026-10-14; about 5 min)

Why: every rated frame so far is C-RAW. The alias study (`notes/2026-10-14-alias-certificate.md`) suspects that C-RAW
compression noise, which differs between the two green planes, causes part of the alias seen on soft low-ISO frames
and the false Alias Map tiles on bright flat areas. Uncompressed RAW separates the two causes.

- Static target of block 8a, same lens, AF and light; TS and AD at the field default (TS +2? write what you use).
- ISO 400: 2 bursts RAW + JPEG L, then 2 bursts C-RAW + JPEG L. ISO 3200: the same. Alternate the order at the
  second ISO (C-RAW first) so drift in light or focus does not line up with the codec.
- Include one deliberately defocused burst per codec at ISO 400 (focus ring a few steps off, AF off) so the soft-frame
  alias excess can be compared.
- Log the codec of each burst.

## 5. Folders, names and the shot log

Folder layout under the raws root (`$MAGPIE_RAWS`, the r52-raws folder), one folder per set and day:

```
$MAGPIE_RAWS/shoots/2026-10-18-s1-slide500/
$MAGPIE_RAWS/shoots/2026-10-18-s2-noise/
$MAGPIE_RAWS/shoots/2026-10-18-s3-noedge/
$MAGPIE_RAWS/shoots/2026-10-18-s4-region/
$MAGPIE_RAWS/shoots/2026-10-18-s5-motion/
$MAGPIE_RAWS/shoots/2026-10-18-s6-lenses/
$MAGPIE_RAWS/shoots/2026-10-19-s7-birds-<place>/
```

- Keep the camera file names (R52_xxxx.CR3). Never rename; the tools treat these folders as read only.
- One card folder per set (3.3) makes the copy one folder to one folder.
- Put the shot log as `shotlog.csv` in each set folder, written by you. Agents only read it.

Shot log, one row per block (the protocol fixes the order inside a block, so only changes need a note):

```
set,block,slate_file,first_file,last_file,lens,focal_mm,f_number,distance_m,quality,shutter_mode,is,af,iso_list,positions_mm,notes
s1,1a,R52_1200,R52_1201,R52_1320,RF100-500,500,7.1,6.02,CRAW,electronic,off,spot one-shot,100-25600 ladder,"0,-3,+3,...,+40",daylight window
s1,1b,R52_1321,R52_1322,R52_1366,RF100-500,500,7.1,6.02,RAW,electronic,off,spot one-shot,"100,800,12800","0,-3,+3,...,+40",
s5,5a,R52_1500,R52_1501,R52_1535,RF100-500,500,7.1,6.02,CRAW,electronic,off,spot one-shot,auto,0,"hand-held, 1/2000..1/30, 5 each"
s7,b03,,R52_2100,R52_2134,RF100-500+1.4x,700,10,,RAW,electronic,on,servo zone1 animal,auto,,"perched robin, AF pulsed twice, nudge +2 steps closer"
```

A paper version of the same columns on the tripod is enough; type it in afterwards.

## 6. Shot count, time and card space

- Set 1: 210 frames (120 C-RAW ladder, 45 RAW pairs, 45 C-RAW pairs), about 32 min (estimate).
- Set 2: about 94 frames (14 RAW, 14 C-RAW partners), about 10 min.
- Set 3: about 46 frames, about 10 min.
- Set 4: about 49 frames, about 10 min.
- Set 5: 65 frames (plus 28 with a turntable), about 15 min.
- Set 6: about 138 frames, about 25 min (lens changes).
- Setup (board, light, distance, white balance, first focus): about 15 min.
- Indoor total: about 604-634 frames, about 2 h (estimate). Sets 1 and 2 alone: about 304 frames, about 57 min (estimate).
- Card space: C-RAW measured 19-41 MB per frame on park1 (more at high ISO); lossless RAW estimated at about twice that
  (not measured on this body; check the first frames). Indoor about 539 C-RAW x 33 MB + 60 RAW x 70 MB + about 604-634 JPEG L x 15-25 MB (estimate) = about 31-38 GB.
- Outdoor: 500-1200 frames, about 20-45 GB depending on the lossless share. JPEG L with each frame adds about 7.5-30 GB (500-1200 x 15-25 MB, estimate).

## 7. Ground truth by set

These labels are physical (set by the shoot itself). They are neither human grades nor agent labels; label them
"setup labels" in every result, and keep them apart from the user's grades.

- Set 1: miss mm and blur disc px per frame (slide scale), ISO, codec. Automatic. The user's blind grades of a random 60
  frames of Set 1 (all ISO, shuffled) are wanted on top: they map blur px to the user's Sharp / Slight / Soft, which
  checks the Blur Scale limits (1.5 / 3 / 6 px) against the user's eye. That part is human.
- Set 2: signal zero (dark) or identical signal (flat pairs). Automatic.
- Set 3: edge present or absent, blur by position. Automatic.
- Set 4: which part is in focus, and the blur of every other part from measured depth. Automatic.
- Set 5: exposure time and IS (5a, ordinal), exact smear length and direction (5b). Automatic; focus known from Set 1.
- Set 6: slide position or ruler reading. Automatic.
- Set 7: nudge brackets give the focus order automatically; all other frames need the user's grades, with the graded
  region and motion tags.

## 8. What each algorithm gets

- RAW Box shrink: Sets 1, 6 (ranking at known blur, every ISO, both codecs), Set 7 (real near misses).
- RAW Detail: Sets 1, 3 (textile at low ISO for the false-sharp case; thin lines for area dilution), 4, 6.
- RAW Edge Width: Set 1 (width against the predicted sqrt(s0^2 + (d/4)^2)), Set 6 (other apertures).
- Blur Scale and miss mm: Sets 1 and 6 (shown grade and mm against the scale), Set 4 (per region), user grades of Set 1.
- Noise Ceiling: Set 3 (ISO 25600-102400), Set 2 (the noise scale under it).
- No-Edge Rule: Set 3.
- Verdict cut by ISO: Set 1 (the cut that splits <= 1.5 px from >= 3 px at each ISO), Set 7 (dusk bursts).
- View Pass: Set 1 (edge width and noise, and the blind pair test with known answers).
- Motion reading: Set 5 (and the Set 1 frames as the static null).
- AF box against subject or eye: Set 4, Set 7 (graded region noted).
- Frame Noise and Dark Strip: Set 2; C-RAW against RAW: Sets 1, 2, 7.
- Diffraction Correction: the Set 6 aperture ladder.

## 9. Derived, measured, guessed

- Derived and computed: the blur-per-mm table (thin lens), the Airy widths, the turntable smear formula, the edge-width
  prediction sqrt(s0^2 + (d/4)^2) (d/4 is the usual Gaussian equivalent of a uniform disc; the RAW Edge Width design note
  checked its own table, not this formula on real discs).
- Read from files: stack0929 settings (EXIF and maker notes: increment 4, 50 shots, 400 mm with RF2x, ISO 12800 in 7
  of 8 stacks, C-RAW, IS on, AI Servo, Flexible Zone 1, exposure smoothing and depth composite on), the park1 AF modes
  (Spot AF and Flexible Zone 1, Animal detection, AI Servo, f/7.1, 1/1600 s typical), C-RAW file sizes.
- Inferred: the stack0929 step of about 10 px of blur per step (from coarse focus-distance bins); lossless RAW size.
- Cited: Canon focus bracketing: 2 to 999 shots, the increment scales with aperture, focus moves from the start point
  toward infinity, not available with the lens on MF, exposure fixed by the first shot (Canon manual page for another
  EOS R body, cam.start.canon C013 "Focus Bracketing"; the R5 Mark II behaved the same way on stack0929).
- Stated by user (2026-10-12): the R5 Mark II cannot record RAW and C-RAW from one exposure. "Record separately" gives only RAW + JPEG or C-RAW + JPEG. Pairs are back-to-back exposures (section 3.3).
