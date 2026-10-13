# Plan for after the Pair Rating set (2026-10-13)

The user is rating the Pair Rating set (`magpie-data/pair-sets/rate-2026-10.json`). The work below waits until that set
is done; the full list of open items is in `notes/BACKLOG.md`.

## Decided by the user

- Stricter level cuts: yes. Ship them together with a weights refit of the fusion model on the Pair Rating picks
  (proposed defaults 0.75 / 0.45 / 0.10, strict preset 0.82; the current cuts are 0.67 / 0.34 / 0.10). Show each cut
  in px through the Blur Estimate. The refit keeps the Diffraction Correction (`field/diffraction.py`) on the inputs. Bump MODEL_V and CACHE_V.

## Order after the set is rated

1. Re-rate burst 34 under the current Pair Rating build (pr6), at the end of the set. Exclusions and
   sensitivity cases per item are in `magpie-data/pair-sets/README.md` (item 23 skipped, item 26 excluded, item 27
   fitted with and without, dropped if it moves the result).
2. Eagle check of the full pick set: the px scale, the discrimination step, and the sharp/slight boundary refit.
   Include diffraction: `field/pairs.py` `grade_probs` has an `airy` argument but no caller passes it, so the Pair
   Rating grades ignore the aperture. Decide whether the pair scale is absolute blur (then add the frame's Airy
   diameter in quadrature, as `field/blurscale.py` does: about 1.5 px at f/7.1 and 2.1 px at f/10) or blur relative
   to the burst's sharpest frame (then the Airy floor is already inside the baseline).
3. Weights refit plus the stricter cuts (above), with the subject veto switch.
4. Controlled capture session (`notes/2026-10-12-capture-protocol.md`), then analyse it (its Set 6 aperture ladder is
   the first test of the Diffraction Correction beyond f/10 and apart from the extender); delete stack0929 after that.
5. Motion penalty in the fusion score: a policy choice for the user.
6. Detector recall on RAW renders (gate for the RAW-first plan).
7. Defocus Map revisit for subject masking.
8. RAW view speed: overlap the decode with the render and encode; overlap the dark-strip measure with the decode.
9. Future: Pair Rating in the main viewer, with the split compare merged into it.

## Research efforts after the set (user, 2026-10-13)

Two research efforts start once the Pair Rating set is done. Both use the pair picks as ground truth: per frame, a
relative defocus in px with its standard error, ordered in time inside each burst.

### R1. Weights refit

The fusion weights refit with the stricter cuts (see "Decided by the user" above). Eagle designs it, sparrow runs it:
leave-one-burst-out, burst-level bootstrap CIs, the pair-scale px limits as the target, the Diffraction Correction kept.

### R2. Focus pulse detection in a burst, and what the AF settings change

Goal: detect AF pulsing / hunting / near misses inside a burst (a frame or run of frames whose defocus jumps against its
neighbours), and explain what the AF case parameters do to the focus behaviour over time.

- Labels: the per-frame defocus timeline from the pair fit (u, se); a pulse is a frame whose defocus departs from the
  burst trend by more than the discrimination step (about 0.14 log2) with a return afterwards. Near-miss bursts
  (park30sep b23, b34, b45) and the user's notes are the first cases.
- Candidate inputs, all from the file or our own readings (no body or lens tables):
  - time: frame timestamps / sub-second time, the frame interval, the position in the burst;
  - focus: the EXIF focus distance tags (fd_mm) per frame and their steps, the AF point / zone and its movement;
  - AF settings from the maker notes, already read in `field/meta.py`: ServoAFCharacteristics (the AF case),
    AFTrackingSensitivity, AFAccelDecelTracking, AIServoFirstImage / SecondImage, InitialAFPointInServo,
    SubjectSwitching, shutter mode;
  - the subject: tracker position, size and speed in the frame (field/track.py), pan from the frame motion;
  - our sharpness readings per frame (fusion p, RAW Box features) as a cheaper proxy for the pair defocus.
- Model: start with rules and a small numpy model (logistic or a two-state hidden Markov model over the defocus
  sequence), leave-one-burst-out; a small learned model only if the simple one leaves signal on the table.
- The AF case mystery: compare the defocus timelines (pulse rate, recovery time, lag against subject speed) across
  AF settings. The current data is confounded (each shoot uses few settings), so the analysis first states what the
  data can and cannot separate, then a controlled capture set that varies only Tracking Sensitivity (and Accel/Decel)
  on the same subject and motion goes into the capture protocol as a new set.

### R2 terms (fixed 2026-10-13)

"Pulsing" has no standard definition; it is user slang for small, fast hunting. In this project:
- pulse: one frame or a short run whose defocus leaves the burst trend by more than the discrimination step and comes
  back (focus briefly off, then recovered);
- hunting: a sustained, large back-and-forth sweep without a stable focus;
- drift: a steady one-way change of defocus (the AF lagging or leading the subject);
- miss: focus held on the wrong thing (background, foreground, a branch) for a run of frames.
