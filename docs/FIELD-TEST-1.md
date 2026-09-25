# Field test 1: park takeoffs, TS −2 vs TS +2 (A/D +2)

**When this file was written:**
- Written 2026-09-24, after the park session and **before any of its files were read**.
- Its content is the plan as stated in chat before the shoot.
- The chat reply claimed this file had been written then; it had not. This copy was made later and is marked as such.
- Section 3 records what the user reported about the shoot before any file was read.

## 1. Plan as stated before the shoot

**Question:** does tracking sensitivity change whether focus stays on a bird as it takes off from a perch in a real scene, where branches and backgrounds sit at other distances? The screen can't draw that case; see AF-FINDINGS F25.

**Settings:**
- C1 = TS −2 / A/D +2 and C2 = TS +2 / A/D +2. Everything else identical: the user's usual birding lens, aperture, shutter, ISO, picture style and sharpening.
- Electronic shutter, H+, pre-capture on, Servo, whole-area tracking on, Animals, eye Auto.
- RAW (the analysis reads the embedded JPEG).

**Procedure:**
- Perched birds that will fly. Half-press on the perched bird, press fully at takeoff, hold until the bird is out of frame or clearly lost.
- Flip C1 ↔ C2 after every takeoff regardless of the scene. A burst with no takeoff doesn't count and doesn't trigger a flip.
- Nothing deleted or cropped in camera.
- Target 40+ takeoffs per setting; two visits allowed. Only fairly large effects (about 20 points) will be detectable.

**Analysis:**
- `af_field.py` for box behaviour and the lens distance (tag 0x4058).
- **Primary:** blind ratings of whether the bird's head is sharp, on crops with the settings hidden, for the first ~15 frames after takeoff. Unit = takeoff.
  - Outcome per takeoff: share of rated frames with the head judged sharp.
  - TS −2 vs TS +2 at A/D +2, permutation test over takeoffs, two-sided α 0.05.
- **The same ratings validate** the field tool's sharpness score and flags on real scenes.

**Exclusions:**
- bursts where the AF never had the bird before takeoff;
- the first 2 takeoffs of each visit;
- frames where the bird is out of frame or too small to judge.

## 2. Operational details fixed now (before reading any file)

These fill gaps the chat plan left open. They are fixed before the data is seen.

- **Takeoff frame t0:** the first frame in which the bird has visibly left the perch (feet off / body displaced). A rater picks it on the burst sequence, blind to settings.
- **Rated window:** t0 … t0+14 (15 frames, ~0.5 s at 30 fps). Levels per frame: sharp / soft / can't judge (out of frame, cut off, too small, hidden).
  - "Can't judge" frames are dropped from the share.
  - A takeoff needs ≥ 5 judgeable frames to count.
- **Blinding:** crops are exported with the metadata stripped and anonymous IDs. The key stays with the analyst, and the rater never reads EXIF, file names or the key.
- **"AF had the bird before takeoff":** in the last pre-takeoff frame, a single AF box overlaps the bird (af_field box on subject, confirmed by the rater's view of the box overlay).
- **Unit and pairing:** takeoff. Because the switching wasn't strict (section 3), the test is an unpaired permutation over takeoffs, stratified by visit/day. A sensitivity analysis blocks on time (consecutive takeoffs).
- **Series used for the primary:** only takeoffs whose EXIF shows TS −2 / A/D +2 or TS +2 / A/D +2, with the other settings equal. Any other settings go to exploratory analyses.

## 3. Reported by the user before analysis

- "I couldn't switch after every takeoff but I think I got enough switched." So the settings are in runs, not strictly alternating, and time/scene confounding is possible. Report run structure and stratify by time.
- "With some settings the lens tended to pull focus back and forth with the box staying on the eye of the bird. I think A/D +2 affected that but can't be certain. I did some bursts with it set to 0."
- **User instruction (after the inventory, before any result): exclude every frame with whole-area tracking Off from the whole analysis.** That is 730 frames. A burst that is even partly WAT-off is dropped.
- **User, after phase A:** "It seems to hunt more on darker birds, like crows. The jay also pulsed like crazy: recognition picked up the target and drew the square, but the lens didn't focus on it." And: "Hunting in grass is fine-ish, it's understandable. The hunting on the jay and crows was extremely concerning."
- **H3 (exploratory, from the user's observation; the coordinator had already seen the analyst's example B126, a dark pigeon that back-focused onto gravel):**
  - Lens hunting while a head box sits on the bird is more frequent and larger on dark, low-texture birds (crows, jay, dark pigeons) than on light or patterned ones.
  - When the lens misses on them, it back-focuses on a textured background or front-focuses, rather than tracking the bird.
  - The files record `LensDriveWhenAFImpossible = Continue Focus Search`, so part of the "pulsing" may be the camera's focus search.
- **User located the jay** (15:14:02 was the first and worst burst, then 15:14:16 and 15:35:26). The 15:14:02–05 bursts (101EOSR5/R52_1170–1220) are WAT-off with Flexible Zone AF 1. The user: "the zone was actually quite large, and the entire bird fit inside of it, so you can keep these in the analysis."
  - Those two bursts are included in H3, flagged, with a sensitivity check that leaves them out.
  - Every other WAT-off burst stays excluded. The TS primary is unchanged.
- **H2 (exploratory, from the user's observation):** lens focus hunting (back-and-forth reversals of the lens distance, tag 0x4058 at integer lag 2) while the AF box stays on the head/eye is more frequent at A/D +2 than at A/D 0.
  - Measured per burst as the rate of lens-distance reversals larger than a fraction of the DOF, with the box on head/eye and not moving much.
  - Perched frames and flight frames are reported separately.
  - H2 is exploratory: settings weren't randomised, and the hypothesis came from watching the same bursts.
