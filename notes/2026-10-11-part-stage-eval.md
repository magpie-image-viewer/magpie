# Part Stage prototype: evaluation (2026-10-11)

Branch `part-stage`. Throwaway scripts: `analysis-scripts/partstage/` (`ps_scan.py` maker notes, `ps_eval.py`, `ps_sum.py`, `ps_bird.py` bird sweep, `ps_sheet.py` contact sheets).

Ground truth: the camera's `AFTrackingArea` centre on frames whose `AFTrackingTarget` is Eye. This is the camera's own eye pick, not a human or agent rating. Distance in px and in eye-box units (u = AF box side); warm latency per crop, CPU.

## Eye AF frames, final constants (60 per set, 2 cards: park30sep and a DCIM bird card)

COCO class 14 (bird): 286 frames, eye found on 163 (57 %); of the found: median 38.1 px, 1.16 u; within 0.5 u 37 %, within 1 u 47 %, within 2 u 61 %; median 15.5 ms per crop.
Mammals (few frames, counts too small for rates): class 15 n=4 (4 found, 1 u hit 75 %, 54.7 ms), class 16 n=6 (6 found, 1 u hit 100 %, 50.6 ms), class 21 n=2 (2 found, 100 %, 54.8 ms). Earlier mammal/face runs: `ev_mam.pkl`, `ev_face.pkl` in the scratch folder.
Person: no camera-ground-truth person frames were mounted (the DCIM card holds the Oct 2 bird photos, not the Oct 10 people event). Pose plus YuNet checked only on sample images: plausible eyes, boxes; YuNet about 10 ms warm. Eye hit rate for people is UNMEASURED.

Bird detector sweep (120 frames, `ps_bird.py`): crop 384 px, radii 5..20 px, score threshold 400 chosen. Wrong picks sit on body feathers, mostly dark birds. Bird head box is derived (0.34 x subject size), the body box is the mask box.

## Rating effect
Not measured: the human-graded sets (spot 9, round 7, 854) need the people card and the live ratings, neither available. Smoke test only: eight frames of one burst, Parts off then on: p 0.98 to 0.99-ish on the body zone, zone moves to the body box; one frame got an eye box (zone 53 px). No claim on agreement with ratings.

## Contact sheets
`<scratch>/part-stage/sheets/bird_face.png`, `bird_eye.png`, `mammal.png` (scratch folder of the job). Mammal eyes and heads good, body box often low.
