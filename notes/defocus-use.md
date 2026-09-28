# Defocus Map: is there a use left after the Defocus Cue?

Question. The Defocus Map (`field/defocus.py`, library call `sharp_defocus_map_u8`, blur sigma per 4 px cell) beat the RAW map on a subject/background proxy (AUC 0.76; see `notes/defocus-raw-spike.md`). Its only consumer, the Defocus Cue in the Camera subject finder, is being removed on another branch. Is there anything else to feed the map into?

Two candidates were tested. A third (a mask trim from the map) was **not done (user descoped)**, and so was a fourth. Everything here reads the map only; nothing is wired, no switch was added, no runtime file changed.

Known weakness that shaped both tests: on fur and hair the map follows texture, so every consumer pools to coarse cells (32 to 64 px, median of the finite cells, valid when at least 25 % of the cells are finite).

Labels. The subject and background labels are YOLO segmentation masks, a proxy, not human ratings. The tracker reference is a YOLO detection chain from the seed frame (the same reference as `notes/burst-track.md`), a proxy that favours the Detector Tracker. No ratings file was read.

## A. Focus-plane diagnosis (focus in front of or behind the subject)

Idea: for a soft-subject frame, say which way focus missed, show an AF-panel line and a tag such as "focus behind subject".

Protocol. Field frames of the set used by the RAW spike, map pooled to 32 px cells. Off frames: AF box and YOLO subject mask disjoint (overlap below 5 %): 60 frames in 20 bursts. On frames: overlap above 60 %: 282 frames in 45 bursts. Per frame: median log sigma of the subject cells, of the AF box cells, of the background, and of 30 random background patches the size of the AF box (paired null). Burst-level bootstrap, 2000 draws.

Results.
- On off frames the AF box is only slightly sharper than a random background patch: mean log sigma difference -0.27 (95 % CI -0.68 to +0.07). On on frames it is -0.77 (CI -1.04 to -0.49). Median sigma on off frames: subject 1.77 px, AF box 3.16 px, background 3.78 px. So the map barely sees a sharper plane at a misplaced AF box.
- Share of off frames where the AF box is sharper than the subject: 0.43 (CI 0.19 to 0.66). Restricted to a soft subject (median log sigma above 0.5): 0.59 (n 37, CI 0.30 to 0.84); above 0.9: 0.60 (n 15, CI 0.27 to 1.00). The intervals contain 0.5.
- AUC of "AF box sharper than subject" for off versus on frames: 0.46 (CI 0.25 to 0.67). No signal.
- Front versus back has no ground truth in these sets, and a single frame's blur has no sign. A sign needs an outside cue such as the ground gradient. The focus sweep (502 frames, map at DCT scale 2) shows map evidence only within about 0.15 m of the focus peak; farther from it the cells are NaN, so the map cannot place a far miss at all.

Verdict: **inconclusive, parked, not wired.** The test is underpowered (few off frames with a soft subject) and its point estimate does not favour the idea. It was not culled because the available set cannot show the benefit either way: it has no frames with a labelled front or back miss. A fair test needs a shoot with a known focus offset (a sweep of a real subject with a ground plane).

## B. Nano Tracker drift signal

Idea: the Nano Tracker (`field/nanotrack.py`, `tracker=nano`) can drift onto background with a score of 0.99 and a partial box (crow burst, `notes/burst-track.md`). If the coarse defocus content of the tracked box jumps when it drifts, a jump could trigger the detector re-detection that a score below NANO_OK (0.95) triggers today.

Protocol. The six burst-track bursts (crow, dive, bldg, pigeon, flyer, sparrow; 169 reference frames). Feature per frame: median log sigma of the 48 px pooled cells inside the tracked box, its change against a running reference (seed frame, then an average of accepted frames, reset when the template is renewed), and the finite share of the cells.

Diagnostic (does the feature see drift; drift = IoU below 0.5 against the reference chain, 64 frames of 168 with the default tracker):
- Distance of the box's sigma from the seed's: AUC 0.89 (burst-bootstrap CI 0.79 to 0.98). Share of cells within 0.4 of the seed's sigma: AUC 0.91 (0.82 to 0.98). The finite share alone: 0.72 (0.41 to 0.98).
- Caution: in the crow burst the distance grows steadily from 0.4 to 2 while the box still overlaps the bird, so part of the signal is the bird's own defocus change, and the flyer drift is a box on flat sky (no cells at all).

Trigger test (the honest one, the tracker is rerun). A hook made a box with a score of at least 0.95 count as untrusted when its sigma differs from the running reference by more than tau; the frame is then re-detected, and if the detector finds nothing the NanoTrack box stays. Baseline reproduced: 149 hits of 169.

| tau | change in hits | per burst | CI over bursts |
|---|---|---|---|
| 0.15 | -2 | crow -3, flyer -2, bldg +3 | -11 to +7 |
| 0.2 | -1 | crow -3, flyer -1, bldg +3 | -9 to +8 |
| 0.3 | +4 | crow +1, bldg +3 | 0 to +10 |
| 0.5 | +2 | crow +1, bldg +1 | 0 to +4 |
| 0.8, 1.2 | 0 | none | 0 |
| finite share only, 0.5 | 0 | none | 0 |

Leave-one-burst-out selection picks tau 0.3 in every fold (held-out gain +4), but that only says one threshold is best on the others; the gain sits in two bursts and the sign flips at tau 0.2. The pigeon burst, which drifts with a score of 1.00, shows the trigger firing (10 frames) with no hit gained: the detector does not find the pigeon there. The reference chain is itself a YOLO product, so it favours a re-detect trigger; the true gain is not larger than measured.

Verdict: **weak positive, not established, not wired.** +4 hits of 149 (2.7 %), CI touching zero, a fragile threshold, and a per-frame map on top of the tracker's cost. Revisit if the tracker gets a labelled drift set with more drifting bursts.

## C. Mask trim

Not done (user descoped).

## Dead end or not

Not a dead end in measurement, close to one in use. The map does separate subject from background on the proxy (AUC 0.76) and it does react when a tracked box leaves the subject (AUC 0.89 to 0.91), but neither reaches a consumer that gains more than noise: the focus-plane line has no ground truth and no visible signal off the focus peak, and the drift trigger buys 4 hits of 149 with a threshold that fails one step lower. Keep the library call and the module (they are small and tested); do not add a consumer until a test set exists with a known focus offset or with more drifting tracker bursts.
